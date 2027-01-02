mod pieces;

use std::ops::Range;
use std::rc::Rc;

use pieces::{Piece, Stretch};

use unicode_general_category::{GeneralCategory, get_general_category};
use unicode_normalization::char::{canonical_combining_class, compose, decompose_canonical};
use unicode_normalization::{IsNormalized, is_nfc_quick};

use crate::state::Platform;

const ACUTE: char = '\u{301}';
const GRAVE: char = '\u{300}';
/// Stands for a `+` that is a stress mark.
const PLUS: char = '\0';
/// The engine removes this sign from the text, then holds each phoneme group with it.
const HELD: char = '\u{e000}';
/// Stored characters that are read as a grave, which is dropped, or not at all. NFC makes U+0340 a U+0300.
const UNREAD: [char; 3] = [GRAVE, '\u{340}', HELD];

pub fn applies(lang: &str) -> bool {
    matches!(lang, "uk" | "ru" | "be")
}

/// The stress shortcut as the tooltip names it.
pub fn stress_keys(platform: Platform) -> &'static str {
    match platform {
        Platform::MacOs => "Cmd+'",
        Platform::Other => "Ctrl+'",
    }
}

/// A character as the engine sees it, with the bytes of the text it stands for.
#[derive(Clone)]
pub struct Char {
    pub c: char,
    pub at: Range<usize>,
    /// Not the first character read from its stored one, as the acute of U+0344 is not.
    later: bool,
}

impl Char {
    /// What an acute leaves of its stored character: only U+0344 holds one after something else, the diaeresis that
    /// NFC joined to the letter.
    fn without_acute(&self) -> &'static str {
        if self.later { "\u{308}" } else { "" }
    }
}

pub struct Word {
    pub range: Range<usize>,
    pub letters: Vec<Char>,
    /// The piece the engine reads the word in, as read; all its words share it.
    read: Rc<[Char]>,
    /// Its place there, which NFC can order differently from the bytes.
    run: Range<usize>,
}

fn piece_words(text: &str, piece: &Piece) -> Vec<Word> {
    let read: Rc<[Char]> = engine_chars(text, piece).into();
    let mut next = 0;
    // Where the previous word ends.
    let mut taken = piece.range().start;
    read.split(|ch| !in_word(ch.c))
        .filter_map(|run| {
            let from = next;
            next += run.len() + 1;
            let letters: Vec<Char> = run.iter().filter(|ch| !matches!(ch.c, PLUS | ACUTE)).cloned().collect();
            if letters.is_empty() {
                return None;
            }
            // A stored character read in two places stays with the first, so that no two words share it.
            let mut own = run.iter().filter(|ch| !ch.later);
            let first = own.next()?;
            let (from_byte, to_byte) = (first.at.start, own.next_back().unwrap_or(first).at.end);
            // A grave that NFC joined to the letter before stays with that letter.
            let previous = read[..from].last().map_or(0, |ch| ch.at.end);
            // The word takes the graves on both its sides, up to the farthest one.
            let before = &text[text[..from_byte].trim_end_matches(UNREAD).len()..from_byte];
            let after = &text[to_byte..text.len() - text[to_byte..].trim_start_matches(UNREAD).len()];
            let start = (from_byte - before.trim_start_matches(HELD).len()).max(previous.max(taken).min(from_byte));
            let end = to_byte + after.trim_end_matches(HELD).len();
            taken = end;
            Some(Word { range: start..end, letters, read: Rc::clone(&read), run: from..from + run.len() })
        })
        .collect()
}

#[derive(Debug, PartialEq)]
pub enum Kind {
    Plus,
    Acute,
    Capital,
}

pub struct Mark {
    pub kind: Kind,
    /// Index into `Word::letters` of the vowel.
    pub letter: usize,
    pub at: Range<usize>,
    /// What a `+` or an acute leaves at `at` when it goes: a stored U+0344 also holds a diaeresis.
    #[cfg_attr(not(test), expect(dead_code, reason = "only tests read it"))]
    pub rest: &'static str,
}

pub struct Stresses {
    pub marks: Vec<Mark>,
    /// The letter whose capital would be the stress if the word had no `+` or acute.
    pub hidden: Option<usize>,
}

#[cfg(test)]
impl Stresses {
    pub fn vowels(&self) -> Vec<usize> {
        let mut vowels: Vec<usize> = self.marks.iter().map(|mark| mark.letter).collect();
        vowels.dedup();
        vowels
    }
}

pub fn stressed(word: &Word) -> Stresses {
    let read = &word.read;
    let mut marks = Vec::new();
    let mut letter = 0;
    for (i, ch) in read.iter().enumerate().take(word.run.end).skip(word.run.start) {
        match ch.c {
            PLUS => {
                if read.get(i + 1).is_some_and(|next| is_vowel(next.c)) {
                    marks.push(Mark { kind: Kind::Plus, letter, at: ch.at.clone(), rest: "" });
                }
            }
            ACUTE => {
                if letter > 0 && is_vowel(word.letters[letter - 1].c) {
                    marks.push(Mark {
                        kind: Kind::Acute,
                        letter: letter - 1,
                        at: ch.at.clone(),
                        rest: ch.without_acute(),
                    });
                }
            }
            _ => letter += 1,
        }
    }
    let letters = &word.letters;
    if lone_capital(letters) {
        marks.clear();
    }
    let mut hidden = capital_stress(letters, starts_sentence(&read[..word.run.start]));
    if marks.is_empty()
        && let Some(letter) = hidden.take()
    {
        marks.push(Mark { kind: Kind::Capital, letter, at: letters[letter].at.clone(), rest: "" });
    }
    Stresses { marks, hidden }
}

/// The letter whose capital the engine reads as the stress of a word without other marks.
fn capital_stress(letters: &[Char], starts_sentence: bool) -> Option<usize> {
    let first = letters.iter().position(|l| l.c.is_alphabetic()).unwrap_or(0);
    let mut capitals = (first + 1..letters.len()).filter(|&i| letters[i].c.is_uppercase());
    let (Some(capital), None) = (capitals.next(), capitals.next()) else { return None };
    // МінОборони is a name, замОк a stress.
    let name = letters[first].c.is_uppercase() && !starts_sentence;
    (is_vowel(letters[capital].c) && letters.iter().any(|l| l.c.is_lowercase()) && !name).then_some(capital)
}

/// The engine's `_SENTENCE_START`, which `take_marks` lets look back 20 characters.
fn starts_sentence(before: &[Char]) -> bool {
    let ends_sentence = |c: char| ".!?…:\n".contains(c);
    before
        .iter()
        .rev()
        .take(20)
        .find(|ch| ends_sentence(ch.c) || is_word(ch.c))
        .map_or(before.len() <= 20, |ch| ends_sentence(ch.c))
}

/// Python's `\w`, by general category: std's predicates also take some marks and symbols.
fn is_word(c: char) -> bool {
    c == '_' || is_letter(c) || is_digit(c)
}

/// Python's `\d`.
fn is_digit(c: char) -> bool {
    c.is_ascii_digit() || !c.is_ascii() && get_general_category(c) == GeneralCategory::DecimalNumber
}

/// Python's `[^\W\d_]`: a letter, or a number that is not a decimal digit.
fn is_letter(c: char) -> bool {
    use GeneralCategory::*;
    // Cyrillic and ASCII skip the lookup, which in a dev build copies 50 KB of tables on each call.
    is_cyrillic(c)
        || c.is_ascii_alphabetic()
        || !c.is_ascii()
            && matches!(
                get_general_category(c),
                UppercaseLetter
                    | LowercaseLetter
                    | TitlecaseLetter
                    | ModifierLetter
                    | OtherLetter
                    | LetterNumber
                    | OtherNumber
            )
}

/// Python's whitespace, which `strip()` and `\s` use, also has U+001C to U+001F.
fn is_space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

/// A piece as the engine's `take_marks` splits it: prepared, no graves, stress pluses as `PLUS`, acutes resolved.
fn engine_chars(text: &str, piece: &Piece) -> Vec<Char> {
    let mut chars: Vec<Char> = Vec::new();
    for Stretch { at, apart } in &piece.0 {
        if let Some(last) = chars.last().filter(|_| *apart) {
            chars.push(Char { c: ' ', at: last.at.end..at.start, later: false });
        }
        chars.extend(
            nfc(&text[at.clone()])
                .into_iter()
                .map(|ch| Char { at: at.start + ch.at.start..at.start + ch.at.end, ..ch }),
        );
    }
    // `segment_text` leaves one space of several.
    chars.dedup_by(|next, ch| is_space(next.c) && is_space(ch.c));
    chars.retain(|ch| ch.c != HELD);
    chars = hold_phonemes(&chars);
    chars.retain(|ch| ch.c != GRAVE);
    for i in 0..chars.len() {
        let after_fits = chars.get(i + 1).is_some_and(|next| is_vowel(next.c));
        let before_fits = i
            .checked_sub(1)
            .map(|j| chars[j].c)
            .is_none_or(|c| is_cyrillic(c) || is_apostrophe(c) || !(is_word(c) || c == '+'));
        if chars[i].c == '+' && after_fits && before_fits {
            chars[i].c = PLUS;
        }
    }
    for i in 0..chars.len() {
        if matches!(chars[i].c, '´' | 'ˊ') {
            chars[i].c = if i > 0 && is_vowel(chars[i - 1].c) { ACUTE } else { '\'' };
        }
    }
    chars
}

/// Puts one `HELD` in place of each OmniVoice phoneme group (`[B EY1 S]`), as the engine's `_PHONEMES` does.
fn hold_phonemes(chars: &[Char]) -> Vec<Char> {
    let mut held = Vec::with_capacity(chars.len());
    let mut i = 0;
    while i < chars.len() {
        if chars[i].c == '['
            && let Some(len) = chars[i + 1..].iter().position(|ch| matches!(ch.c, '[' | ']'))
            && chars[i + 1 + len].c == ']'
            && is_phonemes(&chars[i + 1..i + 1 + len].iter().map(|ch| ch.c).collect::<String>())
        {
            let at = chars[i].at.start..chars[i + 1 + len].at.end;
            held.push(Char { c: HELD, at, later: false });
            i += len + 2;
        } else {
            held.push(chars[i].clone());
            i += 1;
        }
    }
    held
}

