//! The voice models the app knows of: the installed ones, and those the engine describes because they are not.

use super::cloud::{self, Kind};
use super::{license, setuprun};
use crate::engine::protocol::{MissingModel, SpeechModel};
use crate::i18n::{t, tf};
use crate::state::{AppState, Screen};

#[derive(Clone, Copy)]
pub(super) enum Known<'a> {
    Installed(&'a SpeechModel),
    Missing(&'a MissingModel),
}

impl<'a> Known<'a> {
    pub fn id(self) -> &'a str {
        match self {
            Known::Installed(model) => &model.id,
            Known::Missing(model) => &model.id,
        }
    }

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
            Known::Missing(model) => model.quality.get(code).map(String::as_str),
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

/// The model chosen for this computer, when it is installed.
pub(super) fn chosen(s: &AppState) -> Option<Known<'_>> {
    known(s, &s.speak.model).filter(|model| matches!(model, Known::Installed(_)))
}

/// The model, when it is not installed here. The engine also describes those that this build of the app does not have.
pub(super) fn missing<'a>(s: &'a AppState, id: &str) -> Option<&'a MissingModel> {
    let is_installed = s.shell.speech_models.iter().any(|m| m.id == id);
    let is_ours = !is_installed && setuprun::component(id).is_some();
    s.shell.speech_models_missing.iter().find(|m| m.id == id && is_ours)
}

/// The engine says that this computer cannot run the model.
pub(super) fn cannot_run(s: &AppState, id: &str) -> bool {
    missing(s, id).is_some_and(|model| !model.fits)
}

/// This computer cannot run a part that is not installed: the engine says so, or setup before there is an engine.
pub(super) fn cannot_install(s: &AppState, id: &str) -> bool {
    let told = s.shell.speech_models_missing.iter().find(|model| model.id == id).map(|model| !model.fits);
    super::modules::status(s, id) == super::modules::Status::Missing
        && told.unwrap_or_else(|| s.setup.cannot_run.iter().any(|part| part == id))
}

pub(super) fn why_not_installed(s: &AppState, id: &str) -> Option<String> {
    cannot_install(s, id).then(|| unfit(s, Some(Kind::Speak), id))
}

fn unfit(s: &AppState, kind: Option<Kind>, id: &str) -> String {
    let cloud = (cloud::exists(s) && is_of_cloud(s, kind, id)).then(|| t("speak.model_cloud_runs"));
    std::iter::once(t("speak.model_unfit")).chain(cloud).collect::<Vec<_>>().join(" ")
}

/// The cloud makes this kind with the model, as far as is known.
fn is_of_cloud(s: &AppState, kind: Option<Kind>, id: &str) -> bool {
    kind.is_some_and(|kind| makes(s, kind, id) && (!cloud::usable(s) || cloud::may_sell(s, kind, id)))
}

/// The cloud's models for what the screen makes, the cheapest first; while it takes no job, those it may ever have.
pub(super) fn of_cloud(s: &AppState) -> Vec<Known<'_>> {
    kind(s).map_or_else(Vec::new, |kind| of_cloud_for(s, kind))
}

fn of_cloud_for(s: &AppState, kind: Kind) -> Vec<Known<'_>> {
    if !cloud::is_shown(s) {
        return Vec::new();
    }
    let is_sold = |id: &str| {
        if cloud::usable(s) { cloud::may_sell(s, kind, id) } else { license::allowed(id) && makes(s, kind, id) }
    };
    let missing = s.shell.speech_models_missing.iter().filter(|m| missing(s, &m.id).is_some()).map(Known::Missing);
    let all = s.shell.speech_models.iter().map(Known::Installed).chain(missing);
    let mut models: Vec<_> = all.filter(|model| is_sold(model.id())).collect();
    models.sort_by_key(|model| cloud::cost(s, kind, model.id()));
    models
}

