use crate::engine::path::{FullPath, sync_file};
use chrono::{DateTime, Local};
use serde_json::{Value, json};
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

const SIDECAR: &str = "result.json";
/// The start of the name of the note in a work folder that says where a sound of it was put.
const LANDED: &str = "landed-";
/// The start of the comment in generated speech, the engine's `AI_TAG`.
pub const AI_TAG: &str = "AI-generated with Mimvox";
/// The engine's `PAUSE_PARAGRAPH_MS`: a part ends at a line end, and the engine adds no pause to the end of a sound.
const PAUSE_MS: u64 = 480;
const PCM: u16 = 1;
const LARGEST_LIST: u32 = 1 << 20;
/// The samples of one WAV. Its size in 32 bits counts the header too, which is shorter than two of the largest lists.
pub const MOST_BYTES: u64 = (u32::MAX - 2 * LARGEST_LIST) as u64 - 1;

/// Held from the choice of a name in `outputs` until both files have it.
pub(super) static PLACING: Mutex<()> = Mutex::new(());

/// Puts Speak results, each a sound and its sidecar, into `<data>/outputs` under a free time-stamp name; several are the
/// pieces of one result. All of them or, after an error, none: the sounds are where they were.
pub fn speak_results(
    data: &FullPath,
    files: &[(PathBuf, PathBuf)],
    now: DateTime<Local>,
) -> io::Result<Vec<(FullPath, FullPath)>> {
    let mut results = Vec::new();
    for (audio, sidecar) in files {
        let ext = audio.extension().and_then(|ext| ext.to_str()).ok_or(io::ErrorKind::InvalidData)?;
        results.push((FullPath::full(audio)?, FullPath::full(sidecar)?, ext, read_sidecar(sidecar)?));
    }
    let outputs = data.join("outputs");
    outputs.create_dir_all()?;
    let _one_at_a_time = PLACING.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
    let stamp = now.format("%Y%m%d_%H%M%S").to_string();
    // Another copy of the app has no part in this lock.
    let mut tries = 0..10;
    loop {
        let mut placed = Vec::new();
        let end = free(&outputs, &stamp, files.len()).iter().zip(&mut results).try_for_each(
            |(name, (audio, sidecar, ext, about))| {
                placed.push(place_as(&outputs.child(format!("{name}.{ext}"))?, &outputs, audio, sidecar, about)?);
                io::Result::Ok(())
            },
        );
        let Err(e) = end else { return Ok(placed) };
        for ((sound, beside), (audio, ..)) in placed.iter().zip(&results) {
            take_back(sound, beside, audio);
        }
        if e.kind() != io::ErrorKind::AlreadyExists || tries.next().is_none() {
            return Err(e);
        }
    }
}

/// A dub in the results folder.
pub struct Dub {
    pub sound: FullPath,
    pub video: Option<FullPath>,
}

/// Puts a dub into `<data>/outputs` as the engine names a local one, under a free name of the cloud: its sound, its video
/// if there is one, and `about` as its sidecar. All of them or, after an error, none: the files are where they were.
pub fn dub_result(
    data: &FullPath,
    sound: &FullPath,
    video: Option<&FullPath>,
    about: &Value,
    now: DateTime<Local>,
) -> io::Result<Dub> {
    fn ext(file: &FullPath) -> io::Result<&str> {
        Ok(file.extension().and_then(|ext| ext.to_str()).ok_or(io::ErrorKind::InvalidData)?)
    }
    let sound_ext = ext(sound)?;
    let video = video.map(|video| Ok::<_, io::Error>((video, ext(video)?))).transpose()?;
    let outputs = data.join("outputs");
    outputs.create_dir_all()?;
    let _one_at_a_time = PLACING.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
    let stamp = now.format("edit_%Y%m%d_%H%M%S").to_string();
    let mut about = about.clone();
    let mut tries = 0..10;
    loop {
        let name = free(&outputs, &stamp, 1).remove(0);
        let beside = video.map(|(from, ext)| Ok::<_, io::Error>((from, outputs.child(format!("{name}.{ext}"))?)));
        let beside = beside.transpose()?;
        about["video_path"] = match &beside {
            Some((_, to)) => serde_json::to_value(to.plain()?)?,
            None => Value::Null,
        };
        let mut put = || {
            let to = outputs.child(format!("{name}.{sound_ext}"))?;
            let (placed, sidecar) = place_as(&to, &outputs, sound, sound, &mut about)?;
            let Some((from, to)) = &beside else { return Ok(placed) };
            if let Err(e) = put_new(from, to) {
                take_back(&placed, &sidecar, sound);
                return Err(e);
            }
            outputs.sync_names();
            Ok(placed)
        };
        match put() {
            Ok(sound) => return Ok(Dub { sound, video: beside.map(|(_, to)| to) }),
            Err(e) if e.kind() != io::ErrorKind::AlreadyExists || tries.next().is_none() => return Err(e),
            Err(_) => {}
        }
    }
}

fn landing(sound: &FullPath) -> io::Result<FullPath> {
    let name = sound.file_name().unwrap_or_default().to_string_lossy();
    Ok(sound.with_file_name(format!("{LANDED}{name}.json"))?)
}

/// Where this sound of a work folder is in the results folder, with its sidecar: the app can end before the queue's file
/// has the result.
pub fn landed(sound: &FullPath) -> Option<(FullPath, Value)> {
    let note = landing(sound).ok()?.read().ok()?;
    let about: Value = serde_json::from_slice(&note).ok()?;
    let is_here = |key: &str| about[key].as_str().is_none_or(|path| Path::new(path).is_file());
    let sound = FullPath::full(about["path"].as_str()?).ok()?;
    let beside = sound.with_file_name(sound.with_extension(SIDECAR).file_name()?).ok()?;
    let is_ours = beside.read().is_ok_and(|now| now == note);
    (is_ours && is_here("path") && is_here("video_path")).then_some((sound, about))
}

