//! Normox writes numbers, dates and units as words. In Speak it changes the text or only highlights the places, whose
//! words are then spoken; Book and Edit have a switch, and the engine changes only what is spoken.

use super::cloud::chooser::{self, Pressed};
use super::components::{Tone, glass_edge, glass_panel, icon_el, icons, menu_panel, segmented_fill, switch};
use super::parts;
use super::shell::{self, EngineStatus};
use super::speak;
use super::textbox::{BoxOf, Reading, TextBox};
use super::theme::{Palette, motion, ty};
use crate::engine::EngineMsg;
use crate::i18n::{t, tf, tn};
use crate::state::{AppState, Screen};
use rune::{Align, Cx, El, Icon, Link, Side, Span, TextEdit, Transition, col, el, icon, row, text};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::ops::Range;

const SETTING: &str = "normox";
const LIVE_SETTING: &str = "normox_live";
/// How long the text rests before what was typed is read.
const REST_S: f64 = 1.0;
/// How long a selection rests before its buttons show.
const SELECTED_S: f64 = 0.25;
/// So far the parts can scroll below the menu of a place.
const SCROLLED: f32 = 4.0;
/// Texts whose marks undo and redo can bring back.
const PAST: usize = 32;
/// Rune drops its oldest undo steps after so many, or after about so many bytes of them.
const UNDO_STEPS: usize = 128;
const UNDO_BYTES: usize = 1_000_000;
static LOGO: Icon = Icon::svg("normox", include_str!("../../assets/normox.svg"));

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum How {
    Replace,
    Highlight,
}

/// A place in the text. It holds `said` or an edit of it, or `was`: then it is highlighted and `said` is spoken, or
/// was brought back and is left alone.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
struct Mark {
    at: Range<usize>,
    was: String,
    said: String,
    /// Where Normox was not sure: its own reading, then the others. Empty for a sure one.
    #[serde(default)]
    readings: Vec<String>,
    /// The user has chosen among the readings.
    #[serde(default)]
    settled: bool,
    #[serde(default)]
    lit: bool,
}

#[derive(Clone, Copy, Debug)]
struct Menu {
    mark: usize,
    /// The pressed word's line box in window points.
    rect: [f32; 4],
    /// Where the press left the caret: the menu goes when it moves.
    caret: Option<(usize, usize)>,
    /// How far the parts were scrolled: it does not go along with its word.
    scrolled: f32,
}

#[derive(Deserialize)]
struct Piece {
    text: String,
    was: Option<String>,
    sure: Option<bool>,
    #[serde(default)]
    others: Vec<String>,
}

struct Ask {
    id: u64,
    how: How,
    /// The language, the text that was sent, and the whole lines that it is.
    lang: String,
    sent: String,
    lines: Range<usize>,
    /// Only the places in this part are changed.
    part: Option<Range<usize>>,
    /// The part of the text that changed since it was sent.
    since: Option<Range<usize>>,
    /// Asked while typing, not by a press.
    live: bool,
    /// What was pressed waits for the answer.
    then: Option<Then>,
    /// The answer was for the text from before an edit: it is asked for again once no parts hide the text.
    again: bool,
}

/// A press that goes on after the answer.
enum Then {
    Generate(Pressed),
    /// In the open part.
    MakeAgain,
}

impl Then {
    fn is_for_cloud(&self) -> bool {
        matches!(self, Then::Generate(pressed) if pressed.is_for_cloud())
    }
}

impl Ask {
    fn live(how: How, lines: Range<usize>) -> Ask {
        let (lang, sent) = (String::new(), String::new());
        Ask { id: 0, how, lang, sent, lines, part: None, since: None, live: true, then: None, again: false }
    }
}

/// Places of a text that an edit rewrote, in order: where each was and where it is now.
type Moves = Vec<(Range<usize>, Range<usize>)>;

/// An edit that `edit` cannot tell from the two texts: undo and redo go the same way.
struct Rewrite {
    from: String,
    to: String,
    /// None: another text took the place of this one.
    places: Option<Moves>,
}

/// The marks of a text at one place in the history of its edits: the same letters typed again are at another one.
struct Past {
    text: String,
    undos: usize,
    marks: Vec<Mark>,
}

/// A change that left the text as it was, for undo and redo.
struct Step {
    text: String,
    undos: usize,
    before: Vec<Mark>,
    after: Vec<Mark>,
}

#[derive(Default)]
struct Selected {
    range: (usize, usize),
    since: f64,
    /// Closed with Escape.
    closed: bool,
    /// Asked for with a right click.
    pressed: bool,
    rested: bool,
}

pub struct Normox {
    /// For Book and Edit.
    pub on: bool,
    /// What happens to a text while it is typed.
    live: Option<How>,
    /// The engine downloads the models.
    fetch: Option<Fetch>,
    /// The switch was turned on: the models are fetched before a job needs them.
    fetch_req: Option<u64>,
}

/// What Normox keeps of one text box.
#[derive(Default)]
pub struct Places {
    ask: Option<Ask>,
    marks: Vec<Mark>,
    /// The text that `marks` are places of.
    seen: String,
    /// How many undo steps led to it.
    undos: usize,
    /// The bytes of all edits.
    edited: usize,
    /// The part of `seen` that changed since the text was read. It is not asked about again by itself without one.
    unread: Option<Range<usize>>,
    /// The text that Normox has read to the last line, and in which language. Only this one is sent to the cloud.
    whole: Option<(String, String)>,
    changed: f64,
    past: Vec<Past>,
    done: Vec<Step>,
    undone: Vec<Step>,
    rewrites: Vec<Rewrite>,
    /// Marks changed that the file beside the text does not have yet.
    unsaved: bool,
    /// A press for the cloud waited for an answer that is of no use now, and the user was not told yet.
    has_lost: bool,
    menu: Option<Menu>,
    selected: Selected,
}

#[derive(Clone, Copy, Debug, PartialEq, Deserialize)]
struct Fetch {
    pct: u8,
    /// None were there before.
    first: bool,
}

impl Fetch {
    fn label(self) -> String {
        let pct = self.pct.to_string();
        if self.first { tf("normox.downloading", &[("pct", &pct)]) } else { tf("normox.updating", &[("pct", &pct)]) }
    }
}

/// The download of the models, as words and as a share, while there is one.
pub(super) fn fetching(s: &AppState) -> Option<(String, f32)> {
    s.normox.fetch.map(|f| (f.label(), f32::from(f.pct) / 100.0))
}

impl Default for Normox {
    fn default() -> Self {
        let live = super::onboarding::setting(LIVE_SETTING);
        Normox {
            on: super::onboarding::setting(SETTING).and_then(|v| v.as_bool()).unwrap_or(false),
            live: match live.as_ref().and_then(|v| v.as_str()) {
                Some("replace") => Some(How::Replace),
                Some("highlight") => Some(How::Highlight),
                _ => None,
            },
            fetch: None,
            fetch_req: None,
        }
    }
}

fn reads(s: &AppState, lang: &str) -> bool {
    s.shell.normox_languages.iter().any(|l| l == lang)
}

/// For a request that speaks `lang`.
pub fn wanted(s: &AppState, lang: &str) -> bool {
    s.normox.on && reads(s, lang)
}

/// What changed between two texts: the bytes of `old` and those of `new` in their place.
fn edit(old: &str, new: &str) -> (Range<usize>, Range<usize>) {
    let head: usize = old.chars().zip(new.chars()).take_while(|(a, b)| a == b).map(|(a, _)| a.len_utf8()).sum();
    let tail: usize = old[head..]
        .chars()
        .rev()
        .zip(new[head..].chars().rev())
        .take_while(|(a, b)| a == b)
        .map(|(a, _)| a.len_utf8())
        .sum();
    (head..old.len() - tail, head..new.len() - tail)
}

/// Where the byte at `x` goes when `places` are rewritten: one inside a place goes to that place's start, or its end.
fn carried(places: &[(Range<usize>, Range<usize>)], x: usize, end: bool) -> usize {
    match places.iter().rev().find(|(old, _)| old.end <= x || old.start < x) {
        None => x,
        Some((old, new)) if old.end <= x => new.end + (x - old.end),
        Some((_, new)) if end => new.end,
        Some((_, new)) => new.start,
    }
}

/// The marks after `new` took the place of `old`: an edit inside a marked place, or of letters at its end, belongs to
/// it; one across its edge removes the mark, and so does any edit of a place that holds what was typed.
fn moved(marks: &[Mark], old: &Range<usize>, new: &Range<usize>, before: &str, text: &str) -> Vec<Mark> {
    let shift = |at: usize| at + new.end - old.end;
    let typed = &text[new.clone()];
    let word = !typed.is_empty() && typed.chars().all(|c| c.is_alphanumeric() || c == '\u{301}');
    marks
        .iter()
        .filter_map(|m| {
            let at = if old.end <= m.at.start {
                shift(m.at.start)..shift(m.at.end)
            } else if old.start > m.at.end || (old.start == m.at.end && !word) {
                m.at.clone()
            } else if old.start >= m.at.start && old.end <= m.at.end {
                m.at.start..shift(m.at.end)
            } else {
                return None;
            };
            let kept = before[m.at.clone()] != m.was || text[at.clone()] == m.was;
            (!at.is_empty() && kept).then(|| Mark { at, ..m.clone() })
        })
        .collect()
}

fn meet(a: &Range<usize>, b: &Range<usize>) -> bool {
    a.start < b.end && b.start < a.end
}

/// The written word that words at a place without letters are said with: the next one, or the last one of the text.
fn beside(text: &str, at: &Range<usize>) -> Range<usize> {
    let word = |c: char| !c.is_whitespace();
    let (before, after) = (&text[..at.start], &text[at.start..]);
    let next = text[at.end..].trim_start();
    let start = if next.is_empty() {
        before.trim_end().trim_end_matches(word).len()
    } else if after.starts_with(word) {
        before.trim_end_matches(word).len()
    } else {
        at.start
    };
    start..text.len() - next.trim_start_matches(word).len()
}

/// The whole lines around a part.
fn lines(text: &str, part: &Range<usize>) -> Range<usize> {
    let start = text[..part.start].rfind('\n').map_or(0, |i| i + 1);
    start..text[part.end..].find('\n').map_or(text.len(), |i| part.end + i)
}

impl Places {
    /// With the places highlighted that `pieces` have said in another way, as far as they are pieces of `text`.
    pub fn of_pieces(text: &str, pieces: Option<&Value>) -> Self {
        let mut pieces: Vec<Piece> = pieces.and_then(|p| Vec::deserialize(p).ok()).unwrap_or_default();
        let (mut written, mut ats) = (String::new(), Vec::new());
        for p in &mut pieces {
            p.was.take_if(|was| *was == p.text);
            let start = written.len();
            written.push_str(p.was.as_ref().unwrap_or(&p.text));
            ats.push(start..written.len());
        }
        if written != text {
            ats.clear();
        }
        let mut places: Vec<Range<usize>> = Vec::new();
        for (_, at) in pieces.iter().zip(&ats).filter(|(p, _)| p.was.is_some()) {
            let mut place = if text[at.clone()].trim().is_empty() { beside(text, at) } else { at.clone() };
            while let Some(last) = places.pop_if(|last| last.end > place.start) {
                place = last.start.min(place.start)..last.end.max(place.end);
            }
            places.push(place);
        }
        places.retain(|place| !text[place.clone()].trim().is_empty());
        let marks = places.into_iter().map(|place| {
            let inside = |x: usize| x.clamp(place.start, place.end);
            let mut said = String::new();
            for (p, at) in pieces.iter().zip(&ats) {
                if p.was.is_none() {
                    said.push_str(&text[inside(at.start)..inside(at.end)]);
                } else if place.contains(&at.start) || (at.start == text.len() && place.end == text.len()) {
                    said.push_str(&p.text);
                }
            }
            let same = text[place.clone()].chars().zip(said.chars()).take_while(|(a, b)| a == b && a.is_whitespace());
            let gap: usize = same.map(|(a, _)| a.len_utf8()).sum();
            let at = place.start + gap..place.end;
            let was = text[at.clone()].to_owned();
            Mark { at, was, said: said.split_off(gap), readings: Vec::new(), settled: true, lit: true }
        });
        Places { marks: marks.collect(), seen: text.to_owned(), ..Places::default() }
    }

    /// The box leaves the screen for good or for a while: an answer still on its way is dropped.
    pub fn put_away(&mut self) {
        (self.ask, self.menu, self.selected) = (None, None, Selected::default());
    }

    /// The text was sent as it stands: nothing reads it anymore.
    pub fn sent(&mut self) {
        self.put_away();
        self.unread = None;
    }

    /// Generate, or Make again in the part, was pressed and waits for an answer.
    pub fn waits(&self) -> bool {
        self.ask.as_ref().is_some_and(|ask| ask.then.is_some())
    }

    #[cfg(test)]
    pub fn has_menu(&self) -> bool {
        self.menu.is_some()
    }

    /// The box is on the screen again since `now`: the text rests from here on before it is read.
    pub fn shown_at(&mut self, now: f64) {
        self.changed = now;
    }

    /// Brought up to the text, which rests since `now` when that is another one.
    pub fn follow_at(&mut self, edit: &TextEdit, now: f64) -> bool {
        let followed = self.follow(edit);
        if followed {
            self.changed = now;
        }
        followed
    }

    /// Keeps the marks on their words while the text is edited.
    fn follow(&mut self, edit: &TextEdit) -> bool {
        self.track(edit, false)
    }

    /// `step`: undo or redo made this text.
    fn track(&mut self, input: &TextEdit, step: bool) -> bool {
        let text = &input.text;
        if self.seen == *text {
            self.count(input, 0);
            return false;
        }
        let before = std::mem::replace(&mut self.seen, text.clone());
        let (old, new) = edit(&before, text);
        let undos_before = self.count(input, if step { 0 } else { old.len() + new.len() });
        let undos = self.undos;
        let edited = vec![(old.clone(), new.clone())];
        for changed in self.ask.iter_mut().map(|ask| &mut ask.since).chain([&mut self.unread]) {
            *changed = Some(changed.take().map_or(new.clone(), |part| {
                new.start.min(carried(&edited, part.start, false))..new.end.max(carried(&edited, part.end, true))
            }));
        }
        let places = self.rewritten(&before, text).unwrap_or(Some(edited));
        // The same text typed again is a new one: only a step or an opened text brings its marks back.
        let kept = step || places.is_none();
        if let Some(part) = self.ask.as_mut().and_then(|ask| ask.part.as_mut()) {
            match places {
                Some(places) => *part = carried(&places, part.start, false)..carried(&places, part.end, true),
                // The part was of the other text.
                None => self.has_lost |= self.drops_paid(),
            }
        }
        let moved = moved(&self.marks, &old, &new, &before, text);
        if moved.len() < self.marks.len() {
            // The same text may come back without the words of its highlighted places.
            self.whole = None;
        }
        let there = |past: &&Past| kept && past.text == *text && (past.undos == undos || !step);
        let marks = match self.past.iter().rev().find(there) {
            Some(past) => past.marks.clone(),
            None => moved,
        };
        if !step {
            // Redo does not lead there anymore.
            self.undone.clear();
            self.past.retain(|past| past.undos <= undos_before);
        }
        if marks.len() < self.marks.len() {
            self.keep(before, undos_before, self.marks.clone());
        }
        self.marks = marks;
        self.menu = None;
        true
    }

    /// Counts the undo steps after an edit of so many bytes, and gives their number before it. Once Rune may have
    /// dropped some, all of them count as 0: the text alone tells its marks then.
    fn count(&mut self, input: &TextEdit, edited: usize) -> usize {
        self.edited += edited;
        let undos = input.history_len().0;
        if undos < UNDO_STEPS && self.edited < UNDO_BYTES {
            return std::mem::replace(&mut self.undos, undos);
        }
        self.edited = UNDO_BYTES;
        self.undos = 0;
        self.past.iter_mut().for_each(|past| past.undos = 0);
        self.done.iter_mut().chain(&mut self.undone).for_each(|step| step.undos = 0);
        0
    }

    /// The places of the last rewrite that took `before` to `text`, or back.
    fn rewritten(&self, before: &str, text: &str) -> Option<Option<Moves>> {
        let back = |places: &Moves| places.iter().map(|(from, to)| (to.clone(), from.clone())).collect();
        self.rewrites.iter().rev().find_map(|r| {
            if r.from == before && r.to == text {
                Some(r.places.clone())
            } else if r.to == before && r.from == text {
                Some(r.places.as_ref().map(back))
            } else {
                None
            }
        })
    }

    /// Forgets the question. True when a press for the cloud waited for its answer.
    fn drops_paid(&mut self) -> bool {
        self.ask.take().and_then(|ask| ask.then).is_some_and(|then| then.is_for_cloud())
    }

    fn rewrote(&mut self, from: String, to: String, places: Option<Moves>) {
        if self.rewrites.len() == PAST {
            self.rewrites.remove(0);
        }
        self.rewrites.push(Rewrite { from, to, places });
    }

    fn keep(&mut self, text: String, undos: usize, marks: Vec<Mark>) {
        self.past.retain(|past| past.text != text || past.undos != undos);
        if self.past.len() == PAST {
            self.past.remove(0);
        }
        self.past.push(Past { text, undos, marks });
    }

    /// The marks with their text, kept beside the text for the next start.
    pub fn saved(&self) -> Option<String> {
        (!self.marks.is_empty()).then(|| json!({ "text": self.seen, "marks": self.marks }).to_string())
    }

    pub fn take_unsaved(&mut self) -> bool {
        std::mem::take(&mut self.unsaved)
    }

    pub fn restore(&mut self, saved: &str, text: &str) {
        #[derive(Deserialize)]
        struct Saved {
            text: String,
            marks: Vec<Mark>,
        }
        let Ok(saved) = serde_json::from_str::<Saved>(saved) else { return };
        let mut end = 0;
        let fits = saved.marks.iter().all(|m| {
            let ok = m.at.start >= end && text.get(m.at.clone()).is_some_and(|t| !t.is_empty());
            end = m.at.end;
            ok
        });
        if saved.text == text && fits {
            self.unread = Some(0..text.len());
            self.seen = saved.text;
            self.marks = saved.marks;
        }
    }

    /// With these lines read in `lang`, all of the text is: what was read before differs from it only in them.
    fn completes(&self, read: &Range<usize>, lang: &str) -> bool {
        let before = self.whole.as_ref().filter(|(_, of)| of == lang).map_or("", |(text, _)| text);
        let (_, new) = edit(before, &self.seen);
        let new = lines(&self.seen, &new);
        read.start <= new.start && new.end <= read.end
    }

    /// The place holds what was typed and is spoken so.
    fn back(&self, m: &Mark) -> bool {
        !m.lit && self.seen[m.at.clone()] == m.was
    }

    fn unsure(&self, m: &Mark) -> bool {
        let own = m.readings.first().is_some_and(|own| m.lit || self.seen[m.at.clone()] == *own);
        own && !m.settled
    }

    /// Nobody has touched the place since Normox changed it: it may be read again with what is typed after it.
    fn open(&self, m: &Mark) -> bool {
        !m.settled && (m.lit || self.seen[m.at.clone()] == m.said)
    }

