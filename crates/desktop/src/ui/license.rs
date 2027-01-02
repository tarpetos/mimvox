use super::components::{Button, Tone, badge, glass_card, glass_edge, icon_button, icon_el, icons, status_dot};
use super::modules;
use super::setuprun::{self, SPEECH_MODELS};
use super::shell::{self, EngineStatus, VoiceInfo};
use super::theme::{Palette, motion, radius, ty};
use super::voices::{self, kit};
use super::{book, cloud, errors, events, onboarding, parts, queue, settings};
use crate::engine::EngineMsg;
use crate::engine::protocol::{BookSummary, Hello};
use crate::i18n::{Said, t, tf};
use crate::state::{AppState, Screen};
use mimvox_api::LineMode;
use mimvox_license::{License, Mode, Outcome, State, Store, VerifyingKey};
use rune::{Color, El, Tx, col, el, row, text};
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex};

#[cfg_attr(not(feature = "appstore"), path = "license/store_none.rs")]
mod store;
#[cfg(feature = "appstore")]
pub(super) use store::SCENES as STORE_SCENES;

#[cfg(not(feature = "appstore"))]
pub(super) const PAGE: &str = "https://hevlich.com/mimvox/commercial";
#[cfg(not(feature = "appstore"))]
pub(super) const MARK_PAGE: &str = "https://hevlich.com/mimvox/mark";
const RULES_SEEN_KEY: &str = "licence_rules_seen";
/// The engine's reason for refusing a voice that nobody answered for; `detail` is the voice's id.
pub const ORIGIN_UNKNOWN: &str = "voice_origin_unknown";
#[cfg(not(feature = "appstore"))]
const MAX_FILE: u64 = 64 * 1024;

/// One exchange at a time: the receipt of an earlier question must not replace the answer to a later one.
static WORK: Mutex<()> = Mutex::new(());

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dialog {
    Buy,
    Move,
    First,
    NoModel,
    /// The server has not confirmed the license for this computer: nothing says that it moved.
    Confirm,
    #[cfg(feature = "appstore")]
    SignIn,
}

/// Why this computer is in Personal mode although Commercial was on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Notice {
    Moved,
    Revoked,
    /// No valid receipt here; the server has not confirmed the license yet.
    Unconfirmed,
    NoLicense,
    Engine,
}

/// What goes on once the user said that the voice is their own.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Pick {
    Active,
    Role(book::Role),
    /// The parts of a result are made again.
    Again(parts::origin::Press),
    /// It was chosen before Commercial mode was on.
    Nothing,
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Origin {
    voice: String,
    pick: Pick,
}

#[derive(Clone, Copy)]
pub enum Item<'a> {
    /// An id of a model picker: an engine model, or "holos" for HolosTTS.
    Model(&'a str),
    Module(&'a str),
    Voice(&'a VoiceInfo),
    Take {
        not_commercial: bool,
    },
    /// The sound of a design take, not the voice kept from it.
    TakeFile {
        personal: bool,
    },
    Result {
        personal: bool,
    },
    Book(&'a BookSummary),
}

pub struct LicenseState {
    available: bool,
    /// Where the device id lives; `None` in headless runs and tests, which then touch no file and no network.
    config: Option<PathBuf>,
    keys: Vec<VerifyingKey>,
    server: String,
    /// The data folder that the fields below were read from.
    read: Option<PathBuf>,
    reading: bool,
    license: Option<License>,
    active: bool,
    commercial: bool,
    dialog: Option<Dialog>,
    #[cfg(not(feature = "appstore"))]
    picking: bool,
    checking: bool,
    /// A license file opened from outside the app, until [`settle`] can take it.
    opened: Option<PathBuf>,
    asking: bool,
    confirm_remove: bool,
    rules_seen: bool,
    said: Option<Said>,
    /// These four wait for the end of what runs; [`settle`] applies each once.
    arrived: Option<License>,
    lost: Option<Notice>,
    /// The mode to change to, true for Commercial.
    turning: Option<bool>,
    /// The license goes: whether it then counts as lost, by the mode when the user pressed.
    removing: Option<bool>,
    /// Commercial was on and comes back, unasked, once the license is confirmed.
    wished: bool,
    /// Commercial mode ended without the user switching it off, and does not come back unasked.
    fell_back: bool,
    notice: Option<Notice>,
    origin: Option<Origin>,
    purchase: store::Purchase,
}

impl Default for LicenseState {
    fn default() -> Self {
        let scripted = shell::headless_run() || cfg!(test);
        LicenseState {
            available: mimvox_license::available(),
            config: (!scripted).then(crate::engine::config_dir).flatten().map(|dir| dir.to_path_buf()),
            keys: mimvox_license::keys(),
            server: mimvox_license::server(),
            read: None,
            reading: false,
            license: None,
            active: false,
            commercial: false,
            dialog: None,
            #[cfg(not(feature = "appstore"))]
            picking: false,
            opened: None,
            checking: false,
            asking: false,
            confirm_remove: false,
            rules_seen: !scripted && onboarding::setting(RULES_SEEN_KEY).and_then(|v| v.as_bool()).unwrap_or(false),
            said: None,
            arrived: None,
            lost: None,
            turning: None,
            removing: None,
            wished: false,
            fell_back: false,
            notice: None,
            origin: None,
            purchase: store::Purchase::new(scripted),
        }
    }
}

#[derive(Clone)]
pub(super) struct Link {
    data: PathBuf,
    config: PathBuf,
    keys: Vec<VerifyingKey>,
    pub(super) server: String,
}

impl Link {
    pub(super) fn store(&self) -> Store {
        Store::new(&self.data, &self.config)
    }

    /// Runs `f` on the UI thread unless the data folder changed meanwhile.
    pub(super) fn post(&self, f: impl FnOnce(&mut AppState) + Send + 'static) {
        let data = self.data.clone();
        events::post(move |s| {
            if s.license.read.as_deref() == Some(data.as_path()) {
                f(s);
            }
        });
    }
}

struct Stored {
    license: Option<License>,
    state: Option<State>,
    wanted: bool,
    fell_back: bool,
    bought: Option<store::Kept>,
}

pub fn available(s: &AppState) -> bool {
    s.license.available
}

/// The license on this computer, in use or not.
pub fn number(s: &AppState) -> Option<u32> {
    if store::held(s).is_some() {
        return store::own_number(s);
    }
    s.license.license.as_ref().map(|l| l.number)
}

pub(super) fn id(s: &AppState) -> Option<&str> {
    s.license.license.as_ref().map(|l| l.id.as_str())
}

/// Commercial mode is off only until the server confirms the license; it comes back by itself.
pub(super) fn comes_back(s: &AppState) -> bool {
    s.license.wished && !commercial(s)
}

pub(super) fn server(s: &AppState) -> &str {
    &s.license.server
}

#[cfg(test)]
pub(super) fn demo_replaced(s: &mut AppState, id: &str) {
    s.license.arrived = s.license.license.clone().map(|l| License { id: id.into(), ..l });
    arrive(s);
}

/// Commercial mode is off until the server confirms the license, or on again.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_wished(s: &mut AppState, on: bool) {
    (s.license.wished, s.license.commercial) = (on, !on);
}

#[cfg(test)]
pub fn without_key(s: &mut AppState) {
    s.license.available = false;
}

#[cfg(test)]
pub fn without_license(s: &mut AppState) {
    s.license.license = None;
}

pub fn mode(s: &AppState) -> Mode {
    match store::in_use(s).or(s.license.license.as_ref().map(|l| l.number)) {
        Some(number) if s.license.available && s.license.commercial => Mode::Commercial { number },
        _ => Mode::Personal,
    }
}

/// Whether Commercial mode may be switched on: an App Store purchase, or a license active on this computer.
fn usable(s: &AppState) -> bool {
    store::held(s).is_some() || s.license.active
}

pub(super) fn commercial(s: &AppState) -> bool {
    mode(s) != Mode::Personal
}

/// Personal mode because the license is lost or not confirmed: what was queued in Commercial mode waits for it.
pub fn is_lost(s: &AppState) -> bool {
    s.license.available && !commercial(s) && (s.license.wished || s.license.fell_back)
}

/// The mode for the jobs of other programs.
pub fn for_line(s: &AppState) -> LineMode {
    if commercial(s) {
        LineMode::Commercial
    } else if is_lost(s) {
        LineMode::Lost
    } else {
        LineMode::Personal
    }
}

/// The mode is not known until the data folder has been read; the engine starts after that.
pub fn reading(s: &AppState) -> bool {
    s.license.available
        && link(s)
            .is_some_and(|link| s.license.reading || s.license.read.as_ref() != Some(&link.data) || store::awaited(s))
}

/// Why `item` cannot be used in Commercial mode; `None` in Personal mode and for everything that can.
pub fn personal_only(s: &AppState, item: Item) -> Option<String> {
    if !commercial(s) {
        return None;
    }
    match item {
        Item::Model("holos") | Item::Module("ukrainian") => Some(t("license.why_stress")),
        Item::Module("tracks") => forbidden(s, "tracks").then(|| t("license.why_tracks")),
        Item::Model(id) | Item::Module(id) => forbidden(s, id).then(|| t("license.why_model")),
        Item::Voice(v) => v.not_commercial.then(|| t("license.why_voice")),
        Item::Take { not_commercial } => not_commercial.then(|| t("license.why_voice")),
        Item::TakeFile { personal } => personal.then(|| t("license.why_take")),
        Item::Result { personal } => personal.then(|| t("license.why_made")),
        Item::Book(b) => b.license.is_none().then(|| t("license.why_made")),
    }
}

/// The engine names what it blocks in Commercial mode only; the API's table holds for both modes.
fn forbidden(s: &AppState, id: &str) -> bool {
    SPEECH_MODELS.contains(&id) && !allowed(id) || s.shell.blocked.iter().any(|b| b == id)
}

/// Whether `id` is a voice model that Commercial mode may use.
pub fn allowed(id: &str) -> bool {
    static ALLOWED: LazyLock<Vec<String>> = LazyLock::new(mimvox_api::commercial_voice_models);
    ALLOWED.iter().any(|a| a == id)
}

fn allowed_models(s: &AppState) -> impl Iterator<Item = &'static str> {
    SPEECH_MODELS.iter().copied().filter(|id| !forbidden(s, id))
}

pub fn makes_personal(s: &AppState) -> bool {
    !commercial(s)
}

pub fn label(s: &AppState) -> Option<String> {
    match mode(s) {
        Mode::Commercial { number } => Some(mimvox_license::label(number)),
        Mode::Personal => None,
    }
}

pub fn made_commercially(s: &AppState, b: &BookSummary) -> bool {
    !commercial(s) && b.license.is_some()
}

pub fn personal_badge(p: Palette) -> El {
    badge(p, &t("license.personal_only"), Tone::Neutral)
}

/// The badge of a row whose other buttons still work: Tab reaches it, and the reason with it.
pub fn personal_note(p: Palette, key: String, why: String) -> El {
    personal_badge(p).key(key).role("note").label(t("license.personal_only")).focusable(true).help(why)
}

pub const GRAYED: f32 = 0.42;

/// Commercial mode has to know whether a model made a voice that does not tell. True when the question is open, and
/// the voice is not to be used yet.
pub fn asks_origin(s: &mut AppState, id: &str, pick: Pick) -> bool {
    if !origin_open(s, id) {
        return false;
    }
    s.license.origin = Some(Origin { voice: id.to_owned(), pick });
    true
}

/// [`asks_origin`] would ask.
pub(super) fn origin_open(s: &AppState, id: &str) -> bool {
    commercial(s) && s.shell.voices.iter().any(|v| v.id == id && v.origin_unknown && !v.not_commercial)
}

/// False also while the list of voices lacks the voice in question.
pub(super) fn is_asking_origin(s: &AppState) -> bool {
    asked_origin(s).is_some()
}

fn asked_origin(s: &AppState) -> Option<&str> {
    voices::voice_name(s, &s.license.origin.as_ref()?.voice)
}

pub fn asks_origin_of_active(s: &mut AppState) -> bool {
    let Some(id) = s.shell.active_voice.clone() else { return false };
    asks_origin(s, &id, Pick::Nothing)
}

/// The question goes with its voice, whose id the engine can give to a new one.
pub fn voices_listed(s: &mut AppState) {
    let voices = &s.shell.voices;
    s.license.origin.take_if(|open| voices.iter().all(|v| v.id != open.voice));
}

/// Another client can change a voice that the app has already asked about.
pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    let EngineMsg::Response { result: Err(e), .. } = msg else { return };
    if !e.reason_is(ORIGIN_UNKNOWN) || !commercial(s) {
        return;
    }
    let id = e.detail.as_deref().unwrap_or_default();
    if let Some(v) = s.shell.voices.iter_mut().find(|v| v.id == id) {
        v.origin_unknown = true;
    }
    // What the user picked goes on once the open question is answered; another voice is asked about at its next use.
    if s.license.origin.is_none() {
        asks_origin(s, id, Pick::Nothing);
    }
    shell::refresh_voices(s);
}

/// Returns what takes the focus when the user pressed Make again before the question.
fn answer_origin(s: &mut AppState, designed: bool) -> Option<String> {
    let Origin { voice, pick } = s.license.origin.take()?;
    if !voices::set_origin(s, &voice, designed) || designed {
        return None;
    }
    match pick {
        Pick::Active => voices::select(s, &voice),
        Pick::Role(role) => book::pick_role_voice(s, role, &voice),
        Pick::Again(press) => return parts::origin::goes_on(s, press),
        Pick::Nothing => {}
    }
    None
}

/// The list of a running engine: an older one misses what was installed, removed or turned off since.
fn parts_known(s: &AppState) -> bool {
    matches!(s.shell.engine, EngineStatus::Ready { .. }) && s.shell.components.is_some()
}

fn usable_model(s: &AppState) -> bool {
    allowed_models(s).any(|id| modules::status(s, id) == modules::Status::On)
}

pub(super) fn link(s: &AppState) -> Option<Link> {
    let l = &s.license;
    let data: &Path = &s.shell.data_dir;
    Some(Link { data: data.into(), config: l.config.clone()?, keys: l.keys.clone(), server: l.server.clone() })
}

/// Only the queue's item stands in the way of a mode change: the next one is made in the new mode.
fn after_item(s: &AppState) -> bool {
    matches!(s.shell.engine, EngineStatus::Ready { .. }) && modules::only_an_item(s)
}

/// What to say about the switch: what it waits for, or why it refuses.
fn waiting(s: &AppState) -> Option<String> {
    if after_item(s) {
        return s.license.turning.map(|_| t("license.after_item"));
    }
    waits(s).or_else(|| (waits_for_the_engine(s) && !parts::all_stored(s)).then(|| t("modules.busy_saving")))
}

/// Nothing runs in an engine that stopped, so only one that starts or works holds the mode.
fn waits(s: &AppState) -> Option<String> {
    match s.shell.engine {
        EngineStatus::Stopped { .. } | EngineStatus::Unavailable { .. } => modules::busy_job(s),
        _ => modules::busy_reason(s),
    }
}

pub fn choose(s: &mut AppState, on: bool) {
    store::unhoped(s);
    if on == commercial(s) {
        s.license.turning = None;
        if !on && s.license.wished {
            set_mode(s, false);
            s.license.notice = None;
        }
        return;
    }
    if let Some(why) = waits(s).filter(|_| !after_item(s)) {
        say_wait(s, why);
        return;
    }
    if !on {
        if after_item(s) {
            s.license.turning = Some(false);
            say_wait(s, t("license.after_item"));
        } else if parts::store(s) {
            set_mode(s, false);
        } else {
            s.license.turning = Some(false);
        }
        return;
    }
    (s.license.said, s.license.turning) = (None, None);
    setuprun::ask_sizes_again(s);
    match &s.license.license {
        _ if usable(s) => {
            enter(s);
            if s.license.turning.is_some() && after_item(s) {
                say_wait(s, t("license.after_item"));
            }
        }
        None => {
            s.license.dialog = Some(Dialog::Buy);
            store::offered(s);
        }
        Some(_) => {
            let unconfirmed = s.license.notice == Some(Notice::Unconfirmed);
            s.license.dialog = Some(if unconfirmed { Dialog::Confirm } else { Dialog::Move });
        }
    }
}

/// Commercial mode comes at the end of what runs.
fn enter_later(s: &mut AppState, why: String) {
    s.license.turning = Some(true);
    if !s.license.wished {
        say_wait(s, why);
    }
}

fn say_wait(s: &mut AppState, why: String) {
    if !s.shell.toasts.iter().any(|shown| shown.text == why) {
        shell::toast(s, Tone::Neutral, why);
    }
}

/// The way into Commercial mode, whoever asks for it. While something runs it waits for the end, and all of this is
/// checked again then.
fn enter(s: &mut AppState) {
    s.license.dialog = None;
    s.license.turning = None;
    if !usable(s) || commercial(s) {
        return;
    }
    if let Some(why) = waits(s).filter(|_| !after_item(s)) {
        enter_later(s, why);
    } else if !s.license.wished && !usable_model(s) && !cloud::is_shown(s) {
        if parts_known(s) {
            s.license.dialog = Some(Dialog::NoModel);
        } else {
            let why = shell::engine_down(s, t("voices.engine_not_running"));
            say_wait(s, why);
        }
    } else if !s.license.wished && !s.license.rules_seen {
        s.license.dialog = Some(Dialog::First);
    } else if after_item(s) {
        enter_later(s, t("license.after_item"));
    } else if !parts::store(s) {
        s.license.turning = Some(true);
    } else if set_mode(s, true) {
        // Beside the switch, not before it: switching works without the internet.
        ask(s);
    }
}

fn accept_rules(s: &mut AppState) {
    s.license.rules_seen = true;
    if !s.shell.scripted() {
        onboarding::save_setting(RULES_SEEN_KEY, serde_json::json!(true));
    }
    enter(s);
}

/// The only place that changes the mode, or the license of Commercial mode; the engine follows. False when the mode
/// stays, because it could not be saved.
fn set_mode(s: &mut AppState, on: bool) -> bool {
    change_mode(s, on, false)
}

/// Personal mode although the user did not choose it.
fn fall_back(s: &mut AppState) {
    change_mode(s, false, true);
}

fn change_mode(s: &mut AppState, on: bool, lost: bool) -> bool {
    let store = link(s).map(|link| link.store());
    let store = store.filter(|store| store.wants_commercial() != on || store.fell_back() != lost);
    let saved = store.map(|store| if lost { store.fall_back() } else { store.set_commercial(on) });
    if let Some(Err(e)) = saved {
        shell::toast(s, Tone::Warning, errors::logged(&onboarding::settings_not_saved(&e), e));
        if on {
            return false;
        }
    }
    let comes_on = on && !s.license.commercial;
    s.license.commercial = on;
    (s.license.turning, s.license.wished, s.license.fell_back) = (None, false, lost);
    if on {
        s.license.notice = None;
    }
    s.license.origin = None;
    shell::engine_follows_mode(s);
    if comes_on {
        cloud::confirmed(s);
    }
    true
}

/// False when the engine that just started runs in another mode than the app, and this one is not to be used.
pub fn engine_runs_as(s: &mut AppState, hello: &Hello) -> bool {
    let wanted = label(s);
    if hello.commercial == wanted.is_some() && (wanted.is_none() || hello.license == wanted) {
        return true;
    }
    eprintln!("mimvox: the engine runs as {:?}, not as {wanted:?}", hello.license);
    if wanted.is_none() {
        shell::stop_engine(s);
        return false;
    }
    if !hello.commercial {
        s.shell.engine_mode = Some(Mode::Personal);
    }
    engine_refused(s);
    !hello.commercial
}

pub fn engine_refused(s: &mut AppState) {
    fall_back(s);
    s.license.notice = Some(Notice::Engine);
}

pub(super) fn ask(s: &mut AppState) {
    if store::ask(s) || s.license.asking {
        return;
    }
    let (Some(link), Some(license)) = (link(s), &s.license.license) else { return };
    let id = license.id.clone();
    s.license.asking = true;
    std::thread::spawn(move || {
        let outcome = check(&link, false);
        link.post(move |s| {
            s.license.asking = false;
            answered(s, &id, false, outcome);
        });
    });
}

