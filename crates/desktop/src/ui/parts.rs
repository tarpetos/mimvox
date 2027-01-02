//! The parts of a result in Results: the button that opens them, and the view that takes the place of Speak's text.

pub(super) mod again;
pub(super) mod anew;
mod counts;
mod focus;
mod from_queue;
pub(super) mod lock;
mod lost;
mod notice;
pub(super) mod origin;
mod outbox;
mod playing;
pub(super) mod save;
mod scale;
mod selection;
mod state;
mod style;
mod takes;
pub(super) mod turn;
mod unsaid;
mod view;

use super::components::{Button, Tone, icons};
use super::playbar::Status;
use super::queue::store::inside;
use super::shell::EngineStatus;
use super::speak::Take;
use super::textbox::{Reading, TextBox};
use super::theme::{Palette, ty};
use super::{errors, normox, onboarding, shell};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::{self, EngineError, OpenedParts, PartEdit, PartTake, PartsSegment};
use crate::i18n::{t, tf};
use crate::state::{AppState, Screen};
pub(super) use lost::{deleted, gone, listed};
use mimvox_license::Mode;
pub(super) use outbox::Named;
use outbox::{Act, Change, Outboxes, Unstored};
pub(super) use playing::{Track, drop_play, fetching_play, plays_to, stop_of};
#[cfg(test)]
pub(super) use playing::{asks_to_play, is_to_play};
use rune::{El, TextEdit, Tx, col, row, text};
use selection::Selection;
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashMap, HashSet};
pub(super) use style::panel as style_panel;
use takes::{ORIGINAL, Takes};
pub(super) use view::view;

/// How long a text rests before its edit goes to the engine.
const REST_S: f64 = 1.0;

/// The `parts.open` request waiting for its answer.
struct Asked {
    req: u64,
    of: Named,
    /// The part that a task of the queue opens.
    part: Option<usize>,
    /// The changes that the engine can have stored after it read the edits for its answer, in the order of the actions.
    later: Vec<Change>,
    /// The part and the number of every take that was made since: an answer without one of them is an older one.
    made: Vec<(usize, u32)>,
    news: anew::Count,
}

impl Asked {
    fn change(&mut self, change: Change) {
        self.later.retain(|older| !change.voids(older));
        self.later.push(change);
    }

    fn is_answered_by(&self, opened: &OpenedParts) -> bool {
        let has = |part: usize, take: u32| {
            let mut kept = opened.state.iter().filter(|kept| kept.part == part).flat_map(|kept| &kept.takes);
            kept.any(|kept| kept.take == take)
        };
        self.made.iter().all(|(part, take)| has(*part, *take))
    }
}

#[derive(Default)]
pub struct PartsState {
    asked: Option<Asked>,
    open: Option<OpenedParts>,
    /// That of the engine that let them open.
    mode: Option<Mode>,
    anew: anew::Anew,
    news: anew::Count,
    /// Its own for each opening, as two results can have the same bytes.
    opening: u64,
    /// The number of the part whose row is open.
    part: Option<usize>,
    /// Its text.
    text: TextBox,
    /// The part that the list scrolls to once it is on the screen.
    go_to: Option<usize>,
    /// The unmade edit in it, as it was seen last.
    edit: Option<PartEdit>,
    /// The text and what is highlighted in it as they were seen last, and since when.
    seen: (String, Option<Value>, f64),
    /// The texts of the parts that were open before.
    closed: HashMap<usize, TextBox>,
    /// The unmade edits, as the engine has them once it has every change.
    edits: HashMap<usize, PartEdit>,
    /// Those of every part that has new ones.
    takes: HashMap<usize, Takes>,
    /// The part and the number of the take in whose row the user is asked whether to delete it.
    asks: Option<(usize, u32)>,
    selection: Selection,
    /// What Make again was pressed for, until it is sent.
    asked_for: BTreeSet<usize>,
    outbox: Outboxes,
    /// To be selected once their result opens, with what was sent: a task did not make them while it was not open.
    left: Vec<(Named, turn::Sent)>,
    /// The task that is being made, whatever result is open.
    run: Option<turn::Run>,
    checks: Vec<turn::Check>,
    saves: Vec<save::Save>,
    /// The user is asked whether to save without the unmade edits.
    asks_to_save: bool,
    /// The engine ended while it saved the open parts, or is unsure of the save, and has not said what is left of them.
    cut_off: bool,
    sounds: playing::Asked,
    /// The part and the take that the player is in, and whether they play, as they were seen last.
    heard: Option<((usize, u32), bool)>,
    /// Of the scale beside the list.
    thumb: scale::Thumb,
}

/// Without the white space around it, as the engine sees it: Python counts U+001C to U+001F too.
fn stripped(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// A text with its highlighted places, as the engine keeps it.
fn edit_of(text: &str, places: &normox::Places) -> PartEdit {
    let trimmed = stripped(text);
    PartEdit { text: trimmed.to_owned(), pieces: places.pieces_of(text, trimmed).map(Value::from) }
}

/// [`edit_of`] what the engine has.
fn stored(text: &str, pieces: Option<&Value>) -> PartEdit {
    edit_of(text, &normox::Places::of_pieces(text, pieces))
}

/// What is read and what is said, however the places are cut into pieces: two edits are compared by it.
fn meant(edit: &PartEdit) -> (&str, String) {
    let pieces = edit.pieces.as_ref().and_then(Value::as_array);
    (&edit.text, pieces.map_or_else(|| edit.text.clone(), |pieces| normox::said(pieces)))
}

fn box_of(edit: &PartEdit) -> TextBox {
    let normox = normox::Places::of_pieces(&edit.text, edit.pieces.as_ref());
    TextBox { edit: TextEdit::new(edit.text.as_str()), normox, ..TextBox::default() }
}

impl PartsState {
    pub fn is_open(&self) -> bool {
        self.open.is_some()
    }

    pub(super) fn language(&self) -> Option<&str> {
        self.open.as_ref().map(|open| open.record.language.as_str())
    }

    /// What a screen reader calls a tool of the text box on the screen: every part has the same ones.
    pub(super) fn tool_name(&self, tool: String) -> String {
        self.part.map_or_else(|| tool.clone(), |n| tf("parts.tool", &[("tool", &tool), ("n", &n)]))
    }

    /// Those that the model of the result uses.
    pub(super) fn marks(&self) -> Option<&[String]> {
        self.open.as_ref()?.marks.as_deref()
    }

    /// That of the open part.
    pub(super) fn text_box(&self, locked: bool) -> Option<Reading<'_>> {
        self.part?;
        let record = &self.open.as_ref()?.record;
        let (language, model) = (record.language.clone(), record.settings.model.clone());
        let exact_stress = model == "holos";
        Some(Reading { input: &self.text, key: "part-text", language, exact_stress, model, locked })
    }

    /// The open row. A tool keeps it as it is drawn: Rune can hand it a press after another row opened and before it draws
    /// that.
    pub(super) fn row(&self) -> (u64, Option<usize>) {
        (self.opening, self.part)
    }

    pub(super) fn text_box_mut(&mut self) -> Option<&mut TextBox> {
        self.part.map(|_| &mut self.text)
    }

    /// Those of the parts that were open before too.
    pub(super) fn text_boxes_mut(&mut self) -> impl Iterator<Item = &mut TextBox> {
        self.closed.values_mut().chain(self.part.map(|_| &mut self.text))
    }

    /// How many parts the open result has.
    fn count(&self) -> usize {
        self.open.as_ref().map_or(0, |open| open.record.segments.len())
    }

    /// How far the list is scrolled down.
    pub(super) fn scrolled(&self) -> f32 {
        self.thumb.top()
    }

    /// The parts on the screen are those of this card.
    pub(super) fn shows(&self, take: &Take) -> bool {
        let of_it = |open: &OpenedParts| open.path == take.path && take.sha256.as_ref() == Some(&open.sha256);
        self.open.as_ref().is_some_and(of_it)
    }

    /// The result whose parts are open.
    fn named(&self) -> Option<Named> {
        self.open.as_ref().map(Named::of_open)
    }

    /// The open parts are those of this result.
    fn is_of(&self, of: &Named) -> bool {
        self.open.as_ref().is_some_and(|open| (&open.path, &open.sha256) == (&of.path, &of.sha256))
    }

    /// The text and the spoken words of its chosen take.
    fn chosen(&self, part: usize) -> Option<PartEdit> {
        self.says(part, self.chosen_take(part))
    }

    /// Only the text of [`PartsState::chosen`].
    fn chosen_text(&self, part: usize) -> Option<&str> {
        let new = self.takes.get(&part).and_then(Takes::chosen).map(|take| &take.says.text);
        let original = || Some(&self.segment(part)?.original);
        new.or_else(original).map(String::as_str)
    }

    /// [`PartsState::chosen`] of the take with this number.
    fn says(&self, part: usize, take: u32) -> Option<PartEdit> {
        let new = self.takes.get(&part).and_then(|takes| takes.get(take));
        new.map(|take| take.says.clone()).or_else(|| Some(self.original(part)?.says))
    }

    /// The number of its chosen take.
    fn chosen_take(&self, part: usize) -> u32 {
        self.takes.get(&part).map_or(ORIGINAL, Takes::chosen_take)
    }

    /// The take that the result was saved with.
    fn original(&self, part: usize) -> Option<PartTake> {
        let segment = self.segment(part)?;
        let says = stored(&segment.original, segment.pieces.as_ref());
        let duration_s = Some(segment.duration_s());
        Some(PartTake { take: ORIGINAL, says, played: true, duration_s, unsaid: segment.unsaid })
    }

    /// Its original take in the record.
    fn segment(&self, part: usize) -> Option<&PartsSegment> {
        self.open.as_ref()?.record.segments.get(part.checked_sub(1)?)
    }

    /// How long its chosen take is, if that is known.
    fn length(&self, part: usize) -> Option<f32> {
        match self.takes.get(&part).and_then(Takes::chosen) {
            Some(take) => take.duration_s,
            None => self.segment(part).map(PartsSegment::duration_s),
        }
    }

    /// The speech of its chosen take may lack words.
    fn may_lack_words(&self, part: usize) -> bool {
        let new = self.takes.get(&part).and_then(Takes::chosen).map(|take| take.unsaid);
        new.or_else(|| Some(self.segment(part)?.unsaid)).unwrap_or(false)
    }

    /// What Make again has a part say: with an emptied text box, what its chosen take says.
    fn to_say(&self, part: usize) -> Option<PartEdit> {
        let edit = if self.part == Some(part) {
            let TextBox { edit, normox, .. } = &self.text;
            Some(edit_of(&edit.text, normox)).filter(|typed| !typed.text.is_empty())
        } else {
            self.edits.get(&part).cloned()
        };
        edit.or_else(|| self.chosen(part))
    }

    /// An emptied text box is no change.
    fn differs(&self, part: usize, edit: &PartEdit) -> bool {
        !edit.text.is_empty() && self.chosen(part).is_some_and(|chosen| meant(&chosen) != meant(edit))
    }

    fn select_changed(&mut self, locked: &HashSet<usize>) {
        let changes = self.edits.iter().filter(|(part, _)| !locked.contains(part));
        let changed = changes.filter(|(part, edit)| self.differs(**part, edit));
        self.selection = Selection::of_changed(changed.map(|(part, _)| *part));
    }

    /// A task did not make this part, which was locked with this text. The app can have ended before the engine had it.
    fn select_again(&mut self, of: Named, sent: turn::Sent) {
        if !self.is_of(&of) {
            return self.left.push((of, sent));
        }
        let (part, says) = (sent.part, stored(&sent.says.text, sent.says.pieces.as_ref()));
        let edit = Some(says).filter(|says| self.differs(part, says));
        self.selection.again(part, edit.is_some());
        if edit.as_ref().map(meant) != self.edits.get(&part).map(meant) {
            self.change(&of, Change { part, act: Act::Edit(edit) });
        }
    }

    fn select_left(&mut self) {
        for (of, sent) in std::mem::take(&mut self.left) {
            self.select_again(of, sent);
        }
    }

    /// The part is locked now. Its text box shows what was sent, also when it was emptied.
    fn is_sent(&mut self, part: usize, says: &PartEdit) {
        self.selection.set_by_user(part, false);
        self.asks.take_if(|(asked, _)| *asked == part);
        let open = self.part == Some(part);
        let Some(input) = (if open { Some(&mut self.text) } else { self.closed.get_mut(&part) }) else { return };
        if stripped(&input.edit.text).is_empty() {
            let focused = input.edit.focused;
            *input = box_of(says);
            input.edit.focused = focused;
        }
        input.normox.sent();
        (input.marks_menu, input.guide) = (false, false);
    }

    /// Brings the unmade edit of the open part and its selection up to its text.
    fn follow(&mut self, now: f64) {
        let Some(part) = self.part else { return };
        let TextBox { edit, normox, .. } = &mut self.text;
        normox.follow_at(edit, now);
        let edit = Some(edit_of(&edit.text, normox)).filter(|edit| self.differs(part, edit));
        if edit.as_ref().map(meant) != self.edit.as_ref().map(meant) {
            self.selection.follow(part, edit.is_some());
            self.edit = edit;
        }
    }

    /// What the outbox does not have of the open part.
    fn unsent(&mut self, now: f64) -> Option<Change> {
        self.follow(now);
        let (part, edit) = (self.part?, &self.edit);
        let new = edit.as_ref().map(meant) != self.edits.get(&part).map(meant);
        new.then(|| Change { part, act: Act::Edit(edit.clone()) })
    }

    /// This changes in the result, in the engine too.
    fn change(&mut self, of: &Named, change: Change) {
        if self.is_of(of) {
            self.lay_over([change.clone()]);
        }
        if let Some(asked) = self.asked.as_mut().filter(|asked| asked.of == *of) {
            asked.change(change.clone());
        }
        self.outbox.put(of, change);
    }

    fn lay_over(&mut self, changes: impl IntoIterator<Item = Change>) {
        for Change { part, act } in changes {
            match act {
                Act::Edit(Some(edit)) => {
                    self.edits.insert(part, edit);
                }
                Act::Edit(None) => {
                    self.edits.remove(&part);
                }
                Act::Choose(take) => {
                    if let Some(takes) = self.takes.get_mut(&part) {
                        takes.choose(take);
                    }
                    self.edits.remove(&part);
                }
                Act::Delete(take) => {
                    if let Some(takes) = self.takes.get_mut(&part) {
                        takes.delete(take);
                    }
                    self.takes.retain(|_, takes| !takes.is_empty());
                }
                Act::Played(take) => {
                    if let Some(takes) = self.takes.get_mut(&part) {
                        takes.played(take);
                    }
                }
            }
        }
    }

    /// When the text of the open part has rested, as long as the outbox does not have it.
    fn rests_at(&mut self, now: f64) -> Option<f64> {
        let unsent = self.unsent(now);
        let (text, places) = (&self.text.edit.text, &self.text.normox);
        let pieces = places.pieces(text).map(Value::from);
        if self.seen.0 != *text || self.seen.1 != pieces {
            self.seen = (text.clone(), pieces, now);
        }
        unsent.map(|_| self.seen.2 + REST_S)
    }
}

fn open(s: &mut AppState, card: u64) {
    if let Some(of) = s.speak.takes.iter().find(|take| take.id == card).and_then(Named::of) {
        ask(s, of, None);
    }
}

fn ask(s: &mut AppState, of: Named, part: Option<usize>) {
    if let Some(asked) = s.parts.asked.as_mut().filter(|asked| asked.of == of) {
        asked.part = part;
        return;
    }
    hand_in(s);
    s.parts.outbox.read();
    let (method, params) = protocol::parts_open(&of.path, Some(&of.sha256));
    let later = s.parts.outbox.changes(&of);
    let news = s.parts.news;
    s.parts.asked = shell::request(s, method, params).map(|req| Asked { req, of, part, later, made: Vec::new(), news });
    if s.parts.asked.is_some() {
        s.parts.outbox.give_up();
    } else {
        let why = shell::engine_down(s, t("speak.engine_not_running"));
        shell::toast(s, Tone::Danger, tf("parts.not_opened", &[("why", &why)]));
    }
}

/// The parts are on the screen, in the place of Speak's text.
fn on_screen(s: &AppState) -> bool {
    s.screen == Screen::Speak && !s.book.shown && s.parts.is_open()
}

/// These parts take the place of what is on the screen, or the text comes back.
fn show(s: &mut AppState, mut open: Option<OpenedParts>) {
    leave(s);
    let (mut edits, mut takes) = (HashMap::new(), HashMap::new());
    for mut kept in open.iter_mut().flat_map(|open| std::mem::take(&mut open.state)) {
        let part = kept.part;
        edits.extend(kept.edit.take().map(|edit| (part, stored(&edit.text, edit.pieces.as_ref()))));
        takes.extend(Takes::of(kept).map(|takes| (part, takes)));
    }
    drop_play(s);
    let PartsState { news, opening, outbox, left, run, checks, saves, sounds, .. } = std::mem::take(&mut s.parts);
    let (mode, anew, opening) = (s.shell.engine_mode, anew::Anew::since(news), opening + 1);
    let kept = PartsState { news, outbox, left, run, checks, saves, sounds, ..PartsState::default() };
    s.parts = PartsState { open, mode, anew, opening, edits, takes, ..kept };
    if on_screen(s) {
        close_menus(s);
    }
}

/// [`show`] for an answer of the engine, which was asked at this count and can lack these changes.
fn show_opened(s: &mut AppState, opened: OpenedParts, later: Vec<Change>, news: anew::Count) {
    let of = Named::of_open(&opened);
    show(s, Some(opened));
    s.parts.anew = anew::Anew::since(news);
    let since = s.parts.outbox.changes(&of);
    s.parts.lay_over(later.into_iter().chain(since));
    let locked = lock::all(s);
    s.parts.select_changed(&locked);
    s.parts.select_left();
}

/// They change the settings and the text that the parts hide.
fn close_menus(s: &mut AppState) {
    s.speak.model_menu = false;
    s.shell.voice_menu_open = false;
    s.langpick.open = None;
    (s.speak.text.marks_menu, s.speak.text.guide) = (false, false);
}

pub(super) fn close(s: &mut AppState) {
    show(s, None);
}

/// The parts of these results go with the requests for them and what the engine was not sent. True when they were open,
/// about to open or being saved.
fn forget_result(s: &mut AppState, is_it: impl Fn(&Named) -> bool) -> bool {
    let parts = &mut s.parts;
    let was_asked = parts.asked.take_if(|asked| is_it(&asked.of)).is_some();
    parts.outbox.forget(&is_it);
    parts.left.retain(|(left, _)| !is_it(left));
    parts.checks.retain(|check| !is_it(&check.of));
    let was_saved = save::forget(&mut parts.saves, &is_it);
    let was_open = parts.named().is_some_and(|of| is_it(&of));
    if was_open {
        let PartsState { asked, news, opening, outbox, left, run, checks, saves, sounds, .. } = std::mem::take(parts);
        *parts = PartsState { asked, news, opening, outbox, left, run, checks, saves, sounds, ..PartsState::default() };
        drop_play(s);
    }
    was_asked || was_open || was_saved
}

/// The user presses the line of a part.
pub(super) fn press(s: &mut AppState, number: usize) {
    leave(s);
    let (now, sent) = (shell::clock_now(s), lock::sent(s, number));
    let parts = &mut s.parts;
    parts.asks = None;
    let last = parts.part.take();
    if let Some(last) = last {
        let mut text = std::mem::take(&mut parts.text);
        text.put_away();
        parts.closed.insert(last, text);
    }
    let Some(chosen) = parts.chosen(number) else { return };
    if last != Some(number) {
        parts.edit = match sent {
            Some(says) => Some(says).filter(|says| parts.differs(number, says)),
            None => parts.edits.get(&number).cloned(),
        };
        let new = || box_of(parts.edit.as_ref().unwrap_or(&chosen));
        parts.text = parts.closed.remove(&number).unwrap_or_else(new);
        parts.text.normox.shown_at(now);
        parts.part = Some(number);
    }
}

/// The row of this part is open, also when it was already.
fn open_row(s: &mut AppState, number: usize) {
    if s.parts.part != Some(number) {
        press(s, number);
    }
}

