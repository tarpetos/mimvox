//! Speech marks in the Speak text: `[laugh]` makes a sound there, `[whisper]` and `[slow]` act to the end of the
//! sentence. The engine's `marks.py` reads them; a model drops the marks it does not use.

use super::components::{dropdown_chip, icon_button, icon_el, icons, popover};
use super::speak;
use super::stress;
use super::theme::{Palette, motion, radius, ty};
use super::voicemodels;
use crate::i18n::{t, tf};
use crate::state::{AppState, Screen};
use rune::{Align, Color, El, Span, col, row, text};

const SOUNDS: [&str; 5] = ["laugh", "sigh", "oh", "ah", "hmm"];
const STYLES: [&str; 5] = ["whisper", "shout", "sad", "happy", "angry"];
pub(super) const SPEEDS: [&str; 2] = ["slow", "fast"];
const PAUSES: [&str; 2] = ["pause", "pause 5s"];
const ALL: [&str; 12] =
    ["laugh", "sigh", "oh", "ah", "hmm", "whisper", "shout", "sad", "happy", "angry", "slow", "fast"];

/// Whether the text inside `[...]` is a pause mark: `pause` or `pause <seconds>s`.
pub fn is_pause_mark(word: &str) -> bool {
    if word.eq_ignore_ascii_case("pause") {
        return true;
    }
    let Some(rest) = word.get(..5).filter(|p| p.eq_ignore_ascii_case("pause")).and_then(|_| word.get(5..)) else {
        return false;
    };
    if !rest.starts_with(char::is_whitespace) {
        return false;
    }
    let rest = rest.trim_start();
    let Some(num) = rest.strip_suffix(['s', 'S']).map(str::trim_end) else {
        return false;
    };
    let mut parts = num.split(['.', ',']);
    let Some(int) = parts.next() else { return false };
    if int.is_empty() || !int.bytes().all(|b| b.is_ascii_digit()) {
        return false;
    }
    match parts.next() {
        None => true,
        Some(frac) => parts.next().is_none() && !frac.is_empty() && frac.bytes().all(|b| b.is_ascii_digit()),
    }
}

/// Each mark in `text`: its byte range and name.
pub fn find(text: &str) -> Vec<(usize, usize, &'static str)> {
    let mut out = Vec::new();
    let mut at = 0;
    while let Some(open) = text[at..].find('[') {
        let start = at + open;
        let Some(len) = text[start + 1..].find(']') else { break };
        let word = &text[start + 1..start + 1 + len];
        if is_pause_mark(word) {
            out.push((start, start + len + 2, "pause"));
            at = start + len + 2;
        } else if let Some(name) = ALL.iter().find(|m| m.eq_ignore_ascii_case(word)) {
            out.push((start, start + len + 2, *name));
            at = start + len + 2;
        } else {
            at = start + 1;
        }
    }
    out
}

fn label(mark: &str) -> String {
    match mark {
        "laugh" => t("speak.mark_laugh"),
        "sigh" => t("speak.mark_sigh"),
        "oh" => t("speak.mark_oh"),
        "ah" => t("speak.mark_ah"),
        "hmm" => t("speak.mark_hmm"),
        "whisper" => t("speak.mark_whisper"),
        "shout" => t("speak.mark_shout"),
        "sad" => t("speak.mark_sad"),
        "happy" => t("speak.mark_happy"),
        "angry" => t("speak.mark_angry"),
        "slow" => t("speak.mark_slow"),
        "fast" => t("speak.mark_fast"),
        "pause" => t("speak.mark_pause"),
        "pause 5s" => t("speak.mark_pause_long"),
        _ => mark.to_owned(),
    }
}