    /// A mark only partly in these lines: `source` cannot read them.
    fn cut(&self, lines: &Range<usize>) -> Option<&Mark> {
        self.marks.iter().find(|m| meet(&m.at, lines) && (m.at.start < lines.start || m.at.end > lines.end))
    }

    /// The whole lines around a part, and around the places they cut: a line break typed inside one belongs to it.
    fn around(&self, part: &Range<usize>) -> Range<usize> {
        let mut all = lines(&self.seen, part);
        while let Some(m) = self.cut(&all) {
            all = lines(&self.seen, &(all.start.min(m.at.start)..all.end.max(m.at.end)));
        }
        all
    }

    /// The lines as they were typed, with the places of the marks in them and of each mark's number.
    fn source(&self, lines: &Range<usize>) -> (String, Vec<(Range<usize>, usize)>) {
        let (mut out, mut places, mut from) = (String::new(), Vec::new(), lines.start);
        for (i, m) in self.marks.iter().enumerate().filter(|(_, m)| meet(&m.at, lines)) {
            out.push_str(&self.seen[from..m.at.start]);
            let start = out.len();
            out.push_str(if self.open(m) { &m.was } else { &self.seen[m.at.clone()] });
            places.push((start..out.len(), i));
            from = m.at.end;
        }
        out.push_str(&self.seen[from..lines.end]);
        (out, places)
    }

    fn in_part(&self, part: Option<&Range<usize>>) -> Vec<Mark> {
        self.marks.iter().filter(|m| part.is_none_or(|part| meet(&m.at, part))).cloned().collect()
    }

    /// Puts the marks into the text as one undo step: `at` is where each goes now, and the words go there unless it
    /// is highlighted. `back` brings back what was typed instead. Marks they lie on go away. `live`: the text is
    /// changed while it is typed.
    fn put(&mut self, edit: &mut TextEdit, mut marks: Vec<Mark>, back: bool, live: bool) {
        if marks.is_empty() {
            return;
        }
        marks.sort_by_key(|m| m.at.start);
        let (text, before) = (self.seen.clone(), self.marks.clone());
        let mut undone = before.clone();
        if live {
            // What is undone is not changed again by itself.
            undone.extend(
                marks
                    .iter()
                    .filter(|m| !before.iter().any(|b| meet(&b.at, &m.at)))
                    .map(|m| Mark { lit: false, ..m.clone() }),
            );
            undone.sort_by_key(|m| m.at.start);
        }
        let words = |m: &Mark| if back || m.lit { m.was.clone() } else { m.said.clone() };
        let (mut grown, mut shrunk) = (0, 0);
        let places: Moves = marks
            .iter()
            .map(|m| {
                let (start, len) = (m.at.start + grown - shrunk, words(m).len());
                (grown, shrunk) = (grown + len, shrunk + m.at.len());
                (m.at.clone(), start..start + len)
            })
            .collect();
        let to = |x: usize, inside_end: bool| carried(&places, x, inside_end);
        let (anchor, focus) = (edit.anchor, edit.focus);
        if marks.iter().any(|m| self.seen[m.at.clone()] != words(m)) {
            edit.undo_group(|edit| {
                for m in marks.iter().rev() {
                    edit.set_selection(m.at.start, m.at.end);
                    edit.insert(&words(m));
                }
            });
            edit.set_selection(to(anchor, anchor >= focus), to(focus, focus >= anchor));
            let asked = self.ask.iter_mut().flat_map(|ask| [&mut ask.part, &mut ask.since]);
            for part in asked.chain([&mut self.unread]).flatten() {
                *part = to(part.start, false)..to(part.end, true);
            }
        } else {
            // What is typed next is a step of its own, or undo would go past this one.
            edit.break_history_group();
        }
        let mut now: Vec<Mark> = before
            .into_iter()
            .filter(|b| !marks.iter().any(|m| meet(&b.at, &m.at)))
            .map(|b| Mark { at: to(b.at.start, false)..to(b.at.end, false), ..b })
            .collect();
        // A place brought back is left alone only by what changes the text while it is typed.
        if !back || live {
            now.extend(marks.iter().map(|m| {
                let start = to(m.at.start, false);
                Mark { at: start..start + words(m).len(), lit: m.lit && !back, ..m.clone() }
            }));
            now.retain(|m| !m.at.is_empty());
            now.sort_by_key(|m| m.at.start);
        }
        self.seen.clone_from(&edit.text);
        let undos = self.count(edit, if self.seen == text { 0 } else { text.len() + self.seen.len() });
        if self.seen != text {
            self.rewrote(text.clone(), self.seen.clone(), Some(places));
        }
        self.keep(text.clone(), undos, undone.clone());
        self.keep(self.seen.clone(), self.undos, now.clone());
        if self.seen == text {
            self.done.push(Step { text, undos, before: undone, after: now.clone() });
        }
        self.undone.clear();
        self.marks = now;
        self.menu = None;
        self.unsaved = true;
    }

    /// What an answer about `lines` changes. A place that has a mark already is changed only when it is read
    /// differently now, or by a press.
    fn found(&self, lines: &Range<usize>, pieces: Vec<Piece>, ask: &Ask) -> Vec<Mark> {
        let (source, places) = self.source(lines);
        let now = |x: usize| {
            let mut at = lines.start + x;
            for (was, i) in places.iter().filter(|(was, _)| was.end <= x) {
                at = at + self.marks[*i].at.len() - was.len();
            }
            at
        };
        let lit = ask.how == How::Highlight;
        let mut out = Vec::new();
        if !ask.live {
            out = self.in_part(ask.part.as_ref());
            out.retain(|m| m.lit != lit || self.back(m));
            for m in &mut out {
                if self.seen[m.at.clone()] != m.was {
                    m.said = self.seen[m.at.clone()].to_owned();
                }
                m.lit = lit;
            }
        }
        let mut end = 0;
        for p in pieces {
            let start = end;
            end += p.was.as_ref().unwrap_or(&p.text).len();
            let Some(was) = p.was else { continue };
            let there: Vec<_> = places.iter().filter(|(at, _)| meet(at, &(start..end))).collect();
            let known = there.iter().any(|(at, i)| *at == (start..end) && self.marks[*i].said == p.text);
            let fixed = there.iter().any(|(at, i)| !self.open(&self.marks[*i]) || at.start < start || at.end > end);
            let at = now(start)..now(end);
            if known || fixed || ask.part.as_ref().is_some_and(|part| !meet(part, &at)) {
                continue;
            }
            let readings = if p.sure == Some(false) { [vec![p.text.clone()], p.others].concat() } else { Vec::new() };
            out.retain(|m| !meet(&m.at, &at));
            debug_assert_eq!(source[start..end], was);
            out.push(Mark { at, was, said: p.text, readings, settled: false, lit });
        }
        out
    }

    /// Takes a reading for a place, also the one that stands there.
    fn choose(&mut self, edit: &mut TextEdit, i: usize, reading: &str, live: bool) {
        let m = Mark { said: reading.to_owned(), settled: true, ..self.marks[i].clone() };
        self.put(edit, vec![m], false, live);
    }

    /// The text without its outer white space, in pieces as `text.normox` answers them, when places are highlighted.
    pub fn pieces(&self, text: &str) -> Option<Vec<Value>> {
        self.pieces_of(text, text.trim())
    }

    /// The same for `trimmed`, which is `text` without white space at its ends.
    pub fn pieces_of(&self, text: &str, trimmed: &str) -> Option<Vec<Value>> {
        let start = text.find(trimmed)?;
        let end = start + trimmed.len();
        let mut out = Vec::new();
        let mut from = start;
        for m in self.marks.iter().filter(|m| m.lit && self.seen == text) {
            let at = m.at.start.clamp(start, end)..m.at.end.clamp(start, end);
            out.push(json!({ "text": &text[from..at.start] }));
            out.push(json!({ "text": m.said, "was": &text[at.clone()] }));
            from = at.end;
        }
        (!out.is_empty()).then(|| {
            out.push(json!({ "text": &text[from..end] }));
            out.retain(|piece| *piece != json!({ "text": "" }));
            out
        })
    }

    /// What is spoken in place of the text, when places are highlighted.
    pub fn spoken(&self, text: &str) -> Option<String> {
        self.pieces(text).map(|pieces| said(&pieces))
    }

    fn step(&mut self, back: bool) -> bool {
        let (from, to) = if back { (&mut self.done, &mut self.undone) } else { (&mut self.undone, &mut self.done) };
        let here = |step: &Step| step.text == self.seen && step.undos == self.undos;
        let Some(i) = from.iter().rposition(here) else { return false };
        from.truncate(i + 1);
        let Some(step) = from.pop() else { return false };
        let marks = if back { step.before.clone() } else { step.after.clone() };
        to.push(step);
        self.keep(self.seen.clone(), self.undos, marks.clone());
        self.marks = marks;
        self.menu = None;
        self.unsaved = true;
        true
    }

    /// Undo has a step here that did not change the text.
    pub fn can_step(&self, back: bool) -> bool {
        let steps = if back { &self.done } else { &self.undone };
        steps.iter().any(|step| step.text == self.seen && step.undos == self.undos)
    }
}

/// What pieces of a text say together.
pub(super) fn said(pieces: &[Value]) -> String {
    pieces.iter().filter_map(|p| p["text"].as_str()).collect()
}

/// A box with its places brought up to its text.
fn followed(input: &mut TextBox) -> &mut TextBox {
    input.normox.follow(&input.edit);
    input
}

/// Undo and redo of the text and of what is highlighted in it.
pub fn step(s: &mut AppState, back: bool) {
    let Some(input) = s.text_box_mut().map(followed) else { return };
    if !input.normox.step(back) {
        if back {
            input.edit.undo();
        } else {
            input.edit.redo();
        }
        input.normox.track(&input.edit, true);
    }
    // Read after the edit: restoring a large paste is not part of the pause.
    let now = shell::clock_now(s);
    s.with_text_box(|input| {
        input.normox.changed = now;
        input.edit.focused = true;
    });
}

fn ready(s: &AppState, shown: &Reading) -> bool {
    !shown.locked && matches!(s.shell.engine, EngineStatus::Ready { .. }) && reads(s, &shown.language)
}

fn unread(s: &AppState, shown: &Reading) -> bool {
    s.normox.live.is_some() && shown.input.normox.unread.is_some() && ready(s, shown)
}

/// Once a frame. Whether something changed, and when to look again.
pub fn settle(s: &mut AppState) -> (bool, Option<f64>) {
    let now = shell::clock_now(s);
    let scripted = s.shell.scripted();
    let mut changed = false;
    // Speak's places follow its text also when it was typed just before the box left the screen.
    for of in [BoxOf::Speak, BoxOf::OpenPart] {
        let Some(input) = s.box_of_mut(of) else { continue };
        changed |= input.normox.follow_at(&input.edit, now);
    }
    if std::mem::take(&mut s.speak.text.normox.has_lost) {
        says_changed(s);
        changed = true;
    }
    let (of, scrolled) = (s.box_on_screen(), s.parts.scrolled());
    let Some(input) = s.box_of_mut(of) else { return (changed, None) };
    if let Some(ask) = input.normox.ask.take_if(|ask| ask.again) {
        press_again(s, of, ask);
        changed = true;
    }
    let Some(input) = s.box_of_mut(of) else { return (changed, None) };
    let places = &mut input.normox;
    let caret = (input.edit.anchor, input.edit.focus);
    let left = !input.edit.focused && !scripted;
    if let Some(menu) = &mut places.menu
        && (*menu.caret.get_or_insert(caret) != caret || left || (menu.scrolled - scrolled).abs() > SCROLLED)
    {
        places.menu = None;
        changed = true;
    }
    let mut due = None;
    let range = input.edit.range();
    if places.selected.range != range {
        places.selected = Selected { range, since: now, ..Selected::default() };
    }
    let rested = places.selected.since + SELECTED_S;
    if range.0 < range.1 && !places.selected.rested {
        places.selected.rested = now + 1e-3 >= rested;
        changed |= places.selected.rested;
        due = (!places.selected.rested).then_some(rested);
    }
    if let Some(shown) = s.box_of(of)
        && shown.input.normox.ask.is_none()
        && shown.input.edit.preedit().is_none()
        && unread(s, &shown)
    {
        let at = shown.input.normox.changed + REST_S;
        if now + 1e-3 >= at {
            live(s, of);
        } else {
            due = Some(due.map_or(at, |due| due.min(at)));
        }
    }
    (changed, due)
}

fn send(s: &mut AppState, of: BoxOf, ask: Ask) -> bool {
    let Some(asking) = s.box_of(of) else { return false };
    let (sent, lang) = (asking.input.normox.source(&ask.lines).0, asking.language);
    let id = shell::request(s, "text.normox", json!({ "text": sent, "language": lang }));
    if let Some(input) = s.box_of_mut(of) {
        input.normox.menu = None;
        input.normox.ask = id.map(|id| Ask { id, lang, sent, ..ask });
    }
    id.is_some()
}

/// Reads the lines that changed since they were read last.
fn live(s: &mut AppState, of: BoxOf) {
    let Some(how) = s.normox.live else { return };
    let Some(asking) = s.box_of(of) else { return };
    let (places, lang) = (&asking.input.normox, asking.language);
    let Some(part) = &places.unread else { return };
    let lines = places.around(part);
    if places.seen[lines.clone()].trim().is_empty() {
        let Some(input) = s.box_of_mut(of) else { return };
        let places = &mut input.normox;
        if places.completes(&lines, &lang) {
            places.whole = Some((places.seen.clone(), lang));
        }
        places.unread = None;
    } else if !send(s, of, Ask::live(how, lines)) {
        gives_up(s, of, None);
    }
}

/// The next edit tries again, or a press for the cloud. `since`: what changed after the text was sent.
fn gives_up(s: &mut AppState, of: BoxOf, since: Option<Range<usize>>) {
    if let Some(input) = s.box_of_mut(of) {
        input.normox.unread = since;
    }
}

/// Digits that nobody read are not paid for.
fn says_unsent(s: &mut AppState, why: &str) {
    shell::toast(s, Tone::Danger, tf("cloud.normox_failed", &[("why", &why)]));
}

fn says_waits(s: &mut AppState) {
    if matches!(s.shell.engine, EngineStatus::Stopped { .. } | EngineStatus::Unavailable { .. }) {
        let down = shell::engine_down(s, t("speak.engine_not_running"));
        return says_unsent(s, &down);
    }
    shell::toast(s, Tone::Warning, t("cloud.normox_waits"));
}

/// Generate waits until the text is read, so that what was just typed is said right too. `None` while it waits: the
/// press goes on later.
pub fn first(s: &mut AppState, pressed: Pressed) -> Option<Pressed> {
    if pressed.is_for_cloud() && s.normox.live.is_some() {
        if s.speak.text.normox.ask.is_none() && !asks_for_all(s) {
            return is_read(s).then_some(pressed);
        }
    } else if !reads_first(s, BoxOf::Speak) {
        return Some(pressed);
    }
    s.speak.text.normox.ask.as_mut()?.then = Some(Then::Generate(pressed));
    None
}

/// Make again in a part waits as Generate does. True while it waits.
pub(super) fn first_of_part(s: &mut AppState) -> bool {
    let waits = reads_first(s, BoxOf::OpenPart);
    if let Some(ask) = s.box_of_mut(BoxOf::OpenPart).and_then(|input| input.normox.ask.as_mut()) {
        ask.then = Some(Then::MakeAgain);
    }
    waits
}

/// Asks about what was just typed, unless an answer is on its way. True when there is one to wait for.
fn reads_first(s: &mut AppState, of: BoxOf) -> bool {
    let off = s.normox.live.is_none();
    let Some(input) = s.box_of_mut(of) else { return false };
    if off {
        input.normox.ask.take_if(|ask| ask.live);
    }
    if input.normox.ask.is_none() {
        followed(input);
        if s.box_of(of).is_some_and(|shown| unread(s, &shown)) {
            live(s, of);
        }
    }
    s.box_of(of).is_some_and(|shown| shown.input.normox.ask.is_some())
}

/// What a press for the cloud waits for.
pub fn says_it_reads(s: &mut AppState) {
    let then = s.speak.text.normox.ask.as_ref().filter(|_| s.normox.live.is_some()).and_then(|ask| ask.then.as_ref());
    if then.is_some_and(Then::is_for_cloud) {
        chooser::says_once(s, Tone::Accent, t("cloud.normox_reading"));
    }
}

/// Normox has read exactly this text, or has nothing to read in its language.
fn is_read(s: &AppState) -> bool {
    let (TextBox { edit, normox, .. }, lang) = (&s.speak.text, speak::language(s));
    let is_ready = matches!(s.shell.engine, EngineStatus::Ready { .. });
    let is_whole = normox.whole.as_ref().is_some_and(|(read, of)| *read == edit.text && *of == lang);
    is_whole || is_ready && !reads(s, &lang)
}

/// Marks the params of a text that is added though Normox, on while typing, has not read all of it: `spoken` ends with
/// a line end, which is never there else.
pub(super) fn marks_unread(s: &AppState, params: &mut Value) {
    if s.normox.live.is_some() && !is_read(s) {
        let said = params["spoken"].as_str().or(params["text"].as_str()).unwrap_or_default();
        params["spoken"] = json!(format!("{said}\n"));
    }
}

/// What the text of these params is spoken as, without the mark of [`marks_unread`].
pub(super) fn unmarked(mut params: Value) -> Value {
    let Some(said) = params["spoken"].as_str().and_then(|said| said.strip_suffix('\n')).map(str::to_owned) else {
        return params;
    };
    if params["text"] == said.as_str() {
        params.as_object_mut().map(|params| params.remove("spoken"));
    } else {
        params["spoken"] = said.into();
    }
    params
}

/// Normox was to read the text of these params, and is still on for its language.
pub(super) fn is_left_unread(s: &AppState, params: &Value, lang: &str) -> bool {
    let is_marked = params["spoken"].as_str().is_some_and(|said| said.ends_with('\n'));
    is_marked && s.normox.live.is_some() && reads(s, lang)
}

/// Asks about the whole text for a press for the cloud. False when there is no need, or no way: then the user is told.
fn asks_for_all(s: &mut AppState) -> bool {
    followed(&mut s.speak.text);
    let Some(how) = s.normox.live.filter(|_| !is_read(s)) else { return false };
    if !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        says_waits(s);
        return false;
    }
    let whole = 0..s.speak.text.normox.seen.len();
    let is_asked = send(s, BoxOf::Speak, Ask::live(how, whole));
    if !is_asked {
        says_unsent(s, &t("normox.failed"));
    }
    is_asked
}

/// Another text takes the place of this one: an answer still on its way is for the old one.
pub fn leave(s: &mut AppState, next: &str) {
    forgets(s, BoxOf::Speak);
    let TextBox { edit, normox, .. } = &mut s.speak.text;
    normox.rewrote(edit.text.clone(), next.to_owned(), None);
}

fn forgets(s: &mut AppState, of: BoxOf) {
    if s.box_of_mut(of).is_some_and(|input| input.normox.drops_paid()) {
        says_changed(s);
    }
}

