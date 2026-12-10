//! What holds for any text at all, in both systems' rules; a panic anywhere fails the test.

use mimvox_paths::{Problem, rules};
use proptest::collection::vec;
use proptest::prelude::*;
use serde_json::Value;
use std::cell::Cell;
use std::ffi::OsStr;
use std::path::{Component, Path, PathBuf};
use std::sync::LazyLock;

const CASES: &str = include_str!("../../../engine/tests/path_cases.json");
const RESERVED: [&str; 30] = [
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "COM\u{b9}",
    "COM\u{b2}",
    "COM\u{b3}",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
    "LPT\u{b9}",
    "LPT\u{b2}",
    "LPT\u{b3}",
];
const NAME_PROBLEMS: [Problem; 4] =
    [Problem::ForbiddenChar, Problem::ReservedName, Problem::TrailingDot, Problem::TrailingSpace];

fn cases() -> &'static Value {
    static PARSED: LazyLock<Value> = LazyLock::new(|| serde_json::from_str(CASES).unwrap());
    &PARSED
}

fn system(windows: bool) -> &'static str {
    if windows { "windows" } else { "posix" }
}

fn home(windows: bool) -> String {
    cases()["home"][system(windows)].as_str().unwrap().to_owned()
}

fn base(windows: bool) -> String {
    cases()["corpus"]["base"][system(windows)].as_str().unwrap().to_owned()
}

fn any_text() -> BoxedStrategy<String> {
    let tokens: Vec<String> = cases()["corpus"]["tokens"]
        .as_array()
        .unwrap()
        .iter()
        .map(|token| token.as_str().unwrap().to_owned())
        .collect();
    let letters = |most| vec(any::<char>(), 0..most).prop_map(|chars| chars.into_iter().collect::<String>());
    let word = prop_oneof![proptest::sample::select(tokens), letters(4)];
    prop_oneof![letters(40), vec(word, 0..12).prop_map(|words| words.concat())].boxed()
}

fn config(cases: u32) -> ProptestConfig {
    ProptestConfig { cases, failure_persistence: None, ..ProptestConfig::default() }
}

fn is_device(text: &str) -> bool {
    let bytes = text.as_bytes();
    let separator = |byte: u8| byte == b'/' || byte == b'\\';
    bytes.len() >= 4 && separator(bytes[0]) && separator(bytes[1]) && b"?.".contains(&bytes[2]) && separator(bytes[3])
}

/// The names after the root of a full normalized path; fails when the path is not one.
fn names_of(path: &str, windows: bool) -> Vec<&str> {
    assert!(!path.contains('\0'), "{path:?}");
    let tail = if windows {
        assert!(!is_device(path) && !path.contains('/'), "{path:?}");
        let bytes = path.as_bytes();
        if bytes.len() >= 3 && bytes[0].is_ascii_alphabetic() && &bytes[1..3] == b":\\" {
            &path[3..]
        } else {
            let mut parts = path.strip_prefix(r"\\").expect(path).splitn(3, '\\');
            let (server, share) = (parts.next().unwrap(), parts.next().expect(path));
            assert!(!server.is_empty() && !share.is_empty(), "{path:?}");
            parts.next().expect(path)
        }
    } else {
        let tail = path.strip_prefix('/').expect(path);
        assert!(!tail.starts_with('/'), "{path:?}");
        tail
    };
    let names: Vec<&str> =
        if tail.is_empty() { Vec::new() } else { tail.split(['\\', '/'][usize::from(!windows)]).collect() };
    assert!(names.iter().all(|name| !matches!(*name, "" | "." | "..")), "{path:?}");
    if windows == cfg!(windows) {
        let parts: Vec<Component> = Path::new(path).components().collect();
        assert!(Path::new(path).is_absolute(), "{path:?}");
        assert!(parts.iter().all(|part| !matches!(part, Component::CurDir | Component::ParentDir)), "{path:?}");
        assert_eq!(parts.len(), names.len() + if windows { 2 } else { 1 }, "{path:?}");
    }
    names
}

fn decoded(uri: &str, windows: bool) -> String {
    assert!(uri.bytes().all(|byte| byte.is_ascii_alphanumeric() || b"_.~/%:-".contains(&byte)), "{uri}");
    let rest = uri.strip_prefix("file:").expect(uri);
    let rest = match (windows, rest.strip_prefix("///")) {
        (true, Some(drive)) => drive,
        (true, None) => rest,
        (false, _) => rest.strip_prefix("//").expect(uri),
    };
    let mut bytes = Vec::new();
    let mut left = rest.as_bytes();
    while let Some((&byte, after)) = left.split_first() {
        if byte == b'%' {
            bytes.push(u8::from_str_radix(std::str::from_utf8(&after[..2]).unwrap(), 16).unwrap());
            left = &after[2..];
        } else {
            bytes.push(byte);
            left = after;
        }
    }
    let path = String::from_utf8(bytes).expect(uri);
    if windows { path.replace('/', "\\") } else { path }
}

