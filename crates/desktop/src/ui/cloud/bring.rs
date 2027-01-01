//! The results of a job: fetched, put in place, and the item done.

use super::desk::{self, At, Cloud, Gauge, Over};
use super::run::{both, ends, fails, give_up, hold, is_step_free, known, leave, note};
use super::wire::Trouble;
use super::{begun, book, join, model, texts};
use crate::engine::path::FullPath;
use crate::i18n::{t, tn};
use crate::state::AppState;
use crate::ui::away::shelf::Shelf;
use crate::ui::away::{self, fetch};
use crate::ui::queue::{self, Away, Item, Kind, Phase};
use crate::ui::{history, licence, redub, trash};
use mimvox_licence::cloud::{Made, State, wav_ms};
use serde_json::{Value, json};
use std::io;
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

/// Fetches the next result that is not here; with all of them here, puts them in place.
pub(super) fn gather(s: &mut AppState, item: &Item, away: &Away) {
    if !is_step_free(s, item) {
        return;
    }
    if begun::takes(s, item) {
        return;
    }
    let is_book = item.kind == Kind::Book;
    let known = s.cloud.desk.known(item);
    if known.gone.is_some() && !is_book {
        return salvage(s, item, away);
    }
    let next = if is_book { known.next_chapter() } else { known.missing() };
    if let Some(made) = next.cloned() {
        let size = |made: &Made| made.bytes;
        let here = known.listed.values().filter(|made| known.here.contains_key(&made.name)).map(size).sum();
        let all = known.listed.values().map(size).sum();
        fetch_one(s, item, made, here, all);
    } else if is_book && known.is_settled() {
        book::count(s, item);
    } else if known.is_listed() {
        put_in_place(s, item, away);
    } else if away.phase == Phase::Fetching
        && matches!(known.state, Some(State::Starting | State::Making | State::Unknown))
    {
        note(s, item.id, |away| away.phase = Phase::Making);
    }
}

fn fetch_one(s: &mut AppState, item: &Item, made: Made, before: u64, all: u64) {
    let id = item.id;
    let (Some(data), Some(folder)) = (away::data(s), away::folder(s, id)) else { return };
    let book = (item.kind == Kind::Book && item.begun().is_none()).then(|| item.text.clone());
    let (name, sha256) = (made.name.clone(), made.sha256.clone());
    let is_damaged = Arc::new(AtomicBool::new(false));
    let was_damaged = is_damaged.clone();
    let fetch_file = move |cloud: &dyn Cloud, gauge: &Gauge, made: &Made, folder: &FullPath| {
        let dest = folder.child(&made.name).map_err(|_| Trouble::Unwritable)?;
        let got = |bytes| gauge.goes_on(before + bytes, all);
        if fetch::landed_as(folder, FIRST).is_some() {
            return Ok(());
        }
        // One that is not whole stays until the new one takes its name: it may be all there is.
        if dest.is_file() {
            if cloud.is_whole(made, &dest).map_err(|_| Trouble::Unwritable)? {
                return Ok(());
            }
            is_damaged.store(true, Ordering::Relaxed);
        }
        cloud.get(made, &dest, &got)
    };
    let work = move |cloud: &dyn Cloud, gauge: &Gauge| {
        let Some(title) = book else { return fetch_file(cloud, gauge, &made, &folder).map(|()| None) };
        let unwritable = |e: io::Error| {
            eprintln!("mimvox: a chapter from the cloud was not put in place: {e}");
            Trouble::Unwritable
        };
        let mut shelf = Shelf::open(&data, &folder, &title).map_err(unwritable)?;
        if !shelf.holds(&made.name, &made.sha256, made.bytes) {
            fetch_file(cloud, gauge, &made, &folder)?;
            shelf.put(&made.name, &made.sha256, made.bytes).map_err(unwritable)?;
        }
        Ok(shelf.folder())
    };
    desk::run(s, At::Step(id), work, move |s, end| {
        if was_damaged.load(Ordering::Relaxed) {
            is_cut(s, id, vec![name.clone()]);
        }
        fetched(s, id, name, sha256, end);
    });
}