fn says_changed(s: &mut AppState) {
    chooser::says_once(s, Tone::Warning, t("cloud.order_changed"));
}

/// What waited for the answer is pressed again: what was typed since is read first, too.
fn go_on(s: &mut AppState, then: Option<Then>, is_reworded: bool) {
    match then {
        Some(Then::Generate(pressed)) => {
            let pressed = pressed.after_wait(s, is_reworded);
            speak::go_on(s, pressed);
        }
        Some(Then::MakeAgain) => parts::again::go_on(s),
        None => {}
    }
}

/// The user's press, for the text on the screen.
fn press(s: &mut AppState, how: How, part: Option<Range<usize>>) {
    change(s, s.box_on_screen(), how, part);
}

fn change(s: &mut AppState, of: BoxOf, how: How, part: Option<Range<usize>>) {
    forgets(s, of);
    let Some(input) = s.box_of_mut(of) else { return };
    let places = &followed(input).normox;
    let whole = 0..places.seen.len();
    let lines = places.around(part.as_ref().unwrap_or(&whole));
    if !send(s, of, Ask { part, live: false, ..Ask::live(how, lines) }) {
        let down = shell::engine_down(s, t("normox.failed"));
        shell::toast(s, Tone::Danger, down);
    }
    let on_screen = s.box_on_screen() == of;
    if let Some(input) = s.box_of_mut(of) {
        input.edit.focused |= on_screen;
    }
}

/// The same press once more, for the text as it is now.
fn press_again(s: &mut AppState, of: BoxOf, ask: Ask) {
    let is_paid = s.normox.live.is_some() && ask.then.as_ref().is_some_and(Then::is_for_cloud);
    change(s, of, ask.how, ask.part);
    match s.box_of_mut(of).and_then(|input| input.normox.ask.as_mut()) {
        Some(again) => again.then = ask.then,
        None if is_paid => says_unsent(s, &t("normox.failed")),
        None => {}
    }
}

fn bring_back(s: &mut AppState, part: Option<Range<usize>>) {
    let live = s.normox.live.is_some();
    let Some(input) = s.text_box_mut().map(followed) else { return };
    let mut marks = input.normox.in_part(part.as_ref());
    marks.retain(|m| !input.normox.back(m));
    input.normox.put(&mut input.edit, marks, true, live);
    input.edit.focused = true;
}

fn answered(s: &mut AppState, of: BoxOf, ask: Ask, pieces: Vec<Piece>) {
    let sent: String = pieces.iter().map(|p| p.was.as_deref().unwrap_or(&p.text)).collect();
    let is_paid = s.normox.live.is_some() && ask.then.as_ref().is_some_and(Then::is_for_cloud);
    if is_paid && sent != ask.sent {
        gives_up(s, of, ask.since);
        return says_unsent(s, &t("normox.failed"));
    }
    let (on_screen, live) = (s.box_on_screen() == of, s.normox.live.is_some());
    let Some(input) = s.box_of_mut(of) else { return };
    let places = &mut input.normox;
    let fits = places.seen.get(ask.lines.clone()).is_some()
        && places.cut(&ask.lines).is_none()
        && places.source(&ask.lines).0 == sent;
    if !fits {
        // Edited meanwhile.
        if ask.live {
            go_on(s, ask.then, false);
        } else if ask.then.is_none() && !on_screen {
            places.ask = Some(Ask { again: true, ..ask });
        } else {
            press_again(s, of, ask);
        }
        return;
    }
    let is_whole = ask.part.is_none() && places.completes(&ask.lines, &ask.lang);
    let found = places.found(&ask.lines, pieces, &ask);
    let is_reworded = !found.is_empty();
    let nothing = !is_reworded && !ask.live && places.in_part(ask.part.as_ref()).is_empty();
    if ask.live || ask.part.is_none() {
        places.unread = ask.since;
    }
    places.put(&mut input.edit, found, false, live);
    if is_whole {
        places.whole = Some((places.seen.clone(), ask.lang));
    }
    if nothing {
        shell::toast(s, Tone::Accent, t("normox.nothing"));
    }
    go_on(s, ask.then, is_reworded);
}

/// The box whose request this is, if it is still there.
fn asked_by(s: &mut AppState, id: u64) -> Option<BoxOf> {
    let asks = |input: &TextBox| input.normox.ask.as_ref().is_some_and(|ask| ask.id == id);
    [BoxOf::Speak, BoxOf::OpenPart].into_iter().find(|of| s.box_of_mut(*of).is_some_and(|input| asks(input)))
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } if let Some(of) = asked_by(s, *id) => {
            let Some(input) = s.box_of_mut(of) else { return };
            // While the request is still there, so that its part moves with an edit.
            let Some(ask) = followed(input).normox.ask.take() else { return };
            match result {
                Ok(v) => answered(s, of, ask, Vec::<Piece>::deserialize(&v["pieces"]).unwrap_or_default()),
                Err(e) => {
                    gives_up(s, of, ask.since);
                    let why = super::errors::say_or(e, &t("normox.failed"));
                    if s.normox.live.is_some() && ask.then.as_ref().is_some_and(Then::is_for_cloud) {
                        return says_unsent(s, &why);
                    }
                    shell::toast(s, Tone::Danger, why);
                    go_on(s, ask.then, false);
                }
            }
        }
        EngineMsg::Response { id, result } if s.normox.fetch_req == Some(*id) => {
            s.normox.fetch_req = None;
            if let Err(e) = result {
                let why = super::errors::say_or(e, &t("normox.failed"));
                shell::toast(s, Tone::Danger, why);
            }
        }
        EngineMsg::Event(ev) if ev.event == "normox.progress" => s.normox.fetch = Fetch::deserialize(&ev.data).ok(),
        EngineMsg::Event(ev) if ev.event == "normox.prepared" => s.normox.fetch = None,
        EngineMsg::Ready(_) | EngineMsg::Exited { .. } => {
            if s.speak.text.normox.drops_paid() {
                says_waits(s);
            }
            if let Some(input) = s.box_of_mut(BoxOf::OpenPart) {
                input.normox.ask = None;
            }
            (s.normox.fetch, s.normox.fetch_req) = (None, None);
        }
        _ => {}
    }
}

fn prepare(s: &mut AppState, lang: &str) {
    s.normox.fetch_req = shell::request(s, "normox.prepare", json!({ "language": lang }));
}

fn turn(s: &mut AppState, lang: &str) {
    s.normox.on = !s.normox.on;
    if s.normox.on {
        prepare(s, lang);
    }
    if !s.shell.scripted() {
        super::onboarding::save_setting(SETTING, json!(s.normox.on));
    }
}

fn set_live(s: &mut AppState, live: Option<How>) {
    let begins = s.normox.live.is_none() && live.is_some();
    s.normox.live = live;
    if begins {
        (s.speak.text.normox.unread, s.speak.text.normox.whole) = (None, None);
        s.parts.text_boxes_mut().for_each(|input| input.normox.unread = None);
        s.with_text_box(|input| {
            let places = &mut input.normox;
            let whole = Some(0..places.seen.len());
            if let Some(ask) = &mut places.ask {
                ask.since.clone_from(&whole);
            }
            places.unread = whole;
        });
        prepare(s, &s.text_language());
    }
    if !s.shell.scripted() {
        let name = match live {
            Some(How::Replace) => "replace",
            Some(How::Highlight) => "highlight",
            None => "off",
        };
        super::onboarding::save_setting(LIVE_SETTING, json!(name));
    }
}

fn shown(s: &AppState) -> &[Mark] {
    match s.text_box().map(|shown| shown.input) {
        Some(input) if input.normox.seen == input.edit.text => &input.normox.marks,
        _ => &[],
    }
}

pub fn spans(s: &AppState, p: Palette) -> Vec<Span> {
    let Some(on_screen) = s.text_box() else { return Vec::new() };
    let places = &on_screen.input.normox;
    shown(s)
        .iter()
        .map(|m| {
            let span = Span::new(m.at.start, m.at.end);
            if places.back(m) {
                span.bg(p.text_faint.alpha(0.16), 3.0)
            } else if places.unsure(m) {
                span.color(p.warn).bg(p.warn.alpha(0.14), 3.0).underline(p.warn.alpha(0.7))
            } else if m.lit {
                span.bg(p.accent.alpha(0.13), 3.0).underline(p.accent.alpha(0.55))
            } else {
                span.color(p.ok).bg(p.ok.alpha(0.14), 3.0)
            }
        })
        .collect()
}

pub fn links(s: &AppState) -> Vec<Link> {
    let Some(on_screen) = s.text_box().filter(|on_screen| !on_screen.locked) else { return Vec::new() };
    let places = &on_screen.input.normox;
    let link = |(i, m): (usize, &Mark)| {
        let help = if places.menu.is_some() { String::new() } else { other(places, m) };
        Link::new(m.at.clone(), i.to_string()).role("button").help(help)
    };
    shown(s).iter().enumerate().map(link).collect()
}

pub fn open(s: &mut AppState, id: &str, rect: Option<[f32; 4]>) {
    let scrolled = s.parts.scrolled();
    let menu = id.parse().ok().zip(rect).map(|(mark, rect)| Menu { mark, rect, caret: None, scrolled });
    s.with_text_box(|input| input.normox.menu = menu);
}

fn other(places: &Places, m: &Mark) -> String {
    if places.unsure(m) {
        t("normox.unsure")
    } else if m.lit || places.back(m) {
        tf("normox.words", &[("text", &m.said)])
    } else {
        tf("normox.before", &[("text", &m.was)])
    }
}

fn button(
    s: &AppState,
    p: Palette,
    key: &str,
    glyph: &'static Icon,
    label: String,
    enabled: bool,
    on_press: impl Fn(&mut AppState) + 'static,
) -> El {
    let button = row()
        .key(key.to_owned())
        .role("button")
        .label(s.parts.tool_name(label.clone()))
        .h(32.0)
        .px(12.0)
        .radius(16.0)
        .gap(8.0)
        .center_y()
        .motion(motion::UI)
        .child(icon_el(glyph, 14.0, p.text_dim))
        .child(text(label).font(ty::LABEL).color(p.text).a11y_hidden())
        .preserve_focus_on_press(true);
    if enabled {
        button.hover(p.glass_hover).press(p.glass_press).on_press(on_press)
    } else {
        button.disabled(true).opacity(0.42)
    }
}

/// All that can be done with a place or with the selected part. Grayed is what would change nothing there, and what
/// asks Normox while the box has a request already, as in the panel.
fn choices(s: &AppState, p: Palette, key: &str, places: &Places, part: Range<usize>, now: [bool; 3]) -> [El; 3] {
    let (a, b, c) = (part.clone(), part.clone(), part);
    let key = |name: &str| format!("{key}-{name}");
    let free = places.ask.is_none();
    let [replace, highlight, back] = [now[0] && free, now[1] && free, now[2]];
    [
        button(s, p, &key("replace"), &icons::SWAP, t("normox.replace"), replace, move |s| {
            press(s, How::Replace, Some(a.clone()));
        }),
        button(s, p, &key("highlight"), &icons::UNDERLINE, t("normox.highlight"), highlight, move |s| {
            press(s, How::Highlight, Some(b.clone()));
        }),
        button(s, p, &key("back"), &icons::UNDO, t("normox.bring_back"), back, move |s| bring_back(s, Some(c.clone()))),
    ]
    .map(El::w_full)
}

fn text_shown(s: &AppState) -> bool {
    s.screen == Screen::Speak && !s.book.shown
}

/// Lies over the text without taking the keys or presses from it: typing there edits the word and closes this.
pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    let places = &s.text_box()?.input.normox;
    let menu = places.menu.filter(|_| text_shown(s))?;
    let (i, [x, y, w, h]) = (menu.mark, menu.rect);
    let m = shown(s).get(i)?;
    let back = places.back(m);
    let ask = places.unsure(m).then(|| {
        text(t("normox.unsure_ask")).key("speak-normox-ask").font(ty::CAPTION).color(p.warn).px(12.0).pt(8.0).pb(4.0)
    });
    let now = if m.lit { m.said.clone() } else { places.seen[m.at.clone()].to_owned() };
    let list = if m.readings.is_empty() && m.lit { vec![m.said.clone()] } else { m.readings.clone() };
    let readings: Vec<El> = list
        .into_iter()
        .enumerate()
        .map(|(n, reading)| {
            let on = now == reading;
            let taken = reading.clone();
            row()
                .key(format!("speak-normox-reading-{n}"))
                .role("button")
                .label(s.parts.tool_name(reading.clone()))
                .w_full()
                .max_w(420.0)
                .h(32.0)
                .px(12.0)
                .radius(16.0)
                .gap(8.0)
                .center_y()
                .child(el().w(14.0).children(on.then(|| icon_el(&icons::CHECK, 14.0, p.accent))))
                .child(text(reading).font(ty::LABEL).color(p.text).min_w(0.0).truncate())
                .hover(p.glass_hover)
                .press(p.glass_press)
                .preserve_focus_on_press(true)
                .on_press(move |s: &mut AppState| {
                    let live = s.normox.live.is_some();
                    let Some(input) = s.text_box_mut() else { return };
                    input.normox.choose(&mut input.edit, i, &taken, live);
                    input.edit.focused = true;
                })
        })
        .collect();
    let line = (!readings.is_empty()).then(|| separator(p));
    let panel = menu_panel(p)
        .key("speak-normox-menu")
        // A press on a grayed choice stays here instead of moving the caret below.
        .preserve_focus_on_press(true)
        .on_press(|_: &mut AppState| {})
        .padding(3.0)
        .radius(19.0)
        .children(ask)
        .children(readings)
        .children(line)
        .children(choices(s, p, "speak-normox", places, m.at.clone(), [back || m.lit, !m.lit, !back]))
        .anchored_fit("speak-normox-word", Side::Bottom, Align::Start, 4.0)
        .transition(Transition::scale(0.98))
        .on_escape(|s: &mut AppState, _| s.with_text_box(|input| input.normox.menu = None));
    Some(over(p, "speak-normox", [x, y, w, h], panel))
}

fn separator(p: Palette) -> El {
    let ends = p.text_dim.alpha(0.0);
    let line = [(0.0, ends), (0.15, p.text_dim.alpha(0.45)), (0.85, p.text_dim.alpha(0.45)), (1.0, ends)];
    el().h(1.0).mx(2.0).my(4.0).linear_gradient(std::f32::consts::FRAC_PI_2, line)
}

fn over(p: Palette, key: &str, [x, y, w, h]: [f32; 4], panel: El) -> El {
    el().key(format!("{key}-layer"))
        .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
        .child(el().key(format!("{key}-word")).absolute(x, y).size(w, h).inert())
        .child(glass_edge(p, panel))
}

/// A right click on the selected text.
pub fn ask_selected(s: &mut AppState) {
    s.with_text_box(|input| {
        let selected = &mut input.normox.selected;
        (selected.pressed, selected.closed) = (true, false);
    });
}

/// The buttons beside the selected text: by themselves where there is something for them, else with a right click.
pub fn selection(s: &AppState, p: Palette, cx: &mut Cx<AppState>) -> Option<El> {
    let on_screen = s.text_box()?;
    let input = on_screen.input;
    let (start, end) = input.edit.range();
    let chosen = &input.normox.selected;
    let asked = chosen.rested || chosen.pressed;
    if !text_shown(s) || start == end || chosen.range != (start, end) || chosen.closed || !asked {
        return None;
    }
    if input.normox.menu.is_some() || !input.edit.focused || !ready(s, &on_screen) {
        return None;
    }
    let marks: Vec<&Mark> = shown(s).iter().filter(|m| meet(&m.at, &(start..end))).collect();
    let sign = |c: char| c.is_numeric() || "%‰°№$€£¥₴₽₹₩₺".contains(c);
    if marks.is_empty() && !chosen.pressed && !input.edit.text[start..end].contains(sign) {
        return None;
    }
    let span = |[_, y, _, h]: [f32; 4]| [y, y + h];
    let [mut top, mut bottom] = cx.layout_with(&format!("{}-scroll", on_screen.key), span)?;
    if let Some([list, below]) = cx.layout_with("parts-list", span) {
        (top, bottom) = (top.max(list), bottom.min(below));
    }
    let seen = |r: &&[f32; 4]| r[1] + r[3] > top && r[1] < bottom;
    let word = *cx.field_selection_rects(on_screen.key).iter().rfind(seen)?;
    let all = |of: fn(&Places, &Mark) -> bool| !marks.is_empty() && marks.iter().all(|m| of(&input.normox, m));
    let now = [
        !all(|n, m| !m.lit && !n.back(m)) || has_more(s, start..end),
        !all(|_, m| m.lit) || has_more(s, start..end),
        marks.iter().any(|m| !input.normox.back(m)),
    ];
    let title = row()
        .h(28.0)
        .pl(10.0)
        .pr(12.0)
        .gap(6.0)
        .center_y()
        .child(icon(&LOGO, 18.0))
        .child(text("Normox").font(ty::CAPTION).color(p.text_dim));
    let panel = menu_panel(p)
        .key("speak-selected-menu")
        // A press on a grayed choice stays here instead of moving the caret below.
        .preserve_focus_on_press(true)
        .on_press(|_: &mut AppState| {})
        .padding(3.0)
        .radius(19.0)
        .child(title)
        .child(separator(p))
        .children(choices(s, p, "speak-selected", &input.normox, start..end, now))
        .anchored_fit("speak-selected-word", Side::Bottom, Align::Center, 6.0)
        .transition(Transition::scale(0.98))
        .on_escape(|s: &mut AppState, _| s.with_text_box(|input| input.normox.selected.closed = true));
    Some(over(p, "speak-selected", word, panel))
}

/// A number outside the marked places.
fn has_more(s: &AppState, part: Range<usize>) -> bool {
    let marks = shown(s);
    let Some(on_screen) = s.text_box() else { return false };
    on_screen.input.edit.text[part.clone()]
        .char_indices()
        .any(|(i, c)| c.is_numeric() && !marks.iter().any(|m| m.at.contains(&(part.start + i))))
}

fn show_unsure(s: &mut AppState) {
    let Some(input) = s.text_box().map(|on_screen| on_screen.input) else { return };
    let caret = input.edit.focus;
    let unsure: Vec<Range<usize>> = shown(s).iter().filter(|m| input.normox.unsure(m)).map(|m| m.at.clone()).collect();
    if let Some(at) = unsure.iter().find(|at| at.end > caret).or(unsure.first()).map(|at| at.end) {
        s.with_text_box(|input| {
            input.edit.set_caret(at);
            input.edit.focused = true;
        });
    }
}