/// [`landed`] of the sound in `folder` whose name starts with `stem`.
pub fn landed_as(folder: &FullPath, stem: &str) -> Option<(FullPath, Value)> {
    let names = folder.read_dir().ok()?.filter_map(|(_, entry)| entry.file_name().into_string().ok());
    let sound = |name: String| Some(name.strip_prefix(LANDED)?.strip_suffix(".json")?.to_owned());
    names.filter_map(sound).filter(|name| name.starts_with(stem)).find_map(|name| landed(&folder.child(name).ok()?))
}

/// The sound has two names when its first one, `from`, could not be removed.
fn take_back(sound: &FullPath, sidecar: &FullPath, from: &FullPath) {
    if from.is_file() || moved(sound, from).is_ok() {
        let _ = sidecar.remove_file();
        let _ = sound.remove_file();
    }
}

fn place_as(
    sound: &Path,
    outputs: &FullPath,
    audio: &FullPath,
    sidecar: &FullPath,
    about: &mut Value,
) -> io::Result<(FullPath, FullPath)> {
    let sound = FullPath::full(sound)?;
    about["path"] = serde_json::to_value(sound.plain()?)?;
    let beside = outputs.child(sound.with_extension(SIDECAR).file_name().unwrap_or_default())?;
    let own = sidecar.with_file_name("placed.json")?;
    let details = serde_json::to_vec_pretty(about)?;
    // Only a crash needs it: without it the result is put in place all the same.
    if let Err(e) = landing(audio).and_then(|note| note.write_synced(&details)) {
        eprintln!("mimvox: where a result goes was not noted: {e}");
    }
    own.write_synced(&details)?;
    // Before the sound: the engine lists a sound without a sidecar as a file of unknown origin.
    put_new(&own, &beside)?;
    if let Err(e) = put_new(audio, &sound) {
        let _ = beside.remove_file();
        return Err(e);
    }
    // The server deletes its copy once the app has the result.
    outputs.sync_names();
    Ok((sound, beside))
}

/// Moves the file, and never onto another one: `AlreadyExists`.
pub(super) fn put_new(from: &FullPath, to: &FullPath) -> io::Result<()> {
    match std::fs::hard_link(from, to) {
        Ok(()) => {
            let _ = from.remove_file();
            Ok(())
        }
        Err(e) if matches!(e.kind(), io::ErrorKind::AlreadyExists | io::ErrorKind::NotFound) => Err(e),
        // exFAT and some network volumes have no hard links, and the results folder can be a link to another drive.
        Err(_) => put_into_empty(from, to),
    }
}

/// [`put_new`] without a hard link: an empty file takes the name first.
fn put_into_empty(from: &FullPath, to: &FullPath) -> io::Result<()> {
    drop(to.open_with(File::options().write(true).create_new(true))?);
    moved(from, to).inspect_err(|_| {
        let _ = to.remove_file();
    })
}

/// A rename does not reach another drive.
fn moved(from: &FullPath, to: &FullPath) -> io::Result<()> {
    from.rename(to).or_else(|_| {
        from.copy_whole(to)?;
        sync_file(&File::options().write(true).open(to)?)?;
        let _ = from.remove_file();
        Ok(())
    })
}

/// Free with any extension: the engine takes files of one stem for one result. Its own names are `stamp` and `stamp_2`,
/// so it never writes over one of these.
fn free(dir: &Path, stamp: &str, count: usize) -> Vec<String> {
    let taken: Vec<String> = std::fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.file_name().to_string_lossy().to_lowercase())
        .collect();
    let is_free = |name: &String| !taken.iter().any(|taken| taken.starts_with(&format!("{}.", name.to_lowercase())));
    let digits = count.to_string().len();
    let mut n = 1;
    loop {
        let names: Vec<String> = match count {
            1 => vec![format!("{stamp}-{n}")],
            _ => (1..=count).map(|at| format!("{stamp}-{n} {at:0digits$} of {count}")).collect(),
        };
        if names.iter().all(is_free) {
            return names;
        }
        n += 1;
    }
}

/// A whole 16-bit PCM WAV.
struct Wav {
    path: PathBuf,
    rate: u32,
    channels: u16,
    tag: Option<String>,
    /// Where the samples begin, and their bytes.
    at: u64,
    bytes: u64,
}

fn invalid(path: &Path, what: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, format!("{}: {what}", path.display()))
}

fn next<const N: usize>(file: &mut File) -> io::Result<[u8; N]> {
    let mut bytes = [0; N];
    file.read_exact(&mut bytes)?;
    Ok(bytes)
}

impl Wav {
    fn open(path: &Path) -> io::Result<Wav> {
        Wav::read(path).map_err(|e| match e.kind() {
            io::ErrorKind::UnexpectedEof => invalid(path, "the file is cut off"),
            _ => e,
        })
    }

    fn read(path: &Path) -> io::Result<Wav> {
        let mut file = File::open(path)?;
        let end = file.metadata()?.len();
        let (riff, size, wave) = (next(&mut file)?, u32::from_le_bytes(next(&mut file)?), next(&mut file)?);
        if (&riff, &wave) != (b"RIFF", b"WAVE") || u64::from(size) + 8 != end {
            return Err(invalid(path, "not a WAV, or not all of it"));
        }
        let (mut format, mut samples, mut tag) = (None, None, None);
        let mut at = 12;
        while at < end {
            file.seek(SeekFrom::Start(at))?;
            let (name, size) = (next::<4>(&mut file)?, u32::from_le_bytes(next(&mut file)?));
            let start = at + 8;
            at = start + u64::from(size) + u64::from(size % 2);
            if start + u64::from(size) > end {
                return Err(io::ErrorKind::UnexpectedEof.into());
            }
            match &name {
                b"fmt " => format = Some(next::<16>(&mut file)?),
                b"data" => samples = Some((start, u64::from(size))),
                b"LIST" if size <= LARGEST_LIST => {
                    let mut list = vec![0; size as usize];
                    file.read_exact(&mut list)?;
                    tag = tag.or(comment_in(&list));
                }
                _ => {}
            }
        }
        let (Some(format), Some((at, bytes))) = (format, samples) else {
            return Err(invalid(path, "a WAV without its format or its samples"));
        };
        let short = |at: usize| u16::from_le_bytes([format[at], format[at + 1]]);
        let (kind, channels, block, bits) = (short(0), short(2), short(12), short(14));
        let rate = u32::from_le_bytes([format[4], format[5], format[6], format[7]]);
        let is_sound = channels > 0 && rate > 0 && rate.checked_mul(block.into()).is_some();
        if (kind, bits) != (PCM, 16) || !is_sound || u32::from(block) != u32::from(channels) * 2 {
            return Err(invalid(path, "not 16-bit PCM"));
        }
        if bytes == 0 || bytes % u64::from(block) != 0 {
            return Err(invalid(path, "no whole samples"));
        }
        Ok(Wav { path: path.to_path_buf(), rate, channels, tag, at, bytes })
    }