/// With `take` the license moves to this computer: only [`use_here`] and [`load`] do that.
fn check(link: &Link, take: bool) -> Outcome {
    let _one = WORK.lock().unwrap_or_else(|e| e.into_inner());
    mimvox_license::check(&link.store(), &link.keys, &link.server, take)
}

fn answered(s: &mut AppState, id: &str, take: bool, outcome: Outcome) {
    if s.license.license.as_ref().is_none_or(|l| l.id != id) {
        return;
    }
    if let Outcome::Unreachable(why) = &outcome {
        eprintln!("mimvox: the license was not checked: {why}");
    }
    if take {
        s.license.said = match &outcome {
            Outcome::Active => None,
            Outcome::Moved => Some(Said::key("license.moved")),
            Outcome::Revoked => Some(Said::key("license.revoked")),
            Outcome::NotAccepted => Some(Said::key("license.not_accepted")),
            Outcome::Unreachable(_) => Some(Said::key("license.no_server")),
        };
    }
    let lost = match outcome {
        Outcome::Active => {
            let news = take || !s.license.active;
            s.license.active = true;
            (s.license.lost, s.license.notice) = (None, None);
            let wanted = take && s.license.dialog.is_none() && queue::has_license_waits(s);
            if news {
                cloud::confirmed(s);
            }
            if s.license.wished || wanted {
                enter(s);
            } else if take {
                taken(s);
            }
            return;
        }
        Outcome::Moved => Notice::Moved,
        Outcome::Revoked => Notice::Revoked,
        Outcome::NotAccepted | Outcome::Unreachable(_) => return,
    };
    if store::in_use(s).is_some() {
        s.license.active = false;
        return;
    }
    if commercial(s) {
        s.license.lost = Some(lost);
        return;
    }
    (s.license.active, s.license.turning) = (false, None);
    if s.license.wished {
        fall_back(s);
        s.license.notice = Some(lost);
    }
}

/// The dialog the license was taken from was a step on the way to Commercial mode.
fn taken(s: &mut AppState) {
    match s.license.dialog.take() {
        Some(Dialog::Buy) => accept_rules(s),
        Some(_) => enter(s),
        None => {}
    }
}

fn use_here(s: &mut AppState) {
    let (false, Some(link), Some(license)) = (s.license.checking, link(s), &s.license.license) else { return };
    let id = license.id.clone();
    s.license.checking = true;
    s.license.said = None;
    std::thread::spawn(move || {
        let outcome = check(&link, true);
        link.post(move |s| {
            s.license.checking = false;
            answered(s, &id, true, outcome);
        });
    });
}

#[cfg(not(feature = "appstore"))]
fn load(s: &mut AppState) {
    if s.license.picking || s.license.checking {
        return;
    }
    let Some(link) = link(s) else { return };
    s.license.picking = true;
    s.license.said = None;
    std::thread::spawn(move || {
        let file = rfd::FileDialog::new()
            .set_title(t("license.pick_title"))
            .add_filter(t("license.file_kind"), &[mimvox_license::EXTENSION, "json"])
            .pick_file();
        let Some(file) = file else {
            link.post(|s| s.license.picking = false);
            return;
        };
        link.post(|s| {
            s.license.picking = false;
            s.license.checking = true;
        });
        let result = take_file(&link, file);
        link.post(|s| loaded(s, result));
    });
}

#[cfg(feature = "appstore")]
pub fn open_files(_: &mut AppState, _: &[PathBuf]) -> bool {
    false
}

/// A double click on a license file, or one dropped on its section. False when none of the files is ours.
#[cfg(not(feature = "appstore"))]
pub fn open_files(s: &mut AppState, files: &[PathBuf]) -> bool {
    let ours =
        |file: &&PathBuf| file.extension().is_some_and(|end| end.eq_ignore_ascii_case(mimvox_license::EXTENSION));
    let Some(file) = files.iter().find(ours).filter(|_| s.license.available) else { return false };
    s.license.opened = Some(file.clone());
    true
}

/// Waits until the stored license is read, so that the right dialog shows what came of it.
#[cfg(not(feature = "appstore"))]
fn take_opened(s: &mut AppState) -> bool {
    let l = &s.license;
    if l.opened.is_none() || l.reading || l.picking || l.checking {
        return false;
    }
    let Some(link) = link(s) else { return false };
    let Some(file) = s.license.opened.take() else { return false };
    if s.license.license.is_none() && !commercial(s) {
        s.license.dialog = Some(Dialog::Buy);
    }
    let enters = s.license.license.is_some() && !commercial(s);
    (s.license.checking, s.license.said) = (true, None);
    std::thread::spawn(move || {
        let result = take_file(&link, file);
        link.post(move |s| took_opened(s, result, enters));
    });
    true
}

#[cfg(not(feature = "appstore"))]
fn took_opened(s: &mut AppState, result: Result<(License, Outcome), Said>, enters: bool) {
    loaded(s, result);
    if enters && s.license.said.is_none() {
        enter(s);
    }
    if s.license.dialog.is_none()
        && let Some(said) = s.license.said.as_ref().map(Said::get)
    {
        shell::toast(s, Tone::Warning, said);
    }
}

/// The stored license stays until the server confirms the one in `file`.
#[cfg(not(feature = "appstore"))]
fn take_file(link: &Link, file: PathBuf) -> Result<(License, Outcome), Said> {
    use crate::engine::path::FullPath;
    use mimvox_license::Refused;
    use std::io::Read;
    let file = FullPath::input_file(file).map_err(|refused| {
        eprintln!("mimvox: {refused}");
        Said::new(move || errors::cannot_open(&refused))
    })?;
    let mut text = String::new();
    let read = file.open().and_then(|f| f.take(MAX_FILE).read_to_string(&mut text));
    let opened = read.map_err(|_| Refused::NotALicense);
    let opened = opened.and_then(|_| mimvox_license::open::<License>(&text, &link.keys));
    let license = opened.map_err(|why| {
        if why == Refused::TooNew { Said::key("license.too_new") } else { Said::key("license.bad_file") }
    })?;
    let _one = WORK.lock().unwrap_or_else(|e| e.into_inner());
    let outcome = mimvox_license::take(&link.store(), &link.keys, &link.server, &text);
    Ok((license, outcome))
}

#[cfg(not(feature = "appstore"))]
fn loaded(s: &mut AppState, result: Result<(License, Outcome), Said>) {
    s.license.checking = false;
    match result {
        Err(said) => s.license.said = Some(said),
        Ok((license, Outcome::Active)) => {
            // A removal that still waits was of the license before this one.
            (s.license.arrived, s.license.removing) = (Some(license), None);
            if !commercial(s) || waits(s).is_none() {
                arrive(s);
            }
        }
        Ok((license, outcome)) if s.license.license.as_ref().is_some_and(|l| l.id == license.id) => {
            answered(s, &license.id, true, outcome);
        }
        Ok((_, Outcome::Unreachable(why))) => {
            eprintln!("mimvox: the license was not checked: {why}");
            s.license.said = Some(Said::key("license.no_server"));
        }
        Ok(_) => s.license.said = Some(Said::key("license.not_accepted")),
    }
}

/// Commercial mode goes on under a new license; in Personal mode the dialog may go on to the switch.
fn arrive(s: &mut AppState) {
    let Some(license) = s.license.arrived.take() else { return };
    let id = license.id.clone();
    let other = s.license.license.replace(license).is_some_and(|old| old.id != id);
    if other {
        cloud::forget(s);
    }
    if commercial(s) && other {
        set_mode(s, true);
    }
    answered(s, &id, true, Outcome::Active);
}

fn remove(s: &mut AppState) {
    s.license.confirm_remove = false;
    if waits(s).is_some() || s.license.checking {
        return;
    }
    // A switch that waits too was the user's choice.
    let lost = s.license.turning.unwrap_or(s.license.commercial) || is_lost(s);
    let lost = *s.license.removing.get_or_insert(lost);
    if !parts::store(s) {
        return;
    }
    s.license.removing = None;
    if let Some(Err(e)) = link(s).map(|link| link.store().forget()) {
        shell::toast(s, Tone::Warning, errors::logged(&onboarding::settings_not_saved(&e), e));
        return;
    }
    let held = store::held(s).is_some();
    // With a purchase a switch that waits still comes.
    let turning = s.license.turning.filter(|_| held);
    let goes_on = lost && commercial(s) && held;
    store::stands_alone(s);
    if !goes_on || !set_mode(s, true) {
        change_mode(s, false, lost);
    }
    s.license.turning = turning;
    let l = &mut s.license;
    (l.license, l.arrived, l.active, l.lost, l.notice, l.said) = (None, None, false, None, None, None);
    cloud::forget(s);
}

pub fn settle(s: &mut AppState) -> bool {
    store::watch(s);
    if let Some(link) = link(s).filter(|link| s.license.available && s.license.read.as_ref() != Some(&link.data)) {
        follow(s, &link);
        std::thread::spawn(move || {
            let stored = stored(&link);
            link.post(|s| started(s, stored));
        });
    }
    #[cfg(not(feature = "appstore"))]
    let opened = take_opened(s);
    #[cfg(feature = "appstore")]
    let opened = false;
    if !waits_for_the_engine(s) || waits(s).is_some() || !parts::store(s) {
        return opened;
    }
    if s.license.removing.is_some() {
        remove(s);
    }
    if s.license.turning == Some(false) {
        set_mode(s, false);
    }
    arrive(s);
    store::arrive(s);
    if let Some(lost) = s.license.lost.take() {
        s.license.active &= store::ends(s);
        store::stands_alone(s);
        let goes_on = usable(s);
        if goes_on || !s.license.commercial {
            set_mode(s, goes_on && commercial(s));
        } else {
            fall_back(s);
        }
        s.license.notice = (!goes_on).then_some(lost);
    }
    if s.license.turning.is_some() {
        enter(s);
    }
    true
}

/// A change of the mode or of the license comes once nothing runs.
pub(super) fn waits_for_the_engine(s: &AppState) -> bool {
    let l = &s.license;
    l.arrived.is_some() || l.lost.is_some() || l.turning.is_some() || l.removing.is_some() || store::has_next(s)
}

fn follow(s: &mut AppState, link: &Link) {
    let (available, rules_seen, opened) = (s.license.available, s.license.rules_seen, s.license.opened.take());
    let purchase = std::mem::take(&mut s.license.purchase).in_another_folder();
    s.license = LicenseState {
        available,
        rules_seen,
        opened,
        config: Some(link.config.clone()),
        keys: link.keys.clone(),
        server: link.server.clone(),
        read: Some(link.data.clone()),
        reading: true,
        purchase,
        ..Default::default()
    };
    cloud::forget(s);
}

fn stored(link: &Link) -> Stored {
    let _one = WORK.lock().unwrap_or_else(|e| e.into_inner());
    let store = link.store();
    Stored {
        license: store.license(&link.keys),
        state: store.receipt_state(&link.keys),
        wanted: store.wants_commercial(),
        fell_back: store.fell_back(),
        bought: store::kept(link),
    }
}

fn started(s: &mut AppState, stored: Stored) {
    s.license.reading = false;
    s.license.license = stored.license;
    s.license.active = stored.state == Some(State::Active);
    (s.license.wished, s.license.fell_back) = (stored.wanted, stored.fell_back);
    store::read(s, stored.bought);
    if stored.wanted && !store::delays(s, stored.state) {
        restore(s, stored.state);
    }
}

/// Commercial mode comes back at the start, or the app says why it does not. `state`: what the stored receipt says.
fn restore(s: &mut AppState, state: Option<State>) {
    let state = if store::held(s).is_some() { Some(State::Active) } else { state };
    let lost = match state {
        Some(State::Active) => {
            set_mode(s, true);
            ask(s);
            return;
        }
        Some(State::Moved) => Notice::Moved,
        Some(State::Revoked) => Notice::Revoked,
        None => {
            let known = s.license.license.is_some();
            s.license.notice = Some(if known { Notice::Unconfirmed } else { Notice::NoLicense });
            ask(s);
            return;
        }
    };
    fall_back(s);
    s.license.notice = Some(lost);
}

fn shown(s: &AppState) -> bool {
    let there = s.screen != Screen::Onboarding && (s.screen != Screen::Receiver || commercial(s));
    s.license.available && there
}

static BRIEFCASE: rune::Icon = rune::Icon {
    name: "briefcase",
    view: 16.0,
    body: concat!(
        r#"<g fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">"#,
        r#"<path d="M3.6 5H12.4A1.6 1.6 0 0 1 14 6.6V11.6A1.6 1.6 0 0 1 12.4 13.2H3.6A1.6 1.6 0 0 1 2 11.6V6.6A1.6 1.6 0 0 1 3.6 5Z"/>"#,
        r#"<path d="M5.8 5V3.9A1.1 1.1 0 0 1 6.9 2.8H9.1A1.1 1.1 0 0 1 10.2 3.9V5M2 8.6H14"/>"#,
        "</g>"
    ),
};

const TRACK: (f32, f32) = (28.0, 16.0);

/// How wide [`switch`] is, with its name and the number of credits or without them, `None` when there is none.
pub fn switch_width(s: &AppState, named: bool, numbered: bool) -> Option<f32> {
    let name = || 7.0 + rune::text::measure(&t("license.commercial"), &[], ty::LABEL, None).0.ceil();
    let tag = || cloud::tag_width(s, numbered).map_or(0.0, |w| 8.0 + w);
    shown(s).then(|| 2.0 * 12.0 + 14.0 + if named { name() } else { 0.0 } + tag() + 10.0 + TRACK.0)
}

/// Commercial mode, on or off: the mode in force, not one that is still being entered.
pub fn switch(s: &AppState, p: Palette, named: bool, numbered: bool) -> Option<El> {
    let width = switch_width(s, named, numbered)?;
    let on = commercial(s);
    let why = waiting(s);
    let grayed = why.is_some() && !after_item(s);
    // While a change waits for the item, a press takes it back.
    let to = !on ^ (after_item(s) && s.license.turning.is_some() && !s.license.wished);
    let tone = if on { p.accent } else { p.text_dim };
    let help = why.unwrap_or_else(|| if on { t("license.is_on") } else { t("license.is_off") });
    let dim = if grayed { GRAYED } else { 1.0 };
    let (gap, size) = (2.0, TRACK.1 - 4.0);
    let knob = el()
        .key("license-switch-knob")
        .size(size, size)
        .radius(size / 2.0)
        .absolute(if on { TRACK.0 - size - gap } else { gap }, gap)
        .fill(if on { p.on_accent } else { p.text_dim })
        .motion(motion::UI)
        .inert();
    let track = el()
        .key("license-switch-track")
        .size(TRACK.0, TRACK.1)
        .radius(TRACK.1 / 2.0)
        .fill(if on { p.accent } else { p.text_dim.alpha(0.22) })
        .motion(motion::UI)
        .opacity(dim)
        .a11y_hidden()
        .child(knob);
    let pill = glass_edge(p, row().key("license-switch"));
    Some(
        pill.role("switch")
            .label(t("license.mode"))
            .checked(on)
            .size(width, 32.0)
            .pl(12.0)
            .center_y()
            .radius(16.0)
            .fill(p.glass)
            .gradient(p.glass_top, p.glass_bottom)
            .border_gradient(1.0, p.rim_top, p.rim_bottom)
            .shadow(3.0, 10.0, p.shadow_soft)
            .motion(motion::UI)
            .hover(p.text_dim.alpha(if grayed { 0.06 } else { 0.12 }))
            .press(p.text_dim.alpha(if grayed { 0.06 } else { 0.24 }))
            .cursor(rune::Cursor::Pointer)
            .focusable(true)
            .help(help)
            .on_press(move |s: &mut AppState| choose(s, to))
            .child(icon_el(&BRIEFCASE, 14.0, tone).opacity(dim).a11y_hidden())
            .children(named.then(|| el().w(7.0)))
            .children(named.then(|| {
                let name = super::shell::word(t("license.commercial"));
                name.font(ty::LABEL).color(p.text).opacity(dim).a11y_hidden()
            }))
            .children(cloud::tag(s, p, numbered).map(|tag| tag.ml(8.0)))
            .child(el().w(10.0))
            .child(track),
    )
}

pub fn banner(s: &AppState, p: Palette) -> Option<El> {
    let notice = s.license.notice?;
    let said = match notice {
        Notice::Moved => t("license.moved"),
        Notice::Revoked => t("license.revoked"),
        Notice::Unconfirmed => t("license.unconfirmed"),
        Notice::NoLicense => t("license.file_lost"),
        Notice::Engine => t("license.engine_refused"),
    };
    let button = match notice {
        Notice::Moved | Notice::Unconfirmed => Some(
            Button::new(t("license.use_here")).small().key("license-banner-use").on_press(|s| choose(s, true)).build(p),
        ),
        #[cfg(feature = "appstore")]
        Notice::NoLicense => Some(
            Button::new(t("license.turn_on")).small().key("license-banner-on").on_press(|s| choose(s, true)).build(p),
        ),
        #[cfg(not(feature = "appstore"))]
        Notice::NoLicense => Some(
            Button::new(t("license.load"))
                .small()
                .key("license-banner-load")
                .disabled(s.license.picking || s.license.checking)
                .on_press(load)
                .build(p),
        ),
        Notice::Engine => Some(
            Button::new(t("license.turn_on"))
                .small()
                .key("license-banner-again")
                .on_press(|s| {
                    s.license.notice = None;
                    choose(s, true);
                })
                .build(p),
        ),
        Notice::Revoked => None,
    };
    let row_ = row()
        .key("license-banner")
        .w_full()
        .px(14.0)
        .py(9.0)
        .gap(12.0)
        .center_y()
        .child(icon_el(&icons::ALERT, 16.0, p.warn))
        .child(text(said).font(ty::LABEL).color(p.text).wrap().grow(1.0).min_w(0.0))
        .children(button)
        .child(icon_button(p, "license-banner-close", &icons::CLOSE, &t("settings.close"), |s| {
            s.license.notice = None
        }));
    Some(el().w_full().px(16.0).child(glass_card(p).w_full().child(row_)))
}

fn close(s: &mut AppState) {
    s.license.dialog = None;
    s.license.said = None;
    store::closed(s);
}

#[cfg(not(feature = "appstore"))]
fn mark_link(p: Palette) -> Option<El> {
    let how = Button::new(t("license.mark_how")).icon(&icons::OPEN).key("license-mark-how");
    let how = how.on_press_tx(|_, tx| {
        let _ = tx.open_url(MARK_PAGE);
    });
    Some(row().child(how.build(p)))
}

/// Its page sells licenses too.
#[cfg(feature = "appstore")]
fn mark_link(_: Palette) -> Option<El> {
    None
}

/// The App Store build loads no license file and names no other shop.
#[cfg(not(feature = "appstore"))]
fn load_button(s: &AppState, p: Palette, key: &str, enabled: bool) -> Option<El> {
    let button = Button::new(t("license.load")).icon(&icons::FILE).key(key);
    Some(button.disabled(!enabled || s.license.picking || s.license.checking).on_press(load).build(p))
}

#[cfg(feature = "appstore")]
fn load_button(_: &AppState, _: Palette, _: &str, _: bool) -> Option<El> {
    None
}

fn use_button(s: &AppState, p: Palette, key: &str, enabled: bool) -> El {
    Button::new(t("license.use_here"))
        .primary()
        .key(key)
        .disabled(!enabled || s.license.checking)
        .on_press(use_here)
        .build(p)
}

#[cfg(not(feature = "appstore"))]
fn buy_button(p: Palette, key: &str) -> Option<El> {
    let button = Button::new(t("license.buy")).primary().icon(&icons::OPEN).key(key);
    Some(
        button
            .on_press_tx(|_, tx| {
                let _ = tx.open_url(PAGE);
            })
            .build(p),
    )
}

#[cfg(feature = "appstore")]
fn buy_button(_: Palette, _: &str) -> Option<El> {
    None
}

/// The way to Commercial mode from what needs it. `None` in a build that knows no license.
pub fn way(s: &AppState, p: Palette) -> Option<El> {
    if !available(s) {
        return None;
    }
    let none = number(s).is_none();
    let said = if none { t("license.offer_see") } else { t("license.turn_on") };
    let go = Button::new(said).primary().key("license-way").on_press(|s| choose(s, true)).build(p);
    let have = none.then(|| load_button(s, p, "license-way-load", waits(s).is_none())).flatten();
    let buttons = row().gap(8.0).child(go).children(have);
    Some(col().key("license-ways").gap(10.0).child(buttons).children(progress(s, p)))
}