/// The model that reads Speak's text: its name and the marks it uses. HolosTTS is no `speech_models` entry; it uses
/// only the speed marks.
fn reader(s: &AppState) -> Option<(String, Vec<String>)> {
    if speak::exact_ukrainian(s) {
        return Some(("HolosTTS".to_owned(), SPEEDS.map(String::from).to_vec()));
    }
    let lang = speak::style_language(s);
    let id = speak::reads(s, &lang);
    let model = voicemodels::known(s, &id)?;
    Some((model.name().to_owned(), model.marks()))
}

fn uses(s: &AppState, mark: &str) -> bool {
    if is_pause_mark(mark) {
        return true;
    }
    reader(s).is_none_or(|(_, marks)| marks.iter().any(|m| m == mark))
}

/// One line under the text when it has marks the model drops, naming another model that uses them all.
pub fn note(s: &AppState) -> Option<String> {
    let (name, used) = reader(s)?;
    let found = find(&s.speak.text.text);
    let unused: Vec<&str> =
        ALL.into_iter().filter(|m| found.iter().any(|f| f.2 == *m) && !used.iter().any(|u| u == m)).collect();
    if unused.is_empty() {
        return None;
    }
    let marks = unused.iter().map(|m| format!("[{m}]")).collect::<Vec<_>>().join(" ");
    let lang = speak::style_language(s);
    let other = s.shell.speech_models.iter().find(|m| {
        m.name != name
            && speak::usable(s, &m.id)
            && m.languages.contains(&lang)
            && unused.iter().all(|u| m.marks.iter().any(|x| x == u))
    });
    Some(match other {
        Some(o) => tf("speak.marks_unused_other", &[("model", &name), ("marks", &marks), ("other", &o.name)]),
        None => tf("speak.marks_unused", &[("model", &name), ("marks", &marks)]),
    })
}

/// The marks in the editor in the accent color; the ones the model drops faint and struck through.
pub fn spans(s: &AppState, p: Palette) -> Vec<Span> {
    find(&s.speak.text.text)
        .into_iter()
        .map(|(a, b, m)| {
            let span = Span::new(a, b);
            if uses(s, m) { span.color(p.accent).bg(p.accent.alpha(0.12), 2.0) } else { span.color(p.text_faint) }
        })
        .collect()
}

pub fn button(p: Palette) -> El {
    dropdown_chip(
        p,
        "speak-marks",
        &icons::BRACKETS,
        &t("speak.marks"),
        t("speak.marks_help"),
        true,
        |s: &mut AppState| s.speak.marks_menu = !s.speak.marks_menu,
    )
}

/// A yellow line with the alert icon, as other warnings in the app.
pub fn warning(p: Palette, key: &str, line: String) -> El {
    row()
        .key(key.to_owned())
        .w_full()
        .gap(6.0)
        .label(line.clone())
        .child(icon_el(&icons::ALERT, 13.0, p.warn).mt(1.0))
        .child(text(line).font(ty::CAPTION).color(p.warn).wrap().grow(1.0).min_w(0.0).a11y_hidden())
}

/// The line under a group's header when the model does not use its marks, naming a model that does.
fn group_warning(s: &AppState, marks: &[&str]) -> Option<String> {
    if marks.iter().all(|m| is_pause_mark(m)) {
        return None;
    }
    let (name, used) = reader(s)?;
    if marks.iter().any(|m| used.iter().any(|u| u == m)) {
        return None;
    }
    let lang = speak::style_language(s);
    let other = s.shell.speech_models.iter().find(|m| {
        m.name != name
            && speak::usable(s, &m.id)
            && m.languages.contains(&lang)
            && marks.iter().all(|x| m.marks.iter().any(|u| u == x))
    });
    Some(match other {
        Some(o) => tf("speak.marks_group_unused_other", &[("model", &name), ("other", &o.name)]),
        None => tf("speak.marks_group_unused", &[("model", &name)]),
    })
}

fn insert(s: &mut AppState, mark: &str) {
    s.speak.marks_menu = false;
    let edit = &mut s.speak.text;
    let (at, _) = edit.range();
    let before = edit.text[..at].chars().next_back().is_some_and(|c| !c.is_whitespace());
    edit.insert(&format!("{}[{mark}] ", if before { " " } else { "" }));
    edit.focused = true;
}

pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.speak.marks_menu || s.screen != Screen::Speak {
        return None;
    }
    let group = |key: &str, title: String, caption: String, marks: &[&'static str]| {
        let warn = group_warning(s, marks);
        let on = warn.is_none();
        let mut c = col()
            .w_full()
            .gap(2.0)
            .child(text(title).font(ty::LABEL).color(p.text))
            .children(warn.map(|w| warning(p, &format!("speak-marks-{key}-unused"), w).py(2.0)))
            .child(text(caption).font(ty::CAPTION).color(p.text_faint).wrap());
        for &m in marks {
            let item = row()
                .key(format!("speak-mark-{m}"))
                .role("button")
                .label(label(m))
                .w_full()
                .min_h(32.0)
                .px(10.0)
                .gap(10.0)
                .center_y()
                .justify_between()
                .radius(12.0)
                .fill(Color::TRANSPARENT)
                .motion(motion::UI)
                .child(text(label(m)).font(ty::BODY).color(p.text).a11y_hidden())
                .child(text(format!("[{m}]")).font(ty::CAPTION).color(p.accent).a11y_hidden());
            c = c.child(if on {
                item.hover(p.glass_hover).focusable(true).on_press(move |s: &mut AppState| insert(s, m))
            } else {
                item.disabled(true).opacity(0.45)
            });
        }
        c
    };
    let how = row()
        .key("speak-marks-guide")
        .role("button")
        .label(t("speak.marks_guide"))
        .w_full()
        .min_h(32.0)
        .px(10.0)
        .gap(8.0)
        .center_y()
        .radius(12.0)
        .fill(Color::TRANSPARENT)
        .hover(p.glass_hover)
        .focusable(true)
        .motion(motion::UI)
        .on_press(|s: &mut AppState| {
            s.speak.marks_menu = false;
            s.speak.guide = true;
        })
        .child(icon_el(&icons::HELP, 14.0, p.accent))
        .child(text(t("speak.marks_guide")).font(ty::BODY).color(p.accent).a11y_hidden());
    let content = col()
        .w_full()
        .gap(12.0)
        .child(text(t("speak.marks")).font(ty::TITLE).color(p.text))
        .child(how)
        .child(group("sounds", t("speak.marks_sounds"), t("speak.marks_sounds_help"), &SOUNDS))
        .child(group("styles", t("speak.marks_styles"), t("speak.marks_sentence_help"), &STYLES))
        .child(group("speeds", t("speak.marks_speeds"), t("speak.marks_sentence_help"), &SPEEDS))
        .child(group("pauses", t("speak.marks_pauses"), t("speak.marks_pauses_help"), &PAUSES));
    Some(popover(p, "speak-marks-menu", "speak-marks", 260.0, Align::End, |s| s.speak.marks_menu = false, content))
}

