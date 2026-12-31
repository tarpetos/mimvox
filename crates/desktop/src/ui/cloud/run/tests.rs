use super::super::{add, cancel, cancellable, on_engine, scene_balance, settle};
use super::*;
use crate::engine::EngineMsg;
use crate::i18n::{Lang, set_for_thread};
use crate::ui::queue::store::Folder;
use crate::ui::queue::{self, QueueState, Status};
use crate::ui::shell::VoiceInfo;
use mimvox_licence::cloud::{Fault, Kind as JobKind, Made, Offer, Prices, Proof, Recipe, Seen, Supply, Unit};
use serde_json::json;
use std::cell::{Cell, RefCell};
use std::collections::{HashMap, VecDeque};
use std::path::Path;

mod begun;
mod books;
mod dub;
#[cfg(unix)]
mod endings;
mod joined;
mod refusals;
mod rows;
mod training;
mod unsaved;

const SOUND: &str = "a sound";
const SIDECAR: &str =
    r#"{"kind":"speak","voice_id":"imported","path":"/worker/a.wav","duration_s":3.5,"elapsed_s":2.0}"#;

type Meanwhile = (&'static str, Box<dyn FnOnce()>);

/// Answers in order; the last word on what was asked is `log`. A file's SHA-256 is its content here.
#[derive(Default)]
struct Fake {
    log: RefCell<Vec<String>>,
    jobs: RefCell<Vec<NewJob>>,
    seen: RefCell<Vec<Vec<Seen>>>,
    takes: RefCell<VecDeque<Result<Created, Refused>>>,
    /// Of `start`, `cancel`.
    views: RefCell<VecDeque<Result<View, Refused>>>,
    waits: RefCell<VecDeque<Result<Vec<View>, Refused>>>,
    received: RefCell<VecDeque<Result<(), Refused>>>,
    /// Without one, a transfer succeeds.
    troubles: RefCell<VecDeque<Trouble>>,
    is_stopped: Cell<bool>,
    /// What another program does while a file of this name is sent.
    meanwhile: RefCell<Option<Meanwhile>>,
    /// The app ends while it checks a file of an earlier run.
    dies_checking: Cell<bool>,
    was_surprised: Cell<bool>,
    /// The licence in the file on this computer; the window can still show the one before.
    disk: RefCell<String>,
    /// Whose proof went out with each request.
    asked_as: RefCell<Vec<String>>,
    /// What is in a file whose SHA-256 is no text of its own.
    contents: RefCell<HashMap<String, Vec<u8>>>,
}

impl Fake {
    fn said(&self, what: String) {
        self.log.borrow_mut().push(what);
    }

    fn sent_as(&self, proof: &Proof) {
        self.asked_as.borrow_mut().push(proof.licence.clone());
    }

    fn content(&self, sha256: &str) -> Vec<u8> {
        self.contents.borrow().get(sha256).cloned().unwrap_or_else(|| sha256.into())
    }

    fn next<T>(&self, answers: &RefCell<VecDeque<T>>, what: &str) -> T {
        let next = answers.borrow_mut().pop_front();
        self.was_surprised.set(self.was_surprised.get() || next.is_none());
        next.unwrap_or_else(|| panic!("nobody expected {what}"))
    }
}

impl Cloud for Fake {
    fn proof(&self) -> Result<(String, Proof), Refused> {
        let id = self.disk.borrow().clone();
        Ok((id.clone(), Proof { v: 1, licence: id, device: "d".into() }))
    }

    fn take(&self, job: &NewJob) -> Result<Created, Refused> {
        self.said("take".into());
        self.sent_as(&job.proof);
        self.jobs.borrow_mut().push(job.clone());
        self.next(&self.takes, "take")
    }

    fn start(&self, proof: &Proof, job: &str) -> Result<View, Refused> {
        self.said(format!("start {job}"));
        self.sent_as(proof);
        self.next(&self.views, "start")
    }

    fn wait(&self, proof: &Proof, seen: &[Seen]) -> Result<Vec<View>, Refused> {
        self.said("wait".into());
        self.sent_as(proof);
        self.seen.borrow_mut().push(seen.to_vec());
        self.next(&self.waits, "wait")
    }

    fn cancel(&self, proof: &Proof, job: &str) -> Result<View, Refused> {
        self.said(format!("cancel {job}"));
        self.sent_as(proof);
        self.next(&self.views, "cancel")
    }

    fn received(&self, proof: &Proof, job: &str) -> Result<(), Refused> {
        self.said(format!("received {job}"));
        self.sent_as(proof);
        self.next(&self.received, "received")
    }

    fn put(&self, url: &str, file: &Path, sent: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
        self.said(format!("put {url}"));
        assert!(file.is_file());
        if let Some((_, change)) = self.meanwhile.borrow_mut().take_if(|(name, _)| url.ends_with(*name)) {
            change();
        }
        self.is_stopped.set(!sent(1));
        if self.is_stopped.get() {
            return Err(Trouble::Stopped);
        }
        self.troubles.borrow_mut().pop_front().map_or(Ok(()), Err)
    }

    fn get(&self, made: &Made, dest: &Path, got: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
        let part = format!("{}.part", dest.display());
        if std::fs::metadata(&part).is_ok_and(|about| about.len() == made.bytes) {
            if self.dies_checking.get() {
                return Err(Trouble::Stopped);
            }
            if std::fs::read(&part).unwrap() == self.content(&made.sha256) {
                std::fs::rename(&part, dest).unwrap();
                return Ok(());
            }
            std::fs::remove_file(&part).unwrap();
            return Err(Trouble::NotTheFile);
        }
        self.said(format!("get {}", made.url));
        self.is_stopped.set(!got(1));
        if self.is_stopped.get() {
            return Err(Trouble::Stopped);
        }
        if let Some(trouble) = self.troubles.borrow_mut().pop_front() {
            return Err(trouble);
        }
        std::fs::write(dest, self.content(&made.sha256)).unwrap();
        Ok(())
    }

    fn is_whole(&self, made: &Made, file: &Path) -> std::io::Result<bool> {
        Ok(std::fs::read(file)? == self.content(&made.sha256))
    }
}

struct Stage {
    s: AppState,
    fake: Fake,
    folder: Folder,
    /// The items in the queue's file.
    saved: serde_json::Value,
    /// Every save fails.
    is_disk_full: bool,
    /// The queue's file is written too.
    has_file: bool,
}

fn prices() -> Prices {
    let row = |kind: JobKind| {
        let row = json!({
            "kind": kind, "model": "", "unit": Unit::Chars, "per_million": [10_000, 15_000, 20_000], "min_units": 1,
            "max_units": 100_000, "secs_per_unit": 0.1, "start_s": 60.0,
        });
        serde_json::from_value(row).unwrap()
    };
    let rows = vec![row(JobKind::Speak), row(JobKind::Book)];
    Prices { rev: 4, workers: vec![1, 2, 4], starter: 0, keep_days: 7, consent: 1, rows, packs: vec![] }
}

fn draft_of(text: &str) -> pack::Draft {
    pack::speak(json!({ "voice_id": "anna", "text": text, "model": "auto" }), "zonos")
}

fn new(text: &str) -> queue::New {
    queue::New {
        kind: Kind::Speak,
        text: text.into(),
        voice_id: "anna".into(),
        voice: "Anna".into(),
        lang: "en".into(),
        preset: String::new(),
        params: json!({ "voice_id": "anna", "text": text, "model": "auto" }),
        accent: None,
        away: None,
    }
}

fn view(state: State, seq: u64) -> View {
    View {
        job: "job-1".into(),
        seq,
        state,
        pct: 0.0,
        about_s: None,
        results: vec![],
        charged: 10,
        returned: 0,
        balance: 90,
        error: None,
        keep_until: None,
        next: 0,
        more: false,
        wait_s: None,
        supply: None,
    }
}

fn file(name: &str, content: &str) -> Made {
    let (url, index) = (format!("https://store/{name}"), name.ends_with("json").then_some(0));
    Made { name: name.into(), url, bytes: content.len() as u64, sha256: content.into(), index }
}

fn made(seq: u64) -> View {
    let results = vec![file("out-0000.wav", SOUND), file("out-0000.result.json", SIDECAR)];
    View { results, next: 2, pct: 1.0, ..view(State::Done, seq) }
}

fn toasts(t: &Stage) -> Vec<&str> {
    t.s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
}

fn link(name: &str) -> Link {
    Link { name: name.into(), url: format!("https://store/{name}") }
}

fn created() -> Created {
    Created { job: "job-1".into(), balance: 90, uploads: vec![link("recipe.json"), link("voice-0.mimvoice")] }
}

fn offline() -> Refused {
    Refused::Unreachable("could not connect to the server".into())
}

impl Stage {
    fn new(name: &str) -> Stage {
        set_for_thread(Lang::En);
        let (mut s, folder) = (AppState::default(), Folder::new(&format!("cloud-{name}")));
        scene_balance(&mut s);
        s.cloud.prices = Some(prices());
        s.cloud.desk.due = Some(Vec::new());
        s.queue.saves = Some(Vec::new());
        s.away.root = Some(folder.dir());
        s.shell.data_dir = folder.dir();
        s.shell.asked = Some(Vec::new());
        s.shell.voices = vec![VoiceInfo { id: "anna".into(), name: "Anna".into(), ..Default::default() }];
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        let fake = Fake { disk: RefCell::new("demo".into()), ..Fake::default() };
        let mut t = Stage { s, fake, folder, saved: json!([]), is_disk_full: false, has_file: false };
        t.settle();
        t
    }

    /// What follows an event, the queue's save with it. A save that fails can ask for a frame, which settles again.
    fn settle(&mut self) {
        for _ in 0..50 {
            settle(&mut self.s);
            queue::save(&mut self.s);
            let saves = self.s.queue.saves.as_mut().unwrap();
            let Some(file) = std::mem::take(saves).pop() else { return };
            if !self.is_disk_full {
                self.saved = serde_json::to_value(&file.items).unwrap();
                self.s.queue.saved(file.facts());
                if self.has_file {
                    queue::demo_save(self.folder.path(), file);
                }
            } else if !self.s.queue.not_saved(&std::io::ErrorKind::StorageFull.into()) {
                return;
            }
        }
        panic!("a save follows the last one for ever");
    }

    fn add(&mut self) -> u64 {
        let offer = super::super::offers(&self.s, JobKind::Speak, "zonos", &[5]).remove(0);
        let id = add(&mut self.s, new("Hello"), draft_of("Hello"), &offer).unwrap();
        self.settle();
        id
    }

    fn away_folder(&self, id: u64) -> FullPath {
        self.folder.dir().join("away").child(id.to_string()).unwrap()
    }

    fn exports(&self) -> usize {
        self.s.shell.asked.as_ref().unwrap().iter().filter(|(method, _)| method == "voices.export").count()
    }

    /// The engine has written the voice.
    fn pack(&mut self, id: u64) {
        let request = self.s.shell.asked.as_ref().unwrap().len() as u64;
        self.away_folder(id).create_dir_all().unwrap();
        self.away_folder(id).join("voice-0.mimvoice").write("PK voice").unwrap();
        on_engine(&mut self.s, &EngineMsg::Response { id: request, result: Ok(json!({})) });
        self.settle();
        let is_packing = self.item(id).away.as_ref().is_some_and(|away| away.phase == Phase::Packing);
        if is_packing && self.s.cloud.desk.due.is_some() && self.due().contains(&At::Step(id)) {
            self.run(At::Step(id));
        }
    }

    /// An item whose job is started, and its first wait is due.
    fn started(name: &str) -> (Stage, u64) {
        let mut t = Stage::new(name);
        let id = t.add();
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        t.fake.log.borrow_mut().clear();
        (t, id)
    }

    /// The queue as the file has it, and nothing of this run.
    fn restarted(mut self) -> Stage {
        self.settle();
        self.crashed()
    }

    /// The same without a last save.
    fn crashed(mut self) -> Stage {
        let mut again = Stage::new(&uuid::Uuid::new_v4().to_string());
        again.saved = self.saved.clone();
        let items = serde_json::from_value(self.saved).unwrap();
        again.s.queue.load(queue::store::File { items, ..QueueState::default().file() });
        again.s.queue.saves = Some(Vec::new());
        again.s.away.root = self.s.away.root.take();
        again.s.shell.data_dir = self.s.shell.data_dir.clone();
        again.folder = self.folder;
        again.fake.contents = self.fake.contents;
        again.settle();
        again
    }

    fn due(&self) -> Vec<At> {
        self.s.cloud.desk.due.as_ref().unwrap().iter().map(|(at, _)| *at).collect()
    }

    /// The thread's work without its answer.
    fn work(&mut self, at: At) -> impl FnOnce(&mut AppState) + use<> {
        let due = self.s.cloud.desk.due.as_mut().unwrap();
        let place = due.iter().position(|(due, _)| *due == at).unwrap_or_else(|| panic!("{at:?} is not due"));
        let answer = due.remove(place).1(&self.fake);
        assert!(!self.fake.was_surprised.get(), "{:?}", self.fake.log.borrow());
        answer
    }

    fn run(&mut self, at: At) {
        let answer = self.work(at);
        answer(&mut self.s);
        self.settle();
    }

    fn steps(&mut self) {
        for _ in 0..200 {
            let Some(at) = self.due().into_iter().find(|at| matches!(at, At::Step(_))) else { return };
            self.run(at);
        }
        panic!("a step follows the last one for ever: {:?}", self.due());
    }

    /// After the time a held request takes.
    fn hears_once(&mut self, views: Result<Vec<View>, Refused>) {
        self.fake.waits.borrow_mut().push_back(views);
        self.s.shell.now += 5.0;
        self.run(At::Wait);
    }

    /// And once more when the app asks again before it believes that a job is unknown.
    fn hears(&mut self, views: Result<Vec<View>, Refused>) {
        self.hears_once(views.clone());
        let items: Vec<Item> = self.s.queue.away_open().cloned().collect();
        if items.iter().any(|item| self.s.cloud.desk.seen(item).is_some_and(|known| known.was_unknown)) {
            self.later();
            self.hears_once(views);
        }
    }

    fn later(&mut self) {
        self.s.shell.now += desk::LATER + 1.0;
        self.settle();
    }

    fn item(&self, id: u64) -> &Item {
        self.s.queue.get(id).unwrap()
    }

    fn away(&self, id: u64) -> &Away {
        self.item(id).away.as_ref().unwrap()
    }

    fn log(&self) -> Vec<String> {
        self.fake.log.borrow().clone()
    }

    fn count(&self, what: &str) -> usize {
        self.log().iter().filter(|line| line.starts_with(what)).count()
    }

    fn outputs(&self) -> Vec<String> {
        let mut names: Vec<String> = std::fs::read_dir(self.folder.dir().join("outputs"))
            .into_iter()
            .flatten()
            .map(|entry| entry.unwrap().file_name().into_string().unwrap())
            .collect();
        names.sort();
        names
    }

    fn files(&self, id: u64) -> usize {
        let names = self.away_folder(id).read_dir().into_iter().flatten().map(|(_, entry)| entry.file_name());
        names.filter(|name| name.to_string_lossy().starts_with("out-")).count()
    }

    fn error(&self, id: u64) -> (Status, Option<&str>) {
        let item = self.item(id);
        (item.status, item.error.as_deref().or(item.unsent.as_deref()))
    }
}

/// What the server says of a job whose files it has deleted: it does not know the job, or lists nothing.
fn deleted() -> [Vec<View>; 2] {
    [vec![], vec![view(State::Done, 9)]]
}

#[cfg(unix)]
impl Stage {
    /// Whether results can be put into the outputs folder.
    fn may_place(&self, may: bool) {
        use std::os::unix::fs::PermissionsExt;
        let outputs = self.folder.dir().join("outputs");
        outputs.create_dir_all().unwrap();
        let mode = if may { 0o755 } else { 0o555 };
        let books = outputs.join("books").read_dir().into_iter().flatten().map(|(path, _)| path);
        for folder in books.chain([outputs]) {
            std::fs::set_permissions(&folder, std::fs::Permissions::from_mode(mode)).unwrap();
        }
    }

    /// All of `made` is here and could not be put in place. The app starts again once the server has deleted its copy.
    fn outlives_the_server(mut self, id: u64, made: View, answer: Vec<View>) -> Stage {
        let files = made.results.len();
        self.may_place(false);
        self.hears(Ok(vec![made]));
        self.steps();
        assert_eq!((self.item(id).status, self.files(id)), (Status::Running, files));
        let mut t = self.restarted();
        t.hears(Ok(answer));
        for _ in 0..3 {
            t.steps();
            assert_eq!((t.item(id).status, t.files(id), t.due()), (Status::Running, files, vec![]));
            assert_eq!(t.away(id).held.as_deref(), Some("The result cannot be saved. Check the free disk space."));
            t.later();
        }
        t.may_place(true);
        t.steps();
        assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 0));
        t
    }
}