fn is_control(c: char) -> bool {
    matches!(u32::from(c), 0..32 | 127..160 | 0x2028..=0x202E | 0x2066..=0x2069)
}

/// Fails unless every name of the full normalized `path` is one the system can hold.
fn held(path: &str, windows: bool) {
    let mut names = names_of(path, windows);
    if let Some(shared) = path.strip_prefix(r"\\") {
        names.extend(shared.split('\\').take(2));
    }
    for name in names {
        assert!(!name.chars().any(is_control), "{path:?}");
        if windows {
            assert!(!name.contains(['<', '>', ':', '"', '|', '?', '*']), "{path:?}");
            let stem = name.split('.').next().unwrap().trim_end_matches(' ').to_uppercase();
            assert!(!RESERVED.contains(&stem.as_str()), "{path:?}");
            assert!(!name.ends_with(['.', ' ']), "{path:?}");
        }
    }
}

/// The full POSIX path `text` with nothing but its separators and dots tidied.
fn written(text: &str) -> String {
    let names: Vec<&str> = text.split('/').filter(|name| !matches!(*name, "" | "." | "..")).collect();
    format!("/{}", names.join("/"))
}

fn units(text: &str) -> usize {
    text.chars().map(|c| if u32::from(c) > 0xFFFF { 2 } else { 1 }).sum()
}

fn check_plain(text: &str, windows: bool) {
    match rules::plain(text, windows) {
        Ok(out) => {
            assert!(!(windows && is_device(&out)), "{out:?}");
            assert_eq!(rules::plain(&out, windows).as_deref(), Ok(out.as_str()));
            if !windows || !is_device(text) {
                assert_eq!(out, text);
            } else if text.starts_with(r"\\?\") {
                // Windows reads the plain form through its own normalization: it has to come out as it went in.
                let tail = out.strip_suffix('\\').unwrap_or(&out);
                let mut names = tail.split('\\').skip(if out.starts_with(r"\\") { 2 } else { 1 });
                assert!(!out.contains('/'), "{out:?}");
                assert!(names.all(|name| !matches!(name, "" | "." | "..") && !name.ends_with(['.', ' '])), "{out:?}");
            }
        }
        Err(problem) => assert!((windows && is_device(text)) || problem == Problem::ForbiddenChar, "{problem}"),
    }
}

fn check_normal(text: &str, windows: bool) {
    if let Ok(out) = rules::normal(text, windows) {
        names_of(&out, windows);
        assert_eq!(rules::normal(&out, windows).as_deref(), Ok(out.as_str()));
        assert_eq!(rules::plain(&out, windows).as_deref(), Ok(out.as_str()));
        if !windows {
            assert_eq!(out, written(text));
        }
    }
}

fn check_clean(text: &str, windows: bool) {
    let home = home(windows);
    let Ok(out) = rules::clean(text, Some(&home), windows) else { return };
    held(&out, windows);
    assert_eq!(rules::exact(&out, None, None, windows).as_deref(), Ok(out.as_str()));
    assert_eq!(rules::normal(&out, windows).as_deref(), Ok(out.as_str()));
    let uri = rules::uri(&out, windows).unwrap();
    assert!(uri.starts_with("file:"));
    assert_eq!(decoded(&uri, windows), out);
    assert!(rules::long(&out, windows).unwrap().ends_with(out.trim_start_matches(r"\\")));
}

fn check_exact(text: &str, windows: bool) {
    let (home, base) = (home(windows), base(windows));
    let asked = Cell::new(0);
    let folder = |folder: &str| {
        asked.set(asked.get() + 1);
        Ok(folder.to_owned())
    };
    let (own, from) = (|| folder(&home), || folder(&base));
    let found =
        rules::written(text, false, windows, Some(&own), Some(&from)).and_then(|full| rules::checked(&full, windows));
    let alone = rules::exact(text, None, None, windows);
    if let Ok(out) = &alone {
        assert_eq!(asked.get(), 0, "a full path asks for no folder");
        assert_eq!(&found, &alone);
        // Nothing around a path or inside its names is taken away.
        if !windows {
            assert_eq!(out, &written(text));
        }
    }
    assert_eq!(found, rules::exact(text, Some(&home), Some(&base), windows));
    if let Ok(out) = found {
        held(&out, windows);
        assert_eq!(rules::exact(&out, None, None, windows).as_deref(), Ok(out.as_str()));
    }
}