/// Whether the inside of brackets is ARPAbet phonemes, at least one of them a vowel with its stress digit.
fn is_phonemes(inside: &str) -> bool {
    let is_phoneme = |token: &str| {
        let name = token.strip_suffix(['0', '1', '2']).unwrap_or(token);
        (1..=3).contains(&name.len()) && name.bytes().all(|b| b.is_ascii_uppercase())
    };
    let is_stressed = |token: &str| match token.as_bytes() {
        [b'A' | b'E' | b'I' | b'O' | b'U', second, b'0'..=b'2'] => second.is_ascii_uppercase(),
        _ => false,
    };
    let tokens = || inside.split(is_space).filter(|token| !token.is_empty());
    !inside.starts_with(is_space)
        && !inside.ends_with(is_space)
        && tokens().all(is_phoneme)
        && tokens().any(is_stressed)
}

/// NFC of the text, each character with the stored bytes it stands for.
fn nfc(text: &str) -> Vec<Char> {
    let mut out = Vec::new();
    let mut from = 0;
    for (i, c) in text.char_indices() {
        if i > from && starts_segment(c) {
            compose_segment(text, from..i, &mut out);
            from = i;
        }
    }
    compose_segment(text, from..text.len(), &mut out);
    out
}

/// A code point the engine's Unicode 16 has not assigned: to its NFC, a starter that joins nothing.
fn is_newer(c: char) -> bool {
    get_general_category(c) == GeneralCategory::Unassigned
}

/// The class the engine's NFC sorts by: `unicode-normalization` has a later Unicode, which classes newer marks.
fn combining_class(c: char) -> u8 {
    let class = canonical_combining_class(c);
    if class != 0 && is_newer(c) { 0 } else { class }
}

/// Whether NFC never joins `c` with what comes before it.
fn starts_segment(c: char) -> bool {
    let mut first = None;
    decompose_canonical(c, |d| {
        first.get_or_insert(d);
    });
    [Some(c), first]
        .into_iter()
        .flatten()
        .all(|c| combining_class(c) == 0 && is_nfc_quick([c].into_iter()) != IsNormalized::Maybe)
}

fn compose_segment(text: &str, segment: Range<usize>, out: &mut Vec<Char>) {
    let mut decomposed = Vec::new();
    for (i, c) in text[segment.clone()].char_indices() {
        let at = segment.start + i..segment.start + i + c.len_utf8();
        let mut later = false;
        decompose_canonical(c, |c| {
            decomposed.push(Char { c, at: at.clone(), later });
            later = true;
        });
    }
    for marks in decomposed.split_mut(|ch| combining_class(ch.c) == 0) {
        marks.sort_by_key(|ch| combining_class(ch.c));
    }
    let mut starter = None::<usize>;
    let mut last_class = 0;
    for ch in decomposed {
        let class = combining_class(ch.c);
        if let Some(s) = starter
            && (s + 1 == out.len() || last_class < class)
            && let Some(c) = compose(out[s].c, ch.c)
        {
            let base = &mut out[s];
            base.c = c;
            base.at = base.at.start.min(ch.at.start)..base.at.end.max(ch.at.end);
            continue;
        }
        if class == 0 {
            starter = Some(out.len());
        }
        last_class = class;
        out.push(ch);
    }
}

/// The vowel the Stress action acts on.
struct Vowel<'a> {
    word: &'a Word,
    letter: usize,
}

impl Vowel<'_> {
    /// Its stored bytes, without its marks.
    fn at(&self) -> Range<usize> {
        self.word.letters[self.letter].at.clone()
    }
}

/// The Stress action's edit on the target vowel of a selection, which an empty one has at its caret. `used` are the
/// speech marks that the model of the text uses.
pub fn target(text: &str, selection: Range<usize>, used: &[&str]) -> Option<Edit> {
    // Only the piece around the selection can hold its vowel. Reading all of 200 000 characters took 45 ms.
    let piece = pieces::around(text, &selection, used)?;
    let words = piece_words(text, &piece);
    let vowel = pointed(text, &words, selection)?;
    let edit = action(text, &vowel);
    reads_as_meant(text, &piece, &words, &vowel, &edit).then_some(edit)
}

/// The vowel the selection points at, if it takes an acute.
fn pointed<'a>(text: &str, words: &'a [Word], selection: Range<usize>) -> Option<Vowel<'a>> {
    let caret = selection.start;
    let mut found = None;
    for (n, word) in words.iter().enumerate() {
        let marks = stressed(word).marks;
        for letter in (0..word.letters.len()).filter(|&i| is_vowel(word.letters[i].c)) {
            let whole = with_marks(text, word, &marks, letter);
            let at = &word.letters[letter].at;
            if !selection.is_empty() {
                if (whole.start..=at.start).contains(&selection.start) && (at.end..=whole.end).contains(&selection.end)
                {
                    found = Some((n, letter));
                }
            } else if whole.contains(&caret) {
                // The vowel at the caret wins over the one before it, found earlier.
                found = Some((n, letter));
                break;
            } else if whole.end == caret {
                found = Some((n, letter));
            }
        }
    }
    let (n, letter) = found?;
    let word = &words[n];
    takes_acute(text, word, letter).then_some(Vowel { word, letter })
}

/// A word of the stored text replaced by a new one.
pub struct Edit {
    pub range: Range<usize>,
    pub word: String,
    /// The bytes of the old text that changed, in order, each with the length of what took their place.
    changes: Vec<(Range<usize>, usize)>,
}

impl Edit {
    /// Where a caret or selection end of the old text belongs in the new one.
    pub fn map(&self, at: usize) -> usize {
        // Just after the vowel is after its accent, never between the two.
        let before = self.changes.iter().take_while(|(old, _)| old.end <= at);
        before.fold(at, |new, (old, len)| new + len - old.len())
    }
}

/// Whether the action takes the vowel's mark away: an acute or a capital stresses it, a `+` alone becomes an accent.
fn removes(marks: &[Mark], letter: usize) -> bool {
    marks.iter().any(|mark| mark.letter == letter && mark.kind != Kind::Plus)
}

/// What an edit must keep of a word: its letters, and the places of the vowels a `+` or an acute stresses. Both leave
/// apostrophes out, as a `´` read as one goes when it would become a stress.
fn reading(word: &Word) -> (String, Vec<usize>) {
    let mut marked = vec![false; word.letters.len()];
    for mark in stressed(word).marks {
        marked[mark.letter] |= mark.kind != Kind::Capital;
    }
    let (mut letters, mut places) = (String::new(), Vec::new());
    let kept = word.letters.iter().zip(marked).filter(|(letter, _)| letter.c != '\'');
    for (place, (letter, marked)) in kept.enumerate() {
        letters.extend(letter.c.to_lowercase());
        if marked {
            places.push(place);
        }
    }
    // The engine reads a NUL that ends a word as one more stress, past the last letter.
    if word.read[word.run.end - 1].c == PLUS {
        places.push(usize::MAX);
    }
    (letters, places)
}

/// Whether the new text reads as meant: the same words, and the vowel's stress put or taken away with no other mark
/// made or lost. `words` are those of the piece.
fn reads_as_meant(text: &str, piece: &Piece, words: &[Word], vowel: &Vowel, edit: &Edit) -> bool {
    // Nothing the edit changes is read across a space, so what lies between two reads as it does in the whole text.
    let start = text[..edit.range.start].trim_end_matches(|c| !is_space(c)).len();
    let end = text[edit.range.end..].find(is_space).map_or(text.len(), |i| edit.range.end + i);
    let new = [&text[start..edit.range.start], &edit.word, &text[edit.range.end..end]].concat();
    let at = vowel.word.range.start;
    // From the whole text: cut at a space, a name can look like it starts a sentence.
    let remove = removes(&stressed(vowel.word).marks, vowel.letter);
    let meant = words.iter().filter(|word| (start..end).contains(&word.range.start)).map(|word| {
        let (letters, mut places) = reading(word);
        if word.range.start == at {
            let target = word.letters[..vowel.letter].iter().filter(|letter| letter.c != '\'').count();
            if remove {
                places.retain(|&place| place != target);
            } else {
                places = vec![target];
            }
        }
        (letters, places)
    });
    let moved = |at| edit.map(at) - start;
    let stretches = piece.within(&(start..end)).0.into_iter();
    let stretches = stretches.map(|Stretch { at, apart }| Stretch { at: moved(at.start)..moved(at.end), apart });
    meant.eq(piece_words(&new, &Piece(stretches.collect())).iter().map(reading))
}

/// The Stress action on a vowel: takes its mark away, or moves the word's stress to it.
fn action(text: &str, vowel: &Vowel) -> Edit {
    let word = vowel.word;
    let Stresses { marks, hidden } = stressed(word);
    let capital = hidden.or_else(|| marks.iter().find(|mark| mark.kind == Kind::Capital).map(|mark| mark.letter));
    let remove = removes(&marks, vowel.letter);
    let mut changes = if remove { pluses_and_acutes(text, word, Some(vowel.letter)) } else { moved_to(text, vowel) };
    // While another mark remains the capital stays hidden, so removing a mark leaves its case alone.
    if let Some(letter) = capital
        && !(remove && marks.iter().any(|mark| mark.letter != vowel.letter))
    {
        let at = word.letters[letter].at.clone();
        // Character by character: a capital stored decomposed comes with its combining marks.
        changes.extend(
            text[at.clone()]
                .char_indices()
                .filter(|(_, c)| c.is_uppercase())
                .map(|(i, c)| (at.start + i..at.start + i + c.len_utf8(), c.to_lowercase().collect())),
        );
    }
    replaced(text, word.range.clone(), changes)
}

/// The changes that take every mark out of the vowel's word and put an accent on the vowel.
fn moved_to(text: &str, vowel: &Vowel) -> Vec<(Range<usize>, String)> {
    let accent = vowel.at().end;
    let mut changes = vec![(accent..accent, ACUTE.to_string())];
    // The grave on the vowel goes. U+E000, which the engine does not read, can stand before it.
    changes.extend(
        text[accent..vowel.word.range.end]
            .char_indices()
            .take_while(|(_, c)| UNREAD.contains(c))
            .filter(|&(_, c)| c != HELD)
            .map(|(i, c)| (accent + i..accent + i + c.len_utf8(), String::new())),
    );
    changes.extend(pluses_and_acutes(text, vowel.word, None));
    changes
}