/// [`open_row`], and the list shows it.
fn go_to(s: &mut AppState, tx: &mut Tx, number: usize) {
    open_row(s, number);
    tx.scroll_into_view_in("parts-list", format!("part{number}"));
}

/// This part of a result has a new take, which is the chosen one. As the part was locked, every edit of it is older.
fn made(s: &mut AppState, of: &Named, part: usize, take: PartTake) {
    let now = shell::clock_now(s);
    let parts = &mut s.parts;
    let chosen_again = parts.outbox.made(of, part, take.take);
    if let Some(asked) = parts.asked.as_mut().filter(|asked| asked.of == *of) {
        asked.made.push((part, take.take));
        let chosen = Change { part, act: Act::Choose(take.take) };
        asked.later.retain(|older| !chosen.voids(older));
        asked.later.extend(chosen_again.then_some(chosen));
    }
    if !parts.is_of(of) {
        return;
    }
    if parts.edits.remove(&part).is_some() {
        parts.selection.follow(part, false);
    }
    parts.takes.entry(part).or_default().made(take);
    parts.follow(now);
}

/// [`made`] for a part that its task gave back as not made. What the user has changed in it since then stays. The engine
/// can have stored an older change over the take by now.
fn made_after_all(s: &mut AppState, of: &Named, part: usize, take: PartTake) {
    if !s.parts.is_of(of) {
        return;
    }
    let newer = s.parts.to_say(part).is_some_and(|says| meant(&says) != meant(&take.says));
    if newer {
        hand_in(s);
    } else {
        s.parts.selection.set_by_user(part, false);
    }
    let edit = s.parts.edits.get(&part).filter(|_| newer).cloned();
    s.parts.change(of, Change { part, act: Act::Choose(take.take) });
    made(s, of, part, take);
    if edit.is_some() {
        s.parts.change(of, Change { part, act: Act::Edit(edit) });
    }
}

/// The engine tells late of this take, of which another one has taken the place as the chosen one.
fn made_before(s: &mut AppState, of: &Named, part: usize, take: PartTake) {
    if s.parts.is_of(of) {
        s.parts.takes.entry(part).or_default().add(take);
    }
}

/// New takes are being made.
pub(super) fn making(s: &AppState) -> bool {
    s.parts.run.is_some()
}

fn back(s: &mut AppState) {
    close(s);
    s.speak.text.edit.focused = true;
}

/// The open part leaves the screen, and its request to Normox goes with it: Make again does not wait any longer.
fn leave(s: &mut AppState) {
    if s.parts.text.normox.waits() {
        again::send(s);
    }
    hand_in(s);
}

/// Hands in the edit of the open part, however long it has rested.
fn hand_in(s: &mut AppState) {
    let now = shell::clock_now(s);
    let parts = &mut s.parts;
    let Some(change) = parts.unsent(now) else { return };
    let Some(of) = parts.named() else { return };
    parts.change(&of, change);
}

fn send(s: &mut AppState) {
    if !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        return;
    }
    let now = shell::clock_now(s);
    let held = save::asked_for(s);
    let mut outbox = std::mem::take(&mut s.parts.outbox);
    outbox.send(now, &held, |(method, params)| shell::request(s, method, params));
    s.parts.outbox = outbox;
}

/// The engine has every change of a part, but for those that it could not store, and saves no parts. Without an engine
/// nothing waits.
pub(super) fn all_stored(s: &AppState) -> bool {
    !matches!(s.shell.engine, EngineStatus::Ready { .. }) || s.parts.outbox.is_free() && !saving(s)
}

/// Chosen takes are on their way to a new result.
pub(super) fn saving(s: &AppState) -> bool {
    !s.parts.saves.is_empty()
}

/// [`all_stored`], after the edit of the open part was sent too, however long it has rested.
pub(super) fn store(s: &mut AppState) -> bool {
    hand_in(s);
    send(s);
    all_stored(s)
}

/// The engine is about to end, after [`store`]. What it did not answer is in the file for the next one when this returns.
pub(super) fn keep_unsent(s: &mut AppState) {
    s.parts.outbox.keep_last();
}

/// The data folder `from`, with the results in it, is `to` now.
pub(super) fn moved(s: &mut AppState, from: &FullPath, to: &FullPath) {
    s.parts.outbox.moved(from, to);
    let open = s.parts.open.iter_mut().map(|open| &mut open.path);
    let left = s.parts.left.iter_mut().map(|(of, _)| &mut of.path);
    let checks = s.parts.checks.iter_mut().map(|check| &mut check.of.path);
    let loaded = s.playbar.now.iter_mut().filter_map(|now| now.parts.as_mut()).map(Track::path);
    for path in s.parts.outbox.paths().chain(open).chain(left).chain(checks).chain(loaded) {
        // As the engine names a result.
        if let (Some(name), Ok(to)) = (inside(path, from), to.plain()) {
            *path = to.join(name);
        }
    }
}

/// Once a frame. Whether what the window shows changed, and when to look again.
pub(super) fn settle(s: &mut AppState) -> (bool, Option<f64>) {
    let now = shell::clock_now(s);
    if !s.shell.scripted() {
        s.parts.outbox.follow(now, &s.shell.data_dir, onboarding::data_dir_in_use);
    }
    s.parts.outbox.read_again(now);
    let mut rests = s.parts.rests_at(now);
    if rests.take_if(|at| now + 1e-3 >= *at).is_some() {
        hand_in(s);
    }
    let (changed, plays) = playing::settle(s);
    send(s);
    save::go_on(s);
    s.parts.outbox.keep(now, !matches!(s.shell.engine, EngineStatus::Ready { .. }));
    (changed, [rests, s.parts.outbox.due(), plays].into_iter().flatten().reduce(f64::min))
}

/// The engine has answered the first change of a result.
fn on_stored(s: &mut AppState, id: u64, result: &Result<Value, EngineError>) {
    let now = shell::clock_now(s);
    let request = s.parts.outbox.request(id).map(|(of, change)| (of.clone(), turn::has_begun(s, of, change.part)));
    let Some((of, late)) = request else { return };
    let unstored = s.parts.outbox.on_answer(id, result, late, now);
    let Err(e) = result else { return };
    eprintln!("mimvox: a change of a part was not stored: {e:?}");
    if s.parts.outbox.rests(&of) && save::not_stored(s, &of, e) {
        return;
    }
    match unstored {
        None => {}
        Some(Unstored::Waits) => shell::toast(s, Tone::Danger, tf("parts.not_saved", &[("why", &errors::say(e))])),
        Some(Unstored::Lost) if lost::is_lost(e) => {
            let has_card = lost::card_of(s, &of).is_some();
            lost::ends(s, &of, e, has_card);
        }
        Some(Unstored::Lost) => _ = lost::unrecorded(s, &of, e),
    }
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    turn::on_engine(s, msg);
    hear(s, msg);
    // Last: what it asks waits for all that the message changes.
    anew::on_engine(s, msg);
}

fn hear(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Exited { .. } => {
            (s.parts.asked, s.parts.sounds) = (None, playing::Asked::default());
            s.parts.outbox.on_exit();
            save::engine_gone(s);
        }
        EngineMsg::Response { id, result } if s.parts.outbox.asked(*id) => on_stored(s, *id, result),
        EngineMsg::Response { id, result } if save::has(s, *id) => save::answered(s, *id, result),
        EngineMsg::Response { id, result } if s.parts.sounds.has(*id) => playing::answered(s, *id, result),
        EngineMsg::Response { id, result } if s.parts.anew.has(*id) => anew::answered(s, result),
        EngineMsg::Response { id, result } if s.parts.asked.as_ref().is_some_and(|asked| asked.req == *id) => {
            let result = result.clone().and_then(protocol::parse_result::<OpenedParts>);
            if let Ok(opened) = &result {
                turn::answered(s, &Named::of_open(opened), &opened.answers);
            }
            let Some(asked) = s.parts.asked.take() else { return };
            match result {
                Ok(opened) if !asked.is_answered_by(&opened) => ask(s, asked.of, asked.part),
                Ok(opened) => {
                    if asked.part.is_some() {
                        from_queue::to_speak(s);
                    }
                    show_opened(s, opened, asked.later, asked.news);
                    if let Some(part) = asked.part {
                        from_queue::go_to(s, part);
                    }
                }
                Err(e) if e.reason_is("result_gone") => lost::ends(s, &asked.of, &e, true),
                Err(e) => {
                    let is_told = lost::unrecorded(s, &asked.of, &e)
                        || e.reason_is("result_changed") && !lost::replaced(s, &asked.of, true);
                    if is_told {
                        return;
                    }
                    let why = errors::say_or(&e, &t("history.try_again"));
                    shell::toast(s, Tone::Danger, tf("parts.not_opened", &[("why", &why)]));
                }
            }
        }
        // A ready engine still answers what it was asked while it started.
        EngineMsg::Ready(_) | EngineMsg::Event(_) | EngineMsg::Response { .. } => {}
    }
}

/// Why a result does not open; the engine's word for it in a sentence.
fn why_not(take: &Take) -> Option<String> {
    match take.parts.as_deref() {
        Some("ok") => None,
        Some("old_record") => Some(t("parts.old_record")),
        Some("personal_file") => Some(t("license.why_made")),
        Some("personal_takes") => Some(t("parts.personal_takes")),
        _ => Some(t("parts.no_record")),
    }
}

pub(super) fn card_row(s: &AppState, p: Palette, take: &Take) -> El {
    let (id, why) = (take.id, why_not(take));
    let open = Button::new(t("record.parts_heading"))
        .small()
        .icon(&icons::PARTS)
        .key(format!("parts{id}"))
        .disabled(why.is_some() || s.parts.shows(take))
        .on_press_tx(move |s, tx| {
            open(s, id);
            // This button grays out, and the focus would go on to the one that deletes the result.
            tx.focus_when_shown("parts-back", tx.by_keys());
        })
        .build(p);
    let line = |key: &str, line: String, ink| text(line).key(format!("{key}{id}")).font(ty::CAPTION).color(ink).wrap();
    let beside = col()
        .grow(1.0)
        .min_w(0.0)
        .children(counts::on_card(s, take).map(|said| line("parts-new", said, p.warn)))
        .children(why.map(|why| line("parts-why", why, p.text_faint)));
    row().w_full().gap(8.0).center_y().child(open).child(beside)
}

const DEMO: [&str; 9] = [
    "Уранці ми вийшли до старого замку.",
    "Дорога йшла через поле, і туман ще лежав у низинах. Провідник мовчав.",
    "На дверях висів важкий за\u{301}мок. Біля воріт стояв віз із борошном, а поруч сидів хлопець і дивився, як ми \
     підіймаємося до брами, і гриз зелене яблуко.",
    "[slow] Він підвів голову і запитав, чи надовго ми приїхали.",
    "Ми відповіли, що до вечора.",
    "Фортецю збудували у 1540 році.\n\nСтіни тут завтовшки 3 м.",
    "[whisper] За цей час вона пережила п'ять облог, і жодна не була вдалою.",
    "Усередині було тихо. [sigh] Пахло хлібом. Господиня поставила чайник і дістала пиріг.",
    "Сідайте, сказала вона, дорога сюди довга.",
];

pub fn scene(s: &mut AppState) {
    super::speak::scene_history(s);
    super::speak::demo_models(s);
    s.speak.takes[0].text = DEMO.join(" ");
    s.shell.normox_languages = vec!["uk".into()];
    demo(s);
    let pieces = json!([
        { "text": "[slow] Фортецю збудували у " },
        { "text": "тисяча п'ятсот сороковому", "was": "1540" },
        { "text": " році.\n\nСтіни тут завтовшки 3 м." },
    ]);
    let edit = stored("[slow] Фортецю збудували у 1540 році.\n\nСтіни тут завтовшки 3 м.", Some(&pieces));
    s.parts.edits.insert(6, edit);
    s.parts.select_changed(&HashSet::new());
    selection::press(s, 2);
    press(s, 6);
}

/// Part 3 is being made, 4 and 8 wait, and 2 and the open one are selected.
pub fn scene_making(s: &mut AppState) {
    scene(s);
    again::demo(s, &[3, 4, 8]);
}

/// Part 3 has two new takes, and the last one was not played yet. Part 1 has one that was.
pub fn scene_takes(s: &mut AppState) {
    scene(s);
    let text = DEMO[2].replace("за\u{301}мок", "замо\u{301}к");
    let mut takes = Takes::default();
    for (take, text, played) in [(2, text.clone(), true), (3, format!("[slow] {text}"), false)] {
        takes.made(demo_take(take, &text, played));
    }
    s.parts.takes.insert(3, takes);
    s.parts.takes.entry(1).or_default().made(demo_take(2, DEMO[0], true));
    press(s, 3);
}

/// The user is asked whether to delete one of them.
pub fn scene_take_delete(s: &mut AppState) {
    scene_takes(s);
    s.parts.asks = Some((3, 3));
}

/// A run is in the part whose takes are open.
pub fn scene_playing(s: &mut AppState) {
    scene_takes(s);
    playing::demo(s, 3, Status::Playing);
}

/// A run of all parts is paused in the second one, and no part is open.
pub fn scene_paused(s: &mut AppState) {
    scene(s);
    press(s, 6);
    playing::demo(s, 2, Status::Paused);
}

/// 300 parts, many of them selected, changed or not played yet, and an open one in the middle.
pub fn scene_long(s: &mut AppState) {
    scene(s);
    demo_with(s, "uk", "omnivoice", 300);
    for part in (20..60).chain([90, 134, 210, 211, 260]) {
        selection::press(s, part);
    }
    for part in (50..=150).step_by(4).chain(200..230).chain([260, 299]) {
        let mut takes = Takes::default();
        takes.made(demo_take(2, DEMO[(part - 1) % 9], part % 3 > 0));
        s.parts.takes.insert(part, takes);
    }
    from_queue::go_to(s, 134);
}

/// The parts are closed, and one of them has a new take.
pub fn scene_new_takes(s: &mut AppState) {
    scene(s);
    s.parts.open = None;
    s.speak.takes[0].takes = 1;
}

/// The parts are closed, and their task goes on.
pub fn scene_closed_making(s: &mut AppState) {
    scene_making(s);
    s.parts.open = None;
}

/// Commercial mode is on, and the newest result has a take that was made without it.
pub fn scene_personal_takes(s: &mut AppState) {
    scene_new_takes(s);
    let card = &mut s.speak.takes[0];
    (card.parts, card.personal) = (Some("personal_takes".into()), false);
    super::license::demo(s, true, true);
}

/// The license was lost, and the task that was sent in Commercial mode waits.
pub fn scene_queue_waits(s: &mut AppState) {
    scene_closed_making(s);
    let task = s.queue.running().expect("a task");
    s.queue.put_back(task);
    s.queue.items.iter_mut().for_each(|item| item.commercial = true);
    super::license::demo_lost(s);
    s.screen = Screen::Queue;
}

/// The voice of the result was trained again since.
pub fn scene_voice_changed(s: &mut AppState) {
    scene(s);
    s.parts.open.iter_mut().for_each(|open| open.voice_changed = true);
}

/// The voice of the result was deleted.
pub fn scene_cannot_make(s: &mut AppState) {
    scene(s);
    let why = "The voice Anna is not there anymore, so no new takes can be made.";
    let Some(open) = &mut s.parts.open else { return };
    (open.record.voice_id, open.record.voice_name) = (Some("anna".into()), Some("Anna".into()));
    open.cannot_make = Some(EngineError::new("not_found", why));
}

/// Words may be missing in the open part and in a closed one.
pub fn scene_unsaid(s: &mut AppState) {
    scene(s);
    let Some(open) = &mut s.parts.open else { return };
    for part in [3, 5] {
        open.record.segments[part - 1].unsaid = true;
    }
    press(s, 3);
}

/// Make again was pressed in Commercial mode, which does not know where the voice comes from.
pub fn scene_origin(s: &mut AppState) {
    scene(s);
    super::license::demo(s, true, true);
    s.shell.voices.iter_mut().for_each(|voice| voice.origin_unknown = true);
    again::press(s);
}

/// The chosen takes are being saved.
pub fn scene_saving(s: &mut AppState) {
    scene_takes(s);
    save::demo(s);
}

/// The user is asked about the text that was changed since.
pub fn scene_save_question(s: &mut AppState) {
    scene_takes(s);
    s.parts.asks_to_save = true;
}

/// The chosen takes were saved, as the newest result.
pub fn scene_saved(s: &mut AppState) {
    scene(s);
    s.parts.open = None;
    let made_again = Some(protocol::MadeAgain { parts: 3, of: 24 });
    let new = Take { id: s.speak.new_take_id(), sha256: Some("saved".into()), made_again, ..s.speak.takes[0].clone() };
    s.speak.takes.insert(0, new);
}

/// A task is being made, and those before it are finished, stopped and failed.
pub fn scene_queue(s: &mut AppState) {
    scene(s);
    again::demo_ended(s);
    scene_closed_making(s);
    s.screen = Screen::Queue;
}

pub(super) fn demo(s: &mut AppState) {
    demo_of(s, "uk", "omnivoice");
}

/// Parts in this language, made with this model.
pub(super) fn demo_of(s: &mut AppState, language: &str, model: &str) {
    demo_with(s, language, model, 24);
}

fn demo_length(text: &str) -> f32 {
    text.chars().count() as f32 / 15.0
}

fn demo_take(take: u32, text: &str, played: bool) -> PartTake {
    PartTake {
        take,
        says: stored(text, None),
        played,
        duration_s: Some(demo_length(text) + take as f32),
        unsaid: false,
    }
}

fn demo_with(s: &mut AppState, language: &str, model: &str, count: usize) {
    let mut end = 0.0;
    let mut segment = |text: &str| {
        let start = end;
        end += demo_length(text);
        json!({ "original": text, "start": start, "end": end })
    };
    let segments: Vec<_> = DEMO.iter().cycle().take(count).map(|text| segment(text)).collect();
    let settings = json!({
        "model": model, "accent": "own", "speed": 1.0, "expressiveness": 0.8, "voice_match": 1.0, "quality": "best",
    });
    let record = json!({ "voice_id": "me", "language": language, "settings": settings, "segments": segments });
    let answer = json!({
        "path": "/data/outputs/20261113_150102.mp3", "sha256": "made-now", "record": record,
        "marks": super::speak::demo_marks(model),
    });
    s.parts = PartsState { open: Some(protocol::parse_result(answer).expect("scene parts")), ..PartsState::default() };
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "the parts of a result",
        ask: |s| {
            let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
            let news = s.parts.news;
            s.parts.asked = Some(Asked { req: 7, of, part: None, later: Vec::new(), made: Vec::new(), news });
        },
        asks: |s| s.parts.asked.is_some(),
        waits: None,
    },
    // The mode does wait for it, but a press on the switch counts: `parts::store`.
    shell::Asked {
        what: "a change of a part",
        ask: |s| {
            let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
            s.parts.outbox.put(&of, Change { part: 1, act: Act::Edit(None) });
            s.parts.outbox.send(0.0, &[], |_| Some(7));
        },
        asks: |s| s.parts.outbox.asked(7),
        waits: None,
    },
    shell::Asked {
        what: "a save of the chosen takes",
        ask: save::asked,
        asks: |s| save::has(s, 7),
        waits: Some("modules.busy_saving"),
    },
    shell::Asked { what: "the open parts anew", ask: anew::asked, asks: |s| s.parts.anew.has(7), waits: None },
    shell::Asked { what: "the sound of parts", ask: asks_to_play, asks: |s| s.parts.sounds.has(7), waits: None },
    shell::Asked { what: "what was made of a task", ask: turn::asked_what_was_made, asks: turn::checks, waits: None },
    shell::Asked { what: "new takes of parts", ask: turn::asked, asks: making, waits: Some("modules.busy_speech") },
];

/// The user typed this in a part a moment ago, and the engine was not sent it yet.
#[cfg(test)]
pub(super) fn typed(s: &mut AppState) {
    demo(s);
    press(s, 1);
    s.parts.text.edit = TextEdit::new("Edited.");
    s.shell.asked = Some(Vec::new());
}

