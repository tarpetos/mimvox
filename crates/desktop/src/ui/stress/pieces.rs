//! Cuts a text into what the engine reads at a time.

use super::{is_digit, is_letter, is_space, is_word, nfc};
use crate::ui::marks::{self, SOUNDS, SPEEDS};
use std::borrow::Cow;
use std::ops::Range;
use unicode_normalization::{IsNormalized, is_nfc_quick};

/// `PIECE` of the engine's `omnivoice_text.py`, in characters.
const PIECE: usize = 2000;
/// A period after one ends no sentence: `_ABBREV` of the engine's `tts.py`.
const ABBREVIATIONS: [&str; 56] = [
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "no", "inc", "ltd", "mt", "gen",
    "col", "lt", "capt", "sgt", "fig", "approx", "bc", "čj", "čl", "čp", "doc", "hl", "ing", "judr", "kap", "mgr",
    "mj", "mudr", "např", "obr", "odst", "okr", "phdr", "popř", "pozn", "př", "příp", "resp", "rndr", "spol", "str",
    "sv", "tj", "tzn", "tzv", "ul", "vč", "zejm", "zn",
];
/// A period after one ends a sentence only before a capital: `_MAY_END`, with Roman numerals besides.
const MAY_END: [&str; 21] = [
    "atd", "apod", "atp", "aj", "event", "hod", "sek", "min", "max", "tis", "mil", "mld", "stol", "tab", "tel", "tř",
    "pol", "roč", "Sb", "CSc", "Ph.D",
];
/// In `ORDINAL` of the engine's `textlang.py`.
const MONTHS: &str = "Januar Jänner Februar März April Mai Juni Juli August September Oktober November Dezember";

/// What the engine reads at a time, without the marks between its stretches.
#[derive(Default)]
pub struct Piece(pub Vec<Stretch>);

pub struct Stretch {
    pub at: Range<usize>,
    /// Read with a space before it.
    pub apart: bool,
}

impl Piece {
    pub fn range(&self) -> Range<usize> {
        self.0.first().map_or(0, |first| first.at.start)..self.0.last().map_or(0, |last| last.at.end)
    }

    /// What of it lies in this range of the text.
    pub fn within(&self, range: &Range<usize>) -> Piece {
        let inside = self.0.iter().filter_map(|Stretch { at, apart }| {
            let at = at.start.max(range.start)..at.end.min(range.end);
            (at.start < at.end).then_some(Stretch { at, apart: *apart })
        });
        Piece(inside.collect())
    }
}

/// The piece around a selection, for a model that uses these marks.
pub fn around(text: &str, selection: &Range<usize>, used: &[&str]) -> Option<Piece> {
    // A selection may end inside a character.
    let bytes = text.as_bytes();
    if bytes[selection.clone()].contains(&b'\n') {
        return None;
    }
    let start = bytes[..selection.start].iter().rposition(|&b| b == b'\n').map_or(0, |i| i + 1);
    let end = bytes[selection.end..].iter().position(|&b| b == b'\n').map_or(text.len(), |i| selection.end + i);
    let holds = |range: &Range<usize>| range.start <= selection.start && selection.end <= range.end;
    let piece = cut_at_marks(text, start..end, used).into_iter().find(|piece| holds(&piece.range()))?;
    // A caret between two sentences is at the start of the second.
    let part = whole_sentences(text, &piece).into_iter().rfind(holds)?;
    Some(piece.within(&part)).filter(|piece| holds(&piece.range()))
}

#[cfg(test)]
pub fn all(text: &str, used: &[&str]) -> Vec<Piece> {
    let mut found = Vec::new();
    let mut start = 0;
    for line in text.split('\n') {
        for piece in cut_at_marks(text, start..start + line.len(), used) {
            found.extend(whole_sentences(text, &piece).iter().map(|part| piece.within(part)));
        }
        start += line.len() + 1;
    }
    found
}

fn trimmed(text: &str, Range { start, end }: Range<usize>) -> Range<usize> {
    let start = end - text[start..end].trim_start_matches(is_space).len();
    start..start + text[start..end].trim_end_matches(is_space).len()
}

/// A paragraph with a piece begun where a mark changes the style or the speed, as `segment_text` cuts it. It also cuts
/// a sentence that is too long for one go, which the app leaves out.
fn cut_at_marks(text: &str, paragraph: Range<usize>, used: &[&str]) -> Vec<Piece> {
    let paragraph = trimmed(text, paragraph);
    let found = marks::find(&text[paragraph.clone()]).into_iter();
    let found = found.map(|(from, to, name)| (paragraph.start + from..paragraph.start + to, name));
    // A sound that the model makes is read like a word.
    let found: Vec<_> = found.filter(|(_, name)| !(SOUNDS.contains(name) && used.contains(name))).collect();
    let turns = |(_, name): &(Range<usize>, &str)| used.contains(name);
    let sentences = if found.iter().any(turns) { sentences(text, paragraph) } else { vec![paragraph] };

    let mut pieces: Vec<Piece> = Vec::new();
    // The style and the speed of the last piece.
    let mut last = (None, None);
    let mut found = &found[..];
    for sentence in sentences {
        let own;
        (own, found) = found.split_at(found.partition_point(|(mark, _)| mark.start < sentence.end));
        let turning = own.iter().any(turns);
        let (mut now, mut said) = ((None, None), false);
        let (mut from, mut run) = (sentence.start, Vec::new());
        for mark in own.iter().map(Some).chain([None]) {
            let (to, next) = mark.map_or((sentence.end, sentence.end), |(mark, _)| (mark.start, mark.end));
            let at = trimmed(text, from..to);
            from = next;
            if !at.is_empty() {
                run.push(Stretch { at, apart: !run.is_empty() });
            }
            if mark.is_some_and(|mark| !turns(mark)) {
                continue;
            }
            // Signs without a word join the words before them in the sentence, or are not read.
            let speaks = !turning || run.iter().any(|stretch| text[stretch.at.clone()].contains(is_word));
            if speaks && !run.is_empty() {
                if pieces.is_empty() || now != last {
                    pieces.push(Piece::default());
                } else {
                    run[0].apart = true;
                }
                (last, said) = (now, true);
            }
            if said && let Some(piece) = pieces.last_mut() {
                piece.0.append(&mut run);
            }
            run.clear();
            match mark {
                Some((_, name)) if SPEEDS.contains(name) => now.1 = Some(*name),
                Some((_, name)) => now.0 = Some(*name),
                None => {}
            }
        }
    }
    pieces
}

