use std::io;
use std::path::{Component, Path};

use mimvox_engine_client::path::FullPath;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use serde_json::value::RawValue;

pub(crate) const FILE: &str = "api-queue.json";
const UNREADABLE: &str = "api-queue.unreadable.json";
const VERSION: u32 = 1;

#[derive(Serialize, Deserialize)]
struct Saved<I> {
    version: u32,
    next_id: u64,
    items: Vec<I>,
}

#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Entry {
    pub(super) id: String,
    pub(super) method: String,
    pub(super) params: Value,
    pub(super) added: f64,
    pub(super) running: bool,
    pub(super) starts: u8,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) was: Option<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) commercial: bool,
    /// Where `params` names a path inside the data folder (JSON pointers): those are saved relative to it.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    inside: Vec<String>,
}

impl Entry {
    /// Its `params` are put in later.
    pub(super) fn new(n: u64, method: &str, added: f64, running: bool, starts: u8, was: Option<String>) -> Self {
        let (id, method) = (format!("queue-{n}"), method.to_owned());
        Self { id, method, params: Value::Null, added, running, starts, was, commercial: false, inside: Vec::new() }
    }

    pub(super) fn key(&self) -> (u64, f64) {
        (number(&self.id).unwrap_or_default(), self.added)
    }
}

fn number(id: &str) -> Option<u64> {
    id.strip_prefix("queue-")?.parse().ok()
}

/// Items this version cannot read, as they are in the file.
pub(super) type Kept = Vec<Box<RawValue>>;

#[derive(Default)]
pub(super) struct Contents {
    pub(super) next_id: u64,
    pub(super) items: Vec<Entry>,
    pub(super) kept: Kept,
}

impl Contents {
    pub(super) fn keys(&self) -> Vec<(u64, f64)> {
        self.items.iter().map(Entry::key).collect()
    }
}

/// The line in the folder's file, `None` when there is none to read, and whether there is one that could not be read.
pub(super) fn open(folder: &FullPath, knows: impl Fn(&str) -> bool) -> (Option<Contents>, bool) {
    let text = match folder.join(FILE).read_to_string() {
        Ok(text) => text,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return (None, false),
        Err(e) => {
            eprintln!("mimvox: the API's queue could not be read: {e}");
            return (None, true);
        }
    };
    let saved = serde_json::from_str::<Saved<Box<RawValue>>>(&text).ok().filter(|saved| saved.version == VERSION);
    let Some(saved) = saved else { return (None, true) };
    let mut out = Contents { next_id: saved.next_id, items: Vec::new(), kept: Vec::new() };
    for raw in saved.items {
        #[derive(Deserialize)]
        struct Named {
            id: String,
        }
        let id = serde_json::from_str::<Named>(raw.get()).ok().and_then(|named| number(&named.id));
        out.next_id = out.next_id.max(id.map_or(0, |id| id.saturating_add(1)));
        match serde_json::from_str::<Entry>(raw.get()) {
            Ok(mut entry) if id.is_some() && knows(&entry.method) => {
                let inside = std::mem::take(&mut entry.inside);
                to_full(&mut entry.params, &inside, folder);
                out.items.push(entry);
            }
            _ => out.kept.push(raw),
        }
    }
    (Some(out), false)
}

pub(super) fn save(folder: &FullPath, mut contents: Contents, unreadable: bool) -> io::Result<()> {
    #[derive(Serialize)]
    #[serde(untagged)]
    enum Line {
        Known(Entry),
        Kept(Box<RawValue>),
    }
    for entry in &mut contents.items {
        entry.inside = to_relative(&mut entry.params, folder);
    }
    let known = contents.items.into_iter().map(Line::Known);
    let items = known.chain(contents.kept.into_iter().map(Line::Kept)).collect();
    let text = serde_json::to_string(&Saved { version: VERSION, next_id: contents.next_id, items })?;
    if unreadable {
        match folder.join(FILE).rename(&folder.join(UNREADABLE)) {
            Ok(()) => eprintln!("mimvox: {FILE} could not be read and was kept as {UNREADABLE}"),
            Err(e) if e.kind() == io::ErrorKind::NotFound => {}
            Err(e) => return Err(e),
        }
    }
    folder.join(FILE).write_whole(text)
}

/// The paths in the folder `from` are in `to` now.
pub(super) fn moved(params: &mut Value, from: &FullPath, to: &FullPath) {
    let inside = to_relative(params, from);
    to_full(params, &inside, to);
}

fn to_full(params: &mut Value, inside: &[String], folder: &FullPath) {
    for at in inside {
        if let Some(path) = params.pointer_mut(at)
            && let Some(full) = path.as_str().and_then(|path| folder.resolve(path).ok()?.plain().ok())
        {
            *path = full.to_string_lossy().into();
        }
    }
}

fn to_relative(params: &mut Value, folder: &FullPath) -> Vec<String> {
    let mut inside = Vec::new();
    each_text(params, &mut String::new(), &mut |at, text| {
        if let Some(path) = relative(text, folder) {
            *text = path;
            inside.push(at.to_owned());
        }
    });
    inside
}

/// With `/` on every system.
fn relative(path: &str, folder: &FullPath) -> Option<String> {
    let path = Path::new(path);
    if !path.is_absolute() {
        return None;
    }
    let names = path.strip_prefix(folder.as_path()).ok().or_else(|| path.strip_prefix(folder.plain().ok()?).ok())?;
    let name = |part| if let Component::Normal(name) = part { name.to_str() } else { None };
    let names = names.components().map(name).collect::<Option<Vec<_>>>()?;
    (!names.is_empty()).then(|| names.join("/"))
}

fn each_text(value: &mut Value, at: &mut String, then: &mut impl FnMut(&str, &mut String)) {
    let len = at.len();
    match value {
        Value::String(text) => then(at, text),
        Value::Array(list) => {
            for (i, value) in list.iter_mut().enumerate() {
                at.push_str(&format!("/{i}"));
                each_text(value, at, then);
                at.truncate(len);
            }
        }
        Value::Object(fields) => {
            for (name, value) in fields.iter_mut() {
                at.push('/');
                at.push_str(&name.replace('~', "~0").replace('/', "~1"));
                each_text(value, at, then);
                at.truncate(len);
            }
        }
        _ => {}
    }
}