/// The panel in Speak, only for a language Normox reads. Book has only its switch there.
pub fn panel(s: &AppState, p: Palette, lang: &str) -> Option<El> {
    if !reads(s, lang) {
        return None;
    }
    let title = row()
        .w_full()
        .center_y()
        .gap(8.0)
        .child(icon(&LOGO, 22.0))
        .child(text("Normox").font(ty::TITLE).color(p.text).grow(1.0));
    let panel = glass_panel(p).key("normox-panel").w_full().padding(22.0).gap(14.0);
    if s.book.shown {
        let of = lang.to_owned();
        let caption = s.normox.fetch.map_or_else(|| t("normox.switch_caption"), Fetch::label);
        return Some(
            panel
                .child(
                    title.child(switch(p, "style-normox-switch", "Normox", s.normox.on, true, move |s| turn(s, &of))),
                )
                .child(text(caption).font(ty::CAPTION).color(p.text_faint).wrap()),
        );
    }
    let on_screen = s.text_box();
    let count = |of: fn(&Places, &Mark) -> bool| {
        on_screen.as_ref().map_or(0, |on| shown(s).iter().filter(|m| of(&on.input.normox, m)).count())
    };
    let changed = count(|places, m| !places.back(m));
    let locked = on_screen.as_ref().is_some_and(|on| on.locked);
    let unsure = if locked { 0 } else { count(Places::unsure) };
    let note = |line: String| text(line).font(ty::CAPTION);
    let title = match s.normox.fetch {
        Some(fetch) => title.child(note(fetch.label()).color(p.text_dim)),
        None => title
            .children((changed > 0).then(|| note(tn("normox.places", changed as u64, &[])).color(p.text_dim)))
            .children((unsure > 0).then(|| {
                let line = tn("normox.to_check", unsure as u64, &[]);
                row()
                    .key("normox-to-check")
                    .role("button")
                    .label(s.parts.tool_name(line.clone()))
                    .focusable(true)
                    .on_press(show_unsure)
                    .child(note(line).color(p.warn).a11y_hidden())
            })),
    };
    let ways = |select: String| tf("normox.whole_caption", &[("select", &select)]).trim_end().to_owned();
    let (whose, caption) = match (s.parts.is_open(), &on_screen) {
        (false, _) => (t("normox.whole"), ways(t("normox.whole_select"))),
        (true, Some(_)) => (t("normox.this_part"), ways(String::new())),
        (true, None) => (t("normox.this_part"), t("normox.open_part")),
    };
    let can = on_screen
        .is_some_and(|on| on.input.normox.ask.is_none() && ready(s, &on) && !on.input.edit.text.trim().is_empty());
    let gray = |line: String| text(line).font(ty::CAPTION).color(p.text_faint).wrap();
    let head = |name: String, caption: String| {
        col().gap(1.0).child(text(name).font(ty::LABEL).color(p.text)).child(gray(caption))
    };
    let change = |key: &str, glyph, name: String, how| {
        let b = button(s, p, key, glyph, name, can, move |s| press(s, how, None))
            .center()
            .grow(1.0)
            .min_w(0.0)
            .fill(p.text_faint.alpha(0.1))
            .border(1.0, p.text_faint.alpha(0.3));
        b.focusable(can)
    };
    let all = col().w_full().gap(8.0).child(head(whose, caption)).child(
        row()
            .w_full()
            .gap(8.0)
            .child(change("normox-replace", &icons::SWAP, t("normox.replace"), How::Replace))
            .child(change("normox-highlight", &icons::UNDERLINE, t("normox.highlight"), How::Highlight)),
    );
    let ways = [None, Some(How::Replace), Some(How::Highlight)];
    let names = [t("normox.off"), t("normox.replace"), t("normox.highlight")];
    let live = segmented_fill(
        p,
        "normox-live",
        &names.each_ref().map(String::as_str),
        &[],
        ways.iter().position(|way| *way == s.normox.live).unwrap_or(0),
        true,
        move |s, i| set_live(s, ways[i]),
    );
    let live = col().w_full().gap(8.0).child(head(t("normox.live"), t("normox.live_caption"))).child(live);
    let top = col().w_full().gap(8.0).child(title).child(gray(t("normox.about")));
    Some(panel.child(top).child(all).child(live))
}

/// The switch in Edit's Style, where the text is not at hand to change.
pub fn style_row(s: &AppState, p: Palette, lang: &str) -> Option<El> {
    let caption = s.normox.fetch.map_or_else(|| t("normox.switch_caption"), Fetch::label);
    let of = lang.to_owned();
    reads(s, lang).then(|| {
        row()
            .key("style-normox")
            .w_full()
            .center_y()
            .gap(10.0)
            .child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(1.0)
                    .child(
                        row()
                            .gap(7.0)
                            .center_y()
                            .child(icon(&LOGO, 18.0))
                            .child(text("Normox").font(ty::LABEL).color(p.text)),
                    )
                    .child(text(caption).font(ty::CAPTION).color(p.text_faint).wrap()),
            )
            .child(switch(p, "style-normox-switch", "Normox", s.normox.on, true, move |s| turn(s, &of)))
    })
}

pub(super) fn demo_fetch(s: &mut AppState, pct: u8, first: bool) {
    s.shell.normox_languages = vec!["en".into(), "uk".into()];
    s.normox.fetch = Some(Fetch { pct, first });
}

pub(super) fn demo(s: &mut AppState) {
    s.shell.normox_languages = vec!["en".into()];
    s.normox.live = None;
    let input = &mut s.speak.text;
    input.edit =
        TextEdit::new("On May 3 she ran 5 km in 24 minutes. The ticket was $12.50, and the train left at 10:30.");
    input.normox.follow(&input.edit);
    let mark = |was: &str, said: &str, other: &str, lit: bool| {
        let start = input.edit.text.find(was).unwrap_or(0);
        let readings = if other.is_empty() { Vec::new() } else { vec![said.to_owned(), other.to_owned()] };
        let (was, said) = (was.to_owned(), said.to_owned());
        Mark { at: start..start + was.len(), was, said, readings, settled: false, lit }
    };
    let marks = vec![
        mark("3", "third", "three", false),
        mark("5 km", "five kilometers", "", false),
        mark("24", "twenty-four", "", false),
        mark("$12.50", "twelve dollars and fifty cents", "", true),
        mark("10:30", "ten thirty", "half past ten", true),
    ];
    input.normox.put(&mut input.edit, marks, false, false);
}

pub(super) fn demo_selected(s: &mut AppState) {
    demo(s);
    let input = &mut s.speak.text;
    let start = input.edit.text.find("The ticket").unwrap_or(0);
    input.edit.set_selection(start, input.edit.text.len());
    input.edit.focused = true;
    input.normox.selected = Selected { range: input.edit.range(), rested: true, ..Selected::default() };
}

#[cfg(test)]
mod tests {
    use super::*;

    /// What Normox says here, the longer first; an unsure one has another reading.
    const SAYS: [(&str, &str, &str); 5] = [
        ("5 км", "п'ять кілометрів", ""),
        ("24 хв", "двадцять чотири хвилини", ""),
        ("5", "п'ять", ""),
        ("3", "три", ""),
        ("7", "сьому", "сьоме"),
    ];

    fn answer(text: &str) -> Value {
        let (mut pieces, mut plain, mut at) = (Vec::new(), String::new(), 0);
        while at < text.len() {
            if let Some((was, said, other)) = SAYS.iter().find(|(was, ..)| text[at..].starts_with(was)) {
                pieces.push(json!({ "text": std::mem::take(&mut plain) }));
                pieces.push(if other.is_empty() {
                    json!({ "text": said, "was": was })
                } else {
                    json!({ "text": said, "was": was, "sure": false, "others": [other] })
                });
                at += was.len();
            } else {
                let c = text[at..].chars().next().unwrap();
                plain.push(c);
                at += c.len_utf8();
            }
        }
        pieces.push(json!({ "text": plain }));
        json!({ "pieces": pieces })
    }

    fn app(text: &str) -> AppState {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        speak::scene_typed(&mut s);
        s.shell.asked = Some(Vec::new());
        s.shell.normox_languages = vec![speak::language(&s)];
        (s.normox, s.speak.text) =
            (Normox { on: false, live: None, ..Normox::default() }, TextBox::new(TextEdit::new(text)));
        s.speak.text.edit.set_caret(text.len());
        s.speak.text.edit.focused = true;
        settle(&mut s);
        s
    }

    fn asked(s: &AppState) -> Vec<&str> {
        s.shell.asked.as_ref().unwrap().iter().map(|(method, _)| method.as_str()).collect()
    }

    fn sent(s: &AppState) -> String {
        s.shell.asked.as_ref().unwrap().last().unwrap().1["text"].as_str().unwrap().to_owned()
    }

    /// The engine answers what it was asked last.
    fn reply(s: &mut AppState) {
        let last = asked(s).len();
        reply_to(s, last);
    }

    /// The engine could not do what it was asked last.
    fn fail(s: &mut AppState) {
        let error = crate::engine::protocol::EngineError {
            code: "not_ready".into(),
            message: "No internet.".into(),
            detail: None,
            reason: Some("normox_models".into()),
        };
        on_engine(s, &EngineMsg::Response { id: asked(s).len() as u64, result: Err(error) });
    }

    /// The engine answers its request with this number.
    fn reply_to(s: &mut AppState, number: usize) {
        let (_, params) = &s.shell.asked.as_ref().unwrap()[number - 1];
        let result = Ok(answer(params["text"].as_str().unwrap()));
        on_engine(s, &EngineMsg::Response { id: number as u64, result });
    }

    fn part(s: &AppState, of: &str) -> Option<Range<usize>> {
        let start = s.speak.text.edit.text.find(of).unwrap();
        Some(start..start + of.len())
    }

    fn change(s: &mut AppState, how: How, of: Option<&str>) {
        let part = of.and_then(|of| part(s, of));
        press(s, how, part);
        reply(s);
    }

    fn wait(s: &mut AppState, seconds: f64) {
        settle(s);
        s.shell.now += seconds;
        settle(s);
    }

    /// The user types this in the text on the screen.
    fn write(s: &mut AppState, typed: &str) {
        s.with_text_box(|input| input.edit.insert(typed));
        settle(s);
    }

    /// Each place: `+` replaced, `_` highlighted, `-` brought back, `?` not sure.
    fn places(s: &AppState) -> Vec<String> {
        let normox = &s.text_box().unwrap().input.normox;
        let sign = |m: &Mark| {
            if normox.back(m) {
                "-"
            } else if m.lit {
                "_"
            } else {
                "+"
            }
        };
        let doubt = |m: &Mark| if normox.unsure(m) { "?" } else { "" };
        shown(s).iter().map(|m| format!("{}{}{}", sign(m), doubt(m), &normox.seen[m.at.clone()])).collect()
    }

    #[test]
    fn a_part_is_replaced_and_another_only_highlighted() {
        let mut s = app("Це 5 км. За 24 хв. І 3 дні.");
        change(&mut s, How::Replace, Some("Це 5 км"));
        assert_eq!(s.speak.text.edit.text, "Це п'ять кілометрів. За 24 хв. І 3 дні.");
        change(&mut s, How::Highlight, Some("24"));
        assert_eq!(s.speak.text.edit.text, "Це п'ять кілометрів. За 24 хв. І 3 дні.");
        assert_eq!(places(&s), ["+п'ять кілометрів", "_24 хв"]);
        let spoken = s.speak.text.normox.spoken(&s.speak.text.edit.text);
        assert_eq!(spoken.as_deref(), Some("Це п'ять кілометрів. За двадцять чотири хвилини. І 3 дні."));
    }

