use std::collections::HashSet;
use std::sync::{Arc, Weak};
use std::thread::Thread;
use std::time::{Duration, Instant, SystemTime};

use mimvox_engine_client::path::FullPath;
use mimvox_engine_client::protocol::EngineError;
use mimvox_engine_client::{EngineClient, NOT_RUNNING, lock_data_dir};
use serde_json::{Value, json};
use tokio::sync::{broadcast, oneshot};

use crate::hub::{
    API_CLIENT, EngineEvent, Hold, Hub, Inner, Pending, Reply, Slot, check_size, ends_job, exited_error, lock,
    no_engine,
};

use crate::reads::{AwayBook, CLOUD, CLOUD_SAID, Reads};

pub(crate) mod store;

const MAX_WAITING: usize = 100;
/// The engine does not say when a take of another program is made.
const ASK_AGAIN: Duration = Duration::from_secs(10);
/// As the app's queue has it: a model still loading after half an hour never will.
const LOADING_LIMIT: Duration = Duration::from_secs(1800);
const TITLE_CHARS: usize = 300;
/// Each ended with the engine: one more could end it again.
const MAX_STARTS: u8 = 3;
/// Starts no job: its answer is the end of it.
const DESIGN: &str = "voices.design";
/// The `reason`s of a `busy` that means "another job runs". One without a reason is about the request itself.
const OTHER_JOB: [&str; 9] =
    ["generation", "book", "cast", "design", "receiver", "training", "video", "watermark", "media"];

#[derive(Clone, Debug, PartialEq)]
pub enum LineState {
    Waiting,
    Running,
}

#[derive(Clone, Debug, PartialEq)]
pub struct LineItem {
    /// `queue-N`, or the engine's own id for a job that did not have to wait.
    pub id: String,
    pub method: String,
    pub title: String,
    pub voice_id: Option<String>,
    /// Unix seconds.
    pub added: f64,
    pub state: LineState,
    /// The engine's id it had until its engine ended, for a job that did not have to wait.
    pub was: Option<String>,
    /// It was sent in Commercial mode and is not made without the license.
    pub waits_for_license: bool,
    /// It reads a book whose chapters are made elsewhere now ([`Hub::set_away_books`]).
    pub waits_for_cloud: bool,
}

impl LineItem {
    /// It is not made at its turn, and holds nothing up.
    pub fn is_held(&self) -> bool {
        self.waits_for_license || self.waits_for_cloud
    }
}

/// The mode of the program that owns the line.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum LineMode {
    #[default]
    Personal,
    Commercial,
    /// Personal because the license is lost or not confirmed, not because the user chose it.
    Lost,
}

/// The `reason` of a job that waits for the license, and what it says.
pub const LICENSE: &str = "licence";
pub(crate) const LICENSE_SAID: &str = "The job was sent in Commercial mode, and the commercial license is not active on this \
                            computer now. It is made once Commercial mode is on again. Cancel it if you do not need it.";

#[derive(Debug)]
pub(crate) enum Joined {
    Answer(Value),
    Waits { id: String, ahead: usize },
}

/// A job at its turn, for a caller that follows it to its end.
pub(crate) struct Started {
    /// Its id in `events`.
    pub(crate) job: String,
    pub(crate) engine_job: String,
    pub(crate) events: broadcast::Receiver<Arc<EngineEvent>>,
    pub(crate) hold: Hold,
}

pub(crate) type Turn = oneshot::Receiver<Result<Started, EngineError>>;

enum Caller {
    Rpc(oneshot::Sender<Result<Joined, EngineError>>),
    Turn(oneshot::Sender<Result<Started, EngineError>>),
}

#[derive(Debug, PartialEq)]
enum State {
    Waiting,
    /// Sent to this engine, which has not answered.
    Starting(u64),
    Running(u64, String),
}

struct Item {
    n: u64,
    /// `None` until the engine first answers.
    id: Option<String>,
    /// The engine's id that `id` was before that engine ended.
    was: Option<String>,
    method: String,
    params: Arc<Value>,
    title: String,
    voice_id: Option<String>,
    added: f64,
    state: State,
    caller: Option<Caller>,
    /// Its caller waits for the end of the job: it is neither saved nor started again.
    followed: bool,
    canceled: bool,
    /// The engine was told to cancel it.
    stopping: bool,
    /// Starts that broke off: the engine or the program crashed.
    starts: u8,
    /// Its engine was asked to end, so this start does not count.
    let_go: bool,
    loading_since: Option<Instant>,
    book: Value,
    /// The job ran before this item asked for it: others know it by the engine's id.
    shared: bool,
    /// It came in Commercial mode.
    commercial: bool,
}

#[derive(Default)]
pub(crate) struct Line {
    items: Vec<Item>,
    last: u64,
    /// The engine that said `ready`.
    ready: Option<u64>,
    /// Whether its status shows the speech model and the voice model as paused.
    paused: [bool; 2],
    other_since: Option<f64>,
    held: bool,
    mode: LineMode,
    away_books: Vec<AwayBook>,
    /// The engine refused the first item: when to ask it again, if nothing happens before that could change its answer.
    refused: Option<Instant>,
    /// Something did happen while the engine was asked.
    freed: bool,
    /// The thread that starts the jobs, while there are any.
    driver: Option<Thread>,
    /// Jobs that events have named and not ended.
    seen: HashSet<(u64, String)>,
    /// Events of unknown jobs that came while the engine was asked: one of them may be the job it starts.
    early: Vec<(String, String, Value)>,
    /// The data folder the line is kept in, and whether the file there could not be read.
    folder: Option<(FullPath, bool)>,
    kept: store::Kept,
    /// How jobs ended when the file was read, until a client listens.
    unheard: Ended,
    /// A client has listened to the events.
    heard: bool,
    /// Number and `added` of the items in that file when it was last read or written.
    known: Vec<(u64, f64)>,
    /// Items that came along from another folder, whose file still has them.
    brought: Vec<(u64, f64)>,
    /// No engine of the hub holds the folder, or the file has not been read since: another program may change it.
    away: bool,
    /// What the file has, `None` when it has to be written.
    saved: Option<Mark>,
    /// The highest number an id was made of.
    given: u64,
}

/// Tells a line to save from the one in the file: `next_id`, and number, `added`, `running` and `starts` of the items.
type Mark = (u64, Vec<(u64, f64, bool, u8)>);

struct Save {
    folder: FullPath,
    unreadable: bool,
    contents: store::Contents,
    /// Of the items: copied once the hub is unlocked.
    params: Vec<Arc<Value>>,
    mark: Mark,
}

/// How a request ended whose engine did not answer it.
#[derive(Clone, Copy, PartialEq)]
enum Lost {
    No,
    /// The engine was at its end already.
    Unasked,
    /// The engine may have begun it, and may have broken down over it.
    Asked,
}

/// Work the engine keeps and goes on with by another method: sent again it would be made twice.
fn resumed_by(method: &str) -> Option<&'static str> {
    match method {
        "book.start" | "book.resume" => Some("book.resume"),
        "train.start" | "train.resume" => Some("train.resume"),
        _ => None,
    }
}

