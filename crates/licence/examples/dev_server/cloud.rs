//! The cloud's jobs and its object store. A job makes no files: its results are the objects under `<job>/out/`.

use axum::Router;
use axum::body::Bytes;
use axum::extract::{DefaultBodyLimit, Path, State as Shared};
use axum::http::{HeaderMap, Method, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::{any, post};
use mimvox_licence::cloud::{Created, JobRef, Link, Made, NewJob, State, Supply, View, WAIT_S, Wait};
use serde::Serialize;
use serde::de::DeserializeOwned;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap, VecDeque};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const BALANCE: i64 = 5_300;
const MOST_LINKS: usize = 500;
const STEP: Duration = Duration::from_secs(2);

pub type Held = Arc<Mutex<Cloud>>;

#[derive(Default)]
pub struct Cloud {
    address: String,
    pub objects: BTreeMap<String, Vec<u8>>,
    /// The next answers, instead of the usual ones, by `take`, `start`, `wait`, `cancel`, `received` or `store`.
    pub scripted: HashMap<String, VecDeque<(u16, String)>>,
    pub asked: Vec<(String, Value)>,
    pub transfers: Vec<(Method, String, HeaderMap)>,
    pub ignores_range: bool,
    pub prints: bool,
    /// What a job is told while it is starting.
    pub supply: Option<Supply>,
    jobs: HashMap<String, Job>,
}

struct Job {
    credits: u32,
    seq: u64,
    state: State,
    pct: f32,
}

impl Job {
    fn now(&mut self, state: State, pct: f32) {
        (self.seq, self.state, self.pct) = (self.seq + 1, state, pct);
    }

    fn step(&mut self) {
        match self.state {
            State::Starting => self.now(State::Making, 0.4),
            State::Making if self.pct < 0.8 => self.now(State::Making, 0.8),
            State::Making => self.now(State::Done, 1.0),
            _ => {}
        }
    }
}

impl Cloud {
    /// `address` is this server's own, for the links.
    pub fn new(address: String) -> Self {
        Self { address, ..Self::default() }
    }

    fn link(&self, key: &str) -> String {
        format!("{}/store/{key}?X-Amz-Signature=development", self.address)
    }

    fn script(&mut self, what: &str) -> Option<Response> {
        let (status, body) = self.scripted.get_mut(what)?.pop_front()?;
        Some((StatusCode::from_u16(status).unwrap(), body).into_response())
    }