    /// The window with all of the text selected.
    fn all_selected(mut s: AppState) -> rune::runtime::Runtime<AppState> {
        s.speak.text.edit.set_selection(0, s.speak.text.edit.text.len());
        s.speak.text.normox.selected =
            Selected { range: s.speak.text.edit.range(), rested: true, ..Selected::default() };
        let noto = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1320.0, 820.0), env, noto);
        for _ in 0..4 {
            rt.frame(0.1);
        }
        rt
    }

    #[test]
    fn a_generate_that_waits_goes_on_after_a_press_on_the_menu_of_the_selected_part() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        let mut s = app("Це 5 км");
        press(&mut s, How::Replace, None);
        speak::generate(&mut s);
        let mut rt = all_selected(s);
        rt.click("speak-selected-highlight");
        reply_to(&mut rt.state, 1);
        assert_eq!(
            rt.state.queue.items.iter().map(|item| item.text.as_str()).collect::<Vec<_>>(),
            ["Це п'ять кілометрів"]
        );
    }

    #[test]
    fn the_selected_part_offers_all_three_and_grays_what_changes_nothing() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        let offered = |how: Option<How>| {
            let mut s = app("Це 5 км і 3 дні.");
            if let Some(how) = how {
                change(&mut s, how, None);
            }
            let all = all_selected(s).elements();
            let find = |name| all.iter().find(|e| e.key.as_deref() == Some(name)).expect(name);
            let items = ["speak-selected-replace", "speak-selected-highlight", "speak-selected-back"].map(find);
            assert!(items.windows(2).all(|two| {
                let ([x, y, w, h], next) = (two[0].rect, two[1].rect);
                (next[0], next[2]) == (x, w) && next[1] >= y + h
            }));
            items.map(|e| e.opacity > 0.9)
        };
        assert_eq!(offered(None), [true, true, false]);
        assert_eq!(offered(Some(How::Replace)), [false, true, true]);
        assert_eq!(offered(Some(How::Highlight)), [true, false, true]);
    }

    #[test]
    fn a_place_goes_from_one_way_to_the_other_and_back() {
        let mut s = app("Це 5 км і 3 дні.");
        change(&mut s, How::Replace, None);
        change(&mut s, How::Highlight, None);
        assert_eq!(
            (s.speak.text.edit.text.as_str(), places(&s)),
            ("Це 5 км і 3 дні.", vec!["_5 км".into(), "_3".into()])
        );
        change(&mut s, How::Replace, Some("3"));
        assert_eq!(s.speak.text.edit.text, "Це 5 км і три дні.");
        bring_back(&mut s, None);
        assert_eq!((s.speak.text.edit.text.as_str(), places(&s).len()), ("Це 5 км і 3 дні.", 0));
        assert_eq!(s.speak.text.normox.spoken(&s.speak.text.edit.text), None);
    }

    #[test]
    fn undo_and_redo_go_through_replacing_highlighting_and_typing() {
        let mut s = app("Це 5 км і 3 дні.");
        change(&mut s, How::Highlight, Some("5 км"));
        change(&mut s, How::Replace, Some("3"));
        write(&mut s, " Так");
        let states = [
            ("Це 5 км і 3 дні.", vec![]),
            ("Це 5 км і 3 дні.", vec!["_5 км"]),
            ("Це 5 км і три дні.", vec!["_5 км", "+три"]),
            ("Це 5 км і три дні. Так", vec!["_5 км", "+три"]),
        ];
        let check = |s: &AppState, i: usize| {
            let (text, marks) = &states[i];
            assert_eq!(
                (s.speak.text.edit.text.as_str(), places(s)),
                (*text, marks.iter().map(|m| (*m).into()).collect()),
                "{i}"
            );
        };
        for _ in 0..2 {
            check(&s, 3);
            for i in [2, 1, 0] {
                step(&mut s, true);
                check(&s, i);
            }
            assert!(!s.speak.text.normox.can_step(true));
            for i in [1, 2, 3] {
                step(&mut s, false);
                check(&s, i);
            }
        }
    }

    #[test]
    fn what_is_typed_changes_after_a_pause_and_again_when_more_belongs_to_it() {
        let mut s = app("");
        s.normox.live = Some(How::Replace);
        write(&mut s, "Це 5");
        wait(&mut s, 0.5);
        assert!(asked(&s).is_empty(), "still typing");
        wait(&mut s, 0.6);
        reply(&mut s);
        assert_eq!((s.speak.text.edit.text.as_str(), s.speak.text.edit.focus), ("Це п'ять", "Це п'ять".len()));
        write(&mut s, " км");
        wait(&mut s, 1.1);
        assert_eq!(sent(&s), "Це 5 км");
        reply(&mut s);
        assert_eq!(
            (s.speak.text.edit.text.as_str(), places(&s)),
            ("Це п'ять кілометрів", vec!["+п'ять кілометрів".into()])
        );
        let before = asked(&s).len();
        wait(&mut s, 5.0);
        assert_eq!(asked(&s).len(), before, "nothing new to read");
    }

    fn clear(s: &mut AppState) {
        s.with_text_box(|input| input.edit.set_selection(0, input.edit.text.len()));
        write(s, "");
    }

    /// `open` shows the text box.
    fn changed_again_when_typed_again(open: fn(&mut AppState)) {
        let ways = [(How::Replace, "Це п'ять кілометрів", "+п'ять кілометрів"), (How::Highlight, "Це 5 км", "_5 км")];
        for (how, text, place) in ways {
            for empty_for in [0.0, 1.1] {
                let mut s = app("");
                open(&mut s);
                s.normox.live = Some(how);
                for _ in 0..3 {
                    clear(&mut s);
                    wait(&mut s, empty_for);
                    for c in "Це 5 км".chars() {
                        write(&mut s, &c.to_string());
                    }
                    wait(&mut s, 1.1);
                    reply(&mut s);
                    assert_eq!((on_screen(&s), places(&s)), (text, vec![place.into()]));
                }
            }
        }
    }

    #[test]
    fn a_text_typed_again_is_changed_again() {
        changed_again_when_typed_again(|_| {});
    }

    #[test]
    fn a_text_typed_again_in_a_part_is_changed_again() {
        changed_again_when_typed_again(|s| type_in_a_part(s, ""));
    }

    #[test]
    fn words_typed_by_hand_have_no_marks_and_undo_brings_back_those_of_normox() {
        let mut s = app("Це 5 км");
        change(&mut s, How::Replace, None);
        clear(&mut s);
        write(&mut s, "Це п'ять кілометрів");
        assert_eq!(places(&s), Vec::<String>::new());
        step(&mut s, true);
        step(&mut s, true);
        assert_eq!((on_screen(&s), places(&s)), ("Це п'ять кілометрів", vec!["+п'ять кілометрів".into()]));
    }

    /// The user highlighted a text, pasted another one over it, then the first one again.
    fn highlighted_then_pasted_over_twice() -> AppState {
        let mut s = app("Це 5 км");
        change(&mut s, How::Highlight, None);
        for text in ["Ні.", "Це 5 км"] {
            paste_over(&mut s, text);
        }
        s
    }

    fn paste_over(s: &mut AppState, text: &str) {
        s.speak.text.edit.set_selection(0, s.speak.text.edit.text.len());
        write(s, text);
    }

    /// The text and its places after each of these steps, back or forth.
    fn after_steps(s: &mut AppState, steps: &[bool]) -> Vec<(String, Vec<String>)> {
        let states = steps.iter().map(|back| {
            step(s, *back);
            (on_screen(s).to_owned(), places(s))
        });
        states.collect()
    }

    #[test]
    fn undo_goes_back_over_the_same_text_pasted_later_to_its_highlight() {
        let mut s = highlighted_then_pasted_over_twice();
        let was = |text: &str, places: &[&str]| (text.to_owned(), places.iter().map(|p| (*p).to_owned()).collect());
        let states = [was("Ні.", &[]), was("Це 5 км", &["_5 км"]), was("Це 5 км", &[])];
        assert_eq!(after_steps(&mut s, &[true; 3]), states);
        assert!(!s.speak_box().can_step(true));
    }

    #[test]
    fn redo_does_not_highlight_the_same_text_pasted_later() {
        let mut s = highlighted_then_pasted_over_twice();
        after_steps(&mut s, &[true; 3]);
        let was = |text: &str, places: &[&str]| (text.to_owned(), places.iter().map(|p| (*p).to_owned()).collect());
        let states = [was("Це 5 км", &["_5 км"]), was("Ні.", &[]), was("Це 5 км", &[])];
        assert_eq!(after_steps(&mut s, &[false; 3]), states);
    }

    /// Each of these texts pasted at the end of "Це 5 км.", which is then highlighted.
    fn highlighted_after<'a>(pasted: impl IntoIterator<Item = &'a str>) -> AppState {
        let mut s = app("Це 5 км. ");
        pasted.into_iter().for_each(|text| write(&mut s, text));
        change(&mut s, How::Highlight, None);
        s
    }

    /// Whether the text before the last edit and its highlight are there after one undo, and the same text without the
    /// highlight after two.
    fn undoes_the_edit_and_then_the_highlight(s: &mut AppState, highlighted: &str) {
        let states = [(highlighted.to_owned(), vec!["_5 км".to_owned()]), (highlighted.to_owned(), vec![])];
        assert!(after_steps(s, &[true; 2]) == states);
    }

    #[test]
    fn undo_takes_back_a_highlight_after_more_edits_than_the_history_holds() {
        let mut s = highlighted_after(["x"; 128]);
        let highlighted = on_screen(&s).to_owned();
        write(&mut s, "!");
        undoes_the_edit_and_then_the_highlight(&mut s, &highlighted);
    }

    #[test]
    fn undo_brings_a_highlight_back_from_under_another_text_after_more_edits_than_the_history_holds() {
        let mut s = highlighted_after(["x"; 128]);
        let highlighted = on_screen(&s).to_owned();
        paste_over(&mut s, "Ні.");
        undoes_the_edit_and_then_the_highlight(&mut s, &highlighted);
    }

    #[test]
    fn undo_takes_back_a_highlight_after_larger_edits_than_the_history_holds() {
        let large = "x".repeat(400_000);
        let mut s = highlighted_after([large.as_str(); 2]);
        let highlighted = on_screen(&s).to_owned();
        write(&mut s, &large);
        undoes_the_edit_and_then_the_highlight(&mut s, &highlighted);
    }

    /// As the keyboard writes, which one undo takes back up to the last pause that Rune sees.
    fn type_on(s: &mut AppState, typed: &str) {
        s.with_text_box(|input| _ = input.edit.ime(&rune::Ime::Commit(typed.into())));
        settle(s);
    }

    #[test]
    fn undo_does_not_bring_back_the_places_of_a_replace_that_was_undone_for_the_same_text_pasted() {
        let mut s = app("Це 5 км");
        change(&mut s, How::Replace, None);
        step(&mut s, true);
        for text in ["Це п'ять кілометрів", "Ні."] {
            paste_over(&mut s, text);
        }
        let was = |text: &str| (text.to_owned(), Vec::<String>::new());
        assert_eq!(after_steps(&mut s, &[true]), [was("Це п'ять кілометрів")]);
    }

    #[test]
    fn undo_takes_back_what_was_typed_after_a_highlight_before_the_highlight() {
        let mut s = app("");
        for c in "Це 5 км".chars() {
            type_on(&mut s, &c.to_string());
        }
        change(&mut s, How::Highlight, None);
        type_on(&mut s, " так");
        let was = |text: &str, places: &[&str]| (text.to_owned(), places.iter().map(|p| (*p).to_owned()).collect());
        assert_eq!(after_steps(&mut s, &[true; 2]), [was("Це 5 км", &["_5 км"]), was("Це 5 км", &[])]);
    }

    #[test]
    fn an_accent_after_the_last_letter_of_a_changed_place_belongs_to_it() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        write(&mut s, "\u{301}");
        assert_eq!(places(&s), ["+три\u{301}"]);
        bring_back(&mut s, None);
        assert_eq!(s.speak.text.edit.text, "Дні: 3");
    }

    #[test]
    fn an_accent_after_the_last_letter_of_a_highlighted_place_ends_the_highlight() {
        let mut s = app("Це 5 км");
        change(&mut s, How::Highlight, None);
        write(&mut s, "\u{301}");
        assert_eq!(s.speak.text.normox.spoken(&s.speak.text.edit.text), None);
    }

    /// The Stress action with this selection.
    fn stress(s: &mut AppState, anchor: usize, focus: usize) {
        s.speak.text.edit.set_selection(anchor, focus);
        speak::stress_on_screen(s);
        settle(s);
    }

    #[test]
    fn a_stress_that_carries_a_place_past_the_lines_sent_is_read_by_the_next_answer() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        press(&mut s, How::Highlight, None);
        let last_vowel = s.speak.text.edit.text.find('и').unwrap();
        stress(&mut s, last_vowel, last_vowel);
        reply(&mut s);
        reply(&mut s);
        assert_eq!(s.speak.text.normox.spoken(&s.speak.text.edit.text).as_deref(), Some("Дні: три\u{301}"));
    }

    #[test]
    fn a_place_moved_across_the_start_of_the_lines_sent_is_still_highlighted() {
        // The last line keeps the old range of the second inside the shortened text.
        let mut s = app("Перший рядок.\nДні: 3\nThe last line.");
        change(&mut s, How::Replace, None);
        let of = part(&s, "три");
        press(&mut s, How::Highlight, of);
        s.speak.text.edit.set_selection(0, "Перши".len());
        write(&mut s, "");
        reply(&mut s);
        reply(&mut s);
        assert_eq!(places(&s), ["_3"]);
    }

    #[test]
    fn a_part_with_an_edge_inside_what_a_stress_rewrote_is_asked_again() {
        // The stress rewrites `+а`, where the first part ends and the second starts.
        for of in [0..3, 3..5] {
            let mut s = app("з+амок");
            press(&mut s, How::Replace, Some(of));
            stress(&mut s, 3, 5);
            reply(&mut s);
            assert_eq!((asked(&s).len(), sent(&s).as_str()), (2, "за\u{301}мок"));
        }
    }

    #[test]
    fn a_place_brought_back_while_a_part_waits_leaves_the_part_on_its_words() {
        let mut s = app("5 км і 3");
        change(&mut s, How::Replace, Some("5 км"));
        let three = part(&s, "3");
        press(&mut s, How::Replace, three);
        let five = part(&s, "п'ять кілометрів");
        bring_back(&mut s, five);
        reply(&mut s);
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "5 км і три");
    }

    #[test]
    fn a_request_for_a_line_that_starts_inside_a_place_sends_the_whole_place() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        s.speak.text.edit.set_caret("Дні: т".len());
        write(&mut s, "\n");
        s.speak.text.edit.set_caret(s.speak.text.edit.text.len());
        write(&mut s, " і 5");
        change(&mut s, How::Replace, Some("5"));
        assert_eq!(s.speak.text.edit.text, "Дні: т\nри і п'ять");
    }

    /// Asks to highlight `of`, then undoes or redoes before the answer comes.
    fn highlight_then_step(s: &mut AppState, of: &str, back: bool) {
        let of = part(s, of);
        press(s, How::Highlight, of);
        step(s, back);
        reply(s);
        reply(s);
    }

    #[test]
    fn a_part_waiting_while_a_replace_is_undone_stays_on_its_words() {
        let mut s = app("3 дні і 5");
        change(&mut s, How::Replace, None);
        highlight_then_step(&mut s, "три", true);
        assert_eq!((s.speak.text.edit.text.as_str(), places(&s)), ("3 дні і 5", vec!["_3".into()]));
    }

    #[test]
    fn a_part_waiting_while_a_replace_is_redone_stays_on_its_words() {
        let mut s = app("3 дні і 5");
        change(&mut s, How::Replace, None);
        step(&mut s, true);
        highlight_then_step(&mut s, "3", false);
        assert_eq!(
            (s.speak.text.edit.text.as_str(), places(&s)),
            ("3 дні і п'ять", vec!["_3".into(), "+п'ять".into()])
        );
    }

    #[test]
    fn a_part_waiting_while_bring_back_is_undone_stays_on_its_words() {
        let mut s = app("3 дні і 5");
        change(&mut s, How::Replace, None);
        bring_back(&mut s, None);
        highlight_then_step(&mut s, "5", true);
        assert_eq!((s.speak.text.edit.text.as_str(), places(&s)), ("три дні і 5", vec!["+три".into(), "_5".into()]));
    }

    #[test]
    fn a_part_that_starts_inside_a_replaced_word_covers_no_other_place_after_undo() {
        let mut s = app("3 дні, 5 і 3");
        change(&mut s, How::Replace, None);
        highlight_then_step(&mut s, "ять і ", true);
        assert_eq!(places(&s), ["_5"]);
    }

    #[test]
    fn a_part_on_a_later_line_is_read_again_from_that_line_after_undo() {
        let mut s = app("3 і 5\nЩе 3 і 5");
        change(&mut s, How::Replace, None);
        let last = s.speak.text.edit.text.rfind("п'ять").unwrap();
        press(&mut s, How::Highlight, Some(last..last + "п'ять".len()));
        step(&mut s, true);
        reply(&mut s);
        assert_eq!(sent(&s), "Ще 3 і 5");
        reply(&mut s);
        assert_eq!(places(&s), ["_5"]);
        assert_eq!(s.speak.text.normox.spoken(&s.speak.text.edit.text).as_deref(), Some("3 і 5\nЩе 3 і п'ять"));
    }

    #[test]
    fn a_part_waiting_while_everything_is_brought_back_stays_on_its_words() {
        let mut s = app("3 дні, 5 і 3");
        change(&mut s, How::Replace, None);
        let five = part(&s, "п'ять");
        press(&mut s, How::Highlight, five);
        bring_back(&mut s, None);
        reply(&mut s);
        reply(&mut s);
        assert_eq!((s.speak.text.edit.text.as_str(), places(&s)), ("3 дні, 5 і 3", vec!["_5".into()]));
    }

    #[test]
    fn a_part_of_an_opened_text_is_dropped_when_the_opening_is_undone() {
        let mut s = app("5 км і 3");
        speak::take_text(&mut s, "Лише 7 тут");
        settle(&mut s);
        let seven = part(&s, "7");
        press(&mut s, How::Highlight, seven);
        let (id, old) = (s.speak.text.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        step(&mut s, true);
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!((s.speak.text.edit.text.as_str(), places(&s), asked(&s).len()), ("5 км і 3", vec![], 1));
    }

    #[test]
    fn typing_can_only_highlight_and_reads_just_the_changed_lines() {
        let mut s = app("Перший рядок, 3 дні.\n");
        s.normox.live = Some(How::Highlight);
        wait(&mut s, 1.1);
        reply(&mut s);
        write(&mut s, "За 24 хв");
        wait(&mut s, 1.1);
        assert_eq!(sent(&s), "За 24 хв");
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "Перший рядок, 3 дні.\nЗа 24 хв");
        assert_eq!(places(&s), ["_3", "_24 хв"]);
    }

    #[test]
    fn what_is_undone_or_brought_back_is_left_alone_while_typing() {
        for undo in [true, false] {
            let mut s = app("Це 5 км");
            s.normox.live = Some(How::Replace);
            wait(&mut s, 1.1);
            reply(&mut s);
            if undo {
                step(&mut s, true)
            } else {
                bring_back(&mut s, None)
            }
            assert_eq!((s.speak.text.edit.text.as_str(), places(&s)), ("Це 5 км", vec!["-5 км".into()]));
            s.speak.text.edit.set_caret("Це 5 км".len());
            write(&mut s, " і 3 дні");
            wait(&mut s, 1.1);
            reply(&mut s);
            assert_eq!(
                (s.speak.text.edit.text.as_str(), places(&s)),
                ("Це 5 км і три дні", vec!["-5 км".into(), "+три".into()])
            );
        }
    }

    #[test]
    fn an_answer_for_a_text_edited_meanwhile_is_asked_for_again() {
        let mut s = app("Це 5 км. І 3 дні.");
        let part = part(&s, "3 дні");
        press(&mut s, How::Replace, part);
        let (id, old) = (s.speak.text.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        s.speak.text.edit.set_caret(0);
        s.speak.text.edit.insert("Ось: ");
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!(s.speak.text.edit.text, "Ось: Це 5 км. І 3 дні.");
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "Ось: Це 5 км. І три дні.");
    }

    #[test]
    fn generate_waits_for_what_was_just_typed() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Highlight);
        speak::generate(&mut s);
        speak::generate(&mut s);
        assert_eq!((asked(&s), s.queue.items.len()), (vec!["text.normox"], 0));
        reply(&mut s);
        let item = &s.queue.items[0];
        assert_eq!((item.text.as_str(), &item.params["text"]), ("Це 5 км", &json!("Це 5 км")));
        assert_eq!(item.params["spoken"], "Це п'ять кілометрів");
        assert_eq!(s.queue.items.len(), 1);
    }

    /// While I type has "Це 5 км." read, and the user goes on typing before the engine answers.
    fn typed_on_before_the_answer(s: &mut AppState) {
        s.normox.live = Some(How::Highlight);
        wait(s, 1.1);
        write(s, " Ще 3 дні.");
    }

    #[test]
    fn what_was_typed_after_the_request_is_read_after_its_answer() {
        let mut s = app("Це 5 км.");
        typed_on_before_the_answer(&mut s);
        reply(&mut s);
        wait(&mut s, 1.1);
        reply(&mut s);
        assert_eq!(places(&s), ["_5 км", "_3"]);
    }

    #[test]
    fn what_was_typed_in_a_part_after_the_request_is_read_after_its_answer() {
        let mut s = app("");
        type_in_a_part(&mut s, "Це 5 км.");
        s.with_text_box(|input| input.edit.set_caret(input.edit.text.len()));
        typed_on_before_the_answer(&mut s);
        reply(&mut s);
        wait(&mut s, 1.1);
        reply(&mut s);
        assert_eq!(places(&s), ["_5 км", "_3"]);
    }

    #[test]
    fn a_generate_waits_for_what_was_typed_after_the_request_too() {
        let mut s = app("Це 5 км.");
        typed_on_before_the_answer(&mut s);
        speak::generate(&mut s);
        reply(&mut s);
        assert!(s.queue.items.is_empty());
        reply(&mut s);
        let spoken: Vec<_> = s.queue.items.iter().map(|item| &item.params["spoken"]).collect();
        assert_eq!(spoken, ["Це п'ять кілометрів. Ще три дні."]);
    }

    #[test]
    fn what_was_typed_after_a_request_that_failed_is_read() {
        let mut s = app("Це 5 км.");
        typed_on_before_the_answer(&mut s);
        fail(&mut s);
        wait(&mut s, 1.1);
        assert_eq!(sent(&s), "Це 5 км. Ще 3 дні.");
    }

    #[test]
    fn a_generate_that_waits_goes_on_while_the_parts_of_a_result_hide_the_text() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Highlight);
        speak::generate(&mut s);
        parts::demo(&mut s);
        reply(&mut s);
        assert_eq!(s.queue.items.iter().map(|item| item.text.as_str()).collect::<Vec<_>>(), ["Це 5 км"]);
    }

    #[test]
    fn an_answer_changes_the_text_that_the_parts_of_a_result_hide_by_now() {
        let mut s = app("Це 5 км");
        press(&mut s, How::Replace, None);
        parts::demo(&mut s);
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "Це п'ять кілометрів");
    }

    /// The user pressed Replace for "3 дні", typed "Ось: " before the text and went to the parts of a result. Then the
    /// engine answers for the text from before.
    fn answered_late_behind_the_parts() -> AppState {
        let mut s = app("Це 5 км. І 3 дні.");
        let part = part(&s, "3 дні");
        press(&mut s, How::Replace, part);
        s.speak.text.edit.set_caret(0);
        write(&mut s, "Ось: ");
        s.speak.text.edit.focused = false;
        parts::demo(&mut s);
        reply(&mut s);
        wait(&mut s, 5.0);
        s
    }

    #[test]
    fn a_text_edited_after_the_press_is_not_sent_again_while_the_parts_of_a_result_hide_it() {
        let s = answered_late_behind_the_parts();
        assert_eq!((asked(&s), s.speak.text.edit.focused), (vec!["text.normox"], false));
        assert_eq!(s.speak.text.edit.text, "Ось: Це 5 км. І 3 дні.");
    }

    #[test]
    fn a_text_edited_after_the_press_is_asked_for_again_once_it_is_back_from_the_parts_of_a_result() {
        let mut s = answered_late_behind_the_parts();
        parts::close(&mut s);
        settle(&mut s);
        assert_eq!(asked(&s), ["text.normox", "text.normox"]);
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "Ось: Це 5 км. І три дні.");
    }

    /// The user pressed Replace, typed "Ось: " before the text, pressed Generate and went to the parts of a result. Then
    /// the engine answers for the text from before.
    fn generating_behind_the_parts() -> AppState {
        let mut s = app("Це 5 км");
        press(&mut s, How::Replace, None);
        s.speak.text.edit.set_caret(0);
        write(&mut s, "Ось: ");
        speak::generate(&mut s);
        s.speak.text.edit.focused = false;
        parts::demo(&mut s);
        reply(&mut s);
        s
    }

    #[test]
    fn a_generate_that_waits_for_a_text_edited_meanwhile_goes_on_behind_the_parts_of_a_result() {
        let mut s = generating_behind_the_parts();
        reply(&mut s);
        let made: Vec<_> = s.queue.items.iter().map(|item| item.text.as_str()).collect();
        assert_eq!(made, ["Ось: Це п'ять кілометрів"]);
    }

    #[test]
    fn a_generate_that_goes_on_behind_the_parts_of_a_result_does_not_focus_the_text_they_hide() {
        assert!(!generating_behind_the_parts().speak.text.edit.focused);
    }

    #[test]
    fn a_text_typed_just_before_the_parts_of_a_result_open_is_read_only_once_it_is_back() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        write(&mut s, "Це 5 км");
        parts::demo(&mut s);
        wait(&mut s, 5.0);
        assert!(asked(&s).is_empty());
        parts::close(&mut s);
        settle(&mut s);
        assert_eq!(sent(&s), "Це 5 км");
    }

    #[test]
    fn a_highlight_moves_with_a_text_typed_just_before_the_parts_of_a_result_open() {
        let mut s = app("Це 5 км");
        change(&mut s, How::Highlight, None);
        s.speak.text.edit.set_caret(0);
        s.speak.text.edit.insert("Ні. ");
        parts::demo(&mut s);
        settle(&mut s);
        let mut next = Places::default();
        next.restore(&s.speak.text.normox.saved().unwrap(), "Ні. Це 5 км");
        assert_eq!(next.marks.len(), 1);
    }

    /// Part 1 of a result that Normox reads is open, and this is its text now.
    fn type_in_a_part(s: &mut AppState, typed: &str) {
        let language = speak::language(s);
        parts::demo_of(s, &language, "omnivoice");
        parts::press(s, 1);
        s.with_text_box(|input| input.edit.text = typed.into());
    }

    fn on_screen(s: &AppState) -> &str {
        &s.text_box().unwrap().input.edit.text
    }

    /// The texts that Normox was asked about.
    fn read(s: &AppState) -> Vec<&str> {
        let asked = s.shell.asked.as_ref().unwrap().iter().filter(|(method, _)| method == "text.normox");
        asked.map(|(_, params)| params["text"].as_str().unwrap()).collect()
    }

    #[test]
    fn typing_in_a_part_has_only_the_text_of_the_part_read() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        write(&mut s, "Це 5 км");
        type_in_a_part(&mut s, "7 км");
        wait(&mut s, 5.0);
        assert_eq!(read(&s), ["7 км"]);
    }

    #[test]
    fn a_text_typed_in_a_part_is_read_after_a_pause() {
        let mut s = app("");
        s.normox.live = Some(How::Replace);
        type_in_a_part(&mut s, "Ще 3 дні");
        wait(&mut s, 0.5);
        assert!(asked(&s).is_empty(), "still typing");
        wait(&mut s, 0.6);
        reply(&mut s);
        assert_eq!(on_screen(&s), "Ще три дні");
    }

    #[test]
    fn an_answer_goes_to_the_part_that_asked() {
        let mut s = app("5 км");
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        reply(&mut s);
        assert_eq!((s.speak.text.edit.text.as_str(), on_screen(&s)), ("5 км", "три дні"));
    }

    #[test]
    fn a_part_asks_while_the_text_that_it_hides_still_waits_for_its_answer() {
        let mut s = app("5 км");
        press(&mut s, How::Replace, None);
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        reply_to(&mut s, 2);
        reply_to(&mut s, 1);
        assert_eq!((s.speak.text.edit.text.as_str(), on_screen(&s)), ("п'ять кілометрів", "три дні"));
    }

    #[test]
    fn an_answer_for_a_part_that_is_closed_by_now_does_nothing() {
        let mut s = app("3 дні");
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        parts::press(&mut s, 2);
        s.with_text_box(|input| input.edit.text = "3 дні".into());
        reply(&mut s);
        let second = on_screen(&s).to_owned();
        parts::press(&mut s, 1);
        settle(&mut s);
        assert_eq!([&s.speak.text.edit.text, &second, on_screen(&s)], ["3 дні"; 3]);
        assert_eq!(read(&s), ["3 дні"]);
    }

    #[test]
    fn an_answer_for_a_part_does_nothing_after_the_way_back() {
        let mut s = app("3 дні");
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        parts::close(&mut s);
        settle(&mut s);
        reply(&mut s);
        assert_eq!((s.speak.text.edit.text.as_str(), read(&s).len()), ("3 дні", 1));
    }

    #[test]
    fn a_part_can_ask_again_after_the_engine_started_anew() {
        let mut s = app("");
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        on_engine(&mut s, &EngineMsg::Ready(Box::default()));
        assert!(s.text_box().unwrap().input.normox.ask.is_none());
    }

    #[test]
    fn a_part_edited_after_the_press_is_asked_for_again_at_once() {
        let mut s = app("");
        type_in_a_part(&mut s, "Це 5 км. І 3 дні.");
        press(&mut s, How::Replace, Some("Це 5 км. І ".len().."Це 5 км. І 3 дні".len()));
        s.with_text_box(|input| {
            input.edit.set_caret(0);
            input.edit.insert("Ось: ");
        });
        reply(&mut s);
        reply(&mut s);
        assert_eq!(on_screen(&s), "Ось: Це 5 км. І три дні.");
    }

    #[test]
    fn while_i_type_reads_a_text_on_the_screen_that_it_had_read_before_once_it_is_turned_on_again() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        type_in_a_part(&mut s, "3 дні");
        wait(&mut s, 1.1);
        reply(&mut s);
        set_live(&mut s, None);
        set_live(&mut s, Some(How::Highlight));
        wait(&mut s, 5.0);
        assert_eq!(read(&s), ["3 дні", "3 дні"]);
    }

    /// While I type was turned off and on while it read the first of two lines, the only one edited.
    fn turned_on_again_during_a_read() -> AppState {
        let mut s = app("Ще 3 дні.\nЦе 5 км.");
        s.normox.live = Some(How::Highlight);
        s.speak.text.normox.unread = None;
        s.speak.text.edit.set_caret(0);
        write(&mut s, "Ні. ");
        wait(&mut s, 1.1);
        set_live(&mut s, None);
        set_live(&mut s, Some(How::Highlight));
        s
    }

    /// The engine answers what Normox was asked last.
    fn reply_to_normox(s: &mut AppState) {
        let number = asked(s).iter().rposition(|method| *method == "text.normox").unwrap() + 1;
        reply_to(s, number);
    }

    #[test]
    fn while_i_type_turned_on_again_during_a_read_reads_the_whole_text_after_the_answer() {
        let mut s = turned_on_again_during_a_read();
        reply_to_normox(&mut s);
        wait(&mut s, 1.1);
        assert_eq!(read(&s), ["Ні. Ще 3 дні.", "Ні. Ще 3 дні.\nЦе 5 км."]);
    }

    #[test]
    fn a_generate_waits_for_the_whole_text_that_while_i_type_reads_once_it_is_turned_on_again() {
        let mut s = turned_on_again_during_a_read();
        speak::generate(&mut s);
        reply_to_normox(&mut s);
        assert!(s.queue.items.is_empty());
        reply_to_normox(&mut s);
        let said = said(s.queue.items[0].params["spoken_pieces"].as_array().unwrap());
        assert_eq!(said, "Ні. Ще три дні.\nЦе п'ять кілометрів.");
    }

    #[test]
    fn while_i_type_turned_on_never_reads_a_text_that_was_not_on_the_screen() {
        let mut s = app("5 км");
        type_in_a_part(&mut s, "3 дні");
        parts::press(&mut s, 2);
        s.with_text_box(|input| input.edit.text = "7 км".into());
        set_live(&mut s, Some(How::Highlight));
        wait(&mut s, 1.1);
        reply(&mut s);
        parts::press(&mut s, 1);
        wait(&mut s, 5.0);
        parts::close(&mut s);
        wait(&mut s, 5.0);
        assert_eq!(read(&s), ["7 км"]);
    }

    #[test]
    fn while_i_type_reads_nothing_of_an_opened_part_but_what_the_user_changes() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        let language = speak::language(&s);
        parts::demo_of(&mut s, &language, "omnivoice");
        parts::press(&mut s, 6);
        wait(&mut s, 5.0);
        assert_eq!(read(&s), Vec::<&str>::new());
        s.with_text_box(|input| input.edit.set_caret(input.edit.text.len()));
        write(&mut s, "!");
        wait(&mut s, 1.1);
        assert_eq!(read(&s), ["Стіни тут завтовшки 3 м.!"]);
    }

    #[test]
    fn a_part_left_before_the_pause_was_over_is_read_a_pause_after_it_is_back() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        type_in_a_part(&mut s, "3 дні");
        parts::press(&mut s, 2);
        wait(&mut s, 5.0);
        parts::press(&mut s, 1);
        wait(&mut s, 0.5);
        assert_eq!(read(&s), Vec::<&str>::new());
        wait(&mut s, 0.6);
        assert_eq!(read(&s), ["3 дні"]);
    }

    #[test]
    fn a_generate_that_waits_goes_on_while_a_part_waits_too() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Highlight);
        speak::generate(&mut s);
        type_in_a_part(&mut s, "3 дні");
        press(&mut s, How::Replace, None);
        reply_to(&mut s, 1);
        assert_eq!(s.queue.items.iter().map(|item| item.text.as_str()).collect::<Vec<_>>(), ["Це 5 км"]);
        assert_eq!(on_screen(&s), "3 дні");
    }

    #[test]
    fn an_answer_for_the_text_that_an_open_part_hides_leaves_the_part_as_it_is() {
        let mut s = app("5 км");
        press(&mut s, How::Replace, None);
        type_in_a_part(&mut s, "5 км");
        settle(&mut s);
        reply(&mut s);
        assert_eq!((s.speak.text.edit.text.as_str(), on_screen(&s)), ("п'ять кілометрів", "5 км"));
    }

    #[test]
    fn typing_in_a_part_does_not_move_the_words_that_wait_in_the_text_it_hides() {
        let mut s = app("Це 3 і 5 км");
        let of = part(&s, "5 км");
        press(&mut s, How::Replace, of);
        type_in_a_part(&mut s, "Ні. Це 3 і 5 км");
        settle(&mut s);
        reply(&mut s);
        assert_eq!(s.speak.text.edit.text, "Це 3 і п'ять кілометрів");
    }

    /// The edits of parts that the engine was sent.
    fn noted(s: &AppState) -> Vec<&Value> {
        let asked = s.shell.asked.as_ref().unwrap().iter().filter(|(method, _)| method == "parts.note");
        asked.map(|(_, params)| &params["edit"]).collect()
    }

    /// The user highlighted all places of a part, whose text is this now.
    fn highlighted_in_a_part(typed: &str) -> AppState {
        let mut s = app("");
        type_in_a_part(&mut s, typed);
        press(&mut s, How::Highlight, None);
        reply(&mut s);
        s
    }

    #[test]
    fn the_words_that_highlight_has_a_part_say_go_to_the_engine_with_its_text() {
        let mut s = highlighted_in_a_part("\nЦе 5 км. ");
        parts::store(&mut s);
        let pieces = json!([{ "text": "Це " }, { "text": "п'ять кілометрів", "was": "5 км" }, { "text": "." }]);
        assert_eq!(noted(&s), [&json!({ "text": "Це 5 км.", "pieces": pieces })]);
    }

    /// The user highlighted all places of a part and left its text as it was.
    fn only_highlighted_in_a_part() -> AppState {
        let mut s = app("");
        let language = speak::language(&s);
        parts::demo_of(&mut s, &language, "omnivoice");
        parts::press(&mut s, 6);
        parts::settle(&mut s);
        press(&mut s, How::Highlight, None);
        reply(&mut s);
        s
    }

    #[test]
    fn a_highlight_alone_makes_an_edit_of_a_part() {
        let mut s = only_highlighted_in_a_part();
        parts::store(&mut s);
        let [edit] = noted(&s)[..] else { panic!("{:?}", noted(&s)) };
        assert_eq!(edit["text"], on_screen(&s));
        assert_eq!(edit["pieces"][1]["was"], "5");
    }

    #[test]
    fn a_highlight_taken_back_leaves_no_edit_of_a_part() {
        let mut s = only_highlighted_in_a_part();
        parts::press(&mut s, 6);
        parts::settle(&mut s);
        let note = asked(&s).len() as u64;
        shell::engine_says(&mut s, &EngineMsg::Response { id: note, result: Ok(json!({})) });
        parts::press(&mut s, 6);
        step(&mut s, true);
        parts::store(&mut s);
        assert_eq!(noted(&s).last(), Some(&&Value::Null));
    }

    #[test]
    fn a_highlight_in_a_part_goes_to_the_engine_after_a_pause() {
        let mut s = only_highlighted_in_a_part();
        let mut sent = |seconds: f64| {
            s.shell.now += seconds;
            settle(&mut s);
            parts::settle(&mut s);
            noted(&s).len()
        };
        assert_eq!([0.0, 0.9, 0.1].map(&mut sent), [0, 0, 1]);
    }

    /// The text that these are pieces of.
    fn written(pieces: &Value) -> String {
        pieces.as_array().unwrap().iter().filter_map(|p| p.get("was").unwrap_or(&p["text"]).as_str()).collect()
    }

    /// Each place of these pieces: what is written there and what is said.
    fn said_at(pieces: &Value) -> Vec<(String, String)> {
        let marks = Places::of_pieces(&written(pieces), Some(pieces)).marks;
        marks.into_iter().map(|m| (m.was, m.said)).collect()
    }

    #[test]
    fn words_that_are_only_said_join_the_written_word_beside_them() {
        let only = |words: &str| json!({ "text": words, "was": "" });
        let number = || json!({ "text": "пять километров", "was": "5 км" });
        let plain = |text: &str| json!({ "text": text });
        let cases = [
            (json!([only("Всем "), plain("Привет, друг.")]), "Привет,", "Всем Привет,"),
            (json!([plain("Привет, "), only("мой "), plain("друг.")]), "друг.", "мой друг."),
            (json!([plain("Привет,"), only(" мой"), plain(" друг.")]), "друг.", "мой друг."),
            (json!([plain("Привет, друг."), only(" Пока.")]), "друг.", "друг. Пока."),
            (json!([plain("При"), only("-"), plain("вет, друг.")]), "Привет,", "При-вет,"),
            (json!([only("Всем"), plain(" привет.")]), " привет.", "Всем привет."),
            (json!([plain("Привет,"), json!({ "text": " мой ", "was": " " }), plain("друг.")]), "друг.", "мой друг."),
            (json!([plain("До "), only("всего "), number(), plain(".")]), "5 км", "всего пять километров"),
            (json!([plain("До "), number(), plain("."), only(" Да.")]), "5 км.", "пять километров. Да."),
            (json!([only("Ну, "), only("всем "), plain("привет.")]), "привет.", "Ну, всем привет."),
            (json!([plain("Привет."), only(" Да"), only("лее.")]), "Привет.", "Привет. Далее."),
        ];
        for (pieces, was, said) in cases {
            assert_eq!(said_at(&pieces), [(was.to_owned(), said.to_owned())], "{pieces}");
        }
    }

    #[test]
    fn a_piece_that_says_just_what_is_written_highlights_nothing() {
        for same in ["", " ", "Привет,"] {
            let pieces = json!([{ "text": same, "was": same }, { "text": " друг." }]);
            assert_eq!(said_at(&pieces), [], "{pieces}");
        }
    }

    /// Part 1 is open, whose text has these pieces.
    fn a_part_of(pieces: &Value) -> AppState {
        let (mut s, text) = (app(""), written(pieces));
        type_in_a_part(&mut s, &text);
        s.with_text_box(|input| input.normox = Places::of_pieces(&text, Some(pieces)));
        s
    }

    fn said_on_screen(s: &AppState) -> String {
        let input = s.text_box().unwrap().input;
        input.normox.spoken(&input.edit.text).unwrap_or_else(|| input.edit.text.clone())
    }

    /// "Це 5 км." with one more word said before the number.
    fn with_a_word_before_the_number() -> AppState {
        let number = json!({ "text": "п'ять кілометрів", "was": "5 км" });
        a_part_of(&json!([{ "text": "Це " }, { "text": "аж ", "was": "" }, number, { "text": "." }]))
    }

    #[test]
    fn replace_writes_the_words_that_were_only_said() {
        let mut s = with_a_word_before_the_number();
        change(&mut s, How::Replace, None);
        assert_eq!((on_screen(&s), places(&s)), ("Це аж п'ять кілометрів.", vec!["+аж п'ять кілометрів".into()]));
    }

    #[test]
    fn a_part_is_read_again_after_the_highlight_of_a_word_that_was_only_said() {
        let mut s = with_a_word_before_the_number();
        change(&mut s, How::Replace, None);
        let word = "Це ".len().."Це аж ".len();
        press(&mut s, How::Highlight, Some(word));
        reply(&mut s);
        change(&mut s, How::Highlight, None);
        assert_eq!((on_screen(&s), said_on_screen(&s).as_str()), ("Це 5 км.", "Це аж п'ять кілометрів."));
    }

    #[test]
    fn a_part_is_read_again_after_a_word_that_was_only_said_is_brought_back_while_typing() {
        let mut s = with_a_word_before_the_number();
        s.normox.live = Some(How::Highlight);
        change(&mut s, How::Replace, None);
        bring_back(&mut s, Some("Це ".len().."Це аж ".len()));
        change(&mut s, How::Highlight, None);
        assert_eq!((on_screen(&s), said_on_screen(&s).as_str()), ("Це 5 км.", "Це аж п'ять кілометрів."));
    }

    #[test]
    fn a_highlight_moves_with_what_was_typed_in_a_part_just_before_it_closed() {
        let mut s = highlighted_in_a_part("5 км");
        s.with_text_box(|input| {
            input.edit.set_caret(0);
            input.edit.insert("Ще ");
        });
        parts::press(&mut s, 2);
        parts::store(&mut s);
        let pieces = json!([{ "text": "Ще " }, { "text": "п'ять кілометрів", "was": "5 км" }]);
        assert_eq!(noted(&s), [&json!({ "text": "Ще 5 км", "pieces": pieces })]);
    }

    #[test]
    fn a_new_engine_is_not_sent_the_text_that_the_parts_of_a_result_hide() {
        let mut s = app("");
        s.normox.live = Some(How::Highlight);
        write(&mut s, "Це 5 км");
        wait(&mut s, 1.1);
        parts::demo(&mut s);
        on_engine(&mut s, &EngineMsg::Ready(Box::default()));
        wait(&mut s, 5.0);
        assert_eq!(asked(&s), ["text.normox"]);
    }

    #[test]
    fn a_part_is_read_again_after_a_sign_that_is_not_said_was_replaced_beside_another_place() {
        let number = json!({ "text": "п'ять кілометрів", "was": "5 км" });
        let mut s = a_part_of(&json!([{ "text": "Це " }, { "text": "", "was": "*" }, number, { "text": "." }]));
        for sign_or_number in ["Це *".len().."Це *5 км".len(), "Це ".len().."Це *".len()] {
            press(&mut s, How::Replace, Some(sign_or_number));
            reply(&mut s);
        }
        change(&mut s, How::Highlight, None);
        assert_eq!((on_screen(&s), said_on_screen(&s).as_str()), ("Це 5 км.", "Це п'ять кілометрів."));
    }

    /// What these pieces of a text say once the user typed this in the place of its bytes `at`.
    fn said_after(pieces: &Value, at: Range<usize>, typed: &str) -> String {
        let mut s = a_part_of(pieces);
        s.with_text_box(|input| input.edit.set_selection(at.start, at.end));
        write(&mut s, typed);
        said_on_screen(&s)
    }

    /// "Привет, друг." with one more word said before it.
    fn with_a_word_before_the_text() -> Value {
        json!([{ "text": "Всем ", "was": "" }, { "text": "Привет, друг." }])
    }

    #[test]
    fn words_that_are_only_said_stay_when_the_text_elsewhere_is_edited() {
        let (hello, all) = ("Привет,".len(), "Привет, друг.".len());
        let cases = [
            (all..all, " Пока.", "Всем Привет, друг. Пока."),
            (hello + 1..all, "мир!", "Всем Привет, мир!"),
            (0..0, "Ну. ", "Ну. Всем Привет, друг."),
        ];
        for (at, typed, said) in cases {
            assert_eq!(said_after(&with_a_word_before_the_text(), at.clone(), typed), said, "{typed:?} at {at:?}");
        }
    }

    #[test]
    fn words_that_are_only_said_go_with_a_change_of_the_word_beside_them() {
        let (hello, all) = ("Привет,".len(), "Привет, друг.".len());
        let cases = [
            (0..all, "До завтра.", "До завтра."),
            (0..hello, "Пока,", "Пока, друг."),
            (hello - 1..hello, "!", "Привет! друг."),
            (0..hello + 1, "", "друг."),
        ];
        for (at, typed, said) in cases {
            assert_eq!(said_after(&with_a_word_before_the_text(), at.clone(), typed), said, "{typed:?} at {at:?}");
        }
    }

    #[test]
    fn white_space_in_the_place_of_the_last_words_says_nothing_of_what_was_only_said_after_them() {
        let only = |words: &str| json!({ "text": words, "was": "" });
        let pieces = json!([{ "text": "До реки 5 км." }, only("Да"), only("лее.")]);
        let mut s = a_part_of(&pieces);
        s.with_text_box(|input| input.edit.set_selection("До реки ".len(), "До реки 5 км.".len()));
        write(&mut s, "  ");
        parts::store(&mut s);
        assert_eq!(noted(&s), [&json!({ "text": "До реки" })]);
    }

    #[test]
    fn generate_sends_the_text_in_the_pieces_that_are_spoken() {
        let mut s = app(" Це 5 км і 3 дні.\n");
        change(&mut s, How::Highlight, None);
        speak::generate(&mut s);
        let pieces = json!([
            { "text": "Це " },
            { "text": "п'ять кілометрів", "was": "5 км" },
            { "text": " і " },
            { "text": "три", "was": "3" },
            { "text": " дні." },
        ]);
        assert_eq!(s.queue.items[0].params["spoken_pieces"], pieces);
    }

    #[test]
    fn a_text_that_is_one_highlighted_place_is_sent_as_one_piece() {
        let mut s = app("5 км");
        change(&mut s, How::Highlight, None);
        speak::generate(&mut s);
        assert_eq!(s.queue.items[0].params["spoken_pieces"], json!([{ "text": "п'ять кілометрів", "was": "5 км" }]));
    }

    #[test]
    fn a_text_edited_while_generate_waits_is_still_generated() {
        let edits = [(None, "Так.\nЦе 6 км", "Так.\nЦе 6 км"), (Some(How::Highlight), "Так.\n\n", "Так.")];
        for (live, left, made) in edits {
            let mut s = app("Так.\n");
            s.normox.live = Some(How::Highlight);
            wait(&mut s, 1.1);
            reply(&mut s);
            write(&mut s, "Це 5 км");
            speak::generate(&mut s);
            let (id, old) = (s.speak.text.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
            set_live(&mut s, live);
            s.speak.text.edit = TextEdit::new(left);
            on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
            assert_eq!(s.queue.items.iter().map(|item| item.text.as_str()).collect::<Vec<_>>(), [made]);
        }
    }

    #[test]
    fn with_while_i_type_turned_off_a_new_press_adds_the_text_at_once_and_only_once() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Replace);
        speak::generate(&mut s);
        let (id, late) = (s.speak.text.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        assert!(s.queue.items.is_empty());
        set_live(&mut s, None);
        speak::generate(&mut s);
        assert_eq!(s.queue.items.len(), 1);
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(late) });
        assert_eq!((s.queue.items.len(), s.speak.text.edit.text.as_str()), (1, "Це 5 км"));
    }

    #[test]
    fn a_failure_is_said_once_and_the_text_is_still_generated() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Replace);
        speak::generate(&mut s);
        fail(&mut s);
        assert_eq!((s.shell.toasts.len(), s.queue.items.len()), (1, 1));
        wait(&mut s, 5.0);
        assert_eq!(asked(&s).iter().filter(|method| **method == "text.normox").count(), 1);
    }

    /// While I type is on over "Це 5 км" in Speak, and the user typed this in part 1 of a result and pressed Make again.
    fn making_a_part(live: How, typed: &str) -> AppState {
        let mut s = app("Це 5 км");
        s.normox.live = Some(live);
        type_in_a_part(&mut s, typed);
        parts::again::press(&mut s);
        s
    }

    /// What the queue has: the part of a task that makes one, and the text.
    fn added(s: &AppState) -> Vec<(Option<u64>, &str)> {
        let parts = s.queue.items.iter().map(|item| (item, &item.params["parts"][0]));
        parts.map(|(item, part)| (part["part"].as_u64(), part["text"].as_str().unwrap_or(&item.text))).collect()
    }

    #[test]
    fn make_again_waits_for_what_was_just_typed() {
        let mut s = making_a_part(How::Replace, "Ще 3 дні");
        assert_eq!((read(&s), added(&s)), (vec!["Ще 3 дні"], vec![]));
        reply(&mut s);
        assert_eq!(added(&s), [(Some(1), "Ще три дні")]);
    }

    #[test]
    fn make_again_sends_the_words_of_a_place_that_was_only_highlighted_during_its_wait() {
        let mut s = making_a_part(How::Highlight, "Ще 3 дні");
        reply(&mut s);
        let part = &s.queue.items[0].params["parts"][0];
        assert_eq!((&part["text"], said_at(&part["pieces"])), (&json!("Ще 3 дні"), vec![("3".into(), "три".into())]));
    }

    #[test]
    fn two_presses_of_make_again_during_one_wait_make_one_task() {
        let mut s = making_a_part(How::Replace, "Ще 3 дні");
        parts::again::press(&mut s);
        reply(&mut s);
        assert_eq!((read(&s).len(), added(&s)), (1, vec![(Some(1), "Ще три дні")]));
    }

    #[test]
    fn make_again_waits_for_what_was_typed_during_its_wait_too() {
        let mut s = making_a_part(How::Replace, "Ще 3 дні");
        s.with_text_box(|input| input.edit.set_caret(input.edit.text.len()));
        write(&mut s, " і 5 км");
        reply(&mut s);
        assert_eq!(added(&s), []);
        reply(&mut s);
        assert_eq!(added(&s), [(Some(1), "Ще три дні і п'ять кілометрів")]);
    }

    #[test]
    fn make_again_waits_for_a_replace_that_the_user_pressed_before_it() {
        let mut s = app("");
        type_in_a_part(&mut s, "Ще 3 дні");
        press(&mut s, How::Replace, None);
        parts::again::press(&mut s);
        assert_eq!(added(&s), []);
        reply(&mut s);
        assert_eq!(added(&s), [(Some(1), "Ще три дні")]);
    }

    #[test]
    fn make_again_does_not_wait_for_a_text_that_was_read() {
        let mut s = app("");
        s.normox.live = Some(How::Replace);
        type_in_a_part(&mut s, "Ще 3 дні");
        wait(&mut s, 1.1);
        reply(&mut s);
        parts::again::press(&mut s);
        assert_eq!((read(&s).len(), added(&s)), (1, vec![(Some(1), "Ще три дні")]));
    }

    #[test]
    fn a_failure_is_said_once_and_the_part_is_still_made() {
        let mut s = making_a_part(How::Replace, "Ще 3 дні");
        fail(&mut s);
        assert_eq!((s.shell.toasts.len(), added(&s)), (1, vec![(Some(1), "Ще 3 дні")]));
    }

    #[test]
    fn an_engine_that_stops_ends_the_wait_of_make_again() {
        let mut s = making_a_part(How::Replace, "Ще 3 дні");
        on_engine(&mut s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        on_engine(&mut s, &EngineMsg::Ready(Box::default()));
        wait(&mut s, 5.0);
        reply(&mut s);
        assert_eq!((on_screen(&s), added(&s)), ("Ще три дні", vec![]));
    }

    /// Generate waits for the text that a part hides, whose own Make again waits too.
    fn both_wait() -> AppState {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Replace);
        speak::generate(&mut s);
        type_in_a_part(&mut s, "Ще 3 дні");
        parts::again::press(&mut s);
        assert_eq!((read(&s).len(), added(&s)), (2, vec![]));
        s
    }

    #[test]
    fn the_answer_for_a_part_does_not_send_the_text_that_it_hides() {
        let mut s = both_wait();
        reply_to(&mut s, 2);
        assert_eq!(added(&s), [(Some(1), "Ще три дні")]);
    }

    #[test]
    fn the_answer_for_a_hidden_text_does_not_send_the_part() {
        let mut s = both_wait();
        reply_to(&mut s, 1);
        assert_eq!(added(&s), [(None, "Це п'ять кілометрів")]);
    }

    #[test]
    fn a_highlighted_place_that_is_edited_is_read_again_and_a_replaced_one_keeps_the_edit() {
        let mut s = app("Це 5 км і 3 дні.");
        change(&mut s, How::Highlight, Some("5 км"));
        change(&mut s, How::Replace, Some("3"));
        s.speak.text.edit.set_caret("Це 5".len());
        write(&mut s, "0");
        assert_eq!(places(&s), ["+три"]);
        let at = part(&s, "три").unwrap();
        s.speak.text.edit.set_selection(at.start, at.end);
        write(&mut s, "чотири");
        change(&mut s, How::Replace, None);
        assert_eq!(places(&s).last().unwrap(), "+чотири");
        change(&mut s, How::Highlight, Some("чотири"));
        assert!(
            s.speak.text.normox.spoken(&s.speak.text.edit.text).unwrap().ends_with("чотири дні."),
            "the edit is what is said"
        );
    }

    #[test]
    fn another_reading_settles_an_unsure_place_both_ways() {
        for (how, text) in [(How::Replace, "По сьоме."), (How::Highlight, "По 7.")] {
            let mut s = app("По 7.");
            change(&mut s, how, None);
            assert!(places(&s)[0].contains('?'));
            s.speak.text.normox.choose(&mut s.speak.text.edit, 0, "сьоме", false);
            assert_eq!(s.speak.text.edit.text, text);
            assert!(!places(&s)[0].contains('?'));
            assert_eq!(s.speak.text.normox.spoken(text).unwrap_or(text.into()), "По сьоме.");
            step(&mut s, true);
            assert!(places(&s)[0].contains('?'));
        }
    }

    #[test]
    fn the_marks_come_back_with_their_text_after_a_restart() {
        let mut s = app("Це 5 км, по 7.");
        change(&mut s, How::Replace, Some("5"));
        change(&mut s, How::Highlight, Some("7"));
        assert!(s.speak.text.normox.take_unsaved() && !s.speak.text.normox.take_unsaved());
        let (saved, text) = (s.speak.text.normox.saved().unwrap(), s.speak.text.edit.text.clone());
        let mut next = Places::default();
        next.restore(&saved, "another text");
        assert!(next.marks.is_empty());
        next.restore(&saved, &text);
        assert_eq!((&next.marks, next.spoken(&text)), (&s.speak.text.normox.marks, s.speak.text.normox.spoken(&text)));
        let old = json!({ "text": "7 a", "marks": [{ "at": { "start": 0, "end": 1 }, "was": "7", "said": "сім" }] });
        next.restore(&old.to_string(), "7 a");
        assert_eq!(next.marks.len(), 1);
    }

    #[test]
    fn a_late_answer_does_not_touch_a_text_opened_meanwhile() {
        let mut s = app("Це 5 км.");
        press(&mut s, How::Replace, None);
        let (id, old) = (s.speak.text.normox.ask.as_ref().unwrap().id, answer("Це 5 км."));
        speak::take_text(&mut s, "Інший текст, 7 км.");
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!(s.speak.text.edit.text, "Інший текст, 7 км.");
        assert_eq!(asked(&s), ["text.normox"]);
    }

    #[test]
    fn turning_a_switch_on_fetches_the_models() {
        let mut s = app("");
        turn(&mut s, "uk");
        assert_eq!(s.shell.asked.as_ref().unwrap()[0], ("normox.prepare".into(), json!({ "language": "uk" })));
        turn(&mut s, "uk");
        set_live(&mut s, Some(How::Highlight));
        set_live(&mut s, Some(How::Replace));
        assert_eq!(asked(&s), ["normox.prepare", "normox.prepare"]);
    }
}