    fn block(&self) -> u64 {
        u64::from(self.channels) * 2
    }

    fn pause(&self) -> u64 {
        u64::from(self.rate) * PAUSE_MS / 1000 * self.block()
    }

    fn seconds(&self, bytes: u64) -> f64 {
        (bytes / self.block()) as f64 / f64::from(self.rate)
    }

    /// The header for `bytes` of samples, as the engine writes it.
    fn header(&self, bytes: u32) -> Vec<u8> {
        let mut head = [b"WAVEfmt ".as_slice(), &16_u32.to_le_bytes(), &PCM.to_le_bytes()].concat();
        head.extend(self.channels.to_le_bytes());
        head.extend(self.rate.to_le_bytes());
        head.extend((self.rate * u32::from(self.channels) * 2).to_le_bytes());
        head.extend((self.channels * 2).to_le_bytes());
        head.extend(16_u16.to_le_bytes());
        if let Some(tag) = &self.tag {
            let mut text = [tag.as_bytes(), &[0]].concat();
            text.resize(text.len().next_multiple_of(2), 0);
            head.extend(b"LIST");
            head.extend((text.len() as u32 + 12).to_le_bytes());
            head.extend(b"INFOICMT");
            head.extend((text.len() as u32).to_le_bytes());
            head.extend(text);
        }
        head.extend(b"data");
        head.extend(bytes.to_le_bytes());
        [b"RIFF".as_slice(), &(head.len() as u32).saturating_add(bytes).to_le_bytes(), &head].concat()
    }
}

fn comment_in(list: &[u8]) -> Option<String> {
    let mut rest = list.strip_prefix(b"INFO")?;
    while let Some((head, after)) = rest.split_first_chunk::<8>() {
        let [a, b, c, d, size @ ..] = *head;
        let size = u32::from_le_bytes(size) as usize;
        if [a, b, c, d] == *b"ICMT" {
            let text = after.get(..size)?.split(|byte| *byte == 0).next()?;
            return Some(String::from_utf8_lossy(text).into_owned());
        }
        rest = after.get(size.checked_add(size % 2)?..)?;
    }
    None
}

/// The parts, once all of them can be one file.
fn matching(parts: &[PathBuf]) -> io::Result<Vec<Wav>> {
    let wavs = parts.iter().map(|part| Wav::open(part)).collect::<io::Result<Vec<_>>>()?;
    let first = wavs.first().ok_or(io::ErrorKind::InvalidData)?;
    let is_other = |wav: &&Wav| (wav.rate, wav.channels, &wav.tag) != (first.rate, first.channels, &first.tag);
    match wavs.iter().find(is_other) {
        Some(other) => Err(invalid(&other.path, "not like the first part")),
        None => Ok(wavs),
    }
}

/// The samples and the pauses between the parts, which a WAV counts in 32 bits.
fn bytes_of_all(wavs: &[Wav]) -> io::Result<u32> {
    let pauses = wavs.iter().skip(1).map(Wav::pause).sum::<u64>();
    let all = wavs.iter().map(|wav| wav.bytes).sum::<u64>() + pauses;
    u32::try_from(all).ok().filter(|_| all <= MOST_BYTES).ok_or(io::ErrorKind::FileTooLarge.into())
}

/// The parts of each file that [`join_wavs`] can make with at most `most` bytes of samples: as many as fit, in order.
pub fn pieces(parts: &[PathBuf], most: u64) -> io::Result<Vec<Range<usize>>> {
    let (mut pieces, mut bytes): (Vec<Range<usize>>, u64) = (Vec::new(), 0);
    for (at, wav) in matching(parts)?.iter().enumerate() {
        if wav.bytes > most {
            return Err(io::ErrorKind::FileTooLarge.into());
        }
        let longer = bytes + wav.pause() + wav.bytes;
        match pieces.last_mut().filter(|_| longer <= most) {
            Some(last) => (last.end, bytes) = (at + 1, longer),
            None => {
                pieces.push(at..at + 1);
                bytes = wav.bytes;
            }
        }
    }
    Ok(pieces)
}

/// One WAV from parts that are all 16-bit PCM with one rate, one channel count and one comment; the seconds it holds.
/// Between two parts is the pause that the engine makes at a line end.
pub fn join_wavs(parts: &[PathBuf], dest: &Path) -> io::Result<f32> {
    let wavs = matching(parts)?;
    let (first, pause, bytes) = (&wavs[0], wavs[0].pause(), bytes_of_all(&wavs)?);
    let header = first.header(bytes);
    let dest = FullPath::full(dest)?;
    let part = dest.with_file_name(format!("{}.part", dest.file_name().unwrap_or_default().to_string_lossy()))?;
    let write = || {
        let mut out = part.create()?;
        out.write_all(&header)?;
        for (at, wav) in wavs.iter().enumerate() {
            if at > 0 {
                io::copy(&mut io::repeat(0).take(pause), &mut out)?;
            }
            let mut file = File::open(&wav.path)?;
            file.seek(SeekFrom::Start(wav.at))?;
            if io::copy(&mut file.take(wav.bytes), &mut out)? != wav.bytes {
                return Err(invalid(&wav.path, "the file became shorter"));
            }
        }
        sync_file(&out)?;
        drop(out);
        part.rename(&dest)
    };
    write().inspect_err(|_| {
        let _ = part.remove_file();
    })?;
    Ok(first.seconds(bytes.into()) as f32)
}

