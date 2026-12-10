//! What holds for any text at all, in both systems' rules; a panic anywhere fails the test.

use mimvox_paths::{Problem, rules};
use proptest::collection::vec;
use proptest::prelude::*;
use serde_json::Value;
use std::path::{Component, Path, PathBuf};
use std::sync::LazyLock;

const CASES: &str = include_str!("../../../engine/tests/path_cases.json");
const RESERVED: [&str; 22] = [
    "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2",
    "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
];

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
            }
        }
        Err(problem) => {
            assert!(matches!(problem, Problem::Device | Problem::ForbiddenChar), "{problem}");
            assert!(windows || problem != Problem::Device);
        }
    }
}

fn check_normal(text: &str, windows: bool) {
    if let Ok(out) = rules::normal(text, windows) {
        names_of(&out, windows);
        assert_eq!(rules::normal(&out, windows).as_deref(), Ok(out.as_str()));
        assert_eq!(rules::plain(&out, windows).as_deref(), Ok(out.as_str()));
    }
}

fn check_clean(text: &str, base: Option<&str>, windows: bool) {
    let home = home(windows);
    let Ok(out) = rules::clean(text, Some(&home), base, windows) else { return };
    for name in names_of(&out, windows) {
        assert!(name.chars().all(|c| u32::from(c) >= 32), "{out:?}");
        if windows {
            assert!(!name.contains(['<', '>', ':', '"', '|', '?', '*']), "{out:?}");
            let stem = name.split('.').next().unwrap().trim_end_matches(' ').to_ascii_uppercase();
            assert!(!RESERVED.contains(&stem.as_str()), "{out:?}");
            assert!(!name.ends_with(['.', ' ']), "{out:?}");
        }
    }
    assert_eq!(rules::clean(&out, Some(&home), base, windows).as_deref(), Ok(out.as_str()));
    assert_eq!(rules::normal(&out, windows).as_deref(), Ok(out.as_str()));
    let uri = rules::uri(&out, windows).unwrap();
    assert!(uri.starts_with("file:"));
    assert_eq!(decoded(&uri, windows), out);
    assert!(rules::long(&out, windows).unwrap().ends_with(out.trim_start_matches(r"\\")));
}

fn check_clean_from(text: &str, windows: bool) {
    let (home, base) = (home(windows), base(windows));
    check_clean(text, Some(&base), windows);
    if let Ok(out) = rules::clean(text, Some(&home), None, windows) {
        assert_eq!(rules::clean(text, Some(&home), Some(&base), windows), Ok(out));
    }
}