/// The `reason` of the errors that an engine on its way out ends its jobs and requests with.
const SHUTDOWN: &str = "shutdown";

/// What is left to do once the hub is unlocked.
#[derive(Default)]
struct After {
    changed: bool,
    /// Dropping its hold locks the hub.
    unused: Option<Started>,
}

/// The method that cancels a job of `method`; `None` for a method that cannot wait.
fn cancel_method(method: &str) -> Option<&'static str> {
    Some(match method {
        "tts.generate" | "tts.dialogue" | "voices.make_reference" => "tts.cancel",
        "voices.reference_from_media" => "voices.media_cancel",
        "book.start" | "book.resume" => "book.cancel",
        "book.cast" => "book.cast_cancel",
        "redub.dub"
        | "redub.render"
        | "redub.tracks"
        | "redub.tracks_export"
        | "redub.tracks_voice"
        | "redub.transcribe" => "redub.cancel",
        "train.start" | "train.resume" => "train.cancel",
        "video.export" => "video.cancel",
        "watermark.read" => "watermark.cancel",
        DESIGN => "voices.design_cancel",
        _ => return None,
    })
}

/// Methods that `queue` works for.
pub(crate) fn queues(method: &str) -> bool {
    cancel_method(method).is_some()
}

/// Whether what a job of `method` makes may be used commercially only when it is made in Commercial mode. The others
/// make no speech, or keep the mark of their source.
pub fn needs_license(method: &str, params: &Value) -> bool {
    match method {
        "tts.generate" | "tts.dialogue" | "voices.make_reference" | DESIGN | "redub.tracks_voice" => true,
        "book.start" | "book.resume" | "book.add" | "book.reread" => true,
        "redub.dub" => params["review"] != true,
        "redub.render" => params["mode"] != "subtitles",
        _ => false,
    }
}

fn title(params: &Value) -> String {
    let text = |v: &Value| v.as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned);
    let file = |v: &Value| text(v).map(|path| path.rsplit(['/', '\\']).next().unwrap_or_default().to_owned());
    let said = text(&params["title"])
        .or_else(|| text(&params["text"]))
        .or_else(|| text(&params["lines"][0]["text"]))
        .or_else(|| file(&params["path"]))
        .or_else(|| file(&params["paths"][0]))
        .or_else(|| file(&params["dest"]))
        .or_else(|| text(&params["chapters"][0]["title"]))
        .unwrap_or_default();
    // Of a book's text only the start is looked at.
    let start: String = said.chars().take(4 * TITLE_CHARS).collect();
    let line = start.split_whitespace().collect::<Vec<_>>().join(" ");
    match line.char_indices().nth(TITLE_CHARS) {
        Some((end, _)) => format!("{}…", line[..end].trim_end()),
        None => line,
    }
}

fn taken_out() -> EngineError {
    EngineError::new("cancelled", "The job was taken out of the queue.")
}

impl Item {
    fn new(n: u64, method: &str, params: Value, caller: Option<Caller>) -> Self {
        let of_voice = method.starts_with("voices.").then(|| &params["id"]);
        let voice_id = params["voice_id"]
            .as_str()
            .or_else(|| params["lines"][0]["voice_id"].as_str())
            .or_else(|| of_voice?.as_str())
            .map(str::to_owned);
        let added = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).unwrap_or_default().as_secs_f64();
        Self {
            n,
            id: None,
            was: None,
            method: method.to_owned(),
            title: title(&params),
            params: Arc::new(params),
            voice_id,
            added,
            state: State::Waiting,
            followed: matches!(caller, Some(Caller::Turn(_))),
            caller,
            canceled: false,
            stopping: false,
            starts: 0,
            let_go: false,
            loading_since: None,
            book: Value::Null,
            shared: false,
            commercial: false,
        }
    }

    fn saved(n: u64, entry: store::Entry) -> Self {
        let (id, added, starts) = (Some(format!("queue-{n}")), entry.added, entry.starts);
        let commercial = entry.commercial;
        Self { id, added, starts, commercial, was: entry.was, ..Self::new(n, &entry.method, entry.params, None) }
    }

    fn is_saved(&self) -> bool {
        self.id.is_some() && !(self.followed || self.canceled || self.stopping)
    }

    /// A start is in the file while it runs: nothing is written when the program is killed.
    fn mark(&self) -> (u64, f64, bool, u8) {
        let running = self.runs() || self.designs();
        (self.n, self.added, running, self.starts + u8::from(running && !self.let_go))
    }

    /// Whether its caller has had no answer yet.
    fn is_new(&self) -> bool {
        self.id.is_none() || matches!(self.caller, Some(Caller::Rpc(_)))
    }

    /// The engine finds the book by it when the program closes before the answer and the job is sent again.
    fn name_book(&mut self) {
        if self.method == "book.start"
            && self.params["ref"].is_null()
            && let Some(params) = Arc::make_mut(&mut self.params).as_object_mut()
        {
            params.insert("ref".into(), format!("api-queue-{}-{}", self.n, self.added).into());
        }
    }

    fn runs(&self) -> bool {
        matches!(self.state, State::Running(..))
    }

    fn designs(&self) -> bool {
        self.method == DESIGN && matches!(self.state, State::Starting(_))
    }

    fn is_job(&self, client: u64, job: &str) -> bool {
        matches!(&self.state, State::Running(c, j) if *c == client && j == job)
    }

    fn cancel_request(&self, job: &str) -> (String, Value) {
        let method = cancel_method(&self.method).unwrap_or("tts.cancel");
        let params = match method {
            "book.cancel" => json!({ "id": self.book }),
            "book.cast_cancel" | "voices.design_cancel" => json!({}),
            _ => json!({ "job": job }),
        };
        (method.to_owned(), params)
    }

    /// Why a job that ran when its engine ended does not start again.
    fn ends_with_engine(&self) -> Option<EngineError> {
        let ended = |said: String| Some(EngineError::new("internal", said));
        if self.stopping {
            Some(taken_out())
        } else if self.followed {
            ended("The voice engine stopped during the job.".into())
        } else if let Some(method) = resumed_by(&self.method) {
            ended(format!("The voice engine stopped during the job. {method} goes on with what is made."))
        } else if self.starts >= MAX_STARTS {
            ended(format!("The voice engine stopped {MAX_STARTS} times during the job."))
        } else {
            None
        }
    }

    /// Whether the engine may take the job later. `paused`: its status shows a pause, for a training that may take long.
    fn waits_after(&mut self, error: &EngineError, paused: bool, now: Instant) -> bool {
        let reason = error.reason.as_deref().unwrap_or_default();
        match (error.code.as_str(), reason) {
            ("busy", reason) if OTHER_JOB.contains(&reason) => {
                self.loading_since = None;
                true
            }
            ("not_ready", "paused") if paused => {
                self.loading_since = None;
                true
            }
            ("not_ready", "loading" | "paused") => {
                now.duration_since(*self.loading_since.get_or_insert(now)) < LOADING_LIMIT
            }
            _ => false,
        }
    }
}

