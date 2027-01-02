//! Speak screen: type text, press Generate, hear it in your voice while it is still being made.

use super::away::{Where, pack};
use super::cloud;
use super::cloud::chooser::{self, Chooser, Order, Press};
use super::components::{
    Button, Slider, TextArea, Tone, action_row, badge, dropdown_chip, empty_state, glass_card, glass_edge, glass_panel,
    icon_button, icon_button_if, icon_el, icons, play_button, progress_bar, section_panel, segmented_fill,
    segmented_help, status_dot,
};
use super::lang;
use super::license::{self, Item};
use super::playbar;
use super::queue::{self, QueueState, listen};
use super::shell::{self, EngineStatus, VoiceInfo};
use super::stress;
use super::textbox::{Reading, TextBox, step_buttons, stress_button, with_tools};
use super::theme::{self, Palette, motion, ty};
use super::trash;
use super::voicemodels;
use crate::engine::EngineMsg;
use crate::engine::protocol::{self, EngineError, EngineEvent, NativeVoice, Quality, TtsChunk, TtsStarted};
use crate::i18n::{Said, grouped, t, tf, tn};
use crate::state::{AppState, Screen};
use rune::{
    Align, Color, Cx, El, Key, KeyEvent, Mods, PhysicalInput, PhysicalKeyCode, ScrollSpec, Side, TextEdit, Tx, col, el,
    row, text,
};
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashMap};
use std::path::{Path, PathBuf};

#[cfg(not(target_os = "macos"))]
use crate::engine::path;
use crate::engine::path::{FullPath, Refused};

#[derive(Clone, Debug)]
#[allow(dead_code)]
pub struct Take {
    pub id: u64,
    /// For a result saved before sidecars: its file name.
    pub text: String,
    pub voice: String,
    pub path: PathBuf,
    /// A WAV of it to play. A loaded result in another format has none until its play button asks `outputs.play`
    /// (this is the saved file meanwhile).
    pub play: PathBuf,
    pub duration_s: f32,
    /// `None` for a result saved before sidecars.
    pub elapsed_s: Option<f32>,
    /// Unix seconds.
    pub created: f64,
    pub personal: bool,
    /// The four of `protocol::OutputEntry`.
    pub sha256: Option<String>,
    pub parts: Option<String>,
    pub takes: u32,
    pub made_again: Option<protocol::MadeAgain>,
}

impl Take {
    pub fn from_entry(id: u64, e: protocol::OutputEntry) -> Take {
        let personal = e.personal();
        let text = e.text.filter(|t| !t.trim().is_empty() && !e.legacy).unwrap_or_else(|| e.name.clone());
        let play = e.path_play.filter(|p| !p.as_os_str().is_empty()).unwrap_or_else(|| e.path.clone());
        Take {
            id,
            text,
            voice: e.voice_name.unwrap_or_default(),
            path: e.path,
            play,
            duration_s: e.duration_s.unwrap_or(0.0),
            elapsed_s: e.elapsed_s,
            created: e.created,
            personal,
            sha256: e.sha256,
            parts: e.parts,
            takes: e.takes,
            made_again: e.made_again,
        }
    }
}

#[derive(Clone, Debug)]
struct Active {
    /// The queue's item this job makes.
    item: u64,
    /// The `tts.generate` request; its answer carries the job id.
    req: u64,
    job: Option<String>,
    /// The model that makes it, once the engine has said.
    model: Option<String>,
    started: f64,
    chunks: usize,
    /// Segments expected: the engine's number when it tells us (`exact`), else an estimate from the text.
    total: usize,
    exact: bool,
    /// Characters per segment from `tts.generate`: the weights for progress and the buffering estimate.
    seg_chars: Vec<u32>,
    audio_s: f32,
    /// Generation seconds per audio second from the latest chunk; 0 = unknown.
    rtf: f32,
    /// The files of the chunks so far.
    parts: Vec<PathBuf>,
    text: String,
    voice: String,
    /// The voice id and the language spoken (to record the detected reference language from `tts.done`).
    voice_id: String,
    lang: String,
    /// `book::preset` when it started: its timing counts only for that preset.
    preset: String,
    /// The foreign-reference warning was shown already (from the answer; the end event then stays quiet).
    warned: bool,
    /// Stop pressed before the job id arrived: cancel as soon as it does.
    cancel: bool,
}

impl Active {
    fn new(req: u64, now: f64, text: String, voice: String) -> Active {
        Active {
            item: 0,
            req,
            job: None,
            model: None,
            started: now,
            chunks: 0,
            total: estimate_segments(&text),
            exact: false,
            seg_chars: Vec::new(),
            audio_s: 0.0,
            rtf: 0.0,
            parts: Vec::new(),
            text,
            voice,
            voice_id: String::new(),
            preset: String::new(),
            lang: String::new(),
            warned: false,
            cancel: false,
        }
    }
}

/// Whether playback can start with `buffered_s` of audio ready while the `remaining_s` segments are still being
/// generated at `rtf`: true when every remaining segment is done before the audio before it has played out.
fn can_start(buffered_s: f32, rtf: f32, remaining_s: &[f32]) -> bool {
    let (mut need, mut audio) = (0.0f32, buffered_s);
    for d in remaining_s {
        need += rtf * 1.1 * d;
        if need > audio {
            return false;
        }
        audio += d;
    }
    true
}

/// The part of the text generated so far, weighted by characters when the segments are known.
fn generated(a: &Active) -> Option<f32> {
    let total_chars: u32 = a.seg_chars.iter().sum();
    if a.seg_chars.len() == a.total && total_chars > 0 {
        Some((a.seg_chars.iter().take(a.chunks).sum::<u32>() as f32 / total_chars as f32).max(0.03))
    } else {
        (a.total > 1).then(|| (a.chunks as f32 / a.total as f32).max(0.03))
    }
}

fn should_start(a: &Active) -> bool {
    if a.chunks >= a.total || a.rtf <= 0.0 || a.audio_s <= 0.0 {
        return true;
    }
    let done_chars: u32 = a.seg_chars.iter().take(a.chunks).sum();
    let remaining: Vec<f32> = if a.seg_chars.len() == a.total && done_chars > 0 {
        let per_char = a.audio_s / done_chars as f32;
        a.seg_chars[a.chunks..].iter().map(|c| *c as f32 * per_char).collect()
    } else {
        vec![a.audio_s / a.chunks.max(1) as f32; a.total - a.chunks]
    };
    can_start(a.audio_s, a.rtf, &remaining)
}

/// The running item: its id, its chunk files so far, the part made, and whether enough is buffered to start.
pub(super) fn live_parts(s: &AppState) -> Option<(u64, &[PathBuf], Option<f32>, bool)> {
    let Gen::Active(a) = &s.speak.gen_ else { return None };
    Some((a.item, &a.parts, generated(a), !a.parts.is_empty() && should_start(a)))
}

#[cfg(test)]
pub(super) fn making(s: &mut AppState, item: u64, parts: &[PathBuf]) {
    let mut a = Active::new(1, 0.0, "Hello.".into(), "a".into());
    (a.item, a.parts) = (item, parts.to_vec());
    s.speak.gen_ = Gen::Active(a);
}

#[allow(clippy::large_enum_variant)] // one value in the app state: boxing it saves nothing
#[derive(Clone, Debug, Default)]
enum Gen {
    #[default]
    Idle,
    Active(Active),
}

pub struct SpeakState {
    pub text: TextBox,
    /// 0.4..=1.0, maps to OmniVoice's sampling temperatures.
    pub expressiveness: f32,
    /// 0.3..=1.0, maps to the RVC index rate.
    pub voice_match: f32,
    /// Best (32 decoding steps) or Fast (16).
    pub quality: Quality,
    /// 0.8..=1.3; the engine's `duration_factor = 1 / speed`.
    pub speed: f32,
    /// Ukrainian through HolosTTS when it is installed; off reads Ukrainian with OmniVoice like other languages.
    pub exact_stress: bool,
    pub model: String,
    /// The cloud reads, with `cloud_model`; `model` is the choice for this computer.
    pub in_cloud: bool,
    pub cloud_model: String,
    model_dirty: bool,
    pub(crate) model_menu: bool,
    pub chooser: Chooser,
    speed_loaded: bool,
    /// What `speak-text.txt` holds, so the text is written only when it changed.
    text_saved: Option<String>,
    speed_dirty: bool,
    /// Per voice id, only when it is not the voice's own language.
    pub languages: HashMap<String, String>,
    languages_dirty: bool,
    /// Native (American) accent for English from a voice recorded in another language. Shared with Redub.
    pub native_accent: bool,
    /// `Auto` picks by the voice's pitch.
    pub native_voice: NativeVoice,
    accent_dirty: bool,
    /// The text last sent to `text.language` and that request, then the language the engine found in it.
    lang_asked: Option<String>,
    lang_req: Option<u64>,
    pub(crate) text_language: Option<String>,
    /// An item opened from the queue that waits for the list of voices.
    unlisted: Option<queue::Item>,
    gen_: Gen,
    pub takes: Vec<Take>,
    next_take: u64,
}

impl Default for SpeakState {
    fn default() -> Self {
        let mut text = TextEdit::new("");
        text.focused = true;
        SpeakState {
            text: TextBox::new(text),
            expressiveness: 0.8,
            voice_match: 1.0,
            quality: Quality::Best,
            speed: 1.0,
            exact_stress: super::onboarding::setting("exact_stress").and_then(|v| v.as_bool()).unwrap_or(true),
            model: super::onboarding::setting("speak_model")
                .and_then(|v| v.as_str().map(str::to_owned))
                .unwrap_or_else(|| "auto".into()),
            in_cloud: super::onboarding::setting("speak_in_cloud").and_then(|v| v.as_bool()).unwrap_or(false),
            cloud_model: super::onboarding::setting("speak_cloud_model")
                .and_then(|v| v.as_str().map(str::to_owned))
                .unwrap_or_else(|| "auto".into()),
            model_dirty: false,
            model_menu: false,
            chooser: Chooser::new("speak-where", chooser, generate).with_rules(RULES),
            speed_loaded: false,
            text_saved: None,
            speed_dirty: false,
            languages: HashMap::new(),
            languages_dirty: false,
            native_accent: true,
            native_voice: NativeVoice::Auto,
            accent_dirty: false,
            lang_asked: None,
            lang_req: None,
            text_language: None,
            unlisted: None,
            gen_: Gen::Idle,
            takes: Vec::new(),
            next_take: 0,
        }
    }
}

impl SpeakState {
    pub fn is_generating(&self) -> bool {
        matches!(self.gen_, Gen::Active(_))
    }

    pub fn new_take_id(&mut self) -> u64 {
        self.next_take += 1;
        self.next_take
    }
}

pub fn language(s: &AppState) -> String {
    match shell::active_voice(s) {
        Some(v) => s.speak.languages.get(&v.id).cloned().unwrap_or_else(|| v.lang().to_owned()),
        None => "en".to_owned(),
    }
}

/// The voice's own language is stored as "no choice".
pub fn set_language(s: &mut AppState, code: &str) {
    if s.book.shown
        && let Some(d) = s.book.draft.as_mut()
    {
        d.file.language = code.to_owned();
        return;
    }
    let Some(v) = shell::active_voice(s).cloned() else { return };
    if code == v.lang() {
        s.speak.languages.remove(&v.id);
    } else {
        s.speak.languages.insert(v.id, code.to_owned());
    }
    s.speak.languages_dirty = true;
}

/// English output with no English reference clip, so the voice's clip in another language would lend English
/// its accent.
pub fn accent_applies(s: &AppState, lang: &str) -> bool {
    copies_accent(s, lang) && lends_accent(s, lang)
}

fn lends_accent(s: &AppState, lang: &str) -> bool {
    shell::active_voice(s).is_some_and(|v| lang::base(lang) == "en" && !v.has_reference_in("en"))
}

/// Trained (its RVC model gives the timbre), or the engine has the zero-shot converter (timbre from the clip).
pub fn native_possible(s: &AppState) -> bool {
    shell::active_voice(s).is_some_and(|v| (v.trained && super::setuprun::has(s, "training")) || s.shell.zero_shot_vc)
}

/// `None` (the voice's own reference) unless the native accent applies, is chosen and is possible: an untrained
/// voice without the zero-shot converter would lose its timbre.
pub fn accent_param(s: &AppState, lang: &str) -> Option<NativeVoice> {
    accent_with(s, lang, &reads(s, lang))
}

/// [`accent_param`] where `model` reads.
pub(super) fn accent_with(s: &AppState, lang: &str, model: &str) -> Option<NativeVoice> {
    let applies = copies(s, model) && lends_accent(s, lang);
    (applies && native_possible(s) && s.speak.native_accent).then_some(s.speak.native_voice)
}

/// Native when chosen and possible and the voice has no English reference clip (its English output would use it).
pub fn warm_accent(s: &AppState) -> Option<NativeVoice> {
    (accent_applies(s, "en") && native_possible(s) && s.speak.native_accent).then_some(s.speak.native_voice)
}

pub fn add_reference(s: &mut AppState, code: &str) {
    super::refclip::start_language(s, code);
    shell::set_screen(s, Screen::Voices);
}

/// True when the reference warning was part of the toast.
pub(crate) fn job_notes(s: &mut AppState, accent_note: Option<&str>, reference_note: Option<&str>) -> bool {
    let notes: Vec<&str> = [accent_note, reference_note].into_iter().flatten().filter(|n| !n.is_empty()).collect();
    if !notes.is_empty() {
        shell::toast(s, Tone::Warning, notes.join(" "));
    }
    reference_note.is_some_and(|n| !n.is_empty())
}

/// Records the detected language of `reference.wav` when that clip spoke (not the native clip, not a
/// `reference_<lang>.wav`).
pub(crate) fn note_reference(s: &mut AppState, voice_id: &str, lang: &str, used: &protocol::ReferenceUse) {
    if used.accent.as_deref() == Some("native-us") || used.reference_language.is_none() {
        return;
    }
    let own_clip = s
        .shell
        .voices
        .iter()
        .find(|v| v.id == voice_id)
        .is_some_and(|v| !v.references.iter().any(|r| lang::base(r) == lang::base(lang)));
    if own_clip {
        let value = json!(used.reference_language);
        shell::set_reference_language(s, voice_id, &value);
    }
}

pub(crate) fn active_is_grayed(s: &AppState) -> bool {
    shell::active_voice(s).is_some_and(|v| license::personal_only(s, Item::Voice(v)).is_some())
}

fn cannot_add(s: &AppState) -> Option<String> {
    if matches!(s.shell.engine, EngineStatus::Stopped { .. } | EngineStatus::Unavailable { .. }) {
        return Some(shell::engine_down(s, t("speak.engine_not_running")));
    }
    if shell::active_voice(s).is_none() {
        let voices_unknown = matches!(s.shell.engine, EngineStatus::Idle | EngineStatus::Starting { .. });
        return Some(if voices_unknown { t("speak.wait_engine") } else { t("speak.add_voice_first") });
    }
    active_is_grayed(s).then(|| t("license.choose_voice"))
}

/// The user's press; Speak's text is not on the screen while the parts of a result are.
pub fn generate(s: &mut AppState) {
    if s.parts.is_open() {
        return;
    }
    let Some(pressed) = chooser::pressed(s, chooser, s.speak.is_generating()) else { return };
    go_on(s, pressed);
    super::normox::says_it_reads(s);
}

/// What a press on Generate does, now or once Normox has read the text.
pub(super) fn go_on(s: &mut AppState, pressed: chooser::Pressed) {
    if s.speak.text.edit.text.trim().is_empty() {
        return;
    }
    if let Some(why) = cannot_add(s) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    if license::asks_origin_of_active(s) {
        return;
    }
    if shell::active_voice(s).is_none() {
        return;
    }
    let now = order(s);
    if chooser::refuses_here(s, &pressed, now.as_ref()) {
        return;
    }
    let Some(pressed) = super::normox::first(s, pressed) else { return };
    let order = order(s);
    match pressed.go(s, order.as_ref()) {
        Press::Here => {
            if let Some((mut new, _)) = request(s, false) {
                super::normox::marks_unread(s, &mut new.params);
                queue::add(s, new);
            }
        }
        Press::Cloud(go) => {
            if let Ok((new, draft)) = cloud_job(s) {
                chooser::send(s, go, new, draft);
            }
        }
        Press::Asked | Press::Refused | Press::Covered => {}
    }
}

fn chooser(s: &mut AppState) -> &mut Chooser {
    &mut s.speak.chooser
}

const RULES: chooser::Rules = chooser::Rules {
    refuses: |_, _| None,
    lacks,
    says: |_| None,
    not_here: |s| not_here(s, &language(s)),
    kept: Some(chooser::Kept { is_cloud: |s| voicemodels::in_cloud(s, &language(s)).is_some(), picked: read_in }),
};

/// Why this computer cannot read `code`.
pub(super) fn not_here(s: &AppState, code: &str) -> Option<voicemodels::NotHere> {
    let model = read_by(s, code, &model_here(s, code), false);
    let found = voicemodels::not_here(s, &model).or_else(|| voicemodels::none_here(s, code));
    found.or_else(|| super::nomodel::not_here(s, code))
}

/// The user chose the cloud, or this computer: the Model menu has the models of that place.
pub(super) fn read_in(s: &mut AppState, is_cloud: bool) {
    if s.speak.in_cloud != is_cloud {
        (s.speak.in_cloud, s.speak.model_dirty) = (is_cloud, true);
    }
}

/// The text in the editor as a cloud job, else why it is none.
fn cloud_job(s: &AppState) -> Result<(queue::New, pack::Draft), cloud::Lack> {
    cloud::check_mode(s)?;
    let size = s.speak.text.edit.text.trim().chars().count();
    if size < pack::MIN_PART {
        return Err(tf("cloud.text_short", &[("n", &grouped(pack::MIN_PART as u64))]).into());
    }
    if let Some(why) = cannot_add(s) {
        return Err(why.into());
    }
    if let Some(voice) = shell::active_voice(s) {
        cloud::check_origin(s, &voice.id)?;
    }
    voicemodels::cloud_pick(s, &language(s)).ok_or_else(|| t("cloud.no_model"))?;
    let (new, model) = request(s, true).ok_or_else(|| t("cloud.no_offer"))?;
    cloud::check_model(s, &model)?;
    let draft = pack::speak(new.params.clone(), &model);
    Ok((new, draft))
}

fn is_on_its_way(s: &AppState) -> bool {
    s.queue.away_open().next().is_some() && cloud_job(s).is_ok_and(|(new, _)| s.queue.is_on_its_way(&new))
}

fn priced(s: &AppState) -> Result<Order, cloud::Lack> {
    let (_, draft) = cloud_job(s)?;
    Order::speak(&draft).ok_or_else(|| t("cloud.no_offer").into())
}

fn order(s: &AppState) -> Option<Order> {
    priced(s).ok()
}

fn lacks(s: &AppState) -> Option<cloud::Lack> {
    let has_place = has_screen(s) && shows_places(s) && !s.speak.is_generating();
    has_place.then(|| priced(s).err())?
}

/// The order, while the chooser follows it.
fn followed(s: &AppState) -> Option<Order> {
    s.speak.chooser.needs_order(s).then(|| order(s))?
}

pub(super) fn follow_place(s: &mut AppState) -> bool {
    let order = followed(s).filter(|_| shows_places(s));
    let is_shown = has_screen(s);
    chooser::follow(s, chooser, order.as_ref(), is_shown)
}

/// The parts of a result hide Speak's text and its bar, as another screen does.
fn has_screen(s: &AppState) -> bool {
    s.screen == Screen::Speak && !s.parts.is_open()
}

/// The bar of a book does not name the place and the credits.
fn shows_places(s: &AppState) -> bool {
    !s.book.shown
}

/// What Generate would send to the cloud or to this computer, and the model that would make it there. `None` when
/// Generate would add nothing.
fn request(s: &AppState, is_cloud: bool) -> Option<(queue::New, String)> {
    let text = s.speak.text.edit.text.trim().to_owned();
    let voice = shell::active_voice(s)?.clone();
    if text.is_empty() || cannot_add(s).is_some() || license::origin_open(s, &voice.id) {
        return None;
    }
    let lang = language(s);
    let model = asked_model(s, &lang, is_cloud);
    let reader = read_by(s, &lang, &model, false);
    let (_, mut params) = protocol::tts_generate(
        &voice.id,
        &text,
        s.speak.expressiveness,
        s.speak.voice_match,
        s.speak.quality,
        s.speak.speed,
        &lang,
        &super::formats::output_format(s),
        accent_with(s, &lang, &reader),
        exact_stress(s),
        &model,
    );
    let (places, typed) = (&s.speak.text.normox, &s.speak.text.edit.text);
    if let Some(spoken) = places.spoken(typed) {
        params["spoken"] = json!(spoken);
        params["spoken_pieces"] = json!(places.pieces(typed));
    }
    let new = queue::New {
        kind: queue::Kind::Speak,
        text,
        voice_id: voice.id,
        voice: voice.name,
        lang,
        preset: super::book::preset_with(s, super::book::Job::Speak, &model),
        params,
        accent: Some(queue::Accent { native: s.speak.native_accent, speaker: s.speak.native_voice }),
        away: None,
    };
    Some((new, reader))
}

/// Puts the item's text and settings back into Speak; the queue does not change.
pub(super) fn load_item(s: &mut AppState, item: &queue::Item) {
    shell::set_screen(s, Screen::Speak);
    super::book::set_mode(s, false);
    take_text(s, &item.text);
    take_choices(s, &item.params);
    if let Some(away) = item.away.as_ref().filter(|away| !away.model.is_empty()) {
        (s.speak.in_cloud, s.speak.cloud_model, s.speak.model_dirty) = (true, away.model.clone(), true);
    }
    s.speak.expressiveness =
        item.params["expressiveness"].as_f64().map_or(s.speak.expressiveness, |liveliness| liveliness as f32);
    if let Some(format) = item.params["output_format"].as_str() {
        super::formats::pick_output(s, format);
    }
    s.speak.unlisted = Some(item.clone());
    if shell::voices_listed(s) {
        voices_listed(s);
    }
}

/// Applies what depends on the voice of the item opened last. True when there was one.
pub(super) fn voices_listed(s: &mut AppState) -> bool {
    let Some(item) = s.speak.unlisted.take() else { return false };
    let its_voice = load_voice(s, &item);
    let active = s.shell.active_voice.clone();
    if its_voice {
        // The question about its origin can still be open: these settings are that voice's, not the active one's.
        s.shell.active_voice = Some(item.voice_id.clone());
    }
    // What the settings are of is read from the screen that is shown.
    let shown = (std::mem::replace(&mut s.screen, Screen::Speak), std::mem::take(&mut s.book.shown));
    set_language(s, &item.lang);
    if let Some(accent) = item.accent {
        (s.speak.native_accent, s.speak.native_voice, s.speak.accent_dirty) = (accent.native, accent.speaker, true);
    } else {
        take_accent(s, &item.params);
        if item.params["accent"] == "native-us" {
            s.speak.native_voice = NativeVoice::from_str(item.params["native_voice"].as_str().unwrap_or_default());
        }
    }
    set_exact_stress(s, item.params["exact_stress"] == true);
    (s.screen, s.book.shown) = shown;
    s.shell.active_voice = active;
    true
}

pub(super) fn voice_picked(s: &mut AppState) {
    s.speak.unlisted = None;
}

/// False when the item's voice cannot be used.
fn load_voice(s: &mut AppState, item: &queue::Item) -> bool {
    let id = item.voice_id.as_str();
    let Some(voice) = s.shell.voices.iter().find(|v| v.id == id) else {
        shell::toast(s, Tone::Warning, tf("queue.speak_keeps_voice", &[("voice", &item.voice)]));
        return false;
    };
    if let Some(why) = license::personal_only(s, Item::Voice(voice)) {
        shell::toast(s, Tone::Warning, why);
        return false;
    }
    super::voices::select(s, id);
    true
}

/// False when there is no engine to ask.
pub(super) fn start(s: &mut AppState, item: &queue::Item) -> bool {
    let Some(req) = shell::request(s, "tts.generate", super::normox::unmarked(item.params.clone())) else {
        return false;
    };
    let mut a = Active::new(req, shell::clock_now(s), item.text.clone(), item.voice.clone());
    a.item = item.id;
    (a.voice_id, a.lang, a.preset) = (item.voice_id.clone(), item.lang.clone(), item.preset.clone());
    s.speak.gen_ = Gen::Active(a);
    super::receivers::begin(s);
    true
}

/// The engine takes the item's request later. Its status shows a pause for a training until that ends; a model can load
/// without the app knowing, or never.
pub(super) fn engine_not_free(s: &mut AppState, item: u64, e: &EngineError) -> bool {
    let paused = matches!(&s.shell.engine, EngineStatus::Ready { tts, rvc, .. }
        if [tts, rvc].iter().any(|status| status.as_deref() == Some("paused")));
    match e.code.as_str() {
        "busy" => true,
        "not_ready" if e.reason_is("paused") && paused => true,
        "not_ready" if e.reason_is("paused") || e.reason_is("loading") => {
            let now = shell::clock_now(s);
            s.queue.still_loads(item, now)
        }
        _ => false,
    }
}

/// Ends the job's item, unless the item ended already.
fn end_item(s: &mut AppState, id: u64, end: impl FnOnce(&mut QueueState)) {
    if s.queue.running() == Some(id) {
        end(&mut s.queue);
        if !s.settings.autoplay {
            s.queue.pass(id);
        }
    }
}

fn not_made(s: &mut AppState, a: &Active, e: &EngineError) {
    let (id, why) = (a.item, friendly_error(e));
    // The protocol's one code for RAM and the graphics card's memory.
    if e.code == "no_memory" && queue::models::others_need_its_model(s, id, a.model.as_deref()) {
        end_item(s, id, |q| q.out_of_memory(id, why.clone()));
    } else {
        end_item(s, id, |q| q.failed(id, why.clone()));
    }
    shell::toast(s, Tone::Danger, why);
}

fn press_stop(s: &mut AppState) {
    if !queue::stop_too_soon(s, None) {
        cancel(s);
    }
}

pub fn cancel(s: &mut AppState) {
    let Gen::Active(a) = &mut s.speak.gen_ else { return };
    let Some(job) = a.job.clone() else {
        a.cancel = true;
        return;
    };
    let item = a.item;
    shell::request(s, "tts.cancel", json!({ "job": job }));
    if playbar::live_item(s) == Some(item) {
        shell::stop_audio(s);
    }
    s.speak.gen_ = Gen::Idle;
    end_item(s, item, |q| q.stopped(item));
}

pub(crate) fn toggle_take(s: &mut AppState, id: u64) {
    let Some(take) = s.speak.takes.iter().find(|t| t.id == id) else { return };
    let (file, play) = (take.path.clone(), take.play.clone());
    if super::history::fetch_play(s, trash::Kind::Speak, id, &file, &play) {
        return;
    }
    let Some(take) = s.speak.takes.iter().find(|t| t.id == id) else { return };
    let (path, title) = (take.play.clone(), one_line(&take.text));
    match playbar::toggle(s, &path, title, Said::key("speak.playbar_result"), playbar::Source::Speak) {
        Ok(()) => listen::card_plays(s, &file, &path),
        Err(e) => shell::toast(s, Tone::Danger, e),
    }
}

/// A rough segment count: sentences packed up to ~120 tokens (about 4 characters each).
fn estimate_segments(text: &str) -> usize {
    let (mut segments, mut tokens) = (1usize, 0usize);
    for sentence in text.split_inclusive(['.', '!', '?', '\n']) {
        let t = sentence.trim().chars().count().div_ceil(4);
        if tokens > 0 && tokens + t > 120 {
            segments += 1;
            tokens = 0;
        }
        tokens += t;
    }
    segments
}

fn friendly_error(e: &EngineError) -> String {
    match e.code.as_str() {
        "not_ready" if e.message.is_empty() || e.reason_is("loading") => t("speak.still_loading"),
        "busy" if e.reason_is("book") || e.reason_is("cast") => t("speak.book_reading"),
        "busy" => t("speak.engine_busy"),
        "not_found" => super::errors::say_or(e, &t("speak.voice_not_found")),
        _ => super::errors::say_or(e, &t("speak.generation_failed")),
    }
}

fn ask_language(s: &mut AppState) {
    if s.parts.is_open() {
        return;
    }
    if s.speak.lang_req.is_some() || s.speak.lang_asked.as_deref() == Some(s.speak.text.edit.text.as_str()) {
        return;
    }
    let text = s.speak.text.edit.text.clone();
    s.speak.lang_req = shell::request(s, "text.language", json!({ "text": text }));
    if s.speak.lang_req.is_some() {
        s.speak.lang_asked = Some(text);
    }
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } if s.speak.lang_req == Some(*id) => {
            s.speak.lang_req = None;
            s.speak.text_language = result.as_ref().ok().and_then(|v| v["language"].as_str()).map(str::to_owned);
            return;
        }
        EngineMsg::Ready(_) | EngineMsg::Exited { .. } => (s.speak.lang_asked, s.speak.lang_req) = (None, None),
        _ => {}
    }
    let Gen::Active(mut a) = s.speak.gen_.clone() else { return };
    match msg {
        EngineMsg::Response { id, result } if *id == a.req => match result {
            Ok(v) => {
                let mut notes = (None, None);
                a.model = v["model"].as_str().map(str::to_owned);
                if let Ok(TtsStarted { job, segments, segment_chars, accent_note, reference_note, .. }) =
                    protocol::parse_result(v.clone())
                {
                    a.job = Some(job);
                    if segments > 0 {
                        a.total = segments as usize;
                        a.exact = true;
                    }
                    a.seg_chars = segment_chars;
                    notes = (accent_note, reference_note);
                }
                let stop = a.cancel;
                a.warned = job_notes(s, notes.0.as_deref(), notes.1.as_deref());
                s.speak.gen_ = Gen::Active(a);
                if stop {
                    cancel(s);
                }
            }
            Err(e) => {
                s.speak.gen_ = Gen::Idle;
                if a.cancel {
                    end_item(s, a.item, |q| q.stopped(a.item));
                } else if engine_not_free(s, a.item, e) {
                    end_item(s, a.item, |q| q.refuse(a.item));
                } else {
                    not_made(s, &a, e);
                }
            }
        },
        EngineMsg::Event(ev) if a.job.is_some() && ev.job == a.job => match ev.parse() {
            EngineEvent::TtsChunk { chunk, .. } => on_chunk(s, a, chunk),
            EngineEvent::TtsDone { done, .. } => {
                let play = done.play_path();
                let take = Take {
                    id: s.speak.new_take_id(),
                    text: a.text.clone(),
                    voice: a.voice.clone(),
                    path: done.path.clone(),
                    play,
                    duration_s: done.duration_s,
                    elapsed_s: Some(if ev.data.get("elapsed_s").is_some() {
                        done.elapsed_s
                    } else {
                        (s.shell.now - a.started) as f32
                    }),
                    created: super::history::now_unix(),
                    personal: license::makes_personal(s),
                    sha256: done.sha256.clone(),
                    parts: done.parts.clone(),
                    takes: 0,
                    made_again: None,
                };
                if let Some(e) = take.elapsed_s.filter(|_| done.duration_s >= SPEED_SAMPLE_S) {
                    super::book::note_speed(s, a.preset.clone(), e / done.duration_s);
                }
                if playbar::live_item(s) == Some(a.item) {
                    playbar::finish_live(s, Some((&take.play, one_line(&take.text))));
                }
                let made = queue::Made {
                    path: take.path.clone(),
                    play: take.play.clone(),
                    duration_s: take.duration_s,
                    elapsed_s: take.elapsed_s,
                    personal: take.personal,
                    made_by: ev.data["model"].as_str().map(str::to_owned),
                };
                super::history::add_made(s, take);
                s.speak.gen_ = Gen::Idle;
                end_item(s, a.item, |q| q.done(a.item, made));
                queue::may_lack_words(s, Some(a.item), &done.unsaid);
                // A clip transcribed for the first time by this job: its language is known only now.
                note_reference(s, &a.voice_id, &a.lang, &done.reference);
                if !a.warned
                    && let Some(n) = done.reference.reference_note.clone().filter(|n| !n.is_empty())
                {
                    shell::toast(s, Tone::Warning, n);
                }
                listen::advance(s);
            }
            EngineEvent::TtsError { error, .. } | EngineEvent::JobError { error, .. } => {
                if error.code == "cancelled" {
                    end_item(s, a.item, |q| q.stopped(a.item));
                } else {
                    not_made(s, &a, &error);
                }
                s.speak.gen_ = Gen::Idle;
                if playbar::live_item(s) == Some(a.item) {
                    playbar::finish_live(s, None);
                }
            }
            _ => {}
        },
        EngineMsg::Exited { .. } => {
            s.speak.gen_ = Gen::Idle;
            end_item(s, a.item, |q| {
                if a.cancel { q.stopped(a.item) } else { q.interrupted(a.item, t("queue.engine_stopped")) }
            });
            if playbar::live_item(s) == Some(a.item) {
                playbar::finish_live(s, None);
            }
        }
        _ => {}
    }
}

