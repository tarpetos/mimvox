//! A computer without a voice model that its mode allows: the ways to make speech all the same.

use super::components::{Button, glass_card, icon_el, icons};
use super::setuprun::{self, SPECIAL_HARDWARE, SPEECH_MODELS};
use super::theme::{Palette, ty};
use super::{away::pack, cloud, license, modules, settings, speak, voicemodels};
use crate::i18n::{grouped, t, tf};
use crate::state::{AppState, Screen};
use rune::{El, col, row, text};

/// What a screen makes, for what the cloud does not do of it.
#[derive(Clone, Copy, PartialEq)]
pub(super) enum Work {
    Speech,
    Book,
    Dub,
    /// Only a voice model on this computer does it.
    Here,
}

/// True once the engine has told its parts: none of them is a voice model for this mode. Never where the cloud does not
/// exist, as setup always installs one there.
pub(super) fn is_on(s: &AppState) -> bool {
    let is_here = |id: &&str| speak::usable(s, id) && modules::status(s, id) == modules::Status::On;
    cloud::exists(s) && s.shell.components.is_some() && !SPEECH_MODELS.iter().any(is_here)
}

/// Why the cloud makes the speech: no voice model is here, or none that Commercial mode allows.
pub(super) fn cloud_makes(s: &AppState) -> String {
    let is_barred = |id: &&str| !speak::usable(s, id) && modules::status(s, id) == modules::Status::On;
    if SPEECH_MODELS.iter().any(is_barred) {
        return t("no_model.cloud_makes_commercial");
    }
    t("no_model.cloud_makes")
}

/// Why this computer does not read `code`, where nothing else says it.
pub(super) fn not_here(s: &AppState, code: &str) -> Option<voicemodels::NotHere> {
    let is_stuck = is_on(s) && !cloud::usable(s) && !voicemodels::reads_here(s, code);
    is_stuck.then(|| voicemodels::NotHere::only(t("no_model.choose")))
}

pub(super) fn shows_sizes(s: &AppState) -> bool {
    is_on(s) && matches!(s.screen, Screen::Speak | Screen::Redub)
}

/// The model to install first: one that is being installed or is turned off, else the one that speaks `code` best.
fn best(s: &AppState, code: &str) -> &'static str {
    let may = |id: &&&str| speak::usable(s, id) && !SPECIAL_HARDWARE.contains(*id);
    let rank = |id: &&&str| {
        let is_begun = s.setup.adding.as_deref() == Some(**id) || setuprun::turned_off(s, id);
        let model = voicemodels::known(s, id);
        let clarity = match model.and_then(|model| model.clarity(code)) {
            _ if is_begun => 0,
            Some("good") => 1,
            Some("fair") => 2,
            // The engine does not describe OmniVoice, which speaks the most languages.
            None if model.is_none() => 1,
            _ if model.is_some_and(|model| model.speaks(code)) => 3,
            _ => 4,
        };
        (clarity, SPEECH_MODELS.iter().position(|known| known == *id))
    };
    SPEECH_MODELS.iter().filter(may).min_by_key(rank).copied().unwrap_or("omnivoice")
}

/// The two ways while the cloud may not be used, or a line about what it does not make. `None` while a model is here.
pub(super) fn ways(s: &AppState, p: Palette, work: Work, code: &str) -> Option<El> {
    if !is_on(s) || voicemodels::reads_here(s, code) {
        return None;
    }
    let id = best(s, code);
    let install = || setuprun::install_card(s, p, id, &t("no_model.free"));
    if work == Work::Here {
        let said = text(t("no_model.only_here")).font(ty::LABEL).color(p.text).wrap();
        return Some(col().key("no-model").w_full().gap(8.0).child(said).child(install()));
    }
    if cloud::usable(s) {
        let name = setuprun::component(id).map_or_else(|| id.to_owned(), setuprun::Component::label);
        let install = tf("no_model.install_for", &[("model", &name)]);
        let said = format!("{} {} {install}", cloud_makes(s), limits(work));
        return Some(setuprun::install_line_says(s, p, id, &t("no_model.speech_here"), Some(said)));
    }
    let others = Button::new(t("no_model.others")).ghost().small().key("no-model-others");
    let head = row()
        .w_full()
        .gap(12.0)
        .center_y()
        .child(text(t("no_model.title")).font(ty::LABEL).color(p.text).grow(1.0).min_w(0.0).wrap())
        .child(others.on_press_tx(settings::open_modules).build(p));
    Some(col().key("no-model").w_full().gap(8.0).child(head).child(install()).child(cloud_card(s, p, work)))
}

fn limits(work: Work) -> String {
    let n = grouped(pack::MIN_PART as u64);
    match work {
        Work::Speech | Work::Here => tf("no_model.limits_speech", &[("n", &n)]),
        Work::Book => tf("no_model.limits_book", &[("n", &n)]),
        Work::Dub => t("no_model.limits_dub"),
    }
}

