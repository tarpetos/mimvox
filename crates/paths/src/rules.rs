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

/// The path without Windows' `\\?\` or `\\?\UNC\` prefix, which uv, git and file URIs cannot take.
pub fn plain(text: &str, windows: bool) -> Result<String, Problem> {
    let bytes = text.as_bytes();
    let prefixed = windows
        && bytes.len() >= 4
        && is_separator(bytes[0])
        && is_separator(bytes[1])
        && matches!(bytes[2], b'?' | b'.')
        && is_separator(bytes[3]);
    if !prefixed {
        return Ok(text.to_owned());
    }
    let rest = &text[4..];
    let tail = rest.as_bytes();
    if bytes[2] == b'?' {
        if tail.len() >= 4 && tail[..3].eq_ignore_ascii_case(b"UNC") && is_separator(tail[3]) {
            return Ok(format!(r"\\{}", &rest[4..]));
        }
        if has_drive(rest) && tail.get(2).is_none_or(|&byte| is_separator(byte)) {
            return Ok(rest.to_owned());
        }
    }
    Err(Problem::Device)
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

fn normalized(segments: Vec<&str>) -> Vec<&str> {
    let mut names = Vec::with_capacity(segments.len());
    for segment in segments {
        match segment {
            ".." => {
                names.pop();
            }
            "" | "." => {}
            name => names.push(name),
        }
    }
    names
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

/// A folder a person typed or pasted, as a full normalized path: without the spaces and the one pair of quotes around
/// it, with `~` as `home`.
pub fn clean(text: &str, home: Option<&str>, windows: bool) -> Result<String, Problem> {
    let mut text = text.trim_matches(TRIMMED);
    let bytes = text.as_bytes();
    if bytes.len() >= 2 && bytes[0] == bytes[bytes.len() - 1] && matches!(bytes[0], b'"' | b'\'') {
        text = text[1..text.len() - 1].trim_matches(TRIMMED);
    }
    let mut text = plain(text, windows)?;
    if let Some(rest) = text.strip_prefix('~')
        && rest.chars().next().is_none_or(|c| c == '/' || (windows && c == '\\'))
    {
        let home = home.filter(|home| !home.is_empty()).ok_or(Problem::NotAbsolute)?;
        text = format!("{}{rest}", plain(home, windows)?);
    }
    let (root, segments) = split(&text, windows)?;
    let names = normalized(segments);
    if root.split('\\').skip(2).take(2).any(|part| forbidden(part, windows)) {
        return Err(Problem::ForbiddenChar);
    }
    if let Some(problem) = names.iter().find_map(|name| name_problem(name, windows)) {
        return Err(problem);
    }
    Ok(root + &names.join(if windows { "\\" } else { "/" }))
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
    let text = plain(text, windows)?;
    let (root, segments) = split(&text, windows)?;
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
    quote(&mut out, &normalized(segments).join("/"));
    Ok(out)
}

/// The value of a variable such as `PYTHONPATH`: the paths, then the list already there. Its readers split it at the
/// separator even inside a folder name, so a path that holds one is refused.
pub fn env_list(paths: &[&str], existing: Option<&str>, windows: bool) -> Result<String, Problem> {
    let separator = if windows { ";" } else { ":" };
    let mut entries = Vec::with_capacity(paths.len() + 1);
    for path in paths {
        let text = plain(path, windows)?;
        if text.is_empty() {
            return Err(Problem::Empty);
        }
        if text.contains(separator) {
            return Err(Problem::ListSeparator);
        }
        entries.push(text);
    }
    if let Some(existing) = existing.filter(|existing| !existing.is_empty()) {
        entries.push(existing.to_owned());
    }
    Ok(entries.join(separator))
}

/// Refuses a path longer than `limit`, counted as Windows counts it (UTF-16 units).
pub fn check_length(text: &str, limit: usize) -> Result<(), Problem> {
    if text.encode_utf16().count() > limit { Err(Problem::TooLong) } else { Ok(()) }
}
