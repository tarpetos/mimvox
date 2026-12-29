//! The voice models the app knows of: the installed ones, and those the engine describes because they are not.

use super::cloud::{self, Kind};
use super::setuprun;
use crate::engine::protocol::{MissingModel, SpeechModel};
use crate::i18n::{t, tf};
use crate::state::{AppState, Screen};

#[derive(Clone, Copy)]
pub(super) enum Known<'a> {
    Installed(&'a SpeechModel),
    Missing(&'a MissingModel),
}

impl<'a> Known<'a> {
    pub fn name(self) -> &'a str {
        match self {
            Known::Installed(model) => &model.name,
            Known::Missing(model) => &model.name,
        }
    }

    pub fn languages(self) -> &'a [String] {
        match self {
            Known::Installed(model) => &model.languages,
            Known::Missing(model) => &model.languages,
        }
    }

    pub fn speaks(self, code: &str) -> bool {
        self.languages().iter().any(|l| l == code)
    }

    /// Every voice-cloning model takes the speed marks; only the others are its styles.
    pub fn marks(self) -> Vec<String> {
        match self {
            Known::Installed(model) => model.marks.clone(),
            Known::Missing(model) => {
                model.styles.iter().cloned().chain(super::marks::SPEEDS.map(String::from)).collect()
            }
        }
    }

    pub fn clarity(self, code: &str) -> Option<&'a str> {
        match self {
            Known::Installed(model) => model.quality.get(code).map(String::as_str),
            Known::Missing(_) => None,
        }
    }

    /// ZONOS3-Mini takes only the timbre from the reference clip, and reads every language with its own accent.
    pub fn copies_accent(self) -> bool {
        match self {
            Known::Installed(model) => model.id != "zonos",
            Known::Missing(model) => model.copies_accent,
        }
    }
}

pub(super) fn known<'a>(s: &'a AppState, id: &str) -> Option<Known<'a>> {
    let installed = s.shell.speech_models.iter().find(|m| m.id == id).map(Known::Installed);
    installed.or_else(|| missing(s, id).map(Known::Missing))
}

/// The model, when it is not installed here. The engine also describes those that this build of the app does not have.
pub(super) fn missing<'a>(s: &'a AppState, id: &str) -> Option<&'a MissingModel> {
    let is_installed = s.shell.speech_models.iter().any(|m| m.id == id);
    let is_ours = !is_installed && setuprun::component(id).is_some();
    s.shell.speech_models_missing.iter().find(|m| m.id == id && is_ours)
}

/// Few computers can run it, so it is sold only at a price of its own.
pub(super) fn is_special(s: &AppState, id: &str) -> bool {
    setuprun::SPECIAL_HARDWARE.contains(&id) || missing(s, id).is_some_and(|m| m.needs.is_some())
}

/// The models that a menu lists after the installed ones: those that few computers can run, and the chosen one.
pub(super) fn listed(s: &AppState) -> impl Iterator<Item = &MissingModel> {
    let is_listed = |m: &&MissingModel| (m.needs.is_some() || m.id == s.speak.model) && missing(s, &m.id).is_some();
    s.shell.speech_models_missing.iter().filter(is_listed)
}

/// What the shown Model menu is for, as the cloud sells it. It makes no dubs with a model of [`listed`].
fn kind(s: &AppState) -> Option<Kind> {
    match s.screen {
        Screen::Redub => None,
        Screen::Speak if s.book.shown => Some(Kind::Book),
        _ => Some(Kind::Speak),
    }
}

/// What the row of a model that is not installed says, `Err` when it cannot be picked.
pub(super) fn state(s: &AppState, model: &MissingModel) -> Result<String, String> {
    let kind = kind(s);
    if kind.is_some_and(|kind| cloud::sells(s, kind, &model.id)) {
        return Ok(if model.fits { t("speak.model_cloud_missing") } else { t("speak.model_cloud_unfit") });
    }
    let here = if model.fits { not_installed(model) } else { t("speak.model_unfit") };
    let cloud = kind.and_then(|_| cloud::why_not_sold(s));
    Err(std::iter::once(here).chain(cloud).collect::<Vec<_>>().join(" "))
}

fn not_installed(model: &MissingModel) -> String {
    tf("book.model_missing", &[("model", &model.name)])
}

/// Why Auto reads `code` in place of the chosen model. A model that this build of the app does not have is not named.
pub(super) fn why_auto(s: &AppState, code: &str) -> Option<String> {
    let id = &s.speak.model;
    if let Some(model) = known(s, id) {
        return Some(tf("speak.model_unsupported", &[("model", &model.name()), ("lang", &super::lang::name(code))]));
    }
    setuprun::component(id).map(|_| tf("speak.model_gone", &[("model", &super::speak::model_label(s, id))]))
}

/// Why this computer cannot read with the model.
pub(super) fn not_here(s: &AppState, id: &str) -> Option<String> {
    let model = missing(s, id)?;
    Some(if model.fits { not_installed(model) } else { tf("speak.model_needs_h100", &[("model", &model.name)]) })
}

/// [`not_here`] with what the user can do.
pub(super) fn refusal(why: &str, has_cloud: bool) -> String {
    let next = if has_cloud { t("speak.model_send_or_choose") } else { t("speak.model_choose") };
    format!("{why} {next}")
}

/// Asks for the prices that decide whether such a model can be picked.
pub(super) fn menu_opened(s: &mut AppState) {
    if listed(s).next().is_some() {
        cloud::ask_prices(s);
    }
}

