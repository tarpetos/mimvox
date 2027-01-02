//! Runs `tools/setup/setup.py --gui` with `uv`; its `@@mimvox {json}` lines are the wire format of `event()` in setup.py.

use super::components::{Tone, icon_el, icons, progress_bar, status_dot};
use super::events;
use super::setuplog;
use super::theme::{Palette, ty};
use super::voicemodels;
use crate::i18n::{Said, t, tf};
use crate::state::AppState;
use rune::{El, col, el, row, text};
use serde_json::Value;
use std::collections::{HashMap, VecDeque};
use std::ffi::OsString;
#[cfg(not(feature = "appstore"))]
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::{Command, Stdio};

use crate::engine::path::{self, FullPath, PathArgs, Refused};
use std::sync::Mutex;

const SETUP_PYTHON: &str = "3.12";
const LOG_KEEP: usize = 400;
/// Setup installs or keeps no voice-cloning model.
const NO_MODEL: &str = "--no-voice-model";

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum StepState {
    Waiting,
    Running,
    Ok,
    Failed,
    Skipped,
}

pub struct Step {
    pub id: String,
    pub label: String,
    pub state: StepState,
    /// Setup's kind of failure, told in plain words by [`plain_reason`].
    pub kind: Option<String>,
    /// Its share of the progress bar.
    pub gb: f32,
    pub done: f32,
    /// False when it found everything in place: left out of the progress.
    pub work: bool,
    /// GB it wrote so far, as setup measures it.
    pub written: Option<f32>,
    /// GB it will write, once the servers told setup.
    pub total: Option<f32>,
}

#[derive(Default, PartialEq, Eq)]
pub enum Phase {
    #[default]
    Idle,
    Running,
    /// True when every step worked.
    Finished(bool),
    Error(Said),
    /// Cancel was pressed.
    Stopped,
}

/// What the app says when setup ended without its final report; the log keeps the details.
pub fn stopped_message(kind: Option<&str>) -> Said {
    match kind.map(str::to_owned) {
        Some(kind) if kind == "path_long" => Said::key("setup.stopped_path_long"),
        Some(kind) if kind == "path" => Said::key("setup.stopped_path"),
        Some(kind) if kind == "hardware" => Said::key("setup.stopped_hardware"),
        Some(kind) => Said::new(move || tf("setup.stopped_because", &[("reason", &plain_reason(&kind))])),
        None => Said::key("setup.stopped_early"),
    }
}

pub struct SetupRunState {
    pub phase: Phase,
    pub steps: Vec<Step>,
    pub log: VecDeque<String>,
    pub show_log: bool,
    /// `None`: a full setup or a runtime update.
    pub adding: Option<String>,
    pub removing: Option<String>,
    pub repairing: bool,
    pub left_out: Vec<String>,
    /// "No voice model now" is selected; what was left out before that.
    with_model: Option<Vec<String>>,
    /// Optional components that did not install, with setup's kind of failure; the app works without them.
    pub missing: Vec<(String, String)>,
    /// Setup's kind of failure when it stopped before its steps.
    pub stopped_kind: Option<String>,
    /// Where this run's output went: what "Open log" opens.
    pub log_file: Option<FullPath>,
    /// GB of each component as setup measured it: to download, or on the drive when installed.
    pub sizes: HashMap<String, f32>,
    /// GB that each of these components counts, but setup downloads once.
    shared: Vec<(f32, Vec<String>)>,
    sizes_asked: bool,
    /// Parts that this computer cannot run, as setup tells them.
    pub(super) cannot_run: Vec<String>,
    /// Setup ended while the engine it kept was busy: it restarts once that work is done.
    restart: bool,
}

impl Default for SetupRunState {
    fn default() -> Self {
        Self {
            phase: Phase::default(),
            steps: Vec::new(),
            log: VecDeque::new(),
            show_log: false,
            adding: None,
            removing: None,
            repairing: false,
            left_out: ASKED_FOR.iter().map(|&id| id.to_owned()).collect(),
            with_model: None,
            missing: Vec::new(),
            stopped_kind: None,
            log_file: None,
            sizes: HashMap::new(),
            shared: Vec::new(),
            sizes_asked: false,
            cannot_run: Vec::new(),
            restart: false,
        }
    }
}

/// Parts left out of a first setup until the user selects them.
#[cfg(not(feature = "appstore"))]
const ASKED_FOR: [&str; 9] =
    ["voxcpm", "chatterbox", "zonos", "dots", "qwen", "zonos_small", "better_noise_removal", "omniasr", "tracks"];
/// The App Store build offers about 7 GB first, enough for a voice and its training; everything is over 50 GB.
#[cfg(feature = "appstore")]
const ASKED_FOR: [&str; 14] = [
    "voxcpm",
    "chatterbox",
    "zonos",
    "dots",
    "qwen",
    "translation",
    "better_translation",
    "native_accent",
    "music_removal",
    "omniasr",
    "tracks",
    "better_noise_removal",
    "ukrainian",
    "cast",
];

/// Must match setup.py's COMPONENTS and SPECIAL_HARDWARE.
pub struct Component {
    pub id: &'static str,
}

impl Component {
    pub fn label(&self) -> String {
        match self.id {
            "speech" => t("components.speech.name"),
            "omnivoice" => "OmniVoice".to_owned(),
            "voxcpm" => "VoxCPM2".to_owned(),
            "chatterbox" => "Chatterbox".to_owned(),
            "zonos" => "ZONOS3-Mini".to_owned(),
            "dots" => "dots.tts".to_owned(),
            "qwen" => "Qwen3-TTS".to_owned(),
            "zonos_small" => "ZONOS3-Small".to_owned(),
            "training" => t("components.training.name"),
            "translation" => t("components.translation.name"),
            "better_translation" => t("components.better_translation.name"),
            "native_accent" => t("components.native_accent.name"),
            "music_removal" => t("components.music_removal.name"),
            "omniasr" => "Omnilingual ASR".to_owned(),
            "tracks" => t("components.tracks.name"),
            "better_noise_removal" => t("components.better_noise_removal.name"),
            "ukrainian" => t("components.ukrainian.name"),
            "cast" => t("components.cast.name"),
            id => id.to_owned(),
        }
    }

    /// The label as it reads inside a sentence.
    pub fn in_sentence(&self) -> String {
        match self.id {
            "speech" => t("components.speech.in_sentence"),
            "training" => t("components.training.in_sentence"),
            "translation" => t("components.translation.in_sentence"),
            "better_translation" => t("components.better_translation.in_sentence"),
            "native_accent" => t("components.native_accent.in_sentence"),
            "music_removal" => t("components.music_removal.in_sentence"),
            "tracks" => t("components.tracks.in_sentence"),
            "better_noise_removal" => t("components.better_noise_removal.in_sentence"),
            "ukrainian" => t("components.ukrainian.in_sentence"),
            "cast" => t("components.cast.in_sentence"),
            _ => self.label(),
        }
    }

    pub fn what(&self) -> String {
        match self.id {
            "speech" => t("components.speech.what"),
            "omnivoice" => t("components.omnivoice.what"),
            "voxcpm" => t("components.voxcpm.what"),
            "chatterbox" => t("components.chatterbox.what"),
            "zonos" => t("components.zonos.what"),
            "dots" => t("components.dots.what"),
            "qwen" => t("components.qwen.what"),
            "zonos_small" => t("components.zonos_small.what"),
            "training" => t("components.training.what"),
            "translation" => t("components.translation.what"),
            "better_translation" => t("components.better_translation.what"),
            "native_accent" => t("components.native_accent.what"),
            "music_removal" => t("components.music_removal.what"),
            "omniasr" => t("components.omniasr.what"),
            "tracks" => t("components.tracks.what"),
            "better_noise_removal" => t("components.better_noise_removal.what"),
            "ukrainian" => t("components.ukrainian.what"),
            "cast" => t("components.cast.what"),
            _ => String::new(),
        }
    }
}

pub const COMPONENTS: &[Component] = &[
    Component { id: "speech" },
    Component { id: "omnivoice" },
    Component { id: "voxcpm" },
    Component { id: "chatterbox" },
    Component { id: "zonos" },
    Component { id: "dots" },
    Component { id: "qwen" },
    #[cfg(not(feature = "appstore"))]
    Component { id: "zonos_small" },
    Component { id: "training" },
    Component { id: "translation" },
    Component { id: "better_translation" },
    Component { id: "native_accent" },
    Component { id: "music_removal" },
    Component { id: "omniasr" },
    Component { id: "tracks" },
    Component { id: "better_noise_removal" },
    Component { id: "ukrainian" },
    Component { id: "cast" },
];

/// The engine's ``omniasr.LANGUAGES``: Omnilingual ASR writes these down where Whisper gets them wrong.
pub const OMNIASR_LANGUAGES: [&str; 19] =
    ["as", "bn", "gu", "pa", "or", "te", "kn", "ml", "mr", "ne", "ka", "km", "lo", "my", "he", "ba", "mn", "uz", "mt"];

pub const SPEECH_MODELS: &[&str] = &[
    "omnivoice",
    "voxcpm",
    "chatterbox",
    "zonos",
    "dots",
    "qwen",
    #[cfg(not(feature = "appstore"))]
    "zonos_small",
];

/// For computers few people have: selected only by hand, and in no App Store build.
pub const SPECIAL_HARDWARE: [&str; 1] = ["zonos_small"];

pub fn component(id: &str) -> Option<&'static Component> {
    COMPONENTS.iter().find(|c| c.id == id)
}

/// True until the engine has said, so nothing flashes at start.
pub fn has(s: &AppState, id: &str) -> bool {
    s.shell.components.as_ref().is_none_or(|c| c.iter().any(|x| x == id))
}

static RUNNING: Mutex<Option<u32>> = Mutex::new(None);

fn uv_path() -> Option<FullPath> {
    let exe = if cfg!(windows) { "uv.exe" } else { "uv" };
    if let Some(p) = crate::engine::env_path("MIMVOX_UV") {
        return Some(p);
    }
    let res = crate::engine::find_resources();
    if let Some(p) = res.as_ref().map(|r| r.join("bin").join(exe)).filter(|p| p.is_file()) {
        return Some(p);
    }
    if let Some(p) = res.as_ref().map(|r| r.join("bin/uv.gz")).filter(|p| p.is_file()).and_then(|gz| unpack_uv(&gz)) {
        return Some(p);
    }
    let path = std::env::var_os("PATH").unwrap_or_default();
    if let Some(p) =
        std::env::split_paths(&path).filter_map(|d| FullPath::full(d).ok()).map(|d| d.join(exe)).find(|p| p.is_file())
    {
        return Some(p);
    }
    let home = FullPath::full(dirs::home_dir()?).ok()?;
    [home.join(".local/bin").join(exe), home.join(".cargo/bin").join(exe)].into_iter().find(|p| p.is_file())
}

/// The Linux installers carry uv gzipped (the AppImage tool would rewrite a bare one and break it): unpacked once into
/// the user's cache folder, under a name that changes with the packed file.
fn unpack_uv(gz: &FullPath) -> Option<FullPath> {
    let size = gz.metadata().ok()?.len();
    let dir = FullPath::full(dirs::cache_dir()?).ok()?.join("mimvox").child(format!("uv-{size}")).ok()?;
    let target = dir.join("uv");
    if target.is_file() {
        return Some(target);
    }
    dir.create_dir_all().ok()?;
    let tmp = dir.join("uv.part");
    let mut reader = flate2::read::GzDecoder::new(gz.open().ok()?);
    let mut out = tmp.create().ok()?;
    std::io::copy(&mut reader, &mut out).ok()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        out.set_permissions(std::fs::Permissions::from_mode(0o755)).ok()?;
    }
    drop(out);
    tmp.rename(&target).ok()?;
    Some(target)
}

