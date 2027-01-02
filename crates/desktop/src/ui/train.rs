use std::collections::HashMap;
use std::time::Instant;

use rune::{Cx, El, Tx, col, el, row, text};
use serde_json::{Value, json};

use crate::engine::EngineMsg;
use crate::engine::protocol::PausedTraining;
use crate::i18n::{Said, t, tf, tn};
use crate::state::{AppState, Screen};
use crate::ui::away::recordings::{self, Recording, Recordings, Refusal};
use crate::ui::away::{Where, pack};
use crate::ui::cloud::chooser::{self, Chooser, Order, Press};
use crate::ui::components::{Button, Tone, icon_el, icons};
use crate::ui::theme::{self, Palette, radius, ty};
use crate::ui::voices::{
    self,
    kit::{self, BtnKind},
};
use crate::ui::{cloud, errors, queue, shell, speed};
use mimvox_license::cloud::train_units;

pub(in crate::ui) mod to_cloud;
pub(in crate::ui) mod turn;

/// How long quitting waits at most for the engine to store the last changes of parts.
const QUIT_S: f64 = 2.0;
const EPOCH_MIN: u32 = 25;
const EPOCH_MAX: u32 = 1000;
const EPOCH_STEP: u32 = 25;
/// Measured on an RTX 4070: 300 epochs on 6.4 minutes of audio took about 55 minutes.
const SECONDS_PER_EPOCH_CUDA: f32 = 11.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Stage {
    #[default]
    Preprocess,
    Extract,
    Train,
    Index,
}

impl Stage {
    const ALL: [Stage; 4] = [Stage::Preprocess, Stage::Extract, Stage::Train, Stage::Index];
    fn parse(s: &str) -> Option<Stage> {
        Some(match s {
            "preprocess" => Stage::Preprocess,
            "extract" => Stage::Extract,
            "train" => Stage::Train,
            "index" => Stage::Index,
            _ => return None,
        })
    }
    fn label(self) -> String {
        match self {
            Stage::Preprocess => t("train.stage_preprocess"),
            Stage::Extract => t("train.stage_extract"),
            Stage::Train => t("train.stage_train"),
            Stage::Index => t("train.stage_index"),
        }
    }
    fn title(self) -> String {
        match self {
            Stage::Preprocess => t("train.preprocess_title"),
            Stage::Extract => t("train.extract_title"),
            Stage::Train => t("train.train_title"),
            Stage::Index => t("train.index_title"),
        }
    }
}