/// The one copy is here and cannot be saved: it goes only after a yes to the question.
#[cfg(unix)]
fn is_removed_only_after_a_yes(mut t: Stage, id: u64) {
    let files = t.files(id);
    assert!(files > 0 && !cancellable(&t.s, id));
    cancel(&mut t.s, id);
    t.settle();
    assert_eq!((t.away(id).cancelling, t.due(), t.files(id)), (false, vec![], files));
    let remove = format!("queue-remove-{id}");
    let keys = row_of(&mut t, id).0;
    assert!(keys.contains(&remove) && !keys.contains(&format!("queue-cloud-cancel-{id}")), "{keys:?}");
    for clicks in [vec![remove.as_str()], vec![remove.as_str(), "queue-clear-no"]] {
        row_after(&mut t, id, &clicks);
        t.settle();
        assert_eq!((t.item(id).status, t.files(id)), (Status::Running, files), "{clicks:?}");
    }
    row_after(&mut t, id, &[&remove, "queue-clear-yes"]);
    t.settle();
    assert!(t.s.queue.get(id).is_none() && !t.away_folder(id).exists());
    assert_eq!(t.count("cancel") + t.count("received"), 0);
}

#[cfg(unix)]
impl Stage {
    /// All of `made` is here, cannot be saved, and the server has no more.
    fn held_and_gone(mut self, made: View, answer: Vec<View>) -> Stage {
        self.may_place(false);
        self.hears(Ok(vec![made]));
        self.steps();
        let mut t = self.restarted();
        t.hears(Ok(answer));
        t.steps();
        t
    }
}

#[cfg(unix)]
#[test]
fn the_last_copy_of_a_result_is_never_cancelled_away() {
    for answer in deleted() {
        let (t, id) = Stage::started("speak-last-copy");
        is_removed_only_after_a_yes(t.held_and_gone(made(2), answer), id);
    }
}

#[cfg(unix)]
#[test]
fn a_cancel_that_finds_no_job_keeps_what_is_here() {
    let (mut t, id) = Stage::started("cancel-no-job");
    t.may_place(false);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    let mut t = t.restarted();
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Err(Refused::NotFound));
    t.run(At::Word(id));
    t.steps();
    assert_eq!((t.item(id).status, t.files(id), t.away(id).cancelling), (Status::Running, 2, false));
    t.may_place(true);
    t.later();
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 2));
}

#[test]
fn a_cut_off_sound_is_fetched_again_while_the_server_lists_it() {
    let (mut t, id) = Stage::started("speak-cut-bare");
    let bare = || View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Done, 2) };
    t.hears(Ok(vec![bare()]));
    t.run(At::Step(id));
    let sound = t.away_folder(id).join("out-0000.wav");
    for _ in 0..2 {
        sound.write("short").unwrap();
        t.steps();
        assert_eq!((t.item(id).status, t.outputs().len(), t.away(id).unreported), (Status::Running, 0, false));
        t.later();
        t.hears(Ok(vec![bare()]));
        t.run(At::Step(id));
        assert_eq!(sound.read_to_string().unwrap(), SOUND);
    }
    t.steps();
    assert_eq!((t.item(id).status, t.count("get"), t.away(id).unreported), (Status::Done, 3, true));
    assert_eq!(std::fs::read_to_string(t.item(id).path.as_ref().unwrap()).unwrap(), SOUND);
}

#[test]
fn a_file_that_is_being_checked_is_not_lost_when_the_app_ends() {
    let (mut t, id) = Stage::started("dies-checking");
    t.hears(Ok(vec![View { state: State::Making, ..made(2) }]));
    t.steps();
    let mut t = t.restarted();
    t.hears(Ok(vec![View { state: State::Making, ..made(3) }]));
    t.run(At::Step(id));
    t.fake.dies_checking.set(true);
    t.run(At::Step(id));
    let mut t = t.crashed();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len(), t.count("get")), (Status::Done, 2, 0));
    let sound = std::fs::read_to_string(t.item(id).path.as_ref().unwrap()).unwrap();
    assert_eq!(sound, SOUND);
}

const CUT_OFF: &str = "The file was damaged on this computer. Its end may be missing.";

#[test]
fn a_damaged_file_that_cannot_be_fetched_again_says_so() {
    let (mut t, id) = Stage::started("damaged-gone");
    t.hears(Ok(vec![View { state: State::Making, ..made(2) }]));
    t.steps();
    t.away_folder(id).join("out-0000.wav").write("b sound").unwrap();
    let mut t = t.restarted();
    t.hears(Ok(vec![View { state: State::Making, ..made(3) }]));
    t.run(At::Step(id));
    t.fake.troubles.borrow_mut().push_back(Trouble::Offline("no network"));
    t.run(At::Step(id));
    let mut t = t.restarted();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!((t.error(id), t.outputs().len()), ((Status::Done, Some(CUT_OFF)), 2));
}

#[test]
fn a_cancelled_item_with_nothing_here_ends_with_its_note() {
    let (mut t, id) = Stage::started("ends-empty");
    another_licence(&mut t);
    cancel(&mut t.s, id);
    let note = "This job belongs to another licence. It goes on in the cloud.";
    assert_eq!((t.error(id), t.away_folder(id).exists()), ((Status::Stopped, Some(note)), false));
}