impl Step {
    /// Its name in the app's language (setup's own texts, by the step's id), so a language switch during a setup
    /// renames it; else the label setup sent.
    pub fn name(&self) -> String {
        step_name(&self.id).unwrap_or_else(|| self.label.clone())
    }
}

fn step_name(id: &str) -> Option<String> {
    #[cfg(feature = "appstore")]
    if let Some(c) = id.strip_prefix(crate::weights::STEP).and_then(component) {
        return Some(c.label());
    }
    let model = |suffix: &str| {
        id.strip_suffix(suffix).and_then(|m| match m {
            "voxcpm" => Some("VoxCPM2"),
            "chatterbox" => Some("Chatterbox"),
            "zonos" => Some("ZONOS3-Mini"),
            "dots" => Some("dots.tts"),
            "qwen" => Some("Qwen3-TTS"),
            "zonos_small" => Some("ZONOS3-Small"),
            _ => None,
        })
    };
    let (key, model) = match (model("_env"), model("_models")) {
        (Some(m), _) => ("setup.step.clone_env".to_owned(), Some(m)),
        (_, Some(m)) => ("setup.step.clone_models".to_owned(), Some(m)),
        _ => (format!("setup.step.{id}"), None),
    };
    let text = engine_text(crate::i18n::lang().code(), &key)?;
    Some(model.map_or_else(|| text.clone(), |m| text.replace("{model}", m)))
}

/// One of the engine's texts (`engine/src/mimvox_engine/locales`), which setup's step names come from.
fn engine_text(code: &str, key: &str) -> Option<String> {
    static TABLES: Mutex<Vec<(String, Option<Value>)>> = Mutex::new(Vec::new());
    let mut tables = TABLES.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
    if !tables.iter().any(|(c, _)| c == code) {
        let path = crate::engine::find_resources()
            .and_then(|res| res.join("engine/src/mimvox_engine/locales").child(format!("{code}.json")).ok());
        let table = path.and_then(|p| p.read_to_string().ok()).and_then(|t| serde_json::from_str(&t).ok());
        tables.push((code.to_owned(), table));
    }
    let table = tables.iter().find(|(c, _)| c == code)?.1.as_ref()?;
    table.get(key).and_then(Value::as_str).map(str::to_owned)
}

pub fn command(args: &[OsString]) -> Result<Command, String> {
    let res = crate::engine::find_resources()
        .ok_or("The app's setup files are missing (engine, tools). Reinstall Mimvox.")?;
    let script = res.join("tools/setup/setup.py");
    if !script.is_file() {
        return Err(format!("The setup program is missing: {script}. Reinstall Mimvox."));
    }
    let uv = uv_path().ok_or("uv (the Python installer setup runs with) was not found. Reinstall Mimvox.")?;
    command_with(&uv, &res, &script, args)
}

fn command_with(uv: &FullPath, res: &FullPath, script: &FullPath, args: &[OsString]) -> Result<Command, String> {
    let refused = |refused: Refused| refused.to_string();
    let uv_plain = uv.plain().map_err(refused)?;
    let mut cmd = uv.command().map_err(refused)?;
    // --managed-python: else uv starts python.exe from PATH, and the one of Python's install manager installs a Python.
    cmd.args(["run", "--no-project", "--managed-python", "--python", SETUP_PYTHON, "python", "-u"])
        .path_arg(script)
        .map_err(refused)?
        .args(args)
        .run_in(res)
        .map_err(refused)?
        .env("MIMVOX_UV", &uv_plain)
        .env("PYTHONUNBUFFERED", "1")
        // No __pycache__ next to the installed sources.
        .env("PYTHONPYCACHEPREFIX", super::onboarding::data_dir().join("cache/pycache"))
        .env("PYTHONIOENCODING", "utf-8")
        .env("MIMVOX_LANG", crate::i18n::lang().code())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0); // its own group, so Cancel stops everything it started
    }
    Ok(cmd)
}

pub fn running(s: &AppState) -> bool {
    s.setup.phase == Phase::Running
}

/// What a first setup is told to install.
fn chosen_args(s: &AppState) -> Vec<OsString> {
    let chosen: Vec<&str> = COMPONENTS.iter().map(|c| c.id).filter(|id| selected(s, id)).collect();
    let mut args = vec!["--components".into(), chosen.join(",").into()];
    args.extend(no_model(s).then(|| NO_MODEL.into()));
    args
}

pub fn start(s: &mut AppState, data_dir: &str) {
    let more = chosen_args(s);
    start_with(s, more, None, Path::new(data_dir.trim()));
}

pub fn update_runtime(s: &mut AppState) {
    start_with(s, Vec::new(), None, &super::onboarding::data_dir());
}

pub fn install(s: &mut AppState, id: &str) {
    start_with(s, vec!["--add".into(), id.into()], Some(id.to_owned()), &super::onboarding::data_dir());
}

pub fn remove(s: &mut AppState, id: &str) {
    if running(s) || s.shell.scripted() {
        return;
    }
    let mut more = vec!["--remove".into(), id.into()];
    more.extend(super::modules::may_go_without(s, id).then(|| NO_MODEL.into()));
    start_with(s, more, None, &super::onboarding::data_dir());
    s.setup.removing = Some(id.to_owned());
}

/// Makes everything installed again; what works is replaced only by what works.
pub fn repair(s: &mut AppState) {
    if running(s) || s.shell.scripted() {
        return;
    }
    start_with(s, vec!["--repair".into()], None, &super::onboarding::data_dir());
    s.setup.repairing = true;
}

/// Why a repair ended before everything was made again; one the user stopped is no failure.
pub fn repair_failed(s: &AppState) -> Option<String> {
    let why = match &s.setup.phase {
        _ if !s.setup.repairing => return None,
        Phase::Error(said) => return Some(said.get()),
        Phase::Finished(false) => s.setup.steps.iter().find(|st| st.state == StepState::Failed)?.kind.as_deref(),
        _ => return None,
    };
    Some(format!("{} {}", reason_sentence(why.unwrap_or("other")), t("modules.repair_failed_text")))
}

/// Setup replaces a folder by renaming it to `.old` and the new one into its place. Stopped between the two, it leaves
/// the old one to be put back.
pub fn put_back_replaced(runtime: &FullPath) {
    let environments = runtime.read_dir().into_iter().flatten().map(|(f, _)| (f.join(".venv"), f.join(".venv.old")));
    for (folder, old) in environments.chain([(runtime.join("llama"), runtime.join("llama.old"))]) {
        if old.is_dir()
            && !folder.exists()
            && let Err(e) = old.rename(&folder)
        {
            eprintln!("mimvox: {old} could not be put back: {e}");
        }
    }
}

fn base_args(data_dir: &Path, more: Vec<OsString>) -> Vec<OsString> {
    let mut args: Vec<OsString> = vec!["--gui".into()];
    if !data_dir.as_os_str().is_empty() {
        args.push("--data-dir".into());
        args.push(data_dir.into());
    }
    args.extend(more);
    args
}

/// The data folder setup is handed: with links followed, as setup notes it, so the Pythons uv puts in it name it the
/// same way (else moving the folder leaves them pointing through the link to where it was); one Mimvox cannot write in
/// is refused.
fn handed_dir(data_dir: &Path) -> Result<Option<FullPath>, Refused> {
    if data_dir.as_os_str().is_empty() {
        return Ok(None);
    }
    let dir = FullPath::full(path::followed(&FullPath::full(data_dir)?.plain()?))?;
    path::writable(&dir)?;
    Ok(Some(dir))
}

#[cfg(not(feature = "appstore"))]
fn keep_in(c: &mut Command, data_dir: &FullPath) {
    if std::env::var_os("UV_CACHE_DIR").is_none() {
        c.env("UV_CACHE_DIR", data_dir.join("cache/uv"));
    }
    // The Python this runs on stays in the data folder too, next to the ones setup.py installs there, unless
    // the folder cannot go into PATH (":" on Linux, macOS): uv run adds that Python's folder there and fails.
    let python = data_dir.join("runtime/python");
    if std::env::var_os("UV_PYTHON_INSTALL_DIR").is_none() && std::env::join_paths([&python]).is_ok() {
        c.env("UV_PYTHON_INSTALL_DIR", python);
    }
    c.env("PYTHONPYCACHEPREFIX", data_dir.join("cache/pycache"));
}

/// The size of a component for the screen; `None` until setup measured it.
pub fn measured(s: &AppState, id: &str) -> Option<String> {
    s.setup.sizes.get(id).map(|gb| format!("{gb:.1}"))
}

static MEASURING: Mutex<Option<u32>> = Mutex::new(None);

pub fn stop_measuring() {
    if let Some(pid) = MEASURING.lock().unwrap_or_else(|e| e.into_inner()).take() {
        stop(pid);
    }
}

pub fn ask_sizes_again(s: &mut AppState) {
    if COMPONENTS.iter().any(|c| c.id != "speech" && !s.setup.sizes.contains_key(c.id)) {
        s.setup.sizes_asked = false;
    }
}

/// What setup leaves out changed, and the sizes with it.
#[cfg(feature = "receivers")]
pub fn measure_again(s: &mut AppState) {
    stop_measuring();
    s.setup.sizes.remove("speech");
    s.setup.sizes_asked = false;
}

fn for_receiver(s: &AppState) -> Option<OsString> {
    super::receiver::on(s).then(|| "--receiver".into())
}

/// Asks setup for the sizes once a screen shows them.
pub fn settle(s: &mut AppState) -> bool {
    if restart_when_idle(s) {
        return true;
    }
    let wanted = super::settings::shows_sizes(s) || super::onboarding::shows_sizes(s) || super::license::shows_sizes(s);
    let wanted = wanted || super::nomodel::shows_sizes(s);
    if !wanted || s.setup.sizes_asked || running(s) || s.relocate.busy() || s.shell.scripted() {
        return false;
    }
    s.setup.sizes_asked = true;
    // Setup's answer takes a few seconds, and does not come without a connection.
    if !cfg!(target_os = "linux") {
        s.setup.cannot_run = SPECIAL_HARDWARE.map(str::to_owned).into();
    }
    #[cfg(feature = "appstore")]
    {
        s.setup.sizes = crate::weights::MANIFEST.sizes();
        true
    }
    #[cfg(not(feature = "appstore"))]
    measure(s)
}

#[cfg(not(feature = "appstore"))]
fn measure(s: &mut AppState) -> bool {
    // Before the first setup nothing goes into the data folder: the user may still choose another one.
    let temporary = !s.onboarding.runtime_present;
    let dir = if temporary {
        dirs::cache_dir().and_then(|d| FullPath::full(d.join("mimvox/sizes")).ok())
    } else {
        handed_dir(&super::onboarding::data_dir()).ok().flatten()
    };
    let Some(dir) = dir else { return false };
    let more = std::iter::once("--sizes".into()).chain(for_receiver(s)).collect();
    let spawned = command(&base_args(&dir, more)).and_then(|mut c| {
        keep_in(&mut c, &dir);
        c.stderr(Stdio::null()).spawn().map_err(|e| e.to_string())
    });
    let mut child = match spawned {
        Ok(child) => child,
        Err(e) => {
            eprintln!("mimvox: the module sizes were not measured: {e}");
            return false;
        }
    };
    let pid = child.id();
    *MEASURING.lock().unwrap_or_else(|e| e.into_inner()) = Some(pid);
    std::thread::spawn(move || {
        let out = child.stdout.take().map(BufReader::new);
        let lines: Vec<String> = out.into_iter().flat_map(|o| o.lines().map_while(Result::ok)).collect();
        let _ = child.wait();
        let finished = {
            let mut measuring = MEASURING.lock().unwrap_or_else(|e| e.into_inner());
            let finished = *measuring == Some(pid);
            if finished {
                *measuring = None;
            }
            finished
        };
        if temporary {
            let _ = std::fs::remove_dir_all(&dir);
        }
        for line in lines.iter().filter(|l| l.contains("is not known")) {
            eprintln!("mimvox: {line}");
        }
        if finished {
            events::post(move |s| lines.into_iter().filter(|l| l.starts_with("@@mimvox ")).for_each(|l| on_line(s, l)));
        }
    });
    false
}

