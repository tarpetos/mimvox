//! Follows `GET /events` for the whole run: every job's latest progress and its end, so a wait can start after the job.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::StreamExt;
use serde::Serialize;
use serde_json::{Value, json};
use tokio::sync::{Notify, broadcast, watch};

use crate::api::{Api, ApiError};

const MAX_JOBS: usize = 1000;
const RETRY_MAX: Duration = Duration::from_secs(10);
/// The end event of a job that has just left the queue may still be on its way, and a new Mimvox may still read its queue.
const LOOK_AGAIN: Duration = Duration::from_secs(1);

#[derive(Clone, Debug)]
pub struct Event {
    pub event: String,
    pub job: Option<String>,
    pub data: Value,
}

impl Event {
    fn of(job: &str, event: &str, data: Value) -> Self {
        Self { event: event.into(), job: Some(job.into()), data }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    /// In the API's queue; the engine does not have it yet.
    Waiting,
    Running,
    Done,
    Paused,
    Error,
}

#[derive(Clone, Debug, Serialize)]
pub struct JobState {
    pub job: String,
    pub state: State,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub method: Option<String>,
    /// The last event of the job.
    pub event: String,
    /// While it waits: the jobs before it when it joined the queue.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ahead: Option<u64>,
    /// What its method answered, without the job: a job that waited has it only from its turn on.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub started: Option<Value>,
    /// The data of its latest progress event.
    pub progress: Option<Value>,
    /// The data of its end event.
    pub result: Option<Value>,
    #[serde(skip)]
    pub voice_id: Option<String>,
    #[serde(skip)]
    seq: u64,
    #[serde(skip)]
    connection: u64,
}

impl JobState {
    fn new(job: &str) -> Self {
        Self {
            job: job.into(),
            state: State::Running,
            method: None,
            event: String::new(),
            ahead: None,
            started: None,
            progress: None,
            result: None,
            voice_id: None,
            seq: 0,
            connection: 0,
        }
    }

    pub fn ended(&self) -> bool {
        !matches!(self.state, State::Running | State::Waiting)
    }

    pub fn waits(&self) -> bool {
        self.state == State::Waiting
    }

    fn is_of(&self, family: &str) -> bool {
        self.event.starts_with(family) || self.method.as_deref().is_some_and(|m| m.starts_with(family))
    }

    /// A job the engine took with it when it exited.
    pub fn lost(job: &str, event: &str) -> Self {
        let result = json!({ "code": "internal", "message": "the engine exited" });
        Self { state: State::Error, event: event.into(), result: Some(result), ..Self::new(job) }
    }
}

/// An id of the API's queue. Unlike the engine's own jobs, these go on with the next engine and the next Mimvox.
pub fn is_queued_id(job: &str) -> bool {
    job.starts_with("queue-")
}

pub fn end_missed() -> ApiError {
    let message = "the job is no longer in the queue: it ended while this server was not connected to Mimvox, so how it \
                   ended is not known. list_results shows what was saved (book_status for a book).";
    ApiError::new("missed", message)
}

/// How an event ends its job, if it does.
pub fn end_state(event: &str) -> Option<State> {
    if event == "redub.transcript" {
        return Some(State::Done);
    }
    match event.rsplit(['.', '_']).next() {
        Some("done") => Some(State::Done),
        Some("paused") => Some(State::Paused),
        Some("error") => Some(State::Error),
        _ => None,
    }
}

/// Progress as (value, total) and a short message, for MCP progress notifications.
pub fn progress_of(ev: &Event, total_hint: Option<f64>) -> Option<(f64, Option<f64>, String)> {
    let d = &ev.data;
    let mut message = ev.event.clone();
    if let Some(stage) = d["stage"].as_str() {
        message.push_str(&format!(" {stage}"));
    }
    if let (Some(e), Some(n)) = (d["epoch"].as_u64(), d["total_epochs"].as_u64()) {
        message.push_str(&format!(", epoch {e}/{n}"));
    }
    if let (Some(c), Some(n)) = (d["chapter"].as_u64(), d["chapters"].as_u64()) {
        message.push_str(&format!(", chapter {}/{n}", c + 1));
    }
    if let Some(pct) = d["pct"].as_f64().or_else(|| d["percent"].as_f64()) {
        return Some((pct, Some(100.0), message));
    }
    let index = d["index"].as_f64()?;
    let total = d["segments"].as_f64().or(total_hint);
    if let Some(n) = total {
        message.push_str(&format!(" {}/{n}", index + 1.0));
    }
    Some((index + 1.0, total, message))
}

#[derive(Default)]
struct Jobs {
    map: HashMap<String, JobState>,
    seq: u64,
    connection: u64,
}

impl Jobs {
    fn entry(&mut self, job: &str) -> &mut JobState {
        self.seq += 1;
        let (seq, connection) = (self.seq, self.connection);
        // Mimvox may have started anew since the last connection, and its ids with it.
        if self.map.get(job).is_some_and(|s| s.ended() && s.connection != connection) {
            self.map.remove(job);
        }
        let st = self.map.entry(job.to_string()).or_insert_with(|| JobState::new(job));
        (st.seq, st.connection) = (seq, connection);
        st
    }