pub fn guide(s: &AppState, p: Palette) -> Option<El> {
    if !s.speak.guide || s.screen != Screen::Speak {
        return None;
    }
    let line = |l: String| text(l).font(ty::CAPTION).color(p.text_dim).wrap();
    let example = |e: String| {
        row()
            .w_full()
            .px(8.0)
            .py(4.0)
            .radius(radius::SMALL)
            .fill(p.accent.alpha(0.08))
            .child(text(e).font(ty::CAPTION).color(p.accent).wrap())
    };
    let section = |title: String, lines: Vec<El>| {
        col().w_full().gap(5.0).child(text(title).font(ty::LABEL).color(p.text)).children(lines)
    };
    let content = col()
        .w_full()
        .gap(16.0)
        .child(
            row()
                .w_full()
                .gap(8.0)
                .center_y()
                .child(icon_button(p, "speak-guide-back", &icons::ARROW_LEFT, &t("speak.guide_back"), |s| {
                    s.speak.guide = false;
                    s.speak.marks_menu = true;
                }))
                .child(text(t("speak.guide")).font(ty::TITLE).color(p.text)),
        )
        .child(section(
            t("speak.guide_marks"),
            vec![
                line(t("speak.guide_marks_text")),
                line(t("speak.guide_sounds")),
                example(t("speak.guide_sounds_example")),
                line(t("speak.guide_styles")),
                example(t("speak.guide_styles_example")),
                line(t("speak.guide_speeds")),
                example(t("speak.guide_speeds_example")),
                line(t("speak.guide_pauses")),
                example(t("speak.guide_pauses_example")),
                line(t("speak.guide_unused")),
            ],
        ))
        .child(section(t("speak.guide_stress"), {
            let mut lines = vec![
                line(t("speak.guide_stress_text")),
                example("співак+ом · співакОм · співако́м".to_owned()),
                line(t("speak.guide_stress_exact")),
            ];
            if stress::applies(&speak::language(s)) {
                lines.push(line(tf("speak.guide_stress_keys", &[("keys", &stress::stress_keys(s.platform))])));
            }
            lines
        }))
        .child(section(
            t("speak.guide_phonemes"),
            vec![line(t("speak.guide_phonemes_text")), example("[B EY1 S]".to_owned())],
        ));
    Some(popover(p, "speak-guide-menu", "speak-marks", 340.0, Align::End, |s| s.speak.guide = false, content))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::Platform;

    #[test]
    fn finds_only_the_listed_words() {
        let text = "Hi [Laugh] [B EY1 S] [[whisper] (sad) [laughter] [ slow ] [fast] [pause] [Pause 5s] [pause 1.5s] [pause 2,5s] [pause 5m]";
        let names: Vec<_> = find(text).into_iter().map(|(a, b, m)| (&text[a..b], m)).collect();
        assert_eq!(
            names,
            [
                ("[Laugh]", "laugh"),
                ("[whisper]", "whisper"),
                ("[fast]", "fast"),
                ("[pause]", "pause"),
                ("[Pause 5s]", "pause"),
                ("[pause 1.5s]", "pause"),
                ("[pause 2,5s]", "pause"),
            ]
        );
    }

    #[test]
    fn lists_every_mark_once() {
        let mut all = [SOUNDS.as_slice(), &STYLES, &SPEEDS].concat();
        assert_eq!(all, ALL);
        all.sort_unstable();
        all.dedup();
        assert_eq!(all.len(), ALL.len());
    }

    /// The guide's texts as drawn, with the Speak language `lang`.
    fn guide_texts(lang: &str, platform: Platform) -> Vec<String> {
        let mut s = AppState { platform, ..AppState::default() };
        speak::scene_guide(&mut s);
        s.speak.languages.insert("me".into(), lang.into());
        crate::ui::language_tests::texts_in_order(s)
    }

    #[test]
    fn the_guide_names_the_stress_shortcut_after_the_word_stress_lines() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        for (platform, keys) in [(Platform::Other, "Ctrl+'"), (Platform::MacOs, "Cmd+'")] {
            let line = tf("speak.guide_stress_keys", &[("keys", &keys)]);
            for lang in ["ru", "uk", "be"] {
                let texts = guide_texts(lang, platform);
                let at = texts.iter().position(|x| *x == t("speak.guide_stress_exact")).expect("the line before");
                assert_eq!(texts.get(at + 1), Some(&line), "{lang} {keys}: {texts:?}");
            }
        }
    }

    #[test]
    fn the_guide_names_no_stress_shortcut_in_a_language_without_stress_marks() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let line = tf("speak.guide_stress_keys", &[("keys", &"Ctrl+'")]);
        let texts = guide_texts("en", Platform::Other);
        assert!(texts.contains(&t("speak.guide_stress_exact")) && !texts.contains(&line), "{texts:?}");
    }
}
