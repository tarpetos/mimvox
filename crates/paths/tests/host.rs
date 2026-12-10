//! The functions of this computer on a real disk: the rows of `host` in the cases file, which
//! `engine/tests/test_paths.py` runs too. One test, because it moves the working folder and `HOME`.
#![cfg(unix)]

use mimvox_paths as paths;
use serde_json::Value;
use std::ffi::OsString;
use std::fs;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::symlink;
use std::path::{Path, PathBuf};

const CASES: &str = include_str!("../../../engine/tests/path_cases.json");
const PROBE: &str = "MIMVOX_PATHS_PROBE";

// The system's own answer is what these tests compare with.
#[allow(clippy::disallowed_methods)]
fn by_the_system(path: &Path) -> Option<PathBuf> {
    fs::canonicalize(path).ok()
}

/// A name under `root` that is not UTF-8.
fn foreign(root: &Path) -> OsString {
    let mut bytes = root.as_os_str().as_bytes().to_vec();
    bytes.extend_from_slice(b"/\xff");
    OsString::from_vec(bytes)
}

fn tree() -> PathBuf {
    let root = std::env::temp_dir().join(format!("mimvox-paths-host-{}", std::process::id()));
    let _ = fs::remove_dir_all(&root);
    for folder in ["deep/sub", "deep/data", "data", "My Voices ", "Case", "\u{e9}"] {
        fs::create_dir_all(root.join(folder)).unwrap();
    }
    let root = by_the_system(&root).unwrap();
    symlink(root.join("deep/sub"), root.join("link")).unwrap();
    symlink("loop", root.join("loop")).unwrap();
    symlink(root.join("My Voices "), root.join("spaced link")).unwrap();
    symlink(root.join("a\nb"), root.join("control link")).unwrap();
    root
}

fn filled(text: &str, root: &Path) -> String {
    text.replace("{root}", root.to_str().unwrap())
}

fn set(name: &str, value: Option<OsString>) {
    // Nothing else runs in this test program while the one test changes its environment.
    match value {
        Some(value) => unsafe { std::env::set_var(name, value) },
        None => unsafe { std::env::remove_var(name) },
    }
}

fn answer(row: &Value, root: &Path) -> Result<Option<String>, String> {
    let input = row["input"].as_str().map(|text| filled(text, root));
    let found = match row["call"].as_str().unwrap() {
        "from_env" => {
            set(PROBE, input.map(OsString::from));
            paths::from_env(PROBE)
        }
        "given" => paths::given(input.unwrap()).map(Some),
        "clean" => paths::clean(input.unwrap()).map(Some),
        "exact" => paths::exact(input.unwrap()).map(Some),
        "real" => paths::real(Path::new(&input.unwrap())).map(Some),
        "resolved" => paths::resolved(Path::new(&input.unwrap())).map(Some),
        other => panic!("{other}"),
    };
    found
        .map(|path| path.map(|path| path.into_os_string().into_string().unwrap()))
        .map_err(|problem| problem.key().to_owned())
}

fn the_rows_of_the_cases_file(root: &Path) {
    let cases: Value = serde_json::from_str(CASES).unwrap();
    let own = std::env::var_os("HOME");
    let foreign_folder = fs::create_dir(foreign(root)).is_ok();
    let foreign_link = symlink(foreign(root), root.join("foreign link")).is_ok();
    let mut run = 0;
    for row in cases["host"].as_array().unwrap() {
        let needs_folder = row.get("cwd").and_then(Value::as_str) == Some("not_unicode");
        let needs_link = row["input"].as_str().is_some_and(|input| input.contains("foreign link"));
        if (needs_folder && !foreign_folder) || (needs_link && !foreign_link) {
            continue;
        }
        match row.get("cwd").and_then(Value::as_str) {
            Some("deleted") => {
                fs::create_dir(root.join("gone")).unwrap();
                std::env::set_current_dir(root.join("gone")).unwrap();
                fs::remove_dir(root.join("gone")).unwrap();
            }
            Some("not_unicode") => std::env::set_current_dir(foreign(root)).unwrap(),
            _ => std::env::set_current_dir(root).unwrap(),
        }
        set(
            "HOME",
            match row.get("home").and_then(Value::as_str) {
                Some("not_unicode") => Some(foreign(root)),
                Some(text) => Some(filled(text, root).into()),
                None => own.clone(),
            },
        );
        let wanted = match row.get("problem").and_then(Value::as_str) {
            Some(key) => Err(key.to_owned()),
            None => Ok(row["path"].as_str().map(|path| filled(path, root))),
        };
        assert_eq!(answer(row, root), wanted, "{row}");
        run += 1;
    }
    assert!(run > 30);
    set("HOME", own);
    set(PROBE, None);
    std::env::set_current_dir(root).unwrap();
}

