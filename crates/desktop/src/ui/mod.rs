pub mod api;
mod awake;
pub mod away;
pub mod book;
pub mod caption;
pub mod check;
pub mod cloud;
pub mod components;
pub mod design;
pub mod editor;
pub mod errors;
pub mod events;
pub mod ffmpeg;
#[cfg(test)]
mod fit_tests;
pub mod formats;
pub mod handoff;
pub mod history;
#[cfg(test)]
mod installing_tests;
pub mod lang;
#[cfg(test)]
mod language_tests;
#[cfg(feature = "appstore")]
mod legal;
pub mod license;
#[cfg(all(test, feature = "appstore"))]
mod store_tests;
/// Rendering every scene starves a test that counts frames on a 4-core CI runner.
#[cfg(test)]
pub(crate) static CPU_HEAVY: std::sync::RwLock<()> = std::sync::RwLock::new(());
pub mod marks;
pub mod modules;
mod nomodel;
pub mod normox;
#[cfg_attr(feature = "appstore", path = "offer_none.rs")]
pub mod offer;
pub mod onboarding;
pub mod parts;
pub mod photos;
pub mod playbar;
pub mod queue;
#[cfg_attr(not(feature = "receivers"), path = "receiver_none.rs")]
pub mod receiver;
pub mod receivers;
pub mod record;
pub mod redub;
pub mod refclip;
pub mod refmedia;
pub mod refusal;
pub mod relocate;
#[cfg(windows)]
pub mod seekstrip;
pub mod settings;
pub mod setuplog;
pub mod setuprun;
pub mod shell;
pub mod speak;
pub mod speed;
pub mod stats;
pub mod stress;
pub mod textbox;
pub mod theme;
pub mod train;
pub mod trash;
pub mod unsure;
#[cfg_attr(not(feature = "self-update"), path = "update_none.rs")]
pub mod update;
pub mod video;
pub mod voiceimport;
mod voicemodels;
pub mod voices;
pub mod winplace;

use crate::state::AppState;
use rune::{Cx, El, Key, KeyEvent, Tx};
use std::sync::OnceLock;

pub fn view(s: &AppState, cx: &mut Cx<AppState>) -> El {
    stats::count(&stats::VIEWS);
    cloud::chooser::next_frame(s);
    shell::view(s, cx)
}