/// Adding a part that has its own folders leaves the engine running; it restarts when setup ends.
fn keeps_engine(s: &AppState, adding: Option<&str>) -> bool {
    adding.is_some_and(|id| id != "native_accent")
        && !s.onboarding.runtime_outdated
        && matches!(s.shell.engine, super::shell::EngineStatus::Ready { .. })
}

/// Does nothing while one runs.
fn start_with(s: &mut AppState, mut more: Vec<OsString>, adding: Option<String>, data_dir: &Path) {
    if running(s) || s.shell.scripted() {
        return;
    }
    more.extend(for_receiver(s));
    *CANCELED.lock().unwrap_or_else(|e| e.into_inner()) = false;
    stop_measuring();
    // Setup may update the engine's environment, and Windows refuses to replace files a running engine holds open.
    if !keeps_engine(s, adding.as_deref())
        && let Some(old) = super::api::detach(s)
    {
        let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| old.shutdown()));
        s.shell.engine =
            super::shell::EngineStatus::Stopped { code: None, detail: crate::i18n::Said::key("setup.engine_paused") };
    }
    let left_out = std::mem::take(&mut s.setup.left_out);
    let with_model = s.setup.with_model.take();
    let missing = std::mem::take(&mut s.setup.missing);
    let cannot_run = std::mem::take(&mut s.setup.cannot_run);
    s.setup = SetupRunState {
        phase: Phase::Running,
        show_log: s.setup.show_log,
        adding,
        left_out,
        with_model,
        missing,
        cannot_run,
        ..Default::default()
    };
    let data_dir = match handed_dir(data_dir) {
        Ok(dir) => dir,
        Err(refused) => {
            let log = setuplog::SetupLog::begin(None, &more);
            setuplog::line(&log, &refused.to_string());
            setuplog::end(&log, None, None);
            s.setup.log_file = log.lock().unwrap_or_else(|e| e.into_inner()).path();
            s.setup.log.push_back(refused.to_string());
            s.setup.phase = Phase::Error(Said::new(move || super::onboarding::folder_refused(&refused)));
            return;
        }
    };
    let args = base_args(data_dir.as_deref().unwrap_or(Path::new("")), more);
    let log_dir = data_dir.clone().unwrap_or_else(super::onboarding::data_dir);
    let log = setuplog::SetupLog::begin(Some(&log_dir), &args);
    s.setup.log_file = log.lock().unwrap_or_else(|e| e.into_inner()).path();
    #[cfg(feature = "appstore")]
    run_weights(&args, log_dir, log);
    #[cfg(not(feature = "appstore"))]
    run_program(s, &args, data_dir, log);
}

/// The App Store build's setup: it runs no program and downloads only model data.
#[cfg(feature = "appstore")]
fn run_weights(args: &[OsString], data: FullPath, log: setuplog::Shared) {
    use crate::weights::{CANCEL, MANIFEST, Run};
    CANCEL.store(false, std::sync::atomic::Ordering::Relaxed);
    let value = |flag: &str| {
        let at = args.iter().position(|a| a == flag)?;
        args.get(at + 1)?.to_str().map(str::to_owned)
    };
    let add = value("--add").or_else(|| value("--components"));
    let remove = value("--remove");
    std::thread::spawn(move || {
        let event = |v: Value| {
            if v["event"] != "progress" {
                setuplog::line(&log, &v.to_string());
            }
            events::post(move |s| on_event(s, &v));
        };
        let say = |line: &str| {
            setuplog::line(&log, line);
            let line = line.to_owned();
            events::post(move |s| on_line(s, line));
        };
        let runtime = data.join("runtime");
        let run = Run::new(&runtime, &event, &say);
        let ok = match (remove, add) {
            (Some(id), _) => run.remove(&id),
            (None, Some(ids)) => run.add(&ids.split(',').map(str::to_owned).collect::<Vec<_>>()),
            (None, None) => run.add(&MANIFEST.installed(&runtime)),
        };
        let connected = crate::engine::find_resources()
            .ok_or_else(|| std::io::Error::other("the app's resources are missing"))
            .and_then(|resources| crate::storeruntime::connect(&resources, &data));
        if let Err(e) = &connected {
            say(&format!("The models could not be connected: {e}"));
        }
        let code = i32::from(!ok || connected.is_err());
        setuplog::end(&log, Some(code), None);
        events::post(move |s| on_exit(s, Some(code), None));
    });
}

#[cfg(not(feature = "appstore"))]
fn run_program(s: &mut AppState, args: &[OsString], data_dir: Option<FullPath>, log: setuplog::Shared) {
    let spawned = command(args).and_then(|mut c| {
        if let Some(data_dir) = &data_dir {
            keep_in(&mut c, data_dir);
        }
        c.spawn().map_err(|e| format!("Setup could not start: {e}"))
    });
    let mut child = match spawned {
        Ok(c) => c,
        Err(e) => {
            setuplog::line(&log, &e);
            setuplog::end(&log, None, None);
            s.setup.log.push_back(e);
            s.setup.phase = Phase::Error(Said::key("setup.could_not_start"));
            return;
        }
    };
    *RUNNING.lock().unwrap_or_else(|e| e.into_inner()) = Some(child.id());
    let streams: Vec<Box<dyn std::io::Read + Send>> = [
        child.stdout.take().map(|o| Box::new(o) as Box<dyn std::io::Read + Send>),
        child.stderr.take().map(|e| Box::new(e) as Box<dyn std::io::Read + Send>),
    ]
    .into_iter()
    .flatten()
    .collect();
    let readers: Vec<_> = streams
        .into_iter()
        .map(|stream| {
            let log = log.clone();
            std::thread::spawn(move || {
                // Progress bars rewrite a line with \r: only the last piece is kept.
                for line in BufReader::new(stream).split(b'\n').map_while(Result::ok) {
                    let line = String::from_utf8_lossy(&line).into_owned();
                    let line = line.rsplit('\r').find(|p| !p.trim().is_empty()).unwrap_or("").trim_end().to_owned();
                    if !line.is_empty() {
                        setuplog::line(&log, &line);
                        events::post(move |s| on_line(s, line));
                    }
                }
            })
        })
        .collect();
    std::thread::spawn(move || {
        let status = child.wait();
        for r in readers {
            let _ = r.join();
        }
        *RUNNING.lock().unwrap_or_else(|e| e.into_inner()) = None;
        let code = status.as_ref().ok().and_then(|s| s.code());
        // A process killed by a signal has no exit code: say which one (Cancel sends SIGTERM).
        let signal = status.as_ref().ok().and_then(setuplog::signal);
        setuplog::end(&log, code, signal);
        events::post(move |s| on_exit(s, code, signal));
    });
}

fn on_line(s: &mut AppState, line: String) {
    if let Some(json) = line.strip_prefix("@@mimvox ") {
        if let Ok(v) = serde_json::from_str::<Value>(json) {
            on_event(s, &v);
        }
        return;
    }
    let line = strip_ansi(&line);
    let line = line.strip_prefix("[setup] ").map(str::to_owned).unwrap_or(line);
    // Advice meant for a developer's terminal, not for this screen.
    let line = match line.find("Warning: You are sending unauthenticated requests") {
        Some(at) => line[..at].trim_end().to_owned(),
        None => line,
    };
    if line.contains("hf skills add") || line.trim().is_empty() {
        return;
    }
    let line = tidy_progress(&line).unwrap_or(line);
    s.setup.log.push_back(line);
    while s.setup.log.len() > LOG_KEEP {
        s.setup.log.pop_front();
    }
}

/// A tqdm bar ("model.safetensors:  41%|████      | 1.35G/3.30G [00:42<01:01, 31.8MB/s]") as
/// "model.safetensors: 41% · 1.35G/3.30G · 01:01 left".
fn tidy_progress(line: &str) -> Option<String> {
    let (head, rest) = line.split_once("%|")?;
    let (desc, pct) = head.rsplit_once(':')?;
    let pct = pct.trim();
    if pct.is_empty() || !pct.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let (_, tail) = rest.split_once('|')?;
    let (counts, timing) = tail.split_once('[').unwrap_or((tail, ""));
    let mut out = format!("{}: {pct}%", desc.trim());
    let counts = counts.trim();
    if !counts.is_empty() {
        out.push_str(&format!(" · {counts}"));
    }
    let left = timing.split_once('<').and_then(|(_, r)| r.split([',', ']']).next()).map(str::trim);
    if let Some(left) = left.filter(|l| !l.is_empty() && !l.contains('?')) {
        out.push_str(&format!(" · {left} left"));
    }
    Some(out)
}

/// The text without terminal color codes (`ESC [ ... m` and the like).
fn strip_ansi(line: &str) -> String {
    let mut out = String::with_capacity(line.len());
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '\u{1b}' {
            if chars.peek() == Some(&'[') {
                chars.next();
                // Parameters, then one final letter.
                for d in chars.by_ref() {
                    if d.is_ascii_alphabetic() {
                        break;
                    }
                }
            }
            continue;
        }
        out.push(c);
    }
    out
}

fn on_event(s: &mut AppState, v: &Value) {
    let str_of = |k: &str| v.get(k).and_then(Value::as_str).unwrap_or("").to_owned();
    match v.get("event").and_then(Value::as_str) {
        Some("plan") => {
            s.setup.steps = v
                .get("steps")
                .and_then(Value::as_array)
                .map(|a| {
                    a.iter()
                        .map(|st| Step {
                            id: st.get("id").and_then(Value::as_str).unwrap_or("").to_owned(),
                            label: st.get("label").and_then(Value::as_str).unwrap_or("").to_owned(),
                            state: StepState::Waiting,
                            kind: None,
                            gb: st.get("gb").and_then(Value::as_f64).unwrap_or(0.2) as f32,
                            done: 0.0,
                            work: true,
                            written: None,
                            total: None,
                        })
                        .collect()
                })
                .unwrap_or_default();
        }
        Some("step") => {
            let id = str_of("id");
            let state = match str_of("state").as_str() {
                "run" => StepState::Running,
                "ok" => StepState::Ok,
                "fail" => StepState::Failed,
                _ => StepState::Skipped,
            };
            if let Some(step) = s.setup.steps.iter_mut().find(|st| st.id == id) {
                step.state = state;
                step.kind = v.get("kind").and_then(Value::as_str).map(str::to_owned);
                step.work = v.get("work").and_then(Value::as_bool).unwrap_or(true);
                if let Some(gb) = v.get("gb").and_then(Value::as_f64) {
                    step.written = Some(gb as f32);
                }
            }
        }
        Some("size") => {
            let id = str_of("id");
            if let (Some(step), Some(gb)) =
                (s.setup.steps.iter_mut().find(|st| st.id == id), v.get("gb").and_then(Value::as_f64))
            {
                step.gb = gb as f32;
                step.total = Some(step.gb);
            }
        }
        Some("sizes") => {
            let gb = v.get("gb").and_then(Value::as_object).into_iter().flatten();
            s.setup.sizes = gb.filter_map(|(id, gb)| Some((id.clone(), gb.as_f64()? as f32))).collect();
            let shared = v.get("shared").and_then(Value::as_array).into_iter().flatten();
            let one = |v: &Value| {
                let ids = v.get("components")?.as_array()?.iter().filter_map(Value::as_str).map(str::to_owned);
                Some((v.get("gb")?.as_f64()? as f32, ids.collect()))
            };
            s.setup.shared = shared.filter_map(one).collect();
            let parts = v.get("cannot_run").and_then(Value::as_array).into_iter().flatten();
            s.setup.cannot_run = parts.filter_map(Value::as_str).map(str::to_owned).collect();
        }
        Some("progress") => {
            let id = str_of("id");
            if let Some(step) = s.setup.steps.iter_mut().find(|st| st.id == id) {
                step.done = v.get("done").and_then(Value::as_f64).unwrap_or(0.0).clamp(0.0, 1.0) as f32;
                step.written = v.get("gb").and_then(Value::as_f64).map(|g| g as f32);
            }
        }
        Some("stopped") => s.setup.stopped_kind = v.get("kind").and_then(Value::as_str).map(str::to_owned),
        Some("done") => {
            s.setup.phase = Phase::Finished(v.get("ok").and_then(Value::as_bool).unwrap_or(false));
            match (&s.setup.adding, &s.setup.removing) {
                (Some(id), _) => s.setup.missing.retain(|(m, _)| m != id),
                (None, Some(_)) => {}
                (None, None) => s.setup.missing.clear(),
            }
            for m in v.get("missing").and_then(Value::as_array).into_iter().flatten() {
                let id = m.get("id").and_then(Value::as_str).unwrap_or("").to_owned();
                let kind = m.get("kind").and_then(Value::as_str).unwrap_or("other").to_owned();
                if component(&id).is_some() && !s.setup.missing.iter().any(|(x, _)| *x == id) {
                    s.setup.missing.push((id, kind));
                }
            }
        }
        _ => {}
    }
}