#[derive(Clone, Debug, Default, PartialEq)]
pub enum Phase {
    #[default]
    Idle,
    Starting,
    Running,
    Done {
        epochs: u32,
        elapsed_s: f32,
    },
    Failed(String),
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Summary {
    pub total_minutes: f32,
    pub parts: u32,
    pub level: String,
    pub message: String,
    pub recommended_epochs: u32,
}

#[derive(Clone, Debug)]
enum Tag {
    Summary(String),
    /// Also of a paused one that goes on.
    Start,
    Pause,
    Discard(String),
    Cancel,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub enum CloseDialog {
    #[default]
    Hidden,
    Ask,
    /// Waiting for `train.paused`, then the app exits by itself.
    Pausing,
}

pub struct TrainState {
    /// (voice id it was fetched for, summary).
    pub summary: Option<(String, Summary)>,
    pub summary_error: Option<String>,
    pub manual: bool,
    pub epochs: u32,
    pub phase: Phase,
    pub voice_id: Option<String>,
    pub job: Option<String>,
    /// Its item of the queue.
    item: Option<u64>,
    /// Cancel was pressed; the engine has not answered yet.
    stopping: bool,
    pub stage: Stage,
    pub epoch: u32,
    pub total_epochs: u32,
    pub pct: f32,
    pub eta_s: Option<f32>,
    pub elapsed_s: f32,
    /// Seconds an epoch took in the last full training on this computer.
    epoch_s: Option<f32>,
    started: Option<Instant>,
    pub confirm_cancel: bool,
    pub pausing: bool,
    pub resuming: bool,
    pub confirm_discard: bool,
    pub close: CloseDialog,
    pub close_note: Option<Said>,
    /// Carried out when the event settles: the shell owns the `Tx` that can quit.
    pub(crate) quit_requested: bool,
    /// See [`quit_waits_until`].
    quit_by: Option<f64>,
    pub note: Option<Said>,
    pending: HashMap<u64, Tag>,
    /// How often the first list of voices was asked for since it failed.
    list_tries: u8,
    last_screen: Option<Screen>,
    last_voice: Option<String>,
    pub(super) chooser: Chooser,
    /// What a training in the cloud would send of the active voice.
    recordings: Option<Recordings>,
    /// Raised when the recordings are measured: an earlier answer no longer counts.
    measuring: u64,
    is_measuring: bool,
}

impl Default for TrainState {
    fn default() -> Self {
        TrainState {
            summary: None,
            summary_error: None,
            manual: false,
            epochs: 300,
            phase: Phase::Idle,
            voice_id: None,
            job: None,
            item: None,
            stopping: false,
            stage: Stage::Preprocess,
            epoch: 0,
            total_epochs: 0,
            pct: 0.0,
            eta_s: None,
            elapsed_s: 0.0,
            epoch_s: super::onboarding::setting("train_epoch_s")
                .and_then(|v| v.as_f64())
                .map(|v| v as f32)
                .filter(|v| *v > 0.0),
            started: None,
            confirm_cancel: false,
            pausing: false,
            resuming: false,
            confirm_discard: false,
            close: CloseDialog::Hidden,
            close_note: None,
            quit_requested: false,
            quit_by: None,
            note: None,
            pending: HashMap::new(),
            list_tries: 0,
            last_screen: None,
            last_voice: None,
            chooser: Chooser::new("train-where", chooser, start).with_rules(RULES),
            recordings: None,
            measuring: 0,
            is_measuring: false,
        }
    }
}

pub fn is_training(s: &AppState) -> bool {
    matches!(s.train.phase, Phase::Starting | Phase::Running)
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_training(s: &mut AppState) {
    s.train.phase = Phase::Running;
}

pub(super) fn saving(s: &AppState) -> bool {
    s.train.pending.values().any(|tag| !matches!(tag, Tag::Summary(_)))
}

/// The training that stands still: of the active voice, else one that waits to go on, else any paused one.
fn still(s: &AppState) -> Option<Badge> {
    let paused = |v| turn::paused_of(s, v).map(|p| Badge::Paused { epoch: p.epoch, total: p.total_epochs });
    let waiting = |voice| turn::waits_to_go_on(s, voice).map(|(epoch, total)| Badge::Waiting { epoch, total });
    voices::active_voice_info(s)
        .and_then(|v| paused(v).or_else(|| waiting(Some(&v.id))))
        .or_else(|| waiting(None))
        .or_else(|| s.shell.voices.iter().find_map(paused))
}

/// A training that ended leaves the tab to the voice's next one.
fn shown_phase(s: &AppState) -> &Phase {
    let next = || voices::active_voice(s).and_then(|voice| turn::of_voice(s, voice)).is_some();
    match &s.train.phase {
        Phase::Starting | Phase::Running if of_active(s) => &s.train.phase,
        Phase::Done { .. } | Phase::Failed(_) if of_active(s) && !next() => &s.train.phase,
        _ => &Phase::Idle,
    }
}

/// The tab shows the last training only for its own voice.
fn of_active(s: &AppState) -> bool {
    let active = voices::active_voice(s);
    active.is_none() || s.train.voice_id.is_none() || s.train.voice_id.as_deref() == active
}

fn shown_epochs(s: &AppState) -> u32 {
    let recommended = s.train.summary.as_ref().map_or(0, |(_, x)| x.recommended_epochs);
    if s.train.manual || recommended == 0 { s.train.epochs } else { recommended }
}

/// What the Train tab's badge shows.
pub enum Badge {
    Busy,
    Training(f32),
    Paused {
        epoch: u32,
        total: u32,
    },
    /// It goes on at its turn.
    Waiting {
        epoch: u32,
        total: u32,
    },
}

pub fn badge(s: &AppState) -> Option<Badge> {
    match s.train.phase {
        Phase::Starting => Some(Badge::Busy),
        Phase::Running if s.train.pausing => Some(Badge::Busy),
        Phase::Running => Some(Badge::Training(s.train.pct)),
        _ => still(s),
    }
}

/// The badge in words, such as "Training 42%" or "Paused 118/300".
pub fn status_line(s: &AppState) -> Option<String> {
    Some(match badge(s)? {
        Badge::Busy if matches!(s.train.phase, Phase::Starting) && s.train.resuming => t("train.status_resuming"),
        Badge::Busy if matches!(s.train.phase, Phase::Starting) => t("train.status_starting"),
        Badge::Busy => t("train.status_pausing"),
        Badge::Training(pct) => tf("train.status_training", &[("pct", &format!("{pct:.0}"))]),
        Badge::Paused { epoch, total } => tf("train.status_paused", &[("epoch", &epoch), ("total", &total)]),
        Badge::Waiting { epoch, total } => format!("{} {epoch}/{total}", t("train.waiting_title")),
    })
}

/// Learning spans 15..95 of `train.progress.pct`.
fn overall_pct(epoch: u32, total: u32) -> f32 {
    if total == 0 { 15.0 } else { 15.0 + 80.0 * (epoch.min(total) as f32 / total as f32) }
}

pub fn refresh_summary(s: &mut AppState) {
    if let Some(id) = voices::active_voice(s).map(str::to_string) {
        send(s, Tag::Summary(id.clone()), "dataset.summary", json!({ "voice_id": id }));
    }
}

/// `false` when the engine is not running.
fn send(s: &mut AppState, tag: Tag, method: &str, params: Value) -> bool {
    match shell::request(s, method, params) {
        Some(id) => {
            s.train.pending.insert(id, tag);
            true
        }
        None => false,
    }
}

pub fn settle(s: &mut AppState) -> bool {
    let screen_changed = s.train.last_screen != Some(s.screen);
    s.train.last_screen = Some(s.screen);
    let voice = voices::active_voice(s).map(str::to_string);
    let voice_changed = s.train.last_voice != voice;
    if voice_changed {
        s.train.last_voice = voice;
        s.train.summary = None;
        s.train.summary_error = None;
        s.train.confirm_discard = false;
        s.train.recordings = None;
        s.train.measuring += 1;
        s.train.is_measuring = false;
    }
    let mut changed = measure_late(s) | follow_place(s);
    if (screen_changed && s.screen == Screen::Train || voice_changed)
        && shell::engine_ready(s)
        && !(is_training(s) && of_active(s))
    {
        refresh_summary(s);
        changed = true;
    }
    if s.train.close == CloseDialog::Ask && !is_training(s) {
        s.train.close = CloseDialog::Hidden; // the training ended meanwhile: nothing left to ask
        changed = true;
    }
    changed
}

pub fn clock_origin(s: &AppState) -> Option<f64> {
    let st = s.train.started.filter(|_| is_training(s))?;
    Some(s.shell.now - st.elapsed().as_secs_f64())
}

/// Rune cannot veto a close: with `keep_running` the window only hides and this runs. A quit that is not the
/// user's close (system shutdown) goes straight through.
pub fn on_close(s: &mut AppState, tx: &mut Tx) {
    super::winplace::save(); // where the window was, for the next start
    if let Some(tab) = s.screen.key() {
        super::onboarding::save_setting("screen", serde_json::json!(tab)); // and the tab that was open
    }
    if is_training(s) && !rune::quitting() {
        if s.train.close == CloseDialog::Hidden {
            s.train.close = CloseDialog::Ask;
            s.train.close_note = None;
        }
        if let Some(app) = crate::ui::events::app() {
            app.open();
        }
        return;
    }
    s.train.quit_requested = true;
    take_quit(s, tx);
}

/// Only asks the engine to exit: waiting here froze the window and Windows painted it white; `main` waits instead.
fn quit_now(s: &mut AppState, tx: &mut Tx) {
    super::stats::write();
    turn::closing(s);
    super::parts::keep_unsent(s);
    super::queue::save_now(s);
    super::api::save_line_now(s);
    if let Some(c) = super::api::detach(s) {
        c.request_shutdown();
        *CLOSING_ENGINE.lock().unwrap_or_else(|e| e.into_inner()) = Some((c, super::api::line_keeper(s)));
    }
    tx.quit();
}

type Closing = (std::sync::Arc<crate::engine::EngineClient>, Option<mimvox_api::Hub>);

static CLOSING_ENGINE: std::sync::Mutex<Option<Closing>> = std::sync::Mutex::new(None);

/// Waits for the engine; the API's queue is then saved without the job whose end the engine still told.
pub fn finish_closing() {
    let closing = CLOSING_ENGINE.lock().unwrap_or_else(|e| e.into_inner()).take();
    let Some((engine, hub)) = closing else { return };
    engine.shutdown();
    drop(engine);
    if let Some(hub) = hub {
        hub.save_line_now();
    }
}

pub fn take_quit(s: &mut AppState, tx: &mut Tx) -> bool {
    if !s.train.quit_requested {
        return false;
    }
    if let Some(due) = quit_waits_until(s) {
        tx.wake_at(due);
        return false;
    }
    // The request stays: Rune still runs the updates that wait, and nothing may start in them.
    quit_now(s, tx);
    true
}

/// When the app quits at the latest, as long as the engine still stores the last changes of parts.
pub(super) fn quit_waits_until(s: &mut AppState) -> Option<f64> {
    let now = shell::clock_now(s);
    let by = *s.train.quit_by.get_or_insert(now + QUIT_S);
    (!super::parts::store(s) && !rune::quitting() && now + 1e-3 < by).then_some(by)
}

fn level_ok(level: &str) -> bool {
    matches!(level, "trainable" | "great")
}

const RULES: chooser::Rules = chooser::Rules { refuses, lacks, says: comes_as_new, not_here: |_| None, kept: None };

fn chooser(s: &mut AppState) -> &mut Chooser {
    &mut s.train.chooser
}

/// How many epochs the tab shows: the user's number, else the one for the length of the recordings.
fn epochs_shown(tr: &TrainState) -> Option<u32> {
    let recommended = || tr.summary.as_ref().map(|(_, sum)| sum.recommended_epochs).filter(|n| *n > 0);
    if tr.manual { Some(tr.epochs) } else { recommended() }
}

/// The training that Start would send, else why it does not.
fn cloud_job(s: &AppState) -> Result<(Order, queue::New, pack::Draft), String> {
    if !has_place(s) {
        return Err(t("train.again_open"));
    }
    cloud::check_mode(s)?;
    if !super::setuprun::has(s, "training") {
        return Err(t("cloud.training_module"));
    }
    let voice = voices::active_voice_info(s).ok_or_else(|| t("speak.add_voice_first"))?;
    if super::speak::active_is_grayed(s) {
        return Err(t("license.choose_voice"));
    }
    if turn::paused_of(s, voice).is_some() {
        return Err(tf("cloud.training_paused", &[("button", &t("train.discard"))]));
    }
    let Some((_, summary)) = s.train.summary.as_ref().filter(|(of, _)| *of == voice.id) else {
        return Err(no_summary(s));
    };
    if !level_ok(&summary.level) {
        return Err(too_little(&summary.level));
    }
    let epochs = epochs_shown(&s.train).ok_or_else(|| t("cloud.choose_epochs"))?;
    let recordings = s.train.recordings.as_ref().ok_or_else(|| t("cloud.measuring"))?;
    let draft = drafted(&voice.id, recordings, epochs);
    let order = Order::train(&draft, priced_ms(recordings), epochs).ok_or_else(|| t("train.too_short"))?;
    let new = queue::New {
        kind: queue::Kind::Train,
        text: voice.name.clone(),
        voice_id: voice.id.clone(),
        voice: voice.name.clone(),
        lang: voice.lang().to_owned(),
        preset: String::new(),
        params: cloud::with_recordings(epochs, &draft),
        accent: None,
        away: None,
    };
    Ok((order, new, draft))
}

/// Refused recordings may have no length; the menu says why.
fn priced_ms(recordings: &Recordings) -> u64 {
    recordings.ms.max(recordings.refusal.is_some().into())
}

fn drafted(voice: &str, recordings: &Recordings, epochs: u32) -> pack::Draft {
    let units = train_units(priced_ms(recordings), epochs);
    pack::train(voice, recordings.files.clone(), epochs, units)
}

fn no_summary(s: &AppState) -> String {
    let is_ready = matches!(s.shell.engine, shell::EngineStatus::Ready { .. });
    s.train.summary_error.clone().unwrap_or_else(|| if is_ready { t("cloud.measuring") } else { cloud::engine_wait(s) })
}

fn too_little(level: &str) -> String {
    if level == "zero_shot" { t("train.zero_shot_only") } else { t("train.too_short") }
}

fn order(s: &AppState) -> Option<Order> {
    Some(cloud_job(s).ok()?.0)
}

/// The tab shows no training of the active voice that is made here or waits.
fn has_place(s: &AppState) -> bool {
    let is_here = |voice| turn::of_voice(s, voice).is_some_and(|item| item.status != queue::Status::Paused);
    *shown_phase(s) == Phase::Idle && !voices::active_voice(s).is_some_and(is_here)
}

fn lacks(s: &AppState) -> Option<cloud::Lack> {
    let is_shown = s.screen == Screen::Train && has_place(s);
    is_shown.then(|| cloud_job(s).err())?.map(Into::into)
}

/// The chip where the tab has no Start beside it.
fn place(s: &AppState, p: &Palette) -> Option<El> {
    let bar = s.train.chooser.bar(s, *p, order(s).as_ref(), false);
    bar.chip.map(|chip| row().w_full().justify_center().child(chip))
}

fn follow_place(s: &mut AppState) -> bool {
    let order = s.train.chooser.needs_order(s).then(|| order(s)).flatten();
    let is_shown = s.screen == Screen::Train;
    chooser::follow(s, chooser, order.as_ref(), is_shown)
}

pub fn where_overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.train.chooser.choosing || s.screen != Screen::Train {
        return None;
    }
    let starts_here = super::setuprun::has(s, "training")
        && voices::active_voice_info(s)
            .is_some_and(|voice| turn::paused_of(s, voice).is_none() && !super::speak::active_is_grayed(s));
    let here = epochs_shown(&s.train).filter(|_| starts_here).and_then(|epochs| here_s(s, epochs));
    let here = here.and_then(|seconds| speed::time_for(&[(Some(speed::Rate::Measured(1.0)), seconds)]));
    s.train.chooser.menu(s, p, order(s).as_ref(), here)
}

fn refuses(s: &AppState, order: &Order) -> Option<String> {
    refuses_recordings(s, s.train.recordings.as_ref()?, order)
}

fn refuses_recordings(s: &AppState, recordings: &Recordings, order: &Order) -> Option<String> {
    match recordings.refusal {
        Some(Refusal::TooMany) => {
            Some(tf("cloud.too_many_recordings", &[("n", &recordings.files.len()), ("max", &recordings::MOST)]))
        }
        Some(Refusal::Personal) => Some(t("cloud.recordings_personal")),
        Some(Refusal::Unreadable) => Some(t("cloud.recordings_unreadable")),
        None => order.is_over_the_most(s).then(|| t("cloud.training_too_large")),
    }
}

fn comes_as_new(s: &AppState) -> Option<String> {
    Some(tf("cloud.comes_as_new", &[("name", &voices::active_voice_info(s)?.name)]))
}

fn measure(s: &mut AppState, voice: String) {
    if !cloud::usable(s) {
        return;
    }
    s.train.measuring += 1;
    let (turn, data) = (s.train.measuring, s.shell.data_dir.clone());
    if s.shell.scripted() {
        s.train.recordings = Some(recordings::measure(&data, &voice));
        return;
    }
    s.train.is_measuring = true;
    std::thread::spawn(move || {
        let recordings = recordings::measure(&data, &voice);
        super::events::post(move |s| measured(s, turn, recordings));
    });
}

/// Commercial mode came on after the summary.
fn measure_late(s: &mut AppState) -> bool {
    let is_due = s.train.recordings.is_none() && !s.train.is_measuring && cloud::usable(s);
    let voice = s.train.summary.as_ref().filter(|_| is_due).map(|(voice, _)| voice.clone());
    let voice = voice.filter(|voice| voices::active_voice(s) == Some(voice.as_str()));
    voice.map(|voice| measure(s, voice)).is_some()
}

fn measured(s: &mut AppState, turn: u64, recordings: Recordings) {
    if s.train.measuring == turn {
        s.train.is_measuring = false;
        s.train.recordings = Some(recordings);
    }
}

fn start(s: &mut AppState) {
    let is_making = matches!(shown_phase(s), Phase::Starting | Phase::Running);
    let Some(pressed) = chooser::pressed(s, chooser, is_making) else { return };
    if super::license::asks_origin_of_active(s) {
        return;
    }
    let order = order(s);
    match pressed.go(s, order.as_ref()) {
        Press::Here => turn::add(s),
        Press::Cloud(go) => {
            if let Ok((_, new, draft)) = cloud_job(s) {
                chooser::send(s, go, new, draft);
            }
        }
        Press::Asked | Press::Refused | Press::Covered => {}
    }
}

fn can_pause(s: &AppState) -> bool {
    let tr = &s.train;
    tr.phase == Phase::Running && tr.stage == Stage::Train && tr.job.is_some() && !tr.pausing && !tr.stopping
}

fn pause(s: &mut AppState) {
    let Some(job) = s.train.job.clone().filter(|_| can_pause(s)) else { return };
    if send(s, Tag::Pause, "train.pause", json!({ "job": job })) {
        s.train.pausing = true;
        s.train.note = None;
    }
}

fn discard(s: &mut AppState, voice: &str) {
    s.train.confirm_discard = false;
    if !send(s, Tag::Discard(voice.to_owned()), "train.cancel", json!({ "voice_id": voice })) {
        shell::toast(s, Tone::Danger, shell::engine_down(s, t("train.engine_not_running")));
    }
}

fn cancel(s: &mut AppState) {
    s.train.confirm_cancel = false;
    s.train.stopping = true;
    s.train.note = Some(Said::key("train.canceling"));
    if let Some(job) = s.train.job.clone() {
        send(s, Tag::Cancel, "train.cancel", json!({ "job": job }));
    }
}

/// Said on the tab, and over any other screen.
fn say_failed(s: &mut AppState, why: String) {
    if s.screen != Screen::Train {
        shell::toast(s, Tone::Danger, why.clone());
    }
    s.train.note = Some(why.into());
}

fn finish_run(t: &mut TrainState, phase: Phase) {
    if let Some(st) = t.started.take() {
        t.elapsed_s = st.elapsed().as_secs_f32();
    }
    t.phase = phase;
    t.job = None;
    t.eta_s = None;
    t.confirm_cancel = false;
    t.pausing = false;
    t.resuming = false;
    t.stopping = false;
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } => {
            let Some(tag) = s.train.pending.remove(id) else { return };
            match (tag, result) {
                (Tag::Summary(voice), Ok(v)) => {
                    if voices::active_voice(s) == Some(voice.as_str()) {
                        s.train.summary_error = None;
                        let sum = Summary {
                            total_minutes: v.get("total_minutes").and_then(Value::as_f64).unwrap_or(0.0) as f32,
                            parts: v.get("parts").and_then(Value::as_array).map_or(0, |a| a.len() as u32),
                            level: v.get("level").and_then(Value::as_str).unwrap_or("too_short").to_string(),
                            message: v.get("message").and_then(Value::as_str).unwrap_or("").to_string(),
                            recommended_epochs: v.get("recommended_epochs").and_then(Value::as_u64).unwrap_or(0) as u32,
                        };
                        if !s.train.manual && sum.recommended_epochs > 0 {
                            s.train.epochs = sum.recommended_epochs.clamp(EPOCH_MIN, EPOCH_MAX);
                        }
                        s.train.summary = Some((voice.clone(), sum));
                        measure(s, voice);
                    }
                }
                (Tag::Summary(_), Err(e)) => {
                    s.train.summary_error = Some(errors::say_or(e, &t("train.summary_failed")))
                }
                (Tag::Start, Ok(v)) => {
                    s.train.job = v.get("job").and_then(Value::as_str).map(str::to_string);
                    if s.train.phase == Phase::Starting {
                        s.train.phase = Phase::Running;
                    }
                    if s.train.stopping {
                        cancel(s);
                    }
                }
                (Tag::Start, Err(e)) => turn::not_started(s, e),
                (Tag::Pause, Ok(_)) => {}
                (Tag::Pause, Err(e)) => {
                    s.train.pausing = false;
                    if s.train.close == CloseDialog::Pausing {
                        s.train.close = CloseDialog::Ask;
                        s.train.close_note = Some(errors::say_or(e, &t("train.pause_failed")).into());
                    } else {
                        say_failed(s, errors::say_or(e, &t("train.pause_failed")));
                    }
                }
                (Tag::Discard(voice), Ok(_)) => {
                    turn::discarded(s, &voice);
                    s.train.note = Some(Said::key("train.discarded"));
                    shell::refresh_voices(s);
                    refresh_summary(s);
                }
                (Tag::Discard(_), Err(e)) => say_failed(s, errors::say_or(e, &t("train.discard_failed"))),
                (Tag::Cancel, Ok(_)) => {}
                (Tag::Cancel, Err(e)) => {
                    s.train.stopping = false;
                    say_failed(s, errors::say_or(e, &t("train.cancel_failed")));
                }
            }
        }
        EngineMsg::Event(ev) if ev.event.starts_with("train.") || ev.event == "job.error" => {
            if ev.event == "train.progress" && !is_training(s) {
                turn::heard(s, ev);
            }
            let tr = &mut s.train;
            let voice = ev.data["voice_id"].as_str();
            let mine = match (&ev.job, &tr.job) {
                (Some(a), Some(b)) => a == b,
                _ => {
                    let its = voice.is_none() || tr.voice_id.is_none() || voice == tr.voice_id.as_deref();
                    ev.event != "job.error" && matches!(tr.phase, Phase::Starting | Phase::Running) && its
                }
            };
            if !mine {
                return;
            }
            match ev.event.as_str() {
                "train.progress" => {
                    let d = &ev.data;
                    if tr.phase == Phase::Starting {
                        tr.phase = Phase::Running;
                    }
                    if let Some(st) = d.get("stage").and_then(Value::as_str).and_then(Stage::parse) {
                        tr.stage = st;
                    }
                    if let Some(e) = d.get("epoch").and_then(Value::as_u64) {
                        tr.epoch = e as u32;
                    }
                    if let Some(e) = d.get("total_epochs").and_then(Value::as_u64) {
                        tr.total_epochs = e as u32;
                    }
                    if let Some(p) = d.get("pct").and_then(Value::as_f64) {
                        tr.pct = (p as f32).clamp(0.0, 100.0);
                    }
                    tr.eta_s = d.get("eta_s").and_then(Value::as_f64).map(|x| x as f32);
                    if tr.job.is_none() {
                        tr.job = ev.job.clone();
                    }
                }
                "train.done" => {
                    let epochs = ev.data.get("epochs").and_then(Value::as_u64).unwrap_or(tr.total_epochs as u64) as u32;
                    let elapsed = ev.data.get("elapsed_s").and_then(Value::as_f64).map(|x| x as f32);
                    if let Some(st) = tr.started.take() {
                        tr.elapsed_s = st.elapsed().as_secs_f32();
                    }
                    tr.pct = 100.0;
                    let elapsed_s = elapsed.unwrap_or(tr.elapsed_s);
                    // The engine times a resumed training from its resume.
                    let took = if tr.resuming { 0.0 } else { elapsed_s };
                    if !tr.resuming && epochs > 0 && elapsed_s > 0.0 {
                        tr.epoch_s = Some(elapsed_s / epochs as f32);
                        super::onboarding::save_setting("train_epoch_s", json!((elapsed_s / epochs as f32).round()));
                    }
                    tr.phase = Phase::Done { epochs, elapsed_s };
                    tr.job = None;
                    tr.note = None;
                    tr.pausing = false;
                    tr.resuming = false;
                    if tr.close != CloseDialog::Hidden {
                        tr.close = CloseDialog::Hidden;
                        tr.quit_requested = true; // the user wanted to leave and the voice is trained: nothing left to wait for
                    }
                    tr.stopping = false;
                    turn::done(s, epochs, took);
                    refresh_summary(s);
                    shell::refresh_voices(s);
                }
                "train.paused" => {
                    let epoch = ev.data.get("epoch").and_then(Value::as_u64).unwrap_or(0);
                    let total = ev.data.get("total_epochs").and_then(Value::as_u64).unwrap_or(tr.total_epochs as u64);
                    finish_run(tr, Phase::Idle);
                    tr.note = Some(Said::new(move || tf("train.paused_note", &[("epoch", &epoch), ("total", &total)])));
                    if tr.close == CloseDialog::Pausing {
                        tr.close = CloseDialog::Hidden;
                        tr.quit_requested = true;
                    }
                    let (epoch, total_epochs) = (epoch as u32, total as u32);
                    turn::paused(s, &PausedTraining { epoch, total_epochs, ..Default::default() });
                    shell::refresh_voices(s);
                }
                "train.error" | "job.error" => {
                    let code = ev.data.get("code").and_then(Value::as_str).unwrap_or("");
                    let message = errors::say_event(&ev.data, &t("train.error_stopped"));
                    tr.close = CloseDialog::Hidden;
                    if code == "cancelled" {
                        finish_run(tr, Phase::Idle);
                        tr.note = Some(Said::key("train.canceled"));
                        turn::stopped(s);
                    } else {
                        finish_run(tr, Phase::Failed(message.clone()));
                        turn::failed(s, message);
                    }
                    shell::refresh_voices(s); // a failed run can leave a resumable checkpoint behind
                }
                _ => {}
            }
        }
        EngineMsg::Exited { .. } => {
            s.train.pending.clear();
            if is_training(s) {
                let kept = turn::engine_gone(s);
                finish_run(&mut s.train, if kept { Phase::Idle } else { Phase::Failed(t("train.engine_stopped")) });
            }
        }
        _ => {}
    }
}