fn fetched(s: &mut AppState, id: u64, name: String, sha256: String, end: Result<Option<FullPath>, Trouble>) {
    let is_book = s.queue.get(id).is_some_and(|item| item.kind == Kind::Book);
    let Some(known) = known(s, id) else { return };
    let is_made = known.state == Some(State::Done);
    let trouble = match end {
        Err(trouble) => trouble,
        Ok(folder) => {
            known.listed_again = false;
            known.here.insert(name.clone(), sha256);
            if let Some(folder) = folder {
                s.queue.kept_in(id, Some(folder.plain().unwrap_or_else(|_| folder.to_path_buf())));
            }
            return note(s, id, |away| {
                away.held = None;
                away.cut.retain(|cut| *cut != name);
                if !away.have.contains(&name) {
                    away.have.push(name);
                }
            });
        }
    };
    eprintln!("mimvox: a result was not fetched from the cloud: {trouble}");
    if is_book {
        return book::not_fetched(s, id, name, &trouble);
    }
    match trouble {
        Trouble::Stopped => {}
        Trouble::LinkRefused | Trouble::Answered(404) => {
            known.list_again();
            let again = std::mem::replace(&mut known.listed_again, true);
            match trouble {
                _ if !again => {}
                Trouble::LinkRefused => hold(s, id, t("cloud.held")),
                _ if is_made => hold(s, id, t("cloud.gone")),
                _ => give_up(s, id, t("cloud.gone")),
            }
        }
        Trouble::NotTheFile if known.damaged.insert(name) => {}
        // It is paid for, and the server may still have it whole: asked for until it lists it no more.
        Trouble::NotTheFile if is_made => {
            known.list_again();
            hold(s, id, t("cloud.damaged"));
        }
        Trouble::NotTheFile => give_up(s, id, t("cloud.damaged")),
        // The server is not told, so that it keeps what it has.
        Trouble::NotAllowed if is_made => fails(s, id, texts::failed("internal")),
        Trouble::NotAllowed => give_up(s, id, texts::failed("internal")),
        Trouble::Unwritable => hold(s, id, t("cloud.unwritable")),
        _ => hold(s, id, t("cloud.held")),
    }
}

fn is_split(s: &AppState, id: u64) -> bool {
    s.queue.get(id).and_then(|item| item.away.as_ref()).is_some_and(|away| away.parts > 1)
}

/// The sound of the one text.
fn of_first_part(names: &[&String]) -> Option<String> {
    names.iter().find(|name| name.starts_with("out-0000.") && !name.ends_with(".json")).map(|name| name.to_string())
}

/// The start of the names of a job's only result.
const FIRST: &str = "out-0000.";
const TOLD: &str = "out-0000.done.json";
const SIDECAR: &str = "out-0000.result.json";

/// The names of a dub's files.
struct DubFiles {
    /// The video where only that one is here.
    sound: String,
    video: Option<String>,
}

/// With `takes_less` also a video whose sound is not here.
fn of_dub(names: &[&String], takes_less: bool) -> Option<DubFiles> {
    let find = |of: &dyn Fn(&str) -> bool| names.iter().find(|name| of(name)).map(|name| name.to_string());
    let is_details = |name: &str| name.ends_with(".json");
    let sound = find(&|name| name.starts_with("out-0000.") && !is_details(name) && !redub::is_video_name(name));
    let mut video = find(&|name| name.starts_with("out-0000.") && redub::is_video_name(name));
    let sound = sound.or_else(|| video.take().filter(|_| takes_less))?;
    Some(DubFiles { sound, video })
}

enum Unplaced {
    /// A file that was fetched is not there any more, or is one of these, which are not whole.
    Missing(Vec<String>),
    Failed(io::Error),
    /// No file here can be used.
    Nothing,
}