/// The changes that take the `+` marks and the acutes out of a word, or only those of one letter.
fn pluses_and_acutes(text: &str, word: &Word, only: Option<usize>) -> Vec<(Range<usize>, String)> {
    let read = &word.read;
    let mut changes = Vec::new();
    let goes = |letter| only.is_none_or(|only| only == letter);
    // The letters passed, and whether a vowel whose acute goes is followed by nothing but apostrophes that go too.
    let (mut letters, mut acuted) = (0, false);
    for (i, ch) in read.iter().enumerate().take(word.run.end).skip(word.run.start) {
        match ch.c {
            // A stored NUL is read as a `+` too, and is no mark.
            PLUS if &text[ch.at.clone()] == "+" => {
                if read.get(i + 1).is_some_and(|next| is_vowel(next.c)) && goes(letters) {
                    changes.push((ch.at.clone(), String::new()));
                }
            }
            PLUS => {}
            // One before the first letter sits on a sign outside the word.
            ACUTE => {
                // Behind a dropped apostrophe it would end up on that vowel.
                if letters > 0 && (acuted || goes(letters - 1)) {
                    changes.push((ch.at.clone(), ch.without_acute().to_owned()));
                    acuted |= is_vowel(word.letters[letters - 1].c);
                }
            }
            // A `´` behind an acute is read as an apostrophe, and would be read as the stress once that acute goes.
            '\'' if acuted && &text[ch.at.clone()] != "'" => {
                changes.push((ch.at.clone(), String::new()));
                letters += 1;
            }
            _ => (letters, acuted) = (letters + 1, false),
        }
    }
    changes
}

/// The word of the stored text with these changes made.
fn replaced(text: &str, range: Range<usize>, mut changes: Vec<(Range<usize>, String)>) -> Edit {
    changes.sort_by_key(|(old, _)| (old.start, old.end));
    let mut word = String::new();
    let mut from = range.start;
    for (old, new) in &changes {
        word.push_str(&text[from..old.start]);
        word.push_str(new);
        from = old.end;
    }
    word.push_str(&text[from..range.end]);
    Edit { range, word, changes: changes.into_iter().map(|(old, new)| (old, new.len())).collect() }
}

/// Whether the engine would read a stress from an acute after the vowel.
fn takes_acute(text: &str, word: &Word, letter: usize) -> bool {
    // NFC moves a mark of a lower class ahead of the acute; U+0F73 has class 0 but decomposes into two such marks.
    let acute = combining_class(ACUTE);
    let decomposed = text[word.letters[letter].at.start..].chars().flat_map(|c| {
        let mut parts = Vec::new();
        decompose_canonical(c, |part| parts.push(part));
        parts
    });
    let marks = decomposed.skip(1).map(combining_class);
    !lone_capital(&word.letters) && marks.take_while(|&class| class != 0).all(|class| class >= acute)
}

/// Whether the word is one capital letter: the engine shows a mark by lowering the word's case, which has no room.
fn lone_capital(letters: &[Char]) -> bool {
    let all_caps = letters.iter().any(|l| l.c.is_uppercase()) && !letters.iter().any(|l| l.c.is_lowercase());
    all_caps && letters.iter().filter(|l| l.c.is_alphabetic()).count() == 1
}

/// The bytes of a vowel together with the `+` before it and the marks after it.
fn with_marks(text: &str, word: &Word, marks: &[Mark], letter: usize) -> Range<usize> {
    let at = &word.letters[letter].at;
    // Marks come letter by letter, a letter's own in byte order: searched, as a word can hold thousands.
    let own = &marks[marks.partition_point(|mark| mark.letter < letter)..];
    let own = &own[..own.partition_point(|mark| mark.letter == letter)];
    let start = own.first().filter(|mark| mark.kind == Kind::Plus).map_or(at.start, |plus| plus.at.start);
    let mut end = at.end;
    while let Some(c) = text[end..].chars().next()
        && (UNREAD.contains(&c) || own.binary_search_by_key(&end, |mark| mark.at.start).is_ok())
    {
        end += c.len_utf8();
    }
    // As in the word, a held sign belongs only with a mark beyond it.
    start..at.end + text[at.end..end].trim_end_matches(HELD).len()
}

fn is_vowel(c: char) -> bool {
    "аеєиіїоуюяыэёАЕЄИІЇОУЮЯЫЭЁ".contains(c)
}

fn is_cyrillic(c: char) -> bool {
    matches!(c, 'а'..='я' | 'А'..='Я' | 'ё' | 'і' | 'ї' | 'є' | 'ґ' | 'ў' | 'Ё' | 'І' | 'Ї' | 'Є' | 'Ґ' | 'Ў')
}

fn is_apostrophe(c: char) -> bool {
    matches!(c, '\'' | '’' | 'ʼ')
}

fn in_word(c: char) -> bool {
    is_cyrillic(c) || is_apostrophe(c) || matches!(c, PLUS | ACUTE)
}

#[cfg(test)]
mod tests {
    use unicode_normalization::UnicodeNormalization;

    use super::*;

    fn words_for(used: &[&str], text: &str) -> Vec<Word> {
        pieces::all(text, used).iter().flat_map(|piece| piece_words(text, piece)).collect()
    }

    /// Those of a text without speech marks.
    fn words(text: &str) -> Vec<Word> {
        words_for(&[], text)
    }

    /// In a text without speech marks.
    fn target(text: &str, selection: Range<usize>) -> Option<Edit> {
        super::target(text, selection, &[])
    }

    fn words_around(text: &str, selection: &Range<usize>) -> Vec<Word> {
        pieces::around(text, selection, &[]).map_or_else(Vec::new, |piece| piece_words(text, &piece))
    }

    /// Each word as its stored text and its letters.
    fn split(text: &str) -> Vec<(&str, String)> {
        words(text).iter().map(|w| (&text[w.range.clone()], w.letters.iter().map(|l| l.c).collect())).collect()
    }

    fn stored(text: &str) -> Vec<&str> {
        split(text).into_iter().map(|(stored, _)| stored).collect()
    }

    #[test]
    fn the_stress_languages_read_marks() {
        for lang in ["uk", "ru", "be"] {
            assert!(applies(lang), "{lang}");
        }
    }

    #[test]
    fn other_languages_read_no_marks() {
        for lang in ["en", "pl", "bg", ""] {
            assert!(!applies(lang), "{lang:?}");
        }
    }

    #[test]
    fn the_stress_shortcut_is_named_with_ctrl_off_macos() {
        assert_eq!(stress_keys(Platform::Other), "Ctrl+'");
    }

    #[test]
    fn the_stress_shortcut_is_named_with_cmd_on_macos() {
        assert_eq!(stress_keys(Platform::MacOs), "Cmd+'");
    }

    #[test]
    fn a_word_comes_with_its_byte_range() {
        let ranges: Vec<_> = words("Моя мука.").into_iter().map(|w| w.range).collect();
        assert_eq!(ranges, [0..6, 7..15]);
    }

    #[test]
    fn a_mark_is_part_of_its_word() {
        for word in ["м+ука", "+он", "му\u{301}ка", "співако´м", "п\u{300}ятка\u{300}"] {
            assert_eq!(stored(word), [word], "{word}");
        }
    }

    #[test]
    fn an_apostrophe_is_part_of_its_word() {
        for word in ["м'+ясо", "п’+є", "пʼять"] {
            assert_eq!(stored(word), [word], "{word}");
        }
    }

    #[test]
    fn anything_else_ends_a_word() {
        assert_eq!(stored("пла\u{300}щ\u{2011}пала\u{301}тка"), ["пла\u{300}щ", "пала\u{301}тка"]);
        assert_eq!(stored("2угол, 2+угол, a+угол"), ["угол", "угол", "угол"]);
        assert_eq!(stored("му+ка м++ука"), ["му", "ка", "м", "ука"]);
    }

    #[test]
    fn a_grave_that_nfc_joins_to_a_letter_ends_a_word() {
        assert_eq!(stored("пе\u{300}р+ед"), ["п", "р+ед"]);
    }

    #[test]
    fn a_grave_stays_with_its_word_however_it_is_stored() {
        for word in ["а\u{340}", "а\u{e000}\u{300}", "а\u{300}\u{e000}\u{340}", "\u{340}а", "\u{300}\u{e000}а"] {
            assert_eq!(stored(word), [word], "{word:?}");
        }
    }

    #[test]
    fn a_held_sign_with_no_grave_beyond_it_is_outside_the_word() {
        assert_eq!(stored("\u{e000}а\u{e000} \u{e000}б\u{300}\u{e000}"), ["а", "б\u{300}"]);
    }

    #[test]
    fn a_grave_that_nfc_joined_to_a_letter_stays_outside_the_next_word() {
        assert_eq!(stored("пе\u{340}р"), ["п", "р"]);
    }

    #[test]
    fn a_grave_that_two_words_reach_goes_to_the_first() {
        // NFC joins the diaeresis across the dot below, which ends the word.
        for grave in ['\u{300}', '\u{340}'] {
            let first = format!("е\u{323}\u{308}{grave}");
            assert_eq!(stored(&format!("{first}е")), [first.as_str(), "е"], "{grave:?}");
        }
    }

    #[test]
    fn a_private_use_held_sign_in_the_text_is_not_read() {
        assert_eq!(split("он\u{e000}+а"), [("он\u{e000}+а", "она".to_owned())]);
        assert_eq!(vowels("2\u{e000}+угол"), [Vec::<usize>::new()]);
    }

    #[test]
    fn a_held_sign_keeps_nfc_from_joining_across_it() {
        assert_eq!(split("е\u{e000}\u{308}"), [("е", "е".to_owned())]);
    }

    #[test]
    fn marks_are_not_letters() {
        assert_eq!(split("з+а\u{300}мо\u{301}к"), [("з+а\u{300}мо\u{301}к", "замок".to_owned())]);
        assert_eq!(split("+ \u{301} \u{300}"), []);
    }