/// Named states for headless snapshots (`--snap out.png --scene <name>`).
pub const SCENES: &[Scene] = &[
    ("record_picker", record::scene_picker),
    ("record_new_voice", record::scene_new_voice),
    ("record_files_hover", record::scene_files_hover),
    ("record_files_ask", record::scene_files_ask),
    ("record_files_working", record::scene_files_working),
    ("record_files_done", record::scene_files_done),
    ("record_own_text", record::scene_own_text),
    ("record_language_uk", record::scene_language_uk),
    ("record_language_menu", record::scene_language_menu),
    ("record_other_language", record::scene_other_language),
    ("record_session_uk", record::scene_session_uk),
    ("record_own_text_uk", record::scene_own_text_uk),
    ("record_recording", record::scene_recording),
    ("record_recording_loud", record::scene_recording_loud),
    ("record_saved", record::scene_notice_saved),
    ("record_saved_issues", record::scene_saved_with_issues),
    ("record_noise_removed", record::scene_noise_removed),
    ("record_rejected", record::scene_rejected),
    ("record_summary_ready", record::scene_summary_ready),
    ("record_quick_ready", record::scene_quick_ready),
    ("record_mic_picker", record::scene_mic_picker),
    ("record_mic_open", record::scene_mic_open),
    ("record_mic_warning", record::scene_mic_warning),
    ("record_import_drop", record::scene_import_drop),
    ("record_import_checking", record::scene_import_checking),
    ("record_import_saved", record::scene_import_saved),
    ("speak_idle", speak::scene_idle),
    ("speak_idle_long_name", speak::scene_idle_long_name),
    ("speak_typed", speak::scene_typed),
    ("speak_idle_queue", speak::scene_idle_queue),
    ("speak_paused_memory", speak::scene_paused_memory),
    ("speak_opened_item", speak::scene_opened_item),
    ("speak_language_uk", speak::scene_language_uk),
    ("speak_text_language", speak::scene_text_language),
    ("speak_language_uk_no_extension", speak::scene_language_uk_no_extension),
    ("speak_language_designed", speak::scene_language_designed),
    ("speak_language_designed_making", speak::scene_language_designed_making),
    ("speak_language_designed_no_dots", speak::scene_language_designed_no_dots),
    ("speak_language_designed_made", speak::scene_language_designed_made),
    ("speak_language_picker", speak::scene_language_picker),
    ("speak_models", speak::scene_models),
    ("speak_model_menu", speak::scene_model_menu),
    ("speak_model_unsupported", speak::scene_model_unsupported),
    ("speak_marks", speak::scene_marks),
    ("speak_normox", speak::scene_normox),
    ("speak_normox_downloading", speak::scene_normox_downloading),
    ("speak_normox_updating", speak::scene_normox_updating),
    ("speak_normox_menu", speak::scene_normox_menu),
    ("speak_normox_selected", speak::scene_normox_selected),
    ("speak_marks_menu", speak::scene_marks_menu),
    ("speak_marks_menu_voxcpm", speak::scene_marks_menu_voxcpm),
    ("speak_marks_menu_chatterbox", speak::scene_marks_menu_chatterbox),
    ("speak_guide", speak::scene_guide),
    ("speak_guide_uk", speak::scene_guide_uk),
    ("speak_accent_native", speak::scene_accent_native),
    ("speak_accent_own", speak::scene_accent_own),
    ("speak_accent_untrained", speak::scene_accent_untrained),
    ("speak_accent_zero_shot", speak::scene_accent_zero_shot),
    ("speak_accent_foreign_ref", speak::scene_accent_foreign_ref),
    ("speak_accent_foreign_ref_zero_shot", speak::scene_accent_foreign_ref_zero_shot),
    ("speak_accent_foreign_ref_trained", speak::scene_accent_foreign_ref_trained),
    ("speak_generating", speak::scene_generating),
    ("speak_generating_silent", speak::scene_generating_silent),
    ("speak_buffering", speak::scene_buffering),
    ("speak_preparing", speak::scene_preparing),
    ("speak_preparing_volume", speak::scene_preparing_volume),
    ("speak_done", speak::scene_done),
    ("speak_history", speak::scene_history),
    ("speak_parts", parts::scene),
    ("speak_parts_making", parts::scene_making),
    ("speak_parts_takes", parts::scene_takes),
    ("speak_parts_take_delete", parts::scene_take_delete),
    ("speak_parts_playing", parts::scene_playing),
    ("speak_parts_paused", parts::scene_paused),
    ("speak_parts_long", parts::scene_long),
    ("speak_parts_new_takes", parts::scene_new_takes),
    ("speak_parts_closed_making", parts::scene_closed_making),
    ("speak_parts_personal_takes", parts::scene_personal_takes),
    ("speak_parts_voice_changed", parts::scene_voice_changed),
    ("speak_parts_cannot_make", parts::scene_cannot_make),
    ("speak_parts_unsaid", parts::scene_unsaid),
    ("speak_parts_origin", parts::scene_origin),
    ("speak_parts_saving", parts::scene_saving),
    ("speak_parts_save_question", parts::scene_save_question),
    ("speak_parts_saved", parts::scene_saved),
    ("queue_parts", parts::scene_queue),
    ("queue_parts_waits", parts::scene_queue_waits),
    ("speak_trash_confirm", speak::scene_trash_confirm),
    ("speak_toast_long", speak::scene_toast_long),
    ("speak_error", speak::scene_error),
    ("speak_export_menu", speak::scene_export_menu),
    ("speak_export_video", speak::scene_export_video),
    ("speak_output_menu", speak::scene_output_menu),
    ("speak_no_voice", speak::scene_no_voice),
    ("engine_starting", speak::scene_engine_starting),
    ("engine_stopped", speak::scene_engine_stopped),
    ("engine_models_missing", speak::scene_engine_models_missing),
    ("engine_model_failed", speak::scene_engine_model_failed),
    ("language_menu", shell::scene_language_menu),
];

