//! Normox writes numbers, dates and units as words. In Speak it changes the text or only highlights the places, whose
//! words are then spoken; Book and Edit have a switch, and the engine changes only what is spoken.

use super::cloud::chooser::{self, Pressed};
use super::components::{Tone, glass_edge, glass_panel, icon_el, icons, menu_panel, segmented_fill, switch};
use super::shell::{self, EngineStatus};
use super::speak;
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
/// Texts whose marks undo and redo can bring back.
const PAST: usize = 32;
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
    /// Asked while typing, not by a press.
    live: bool,
    /// Generate was pressed and waits for the answer.
    then: Option<Pressed>,
}

impl Ask {
    fn live(how: How, lines: Range<usize>) -> Ask {
        Ask { id: 0, how, lang: String::new(), sent: String::new(), lines, part: None, live: true, then: None }
    }
}

/// Places of a text that an edit rewrote, in order: where each was and where it is now.
type Places = Vec<(Range<usize>, Range<usize>)>;

/// An edit that `edit` cannot tell from the two texts: undo and redo go the same way.
struct Rewrite {
    from: String,
    to: String,
    /// None: another text took the place of this one.
    places: Option<Places>,
}

/// A change that left the text as it was, for undo and redo.
struct Step {
    text: String,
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
    marks: Vec<Mark>,
    /// The text that `marks` are places of.
    seen: String,
    /// The part of `seen` that changed since the text was read. It is not asked about again by itself without one.
    unread: Option<Range<usize>>,
    /// The text that Normox has read to the last line, and in which language. Only this one is sent to the cloud.
    whole: Option<(String, String)>,
    changed: f64,
    past: Vec<(String, Vec<Mark>)>,
    done: Vec<Step>,
    undone: Vec<Step>,
    rewrites: Vec<Rewrite>,
    /// Marks changed that the file beside the text does not have yet.
    unsaved: bool,
    ask: Option<Ask>,
    /// A press for the cloud waited for an answer that is of no use now, and the user was not told yet.
    has_lost: bool,
    menu: Option<Menu>,
    selected: Selected,
    /// The engine downloads the models.
    fetch: Option<Fetch>,
    /// The switch was turned on: the models are fetched before a job needs them.
    fetch_req: Option<u64>,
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
            marks: Vec::new(),
            seen: String::new(),
            unread: None,
            whole: None,
            changed: 0.0,
            past: Vec::new(),
            done: Vec::new(),
            undone: Vec::new(),
            rewrites: Vec::new(),
            unsaved: false,
            ask: None,
            has_lost: false,
            menu: None,
            selected: Selected::default(),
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

/// The whole lines around a part.
fn lines(text: &str, part: &Range<usize>) -> Range<usize> {
    let start = text[..part.start].rfind('\n').map_or(0, |i| i + 1);
    start..text[part.end..].find('\n').map_or(text.len(), |i| part.end + i)
}

impl Normox {
    /// Keeps the marks on their words while the text is edited.
    fn follow(&mut self, text: &str) -> bool {
        let followed = self.track(text, false);
        if followed {
            self.undone.clear();
        }
        followed
    }

    /// `step`: undo or redo made this text.
    fn track(&mut self, text: &str, step: bool) -> bool {
        if self.seen == text {
            return false;
        }
        let before = std::mem::replace(&mut self.seen, text.to_owned());
        let (old, new) = edit(&before, text);
        let edited = vec![(old.clone(), new.clone())];
        let unread = self.unread.take().map_or(new.clone(), |part| {
            new.start.min(carried(&edited, part.start, false))..new.end.max(carried(&edited, part.end, true))
        });
        self.unread = Some(unread);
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
        let marks = match self.past.iter().find(|(past, _)| kept && past == text) {
            Some((_, marks)) => marks.clone(),
            None => moved,
        };
        if marks.len() < self.marks.len() {
            self.keep(before, self.marks.clone());
        }
        self.marks = marks;
        self.menu = None;
        true
    }

    /// The places of the last rewrite that took `before` to `text`, or back.
    fn rewritten(&self, before: &str, text: &str) -> Option<Option<Places>> {
        let back = |places: &Places| places.iter().map(|(from, to)| (to.clone(), from.clone())).collect();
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
        self.ask.take().and_then(|ask| ask.then).is_some_and(|pressed| pressed.is_for_cloud())
    }

    fn rewrote(&mut self, from: String, to: String, places: Option<Places>) {
        if self.rewrites.len() == PAST {
            self.rewrites.remove(0);
        }
        self.rewrites.push(Rewrite { from, to, places });
    }