fn on_exit(s: &mut AppState, code: Option<i32>, signal: Option<i32>) {
    if s.setup.phase == Phase::Running {
        // Ended without its final report: stopped, or failed before the steps (the log says why).
        let canceled = std::mem::take(&mut *CANCELED.lock().unwrap_or_else(|e| e.into_inner()));
        s.setup.phase = match code {
            Some(0) => Phase::Finished(true),
            _ if canceled => Phase::Stopped,
            _ => {
                s.setup.log.push_back(match (code, signal) {
                    (Some(c), _) => format!("Setup ended with exit code {c}."),
                    (None, Some(sig)) => format!("Setup ended on signal {sig}."),
                    (None, None) => "Setup ended without an exit code.".into(),
                });
                Phase::Error(stopped_message(s.setup.stopped_kind.as_deref()))
            }
        };
    }
    let stopped = s.setup.phase == Phase::Stopped;
    for step in s.setup.steps.iter_mut().filter(|st| st.state == StepState::Running) {
        step.state = if stopped { StepState::Waiting } else { StepState::Failed };
    }
    // The engine reads what is installed only when it starts, so it is restarted.
    let ok = s.setup.phase == Phase::Finished(true);
    super::onboarding::recheck(s);
    if s.onboarding.runtime_present && (ok || !super::shell::engine_ready(s)) {
        s.setup.restart = true;
        restart_when_idle(s);
    }
    if ok {
        if let Some(c) = s.setup.adding.as_deref().and_then(component).filter(|c| !is_missing(s, c.id)) {
            // Until the restarted engine says what is installed, the screens would offer to install it again.
            if let Some(list) = s.shell.components.as_mut().filter(|l| !l.iter().any(|x| x == c.id)) {
                list.push(c.id.to_owned());
            }
            super::shell::toast(s, Tone::Success, tf("setup.installed", &[("name", &c.label())]));
        }
        if let Some(c) = s.setup.removing.as_deref().and_then(component) {
            if let Some(list) = s.shell.components.as_mut() {
                list.retain(|x| x != c.id);
            }
            super::shell::toast(s, Tone::Success, tf("setup.removed", &[("name", &c.label())]));
        }
        if s.setup.repairing {
            super::shell::toast(s, Tone::Success, t("modules.repaired"));
        }
    } else if stopped && s.setup.repairing {
        super::shell::toast(s, Tone::Neutral, t("modules.repair_stopped"));
    }
}

pub(super) fn restart_waits(s: &AppState) -> bool {
    s.setup.restart
}

/// What the kept engine is doing finishes first.
fn restart_when_idle(s: &mut AppState) -> bool {
    if !s.setup.restart || running(s) || super::modules::busy_job(s).is_some() {
        return false;
    }
    s.setup.restart = false;
    super::shell::restart_engine(s);
    true
}

pub fn cancel(_s: &mut AppState) {
    stop_on_exit();
}

/// Cancel was pressed, so the end of the process is not a crash.
static CANCELED: Mutex<bool> = Mutex::new(false);

/// Called on Cancel and by `main` when the app closes.
pub fn stop_on_exit() {
    *CANCELED.lock().unwrap_or_else(|e| e.into_inner()) = true;
    #[cfg(feature = "appstore")]
    crate::weights::CANCEL.store(true, std::sync::atomic::Ordering::Relaxed);
    stop_measuring();
    let Some(pid) = *RUNNING.lock().unwrap_or_else(|e| e.into_inner()) else { return };
    stop(pid);
}

/// The process and everything it started.
fn stop(pid: u32) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ =
            path::program("taskkill").args(["/PID", &pid.to_string(), "/T", "/F"]).creation_flags(0x0800_0000).status();
    }
    #[cfg(unix)]
    {
        let _ = path::program("kill").args(["-TERM", "--", &format!("-{pid}")]).status();
    }
}

pub fn progress(s: &AppState) -> f32 {
    let counted = s.setup.steps.iter().filter(|st| st.work || !matches!(st.state, StepState::Ok | StepState::Skipped));
    let (mut total, mut done) = (0.0, 0.0);
    // A finished step weighs what it wrote and a running one at least that, so a size guessed wrong never jumps.
    for st in counted {
        let (weight, part) = match (st.state, st.written) {
            (StepState::Waiting, _) => (st.gb, 0.0),
            (StepState::Running, Some(w)) => {
                let weight = st.gb.max(w);
                (weight, w.min(weight * 0.97))
            }
            (StepState::Running, None) => (st.gb, st.gb * st.done),
            (_, Some(w)) => (w.max(0.01), w.max(0.01)),
            (_, None) => (st.gb, st.gb),
        };
        total += weight;
        done += part;
    }
    if total > 0.0 {
        return (done / total).clamp(0.0, 1.0);
    }
    let steps = s.setup.steps.len().max(1) as f32;
    s.setup.steps.iter().filter(|st| !matches!(st.state, StepState::Waiting | StepState::Running)).count() as f32
        / steps
}

pub fn current(s: &AppState) -> Option<&Step> {
    s.setup.steps.iter().find(|st| st.state == StepState::Running)
}

fn size(gb: f32) -> String {
    if gb < 1.0 { format!("{:.0} MB", gb * 1000.0) } else { format!("{gb:.1} GB") }
}

/// The running step's bytes against its size, as setup measures them; the tools' own output stays in the log.
pub fn status_line(s: &AppState) -> String {
    current(s)
        .and_then(|st| st.written.filter(|w| *w >= 0.001).map(|w| (w, st.total.filter(|of| w < *of))))
        .map(|(w, total)| match total {
            Some(of) => tf("setup.downloaded", &[("done", &size(w)), ("total", &size(of))]),
            None => tf("setup.downloaded_so_far", &[("done", &size(w))]),
        })
        .unwrap_or_default()
}

/// "Installing ZONOS3-Mini: environment" while a module is added; `None` for an update of the runtime.
pub fn installing(s: &AppState) -> Option<String> {
    let name = component(s.setup.adding.as_deref()?)?.label();
    let step = current(s).map(Step::name).unwrap_or_else(|| t("setup.starting"));
    let short = step.strip_prefix(&name).map(|rest| rest.trim_start_matches([':', '：', ' ', '\u{a0}']));
    let written = status_line(s);
    let step = if short == Some("") && !written.is_empty() {
        &written
    } else {
        short.filter(|rest| !rest.is_empty()).unwrap_or(&step)
    };
    Some(tf("setup.card_installing", &[("name", &name), ("step", &step)]))
}

pub fn panel(s: &AppState, p: Palette) -> El {
    let mut list = col().key("setup-steps").w_full().gap(6.0);
    for st in &s.setup.steps {
        let mark = match st.state {
            StepState::Waiting => el().size(10.0, 10.0).radius(5.0).border(1.0, p.text_faint),
            StepState::Running => status_dot(p, Tone::Accent, true),
            StepState::Ok => icon_el(&icons::CHECK, 13.0, p.ok),
            StepState::Failed => icon_el(&icons::ALERT, 13.0, p.bad),
            StepState::Skipped => el().size(10.0, 2.0).fill(p.text_faint),
        };
        let color = match st.state {
            StepState::Waiting | StepState::Skipped => p.text_faint,
            StepState::Failed => p.bad,
            _ => p.text,
        };
        let mut r = col().w_full().gap(2.0).child(
            row()
                .w_full()
                .gap(10.0)
                .center_y()
                .child(el().w(16.0).center().child(mark))
                .child(text(st.name()).font(ty::LABEL).color(color)),
        );
        if st.state == StepState::Failed && s.setup.phase != Phase::Finished(true) {
            let why = reason_sentence(st.kind.as_deref().unwrap_or("other"));
            r = r.child(text(why).font(ty::CAPTION).color(p.text_dim).wrap().pl(26.0));
        }
        list = list.child(r);
    }
    let mut c = col().key("setup-panel").w_full().gap(12.0);
    if running(s) {
        c = c.child(progress_bar(p, (!s.setup.steps.is_empty()).then(|| progress(s))));
    }
    c = c.child(list);
    let line = status_line(s);
    if running(s) && !line.is_empty() {
        c = c.child(text(line).font(ty::CAPTION).color(p.text_dim).truncate());
    }
    if s.setup.show_log && !s.setup.log.is_empty() {
        // One line each, cut with an ellipsis: a long path or a progress bar never widens the card.
        let start = s.setup.log.len().saturating_sub(14);
        let mut body = col().key("setup-log").w_full().padding(10.0).radius(8.0).fill(p.well).gap(2.0);
        for line in s.setup.log.iter().skip(start) {
            body = body.child(text(line.clone()).font(ty::CAPTION).color(p.text_dim).truncate().w_full().min_w(0.0));
        }
        c = c.child(body);
    }
    c
}

/// Opens the file the last run wrote its output to; the failure is told in a toast.
pub fn open_log(s: &mut AppState) {
    let Some(file) = s.setup.log_file.clone() else { return };
    if let Err(e) = super::speak::open_file(&file) {
        super::shell::toast(s, Tone::Danger, e);
    }
}

pub fn toggle_log(s: &mut AppState) {
    s.setup.show_log = !s.setup.show_log;
}

pub fn scene_running(s: &mut AppState) {
    let states = [
        StepState::Ok,
        StepState::Ok,
        StepState::Ok,
        StepState::Running,
        StepState::Waiting,
        StepState::Waiting,
        StepState::Waiting,
        StepState::Waiting,
    ];
    let plan = [
        ("toolchain", "System tools"),
        ("applio_source", "Voice training tools: source"),
        ("engine_env", "Speech engine"),
        ("omnivoice", "OmniVoice: model"),
        ("whisper", "Speech recognition (Whisper)"),
        ("zero_shot_vc", "Native accent converter"),
        ("applio_env", "Voice training tools: environment"),
        ("runtime_toml", "Finishing"),
    ];
    s.setup.phase = Phase::Running;
    s.setup.steps = plan
        .iter()
        .zip(states)
        .map(|((id, label), state)| Step {
            id: (*id).into(),
            label: (*label).into(),
            done: if state == StepState::Running { 0.41 } else { 0.0 },
            kind: None,
            gb: if state == StepState::Running { 3.3 } else { 1.0 },
            work: true,
            written: (state == StepState::Running).then_some(1.35),
            total: Some(3.3),
            state,
        })
        .collect();
    s.setup.log = [
        "== Speech model ==",
        "OmniVoice model: downloading k2-fsa/OmniVoice (about 3.3 GB, resumable)...",
        "model.safetensors:  41%|████      | 1.35G/3.30G [00:42<01:01, 31.8MB/s]",
    ]
    .iter()
    .map(|l| (*l).to_owned())
    .collect();
    s.setup.show_log = true;
}