fn fmt_dur(secs: f32) -> String {
    let all = secs.max(0.0).round() as u64;
    let (h, m, s) = (all / 3600, (all % 3600) / 60, all % 60);
    if h > 0 {
        tf("train.duration_hours", &[("h", &h), ("m", &format!("{m:02}"))])
    } else if m > 0 {
        tf("train.duration_minutes", &[("m", &m), ("s", &format!("{s:02}"))])
    } else {
        tf("train.duration_seconds", &[("s", &s)])
    }
}

/// `None` where only a sentence can be said.
fn here_s(s: &AppState, epochs: u32) -> Option<f32> {
    let guess = || match crate::ui::onboarding::training_backend(s) {
        Some("mps" | "cpu") => None,
        _ => Some(SECONDS_PER_EPOCH_CUDA),
    };
    Some(epochs as f32 * s.train.epoch_s.or_else(guess)?)
}

/// The CUDA estimate stands for every graphics card: nothing was measured on ROCm or XPU yet.
fn estimate(backend: Option<&str>, epochs: u32) -> String {
    match backend {
        Some("mps") => t("train.estimate_mps"),
        Some("cpu") => t("train.estimate_cpu"),
        _ => tf("train.estimate_cuda", &[("time", &fmt_dur(epochs as f32 * SECONDS_PER_EPOCH_CUDA))]),
    }
}

fn level_label(level: &str) -> (String, Tone) {
    match level {
        "great" => (t("train.level_great"), Tone::Success),
        "trainable" => (t("train.level_trainable"), Tone::Success),
        "zero_shot" => (t("train.level_zero_shot"), Tone::Warning),
        _ => (t("train.level_too_short"), Tone::Danger),
    }
}

pub fn view(s: &AppState, cx: &mut Cx<AppState>) -> El {
    let p = theme::palette(s, cx);
    let tr = &s.train;
    let mut body = col().w_full().gap(18.0);

    let phase = shown_phase(s);
    let running_for = tr.voice_id.as_deref().and_then(|id| voices::voice_name(s, id)).map(str::to_string);
    let active_name = voices::active_voice_info(s).map(|v| v.name.clone());
    let name = match phase {
        Phase::Idle => active_name.clone(),
        _ => running_for.or(active_name.clone()),
    };
    let paused = voices::active_voice_info(s).filter(|_| *phase == Phase::Idle).and_then(|v| turn::paused_of(s, v));
    let waits = voices::active_voice(s).and_then(|voice| turn::of_voice(s, voice));
    let waits = waits.filter(|item| item.status == super::queue::Status::Waiting);
    let sub = match &name {
        Some(_) if waits.is_some() && *phase == Phase::Idle => t("train.sub_no_voice"),
        Some(n) if paused.is_some() => tf("train.sub_paused", &[("name", n)]),
        Some(n) => tf("train.sub_training", &[("name", n)]),
        None => t("train.sub_no_voice"),
    };
    body = body.child(kit::header(&p, &t("train.title"), &sub));
    let fallback = t("train.voice_fallback");
    let name_or = name.as_deref().unwrap_or(&fallback);

    match phase {
        Phase::Idle if !super::setuprun::has(s, "training") => {
            body = body.child(super::setuprun::install_card(s, p, "training", "")).children(place(s, &p));
        }
        Phase::Idle => {
            if name.is_none() {
                body = body.child(no_voice(&p)).children(place(s, &p));
            } else if super::speak::active_is_grayed(s) {
                let why = kit::notice(&p, Tone::Warning, &t("license.choose_voice"));
                body = body.child(why).children(place(s, &p));
            } else if let Some(item) = waits {
                body = body.child(turn::waiting_view(s, &p, item, name_or));
            } else if let Some(pz) = &paused {
                body = body.child(paused_view(s, &p, pz, name_or)).children(place(s, &p));
            } else {
                body = body.child(setup_view(s, &p));
            }
        }
        Phase::Starting | Phase::Running => {
            let _ = tr.chooser.bar(s, p, None, true);
            body = body.child(progress_view(s, &p, name_or));
        }
        Phase::Done { epochs, elapsed_s } => body = body.child(done_view(&p, *epochs, *elapsed_s, name_or)),
        Phase::Failed(msg) => body = body.child(failed_view(&p, msg)),
    }
    kit::page(body)
}

