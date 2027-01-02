//! The requests about a job, and the transfers of its files to and from the store.

use crate::ui::away::shelf;
use mimvox_license::cloud::client::{NOT_CONNECTED, Refused, ask, prices};
use mimvox_license::cloud::{Balance, Created, JobRef, NewJob, Prices, Proof, Seen, View, WAIT_S, Wait};
use reqwest::blocking::Body;
use reqwest::header::RANGE;
use reqwest::{StatusCode, Url};
use serde::de::IgnoredAny;
use sha2::{Digest, Sha256};
use std::error::Error;
use std::fmt;
use std::fs::File;
use std::io::{self, Read, Seek, Take, Write};
use std::net::IpAddr;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{RecvTimeoutError, Sender, channel};
use std::time::Duration;

/// Of a request that the server answers at once.
const TIMEOUT: Duration = Duration::from_secs(10);
/// A transfer in which no byte moves for so long has failed. A slow line may still take hours for a large file.
const QUIET: Duration = Duration::from_secs(120);

const REQUEST_TIMED_OUT: &str = "the request timed out";
const REQUEST_FAILED: &str = "the request failed";
const REPLY_CUT: &str = "the reply could not be read";

/// Why a file was not sent or fetched. A link is a key, so this never holds one.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Trouble {
    /// No connection, or no byte moved for too long: try again later. An English reason for the log.
    Offline(&'static str),
    /// The link ran out or is not for this file: ask for a new one.
    LinkRefused,
    /// The store answered with another status.
    Answered(u16),
    /// The store closed the connection before it had the whole file, as it may for a link it refuses.
    Ended,
    /// What was fetched has another size or SHA-256; it is deleted.
    NotTheFile,
    /// The file to send is missing, is no file or changed meanwhile.
    Unreadable,
    /// The fetched file cannot be stored on this computer.
    Unwritable,
    /// The callback said so.
    Stopped,
    /// The link is neither https nor a local http address.
    NotAllowed,
    /// This computer could not begin the transfer.
    Failed,
}

impl fmt::Display for Trouble {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Offline(why) => why,
            Self::LinkRefused => "the store refused the link",
            Self::Answered(status) => return write!(f, "the store answered {status}"),
            Self::Ended => "the store ended the upload",
            Self::NotTheFile => "the file is not the one that was made",
            Self::Unreadable => "the file cannot be read",
            Self::Unwritable => "the file cannot be written",
            Self::Stopped => "the transfer was stopped",
            Self::NotAllowed => "the link is neither https nor a local http address",
            Self::Failed => "the transfer could not begin",
        })
    }
}

impl std::error::Error for Trouble {}

/// The server does not take a request as this app wrote it: the same one again gets the same answer.
pub fn is_malformed(why: &Refused) -> bool {
    matches!(why, Refused::Unreachable(why) if why == "the server answered 400")
}

/// The first request for a job came to nothing: it never reached the server, or changed nothing there.
pub fn is_unsent(why: &Refused) -> bool {
    match why {
        Refused::Busy => true,
        Refused::Unreachable(why) => why == NOT_CONNECTED,
        _ => false,
    }
}

/// The name can be joined to a folder: only letters, digits, `-`, `_` and single dots inside it.
fn is_plain_name(name: &str) -> bool {
    (1..=120).contains(&name.len())
        && name.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b))
        && !name.starts_with('.')
        && !name.ends_with('.')
        && !name.contains("..")
}

const RESULTS: [&str; 16] = [
    "json", "mimvoice", "wav", "mp3", "flac", "ogg", "opus", "m4a", "aiff", "m4b", "mp4", "m4v", "mov", "mkv", "webm",
    "avi",
];

/// What a job makes: the app keeps files of its own under other names in the same folder.
pub fn is_result_name(name: &str) -> bool {
    let is_made = || name.rsplit_once('.').is_some_and(|(_, ext)| RESULTS.contains(&ext));
    is_plain_name(name) && (name.starts_with("out-") || name == shelf::WHOLE) && is_made()
}