/// The model that the cloud reads with.
#[derive(Clone, Copy)]
pub(super) struct Pick<'a> {
    pub id: &'a str,
    pub is_auto: bool,
}

/// The cheapest of the cloud's models that speak `code` best. One that is not tested in it comes after all that are.
pub(super) fn cloud_auto<'a>(s: &'a AppState, code: &str) -> Option<&'a str> {
    cloud_auto_for(s, kind(s)?, code)
}

/// [`cloud_auto`] for what another screen makes.
pub(super) fn cloud_auto_for<'a>(s: &'a AppState, kind: Kind, code: &str) -> Option<&'a str> {
    let rank = |model: &Known| match model.clarity(code) {
        Some("good") => 0,
        Some("fair") => 1,
        Some(_) => 2,
        None => 3,
    };
    let best = || of_cloud_for(s, kind).into_iter().filter(|model| model.speaks(code)).min_by_key(rank).map(Known::id);
    for_ukrainian_dub(s, kind, code).or_else(best)
}

/// dots.tts, where the cloud has it: ZONOS3-Mini slips into a Russian accent on the short Ukrainian lines of a dub.
pub(super) fn for_ukrainian_dub<'a>(s: &'a AppState, kind: Kind, code: &str) -> Option<&'a str> {
    if kind != Kind::Dub || code != "uk" {
        return None;
    }
    of_cloud_for(s, kind).into_iter().find(|model| model.id() == "dots" && model.speaks(code)).map(Known::id)
}

/// What the cloud would read `code` with: the chosen model, else [`cloud_auto`].
pub(super) fn cloud_pick<'a>(s: &'a AppState, code: &str) -> Option<Pick<'a>> {
    let is_chosen = |model: &Known| model.id() == s.speak.cloud_model && model.speaks(code);
    let chosen = of_cloud(s).into_iter().find(is_chosen).map(|model| Pick { id: model.id(), is_auto: false });
    chosen.or_else(|| Some(Pick { id: cloud_auto(s, code)?, is_auto: true }))
}

pub(super) fn is_sold(s: &AppState, id: &str) -> bool {
    kind(s).is_some_and(|kind| cloud::may_sell(s, kind, id))
}

/// [`cloud_pick`] while the cloud reads: it is chosen, or this computer cannot.
pub(super) fn in_cloud<'a>(s: &'a AppState, code: &str) -> Option<Pick<'a>> {
    let is_there = cloud::usable(s) && (s.speak.in_cloud || !reads_here(s, code));
    is_there.then(|| cloud_pick(s, code))?
}