    fn keep(&mut self, text: String, marks: Vec<Mark>) {
        self.past.retain(|(kept, _)| *kept != text);
        if self.past.len() == PAST {
            self.past.remove(0);
        }
        self.past.push((text, marks));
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
    /// is highlighted. `back` brings back what was typed instead. Marks they lie on go away.
    fn put(&mut self, edit: &mut TextEdit, mut marks: Vec<Mark>, back: bool) {
        if marks.is_empty() {
            return;
        }
        marks.sort_by_key(|m| m.at.start);
        let (text, before) = (self.seen.clone(), self.marks.clone());
        let mut undone = before.clone();
        if self.live.is_some() {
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
        let places: Places = marks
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
            if let Some(part) = self.ask.as_mut().and_then(|ask| ask.part.as_mut()) {
                *part = to(part.start, false)..to(part.end, true);
            }
            self.unread = self.unread.take().map(|part| to(part.start, false)..to(part.end, true));
        }
        let mut now: Vec<Mark> = before
            .into_iter()
            .filter(|b| !marks.iter().any(|m| meet(&b.at, &m.at)))
            .map(|b| Mark { at: to(b.at.start, false)..to(b.at.end, false), ..b })
            .collect();
        // A place brought back is left alone only by what changes the text while it is typed.
        if !back || self.live.is_some() {
            now.extend(marks.iter().map(|m| {
                let start = to(m.at.start, false);
                Mark { at: start..start + words(m).len(), lit: m.lit && !back, ..m.clone() }
            }));
            now.sort_by_key(|m| m.at.start);
        }
        self.seen.clone_from(&edit.text);
        if self.seen != text {
            self.rewrote(text.clone(), self.seen.clone(), Some(places));
        }
        self.keep(text.clone(), undone.clone());
        self.keep(self.seen.clone(), now.clone());
        if self.seen == text {
            self.done.push(Step { text, before: undone, after: now.clone() });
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
    fn choose(&mut self, edit: &mut TextEdit, i: usize, reading: &str) {
        let m = Mark { said: reading.to_owned(), settled: true, ..self.marks[i].clone() };
        self.put(edit, vec![m], false);
    }

    /// The text with the words of the highlighted places, when there are any.
    pub fn spoken(&self, text: &str) -> Option<String> {
        let mut out = String::new();
        let mut from = 0;
        for m in self.marks.iter().filter(|m| m.lit && self.seen == text) {
            out = out + &text[from..m.at.start] + &m.said;
            from = m.at.end;
        }
        (from > 0).then(|| out + &text[from..])
    }

    fn step(&mut self, back: bool) -> bool {
        let (from, to) = if back { (&mut self.done, &mut self.undone) } else { (&mut self.undone, &mut self.done) };
        let Some(i) = from.iter().rposition(|step| step.text == self.seen) else { return false };
        from.truncate(i + 1);
        let Some(step) = from.pop() else { return false };
        let marks = if back { step.before.clone() } else { step.after.clone() };
        to.push(step);
        self.keep(self.seen.clone(), marks.clone());
        self.marks = marks;
        self.menu = None;
        self.unsaved = true;
        true
    }

    /// Undo has a step here that did not change the text.
    pub fn can_step(&self, back: bool) -> bool {
        let steps = if back { &self.done } else { &self.undone };
        steps.iter().any(|step| step.text == self.seen)
    }
}

/// Undo and redo of the text and of what is highlighted in it.
pub fn step(s: &mut AppState, back: bool) {
    s.normox.follow(&s.speak.text.text);
    if !s.normox.step(back) {
        if back {
            s.speak.text.undo();
        } else {
            s.speak.text.redo();
        }
        s.normox.track(&s.speak.text.text, true);
    }
    s.normox.changed = shell::clock_now(s);
    s.speak.text.focused = true;
}

fn ready(s: &AppState) -> bool {
    matches!(s.shell.engine, EngineStatus::Ready { .. }) && reads(s, &speak::language(s))
}

fn unread(s: &AppState) -> bool {
    s.normox.live.is_some() && s.normox.unread.is_some() && ready(s)
}

/// Once a frame. Whether something changed, and when to look again.
pub fn settle(s: &mut AppState) -> (bool, Option<f64>) {
    let now = shell::clock_now(s);
    let mut changed = s.normox.follow(&s.speak.text.text);
    if changed {
        s.normox.changed = now;
    }
    if std::mem::take(&mut s.normox.has_lost) {
        says_changed(s);
        changed = true;
    }
    let caret = (s.speak.text.anchor, s.speak.text.focus);
    let left = !s.speak.text.focused && !s.shell.scripted();
    if let Some(menu) = &mut s.normox.menu
        && (*menu.caret.get_or_insert(caret) != caret || left)
    {
        s.normox.menu = None;
        changed = true;
    }
    let mut due = None;
    let range = s.speak.text.range();
    if s.normox.selected.range != range {
        s.normox.selected = Selected { range, since: now, ..Selected::default() };
    }
    let rested = s.normox.selected.since + SELECTED_S;
    if range.0 < range.1 && !s.normox.selected.rested {
        s.normox.selected.rested = now + 1e-3 >= rested;
        changed |= s.normox.selected.rested;
        due = (!s.normox.selected.rested).then_some(rested);
    }
    if s.normox.ask.is_none() && s.speak.text.preedit().is_none() && unread(s) {
        let at = s.normox.changed + REST_S;
        if now + 1e-3 >= at {
            live(s);
        } else {
            due = Some(due.map_or(at, |due| due.min(at)));
        }
    }
    (changed, due)
}

fn send(s: &mut AppState, ask: Ask) -> bool {
    s.normox.menu = None;
    let (sent, lang) = (s.normox.source(&ask.lines).0, speak::language(s));
    let id = shell::request(s, "text.normox", json!({ "text": sent, "language": lang }));
    s.normox.ask = id.map(|id| Ask { id, lang, sent, ..ask });
    id.is_some()
}

/// Reads the lines that changed since they were read last.
fn live(s: &mut AppState) {
    let Some(how) = s.normox.live else { return };
    let Some(part) = &s.normox.unread else { return };
    let lines = s.normox.around(part);
    if s.normox.seen[lines.clone()].trim().is_empty() {
        let lang = speak::language(s);
        if s.normox.completes(&lines, &lang) {
            s.normox.whole = Some((s.normox.seen.clone(), lang));
        }
        s.normox.unread = None;
    } else if !send(s, Ask::live(how, lines)) {
        gives_up(s);
    }
}

/// The next edit tries again, or a press for the cloud.
fn gives_up(s: &mut AppState) {
    s.normox.unread = None;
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
    let is_paid = pressed.is_for_cloud() && s.normox.live.is_some();
    if s.normox.live.is_none() {
        s.normox.ask.take_if(|ask| ask.live);
    }
    if is_paid {
        if s.normox.ask.is_none() && !asks_for_all(s) {
            return is_read(s).then_some(pressed);
        }
    } else if s.normox.ask.is_none() {
        s.normox.follow(&s.speak.text.text);
        if unread(s) {
            live(s);
        }
    }
    match &mut s.normox.ask {
        Some(ask) => {
            ask.then = Some(pressed);
            None
        }
        None => Some(pressed),
    }
}

/// What a press for the cloud waits for.
pub fn says_it_reads(s: &mut AppState) {
    let then = s.normox.ask.as_ref().filter(|_| s.normox.live.is_some()).and_then(|ask| ask.then.as_ref());
    if then.is_some_and(Pressed::is_for_cloud) {
        chooser::says_once(s, Tone::Accent, t("cloud.normox_reading"));
    }
}

/// Normox has read exactly this text, or has nothing to read in its language.
fn is_read(s: &AppState) -> bool {
    let (text, lang) = (&s.speak.text.text, speak::language(s));
    let is_ready = matches!(s.shell.engine, EngineStatus::Ready { .. });
    let is_whole = s.normox.whole.as_ref().is_some_and(|(read, of)| read == text && *of == lang);
    is_whole || is_ready && !reads(s, &lang)
}

/// Marks the params of a text that is added though Normox, on while typing, has not read all of it: `spoken` ends with
/// a line end, which is never there else. A key of its own would be read by the released app and its engine.
pub(super) fn marks_unread(s: &AppState, params: &mut Value) {
    if s.normox.live.is_some() && !is_read(s) {
        let said = params["spoken"].as_str().or(params["text"].as_str()).unwrap_or_default();
        params["spoken"] = json!(format!("{}\n", said.trim()));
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
    s.normox.follow(&s.speak.text.text);
    let Some(how) = s.normox.live.filter(|_| !is_read(s)) else { return false };
    if !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        says_waits(s);
        return false;
    }
    let is_asked = send(s, Ask::live(how, 0..s.normox.seen.len()));
    if !is_asked {
        says_unsent(s, &t("normox.failed"));
    }
    is_asked
}

/// Another text takes the place of this one: an answer still on its way is for the old one.
pub fn leave(s: &mut AppState, next: &str) {
    forgets(s);
    s.normox.rewrote(s.speak.text.text.clone(), next.to_owned(), None);
}

fn forgets(s: &mut AppState) {
    if s.normox.drops_paid() {
        says_changed(s);
    }
}

fn says_changed(s: &mut AppState) {
    chooser::says_once(s, Tone::Warning, t("cloud.order_changed"));
}

/// Generate was pressed before the answer came.
fn go_on(s: &mut AppState, then: Option<Pressed>, is_reworded: bool) {
    if let Some(pressed) = then {
        let pressed = pressed.after_wait(s, is_reworded);
        speak::go_on(s, pressed);
    }
}

fn press(s: &mut AppState, how: How, part: Option<Range<usize>>) {
    forgets(s);
    s.normox.follow(&s.speak.text.text);
    let whole = 0..s.normox.seen.len();
    let lines = s.normox.around(part.as_ref().unwrap_or(&whole));
    if !send(s, Ask { part, live: false, ..Ask::live(how, lines) }) {
        let down = shell::engine_down(s, t("normox.failed"));
        shell::toast(s, Tone::Danger, down);
    }
    s.speak.text.focused = true;
}

fn bring_back(s: &mut AppState, part: Option<Range<usize>>) {
    s.normox.follow(&s.speak.text.text);
    let mut marks = s.normox.in_part(part.as_ref());
    marks.retain(|m| !s.normox.back(m));
    s.normox.put(&mut s.speak.text, marks, true);
    s.speak.text.focused = true;
}

fn answered(s: &mut AppState, mut ask: Ask, pieces: Vec<Piece>) {
    let sent: String = pieces.iter().map(|p| p.was.as_deref().unwrap_or(&p.text)).collect();
    let is_paid = s.normox.live.is_some() && ask.then.as_ref().is_some_and(Pressed::is_for_cloud);
    if is_paid && sent != ask.sent {
        gives_up(s);
        return says_unsent(s, &t("normox.failed"));
    }
    let fits = s.normox.seen.get(ask.lines.clone()).is_some()
        && s.normox.cut(&ask.lines).is_none()
        && s.normox.source(&ask.lines).0 == sent;
    let then = ask.then.take();
    if !fits {
        // Edited meanwhile.
        if ask.live {
            go_on(s, then, false);
        } else {
            press(s, ask.how, ask.part);
            match &mut s.normox.ask {
                Some(again) => again.then = then,
                None if is_paid => says_unsent(s, &t("normox.failed")),
                None => {}
            }
        }
        return;
    }
    let is_whole = ask.part.is_none() && s.normox.completes(&ask.lines, &ask.lang);
    let found = s.normox.found(&ask.lines, pieces, &ask);
    let is_reworded = !found.is_empty();
    if is_reworded {
        s.normox.put(&mut s.speak.text, found, false);
    } else if !ask.live && s.normox.in_part(ask.part.as_ref()).is_empty() {
        shell::toast(s, Tone::Accent, t("normox.nothing"));
    }
    if ask.live || ask.part.is_none() {
        s.normox.unread = None;
    }
    if is_whole {
        s.normox.whole = Some((s.normox.seen.clone(), ask.lang));
    }
    go_on(s, then, is_reworded);
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } if s.normox.ask.as_ref().is_some_and(|ask| ask.id == *id) => {
            // While the request is still there, so that its part moves with an edit.
            s.normox.follow(&s.speak.text.text);
            let Some(ask) = s.normox.ask.take() else { return };
            match result {
                Ok(v) => answered(s, ask, Vec::<Piece>::deserialize(&v["pieces"]).unwrap_or_default()),
                Err(e) => {
                    gives_up(s);
                    let why = super::errors::say_or(e, &t("normox.failed"));
                    if s.normox.live.is_some() && ask.then.as_ref().is_some_and(Pressed::is_for_cloud) {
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
            if s.normox.drops_paid() {
                says_waits(s);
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
        s.normox.unread = Some(0..s.normox.seen.len());
        s.normox.whole = None;
        let lang = speak::language(s);
        prepare(s, &lang);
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
    if s.normox.seen == s.speak.text.text { &s.normox.marks } else { &[] }
}

pub fn spans(s: &AppState, p: Palette) -> Vec<Span> {
    shown(s)
        .iter()
        .map(|m| {
            let span = Span::new(m.at.start, m.at.end);
            if s.normox.back(m) {
                span.bg(p.text_faint.alpha(0.16), 3.0)
            } else if s.normox.unsure(m) {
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
    let link = |(i, m): (usize, &Mark)| {
        let help = if s.normox.menu.is_some() { String::new() } else { other(s, m) };
        Link::new(m.at.clone(), i.to_string()).role("button").help(help)
    };
    shown(s).iter().enumerate().map(link).collect()
}

pub fn open(s: &mut AppState, id: &str, rect: Option<[f32; 4]>) {
    s.normox.menu = id.parse().ok().zip(rect).map(|(mark, rect)| Menu { mark, rect, caret: None });
}

fn other(s: &AppState, m: &Mark) -> String {
    if s.normox.unsure(m) {
        t("normox.unsure")
    } else if m.lit || s.normox.back(m) {
        tf("normox.words", &[("text", &m.said)])
    } else {
        tf("normox.before", &[("text", &m.was)])
    }
}

fn button(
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
        .label(label.clone())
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

/// All that can be done with a place or with the selected part; what would change nothing there is greyed.
fn choices(p: Palette, key: &str, part: Range<usize>, now: [bool; 3]) -> [El; 3] {
    let (a, b, c) = (part.clone(), part.clone(), part);
    let key = |name: &str| format!("{key}-{name}");
    let [replace, highlight, back] = now;
    [
        button(p, &key("replace"), &icons::SWAP, t("normox.replace"), replace, move |s| {
            press(s, How::Replace, Some(a.clone()));
        }),
        button(p, &key("highlight"), &icons::UNDERLINE, t("normox.highlight"), highlight, move |s| {
            press(s, How::Highlight, Some(b.clone()));
        }),
        button(p, &key("back"), &icons::UNDO, t("normox.bring_back"), back, move |s| bring_back(s, Some(c.clone()))),
    ]
    .map(El::w_full)
}

fn text_shown(s: &AppState) -> bool {
    s.screen == Screen::Speak && !s.book.shown
}

/// Lies over the text without taking the keys or presses from it: typing there edits the word and closes this.
pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    let menu = s.normox.menu.filter(|_| text_shown(s))?;
    let (i, [x, y, w, h]) = (menu.mark, menu.rect);
    let m = shown(s).get(i)?;
    let back = s.normox.back(m);
    let ask = s.normox.unsure(m).then(|| {
        text(t("normox.unsure_ask")).key("speak-normox-ask").font(ty::CAPTION).color(p.warn).px(12.0).pt(8.0).pb(4.0)
    });
    let now = if m.lit { m.said.clone() } else { s.normox.seen[m.at.clone()].to_owned() };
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
                .label(reading.clone())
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
                    s.normox.choose(&mut s.speak.text, i, &taken);
                    s.speak.text.focused = true;
                })
        })
        .collect();
    let line = (!readings.is_empty()).then(|| separator(p));
    let panel = menu_panel(p)
        .key("speak-normox-menu")
        // A press on a greyed choice stays here instead of moving the caret below.
        .preserve_focus_on_press(true)
        .on_press(|_: &mut AppState| {})
        .padding(3.0)
        .radius(19.0)
        .children(ask)
        .children(readings)
        .children(line)
        .children(choices(p, "speak-normox", m.at.clone(), [back || m.lit, !m.lit, !back]))
        .anchored_fit("speak-normox-word", Side::Bottom, Align::Start, 4.0)
        .transition(Transition::scale(0.98))
        .on_escape(|s: &mut AppState, _| s.normox.menu = None);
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
    s.normox.selected.pressed = true;
    s.normox.selected.closed = false;
}

/// The buttons beside the selected text: by themselves where there is something for them, else with a right click.
pub fn selection(s: &AppState, p: Palette, cx: &mut Cx<AppState>) -> Option<El> {
    let (start, end) = s.speak.text.range();
    let chosen = &s.normox.selected;
    let asked = chosen.rested || chosen.pressed;
    if !text_shown(s) || start == end || chosen.range != (start, end) || chosen.closed || !asked {
        return None;
    }
    if s.normox.menu.is_some() || !s.speak.text.focused || !ready(s) {
        return None;
    }
    let marks: Vec<&Mark> = shown(s).iter().filter(|m| meet(&m.at, &(start..end))).collect();
    let sign = |c: char| c.is_numeric() || "%‰°№$€£¥₴₽₹₩₺".contains(c);
    if marks.is_empty() && !chosen.pressed && !s.speak.text.text[start..end].contains(sign) {
        return None;
    }
    let [_, top, _, tall] = cx.layout_with("speak-text-scroll", |r| r)?;
    let seen = |r: &&[f32; 4]| r[1] + r[3] > top && r[1] < top + tall;
    let word = *cx.field_selection_rects("speak-text").iter().rfind(seen)?;
    let all = |of: fn(&Normox, &Mark) -> bool| !marks.is_empty() && marks.iter().all(|m| of(&s.normox, m));
    let now = [
        !all(|n, m| !m.lit && !n.back(m)) || has_more(s, start..end),
        !all(|_, m| m.lit) || has_more(s, start..end),
        marks.iter().any(|m| !s.normox.back(m)),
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
        // A press on a greyed choice stays here instead of moving the caret below.
        .preserve_focus_on_press(true)
        .on_press(|_: &mut AppState| {})
        .padding(3.0)
        .radius(19.0)
        .child(title)
        .child(separator(p))
        .children(choices(p, "speak-selected", start..end, now))
        .anchored_fit("speak-selected-word", Side::Bottom, Align::Center, 6.0)
        .transition(Transition::scale(0.98))
        .on_escape(|s: &mut AppState, _| s.normox.selected.closed = true);
    Some(over(p, "speak-selected", word, panel))
}

/// A number outside the marked places.
fn has_more(s: &AppState, part: Range<usize>) -> bool {
    let marks = shown(s);
    s.speak.text.text[part.clone()]
        .char_indices()
        .any(|(i, c)| c.is_numeric() && !marks.iter().any(|m| m.at.contains(&(part.start + i))))
}

fn show_unsure(s: &mut AppState) {
    let caret = s.speak.text.focus;
    let unsure: Vec<Range<usize>> = shown(s).iter().filter(|m| s.normox.unsure(m)).map(|m| m.at.clone()).collect();
    if let Some(at) = unsure.iter().find(|at| at.end > caret).or(unsure.first()) {
        s.speak.text.set_caret(at.end);
        s.speak.text.focused = true;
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
    let changed = shown(s).iter().filter(|m| !s.normox.back(m)).count();
    let unsure = shown(s).iter().filter(|m| s.normox.unsure(m)).count();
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
                    .label(line.clone())
                    .focusable(true)
                    .on_press(show_unsure)
                    .child(note(line).color(p.warn).a11y_hidden())
            })),
    };
    let can = ready(s) && s.normox.ask.is_none() && !s.speak.text.text.trim().is_empty();
    let grey = |line: String| text(line).font(ty::CAPTION).color(p.text_faint).wrap();
    let head = |name: String, caption: String| {
        col().gap(1.0).child(text(name).font(ty::LABEL).color(p.text)).child(grey(caption))
    };
    let whole = |key: &str, glyph, name: String, how| {
        let b = button(p, key, glyph, name, can, move |s| press(s, how, None))
            .center()
            .grow(1.0)
            .min_w(0.0)
            .fill(p.text_faint.alpha(0.1))
            .border(1.0, p.text_faint.alpha(0.3));
        b.focusable(can)
    };
    let all = col().w_full().gap(8.0).child(head(t("normox.whole"), t("normox.whole_caption"))).child(
        row()
            .w_full()
            .gap(8.0)
            .child(whole("normox-replace", &icons::SWAP, t("normox.replace"), How::Replace))
            .child(whole("normox-highlight", &icons::UNDERLINE, t("normox.highlight"), How::Highlight)),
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
    let top = col().w_full().gap(8.0).child(title).child(grey(t("normox.about")));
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
    s.speak.text =
        TextEdit::new("On May 3 she ran 5 km in 24 minutes. The ticket was $12.50, and the train left at 10:30.");
    s.normox.follow(&s.speak.text.text);
    let mark = |was: &str, said: &str, other: &str, lit: bool| {
        let start = s.speak.text.text.find(was).unwrap_or(0);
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
    s.normox.put(&mut s.speak.text, marks, false);
}

pub(super) fn demo_selected(s: &mut AppState) {
    demo(s);
    let start = s.speak.text.text.find("The ticket").unwrap_or(0);
    s.speak.text.set_selection(start, s.speak.text.text.len());
    s.speak.text.focused = true;
    s.normox.selected = Selected { range: s.speak.text.range(), rested: true, ..Selected::default() };
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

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
        (s.normox, s.speak.text) = (Normox { on: false, live: None, ..Normox::default() }, TextEdit::new(text));
        s.speak.text.set_caret(text.len());
        s.speak.text.focused = true;
        settle(&mut s);
        s
    }

    fn asked(s: &AppState) -> Vec<&str> {
        s.shell.asked.as_ref().unwrap().iter().map(|(method, _)| method.as_str()).collect()
    }

    fn sent(s: &AppState) -> String {
        s.shell.asked.as_ref().unwrap().last().unwrap().1["text"].as_str().unwrap().to_owned()
    }

    fn reply(s: &mut AppState) {
        let (id, text) = (s.normox.ask.as_ref().unwrap().id, sent(s));
        on_engine(s, &EngineMsg::Response { id, result: Ok(answer(&text)) });
    }

    fn part(s: &AppState, of: &str) -> Option<Range<usize>> {
        let start = s.speak.text.text.find(of).unwrap();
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

    fn write(s: &mut AppState, typed: &str) {
        s.speak.text.insert(typed);
        settle(s);
    }

    /// Each place: `+` replaced, `_` highlighted, `-` brought back, `?` not sure.
    fn places(s: &AppState) -> Vec<String> {
        let sign = |m: &Mark| {
            if s.normox.back(m) {
                "-"
            } else if m.lit {
                "_"
            } else {
                "+"
            }
        };
        let doubt = |m: &Mark| if s.normox.unsure(m) { "?" } else { "" };
        shown(s).iter().map(|m| format!("{}{}{}", sign(m), doubt(m), &s.normox.seen[m.at.clone()])).collect()
    }

    #[test]
    fn a_part_is_replaced_and_another_only_highlighted() {
        let mut s = app("Це 5 км. За 24 хв. І 3 дні.");
        change(&mut s, How::Replace, Some("Це 5 км"));
        assert_eq!(s.speak.text.text, "Це п'ять кілометрів. За 24 хв. І 3 дні.");
        change(&mut s, How::Highlight, Some("24"));
        assert_eq!(s.speak.text.text, "Це п'ять кілометрів. За 24 хв. І 3 дні.");
        assert_eq!(places(&s), ["+п'ять кілометрів", "_24 хв"]);
        let spoken = s.normox.spoken(&s.speak.text.text);
        assert_eq!(spoken.as_deref(), Some("Це п'ять кілометрів. За двадцять чотири хвилини. І 3 дні."));
    }

    #[test]
    fn the_selected_part_offers_all_three_and_greys_what_changes_nothing() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        let offered = |how: Option<How>| {
            let mut s = app("Це 5 км і 3 дні.");
            if let Some(how) = how {
                change(&mut s, how, None);
            }
            s.speak.text.set_selection(0, s.speak.text.text.len());
            s.normox.selected = Selected { range: s.speak.text.range(), rested: true, ..Selected::default() };
            let noto =
                rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let env = rune::runtime::Env::new(true, 1.0);
            let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1320.0, 820.0), env, noto);
            for _ in 0..4 {
                rt.frame(0.1);
            }
            let all = rt.elements();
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
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("Це 5 км і 3 дні.", vec!["_5 км".into(), "_3".into()]));
        change(&mut s, How::Replace, Some("3"));
        assert_eq!(s.speak.text.text, "Це 5 км і три дні.");
        bring_back(&mut s, None);
        assert_eq!((s.speak.text.text.as_str(), places(&s).len()), ("Це 5 км і 3 дні.", 0));
        assert_eq!(s.normox.spoken(&s.speak.text.text), None);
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
                (s.speak.text.text.as_str(), places(s)),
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
            assert!(!s.normox.can_step(true));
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
        assert_eq!((s.speak.text.text.as_str(), s.speak.text.focus), ("Це п'ять", "Це п'ять".len()));
        write(&mut s, " км");
        wait(&mut s, 1.1);
        assert_eq!(sent(&s), "Це 5 км");
        reply(&mut s);
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("Це п'ять кілометрів", vec!["+п'ять кілометрів".into()]));
        let before = asked(&s).len();
        wait(&mut s, 5.0);
        assert_eq!(asked(&s).len(), before, "nothing new to read");
    }

    fn clear(s: &mut AppState) {
        s.speak.text.set_selection(0, s.speak.text.text.len());
        write(s, "");
    }

    #[test]
    fn a_text_typed_again_is_changed_again() {
        let ways = [(How::Replace, "Це п'ять кілометрів", "+п'ять кілометрів"), (How::Highlight, "Це 5 км", "_5 км")];
        for (how, text, place) in ways {
            for empty_for in [0.0, 1.1] {
                let mut s = app("");
                s.normox.live = Some(how);
                for _ in 0..3 {
                    clear(&mut s);
                    wait(&mut s, empty_for);
                    for c in "Це 5 км".chars() {
                        write(&mut s, &c.to_string());
                    }
                    wait(&mut s, 1.1);
                    reply(&mut s);
                    assert_eq!((s.speak.text.text.as_str(), places(&s)), (text, vec![place.into()]));
                }
            }
        }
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
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("Це п'ять кілометрів", vec!["+п'ять кілометрів".into()]));
    }

    #[test]
    fn an_accent_after_the_last_letter_of_a_changed_place_belongs_to_it() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        write(&mut s, "\u{301}");
        assert_eq!(places(&s), ["+три\u{301}"]);
        bring_back(&mut s, None);
        assert_eq!(s.speak.text.text, "Дні: 3");
    }