pub fn comment(wav: &Path) -> io::Result<Option<String>> {
    Ok(Wav::open(wav)?.tag)
}

fn thousandths(seconds: f64) -> f64 {
    (seconds * 1000.0).round() / 1000.0
}

pub fn read_sidecar(path: &Path) -> io::Result<Value> {
    let about: Value = serde_json::from_slice(&FullPath::full(path)?.read()?)?;
    if about.is_object() { Ok(about) } else { Err(invalid(path, "not a sidecar")) }
}

/// Part 0's sidecar for the whole: its duration becomes `duration_s`, its text the whole text.
pub fn joined_sidecar(first: &Path, duration_s: f32, text: &str) -> io::Result<Value> {
    let mut about = read_sidecar(first)?;
    about["duration_s"] = json!(thousandths(duration_s.into()));
    about["text"] = json!(text);
    // It names the first part's own file.
    about.as_object_mut().map(|about| about.remove("sha256"));
    Ok(about)
}

/// [`joined_sidecar`] of the parts that [`join_wavs`] joins to `duration_s`, with the lines of all of them at their
/// place in the whole and the time all of them took.
pub fn sidecar_of_all(parts: &[PathBuf], sidecars: &[PathBuf], duration_s: f32, text: &str) -> io::Result<Value> {
    let mut about = joined_sidecar(sidecars.first().ok_or(io::ErrorKind::InvalidData)?, duration_s, text)?;
    let (mut lines, mut elapsed_s, mut start) = (Some(Vec::new()), Some(0.0), 0);
    let mut lacking = Vec::new();
    for (wav, sidecar) in matching(parts)?.iter().zip(sidecars) {
        let part = read_sidecar(sidecar)?;
        lines = lines.zip(lines_from(&part, wav.seconds(start))).map(|(all, more)| [all, more].concat());
        elapsed_s = elapsed_s.zip(part["elapsed_s"].as_f64()).map(|(all, more)| all + more);
        start += wav.bytes + wav.pause();
        lacking.extend(unsaid(&part));
    }
    if let Some(elapsed_s) = elapsed_s {
        about["elapsed_s"] = json!(thousandths(elapsed_s));
    }
    if !lacking.is_empty() {
        about["unsaid"] = json!(lacking);
    }
    // The engine takes the lines for all that is spoken; without any it finds them from the text.
    match lines {
        Some(lines) => about["segments"] = json!(lines),
        None => drop(about.as_object_mut().and_then(|about| about.remove("segments"))),
    }
    Ok(about)
}

/// The texts whose speech may lack words. An older worker names none.
pub fn unsaid(about: &Value) -> Vec<String> {
    about["unsaid"].as_array().into_iter().flatten().filter_map(Value::as_str).map(str::to_owned).collect()
}

fn lines_from(about: &Value, start: f64) -> Option<Vec<Value>> {
    let moved = |line: &Value| {
        let mut line = line.clone();
        for edge in ["start", "end"] {
            let at = line.get(edge)?.as_f64()?;
            line[edge] = json!(thousandths(at + start));
        }
        Some(line)
    };
    about["segments"].as_array()?.iter().map(moved).collect()
}