    #[test]
    fn a_spacing_acute_that_follows_no_vowel_is_an_apostrophe() {
        assert_eq!(split("п´+ять"), [("п´+ять", "п'ять".to_owned())]);
    }

    /// Each letter of the only word with its stored text.
    fn letters(text: &str) -> Vec<(char, &str)> {
        let words = words(text);
        assert_eq!(words.len(), 1);
        words[0].letters.iter().map(|l| (l.c, &text[l.at.clone()])).collect()
    }

    #[test]
    fn a_composed_letter_covers_the_characters_it_absorbed() {
        let text = "е\u{308}\u{301}";
        assert_eq!(letters(text), [('ё', "е\u{308}")]);
        assert_eq!(marks(text), [(Kind::Acute, 0, "\u{301}")]);
    }

    /// The stored text with every mark of its words taken out.
    fn unmarked(text: &str) -> String {
        let marks: Vec<Mark> = words(text).iter().flat_map(|w| stressed(w).marks).collect();
        let mut out = text.to_owned();
        for mark in marks.iter().rev() {
            out.replace_range(mark.at.clone(), mark.rest);
        }
        out
    }

    #[test]
    fn a_mark_that_goes_leaves_the_rest_of_its_stored_character() {
        for (text, left) in [("е\u{344}лка", "е\u{308}лка"), ("Укра+і\u{344}", "Укра+і\u{308}")] {
            let left = left.replace('+', "");
            assert_eq!(unmarked(text), left, "{text:?}");
        }
    }

    #[test]
    fn a_stored_character_read_in_two_words_belongs_to_the_first() {
        assert_eq!(stored("е\u{344}\u{323}а"), ["е\u{344}", "а"]);
    }

    #[test]
    fn a_stored_character_that_also_ends_a_word_is_outside_the_next() {
        assert_eq!(stored("я\u{344}мука"), ["я", "мука"]);
        assert_eq!(stored("á\u{323}а"), ["а"]);
    }

    #[test]
    fn no_two_words_share_stored_bytes() {
        let signs = [
            'е', 'я', 'ѓ', 'á', '+', ' ', '[', '\u{301}', '\u{300}', '\u{308}', '\u{323}', '\u{340}', '\u{344}',
            '\u{345}', '\u{e000}',
        ];
        let mut texts = vec![String::new()];
        for _ in 0..4 {
            texts = texts.iter().flat_map(|text| signs.map(|sign| format!("{text}{sign}"))).collect();
            for text in &texts {
                let ranges: Vec<_> = words(text).into_iter().map(|w| w.range).collect();
                assert!(ranges.iter().all(|r| text.get(r.clone()).is_some()), "{text:?} {ranges:?}");
                assert!(ranges.windows(2).all(|pair| pair[0].end <= pair[1].start), "{text:?} {ranges:?}");
            }
        }
    }

    #[test]
    fn a_letter_before_a_kelvin_sign_keeps_its_own_bytes() {
        assert_eq!(letters("он+а\u{212a}."), [('о', "о"), ('н', "н"), ('а', "а")]);
    }

    #[test]
    fn segment_by_segment_is_nfc_of_the_whole_text() {
        for text in [
            "а\u{301}\u{323}",
            "е\u{323}\u{308}",
            "е\u{301}\u{308}",
            "\u{1100}\u{1161}\u{11a8}",
            "\u{ac00}\u{11a8}",
            "A\u{212a}\u{212b}\u{301}",
            "a\u{344}\u{f71}\u{f73}",
            "\u{958}\u{340}\u{374}",
        ] {
            let read: String = nfc(text).iter().map(|ch| ch.c).collect();
            assert_eq!(read, text.nfc().collect::<String>(), "{text:?}");
        }
    }

    fn vowels(text: &str) -> Vec<Vec<usize>> {
        words(text).iter().map(|w| stressed(w).vowels()).collect()
    }

    /// Each mark of the only word: its kind, its letter and the stored text it is.
    fn marks(text: &str) -> Vec<(Kind, usize, &str)> {
        let words = words(text);
        assert_eq!(words.len(), 1);
        stressed(&words[0]).marks.into_iter().map(|m| (m.kind, m.letter, &text[m.at])).collect()
    }

    #[test]
    fn a_plus_stresses_the_vowel_after_it() {
        assert_eq!(marks("м+ука"), [(Kind::Plus, 1, "+")]);
        assert_eq!(marks("+о"), [(Kind::Plus, 0, "+")]);
        assert_eq!(marks("2уг+ол"), [(Kind::Plus, 2, "+")]);
        assert_eq!(marks("з+ам+ок"), [(Kind::Plus, 1, "+"), (Kind::Plus, 3, "+")]);
        assert_eq!(marks("м+у\u{300}ка"), [(Kind::Plus, 1, "+")]);
    }

    #[test]
    fn a_nul_in_the_text_stresses_nothing_but_a_vowel_after_it() {
        for text in ["му\0ка", "мука\0"] {
            assert_eq!(marks(text), [], "{text:?}");
        }
    }

    #[test]
    fn an_acute_stresses_the_vowel_before_it() {
        assert_eq!(marks("му\u{301}ка"), [(Kind::Acute, 1, "\u{301}")]);
        assert_eq!(marks("співако´м"), [(Kind::Acute, 6, "´")]);
        assert_eq!(marks("співакоˊм"), [(Kind::Acute, 6, "ˊ")]);
        assert_eq!(marks("му\u{300}\u{301}ка"), [(Kind::Acute, 1, "\u{301}")]);
    }

    #[test]
    fn an_acute_after_a_consonant_is_no_stress() {
        assert_eq!(marks("м\u{301}ука"), []);
    }

    #[test]
    fn marks_that_nfc_reorders_leave_each_word_its_own_letters() {
        // NFC puts the dot below before the first acute, where it ends the word.
        assert_eq!(vowels("а\u{301}\u{323}о\u{301}"), [vec![], vec![0]]);
    }

    #[test]
    fn two_marks_on_one_vowel_are_one_stress() {
        assert_eq!(marks("м+у\u{301}ка"), [(Kind::Plus, 1, "+"), (Kind::Acute, 1, "\u{301}")]);
        assert_eq!(vowels("м+у\u{301}ка"), [[1]]);
    }

    #[test]
    fn the_only_letter_of_a_capital_word_takes_no_stress() {
        assert_eq!(marks("+О"), []);
        assert_eq!(marks("О\u{301}"), []);
    }

    #[test]
    fn a_capital_vowel_inside_a_word_is_a_stress() {
        assert_eq!(marks("замОк"), [(Kind::Capital, 3, "О")]);
    }

    #[test]
    fn a_capital_that_does_not_single_out_a_vowel_is_no_stress() {
        for word in ["зАмОк", "заМок", "ЗАМОК", "Омут"] {
            assert_eq!(marks(word), [], "{word}");
        }
    }

    #[test]
    fn a_written_mark_wins_over_a_capital() {
        assert_eq!(marks("зАм+ок"), [(Kind::Plus, 3, "+")]);
        assert_eq!(marks("зАмо\u{301}к"), [(Kind::Acute, 3, "\u{301}")]);
    }

    #[test]
    fn an_all_caps_word_reads_a_written_mark() {
        assert_eq!(marks("ЗАМ+ОК"), [(Kind::Plus, 3, "+")]);
        assert_eq!(marks("ЗАМО\u{301}К"), [(Kind::Acute, 3, "\u{301}")]);
    }

    #[test]
    fn a_grave_is_no_stress() {
        assert_eq!(marks("за\u{300}мок"), []);
    }

    #[test]
    fn an_apostrophe_does_not_count_as_the_first_letter() {
        assert_eq!(marks("'Омут"), []);
    }

    #[test]
    fn a_plus_after_an_apostrophe_is_a_stress() {
        for word in ["м'+ясо", "м’+ясо", "мʼ+ясо"] {
            assert_eq!(marks(word), [(Kind::Plus, 2, "+")], "{word}");
        }
    }

    #[test]
    fn each_side_of_a_non_breaking_hyphen_has_its_own_stress() {
        assert_eq!(vowels("з+амок\u{2011}пала\u{301}тка"), [[1], [3]]);
    }

    #[test]
    fn a_name_in_mid_sentence_keeps_its_capital() {
        for text in ["від МінОборони", "Іван, МінОборони", "2 МінОборони", "_ МінОборони", "ʼ МінОборони"]
        {
            assert_eq!(vowels(text).last(), Some(&Vec::new()), "{text}");
        }
    }

    #[test]
    fn a_capital_name_at_a_sentence_start_is_a_stress() {
        for before in ["", "Так. ", "Так! ", "Так? ", "Так… ", "Так: ", "Так\n", "«", "— ", "ˊ "]
        {
            let text = format!("{before}МінОборони");
            assert_eq!(vowels(&text).last(), Some(&vec![3]), "{text:?}");
        }
    }

    #[test]
    fn a_sentence_start_is_looked_for_20_characters_back() {
        for (before, stressed) in [("", 20), (".", 19)] {
            let near = format!("{before}{}МінОборони", "—".repeat(stressed));
            let far = format!("{before}{}МінОборони", "—".repeat(stressed + 1));
            assert_eq!(vowels(&near), [[3]], "{near}");
            assert_eq!(vowels(&far), [Vec::<usize>::new()], "{far}");
        }
    }

    #[test]
    fn outer_spaces_are_left_out_of_the_look_back() {
        let text = format!("{}МінОборони ", " \t\u{a0}".repeat(7));
        assert_eq!(vowels(&text), [[3]]);
        assert_eq!(stored(&text), ["МінОборони"]);
    }

    #[test]
    fn outer_separators_that_python_strips_are_left_out() {
        for separator in ['\u{1c}', '\u{1d}', '\u{1e}', '\u{1f}'] {
            let text = format!("{}МінОборони", String::from(separator).repeat(21));
            assert_eq!(vowels(&text), [[3]], "{separator:?}");
        }
    }