/// The sentences of a paragraph, as `_split_sentences` ends them.
fn sentences(text: &str, paragraph: Range<usize>) -> Vec<Range<usize>> {
    let is_sign = |c| ".!?…".contains(c);
    let mut sentences = Vec::new();
    let (mut start, mut from) = (paragraph.start, paragraph.start);
    while let Some(i) = text[from..paragraph.end].find(is_sign) {
        let sign = from + i;
        let after =
            text[sign..paragraph.end].trim_start_matches(is_sign).trim_start_matches(|c| "\"'”’»)]".contains(c));
        let next = after.trim_start_matches(is_space);
        from = paragraph.end - after.len();
        if next.len() < after.len() && ends_sentence(&text[start..sign], &text[sign..from], next) {
            sentences.push(start..from);
            start = paragraph.end - next.len();
        }
    }
    sentences.push(start..paragraph.end);
    sentences
}

/// The first of these words, composed as in the text in which the engine ends the sentences.
fn composed<'a>(mut words: impl Iterator<Item = &'a str>) -> Cow<'a, str> {
    let word = words.next().unwrap_or_default();
    match is_nfc_quick(word.chars()) {
        IsNormalized::Yes => word.into(),
        _ => nfc(word).iter().map(|c| c.c).collect(),
    }
}

/// Whether a sentence ends with these signs, between what it has before them and what follows.
fn ends_sentence(before: &str, signs: &str, next: &str) -> bool {
    let before = &composed(before.rsplit(is_space));
    let word = before.rsplit(|c| !matches!(c, 'A'..='Z' | 'a'..='z' | 'À'..='ž' | '.')).next().unwrap_or_default();
    let word = word.to_lowercase();
    let word = word.trim_end_matches('.');
    let initial = word.chars().count() == 1 && word.starts_with(|c| matches!(c, 'a'..='z' | 'č'));
    if signs.starts_with('.') && (initial || ABBREVIATIONS.contains(&word)) {
        return false;
    }
    let goes_on = before.ends_with(is_digit) && goes_on(next);
    signs != "." || !goes_on && (next.starts_with(char::is_uppercase) || !may_end(before))
}

/// Whether this goes on after a number with a period, as in `5. про`, `5. – 7.` and `5. 10. 2026`.
fn goes_on(next: &str) -> bool {
    let is_small = |c: char| matches!(c, 'a'..='\u{58f}' | '\u{1e00}'..='\u{1fff}') && c.is_lowercase();
    let rest = next.trim_start_matches(is_digit);
    let digits = next[..next.len() - rest.len()].chars().count();
    let ends = |rest: &str| rest.is_empty() || rest.starts_with(is_space);
    next.starts_with(is_small)
        || next.strip_prefix(['–', '-']).is_some_and(|rest| rest.trim_start_matches(is_space).starts_with(is_digit))
        || matches!(digits, 1 | 2) && rest.strip_prefix('.').is_some_and(ends)
        || digits == 4 && !rest.starts_with(is_word)
        || next.starts_with("Jahrhundert")
        || {
            let word = composed(next.split(is_space));
            MONTHS.split(' ').any(|month| word.strip_prefix(month).is_some_and(|rest| !rest.starts_with(is_word)))
        }
}

fn may_end(before: &str) -> bool {
    let is_whole = |rest: &str| !rest.ends_with(is_word);
    let numerals = before.trim_end_matches(['I', 'V', 'X']);
    numerals.len() < before.len() && is_whole(numerals)
        || MAY_END.iter().any(|word| before.strip_suffix(word).is_some_and(is_whole))
}

/// Whole sentences of up to `PIECE` characters, as `_pieces` cuts them.
fn whole_sentences(text: &str, whole: &Piece) -> Vec<Range<usize>> {
    let Range { start, end } = whole.range();
    let mut cuts = vec![start];
    // Where the current sentence begins, as byte and character offsets, and the characters before its piece.
    let (mut sentence, mut piece) = ((start, 0), 0);
    let mut before = [' '; 2];
    let chars = whole.0.iter().flat_map(|Stretch { at, apart }| {
        let own = text[at.clone()].char_indices().map(|(i, c)| (at.start + i, Some(c)));
        apart.then_some((at.start, Some(' '))).into_iter().chain(own)
    });
    for (n, (at, c)) in chars.chain([(end, None)]).enumerate() {
        if c.is_none_or(|c| ".!?…".contains(before[0]) && is_space(before[1]) && is_letter(c)) {
            if sentence.1 > piece && n - piece > PIECE {
                cuts.push(sentence.0);
                piece = sentence.1;
            }
            sentence = (at, n);
        }
        if let Some(c) = c {
            before = [before[1], c];
        }
    }
    cuts.push(end);
    cuts.windows(2).map(|cut| cut[0]..cut[1]).collect()
}
