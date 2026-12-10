//! Every path in the form its consumer takes, or a [`Problem`] with a stable key; never anything in between. The
//! rules are those of `engine/src/mimvox_engine/pathrules.py`, and both are tested with
//! `engine/tests/path_cases.json`.

pub mod rules;

use std::ffi::{OsStr, OsString};
use std::fmt;
use std::path::{Component, Path, PathBuf};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Problem {
    Empty,
    NotAbsolute,
    NotUnicode,
    Device,
    ForbiddenChar,
    ReservedName,
    TrailingDot,
    TrailingSpace,
    TooLong,
    ListSeparator,
}

impl Problem {
    pub const ALL: [Problem; 10] = [
        Problem::Empty,
        Problem::NotAbsolute,
        Problem::NotUnicode,
        Problem::Device,
        Problem::ForbiddenChar,
        Problem::ReservedName,
        Problem::TrailingDot,
        Problem::TrailingSpace,
        Problem::TooLong,
        Problem::ListSeparator,
    ];

    pub fn key(&self) -> &'static str {
        match self {
            Problem::Empty => "path.empty",
            Problem::NotAbsolute => "path.not_absolute",
            Problem::NotUnicode => "path.not_unicode",
            Problem::Device => "path.device",
            Problem::ForbiddenChar => "path.forbidden_char",
            Problem::ReservedName => "path.reserved_name",
            Problem::TrailingDot => "path.trailing_dot",
            Problem::TrailingSpace => "path.trailing_space",
            Problem::TooLong => "path.too_long",
            Problem::ListSeparator => "path.list_separator",
        }
    }
}

impl fmt::Display for Problem {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.key())
    }
}

impl std::error::Error for Problem {}

const WINDOWS: bool = cfg!(windows);

fn text(path: &Path) -> Result<&str, Problem> {
    path.to_str().ok_or(Problem::NotUnicode)
}

/// The path without Windows' `\\?\` or `\\?\UNC\` prefix, which uv, git and file URIs cannot take.
pub fn plain(path: &Path) -> Result<PathBuf, Problem> {
    rules::plain(text(path)?, WINDOWS).map(PathBuf::from)
}

fn typed(text: &OsStr) -> Result<&str, Problem> {
    text.to_str().ok_or(Problem::NotUnicode)
}

fn own_folder() -> Option<String> {
    std::env::home_dir().and_then(|home| home.to_str().map(str::to_owned))
}

/// A full path as it is written once `.`, `..` and doubled separators are gone; nothing on disk is read.
pub fn normal(path: &Path) -> Result<PathBuf, Problem> {
    rules::normal(text(path)?, WINDOWS).map(PathBuf::from)
}

/// A folder a person typed or pasted, as a full normalized path: without the spaces and the one pair of quotes around
/// it, with `~` as the user's own folder.
pub fn clean(text: impl AsRef<OsStr>) -> Result<PathBuf, Problem> {
    rules::clean(typed(text.as_ref())?, own_folder().as_deref(), None, WINDOWS).map(PathBuf::from)
}

/// [`clean`] for a path from a command line or the environment: one that is not full is taken from the working folder.
pub fn given(text: impl AsRef<OsStr>) -> Result<PathBuf, Problem> {
    let base = std::env::current_dir().ok().and_then(|folder| folder.to_str().map(str::to_owned));
    rules::clean(typed(text.as_ref())?, own_folder().as_deref(), Some(base.as_deref().unwrap_or_default()), WINDOWS)
        .map(PathBuf::from)
}

// The one place the system makes a path full; its answer is still held to the rules (Windows makes `*:\` of `*:`).
#[allow(clippy::disallowed_methods)]
fn absolute(path: &Path) -> Result<PathBuf, Problem> {
    let path = plain(path)?;
    if path.as_os_str().is_empty() {
        return Err(Problem::Empty);
    }
    std::path::absolute(path).map_err(|_| Problem::NotAbsolute)
}

// The one place the workspace follows links for a path it keeps; Windows answers in the `\\?\` form.
#[allow(clippy::disallowed_methods)]
fn followed(path: &Path) -> Option<PathBuf> {
    std::fs::canonicalize(path).ok()
}

/// The full normalized path with every link followed, never in Windows' `\\?\` form. What is not on disk stays as
/// written.
pub fn resolved(path: &Path) -> Result<PathBuf, Problem> {
    let full = absolute(path)?;
    if let Some(found) = followed(&full) {
        return normal(&found);
    }
    let mut found = PathBuf::new();
    let mut on_disk = true;
    for part in full.components() {
        match part {
            Component::CurDir => {}
            Component::ParentDir => {
                found.pop();
            }
            Component::Normal(name) if on_disk => {
                let next = found.join(name);
                on_disk = next.symlink_metadata().is_ok();
                found = followed(&next).unwrap_or(next);
            }
            other => found.push(other),
        }
    }
    normal(&found)
}

/// The full normalized path, never in Windows' `\\?\` form, as `real()` of `pathrules.py` gives it: links are
/// followed except on Windows, where that turns a mapped drive into `\\server\share`.
pub fn real(path: &Path) -> Result<PathBuf, Problem> {
    if WINDOWS { normal(&absolute(path)?) } else { resolved(path) }
}

/// The `file:` URI of a full path, as Python's `Path.as_uri()` writes it for the plain form.
pub fn uri(path: &Path) -> Result<String, Problem> {
    rules::uri(text(path)?, WINDOWS)
}

