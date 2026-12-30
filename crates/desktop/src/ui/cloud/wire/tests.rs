#[path = "../../../../../licence/examples/dev_server/cloud.rs"]
mod dev_server;

use super::super::wire::{
    self, REQUEST_TIMED_OUT, Trouble, get_within, is_plain_name, is_result_name, put_within, written,
};
use dev_server::{Cloud, Held};
use mimvox_licence::cloud::client::Refused;
use mimvox_licence::cloud::{FileIn, Kind, Made, NewJob, Proof, Seen, State, View};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::cell::RefCell;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{Receiver, channel};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Duration;

struct Dev {
    cloud: Held,
    server: String,
}

impl Dev {
    fn new() -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        listener.set_nonblocking(true).unwrap();
        let server = format!("http://{}", listener.local_addr().unwrap());
        let cloud = Arc::new(Mutex::new(Cloud::new(server.clone())));
        let router = dev_server::routes(cloud.clone());
        std::thread::spawn(move || {
            let runtime = tokio::runtime::Builder::new_multi_thread().enable_all().build().unwrap();
            runtime.block_on(async move {
                axum::serve(tokio::net::TcpListener::from_std(listener).unwrap(), router).await.unwrap();
            });
        });
        Dev { cloud, server }
    }

    fn cloud(&self) -> MutexGuard<'_, Cloud> {
        self.cloud.lock().unwrap()
    }

    fn script(&self, what: &str, status: u16, body: impl Into<String>) {
        self.cloud().scripted.entry(what.into()).or_default().push_back((status, body.into()));
    }

    fn holds(&self, key: &str, body: &[u8]) -> String {
        self.cloud().objects.insert(key.into(), body.into());
        format!("{}/store/{key}?X-Amz-Signature=SECRET", self.server)
    }

    /// The `Range` of each request for a file.
    fn ranges(&self) -> Vec<Option<String>> {
        let range = |headers: &axum::http::HeaderMap| Some(headers.get("range")?.to_str().unwrap().to_owned());
        self.cloud().transfers.iter().map(|(_, _, headers)| range(headers)).collect()
    }
}

/// The whole request. reqwest gives an error in place of an answer that comes before the end of the upload.
fn request(conn: &mut TcpStream) -> Vec<u8> {
    let mut asked = Vec::new();
    let mut buffer = [0; 4096];
    loop {
        let got = conn.read(&mut buffer).unwrap();
        asked.extend_from_slice(&buffer[..got]);
        let text = String::from_utf8_lossy(&asked).to_lowercase();
        let Some((head, sent)) = text.split_once("\r\n\r\n") else { continue };
        let length = head.lines().find_map(|line| line.strip_prefix("content-length: "));
        if sent.len() >= length.map_or(0, |length| length.parse().unwrap()) {
            return asked;
        }
    }
}

/// Answers one request with exactly these bytes, then closes the connection.
fn raw(answer: String) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/file?X-Amz-Signature=SECRET", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        let (mut conn, _) = listener.accept().unwrap();
        request(&mut conn);
        conn.write_all(answer.as_bytes()).unwrap();
    });
    url
}

fn proof() -> Proof {
    Proof { v: 1, licence: "L".into(), device: "d".into() }
}

fn new_job() -> NewJob {
    NewJob {
        proof: proof(),
        r#ref: "r-1".into(),
        kind: Kind::Speak,
        model: "zonos".into(),
        tier: 1,
        parts: vec![4_000],
        credits: 300,
        rev: 1,
        language: "en".into(),
        files: ["recipe.json", "v.zip"].map(|name| FileIn { name: name.into(), bytes: 9 }).into(),
    }
}

fn seen(job: &str, seq: u64, after: u64) -> Seen {
    Seen { job: job.into(), seq, after }
}