/// Why the job's row of the queue cannot be made here.
pub(super) fn row_lacks(s: &AppState, kind: super::queue::Kind, model: &str) -> Option<String> {
    use super::queue::Kind as Row;
    let sold = match kind {
        Row::Speak => Kind::Speak,
        Row::Book => Kind::Book,
        Row::Dub => Kind::Dub,
        _ => return None,
    };
    let why = not_here(s, model)?;
    let has_cloud = cloud::sells(s, sold, model);
    Some(if has_cloud || kind == Row::Speak { refusal(&why, has_cloud) } else { why })
}

/// A model that few computers can run, which this one cannot.
pub(super) fn demo_missing(s: &mut AppState) {
    use crate::engine::protocol::ModelNeeds;
    s.shell.speech_models_missing = vec![MissingModel {
        id: "zonos_small".into(),
        name: "ZONOS3-Small".into(),
        languages: ["ar", "de", "en", "pl", "uk"].map(String::from).to_vec(),
        styles: Vec::new(),
        copies_accent: true,
        needs: Some(ModelNeeds { os: "linux".into(), card_gb: 40.0, disk_gb: 69.0 }),
        fits: false,
    }];
}

#[cfg(test)]
mod tests {
    #[cfg(not(feature = "appstore"))]
    use super::super::licence;
    use super::super::speak;
    use super::*;
    use crate::i18n::{Lang, set_for_thread};

    fn small_missing() -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        speak::scene_model_menu(&mut s);
        demo_missing(&mut s);
        s.speak.model = "zonos_small".into();
        s
    }

    #[cfg(feature = "appstore")]
    #[test]
    fn the_app_store_build_leaves_out_what_it_cannot_install() {
        let mut s = small_missing();
        cloud::demo(&mut s);
        assert!(known(&s, "zonos_small").is_none() && listed(&s).next().is_none());
        assert_eq!(not_here(&s, "zonos_small"), None);
        assert_eq!(row_lacks(&s, super::super::queue::Kind::Speak, "zonos_small"), None);
        let texts = super::super::language_tests::texts(s);
        assert!(!texts.iter().any(|text| text.contains("ZONOS3-Small") || text.contains("H100")), "{texts:?}");
    }

    #[cfg(not(feature = "appstore"))]
    fn said(s: &AppState) -> Result<String, String> {
        state(s, missing(s, "zonos_small").unwrap())
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_row_says_what_the_user_can_do_about_the_model() {
        const UNFIT: &str = "This computer cannot run it.";
        let mut s = small_missing();
        cloud::demo(&mut s);
        assert_eq!(said(&s), Ok("Made in the cloud: this computer cannot run it.".into()));
        s.shell.speech_models_missing[0].fits = true;
        assert_eq!(said(&s), Ok("Made in the cloud: it is not installed on this computer.".into()));
        s.shell.speech_models_missing[0].fits = false;

        s.screen = Screen::Redub;
        assert_eq!(said(&s), Err(UNFIT.into()), "Edit has no cloud for it");
        s.screen = Screen::Speak;
        licence::demo(&mut s, true, false);
        assert_eq!(said(&s), Err(format!("{UNFIT} The cloud works in Commercial mode only.")));
        licence::demo_none(&mut s);
        assert_eq!(said(&s), Err(format!("{UNFIT} With a commercial licence, the cloud can make it.")));
        cloud::demo_closed(&mut s);
        assert_eq!(said(&s), Err(UNFIT.into()));
        s.shell.speech_models_missing[0].fits = true;
        assert_eq!(said(&s), Err("ZONOS3-Small is not installed. Install it in Settings > Modules.".into()));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_general_price_is_not_for_a_model_that_few_computers_can_run() {
        let mut s = small_missing();
        cloud::demo(&mut s);
        let general = |s: &mut AppState| {
            let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
            rows.retain(|row| row.model != "zonos_small");
            for row in rows {
                row.model.clear();
            }
        };
        assert!(!cloud::offers(&s, Kind::Speak, "zonos_small", &[5_000]).is_empty());
        assert!(cloud::offers(&s, Kind::Dub, "zonos_small", &[5_000]).is_empty());
        general(&mut s);
        assert!(cloud::offers(&s, Kind::Speak, "zonos_small", &[5_000]).is_empty());
        assert!(!cloud::offers(&s, Kind::Speak, "zonos", &[5_000]).is_empty());
        assert!(said(&s).is_err());
        s.shell.speech_models_missing.clear();
        assert!(cloud::offers(&s, Kind::Speak, "zonos_small", &[5_000]).is_empty(), "also once it is installed");
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn without_the_cloud_no_text_speaks_of_it() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for has_menu in [false, true] {
            let mut s = small_missing();
            cloud::demo_closed(&mut s);
            s.speak.model_menu = has_menu;
            let texts = super::super::language_tests::texts(s);
            assert!(texts.iter().any(|text| text.contains("H100")), "{texts:?}");
            assert!(!texts.iter().any(|text| text.to_lowercase().contains("cloud")), "{texts:?}");
        }
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_model_that_nothing_describes_gives_auto_with_a_note() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = small_missing();
        s.shell.speech_models_missing.clear();
        s.speak.model_menu = false;
        let texts = super::super::language_tests::texts(s);
        let note = "ZONOS3-Small cannot be used here now: Auto reads the text.";
        assert!(texts.iter().any(|text| text == note), "{texts:?}");
    }
}