fn on_chunk(s: &mut AppState, mut a: Active, chunk: TtsChunk) {
    a.chunks += 1;
    if chunk.segments > 0 {
        a.total = chunk.segments as usize;
        a.exact = true;
    }
    a.total = a.total.max(a.chunks);
    a.audio_s += chunk.duration_s;
    a.rtf = if chunk.rtf > 0.0 {
        chunk.rtf
    } else if chunk.ready_s > 0.0 && a.audio_s > 0.0 {
        chunk.ready_s / a.audio_s
    } else {
        0.0
    };
    a.parts.push(chunk.path.clone());
    let (item, made) = (a.item, generated(&a));
    s.speak.gen_ = Gen::Active(a);
    if playbar::live_item(s) == Some(item) {
        let _ = playbar::enqueue(s, &chunk.path);
        playbar::loading(s, made);
    } else {
        listen::advance(s);
    }
}

fn kept_file(name: &'static str) -> Option<FullPath> {
    super::onboarding::data_dir_in_use().map(|dir| dir.join(name))
}

const TEXT_FILE: &str = "speak-text.txt";
/// What Normox changed in `speak-text.txt`.
const NORMOX_FILE: &str = "speak-normox.json";

/// The text survives a restart: read once at start, written in the background when it changes.
fn keep_text(s: &mut AppState) -> bool {
    let Some(saved) = s.speak.text_saved.as_ref() else {
        let text = kept_file(TEXT_FILE).and_then(|path| path.read_to_string().ok()).unwrap_or_default();
        let restore = s.speak.text.edit.text.is_empty() && !text.is_empty();
        if restore {
            s.speak.text.edit = TextEdit::new(&text);
            s.speak.text.edit.focused = true;
            if let Some(marks) = kept_file(NORMOX_FILE).and_then(|path| path.read_to_string().ok()) {
                s.speak.text.normox.restore(&marks, &text);
            }
        }
        s.speak.text_saved = Some(if restore { text } else { s.speak.text.edit.text.clone() });
        return restore;
    };
    if !s.speak.text.normox.take_unsaved() && *saved == s.speak.text.edit.text {
        return false;
    }
    let text = s.speak.text.edit.text.clone();
    s.speak.text_saved = Some(text.clone());
    let marks = s.speak.text.normox.saved();
    std::thread::spawn(move || {
        let (Some(path), Some(beside)) = (kept_file(TEXT_FILE), kept_file(NORMOX_FILE)) else { return };
        let _ = match marks {
            Some(marks) => beside.write_whole(marks),
            None => beside.remove_file(),
        };
        if text.is_empty() {
            let _ = path.remove_file();
            return;
        }
        let _ = path.write_whole(text);
    });
    false
}

pub fn settle(s: &mut AppState) -> bool {
    let mut changed = follow_place(s);
    if !s.shell.scripted() {
        ask_language(s);
        changed |= keep_text(s);
        if !s.speak.speed_loaded {
            s.speak.speed_loaded = true;
            s.speak.speed = super::onboarding::saved_speed();
            if let Some(Value::Object(m)) = super::onboarding::setting("speak_languages") {
                s.speak.languages = m.into_iter().filter_map(|(k, v)| v.as_str().map(|c| (k, c.to_owned()))).collect();
            }
            if let Some(a) = super::onboarding::setting("accent") {
                s.speak.native_accent = a.as_str() != Some("own");
            }
            if let Some(v) = super::onboarding::setting("native_voice") {
                s.speak.native_voice = NativeVoice::from_str(v.as_str().unwrap_or(""));
            }
            changed = true;
        } else {
            if s.speak.speed_dirty {
                s.speak.speed_dirty = false;
                super::onboarding::save_speed(s.speak.speed);
            }
            if s.speak.languages_dirty {
                s.speak.languages_dirty = false;
                super::onboarding::save_setting("speak_languages", json!(s.speak.languages));
            }
            if s.speak.model_dirty {
                s.speak.model_dirty = false;
                super::onboarding::save_setting("speak_model", json!(s.speak.model));
                super::onboarding::save_setting("speak_in_cloud", json!(s.speak.in_cloud));
                super::onboarding::save_setting("speak_cloud_model", json!(s.speak.cloud_model));
            }
            if s.speak.accent_dirty {
                s.speak.accent_dirty = false;
                super::onboarding::save_setting(
                    "accent",
                    json!(if s.speak.native_accent { "native-us" } else { "own" }),
                );
                super::onboarding::save_setting("native_voice", json!(s.speak.native_voice.as_str()));
            }
        }
    }
    changed
}

#[cfg(test)]
pub(super) fn has_unsaved_settings(s: &AppState) -> bool {
    s.speak.speed_dirty || s.speak.languages_dirty || s.speak.model_dirty || s.speak.accent_dirty
}

pub fn clock_origin(s: &AppState) -> Option<f64> {
    match &s.speak.gen_ {
        Gen::Active(a) => Some(a.started),
        Gen::Idle => None,
    }
}

pub fn on_key(s: &mut AppState, ev: &KeyEvent, tx: &mut Tx) -> bool {
    if s.screen == Screen::Speak && ev.key == Key::Enter && ev.mods.cmd {
        if !tx.key_repeat() {
            generate(s);
        }
        return true;
    }
    false
}

#[cfg(not(target_os = "macos"))]
fn spawn(mut cmd: std::process::Command) -> Result<(), String> {
    cmd.spawn().map(|_| ()).map_err(|e| super::errors::logged(&t("speak.open_failed"), e))
}

fn not_handed(refused: Refused) -> String {
    super::errors::logged(&t("speak.open_failed"), refused)
}

/// The App Store build's sandbox does not let it start `open`; NSWorkspace works in both builds.
#[cfg(target_os = "macos")]
fn workspace(path: &FullPath, reveal: bool) -> Result<(), String> {
    use objc2_app_kit::NSWorkspace;
    use objc2_foundation::{NSArray, NSString, NSURL};
    let plain = path.plain().map_err(not_handed)?;
    let url = NSURL::fileURLWithPath(&NSString::from_str(&plain.to_string_lossy()));
    let workspace = NSWorkspace::sharedWorkspace();
    if reveal {
        workspace.activateFileViewerSelectingURLs(&NSArray::from_retained_slice(&[url]));
        return Ok(());
    }
    if workspace.openURL(&url) {
        Ok(())
    } else {
        Err(super::errors::logged(&t("speak.open_failed"), format!("NSWorkspace did not open {}", plain.display())))
    }
}

#[cfg(target_os = "macos")]
pub fn open_file(path: &Path) -> Result<(), String> {
    workspace(&FullPath::full(path).map_err(not_handed)?, false)
}

#[cfg(not(target_os = "macos"))]
pub fn open_file(path: &Path) -> Result<(), String> {
    let path = FullPath::full(path).map_err(not_handed)?;
    #[cfg(target_os = "windows")]
    let mut c = path::program("explorer");
    #[cfg(not(target_os = "windows"))]
    let mut c = path::program("xdg-open");
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        // Explorer splits its command line at commas unless the path is in quotes.
        c.raw_arg(format!("\"{}\"", path.plain().map_err(not_handed)?.display()));
    }
    #[cfg(not(target_os = "windows"))]
    path::PathArgs::path_arg(&mut c, &path).map_err(not_handed)?;
    spawn(c)
}

pub fn reveal_file(path: &Path) -> Result<(), String> {
    let path = FullPath::full(path).map_err(not_handed)?;
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        let mut c = path::program("explorer");
        // Quoted by Rust as a whole, "/select,..." is not read as /select (rust-lang/rust#29494).
        c.raw_arg(format!("/select,\"{}\"", path.plain().map_err(not_handed)?.display()));
        spawn(c)
    }
    #[cfg(target_os = "macos")]
    {
        workspace(&path, true)
    }
    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    {
        let mut c = path::program("xdg-open");
        path::PathArgs::path_arg(&mut c, &path.parent().unwrap_or_else(|| path.clone())).map_err(not_handed)?;
        spawn(c)
    }
}

pub(super) fn fmt_time(secs: f32) -> String {
    let t = secs.max(0.0).round() as u32;
    format!("{}:{:02}", t / 60, t % 60)
}

pub fn view(s: &AppState, cx: &mut Cx<AppState>) -> El {
    let p = theme::palette(s, cx);
    if s.book.shown {
        let lists = |own_scroll| super::book::side_panel(s, p, own_scroll);
        return with_side(s, p, cx, super::book::panel(s, p), 1, lists).key("speak");
    }
    let main = super::parts::view(s, p, cx).unwrap_or_else(|| text_panel(s, p, cx));
    with_side(s, p, cx, main, 1, |own_scroll| results_panel(s, p, own_scroll)).key("speak")
}

/// A page with [`side_column`] and, between it and `main`, the handle that hides it.
pub(crate) fn with_side(
    s: &AppState,
    p: Palette,
    cx: &mut Cx<AppState>,
    main: El,
    lists: u8,
    results: impl Fn(bool) -> El,
) -> El {
    let shown = s.settings.side;
    let page = row().w_full().h_full().pl(16.0).pb(16.0).child(main);
    let page = if shown { page.child(side_column(s, p, cx, lists, results)) } else { page.pr(16.0) };
    page.child(side_tab(p, shown))
}

/// Hides and shows the side panel. It comes out only under the pointer or keyboard focus.
fn side_tab(p: Palette, shown: bool) -> El {
    static CLOSE: rune::Icon = rune::Icon {
        name: "side-close",
        view: 16.0,
        body: r#"<path d="M3.6 4L7.6 8L3.6 12M8.6 4L12.6 8L8.6 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>"#,
    };
    static OPEN: rune::Icon = rune::Icon {
        name: "side-open",
        view: 16.0,
        body: r#"<path d="M12.4 4L8.4 8L12.4 12M7.4 4L3.4 8L7.4 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>"#,
    };
    let (glyph, help) = if shown { (&CLOSE, t("speak.side_hide")) } else { (&OPEN, t("speak.side_show")) };
    // Opaque under the glass: the edge of the panel behind it showed through.
    let tab = icon_button(p, "side-toggle", glyph, &help, |_| {})
        .on_press_tx(|s: &mut AppState, tx| {
            // Sliding redrew the whole window for 0.7 s, and the first frames were late on a card at rest.
            tx.instant();
            super::settings::set_side(s, !s.settings.side);
        })
        .size(26.0, 56.0)
        .pr(2.0)
        .corners([12.0, 0.0, 0.0, 12.0])
        .fill(rune::oklcha(0.18, 0.018, 255.0, 1.0))
        .hover(rune::oklcha(0.215, 0.022, 255.0, 1.0));
    let fade = rune::Curve::tween(0.15, rune::Easing::EASE_IN_OUT);
    col()
        .key("side-edge")
        // The window cuts the right rim off.
        .pin(None, Some(0.0), Some(-2.0), Some(16.0))
        .w(26.0)
        .justify_center()
        .hover_group()
        .hover_motion(fade, fade)
        .child(tab.group_opacity(0.0, 1.0))
}

const RESULTS_MIN_H: f32 = 240.0;

/// With `own_scroll` the Results list scrolls inside its panel; without it the whole column scrolls (one scroller,
/// so the wheel works anywhere over it).
/// `lists`: how many of them `results` makes, one under the other.
fn side_column(s: &AppState, p: Palette, cx: &mut Cx<AppState>, lists: u8, results: impl Fn(bool) -> El) -> El {
    let least = f32::from(lists) * RESULTS_MIN_H;
    let side_h = cx.layout_with("side", |r| r[3]);
    let show_style = !super::redub::no_style(s);
    let style_h = if show_style { cx.layout_with("side-style", |r| r[3]).unwrap_or(0.0) } else { 0.0 };
    let cramped = side_h.is_some_and(|h| h < style_h + 16.0 + least);
    let normox = (s.screen == Screen::Speak)
        .then(|| {
            let lang = if s.book.shown { style_language(s) } else { s.text_language() };
            super::normox::panel(s, p, &lang)
        })
        .flatten();
    let style = show_style.then(|| {
        let style = super::parts::style_panel(s, p).unwrap_or_else(|| style_panel(s, p));
        col().key("side-style").w_full().gap(16.0).child(style).children(normox)
    });
    // One tree in both layouts: switching while the window resizes only changes sizes and the scroll, and nothing
    // remounts (it blinked).
    let list = col().key("side-results").w_full();
    let list = if cramped { list.min_h(least) } else { list.grow(1.0).min_h(0.0) };
    let inner = col().key("side-inner").w_full().gap(16.0).children(style).child(list.child(results(!cramped)));
    // The scroll cuts the panels' shadows at its edges, so those are at the main panel and the window.
    let side = col().key("side").w(352.0).px(16.0).h_full();
    if cramped {
        side.scroll(ScrollSpec { stick_bottom: false }).scroll_anchor().child(inner)
    } else {
        side.child(inner.h_full())
    }
}

pub(super) const UNDO_KEYS: &str = if cfg!(target_os = "macos") { "Cmd+Z" } else { "Ctrl+Z" };
pub(super) const REDO_KEYS: &str = if cfg!(target_os = "macos") { "Cmd+Shift+Z" } else { "Ctrl+Shift+Z" };

// Rune keeps the undo history but has no can_undo: try it on a copy (the history's snapshots are shared).
pub(super) fn can_undo(t: &TextEdit) -> bool {
    let mut probe = t.clone();
    probe.undo();
    probe.text != t.text
}

pub(super) fn can_redo(t: &TextEdit) -> bool {
    let mut probe = t.clone();
    probe.redo();
    probe.text != t.text
}

/// Replaces the whole text as one undo step, so a clear or an opened file can be undone.
pub fn replace_text(t: &mut TextEdit, text: &str) {
    t.undo_group(|t| {
        t.set_selection(0, t.text.len());
        t.insert(text);
    });
    t.focused = true;
}

/// Puts another text in the place of the one in Speak, and of the parts of a result.
pub fn take_text(s: &mut AppState, text: &str) {
    super::parts::close(s);
    super::normox::leave(s, text);
    replace_text(&mut s.speak.text.edit, text);
}

/// The Stress action has a vowel to act on in this box.
pub(super) fn can_stress(s: &AppState, shown: &Reading) -> bool {
    let (start, end) = shown.input.edit.range();
    let used = super::marks::used(s, shown.reader());
    !shown.locked
        && stress::applies(&shown.language)
        && stress::target(&shown.input.edit.text, start..end, &used).is_some()
}

/// The Stress action on the box on the screen.
pub(super) fn stress_on_screen(s: &mut AppState) {
    let used = s.text_box().map_or_else(Vec::new, |shown| super::marks::used(s, shown.reader()));
    s.with_text_box(|input| stress_vowel(&mut input.edit, &used));
}

/// The Stress action on a text box, as one undo step that keeps the caret and selection. `used` are the speech marks
/// that the model of its text uses.
fn stress_vowel(t: &mut TextEdit, used: &[&str]) {
    let (start, end) = t.range();
    if let Some(edit) = stress::target(&t.text, start..end, used) {
        let (anchor, focus) = (edit.map(t.anchor), edit.map(t.focus));
        t.undo_group(|t| {
            t.set_selection(edit.range.start, edit.range.end);
            t.insert(&edit.word);
            t.set_selection(anchor, focus);
        });
    }
    t.focused = true;
}

/// The Stress shortcut, matched by where the key sits: layouts give it other characters, or none.
pub(super) fn stress_press(s: &mut AppState, ev: &PhysicalInput) -> bool {
    let PhysicalInput::Key { key: PhysicalKeyCode::Quote, mods, pressed: true, repeat, .. } = ev else {
        return false;
    };
    stress_shortcut(s, *mods, *repeat)
}

/// The press of a script or a host that sends no physical key, or in a part whose row is not built, where only this
/// handler hears it.
pub(super) fn stress_key(s: &mut AppState, ev: &KeyEvent, tx: &mut Tx) -> bool {
    let quote = tx.physical_key().map_or(ev.key == Key::Command('\''), |key| key == PhysicalKeyCode::Quote);
    quote && stress_shortcut(s, ev.mods, tx.key_repeat())
}

/// False leaves the key to the input method, or to the app in a language without stresses.
fn stress_shortcut(s: &mut AppState, mods: Mods, repeat: bool) -> bool {
    let chord = mods.cmd && !mods.shift && !mods.alt;
    let takes = |on: &Reading| !on.input.edit.is_composing() && stress::applies(&on.language);
    if !chord || !s.text_box().is_some_and(|on| takes(&on)) {
        return false;
    }
    // A held shortcut must not switch the accent on and off.
    if !repeat {
        stress_on_screen(s);
    }
    true
}

pub(super) const WORDS_PER_S: f32 = 2.6;
/// A take shorter than this is mostly start-up time: it says little about the speed.
const SPEED_SAMPLE_S: f32 = 30.0;
/// Speech shorter than this is made in seconds on any computer that has a measured speed.
const MAKE_HINT_S: f32 = 60.0;

/// The word count and about how long reading the text takes.
pub fn speech_estimate(text: &str) -> Option<String> {
    let words = text.split_whitespace().count();
    (words > 0)
        .then(|| tn("speak.estimate", words as u64, &[("time", &fmt_time((words as f32 / WORDS_PER_S).round()))]))
}

pub(super) fn speech_s(text: &str, speed: f32) -> f32 {
    super::design::speech_seconds(text) / speed.max(0.5)
}

/// How long the queue's items take, with what is left of the one being made.
pub(super) fn queue_time(s: &AppState) -> Option<String> {
    let work: Vec<_> = s
        .queue
        .items
        .iter()
        .filter(|i| i.away.is_none() && !queue::waits_for_license(s, i))
        .filter_map(|i| {
            if i.book.is_some() {
                let open = matches!(i.status, queue::Status::Waiting | queue::Status::Running);
                return open.then(|| (super::book::rate_of(s, &i.preset), super::book::turn::left_s(s, i)));
            }
            if let Some(maker) = queue::jobs::maker(i.kind) {
                let open = matches!(i.status, queue::Status::Waiting | queue::Status::Running);
                return open.then(|| (maker.left)(s, i));
            }
            let left = match i.status {
                queue::Status::Waiting => 1.0,
                queue::Status::Running if item_made(s) == Some(i.id) => 1.0 - progress(s)?.2?,
                _ => return None,
            };
            let speed = i.params["speed"].as_f64().unwrap_or(1.0) as f32;
            Some((super::book::rate_of(s, &i.preset), left * speech_s(&i.text, speed)))
        })
        .collect();
    super::speed::time_for(&work)
}

fn make_estimate(s: &AppState) -> Option<String> {
    let (rate, speech_s) = make_rate(s)?;
    Some(tf("speak.estimate_make", &[("time", &rate.label(speech_s))]))
}

/// How fast this computer makes the text, and the text's seconds of speech.
fn make_rate(s: &AppState) -> Option<(super::speed::Rate, f32)> {
    let speech_s = speech_s(&s.speak.text.edit.text, s.speak.speed);
    let rate = super::book::make_rate(s, super::book::Job::Speak).filter(|_| speech_s >= MAKE_HINT_S)?;
    Some((rate, speech_s))
}

fn text_panel(s: &AppState, p: Palette, cx: &mut Cx<AppState>) -> El {
    // An icon like the others: with a label the head row ran past the panel in longer languages.
    let open_help = format!("{}: {}", t("speak.open_file").trim_end_matches(['…', '.']), t("speak.open_file_help"));
    let open =
        icon_button_if(p, "speak-open-file", &icons::FILE, &open_help, true, |s| super::book::choose_file(s, false));
    let clear =
        icon_button_if(p, "speak-clear", &icons::TRASH, &t("speak.clear"), !s.speak.text.edit.text.is_empty(), |s| {
            take_text(s, "")
        });
    // The head is pinned over the panel's top edge: in a narrow window it stops short of the title.
    let width = |key: &str| cx.layout_with(key, |r| r[2]);
    let (panel_w, title_w) = (width("text-panel"), width("text-panel-title"));
    let others = [title_w, width("speak-marks"), width("speak-mode")].into_iter().sum::<Option<f32>>();
    let shown = s.speak_box();
    let stress = stress_button(s, p, &shown);
    // Beside them: the panel's padding, four round buttons and the gaps. The stress button takes its width and a gap,
    // and in the narrowest window 13 leaves the Text/Book switch 7 px outside the head (Polish, 1040 wide).
    let (fifth, tight) = if stress.is_some() { (48.0, 11.0) } else { (0.0, 13.0) };
    let room = panel_w.zip(others).map_or(0.0, |(panel, others)| panel - others - 262.0 - fifth);
    let head = row()
        .key("speak-head")
        .pin(None, Some(14.5), Some(22.0), None)
        .gap(if room > 0.0 { 16.0 } else { tight })
        .center_y()
        .instant_changes()
        .child(row().gap(8.0).center_y().children(step_buttons(s, p, &s.speak_box())))
        .child(row().gap(8.0).center_y().child(clear).child(open))
        .children(stress)
        .child(super::marks::button(s, p))
        .child(super::book::mode_switch(s, p));
    let head = match (panel_w, title_w) {
        (Some(panel), Some(title)) => head.max_w((panel - 2.0 * 22.0 - title - 16.0).max(0.0)),
        _ => head,
    };
    let editor = TextArea::new(shown.key, &s.speak.text.edit, |s| &mut s.speak.text.edit)
        .placeholder(tf("speak.placeholder", &[("lang", &lang::name(&language(s)))]))
        .on_submit(generate)
        .on_key(stress_key);
    let editor = with_tools(editor, s, p).build(p);
    let note = super::marks::note(s).map(|n| super::marks::warning(p, "speak-marks-note", n));
    glass_panel(p)
        .padding(22.0)
        .key("text-panel")
        .grow(1.0)
        .min_w(0.0)
        .h_full()
        .gap(12.0)
        .child(row().child(text(t("speak.title")).key("text-panel-title").font(ty::TITLE).color(p.text)))
        .child(head)
        .child(editor)
        .children(note)
        .children(super::nomodel::ways(s, p, super::nomodel::Work::Speech, &language(s)))
        .children(queue::view::sent_beside(s, p, queue::Kind::Speak))
        .child(action_bar(s, p))
}

pub(super) fn item_made(s: &AppState) -> Option<u64> {
    match &s.speak.gen_ {
        Gen::Active(a) => Some(a.item),
        Gen::Idle => None,
    }
}

/// The active job's part, how many there are, and how much of the text is made.
pub(super) fn progress(s: &AppState) -> Option<(usize, usize, Option<f32>)> {
    let Gen::Active(a) = &s.speak.gen_ else { return None };
    Some(((a.chunks + 1).min(a.total), a.total, generated(a)))
}

fn action_bar(s: &AppState, p: Palette) -> El {
    let empty = s.speak.text.edit.text.trim().is_empty();
    let block = cannot_add(s);
    let is_making = s.speak.is_generating();
    let chooser::Bar { chip, send } = s.speak.chooser.bar(s, p, order(s).as_ref(), is_making);
    let send = send.map(|label| label.again(is_on_its_way(s)).text());
    let glyph = if send.is_some() { &icons::COIN } else { &icons::SPARKLE };
    let go = |label: String| {
        Button::new(label)
            .primary()
            .large()
            .icon(glyph)
            .key("generate")
            .disabled(empty || block.is_some())
            .on_press(|s| {
                queue::start_pressed(s, None);
                generate(s);
            })
            .build(p)
    };
    match (&s.speak.gen_, progress(s)) {
        (Gen::Active(a), Some((k, total, frac))) => {
            let elapsed = (s.shell.now - a.started).max(0.0) as f32;
            let of = if a.exact { format!("{total}") } else { format!("~{total}") };
            let heard = playbar::live_item(s) == Some(a.item);
            let silent = !s.settings.autoplay && !heard;
            // Its sound starts by itself: nothing else plays, and it has not played yet.
            let starts = listen::follows(s) && playbar::free(s) && s.queue.cursor != Some(a.item);
            let (label, sub) = if starts && !a.parts.is_empty() {
                (tf("speak.getting_ahead", &[("k", &k), ("total", &of)]), Some(t("speak.getting_ahead_sub")))
            } else if a.chunks == 0 {
                (
                    if total > 1 {
                        tf("speak.generating_part", &[("k", &k), ("total", &of)])
                    } else {
                        t("speak.generating")
                    },
                    starts.then(|| t("speak.first_words")),
                )
            } else if a.chunks >= total {
                (t("speak.finishing"), Some(t("speak.almost_done")))
            } else {
                (
                    tf("speak.generating_part", &[("k", &k), ("total", &of)]),
                    heard.then(|| t("speak.playing_as_arrives")),
                )
            };
            let sub = if silent { Some(t("speak.made_silently")) } else { sub };
            let info = col()
                .w_full()
                .gap(8.0)
                .child(
                    row()
                        .w_full()
                        .center_y()
                        .gap(8.0)
                        .child(text(label).font(ty::LABEL).color(p.text).grow(1.0).min_w(0.0).wrap())
                        .child(text(super::receivers::beside(s, fmt_time(elapsed))).font(ty::NUM).color(p.text_dim)),
                )
                .child(progress_bar(p, frac))
                .children(sub.map(|sub| text(sub).font(ty::CAPTION).color(p.text_faint).wrap()));
            let controls = row()
                .w_full()
                .flex_wrap()
                .justify_end()
                .gap(12.0)
                .center_y()
                .children((starts && s.playbar.now.is_none()).then(|| playbar::volume(s, p)))
                .child(el().grow(1.0))
                .child(playbar::autoplay_button(s, p))
                .children(send.is_none().then(|| {
                    Button::new(t("speak.add_to_queue"))
                        .large()
                        .key("add-to-queue")
                        .disabled(empty)
                        .on_press(generate)
                        .build(p)
                }))
                .child(
                    Button::new(t("speak.stop")).large().icon(&icons::STOP).key("stop").on_press(press_stop).build(p),
                );
            let info = match chip {
                Some(chip) => action_row(info, [chip].into_iter().chain(send.map(go))),
                None => info,
            };
            col().key("bar-active").w_full().gap(12.0).child(info).child(controls)
        }
        _ => {
            let voice_line = match shell::active_voice(s) {
                Some(v) => col()
                    .w_full()
                    .gap(2.0)
                    .child(
                        row()
                            .w_full()
                            .flex_wrap()
                            .gap(8.0)
                            .center_y()
                            .child(
                                text(tf("speak.speaking_as", &[("voice", &v.name)]))
                                    .key("speaking-as-name")
                                    .font(ty::LABEL)
                                    .color(p.text)
                                    .help(v.name.clone())
                                    .truncate(),
                            )
                            .child(badge(
                                p,
                                &if v.trained { t("voice.trained") } else { t("voice.zero_shot") },
                                if v.trained { Tone::Success } else { Tone::Accent },
                            ))
                            .child(
                                Button::new(t("speak.more_recordings"))
                                    .ghost()
                                    .small()
                                    .icon(&icons::PLUS)
                                    .key("speak-ref-media")
                                    .on_press(|s| {
                                        shell::set_screen(s, Screen::Voices);
                                        super::refmedia::pick_files(s);
                                    })
                                    .build(p),
                            ),
                    )
                    .child(hint_line(s, p, block.as_deref())),
                None => col()
                    .gap(2.0)
                    .child(text(t("speak.no_voice")).font(ty::LABEL).color(p.text))
                    .child(text(block.clone().unwrap_or_default()).font(ty::CAPTION).color(p.warn).wrap()),
            };
            let here = if queue::waits_turn(s) { t("speak.add_to_queue") } else { t("speak.generate") };
            let go = go(send.unwrap_or(here));
            let needs_voice = block.is_some()
                && shell::active_voice(s).is_none()
                && matches!(s.shell.engine, EngineStatus::Ready { .. });
            let add_voice = needs_voice.then(|| {
                let add = Button::new(t("speak.add_voice")).key("go-record");
                add.on_press(super::record::start_new_voice).build(p)
            });
            let buttons = chip.into_iter().chain(add_voice).chain([playbar::autoplay_button(s, p), go]);
            action_row(voice_line, buttons).key("bar-idle")
        }
    }
}

fn hint_line(s: &AppState, p: Palette, block: Option<&str>) -> El {
    if let Some(b) = block {
        return text(b).font(ty::CAPTION).color(p.warn).wrap();
    }
    if let Some(why) = queue::view::paused_note(s).filter(|_| s.queue.paused_why().is_some()) {
        return text(why).key("speak-queue-paused").font(ty::CAPTION).color(p.warn).wrap();
    }
    if s.shell.preparing_voice() {
        return row()
            .key("preparing")
            .gap(6.0)
            .center_y()
            .child(status_dot(p, Tone::Accent, true))
            .child(text(t("speak.preparing")).font(ty::CAPTION).color(p.text_dim));
    }
    if let Some(why) = s.speak.chooser.why_not_here(s, order) {
        return text(why).key("speak-not-here").font(ty::CAPTION).color(p.warn).wrap();
    }
    // Here, not in the head row: the head's buttons left it no room in a window of the default size.
    let meta = speech_estimate(&s.speak.text.edit.text);
    if s.speak.chooser.place() != Where::Here {
        let meta = text(meta.unwrap_or_default()).font(ty::CAPTION).color(p.text_faint).wrap();
        let dear = s.speak.chooser.warns(s, super::design::speech_seconds(&s.speak.text.edit.text));
        let dear = dear.map(|said| text(said).key("speak-dear").font(ty::CAPTION).color(p.warn).wrap());
        let again = is_on_its_way(s).then(|| t("cloud.on_its_way"));
        let no_card = s.speak.chooser.no_card(s).filter(|_| again.is_none());
        let no_card = no_card.map(|said| text(said).key("speak-no-card").font(ty::CAPTION).color(p.warn).wrap());
        let again = again.map(|said| text(said).key("speak-again").font(ty::CAPTION).color(p.warn).wrap());
        return col().w_full().gap(2.0).child(meta).children(dear).children(again).children(no_card);
    }
    let hint = match (meta, make_estimate(s)) {
        (Some(meta), Some(make)) => format!("{} · {meta} · {make}", t("speak.shortcut_hint")),
        (Some(meta), None) => format!("{} · {meta}", t("speak.shortcut_hint")),
        (None, _) => t("speak.shortcut_hint"),
    };
    text(hint).font(ty::CAPTION).color(p.text_faint).wrap()
}

/// The language the Style panel is for: the book's in Book mode, else the text's.
pub(crate) fn style_language(s: &AppState) -> String {
    if s.screen == Screen::Speak && s.book.shown { super::book::book_language(s) } else { language(s) }
}

/// The saved choice, off where HolosTTS cannot be used.
pub(crate) fn exact_stress(s: &AppState) -> bool {
    s.speak.exact_stress && license::personal_only(s, Item::Model("holos")).is_none()
}

pub(crate) fn exact_ukrainian(s: &AppState) -> bool {
    let lang = style_language(s);
    holos_reads(s, &lang, &model_for(s, &lang), s.speak.exact_stress)
}

pub(super) fn holos_reads(s: &AppState, code: &str, model: &str, exact_stress: bool) -> bool {
    usable(s, "holos") && holos_chosen(s, code, model, exact_stress)
}

/// The choice is HolosTTS, whatever the mode allows: Ukrainian with exact stress, and a model that hands it over (Auto
/// or OmniVoice).
pub(super) fn holos_chosen(s: &AppState, code: &str, model: &str, exact_stress: bool) -> bool {
    exact_stress && holos_speaks(s, code) && matches!(model, "auto" | "omnivoice")
}

/// VoxCPM2 and dots.tts have nothing to set the liveliness with; HolosTTS reads like a narrator.
fn takes_expressiveness(s: &AppState) -> bool {
    let holos = s.screen == Screen::Speak && exact_ukrainian(s);
    !holos && model_language(s).is_none_or(|l| !matches!(reads(s, &l).as_str(), "voxcpm" | "dots"))
}