/// A model on this computer may read `code` in this mode.
pub(super) fn reads_here(s: &AppState, code: &str) -> bool {
    let may_read = |m: &SpeechModel| super::speak::usable(s, &m.id) && m.languages.iter().any(|l| l == code);
    s.shell.speech_models.iter().any(may_read)
        || super::speak::usable(s, "holos") && super::speak::holos_speaks(s, code)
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

/// The cloud's machines for the models that few computers can run make no dubs.
pub(super) fn makes(s: &AppState, kind: Kind, id: &str) -> bool {
    kind != Kind::Dub || !is_special(s, id)
}

/// What the shown Model menu is for, as the cloud sells it.
pub(super) fn kind(s: &AppState) -> Option<Kind> {
    match s.screen {
        Screen::Redub => super::redub::may_go(s).then_some(Kind::Dub),
        Screen::Speak if s.book.shown => Some(Kind::Book),
        _ => Some(Kind::Speak),
    }
}

/// What the row of a model that is not installed says, `Err` when it cannot be picked.
pub(super) fn state(s: &AppState, model: &MissingModel) -> Result<String, String> {
    let kind = kind(s).filter(|kind| makes(s, *kind, &model.id));
    if kind.is_some_and(|kind| cloud::sells(s, kind, &model.id)) {
        return Ok(if model.fits { t("speak.model_cloud_missing") } else { t("speak.model_cloud_unfit") });
    }
    let not_installed = || tf("book.model_missing", &[("model", &model.name)]);
    let here = if model.fits { not_installed() } else { t("speak.model_unfit") };
    let cloud = kind.and_then(|_| cloud::why_not_sold(s));
    Err(std::iter::once(here).chain(cloud).collect::<Vec<_>>().join(" "))
}

/// What this computer's list says of a model that is not installed, or that few computers can run.
pub(super) fn heavy(s: &AppState, id: &str) -> Option<String> {
    let missing = missing(s, id);
    if !is_special(s, id) {
        return missing.map(|model| tf("book.model_missing", &[("model", &model.name)]));
    }
    if cannot_run(s, id) {
        return Some(unfit(s, kind(s), id));
    }
    let install = missing.map(|model| tf("book.model_missing", &[("model", &model.name)]));
    let better = (cloud::is_shown(s) && is_of_cloud(s, kind(s), id)).then(|| t("speak.model_better_cloud"));
    Some(std::iter::once(t("speak.model_heavy")).chain(install).chain(better).collect::<Vec<_>>().join(" "))
}

/// Why Auto reads `code` in place of the chosen model `id`. A model that this build of the app does not have is not
/// named.
pub(super) fn why_auto(s: &AppState, id: &str, code: &str) -> Option<String> {
    if let Some(model) = known(s, id).filter(|model| !model.speaks(code)) {
        return Some(tf("speak.model_unsupported", &[("model", &model.name()), ("lang", &super::lang::name(code))]));
    }
    setuprun::component(id).map(|_| tf("speak.model_gone", &[("model", &super::speak::model_label(s, id))]))
}

/// Why this computer cannot read with a model.
pub struct NotHere {
    pub why: String,
    can_install: bool,
    is_of_cloud: bool,
    keeps_model: bool,
}

impl NotHere {
    /// A reason that says itself what the user can do.
    pub fn only(why: String) -> Self {
        NotHere { why, can_install: false, is_of_cloud: false, keeps_model: true }
    }

    /// For what goes on only with its own model.
    pub fn keeps_model(self) -> Self {
        NotHere { keeps_model: true, ..self }
    }

    /// The model is one of the cloud's own.
    pub fn is_of_cloud(&self) -> bool {
        self.is_of_cloud
    }

    /// The reason with what the user can do.
    pub fn said(self, has_cloud: bool) -> String {
        let next = match (self.keeps_model, self.can_install, has_cloud) {
            (true, _, true) => t("speak.model_cloud_can"),
            (true, _, false) => return self.why,
            (false, true, true) => t("speak.model_or_send_or_choose"),
            (false, true, false) => t("speak.model_or_choose"),
            (false, false, true) => t("speak.model_send_or_choose"),
            (false, false, false) => t("speak.model_choose"),
        };
        format!("{} {next}", self.why)
    }
}

/// Of the models that may read `code` in this mode, only the cloud has one.
pub(super) fn none_here(s: &AppState, code: &str) -> Option<NotHere> {
    let is_alone = cloud::usable(s) && !reads_here(s, code) && cloud_pick(s, code).is_some();
    let why = is_alone.then(|| t("speak.none_here"))?;
    Some(NotHere { why, can_install: false, is_of_cloud: false, keeps_model: false })
}

/// `None` also while the engine has not told its models.
pub(super) fn not_here(s: &AppState, id: &str) -> Option<NotHere> {
    let is_ready = s.shell.speech_models.iter().any(|m| m.id == id);
    // An engine without any voice model has only missing ones to tell.
    let is_told = !(s.shell.speech_models.is_empty() && s.shell.speech_models_missing.is_empty());
    if is_ready || !is_told || !setuprun::SPEECH_MODELS.contains(&id) {
        return None;
    }
    let name = super::speak::model_label(s, id);
    let name: [(&str, &dyn std::fmt::Display); 1] = [("model", &name)];
    let (why, can_install) = if setuprun::turned_off(s, id) {
        (tf("speak.model_off", &name), true)
    } else if missing(s, id).is_some_and(|m| !m.fits) {
        (tf("speak.model_needs_h100", &name), false)
    } else {
        (tf("book.model_missing", &name), true)
    };
    let is_of_cloud = missing(s, id).is_some_and(|m| m.needs.is_some());
    Some(NotHere { why, can_install, is_of_cloud, keeps_model: false })
}

/// Asks for the prices that decide whether such a model can be picked.
pub(super) fn menu_opened(s: &mut AppState) {
    if cloud::usable(s) {
        cloud::ask_prices(s);
    }
}

/// What the cloud sells a row of the queue as, where a voice model reads it.
pub(super) fn kind_of(row: super::queue::Kind) -> Option<Kind> {
    use super::queue::Kind as Row;
    match row {
        Row::Speak => Some(Kind::Speak),
        Row::Book => Some(Kind::Book),
        Row::Dub => Some(Kind::Dub),
        _ => None,
    }
}

/// Why the job's row of the queue cannot be made here. Only a text can be given another model. `may_go` says that the
/// row has a button for the cloud.
pub(super) fn row_lacks(s: &AppState, kind: super::queue::Kind, model: &str, may_go: bool) -> Option<String> {
    let kind = kind_of(kind)?;
    let lack = not_here(s, model)?;
    let lack = if kind == Kind::Speak { lack } else { lack.keeps_model() };
    Some(lack.said(may_go && cloud::may_sell(s, kind, model)))
}

/// Of a computer with an NVIDIA H100: 188 s of speech in 15.7 s.
const SMALL_SPEED: u32 = 12;

/// How many times faster than speech the model is, and the text that names the card.
pub(super) fn speed(s: &AppState, id: &str) -> Option<(String, String)> {
    let model = s.shell.speech_models.iter().find(|m| m.id == id);
    if let Some(model) = model.filter(|m| m.speed > 0.0) {
        return Some((format!("{}×", model.speed), tf("speak.model_speed_help", &[("x", &model.speed)])));
    }
    let is_small = id == "zonos_small" && known(s, id).is_some();
    is_small.then(|| (format!("{SMALL_SPEED}×"), tf("speak.model_speed_h100_help", &[("x", &SMALL_SPEED)])))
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
        quality: Default::default(),
        needs: Some(ModelNeeds { os: "linux".into(), card_gb: 40.0, disk_gb: 72.0 }),
        fits: false,
    }];
}