    #[test]
    fn an_accent_after_the_last_letter_of_a_highlighted_place_ends_the_highlight() {
        let mut s = app("Це 5 км");
        change(&mut s, How::Highlight, None);
        write(&mut s, "\u{301}");
        assert_eq!(s.normox.spoken(&s.speak.text.text), None);
    }

    /// The Stress action with this selection.
    fn stress(s: &mut AppState, anchor: usize, focus: usize) {
        s.speak.text.set_selection(anchor, focus);
        speak::stress_vowel(&mut s.speak.text);
        settle(s);
    }

    #[test]
    fn a_stress_that_carries_a_place_past_the_lines_sent_is_read_by_the_next_answer() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        press(&mut s, How::Highlight, None);
        let last_vowel = s.speak.text.text.find('и').unwrap();
        stress(&mut s, last_vowel, last_vowel);
        reply(&mut s);
        reply(&mut s);
        assert_eq!(s.normox.spoken(&s.speak.text.text).as_deref(), Some("Дні: три\u{301}"));
    }

    #[test]
    fn a_place_moved_across_the_start_of_the_lines_sent_is_still_highlighted() {
        // The last line keeps the old range of the second inside the shortened text.
        let mut s = app("Перший рядок.\nДні: 3\nThe last line.");
        change(&mut s, How::Replace, None);
        let of = part(&s, "три");
        press(&mut s, How::Highlight, of);
        s.speak.text.set_selection(0, "Перши".len());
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
        assert_eq!(s.speak.text.text, "5 км і три");
    }

