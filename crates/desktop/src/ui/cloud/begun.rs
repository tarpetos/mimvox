//! A job that reads for a book of this computer: the engine puts each chapter that comes into that book.

use super::desk::{self, At, Cloud, Finishing, Gauge, Taking};
use super::run::{engine_wait, hold, is_ready, is_step_free, known, note};
use super::{book, bring};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::EngineError;
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::away::shelf::{Count, Shelf, place_in_request};
use crate::ui::away::{self};
use crate::ui::queue::{Begun, Item};
use crate::ui::{license, modules, shell};
use mimvox_license::cloud::Recipe;
use serde_json::{Value, json};
use std::io;

/// The engine fails so often in a row before the chapter goes into a folder of its own.
const MOST_TRIES: u8 = 3;

fn change(s: &mut AppState, id: u64, change: impl FnOnce(&mut Begun)) {
    note(s, id, |away| {
        if let Some(begun) = away.chapters.as_mut().and_then(|chapters| chapters.begun.as_mut()) {
            change(begun);
        }
    });
}

/// The next chapter that is here and not in its book.
fn next(item: &Item) -> Option<&String> {
    let begun = item.begun().filter(|begun| !begun.is_lost)?;
    let is_new = |name: &&String| !begun.taken.contains(name) && !begun.refused.contains(name);
    item.away.as_ref()?.have.iter().find(is_new)
}

/// A chapter that is here waits for the engine.
pub(super) fn waits(item: &Item) -> bool {
    next(item).is_some()
}

enum Checked {
    Whole(Value),
    /// It is not as long as it was made, or not there.
    Cut {
        is_there: bool,
    },
    /// What it was made from is not known any more.
    Unknown,
}

fn check(folder: &FullPath, begun: &Begun, name: &str, bytes: Option<u64>) -> io::Result<Checked> {
    let file = folder.child(name)?;
    match file.metadata() {
        Err(e) if e.kind() == io::ErrorKind::NotFound && folder.is_dir() => {
            return Ok(Checked::Cut { is_there: false });
        }
        Ok(about) if bytes.is_some_and(|bytes| bytes != about.len()) => return Ok(Checked::Cut { is_there: true }),
        about => about?,
    };
    let recipe = match folder.join("recipe.json").read() {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Checked::Unknown),
        recipe => serde_json::from_slice::<Recipe>(&recipe?),
    };
    let at = name.strip_prefix("out-").and_then(|name| name.split('.').next()?.parse::<usize>().ok());
    let chapter = recipe.ok().zip(at).and_then(|(recipe, at)| recipe.params["chapters"].get(at).cloned());
    let Some(mut chapter) = chapter else { return Ok(Checked::Unknown) };
    if let Some(sent) = at.and_then(|at| begun.sent.get(at)) {
        chapter["number"] = sent.number.into();
    }
    Ok(Checked::Whole(json!({ "id": begun.id, "chapter": chapter, "path": file })))
}

/// Begins to put the next chapter that is here into its book. False when there is none, or not now.
pub(super) fn takes(s: &mut AppState, item: &Item) -> bool {
    let is_taking = s.cloud.desk.taking.iter().any(|one| one.id == item.id);
    let (Some(name), Some(begun), Some(away)) = (next(item).cloned(), item.begun().cloned(), &item.away) else {
        return false;
    };
    if is_taking || !is_ready(s) || !is_step_free(s, item) {
        return false;
    }
    let Some(folder) = away::folder(s, item.id) else { return false };
    let (id, bytes) = (item.id, away.sizes.get(&name).copied());
    let of = name.clone();
    let work = move |_: &dyn Cloud, _: &Gauge| check(&folder, &begun, &of, bytes);
    desk::run(s, At::Step(id), work, move |s, checked| match checked {
        Ok(Checked::Whole(params)) => ask(s, id, name, params),
        Ok(Checked::Cut { is_there }) => is_cut(s, id, name, is_there),
        Ok(Checked::Unknown) => change(s, id, |begun| begun.refused.push(name)),
        Err(e) => {
            eprintln!("mimvox: a chapter from the cloud cannot be read: {e}");
            hold(s, id, t("cloud.unwritable"));
        }
    });
    true
}

fn ask(s: &mut AppState, id: u64, name: String, params: Value) {
    let Some(reference) = s.queue.get(id).and_then(|item| Some(item.away.as_ref()?.reference.clone())) else { return };
    if let Some(request) = shell::request(s, "book.take", params) {
        note(s, id, |away| away.held = None);
        s.cloud.desk.taking.push(Taking { id, reference, request, name });
    }
}

