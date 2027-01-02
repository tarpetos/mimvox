//! What a voice was recorded with, as a training in the cloud takes it.

use super::fetch::AI_TAG;
use super::pack::Stamp;
use crate::engine::path::FullPath;
use mimvox_license::cloud::wav_ms;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};
use std::path::Path;

/// The server takes 400 files for a job; the recipe and the voice are two of them.
pub const MOST: usize = 398;
const LARGEST_LIST: usize = 1 << 20;

/// Why the cloud would refuse the recordings.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Refusal {
    TooMany,
    /// Speech that Mimvox made without a commercial license.
    Personal,
    Unreadable,
}

/// A recording as it was when it was listed.
#[derive(Clone, Debug, PartialEq)]
pub struct Recording {
    pub path: FullPath,
    pub stamp: Stamp,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Recordings {
    pub files: Vec<Recording>,
    pub ms: u64,
    pub refusal: Option<Refusal>,
}

pub(super) fn dataset(data: &FullPath, voice: &str) -> io::Result<FullPath> {
    Ok(data.join("voices").child(voice)?.join("dataset"))
}

/// In the order in which `dataset.summary` lists them.
pub fn list(data: &FullPath, voice: &str) -> io::Result<Vec<Recording>> {
    let files = list_in(&dataset(data, voice)?)?;
    files.into_iter().map(|path| Ok(Recording { stamp: Stamp::of(&path)?, path })).collect()
}

pub(super) fn list_in(folder: &FullPath) -> io::Result<Vec<FullPath>> {
    let number = |file: &FullPath| -> Option<u32> {
        let digits = file.as_path().file_name()?.to_str()?.strip_prefix("part")?.strip_suffix(".wav")?;
        digits.bytes().all(|b| b.is_ascii_digit()).then(|| digits.parse().ok())?
    };
    let entries = match std::fs::read_dir(folder.as_path()) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(vec![]),
        entries => entries?,
    };
    let mut files = Vec::new();
    for entry in entries {
        files.push(folder.child(entry?.file_name())?);
    }
    files.retain(|file| number(file).is_some());
    files.sort_by_key(number);
    Ok(files)
}

pub(super) fn length_ms(files: &[Recording]) -> io::Result<u64> {
    files.iter().map(|file| wav_ms(file.path.as_path())).sum()
}

/// Reads the head of every recording. One that is replaced meanwhile has another stamp than the one listed.
pub fn measure(data: &FullPath, voice: &str) -> Recordings {
    let mut measured = Recordings { files: vec![], ms: 0, refusal: Some(Refusal::Unreadable) };
    let Ok(files) = list(data, voice) else { return measured };
    measured.files = files;
    if measured.files.len() > MOST {
        measured.refusal = Some(Refusal::TooMany);
        return measured;
    }
    let comments: io::Result<Vec<_>> = measured.files.iter().map(|file| comments(file.path.as_path())).collect();
    if let (Ok(ms), Ok(comments)) = (length_ms(&measured.files), comments) {
        let is_personal = comments.iter().flatten().any(|comment| is_personal(comment));
        (measured.ms, measured.refusal) = (ms, is_personal.then_some(Refusal::Personal));
    }
    measured
}

/// The engine names the licenses of commercial speech after the words.
fn is_personal(comment: &str) -> bool {
    let Some(rest) = comment.strip_prefix(AI_TAG) else { return false };
    let licenses = rest.strip_prefix(", licence ").or_else(|| rest.strip_prefix(", licences "));
    let is_license = |label: &str| {
        let number = label.strip_prefix("MVX-").filter(|digits| digits.len() == 7);
        number.and_then(|digits| digits.parse().ok()).is_some_and(|number: u32| (1..1 << 20).contains(&number))
    };
    !licenses.is_some_and(|labels| labels.split(", ").all(is_license))
}

fn comments(wav: &Path) -> io::Result<Vec<String>> {
    let mut file = File::open(wav)?;
    let end = file.metadata()?.len();
    let (mut at, mut comments) = (12, Vec::new());
    while at + 8 <= end {
        file.seek(SeekFrom::Start(at))?;
        let mut head = [0; 8];
        file.read_exact(&mut head)?;
        let size = size_in(&head);
        if &head[..4] == b"LIST" {
            if size > LARGEST_LIST {
                return Err(io::ErrorKind::InvalidData.into());
            }
            let mut list = vec![0; size];
            file.read_exact(&mut list)?;
            comments.extend(comments_in(&list)?);
        }
        at += 8 + (size + size % 2) as u64;
    }
    Ok(comments)
}