    #[test]
    fn a_phoneme_group_counts_as_one_sign() {
        // U+212A is the Kelvin sign, a `K` only after NFC.
        for group in ["[EY1]", "[B EY1 S]", "[HH AH0 L OW1]", "[B  EY1\tS]", "[\u{212a} EY1]", "[EY1] [OW2]"] {
            assert_eq!(vowels(&format!("{group} МінОборони")), [[3]], "{group}");
        }
    }

    #[test]
    fn a_separator_that_python_reads_as_space_parts_phonemes() {
        for separator in ['\u{1c}', '\u{1d}', '\u{1e}', '\u{1f}'] {
            let text = format!("[B{separator}EY1] МінОборони");
            assert_eq!(vowels(&text), [[3]], "{separator:?}");
        }
    }

    #[test]
    fn brackets_that_hold_no_phoneme_group_count_as_their_signs() {
        for text in ["[S T]", "[BEY1]", "[ EY1]", "[EY1 ]", "[EY3]", "[BBBB EY1]", "[ey1]", "[EY1,S]", "[EY1"] {
            assert_eq!(vowels(&format!("{text} МінОборони")), [Vec::<usize>::new()], "{text}");
        }
    }

    /// A first sentence, then a name that is stressed only if the engine starts a piece at the `ˊ`.
    fn before_a_name(first: usize, end: &str) -> String {
        format!("{}{end}ˊ{} МінОборони.", "м".repeat(first), " —".repeat(9))
    }

    /// The stressed vowels of the name `before_a_name` puts last.
    fn name_vowels(text: &str) -> Vec<usize> {
        vowels(text).pop().unwrap()
    }

    #[test]
    fn a_text_over_2000_characters_is_cut_between_sentences() {
        assert_eq!(name_vowels(&before_a_name(1968, ". ")), [3]);
    }

    #[test]
    fn a_text_of_2000_characters_is_read_whole() {
        assert_eq!(name_vowels(&before_a_name(1967, ". ")), Vec::<usize>::new());
    }

    #[test]
    fn a_piece_is_cut_after_a_sentence_end_before_a_space() {
        for end in [". ", "! ", "? ", "… ", ".\n", ".\u{1c}"] {
            assert_eq!(name_vowels(&before_a_name(2000, end)), [3], "{end:?}");
        }
    }

    #[test]
    fn a_piece_is_not_cut_inside_a_sentence() {
        for end in [": ", "; ", ".", " "] {
            assert_eq!(name_vowels(&before_a_name(2000, end)), Vec::<usize>::new(), "{end:?}");
        }
    }

    #[test]
    fn a_piece_is_not_cut_before_a_sign() {
        let text = format!("{}. {} МінОборони", "м".repeat(2000), "—".repeat(19));
        assert_eq!(name_vowels(&text), Vec::<usize>::new());
    }

    #[test]
    fn a_piece_takes_every_sentence_that_fits() {
        let after_a_long_sentence = before_a_name(1, ". ");
        for text in [
            format!("{after_a_long_sentence} {}.", "м".repeat(2000)),
            format!("{}. {after_a_long_sentence}", "м".repeat(2000)),
        ] {
            let words = words(&text);
            let name = words.iter().find(|w| w.letters.len() == 10).unwrap();
            assert_eq!(stressed(name).vowels(), Vec::<usize>::new());
        }
    }

    #[test]
    fn outer_spaces_do_not_count_toward_a_piece() {
        let text = format!("{}{}", " ".repeat(100), before_a_name(1967, ". "));
        assert_eq!(name_vowels(&text), Vec::<usize>::new());
    }

    #[test]
    fn a_word_in_a_later_piece_keeps_its_stored_bytes() {
        let text = format!("  {}. м+ука.", "м".repeat(2000));
        let words = words(&text);
        let word = words.last().unwrap();
        assert_eq!(&text[word.range.clone()], "м+ука");
        assert_eq!(&text[stressed(word).marks[0].at.clone()], "+");
    }

    #[test]
    fn a_circled_letter_does_not_hold_a_plus_back() {
        assert_eq!(vowels("ⓐ+он"), [[0]]);
    }

    #[test]
    fn a_circled_letter_is_passed_over_in_the_look_back() {
        assert_eq!(vowels("ⓐ МінОборони"), [[3]]);
    }

    #[test]
    fn a_superscript_digit_starts_a_piece() {
        let text = format!("{}. ². ˊ{}МінОборони.", "м".repeat(2000), "—".repeat(19));
        assert_eq!(name_vowels(&text), Vec::<usize>::new());
    }

    #[test]
    fn a_decimal_digit_starts_no_piece() {
        let text = format!("x{}. ٣. ˊ{}МінОборони.", " ".repeat(1996), "—".repeat(19));
        assert_eq!(name_vowels(&text), [3]);
    }

    /// What the engine's tests digest of Python's characters.
    #[derive(serde::Deserialize)]
    struct Engine {
        fnv1a: String,
        nfc_fnv1a: String,
    }

    fn engine() -> Engine {
        serde_json::from_str(include_str!("../../../../engine/tests/stress_classes.json")).unwrap()
    }

    /// 64-bit FNV-1a over the bytes of each code point.
    fn fnv1a<B: AsRef<[u8]>>(per_character: impl Fn(char) -> B) -> String {
        let digest = ('\0'..=char::MAX).fold(0xcbf2_9ce4_8422_2325_u64, |digest, c| {
            per_character(c)
                .as_ref()
                .iter()
                .fold(digest, |digest, &byte| (digest ^ u64::from(byte)).wrapping_mul(0x100_0000_01b3))
        });
        format!("{digest:016x}")
    }

    #[test]
    fn every_code_point_is_classed_as_python_classes_it() {
        let flags = |c| [u8::from(is_word(c)) | u8::from(is_letter(c)) << 1 | u8::from(is_space(c)) << 2];
        assert_eq!(fnv1a(flags), engine().fnv1a);
    }

    #[test]
    fn every_code_point_is_normalized_as_python_normalizes_it() {
        let normalized = |c: char| {
            let mut nfd = String::new();
            decompose_canonical(c, |part| nfd.push(part));
            let composed: String = nfc(&c.to_string()).iter().map(|ch| ch.c).collect();
            format!("{} {nfd} {composed}\n", combining_class(c))
        };
        assert_eq!(fnv1a(normalized), engine().nfc_fnv1a);
    }

    /// Far above one pass over the text in a debug build, far below a pass per word or per phoneme group.
    fn in_linear_time(read: impl FnOnce()) {
        let started = std::time::Instant::now();
        read();
        let took = started.elapsed();
        assert!(took.as_secs() < 10, "{took:?}");
    }

    #[test]
    fn reading_every_word_prepares_the_text_once() {
        let text = "я ".repeat(4_000);
        in_linear_time(|| {
            for word in words(&text) {
                stressed(&word);
            }
        });
    }

    #[test]
    fn many_phoneme_groups_are_held_in_one_pass() {
        let text = format!("{} м+ука", "[EY1]".repeat(80_000));
        in_linear_time(|| assert_eq!(vowels(&text), [[1]]));
    }

    fn hidden(text: &str) -> Option<usize> {
        stressed(words(text).last().unwrap()).hidden
    }

    #[test]
    fn a_capital_that_a_written_mark_overrides_is_hidden() {
        assert_eq!(hidden("зАм+ок"), Some(1));
        assert_eq!(hidden("зАмо\u{301}к"), Some(1));
        assert_eq!(hidden("замО\u{301}к"), Some(3));
        assert_eq!(hidden("МінОборон+и"), Some(3));
        assert_eq!(vowels("зАм+ок"), [[3]]);
    }

    #[test]
    fn a_capital_that_would_be_no_stress_is_not_hidden() {
        for text in ["від МінОборон+и", "ЗАМ+ОК", "зАмО+к", "замОк", "м+ука"] {
            assert_eq!(hidden(text), None, "{text}");
        }
    }

    /// A text whose `|` is the caret, or two of them the ends of a selection.
    fn parse(marked: &str) -> (String, Range<usize>) {
        let start = marked.find('|').unwrap();
        let end = marked.rfind('|').unwrap();
        (marked.replace('|', ""), start..end.saturating_sub(1).max(start))
    }

    /// The text with the target vowel in braces.
    fn aimed(marked: &str) -> Option<String> {
        let (mut text, selection) = parse(marked);
        target(&text, selection.clone())?;
        let at = pointed(&text, &words_around(&text, &selection), selection)?.at();
        text.insert(at.end, '}');
        text.insert(at.start, '{');
        Some(text)
    }

    #[test]
    fn the_vowel_after_the_caret_is_the_target() {
        assert_eq!(aimed("м|ука").as_deref(), Some("м{у}ка"));
    }

    #[test]
    fn without_a_vowel_after_the_caret_the_one_before_it_is_the_target() {
        assert_eq!(aimed("мука|").as_deref(), Some("мук{а}"));
        assert_eq!(aimed("му|ка").as_deref(), Some("м{у}ка"));
    }

    #[test]
    fn a_plus_that_marks_a_vowel_is_part_of_it() {
        for text in ["м|+ука", "м+|ука"] {
            assert_eq!(aimed(text).as_deref(), Some("м+{у}ка"), "{text}");
        }
    }

    #[test]
    fn the_marks_after_a_vowel_are_part_of_it() {
        for marks in ["\u{301}", "\u{300}", "\u{340}\u{301}", "´", "ˊ", "\u{341}"] {
            let after = format!("му{marks}|ка");
            assert_eq!(aimed(&after), Some(format!("м{{у}}{marks}ка")), "{after:?}");
        }
    }

    #[test]
    fn a_caret_between_a_vowel_and_its_marks_is_on_that_vowel() {
        assert_eq!(aimed("о|\u{301}о").as_deref(), Some("{о}\u{301}о"));
    }