#[test]
fn a_cut_off_file_says_so_also_when_the_job_ended() {
    let (mut t, id) = Stage::started("ends-cut");
    t.hears(Ok(vec![View { state: State::Making, ..made(2) }]));
    t.steps();
    t.away_folder(id).join("out-0000.wav").write("short").unwrap();
    t.hears(Ok(vec![view(State::Cancelled, 9)]));
    t.steps();
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Done, Some(CUT_OFF)), false));
}

#[test]
fn a_cut_off_file_that_the_server_has_no_more_says_so() {
    let (mut t, id) = Stage::started("gone-cut");
    t.hears(Ok(vec![made(2)]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.away_folder(id).join("out-0000.wav").write("short").unwrap();
    t.run(At::Step(id));
    let mut t = t.restarted();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!(t.error(id), (Status::Done, Some(CUT_OFF)));
}

#[test]
fn a_text_whose_details_cannot_be_read_twice_is_placed_without_them() {
    let (mut t, id) = Stage::started("speak-unread");
    let mut view = made(2);
    view.results[1] = file("out-0000.result.json", "[1, 2");
    t.hears(Ok(vec![view.clone()]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Running, 0), "asked for once more");
    t.hears(Ok(vec![view]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 2));
}

#[test]
fn a_length_that_is_not_known_is_not_said() {
    let (mut t, id) = Stage::started("no-length");
    t.hears(Ok(vec![View { results: vec![file("out-0000.mp3", SOUND)], next: 1, ..view(State::Done, 2) }]));
    t.steps();
    assert_eq!((t.item(id).status, t.item(id).duration_s), (Status::Done, 0.0));
    let said = queue::view::meta(&t.s, t.item(id));
    assert!(!said.contains("0:00") && !said.ends_with(' '), "{said}");
}

#[cfg(unix)]
#[test]
fn a_whole_result_outlives_the_servers_copy() {
    for answer in deleted() {
        let (t, id) = Stage::started("speak-outlives");
        let t = t.outlives_the_server(id, made(2), answer);
        assert_eq!((t.outputs().len(), t.away(id).unreported, t.away_folder(id).exists()), (2, true, false));
    }
}

#[test]
fn a_sound_without_its_details_is_kept_once_the_server_has_no_more() {
    for details in [None, Some("[1, 2")] {
        let (mut t, id) = Stage::started("speak-no-details");
        let folder = t.away_folder(id);
        folder.create_dir_all().unwrap();
        folder.join("out-0000.wav").write(crate::ui::away::fetch::test_wav(100, 1, None, &[0; 200])).unwrap();
        if let Some(details) = details {
            folder.join("out-0000.result.json").write(details).unwrap();
        }
        t = t.restarted();
        t.hears(Ok(vec![]));
        t.steps();
        assert_eq!((t.item(id).status, t.item(id).duration_s, t.outputs().len()), (Status::Done, 2.0, 2));
        assert!(t.item(id).path.as_ref().unwrap().is_file() && !folder.exists());
    }
}

#[test]
fn an_item_with_nothing_usable_ends_when_the_server_has_no_more() {
    for answer in deleted() {
        let (mut t, id) = Stage::started("speak-nothing");
        t.away_folder(id).join("out-0000.wav.part").write("a so").unwrap();
        t = t.restarted();
        t.hears(Ok(answer));
        t.steps();
        assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")));
        assert!(!t.away_folder(id).exists() && t.due().is_empty());
    }
}

#[test]
fn a_packed_item_is_taken_sent_and_started() {
    let mut t = Stage::new("life");
    let id = t.add();
    assert_eq!((t.away(id).phase, t.exports(), t.due()), (Phase::Packing, 1, vec![]));
    t.pack(id);
    assert_eq!((t.away(id).phase, t.due()), (Phase::Sending, vec![At::Step(id)]));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.steps();
    let puts = ["put https://store/recipe.json", "put https://store/voice-0.mimvoice"];
    assert_eq!(t.log(), ["take", puts[0], puts[1], "start job-1"]);
    let away = t.away(id);
    assert_eq!(
        (away.phase, away.job.as_deref(), away.licence.as_deref()),
        (Phase::Starting, Some("job-1"), Some("demo"))
    );
    assert_eq!((away.seq, t.s.cloud.balance, t.due()), (1, Some(90), vec![At::Wait]));
}

#[test]
fn the_job_is_asked_with_the_offers_tier_credits_and_revision() {
    let mut t = Stage::new("asked");
    let offer = Offer { tier: 2, workers: 1, cards: 1, credits: 77, about_s: 1.0 };
    let id = add(&mut t.s, new("Hello"), draft_of("Hello"), &offer).unwrap();
    // The table that is shown now is not the one the price was agreed at.
    t.s.cloud.prices.as_mut().unwrap().rev = 5;
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    let _ = t.work(At::Step(id));
    let job = t.fake.jobs.borrow().first().unwrap().clone();
    assert_eq!((job.tier, job.credits, job.rev, job.parts), (2, 77, 4, vec![5]));
    assert_eq!((job.kind, job.model.as_str(), &job.r#ref), (JobKind::Speak, "zonos", &t.away(id).reference));
    assert_eq!(job.r#ref.len(), 36);
    let sizes: Vec<_> = job.files.iter().map(|file| (file.name.clone(), file.bytes)).collect();
    let recipe = t.away_folder(id).join("recipe.json").metadata().unwrap().len();
    assert_eq!(sizes, [("recipe.json".to_owned(), recipe), ("voice-0.mimvoice".to_owned(), 8)]);
}

#[test]
fn an_item_is_added_only_for_what_the_cloud_makes_now() {
    let mut t = Stage::new("add");
    let offer = Offer { tier: 0, workers: 1, cards: 1, credits: 1, about_s: 1.0 };
    let none = pack::Draft { recipe: Recipe { texts: vec![], ..draft_of("a").recipe }, ..draft_of("a") };
    assert!(add(&mut t.s, new("a"), none, &offer).is_none(), "no text");
    assert!(add(&mut t.s, new("a"), pack::speak(json!({ "text": "a" }), "auto"), &offer).is_none());
    let unread = pack::speak(json!({ "text": "a", "normox": true }), "zonos");
    assert!(add(&mut t.s, new("a"), unread, &offer).is_none(), "Normox was to read it here, and did not");
    assert!(super::super::offers(&t.s, JobKind::Speak, "auto", &[5]).is_empty());
    licence::demo(&mut t.s, true, false);
    assert!(super::super::offers(&t.s, JobKind::Speak, "zonos", &[5]).is_empty());
    assert!(add(&mut t.s, new("a"), draft_of("a"), &offer).is_none());
    assert!(t.s.queue.items.is_empty() && t.exports() == 0);
}

#[test]
fn a_text_too_long_to_be_one_file_is_not_sold() {
    let mut t = Stage::new("long");
    t.s.cloud.prices.as_mut().unwrap().rows.iter_mut().for_each(|row| row.max_units = u64::MAX);
    let offers = |t: &Stage, kind, parts: &[u64]| super::super::offers(&t.s, kind, "zonos", parts);
    assert!(!offers(&t, JobKind::Speak, &[50_000, 50_000, 49_999, 1]).is_empty());
    assert!(offers(&t, JobKind::Speak, &[50_000, 50_000, 49_999, 2]).is_empty());
    assert!(!offers(&t, JobKind::Speak, &[58_434, 1]).is_empty());
    assert!(offers(&t, JobKind::Speak, &[58_435, 1]).is_empty(), "each part is one WAV");
    assert!(offers(&t, JobKind::Speak, &[u64::MAX, 2]).is_empty());
    assert!(!offers(&t, JobKind::Book, &[149_999, 2]).is_empty(), "each chapter is a file of its own");
    let offer = offers(&t, JobKind::Speak, &[5]).remove(0);
    let long = format!("{}\n", "a".repeat(99)).repeat(1500);
    assert!(add(&mut t.s, new("a"), draft_of(&format!("{long}b")), &offer).is_none());
    assert!(t.s.queue.items.is_empty() && t.exports() == 0);
    assert!(add(&mut t.s, new("a"), draft_of(&long), &offer).is_some());
}

#[test]
fn a_refused_take_fails_the_item_and_spends_nothing() {
    for (refused, said) in [
        (Refused::NoCredits { balance: 3 }, "Not enough credits: you have 3."),
        (Refused::TooMany, "Three cloud jobs are running already. Wait until one ends, then send this again."),
        (Refused::Closed, "The cloud is closed for now."),
        (Refused::NoMachine, "The cloud is busy. Try again later."),
        (Refused::NotActive, "The licence is in use on another computer."),
        (Refused::NotALicence, "This computer does not hold the licence now."),
        (Refused::Unreachable("the server answered 400".into()), "Something went wrong with the cloud job."),
    ] {
        let mut t = Stage::new("refused");
        let id = t.add();
        t.pack(id);
        let balance = if matches!(refused, Refused::NoCredits { .. }) { 3 } else { 5_300 };
        t.fake.takes.borrow_mut().push_back(Err(refused));
        t.steps();
        t.later();
        assert_eq!(t.error(id), (Status::Failed, Some(said)));
        assert_eq!((t.log(), t.due()), (vec!["take".to_owned()], vec![]));
        assert_eq!((t.s.cloud.balance, t.away_folder(id).exists()), (Some(balance), false));
    }
}

#[test]
fn a_take_without_an_answer_is_asked_again_with_the_same_reference() {
    for refused in [offline(), Refused::Unreachable("the server answered 502".into()), Refused::Busy] {
        let mut t = Stage::new("unknown");
        let id = t.add();
        t.pack(id);
        t.run(At::Step(id));
        t.fake.takes.borrow_mut().extend([Err(refused), Ok(created())]);
        t.run(At::Step(id));
        assert_eq!((t.away(id).phase, t.due()), (Phase::Sending, vec![]));
        assert!(t.away(id).held.is_some());
        t.later();
        t.run(At::Step(id));
        let jobs = t.fake.jobs.borrow();
        assert_eq!((&jobs[0].r#ref, &jobs[0].files), (&jobs[1].r#ref, &jobs[1].files));
        assert_eq!((t.away(id).job.as_deref(), &t.away(id).held), (Some("job-1"), &None));
    }
}

#[test]
fn a_changed_price_asks_for_the_prices_again() {
    let mut t = Stage::new("price");
    let id = t.add();
    t.pack(id);
    let asked = t.s.cloud.asked;
    t.s.cloud.asking = true;
    t.fake.takes.borrow_mut().push_back(Err(Refused::PriceChanged));
    t.steps();
    assert_eq!(t.error(id), (Status::Failed, Some("The price changed. Choose again.")));
    assert_eq!((t.s.cloud.asked, t.s.cloud.prices.is_none()), (asked + 1, true));
    assert_eq!(toasts(&t), ["Not sent to the cloud, and it cost nothing. The price changed. Choose again."]);
}

#[test]
fn the_balance_is_asked_for_when_a_job_is_taken_and_when_it_ends_and_an_older_answer_is_dropped() {
    let ends = [State::Done, State::Failed, State::Cancelled];
    for (at, state) in ends.into_iter().enumerate() {
        let mut t = Stage::new(&format!("asks-balance-{at}"));
        let id = t.add();
        t.pack(id);
        t.run(At::Step(id));
        let (asked, turn) = (t.s.cloud.asked, t.s.cloud.turn);
        t.s.cloud.asking = true;
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        t.run(At::Step(id));
        let old = super::super::balance_of(5_300, &[]);
        super::super::told(&mut t.s, turn, "demo", wire::News::Balance(Ok(old)));
        assert_eq!((t.s.cloud.asked, t.s.cloud.balance), (asked + 1, Some(90)));
        assert_eq!(toasts(&t), ["Sent to the cloud. It is in the Queue. 1 credit"]);
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        t.hears(Ok(vec![view(State::Making, 2)]));
        assert_eq!(t.s.cloud.asked, asked + 1, "news of a running job asks nothing");
        let end = if state == State::Done { made(3) } else { view(state, 3) };
        t.hears(Ok(vec![View { balance: 100, ..end }]));
        assert_eq!((t.s.cloud.asked, t.s.cloud.balance), (asked + 2, Some(100)), "{state:?}");
        t.steps();
        assert_eq!(t.s.cloud.asked, asked + 2, "{state:?}");
        for why in [Refused::Busy, offline(), Refused::Closed] {
            t.s.cloud.asking = true;
            let turn = t.s.cloud.turn;
            super::super::told(&mut t.s, turn, "demo", wire::News::Balance(Err(why)));
            assert_eq!((t.s.cloud.balance, t.s.cloud.asking), (Some(100), false), "the job's answer told it");
        }
        super::super::refresh(&mut t.s);
        let turn = t.s.cloud.turn;
        super::super::told(&mut t.s, turn, "demo", wire::News::Balance(Err(Refused::Busy)));
        assert_eq!(t.s.cloud.balance, None, "the user's own question");
    }
}

#[test]
fn a_job_that_was_cancelled_before_it_was_taken_is_not_said_to_be_sent() {
    let mut t = Stage::new("cancelled-take");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    let answer = t.work(At::Step(id));
    cancel(&mut t.s, id);
    answer(&mut t.s);
    assert_eq!((t.away(id).job.is_some(), toasts(&t)), (true, vec![]));
}

#[test]
fn a_pack_with_a_file_that_is_too_large_is_never_taken() {
    let mut t = Stage::new("large");
    let id = t.add();
    let path = t.away_folder(id).join("voice-0.mimvoice");
    let files = vec![pack::File { name: "voice-0.mimvoice".into(), path, bytes: MAX_FILE + 1 }];
    packed(&mut t.s, id, Ok(pack::Pack { draft: draft_of("Hello"), files }));
    t.settle();
    assert_eq!(t.error(id), (Status::Failed, Some("This is too large for the cloud.")));
    assert!(t.due().is_empty());
}

#[test]
fn a_job_without_a_computer_counts_its_wait_down_until_the_next_view() {
    let (mut t, id) = Stage::started("line");
    let says = |t: &Stage| super::super::waiting(&t.s, t.item(id));
    let nothing_yet = "Waiting for a free graphics card · 1 credit is held until it starts";
    let starting = |wait_s, seq| Ok(vec![View { wait_s, ..view(State::Starting, seq) }]);
    let about =
        |n: u32| format!("Waiting for a free graphics card · about {n}\u{a0}min · 1 credit is held until it starts");
    assert_eq!(says(&t), nothing_yet);
    t.hears(starting(Some(720), 2));
    assert_eq!(says(&t), about(12));
    t.s.shell.now += 300.0;
    assert_eq!(says(&t), about(7));
    t.hears(Ok(vec![]));
    assert_eq!(says(&t), about(7), "no news");
    t.s.shell.now += 355.0;
    assert_eq!(says(&t), about(1));
    for later in [1.0, 1_000.0] {
        t.s.shell.now += later;
        assert_eq!(says(&t), nothing_yet);
    }
    t.hears(starting(Some(600), 3));
    assert_eq!(says(&t), about(10));
    t.hears(starting(Some(59), 4));
    assert_eq!(says(&t), nothing_yet);
}

#[test]
fn a_job_sent_while_no_card_was_free_says_the_usual_wait_until_it_starts() {
    let (mut t, id) = Stage::started("shortage");
    let says = |t: &Stage| crate::ui::queue::view::meta(&t.s, t.item(id));
    let sent = |supply, seq| Ok(vec![View { supply, charged: 0, ..view(State::Starting, seq) }]);
    let none = |usual_s| Some(Supply { workers: 0, usual_s });
    let waits = |wait: &str| format!("Waiting for a free graphics card · {wait}1 credit is held until it starts");
    assert!(says(&t).ends_with(&waits("")));
    t.hears(sent(none(None), 2));
    assert!(says(&t).ends_with(&waits("how long is not known · ")), "{}", says(&t));
    t.hears(sent(none(Some(740)), 3));
    let usually = waits("usually about 12\u{a0}min · ");
    assert!(says(&t).ends_with(&usually));
    t.s.shell.now += 1_200.0;
    assert!(says(&t).ends_with(&usually), "it is not counted down");
    let mut t = t.restarted();
    assert!(says(&t).ends_with(&waits("")));
    t.hears(sent(none(Some(740)), 3));
    assert!(says(&t).ends_with(&usually), "the first view after a restart");
    t.hears(sent(Some(Supply { workers: 1, usual_s: None }), 4));
    assert!(says(&t).ends_with(&waits("")));
    t.hears(sent(none(None), 5));
    t.hears(Ok(vec![view(State::Unknown, 6)]));
    assert!(says(&t).ends_with(" · Waiting for a free graphics card"), "it may have been charged: {}", says(&t));
    t.hears(Ok(vec![view(State::Making, 7)]));
    assert!(says(&t).ends_with(" · Making"));
}

#[test]
fn a_wait_counts_the_time_that_the_computer_slept() {
    let (mut t, id) = Stage::started("sleep");
    let about =
        |n: u32| format!("Waiting for a free graphics card · about {n}\u{a0}min · 1 credit is held until it starts");
    t.hears(Ok(vec![View { wait_s: Some(2_400), ..view(State::Starting, 2) }]));
    let mut says = |awake: f64, wall: f64| {
        t.s.shell.now += awake;
        let item = t.s.queue.get(id).unwrap().clone();
        t.s.cloud.desk.known(&item).ahead.as_mut().unwrap().wall -= wall;
        super::super::waiting(&t.s, &item)
    };
    assert_eq!(says(0.0, 1_800.0), about(10));
    assert_eq!(says(0.0, -9_000.0), about(40), "the clock was set back");
    assert_eq!(says(600.0, 0.0), about(30), "and the app's own clock goes on");
    assert_eq!(says(0.0, 90_000.0), "Waiting for a free graphics card · 1 credit is held until it starts");
}

#[test]
fn a_wait_above_a_day_is_no_count_of_hours() {
    let (mut t, id) = Stage::started("day");
    t.hears(Ok(vec![View { wait_s: Some(u32::MAX), ..view(State::Starting, 2) }]));
    let said = super::super::waiting(&t.s, t.item(id));
    assert_eq!(said, "Waiting for a free graphics card · more than a day · 1 credit is held until it starts");
}

#[test]
fn a_view_moves_the_bar_and_the_time_left() {
    let (mut t, id) = Stage::started("bar");
    t.hears(Ok(vec![View { pct: 0.4, about_s: Some(300.0), ..view(State::Making, 2) }]));
    let away = t.away(id);
    assert_eq!((away.phase, away.pct, away.about_s, away.seq), (Phase::Making, 0.4, Some(300.0), 2));
    t.hears(Ok(vec![View { pct: f32::NAN, about_s: Some(f32::NAN), ..view(State::Making, 3) }]));
    assert_eq!((t.away(id).pct, t.away(id).about_s), (0.4, None));
    t.hears(Ok(vec![]));
    assert_eq!((t.away(id).seq, t.due()), (3, vec![At::Wait]));
}

#[test]
fn results_are_fetched_once_each() {
    let (mut t, id) = Stage::started("once");
    let first = View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Making, 2) };
    t.hears(Ok(vec![first.clone()]));
    assert_eq!(t.away(id).phase, Phase::Fetching);
    t.steps();
    assert_eq!((t.away(id).phase, t.away(id).have.clone()), (Phase::Making, vec!["out-0000.wav".to_owned()]));
    t.hears(Ok(vec![View { seq: 3, ..first }]));
    t.steps();
    assert_eq!(t.count("get https://store/out-0000.wav"), 1);
}

#[test]
fn pages_are_asked_for_until_there_are_no_more() {
    let (mut t, id) = Stage::started("pages");
    let page = |names: &[&str], next, more| View {
        results: names.iter().map(|name| file(name, if name.ends_with("json") { SIDECAR } else { SOUND })).collect(),
        next,
        more,
        ..view(State::Done, 5)
    };
    t.hears(Ok(vec![page(&["out-0000.wav"], 1, true)]));
    t.steps();
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Wait]), "the job is not whole");
    t.hears(Ok(vec![page(&["out-0000.result.json"], 2, false)]));
    let asked = t.fake.seen.borrow().last().unwrap().clone();
    assert_eq!(asked, [Seen { job: "job-1".into(), seq: 5, after: 1 }]);
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn after_a_restore_of_the_server_the_results_are_listed_again_and_not_fetched_again() {
    let (mut t, id) = Stage::started("restore");
    let half = View { results: vec![file("out-0000.wav", SOUND)], next: 9, ..view(State::Making, 8) };
    t.hears(Ok(vec![half.clone()]));
    t.steps();
    t.hears(Ok(vec![View { next: 1, seq: 3, ..half }]));
    t.steps();
    assert_eq!(t.away(id).seq, 3);
    t.hears(Ok(vec![]));
    assert_eq!(t.fake.seen.borrow().last().unwrap()[0], Seen { job: "job-1".into(), seq: 3, after: 1 });
    t.hears(Ok(vec![made(4)]));
    t.steps();
    assert_eq!((t.item(id).status, t.count("get https://store/out-0000.wav")), (Status::Done, 1));
}

#[test]
fn a_job_in_a_state_of_a_newer_server_goes_on_and_its_results_are_fetched() {
    let (mut t, id) = Stage::started("newer");
    t.hears(Ok(vec![view(State::Unknown, 2)]));
    assert_eq!((t.away(id).phase, t.due()), (Phase::Starting, vec![At::Wait]));
    t.hears(Ok(vec![View { pct: 0.4, ..view(State::Making, 3) }]));
    t.hears(Ok(vec![View {
        results: vec![file("out-0000.wav", SOUND)],
        next: 1,
        pct: 0.4,
        ..view(State::Unknown, 4)
    }]));
    assert_eq!(t.away(id).phase, Phase::Fetching);
    t.steps();
    assert_eq!((t.away(id).phase, t.error(id)), (Phase::Making, (Status::Running, None)));
    assert_eq!((t.away(id).pct, cancellable(&t.s, id), t.due()), (0.4, true, vec![At::Wait]));
    t.hears(Ok(vec![made(5)]));
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn a_cancel_that_a_newer_server_answers_with_its_own_state_is_repeated() {
    let (mut t, id) = Stage::started("newer-cancel");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(view(State::Unknown, 2)));
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away(id).cancelling), (Status::Running, true));
    t.later();
    t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 3)));
    t.run(At::Word(id));
    assert_eq!(t.item(id).status, Status::Stopped);
}

