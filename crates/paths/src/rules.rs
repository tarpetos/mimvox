//! The rules on text alone, the same on every host: `windows` says whose they are.

use crate::Problem;

const TRIMMED: [char; 4] = [' ', '\t', '\r', '\n'];
const FORBIDDEN: &str = "<>:\"|?*";
const RESERVED: [&str; 22] = [
    "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2",
    "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
];

fn is_separator(byte: u8) -> bool {
    byte == b'/' || byte == b'\\'
}

fn has_drive(text: &str) -> bool {
    let bytes = text.as_bytes();
    bytes.len() >= 2 && bytes[0].is_ascii_alphabetic() && bytes[1] == b':'
}

fn checked(text: &str) -> Result<&str, Problem> {
    if text.contains('\0') { Err(Problem::ForbiddenChar) } else { Ok(text) }
}

fn is_device(text: &str) -> bool {
    let bytes = text.as_bytes();
    bytes.len() >= 4
        && is_separator(bytes[0])
        && is_separator(bytes[1])
        && matches!(bytes[2], b'?' | b'.')
        && is_separator(bytes[3])
}

fn stripped(text: &str, windows: bool) -> Result<String, Problem> {
    if !windows || !is_device(text) {
        return Ok(text.to_owned());
    }
    let rest = &text[4..];
    let tail = rest.as_bytes();
    if text.as_bytes()[2] == b'?' {
        if tail.len() >= 4 && tail[..3].eq_ignore_ascii_case(b"UNC") && is_separator(tail[3]) {
            let found = format!(r"\\{}", &rest[4..]);
            if !is_device(&found) {
                return Ok(found);
            }
        } else if has_drive(rest) && tail.get(2).is_none_or(|&byte| is_separator(byte)) {
            return Ok(rest.to_owned());
        }
    }
    Err(Problem::Device)
}

/// The path without Windows' `\\?\` or `\\?\UNC\` prefix, which uv, git and file URIs cannot take.
pub fn plain(text: &str, windows: bool) -> Result<String, Problem> {
    stripped(checked(text)?, windows)
}