#[derive(Debug)]
pub enum News {
    Balance(Result<Balance, Refused>),
    Prices(Result<Prices, Refused>),
}

/// Blocking. The balance, then the prices: not from a server that gave no answer or is busy.
pub fn ask_all(server: &str, proof: &Proof, mut tell: impl FnMut(News)) {
    let balance = ask(server, "balance", proof, TIMEOUT);
    let answers = !matches!(balance, Err(Refused::Unreachable(_) | Refused::Busy));
    tell(News::Balance(balance));
    if answers {
        tell(News::Prices(prices(server)));
    }
}

/// Blocking. The same `ref` gives the same job again, with new links.
pub fn take(server: &str, job: &NewJob) -> Result<Created, Refused> {
    ask(server, "jobs", job, TIMEOUT)
}

/// Blocking.
pub fn start(server: &str, proof: &Proof, job: &str) -> Result<View, Refused> {
    ask(server, "jobs/start", &of(proof, job), TIMEOUT)
}

/// Blocking. Held by the server for up to `WAIT_S`; its own time limit is `WAIT_S + 15` seconds.
pub fn wait(server: &str, proof: &Proof, seen: &[Seen]) -> Result<Vec<View>, Refused> {
    let body = Wait { proof: proof.clone(), seen: seen.to_vec() };
    ask(server, "jobs/wait", &body, Duration::from_secs(WAIT_S + 15))
}

/// Blocking.
pub fn cancel(server: &str, proof: &Proof, job: &str) -> Result<View, Refused> {
    ask(server, "jobs/cancel", &of(proof, job), TIMEOUT)
}

/// Blocking. The server deletes the job's files.
pub fn received(server: &str, proof: &Proof, job: &str) -> Result<(), Refused> {
    ask::<IgnoredAny>(server, "jobs/received", &of(proof, job), TIMEOUT).map(drop)
}

fn of(proof: &Proof, job: &str) -> JobRef {
    JobRef { proof: proof.clone(), job: job.to_owned() }
}

/// Blocking. Sends the file with its length. `sent` is called with the bytes so far; false stops the transfer.
pub fn put(url: &str, file: &Path, sent: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
    put_within(url, file, QUIET, sent)
}

fn put_within(url: &str, file: &Path, quiet: Duration, sent: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
    let url = link(url).ok_or(Trouble::NotAllowed)?;
    let file = File::open(file).map_err(|_| Trouble::Unreadable)?;
    let meta = file.metadata().ok().filter(|meta| meta.is_file()).ok_or(Trouble::Unreadable)?;
    let bytes = meta.len();
    let (tell, steps) = channel();
    let body = Counted { file: file.take(bytes), sent: 0, tell: tell.clone() };
    // The time limit of a blocking request holds for its whole body, so the silence is measured from outside.
    std::thread::spawn(move || {
        let _ = tell.send(Step::End(send(url, body, bytes)));
    });
    loop {
        match steps.recv_timeout(quiet) {
            Ok(Step::Sent(bytes)) if sent(bytes) => {}
            Ok(Step::Sent(_)) => return Err(Trouble::Stopped),
            Ok(Step::End(end)) => return end,
            Err(RecvTimeoutError::Timeout) => return Err(Trouble::Offline(REQUEST_TIMED_OUT)),
            Err(RecvTimeoutError::Disconnected) => return Err(Trouble::Failed),
        }
    }
}

fn send(url: Url, body: Counted, bytes: u64) -> Result<(), Trouble> {
    let client = http(&url, None).map_err(|_| Trouble::Failed)?;
    let error = match client.put(url.clone()).body(Body::sized(body, bytes)).send() {
        Ok(answer) if answer.status().is_success() => return Ok(()),
        Ok(answer) => return Err(answered(answer.status())),
        Err(error) => error,
    };
    if error.is_connect() || error.is_timeout() {
        return Err(Trouble::Offline(failure(&error)));
    }
    if error.source().is_some_and(|cause| cause.is::<io::Error>()) {
        return Err(Trouble::Unreadable);
    }
    // reqwest gives one error for a store that ended the upload and for a connection that was never made, once the
    // file is larger than 8 KB. Any answer to a request without a body tells them apart.
    match client.head(url).timeout(TIMEOUT).send() {
        Ok(_) => Err(Trouble::Ended),
        Err(error) => Err(Trouble::Offline(failure(&error))),
    }
}