/// [`typed`] in the parts of the result `a.wav` in this data folder.
#[cfg(test)]
pub(super) fn typed_in(s: &mut AppState, data: &FullPath) {
    typed(s);
    s.parts.open.as_mut().unwrap().path = data.plain().unwrap().join("outputs/a.wav");
}

/// What the engine does not store is kept in this data folder.
#[cfg(test)]
pub(super) fn kept_in(s: &mut AppState, data: &FullPath) {
    s.parts.outbox.follow(s.shell.now, data, || Some(data.clone()));
}

/// The engine answers the last change of a part.
#[cfg(test)]
pub(super) fn answer_note(s: &mut AppState, result: Result<Value, EngineError>) {
    let asked = s.shell.asked.as_ref().unwrap();
    let note = asked.iter().rposition(|(method, _)| method == "parts.note").expect("a note");
    shell::engine_says(s, &EngineMsg::Response { id: note as u64 + 1, result });
}

#[cfg(test)]
mod tests {
    use super::{box_of, edit_of, meant, stored};
    use crate::engine::EngineMsg;
    use crate::engine::path::FullPath;
    use crate::engine::protocol::{EngineError, Event, NativeVoice, OutputEntry, PartEdit, Quality};
    use crate::i18n::{Lang, t, tf};
    use crate::state::{AppState, Screen};
    use crate::ui::history::tests::Data;
    use crate::ui::queue::listen::tests::{app, begin, new};
    use crate::ui::shell::EngineStatus;
    use crate::ui::trash::Kind;
    use crate::ui::{CPU_HEAVY, history, normox, queue, shell, speak, stress};
    use rune::runtime::{Env, Runtime};
    use rune::{Ime, Key, KeyEvent, Mods, PhysicalInput, PhysicalKeyCode, TextEdit};
    use serde_json::{Value, json};
    use std::path::Path;

    fn entry(more: Value) -> OutputEntry {
        let mut entry = json!({ "id": "a", "kind": "speak", "path": "/o/a.wav", "text": "Hello.", "created": 1.0 });
        entry.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
        serde_json::from_value(entry).unwrap()
    }

    pub(super) fn list(s: &mut AppState, more: Value) {
        history::scene_page(s, Kind::Speak, vec![entry(more)], false);
    }

    /// The id, text, `sha256` and `parts` of the one card.
    fn card(s: &AppState) -> (u64, &str, Option<&str>, Option<&str>) {
        let [take] = s.speak.takes.as_slice() else { panic!("{} cards", s.speak.takes.len()) };
        (take.id, &take.text, take.sha256.as_deref(), take.parts.as_deref())
    }

    const OLDER: &str =
        "Mimvox did not record the parts of this result. Make the text again on this computer to open them.";
    const UNKNOWN: &str = "Mimvox has no record of how this file was made.";
    const PERSONAL: &str = "Made in Personal mode, so the license does not cover it.";