fn no_voice(p: &Palette) -> El {
    kit::panel(p)
        .items_center()
        .gap(12.0)
        .child(text(t("train.no_voice_title")).font(ty::TITLE).color(p.text))
        .child(text(t("train.no_voice_body")).font(ty::BODY).color(p.text_dim).wrap())
        .child(
            row()
                .gap(10.0)
                .child(kit::button(p, &t("train.add_voice"), BtnKind::Primary, true, super::record::start_new_voice))
                .child(kit::button(p, &t("train.your_voices"), BtnKind::Ghost, true, |s: &mut AppState| {
                    s.screen = Screen::Voices
                })),
        )
}

fn stat(p: &Palette, label: String, value: String) -> El {
    col()
        .grow(1.0)
        .min_w(0.0)
        .gap(4.0)
        .child(text(label).font(ty::OVERLINE).color(p.text_faint))
        .child(text(value).font(rune::TextStyle::new(22.0, 650.0).features("'tnum' 1")).color(p.text))
}

fn setup_view(s: &AppState, p: &Palette) -> El {
    let tr = &s.train;
    let sum = tr.summary.as_ref().map(|(_, x)| x);
    let mut out = col().w_full().gap(18.0);

    let mut card = kit::card(p).gap(14.0).child(text(t("train.recordings_title")).font(ty::TITLE).color(p.text));
    match sum {
        Some(x) => {
            let (label, tone) = level_label(&x.level);
            card = card
                .child(
                    row()
                        .w_full()
                        .gap(14.0)
                        .child(stat(
                            p,
                            t("train.stat_recorded"),
                            tf("train.minutes", &[("minutes", &format!("{:.1}", x.total_minutes))]),
                        ))
                        .child(stat(p, t("train.stat_parts"), x.parts.to_string()))
                        .child(stat(
                            p,
                            t("train.stat_recommended"),
                            match x.recommended_epochs {
                                0 => "—".to_owned(),
                                n => tn("train.epochs", n as u64, &[]),
                            },
                        ))
                        .child(
                            col()
                                .gap(6.0)
                                .child(text(t("train.stat_level")).font(ty::OVERLINE).color(p.text_faint))
                                .child(kit::badge(p, &label, tone)),
                        ),
                )
                .child(text(x.message.clone()).font(ty::BODY).color(p.text_dim).wrap());
        }
        None => {
            let msg = tr.summary_error.clone().unwrap_or_else(|| t("train.reading"));
            card = card.child(text(msg).font(ty::BODY).color(p.text_dim));
        }
    }
    out = out.child(card);
    if let Some(n) = tr.note.as_ref().filter(|_| of_active(s)) {
        out = out.child(kit::notice(p, Tone::Accent, &n.get()));
    }

    let can_train = sum.is_some_and(|x| level_ok(&x.level));
    if !can_train && sum.is_some() {
        let zero = sum.is_some_and(|x| x.level == "zero_shot");
        let msg = sum.map(|sum| too_little(&sum.level)).unwrap_or_default();
        out = out.child(
            kit::card(p).gap(12.0).child(text(msg).font(ty::BODY).color(p.text).wrap()).child(
                row()
                    .gap(10.0)
                    .child(kit::button(p, &t("train.go_record"), BtnKind::Primary, true, |s: &mut AppState| {
                        s.screen = Screen::Record
                    }))
                    .child(kit::button(p, &t("train.go_speak"), BtnKind::Glass, zero, |s: &mut AppState| {
                        s.screen = Screen::Speak
                    })),
            ),
        );
        return out.children(place(s, p));
    }

    out = out.child(epochs_card(s, p));

    let epochs = shown_epochs(s);
    let backend = crate::ui::onboarding::training_backend(s);
    let est = match tr.epoch_s {
        Some(e) => tf("speed.about_here", &[("time", &fmt_dur(epochs as f32 * e))]),
        None => estimate(backend, epochs),
    };
    let bar = tr.chooser.bar(s, *p, order(s).as_ref(), false);
    if let Some(send) = bar.send {
        let send = send.text();
        let key = format!("big-{send}");
        let send = Button::new(send).primary().large().icon(&icons::COIN).key(key).on_press(start).build(*p);
        let button = row().gap(10.0).center_y().children(bar.chip).child(send);
        let note = comes_as_new(s).map(|said| text(said).font(ty::CAPTION).color(p.text_dim).wrap());
        return out.child(col().w_full().items_center().gap(10.0).pt(6.0).child(button).children(note));
    }
    let queued = super::queue::waits_turn(s) || shell::models_away(s).is_some();
    let why = super::queue::view::why_it_would_wait(s).filter(|_| queued);
    let trained = voices::active_voice_info(s).is_some_and(|v| v.trained);
    let label = match (trained, queued) {
        (false, false) => t("train.start"),
        (false, true) => t("speak.add_to_queue"),
        (true, false) => t("train.train_again"),
        (true, true) => format!("{} · {}", t("train.train_again"), t("speak.add_to_queue")),
    };
    let button = kit::big_button(p, &label, can_train, start);
    let button = match bar.chip {
        Some(chip) => row().gap(10.0).center_y().child(chip).child(button),
        None => button,
    };
    out.child(
        col()
            .w_full()
            .items_center()
            .gap(10.0)
            .pt(6.0)
            .children(trained.then(|| text(t("train.again_replaces")).font(ty::CAPTION).color(p.text_dim).wrap()))
            .child(button)
            .children(why.map(|why| text(why).font(ty::CAPTION).color(p.warn).wrap()))
            .child(text(est).font(ty::CAPTION).color(p.text_dim))
            .child(text(t("train.keep_using")).font(ty::CAPTION).color(p.text_faint)),
    )
}

fn epochs_card(s: &AppState, p: &Palette) -> El {
    let tr = &s.train;
    let rec = tr.summary.as_ref().map_or(0, |(_, x)| x.recommended_epochs);
    let shown = shown_epochs(s);

    let seg = |id: &'static str, label: String, on: bool, manual: bool| {
        row()
            .key(format!("seg-{id}"))
            .role("button")
            .label(label.clone())
            .h(30.0)
            .px(16.0)
            .center()
            .radius(radius::CONTROL)
            .focusable(true)
            .fill(if on { p.accent } else { rune::Color::TRANSPARENT })
            .hover(p.glass_hover)
            .on_press(move |s: &mut AppState| {
                s.train.manual = manual;
                if !manual
                    && let Some((_, x)) = &s.train.summary
                    && x.recommended_epochs > 0
                {
                    s.train.epochs = x.recommended_epochs.clamp(EPOCH_MIN, EPOCH_MAX);
                }
            })
            .child(text(label).font(ty::LABEL).color(if on { p.on_accent } else { p.text_dim }))
    };
    let toggle = row()
        .gap(2.0)
        .padding(3.0)
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
        .child(seg("Auto", t("train.auto"), !tr.manual, false))
        .child(seg("Custom", t("train.custom"), tr.manual, true));

    let mut card = kit::card(p).gap(14.0).child(
        row()
            .w_full()
            .center_y()
            .child(
                col()
                    .grow(1.0)
                    .gap(2.0)
                    .child(text(t("train.epochs_title")).font(ty::TITLE).color(p.text))
                    .child(text(t("train.epochs_help")).font(ty::CAPTION).color(p.text_dim).wrap()),
            )
            .child(toggle),
    );

    let stepper = |label: &'static str, delta: i32| {
        kit::button(p, label, BtnKind::Glass, true, move |s: &mut AppState| {
            let v = (s.train.epochs as i32 + delta).clamp(EPOCH_MIN as i32, EPOCH_MAX as i32);
            s.train.epochs = v as u32;
        })
    };
    let mut line = row().w_full().gap(10.0).center_y();
    if tr.manual {
        line = line
            .child(stepper("-", -(EPOCH_STEP as i32)))
            .child(el().w(110.0).h(40.0).center().radius(radius::CONTROL).fill(p.well).border(1.0, p.well_rim).child(
                text(shown.to_string()).font(rune::TextStyle::new(20.0, 650.0).features("'tnum' 1")).color(p.text),
            ))
            .child(stepper("+", EPOCH_STEP as i32));
        for preset in [100u32, 200, 300, 500] {
            let on = tr.epochs == preset;
            line = line.child(
                row()
                    .key(format!("preset-{preset}"))
                    .role("button")
                    .label(tn("train.epochs", preset as u64, &[]))
                    .h(28.0)
                    .px(12.0)
                    .center()
                    .radius(radius::CONTROL)
                    .focusable(true)
                    .border(1.0, if on { p.accent } else { p.well_rim })
                    .hover(p.glass_hover)
                    .on_press(move |s: &mut AppState| s.train.epochs = preset)
                    .child(text(preset.to_string()).font(ty::CAPTION).color(if on { p.text } else { p.text_dim })),
            );
        }
    } else {
        line = line
            .child(
                text(if rec > 0 { rec.to_string() } else { t("train.auto_value") })
                    .font(rune::TextStyle::new(20.0, 650.0).features("'tnum' 1"))
                    .color(p.text),
            )
            .child(text(t("train.auto_hint")).font(ty::CAPTION).color(p.text_dim));
    }
    card = card.child(line);
    card
}

fn stage_chips(p: &Palette, current: Stage, done: bool) -> El {
    let mut r = row().w_full().gap(8.0).center_y().justify_center().flex_wrap();
    for (i, st) in Stage::ALL.iter().enumerate() {
        let idx = Stage::ALL.iter().position(|x| *x == current).unwrap_or(0);
        let (fill, border, ink) = if done || i < idx {
            (p.ok.alpha(0.16), p.ok.alpha(0.4), p.ok)
        } else if i == idx {
            (p.accent.alpha(0.3), p.accent, p.text)
        } else {
            (rune::Color::TRANSPARENT, p.well_rim, p.text_faint)
        };
        if i > 0 {
            r = r.child(text("\u{2192}").font(ty::CAPTION).color(p.text_faint));
        }
        let mut chip = row()
            .key(format!("stage-{i}"))
            .h(28.0)
            .px(14.0)
            .center()
            .radius(radius::CONTROL)
            .fill(fill)
            .border(1.0, border)
            .gap(6.0);
        if done || i < idx {
            chip = chip.child(text("\u{2713}").font(ty::CAPTION).color(ink));
        }
        r = r.child(chip.child(text(st.label()).font(ty::LABEL).color(ink)));
    }
    r
}