/// What the last attempt came to, or that one is under way.
fn progress(s: &AppState, p: Palette) -> Option<El> {
    let shopping = store::shopping(s);
    if s.license.checking || shopping {
        let said = if shopping { t("license.shop_waits") } else { t("license.checking") };
        return Some(kit::notice(&p, Tone::Accent, &said).key("license-said").role("status"));
    }
    let no_product = || store::no_product(s).filter(|_| s.license.dialog == Some(Dialog::Buy));
    let said = s.license.said.as_ref().map(Said::get).or_else(no_product)?;
    Some(kit::notice(&p, Tone::Warning, &said).key("license-said").role("status"))
}

pub fn shows_sizes(s: &AppState) -> bool {
    let section = s.settings.open && s.settings.fold == Some(settings::Section::License);
    matches!(s.license.dialog, Some(Dialog::Buy | Dialog::NoModel))
        || section && available(s) && s.license.license.is_none()
}

/// The models Commercial mode can use, then which of them are here, if that is known.
fn models_said(s: &AppState) -> (String, Vec<String>) {
    let name = |id: &str| setuprun::component(id).map_or_else(|| id.to_owned(), setuprun::Component::label);
    let join = |names: Vec<String>| names.join(&t("common.list_separator"));
    let with = |status| join(allowed_models(s).filter(|id| modules::status(s, id) == status).map(name).collect());
    let known = parts_known(s);
    let all = allowed_models(s).filter_map(|id| {
        let here = known && modules::status(s, id) != modules::Status::Missing;
        let offered = !setuprun::SPECIAL_HARDWARE.contains(&id);
        let with_size = || setuprun::with_size(&name(id), setuprun::measured(s, id));
        if here { Some(name(id)) } else { offered.then(with_size) }
    });
    let needed = tf("license.models", &[("models", &join(all.collect()))]);
    if !known {
        return (needed, Vec::new());
    }
    let (on, off) = (with(modules::Status::On), with(modules::Status::Off));
    let here = [
        (!on.is_empty()).then(|| tf("license.models_on", &[("models", &on)])),
        (!off.is_empty()).then(|| tf("license.models_off", &[("models", &off)])),
        (on.is_empty() && off.is_empty()).then(|| t("license.models_none")),
    ];
    (needed, here.into_iter().flatten().collect())
}

pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    let dialog = s.license.dialog?;
    let title = match dialog {
        Dialog::Buy => t("license.buy_title"),
        Dialog::Move => t("license.move_title"),
        Dialog::Confirm => t("license.confirm_title"),
        Dialog::First | Dialog::NoModel => t("license.first_title"),
        #[cfg(feature = "appstore")]
        Dialog::SignIn => t("license.sign_in_title"),
    };
    let para = |said: String| text(said).font(ty::BODY).color(p.text_dim).wrap();
    let limits = || {
        col()
            .w_full()
            .gap(8.0)
            .child(settings::point(p, &t("license.leaves_out")))
            .child(settings::point(p, &t("license.not_covered")))
    };
    let mark = || {
        let said = text(t("license.mark_benefit")).font(ty::BODY).color(p.text).wrap();
        col().key("license-mark").w_full().gap(6.0).child(said).children(mark_link(p))
    };
    let models = || {
        let (needed, here) = models_said(s);
        let here = here.into_iter().map(|said| text(said).font(ty::BODY).color(p.text).wrap());
        col().key("license-models").w_full().gap(4.0).child(para(needed)).children(here)
    };
    let mut card = dialog_card(p, title, close);
    let cancel = Button::new(t("data.cancel")).key("license-cancel").on_press(close).build(p);
    let mut buttons = row().w_full().gap(8.0).pt(4.0).justify_end().child(cancel);
    match dialog {
        Dialog::Buy => {
            card = card.child(para(t("license.buy_text"))).child(mark()).child(models()).child(limits());
            card = card.children(store::other_ways(s, p));
            buttons = buttons.children(load_button(s, p, "license-load", true)).children(buy_button(p, "license-buy"));
            buttons = buttons.children(store::buy_button(s, p));
        }
        Dialog::Move => {
            card = card.child(para(t("license.move_text")));
            buttons = buttons.child(use_button(s, p, "license-use", true));
        }
        Dialog::Confirm => {
            card = card.child(para(t("license.confirm_text")));
            buttons = buttons.child(use_button(s, p, "license-use", true));
        }
        #[cfg(feature = "appstore")]
        Dialog::SignIn => {
            card = card.child(store::sign_in_form(s, p));
            buttons = buttons.child(store::sign_in_button(s, p));
        }
        Dialog::First => {
            card = card.child(limits().child(settings::point(p, &t("license.mark_note"))));
            buttons = buttons.child(
                Button::new(t("license.turn_on")).primary().key("license-turn-on").on_press(accept_rules).build(p),
            );
        }
        Dialog::NoModel => {
            card = card.child(models());
            buttons = buttons.child(
                Button::new(t("setup.modules"))
                    .primary()
                    .key("license-modules")
                    .on_press_tx(|s, tx: &mut Tx| {
                        close(s);
                        settings::open_modules(s, tx);
                        if let Some(first) = allowed_models(s).next() {
                            tx.scroll_key_to(format!("module-{first}"), 0.0);
                        }
                    })
                    .build(p),
            );
        }
    }
    Some(dialog_layer(card.children(progress(s, p)).child(buttons)))
}

pub(super) fn dialog_card(p: Palette, title: String, close: impl Fn(&mut AppState) + 'static) -> El {
    col()
        .key("license-dialog")
        .role("dialog")
        .label(title.clone())
        .w(560.0)
        .padding(22.0)
        .gap(12.0)
        .radius(radius::PANEL)
        .fill(rune::oklcha(0.21, 0.03, 255.0, 1.0))
        .border_gradient(1.0, p.rim_top, p.rim_bottom)
        .shadow(18.0, 50.0, p.shadow)
        .modal(true, close)
        .child(text(title).font(ty::TITLE).color(p.text))
}

pub(super) fn dialog_layer(card: El) -> El {
    el().key("license-layer")
        .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
        .center()
        .fill(Color::BLACK.alpha(0.55))
        .child(card)
}

pub fn origin_overlay(s: &AppState, p: Palette) -> Option<El> {
    let name = asked_origin(s)?;
    let cancel = |s: &mut AppState| s.license.origin = None;
    let answer = |label: String, key: &str, designed: bool| {
        let pressed = move |s: &mut AppState, tx: &mut Tx| {
            if let Some(next) = answer_origin(s, designed) {
                tx.focus_when_shown(next, tx.by_keys());
            }
        };
        Button::new(label).key(key).on_press_tx(pressed).build(p)
    };
    let buttons = row()
        .w_full()
        .gap(8.0)
        .pt(4.0)
        .justify_end()
        .child(Button::new(t("data.cancel")).ghost().key("license-origin-cancel").on_press(cancel).build(p))
        .child(answer(t("license.origin_yes"), "license-origin-yes", true))
        .child(answer(t("license.origin_no"), "license-origin-no", false));
    let card = dialog_card(p, t("license.origin_title"), cancel)
        .child(text(name.to_owned()).key("license-origin-name").font(ty::LABEL).color(p.text).truncate())
        .child(text(t("license.origin_text")).font(ty::BODY).color(p.text_dim).wrap())
        .child(buttons);
    Some(dialog_layer(card))
}

pub fn summary(s: &AppState) -> String {
    if let Some(said) = store::summary(s) {
        return said;
    }
    match &s.license.license {
        None => t("license.none"),
        Some(l) => format!("{} · {}", mimvox_license::label(l.number), state_name(s)),
    }
}

fn state_name(s: &AppState) -> String {
    if s.license.active { t("license.active") } else { t("license.inactive") }
}

pub fn section(s: &AppState, p: Palette) -> El {
    let busy = waits(s);
    let free = busy.is_none();
    let mut body = col().key("license-section").w_full().gap(12.0).px(6.0).pb(6.0);
    let caption = |said: String| text(said).font(ty::CAPTION).color(p.text_dim).wrap();
    if let Some(why) = waiting(s).as_ref().or(busy.as_ref()) {
        body = body.child(kit::notice(&p, Tone::Neutral, why));
    }
    if let Some(next) = &s.license.arrived {
        let said = tf("license.next", &[("number", &mimvox_license::label(next.number))]);
        body = body.child(kit::notice(&p, Tone::Accent, &said).key("license-next").role("status"));
    }
    if let Some(bought) = store::section(s, p) {
        return body.child(bought);
    }
    let Some(l) = &s.license.license else {
        let (needed, here) = models_said(s);
        let said = [t("license.buy_text"), needed].into_iter().chain(here);
        return body.children(said.map(caption)).children(progress(s, p)).child(
            row()
                .gap(8.0)
                .children(load_button(s, p, "license-section-load", free))
                .children(buy_button(p, "license-section-buy"))
                .children(store::section_buttons(s, p)),
        );
    };
    let fact = |name: String, value: El| {
        row()
            .w_full()
            .gap(12.0)
            .child(text(name).font(ty::LABEL).color(p.text_dim).wrap().w(150.0))
            .child(value.grow(1.0).min_w(0.0))
    };
    let said = |value: String| text(value).font(ty::LABEL).color(p.text).wrap();
    let tone = if s.license.active { Tone::Success } else { Tone::Neutral };
    let state = row().gap(8.0).center_y().child(status_dot(p, tone, false)).child(said(state_name(s)).min_w(0.0));
    body = body
        .child(
            col()
                .key("license-facts")
                .w_full()
                .gap(8.0)
                .child(fact(t("license.number"), said(mimvox_license::label(l.number))))
                .children(cloud::is_shown(s).then(|| row().w_full().pl(162.0).child(cloud::balance_line(s, p))))
                .child(fact(t("license.name"), said(l.name.clone())))
                .child(fact(t("license.issued"), said(l.issued.clone())))
                .child(fact(t("license.state"), state)),
        )
        .child(caption(t("license.mark_note")))
        .children(progress(s, p));
    let mut buttons = row().key("license-actions").w_full().gap(8.0).center_y().instant_changes();
    if s.license.confirm_remove {
        buttons = buttons
            .child(text(t("license.remove_ask")).font(ty::CAPTION).color(p.text_dim).wrap().grow(1.0).min_w(0.0))
            .child(
                Button::new(t("modules.keep"))
                    .key("license-keep")
                    .on_press(|s| s.license.confirm_remove = false)
                    .build(p),
            )
            .child(
                Button::new(t("modules.remove"))
                    .danger()
                    .icon(&icons::TRASH)
                    .key("license-remove-yes")
                    .disabled(!free || s.license.checking)
                    .on_press(remove)
                    .build(p),
            );
        return body.child(buttons);
    }
    buttons = buttons
        .children((!s.license.active).then(|| use_button(s, p, "license-section-use", free)))
        .children(load_button(s, p, "license-section-load", free))
        .child(
            Button::new(t("license.remove"))
                .icon(&icons::TRASH)
                .key("license-remove")
                .disabled(!free || s.license.checking)
                .on_press(|s| s.license.confirm_remove = true)
                .build(p),
        );
    body.child(buttons)
}

pub fn reset(s: &mut AppState) {
    s.license.confirm_remove = false;
    s.license.said = None;
}

pub(super) fn demo(s: &mut AppState, active: bool, commercial: bool) {
    let all = super::setuprun::COMPONENTS.iter().map(|c| c.id.to_owned()).collect();
    s.shell.components = Some(all);
    let l = &mut s.license;
    (l.available, l.active, l.commercial) = (true, active, commercial);
    l.license = Some(License {
        v: 1,
        id: "demo".into(),
        number: 427193,
        name: "Test Buyer".into(),
        issued: "2026-12-16".into(),
    });
}