/// The chapter is fetched again; when the server has no more, what is there of it is kept.
fn is_cut(s: &mut AppState, id: u64, name: String, is_there: bool) {
    if is_there {
        bring::is_cut(s, id, vec![name.clone()]);
    }
    let Some(known) = known(s, id) else { return };
    let is_last_copy = known.gone.is_some() || known.over.is_some();
    known.here.remove(&name);
    if !known.listed.contains_key(&name) {
        known.list_again();
    }
    if is_last_copy && is_there {
        return change(s, id, |begun| begun.refused.push(name));
    }
    note(s, id, |away| away.have.retain(|here| *here != name));
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Exited { .. } => {
            s.cloud.desk.taking.clear();
            s.cloud.desk.finishing = None;
        }
        EngineMsg::Response { id, result } => {
            if let Some(at) = s.cloud.desk.taking.iter().position(|one| one.request == *id) {
                let one = s.cloud.desk.taking.swap_remove(at);
                answered(s, one, result);
            } else if let Some(one) = s.cloud.desk.finishing.take_if(|one| one.request == *id) {
                goes_on(s, one, result);
            }
        }
        _ => {}
    }
}

fn is_of(s: &AppState, id: u64, reference: &str) -> bool {
    s.queue.get(id).and_then(|item| item.away.as_ref()).is_some_and(|away| away.reference == reference)
}

fn answered(s: &mut AppState, one: Taking, result: &Result<Value, EngineError>) {
    if let Ok(book) = result {
        crate::ui::book::took(s, book);
    }
    let Taking { id, reference, name, .. } = one;
    if !is_of(s, id, &reference) {
        return;
    }
    let e = match result {
        Ok(book) => {
            if let Some(known) = known(s, id) {
                known.untaken = 0;
            }
            if let Some(folder) = book["folder"].as_str() {
                s.queue.kept_in(id, Some(folder.into()));
            }
            change(s, id, |begun| {
                begun.taken.push(name.clone());
                begun.wants_m4b = lacks_only_m4b(book);
            });
            return counts_down(s, id, &name, book);
        }
        Err(e) => e,
    };
    eprintln!("mimvox: a chapter from the cloud did not go into its book: {e:?}");
    match e.code.as_str() {
        "not_found" => {
            s.queue.kept_in(id, None);
            change(s, id, |begun| begun.is_lost = true);
        }
        "busy" => hold(s, id, t("cloud.book_busy")),
        "bad_request" => change(s, id, |begun| begun.refused.push(name)),
        _ => {
            let Some(known) = known(s, id) else { return };
            known.untaken += 1;
            if known.untaken < MOST_TRIES {
                return hold(s, id, t("cloud.unwritable"));
            }
            known.untaken = 0;
            change(s, id, |begun| begun.refused.push(name));
        }
    }
}

/// Every row of the book that speaks of its M4B learns that this chapter is in.
pub(super) fn counts_down(s: &mut AppState, id: u64, name: &str, book: &Value) {
    let Some(begun) = s.queue.get(id).and_then(Item::begun) else { return };
    let of = begun.id.clone();
    let key = place_in_request(name).and_then(|(at, _)| Some(begun.sent.get(at as usize)?.key));
    let asks_m4b = book["settings"]["m4b"] == true;
    let left_out = if asks_m4b { unread(book) } else { 0 };
    change(s, id, |begun| (begun.asks_m4b, begun.left_out) = (asks_m4b, left_out));
    change_rows(s, &of, |begun| {
        begun.missing.retain(|sent| Some(sent.key) != key);
        if is_due(begun) {
            begun.left_out = left_out;
        }
    });
}

/// The chapters that the book is to read and has not.
fn unread(book: &Value) -> usize {
    let is_unread = |chapter: &&Value| chapter["status"] != "done" && chapter["skipped"] != true;
    book["chapter_list"].as_array().map_or(0, |all| all.iter().filter(is_unread).count())
}

fn lacks_only_m4b(book: &Value) -> bool {
    book["status"] == "paused"
        && book["settings"]["m4b"] == true
        && book["chapter_list"].is_array()
        && unread(book) == 0
}