fn check_uri_and_long(text: &str, windows: bool) {
    let normal = rules::normal(text, windows);
    let uri = rules::uri(text, windows);
    let long = rules::long(text, windows);
    match &normal {
        Ok(normal) => {
            let (uri, long) = (uri.unwrap(), long.unwrap());
            assert_eq!(&decoded(&uri, windows), normal);
            assert_eq!(rules::uri(normal, windows).as_deref(), Ok(uri.as_str()));
            assert_eq!(rules::plain(&long, windows).as_ref(), Ok(normal));
            assert_eq!(rules::long(&long, windows).as_deref(), Ok(long.as_str()));
            assert!(if windows { long.starts_with(r"\\?\") } else { &long == normal }, "{long:?}");
        }
        Err(problem) => {
            assert_eq!(uri, Err(*problem));
            assert_eq!(long, Err(*problem));
        }
    }
}

fn check_env(first: &str, second: &str, windows: bool) {
    let separator = if windows { ';' } else { ':' };
    match rules::env_list(&[first, second], None, windows) {
        Ok(out) => {
            let entries = [rules::plain(first, windows).unwrap(), rules::plain(second, windows).unwrap()];
            assert_eq!(out.split(separator).collect::<Vec<_>>(), entries);
            assert_eq!(rules::env_entries(&out, windows).unwrap(), entries);
            assert!(entries.iter().all(|entry| !entry.is_empty()));
            assert!(!(windows && out.contains('"')));
            let after = rules::env_list(&[first], Some("a b"), windows).unwrap();
            assert_eq!(after, format!("{}{separator}a b", entries[0]));
        }
        Err(problem) => {
            let both = format!("{first}{second}");
            let refused =
                both.contains(separator) || first.is_empty() || second.is_empty() || (windows && both.contains('"'));
            assert!(refused || matches!(problem, Problem::Device | Problem::ForbiddenChar), "{problem}");
        }
    }
    if let Ok(entries) = rules::env_entries(first, windows) {
        let quote: &[char] = if windows { &['"'] } else { &[] };
        let wanted: Vec<String> =
            first.split(separator).map(|entry| entry.replace(quote, "")).filter(|entry| !entry.is_empty()).collect();
        assert_eq!(entries, wanted);
        let joined = entries.join(&separator.to_string());
        assert_eq!(rules::env_entries(&joined, windows).unwrap(), wanted);
    }
}

fn check_length(text: &str, limit: usize) {
    match rules::check_length(text, limit) {
        Ok(()) => assert!(units(text) <= limit),
        Err(Problem::TooLong) => assert!(units(text) > limit),
        Err(problem) => assert_eq!(problem, Problem::ForbiddenChar),
    }
}

proptest! {
    #![proptest_config(config(100_000))]

    #[test]
    fn any_text_keeps_every_invariant(first in any_text(), second in any_text(), limit in 0usize..300) {
        for windows in [true, false] {
            check_plain(&first, windows);
            check_normal(&first, windows);
            check_clean(&first, None, windows);
            check_clean_from(&first, windows);
            check_uri_and_long(&first, windows);
            check_env(&first, &second, windows);
        }
        check_length(&first, limit);
    }

    #[test]
    fn any_home_and_base_get_an_answer(text in any_text(), home in any_text(), base in any_text()) {
        for windows in [true, false] {
            let _ = rules::clean(&text, Some(&home), Some(&base), windows);
            let _ = rules::clean(&text, None, Some(&base), windows);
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
            prop_assert_eq!(rules::clean(&text, None, None, windows), refused.clone());
            prop_assert_eq!(rules::uri(&text, windows), refused.clone());
            prop_assert_eq!(rules::long(&text, windows), refused.clone());
            prop_assert_eq!(rules::env_list(&[&text], None, windows), refused.clone());
            prop_assert_eq!(rules::env_entries(&text, windows).map(|_| String::new()), refused.clone());
        }
        prop_assert_eq!(rules::check_length(&text, 300), Err(Problem::ForbiddenChar));
    }

    #[test]
    fn the_functions_of_this_system_answer_any_text(text in any_text()) {
        let path = Path::new(&text);
        let _ = mimvox_paths::plain(path);
        let _ = mimvox_paths::normal(path);
        let _ = mimvox_paths::clean(&text);
        let _ = mimvox_paths::uri(path);
        let _ = mimvox_paths::long(path);
        let _ = mimvox_paths::check_length(path, 80);
        let _ = mimvox_paths::env_list([path], Some(std::ffi::OsStr::new(&text)));
        if let Ok(folder) = mimvox_paths::given(&text) {
            prop_assert!(folder.is_absolute(), "{folder:?}");
        }
        let entries = mimvox_paths::env_entries(std::ffi::OsStr::new(&text));
        let separator = if cfg!(windows) { ';' } else { ':' };
        let quote: &[char] = if cfg!(windows) { &['"'] } else { &[] };
        let wanted: Vec<PathBuf> = text
            .split(separator)
            .map(|entry| entry.replace(quote, ""))
            .filter(|entry| !entry.is_empty())
            .map(PathBuf::from)
            .collect();
        prop_assert_eq!(&entries, &wanted);
        let kept = mimvox_paths::env_kept(std::ffi::OsStr::new(&text), |_| true);
        prop_assert_eq!(mimvox_paths::env_entries(&kept), entries);
        prop_assert!(mimvox_paths::env_kept(std::ffi::OsStr::new(&text), |_| false).is_empty());
    }
}

#[cfg(unix)]
proptest! {
    #![proptest_config(config(5_000))]

    #[test]
    fn a_list_that_is_not_unicode_is_split_and_kept_whole(value in vec(any::<u8>(), 0..40)) {
        use std::ffi::OsStr;
        use std::os::unix::ffi::OsStrExt;
        let entries = mimvox_paths::env_entries(OsStr::from_bytes(&value));
        let wanted: Vec<&[u8]> = value.split(|byte| *byte == b':').filter(|entry| !entry.is_empty()).collect();
        prop_assert_eq!(entries.iter().map(|entry| entry.as_os_str().as_bytes()).collect::<Vec<_>>(), wanted.clone());
        let kept = mimvox_paths::env_kept(OsStr::from_bytes(&value), |_| true);
        prop_assert_eq!(kept.as_bytes(), wanted.join(&b':'));
    }
}

/// Windows asks the network for a path that starts with two separators.
fn local(text: &str) -> bool {
    let start = text.trim_start_matches([' ', '\t', '\r', '\n', '"', '\'']).as_bytes();
    !(start.len() >= 2 && b"\\/".contains(&start[0]) && b"\\/".contains(&start[1]))
}

proptest! {
    #![proptest_config(config(500))]

    #[test]
    fn a_path_on_this_computer_is_full_and_plain_or_refused(text in any_text().prop_filter("local", |text| local(text))) {
        for found in [mimvox_paths::real(Path::new(&text)), mimvox_paths::resolved(Path::new(&text))].into_iter().flatten() {
            prop_assert!(found.is_absolute(), "{found:?}");
            prop_assert!(!(cfg!(windows) && is_device(&found.to_string_lossy())), "{found:?}");
            prop_assert_eq!(mimvox_paths::normal(&found), Ok(found.clone()));
        }
    }
}