fn progress_view(s: &AppState, p: &Palette, name: &str) -> El {
    let tr = &s.train;
    let elapsed = tr.started.map_or(tr.elapsed_s, |st| st.elapsed().as_secs_f32());
    let starting = tr.phase == Phase::Starting;
    let headline = if tr.pausing {
        t("train.pausing_title")
    } else if starting && tr.resuming {
        t("train.resuming_title")
    } else if starting {
        t("train.starting_title")
    } else {
        tr.stage.title()
    };
    let epoch_text = if tr.stage == Stage::Train && tr.total_epochs > 0 {
        tf("train.epoch_of", &[("epoch", &tr.epoch), ("total", &tr.total_epochs)])
    } else if tr.total_epochs > 0 {
        tn("train.epochs_planned", tr.total_epochs as u64, &[])
    } else {
        String::new()
    };
    let eta = tr.eta_s.map_or_else(|| t("train.calculating"), fmt_dur);

    let metrics = row()
        .w_full()
        .gap(14.0)
        .child(stat(p, t("train.stat_progress"), format!("{:.0}%", tr.pct)))
        .child(stat(p, t("train.stat_elapsed"), fmt_dur(elapsed)))
        .child(stat(p, t("train.stat_remaining"), eta));

    let mut actions = row().w_full().gap(10.0).center_y().justify_end();
    if tr.confirm_cancel {
        actions = actions
            .child(text(t("train.stop_confirm")).font(ty::CAPTION).color(p.bad))
            .child(kit::button(p, &t("train.stop"), BtnKind::Danger, true, cancel))
            .child(kit::button(p, &t("train.keep_training"), BtnKind::Glass, true, |s: &mut AppState| {
                s.train.confirm_cancel = false
            }));
    } else {
        let label = if tr.pausing { t("train.pausing_button") } else { t("train.pause") };
        actions = actions
            .children(tr.item.map(|_| turn::queue_button(p)))
            .child(kit::button(p, &label, BtnKind::Glass, can_pause(s), pause))
            .child(kit::button(p, &t("train.cancel"), BtnKind::Glass, !tr.stopping, |s: &mut AppState| {
                s.train.confirm_cancel = true
            }));
    }

    let mut card =
        kit::panel(p)
            .gap(18.0)
            .child(
                row()
                    .w_full()
                    .center_y()
                    .child(
                        col().grow(1.0).gap(4.0).child(text(headline).font(ty::TITLE).color(p.text)).child(
                            text(tf("train.voice_name", &[("name", &name)])).font(ty::CAPTION).color(p.text_dim),
                        ),
                    )
                    .child(text(epoch_text).font(rune::TextStyle::new(15.0, 620.0).features("'tnum' 1")).color(p.text)),
            )
            .child(stage_chips(p, tr.stage, false))
            .child(kit::progress(p, tr.pct / 100.0))
            .child(metrics);
    if let Some(n) = &tr.note {
        card = card.child(text(n.get()).font(ty::CAPTION).color(p.text_dim));
    }
    if tr.pausing {
        card = card.child(text(t("train.pausing_help")).font(ty::CAPTION).color(p.text_dim).wrap());
    }
    card = card.child(actions);
    let hint = if tr.resuming && tr.phase == Phase::Starting {
        t("train.hint_resuming")
    } else if tr.stage == Stage::Train {
        t("train.hint_training")
    } else {
        t("train.hint_preparing")
    };
    col().w_full().gap(14.0).child(card).child(text(hint).font(ty::CAPTION).color(p.text_faint).wrap())
}

fn fmt_when(iso: &str) -> String {
    // `2026-11-11T17:42:10` -> `2026-11-11 17:42`
    let s = iso.replace('T', " ");
    s.get(..16).unwrap_or(&s).to_string()
}

fn paused_view(s: &AppState, p: &Palette, pz: &PausedTraining, name: &str) -> El {
    let tr = &s.train;
    let title = if pz.interrupted { t("train.interrupted_title") } else { t("train.paused_title") };
    let when = pz.paused_at.as_deref().map(fmt_when);
    let body = if pz.interrupted {
        tf("train.interrupted_body", &[("name", &name), ("epoch", &pz.epoch), ("total", &pz.total_epochs)])
    } else {
        tf("train.paused_body", &[("name", &name), ("epoch", &pz.epoch), ("total", &pz.total_epochs)])
    };
    let pct = overall_pct(pz.epoch, pz.total_epochs);
    let mut card = kit::panel(p)
        .items_center()
        .gap(14.0)
        .child(
            el().size(56.0, 56.0)
                .radius(radius::CARD)
                .center()
                .fill(p.warn.alpha(0.18))
                .border(1.0, p.warn.alpha(0.5))
                .child(icon_el(&icons::PAUSE, 26.0, p.warn)),
        )
        .child(text(title).font(ty::DISPLAY).color(p.text))
        .child(text(body).font(ty::BODY).color(p.text_dim).wrap())
        .child(kit::progress(p, pct / 100.0))
        .child(
            row()
                .w_full()
                .gap(14.0)
                .child(stat(
                    p,
                    t("train.stat_saved_at"),
                    tf("train.epoch_of", &[("epoch", &pz.epoch), ("total", &pz.total_epochs)]),
                ))
                .child(stat(p, t("train.stat_done"), format!("{pct:.0}%")))
                .child(stat(p, t("train.stat_when"), when.unwrap_or_else(|| "-".into()))),
        );
    let failed = voices::active_voice(s).and_then(|voice| turn::of_voice(s, voice)?.error.clone());
    if let Some(why) = failed {
        card = card.child(kit::notice(p, Tone::Danger, &why));
    } else if let Some(n) = tr.note.as_ref().filter(|_| of_active(s)) {
        card = card.child(kit::notice(p, Tone::Accent, &n.get()));
    }
    let mut actions = row().gap(10.0).center_y().justify_center().flex_wrap();
    let act = |act: fn(&mut AppState, &str)| {
        move |s: &mut AppState| {
            if let Some(voice) = voices::active_voice(s).map(str::to_owned) {
                act(s, &voice);
            }
        }
    };
    if tr.confirm_discard {
        actions = actions
            .child(text(t("train.discard_confirm")).font(ty::CAPTION).color(p.bad))
            .child(kit::button(p, &t("train.discard"), BtnKind::Danger, true, act(discard)))
            .child(kit::button(p, &t("train.keep_it"), BtnKind::Glass, true, |s: &mut AppState| {
                s.train.confirm_discard = false
            }));
    } else {
        actions = actions
            .child(kit::big_button(p, &t("train.resume"), true, act(turn::resume)))
            .child(turn::queue_button(p))
            .child(kit::button(p, &t("train.discard"), BtnKind::Ghost, true, |s: &mut AppState| {
                s.train.confirm_discard = true
            }));
    }
    card = card.child(actions);
    let hint = if super::queue::waits_turn(s) { t("queue.resume_in_line") } else { t("train.paused_hint_ready") };
    col().w_full().gap(14.0).child(card).child(text(hint).font(ty::CAPTION).color(p.text_faint).wrap())
}

pub fn close_overlay(s: &AppState, p: &Palette) -> Option<El> {
    let tr = &s.train;
    if tr.close == CloseDialog::Hidden {
        return None;
    }
    let can_pause = can_pause(s);
    let has_ckpt = tr.stage == Stage::Train && tr.epoch >= 5;
    let mut card = col()
        .key("close-dialog")
        .w(500.0)
        .padding(22.0)
        .gap(12.0)
        .radius(radius::PANEL)
        .fill(rune::oklcha(0.2, 0.03, 255.0, 0.96))
        .border_gradient(1.0, p.rim_top, p.rim_bottom)
        .shadow(18.0, 50.0, p.shadow);
    if tr.close == CloseDialog::Pausing {
        card = card
            .child(text(t("train.close_pausing_title")).font(ty::TITLE).color(p.text))
            .child(text(t("train.close_pausing_body")).font(ty::BODY).color(p.text_dim).wrap())
            .child(
                row()
                    .w_full()
                    .justify_end()
                    .gap(10.0)
                    .child(kit::button(p, &t("train.stay_open"), BtnKind::Glass, true, |s: &mut AppState| {
                        s.train.close = CloseDialog::Hidden
                    }))
                    .child(kit::button(p, &t("train.close_anyway"), BtnKind::Ghost, true, |s: &mut AppState| {
                        s.train.quit_requested = true
                    })),
            );
    } else {
        card = card
            .child(text(t("train.close_title")).font(ty::TITLE).color(p.text))
            .child(text(t("train.close_body")).font(ty::BODY).color(p.text_dim).wrap());
        if let Some(n) = &tr.close_note {
            card = card.child(kit::notice(p, Tone::Warning, &n.get()));
        }
        if !can_pause {
            card = card.child(text(t("train.close_no_pause")).font(ty::CAPTION).color(p.text_faint).wrap());
        }
        let anyway = if has_ckpt { t("train.close_anyway_checkpoint") } else { t("train.close_anyway_restart") };
        card = card.child(
            col()
                .w_full()
                .gap(8.0)
                .child(kit::big_button(p, &t("train.pause_and_close"), can_pause, |s: &mut AppState| {
                    pause(s);
                    if s.train.pausing {
                        s.train.close = CloseDialog::Pausing;
                        s.train.close_note = None;
                    }
                }))
                .child(kit::button(p, &t("train.keep_training"), BtnKind::Glass, true, |s: &mut AppState| {
                    s.train.close = CloseDialog::Hidden
                }))
                .child(kit::button(p, &anyway, BtnKind::Ghost, true, |s: &mut AppState| s.train.quit_requested = true)),
        );
    }
    Some(
        el().key("close-layer")
            .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
            .center()
            .fill(rune::Color::BLACK.alpha(0.55))
            .on_press(|_: &mut AppState| {})
            .child(card),
    )
}

fn done_view(p: &Palette, epochs: u32, elapsed_s: f32, name: &str) -> El {
    kit::panel(p)
        .items_center()
        .gap(14.0)
        .child(
            el().size(56.0, 56.0)
                .radius(radius::CARD)
                .center()
                .fill(p.ok.alpha(0.2))
                .border(1.0, p.ok.alpha(0.5))
                .child(text("\u{2713}").font(rune::TextStyle::new(26.0, 700.0)).color(p.ok)),
        )
        .child(text(t("train.done_title")).font(ty::DISPLAY).color(p.text))
        .child(
            text(tn("train.done_body", epochs as u64, &[("name", &name), ("time", &fmt_dur(elapsed_s))]))
                .font(ty::BODY)
                .color(p.text_dim)
                .wrap(),
        )
        .child(stage_chips(p, Stage::Index, true))
        .child(kit::big_button(p, &t("train.go_speak"), true, |s: &mut AppState| {
            s.train.phase = Phase::Idle;
            s.screen = Screen::Speak;
        }))
        .child(kit::button(p, &t("train.train_again"), BtnKind::Ghost, true, |s: &mut AppState| {
            s.train.phase = Phase::Idle;
            refresh_summary(s);
        }))
}

fn failed_view(p: &Palette, msg: &str) -> El {
    col().w_full().gap(14.0).child(kit::notice(p, Tone::Danger, msg)).child(
        row()
            .gap(10.0)
            .child(kit::button(p, &t("train.try_again"), BtnKind::Primary, true, |s: &mut AppState| {
                s.train.phase = Phase::Idle;
                refresh_summary(s);
            }))
            .child(kit::button(p, &t("train.go_voices"), BtnKind::Glass, true, |s: &mut AppState| {
                s.screen = Screen::Voices
            })),
    )
}