/// Only these models have decoding steps; the converter for the native accent of an untrained voice has its own.
fn takes_quality(s: &AppState) -> bool {
    if s.screen == Screen::Speak && exact_ukrainian(s) {
        return false;
    }
    model_language(s).is_none_or(|l| {
        matches!(reads(s, &l).as_str(), "auto" | "omnivoice" | "voxcpm")
            || (accent_param(s, &l).is_some() && shell::active_voice(s).is_some_and(|v| !v.trained))
    })
}

pub(crate) fn style_panel(s: &AppState, p: Palette) -> El {
    let trained = shell::active_voice(s).is_some_and(|v: &VoiceInfo| v.trained);
    let speed = Slider::new("speed", t("speak.speed"), s.speak.speed, 0.8, 1.3)
        .step(0.05)
        .decimals(2)
        .unit("×")
        .ends(t("speak.speed_slower"), t("speak.speed_faster"))
        .on_change(|s, v| {
            s.speak.speed = (v * 100.0).round() / 100.0;
            s.speak.speed_dirty = true;
        })
        .build(p);
    // Book mode keeps its own, calmer expressiveness.
    let book = s.screen == Screen::Speak && s.book.shown;
    let expr = Slider::new(
        "expr",
        t("speak.expressiveness"),
        if book { s.book.expressiveness } else { s.speak.expressiveness },
        0.4,
        1.0,
    )
    .step(0.05)
    .ends(t("speak.expressiveness_steady"), t("speak.expressiveness_lively"))
    .on_change(move |s, v| {
        if book {
            s.book.expressiveness = v;
            s.book.settings_dirty = true;
        } else {
            s.speak.expressiveness = v;
        }
    })
    .build(p);
    let m = Slider::new("match", t("speak.voice_match"), s.speak.voice_match, 0.3, 1.0)
        .step(0.05)
        .ends(t("speak.voice_match_natural"), t("speak.voice_match_closest"))
        .on_change(|s, v| s.speak.voice_match = v)
        .build(p);
    // The captions and the help name OmniVoice's steps.
    let omnivoice = model_language(s).is_none_or(|l| matches!(reads(s, &l).as_str(), "auto" | "omnivoice"));
    let mut about = col().grow(1.0).min_w(0.0).gap(1.0).child(text(t("speak.quality")).font(ty::LABEL).color(p.text));
    let mut helps = Vec::new();
    if omnivoice {
        let caption = if s.speak.quality == Quality::Best {
            t("speak.quality_best_caption")
        } else {
            t("speak.quality_fast_caption")
        };
        about = about.child(text(caption).font(ty::CAPTION).color(p.text_faint).wrap());
        helps = vec![t("speak.quality_best_help"), t("speak.quality_fast_help")];
    }
    let quality =
        row().key("quality").w_full().center_y().justify_between().gap(10.0).child(about).child(segmented_help(
            p,
            "quality-pick",
            &[&t("speak.quality_best"), &t("speak.quality_fast")],
            &helps.iter().map(String::as_str).collect::<Vec<_>>(),
            usize::from(s.speak.quality == Quality::Fast),
            |s, i| s.speak.quality = if i == 1 { Quality::Fast } else { Quality::Best },
        ));
    let mut c = section_panel(p, &t("speak.style")).key("style-panel").w_full().gap(14.0);
    // Redub shares this panel but chooses its languages itself.
    if s.screen == Screen::Speak {
        c = c.child(language_row(s, p));
    }
    c = c.children(model_row(s, p));
    if s.screen == Screen::Redub
        && let Some(row) = super::redub::speech_language(s).and_then(|lang| super::normox::style_row(s, p, &lang))
    {
        c = c.child(row);
    }
    if s.screen == Screen::Speak && accent_applies(s, &style_language(s)) {
        c = c.child(accent_block(s, p, "speak-accent"));
    }
    // Voice match needs a trained voice: what does not apply is not shown.
    if !super::redub::converting(s) {
        c = c.child(speed);
        if takes_expressiveness(s) {
            c = c.child(expr);
        }
    }
    if trained {
        c = c.child(m);
    }
    if !super::redub::converting(s) && takes_quality(s) {
        c = c.child(quality);
    }
    if trained && !super::setuprun::has(s, "training") {
        c = c.child(super::setuprun::install_line(s, p, "training", &t("speak.voice_match")));
    }
    c
}

#[cfg(test)]
pub fn model(s: &AppState) -> String {
    model_for(s, &style_language(s))
}

pub(super) fn usable(s: &AppState, id: &str) -> bool {
    license::personal_only(s, Item::Model(id)).is_none()
}

/// The Model choice for text in `code`, of the place that reads it: Auto when the chosen model does not speak it, is
/// for personal use only, or is not there. One that this computer cannot run stays, and [`not_here`] says so.
pub fn model_for(s: &AppState, code: &str) -> String {
    if let Some(pick) = voicemodels::in_cloud(s, code) {
        return if pick.is_auto { "auto" } else { pick.id }.to_owned();
    }
    model_here(s, code)
}

/// [`model_for`], as if this computer reads.
fn model_here(s: &AppState, code: &str) -> String {
    let id = &s.speak.model;
    let is_kept = voicemodels::chosen(s).is_some() || voicemodels::cannot_run(s, id);
    let speaks = voicemodels::known(s, id).is_some_and(|model| model.speaks(code));
    let ok = is_kept && speaks && usable(s, id);
    if ok { s.speak.model.clone() } else { "auto".to_owned() }
}

/// The model that a request to this computer names, or one to the cloud, which is not asked for Auto.
pub(super) fn asked_model(s: &AppState, code: &str, is_cloud: bool) -> String {
    let pick = is_cloud.then(|| voicemodels::cloud_pick(s, code)).flatten();
    pick.map_or_else(|| model_here(s, code), |pick| pick.id.to_owned())
}

/// The id of the model that reads `code`: the one Auto takes, when Auto is chosen.
pub fn reads(s: &AppState, code: &str) -> String {
    read_by(s, code, &asked_model(s, code, voicemodels::in_cloud(s, code).is_some()), false)
}

pub(super) fn read_by(s: &AppState, code: &str, model: &str, exact_stress: bool) -> String {
    if holos_reads(s, code, model, exact_stress) {
        return "holos".into();
    }
    let auto = s.shell.speech_models.iter().find(|m| m.auto.iter().any(|l| l == code) && usable(s, &m.id));
    auto.filter(|_| model == "auto").map_or_else(|| model.to_owned(), |m| m.id.clone())
}

/// Whether another model than `short`, which just ran out of memory, reads the text: the engine's Auto then takes any
/// other one that speaks the language.
pub(super) fn read_without(s: &AppState, code: &str, model: &str, exact_stress: bool, short: &str) -> bool {
    let reads = read_by(s, code, model, exact_stress);
    let mut others = s.shell.speech_models.iter().filter(|m| m.id != short && usable(s, &m.id));
    reads != short || model == "auto" && reads != "holos" && others.any(|m| m.languages.iter().any(|l| l == code))
}

/// The model that reads `code` takes the accent of the reference clip with its voice.
pub fn copies_accent(s: &AppState, code: &str) -> bool {
    copies(s, &reads(s, code))
}

/// ZONOS3-Mini is not told the language: with an English voice, 20 of a Ukrainian text's 335 words were heard, with a
/// Ukrainian voice 304. English was fine with other voices (#391).
pub(super) fn voice_unclear(s: &AppState, v: &VoiceInfo, code: &str) -> bool {
    lang::base(code) != "en" && !v.has_reference_in(code) && reads(s, code) == "zonos"
}

fn copies(s: &AppState, model: &str) -> bool {
    voicemodels::known(s, model).is_none_or(voicemodels::Known::copies_accent)
}

/// How clearly `code` sounds in the model that reads it: `good`, `fair` or `weak`.
pub fn clarity<'a>(s: &'a AppState, code: &str) -> Option<&'a str> {
    if exact_stress(s) && holos_offered(s, code) && matches!(model_for(s, code).as_str(), "auto" | "omnivoice") {
        return None;
    }
    voicemodels::known(s, &reads(s, code))?.clarity(code)
}

/// `of` is the language or the model it stands beside.
pub fn clarity_badge(p: Palette, of: &str, status: &str) -> Option<El> {
    let (label, help, tone) = match status {
        "good" => (t("speak.quality_good"), t("speak.quality_good_help"), Tone::Success),
        "fair" => (t("speak.quality_fair"), t("speak.quality_fair_help"), Tone::Warning),
        "weak" => (t("speak.quality_weak"), t("speak.quality_weak_help"), Tone::Danger),
        _ => return None,
    };
    Some(badge(p, &label, tone).key(format!("clarity-{of}")).help(help))
}

/// Speak's language, or the language Redub speaks (none in Convert voice).
fn model_language(s: &AppState) -> Option<String> {
    match s.screen {
        Screen::Speak => Some(style_language(s)),
        Screen::Redub => super::redub::speech_language(s),
        _ => None,
    }
}

fn model_help(id: &str) -> String {
    match id {
        "omnivoice" => t("speak.model_omnivoice"),
        "voxcpm" => t("speak.model_voxcpm"),
        "chatterbox" => t("speak.model_chatterbox"),
        "zonos" => t("speak.model_zonos"),
        "dots" => t("speak.model_dots"),
        "qwen" => t("speak.model_qwen"),
        "zonos_small" => t("speak.model_zonos_small"),
        _ => String::new(),
    }
}

pub(super) fn model_label(s: &AppState, id: &str) -> String {
    if id == "auto" {
        return t("speak.model_auto");
    }
    if id == "holos" {
        return "HolosTTS".to_owned();
    }
    let known = voicemodels::known(s, id).map(|model| model.name().to_owned());
    known.or_else(|| Some(super::setuprun::component(id)?.label())).unwrap_or_else(|| id.to_owned())
}

fn holos_offered(s: &AppState, code: &str) -> bool {
    s.screen == Screen::Speak && holos_speaks(s, code)
}

/// HolosTTS is offered for Ukrainian when it is installed: it is picked as a model, not a checkbox.
pub(super) fn holos_speaks(s: &AppState, code: &str) -> bool {
    code == "uk" && super::setuprun::has(s, "ukrainian")
}

/// One model alone is no choice.
pub(super) fn has_model_choice(s: &AppState, holos_offered: bool) -> bool {
    s.shell.speech_models.len() > 1 || holos_offered || voicemodels::listed(s).next().is_some()
}

fn model_row(s: &AppState, p: Palette) -> Option<El> {
    let code = model_language(s)?;
    if !has_model_choice(s, holos_offered(s, &code)) {
        return None;
    }
    let chosen = if exact_ukrainian(s) { "holos".to_owned() } else { model_for(s, &code) };
    let cloud = voicemodels::in_cloud(s, &code);
    let picked = if cloud.is_some() { &s.speak.cloud_model } else { &s.speak.model };
    let has_any = cloud.is_some() || !s.shell.speech_models.is_empty();
    let is_left = picked != "auto" && chosen == "auto" && usable(s, picked) && has_any;
    let left = is_left.then(|| voicemodels::why_auto(s, picked, &code)).flatten();
    let label = match cloud.filter(|pick| pick.is_auto) {
        Some(pick) => format!("{} · {}", t("speak.model_auto"), model_label(s, pick.id)),
        None => model_label(s, &chosen),
    };
    // The chip that also names what Auto takes leaves no room beside it.
    let is_long = cloud.is_some_and(|pick| pick.is_auto);
    let caption = || text(t("speak.model_caption")).font(ty::CAPTION).color(p.text_faint).wrap();
    let head = row()
        .key("speak-model")
        .w_full()
        .center_y()
        .justify_between()
        .gap(10.0)
        .child(
            col()
                .grow(1.0)
                .gap(1.0)
                .min_w(0.0)
                .child(text(t("speak.model")).font(ty::LABEL).color(p.text))
                .children((!is_long).then(caption)),
        )
        .child(dropdown_chip(
            p,
            "speak-model-chip",
            &icons::SPARKLE,
            &label,
            tf("speak.model_chip", &[("model", &label)]),
            true,
            |s: &mut AppState| {
                s.speak.model_menu = !s.speak.model_menu;
                if s.speak.model_menu {
                    voicemodels::menu_opened(s);
                }
            },
        ));
    let mut c = col().w_full().gap(8.0).child(head).children(is_long.then(caption));
    if let Some(note) = left {
        c = c.child(text(note).font(ty::CAPTION).color(p.text_faint).wrap());
    }
    Some(c)
}

/// The items of the Model menu, for the chosen place.
fn model_ids(s: &AppState, code: &str) -> Vec<String> {
    match voicemodels::in_cloud(s, code) {
        Some(_) => cloud_models(s, code),
        None => offered_models(s, holos_offered(s, code)),
    }
}

/// Auto and the cloud's models, those that speak `code` first.
pub(super) fn cloud_models(s: &AppState, code: &str) -> Vec<String> {
    let (speaks, deaf): (Vec<_>, Vec<_>) = voicemodels::of_cloud(s).into_iter().partition(|model| model.speaks(code));
    let ids = speaks.into_iter().chain(deaf).map(|model| model.id().to_owned());
    std::iter::once("auto".to_owned()).chain(ids).collect()
}

/// The lengths that the cloud's price of this text, book or dub is for.
fn cloud_parts(s: &AppState) -> Option<Vec<u64>> {
    if s.screen == Screen::Redub {
        return super::redub::cloud_parts(s);
    }
    if s.book.shown {
        return super::book::cloud_parts(s);
    }
    let (new, model) = request(s, true)?;
    Some(Order::speak(&pack::speak(new.params, &model))?.parts().to_vec())
}

/// The price of `parts` for a row of [`cloud_models`], and why its model cannot be picked.
pub(super) fn cloud_row(s: &AppState, id: &str, code: &str, parts: Option<&[u64]>) -> (List, Option<String>) {
    let deaf = voicemodels::known(s, id).filter(|model| !model.speaks(code));
    let deaf = deaf.map(|m| tf("queue.model_language", &[("model", &m.name()), ("lang", &lang::name(code))]));
    let reads = if id == "auto" { voicemodels::cloud_auto(s, code).unwrap_or_default() } else { id };
    let price = voicemodels::kind(s).and_then(|kind| cloud::price_of(s, kind, reads, parts));
    (List::Cloud { price }, deaf)
}

/// A Model menu's items: HolosTTS first when it is offered, then Auto and the installed models; those for personal
/// use only are after them, and those that are not installed are last.
pub(super) fn offered_models(s: &AppState, holos_offered: bool) -> Vec<String> {
    let holos = holos_offered.then(|| "holos".to_owned());
    let all = holos.into_iter().chain(["auto".to_owned()]).chain(s.shell.speech_models.iter().map(|m| m.id.clone()));
    let (usable, grayed): (Vec<_>, Vec<_>) = all.partition(|id| usable(s, id));
    let (sold, unsold): (Vec<_>, Vec<_>) =
        voicemodels::listed(s).partition(|m| m.fits && voicemodels::state(s, m).is_ok());
    let ids = |models: Vec<&protocol::MissingModel>| models.into_iter().map(|m| m.id.clone()).collect::<Vec<_>>();
    [usable, ids(sold), grayed, ids(unsold)].concat()
}

pub fn model_overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.speak.model_menu {
        return None;
    }
    let code = model_language(s)?;
    let chosen = if exact_ukrainian(s) { "holos".to_owned() } else { model_for(s, &code) };
    let is_cloud = voicemodels::in_cloud(s, &code).is_some();
    let parts = is_cloud.then(|| cloud_parts(s)).flatten();
    let rows = model_ids(s, &code).into_iter().map(|id| {
        let (key, on, picked) = (format!("speak-model-{id}"), chosen == id, id.clone());
        let pick = move |s: &mut AppState| {
            s.speak.model_menu = false;
            pick_model(s, &picked);
        };
        if is_cloud {
            let (list, deaf) = cloud_row(s, &id, &code, parts.as_deref());
            return model_item(s, p, key, &id, &code, on, list, deaf.map_or(Ok(pick), Err));
        }
        let missing = || voicemodels::missing(s, &id).and_then(|_| voicemodels::heavy(s, &id));
        let pick = license::personal_only(s, Item::Model(&id)).or_else(missing).map_or(Ok(pick), Err);
        model_item(s, p, key, &id, &code, on, List::Here, pick)
    });
    Some(model_menu(
        p,
        "speak-model",
        ("speak-model-chip".into(), Side::Bottom),
        340.0,
        |s| s.speak.model_menu = false,
        rows,
    ))
}

pub fn where_overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.speak.chooser.choosing || !has_screen(s) || !shows_places(s) {
        return None;
    }
    let here = make_rate(s).and_then(|(rate, speech_s)| super::speed::time_for(&[(Some(rate), speech_s)]));
    s.speak.chooser.menu(s, p, order(s).as_ref(), here)
}

/// A menu of models at this side of the element `anchor`, over a layer that calls `close`; its parts' keys start with
/// `key`.
pub(super) fn model_menu(
    p: Palette,
    key: &str,
    (anchor, side): (String, Side),
    width: f32,
    close: impl Fn(&mut AppState) + 'static,
    rows: impl Iterator<Item = El>,
) -> El {
    let scrim = el().key(format!("{key}-scrim")).pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0)).on_press(close);
    let panel = col()
        .key(format!("{key}-menu"))
        .w(width)
        .padding(10.0)
        .radius(theme::radius::PANEL + 4.0)
        .fill(rune::oklcha(0.2, 0.03, 255.0, 0.97))
        .gradient(p.glass_top, p.glass_bottom)
        .border_gradient(1.0, p.rim_top, p.rim_bottom)
        .shadow(18.0, 50.0, p.shadow)
        .backdrop_blur(28.0)
        .min_h(0.0)
        // A press on a grayed model stays here: it would reach the scrim and close the menu.
        .on_press(|_: &mut AppState| {})
        .anchored_fit(anchor, side, Align::End, 8.0)
        .transition(rune::Transition::scale(0.98))
        .child(
            col()
                .key(format!("{key}-list"))
                .w_full()
                .shrink()
                .min_h(0.0)
                .scroll(ScrollSpec { stick_bottom: false })
                .scroll_edge_fade(12.0)
                .child(col().w_full().gap(2.0).children(rows)),
        );
    el().key(format!("{key}-layer"))
        .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
        .child(scrim)
        .child(glass_edge(p, panel))
}

/// Whose models a menu has.
#[derive(PartialEq)]
pub(super) enum List {
    Here,
    Cloud {
        price: Option<String>,
    },
    /// Of both, for an item of the queue.
    Both,
}

/// One row of a menu of models; `pick` can be why it cannot be picked.
#[allow(clippy::too_many_arguments)]
pub(super) fn model_item(
    s: &AppState,
    p: Palette,
    key: String,
    id: &str,
    code: &str,
    on: bool,
    list: List,
    pick: Result<impl Fn(&mut AppState) + 'static, String>,
) -> El {
    let why = pick.as_ref().err().cloned();
    let is_cloud = matches!(list, List::Cloud { .. });
    let help = match id {
        "auto" if is_cloud => {
            let reads = voicemodels::cloud_auto(s, code).map(|id| model_label(s, id));
            reads.into_iter().chain([t("speak.model_auto_cloud_help")]).collect::<Vec<_>>().join(": ")
        }
        "auto" => t("speak.model_auto_help"),
        "holos" => t("speak.model_holos"),
        "dots" if is_cloud => t("speak.model_dots_cloud"),
        "qwen" if is_cloud => t("speak.model_qwen_cloud"),
        _ => model_help(id),
    };
    let label = model_label(s, id);
    let model = s.shell.speech_models.iter().find(|m| m.id == id).filter(|_| why.is_none());
    let shown = voicemodels::known(s, id).filter(|_| if is_cloud { why.is_none() } else { model.is_some() });
    let clear = shown.and_then(|m| m.clarity(code)).and_then(|status| clarity_badge(p, id, status));
    // The figures are of a graphics card that the cloud does not have.
    let has_speed = !is_cloud && (model.is_some() || voicemodels::missing(s, id).is_some());
    let speed = voicemodels::speed(s, id).filter(|_| has_speed);
    let speed = speed.map(|(x, help)| badge(p, &x, Tone::Neutral).key(format!("speed-{id}")).help(help));
    let name = text(label.clone()).font(ty::LABEL).color(p.text).a11y_hidden();
    let line = |said: String, ink| text(said).font(ty::CAPTION).color(ink).wrap().a11y_hidden();
    let is_heavy = list == List::Here && voicemodels::is_special(s, id);
    let heavy = is_heavy.then(|| badge(p, &t("speak.model_heavy_badge"), Tone::Warning).key(format!("heavy-{id}")));
    let state = voicemodels::missing(s, id).filter(|_| !is_cloud).map(|model| match list {
        List::Here => Err(voicemodels::heavy(s, id).unwrap_or_default()),
        _ => voicemodels::state(s, model),
    });
    let price = match list {
        List::Cloud { price } => price.map(|price| badge(p, &price, Tone::Accent).key(format!("price-{id}"))),
        _ => None,
    };
    let said = match state {
        None if is_heavy => {
            let heavy = voicemodels::heavy(s, id).unwrap_or_default();
            vec![line(help, p.text_faint), line(why.clone().unwrap_or(heavy), p.text_dim)]
        }
        Some(Ok(state)) => vec![line(help, p.text_faint), line(why.clone().unwrap_or(state), p.text_dim)],
        Some(Err(state)) => vec![line(help, p.text_faint), line(why.clone().unwrap_or(state), p.warn)],
        None => vec![line(why.clone().unwrap_or(help), p.text_faint)],
    };
    let item = row()
        .key(key)
        .role("button")
        .label(label)
        .checked(on)
        .w_full()
        .min_h(40.0)
        .px(12.0)
        .py(6.0)
        .gap(10.0)
        .center_y()
        .radius(16.0)
        .fill(if on { p.accent.alpha(0.16) } else { Color::TRANSPARENT })
        .motion(motion::UI)
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(1.0)
                .child(
                    row()
                        .gap(6.0)
                        .center_y()
                        .child(name.opacity(if why.is_some() { license::GRAYED } else { 1.0 }))
                        .children(clear)
                        .children(heavy)
                        .children(speed)
                        .children(price),
                )
                .children(said),
        )
        .child(el().w(16.0).children(on.then(|| icon_el(&icons::CHECK, 14.0, p.accent))));
    match pick {
        Ok(pick) => item.hover(p.glass_hover).focusable(true).on_press(pick),
        Err(why) => item.aria_disabled(true).focusable(true).help(why),
    }
}

/// The languages of the chosen model, or of all that Auto has in the cloud. `None` when any goes.
pub fn model_languages(s: &AppState) -> Option<Vec<String>> {
    if model_language(s).is_some_and(|code| voicemodels::in_cloud(s, &code).is_some()) {
        let models = voicemodels::of_cloud(s);
        let chosen = models.iter().find(|model| model.id() == s.speak.cloud_model);
        let all = || models.iter().flat_map(|model| model.languages()).cloned().collect::<BTreeSet<_>>();
        return Some(chosen.map_or_else(|| all().into_iter().collect(), |model| model.languages().to_vec()));
    }
    let chosen = voicemodels::chosen(s).filter(|_| usable(s, &s.speak.model));
    chosen.map(|model| model.languages().to_vec())
}

pub(super) fn take_settings(s: &mut AppState, was: &Value) {
    take_choices(s, was);
    take_accent(s, was);
}

/// The settings that are the same for every voice.
fn take_choices(s: &mut AppState, was: &Value) {
    let number = |key: &str| was[key].as_f64().map(|n| n as f32);
    if let Some(speed) = number("speed") {
        (s.speak.speed, s.speak.speed_dirty) = (speed, true);
    }
    s.speak.voice_match = number("voice_match").unwrap_or(s.speak.voice_match);
    match was["quality"].as_str() {
        Some("fast") => s.speak.quality = Quality::Fast,
        Some("best") => s.speak.quality = Quality::Best,
        _ => {}
    }
    let model = was["model"].as_str().filter(|id| usable(s, id)).unwrap_or("auto").to_owned();
    if voicemodels::is_special(s, &model) && voicemodels::is_sold(s, &model) {
        (s.speak.in_cloud, s.speak.cloud_model, s.speak.model_dirty) = (true, model, true);
        return;
    }
    s.speak.in_cloud = false;
    // A grayed choice reads as Auto already, and comes back in Personal mode.
    if model != "auto" || usable(s, &s.speak.model) {
        (s.speak.model, s.speak.model_dirty) = (model, true);
    }
}

fn take_accent(s: &mut AppState, was: &Value) {
    // "own" is also what the engine keeps where the accent is no choice.
    let native = was["accent"] == "native-us";
    if native || accent_param(s, was["language"].as_str().unwrap_or_default()).is_some() {
        (s.speak.native_accent, s.speak.accent_dirty) = (native, true);
    }
}

fn set_exact_stress(s: &mut AppState, on: bool) {
    if s.speak.exact_stress != on && usable(s, "holos") && holos_offered(s, &style_language(s)) {
        s.speak.exact_stress = on;
        if !s.shell.scripted() {
            super::onboarding::save_setting("exact_stress", serde_json::json!(on));
        }
    }
}

/// The model and the exact stress that a menu's item stands for: HolosTTS is OmniVoice's place with exact stress on,
/// and where it is offered another model turns exact stress off.
pub(super) fn picked_model<'a>(s: &AppState, id: &'a str, holos_offered: bool, exact_stress: bool) -> (&'a str, bool) {
    let holos = id == "holos";
    let exact_stress = if holos_offered && usable(s, "holos") { holos } else { exact_stress };
    (if holos { "omnivoice" } else { id }, exact_stress)
}

fn pick_model(s: &mut AppState, id: &str) {
    if model_language(s).is_some_and(|code| voicemodels::in_cloud(s, &code).is_some()) {
        (s.speak.cloud_model, s.speak.model_dirty) = (id.to_owned(), true);
        return;
    }
    let (id, exact_stress) = picked_model(s, id, holos_offered(s, &style_language(s)), s.speak.exact_stress);
    set_exact_stress(s, exact_stress);
    s.speak.model = id.to_owned();
    s.speak.model_dirty = true;
    // A book keeps its language: a model that does not speak it gives way to Auto, as the note under Model says.
    if s.screen != Screen::Speak || s.book.shown {
        return;
    }
    let all = || lang::all(s).into_iter().map(|l| l.code).collect();
    let langs: Vec<String> = model_languages(s).unwrap_or_else(all);
    if langs.contains(&style_language(s)) {
        return;
    }
    let own = shell::active_voice(s).map(|v| v.lang().to_owned());
    let next = own
        .filter(|v| langs.contains(v))
        .or_else(|| langs.iter().find(|l| *l == "en").cloned())
        .or_else(|| langs.first().cloned());
    if let Some(next) = next {
        set_language(s, &next);
    }
}

/// How to write a stress in this language, or to correct one that HolosTTS places.
pub(super) fn stress_hint(p: Palette, language: &str, exact_stress: bool) -> Option<El> {
    let word = match language {
        "uk" => "співак+ом",
        "ru" => "м+ука",
        "be" => "з+амак",
        _ => return None,
    };
    let hint = if exact_stress { t("speak.stress_exact") } else { tf("speak.stress_hint", &[("word", &word)]) };
    Some(text(hint).font(ty::CAPTION).color(p.text_faint).wrap())
}

/// How to use the Stress action on a text in this language.
pub(super) fn stress_action_line(s: &AppState, p: Palette, language: &str) -> Option<El> {
    let line = tf("speak.stress_action", &[("keys", &stress::stress_keys(s.platform))]);
    stress::applies(language).then(|| text(line).font(ty::CAPTION).color(p.text_faint).wrap())
}

fn language_row(s: &AppState, p: Palette) -> El {
    let code = style_language(s);
    let voice = shell::active_voice(s);
    let head = row()
        .key("speak-lang")
        .w_full()
        .center_y()
        .justify_between()
        .gap(10.0)
        .child(
            col()
                .grow(1.0)
                .gap(1.0)
                .min_w(0.0)
                .child(text(t("speak.language")).font(ty::LABEL).color(p.text))
                .child(text(t("speak.language_caption")).font(ty::CAPTION).color(p.text_faint).wrap()),
        )
        .child(lang::chip(&p, "speak-lang-chip", &lang::label(&code), lang::Target::Speak, voice.is_some()));
    let mut c = col().w_full().gap(8.0).child(head);
    if let Some(found) = s
        .speak
        .text_language
        .clone()
        .filter(|f| !(s.screen == Screen::Speak && s.book.shown) && !code.starts_with(f.as_str()))
    {
        let note = tf("speak.text_language", &[("lang", &lang::name(&found)), ("picked", &lang::name(&code))]);
        c = c.child(
            col()
                .key("speak-text-lang")
                .w_full()
                .gap(8.0)
                .padding(10.0)
                .radius(super::theme::radius::CONTROL)
                .fill(p.warn.alpha(0.08))
                .border(1.0, p.warn.alpha(0.25))
                .child(text(note).font(ty::CAPTION).color(p.warn).wrap())
                .child(
                    row().child(
                        Button::new(t("speak.switch_language"))
                            .small()
                            .icon(&lang::GLOBE)
                            .key("speak-text-lang-switch")
                            .on_press(move |s| set_language(s, &found))
                            .build(p),
                    ),
                ),
        );
    }
    // Book mode has no text box: the hint is then for the book.
    let (stress_lang, exact) = if s.book.shown {
        (code.clone(), exact_ukrainian(s))
    } else {
        let shown = s.speak_box();
        (shown.language, shown.exact_stress)
    };
    c = c.children(stress_hint(p, &stress_lang, exact));
    if !s.book.shown {
        c = c.children(stress_action_line(s, p, &stress_lang));
    }
    if code == "uk" && !super::setuprun::has(s, "ukrainian") && usable(s, "holos") {
        c = c.child(super::setuprun::install_line(s, p, "ukrainian", &t("speak.exact_stress")));
    }
    // The voice is copied from its clip and the clip's words, which Whisper writes down badly in these languages.
    if let Some(clip) = voice.map(|v| if v.references.contains(&code) { code.as_str() } else { v.lang() })
        && super::setuprun::OMNIASR_LANGUAGES.contains(&clip)
        && !super::setuprun::has(s, "omniasr")
    {
        c = c.child(super::setuprun::install_line(
            s,
            p,
            "omniasr",
            &tf("components.omniasr.need", &[("language", &lang::name(clip))]),
        ));
    }
    // HolosTTS takes only the timbre from the reference clip, never its accent: a clip in another language is fine.
    if let Some(v) = voice
        .filter(|v| v.lang() != code && !exact_ukrainian(s) && (copies_accent(s, &code) || voice_unclear(s, v, &code)))
    {
        let (rec, target) = (lang::name(v.lang()), lang::name(&code));
        let has_ref = v.references.contains(&code);
        if accent_applies(s, &code) {
            // The Accent choice below says what happens and offers the English clip.
            return c;
        }
        let unclear = voice_unclear(s, v, &code);
        let hint = if unclear {
            tf("speak.voice_unclear", &[("recorded", &rec), ("lang", &target)])
        } else if has_ref && v.designed {
            tf("speak.designed_has_ref", &[("recorded", &rec), ("lang", &target)])
        } else if has_ref {
            tf("speak.recorded_in_has_ref", &[("recorded", &rec), ("lang", &target)])
        } else if v.designed {
            tf("speak.designed_no_ref", &[("recorded", &rec), ("lang", &target)])
        } else {
            tf("speak.recorded_in_no_ref", &[("recorded", &rec), ("lang", &target)])
        };
        let mut box_ = col()
            .key("speak-lang-hint")
            .w_full()
            .gap(8.0)
            .padding(10.0)
            .radius(super::theme::radius::CONTROL)
            .fill(if unclear { p.warn.alpha(0.08) } else { p.accent.alpha(0.07) })
            .border(1.0, if unclear { p.warn.alpha(0.25) } else { p.accent.alpha(0.2) })
            .child(text(hint).font(ty::CAPTION).color(if unclear { p.warn } else { p.text_dim }).wrap());
        if !has_ref && v.designed {
            if super::refclip::can_make(s, v, &code) {
                box_ = box_.child(super::refclip::make_offer(s, p, "speak-lang-make", &code));
            }
        } else if !has_ref {
            let c2 = code.clone();
            box_ = box_.child(
                row().child(
                    Button::new(tf("speak.record_reference", &[("lang", &target)]))
                        .small()
                        .icon(&icons::MIC)
                        .key("speak-lang-ref")
                        .on_press(move |s| {
                            super::refclip::start_language(s, &c2);
                            shell::set_screen(s, Screen::Voices);
                        })
                        .build(p),
                ),
            );
        }
        c = c.child(box_);
    }
    c
}