/// The value of a variable such as `PYTHONPATH`: the paths, then the list already there. Its readers split it at the
/// separator even inside a folder name, so a path that holds one is refused.
pub fn env_list<I, P>(paths: I, existing: Option<&OsStr>) -> Result<OsString, Problem>
where
    I: IntoIterator<Item = P>,
    P: AsRef<Path>,
{
    let paths: Vec<P> = paths.into_iter().collect();
    let texts = paths.iter().map(|path| text(path.as_ref())).collect::<Result<Vec<_>, _>>()?;
    let existing = existing.map(typed).transpose()?;
    rules::env_list(&texts, existing, WINDOWS).map(OsString::from)
}

/// Each entry of a list variable as it is written, and the folder it names.
fn listed(value: &OsStr) -> Vec<(OsString, PathBuf)> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::{OsStrExt, OsStringExt};
        let units: Vec<u16> = value.encode_wide().collect();
        units
            .split(|unit| *unit == u16::from(b';'))
            .map(|entry| {
                let named: Vec<u16> = entry.iter().copied().filter(|unit| *unit != u16::from(b'"')).collect();
                (OsString::from_wide(entry), PathBuf::from(OsString::from_wide(&named)))
            })
            .filter(|(_, folder)| !folder.as_os_str().is_empty())
            .collect()
    }
    #[cfg(not(windows))]
    {
        use std::os::unix::ffi::OsStrExt;
        value
            .as_bytes()
            .split(|byte| *byte == b':')
            .filter(|entry| !entry.is_empty())
            .map(|entry| (OsStr::from_bytes(entry).to_owned(), PathBuf::from(OsStr::from_bytes(entry))))
            .collect()
    }
}

/// The entries of a variable such as `PATH`, split where its readers split it; every value has an answer. Windows
/// has entries in quotes and no name there holds one, so the quotes are left out.
pub fn env_entries(value: &OsStr) -> Vec<PathBuf> {
    listed(value).into_iter().map(|(_, folder)| folder).collect()
}

/// The list in `value` with only the entries `keep` takes, each as it was written.
pub fn env_kept(value: &OsStr, keep: impl Fn(&Path) -> bool) -> OsString {
    let mut list = OsString::new();
    for (written, _) in listed(value).iter().filter(|(_, folder)| keep(folder)) {
        if !list.is_empty() {
            list.push(if WINDOWS { ";" } else { ":" });
        }
        list.push(written);
    }
    list
}

/// A full path in Windows' `\\?\` form, which alone lets some programs take more than 260 characters.
pub fn long(path: &Path) -> Result<PathBuf, Problem> {
    rules::long(text(path)?, WINDOWS).map(PathBuf::from)
}

/// Refuses a path longer than `limit`, counted as Windows counts it (UTF-16 units).
pub fn check_length(path: &Path, limit: usize) -> Result<(), Problem> {
    rules::check_length(text(path)?, limit)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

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
        assert_eq!(
            real(Path::new("relative")).unwrap(),
            real(&std::env::current_dir().unwrap().join("relative")).unwrap()
        );
        assert_eq!(real(Path::new("")), Err(Problem::Empty));
        assert_eq!(resolved(Path::new("")), Err(Problem::Empty));
        #[cfg(windows)]
        {
            let verbatim = PathBuf::from(format!(r"\\?\{}", root.join("Program Files").display()));
            assert_eq!(real(&verbatim).unwrap(), root.join("Program Files"));
            assert_eq!(resolved(&verbatim).unwrap(), root.join("Program Files"));
        }
        fs::remove_dir_all(&root).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn links_are_followed_as_far_as_the_path_is_on_disk() {
        let root = scratch("links");
        fs::create_dir_all(root.join("target")).unwrap();
        std::os::unix::fs::symlink(root.join("target"), root.join("link")).unwrap();
        assert_eq!(resolved(&root.join("link")).unwrap(), root.join("target"));
        assert_eq!(real(&root.join("link").join("new").join("x")).unwrap(), root.join("target").join("new").join("x"));
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn the_host_functions_follow_the_rules_of_this_system() {
        let root = scratch("host");
        let folder = clean(format!("  \"{}\"  ", root.join("O'Neil 100%").join(".").display())).unwrap();
        assert_eq!(folder, root.join("O'Neil 100%"));
        assert_eq!(plain(&folder).unwrap(), folder);
        assert!(uri(&folder).unwrap().ends_with("/O%27Neil%20100%25"));
        assert_eq!(clean("~").unwrap(), clean(std::env::home_dir().unwrap().to_str().unwrap()).unwrap());
        assert_eq!(clean("Mimvox data"), Err(Problem::NotAbsolute));

        let separator = if WINDOWS { ";" } else { ":" };
        let listed = env_list([&folder, &root], Some(OsStr::new("already"))).unwrap();
        assert_eq!(
            listed,
            OsString::from(format!("{}{separator}{}{separator}already", folder.display(), root.display()))
        );
        assert_eq!(env_list([root.join(format!("a{separator}b"))], None), Err(Problem::ListSeparator));

        assert_eq!(check_length(&folder, folder.to_str().unwrap().len()), Ok(()));
        assert_eq!(check_length(&folder, 3), Err(Problem::TooLong));
        fs::remove_dir_all(&root).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn a_path_that_is_not_unicode_is_refused() {
        use std::os::unix::ffi::OsStrExt;
        let broken = Path::new(OsStr::from_bytes(b"/data/\xff"));
        assert_eq!(plain(broken), Err(Problem::NotUnicode));
        assert_eq!(real(broken), Err(Problem::NotUnicode));
        assert_eq!(uri(broken), Err(Problem::NotUnicode));
        assert_eq!(env_list([broken], None), Err(Problem::NotUnicode));
        assert_eq!(check_length(broken, 80), Err(Problem::NotUnicode));
    }
}
