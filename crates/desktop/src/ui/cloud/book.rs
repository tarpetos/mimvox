//! A book: each chapter goes into the book's folder as it arrives, and stays there however the job ends.

use super::desk::{At, Cloud, Gauge, Over};
use super::run::{self, hold, is_step_free, known, note};
use super::wire::Trouble;
use super::{begun, bring, desk, texts};
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::away::shelf::{Count, Shelf};
use crate::ui::away::{self, pack};
use crate::ui::queue::{Away, Item, Phase};
use mimvox_license::cloud::{MAX_FILE, Recipe, State};
use std::io;

/// No price counts the search for the speakers yet: such a book is made on this computer.
pub(in crate::ui) const CHARACTER_VOICES: bool = false;

/// The server takes no job of more parts.
pub(in crate::ui) const MOST_CHAPTERS: usize = 2_000;

/// The other formats count as 16-bit sound at 44,100 Hz.
const COMPRESSED: [&str; 4] = ["mp3", "ogg", "opus", "m4a"];

/// Seconds of sound in the largest file: the best MP3 has 320 kbit/s.
fn most_s(format: &str) -> f32 {
    MAX_FILE as f32 / if COMPRESSED.contains(&format) { 40_000.0 } else { 88_200.0 }
}

/// Seconds of a chapter: 70% of the largest file, for the length is an estimate.
pub(in crate::ui) fn longest_chapter_s(format: &str) -> f32 {
    most_s(format) * 0.7
}

/// Seconds of one M4B file at its 96 kbit/s: 80%, for many chapters' estimates even out.
pub(in crate::ui) fn longest_m4b_s() -> f32 {
    MAX_FILE as f32 / 12_000.0 * 0.8
}

/// Characters of one file when its length is not known: at Speed 0.8 the slowest language has more than 2.4 a second.
pub(in crate::ui) fn longest_text(format: &str) -> u64 {
    (most_s(format) * 2.4) as u64
}

/// Whether the cloud can make the book at any price. How long its chapters are, only the Book tab knows.
pub(super) fn fits(recipe: &Recipe) -> bool {
    (1..=MOST_CHAPTERS).contains(&recipe.chapters.len())
        && (CHARACTER_VOICES || !pack::has_character_voices(&recipe.params))
}

/// A chapter that does not come waits for the others, and never ends the job: they are paid for.
pub(super) fn not_fetched(s: &mut AppState, id: u64, name: String, trouble: &Trouble) {
    let Some(known) = known(s, id) else { return };
    match trouble {
        Trouble::Stopped => {}
        Trouble::LinkRefused | Trouble::Answered(404) => {
            known.damaged.insert(name);
            known.list_again();
            if std::mem::replace(&mut known.listed_again, true) {
                let is_gone = matches!(trouble, Trouble::Answered(_));
                hold(s, id, t(if is_gone { "cloud.gone" } else { "cloud.held" }));
            }
        }
        Trouble::NotTheFile if known.damaged.insert(name) => {}
        Trouble::NotTheFile => {
            known.list_again();
            hold(s, id, t("cloud.damaged"));
        }
        Trouble::NotAllowed => hold(s, id, texts::failed("internal")),
        Trouble::Unwritable => hold(s, id, t("cloud.unwritable")),
        _ => hold(s, id, t("cloud.held")),
    }
}

/// Nothing more comes: places what is still in the work folder, and counts the chapters.
pub(super) fn count(s: &mut AppState, item: &Item) {
    if item.begun().is_some() {
        return begun::count(s, item);
    }
    if !is_step_free(s, item) {
        return;
    }
    let (Some(data), Some(folder)) = (away::data(s), away::folder(s, item.id)) else {
        return hold(s, item.id, t("cloud.unwritable"));
    };
    let (id, title) = (item.id, item.text.clone());
    let have = item.away.as_ref().map(|away| away.have.clone()).unwrap_or_default();
    let sizes = item.away.as_ref().map(bring::saved_sizes).unwrap_or_default();
    let listed: Vec<_> = s.cloud.desk.known(item).listed.values().cloned().collect();
    let work = move |_: &dyn Cloud, _: &Gauge| {
        let cut = bring::are_whole(&folder, &sizes).err().unwrap_or_default();
        let counted = (|| {
            let mut shelf = Shelf::open(&data, &folder, &title)?;
            shelf.place_all()?;
            let is_whole = listed.iter().all(|made| shelf.holds(&made.name, &made.sha256, made.bytes));
            io::Result::Ok((shelf.count(&have), is_whole))
        })();
        (counted, cut)
    };
    desk::run(s, At::Step(id), work, move |s, (counted, cut)| {
        bring::is_cut(s, id, cut);
        match counted {
            Ok((count, is_whole)) => goes_on(s, id, count, is_whole),
            Err(e) => {
                eprintln!("mimvox: a chapter from the cloud was not put in place: {e}");
                hold(s, id, t("cloud.unwritable"));
            }
        }
    });
}

pub(super) fn goes_on(s: &mut AppState, id: u64, count: Count, is_whole: bool) {
    if count.folder.is_some() || s.queue.get(id).is_some_and(|item| item.begun().is_none()) {
        s.queue.kept_in(id, count.folder.clone());
    }
    let Some(known) = known(s, id) else { return };
    let is_all = count.came >= count.all && count.has_m4b;
    if known.gone.is_some() && is_all && known.over.as_ref().is_some_and(|over| over.failed.is_some()) {
        known.over = None;
        return lands(s, id, count);
    }
    if known.over.is_some() {
        known.count = Some(count);
        return run::ends(s, id, Over::default());
    }
    if !is_whole {
        return bring::fetch_again(s, id);
    }
    let is_short = !is_all || count.has_moved;
    let over = match known.state {
        Some(State::Done) if is_short && !std::mem::replace(&mut known.was_short, true) => return known.list_again(),
        Some(State::Done) if is_all => return lands(s, id, count),
        Some(State::Done) => Over { failed: Some(t("cloud.gone")), ..Over::default() },
        _ => Over { failed: known.why.take(), reports: true, ..Over::default() },
    };
    known.count = Some(count);
    run::ends(s, id, over);
}

/// The work folder stays until the queue's file has the end: it says which chapters are placed.
fn lands(s: &mut AppState, id: u64, count: Count) {
    note(s, id, |away| {
        (away.unreported, away.pct, away.held) = (away.cut.is_empty(), 1.0, None);
        away.sizes.clear();
        note_count(away, count);
    });
    begun::is_over(s, id, false);
    s.queue.away_book_done(id);
    if let Some(says) = run::both(bring::says_cut(s, id), begun::says(s, id)) {
        s.queue.noted(id, says);
    }
    s.cloud.desk.forget(id);
}

/// With no chapter here the Book tab sends the book, so nothing is left of it.
pub(super) fn note_count(away: &mut Away, count: Count) {
    let chapters = away.chapters.get_or_insert_default();
    (chapters.came, chapters.all) = (count.came, count.all);
    chapters.left = if count.came > 0 { count.left } else { Vec::new() };
}

/// What is still to come is paid for, and this computer cannot take all of it now.
pub(super) fn is_stuck(s: &AppState, item: &Item) -> bool {
    let is_held = item.away.as_ref().is_some_and(|away| away.held.is_some() && away.phase != Phase::Packing);
    run::is_stranded(s, item)
        || is_held
            && !begun::waits(item)
            && s.cloud.desk.seen(item).is_some_and(|known| known.has_ended || known.over.is_some())
}
