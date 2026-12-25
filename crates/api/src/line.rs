use std::collections::HashSet;
use std::sync::{Arc, Weak};
use std::time::{Duration, Instant, SystemTime};

use mimvox_engine_client::protocol::EngineError;
use mimvox_engine_client::{EngineClient, NOT_RUNNING};
use serde_json::{Value, json};
use tokio::sync::{Notify, broadcast, oneshot};

use crate::hub::{
    API_CLIENT, EngineEvent, Hold, Hub, Inner, Pending, Reply, Slot, check_size, ends_job, exited_error, lock,
    no_engine,
};

const MAX_WAITING: usize = 100;
/// The engine does not say when a take of another program is made.
const ASK_AGAIN: Duration = Duration::from_secs(10);
/// As the app's queue has it: a model still loading after half an hour never will.
const LOADING_LIMIT: Duration = Duration::from_secs(1800);
const TITLE_CHARS: usize = 80;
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
}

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
    method: String,
    params: Value,
    title: String,
    voice_id: Option<String>,
    added: f64,
    state: State,
    caller: Option<Caller>,
    cancelled: bool,
    /// An engine ended before it answered this one.
    lost: bool,
    loading_since: Option<Instant>,
    book: Value,
    /// The job ran before this item asked for it: others know it by the engine's id.
    shared: bool,
}

#[derive(Default)]
pub(crate) struct Line {
    items: Vec<Item>,
    last: u64,
    /// The engine that said `ready`.
    pub(crate) ready: Option<u64>,
    other_since: Option<f64>,
    held: bool,
    /// The engine refused the first item, and nothing has happened since that could change its answer.
    refused: bool,
    /// Something did happen while the engine was asked.
    freed: bool,
    driven: bool,
    /// Jobs that events have named and not ended.
    seen: HashSet<(u64, String)>,
    /// Events of unknown jobs that came while the engine was asked: one of them may be the job it starts.
    early: Vec<(String, String, Value)>,
}

/// What is left to do once the hub is unlocked.
#[derive(Default)]
struct After {
    changed: bool,
    /// Dropping its hold locks the hub.
    unused: Option<Started>,
}

/// The method that cancels a job of `method`; `None` for a method that starts none.
fn cancel_method(method: &str) -> Option<&'static str> {
    Some(match method {
        "tts.generate" | "voices.make_reference" => "tts.cancel",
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
        _ => return None,
    })
}

/// Methods that `queue` works for.
pub(crate) fn queues(method: &str) -> bool {
    cancel_method(method).is_some()
}

fn title(params: &Value) -> String {
    let text = |v: &Value| v.as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned);
    let file = |v: &Value| text(v).map(|path| path.rsplit(['/', '\\']).next().unwrap_or_default().to_owned());
    let said = text(&params["title"])
        .or_else(|| text(&params["text"]))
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
    fn new(n: u64, method: &str, params: Value, caller: Caller) -> Self {
        let of_voice = method.starts_with("voices.").then(|| &params["id"]);
        let voice_id = params["voice_id"].as_str().or_else(|| of_voice?.as_str()).map(str::to_owned);
        let added = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).unwrap_or_default().as_secs_f64();
        Self {
            n,
            id: None,
            method: method.to_owned(),
            title: title(&params),
            params,
            voice_id,
            added,
            state: State::Waiting,
            caller: Some(caller),
            cancelled: false,
            lost: false,
            loading_since: None,
            book: Value::Null,
            shared: false,
        }
    }

    fn runs(&self) -> bool {
        matches!(self.state, State::Running(..))
    }

    fn is_job(&self, client: u64, job: &str) -> bool {
        matches!(&self.state, State::Running(c, j) if *c == client && j == job)
    }

    fn cancel_request(&self, job: &str) -> (String, Value) {
        let method = cancel_method(&self.method).unwrap_or("tts.cancel");
        let params = match method {
            "book.cancel" => json!({ "id": self.book }),
            "book.cast_cancel" => json!({}),
            _ => json!({ "job": job }),
        };
        (method.to_owned(), params)
    }

    /// Whether the engine may take the job later.
    fn waits_after(&mut self, error: &EngineError, now: Instant) -> bool {
        let reason = error.reason.as_deref().unwrap_or_default();
        match (error.code.as_str(), reason) {
            ("not_ready", "loading") => now.duration_since(*self.loading_since.get_or_insert(now)) < LOADING_LIMIT,
            ("busy", reason) if OTHER_JOB.contains(&reason) => {
                self.loading_since = None;
                true
            }
            ("not_ready", "paused") => {
                self.loading_since = None;
                true
            }
            _ => false,
        }
    }
}