fn comments_in(list: &[u8]) -> io::Result<Vec<String>> {
    let mut comments = Vec::new();
    let mut rest = list.strip_prefix(b"INFO").unwrap_or_default();
    while let Some((head, after)) = rest.split_first_chunk::<8>() {
        let size = size_in(head);
        let text = after.get(..size).ok_or(io::ErrorKind::InvalidData)?;
        if &head[..4] == b"ICMT" {
            let text = text.split(|byte| *byte == 0).next().unwrap_or_default();
            comments.push(String::from_utf8_lossy(text).into_owned());
        }
        rest = after.get(size + size % 2..).unwrap_or_default();
    }
    Ok(comments)
}

fn size_in(head: &[u8; 8]) -> usize {
    let [.., a, b, c, d] = *head;
    u32::from_le_bytes([a, b, c, d]) as usize
}

#[cfg(test)]
mod tests {
    use super::super::pack::tests::wav;
    use super::*;
    use crate::ui::queue::store::Folder;

    /// `sound` with the engine's comment, or with a list that cannot be read.
    fn commented(list: &[u8]) -> Vec<u8> {
        let sound = wav(1.0);
        let list = [b"LIST".as_slice(), &(list.len() as u32).to_le_bytes(), list].concat();
        let size = (sound.len() + list.len() - 8) as u32;
        [b"RIFF".as_slice(), &size.to_le_bytes(), &sound[8..36], &list, &sound[36..]].concat()
    }

    fn comment(said: &str) -> Vec<u8> {
        let mut text = [said.as_bytes(), &[0]].concat();
        text.resize(text.len().next_multiple_of(2), 0);
        commented(&[b"INFOICMT".as_slice(), &(text.len() as u32).to_le_bytes(), &text].concat())
    }

    fn measured(folder: &Folder, files: &[Vec<u8>]) -> Recordings {
        let dataset = dataset(&folder.dir(), "anna").unwrap();
        dataset.create_dir_all().unwrap();
        for (n, bytes) in files.iter().enumerate() {
            dataset.child(format!("part{n}.wav")).unwrap().write(bytes).unwrap();
        }
        measure(&folder.dir(), "anna")
    }

    #[test]
    fn recordings_are_measured_together() {
        let measured = measured(&Folder::new("measure"), &[wav(1.5), wav(2.0)]);
        assert_eq!((measured.files.len(), measured.ms, measured.refusal), (2, 3_500, None));
    }

    /// The same as `refusal` in `crates/worker/src/recipe/origin.rs`.
    #[test]
    fn what_the_worker_refuses_is_refused_before_it_is_paid() {
        for (file, refusal) in [
            (comment("AI-generated with Mimvox"), Some(Refusal::Personal)),
            (comment("AI-generated with Mimvox, licence MVX-0427193"), None),
            (comment("AI-generated with Mimvox, licences MVX-0427193, MVX-0000001"), None),
            (comment("AI-generated with Mimvox, licences MVX-0427193, me"), Some(Refusal::Personal)),
            (comment("AI-generated with Mimvox, licence MVX-0000000"), Some(Refusal::Personal)),
            (comment("AI-generated with Mimvox, licence MVX-9999999"), Some(Refusal::Personal)),
            (comment("My own voice"), None),
            (commented(b"INFOICMT\xff\0\0\0"), Some(Refusal::Unreadable)),
            (b"no sound".to_vec(), Some(Refusal::Unreadable)),
        ] {
            let measured = measured(&Folder::new("measure-refused"), &[wav(1.0), file]);
            assert_eq!(measured.refusal, refusal);
        }
    }

    #[test]
    fn a_job_has_room_for_so_many_recordings() {
        for (n, refusal) in [(MOST, None), (MOST + 1, Some(Refusal::TooMany))] {
            let measured = measured(&Folder::new("measure-many"), &vec![wav(0.01); n]);
            assert_eq!((measured.files.len(), measured.refusal), (n, refusal));
        }
    }
}