#[test]
fn a_job_whose_results_cannot_be_stored_is_asked_about_last() {
    let (mut t, first) = Stage::started("stuck");
    let second = t.add();
    t.pack(second);
    t.fake.takes.borrow_mut().push_back(Ok(Created { job: "job-2".into(), ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(View { job: "job-2".into(), ..view(State::Starting, 1) }));
    t.steps();
    t.hears(Ok(vec![view(State::Starting, 1)]));
    let asked =
        |t: &Stage| t.fake.seen.borrow().last().unwrap().iter().map(|seen| seen.job.clone()).collect::<Vec<_>>();
    t.hears(Ok(vec![View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Making, 2) }]));
    assert_eq!(asked(&t), ["job-1", "job-2"]);
    t.fake.troubles.borrow_mut().push_back(Trouble::Unwritable);
    t.run(At::Step(first));
    // The first was asked before.
    t.hears(Ok(vec![]));
    t.hears(Ok(vec![]));
    assert_eq!(asked(&t), ["job-2", "job-1"]);
    t.later();
    t.steps();
    t.hears(Ok(vec![]));
    t.hears(Ok(vec![]));
    assert_eq!(asked(&t), ["job-1", "job-2"]);
}

#[test]
fn a_result_that_a_restored_server_no_longer_lists_is_not_waited_for() {
    let (mut t, id) = Stage::started("restore-lost");
    t.fake.troubles.borrow_mut().push_back(Trouble::Offline("no network"));
    t.hears(Ok(vec![View { results: vec![file("out-0000.wav", SOUND)], next: 9, ..view(State::Making, 8) }]));
    t.steps();
    t.hears(Ok(vec![view(State::Making, 3)]));
    t.later();
    assert_eq!((t.away(id).phase, t.away(id).seq, t.due()), (Phase::Making, 3, vec![At::Wait]));
}