#[cfg(all(test, not(feature = "appstore")))]
mod away_tests {
    use super::*;
    use crate::ui::away::Where;
    use crate::ui::cloud;
    use crate::ui::cloud::chooser::tests::ORDER_CHANGED;
    use crate::ui::speak::away_tests::{PRICE_CHANGED, choose, chosen, made, one_part, raise_the_price, seen, toasts};

    const CLOUD: Where = Where::Cloud { tier: 0 };
    const REWORDED: &str = "Normox changed the text, so the price may be different. Choose again.";

    /// Generate was pressed with this place on its button, and Normox still reads the text.
    fn pressed(place: Where) -> AppState {
        let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
        choose(&mut s, place);
        s.shell.normox_languages = vec![speak::language(&s)];
        s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
        s.speak.text.normox = Places::default();
        speak::generate(&mut s);
        assert!(s.speak.text.normox.ask.is_some() && s.queue.items.is_empty());
        s.shell.toasts.clear();
        s
    }

    fn reply(s: &mut AppState, said: Option<&str>) {
        s.shell.now += 2.0;
        let id = s.speak.text.normox.ask.as_ref().unwrap().id;
        let text = asked(s).pop().unwrap();
        let pieces = match said {
            Some(said) => json!([{ "text": text.strip_suffix("5 km").unwrap() }, { "text": said, "was": "5 km" }]),
            None => json!([{ "text": text }]),
        };
        on_engine(s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": pieces })) });
    }

    fn fail(s: &mut AppState) {
        s.shell.now += 2.0;
        let id = s.speak.text.normox.ask.as_ref().unwrap().id;
        let error = crate::engine::protocol::EngineError {
            code: "not_ready".into(),
            message: "No internet.".into(),
            detail: None,
            reason: None,
        };
        on_engine(s, &EngineMsg::Response { id, result: Err(error) });
    }

    #[test]
    fn a_press_for_this_computer_stays_here_when_the_cloud_is_chosen_while_it_waits() {
        for answer in [(|s| reply(s, None)) as fn(&mut AppState), |s| reply(s, Some("five kilometers")), fail] {
            let mut s = pressed(Where::Here);
            choose(&mut s, CLOUD);
            answer(&mut s);
            assert_eq!(made(&s), ["here"]);
        }
    }

    #[test]
    fn a_press_for_the_cloud_is_sent_once_when_nothing_changed_while_it_waited() {
        let mut s = pressed(CLOUD);
        reply(&mut s, None);
        assert_eq!(made(&s), ["cloud"]);
    }

    const UNREAD: &str = "Nothing was sent, because Normox did not read the text. No internet. Press again, or turn \
                          Normox off.";

    #[test]
    fn a_press_for_the_cloud_sends_nothing_when_normox_fails_and_the_next_one_asks_it_again() {
        let mut s = pressed(CLOUD);
        for _ in 0..2 {
            s.shell.toasts.clear();
            fail(&mut s);
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![UNREAD]));
            assert_eq!(s.speak.chooser.place(), CLOUD, "the choice stays");
            for _ in 0..5 {
                s.shell.now += 5.0;
                shell::settle(&mut s, &mut rune::Tx::default());
            }
            assert!(s.speak.text.normox.ask.is_none(), "only a press asks again");
            seen(&mut s);
            speak::generate(&mut s);
            assert!(s.speak.text.normox.ask.is_some() && made(&s).is_empty());
        }
        reply(&mut s, None);
        assert_eq!(made(&s), ["cloud"]);
    }

    #[test]
    fn a_text_that_normox_failed_to_read_as_it_was_typed_is_not_sent_unread() {
        let failed = || {
            let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
            s.shell.normox_languages = vec![speak::language(&s)];
            s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
            s.speak.text.normox = Places::default();
            followed(&mut s.speak.text);
            live(&mut s, BoxOf::Speak);
            fail(&mut s);
            assert_eq!(toasts(&s), ["No internet."]);
            seen(&mut s);
            s
        };
        let mut s = failed();
        speak::generate(&mut s);
        assert!(s.speak.text.normox.ask.is_some() && made(&s).is_empty());

        let mut s = failed();
        s.normox.live = None;
        speak::generate(&mut s);
        assert_eq!(made(&s), ["cloud"], "Normox is off");

        let mut s = failed();
        s.shell.normox_languages.clear();
        speak::generate(&mut s);
        assert_eq!(made(&s), ["cloud"], "Normox does not read this language");

        let mut s = failed();
        choose(&mut s, Where::Here);
        speak::generate(&mut s);
        assert_eq!(made(&s), ["here"]);
    }

    #[test]
    fn a_row_that_normox_did_not_read_is_not_priced_and_is_made_here_as_before() {
        use crate::ui::queue::{Item, to_cloud};
        let text = format!("{} 5 km", one_part(56_000));
        let row = |how: How, live: Option<How>, answers: bool| {
            let mut s = chosen(&text);
            choose(&mut s, Where::Here);
            s.shell.normox_languages = vec![speak::language(&s)];
            s.normox = Normox { on: false, live, ..Normox::default() };
            s.speak.text.normox = Places::default();
            speak::generate(&mut s);
            match (live, answers) {
                (None, _) => {}
                (_, true) => reply(&mut s, Some("five kilometers")),
                (_, false) => fail(&mut s),
            }
            s.normox.live = Some(how);
            assert_eq!(made(&s), ["here"]);
            let item = s.queue.items[0].clone();
            (s, item)
        };
        let how = How::Highlight;
        for (live, answers) in [(Some(how), true), (None, false)] {
            let (s, item) = row(how, live, answers);
            assert!(to_cloud::model(&s, &item).is_ok(), "{answers}");
            assert_eq!(unmarked(item.params.clone()), item.params);
        }

        let (mut s, item) = row(how, Some(how), false);
        let why =
            "Normox has not read all of this text. Open it in \"Speak\" and send it from there, or turn Normox off.";
        assert_eq!(to_cloud::model(&s, &item).unwrap_err(), why.to_owned().into());
        let saved: Item = serde_json::from_str(&serde_json::to_string(&item).unwrap()).unwrap();
        assert!(to_cloud::model(&s, &saved).is_err(), "also after a restart");
        assert!(speak::start(&mut s, &item));
        let (method, here) = s.shell.asked.as_ref().unwrap().last().unwrap();
        assert_eq!((method.as_str(), here["text"].as_str()), ("tts.generate", Some(text.as_str())));
        assert!(here.get("spoken").is_none(), "the engine of this computer does not get the mark");

        s.normox.live = None;
        let model = to_cloud::model(&s, &item).expect("Normox is off");
        let draft = to_cloud::draft(&s, &item, &model).unwrap();
        assert_eq!(draft.recipe.texts.concat(), text);
        s.normox.live = Some(how);
        s.shell.normox_languages.clear();
        assert!(to_cloud::model(&s, &item).is_ok(), "Normox does not read this language");
    }

    #[test]
    fn a_text_that_is_read_in_part_keeps_its_words_and_its_mark() {
        let mut s = chosen("5 km");
        s.shell.normox_languages = vec![speak::language(&s)];
        s.normox.live = Some(How::Highlight);
        let mut params = json!({ "text": "5 km. 3 days", "spoken": "five kilometers. 3 days" });
        marks_unread(&s, &mut params);
        assert!(is_left_unread(&s, &params, &speak::language(&s)));
        assert_eq!(unmarked(params)["spoken"], "five kilometers. 3 days");
    }

    #[test]
    fn a_text_that_is_read_in_part_is_said_as_its_pieces_say_it() {
        let mut s = chosen("5 km. 3 days :)");
        s.shell.normox_languages = vec![speak::language(&s)];
        s.normox.live = Some(How::Highlight);
        let pieces = json!([{ "text": "5 km. 3 days " }, { "text": "", "was": ":)" }]);
        let request = json!({ "text": "5 km. 3 days :)", "spoken": "5 km. 3 days ", "spoken_pieces": pieces });
        let mut params = request.clone();
        marks_unread(&s, &mut params);
        assert!(is_left_unread(&s, &params, &speak::language(&s)));
        assert_eq!(unmarked(params), request);
    }

    #[test]
    fn a_press_for_the_cloud_sends_nothing_when_normox_cannot_be_asked() {
        for (place, items) in [(CLOUD, vec![]), (Where::Here, vec!["here"])] {
            let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
            choose(&mut s, place);
            s.shell.normox_languages = vec![speak::language(&s)];
            s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
            s.speak.text.normox = Places::default();
            s.shell.asked = None;
            speak::generate(&mut s);
            let said = UNREAD.replace("No internet.", "Normox could not change this text.");
            let said = if place == CLOUD { vec![said] } else { vec![] };
            assert_eq!((made(&s), toasts(&s)), (items, said.iter().map(String::as_str).collect()));
        }
    }

    const READING: &str = "Normox is reading the text. Nothing is sent until it has read all of it.";
    const WAITS: &str = "Nothing was sent, because Normox can read the text only once the engine has started. Wait for \
                         that and press again, or turn Normox off.";

    /// Three paragraphs in a cloud price, and Normox is on. It has read nothing.
    fn unread_text() -> AppState {
        let mut s = chosen(&format!("It is 5 km.\n{}\nThe end.", one_part(56_000)));
        s.shell.normox_languages = vec!["en".into(), "de".into()];
        s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
        s.speak.text.normox = Places::default();
        s
    }

    /// Normox answers what it was asked last, and changes nothing.
    fn reads_it(s: &mut AppState) {
        s.shell.now += 2.0;
        let (id, text) = (s.speak.text.normox.ask.as_ref().unwrap().id, asked(s).pop().unwrap());
        on_engine(s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": [{ "text": text }] })) });
    }

    fn asked(s: &AppState) -> Vec<String> {
        let asked = s.shell.asked.iter().flatten().filter(|(method, _)| method == "text.normox");
        asked.map(|(_, params)| params["text"].as_str().unwrap().to_owned()).collect()
    }

    /// The text rests until Normox is asked by itself.
    fn rests(s: &mut AppState) {
        for _ in 0..2 {
            s.shell.now += 5.0;
            shell::settle(s, &mut rune::Tx::default());
        }
    }

    fn write(s: &mut AppState, from: &str, to: &str) {
        let text = s.speak.text.edit.text.replacen(from, to, 1);
        assert_ne!(text, s.speak.text.edit.text);
        s.speak.text.edit = rune::TextEdit::new(text);
    }

    fn all_read() -> AppState {
        let mut s = unread_text();
        rests(&mut s);
        reads_it(&mut s);
        s
    }

    fn presses(s: &mut AppState) {
        choose(s, CLOUD);
        s.shell.toasts.clear();
        speak::generate(s);
    }

    #[test]
    fn a_press_for_the_cloud_sends_only_what_normox_has_read_to_the_last_line() {
        type Start = fn() -> AppState;
        type Change = fn(&mut AppState);
        let edited: Change = |s| {
            write(s, "The end.", "The end of it.");
            rests(s);
            assert_eq!(asked(s).pop().unwrap(), "The end of it.");
            reads_it(s);
        };
        let cases: [(&str, Start, Change); 12] = [
            ("never read", unread_text, |_| ()),
            ("failed, then another line was read", unread_text, |s| {
                rests(s);
                fail(s);
                write(s, "The end.", "The end of it.");
                rests(s);
                reads_it(s);
            }),
            ("failed after a press, then another line was read", unread_text, |s| {
                speak::generate(s);
                fail(s);
                write(s, "The end.", "The end of it.");
                rests(s);
                reads_it(s);
            }),
            ("a line failed, then another was read", all_read, |s| {
                write(s, "5 km", "6 km");
                rests(s);
                fail(s);
                write(s, "The end.", "The end of it.");
                rests(s);
                reads_it(s);
            }),
            ("edited after it was read", all_read, |s| write(s, "5 km", "6 km")),
            ("edited while another line was read", all_read, |s| {
                write(s, "5 km", "6 km");
                rests(s);
                write(s, "The end.", "The end is at 7.");
                reads_it(s);
                rests(s);
            }),
            ("only a part was read", unread_text, |s| {
                followed(&mut s.speak.text);
                s.speak.text.normox.unread = None;
                press(s, How::Replace, Some(6..10));
                reads_it(s);
            }),
            ("another language", all_read, |s| {
                speak::set_language(s, "de");
                rests(s);
            }),
            ("another voice of another language", all_read, |s| {
                s.speak.languages.insert("pro".into(), "de".into());
                crate::ui::voices::select(s, "pro");
                rests(s);
            }),
            ("off and on again", all_read, |s| {
                set_live(s, None);
                set_live(s, Some(How::Replace));
            }),
            ("another document, whose reading failed", all_read, |s| {
                speak::take_text(s, &format!("It is 8 km.\n{}\nThe end.", one_part(50_000)));
                rests(s);
                fail(s);
                write(s, "The end.", "The end of it.");
                rests(s);
                reads_it(s);
            }),
            ("the app started again", all_read, |s| {
                s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
                s.speak.text.normox = Places::default();
            }),
        ];
        let mut sent_unread = Vec::new();
        for (what, start, change) in cases {
            let mut s = start();
            change(&mut s);
            if s.speak.text.normox.ask.is_some() {
                reads_it(&mut s);
            }
            assert!(made(&s).is_empty(), "{what}");
            presses(&mut s);
            if !made(&s).is_empty() {
                sent_unread.push(what);
                continue;
            }
            assert_eq!(toasts(&s), [READING], "{what}");
            assert_eq!(asked(&s).pop().as_ref(), Some(&s.speak.text.edit.text), "{what}: all of it is read");
            speak::generate(&mut s);
            assert_eq!(toasts(&s), [READING], "{what}: said once");
            reads_it(&mut s);
            assert_eq!(made(&s), ["cloud"], "{what}");
        }
        assert!(sent_unread.is_empty(), "{sent_unread:?}");
        let nothing: Change = |_| ();
        for change in [nothing, edited] {
            let mut s = all_read();
            change(&mut s);
            let before = asked(&s).len();
            presses(&mut s);
            assert_eq!((made(&s), asked(&s).len()), (vec!["cloud"], before), "all of it was read before");
        }
    }

    /// Normox answers what it was asked last, and has words for "5 km".
    fn says_the_words(s: &mut AppState) {
        s.shell.now += 2.0;
        let (id, text) = (s.speak.text.normox.ask.as_ref().unwrap().id, asked(s).pop().unwrap());
        let (before, after) = text.split_once("5 km").unwrap();
        let pieces = json!([{ "text": before }, { "text": "five kilometers", "was": "5 km" }, { "text": after }]);
        on_engine(s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": pieces })) });
    }

    fn highlighted() -> AppState {
        let mut s = unread_text();
        s.normox.live = Some(How::Highlight);
        rests(&mut s);
        says_the_words(&mut s);
        s
    }

    /// The words of the row that was sent.
    fn sent_words(s: &AppState) -> Option<&str> {
        s.queue.items[0].params["spoken"].as_str()?.lines().next()
    }

    #[test]
    fn a_press_for_the_cloud_sends_the_words_of_the_highlighted_places() {
        let mut s = unread_text();
        s.normox.live = Some(How::Highlight);
        presses(&mut s);
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![READING]));
        s.shell.toasts.clear();
        says_the_words(&mut s);
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![REWORDED]));
        assert!(s.speak.text.edit.text.starts_with("It is 5 km."), "the text stays");
        for mut s in [s, highlighted()] {
            let before = asked(&s).len();
            presses(&mut s);
            assert_eq!((made(&s), asked(&s).len()), (vec!["cloud"], before));
            assert_eq!(sent_words(&s), Some("It is five kilometers."));
        }
    }

    #[test]
    fn a_text_typed_again_without_its_highlight_is_read_again_for_the_cloud() {
        let retype = |s: &mut AppState, steps: &[(&str, &str)]| {
            for (from, to) in steps {
                write(s, from, to);
                shell::settle(s, &mut rune::Tx::default());
            }
        };
        let ways: [&[(&str, &str)]; 2] = [
            &[("The end!", "The end"), ("5 km", ""), ("The end", "The end!"), ("It is .", "It is 5 km.")],
            &[("The end!", "The end"), ("5 km", ""), ("The end", "The end of it."), ("It is .", "It is 5 km.")],
        ];
        for (at, way) in ways.into_iter().enumerate() {
            let mut s = highlighted();
            write(&mut s, "The end.", "The end!");
            rests(&mut s);
            reads_it(&mut s);
            retype(&mut s, way);
            assert!(s.speak.text.normox.ask.is_none() && s.speak.text.normox.spoken(&s.speak.text.edit.text).is_none());
            presses(&mut s);
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![READING]), "{at}");
            says_the_words(&mut s);
            presses(&mut s);
            assert_eq!((made(&s), sent_words(&s)), (vec!["cloud"], Some("It is five kilometers.")), "{at}");
        }
    }

    #[test]
    fn a_blank_line_makes_no_text_read_for_the_cloud() {
        for (answers, is_whole) in [(reads_it as fn(&mut AppState), true), (fail, false)] {
            let mut s = unread_text();
            write(&mut s, "The end.", "The end.\n");
            rests(&mut s);
            answers(&mut s);
            write(&mut s, "The end.\n", "The end.\n\n");
            let before = asked(&s).len();
            rests(&mut s);
            assert!(asked(&s).len() == before && !unread(&s, &s.speak_box()), "nothing to ask about");
            presses(&mut s);
            assert_eq!(made(&s).len(), usize::from(is_whole));
            assert_eq!(asked(&s).len(), before + usize::from(!is_whole));
        }
    }

    #[test]
    fn while_the_engine_starts_a_press_for_the_cloud_sends_only_a_text_that_was_read() {
        for languages in [vec!["en".to_owned()], vec![]] {
            let mut s = all_read();
            write(&mut s, "5 km", "6 km");
            s.shell.normox_languages = languages;
            s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
            rests(&mut s);
            presses(&mut s);
            assert_eq!((made(&s), toasts(&s), s.speak.chooser.place()), (vec![], vec![WAITS], CLOUD));
            s.shell.normox_languages = vec!["en".into()];
            s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
            presses(&mut s);
            reads_it(&mut s);
            assert_eq!(made(&s), ["cloud"]);
        }
        let mut s = all_read();
        s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        presses(&mut s);
        assert_eq!(made(&s), ["cloud"]);

        let mut s = unread_text();
        s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        choose(&mut s, Where::Here);
        speak::generate(&mut s);
        assert_eq!(made(&s), ["here"]);
    }

    #[test]
    fn a_press_for_the_cloud_that_loses_its_reading_says_so() {
        for msg in
            [EngineMsg::Exited { code: None, stderr_tail: Default::default() }, EngineMsg::Ready(Default::default())]
        {
            let mut s = unread_text();
            presses(&mut s);
            s.shell.toasts.clear();
            s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
            on_engine(&mut s, &msg);
            assert_eq!((made(&s), toasts(&s), s.speak.text.normox.ask.is_none()), (vec![], vec![WAITS], true));
        }

        // The user reads a selection instead.
        let mut s = unread_text();
        presses(&mut s);
        s.shell.toasts.clear();
        press(&mut s, How::Replace, Some(0..5));
        assert!(s.speak.text.normox.ask.as_ref().is_some_and(|ask| ask.then.is_none()));
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]));

        let mut s = unread_text();
        presses(&mut s);
        s.shell.toasts.clear();
        speak::take_text(&mut s, "Short.");
        shell::settle(&mut s, &mut rune::Tx::default());
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]));

        // The text it waits for a part of is undone.
        let mut s = chosen("Short.");
        s.shell.normox_languages = vec!["en".into()];
        s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
        s.speak.text.normox = Places::default();
        speak::take_text(&mut s, &format!("It is 5 km.\n{}", one_part(56_000)));
        press(&mut s, How::Replace, Some(6..10));
        presses(&mut s);
        assert!(s.speak.text.normox.ask.as_ref().is_some_and(|ask| ask.then.is_some()));
        s.shell.toasts.clear();
        step(&mut s, true);
        shell::settle(&mut s, &mut rune::Tx::default());
        assert_eq!((s.speak.text.edit.text.as_str(), made(&s), toasts(&s)), ("Short.", vec![], vec![ORDER_CHANGED]));
        assert!(s.speak.text.normox.ask.is_none());

        // An answer that is not about the text that was sent.
        let mut s = unread_text();
        presses(&mut s);
        s.shell.toasts.clear();
        let id = s.speak.text.normox.ask.as_ref().unwrap().id;
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": [] })) });
        let said = UNREAD.replace("No internet.", "Normox could not change this text.");
        assert_eq!((made(&s), toasts(&s), s.speak.text.normox.ask.is_none()), (vec![], vec![said.as_str()], true));

        // The text was edited meanwhile and cannot be asked about again.
        let mut s = unread_text();
        press(&mut s, How::Replace, None);
        presses(&mut s);
        write(&mut s, "The end.", "The end of it.");
        s.shell.toasts.clear();
        let (id, text) = (s.speak.text.normox.ask.as_ref().unwrap().id, asked(&s).pop().unwrap());
        s.shell.asked = None;
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": [{ "text": text }] })) });
        assert!(made(&s).is_empty() && s.speak.text.normox.ask.is_none());
        assert!(toasts(&s).contains(&said.as_str()), "{:?}", toasts(&s));
    }

    #[test]
    fn with_normox_turned_off_a_waiting_press_for_the_cloud_goes_on_when_it_fails() {
        let mut s = unread_text();
        presses(&mut s);
        set_live(&mut s, None);
        fail(&mut s);
        assert_eq!(made(&s), ["cloud"]);
    }

    #[test]
    fn with_normox_turned_off_a_new_press_does_not_wait_for_the_reading() {
        for (place, items) in [(CLOUD, ["cloud"]), (Where::Here, ["here"])] {
            let mut s = unread_text();
            choose(&mut s, place);
            speak::generate(&mut s);
            assert!(made(&s).is_empty() && s.speak.text.normox.ask.is_some());
            set_live(&mut s, None);
            seen(&mut s);
            speak::generate(&mut s);
            assert_eq!((made(&s), s.speak.text.normox.ask.is_none()), (items.to_vec(), true));
        }
    }

    #[test]
    fn a_press_for_the_cloud_sends_nothing_when_its_place_or_price_changed_while_it_waited() {
        for change in [
            (|s| choose(s, Where::Here)) as fn(&mut AppState),
            raise_the_price,
            |s| {
                raise_the_price(s);
                choose(s, CLOUD);
            },
            |s| s.speak.chooser.choosing = true,
        ] {
            let mut s = pressed(CLOUD);
            change(&mut s);
            seen(&mut s);
            reply(&mut s, None);
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![PRICE_CHANGED]));
            assert!(s.speak.chooser.choosing);
        }
    }

    /// All that reaches the worker and leaves the length, and so the credits, as they were.
    const OTHERS: [fn(&mut AppState); 5] = [
        |s| crate::ui::voices::select(s, "pro"),
        |s| speak::set_language(s, "de"),
        |s| s.speak.expressiveness = 0.5,
        |s| s.speak.speed = 1.1,
        |s| s.speak.text.edit = rune::TextEdit::new(format!("{} 6 km", one_part(56_000))),
    ];

    #[test]
    fn a_press_for_the_cloud_sends_nothing_when_what_it_asks_for_changed_while_it_waited() {
        for (at, change) in OTHERS.into_iter().enumerate() {
            let mut s = pressed(CLOUD);
            let first = shell::active_voice(&s).unwrap().id.clone();
            change(&mut s);
            assert_eq!(shell::active_voice(&s).unwrap().id != first, at == 0);
            shell::settle(&mut s, &mut rune::Tx::default());
            seen(&mut s);
            while s.speak.text.normox.ask.is_some() {
                reply(&mut s, None);
            }
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]), "{at}");
            assert!(s.speak.chooser.choosing);
        }
    }

    #[test]
    fn a_stress_is_paid_for_only_by_a_press_that_showed_its_price() {
        let stress = |s: &mut AppState| {
            let vowel = s.speak.text.edit.text.find('у').unwrap();
            s.speak.text.edit.set_selection(vowel, vowel);
            speak::stress_on_screen(s);
            assert!(s.speak.text.edit.text.ends_with("му\u{301}ка"));
        };
        let text = format!("{} мука", one_part(56_000));

        // Before the next frame.
        let mut s = chosen(&text);
        stress(&mut s);
        speak::generate(&mut s);
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]));

        // While the press waits for Normox.
        let mut s = chosen(&text);
        s.shell.normox_languages = vec![speak::language(&s)];
        s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
        s.speak.text.normox = Places::default();
        presses(&mut s);
        s.shell.toasts.clear();
        stress(&mut s);
        shell::settle(&mut s, &mut rune::Tx::default());
        while s.speak.text.normox.ask.is_some() {
            reads_it(&mut s);
        }
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]));

        presses(&mut s);
        assert_eq!(made(&s), ["cloud"]);
        assert!(s.queue.items[0].params["text"].as_str().unwrap().ends_with("му\u{301}ка"));
    }

    #[test]
    fn the_yes_of_the_consent_sends_nothing_when_what_it_asks_for_changed_under_it() {
        for (at, change) in OTHERS.into_iter().enumerate() {
            let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
            s.settings.cloud_consent.clear();
            speak::generate(&mut s);
            assert!(cloud::is_asking(&s));
            change(&mut s);
            shell::settle(&mut s, &mut rune::Tx::default());
            seen(&mut s);
            cloud::demo_yes(&mut s);
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]), "{at}");
        }
    }

    #[test]
    fn a_press_for_the_cloud_says_that_normox_changed_the_text() {
        let mut s = pressed(CLOUD);
        reply(&mut s, Some("five kilometers"));
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![REWORDED]));
        assert_eq!((s.speak.chooser.place(), s.speak.chooser.choosing), (Where::Here, true));
    }

    #[test]
    fn the_last_press_says_where_it_is_made() {
        let mut s = pressed(Where::Here);
        choose(&mut s, CLOUD);
        speak::generate(&mut s);
        reply(&mut s, None);
        assert_eq!(made(&s), ["cloud"]);
        let mut s = pressed(CLOUD);
        choose(&mut s, Where::Here);
        speak::generate(&mut s);
        reply(&mut s, None);
        assert_eq!(made(&s), ["here"]);
    }

    #[test]
    fn a_press_that_waited_still_needs_the_consent() {
        let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
        s.settings.cloud_consent.clear();
        s.shell.normox_languages = vec![speak::language(&s)];
        s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
        s.speak.text.normox = Places::default();
        speak::generate(&mut s);
        reply(&mut s, None);
        assert!(s.queue.items.is_empty() && cloud::is_asking(&s));
    }
}