/// Nothing more comes: once every chapter that is here is in the book, the others go into a folder of their own.
pub(super) fn count(s: &mut AppState, item: &Item) {
    let id = item.id;
    if s.cloud.desk.taking.iter().any(|one| one.id == id) || !is_step_free(s, item) {
        return;
    }
    let leaves = s.cloud.desk.known(item).over.as_ref().is_some_and(|over| over.leaves);
    if waits(item) && !leaves {
        if !takes(s, item) && !is_ready(s) {
            let why = engine_wait(s);
            note(s, id, |away| away.held = Some(why));
        }
        return;
    }
    let (Some(data), Some(folder)) = (away::data(s), away::folder(s, id)) else {
        return hold(s, id, t("cloud.unwritable"));
    };
    let (Some(away), Some(begun)) = (&item.away, item.begun().cloned()) else { return };
    let (have, title) = (away.have.clone(), item.text.clone());
    let work = move |_: &dyn Cloud, _: &Gauge| place_others(&data, &folder, &title, &have, &begun, leaves);
    desk::run(s, At::Step(id), work, move |s, placed| match placed {
        Ok(Placed::Counted(count, missing)) => {
            change(s, id, |begun| {
                begun.missing = missing.into_iter().filter_map(|at| begun.sent.get(at as usize).copied()).collect();
            });
            book::goes_on(s, id, count, true);
        }
        Ok(Placed::More(names)) => note(s, id, |away| away.have.extend(names)),
        Err(e) => {
            eprintln!("mimvox: a chapter from the cloud was not put in place: {e}");
            hold(s, id, t("cloud.unwritable"));
        }
    });
}

enum Placed {
    /// And the places in the request of those that are not in the book.
    Counted(Count, Vec<u32>),
    /// Results of an earlier run that the item does not know: the app ended before the queue was saved.
    More(Vec<String>),
}

fn place_others(
    data: &FullPath,
    folder: &FullPath,
    title: &str,
    have: &[String],
    begun: &Begun,
    leaves: bool,
) -> io::Result<Placed> {
    let here = away::results(bring::names_in(folder)?);
    if !begun.is_lost && !leaves {
        let more: Vec<String> = here.iter().filter(|name| !have.contains(name)).cloned().collect();
        if !more.is_empty() {
            return Ok(Placed::More(more));
        }
    }
    let mut shelf = Shelf::open(data, folder, title)?;
    if here.iter().any(|name| begun.is_lost || !begun.taken.contains(name)) {
        // The user has the others in the book.
        for name in here.iter().filter(|name| !begun.is_lost && begun.taken.contains(name)) {
            folder.child(name)?.remove_file()?;
        }
        shelf.place_all()?;
    }
    let count = shelf.count(have);
    let count = Count { left: Vec::new(), has_moved: false, has_m4b: true, ..count };
    Ok(Placed::Counted(count, shelf.others(&begun.taken)))
}

/// A job that was never taken: none of its chapters is made.
pub(super) fn got_nothing(s: &mut AppState, id: u64) {
    change(s, id, |begun| begun.missing.clone_from(&begun.sent));
}

/// The job is over. Unless every chapter is in the book, its M4B waits for the user.
pub(super) fn is_over(s: &mut AppState, id: u64, leaves: bool) {
    let Some(begun) = s.queue.get(id).and_then(Item::begun).cloned() else { return };
    if begun.is_lost || !begun.asks_m4b {
        return change(s, id, |begun| (begun.wants_m4b, begun.missing) = (false, Vec::new()));
    }
    if !begun.missing.is_empty() {
        change_rows(s, &begun.id, |row| {
            row.lacks_m4b |= std::mem::take(&mut row.wants_m4b) && row.missing.is_empty();
        });
    } else if leaves {
        change(s, id, |begun| begun.lacks_m4b |= std::mem::take(&mut begun.wants_m4b));
    }
}

/// Where the chapters are that did not go into the book.
pub(super) fn says(s: &AppState, id: u64) -> Option<String> {
    let item = s.queue.get(id)?;
    let begun = item.begun()?;
    let is_apart = begun.is_lost || !begun.refused.is_empty();
    let folder = item.path.as_ref().filter(|_| is_apart)?.file_name()?.to_string_lossy().into_owned();
    let folder: [(&str, &dyn std::fmt::Display); 1] = [("folder", &folder)];
    Some(if begun.is_lost { tf("cloud.book_lost", &folder) } else { tf("cloud.not_in_book", &folder) })
}

/// Makes the one file of a book that gets nothing more from the cloud, when nothing else is made.
pub(super) fn make_files(s: &mut AppState) {
    let wants =
        |item: &&Item| item.begun().is_some_and(|begun| begun.wants_m4b && s.queue.reads_for(&begun.id).is_none());
    let Some(item) = s.queue.items.iter().find(wants) else { return };
    let (Some(away), Some(begun)) = (&item.away, item.begun()) else { return };
    let (id, reference, book) = (item.id, away.reference.clone(), begun.id.clone());
    let is_free = is_ready(s) && license::commercial(s) && !s.relocate.busy() && modules::busy_job(s).is_none();
    let desk = &s.cloud.desk;
    if !is_free || desk.finishing.is_some() || shell::clock_now(s) < desk.finish_at {
        return;
    }
    if let Some(request) = shell::request(s, "book.get", json!({ "id": book })) {
        s.cloud.desk.finishing = Some(Finishing { id, reference, request, is_resuming: false });
    }
}