pub(crate) fn accent_summary(s: &AppState) -> String {
    if !native_possible(s) {
        return t("speak.summary_own_not_set_up");
    }
    if !s.speak.native_accent {
        return t("speak.summary_own");
    }
    match s.speak.native_voice {
        NativeVoice::Auto => t("speak.summary_native_closest"),
        NativeVoice::Male => t("speak.summary_native_male"),
        NativeVoice::Female => t("speak.summary_native_female"),
    }
}

pub(crate) fn accent_block(s: &AppState, p: Palette, key: &str) -> El {
    let voice = shell::active_voice(s);
    let trained = voice.is_some_and(|v| v.trained);
    let possible = native_possible(s);
    let rec = voice.map(|v| lang::name(v.reference_lang())).unwrap_or_default();
    let detected = voice.is_some_and(|v| v.reference_language.is_some());
    let native = possible && s.speak.native_accent;
    let pick = segmented_fill(
        p,
        &format!("{key}-pick"),
        &[&t("speak.accent_native"), &t("speak.accent_own")],
        &[
            &if trained && !s.shell.zero_shot_vc {
                t("speak.accent_native_help_trained")
            } else if possible {
                t("speak.accent_native_help_zero_shot")
            } else {
                t("speak.accent_native_help_missing")
            },
            &t("speak.accent_own_help"),
        ],
        usize::from(!native),
        possible,
        |s, i| {
            s.speak.native_accent = i == 0;
            s.speak.accent_dirty = true;
        },
    );
    let caption = if native && trained && !s.shell.zero_shot_vc {
        t("speak.accent_caption_trained")
    } else if native {
        t("speak.accent_caption_zero_shot")
    } else if detected {
        tf("speak.accent_caption_clip", &[("lang", &rec)])
    } else {
        tf("speak.accent_caption_recordings", &[("lang", &rec)])
    };
    let mut c = col()
        .key(key.to_owned())
        .w_full()
        .gap(8.0)
        .child(text(t("speak.accent")).font(ty::LABEL).color(p.text))
        .child(pick)
        .child(text(caption).font(ty::CAPTION).color(p.text_faint).wrap());
    if !native {
        let hint = if possible { t("speak.accent_hint") } else { t("speak.accent_hint_missing") };
        c = c.child(
            col()
                .key(format!("{key}-hint"))
                .w_full()
                .gap(8.0)
                .padding(10.0)
                .radius(theme::radius::CONTROL)
                .fill(p.warn.alpha(0.08))
                .border(1.0, p.warn.alpha(0.25))
                .child(text(hint).font(ty::CAPTION).color(if possible { p.text_dim } else { p.warn }).wrap())
                .child(
                    row().gap(8.0).child(
                        Button::new(t("speak.add_english_clip"))
                            .small()
                            .icon(&icons::MIC)
                            .key(format!("{key}-add-en"))
                            .on_press(|s| add_reference(s, "en"))
                            .build(p),
                    ),
                )
                .children(
                    (!s.shell.zero_shot_vc)
                        .then(|| super::setuprun::install_line(s, p, "native_accent", &t("speak.native_accent"))),
                ),
        );
    }
    // A book's voices each get the native speaker closest to their own pitch.
    if native && !(s.screen == Screen::Speak && s.book.shown) {
        let v = s.speak.native_voice;
        let sel = match v {
            NativeVoice::Auto => 0,
            NativeVoice::Male => 1,
            NativeVoice::Female => 2,
        };
        let pick = segmented_fill(
            p,
            &format!("{key}-speaker-pick"),
            &[&t("speak.speaker_auto"), &t("speak.speaker_male"), &t("speak.speaker_female")],
            &[&t("speak.speaker_auto_help"), &t("speak.speaker_male_help"), &t("speak.speaker_female_help")],
            sel,
            true,
            |s, i| {
                s.speak.native_voice = [NativeVoice::Auto, NativeVoice::Male, NativeVoice::Female][i.min(2)];
                s.speak.accent_dirty = true;
            },
        );
        c = c.child(
            row()
                .key(format!("{key}-speaker"))
                .w_full()
                .center_y()
                .gap(10.0)
                .child(text(t("speak.speaker")).font(ty::LABEL).color(p.text))
                .child(el().grow(1.0).min_w(0.0).child(pick)),
        );
    }
    c
}

pub(crate) fn results_head(
    s: &AppState,
    p: Palette,
    kind: trash::Kind,
    count: usize,
    more: bool,
    chip_key: &str,
) -> El {
    row()
        .key(format!("{chip_key}-head"))
        .pin(None, Some(16.5), Some(22.0), None)
        .gap(8.0)
        .center_y()
        .children((count > 0).then(|| badge(p, &format!("{count}{}", if more { "+" } else { "" }), Tone::Neutral)))
        .child(super::history::refresh_button(s, p, kind))
        .child(super::formats::output_chip(s, p, chip_key))
}

fn results_panel(s: &AppState, p: Palette, own_scroll: bool) -> El {
    let more = super::history::has_older(s, trash::Kind::Speak);
    let head = results_head(s, p, trash::Kind::Speak, s.speak.takes.len(), more, "speak-outfmt");
    let sent = queue::view::sent_card(s, p, queue::Kind::Speak);
    let body = if s.speak.takes.is_empty() && sent.is_none() {
        col().key("takes-empty").w_full().grow(1.0).justify_center().child(empty_state(
            p,
            &icons::WAVE,
            &t("speak.results_empty"),
            &t("speak.results_empty_sub"),
        ))
    } else {
        let list = col()
            .w_full()
            .gap(8.0)
            .children(sent)
            .children(s.speak.takes.iter().map(|t| take_row(s, p, t)))
            .children(more.then(|| super::history::older_button(s, p, trash::Kind::Speak)));
        if own_scroll {
            col()
                .key("takes")
                .w_full()
                .grow(1.0)
                .min_h(0.0)
                .scroll(ScrollSpec { stick_bottom: false })
                .scroll_anchor()
                .scroll_edge_fade(14.0)
                .child(list)
        } else {
            col().key("takes").w_full().child(list)
        }
    };
    section_panel(p, &t("speak.results"))
        .key("results-panel")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .gap(10.0)
        .child(head)
        .child(body)
}

/// Line breaks would make the truncated label as tall as the paragraph.
pub(super) fn one_line(text: &str) -> String {
    let flat = text.split_whitespace().collect::<Vec<_>>().join(" ");
    match flat.char_indices().nth(140) {
        Some((i, _)) => format!("{}…", &flat[..i]),
        None => flat,
    }
}

fn take_row(s: &AppState, p: Palette, take: &Take) -> El {
    let id = take.id;
    let on = playbar::playing(s, &take.play);
    let label = if on { t("speak.pause") } else { t("speak.play") };
    let play = play_button(p, format!("play{id}"), label, on, move |s| toggle_take(s, id));
    let path = take.path.clone();
    let path2 = take.path.clone();
    let reveal = icon_button(p, &format!("reveal{id}"), &icons::FOLDER, &t("speak.show_in_folder"), move |s| {
        if let Err(e) = reveal_file(&path) {
            shell::toast(s, Tone::Danger, e);
        }
    });
    let open = icon_button(p, &format!("open{id}"), &icons::OPEN, &t("speak.open_take"), move |s| {
        if let Err(e) = open_file(&path2) {
            shell::toast(s, Tone::Danger, e);
        }
    });
    let length = fmt_time(take.duration_s);
    let meta = match (take.made_again, take.elapsed_s) {
        (Some(made), _) => tn("parts.made_again", made.of.into(), &[("length", &length), ("k", &made.parts)]),
        (None, Some(e)) => tf("speak.take_meta", &[("length", &length), ("secs", &format!("{e:.1}"))]),
        (None, None) => length,
    };
    let menu = super::formats::Menu {
        anchor: format!("export-take{id}"),
        src: take.path.clone(),
        audio: take.play.clone(),
        duration_s: take.duration_s,
        ..Default::default()
    };
    let why = license::personal_only(s, Item::Result { personal: take.personal });
    let export = super::formats::export_button(p, menu, true, why.clone());
    let card = glass_card(p);
    let card = if s.parts.shows(take) { card.border(1.0, p.accent.alpha(0.55)) } else { card };
    card.key(format!("take{id}"))
        .w_full()
        .padding(10.0)
        .gap(10.0)
        .child(
            row().w_full().gap(10.0).center_y().child(play).child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(1.0)
                    .child(
                        text(one_line(&take.text))
                            .key("take-name")
                            .font(ty::LABEL)
                            .color(p.text)
                            .opacity(if why.is_some() { license::GRAYED } else { 1.0 })
                            .truncate(),
                    )
                    .child(
                        row()
                            .w_full()
                            .flex_wrap()
                            .gap(8.0)
                            .center_y()
                            .child(text(meta).font(ty::CAPTION).color(p.text_faint).wrap().shrink())
                            .children(why.map(|why| license::personal_note(p, format!("take-personal{id}"), why))),
                    ),
            ),
        )
        .child(if trash::confirming(s, trash::Kind::Speak, id) {
            trash::confirm_row(s, p, trash::Kind::Speak, id, &take.path, &take.play)
        } else {
            row().w_full().gap(8.0).center_y().child(export).child(reveal).child(open).child(trash::button(
                p,
                trash::Kind::Speak,
                id,
            ))
        })
        .child(super::parts::card_row(s, p, take))
}

const SAMPLE: &str = "Welcome back. In a few seconds this paragraph will be read in my own voice, one sentence after another, \
starting to play before the last sentence has even been generated.";

pub(super) fn demo_voice(s: &mut AppState, trained: bool) {
    s.screen = Screen::Speak;
    s.shell.voices = vec![
        VoiceInfo {
            id: "me".into(),
            name: "My voice".into(),
            preset: Some("standard".into()),
            dataset_minutes: 6.4,
            parts: 5,
            trained,
            trained_epochs: if trained { 300 } else { 0 },
            ..Default::default()
        },
        VoiceInfo {
            id: "pro".into(),
            name: "Studio take".into(),
            preset: Some("pro".into()),
            dataset_minutes: 15.0,
            parts: 12,
            trained: true,
            trained_epochs: 300,
            ..Default::default()
        },
    ];
    s.shell.active_voice = Some("me".into());
    s.shell.set_engine(EngineStatus::Ready {
        device: Some("NVIDIA GeForce RTX 4070".into()),
        tts: Some("ready".into()),
        rvc: Some("ready".into()),
    });
}

fn demo_takes(s: &mut AppState) {
    let mk = |id, text: &str, d, e| Take {
        id,
        text: text.into(),
        voice: "My voice".into(),
        path: format!("/tmp/out{id}.wav").into(),
        play: format!("/tmp/out{id}.wav").into(),
        duration_s: d,
        elapsed_s: Some(e),
        created: 0.0,
        personal: true,
        sha256: Some(format!("{id}")),
        parts: Some("ok".into()),
        takes: 0,
        made_again: None,
    };
    s.speak.takes = vec![
        mk(
            3,
            "Welcome back. In a few seconds this paragraph will be read in my own voice.\n\nA second paragraph follows after an empty line, and a third one after it.\n\nThat is all.",
            14.2,
            9.1,
        ),
        mk(2, "The quick brown fox jumps over the lazy dog.", 3.8, 2.6),
        mk(1, "Hello, this is a test of my cloned voice.", 3.1, 2.2),
    ];
}

pub fn scene_idle(s: &mut AppState) {
    demo_voice(s, true);
}

pub fn scene_idle_long_name(s: &mut AppState) {
    scene_typed(s);
    s.shell.voices[0].name = "The narrator of the long winter evenings by the fire".into();
}

pub fn scene_typed(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE);
}

pub fn scene_idle_queue(s: &mut AppState) {
    scene_typed(s);
    s.queue.set_paused(true);
    queue::view::demo_waiting(s);
}

pub fn scene_paused_memory(s: &mut AppState) {
    queue::view::scene_paused_memory(s);
    scene_typed(s);
}

pub fn scene_opened_item(s: &mut AppState) {
    scene_idle_queue(s);
    let item = s.queue.items[1].clone();
    load_item(s, &item);
}

const SAMPLE_UK: &str = "Привіт! За хвилину цей абзац прозвучить моїм власним голосом, речення за реченням, і почне грати ще до того, як буде готове останнє.";

pub fn scene_language_uk(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE_UK);
    s.speak.languages.insert("me".into(), "uk".into());
}

pub fn scene_text_language(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE_UK);
    s.speak.text_language = Some("uk".into());
}

fn demo_status(id: &str, lang: &str) -> &'static str {
    match (id, lang) {
        ("voxcpm", "he") => "fair",
        (_, "he") => "weak",
        _ => "good",
    }
}

/// The speech marks that a model uses, HolosTTS too.
pub(super) fn demo_marks(id: &str) -> Option<&'static [&'static str]> {
    Some(match id {
        "omnivoice" => &["laugh", "sigh", "oh", "ah", "hmm", "slow", "fast"],
        "voxcpm" | "zonos" => &["whisper", "shout", "sad", "happy", "angry", "slow", "fast"],
        "chatterbox" | "dots" | "qwen" | "holos" => &["slow", "fast"],
        _ => return None,
    })
}

pub(crate) fn demo_models(s: &mut AppState) {
    use crate::engine::protocol::SpeechModel;
    let model = |id: &str, name: &str, langs: &[&str]| SpeechModel {
        id: id.into(),
        name: name.into(),
        languages: langs.iter().map(|c| (*c).to_owned()).collect(),
        auto: if id == "omnivoice" { langs.iter().map(|c| (*c).to_owned()).collect() } else { Vec::new() },
        quality: langs.iter().map(|c| ((*c).to_owned(), demo_status(id, c).to_owned())).collect(),
        speed: match id {
            "omnivoice" => 7.8,
            "voxcpm" => 1.1,
            "chatterbox" => 2.8,
            "zonos" => 13.7,
            "qwen" => 3.6,
            _ => 5.0,
        },
        design: matches!(id, "omnivoice" | "voxcpm" | "qwen"),
        design_languages: match id {
            "omnivoice" | "voxcpm" | "qwen" => langs.iter().map(|c| (*c).to_owned()).collect(),
            _ => Vec::new(),
        },
        design_with: Default::default(),
        design_quality: Default::default(),
        marks: demo_marks(id).unwrap_or_default().iter().map(|m| (*m).to_owned()).collect(),
    };
    s.shell.speech_models = vec![
        model("omnivoice", "OmniVoice", &["en", "uk", "de", "pl", "he"]),
        model("voxcpm", "VoxCPM2", &["en", "de", "pl", "he"]),
        model("chatterbox", "Chatterbox", &["en", "de", "pl", "he"]),
        model("zonos", "ZONOS3-Mini", &["en", "uk", "de", "pl", "he"]),
        model("dots", "dots.tts", &["en", "uk", "de", "pl", "he"]),
        model("qwen", "Qwen3-TTS", &["en", "de"]),
    ];
}

pub fn scene_models(s: &mut AppState) {
    demo_voice(s, true);
    demo_models(s);
    s.speak.text.edit = TextEdit::new(SAMPLE);
    s.speak.model = "voxcpm".into();
}

pub fn scene_model_menu(s: &mut AppState) {
    scene_models(s);
    s.speak.model_menu = true;
}

fn pick_place(s: &mut AppState, place: Where) {
    let order = order(s);
    chooser::pick(s, chooser, order.as_ref(), place);
}

/// The menu on a text that the cloud does not take.
pub(super) fn scene_where_lacks(s: &mut AppState, change: fn(&mut AppState)) {
    scene_where_menu(s);
    change(s);
    follow_place(s);
    s.speak.chooser.choosing = true;
}

pub(super) fn scene_where_menu(s: &mut AppState) {
    scene_models(s);
    (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos".into());
    s.speak.text.edit = TextEdit::new(format!("{}\n", format!("{SAMPLE} ").repeat(2_000 / SAMPLE.len() + 1)).repeat(6));
    cloud::demo(s);
    if let Some(prices) = &mut s.cloud.prices {
        prices.rows[0].per_million = vec![200_000, 400_000, 800_000];
        prices.rows[0].secs_per_unit = 0.06;
    }
    pick_place(s, Where::Cloud { tier: 1 });
    s.speak.chooser.choosing = true;
}

pub(super) fn scene_where_sold(s: &mut AppState) {
    scene_where_menu(s);
    cloud::demo_sold(s);
}

fn choose_small(s: &mut AppState) {
    scene_models(s);
    voicemodels::demo_missing(s);
    s.speak.model = "zonos_small".into();
    (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos_small".into());
}

/// Where to make a text of about this many characters with a model that only the cloud can run.
pub(super) fn scene_where_small(s: &mut AppState, chars: usize) {
    choose_small(s);
    s.speak.text.edit = TextEdit::new(format!("{SAMPLE}\n").repeat(chars / SAMPLE.len()));
    cloud::demo(s);
    s.speak.chooser.choosing = true;
}

pub(super) fn scene_small_menu(s: &mut AppState, change: fn(&mut AppState)) {
    scene_model_menu(s);
    s.shell.speech_models.retain(|m| matches!(m.id.as_str(), "omnivoice" | "voxcpm"));
    voicemodels::demo_missing(s);
    cloud::demo(s);
    change(s);
}

/// The cloud is closed, and the chosen model is not installed.
pub(super) fn scene_small_chosen(s: &mut AppState) {
    choose_small(s);
    s.speak.text.edit = TextEdit::new(SAMPLE);
}

/// The text was sent to the cloud while it had no free graphics card.
pub(super) fn scene_sent(s: &mut AppState, phase: queue::Phase) {
    scene_where_menu(s);
    s.speak.text.edit = TextEdit::new(format!("{SAMPLE} ").repeat(2_000 / SAMPLE.len() + 1));
    cloud::demo(s);
    cloud::demo_supply(s, Some(mimvox_license::cloud::Supply { workers: 0, usual_s: None }));
    pick_place(s, Where::Cloud { tier: 0 });
    s.speak.chooser.choosing = false;
    if let Ok((new, _)) = cloud_job(s) {
        let id = queue::view::demo_in_cloud(s, new, phase, |away| (away.credits, away.about_s) = (42, Some(70.0)));
        cloud::demo_no_card(s, id, None);
    }
}

pub(super) fn scene_sent_failed(s: &mut AppState) {
    scene_sent(s, queue::Phase::Starting);
    let id = s.queue.items.last().map_or(0, |item| item.id);
    s.queue.away_mut(id, |away| away.returned = away.credits);
    s.queue.failed(id, t("cloud.failed_no_card"));
}

/// This computer makes an item while the cloud is chosen for the text.
pub(super) fn scene_where_busy(s: &mut AppState) {
    scene_buffering(s);
    let _ = action_bar(s, Palette::new());
    let making = std::mem::take(&mut s.speak.gen_);
    scene_where_menu(s);
    s.speak.chooser.choosing = false;
    s.speak.gen_ = making;
}

const SAMPLE_MARKS: &str = "Well [laugh] that went better than I thought. [whisper] Don't tell anyone yet. \
[slow] We start on Monday.";

pub fn scene_marks(s: &mut AppState) {
    scene_models(s);
    s.speak.model = "chatterbox".into();
    s.speak.text.edit = TextEdit::new(SAMPLE_MARKS);
}

pub fn scene_normox(s: &mut AppState) {
    scene_typed(s);
    super::normox::demo(s);
}

pub fn scene_normox_downloading(s: &mut AppState) {
    scene_typed(s);
    super::normox::demo_fetch(s, 40, true);
}

pub fn scene_normox_updating(s: &mut AppState) {
    scene_typed(s);
    super::normox::demo_fetch(s, 65, false);
}

pub fn scene_normox_menu(s: &mut AppState) {
    scene_normox(s);
    super::normox::open(s, "1", Some([212.0, 139.0, 115.0, 22.0]));
}

pub fn scene_normox_selected(s: &mut AppState) {
    scene_typed(s);
    super::normox::demo_selected(s);
}

pub fn scene_marks_menu(s: &mut AppState) {
    scene_marks(s);
    s.speak.model = "omnivoice".into();
    s.speak.text.marks_menu = true;
}

pub fn scene_marks_menu_voxcpm(s: &mut AppState) {
    scene_marks_menu(s);
    s.speak.model = "voxcpm".into();
}

pub fn scene_marks_menu_chatterbox(s: &mut AppState) {
    scene_marks_menu(s);
    s.speak.model = "chatterbox".into();
}

pub fn scene_guide(s: &mut AppState) {
    scene_marks(s);
    s.speak.text.guide = true;
}

pub fn scene_guide_uk(s: &mut AppState) {
    scene_language_uk(s);
    s.speak.text.guide = true;
}

pub fn scene_model_unsupported(s: &mut AppState) {
    scene_language_uk(s);
    demo_models(s);
    s.speak.model = "chatterbox".into();
}

pub fn scene_language_uk_no_extension(s: &mut AppState) {
    scene_language_uk(s);
    s.shell.components = Some(
        ["speech", "omnivoice", "training", "translation", "native_accent", "music_removal"].map(String::from).to_vec(),
    );
}

pub fn scene_language_designed(s: &mut AppState) {
    demo_voice(s, false);
    s.shell.voices[0].designed = true;
    s.shell.clip_languages = vec!["ru".into(), "uk".into()];
    s.speak.languages.insert("me".into(), "ru".into());
}

pub fn scene_language_designed_making(s: &mut AppState) {
    scene_language_designed(s);
    s.voices.refclip.making = Some(super::refclip::Making::scene("me", "ru"));
}

pub fn scene_language_designed_no_dots(s: &mut AppState) {
    scene_language_designed(s);
    s.shell.components = Some(["speech", "omnivoice", "qwen"].map(String::from).to_vec());
}

pub fn scene_language_designed_made(s: &mut AppState) {
    scene_language_designed(s);
    s.shell.voices[0].references = vec!["ru".into()];
}

fn demo_voice_uk(s: &mut AppState, trained: bool) {
    demo_voice(s, trained);
    for v in &mut s.shell.voices {
        v.language = "uk".into();
    }
    s.speak.languages.insert("me".into(), "en".into());
    s.speak.text.edit = TextEdit::new(SAMPLE);
}

pub fn scene_history(s: &mut AppState) {
    demo_voice(s, true);
    let id = s.speak.new_take_id();
    s.speak.takes.push(Take {
        id,
        text: "Good morning! This one was made just now, after the restart.".into(),
        voice: "My voice".into(),
        path: "/data/outputs/20261113_150102.mp3".into(),
        play: "/data/tmp/play/20261113_150102.wav".into(),
        duration_s: 4.2,
        elapsed_s: Some(3.1),
        created: 1_794_582_062.0,
        personal: true,
        sha256: Some("made-now".into()),
        parts: Some("ok".into()),
        takes: 0,
        made_again: None,
    });
    let page = json!({ "more": true, "results": [
        { "id": "20261113_141500", "kind": "speak", "legacy": false, "name": "20261113_141500.mp3", "created": 1_794_578_900.5,
          "path": "/data/outputs/20261113_141500.mp3", "path_play": null, "video_path": null, "duration_s": 14.2, "elapsed_s": 9.1,
          "format": "mp3", "voice_id": "me", "voice_name": "My voice", "language": "en", "accent": "own", "parts": "old_record",
          "text": "Welcome back. In a few seconds this paragraph will be read in my own voice.\n\nA second paragraph follows." },
        { "id": "20261113_101010", "kind": "speak", "legacy": false, "name": "20261113_101010.wav", "created": 1_794_564_610.0,
          "path": "/data/outputs/20261113_101010.wav", "path_play": "/data/outputs/20261113_101010.wav", "video_path": null,
          "duration_s": 3.8, "elapsed_s": 2.6, "format": "wav", "voice_id": "me", "voice_name": "My voice", "language": "uk",
          "sha256": "b2", "parts": "ok", "text": "Привіт! Це перевірка мого голосу." },
        { "id": "20261112_193613", "kind": "speak", "legacy": true, "name": "20261112_193613.mp3", "created": 1_794_512_173.0,
          "path": "/data/outputs/20261112_193613.mp3", "path_play": null, "video_path": null, "duration_s": 81.37, "elapsed_s": null,
          "format": "mp3", "parts": "no_record" },
        { "id": "20261112_182807", "kind": "speak", "legacy": true, "name": "20261112_182807.mp3", "created": 1_794_508_087.0,
          "path": "/data/outputs/20261112_182807.mp3", "path_play": null, "video_path": null, "duration_s": 81.41, "elapsed_s": null,
          "format": "mp3", "parts": "no_record" }
    ]});
    let page: protocol::OutputsPage = serde_json::from_value(page).expect("scene page");
    super::history::scene_page(s, trash::Kind::Speak, page.results, page.more);
}

pub fn scene_accent_native(s: &mut AppState) {
    demo_voice_uk(s, true);
    demo_takes(s);
}

pub fn scene_accent_own(s: &mut AppState) {
    demo_voice_uk(s, true);
    s.speak.native_accent = false;
}

pub fn scene_accent_untrained(s: &mut AppState) {
    demo_voice_uk(s, false);
}

pub fn scene_accent_zero_shot(s: &mut AppState) {
    demo_voice_uk(s, false);
    s.shell.zero_shot_vc = true;
    demo_takes(s);
}

pub fn scene_accent_foreign_ref(s: &mut AppState) {
    demo_voice(s, false);
    s.shell.voices[0].reference_language = Some("uk".into());
    s.shell.voices[0].references = vec!["uk".into()];
    s.speak.text.edit = TextEdit::new(SAMPLE);
}

pub fn scene_accent_foreign_ref_zero_shot(s: &mut AppState) {
    scene_accent_foreign_ref(s);
    s.shell.zero_shot_vc = true;
}

pub fn scene_accent_foreign_ref_trained(s: &mut AppState) {
    scene_accent_foreign_ref(s);
    s.shell.voices[0].trained = true;
    s.shell.voices[0].trained_epochs = 300;
}

pub fn scene_language_picker(s: &mut AppState) {
    scene_language_uk(s);
    s.langpick.open = Some((lang::Target::Speak, "speak-lang-chip".into()));
}

pub fn scene_generating(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE);
    demo_takes(s);
    s.speak.takes.truncate(2);
    let mut a = Active::new(1, -6.6, SAMPLE.into(), "My voice".into());
    a.job = Some("job1".into());
    (a.chunks, a.total, a.exact, a.audio_s) = (1, 3, true, 9.0);
    a.seg_chars = vec![80, 70, 60];
    let loaded = generated(&a);
    s.speak.gen_ = Gen::Active(a);
    super::playbar::scene_live(s, &one_line(SAMPLE), 3.4, 9.0, loaded);
}

pub(super) fn demo_part(s: &mut AppState, item: u64, k: usize, total: usize) {
    let mut a = Active::new(1, -96.0, SAMPLE.into(), "Sage".into());
    a.job = Some("job1".into());
    (a.item, a.chunks, a.total, a.exact) = (item, k - 1, total, true);
    a.parts = vec!["/tmp/c0.wav".into(); k - 1];
    s.speak.gen_ = Gen::Active(a);
}

pub fn scene_generating_silent(s: &mut AppState) {
    scene_buffering(s);
    s.settings.autoplay = false;
}

pub fn scene_buffering(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE);
    demo_takes(s);
    s.speak.takes.truncate(2);
    let mut a = Active::new(1, -4.2, SAMPLE.into(), "My voice".into());
    a.job = Some("job1".into());
    (a.chunks, a.total, a.exact, a.audio_s, a.rtf) = (1, 4, true, 8.0, 1.2);
    a.seg_chars = vec![90, 80, 85, 70];
    a.parts = vec!["/tmp/c0.wav".into()];
    s.speak.gen_ = Gen::Active(a);
}

pub fn scene_preparing(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE);
    s.shell.preparing = Some("me".into());
}

pub fn scene_preparing_volume(s: &mut AppState) {
    scene_preparing(s);
    s.speak.gen_ = Gen::Active(Active::new(1, -1.0, SAMPLE.into(), "My voice".into()));
}

pub fn scene_done(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new(SAMPLE);
    demo_takes(s);
}

pub fn scene_trash_confirm(s: &mut AppState) {
    scene_done(s);
    trash::scene_confirm(s, trash::Kind::Speak, 2);
    let take = &s.speak.takes[0];
    let (path, title) = (take.play.to_string_lossy().into_owned(), one_line(&take.text));
    playbar::scene_now(
        s,
        &path,
        title,
        Said::key("speak.playbar_result"),
        playbar::Source::Speak,
        playbar::Status::Playing,
        4.0,
        14.2,
    );
}

pub fn scene_toast_long(s: &mut AppState) {
    scene_done(s);
    shell::toast(
        s,
        Tone::Warning,
        "The reference clip is Ukrainian speech, so the English carries that accent. Add an English clip under Other languages in Voices, or choose Native (American) in Accent.",
    );
}

pub fn scene_export_menu(s: &mut AppState) {
    demo_voice(s, true);
    s.formats.scene_ready();
    s.speak.text.edit = TextEdit::new(SAMPLE);
    demo_takes(s);
    s.formats.menu = Some(super::formats::Menu {
        anchor: "export-take3".into(),
        src: "/tmp/out3.wav".into(),
        audio: "/tmp/out3.wav".into(),
        duration_s: 14.2,
        ..Default::default()
    });
    s.formats.format = "opus".into();
}

pub fn scene_export_video(s: &mut AppState) {
    scene_export_menu(s);
    super::formats::scene_video(s);
}

pub fn scene_output_menu(s: &mut AppState) {
    demo_voice(s, true);
    s.formats.scene_ready();
    s.speak.text.edit = TextEdit::new(SAMPLE);
    demo_takes(s);
    s.formats.output = "mp3".into();
    s.formats.output_menu = Some("speak-outfmt".into());
}

pub fn scene_no_voice(s: &mut AppState) {
    s.screen = Screen::Speak;
    s.shell.set_engine(EngineStatus::Ready { device: None, tts: Some("ready".into()), rvc: Some("ready".into()) });
}

pub fn scene_engine_starting(s: &mut AppState) {
    s.screen = Screen::Speak;
    s.speak.text.edit = TextEdit::new("Hello there.");
    s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
}

pub fn scene_engine_stopped(s: &mut AppState) {
    s.screen = Screen::Speak;
    s.speak.text.edit = TextEdit::new("Hello there.");
    s.shell.set_engine(EngineStatus::Stopped { code: Some(1), detail: Said::default() });
}

pub fn scene_error(s: &mut AppState) {
    scene_typed(s);
    let e =
        EngineError::new("bad_request", "No installed voice model speaks Polish. Install one in Settings > Modules.")
            .with_detail("no voice model speaks 'pl' (available: en, uk)");
    let text = friendly_error(&e);
    shell::toast(s, Tone::Danger, text);
}

pub fn models_missing() -> EngineStatus {
    EngineStatus::Ready {
        device: Some("NVIDIA GeForce RTX 4070".into()),
        tts: Some("missing".into()),
        rvc: Some("ready".into()),
    }
}

pub fn scene_engine_models_missing(s: &mut AppState) {
    demo_voice(s, true);
    s.speak.text.edit = TextEdit::new("Hello there.");
    s.shell.set_engine(models_missing());
}

pub fn scene_engine_model_failed(s: &mut AppState) {
    scene_engine_models_missing(s);
    s.shell.components = Some(["omnivoice", "training"].map(str::to_owned).to_vec());
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "speech",
        ask: |s| s.speak.gen_ = Gen::Active(Active::new(7, 0.0, "Hello.".into(), "a".into())),
        asks: |s| s.speak.is_generating(),
        waits: Some("modules.busy_speech"),
    },
    shell::Asked {
        what: "the language of the text",
        ask: |s| s.speak.lang_req = Some(7),
        asks: |s| s.speak.lang_req.is_some(),
        waits: None,
    },
];

#[cfg(test)]
mod autoplay_tests {
    use super::*;
    use crate::ui::settings;

    pub(super) fn chunk(name: &str) -> TtsChunk {
        TtsChunk { index: 0, path: name.into(), duration_s: 2.0, segments: 1, ready_s: 1.0, rtf: 0.5 }
    }

