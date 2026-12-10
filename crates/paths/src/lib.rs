//! Every path in the form its consumer takes, or a [`Problem`] with a stable key; never anything in between. The
//! rules are those of `engine/src/mimvox_engine/pathrules.py`, and both are tested with
//! `engine/tests/path_cases.json`.
//!
//! [`rules`] only reads its arguments. The functions here are this computer's: `~` and the working folder are asked
//! for when the text needs them and never otherwise, and `..` is taken on the disk where the system takes it there.

pub mod rules;

use std::ffi::{OsStr, OsString};
use std::fmt;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Problem {
    Empty,
    NotAbsolute,
    NotUnicode,
    NotNormal,
    Device,
    ForbiddenChar,
    ReservedName,
    TrailingDot,
    TrailingSpace,
    TooLong,
    ListSeparator,
}

impl Problem {
    pub const ALL: [Problem; 11] = [
        Problem::Empty,
        Problem::NotAbsolute,
        Problem::NotUnicode,
        Problem::NotNormal,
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
            Problem::NotNormal => "path.not_normal",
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
/// What separates the entries of `PATH` on this computer.
pub const LIST_SEPARATOR: &str = if WINDOWS { ";" } else { ":" };

fn text(path: &Path) -> Result<&str, Problem> {
    path.to_str().ok_or(Problem::NotUnicode)
}

fn typed(text: &OsStr) -> Result<&str, Problem> {
    text.to_str().ok_or(Problem::NotUnicode)
}

fn owned(path: PathBuf) -> Result<String, Problem> {
    path.into_os_string().into_string().map_err(|_| Problem::NotUnicode)
}

fn own_folder() -> Result<String, Problem> {
    // `home_dir` alone looks past a `HOME` that is set to nothing; here that is an answer, as it is in pathrules.py.
    let named = std::env::var_os(if WINDOWS { "USERPROFILE" } else { "HOME" }).map(PathBuf::from);
    let found = if WINDOWS { named } else { named.or_else(std::env::home_dir) };
    owned(found.unwrap_or_default())
}

// The one place the workspace asks for the working folder, and only for a path that is not full.
#[allow(clippy::disallowed_methods)]
fn working_folder() -> Result<String, Problem> {
    owned(std::env::current_dir().map_err(|_| Problem::NotAbsolute)?)
}

/// The path without Windows' `\\?\` or `\\?\UNC\` prefix, which uv, git and file URIs cannot take. Windows reads a
/// name in the two forms differently (a dot or space at its end, `NUL`, `..`): such a path is refused.
pub fn plain(path: &Path) -> Result<PathBuf, Problem> {
    rules::plain(text(path)?, WINDOWS).map(PathBuf::from)
}

/// A full path as it is written once `.` and doubled separators are gone; nothing on disk is read. `..` is taken out
/// as Windows takes it out, before any link. Elsewhere only the disk knows where a `..` after a name leads, so there
/// it is refused: [`given`] and [`resolved`] look.
pub fn normal(path: &Path) -> Result<PathBuf, Problem> {
    rules::normal(text(path)?, WINDOWS).map(PathBuf::from)
}

/// `text` with the links in it followed as the system follows them: all of them, or only those a `..` comes after.
/// A chain of more than 40 links is refused, as the system refuses to open it.
// The one place the workspace reads where a link leads.
#[cfg(unix)]
#[allow(clippy::disallowed_methods)]
fn walked(text: &str, every: bool) -> Result<String, Problem> {
    use std::os::unix::ffi::{OsStrExt, OsStringExt};
    let mut rest: Vec<Vec<u8>> = text.as_bytes().split(|byte| *byte == b'/').rev().map(<[u8]>::to_vec).collect();
    let mut found = PathBuf::from("/");
    let mut links = 0;
    while let Some(part) = rest.pop() {
        match part.as_slice() {
            b"" | b"." => continue,
            b".." => {
                found.pop();
                continue;
            }
            _ => {}
        }
        let next = found.join(OsString::from_vec(part));
        let target = if every || rest.iter().any(|part| part == b"..") { std::fs::read_link(&next).ok() } else { None };
        let Some(target) = target else {
            found = next;
            continue;
        };
        links += 1;
        if links > 40 {
            return Err(Problem::NotNormal);
        }
        let target = target.as_os_str().as_bytes();
        if target.first() == Some(&b'/') {
            found = PathBuf::from("/");
        }
        rest.extend(target.split(|byte| *byte == b'/').rev().map(<[u8]>::to_vec));
    }
    owned(found)
}

fn taken(text: &OsStr, is_typed: bool, base: rules::Asked) -> Result<PathBuf, Problem> {
    let full = rules::written(typed(text)?, is_typed, WINDOWS, Some(&own_folder), base)?;
    #[cfg(unix)]
    let full = if full.contains("/..") { walked(&full, false)? } else { full };
    rules::checked(&full, WINDOWS).map(PathBuf::from)
}

/// A folder a person typed or pasted into a field that shows it back, as a full normalized path: without the spaces,
/// direction marks and the one pair of quotes around it, with `~` as the user's own folder.
pub fn clean(text: impl AsRef<OsStr>) -> Result<PathBuf, Problem> {
    taken(text.as_ref(), true, None)
}

/// A path from a file the program wrote, as a full normalized path: nothing around it is taken away, and one that is
/// not full is refused.
pub fn exact(text: impl AsRef<OsStr>) -> Result<PathBuf, Problem> {
    taken(text.as_ref(), false, None)
}

/// [`exact`] for a command line or a variable: a path that is not full is taken from the working folder, which is
/// not looked at for a full one. One that starts with a space, a quote or `~name` is refused; it would make a folder
/// of that name there.
pub fn given(text: impl AsRef<OsStr>) -> Result<PathBuf, Problem> {
    taken(text.as_ref(), false, Some(&working_folder))
}

/// The path in the variable `name` ([`given`]); `None` when the variable holds nothing.
pub fn from_env(name: &str) -> Result<Option<PathBuf>, Problem> {
    std::env::var_os(name).filter(|value| !value.is_empty()).map(given).transpose()
}

// The one place the workspace follows links through the system; Windows answers in the `\\?\` form.
#[cfg(not(unix))]
#[allow(clippy::disallowed_methods)]
fn followed(path: &Path) -> Option<PathBuf> {
    std::fs::canonicalize(path).ok()
}

#[cfg(not(unix))]
fn followed_far(full: &Path) -> PathBuf {
    use std::path::Component;
    if let Some(found) = followed(full) {
        return found;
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
    found
}

// Windows makes a path full by its own rules (the drive's folder, `..` before any link); its answer is still held
// to the rules (it makes `*:\` of `*:`).
#[cfg(not(unix))]
#[allow(clippy::disallowed_methods)]
fn on_this_computer(plain: &str, follow: bool) -> Result<String, Problem> {
    let full = std::path::absolute(plain).map_err(|_| Problem::NotAbsolute)?;
    owned(if follow { followed_far(&full) } else { full })
}

#[cfg(unix)]
fn on_this_computer(full: &str, _follow: bool) -> Result<String, Problem> {
    walked(full, true)
}

fn found(path: &Path, follow: bool) -> Result<PathBuf, Problem> {
    let full = rules::written(text(path)?, false, WINDOWS, None, Some(&working_folder))?;
    // A link can lead to any name, so the system's answer is held to the rules too.
    rules::checked(&on_this_computer(&full, follow)?, WINDOWS).map(PathBuf::from)
}

/// The full normalized path with every link followed, never in Windows' `\\?\` form. What is not on disk stays as
/// written.
pub fn resolved(path: &Path) -> Result<PathBuf, Problem> {
    found(path, true)
}

/// The full normalized path, never in Windows' `\\?\` form, as `real()` of `pathrules.py` gives it: links are
/// followed except on Windows, where that turns a mapped drive into `\\server\share`.
pub fn real(path: &Path) -> Result<PathBuf, Problem> {
    found(path, !WINDOWS)
}

#[cfg(unix)]
type Place = (u64, u64);
#[cfg(not(unix))]
type Place = PathBuf;

#[cfg(unix)]
fn place(path: &Path) -> Option<Place> {
    use std::os::unix::fs::MetadataExt;
    std::fs::metadata(path).ok().map(|found| (found.dev(), found.ino()))
}

#[cfg(not(unix))]
fn place(path: &Path) -> Option<Place> {
    followed(path)
}

/// What the deepest part of `path` that is on disk is there, and the names after it.
fn anchor(path: &Path) -> (Option<Place>, Vec<OsString>) {
    let mut after = Vec::new();
    for part in path.ancestors() {
        if let Some(found) = place(part) {
            after.reverse();
            return (Some(found), after);
        }
        after.push(part.file_name().unwrap_or(part.as_os_str()).to_owned());
    }
    after.reverse();
    (None, after)
}

/// Whether the two name one place on this computer. The disk is asked, so letter case and the form of accented
/// letters count exactly where the system makes them count; names not on disk yet are compared as written.
pub fn same(first: &Path, second: &Path) -> Result<bool, Problem> {
    Ok(anchor(&resolved(first)?) == anchor(&resolved(second)?))
}

/// Whether `path` is `folder` or under it, by [`same`].
pub fn inside(path: &Path, folder: &Path) -> Result<bool, Problem> {
    let wanted = anchor(&resolved(folder)?);
    Ok(resolved(path)?.ancestors().any(|part| anchor(part) == wanted))
}

/// The `file:` URI of a full path, as Python's `Path.as_uri()` writes it for the plain form.
pub fn uri(path: &Path) -> Result<String, Problem> {
    rules::uri(text(path)?, WINDOWS)
}

/// Refuses a folder whose path holds the character that separates the entries of `PATH`: its tools could not be put
/// on such a list.
pub fn check_separator(path: &Path) -> Result<(), Problem> {
    rules::check_separator(text(path)?, WINDOWS)
}

/// The value of a variable such as `PYTHONPATH`: the paths, then the list already there, which is kept as it is.
/// Each path has to be a full normalized one, and without the separator: the readers of a list split it even inside
/// a folder name.
pub fn env_list<I, P>(paths: I, existing: Option<&OsStr>) -> Result<OsString, Problem>
where
    I: IntoIterator<Item = P>,
    P: AsRef<Path>,
{
    let paths: Vec<P> = paths.into_iter().collect();
    let texts = paths.iter().map(|path| text(path.as_ref())).collect::<Result<Vec<_>, _>>()?;
    let mut list = OsString::from(rules::env_list(&texts, None, WINDOWS)?);
    if let Some(existing) = existing.filter(|existing| !existing.is_empty()) {
        if !list.is_empty() {
            list.push(LIST_SEPARATOR);
        }
        list.push(existing);
    }
    Ok(list)
}

/// Starts `command` in `folder`, which has to be a full normalized path: the one place a program of the workspace is
/// given a working folder.
#[allow(clippy::disallowed_methods)]
pub fn start_in(command: &mut std::process::Command, folder: &Path) -> Result<(), Problem> {
    let written = text(folder)?;
    if rules::checked(written, WINDOWS)? != written {
        return Err(Problem::NotNormal);
    }
    command.current_dir(folder);
    Ok(())
}

/// Each entry of a list variable as it is written, and the folder it names.
fn listed(value: &OsStr) -> Vec<(OsString, PathBuf)> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::{OsStrExt, OsStringExt};
        const QUOTE: u16 = b'"' as u16;
        const END: u16 = b';' as u16;
        let units: Vec<u16> = value.encode_wide().collect();
        let mut entries = Vec::new();
        let mut quoted = false;
        let mut start = 0;
        for at in 0..=units.len() {
            let unit = units.get(at).copied();
            if unit == Some(QUOTE) {
                quoted = !quoted;
            }
            if unit.is_some() && (unit != Some(END) || quoted) {
                continue;
            }
            let written = &units[start..at];
            let named: Vec<u16> = written.iter().copied().filter(|unit| *unit != QUOTE).collect();
            if !named.is_empty() {
                entries.push((OsString::from_wide(written), PathBuf::from(OsString::from_wide(&named))));
            }
            start = at + 1;
        }
        entries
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

/// The entries of a variable such as `PATH`, each as it is written there, also one that is not Unicode. On Windows
/// quotes keep a `;` inside an entry and are not part of it, as cmd and `std::env::split_paths` read.
pub fn env_entries(value: &OsStr) -> Vec<PathBuf> {
    listed(value).into_iter().map(|(_, folder)| folder).collect()
}

/// The list in `value` with only the entries `keep` takes, each as it was written.
pub fn env_kept(value: &OsStr, keep: impl Fn(&Path) -> bool) -> OsString {
    let mut list = OsString::new();
    for (written, _) in listed(value).iter().filter(|(_, folder)| keep(folder)) {
        if !list.is_empty() {
            list.push(LIST_SEPARATOR);
        }
        list.push(written);
    }
    list
}

/// A full path in Windows' `\\?\` form, which alone lets some programs take more than 260 characters. Windows reads
/// that form as written, so a name it reads otherwise in the plain form is refused.
pub fn long(path: &Path) -> Result<PathBuf, Problem> {
    rules::long(text(path)?, WINDOWS).map(PathBuf::from)
}

/// Refuses a path longer than `limit`, counted as Windows counts it (UTF-16 units).
pub fn check_length(path: &Path, limit: usize) -> Result<(), Problem> {
    rules::check_length(text(path)?, limit)
}