    #[test]
    fn a_held_sign_with_no_mark_beyond_it_is_no_part_of_the_vowel() {
        for text in ["а\u{e000}|.", "|а\u{e000}|.", "а\u{300}\u{e000}|.", "а\u{301}\u{e000}|"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_held_sign_before_a_mark_is_part_of_the_vowel() {
        for marks in ["\u{e000}\u{301}", "\u{e000}\u{300}", "\u{e000}\u{340}\u{e000}\u{301}"] {
            let after = format!("а{marks}|.");
            assert_eq!(aimed(&after), Some(format!("{{а}}{marks}.")), "{after:?}");
        }
    }

    #[test]
    fn a_selection_of_one_vowel_is_the_target() {
        for (text, aim) in [
            ("м|у|ка", "м{у}ка"),
            ("м|у\u{301}|ка", "м{у}\u{301}ка"),
            ("м|у|\u{301}ка", "м{у}\u{301}ка"),
            ("м|+у|ка", "м+{у}ка"),
            ("м+|у|ка", "м+{у}ка"),
        ] {
            assert_eq!(aimed(text).as_deref(), Some(aim), "{text:?}");
        }
    }

    #[test]
    fn any_other_selection_gives_no_target() {
        for text in ["|му|ка", "м|ук|а", "|м|ука", "м|+|ука", "му|\u{301}|ка", "м|ука|", "|о о|"]
        {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_after_a_digit_can_be_the_target() {
        assert_eq!(aimed("2|угол").as_deref(), Some("2{у}гол"));
        assert_eq!(aimed("2уг|ол").as_deref(), Some("2уг{о}л"));
    }

    #[test]
    fn the_only_letter_of_a_capital_word_is_no_target() {
        for text in ["|О", "О|", "+|О", "|О|", "'|О"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_under_a_mark_that_nfc_puts_before_an_acute_is_no_target() {
        // A dot below, then one that NFC reads across to join a diaeresis.
        for text in ["|а\u{323}", "|а\u{301}\u{323}", "|е\u{323}\u{308}"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_under_a_mark_that_decomposes_to_a_lower_class_is_no_target() {
        // Tibetan vowel signs of class 0, each two marks of lower classes to NFC.
        for text in ["м|у\u{f73}ка", "м|у\u{f75}ка", "м|у\u{f81}ка", "м|у\u{301}\u{f73}ка"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_sign_newer_than_the_engines_unicode_does_not_keep_an_acute_off_its_vowel() {
        assert_eq!(aimed("|а\u{1add}").as_deref(), Some("{а}\u{1add}"));
    }

    #[test]
    fn a_vowel_takes_an_acute_only_where_nfc_leaves_it_after_the_vowel() {
        let word = words("у").remove(0);
        let mut wrong = Vec::new();
        for sign in '\0'..=char::MAX {
            // The dot below shows whether the sign stops NFC from moving a later mark ahead of the acute.
            for tail in ["", "\u{323}"] {
                let text = format!("у{sign}{tail}");
                // NFC can join the sign to the letter, which is then no vowel.
                if text.nfc().next() != Some('у') {
                    continue;
                }
                let accented = format!("у\u{301}{sign}{tail}");
                // The engine leaves a sign it does not know where it is, unlike the newer tables used here.
                let read = is_newer(sign) || accented.nfc().take(2).eq(['у', '\u{301}']);
                if takes_acute(&text, &word, 0) != read {
                    wrong.push(text.escape_unicode().to_string());
                }
            }
        }
        assert!(wrong.is_empty(), "{} texts, the first {:?}", wrong.len(), &wrong[..wrong.len().min(10)]);
    }

    #[test]
    fn a_vowel_beside_a_speech_mark_can_be_the_target() {
        for marked in ["м|ука[slow]він", "він[slow]м|ука", "він[sad]м|ука", "він[laugh]м|ука"]
        {
            let (text, selection) = parse(marked);
            let edit = super::target(&text, selection, &["laugh", "slow"]);
            assert_eq!(edit.map(|edit| edit.word).as_deref(), Some("му\u{301}ка"), "{marked}");
        }
    }

    #[test]
    fn a_selection_across_a_speech_mark_gives_no_target() {
        for marked in ["мук|а[slow]|він", "мук|а [slow]| він", "мук|а[sad]|він"] {
            let (text, selection) = parse(marked);
            assert!(super::target(&text, selection, &["slow"]).is_none(), "{marked}");
        }
    }

    #[test]
    fn a_vowel_in_a_later_piece_can_be_the_target() {
        let first = format!("{}. ", "м".repeat(2000));
        assert_eq!(aimed(&format!("{first}м|ука")), Some(format!("{first}м{{у}}ка")));
        assert_eq!(aimed(&format!("{first}|он")), Some(format!("{first}{{о}}н")));
    }

    /// The button asks for the target on every redraw.
    #[test]
    fn finding_the_target_reads_only_the_piece_of_the_selection() {
        let text = "м+ука. ".repeat(20_000);
        in_linear_time(|| {
            for _ in 0..20 {
                assert!(target(&text, 0..0).is_none());
                assert!(target(&text, 2..2).is_some());
            }
        });
    }

    #[test]
    fn finding_the_target_among_many_speech_marks_takes_linear_time() {
        let texts = ["[slow] м+ука. ".repeat(20_000), "[slow] м+ука ".repeat(20_000), "[".repeat(1_000_000) + "]"];
        for text in texts {
            in_linear_time(|| {
                super::target(&text, 0..0, &["slow"]);
            });
        }
    }

    #[test]
    fn finding_the_target_in_a_word_of_many_marks_takes_linear_time() {
        // Many stressed vowels, then one vowel with many acutes.
        for text in ["а\u{301}".repeat(40_000), format!("а{}", "\u{301}".repeat(40_000))] {
            in_linear_time(|| {
                target(&text, text.len()..text.len());
            });
        }
    }

    #[test]
    fn the_plus_of_a_stressed_vowel_goes_with_its_acute() {
        assert_pressed(&[("м+|у\u{301}ка", "м|ука"), ("м|+у\u{301}ка", "м|ука")]);
    }

    #[test]
    fn a_stressed_capital_vowel_is_lowercased() {
        assert_pressed(&[("зам|Ок", "зам|ок"), ("Мина|Е\u{308}", "Мина|е\u{308}")]);
    }

    #[test]
    fn a_capital_that_the_removed_mark_hid_is_lowercased() {
        assert_pressed(&[
            ("з|а\u{301}мОк", "з|амок"),
            ("з|+а\u{301}мОк", "з|амок"),
            // The hidden capital can be the target's own.
            ("зам|О\u{301}к", "зам|ок"),
            ("Мина|Е\u{344}", "Мина|е\u{308}"),
        ]);
    }

    #[test]
    fn the_other_marks_of_the_word_stay() {
        assert_pressed(&[
            ("м|у\u{301}ка\u{301}", "м|ука\u{301}"),
            ("м+ук|а\u{301}", "м+ук|а"),
            ("м|у\u{301}к+а", "м|ук+а"),
            // An acute on a consonant is not the vowel's.
            ("м\u{301}|у\u{301}ка", "м\u{301}|ука"),
        ]);
    }

    #[test]
    fn a_hidden_capital_keeps_its_case_while_another_mark_remains() {
        assert_pressed(&[("з|а\u{301}мОк+а", "з|амОк+а"), ("зам|О\u{301}ка\u{301}", "зам|Ока\u{301}")]);
    }

    #[test]
    fn a_removed_stress_leaves_a_capital_that_is_no_mark() {
        assert_pressed(&[
            ("|А\u{301}О", "|АО"),
            ("ЗА|\u{301}МОК", "ЗА|МОК"),
            ("от МинОбор|о\u{301}на", "от МинОбор|она"),
        ]);
    }

    #[test]
    fn a_removed_stress_leaves_the_graves() {
        assert_pressed(&[
            ("м|у\u{300}\u{301}ка", "м|у\u{300}ка"),
            ("м|у\u{301}\u{340}ка", "м|у\u{340}ка"),
            ("а\u{300}к|а\u{301}", "а\u{300}к|а"),
        ]);
    }

    #[test]
    fn a_spacing_acute_behind_a_removed_stress_goes_too() {
        assert_pressed(&[("м|у\u{301}´ка", "м|ука"), ("м|у´ˊка", "м|ука"), ("м|у\u{301}\u{300}´ка", "м|у\u{300}ка")]);
    }

    #[test]
    fn a_removed_stress_leaves_an_apostrophe() {
        assert_pressed(&[("м|у\u{301}'ка", "м|у'ка"), ("м|у\u{301}’ка", "м|у’ка"), ("п´ят|а\u{301}", "п´ят|а")]);
    }

    #[test]
    fn a_removed_acute_that_shares_its_stored_character_leaves_the_diaeresis() {
        assert_pressed(&[("лк|е\u{344}", "лк|е\u{308}"), ("Укра+|і\u{344}", "Укра|і\u{308}")]);
    }

    #[test]
    fn every_caret_stays_between_its_letters_when_a_stress_is_removed() {
        // A `+` and an acute on the target `а`, which hide the capital `О` with its grave.
        let text = "да з+а\u{301}мО\u{300}к.";
        let edit = target(text, 9..9).unwrap();
        let mut new = text.to_owned();
        new.replace_range(edit.range.clone(), &edit.word);
        assert_eq!(new, "да замо\u{300}к.");
        let carets: Vec<(&str, &str)> = boundaries(text).map(|at| (&text[..at], &new[..edit.map(at)])).collect();
        assert_eq!(
            carets,
            [
                ("", ""),
                ("д", "д"),
                ("да", "да"),
                ("да ", "да "),
                ("да з", "да з"),
                ("да з+", "да з"),
                ("да з+а", "да за"),
                ("да з+а\u{301}", "да за"),
                ("да з+а\u{301}м", "да зам"),
                ("да з+а\u{301}мО", "да замо"),
                ("да з+а\u{301}мО\u{300}", "да замо\u{300}"),
                ("да з+а\u{301}мО\u{300}к", "да замо\u{300}к"),
                ("да з+а\u{301}мО\u{300}к.", "да замо\u{300}к."),
            ]
        );
    }

    #[test]
    fn a_selection_stays_on_its_vowel_when_its_stress_is_removed() {
        assert_pressed(&[
            ("м|у\u{301}|ка", "м|у|ка"),
            ("м|у|\u{301}ка", "м|у|ка"),
            ("м|+у\u{301}|ка", "м|у|ка"),
            ("м+|у|\u{301}ка", "м|у|ка"),
            ("зам|О|к", "зам|о|к"),
        ]);
    }

    #[test]
    fn a_spacing_acute_that_goes_still_counts_as_a_letter() {
        assert_pressed(&[("а´´о´´|у", "ао|у\u{301}"), ("а´´|о´´у", "а´´|оу")]);
    }

    #[test]
    fn a_vowel_whose_edit_would_turn_a_plus_into_a_mark_is_no_target() {
        // The `ˊ` keeps the `+` from being a mark: putting the accent on `у` or removing the one on `а` drops it.
        for text in ["м|уаˊ+о", "|аˊ+о"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_whose_edit_would_let_nfc_join_words_is_no_target() {
        // `Е` and a grave make `Ѐ`, then `е` and a diaeresis `ё`, once the mark between them goes.
        for text in ["Е+\u{300}|О", "|уе\u{301}\u{308}о\u{301}"] {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_whose_edit_would_let_nfc_change_a_letter_is_no_target() {
        // A breve that the acute keeps off `у`: without it they are `ў`.
        assert_eq!(aimed("|у\u{301}\u{306}"), None);
    }

    #[test]
    fn a_stored_nul_is_never_removed() {
        // The engine reads a NUL as a `+`, but it is no mark: it stays beside the accent put on its own vowel.
        assert_eq!(pressed("м\0|ука"), "м\0|у\u{301}ка");
    }

    #[test]
    fn a_vowel_that_a_stored_nul_leaves_no_single_stress_is_no_target() {
        assert_eq!(aimed("м\0ук|а"), None);
    }

    #[test]
    fn a_vowel_of_a_word_that_ends_in_a_nul_is_no_target() {
        for text in ["м|ука\0. далі", "м|ука\0", "з|амОк\0. далі", "м|ука\0\u{e000}\u{300} а"]
        {
            assert_eq!(aimed(text), None, "{text:?}");
        }
    }

    #[test]
    fn a_vowel_whose_edit_would_leave_a_nul_at_the_end_of_its_word_is_no_target() {
        // The acute keeps the NUL from ending the word.
        assert_eq!(aimed("мук|а\0\u{301}"), None);
    }

    #[test]
    fn a_stress_can_be_removed_from_a_word_that_ends_in_a_nul() {
        assert_pressed(&[("м|у\u{301}ка\0. далі", "м|ука\0. далі")]);
    }

    #[test]
    fn a_name_after_a_space_keeps_its_capital_vowel_as_a_target() {
        assert_eq!(aimed("от Мин|Обор").as_deref(), Some("от Мин{О}бор"));
    }

    /// The text and its `|` after the Stress action.
    fn pressed(marked: &str) -> String {
        let (mut text, selection) = parse(marked);
        let edit = target(&text, selection.clone()).unwrap();
        text.replace_range(edit.range.clone(), &edit.word);
        if !selection.is_empty() {
            text.insert(edit.map(selection.end), '|');
        }
        text.insert(edit.map(selection.start), '|');
        text
    }

    #[test]
    fn an_acute_is_put_after_the_vowel() {
        assert_eq!(pressed("м|ука"), "м|у\u{301}ка");
    }

    #[test]
    fn a_caret_after_the_vowel_ends_after_its_accent() {
        assert_eq!(pressed("му|ка"), "му\u{301}|ка");
    }

    #[test]
    fn a_selection_stays_on_its_letters() {
        assert_eq!(pressed("м|у|ка"), "м|у\u{301}|ка");
    }

    /// Each pair is a text with its caret, then the same after the Stress action.
    fn assert_pressed(cases: &[(&str, &str)]) {
        for (before, after) in cases {
            assert_eq!(pressed(before), *after, "{before:?}");
        }
    }

    #[test]
    fn every_other_plus_of_the_word_goes() {
        assert_pressed(&[("м+ук|а", "мук|а\u{301}"), ("з+амок|+а", "замок|а\u{301}"), ("м|ук+а", "м|у\u{301}ка")]);
    }

    #[test]
    fn every_other_acute_of_the_word_goes() {
        assert_pressed(&[
            ("му\u{301}к|а", "мук|а\u{301}"),
            ("сп|івако´м", "сп|і\u{301}ваком"),
            ("сп|івакоˊм", "сп|і\u{301}ваком"),
            ("м\u{301}ук|а", "мук|а\u{301}"),
            ("Ф|ено\u{301}ме\u{301}н", "Ф|е\u{301}номен"),
        ]);
    }

    #[test]
    fn a_spacing_acute_that_would_take_the_place_of_a_removed_acute_goes_too() {
        assert_pressed(&[("му\u{301}´к|а", "мук|а\u{301}"), ("му´ˊк|а", "мук|а\u{301}")]);
    }

    #[test]
    fn an_acute_behind_a_dropped_spacing_acute_goes_with_the_removed_stress() {
        assert_pressed(&[
            ("м|у\u{301}´\u{301}ка", "м|ука"),
            ("м|у´´\u{301}ка", "м|ука"),
            ("м|у\u{301}´\u{301}ˊ\u{301}ка", "м|ука"),
        ]);
    }

    #[test]
    fn a_spacing_acute_that_stays_an_apostrophe_is_left() {
        assert_pressed(&[("п´ят|а", "п´ят|а\u{301}"), ("м\u{301}´ук|а", "м´ук|а\u{301}")]);
    }

    #[test]
    fn an_acute_before_the_first_letter_is_left_on_its_sign() {
        assert_pressed(&[("q\u{301}м|у", "q\u{301}м|у\u{301}"), ("я\u{344}м|у", "я\u{344}м|у\u{301}")]);
    }

    #[test]
    fn an_acute_that_shares_its_stored_character_leaves_the_diaeresis() {
        assert_pressed(&[("е\u{344}лк|а", "е\u{308}лк|а\u{301}"), ("Укр|а+і\u{344}", "Укр|а\u{301}і\u{308}")]);
    }

    #[test]
    fn the_capital_mark_of_the_word_is_lowercased() {
        assert_pressed(&[
            ("з|амОк", "з|а\u{301}мок"),
            ("з|+амОк", "з|а\u{301}мок"),
            // The capital that a `+` hides can be the target's own.
            ("з+ам|Ок", "зам|о\u{301}к"),
            ("з|амО\u{301}к", "з|а\u{301}мок"),
            // A decomposed Ё, then one whose acute shares a stored character with its diaeresis.
            ("Мин|аЕ\u{308}", "Мин|а\u{301}е\u{308}"),
            ("Мин|аЕ\u{344}", "Мин|а\u{301}е\u{308}"),
        ]);
    }

    #[test]
    fn a_capital_that_is_no_mark_keeps_its_case() {
        assert_pressed(&[
            ("ЗАМ|ОК", "ЗАМ|О\u{301}К"),
            ("от МинОбор|она", "от МинОбор|о\u{301}на"),
            ("з|АмОк", "з|А\u{301}мОк"),
            ("м|ЕдЕ\u{344}", "м|Е\u{301}дЕ\u{308}"),
        ]);
    }

    #[test]
    fn the_grave_on_the_target_vowel_goes() {
        assert_pressed(&[
            ("м|у\u{300}ка", "м|у\u{301}ка"),
            ("м|у\u{340}ка", "м|у\u{301}ка"),
            ("мук|а\u{300}\u{340}", "мук|а\u{301}"),
            // The engine does not read U+E000, so a grave behind it is still on the vowel.
            ("м|у\u{e000}\u{300}ка", "м|у\u{301}\u{e000}ка"),
        ]);
    }

    #[test]
    fn a_grave_on_another_letter_stays() {
        assert_pressed(&[
            ("а\u{300}втомо\u{300}т|о", "а\u{300}втомо\u{300}т|о\u{301}"),
            ("м\u{340}|ука\u{300}", "м\u{340}|у\u{301}ка\u{300}"),
        ]);
    }

    #[test]
    fn every_caret_stays_between_its_letters_when_marks_go() {
        // A `+` and an acute on the first `а`, a capital and a grave on the target `О`.
        let text = "да з+а\u{301}мО\u{300}к.";
        let edit = target(text, 15..15).unwrap();
        let mut new = text.to_owned();
        new.replace_range(edit.range.clone(), &edit.word);
        assert_eq!(new, "да замо\u{301}к.");
        let carets: Vec<(&str, &str)> = (0..=text.len())
            .filter(|&at| text.is_char_boundary(at))
            .map(|at| (&text[..at], &new[..edit.map(at)]))
            .collect();
        assert_eq!(
            carets,
            [
                ("", ""),
                ("д", "д"),
                ("да", "да"),
                ("да ", "да "),
                ("да з", "да з"),
                ("да з+", "да з"),
                ("да з+а", "да за"),
                ("да з+а\u{301}", "да за"),
                ("да з+а\u{301}м", "да зам"),
                ("да з+а\u{301}мО", "да замо\u{301}"),
                ("да з+а\u{301}мО\u{300}", "да замо\u{301}"),
                ("да з+а\u{301}мО\u{300}к", "да замо\u{301}к"),
                ("да з+а\u{301}мО\u{300}к.", "да замо\u{301}к."),
            ]
        );
    }

    #[test]
    fn a_selection_stays_on_its_vowel_when_marks_go() {
        assert_pressed(&[
            ("з+ам|О|к", "зам|о\u{301}|к"),
            ("м|+у|ка", "м|у\u{301}|ка"),
            ("м+|у|ка", "м|у\u{301}|ка"),
            ("м|+у\u{300}|ка", "м|у\u{301}|ка"),
            // The grave just outside the selection goes, and the accent comes into it.
            ("м|у|\u{300}ка", "м|у\u{301}|ка"),
        ]);
    }

    #[test]
    fn the_acute_of_a_stressed_vowel_goes() {
        assert_pressed(&[
            ("м|у\u{301}ка", "м|ука"),
            ("му\u{301}|ка", "му|ка"),
            ("співак|о´м", "співак|ом"),
            ("співак|оˊм", "співак|ом"),
            ("м|у\u{301}\u{301}ка", "м|ука"),
        ]);
    }

    #[test]
    fn the_accent_takes_the_place_of_a_plus_before_the_vowel() {
        for text in ["м|+ука", "м+|ука"] {
            assert_eq!(pressed(text), "м|у\u{301}ка", "{text}");
        }
    }

    #[test]
    fn the_new_word_keeps_the_stored_characters() {
        // A decomposed ё and a Kelvin sign that NFC would rewrite.
        assert_eq!(pressed("|е\u{308}лка"), "|е\u{308}\u{301}лка");
        assert_eq!(pressed("\u{212a} он|а\u{212a}"), "\u{212a} он|а\u{301}\u{212a}");
    }

    /// The stored byte of each stress of a word, with the one the engine reads from a NUL that ends it.
    fn word_stressed_at(text: &str, word: &Word) -> Vec<usize> {
        let mut at: Vec<usize> = stressed(word).vowels().into_iter().map(|i| word.letters[i].at.start).collect();
        let stored = text[word.range.clone()].trim_end_matches(UNREAD);
        if stored.ends_with('\0') {
            at.push(word.range.start + stored.len() - 1);
        }
        at
    }

    fn stressed_at(text: &str) -> Vec<usize> {
        words(text).iter().flat_map(|w| word_stressed_at(text, w)).collect()
    }

    /// The letters of each word, without apostrophes: a `´` read as one can go.
    fn spelled(text: &str) -> Vec<String> {
        let letters =
            |w: &Word| w.letters.iter().map(|l| l.c).filter(|&c| c != '\'').collect::<String>().to_lowercase();
        words(text).iter().map(letters).collect()
    }

    /// Whether the edit changes nothing but marks and the case of one capital vowel.
    fn changes_only_marks(text: &str, new: &str) -> bool {
        let (before, after) = (unstressed(text), unstressed(new));
        let changed: Vec<(char, char)> = before.chars().zip(after.chars()).filter(|(a, b)| a != b).collect();
        let lowered = |&(a, b): &(char, char)| a.is_uppercase() && is_vowel(b) && a.to_lowercase().eq([b]);
        before.chars().count() == after.chars().count() && changed.len() <= 1 && changed.iter().all(lowered)
    }

    /// Whether the engine reads the new text as meant: the same words, the vowel's stress taken away or put as the
    /// only one of its word, and every other stress where it was.
    fn reads_right(text: &str, vowel: &Vowel, edit: &Edit, new: &str) -> bool {
        let at = vowel.at().start;
        let remove = is_stressed(vowel);
        let own: Vec<usize> = words(text)
            .iter()
            .filter(|w| w.letters.iter().any(|l| l.at.start == at))
            .flat_map(|w| word_stressed_at(text, w))
            .collect();
        let mut meant = stressed_at(text);
        meant.retain(|&other| other != at && (remove || !own.contains(&other)));
        if !remove {
            meant.push(at);
            meant.sort_unstable();
        }
        let meant: Vec<usize> = meant.into_iter().map(|b| edit.map(b)).collect();
        spelled(new) == spelled(text) && stressed_at(new) == meant
    }

    /// The text without what the Stress action may remove or add.
    fn unstressed(text: &str) -> String {
        let marks = ['+', '´', 'ˊ', ACUTE, '\u{341}', '\u{1ffd}', GRAVE, '\u{340}'];
        text.replace('\u{344}', "\u{308}").chars().filter(|c| !marks.contains(c)).collect()
    }

    /// Whether the engine reads the target vowel as stressed, so that the action removes its mark.
    fn is_stressed(vowel: &Vowel) -> bool {
        stressed(vowel.word).marks.iter().any(|mark| mark.letter == vowel.letter && mark.kind != Kind::Plus)
    }

    /// Every vowel a caret points at in many short texts, with its edit and the new text. `check` says whether what
    /// the app does with it is right.
    fn every_vowel(check: impl Fn(&str, usize, &Vowel, &Edit, &str) -> bool) {
        let signs = [
            'а', 'е', 'у', 'О', 'Е', ' ', '+', '2', '´', 'ˊ', '\'', '\u{301}', '\u{300}', '\u{306}', '\u{308}',
            '\u{323}', '\u{340}', '\u{341}', '\u{344}', '\u{e000}', '\0',
        ];
        let mut texts = strings(&signs, 3);
        // Acutes that alternate with spacing ones need longer texts, so of fewer signs.
        let tails = strings(&['а', '\u{301}', '´', '\u{300}', '+'], 4);
        texts.extend(tails.into_iter().map(|tail| format!("у{tail}")));
        let mut wrong = Vec::new();
        // After a word too, where a capital is read otherwise than at the start of a text.
        for text in &texts.iter().flat_map(|text| [text.clone(), format!("у {text}")]).collect::<Vec<_>>() {
            for caret in boundaries(text) {
                let words = words_around(text, &(caret..caret));
                let Some(vowel) = pointed(text, &words, caret..caret) else { continue };
                let edit = action(text, &vowel);
                let mut new = text.clone();
                new.replace_range(edit.range.clone(), &edit.word);
                if !check(text, caret, &vowel, &edit, &new) {
                    wrong.push((text.escape_unicode().to_string(), caret));
                }
            }
        }
        assert!(wrong.is_empty(), "{} presses, the first {:?}", wrong.len(), &wrong[..wrong.len().min(20)]);
    }

    /// Every text of one to `len` of the signs.
    fn strings(signs: &[char], len: usize) -> Vec<String> {
        let mut texts = vec![String::new()];
        let mut all = Vec::new();
        for _ in 0..len {
            texts = texts.iter().flat_map(|text| signs.iter().map(move |sign| format!("{text}{sign}"))).collect();
            all.extend_from_slice(&texts);
        }
        all
    }

    /// Whether some edit that takes out any of the word's acutes and `+` marks would read right.
    fn some_edit_reads_right(text: &str, vowel: &Vowel) -> bool {
        let word = vowel.word;
        let Stresses { marks, hidden } = stressed(word);
        let capital = hidden.or_else(|| marks.iter().find(|mark| mark.kind == Kind::Capital).map(|mark| mark.letter));
        // A stored NUL is read as a `+`, but is never removed.
        let is_plus = |at: usize| {
            marks.iter().any(|mark| mark.kind == Kind::Plus && &text[mark.at.clone()] == "+" && mark.at.start == at)
        };
        let removable: Vec<(Range<usize>, &str)> = text[word.range.clone()]
            .char_indices()
            .map(|(i, c)| (word.range.start + i, c))
            .filter(|&(at, c)| matches!(c, ACUTE | '´' | 'ˊ' | '\u{341}' | '\u{344}') || is_plus(at))
            .map(|(at, c)| (at..at + c.len_utf8(), if c == '\u{344}' { "\u{308}" } else { "" }))
            .collect();
        // To put the accent, the action also takes the vowel's grave.
        let accent = vowel.at().end;
        let mut put = Vec::new();
        if !is_stressed(vowel) {
            put = moved_to(text, vowel);
            put.retain(|(old, new)| old.start == accent && (!new.is_empty() || text[old.clone()].starts_with(UNREAD)));
        }
        let lowered = capital.map(|letter| {
            let at = &word.letters[letter].at;
            let first = text[at.clone()].chars().next().unwrap();
            (at.start..at.start + first.len_utf8(), first.to_lowercase().collect::<String>())
        });
        (0..1_u32 << removable.len()).any(|chosen| {
            [None, lowered.clone()].into_iter().any(|lowered| {
                let mut changes = put.clone();
                changes.extend(lowered);
                let taken = removable.iter().enumerate().filter(|(i, _)| chosen >> i & 1 == 1);
                changes.extend(taken.map(|(_, (at, rest))| (at.clone(), (*rest).to_owned())));
                let edit = replaced(text, word.range.clone(), changes);
                let mut new = text.to_owned();
                new.replace_range(edit.range.clone(), &edit.word);
                reads_right(text, vowel, &edit, &new)
            })
        })
    }

    fn boundaries(text: &str) -> impl Iterator<Item = usize> {
        (0..=text.len()).filter(|&i| text.is_char_boundary(i))
    }

    #[test]
    fn every_press_changes_only_marks_and_the_case_of_a_capital_mark() {
        every_vowel(|text, _, _, _, new| changes_only_marks(text, new));
    }

    #[test]
    fn every_press_leaves_each_caret_between_the_same_letters() {
        every_vowel(|text, _, _, edit, new| {
            let letters = |text: &str| unstressed(text).to_lowercase();
            boundaries(text)
                .all(|b| new.is_char_boundary(edit.map(b)) && letters(&new[..edit.map(b)]) == letters(&text[..b]))
        });
    }

    #[test]
    fn every_target_vowel_reads_as_meant_after_its_edit() {
        every_vowel(|text, caret, vowel, edit, new| {
            target(text, caret..caret).is_none() || reads_right(text, vowel, edit, new)
        });
    }

    #[test]
    fn every_vowel_that_is_no_target_reads_wrong_whichever_marks_go() {
        every_vowel(|text, caret, vowel, _, _| {
            target(text, caret..caret).is_some() || !some_edit_reads_right(text, vowel)
        });
    }

    #[test]
    fn shared_cases() {
        #[derive(serde::Deserialize)]
        struct Case {
            kind: String,
            text: String,
            /// Those that the model uses, in a text that has some.
            #[serde(default)]
            marks: Vec<String>,
            words: Vec<Expected>,
        }
        #[derive(serde::Deserialize, Debug, PartialEq)]
        struct Expected {
            word: String,
            stressed: Vec<usize>,
        }
        let cases: Vec<Case> =
            serde_json::from_str(include_str!("../../../../engine/tests/stress_cases.json")).unwrap();
        let read = |case: &Case| -> Vec<Expected> {
            let lower = |w: &Word| w.letters.iter().map(|l| l.c).collect::<String>().to_lowercase();
            let used: Vec<_> = case.marks.iter().map(String::as_str).collect();
            let words = words_for(&used, &case.text);
            words.iter().map(|w| Expected { word: lower(w), stressed: stressed(w).vowels() }).collect()
        };
        let mismatches: Vec<String> = cases
            .iter()
            .filter_map(|case| {
                let found = read(case);
                (found != case.words).then(|| format!("{}: read {found:?}, expected {:?}", case.kind, case.words))
            })
            .collect();
        println!("shared stress cases checked: {}", cases.len());
        assert!(!cases.is_empty());
        assert!(mismatches.is_empty(), "{}", mismatches.join("\n"));
    }
}