    /// A queue whose one item is being made in `segments` parts.
    pub(super) fn one_item(segments: usize) -> (AppState, Active) {
        let mut s = AppState::default();
        s.playbar.opened = Some(Vec::new());
        let id = s.queue.add(
            queue::New {
                kind: queue::Kind::Speak,
                text: "Hello.".into(),
                voice_id: String::new(),
                voice: String::new(),
                lang: String::new(),
                preset: String::new(),
                params: json!({}),
                accent: None,
                away: None,
            },
            0.0,
        );
        s.queue.started(id);
        let mut a = Active::new(1, 0.0, "Hello.".into(), "a".into());
        (a.item, a.job, a.total, a.exact) = (id, Some("job1".into()), segments, true);
        (s, a)
    }

    pub(super) fn active(s: &AppState) -> Active {
        let Gen::Active(a) = &s.speak.gen_ else { panic!() };
        a.clone()
    }

    #[test]
    fn autoplay_off_keeps_the_chunks_and_opens_no_player() {
        let (mut s, a) = one_item(1);
        s.settings.autoplay = false;
        on_chunk(&mut s, a, chunk("c0.wav"));
        assert_eq!(active(&s).parts.len(), 1);
        assert!(s.playbar.now.is_none() && s.shell.toasts.is_empty());
    }

    #[test]
    fn autoplay_on_plays_the_chunks() {
        let (mut s, a) = one_item(1);
        on_chunk(&mut s, a, chunk("c0.wav"));
        assert_eq!(playbar::live_item(&s), Some(active(&s).item));
    }

    #[test]
    fn a_player_that_cannot_play_is_said_once() {
        let (mut s, a) = one_item(2);
        s.playbar.opened = None;
        on_chunk(&mut s, a, TtsChunk { segments: 2, ..chunk("c0.wav") });
        let a = active(&s);
        on_chunk(&mut s, a, TtsChunk { index: 1, segments: 2, ..chunk("c1.wav") });
        assert_eq!((s.shell.toasts.len(), s.playbar.now.is_none()), (1, true));
    }

    #[test]
    fn a_job_that_ends_with_autoplay_off_adds_the_take_and_opens_no_player() {
        let (mut s, mut a) = one_item(1);
        s.settings.autoplay = false;
        a.parts = vec!["c0.wav".into()];
        s.speak.gen_ = Gen::Active(a);
        let data = json!({ "path": "done.wav", "duration_s": 2.0, "elapsed_s": 1.0 });
        let done = protocol::Event { event: "tts.done".into(), job: Some("job1".into()), data };
        on_engine(&mut s, &EngineMsg::Event(done));
        assert!(matches!(s.speak.gen_, Gen::Idle));
        assert_eq!(s.speak.takes.len(), 1);
        assert_eq!(s.speak.takes[0].path, PathBuf::from("done.wav"));
        assert!(s.playbar.now.is_none() && s.shell.toasts.is_empty());
    }

    #[test]
    fn autoplay_switched_on_mid_job_plays_all_that_is_made() {
        let (mut s, a) = one_item(3);
        s.settings.autoplay = false;
        let slow = |name: &str| TtsChunk { segments: 3, rtf: 9.0, ..chunk(name) };
        on_chunk(&mut s, a, slow("c0.wav"));
        settings::set_autoplay(&mut s, true);
        assert!(s.playbar.now.is_none(), "not enough is buffered");
        for name in ["c1.wav", "c2.wav"] {
            let a = active(&s);
            on_chunk(&mut s, a, slow(name));
        }
        assert_eq!(s.playbar.opened.as_ref().unwrap(), &active(&s).parts);
        assert_eq!(active(&s).parts.len(), 3);
    }

    #[test]
    fn autoplay_off_leaves_other_audio_alone_and_switched_on_mid_job_the_speech_follows_it() {
        let start = |autoplay: bool| {
            let mut s = AppState::default();
            scene_typed(&mut s);
            s.shell.asked = Some(Vec::new());
            s.playbar.opened = Some(Vec::new());
            let (source, status) = (playbar::Source::Speak, playbar::Status::Playing);
            playbar::scene_now(&mut s, "/o/sample.wav", "a", "a", source, status, 1.0, 9.0);
            s.settings.autoplay = autoplay;
            generate(&mut s);
            assert!(queue::pump(&mut s));
            s
        };
        assert!(start(true).playbar.now.is_none());

        let mut s = start(false);
        let next = |s: &mut AppState, index: usize| {
            let a = active(s);
            on_chunk(s, a, TtsChunk { segments: 4, ..chunk(&format!("c{index}.wav")) });
            assert!(playbar::playing(s, Path::new("/o/sample.wav")) && s.playbar.opened == Some(Vec::new()));
        };
        next(&mut s, 0);
        next(&mut s, 1);
        settings::set_autoplay(&mut s, true);
        next(&mut s, 2);
        s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
        listen::advance(&mut s);
        assert_eq!(s.playbar.opened, Some(["c0.wav", "c1.wav", "c2.wav"].map(PathBuf::from).to_vec()));
    }

    #[test]
    fn autoplay_switched_off_after_the_sound_started_still_plays_the_next_chunk() {
        let (mut s, a) = one_item(2);
        on_chunk(&mut s, a, TtsChunk { segments: 2, ..chunk("c0.wav") });
        settings::set_autoplay(&mut s, false);
        let a = active(&s);
        on_chunk(&mut s, a, TtsChunk { index: 1, segments: 2, ..chunk("c1.wav") });
        assert_eq!(s.playbar.opened, Some(vec!["c0.wav".into(), "c1.wav".into()]));
    }

    #[test]
    fn autoplay_switched_on_after_the_last_chunk_plays_it_once() {
        let (mut s, a) = one_item(1);
        settings::set_autoplay(&mut s, false);
        on_chunk(&mut s, a, chunk("c0.wav"));
        assert_eq!(s.playbar.opened, Some(Vec::new()));
        settings::set_autoplay(&mut s, true);
        let data = json!({ "path": "done.wav", "duration_s": 2.0, "elapsed_s": 1.0 });
        let done = protocol::Event { event: "tts.done".into(), job: Some("job1".into()), data };
        on_engine(&mut s, &EngineMsg::Event(done));
        assert!(matches!(s.speak.gen_, Gen::Idle));
        assert_eq!(s.playbar.opened, Some(vec!["c0.wav".into()]));
    }

    #[test]
    fn the_silent_line_shows_only_while_nothing_plays() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let shown = |scene: fn(&mut AppState)| {
            let mut s = AppState::default();
            scene(&mut s);
            s.settings.autoplay = false;
            let texts = crate::ui::language_tests::texts(s);
            ["speak.made_silently", "speak.playing_as_arrives", "speak.getting_ahead_sub"]
                .map(|k| texts.contains(&t(k)))
        };
        assert_eq!(shown(scene_generating_silent), [true, false, false]);
        assert_eq!(shown(scene_generating), [false, true, false]);
    }

    #[test]
    fn the_volume_shows_before_the_first_words_and_not_after_the_player_was_closed() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let shown = |s: AppState| {
            let text =
                rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let env = rune::runtime::Env::new(true, 1.0);
            let mut rt = rune::runtime::Runtime::with_text(s, crate::ui::view, (1320.0, 820.0), env, text);
            rt.frame(0.0);
            rt.elements().iter().any(|e| e.key.as_deref() == Some("pb-mute"))
        };
        let mut s = AppState::default();
        scene_preparing_volume(&mut s);
        assert!(shown(s));
        let mut s = AppState::default();
        scene_preparing_volume(&mut s);
        playbar::close(&mut s);
        assert!(!shown(s));
        let mut s = AppState::default();
        scene_generating(&mut s);
        s.queue.cursor = playbar::live_item(&s);
        playbar::close(&mut s);
        s.playbar.listening = true;
        assert!(!shown(s));
        let mut s = AppState::default();
        scene_typed(&mut s);
        s.shell.asked = Some(Vec::new());
        playbar::close(&mut s);
        generate(&mut s);
        queue::pump(&mut s);
        assert!(shown(s), "a new text after the player was closed plays by itself");
    }

    #[test]
    fn the_switch_turns_autoplay_off_and_on() {
        let mut s = AppState::default();
        assert!(s.settings.autoplay);
        settings::set_autoplay(&mut s, false);
        assert!(!s.settings.autoplay);
    }
}

#[cfg(test)]
mod load_tests {
    use super::*;
    use crate::ui::formats;

    /// Speak as `set` leaves it, and the item its Generate adds; then Speak with other choices.
    fn item_of(set: impl Fn(&mut AppState)) -> (AppState, queue::Item) {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let fresh = || {
            let mut s = AppState::default();
            scene_models(&mut s);
            s.speak.model = "auto".into();
            s
        };
        let mut before = fresh();
        set(&mut before);
        generate(&mut before);
        let item = before.queue.items.pop().unwrap();
        let mut s = fresh();
        s.speak.text.edit = TextEdit::new("What was typed.");
        s.shell.active_voice = Some("pro".into());
        s.screen = Screen::Queue;
        s.book.shown = true;
        s.shell.asked = Some(Vec::new());
        (s, item)
    }

    fn again(s: &mut AppState) -> Value {
        generate(s);
        s.queue.items.last().unwrap().params.clone()
    }

    #[test]
    fn an_opened_item_brings_its_text_and_every_setting() {
        let (mut s, item) = item_of(|s| {
            set_language(s, "de");
            s.speak.model = "voxcpm".into();
            (s.speak.speed, s.speak.expressiveness, s.speak.voice_match) = (1.1, 0.55, 0.45);
            s.speak.quality = Quality::Fast;
            formats::pick_output(s, "flac");
        });
        load_item(&mut s, &item);
        assert_eq!((s.screen, s.book.shown), (Screen::Speak, false));
        assert_eq!(s.speak.text.edit.text, SAMPLE.trim());
        assert_eq!((shell::active_voice(&s).unwrap().id.as_str(), language(&s).as_str()), ("me", "de"));
        assert_eq!((s.speak.model.as_str(), s.speak.quality), ("voxcpm", Quality::Fast));
        assert_eq!((s.speak.speed, s.speak.expressiveness, s.speak.voice_match), (1.1, 0.55, 0.45));
        assert_eq!(formats::output_format(&s), "flac");
        assert!(s.speak.speed_dirty && s.speak.model_dirty && s.speak.languages_dirty, "saved as a choice is");
        assert!(s.queue.items.is_empty() && s.shell.toasts.is_empty() && s.shell.asked == Some(Vec::new()));
        assert_eq!(again(&mut s), item.params);
    }

    #[test]
    fn undo_brings_the_text_back_in_one_step() {
        let (mut s, item) = item_of(|_| {});
        load_item(&mut s, &item);
        assert!(s.speak.text.edit.focused);
        s.speak.text.edit.undo();
        assert_eq!(s.speak.text.edit.text, "What was typed.");
    }

    #[test]
    fn the_accent_and_its_speaker_come_back() {
        for (native, speaker) in [(true, NativeVoice::Female), (false, NativeVoice::Auto)] {
            let foreign = |s: &mut AppState| {
                scene_accent_native(s);
                s.shell.voices.truncate(1);
            };
            let mut before = AppState::default();
            foreign(&mut before);
            (before.speak.native_accent, before.speak.native_voice) = (native, speaker);
            before.speak.text.edit = TextEdit::new("Hello.");
            generate(&mut before);
            let item = before.queue.items.pop().unwrap();
            assert_eq!(item.params["accent"] == "native-us", native);

            let mut s = AppState::default();
            foreign(&mut s);
            (s.speak.native_accent, s.speak.native_voice) = (!native, NativeVoice::Auto);
            load_item(&mut s, &item);
            assert_eq!((s.speak.native_accent, s.speak.native_voice), (native, speaker));
            assert!(s.speak.accent_dirty);
            assert_eq!(again(&mut s), item.params);
        }
    }

    #[test]
    fn the_accent_chosen_beside_a_model_without_one_comes_back_too() {
        let setup = |native, speaker| {
            let mut s = AppState::default();
            scene_accent_native(&mut s);
            demo_models(&mut s);
            s.speak.text.edit = TextEdit::new("Hello.");
            (s.speak.native_accent, s.speak.native_voice) = (native, speaker);
            s
        };
        for (native, sent) in [(true, json!("native-us")), (false, Value::Null)] {
            for listed in [true, false] {
                let mut before = setup(native, NativeVoice::Female);
                before.speak.model = "zonos".into();
                generate(&mut before);
                let item = before.queue.items.pop().unwrap();
                assert_eq!(item.params["accent"], Value::Null, "ZONOS3-Mini has no accent to choose");

                let mut s = setup(!native, NativeVoice::Male);
                let voices = s.shell.voices.clone();
                if !listed {
                    s.shell.voices.clear();
                }
                load_item(&mut s, &item);
                s.shell.voices = voices;
                super::super::voices::settle(&mut s);
                assert_eq!((s.speak.native_accent, s.speak.native_voice), (native, NativeVoice::Female), "{listed}");
                assert!(s.speak.accent_dirty);
                pick_model(&mut s, "dots");
                let params = again(&mut s);
                assert_eq!((&params["model"], &params["accent"]), (&json!("dots"), &sent), "{listed}");
                assert_eq!(params["native_voice"] == "female", native);
            }
        }
    }

    #[test]
    fn exact_stress_comes_back_with_the_ukrainian_item_it_was_chosen_for() {
        for (exact, model) in [(true, "auto"), (true, "omnivoice"), (false, "omnivoice"), (false, "auto")] {
            let (mut s, item) = item_of(|s| {
                set_language(s, "uk");
                (s.speak.exact_stress, s.speak.model) = (exact, model.into());
            });
            s.speak.exact_stress = !exact;
            load_item(&mut s, &item);
            assert_eq!((s.speak.exact_stress, s.speak.model.as_str()), (exact, model));
            assert_eq!(again(&mut s), item.params, "{exact} {model}");
        }
    }

    #[test]
    fn a_missing_voice_leaves_the_chosen_one_and_says_so() {
        let (mut s, item) = item_of(|s| s.speak.speed = 1.2);
        s.shell.voices.retain(|v| v.id != "me");
        load_item(&mut s, &item);
        assert_eq!((shell::active_voice(&s).unwrap().id.as_str(), s.speak.speed), ("pro", 1.2));
        assert_eq!(s.speak.text.edit.text, SAMPLE.trim());
        let said: Vec<_> = s.shell.toasts.iter().map(|n| n.text.clone()).collect();
        assert_eq!(said, [tf("queue.speak_keeps_voice", &[("voice", &"My voice")])]);
    }

    #[test]
    fn a_voice_the_mode_does_not_allow_is_not_chosen_and_the_reason_is_said() {
        let (mut s, item) = item_of(|_| {});
        license::demo(&mut s, true, true);
        s.shell.voices[0].not_commercial = true;
        load_item(&mut s, &item);
        assert_eq!(s.shell.active_voice.as_deref(), Some("pro"));
        assert_eq!(s.shell.toasts.last().unwrap().text, t("license.why_voice"));
    }

    fn window(s: AppState) -> rune::runtime::Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, crate::ui::view, (1320.0, 820.0), env, text);
        rt.frame(0.0);
        rt
    }

    #[test]
    fn while_the_origin_question_is_open_each_voice_keeps_its_own_language() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (answer, chosen) in [("origin-no", true), ("origin-yes", false), ("origin-cancel", false)] {
            for (lang, stored) in [("de", Some("de")), ("en", None)] {
                let (mut s, item) = item_of(|s| {
                    set_language(s, lang);
                    s.speak.model = "chatterbox".into();
                });
                license::demo(&mut s, true, true);
                s.shell.voices[0].origin_unknown = true;
                s.speak.languages = [("pro", "uk"), ("me", "pl")].map(|(v, l)| (v.to_owned(), l.to_owned())).into();
                s.speak.exact_stress = true;
                load_item(&mut s, &item);
                assert_eq!(s.shell.active_voice.as_deref(), Some("pro"), "nothing is chosen before the answer");
                let mut rt = window(s);
                rt.click(&format!("license-{answer}"));
                let mut s = rt.state;
                let of = |s: &AppState, id: &str| s.speak.languages.get(id).cloned();
                assert_eq!(
                    (of(&s, "pro").as_deref(), of(&s, "me").as_deref()),
                    (Some("uk"), stored),
                    "{answer} {lang}"
                );
                assert_eq!(s.shell.active_voice.as_deref() == Some("me"), chosen, "{answer}");
                assert!(s.speak.exact_stress, "{answer}: the other voice's Ukrainian keeps its stress");
                assert_eq!(s.speak.model, "chatterbox");
                if chosen {
                    let params = again(&mut s);
                    assert_eq!((&params["voice_id"], &params["language"]), (&json!("me"), &json!(lang)));
                    assert_eq!(params["model"], item.params["model"]);
                }
            }
        }
    }

    #[test]
    fn the_accent_is_that_of_the_voice_the_origin_question_is_about() {
        let foreign = |s: &mut AppState| {
            scene_accent_native(s);
            s.speak.text.edit = TextEdit::new("Hello.");
        };
        let mut before = AppState::default();
        foreign(&mut before);
        before.speak.native_accent = false;
        generate(&mut before);
        let item = before.queue.items.pop().unwrap();
        let mut s = AppState::default();
        foreign(&mut s);
        assert!(s.speak.native_accent && accent_applies(&s, "en"));
        license::demo(&mut s, true, true);
        s.shell.speech_models.clear();
        s.shell.voices[0].origin_unknown = true;
        s.shell.voices.push(VoiceInfo { id: "english".into(), references: vec!["en".into()], ..Default::default() });
        s.shell.active_voice = Some("english".into());
        assert!(!accent_applies(&s, "en"));
        load_item(&mut s, &item);
        assert!(!s.speak.native_accent);
    }

    /// Speak before the engine has listed the voices, with "pro" the voice saved in settings.
    fn before_the_list(engine: EngineStatus, set: impl Fn(&mut AppState)) -> (AppState, queue::Item) {
        let (mut s, item) = item_of(set);
        (s.shell.voices, s.shell.active_voice) = (Vec::new(), None);
        s.shell.set_engine(engine);
        load_item(&mut s, &item);
        assert!(s.shell.toasts.is_empty(), "nothing is known of the voice yet");
        (s, item)
    }

    fn lists(s: &mut AppState, ids: &[&str]) {
        shell::refresh_voices(s);
        let id = s.shell.asked.as_ref().unwrap().len() as u64;
        let voices: Vec<Value> = ids.iter().map(|id| json!({ "id": id, "name": id, "language": "en" })).collect();
        shell::engine_says(s, &EngineMsg::Response { id, result: Ok(json!({ "voices": voices })) });
        super::super::voices::settle(s);
    }

    fn engines() -> [EngineStatus; 4] {
        [
            EngineStatus::Idle,
            EngineStatus::Starting { since: 0.0 },
            EngineStatus::Stopped { code: Some(1), detail: Said::default() },
            EngineStatus::Unavailable { reason: String::new() },
        ]
    }

    #[test]
    fn a_voice_not_listed_yet_is_chosen_when_the_engine_lists_it() {
        for engine in engines() {
            let (mut s, item) = before_the_list(engine, |s| {
                set_language(s, "uk");
                s.speak.exact_stress = true;
            });
            s.speak.exact_stress = false;
            shell::set_screen(&mut s, Screen::Voices);
            s.book.shown = true;
            lists(&mut s, &["pro", "me"]);
            assert_eq!((s.screen, s.book.shown), (Screen::Voices, true));
            s.book.shown = false;
            assert_eq!((s.shell.active_voice.as_deref(), language(&s).as_str()), (Some("me"), "uk"));
            assert!(s.shell.toasts.is_empty() && s.speak.exact_stress);
            assert_eq!(item.voice_id, "me");
        }
    }

    #[test]
    fn a_voice_that_the_list_does_not_have_is_said_to_be_gone_then() {
        for engine in engines() {
            for (ids, active) in [(&["pro"][..], Some("pro")), (&[], None)] {
                let (mut s, _) = before_the_list(engine.clone(), |s| set_language(s, "de"));
                lists(&mut s, ids);
                assert_eq!(s.shell.active_voice.as_deref(), active);
                assert_eq!(s.shell.toasts.len(), 1);
                assert_eq!(s.shell.toasts[0].text, tf("queue.speak_keeps_voice", &[("voice", &"My voice")]));
                assert!(!s.speak.languages.contains_key("me"));
                lists(&mut s, ids);
                assert_eq!(s.shell.toasts.len(), 1, "once");
            }
        }
    }

    fn german(s: &mut AppState) {
        set_language(s, "de");
        s.speak.model = "voxcpm".into();
        s.speak.speed = 1.2;
    }

    #[test]
    fn a_text_edited_before_the_list_still_gets_its_voice_and_language() {
        for engine in engines() {
            let (mut s, item) = before_the_list(engine, german);
            assert_eq!((s.speak.speed, s.speak.model.as_str()), (1.2, "voxcpm"), "these need no voice");
            replace_text(&mut s.speak.text.edit, "The text without its typo.");
            lists(&mut s, &["pro", "me"]);
            assert_eq!(s.speak.text.edit.text, "The text without its typo.");
            assert_eq!((s.shell.active_voice.as_deref(), language(&s).as_str()), (Some("me"), "de"));
            s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
            let mut params = again(&mut s);
            params["text"] = item.params["text"].clone();
            assert_eq!(params, item.params);
        }
    }

    #[test]
    fn a_missing_voice_is_said_after_the_text_was_edited_too() {
        let (mut s, _) = before_the_list(EngineStatus::Idle, german);
        replace_text(&mut s.speak.text.edit, "The text without its typo.");
        lists(&mut s, &["pro"]);
        assert_eq!((s.shell.active_voice.as_deref(), s.shell.toasts.len()), (Some("pro"), 1));
        assert_eq!((language(&s).as_str(), s.speak.languages.get("pro").map(String::as_str)), ("de", Some("de")));
        assert_eq!(s.shell.toasts[0].text, tf("queue.speak_keeps_voice", &[("voice", &"My voice")]));
    }

    #[test]
    fn what_the_user_changed_before_the_list_stays() {
        let (mut s, _) = before_the_list(EngineStatus::Idle, german);
        (s.speak.speed, s.speak.expressiveness, s.speak.voice_match) = (0.9, 0.5, 0.35);
        s.speak.quality = Quality::Fast;
        formats::pick_output(&mut s, "flac");
        pick_model(&mut s, "zonos");
        (s.speak.speed_dirty, s.speak.model_dirty) = (false, false);
        lists(&mut s, &["pro", "me"]);
        assert_eq!((s.speak.speed, s.speak.expressiveness, s.speak.voice_match), (0.9, 0.5, 0.35));
        assert_eq!((s.speak.quality, formats::output_format(&s).as_str()), (Quality::Fast, "flac"));
        assert_eq!((s.speak.model.as_str(), language(&s).as_str()), ("zonos", "de"));
        assert!(!s.speak.speed_dirty && !s.speak.model_dirty, "not saved again");
    }

    #[test]
    fn the_accent_waits_for_the_voice() {
        let foreign = |s: &mut AppState| {
            scene_accent_native(s);
            s.speak.text.edit = TextEdit::new("Hello.");
        };
        let mut before = AppState::default();
        foreign(&mut before);
        before.speak.native_accent = false;
        generate(&mut before);
        let item = before.queue.items.pop().unwrap();
        let mut s = AppState::default();
        foreign(&mut s);
        let voices = std::mem::take(&mut s.shell.voices);
        load_item(&mut s, &item);
        s.shell.voices = voices;
        super::super::voices::settle(&mut s);
        assert!(!s.speak.native_accent);
    }

    #[test]
    fn another_item_or_a_voice_the_user_picks_takes_the_place_of_the_one_that_waits() {
        let (mut s, item) = before_the_list(EngineStatus::Idle, german);
        let other = queue::Item { voice_id: "pro".into(), lang: "pl".into(), ..item };
        load_item(&mut s, &other);
        lists(&mut s, &["pro", "me"]);
        assert_eq!((s.shell.active_voice.as_deref(), language(&s).as_str()), (Some("pro"), "pl"));

        let (mut s, _) = before_the_list(EngineStatus::Idle, german);
        s.shell.voices.push(VoiceInfo { id: "new".into(), ..Default::default() });
        super::super::voices::select(&mut s, "new");
        super::super::voices::settle(&mut s);
        lists(&mut s, &["pro", "me", "new"]);
        assert_eq!((s.shell.active_voice.as_deref(), s.shell.toasts.len()), (Some("new"), 0));
    }

    #[test]
    fn a_holostts_item_opened_in_commercial_mode_asks_for_auto_without_exact_stress() {
        for model in ["auto", "omnivoice"] {
            let (mut s, item) = item_of(|s| {
                set_language(s, "uk");
                (s.speak.exact_stress, s.speak.model) = (true, model.into());
            });
            assert_eq!(item.params["exact_stress"], true);
            license::demo(&mut s, true, true);
            load_item(&mut s, &item);
            let params = again(&mut s);
            assert_eq!((&params["model"], &params["exact_stress"]), (&json!("auto"), &json!(false)), "{model}");
            assert_eq!((&params["voice_id"], &params["language"]), (&json!("me"), &json!("uk")));
        }
    }

    #[test]
    fn a_model_that_cannot_be_used_reads_as_auto_and_the_language_stays() {
        let gone: fn(&mut AppState) = |s| s.shell.speech_models.retain(|m| m.id != "voxcpm");
        let removed: fn(&mut AppState) = |s| {
            s.shell.speech_models.retain(|m| m.id != "voxcpm");
            voicemodels::demo_missing(s);
            let missing = &mut s.shell.speech_models_missing[0];
            (missing.id, missing.needs, missing.fits) = ("voxcpm".into(), None, true);
        };
        let silent: fn(&mut AppState) = |s| {
            let model = s.shell.speech_models.iter_mut().find(|m| m.id == "voxcpm").unwrap();
            model.languages.retain(|l| l != "de");
        };
        let forbidden: fn(&mut AppState) = |s| {
            license::demo(s, true, true);
            s.shell.blocked = vec!["voxcpm".into()];
        };
        for (n, change) in [gone, removed, silent, forbidden].into_iter().enumerate() {
            let (mut s, item) = item_of(|s| {
                set_language(s, "de");
                s.speak.model = "voxcpm".into();
            });
            change(&mut s);
            load_item(&mut s, &item);
            assert_eq!((model(&s).as_str(), language(&s).as_str()), ("auto", "de"), "{n}");
            if n < 2 {
                assert_eq!(again(&mut s)["model"], "auto", "{n}");
            }
        }
    }
}

#[cfg(test)]
mod queue_tests {
    use super::*;

    fn typed() -> AppState {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_typed(&mut s);
        s.shell.asked = Some(Vec::new());
        s
    }

    #[test]
    fn generate_adds_what_the_engine_is_then_asked() {
        let mut s = typed();
        s.speak.speed = 1.25;
        let voice = shell::active_voice(&s).unwrap().clone();
        let lang = language(&s);
        let (method, params) = protocol::tts_generate(
            &voice.id,
            s.speak.text.edit.text.trim(),
            s.speak.expressiveness,
            s.speak.voice_match,
            s.speak.quality,
            1.25,
            &lang,
            &super::super::formats::output_format(&s),
            accent_param(&s, &lang),
            exact_stress(&s),
            &model(&s),
        );
        generate(&mut s);
        assert!(s.shell.asked.as_ref().unwrap().is_empty());
        s.speak.speed = 0.8;
        assert!(queue::pump(&mut s));
        assert_eq!(s.shell.asked.as_ref().unwrap(), &[(method.to_owned(), params)]);
        let Gen::Active(a) = &s.speak.gen_ else { panic!() };
        assert_eq!((&a.voice_id, &a.voice, &a.lang, a.item), (&voice.id, &voice.name, &lang, 1));
    }

    #[test]
    fn the_request_is_what_generate_adds_with_the_model_that_auto_takes() {
        for (chosen, reader) in [("auto", "omnivoice"), ("voxcpm", "voxcpm")] {
            let mut s = typed();
            demo_models(&mut s);
            s.speak.model = chosen.into();
            let (new, model) = request(&s, false).unwrap();
            assert_eq!((&new.params["model"], model.as_str()), (&json!(chosen), reader));
            generate(&mut s);
            let item = &s.queue.items[0];
            assert_eq!((&new.params, &new.text, &new.preset), (&item.params, &item.text, &item.preset));
        }
    }

    #[test]
    fn in_commercial_mode_the_request_names_a_model_that_may_be_sold_and_no_exact_stress() {
        let mut s = typed();
        demo_models(&mut s);
        s.shell.speech_models.iter_mut().find(|m| m.id == "zonos").unwrap().auto = vec!["uk".into()];
        set_language(&mut s, "uk");
        (s.speak.model, s.speak.exact_stress) = ("auto".into(), true);
        let asked = |s: &AppState| {
            let (new, model) = request(s, false).unwrap();
            (model, new.params["exact_stress"].clone())
        };
        assert_eq!(asked(&s), ("omnivoice".into(), json!(true)));
        license::demo(&mut s, true, true);
        assert_eq!(asked(&s), ("zonos".into(), json!(false)));
    }