pub fn scene_repair_failed(s: &mut AppState) {
    scene_running(s);
    for step in &mut s.setup.steps {
        step.state = StepState::Ok;
    }
    s.setup.steps[3].state = StepState::Failed;
    s.setup.steps[3].kind = Some("server".into());
    s.setup.steps[7].state = StepState::Skipped;
    s.setup.show_log = false;
    s.setup.repairing = true;
    s.setup.phase = Phase::Finished(false);
}

/// The full plan of a first setup with every component, as setup.py sends it; Character voices did not install.
/// A module installs from Settings while the rest of the app stays open.
pub fn demo_adding(s: &mut AppState) {
    scene_running(s);
    s.setup.adding = Some("dots".into());
    s.shell.engine =
        super::shell::EngineStatus::Stopped { code: None, detail: crate::i18n::Said::key("setup.engine_paused") };
}

pub fn scene_finished_missing(s: &mut AppState) {
    let plan = [
        ("toolchain", "System tools"),
        ("applio_source", "Voice training: source"),
        ("engine_env", "Speech engine"),
        ("omnivoice", "OmniVoice: model"),
        ("whisper", "Speech recognition (Whisper)"),
        ("separation", "Music removal model"),
        ("llama", "Language model runtime"),
        ("translation", "Translation model"),
        ("better_translation", "Better translation model"),
        ("cast_model", "Character voices: model"),
        ("zero_shot_vc", "Native accent converter"),
        ("holos_env", "Ukrainian speech: environment"),
        ("holos_models", "Ukrainian speech: models"),
        ("voxcpm_env", "VoxCPM2: environment"),
        ("voxcpm_models", "VoxCPM2: model"),
        ("chatterbox_env", "Chatterbox: environment"),
        ("chatterbox_models", "Chatterbox: model"),
        ("zonos_env", "ZONOS3-Mini: environment"),
        ("zonos_models", "ZONOS3-Mini: model"),
        ("dots_env", "dots.tts: environment"),
        ("dots_models", "dots.tts: model"),
        ("qwen_env", "Qwen3-TTS: environment"),
        ("qwen_models", "Qwen3-TTS: model"),
        ("applio_env", "Voice training: environment"),
        ("applio_models", "Voice training: models"),
        ("runtime_toml", "Finishing"),
    ];
    s.setup.phase = Phase::Finished(true);
    s.setup.steps = plan
        .iter()
        .map(|(id, label)| {
            let (state, kind) = match *id {
                "cast_model" => (StepState::Failed, Some("server".to_owned())),
                _ => (StepState::Ok, None),
            };
            Step {
                id: (*id).into(),
                label: (*label).into(),
                state,
                kind,
                gb: 1.0,
                done: 0.0,
                work: true,
                written: None,
                total: None,
            }
        })
        .collect();
    s.setup.missing = vec![("cast".into(), "server".into())];
}

/// `None` until the size of every chosen component is known.
pub fn chosen_gb(s: &AppState) -> Option<f32> {
    let chosen = COMPONENTS.iter().filter(|c| c.id == "speech" || selected(s, c.id));
    let sum: Option<f32> = chosen.map(|c| s.setup.sizes.get(c.id).copied()).sum();
    let twice = s.setup.shared.iter().map(|(gb, ids)| {
        let times = ids.iter().filter(|id| selected(s, id)).count();
        gb * times.saturating_sub(1) as f32
    });
    Some(sum? - twice.sum::<f32>())
}

pub(super) fn with_size(name: &str, size: Option<String>) -> String {
    size.map_or_else(|| name.to_owned(), |size| tf("setup.choose_item", &[("name", &name), ("size", &size)]))
}

fn offered(s: &AppState, id: &str) -> bool {
    id != "speech" && (!super::receiver::on(s) || super::receiver::needs(id))
}

fn selected(s: &AppState, id: &str) -> bool {
    !s.setup.left_out.iter().any(|x| x == id) && !voicemodels::cannot_install(s, id)
}

/// Every part is selected, but for those that few computers can run.
fn everything(s: &AppState) -> bool {
    COMPONENTS.iter().all(|c| !offered(s, c.id) || selected(s, c.id) || SPECIAL_HARDWARE.contains(&c.id))
}

fn toggle_all(s: &mut AppState) {
    let all = everything(s);
    if no_model(s) {
        toggle_no_model(s);
    }
    let special = |id: &str| SPECIAL_HARDWARE.contains(&id);
    let keep = SPEECH_MODELS.iter().copied().find(|m| offered(s, m) && selected(s, m) && !special(m));
    let keep = keep.unwrap_or(if super::receiver::on(s) { "zonos" } else { "omnivoice" });
    let kept = |id: &str| match offered(s, id) {
        true if special(id) => !all && selected(s, id),
        true => !all || id == keep,
        false => id == "speech",
    };
    let left_out = COMPONENTS.iter().filter(|c| !kept(c.id)).map(|c| c.id.to_owned()).collect();
    leave_out(s, left_out);
}

pub(super) fn leave_out(s: &mut AppState, parts: Vec<String>) {
    s.setup.left_out = parts;
    s.setup.with_model = None;
}

fn has_model(s: &AppState) -> bool {
    SPEECH_MODELS.iter().any(|id| offered(s, id) && selected(s, id))
}

/// Only where the cloud makes speech without one.
fn can_go_without(s: &AppState) -> bool {
    super::cloud::exists(s) && !super::receiver::on(s)
}

/// "No voice model now" is selected.
fn no_model(s: &AppState) -> bool {
    can_go_without(s) && s.setup.with_model.is_some() && !has_model(s)
}

/// Why setup cannot start with what is selected.
pub(super) fn unchosen(s: &AppState) -> Option<String> {
    (!has_model(s) && !no_model(s)).then(|| match can_go_without(s) {
        true => tf("setup.choose_model", &[("name", &t("setup.no_model"))]),
        false => t("setup.one_model_help"),
    })
}

fn toggle_no_model(s: &mut AppState) {
    if no_model(s) {
        let was = s.setup.with_model.take().unwrap_or_default();
        let left_out = was.into_iter().filter(|id| !selected(s, id)).collect();
        leave_out(s, left_out);
        if !has_model(s) {
            s.setup.left_out.retain(|id| id != "omnivoice");
        }
    } else {
        let all = COMPONENTS.iter().map(|c| c.id).filter(|id| *id != "speech");
        s.setup.with_model = Some(std::mem::replace(&mut s.setup.left_out, all.map(str::to_owned).collect()));
    }
}

pub(super) fn demo_with_cloud(s: &mut AppState) {
    super::cloud::demo_open(s);
    s.shell.components = None;
}

pub(super) fn demo_no_model(s: &mut AppState) {
    demo_with_cloud(s);
    toggle_no_model(s);
}

fn no_model_row(s: &AppState, p: Palette) -> El {
    let check = super::voices::kit::checkbox_if(&p, no_model(s), true, &t("setup.no_model"), toggle_no_model);
    col()
        .key("component-none")
        .w_full()
        .gap(2.0)
        .child(check)
        .child(text(t("setup.no_model_what")).font(ty::CAPTION).color(p.text_faint).wrap().pl(32.0))
}

pub fn chooser(s: &AppState, p: Palette) -> El {
    use super::voices::kit;
    let ruled_out = no_model(s);
    let models_on = SPEECH_MODELS.iter().filter(|m| selected(s, m)).count();
    let row_for = |c: &'static Component| {
        let id = c.id;
        let required = id == "speech";
        let on = required || selected(s, id);
        let label = with_size(&c.label(), measured(s, id));
        let label = match id {
            "speech" => tf("setup.choose_item_required", &[("name", &label)]),
            "omnivoice" | "ukrainian" => tf("setup.choose_item_non_commercial", &[("name", &label)]),
            _ => label,
        };
        let out = ruled_out && SPEECH_MODELS.contains(&id);
        let last_model = on && models_on == 1 && SPEECH_MODELS.contains(&id) && !can_go_without(s);
        let locked = required || last_model;
        let mut check = kit::checkbox_if(&p, on, !locked, &label, move |s: &mut AppState| {
            if let Some(i) = s.setup.left_out.iter().position(|x| x == id) {
                s.setup.left_out.remove(i);
            } else {
                s.setup.left_out.push(id.to_owned());
            }
        });
        if locked {
            check = check.help(if required { t("setup.required_help") } else { t("setup.one_model_help") });
        }
        if out {
            check = kit::checkbox_out(&p, &label, tf("setup.no_model_locks", &[("name", &t("setup.no_model"))]));
        }
        let unfit = voicemodels::why_not_installed(s, id);
        if let Some(why) = &unfit {
            check = kit::checkbox_out(&p, &label, why.clone());
        }
        let out = out || unfit.is_some();
        let unfit = unfit.map(|why| text(why).font(ty::CAPTION).color(p.text_dim).wrap().pl(32.0).a11y_hidden());
        let what = text(super::receiver::part_what(s, c)).font(ty::CAPTION).color(p.text_faint).wrap().pl(32.0);
        let what = what.opacity(if out { 0.75 } else { 1.0 });
        col().key(format!("component-{id}")).w_full().gap(2.0).child(check).child(what).children(unfit)
    };
    let mut list = col().key("setup-components").w_full().gap(10.0);
    let receiver = super::receiver::on(s);
    if !receiver {
        list = list.children(component("speech").map(row_for));
    }
    let heading = if can_go_without(s) { t("setup.models_heading_cloud") } else { t("setup.models_heading") };
    list = list.child(text(heading).font(ty::OVERLINE).color(p.text_faint).pt(4.0));
    list = list.children(can_go_without(s).then(|| no_model_row(s, p)));
    let offered = |id: &str| offered(s, id);
    for c in COMPONENTS.iter().filter(|c| offered(c.id) && SPEECH_MODELS.contains(&c.id)) {
        list = list.child(row_for(c));
    }
    list = list.child(text(t("setup.more_heading")).font(ty::OVERLINE).color(p.text_faint).pt(4.0));
    for c in COMPONENTS.iter().filter(|c| offered(c.id) && !SPEECH_MODELS.contains(&c.id)) {
        list = list.child(row_for(c));
    }
    let all = everything(s);
    col()
        .w_full()
        .gap(10.0)
        .child(
            row()
                .w_full()
                .center_y()
                .justify_between()
                .child(
                    text(with_size(&t("setup.what_to_install"), chosen_gb(s).map(|gb| format!("{gb:.0}"))))
                        .font(ty::LABEL)
                        .color(p.text),
                )
                .child(
                    super::components::Button::new(if all { t("setup.only_required") } else { t("setup.everything") })
                        .ghost()
                        .small()
                        .key(if all { "components-required" } else { "components-all" })
                        .on_press(toggle_all)
                        .build(p),
                ),
        )
        .child(list)
        .child(
            text(if receiver { t("receiver.later") } else { t("setup.later") })
                .font(ty::CAPTION)
                .color(p.text_dim)
                .wrap(),
        )
}

pub(super) fn turned_off(s: &AppState, id: &str) -> bool {
    s.shell.components_off.iter().any(|c| c == id)
}