    fn take(&mut self, new: NewJob) -> Created {
        let job = format!("job-{}", new.r#ref);
        let first = Job { credits: new.credits, seq: 1, state: State::Uploading, pct: 0.0 };
        self.jobs.entry(job.clone()).or_insert(first);
        let link = |name: String| Link { url: self.link(&format!("{job}/in/{name}")), name };
        let uploads = new.files.into_iter().map(|file| link(file.name)).collect();
        Created { balance: BALANCE - i64::from(new.credits), uploads, job }
    }

    fn view(&self, id: &str, after: u64) -> Option<View> {
        let job = self.jobs.get(id)?;
        let folder = format!("{id}/out/");
        let made: Vec<_> = self.objects.iter().filter(|(key, _)| key.starts_with(&folder)).collect();
        let made = if job.state == State::Done { made } else { Vec::new() };
        let page = made.iter().enumerate().skip(after as usize).take(MOST_LINKS);
        let results: Vec<Made> = page
            .map(|(index, (key, body))| Made {
                name: key[folder.len()..].to_owned(),
                url: self.link(key),
                bytes: body.len() as u64,
                sha256: Sha256::digest(body).iter().map(|byte| format!("{byte:02x}")).collect(),
                index: Some(index as u32),
            })
            .collect();
        let next = after + results.len() as u64;
        let returned = if job.state == State::Cancelled { job.credits } else { 0 };
        let is_begun = !matches!(job.state, State::Uploading | State::Starting);
        let ended = matches!(job.state, State::Done | State::Cancelled);
        Some(View {
            job: id.to_owned(),
            seq: job.seq,
            state: job.state,
            pct: job.pct,
            about_s: (!ended).then_some(10.0),
            results,
            charged: if is_begun { job.credits - returned } else { 0 },
            returned,
            balance: BALANCE - i64::from(job.credits - returned),
            error: None,
            keep_until: ended.then(|| "2099-01-01T00:00:00Z".to_owned()),
            next,
            more: next < made.len() as u64,
            wait_s: None,
            supply: self.supply.filter(|_| job.state == State::Starting),
        })
    }

    fn news(&self, wait: &Wait) -> Vec<View> {
        let views = wait.seen.iter().filter_map(|seen| Some((seen, self.view(&seen.job, seen.after)?)));
        views.filter(|(seen, view)| view.seq != seen.seq || !view.results.is_empty()).map(|(_, view)| view).collect()
    }
}

pub fn routes(cloud: Held) -> Router {
    Router::new()
        .route("/v1/cloud/jobs", post(async |cloud, body| answer(cloud, "take", body).await))
        .route(
            "/v1/cloud/jobs/{what}",
            post(async |cloud, Path(what): Path<String>, body| answer(cloud, &what, body).await),
        )
        .route("/store/{*key}", any(store))
        .layer(DefaultBodyLimit::disable())
        .with_state(cloud)
}

async fn answer(Shared(cloud): Shared<Held>, what: &str, body: Bytes) -> Response {
    let asked: Value = serde_json::from_slice(&body).unwrap_or_default();
    {
        let mut cloud = cloud.lock().unwrap();
        if cloud.prints {
            println!("{what}");
        }
        cloud.asked.push((what.to_owned(), asked.clone()));
        if let Some(scripted) = cloud.script(what) {
            return scripted;
        }
    }
    let answered = match what {
        "take" => read(asked).map(|new| json(cloud.lock().unwrap().take(new))),
        "wait" => match read(asked) {
            Some(seen) => Some(json(wait(&cloud, seen).await)),
            None => None,
        },
        _ => read(asked).map(|JobRef { job, .. }| of_job(&mut cloud.lock().unwrap(), what, &job)),
    };
    answered.unwrap_or_else(|| refused(StatusCode::BAD_REQUEST, "bad_request"))
}

fn of_job(cloud: &mut Cloud, what: &str, id: &str) -> Response {
    let Some(job) = cloud.jobs.get_mut(id) else { return refused(StatusCode::NOT_FOUND, "not_found") };
    match what {
        "start" if job.state == State::Uploading => job.now(State::Starting, 0.0),
        "cancel" if !matches!(job.state, State::Done | State::Cancelled) => job.now(State::Cancelled, job.pct),
        "start" | "cancel" => {}
        "received" => {
            cloud.objects.retain(|key, _| !key.starts_with(&format!("{id}/")));
            return json(json!({}));
        }
        _ => return refused(StatusCode::NOT_FOUND, "not_found"),
    }
    json(cloud.view(id, 0))
}

async fn wait(cloud: &Held, wait: Wait) -> Vec<View> {
    let news = cloud.lock().unwrap().news(&wait);
    if !news.is_empty() {
        return news;
    }
    tokio::time::sleep(STEP).await;
    let news = {
        let mut cloud = cloud.lock().unwrap();
        for seen in &wait.seen {
            if let Some(job) = cloud.jobs.get_mut(&seen.job) {
                job.step();
            }
        }
        cloud.news(&wait)
    };
    if news.is_empty() {
        tokio::time::sleep(Duration::from_secs(WAIT_S) - STEP).await;
    }
    news
}

async fn store(
    Shared(cloud): Shared<Held>,
    Path(key): Path<String>,
    method: Method,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let mut cloud = cloud.lock().unwrap();
    let range = headers.get(header::RANGE).and_then(|range| range.to_str().ok()).map(str::to_owned);
    cloud.transfers.push((method.clone(), key.clone(), headers));
    if let Some(scripted) = cloud.script("store") {
        return scripted;
    }
    if method == Method::PUT {
        cloud.objects.insert(key, body.into());
        return StatusCode::OK.into_response();
    }
    let Some(object) = cloud.objects.get(&key) else { return StatusCode::NOT_FOUND.into_response() };
    let from = range.and_then(|range| range.strip_prefix("bytes=")?.strip_suffix('-')?.parse::<usize>().ok());
    match from.filter(|_| !cloud.ignores_range) {
        None => object.clone().into_response(),
        Some(from) if from < object.len() => {
            let range = format!("bytes {from}-{}/{}", object.len() - 1, object.len());
            (StatusCode::PARTIAL_CONTENT, [(header::CONTENT_RANGE, range)], object[from..].to_vec()).into_response()
        }
        Some(_) => StatusCode::RANGE_NOT_SATISFIABLE.into_response(),
    }
}

fn read<T: DeserializeOwned>(asked: Value) -> Option<T> {
    serde_json::from_value(asked).ok()
}

fn json(answer: impl Serialize) -> Response {
    axum::Json(answer).into_response()
}

fn refused(status: StatusCode, error: &str) -> Response {
    (status, axum::Json(json!({ "error": error }))).into_response()
}