/// What a result is put in place with.
struct Placing {
    data: FullPath,
    folder: FullPath,
    is_dub: bool,
    voice: (String, String),
    /// The name of a dub's file, or the text.
    source: String,
    label: Option<String>,
    /// Asking the server again did not help, or cannot.
    takes_less: bool,
}

impl Placing {
    fn of(s: &mut AppState, item: &Item) -> Option<Placing> {
        let known = s.cloud.desk.known(item);
        let takes_less = known.went_missing || known.gone.is_some();
        let text = item.params["text"].as_str().filter(|_| item.kind != Kind::Dub);
        Some(Placing {
            data: away::data(s)?,
            folder: away::folder(s, item.id)?,
            is_dub: item.kind == Kind::Dub,
            voice: (item.voice_id.clone(), item.voice.clone()),
            source: text.unwrap_or(&item.text).to_owned(),
            label: licence::label(s),
            takes_less,
        })
    }

    /// What an earlier run put in place.
    fn landed(&self) -> Option<Vec<Placed>> {
        let (sound, about) = fetch::landed_as(&self.folder, FIRST)?;
        let video = about["video_path"].as_str().and_then(|path| FullPath::full(path).ok());
        let told = details(&self.folder, TOLD, true).ok().flatten().filter(|_| self.is_dub);
        let path = video.unwrap_or_else(|| sound.clone());
        Some(vec![Placed { path, play: sound, about: told.unwrap_or(about) }])
    }

    fn place(self, names: &[&String]) -> Result<Vec<Placed>, Unplaced> {
        let placed = if self.is_dub {
            place_dub(&self, &of_dub(names, self.takes_less).ok_or(Unplaced::Nothing)?)
        } else {
            let sound = of_first_part(names).ok_or(Unplaced::Nothing)?;
            let sidecar = self.sidecar(&sound).map_err(Unplaced::Failed)?.to_owned();
            place(&self.data, &self.folder, &[(sound, sidecar)], self.voice)
        };
        placed.map_err(Unplaced::Failed)
    }

    /// The name of a text's sidecar. One that did not arrive or cannot be read is made from what the item knows.
    fn sidecar(&self, sound: &str) -> io::Result<&'static str> {
        const OWN: &str = "details.json";
        if !self.takes_less || details(&self.folder, SIDECAR, true)?.is_some() {
            return Ok(SIDECAR);
        }
        let ms = wav_ms(&self.folder.child(sound)?).ok();
        let about = json!({
            "kind": "speak", "text": self.source, "ai_generated": true, "licence": self.label,
            "duration_s": ms.map(|ms| ms as f64 / 1000.0), "created": chrono::Local::now().timestamp(),
        });
        self.folder.join(OWN).write_whole(serde_json::to_vec(&about)?)?;
        Ok(OWN)
    }
}

/// The server has no results any more: `why` is what the item says when nothing of it is here.
pub(super) fn gone(s: &mut AppState, id: u64, why: String) {
    let Some(item) = s.queue.get(id).cloned() else { return };
    let (Some(away), Some(known)) = (&item.away, known(s, id)) else { return };
    known.gone = Some(why.clone());
    if item.kind == Kind::Book {
        return fails(s, id, why);
    }
    note(s, id, |away| away.phase = Phase::Fetching);
    salvage(s, &item, away);
}