impl Line {
    pub(crate) fn is_ready(&mut self, client: u64, models: &Value) {
        (self.ready, self.paused) = (Some(client), [false; 2]);
        self.models_are(models);
    }

    /// An engine's `models`, or the part of it that changed.
    pub(crate) fn models_are(&mut self, models: &Value) {
        for (paused, name) in self.paused.iter_mut().zip(["tts", "rvc"]) {
            if let Some(status) = models[name].as_str() {
                *paused = status == "paused";
            }
        }
    }

    fn wake(&self) {
        if let Some(driver) = &self.driver {
            driver.unpark();
        }
    }

    fn waiting(&self) -> usize {
        self.items.iter().filter(|i| !i.runs()).count()
    }

    fn starting_on(&self, client: u64) -> bool {
        self.items.iter().any(|i| i.state == State::Starting(client) && i.method != DESIGN)
    }

    fn at(&self, id: &str) -> Option<usize> {
        self.items.iter().position(|i| i.id.as_deref() == Some(id))
    }

    /// Of two added at once the line's goes, so that neither side waits for the other.
    fn may_go(&self, added: f64) -> bool {
        !self.held && self.other_since.is_none_or(|since| added <= since)
    }

    /// What was sent in Commercial mode is not made as personal because the license is gone.
    fn waits_for_license(&self, item: &Item) -> bool {
        self.mode == LineMode::Lost
            && item.commercial
            && item.state == State::Waiting
            && needs_license(&item.method, &item.params)
    }

    pub(crate) fn is_away(&self, reads: &Reads) -> bool {
        self.away_books.iter().any(|book| reads.is(book))
    }

    fn waits_for_cloud(&self, item: &Item) -> bool {
        item.state == State::Waiting && Reads::of(&item.method, &item.params).is_some_and(|reads| self.is_away(&reads))
    }

    /// Why the item is not made at its turn: the `reason` and what it says. It holds nothing up.
    fn waits_for(&self, item: &Item) -> Option<(&'static str, &'static str)> {
        let license = self.waits_for_license(item).then_some((LICENSE, LICENSE_SAID));
        license.or_else(|| self.waits_for_cloud(item).then_some((CLOUD, CLOUD_SAID)))
    }

    /// The jobs before the one at `at` that hold it up.
    fn ahead(&self, at: usize) -> usize {
        self.items[..at].iter().filter(|i| self.waits_for(i).is_none()).count()
    }

    fn place(&self, at: usize) -> Value {
        let mut data = json!({ "ahead": self.ahead(at) });
        if let Some((reason, said)) = self.waits_for(&self.items[at]) {
            (data["reason"], data["message"]) = (reason.into(), said.into());
        }
        data
    }

    fn remove(&mut self, at: usize) -> Item {
        if self.ahead(at) == 0 {
            self.refused = None;
        }
        self.items.remove(at)
    }

    fn next_for(&self, client: u64) -> Option<usize> {
        if self.away
            || self.refused.is_some_and(|again| Instant::now() < again)
            || self.ready != Some(client)
            || self.items.iter().any(|i| i.state != State::Waiting)
        {
            return None;
        }
        let next = self.items.iter().position(|i| self.waits_for(i).is_none())?;
        self.may_go(self.items[next].added).then_some(next)
    }
}

type Ended = Vec<(String, EngineError)>;

fn same_folder(a: &FullPath, b: &FullPath) -> bool {
    a == b || a.canonicalize().is_ok_and(|a| b.canonicalize().is_ok_and(|b| a == b))
}

fn same(a: (u64, f64), b: (u64, f64)) -> bool {
    a.0 == b.0 && (a.1 - b.1).abs() < 0.001
}

impl Line {
    fn to_save(&self) -> impl Iterator<Item = &Item> {
        self.items.iter().filter(|i| i.is_saved())
    }

    fn unsaved(&self) -> bool {
        self.folder.is_some()
            && self.saved.as_ref().is_none_or(|(next_id, items)| {
                *next_id <= self.given || !self.to_save().map(Item::mark).eq(items.iter().copied())
            })
    }

    fn save(&self) -> Option<Save> {
        let (folder, unreadable) = self.folder.clone().filter(|_| self.unsaved())?;
        let entry = |i: &Item| {
            let was = i.was.clone().or_else(|| i.id.clone().filter(|id| !id.starts_with("queue-")));
            let (n, added, running, starts) = i.mark();
            let mut entry = store::Entry::new(n, &i.method, added, running, starts, was);
            entry.commercial = i.commercial;
            entry
        };
        let params = |i: &Item| {
            let began = i.runs() && resumed_by(&i.method).is_some();
            if began { Arc::new(json!({})) } else { i.params.clone() }
        };
        let next_id = self.last + 1;
        Some(Save {
            folder,
            unreadable,
            contents: store::Contents { next_id, items: self.to_save().map(entry).collect(), kept: self.kept.clone() },
            params: self.to_save().map(params).collect(),
            mark: (next_id, self.to_save().map(Item::mark).collect()),
        })
    }

    /// Takes over the file of a folder: the one it has, which another program may have changed, or another one. Its
    /// own items that are in no file yet come along, and all of them to a folder without a file.
    fn read(&mut self, folder: &FullPath, file: Option<store::Contents>, unreadable: bool) -> Ended {
        let from = self.folder.replace((folder.clone(), unreadable)).map(|(from, _)| from);
        let mut known = std::mem::take(&mut self.known);
        let mut ended = Ended::new();
        self.saved = None;
        if file.is_some() {
            self.kept.clear();
        } else if from.as_ref() == Some(folder) {
            known.clear();
        } else {
            self.brought.append(&mut known);
        }
        let mut file = file.unwrap_or_default();
        let was_known = |key| known.iter().any(|k| same(*k, key));
        self.known = file.keys();
        let from = from.filter(|from| from != folder && self.known.iter().any(|key| was_known(*key)));

        let mut newer = Vec::new();
        self.items.retain(|i| {
            let key = (i.n, i.added);
            if i.followed || !was_known(key) {
                return true;
            }
            match file.items.iter().find(|e| same(e.key(), key)) {
                Some(entry) if entry.starts > i.starts => newer.push(key),
                Some(_) => return true,
                None => {
                    let gone = EngineError::new("cancelled", "The job is not in this queue anymore.");
                    ended.extend(i.id.clone().map(|id| (id, gone)));
                }
            }
            false
        });
        let had = |key| was_known(key) || self.brought.iter().any(|b| same(*b, key));
        file.items.retain(|e| !had(e.key()) || newer.iter().any(|key| same(*key, e.key())));
        if let Some(from) = from {
            for item in &mut self.items {
                store::moved(Arc::make_mut(&mut item.params), &from, folder);
            }
        }

        self.last = self.last.max(file.next_id.saturating_sub(1));
        for entry in file.items {
            let mut n = entry.key().0;
            if self.items.iter().any(|i| i.n == n) {
                self.last += 1;
                n = self.last;
            }
            let running = entry.running;
            let item = Item::saved(n, entry);
            match item.ends_with_engine().filter(|_| running) {
                Some(error) => ended.extend(item.id.map(|id| (id, error))),
                None => self.items.push(item),
            }
        }
        self.items.sort_by(|a, b| a.added.total_cmp(&b.added));
        self.kept.extend(file.kept);
        ended
    }
}