fn check_uri_and_long(text: &str, windows: bool) {
    let normal = rules::normal(text, windows);
    let uri = rules::uri(text, windows);
    let long = rules::long(text, windows);
    match &normal {
        Ok(normal) => {
            let uri = uri.unwrap();
            assert_eq!(&decoded(&uri, windows), normal);
            assert_eq!(rules::uri(normal, windows).as_deref(), Ok(uri.as_str()));
            match long {
                Ok(long) => {
                    if windows {
                        held(normal, windows);
                    }
                    assert_eq!(rules::plain(&long, windows).as_ref(), Ok(normal));
                    assert_eq!(rules::long(&long, windows).as_deref(), Ok(long.as_str()));
                    assert!(if windows { long.starts_with(r"\\?\") } else { &long == normal }, "{long:?}");
                }
                Err(problem) => assert!(windows && NAME_PROBLEMS.contains(&problem), "{problem}"),
            }
        }
        Err(problem) => {
            assert_eq!(uri, Err(*problem));
            assert_eq!(long, Err(*problem));
        }
    }
}

/// The entry `text` makes in a list, or `None` when it cannot be one.
fn listable(text: &str, windows: bool) -> Option<String> {
    let entry = rules::plain(text, windows).ok()?;
    let fits = !entry.is_empty()
        && !entry.contains(if windows { ';' } else { ':' })
        && rules::exact(&entry, None, None, windows).as_deref() == Ok(entry.as_str());
    fits.then_some(entry)
}

fn check_env(first: &str, second: &str, windows: bool) {
    let separator = if windows { ';' } else { ':' };
    let entries = [listable(first, windows), listable(second, windows)];
    let listed = rules::env_list(&[first, second], None, windows);
    assert_eq!(listed.is_ok(), entries.iter().all(Option::is_some));
    if let Ok(out) = listed {
        let entries: Vec<String> = entries.iter().flatten().cloned().collect();
        assert_eq!(out.split(separator).collect::<Vec<_>>(), entries);
        assert_eq!(rules::env_entries(&out, windows), entries);
    }
    if let Some(entry) = &entries[0] {
        let kept = rules::env_list(&[first], Some(second), windows).unwrap();
        assert_eq!(kept, if second.is_empty() { entry.clone() } else { format!("{entry}{separator}{second}") });
    }
    let found = rules::env_entries(first, windows);
    assert!(found.iter().all(|entry| !entry.is_empty()));
    if !windows || !first.contains('"') {
        assert_eq!(found, first.split(separator).filter(|entry| !entry.is_empty()).collect::<Vec<_>>());
    } else {
        assert!(found.iter().all(|entry| !entry.contains('"')));
        assert_eq!(found.concat().replace(';', ""), first.replace(['"', ';'], ""));
    }
}

fn check_separator(text: &str, windows: bool) {
    let free = !text.contains('\0') && !text.contains(if windows { ';' } else { ':' });
    assert_eq!(rules::check_separator(text, windows).is_ok(), free);
}

fn check_length(text: &str, limit: usize) {
    assert_eq!(rules::check_length(text, limit).is_ok(), !text.contains('\0') && units(text) <= limit);
}

// The system's own reading of a list is what the rules are held to.
#[allow(clippy::disallowed_methods)]
fn split_by_the_system(value: &OsStr) -> Vec<PathBuf> {
    std::env::split_paths(value).filter(|entry| !entry.as_os_str().is_empty()).collect()
}

proptest! {
    #![proptest_config(config(100_000))]

    #[test]
    fn any_text_keeps_every_invariant(first in any_text(), second in any_text(), limit in 0usize..300) {
        for windows in [true, false] {
            check_plain(&first, windows);
            check_normal(&first, windows);
            check_clean(&first, windows);
            check_exact(&first, windows);
            check_uri_and_long(&first, windows);
            check_env(&first, &second, windows);
            check_separator(&first, windows);
        }
        check_length(&first, limit);
    }

    #[test]
    fn any_home_and_base_get_an_answer(text in any_text(), home in any_text(), base in any_text()) {
        for windows in [true, false] {
            let _ = rules::clean(&text, Some(&home), windows);
            let _ = rules::exact(&text, Some(&home), Some(&base), windows);
            let _ = rules::exact(&text, None, Some(&base), windows);
            let _ = rules::env_list(&[&text, &home], Some(&base), windows);
        }
    }

    #[test]
    fn a_nul_is_always_refused(before in any_text(), after in any_text()) {
        let text = format!("{before}\0{after}");
        let refused = Err(Problem::ForbiddenChar);
        for windows in [true, false] {
            prop_assert_eq!(rules::plain(&text, windows), refused.clone());
            prop_assert_eq!(rules::normal(&text, windows), refused.clone());
            prop_assert_eq!(rules::clean(&text, None, windows), refused.clone());
            prop_assert_eq!(rules::exact(&text, None, None, windows), refused.clone());
            prop_assert_eq!(rules::uri(&text, windows), refused.clone());
            prop_assert_eq!(rules::long(&text, windows), refused.clone());
            prop_assert_eq!(rules::env_list(&[&text], None, windows), refused.clone());
            prop_assert_eq!(rules::check_separator(&text, windows), Err(Problem::ForbiddenChar));
        }
        prop_assert_eq!(rules::check_length(&text, 300), Err(Problem::ForbiddenChar));
    }

    #[test]
    fn the_functions_of_this_system_answer_any_text(text in any_text()) {
        let path = Path::new(&text);
        let _ = mimvox_paths::plain(path);
        let _ = mimvox_paths::normal(path);
        let _ = mimvox_paths::uri(path);
        let _ = mimvox_paths::long(path);
        let _ = mimvox_paths::check_length(path, 80);
        let _ = mimvox_paths::check_separator(path);
        let _ = mimvox_paths::env_list([path], Some(OsStr::new(&text)));
        let folders = [mimvox_paths::clean(&text), mimvox_paths::exact(&text), mimvox_paths::given(&text)];
        for folder in folders.into_iter().flatten() {
            held(folder.to_str().unwrap(), cfg!(windows));
        }
        let entries = mimvox_paths::env_entries(OsStr::new(&text));
        prop_assert_eq!(&entries, &split_by_the_system(OsStr::new(&text)));
        let listed: Vec<String> = entries.iter().map(|entry| entry.to_str().unwrap().to_owned()).collect();
        prop_assert_eq!(listed, rules::env_entries(&text, cfg!(windows)));
        let kept = mimvox_paths::env_kept(OsStr::new(&text), |_| true);
        prop_assert_eq!(mimvox_paths::env_entries(&kept), entries);
        prop_assert!(mimvox_paths::env_kept(OsStr::new(&text), |_| false).is_empty());
    }
}

#[cfg(unix)]
proptest! {
    #![proptest_config(config(5_000))]

    #[test]
    fn a_list_that_is_not_unicode_is_split_and_kept_whole(value in vec(any::<u8>(), 0..40)) {
        use std::os::unix::ffi::OsStrExt;
        let value = OsStr::from_bytes(&value);
        let entries = mimvox_paths::env_entries(value);
        prop_assert_eq!(&entries, &split_by_the_system(value));
        let wanted: Vec<&[u8]> =
            value.as_bytes().split(|byte| *byte == b':').filter(|entry| !entry.is_empty()).collect();
        let kept = mimvox_paths::env_kept(value, |_| true);
        prop_assert_eq!(kept.as_bytes(), wanted.join(&b':'));
        let mut after = b"/src:".to_vec();
        after.extend_from_slice(value.as_bytes());
        let listed = mimvox_paths::env_list(["/src"], Some(value)).unwrap();
        prop_assert_eq!(listed.as_bytes(), if value.is_empty() { &b"/src"[..] } else { &after[..] });
    }
}

/// Windows asks the network for a path that starts with two separators.
fn local(text: &str) -> bool {
    let start = text.trim_start_matches([' ', '\t', '\r', '\n', '"', '\'', '\u{202a}', '\u{202c}']).as_bytes();
    !(start.len() >= 2 && b"\\/".contains(&start[0]) && b"\\/".contains(&start[1]))
}

// Linux's own answer for a path that is on disk is what `resolved` is held to; macOS also changes letter case.
#[allow(clippy::disallowed_methods)]
fn followed_by_the_system(text: &str) -> Option<PathBuf> {
    if cfg!(target_os = "linux") { std::fs::canonicalize(text).ok() } else { None }
}

proptest! {
    #![proptest_config(config(500))]

    #[test]
    fn a_path_on_this_computer_is_full_and_plain_or_refused(text in any_text().prop_filter("local", |text| local(text))) {
        let answers = [mimvox_paths::real(Path::new(&text)), mimvox_paths::resolved(Path::new(&text))];
        for found in answers.into_iter().flatten() {
            held(found.to_str().unwrap(), cfg!(windows));
            prop_assert_eq!(mimvox_paths::normal(&found), Ok(found.clone()));
            if let Some(wanted) = followed_by_the_system(&text) {
                prop_assert_eq!(&found, &wanted);
            }
        }
    }
}