fn view(results: usize) -> View {
    let made = |index| Made {
        name: format!("{index}.wav"),
        url: format!("https://store.example.com/{index}?{}", "X".repeat(600)),
        bytes: 9,
        sha256: "ab".repeat(32),
        index: Some(index),
    };
    View {
        job: "j".into(),
        seq: 4,
        state: State::Done,
        pct: 1.0,
        about_s: None,
        results: (0..results as u32).map(made).collect(),
        charged: 300,
        returned: 0,
        balance: 5_000,
        error: None,
        keep_until: None,
        next: results as u64,
        more: false,
        wait_s: None,
        supply: None,
    }
}

fn sha256(body: &[u8]) -> String {
    Sha256::digest(body).iter().map(|byte| format!("{byte:02x}")).collect()
}

fn content(bytes: usize) -> Vec<u8> {
    (0..bytes).map(|at| (at % 251) as u8).collect()
}

fn part(dest: &Path) -> PathBuf {
    PathBuf::from(format!("{}.part", dest.display()))
}

fn files(dir: &Path) -> Vec<String> {
    let names = std::fs::read_dir(dir).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap());
    names.collect()
}

fn ignore(_: u64) -> bool {
    true
}

fn note(told: &RefCell<Vec<u64>>, bytes: u64) -> bool {
    told.borrow_mut().push(bytes);
    true
}

/// Answers every request without reading its body, and closes the connection. Its head is read: a connection closed with
/// unread bytes is reset, and the answer may be lost.
fn refusing(answer: &'static str) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/file?X-Amz-Signature=SECRET", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        for conn in listener.incoming() {
            let mut conn = conn.unwrap();
            let mut head = BufReader::new(&conn).lines().map_while(Result::ok);
            while head.next().is_some_and(|line| !line.is_empty()) {}
            let _ = conn.write_all(answer.as_bytes());
        }
    });
    url
}

const FORBIDDEN: &str = "HTTP/1.1 403 X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
const NOWHERE: &str = "http://127.0.0.1:1/file?X-Amz-Signature=SECRET";

#[test]
fn a_job_is_taken_and_started() {
    let dev = Dev::new();
    let created = wire::take(&dev.server, &new_job()).unwrap();
    assert_eq!(created.balance, 5_000);
    assert_eq!(created.uploads.iter().map(|link| link.name.as_str()).collect::<Vec<_>>(), ["recipe.json", "v.zip"]);
    let started = wire::start(&dev.server, &proof(), &created.job).unwrap();
    assert_eq!((started.job.as_str(), started.state), (created.job.as_str(), State::Starting));
    let job = json!({"v": 1, "licence": "L", "device": "d", "job": created.job});
    let taken = serde_json::to_value(new_job()).unwrap();
    assert_eq!(dev.cloud().asked, [("take".to_owned(), taken), ("start".to_owned(), job)]);
}

#[test]
fn a_job_is_cancelled_and_its_files_are_received() {
    let dev = Dev::new();
    let job = wire::take(&dev.server, &new_job()).unwrap().job;
    let view = wire::cancel(&dev.server, &proof(), &job).unwrap();
    assert_eq!((view.state, view.returned), (State::Cancelled, 300));
    assert_eq!(wire::received(&dev.server, &proof(), &job), Ok(()));
    let asked: Vec<_> = dev.cloud().asked.iter().map(|(what, body)| (what.clone(), body["job"].clone())).collect();
    assert_eq!(asked[1..], [("cancel".to_owned(), json!(job)), ("received".to_owned(), json!(job))]);
    assert_eq!(wire::received(&dev.server, &proof(), "another"), Err(Refused::NotFound));
}