/// The slot is open before the request goes out, so its answer is always expected.
fn begin(p: &mut Pending, at: usize, key: (u64, u64)) -> (String, Arc<Value>) {
    let item = &mut p.line.items[at];
    (item.state, item.let_go) = (State::Starting(key.0), false);
    let (starts_job, reads) = (item.method != DESIGN, Reads::of(&item.method, &item.params));
    p.slots.insert(key, Slot { tx: None, starts_job, item: Some(item.n), holds_engine: false, reads });
    p.line.freed = false;
    let item = &p.line.items[at];
    (item.method.clone(), item.params.clone())
}

impl Hub {
    /// The jobs sent to wait their turn, oldest first.
    pub fn line(&self) -> Vec<LineItem> {
        let line = &lock(&self.0.pending).line;
        let shown = |i: &Item| {
            Some(LineItem {
                id: i.id.clone()?,
                method: i.method.clone(),
                title: i.title.clone(),
                voice_id: i.voice_id.clone(),
                added: i.added,
                state: if i.runs() || i.designs() { LineState::Running } else { LineState::Waiting },
                was: i.was.clone(),
                waits_for_license: line.waits_for_license(i),
                waits_for_cloud: line.waits_for_cloud(i),
            })
        };
        line.items.iter().filter_map(shown).collect()
    }

    /// When the oldest that waits was added, unix seconds.
    pub fn line_waits_since(&self) -> Option<f64> {
        let line = &lock(&self.0.pending).line;
        line.items.iter().find(|i| !(i.runs() || i.designs() || line.waits_for(i).is_some())).map(|i| i.added)
    }

    /// Takes a waiting job out, or cancels one that runs. False when the line has no such job.
    pub fn leave_line(&self, id: &str) -> bool {
        let at = |line: &Line| line.at(id);
        self.leave(at)
    }

    pub(crate) fn leave_turn(&self, n: u64) {
        self.leave(|line| line.items.iter().position(|i| i.n == n));
    }

    fn engine(&self) -> Option<Arc<EngineClient>> {
        lock(&self.0.engine).clone()
    }

    /// Without a share of the engine, whose last one waits for its end when it is dropped.
    fn engine_id(&self) -> Option<u64> {
        lock(&self.0.engine).as_ref().map(|e| e.id())
    }

    fn leave(&self, find: impl FnOnce(&Line) -> Option<usize>) -> bool {
        let mut after = After::default();
        let request = {
            let mut p = lock(&self.0.pending);
            let Some(at) = find(&p.line) else { return false };
            let item = &mut p.line.items[at];
            match &item.state {
                State::Waiting => {
                    self.end_item(&mut p, at, taken_out());
                    after.changed = true;
                    None
                }
                State::Starting(client) => {
                    let request = item.designs().then(|| (*client, item.cancel_request("")));
                    item.canceled = true;
                    after.changed = request.is_some();
                    request
                }
                State::Running(client, job) => {
                    let request = (*client, item.cancel_request(job));
                    item.stopping = true;
                    after.changed = true;
                    Some(request)
                }
            }
        };
        if let Some((client, (method, params))) = request
            && let Some(engine) = self.engine().filter(|e| e.id() == client)
        {
            engine.request_as(engine.reserve_id(), Some(API_CLIENT), &method, params);
        }
        lock(&self.0.pending).line.wake();
        self.finish(after);
        true
    }

    /// The app's own queue: when its oldest waiting item was added, and whether everything is held (paused, or this
    /// computer helps another one). The line lets an older item of the app go first.
    pub fn set_other_queue(&self, waits_since: Option<f64>, held: bool) {
        {
            let line = &mut lock(&self.0.pending).line;
            if (line.other_since, line.held) == (waits_since, held) {
                return;
            }
            (line.other_since, line.held) = (waits_since, held);
        }
        self.may_be_free();
    }

    /// The mode that jobs are sent and made in from now on. Without the license those of Commercial mode wait.
    pub fn set_line_mode(&self, mode: LineMode) {
        self.change_rules(|p| p.line.mode = mode);
    }

    /// The books whose chapters are made elsewhere from now on: what the line and other programs ask for them waits or
    /// is refused as `busy`.
    pub fn set_away_books(&self, books: Vec<AwayBook>) {
        self.change_rules(|p| p.line.away_books = books);
    }

    /// Adds one to [`Hub::set_away_books`] before its chapters are ordered. False, and nothing changes, when a request
    /// that came through the hub reads it already.
    pub fn take_book(&self, book: AwayBook) -> bool {
        self.change_rules(|p| {
            let asked = p.slots.values().filter_map(|slot| slot.reads.as_ref());
            if asked.chain(p.reading.values()).any(|reads| reads.is(&book)) {
                return false;
            }
            if !p.line.away_books.contains(&book) {
                p.line.away_books.push(book);
            }
            true
        })
    }

    /// Tells of the jobs that begin or cease to wait because of the change.
    fn change_rules<T>(&self, change: impl FnOnce(&mut Pending) -> T) -> T {
        let mut after = After::default();
        let out;
        {
            let p = &mut *lock(&self.0.pending);
            let waited: Vec<_> = p.line.items.iter().map(|i| p.line.waits_for(i)).collect();
            out = change(p);
            let line = &p.line;
            for (at, waited) in waited.into_iter().enumerate() {
                let item = &line.items[at];
                if line.waits_for(item) != waited {
                    self.emit("queue.waiting", item.id.as_deref(), &line.place(at));
                    after.changed = true;
                }
            }
        }
        if after.changed {
            self.may_be_free();
        }
        self.finish(after);
        out
    }

    /// Runs after every change of the line. Set once.
    pub fn on_line(&self, then: impl Fn() + Send + Sync + 'static) {
        let _ = self.0.on_line.set(Box::new(then));
    }

    /// Reads the line saved in this data folder and keeps it there from now on; another folder later moves to that
    /// one's. Call only while holding the folder's engine.lock (or as the app that is about to), after
    /// [`Hub::set_other_queue`]. It is written under that lock, also while the hub has no engine, and read again when one
    /// comes back.
    pub fn keep_line_in(&self, data_dir: &FullPath) {
        if lock(&self.0.pending).line.folder.as_ref().is_none_or(|(folder, _)| folder != data_dir) {
            self.read_line(data_dir);
        }
    }

    /// Everything is on disk when it returns: the app or the server is about to end.
    pub fn save_line_now(&self) {
        // One write at a time: two would share a `.part` file, and an older line could land last.
        let _one = lock(&self.0.writing);
        self.write_line();
    }