/// Puts in place what was fetched before: a file has its name only once it was checked and written to the disk.
fn salvage(s: &mut AppState, item: &Item, away: &Away) {
    if item.kind == Kind::Train {
        // Every end of a training looks for its voice.
        let why = s.cloud.desk.known(item).gone.clone();
        return fails(s, item.id, why.unwrap_or_else(|| t("cloud.gone")));
    }
    if !is_step_free(s, item) {
        return;
    }
    let (id, parts) = (item.id, away.parts);
    let Some(placing) = Placing::of(s, item) else { return hold(s, id, t("cloud.unwritable")) };
    let (listed, saved) = (s.cloud.desk.known(item).sizes(), saved_sizes(away));
    let work = move |_: &dyn Cloud, _: &Gauge| {
        let cut = are_whole(&placing.folder, &saved).err().unwrap_or_default();
        let placed = (|| {
            if let Some(landed) = placing.landed() {
                return Ok(Some(landed));
            }
            let names = names_in(&placing.folder).map_err(Unplaced::Failed)?;
            are_whole(&placing.folder, &listed).map_err(Unplaced::Missing)?;
            if parts > 1 {
                return if has_all_parts(&names, parts) { Ok(None) } else { Err(Unplaced::Nothing) };
            }
            placing.place(&names.iter().collect::<Vec<_>>()).map(Some)
        })();
        (placed, cut)
    };
    desk::run(s, At::Step(id), work, move |s, (placed, cut)| {
        is_cut(s, id, cut);
        match placed {
            Ok(None) => note(s, id, |away| (away.phase, away.held) = (Phase::Joining, None)),
            Ok(Some(placed)) => put(s, id, Ok(placed)),
            Err(why) => put(s, id, Err(why)),
        }
    });
}

pub(super) fn saved_sizes(away: &Away) -> Vec<(String, u64)> {
    away.sizes.iter().map(|(name, bytes)| (name.clone(), *bytes)).collect()
}

pub(super) fn names_in(folder: &FullPath) -> io::Result<Vec<String>> {
    let entries = match folder.read_dir() {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        entries => entries?,
    };
    let names = entries.filter_map(|(_, entry)| entry.file_name().into_string().ok());
    Ok(names.filter(|name| !name.ends_with(".part")).collect())
}

fn has_all_parts(names: &[String], parts: u32) -> bool {
    (0..parts).flat_map(join::names).all(|name| names.contains(&name))
}

enum Kept {
    Placed(Vec<Placed>),
    /// All parts of a split text, which are still to be joined.
    Parts,
    /// The voice that a training made, which stays in the folder, and how long that took.
    Voice(Option<f32>),
    /// Nothing more can be made of these.
    Rest(Vec<String>),
}

/// The item is to end, and its folder holds something: a result in it is put in place, whatever the server says.
pub(super) fn keep(s: &mut AppState, item: &Item) {
    if !is_step_free(s, item) {
        return;
    }
    let Some(away) = &item.away else { return };
    let (id, parts, sizes) = (item.id, away.parts, saved_sizes(away));
    let Some(placing) = Placing::of(s, item) else { return hold(s, id, t("cloud.unwritable")) };
    let placing = Placing { takes_less: true, ..placing };
    let is_training = item.kind == Kind::Train;
    let joins = !s.cloud.desk.known(item).unjoinable;
    let work = move |_: &dyn Cloud, _: &Gauge| {
        let names = names_in(&placing.folder)?;
        let cut = are_whole(&placing.folder, &sizes).err().unwrap_or_default();
        if is_training {
            let is_here = names.iter().any(|name| name == away::TRAINED);
            let kept = if is_here { Kept::Voice(model::took(&placing.folder)) } else { Kept::Rest(names) };
            return Ok((kept, cut));
        }
        if parts > 1 {
            let kept = if joins && has_all_parts(&names, parts) { Kept::Parts } else { Kept::Rest(names) };
            return Ok((kept, cut));
        }
        match placing.place(&names.iter().collect::<Vec<_>>()) {
            Ok(placed) => Ok((Kept::Placed(placed), cut)),
            Err(Unplaced::Failed(e)) => Err(e),
            Err(_) => Ok((Kept::Rest(names), cut)),
        }
    };
    desk::run(s, At::Step(id), work, move |s, kept: io::Result<(Kept, Vec<String>)>| match kept {
        Ok((kept, cut)) => {
            is_cut(s, id, cut);
            has_kept(s, id, kept);
        }
        Err(e) => {
            eprintln!("mimvox: the result of a job that ended was not put in place: {e}");
            hold(s, id, t(if is_damage(&e) { "cloud.damaged" } else { "cloud.unwritable" }));
        }
    });
}