impl Line {
    fn waiting(&self) -> usize {
        self.items.iter().filter(|i| !i.runs()).count()
    }

    fn starting_on(&self, client: u64) -> bool {
        self.items.iter().any(|i| i.state == State::Starting(client))
    }

    fn at(&self, id: &str) -> Option<usize> {
        self.items.iter().position(|i| i.id.as_deref() == Some(id))
    }

    /// Of two added at once the line's goes, so that neither side waits for the other.
    fn may_go(&self, added: f64) -> bool {
        !self.held && self.other_since.is_none_or(|since| added <= since)
    }

    fn remove(&mut self, at: usize) -> Item {
        self.refused = false;
        self.items.remove(at)
    }

    fn next_for(&self, client: u64) -> Option<usize> {
        if self.refused || self.ready != Some(client) || self.items.iter().any(|i| i.state != State::Waiting) {
            return None;
        }
        self.items.first().filter(|i| self.may_go(i.added)).map(|_| 0)
    }
}

/// The slot is open before the request goes out, so its answer is always expected.
fn begin(p: &mut Pending, at: usize, key: (u64, u64)) -> (String, Value) {
    let item = &mut p.line.items[at];
    item.state = State::Starting(key.0);
    p.slots.insert(key, Slot { tx: None, starts_job: true, item: Some(item.n), holds_engine: false });
    p.line.freed = false;
    let item = &p.line.items[at];
    (item.method.clone(), item.params.clone())
}

impl Hub {
    /// The jobs sent to wait their turn, oldest first.
    pub fn line(&self) -> Vec<LineItem> {
        let shown = |i: &Item| {
            Some(LineItem {
                id: i.id.clone()?,
                method: i.method.clone(),
                title: i.title.clone(),
                voice_id: i.voice_id.clone(),
                added: i.added,
                state: if i.runs() { LineState::Running } else { LineState::Waiting },
            })
        };
        lock(&self.0.pending).line.items.iter().filter_map(shown).collect()
    }