#[test]
fn an_answer_that_another_one_overtook_is_dropped() {
    let (mut t, id) = Stage::started("overtaken");
    t.fake.waits.borrow_mut().push_back(Ok(vec![View { next: 2, ..view(State::Done, 6) }]));
    let late = t.work(At::Wait);
    follow::apply(&mut t.s, id, View { results: vec![], next: 1, more: true, ..view(State::Done, 6) });
    late(&mut t.s);
    t.settle();
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Wait]));
}

#[test]
fn a_finished_speak_job_lands_in_outputs_and_is_reported_received() {
    let (mut t, id) = Stage::started("done");
    t.hears(Ok(vec![made(2)]));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.steps();
    let names = t.outputs();
    let stem = names[0].strip_suffix(".result.json").unwrap().to_owned();
    assert_eq!((stem.len(), &names[1]), (17, &format!("{stem}.wav")));
    let item = t.item(id);
    let path = t.folder.dir().join("outputs").child(&names[1]).unwrap();
    assert_eq!((item.status, item.path.as_deref(), item.play.as_deref()), (Status::Done, Some(&*path), Some(&*path)));
    assert_eq!((item.duration_s, item.elapsed_s, item.personal), (3.5, Some(2.0), false));
    assert_eq!(item.made_by.as_deref(), Some("zonos"));
    let about: serde_json::Value =
        serde_json::from_slice(&std::fs::read(path.with_extension("result.json")).unwrap()).unwrap();
    assert_eq!((&about["voice_id"], &about["voice_name"]), (&json!("anna"), &json!("Anna")));
    assert!(!t.away_folder(id).exists() && t.away(id).unreported);
    assert_eq!(t.count("received"), 0, "only once the result is in place");
    t.run(At::Word(id));
    assert_eq!((t.count("received job-1"), t.away(id).unreported, t.due()), (1, false, vec![]));
}

#[test]
fn a_taken_name_gets_a_free_one() {
    let (mut t, id) = Stage::started("taken");
    let outputs = t.folder.dir().join("outputs");
    outputs.create_dir_all().unwrap();
    // The stamp is the time of the placing, so the next seconds are taken too.
    let now = chrono::Local::now();
    for ahead in 0..10 {
        let at = now + chrono::Duration::seconds(ahead);
        outputs.child(format!("{}-1.wav", at.format("%Y%m%d_%H%M%S"))).unwrap().write("here").unwrap();
    }
    t.hears(Ok(vec![made(2)]));
    t.steps();
    let path = t.item(id).path.clone().unwrap();
    assert!(path.file_stem().unwrap().to_str().unwrap().ends_with("-2"), "{path:?}");
    assert_eq!(t.outputs().len(), 12);
}

#[test]
fn received_is_told_again_when_it_was_not_heard_and_the_item_stays_done() {
    let (mut t, id) = Stage::started("told-again");
    t.hears(Ok(vec![made(2)]));
    t.steps();
    t.fake.received.borrow_mut().extend([Err(offline()), Ok(())]);
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away(id).unreported, t.due()), (Status::Done, true, vec![]));
    let mut t = {
        let fake = std::mem::take(&mut t.fake);
        let mut again = t.restarted();
        again.fake = fake;
        again
    };
    t.run(At::Word(id));
    assert_eq!((t.count("received"), t.away(id).unreported), (2, false));
}

#[test]
fn received_is_not_sent_while_a_file_is_missing() {
    let (mut t, id) = Stage::started("missing");
    t.hears(Ok(vec![made(2)]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.away_folder(id).join("out-0000.wav").write("short").unwrap();
    t.run(At::Step(id));
    assert_eq!((t.item(id).status, t.outputs().len(), t.count("received")), (Status::Running, 0, 0));
    t.hears(Ok(vec![made(2)]));
    t.steps();
    assert_eq!((t.item(id).status, t.count("get https://store/out-0000.wav")), (Status::Done, 2));

    let (mut t, id) = Stage::started("no-sidecar");
    t.hears(Ok(vec![View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Done, 2) }]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 2), "a paid sound is never deleted");
}

#[test]
fn a_failed_job_says_why_and_what_came_back() {
    for (code, said) in [
        ("timeout", "This took too long in the cloud."),
        ("missing_input", "A file for this job is missing."),
        ("not_started", "The cloud job was not started in time."),
        ("no_card", "No graphics card became free in time, so the job did not start."),
        ("something_new", "The cloud could not make this."),
    ] {
        let (mut t, id) = Stage::started("failed");
        let error = Some(Fault { code: code.into(), message: "An English sentence.".into() });
        t.hears(Ok(vec![View { error, returned: 10, balance: 100, ..view(State::Failed, 2) }]));
        assert_eq!(t.error(id), (Status::Failed, Some(said)));
        assert_eq!((t.away(id).returned, t.s.cloud.balance), (10, Some(100)));
        assert!(!t.away_folder(id).exists());
        t.fake.received.borrow_mut().push_back(Ok(()));
        t.run(At::Word(id));
        assert_eq!((t.log(), t.due()), (vec!["wait".into(), "received job-1".to_owned()], vec![]));
    }
}

#[test]
fn cancel_asks_the_server_and_the_item_ends_stopped() {
    let (mut t, id) = Stage::started("cancel");
    cancel(&mut t.s, id);
    assert_eq!((t.item(id).status, t.away(id).cancelling), (Status::Running, true));
    t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, balance: 100, ..view(State::Cancelled, 2) }));
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away(id).returned, t.count("cancel job-1")), (Status::Stopped, 10, 1));
    assert_eq!((t.s.cloud.balance, t.away_folder(id).exists()), (Some(100), false));
    let said = crate::ui::queue::view::meta(&t.s, t.item(id));
    assert!(said.ends_with("Stopped · Nothing was charged."), "{said}");
}

#[test]
fn an_item_that_the_server_never_heard_of_is_cancelled_at_once() {
    let mut t = Stage::new("cancel-packing");
    let id = t.add();
    cancel(&mut t.s, id);
    assert_eq!(t.item(id).status, Status::Stopped);
    t.pack(id);
    assert!(!t.away_folder(id).exists() && t.due().is_empty(), "the export made the folder again");
    assert!(t.log().is_empty());
}

#[test]
fn a_cancel_that_the_server_did_not_take_is_repeated() {
    for refused in [Refused::Busy, offline()] {
        let (mut t, id) = Stage::started("cancel-busy");
        cancel(&mut t.s, id);
        t.fake.views.borrow_mut().extend([Err(refused), Ok(view(State::Cancelled, 2))]);
        t.run(At::Word(id));
        assert_eq!((t.item(id).status, t.away(id).cancelling), (Status::Running, true));
        assert!(!t.due().contains(&At::Word(id)));
        t.later();
        t.run(At::Word(id));
        assert_eq!((t.item(id).status, t.count("cancel")), (Status::Stopped, 2));
    }
}

#[test]
fn cancel_stops_an_upload_and_the_item_ends_after_its_thread() {
    let mut t = Stage::new("cancel-upload");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.run(At::Step(id));
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 2)));
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away_folder(id).exists()), (Status::Running, true), "its files are still open");
    t.run(At::Step(id));
    assert_eq!((t.item(id).status, t.away_folder(id).exists(), t.count("put")), (Status::Stopped, false, 0));
}

#[test]
fn a_cancel_during_take_cancels_the_job_that_was_taken() {
    let mut t = Stage::new("cancel-take");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    cancel(&mut t.s, id);
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Step(id)]));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.run(At::Step(id));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 2)));
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.log()), (Status::Stopped, vec!["take".into(), "cancel job-1".to_owned()]));
}

#[test]
fn a_job_that_was_made_before_the_cancel_arrived_is_fetched() {
    let (mut t, id) = Stage::started("cancel-late");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(made(2)));
    t.run(At::Word(id));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 2));
}

#[test]
fn an_unreachable_server_holds_the_item_and_is_not_asked_again_at_once() {
    for (refused, said) in [
        (offline(), "The cloud cannot be reached. It will be asked again."),
        (
            Refused::Unreachable("the server answered 503".into()),
            "The cloud cannot be reached. It will be asked again.",
        ),
        (Refused::Busy, "The cloud is busy. It will be asked again."),
        (Refused::NotActive, "The licence is in use on another computer."),
    ] {
        let (mut t, id) = Stage::started("held");
        t.hears(Err(refused));
        t.settle();
        assert_eq!((t.item(id).status, t.away(id).phase), (Status::Running, Phase::Starting));
        assert_eq!((t.away(id).held.as_deref(), t.due()), (Some(said), vec![]));
        t.later();
        t.hears(Ok(vec![]));
        assert_eq!((&t.away(id).held, t.count("wait")), (&None, 2));
    }
}