/// The cloud as a way to make speech, for the screens and for Settings > Modules.
pub(super) fn cloud_card(s: &AppState, p: Palette, work: Work) -> El {
    let has_license = license::number(s).is_some();
    let what = if has_license { t("no_model.cloud_mode") } else { t("no_model.cloud_license") };
    let about = format!("{what} {}", limits(work));
    let info = col()
        .grow(1.0)
        .min_w(260.0)
        .gap(4.0)
        .child(text(t("no_model.cloud_title")).font(ty::LABEL).color(p.text))
        .child(text(about).font(ty::CAPTION).color(p.text_dim).wrap());
    let said = row().w_full().gap(12.0).center_y().child(icon_el(&icons::COIN, 16.0, p.accent));
    let said = said.child(row().grow(1.0).min_w(0.0).flex_wrap().gap(10.0).center_y().child(info));
    glass_card(p).key("no-model-cloud").w_full().px(14.0).py(12.0).gap(10.0).child(said).children(license::way(s, p))
}

/// As the engine tells a computer without a voice model.
fn demo(s: &mut AppState, mode: fn(&mut AppState)) {
    use super::shell::EngineStatus;
    use crate::engine::protocol::MissingModel;
    speak::demo_models(s);
    mode(s);
    s.shell.components = Some(["speech", "training", "translation", "music_removal"].map(str::to_owned).into());
    let missing = |m: crate::engine::protocol::SpeechModel| MissingModel {
        id: m.id,
        name: m.name,
        languages: m.languages,
        styles: Vec::new(),
        copies_accent: true,
        quality: m.quality,
        needs: None,
        fits: true,
    };
    let models = std::mem::take(&mut s.shell.speech_models);
    s.shell.speech_models_missing = models.into_iter().filter(|m| m.id != "omnivoice").map(missing).collect();
    let device = Some("CPU".into());
    s.shell.set_engine(EngineStatus::Ready { device, tts: Some("missing".into()), rvc: Some("ready".into()) });
    s.setup.sizes =
        [("omnivoice", 3.3), ("voxcpm", 6.9), ("chatterbox", 3.9), ("zonos", 3.7), ("dots", 6.1), ("qwen", 5.2)]
            .map(|(id, gb)| (id.to_owned(), gb))
            .into();
}

fn in_personal(s: &mut AppState) {
    cloud::demo(s);
    license::demo(s, true, false);
}

fn scene_speak(s: &mut AppState, mode: fn(&mut AppState)) {
    speak::scene_typed(s);
    demo(s, mode);
}

fn scene_cloud(s: &mut AppState) {
    speak::scene_where_menu(s);
    demo(s, cloud::demo);
    s.speak.chooser.choosing = false;
    speak::follow_place(s);
}

fn scene_book(s: &mut AppState, mode: fn(&mut AppState)) {
    super::book::scene_imported(s);
    demo(s, mode);
}

fn scene_book_cloud(s: &mut AppState) {
    super::book::scene_for_cloud(s);
    demo(s, cloud::demo);
    s.book.chooser.choosing = false;
}

fn scene_redub(s: &mut AppState, scene: fn(&mut AppState)) {
    scene(s);
    demo(s, cloud::demo_open);
}

fn scene_design(s: &mut AppState) {
    speak::scene_typed(s);
    demo(s, cloud::demo_open);
    s.screen = Screen::Design;
}

fn scene_modules(s: &mut AppState, mode: fn(&mut AppState)) {
    settings::scene_modules(s);
    demo(s, mode);
}

fn scene_last_model(s: &mut AppState) {
    scene_modules(s, in_personal);
    s.shell.components.get_or_insert_default().push("omnivoice".into());
    if let super::shell::EngineStatus::Ready { tts, .. } = &mut s.shell.engine {
        *tts = Some("ready".into());
    }
}

pub(super) fn scenes() -> &'static [super::Scene] {
    &[
        ("speak-no-model", |s| scene_speak(s, cloud::demo_open)),
        ("speak-no-model-personal", |s| scene_speak(s, in_personal)),
        ("speak-no-model-short", |s| scene_speak(s, cloud::demo)),
        ("speak-no-model-cloud", scene_cloud),
        ("book-no-model", |s| scene_book(s, cloud::demo_open)),
        ("book-no-model-cloud", scene_book_cloud),
        ("redub-no-model", |s| scene_redub(s, super::redub::scene_dub_ready)),
        ("redub-no-model-respeak", |s| scene_redub(s, super::redub::scene_transcript)),
        ("design-no-model", scene_design),
        ("settings-no-model", |s| scene_modules(s, cloud::demo_open)),
        ("settings-no-model-license", |s| scene_modules(s, in_personal)),
        ("settings-no-model-cloud", |s| scene_modules(s, cloud::demo)),
        ("settings-last-model", scene_last_model),
    ]
}
#[cfg(all(test, not(feature = "appstore")))]
mod tests {
    use super::super::shell;
    use super::*;
    use crate::i18n::{Lang, set_for_thread};