    #[test]
    fn there_is_no_request_where_generate_adds_nothing() {
        let empty: fn(&mut AppState) = |s| s.speak.text.edit = TextEdit::new("  ");
        let no_voice: fn(&mut AppState) = |s| s.shell.active_voice = None;
        let no_engine: fn(&mut AppState) =
            |s| s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Said::default() });
        let unknown_origin: fn(&mut AppState) = |s| {
            license::demo(s, true, true);
            s.shell.voices.iter_mut().for_each(|v| v.origin_unknown = true);
        };
        for (n, change) in [empty, no_voice, no_engine, unknown_origin].into_iter().enumerate() {
            let mut s = typed();
            change(&mut s);
            assert!(request(&s, false).is_none(), "{n}");
            generate(&mut s);
            assert!(s.queue.items.is_empty(), "{n}");
        }
    }

    #[test]
    fn a_starting_engine_takes_items_but_a_stopped_one_does_not() {
        for (engine, items) in [
            (EngineStatus::Idle, 1),
            (EngineStatus::Starting { since: 0.0 }, 1),
            (EngineStatus::Stopped { code: Some(1), detail: Said::default() }, 0),
        ] {
            let mut s = typed();
            s.shell.set_engine(engine);
            generate(&mut s);
            assert_eq!((s.queue.open(), s.shell.toasts.len()), (items, 1 - items));
        }
    }

    #[test]
    fn another_text_is_added_while_one_is_made() {
        use rune::runtime::{Env, Runtime};
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = typed();
        generate(&mut s);
        queue::pump(&mut s);
        s.speak.text.edit = TextEdit::new("Another text.");
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 620.0), Env::new(true, 1.0), text);
        rt.frame(0.0);
        rt.click("add-to-queue");
        let texts: Vec<_> = rt.state.queue.items.iter().map(|i| (i.text.as_str(), i.status)).collect();
        assert_eq!(texts[1], ("Another text.", queue::Status::Waiting));
        assert_eq!(texts.len(), 2);
    }

    #[test]
    fn a_second_press_on_generate_does_not_stop_the_text() {
        use rune::runtime::{Env, Runtime};
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(typed(), crate::ui::view, (1040.0, 620.0), Env::new(true, 1.0), text);
        let middle = |rt: &Runtime<AppState>, key: &str| {
            let button = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap();
            let [left, top, w, h] = button.rect;
            (left + w / 2.0, top + h / 2.0)
        };
        let press = |rt: &mut Runtime<AppState>, (x, y), at| {
            rt.state.shell.now = at;
            rt.pointer_move(x, y);
            rt.pointer_down(x, y);
            rt.pointer_up(x, y);
            rt.frame(0.1);
            queue::pump(&mut rt.state);
            rt.settle_all();
            rt.frame(0.1);
            rt.state.queue.items[0].status
        };
        rt.frame(0.0);
        let generate = middle(&rt, "generate");
        assert_eq!(press(&mut rt, generate, 10.0), queue::Status::Running);
        let Gen::Active(a) = &mut rt.state.speak.gen_ else { panic!() };
        a.job = Some("job-1".into());
        assert_eq!(press(&mut rt, generate, 10.62), queue::Status::Running);
        assert_eq!(press(&mut rt, generate, 10.9), queue::Status::Stopped, "Stop is where Generate was");
    }

    #[test]
    fn stop_works_at_once_after_a_text_added_with_the_keyboard() {
        let mut s = typed();
        generate(&mut s);
        queue::pump(&mut s);
        let Gen::Active(a) = &mut s.speak.gen_ else { panic!() };
        a.job = Some("job-1".into());
        press_stop(&mut s);
        assert_eq!(s.queue.items[0].status, queue::Status::Stopped);
    }

    #[test]
    fn a_held_ctrl_enter_adds_the_text_once() {
        use rune::runtime::{Env, Runtime};
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for in_text in [true, false] {
            let mut s = typed();
            s.speak.text.edit.focused = in_text;
            let was = s.speak.text.edit.text.clone();
            let text =
                rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 620.0), Env::new(true, 1.0), text);
            rt.on_key = Some(crate::ui::on_key);
            rt.frame(0.0);
            assert_eq!(rt.state.speak.text.edit.focused, in_text);
            let enter = KeyEvent { key: Key::Enter, mods: rune::Mods { cmd: true, ..Default::default() } };
            rt.key(enter.clone());
            rt.frame(0.1);
            for _ in 0..5 {
                rt.repeat_key(enter.clone());
                rt.frame(0.1);
            }
            assert_eq!(rt.state.queue.items.len(), 1, "focus in the text: {in_text}");
            assert_eq!(rt.state.speak.text.edit.text, was);
            rt.key(enter);
            rt.frame(0.1);
            assert_eq!(rt.state.queue.items.len(), 2, "a second press adds it again");
        }
    }

    #[test]
    fn the_idle_bar_offers_the_queue_while_items_wait() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_idle_queue(&mut s);
        assert!(!s.speak.is_generating());
        let texts = crate::ui::language_tests::texts(s);
        assert!(texts.contains(&t("speak.add_to_queue")) && !texts.contains(&t("speak.generate")));
    }

    #[test]
    fn generate_on_an_empty_paused_queue_says_that_the_text_waits() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for paused in [false, true] {
            let drawn = || {
                let mut s = typed();
                s.queue.set_paused(paused);
                s
            };
            let texts = crate::ui::language_tests::texts(drawn());
            assert_eq!(texts.contains(&t("speak.add_to_queue")), paused);
            assert_eq!(texts.contains(&t("speak.generate")), !paused);
            let mut s = drawn();
            generate(&mut s);
            assert_eq!(queue::pump(&mut s), !paused);
            let added = format!("{} {}", tf("queue.added", &[("n", &1)]), t("queue.paused_note"));
            let said: Vec<_> = s.shell.toasts.iter().map(|toast| toast.text.clone()).collect();
            assert_eq!(said, if paused { vec![added] } else { vec![] });
        }
    }

    #[test]
    fn a_job_of_another_program_that_waits_or_runs_makes_a_text_wait() {
        use mimvox_api::LineState;
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (state, paused, waiting) in
            [(LineState::Waiting, false, 2), (LineState::Running, false, 1), (LineState::Waiting, true, 2)]
        {
            let drawn = || {
                let mut s = typed();
                s.queue.set_paused(paused);
                s.api.line = vec![queue::view::demo_job("queue-1", "tts.generate", "a", 1.0, state.clone())];
                s
            };
            let texts = crate::ui::language_tests::texts(drawn());
            assert!(texts.contains(&t("speak.add_to_queue")) && !texts.contains(&t("speak.generate")), "{state:?}");
            let mut s = drawn();
            generate(&mut s);
            let added = tf("queue.added", &[("n", &waiting)]);
            let said = if paused { format!("{added} {}", t("queue.paused_note")) } else { added };
            assert_eq!(s.shell.toasts.last().unwrap().text, said, "{state:?}");
        }
    }

    #[test]
    fn a_text_added_to_a_queue_that_paused_itself_says_why() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_paused_memory(&mut s);
        let why = s.queue.paused_why().unwrap().to_owned();
        generate(&mut s);
        assert!(s.shell.toasts.last().unwrap().text.ends_with(&tf("queue.paused_why", &[("why", &why)])));
    }

    #[test]
    fn stop_leaves_other_sound_alone() {
        for (live, item, stops) in
            [(true, Some(1), true), (true, Some(2), false), (true, None, false), (false, Some(1), false)]
        {
            let mut s = typed();
            generate(&mut s);
            queue::pump(&mut s);
            playbar::scene_live(&mut s, "x", 1.0, 2.0, None);
            let n = s.playbar.now.as_mut().unwrap();
            (n.live, n.item) = (live, item);
            let Gen::Active(a) = &mut s.speak.gen_ else { panic!() };
            a.job = Some("job-1".into());
            cancel(&mut s);
            assert_eq!(s.playbar.now.is_none(), stops);
        }
    }
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) mod away_tests {
    use super::*;
    use crate::i18n::{Lang, set_for_thread};
    use crate::ui::cloud::chooser::tests::{ORDER_CHANGED, asks_in_the_menu, says_why};
    use mimvox_license::cloud::Supply;
    use rune::runtime::{Env, Runtime};

    pub const PRICE_CHANGED: &str = "The price changed. Choose again.";

    /// `n` characters without a line end: one part, so one offer.
    pub fn one_part(n: usize) -> String {
        let mut text: String = "abcd ".chars().cycle().take(n - 1).collect();
        text.push('.');
        text
    }

    fn typed(text: &str) -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene_typed(&mut s);
        demo_models(&mut s);
        s.speak.model = "zonos".into();
        s.speak.text.edit = TextEdit::new(text);
        s.shell.asked = Some(Vec::new());
        s
    }

    fn ready(text: &str) -> AppState {
        let mut s = typed(text);
        cloud::demo(&mut s);
        (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos".into());
        s
    }

    fn ready_here(text: &str) -> AppState {
        let mut s = ready(text);
        s.speak.in_cloud = false;
        s
    }

    /// The cloud is chosen, and the user agreed to its text before.
    pub fn chosen(text: &str) -> AppState {
        let mut s = ready(text);
        s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
        pick_place(&mut s, Where::Cloud { tier: 0 });
        seen(&mut s);
        s
    }

    /// As after a frame that the user had time to read.
    pub fn seen(s: &mut AppState) {
        let _ = action_bar(s, Palette::new());
        s.speak.chooser.demo_read();
    }

    fn window(s: AppState) -> Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 700.0), Env::new(true, 1.0), text);
        rt.poll = Some(|s, _, tx| {
            shell::settle(s, tx);
            false
        });
        draw(&mut rt);
        rt
    }

    fn press(rt: &mut Runtime<AppState>, times: usize) {
        rt.update(|s, _| (0..times).for_each(|_| generate(s)));
        draw_once(rt);
    }

    fn draw_once(rt: &mut Runtime<AppState>) {
        rt.frame(0.02);
    }

    pub fn choose(s: &mut AppState, place: Where) {
        pick_place(s, place);
        seen(s);
    }

    pub fn made(s: &AppState) -> Vec<&str> {
        s.queue.items.iter().map(|item| if item.away.is_some() { "cloud" } else { "here" }).collect()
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

    fn has(rt: &Runtime<AppState>, key: &str) -> bool {
        rt.elements().iter().any(|e| e.path.rsplit('/').next() == Some(key))
    }

    /// The texts inside the element `key`.
    fn said(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
        let inside = |path: &str| path.split('/').any(|part| part == key);
        rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text).collect()
    }

    pub fn toasts(s: &AppState) -> Vec<&str> {
        s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
    }

    pub fn raise_the_price(s: &mut AppState) {
        s.cloud.prices.as_mut().unwrap().rows[0].per_million[0] = 30_000;
    }

    #[test]
    fn zonos_warns_of_a_voice_in_another_language_than_the_text() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let hint = |code: &str, change: fn(&mut AppState)| {
            let mut s = ready("Привіт.");
            s.speak.languages.insert("me".into(), code.into());
            change(&mut s);
            said(&window(s), "speak-lang-hint").join(" ")
        };
        assert!(hint("uk", |_| ()).contains("The voice is in English: this model may read Ukrainian"));
        assert!(hint("uk", |s| s.speak.in_cloud = false).contains("this model may read Ukrainian"));
        assert_eq!(hint("en", |_| ()), "");
        let with_clip = |s: &mut AppState| {
            s.shell.voices.iter_mut().for_each(|v| v.references.push("uk".into()));
        };
        assert_eq!(hint("uk", with_clip), "");
    }

    #[test]
    fn without_the_cloud_the_bar_is_as_before() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let bar = |change: fn(&mut AppState)| {
            let mut s = ready(&one_part(56_000));
            change(&mut s);
            assert!(!has(&window(typed("Hello.")), "where"));
            let rt = window(s);
            assert!(!has(&rt, "where"));
            let inside = |path: &str| path.contains("/bar-idle");
            rt.elements().into_iter().filter(|e| inside(&e.path)).map(|e| (e.path, e.text)).collect::<Vec<_>>()
        };
        let before: Vec<_> = {
            let rt = window(typed(&one_part(56_000)));
            rt.elements().into_iter().filter(|e| e.path.contains("/bar-idle")).map(|e| (e.path, e.text)).collect()
        };
        assert!(before.len() > 3);
        assert_eq!(bar(cloud::demo_closed), before);
        assert_eq!(bar(license::demo_none), before, "the cloud is open, and there is no license");
    }

    #[test]
    fn the_menu_says_why_the_cloud_does_not_take_the_text() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&mut AppState);
        let long: Change = |s| s.speak.text.edit = TextEdit::new(one_part(56_000));
        let cases: [(Change, &str, Change); 6] = [
            (
                |s| s.speak.text.edit = TextEdit::new("  "),
                "The cloud takes a text of 2,000 characters or more. Write or paste a longer one.",
                long,
            ),
            (
                |s| s.speak.text.edit = TextEdit::new(one_part(1_999)),
                "The cloud takes a text of 2,000 characters or more. Write or paste a longer one.",
                |s| s.speak.text.edit = TextEdit::new(one_part(2_000)),
            ),
            (
                |s| s.shell.active_voice = None,
                "Add a voice first (from files or by reading aloud), or pick one at the top right.",
                |s| s.shell.active_voice = Some(s.shell.voices[0].id.clone()),
            ),
            (
                |s| s.shell.voices[0].not_commercial = true,
                "Choose another voice: this one is for personal use only.",
                |s| s.shell.voices[0].not_commercial = false,
            ),
            (
                |s| s.shell.voices[0].origin_unknown = true,
                "Mimvox does not know whether a model made this voice. Answer the question, then choose the cloud.",
                |s| s.shell.voices[0].origin_unknown = false,
            ),
            (
                |s| s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Said::default() }),
                "The engine is not running. Press Retry above.",
                |s| s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None }),
            ),
        ];
        for (change, why, mended) in cases {
            let mut s = ready(&one_part(56_000));
            change(&mut s);
            says_why(&mut window(s), "speak-where", why, mended);
        }
    }

    #[test]
    fn a_voice_of_unknown_origin_is_asked_about_in_the_menu() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready(&one_part(56_000));
        s.shell.voices[0].origin_unknown = true;
        asks_in_the_menu(&mut window(s), "speak-where");

        let mut s = ready(&one_part(56_000));
        s.shell.voices[0].origin_unknown = true;
        s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        let mut rt = window(s);
        click(&mut rt, "where");
        assert_eq!(said(&rt, "speak-where-note"), [t("speak.wait_engine")]);
        assert!(!has(&rt, "speak-where-origin"), "no engine takes the answer");
    }

    #[test]
    fn a_double_click_makes_a_text_of_any_length_once() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for size in [100, 56_000] {
            let mut rt = window(ready_here(&one_part(size)));
            rt.click("generate");
            rt.update(|s, _| making(s, 1, &[]));
            draw_once(&mut rt);
            rt.click("add-to-queue");
            assert_eq!(made(&rt.state), ["here"], "{size}");
            draw(&mut rt);
            click(&mut rt, "add-to-queue");
            assert_eq!(made(&rt.state), ["here", "here"], "{size}");
        }
    }

    #[test]
    fn without_a_voice_the_bar_keeps_the_button_that_adds_one() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready(&one_part(56_000));
        s.shell.active_voice = None;
        let rt = window(s);
        assert!(has(&rt, "where") && has(&rt, "go-record"));
    }

    #[test]
    fn a_short_text_that_is_being_made_leaves_the_bar_as_it_was() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(ready("Hello."));
        click(&mut rt, "where");
        rt.update(|s, _| making(s, 1, &[]));
        draw(&mut rt);
        assert!(has(&rt, "stop") && !has(&rt, "where") && !rt.state.speak.chooser.choosing);
    }

    #[test]
    fn in_personal_mode_the_menu_has_no_credits_and_says_why() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready(&one_part(56_000));
        license::demo(&mut s, true, false);
        let mut rt = window(s);
        assert_eq!(said(&rt, "where"), ["This computer"]);
        click(&mut rt, "where");
        assert_eq!(said(&rt, "speak-where-note"), ["The cloud works in Commercial mode only."]);
        assert_eq!(said(&rt, "speak-where-cloud-0"), ["Cloud"]);
        let _ = rt.try_click("speak-where-cloud-0");
        draw(&mut rt);
        assert_eq!(
            (said(&rt, "where"), said(&rt, "generate")),
            (vec!["This computer".into()], vec!["Generate".into()])
        );
    }

    #[test]
    fn the_chip_names_the_place_and_nothing_in_the_style_panel_does() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = window(ready_here(&one_part(56_000)));
        assert_eq!(said(&rt, "where"), ["This computer"]);
        assert_eq!(said(&rt, "generate"), ["Generate"]);
        assert!(!said(&rt, "style-panel").iter().any(|text| text.contains("This computer") || text.contains("Cloud")));
        let rt = window(chosen(&one_part(56_000)));
        assert_eq!(said(&rt, "where"), ["Cloud · 1,120 credits"]);
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 1,120 credits"]);
    }

    #[test]
    fn the_menu_lists_this_computer_and_each_offer_with_time_and_credits() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready_here(&one_part(56_000));
        let preset = crate::ui::book::preset(&s, crate::ui::book::Job::Speak);
        s.book.rates.insert(preset, 0.5);
        let mut rt = window(s);
        click(&mut rt, "where");
        assert!(rt.state.speak.chooser.choosing);
        assert_eq!(rt.state.cloud.asked, 1);
        // 11,200 words at 2.6 a second, made in half that time.
        assert_eq!(said(&rt, "speak-where-here"), ["This computer", "free", "about 36\u{a0}min"]);
        assert_eq!(
            said(&rt, "speak-where-cloud-0"),
            ["Cloud", "1,120 credits", "about 5\u{a0}min", "start 2\u{a0}min", "work 3\u{a0}min"]
        );
        assert!(!has(&rt, "speak-where-cloud-1"));
        assert_eq!(said(&rt, "cloud-balance"), ["5,300 credits", "Buy more"]);
        click(&mut rt, "speak-where-cloud-0");
        assert_eq!(
            (rt.state.speak.chooser.place(), rt.state.speak.chooser.choosing),
            (Where::Cloud { tier: 0 }, false)
        );
        assert!(rt.state.queue.items.is_empty());
    }

    #[test]
    fn a_text_of_more_parts_has_an_offer_for_each_speed() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready(&format!("{}\n", one_part(6_999)).repeat(8));
        s.cloud.prices.as_mut().unwrap().rows[0].secs_per_unit = 0.02;
        let mut rt = window(s);
        click(&mut rt, "where");
        let row = |tier: &str| said(&rt, &format!("speak-where-cloud-{tier}"));
        assert_eq!([&row("0")[1], &row("1")[1], &row("2")[1]], ["1,120 credits", "2,240 credits", "4,480 credits"]);
        assert_eq!([&row("1")[0], &row("2")[0]], ["Cloud, faster", "Cloud, fastest"]);
    }

    #[test]
    fn an_offer_the_balance_cannot_pay_is_off() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = ready(&one_part(56_000));
        s.cloud.balance = Some(1_119);
        let mut rt = window(s);
        click(&mut rt, "where");
        assert_eq!(
            said(&rt, "speak-where-cloud-0"),
            [
                "Cloud",
                "1,120 credits",
                "about 5\u{a0}min",
                "start 2\u{a0}min",
                "work 3\u{a0}min",
                "Not enough credits: you have 1,119.",
            ]
        );
        let _ = rt.try_click("speak-where-cloud-0");
        draw(&mut rt);
        assert_eq!((rt.state.speak.chooser.place(), rt.state.speak.chooser.choosing), (Where::Cloud { tier: 0 }, true));
    }

    #[test]
    fn a_text_that_the_balance_no_longer_covers_is_not_sent() {
        let mut s = chosen(&one_part(58_000));
        s.cloud.balance = Some(1_130);
        settle(&mut s);
        seen(&mut s);
        generate(&mut s);
        assert!(s.queue.items.is_empty());
        assert_eq!(toasts(&s), ["Not enough credits: you have 1,130."]);
        assert_eq!((s.speak.chooser.place(), s.speak.chooser.choosing), (Where::Here, true));
    }

    #[test]
    fn generate_with_the_cloud_chosen_adds_a_cloud_item_and_the_cloud_stays_chosen() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        click(&mut rt, "generate");
        let items = &rt.state.queue.items;
        let away = items[0].away.as_ref().unwrap();
        assert_eq!((items.len(), away.tier, away.credits, away.model.as_str()), (1, 0, 1_120, "zonos"));
        assert_eq!(said(&rt, "where"), ["Cloud · 1,120 credits"]);
        click(&mut rt, "where");
        click(&mut rt, "speak-where-here");
        assert_eq!(said(&rt, "generate"), ["Generate"]);
        click(&mut rt, "generate");
        let elsewhere: Vec<bool> = rt.state.queue.items.iter().map(|i| i.away.is_some()).collect();
        assert_eq!(elsewhere, [true, false]);
    }

    /// ZONOS3-Small, which this computer cannot run, is picked for the text.
    fn small(text: &str) -> AppState {
        let mut s = ready(text);
        voicemodels::demo_missing(&mut s);
        s.speak.cloud_model = "zonos_small".into();
        s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
        s
    }

    #[test]
    fn the_place_by_the_button_changes_the_models_and_what_the_button_does() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = small(&one_part(56_000));
        (s.speak.in_cloud, s.speak.model) = (false, "chatterbox".into());
        let mut rt = window(s);
        assert_eq!(
            (said(&rt, "where"), said(&rt, "speak-model-chip")),
            (vec!["This computer".into()], vec!["Chatterbox".into()])
        );

        click(&mut rt, "where");
        assert_eq!(said(&rt, "speak-where-cloud-0")[..2], ["Cloud", "192 credits"], "the price of the cloud's model");
        click(&mut rt, "speak-where-cloud-0");
        assert_eq!(said(&rt, "speak-model-chip"), ["ZONOS3-Small"]);
        assert_eq!((rt.state.speak.model.as_str(), model(&rt.state).as_str()), ("chatterbox", "zonos_small"));
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 192 credits"]);
        click(&mut rt, "generate");
        assert_eq!(rt.state.queue.items[0].away.as_ref().unwrap().model, "zonos_small");

        click(&mut rt, "where");
        click(&mut rt, "speak-where-here");
        assert_eq!(model(&rt.state), "chatterbox");
        click(&mut rt, "generate");
        assert_eq!(made(&rt.state), ["cloud", "here"]);
    }

    /// Else the press that chose a speed would choose it for something else.
    #[test]
    fn the_order_is_the_same_whichever_place_is_chosen() {
        let mut s = three_models(&format!("{}\n", one_part(20_000)).repeat(6));
        s.shell.zero_shot_vc = true;
        s.shell.voices[0].language = "de".into();
        s.speak.native_accent = true;
        set_language(&mut s, "en");
        for id in ["zonos", "dots", "chatterbox", "auto"] {
            s.speak.model = id.into();
            let orders = [false, true].map(|is_cloud| {
                read_in(&mut s, is_cloud);
                order(&s).unwrap()
            });
            assert_eq!(orders[0], orders[1], "{id}");
        }
        for row in &mut s.cloud.prices.as_mut().unwrap().rows {
            row.secs_per_unit = 0.05;
        }
        read_in(&mut s, false);
        pick_place(&mut s, Where::Cloud { tier: 2 });
        settle(&mut s);
        assert_eq!((s.speak.chooser.place(), toasts(&s).len()), (Where::Cloud { tier: 2 }, 0));
    }

    #[test]
    fn a_chosen_place_is_named_also_while_the_text_is_too_short_for_it() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(ready("Hello."));
        assert_eq!((said(&rt, "where"), said(&rt, "generate")), (vec!["Cloud".into()], vec!["Generate".into()]));
        assert!(said(&rt, "speak-not-here")[0].starts_with("The cloud takes a text of 2,000 characters or more."));
        click(&mut rt, "where");
        click(&mut rt, "speak-where-here");
        click(&mut rt, "generate");
        assert_eq!(made(&rt.state), ["here"]);
    }

    #[test]
    fn the_same_model_is_chosen_for_each_place() {
        let mut s = ready("Hello.");
        assert_eq!((s.speak.model.as_str(), s.speak.cloud_model.as_str()), ("zonos", "zonos"));
        s.speak.model_menu = true;
        pick_model(&mut s, "auto");
        assert_eq!((s.speak.model.as_str(), s.speak.cloud_model.as_str()), ("zonos", "auto"));
        read_in(&mut s, false);
        pick_model(&mut s, "voxcpm");
        assert_eq!((s.speak.model.as_str(), s.speak.cloud_model.as_str()), ("voxcpm", "auto"));
    }

    /// The cloud also has a dearer model, and one that reads English alone.
    fn three_models(text: &str) -> AppState {
        let mut s = small(text);
        let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
        for (model, per_million) in [("dots", 30_000), ("chatterbox", 90_000)] {
            let mut row = rows[0].clone();
            (row.model, row.per_million) = (model.into(), vec![per_million; 3]);
            rows.push(row);
        }
        s.speak.cloud_model = "auto".into();
        s
    }

    #[test]
    fn auto_in_the_cloud_takes_the_cheapest_of_the_clearest_and_names_it() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = three_models(&one_part(10_000));
        assert_eq!((model(&s).as_str(), reads(&s, "en").as_str()), ("auto", "zonos"));
        let zonos = s.shell.speech_models.iter_mut().find(|m| m.id == "zonos").unwrap();
        zonos.quality.insert("en".into(), "fair".into());
        assert_eq!(reads(&s, "en"), "dots");
        let mut rt = window(s);
        assert_eq!(said(&rt, "speak-model-chip"), ["Auto · dots.tts"]);
        click(&mut rt, "generate");
        let item = &rt.state.queue.items[0];
        assert_eq!((item.away.as_ref().unwrap().model.as_str(), &item.params["model"]), ("dots", &json!("dots")));
    }

    /// `quality` of the models that the cloud has besides ZONOS3-Small, the cheapest first.
    fn rated(quality: [Option<&str>; 3]) -> AppState {
        let mut s = three_models(&one_part(10_000));
        for (id, quality) in ["zonos", "dots", "chatterbox"].into_iter().zip(quality) {
            let model = s.shell.speech_models.iter_mut().find(|m| m.id == id).unwrap();
            match quality {
                Some(quality) => drop(model.quality.insert("en".into(), quality.into())),
                None => drop(model.quality.remove("en")),
            }
        }
        s
    }

    #[test]
    fn auto_in_the_cloud_takes_the_best_and_a_tested_model_before_an_untested_one() {
        let picks = |quality| voicemodels::cloud_auto(&rated(quality), "en").unwrap().to_owned();
        assert_eq!(picks([Some("fair"), Some("good"), Some("good")]), "dots", "the cheaper of the best");
        assert_eq!(picks([None, None, Some("weak")]), "chatterbox", "tested, though weak");
        let mut s = rated([None, None, None]);
        let cheapest = voicemodels::of_cloud(&s)[0].id().to_owned();
        assert_eq!(voicemodels::cloud_auto(&s, "en"), Some(cheapest.as_str()), "nothing is tested");
        s.shell.speech_models.clear();
        assert_eq!(voicemodels::cloud_auto(&s, "en"), Some("zonos_small"), "it is alone");
    }

    #[test]
    fn auto_in_the_cloud_also_takes_a_model_that_is_not_installed() {
        let mut s = rated([Some("fair"), None, Some("fair")]);
        let mut dots = s.shell.speech_models_missing[0].clone();
        (dots.id, dots.needs) = ("dots".into(), None);
        dots.quality.insert("en".into(), "good".into());
        s.shell.speech_models.retain(|m| m.id != "dots");
        s.shell.speech_models_missing.push(dots);
        assert_eq!(voicemodels::cloud_auto(&s, "en"), Some("dots"));
    }

    #[test]
    fn the_clouds_models_have_their_price_and_those_that_do_not_speak_the_language_say_so() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = three_models(&one_part(10_000));
        set_language(&mut s, "uk");
        s.speak.model_menu = true;
        assert_eq!(model_ids(&s, "uk"), ["auto", "zonos_small", "zonos", "dots", "chatterbox"]);
        let mut rt = window(s);
        assert!(
            said(&rt, "speak-model-dots").contains(&"300 credits".to_owned()),
            "{:?}",
            said(&rt, "speak-model-dots")
        );
        assert!(said(&rt, "speak-model-chatterbox").contains(&"Chatterbox does not speak Ukrainian.".to_owned()));
        assert!(said(&rt, "speak-model-dots").contains(&"53 languages, close to the voice".to_owned()));
        let _ = rt.try_click("speak-model-chatterbox");
        assert_eq!(rt.state.speak.cloud_model, "auto");
        click(&mut rt, "speak-model-dots");
        assert_eq!(rt.state.speak.cloud_model, "dots");
        rt.update(|s, _| {
            s.speak.cloud_model = "chatterbox".into();
            s.speak.text.edit = TextEdit::new("");
            s.speak.model_menu = true;
        });
        draw(&mut rt);
        assert!(said(&rt, "screen-Speak").contains(&"Chatterbox does not speak Ukrainian: Auto reads it.".to_owned()));
        assert!(said(&rt, "speak-model-dots").iter().any(|text| text.starts_with("from ")));
    }

    #[test]
    fn small_is_grayed_where_this_computer_cannot_run_it_and_very_heavy_where_it_can() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        const NEEDS: &str = "It needs Linux and an NVIDIA H100-class graphics card.";
        const UNFIT: &str = "Needs Linux and a very large graphics card.";
        let menu = |change: fn(&mut AppState)| {
            let mut s = small("Hello.");
            (s.speak.in_cloud, s.speak.model, s.speak.model_menu) = (false, "auto".into(), true);
            change(&mut s);
            let mut rt = window(s);
            let row = said(&rt, "speak-model-zonos_small");
            assert!(row.contains(&"Very heavy".to_owned()), "{row:?}");
            let _ = rt.try_click("speak-model-zonos_small");
            (row.last().unwrap().clone(), rt.state.speak.model)
        };
        assert_eq!(menu(|_| ()), (format!("{UNFIT} The cloud can run it."), "auto".into()));
        assert_eq!(menu(cloud::demo_closed), (UNFIT.into(), "auto".into()));
        let (said, _) = menu(|s| s.shell.speech_models_missing[0].fits = true);
        assert!(said.starts_with(NEEDS) && said.ends_with("The cloud is the better place for it."), "{said}");
        let (said, model) = menu(|s| {
            let mut installed = s.shell.speech_models[0].clone();
            installed.id = "zonos_small".into();
            s.shell.speech_models_missing.clear();
            s.shell.speech_models.push(installed);
        });
        assert!(said.starts_with(NEEDS) && model == "zonos_small", "installed, it can be picked: {said}");
    }

    #[test]
    fn a_saved_choice_that_this_computer_cannot_run_stays_and_says_why() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        const WHY: &str =
            "ZONOS3-Small cannot run on this computer: it needs Linux and an NVIDIA H100-class graphics card.";
        let saved = |text: &str, change: fn(&mut AppState)| {
            let mut s = small(text);
            (s.speak.in_cloud, s.speak.model) = (false, "zonos_small".into());
            change(&mut s);
            let mut rt = window(s);
            assert_eq!(said(&rt, "speak-model-chip"), ["ZONOS3-Small"]);
            let why = said(&rt, "speak-not-here").concat();
            click(&mut rt, "generate");
            assert!(rt.state.queue.items.is_empty() && rt.state.speak.model == "zonos_small");
            why
        };
        let text = one_part(56_000);
        assert_eq!(saved(&text, |_| ()), format!("{WHY} Send it to the cloud, or choose another model."));
        assert_eq!(saved(&text, cloud::demo_closed), format!("{WHY} Choose another model."));
    }

    #[test]
    fn the_switch_to_the_cloud_says_that_no_card_is_free_and_a_press_after_the_last_one_went_is_refused_once() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        const NONE: &str = "No graphics card is free right now. One often becomes free within minutes. The work then \
                            starts by itself. The credits are held when you send, and come back if it does not start.";
        let ready = |workers| {
            let mut s = ready(&one_part(56_000));
            s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
            cloud::demo_supply(&mut s, Some(Supply { workers, usual_s: None }));
            s
        };
        let mut rt = window(ready(0));
        assert_eq!(said(&rt, "speak-no-card"), [NONE], "no menu was opened");
        click(&mut rt, "generate");
        assert_eq!((rt.state.queue.items.len(), toasts(&rt.state).len()), (1, 0), "it was told");

        let mut rt = window(ready(3));
        assert!(said(&rt, "speak-no-card").is_empty());
        rt.update(|s, _| cloud::demo_supply(s, Some(Supply { workers: 0, usual_s: None })));
        draw(&mut rt);
        click(&mut rt, "generate");
        assert_eq!((rt.state.queue.items.len(), toasts(&rt.state)), (0, vec![t("cloud.no_card_now").as_str()]));
        assert!(rt.state.speak.chooser.choosing);
        click(&mut rt, "speak-where-cloud-0");
        click(&mut rt, "generate");
        assert_eq!(rt.state.queue.items.len(), 1);
    }

    #[test]
    fn a_sent_text_says_where_it_is_until_its_recording_is_there() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        use queue::Phase;
        let mut rt = window(chosen(&one_part(56_000)));
        let send = said(&rt, "generate").concat();
        assert!(send.starts_with("Send to the cloud · ") && !has(&rt, "sent") && !has(&rt, "speak-again"), "{send}");
        click(&mut rt, "generate");
        let id = rt.state.queue.items[0].id;
        let credits = rt.state.queue.items[0].away.as_ref().unwrap().credits;
        assert_eq!(said(&rt, "generate").concat(), format!("Send again · {} credits", grouped(credits.into())));
        assert_eq!(said(&rt, "speak-again"), [t("cloud.on_its_way")]);
        rt.update(|s, _| {
            let params = &mut s.queue.items[0].params;
            params["spoken"] = json!("what Normox read");
            params["spoken_pieces"] = json!([{ "text": "what", "was": "What" }]);
        });
        draw(&mut rt);
        assert!(has(&rt, "speak-again"));

        let held = format!("{} credits are held until it starts", grouped(credits.into()));
        let waits = format!("Waiting for a free graphics card · {held}");
        let states = [
            (Phase::Packing, "Getting ready", 0),
            (Phase::Sending, "Sending", 1),
            (Phase::Starting, waits.as_str(), 0),
            (Phase::Making, "Making · about 4\u{a0}min left", 1),
            (Phase::Fetching, "Fetching", 1),
            (Phase::Joining, "Putting it together", 0),
        ];
        for (phase, state, bars) in states {
            rt.update(|s, _| {
                s.queue.away_mut(id, |away| {
                    (away.phase, away.pct) = (phase, 0.4);
                    away.about_s = (phase == Phase::Making).then_some(240.0);
                });
                cloud::demo_no_card(s, id, None);
            });
            draw(&mut rt);
            assert_eq!(said(&rt, "sent-state"), [state]);
            let in_card = |path: &str| path.contains("/sent/") && path.ends_with("/bar");
            assert_eq!(rt.elements().iter().filter(|e| in_card(&e.path)).count(), bars, "{state}");
        }

        rt.update(|s, _| s.queue.failed(id, t("cloud.failed_no_card")));
        draw(&mut rt);
        assert_eq!(said(&rt, "sent-state"), [t("cloud.failed_no_card")]);
        assert!(said(&rt, "generate").concat().starts_with("Send to the cloud · ") && !has(&rt, "speak-again"));

        let (path, play) = ("/out/a.wav".into(), "/out/a.wav".into());
        let made = queue::Made { path, play, duration_s: 60.0, elapsed_s: None, personal: false, made_by: None };
        rt.update(|s, _| s.queue.done(id, made));
        draw(&mut rt);
        assert!(!has(&rt, "sent"));
    }

    #[test]
    fn the_line_of_a_sent_text_opens_it_in_the_queue_and_another_text_is_sent_as_new() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        click(&mut rt, "generate");
        rt.update(|s, _| s.speak.text.edit = TextEdit::new(one_part(55_000)));
        draw(&mut rt);
        assert!(said(&rt, "generate").concat().starts_with("Send to the cloud · ") && !has(&rt, "speak-again"));
        assert!(has(&rt, "sent"));
        rt.update(|s, _| s.settings.side = false);
        draw(&mut rt);
        assert!(has(&rt, "sent"), "the side panel is hidden");
        click(&mut rt, "sent");
        assert!(rt.state.screen == Screen::Queue && has(&rt, "queue-name") && !has(&rt, "queue-whole"));
    }

    #[test]
    fn a_text_that_pays_mostly_for_the_start_says_so_beside_the_button() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(only_cloud(&one_part(5_000)));
        let dear = "Expensive for such a short text: starting the machine alone costs 63 credits. It pays off from about \
                    36\u{a0}min of speech.";
        assert_eq!(said(&rt, "speak-dear"), [dear]);
        rt.update(|s, _| s.speak.text.edit = TextEdit::new(one_part(28_000)));
        draw(&mut rt);
        assert_eq!(rt.state.speak.chooser.place(), Where::Cloud { tier: 0 });
        assert!(said(&rt, "speak-dear").is_empty());
    }

    #[test]
    fn the_fastest_speed_that_costs_little_more_is_chosen_by_itself() {
        let text = format!("{}\n", one_part(20_000)).repeat(6);
        for (base, tier) in [([100, 300, 500], 0), ([100, 110, 500], 1), ([100, 110, 120], 2)] {
            let mut s = only_cloud(&text);
            let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
            let row = rows.iter_mut().find(|row| row.model == "zonos_small").unwrap();
            let mut told = json!(*row);
            (told["base"], told["per_million"]) = (json!(base), json!([1_000, 1_000, 1_000]));
            told["secs_per_unit"] = json!(0.05);
            *row = serde_json::from_value(told).unwrap();
            settle(&mut s);
            assert_eq!(s.speak.chooser.place(), Where::Cloud { tier }, "{base:?}");
        }
    }

    #[test]
    fn this_computer_cannot_be_chosen_where_it_has_no_model_and_says_why() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(only_cloud(&one_part(56_000)));
        click(&mut rt, "where");
        let here = said(&rt, "speak-where-here");
        assert!(here[1].starts_with("No model installed on this computer may read"), "{here:?}");
        let _ = rt.try_click("speak-where-here");
        draw(&mut rt);
        assert_eq!(rt.state.speak.chooser.place(), Where::Cloud { tier: 0 });
    }

    #[test]
    fn the_cloud_reads_also_when_no_model_at_all_is_installed() {
        let mut s = small(&one_part(56_000));
        s.shell.speech_models.clear();
        choose(&mut s, Where::Cloud { tier: 0 });
        generate(&mut s);
        assert_eq!((made(&s), s.queue.items[0].away.as_ref().unwrap().model.as_str()), (vec!["cloud"], "zonos_small"));
    }

    /// Commercial mode leaves out the only installed model.
    fn only_cloud(text: &str) -> AppState {
        let mut s = small(text);
        (s.speak.in_cloud, s.speak.model) = (false, "auto".into());
        s.shell.speech_models.clear();
        s
    }

    #[test]
    fn where_only_the_cloud_can_read_it_is_chosen_without_a_press() {
        let mut s = only_cloud("Hello.");
        s.speak.cloud_model = "auto".into();
        assert_eq!((model(&s).as_str(), reads(&s, "en").as_str()), ("auto", "zonos_small"));
        cloud::demo_closed(&mut s);
        assert_eq!((model(&s).as_str(), reads(&s, "en").as_str()), ("auto", "auto"));
        let mut s = only_cloud("Hello.");
        demo_models(&mut s);
        assert!(voicemodels::in_cloud(&s, "en").is_none(), "a model is installed");
    }

    #[test]
    fn where_only_the_cloud_can_read_one_press_sends_the_text() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(only_cloud(&one_part(56_000)));
        assert_eq!(rt.state.speak.chooser.place(), Where::Cloud { tier: 0 });
        assert!(said(&rt, "generate")[0].starts_with("Send to the cloud"), "{:?}", said(&rt, "generate"));
        click(&mut rt, "generate");
        assert_eq!(made(&rt.state), ["cloud"]);
        assert_eq!(rt.state.queue.items[0].away.as_ref().unwrap().model, "zonos_small");
    }

    #[test]
    fn where_only_the_cloud_can_read_an_edit_keeps_the_cloud_and_a_short_text_says_why_not() {
        let mut s = only_cloud(&one_part(56_000));
        settle(&mut s);
        s.speak.text.edit = TextEdit::new(one_part(58_000));
        settle(&mut s);
        assert_eq!((s.speak.chooser.place(), toasts(&s).len()), (Where::Cloud { tier: 0 }, 0));
        s.speak.text.edit = TextEdit::new("Hello.");
        settle(&mut s);
        let why = "The cloud takes a text of 2,000 characters or more. Write or paste a longer one.";
        assert_eq!(s.speak.chooser.place(), Where::Here);
        assert_eq!(s.speak.chooser.why_not_here(&s, order).as_deref(), Some(why));
    }

    #[test]
    fn a_waiting_item_whose_model_is_not_installed_holds_nothing_up() {
        let mut s = typed("Hello.");
        generate(&mut s);
        generate(&mut s);
        let first = s.queue.items[0].id;
        s.queue.items[0].params["model"] = "zonos_small".into();
        voicemodels::demo_missing(&mut s);
        assert!(queue::pump(&mut s));
        let (method, params) = &s.shell.asked.as_ref().unwrap()[0];
        assert_eq!((method.as_str(), &params["model"]), ("tts.generate", &"zonos".into()));
        assert_eq!(s.queue.get(first).unwrap().status, queue::Status::Waiting);
    }

    #[test]
    fn an_item_that_is_made_again_waits_while_its_model_is_not_installed() {
        type Again = fn(&mut AppState, u64);
        let again: [(bool, Again); 3] =
            [(false, queue::retry), (false, |s, _| queue::retry_failed(s)), (true, |s, id| queue::make_here(s, id))];
        for (n, (was_in_cloud, again)) in again.into_iter().enumerate() {
            let mut s = small(&one_part(56_000));
            if was_in_cloud {
                choose(&mut s, Where::Cloud { tier: 0 });
            } else {
                s.speak.in_cloud = false;
            }
            generate(&mut s);
            let id = s.queue.items[0].id;
            assert_eq!(made(&s), [if was_in_cloud { "cloud" } else { "here" }], "{n}");
            s.queue.items[0].params["model"] = "zonos_small".into();
            s.queue.items[0].status = queue::Status::Failed;
            again(&mut s, id);
            assert_eq!((made(&s), s.queue.items[0].status), (vec!["here"], queue::Status::Waiting), "{n}");
            assert!(!queue::pump(&mut s) && s.shell.asked.as_ref().unwrap().is_empty(), "{n}");
            s.queue.items[0].params["model"] = "zonos".into();
            assert!(queue::pump(&mut s), "{n}: with an installed model it is made");
        }
    }

    #[test]
    fn a_model_that_can_be_picked_stands_before_the_grayed_ones() {
        let mut s = small("Hello.");
        assert_eq!(offered_models(&s, false).last().unwrap(), "zonos_small", "this computer cannot run it");
        s.shell.speech_models_missing[0].fits = true;
        assert_eq!(offered_models(&s, false).iter().rev().take(2).collect::<Vec<_>>(), ["omnivoice", "zonos_small"]);
        license::demo_none(&mut s);
        assert_eq!(offered_models(&s, false).last().unwrap(), "zonos_small");
    }

    #[test]
    fn the_languages_of_a_chosen_model_that_is_not_installed_are_offered() {
        let s = small("Hello.");
        assert_eq!(model_languages(&s).unwrap(), ["ar", "de", "en", "pl", "uk"]);
        assert_eq!(model(&s), "zonos_small");
    }

    /// The engine refuses Auto for a language that no model lists under Auto.
    #[test]
    fn a_language_that_only_the_chosen_model_speaks_is_never_sent_with_auto() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = small(&one_part(56_000));
        s.shell.speech_models_missing[0].languages.push("cy".into());
        set_language(&mut s, "cy");
        assert_eq!(cloud_job(&s).unwrap().1.model, "zonos_small");
        assert_eq!((model(&s), reads(&s, "cy")), ("zonos_small".into(), "zonos_small".into()));

        let mut installed = s.shell.speech_models[0].clone();
        (installed.id, installed.languages, installed.auto) = ("zonos_small".into(), vec!["cy".into()], Vec::new());
        s.shell.speech_models_missing.clear();
        s.shell.speech_models.push(installed);
        (s.speak.in_cloud, s.speak.model) = (false, "zonos_small".into());
        generate(&mut s);
        assert_eq!((made(&s), &s.queue.items[0].params["model"]), (vec!["here"], &"zonos_small".into()));
    }

    #[test]
    fn the_menu_advises_a_longer_text_while_the_start_is_most_of_the_price() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (n, advises) in [(3_000, true), (200_000, false)] {
            let mut s = small(&one_part(n));
            s.speak.chooser.choosing = true;
            assert_eq!(has(&window(s), "speak-where-longer"), advises, "{n} characters");
        }
    }

    #[test]
    fn a_text_of_several_parts_is_sold_for_the_credits_on_its_button() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // Three parts of 2,340: at the second speed each alone would be 94 credits, so 282.
        for (tier, credits) in [(0, 141), (1, 281)] {
            let mut s = ready(&format!("{}\n", one_part(2_339)).repeat(3));
            s.cloud.prices.as_mut().unwrap().rows[0].secs_per_unit = 0.05;
            s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
            pick_place(&mut s, Where::Cloud { tier });
            let mut rt = window(s);
            let (_, draft) = cloud_job(&rt.state).unwrap();
            let offers = cloud::offers(&rt.state, draft.recipe.kind, &draft.model, &draft.parts);
            assert_eq!(said(&rt, "generate"), [format!("Send to the cloud · {credits} credits")]);
            click(&mut rt, "generate");
            let away = rt.state.queue.items[0].away.as_ref().unwrap();
            assert_eq!((away.parts, away.tier, away.credits), (3, tier, credits));
            assert_eq!(offers.iter().find(|offer| offer.tier == tier).unwrap().credits, away.credits);
            assert_ne!(rt.state.speak.chooser.place(), Where::Here);
        }
    }

    #[test]
    fn a_text_too_long_for_the_cloud_has_the_reason_in_the_menu_and_asks_nothing() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for prices in [true, false] {
            let menu = |n: usize| {
                let mut s = ready(&one_part(n));
                if !prices {
                    s.cloud.prices = None;
                }
                let mut rt = window(s);
                click(&mut rt, "where");
                assert!(has(&rt, "speak-where-here"));
                rt
            };
            let rt = menu(58_434);
            assert_eq!((said(&rt, "speak-where-cloud-0").len() > 1, rt.state.cloud.asked > 0), (prices, true));
            assert!(!has(&rt, "speak-where-note"));
            let mut rt = menu(58_435);
            assert_eq!((said(&rt, "speak-where-cloud-0").len() > 1, rt.state.cloud.asked), (false, 0));
            assert_eq!(said(&rt, "speak-where-note"), ["This is too large for the cloud."]);
            press(&mut rt, 1);
            assert!(rt.state.queue.items.is_empty());
            rt.update(|s, _| (s.speak.in_cloud, s.speak.chooser.choosing) = (false, false));
            draw(&mut rt);
            click(&mut rt, "generate");
            assert_eq!((made(&rt.state), rt.state.cloud.asked), (vec!["here"], 0));
        }
    }

    #[test]
    fn a_text_that_grew_past_the_limit_is_not_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for drawn in [false, true] {
            let mut rt = window(chosen(&one_part(58_434)));
            assert_eq!(said(&rt, "generate"), ["Send to the cloud · 1,169 credits"]);
            rt.update(|s, _| {
                s.speak.text.edit = TextEdit::new(one_part(58_435));
                shell::settle(s, &mut Tx::default());
            });
            if drawn {
                draw_once(&mut rt);
                assert_eq!(said(&rt, "generate"), ["Generate"]);
            }
            press(&mut rt, 1);
            assert!(rt.state.queue.items.is_empty(), "{drawn}");
            assert_eq!((rt.state.speak.chooser.place(), rt.state.cloud.asked), (Where::Here, 0));
        }
        let mut s = chosen(&one_part(58_434));
        s.speak.text.edit = TextEdit::new(one_part(58_435));
        generate(&mut s);
        assert!(s.queue.items.is_empty(), "before the place followed the text");
        assert_eq!(
            (toasts(&s), s.speak.chooser.choosing, s.cloud.asked),
            (vec!["This is too large for the cloud."], true, 0)
        );
    }

    #[test]
    fn what_speak_sends_is_a_row_in_the_queue_tab() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        click(&mut rt, "generate");
        let id = rt.state.queue.items[0].id;
        rt.update(|s, _| shell::set_screen(s, Screen::Queue));
        draw(&mut rt);
        let texts: Vec<_> = rt.elements().into_iter().filter_map(|e| e.text).collect();
        assert!(texts.iter().any(|text| text == "In the cloud"), "{texts:?}");
        assert!(texts.iter().any(|text| text.contains("Getting ready")), "{texts:?}");
        assert_eq!(said(&rt, &format!("queue-cloud-credits-{id}")), ["1,120 credits"]);
        assert!(has(&rt, &format!("queue-cloud-cancel-{id}")));
    }

    #[test]
    fn a_price_the_server_refused_takes_the_next_choice_back() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for screen in [Screen::Speak, Screen::Queue] {
            let mut rt = window(chosen(&one_part(56_000)));
            click(&mut rt, "generate");
            rt.update(|s, _| pick_place(s, Where::Cloud { tier: 0 }));
            draw(&mut rt);
            rt.update(move |s, _| shell::set_screen(s, screen));
            draw(&mut rt);
            rt.update(|s, _| cloud::demo_repriced(s));
            draw(&mut rt);
            assert_eq!((rt.state.speak.chooser.place(), made(&rt.state)), (Where::Here, vec!["cloud"]));
            rt.update(|s, _| shell::set_screen(s, Screen::Speak));
            draw(&mut rt);
            assert_eq!(said(&rt, "generate"), ["Generate"]);
        }
    }

    #[test]
    fn what_generate_refuses_or_asks_comes_before_the_consent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (change, question) in [
            ((|s| s.speak.text.edit = TextEdit::new("  ")) as fn(&mut AppState), false),
            (|s| s.shell.active_voice = None, false),
            (|s| s.shell.voices[0].not_commercial = true, false),
            (|s| s.shell.voices[0].origin_unknown = true, true),
        ] {
            let mut s = chosen(&one_part(56_000));
            s.settings.cloud_consent.clear();
            change(&mut s);
            generate(&mut s);
            assert!(s.queue.items.is_empty());
            let rt = window(s);
            assert_eq!((has(&rt, "cloud-consent"), has(&rt, "license-origin-yes")), (false, question));
        }
    }

    fn asking() -> Runtime<AppState> {
        let mut s = chosen(&one_part(56_000));
        s.settings.cloud_consent.clear();
        let mut rt = window(s);
        click(&mut rt, "generate");
        assert!(has(&rt, "cloud-consent"));
        assert!(rt.state.queue.items.is_empty());
        rt
    }

    #[test]
    fn the_first_cloud_generate_asks_before_anything_is_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = asking();
        let texts = said(&rt, "cloud-consent");
        assert_eq!(texts[0], "Send this to the cloud?");
        assert!(texts[1].contains("or after 7 days."), "{texts:?}");
        assert_eq!(texts[2], "1,120 credits");
        click(&mut rt, "cloud-consent-yes");
        assert!(!has(&rt, "cloud-consent"));
        assert_eq!((rt.state.queue.items.len(), rt.state.settings.agreed_to(cloud::Kind::Speak)), (1, Some(1)));
    }

    #[test]
    fn no_escape_and_a_click_outside_add_nothing_and_keep_the_text() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for close in [
            (|rt| rt.click("cloud-consent-no")) as fn(&mut Runtime<AppState>),
            |rt| {
                rt.key(KeyEvent { key: Key::Escape, mods: Default::default() });
            },
            |rt| {
                rt.pointer_move(20.0, 600.0);
                rt.pointer_down(20.0, 600.0);
                rt.pointer_up(20.0, 600.0);
            },
        ] {
            let mut rt = asking();
            close(&mut rt);
            draw(&mut rt);
            assert!(!has(&rt, "cloud-consent"));
            assert!(rt.state.queue.items.is_empty());
            assert_eq!(rt.state.settings.agreed_to(cloud::Kind::Speak), None);
            assert_eq!(rt.state.speak.text.edit.text, one_part(56_000));
        }
    }

    #[test]
    fn a_yes_checks_everything_again() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (change, toast) in [
            ((|s| s.shell.voices[0].not_commercial = true) as fn(&mut AppState), t("license.choose_voice")),
            (raise_the_price, PRICE_CHANGED.to_owned()),
            (|s| s.cloud.prices = None, PRICE_CHANGED.to_owned()),
        ] {
            let mut rt = asking();
            rt.update(|s, _| change(s));
            draw(&mut rt);
            click(&mut rt, "cloud-consent-yes");
            assert!(rt.state.queue.items.is_empty());
            assert_eq!(toasts(&rt.state), [toast.as_str()]);
        }
        let mut rt = asking();
        rt.update(|s, _| s.cloud.prices.as_mut().unwrap().consent = 2);
        click(&mut rt, "cloud-consent-yes");
        assert!(rt.state.queue.items.is_empty());
        assert!(has(&rt, "cloud-consent"), "the text changed while it was read");
    }

    #[test]
    fn a_click_after_the_price_changed_sends_nothing_and_opens_the_menu() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        rt.update(|s, _| raise_the_price(s));
        rt.click("generate");
        draw(&mut rt);
        assert!(rt.state.queue.items.is_empty());
        assert_eq!(toasts(&rt.state), [PRICE_CHANGED]);
        assert_eq!((rt.state.speak.chooser.place(), rt.state.speak.chooser.choosing), (Where::Cloud { tier: 0 }, true));
        assert_eq!(said(&rt, "speak-where-cloud-0")[1], "1,680 credits");
    }

    #[test]
    fn without_prices_a_click_sends_nothing_and_asks_for_them() {
        let mut s = chosen(&one_part(56_000));
        let asked = s.cloud.asked;
        s.cloud.prices = None;
        generate(&mut s);
        assert!(s.queue.items.is_empty());
        assert_eq!((toasts(&s), s.cloud.asked), (vec![PRICE_CHANGED], asked + 1));
        assert_eq!((s.speak.chooser.place(), s.speak.chooser.choosing), (Where::Here, true));
    }

    fn unpriced(text: &str) -> AppState {
        let mut s = ready(text);
        s.cloud.prices = None;
        s
    }

    #[test]
    fn the_prices_are_asked_for_once_however_often_the_text_changes() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(unpriced(&one_part(56_000)));
        assert!(rt.state.cloud.asked > 0);
        rt.update(|s, _| {
            cloud::demo_asked(s);
            s.cloud.asked = 0;
        });
        for n in 0..100 {
            rt.update(|s, _| s.speak.text.edit = TextEdit::new(one_part(56_000 + n)));
            draw_once(&mut rt);
        }
        assert_eq!(rt.state.cloud.asked, 0);
        click(&mut rt, "where");
        assert_eq!((rt.state.cloud.asked, rt.state.speak.chooser.choosing), (1, true));
        draw(&mut rt);
        assert_eq!(rt.state.cloud.asked, 1);
    }

    #[test]
    fn where_the_cloud_is_not_offered_nothing_is_asked() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (change, has_place, items) in [
            ((|s| license::demo(s, true, false)) as fn(&mut AppState), true, vec!["here"]),
            (cloud::demo_closed, false, vec!["here"]),
            (|s| s.speak.text.edit = TextEdit::new(one_part(1_999)), true, vec![]),
        ] {
            let mut s = unpriced(&one_part(56_000));
            change(&mut s);
            let mut rt = window(s);
            assert_eq!(has(&rt, "where"), has_place);
            press(&mut rt, 1);
            draw(&mut rt);
            assert_eq!((rt.state.cloud.asked, made(&rt.state)), (0, items));
        }
    }

    #[test]
    fn the_menu_waits_for_the_prices_and_then_lists_them() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(unpriced(&one_part(56_000)));
        click(&mut rt, "where");
        rt.update(|s, _| cloud::demo_asked(s));
        draw(&mut rt);
        assert_eq!(said(&rt, "speak-where-note"), ["Asking the cloud…"]);
        rt.update(|s, _| cloud::demo(s));
        draw(&mut rt);
        assert!(said(&rt, "speak-where-cloud-0").len() > 1 && !has(&rt, "speak-where-note"));
    }

    #[test]
    fn the_menu_stays_open_when_the_prices_are_asked_for_again() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        click(&mut rt, "where");
        rt.update(|s, _| {
            s.cloud.prices = None;
            cloud::demo_asked(s);
        });
        draw(&mut rt);
        assert_eq!(said(&rt, "speak-where-note"), ["Asking the cloud…"]);
        assert_eq!(rt.state.speak.chooser.place(), Where::Here);
    }

    #[test]
    fn a_double_press_on_send_sends_once_and_makes_nothing_here() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for with_frame in [false, true] {
            let mut rt = window(chosen(&one_part(56_000)));
            draw(&mut rt);
            press(&mut rt, if with_frame { 1 } else { 2 });
            if with_frame {
                press(&mut rt, 1);
            }
            assert_eq!(made(&rt.state), ["cloud"], "{with_frame}");
            draw(&mut rt);
            press(&mut rt, 1);
            assert_eq!(made(&rt.state), ["cloud", "cloud"], "{with_frame}");
        }
    }

    #[test]
    fn a_double_press_that_is_refused_makes_nothing_here() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for with_frame in [false, true] {
            let mut rt = window(chosen(&one_part(56_000)));
            rt.update(|s, _| s.cloud.balance = Some(5));
            draw(&mut rt);
            press(&mut rt, if with_frame { 1 } else { 2 });
            if with_frame {
                rt.update(|s, _| s.speak.chooser.choosing = false);
                press(&mut rt, 1);
            }
            assert!(rt.state.queue.items.is_empty(), "{with_frame}");
            assert_eq!(toasts(&rt.state), ["Not enough credits: you have 5."]);
            rt.update(|s, _| s.speak.chooser.choosing = false);
            draw(&mut rt);
            press(&mut rt, 1);
            assert!(rt.state.queue.items.is_empty(), "{with_frame}");
            rt.update(|s, _| (s.speak.in_cloud, s.speak.chooser.choosing) = (false, false));
            draw(&mut rt);
            press(&mut rt, 1);
            assert_eq!(made(&rt.state), ["here"], "{with_frame}");
        }
    }

    #[test]
    fn a_double_press_leaves_the_consent_open() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for again in [
            (|rt| press(rt, 1)) as fn(&mut Runtime<AppState>),
            |rt| {
                rt.pointer_move(20.0, 600.0);
                rt.pointer_down(20.0, 600.0);
                rt.pointer_up(20.0, 600.0);
            },
            |rt| rt.key(KeyEvent { key: Key::Escape, mods: Default::default() }),
        ] {
            let mut s = chosen(&one_part(56_000));
            s.settings.cloud_consent.clear();
            let mut rt = window(s);
            draw(&mut rt);
            press(&mut rt, 1);
            again(&mut rt);
            draw_once(&mut rt);
            assert!(has(&rt, "cloud-consent"));
            draw(&mut rt);
            rt.key(KeyEvent { key: Key::Escape, mods: Default::default() });
            draw(&mut rt);
            assert!(!has(&rt, "cloud-consent"));
            assert!(rt.state.queue.items.is_empty());
        }
    }

    #[test]
    fn a_held_shortcut_adds_one_item() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let enter = || KeyEvent { key: Key::Enter, mods: rune::Mods { cmd: true, ..Default::default() } };
        let refused: fn(&mut AppState) = |s| s.cloud.balance = Some(5);
        let long = || chosen(&one_part(56_000));
        let short: fn(&mut AppState) = |s| *s = typed("Hello.");
        let sent: fn(&mut AppState) = |_| {};
        for (change, items) in [(short, vec!["here"]), (sent, vec!["cloud"]), (refused, vec![])] {
            for focused in [true, false] {
                let mut s = long();
                change(&mut s);
                s.speak.text.edit.focused = focused;
                let mut rt = window(s);
                rt.on_key = Some(crate::ui::on_key);
                rt.key(enter());
                for _ in 0..40 {
                    rt.frame(0.05);
                    rt.update(|s, _| s.speak.chooser.choosing = false);
                    rt.repeat_key(enter());
                }
                draw(&mut rt);
                assert_eq!(made(&rt.state), items, "focused: {focused}");
            }
        }
    }

    #[test]
    fn a_double_press_does_not_agree_to_the_consent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = chosen(&one_part(56_000));
        s.settings.cloud_consent.clear();
        let mut rt = window(s);
        press(&mut rt, 1);
        rt.click("cloud-consent-yes");
        draw_once(&mut rt);
        assert!(has(&rt, "cloud-consent"));
        assert_eq!((made(&rt.state), rt.state.settings.agreed_to(cloud::Kind::Speak)), (vec![], None));
        draw(&mut rt);
        click(&mut rt, "cloud-consent-yes");
        assert_eq!((made(&rt.state), rt.state.settings.agreed_to(cloud::Kind::Speak)), (vec!["cloud"], Some(1)));
    }

    #[test]
    fn a_press_on_stop_as_the_item_ends_makes_nothing_here_either() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = busy();
        rt.update(|s, _| s.speak.in_cloud = false);
        draw(&mut rt);
        let [x, y, w, h] = rect(&rt, "stop");
        rt.update(|s, _| s.speak.gen_ = Gen::Idle);
        draw_once(&mut rt);
        click_at(&mut rt, [x + w / 2.0, y + h / 2.0]);
        draw_once(&mut rt);
        assert!(rt.state.queue.items.is_empty());
        draw(&mut rt);
        click_at(&mut rt, [x + w / 2.0, y + h / 2.0]);
        draw_once(&mut rt);
        assert_eq!(made(&rt.state), ["here"], "the button is there");
    }

    #[test]
    fn what_changed_before_the_click_at_the_same_price_is_not_sent() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&mut AppState);
        let changes: [(&str, Change); 6] = [
            ("voice", |s| crate::ui::voices::select(s, "pro")),
            ("model", |s| s.speak.cloud_model = "chatterbox".into()),
            ("language", |s| set_language(s, "de")),
            ("expressiveness", |s| s.speak.expressiveness = 0.5),
            ("speed", |s| s.speak.speed = 1.1),
            ("text", |s| s.speak.text.edit = TextEdit::new(one_part(56_000).replace('b', "z"))),
        ];
        for (what, change) in changes {
            for drawn in [false, true] {
                let mut s = chosen(&one_part(56_000));
                let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
                rows.insert(1, rows[0].clone());
                rows[1].model = "chatterbox".into();
                let mut rt = window(s);
                let before = order(&rt.state).unwrap();
                rt.update(|s, _| {
                    change(s);
                    shell::settle(s, &mut Tx::default());
                });
                let after = order(&rt.state).unwrap();
                assert_eq!((before != after, before.parts()), (true, after.parts()), "{what}");
                if drawn {
                    draw_once(&mut rt);
                }
                press(&mut rt, 1);
                let said = if drawn { vec![] } else { vec![ORDER_CHANGED] };
                assert_eq!((made(&rt.state), toasts(&rt.state)), (vec![], said), "{what} {drawn}");
                rt.update(|s, _| s.speak.chooser.choosing = false);
                draw(&mut rt);
                click(&mut rt, "generate");
                assert_eq!(made(&rt.state), ["cloud"], "{what}: pressed again");
            }
        }
    }

    #[test]
    fn without_the_cloud_no_press_is_ignored() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(typed("Hello."));
        press(&mut rt, 2);
        press(&mut rt, 1);
        assert_eq!(made(&rt.state), ["here"; 3]);
    }

    #[test]
    fn a_row_of_the_queue_asks_for_what_the_screen_would_have_sent() {
        let mut s = chosen(&one_part(56_000));
        let (_, by_screen) = cloud_job(&s).unwrap();
        let (new, _) = request(&s, false).unwrap();
        let id = queue::add(&mut s, new);
        s.speak.text.edit = TextEdit::new("something else");
        let item = s.queue.get(id).unwrap();
        let by_row = queue::to_cloud::draft(&s, item, &by_screen.model).unwrap();
        assert_eq!((by_row.recipe, by_row.parts), (by_screen.recipe, by_screen.parts));
    }

    #[test]
    fn a_send_is_not_said_before_the_server_has_answered() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        draw(&mut rt);
        press(&mut rt, 1);
        assert_eq!((made(&rt.state), toasts(&rt.state)), (vec!["cloud"], vec![]));
    }

    #[test]
    fn a_model_that_changed_before_the_click_does_not_spend_more_than_was_shown() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let dearer = |s: &mut AppState| {
            let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
            rows.insert(1, rows[0].clone());
            (rows[1].model, rows[1].per_million) = ("chatterbox".into(), vec![80_000; 3]);
        };
        let change = |s: &mut AppState| {
            s.speak.cloud_model = "chatterbox".into();
            shell::settle(s, &mut Tx::default());
        };
        let mut s = chosen(&one_part(56_000));
        dearer(&mut s);
        let mut rt = window(s);
        draw(&mut rt);
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 1,120 credits"]);
        rt.update(|s, _| {
            change(s);
            generate(s);
        });
        assert!(rt.state.queue.items.is_empty());
        assert_eq!(toasts(&rt.state), [ORDER_CHANGED]);
        draw(&mut rt);
        click(&mut rt, "speak-where-cloud-0");
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 4,480 credits"]);
        press(&mut rt, 1);
        assert_eq!(rt.state.queue.items[0].away.as_ref().unwrap().credits, 4_480);
    }

    /// This computer makes an item, and the cloud is chosen for the text.
    fn busy() -> Runtime<AppState> {
        let mut s = chosen(&one_part(56_000));
        making(&mut s, 1, &[]);
        let mut rt = window(s);
        rt.update(|_, _| ());
        draw(&mut rt);
        assert_eq!(rt.state.speak.chooser.place(), Where::Cloud { tier: 0 });
        rt
    }

    fn rect(rt: &Runtime<AppState>, key: &str) -> [f32; 4] {
        rt.elements().iter().find(|e| e.path.ends_with(&format!("/{key}"))).unwrap_or_else(|| panic!("no {key}")).rect
    }

    fn click_at(rt: &mut Runtime<AppState>, [x, y]: [f32; 2]) {
        rt.pointer_move(x, y);
        rt.pointer_down(x, y);
        rt.pointer_up(x, y);
    }

    #[test]
    fn while_this_computer_is_busy_the_text_can_go_to_the_cloud() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = busy();
        assert_eq!(said(&rt, "where"), ["Cloud · 1,120 credits"]);
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 1,120 credits"]);
        assert!(!has(&rt, "add-to-queue"), "one button, and it says where");
        click(&mut rt, "generate");
        assert_eq!(made(&rt.state), ["cloud"]);
        rt.update(|_, _| ());
        draw(&mut rt);
        assert!(rt.state.speak.is_generating() && has(&rt, "stop"));
        assert!(has(&rt, "generate") && !has(&rt, "add-to-queue"));
        rt.update(|s, _| s.speak.in_cloud = false);
        draw(&mut rt);
        assert_eq!((said(&rt, "where"), has(&rt, "generate")), (vec!["This computer".to_owned()], false));
        click(&mut rt, "add-to-queue");
        assert_eq!(made(&rt.state), ["cloud", "here"]);
    }

    #[test]
    fn a_press_on_stop_as_the_item_ends_sends_and_makes_nothing() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for drawn in [false, true] {
            let mut rt = busy();
            let [x, y, w, h] = rect(&rt, "stop");
            rt.update(|s, _| {
                s.speak.gen_ = Gen::Idle;
                shell::settle(s, &mut Tx::default());
            });
            if drawn {
                draw_once(&mut rt);
                assert_eq!(said(&rt, "generate"), ["Generate"]);
            }
            click_at(&mut rt, [x + w / 2.0, y + h / 2.0]);
            draw_once(&mut rt);
            assert!(rt.state.queue.items.is_empty(), "{drawn}");
        }
    }

    #[test]
    fn a_choice_does_not_outlive_the_bar_it_was_made_in() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        rt.update(|s, _| {
            making(s, 1, &[]);
            shell::settle(s, &mut Tx::default());
            generate(s);
        });
        draw_once(&mut rt);
        assert!(rt.state.queue.items.is_empty());
        assert_eq!(rt.state.speak.chooser.place(), Where::Here);
    }

    #[test]
    fn the_next_item_leaves_the_choice_and_the_open_menu() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = busy();
        click(&mut rt, "where");
        rt.update(|s, _| {
            s.speak.gen_ = Gen::Idle;
            settle(s);
            making(s, 2, &[]);
            shell::settle(s, &mut Tx::default());
        });
        draw(&mut rt);
        assert!(has(&rt, "speak-where-menu"));
        assert_eq!((rt.state.speak.chooser.place(), rt.state.speak.chooser.choosing), (Where::Cloud { tier: 0 }, true));
    }

    #[test]
    fn an_item_that_ends_under_the_consent_does_not_turn_yes_into_a_local_item() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (key, items) in [("cloud-consent-yes", vec!["cloud"]), ("cloud-consent-no", vec![])] {
            let mut rt = busy();
            rt.update(|s, _| s.settings.cloud_consent.clear());
            click(&mut rt, "generate");
            rt.update(|s, _| s.speak.gen_ = Gen::Idle);
            draw(&mut rt);
            click(&mut rt, key);
            assert_eq!(made(&rt.state), items);
        }
    }

    #[test]
    fn stop_stays_where_it_is_and_the_send_button_is_above_it() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for lang in Lang::ALL {
            for size in [(1040.0, 620.0), (1040.0, 700.0)] {
                let bar = |place: Where| {
                    let mut s = AppState::default();
                    scene_where_busy(&mut s);
                    s.speak.in_cloud = place != Where::Here;
                    pick_place(&mut s, place);
                    set_for_thread(lang);
                    let fonts = [crate::NOTO_REGULAR, crate::NOTO_BOLD];
                    let text = rune::text::TextSystem::new(&fonts, ("Noto Sans", "Noto Sans"));
                    let mut rt = Runtime::with_text(s, crate::ui::view, size, Env::new(true, 1.0), text);
                    draw(&mut rt);
                    rt
                };
                let (here, cloud) = (bar(Where::Here), bar(Where::Cloud { tier: 1 }));
                let (stop, send) = (rect(&cloud, "stop"), rect(&cloud, "generate"));
                assert_eq!(rect(&here, "stop"), stop, "{lang:?} {size:?}");
                assert!(send[1] + send[3] <= stop[1], "{lang:?} {size:?}: {send:?} {stop:?}");
            }
        }
    }

    #[test]
    fn the_hint_does_not_call_a_send_generating() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let hints = |s| said(&window(s), "bar-idle").into_iter().filter(|text| text.contains("Ctrl+Enter")).count();
        assert_eq!(hints(ready_here(&one_part(56_000))), 1);
        assert_eq!(hints(chosen(&one_part(56_000))), 0);
    }

    #[test]
    fn what_is_gone_at_the_click_sends_nothing() {
        type Change = fn(&mut AppState);
        let cases: [(Change, &str); 2] = [
            (|s| license::demo(s, true, false), "The cloud works in Commercial mode only."),
            (|s| s.cloud.prices.as_mut().unwrap().rows.clear(), &t("cloud.no_model")),
        ];
        for (change, why) in cases {
            let mut s = chosen(&one_part(56_000));
            change(&mut s);
            generate(&mut s);
            assert!(s.queue.items.is_empty());
            assert_eq!((toasts(&s), s.speak.chooser.place()), (vec![why], Where::Here));
        }
        let mut s = ready(&format!("{}\n", one_part(6_999)).repeat(8));
        s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
        pick_place(&mut s, Where::Cloud { tier: 2 });
        seen(&mut s);
        s.speak.text.edit = TextEdit::new(one_part(56_000));
        generate(&mut s);
        assert!(s.queue.items.is_empty(), "one part has one speed");
        assert_eq!((toasts(&s), s.speak.chooser.place()), (vec![ORDER_CHANGED], Where::Here));
    }

    #[test]
    fn a_balance_that_is_not_known_leaves_it_to_the_server() {
        let mut s = chosen(&one_part(56_000));
        s.cloud.balance = None;
        generate(&mut s);
        assert_eq!(made(&s), ["cloud"]);
    }

    #[test]
    fn a_text_that_is_edited_is_sent_for_its_new_price() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = window(chosen(&one_part(56_000)));
        rt.update(|s, _| s.speak.text.edit = TextEdit::new(one_part(10_000)));
        draw(&mut rt);
        assert!(toasts(&rt.state).is_empty());
        assert_eq!(said(&rt, "generate"), ["Send to the cloud · 200 credits"]);
        click(&mut rt, "generate");
        assert_eq!(rt.state.queue.items[0].away.as_ref().unwrap().credits, 200);
    }

    #[test]
    fn the_parts_of_a_result_close_the_menu_of_places_and_leave_the_place() {
        let mut s = chosen(&one_part(56_000));
        s.speak.chooser.choosing = true;
        super::super::parts::demo(&mut s);
        shell::settle(&mut s, &mut Tx::default());
        assert!(!s.speak.chooser.choosing && toasts(&s).is_empty());
        generate(&mut s);
        assert!(s.queue.items.is_empty());
        super::super::parts::close(&mut s);
        shell::settle(&mut s, &mut Tx::default());
        assert_eq!(s.speak.chooser.place(), Where::Cloud { tier: 0 });
    }

    #[test]
    fn nothing_is_sent_where_the_price_is_not_on_the_screen() {
        let enter = KeyEvent { key: Key::Enter, mods: rune::Mods { cmd: true, ..Default::default() } };
        let mut s = chosen(&one_part(56_000));
        s.settings.open = true;
        on_key(&mut s, &enter, &mut Tx::default());
        assert!(s.queue.items.is_empty(), "under a dialog");
        s.settings.open = false;
        for elsewhere in [(|s| s.book.shown = true) as fn(&mut AppState), |s| making(s, 1, &[])] {
            let mut s = chosen(&one_part(56_000));
            elsewhere(&mut s);
            shell::settle(&mut s, &mut Tx::default());
            seen(&mut s);
            on_key(&mut s, &enter, &mut Tx::default());
            assert!(s.queue.items.iter().all(|item| item.away.is_none()));
        }
        let mut s = chosen(&one_part(56_000));
        s.speak.chooser.demo_undrawn();
        on_key(&mut s, &enter, &mut Tx::default());
        assert!(s.queue.items.is_empty(), "no frame showed the price");
        let mut s = chosen(&one_part(56_000));
        on_key(&mut s, &enter, &mut Tx::default());
        assert!(s.queue.items[0].away.is_some());
    }
}

