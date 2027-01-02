//! Jobs that wait their turn, against fake_engine_src: an engine whose jobs end when the test says so.

use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use mimvox_api::{ApiConfig, AwayBook, EngineEvent, Hub, LineItem, LineMode, LineState};
use mimvox_engine_client::path::FullPath;
use mimvox_engine_client::{EngineClient, EngineConfig, EngineMsg, lock_data_dir};
use reqwest::{Method, StatusCode};
use serde_json::{Value, json};
use tokio::sync::broadcast::Receiver;
use tokio_util::sync::CancellationToken;

const WAIT: Duration = Duration::from_secs(20);

fn python() -> PathBuf {
    std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default())
        .flat_map(|d| ["python3", "python", "python.exe"].map(|n| d.join(n)))
        .filter(|p| p.is_file())
        // Started by the name the tests write: on Windows PATH can list a Store alias that does not start.
        .find(|p| {
            let p = p.display().to_string().replace('\\', "/");
            std::process::Command::new(p).arg("--version").output().is_ok_and(|o| o.status.success())
        })
        .expect("python3 on PATH")
}

fn config(dir: &Path) -> EngineConfig {
    let data = dir.join("data");
    std::fs::create_dir_all(&data).unwrap();
    let python = python().display().to_string().replace('\\', "/");
    std::fs::write(dir.join("runtime.toml"), format!("[python]\nengine = \"{python}\"\n")).unwrap();
    let full = |p: PathBuf| FullPath::full(p).unwrap();
    EngineConfig {
        runtime_toml: full(dir.join("runtime.toml")),
        engine_src: full(Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fake_engine_src")),
        data_dir: full(data),
    }
}

async fn soon<T>(what: &str, future: impl Future<Output = T>) -> T {
    tokio::time::timeout(WAIT, future).await.unwrap_or_else(|_| panic!("not in time: {what}"))
}

/// The hub served over HTTP and shared with an app that keeps the events it sees.
struct Rig {
    hub: Hub,
    addr: SocketAddr,
    cfg: EngineConfig,
    app_saw: Arc<Mutex<Vec<String>>>,
    changes: Arc<AtomicUsize>,
    stop: CancellationToken,
    // Last: the engine ends before its folder goes.
    dir: Arc<tempfile::TempDir>,
}

impl Rig {
    async fn new() -> Self {
        let rig = Self::program(Arc::new(tempfile::tempdir().unwrap())).await;
        rig.start_engine().await;
        rig
    }

    /// One that keeps its line, as mimvox-server does.
    async fn kept(dir: Arc<tempfile::TempDir>) -> Self {
        let rig = Self::program(dir).await;
        rig.start_engine().await;
        rig.hub.keep_line_in(&rig.cfg.data_dir);
        rig
    }

    async fn program(dir: Arc<tempfile::TempDir>) -> Self {
        let cfg = config(dir.path());
        let hub = Hub::new().0;
        let changes = Arc::new(AtomicUsize::new(0));
        let count = changes.clone();
        hub.on_line(move || {
            count.fetch_add(1, Ordering::SeqCst);
        });
        let api = ApiConfig { data_dir: cfg.data_dir.clone(), token: None, max_upload_bytes: 1 << 20 };
        let stop = CancellationToken::new();
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        tokio::spawn(axum::serve(listener, mimvox_api::router(hub.clone(), api, stop.clone())).into_future());
        Self { hub, addr, cfg, app_saw: Arc::default(), changes, stop, dir }
    }

    /// Lets go of the engine as the app and the server do, and waits for its end.
    async fn stop_engine(&self) {
        let mut events = self.hub.subscribe();
        let engine = self.hub.take_engine().unwrap();
        tokio::task::spawn_blocking(move || engine.shutdown()).await.unwrap();
        until(&mut events, "engine.exited", None).await;
    }

    async fn crash(&self) {
        let mut events = self.hub.subscribe();
        let _ = self.hub.call("test.crash", json!({})).await;
        until(&mut events, "engine.exited", None).await;
    }

    async fn next_program(self) -> Self {
        self.stop_engine().await;
        Self::kept(self.dir.clone()).await
    }

    fn file(&self) -> Value {
        let text = self.cfg.data_dir.join("api-queue.json").read_to_string().unwrap_or_default();
        serde_json::from_str(&text).unwrap_or_default()
    }

    /// The ids in the file, with "+" for the one that runs.
    fn saved(&self) -> Vec<String> {
        let id = |i: &Value| format!("{}{}", i["id"].as_str().unwrap(), if i["running"] == true { "+" } else { "" });
        self.file()["items"].as_array().into_iter().flatten().map(id).collect()
    }

    async fn until_saved(&self, ids: &[String]) {
        soon(&format!("{ids:?} in the file"), async {
            while self.file().is_null() || self.saved() != ids {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
    }

    fn ids(&self) -> Vec<String> {
        self.hub.line().into_iter().map(|i| i.id).collect()
    }

    async fn start_engine(&self) {
        let mut events = self.hub.subscribe();
        let saw = self.app_saw.clone();
        let sink = self.hub.tee_sink(move |_, msg| {
            if let EngineMsg::Event(ev) = msg {
                saw.lock().unwrap().push(format!("{} {}", ev.event, ev.job.unwrap_or_default()));
            }
        });
        // A program that another test starts holds a copy of the last engine's lock until it runs.
        let client = soon("the data folder", async {
            loop {
                match EngineClient::spawn(&self.cfg, sink.clone()) {
                    Ok(client) => return client,
                    Err(_) => tokio::time::sleep(Duration::from_millis(20)).await,
                }
            }
        });
        self.hub.attach(client.await);
        until(&mut events, "ready", None).await;
    }

    async fn stop_and_start(&self) {
        let mut events = self.hub.subscribe();
        self.hub.call("shutdown", json!({})).await.unwrap();
        until(&mut events, "engine.exited", None).await;
        self.start_engine().await;
    }

    async fn http(&self, method: Method, path: &str, body: Value) -> (StatusCode, Value) {
        let request = reqwest::Client::new().request(method, format!("http://{}{path}", self.addr)).json(&body);
        let answer = soon(path, request.send()).await.unwrap();
        (answer.status(), answer.json().await.unwrap())
    }

    async fn rpc(&self, method: &str, params: Value) -> (StatusCode, Value) {
        self.http(Method::POST, "/rpc", json!({ "method": method, "params": params })).await
    }

    async fn queue(&self, method: &str, params: Value) -> (StatusCode, Value) {
        self.http(Method::POST, "/rpc", json!({ "method": method, "params": params, "queue": true })).await
    }

    /// Sends a speech that has to wait and returns its id.
    async fn waits(&self, text: &str) -> String {
        let (status, said) = self.queue("tts.generate", json!({ "text": text, "voice_id": "v1" })).await;
        assert_eq!((status, &said["queued"]), (StatusCode::OK, &json!(true)), "{said}");
        said["job"].as_str().unwrap().to_owned()
    }

    async fn runs(&self, text: &str) -> String {
        let (status, said) = self.queue("tts.generate", json!({ "text": text })).await;
        assert_eq!((status, &said["queued"]), (StatusCode::OK, &Value::Null), "{said}");
        said["job"].as_str().unwrap().to_owned()
    }

    async fn tell(&self, method: &str, params: Value) -> Value {
        soon(method, self.hub.call(method, params)).await.unwrap()
    }

    async fn end(&self) {
        self.tell("test.end", json!({})).await;
    }

    /// How often the engine was asked for a method.
    async fn asked(&self, method: &str) -> Vec<Value> {
        let asked = self.tell("test.asked", json!({})).await;
        let asked = asked["asked"].as_array().unwrap().iter().filter(|a| a["method"] == method);
        asked.map(|a| a["params"].clone()).collect()
    }

    async fn until_asked(&self, times: usize) {
        soon("the start", async {
            while self.asked("tts.generate").await.len() < times {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
    }

    async fn until_designs(&self, times: usize) {
        soon("the design", async {
            while self.asked("voices.design").await.len() < times {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
    }

    async fn until_line(&self, what: &str, is: impl Fn(&[LineItem]) -> bool) {
        soon(what, async {
            while !is(&self.hub.line()) {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
    }

    fn states(&self) -> Vec<(String, LineState)> {
        self.hub.line().into_iter().map(|i| (i.id, i.state)).collect()
    }
}

impl Drop for Rig {
    fn drop(&mut self) {
        self.stop.cancel();
        drop(self.hub.take_engine());
    }
}

/// The events up to `event` of `job`, itself included.
async fn until(events: &mut Receiver<Arc<EngineEvent>>, event: &str, job: Option<&str>) -> Vec<Arc<EngineEvent>> {
    let mut seen = Vec::new();
    soon(event, async {
        loop {
            let ev = events.recv().await.unwrap();
            let hit = ev.event == event && ev.job.as_deref() == job;
            seen.push(ev);
            if hit {
                return;
            }
        }
    })
    .await;
    seen
}

fn names(events: &[Arc<EngineEvent>], job: &str) -> Vec<String> {
    events.iter().filter(|e| e.job.as_deref() == Some(job)).map(|e| e.event.clone()).collect()
}

async fn a_while() {
    tokio::time::sleep(Duration::from_millis(300)).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_waits_its_turn_and_keeps_its_id() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let (_, said) = rig.queue("tts.generate", json!({ "text": "One." })).await;
    assert_eq!(said, json!({ "job": "job-1", "id": "book-1" }), "the engine's answer as it is");
    assert_eq!(rig.rpc("tts.generate", json!({})).await.0, StatusCode::CONFLICT, "without queue as before");

    let (_, second) = rig.queue("tts.generate", json!({ "text": " Two\nwords ", "voice_id": "v1" })).await;
    let id = second["job"].as_str().unwrap().to_owned();
    assert_eq!(second, json!({ "job": id, "queued": true, "ahead": 1 }));
    assert!(id.starts_with("queue-"));
    let (_, third) = rig.queue("book.start", json!({ "title": "Tale", "text": "x" })).await;
    let book = third["job"].as_str().unwrap().to_owned();
    assert_eq!((&third["ahead"], book != id), (&json!(2), true));

    let (_, line) = rig.http(Method::GET, "/queue", Value::Null).await;
    assert_eq!(line["paused"], false);
    let shown = |i: usize| {
        let item = &line["items"][i];
        assert!(item["added"].as_f64().unwrap() > 1.7e9);
        json!([item["job"], item["method"], item["state"], item["title"]])
    };
    assert_eq!(shown(0), json!(["job-1", "tts.generate", "running", "One."]));
    assert_eq!(shown(1), json!([id, "tts.generate", "waiting", "Two words"]));
    assert_eq!(shown(2), json!([book, "book.start", "waiting", "Tale"]));
    assert_eq!(rig.hub.line()[1].voice_id.as_deref(), Some("v1"));
    assert_eq!(rig.hub.line_waits_since(), Some(rig.hub.line()[1].added));

    rig.end().await;
    rig.until_line("the second", |l| l.first().is_some_and(|i| i.id == id && i.state == LineState::Running)).await;
    rig.end().await;
    let seen = until(&mut events, "tts.done", Some(&id)).await;
    assert_eq!(names(&seen, "job-1"), ["tts.done"]);
    assert_eq!(names(&seen, &id), ["queue.waiting", "queue.started", "tts.done"]);
    assert!(names(&seen, "job-2").is_empty(), "the engine's id went out");
    let data = |name: &str| &seen.iter().find(|e| e.event == name).unwrap().data;
    assert_eq!((data("queue.waiting"), data("queue.started")), (&json!({ "ahead": 1 }), &json!({ "id": "book-1" })));
    let app_saw = rig.app_saw.lock().unwrap().clone();
    assert!(app_saw.iter().any(|e| e == "tts.done job-2") && !app_saw.iter().any(|e| e.contains("queue-")));

    until(&mut events, "queue.started", Some(&book)).await;
    assert_eq!((rig.hub.line_waits_since(), rig.hub.working()), (None, true));
    rig.end().await;
    until(&mut events, "book.done", Some(&book)).await;
    assert!(rig.hub.line().is_empty() && !rig.hub.working());
    assert!(rig.changes.load(Ordering::SeqCst) >= 6);
}

#[tokio::test(flavor = "multi_thread")]
async fn only_methods_that_start_a_job_wait() {
    let rig = Rig::new().await;
    rig.runs("One.").await;
    for method in ["voices.list", "train.pause"] {
        let (status, said) = rig.queue(method, json!({})).await;
        assert_eq!((status, &said["queued"]), (StatusCode::OK, &Value::Null), "{method}");
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn no_method_on_the_parts_of_a_result_reaches_the_engine() {
    let rig = Rig::new().await;
    for method in ["parts.open", "parts.make", "parts.note", "parts.delete_take", "parts.play", "parts.save"] {
        let params = json!({ "path": "/o/a.wav", "sha256": "a1" });
        for (status, said) in [rig.rpc(method, params.clone()).await, rig.queue(method, params).await] {
            assert_eq!((status, &said["code"]), (StatusCode::NOT_FOUND, &json!("not_found")), "{method}: {said}");
        }
        assert_eq!(rig.asked(method).await, Vec::<Value>::new(), "{method}");
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn a_refusal_that_time_solves_is_waited_out_and_no_other() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let refusals = ["generation", "book", "cast", "design", "receiver", "training", "video", "watermark", "media"]
        .map(|reason| ("busy", Some(reason)))
        .into_iter()
        .chain([("not_ready", Some("loading")), ("not_ready", Some("paused"))]);
    for (code, reason) in refusals {
        rig.tell("test.refuse", json!({ "code": code, "message": "No.", "reason": reason })).await;
        let (_, said) = rig.queue("tts.generate", json!({ "text": "One." })).await;
        assert_eq!((&said["queued"], &said["ahead"]), (&json!(true), &json!(0)), "{code} {reason:?}: {said}");
        assert!(rig.hub.leave_line(said["job"].as_str().unwrap()));
    }
    for (code, reason, status) in [
        ("busy", None, StatusCode::CONFLICT),
        ("not_ready", None, StatusCode::SERVICE_UNAVAILABLE),
        ("no_memory", None, StatusCode::SERVICE_UNAVAILABLE),
        ("bad_request", Some("personal_voice"), StatusCode::BAD_REQUEST),
    ] {
        let refusal = json!({ "code": code, "message": "No.", "reason": reason, "detail": "why" });
        rig.tell("test.refuse", refusal.clone()).await;
        let (got, said) = rig.queue("tts.generate", json!({ "text": "One." })).await;
        assert_eq!((got, &said["code"], &said["detail"]), (status, &json!(code), &json!("why")));
        assert!(rig.hub.line().is_empty());
    }

    rig.tell("test.refuse", json!({})).await;
    rig.runs("One.").await;
    let (bad, next) = (rig.waits("bad").await, rig.waits("Next.").await);
    rig.end().await;
    let seen = until(&mut events, "queue.started", Some(&next)).await;
    let error = seen.iter().find(|e| e.job.as_ref() == Some(&bad) && e.event == "queue.error").unwrap();
    assert_eq!(error.data, json!({ "code": "bad_request", "message": "Bad.", "detail": "the text" }));
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_is_canceled_by_its_id_in_every_state() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (a, b, c) = (rig.waits("a").await, rig.waits("b").await, rig.waits("c").await);
    let (_, book) = rig.queue("book.start", json!({ "title": "Tale" })).await;
    let book = book["job"].as_str().unwrap().to_owned();

    assert_eq!(rig.rpc("tts.cancel", json!({ "job": a })).await, (StatusCode::OK, json!({ "cancelled": true })));
    assert_eq!(rig.http(Method::DELETE, &format!("/queue/{b}"), Value::Null).await.0, StatusCode::OK);
    for id in [&a, &b] {
        let seen = until(&mut events, "queue.error", Some(id)).await;
        assert_eq!(seen.last().unwrap().data["code"], "cancelled");
        let (status, said) = rig.http(Method::DELETE, &format!("/queue/{id}"), Value::Null).await;
        assert_eq!((status, &said["code"]), (StatusCode::NOT_FOUND, &json!("not_found")));
    }
    assert!(rig.asked("tts.cancel").await.is_empty(), "the engine knows nothing of a waiting job");

    rig.end().await;
    until(&mut events, "queue.started", Some(&c)).await;
    assert_eq!(rig.rpc("tts.cancel", json!({ "job": c })).await.0, StatusCode::OK);
    until(&mut events, "tts.error", Some(&c)).await;
    assert_eq!(rig.asked("tts.cancel").await, [json!({ "job": "job-2" })]);

    until(&mut events, "queue.started", Some(&book)).await;
    assert_eq!(rig.rpc("train.pause", json!({ "job": book })).await.0, StatusCode::OK);
    assert_eq!(rig.asked("train.pause").await, [json!({ "job": "job-3" })]);
    assert_eq!(rig.http(Method::DELETE, &format!("/queue/{book}"), Value::Null).await.0, StatusCode::OK);
    until(&mut events, "book.error", Some(&book)).await;
    assert_eq!(rig.asked("book.cancel").await, [json!({ "id": "book-1" })]);
    assert!(rig.hub.line().is_empty());

    let direct = rig.runs("Two.").await;
    assert!(rig.hub.leave_line(&direct));
    until(&mut events, "tts.error", Some(&direct)).await;
    assert!(!rig.hub.leave_line(&direct));
}

#[tokio::test(flavor = "multi_thread")]
async fn a_cancel_that_meets_the_start_is_kept() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    for (then, end) in [("ok", "tts.error"), ("bad", "queue.error")] {
        rig.runs("One.").await;
        let id = rig.waits("hang").await;
        rig.end().await;
        rig.until_asked(2).await;
        assert_eq!(rig.states(), [(id.clone(), LineState::Waiting)]);
        assert!(rig.hub.line_waits_since().is_some() && rig.hub.working());
        assert_eq!(rig.rpc("tts.cancel", json!({ "job": id })).await.1, json!({ "cancelled": true }));
        rig.tell("test.answer", json!({ "text": then })).await;
        let seen = until(&mut events, end, Some(&id)).await;
        assert_eq!(seen.last().unwrap().data["code"], "cancelled");
        assert!(rig.hub.line().is_empty());
        rig.stop_and_start().await;
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn events_that_come_before_the_answer_wait_for_the_id() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (short, early) = (rig.waits("short").await, rig.waits("early").await);
    rig.end().await;
    let seen = until(&mut events, "tts.chunk", Some(&early)).await;
    assert_eq!(names(&seen, &short), ["queue.waiting", "queue.started", "tts.chunk", "tts.done"]);
    assert_eq!(names(&seen, &early), ["queue.waiting", "queue.started", "tts.chunk"]);
    assert_eq!(names(&seen, "job-1"), ["tts.done"]);
    assert!(seen.iter().all(|e| !["job-2", "job-3"].contains(&e.job.as_deref().unwrap_or_default())));
    assert_eq!(rig.states(), [(early, LineState::Running)]);
    rig.end().await;
    rig.until_line("the end", <[_]>::is_empty).await;

    let direct = rig.runs("short").await;
    let seen = until(&mut events, "tts.done", Some(&direct)).await;
    assert_eq!(names(&seen, &direct), ["tts.chunk", "tts.done"], "a job that did not wait keeps the engine's id");
    assert!(rig.hub.line().is_empty() && !rig.hub.working());
}

#[tokio::test(flavor = "multi_thread")]
async fn events_of_other_jobs_go_out_while_one_starts() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let id = rig.waits("hang").await;
    rig.tell("test.event", json!({ "name": "watermark.progress", "job": "job-90" })).await;
    rig.end().await;
    rig.until_asked(2).await;
    rig.tell("test.event", json!({ "name": "watermark.done", "job": "job-90" })).await;
    until(&mut events, "watermark.done", Some("job-90")).await;
    rig.tell("test.event", json!({ "name": "watermark.progress", "job": "job-91" })).await;
    rig.tell("test.answer", json!({})).await;
    let seen = until(&mut events, "watermark.progress", Some("job-91")).await;
    assert_eq!(names(&seen, &id), ["queue.started"]);
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_others_follow_keeps_its_own_id_too() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.hub.set_other_queue(None, true);
    let id = rig.waits("again").await;
    let (_, plain) = rig.rpc("tts.generate", json!({ "text": "One." })).await;
    rig.hub.set_other_queue(None, false);
    until(&mut events, "queue.started", Some(&id)).await;
    rig.end().await;
    until(&mut events, "tts.done", Some(&id)).await;
    until(&mut events, "tts.done", plain["job"].as_str()).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_with_nothing_to_make_ends_at_its_turn() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let (_, said) = rig.queue("tts.generate", json!({ "text": "nothing" })).await;
    assert_eq!(said, json!({ "job": null, "key": "cast1" }));
    assert!(rig.hub.line().is_empty());
    rig.runs("One.").await;
    let (id, next) = (rig.waits("nothing").await, rig.waits("Next.").await);
    rig.end().await;
    let seen = until(&mut events, "queue.started", Some(&next)).await;
    assert_eq!(names(&seen, &id), ["queue.waiting", "queue.done"]);
    assert_eq!(seen.iter().find(|e| e.event == "queue.done").unwrap().data, json!({ "key": "cast1" }));
}

#[tokio::test(flavor = "multi_thread")]
async fn a_new_engine_goes_on_with_what_waits() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let mut events = rig.hub.subscribe();
    let first = rig.runs("One.").await;
    let (a, b) = (rig.waits("a").await, rig.waits("b").await);
    rig.end().await;
    until(&mut events, "queue.started", Some(&a)).await;
    rig.tell("shutdown", json!({})).await;
    let seen = until(&mut events, "queue.waiting", Some(&a)).await;
    assert_eq!((names(&seen, &a), names(&seen, &first)), (vec!["queue.waiting".to_owned()], vec![]));
    assert!(seen.iter().any(|e| e.event == "engine.exited"), "the end of the engine comes first");
    assert_eq!(rig.states(), [(a.clone(), LineState::Waiting), (b.clone(), LineState::Waiting)]);
    let c = rig.waits("c").await;

    rig.start_engine().await;
    for id in [&a, &b, &c] {
        until(&mut events, "queue.started", Some(id)).await;
        rig.end().await;
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_whose_engine_ends_is_started_three_times() {
    let rig = Rig::new().await;
    let (status, said) = rig.queue("tts.generate", json!({ "text": "die" })).await;
    assert_eq!((status, &said["code"]), (StatusCode::INTERNAL_SERVER_ERROR, &json!("internal")));
    soon("the end", async { while rig.hub.take_engine().is_some() {} }).await;
    let (status, said) = rig.queue("tts.generate", json!({ "text": "One." })).await;
    assert_eq!((status, &said["code"]), (StatusCode::SERVICE_UNAVAILABLE, &json!("not_ready")), "no engine");
    rig.cfg.data_dir.join("died").remove_file().unwrap();
    rig.start_engine().await;

    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (once, always, next) = (rig.waits("die once").await, rig.waits("die").await, rig.waits("Next.").await);
    rig.end().await;
    until(&mut events, "engine.exited", None).await;
    rig.start_engine().await;
    until(&mut events, "queue.started", Some(&once)).await;

    rig.end().await;
    for _ in 0..2 {
        until(&mut events, "engine.exited", None).await;
        a_while().await;
        assert_eq!(rig.ids(), [always.clone(), next.clone()]);
        rig.start_engine().await;
    }
    let seen = until(&mut events, "queue.error", Some(&always)).await;
    assert_eq!(names(&seen, &always), ["queue.error"]);

    for start in 1..=3 {
        rig.start_engine().await;
        until(&mut events, "queue.started", Some(&next)).await;
        assert_eq!(rig.asked("tts.generate").await.len(), 1);
        rig.crash().await;
        let seen = until(&mut events, if start < 3 { "queue.waiting" } else { "queue.error" }, Some(&next)).await;
        assert_eq!(names(&seen, &next).len(), 1, "{start}");
    }
    assert!(rig.hub.line().is_empty());
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_that_did_not_wait_gets_an_id_that_outlives_its_engine() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    assert_eq!(rig.runs("One.").await, "job-1");
    let added = rig.hub.line()[0].added;
    rig.crash().await;
    rig.until_line("it waits again", |l| l[0].state == LineState::Waiting).await;
    let id = rig.ids()[0].clone();
    assert_eq!((id.starts_with("queue-"), rig.hub.line()[0].added), (true, added));
    let seen = until(&mut events, "queue.waiting", Some(&id)).await;
    assert_eq!(seen.last().unwrap().data, json!({ "ahead": 0, "was": "job-1" }));
    assert_eq!(rig.http(Method::GET, "/queue", Value::Null).await.1["items"][0]["was"], "job-1");
    rig.start_engine().await;
    until(&mut events, "queue.started", Some(&id)).await;
    assert_eq!(rig.asked("tts.generate").await, [json!({ "text": "One." })]);
}

#[tokio::test(flavor = "multi_thread")]
async fn a_book_and_a_training_that_began_are_not_sent_again() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (_, book) = rig.queue("book.start", json!({ "title": "Tale" })).await;
    let (_, voice) = rig.queue("train.start", json!({ "voice_id": "v1" })).await;
    let (book, voice) = (book["job"].as_str().unwrap().to_owned(), voice["job"].as_str().unwrap().to_owned());
    rig.end().await;
    for (id, others) in [(&book, vec![voice.clone()]), (&voice, vec![])] {
        until(&mut events, "queue.started", Some(id)).await;
        rig.until_saved(&[vec![format!("{id}+")], others.clone()].concat()).await;
        rig.stop_engine().await;
        let seen = until(&mut events, "queue.error", Some(id)).await;
        assert_eq!(names(&seen, id), ["queue.error"], "not canceled: it is paused");
        assert_eq!(rig.ids(), others);
        rig.start_engine().await;
    }
    a_while().await;
    assert!(rig.asked("train.start").await.is_empty() && rig.asked("book.start").await.is_empty());
    rig.until_saved(&[]).await;

    let (_, book) = rig.queue("book.start", json!({ "title": "Tale" })).await;
    assert_eq!(book["job"], "job-1");
    let next = rig.next_program().await;
    a_while().await;
    assert!(next.hub.line().is_empty() && next.asked("book.start").await.is_empty());

    // It may have begun: the engine ended before it answered. A book has a `ref`, so it is sent again.
    for (method, again) in [("train.start", false), ("book.start", true)] {
        let mut events = next.hub.subscribe();
        next.runs("One.").await;
        let (_, lost) = next.queue(method, json!({ "text": "die once" })).await;
        next.end().await;
        until(&mut events, "engine.exited", None).await;
        next.start_engine().await;
        if again {
            until(&mut events, "queue.started", lost["job"].as_str()).await;
            let first = next.asked(method).await[0]["ref"].clone();
            assert!(first.is_string());
        } else {
            until(&mut events, "queue.error", lost["job"].as_str()).await;
            assert!(next.asked(method).await.is_empty());
        }
        std::fs::remove_file(next.cfg.data_dir.join("died")).unwrap();
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn the_line_outlives_the_program() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    rig.runs("One.").await;
    let a = rig.waits("a").await;
    let speech = json!({ "model": "tts-1", "input": "Spoken.", "voice": "v1", "response_format": "wav" });
    let url = format!("http://{}/v1/audio/speech", rig.addr);
    let speech = tokio::spawn(reqwest::Client::new().post(url).json(&speech).send());
    rig.until_line("the speech", |l| l.len() == 3).await;
    let b = rig.waits("b").await;
    let before = rig.hub.line();
    rig.until_saved(&["queue-1+".into(), a.clone(), b.clone()]).await;
    assert!(!rig.file().to_string().contains("Spoken."));

    let rig = rig.next_program().await;
    speech.abort();
    let mut events = rig.hub.subscribe();
    rig.until_line("the first", |l| l[0].state == LineState::Running).await;
    let after = rig.hub.line();
    assert_eq!(rig.ids(), ["queue-1".to_owned(), a.clone(), b.clone()]);
    assert_eq!(after.iter().map(|i| i.was.as_deref()).collect::<Vec<_>>(), [Some("job-1"), None, None]);
    for (after, before) in after.iter().zip([&before[0], &before[1], &before[3]]) {
        assert!((after.added - before.added).abs() < 0.001);
        assert_eq!((&after.title, &after.voice_id), (&before.title, &before.voice_id));
    }
    assert_eq!(rig.asked("tts.generate").await, [json!({ "text": "One." })], "it starts from the beginning");
    let c = rig.waits("c").await;
    let number = |id: &str| id["queue-".len()..].parse::<u64>().unwrap();
    assert!(number(&c) > number(&b));
    assert!(rig.hub.leave_line(&a));
    rig.end().await;
    until(&mut events, "queue.started", Some(&b)).await;

    let rig = rig.next_program().await;
    assert_eq!(rig.ids(), [b.clone(), c.clone()]);
    for id in [b, c.clone()] {
        rig.until_line("the turn", |l| l[0].id == id && l[0].state == LineState::Running).await;
        rig.end().await;
    }
    rig.until_saved(&[]).await;
    let rig = rig.next_program().await;
    rig.runs("One.").await;
    assert_eq!(number(&rig.waits("d").await), number(&c) + 2, "an id is used once in a folder");
}

#[tokio::test(flavor = "multi_thread")]
async fn a_canceled_job_does_not_come_back() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    rig.runs("One.").await;
    let a = rig.waits("deaf").await;
    rig.end().await;
    rig.until_saved(&[format!("{a}+")]).await;
    assert_eq!(rig.rpc("tts.cancel", json!({ "job": a })).await.0, StatusCode::OK);
    rig.until_saved(&[]).await;
    let mut events = rig.hub.subscribe();
    rig.crash().await;
    assert_eq!(until(&mut events, "queue.error", Some(&a)).await.last().unwrap().data["code"], "cancelled");
    assert!(rig.hub.line().is_empty());
}

#[tokio::test(flavor = "multi_thread")]
async fn a_design_holds_its_turn_until_its_answer() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let mut events = rig.hub.subscribe();
    let design = async |text: &str| {
        let (_, said) = rig.queue("voices.design", json!({ "text": text })).await;
        assert_eq!(said["queued"], true, "{said}");
        said["job"].as_str().unwrap().to_owned()
    };
    rig.runs("One.").await;
    let (a, b, c, last) = (design("a").await, design("b").await, design("c").await, rig.waits("last").await);
    rig.end().await;
    rig.until_saved(&[format!("{a}+"), b.clone(), c.clone(), last.clone()]).await;
    assert_eq!(rig.states()[0], (a.clone(), LineState::Running));
    rig.until_designs(1).await;
    rig.end().await;
    let seen = until(&mut events, "queue.done", Some(&a)).await;
    assert_eq!(seen.last().unwrap().data["take"], "t1");

    rig.until_line("b", |l| l[0].id == b && l[0].state == LineState::Running).await;
    let (status, said) = rig.rpc("voices.design_cancel", json!({ "job": b })).await;
    assert_eq!((status, said), (StatusCode::OK, json!({ "cancelled": true })));
    let seen = until(&mut events, "queue.error", Some(&b)).await;
    assert_eq!(seen.last().unwrap().data["code"], "cancelled");

    rig.until_saved(&[format!("{c}+"), last.clone()]).await;
    rig.stop_engine().await;
    rig.until_line("c waits again", |l| l[0].id == c && l[0].state == LineState::Waiting).await;
    let next = Rig::kept(rig.dir.clone()).await;
    let mut events = next.hub.subscribe();
    next.until_line("c", |l| l[0].id == c && l[0].state == LineState::Running).await;
    next.until_designs(1).await;
    next.end().await;
    until(&mut events, "queue.done", Some(&c)).await;
    until(&mut events, "queue.started", Some(&last)).await;
    next.end().await;
    next.until_line("the end", <[LineItem]>::is_empty).await;

    let answer = tokio::spawn({
        let (hub, params) = (next.hub.clone(), json!({ "text": "d" }));
        let url = format!("http://{}/rpc", next.addr);
        let body = json!({ "method": "voices.design", "params": params, "queue": true });
        async move { (hub, reqwest::Client::new().post(url).json(&body).send().await.unwrap().json::<Value>().await) }
    });
    next.until_designs(2).await;
    next.end().await;
    assert_eq!(answer.await.unwrap().1.unwrap()["take"], "t1", "nothing waited: the answer as it is");
}

#[tokio::test(flavor = "multi_thread")]
async fn a_design_sent_to_a_free_engine_is_in_the_queue() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let design = |rig: &Rig| {
        let body = json!({ "method": "voices.design", "params": { "text": "a" }, "queue": true });
        let call = reqwest::Client::new().post(format!("http://{}/rpc", rig.addr)).json(&body).send();
        tokio::spawn(async move { call.await.unwrap().json::<Value>().await.unwrap() })
    };
    let caller = design(&rig);
    rig.until_line("the design", |l| l.len() == 1 && l[0].state == LineState::Running).await;
    let (_, line) = rig.http(Method::GET, "/queue", Value::Null).await;
    assert_eq!((&line["items"][0]["job"], &line["items"][0]["state"]), (&json!("queue-1"), &json!("running")));
    rig.until_saved(&["queue-1+".into()]).await;
    rig.until_designs(1).await;
    assert_eq!(rig.http(Method::DELETE, "/queue/queue-1", Value::Null).await.0, StatusCode::OK);
    assert_eq!(soon("the caller", caller).await.unwrap()["code"], "cancelled");
    rig.until_saved(&[]).await;

    rig.tell("test.refuse", json!({ "code": "busy", "message": "No.", "reason": "book" })).await;
    let said = soon("the caller", design(&rig)).await.unwrap();
    assert_eq!(said, json!({ "job": "queue-2", "queued": true, "ahead": 0 }));
    assert!(rig.hub.leave_line("queue-2"));
    rig.tell("test.refuse", json!({})).await;

    let caller = design(&rig);
    rig.until_designs(3).await;
    let rig = rig.next_program().await;
    assert_eq!(soon("the caller", caller).await.unwrap()["job"], "queue-3");
    rig.until_line("the design", |l| l.len() == 1 && l[0].id == "queue-3" && l[0].state == LineState::Running).await;
    let mut events = rig.hub.subscribe();
    rig.until_designs(1).await;
    rig.end().await;
    until(&mut events, "queue.done", Some("queue-3")).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn only_a_crash_counts_as_a_start() {
    let mut rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    rig.runs("One.").await;
    for close in 1..=4 {
        rig.until_line("it runs", |l| l.len() == 1 && l[0].state == LineState::Running).await;
        rig.until_saved(&["queue-1+".into()]).await;
        rig = rig.next_program().await;
        assert_eq!(rig.ids(), ["queue-1"], "{close}");
    }
    for _ in 0..3 {
        rig.until_line("it starts again", |l| l[0].state == LineState::Running).await;
        rig.stop_and_start().await;
    }
    for kill in 1..=3 {
        rig.until_line("it runs", |l| l[0].state == LineState::Running).await;
        soon("the start in the file", async {
            while rig.file()["items"][0]["running"] != true || rig.file()["items"][0]["starts"] != kill {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
        // A program that is killed writes nothing more.
        let left = rig.file().to_string();
        rig.stop_engine().await;
        rig.cfg.data_dir.join("api-queue.json").write(left).unwrap();
        rig = Rig::kept(rig.dir.clone()).await;
        assert_eq!(rig.ids().len(), usize::from(kill < 3), "{kill}");
    }
    for told in [true, false] {
        let mut heard = reqwest::get(format!("http://{}/events", rig.addr)).await.unwrap();
        rig.tell("test.event", json!({ "name": "test.last" })).await;
        let mut text = String::new();
        soon("the events", async {
            while !text.contains("test.last") {
                text += &String::from_utf8_lossy(&heard.chunk().await.unwrap().unwrap());
            }
        })
        .await;
        assert_eq!(text.contains("queue.error") && text.contains("queue-1"), told, "{text}");
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn a_file_that_cannot_be_read_is_set_aside() {
    let dir = Arc::new(tempfile::tempdir().unwrap());
    let rig = Rig::kept(dir.clone()).await;
    rig.runs("One.").await;
    let a = rig.waits("a").await;
    rig.stop_engine().await;
    let path = rig.cfg.data_dir.join("api-queue.json");
    let good = path.read_to_string().unwrap();
    drop(rig);
    for bad in ["{".to_owned(), good.replace(r#""version":1"#, r#""version":2"#)] {
        path.write(&bad).unwrap();
        let rig = Rig::kept(dir.clone()).await;
        assert!(rig.hub.line().is_empty());
        rig.runs("New.").await;
        rig.until_saved(&["queue-1+".into()]).await;
        assert_eq!(rig.cfg.data_dir.join("api-queue.unreadable.json").read_to_string().unwrap(), bad);
        rig.stop_engine().await;
    }

    let later = r#"{ "id":"queue-40", "method":"song.make", "added":1.50, "song":[1] }"#;
    path.write(good.replace(r#""items":["#, &format!(r#""items":[{later},{{"id":7}},"#))).unwrap();
    let rig = Rig::kept(dir).await;
    assert_eq!(rig.ids(), ["queue-1".to_owned(), a]);
    assert_eq!(rig.waits("b").await, "queue-41");
    rig.until_line("the file", |_| rig.file()["items"].as_array().is_some_and(|i| i.len() == 5)).await;
    let text = path.read_to_string().unwrap();
    assert!(text.contains(later) && text.contains(r#"{"id":7}"#), "{text}");
}

#[tokio::test(flavor = "multi_thread")]
async fn two_programs_take_turns_with_one_folder() {
    let dir = Arc::new(tempfile::tempdir().unwrap());
    let app = Rig::kept(dir.clone()).await;
    let mut events = app.hub.subscribe();
    app.runs("One.").await;
    let (a, b, c) = (app.waits("a").await, app.waits("b").await, app.waits("c").await);
    app.stop_engine().await;
    app.until_line("all wait", |l| l.iter().all(|i| i.state == LineState::Waiting)).await;

    let server = Rig::kept(dir).await;
    assert_eq!(server.ids(), ["queue-1".to_owned(), a.clone(), b.clone(), c.clone()]);
    server.until_line("the first", |l| l[0].state == LineState::Running).await;
    // Neither may reach the file, which is the server's now.
    assert!(app.hub.leave_line(&c));
    let own = app.waits("own").await;
    server.end().await;
    server.until_line("a", |l| l[0].id == a && l[0].state == LineState::Running).await;
    assert!(server.hub.leave_line(&b));
    let theirs = server.waits("theirs").await;
    server.until_saved(&[format!("{a}+"), c.clone(), theirs.clone()]).await;
    assert_eq!(theirs, own, "both gave the same number");
    let theirs_added = server.hub.line()[2].added;
    server.stop_engine().await;

    app.start_engine().await;
    let line = app.hub.line();
    assert_eq!(line.iter().map(|i| i.title.as_str()).collect::<Vec<_>>(), ["a", "own", "theirs"]);
    assert_eq!((&line[0].id, &line[1].id), (&a, &own));
    assert!(line[2].id != own && (line[2].added - theirs_added).abs() < 0.001);
    app.until_saved(&[format!("{a}+"), own.clone(), line[2].id.clone()]).await;
    let seen = until(&mut events, "queue.started", Some(&a)).await;
    for gone in ["queue-1", &b] {
        assert_eq!(names(&seen, gone).last().unwrap(), "queue.error", "{gone}: the other program had it");
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn the_line_follows_the_data_folder() {
    let mut rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let old = rig.cfg.data_dir.clone();
    let inside = old.join("api/uploads/a b.mp3").to_string();
    let outside = rig.dir.path().join("data2.mp3").display().to_string();
    rig.runs("One.").await;
    let params = json!({ "path": inside, "images": [{ "path": outside }] });
    let (_, said) = rig.queue("redub.transcribe", params.clone()).await;
    let id = said["job"].as_str().unwrap().to_owned();
    rig.until_saved(&["queue-1+".into(), id.clone()]).await;
    let saved = &rig.file()["items"][1];
    assert_eq!((&saved["params"]["path"], &saved["inside"]), (&json!("api/uploads/a b.mp3"), &json!(["/path"])));
    assert_eq!(saved["params"]["images"], params["images"]);

    // The data moves, with the file.
    rig.stop_engine().await;
    let moved = rig.dir.path().join("moved");
    std::fs::create_dir_all(&moved).unwrap();
    std::fs::rename(old.join("api-queue.json").as_path(), moved.join("api-queue.json")).unwrap();
    rig.cfg.data_dir = FullPath::full(&moved).unwrap();
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    assert_eq!(rig.ids(), ["queue-1".to_owned(), id.clone()]);
    rig.until_line("the first", |l| l[0].state == LineState::Running).await;
    rig.end().await;
    rig.until_line("the file", |l| l[0].id == id && l[0].state == LineState::Running).await;
    let asked = rig.asked("redub.transcribe").await;
    assert_eq!(asked[0]["path"], rig.cfg.data_dir.join("api/uploads/a b.mp3").to_string());
    assert_eq!(asked[0]["images"], params["images"]);
    assert!(!old.join("api-queue.json").exists());

    // A folder without a queue: the line comes along.
    let mut events = rig.hub.subscribe();
    let upload = asked[0]["path"].clone();
    rig.stop_engine().await;
    let new = rig.waits("new").await;
    rig.until_saved(&[id.clone(), new.clone()]).await;
    let left = rig.saved();
    let other = rig.dir.path().join("other");
    std::fs::create_dir_all(&other).unwrap();
    rig.cfg.data_dir = FullPath::full(&other).unwrap();
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    rig.until_saved(&[format!("{id}+"), new.clone()]).await;
    assert_eq!(rig.asked("redub.transcribe").await[0]["path"], upload, "the file is where it was");
    rig.end().await;
    rig.until_saved(&[format!("{new}+")]).await;

    // Back in the one before, what was made meanwhile is not made again.
    rig.stop_engine().await;
    rig.cfg.data_dir = FullPath::full(&moved).unwrap();
    assert_eq!(rig.saved(), left);
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    assert_eq!(rig.ids(), std::slice::from_ref(&new));

    // A folder with a queue of its own: that one goes on.
    rig.stop_engine().await;
    let own = rig.dir.path().join("own");
    std::fs::create_dir_all(&own).unwrap();
    let item = json!({ "id": "queue-1", "method": "tts.generate", "params": { "text": "x" }, "added": 5.0,
        "running": false, "starts": 0 });
    let file = json!({ "version": 1, "next_id": 2, "items": [item] });
    std::fs::write(own.join("api-queue.json"), file.to_string()).unwrap();
    rig.cfg.data_dir = FullPath::full(&own).unwrap();
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    assert_eq!(rig.ids(), ["queue-1"]);
    until(&mut events, "queue.error", Some(&new)).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_book_whose_start_was_not_answered_is_made_once() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let start = json!({ "text": "hang", "title": "Tale" });
    rig.runs("One.").await;
    let (_, book) = rig.queue("book.start", start.clone()).await;
    let named = json!({ "text": "hang", "ref": "mine" });
    let (_, second) = rig.queue("book.start", named).await;
    let (book, second) = (book["job"].as_str().unwrap().to_owned(), second["job"].as_str().unwrap().to_owned());
    rig.end().await;
    let until_starts = async |rig: &Rig, times: usize| {
        soon("the book", async {
            while rig.asked("book.start").await.len() < times {
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await;
    };
    until_starts(&rig, 1).await;
    let first = rig.asked("book.start").await[0]["ref"].clone();
    assert!(first.as_str().is_some_and(|name| name.starts_with("api-queue-2-")), "{first}");

    let rig = rig.next_program().await;
    until_starts(&rig, 1).await;
    assert_eq!(rig.ids(), [book, second]);
    assert_eq!(rig.asked("book.start").await[0]["ref"], first);
    rig.tell("test.answer", json!({})).await;
    rig.until_line("the book", |l| l[0].state == LineState::Running).await;
    let books = || rig.cfg.data_dir.join("books.json").read_to_string().unwrap();
    assert_eq!(serde_json::from_str::<Value>(&books()).unwrap(), json!([first]));
    rig.end().await;
    until_starts(&rig, 2).await;
    assert_eq!(rig.asked("book.start").await[1]["ref"], "mine");
}

#[tokio::test(flavor = "multi_thread")]
async fn changes_while_no_engine_runs_are_saved() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    // A program that another test starts can hold a copy of the lock for a moment.
    let until_written = async |ids: &[String]| {
        soon("the folder", async {
            while rig.saved() != ids {
                rig.hub.save_line_now();
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        })
        .await;
    };
    rig.runs("One.").await;
    let (a, b) = (rig.waits("a").await, rig.waits("b").await);
    rig.crash().await;
    soon("the crash", async { while rig.hub.take_engine().is_some() {} }).await;
    assert!(rig.hub.leave_line(&a));
    let c = rig.waits("c").await;
    let left = ["queue-1".to_owned(), b.clone(), c.clone()];
    until_written(&left).await;

    let held = soon("the lock", async {
        loop {
            match lock_data_dir(&rig.cfg.data_dir) {
                Ok(held) => return held,
                Err(_) => tokio::time::sleep(Duration::from_millis(20)).await,
            }
        }
    })
    .await;
    assert!(rig.hub.leave_line(&b));
    rig.hub.save_line_now();
    assert_eq!(rig.saved(), left, "the file is of the program that holds the folder");
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(200));
        drop(held);
    });
    drop(EngineClient::spawn(&rig.cfg, Arc::new(|_, _| {})).expect("a lock held for a moment"));
    until_written(&["queue-1".to_owned(), c.clone()]).await;

    let next = Rig::kept(rig.dir.clone()).await;
    assert_eq!(next.ids(), ["queue-1".to_owned(), c]);
}

#[tokio::test(flavor = "multi_thread")]
async fn a_failed_write_is_tried_again() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let direct = rig.runs("One.").await;
    rig.until_saved(&["queue-1+".into()]).await;
    let blocks = rig.cfg.data_dir.join("api-queue.json.part");
    blocks.create_dir_all().unwrap();
    rig.end().await;
    rig.until_line("the end", <[_]>::is_empty).await;
    a_while().await;
    assert_eq!(rig.saved(), ["queue-1+"], "{direct}");
    std::fs::remove_dir(&blocks).unwrap();
    rig.until_saved(&[]).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn nothing_joins_before_the_saved_line_is_read() {
    let dir = Arc::new(tempfile::tempdir().unwrap());
    let rig = Rig::kept(dir.clone()).await;
    rig.runs("One.").await;
    let a = rig.waits("a").await;
    rig.stop_engine().await;
    drop(rig);

    let rig = Rig::program(dir).await;
    rig.hub.set_other_queue(None, true);
    let (status, said) = rig.queue("tts.generate", json!({ "text": "new" })).await;
    assert_eq!((status, &said["code"]), (StatusCode::SERVICE_UNAVAILABLE, &json!("not_ready")), "{said}");
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    assert_eq!(rig.ids(), ["queue-1".to_owned(), a]);
    assert_eq!(rig.waits("new").await, "queue-3");
}

#[tokio::test(flavor = "multi_thread")]
async fn a_hundred_wait_and_no_more() {
    let rig = Rig::new().await;
    rig.runs("One.").await;
    let mut ids = std::collections::HashSet::new();
    for _ in 0..100 {
        assert!(ids.insert(rig.waits("x").await));
    }
    let (status, said) = rig.queue("tts.generate", json!({ "text": "x" })).await;
    assert_eq!((status, &said["code"], &said["reason"]), (StatusCode::CONFLICT, &json!("busy"), &json!("queue")));
    let last = rig.hub.line().last().unwrap().id.clone();
    assert!(rig.hub.leave_line(&last));
    assert!(ids.insert(rig.waits("x").await), "an id came back");
}

#[tokio::test(flavor = "multi_thread")]
async fn of_callers_at_once_one_starts_and_the_rest_wait() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let mut calls = tokio::task::JoinSet::new();
    for _ in 0..8 {
        let body = json!({ "method": "tts.generate", "params": { "text": "x" }, "queue": true });
        let call = reqwest::Client::new().post(format!("http://{}/rpc", rig.addr)).json(&body).send();
        calls.spawn(async move { call.await.unwrap().json::<Value>().await.unwrap() });
    }
    let said = soon("the answers", calls.join_all()).await;
    let waiting = said.iter().filter(|v| v["queued"] == true).count();
    assert_eq!(waiting, 7, "{said:?}");
    for _ in 0..8 {
        rig.end().await;
        if rig.hub.line().is_empty() {
            break;
        }
        soon("the next", async { while events.recv().await.unwrap().event != "queue.started" {} }).await;
    }
    assert!(rig.hub.line().is_empty());
    let asked = rig.asked("tts.generate").await.len();
    assert!(asked <= 9, "asked {asked} times for 8 jobs");
}

#[tokio::test(flavor = "multi_thread")]
async fn a_caller_that_leaves_before_the_answer_leaves_nothing_to_wait() {
    let rig = Rig::new().await;
    let body = json!({ "method": "tts.generate", "params": { "text": "hang" }, "queue": true });
    for (then, stays) in [(json!({ "code": "busy", "message": "No.", "reason": "book" }), 0), (json!({}), 1)] {
        let call = reqwest::Client::new().post(format!("http://{}/rpc", rig.addr)).json(&body);
        assert!(call.timeout(Duration::from_millis(300)).send().await.is_err());
        a_while().await;
        rig.tell("test.refuse", then).await;
        rig.tell("test.answer", json!({})).await;
        rig.until_line("the answer", |l| l.len() == stays).await;
    }
    assert_eq!(rig.states()[0].1, LineState::Running, "a job that started runs, whoever asked for it");
}

#[tokio::test(flavor = "multi_thread")]
async fn the_older_of_the_app_and_the_line_goes_first() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.hub.set_other_queue(None, true);
    let a = rig.waits("a").await;
    assert_eq!(rig.http(Method::GET, "/queue", Value::Null).await.1["paused"], true);
    let added = rig.hub.line_waits_since().unwrap();
    a_while().await;
    assert!(rig.asked("tts.generate").await.is_empty(), "held");

    rig.hub.set_other_queue(Some(added - 1.0), false);
    a_while().await;
    assert!(rig.asked("tts.generate").await.is_empty(), "the app's is older");
    assert!(!rig.hub.working(), "the app may start its own");

    rig.hub.set_other_queue(Some(added), false);
    until(&mut events, "queue.started", Some(&a)).await;
    assert_eq!(rig.hub.line_waits_since(), None);
    rig.end().await;
    until(&mut events, "tts.done", Some(&a)).await;

    let b = rig.waits("b").await;
    rig.hub.set_other_queue(None, false);
    until(&mut events, "queue.started", Some(&b)).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn the_engine_is_asked_again_after_ten_seconds_and_not_all_the_time() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let since = Instant::now();
    rig.tell("test.refuse", json!({ "code": "busy", "message": "No.", "reason": "design" })).await;
    let id = rig.waits("x").await;
    rig.tell("test.refuse", json!({})).await;
    tokio::time::sleep(Duration::from_secs(5)).await;
    assert_eq!(rig.asked("tts.generate").await.len(), 1);
    until(&mut events, "queue.started", Some(&id)).await;
    assert!((9..15).contains(&since.elapsed().as_secs()), "{:?}", since.elapsed());
}

#[tokio::test(flavor = "multi_thread")]
async fn changes_of_the_line_do_not_move_the_next_question() {
    let asked_after = async |others_leave: bool| {
        let rig = Rig::new().await;
        let mut events = rig.hub.subscribe();
        let since = Instant::now();
        rig.tell("test.refuse", json!({ "code": "busy", "message": "No.", "reason": "design" })).await;
        let id = rig.waits("x").await;
        rig.tell("test.refuse", json!({})).await;
        let changes = async {
            loop {
                tokio::time::sleep(Duration::from_secs(2)).await;
                let other = rig.waits("y").await;
                assert!(!others_leave || rig.hub.leave_line(&other));
            }
        };
        tokio::select! {
            () = changes => {}
            _ = until(&mut events, "queue.started", Some(&id)) => {}
        }
        since.elapsed().as_secs()
    };
    let (added, left) = tokio::join!(asked_after(false), asked_after(true));
    assert!((9..15).contains(&added) && (9..15).contains(&left), "{added} {left}");
}

#[tokio::test(flavor = "multi_thread")]
async fn the_engine_is_asked_again_when_it_may_be_free() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    for name in ["models", "video.done"] {
        rig.tell("test.refuse", json!({ "code": "not_ready", "message": "No.", "reason": "loading" })).await;
        let id = rig.waits("x").await;
        rig.tell("test.refuse", json!({})).await;
        let since = Instant::now();
        let job = (name != "models").then_some("job-90");
        rig.tell("test.event", json!({ "name": name, "job": job })).await;
        until(&mut events, "queue.started", Some(&id)).await;
        assert!(since.elapsed() < Duration::from_secs(5), "{name}");
        rig.end().await;
        until(&mut events, "tts.done", Some(&id)).await;
    }
    let design = tokio::spawn({
        let hub = rig.hub.clone();
        async move { hub.call("voices.design", json!({})).await }
    });
    rig.until_designs(1).await;
    let id = rig.waits("x").await;
    let since = Instant::now();
    rig.end().await;
    assert_eq!(design.await.unwrap().unwrap()["take"], "t1");
    until(&mut events, "queue.started", Some(&id)).await;
    assert!(since.elapsed() < Duration::from_secs(5));
}

#[tokio::test(flavor = "multi_thread")]
async fn speech_and_transcription_end_with_the_engine() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let transcription = || {
        let form = "--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\n\r\nRIFF\r\n--b--\r\n";
        reqwest::Client::new()
            .post(format!("http://{}/v1/audio/transcriptions", rig.addr))
            .header("content-type", "multipart/form-data; boundary=b")
            .body(form)
    };
    let body = json!({ "input": "Hello.", "voice": "One", "response_format": "wav" });
    let speech = reqwest::Client::new().post(format!("http://{}/v1/audio/speech", rig.addr)).json(&body);
    rig.runs("One.").await;
    let a = rig.waits("a").await;
    let (speech, heard) = (tokio::spawn(speech.send()), tokio::spawn(transcription().send()));
    rig.until_line("both wait", |l| l.len() == 4).await;
    rig.crash().await;
    let not_ready = async |answer: reqwest::Response| {
        assert_eq!(answer.status(), StatusCode::SERVICE_UNAVAILABLE);
        assert_eq!(answer.json::<Value>().await.unwrap()["error"]["code"], "not_ready");
    };
    not_ready(soon("speech", speech).await.unwrap().unwrap()).await;
    not_ready(soon("transcription", heard).await.unwrap().unwrap()).await;
    assert_eq!(rig.ids(), ["queue-1".to_owned(), a]);
    not_ready(soon("one more", transcription().send()).await.unwrap()).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_request_that_is_not_kept_writes_no_file() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let speech = || {
        let body = json!({ "input": "Hello.", "voice": "One", "response_format": "wav" });
        tokio::spawn(reqwest::Client::new().post(format!("http://{}/v1/audio/speech", rig.addr)).json(&body).send())
    };
    rig.until_saved(&[]).await;
    let file = rig.cfg.data_dir.join("api-queue.json");
    file.remove_file().unwrap();
    let said = speech();
    rig.until_line("the speech", |l| l.len() == 1 && l[0].state == LineState::Running).await;
    a_while().await;
    rig.end().await;
    assert_eq!(soon("speech", said).await.unwrap().unwrap().status(), StatusCode::OK);
    a_while().await;
    assert!(!file.exists());

    rig.runs("One.").await;
    rig.until_saved(&["queue-2+".into()]).await;
    let said = speech();
    rig.until_line("it waits", |l| l.len() == 2).await;
    assert_eq!(rig.ids()[1], "queue-3");
    soon("its number in the file", async {
        while rig.file()["next_id"] != 4 {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await;
    said.abort();
}

#[tokio::test(flavor = "multi_thread")]
async fn speech_and_transcription_take_their_turn_in_the_line() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let speech = || {
        let body = json!({ "input": "Hello.", "voice": "One", "response_format": "wav" });
        reqwest::Client::new().post(format!("http://{}/v1/audio/speech", rig.addr)).json(&body)
    };
    rig.runs("One.").await;
    let said = tokio::spawn(speech().send());
    rig.until_line("the speech", |l| l.len() == 2).await;
    let id = rig.hub.line()[1].id.clone();
    assert_eq!((rig.hub.line()[1].title.as_str(), rig.hub.line()[1].state.clone()), ("Hello.", LineState::Waiting));
    let form = "--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\n\r\nRIFF\r\n--b--\r\n";
    let heard = reqwest::Client::new()
        .post(format!("http://{}/v1/audio/transcriptions", rig.addr))
        .header("content-type", "multipart/form-data; boundary=b")
        .body(form);
    let heard = tokio::spawn(heard.send());
    rig.until_line("the transcription", |l| l.len() == 3).await;
    let second = rig.hub.line()[2].id.clone();

    let left = speech().timeout(Duration::from_millis(300)).send().await;
    assert!(left.is_err());
    rig.until_line("the client that left", |l| l.len() == 3).await;

    rig.end().await;
    until(&mut events, "queue.started", Some(&id)).await;
    rig.end().await;
    let said = soon("speech", said).await.unwrap().unwrap();
    assert_eq!((said.status(), said.bytes().await.unwrap().as_ref()), (StatusCode::OK, b"RIFF".as_slice()));
    assert_eq!(rig.asked("outputs.delete").await.len(), 1);
    until(&mut events, "queue.started", Some(&second)).await;
    rig.end().await;
    assert_eq!(soon("transcription", heard).await.unwrap().unwrap().status(), StatusCode::OK);
    soon("the end", async {
        while rig.hub.working() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await;
    assert!(rig.hub.line().is_empty());

    rig.hub.set_other_queue(None, true);
    let held = tokio::spawn(speech().send());
    rig.until_line("the held speech", |l| l.len() == 1).await;
    soon("one that waits lets the app work", async {
        while rig.hub.working() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await;
    assert!(rig.hub.leave_line(&rig.hub.line()[0].id));
    let held = soon("the held speech", held).await.unwrap().unwrap();
    assert_eq!(held.json::<Value>().await.unwrap()["error"]["code"], "cancelled");

    rig.hub.set_other_queue(None, false);
    let running = speech().timeout(Duration::from_millis(500)).send().await;
    assert!(running.is_err());
    rig.until_line("the canceled speech", <[_]>::is_empty).await;
    assert_eq!(rig.asked("tts.cancel").await.len(), 1);
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_of_commercial_mode_waits_for_a_lost_license_and_the_others_go_on() {
    let rig = Rig::kept(Arc::new(tempfile::tempdir().unwrap())).await;
    let mut events = rig.hub.subscribe();
    rig.hub.set_line_mode(LineMode::Commercial);
    rig.runs("One.").await;
    let paid = rig.waits("Paid.").await;
    let (_, said) = rig.queue("redub.transcribe", json!({ "path": "/a.wav" })).await;
    let heard = said["job"].as_str().unwrap().to_owned();

    rig.hub.set_line_mode(LineMode::Lost);
    let told = until(&mut events, "queue.waiting", Some(&paid)).await;
    assert_eq!(told.last().unwrap().data, json!({ "ahead": 1 }), "as it was sent");
    let told = until(&mut events, "queue.waiting", Some(&paid)).await;
    let data = &told.last().unwrap().data;
    assert_eq!((&data["ahead"], &data["reason"]), (&json!(1), &json!("licence")));
    assert!(data["message"].as_str().unwrap().contains("Commercial mode"));
    let own = rig.waits("Own.").await;
    let (_, line) = rig.http(Method::GET, "/queue", Value::Null).await;
    let reasons: Vec<&Value> = line["items"].as_array().unwrap().iter().map(|i| &i["reason"]).collect();
    assert_eq!(reasons, [&Value::Null, &json!("licence"), &Value::Null, &Value::Null]);

    rig.end().await;
    until(&mut events, "queue.started", Some(&heard)).await;
    assert_eq!(rig.hub.line_waits_since(), rig.hub.line().last().map(|i| i.added), "it holds up nothing of the app");
    rig.end().await;
    until(&mut events, "queue.started", Some(&own)).await;
    rig.end().await;
    until(&mut events, "tts.done", Some(&own)).await;
    rig.runs("At once.").await;
    rig.end().await;
    rig.until_line("only the paid one", |line| line.len() == 1).await;
    assert_eq!((rig.states(), rig.hub.line_waits_since()), (vec![(paid.clone(), LineState::Waiting)], None));
    rig.until_saved(std::slice::from_ref(&paid)).await;
    assert_eq!(rig.file()["items"][0]["commercial"], true);

    let dir = rig.dir.clone();
    rig.stop_engine().await;
    drop(rig);
    let rig = Rig::program(dir).await;
    rig.hub.set_line_mode(LineMode::Lost);
    rig.start_engine().await;
    rig.hub.keep_line_in(&rig.cfg.data_dir);
    a_while().await;
    assert!(rig.hub.line()[0].waits_for_license && rig.asked("tts.generate").await.is_empty(), "after a restart too");

    let mut events = rig.hub.subscribe();
    rig.hub.set_line_mode(LineMode::Commercial);
    let seen = until(&mut events, "queue.started", Some(&paid)).await;
    assert_eq!(seen[0].data, json!({ "ahead": 0 }), "it waits for nothing anymore");
    assert_eq!(rig.asked("tts.generate").await[0]["text"], "Paid.");
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_that_waits_for_the_license_can_be_taken_out_or_made_in_the_mode_the_user_chose() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.hub.set_line_mode(LineMode::Commercial);
    rig.runs("One.").await;
    let (gone, stays) = (rig.waits("Gone.").await, rig.waits("Stays.").await);
    rig.hub.set_line_mode(LineMode::Lost);
    rig.end().await;
    a_while().await;
    assert_eq!(rig.asked("tts.generate").await.len(), 1);
    assert_eq!(rig.rpc("tts.cancel", json!({ "job": gone })).await.1, json!({ "cancelled": true }));
    until(&mut events, "queue.error", Some(&gone)).await;
    rig.hub.set_line_mode(LineMode::Personal);
    until(&mut events, "queue.started", Some(&stays)).await;
}

#[test]
fn only_what_makes_speech_needs_the_license() {
    for (method, params, needs) in [
        ("tts.generate", json!({}), true),
        ("book.start", json!({}), true),
        ("voices.design", json!({}), true),
        ("redub.dub", json!({}), true),
        ("redub.dub", json!({ "review": true }), false),
        ("redub.render", json!({ "mode": "convert" }), true),
        ("redub.render", json!({ "mode": "subtitles" }), false),
        ("redub.tracks_voice", json!({}), true),
        ("parts.make", json!({}), true),
        ("parts.play", json!({}), false),
        ("redub.tracks", json!({}), false),
        ("redub.transcribe", json!({}), false),
        ("train.start", json!({}), false),
        ("book.cast", json!({}), false),
        ("video.export", json!({}), false),
    ] {
        assert_eq!(mimvox_api::needs_license(method, &params), needs, "{method} {params}");
    }
}

fn moby(reference: Option<&str>) -> AwayBook {
    AwayBook { id: "moby".into(), reference: reference.map(str::to_owned) }
}

#[tokio::test(flavor = "multi_thread")]
async fn a_book_that_waits_when_the_cloud_takes_it_is_not_read_until_that_ends() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (_, said) = rig.queue("book.resume", json!({ "id": "moby" })).await;
    let book = said["job"].as_str().unwrap().to_owned();
    assert_eq!(said["queued"], true);
    let own = rig.waits("Own.").await;
    until(&mut events, "queue.waiting", Some(&own)).await;

    assert!(rig.hub.take_book(moby(None)), "a book that waits is not read yet");
    let told = until(&mut events, "queue.waiting", Some(&book)).await;
    assert_eq!(told.last().unwrap().data["reason"], "cloud");
    let (_, line) = rig.http(Method::GET, "/queue", Value::Null).await;
    assert_eq!((&line["items"][1]["reason"], &line["items"][2]["reason"]), (&json!("cloud"), &Value::Null));
    rig.end().await;
    until(&mut events, "queue.started", Some(&own)).await;
    rig.end().await;
    rig.until_line("only the book", |line| line.len() == 1).await;
    a_while().await;
    assert!(rig.asked("book.resume").await.is_empty() && rig.hub.line()[0].waits_for_cloud);
    assert_eq!(rig.hub.line_waits_since(), None, "it holds up nothing of the app");

    rig.hub.set_away_books(vec![]);
    until(&mut events, "queue.started", Some(&book)).await;
    assert_eq!(rig.asked("book.resume").await.len(), 1);
}

#[tokio::test(flavor = "multi_thread")]
async fn what_reads_a_book_after_the_cloud_took_it_waits_or_is_refused() {
    let rig = Rig::new().await;
    assert!(rig.hub.take_book(moby(Some("mine"))));
    let reads = [("book.resume", json!({ "id": "moby" })), ("book.start", json!({ "title": "Moby", "ref": "mine" }))];
    for (method, params) in &reads {
        let (_, said) = rig.queue(method, params.clone()).await;
        assert_eq!((&said["queued"], &said["ahead"]), (&json!(true), &json!(0)), "{method}");
        let (status, said) = rig.rpc(method, params.clone()).await;
        assert_eq!((status, &said["reason"]), (StatusCode::CONFLICT, &json!("cloud")), "{method}");
    }
    let (status, said) = rig.queue("book.reread", json!({ "id": "moby" })).await;
    assert_eq!((status, &said["reason"]), (StatusCode::CONFLICT, &json!("cloud")));
    let (_, other) = rig.queue("book.resume", json!({ "id": "dracula" })).await;
    assert_eq!(other["queued"], Value::Null, "another book is read");
    assert!(rig.asked("book.start").await.is_empty() && rig.asked("book.reread").await.is_empty());
    assert_eq!(rig.asked("book.resume").await, [json!({ "id": "dracula" })]);
}

#[tokio::test(flavor = "multi_thread")]
async fn the_cloud_takes_no_book_that_another_program_reads() {
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let slow = json!({ "id": "moby", "text": "hang" });
    let hub = rig.hub.clone();
    let asked = tokio::spawn(async move { hub.call("book.resume", slow).await });
    soon("the request", async {
        while rig.asked("book.resume").await.is_empty() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await;
    assert!(!rig.hub.take_book(moby(None)), "the engine has not answered");
    rig.tell("test.answer", json!({})).await;
    asked.await.unwrap().unwrap();
    // The fake engine names every book so.
    let read = || AwayBook { id: "book-1".into(), reference: None };
    assert!(!rig.hub.take_book(read()));
    rig.end().await;
    until(&mut events, "book.done", Some("job-1")).await;
    assert!(rig.hub.take_book(read()));
    rig.hub.set_away_books(vec![]);

    let (_, said) = rig.queue("book.resume", json!({ "id": "book-1" })).await;
    assert_eq!(said["queued"], Value::Null);
    assert!(!rig.hub.take_book(read()), "a job of the line");
    let (_, said) = rig.queue("book.resume", json!({ "id": "book-1" })).await;
    assert_eq!(said["reason"], Value::Null, "a refused take holds nothing");
}