type Scene = (&'static str, fn(&mut AppState));

/// What `check` returns for each scene, in the scenes' order, made on every processor core.
#[cfg(test)]
fn each_scene(check: impl Fn(&'static str, fn(&mut AppState)) -> Vec<String> + Sync) -> Vec<String> {
    let scenes = all_scenes();
    let next = std::sync::atomic::AtomicUsize::new(0);
    let work = || {
        let mut done = Vec::new();
        while let Some(&(name, apply)) = scenes.get(next.fetch_add(1, std::sync::atomic::Ordering::Relaxed)) {
            done.push((name, check(name, apply)));
        }
        done
    };
    let threads = std::thread::available_parallelism().map_or(1, |n| n.get());
    let mut found: Vec<_> = std::thread::scope(|scope| {
        let threads: Vec<_> = (0..threads).map(|_| scope.spawn(work)).collect();
        threads.into_iter().flat_map(|t| t.join().unwrap()).collect()
    });
    found.sort_by_key(|(name, _)| scenes.iter().position(|(scene, _)| scene == name));
    found.into_iter().flat_map(|(_, lines)| lines).collect()
}

pub fn all_scenes() -> &'static [Scene] {
    static ALL: OnceLock<Vec<Scene>> = OnceLock::new();
    ALL.get_or_init(|| {
        let mut all: Vec<Scene> = SCENES.to_vec();
        all.extend_from_slice(caption::scenes());
        all.extend_from_slice(onboarding::scenes());
        all.extend_from_slice(voices::scenes());
        all.extend_from_slice(voiceimport::scenes());
        all.extend_from_slice(refclip::scenes());
        all.extend_from_slice(refmedia::scenes());
        all.extend_from_slice(train::scenes());
        all.extend_from_slice(redub::scenes());
        all.extend_from_slice(playbar::scenes());
        all.extend_from_slice(book::scenes());
        all.extend_from_slice(update::scenes());
        all.extend_from_slice(settings::scenes());
        if cfg!(feature = "receivers") {
            all.extend_from_slice(receivers::scenes());
        }
        all.extend_from_slice(design::scenes());
        all.extend_from_slice(queue::view::scenes());
        all.extend_from_slice(license::scenes());
        all.extend_from_slice(cloud::scenes());
        all.extend_from_slice(nomodel::scenes());
        #[cfg(feature = "appstore")]
        all.extend_from_slice(license::STORE_SCENES);
        all.extend_from_slice(check::scenes());
        all.extend_from_slice(offer::scenes());
        all.extend_from_slice(receiver::scenes());
        if !crate::flavor::APP_STORE {
            all.extend_from_slice(relocate::scenes());
        }
        all
    })
}

pub fn on_focus(s: &mut AppState, focused: bool, tx: &mut Tx) {
    if focused {
        receiver::on_focus(s);
    }
    if focused && onboarding::on_focus(s) {
        // `settle` starts the engine of a start that found its folder.
        tx.wake_at(s.shell.now);
    }
}

/// F11, or Control+Command+F on a Mac, where the system has F11.
fn full_screen_key(ev: &KeyEvent) -> bool {
    match &ev.key {
        Key::Text(said) => cfg!(target_os = "macos") && ev.mods.ctrl && ev.mods.cmd && said.eq_ignore_ascii_case("f"),
        key => cfg!(not(target_os = "macos")) && *key == Key::Function(11) && ev.mods == rune::Mods::default(),
    }
}

/// Each screen gets a chance in turn; the first to take the key wins.
pub fn on_key(s: &mut AppState, ev: &KeyEvent, tx: &mut Tx) -> bool {
    if full_screen_key(ev) {
        if !tx.key_repeat() {
            tx.toggle_full_screen();
        }
        return true;
    }
    !receiver::on(s)
        && (record::on_key(s, ev, tx)
            || speak::on_key(s, ev, tx)
            || editor::on_key(s, ev, tx)
            || playbar::on_window_key(s, ev, tx))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_full_screen_key_is_the_one_of_the_system() {
        let press = |key: Key, ctrl: bool, cmd: bool| {
            let mods = rune::Mods { ctrl, cmd, ..Default::default() };
            full_screen_key(&KeyEvent { key, mods })
        };
        let mac = cfg!(target_os = "macos");
        assert_eq!(press(Key::Function(11), false, false), !mac);
        assert_eq!(press(Key::Text("f".into()), true, true), mac);
        assert!(!press(Key::Function(11), true, false));
        assert!(!press(Key::Text("f".into()), false, false));
    }
}