#[test]
fn each_refusal_of_take_is_told_apart() {
    let dev = Dev::new();
    for (status, body, refused) in [
        (402, r#"{"error":"no_credits","balance":-5}"#, Refused::NoCredits { balance: -5 }),
        (409, r#"{"error":"price_changed"}"#, Refused::PriceChanged),
        (429, r#"{"error":"too_many"}"#, Refused::TooMany),
        (503, r#"{"error":"closed"}"#, Refused::Closed),
    ] {
        dev.script("take", status, body);
        assert_eq!(wire::take(&dev.server, &new_job()), Err(refused), "{body}");
    }
}

#[test]
fn a_request_that_the_server_cannot_read_is_malformed() {
    let dev = Dev::new();
    for (status, body, expected) in [
        (400, r#"{"error":"bad_request"}"#, true),
        (400, r#"{"error":"not_a_licence"}"#, false),
        (404, "<html>", false),
        (500, r#"{"error":"failed"}"#, false),
    ] {
        dev.script("take", status, body);
        let refused = wire::take(&dev.server, &new_job()).unwrap_err();
        assert_eq!(wire::is_malformed(&refused), expected, "{status} {body}: {refused:?}");
    }
}

#[test]
fn a_busy_server_is_told_apart_from_every_other_answer() {
    let dev = Dev::new();
    let page = "<html>\r\n<head><title>429 Too Many Requests</title></head>\r\n</html>\r\n";
    for body in [r#"{"error":"busy"}"#, page] {
        for what in ["take", "start", "wait", "cancel", "received"] {
            dev.script(what, 429, body);
        }
        assert_eq!(wire::take(&dev.server, &new_job()), Err(Refused::Busy));
        assert_eq!(wire::start(&dev.server, &proof(), "j"), Err(Refused::Busy));
        assert_eq!(wire::wait(&dev.server, &proof(), &[seen("j", 1, 0)]), Err(Refused::Busy));
        assert_eq!(wire::cancel(&dev.server, &proof(), "j"), Err(Refused::Busy));
        assert_eq!(wire::received(&dev.server, &proof(), "j"), Err(Refused::Busy));
    }
    assert!(!Refused::Busy.offline());
}

#[test]
fn a_429_whose_body_cannot_be_read_is_a_lost_connection() {
    let url = raw("HTTP/1.1 429 X\r\nContent-Length: 900\r\n\r\n<html>".into());
    let server = url.split_once("/file").unwrap().0;
    assert!(wire::cancel(server, &proof(), "j").unwrap_err().offline());
}

#[test]
fn the_balance_comes_with_the_waits_and_then_the_prices() {
    let prices = r#"{"rev":1,"workers":[1],"starter":0,"keep_days":7,"consent":1,"rows":[],"packs":[]}"#;
    for (status, body, told) in [
        (200, r#"{"credits":7,"wait_s":[0,600]}"#, "Ok([0, 600] None) prices"),
        (200, r#"{"credits":7,"supply":{"workers":2}}"#, "Ok([] Some(2)) prices"),
        (200, r#"{"credits":7}"#, "Ok([] None) prices"),
        (503, r#"{"error":"closed"}"#, "Err(Closed) prices"),
        (429, "", "Err(Busy)"),
        (500, "", "Err(Unreachable(\"the server answered 500\"))"),
    ] {
        let (server, asked) = in_turn(vec![(status, body), (200, prices)]);
        let mut news = Vec::new();
        wire::ask_all(&server, &proof(), |one| {
            news.push(match one {
                wire::News::Balance(Ok(balance)) => {
                    format!("Ok({:?} {:?})", balance.wait_s, balance.supply("").map(|supply| supply.workers))
                }
                wire::News::Balance(Err(why)) => format!("Err({why:?})"),
                wire::News::Prices(prices) => prices.map(|_| "prices".to_owned()).unwrap(),
            });
        });
        assert_eq!(news.join(" "), told);
        let asked: Vec<_> = asked.try_iter().collect();
        assert_eq!(asked.len(), news.len());
        assert!(asked[0].starts_with("POST /v1/cloud/balance "));
        assert!(asked.get(1).is_none_or(|request| request.starts_with("GET /v1/cloud/prices ")));
    }
}

#[test]
fn a_view_brings_its_wait() {
    let dev = Dev::new();
    let mut answer = serde_json::to_value([view(0), view(0)]).unwrap();
    answer[0]["wait_s"] = json!(720);
    dev.script("wait", 200, answer.to_string());
    let views = wire::wait(&dev.server, &proof(), &[seen("j", 3, 0)]).unwrap();
    assert_eq!(views.iter().map(|view| view.wait_s).collect::<Vec<_>>(), [Some(720), None]);
}

/// Answers one request after the other; each request is told before its answer.
fn in_turn(answers: Vec<(u16, &'static str)>) -> (String, Receiver<String>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let server = format!("http://{}", listener.local_addr().unwrap());
    let (tell, asked_for) = channel();
    std::thread::spawn(move || {
        for (status, body) in answers {
            let (mut stream, _) = listener.accept().unwrap();
            let _ = tell.send(String::from_utf8(request(&mut stream)).unwrap());
            let length = body.len();
            write!(stream, "HTTP/1.1 {status} X\r\nContent-Length: {length}\r\nConnection: close\r\n\r\n{body}")
                .unwrap();
        }
    });
    (server, asked_for)
}

#[test]
fn wait_gives_the_views_it_got() {
    let dev = Dev::new();
    let views = vec![view(2), View { job: "k".into(), more: true, ..view(1) }];
    dev.script("wait", 200, serde_json::to_string(&views).unwrap());
    dev.script("wait", 200, "[]");
    let asked = [seen("j", 3, 0), seen("k", 2, 500)];
    assert_eq!(wire::wait(&dev.server, &proof(), &asked), Ok(views));
    assert_eq!(wire::wait(&dev.server, &proof(), &asked), Ok(vec![]));
    assert_eq!(dev.cloud().asked[0].1["seen"], serde_json::to_value(asked).unwrap());
}

#[test]
fn a_page_of_five_hundred_results_is_read() {
    let dev = Dev::new();
    let long = view(500);
    let text = serde_json::to_string(&long).unwrap();
    dev.script("start", 200, &text);
    dev.script("cancel", 200, &text);
    dev.script("wait", 200, format!("[{text}]"));
    assert_eq!(wire::start(&dev.server, &proof(), "j").as_ref(), Ok(&long));
    assert_eq!(wire::cancel(&dev.server, &proof(), "j").as_ref(), Ok(&long));
    assert_eq!(wire::wait(&dev.server, &proof(), &[seen("j", 3, 0)]), Ok(vec![long]));
    dev.script("wait", 200, " ".repeat(1024 * 1024 + 1));
    let refused = wire::wait(&dev.server, &proof(), &[]);
    assert_eq!(refused, Err(Refused::Unreachable("the reply is too large".into())));
}

#[test]
fn a_file_is_sent_with_its_length_and_progress() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (file, body) = (dir.path().join("v.zip"), content(3_000_000));
    std::fs::write(&file, &body).unwrap();
    let link = wire::take(&dev.server, &new_job()).unwrap().uploads.remove(1);
    let told = RefCell::new(vec![]);
    wire::put(&link.url, &file, &|sent| note(&told, sent)).unwrap();
    let cloud = dev.cloud();
    assert!(cloud.objects["job-r-1/in/v.zip"] == body);
    let (method, _, headers) = &cloud.transfers[0];
    assert_eq!((method.as_str(), headers["content-length"].to_str().unwrap()), ("PUT", "3000000"));
    let told = told.into_inner();
    assert!(told.len() > 2 && told.is_sorted(), "{told:?}");
    assert_eq!(told.last(), Some(&3_000_000));
}

#[test]
fn an_empty_file_is_sent_with_its_length() {
    let dev = Dev::new();
    let file = tempfile::NamedTempFile::new().unwrap();
    wire::put(&format!("{}/store/empty", dev.server), file.path(), &ignore).unwrap();
    assert_eq!(dev.cloud().transfers[0].2["content-length"].to_str().unwrap(), "0");
}

#[test]
fn a_refused_upload_is_no_lost_connection() {
    let file = tempfile::NamedTempFile::new().unwrap();
    for bytes in [5, 1_000_000, 20_000_000] {
        std::fs::write(file.path(), content(bytes)).unwrap();
        let refused = wire::put(&refusing(FORBIDDEN), file.path(), &ignore).unwrap_err();
        assert!(matches!(refused, Trouble::LinkRefused | Trouble::Ended), "{bytes}: {refused:?}");
        let lost = wire::put(NOWHERE, file.path(), &ignore).unwrap_err();
        assert!(matches!(lost, Trouble::Offline(_)), "{bytes}: {lost:?}");
    }
}

#[test]
fn a_file_that_cannot_be_read_is_no_lost_connection() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let link = format!("{}/store/a", dev.server);
    assert_eq!(wire::put(&link, dir.path(), &ignore), Err(Trouble::Unreadable));
    assert_eq!(wire::put(&link, &dir.path().join("none"), &ignore), Err(Trouble::Unreadable));
    let file = dir.path().join("shrinks");
    std::fs::write(&file, content(50_000_000)).unwrap();
    let shrink = |_| {
        std::fs::File::options().write(true).open(&file).unwrap().set_len(10).unwrap();
        true
    };
    assert_eq!(wire::put(&link, &file, &shrink), Err(Trouble::Unreadable));
    assert!(dev.cloud().objects.is_empty());
}

#[test]
fn an_upload_that_is_stopped_ends_the_connection() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/a", listener.local_addr().unwrap());
    let read = std::thread::spawn(move || {
        let (mut conn, _) = listener.accept().unwrap();
        let (mut chunk, mut read) = (vec![0; 64 * 1024], 0);
        while let Ok(n @ 1..) = conn.read(&mut chunk) {
            read += n;
        }
        read
    });
    let file = tempfile::NamedTempFile::new().unwrap();
    std::fs::write(file.path(), content(50_000_000)).unwrap();
    assert_eq!(wire::put(&url, file.path(), &|sent| sent < 100_000), Err(Trouble::Stopped));
    let read = read.join().unwrap();
    assert!(read < 50_000_000, "{read}");
}

#[test]
fn a_download_that_is_stopped_goes_on_later() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (dest, body) = (dir.path().join("a.wav"), content(3_000_000));
    let link = dev.holds("a", &body);
    assert_eq!(wire::get(&link, &dest, 3_000_000, &sha256(&body), &|_| false), Err(Trouble::Stopped));
    assert_eq!(files(dir.path()), ["a.wav.part"]);
    let held = std::fs::metadata(part(&dest)).unwrap().len();
    assert!(held > 0 && held < 3_000_000, "{held}");
    wire::get(&link, &dest, 3_000_000, &sha256(&body), &ignore).unwrap();
    assert_eq!(dev.ranges(), [None, Some(format!("bytes={held}-"))]);
    assert!(std::fs::read(&dest).unwrap() == body);
}

#[test]
fn each_trouble_is_told_apart_and_holds_no_link() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (file, dest) = (dir.path().join("in"), dir.path().join("out"));
    std::fs::write(&file, "voice").unwrap();
    let link = dev.holds("a", b"voice");
    let put = |url: &str| wire::put(url, &file, &ignore).unwrap_err();
    let get = |url: &str, dest: &Path| wire::get(url, dest, 5, &sha256(b"other"), &ignore).unwrap_err();
    let scripted = |status| {
        dev.script("store", status, "SECRET");
        dev.script("store", status, "SECRET");
        [put(&link), get(&link, &dest)]
    };
    let mut told = vec![];
    told.extend(scripted(403));
    told.extend(scripted(500));
    assert_eq!(told, [Trouble::LinkRefused, Trouble::LinkRefused, Trouble::Answered(500), Trouble::Answered(500)]);
    let lost = [put(NOWHERE), get(NOWHERE, &dest), get(&raw(String::new()), &dest)];
    assert!(lost.iter().all(|trouble| matches!(trouble, Trouble::Offline(_))), "{lost:?}");
    told.extend(lost);
    let foreign = "http://store.example.com/a?SECRET";
    let apart = [
        (put(foreign), Trouble::NotAllowed),
        (get(foreign, &dest), Trouble::NotAllowed),
        (get(&link, &dest), Trouble::NotTheFile),
        (get(&link, &dir.path().join("none/out")), Trouble::Unwritable),
        (wire::put(&link, dir.path(), &ignore).unwrap_err(), Trouble::Unreadable),
        (wire::put(&link, &file, &|_| false).unwrap_err(), Trouble::Stopped),
    ];
    for (trouble, expected) in apart {
        assert_eq!(trouble, expected);
        told.push(trouble);
    }
    told.extend([Trouble::Ended, Trouble::Failed]);
    for trouble in told {
        let text = format!("{trouble} {trouble:?}");
        assert!(!text.contains("SECRET") && !text.contains("127.0.0.1") && !text.contains("example"), "{text}");
    }
}

#[test]
fn a_file_is_fetched_whole() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (dest, body) = (dir.path().join("out-0000.wav"), content(300_000));
    let link = dev.holds("a", &body);
    std::fs::write(&dest, "an older file").unwrap();
    let told = RefCell::new(vec![]);
    wire::get(&link, &dest, 300_000, &sha256(&body), &|got| note(&told, got)).unwrap();
    assert!(std::fs::read(&dest).unwrap() == body);
    assert_eq!(files(dir.path()), ["out-0000.wav"]);
    assert_eq!(dev.ranges(), [None]);
    let told = told.into_inner();
    assert!(told.is_sorted() && told.last() == Some(&300_000), "{told:?}");
}

#[test]
fn a_download_goes_on_from_its_part_file() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (dest, body) = (dir.path().join("a.wav"), content(1_000));
    let link = dev.holds("a", &body);
    std::fs::write(part(&dest), &body[..100]).unwrap();
    let told = RefCell::new(vec![]);
    wire::get(&link, &dest, 1_000, &sha256(&body), &|got| note(&told, got)).unwrap();
    assert_eq!(dev.ranges(), [Some("bytes=100-".to_owned())]);
    assert_eq!(std::fs::read(&dest).unwrap(), body);
    assert_eq!(files(dir.path()), ["a.wav"]);
    assert!(told.borrow().iter().all(|got| *got > 100) && told.borrow().last() == Some(&1_000), "{told:?}");
}

#[test]
fn a_part_file_that_is_whole_is_not_fetched_again() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (dest, body) = (dir.path().join("a.wav"), content(1_000));
    let link = dev.holds("a", &body);
    std::fs::write(part(&dest), &body).unwrap();
    wire::get(&link, &dest, 1_000, &sha256(&body), &ignore).unwrap();
    assert_eq!(std::fs::read(&dest).unwrap(), body);
    assert!(dev.ranges().is_empty());
}

#[test]
fn a_file_is_whole_only_with_its_length_and_content() {
    let dir = tempfile::tempdir().unwrap();
    let (file, body) = (dir.path().join("a.wav"), content(100_000));
    let is_whole = |bytes: &[u8]| {
        std::fs::write(&file, bytes).unwrap();
        wire::is_whole(&file, 100_000, &sha256(&body).to_uppercase()).unwrap()
    };
    let mut changed = body.clone();
    changed[99_999] ^= 1;
    assert_eq!([is_whole(&body), is_whole(&changed), is_whole(&body[..99_999])], [true, false, false]);
    assert_eq!(files(dir.path()), ["a.wav"]);
    assert!(wire::is_whole(&dir.path().join("none"), 1, "").is_err());
}

#[test]
fn a_download_starts_again_when_its_part_file_is_of_no_use() {
    let body = content(1_000);
    for (ignores_range, held, asked) in [(true, 100, Some("bytes=100-".to_owned())), (false, 1_001, None)] {
        let dev = Dev::new();
        let dir = tempfile::tempdir().unwrap();
        let dest = dir.path().join("a.wav");
        let link = dev.holds("a", &body);
        dev.cloud().ignores_range = ignores_range;
        std::fs::write(part(&dest), content(held)).unwrap();
        wire::get(&link, &dest, 1_000, &sha256(&body), &ignore).unwrap();
        assert_eq!(std::fs::read(&dest).unwrap(), body);
        assert_eq!(dev.ranges(), [asked]);
    }
}

#[test]
fn a_download_that_is_cut_keeps_its_part_file() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (dest, body) = (dir.path().join("a.txt"), "0123456789");
    let cut = raw(format!("HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n{}", &body[..4]));
    let failed = wire::get(&cut, &dest, 10, &sha256(body.as_bytes()), &ignore).unwrap_err();
    assert!(matches!(failed, Trouble::Offline(_)), "{failed:?}");
    assert_eq!(files(dir.path()), ["a.txt.part"]);
    let link = dev.holds("a", body.as_bytes());
    wire::get(&link, &dest, 10, &sha256(body.as_bytes()), &ignore).unwrap();
    assert_eq!(dev.ranges(), [Some("bytes=4-".to_owned())]);
    assert_eq!(std::fs::read_to_string(&dest).unwrap(), body);
}

#[test]
fn a_download_with_a_wrong_checksum_leaves_nothing() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let dest = dir.path().join("a.wav");
    let body = content(1_000);
    let link = dev.holds("a", &body);
    for (held, bytes, sha) in [
        (0, 1_000, sha256(b"another")),
        (100, 1_000, sha256(b"another")),
        (1_000, 1_000, sha256(b"another")),
        (0, 999, sha256(&body[..999])),
        (0, 1_001, sha256(&body)),
        (1_000, 1_001, sha256(&body)),
    ] {
        if held > 0 {
            std::fs::write(part(&dest), &body[..held]).unwrap();
        }
        let got = wire::get(&link, &dest, bytes, &sha, &ignore);
        assert_eq!(got, Err(Trouble::NotTheFile), "{held} {bytes}");
        assert!(files(dir.path()).is_empty(), "{held} {bytes}");
    }
}

#[test]
fn a_link_that_ran_out_keeps_what_was_fetched() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let dest = dir.path().join("a.wav");
    let link = dev.holds("a", &content(1_000));
    std::fs::write(part(&dest), content(100)).unwrap();
    dev.script("store", 403, "<Error>expired</Error>");
    let answer = wire::get(&link, &dest, 1_000, &sha256(&content(1_000)), &ignore);
    assert_eq!(answer, Err(Trouble::LinkRefused));
    assert_eq!(std::fs::read(part(&dest)).unwrap(), content(100));
}

#[test]
fn a_link_that_is_not_https_is_refused() {
    let dir = tempfile::tempdir().unwrap();
    let (file, dest) = (dir.path().join("in"), dir.path().join("out"));
    std::fs::write(&file, "voice").unwrap();
    for link in ["http://store.example.com/a", "http://192.0.2.1/a", "ftp://127.0.0.1/a", "file:///etc/hosts", "a"] {
        assert_eq!(wire::put(link, &file, &ignore), Err(Trouble::NotAllowed), "{link}");
        let got = wire::get(link, &dest, 5, &sha256(b"voice"), &ignore);
        assert_eq!(got, Err(Trouble::NotAllowed), "{link}");
    }
    assert_eq!(files(dir.path()), ["in"]);
}

#[test]
fn a_redirect_is_not_followed() {
    let dev = Dev::new();
    let dir = tempfile::tempdir().unwrap();
    let (file, dest) = (dir.path().join("in"), dir.path().join("out"));
    std::fs::write(&file, "voice").unwrap();
    let to = dev.holds("a", b"voice");
    let redirect = || raw(format!("HTTP/1.1 307 X\r\nLocation: {to}\r\nContent-Length: 0\r\n\r\n"));
    assert_eq!(wire::put(&redirect(), &file, &ignore), Err(Trouble::Answered(307)));
    let got = wire::get(&redirect(), &dest, 5, &sha256(b"voice"), &ignore);
    assert_eq!(got, Err(Trouble::Answered(307)));
    assert!(!dest.exists() && dev.cloud().transfers.is_empty());
}

#[test]
fn a_volume_that_cannot_sync_does_not_fail_the_write() {
    let system = |code| Err(io::Error::from_raw_os_error(code));
    let cannot: &[i32] = if cfg!(target_os = "macos") {
        &[22, 25, 45, 102]
    } else if cfg!(unix) {
        &[22, 25, 95]
    } else {
        &[1, 50]
    };
    for code in cannot {
        assert!(written(system(*code)).is_ok(), "{code}");
    }
    assert!(written(Err(io::ErrorKind::Unsupported.into())).is_ok());
    // An I/O error, and a full disk.
    for code in if cfg!(unix) { [5, 28] } else { [1117, 112] } {
        assert!(written(system(code)).is_err(), "{code}");
    }
}

#[test]
fn a_transfer_in_which_nothing_moves_ends() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/a", listener.local_addr().unwrap());
    let dir = tempfile::tempdir().unwrap();
    let (file, dest) = (dir.path().join("in"), dir.path().join("out"));
    std::fs::write(&file, "voice").unwrap();
    let quiet = Duration::from_millis(200);
    let started = std::time::Instant::now();
    let silent = Err(Trouble::Offline(REQUEST_TIMED_OUT));
    assert_eq!(put_within(&url, &file, quiet, &|_| true), silent);
    assert_eq!(get_within(&url, &dest, (5, ""), quiet, &|_| true), silent);
    assert!(started.elapsed() < Duration::from_secs(10));
}