fn has_kept(s: &mut AppState, id: u64, kept: Kept) {
    let Some(known) = known(s, id) else { return };
    if let Kept::Rest(names) = kept {
        known.kept = Some(names);
        return ends(s, id, Over::default());
    }
    let is_all_here = known.is_all_here();
    let mut over = known.over.take().unwrap_or_default();
    match kept {
        Kept::Placed(placed) => lands(s, id, placed),
        Kept::Voice(elapsed_s) => {
            // Nothing is said of a job that goes on when all of it is here.
            over.note = over.note.filter(|_| says_cut(s, id).is_some());
            model::lands(s, id, elapsed_s);
        }
        _ => {
            known.gone = Some(over.failed.unwrap_or_else(|| t("cloud.gone")));
            return note(s, id, |away| {
                (away.phase, away.held) = (Phase::Joining, None);
                (away.cancelling, away.fault) = (false, None);
            });
        }
    }
    note(s, id, |away| {
        (away.cancelling, away.fault) = (false, None);
        // The server keeps what is not here.
        away.unreported &= over.reports && is_all_here;
    });
    if let Some(note) = over.note {
        let said = s.queue.get(id).and_then(|item| item.error.clone());
        s.queue.noted(id, both(said, Some(note)).unwrap_or_default());
    }
}

/// Remembers which sounds and videos are not as they were made, until they are fetched again.
pub(super) fn is_cut(s: &mut AppState, id: u64, names: Vec<String>) {
    for name in names.into_iter().filter(|name| !name.ends_with(".json")) {
        note(s, id, |away| {
            if !away.cut.contains(&name) {
                away.cut.push(name);
            }
        });
    }
}

/// What an item says that ends with a file that was damaged here.
pub(super) fn says_cut(s: &AppState, id: u64) -> Option<String> {
    let away = s.queue.get(id)?.away.as_ref()?;
    (!away.cut.is_empty()).then(|| t("cloud.cut_off"))
}

fn is_damage(e: &io::Error) -> bool {
    matches!(e.kind(), io::ErrorKind::InvalidData | io::ErrorKind::UnexpectedEof)
}

/// The error names those that are here and not as long as they were made.
pub(super) fn are_whole(folder: &FullPath, sizes: &[(String, u64)]) -> Result<(), Vec<String>> {
    let (mut cut, mut is_whole) = (Vec::new(), true);
    for (name, bytes) in sizes {
        match folder.child(name).map_err(io::Error::from).and_then(|file| Ok(file.metadata()?.len())) {
            Ok(len) if len == *bytes => continue,
            Ok(_) => cut.push(name.clone()),
            Err(_) => {}
        }
        is_whole = false;
    }
    if is_whole { Ok(()) } else { Err(cut) }
}

pub(super) struct Placed {
    path: FullPath,
    /// The sound of `path`.
    play: FullPath,
    about: Value,
}

fn put_in_place(s: &mut AppState, item: &Item, away: &Away) {
    if item.kind == Kind::Train {
        return model::keep(s, item);
    }
    if away.parts > 1 {
        return join::begin(s, item, away);
    }
    let known = s.cloud.desk.known(item);
    let names: Vec<&String> = known.listed.keys().collect();
    let is_dub = item.kind == Kind::Dub;
    if is_dub && of_dub(&names, false).is_none()
        || !is_dub && (of_first_part(&names).is_none() || !known.listed.contains_key(SIDECAR))
    {
        let why = if known.listed.is_empty() { t("cloud.gone") } else { texts::failed("") };
        return gone(s, item.id, why);
    }
    let sizes = known.sizes();
    let (id, Some(placing)) = (item.id, Placing::of(s, item)) else { return };
    let work = move |_: &dyn Cloud, _: &Gauge| {
        if let Some(landed) = placing.landed() {
            return Ok(landed);
        }
        are_whole(&placing.folder, &sizes).map_err(Unplaced::Missing)?;
        placing.place(&sizes.iter().map(|(name, _)| name).collect::<Vec<_>>())
    };
    desk::run(s, At::Step(id), work, move |s, placed| put(s, id, placed));
}

