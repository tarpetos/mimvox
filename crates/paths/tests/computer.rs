//! The functions of this computer where they need no link and no other working folder, so on Windows too.

use mimvox_paths::{Problem, check_length, clean, env_list, exact, given, plain, real, resolved, same, uri};
use std::ffi::{OsStr, OsString};
use std::fs;
use std::path::{Path, PathBuf};

const WINDOWS: bool = cfg!(windows);

fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mimvox-paths-{name}-{}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    resolved(&dir).unwrap()
}

#[test]
fn real_and_resolved_are_full_normalized_and_plain() {
    let root = scratch("real");
    for path in [real(&root).unwrap(), resolved(&root.join("missing").join("..").join("b c")).unwrap()] {
        assert!(path.is_absolute());
        assert!(!path.to_string_lossy().starts_with(r"\\?\"), "{}", path.display());
    }
    assert_eq!(real(&root.join("a").join("..").join("b c")).unwrap(), root.join("b c"));
    assert_eq!(resolved(&root.join("missing").join("..").join("b c")).unwrap(), root.join("b c"));
    assert_eq!(real(Path::new("relative")).unwrap(), given("relative").unwrap());
    assert_eq!(real(Path::new("")), Err(Problem::Empty));
    assert_eq!(resolved(Path::new("")), Err(Problem::Empty));
    #[cfg(windows)]
    {
        let verbatim = PathBuf::from(format!(r"\\?\{}", root.join("Program Files").display()));
        assert_eq!(real(&verbatim).unwrap(), root.join("Program Files"));
        assert_eq!(resolved(&verbatim).unwrap(), root.join("Program Files"));
        let other_case = PathBuf::from(root.to_str().unwrap().to_uppercase());
        assert_eq!(same(&other_case, &root), Ok(true));
        assert_eq!(real(Path::new(&format!(r"\\?\{}\dot.\x", root.display()))), Err(Problem::TrailingDot));
    }
    assert_eq!(same(&root.join("new"), &root.join(".").join("new")), Ok(true));
    assert_eq!(same(&root.join("new"), &root), Ok(false));
    fs::remove_dir_all(&root).unwrap();
}

#[test]
fn a_typed_folder_and_an_exact_one() {
    let root = scratch("typed");
    let written = root.join("O'Neil 100%");
    let typed = format!("  \"{}\"  ", written.join(".").display());
    assert_eq!(clean(&typed), Ok(written.clone()));
    assert_eq!(exact(&typed), Err(Problem::NotAbsolute));
    assert_eq!(given(&typed), Err(Problem::NotAbsolute));
    assert_eq!(exact(&written), Ok(written.clone()));
    assert_eq!(plain(&written), Ok(written.clone()));
    assert!(uri(&written).unwrap().ends_with("/O%27Neil%20100%25"));
    assert_eq!(clean("Mimvox data"), Err(Problem::NotAbsolute));
    assert_eq!(exact("Mimvox data"), Err(Problem::NotAbsolute));
    assert_eq!(given("Mimvox data").unwrap(), given(".").unwrap().join("Mimvox data"));
    assert_eq!(given("~other/x"), Err(Problem::NotAbsolute));

    let spaced = format!("{} ", root.join("My Voices").display());
    assert_eq!(clean(&spaced), Ok(root.join("My Voices")));
    let kept = if WINDOWS { Err(Problem::TrailingSpace) } else { Ok(PathBuf::from(&spaced)) };
    assert_eq!(exact(&spaced), kept);
    assert_eq!(given(&spaced), kept);

    let listed = env_list([&written, &root], Some(OsStr::new("already there"))).unwrap();
    let separator = if WINDOWS { ";" } else { ":" };
    let wanted = format!("{}{separator}{}{separator}already there", written.display(), root.display());
    assert_eq!(listed, OsString::from(wanted));
    assert_eq!(env_list([root.join(format!("a{separator}b"))], None), Err(Problem::ListSeparator));
    assert_eq!(env_list([Path::new("relative")], None), Err(Problem::NotAbsolute));
    assert_eq!(env_list([root.join("a").join("..")], None), Err(Problem::NotNormal));

    assert_eq!(check_length(&written, written.to_str().unwrap().len()), Ok(()));
    assert_eq!(check_length(&written, 3), Err(Problem::TooLong));
    fs::remove_dir_all(&root).unwrap();
}

#[cfg(unix)]
#[test]
fn a_path_that_is_not_unicode_is_refused() {
    use std::os::unix::ffi::OsStrExt;
    let broken = Path::new(OsStr::from_bytes(b"/data/\xff"));
    assert_eq!(plain(broken), Err(Problem::NotUnicode));
    assert_eq!(real(broken), Err(Problem::NotUnicode));
    assert_eq!(resolved(broken), Err(Problem::NotUnicode));
    assert_eq!(exact(broken), Err(Problem::NotUnicode));
    assert_eq!(given(broken), Err(Problem::NotUnicode));
    assert_eq!(uri(broken), Err(Problem::NotUnicode));
    assert_eq!(env_list([broken], None), Err(Problem::NotUnicode));
    assert_eq!(check_length(broken, 80), Err(Problem::NotUnicode));
}
