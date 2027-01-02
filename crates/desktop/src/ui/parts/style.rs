//! Style while the parts are open: how the result was made, to look at only.

use crate::engine::protocol::PartsRecord;
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::components::{icon_el, icons, section_panel};
use crate::ui::shell::VoiceInfo;
use crate::ui::theme::{Palette, ty};
use crate::ui::{lang, speak};
use rune::{Align, El, col, el, row, text};

pub fn panel(s: &AppState, p: Palette) -> Option<El> {
    let record = &s.parts.open.as_ref().filter(|_| super::on_screen(s))?.record;
    let made = &record.settings;
    let voice = s.shell.voices.iter().find(|voice| record.voice_id.as_ref() == Some(&voice.id));
    let voice_name = voice.map(|voice| &voice.name).or(record.voice_name.as_ref());
    let known = |name: String, value: Option<String>| Some(line(p, name, value?));
    let number = |value: Option<f32>, unit: &str| value.map(|value| format!("{value:.2}{unit}"));
    let language = line(p, t("speak.language"), lang::title(&record.language)).key("speak-lang");
    let hint = speak::stress_hint(p, &record.language, made.model == "holos");
    let action = speak::stress_action_line(s, p, &record.language);
    let lines = [
        known(t("design.voice"), voice_name.cloned()),
        Some(col().w_full().gap(8.0).child(language).children(hint).children(action)),
        known(t("speak.model"), Some(speak::model_label(s, &made.model))),
        known(t("speak.exact_stress"), exact_stress(s, record)),
        known(t("speak.accent"), accent(record, voice)),
        known(t("speak.speed"), number(made.speed, "×")),
        known(t("speak.expressiveness"), number(made.expressiveness, "")),
        known(t("speak.voice_match"), number(made.voice_match, "")),
        known(t("speak.quality"), made.quality.as_deref().map(quality)),
    ];
    let why = text(t("parts.style_locked"))
        .key("style-locked")
        .font(ty::CAPTION)
        .color(p.text_faint)
        .grow(1.0)
        .min_w(0.0)
        .wrap();
    let panel = section_panel(p, &t("speak.style"))
        .key("style-panel")
        .w_full()
        .child(col().key("style-lines").w_full().gap(10.0).children(lines.into_iter().flatten()))
        .child(el().key("style-rule").w_full().h(1.0).fill(p.well_rim))
        .child(row().key("style-why").w_full().gap(8.0).child(icon_el(&icons::LOCK, 14.0, p.text_faint)).child(why));
    Some(panel)
}

/// Both wrap, so that a long name of a voice or of a setting is there in full.
fn line(p: Palette, name: String, value: String) -> El {
    row()
        .w_full()
        .gap(12.0)
        .items_start()
        .child(text(name).font(ty::LABEL).color(p.text_dim).grow(1.0).shrink().wrap())
        .child(text(value).font(ty::LABEL).color(p.text).align(Align::End).max_w(180.0).wrap_anywhere())
}

/// The choice is between HolosTTS and OmniVoice in its place, where HolosTTS is installed.
fn exact_stress(s: &AppState, record: &PartsRecord) -> Option<String> {
    match record.settings.model.as_str() {
        "holos" => Some(t("modules.on")),
        "omnivoice" if speak::holos_speaks(s, &record.language) => Some(t("modules.off")),
        _ => None,
    }
}

/// `own` is also what the engine records where the accent is no choice.
fn accent(record: &PartsRecord, voice: Option<&VoiceInfo>) -> Option<String> {
    let accent = record.settings.accent.as_deref()?;
    let english = lang::base(&record.language) == "en" && record.settings.model != "zonos";
    let offered = english && (accent != "own" || !voice.is_some_and(|voice| voice.has_reference_in("en")));
    offered.then(|| match accent {
        "native-us" => t("speak.accent_native"),
        "own" => t("speak.accent_own"),
        newer => newer.to_owned(),
    })
}

fn quality(recorded: &str) -> String {
    match recorded {
        "best" => t("speak.quality_best"),
        "fast" => t("speak.quality_fast"),
        newer => newer.to_owned(),
    }
}