#[cfg(test)]
mod text_tests {
    use super::*;
    use crate::state::Platform;

    #[test]
    fn with_autoplay_off_the_chunks_never_reach_the_player() {
        for silent in [true, false] {
            let (mut s, a) = autoplay_tests::one_item(2);
            s.settings.autoplay = !silent;
            on_chunk(&mut s, a, TtsChunk { segments: 2, ..autoplay_tests::chunk("c0.wav") });
            let a = autoplay_tests::active(&s);
            on_chunk(&mut s, a, TtsChunk { index: 1, segments: 2, ..autoplay_tests::chunk("c1.wav") });
            let played: &[PathBuf] = if silent { &[] } else { &["c0.wav".into(), "c1.wav".into()] };
            assert_eq!(s.playbar.opened.as_deref(), Some(played), "silent: {silent}");
            assert!(s.playbar.now.is_none() == silent && s.shell.toasts.is_empty());
        }
    }

    #[test]
    fn a_code_without_its_own_text_shows_the_engine_message() {
        let msg = "OmniVoice cannot run now: there is not enough free RAM for it. Close other programs, or pick another model.";
        assert_eq!(friendly_error(&EngineError::new("no_memory", msg)), msg);
    }

    #[test]
    fn a_language_shows_the_clarity_of_the_model_that_reads_it() {
        let mut s = AppState::default();
        demo_models(&mut s);
        s.speak.model = "auto".into();
        assert_eq!(clarity(&s, "he"), Some("weak"));
        s.speak.model = "voxcpm".into();
        assert_eq!(clarity(&s, "he"), Some("fair"));
        assert_eq!(clarity(&s, "uk"), Some("good"));
        assert_eq!(clarity(&s, "eo"), None);
    }