/// Each of `files` is a sound and its sidecar. The machine that made the sound knew the voice by another id.
pub(super) fn place(
    data: &FullPath,
    folder: &FullPath,
    files: &[(String, String)],
    (voice_id, voice): (String, String),
) -> io::Result<Vec<Placed>> {
    let landed = files.iter().map(|(sound, _)| fetch::landed(&folder.child(sound).ok()?)).collect::<Option<Vec<_>>>();
    if let Some(landed) = landed {
        return Ok(landed.into_iter().map(|(path, about)| Placed { play: path.clone(), path, about }).collect());
    }
    let (mut own, mut abouts) = (Vec::new(), Vec::new());
    for (at, (sound, sidecar)) in files.iter().enumerate() {
        let mut about: Value = serde_json::from_slice(&folder.child(sidecar)?.read()?)?;
        if !about.is_object() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        (about["voice_id"], about["voice_name"]) = (json!(voice_id), json!(voice));
        // A part is always a WAV; the engine names a format as its files end.
        about["format"] = json!(Path::new(sound).extension().and_then(|ext| ext.to_str()));
        let beside = folder.child(format!("result-{at}.json"))?;
        beside.write_whole(serde_json::to_vec(&about)?)?;
        own.push((folder.child(sound)?.to_path_buf(), beside.to_path_buf()));
        abouts.push(about);
    }
    let placed = fetch::speak_results(data, &own, chrono::Local::now())?;
    Ok(placed.into_iter().zip(abouts).map(|((path, _), about)| Placed { play: path.clone(), path, about }).collect())
}

/// `None` for a file that is not there, and with `takes_less` for one that cannot be understood.
fn details(folder: &FullPath, name: &str, takes_less: bool) -> io::Result<Option<Value>> {
    use io::ErrorKind::{InvalidData, NotFound, UnexpectedEof};
    let read = || {
        let about: Value = serde_json::from_slice(&folder.child(name)?.read()?)?;
        if about.is_object() { Ok(about) } else { Err(io::Error::from(InvalidData)) }
    };
    match read() {
        Err(e) if e.kind() == NotFound => Ok(None),
        Err(e) if takes_less && matches!(e.kind(), InvalidData | UnexpectedEof) => Ok(None),
        about => about.map(Some),
    }
}

/// The machine that made the dub knew the file and the voice by other names.
fn place_dub(placing: &Placing, files: &DubFiles) -> io::Result<Vec<Placed>> {
    let Placing { data, folder, voice: (voice_id, voice), source, label, takes_less, .. } = placing;
    let mut told = details(folder, TOLD, *takes_less)?.unwrap_or_else(|| json!({}));
    let now = chrono::Local::now();
    let mut about = details(folder, SIDECAR, *takes_less)?.unwrap_or_else(|| {
        json!({
            "kind": "redub", "mode": "dub", "ai_generated": true, "licence": label,
            "duration_s": told["duration_s"], "created": now.timestamp(),
        })
    });
    for (key, said) in [("voice_id", voice_id), ("voice_name", voice), ("source_name", source)] {
        about[key] = said.as_str().into();
    }
    about["format"] = json!(Path::new(&files.sound).extension().and_then(|ext| ext.to_str()));
    for key in ["duration_s", "elapsed_s"] {
        if told[key].is_null() {
            told[key] = about[key].clone();
        }
    }
    // The Edit tab estimates the time of this computer from the results it lists.
    about["elapsed_s"] = Value::Null;
    let video = files.video.as_ref().map(|name| folder.child(name)).transpose()?;
    let fetch::Dub { sound, video } =
        fetch::dub_result(data, &folder.child(&files.sound)?, video.as_ref(), &about, now)?;
    Ok(vec![Placed { path: video.unwrap_or_else(|| sound.clone()), play: sound, about: told }])
}