#[test]
fn only_one_request_waits_at_a_time() {
    let (mut t, first) = Stage::started("one-wait");
    let second = t.add();
    t.pack(second);
    t.fake.takes.borrow_mut().push_back(Ok(Created { job: "job-2".into(), ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(View { job: "job-2".into(), ..view(State::Starting, 1) }));
    t.steps();
    assert_eq!(t.due(), [At::Wait]);
    t.hears(Ok(vec![]));
    assert_eq!(t.due(), [At::Wait]);
    t.hears(Ok(vec![View { job: "job-2".into(), pct: 0.5, ..view(State::Making, 2) }]));
    assert_eq!(t.fake.seen.borrow().iter().map(Vec::len).collect::<Vec<_>>(), [1, 2]);
    assert_eq!((t.away(first).phase, t.away(second).phase), (Phase::Starting, Phase::Making));
}

#[test]
fn an_item_that_was_packing_at_the_last_exit_is_packed_again_once() {
    let mut t = Stage::new("packing-exit");
    let id = t.add();
    t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
    let mut t = t.restarted();
    assert_eq!((t.exports(), pack::is_running(&t.s, id)), (1, true));
    t.settle();
    assert_eq!(t.exports(), 1, "the export is still running");
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    t.settle();
    assert_eq!(t.exports(), 2);
    t.pack(id);
    assert_eq!((t.away(id).phase, t.due()), (Phase::Sending, vec![At::Step(id)]));
}

#[test]
fn an_item_that_was_sending_at_the_last_exit_takes_its_job_again() {
    let mut t = Stage::new("sending-exit");
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.run(At::Step(id));
    t.fake.troubles.borrow_mut().push_back(Trouble::Offline("no network"));
    t.run(At::Step(id));
    let (reference, first) = (t.away(id).reference.clone(), t.fake.jobs.borrow()[0].files.clone());
    let mut t = t.restarted();
    assert_eq!((t.exports(), t.due()), (0, vec![At::Step(id)]));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.steps();
    let job = t.fake.jobs.borrow()[0].clone();
    assert_eq!((job.r#ref, job.files, t.count("put")), (reference, first, 2));
    assert_eq!(t.away(id).phase, Phase::Starting);
}

#[test]
fn a_file_of_an_earlier_run_is_checked_and_not_fetched_again() {
    let (mut t, id) = Stage::started("fetched-exit");
    t.hears(Ok(vec![made(2)]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.away_folder(id).join("out-0000.result.json").write("x".repeat(SIDECAR.len())).unwrap();
    let mut t = t.restarted();
    t.hears(Ok(vec![made(2)]));
    assert_eq!(t.fake.seen.borrow()[0][0], Seen { job: "job-1".into(), seq: 0, after: 0 }, "answered at once");
    t.steps();
    assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 1), "{:?}", t.log());
    assert_eq!(t.count("get https://store/out-0000.result.json"), 1);
}

#[test]
fn an_upload_that_broke_off_is_tried_once_more_with_new_links_and_then_held() {
    let mut t = Stage::new("ended");
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().extend([Ok(created()), Ok(created()), Ok(created())]);
    t.fake.troubles.borrow_mut().extend([Trouble::Ended, Trouble::LinkRefused]);
    t.steps();
    let put = "put https://store/recipe.json";
    assert_eq!(t.log(), ["take", put, "take", put]);
    assert_eq!((t.item(id).status, t.away(id).held.is_some(), t.due()), (Status::Running, true, vec![]));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.later();
    t.steps();
    assert_eq!((t.away(id).phase, &t.away(id).held), (Phase::Starting, &None));
}

#[test]
fn a_job_that_has_its_files_already_is_only_started() {
    let mut t = Stage::new("no-links");
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(Created { uploads: vec![], ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 3)));
    t.steps();
    assert_eq!((t.log(), t.away(id).phase), (vec!["take".into(), "start job-1".to_owned()], Phase::Making));
}

#[test]
fn a_result_whose_link_ran_out_is_listed_again_and_one_that_is_gone_fails() {
    let (mut t, id) = Stage::started("link");
    t.fake.troubles.borrow_mut().push_back(Trouble::LinkRefused);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    t.hears(Ok(vec![made(2)]));
    assert_eq!(t.fake.seen.borrow()[1][0], Seen { job: "job-1".into(), seq: 0, after: 0 });
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);

    let (mut t, id) = Stage::started("gone");
    t.fake.troubles.borrow_mut().extend([Trouble::Answered(404), Trouble::Answered(404)]);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    t.hears(Ok(vec![made(2)]));
    t.steps();
    let gone = "The cloud no longer has the result.";
    t.hears(Ok(vec![made(2)]));
    assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(gone)));
    assert_eq!((t.due(), t.away_folder(id).exists()), (vec![], true), "it was paid for");
    t.later();
    t.fake.troubles.borrow_mut().push_back(Trouble::Answered(404));
    t.steps();
    t.hears(Ok(vec![View { results: vec![], next: 0, ..made(2) }]));
    t.later();
    t.steps();
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Failed, Some(gone)), false));
}

#[test]
fn a_damaged_result_is_fetched_once_more_and_a_lost_connection_waits() {
    let (mut t, id) = Stage::started("damaged");
    t.fake.troubles.borrow_mut().extend([Trouble::NotTheFile, Trouble::NotTheFile]);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    t.hears(Ok(vec![made(2)]));
    let damaged = "The result arrived damaged.";
    assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(damaged)));
    assert_eq!((t.count("get"), t.due()), (2, vec![]));
    t.later();
    t.steps();
    assert_eq!((t.item(id).status, &t.away(id).held), (Status::Done, &None));

    for troubles in [[Trouble::NotTheFile, Trouble::NotTheFile], [Trouble::Answered(404), Trouble::Answered(404)]] {
        let (mut t, id) = Stage::started("damaged-early");
        t.fake.troubles.borrow_mut().extend(troubles);
        let early = View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Making, 2) };
        // An answer to a `wait` from before the results were listed again does not count.
        for _ in 0..3 {
            if !t.away(id).cancelling {
                t.hears(Ok(vec![early.clone()]));
                t.steps();
            }
        }
        assert!(t.away(id).cancelling && t.away(id).fault.is_some(), "a running job is given up");
    }

    for trouble in [Trouble::Offline("no network"), Trouble::Answered(503), Trouble::Unwritable, Trouble::Failed] {
        let (mut t, id) = Stage::started("waits");
        t.fake.troubles.borrow_mut().push_back(trouble);
        t.hears(Ok(vec![made(2)]));
        t.steps();
        assert_eq!((t.item(id).status, t.away(id).held.is_some(), t.due()), (Status::Running, true, vec![]));
        t.later();
        t.steps();
        assert_eq!(t.item(id).status, Status::Done);
    }
}

#[test]
fn a_result_with_a_name_that_is_a_path_is_never_written() {
    let (mut t, id) = Stage::started("path");
    let results = vec![file("../out-0000.wav", SOUND)];
    t.hears(Ok(vec![View { results, next: 1, ..view(State::Making, 2) }]));
    assert_eq!((t.count("get"), t.away(id).cancelling), (0, true));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 3)));
    t.run(At::Word(id));
    assert_eq!(t.error(id), (Status::Failed, Some("Something went wrong with the cloud job.")));
}

#[test]
fn an_answer_for_another_item_changes_nothing() {
    let change: [fn(&mut AppState, u64); 3] = [
        |s, id| s.queue.items.retain(|item| item.id != id),
        |s, id| {
            s.queue.stopped(id);
            s.queue.make_here(id);
        },
        |s, id| s.queue.away_mut(id, |away| (away.reference, away.job) = ("another".into(), None)),
    ];
    for change in change {
        let mut t = Stage::new("another");
        let id = t.add();
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        let answer = t.work(At::Step(id));
        change(&mut t.s, id);
        let before = t.s.queue.items.clone();
        answer(&mut t.s);
        assert_eq!((&t.s.queue.items, t.s.cloud.balance), (&before, Some(5_300)));
    }
}

#[test]
fn an_answer_from_before_the_data_folder_changed_is_dropped() {
    let mut t = Stage::new("moved");
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    let answer = t.work(At::Step(id));
    t.s.shell.data_dir = t.folder.dir().join("elsewhere");
    t.settle();
    answer(&mut t.s);
    assert_eq!(t.away(id).job, None);
}

#[test]
fn a_job_is_taken_only_while_it_may_be_made_and_sold() {
    let mut t = Stage::new("personal");
    let id = t.add();
    licence::demo(&mut t.s, true, false);
    t.pack(id);
    assert_eq!(t.error(id), (Status::Failed, Some("The cloud works in Commercial mode only.")));
    assert!(t.due().is_empty());

    type Change = fn(&mut VoiceInfo);
    let voice: [(Change, &str); 3] = [
        (|v| v.not_commercial = true, "Choose another voice: this one is for personal use only."),
        (
            |v| v.origin_unknown = true,
            "Mimvox does not know whether a model made this voice. Answer the question about it, then try again.",
        ),
        (|v| v.id = "gone".into(), "That voice could not be found. Pick another one."),
    ];
    for (change, said) in voice {
        let mut t = Stage::new("unsold");
        let id = t.add();
        change(&mut t.s.shell.voices[0]);
        t.pack(id);
        assert_eq!((t.error(id), t.due()), ((Status::Failed, Some(said)), vec![]));
    }
}

#[test]
fn a_job_that_was_taken_is_followed_and_fetched_in_personal_mode() {
    let (mut t, id) = Stage::started("paid");
    licence::demo(&mut t.s, true, false);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    assert_eq!((t.item(id).status, t.item(id).personal), (Status::Done, false));
}

#[test]
fn a_job_of_another_licence_is_held_until_its_own_is_back() {
    let (mut t, id) = Stage::started("licence");
    t.hears(Ok(vec![]));
    t.s.queue.away_mut(id, |away| away.licence = Some("before".into()));
    t.hears(Ok(vec![]));
    t.settle();
    assert_eq!((t.away(id).held.as_deref(), t.due()), (Some("This computer does not hold the licence now."), vec![]));
    t.s.queue.away_mut(id, |away| away.licence = Some("demo".into()));
    t.settle();
    t.hears(Ok(vec![]));
    assert_eq!(t.away(id).held, None);
}

#[test]
fn a_folder_that_cannot_be_made_fails_the_item_at_the_second_try() {
    let mut t = Stage::new("read-only");
    t.folder.dir().join("away").write("a file where the folder goes").unwrap();
    let id = t.add();
    assert_eq!((t.item(id).status, t.away(id).phase), (Status::Running, Phase::Packing));
    t.settle();
    assert_eq!(t.item(id).status, Status::Running, "not at once");
    t.later();
    assert_eq!(t.error(id), (Status::Failed, Some("The voice could not be saved to a file.")));
}

#[test]
fn sending_and_fetching_keep_the_computer_awake_and_making_does_not() {
    let mut t = Stage::new("awake");
    let id = t.add();
    assert!(!t.s.shell.work.is_away(), "packing is the engine's work");
    t.pack(id);
    assert!(t.s.shell.work.is_away());
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 1)));
    t.steps();
    assert!(!t.s.shell.work.is_away());
    t.fake.troubles.borrow_mut().push_back(Trouble::Offline("no network"));
    t.hears(Ok(vec![made(2)]));
    assert!(t.s.shell.work.is_away());
    t.steps();
    assert!(!t.s.shell.work.is_away(), "a held item moves nothing");
}

#[test]
fn a_transfer_moves_the_bar_only_of_its_own_phase() {
    let (mut t, id) = Stage::started("transfer");
    assert!(!moved(&mut t.s, id, 0.5));
    t.hears(Ok(vec![made(2)]));
    assert!(moved(&mut t.s, id, 0.5) && !moved(&mut t.s, id, 0.501));
    assert_eq!(t.away(id).pct, 0.5);
}