#[cfg(test)]
mod tests {
    #[cfg(not(feature = "appstore"))]
    use super::super::license;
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
        assert!(not_here(&s, "zonos_small").is_none());
        assert_eq!(row_lacks(&s, super::super::queue::Kind::Speak, "zonos_small", true), None);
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
        const UNFIT: &str = "Needs Linux and a very large graphics card.";
        let mut s = small_missing();
        cloud::demo(&mut s);
        assert_eq!(said(&s), Ok("Made in the cloud: this computer cannot run it.".into()));
        s.shell.speech_models_missing[0].fits = true;
        assert_eq!(said(&s), Ok("Made in the cloud: it is not installed on this computer.".into()));
        s.shell.speech_models_missing[0].fits = false;

        s.screen = Screen::Redub;
        assert_eq!(said(&s), Err(UNFIT.into()), "Edit has no cloud for it");
        s.screen = Screen::Speak;
        license::demo(&mut s, true, false);
        assert_eq!(said(&s), Err(format!("{UNFIT} The cloud works in Commercial mode only.")));
        s.shell.speech_models_missing[0].fits = true;
        let install = "ZONOS3-Small is not installed. Install it in Settings > Modules.";
        assert_eq!(said(&s), Err(format!("{install} The cloud works in Commercial mode only.")));
        s.shell.speech_models_missing[0].fits = false;
        license::demo_none(&mut s);
        assert_eq!(said(&s), Err(format!("{UNFIT} With a commercial license, the cloud can make it.")));
        cloud::demo_closed(&mut s);
        assert_eq!(said(&s), Err(UNFIT.into()));
        s.shell.speech_models_missing[0].fits = true;
        assert_eq!(said(&s), Err(install.into()));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_refusal_names_every_way_out_and_no_two_that_contradict() {
        let mut s = small_missing();
        let says = |s: &AppState, has_cloud| not_here(s, "zonos_small").unwrap().said(has_cloud);
        assert!(says(&s, true).ends_with("card. Send it to the cloud, or choose another model."));
        s.shell.speech_models_missing[0].fits = true;
        assert!(says(&s, false).ends_with("Settings > Modules. Or choose another model."));
        assert!(says(&s, true).ends_with("Modules. Or send it to the cloud or choose another model."));
        s.shell.speech_models_missing.clear();
        s.shell.components_off = vec!["zonos_small".into()];
        assert!(says(&s, false).starts_with("ZONOS3-Small is turned off. Turn it on in Settings > Modules."));
    }