fn put(s: &mut AppState, id: u64, placed: Result<Vec<Placed>, Unplaced>) {
    match placed {
        Ok(placed) => lands(s, id, placed),
        Err(Unplaced::Missing(cut)) => {
            is_cut(s, id, cut);
            fetch_again(s, id);
        }
        Err(Unplaced::Nothing) => {
            let why = known(s, id).and_then(|known| known.gone.clone());
            fails(s, id, why.unwrap_or_else(|| texts::failed("")));
        }
        Err(Unplaced::Failed(e)) => {
            eprintln!("mimvox: a result from the cloud was not put in place: {e}");
            match e.kind() {
                _ if is_damage(&e) => again(s, id, t("cloud.damaged")),
                io::ErrorKind::NotFound => fetch_again(s, id),
                _ => hold(s, id, t("cloud.unwritable")),
            }
        }
    }
}

/// The results are listed once more: those whose files are whole here are not fetched, the others are.
pub(super) fn fetch_again(s: &mut AppState, id: u64) {
    again(s, id, t("cloud.unwritable"));
}

/// `held` is what the item says from the second time on.
fn again(s: &mut AppState, id: u64, held: String) {
    note(s, id, |away| away.phase = Phase::Fetching);
    if let Some(known) = known(s, id) {
        known.here.clear();
        // The server still has what it listed.
        if !known.listed.is_empty() {
            known.gone = None;
        }
        known.list_again();
        if std::mem::replace(&mut known.went_missing, true) {
            hold(s, id, held);
        }
    }
}

/// The result is in place: the item is done. A queue item has one file: the first.
pub(super) fn lands(s: &mut AppState, id: u64, placed: Vec<Placed>) {
    let Some(first) = placed.first() else { return };
    let plain = |path: &FullPath| path.plain().unwrap_or_else(|_| path.to_path_buf());
    let seconds = |about: &Value, key: &str| about[key].as_f64().map(|seconds| seconds as f32);
    let made = queue::Made {
        path: plain(&first.path),
        play: plain(&first.play),
        duration_s: seconds(&first.about, "duration_s").unwrap_or_default(),
        elapsed_s: placed.iter().map(|one| seconds(&one.about, "elapsed_s")).sum(),
        personal: false,
        made_by: s.queue.get(id).and_then(|item| item.away.as_ref()).map(|away| away.model.clone()),
    };
    // The server keeps its copy of a file that was damaged here.
    note(s, id, |away| {
        (away.unreported, away.pct, away.held) = (away.cut.is_empty(), 1.0, None);
        away.sizes.clear();
    });
    queue::arrived(s, id, made);
    let n = placed.len();
    let mut says = (n > 1).then(|| tn("cloud.several_files", n as u64, &[("n", &n)]));
    let has_lost_video = s.queue.get(id).is_some_and(|item| {
        let path = item.path.as_deref().and_then(Path::to_str).unwrap_or_default();
        item.kind == Kind::Dub && item.params["output"] == "video" && !redub::is_video_name(path)
    });
    if has_lost_video {
        says = both(says, Some(t("cloud.no_video")));
    }
    says = both(says, says_cut(s, id));
    if let Some(says) = says {
        s.queue.noted(id, says);
    }
    queue::may_lack_words(s, Some(id), &placed.iter().flat_map(|one| fetch::unsaid(&one.about)).collect::<Vec<_>>());
    let is_told = s.queue.get(id).and_then(|item| item.away.as_ref()).is_some_and(|away| away.unreported);
    if is_split(s, id) || is_told {
        // `report` removes the work folder once the queue's file has the result.
        s.cloud.desk.forget(id);
    } else {
        leave(s, id, away::Why::Placed);
    }
    if let Some(kind) = s.queue.get(id).map(|item| item.kind) {
        history::refresh(s, list_of(kind));
    }
}

/// The results list that shows an item of this kind.
pub(super) fn list_of(kind: Kind) -> trash::Kind {
    if kind == Kind::Dub { trash::Kind::Redub } else { trash::Kind::Speak }
}