#[test]
fn a_scripted_run_asks_no_server() {
    let mut t = Stage::new("scripted");
    t.s.cloud.desk.due = None;
    let id = t.add();
    t.pack(id);
    t.settle();
    cancel(&mut t.s, id);
    assert!(t.s.shell.scripted() && t.log().is_empty());
    assert_eq!((t.item(id).status, &t.away(id).job), (Status::Stopped, &None));
}

#[test]
fn nothing_touches_the_files_while_the_data_folder_moves() {
    let mut t = Stage::new("relocate");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.run(At::Step(id));
    crate::ui::relocate::scene_confirm(&mut t.s);
    t.s.shell.data_dir = t.folder.dir();
    t.settle();
    t.run(At::Step(id));
    assert_eq!(t.count("put"), 0, "the upload was stopped");
    t.later();
    assert_eq!((t.item(id).status, t.due(), t.away_folder(id).exists()), (Status::Running, vec![], true));
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 2)));
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away_folder(id).exists()), (Status::Running, true));
    t.s.relocate = Default::default();
    t.settle();
    assert_eq!((t.item(id).status, t.away_folder(id).exists()), (Status::Stopped, false));
}

#[test]
fn the_engines_messages_and_each_event_reach_the_items() {
    let mut t = Stage::new("shell");
    let id = t.add();
    t.away_folder(id).join("voice-0.mimvoice").write("PK voice").unwrap();
    let request = t.s.shell.asked.as_ref().unwrap().len() as u64;
    shell::engine_says(&mut t.s, &EngineMsg::Response { id: request, result: Ok(json!({})) });
    assert_eq!((t.away(id).phase, t.due()), (Phase::Packing, vec![At::Step(id)]));
    let packed = t.work(At::Step(id));
    packed(&mut t.s);
    assert_eq!((t.away(id).phase, t.due()), (Phase::Sending, vec![]));
    let env = rune::runtime::Env::new(true, 1.0);
    let fonts = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
    let mut rt = rune::runtime::Runtime::with_text(t.s, crate::ui::view, (1040.0, 900.0), env, fonts);
    rt.update(|s, tx| {
        shell::settle(s, tx);
        assert_eq!(s.cloud.desk.due.as_ref().unwrap().iter().map(|(at, _)| *at).collect::<Vec<_>>(), [At::Step(id)]);
    });
}

#[test]
fn an_item_waits_while_commercial_mode_comes_back_by_itself() {
    let mut t = Stage::new("wish");
    let id = t.add();
    licence::demo_wished(&mut t.s, true);
    t.pack(id);
    let said = "Commercial mode is off until the server confirms your licence for this computer.";
    assert_eq!((t.item(id).status, t.away(id).held.as_deref(), t.due()), (Status::Running, Some(said), vec![]));
    licence::demo_wished(&mut t.s, false);
    t.settle();
    assert_eq!(t.due(), [At::Step(id)]);
}

/// Runs what is left to do for a job that is done, to the server's last word.
fn ends_done(t: &mut Stage, id: u64) {
    t.steps();
    assert_eq!((t.error(id), t.outputs().len(), t.away(id).cancelling), ((Status::Done, None), 2, false));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    assert_eq!((t.count("received"), t.away(id).unreported), (1, false));
}

#[test]
fn a_job_that_is_done_before_its_cancel_is_taken_is_fetched() {
    for refused in [offline(), Refused::Busy] {
        let (mut t, id) = Stage::started("late-cancel");
        cancel(&mut t.s, id);
        t.fake.views.borrow_mut().extend([Err(refused), Ok(made(2))]);
        t.run(At::Word(id));
        t.hears(Ok(vec![made(2)]));
        t.later();
        ends_done(&mut t, id);
        assert_eq!(t.count("cancel"), 1);
    }
}

#[test]
fn a_job_that_ends_while_its_cancel_is_on_the_way_is_fetched() {
    let (mut t, id) = Stage::started("crossed-cancel");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(made(2)));
    let answer = t.work(At::Word(id));
    t.hears(Ok(vec![made(2)]));
    answer(&mut t.s);
    t.settle();
    ends_done(&mut t, id);
}

#[test]
fn a_saved_cancel_of_a_job_that_is_done_fetches_it_in_either_order() {
    for first in [|_: u64| At::Wait, At::Word] {
        let (mut t, id) = Stage::started("saved-cancel");
        t.hears(Ok(vec![view(State::Making, 2)]));
        cancel(&mut t.s, id);
        let mut t = t.restarted();
        assert!(t.away(id).cancelling);
        t.fake.views.borrow_mut().push_back(Ok(made(3)));
        t.fake.waits.borrow_mut().push_back(Ok(vec![made(3)]));
        t.run(first(id));
        for at in [At::Wait, At::Word(id)] {
            if t.due().contains(&at) {
                t.run(at);
            }
        }
        ends_done(&mut t, id);
    }
}

#[test]
fn cancel_does_nothing_once_the_job_is_known_done() {
    let (mut t, id) = Stage::started("done-cancel");
    assert!(cancellable(&t.s, id));
    t.hears(Ok(vec![made(2)]));
    assert!(!cancellable(&t.s, id));
    cancel(&mut t.s, id);
    assert_eq!((t.away(id).cancelling, t.due()), (false, vec![At::Step(id)]));
    ends_done(&mut t, id);
    assert!(!cancellable(&t.s, id));
}

#[test]
fn a_job_cancelled_before_it_was_done_ends_stopped_with_its_credits_back() {
    let (mut t, id) = Stage::started("early-cancel");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Err(Refused::Busy));
    t.run(At::Word(id));
    t.hears(Ok(vec![View { returned: 10, balance: 100, ..view(State::Cancelled, 2) }]));
    assert_eq!((t.error(id), t.away(id).returned), ((Status::Stopped, None), 10));
    assert_eq!((t.count("get"), t.outputs().len(), cancellable(&t.s, id)), (0, 0, false));
}

#[test]
fn received_waits_for_a_save_that_holds_the_end() {
    let (mut t, id) = Stage::started("unsaved");
    t.hears(Ok(vec![made(2)]));
    t.is_disk_full = true;
    t.steps();
    t.later();
    assert_eq!((t.item(id).status, t.due()), (Status::Done, vec![]));
    t.is_disk_full = false;
    t.settle();
    assert_eq!(t.due(), [At::Word(id)]);
}

#[test]
fn a_result_that_was_placed_and_not_saved_is_found_again_after_a_crash() {
    let (mut t, id) = Stage::started("crash");
    t.hears(Ok(vec![made(2)]));
    t.is_disk_full = true;
    t.steps();
    assert_eq!((t.count("received"), t.due()), (0, vec![]));
    let mut t = t.crashed();
    assert_eq!(t.item(id).status, Status::Running);
    t.hears(Ok(vec![made(2)]));
    t.is_disk_full = true;
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len(), t.due()), (Status::Done, 2, vec![]));
    assert_eq!(t.count("get"), 0, "it is not fetched again");
    t.is_disk_full = false;
    t.settle();
    assert_eq!(t.due(), [At::Word(id)]);
}

const HERE_NO_MORE: &str = "This computer does not hold the licence now.";
const GOES_ON: &str = "This job belongs to another licence. It goes on in the cloud.";
const MAY_HAVE_IT: &str = "This job was sent with another licence. The cloud may have it and hold its credits.";

fn another_licence(t: &mut Stage) {
    licence::demo_replaced(&mut t.s, "new");
    t.fake.disk.replace("new".into());
    t.settle();
}

#[test]
fn the_licence_that_pays_is_saved_before_the_job_is_asked_for() {
    let mut t = Stage::new("payer");
    let id = t.add();
    t.pack(id);
    assert_eq!((t.log().len(), &t.saved[0]["away"]["licence"]), (0, &json!("demo")));
}

#[test]
fn a_new_licence_on_disk_is_never_asked_about_the_jobs_of_the_one_before() {
    let asks_nothing = |t: &Stage| assert!(!t.fake.asked_as.borrow().contains(&"new".to_owned()), "{:?}", t.log());

    let mut t = Stage::new("window-take");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.disk.replace("new".into());
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.run(At::Step(id));
    asks_nothing(&t);
    assert_eq!((t.item(id).status, t.away(id).held.as_deref()), (Status::Running, Some(HERE_NO_MORE)));

    let (mut t, id) = Stage::started("window-wait");
    t.fake.disk.replace("new".into());
    t.hears(Ok(vec![]));
    asks_nothing(&t);
    assert_eq!((t.away(id).held.as_deref(), t.due()), (Some(HERE_NO_MORE), vec![]));

    let (mut t, id) = Stage::started("window-cancel");
    t.fake.disk.replace("new".into());
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Err(Refused::NotFound));
    t.run(At::Word(id));
    asks_nothing(&t);
    assert_eq!((t.error(id), t.away(id).returned), ((Status::Stopped, Some(GOES_ON)), 0));
}

#[test]
fn a_lost_answer_to_take_is_never_asked_for_with_another_licence() {
    let mut t = Stage::new("lost-take");
    let id = t.add();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Err(offline()));
    t.run(At::Step(id));
    another_licence(&mut t);
    t.later();
    assert_eq!((t.due(), t.away(id).held.as_deref()), (vec![], Some(HERE_NO_MORE)));
    cancel(&mut t.s, id);
    t.settle();
    assert_eq!((t.count("take"), t.error(id)), (1, (Status::Stopped, Some(MAY_HAVE_IT))));

    let mut t = Stage::new("never-asked");
    let id = t.add();
    another_licence(&mut t);
    cancel(&mut t.s, id);
    t.settle();
    assert_eq!((t.count("take"), t.error(id)), (0, (Status::Stopped, None)));
}

#[test]
fn a_cancel_of_another_licences_job_says_that_it_goes_on() {
    let (mut t, id) = Stage::started("foreign-cancel");
    another_licence(&mut t);
    cancel(&mut t.s, id);
    t.settle();
    assert_eq!((t.error(id), t.count("cancel")), ((Status::Stopped, Some(GOES_ON)), 0));
}

#[test]
fn a_job_that_the_server_no_longer_knows_fails() {
    let (t, id) = Stage::started("unknown-job");
    let mut t = t.restarted();
    for _ in 0..3 {
        if t.due().contains(&At::Wait) {
            t.hears(Ok(vec![]));
            t.steps();
        }
    }
    assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")));
    assert_eq!((t.count("wait"), t.away(id).unreported), (2, false));
}

#[test]
fn more_jobs_than_one_wait_takes_are_asked_about_in_turn() {
    let (mut t, first) = Stage::started("many");
    let item = t.item(first).clone();
    for n in 1..60 {
        t.s.queue.items.push(Item { id: first + n, ..item.clone() });
        t.s.queue.away_mut(first + n, |away| {
            (away.job, away.reference) = (Some(format!("job-of-{n}")), format!("ref-{n}"));
        });
    }
    let mut t = t.restarted();
    let mut asked = std::collections::HashSet::new();
    for _ in 0..2 {
        t.fake.waits.borrow_mut().push_back(Err(offline()));
        t.s.shell.now += 5.0;
        t.run(At::Wait);
        let seen = t.fake.seen.borrow().last().unwrap().iter().map(|seen| seen.job.clone()).collect::<Vec<_>>();
        assert_eq!(seen.len(), 50);
        asked.extend(seen);
        t.later();
    }
    assert_eq!(asked.len(), 60);
}