pub fn install_card(s: &AppState, p: Palette, id: &str, needed_for: &str) -> El {
    use super::components::{Button, glass_card};
    let Some(c) = component(id) else { return el() };
    if turned_off(s, id) {
        let row_ = row()
            .key(format!("install-card-{id}"))
            .w_full()
            .px(14.0)
            .py(12.0)
            .gap(12.0)
            .center_y()
            .child(icon_el(&icons::SPARKLE, 16.0, p.accent))
            .child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(4.0)
                    .child(text(tf("setup.card_off_title", &[("name", &c.label())])).font(ty::LABEL).color(p.text))
                    .child(text(t("setup.card_off_text")).font(ty::CAPTION).color(p.text_dim).wrap()),
            )
            .child(
                Button::new(t("setup.modules"))
                    .ghost()
                    .small()
                    .key(format!("install-{id}-modules"))
                    .on_press_tx(super::settings::open_modules)
                    .build(p),
            );
        return glass_card(p).w_full().child(row_);
    }
    let this = s.setup.adding.as_deref() == Some(id);
    let mut info = col().grow(1.0).min_w(0.0).gap(4.0);
    let button: Option<El> = if running(s) && this {
        info = info
            .child(text(installing(s).unwrap_or_else(|| c.label())).font(ty::LABEL).color(p.text))
            .child(text(status_line(s)).font(ty::CAPTION).color(p.text_dim).truncate())
            .child(el().w_full().pt(4.0).child(progress_bar(p, Some(progress(s)))));
        Some(
            Button::new(t("setup.cancel"))
                .ghost()
                .small()
                .key(format!("install-{id}-cancel"))
                .on_press(cancel)
                .build(p),
        )
    } else {
        let stopped = this && s.setup.phase == Phase::Stopped;
        let missing = s.setup.missing.iter().find(|(m, _)| m == id).map(|(_, kind)| kind.clone());
        let failed = missing.is_some() || this && matches!(s.setup.phase, Phase::Error(_) | Phase::Finished(false));
        let install_label =
            measured(s, id).map_or_else(|| t("setup.install"), |size| tf("setup.install_size", &[("size", &size)]));
        let about = if needed_for.is_empty() {
            tf("setup.card_text", &[("what", &c.what())])
        } else {
            tf("setup.card_text_why", &[("why", &needed_for), ("what", &c.what())])
        };
        info = info
            .child(text(tf("setup.card_missing_title", &[("name", &c.label())])).font(ty::LABEL).color(p.text))
            .child(text(about).font(ty::CAPTION).color(p.text_dim).wrap());
        if failed {
            let kind = missing.or_else(|| s.setup.steps.iter().find_map(|st| st.kind.clone()));
            let why = plain_reason(kind.as_deref().unwrap_or("other"));
            info =
                info.child(text(tf("setup.last_attempt", &[("reason", &why)])).font(ty::CAPTION).color(p.bad).wrap());
            if s.setup.log_file.is_some() && !running(s) {
                info = info.child(
                    row().child(
                        Button::new(t("setup.open_log"))
                            .ghost()
                            .small()
                            .key(format!("install-{id}-log"))
                            .on_press(open_log)
                            .build(p),
                    ),
                );
            }
        } else if stopped {
            info = info.child(text(t("setup.stopped")).font(ty::CAPTION).color(p.text_dim).wrap());
        }
        let id_owned = id.to_owned();
        Some(
            Button::new(if failed { t("setup.try_again") } else { install_label })
                .primary()
                .small()
                .icon(&icons::SPARKLE)
                .key(format!("install-{id}"))
                .disabled(running(s))
                .help(if running(s) { t("setup.busy_help") } else { String::new() })
                .on_press(move |s| install(s, &id_owned))
                .build(p),
        )
    };
    let row_ = row()
        .key(format!("install-card-{id}"))
        .w_full()
        .px(14.0)
        .py(12.0)
        .gap(12.0)
        .center_y()
        .child(icon_el(&icons::SPARKLE, 16.0, p.accent))
        .child(info)
        .children(button);
    glass_card(p).w_full().child(row_)
}

pub fn install_line(s: &AppState, p: Palette, id: &str, what: &str) -> El {
    install_line_says(s, p, id, what, None)
}

/// [`install_line`] with its own sentence in place of "<what> needs <component>".
pub fn install_line_says(s: &AppState, p: Palette, id: &str, what: &str, says: Option<String>) -> El {
    use super::components::Button;
    let Some(c) = component(id) else { return el() };
    let this = s.setup.adding.as_deref() == Some(id) && running(s);
    let id_owned = id.to_owned();
    if turned_off(s, id) {
        return row()
            .key(format!("install-line-{id}"))
            .w_full()
            .gap(8.0)
            .center_y()
            .child(
                text(tf("setup.line_off", &[("what", &what), ("name", &c.in_sentence())]))
                    .font(ty::CAPTION)
                    .color(p.text_dim)
                    .grow(1.0)
                    .min_w(0.0)
                    .wrap(),
            )
            .child(
                Button::new(t("setup.modules"))
                    .ghost()
                    .small()
                    .key(format!("install-line-{id}-modules"))
                    .on_press_tx(super::settings::open_modules)
                    .build(p),
            );
    }
    let line = if this {
        tf("setup.line_installing", &[("name", &c.label()), ("pct", &format!("{:.0}", progress(s) * 100.0))])
    } else {
        says.unwrap_or_else(|| tf("setup.line_needs", &[("what", &what), ("name", &c.in_sentence())]))
    };
    row()
        .key(format!("install-line-{id}"))
        .w_full()
        .gap(8.0)
        .center_y()
        .child(text(line).font(ty::CAPTION).color(p.text_dim).grow(1.0).min_w(0.0).wrap())
        .children((!this).then(|| {
            Button::new(t("setup.install"))
                .ghost()
                .small()
                .key(format!("install-line-{id}-go"))
                .disabled(running(s))
                .on_press(move |s| install(s, &id_owned))
                .build(p)
        }))
}

pub fn is_missing(s: &AppState, id: &str) -> bool {
    s.setup.missing.iter().any(|(m, _)| m == id)
}

/// Setup's log keeps the technical message; the app says only this, inside a sentence.
fn plain_reason(kind: &str) -> String {
    match kind {
        "server" => t("setup.reason.server"),
        "disk" => t("setup.reason.disk"),
        "busy" => t("setup.reason.busy"),
        "incomplete" => t("setup.reason.incomplete"),
        _ => t("setup.reason.unknown"),
    }
}

/// [`plain_reason`] as a sentence of its own.
fn reason_sentence(kind: &str) -> String {
    match kind {
        "server" => t("setup.reason_sentence.server"),
        "disk" => t("setup.reason_sentence.disk"),
        "busy" => t("setup.reason_sentence.busy"),
        "incomplete" => t("setup.reason_sentence.incomplete"),
        _ => t("setup.reason_sentence.unknown"),
    }
}

pub fn missing_line(id: &str, kind: &str) -> String {
    let label = component(id).map_or_else(|| id.to_owned(), Component::label);
    tf("setup.did_not_install", &[("name", &label), ("reason", &plain_reason(kind))])
}