    fn unfinished(&self) -> impl Iterator<Item = &JobState> {
        self.map.values().filter(|s| !s.ended())
    }
}

/// The stream's state after the latest attempt to open it.
#[derive(Clone)]
struct Conn {
    result: Result<(), String>,
    attempts: u64,
}

struct Inner {
    api: Arc<Api>,
    jobs: Mutex<Jobs>,
    live: broadcast::Sender<Event>,
    conn: watch::Sender<Conn>,
    wake: Notify,
}

#[derive(Clone)]
pub struct Tracker {
    inner: Arc<Inner>,
}

impl Tracker {
    /// Connects in the background and reconnects whenever the stream ends.
    pub fn start(api: Arc<Api>) -> Self {
        let (live, _) = broadcast::channel(4096);
        let (conn, _) = watch::channel(Conn { result: Err("not connected yet".into()), attempts: 0 });
        let inner = Arc::new(Inner { api, jobs: Mutex::default(), live, conn, wake: Notify::new() });
        tokio::spawn(follow(inner.clone()));
        Self { inner }
    }

    /// Waits until the stream is open, so a job started next cannot end unseen. While it is not, this tries once more.
    pub async fn ready(&self, timeout: Duration) -> Result<(), String> {
        let mut rx = self.inner.conn.subscribe();
        let before = {
            let conn = rx.borrow_and_update();
            if conn.result.is_ok() {
                return Ok(());
            }
            conn.attempts
        };
        self.inner.wake.notify_one();
        let conn = match tokio::time::timeout(timeout, rx.wait_for(|c| c.result.is_ok() || c.attempts > before)).await {
            Ok(Ok(conn)) => conn.clone(),
            _ => self.inner.conn.borrow().clone(),
        };
        conn.result
    }

    pub fn is_connected(&self) -> bool {
        self.inner.conn.borrow().result.is_ok()
    }

    /// The live events from now on, and the job's state so far (in that order, so nothing falls between).
    pub fn watch(&self, job: &str) -> (broadcast::Receiver<Event>, Option<JobState>) {
        let rx = self.inner.live.subscribe();
        (rx, self.job(job))
    }

    pub fn job(&self, job: &str) -> Option<JobState> {
        self.inner.jobs.lock().unwrap().map.get(job).cloned()
    }