/// A WAV as the engine writes it, with `tag` as its comment.
#[cfg(test)]
pub(in crate::ui) fn test_wav(rate: u32, channels: u16, tag: Option<&str>, samples: &[i16]) -> Vec<u8> {
    let data: Vec<u8> = samples.iter().flat_map(|sample| sample.to_le_bytes()).collect();
    let block = channels * 2;
    let mut chunks = [b"WAVEfmt ".as_slice(), &16_u32.to_le_bytes(), &1_u16.to_le_bytes()].concat();
    chunks.extend(channels.to_le_bytes());
    chunks.extend([rate.to_le_bytes(), (rate * u32::from(block)).to_le_bytes()].concat());
    chunks.extend([block.to_le_bytes(), 16_u16.to_le_bytes()].concat());
    if let Some(tag) = tag {
        let text = format!("{tag}{}", if tag.len() % 2 == 0 { "\0\0" } else { "\0" });
        let size = text.len() as u32;
        chunks.extend([b"LIST".as_slice(), &(size + 12).to_le_bytes(), b"INFOICMT", &size.to_le_bytes()].concat());
        chunks.extend(text.as_bytes());
    }
    chunks.extend([b"data".as_slice(), &(data.len() as u32).to_le_bytes(), &data].concat());
    [b"RIFF".as_slice(), &(chunks.len() as u32).to_le_bytes(), &chunks].concat()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::queue::store::Folder;
    use chrono::TimeZone;

    fn noon() -> DateTime<Local> {
        Local.with_ymd_and_hms(2026, 12, 22, 12, 5, 9).unwrap()
    }

    fn speak_result(
        data: &FullPath,
        audio: &Path,
        sidecar: &Path,
        now: DateTime<Local>,
    ) -> io::Result<(FullPath, FullPath)> {
        Ok(speak_results(data, &[(audio.into(), sidecar.into())], now)?.remove(0))
    }

    fn made(folder: &FullPath) -> (FullPath, FullPath) {
        let (audio, sidecar) = (folder.join("out-0000.mp3"), folder.join("out-0000.result.json"));
        audio.write("sound").unwrap();
        let about = json!({ "kind": "speak", "path": "/worker/outputs/20261222_110000.mp3", "duration_s": 3.5 });
        sidecar.write(about.to_string()).unwrap();
        (audio, sidecar)
    }

    #[test]
    fn a_result_and_its_sidecar_get_one_time_stamp_name() {
        let folder = Folder::new("speak-result");
        let data = folder.dir();
        let (audio, sidecar) = made(&data);
        let (sound, beside) = speak_result(&data, &audio, &sidecar, noon()).unwrap();
        assert_eq!(sound, data.join("outputs/20261222_120509-1.mp3"));
        assert_eq!(beside, data.join("outputs/20261222_120509-1.result.json"));
        assert_eq!(sound.read_to_string().unwrap(), "sound");
        let about: Value = serde_json::from_slice(&beside.read().unwrap()).unwrap();
        assert_eq!((&about["path"], &about["duration_s"]), (&json!(sound), &json!(3.5)));
        assert_eq!(data.join("outputs").read_dir().unwrap().count(), 2, "nothing else is left");
    }

    #[test]
    fn the_engine_never_picks_the_name_of_a_cloud_result() {
        let engine = include_str!("../../../../../engine/src/mimvox_engine/naming.py");
        for names in ["stem = prefix + time.strftime(\"%Y%m%d_%H%M%S\")", "chain([stem], (f\"{stem}_{n}\" for"] {
            assert!(engine.contains(names), "{names}");
        }
        let folder = Folder::new("speak-engine");
        for count in [1, 3] {
            let names = free(&folder.dir(), "20261222_120509", count);
            assert!(names.len() == count && names.iter().all(|name| name.starts_with("20261222_120509-")));
        }
    }

    /// The files of a dub as they came, in a folder of their own.
    fn came(data: &FullPath, video: bool) -> (Value, FullPath, Option<FullPath>) {
        let own = data.join("away/7");
        own.create_dir_all().unwrap();
        let (sound, picture) = (own.join("out-0000.mp3"), own.join("out-0000.mp4"));
        sound.write("sound").unwrap();
        picture.write("picture").unwrap();
        let about = json!({ "kind": "redub", "path": "/w/redub_1.mp3", "video_path": "/w/redub_1.mp4", "to": "cs" });
        (about, sound, video.then_some(picture))
    }

    #[test]
    fn a_finished_dub_lands_where_a_local_one_does() {
        // `media.save_result` with the prefix of a dub, then the video and the sidecar beside it with the same stem.
        let engine = include_str!("../../../../../engine/src/mimvox_engine/redub/handlers.py");
        assert!(engine.contains("media.save_result, data, final, render.SR, media.EDIT_PREFIX"));
        assert!(include_str!("../../../../../engine/src/mimvox_engine/media.py").contains("EDIT_PREFIX = \"edit_\""));
        for video in [true, false] {
            let folder = Folder::new("dub-result");
            let data = folder.dir();
            let (about, sound, picture) = came(&data, video);
            let placed = dub_result(&data, &sound, picture.as_ref(), &about, noon()).unwrap();
            let outputs = data.join("outputs");
            assert_eq!(placed.sound, outputs.join("edit_20261222_120509-1.mp3"));
            assert_eq!(placed.video, video.then(|| outputs.join("edit_20261222_120509-1.mp4")));
            assert_eq!(placed.sound.read_to_string().unwrap(), "sound");
            let beside = outputs.join("edit_20261222_120509-1.result.json").read().unwrap();
            let about: Value = serde_json::from_slice(&beside).unwrap();
            assert_eq!((&about["path"], &about["video_path"]), (&json!(placed.sound), &json!(placed.video)));
            assert_eq!(about["to"], "cs");
            assert_eq!(names(&outputs).len(), if video { 3 } else { 2 });
        }
    }

    #[test]
    fn a_dub_never_takes_the_name_of_another_result() {
        let folder = Folder::new("dub-taken");
        let data = folder.dir();
        data.join("outputs").create_dir_all().unwrap();
        let local = ["edit_20261222_120509.mp4", "edit_20261222_120509-1.webm", "20261222_120509-2.mp3"];
        local.iter().for_each(|name| data.join("outputs").child(name).unwrap().write("local").unwrap());
        let (about, sound, picture) = came(&data, true);
        let placed = dub_result(&data, &sound, picture.as_ref(), &about, noon()).unwrap();
        assert_eq!(placed.sound.file_name().unwrap(), "edit_20261222_120509-2.mp3");
        for name in local {
            assert_eq!(data.join("outputs").child(name).unwrap().read_to_string().unwrap(), "local");
        }
    }

    #[test]
    fn a_dub_that_cannot_be_put_in_place_whole_leaves_nothing_in_outputs() {
        let folder = Folder::new("dub-broken");
        let data = folder.dir();
        let (about, sound, picture) = came(&data, true);
        picture.as_ref().unwrap().remove_file().unwrap();
        assert!(dub_result(&data, &sound, picture.as_ref(), &about, noon()).is_err());
        assert_eq!(names(&data.join("outputs")), Vec::<String>::new());
        assert_eq!(sound.read_to_string().unwrap(), "sound", "it can be placed again");
    }

    #[test]
    fn a_taken_name_gets_a_free_one() {
        let folder = Folder::new("speak-taken");
        let data = folder.dir();
        data.join("outputs").create_dir_all().unwrap();
        data.join("outputs/20261222_120509.wav").write("a local result").unwrap();
        for name in ["20261222_120509-1.mp3", "20261222_120509-2.mp3"] {
            let (audio, sidecar) = made(&data);
            let (sound, beside) = speak_result(&data, &audio, &sidecar, noon()).unwrap();
            assert_eq!(sound.file_name().unwrap(), name);
            assert_eq!(beside.file_name().unwrap().to_str().unwrap(), name.replace("mp3", "result.json"));
        }
        assert_eq!(data.join("outputs/20261222_120509.wav").read_to_string().unwrap(), "a local result");
    }

    #[test]
    fn a_result_that_cannot_be_put_in_place_leaves_nothing_in_outputs() {
        let folder = Folder::new("speak-broken");
        let data = folder.dir();
        let (audio, sidecar) = made(&data);
        audio.remove_file().unwrap();
        assert!(speak_result(&data, &audio, &sidecar, noon()).is_err());
        audio.write("sound").unwrap();
        sidecar.write("{").unwrap();
        assert!(speak_result(&data, &audio, &sidecar, noon()).is_err());
        assert_eq!(data.join("outputs").read_dir().map_or(0, |files| files.count()), 0);
        assert!(audio.exists());
    }

    #[test]
    fn two_results_of_one_moment_keep_their_own_sidecars() {
        for round in 0..100 {
            let folder = Folder::new("speak-two");
            let data = folder.dir();
            let start = std::sync::Barrier::new(2);
            let put = |own: &str| {
                let away = data.join("away").child(own).unwrap();
                away.create_dir_all().unwrap();
                let (audio, sidecar) = (away.join("out-0000.wav"), away.join("own.json"));
                audio.write(own).unwrap();
                sidecar.write(json!({ "text": own }).to_string()).unwrap();
                start.wait();
                speak_result(&data, &audio, &sidecar, noon()).unwrap()
            };
            let placed = std::thread::scope(|threads| {
                let both = ["one", "two"].map(|own| (own, threads.spawn(move || put(own))));
                both.map(|(own, thread)| (own, thread.join().unwrap()))
            });
            for (own, (sound, beside)) in &placed {
                assert_eq!(sound.read_to_string().unwrap(), *own, "round {round}");
                let about: Value = serde_json::from_slice(&beside.read().unwrap()).unwrap();
                assert_eq!((&about["text"], &about["path"]), (&json!(own), &json!(sound)), "round {round}");
            }
            assert_eq!(names(&data.join("outputs")).len(), 4, "round {round}");
        }
    }

    #[test]
    fn a_file_is_put_in_place_only_where_there_is_none() {
        for put in [put_new, put_into_empty] {
            let folder = Folder::new("put-new");
            let data = folder.dir();
            let (from, to) = (data.join("from"), data.join("to"));
            from.write("new").unwrap();
            to.write("a local result").unwrap();
            assert_eq!(put(&from, &to).unwrap_err().kind(), io::ErrorKind::AlreadyExists);
            assert_eq!(
                (from.read_to_string().unwrap(), to.read_to_string().unwrap()),
                ("new".into(), "a local result".into())
            );
            to.remove_file().unwrap();
            put(&from, &to).unwrap();
            assert_eq!((to.read_to_string().unwrap().as_str(), names(&data)), ("new", vec!["to".to_owned()]));
            to.remove_file().unwrap();
            assert_eq!(put(&from, &to).unwrap_err().kind(), io::ErrorKind::NotFound);
            assert!(names(&data).is_empty());
        }
    }

    const TAG: &str = "AI-generated with Mimvox, licence MVX-0427193";
    /// 480 ms at 100 Hz.
    const PAUSE: usize = 48;

    fn parts(data: &FullPath, wavs: &[Vec<u8>]) -> Vec<PathBuf> {
        let write = |(at, wav): (usize, &Vec<u8>)| {
            let path = data.child(format!("part-{at}.wav")).unwrap();
            path.write(wav).unwrap();
            path.to_path_buf()
        };
        wavs.iter().enumerate().map(write).collect()
    }

    fn names(data: &FullPath) -> Vec<String> {
        let mut names: Vec<_> = data.read_dir().unwrap().map(|(_, e)| e.file_name().into_string().unwrap()).collect();
        names.sort();
        names
    }

    #[test]
    fn three_parts_become_one_file_of_their_summed_length() {
        for (channels, tag) in [(1, Some(TAG)), (1, Some("AI-generated with Mimvox")), (2, None)] {
            let folder = Folder::new("join");
            let data = folder.dir();
            let sounds: [&[i16]; 3] = [&[1, -2, 3, 4], &[5, 6], &[7, 8, 9, 10, 11, 12]];
            let parts = parts(&data, &sounds.map(|samples| test_wav(100, channels, tag, samples)));
            let dest = data.join("joined.wav");
            let seconds = join_wavs(&parts, &dest).unwrap();
            let pause = vec![0; PAUSE * usize::from(channels)];
            let whole = [sounds[0], &pause, sounds[1], &pause, sounds[2]].concat();
            assert_eq!(dest.read().unwrap(), test_wav(100, channels, tag, &whole), "header, tag, samples, order");
            assert_eq!(seconds, whole.len() as f32 / f32::from(channels) / 100.0);
            assert_eq!(comment(&dest).unwrap().as_deref(), tag);
            assert_eq!(names(&data), ["joined.wav", "part-0.wav", "part-1.wav", "part-2.wav"]);
        }
    }

    #[test]
    fn the_pause_and_the_tag_are_the_engines() {
        let speech = include_str!("../../../../../engine/src/mimvox_engine/tts.py");
        assert!(speech.contains(&format!("\nPAUSE_PARAGRAPH_MS = {PAUSE_MS} ")));
        let sound = include_str!("../../../../../engine/src/mimvox_engine/audio_util.py");
        assert!(sound.contains(&format!("AI_TAG = \"{AI_TAG}\"")));
    }

    fn refused(name: &str, wavs: &[Vec<u8>]) {
        let folder = Folder::new(&format!("join-{name}"));
        let data = folder.dir();
        let parts = parts(&data, wavs);
        let dest = data.join("joined.wav");
        dest.write("the one before").unwrap();
        let e = join_wavs(&parts, &dest).expect_err(name);
        assert_eq!(e.kind(), io::ErrorKind::InvalidData, "{name}: {e}");
        assert_eq!(dest.read_to_string().unwrap(), "the one before", "{name}");
        assert_eq!(names(&data).len(), wavs.len() + 1, "{name}");
    }

    #[test]
    fn parts_of_different_rates_are_refused() {
        let good = test_wav(100, 1, Some(TAG), &[1, 2]);
        refused("rate", &[good.clone(), test_wav(200, 1, Some(TAG), &[1, 2])]);
        refused("channels", &[good.clone(), test_wav(100, 2, Some(TAG), &[1, 2])]);
        refused("tag", &[good.clone(), test_wav(100, 1, Some("AI-generated with Mimvox"), &[1, 2])]);
        refused("no tag", &[good, test_wav(100, 1, None, &[1, 2])]);
        refused("no parts", &[]);
    }

    #[test]
    fn a_part_that_is_not_whole_16_bit_pcm_is_refused() {
        let good = test_wav(100, 1, Some(TAG), &[1, 2, 3, 4]);
        let changed = |at: usize, with: &[u8]| {
            let mut wav = good.clone();
            wav[at..at + with.len()].copy_from_slice(with);
            wav
        };
        for (name, bad) in [
            ("float", changed(20, &[3, 0])),
            ("extensible", changed(20, &[0xfe, 0xff])),
            ("24 bits", changed(34, &[24, 0])),
            ("no rate", changed(24, &[0; 4])),
            ("no WAV", b"ID3 a sound that is no WAV at all, and long enough".to_vec()),
            ("cut in the samples", good[..good.len() - 2].to_vec()),
            ("cut in the header", good[..30].to_vec()),
            ("cut before the samples", good[..good.len() - 16].to_vec()),
            ("more than it says", [good.clone(), vec![0; 4]].concat()),
            ("more samples than the file has", changed(good.len() - 12, &[10, 0, 0, 0])),
            ("half a sample", changed(good.len() - 12, &[7, 0, 0, 0])),
            ("no samples", test_wav(100, 1, Some(TAG), &[])),
            ("empty", vec![]),
        ] {
            refused(name, &[good.clone(), bad]);
        }
    }

    #[test]
    fn parts_of_more_than_4_gib_are_refused() {
        let wav = |bytes| Wav { path: "part".into(), rate: 44_100, channels: 1, tag: None, at: 44, bytes };
        let most = u64::from(u32::MAX - 2 * LARGEST_LIST) - 1;
        let pause = wav(2).pause();
        assert_eq!(pause, 42_336);
        assert_eq!(bytes_of_all(&[wav(1 << 31), wav(most - (1 << 31) - pause)]).unwrap(), most as u32);
        for parts in [vec![wav(1 << 31), wav(most + 1 - (1 << 31) - pause)], vec![wav(3 << 30), wav(3 << 30)]] {
            assert_eq!(bytes_of_all(&parts).unwrap_err().kind(), io::ErrorKind::FileTooLarge);
        }
        assert!(wav(most).seconds(most) * 3.1 > 150_000.0, "`cloud::LONGEST_SPEAK` at 3.1 characters a second");
    }

    #[test]
    fn parts_that_do_not_fit_in_one_file_are_cut_between_parts() {
        let folder = Folder::new("join-pieces");
        let data = folder.dir();
        // 200, 400, 600 and 100 bytes, and 96 for a pause.
        let parts = parts(&data, &[100, 200, 300, 50].map(|n| test_wav(100, 1, Some(TAG), &vec![1; n])));
        for (most, expected) in [
            (MOST_BYTES, vec![(0, 4)]),
            (1588, vec![(0, 4)]),
            (1587, vec![(0, 3), (3, 4)]),
            (1391, vec![(0, 2), (2, 4)]),
            (796, vec![(0, 2), (2, 4)]),
            (695, vec![(0, 1), (1, 2), (2, 3), (3, 4)]),
        ] {
            let cut: Vec<_> = pieces(&parts, most).unwrap().iter().map(|piece| (piece.start, piece.end)).collect();
            assert_eq!(cut, expected, "{most}");
        }
        assert_eq!(pieces(&parts, 599).unwrap_err().kind(), io::ErrorKind::FileTooLarge);
        assert_eq!(pieces(&[], 599).unwrap_err().kind(), io::ErrorKind::InvalidData);
    }

    #[test]
    fn the_pieces_of_a_result_are_named_in_order_and_come_all_or_none() {
        let folder = Folder::new("speak-pieces");
        let data = folder.dir();
        let make = |count: usize| -> Vec<(PathBuf, PathBuf)> {
            let file = |at: usize| {
                let (audio, about) =
                    (data.child(format!("joined-{at}.wav")).unwrap(), data.child(format!("joined-{at}.json")).unwrap());
                audio.write(at.to_string()).unwrap();
                about.write(json!({ "text": at }).to_string()).unwrap();
                (audio.to_path_buf(), about.to_path_buf())
            };
            (1..=count).map(file).collect()
        };
        let outputs = data.join("outputs");
        let stems = |placed: &[(FullPath, FullPath)]| -> Vec<String> {
            placed.iter().map(|(sound, _)| sound.file_stem().unwrap().to_str().unwrap().to_owned()).collect()
        };
        let placed = speak_results(&data, &make(3), noon()).unwrap();
        let first = ["20261222_120509-1 1 of 3", "20261222_120509-1 2 of 3", "20261222_120509-1 3 of 3"];
        assert_eq!(stems(&placed), first);
        for (at, (sound, beside)) in placed.iter().enumerate() {
            let about: Value = serde_json::from_slice(&beside.read().unwrap()).unwrap();
            assert_eq!((&about["text"], &about["path"]), (&json!(at + 1), &json!(sound)));
            assert_eq!(sound.read_to_string().unwrap(), (at + 1).to_string());
        }
        placed[0].0.remove_file().unwrap();
        placed[0].1.remove_file().unwrap();
        assert_eq!(stems(&speak_results(&data, &make(3), noon()).unwrap())[0], "20261222_120509-2 1 of 3");
        let ten = stems(&speak_results(&data, &make(10), noon()).unwrap());
        assert_eq!((ten[0].as_str(), ten.is_sorted()), ("20261222_120509-1 01 of 10", true));

        let (before, files) = (names(&outputs), make(3));
        std::fs::remove_file(&files[2].0).unwrap();
        assert_eq!(speak_results(&data, &files, noon()).unwrap_err().kind(), io::ErrorKind::NotFound);
        assert_eq!(names(&outputs), before);
        assert!(files[0].0.is_file() && files[1].0.is_file(), "they can be placed again");
    }

    #[test]
    fn a_result_is_placed_also_when_its_place_cannot_be_noted() {
        let folder = Folder::new("speak-no-note");
        let data = folder.dir();
        let (audio, about) = (data.join("joined.wav"), data.join("joined.json"));
        audio.write("sound").unwrap();
        about.write("{}").unwrap();
        // A folder in the note's place fails its write.
        landing(&audio).unwrap().create_dir_all().unwrap();
        let (sound, beside) = speak_result(&data, &audio, &about, noon()).unwrap();
        assert!(sound.is_file() && beside.is_file() && !audio.exists());
        assert!(landed(&audio).is_none());
    }

    #[cfg(unix)]
    #[test]
    fn a_piece_whose_old_name_stayed_leaves_no_second_name_in_results() {
        use std::os::unix::fs::PermissionsExt;
        let folder = Folder::new("speak-two-names");
        let data = folder.dir();
        let sounds = data.join("sounds");
        sounds.create_dir_all().unwrap();
        let files: Vec<(PathBuf, PathBuf)> = (1..=3)
            .map(|at| {
                let audio = sounds.child(format!("joined-{at}.wav")).unwrap();
                let about = data.child(format!("joined-{at}.json")).unwrap();
                audio.write(at.to_string()).unwrap();
                about.write("{}").unwrap();
                (audio.to_path_buf(), about.to_path_buf())
            })
            .collect();
        std::fs::remove_file(&files[2].0).unwrap();
        let may = |mode| std::fs::set_permissions(&sounds, std::fs::Permissions::from_mode(mode)).unwrap();
        may(0o555);
        let placed = speak_results(&data, &files, noon());
        may(0o755);
        assert_eq!(placed.unwrap_err().kind(), io::ErrorKind::NotFound);
        assert_eq!(names(&data.join("outputs")), Vec::<String>::new());
        assert_eq!(std::fs::read_to_string(&files[0].0).unwrap(), "1");
    }

    #[test]
    fn a_result_waits_until_the_one_before_it_is_in_place() {
        let folder = Folder::new("speak-lock");
        let data = folder.dir();
        let (audio, about) = (data.join("joined.wav"), data.join("joined.json"));
        audio.write("sound").unwrap();
        about.write("{}").unwrap();
        std::thread::scope(|threads| {
            let other = PLACING.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
            let placed = threads.spawn(|| speak_result(&data, &audio, &about, noon()));
            std::thread::sleep(std::time::Duration::from_millis(300));
            assert!(!placed.is_finished() && audio.is_file());
            drop(other);
            assert!(placed.join().unwrap().is_ok());
        });
    }

    #[test]
    fn a_comment_after_the_samples_is_read() {
        let folder = Folder::new("join-comment-last");
        let data = folder.dir();
        let first = test_wav(100, 1, Some(TAG), &[1, 2]);
        let plain = test_wav(100, 1, None, &[1, 2]);
        let list = first.windows(4).position(|name| name == b"LIST").unwrap()..first.len() - 12;
        let mut last = [&plain[..], &first[list]].concat();
        let size = last.len() as u32 - 8;
        last[4..8].copy_from_slice(&size.to_le_bytes());
        let parts = parts(&data, &[last.clone(), last]);
        assert_eq!(comment(&parts[0]).unwrap().as_deref(), Some(TAG));
        join_wavs(&parts, &data.join("joined.wav")).unwrap();
        let whole = [&[1, 2][..], &[0; PAUSE], &[1, 2]].concat();
        assert_eq!(data.join("joined.wav").read().unwrap(), test_wav(100, 1, Some(TAG), &whole));
    }

    fn sidecar(data: &FullPath, name: &str, about: Value) -> PathBuf {
        let path = data.child(name).unwrap();
        path.write(about.to_string()).unwrap();
        path.to_path_buf()
    }

    #[test]
    fn the_joined_sidecar_keeps_the_first_parts_fields_with_the_whole_duration_and_text() {
        let folder = Folder::new("join-sidecar");
        let data = folder.dir();
        let about = json!({
            "version": 1, "created": 5.5, "licence": "MVX-0427193", "kind": "speak", "voice_id": "v", "voice_name": "V",
            "text": "One.\n", "language": "en", "accent": "own", "duration_s": 0.04, "elapsed_s": 2.0,
            "ai_generated": true, "format": "wav", "path": "/worker/a.wav", "video_path": null, "later": [1],
        });
        let first = sidecar(&data, "a.json", about.clone());
        let mut whole = about.clone();
        (whole["duration_s"], whole["text"]) = (json!(12.345), json!("One.\nTwo."));
        assert_eq!(joined_sidecar(&first, 12.345, "One.\nTwo.").unwrap(), whole);
        assert!(joined_sidecar(&sidecar(&data, "b.json", json!([1])), 1.0, "").is_err());
    }

    #[test]
    fn the_joined_sidecar_does_not_say_that_it_is_of_the_first_parts_file() {
        let folder = Folder::new("join-digest");
        let first = sidecar(&folder.dir(), "a.json", json!({ "kind": "speak", "sha256": "ab".repeat(32) }));
        let whole = json!({ "kind": "speak", "duration_s": 1.0, "text": "One." });
        assert_eq!(joined_sidecar(&first, 1.0, "One.").unwrap(), whole);
    }

    #[test]
    fn the_lines_of_every_part_are_where_its_sound_is() {
        let folder = Folder::new("join-lines");
        let data = folder.dir();
        let wavs = parts(&data, &[3, 5, 2].map(|n| test_wav(100, 1, Some(TAG), &vec![1; n * 100])));
        let about = |text: &str, end: f64| json!({ "text": text, "elapsed_s": 1.25, "segments": [{ "start": 0.0, "end": end, "text": text }] });
        let sides = [("a", about("One.", 2.9)), ("b", about("Two.", 4.5)), ("c", about("Three.", 1.999))]
            .map(|(name, about)| sidecar(&data, name, about));
        let whole = sidecar_of_all(&wavs, &sides, 10.96, "One.\nTwo.\nThree.").unwrap();
        assert_eq!(
            whole["segments"],
            json!([
                { "start": 0.0, "end": 2.9, "text": "One." },
                { "start": 3.48, "end": 7.98, "text": "Two." },
                { "start": 8.96, "end": 10.959, "text": "Three." },
            ])
        );
        assert_eq!((&whole["duration_s"], &whole["elapsed_s"]), (&json!(10.96), &json!(3.75)));
        let none = sidecar(&data, "d", json!({ "text": "Two." }));
        let whole = sidecar_of_all(&wavs, &[sides[0].clone(), none, sides[2].clone()], 10.96, "").unwrap();
        assert!(whole.get("segments").is_none(), "half of the lines would be read as all of them");
    }
}
