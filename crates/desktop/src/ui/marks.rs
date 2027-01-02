//! Speech marks in a text box: `[laugh]` makes a sound there, `[whisper]` and `[slow]` act to the end of the
//! sentence. The engine's `marks.py` reads them; a model drops the marks it does not use.

use super::components::{dropdown_chip, icon_button, icon_el, icons, popover};
use super::speak;
use super::stress;
use super::textbox::in_this_box;
use super::theme::{Palette, motion, radius, ty};
use super::voicemodels;
use crate::i18n::{t, tf};
use crate::state::{AppState, Screen};
use rune::{Align, Color, El, Span, col, row, text};

pub(super) const SOUNDS: [&str; 5] = ["laugh", "sigh", "oh", "ah", "hmm"];
const STYLES: [&str; 5] = ["whisper", "shout", "sad", "happy", "angry"];
pub(super) const SPEEDS: [&str; 2] = ["slow", "fast"];
const ALL: [&str; 12] =
    ["laugh", "sigh", "oh", "ah", "hmm", "whisper", "shout", "sad", "happy", "angry", "slow", "fast"];

/// Each mark in `text`: its byte range and name.
pub fn find(text: &str) -> Vec<(usize, usize, &'static str)> {
    let named = |(start, _): (usize, &str)| {
        let inside = &text.as_bytes()[start + 1..];
        let closed = |name: &str| inside.get(name.len()) == Some(&b']');
        let name =
            ALL.into_iter().find(|name| closed(name) && inside[..name.len()].eq_ignore_ascii_case(name.as_bytes()))?;
        Some((start, start + name.len() + 2, name))
    };
    text.match_indices('[').filter_map(named).collect()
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
        _ => mark.to_owned(),
    }
}

/// A model by its id: its name and the marks it uses. That of an open result need not be installed. HolosTTS is no
/// `speech_models` entry; it uses only the speed marks.
fn model(s: &AppState, id: &str) -> Option<(String, Vec<String>)> {
    let marks = match s.parts.marks() {
        Some(marks) => marks.to_vec(),
        None if id == "holos" => SPEEDS.map(String::from).to_vec(),
        None => voicemodels::known(s, id)?.marks(),
    };
    Some((speak::model_label(s, id), marks))
}

/// The marks that this model uses, or all while the app does not know the model.
pub fn used(s: &AppState, id: &str) -> Vec<&'static str> {
    let of_model = model(s, id).map(|(_, marks)| marks);
    ALL.into_iter().filter(|mark| of_model.as_ref().is_none_or(|marks| marks.iter().any(|m| m == mark))).collect()
}

/// The model that reads the box on the screen.
fn reader(s: &AppState) -> Option<(String, Vec<String>)> {
    model(s, s.text_box()?.reader())
}

/// One line under the text when it has marks the model drops, naming another model that uses them all.
pub fn note(s: &AppState) -> Option<String> {
    let (name, used) = reader(s)?;
    let shown = s.text_box()?;
    let found = find(&shown.input.edit.text);
    let unused: Vec<&str> =
        ALL.into_iter().filter(|m| found.iter().any(|f| f.2 == *m) && !used.iter().any(|u| u == m)).collect();
    if unused.is_empty() {
        return None;
    }
    let marks = unused.iter().map(|m| format!("[{m}]")).collect::<Vec<_>>().join(" ");
    let other = s.shell.speech_models.iter().find(|m| {
        m.name != name
            && speak::usable(s, &m.id)
            && m.languages.contains(&shown.language)
            && unused.iter().all(|u| m.marks.iter().any(|x| x == u))
    });
    Some(match other {
        Some(o) => tf("speak.marks_unused_other", &[("model", &name), ("marks", &marks), ("other", &o.name)]),
        None => tf("speak.marks_unused", &[("model", &name), ("marks", &marks)]),
    })
}

/// The marks in the editor in the accent color; the ones the model drops faint and struck through.
pub fn spans(s: &AppState, p: Palette) -> Vec<Span> {
    s.text_box().map_or_else(Vec::new, |shown| spans_in(s, p, &shown.input.edit.text, shown.reader()))
}

/// The same in a text that this model reads.
pub fn spans_in(s: &AppState, p: Palette, text: &str, id: &str) -> Vec<Span> {
    let used = used(s, id);
    find(text)
        .into_iter()
        .map(|(a, b, m)| {
            let span = Span::new(a, b);
            if used.contains(&m) {
                span.color(p.accent).bg(p.accent.alpha(0.12), 2.0)
            } else {
                span.color(p.text_faint)
            }
        })
        .collect()
}