    /// Records a job its start answer named, so it is known before its first event.
    pub fn started(&self, job: &str, method: &str, params: &Value, answer: &Value) {
        let mut jobs = self.inner.jobs.lock().unwrap();
        let st = jobs.entry(job);
        st.method = Some(method.to_string());
        st.voice_id = params["voice_id"].as_str().map(str::to_string);
        let unseen = st.event.is_empty();
        if unseen {
            st.event = method.to_string();
        }
        if answer["queued"] != true {
            let mut answer = answer.clone();
            answer.as_object_mut().map(|a| a.remove("job"));
            st.started = Some(answer);
        } else if unseen {
            st.state = State::Waiting;
            st.ahead = answer["ahead"].as_u64();
        }
    }

    /// The jobs that wait or run whose last event or method begins with `family`, e.g. "train.", the latest first.
    pub fn unfinished(&self, family: &str) -> Vec<JobState> {
        let jobs = self.inner.jobs.lock().unwrap();
        let mut found: Vec<JobState> = jobs.unfinished().filter(|s| s.is_of(family)).cloned().collect();
        found.sort_unstable_by_key(|s| std::cmp::Reverse(s.seq));
        found
    }
}

async fn follow(inner: Arc<Inner>) {
    let mut delay = Duration::from_secs(1);
    loop {
        let reason = match inner.api.events().await {
            Ok(res) => {
                inner.jobs.lock().unwrap().connection += 1;
                set_conn(&inner, Ok(()));
                tokio::spawn(catch_up(inner.clone()));
                delay = Duration::from_secs(1);
                let mut stream = res.bytes_stream();
                // Bytes until a block is whole: a chunk can end inside a UTF-8 character.
                let mut buf = Vec::new();
                loop {
                    match stream.next().await {
                        Some(Ok(chunk)) => {
                            buf.extend_from_slice(&chunk);
                            while let Some(end) = buf.windows(2).position(|w| w == b"\n\n") {
                                let block: Vec<u8> = buf.drain(..end + 2).collect();
                                handle_block(&inner, &String::from_utf8_lossy(&block));
                            }
                        }
                        Some(Err(e)) => break e.to_string(),
                        None => break "the event stream ended".to_string(),
                    }
                }
            }
            Err(e) => e.to_string(),
        };
        set_conn(&inner, Err(reason));
        tokio::select! {
            _ = tokio::time::sleep(delay) => {}
            _ = inner.wake.notified() => {}
        }
        delay = (delay * 2).min(RETRY_MAX);
    }
}

/// Asks what became of the queued jobs while no events came.
async fn catch_up(inner: Arc<Inner>) {
    let mut gone: Vec<String> = {
        let jobs = inner.jobs.lock().unwrap();
        jobs.unfinished().filter(|s| is_queued_id(&s.job)).map(|s| s.job.clone()).collect()
    };
    for _ in 0..2 {
        if gone.is_empty() {
            return;
        }
        let Ok(queue) = inner.api.queue().await else { return };
        gone.retain(|job| match queue.find(job) {
            Some((ahead, item)) => {
                if item["state"] == "waiting" {
                    tell(&inner, Event::of(job, "queue.waiting", json!({ "ahead": ahead })));
                }
                false
            }
            None => true,
        });
        tokio::time::sleep(LOOK_AGAIN).await;
    }
    for job in gone {
        let ended = inner.jobs.lock().unwrap().map.get(&job).is_none_or(JobState::ended);
        if !ended {
            tell(&inner, Event::of(&job, "queue.error", end_missed().to_json()));
        }
    }
}

fn tell(inner: &Inner, ev: Event) {
    record(inner, &ev);
    let _ = inner.live.send(ev);
}

fn set_conn(inner: &Inner, result: Result<(), String>) {
    inner.conn.send_modify(|c| {
        c.result = result;
        c.attempts += 1;
    });
}

fn handle_block(inner: &Inner, block: &str) {
    let data: Vec<&str> =
        block.lines().filter_map(|l| l.strip_prefix("data:")).map(|l| l.strip_prefix(' ').unwrap_or(l)).collect();
    if data.is_empty() {
        return;
    }
    let Ok(v) = serde_json::from_str::<Value>(&data.join("\n")) else { return };
    let ev = Event {
        event: v["event"].as_str().unwrap_or_default().to_string(),
        job: v["job"].as_str().map(str::to_string),
        data: v["data"].clone(),
    };
    tell(inner, ev);
}

fn record(inner: &Inner, ev: &Event) {
    let mut jobs = inner.jobs.lock().unwrap();
    match ev.event.as_str() {
        "ready" => jobs.map.retain(|job, _| is_queued_id(job)),
        "engine.exited" => {
            for st in jobs.map.values_mut().filter(|s| !s.ended() && !is_queued_id(&s.job)) {
                let lost = JobState::lost(&st.job, &ev.event);
                (st.state, st.event, st.progress, st.result) = (lost.state, lost.event, None, lost.result);
            }
        }
        _ => {}
    }
    let Some(job) = &ev.job else { return };
    let st = jobs.entry(job);
    st.event = ev.event.clone();
    st.ahead = None;
    match (ev.event.as_str(), end_state(&ev.event)) {
        (_, Some(state)) => {
            st.state = state;
            st.result = Some(ev.data.clone());
        }
        ("queue.waiting", _) => {
            st.state = State::Waiting;
            st.ahead = ev.data["ahead"].as_u64();
            (st.started, st.progress) = (None, None);
        }
        ("queue.started", _) => {
            st.state = State::Running;
            st.started = Some(ev.data.clone());
        }
        _ => {
            st.state = State::Running;
            st.progress = Some(ev.data.clone());
        }
    }
    if jobs.map.len() > MAX_JOBS {
        let mut ended: Vec<(u64, String)> =
            jobs.map.values().filter(|s| s.ended()).map(|s| (s.seq, s.job.clone())).collect();
        ended.sort_unstable();
        for (_, id) in ended.into_iter().take(MAX_JOBS / 2) {
            jobs.map.remove(&id);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ev(event: &str, job: Option<&str>, data: Value) -> Event {
        Event { event: event.into(), job: job.map(str::to_string), data }
    }

    #[test]
    fn ends() {
        for (e, s) in [
            ("tts.done", Some(State::Done)),
            ("redub.transcript", Some(State::Done)),
            ("voices.media.done", Some(State::Done)),
            ("voices.make_reference.done", Some(State::Done)),
            ("voices.make_reference.error", Some(State::Error)),
            ("train.paused", Some(State::Paused)),
            ("book.error", Some(State::Error)),
            ("job.error", Some(State::Error)),
            ("book.cast_done", Some(State::Done)),
            ("book.cast_error", Some(State::Error)),
            ("book.cast_progress", None),
            ("queue.error", Some(State::Error)),
            ("queue.done", Some(State::Done)),
            ("queue.waiting", None),
            ("queue.started", None),
            ("tts.chunk", None),
            ("book.chapter", None),
        ] {
            assert_eq!(end_state(e), s, "{e}");
        }
    }

    #[test]
    fn progress() {
        let p = progress_of(
            &ev("train.progress", Some("job-1"), json!({"stage":"train","pct":40.0,"epoch":3,"total_epochs":9})),
            None,
        );
        assert_eq!(p, Some((40.0, Some(100.0), "train.progress train, epoch 3/9".into())));
        let p = progress_of(&ev("tts.chunk", Some("job-1"), json!({"index":1})), Some(3.0));
        assert_eq!(p, Some((2.0, Some(3.0), "tts.chunk 2/3".into())));
        assert_eq!(progress_of(&ev("voice.warm", None, json!({"ok":true})), None), None);
    }

    fn tracker() -> Tracker {
        Tracker {
            inner: Arc::new(Inner {
                api: Arc::new(Api::new("http://127.0.0.1:1", None).unwrap()),
                jobs: Mutex::default(),
                live: broadcast::channel(4).0,
                conn: watch::channel(Conn { result: Ok(()), attempts: 0 }).0,
                wake: Notify::new(),
            }),
        }
    }

    #[test]
    fn unfinished_jobs_by_family() {
        let tracker = tracker();
        let training = || tracker.unfinished("train.").into_iter().map(|s| s.job).collect::<Vec<_>>();
        tracker.started("job-1", "train.start", &json!({ "voice_id": "v" }), &json!({ "job": "job-1" }));
        assert_eq!(training(), ["job-1"]);
        record(&tracker.inner, &ev("train.progress", Some("job-1"), json!({"pct": 5.0})));
        tracker.started("job-1", "train.start", &json!({}), &json!({ "job": "job-1" }));
        assert_eq!(tracker.job("job-1").unwrap().event, "train.progress");
        tracker.started("queue-2", "train.start", &json!({}), &json!({ "job": "queue-2", "queued": true, "ahead": 1 }));
        assert_eq!(training(), ["queue-2", "job-1"]);
        record(&tracker.inner, &ev("train.done", Some("job-1"), json!({})));
        record(&tracker.inner, &ev("queue.error", Some("queue-2"), json!({"code": "cancelled"})));
        assert!(training().is_empty());
        tracker.started("job-3", "tts.generate", &json!({}), &json!({ "job": "job-3" }));
        assert!(training().is_empty());
    }

    #[test]
    fn a_queued_job_outlives_its_engine() {
        let tracker = tracker();
        let state = |job: &str| tracker.job(job).map(|s| s.state);
        let queued = |job: &str| json!({ "job": job, "queued": true, "ahead": 1 });
        for job in ["queue-1", "queue-2"] {
            record(&tracker.inner, &ev("queue.waiting", Some(job), json!({"ahead": 1})));
        }
        record(&tracker.inner, &ev("queue.started", Some("queue-1"), json!({"segments": 3})));
        tracker.started("queue-1", "tts.generate", &json!({}), &queued("queue-1"));
        assert_eq!(state("queue-1"), Some(State::Running), "its start came before the answer");
        assert_eq!(tracker.job("queue-1").unwrap().started, Some(json!({"segments": 3})));
        tracker.started("queue-2", "tts.generate", &json!({}), &queued("queue-2"));
        record(&tracker.inner, &ev("tts.chunk", Some("job-9"), json!({"index": 0})));
        record(&tracker.inner, &ev("engine.exited", None, json!({"code": 1})));
        assert_eq!((state("job-9"), state("queue-2")), (Some(State::Error), Some(State::Waiting)));
        assert_eq!(state("queue-1"), Some(State::Running));
        record(&tracker.inner, &ev("queue.waiting", Some("queue-1"), json!({"ahead": 0})));
        record(&tracker.inner, &ev("ready", None, json!({})));
        assert_eq!((state("job-9"), state("queue-1")), (None, Some(State::Waiting)));
        assert_eq!(tracker.job("queue-1").unwrap().started, None, "it starts from the beginning");
        assert_eq!(tracker.job("queue-2").unwrap().ahead, Some(1));
        record(&tracker.inner, &ev("queue.started", Some("queue-1"), json!({"segments": 3})));
        assert_eq!(state("queue-1"), Some(State::Running));
    }

    #[test]
    fn an_ended_job_gives_its_id_to_the_next_mimvox() {
        let tracker = tracker();
        record(&tracker.inner, &ev("tts.done", Some("job-1"), json!({})));
        tracker.inner.jobs.lock().unwrap().connection += 1;
        assert_eq!(tracker.job("job-1").unwrap().state, State::Done, "its result can still be asked for");
        let answer = json!({ "job": "job-1" });
        tracker.started("job-1", "tts.generate", &json!({}), &answer);
        let st = tracker.job("job-1").unwrap();
        assert_eq!((st.state, st.result), (State::Running, None));
    }
}