enum Step {
    Sent(u64),
    End(Result<(), Trouble>),
}

struct Counted {
    file: Take<File>,
    sent: u64,
    tell: Sender<Step>,
}

impl Read for Counted {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let read = self.file.read(buf)?;
        if read == 0 {
            return Err(io::ErrorKind::UnexpectedEof.into());
        }
        self.sent += read as u64;
        self.tell.send(Step::Sent(self.sent)).map_err(io::Error::other)?;
        Ok(read)
    }
}

/// Blocking. Fetches into `<dest>.part`, going on from what is there (`Range`), checks the SHA-256, then renames.
/// `got` is called with the bytes so far; false stops the transfer. All but `NotTheFile` keeps the `.part` file for
/// the next try.
pub fn get(url: &str, dest: &Path, bytes: u64, sha256: &str, got: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
    get_within(url, dest, (bytes, sha256), QUIET, got)
}

/// Blocking. Whether `file` is the one that [`get`] would fetch. It only reads.
pub fn is_whole(file: &Path, bytes: u64, sha256: &str) -> io::Result<bool> {
    if std::fs::metadata(file)?.len() != bytes {
        return Ok(false);
    }
    let (held, sum) = summed(&mut File::open(file)?)?;
    Ok(held == bytes && hex(sum).eq_ignore_ascii_case(sha256))
}

fn summed(file: &mut File) -> io::Result<(u64, Sha256)> {
    let (mut held, mut sum) = (0, Sha256::new());
    let mut chunk = vec![0; 64 * 1024];
    loop {
        match file.read(&mut chunk)? {
            0 => return Ok((held, sum)),
            n => {
                held += n as u64;
                sum.update(&chunk[..n]);
            }
        }
    }
}

fn hex(sum: Sha256) -> String {
    sum.finalize().iter().map(|byte| format!("{byte:02x}")).collect()
}

fn get_within(
    url: &str,
    dest: &Path,
    (bytes, sha256): (u64, &str),
    quiet: Duration,
    got: &dyn Fn(u64) -> bool,
) -> Result<(), Trouble> {
    let url = link(url).ok_or(Trouble::NotAllowed)?;
    let mut path = dest.as_os_str().to_owned();
    path.push(".part");
    let path = PathBuf::from(path);
    let unwritable = |_| Trouble::Unwritable;
    let mut part = Part::open(&path).map_err(unwritable)?;
    if part.held > bytes {
        part.restart().map_err(unwritable)?;
    }
    if part.held < bytes {
        let mut request = http(&url, quiet).map_err(|_| Trouble::Failed)?.get(url);
        if part.held > 0 {
            request = request.header(RANGE, format!("bytes={}-", part.held));
        }
        let mut answer = request.send().map_err(|e| Trouble::Offline(failure(&e)))?;
        match answer.status() {
            StatusCode::PARTIAL_CONTENT if part.held > 0 => {}
            StatusCode::OK => part.restart().map_err(unwritable)?,
            StatusCode::RANGE_NOT_SATISFIABLE => return Err(discard(part, &path)),
            status => return Err(answered(status)),
        }
        let mut chunk = vec![0; 64 * 1024];
        while part.held <= bytes {
            match answer.read(&mut chunk).map_err(|_| Trouble::Offline(REPLY_CUT))? {
                0 => break,
                n => part.add(&chunk[..n]).map_err(unwritable)?,
            }
            if !got(part.held) {
                return Err(Trouble::Stopped);
            }
        }
    }
    if part.held != bytes || !part.sha256().eq_ignore_ascii_case(sha256) {
        return Err(discard(part, &path));
    }
    // The server deletes its copy once the app has the file.
    sync_file(&part.file).map_err(unwritable)?;
    drop(part);
    std::fs::rename(&path, dest).map_err(unwritable)?;
    sync_folder(dest);
    Ok(())
}