/// One line per optional component that did not install, each with a Retry that installs just that one; those in
/// `except` are left out (their own install card is on the screen).
pub fn missing_list(s: &AppState, p: Palette, except: &[&str]) -> Option<El> {
    use super::components::Button;
    let shown: Vec<_> = s.setup.missing.iter().filter(|(id, _)| !except.contains(&id.as_str())).collect();
    if shown.is_empty() {
        return None;
    }
    let mut list = col().key("setup-missing").w_full().gap(6.0);
    for (id, why) in shown {
        let id_owned = id.clone();
        list = list.child(
            row()
                .key(format!("missing-{id}"))
                .w_full()
                .gap(8.0)
                .center_y()
                .child(text(missing_line(id, why)).font(ty::CAPTION).color(p.text_dim).grow(1.0).min_w(0.0).wrap())
                .child(
                    Button::new(t("setup.retry"))
                        .ghost()
                        .small()
                        .icon(&icons::REFRESH)
                        .key(format!("missing-{id}-retry"))
                        .disabled(running(s))
                        .on_press(move |s| install(s, &id_owned))
                        .build(p),
                ),
        );
    }
    Some(list)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn setup_runs_only_on_a_python_of_uvs_own() {
        let res = FullPath::full(env!("CARGO_MANIFEST_DIR")).unwrap();
        let (uv, script) = (res.join("uv"), res.join("setup.py"));
        let cmd = command_with(&uv, &res, &script, &["--sizes".into()]).unwrap();
        let args: Vec<_> = cmd.get_args().collect();
        let python = args.iter().position(|arg| *arg == "python").unwrap();
        assert!(args[..python].contains(&"--managed-python".as_ref()), "{args:?}");
        assert_eq!(args.last().unwrap(), &"--sizes");
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn everything_leaves_out_what_most_computers_cannot_run() {
        let mut s = AppState::default();
        assert!(!selected(&s, "zonos_small"));
        toggle_all(&mut s);
        assert_eq!(s.setup.left_out, SPECIAL_HARDWARE);
        assert!(everything(&s));
        toggle_all(&mut s);
        let left: Vec<_> = COMPONENTS.iter().map(|c| c.id).filter(|id| selected(&s, id)).collect();
        assert_eq!(left, ["speech", "omnivoice"]);
        s.setup.left_out.retain(|id| id != "zonos_small");
        toggle_all(&mut s);
        assert!(s.setup.left_out.is_empty(), "one selected by hand stays");
        assert_eq!(stopped_message(Some("hardware")), Said::key("setup.stopped_hardware"));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_model_that_this_computer_cannot_run_cannot_be_selected_and_setup_is_not_asked_for_it() {
        const WHY: &str = "Needs Linux and a very large graphics card.";
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let small = |rt: &Shown| boxes(rt).into_iter().find(|b| b.name.starts_with("ZONOS3-Small")).unwrap();
        let asks = |s: &AppState| chosen_args(s)[1].to_string_lossy().contains("zonos_small");
        for has_cloud in [false, true] {
            let mut s = AppState::default();
            super::super::onboarding::base(&mut s);
            if has_cloud {
                demo_with_cloud(&mut s);
            } else {
                super::super::cloud::demo_closed(&mut s);
            }
            feed(&mut s, serde_json::json!({"event": "sizes", "gb": {}, "cannot_run": []}));
            let mut rt = shown(s);
            press(&mut rt, "zonos_small");
            assert!(small(&rt).checked && asks(&rt.state), "a computer that can run it");

            rt.update(|s, _| feed(s, serde_json::json!({"event": "sizes", "gb": {}, "cannot_run": ["zonos_small"]})));
            rt.frame(0.1);
            let why = if has_cloud { format!("{WHY} The cloud can run it.") } else { WHY.to_owned() };
            assert_eq!((small(&rt).checked, small(&rt).help), (false, why));
            assert!(!asks(&rt.state), "it was selected before setup said so");
            press(&mut rt, "zonos_small");
            assert!(!small(&rt).checked && !asks(&rt.state));

            rt.update(|s, _| s.shell.components = Some(vec!["zonos_small".into()]));
            rt.frame(0.1);
            assert!(small(&rt).checked, "it is installed");
        }
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn setup_without_a_voice_model_installs_only_the_engine() {
        let mut s = AppState::default();
        let was = s.setup.left_out.clone();
        super::super::cloud::demo_open(&mut s);
        assert!(!no_model(&s) && !chosen_args(&s).contains(&NO_MODEL.into()));
        toggle_no_model(&mut s);
        assert!(no_model(&s));
        assert_eq!(chosen_args(&s), ["--components", "speech", NO_MODEL]);
        s.setup.left_out.retain(|id| id != "training");
        assert_eq!(chosen_args(&s), ["--components", "speech,training", NO_MODEL]);
        toggle_no_model(&mut s);
        assert_eq!((no_model(&s), &s.setup.left_out), (false, &was), "a second press takes it back");
        toggle_no_model(&mut s);
        toggle_all(&mut s);
        assert!(!no_model(&s) && everything(&s) && !selected(&s, "zonos_small"));

        toggle_no_model(&mut s);
        super::super::cloud::demo_closed(&mut s);
        assert!(!can_go_without(&s) && !chosen_args(&s).contains(&NO_MODEL.into()));
        assert_eq!(unchosen(&s), Some(t("setup.one_model_help")));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_models_selected_before_come_back() {
        let mut s = AppState::default();
        super::super::cloud::demo_open(&mut s);
        s.setup.left_out = ["omnivoice", "voxcpm", "zonos", "tracks"].map(str::to_owned).into();
        let was: Vec<_> = COMPONENTS.iter().map(|c| c.id).filter(|id| selected(&s, id)).collect();
        toggle_no_model(&mut s);
        s.setup.left_out.retain(|id| id != "tracks");
        toggle_no_model(&mut s);
        let back: Vec<_> = COMPONENTS.iter().map(|c| c.id).filter(|id| selected(&s, id) && *id != "tracks").collect();
        assert_eq!(back, was);
        assert!(selected(&s, "tracks"), "a part selected in the meantime stays");

        s.setup.left_out = COMPONENTS.iter().map(|c| c.id.to_owned()).collect();
        assert!(!no_model(&s) && unchosen(&s).is_some(), "without that choice setup waits for a choice");
        toggle_no_model(&mut s);
        assert!(no_model(&s) && unchosen(&s).is_none());
        toggle_no_model(&mut s);
        assert!(selected(&s, "omnivoice"), "there was none before");
    }

    #[test]
    fn a_new_installation_takes_omnivoice_and_says_what_it_is_for() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        for cloud in [false, true] {
            let mut s = AppState::default();
            super::super::onboarding::base(&mut s);
            if cloud {
                demo_with_cloud(&mut s);
            } else {
                super::super::cloud::demo_closed(&mut s);
            }
            assert!(!no_model(&s) && unchosen(&s).is_none());
            let none = can_go_without(&s);
            assert_eq!(none, cloud && !crate::flavor::APP_STORE);
            let rows = boxes(&shown(s));
            let omnivoice = rows.iter().position(|b| b.name == "OmniVoice · non-commercial use only").unwrap();
            assert_eq!(
                (rows[omnivoice].checked, rows[omnivoice].disabled),
                (true, !none),
                "at least one without the cloud"
            );
            let selected: Vec<_> = rows.iter().filter(|b| b.checked).map(|b| b.name.as_str()).collect();
            let is_model =
                |name: &str| SPEECH_MODELS.iter().any(|id| name.starts_with(&component(id).unwrap().label()));
            assert_eq!(selected.iter().filter(|name| is_model(name)).count(), 1, "{selected:?}");
            assert!(crate::flavor::APP_STORE || selected.contains(&"Translation"), "{selected:?}");
            let only: Vec<_> = rows.iter().filter(|b| b.name.contains("non-commercial")).map(|b| &b.name).collect();
            assert_eq!(only, ["OmniVoice · non-commercial use only", "Ukrainian speech · non-commercial use only"]);
            let above = &rows[omnivoice - 1];
            let expected = if none { ("No voice model now", false) } else { ("Speech engine · required", true) };
            assert_eq!((above.name.as_str(), above.checked), expected);
        }
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn the_models_cannot_be_selected_beside_no_model() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        super::super::onboarding::base(&mut s);
        demo_no_model(&mut s);
        let mut rt = shown(s);
        let models: Vec<_> = SPEECH_MODELS.iter().map(|id| component(id).unwrap().label()).collect();
        let why = "Turn off “No voice model now” to choose a model.";
        let rows = boxes(&rt);
        let (out, rest): (Vec<_>, Vec<_>) = rows.iter().partition(|b| b.help == why);
        assert_eq!(out.len(), models.len());
        assert!(out.iter().all(|b| b.disabled && !b.checked && models.iter().any(|m| b.name.starts_with(m.as_str()))));
        assert!(rest.iter().all(|b| b.disabled == b.name.contains("required")));

        press(&mut rt, "voxcpm");
        assert!(no_model(&rt.state) && !selected(&rt.state, "voxcpm"), "a press does nothing");
        for _ in 0..40 {
            rt.key(rune::KeyEvent { key: rune::Key::Tab, mods: Default::default() });
            rt.frame(0.02);
            if rt.elements().iter().any(|e| e.focused && e.path.contains("component-voxcpm")) {
                break;
            }
        }
        assert!(rt.elements().iter().any(|e| e.focused && e.path.contains("component-voxcpm")), "Tab misses it");

        press(&mut rt, "none");
        assert!(selected(&rt.state, "omnivoice") && boxes(&rt).iter().all(|b| b.help != why));
        for id in SPEECH_MODELS {
            if selected(&rt.state, id) {
                press(&mut rt, id);
            }
        }
        assert!(!no_model(&rt.state));
        let start = nodes(&rt).into_iter().find(|b| b.name == t("onboarding.run_setup")).unwrap();
        assert!(start.disabled && start.help == "Choose a model, or turn on “No voice model now”.", "{}", start.help);
    }

    type Shown = rune::runtime::Runtime<AppState>;

    fn shown(s: AppState) -> Shown {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = Shown::with_text(s, crate::ui::view, (1040.0, 2400.0), env, text);
        rt.frame(0.0);
        while rt.frame(0.1) {}
        rt
    }

    struct Node {
        role: String,
        name: String,
        #[cfg(not(feature = "appstore"))]
        help: String,
        checked: bool,
        disabled: bool,
    }

    /// What a screen reader gets.
    fn nodes(rt: &Shown) -> Vec<Node> {
        fn walk(node: &serde_json::Value, out: &mut Vec<Node>) {
            let get = |key: &str| node[key].as_str().unwrap_or_default().to_owned();
            let is = |state: &str| node["states"].as_array().is_some_and(|all| all.iter().any(|s| s == state));
            let (checked, disabled) = (is("checked"), is("disabled"));
            out.push(Node {
                role: get("role"),
                name: get("name"),
                #[cfg(not(feature = "appstore"))]
                help: get("description"),
                checked,
                disabled,
            });
            node["children"].as_array().into_iter().flatten().for_each(|child| walk(child, out));
        }
        let mut out = Vec::new();
        walk(&rt.accessibility_json(), &mut out);
        out
    }

    fn boxes(rt: &Shown) -> Vec<Node> {
        nodes(rt).into_iter().filter(|n| n.role == "check-box").collect()
    }

    #[cfg(not(feature = "appstore"))]
    fn press(rt: &mut Shown, id: &str) {
        let path = format!("component-{id}/checkbox");
        let [x, y, w, h] = rt.elements().into_iter().find(|e| e.path.ends_with(&path)).expect(id).rect;
        rt.pointer_move(x + w / 2.0, y + h / 2.0);
        rt.pointer_down(x + w / 2.0, y + h / 2.0);
        rt.pointer_up(x + w / 2.0, y + h / 2.0);
        rt.frame(0.1);
    }

    #[test]
    fn step_names_follow_the_app_language() {
        crate::i18n::set_for_thread(crate::i18n::Lang::Uk);
        let step = |id: &str| Step {
            id: id.into(),
            label: "from setup".into(),
            state: StepState::Waiting,
            kind: None,
            gb: 0.0,
            done: 0.0,
            work: true,
            written: None,
            total: None,
        };
        assert_eq!(step("chatterbox_env").name(), "Chatterbox: середовище");
        assert_eq!(step("zonos_env").name(), "ZONOS3-Mini: середовище");
        assert_eq!(step("dots_models").name(), "dots.tts: модель");
        assert_eq!(step("engine_env").name(), "Мовленнєвий рушій");
        assert_eq!(step("remove_voxcpm").name(), "from setup");
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        assert_eq!(step("voxcpm_models").name(), "VoxCPM2: model");
    }

    fn feed(s: &mut AppState, v: serde_json::Value) {
        on_line(s, format!("@@mimvox {v}"));
    }

    #[test]
    fn a_size_shows_only_once_setup_measured_it() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        s.setup.left_out = COMPONENTS.iter().map(|c| c.id.to_owned()).filter(|id| id != "zonos").collect();
        assert_eq!((measured(&s, "zonos"), chosen_gb(&s)), (None, None));
        feed(&mut s, serde_json::json!({"event": "sizes", "gb": {"zonos": 2.69}}));
        assert_eq!((measured(&s, "zonos"), chosen_gb(&s)), (Some("2.7".into()), None));
        feed(&mut s, serde_json::json!({"event": "sizes", "gb": {"zonos": 2.5, "speech": 9.5}}));
        assert_eq!(chosen_gb(&s), Some(12.0));
        assert_eq!(with_size("ZONOS3-Mini", measured(&s, "zonos")), "ZONOS3-Mini · 2.5 GB");
    }

    #[test]
    fn what_parts_share_counts_once_in_the_sum() {
        let mut s = AppState::default();
        let only = |s: &mut AppState, ids: &[&str]| {
            s.setup.left_out = COMPONENTS.iter().map(|c| c.id.to_owned()).filter(|id| !ids.contains(&&**id)).collect();
        };
        let gb = serde_json::json!({"speech": 9.5, "translation": 1.5, "better_translation": 5.5, "cast": 7.5});
        let shared = serde_json::json!([{"gb": 0.5, "components": ["translation", "better_translation", "cast"]}]);
        feed(&mut s, serde_json::json!({"event": "sizes", "gb": gb, "shared": shared}));
        for (ids, sum) in [
            (&[][..], 9.5),
            (&["cast"], 17.0),
            (&["translation", "cast"], 18.0),
            (&["translation", "better_translation", "cast"], 23.0),
        ] {
            only(&mut s, ids);
            assert_eq!(chosen_gb(&s), Some(sum), "{ids:?}");
        }
    }

    #[test]
    fn a_location_the_system_cannot_use_is_said_plainly() {
        assert_eq!(stopped_message(Some("path")), Said::key("setup.stopped_path"));
    }

    #[cfg(unix)]
    #[test]
    fn a_location_mimvox_cannot_write_in_is_refused_before_setup_starts() {
        use std::os::unix::fs::PermissionsExt;
        let dir = std::env::temp_dir().join(format!("mimvox-setup-read-only-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::set_permissions(&dir, std::fs::Permissions::from_mode(0o555)).unwrap();
        // root writes anywhere
        if std::fs::write(dir.join("probe"), b"").is_err() {
            let refused = handed_dir(&dir.join("mimvox")).unwrap_err();
            assert_eq!(super::super::onboarding::folder_refused(&refused), t("paths.save_denied"));
            assert_eq!(std::fs::read_dir(&dir).unwrap().count(), 0);
        }
        std::fs::set_permissions(&dir, std::fs::Permissions::from_mode(0o755)).unwrap();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn setup_is_handed_a_data_folder_with_its_links_followed() {
        let dir = std::env::temp_dir().join(format!("mimvox-setup-link-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("real place")).unwrap();
        std::os::unix::fs::symlink(dir.join("real place"), dir.join("link")).unwrap();
        let real = std::fs::canonicalize(dir.join("real place")).unwrap();
        let handed = handed_dir(&dir.join("link")).unwrap().unwrap();
        assert_eq!(handed.as_path(), real);
        assert_eq!(handed_dir(Path::new("")).unwrap(), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn progress_follows_the_running_step_and_skips_steps_already_done() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        let plan = serde_json::json!({"event": "plan", "steps": [
            {"id": "engine_env", "label": "Speech engine", "gb": 7.7},
            {"id": "chatterbox_env", "label": "Chatterbox: environment", "gb": 1.3},
            {"id": "chatterbox_models", "label": "Chatterbox: model", "gb": 3.0},
        ]});
        feed(&mut s, plan);
        assert_eq!(progress(&s), 0.0);
        feed(&mut s, serde_json::json!({"event": "step", "id": "engine_env", "state": "ok", "work": false}));
        assert_eq!(progress(&s), 0.0);
        feed(&mut s, serde_json::json!({"event": "step", "id": "chatterbox_env", "state": "run"}));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "chatterbox_env", "done": 0.5}));
        assert!((progress(&s) - 0.65 / 4.3).abs() < 1e-4);
    }

    #[test]
    fn a_step_that_wrote_less_than_its_size_does_not_jump_the_bar() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        let plan = serde_json::json!({"event": "plan", "steps": [
            {"id": "holos_env", "label": "Ukrainian speech: environment", "gb": 0.6},
            {"id": "holos_models", "label": "Ukrainian speech: models", "gb": 0.9},
            {"id": "chatterbox_env", "label": "Chatterbox: environment", "gb": 0.05},
        ]});
        feed(&mut s, plan);
        feed(&mut s, serde_json::json!({"event": "step", "id": "holos_env", "state": "run"}));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "holos_env", "done": 0.17, "gb": 0.1}));
        let running = progress(&s);
        feed(&mut s, serde_json::json!({"event": "step", "id": "holos_env", "state": "ok", "work": true, "gb": 0.1}));
        let after = progress(&s);
        assert!(after >= running && after - running < 0.05, "{running} -> {after}");
    }

    #[test]
    fn the_status_line_counts_what_the_step_downloaded() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        feed(
            &mut s,
            serde_json::json!({"event": "plan", "steps": [{"id": "holos_models", "label": "Ukrainian speech: models", "gb": 0.9}]}),
        );
        feed(&mut s, serde_json::json!({"event": "step", "id": "holos_models", "state": "run"}));
        on_line(&mut s, "Fetching 3 files:   0%|          | 0/3 [00:00<?, ?it/s]".into());
        assert_eq!(status_line(&s), "");
        feed(&mut s, serde_json::json!({"event": "progress", "id": "holos_models", "done": 0.46, "gb": 0.412}));
        assert_eq!(status_line(&s), "Downloaded 412 MB");
        feed(&mut s, serde_json::json!({"event": "size", "id": "holos_models", "gb": 0.9}));
        assert_eq!(status_line(&s), "Downloaded 412 MB of about 900 MB");
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_total_shows_only_once_setup_measured_it() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        s.setup.adding = Some("zonos".into());
        feed(
            &mut s,
            serde_json::json!({"event": "plan", "steps": [
                {"id": "zonos_env", "label": "ZONOS3-Mini: environment", "gb": 1.3},
                {"id": "zonos_models", "label": "ZONOS3-Mini: model", "gb": 2.4},
            ]}),
        );
        feed(&mut s, serde_json::json!({"event": "step", "id": "zonos_env", "state": "run"}));
        assert_eq!(installing(&s).as_deref(), Some("Installing ZONOS3-Mini: environment"));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "zonos_env", "done": 0.9, "gb": 1.2}));
        assert_eq!(status_line(&s), "Downloaded 1.2 GB");
        let before = progress(&s);
        feed(&mut s, serde_json::json!({"event": "progress", "id": "zonos_env", "done": 0.97, "gb": 2.6}));
        assert_eq!(status_line(&s), "Downloaded 2.6 GB");
        assert!(progress(&s) > before + 0.1, "{before} -> {}", progress(&s));
        feed(&mut s, serde_json::json!({"event": "size", "id": "zonos_env", "gb": 8.2}));
        assert_eq!(status_line(&s), "Downloaded 2.6 GB of about 8.2 GB");
    }

    #[test]
    fn a_line_from_the_tools_output_never_reaches_the_status_line() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        feed(
            &mut s,
            serde_json::json!({"event": "plan", "steps": [{"id": "omnivoice", "label": "OmniVoice: model", "gb": 3.3}]}),
        );
        feed(&mut s, serde_json::json!({"event": "step", "id": "omnivoice", "state": "run"}));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "omnivoice", "done": 0.36, "gb": 1.2}));
        on_line(
            &mut s,
            "Hint: A new version of huggingface_hub (2.6.0) is available! You are using version 2.5.0.".into(),
        );
        assert_eq!(status_line(&s), "Downloaded 1.2 GB");
        assert_eq!(
            s.setup.log.back().map(String::as_str),
            Some("Hint: A new version of huggingface_hub (2.6.0) is available! You are using version 2.5.0.")
        );
    }

    #[test]
    fn the_size_setup_finds_replaces_the_estimate() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        feed(
            &mut s,
            serde_json::json!({"event": "plan", "steps": [{"id": "zero_shot_vc", "label": "Native accent converter", "gb": 2.0}]}),
        );
        feed(&mut s, serde_json::json!({"event": "step", "id": "zero_shot_vc", "state": "run"}));
        feed(&mut s, serde_json::json!({"event": "size", "id": "zero_shot_vc", "gb": 1.6}));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "zero_shot_vc", "done": 0.8, "gb": 1.55}));
        assert!(progress(&s) > 0.95, "{}", progress(&s));
    }

    #[test]
    fn steps_already_in_place_do_not_hold_the_bar_back() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        feed(
            &mut s,
            serde_json::json!({"event": "plan", "steps": [
                {"id": "holos_models", "label": "Ukrainian speech: models", "gb": 0.935},
                {"id": "chatterbox_env", "label": "Chatterbox: environment", "gb": 0.0},
                {"id": "chatterbox_models", "label": "Chatterbox: model", "gb": 0.0},
                {"id": "runtime_toml", "label": "Finishing", "gb": 0.0},
            ]}),
        );
        feed(&mut s, serde_json::json!({"event": "step", "id": "holos_models", "state": "run"}));
        feed(&mut s, serde_json::json!({"event": "progress", "id": "holos_models", "done": 0.99, "gb": 0.92}));
        assert!(progress(&s) > 0.95, "{}", progress(&s));
    }

    #[test]
    fn a_tqdm_bar_reads_as_text() {
        let bar = "model.safetensors:  41%|████      | 1.35G/3.30G [00:42<01:01, 31.8MB/s]";
        assert_eq!(tidy_progress(bar).as_deref(), Some("model.safetensors: 41% · 1.35G/3.30G · 01:01 left"));
        let files = "Fetching 13 files:   0%|          | 0/13 [00:00<?, ?it/s]";
        assert_eq!(tidy_progress(files).as_deref(), Some("Fetching 13 files: 0% · 0/13"));
        assert_eq!(tidy_progress("Downloading torch (782.3MiB)"), None);
    }

    #[test]
    fn the_hub_token_advice_is_cut_from_a_line() {
        let mut s = AppState::default();
        on_line(
            &mut s,
            "Fetching 13 files:   0%|  | 0/13Warning: You are sending unauthenticated requests to the HF Hub.".into(),
        );
        assert_eq!(s.setup.log.back().map(String::as_str), Some("Fetching 13 files: 0% · 0/13"));
    }

    #[test]
    fn a_part_that_did_not_install_gets_a_plain_line_and_a_retry_of_just_that_part() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        let missing = serde_json::json!([
            {"id": "cast", "kind": "server", "message": "Downloading llama.cpp failed (HTTP Error 503)."},
            {"id": "ukrainian", "kind": "other", "message": "uv pip install failed (exit 1)."},
        ]);
        feed(&mut s, serde_json::json!({"event": "done", "ok": true, "missing": missing}));
        assert!(s.setup.phase == Phase::Finished(true));
        let lines: Vec<String> = s.setup.missing.iter().map(|(id, kind)| missing_line(id, kind)).collect();
        assert_eq!(
            lines,
            [
                "Character voices did not install: the download server did not answer.",
                "Ukrainian speech did not install: something went wrong while installing it.",
            ]
        );
        let args = base_args(Path::new("/data"), vec!["--add".into(), "cast".into()]);
        assert_eq!(args, ["--gui", "--data-dir", "/data", "--add", "cast"]);

        s.setup.phase = Phase::Running;
        s.setup.adding = Some("cast".into());
        feed(&mut s, serde_json::json!({"event": "done", "ok": true}));
        assert_eq!(s.setup.missing.iter().map(|(id, _)| id.as_str()).collect::<Vec<_>>(), ["ukrainian"]);
    }

    #[test]
    fn a_part_is_installed_once_setup_says_so_and_the_kept_engine_restarts_when_its_work_is_done() {
        use super::super::shell::{self, EngineStatus};
        let mut s = AppState::default();
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        s.onboarding.runtime_outdated = false;
        assert!(keeps_engine(&s, Some("dots")));
        assert!(!keeps_engine(&s, Some("native_accent")), "it adds packages to the engine's own environment");
        assert!(!keeps_engine(&s, None), "a full setup or a removal");
        assert_eq!(shell::engine_away(&s), None);

        s.shell.components = Some(vec!["speech".into()]);
        s.setup.phase = Phase::Running;
        s.setup.adding = Some("dots".into());
        assert_eq!(shell::engine_away(&s), None, "the engine still runs");
        feed(&mut s, serde_json::json!({"event": "done", "ok": true}));
        on_exit(&mut s, Some(0), None);
        assert!(has(&s, "dots"));

        s.book.start_req = Some(7);
        s.setup.restart = true;
        let starts = s.shell.engine_starts.len();
        assert!(!restart_when_idle(&mut s));
        s.book.start_req = None;
        assert!(restart_when_idle(&mut s));
        assert_eq!(s.shell.engine_starts.len(), starts + 1);
        assert!(!restart_when_idle(&mut s), "once");
    }

    #[test]
    fn what_a_stopped_setup_was_replacing_is_put_back() {
        let runtime = FullPath::full(std::env::temp_dir()).unwrap();
        let runtime = runtime.child(format!("mimvox-put-back-{}", std::process::id())).unwrap();
        let folder = |path: &str, text: &str| {
            let folder = runtime.resolve(path).unwrap();
            folder.create_dir_all().unwrap();
            folder.join("id").write(text).unwrap();
        };
        folder("engine/.venv.old", "engine");
        folder("engine/.venv.new", "new engine");
        folder("zonos/.venv", "zonos");
        folder("zonos/.venv.old", "old zonos");
        folder("llama.old", "llama");
        put_back_replaced(&runtime);
        let read = |path: &str| runtime.resolve(path).unwrap().read_to_string().unwrap();
        assert_eq!(read("engine/.venv/id"), "engine");
        assert_eq!(read("zonos/.venv/id"), "zonos", "the new one is in its place already");
        assert_eq!(read("llama/id"), "llama");
        runtime.remove_dir_all().unwrap();
        put_back_replaced(&runtime);
    }

    #[test]
    fn a_repair_that_fails_says_why_and_one_stopped_is_no_failure() {
        let mut s = AppState::default();
        s.setup.repairing = true;
        s.setup.phase = Phase::Running;
        assert_eq!(repair_failed(&s), None);
        feed(&mut s, serde_json::json!({"event": "plan", "steps": [{"id": "engine_env", "label": "Speech engine"}]}));
        let failed = serde_json::json!({"event": "step", "id": "engine_env", "state": "fail", "kind": "disk"});
        feed(&mut s, failed);
        feed(&mut s, serde_json::json!({"event": "done", "ok": false}));
        let said = repair_failed(&s).unwrap();
        assert_eq!(said, "There is not enough free disk space. What could not be repaired stays as it was.");
        s.setup.phase = Phase::Stopped;
        on_exit(&mut s, None, Some(15));
        assert_eq!(repair_failed(&s), None);
        assert_eq!(s.shell.toasts.last().map(|toast| toast.text.clone()), Some(t("modules.repair_stopped")));
    }

    #[cfg(not(feature = "appstore"))]
    #[test]
    fn a_setup_that_stops_early_is_told_in_plain_words_and_the_details_go_to_the_log() {
        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        on_line(&mut s, "[setup] Failed: Only 3 GB free in /data; at least 14 GB are needed.".into());
        feed(&mut s, serde_json::json!({"event": "stopped", "kind": "disk"}));
        on_exit(&mut s, Some(1), None);
        assert!(
            s.setup.phase
                == Phase::Error(
                    "Setup stopped: there is not enough free disk space. Run it again; nothing installed so far is lost."
                        .into()
                )
        );
        assert_eq!(s.setup.log.back().map(String::as_str), Some("Setup ended with exit code 1."));

        let mut s = AppState::default();
        s.setup.phase = Phase::Running;
        on_line(&mut s, "Traceback (most recent call last):".into());
        on_exit(&mut s, None, Some(9));
        assert!(
            s.setup.phase
                == Phase::Error(
                    "Setup stopped before it finished. Check the internet connection and the install location, then run \
                     it again."
                        .into()
                )
        );
    }
}