    /// Lets go of the engine, whose owner may release the folder at once, with the line on disk.
    pub(crate) fn leave_folder(&self, client: Option<u64>) -> Option<Arc<EngineClient>> {
        let _one = lock(&self.0.writing);
        let engine = self.engine().filter(|e| client.is_none_or(|id| e.id() == id))?;
        if client.is_none() {
            for item in &mut lock(&self.0.pending).line.items {
                item.let_go |= matches!(item.state, State::Starting(c) | State::Running(c, _) if c == engine.id());
            }
        }
        drop(engine);
        self.write_line();
        let mut p = lock(&self.0.pending);
        p.line.away = p.line.folder.is_some();
        lock(&self.0.engine).take()
    }

    /// A new engine is about to run on `data_dir`.
    pub(crate) fn come_back(&self, data_dir: &FullPath) {
        let folder = lock(&self.0.pending).line.folder.as_ref().map(|(folder, _)| folder.clone());
        if let Some(folder) = folder.filter(|folder| same_folder(folder, data_dir)) {
            self.read_line(&folder);
        }
    }

    fn read_line(&self, folder: &FullPath) {
        {
            let _one = lock(&self.0.writing);
            self.merge_file(folder);
        }
        self.may_be_free();
        self.line_changed();
    }

    /// Called with `writing` held.
    fn merge_file(&self, folder: &FullPath) {
        let holds = self.engine().is_some_and(|e| same_folder(e.data_dir(), folder));
        let (file, unreadable) = store::open(folder, queues);
        let line = &mut lock(&self.0.pending).line;
        let ended = line.read(folder, file, unreadable);
        line.away = !holds;
        self.driven(line);
        self.tell_ended(&ended);
        if !line.heard {
            line.unheard.extend(ended);
        }
    }

    fn tell_ended(&self, ended: &Ended) {
        for (id, error) in ended {
            self.emit("queue.error", Some(id), &serde_json::to_value(error).unwrap_or_default());
        }
    }

    /// [`Hub::subscribe`] for a client: the first one also hears how jobs ended before anyone could listen.
    pub(crate) fn listen(&self) -> broadcast::Receiver<Arc<EngineEvent>> {
        let events = self.subscribe();
        let line = &mut lock(&self.0.pending).line;
        line.heard = true;
        self.tell_ended(&std::mem::take(&mut line.unheard));
        events
    }

    /// Called with `writing` held.
    fn write_line(&self) {
        // Holds the lock of the folder until the file is there.
        let engine = self.engine();
        let _lock = if engine.is_none() {
            let folder = {
                let line = &lock(&self.0.pending).line;
                line.folder.as_ref().filter(|_| line.unsaved()).map(|(folder, _)| folder.clone())
            };
            let Some(folder) = folder else { return };
            // The file is of the program that holds the lock.
            let Ok(held) = lock_data_dir(&folder) else { return };
            self.merge_file(&folder);
            self.tell_line();
            held
        } else {
            None
        };
        let save = {
            let line = &lock(&self.0.pending).line;
            line.save().filter(|_| engine.is_none() || !line.away)
        };
        let Some(Save { folder, unreadable, mut contents, params, mark }) = save else { return };
        for (entry, params) in contents.items.iter_mut().zip(params) {
            entry.params = Value::clone(&params);
        }
        let known = contents.keys();
        let written = store::save(&folder, contents, unreadable);
        let line = &mut lock(&self.0.pending).line;
        match written {
            Ok(()) => {
                (line.known, line.saved) = (known, Some(mark));
                line.folder = Some((folder, false));
            }
            Err(e) => {
                eprintln!("mimvox: the API's queue could not be saved: {e}");
                self.start_driver(line);
            }
        }
    }

    fn save_soon(&self) {
        {
            let line = &lock(&self.0.pending).line;
            if !line.unsaved() || line.away && self.engine_id().is_some() {
                return;
            }
        }
        let hub = self.clone();
        std::thread::spawn(move || hub.save_line_now());
    }

    fn driven(&self, line: &mut Line) {
        if !line.items.is_empty() {
            self.start_driver(line);
        }
    }

    fn start_driver(&self, line: &mut Line) {
        if let Some(driver) = &line.driver {
            return driver.unpark();
        }
        let hub = Arc::downgrade(&self.0);
        match std::thread::Builder::new().name("api-line".into()).spawn(move || drive(&hub)) {
            Ok(driver) => line.driver = Some(driver.thread().clone()),
            Err(e) => eprintln!("mimvox: the API's queue cannot run: {e}"),
        }
    }

    pub(crate) fn line_held(&self) -> bool {
        lock(&self.0.pending).line.held
    }

    pub(crate) fn line_changed(&self) {
        self.save_soon();
        self.tell_line();
    }

    fn tell_line(&self) {
        if let Some(then) = self.0.on_line.get() {
            then();
        }
    }

    fn finish(&self, after: After) {
        drop(after.unused);
        if after.changed {
            self.line_changed();
        }
    }

    /// Something happened after which the engine may take the job it refused.
    pub(crate) fn may_be_free(&self) {
        let line = &mut lock(&self.0.pending).line;
        (line.refused, line.freed) = (None, true);
        line.wake();
    }

    /// Calls a method that starts a job, or lets it wait for its turn.
    pub(crate) async fn call_in_turn(&self, method: &str, params: Value) -> Result<Joined, EngineError> {
        let (tx, rx) = oneshot::channel();
        self.join(method, params, Caller::Rpc(tx))?;
        rx.await.unwrap_or_else(|_| Err(exited_error()))
    }

    /// The receiver hears of the job at its turn; [`Hub::leave_turn`] with the number gives the place up.
    pub(crate) fn take_turn(&self, method: &str, params: Value) -> Result<(u64, Turn), EngineError> {
        let (tx, rx) = oneshot::channel();
        Ok((self.join(method, params, Caller::Turn(tx))?, rx))
    }

    fn join(&self, method: &str, params: Value, caller: Caller) -> Result<u64, EngineError> {
        check_size(method, &params)?;
        let mut after = After::default();
        let (n, request) = {
            let mut p = lock(&self.0.pending);
            let no_live_engine = self.engine_id().is_none_or(|id| p.exited.contains(&id));
            // An id made before the file was read may be in it, and a caller that follows its job would wait without end.
            if no_live_engine && (p.line.folder.is_none() || matches!(caller, Caller::Turn(_))) {
                return Err(no_engine());
            }
            if p.line.waiting() >= MAX_WAITING {
                let mut full = EngineError::new("busy", format!("{MAX_WAITING} jobs wait already"));
                full.reason = Some("queue".into());
                return Err(full);
            }
            let mut item = Item::new(p.line.last + 1, method, params, Some(caller));
            item.commercial = p.line.mode == LineMode::Commercial;
            let (n, at) = (item.n, p.line.items.len());
            let mut goes = None;
            let is_away = p.line.waits_for_cloud(&item);
            if !is_away && p.line.ahead(at) == 0 && p.line.may_go(item.added) {
                let engine = self.engine().filter(|_| !no_live_engine).ok_or_else(no_engine)?;
                goes = (!p.line.away).then_some(engine);
            }
            let request = if let Some(engine) = goes {
                let design = item.method == DESIGN;
                p.line.items.push(item);
                if design {
                    // No job names it, and its answer is its end: it is listed, stopped and saved by this.
                    p.line.items[at].id = Some(format!("queue-{n}"));
                    p.line.given = n;
                    after.changed = true;
                }
                let id = engine.reserve_id();
                let (method, params) = begin(&mut p, at, (engine.id(), id));
                Some((engine, id, method, params, design))
            } else {
                p.line.items.push(item);
                self.wait(&mut p, at);
                after.changed = true;
                None
            };
            p.line.last = n;
            self.driven(&mut p.line);
            (n, request)
        };
        if let Some((engine, id, method, params, design)) = request {
            engine.request_as(id, Some(API_CLIENT), &method, Arc::unwrap_or_clone(params));
            if design {
                self.cancel_design(&engine, n);
            }
        }
        self.finish(after);
        Ok(n)
    }