    #[test]
    fn a_model_is_refused_also_when_no_voice_model_is_installed() {
        let mut s = small_missing();
        s.shell.speech_models_missing[0].id = "voxcpm".into();
        s.shell.speech_models.clear();
        assert!(not_here(&s, "voxcpm").is_some());
        s.shell.speech_models_missing.clear();
        assert!(not_here(&s, "voxcpm").is_none(), "the engine has not told yet");
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_book_says_that_the_cloud_can_make_it_only_where_it_can() {
        use super::super::queue::Kind as Row;
        const WHY: &str =
            "ZONOS3-Small cannot run on this computer: it needs Linux and an NVIDIA H100-class graphics card.";
        let mut s = small_missing();
        cloud::demo(&mut s);
        assert_eq!(row_lacks(&s, Row::Book, "zonos_small", false).as_deref(), Some(WHY), "the row has no button");
        assert_eq!(row_lacks(&s, Row::Book, "zonos_small", true), Some(format!("{WHY} The cloud can make it.")));
        assert_eq!(row_lacks(&s, Row::Dub, "zonos_small", true).as_deref(), Some(WHY), "no dub is sold with it");
        cloud::demo_closed(&mut s);
        assert_eq!(row_lacks(&s, Row::Book, "zonos_small", true).as_deref(), Some(WHY));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_cloud_stays_a_way_out_while_its_prices_are_not_known() {
        let mut s = small_missing();
        cloud::demo(&mut s);
        s.cloud.prices = None;
        let row = |s: &AppState| row_lacks(s, super::super::queue::Kind::Speak, "zonos_small", true).unwrap();
        assert!(row(&s).contains("Send it to the cloud"));
        license::demo_none(&mut s);
        assert!(!row(&s).contains("cloud"));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_speed_names_the_card_it_was_measured_on() {
        let mut s = small_missing();
        let h100 = ("12×".to_owned(), "Makes 12 s of speech in one second, measured on an NVIDIA H100.".to_owned());
        assert_eq!(speed(&s, "zonos_small"), Some(h100));
        assert!(speed(&s, "voxcpm").unwrap().1.contains("RTX 4070"));
        s.shell.speech_models_missing.clear();
        assert_eq!(speed(&s, "zonos_small"), None);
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
        assert!(!cloud::offers(&s, Kind::Speak, "zonos", &[5_000]).is_empty());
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
            let said = if has_menu {
                "Needs Linux and a very large graphics card."
            } else {
                "ZONOS3-Small cannot run on this computer: it needs Linux and an NVIDIA H100-class graphics card. \
                 Choose another model."
            };
            assert!(texts.iter().any(|text| text.contains(said)), "{texts:?}");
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
