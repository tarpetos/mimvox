//! Jobs that wait their turn, against fake_engine_src: an engine whose jobs end when the test says so.

use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use mimvox_api::{ApiConfig, EngineEvent, Hub, LineItem, LineState};
use mimvox_engine_client::path::FullPath;
use mimvox_engine_client::{EngineClient, EngineConfig, EngineMsg};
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
    _dir: tempfile::TempDir,
}

impl Rig {
    async fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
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
        let rig = Self { hub, addr, cfg, app_saw: Arc::default(), changes, stop, _dir: dir };
        rig.start_engine().await;
        rig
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
    for method in ["voices.list", "train.pause", "voices.design"] {
        let (status, said) = rig.queue(method, json!({})).await;
        assert_eq!((status, &said["queued"]), (StatusCode::OK, &Value::Null), "{method}");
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
async fn a_job_is_cancelled_by_its_id_in_every_state() {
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
    let rig = Rig::new().await;
    let mut events = rig.hub.subscribe();
    let first = rig.runs("One.").await;
    let (a, b) = (rig.waits("a").await, rig.waits("b").await);
    rig.end().await;
    until(&mut events, "queue.started", Some(&a)).await;
    rig.tell("shutdown", json!({})).await;
    let seen = until(&mut events, "engine.exited", None).await;
    let error = seen.iter().find(|e| e.event == "queue.error").unwrap();
    assert_eq!((error.job.as_ref(), &error.data["code"]), (Some(&a), &json!("internal")));
    assert!(names(&seen, &first).is_empty());
    assert_eq!(rig.states(), [(b.clone(), LineState::Waiting)]);
    let c = rig.waits("c").await;

    rig.start_engine().await;
    until(&mut events, "queue.started", Some(&b)).await;
    rig.end().await;
    until(&mut events, "queue.started", Some(&c)).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_job_whose_engine_ends_at_the_start_is_sent_once_more() {
    let rig = Rig::new().await;
    let (status, said) = rig.queue("tts.generate", json!({ "text": "die" })).await;
    assert_eq!((status, &said["code"]), (StatusCode::INTERNAL_SERVER_ERROR, &json!("internal")));
    let (status, said) = rig.queue("tts.generate", json!({ "text": "One." })).await;
    assert_eq!((status, &said["code"]), (StatusCode::SERVICE_UNAVAILABLE, &json!("not_ready")), "no engine");
    rig.cfg.data_dir.join("died").remove_file().unwrap();
    rig.start_engine().await;

    let mut events = rig.hub.subscribe();
    rig.runs("One.").await;
    let (once, always, next) = (rig.waits("die once").await, rig.waits("die").await, rig.waits("Next.").await);
    rig.end().await;
    until(&mut events, "engine.exited", None).await;
    assert_eq!(rig.states().len(), 3);
    rig.start_engine().await;
    until(&mut events, "queue.started", Some(&once)).await;

    rig.end().await;
    let seen = until(&mut events, "engine.exited", None).await;
    assert!(names(&seen, &always).is_empty(), "it gets another engine");
    rig.start_engine().await;
    let seen = until(&mut events, "engine.exited", None).await;
    assert_eq!(names(&seen, &always), ["queue.error"]);
    rig.start_engine().await;
    until(&mut events, "queue.started", Some(&next)).await;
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
    rig.tell("test.refuse", json!({ "code": "busy", "message": "No.", "reason": "design" })).await;
    let id = rig.waits("x").await;
    rig.tell("test.refuse", json!({})).await;
    let since = Instant::now();
    rig.tell("voices.design", json!({})).await;
    until(&mut events, "queue.started", Some(&id)).await;
    assert!(since.elapsed() < Duration::from_secs(5));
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
    rig.until_line("the cancelled speech", <[_]>::is_empty).await;
    assert_eq!(rig.asked("tts.cancel").await.len(), 1);
}