#[test]
fn a_job_that_is_only_beyond_the_page_is_not_given_up() {
    let (mut t, first) = Stage::started("beyond");
    let second = t.add();
    t.pack(second);
    t.fake.takes.borrow_mut().push_back(Ok(Created { job: "job-2".into(), ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(View { job: "job-2".into(), ..view(State::Starting, 1) }));
    t.steps();
    let mut t = t.restarted();
    t.hears(Ok(vec![View { more: true, next: 1, ..view(State::Making, 2) }]));
    assert_eq!((t.item(first).status, t.item(second).status), (Status::Running, Status::Running));
    t.hears(Ok(vec![view(State::Making, 3)]));
    t.steps();
    assert_eq!((t.item(first).status, t.item(second).status), (Status::Running, Status::Failed));
}

#[test]
fn a_fetched_file_that_is_removed_each_time_is_not_fetched_without_end() {
    let (mut t, id) = Stage::started("removed");
    for _ in 0..2 {
        t.hears(Ok(vec![made(2)]));
        t.run(At::Step(id));
        t.run(At::Step(id));
        t.away_folder(id).join("out-0000.wav").remove_file().unwrap();
        t.run(At::Step(id));
    }
    let fetched = t.count("get");
    t.hears(Ok(vec![made(2)]));
    assert_eq!((t.due(), t.count("get"), t.away(id).held.is_some()), (vec![], fetched, true));
    t.later();
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn an_empty_answer_that_comes_at_once_is_not_asked_for_again_at_once() {
    let (t, id) = Stage::started("empty");
    let mut t = t.restarted();
    t.fake.waits.borrow_mut().push_back(Ok(vec![]));
    t.run(At::Wait);
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]));
    t.later();
    assert_eq!(t.due(), [At::Wait]);
}

#[test]
fn a_wait_that_the_server_does_not_take_is_an_internal_fault() {
    let (mut t, id) = Stage::started("malformed");
    t.hears(Err(Refused::Unreachable("the server answered 400".into())));
    assert_eq!(t.away(id).held.as_deref(), Some("Something went wrong with the cloud job."));
    assert!(t.due().is_empty() && t.item(id).status == Status::Running);
    t.later();
    assert_eq!(t.due(), [At::Wait]);
}

#[test]
fn received_is_kept_until_this_computer_holds_the_licence_again() {
    for refused in [Refused::NotActive, Refused::NotALicence] {
        let (mut t, id) = Stage::started("unheard");
        t.hears(Ok(vec![made(2)]));
        t.steps();
        t.fake.received.borrow_mut().push_back(Err(refused));
        t.run(At::Word(id));
        assert_eq!((t.away(id).unreported, &t.away(id).held, t.due()), (true, &None, vec![]));
        another_licence(&mut t);
        t.later();
        assert_eq!((t.away(id).unreported, &t.away(id).held, t.due()), (true, &None, vec![]));
        licence::demo_replaced(&mut t.s, "demo");
        t.settle();
        assert_eq!(t.due(), [At::Word(id)]);
    }
}

#[test]
fn the_data_folder_does_not_move_while_a_file_is_sent_or_fetched() {
    let target = Folder::new("cloud-move-target");
    let blocked = |t: &Stage| crate::ui::relocate::blocked(&t.s, &target.dir()).is_some();
    let (mut t, id) = Stage::started("mover");
    assert!(!blocked(&t), "making moves no file here");
    t.hears(Ok(vec![made(2)]));
    assert!(blocked(&t));
    t.s.queue.items.clear();
    t.settle();
    assert!(blocked(&t), "the thread outlives its item");
    let _ = t.work(At::Step(id));
    t.settle();
    assert!(!blocked(&t));
}

#[test]
fn a_new_link_for_an_upload_is_not_the_second_try_of_a_result() {
    let mut t = Stage::new("two-tries");
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().extend([Ok(created()), Ok(Created { uploads: vec![], ..created() })]);
    t.fake.troubles.borrow_mut().push_back(Trouble::Ended);
    t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 1)));
    t.steps();
    t.fake.troubles.borrow_mut().push_back(Trouble::Answered(404));
    t.hears(Ok(vec![made(2)]));
    t.steps();
    assert_eq!(t.error(id), (Status::Running, None));
    t.hears(Ok(vec![made(2)]));
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn an_item_that_waits_for_the_engine_says_so() {
    let starting = || EngineStatus::Starting { since: 0.0 };
    let stopped = || EngineStatus::Stopped { code: None, detail: Default::default() };
    let down = "The voice engine is not running: press the status at the top right, then Retry.";
    for (engine, said) in [(starting(), "Waiting for the engine to start…"), (stopped(), down)] {
        let mut t = Stage::new("engine");
        let id = t.add();
        on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
        t.s.shell.set_engine(engine);
        t.settle();
        assert_eq!((t.away(id).phase, t.away(id).held.as_deref()), (Phase::Packing, Some(said)));
        t.s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        t.settle();
        assert_eq!((&t.away(id).held, t.exports()), (&None, 2));

        t.pack(id);
        let mut t = t.restarted();
        t.s.shell.voices.clear();
        t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        t.s.cloud.desk.due = Some(Vec::new());
        t.s.cloud.desk.forget(id);
        t.settle();
        assert_eq!(t.away(id).held.as_deref(), Some("Waiting for the engine to start…"));
    }
}

/// Two items of a run that begins with one failed `wait`; the first's cancel came too late.
fn restarted_with_two(name: &str) -> (Stage, u64, u64) {
    let (mut t, first) = Stage::started(name);
    let second = t.add();
    t.pack(second);
    t.fake.takes.borrow_mut().push_back(Ok(Created { job: "job-2".into(), ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(View { job: "job-2".into(), ..view(State::Starting, 1) }));
    t.steps();
    t.hears(Ok(vec![View { results: vec![file("out-0000.wav", SOUND)], next: 1, ..view(State::Making, 2) }]));
    (t.restarted(), first, second)
}

#[test]
fn a_job_that_the_last_wait_left_out_is_not_given_up() {
    let (mut t, first, second) = restarted_with_two("left-out");
    t.hears(Err(offline()));
    cancel(&mut t.s, first);
    t.fake.views.borrow_mut().push_back(Ok(View { seq: 2, next: 0, ..made(2) }));
    t.run(At::Word(first));
    t.later();
    // The first is being fetched, so this one asks about the second alone.
    t.fake.waits.borrow_mut().push_back(Ok(vec![View { job: "job-2".into(), ..view(State::Making, 2) }]));
    t.s.shell.now += 5.0;
    let answer = t.work(At::Wait);
    assert_eq!(
        t.fake.seen.borrow().last().unwrap().iter().map(|seen| seen.job.as_str()).collect::<Vec<_>>(),
        ["job-2"]
    );
    t.fake.troubles.borrow_mut().push_back(Trouble::LinkRefused);
    t.run(At::Step(first));
    answer(&mut t.s);
    t.settle();
    assert_eq!((t.error(first), t.item(second).status), ((Status::Running, None), Status::Running));
    t.hears(Ok(vec![made(2)]));
    t.steps();
    assert_eq!(t.item(first).status, Status::Done);
}

#[test]
fn a_job_that_moved_on_since_it_was_asked_about_is_not_given_up() {
    let (t, id) = Stage::started("moved-on");
    let mut t = t.restarted();
    t.fake.waits.borrow_mut().push_back(Ok(vec![]));
    t.s.shell.now += 5.0;
    let answer = t.work(At::Wait);
    follow::apply(&mut t.s, id, View { next: 1, ..view(State::Making, 2) });
    known(&mut t.s, id).unwrap().list_again();
    answer(&mut t.s);
    assert_eq!(t.error(id), (Status::Running, None));
}

#[test]
fn a_job_that_is_being_cancelled_is_not_given_up_as_unknown() {
    let (t, id) = Stage::started("unknown-cancel");
    let mut t = t.restarted();
    cancel(&mut t.s, id);
    t.hears(Ok(vec![]));
    assert_eq!((t.error(id), t.away(id).cancelling), ((Status::Running, None), true), "the cancel's answer ends it");
    t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
    t.run(At::Word(id));
    assert_eq!((t.error(id), t.away(id).returned), ((Status::Stopped, None), 10));
}

#[test]
fn a_late_refusal_of_a_cancel_does_not_stop_a_job_that_is_done() {
    for refused in [Refused::NotFound, Refused::Revoked, offline()] {
        let (mut t, id) = Stage::started("late-refusal");
        cancel(&mut t.s, id);
        t.fake.views.borrow_mut().push_back(Err(refused));
        let answer = t.work(At::Word(id));
        t.hears(Ok(vec![made(2)]));
        answer(&mut t.s);
        t.settle();
        assert_eq!(&t.away(id).held, &None);
        ends_done(&mut t, id);
    }
}

/// The keys and texts of the item's row in the Queue tab.
fn row_of(t: &mut Stage, id: u64) -> (Vec<String>, Vec<String>) {
    row_after(t, id, &[])
}

/// The same after clicks on these keys.
fn row_after(t: &mut Stage, id: u64, clicks: &[&str]) -> (Vec<String>, Vec<String>) {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    t.s.settings.open = false;
    t.s.screen = crate::state::Screen::Queue;
    let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
    let env = rune::runtime::Env::new(true, 1.0);
    let state = std::mem::take(&mut t.s);
    let mut rt = rune::runtime::Runtime::with_text(state, crate::ui::view, (1320.0, 820.0), env, text);
    rt.frame(0.1);
    for key in clicks {
        rt.click(key);
        rt.frame(0.6);
        rt.frame(0.1);
    }
    let row = format!("queue-item-{id}");
    let its: Vec<_> = rt.elements().into_iter().filter(|e| e.path.split('/').any(|key| key == row)).collect();
    t.s = std::mem::take(&mut rt.state);
    (its.iter().filter_map(|e| e.key.clone()).collect(), its.into_iter().filter_map(|e| e.text).collect())
}

#[test]
fn the_row_of_a_job_that_is_done_has_no_cancel_while_its_result_is_fetched() {
    let (mut t, id) = Stage::started("row-done");
    let cancel = format!("queue-cloud-cancel-{id}");
    assert!(row_of(&mut t, id).0.contains(&cancel));
    t.hears(Ok(vec![made(2)]));
    assert_eq!((t.item(id).status, t.away(id).phase), (Status::Running, Phase::Fetching));
    let keys = row_of(&mut t, id).0;
    assert!(keys.contains(&format!("queue-cloud-bar-{id}")) && !keys.contains(&cancel), "{keys:?}");
}

#[test]
fn the_row_of_a_job_the_app_gave_up_says_why() {
    let (mut t, id) = Stage::started("row-fault");
    let bad = View { results: vec![file("../a.wav", SOUND)], ..view(State::Making, 2) };
    t.hears(Ok(vec![bad]));
    assert!(t.away(id).cancelling && t.away(id).fault.is_some());
    let said = row_of(&mut t, id).1;
    assert!(said.iter().any(|s| s.ends_with(" · Something went wrong with the cloud job.")), "{said:?}");
}