pub fn button(s: &AppState, p: Palette) -> El {
    dropdown_chip(
        p,
        "speak-marks",
        &icons::BRACKETS,
        &t("speak.marks"),
        s.parts.tool_name(t("speak.marks_help")),
        s.text_box().is_none_or(|shown| !shown.locked),
        in_this_box(s, |s| s.with_text_box(|input| input.marks_menu = !input.marks_menu)),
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

/// The line under a group's header when the model does not use its marks, naming one that does where it can be chosen.
fn group_warning(s: &AppState, marks: &[&str]) -> Option<String> {
    let (name, used) = reader(s)?;
    if marks.iter().any(|m| used.iter().any(|u| u == m)) {
        return None;
    }
    let lang = s.text_box()?.language;
    // The model of a part cannot be changed.
    let other = s.shell.speech_models.iter().find(|m| {
        !s.parts.is_open()
            && m.name != name
            && speak::usable(s, &m.id)
            && m.languages.contains(&lang)
            && marks.iter().all(|x| m.marks.iter().any(|u| u == x))
    });
    Some(match other {
        Some(o) => tf("speak.marks_group_unused_other", &[("model", &name), ("other", &o.name)]),
        None => tf("speak.marks_group_unused", &[("model", &name)]),
    })
}

/// The button stands at the right end of Speak's head, and at the left end under a part.
fn side(s: &AppState) -> Align {
    if s.parts.is_open() { Align::Start } else { Align::End }
}

fn insert(s: &mut AppState, mark: &str) {
    let Some(input) = s.text_box_mut() else { return };
    input.marks_menu = false;
    let edit = &mut input.edit;
    let (at, _) = edit.range();
    let before = edit.text[..at].chars().next_back().is_some_and(|c| !c.is_whitespace());
    edit.insert(&format!("{}[{mark}] ", if before { " " } else { "" }));
    edit.focused = true;
}

pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    if s.screen != Screen::Speak || !s.text_box()?.input.marks_menu {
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
                .label(s.parts.tool_name(label(m)))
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
        .label(s.parts.tool_name(t("speak.marks_guide")))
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
        .on_press(|s: &mut AppState| s.with_text_box(|input| (input.marks_menu, input.guide) = (false, true)))
        .child(icon_el(&icons::HELP, 14.0, p.accent))
        .child(text(t("speak.marks_guide")).font(ty::BODY).color(p.accent).a11y_hidden());
    let content = col()
        .w_full()
        .gap(12.0)
        .child(text(t("speak.marks")).font(ty::TITLE).color(p.text))
        .child(how)
        .child(group("sounds", t("speak.marks_sounds"), t("speak.marks_sounds_help"), &SOUNDS))
        .child(group("styles", t("speak.marks_styles"), t("speak.marks_sentence_help"), &STYLES))
        .child(group("speeds", t("speak.marks_speeds"), t("speak.marks_sentence_help"), &SPEEDS));
    let close = |s: &mut AppState| s.with_text_box(|input| input.marks_menu = false);
    Some(popover(p, "speak-marks-menu", "speak-marks", 260.0, side(s), close, content))
}

pub fn guide(s: &AppState, p: Palette) -> Option<El> {
    let shown = s.text_box().filter(|shown| s.screen == Screen::Speak && shown.input.guide)?;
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
                    s.with_text_box(|input| (input.marks_menu, input.guide) = (true, false));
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
                line(t("speak.guide_unused")),
            ],
        ))
        .child(section(t("speak.guide_stress"), {
            let mut lines = vec![
                line(t("speak.guide_stress_text")),
                example("співак+ом · співакОм · співако́м".to_owned()),
                line(t("speak.guide_stress_exact")),
            ];
            if stress::applies(&shown.language) {
                lines.push(line(tf("speak.guide_stress_keys", &[("keys", &stress::stress_keys(s.platform))])));
            }
            lines
        }))
        .child(section(
            t("speak.guide_phonemes"),
            vec![line(t("speak.guide_phonemes_text")), example("[B EY1 S]".to_owned())],
        ));
    let close = |s: &mut AppState| s.with_text_box(|input| input.guide = false);
    Some(popover(p, "speak-guide-menu", "speak-marks", 340.0, side(s), close, content))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::Platform;
    use crate::ui::parts;
    use rune::TextEdit;
    use rune::runtime::{Env, Runtime};
    use rune::text::TextSystem;

    #[test]
    fn finds_only_the_listed_words() {
        let text = "Hi [Laugh] [B EY1 S] [[whisper] (sad) [laughter] [ slow ] [fast]";
        let names: Vec<_> = find(text).into_iter().map(|(a, b, m)| (&text[a..b], m)).collect();
        assert_eq!(names, [("[Laugh]", "laugh"), ("[whisper]", "whisper"), ("[fast]", "fast")]);
    }

    /// The window on Speak's Marks menu, with `text` in the box.
    fn marks_menu(text: &str) -> Runtime<AppState> {
        let mut s = AppState::default();
        speak::scene_marks_menu(&mut s);
        s.speak.text.edit = TextEdit::new(text);
        let fonts = TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1320.0, 820.0), Env::new(true, 1.0), fonts);
        rt.frame(0.0);
        rt
    }

    fn press(rt: &mut Runtime<AppState>, key: &str) {
        rt.click(key);
        rt.frame(0.1);
    }

    #[test]
    fn a_mark_chosen_in_the_menu_goes_into_the_text_box() {
        let mut rt = marks_menu("Hello");
        press(&mut rt, "speak-mark-laugh");
        assert_eq!(rt.state.speak.text.edit.text, "Hello [laugh] ");
    }

    #[test]
    fn choosing_a_mark_closes_the_menu() {
        let mut rt = marks_menu("Hello");
        press(&mut rt, "speak-mark-laugh");
        assert!(rt.try_click("speak-mark-laugh").is_err());
    }

    #[test]
    fn the_marks_button_opens_the_menu_again() {
        let mut rt = marks_menu("Hello");
        press(&mut rt, "speak-mark-laugh");
        press(&mut rt, "speak-marks");
        assert!(rt.try_click("speak-mark-sigh").is_ok());
    }

    #[test]
    fn the_guide_leads_back_to_the_marks_menu() {
        let mut rt = marks_menu("Hello");
        press(&mut rt, "speak-marks-guide");
        press(&mut rt, "speak-guide-back");
        press(&mut rt, "speak-mark-laugh");
        assert_eq!(rt.state.speak.text.edit.text, "Hello [laugh] ");
    }

    /// The line under the text for a mark that the reading model drops.
    fn note_for(language: fn(&mut AppState), model: &str) -> String {
        let mut s = AppState::default();
        language(&mut s);
        speak::demo_models(&mut s);
        s.speak.model = model.into();
        s.speak.exact_stress = true;
        s.speak.text.edit = TextEdit::new("[whisper] Hello");
        note(&s).expect("the model drops the mark")
    }

    #[test]
    fn the_line_under_the_text_names_the_model_that_auto_takes() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let line =
            tf("speak.marks_unused_other", &[("model", &"OmniVoice"), ("marks", &"[whisper]"), ("other", &"VoxCPM2")]);
        assert_eq!(note_for(speak::scene_typed, "auto"), line);
    }

    #[test]
    fn with_exact_stress_the_line_under_the_text_names_holostts() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let line = tf(
            "speak.marks_unused_other",
            &[("model", &"HolosTTS"), ("marks", &"[whisper]"), ("other", &"ZONOS3-Mini")],
        );
        assert_eq!(note_for(speak::scene_language_uk, "auto"), line);
    }

    #[test]
    fn the_marks_in_a_text_of_a_result_are_bright_when_its_model_uses_them() {
        let mut s = AppState::default();
        speak::demo_models(&mut s);
        let p = Palette::new();
        let bright = |model: &str| {
            let spans = spans_in(&s, p, "[laugh] Hi. [sad] Bye. [slow] So.", model);
            spans.iter().map(|span| span.color == Some(p.accent)).collect::<Vec<_>>()
        };
        assert_eq!(bright("omnivoice"), [true, false, true]);
        assert_eq!(bright("voxcpm"), [false, true, true]);
        assert_eq!(bright("holos"), [false, false, true]);
    }

    #[test]
    fn the_marks_of_a_result_are_those_of_its_model_when_it_is_not_installed_anymore() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let p = Palette::new();
        for (model, name, sounds) in [("omnivoice", "OmniVoice", true), ("holos", "HolosTTS", false)] {
            let mut s = AppState::default();
            speak::demo_models(&mut s);
            parts::demo_of(&mut s, "uk", model);
            parts::press(&mut s, 1);
            s.shell.speech_models.retain(|m| m.id == "voxcpm");
            let spans = spans_in(&s, p, "[laugh] Hi. [sad] Bye. [slow] So.", model);
            let bright: Vec<_> = spans.iter().map(|span| span.color == Some(p.accent)).collect();
            assert_eq!(bright, [sounds, false, true], "{model}");
            let unused = tf("speak.marks_group_unused", &[("model", &name)]);
            let warnings = [&SOUNDS[..], &STYLES, &SPEEDS].map(|group| group_warning(&s, group));
            assert_eq!(warnings, [(!sounds).then(|| unused.clone()), Some(unused), None], "{model}");
        }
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