fn base(s: &mut AppState) {
    s.screen = Screen::Train;
    s.shell.set_engine(shell::EngineStatus::Ready {
        device: None,
        tts: Some("ready".into()),
        rvc: Some("ready".into()),
    });
    s.shell.voices = vec![shell::VoiceInfo {
        preset: None,
        id: "my-voice".into(),
        name: "My voice".into(),
        dataset_minutes: 6.4,
        parts: 5,
        trained: false,
        trained_epochs: 0,
        paused: None,
        ..Default::default()
    }];
    s.shell.active_voice = Some("my-voice".into());
    s.train = TrainState::default();
    s.train.last_voice = Some("my-voice".into());
    s.train.last_screen = Some(Screen::Train);
    s.train.summary = Some((
        "my-voice".into(),
        Summary {
            total_minutes: 6.4,
            parts: 5,
            level: "trainable".into(),
            message: "Good amount of audio. Training will give a clearly better match than a quick voice.".into(),
            recommended_epochs: 300,
        },
    ));
    s.train.epochs = 300;
    s.train.voice_id = Some("my-voice".into());
    s.onboarding.device = Some(crate::ui::onboarding::DeviceInfo {
        backend: Some("cuda".into()),
        name: Some("NVIDIA GeForce RTX 4070".into()),
        vram_gb: Some(12.0),
        version: None,
        vendor: None,
        cpu_fallback: Vec::new(),
    });
}

fn scene_idle(s: &mut AppState) {
    base(s);
}
fn scene_in_line(s: &mut AppState) {
    turn::scene_queue(s);
    s.screen = Screen::Train;
}
fn scene_waiting(s: &mut AppState) {
    scene_in_line(s);
    s.shell.active_voice = Some("grandpa".into());
}
fn scene_custom(s: &mut AppState) {
    base(s);
    s.train.manual = true;
    s.train.epochs = 200;
}
fn scene_short(s: &mut AppState) {
    base(s);
    if let Some((_, x)) = &mut s.train.summary {
        x.total_minutes = 0.9;
        x.parts = 1;
        x.level = "zero_shot".into();
        x.message = "About a minute is enough for a quick voice, not for training.".into();
        x.recommended_epochs = 0;
    }
}
fn scene_no_voice(s: &mut AppState) {
    base(s);
    s.shell.voices.clear();
    s.shell.active_voice = None;
    s.train.last_voice = None;
    s.train.summary = None;
}
fn running(s: &mut AppState, stage: Stage, epoch: u32, pct: f32, eta: Option<f32>, elapsed: f32) {
    base(s);
    let t = &mut s.train;
    t.phase = Phase::Running;
    t.stage = stage;
    t.epoch = epoch;
    t.total_epochs = 300;
    t.pct = pct;
    t.eta_s = eta;
    t.elapsed_s = elapsed;
}
fn scene_preprocess(s: &mut AppState) {
    running(s, Stage::Preprocess, 0, 4.0, None, 35.0);
}
pub(super) fn scene_running(s: &mut AppState) {
    running(s, Stage::Train, 118, 41.0, Some(2010.0), 1380.0);
}
fn scene_cancel_confirm(s: &mut AppState) {
    scene_running(s);
    s.train.confirm_cancel = true;
}
fn scene_done(s: &mut AppState) {
    base(s);
    s.train.phase = Phase::Done { epochs: 300, elapsed_s: 3310.0 };
    s.train.pct = 100.0;
}
fn scene_error(s: &mut AppState) {
    base(s);
    s.train.phase =
        Phase::Failed("Training ran out of memory. Close other programs that use the GPU and try again.".into());
}

fn paused_at(s: &mut AppState, epoch: u32, interrupted: bool) {
    s.shell.voices[0].paused =
        Some(PausedTraining { epoch, total_epochs: 300, paused_at: Some("2026-11-11T17:42:10".into()), interrupted });
}
fn scene_pausing(s: &mut AppState) {
    scene_running(s);
    s.train.pausing = true;
    s.train.job = Some("job-4".into());
}
fn scene_paused(s: &mut AppState) {
    base(s);
    paused_at(s, 115, false);
    s.train.note = Some(Said::new(|| tf("train.paused_note", &[("epoch", &115), ("total", &300)])));
}
fn scene_discard_confirm(s: &mut AppState) {
    scene_paused(s);
    s.train.note = None;
    s.train.confirm_discard = true;
}
fn scene_interrupted(s: &mut AppState) {
    base(s);
    paused_at(s, 105, true);
}
fn scene_resuming(s: &mut AppState) {
    base(s);
    paused_at(s, 115, false);
    let t = &mut s.train;
    t.phase = Phase::Starting;
    t.resuming = true;
    t.stage = Stage::Train;
    t.epoch = 115;
    t.total_epochs = 300;
    t.pct = overall_pct(115, 300);
    t.elapsed_s = 6.0;
}
fn scene_close(s: &mut AppState) {
    scene_running(s);
    s.train.job = Some("job-4".into());
    s.train.close = CloseDialog::Ask;
}
fn scene_close_early(s: &mut AppState) {
    scene_preprocess(s);
    s.train.close = CloseDialog::Ask;
}
fn scene_close_pausing(s: &mut AppState) {
    scene_pausing(s);
    s.train.close = CloseDialog::Pausing;
}

fn demo_cloud(s: &mut AppState) {
    base(s);
    cloud::demo_training(s);
    let part = |n| crate::engine::path::FullPath::full(std::env::temp_dir().join(format!("part{n}.wav")));
    let stamp = pack::Stamp { bytes: 6_773_760, modified: 0 };
    let files = (1..=5).filter_map(|n| Some(Recording { path: part(n).ok()?, stamp })).collect();
    s.train.recordings = Some(Recordings { files, ms: 384_000, refusal: None });
}

fn pick_place(s: &mut AppState, tier: u8) {
    let order = order(s);
    chooser::pick(s, chooser, order.as_ref(), Where::Cloud { tier });
}

fn scene_where(s: &mut AppState) {
    demo_cloud(s);
    pick_place(s, 1);
}

fn scene_where_menu(s: &mut AppState) {
    scene_where(s);
    s.train.chooser.choosing = true;
}

/// The menu where this computer cannot start a training, and the cloud neither.
fn scene_where_lacks(s: &mut AppState, change: fn(&mut AppState)) {
    demo_cloud(s);
    change(s);
    s.train.chooser.choosing = true;
}

fn scene_where_refused(s: &mut AppState, refusal: Refusal) {
    demo_cloud(s);
    let recordings = s.train.recordings.as_mut().expect("demo_cloud sets them");
    recordings.refusal = Some(refusal);
    recordings.files = vec![recordings.files[0].clone(); 500];
    s.train.chooser.choosing = true;
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("train-where", scene_where),
        ("train-where-menu", scene_where_menu),
        ("train-where-many", |s| scene_where_refused(s, Refusal::TooMany)),
        ("train-where-personal", |s| scene_where_refused(s, Refusal::Personal)),
        ("train-where-unreadable", |s| scene_where_refused(s, Refusal::Unreadable)),
        ("train-where-module", |s| scene_where_lacks(s, |s| s.shell.components = Some(vec![]))),
        ("train-where-paused", |s| scene_where_lacks(s, |s| paused_at(s, 115, false))),
        ("train-pausing", scene_pausing),
        ("train-paused", scene_paused),
        ("train-discard", scene_discard_confirm),
        ("train-interrupted", scene_interrupted),
        ("train-resuming", scene_resuming),
        ("train-close", scene_close),
        ("train-close-early", scene_close_early),
        ("train-close-pausing", scene_close_pausing),
        ("train-idle", scene_idle),
        ("train-add-to-queue", scene_in_line),
        ("train-waiting", scene_waiting),
        ("train-custom", scene_custom),
        ("train-short", scene_short),
        ("train-novoice", scene_no_voice),
        ("train-preprocess", scene_preprocess),
        ("train-running", scene_running),
        ("train-cancel", scene_cancel_confirm),
        ("train-done", scene_done),
        ("train-error", scene_error),
    ]
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "a training",
        ask: |s| s.train.phase = Phase::Running,
        asks: |s| is_training(s),
        waits: Some("modules.busy_training"),
    },
    shell::Asked {
        what: "the recordings",
        ask: |s| drop(s.train.pending.insert(7, Tag::Summary("a".into()))),
        asks: |s| !s.train.pending.is_empty(),
        waits: None,
    },
    shell::Asked {
        what: "a paused training deleted",
        ask: |s| drop(s.train.pending.insert(7, Tag::Discard("a".into()))),
        asks: |s| !s.train.pending.is_empty(),
        waits: Some("modules.busy_saving"),
    },
];

#[cfg(test)]
mod tests {
    use super::estimate;

    #[test]
    fn every_graphics_card_gets_the_cuda_estimate() {
        let cuda = estimate(Some("cuda"), 300);
        assert_eq!(estimate(Some("rocm"), 300), cuda);
        assert_eq!(estimate(Some("xpu"), 300), cuda);
        assert_eq!(estimate(None, 300), cuda);
        assert_ne!(estimate(Some("cpu"), 300), cuda);
        assert_ne!(estimate(Some("mps"), 300), cuda);
    }
}

#[cfg(all(test, not(feature = "appstore")))]
mod away_tests {
    use super::*;
    use crate::i18n::{Lang, set_for_thread};
    use crate::ui::cloud::chooser::tests::{ORDER_CHANGED, says_why};
    use crate::ui::license;
    use crate::ui::queue::store::Folder;
    use rune::runtime::{Env, Runtime};

    const SEND: &str = "Send to the cloud · 288 credits";