#[test]
fn a_slow_transfer_goes_on_for_longer_than_the_silence_that_ends_one() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/a", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        let (mut conn, _) = listener.accept().unwrap();
        let _ = conn.read(&mut [0; 8192]);
        conn.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\n").unwrap();
        for _ in 0..8 {
            std::thread::sleep(Duration::from_millis(250));
            conn.write_all(b"a").unwrap();
        }
    });
    let dir = tempfile::tempdir().unwrap();
    let sum = "1F3CE40415A2081FA3EEE75FC39FFF8E56C22270D1A978A7249B592DCEBD20B4";
    let got = get_within(&url, &dir.path().join("out"), (8, sum), Duration::from_secs(1), &|_| true);
    assert_eq!(got, Ok(()));
}

#[test]
fn only_a_name_of_the_agreed_letters_is_plain() {
    let longest = "a".repeat(120);
    for name in ["out-0000.wav", "out-0001.result.json", "out-0000.done.json", "out-0000.mimvoice", "book.m4b"] {
        assert!(is_plain_name(name), "{name}");
    }
    assert!(is_plain_name(&longest) && !is_plain_name(&format!("{longest}a")));
    for name in [
        "", ".", "..", "../x", "a/b", "/a", r"a\b", r"..\x", "C:x", "a:b", ".env", "a..b", "a.", "a\0", "a\n", "a b",
        "é.wav", "a*",
    ] {
        assert!(!is_plain_name(name), "{name:?}");
    }
}

#[test]
fn a_result_has_no_name_of_the_apps_own_files() {
    for name in ["out-0000.wav", "out-0001.result.json", "out-0000.done.json", "out-0000.mimvoice", "book.m4b"] {
        assert!(is_result_name(name), "{name}");
    }
    for name in [
        "recipe.json",
        "recordings.json",
        "media.json",
        "media.mp4",
        "placed.json",
        "details.json",
        "voice-0.mimvoice",
        "data-00.wav",
        "out-0000.wav.part",
        "book.m4b.part",
        "out-0000.exe",
        "out-0000",
        "Out-0000.wav",
        "out-../x",
    ] {
        assert!(!is_result_name(name), "{name}");
    }
}