/// Success also where the file system cannot do it, as some network volumes: the file is written there all the same.
fn sync_file(file: &File) -> io::Result<()> {
    written(file.sync_all())
}

fn written(synced: io::Result<()>) -> io::Result<()> {
    // EINVAL is what Linux documents for it, EINVAL and ENOTTY come from macOS' F_FULLFSYNC.
    #[cfg(unix)]
    const UNSUPPORTED: [i32; 2] = [22, 25];
    // ERROR_INVALID_FUNCTION and ERROR_NOT_SUPPORTED.
    #[cfg(not(unix))]
    const UNSUPPORTED: [i32; 2] = [1, 50];
    match synced {
        Err(e) if e.kind() == io::ErrorKind::Unsupported => Ok(()),
        Err(e) if e.raw_os_error().is_some_and(|code| UNSUPPORTED.contains(&code)) => Ok(()),
        synced => synced,
    }
}

/// The new name outlives a power cut. Not every file system can do it, and the file is in its place already.
#[cfg(unix)]
fn sync_folder(file: &Path) {
    let folder = file.parent().filter(|folder| !folder.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let _ = File::open(folder).and_then(|folder| folder.sync_all());
}

#[cfg(not(unix))]
fn sync_folder(_: &Path) {}

fn discard(part: Part, path: &Path) -> Trouble {
    drop(part);
    let _ = std::fs::remove_file(path);
    Trouble::NotTheFile
}

struct Part {
    file: File,
    held: u64,
    sum: Sha256,
}

impl Part {
    fn open(path: &Path) -> io::Result<Self> {
        let mut file = File::options().read(true).write(true).create(true).truncate(false).open(path)?;
        let (held, sum) = summed(&mut file)?;
        Ok(Self { file, held, sum })
    }

    fn restart(&mut self) -> io::Result<()> {
        self.file.set_len(0)?;
        self.file.rewind()?;
        (self.held, self.sum) = (0, Sha256::new());
        Ok(())
    }

    fn add(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.file.write_all(bytes)?;
        self.held += bytes.len() as u64;
        self.sum.update(bytes);
        Ok(())
    }

    fn sha256(&self) -> String {
        hex(self.sum.clone())
    }
}

fn answered(status: StatusCode) -> Trouble {
    if status == StatusCode::FORBIDDEN { Trouble::LinkRefused } else { Trouble::Answered(status.as_u16()) }
}

fn is_loopback(host: &str) -> bool {
    host == "localhost" || host.trim_matches(['[', ']']).parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

/// Nobody on the way can read or change what goes to `url`.
fn is_private(url: &Url) -> bool {
    match url.scheme() {
        "https" => true,
        "http" => url.host_str().is_some_and(is_loopback),
        _ => false,
    }
}

/// The address of one file in the store.
fn link(text: &str) -> Option<Url> {
    Url::parse(text).ok().filter(is_private)
}

fn failure(error: &reqwest::Error) -> &'static str {
    if error.is_timeout() {
        REQUEST_TIMED_OUT
    } else if error.is_connect() {
        NOT_CONNECTED
    } else {
        REQUEST_FAILED
    }
}

/// Follows no redirect. `timeout` holds for the whole of a request and then for each read of its answer.
fn http(url: &Url, timeout: impl Into<Option<Duration>>) -> Result<reqwest::blocking::Client, String> {
    let mut builder = reqwest::blocking::Client::builder().redirect(reqwest::redirect::Policy::none()).timeout(timeout);
    if url.scheme() == "http" {
        builder = builder.no_proxy();
    }
    builder.build().map_err(|_| "the HTTP client could not be built".to_owned())
}

#[cfg(all(test, not(feature = "appstore")))]
mod tests;
