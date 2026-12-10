//! Answers `tools/paths/oracle.py` with what Rust's standard library does with each path it asks about.
//!
//! `mimvox-path-view <asked> <answered>`: one line of answer for each line of question. A question is a letter and
//! the path in hexadecimal (UTF-16 units on Windows, bytes elsewhere): `P` a path, `S` a path that is not to be
//! read, `L` a folder to list.

use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const MARK_SIZE: u64 = 200;

#[cfg(windows)]
fn text(units: &[u8]) -> OsString {
    use std::os::windows::ffi::OsStringExt;
    let wide: Vec<u16> = units.chunks_exact(2).map(|pair| u16::from_le_bytes([pair[0], pair[1]])).collect();
    OsString::from_wide(&wide)
}

#[cfg(windows)]
fn units(text: &OsStr) -> Vec<u8> {
    use std::os::windows::ffi::OsStrExt;
    text.encode_wide().flat_map(u16::to_le_bytes).collect()
}

#[cfg(unix)]
fn text(units: &[u8]) -> OsString {
    use std::os::unix::ffi::OsStringExt;
    OsString::from_vec(units.to_vec())
}

#[cfg(unix)]
fn units(text: &OsStr) -> Vec<u8> {
    use std::os::unix::ffi::OsStrExt;
    text.as_bytes().to_vec()
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn unhex(written: &str) -> Option<Vec<u8>> {
    if !written.len().is_multiple_of(2) || !written.is_ascii() {
        return None;
    }
    (0..written.len()).step_by(2).map(|at| u8::from_str_radix(&written[at..at + 2], 16).ok()).collect()
}

/// Windows: the path the standard library makes of a text before it opens anything. Elsewhere: the path after its
/// links are followed.
fn full(path: &Path) -> io::Result<PathBuf> {
    if cfg!(windows) { std::path::absolute(path) } else { fs::canonicalize(path) }
}

fn mark(path: &Path) -> io::Result<Vec<u8>> {
    let mut found = Vec::new();
    fs::File::open(path)?.take(MARK_SIZE).read_to_end(&mut found)?;
    Ok(found)
}

fn seen(path: &Path, read: bool) -> String {
    let full = full(path).map_or_else(|_| "-".to_owned(), |full| format!("={}", hex(&units(full.as_os_str()))));
    let (kind, mark) = match fs::metadata(path) {
        Err(error) => (format!("E{}", error.raw_os_error().unwrap_or(0)), None),
        Ok(found) if found.is_dir() => ("dir".to_owned(), None),
        Ok(found) if found.is_file() => ("file".to_owned(), if read { mark(path).ok() } else { None }),
        Ok(_) => ("device".to_owned(), None),
    };
    let mark = mark.map_or_else(|| "-".to_owned(), |mark| format!("={}", hex(&mark)));
    format!("{full} {kind} {mark}")
}

fn listed(folder: &Path) -> String {
    let names: io::Result<Vec<String>> =
        fs::read_dir(folder).and_then(|entries| entries.map(|entry| Ok(hex(&units(&entry?.file_name())))).collect());
    names.map_or_else(|_| "!".to_owned(), |names| format!("={}", names.join(",")))
}

fn answers(asked: &str) -> Result<String, String> {
    let mut answered = String::new();
    for line in asked.lines() {
        let (letter, written) = line.split_once(' ').ok_or_else(|| format!("not a question: {line}"))?;
        let path = PathBuf::from(text(&unhex(written).ok_or_else(|| format!("not a path: {line}"))?));
        answered += &match letter {
            "P" => seen(&path, true),
            "S" => seen(&path, false),
            "L" => listed(&path),
            _ => return Err(format!("not a question: {line}")),
        };
        answered.push('\n');
    }
    Ok(answered)
}

fn main() -> ExitCode {
    let mut args = std::env::args_os().skip(1);
    let (Some(asked), Some(answered)) = (args.next(), args.next()) else {
        eprintln!("usage: mimvox-path-view <asked> <answered>");
        return ExitCode::FAILURE;
    };
    let done = fs::read_to_string(&asked)
        .map_err(|error| error.to_string())
        .and_then(|asked| answers(&asked))
        .and_then(|found| fs::write(&answered, found).map_err(|error| error.to_string()));
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