/// Every path of up to four of these names: `..` after a link has to lead where the system says.
fn two_dots_after_a_link(root: &Path) {
    let names = ["link", "..", "deep", "data", "sub", "missing", "."];
    let mut tried = vec![String::new()];
    for _ in 0..4 {
        let longer: Vec<String> =
            tried.iter().flat_map(|path| names.iter().map(move |name| format!("{path}/{name}"))).collect();
        tried.extend(longer);
        tried.sort();
        tried.dedup();
    }
    assert!(tried.len() > 2000);
    let mut on_disk = 0;
    for tail in tried {
        let path = PathBuf::from(format!("{}{tail}", root.display()));
        let given = paths::given(&path).unwrap();
        let resolved = paths::resolved(&path).unwrap();
        assert_eq!(paths::normal(&given).as_ref(), Ok(&given), "{path:?}");
        assert_eq!(paths::real(&path).as_ref(), Ok(&resolved), "{path:?}");
        if let Some(wanted) = by_the_system(&path) {
            assert_eq!(resolved, wanted, "{path:?}");
            assert_eq!(by_the_system(&given), Some(wanted), "{path:?}");
            on_disk += 1;
        }
    }
    assert!(on_disk > 100);
}

fn one_place_under_two_names(root: &Path) {
    let at = |name: &str| root.join(name);
    assert_eq!(paths::same(&at("deep/data"), &at("link/../data")), Ok(true));
    assert_eq!(paths::same(&at("data"), &at("link/../data")), Ok(false));
    assert_eq!(paths::same(&at("deep/sub/new"), &at("link/new")), Ok(true));
    assert_eq!(paths::same(&at("new/A"), &at("new/B")), Ok(false));
    assert_eq!(paths::same(&at("loop"), &at("data")), Err(paths::Problem::NotNormal));
    assert_eq!(paths::inside(&at("data/new/x"), &at("data")), Ok(true));
    assert_eq!(paths::inside(&at("data"), &at("data")), Ok(true));
    assert_eq!(paths::inside(&at("database"), &at("data")), Ok(false));
    assert_eq!(paths::inside(&at("link/x"), &at("deep")), Ok(true));
    assert_eq!(paths::inside(&at("data/../deep/x"), &at("data")), Ok(false));
    assert_eq!(paths::inside(&at("deep"), &at("deep/sub")), Ok(false));
    // The disk says whether letter case and the form of an accented letter make another name here.
    let folds = at("case").exists();
    assert_eq!(paths::same(&at("Case"), &at("case")), Ok(folds));
    assert_eq!(paths::inside(&at("CASE/new/x"), &at("Case")), Ok(folds));
    let composes = at("e\u{301}").exists();
    assert_eq!(paths::same(&at("\u{e9}"), &at("e\u{301}")), Ok(composes));
    assert_eq!(paths::inside(&at("e\u{301}/x"), &at("\u{e9}")), Ok(composes));
}

#[test]
fn the_functions_of_this_computer_on_a_real_disk() {
    let root = tree();
    the_rows_of_the_cases_file(&root);
    two_dots_after_a_link(&root);
    one_place_under_two_names(&root);
    std::env::set_current_dir(std::env::temp_dir()).unwrap();
    fs::remove_dir_all(&root).unwrap();
}