    fn wait(&self, p: &mut Pending, at: usize) {
        let item = &mut p.line.items[at];
        item.state = State::Waiting;
        if item.is_new() {
            let n = item.n;
            let data = p.line.place(at);
            self.waits(&mut p.line.items[at], data);
            p.line.given = p.line.given.max(n);
        }
    }

    fn waits(&self, item: &mut Item, data: Value) {
        let id = format!("queue-{}", item.n);
        item.id = Some(id.clone());
        item.name_book();
        self.emit("queue.waiting", Some(&id), &data);
        match item.caller.take() {
            Some(Caller::Rpc(tx)) => {
                let ahead = data["ahead"].as_u64().unwrap_or_default() as usize;
                let _ = tx.send(Ok(Joined::Waits { id, ahead }));
            }
            turn => item.caller = turn,
        }
    }

    /// The engine ended during the job of the item. One that did not have to wait gets its `queue-N` now: the next
    /// engine gives the id it had to another job.
    fn wait_again(&self, p: &mut Pending, at: usize) {
        let item = &mut p.line.items[at];
        let had = item.id.take().filter(|id| !id.starts_with("queue-"));
        (item.state, item.shared, item.loading_since) = (State::Waiting, false, None);
        let mut data = p.line.place(at);
        let item = &mut p.line.items[at];
        if let Some(had) = had {
            data["was"] = had.as_str().into();
            item.was = Some(had);
        }
        self.waits(item, data);
    }

    /// Ends an item that has no job in the engine.
    fn end_item(&self, p: &mut Pending, at: usize, error: EngineError) {
        let item = p.line.remove(at);
        if let Some(id) = &item.id {
            let data = serde_json::to_value(&error).unwrap_or_default();
            self.emit("queue.error", Some(id), &data);
        }
        match item.caller {
            Some(Caller::Rpc(tx)) => drop(tx.send(Err(error))),
            Some(Caller::Turn(tx)) => drop(tx.send(Err(error))),
            None => {}
        }
    }

    pub(crate) fn line_answered(&self, key: (u64, u64), n: u64, result: &Reply) {
        let mut after = After::default();
        {
            let mut p = lock(&self.0.pending);
            let ends = |e: &EngineError| {
                e.detail.as_deref().is_some_and(|d| d.starts_with(NOT_RUNNING)) || e.reason.as_deref() == Some(SHUTDOWN)
            };
            let lost = if result.as_ref().err().is_some_and(ends) { Lost::Unasked } else { Lost::No };
            if lost == Lost::Unasked && p.line.ready == Some(key.0) {
                p.line.ready = None;
            }
            self.answered(&mut p, key, n, result, lost, &mut after);
            p.line.wake();
        }
        self.finish(after);
    }

    fn answered(&self, p: &mut Pending, key: (u64, u64), n: u64, result: &Reply, lost: Lost, after: &mut After) {
        let client = key.0;
        let job = result.as_ref().ok().and_then(|answer| answer["job"].as_str());
        let known = job.is_some_and(|job| {
            let job = (client, job.to_owned());
            p.line.seen.contains(&job) || p.jobs.contains(&job)
        });
        p.answer(key, result);
        let Some(at) = p.line.items.iter().position(|i| i.n == n) else { return };
        let paused = p.line.paused.contains(&true);
        let item = &mut p.line.items[at];
        let (new, listed) = (item.is_new(), item.id.is_some());
        match result {
            Ok(answer) => {
                after.changed = true;
                self.taken(p, at, client, answer, known, after);
            }
            Err(_) if item.canceled => {
                after.changed |= listed;
                self.end_item(p, at, taken_out());
            }
            Err(e) => {
                let gone = matches!(&item.caller, Some(Caller::Rpc(tx)) if tx.is_closed());
                let lost = if lost == Lost::Asked && item.let_go { Lost::Unasked } else { lost };
                let again = match lost {
                    Lost::No => !gone && item.waits_after(e, paused, Instant::now()),
                    Lost::Unasked => listed,
                    Lost::Asked => {
                        item.starts += 1;
                        // The engine knows a book by its `ref` and does not make it twice.
                        let safe = resumed_by(&item.method).is_none() || !item.params["ref"].is_null();
                        listed && item.starts < MAX_STARTS && safe
                    }
                };
                after.changed |= new == again || item.method == DESIGN || lost == Lost::Asked;
                if again {
                    self.wait(p, at);
                    p.line.refused = (!p.line.freed).then(|| Instant::now() + ASK_AGAIN);
                } else {
                    self.end_item(p, at, e.clone());
                }
            }
        }
        for (job, event, data) in std::mem::take(&mut p.line.early) {
            after.changed |= self.pass_on(p, client, Some(&job), &event, &data);
        }
    }

    fn taken(&self, p: &mut Pending, at: usize, client: u64, answer: &Value, known: bool, after: &mut After) {
        let item = &mut p.line.items[at];
        let mut data = answer.clone();
        let named = data.as_object_mut().and_then(|answer| answer.remove("job"));
        let Some(job) = named.as_ref().and_then(Value::as_str) else {
            let item = p.line.remove(at);
            if let Some(id) = &item.id {
                self.emit("queue.done", Some(id), &data);
            }
            match item.caller {
                Some(Caller::Rpc(tx)) => drop(tx.send(Ok(Joined::Answer(answer.clone())))),
                Some(Caller::Turn(tx)) => {
                    drop(tx.send(Err(EngineError::new("internal", format!("{} started no job", item.method)))));
                }
                None => {}
            }
            return;
        };
        item.state = State::Running(client, job.to_owned());
        item.book = data["id"].clone();
        match &item.id {
            Some(id) => {
                item.shared = known;
                self.emit("queue.started", Some(id), &data);
            }
            None => item.id = Some(job.to_owned()),
        }
        match item.caller.take() {
            Some(Caller::Rpc(tx)) => drop(tx.send(Ok(Joined::Answer(answer.clone())))),
            Some(Caller::Turn(tx)) => {
                let id = item.id.clone().unwrap_or_default();
                p.held += 1;
                let (events, hold) = (self.subscribe(), Hold(self.clone()));
                let started = Started { job: id, engine_job: job.to_owned(), events, hold };
                after.unused = tx.send(Ok(started)).err().and_then(Result::ok);
            }
            None => {}
        }
    }