    type Runtime = rune::Runtime<AppState>;

    fn shown(scene: &str, change: impl Fn(&mut AppState)) -> Runtime {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        scenes().iter().find(|(name, _)| *name == scene).expect(scene).1(&mut s);
        change(&mut s);
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, super::super::view, (1320.0, 1600.0), rune::Env::new(true, 1.0), text);
        rt.frame(0.0);
        rt
    }

    fn has(rt: &Runtime, key: &str) -> bool {
        rt.elements().iter().any(|e| e.key.as_deref() == Some(key))
    }

    #[test]
    fn without_a_license_and_in_personal_mode_both_ways_are_offered() {
        for scene in ["speak-no-model", "speak-no-model-personal", "book-no-model", "redub-no-model"] {
            let rt = shown(scene, |_| ());
            assert!(has(&rt, "install-omnivoice") && has(&rt, "license-way"), "{scene}");
        }
        let mut rt = shown("speak-no-model", |_| ());
        assert!(has(&rt, "license-way-load"));
        rt.click("generate");
        assert_eq!(rt.state.shell.toasts.last().map(|said| said.text.clone()), Some(t("no_model.choose")));
        assert!(rt.state.queue.items.is_empty());
        assert!(!license::is_buying(&rt.state));
        rt.click("license-way");
        assert!(license::is_buying(&rt.state));
    }

    #[test]
    fn a_lost_license_brings_the_two_ways_back() {
        let rt = shown("speak-no-model-cloud", license::demo_lost_here);
        assert!(has(&rt, "install-omnivoice") && has(&rt, "license-way"));
    }

    #[test]
    fn in_commercial_mode_the_cloud_is_chosen_and_a_line_offers_a_model_it_may_use() {
        let rt = shown("speak-no-model-cloud", |_| ());
        assert!(!has(&rt, "no-model") && has(&rt, "install-line-voxcpm"));
        assert_ne!(rt.state.speak.chooser.place(), super::super::away::Where::Here);
    }

    #[test]
    fn a_model_that_commercial_mode_forbids_is_not_called_missing() {
        for (is_installed, said) in [(false, "no_model.cloud_makes"), (true, "no_model.cloud_makes_commercial")] {
            for scene in ["settings-no-model-cloud", "speak-no-model-cloud"] {
                let rt = shown(scene, |s| {
                    let parts = s.shell.components.get_or_insert_default();
                    parts.extend(is_installed.then(|| "omnivoice".to_owned()));
                });
                assert!(is_on(&rt.state) && shell::engine_details(&rt.state).0 == t(said), "{scene} {is_installed}");
                let texts = super::super::language_tests::texts(rt.state);
                assert!(texts.iter().any(|text| text.starts_with(&t(said))), "{scene} {is_installed}");
            }
        }
    }

    #[test]
    fn what_the_cloud_does_not_do_has_one_way() {
        let rt = shown("redub-no-model-respeak", |_| ());
        assert!(has(&rt, "install-omnivoice") && !has(&rt, "license-way"));
        assert!(super::super::language_tests::texts(rt.state).contains(&t("no_model.only_here")));
        let rt = shown("design-no-model", |_| ());
        assert!(super::super::language_tests::texts(rt.state).contains(&t("no_model.design")));
    }

    #[test]
    fn a_book_makes_no_new_voice_without_a_model() {
        set_for_thread(Lang::En);
        for scene in [scene_book_cloud, |s: &mut AppState| scene_book(s, cloud::demo_open)] {
            let mut s = AppState::default();
            scene(&mut s);
            assert_eq!(super::super::book::generate_blocker(&s), Some(t("no_model.new_voice")));
        }
    }

    #[test]
    fn where_the_cloud_does_not_exist_nothing_changes() {
        for (name, scene) in scenes() {
            let mut s = AppState::default();
            scene(&mut s);
            cloud::demo_closed(&mut s);
            assert!(!is_on(&s) && ways(&s, Palette::new(), Work::Speech, "en").is_none(), "{name}");
            if *name != "settings-last-model" {
                assert_eq!(shell::engine_look(&s).label, t("engine.models_missing"), "{name}");
            }
        }
    }

    #[test]
    fn a_model_turned_off_or_being_installed_comes_first() {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene_speak(&mut s, cloud::demo_open);
        assert_eq!(best(&s, "en"), "omnivoice");
        s.shell.components_off = vec!["zonos".into()];
        assert_eq!(best(&s, "en"), "zonos");
        s.shell.components_off.clear();
        s.setup.adding = Some("dots".into());
        assert_eq!(best(&s, "en"), "dots");
    }

    #[test]
    fn a_build_that_knows_no_license_has_no_cloud_to_offer() {
        let mut s = AppState::default();
        scene_speak(&mut s, cloud::demo_open);
        assert!(is_on(&s));
        license::without_key(&mut s);
        assert!(!is_on(&s));
    }
}