/// `book.resume` reads every chapter that is not read, so the book is looked at first: it may have got others since.
fn goes_on(s: &mut AppState, one: Finishing, result: &Result<Value, EngineError>) {
    let is_wanted = s.queue.get(one.id).and_then(Item::begun).is_some_and(|begun| begun.wants_m4b);
    if !is_of(s, one.id, &one.reference) || !one.is_resuming && !is_wanted {
        return;
    }
    let gets_more = || s.queue.get(one.id).and_then(Item::begun).is_some_and(|b| s.queue.reads_for(&b.id).is_some());
    match result {
        Ok(_) if !one.is_resuming && gets_more() => {}
        Ok(book) if !one.is_resuming && lacks_only_m4b(book) => {
            if let Some(request) = shell::request(s, "book.resume", json!({ "id": book["id"] })) {
                s.cloud.desk.finishing = Some(Finishing { request, is_resuming: true, ..one });
            }
        }
        // The end of the job is told with an event.
        Ok(started) if one.is_resuming => {
            s.cloud.desk.finish_at = shell::clock_now(s) + desk::LATER;
            crate::ui::book::goes_on(s, started);
        }
        Err(e) if matches!(e.code.as_str(), "busy" | "not_ready") => {
            s.cloud.desk.finish_at = shell::clock_now(s) + desk::LATER;
        }
        Ok(book) if book["status"] == "running" => s.cloud.desk.finish_at = shell::clock_now(s) + desk::LATER,
        _ => {
            let is_given_up = match result {
                Ok(book) => book["status"] == "done" && book["settings"]["m4b"] == true && book["m4b"].is_null(),
                Err(e) => e.code != "not_found",
            };
            change(s, one.id, |begun| (begun.wants_m4b, begun.lacks_m4b) = (false, is_given_up));
        }
    }
}

/// When the engine is asked again for the one file of a book.
pub(super) fn due(s: &AppState) -> Option<f64> {
    let wants = s.queue.items.iter().any(|item| item.begun().is_some_and(|begun| begun.wants_m4b));
    Some(s.cloud.desk.finish_at).filter(|at| wants && *at > shell::clock_now(s))
}

/// How the engine's work on a book ended.
pub enum Ended {
    /// Every chapter is read. The M4B was wanted and is not there, or nothing is missing.
    Done {
        lacks_m4b: bool,
    },
    /// `unread`: how many chapters are still to be read, where the engine says it.
    Stopped {
        unread: Option<usize>,
    },
    Deleted,
}

fn is_due(begun: &Begun) -> bool {
    begun.wants_m4b || begun.lacks_m4b || begun.left_out > 0 || !begun.missing.is_empty()
}

fn change_rows(s: &mut AppState, book: &str, change_one: impl Fn(&mut Begun)) {
    let of_book = |item: &&Item| item.begun().is_some_and(|begun| begun.id == book);
    let ids: Vec<u64> = s.queue.items.iter().filter(of_book).map(|item| item.id).collect();
    for id in ids {
        change(s, id, &change_one);
    }
}

/// The user wants an M4B of the book, or none.
pub fn book_asks(s: &mut AppState, book: &str, asks_m4b: bool) {
    change_rows(s, book, |begun| begun.asks_m4b = asks_m4b);
    if !asks_m4b {
        book_ended(s, book, &Ended::Done { lacks_m4b: false });
    }
}

/// The rows that read for this book say what became of its M4B.
pub fn book_ended(s: &mut AppState, book: &str, ended: &Ended) {
    change_rows(s, book, |begun| {
        let was_due = is_due(begun);
        match ended {
            Ended::Done { lacks_m4b } => {
                (begun.left_out, begun.wants_m4b, begun.lacks_m4b) = (0, false, *lacks_m4b && was_due);
                begun.missing.clear();
            }
            Ended::Stopped { unread } => {
                begun.left_out = unread.filter(|_| was_due).unwrap_or(begun.left_out);
                (begun.wants_m4b, begun.lacks_m4b) =
                    (false, was_due && begun.left_out == 0 && begun.missing.is_empty());
            }
            Ended::Deleted => (begun.left_out, begun.lacks_m4b, begun.missing) = (0, false, Vec::new()),
        }
    });
}

/// This computer has read a chapter, and `left` are still to be read; after the last one it makes the M4B.
pub fn chapter_read(s: &mut AppState, book: &str, left: usize) {
    change_rows(s, book, |begun| {
        if begun.left_out > 0 || !begun.missing.is_empty() {
            (begun.left_out, begun.wants_m4b) = (left, left == 0);
            begun.missing.retain(|_| left > 0);
        }
    });
}