    /// Sends an event of the engine to the clients of the API, by the id they know its job by. True when the line
    /// changed.
    pub(crate) fn pass_on(&self, p: &mut Pending, client: u64, job: Option<&str>, event: &str, data: &Value) -> bool {
        let Some(job) = job else {
            self.emit(event, None, data);
            return false;
        };
        let known = (client, job.to_owned());
        if let Some(at) = p.line.items.iter().position(|i| i.is_job(client, job)) {
            let item = &p.line.items[at];
            if ends_job(event) && data["reason"] == SHUTDOWN && !item.stopping && !item.followed {
                return false;
            }
            self.emit(event, item.id.as_deref(), data);
            if item.shared {
                self.emit(event, Some(job), data);
            }
            if ends_job(event) {
                p.line.seen.remove(&known);
                p.line.remove(at);
                return true;
            }
            return false;
        }
        if p.line.starting_on(client) && !p.line.seen.contains(&known) && !p.jobs.contains(&known) {
            p.line.early.push((job.to_owned(), event.to_owned(), data.clone()));
            return false;
        }
        if ends_job(event) {
            p.line.seen.remove(&known);
        } else {
            p.line.seen.insert(known);
        }
        self.emit(event, Some(job), data);
        false
    }

    /// Requests that wait in the line for a job of their own get their answer now: the program ends.
    pub fn end_turns(&self) {
        let mut after = After::default();
        self.end_waiting_turns(&mut lock(&self.0.pending), &mut after);
        self.finish(after);
    }

    fn end_waiting_turns(&self, p: &mut Pending, after: &mut After) {
        while let Some(at) = p.line.items.iter().position(|i| i.followed && i.state == State::Waiting) {
            after.changed = true;
            self.end_item(p, at, no_engine());
        }
    }

    /// The next engine goes on with what waits and starts the job that ran again. True when there was one.
    pub(crate) fn line_lost_engine(&self, client: u64, code: Option<i32>) -> bool {
        let mut after = After::default();
        let worked;
        {
            let mut p = lock(&self.0.pending);
            let on_it = |i: &Item| matches!(i.state, State::Starting(c) | State::Running(c, _) if c == client);
            worked = p.line.items.iter().any(on_it);
            if p.line.ready == Some(client) {
                p.line.ready = None;
            }
            let lost = if code == Some(0) { Lost::Unasked } else { Lost::Asked };
            let open = p.slots.iter().filter(|(key, _)| key.0 == client);
            let open: Vec<_> = open.filter_map(|(key, slot)| Some((*key, slot.item?))).collect();
            for (key, n) in open {
                self.answered(&mut p, key, n, &Err(exited_error()), lost, &mut after);
            }
            while let Some(at) =
                p.line.items.iter().position(|i| matches!(i.state, State::Running(c, _) if c == client))
            {
                after.changed = true;
                let item = &mut p.line.items[at];
                item.starts += u8::from(lost == Lost::Asked && !item.let_go);
                self.cut_off(&mut p, at);
            }
            if self.engine_id().is_none_or(|id| id == client) {
                self.end_waiting_turns(&mut p, &mut after);
            }
            p.line.seen.retain(|job| job.0 != client);
        }
        // What the file has comes to the same when it is read, and the next engine may need the folder's lock now.
        if after.changed && self.engine_id().is_none() {
            self.tell_line();
        } else {
            self.finish(after);
        }
        worked
    }

    fn cut_off(&self, p: &mut Pending, at: usize) {
        let item = &mut p.line.items[at];
        match item.ends_with_engine() {
            Some(error) => {
                // A caller that follows a job of its own knows the end from the end of the engine.
                item.id = item.id.take().filter(|id| !item.followed || id.starts_with("queue-"));
                self.end_item(p, at, error);
            }
            None => self.wait_again(p, at),
        }
    }

    /// Where a call that names a job of the line goes; `None` when it took a waiting one out.
    pub(crate) fn aim(&self, method: &str, mut params: Value) -> Option<(String, Value)> {
        let cancels = method.ends_with("cancel");
        let named = params["job"].as_str().or_else(|| params["id"].as_str().filter(|_| cancels));
        let Some(id) = named.map(str::to_owned) else { return Some((method.to_owned(), params)) };
        let mut method = method.to_owned();
        let own = id.starts_with("queue-");
        {
            let mut p = lock(&self.0.pending);
            let Some(at) = p.line.at(&id) else { return Some((method, params)) };
            let item = &mut p.line.items[at];
            match &item.state {
                State::Running(_, job) if cancels && (own || cancel_method(&item.method) == Some(method.as_str())) => {
                    (method, params) = item.cancel_request(job);
                    item.stopping = true;
                }
                State::Running(_, job) => {
                    params["job"] = json!(job);
                    return Some((method, params));
                }
                _ if cancels => {
                    drop(p);
                    self.leave_line(&id);
                    return None;
                }
                _ => return Some((method, params)),
            }
        }
        self.save_soon();
        Some((method, params))
    }

    /// Starts the first item when it may go. False when the line is empty.
    fn advance(&self) -> bool {
        let (mut requests, mut design) = (Vec::new(), None);
        let engine = {
            let mut p = lock(&self.0.pending);
            if p.line.items.is_empty() && !p.line.unsaved() {
                p.line.driver = None;
                return false;
            }
            let Some(client) = self.engine_id().filter(|id| !p.exited.contains(id)) else { return true };
            for item in &mut p.line.items {
                if let State::Running(runs_on, job) = &item.state
                    && *runs_on == client
                    && std::mem::take(&mut item.canceled)
                {
                    let (method, params) = item.cancel_request(job);
                    requests.push((None, (method, Arc::new(params))));
                    item.stopping = true;
                }
            }
            let next = p.line.next_for(client);
            if requests.is_empty() && next.is_none() {
                return true;
            }
            let Some(engine) = self.engine().filter(|e| e.id() == client) else { return true };
            if let Some(at) = next {
                let id = engine.reserve_id();
                requests.push((Some(id), begin(&mut p, at, (client, id))));
                let item = &p.line.items[at];
                design = item.designs().then_some(item.n);
            }
            engine
        };
        for (id, (method, params)) in requests {
            let id = id.unwrap_or_else(|| engine.reserve_id());
            engine.request_as(id, Some(API_CLIENT), &method, Arc::unwrap_or_clone(params));
        }
        if let Some(n) = design {
            self.cancel_design(&engine, n);
            self.line_changed();
        }
        true
    }

    /// A cancel that came while the design was sent may have reached the engine before it.
    fn cancel_design(&self, engine: &EngineClient, n: u64) {
        let canceled = |i: &&Item| i.n == n && i.designs() && i.canceled;
        let cancel = lock(&self.0.pending).line.items.iter().find(canceled).map(|i| i.cancel_request(""));
        if let Some((method, params)) = cancel {
            engine.request_as(engine.reserve_id(), Some(API_CLIENT), &method, params);
        }
    }
}