    fn today() -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        base(&mut s);
        s.shell.asked = Some(Vec::new());
        s
    }

    /// 6.4 minutes of recordings and 300 epochs: 1,920 units.
    fn ready() -> AppState {
        let mut s = today();
        demo_cloud(&mut s);
        s
    }

    fn agreed() -> AppState {
        let mut s = ready();
        s.settings.cloud_consent.insert(cloud::Kind::Train, 1);
        s
    }

    fn window(s: AppState) -> Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 900.0), Env::new(true, 1.0), text);
        rt.poll = Some(|s, _, tx| {
            shell::settle(s, tx);
            false
        });
        draw(&mut rt);
        rt
    }

    /// The cloud is chosen, and the user had time to read what the button says.
    fn chosen(s: AppState) -> Runtime<AppState> {
        let mut rt = window(s);
        rt.update(|s, _| pick_place(s, 0));
        draw(&mut rt);
        assert!(has(&rt, &format!("big-{SEND}")), "{:?}", keys(&rt));
        rt
    }

    /// Long enough for the next press to count.
    fn draw(rt: &mut Runtime<AppState>) {
        rt.frame(0.0);
        rt.frame(0.6);
        for _ in 0..40 {
            if !rt.frame(0.1) {
                break;
            }
        }
    }

    fn click(rt: &mut Runtime<AppState>, key: &str) {
        rt.click(key);
        draw(rt);
    }

    fn keys(rt: &Runtime<AppState>) -> Vec<String> {
        rt.elements().iter().filter_map(|e| e.path.rsplit('/').next().map(str::to_owned)).collect()
    }

    fn has(rt: &Runtime<AppState>, key: &str) -> bool {
        keys(rt).iter().any(|of| of == key)
    }

    fn said(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
        let inside = |path: &str| path.split('/').any(|part| part == key);
        rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text).collect()
    }

    type Change = fn(&mut AppState);

    /// Its path, its text and its place.
    type Shown = (String, Option<String>, [f32; 4]);

    fn shown(rt: &Runtime<AppState>) -> Vec<Shown> {
        rt.elements().into_iter().map(|e| (e.path, e.text, e.rect)).collect()
    }

    fn toasts(s: &AppState) -> Vec<&str> {
        s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
    }

    /// The epochs of every training that was started here.
    fn started(s: &AppState) -> Vec<Value> {
        let asked = s.shell.asked.as_ref().unwrap();
        asked.iter().filter(|(of, _)| of == "train.start").map(|(_, params)| params["epochs"].clone()).collect()
    }

    fn nothing_was_started(s: &AppState) -> bool {
        s.queue.items.is_empty() && started(s).is_empty() && s.train.phase == Phase::Idle
    }

    #[test]
    fn without_the_cloud_the_tab_is_as_before() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let before = shown(&window(today()));
        assert!(before.len() > 30);
        for close in [cloud::demo_closed as fn(&mut AppState), license::demo_none] {
            let mut s = ready();
            close(&mut s);
            // The mode shows in the title bar.
            let tab = |all: &[Shown]| {
                let of_tab = all.iter().filter(|(path, ..)| path.contains("train") || path.contains("big-"));
                of_tab.cloned().collect::<Vec<_>>()
            };
            let mut rt = window(s);
            assert!(!has(&rt, "where"));
            assert_eq!(tab(&shown(&rt)), tab(&before));
            click(&mut rt, "big-Start training");
            assert_eq!((started(&rt.state), rt.state.queue.away_open().count()), (vec![json!(300)], 0));
        }
        assert!(has(&window(ready()), "where"));
    }

    #[test]
    fn what_the_tab_cannot_start_is_not_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let nothing: [(&str, Change); 10] = [
            ("a paused run", |s| paused_at(s, 115, false)),
            ("no summary", |s| s.train.summary = None),
            ("too short", |s| s.train.summary.as_mut().unwrap().1.level = "zero_shot".into()),
            ("not measured", |s| s.train.recordings = None),
            ("no voice", |s| s.shell.active_voice = None),
            ("a voice for personal use", |s| s.shell.voices[0].not_commercial = true),
            ("training here", |s| s.train.phase = Phase::Running),
            ("trained", |s| s.train.phase = Phase::Done { epochs: 300, elapsed_s: 1.0 }),
            ("failed", |s| s.train.phase = Phase::Failed("No.".into())),
            ("no training component", |s| s.shell.components = Some(Default::default())),
        ];
        assert_eq!(order(&ready()).map(|order| order.parts().to_vec()), Some(vec![1_920]));
        for (what, change) in nothing {
            let mut rt = window(agreed());
            rt.update(|s, _| {
                pick_place(s, 0);
                change(s);
                assert_eq!(order(s), None, "{what}");
                follow_place(s);
            });
            assert_eq!(rt.state.train.chooser.place(), Where::Here, "{what}");
            rt.update(start_pressed);
            assert!(rt.state.queue.items.is_empty(), "{what}");
        }
    }

    #[test]
    fn the_menu_says_why_the_cloud_does_not_train() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        fn measured_again(s: &mut AppState) {
            let fresh = ready();
            (s.shell.active_voice, s.train.last_voice) = (fresh.shell.active_voice, fresh.train.last_voice);
            (s.train.summary, s.train.recordings) = (fresh.train.summary, fresh.train.recordings);
        }
        fn summary(s: &mut AppState) -> &mut Summary {
            &mut s.train.summary.as_mut().unwrap().1
        }
        const MEASURING: &str = "The recordings are being measured…";
        let cases: [(Change, &str, Change); 13] = [
            (
                |s| license::demo(s, true, false),
                "The cloud works in Commercial mode only.",
                |s| license::demo(s, true, true),
            ),
            (
                |s| s.shell.components = Some(vec![]),
                "The cloud can train once voice training is installed on this computer. Install it first.",
                |s| s.shell.components = Some(vec!["training".into()]),
            ),
            (
                |s| s.shell.active_voice = None,
                "Add a voice first (from files or by reading aloud), or pick one at the top right.",
                measured_again,
            ),
            (
                |s| s.shell.voices[0].not_commercial = true,
                "Choose another voice: this one is for personal use only.",
                |s| s.shell.voices[0].not_commercial = false,
            ),
            (
                |s| paused_at(s, 115, false),
                "The training of this voice is paused here. Resume it, or press \"Discard\" to train in the cloud.",
                |s| s.shell.voices[0].paused = None,
            ),
            (|s| s.train.summary = None, MEASURING, measured_again),
            (
                |s| (s.train.summary, s.train.summary_error) = (None, Some("They cannot be read.".into())),
                "They cannot be read.",
                measured_again,
            ),
            (
                |s| {
                    s.train.summary = None;
                    s.shell.set_engine(shell::EngineStatus::Starting { since: 0.0 });
                },
                "Waiting for the engine to start…",
                measured_again,
            ),
            (
                |s| summary(s).level = "zero_shot".into(),
                "This is enough for a quick voice you can use right away, but not for training. Record more for the \
                 full quality.",
                |s| summary(s).level = "trainable".into(),
            ),
            (
                |s| summary(s).level = "too_short".into(),
                "There is not enough audio yet. Record at least a few minutes first.",
                |s| summary(s).level = "great".into(),
            ),
            (|s| (s.train.recordings, s.train.is_measuring) = (None, true), MEASURING, measured_again),
            (
                |s| s.train.recordings.as_mut().unwrap().ms = 0,
                "There is not enough audio yet. Record at least a few minutes first.",
                measured_again,
            ),
            (|s| summary(s).recommended_epochs = 0, "Choose the number of epochs first.", |s| s.train.manual = true),
        ];
        for (change, why, mended) in cases {
            let mut s = ready();
            change(&mut s);
            says_why(&mut window(s), "train-where", why, mended);
        }
    }

    #[test]
    fn a_training_that_cannot_start_here_has_no_time_here() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let changes: [(Change, usize); 3] =
            [(|_| (), 3), (|s| s.shell.components = Some(vec![]), 2), (|s| paused_at(s, 115, false), 2)];
        for (change, lines) in changes {
            let mut s = ready();
            change(&mut s);
            let mut rt = window(s);
            click(&mut rt, "where");
            assert_eq!(said(&rt, "train-where-here").len(), lines);
        }
    }

    #[test]
    fn a_row_of_the_queue_asks_for_what_the_tab_would_have_sent() {
        let folder = Folder::new("train-row");
        let dataset = folder.dir().join("voices/my-voice/dataset");
        dataset.create_dir_all().unwrap();
        for name in ["part1.wav", "part2.wav"] {
            dataset.join(name).write(crate::ui::away::pack::tests::wav(200.0)).unwrap();
        }
        for manual in [None, Some(120)] {
            let mut s = ready();
            s.shell.data_dir = folder.dir();
            (s.train.manual, s.train.epochs) = (manual.is_some(), manual.unwrap_or(300));
            s.train.recordings = Some(recordings::measure(&folder.dir(), "my-voice"));
            s.queue.set_paused(true);
            let (priced, new, by_tab) = cloud_job(&s).unwrap();
            turn::add(&mut s);
            s.train.epochs = 500;
            let row = s.queue.items.last().unwrap().clone();
            assert_eq!((row.status, &row.away), (queue::Status::Waiting, &None));
            let found = to_cloud::demo_found(&s, &row);
            queue::measure::demo(&mut s, &row, found);
            let model = queue::to_cloud::model(&s, &row).unwrap();
            let by_row = queue::to_cloud::draft(&s, &row, &model).unwrap();
            assert_eq!(queue::to_cloud::order(&s, &row, &by_row), Some(priced));
            let sent = queue::to_cloud::sent(&s, &row, &by_row).unwrap();
            assert_eq!((by_row.recipe, by_row.parts), (by_tab.recipe, by_tab.parts));
            assert_eq!((by_row.recordings, by_row.model), (by_tab.recordings, by_tab.model));
            assert_eq!((sent.params, sent.text, sent.voice, sent.lang), (new.params, new.text, new.voice, new.lang));
        }
    }

    #[test]
    fn a_running_or_ended_training_has_no_chip() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let phases = [Phase::Running, Phase::Done { epochs: 300, elapsed_s: 1.0 }, Phase::Failed("No.".into())];
        for phase in phases {
            let mut s = ready();
            s.train.phase = phase;
            assert!(!has(&window(s), "where"));
        }
    }

    fn start_pressed(s: &mut AppState, _: &mut Tx) {
        start(s);
    }

    #[test]
    fn auto_epochs_are_the_summarys_recommendation() {
        let mut s = ready();
        s.train.summary.as_mut().unwrap().1.recommended_epochs = 250;
        s.train.epochs = 25;
        let parts = |s: &AppState| order(s).unwrap().parts().to_vec();
        assert_eq!(parts(&s), [1_600]);
        s.train.manual = true;
        assert_eq!(parts(&s), [160]);
        s.train.epochs = EPOCH_MAX;
        assert_eq!(parts(&s), [6_400]);
    }

    #[test]
    fn start_with_the_cloud_chosen_adds_a_train_item() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = agreed();
        s.shell.voices[0].language = "uk".into();
        let mut rt = chosen(s);
        assert_eq!(said(&rt, "where"), ["Cloud · 288 credits"]);
        assert!(crate::ui::components::has_icon(&rt, SEND));
        click(&mut rt, &format!("big-{SEND}"));
        let s = &rt.state;
        let item = &s.queue.items[0];
        assert_eq!((s.queue.items.len(), item.kind), (1, queue::Kind::Train));
        assert_eq!((item.voice_id.as_str(), item.voice.as_str(), item.lang.as_str()), ("my-voice", "My voice", "uk"));
        assert_eq!((&item.params["epochs"], &item.params["units"]), (&json!(300), &json!(1_920)));
        assert_eq!(item.params["recordings"].as_array().unwrap().len(), 5);
        let away = item.away.as_ref().unwrap();
        assert_eq!((away.credits, away.tier, away.model.as_str(), away.parts), (288, 0, "rvc", 1));
        assert_eq!((started(s), &s.train.phase), (vec![], &Phase::Idle));
        assert!(toasts(s).is_empty(), "the server has not answered");
        assert_eq!(s.train.chooser.place(), Where::Here);
        assert!(has(&rt, "big-Start training"));
    }

    #[test]
    fn this_computer_trains_as_before_while_the_cloud_is_offered() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for manual in [false, true] {
            let mut s = agreed();
            s.train.manual = manual;
            let mut rt = window(s);
            assert_eq!(said(&rt, "where"), ["This computer"]);
            click(&mut rt, "big-Start training");
            assert_eq!((started(&rt.state), rt.state.queue.away_open().count()), (vec![json!(300)], 0));
            assert_eq!(rt.state.train.phase, Phase::Starting);
        }
    }

    #[test]
    fn epochs_that_changed_before_the_click_do_not_spend_more_than_was_shown() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let more = |s: &mut AppState| (s.train.manual, s.train.epochs) = (true, 600);
        for is_settled in [false, true] {
            let mut rt = chosen(agreed());
            rt.update(|s, _| {
                more(s);
                if is_settled {
                    shell::settle(s, &mut Tx::default());
                }
                start(s);
            });
            assert!(nothing_was_started(&rt.state), "{is_settled}");
            assert_eq!(toasts(&rt.state), [ORDER_CHANGED]);
        }
        let mut rt = chosen(agreed());
        rt.update(|s, _| more(s));
        rt.frame(0.02);
        assert_eq!(said(&rt, "where"), ["This computer"]);
        rt.update(|s, _| pick_place(s, 0));
        rt.frame(0.02);
        assert_eq!(said(&rt, "where"), ["Cloud · 576 credits"]);
        rt.update(start_pressed);
        assert!(nothing_was_started(&rt.state), "too soon to have been read");
        draw(&mut rt);
        rt.update(start_pressed);
        let item = &rt.state.queue.items[0];
        assert_eq!((item.away.as_ref().unwrap().credits, &item.params["epochs"]), (576, &json!(600)));
    }

    #[test]
    fn what_changed_before_the_click_at_the_same_price_is_not_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // A training has no model or language of its own to choose.
        let changes: [(&str, Change); 3] = [
            ("voice", |s| {
                let mut other = voices::active_voice_info(s).unwrap().clone();
                other.id = "other".into();
                s.shell.voices.push(other);
                s.shell.active_voice = Some("other".into());
                s.train.last_voice = Some("other".into());
                s.train.summary.as_mut().unwrap().0 = "other".into();
            }),
            ("epochs", |s| {
                (s.train.manual, s.train.epochs) = (true, 600);
                s.train.recordings.as_mut().unwrap().ms /= 2;
            }),
            ("recordings", |s| {
                s.train.recordings.as_mut().unwrap().files.pop();
            }),
        ];
        for (what, change) in changes {
            for drawn in [false, true] {
                let mut rt = chosen(agreed());
                let before = order(&rt.state).unwrap();
                rt.update(|s, _| {
                    change(s);
                    follow_place(s);
                });
                let after = order(&rt.state).unwrap();
                assert_eq!((before != after, before.parts()), (true, after.parts()), "{what}");
                if drawn {
                    rt.frame(0.02);
                    assert!(!has(&rt, &format!("big-{SEND}")), "{what}");
                }
                rt.update(start_pressed);
                assert!(nothing_was_started(&rt.state), "{what} {drawn}");
                assert_eq!(toasts(&rt.state), [ORDER_CHANGED], "{what}");
                assert_eq!(rt.state.train.chooser.place(), Where::Here, "{what}");
            }
        }
    }

    #[test]
    fn a_yes_to_the_consent_sends_the_training_with_the_credits_it_named() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = chosen(ready());
        click(&mut rt, &format!("big-{SEND}"));
        assert!(nothing_was_started(&rt.state));
        let consent = said(&rt, "cloud-consent");
        assert!(consent[1].starts_with("The recordings and") && consent[2] == "288 credits", "{consent:?}");
        click(&mut rt, "cloud-consent-yes");
        let item = &rt.state.queue.items[0];
        assert_eq!((item.kind, item.away.as_ref().unwrap().credits), (queue::Kind::Train, 288));
        assert!(started(&rt.state).is_empty());

        let mut rt = chosen(ready());
        click(&mut rt, &format!("big-{SEND}"));
        click(&mut rt, "cloud-consent-no");
        assert!(nothing_was_started(&rt.state));
    }

    #[test]
    fn the_menu_says_why_the_cloud_does_not_take_these_recordings() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (refusal, why) in [
            (Refusal::TooMany, "This voice has 500 recordings. The cloud takes at most 398."),
            (
                Refusal::Personal,
                "One of these recordings was made for personal use only. The cloud cannot train with it.",
            ),
            (Refusal::Unreadable, "One of these recordings cannot be read. Check them in Record."),
        ] {
            let mut s = agreed();
            let recordings = s.train.recordings.as_mut().unwrap();
            (recordings.refusal, recordings.files) = (Some(refusal), vec![recordings.files[0].clone(); 500]);
            let mut rt = window(s);
            assert_eq!(said(&rt, "where"), ["This computer"]);
            click(&mut rt, "where");
            assert_eq!(said(&rt, "train-where-note"), [why]);
            assert!(has(&rt, "train-where-here") && said(&rt, "train-where-cloud-0") == ["Cloud"]);
            rt.update(|s, _| pick_place(s, 0));
            assert_eq!(rt.state.train.chooser.place(), Where::Here);
        }
        let mut rt = chosen(agreed());
        rt.update(|s, _| {
            s.train.recordings.as_mut().unwrap().refusal = Some(Refusal::Personal);
            start(s);
        });
        assert!(nothing_was_started(&rt.state));
        assert!(toasts(&rt.state)[0].starts_with("One of these recordings was made for personal use"));
    }

    #[test]
    fn a_training_over_the_largest_job_is_too_large_and_not_unknown() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = agreed();
        s.train.recordings.as_mut().unwrap().ms = 60_000 * 4_000;
        let mut rt = window(s);
        click(&mut rt, "where");
        assert_eq!(said(&rt, "train-where-note"), ["This training is too large for the cloud. Choose fewer epochs."]);
    }

    #[test]
    fn the_menu_asks_for_the_prices_and_the_chip_is_there_before_them() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = agreed();
        s.cloud.prices = None;
        let mut rt = window(s);
        assert_eq!((said(&rt, "where"), rt.state.cloud.asked), (vec!["This computer".to_owned()], 0));
        click(&mut rt, "where");
        assert_eq!((rt.state.cloud.asked, rt.state.train.chooser.choosing), (1, true));
        rt.update(|s, _| s.screen = Screen::Record);
        draw(&mut rt);
        assert!(!rt.state.train.chooser.choosing);
    }

    /// The confirmed stop of a training here is where Start is, or not far from it.
    #[test]
    fn a_press_on_stop_as_the_training_ends_sends_and_starts_nothing() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for picks_again in [false, true] {
            let mut rt = chosen(agreed());
            rt.update(|s, _| s.train.phase = Phase::Running);
            draw(&mut rt);
            assert_eq!(rt.state.train.chooser.place(), Where::Here, "the choice was made in the other bar");
            rt.update(|s, _| {
                s.train.phase = Phase::Idle;
                if picks_again {
                    pick_place(s, 0);
                    start(s);
                }
            });
            assert!(nothing_was_started(&rt.state), "no frame has shown Start yet");
            rt.frame(0.02);
            rt.click("big-Start training");
            assert!(nothing_was_started(&rt.state), "{picks_again}");
            assert_eq!(rt.state.train.chooser.place(), Where::Here);
            draw(&mut rt);
            rt.click("big-Start training");
            assert_eq!((started(&rt.state).len(), rt.state.queue.away_open().count()), (1, 0), "a press for Start");
        }
    }

    #[test]
    fn a_press_on_start_as_a_training_begins_does_nothing() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = chosen(agreed());
        rt.update(|s, _| {
            s.train.phase = Phase::Running;
            start(s);
        });
        assert!(rt.state.queue.items.is_empty() && started(&rt.state).is_empty());
    }

    #[test]
    fn a_book_that_holds_the_graphics_card_does_not_hold_the_cloud() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = agreed();
        s.book.start_req = Some(7);
        let mut rt = window(s);
        assert!(has(&rt, "big-Add to queue"));
        rt.update(|s, _| pick_place(s, 0));
        draw(&mut rt);
        click(&mut rt, &format!("big-{SEND}"));
        let sent: Vec<bool> = rt.state.queue.items.iter().map(queue::Item::made_elsewhere).collect();
        assert_eq!((sent, started(&rt.state)), (vec![true], vec![]));
    }

    #[test]
    fn a_voice_of_unknown_origin_is_asked_about_before_anything_is_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = chosen(agreed());
        rt.update(|s, _| s.shell.voices[0].origin_unknown = true);
        draw(&mut rt);
        rt.update(start_pressed);
        assert!(nothing_was_started(&rt.state));
        assert!(!shell::overlays(&rt.state, Palette::new()).is_empty());
    }

    #[test]
    fn the_recordings_are_measured_with_the_summary_where_the_cloud_is_usable() {
        let folder = Folder::new("train-measure");
        let dataset = folder.dir().join("voices/my-voice/dataset");
        dataset.create_dir_all().unwrap();
        for name in ["part1.wav", "part2.wav"] {
            dataset.child(name).unwrap().write(pack::tests::wav(90.0)).unwrap();
        }
        let summary = |s: &mut AppState| {
            refresh_summary(s);
            let id = *s.train.pending.keys().next().unwrap();
            let result = Ok(json!({ "level": "trainable", "recommended_epochs": 200 }));
            on_engine(s, &EngineMsg::Response { id, result });
        };
        let mut s = ready();
        s.shell.data_dir = folder.dir();
        s.train.recordings = None;
        summary(&mut s);
        let measured = s.train.recordings.clone().unwrap();
        assert_eq!((measured.files.len(), measured.ms, measured.refusal), (2, 180_000, None));
        assert_eq!(order(&s).unwrap().parts(), [600]);
        s.shell.active_voice = None;
        settle(&mut s);
        assert_eq!(s.train.recordings, None);

        let mut s = ready();
        s.shell.data_dir = folder.dir();
        s.train.recordings = None;
        cloud::demo_closed(&mut s);
        summary(&mut s);
        assert_eq!(s.train.recordings, None, "for a user of today no recording is opened");

        let mut s = ready();
        s.shell.data_dir = folder.dir();
        s.train.recordings = None;
        license::demo(&mut s, true, false);
        settle(&mut s);
        assert_eq!(s.train.recordings, None);
        license::demo(&mut s, true, true);
        settle(&mut s);
        assert_eq!(s.train.recordings.unwrap().ms, 180_000, "Commercial mode came on after the summary");
    }

    #[test]
    fn the_lengths_of_the_voice_before_are_not_taken_for_this_ones() {
        let mut s = ready();
        let late = s.train.recordings.take().unwrap();
        let turn = s.train.measuring;
        let other = shell::VoiceInfo { id: "other".into(), ..Default::default() };
        s.shell.voices.push(other);
        s.shell.active_voice = Some("other".into());
        settle(&mut s);
        measured(&mut s, turn, late.clone());
        assert_eq!(s.train.recordings, None);
        let turn = s.train.measuring;
        measured(&mut s, turn, late.clone());
        assert_eq!(s.train.recordings, Some(late));
    }

    #[test]
    fn the_bar_says_that_a_new_voice_comes_back() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let says = |rt: &Runtime<AppState>, said: &str| rt.elements().iter().any(|e| e.text.as_deref() == Some(said));
        let named = || {
            let mut s = agreed();
            let voice = voices::active_voice_info(&s).unwrap().id.clone();
            s.shell.voices.iter_mut().find(|v| v.id == voice).unwrap().name = "Anna".into();
            s
        };
        let comes = "You get a new trained voice, to add in the Queue. \"Anna\" stays as it is, and the new voice \
                     has no recordings.";
        let here = t("train.keep_using");
        let mut rt = window(named());
        assert!(says(&rt, &here) && !says(&rt, comes));
        click(&mut rt, "where");
        assert_eq!(said(&rt, "train-where-under"), [comes]);
        let rt = chosen(named());
        assert!(!says(&rt, &here) && says(&rt, comes));
    }
}