/// The root (`/`, `C:\` or `\\server\share\`) and the segments after it, as written.
fn split(text: &str, windows: bool) -> Result<(String, Vec<&str>), Problem> {
    if text.is_empty() {
        return Err(Problem::Empty);
    }
    if !windows {
        let rest = text.strip_prefix('/').ok_or(Problem::NotAbsolute)?;
        return Ok(("/".to_owned(), rest.split('/').collect()));
    }
    let parts: Vec<&str> = text.split(['\\', '/']).collect();
    if parts.len() >= 3 && parts[0].is_empty() && parts[1].is_empty() {
        let (server, share) = (parts[2], parts.get(3).copied().unwrap_or_default());
        if server == "?" || server == "." {
            return Err(Problem::Device);
        }
        if server.is_empty() || share.is_empty() {
            return Err(Problem::NotAbsolute);
        }
        return Ok((format!(r"\\{server}\{share}\"), parts[4..].to_vec()));
    }
    if parts.len() > 1 && parts[0].len() == 2 && has_drive(parts[0]) {
        return Ok((format!(r"{}\", parts[0]), parts[1..].to_vec()));
    }
    Err(Problem::NotAbsolute)
}

fn parts(text: &str, windows: bool) -> Result<(String, Vec<String>), Problem> {
    let text = stripped(text, windows)?;
    let (root, segments) = split(&text, windows)?;
    let mut names: Vec<String> = Vec::with_capacity(segments.len());
    for segment in segments {
        match segment {
            ".." => {
                names.pop();
            }
            "" | "." => {}
            name => names.push(name.to_owned()),
        }
    }
    Ok((root, names))
}

fn separator(windows: bool) -> &'static str {
    if windows { "\\" } else { "/" }
}

/// A full path as it is written once `.`, `..` and doubled separators are gone; nothing on disk is read.
pub fn normal(text: &str, windows: bool) -> Result<String, Problem> {
    let (root, names) = parts(checked(text)?, windows)?;
    Ok(root + &names.join(separator(windows)))
}

fn forbidden(name: &str, windows: bool) -> bool {
    name.chars().any(|c| u32::from(c) < 32 || (windows && FORBIDDEN.contains(c)))
}

fn name_problem(name: &str, windows: bool) -> Option<Problem> {
    if forbidden(name, windows) {
        return Some(Problem::ForbiddenChar);
    }
    if !windows {
        return None;
    }
    let stem = name.split('.').next().unwrap_or_default().trim_end_matches(' ');
    if RESERVED.iter().any(|reserved| reserved.eq_ignore_ascii_case(stem)) {
        Some(Problem::ReservedName)
    } else if name.ends_with('.') {
        Some(Problem::TrailingDot)
    } else if name.ends_with(' ') {
        Some(Problem::TrailingSpace)
    } else {
        None
    }
}

/// `text` taken from the folder `base` when it is not a full path itself.
fn from(base: &str, text: &str, windows: bool) -> Result<String, Problem> {
    let bytes = text.as_bytes();
    let Some(&first) = bytes.first() else { return Ok(String::new()) };
    let rooted = first == b'/' || (windows && first == b'\\');
    let full = if windows {
        has_drive(text) || (rooted && bytes.get(1).is_some_and(|&byte| is_separator(byte)))
    } else {
        rooted
    };
    if full {
        return Ok(text.to_owned());
    }
    if base.is_empty() {
        return Err(Problem::NotAbsolute);
    }
    let base = stripped(base, windows)?;
    let (root, _) = split(&base, windows)?;
    if rooted {
        return Ok(format!("{}{text}", &root[..root.len() - 1]));
    }
    Ok(format!("{base}{}{text}", separator(windows)))
}

/// A folder a person typed or pasted, as a full normalized path: without the spaces and the one pair of quotes around
/// it, with `~` as `home`. A path that is not full is taken from `base` when given, as a command line takes it from
/// the working folder.
pub fn clean(text: &str, home: Option<&str>, base: Option<&str>, windows: bool) -> Result<String, Problem> {
    let mut text = checked(text)?.trim_matches(TRIMMED);
    let bytes = text.as_bytes();
    if bytes.len() >= 2 && bytes[0] == bytes[bytes.len() - 1] && matches!(bytes[0], b'"' | b'\'') {
        text = text[1..text.len() - 1].trim_matches(TRIMMED);
    }
    let mut text = stripped(text, windows)?;
    if let Some(rest) = text.strip_prefix('~')
        && rest.chars().next().is_none_or(|c| c == '/' || (windows && c == '\\'))
    {
        let home = checked(home.unwrap_or_default())?;
        if home.is_empty() {
            return Err(Problem::NotAbsolute);
        }
        text = format!("{}{rest}", stripped(home, windows)?);
    } else if let Some(base) = base {
        text = from(checked(base)?, &text, windows)?;
    }
    let (root, names) = parts(&text, windows)?;
    if root.split('\\').skip(2).take(2).any(|part| forbidden(part, windows)) {
        return Err(Problem::ForbiddenChar);
    }
    if let Some(problem) = names.iter().find_map(|name| name_problem(name, windows)) {
        return Err(problem);
    }
    // What is typed is trimmed, so a last name that ends in a space would not be read back as itself.
    if names.last().is_some_and(|name| name.ends_with(' ')) {
        return Err(Problem::TrailingSpace);
    }
    Ok(root + &names.join(separator(windows)))
}

fn quote(out: &mut String, text: &str) {
    for byte in text.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'.' | b'-' | b'~' | b'/') {
            out.push(char::from(byte));
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
}

/// The `file:` URI of a full path, as Python's `Path.as_uri()` writes it for the plain form.
pub fn uri(text: &str, windows: bool) -> Result<String, Problem> {
    let (root, names) = parts(checked(text)?, windows)?;
    let mut out = String::from("file:");
    if !windows {
        out.push_str("///");
    } else if root.starts_with(r"\\") {
        quote(&mut out, &root.replace('\\', "/"));
    } else {
        out.push_str("///");
        out.push_str(&root[..2]);
        out.push('/');
    }
    quote(&mut out, &names.join("/"));
    Ok(out)
}

/// A full path in Windows' `\\?\` form, which alone lets some programs take more than 260 characters. Windows reads
/// that form as written, so it is normalized here; on other systems it is the normalized path.
pub fn long(text: &str, windows: bool) -> Result<String, Problem> {
    let (root, names) = parts(checked(text)?, windows)?;
    if !windows {
        return Ok(root + &names.join("/"));
    }
    let prefix = match root.strip_prefix(r"\\") {
        Some(share) => format!(r"\\?\UNC\{share}"),
        None => format!(r"\\?\{root}"),
    };
    Ok(prefix + &names.join("\\"))
}

fn list_separator(windows: bool) -> &'static str {
    if windows { ";" } else { ":" }
}

/// The value of a variable such as `PYTHONPATH`: the paths, then the list already there. Its readers split it at the
/// separator even inside a folder name, so a path that holds one is refused.
pub fn env_list(paths: &[&str], existing: Option<&str>, windows: bool) -> Result<String, Problem> {
    let separator = list_separator(windows);
    let mut entries = Vec::with_capacity(paths.len() + 1);
    for path in paths {
        let text = stripped(checked(path)?, windows)?;
        if text.is_empty() {
            return Err(Problem::Empty);
        }
        if text.contains(separator) {
            return Err(Problem::ListSeparator);
        }
        if windows && text.contains('"') {
            return Err(Problem::ForbiddenChar);
        }
        entries.push(text);
    }
    if let Some(existing) = existing.filter(|existing| !existing.is_empty()) {
        entries.push(checked(existing)?.to_owned());
    }
    Ok(entries.join(separator))
}

/// The entries of a variable such as `PATH`, split where its readers split it. Windows has entries in quotes and
/// no name there holds one, so the quotes are left out.
pub fn env_entries(text: &str, windows: bool) -> Result<Vec<String>, Problem> {
    Ok(checked(text)?
        .split(list_separator(windows))
        .map(|entry| if windows { entry.replace('"', "") } else { entry.to_owned() })
        .filter(|entry| !entry.is_empty())
        .collect())
}

/// Refuses a path longer than `limit`, counted as Windows counts it (UTF-16 units).
pub fn check_length(text: &str, limit: usize) -> Result<(), Problem> {
    if checked(text)?.encode_utf16().count() > limit { Err(Problem::TooLong) } else { Ok(()) }
}