    /// When the oldest that waits was added, unix seconds.
    pub fn line_waits_since(&self) -> Option<f64> {
        lock(&self.0.pending).line.items.iter().find(|i| !i.runs()).map(|i| i.added)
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
                State::Starting(_) => {
                    item.cancelled = true;
                    None
                }
                State::Running(client, job) => Some((*client, item.cancel_request(job))),
            }
        };
        if let Some((client, (method, params))) = request
            && let Some(engine) = self.engine().filter(|e| e.id() == client)
        {
            engine.request_as(engine.reserve_id(), Some(API_CLIENT), &method, params);
        }
        self.0.wake.notify_one();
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

    /// Runs after every change of the line. Set once.
    pub fn on_line(&self, then: impl Fn() + Send + Sync + 'static) {
        let _ = self.0.on_line.set(Box::new(then));
    }

    pub(crate) fn line_held(&self) -> bool {
        lock(&self.0.pending).line.held
    }

    pub(crate) fn line_changed(&self) {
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
        (line.refused, line.freed) = (false, true);
        self.0.wake.notify_one();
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
            if p.line.waiting() >= MAX_WAITING {
                let mut full = EngineError::new("busy", format!("{MAX_WAITING} jobs wait already"));
                full.reason = Some("queue".into());
                return Err(full);
            }
            let item = Item::new(p.line.last + 1, method, params, caller);
            let n = item.n;
            let goes = p.line.items.is_empty() && p.line.may_go(item.added);
            let request = if goes {
                let engine = self.engine().ok_or_else(no_engine)?;
                if p.exited.contains(&engine.id()) {
                    return Err(exited_error());
                }
                p.line.items.push(item);
                let id = engine.reserve_id();
                let (method, params) = begin(&mut p, 0, (engine.id(), id));
                Some((engine, id, method, params))
            } else {
                p.line.items.push(item);
                let last = p.line.items.len() - 1;
                self.wait(&mut p, last);
                after.changed = true;
                None
            };
            p.line.last = n;
            if !std::mem::replace(&mut p.line.driven, true) {
                tokio::spawn(drive(Arc::downgrade(&self.0), self.0.wake.clone()));
            }
            (n, request)
        };
        if let Some((engine, id, method, params)) = request {
            engine.request_as(id, Some(API_CLIENT), &method, params);
        }
        self.finish(after);
        Ok(n)
    }

    fn wait(&self, p: &mut Pending, at: usize) {
        let item = &mut p.line.items[at];
        item.state = State::Waiting;
        if item.id.is_some() {
            return;
        }
        let id = format!("queue-{}", item.n);
        item.id = Some(id.clone());
        self.emit("queue.waiting", Some(&id), &json!({ "ahead": at }));
        match item.caller.take() {
            Some(Caller::Rpc(tx)) => {
                let _ = tx.send(Ok(Joined::Waits { id, ahead: at }));
            }
            turn => item.caller = turn,
        }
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
            let not_running = |e: &EngineError| e.detail.as_deref().is_some_and(|d| d.starts_with(NOT_RUNNING));
            let lost = result.as_ref().err().is_some_and(not_running);
            self.answered(&mut p, key, n, result, lost, &mut after);
        }
        self.0.wake.notify_one();
        self.finish(after);
    }

    fn answered(&self, p: &mut Pending, key: (u64, u64), n: u64, result: &Reply, lost: bool, after: &mut After) {
        let client = key.0;
        let job = result.as_ref().ok().and_then(|answer| answer["job"].as_str());
        let known = job.is_some_and(|job| {
            let job = (client, job.to_owned());
            p.line.seen.contains(&job) || p.jobs.contains(&job)
        });
        p.answer(key, result);
        let Some(at) = p.line.items.iter().position(|i| i.n == n) else { return };
        let item = &mut p.line.items[at];
        let first = item.id.is_none();
        match result {
            Ok(answer) => {
                after.changed = true;
                self.taken(p, at, client, answer, known, after);
            }
            Err(_) if item.cancelled => {
                after.changed |= !first;
                self.end_item(p, at, taken_out());
            }
            Err(e) => {
                let gone = matches!(&item.caller, Some(Caller::Rpc(tx)) if tx.is_closed());
                let again = if lost {
                    !first && !std::mem::replace(&mut item.lost, true)
                } else {
                    !gone && item.waits_after(e, Instant::now())
                };
                after.changed |= first == again;
                if again {
                    self.wait(p, at);
                    p.line.refused = !p.line.freed;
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
        item.params = Value::Null;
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

    /// What waits goes on with the next engine; the job that ran has ended.
    pub(crate) fn line_lost_engine(&self, client: u64) {
        let mut after = After::default();
        {
            let mut p = lock(&self.0.pending);
            let open = p.slots.iter().filter(|(key, _)| key.0 == client);
            let open: Vec<_> = open.filter_map(|(key, slot)| Some((*key, slot.item?))).collect();
            for (key, n) in open {
                self.answered(&mut p, key, n, &Err(exited_error()), true, &mut after);
            }
            while let Some(at) =
                p.line.items.iter().position(|i| matches!(i.state, State::Running(c, _) if c == client))
            {
                after.changed = true;
                let ended = EngineError::new("internal", "The voice engine stopped during the job.");
                if p.line.items[at].id.as_deref().is_some_and(|id| id.starts_with("queue-")) {
                    self.end_item(&mut p, at, ended);
                } else {
                    p.line.remove(at);
                }
            }
            p.line.seen.retain(|job| job.0 != client);
            if p.line.ready == Some(client) {
                p.line.ready = None;
            }
        }
        self.finish(after);
    }

    /// Where a call that names a job of the line goes; `None` when it took a waiting one out.
    pub(crate) fn aim(&self, method: &str, mut params: Value) -> Option<(String, Value)> {
        let cancels = method.ends_with("cancel");
        let named = params["job"].as_str().or_else(|| params["id"].as_str().filter(|_| cancels));
        let Some(id) = named.filter(|id| id.starts_with("queue-")).map(str::to_owned) else {
            return Some((method.to_owned(), params));
        };
        {
            let p = lock(&self.0.pending);
            let item = p.line.at(&id).map(|at| &p.line.items[at]);
            match item.map(|i| (i, &i.state)) {
                Some((item, State::Running(_, job))) if cancels => return Some(item.cancel_request(job)),
                Some((_, State::Running(_, job))) => {
                    params["job"] = json!(job);
                    return Some((method.to_owned(), params));
                }
                Some(_) if cancels => {}
                _ => return Some((method.to_owned(), params)),
            }
        }
        self.leave_line(&id);
        None
    }

    /// Starts the first item when it may go. False when the line is empty.
    fn advance(&self) -> bool {
        let mut requests = Vec::new();
        let engine = {
            let mut p = lock(&self.0.pending);
            if p.line.items.is_empty() {
                p.line.driven = false;
                return false;
            }
            let id = lock(&self.0.engine).as_ref().map(|e| e.id());
            let Some(client) = id.filter(|id| !p.exited.contains(id)) else { return true };
            for item in &mut p.line.items {
                if let State::Running(runs_on, job) = &item.state
                    && *runs_on == client
                    && std::mem::take(&mut item.cancelled)
                {
                    requests.push((None, item.cancel_request(job)));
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
            }
            engine
        };
        for (id, (method, params)) in requests {
            engine.request_as(id.unwrap_or_else(|| engine.reserve_id()), Some(API_CLIENT), &method, params);
        }
        true
    }
}

async fn drive(hub: Weak<Inner>, wake: Arc<Notify>) {
    while hub.upgrade().is_some_and(|inner| Hub(inner).advance()) {
        if tokio::time::timeout(ASK_AGAIN, wake.notified()).await.is_err()
            && let Some(inner) = hub.upgrade()
        {
            lock(&inner.pending).line.refused = false;
        }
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
        let caller = Caller::Rpc(oneshot::channel().0);
        Item { added, ..Item::new(1, "tts.generate", json!({ "text": "a" }), caller) }
    }

    #[test]
    fn every_method_that_starts_a_job_can_wait_and_be_cancelled() {
        let table: Value = serde_json::from_str(crate::docs::TABLE).unwrap();
        let methods = table["methods"].as_array().unwrap();
        for method in methods {
            let name = method["name"].as_str().unwrap();
            let starts = method["job"] == true && method["result"]["properties"]["job"].is_object();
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
        let long = "word ".repeat(100);
        for (params, said) in [
            (json!({ "text": "  One\n two " }), "One two"),
            (json!({ "title": "Tale", "text": "One" }), "Tale"),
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
        assert!(item.waits_after(&loading, start));
        assert!(item.waits_after(&loading, start + LOADING_LIMIT - Duration::from_secs(1)));
        assert!(!item.waits_after(&loading, start + LOADING_LIMIT));
        let day = start + Duration::from_secs(86400);
        assert!(item.waits_after(&refusal("not_ready", "paused"), day), "a training may take a day");
        assert!(item.waits_after(&loading, day), "it loads after the training");
        assert!(!item.waits_after(&refusal("busy", "queue"), day));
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
}