    #[test]
    fn a_request_for_a_line_that_starts_inside_a_place_sends_the_whole_place() {
        let mut s = app("Дні: 3");
        change(&mut s, How::Replace, None);
        s.speak.text.set_caret("Дні: т".len());
        write(&mut s, "\n");
        s.speak.text.set_caret(s.speak.text.text.len());
        write(&mut s, " і 5");
        change(&mut s, How::Replace, Some("5"));
        assert_eq!(s.speak.text.text, "Дні: т\nри і п'ять");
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
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("3 дні і 5", vec!["_3".into()]));
    }

    #[test]
    fn a_part_waiting_while_a_replace_is_redone_stays_on_its_words() {
        let mut s = app("3 дні і 5");
        change(&mut s, How::Replace, None);
        step(&mut s, true);
        highlight_then_step(&mut s, "3", false);
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("3 дні і п'ять", vec!["_3".into(), "+п'ять".into()]));
    }

    #[test]
    fn a_part_waiting_while_bring_back_is_undone_stays_on_its_words() {
        let mut s = app("3 дні і 5");
        change(&mut s, How::Replace, None);
        bring_back(&mut s, None);
        highlight_then_step(&mut s, "5", true);
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("три дні і 5", vec!["+три".into(), "_5".into()]));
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
        let last = s.speak.text.text.rfind("п'ять").unwrap();
        press(&mut s, How::Highlight, Some(last..last + "п'ять".len()));
        step(&mut s, true);
        reply(&mut s);
        assert_eq!(sent(&s), "Ще 3 і 5");
        reply(&mut s);
        assert_eq!(places(&s), ["_5"]);
        assert_eq!(s.normox.spoken(&s.speak.text.text).as_deref(), Some("3 і 5\nЩе 3 і п'ять"));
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
        assert_eq!((s.speak.text.text.as_str(), places(&s)), ("3 дні, 5 і 3", vec!["_5".into()]));
    }

    #[test]
    fn a_part_of_an_opened_text_is_dropped_when_the_opening_is_undone() {
        let mut s = app("5 км і 3");
        speak::take_text(&mut s, "Лише 7 тут");
        settle(&mut s);
        let seven = part(&s, "7");
        press(&mut s, How::Highlight, seven);
        let (id, old) = (s.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        step(&mut s, true);
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!((s.speak.text.text.as_str(), places(&s), asked(&s).len()), ("5 км і 3", vec![], 1));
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
        assert_eq!(s.speak.text.text, "Перший рядок, 3 дні.\nЗа 24 хв");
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
            assert_eq!((s.speak.text.text.as_str(), places(&s)), ("Це 5 км", vec!["-5 км".into()]));
            s.speak.text.set_caret("Це 5 км".len());
            write(&mut s, " і 3 дні");
            wait(&mut s, 1.1);
            reply(&mut s);
            assert_eq!(
                (s.speak.text.text.as_str(), places(&s)),
                ("Це 5 км і три дні", vec!["-5 км".into(), "+три".into()])
            );
        }
    }

    #[test]
    fn an_answer_for_a_text_edited_meanwhile_is_asked_for_again() {
        let mut s = app("Це 5 км. І 3 дні.");
        let part = part(&s, "3 дні");
        press(&mut s, How::Replace, part);
        let (id, old) = (s.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        s.speak.text.set_caret(0);
        s.speak.text.insert("Ось: ");
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!(s.speak.text.text, "Ось: Це 5 км. І 3 дні.");
        reply(&mut s);
        assert_eq!(s.speak.text.text, "Ось: Це 5 км. І три дні.");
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
            let (id, old) = (s.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
            set_live(&mut s, live);
            s.speak.text = TextEdit::new(left);
            on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
            assert_eq!(s.queue.items.iter().map(|item| item.text.as_str()).collect::<Vec<_>>(), [made]);
        }
    }

    #[test]
    fn with_while_i_type_turned_off_a_new_press_adds_the_text_at_once_and_only_once() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Replace);
        speak::generate(&mut s);
        let (id, late) = (s.normox.ask.as_ref().unwrap().id, answer(&sent(&s)));
        assert!(s.queue.items.is_empty());
        set_live(&mut s, None);
        speak::generate(&mut s);
        assert_eq!(s.queue.items.len(), 1);
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(late) });
        assert_eq!((s.queue.items.len(), s.speak.text.text.as_str()), (1, "Це 5 км"));
    }

    #[test]
    fn a_failure_is_said_once_and_the_text_is_still_generated() {
        let mut s = app("Це 5 км");
        s.normox.live = Some(How::Replace);
        speak::generate(&mut s);
        let error = crate::engine::protocol::EngineError {
            code: "not_ready".into(),
            message: "No internet.".into(),
            detail: None,
            reason: Some("normox_models".into()),
        };
        let id = s.normox.ask.as_ref().unwrap().id;
        on_engine(&mut s, &EngineMsg::Response { id, result: Err(error) });
        assert_eq!((s.shell.toasts.len(), s.queue.items.len()), (1, 1));
        wait(&mut s, 5.0);
        assert_eq!(asked(&s).iter().filter(|method| **method == "text.normox").count(), 1);
    }

    #[test]
    fn a_highlighted_place_that_is_edited_is_read_again_and_a_replaced_one_keeps_the_edit() {
        let mut s = app("Це 5 км і 3 дні.");
        change(&mut s, How::Highlight, Some("5 км"));
        change(&mut s, How::Replace, Some("3"));
        s.speak.text.set_caret("Це 5".len());
        write(&mut s, "0");
        assert_eq!(places(&s), ["+три"]);
        let at = part(&s, "три").unwrap();
        s.speak.text.set_selection(at.start, at.end);
        write(&mut s, "чотири");
        change(&mut s, How::Replace, None);
        assert_eq!(places(&s).last().unwrap(), "+чотири");
        change(&mut s, How::Highlight, Some("чотири"));
        assert!(s.normox.spoken(&s.speak.text.text).unwrap().ends_with("чотири дні."), "the edit is what is said");
    }

    #[test]
    fn another_reading_settles_an_unsure_place_both_ways() {
        for (how, text) in [(How::Replace, "По сьоме."), (How::Highlight, "По 7.")] {
            let mut s = app("По 7.");
            change(&mut s, how, None);
            assert!(places(&s)[0].contains('?'));
            s.normox.choose(&mut s.speak.text, 0, "сьоме");
            assert_eq!(s.speak.text.text, text);
            assert!(!places(&s)[0].contains('?'));
            assert_eq!(s.normox.spoken(text).unwrap_or(text.into()), "По сьоме.");
            step(&mut s, true);
            assert!(places(&s)[0].contains('?'));
        }
    }

    #[test]
    fn the_marks_come_back_with_their_text_after_a_restart() {
        let mut s = app("Це 5 км, по 7.");
        change(&mut s, How::Replace, Some("5"));
        change(&mut s, How::Highlight, Some("7"));
        assert!(s.normox.take_unsaved() && !s.normox.take_unsaved());
        let (saved, text) = (s.normox.saved().unwrap(), s.speak.text.text.clone());
        let mut next = Normox { live: None, ..Normox::default() };
        next.restore(&saved, "another text");
        assert!(next.marks.is_empty());
        next.restore(&saved, &text);
        assert_eq!((&next.marks, next.spoken(&text)), (&s.normox.marks, s.normox.spoken(&text)));
        let old = json!({ "text": "7 a", "marks": [{ "at": { "start": 0, "end": 1 }, "was": "7", "said": "сім" }] });
        next.restore(&old.to_string(), "7 a");
        assert_eq!(next.marks.len(), 1);
    }

    #[test]
    fn a_late_answer_does_not_touch_a_text_opened_meanwhile() {
        let mut s = app("Це 5 км.");
        press(&mut s, How::Replace, None);
        let (id, old) = (s.normox.ask.as_ref().unwrap().id, answer("Це 5 км."));
        speak::take_text(&mut s, "Інший текст, 7 км.");
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(old) });
        assert_eq!(s.speak.text.text, "Інший текст, 7 км.");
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
        speak::generate(&mut s);
        assert!(s.normox.ask.is_some() && s.queue.items.is_empty());
        s.shell.toasts.clear();
        s
    }

    fn reply(s: &mut AppState, said: Option<&str>) {
        s.shell.now += 2.0;
        let id = s.normox.ask.as_ref().unwrap().id;
        let text = asked(s).pop().unwrap();
        let pieces = match said {
            Some(said) => json!([{ "text": text.strip_suffix("5 km").unwrap() }, { "text": said, "was": "5 km" }]),
            None => json!([{ "text": text }]),
        };
        on_engine(s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": pieces })) });
    }

    fn fail(s: &mut AppState) {
        s.shell.now += 2.0;
        let id = s.normox.ask.as_ref().unwrap().id;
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
            assert!(s.normox.ask.is_none(), "only a press asks again");
            seen(&mut s);
            speak::generate(&mut s);
            assert!(s.normox.ask.is_some() && made(&s).is_empty());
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
            s.normox.follow(&s.speak.text.text);
            live(&mut s);
            fail(&mut s);
            assert_eq!(toasts(&s), ["No internet."]);
            seen(&mut s);
            s
        };
        let mut s = failed();
        speak::generate(&mut s);
        assert!(s.normox.ask.is_some() && made(&s).is_empty());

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
    fn a_press_for_the_cloud_sends_nothing_when_normox_cannot_be_asked() {
        for (place, items) in [(CLOUD, vec![]), (Where::Here, vec!["here"])] {
            let mut s = chosen(&format!("{} 5 km", one_part(56_000)));
            choose(&mut s, place);
            s.shell.normox_languages = vec![speak::language(&s)];
            s.normox = Normox { on: false, live: Some(How::Replace), ..Normox::default() };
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
        s
    }

    /// Normox answers what it was asked last, and changes nothing.
    fn reads_it(s: &mut AppState) {
        s.shell.now += 2.0;
        let (id, text) = (s.normox.ask.as_ref().unwrap().id, asked(s).pop().unwrap());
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
        let text = s.speak.text.text.replacen(from, to, 1);
        assert_ne!(text, s.speak.text.text);
        s.speak.text = rune::TextEdit::new(text);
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
                s.normox.follow(&s.speak.text.text);
                s.normox.unread = None;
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
            }),
        ];
        let mut sent_unread = Vec::new();
        for (what, start, change) in cases {
            let mut s = start();
            change(&mut s);
            if s.normox.ask.is_some() {
                reads_it(&mut s);
            }
            assert!(made(&s).is_empty(), "{what}");
            presses(&mut s);
            if !made(&s).is_empty() {
                sent_unread.push(what);
                continue;
            }
            assert_eq!(toasts(&s), [READING], "{what}");
            assert_eq!(asked(&s).pop().as_ref(), Some(&s.speak.text.text), "{what}: all of it is read");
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
        let (id, text) = (s.normox.ask.as_ref().unwrap().id, asked(s).pop().unwrap());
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
        assert!(s.speak.text.text.starts_with("It is 5 km."), "the text stays");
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
            assert!(s.normox.ask.is_none() && s.normox.spoken(&s.speak.text.text).is_none());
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
            assert!(asked(&s).len() == before && !unread(&s), "nothing to ask about");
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
            assert_eq!((made(&s), toasts(&s), s.normox.ask.is_none()), (vec![], vec![WAITS], true));
        }

        // The user reads a selection instead.
        let mut s = unread_text();
        presses(&mut s);
        s.shell.toasts.clear();
        press(&mut s, How::Replace, Some(0..5));
        assert!(s.normox.ask.as_ref().is_some_and(|ask| ask.then.is_none()));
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
        speak::take_text(&mut s, &format!("It is 5 km.\n{}", one_part(56_000)));
        press(&mut s, How::Replace, Some(6..10));
        presses(&mut s);
        assert!(s.normox.ask.as_ref().is_some_and(|ask| ask.then.is_some()));
        s.shell.toasts.clear();
        step(&mut s, true);
        shell::settle(&mut s, &mut rune::Tx::default());
        assert_eq!((s.speak.text.text.as_str(), made(&s), toasts(&s)), ("Short.", vec![], vec![ORDER_CHANGED]));
        assert!(s.normox.ask.is_none());

        // An answer that is not about the text that was sent.
        let mut s = unread_text();
        presses(&mut s);
        s.shell.toasts.clear();
        let id = s.normox.ask.as_ref().unwrap().id;
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": [] })) });
        let said = UNREAD.replace("No internet.", "Normox could not change this text.");
        assert_eq!((made(&s), toasts(&s), s.normox.ask.is_none()), (vec![], vec![said.as_str()], true));

        // The text was edited meanwhile and cannot be asked about again.
        let mut s = unread_text();
        press(&mut s, How::Replace, None);
        presses(&mut s);
        write(&mut s, "The end.", "The end of it.");
        s.shell.toasts.clear();
        let (id, text) = (s.normox.ask.as_ref().unwrap().id, asked(&s).pop().unwrap());
        s.shell.asked = None;
        on_engine(&mut s, &EngineMsg::Response { id, result: Ok(json!({ "pieces": [{ "text": text }] })) });
        assert!(made(&s).is_empty() && s.normox.ask.is_none());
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
            assert!(made(&s).is_empty() && s.normox.ask.is_some());
            set_live(&mut s, None);
            seen(&mut s);
            speak::generate(&mut s);
            assert_eq!((made(&s), s.normox.ask.is_none()), (items.to_vec(), true));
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
        |s| s.speak.text = rune::TextEdit::new(format!("{} 6 km", one_part(56_000))),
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
            while s.normox.ask.is_some() {
                reply(&mut s, None);
            }
            assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]), "{at}");
            assert!(s.speak.chooser.choosing);
        }
    }

    #[test]
    fn a_stress_is_paid_for_only_by_a_press_that_showed_its_price() {
        let stress = |s: &mut AppState| {
            let vowel = s.speak.text.text.find('у').unwrap();
            s.speak.text.set_selection(vowel, vowel);
            speak::stress_vowel(&mut s.speak.text);
            assert!(s.speak.text.text.ends_with("му\u{301}ка"));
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
        presses(&mut s);
        s.shell.toasts.clear();
        stress(&mut s);
        shell::settle(&mut s, &mut rune::Tx::default());
        reads_it(&mut s);
        assert_eq!((made(&s), toasts(&s)), (vec![], vec![ORDER_CHANGED]));

        presses(&mut s);
        reads_it(&mut s);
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
        speak::generate(&mut s);
        reply(&mut s, None);
        assert!(s.queue.items.is_empty() && cloud::is_asking(&s));
    }
}