/// The license moved to another computer while Commercial mode was on.
pub(super) fn demo_lost(s: &mut AppState) {
    demo(s, false, false);
    (s.license.fell_back, s.license.notice) = (true, Some(Notice::Moved));
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_lost_here(s: &mut AppState) {
    let parts = s.shell.components.take();
    demo_lost(s);
    s.shell.components = parts;
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn is_buying(s: &AppState) -> bool {
    s.license.dialog == Some(Dialog::Buy)
}

/// A build that can sell a license, without one.
pub(super) fn demo_none(s: &mut AppState) {
    demo(s, false, false);
    s.license.license = None;
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn no_key(s: &mut AppState) {
    s.license.available = false;
}

fn scene_switch(s: &mut AppState) {
    super::speak::scene_models(s);
    demo(s, true, true);
}

fn scene_switch_personal(s: &mut AppState) {
    super::speak::scene_models(s);
    demo(s, true, false);
}

fn scene_switch_busy(s: &mut AppState) {
    scene_switch_personal(s);
    s.book.start_req = Some(1);
}

fn scene_settings_after_item(s: &mut AppState) {
    settings::scene_license(s);
    demo(s, true, false);
    super::queue::view::demo_waiting(s);
    s.queue.started(1);
    super::speak::demo_part(s, 1, 3, 9);
    s.license.turning = Some(true);
}

fn scene_grayed_models(s: &mut AppState) {
    super::speak::scene_model_menu(s);
    super::speak::set_language(s, "uk");
    demo(s, true, true);
    s.speak.model = "omnivoice".into();
}

fn scene_grayed_design(s: &mut AppState) {
    super::design::scene_omnivoice(s);
    demo(s, true, true);
}

fn scene_grayed_design_only(s: &mut AppState) {
    scene_grayed_design(s);
    s.shell.speech_models.retain(|m| m.id != "voxcpm");
    s.shell.components = Some(vec!["speech".into(), "omnivoice".into(), "zonos".into()]);
}

fn scene_grayed_modules(s: &mut AppState) {
    settings::scene_modules(s);
    demo(s, true, true);
}

fn scene_dialog(s: &mut AppState, dialog: Dialog) {
    super::speak::scene_models(s);
    demo(s, dialog != Dialog::Move, false);
    s.license.dialog = Some(dialog);
}

/// Setup measured these sizes on 2026-12-16.
fn demo_models(s: &mut AppState, installed: &[&str]) {
    let parts = ["speech", "omnivoice"].iter().chain(installed).map(|id| (*id).to_owned()).collect();
    s.shell.components = Some(parts);
    s.shell.speech_models.retain(|m| m.id == "omnivoice" || installed.contains(&m.id.as_str()));
    let gb = [("voxcpm", 5.963), ("chatterbox", 3.84), ("zonos", 2.648), ("dots", 5.553), ("qwen", 8.85)];
    s.setup.sizes = gb.map(|(id, gb)| (id.to_owned(), gb)).into();
}

fn scene_dialog_buy(s: &mut AppState) {
    scene_dialog(s, Dialog::Buy);
    s.license.license = None;
    demo_models(s, &[]);
}

fn scene_dialog_buy_one(s: &mut AppState) {
    scene_dialog_buy(s);
    demo_models(s, &["chatterbox"]);
}

fn scene_dialog_move(s: &mut AppState) {
    scene_dialog(s, Dialog::Move);
}

fn scene_dialog_no_server(s: &mut AppState) {
    scene_dialog(s, Dialog::Move);
    s.license.said = Some(Said::key("license.no_server"));
}

fn scene_dialog_first(s: &mut AppState) {
    scene_dialog(s, Dialog::First);
}

fn scene_dialog_no_model(s: &mut AppState) {
    scene_dialog(s, Dialog::NoModel);
    demo_models(s, &[]);
}

fn scene_settings(s: &mut AppState) {
    settings::scene_license(s);
    demo(s, true, true);
}

fn scene_settings_inactive(s: &mut AppState) {
    settings::scene_license(s);
    demo(s, false, false);
    s.license.said = Some(Said::key("license.bad_file"));
}

fn scene_settings_none(s: &mut AppState) {
    settings::scene_license(s);
    s.license.available = true;
    demo_models(s, &[]);
}

fn scene_settings_next(s: &mut AppState) {
    scene_settings(s);
    s.book.start_req = Some(1);
    let shown = s.license.license.clone();
    s.license.arrived = shown.map(|l| License { number: 531_206, ..l });
}

fn scene_unconfirmed(s: &mut AppState) {
    scene_moved(s);
    s.license.notice = Some(Notice::Unconfirmed);
}

fn scene_file_lost(s: &mut AppState) {
    scene_moved(s);
    s.license.license = None;
    s.license.notice = Some(Notice::NoLicense);
}

fn scene_settings_remove(s: &mut AppState) {
    scene_settings(s);
    s.license.confirm_remove = true;
}

fn scene_moved(s: &mut AppState) {
    super::speak::scene_models(s);
    demo(s, false, false);
    s.license.notice = Some(Notice::Moved);
}

fn gray_voices(s: &mut AppState, ids: &[&str]) {
    for v in &mut s.shell.voices {
        v.not_commercial = ids.contains(&v.id.as_str());
    }
}

fn scene_grayed_voices(s: &mut AppState) {
    voices::scene_book_voices_menu(s);
    demo(s, true, true);
    gray_voices(s, &["narrator", "martin-eden-narrator"]);
}

fn scene_grayed_voices_screen(s: &mut AppState) {
    voices::scene_book_voices(s);
    demo(s, true, true);
    gray_voices(s, &["narrator", "martin-eden-narrator"]);
}

fn scene_grayed_takes(s: &mut AppState) {
    super::design::scene_takes_of_both_modes(s);
    demo(s, true, true);
}

fn scene_grayed_history(s: &mut AppState) {
    super::speak::scene_history(s);
    demo(s, true, true);
    for (i, take) in s.speak.takes.iter_mut().enumerate() {
        take.personal = i != 1;
    }
}

fn scene_grayed_books(s: &mut AppState) {
    book::scene_paused(s);
    super::speak::demo_models(s);
    demo(s, true, true);
    s.book.recent[1].license = label(s);
}

fn scene_commercial_book(s: &mut AppState) {
    book::scene_paused(s);
    super::speak::demo_models(s);
    demo(s, true, false);
    let license = Some(mimvox_license::label(427193));
    s.book.recent[0].license = license.clone();
    if let Some(b) = &mut s.book.project {
        b.license = license;
    }
}

fn scene_origin_question(s: &mut AppState) {
    super::speak::scene_typed(s);
    demo(s, true, true);
    s.shell.voices[0].origin_unknown = true;
    asks_origin_of_active(s);
}

fn scene_choose_voice(s: &mut AppState) {
    super::speak::scene_typed(s);
    demo(s, true, true);
    s.shell.voices[0].not_commercial = true;
}

fn scene_dialog_confirm(s: &mut AppState) {
    scene_dialog(s, Dialog::Confirm);
}

fn scene_engine_refused(s: &mut AppState) {
    super::speak::scene_models(s);
    demo(s, true, false);
    s.license.notice = Some(Notice::Engine);
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("license-grayed-voices", scene_grayed_voices),
        ("license-grayed-voices-screen", scene_grayed_voices_screen),
        ("license-grayed-takes", scene_grayed_takes),
        ("license-grayed-history", scene_grayed_history),
        ("license-grayed-books", scene_grayed_books),
        ("license-commercial-book", scene_commercial_book),
        ("license-read-personal-voice", |s| book::scene_personal_voice(s, false)),
        ("license-read-personal-role", |s| book::scene_personal_voice(s, true)),
        ("license-origin-question", scene_origin_question),
        ("license-choose-voice", scene_choose_voice),
        ("license-dialog-confirm", scene_dialog_confirm),
        ("license-engine-refused", scene_engine_refused),
        ("license-switch", scene_switch),
        ("license-switch-personal", scene_switch_personal),
        ("license-switch-busy", scene_switch_busy),
        ("license-grayed-models", scene_grayed_models),
        ("license-grayed-design", scene_grayed_design),
        ("license-grayed-design-only", scene_grayed_design_only),
        ("license-grayed-modules", scene_grayed_modules),
        ("license-dialog-buy", scene_dialog_buy),
        ("license-dialog-buy-one", scene_dialog_buy_one),
        ("license-dialog-move", scene_dialog_move),
        ("license-dialog-no-server", scene_dialog_no_server),
        ("license-dialog-first", scene_dialog_first),
        ("license-dialog-no-model", scene_dialog_no_model),
        ("license-settings", scene_settings),
        ("license-cloud-balance", cloud::scene_balance),
        ("license-settings-inactive", scene_settings_inactive),
        ("license-settings-none", scene_settings_none),
        ("license-settings-remove", scene_settings_remove),
        ("license-settings-next", scene_settings_next),
        ("license-settings-after-item", scene_settings_after_item),
        ("license-moved", scene_moved),
        ("license-unconfirmed", scene_unconfirmed),
        ("license-file-lost", scene_file_lost),
    ]
}

/// These test the license file and the shop link, which the App Store build does not have.
#[cfg(all(test, not(feature = "appstore")))]
mod tests {
    use super::*;
    use crate::engine::path::FullPath;
    use cloud::News;
    use mimvox_license::cloud::client::Refused;
    use mimvox_license::{Receipt, SigningKey, seal};
    use std::io::Read;

    const ID: &str = "lic-1";
    const ON: Mode = Mode::Commercial { number: 427193 };

    fn state() -> AppState {
        let mut s = AppState::default();
        super::super::speak::scene_models(&mut s);
        s.shell.components = Some(super::super::setuprun::COMPONENTS.iter().map(|c| c.id.to_owned()).collect());
        s.license.available = true;
        s
    }

    fn with_license(active: bool) -> AppState {
        let mut s = state();
        s.license.license = Some(License {
            v: 1,
            id: ID.into(),
            number: 427193,
            name: "Test Buyer".into(),
            issued: "2026-12-16".into(),
        });
        s.license.active = active;
        s
    }

    fn commercial() -> AppState {
        let mut s = with_license(true);
        s.license.rules_seen = true;
        choose(&mut s, true);
        assert_eq!(mode(&s), ON);
        s
    }

    #[test]
    fn no_key_means_no_switch() {
        let p = Palette::new();
        let mut s = commercial();
        assert!(switch(&s, p, true, true).is_some());
        s.screen = Screen::Onboarding;
        assert!(switch(&s, p, true, true).is_none(), "the start screen has no switch");
        s.screen = Screen::Speak;
        s.license.available = false;
        assert!(switch(&s, p, true, true).is_none());
        assert_eq!(mode(&s), Mode::Personal);
        assert_eq!(AppState::default().license.available, mimvox_license::available());
    }

    #[test]
    fn the_switch_is_as_wide_on_as_off_and_says_why_it_is_grayed() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        for lang in crate::i18n::Lang::ALL {
            crate::i18n::set_for_thread(lang);
            let drawn = |scene: fn(&mut AppState), cloud: fn(&mut AppState)| {
                let mut s = AppState::default();
                scene(&mut s);
                cloud(&mut s);
                let noto =
                    rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
                let env = rune::runtime::Env::new(true, 1.0);
                let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1900.0, 620.0), env, noto);
                rt.frame(0.1);
                rt.frame(0.1);
                let why = waits(&rt.state);
                let all = rt.elements();
                let pill = all.iter().find(|e| e.key.as_deref() == Some("license-switch")).unwrap();
                (pill.rect, pill.help.clone(), why)
            };
            for cloud in [cloud::demo_closed as fn(&mut AppState), cloud::demo_credits] {
                let [on, off, busy] =
                    [scene_switch, scene_switch_personal, scene_switch_busy].map(|scene| drawn(scene, cloud));
                assert_eq!((on.0, off.0), (off.0, busy.0), "{}", lang.code());
                assert_eq!([on.1, off.1], [Some(t("license.is_on")), Some(t("license.is_off"))]);
                assert!(busy.2.is_some() && busy.1 == busy.2, "{:?}", busy.1);
            }
        }
    }

    #[test]
    fn without_a_license_the_switch_opens_the_dialog() {
        let mut s = state();
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::Buy), Mode::Personal));
        let mut s = with_license(false);
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::Move), Mode::Personal));
    }

    #[test]
    fn the_rules_are_shown_the_first_time_only() {
        let mut s = with_license(true);
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::First), Mode::Personal));
        accept_rules(&mut s);
        assert_eq!((s.license.dialog, mode(&s)), (None, ON));
        choose(&mut s, false);
        assert_eq!((s.license.dialog, mode(&s)), (None, Mode::Personal), "going back never asks");
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (None, ON));
    }

    /// The license section is open, and the cloud said that another computer has the license.
    fn refused_by_the_cloud() -> AppState {
        let mut s = AppState::default();
        cloud::scene_balance(&mut s);
        s.license.rules_seen = true;
        cloud::demo_refused(&mut s);
        s
    }

    #[test]
    fn the_credits_are_asked_for_when_commercial_mode_comes_on() {
        for open in [true, false] {
            let mut s = refused_by_the_cloud();
            s.license.commercial = false;
            s.settings.open = open;
            choose(&mut s, true);
            assert_ne!(mode(&s), Mode::Personal);
            assert_eq!((s.cloud.asked, cloud::is_refused(&s)), (1, false), "section open: {open}");
            choose(&mut s, false);
            assert_eq!(s.cloud.asked, 1, "Personal mode asks nothing");
        }
    }

    #[test]
    fn the_credits_are_asked_for_when_the_license_becomes_active_here() {
        let use_here = |s: &mut AppState| {
            s.license.active = false;
            answered(s, "demo", true, Outcome::Active);
        };
        let load_again = |s: &mut AppState| demo_replaced(s, "demo");
        for confirm in [use_here, load_again] {
            for (open, commercial, asked) in [(true, true, 1), (false, true, 1), (true, false, 0)] {
                let mut s = refused_by_the_cloud();
                (s.settings.open, s.license.commercial) = (open, commercial);
                confirm(&mut s);
                assert_eq!((s.cloud.asked, cloud::is_refused(&s)), (asked, false), "{open} {commercial}");
            }
        }
        let mut s = refused_by_the_cloud();
        answered(&mut s, "demo", false, Outcome::Active);
        assert_eq!(s.cloud.asked, 0, "a routine check that changes nothing asks nothing");
        demo_replaced(&mut s, "another");
        assert_eq!((s.cloud.asked, cloud::is_refused(&s)), (1, false), "another license asks once");
    }

    #[test]
    fn another_data_folder_forgets_the_balance() {
        let mut s = AppState::default();
        cloud::scene_balance(&mut s);
        let folder = PathBuf::from("/another");
        let link = Link { data: folder.clone(), config: folder, keys: Vec::new(), server: String::new() };
        follow(&mut s, &link);
        assert_eq!(s.cloud.balance, None);
    }

    #[test]
    fn the_mode_is_kept_on_disk() {
        let dir = std::env::temp_dir().join(format!("mimvox-license-mode-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut s = with_license(true);
        s.shell.data_dir = FullPath::full(dir.join("data")).unwrap();
        s.license.config = Some(dir.join("config"));
        s.license.rules_seen = true;
        choose(&mut s, true);
        assert!(link(&s).unwrap().store().wants_commercial());
        choose(&mut s, false);
        assert!(!link(&s).unwrap().store().wants_commercial());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn switching_waits_for_a_running_book() {
        for on in [false, true] {
            let mut s = commercial();
            s.license.commercial = on;
            let before = mode(&s);
            s.book.start_req = Some(1);
            choose(&mut s, !on);
            assert_eq!((mode(&s), s.license.dialog), (before, None));
            assert!(s.shell.toasts.iter().any(|shown| shown.text == t("modules.busy_book")));
            s.book.start_req = None;
            choose(&mut s, !on);
            assert_ne!(mode(&s), before);
        }
    }

    #[test]
    fn a_waiting_mode_change_goes_before_the_next_queued_item() {
        use super::super::{queue::Status, speak};
        use crate::engine::protocol::Event;
        use serde_json::json;
        let revoked: fn(&mut AppState) = |s| answered(s, ID, false, Outcome::Revoked);
        for (from_commercial, change) in [(true, revoked), (false, enter)] {
            let mut s = commercial();
            choose(&mut s, from_commercial);
            let before = mode(&s);
            s.shell.engine_mode = Some(before);
            s.shell.engine_starts.clear();
            s.shell.asked = Some(Vec::new());
            s.speak.text.edit = rune::TextEdit::new("Hello.");
            speak::generate(&mut s);
            speak::generate(&mut s);
            let settle = |s: &mut AppState| shell::settle(s, &mut rune::Tx::default());
            let made = |s: &AppState| s.queue.items.iter().map(|i| i.status).collect::<Vec<_>>();
            settle(&mut s);
            let generate = |(method, _): &(String, _)| method == "tts.generate";
            let id = s.shell.asked.as_ref().unwrap().iter().position(generate).unwrap() as u64 + 1;
            speak::on_engine(&mut s, &EngineMsg::Response { id, result: Ok(json!({ "job": "job-1" })) });
            change(&mut s);
            settle(&mut s);
            assert_eq!((mode(&s), made(&s)), (before, vec![Status::Running, Status::Waiting]));

            let data = json!({ "path": "/o/a.wav", "duration_s": 1.0 });
            let done = Event { event: "tts.done".into(), job: Some("job-1".into()), data };
            speak::on_engine(&mut s, &EngineMsg::Event(done));
            let ready = s.shell.engine.clone();
            settle(&mut s);
            let after = mode(&s);
            assert_ne!(after, before);
            assert_eq!((&s.shell.engine_starts, made(&s)), (&vec![after], vec![Status::Done, Status::Waiting]));

            s.shell.set_engine(ready);
            settle(&mut s);
            assert_eq!((mode(&s), made(&s)), (after, vec![Status::Done, Status::Running]));
        }
    }

    /// Two texts in the queue of an app in the given mode, the first being made.
    fn making_the_first_of_two(from_commercial: bool) -> AppState {
        use super::super::speak;
        let mut s = commercial();
        choose(&mut s, from_commercial);
        s.shell.engine_mode = Some(mode(&s));
        s.shell.engine_starts.clear();
        s.shell.asked = Some(Vec::new());
        settle_all(&mut s);
        s.speak.text.edit = rune::TextEdit::new("Hello.");
        speak::generate(&mut s);
        speak::generate(&mut s);
        settle_all(&mut s);
        let generate = |(method, _): &(String, _)| method == "tts.generate";
        let id = s.shell.asked.as_ref().unwrap().iter().position(generate).unwrap() as u64 + 1;
        let job = serde_json::json!({ "job": "job-1" });
        speak::on_engine(&mut s, &EngineMsg::Response { id, result: Ok(job) });
        s
    }

    fn settle_all(s: &mut AppState) {
        shell::settle(s, &mut rune::Tx::default());
    }

    fn finish_the_first(s: &mut AppState) {
        let data = serde_json::json!({ "path": "/o/a.wav", "duration_s": 1.0 });
        let done = crate::engine::protocol::Event { event: "tts.done".into(), job: Some("job-1".into()), data };
        super::super::speak::on_engine(s, &EngineMsg::Event(done));
        let ready = s.shell.engine.clone();
        settle_all(s);
        s.shell.set_engine(ready);
        settle_all(s);
    }

    fn statuses(s: &AppState) -> Vec<super::super::queue::Status> {
        s.queue.items.iter().map(|i| i.status).collect()
    }

    fn told(s: &AppState, key: &str) -> bool {
        s.shell.toasts.iter().any(|shown| shown.text == t(key))
    }

    #[test]
    fn a_press_on_the_switch_while_an_item_is_made_counts_for_the_next_item() {
        use super::super::queue::Status::*;
        for from_commercial in [false, true] {
            let mut s = making_the_first_of_two(from_commercial);
            let before = mode(&s);
            choose(&mut s, !from_commercial);
            settle_all(&mut s);
            assert_eq!((mode(&s), statuses(&s)), (before, vec![Running, Waiting]));
            assert!(told(&s, "license.after_item") && !told(&s, "modules.busy_speech"));
            finish_the_first(&mut s);
            let after = mode(&s);
            assert_ne!(after, before);
            assert_eq!((&s.shell.engine_starts, statuses(&s)), (&vec![after], vec![Done, Running]));
            assert_eq!(s.queue.items[0].personal, !from_commercial, "the first keeps the mode it was made in");
        }
    }

    #[test]
    fn pressing_the_mode_that_is_on_takes_the_waiting_change_back() {
        use super::super::queue::Status::*;
        for from_commercial in [false, true] {
            let mut s = making_the_first_of_two(from_commercial);
            let before = mode(&s);
            choose(&mut s, !from_commercial);
            choose(&mut s, from_commercial);
            finish_the_first(&mut s);
            assert_eq!((mode(&s), statuses(&s)), (before, vec![Done, Running]));
            assert!(s.shell.engine_starts.is_empty());
        }
    }

    #[test]
    fn the_switch_says_that_a_change_waits_and_takes_it_back() {
        for width in [1040.0, 700.0] {
            let mut rt = window(making_the_first_of_two(false), width);
            rt.click("license-switch");
            assert_eq!(waiting(&rt.state), Some(t("license.after_item")));
            rt.frame(0.1);
            rt.click("license-switch");
            assert_eq!((rt.state.license.turning, waiting(&rt.state)), (None, None), "{width}");
        }
    }

    #[test]
    fn what_a_switch_to_commercial_needs_is_asked_for_while_the_item_is_made() {
        type Lacks = fn(&mut AppState);
        let lacks: [(Lacks, Dialog); 4] = [
            (|s| s.license.license = None, Dialog::Buy),
            (|_| (), Dialog::Move),
            (|s| s.license.notice = Some(Notice::Unconfirmed), Dialog::Confirm),
            (|s| (s.license.active, s.shell.components) = (true, Some(vec!["speech".into()])), Dialog::NoModel),
        ];
        for (lack, dialog) in lacks {
            let mut s = making_the_first_of_two(false);
            cloud::demo_closed(&mut s);
            s.license.active = false;
            lack(&mut s);
            choose(&mut s, true);
            assert_eq!((s.license.dialog, s.license.turning), (Some(dialog), None));
            finish_the_first(&mut s);
            assert_eq!(mode(&s), Mode::Personal, "{dialog:?}");
        }
        let mut s = making_the_first_of_two(false);
        s.license.rules_seen = false;
        choose(&mut s, true);
        assert_eq!((s.license.dialog, s.license.turning), (Some(Dialog::First), None));
        accept_rules(&mut s);
        assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, None));
        finish_the_first(&mut s);
        assert_eq!(mode(&s), ON);
    }

    #[test]
    fn what_a_waiting_change_to_commercial_needs_is_checked_again_when_it_happens() {
        type Loses = fn(&mut AppState);
        let loses: [(Loses, Option<Dialog>); 3] = [
            (|s| answered(s, ID, false, Outcome::Moved), None),
            (|s| s.license.active = false, None),
            (|s| s.shell.components = Some(vec!["speech".into(), "omnivoice".into()]), Some(Dialog::NoModel)),
        ];
        for (n, (lose, dialog)) in loses.into_iter().enumerate() {
            let mut s = making_the_first_of_two(false);
            cloud::demo_closed(&mut s);
            choose(&mut s, true);
            assert_eq!(s.license.turning, Some(true));
            lose(&mut s);
            finish_the_first(&mut s);
            assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, dialog), "{n}");
        }
    }

    #[test]
    fn the_mode_changes_once_the_engine_has_what_was_typed_in_a_part() {
        type Change = fn(&mut AppState);
        let changes: [(&str, bool, Change); 4] = [
            ("to Commercial", false, |s| choose(s, true)),
            ("to Personal", true, |s| choose(s, false)),
            ("the license is lost", true, |s| answered(s, ID, false, Outcome::Moved)),
            ("the license is removed", true, remove),
        ];
        for (what, from_commercial, change) in changes {
            let mut s = if from_commercial { commercial() } else { running() };
            parts::typed(&mut s);
            let before = mode(&s);
            change(&mut s);
            for _ in 0..2 {
                settle(&mut s);
                assert_eq!(mode(&s), before, "{what}");
            }
            assert!(s.shell.toasts.is_empty(), "{what}");
            parts::answer_note(&mut s, Ok(serde_json::json!({})));
            settle(&mut s);
            assert_eq!(mode(&s), if from_commercial { Mode::Personal } else { ON }, "{what}");
        }
    }

    #[test]
    fn the_switch_says_that_a_change_of_a_part_is_being_saved() {
        let mut s = running();
        parts::typed(&mut s);
        assert_eq!(waiting(&s), None);
        choose(&mut s, true);
        assert_eq!(waiting(&s), Some(t("modules.busy_saving")));
        parts::answer_note(&mut s, Ok(serde_json::json!({})));
        settle(&mut s);
        shell::engine_says(&mut s, &hello(true, Some("MVX-0427193")));
        assert_eq!(waiting(&s), None);
    }

    #[test]
    fn the_mode_does_not_wait_for_a_change_of_a_part_that_no_engine_can_store_now() {
        let mut s = running();
        parts::typed(&mut s);
        s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Said::default() });
        choose(&mut s, true);
        assert_eq!(mode(&s), ON, "no engine");

        let mut s = running();
        parts::typed(&mut s);
        choose(&mut s, true);
        parts::answer_note(&mut s, Err(crate::engine::protocol::EngineError::new("internal", "The disk is full.")));
        settle(&mut s);
        assert_eq!(mode(&s), ON, "refused");
    }

    #[test]
    fn a_change_to_personal_and_a_lost_license_end_in_personal_mode() {
        let mut s = making_the_first_of_two(true);
        answered(&mut s, ID, false, Outcome::Moved);
        choose(&mut s, false);
        finish_the_first(&mut s);
        assert_eq!((mode(&s), s.license.notice), (Mode::Personal, Some(Notice::Moved)));
    }

    fn texts_asked(s: &AppState) -> usize {
        s.shell.asked.as_ref().unwrap().iter().filter(|(method, _)| method == "tts.generate").count()
    }

    #[test]
    fn a_text_of_commercial_mode_is_not_made_as_personal_when_the_license_is_lost() {
        use super::super::queue::Status::*;
        let mut s = making_the_first_of_two(true);
        answered(&mut s, ID, false, Outcome::Moved);
        finish_the_first(&mut s);
        assert_eq!((mode(&s), statuses(&s)), (Mode::Personal, vec![Done, Waiting]));
        assert!(texts_asked(&s) == 1 && is_lost(&s));

        let ready = s.shell.engine.clone();
        answered(&mut s, ID, true, Outcome::Active);
        settle_all(&mut s);
        assert_eq!(mode(&s), ON, "what waits brings the mode back");
        s.shell.set_engine(ready);
        settle_all(&mut s);
        assert_eq!((statuses(&s), texts_asked(&s)), (vec![Done, Running], 2));
    }

    #[test]
    fn a_text_of_commercial_mode_waits_when_the_engine_refuses_the_mode() {
        let mut s = commercial();
        s.shell.asked = Some(Vec::new());
        s.queue.paused = true;
        settle_all(&mut s);
        s.speak.text.edit = rune::TextEdit::new("Hello.");
        super::super::speak::generate(&mut s);
        engine_refused(&mut s);
        s.queue.paused = false;
        settle_all(&mut s);
        assert_eq!((mode(&s), statuses(&s)), (Mode::Personal, vec![super::super::queue::Status::Waiting]));
        assert!(texts_asked(&s) == 0 && is_lost(&s) && queue::has_license_waits(&s));
    }

    #[test]
    fn a_switch_to_personal_makes_what_waits_as_personal() {
        use super::super::queue::Status::*;
        for lost_later in [false, true] {
            let mut s = making_the_first_of_two(true);
            choose(&mut s, false);
            if lost_later {
                answered(&mut s, ID, false, Outcome::Moved);
            }
            finish_the_first(&mut s);
            assert_eq!((mode(&s), statuses(&s), is_lost(&s)), (Mode::Personal, vec![Done, Running], false));
        }
    }

    #[test]
    fn a_license_that_is_taken_does_not_switch_when_nothing_waits_for_it() {
        let mut s = commercial();
        answered(&mut s, ID, false, Outcome::Moved);
        settle(&mut s);
        answered(&mut s, ID, true, Outcome::Active);
        assert_eq!((mode(&s), is_lost(&s)), (Mode::Personal, true));
        choose(&mut s, true);
        assert_eq!((mode(&s), is_lost(&s)), (ON, false));
    }

    #[test]
    fn other_work_beside_the_item_refuses_the_switch() {
        for from_commercial in [false, true] {
            let mut s = making_the_first_of_two(from_commercial);
            let before = mode(&s);
            s.book.start_req = Some(1);
            choose(&mut s, !from_commercial);
            assert!(told(&s, "modules.busy_book") && !told(&s, "license.after_item"));
            s.book.start_req = None;
            finish_the_first(&mut s);
            assert_eq!(mode(&s), before, "nothing was remembered");
        }
    }

    #[test]
    fn a_stopped_engine_does_not_block_the_switch() {
        let mut s = commercial();
        s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Said::default() });
        choose(&mut s, false);
        assert_eq!(mode(&s), Mode::Personal);
    }

    #[test]
    fn only_omnivoice_installed_explains_instead_of_switching() {
        let mut s = with_license(true);
        cloud::demo_closed(&mut s);
        s.license.rules_seen = true;
        s.shell.components = Some(vec!["speech".into(), "omnivoice".into(), "ukrainian".into()]);
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::NoModel), Mode::Personal));
        s.shell.components = Some(vec!["speech".into(), "omnivoice".into(), "zonos".into()]);
        choose(&mut s, true);
        assert_eq!(mode(&s), ON);
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn no_model_has_to_be_installed_while_the_cloud_is_open() {
        let mut s = with_license(true);
        cloud::demo(&mut s);
        demo(&mut s, true, false);
        s.license.rules_seen = false;
        s.shell.components = Some(vec!["speech".into(), "omnivoice".into()]);
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::First), "the rules are still shown");
        accept_rules(&mut s);
        assert!(s.license.dialog.is_none() && super::commercial(&s));
    }

    fn texts(rt: &rune::runtime::Runtime<AppState>) -> Vec<(String, [f32; 4])> {
        rt.elements().into_iter().filter_map(|e| Some((e.text?, e.rect))).collect()
    }

    fn place(rt: &rune::runtime::Runtime<AppState>, key: &str) -> [f32; 4] {
        rt.elements().iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect
    }

    const NEEDED: &str = "Voice models you may use commercially: ";
    const NONE_YET: &str = "None of them is installed here yet. They are free, in Settings → Modules.";

    /// Where a license is sold or a model is missing, and the button that follows the text.
    const SOLD: [(Scene, &str); 3] = [
        (scene_dialog_buy, "license-buy"),
        (scene_dialog_no_model, "license-modules"),
        (scene_settings_none, "license-section-buy"),
    ];

    fn models_said(scene: Scene, button: &str, change: impl Fn(&mut AppState)) -> Vec<String> {
        let mut s = AppState::default();
        scene(&mut s);
        change(&mut s);
        let rt = window(s, 1040.0);
        let all = texts(&rt);
        let at = all.iter().position(|(said, _)| said.starts_with(NEEDED)).expect("the models are named");
        assert!(all[at].1[1] < place(&rt, button)[1], "before the button");
        let after = |said: &String| {
            [NONE_YET, "Installed and ready: ", "Turned off in Settings"].iter().any(|start| said.starts_with(start))
        };
        let status = all.iter().map(|(said, _)| said).filter(|said| after(said)).cloned();
        [all[at].0.trim_start_matches(NEEDED).to_owned()].into_iter().chain(status).collect()
    }

    #[test]
    fn the_models_of_commercial_mode_are_named_before_buying() {
        let all = "VoxCPM2 · 6.0 GB, Chatterbox · 3.8 GB, ZONOS3-Mini · 2.6 GB, dots.tts · 5.6 GB, Qwen3-TTS · 8.9 GB.";
        for (scene, button) in SOLD {
            assert_eq!(models_said(scene, button, |_| ()), [all, NONE_YET]);
            let one = |s: &mut AppState| demo_models(s, &["chatterbox"]);
            assert_eq!(
                models_said(scene, button, one),
                [
                    "VoxCPM2 · 6.0 GB, Chatterbox, ZONOS3-Mini · 2.6 GB, dots.tts · 5.6 GB, Qwen3-TTS · 8.9 GB.",
                    "Installed and ready: Chatterbox."
                ],
                "what an installed one takes on the drive is not a download"
            );
            let off = |s: &mut AppState| {
                demo_models(s, &["zonos", "chatterbox"]);
                s.shell.components = Some(vec!["speech".into(), "omnivoice".into(), "zonos".into()]);
                s.shell.components_off = vec!["chatterbox".into()];
            };
            let said = models_said(scene, button, off);
            assert_eq!(
                said[1..],
                ["Installed and ready: ZONOS3-Mini.", "Turned off in Settings → Modules: Chatterbox."]
            );
        }
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_model_most_computers_cannot_run_is_named_only_where_it_is_installed() {
        for (scene, button) in SOLD {
            let said = models_said(scene, button, |s| demo_models(s, &["zonos_small"]));
            assert!(said[0].ends_with("Qwen3-TTS · 8.9 GB, ZONOS3-Small."), "{said:?}");
            assert_eq!(said[1], "Installed and ready: ZONOS3-Small.");
        }
    }

    #[test]
    fn what_is_not_known_yet_is_not_said() {
        for (scene, button) in SOLD {
            let starting = models_said(scene, button, |s| s.shell.components = None);
            assert_eq!(starting.len(), 1, "nothing about this computer: {starting:?}");
            let unmeasured = models_said(scene, button, |s| s.setup.sizes.clear());
            assert_eq!(unmeasured, ["VoxCPM2, Chatterbox, ZONOS3-Mini, dots.tts, Qwen3-TTS.", NONE_YET]);
        }
    }

    #[test]
    fn an_old_list_of_modules_is_not_the_present_state() {
        let hello = |on: &[&str], off: &[&str]| {
            let ids = |ids: &[&str]| ids.iter().map(|id| (*id).to_owned()).collect();
            let components = [vec!["speech".to_owned(), "omnivoice".to_owned()], ids(on)].concat();
            EngineMsg::Ready(Box::new(Hello { components, components_off: ids(off), ..Default::default() }))
        };
        let all = "VoxCPM2 · 6.0 GB, Chatterbox · 3.8 GB, ZONOS3-Mini · 2.6 GB, dots.tts · 5.6 GB, Qwen3-TTS · 8.9 GB.";
        type Parts = &'static [&'static str];
        let changes: [(&str, Parts, (Parts, Parts), &str); 3] = [
            ("install", &[], (&["chatterbox"], &[]), "Installed and ready: Chatterbox."),
            ("removal", &["chatterbox"], (&[], &[]), NONE_YET),
            ("turn-off", &["chatterbox"], (&[], &["chatterbox"]), "Turned off in Settings → Modules: Chatterbox."),
        ];
        for (scene, button) in SOLD {
            for (what, before, (on, off), then) in changes {
                let went: [fn(&mut AppState); 3] = [shell::restart_engine, shell::stop_engine, |s| {
                    s.shell.set_engine(EngineStatus::Unavailable { reason: String::new() })
                }];
                for (i, gone) in went.into_iter().enumerate() {
                    let said = models_said(scene, button, |s| {
                        demo_models(s, before);
                        gone(s);
                    });
                    assert_eq!(said, [all], "{what} {i}");
                }
                let said = models_said(scene, button, |s| {
                    demo_models(s, before);
                    shell::restart_engine(s);
                    shell::engine_says(s, &hello(on, off));
                });
                assert_eq!(said[1..], [then], "{what}");
            }
        }
    }

    #[test]
    fn without_an_engine_nobody_is_told_that_a_model_is_missing() {
        let stopped = EngineStatus::Stopped { code: Some(1), detail: Said::default() };
        let missing = EngineStatus::Unavailable { reason: shell::NOT_INSTALLED.into() };
        let only_omnivoice = Some(vec!["speech".to_owned(), "omnivoice".to_owned()]);
        for (engine, why) in [(stopped, "voices.engine_not_running"), (missing, "engine.not_installed")] {
            for list in [None, only_omnivoice.clone()] {
                let mut s = with_license(true);
                s.license.rules_seen = true;
                s.shell.components = list;
                s.shell.set_engine(engine.clone());
                let mut with_cloud = with_license(true);
                with_cloud.license.rules_seen = true;
                with_cloud.shell.components = s.shell.components.clone();
                with_cloud.shell.set_engine(engine.clone());
                choose(&mut with_cloud, true);
                assert_eq!((with_cloud.license.dialog, mode(&with_cloud)), (None, ON), "the cloud has the models");
                assert!(with_cloud.shell.toasts.is_empty());

                cloud::demo_closed(&mut s);
                choose(&mut s, true);
                assert_eq!((s.license.dialog, mode(&s)), (None, Mode::Personal), "{why}");
                let said: Vec<_> = s.shell.toasts.iter().map(|shown| shown.text.clone()).collect();
                assert_eq!(said, [t(why)]);
                choose(&mut s, true);
                assert_eq!(s.shell.toasts.len(), 1, "said once");
            }
        }
    }

    #[test]
    fn the_models_offered_are_the_ones_the_api_names() {
        let mut offered: Vec<_> = allowed_models(&AppState::default()).collect();
        let mut named = mimvox_api::commercial_voice_models();
        named.retain(|id| !crate::flavor::APP_STORE || !setuprun::SPECIAL_HARDWARE.contains(&id.as_str()));
        offered.sort();
        named.sort();
        assert_eq!(offered, named);
    }

    #[test]
    fn a_model_the_engine_leaves_out_is_not_offered() {
        for (scene, button) in SOLD {
            let said = models_said(scene, button, |s| s.shell.blocked = vec!["dots".into()]);
            assert_eq!(said[0], "VoxCPM2 · 6.0 GB, Chatterbox · 3.8 GB, ZONOS3-Mini · 2.6 GB, Qwen3-TTS · 8.9 GB.");
        }
        let mut s = with_license(true);
        s.license.rules_seen = true;
        s.shell.components = Some(vec!["speech".into(), "omnivoice".into(), "dots".into()]);
        s.shell.blocked = vec!["dots".into()];
        cloud::demo_closed(&mut s);
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::NoModel));
    }

    #[test]
    fn the_sizes_are_measured_where_a_license_is_sold() {
        for (scene, _) in SOLD {
            let mut s = AppState::default();
            scene(&mut s);
            assert!(shows_sizes(&s));
        }
        let mut s = AppState::default();
        scene_settings(&mut s);
        assert!(!shows_sizes(&s) && !shows_sizes(&AppState::default()));
    }

    #[test]
    fn the_missing_model_is_one_press_away() {
        let mut s = AppState::default();
        scene_dialog_no_model(&mut s);
        let mut rt = window(s, 1040.0);
        rt.click("license-modules");
        settle_frames(&mut rt);
        assert_eq!(rt.state.settings.fold, Some(settings::Section::Modules));
        let (list, install) = (place(&rt, "settings-list"), place(&rt, "module-install-voxcpm"));
        assert!(install[1] >= list[1] && install[1] + install[3] <= list[1] + list[3], "{install:?} in {list:?}");
        let omnivoice = place(&rt, "module-omnivoice");
        assert!(omnivoice[1] + omnivoice[3] <= list[1] + 12.0, "the list begins at the models that can be used");
    }

    #[test]
    fn the_buy_button_is_in_the_smallest_window_in_every_language() {
        let _heavy = super::super::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for lang in crate::i18n::Lang::ALL {
            crate::i18n::set_for_thread(lang);
            let mut s = AppState::default();
            scene_dialog_buy(&mut s);
            s.license.said = Some(Said::key("license.no_server"));
            let rt = window(s, 1040.0);
            let (card, buy) = (place(&rt, "license-dialog"), place(&rt, "license-buy"));
            assert!(card[1] >= 0.0 && card[1] + card[3] <= 620.0, "{} {card:?}", lang.code());
            assert!(buy[1] + buy[3] <= 620.0, "{} {buy:?}", lang.code());
        }
    }

    #[test]
    fn moved_is_applied_after_the_book_ends() {
        for (outcome, notice) in [(Outcome::Moved, Notice::Moved), (Outcome::Revoked, Notice::Revoked)] {
            let mut s = commercial();
            s.book.start_req = Some(1);
            answered(&mut s, ID, false, outcome);
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (ON, &None));
            s.book.start_req = None;
            assert!(settle(&mut s));
            assert_eq!((mode(&s), &s.license.notice), (Mode::Personal, &Some(notice)));
            assert!(!s.license.active && !s.license.commercial);
            assert!(!settle(&mut s), "applied once");
        }
    }

    #[test]
    fn unreachable_changes_nothing() {
        for outcome in [Outcome::Unreachable("no network".into()), Outcome::NotAccepted] {
            let mut s = commercial();
            answered(&mut s, ID, false, outcome);
            assert!(!settle(&mut s));
            assert_eq!((mode(&s), &s.license.notice), (ON, &None));
            assert!(s.license.said.is_none() && s.shell.toasts.is_empty());
        }
    }

    #[test]
    fn an_answer_about_a_replaced_license_is_dropped() {
        let mut s = commercial();
        answered(&mut s, "lic-0", false, Outcome::Moved);
        assert!(!settle(&mut s));
        assert_eq!(mode(&s), ON);
    }

    #[test]
    fn taking_the_license_goes_on_to_the_switch() {
        let mut s = with_license(false);
        choose(&mut s, true);
        answered(&mut s, ID, true, Outcome::Unreachable("no network".into()));
        assert_eq!(s.license.dialog, Some(Dialog::Move));
        assert_eq!(s.license.said, Some(Said::key("license.no_server")));
        answered(&mut s, ID, true, Outcome::Active);
        assert_eq!((s.license.dialog, s.license.active), (Some(Dialog::First), true));
        accept_rules(&mut s);
        assert_eq!(mode(&s), ON);
    }

    #[test]
    fn taking_it_with_the_dialog_closed_does_not_switch() {
        let mut s = with_license(false);
        s.license.rules_seen = true;
        answered(&mut s, ID, true, Outcome::Active);
        assert_eq!((s.license.active, s.license.dialog, mode(&s)), (true, None, Mode::Personal));
    }

    #[test]
    fn only_the_non_commercial_parts_are_grayed() {
        let (personal, s) = (state(), commercial());
        for (id, why) in [("omnivoice", "license.why_model"), ("holos", "license.why_stress")] {
            assert_eq!(personal_only(&s, Item::Model(id)), Some(crate::i18n::t(why)), "{id}");
            assert_eq!(personal_only(&personal, Item::Model(id)), None, "{id}");
        }
        for id in ["auto", "voxcpm", "chatterbox", "zonos", "dots", "qwen", "zonos_small"] {
            assert_eq!(personal_only(&s, Item::Model(id)), None, "{id}");
        }
        for c in super::super::setuprun::COMPONENTS {
            let grayed = matches!(c.id, "omnivoice" | "ukrainian");
            assert_eq!(personal_only(&s, Item::Module(c.id)).is_some(), grayed, "{}", c.id);
            assert_eq!(personal_only(&personal, Item::Module(c.id)), None, "{}", c.id);
        }
    }

    #[test]
    fn a_saved_omnivoice_choice_reads_as_auto_and_comes_back() {
        use super::super::{book, design, redub, speak};
        let mut s = commercial();
        choose(&mut s, false);
        s.speak.model = "omnivoice".into();
        s.speak.exact_stress = true;
        speak::set_language(&mut s, "uk");
        let seen = |s: &mut AppState| {
            s.screen = Screen::Speak;
            s.book.shown = false;
            let speak = speak::model(s);
            let exact = (speak::exact_ukrainian(s), speak::exact_stress(s), book::preset(s, book::Job::Speak));
            s.book.shown = true;
            let book = speak::model(s);
            let edit = speak::model_for(s, &redub::speech_language(s).expect("Edit speaks a language"));
            let design = design::model(s).map(|m| m.id.clone()).unwrap_or_default();
            ([speak, book, edit, design], exact)
        };
        let before = seen(&mut s);
        assert_eq!(before.0, ["omnivoice"; 4]);
        assert!(before.1.0 && before.1.1 && before.1.2.contains("holos"), "{before:?}");
        choose(&mut s, true);
        let there = seen(&mut s);
        assert_eq!(there.0, ["auto", "auto", "auto", "voxcpm"]);
        assert!(!there.1.0 && !there.1.1 && !there.1.2.contains("holos"), "{there:?}");
        assert_eq!((s.speak.model.as_str(), s.speak.exact_stress), ("omnivoice", true));
        choose(&mut s, false);
        assert_eq!(seen(&mut s), before);
    }

    fn window(s: AppState, width: f32) -> rune::runtime::Runtime<AppState> {
        sized(s, (width, 620.0))
    }

    fn sized(s: AppState, size: (f32, f32)) -> rune::runtime::Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, size, env, text);
        rt.frame(0.0);
        settle_frames(&mut rt);
        rt
    }

    fn settle_frames(rt: &mut rune::runtime::Runtime<AppState>) {
        for _ in 0..40 {
            if !rt.frame(0.1) {
                break;
            }
        }
    }

    fn key(rt: &mut rune::runtime::Runtime<AppState>, key: rune::Key) {
        rt.key(rune::KeyEvent { key, mods: Default::default() });
        settle_frames(rt);
    }

    /// The paths Tab goes through, from the first one until it comes round.
    fn tab_stops(rt: &mut rune::runtime::Runtime<AppState>) -> Vec<String> {
        let mut seen = Vec::new();
        for _ in 0..80 {
            key(rt, rune::Key::Tab);
            let now = rt.elements().into_iter().find(|e| e.focused).map(|e| e.path);
            match now {
                Some(path) if !seen.contains(&path) => seen.push(path),
                _ => break,
            }
        }
        seen
    }

    #[test]
    fn the_switch_says_what_it_is_in_the_smallest_window() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        let mut wrong = Vec::new();
        for lang in crate::i18n::Lang::ALL {
            crate::i18n::set_for_thread(lang);
            rune::text::set_language(Some(lang.code()));
            let named = |rt: &rune::runtime::Runtime<AppState>| {
                let name = t("license.commercial");
                let said = |e: &rune::ElementInfo| e.text.as_deref() == Some(&name) && !e.text_cut;
                rt.elements().iter().any(|e| e.path.contains("license-switch") && said(e))
            };
            let mut wide = state();
            demo(&mut wide, true, true);
            cloud::demo_closed(&mut wide);
            assert!(named(&window(wide, 1500.0)), "{}", lang.code());
            for (on, long_name, buttons) in [
                (false, false, false),
                (true, false, false),
                (true, true, false),
                (true, false, true),
                (true, true, true),
            ] {
                let mut s = state();
                demo(&mut s, true, on);
                cloud::demo_closed(&mut s);
                if long_name {
                    s.shell.voices[0].name = "Wilhelmina from the recordings of 2019".into();
                }
                s.shell.caption_preview = buttons.then(rune::CaptionView::default);
                let rt = window(s, 1040.0);
                let all = rt.elements();
                let case = format!("{} on={on} long={long_name} buttons={buttons}", lang.code());
                if named(&rt) {
                    wrong.push(format!("{case}: the switch has its name"));
                }
                let pill = all.iter().find(|e| e.key.as_deref() == Some("license-switch")).unwrap();
                assert_eq!((pill.role, pill.label.as_deref()), ("switch", Some(t("license.mode").as_str())), "{case}");
                let rect = |key: &str| {
                    all.iter().find(|e| e.key.as_deref() == Some(key)).map(|e| [e.rect[0], e.rect[0] + e.rect[2]])
                };
                let (brand, tabs, right) = (rect("brand").unwrap(), rect("tabs").unwrap(), rect("right").unwrap());
                let end = 1040.0 - if buttons { 3.0 * super::super::caption::CELL + 14.0 } else { 12.0 };
                let (gap_l, gap_r, over) = (tabs[0] - brand[1], right[0] - tabs[1], right[1] - end);
                if gap_l < 11.5 || gap_r < 11.5 || over > 0.5 {
                    wrong.push(format!("{case}: gaps {gap_l:.0} {gap_r:.0}, {over:.0} over the edge"));
                }
            }
        }
        assert!(wrong.is_empty(), "{}", wrong.join("\n"));
    }

    #[test]
    fn the_keyboard_reaches_grayed_items_and_their_reason() {
        let cases: [(Scene, &[&str]); 3] = [
            (scene_grayed_models, &["speak-model-holos", "speak-model-omnivoice"]),
            (scene_grayed_design, &["design-model-1"]),
            (scene_grayed_modules, &["module-grayed-omnivoice", "module-grayed-ukrainian"]),
        ];
        for (scene, grayed) in cases {
            let mut s = AppState::default();
            scene(&mut s);
            let mut rt = window(s, 1320.0);
            let stops = tab_stops(&mut rt);
            for key in grayed {
                assert!(stops.iter().any(|path| path.ends_with(key)), "Tab misses {key}: {stops:#?}");
            }
            for key in grayed {
                let stress = key.ends_with("holos") || key.ends_with("ukrainian");
                let why = if stress { t("license.why_stress") } else { t("license.why_model") };
                let said = |e: &rune::runtime::ElementInfo| e.text.as_deref().is_some_and(|said| said.ends_with(&why));
                assert!(rt.elements().iter().any(said), "{key} does not say why");
            }
        }
    }

    #[test]
    fn tab_scrolls_a_grayed_model_and_its_reason_into_view() {
        let mut s = AppState::default();
        scene_grayed_models(&mut s);
        let mut rt = window(s, 1040.0);
        for model in ["speak-model-holos", "speak-model-omnivoice"] {
            let focused = |rt: &rune::runtime::Runtime<AppState>| {
                rt.elements().iter().any(|e| e.focused && e.key.as_deref() == Some(model))
            };
            for _ in 0..80 {
                if focused(&rt) {
                    break;
                }
                key(&mut rt, rune::Key::Tab);
            }
            assert!(focused(&rt), "{model}");
            let all = rt.elements();
            let rect = |key: &str| all.iter().find(|e| e.key.as_deref() == Some(key)).expect(key).rect;
            let (menu, row) = (rect("speak-model-menu"), rect(model));
            assert!(
                row[1] >= menu[1] - 0.5 && row[1] + row[3] <= menu[1] + menu[3] + 0.5,
                "{model}: {row:?} outside {menu:?}"
            );
        }
    }

    #[test]
    fn a_grayed_model_is_not_picked_and_leaves_the_menu_open() {
        let mut s = AppState::default();
        scene_grayed_models(&mut s);
        s.speak.model = "zonos".into();
        let mut rt = window(s, 1320.0);
        let _ = rt.try_click("speak-model-omnivoice");
        settle_frames(&mut rt);
        assert_eq!((rt.state.speak.model.as_str(), rt.state.speak.model_menu), ("zonos", true));
    }

    #[test]
    fn tab_and_escape_stay_with_the_dialog() {
        let mut s = AppState::default();
        scene_dialog_buy(&mut s);
        let mut rt = window(s, 1040.0);
        let stops = tab_stops(&mut rt);
        assert!(stops.len() >= 2 && stops.iter().all(|path| path.contains("license-dialog")), "{stops:#?}");
        key(&mut rt, rune::Key::Escape);
        assert_eq!(rt.state.license.dialog, None);
    }

    /// A folder with a license of its own, and the key that signs it.
    struct Disk {
        dir: PathBuf,
        key: SigningKey,
        link: Link,
    }

    impl Drop for Disk {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    impl Disk {
        fn new(name: &str) -> Disk {
            static MADE: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
            let made = MADE.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let dir = std::env::temp_dir().join(format!("mimvox-license-{name}-{}-{made}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(&dir).unwrap();
            let key = SigningKey::from_bytes(&[7; 32]);
            let link = Link {
                data: dir.join("data"),
                config: dir.join("config"),
                keys: vec![key.verifying_key()],
                server: "http://127.0.0.1:9".into(),
            };
            Disk { dir, key, link }
        }

        fn license(id: &str, number: u32) -> License {
            License { v: 1, id: id.into(), number, name: "Test Buyer".into(), issued: "2026-12-16".into() }
        }

        fn receipt(&self, id: &str, state: State) -> String {
            let device = self.link.store().device().unwrap();
            seal(&Receipt { v: 1, license: id.into(), device, state, at: "now".into() }, &self.key)
        }

        fn file(&self, id: &str, number: u32) -> PathBuf {
            let file = self.dir.join(format!("{id}.json"));
            std::fs::write(&file, seal(&Self::license(id, number), &self.key)).unwrap();
            file
        }

        /// License `ID` with the receipt `state`, saved in Commercial mode.
        fn saved(self, state: State) -> Disk {
            let store = self.link.store();
            store.replace(&seal(&Self::license(ID, 427193), &self.key), &self.receipt(ID, state)).unwrap();
            store.set_commercial(true).unwrap();
            self
        }

        fn serve(mut self, id: &str, state: State) -> Disk {
            self.link.server = answering(self.receipt(id, state)).0;
            self
        }

        fn app(&self) -> AppState {
            let mut s = state();
            s.license.rules_seen = true;
            s.license.config = Some(self.link.config.clone());
            s.license.keys = self.link.keys.clone();
            s.license.server = self.link.server.clone();
            s.shell.data_dir = FullPath::full(&self.link.data).unwrap();
            s.license.read = Some(self.link.data.clone());
            s
        }

        fn started(&self) -> AppState {
            let mut s = self.app();
            started(&mut s, stored(&self.link));
            s
        }

        fn on_disk(&self) -> Mode {
            self.link.store().mode(&self.link.keys)
        }
    }

    fn answering(body: String) -> (String, std::sync::mpsc::Receiver<()>) {
        use std::io::{BufRead, BufReader, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let (asked, count) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            for mut conn in listener.incoming().flatten() {
                let _ = asked.send(());
                let mut reader = BufReader::new(conn.try_clone().unwrap());
                let mut length = 0;
                let mut line = String::new();
                while reader.read_line(&mut line).is_ok_and(|_| !line.trim().is_empty()) {
                    if let Some(n) = line.to_lowercase().strip_prefix("content-length:") {
                        length = n.trim().parse().unwrap();
                    }
                    line.clear();
                }
                let _ = reader.read_exact(&mut vec![0; length]);
                let _ = write!(
                    conn,
                    "HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: {}\r\n\r\n{body}",
                    body.len()
                );
            }
        });
        (url, count)
    }

    #[test]
    fn a_second_license_that_cannot_be_confirmed_changes_nothing() {
        let disk = Disk::new("second-offline").saved(State::Active);
        let mut s = disk.started();
        assert_eq!(mode(&s), ON);
        let result = take_file(&disk.link, disk.file("lic-2", 7));
        loaded(&mut s, result);
        settle(&mut s);
        assert_eq!((mode(&s), disk.on_disk()), (ON, ON));
        assert_eq!(s.license.said, Some(Said::key("license.no_server")));
        assert!(s.license.active && !s.license.checking);
    }

    #[test]
    fn a_second_license_the_server_refuses_changes_nothing() {
        for state in [State::Revoked, State::Moved] {
            let disk = Disk::new("second-refused").saved(State::Active).serve("lic-2", state);
            let mut s = disk.started();
            let result = take_file(&disk.link, disk.file("lic-2", 7));
            loaded(&mut s, result);
            settle(&mut s);
            assert_eq!((mode(&s), disk.on_disk()), (ON, ON));
            assert_eq!(s.license.said, Some(Said::key("license.not_accepted")));
        }
    }

    /// The user removes the license right after typing in a part and loads another one before the engine has the edit.
    fn loading_while_a_removal_waits(disk: &Disk) -> AppState {
        let mut s = disk.started();
        parts::typed(&mut s);
        remove(&mut s);
        let result = take_file(&disk.link, disk.file("lic-2", 7));
        loaded(&mut s, result);
        parts::answer_note(&mut s, Ok(serde_json::json!({})));
        settle(&mut s);
        s
    }

    #[test]
    fn a_license_loaded_while_the_removal_of_another_waits_stays() {
        let disk = Disk::new("loaded-while-removing").saved(State::Active).serve("lic-2", State::Active);
        let s = loading_while_a_removal_waits(&disk);
        let second = Mode::Commercial { number: 7 };
        assert_eq!((mode(&s), disk.on_disk()), (second, second));
    }

    #[test]
    fn a_license_goes_although_another_one_could_not_be_loaded_while_its_removal_waited() {
        let disk = Disk::new("not-loaded-while-removing").saved(State::Active);
        let s = loading_while_a_removal_waits(&disk);
        assert_eq!((mode(&s), disk.on_disk(), number(&s)), (Mode::Personal, Mode::Personal, None));
    }

    #[test]
    fn a_confirmed_second_license_takes_over_when_the_book_ends() {
        let disk = Disk::new("second").saved(State::Active).serve("lic-2", State::Active);
        let mut s = disk.started();
        let result = take_file(&disk.link, disk.file("lic-2", 7));
        s.book.start_req = Some(1);
        loaded(&mut s, result);
        assert!(!settle(&mut s));
        assert_eq!(mode(&s), ON, "the book ends under the license it began with");
        s.book.start_req = None;
        assert!(settle(&mut s));
        let second = Mode::Commercial { number: 7 };
        assert_eq!((mode(&s), disk.on_disk()), (second, second));
        assert!(!settle(&mut s), "applied once");
    }

    #[test]
    fn a_loaded_license_goes_on_from_the_dialog_to_commercial_mode() {
        let disk = Disk::new("first").serve("lic-2", State::Active);
        let mut s = disk.app();
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::Buy));
        let result = take_file(&disk.link, disk.file("lic-2", 7));
        loaded(&mut s, result);
        assert_eq!((mode(&s), s.license.dialog), (Mode::Commercial { number: 7 }, None));
        assert_eq!(disk.on_disk(), Mode::Commercial { number: 7 });
    }

    #[test]
    fn a_license_file_opened_from_outside_is_taken_once_the_stored_one_is_read() {
        let disk = Disk::new("opened").serve("lic-2", State::Active);
        let mut s = disk.app();
        let file = disk.file("lic-2", 7).with_extension(mimvox_license::EXTENSION);
        open_files(&mut s, &[disk.dir.join("book.epub")]);
        assert_eq!(s.license.opened, None);
        open_files(&mut s, &[disk.dir.join("book.epub"), file.clone()]);
        assert_eq!(s.license.opened, Some(file));

        s.license.reading = true;
        assert!(!take_opened(&mut s) && s.license.dialog.is_none());
        s.license.reading = false;
        assert!(take_opened(&mut s));
        assert_eq!((s.license.dialog, s.license.checking, &s.license.opened), (Some(Dialog::Buy), true, &None));
        assert!(!take_opened(&mut s));

        let mut without_key = disk.app();
        without_key.license.available = false;
        open_files(&mut without_key, &[disk.dir.join("a.mvxlic")]);
        assert_eq!(without_key.license.opened, None);
    }

    #[test]
    fn an_opened_file_of_the_stored_license_goes_to_commercial_mode() {
        let disk = Disk::new("opened-stored").saved(State::Active).serve(ID, State::Active);
        let mut s = disk.started();
        choose(&mut s, false);
        assert_eq!(mode(&s), Mode::Personal);
        took_opened(&mut s, take_file(&disk.link, disk.file(ID, 427193)), true);
        assert_eq!((mode(&s), s.license.dialog, disk.on_disk()), (ON, None, ON));

        let mut s = disk.started();
        choose(&mut s, false);
        std::fs::write(disk.dir.join("bad.mvxlic"), "{}").unwrap();
        took_opened(&mut s, take_file(&disk.link, disk.dir.join("bad.mvxlic")), true);
        assert_eq!((mode(&s), s.license.said.clone()), (Mode::Personal, Some(Said::key("license.bad_file"))));
    }

    #[test]
    fn a_bad_file_says_what_is_wrong() {
        let disk = Disk::new("bad-file").saved(State::Active);
        let file = disk.dir.join("bad.json");
        let newer = r#"{"mimvox_licence":2,"payload":"","signature":""}"#;
        for (text, said) in [("<html>", "license.bad_file"), ("{}", "license.bad_file"), (newer, "license.too_new")] {
            std::fs::write(&file, text).unwrap();
            let mut s = disk.started();
            loaded(&mut s, take_file(&disk.link, file.clone()));
            let expected =
                if said == "license.too_new" { Said::key("license.too_new") } else { Said::key("license.bad_file") };
            assert_eq!((s.license.said.clone(), mode(&s)), (Some(expected), ON), "{text}");
        }
        std::fs::remove_file(&file).unwrap();
        assert!(take_file(&disk.link, file).is_err());
        assert_eq!(disk.on_disk(), ON);
    }

    #[test]
    fn the_start_restores_the_mode_or_says_why_it_cannot() {
        for (state, expected, notice) in [
            (State::Active, ON, None),
            (State::Moved, Mode::Personal, Some(Notice::Moved)),
            (State::Revoked, Mode::Personal, Some(Notice::Revoked)),
        ] {
            let disk = Disk::new("start").saved(state);
            let mut s = disk.started();
            assert_eq!((mode(&s), &s.license.notice), (expected, &notice));
            assert_eq!(disk.link.store().wants_commercial(), expected == ON, "the saved mode agrees");
            let id = ID.to_owned();
            answered(&mut s, &id, true, Outcome::Active);
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (expected, &None), "active again, but nobody asked to switch");
        }
    }

    #[test]
    fn the_start_reads_the_folder_once_and_again_when_it_changes() {
        let disk = Disk::new("folder").saved(State::Active);
        let mut s = disk.started();
        assert_eq!(mode(&s), ON);
        settle(&mut s);
        assert_eq!(mode(&s), ON, "the same folder is not read again");
        let other = disk.dir.join("other");
        s.shell.data_dir = FullPath::full(&other).unwrap();
        settle(&mut s);
        assert_eq!((mode(&s), s.license.license.is_none()), (Mode::Personal, true));
        assert_eq!(s.license.read.as_deref(), Some(other.as_path()));
        assert!(s.license.available && s.license.rules_seen && s.license.keys == disk.link.keys);
        assert_eq!(disk.on_disk(), ON, "the folder left behind keeps its mode");
    }

    #[test]
    fn a_mode_that_cannot_be_saved_does_not_change_and_asks_nobody() {
        let disk = Disk::new("full").saved(State::Active);
        let mut s = disk.started();
        choose(&mut s, false);
        let (server, asked) = answering(String::new());
        s.license.server = server;
        s.license.asking = false;
        std::fs::create_dir_all(disk.link.data.join("licence/mode/in-the-way")).unwrap();
        choose(&mut s, true);
        assert_eq!((mode(&s), s.license.asking), (Mode::Personal, false));
        assert_eq!(s.shell.toasts.len(), 1);
        assert!(asked.recv_timeout(std::time::Duration::from_millis(300)).is_err());
    }

    #[test]
    fn one_check_at_a_time() {
        let disk = Disk::new("one-check").saved(State::Active);
        let mut s = disk.app();
        let (server, asked) = answering(disk.receipt(ID, State::Active));
        s.license.server = server;
        s.license.license = Some(Disk::license(ID, 427193));
        s.license.active = true;
        for on in [true, false, true, false, true] {
            choose(&mut s, on);
        }
        assert!(asked.recv_timeout(std::time::Duration::from_secs(20)).is_ok());
        assert!(asked.recv_timeout(std::time::Duration::from_millis(500)).is_err());
    }

    #[test]
    fn a_license_the_cloud_calls_revoked_is_checked() {
        for (refused, checks) in [(Refused::Revoked, true), (Refused::NotActive, false), (Refused::Closed, false)] {
            let disk = Disk::new("cloud-revoked").saved(State::Active);
            let mut s = disk.app();
            let (server, asked) = answering(disk.receipt(ID, State::Revoked));
            s.license.server = server;
            s.license.license = Some(Disk::license(ID, 427193));
            (s.license.active, s.license.commercial) = (true, true);
            cloud::told(&mut s, 0, ID, News::Balance(Err(refused)));
            assert_eq!(s.license.asking, checks);
            assert_eq!(
                asked.recv_timeout(std::time::Duration::from_millis(if checks { 20_000 } else { 300 })).is_ok(),
                checks
            );
        }
    }

    #[test]
    fn a_license_the_cloud_calls_revoked_is_called_so_only_once_the_mode_has_ended() {
        for (outcome, expected, notice) in [
            (Outcome::Active, ON, None),
            (Outcome::Unreachable("no answer".into()), ON, None),
            (Outcome::Revoked, Mode::Personal, Some(Notice::Revoked)),
        ] {
            let mut s = with_license(true);
            s.license.commercial = true;
            cloud::told(&mut s, 0, ID, News::Balance(Err(Refused::Revoked)));
            assert_eq!((mode(&s), &s.license.notice), (ON, &None));
            assert_eq!(cloud::words(&s), Some(t("license.not_accepted")), "before the check has answered");
            answered(&mut s, ID, false, outcome);
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (expected, &notice));
            assert_eq!(cloud::words(&s), Some(t("license.not_accepted")));
        }
    }

    #[test]
    fn an_active_answer_never_switches_by_itself() {
        let mut s = commercial();
        answered(&mut s, ID, false, Outcome::Moved);
        settle(&mut s);
        assert_eq!((mode(&s), s.license.commercial), (Mode::Personal, false));
        answered(&mut s, ID, true, Outcome::Active);
        settle(&mut s);
        assert_eq!((mode(&s), &s.license.notice), (Mode::Personal, &None), "and the banner is gone");
    }

    #[test]
    fn the_first_time_dialog_waits_for_the_job_and_switches_once() {
        for from in [Dialog::First, Dialog::Move, Dialog::Buy] {
            let mut s = with_license(from == Dialog::First);
            s.license.rules_seen = from == Dialog::Move;
            s.license.dialog = Some(from);
            s.book.start_req = Some(1);
            if from == Dialog::First {
                accept_rules(&mut s);
            } else {
                answered(&mut s, ID, true, Outcome::Active);
            }
            assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, None), "{from:?}");
            assert!(s.shell.toasts.iter().any(|shown| shown.text == t("modules.busy_book")));
            assert!(!settle(&mut s));
            s.book.start_req = None;
            assert!(settle(&mut s));
            assert_eq!(mode(&s), ON, "{from:?}");
            choose(&mut s, false);
            assert!(!settle(&mut s), "applied once");
            assert_eq!(mode(&s), Mode::Personal);
        }
    }

    #[test]
    fn accepting_the_rules_of_a_lost_license_does_not_switch() {
        let mut s = with_license(true);
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::First));
        answered(&mut s, ID, false, Outcome::Moved);
        accept_rules(&mut s);
        assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, None));
    }

    #[test]
    fn a_license_lost_while_the_switch_waits_does_not_switch() {
        let mut s = with_license(true);
        s.license.rules_seen = true;
        s.book.start_req = Some(1);
        enter(&mut s);
        answered(&mut s, ID, false, Outcome::Revoked);
        s.book.start_req = None;
        settle(&mut s);
        assert_eq!((mode(&s), s.license.active), (Mode::Personal, false));
    }

    /// Saved Commercial modes without a receipt that counts, and the number each should come back with.
    fn broken() -> Vec<(&'static str, Disk, u32)> {
        let disk = |name: &str| Disk::new(name).saved(State::Active);
        let receipt = |disk: &Disk| disk.link.data.join("licence/receipt");
        let (gone, damaged, half) = (disk("receipt-gone"), disk("receipt-damaged"), disk("half-replaced"));
        std::fs::remove_file(receipt(&gone)).unwrap();
        std::fs::write(receipt(&damaged), "<html>").unwrap();
        half.link.store().save_license(&seal(&Disk::license("lic-2", 7), &half.key)).unwrap();
        vec![
            ("receipt gone", gone, 427193),
            ("receipt damaged", damaged, 427193),
            ("only the license replaced", half, 7),
        ]
    }

    /// What the thread of [`ask`] posts, done here.
    fn reply(s: &mut AppState, link: &Link) {
        assert!(s.license.asking, "the server is asked");
        let outcome = check(link, false);
        s.license.asking = false;
        let id = s.license.license.as_ref().unwrap().id.clone();
        answered(s, &id, false, outcome);
    }

    #[test]
    fn a_lost_receipt_keeps_the_wish_until_the_server_confirms_it() {
        for (name, disk, number) in broken() {
            for start in 1..=2 {
                let mut s = disk.started();
                reply(&mut s, &disk.link);
                settle(&mut s);
                assert_eq!(mode(&s), Mode::Personal, "{name}, start {start}");
                assert!(s.license.notice.is_some(), "{name}, start {start}: nothing says why");
                assert!(disk.link.store().wants_commercial(), "{name}, start {start}: the wish is lost");
            }
            let disk = disk.serve(if number == 7 { "lic-2" } else { ID }, State::Active);
            let mut s = disk.started();
            reply(&mut s, &disk.link);
            let on = Mode::Commercial { number };
            assert_eq!((mode(&s), disk.on_disk()), (on, on), "{name}");
            assert!(s.license.notice.is_none() && s.license.dialog.is_none(), "{name}");
            assert_eq!(mode(&disk.started()), on, "{name}: the next start needs no server");
        }
    }

    #[test]
    fn a_lost_receipt_of_a_moved_license_ends_the_wish_and_says_so() {
        let mut disks = broken();
        let disk = disks.remove(0).1.serve(ID, State::Moved);
        let mut s = disk.started();
        reply(&mut s, &disk.link);
        settle(&mut s);
        assert_eq!(mode(&s), Mode::Personal);
        assert!(!disk.link.store().wants_commercial());
        assert_eq!(s.license.notice, Some(Notice::Moved));
    }

    #[test]
    fn a_restart_remembers_that_the_license_was_lost_until_the_user_chooses() {
        for state in [State::Moved, State::Revoked] {
            let disk = Disk::new("lost").saved(state);
            for start in 1..=3 {
                assert!(is_lost(&disk.started()), "{state:?}, start {start}");
            }
            disk.link.store().save_receipt(&disk.receipt(ID, State::Active)).unwrap();
            let mut s = disk.started();
            assert!(is_lost(&s) && usable(&s));
            choose(&mut s, true);
            assert_eq!((mode(&s), mode(&disk.started())), (ON, ON));
            choose(&mut s, false);
            assert!(!is_lost(&s) && !is_lost(&disk.started()));
        }
        for (name, disk, _) in broken() {
            assert!(is_lost(&disk.started()), "{name}: not confirmed yet");
        }
    }

    /// The mode after these presses and whether it is a lost license, in the app and at its next start. `typed`: they
    /// came right after typing in a part, and the engine stored it later.
    fn after_presses(commercial: bool, presses: &[fn(&mut AppState)], typed: bool) -> (Mode, bool, bool) {
        let disk = Disk::new("removed-later").saved(State::Active);
        let mut s = disk.started();
        if !commercial {
            choose(&mut s, false);
        }
        if typed {
            parts::typed(&mut s);
        }
        presses.iter().for_each(|press| press(&mut s));
        if typed {
            parts::answer_note(&mut s, Ok(serde_json::json!({})));
            settle(&mut s);
        }
        (mode(&s), is_lost(&s), is_lost(&disk.started()))
    }

    #[test]
    fn a_removal_that_waits_for_the_edit_of_a_part_ends_as_one_that_does_not() {
        type Press = fn(&mut AppState);
        let [to_commercial, to_personal, removal]: [Press; 3] = [|s| choose(s, true), |s| choose(s, false), remove];
        let cases: [(&str, bool, &[Press], bool); 5] = [
            ("in Commercial mode", true, &[removal], true),
            ("in Personal mode", false, &[removal], false),
            ("after the switch to Personal", true, &[to_personal, removal], false),
            ("before the switch to Personal", true, &[removal, to_personal], true),
            ("after the switch to Commercial", false, &[to_commercial, removal], true),
        ];
        for (what, commercial, presses, lost) in cases {
            let ends = [false, true].map(|typed| after_presses(commercial, presses, typed));
            assert_eq!(ends, [(Mode::Personal, lost, lost); 2], "{what}");
        }
    }

    #[test]
    fn a_license_removed_in_commercial_mode_is_a_lost_one() {
        let disk = Disk::new("removed").saved(State::Active);
        let mut s = disk.started();
        remove(&mut s);
        assert!(mode(&s) == Mode::Personal && is_lost(&s) && is_lost(&disk.started()));
        let disk = Disk::new("removed-personal").saved(State::Active);
        let mut s = disk.started();
        choose(&mut s, false);
        remove(&mut s);
        assert!(!is_lost(&s) && !is_lost(&disk.started()));
    }

    #[test]
    fn a_lost_license_file_keeps_the_wish_until_it_is_back() {
        let disk = Disk::new("license-gone").saved(State::Active).serve(ID, State::Active);
        let file = disk.link.data.join("licence/licence");
        let good = std::fs::read(&file).unwrap();
        for bad in [None, Some("<html>")] {
            std::fs::remove_file(&file).unwrap();
            if let Some(bad) = bad {
                std::fs::write(&file, bad).unwrap();
            }
            for _ in 0..2 {
                let s = disk.started();
                assert_eq!((mode(&s), s.license.asking), (Mode::Personal, false));
                assert!(s.license.notice.is_some(), "nothing says why");
                assert!(disk.link.store().wants_commercial(), "the wish is lost");
            }
            std::fs::write(&file, &good).unwrap();
            assert_eq!(mode(&disk.started()), ON);
        }
        std::fs::remove_file(&file).unwrap();
        let mut s = disk.started();
        let result = take_file(&disk.link, disk.file(ID, 427193));
        loaded(&mut s, result);
        assert_eq!((mode(&s), disk.on_disk(), s.license.dialog), (ON, ON, None), "loading it again is enough");
    }

    #[test]
    fn a_late_confirmation_waits_for_the_engine_and_choosing_personal_ends_the_wish() {
        for personal in [false, true] {
            let mut disks = broken();
            let disk = disks.remove(0).1.serve(ID, State::Active);
            let mut s = disk.app();
            let ready = std::mem::take(&mut s.shell.engine);
            s.shell.components = None;
            started(&mut s, stored(&disk.link));
            reply(&mut s, &disk.link);
            assert!(!settle(&mut s));
            assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, None));
            assert!(s.shell.toasts.is_empty(), "nobody pressed anything");
            if personal {
                choose(&mut s, false);
            }
            s.shell.engine = ready;
            settle(&mut s);
            assert_eq!(mode(&s), if personal { Mode::Personal } else { ON });
            assert_eq!(disk.link.store().wants_commercial(), !personal);
            assert!(s.license.dialog.is_none());
        }
    }

    #[test]
    fn removing_the_license_drops_the_one_that_waits() {
        let mut s = commercial();
        s.license.arrived = Some(Disk::license("lic-2", 7));
        remove(&mut s);
        settle(&mut s);
        assert!(s.license.license.is_none() && !s.license.active);
    }

    #[test]
    fn the_banner_says_why_it_is_personal_and_offers_the_way_back() {
        let cases: [(Scene, String, &str, Option<Dialog>); 4] = [
            (scene_moved, t("license.moved"), "license-banner-use", Some(Dialog::Move)),
            (scene_unconfirmed, t("license.unconfirmed"), "license-banner-use", Some(Dialog::Confirm)),
            (scene_file_lost, t("license.file_lost"), "license-banner-load", None),
            (scene_engine_refused, t("license.engine_refused"), "license-banner-again", Some(Dialog::First)),
        ];
        for (scene, said, button, dialog) in cases {
            let mut s = AppState::default();
            scene(&mut s);
            let mut rt = window(s, 1040.0);
            assert!(rt.elements().iter().any(|e| e.text.as_deref() == Some(&said)), "{said}");
            assert!(rt.elements().iter().any(|e| e.key.as_deref() == Some(button)), "{button}");
            if dialog.is_some() {
                rt.click(button);
                assert_eq!(rt.state.license.dialog, dialog);
            }
        }
    }

    #[test]
    fn settings_say_that_the_second_license_waits() {
        let mut s = AppState::default();
        scene_settings_next(&mut s);
        let rt = window(s, 1040.0);
        let said = tf("license.next", &[("number", &"MVX-0531206")]);
        assert!(rt.elements().iter().any(|e| e.text.as_deref() == Some(&said)), "{said}");
    }

    struct Seen {
        key: String,
        name: String,
        help: String,
        disabled: bool,
    }

    fn seen(rt: &rune::runtime::Runtime<AppState>) -> Vec<Seen> {
        fn walk(node: &serde_json::Value, out: &mut Vec<Seen>) {
            let get = |key: &str| node[key].as_str().unwrap_or_default().to_owned();
            let disabled = node["states"].as_array().is_some_and(|all| all.iter().any(|state| state == "disabled"));
            out.push(Seen { key: get("key"), name: get("name"), help: get("description"), disabled });
            node["children"].as_array().into_iter().flatten().for_each(|child| walk(child, out));
        }
        let mut out = Vec::new();
        walk(&rt.accessibility_json(), &mut out);
        out
    }

    type Scene = fn(&mut AppState);
    type Place = (&'static str, Scene, Vec<(&'static str, String)>, Vec<&'static str>);

    /// Each place with a list: what is grayed there and why, then what still works.
    fn grayed_places() -> Vec<Place> {
        let (voice, made) = (t("license.why_voice"), t("license.why_made"));
        vec![
            (
                "voice menu",
                scene_grayed_voices,
                vec![("voice-narrator", voice.clone()), ("voice-martin-eden-narrator", voice.clone())],
                vec!["voice-my-voice", "voice-quick", "voice-martin-eden-men"],
            ),
            (
                "voices",
                scene_grayed_voices_screen,
                vec![("voice-use-narrator", voice.clone()), ("voice-use-martin-eden-narrator", voice.clone())],
                vec!["voice-use-quick", "voice-use-martin-eden-men"],
            ),
            (
                "takes",
                scene_grayed_takes,
                vec![
                    ("design-keep-take-4", voice.clone()),
                    ("design-export-take-4", voice),
                    ("design-export-take-2", t("license.why_take")),
                ],
                vec![
                    "design-play-take-4",
                    "design-folder-take-4",
                    "design-keep-take-2",
                    "design-keep-take-5",
                    "design-export-take-5",
                ],
            ),
            (
                "history",
                scene_grayed_history,
                vec![("export-take1", made.clone())],
                vec!["play1", "reveal1", "trash-take1", "export-take2"],
            ),
            (
                "edit history",
                |s| {
                    super::super::redub::scenes().iter().find(|(name, _)| *name == "redub_history").unwrap().1(s);
                    demo(s, true, true);
                    s.redub.history[0].personal = true;
                },
                vec![("export-h1", made)],
                vec!["ab-res-h1", "reveal-h1", "open-h1", "trash-redub1", "export-h3"],
            ),
        ]
    }

    fn shown(scene: Scene, on: bool) -> (Vec<Seen>, usize) {
        let mut s = AppState::default();
        scene(&mut s);
        s.license.commercial = on;
        let rt = sized(s, (1320.0, 2400.0));
        let badge = t("license.personal_only");
        (seen(&rt), rt.elements().iter().filter(|e| e.text.as_deref() == Some(&badge)).count())
    }

    #[test]
    fn every_place_grays_what_is_personal_only() {
        for (place, scene, grayed, usable) in grayed_places() {
            let (all, badges) = shown(scene, true);
            let find = |key: &str| {
                let keys = || all.iter().map(|e| e.key.as_str()).collect::<Vec<_>>();
                all.iter().find(|e| e.key == key).unwrap_or_else(|| panic!("{place}: no {key} in {:?}", keys()))
            };
            for (key, why) in &grayed {
                let e = find(key);
                assert!(
                    e.disabled && e.help == *why && !e.name.is_empty(),
                    "{place}: {key} {:?}",
                    (e.disabled, &e.help)
                );
            }
            for key in usable {
                assert!(!find(key).disabled, "{place}: {key} is for both modes");
            }
            assert!(badges > 0, "{place}: no badge");
        }
    }

    #[test]
    fn nothing_is_grayed_in_personal() {
        for (place, scene, grayed, usable) in grayed_places() {
            let (all, badges) = shown(scene, false);
            for key in grayed.iter().map(|(key, _)| *key).chain(usable) {
                let e = all.iter().find(|e| e.key == key).unwrap_or_else(|| panic!("{place}: no {key}"));
                assert!(!e.disabled, "{place}: {key}");
            }
            assert_eq!(badges, 0, "{place}");
        }
    }

    #[test]
    fn renaming_and_deleting_a_grayed_voice_work() {
        let (all, _) = shown(scene_grayed_voices_screen, true);
        for what in [t("voices.rename"), t("voices.delete")] {
            let buttons: Vec<_> = all.iter().filter(|e| e.name == what).collect();
            assert!(buttons.len() >= 6 && buttons.iter().all(|e| !e.disabled), "{what}");
        }
    }

    #[test]
    fn tab_reaches_every_grayed_row() {
        let cases: [(Scene, &str); 7] = [
            (scene_grayed_voices, "voice-narrator"),
            (scene_grayed_voices_screen, "voice-personal-narrator"),
            (scene_grayed_takes, "design-personal-take-4"),
            (scene_grayed_takes, "design-personal-take-2"),
            (scene_grayed_history, "take-personal1"),
            (super::super::queue::view::scene_both_modes, "queue-personal100"),
            (scene_grayed_books, "book-personal-under-the-old-lime-tree-20261113-101500"),
        ];
        for (scene, key) in cases {
            let mut s = AppState::default();
            scene(&mut s);
            let stops = tab_stops(&mut sized(s, (1320.0, 2400.0)));
            assert!(stops.iter().any(|path| path.ends_with(key)), "Tab misses {key}: {stops:#?}");
        }
    }

    #[test]
    fn a_grayed_voice_is_not_picked_and_leaves_the_menu_open() {
        let mut s = AppState::default();
        scene_grayed_voices(&mut s);
        let mut rt = window(s, 1320.0);
        let _ = rt.try_click("voice-narrator");
        settle_frames(&mut rt);
        assert_eq!((rt.state.shell.active_voice.as_deref(), rt.state.shell.voice_menu_open), (Some("my-voice"), true));
        voices::select(&mut rt.state, "narrator");
        assert_eq!(rt.state.shell.active_voice.as_deref(), Some("my-voice"));
        rt.click("voice-quick");
        assert_eq!((rt.state.shell.active_voice.as_deref(), rt.state.shell.voice_menu_open), (Some("quick"), false));
    }

    #[test]
    fn a_name_cut_short_by_the_badge_is_whole_in_the_tooltip() {
        let mut s = AppState::default();
        scene_grayed_voices(&mut s);
        for v in &mut s.shell.voices {
            v.name += " from the recordings of the second summer by the sea";
        }
        let (_, book) = shell::voices_for_choice(&s);
        let names: Vec<_> =
            book.iter().map(|v| (format!("voice-{}", v.id), v.name.clone(), v.not_commercial)).collect();
        let rt = window(s, 1320.0);
        let all = rt.elements();
        assert!(names.iter().any(|(.., grayed)| *grayed) && names.iter().any(|(.., grayed)| !grayed));
        for (key, name, grayed) in names {
            let row = all.iter().find(|e| e.key.as_deref() == Some(&key)).expect(&key);
            let help = format!("{:?}", row.help);
            assert!(help.contains(&name) && help.contains(&t("license.why_voice")) == grayed, "{key}: {help}");
        }
    }

    #[test]
    fn a_long_voice_menu_scrolls_and_lists_the_grayed_last() {
        let mut s = AppState::default();
        scene_grayed_voices(&mut s);
        for i in 0..200 {
            let id = format!("old-{i}");
            s.shell
                .voices
                .insert(0, VoiceInfo { name: id.clone(), id, not_commercial: i % 2 == 0, ..Default::default() });
        }
        let (own, _) = shell::voices_for_choice(&s);
        let first = own.iter().position(|v| v.not_commercial).unwrap();
        assert!(own[first..].iter().all(|v| v.not_commercial));
        let rt = window(s, 1040.0);
        let all = rt.elements();
        let rect = |key: &str| all.iter().find(|e| e.key.as_deref() == Some(key)).expect(key).rect;
        let (menu, last) = (rect("voice-menu"), rect("menu-new"));
        assert!(menu[1] + menu[3] <= 620.0 && last[1] + last[3] <= 620.0, "{menu:?} {last:?}");
    }

    #[test]
    fn a_grayed_active_voice_is_not_replaced() {
        use super::super::{redub, speak};
        let mut s = commercial();
        choose(&mut s, false);
        s.shell.voices[0].not_commercial = true;
        s.shell.asked = Some(Vec::new());
        s.speak.text.edit = rune::TextEdit::new("Hello.");
        let id = s.shell.active_voice.clone();
        assert!(id.is_some() && !speak::active_is_grayed(&s));
        choose(&mut s, true);
        assert_eq!(s.shell.active_voice, id);
        assert!(speak::active_is_grayed(&s));
        speak::generate(&mut s);
        assert_eq!(s.shell.toasts.last().unwrap().text, t("license.choose_voice"));
        assert!(s.shell.asked.as_ref().unwrap().is_empty(), "the engine was asked");
        assert_eq!(s.queue.open(), 0);
        let why = t("license.why_voice");
        let rt = window(s, 1320.0);
        let all = rt.elements();
        let pill = all.iter().find(|e| e.key.as_deref() == Some("voice-pill")).unwrap();
        let name = all.iter().find(|e| e.key.as_deref() == Some("voice-pill-name")).unwrap();
        assert_eq!((pill.help.as_deref(), name.opacity), (Some(why.as_str()), GRAYED));
        let mut s = rt.state;
        redub::scenes().iter().find(|(name, _)| *name == "redub_dub_ready").unwrap().1(&mut s);
        demo(&mut s, true, true);
        s.shell.voices[0].not_commercial = true;
        assert!(seen(&window(s, 1320.0)).iter().any(|e| e.name == t("license.choose_voice")), "Edit says it too");
    }

    fn running() -> AppState {
        let mut s = with_license(true);
        s.license.rules_seen = true;
        s.shell.engine_mode = Some(Mode::Personal);
        s
    }

    fn hello(commercial: bool, license: Option<&str>) -> EngineMsg {
        EngineMsg::Ready(Box::new(Hello { commercial, license: license.map(str::to_owned), ..Default::default() }))
    }

    fn exited() -> EngineMsg {
        EngineMsg::Exited { code: Some(1), stderr_tail: String::new() }
    }

    fn starts(s: &mut AppState) -> Vec<Mode> {
        std::mem::take(&mut s.shell.engine_starts)
    }

    #[test]
    fn changing_the_mode_restarts_the_engine_once() {
        let mut s = running();
        choose(&mut s, true);
        assert_eq!(starts(&mut s), [ON]);
        choose(&mut s, true);
        settle(&mut s);
        assert!(starts(&mut s).is_empty());
        shell::engine_says(&mut s, &hello(true, Some("MVX-0427193")));
        assert!(matches!(s.shell.engine, EngineStatus::Ready { .. }));
        assert!(starts(&mut s).is_empty() && mode(&s) == ON);
        choose(&mut s, false);
        assert_eq!(starts(&mut s), [Mode::Personal]);
    }

    #[test]
    fn the_engine_restarts_only_when_the_book_has_ended() {
        let mut s = running();
        s.book.start_req = Some(1);
        choose(&mut s, true);
        settle(&mut s);
        assert_eq!((mode(&s), starts(&mut s)), (Mode::Personal, vec![]));
        s.book.start_req = None;
        choose(&mut s, true);
        assert_eq!(starts(&mut s), [ON]);
    }

    #[test]
    fn every_kind_of_work_holds_the_mode() {
        let mut wrong = Vec::new();
        for asked in shell::all_asked() {
            let mut s = commercial();
            (asked.ask)(&mut s);
            assert!((asked.asks)(&s), "{}", asked.what);
            let (said, wanted) = (waits(&s), asked.waits.map(t));
            if said != wanted {
                wrong.push(format!("{}: {said:?}, not {wanted:?}", asked.what));
            }
        }
        assert!(wrong.is_empty(), "{wrong:#?}");
    }

    #[test]
    fn the_mode_waits_for_an_export_and_a_voice_import() {
        for what in ["an export", "a video", "a voice import"] {
            for unasked in [false, true] {
                let asked = shell::all_asked().find(|a| a.what == what).expect(what);
                let mut s = running();
                if unasked {
                    s.license.commercial = true;
                    s.shell.engine_mode = Some(ON);
                }
                let before = mode(&s);
                (asked.ask)(&mut s);
                if unasked {
                    answered(&mut s, ID, false, Outcome::Moved);
                } else {
                    choose(&mut s, true);
                }
                assert!(!settle(&mut s));
                assert_eq!((mode(&s), starts(&mut s)), (before, vec![]), "{what}, unasked {unasked}");
                let refused = Err(crate::engine::protocol::EngineError::new("internal", "no"));
                shell::engine_says(&mut s, &EngineMsg::Response { id: 7, result: refused });
                assert!(!(asked.asks)(&s), "{what}");
                if !unasked {
                    choose(&mut s, true);
                }
                assert_eq!(settle(&mut s), unasked);
                let after = if unasked { Mode::Personal } else { ON };
                assert_eq!((mode(&s), starts(&mut s)), (after, vec![after]), "{what}, unasked {unasked}");
            }
        }
    }

    #[test]
    fn the_mode_waits_for_a_program_that_uses_the_api() {
        use crate::engine::{EngineClient, EngineConfig};
        let python = std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default())
            .flat_map(|dir| ["python3", "python", "python.exe"].map(|name| dir.join(name)))
            .find(|p| {
                p.is_file() && std::process::Command::new(p).arg("--version").output().is_ok_and(|o| o.status.success())
            })
            .expect("python3 on PATH");
        let disk = Disk::new("api");
        let runtime = disk.dir.join("runtime.toml");
        let python = python.display().to_string().replace('\\', "/");
        std::fs::write(&runtime, format!("[python]\nengine = \"{python}\"\n")).unwrap();
        let data = disk.dir.join("data");
        std::fs::create_dir_all(&data).unwrap();
        let cfg = EngineConfig {
            runtime_toml: FullPath::full(runtime).unwrap(),
            engine_src: FullPath::full(Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/fake_engine_src")).unwrap(),
            data_dir: FullPath::full(data).unwrap(),
        };
        let mut s = commercial();
        s.shell.engine_mode = Some(ON);
        let hub = s.api.hub.clone();
        let client = EngineClient::spawn(&cfg, hub.sink()).unwrap();
        hub.attach(client);
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let mut events = hub.subscribe();
        let text = serde_json::json!({ "text": "One.", "voice_id": "fake-voice" });
        rt.block_on(hub.call("tts.generate", text)).unwrap();

        answered(&mut s, ID, false, Outcome::Moved);
        assert!(!settle(&mut s));
        assert_eq!((waits(&s), starts(&mut s)), (Some(t("modules.busy_api")), vec![]));
        rt.block_on(async { while events.recv().await.unwrap().event != "tts.done" {} });
        assert!(settle(&mut s));
        assert_eq!((mode(&s), starts(&mut s)), (Mode::Personal, vec![Mode::Personal]));
        assert!(s.api.hub.take_engine().is_none(), "the old engine is let go");
    }

    #[test]
    fn nothing_waits_for_a_job_the_engine_ended_itself() {
        use super::super::train;
        use crate::engine::protocol::Event;
        let mut wrong = Vec::new();
        for what in [
            "speech",
            "an edit",
            "a video",
            "a clip from media",
            "a made clip",
            "a training",
            "the speakers",
            "a check of a file",
            "a book",
        ] {
            for code in ["cancelled", "internal"] {
                let mut s = running();
                match what {
                    "a training" => (s.train.phase, s.train.job) = (train::Phase::Running, Some("job-7".into())),
                    "a book" => {
                        let job = Some("job-7".into());
                        s.book.project =
                            Some(BookSummary { id: "b".into(), status: "running".into(), job, ..Default::default() });
                    }
                    _ => (shell::all_asked().find(|a| a.what == what).expect(what).ask)(&mut s),
                }
                let started = serde_json::json!({ "key": "k", "job": "job-7" });
                shell::engine_says(&mut s, &EngineMsg::Response { id: 7, result: Ok(started) });
                let mut end = Event {
                    event: "job.error".into(),
                    job: Some("job-6".into()),
                    data: serde_json::json!({ "code": code, "message": "Stopped." }),
                };
                shell::engine_says(&mut s, &EngineMsg::Event(end.clone()));
                assert!(waits(&s).is_some(), "{what}: another job ended");
                end.job = Some("job-7".into());
                shell::engine_says(&mut s, &EngineMsg::Event(end));
                if let Some(why) = waits(&s) {
                    wrong.push(format!("{what}, {code}: {why}"));
                }
            }
        }
        assert!(wrong.is_empty(), "{wrong:#?}");
    }

    #[test]
    fn nothing_waits_for_a_change_that_was_answered() {
        for what in ["a book forgotten", "a paused book canceled", "a book's settings", "a voice's language"] {
            for result in [Ok(serde_json::json!({})), Err(crate::engine::protocol::EngineError::new("internal", "no"))]
            {
                let mut s = running();
                (shell::all_asked().find(|a| a.what == what).expect(what).ask)(&mut s);
                assert!(waits(&s).is_some(), "{what}");
                shell::engine_says(&mut s, &EngineMsg::Response { id: 1, result });
                assert_eq!(waits(&s), None, "{what}");
            }
        }
    }

    #[test]
    fn nothing_waits_for_an_engine_that_is_gone() {
        let ends: [(&str, Scene, bool); 3] = [
            ("a restart", shell::restart_engine, false),
            ("a stop", shell::stop_engine, false),
            ("a crash", |s| shell::engine_says(s, &exited()), true),
        ];
        let mut wrong = Vec::new();
        for (end, stop, told) in ends {
            for asked in shell::all_asked() {
                let mut s = running();
                (asked.ask)(&mut s);
                stop(&mut s);
                if (asked.asks)(&s) {
                    wrong.push(format!("{} waits after {end}", asked.what));
                }
                let said: Vec<_> = s.shell.toasts.iter().map(|shown| shown.text.clone()).collect();
                if told != said.contains(&t("engine.stopped_title")) || (!told && !said.is_empty()) {
                    wrong.push(format!("{} after {end}: {said:?}", asked.what));
                }
            }
        }
        assert!(wrong.is_empty(), "{wrong:#?}");
    }

    #[test]
    fn an_engine_not_started_yet_is_not_restarted() {
        let mut s = running();
        s.shell.engine_mode = None;
        choose(&mut s, true);
        assert_eq!((mode(&s), starts(&mut s)), (ON, vec![]));
        assert_eq!(s.shell.engine_mode, None);
    }

    #[test]
    fn an_engine_that_does_not_start_in_commercial_goes_on_in_personal() {
        let mut s = running();
        choose(&mut s, true);
        starts(&mut s);
        shell::engine_says(&mut s, &exited());
        assert_eq!((mode(&s), &s.license.notice), (Mode::Personal, &Some(Notice::Engine)));
        assert_eq!(starts(&mut s), [Mode::Personal]);
        shell::engine_says(&mut s, &hello(false, None));
        assert!(matches!(s.shell.engine, EngineStatus::Ready { .. }));
        let rt = window(s, 1320.0);
        assert!(rt.elements().iter().any(|e| e.text.as_deref() == Some(&t("license.engine_refused"))));
        let mut s = rt.state;
        choose(&mut s, false);
        s.shell.engine = EngineStatus::Starting { since: 0.0 };
        shell::engine_says(&mut s, &exited());
        assert!(starts(&mut s).is_empty(), "a Personal engine that does not start is not tried again by itself");
        assert!(matches!(s.shell.engine, EngineStatus::Stopped { .. }));
    }

    #[cfg(unix)]
    #[test]
    fn an_engine_that_does_not_start_ends_commercial_even_when_the_folder_is_read_only() {
        use std::os::unix::fs::PermissionsExt;
        let disk = Disk::new("refused-read-only").saved(State::Active);
        let mut s = disk.started();
        s.shell.engine_mode = Some(ON);
        let folder = disk.link.data.join("licence");
        let allow = |mode| std::fs::set_permissions(&folder, std::fs::Permissions::from_mode(mode)).unwrap();
        allow(0o500);
        engine_refused(&mut s);
        allow(0o700);
        assert!(disk.link.store().wants_commercial(), "the mode was saved after all");
        assert_eq!((mode(&s), starts(&mut s)), (Mode::Personal, vec![Mode::Personal]));
    }

    #[test]
    fn a_crash_is_followed_by_a_restart_in_the_same_mode() {
        for on in [true, false] {
            let mut s = running();
            choose(&mut s, on);
            let wanted = mode(&s);
            let license = label(&s);
            shell::engine_says(&mut s, &hello(on, license.as_deref()));
            starts(&mut s);
            shell::engine_says(&mut s, &exited());
            assert_eq!((mode(&s), &s.license.notice), (wanted, &None), "a crash does not change the mode");
            assert!(starts(&mut s).is_empty());
            shell::restart_engine(&mut s);
            assert_eq!(starts(&mut s), [wanted]);
        }
    }

    #[test]
    fn the_header_never_claims_a_mode_the_engine_is_not_in() {
        let mut s = running();
        choose(&mut s, true);
        starts(&mut s);
        shell::engine_says(&mut s, &hello(false, None));
        assert_eq!((mode(&s), &s.license.notice), (Mode::Personal, &Some(Notice::Engine)));
        assert!(matches!(s.shell.engine, EngineStatus::Ready { .. }) && starts(&mut s).is_empty());

        let mut s = running();
        choose(&mut s, true);
        starts(&mut s);
        shell::engine_says(&mut s, &hello(true, Some("MVX-0000007")));
        assert_eq!((mode(&s), starts(&mut s)), (Mode::Personal, vec![Mode::Personal]), "another license");

        let mut s = running();
        shell::engine_says(&mut s, &hello(true, Some("MVX-0427193")));
        assert_eq!(mode(&s), Mode::Personal);
        assert!(matches!(s.shell.engine, EngineStatus::Stopped { .. }) && starts(&mut s).is_empty());
    }

    #[test]
    fn the_engine_waits_for_the_folder_to_be_read() {
        let disk = Disk::new("reading").saved(State::Active);
        let mut s = disk.app();
        s.license.read = None;
        assert!(reading(&s));
        settle(&mut s);
        assert!(reading(&s), "the thread has not answered");
        started(&mut s, stored(&disk.link));
        assert_eq!((reading(&s), mode(&s)), (false, ON));
        s.license.available = false;
        s.license.read = None;
        assert!(!reading(&s), "without a key nothing waits");
    }

    #[test]
    fn what_the_engine_leaves_out_is_grayed_too() {
        let mut s = commercial();
        let blocked = crate::engine::protocol::SpeechModel { id: "next".into(), ..Default::default() };
        let msg = EngineMsg::Ready(Box::new(Hello {
            commercial: true,
            license: label(&s),
            components: vec!["speech".into(), "zonos".into()],
            components_blocked: vec!["next_part".into()],
            speech_models_blocked: vec![blocked],
            ..Default::default()
        }));
        shell::engine_says(&mut s, &msg);
        assert!(
            personal_only(&s, Item::Model("next")).is_some() && personal_only(&s, Item::Module("next_part")).is_some()
        );
        assert!(s.shell.speech_models.iter().any(|m| m.id == "next"), "it stays in the list");
        assert_eq!(personal_only(&s, Item::Module("zonos")), None);
    }

    /// In Commercial mode, with a voice "old" of unknown origin beside the active one.
    fn with_old_voice() -> AppState {
        let mut s = commercial();
        s.shell.asked = Some(Vec::new());
        s.shell.voices.push(VoiceInfo {
            id: "old".into(),
            name: "Old".into(),
            origin_unknown: true,
            ..Default::default()
        });
        s
    }

    fn old(s: &AppState) -> (bool, bool) {
        let v = s.shell.voices.iter().find(|v| v.id == "old").unwrap();
        (v.origin_unknown, personal_only(s, Item::Voice(v)).is_some())
    }

    #[test]
    fn a_voice_of_unknown_origin_is_asked_about_once() {
        for (answer, word, chosen) in [("license-origin-yes", "unknown", false), ("license-origin-no", "none", true)] {
            let mut s = with_old_voice();
            let before = s.shell.active_voice.clone();
            voices::select(&mut s, "old");
            assert_eq!(s.shell.active_voice, before, "nothing is chosen before the answer");
            let mut rt = window(s, 1320.0);
            rt.click(answer);
            let mut s = rt.state;
            let (method, params) = s.shell.asked.as_ref().unwrap()[0].clone();
            assert_eq!(
                (method.as_str(), &params["id"], &params["designed_by"]),
                ("voices.rename", &"old".into(), &word.into())
            );
            assert_eq!(s.shell.active_voice.as_deref() == Some("old"), chosen, "{answer}");
            assert_eq!(old(&s), (false, !chosen));
            voices::select(&mut s, "old");
            assert!(s.license.origin.is_none(), "asked twice");
        }
    }

    #[test]
    fn the_answer_decides_the_voice_of_a_role_too() {
        for designed in [true, false] {
            let mut s = with_old_voice();
            assert!(asks_origin(&mut s, "old", Pick::Role(book::Role::Men)));
            answer_origin(&mut s, designed);
            assert_eq!(book::role_voice(&s, book::Role::Men).is_some_and(|v| v.id == "old"), !designed);
        }
    }

    #[test]
    fn canceling_the_question_chooses_nothing_and_it_comes_again() {
        let mut s = with_old_voice();
        let before = s.shell.active_voice.clone();
        voices::select(&mut s, "old");
        let mut rt = window(s, 1320.0);
        rt.click("license-origin-cancel");
        assert!(rt.state.license.origin.is_none());
        assert_eq!((&rt.state.shell.active_voice, old(&rt.state)), (&before, (true, false)));
        assert!(rt.state.shell.asked.as_ref().unwrap().iter().all(|(method, _)| method != "voices.rename"));
        voices::select(&mut rt.state, "old");
        assert!(rt.state.license.origin.is_some());
    }

    #[test]
    fn the_question_is_for_commercial_mode_only() {
        let mut s = with_old_voice();
        choose(&mut s, false);
        voices::select(&mut s, "old");
        assert_eq!((s.shell.active_voice.as_deref(), &s.license.origin), (Some("old"), &None));
        choose(&mut s, true);
        s.speak.text.edit = rune::TextEdit::new("Hello.");
        super::super::speak::generate(&mut s);
        assert_eq!(s.queue.open(), 0);
        assert_eq!(s.license.origin, Some(Origin { voice: "old".into(), pick: Pick::Nothing }));
        answer_origin(&mut s, true);
        assert!(super::super::speak::active_is_grayed(&s), "it stays chosen, grayed");
        assert!(s.shell.asked.as_ref().unwrap().iter().all(|(method, _)| method == "voices.rename"));
    }

    fn refused_origin(id: u64, voice: &str) -> EngineMsg {
        let said = r#"Answer with voices.rename: designed_by "none" or "unknown"."#;
        let mut e = crate::engine::protocol::EngineError::new("bad_request", said).with_detail(voice);
        e.reason = Some(ORIGIN_UNKNOWN.into());
        EngineMsg::Response { id, result: Err(e) }
    }

    #[test]
    fn a_refusal_for_an_unknown_origin_opens_the_question() {
        let mut s = with_old_voice();
        s.shell.voices.iter_mut().for_each(|v| v.origin_unknown = false);
        shell::engine_says(&mut s, &refused_origin(99, "old"));
        assert_eq!(s.license.origin, Some(Origin { voice: "old".into(), pick: Pick::Nothing }));
        assert!(old(&s).0 && s.shell.asked.as_ref().unwrap().iter().any(|(method, _)| method == "voices.list"));
        answer_origin(&mut s, false);
        assert_eq!(s.shell.asked.as_ref().unwrap().last().unwrap().1["designed_by"], "none");

        shell::engine_says(&mut s, &refused_origin(99, "made by another client"));
        assert_eq!(s.license.origin, None, "a voice the app does not know yet is read first");

        let mut s = with_old_voice();
        choose(&mut s, false);
        assert_eq!(mode(&s), Mode::Personal);
        shell::engine_says(&mut s, &refused_origin(99, "old"));
        assert_eq!(s.license.origin, None, "Personal mode asks nothing");
    }

    /// The question about "old" is open, with this pick, when the engine refuses "other".
    fn refused_beside_a_question(pick: Pick) -> AppState {
        let mut s = with_old_voice();
        s.shell.voices.push(VoiceInfo { id: "other".into(), name: "Other".into(), ..Default::default() });
        assert!(asks_origin(&mut s, "old", pick));
        shell::engine_says(&mut s, &refused_origin(99, "other"));
        s
    }

    #[test]
    fn a_refusal_of_another_voice_leaves_the_open_question() {
        for pick in [Pick::Active, Pick::Role(book::Role::Men), Pick::Nothing] {
            let s = refused_beside_a_question(pick.clone());
            assert_eq!(s.license.origin, Some(Origin { voice: "old".into(), pick }));
        }
    }

    #[test]
    fn a_voice_that_was_refused_beside_an_open_question_is_asked_about_at_its_next_use() {
        let mut s = refused_beside_a_question(Pick::Nothing);
        answer_origin(&mut s, false);
        voices::select(&mut s, "other");
        assert_eq!(s.license.origin, Some(Origin { voice: "other".into(), pick: Pick::Active }));
    }

    #[test]
    fn every_screen_says_in_words_that_the_origin_is_not_known() {
        use super::super::train;
        let why = t("license.origin_refused");
        for what in ["speech", "an edit", "a new book", "a paused book", "chapters read again", "more chapters"] {
            let mut s = with_old_voice();
            (shell::all_asked().find(|a| a.what == what).expect(what).ask)(&mut s);
            shell::engine_says(&mut s, &refused_origin(7, "old"));
            let toasts = s.shell.toasts.iter().map(|toast| toast.text.as_str());
            let said: Vec<_> = toasts.chain(s.redub.error.as_deref()).collect();
            assert!(!said.is_empty() && said.iter().all(|text| *text == why), "{what}: {said:?}");
            assert!(s.license.origin.is_some(), "{what}");
        }
        let mut s = AppState::default();
        train::scenes().iter().find(|(name, _)| *name == "train-idle").unwrap().1(&mut s);
        demo(&mut s, true, true);
        s.shell.asked = Some(Vec::new());
        let mut rt = sized(s, (1320.0, 1200.0));
        rt.click(&format!("big-{}", t("train.start")));
        let asked = rt.state.shell.asked.clone().unwrap();
        let id = asked.iter().position(|(method, _)| method == "train.start").expect("asked") + 1;
        shell::engine_says(&mut rt.state, &refused_origin(id as u64, "old"));
        assert_eq!(rt.state.train.phase, train::Phase::Failed(why));
    }

    #[test]
    fn without_an_engine_the_question_stays_open() {
        let mut s = with_old_voice();
        s.shell.asked = None;
        voices::select(&mut s, "old");
        answer_origin(&mut s, false);
        assert_eq!(old(&s), (true, false));
        assert_ne!(s.shell.active_voice.as_deref(), Some("old"));
        assert_eq!(s.shell.toasts.len(), 1);
    }

    #[test]
    fn a_refusal_of_the_engine_is_shown_in_its_words() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../engine/src/mimvox_engine/locales");
        let mut seen = 0;
        for file in std::fs::read_dir(dir).unwrap().flatten() {
            let texts: std::collections::BTreeMap<String, String> =
                serde_json::from_slice(&std::fs::read(file.path()).unwrap()).unwrap();
            for (key, said) in texts.iter().filter(|(key, _)| key.starts_with("license.")) {
                let said = said.replace("{model}", "OmniVoice").replace("{language}", "English");
                let e = crate::engine::protocol::EngineError::new("bad_request", said.clone());
                assert_eq!(errors::say(&e), said, "{key} in {:?}", file.file_name());
                seen += 1;
            }
        }
        assert!(seen >= 15 * 6, "{seen}");
    }

    #[test]
    fn a_personal_result_is_not_taken_as_a_source() {
        use super::super::{redub, speak};
        let mut s = AppState::default();
        redub::scenes().iter().find(|(name, _)| *name == "redub_dub_ready").unwrap().1(&mut s);
        demo(&mut s, true, true);
        s.shell.asked = Some(Vec::new());
        let mut from = AppState::default();
        speak::scene_history(&mut from);
        s.speak.takes = from.speak.takes;
        let file = FullPath::full(std::env::temp_dir().join("mimvox-personal-take.mp3")).unwrap();
        s.speak.takes[0].path = file.as_path().to_path_buf();
        redub::set_file(&mut s, file);
        let said = |s: &AppState| redub::source_is_personal(s);
        assert!(said(&s));
        s.speak.takes[0].personal = false;
        assert!(!said(&s));
    }
}