    pub(super) fn window(s: AppState) -> Runtime<AppState> {
        crate::i18n::set_for_thread(Lang::En);
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1320.0, 820.0), Env::new(true, 1.0), text);
        rt.frame(0.1);
        rt
    }

    /// What a screen reader has under `key`.
    pub(super) fn node(rt: &Runtime<AppState>, key: &str) -> Option<Value> {
        let mut nodes = vec![rt.accessibility_json()];
        while let Some(node) = nodes.pop() {
            if node["key"] == key {
                return Some(node);
            }
            nodes.extend(node["children"].as_array().into_iter().flatten().cloned());
        }
        None
    }

    fn grayed_out(rt: &Runtime<AppState>, key: &str) -> bool {
        let button = node(rt, key).expect("a Parts button");
        assert_eq!((&button["role"], &button["name"]), (&json!("button"), &json!("Parts")));
        button["states"].as_array().is_some_and(|states| states.contains(&json!("disabled")))
    }

    pub(super) fn text_of(rt: &Runtime<AppState>, key: &str) -> Option<String> {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).and_then(|e| e.text)
    }

    /// Speak with one card, of a result that the engine lists like this.
    fn speak(more: Value) -> AppState {
        let mut s = app();
        s.screen = Screen::Speak;
        list(&mut s, more);
        s
    }

    #[test]
    fn the_parts_button_is_on_for_a_result_that_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = window(speak(json!({ "sha256": "a1", "parts": "ok" })));
        assert_eq!((grayed_out(&rt, "parts1"), text_of(&rt, "parts-why1")), (false, None));
    }

    #[test]
    fn the_parts_button_is_grayed_out_with_the_reason_beside_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (more, why) in [
            (json!({ "parts": "old_record" }), OLDER),
            (json!({ "parts": "no_record" }), UNKNOWN),
            (json!({ "parts": "personal_file" }), PERSONAL),
            (json!({ "parts": "personal_takes" }), "Save or delete its new takes in Personal mode first."),
            (json!({}), UNKNOWN),
        ] {
            let rt = window(speak(more));
            assert_eq!((grayed_out(&rt, "parts1"), text_of(&rt, "parts-why1").as_deref()), (true, Some(why)));
        }
    }

    /// The engine makes `/o/a.wav`.
    fn making() -> AppState {
        let mut s = app();
        queue::add(&mut s, new("Hello."));
        begin(&mut s, "job-1");
        s
    }

    fn is_made(s: &mut AppState) {
        let data = json!({ "path": "/o/a.wav", "duration_s": 1.0, "sha256": "a1", "parts": "ok" });
        let done = Event { event: "tts.done".into(), job: Some("job-1".into()), data };
        shell::engine_says(s, &EngineMsg::Event(done));
    }

    /// One card, of a result that the engine has just made.
    fn just_made() -> AppState {
        let mut s = making();
        is_made(&mut s);
        s
    }

    /// The id of the request.
    fn ask_for_the_results(s: &mut AppState) -> u64 {
        history::show_older(s, Kind::Speak);
        s.shell.asked.as_ref().unwrap().len() as u64
    }

    /// The engine writes the record of a result after its file, and a page can come from between the two.
    fn page_without_the_record(s: &mut AppState, id: u64) {
        let file = entry(json!({ "legacy": true, "name": "a.wav", "parts": "no_record" }));
        shell::engine_says(s, &EngineMsg::Response { id, result: Ok(json!({ "results": [file] })) });
    }

    #[test]
    fn a_result_just_made_tells_its_card_whether_it_opens() {
        assert_eq!(card(&just_made()), (1, "Hello.", Some("a1"), Some("ok")));
    }

    #[test]
    fn a_listed_result_tells_its_new_card_whether_it_opens() {
        let mut s = app();
        list(&mut s, json!({ "parts": "old_record" }));
        assert_eq!(card(&s), (1, "Hello.", None, Some("old_record")));
    }

    #[test]
    fn a_listed_result_tells_the_card_that_is_shown_already_whether_it_opens() {
        let mut s = app();
        list(&mut s, json!({ "sha256": "a1", "parts": "no_record" }));
        list(&mut s, json!({ "sha256": "a1", "parts": "ok" }));
        assert_eq!(card(&s), (1, "Hello.", Some("a1"), Some("ok")));
    }

    #[test]
    fn a_listed_result_tells_a_card_that_did_not_know_which_result_it_is() {
        let mut s = app();
        list(&mut s, json!({}));
        list(&mut s, json!({ "sha256": "a1", "parts": "ok" }));
        let (_, text, sha256, parts) = card(&s);
        assert_eq!((text, sha256, parts), ("Hello.", Some("a1"), Some("ok")));
    }

    #[test]
    fn another_result_under_the_name_of_a_card_takes_its_place() {
        let mut s = app();
        list(&mut s, json!({ "sha256": "a1", "parts": "ok" }));
        list(&mut s, json!({ "sha256": "b2", "parts": "ok", "text": "Bye." }));
        assert_eq!(card(&s), (2, "Bye.", Some("b2"), Some("ok")));
    }

    #[test]
    fn a_page_from_before_the_end_of_a_result_leaves_its_card() {
        let mut s = making();
        let page = ask_for_the_results(&mut s);
        is_made(&mut s);
        page_without_the_record(&mut s, page);
        assert_eq!(card(&s), (1, "Hello.", Some("a1"), Some("ok")));
    }

    #[test]
    fn a_result_whose_file_was_listed_before_its_end_has_one_card() {
        let mut s = making();
        let page = ask_for_the_results(&mut s);
        page_without_the_record(&mut s, page);
        is_made(&mut s);
        assert_eq!(card(&s), (2, "Hello.", Some("a1"), Some("ok")));
    }

    #[test]
    fn a_result_that_lost_its_record_since_it_was_made_shows_it_after_the_next_refresh() {
        let mut s = making();
        let page = ask_for_the_results(&mut s);
        is_made(&mut s);
        page_without_the_record(&mut s, page);
        let page = ask_for_the_results(&mut s);
        page_without_the_record(&mut s, page);
        assert_eq!(card(&s), (2, "a.wav", None, Some("no_record")));
    }

    /// What an answer or an event of `parts.*` says of a result: so many new takes, and the number of this count.
    pub(super) fn told(sha256: &str, takes: u32, counted: u64) -> Value {
        json!({ "path": "/o/a.wav", "sha256": sha256, "parts": "ok", "takes": takes, "counted": counted })
    }

    fn a_part_is_made(s: &mut AppState, sha256: &str, takes: u32, counted: u64) {
        let mut data = told(sha256, takes, counted);
        data.as_object_mut().unwrap().extend(json!({ "id": "x", "part": 1, "take": 2 }).as_object().unwrap().clone());
        let event = Event { event: "parts.made".into(), job: Some("job-9".into()), data };
        shell::engine_says(s, &EngineMsg::Event(event));
    }

    fn new_takes(s: &AppState) -> Vec<u32> {
        s.speak.takes.iter().map(|take| take.takes).collect()
    }

    #[test]
    fn a_card_says_how_many_parts_have_new_takes_while_they_are_closed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let says = |takes: u32| {
            let rt = window(speak(json!({ "sha256": "a1", "parts": "ok", "takes": takes })));
            text_of(&rt, "parts-new1")
        };
        let three = "New takes in 3 parts, not saved";
        assert_eq!([0, 1, 3].map(says), [None, Some("New takes in 1 part, not saved".into()), Some(three.into())]);
        let mut rt = three_parts();
        a_part_is_made(&mut rt.state, "a1", 1, 1);
        redraw(&mut rt);
        assert_eq!(text_of(&rt, "parts-new1"), None);
        click(&mut rt, "parts-back");
        assert!(text_of(&rt, "parts-new1").is_some());
    }

    #[test]
    fn every_answer_and_event_of_parts_tells_the_card_how_many_have_new_takes() {
        let mut rt = ready();
        a_part_is_made(&mut rt.state, "a1", 2, 1);
        assert_eq!(new_takes(&rt.state), [2]);
        a_part_is_made(&mut rt.state, "b2", 5, 2);
        assert_eq!(new_takes(&rt.state), [2], "another result has the name by now");
        let mut opened = with_parts(3).unwrap();
        opened.as_object_mut().unwrap().extend(told("a1", 1, 3).as_object().unwrap().clone());
        for (id, answer, takes) in [(1, opened, 1), (2, told("a1", 3, 4), 3)] {
            shell::engine_says(&mut rt.state, &EngineMsg::Response { id, result: Ok(answer) });
            assert_eq!(new_takes(&rt.state), [takes]);
        }
    }

    /// The engine can read the takes for an answer, make a part, and send the answer after the event.
    #[test]
    fn parts_that_were_read_before_a_part_was_made_do_not_take_the_number_of_their_card_back() {
        let opened = || {
            let mut opened = with_parts(3).unwrap();
            opened.as_object_mut().unwrap().extend(told("a1", 0, 1).as_object().unwrap().clone());
            Ok(opened)
        };
        for another_is_asked_for in [false, true] {
            let mut rt = ready_with_two();
            click(&mut rt, "parts1");
            if another_is_asked_for {
                click(&mut rt, "parts2");
            }
            let page = ask_for_the_results(&mut rt.state);
            a_part_is_made(&mut rt.state, "a1", 1, 2);
            answer(&mut rt, 1, opened());
            assert_eq!(new_takes(&rt.state), [1, 0], "another is asked for: {another_is_asked_for}");
            let listed = entry(json!({ "sha256": "a1", "parts": "ok", "takes": 0 }));
            answer(&mut rt, page, Ok(json!({ "results": [listed] })));
            assert_eq!(new_takes(&rt.state), [1, 0], "a page after it: {another_is_asked_for}");
        }
    }

    /// The engine can delete a take after it counted for the end of a job, and answer before it tells of the end.
    #[test]
    fn a_card_keeps_the_newest_count_in_whatever_order_they_come() {
        let first = told("a1", 2, 1);
        let end = told("a1", 2, 2);
        let deletion = told("a1", 1, 3);
        for order in [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]] {
            for answered in 0..3 {
                let mut rt = ready();
                for count in order {
                    let data = [&first, &end, &deletion][count].clone();
                    let msg = if count == answered {
                        EngineMsg::Response { id: 1, result: Ok(data) }
                    } else {
                        EngineMsg::Event(Event { event: "parts.done".into(), job: Some("job-9".into()), data })
                    };
                    shell::engine_says(&mut rt.state, &msg);
                }
                assert_eq!(new_takes(&rt.state), [1], "{order:?}, {answered} is an answer");
            }
        }
    }

    /// It counts from 1 again.
    #[test]
    fn what_the_next_engine_answers_tells_a_card_its_number() {
        let mut rt = ready();
        click(&mut rt, "parts1");
        a_part_is_made(&mut rt.state, "a1", 2, 9);
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        shell::engine_says(&mut rt.state, &EngineMsg::Response { id: 1, result: Ok(told("a1", 1, 1)) });
        assert_eq!(new_takes(&rt.state), [1]);
    }

    #[test]
    fn a_page_tells_new_cards_and_those_that_are_shown_how_many_parts_have_new_takes() {
        let mut s = app();
        for takes in [1, 2] {
            list(&mut s, json!({ "sha256": "a1", "parts": "ok", "takes": takes }));
            assert_eq!(new_takes(&s), [takes]);
        }
    }

    #[test]
    fn a_page_that_was_asked_for_before_a_part_was_made_does_not_take_its_number_back() {
        let entry = |takes: u32| entry(json!({ "sha256": "a1", "parts": "ok", "takes": takes }));
        for shown in [true, false] {
            let mut s = app();
            if shown {
                list(&mut s, json!({ "sha256": "a1", "parts": "ok" }));
            }
            for (made, listed, takes) in [(Some(1), 0, 1), (None, 0, 0)] {
                let id = ask_for_the_results(&mut s);
                if let Some(made) = made {
                    a_part_is_made(&mut s, "a1", made, 1);
                }
                let page = json!({ "results": [entry(listed)] });
                shell::engine_says(&mut s, &EngineMsg::Response { id, result: Ok(page) });
                assert_eq!(new_takes(&s), [takes], "shown before: {shown}, made: {made:?}");
            }
        }
    }

    /// The user deletes a take of the second part, and the engine has not answered yet. The id of the request.
    fn deleting_a_take() -> (Runtime<AppState>, u64) {
        let mut rt = with_takes_of_the_second(Some(3));
        for key in ["part-open2", "part-take-delete2-2", "part-take-yes2-2"] {
            click(&mut rt, key);
        }
        rest(&mut rt, 0.0);
        let id = last_id(&rt);
        (rt, id)
    }

    #[test]
    fn a_page_that_was_asked_for_before_a_take_was_deleted_does_not_bring_its_number_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, deletion) = deleting_a_take();
        let page = ask_for_the_results(&mut rt.state);
        answer(&mut rt, deletion, Ok(told("a1", 0, 1)));
        let listed = entry(json!({ "sha256": "a1", "parts": "ok", "takes": 1 }));
        answer(&mut rt, page, Ok(json!({ "results": [listed] })));
        assert_eq!(new_takes(&rt.state), [0]);
    }

    #[test]
    fn an_older_count_does_not_make_a_page_that_was_asked_for_since_count_as_older() {
        let mut s = app();
        list(&mut s, json!({ "sha256": "a1", "parts": "ok" }));
        a_part_is_made(&mut s, "a1", 1, 2);
        let page = ask_for_the_results(&mut s);
        a_part_is_made(&mut s, "a1", 0, 1);
        let listed = entry(json!({ "sha256": "a1", "parts": "ok", "takes": 2 }));
        shell::engine_says(&mut s, &EngineMsg::Response { id: page, result: Ok(json!({ "results": [listed] })) });
        assert_eq!(new_takes(&s), [2]);
    }

    /// Speak with one result that opens, and an engine whose requests are kept.
    pub(super) fn ready() -> Runtime<AppState> {
        let mut s = speak(json!({ "sha256": "a1", "parts": "ok" }));
        s.shell.asked = Some(Vec::new());
        window(s)
    }

    /// The same with a second card, whose Parts button is `parts2`.
    pub(super) fn ready_with_two() -> Runtime<AppState> {
        let mut rt = ready();
        let other = json!({ "id": "b", "path": "/o/b.wav", "sha256": "b2", "parts": "ok", "created": 0.5 });
        list(&mut rt.state, other);
        redraw(&mut rt);
        rt
    }

    pub(super) fn redraw(rt: &mut Runtime<AppState>) {
        rt.invalidate();
        rt.frame(0.1);
    }

    pub(super) fn click(rt: &mut Runtime<AppState>, key: &str) {
        rt.click(key);
        redraw(rt);
    }

    pub(super) fn press_in_one_frame(rt: &mut Runtime<AppState>, keys: [&str; 2]) {
        for place in places(rt, keys) {
            press_at(rt, place);
        }
        redraw(rt);
    }

    pub(super) fn places<const N: usize>(rt: &mut Runtime<AppState>, keys: [&str; N]) -> [(f32, f32); N] {
        rt.settle_all();
        redraw(rt);
        keys.map(|key| rt.find(key).unwrap_or_else(|| panic!("no {key}")))
    }

    /// Without a new frame before it.
    pub(super) fn press_at(rt: &mut Runtime<AppState>, (x, y): (f32, f32)) {
        rt.pointer_move(x, y);
        rt.pointer_down(x, y);
        rt.pointer_up(x, y);
    }

    pub(super) fn type_key(rt: &mut Runtime<AppState>, key: Key) {
        let press = KeyEvent { key, mods: Mods::default() };
        rt.key(press.clone());
        redraw(rt);
        rt.key_up(press);
    }

    /// The user presses Tab until this element has the focus.
    pub(super) fn tab_to(rt: &mut Runtime<AppState>, key: &str) {
        for _ in 0..200 {
            if focused(rt) == [key] {
                return;
            }
            type_key(rt, Key::Tab);
        }
        panic!("200 times Tab do not reach {key}, the last focus is on {:?}", focused(rt));
    }

    /// Parts that open tell their new takes as the engine does, whose first count is 1, unless the test tells them.
    pub(super) fn answer(rt: &mut Runtime<AppState>, id: u64, mut result: Result<Value, EngineError>) {
        if let Some(opened) = result.as_mut().ok().filter(|answer| answer.get("record").is_some()) {
            let state = opened["state"].as_array().into_iter().flatten();
            let takes = state.filter(|part| part["takes"].as_array().is_some_and(|takes| !takes.is_empty())).count();
            for (name, said) in [("parts", json!("ok")), ("takes", json!(takes)), ("counted", json!(0))] {
                opened.as_object_mut().unwrap().entry(name).or_insert(said);
            }
        }
        shell::engine_says(&mut rt.state, &EngineMsg::Response { id, result });
        redraw(rt);
    }

    pub(super) fn with_parts(count: usize) -> Result<Value, EngineError> {
        with_segments(json!(vec![json!({ "original": "Hello." }); count]))
    }

    /// The answer for another result than the first, with two parts.
    pub(super) fn with_parts_of(path: &str, sha256: &str) -> Result<Value, EngineError> {
        let mut answer = with_parts(2)?;
        (answer["path"], answer["sha256"]) = (json!(path), json!(sha256));
        Ok(answer)
    }

    /// How many parts the view shows, and whether the text box is there.
    pub(super) fn shown(rt: &Runtime<AppState>) -> (usize, bool) {
        let number = |key: &str| key.strip_prefix("part").and_then(|n| n.parse::<usize>().ok());
        let rows = rt.elements().iter().filter(|e| e.key.as_deref().and_then(number).is_some()).count();
        (rows, node(rt, "speak-text").is_some())
    }

    pub(super) fn toasts(rt: &Runtime<AppState>) -> Vec<&str> {
        rt.state.shell.toasts.iter().map(|t| t.text.as_str()).collect()
    }

    #[test]
    fn the_parts_of_the_pressed_result_take_the_place_of_the_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        assert_eq!(shown(&rt), (0, true));
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (3, false));
    }

    /// A card of this session comes from `tts.done`, one from before a restart of the app from `outputs.list`.
    #[test]
    fn the_request_names_the_result_by_the_sha256_of_its_card() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let listed = speak(json!({ "sha256": "a1", "parts": "ok" }));
        for mut s in [just_made(), listed] {
            s.screen = Screen::Speak;
            s.shell.asked = Some(Vec::new());
            let mut rt = window(s);
            click(&mut rt, "parts1");
            let request = ("parts.open".to_owned(), json!({ "path": "/o/a.wav", "sha256": "a1" }));
            assert_eq!(rt.state.shell.asked, Some(vec![request]));
        }
    }

    #[test]
    fn the_text_comes_back_from_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        let back = node(&rt, "parts-back").expect("a way back");
        assert_eq!((&back["role"], &back["name"]), (&json!("button"), &json!("Back to the text")));
        click(&mut rt, "parts-back");
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn a_line_under_the_title_says_what_the_parts_are_for() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = three_parts();
        let all = rt.elements();
        let of = |text: &str| {
            all.iter().find(|e| e.text.as_deref() == Some(text)).unwrap_or_else(|| panic!("no {text}")).rect
        };
        let title = of("Parts of this result");
        let line = of("Select what sounds wrong and make it again. New takes stay here until you save.");
        assert!(line[0] == title[0] && line[1] >= title[1] + title[3], "{title:?}, {line:?}");
    }

    pub(super) fn with_segments(segments: Value) -> Result<Value, EngineError> {
        let record = json!({ "language": "en", "settings": { "model": "omnivoice" }, "segments": segments });
        Ok(json!({ "path": "/o/a.wav", "sha256": "a1", "record": record }))
    }

    /// The view with these parts.
    pub(super) fn opened(segments: Value) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_segments(segments));
        rt
    }

    /// The texts of a row from left to right, each with its place.
    fn row(rt: &Runtime<AppState>, key: &str) -> Vec<(String, [f32; 4])> {
        let inside = format!("/{key}/");
        let all = rt.elements().into_iter().filter(|e| e.path.contains(&inside));
        let mut texts: Vec<_> = all.filter_map(|e| e.text.map(|text| (text, e.rect))).collect();
        texts.sort_by(|a, b| a.1[0].total_cmp(&b.1[0]));
        texts
    }

    fn words(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
        row(rt, key).into_iter().map(|(text, _)| text).collect()
    }

    #[test]
    fn a_row_shows_the_number_the_text_and_the_length_of_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened(json!([
            { "original": "Hello.", "start": 0.0, "end": 2.1 },
            { "original": "Good morning!", "text": "good morning", "start": 2.5, "end": 73.4 },
        ]));
        assert_eq!(words(&rt, "part1"), ["1", "Hello.", "0:02"]);
        assert_eq!(words(&rt, "part2"), ["2", "Good morning!", "1:11"]);
    }

    #[test]
    fn the_parts_of_a_record_with_a_damaged_length_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened(json!([{ "original": "Hello.", "start": "x", "end": null }]));
        assert_eq!(words(&rt, "part1"), ["1", "Hello.", "0:00"]);
    }

    #[test]
    fn a_text_with_line_breaks_stays_on_one_line() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened(json!([{ "original": "Dear Ann,\n\nhello." }]));
        assert_eq!(words(&rt, "part1")[1], "Dear Ann, hello.");
    }

    #[test]
    fn the_numbers_end_and_the_texts_begin_at_one_place_in_every_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        let places = |rt: &Runtime<AppState>, key: &str| {
            let texts = row(rt, key);
            let ([number_x, _, number_w, _], [text_x, ..]) = (texts[0].1, texts[1].1);
            [number_x + number_w, text_x].map(f32::round)
        };
        let first = places(&rt, "part1");
        wheel_to_the_end(&mut rt);
        assert_eq!(places(&rt, "part1000"), first);
    }

    /// The parts that a screen reader hears as open.
    pub(super) fn open_parts(rt: &Runtime<AppState>) -> Vec<usize> {
        let said = |number: &usize| {
            let button = node(rt, &format!("part-open{number}")).expect("a button in each row");
            let has = |state: &str| button["states"].as_array().unwrap().contains(&json!(state));
            assert_ne!(has("expanded"), has("collapsed"));
            has("expanded")
        };
        (1..=shown(rt).0).filter(said).collect()
    }

    #[test]
    fn a_row_has_a_button_that_is_named_after_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened(json!([{ "original": "Hello." }, { "original": "\n\nWrite {n}\nhere." }]));
        let names = ["part-open1", "part-open2"].map(|key| {
            let button = node(&rt, key).unwrap_or_else(|| panic!("no {key}"));
            assert_eq!(button["role"], "button");
            button["name"].as_str().unwrap().to_owned()
        });
        assert_eq!(names, ["Part 1: Hello.", "Part 2: Write {n} here."]);
    }

    #[test]
    fn a_press_opens_a_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
        click(&mut rt, "part-open2");
        assert_eq!(open_parts(&rt), [2]);
    }

    #[test]
    fn a_part_closes_as_another_one_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-open1");
        click(&mut rt, "part-open2");
        assert_eq!(open_parts(&rt), [2]);
    }

    #[test]
    fn a_press_on_the_open_part_closes_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }]));
        click(&mut rt, "part-open1");
        click(&mut rt, "part-open1");
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
    }

    /// The rows with a text box.
    fn text_boxes(rt: &Runtime<AppState>) -> Vec<usize> {
        let boxes = rt.elements().into_iter().filter(|e| e.key.as_deref() == Some("part-text"));
        boxes.map(|e| e.path.split('/').find_map(|key| key.strip_prefix("part")?.parse().ok()).unwrap()).collect()
    }

    #[test]
    fn only_the_open_part_has_a_text_box() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        assert_eq!(text_boxes(&rt), Vec::<usize>::new());
        click(&mut rt, "part-open2");
        assert_eq!(text_boxes(&rt), [2]);
        let field = node(&rt, "part-text").unwrap();
        assert_eq!((&field["role"], &field["name"]), (&json!("multiline-text-input"), &json!("Text of part 2")));
    }

    #[test]
    fn the_text_box_holds_the_text_of_its_part_without_the_white_space_around_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "\n\nDear Ann,\n\nbye. " }]));
        for (button, text) in [("part-open1", "Hello."), ("part-open2", "Dear Ann,\n\nbye.")] {
            click(&mut rt, button);
            assert_eq!(text_of(&rt, "part-text").as_deref(), Some(text));
        }
    }

    #[test]
    fn the_parts_of_another_result_come_with_no_part_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        for (id, result) in [(1, "parts1"), (2, "parts2")] {
            click(&mut rt, result);
            answer(&mut rt, id, with_parts(3));
            assert_eq!(open_parts(&rt), Vec::<usize>::new());
            click(&mut rt, "part-open2");
        }
    }

    /// The user clicks into the open part and types this in the place of its text.
    pub(super) fn write(rt: &mut Runtime<AppState>, text: &str) {
        click(rt, "part-text");
        rt.key(KeyEvent { key: Key::Command('a'), mods: Mods { cmd: true, ..Mods::default() } });
        redraw(rt);
        type_key(rt, if text.is_empty() { Key::Backspace } else { Key::Text(text.into()) });
    }

    #[test]
    fn a_text_typed_in_a_part_is_there_again_when_its_row_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-open1");
        write(&mut rt, "Good day.");
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some("Good day."));
        click(&mut rt, "part-open2");
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some("Bye."));
        click(&mut rt, "part-open1");
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some("Good day."));
    }

    /// The app goes on for this many seconds without a key.
    pub(super) fn rest(rt: &mut Runtime<AppState>, seconds: f64) {
        for passed in [0.0, seconds] {
            rt.state.shell.now += passed;
            shell::settle(&mut rt.state, &mut rune::Tx::default());
        }
        redraw(rt);
    }

    /// The part and the edit of every `parts.note` that the engine was sent, in their order.
    fn notes(rt: &Runtime<AppState>) -> Vec<(u64, Value)> {
        let asked = rt.state.shell.asked.iter().flatten();
        let notes = asked.filter(|(method, _)| method == "parts.note");
        notes.map(|(_, note)| (note["part"].as_u64().unwrap(), note.get("edit").expect("an edit").clone())).collect()
    }

    #[test]
    fn an_edit_goes_to_the_engine_a_second_after_the_last_key() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-open2");
        write(&mut rt, "Good");
        rest(&mut rt, 0.9);
        type_key(&mut rt, Key::Text(" day.".into()));
        rest(&mut rt, 0.9);
        assert_eq!(notes(&rt), []);
        rest(&mut rt, 0.1);
        let note = json!({ "path": "/o/a.wav", "sha256": "a1", "part": 2, "edit": { "text": "Good day." } });
        assert_eq!(rt.state.shell.asked.unwrap().last(), Some(&("parts.note".to_owned(), note)));
    }

    #[test]
    fn a_text_that_was_not_changed_is_no_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "\n\nDear Ann,\n\nbye. " }]));
        for typed in [None, Some(" Dear Ann,\n\nbye.\n"), Some("\u{1c}Dear Ann,\n\nbye.\u{1f}"), Some("")] {
            click(&mut rt, "part-open1");
            if let Some(typed) = typed {
                write(&mut rt, typed);
            }
            rest(&mut rt, 1.0);
            click(&mut rt, "part-open1");
            assert_eq!(notes(&rt), [], "{typed:?}");
        }
    }

    #[test]
    fn an_edit_goes_to_the_engine_without_the_white_space_around_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }]));
        click(&mut rt, "part-open1");
        write(&mut rt, "\u{1f} \u{2003}Good\u{a0}day. \n\u{1c}");
        rest(&mut rt, 1.0);
        assert_eq!(notes(&rt), [(1, json!({ "text": "Good\u{a0}day." }))]);
    }

    #[test]
    fn an_edit_that_is_taken_back_is_taken_back_in_the_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for back in ["Hello.", "", " \u{1d}"] {
            let mut rt = opened(json!([{ "original": "Hello." }]));
            click(&mut rt, "part-open1");
            write(&mut rt, "Good day.");
            rest(&mut rt, 1.0);
            store(&mut rt);
            write(&mut rt, back);
            rest(&mut rt, 1.0);
            assert_eq!(notes(&rt), [(1, json!({ "text": "Good day." })), (1, json!(null))], "{back:?}");
        }
    }

    /// The user opens a part, types this and rests.
    fn edit(rt: &mut Runtime<AppState>, part: usize, text: &str) {
        if open_parts(rt) != [part] {
            click(rt, &format!("part-open{part}"));
        }
        write(rt, text);
        rest(rt, 1.0);
    }

    /// The id of the request that the engine was sent last.
    pub(super) fn last_id(rt: &Runtime<AppState>) -> u64 {
        rt.state.shell.asked.as_ref().unwrap().len() as u64
    }

    /// The engine answers the request that it was sent last.
    fn answer_last(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        let id = last_id(rt);
        answer(rt, id, result);
        rest(rt, 0.0);
    }

    /// The engine has stored the change that it was sent last.
    fn store(rt: &mut Runtime<AppState>) {
        answer_last(rt, Ok(json!({ "path": "/o/a.wav", "sha256": "a1", "parts": "ok" })));
    }

    pub(super) fn refusal(code: &str, reason: Option<&str>) -> Result<Value, EngineError> {
        Err(EngineError { reason: reason.map(str::to_owned), ..EngineError::new(code, "Why.") })
    }

    /// The parts and the texts of [`notes`].
    fn sent(rt: &Runtime<AppState>) -> Vec<(u64, String)> {
        let text = |edit: Value| edit["text"].as_str().unwrap_or("none").to_owned();
        notes(rt).into_iter().map(|(part, edit)| (part, text(edit))).collect()
    }

    fn of(sent: &[(u64, &str)]) -> Vec<(u64, String)> {
        sent.iter().map(|(part, text)| (*part, (*text).to_owned())).collect()
    }

    pub(super) fn three_parts() -> Runtime<AppState> {
        opened(json!([{ "original": "One." }, { "original": "Two." }, { "original": "Three." }]))
    }

    #[test]
    fn a_change_waits_until_the_engine_has_answered_the_one_before_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        edit(&mut rt, 3, "Tres.");
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
        store(&mut rt);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (1, "Uno.")]));
        store(&mut rt);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (1, "Uno."), (3, "Tres.")]));
    }

    #[test]
    fn of_the_edits_of_a_part_that_wait_only_the_newest_goes_to_the_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for text in ["Dos.", "Deux.", "Zwei."] {
            edit(&mut rt, 2, text);
        }
        store(&mut rt);
        store(&mut rt);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Zwei.")]));
    }

    #[test]
    fn the_changes_of_a_result_do_not_wait_for_those_of_another() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(2));
        edit(&mut rt, 1, "Uno.");
        click(&mut rt, "parts2");
        answer_last(&mut rt, with_parts_of("/o/b.wav", "b2"));
        edit(&mut rt, 2, "Dos.");
        assert_eq!(sent(&rt), of(&[(1, "Uno."), (2, "Dos.")]));
        assert_eq!(rt.state.shell.asked.unwrap().last().unwrap().1["path"], "/o/b.wav");
    }

    #[test]
    fn a_change_that_the_engine_cannot_store_now_goes_to_it_again_ten_seconds_later() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (code, reason) in
            [("bad_request", Some("path.denied")), ("internal", None), ("not_ready", None), ("cancelled", None)]
        {
            let mut rt = three_parts();
            edit(&mut rt, 2, "Dos.");
            edit(&mut rt, 1, "Uno.");
            answer_last(&mut rt, refusal(code, reason));
            rest(&mut rt, 9.9);
            assert_eq!(sent(&rt), of(&[(2, "Dos.")]), "{code}");
            rest(&mut rt, 0.1);
            assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Dos.")]), "{code}");
            store(&mut rt);
            assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Dos."), (1, "Uno.")]), "{code}");
        }
    }

    #[test]
    fn the_app_wakes_when_a_refused_change_is_due() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        answer_last(&mut rt, refusal("internal", None));
        assert_eq!(super::settle(&mut rt.state).1, Some(rt.state.shell.now + 10.0));
    }

    /// The engine cannot store the change that it was sent last. What the app says then.
    fn refuse(rt: &mut Runtime<AppState>) -> Vec<String> {
        rt.state.shell.toasts.clear();
        answer_last(rt, refusal("bad_request", Some("path.disk_full")));
        toasts(rt).into_iter().map(str::to_owned).collect()
    }

    const NOT_SAVED: &str = "Your change to a part is not saved yet, and Mimvox keeps trying. Why.";

    #[test]
    fn the_app_says_once_why_changes_cannot_be_stored() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        assert_eq!(refuse(&mut rt), [NOT_SAVED]);
        for _ in 0..2 {
            rest(&mut rt, 10.0);
            assert_eq!(refuse(&mut rt), [""; 0]);
        }
        assert_eq!(sent(&rt), of(&[(2, "Dos."); 3]));
    }

    #[test]
    fn the_app_says_why_again_after_a_change_was_stored() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        assert_eq!(refuse(&mut rt), [NOT_SAVED]);
        rest(&mut rt, 10.0);
        store(&mut rt);
        edit(&mut rt, 1, "Uno.");
        assert_eq!(refuse(&mut rt), [NOT_SAVED]);
    }

    #[test]
    fn the_app_does_not_say_why_again_for_a_change_of_another_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(2));
        edit(&mut rt, 1, "Uno.");
        assert_eq!(refuse(&mut rt), [NOT_SAVED]);
        click(&mut rt, "parts2");
        answer_last(&mut rt, with_parts_of("/o/b.wav", "b2"));
        edit(&mut rt, 2, "Dos.");
        assert_eq!(refuse(&mut rt), [""; 0]);
        assert_eq!(sent(&rt), of(&[(1, "Uno."), (2, "Dos.")]));
    }

    #[test]
    fn a_change_that_is_dropped_is_not_taken_for_a_stored_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        assert_eq!(refuse(&mut rt), [NOT_SAVED]);
        rest(&mut rt, 10.0);
        answer_last(&mut rt, refusal("bad_request", None));
        assert_eq!(refuse(&mut rt), [""; 0]);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Dos."), (1, "Uno.")]));
    }

    #[test]
    fn a_change_that_the_engine_does_not_take_is_dropped() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        answer_last(&mut rt, refusal("bad_request", None));
        store(&mut rt);
        rest(&mut rt, 60.0);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (1, "Uno.")]));
    }

    #[test]
    fn the_changes_of_a_result_that_is_gone_go_with_its_card() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        answer_last(&mut rt, refusal("not_found", Some("result_gone")));
        rest(&mut rt, 60.0);
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
        assert_eq!((rt.state.speak.takes.len(), shown(&rt)), (0, (0, true)));
    }

    #[test]
    fn the_parts_of_a_result_without_a_card_close_when_it_is_gone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        rt.state.speak.takes.clear();
        answer_last(&mut rt, refusal("not_found", Some("result_gone")));
        let says = "The result was deleted, so its parts are gone too.";
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![says]));
    }

    #[test]
    fn a_change_for_a_result_that_is_gone_and_shows_nowhere_is_dropped_in_silence() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        click(&mut rt, "parts-back");
        rt.state.speak.takes.clear();
        answer_last(&mut rt, refusal("not_found", Some("result_gone")));
        assert_eq!(toasts(&rt), Vec::<&str>::new());
    }

    #[test]
    fn the_changes_of_a_result_that_is_another_one_now_are_dropped() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        answer_last(&mut rt, refusal("bad_request", Some("result_changed")));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec!["The parts were closed. Why."]));
        rest(&mut rt, 60.0);
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
    }

    #[test]
    fn the_app_says_why_changes_were_dropped_whose_parts_are_closed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        click(&mut rt, "parts-back");
        answer_last(&mut rt, refusal("bad_request", Some("result_changed")));
        assert_eq!(toasts(&rt), ["Why."]);
    }

    #[test]
    fn a_new_engine_gets_the_changes_without_an_answer_again_in_their_order() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        shell::restart_engine(&mut rt.state);
        edit(&mut rt, 3, "Tres.");
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
        rt.state.shell.asked = Some(Vec::new());
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        rest(&mut rt, 0.0);
        for _ in 0..3 {
            let note = |(method, _): &(String, Value)| method == "parts.note";
            let id = rt.state.shell.asked.as_ref().unwrap().iter().rposition(note).unwrap() as u64 + 1;
            answer(&mut rt, id, Ok(json!({})));
            rest(&mut rt, 0.0);
        }
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (1, "Uno."), (3, "Tres.")]));
    }

    /// An edit does not wait for its second when the user goes on from its part.
    #[test]
    fn the_edit_of_a_part_that_closes_goes_to_the_engine_at_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Leave = fn(&mut Runtime<AppState>);
        let ways: [(&str, Leave); 5] = [
            ("its row is pressed", |rt| click(rt, "part-open1")),
            ("another part is opened", |rt| click(rt, "part-open2")),
            ("the user goes back", |rt| click(rt, "parts-back")),
            ("another result is pressed", |rt| click(rt, "parts2")),
            ("a text is opened in Speak", |rt| speak::take_text(&mut rt.state, "Hi.")),
        ];
        for (what, leave) in ways {
            let mut rt = ready_with_two();
            click(&mut rt, "parts1");
            answer(&mut rt, 1, with_parts(2));
            click(&mut rt, "part-open1");
            write(&mut rt, "Uno.");
            assert_eq!(sent(&rt), of(&[]));
            leave(&mut rt);
            rest(&mut rt, 0.0);
            assert_eq!(sent(&rt), of(&[(1, "Uno.")]), "{what}");
            store(&mut rt);
            rest(&mut rt, 60.0);
            assert_eq!(sent(&rt), of(&[(1, "Uno.")]), "{what}");
        }
    }

    #[test]
    fn an_edit_typed_until_another_result_opens_goes_to_the_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(2));
        click(&mut rt, "part-open1");
        click(&mut rt, "parts2");
        write(&mut rt, "Uno.");
        answer(&mut rt, 2, with_parts_of("/o/b.wav", "b2"));
        rest(&mut rt, 0.0);
        assert_eq!(sent(&rt), of(&[(1, "Uno.")]));
        assert_eq!(rt.state.shell.asked.unwrap().last().unwrap().1["path"], "/o/a.wav");
    }

    #[test]
    fn the_changes_that_wait_go_to_the_engine_after_the_parts_are_closed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        edit(&mut rt, 1, "Uno.");
        click(&mut rt, "parts-back");
        store(&mut rt);
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (1, "Uno.")]));
    }

    #[test]
    fn the_changes_of_a_deleted_result_do_not_go_to_the_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for goes_back in [false, true] {
            let mut rt = three_parts();
            edit(&mut rt, 2, "Dos.");
            edit(&mut rt, 1, "Uno.");
            click(&mut rt, "part-open3");
            write(&mut rt, "Tres.");
            if goes_back {
                click(&mut rt, "parts-back");
            }
            let note = last_id(&rt);
            delete(&mut rt, 1, note + 1);
            answer(&mut rt, note, refusal("not_found", Some("result_gone")));
            rest(&mut rt, 60.0);
            assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
            assert_eq!(toasts(&rt), Vec::<&str>::new());
        }
    }

    /// The note waits in the engine until the files are deleted, and its answer can be the first one.
    #[test]
    fn the_user_does_not_hear_of_a_change_that_comes_too_late_for_a_result_being_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        edit(&mut rt, 2, "Dos.");
        let note = last_id(&rt);
        click(&mut rt, "trash-take1");
        click(&mut rt, "trash-yes-take1");
        answer(&mut rt, note, refusal("not_found", Some("result_gone")));
        answer(&mut rt, note + 1, Ok(json!({})));
        assert_eq!((rt.state.speak.takes.len(), toasts(&rt)), (0, vec![]));
    }

    /// The parts of the result in `data` are open, and the engine could not store an edit of part 2 yet.
    fn unstored(data: &Data) -> Runtime<AppState> {
        let path = data.result();
        let mut s = speak(json!({ "path": path, "sha256": "a1", "parts": "ok" }));
        (s.shell.asked, s.shell.data_dir) = (Some(Vec::new()), data.0.clone());
        let mut rt = window(s);
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts_of(path.to_str().unwrap(), "a1"));
        edit(&mut rt, 2, "Dos.");
        answer_last(&mut rt, refusal("internal", None));
        rt.state.shell.toasts.clear();
        rt
    }

    /// The user presses play on the card of the result.
    fn press_play(rt: &mut Runtime<AppState>) {
        shell::with_files(&mut rt.state, |s| speak::toggle_take(s, 1));
        redraw(rt);
    }

    #[test]
    fn a_result_whose_file_may_only_be_away_keeps_its_parts_after_a_press_on_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (what, lose, why) in Data::lost() {
            let data = Data::new("play-away");
            let mut rt = unstored(&data);
            lose(&data);
            press_play(&mut rt);
            answer_last(&mut rt, Err(why));
            assert_eq!(toasts(&rt), ["The result could not be played. Why."], "{what}");
            assert_eq!((rt.state.speak.takes.len(), shown(&rt)), (1, (2, false)), "{what}");
            assert_eq!(text_of(&rt, "part-text").as_deref(), Some("Dos."), "{what}");
            rest(&mut rt, 10.0);
            assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Dos.")]), "{what}");
        }
    }

    #[test]
    fn a_result_whose_file_is_deleted_goes_with_its_parts_after_a_press_on_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("play-gone");
        let mut rt = unstored(&data);
        data.result().remove_file().unwrap();
        press_play(&mut rt);
        assert_eq!(toasts(&rt), ["The result was deleted, so its parts are gone too."]);
        assert_eq!((rt.state.speak.takes.len(), shown(&rt)), (0, (0, true)));
        rest(&mut rt, 10.0);
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
    }

    /// The user has the result deleted, and the engine has not answered yet. The id of the request.
    pub(super) fn ask_to_delete(rt: &mut Runtime<AppState>, card: u64) -> u64 {
        click(rt, &format!("trash-take{card}"));
        click(rt, &format!("trash-yes-take{card}"));
        last_id(rt)
    }

    #[test]
    fn the_parts_of_a_deleted_result_go_when_a_refresh_took_its_card_away_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("deleted-first");
        let mut rt = unstored(&data);
        let deletion = ask_to_delete(&mut rt, 1);
        data.result().remove_file().unwrap();
        shell::with_files(&mut rt.state, |s| history::scene_page(s, Kind::Speak, Vec::new(), false));
        assert_eq!(rt.state.speak.takes.len(), 0);
        answer(&mut rt, deletion, Ok(json!({})));
        assert_eq!(shown(&rt), (0, true));
        rest(&mut rt, 10.0);
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
    }

    #[test]
    fn another_result_with_the_name_of_a_deleted_one_stays_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let deletion = ask_to_delete(&mut rt, 1);
        list(&mut rt.state, json!({ "sha256": "b2", "parts": "ok" }));
        redraw(&mut rt);
        click(&mut rt, "parts2");
        answer_last(&mut rt, with_parts_of("/o/a.wav", "b2"));
        edit(&mut rt, 1, "Uno.");
        answer_last(&mut rt, refusal("internal", None));
        answer(&mut rt, deletion, Ok(json!({})));
        assert_eq!(shown(&rt), (2, false));
        rest(&mut rt, 10.0);
        assert_eq!(sent(&rt), of(&[(1, "Uno."), (1, "Uno.")]));
    }

    /// The answer of `parts.open` for the first result, "One. Two. Three.", with these edits.
    pub(super) fn with_state(state: Value) -> Result<Value, EngineError> {
        let segments = json!([{ "original": "One." }, { "original": "Two." }, { "original": "Three." }]);
        let mut answer = with_segments(segments)?;
        answer["state"] = state;
        Ok(answer)
    }

    /// The text in the box of this part.
    fn text_in(rt: &mut Runtime<AppState>, part: usize) -> String {
        click(rt, &format!("part-open{part}"));
        text_of(rt, "part-text").unwrap()
    }

    #[test]
    fn a_result_opens_with_the_edits_that_the_engine_keeps() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        let pieces = json!([{ "text": "zwei", "was": "2" }, { "text": "." }]);
        answer(&mut rt, 1, with_state(json!([{ "part": 2, "edit": { "text": "2.", "pieces": pieces } }])));
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
        assert_eq!([1, 2, 3].map(|part| text_in(&mut rt, part)), ["One.", "2.", "Three."]);
        rest(&mut rt, 60.0);
        assert_eq!(notes(&rt), []);
        edit(&mut rt, 2, "Two.");
        assert_eq!(notes(&rt), [(2, json!(null))]);
    }

    #[test]
    fn a_text_that_is_as_the_engine_has_it_keeps_its_pieces() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        let edit = json!({ "text": "2.", "pieces": [{ "text": "zwei", "was": "2" }, { "text": "." }] });
        answer(&mut rt, 1, with_state(json!([{ "part": 2, "edit": edit }])));
        click(&mut rt, "part-open2");
        for (at, space) in [(0, " "), (3, "\n")] {
            rt.state.with_text_box(|input| {
                input.edit.set_caret(at);
                input.edit.insert(space);
            });
            rest(&mut rt, 60.0);
        }
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some(" 2.\n"));
        click(&mut rt, "part-open2");
        rest(&mut rt, 0.0);
        assert_eq!(notes(&rt), []);
    }

    /// What the open part is spoken as, where that is not its text.
    pub(super) fn spoken(rt: &Runtime<AppState>) -> Option<String> {
        let input = rt.state.text_box().expect("an open part").input;
        input.normox.spoken(&input.edit.text)
    }

    #[test]
    fn an_edit_that_the_engine_keeps_comes_back_with_its_words() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        let edit = json!({ "text": "2.", "pieces": [{ "text": "zwei", "was": "2" }, { "text": "." }] });
        answer(&mut rt, 1, with_state(json!([{ "part": 2, "edit": edit }])));
        click(&mut rt, "part-open2");
        assert_eq!(spoken(&rt).as_deref(), Some("zwei."));
    }

    /// Three parts, of which the second has two new takes: "Dos.", and "2." that is said as "zwei.".
    pub(super) fn with_takes_of_the_second(chosen: Option<u32>) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let pieces = json!([{ "text": "zwei", "was": "2" }, { "text": "." }]);
        let takes = json!([
            { "take": 2, "text": "Dos.", "licence": null, "played": false },
            { "take": 3, "text": "2.", "pieces": pieces, "licence": null, "played": true },
        ]);
        let mut second = json!({ "part": 2, "takes": takes });
        if let Some(chosen) = chosen {
            second["chosen"] = json!(chosen);
        }
        answer(&mut rt, 1, with_state(json!([second])));
        rt
    }

    #[test]
    fn a_part_has_the_text_of_its_chosen_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (chosen, text) in [(None, "Two."), (Some(2), "Dos."), (Some(3), "2.")] {
            let mut rt = with_takes_of_the_second(chosen);
            assert_eq!(words(&rt, "part2")[1], text, "in its line");
            assert_eq!(text_in(&mut rt, 2), text, "in its text box");
            rest(&mut rt, 60.0);
            assert_eq!((notes(&rt), rt.state.parts.selection.has(2)), (vec![], false), "no change of {text}");
        }
    }

    #[test]
    fn a_part_has_the_words_of_its_chosen_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "part-open2");
        assert_eq!(spoken(&rt).as_deref(), Some("zwei."));
    }

    #[test]
    fn the_text_of_the_result_is_a_change_of_a_part_that_has_another_take_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        edit(&mut rt, 2, "Two.");
        assert_eq!(sent(&rt), of(&[(2, "Two.")]));
        assert!(rt.state.parts.selection.has(2));
    }

    /// Part 2 of three is open, and its text is "Dos." now.
    pub(super) fn second_changed() -> Runtime<AppState> {
        let mut rt = three_parts();
        click(&mut rt, "part-open2");
        write(&mut rt, "Dos.");
        rt
    }

    fn part_text(rt: &Runtime<AppState>) -> String {
        text_of(rt, "part-text").expect("an open part")
    }

    #[test]
    fn undo_redo_and_marks_stand_in_a_line_under_the_text_of_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rt.settle_all();
        redraw(&mut rt);
        let all = rt.elements();
        let [row, text, undo, redo, marks] = ["part2", "part-text", "speak-undo", "speak-redo", "speak-marks"]
            .map(|key| all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect);
        assert!(undo[1] >= text[1] + text[3] && undo[0] + undo[2] <= redo[0], "{text:?}, {undo:?}, {redo:?}");
        assert_eq!(undo[1], redo[1]);
        let middle = |[_, y, _, h]: [f32; 4]| y + h / 2.0;
        assert!(marks[0] >= redo[0] + redo[2] && middle(marks) == middle(redo), "{redo:?}, {marks:?}");
        assert!(redo[1] + redo[3] < row[1] + row[3], "{redo:?}, {row:?}");
    }

    #[test]
    fn undo_takes_a_change_of_a_part_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        click(&mut rt, "speak-undo");
        assert_eq!(part_text(&rt), "Two.");
    }

    #[test]
    fn redo_makes_a_change_of_a_part_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        click(&mut rt, "speak-undo");
        click(&mut rt, "speak-redo");
        assert_eq!(part_text(&rt), "Dos.");
    }

    #[test]
    fn undo_and_redo_are_off_in_a_part_without_a_step() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        click(&mut rt, "part-open2");
        let off = |rt: &Runtime<AppState>| {
            ["speak-undo", "speak-redo"].map(|key| {
                let states = node(rt, key).unwrap_or_else(|| panic!("no {key}"))["states"].clone();
                states.as_array().is_some_and(|states| states.contains(&json!("disabled")))
            })
        };
        let fresh = off(&rt);
        write(&mut rt, "Dos.");
        let changed = off(&rt);
        click(&mut rt, "speak-undo");
        assert_eq!([fresh, changed, off(&rt)], [[true, true], [false, true], [true, false]]);
    }

    #[test]
    fn undo_in_a_part_leaves_the_text_of_speak_as_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        rt.state.speak.text.edit.undo_group(|edit| edit.insert("One. "));
        click(&mut rt, "part-open2");
        write(&mut rt, "Dos.");
        click(&mut rt, "speak-undo");
        assert_eq!(rt.state.speak.text.edit.text, "One. ");
    }

    /// Part 2 of a result made with OmniVoice is open, and Style has a model that whispers.
    fn marks_of_a_part() -> Runtime<AppState> {
        let mut rt = three_parts();
        speak::demo_models(&mut rt.state);
        rt.state.speak.model = "voxcpm".into();
        click(&mut rt, "part-open2");
        rt.settle_all();
        redraw(&mut rt);
        click(&mut rt, "speak-marks");
        rt
    }

    #[test]
    fn a_mark_chosen_under_a_part_goes_into_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = marks_of_a_part();
        rt.state.with_text_box(|input| input.edit.set_caret(0));
        click(&mut rt, "speak-mark-laugh");
        assert_eq!((part_text(&rt), rt.state.speak.text.edit.text.as_str()), ("[laugh] Two.".into(), ""));
    }

    #[test]
    fn the_marks_under_a_part_go_by_the_model_of_its_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = marks_of_a_part();
        let off = ["speak-mark-whisper", "speak-mark-laugh"].map(|key| {
            let states = node(&rt, key).unwrap_or_else(|| panic!("no {key}"))["states"].clone();
            states.as_array().is_some_and(|states| states.contains(&json!("disabled")))
        });
        assert_eq!(off, [true, false]);
    }

    /// The model of a part cannot be changed.
    #[test]
    fn the_menu_of_marks_offers_another_model_in_speak_alone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = marks_of_a_part();
        let warning = |rt: &Runtime<AppState>| words(rt, "speak-marks-styles-unused");
        assert_eq!(warning(&rt), ["OmniVoice does not use these marks."]);
        super::back(&mut rt.state);
        rt.state.speak.model = "omnivoice".into();
        speak::demo_voice(&mut rt.state, true);
        speak::set_language(&mut rt.state, "en");
        click(&mut rt, "speak-marks");
        assert_eq!(warning(&rt), ["OmniVoice does not use these marks — choose VoxCPM2."]);
    }

    #[test]
    fn the_menus_of_marks_begin_where_their_button_under_a_part_does() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = marks_of_a_part();
        let left = |rt: &mut Runtime<AppState>, key: &str| {
            rt.settle_all();
            redraw(rt);
            let all = rt.elements();
            all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect[0].round()
        };
        let button = left(&mut rt, "speak-marks");
        let menu = left(&mut rt, "speak-marks-menu-panel");
        click(&mut rt, "speak-marks-guide");
        assert_eq!([menu, left(&mut rt, "speak-guide-menu-panel")], [button; 2]);
    }

    /// Part 1 of a result in this language is open, over a text of Speak in another one. The caret is in its text, before
    /// the last vowel of "Висел замок.".
    pub(super) fn a_lock(language: &str, other: &str) -> Runtime<AppState> {
        let mut rt = ready();
        speak::demo_voice(&mut rt.state, true);
        speak::set_language(&mut rt.state, other);
        rt.state.speak.text.edit = TextEdit::new("мука");
        let segments = json!([{ "original": "Висел замок." }, { "original": "Bye." }]);
        let settings = json!({ "model": "omnivoice" });
        open_record(&mut rt, json!({ "language": language, "settings": settings, "segments": segments }));
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        rt.state.with_text_box(|input| input.edit.set_caret("Висел зам".len()));
        rt.settle_all();
        redraw(&mut rt);
        rt
    }

    const LOCK: &str = "Висел замо\u{301}к.";

    /// Ctrl, or Cmd on macOS, with the key that types an apostrophe on a US keyboard, on a Russian layout.
    pub(super) fn press_the_stress_shortcut(rt: &mut Runtime<AppState>) {
        let mods = Mods { cmd: true, ..Mods::default() };
        let (key, consumed_mods) = (PhysicalKeyCode::Quote, Mods::default());
        let press = PhysicalInput::Key { key, mods, pressed: true, repeat: false, text: None, consumed_mods };
        rt.physical_key_input(press, KeyEvent { key: Key::Command('э'), mods }, Some('э'));
        redraw(rt);
    }

    #[test]
    fn a_part_has_the_stress_button_when_its_result_is_in_a_language_with_stresses() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let has = [("ru", "en"), ("en", "ru")].map(|(result, speak)| {
            let rt = a_lock(result, speak);
            node(&rt, "speak-stress").is_some()
        });
        assert_eq!(has, [true, false]);
    }

    /// What a screen reader calls these.
    fn names<const N: usize>(rt: &Runtime<AppState>, keys: [&str; N]) -> [String; N] {
        keys.map(|key| node(rt, key).unwrap_or_else(|| panic!("no {key}"))["name"].as_str().unwrap().to_owned())
    }

    #[test]
    fn the_name_of_a_tool_says_which_part_it_works_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let keys = ["speak-undo", "speak-redo", "speak-stress", "speak-marks", "normox-replace", "normox-highlight"];
        let mut rt = a_lock("ru", "ru");
        rt.state.shell.normox_languages = vec!["ru".into()];
        redraw(&mut rt);
        let of_the_part = names(&rt, keys);
        click(&mut rt, "parts-back");
        let of_speak = names(&rt, keys);
        assert_eq!(of_speak[4..], ["Replace", "Highlight"]);
        assert_eq!(of_the_part, of_speak.map(|name| format!("{name}, part 1")));
    }

    #[test]
    fn the_name_of_an_item_of_marks_says_which_part_it_is_for() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let keys = ["speak-marks-guide", "speak-mark-laugh", "speak-mark-whisper"];
        let mut rt = marks_of_a_part();
        let of_the_part = names(&rt, keys);
        for key in ["speak-mark-laugh", "parts-back", "speak-marks"] {
            click(&mut rt, key);
        }
        let of_speak = names(&rt, keys);
        assert_eq!(of_speak, ["How marks work", "Laugh", "Whisper"]);
        assert_eq!(of_the_part, of_speak.map(|name| format!("{name}, part 2")));
    }

    #[test]
    fn the_stress_button_of_a_part_stands_between_redo_and_marks() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = a_lock("ru", "en");
        let all = rt.elements();
        let [redo, stress, marks] = ["speak-redo", "speak-stress", "speak-marks"]
            .map(|key| all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect);
        assert!(redo[0] + redo[2] < stress[0] && stress[0] + stress[2] < marks[0], "{redo:?}, {stress:?}, {marks:?}");
        assert_eq!(redo[1], stress[1]);
    }

    #[test]
    fn the_stress_button_of_a_part_puts_the_accent_into_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        click(&mut rt, "speak-stress");
        assert_eq!((part_text(&rt).as_str(), rt.state.speak.text.edit.text.as_str()), (LOCK, "мука"));
    }

    #[test]
    fn the_stress_button_of_a_part_is_off_without_a_vowel_to_stress() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        let off = [0, "Висел зам".len()].map(|caret| {
            rt.state.with_text_box(|input| input.edit.set_caret(caret));
            redraw(&mut rt);
            let states = node(&rt, "speak-stress").expect("the button")["states"].clone();
            states.as_array().is_some_and(|states| states.contains(&json!("disabled")))
        });
        assert_eq!(off, [true, false]);
    }

    /// The caret and the focus after a press on the stress button before the last vowel of this text.
    fn after_a_stress(rt: &mut Runtime<AppState>, text: &str) -> ((usize, usize), Vec<String>) {
        assert_eq!(rt.state.text_box().unwrap().input.edit.text, text);
        click(rt, "speak-stress");
        (rt.state.text_box().unwrap().input.edit.range(), focused(rt))
    }

    #[test]
    fn after_a_press_on_the_stress_button_of_a_part_its_text_has_the_focus_as_in_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let text = "Висел замок.";
        let mut rt = a_lock("ru", "ru");
        let (in_part, focus) = after_a_stress(&mut rt, text);
        click(&mut rt, "parts-back");
        rt.state.speak.text.edit = TextEdit::new(text);
        click(&mut rt, "speak-text");
        rt.state.with_text_box(|input| input.edit.set_caret("Висел зам".len()));
        redraw(&mut rt);
        let (in_speak, focus_in_speak) = after_a_stress(&mut rt, text);
        assert_eq!((in_part, focus), (in_speak, vec!["part-text".to_owned()]));
        assert_eq!(focus_in_speak, ["speak-text"]);
    }

    #[test]
    fn undo_takes_the_accent_of_a_part_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        click(&mut rt, "speak-stress");
        click(&mut rt, "speak-undo");
        assert_eq!(part_text(&rt), "Висел замок.");
    }

    /// Both parts of a result have a step to undo, one to redo and a vowel to stress, and part 2 is open.
    fn both_have_every_tool() -> Runtime<AppState> {
        let mut rt = a_lock("ru", "en");
        for part in ["part-open2", "part-open1", "part-open2"] {
            click(&mut rt, part);
            write(&mut rt, "Висел.");
            write(&mut rt, "Висел замок.");
            click(&mut rt, "speak-undo");
            rt.state.with_text_box(|input| input.edit.set_caret("Висе".len()));
            redraw(&mut rt);
        }
        rt
    }

    #[test]
    fn a_tool_of_a_part_pressed_right_after_another_part_opened_does_nothing_there() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let after = ["speak-undo", "speak-redo", "speak-stress", "speak-marks"].map(|tool| {
            let mut rt = both_have_every_tool();
            press_in_one_frame(&mut rt, ["part-open1", tool]);
            (rt.state.parts.part, part_text(&rt), node(&rt, "speak-marks-menu-panel").is_some())
        });
        assert_eq!(after, [(); 4].map(|()| (Some(1), "Висел.".to_owned(), false)));
    }

    #[test]
    fn the_stress_shortcut_puts_the_accent_into_the_text_of_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        press_the_stress_shortcut(&mut rt);
        assert_eq!((part_text(&rt).as_str(), rt.state.speak.text.edit.text.as_str()), (LOCK, "мука"));
    }

    #[test]
    fn the_stress_shortcut_of_a_script_that_sends_no_physical_key_works_in_a_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        rt.key(KeyEvent { key: Key::Command('\''), mods: Mods { cmd: true, ..Mods::default() } });
        redraw(&mut rt);
        assert_eq!(part_text(&rt), LOCK);
    }

    #[test]
    fn the_stress_shortcut_does_nothing_in_a_part_in_a_language_without_stresses() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("en", "ru");
        press_the_stress_shortcut(&mut rt);
        assert_eq!((part_text(&rt).as_str(), rt.state.speak.text.edit.text.as_str()), ("Висел замок.", "мука"));
    }

    #[test]
    fn the_stress_shortcut_does_nothing_in_a_part_while_an_input_method_composes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        rt.ime(Ime::Preedit("あ".into(), Some((3, 3)), Vec::new()));
        redraw(&mut rt);
        assert!(rt.state.text_box().unwrap().input.edit.is_composing());
        press_the_stress_shortcut(&mut rt);
        assert_eq!(rt.state.text_box().unwrap().input.edit.text, "Висел замок.");
    }

    #[test]
    fn what_normox_has_a_part_say_stays_after_a_stress_before_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let place = json!({ "text": "пять километров", "was": "5 км" });
        let pieces = json!([{ "text": "Мука " }, place, { "text": "." }]);
        let mut rt = ready();
        let segments = json!([{ "original": "Мука 5 км.", "pieces": pieces }]);
        let settings = json!({ "model": "omnivoice" });
        open_record(&mut rt, json!({ "language": "ru", "settings": settings, "segments": segments }));
        click(&mut rt, "part-open1");
        rt.state.with_text_box(|input| input.edit.set_caret("М".len()));
        redraw(&mut rt);
        click(&mut rt, "speak-stress");
        rest(&mut rt, 0.0);
        assert_eq!(spoken(&rt).as_deref(), Some("Му\u{301}ка пять километров."));
    }

    #[test]
    fn an_open_row_with_the_stress_button_is_as_high_as_its_hidden_copy() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let segments = vec![json!({ "original": "Висел замок. ".repeat(20) }); 200];
        let settings = json!({ "model": "omnivoice" });
        open_record(&mut rt, json!({ "language": "ru", "settings": settings, "segments": segments }));
        click(&mut rt, "part-open1");
        rt.settle_all();
        redraw(&mut rt);
        let height = |rt: &Runtime<AppState>, key: &str| {
            rt.elements().iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect[3]
        };
        assert!(node(&rt, "speak-stress").is_some());
        let row = height(&rt, "part1");
        wheel_to_the_end(&mut rt);
        assert_eq!(height(&rt, "parts-open-size") + 44.0, row);
    }

    /// Part 1 of a result whose text has these pieces is open.
    fn opened_with_pieces(original: &str, pieces: Value) -> Runtime<AppState> {
        let mut rt = opened(json!([{ "original": original, "pieces": pieces }]));
        click(&mut rt, "part-open1");
        rt
    }

    /// "Go 5 km." in white space, which the engine keeps with the parts.
    pub(super) fn five_kilometers() -> Runtime<AppState> {
        let place = json!({ "text": "five kilometers", "was": "5 km" });
        opened_with_pieces("\n\nGo 5 km. ", json!([{ "text": "\n\nGo " }, place, { "text": "." }, { "text": " " }]))
    }

    #[test]
    fn a_part_opens_with_the_words_that_its_result_was_made_with() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(spoken(&five_kilometers()).as_deref(), Some("Go five kilometers."));
    }

    #[test]
    fn a_part_with_the_words_of_its_result_has_no_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers();
        rest(&mut rt, 60.0);
        click(&mut rt, "part-open1");
        rest(&mut rt, 0.0);
        assert_eq!(notes(&rt), []);
    }

    #[test]
    fn a_part_has_the_words_without_written_ones_again_after_an_edit_elsewhere() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened_with_pieces("Hello.", json!([{ "text": "All, ", "was": "" }, { "text": "Hello." }]));
        rest(&mut rt, 60.0);
        assert_eq!((spoken(&rt).as_deref(), notes(&rt)), (Some("All, Hello."), vec![]));
        rt.state.with_text_box(|input| {
            input.edit.set_caret("Hello.".len());
            input.edit.insert(" Bye.");
        });
        rest(&mut rt, 60.0);
        let [(1, edit)] = &notes(&rt)[..] else { panic!("{:?}", notes(&rt)) };
        click(&mut rt, "parts-back");
        click(&mut rt, "parts1");
        let id = last_id(&rt);
        answer(&mut rt, id, with_state(json!([{ "part": 1, "edit": edit }])));
        click(&mut rt, "part-open1");
        assert_eq!(spoken(&rt).as_deref(), Some("All, Hello. Bye."));
    }

    #[test]
    fn a_part_opens_with_the_words_at_the_white_space_around_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let before = json!([{ "text": "All,", "was": "" }, { "text": " Hello." }]);
        let after = json!([{ "text": "Hello. " }, { "text": "All.", "was": "" }]);
        let across = json!([{ "text": "Go " }, { "text": "five ", "was": "5 " }]);
        let cases =
            [(" Hello.", before, "All, Hello."), ("Hello. ", after, "Hello. All."), ("Go 5 ", across, "Go five ")];
        for (original, pieces, said) in cases {
            let mut rt = opened_with_pieces(original, pieces);
            rest(&mut rt, 60.0);
            assert_eq!((spoken(&rt).as_deref(), notes(&rt)), (Some(said), vec![]));
        }
    }

    /// Pieces of a text with letters, as a program can cut them: some hundred lists that are always the same.
    fn cut_by_programs() -> Vec<Value> {
        const WORDS: [&str; 12] = ["", "", " ", "  ", "\n", "Hello,", "5", "km", "5 km", ".", " to", "cafe\u{301} "];
        let mut seed = 7_u32;
        let mut any = |n: usize| {
            seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
            (seed >> 16) as usize % n
        };
        let mut lists = Vec::new();
        while lists.len() < 600 {
            let mut written = String::new();
            let pieces: Vec<Value> = (0..=any(7))
                .map(|_| {
                    let text = [WORDS[any(12)], WORDS[any(12)]].concat();
                    let was = (any(2) == 0).then(|| WORDS[any(12)]);
                    written += was.unwrap_or(&text);
                    was.map_or_else(|| json!({ "text": text }), |was| json!({ "text": text, "was": was }))
                })
                .collect();
            if !written.trim().is_empty() {
                lists.push(json!({ "text": written, "pieces": pieces }));
            }
        }
        lists
    }

    fn edit_from(edit: &Value) -> PartEdit {
        PartEdit { text: edit["text"].as_str().unwrap().to_owned(), pieces: Some(edit["pieces"].clone()) }
    }

    #[test]
    fn the_places_of_a_part_say_all_that_its_pieces_say() {
        for cut in cut_by_programs() {
            let edit = edit_from(&cut);
            let places = normox::Places::of_pieces(&edit.text, edit.pieces.as_ref());
            let read = PartEdit { pieces: places.pieces_of(&edit.text, &edit.text).map(Value::from), ..edit.clone() };
            assert_eq!(meant(&read), meant(&edit), "{cut}");
        }
    }

    #[test]
    fn opening_a_part_does_not_change_it() {
        for cut in cut_by_programs() {
            let edit = edit_from(&cut);
            let kept = stored(&edit.text, edit.pieces.as_ref());
            let input = box_of(&kept);
            assert_eq!(meant(&edit_of(&input.edit.text, &input.normox)), meant(&kept), "{cut}");
        }
    }

    #[test]
    fn the_places_of_a_part_lie_on_written_words_one_after_another() {
        for cut in cut_by_programs() {
            let edit = edit_from(&cut);
            let Some(saved) = box_of(&edit).normox.saved() else { continue };
            let saved: Value = serde_json::from_str(&saved).unwrap();
            let mut end = 0;
            for mark in saved["marks"].as_array().unwrap() {
                let [from, to] = ["start", "end"].map(|side| mark["at"][side].as_u64().unwrap() as usize);
                assert!(from >= end && !edit.text[from..to].trim().is_empty(), "{from}..{to} of {cut}");
                end = to;
            }
        }
    }

    #[test]
    fn bring_back_for_the_whole_selected_text_takes_away_the_words_that_are_only_said() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let pieces = json!([{ "text": "All, ", "was": "" }, { "text": "Hello to you." }]);
        let mut rt = opened_with_pieces("Hello to you.", pieces);
        rt.state.shell.normox_languages = vec!["en".into()];
        select_all(&mut rt, "part-text");
        click(&mut rt, "speak-selected-back");
        assert_eq!((spoken(&rt), text_of(&rt, "part-text").as_deref()), (None, Some("Hello to you.")));
    }

    /// The user takes the highlight away from the only place of the open part.
    fn bring_back(rt: &mut Runtime<AppState>) {
        click(rt, "part-text");
        normox::open(&mut rt.state, "0", Some([600.0, 300.0, 40.0, 20.0]));
        redraw(rt);
        click(rt, "speak-normox-back");
        assert_eq!(spoken(rt), None);
    }

    #[test]
    fn the_undo_keys_bring_a_highlight_of_a_part_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers();
        bring_back(&mut rt);
        rt.key(KeyEvent { key: Key::Command('z'), mods: Mods { cmd: true, ..Mods::default() } });
        redraw(&mut rt);
        assert_eq!(spoken(&rt).as_deref(), Some("Go five kilometers."));
    }

    #[test]
    fn the_same_text_without_the_words_of_its_result_is_an_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers();
        bring_back(&mut rt);
        rest(&mut rt, 60.0);
        assert_eq!(notes(&rt), [(1, json!({ "text": "Go 5 km." }))]);
    }

    #[test]
    fn a_part_opens_without_pieces_that_do_not_give_its_text_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for pieces in [json!([{ "text": "six", "was": "6" }]), json!("5"), json!([{ "text": 5 }]), json!(null)] {
            let rt = opened_with_pieces("Go 5 km.", pieces);
            assert_eq!((spoken(&rt), text_of(&rt, "part-text").as_deref()), (None, Some("Go 5 km.")));
        }
    }

    /// The engine reads its state for the answer before or after it stores the changes that are on their way.
    #[test]
    fn a_result_opens_with_the_changes_that_the_engine_did_not_have_as_it_answered() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let old = json!([{ "part": 1, "edit": { "text": "Eins." } }, { "part": 3, "edit": { "text": "Drei." } }]);
        for stored_first in [false, true] {
            let mut rt = ready();
            click(&mut rt, "parts1");
            answer(&mut rt, 1, with_state(old.clone()));
            edit(&mut rt, 2, "Dos.");
            edit(&mut rt, 1, "One.");
            let note = last_id(&rt);
            click(&mut rt, "parts-back");
            click(&mut rt, "parts1");
            let open = last_id(&rt);
            if stored_first {
                answer(&mut rt, note, Ok(json!({})));
                rest(&mut rt, 0.0);
                store(&mut rt);
            }
            answer(&mut rt, open, with_state(old.clone()));
            assert_eq!(open_parts(&rt), Vec::<usize>::new());
            assert_eq!([1, 2, 3].map(|part| text_in(&mut rt, part)), ["One.", "Dos.", "Drei."], "{stored_first}");
        }
    }

    #[test]
    fn the_changes_of_another_result_do_not_show_in_the_parts_of_this_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(2));
        edit(&mut rt, 1, "Uno.");
        click(&mut rt, "parts2");
        answer_last(&mut rt, with_parts_of("/o/b.wav", "b2"));
        assert_eq!(text_in(&mut rt, 1), "Hello.");
    }

    #[test]
    fn another_result_with_the_same_name_opens_without_the_changes_and_takes_of_the_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        edit(&mut rt, 1, "Uno.");
        list(&mut rt.state, json!({ "sha256": "z9", "parts": "ok" }));
        redraw(&mut rt);
        let new = rt.state.speak.takes.iter().find(|take| take.sha256.as_deref() == Some("z9")).unwrap().id;
        click(&mut rt, &format!("parts{new}"));
        answer_last(&mut rt, with_parts_of("/o/a.wav", "z9"));
        assert_eq!([1, 2].map(|part| text_in(&mut rt, part)), ["Hello."; 2]);
        assert!(rt.state.parts.takes.is_empty());
    }

    /// The user typed this in a part a moment ago and closes the app.
    fn closing_after(text: &str) -> Runtime<AppState> {
        let mut rt = three_parts();
        click(&mut rt, "part-open2");
        write(&mut rt, text);
        rt.state.train.quit_requested = true;
        rt
    }

    fn quits(rt: &mut Runtime<AppState>) -> bool {
        let _one = crate::ui::queue::store::SAVES.lock().unwrap_or_else(|e| e.into_inner());
        crate::ui::train::take_quit(&mut rt.state, &mut rune::Tx::default())
    }

    #[test]
    fn the_app_quits_once_the_engine_has_stored_the_last_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = closing_after("Dos.");
        assert!(!quits(&mut rt));
        assert_eq!(sent(&rt), of(&[(2, "Dos.")]));
        let id = last_id(&rt);
        answer(&mut rt, id, Ok(json!({})));
        assert!(quits(&mut rt));
    }

    #[test]
    fn quitting_waits_two_seconds_at_most() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = closing_after("Dos.");
        let closed_at = rt.state.shell.now;
        assert_eq!(crate::ui::train::quit_waits_until(&mut rt.state), Some(closed_at + 2.0));
        rt.state.shell.now += 1.9;
        assert!(!quits(&mut rt));
        rt.state.shell.now += 0.1;
        assert!(quits(&mut rt));
    }

    #[test]
    fn quitting_does_not_wait_without_a_change_or_an_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert!(quits(&mut closing_after("Two.")));
        let mut rt = closing_after("Dos.");
        rt.state.shell.set_engine(EngineStatus::Stopped { code: None, detail: crate::i18n::Said::default() });
        assert!(quits(&mut rt));
    }

    #[test]
    fn the_edits_go_to_the_new_place_of_a_result_after_the_data_folder_moved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let [from, to] = ["from", "to"].map(|name| FullPath::full(std::env::temp_dir().join(name)).unwrap());
        let [before, after] = [&from, &to].map(|folder| folder.plain().unwrap().join("outputs/a.wav"));
        let mut rt = ready();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts_of(before.to_str().unwrap(), "a1"));
        edit(&mut rt, 2, "Dos.");
        answer_last(&mut rt, refusal("internal", None));
        super::moved(&mut rt.state, &from, &to);
        rest(&mut rt, 10.0);
        store(&mut rt);
        edit(&mut rt, 1, "Uno.");
        assert_eq!(sent(&rt), of(&[(2, "Dos."), (2, "Dos."), (1, "Uno.")]));
        let notes = rt.state.shell.asked.iter().flatten().filter(|(method, _)| method == "parts.note");
        let paths: Vec<_> = notes.map(|(_, note)| Path::new(note["path"].as_str().unwrap())).collect();
        assert_eq!(paths, [before.as_path(), after.as_path(), after.as_path()]);
    }

    /// The user goes with Tab to the button of part 2 of three.
    fn at_part_2() -> Runtime<AppState> {
        let mut rt = opened(json!(vec![json!({ "original": "Hello." }); 3]));
        tab_to(&mut rt, "part-open2");
        rt
    }

    #[test]
    fn the_space_bar_switches_the_part_whose_button_has_the_focus() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = at_part_2();
        let mut switched = || {
            type_key(&mut rt, Key::Text(" ".into()));
            open_parts(&rt)
        };
        assert_eq!([switched(), switched()], [vec![2], vec![]]);
    }

    #[test]
    fn the_focus_stays_on_the_button_that_switched_a_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = at_part_2();
        for _ in 0..2 {
            type_key(&mut rt, Key::Text(" ".into()));
            assert_eq!(focused(&rt), ["part-open2"]);
        }
    }

    #[test]
    fn tab_goes_from_the_button_of_a_part_to_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-open1");
        type_key(&mut rt, Key::Tab);
        assert_eq!(focused(&rt), ["part-text"]);
    }

    #[test]
    fn each_row_has_a_play_button_that_is_named_after_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        for (key, name) in [("part-play1", "Play part 1"), ("part-play2", "Play part 2")] {
            let button = node(&rt, key).unwrap_or_else(|| panic!("no {key}"));
            assert_eq!((&button["role"], &button["name"]), (&json!("button"), &json!(name)));
        }
    }

    #[test]
    fn tab_goes_through_the_rows_from_left_to_right() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }, { "original": "Hi." }]));
        let mut reached = Vec::new();
        for _ in 0..14 {
            type_key(&mut rt, Key::Tab);
            if focused(&rt) == ["part-open2"] {
                type_key(&mut rt, Key::Text(" ".into()));
            }
            reached.extend(focused(&rt));
        }
        assert_eq!(
            reached,
            [
                "parts-play",
                "parts-all",
                "part-select1",
                "part-play1",
                "part-open1",
                "part-select2",
                "part-play2",
                "part-open2",
                "part-text",
                "speak-marks",
                "part-again2",
                "part-select3",
                "part-play3",
                "part-open3"
            ]
        );
    }

    #[test]
    fn a_button_that_tab_reaches_is_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!(vec![json!({ "original": "Hello." }); 40]));
        tab_to(&mut rt, "parts-all");
        for number in 1..=40 {
            for button in ["select", "play", "open"] {
                type_key(&mut rt, Key::Tab);
                assert_eq!(focused(&rt), [format!("part-{button}{number}")]);
                assert!(is_seen(&rt, number), "{button} {number}");
            }
        }
    }

    #[test]
    fn a_press_on_the_play_button_of_a_part_does_not_open_its_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }]));
        click(&mut rt, "part-play1");
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
    }

    /// The place of a row in a long list follows from this.
    #[test]
    fn every_closed_row_is_as_high_as_the_others() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt =
            opened(json!([{ "original": "Hello." }, { "original": "[sigh]\n\nBye. ".repeat(40) }, { "original": "" }]));
        let height = |key: &str| rt.elements().iter().find(|e| e.key.as_deref() == Some(key)).unwrap().rect[3];
        let row = height("part1");
        assert!(height("part-play1") < row);
        assert_eq!(["part2", "part3"].map(height), [row, row]);
    }

    #[test]
    fn the_focus_goes_from_the_text_of_a_part_to_the_pressed_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for pressed in ["part-open1", "part-open2"] {
            let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
            click(&mut rt, "part-open1");
            click(&mut rt, "part-text");
            click(&mut rt, pressed);
            assert_eq!(focused(&rt), [pressed]);
        }
    }

    /// A screen reader presses a button without the focus going there first.
    #[test]
    fn a_text_that_had_the_focus_as_its_row_closed_does_not_take_it_as_the_row_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        rt.accessibility_action("part-open2", rune::accesskit::Action::Click, None);
        redraw(&mut rt);
        assert_eq!(open_parts(&rt), [2]);
        click(&mut rt, "part-open1");
        assert_eq!(focused(&rt), ["part-open1"]);
    }

    /// The parts whose whole row is on the screen.
    pub(super) fn all_seen(rt: &Runtime<AppState>) -> Vec<usize> {
        let whole = rt.elements().into_iter().filter(|e| e.visible[3] == e.rect[3]);
        whole.filter_map(|e| e.key?.strip_prefix("part")?.parse().ok()).collect()
    }

    /// The whole row of this part is on the screen.
    pub(super) fn is_seen(rt: &Runtime<AppState>, number: usize) -> bool {
        let key = format!("part{number}");
        let row = rt.elements().into_iter().find(|e| e.key.as_ref() == Some(&key));
        row.is_some_and(|row| row.visible[3] == row.rect[3])
    }

    #[test]
    fn the_part_that_opens_is_on_the_screen_when_a_long_one_above_it_closes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut parts = vec![json!({ "original": "Hello.\n".repeat(10) })];
        parts.resize(40, json!({ "original": "Bye." }));
        let mut rt = opened(json!(parts));
        click(&mut rt, "part-open1");
        let list = rt.find("parts-list").unwrap();
        rt.wheel(list.0, list.1, -320.0);
        redraw(&mut rt);
        assert_eq!([1, 2].map(|number| is_seen(&rt, number)), [false, true]);
        click(&mut rt, "part-open2");
        assert!(is_seen(&rt, 2));
    }

    #[test]
    fn another_result_opens_at_its_first_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(40));
        let list = rt.find("parts-list").unwrap();
        rt.wheel(list.0, list.1, -320.0);
        redraw(&mut rt);
        assert!(!is_seen(&rt, 1));
        click(&mut rt, "parts2");
        let mut other = with_parts(40).unwrap();
        (other["path"], other["sha256"]) = (json!("/o/b.wav"), json!("b2"));
        answer(&mut rt, 2, Ok(other));
        assert!(is_seen(&rt, 1));
    }

    #[test]
    fn a_part_that_opens_at_the_bottom_of_the_list_shows_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!(vec![json!({ "original": "Hello." }); 40]));
        let last = (1..=40).take_while(|number| is_seen(&rt, *number)).last().unwrap();
        click(&mut rt, &format!("part-open{last}"));
        assert!(is_seen(&rt, last));
    }

    pub(super) fn a_thousand_parts() -> Runtime<AppState> {
        opened(json!(vec![json!({ "original": "Hello." }); 1000]))
    }

    /// The user turns the wheel over the list until it goes no further down.
    pub(super) fn wheel_to_the_end(rt: &mut Runtime<AppState>) {
        let list = rt.find("parts-list").unwrap();
        rt.wheel(list.0, list.1, -1e6);
        redraw(rt);
    }

    #[test]
    fn only_the_rows_near_the_screen_are_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        let at_the_top = shown(&rt).0;
        click(&mut rt, "parts-all");
        let selected = shown(&rt).0;
        wheel_to_the_end(&mut rt);
        assert!(is_seen(&rt, 1000));
        let built = [at_the_top, selected, shown(&rt).0];
        assert!(built.iter().all(|rows| (10..200).contains(rows)), "{built:?}");
    }

    #[test]
    fn a_text_far_from_the_screen_keeps_the_focus() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        wheel_to_the_end(&mut rt);
        assert!(shown(&rt).0 < 200);
        assert_eq!(text_boxes(&rt), Vec::<usize>::new());
        type_key(&mut rt, Key::Text("!".into()));
        assert_eq!(rt.state.parts.text.edit.text.matches('!').count(), 1);
        assert_eq!((focused(&rt), is_seen(&rt, 1)), (vec!["part-text".to_owned()], true));
    }

    /// A text in Speak that could be made, and the parts of a result over it.
    fn over_a_text() -> Runtime<AppState> {
        let mut rt = ready();
        speak::demo_voice(&mut rt.state, true);
        rt.state.speak.text.edit = TextEdit::new("Bye.");
        rt.on_key = Some(crate::ui::on_key);
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        rt
    }

    fn press_ctrl_enter(rt: &mut Runtime<AppState>) {
        rt.key(KeyEvent { key: Key::Enter, mods: Mods { cmd: true, ..Mods::default() } });
        redraw(rt);
    }

    #[test]
    fn ctrl_enter_does_not_add_the_text_that_the_parts_hide() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_text();
        press_ctrl_enter(&mut rt);
        assert_eq!(rt.state.queue.items.len(), 0);
        click(&mut rt, "parts-back");
        press_ctrl_enter(&mut rt);
        assert_eq!(rt.state.queue.items.len(), 1);
    }

    #[test]
    fn ctrl_enter_in_a_part_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_text();
        click(&mut rt, "part-open2");
        let before = text_of(&rt, "part-text");
        press_ctrl_enter(&mut rt);
        rt.click("part-text");
        press_ctrl_enter(&mut rt);
        assert_eq!((rt.state.queue.items.len(), text_of(&rt, "part-text")), (0, before));
    }

    /// Part 2, "5 km.", is open over the same text in Speak, and Normox reads its language.
    pub(super) fn over_a_number() -> Runtime<AppState> {
        let mut rt = over_a_text();
        rt.state.shell.normox_languages = vec!["en".into()];
        rt.state.speak.text.edit = TextEdit::new("5 km.");
        let again = with_segments(json!([{ "original": "Hello." }, { "original": "5 km." }]));
        let of = super::Named { path: "/o/a.wav".into(), sha256: "a1".into() };
        let news = rt.state.parts.news;
        rt.state.parts.asked = Some(super::Asked { req: 9, of, part: None, later: Vec::new(), made: Vec::new(), news });
        answer(&mut rt, 9, again);
        click(&mut rt, "part-open2");
        rt
    }

    /// Whether Replace and Highlight are off, or nothing without the panel of Normox.
    fn normox_is_off(rt: &Runtime<AppState>) -> Option<[bool; 2]> {
        node(rt, "normox-panel")?;
        Some(["normox-replace", "normox-highlight"].map(|key| {
            let button = node(rt, key).expect("a button of Normox");
            button["states"].as_array().is_some_and(|states| states.contains(&json!("disabled")))
        }))
    }

    #[test]
    fn the_buttons_of_normox_are_off_as_long_as_no_part_is_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        let open = normox_is_off(&rt);
        click(&mut rt, "part-open2");
        let closed = normox_is_off(&rt);
        click(&mut rt, "parts-back");
        assert_eq!([open, closed, normox_is_off(&rt)], [Some([false; 2]), Some([true; 2]), Some([false; 2])]);
    }

    /// The heading of the block with Replace and Highlight and what stands under it.
    fn head_of_normox(rt: &Runtime<AppState>) -> [String; 2] {
        let mut texts = row(rt, "normox-panel");
        texts.sort_by(|a, b| a.1[1].total_cmp(&b.1[1]));
        let replace = texts.iter().position(|(text, _)| text == "Replace").expect("the button");
        [replace - 2, replace - 1].map(|at| texts[at].0.clone())
    }

    #[test]
    fn normox_asks_for_an_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "part-open2");
        assert_eq!(head_of_normox(&rt), ["This part", "Open a part first."]);
    }

    const WAYS: &str = "Replace changes the text. Highlight leaves it as it is, and only the speech says the words.";

    #[test]
    fn the_buttons_of_normox_are_named_after_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(head_of_normox(&over_a_number()), ["This part", WAYS]);
    }

    #[test]
    fn the_buttons_of_normox_are_named_after_the_whole_text_of_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "parts-back");
        let caption = format!("{WAYS} For one part, select it in the text.");
        assert_eq!(head_of_normox(&rt), ["Whole text".to_owned(), caption]);
    }

    #[test]
    fn while_i_type_turned_on_without_an_open_part_reads_what_the_user_changes_in_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "part-open2");
        click(&mut rt, "normox-live-2");
        click(&mut rt, "part-open2");
        rest(&mut rt, 1.1);
        write(&mut rt, "7 km.");
        rest(&mut rt, 1.1);
        let asked = rt.state.shell.asked.iter().flatten().filter(|(method, _)| method == "text.normox");
        assert_eq!(asked.map(|(_, params)| &params["text"]).collect::<Vec<_>>(), ["7 km."]);
    }

    /// Normox answers for "5 km.".
    pub(super) fn answer_in_words(rt: &mut Runtime<AppState>) {
        let asked = rt.state.shell.asked.as_ref().unwrap();
        let id = asked.iter().rposition(|(method, _)| method == "text.normox").expect("a request to Normox") as u64 + 1;
        let place = json!({ "text": "five kilometers", "was": "5 km" });
        answer(rt, id, Ok(json!({ "pieces": [place, { "text": "." }] })));
    }

    /// The words of "5 km." in two places, as a program can send them.
    fn in_two_places() -> Value {
        let [five, kilometers] =
            [("five", "5"), ("kilometers", "km")].map(|(text, was)| json!({ "text": text, "was": was }));
        json!([five, { "text": " " }, kilometers, { "text": "." }])
    }

    /// Part 1 of a result, "5 km.", is open, and Normox reads its language.
    pub(super) fn five_kilometers_in_two_places() -> Runtime<AppState> {
        let mut rt = opened_with_pieces("5 km.", in_two_places());
        rt.state.shell.normox_languages = vec!["en".into()];
        rt
    }

    /// The user types "5 km." anew in the open part and has Normox highlight it, which finds one place.
    pub(super) fn read_as_one_place(rt: &mut Runtime<AppState>) {
        for text in ["Well.", "5 km."] {
            write(rt, text);
            rest(rt, 0.0);
        }
        assert_eq!(spoken(rt), None);
        click(rt, "normox-highlight");
        answer_in_words(rt);
        assert_eq!(spoken(rt).as_deref(), Some("five kilometers."));
    }

    #[test]
    fn a_part_that_says_the_same_words_in_other_places_has_no_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers_in_two_places();
        read_as_one_place(&mut rt);
        rest(&mut rt, 60.0);
        assert_eq!(notes(&rt), []);
    }

    #[test]
    fn an_edit_that_says_the_same_words_in_other_places_is_not_sent_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        let edit = json!({ "text": "5 km.", "pieces": in_two_places() });
        answer(&mut rt, 1, with_state(json!([{ "part": 2, "edit": edit }])));
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "part-open2");
        read_as_one_place(&mut rt);
        for _ in 0..3 {
            rest(&mut rt, 60.0);
        }
        assert_eq!(notes(&rt), []);
    }

    #[test]
    fn replace_changes_only_the_text_of_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "normox-replace");
        answer_in_words(&mut rt);
        assert_eq!((part_text(&rt), rt.state.speak.text.edit.text.as_str()), ("five kilometers.".into(), "5 km."));
    }

    #[test]
    fn highlight_leaves_the_text_of_the_open_part_and_changes_what_is_said() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "normox-highlight");
        answer_in_words(&mut rt);
        assert_eq!((part_text(&rt), spoken(&rt)), ("5 km.".into(), Some("five kilometers.".into())));
    }

    #[test]
    fn normox_reads_a_part_in_the_language_of_its_result_when_it_does_not_read_that_of_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        speak::set_language(&mut rt.state, "de");
        redraw(&mut rt);
        assert_eq!(normox_is_off(&rt), Some([false; 2]));
        click(&mut rt, "normox-replace");
        let (method, params) = rt.state.shell.asked.as_ref().unwrap().last().unwrap();
        assert_eq!((method.as_str(), params), ("text.normox", &json!({ "text": "5 km.", "language": "en" })));
    }

    /// As in Speak with a language that Normox does not read.
    #[test]
    fn normox_is_not_there_for_a_result_in_a_language_that_it_does_not_read() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        rt.state.shell.normox_languages = vec!["de".into()];
        speak::set_language(&mut rt.state, "de");
        redraw(&mut rt);
        let open = normox_is_off(&rt);
        click(&mut rt, "part-open2");
        let closed = normox_is_off(&rt);
        click(&mut rt, "parts-back");
        assert_eq!([open, closed, normox_is_off(&rt)], [None, None, Some([false; 2])]);
    }

    #[test]
    fn while_i_type_turned_on_over_the_parts_fetches_the_models_for_the_language_of_the_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        click(&mut rt, "part-open2");
        rt.state.shell.normox_languages.push("de".into());
        speak::set_language(&mut rt.state, "de");
        redraw(&mut rt);
        click(&mut rt, "normox-live-2");
        let (method, params) = rt.state.shell.asked.as_ref().unwrap().last().unwrap();
        assert_eq!((method.as_str(), params), ("normox.prepare", &json!({ "language": "en" })));
    }

    /// The user selects the whole text of this field and waits.
    fn select_all(rt: &mut Runtime<AppState>, field: &str) {
        click(rt, field);
        rt.key(KeyEvent { key: Key::Command('a'), mods: Mods { cmd: true, ..Mods::default() } });
        redraw(rt);
        for _ in 0..2 {
            normox::settle(&mut rt.state);
            rt.state.shell.now += 1.0;
        }
        redraw(rt);
    }

    #[test]
    fn a_number_selected_in_a_part_brings_the_menu_of_normox_under_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        rt.settle_all();
        select_all(&mut rt, "part-text");
        rt.settle_all();
        redraw(&mut rt);
        let all = rt.elements();
        let [text, menu] = ["part-text", "speak-selected-menu"]
            .map(|key| all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect);
        let gap = menu[1] - text[1];
        assert!((10.0..60.0).contains(&gap), "{text:?}, {menu:?}");
    }

    #[test]
    fn replace_in_the_menu_of_a_selection_changes_the_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        select_all(&mut rt, "part-text");
        click(&mut rt, "speak-selected-replace");
        answer_in_words(&mut rt);
        assert_eq!((part_text(&rt), rt.state.speak.text.edit.text.as_str()), ("five kilometers.".into(), "5 km."));
    }

    /// "5 km." is the first of 40 parts, whose list scrolls, and it is open.
    fn a_number_in_a_long_list() -> Runtime<AppState> {
        let mut all = vec![json!({ "original": "5 km." })];
        all.resize(40, json!({ "original": "Bye." }));
        let mut rt = opened(json!(all));
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "part-open1");
        rt.settle_all();
        redraw(&mut rt);
        rt
    }

    #[test]
    fn a_choice_in_a_menu_of_normox_says_which_part_it_changes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_number_in_a_long_list();
        let wanted = ["Replace, part 1", "Highlight, part 1", "Bring back, part 1"];
        select_all(&mut rt, "part-text");
        assert_eq!(names(&rt, ["speak-selected-replace", "speak-selected-highlight", "speak-selected-back"]), wanted);
        press_the_place(&mut rt);
        assert_eq!(names(&rt, ["speak-normox-replace", "speak-normox-highlight", "speak-normox-back"]), wanted);
    }

    /// The names of what Normox asks the user to check in "5 km.", which it is not sure of.
    fn names_of_what_to_check(rt: &mut Runtime<AppState>) -> [String; 3] {
        click(rt, "normox-highlight");
        let place = json!({ "text": "five kilometers", "was": "5 km", "sure": false, "others": ["five km"] });
        answer_last(rt, Ok(json!({ "pieces": [place, { "text": "." }] })));
        normox::open(&mut rt.state, "0", Some([600.0, 300.0, 40.0, 20.0]));
        redraw(rt);
        names(rt, ["normox-to-check", "speak-normox-reading-0", "speak-normox-reading-1"])
    }

    #[test]
    fn what_normox_is_not_sure_of_says_which_part_it_is_in() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        let of_the_part = names_of_what_to_check(&mut rt);
        click(&mut rt, "parts-back");
        let of_speak = names_of_what_to_check(&mut rt);
        assert_eq!(of_speak, ["1 to check", "five kilometers", "five km"]);
        assert_eq!(of_the_part, of_speak.map(|name| format!("{name}, part 2")));
    }

    pub(super) fn wheel_down(rt: &mut Runtime<AppState>, points: f32) {
        let (x, y) = rt.find("parts-list").unwrap();
        rt.wheel(x, y, -points);
        redraw(rt);
        rt.settle_all();
        redraw(rt);
    }

    #[test]
    fn the_menu_of_a_selection_goes_as_the_list_of_parts_takes_the_selection_off_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_number_in_a_long_list();
        select_all(&mut rt, "part-text");
        assert!(node(&rt, "speak-selected-menu").is_some());
        wheel_down(&mut rt, 200.0);
        assert!(node(&rt, "part-text").is_some(), "the row is still built");
        assert!(node(&rt, "speak-selected-menu").is_none());
    }

    /// The user clicks the highlighted place at the start of the open part.
    fn press_the_place(rt: &mut Runtime<AppState>) {
        click(rt, "normox-highlight");
        answer_in_words(rt);
        let all = rt.elements();
        let [x, y, ..] = all.iter().find(|e| e.key.as_deref() == Some("part-text")).unwrap().rect;
        rt.pointer_move(x + 6.0, y + 12.0);
        rt.pointer_down(x + 6.0, y + 12.0);
        rt.pointer_up(x + 6.0, y + 12.0);
        redraw(rt);
    }

    #[test]
    fn a_click_on_a_place_in_a_part_opens_its_menu() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_number_in_a_long_list();
        press_the_place(&mut rt);
        assert!(node(&rt, "speak-normox-menu").is_some());
    }

    #[test]
    fn the_menu_of_a_place_closes_as_the_list_of_parts_scrolls() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_number_in_a_long_list();
        press_the_place(&mut rt);
        wheel_down(&mut rt, 40.0);
        normox::settle(&mut rt.state);
        redraw(&mut rt);
        assert!(node(&rt, "speak-normox-menu").is_none());
    }

    #[test]
    fn only_the_parts_button_of_the_open_result_is_grayed_out() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(["parts1", "parts2"].map(|key| grayed_out(&rt, key)), [true, false]);
        assert_eq!(text_of(&rt, "parts-why1"), None);
        click(&mut rt, "parts-back");
        assert_eq!(["parts1", "parts2"].map(|key| grayed_out(&rt, key)), [false, false]);
    }

    /// The user typed three sentences, selected the second and went to the parts of a result and back.
    fn there_and_back() -> Runtime<AppState> {
        let mut rt = ready();
        for typed in ["One. ", "Two. ", "Three."] {
            rt.state.speak.text.edit.undo_group(|edit| edit.insert(typed));
        }
        rt.state.speak.text.edit.set_selection(5, 9);
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        click(&mut rt, "parts-back");
        rt
    }

    pub(super) fn focused(rt: &Runtime<AppState>) -> Vec<String> {
        rt.elements().into_iter().filter(|e| e.focused).filter_map(|e| e.key).collect()
    }

    #[test]
    fn the_way_back_puts_the_focus_on_the_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(focused(&there_and_back()), ["speak-text"]);
    }

    #[test]
    fn the_focus_goes_to_the_way_back_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let pointer = |rt: &mut Runtime<AppState>| click(rt, "parts1");
        let keyboard = |rt: &mut Runtime<AppState>| {
            tab_to(rt, "parts1");
            rt.key(KeyEvent { key: Key::Text(" ".into()), mods: Mods::default() });
            redraw(rt);
        };
        for press in [&pointer as &dyn Fn(&mut Runtime<AppState>), &keyboard] {
            let mut rt = ready();
            press(&mut rt);
            answer(&mut rt, 1, with_parts(3));
            assert_eq!(focused(&rt), ["parts-back"]);
        }
    }

    #[test]
    fn the_selection_in_the_text_is_the_same_after_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let edit = &there_and_back().state.speak.text.edit;
        assert_eq!((edit.anchor, edit.focus), (5, 9));
    }

    #[test]
    fn the_steps_of_the_text_can_be_undone_after_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = there_and_back();
        let mut undone = || {
            click(&mut rt, "speak-undo");
            rt.state.speak.text.edit.text.clone()
        };
        assert_eq!([undone(), undone(), undone()], ["One. Two. ", "One. ", ""]);
    }

    #[test]
    fn a_result_pressed_while_the_engine_starts_opens_once_the_engine_answers() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        rt.state.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        click(&mut rt, "parts1");
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (3, false));
    }

    #[test]
    fn the_parts_stay_when_the_engine_starts_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_text();
        shell::restart_engine(&mut rt.state);
        redraw(&mut rt);
        assert_eq!(shown(&rt), (3, false));
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        redraw(&mut rt);
        assert_eq!(shown(&rt), (3, false));
    }

    #[test]
    fn an_answer_with_the_number_of_a_request_to_an_earlier_engine_opens_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        shell::restart_engine(&mut rt.state);
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn a_result_that_the_engine_refuses_does_not_open_and_the_app_says_why() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for why in ["The file was changed after it was made.", OLDER, UNKNOWN] {
            let mut rt = ready();
            click(&mut rt, "parts1");
            answer(&mut rt, 1, Err(EngineError::new("bad_request", why)));
            assert_eq!(shown(&rt), (0, true));
            assert_eq!(toasts(&rt), [format!("The parts could not be opened. {why}")]);
            assert_eq!(rt.state.speak.takes.len(), 1);
        }
    }

    #[test]
    fn a_result_whose_file_is_gone_leaves_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        let gone = EngineError::new("not_found", "This result is not there anymore.");
        answer(&mut rt, 1, Err(EngineError { reason: Some("result_gone".into()), ..gone }));
        assert_eq!(shown(&rt), (0, true));
        assert_eq!(toasts(&rt), ["That result's file was deleted, so it was removed from the list."]);
        assert!(rt.state.speak.takes.is_empty());
    }

    #[test]
    fn an_answer_that_comes_after_the_user_went_back_opens_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        click(&mut rt, "parts2");
        click(&mut rt, "parts-back");
        answer(&mut rt, 2, with_parts(5));
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn only_the_result_that_was_pressed_last_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        click(&mut rt, "parts2");
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (0, true));
        answer(&mut rt, 2, with_parts(5));
        assert_eq!(shown(&rt), (5, false));
    }

    /// The `sha256` of the result in every `parts.open` that the engine was sent, in their order.
    fn asked_to_open(rt: &Runtime<AppState>) -> Vec<&str> {
        let asked = rt.state.shell.asked.iter().flatten();
        let opens = asked.filter(|(method, _)| method == "parts.open");
        opens.map(|(_, open)| open["sha256"].as_str().unwrap()).collect()
    }

    #[test]
    fn a_result_pressed_again_before_the_engine_answers_is_asked_for_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        for _ in 0..3 {
            click(&mut rt, "parts1");
        }
        assert_eq!(asked_to_open(&rt), ["a1"]);
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (3, false));
    }

    #[test]
    fn a_press_on_another_result_asks_for_that_one_while_the_first_has_no_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        for key in ["parts1", "parts2", "parts1"] {
            click(&mut rt, key);
        }
        assert_eq!(asked_to_open(&rt), ["a1", "b2", "a1"]);
    }

    #[test]
    fn a_result_that_did_not_open_is_asked_for_again_when_it_is_pressed_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type End = fn(&mut Runtime<AppState>);
        let ends: [(&str, End); 2] = [
            ("an error", |rt| answer(rt, 1, Err(EngineError::new("internal", "Why.")))),
            ("another engine", |rt| {
                shell::restart_engine(&mut rt.state);
                shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
                redraw(rt);
            }),
        ];
        for (what, end) in ends {
            let mut rt = ready();
            click(&mut rt, "parts1");
            end(&mut rt);
            click(&mut rt, "parts1");
            assert_eq!(asked_to_open(&rt), ["a1", "a1"], "{what}");
        }
    }

    /// From the queue or a file.
    #[test]
    fn a_text_opened_in_speak_takes_the_place_of_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_text();
        speak::take_text(&mut rt.state, "Hi.");
        redraw(&mut rt);
        assert_eq!(shown(&rt), (0, true));
    }

    /// The user deletes the result of a card, and the engine answers with `id` that its file is gone.
    fn delete(rt: &mut Runtime<AppState>, card: u64, id: u64) {
        click(rt, &format!("trash-take{card}"));
        click(rt, &format!("trash-yes-take{card}"));
        answer(rt, id, Ok(json!({})));
    }

    #[test]
    fn the_text_comes_back_when_the_open_result_is_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        delete(&mut rt, 1, 2);
        assert_eq!(shown(&rt), (0, true));
        assert_eq!(toasts(&rt), Vec::<&str>::new());
    }

    #[test]
    fn the_parts_stay_when_another_result_is_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        delete(&mut rt, 2, 2);
        assert_eq!(shown(&rt), (3, false));
    }

    #[test]
    fn a_result_pressed_before_the_open_one_was_deleted_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        click(&mut rt, "parts2");
        delete(&mut rt, 1, 3);
        answer(&mut rt, 2, with_parts(5));
        assert_eq!(shown(&rt), (5, false));
    }

    #[test]
    fn a_result_deleted_before_its_parts_came_does_not_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        click(&mut rt, "parts1");
        delete(&mut rt, 1, 2);
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn a_refusal_for_a_result_that_was_not_pressed_last_says_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        click(&mut rt, "parts2");
        answer(&mut rt, 1, Err(EngineError::new("bad_request", UNKNOWN)));
        assert_eq!(toasts(&rt), Vec::<&str>::new());
    }

    #[test]
    fn without_an_engine_the_app_says_why_no_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(speak(json!({ "sha256": "a1", "parts": "ok" })));
        rt.state.shell.asked = None;
        click(&mut rt, "parts1");
        assert_eq!(shown(&rt), (0, true));
        assert_eq!(toasts(&rt), ["The parts could not be opened. The engine is not running. Press Retry above."]);
    }

    /// Made with other settings than those that Speak starts with. The engine keeps them as numbers of 32 bits.
    fn made_in_russian() -> Value {
        json!({
            "voice_id": "pro", "voice_name": "First take", "language": "ru", "segments": [{ "original": "Hello." }],
            "settings": {
                "model": "voxcpm", "accent": "own", "speed": 0.899_999_976_158_142_1,
                "expressiveness": 0.600_000_023_841_857_9, "voice_match": 0.5, "quality": "fast",
            },
        })
    }

    /// The same, with this in the place of some of its settings.
    fn made_with(settings: Value) -> Value {
        let mut record = made_in_russian();
        record["settings"].as_object_mut().unwrap().extend(settings.as_object().unwrap().clone());
        record
    }

    /// The parts of this result over a text in Speak. The user has the voices "My voice" and "Studio take", as `pro`.
    fn opened_over_speak(record: Value) -> Runtime<AppState> {
        let mut rt = ready();
        speak::demo_voice(&mut rt.state, true);
        speak::demo_models(&mut rt.state);
        redraw(&mut rt);
        open_record(&mut rt, record);
        rt
    }

    fn open_record(rt: &mut Runtime<AppState>, record: Value) {
        click(rt, "parts1");
        answer_last(rt, Ok(json!({ "path": "/o/a.wav", "sha256": "a1", "record": record })));
    }

    /// The lines of Style, each a name and to its right one value.
    fn settings(rt: &Runtime<AppState>) -> Vec<(String, String)> {
        let mut lines: Vec<(String, Vec<_>)> = Vec::new();
        for e in rt.elements().into_iter().filter(|e| e.path.contains("/style-panel/") && e.text.is_some()) {
            let line = e.path.rsplit_once('/').unwrap().0.to_owned();
            match lines.last_mut().filter(|(last, _)| *last == line) {
                Some((_, texts)) => texts.push(e),
                None => lines.push((line, vec![e])),
            }
        }
        let pair = |texts: Vec<rune::runtime::ElementInfo>| {
            let [name, value] = texts.try_into().ok()?;
            let ([x, y, w, h], [value_x, value_y, _, value_h]) = (name.rect, value.rect);
            // The captions under the language stand one above the other.
            if value_y >= y + h {
                return None;
            }
            assert!(x + w <= value_x && (y + h / 2.0 - value_y - value_h / 2.0).abs() < 1.0, "{name:?} {value:?}");
            Some((name.text.unwrap(), value.text.unwrap()))
        };
        lines.into_iter().filter_map(|(_, texts)| pair(texts)).collect()
    }

    fn setting(rt: &Runtime<AppState>, name: &str) -> Option<String> {
        settings(rt).into_iter().find(|(found, _)| found == name).map(|(_, value)| value)
    }

    #[test]
    fn style_has_a_line_for_each_setting_of_the_open_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened_over_speak(made_in_russian());
        let shown = settings(&rt);
        let shown: Vec<_> = shown.iter().map(|(name, value)| (name.as_str(), value.as_str())).collect();
        assert_eq!(
            shown,
            [
                ("Voice", "Studio take"),
                ("Language", "Russian"),
                ("Model", "VoxCPM2"),
                ("Speed", "0.90×"),
                ("Expressiveness", "0.60"),
                ("Voice match", "0.50"),
                ("Quality", "Fast"),
            ]
        );
    }

    #[test]
    fn the_language_of_the_result_starts_with_a_capital() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened_over_speak(made_in_russian());
        crate::i18n::set_for_thread(Lang::Uk);
        redraw(&mut rt);
        assert_eq!(setting(&rt, "Мова").as_deref(), Some("Російська"));
    }

    #[test]
    fn a_setting_that_the_record_does_not_have_has_no_line() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut missing = made_in_russian();
        missing["settings"] = json!({ "model": "voxcpm" });
        missing.as_object_mut().unwrap().retain(|key, _| !key.starts_with("voice"));
        let mut damaged =
            made_with(json!({ "speed": "1", "expressiveness": null, "voice_match": [], "quality": 1, "accent": {} }));
        (damaged["voice_id"], damaged["voice_name"]) = (json!("gone"), json!(1));
        for record in [missing, damaged] {
            let names: Vec<_> = settings(&opened_over_speak(record)).into_iter().map(|(name, _)| name).collect();
            assert_eq!(names, ["Language", "Model"]);
        }
    }

    #[test]
    fn a_voice_that_is_gone_has_the_name_that_it_had() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut record = made_in_russian();
        record["voice_id"] = json!("gone");
        assert_eq!(setting(&opened_over_speak(record), "Voice").as_deref(), Some("First take"));
    }

    #[test]
    fn a_setting_that_this_app_does_not_know_shows_its_recorded_name() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut record = made_with(json!({ "model": "newer", "accent": "native-uk", "quality": "finest" }));
        record["language"] = json!("en");
        let rt = opened_over_speak(record);
        let shown = ["Model", "Accent", "Quality"].map(|name| setting(&rt, name).unwrap());
        assert_eq!(shown, ["newer", "native-uk", "finest"]);
    }

    #[test]
    fn the_accent_has_a_line_only_where_style_offers_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (language, model, voice, accent, shown) in [
            ("en", "omnivoice", "me", "native-us", Some("Native (American)")),
            ("en", "omnivoice", "me", "own", Some("Like my recordings")),
            ("en", "omnivoice", "gone", "own", Some("Like my recordings")),
            ("en", "omnivoice", "pro", "own", None),
            ("en", "zonos", "me", "own", None),
            ("ru", "omnivoice", "me", "own", None),
        ] {
            let mut record = made_with(json!({ "model": model, "accent": accent }));
            (record["language"], record["voice_id"]) = (json!(language), json!(voice));
            let mut rt = opened_over_speak(record);
            // The other one, "pro", has a clip in English.
            rt.state.shell.voices[0].language = "uk".into();
            redraw(&mut rt);
            assert_eq!(setting(&rt, "Accent").as_deref(), shown, "{language} {model} {voice} {accent}");
        }
    }

    #[test]
    fn exact_stress_has_a_line_only_where_style_offers_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (language, model, installed, shown) in [
            ("uk", "holos", true, Some("On")),
            ("uk", "holos", false, Some("On")),
            ("uk", "omnivoice", true, Some("Off")),
            ("uk", "omnivoice", false, None),
            ("uk", "zonos", true, None),
            ("ru", "omnivoice", true, None),
        ] {
            let mut record = made_with(json!({ "model": model }));
            record["language"] = json!(language);
            let mut rt = opened_over_speak(record);
            rt.state.shell.components = Some(if installed { vec!["ukrainian".into()] } else { Vec::new() });
            redraw(&mut rt);
            let line = setting(&rt, "Exact Ukrainian stress");
            assert_eq!(line.as_deref(), shown, "{language} {model} {installed}");
        }
    }

    #[test]
    fn style_says_why_the_settings_of_a_result_stay_as_they_are() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = opened_over_speak(made_in_russian());
        assert_eq!(
            text_of(&rt, "style-locked").as_deref(),
            Some("As this result was made, so that new takes match the rest.")
        );
    }

    /// What in Style takes the focus, or can be pressed or moved, as a screen reader is told.
    fn controls(rt: &Runtime<AppState>) -> Vec<Value> {
        let mut nodes = vec![node(rt, "style-panel").expect("Style")];
        let mut found = Vec::new();
        while let Some(node) = nodes.pop() {
            nodes.extend(node["children"].as_array().into_iter().flatten().cloned());
            if node["actions"].as_array().into_iter().flatten().any(|action| action != "scroll-into-view") {
                found.push(node["key"].clone());
            }
        }
        let focusable = rt.elements().into_iter().filter(|e| e.path.contains("/style-panel/") && e.focusable);
        found.extend(focusable.map(|e| json!(e.key)));
        found
    }

    #[test]
    fn the_settings_of_a_result_are_no_controls() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened_over_speak(made_in_russian());
        assert_eq!(controls(&rt), Vec::<Value>::new());
        click(&mut rt, "parts-back");
        assert!(controls(&rt).contains(&json!("speed-hit")));
    }

    /// The texts of Style that are about word stress.
    fn stress_captions(rt: &Runtime<AppState>) -> Vec<String> {
        let texts = rt.elements().into_iter().filter(|e| e.path.contains("/style-panel/")).filter_map(|e| e.text);
        texts.filter(|text| text.contains("stress")).collect()
    }

    /// The texts of Style between the line of the language and that of the model.
    fn under_the_language(record: Value) -> Vec<String> {
        let rt = opened_over_speak(record);
        let texts = rt.elements().into_iter().filter(|e| e.path.contains("/style-panel/")).filter_map(|e| e.text);
        let texts: Vec<_> = texts.collect();
        let at = |name: &str| texts.iter().position(|text| text == name).expect("a line of Style");
        texts[at("Language") + 2..at("Model")].to_vec()
    }

    #[test]
    fn the_stress_hint_and_the_action_line_of_the_result_stand_under_its_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (language, word) in [("ru", "м+ука"), ("uk", "співак+ом"), ("be", "з+амак")] {
            let mut record = made_in_russian();
            record["language"] = json!(language);
            let hint = tf("speak.stress_hint", &[("word", &word)]);
            let action = tf("speak.stress_action", &[("keys", &stress::stress_keys(AppState::default().platform))]);
            assert_eq!(under_the_language(record), [hint, action], "{language}");
        }
    }

    #[test]
    fn the_caption_of_the_exact_stress_stands_under_the_language_of_a_result_of_holostts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut record = made_with(json!({ "model": "holos" }));
        record["language"] = json!("uk");
        assert_eq!(under_the_language(record)[0], t("speak.stress_exact"));
    }

    #[test]
    fn the_hints_for_the_hidden_text_are_gone_from_style() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut record = made_in_russian();
        record["language"] = json!("en");
        let mut rt = opened_over_speak(record);
        speak::set_language(&mut rt.state, "ru");
        redraw(&mut rt);
        assert_eq!(stress_captions(&rt), Vec::<String>::new());
        click(&mut rt, "parts-back");
        assert_eq!(stress_captions(&rt).len(), 2);
    }

    /// The Style of a book, and that of Redub, is not that of the text which the parts hide.
    #[test]
    fn only_the_style_of_the_text_shows_the_settings_of_the_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for elsewhere in [crate::ui::book::scene_imported as fn(&mut AppState), |s| s.screen = Screen::Redub] {
            let mut rt = opened_over_speak(made_in_russian());
            elsewhere(&mut rt.state);
            redraw(&mut rt);
            assert_eq!((shown(&rt).0, text_of(&rt, "style-locked")), (0, None));
            assert!(controls(&rt).contains(&json!("speed-hit")));
        }
    }

    /// Speak with other settings than those it starts with. Its voice has no clip in English, so an accent is offered.
    fn over_other_settings() -> Runtime<AppState> {
        let mut rt = ready();
        let s = &mut rt.state;
        speak::demo_voice(s, true);
        speak::demo_models(s);
        s.shell.voices[0].language = "uk".into();
        s.speak.languages.insert("me".into(), "en".into());
        s.speak.model = "omnivoice".into();
        s.speak.native_voice = NativeVoice::Male;
        (s.speak.speed, s.speak.expressiveness, s.speak.voice_match) = (1.2, 0.55, 0.45);
        s.speak.quality = Quality::Fast;
        // With all of them the first result is under the bottom of the usual window.
        rt.set_viewport((1320.0, 1000.0), 1.0);
        redraw(&mut rt);
        rt
    }

    /// Nothing on the screen moves anymore.
    fn at_rest(rt: &mut Runtime<AppState>) {
        assert!((0..40).any(|_| !rt.frame(0.1)));
    }

    #[test]
    fn speaks_own_settings_come_back_from_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_other_settings();
        at_rest(&mut rt);
        let own = node(&rt, "style-panel");
        open_record(&mut rt, made_in_russian());
        assert_ne!(node(&rt, "style-panel"), own);
        click(&mut rt, "parts-back");
        at_rest(&mut rt);
        assert_eq!(node(&rt, "style-panel"), own);
        assert_eq!(text_of(&rt, "speak-model-chip-name").as_deref(), Some("OmniVoice"));
        for (slider, value) in [("speed", "1.20×"), ("expr", "0.55"), ("match", "0.45")] {
            assert!(words(&rt, slider).contains(&value.to_owned()), "{slider}");
        }
    }

    #[test]
    fn to_look_at_the_settings_of_a_result_saves_none() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_other_settings();
        open_record(&mut rt, made_in_russian());
        rest(&mut rt, 60.0);
        click(&mut rt, "parts-back");
        rest(&mut rt, 60.0);
        assert!(!speak::has_unsaved_settings(&rt.state));
    }

    #[test]
    fn a_menu_of_speaks_settings_closes_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (opener, menu) in [
            ("speak-model-chip", "speak-model-menu"),
            ("voice-pill", "voice-menu"),
            ("speak-lang-chip", "lang-menu"),
            ("speak-marks", "speak-marks-menu-panel"),
        ] {
            let mut rt = over_other_settings();
            click(&mut rt, "parts1");
            click(&mut rt, opener);
            let is_open =
                |rt: &Runtime<AppState>| rt.elements().iter().any(|e| !e.exiting && e.key.as_deref() == Some(menu));
            assert!(is_open(&rt), "{menu}");
            answer_last(&mut rt, with_parts(3));
            assert!(!is_open(&rt), "{menu}");
            click(&mut rt, "parts-back");
            assert!(!is_open(&rt), "{menu}");
        }
    }

    /// Redub has its own Style, and the user can go there before the engine answers.
    #[test]
    fn a_menu_on_another_screen_stays_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_other_settings();
        click(&mut rt, "parts1");
        shell::set_screen(&mut rt.state, Screen::Redub);
        rt.state.speak.model_menu = true;
        answer_last(&mut rt, with_parts(3));
        assert!(rt.state.speak.model_menu);
    }
}