fn drive(hub: &Weak<Inner>) {
    let mut save_again = Instant::now() + ASK_AGAIN;
    loop {
        let now = Instant::now();
        if !hub.upgrade().is_some_and(|inner| Hub(inner).advance()) {
            return;
        }
        if now >= save_again {
            save_again = now + ASK_AGAIN;
            if let Some(inner) = hub.upgrade() {
                Hub(inner).save_soon();
            }
        }
        let refused = hub.upgrade().and_then(|inner| lock(&inner.pending).line.refused);
        let next = refused.filter(|again| *again > now).map_or(save_again, |again| again.min(save_again));
        std::thread::park_timeout(next.saturating_duration_since(Instant::now()));
    }
}

#[cfg(test)]
mod tests {
    use mimvox_engine_client::EngineMsg;
    use mimvox_engine_client::protocol::Event;

    use super::*;

    fn refusal(code: &str, reason: &str) -> EngineError {
        EngineError { reason: Some(reason.into()), ..EngineError::new(code, "No.") }
    }

    fn item(added: f64) -> Item {
        let caller = Some(Caller::Rpc(oneshot::channel().0));
        Item { added, ..Item::new(1, "tts.generate", json!({ "text": "a" }), caller) }
    }

    #[test]
    fn every_method_that_starts_a_job_can_wait_and_be_canceled() {
        let table: Value = serde_json::from_str(crate::docs::TABLE).unwrap();
        let methods = table["methods"].as_array().unwrap();
        for method in methods {
            let name = method["name"].as_str().unwrap();
            let starts = method["job"] == true && method["result"]["properties"]["job"].is_object() || name == DESIGN;
            assert_eq!(queues(name), starts, "{name}");
            if let Some(cancel) = cancel_method(name) {
                let cancel = methods.iter().find(|m| m["name"] == cancel).unwrap();
                let (_, params) = Item { method: name.into(), ..item(0.0) }.cancel_request("job-1");
                let known = cancel["params"]["properties"].as_object().unwrap();
                assert!(params.as_object().unwrap().keys().all(|key| known.contains_key(key)), "{name}: {params}");
            }
        }
    }

    #[test]
    fn a_title_is_one_short_line() {
        let (long, fits) = ("word ".repeat(100), "word".repeat(50));
        for (params, said) in [
            (json!({ "text": "  One\n two " }), "One two"),
            (json!({ "title": "Tale", "text": "One" }), "Tale"),
            (json!({ "text": fits }), &fits),
            (json!({ "path": "/music/a song.mp3" }), "a song.mp3"),
            (json!({ "path": "C:\\music\\a.mp3" }), "a.mp3"),
            (json!({ "paths": ["/a/b.wav", "/a/c.wav"] }), "b.wav"),
            (json!({ "chapters": [{ "title": "I" }] }), "I"),
            (json!({ "voice_id": "v" }), ""),
            (json!({}), ""),
        ] {
            assert_eq!(title(&params), said, "{params}");
        }
        let short = title(&json!({ "text": long }));
        assert!(short.ends_with("word…") && short.chars().count() <= TITLE_CHARS + 1, "{short}");
        assert_eq!(title(&json!({ "text": "ї".repeat(TITLE_CHARS) })).chars().count(), TITLE_CHARS);
    }

    #[test]
    fn a_model_is_waited_for_half_an_hour() {
        let mut item = item(0.0);
        let (start, loading) = (Instant::now(), refusal("not_ready", "loading"));
        let (almost, day) = (start + LOADING_LIMIT - Duration::from_secs(1), start + Duration::from_secs(86400));
        let paused = refusal("not_ready", "paused");
        assert!(item.waits_after(&loading, false, start));
        assert!(item.waits_after(&paused, false, almost), "the status may be on its way");
        assert!(!item.waits_after(&loading, false, start + LOADING_LIMIT));
        assert!(!item.waits_after(&paused, false, start + LOADING_LIMIT), "nothing shows a pause");
        assert!(item.waits_after(&paused, true, day), "a training may take a day");
        assert!(item.waits_after(&loading, false, day), "it loads after the training");
        assert!(!item.waits_after(&refusal("busy", "queue"), false, day));
    }

    #[test]
    fn a_pause_shows_until_the_engine_says_otherwise() {
        let mut line = Line::default();
        for (ready, models, paused) in [
            (true, json!({ "tts": "ready", "rvc": "ready" }), false),
            (false, json!({ "tts": "paused", "rvc": "paused" }), true),
            (false, json!({ "tts": "ready" }), true),
            (false, json!({ "rvc": "loading" }), false),
            (false, json!({ "tts": "paused" }), true),
            (true, Value::Null, false),
        ] {
            if ready {
                line.is_ready(1, &models);
            } else {
                line.models_are(&models);
            }
            assert_eq!(line.paused.contains(&true), paused, "{models}");
        }
    }

    #[test]
    fn the_line_and_the_app_never_wait_for_each_other() {
        for (added, other, held, goes) in [
            (5.0, None, false, true),
            (5.0, None, true, false),
            (5.0, Some(4.0), false, false),
            (5.0, Some(5.0), false, true),
            (5.0, Some(6.0), false, true),
            (5.0, Some(6.0), true, false),
        ] {
            let mut line = Line { ready: Some(1), other_since: other, held, ..Line::default() };
            line.items.push(item(added));
            assert_eq!(line.next_for(1).is_some(), goes, "{added} {other:?} {held}");
            assert_eq!(line.next_for(2), None, "an engine that is not ready");
        }
    }

    #[test]
    fn a_job_that_ended_while_the_engine_refused_has_it_asked_again() {
        for (ends_meanwhile, refused) in [(true, false), (false, true)] {
            let (hub, _exits) = Hub::new();
            let mut events = hub.subscribe();
            {
                let mut p = lock(&hub.0.pending);
                p.line.ready = Some(1);
                p.line.items.push(Item { id: Some("queue-1".into()), caller: None, ..item(0.0) });
                begin(&mut p, 0, (1, 7));
                assert_eq!(p.line.next_for(1), None, "one at a time");
            }
            if ends_meanwhile {
                let done = Event { event: "tts.done".into(), job: Some("job-1".into()), data: json!({}) };
                hub.observe(1, &EngineMsg::Event(done));
                assert!(events.try_recv().is_err(), "it may be the job that starts");
            }
            hub.observe(1, &EngineMsg::Response { id: 7, result: Err(refusal("busy", "book")) });
            let p = lock(&hub.0.pending);
            assert_eq!((p.line.items.len(), p.line.next_for(1).is_none()), (1, refused));
            drop(p);
            assert_eq!(events.try_recv().ok().and_then(|e| e.job.clone()), ends_meanwhile.then(|| "job-1".into()));
        }
    }

    #[test]
    fn dialogue_queues_cancels_and_needs_license() {
        assert_eq!(cancel_method("tts.dialogue"), Some("tts.cancel"));
        assert!(queues("tts.dialogue"));
        assert!(needs_license("tts.dialogue", &json!({})));
        let item = Item::new(1, "tts.dialogue", json!({ "lines": [{ "voice_id": "v1", "text": "Hello Bob." }] }), None);
        assert_eq!(item.title, "Hello Bob.");
        assert_eq!(item.voice_id.as_deref(), Some("v1"));
    }
}
