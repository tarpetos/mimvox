//! The rules on text alone, the same on every host: `windows` says whose they are. Nothing here reads the disk, the
//! environment or the working folder.

use crate::Problem;

/// Around a pasted path: spaces, line ends and the direction marks Explorer's "Copy as path" adds.
const TRIMMED: [char; 6] = [' ', '\t', '\r', '\n', '\u{202a}', '\u{202c}'];
/// A path that is not full and starts with one of these was meant as another path, not as a folder of that name.
const MISREAD: [char; 7] = [' ', '"', '\'', '\u{201c}', '\u{201d}', '\u{2018}', '\u{2019}'];
const FORBIDDEN: &str = "<>:\"|?*";

/// A folder that is asked for only when the text needs it.
pub type Asked<'a> = Option<&'a dyn Fn() -> Result<String, Problem>>;

fn is_separator(byte: u8) -> bool {
    byte == b'/' || byte == b'\\'
}

fn separates(c: char, windows: bool) -> bool {
    c == '/' || (windows && c == '\\')
}

fn has_drive(text: &str) -> bool {
    let bytes = text.as_bytes();
    bytes.len() >= 2 && bytes[0].is_ascii_alphabetic() && bytes[1] == b':'
}

fn nul_free(text: &str) -> Result<&str, Problem> {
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

/// C0, DEL, C1, the line and paragraph separators and the marks that turn the direction of text.
fn is_control(c: char) -> bool {
    let code = u32::from(c);
    code < 32 || (127..160).contains(&code) || (0x2028..=0x202E).contains(&code) || (0x2066..=0x2069).contains(&code)
}

/// The names `ntpath.isreserved()` of Python 3.13 knows, which follow "Naming Files, Paths, and Namespaces".
fn is_reserved(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or_default().trim_end_matches(' ').to_uppercase();
    let port = stem.strip_prefix("COM").or_else(|| stem.strip_prefix("LPT"));
    matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$")
        || port.is_some_and(|n| n.chars().count() == 1 && "123456789\u{b9}\u{b2}\u{b3}".contains(n))
}

fn name_problem(name: &str, windows: bool) -> Option<Problem> {
    if name.chars().any(|c| is_control(c) || (windows && FORBIDDEN.contains(c))) {
        Some(Problem::ForbiddenChar)
    } else if !windows {
        None
    } else if is_reserved(name) {
        Some(Problem::ReservedName)
    } else if name.ends_with('.') {
        Some(Problem::TrailingDot)
    } else if name.ends_with(' ') {
        Some(Problem::TrailingSpace)
    } else {
        None
    }
}

fn stripped(text: &str, windows: bool) -> Result<String, Problem> {
    if !windows || !is_device(text) {
        return Ok(text.to_owned());
    }
    let rest = &text[4..];
    let tail = rest.as_bytes();
    let asks = text.as_bytes()[2] == b'?';
    let (found, names) = if asks && tail.len() >= 4 && tail[..3].eq_ignore_ascii_case(b"UNC") && is_separator(tail[3]) {
        (format!(r"\\{}", &rest[4..]), &rest[4..])
    } else if asks && has_drive(rest) && tail.get(2).is_some_and(|&byte| is_separator(byte)) {
        (rest.to_owned(), &rest[3..])
    } else {
        return Err(Problem::Device);
    };
    if is_device(&found) {
        return Err(Problem::Device);
    }
    if text.starts_with(r"\\?\") {
        // Windows takes this form as written, and the plain form not: only a path both read alike is converted.
        if rest.contains('/') {
            return Err(Problem::ForbiddenChar);
        }
        let mut written: Vec<&str> = names.split('\\').collect();
        if written.last() == Some(&"") {
            written.pop();
        }
        for name in written {
            if matches!(name, "" | "." | "..") {
                return Err(Problem::NotNormal);
            }
            if let Some(problem) = name_problem(name, true) {
                return Err(problem);
            }
        }
    }
    Ok(found)
}

/// The path without Windows' `\\?\` or `\\?\UNC\` prefix, which uv, git and file URIs cannot take. Windows reads a
/// name in the two forms differently (a dot or space at its end, `NUL`, `..`): such a path is refused.
pub fn plain(text: &str, windows: bool) -> Result<String, Problem> {
    stripped(nul_free(text)?, windows)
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
        return Ok((format!(r"\\{server}\{share}\"), parts.get(4..).unwrap_or_default().to_vec()));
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
            ".." if !windows && !names.is_empty() => return Err(Problem::NotNormal),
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

/// A full path as it is written once `.` and doubled separators are gone; nothing on disk is read. `..` is taken out
/// as Windows takes it out, before any link. Elsewhere only the disk knows where a `..` after a name leads, so there
/// it is `path.not_normal`.
pub fn normal(text: &str, windows: bool) -> Result<String, Problem> {
    let (root, names) = parts(nul_free(text)?, windows)?;
    Ok(root + &names.join(separator(windows)))
}

/// The normalized full path, with every name one the system can hold.
pub fn checked(text: &str, windows: bool) -> Result<String, Problem> {
    let (root, names) = parts(nul_free(text)?, windows)?;
    let shared = root.split('\\').skip(2).take(2);
    if let Some(problem) = shared.chain(names.iter().map(String::as_str)).find_map(|name| name_problem(name, windows)) {
        return Err(problem);
    }
    Ok(root + &names.join(separator(windows)))
}

fn is_full(text: &str, windows: bool) -> bool {
    let bytes = text.as_bytes();
    if !windows {
        return bytes.first() == Some(&b'/');
    }
    (has_drive(text) && bytes.get(2).is_some_and(|&byte| is_separator(byte)))
        || (bytes.len() >= 2 && is_separator(bytes[0]) && is_separator(bytes[1]))
}

fn asked(folder: &dyn Fn() -> Result<String, Problem>, windows: bool) -> Result<String, Problem> {
    let folder = folder()?;
    stripped(nul_free(&folder)?, windows)
}

/// `text` as a full path, not yet normalized: what is typed loses the spaces, direction marks and the one pair of
/// quotes around it, `~` is `home`, and a path that is not full is taken from `base`. Both are asked for only when
/// the text needs them.
pub fn written(text: &str, typed: bool, windows: bool, home: Asked, base: Asked) -> Result<String, Problem> {
    let mut text = nul_free(text)?;
    if typed {
        text = text.trim_matches(TRIMMED);
        let bytes = text.as_bytes();
        if bytes.len() >= 2 && bytes[0] == bytes[bytes.len() - 1] && matches!(bytes[0], b'"' | b'\'') {
            text = text[1..text.len() - 1].trim_matches(TRIMMED);
        }
    }
    let Some(first) = text.chars().next() else { return Err(Problem::Empty) };
    let text = stripped(text, windows)?;
    if let Some(rest) = text.strip_prefix('~') {
        let own = rest.chars().next().is_none_or(|c| separates(c, windows));
        let Some(home) = home.filter(|_| own) else { return Err(Problem::NotAbsolute) };
        let folder = asked(home, windows)?;
        if !is_full(&folder, windows) {
            return Err(Problem::NotAbsolute);
        }
        return Ok(folder + rest);
    }
    if is_full(&text, windows) {
        return Ok(text);
    }
    let named = MISREAD.contains(&first) || (windows && has_drive(&text));
    let Some(base) = base.filter(|_| !named) else { return Err(Problem::NotAbsolute) };
    let folder = asked(base, windows)?;
    if folder.is_empty() {
        return Err(Problem::NotAbsolute);
    }
    let (root, _) = split(&folder, windows)?;
    if separates(first, windows) {
        return Ok(format!("{}{text}", &root[..root.len() - 1]));
    }
    Ok(format!("{folder}{}{text}", separator(windows)))
}

fn taken(text: &str, typed: bool, home: Option<&str>, base: Option<&str>, windows: bool) -> Result<String, Problem> {
    let home = home.map(|home| move || Ok(home.to_owned()));
    let base = base.map(|base| move || Ok(base.to_owned()));
    let full = written(
        text,
        typed,
        windows,
        home.as_ref().map(|home| home as &dyn Fn() -> Result<String, Problem>),
        base.as_ref().map(|base| base as &dyn Fn() -> Result<String, Problem>),
    )?;
    checked(&full, windows)
}

/// A folder a person typed or pasted into a field that shows it back, as a full normalized path: without the spaces,
/// direction marks and the one pair of quotes around it, with `~` as `home`.
pub fn clean(text: &str, home: Option<&str>, windows: bool) -> Result<String, Problem> {
    taken(text, true, home, None, windows)
}

/// A path from a file, a variable or a command line, as a full normalized path: nothing around it is taken away.
/// One that is not full is taken from `base` when given, and is refused when it starts with a space, a quote or
/// `~name`, which would make a folder of that name there.
pub fn exact(text: &str, home: Option<&str>, base: Option<&str>, windows: bool) -> Result<String, Problem> {
    taken(text, false, home, base, windows)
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
    let (root, names) = parts(nul_free(text)?, windows)?;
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
/// that form as written, so a name it reads otherwise in the plain form is refused; on other systems it is the
/// normalized path.
pub fn long(text: &str, windows: bool) -> Result<String, Problem> {
    if !windows {
        return normal(text, windows);
    }
    let text = checked(text, windows)?;
    Ok(match text.strip_prefix(r"\\") {
        Some(share) => format!(r"\\?\UNC\{share}"),
        None => format!(r"\\?\{text}"),
    })
}

fn list_separator(windows: bool) -> char {
    if windows { ';' } else { ':' }
}

/// Refuses a folder whose path holds the character that separates the entries of `PATH`: its tools could not be put
/// on such a list.
pub fn check_separator(text: &str, windows: bool) -> Result<(), Problem> {
    if nul_free(text)?.contains(list_separator(windows)) { Err(Problem::ListSeparator) } else { Ok(()) }
}

/// The value of a variable such as `PYTHONPATH`: the paths, then the list already there, which is kept as it is.
/// Each path has to be a full normalized one, and without the separator: the readers of a list split it even inside
/// a folder name.
pub fn env_list(paths: &[&str], existing: Option<&str>, windows: bool) -> Result<String, Problem> {
    let mut entries = Vec::with_capacity(paths.len() + 1);
    for path in paths {
        if nul_free(path)?.is_empty() {
            return Err(Problem::Empty);
        }
        let text = stripped(path, windows)?;
        if checked(&text, windows)? != text {
            return Err(Problem::NotNormal);
        }
        check_separator(&text, windows)?;
        entries.push(text);
    }
    if let Some(existing) = existing.filter(|existing| !existing.is_empty()) {
        entries.push(existing.to_owned());
    }
    Ok(entries.join(&list_separator(windows).to_string()))
}

/// The entries of a variable such as `PATH`, each as it is written there. On Windows quotes keep a `;` inside an
/// entry and are not part of it, as cmd and `std::env::split_paths` read.
pub fn env_entries(text: &str, windows: bool) -> Vec<String> {
    let mut entries = vec![String::new()];
    let mut quoted = false;
    for c in text.chars() {
        if windows && c == '"' {
            quoted = !quoted;
        } else if c == list_separator(windows) && !quoted {
            entries.push(String::new());
        } else if let Some(entry) = entries.last_mut() {
            entry.push(c);
        }
    }
    entries.retain(|entry| !entry.is_empty());
    entries
}

/// Refuses a path longer than `limit`, counted as Windows counts it (UTF-16 units).
pub fn check_length(text: &str, limit: usize) -> Result<(), Problem> {
    if nul_free(text)?.encode_utf16().count() > limit { Err(Problem::TooLong) } else { Ok(()) }
}