    #[test]
    fn zonos_reads_english_without_the_accent_converter() {
        let mut s = AppState::default();
        scene_accent_native(&mut s);
        demo_models(&mut s);
        s.speak.model = "omnivoice".into();
        assert!(accent_param(&s, "en").is_some());
        s.speak.model = "zonos".into();
        assert!(accent_param(&s, "en").is_none() && !accent_applies(&s, "en"));
    }

    #[test]
    fn auto_stays_in_the_model_menu_beside_holos() {
        let mut s = AppState::default();
        scene_language_uk(&mut s);
        demo_models(&mut s);
        assert_eq!(
            model_ids(&s, "uk"),
            ["holos", "auto", "omnivoice", "voxcpm", "chatterbox", "zonos", "dots", "qwen"]
        );
        s.speak.exact_stress = true;
        let saved = super::super::onboarding::setting("exact_stress");
        pick_model(&mut s, "auto");
        assert!(!s.speak.exact_stress);
        assert_eq!(super::super::onboarding::setting("exact_stress"), saved);
        assert_eq!(s.speak.model, "auto");
        assert_eq!(model_ids(&s, "en")[0], "auto");
    }

    #[test]
    fn the_text_language_comes_from_its_own_answer() {
        let mut s = AppState::default();
        s.speak.lang_req = Some(7);
        on_engine(&mut s, &EngineMsg::Response { id: 8, result: Ok(json!({ "language": "de" })) });
        assert_eq!(s.speak.text_language, None);
        on_engine(&mut s, &EngineMsg::Response { id: 7, result: Ok(json!({ "language": "uk" })) });
        assert_eq!((s.speak.text_language.as_deref(), s.speak.lang_req), (Some("uk"), None));
    }

    #[test]
    fn the_language_of_a_text_that_the_parts_of_a_result_hide_is_asked_for_once_it_is_back() {
        let mut s = AppState::default();
        scene_typed(&mut s);
        s.shell.asked = Some(Vec::new());
        super::super::parts::demo(&mut s);
        ask_language(&mut s);
        assert_eq!(s.shell.asked, Some(vec![]));
        super::super::parts::close(&mut s);
        ask_language(&mut s);
        assert_eq!(s.shell.asked, Some(vec![("text.language".into(), json!({ "text": SAMPLE }))]));
    }

    #[test]
    fn the_language_of_the_text_that_an_open_part_hides_is_not_asked_for() {
        let mut s = AppState::default();
        scene_typed(&mut s);
        s.shell.asked = Some(Vec::new());
        super::super::parts::demo(&mut s);
        super::super::parts::press(&mut s, 1);
        ask_language(&mut s);
        assert_eq!(s.shell.asked, Some(vec![]));
    }

    #[test]
    fn text_comes_back_after_a_restart() {
        let dir = std::env::temp_dir().join(format!("mimvox-speak-text-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        // SAFETY: the only test in this binary that reads MIMVOX_DATA.
        unsafe { std::env::set_var("MIMVOX_DATA", &dir) };
        std::fs::write(dir.join("speak-text.txt"), "Доброго ранку!").unwrap();
        let mut s = AppState::default();
        assert!(keep_text(&mut s));
        assert_eq!(s.speak.text.edit.text, "Доброго ранку!");
        s.speak.text.edit = TextEdit::new("Нічого");
        assert!(!keep_text(&mut s));
        for _ in 0..50 {
            if std::fs::read_to_string(dir.join("speak-text.txt")).ok().as_deref() == Some("Нічого") {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert_eq!(std::fs::read_to_string(dir.join("speak-text.txt")).unwrap(), "Нічого");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_stress_hint_follows_the_language_in_style() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let shown = |lang: &str, book: bool| {
            let mut s = AppState::default();
            if book {
                crate::ui::book::scene_imported(&mut s);
                s.book.draft.as_mut().unwrap().file.language = lang.into();
            } else {
                scene_language_uk(&mut s);
                let voice = shell::active_voice(&s).map(|v| v.id.clone()).unwrap();
                s.speak.languages.insert(voice, lang.into());
            }
            crate::ui::language_tests::texts(s)
        };
        let ru = tf("speak.stress_hint", &[("word", &"м+ука")]);
        let uk = [tf("speak.stress_hint", &[("word", &"співак+ом")]), t("speak.stress_exact")];
        for book in [false, true] {
            let texts = shown("ru", book);
            assert!(texts.contains(&ru) && !texts.iter().any(|x| uk.contains(x)), "book {book}: {texts:?}");
            assert!(!shown("en", book).contains(&ru), "book {book}");
            let texts = shown("uk", book);
            assert!(texts.iter().any(|x| uk.contains(x)) && !texts.contains(&ru), "book {book}: {texts:?}");
            let texts = shown("be", book);
            assert!(texts.contains(&tf("speak.stress_hint", &[("word", &"з+амак")])), "book {book}: {texts:?}");
        }
    }

    fn drawn_after<'a>(texts: &'a [String], text: &str) -> Option<&'a str> {
        let at = texts.iter().position(|x| x == text)?;
        texts.get(at + 1).map(String::as_str)
    }

    #[test]
    fn the_action_line_follows_the_stress_hint_in_text_mode() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        for (platform, keys) in [(Platform::Other, "Ctrl+'"), (Platform::MacOs, "Cmd+'")] {
            let line = tf("speak.stress_action", &[("keys", &keys)]);
            for (lang, word) in [("ru", "м+ука"), ("be", "з+амак"), ("uk", "співак+ом")] {
                let mut s = AppState { platform, ..AppState::default() };
                // Ukrainian without its extension, so that the line to install it is drawn under the hint too.
                scene_language_uk_no_extension(&mut s);
                demo_models(&mut s);
                s.speak.languages.insert("me".into(), lang.into());
                let texts = crate::ui::language_tests::texts_in_order(s);
                let hint = tf("speak.stress_hint", &[("word", &word)]);
                assert_eq!(drawn_after(&texts, &hint), Some(line.as_str()), "{lang} {keys}: {texts:?}");
            }
        }
    }

    #[test]
    fn the_action_line_follows_the_exact_stress_caption() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_language_uk(&mut s);
        demo_models(&mut s);
        s.speak.model = "auto".into();
        s.speak.exact_stress = true;
        let line = tf("speak.stress_action", &[("keys", &stress::stress_keys(s.platform))]);
        let texts = crate::ui::language_tests::texts_in_order(s);
        assert_eq!(drawn_after(&texts, &t("speak.stress_exact")), Some(line.as_str()), "{texts:?}");
    }

    #[test]
    fn book_mode_shows_no_action_line() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        crate::ui::book::scene_imported(&mut s);
        s.book.draft.as_mut().unwrap().file.language = "ru".into();
        let line = tf("speak.stress_action", &[("keys", &stress::stress_keys(s.platform))]);
        let texts = crate::ui::language_tests::texts_in_order(s);
        assert!(texts.contains(&tf("speak.stress_hint", &[("word", &"м+ука")])), "{texts:?}");
        assert!(!texts.contains(&line), "{texts:?}");
    }

    #[test]
    fn in_book_mode_the_normox_switch_follows_the_books_language() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut s = AppState::default();
        crate::ui::book::scene_imported(&mut s);
        // The book reads Ukrainian; the text box keeps the voice's English.
        set_language(&mut s, "uk");
        s.shell.normox_languages = vec!["uk".into()];
        let font = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1320.0, 820.0), env, font);
        rt.frame(0.0);
        assert!(rt.elements().iter().any(|e| e.key.as_deref() == Some("style-normox-switch")));
    }

    #[test]
    fn a_language_without_stress_marks_shows_no_action_line() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_language_uk(&mut s);
        s.speak.languages.insert("me".into(), "en".into());
        let line = tf("speak.stress_action", &[("keys", &stress::stress_keys(s.platform))]);
        let texts = crate::ui::language_tests::texts_in_order(s);
        assert!(!texts.contains(&line), "{texts:?}");
    }

    /// Whether the stress button is grayed out with this selection of a Ukrainian text.
    fn stress_grayed(text: &str, anchor: usize, focus: usize) -> bool {
        let mut s = AppState::default();
        scene_language_uk(&mut s);
        s.speak.text.edit = TextEdit::new(text);
        s.speak.text.edit.set_selection(anchor, focus);
        let font = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1320.0, 820.0), env, font);
        rt.frame(0.0);
        let mut nodes = vec![rt.accessibility_json()];
        while let Some(node) = nodes.pop() {
            if node["key"] == "speak-stress" {
                return node["states"].as_array().is_some_and(|all| all.iter().any(|state| state == "disabled"));
            }
            nodes.extend(node["children"].as_array().into_iter().flatten().cloned());
        }
        panic!("no stress button")
    }

    #[test]
    fn the_stress_button_is_grayed_out_without_a_target_vowel() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (text, anchor, focus) in [("О", 0, 0), ("взгляд", 6, 6), ("мука", 0, 4)] {
            assert!(stress_grayed(text, anchor, focus), "{text} {anchor}..{focus}");
        }
    }

    #[test]
    fn the_stress_button_is_grayed_out_where_the_edit_would_read_wrong() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert!(stress_grayed("аˊ+о", 0, 0));
    }

    #[test]
    fn the_stress_button_is_enabled_for_a_target_vowel_after_a_digit() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // Before the `у` of `2угол`, then before its `о`.
        for caret in [1, 5] {
            assert!(!stress_grayed("2угол", caret, caret), "caret at {caret}");
        }
    }

    #[test]
    fn a_designed_voice_is_offered_a_clip_instead_of_a_recording() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let shown = |scene: fn(&mut AppState)| {
            let mut s = AppState::default();
            scene(&mut s);
            crate::ui::language_tests::texts(s)
        };
        let (ru, en) = (lang::name("ru"), lang::name("en"));
        let make = tf("refclip.make", &[("lang", &ru)]);
        let record = tf("speak.record_reference", &[("lang", &ru)]);
        let texts = shown(scene_language_designed);
        assert!(texts.contains(&tf("speak.designed_no_ref", &[("recorded", &en), ("lang", &ru)])), "{texts:?}");
        assert!(texts.contains(&make) && !texts.contains(&record));
        let texts = shown(scene_language_designed_making);
        assert!(texts.contains(&tf("refclip.making", &[("lang", &ru)])) && !texts.contains(&make));
        let texts = shown(scene_language_designed_no_dots);
        let needs = tf("refclip.make_needs", &[("lang", &ru)]);
        assert!(texts.iter().any(|x| x.contains(&needs)) && !texts.contains(&make), "{texts:?}");
        let texts = shown(scene_language_designed_made);
        assert!(texts.contains(&tf("speak.designed_has_ref", &[("recorded", &en), ("lang", &ru)])), "{texts:?}");
        assert!(!texts.contains(&make));
        let texts = shown(|s| {
            scene_language_designed(s);
            s.shell.voices[0].designed = false;
        });
        assert!(texts.contains(&record) && !texts.contains(&make));
    }

    #[test]
    fn style_shows_only_what_the_model_that_reads_takes() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let shown = |model: &str| {
            let mut s = AppState::default();
            scene_models(&mut s);
            let voice = shell::active_voice(&s).map(|v| v.id.clone()).unwrap();
            s.speak.languages.insert(voice, "de".into());
            s.speak.model = model.into();
            assert_eq!(model_for(&s, "de"), model);
            let texts = crate::ui::language_tests::texts(s);
            ["speak.expressiveness", "speak.quality", "speak.quality_best_caption"].map(|k| texts.contains(&t(k)))
        };
        for (model, expected) in [
            ("auto", [true, true, true]),
            ("omnivoice", [true, true, true]),
            ("voxcpm", [false, true, false]),
            ("chatterbox", [true, false, false]),
            ("zonos", [true, false, false]),
            ("dots", [false, false, false]),
            ("qwen", [true, false, false]),
        ] {
            assert_eq!(shown(model), expected, "{model}");
        }
    }
}

#[cfg(test)]
mod shortcut_tests {
    use super::*;
    use rune::runtime::{Env, Runtime};
    use rune::{Ime, Mods};

    const STRESSED: &str = "му\u{301}ка";

    fn heavy() -> std::sync::RwLockReadGuard<'static, ()> {
        crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner())
    }

    /// `мука` in the focused text box of Speak, with the caret before its `у`.
    fn speak() -> Runtime<AppState> {
        let mut s = AppState::default();
        scene_language_uk(&mut s);
        s.speak.text.edit = TextEdit::new("мука");
        s.speak.text.edit.set_selection(2, 2);
        s.speak.text.edit.focused = true;
        let font = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, super::super::view, (1320.0, 820.0), Env::new(true, 1.0), font);
        rt.frame(0.0);
        rt
    }

    fn primary() -> Mods {
        Mods { cmd: true, ..Mods::default() }
    }

    fn quote(mods: Mods, pressed: bool) -> PhysicalInput {
        let key = PhysicalKeyCode::Quote;
        PhysicalInput::Key { key, mods, pressed, repeat: false, text: None, consumed_mods: Mods::default() }
    }

    #[test]
    fn the_stress_shortcut_is_the_apostrophe_key_whatever_macos_types_there() {
        let _heavy = heavy();
        for typed in ['э', 'є'] {
            let mut rt = speak();
            let event = KeyEvent { key: Key::Command(typed), mods: primary() };
            rt.physical_key_input(quote(primary(), true), event, Some(typed));
            rt.frame(0.1);
            assert_eq!(rt.state.speak.text.edit.text, STRESSED, "Command({typed:?})");
        }
    }

    #[test]
    fn a_physical_press_alone_is_the_stress_shortcut() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.physical_input(quote(primary(), true));
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, STRESSED);
    }

    #[test]
    fn the_stress_shortcut_removes_the_mark_of_a_stressed_vowel() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.state.speak.text.edit = TextEdit::new(STRESSED);
        rt.state.speak.text.edit.set_selection(2, 2);
        rt.physical_input(quote(primary(), true));
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn the_release_of_the_stress_shortcut_does_nothing() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.physical_input(quote(primary(), false));
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    /// Writes `!` for any key the text box leaves to the app.
    fn mark_keys_left_to_the_app(rt: &mut Runtime<AppState>) {
        rt.on_key = Some(|s, _, _| {
            s.speak.text.edit.insert("!");
            true
        });
    }

    #[test]
    fn an_auto_repeat_of_the_stress_shortcut_is_claimed_without_acting() {
        let _heavy = heavy();
        let mut rt = speak();
        mark_keys_left_to_the_app(&mut rt);
        let mut held = quote(primary(), true);
        if let PhysicalInput::Key { repeat, .. } = &mut held {
            *repeat = true;
        }
        rt.physical_key_input(held, KeyEvent { key: Key::Command('э'), mods: primary() }, Some('э'));
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn an_auto_repeat_with_no_physical_key_is_claimed_without_acting() {
        let _heavy = heavy();
        let mut rt = speak();
        mark_keys_left_to_the_app(&mut rt);
        rt.repeat_key(KeyEvent { key: Key::Command('\''), mods: primary() });
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn the_stress_shortcut_takes_the_primary_modifier_alone() {
        let _heavy = heavy();
        let held = [Mods::default(), Mods { shift: true, ..primary() }, Mods { alt: true, ..primary() }];
        for mods in held {
            let mut rt = speak();
            rt.physical_input(quote(mods, true));
            rt.frame(0.1);
            assert_eq!(rt.state.speak.text.edit.text, "мука", "{mods:?}");
        }
    }

    #[test]
    fn the_stress_shortcut_does_nothing_while_an_input_method_composes() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.ime(Ime::Preedit("あ".into(), Some((3, 3)), Vec::new()));
        rt.frame(0.1);
        assert!(rt.state.speak.text.edit.is_composing());
        rt.physical_input(quote(primary(), true));
        rt.frame(0.2);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn the_stress_shortcut_is_left_to_the_app_in_a_language_without_stresses() {
        let _heavy = heavy();
        let mut rt = speak();
        let voice = shell::active_voice(&rt.state).map(|v| v.id.clone()).unwrap();
        rt.state.speak.languages.insert(voice, "en".into());
        assert!(!stress_press(&mut rt.state, &quote(primary(), true)));
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn the_stress_shortcut_claims_the_press_without_a_target_vowel() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.state.speak.text.edit = TextEdit::new("мрк");
        assert!(stress_press(&mut rt.state, &quote(primary(), true)));
        assert_eq!(rt.state.speak.text.edit.text, "мрк");
    }

    #[test]
    fn the_stress_shortcut_changes_nothing_where_the_edit_would_read_wrong() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.state.speak.text.edit = TextEdit::new("аˊ+о");
        rt.state.speak.text.edit.set_selection(0, 0);
        assert!(stress_press(&mut rt.state, &quote(primary(), true)));
        assert_eq!(rt.state.speak.text.edit.text, "аˊ+о");
        assert!(!can_undo(&rt.state.speak.text.edit));
    }

    #[test]
    fn an_apostrophe_command_with_no_physical_key_is_the_stress_shortcut() {
        let _heavy = heavy();
        let mut rt = speak();
        rt.key(KeyEvent { key: Key::Command('\''), mods: primary() });
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, STRESSED);
    }

    #[test]
    fn an_apostrophe_typed_by_another_key_is_not_the_stress_shortcut() {
        let _heavy = heavy();
        let mut rt = speak();
        // French: the apostrophe is on the 4 key.
        let event = KeyEvent { key: Key::Command('\''), mods: primary() };
        rt.key_with(event, PhysicalKeyCode::Digit4, Some('\''));
        rt.frame(0.1);
        assert_eq!(rt.state.speak.text.edit.text, "мука");
    }

    #[test]
    fn an_apostrophe_command_with_no_physical_key_takes_the_primary_modifier_alone() {
        let _heavy = heavy();
        for mods in [Mods { shift: true, ..primary() }, Mods { alt: true, ..primary() }] {
            let mut rt = speak();
            rt.key(KeyEvent { key: Key::Command('\''), mods });
            rt.frame(0.1);
            assert_eq!(rt.state.speak.text.edit.text, "мука", "{mods:?}");
        }
    }
}

#[cfg(test)]
mod undo_tests {
    use super::*;
    use rune::Mods;

    fn press(t: &mut TextEdit, key: Key, mods: Mods) {
        t.key(&KeyEvent { key, mods }, None);
    }

    fn type_text(t: &mut TextEdit, s: &str) {
        for c in s.chars() {
            press(t, Key::Text(c.to_string()), Mods::default());
        }
    }

    fn primary(shift: bool) -> Mods {
        Mods { cmd: true, shift, ..Mods::default() }
    }

    #[test]
    fn a_typing_run_is_one_step_and_a_caret_move_starts_another() {
        let mut t = TextEdit::new("");
        assert!(!can_undo(&t) && !can_redo(&t));
        type_text(&mut t, "Hello there");
        press(&mut t, Key::Left, Mods::default());
        type_text(&mut t, "X");
        assert_eq!(t.text, "Hello therXe");
        t.undo();
        assert_eq!(t.text, "Hello there");
        t.undo();
        assert_eq!(t.text, "");
        assert!(!can_undo(&t) && can_redo(&t));
        t.redo();
        t.redo();
        assert_eq!(t.text, "Hello therXe");
    }

    #[test]
    fn the_history_is_capped() {
        let mut t = TextEdit::new("");
        for i in 0..300 {
            t.insert(&format!("w{i} "));
        }
        let mut steps = 0;
        while can_undo(&t) {
            t.undo();
            steps += 1;
        }
        assert!((100..300).contains(&steps), "{steps} steps kept");
        assert!(t.text.starts_with("w0 w1 "), "the oldest edits stay in the text");
    }

    #[test]
    fn a_clear_and_an_opened_file_can_be_undone() {
        let mut t = TextEdit::new("Hello there.");
        type_text(&mut t, " More");
        replace_text(&mut t, "");
        assert_eq!(t.text, "");
        assert!(t.focused);
        t.undo();
        assert_eq!(t.text, "Hello there. More");
        assert_eq!(t.range(), (17, 17), "the caret comes back where it was");
        replace_text(&mut t, "From a file.\n\nSecond paragraph.");
        t.undo();
        assert_eq!(t.text, "Hello there. More");
        t.redo();
        assert_eq!(t.text, "From a file.\n\nSecond paragraph.");
    }

    /// `мука` with the `у` selected backward, after the Stress action.
    fn stressed_muka() -> TextEdit {
        let mut t = TextEdit::new("мука");
        t.set_selection(4, 2);
        stress_vowel(&mut t, &[]);
        t
    }

    #[test]
    fn a_stress_keeps_the_selection_on_its_letters() {
        let t = stressed_muka();
        assert_eq!(t.text, "му\u{301}ка");
        assert_eq!((t.anchor, t.focus), (6, 2));
    }

    #[test]
    fn a_stress_is_one_undo_step() {
        let mut t = stressed_muka();
        assert_ne!(t.text, "мука");
        t.undo();
        assert_eq!(t.text, "мука");
        assert!(!can_undo(&t));
    }

    #[test]
    fn a_redone_stress_keeps_the_selection_on_its_letters() {
        let mut t = stressed_muka();
        t.undo();
        t.redo();
        assert_eq!(t.text, "му\u{301}ка");
        assert_eq!((t.anchor, t.focus), (6, 2));
    }

    #[test]
    fn a_moved_stress_keeps_the_selection_through_undo_and_redo() {
        // The `а` of `з+амОк`, selected backward, after a `+` that goes and before a capital that is lowercased.
        let mut t = TextEdit::new("з+амОк");
        t.set_selection(5, 3);
        stress_vowel(&mut t, &[]);
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("за\u{301}мок", 6, 2));
        t.undo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("з+амОк", 5, 3));
        t.redo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("за\u{301}мок", 6, 2));
        t.undo();
        assert!(!can_undo(&t));
    }

    #[test]
    fn a_removed_stress_keeps_the_caret_through_undo_and_redo() {
        // Just after the accent of `му́ка`.
        let mut t = TextEdit::new("му\u{301}ка");
        t.set_selection(6, 6);
        stress_vowel(&mut t, &[]);
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("мука", 4, 4));
        t.undo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("му\u{301}ка", 6, 6));
        t.redo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("мука", 4, 4));
        t.undo();
        assert!(!can_undo(&t));
    }

    #[test]
    fn a_removed_stress_keeps_the_selection_through_undo_and_redo() {
        // `+а́` selected backward, before a capital that is lowercased with it.
        let mut t = TextEdit::new("з+а\u{301}мОк");
        t.set_selection(7, 2);
        stress_vowel(&mut t, &[]);
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("замок", 4, 2));
        t.undo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("з+а\u{301}мОк", 7, 2));
        t.redo();
        assert_eq!((t.text.as_str(), t.anchor, t.focus), ("замок", 4, 2));
        t.undo();
        assert!(!can_undo(&t));
    }

    #[test]
    fn a_stress_press_without_a_target_only_focuses_the_text_box() {
        let mut t = TextEdit::new("мрк");
        stress_vowel(&mut t, &[]);
        assert!(t.focused && !can_undo(&t));
        assert_eq!(t.text, "мрк");
    }

    #[test]
    fn new_typing_drops_the_redo() {
        let mut t = TextEdit::new("");
        type_text(&mut t, "one");
        t.undo();
        assert!(can_redo(&t));
        type_text(&mut t, "two");
        assert!(!can_redo(&t));
        t.redo();
        assert_eq!(t.text, "two");
    }

    #[test]
    fn the_shortcuts_use_the_same_history() {
        let mut t = TextEdit::new("");
        type_text(&mut t, "abc");
        replace_text(&mut t, "");
        press(&mut t, Key::Command('z'), primary(false));
        assert_eq!(t.text, "abc");
        press(&mut t, Key::Command('z'), primary(true));
        assert_eq!(t.text, "");
        press(&mut t, Key::Command('z'), primary(false));
        if !cfg!(target_os = "macos") {
            press(&mut t, Key::Command('y'), primary(false));
            assert_eq!(t.text, "");
        }
    }
}
