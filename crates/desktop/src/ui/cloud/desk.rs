//! What the cloud's items do off the UI thread, and what is known of them in this run only.

use super::wire::{self, Trouble};
use crate::engine::path::FullPath;
use crate::state::AppState;
use crate::ui::away::pack;
use crate::ui::away::shelf::Count;
use crate::ui::events::Latest;
use crate::ui::queue::Item;
use crate::ui::{history, licence, shell};
use mimvox_licence::cloud::client::{self, Refused};
use mimvox_licence::cloud::{Created, Link, Made, NewJob, Proof, Seen, State, Supply, View};
use std::cell::Cell;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::io;
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

/// Seconds after a failed request before the next one.
pub(super) const LATER: f64 = 30.0;

/// Not a part of the state, which is a new one after `shell::start_again`: an answer from before it can still come.
static TICKETS: AtomicU64 = AtomicU64::new(0);

pub(super) trait Cloud {
    /// The licence's id and the proof of it.
    fn proof(&self) -> Result<(String, Proof), Refused>;
    fn take(&self, job: &NewJob) -> Result<Created, Refused>;
    fn start(&self, proof: &Proof, job: &str) -> Result<View, Refused>;
    fn wait(&self, proof: &Proof, seen: &[Seen]) -> Result<Vec<View>, Refused>;
    fn cancel(&self, proof: &Proof, job: &str) -> Result<View, Refused>;
    fn received(&self, proof: &Proof, job: &str) -> Result<(), Refused>;
    fn put(&self, url: &str, file: &Path, sent: &dyn Fn(u64) -> bool) -> Result<(), Trouble>;
    fn get(&self, made: &Made, dest: &Path, got: &dyn Fn(u64) -> bool) -> Result<(), Trouble>;
    fn is_whole(&self, made: &Made, file: &Path) -> io::Result<bool>;
}

/// Why a request about a job came to nothing.
#[derive(Debug)]
pub(super) enum Unheard {
    /// Not sent: the licence on this computer is not the one that pays for the job.
    AnotherLicence,
    Refused(Refused),
}

impl From<Refused> for Unheard {
    fn from(why: Refused) -> Self {
        Unheard::Refused(why)
    }
}

/// The proof for a request about a job of `licence`. A new licence's file is there before the window goes over to it,
/// and the server would sell that licence the job a second time.
pub(super) fn proof_of(cloud: &dyn Cloud, licence: &str) -> Result<Proof, Unheard> {
    let (id, proof) = cloud.proof()?;
    if id == licence { Ok(proof) } else { Err(Unheard::AnotherLicence) }
}

struct Server(licence::Link);

impl Cloud for Server {
    fn proof(&self) -> Result<(String, Proof), Refused> {
        client::proof(&self.0.store()).ok_or(Refused::NotALicence)
    }

    fn take(&self, job: &NewJob) -> Result<Created, Refused> {
        wire::take(&self.0.server, job)
    }

    fn start(&self, proof: &Proof, job: &str) -> Result<View, Refused> {
        wire::start(&self.0.server, proof, job)
    }

    fn wait(&self, proof: &Proof, seen: &[Seen]) -> Result<Vec<View>, Refused> {
        wire::wait(&self.0.server, proof, seen)
    }

    fn cancel(&self, proof: &Proof, job: &str) -> Result<View, Refused> {
        wire::cancel(&self.0.server, proof, job)
    }

    fn received(&self, proof: &Proof, job: &str) -> Result<(), Refused> {
        wire::received(&self.0.server, proof, job)
    }

    fn put(&self, url: &str, file: &Path, sent: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
        wire::put(url, file, sent)
    }

    fn get(&self, made: &Made, dest: &Path, got: &dyn Fn(u64) -> bool) -> Result<(), Trouble> {
        wire::get(&made.url, dest, made.bytes, &made.sha256, got)
    }

    fn is_whole(&self, made: &Made, file: &Path) -> io::Result<bool> {
        wire::is_whole(file, made.bytes, &made.sha256)
    }
}

/// What a thread works for. One of each runs at a time.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum At {
    /// The held request for all items.
    Wait,
    /// The item's next step, with its files.
    Step(u64),
    /// A request beside the step: to cancel the job, or that its result is here.
    Word(u64),
}

/// Dropped or stopped, its thread ends a transfer at the next byte, and its answer no longer counts once dropped.
struct Run {
    ticket: u64,
    stop: Arc<AtomicBool>,
}

impl Drop for Run {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
    }
}

#[derive(Default)]
pub(super) struct Line {
    run: Option<Run>,
    not_before: f64,
}

impl Line {
    pub fn is_busy(&self) -> bool {
        self.run.is_some()
    }

    pub fn is_free(&self, now: f64) -> bool {
        !self.is_busy() && now >= self.not_before
    }

    pub fn later(&mut self, now: f64) {
        self.not_before = now + LATER;
    }

    pub fn at_once(&mut self) {
        self.not_before = 0.0;
    }

    pub fn is_late(&self, now: f64) -> bool {
        now < self.not_before
    }

    /// When it is free again, if it waits for that alone.
    fn due(&self, now: f64) -> Option<f64> {
        Some(self.not_before).filter(|at| !self.is_busy() && *at > now)
    }

    pub fn stop(&self) {
        if let Some(run) = &self.run {
            run.stop.store(true, Ordering::Relaxed);
        }
    }
}

/// How an item ends, once its thread has.
#[derive(Default)]
pub(super) struct Over {
    /// Why it failed; `None` when it was cancelled.
    pub failed: Option<String>,
    /// What a cancelled item says: its job was not cancelled.
    pub note: Option<String>,
    /// The server may delete the job's files once all that were listed are here.
    pub reports: bool,
    /// The user removed it: the item leaves the list.
    pub leaves: bool,
}

/// One file of a split text, with the names of its files in the item's folder. There are more only when all parts do not
/// fit in one.
#[derive(Clone)]
pub(super) struct Piece {
    pub wav: String,
    pub sidecar: String,
    /// The file that is the result; `None` until it is converted.
    pub sound: Option<String>,
    /// Why it is not in the format that was asked for.
    pub unconverted: Option<String>,
}

/// The engine writes a joined sound of this item in another format.
pub(super) struct Converting {
    pub id: u64,
    /// The place of its [`Piece`].
    pub at: usize,
    pub reference: String,
    pub request: u64,
}

/// The engine makes a voice of this item's model.
pub(super) struct Adding {
    pub id: u64,
    pub reference: String,
    pub request: u64,
}

/// The engine puts a chapter into a book of this computer.
pub(super) struct Taking {
    pub id: u64,
    pub reference: String,
    pub request: u64,
    pub name: String,
}

/// The engine is asked about a book whose one file is still to be made.
pub(super) struct Finishing {
    pub id: u64,
    pub reference: String,
    pub request: u64,
    pub is_resuming: bool,
}

/// A wait that the server told of, in seconds.
pub(super) struct Ahead {
    wait_s: u32,
    /// When it was told, on the app's clock.
    at: f64,
    /// The same by the system's clock: the app's stands still while the computer sleeps.
    pub wall: f64,
}

impl Ahead {
    pub fn new(wait_s: u32, now: f64) -> Ahead {
        Ahead { wait_s, at: now, wall: history::now_unix() }
    }

    pub fn left(&self, now: f64) -> f64 {
        let elapsed = (now - self.at).max(history::now_unix() - self.wall).max(0.0);
        (f64::from(self.wait_s) - elapsed).max(0.0)
    }
}

/// What this run knows of an item's job. A restart begins without it.
#[derive(Default)]
pub(super) struct Known {
    reference: String,
    pub step: Line,
    pub word: Line,
    /// The last try to begin the packing failed with the engine ready.
    pub pack_refused: bool,
    /// A book until it is packed: the queue's file does not have its text.
    pub unpacked: Option<pack::Draft>,
    /// The server was never asked for the job. False also for an item of an earlier run, which may have asked.
    pub is_unasked: bool,
    /// It was sent from a screen that shows no row of it, and nothing was said there yet.
    pub is_silent: bool,
    /// Links for the files to send, until one fails.
    pub links: Option<Vec<Link>>,
    pub sent: HashSet<String>,
    pub all_sent: bool,
    /// New links were asked for after an upload was refused, and none has worked since.
    pub new_links: bool,
    /// The same for a result.
    pub listed_again: bool,
    pub state: Option<State>,
    /// The last answer said nothing of the job, though it was to.
    pub was_unknown: bool,
    /// Until the job gets its first computer, by the last view; `None` without a wait worth saying.
    pub ahead: Option<Ahead>,
    /// What the cloud had for the job when it was sent, by the last view.
    pub supply: Option<Supply>,
    /// The `next` of the last view.
    pub after: u64,
    pub more: bool,
    /// The `seq` and `after` of the running `wait`.
    pub asked: Option<(u64, u64)>,
    /// The number of the last `wait` that asked about it.
    pub turn: u64,
    pub listed: BTreeMap<String, Made>,
    /// The files that are whole on this computer, with their SHA-256.
    pub here: HashMap<String, String>,
    pub damaged: HashSet<String>,
    /// A fetched file was gone or changed when the result was to be put in place.
    pub went_missing: bool,
    /// The finished job listed fewer results than it has parts.
    pub was_short: bool,
    pub joined: Option<Vec<Piece>>,
    /// The job of a book has ended, also while its results are listed again.
    pub has_ended: bool,
    /// Why the job of a book failed.
    pub why: Option<String>,
    /// Why the server has no results any more: only what is here can still be put in place.
    pub gone: Option<String>,
    /// The parts are here and do not make one sound.
    pub unjoinable: bool,
    /// What the folder of an ending item holds after all that can be put in place was.
    pub kept: Option<Vec<String>>,
    /// The chapters of a book that ends.
    pub count: Option<Count>,
    /// The folder of a joined item that has ended is gone.
    pub is_cleared: bool,
    /// How often in a row the engine did not put a chapter into its book.
    pub untaken: u8,
    pub over: Option<Over>,
}

impl Known {
    /// The names of the listed files and how large they are.
    pub fn sizes(&self) -> Vec<(String, u64)> {
        self.listed.values().map(|made| (made.name.clone(), made.bytes)).collect()
    }

    pub fn missing(&self) -> Option<&Made> {
        self.listed.values().find(|made| !self.here.contains_key(&made.name))
    }

    pub fn is_all_here(&self) -> bool {
        self.missing().is_none() && !self.more
    }

    /// [`Self::missing`], and a file that gave trouble after the others.
    pub fn next_chapter(&self) -> Option<&Made> {
        let missing = || self.listed.values().filter(|made| !self.here.contains_key(&made.name));
        missing().find(|made| !self.damaged.contains(&made.name)).or_else(|| missing().next())
    }

    /// The job has ended, well or not, and all its results are listed.
    pub fn is_settled(&self) -> bool {
        matches!(self.state, Some(State::Done | State::Failed | State::Cancelled)) && !self.more
    }

    /// The job has ended well and all its results are listed.
    pub fn is_listed(&self) -> bool {
        self.state == Some(State::Done) && !self.more
    }

    /// The server lists the results from the first again, with new links.
    pub fn list_again(&mut self) {
        self.listed.clear();
        (self.state, self.after, self.more) = (None, 0, false);
    }
}

#[derive(Default)]
pub(super) struct Desk {
    data: Option<FullPath>,
    pub wait: Line,
    /// When the running or last `wait` began.
    pub wait_began: f64,
    pub waits: u64,
    /// Each thread that works with files holds one, also after its item is gone.
    files: Arc<()>,
    known: HashMap<u64, Known>,
    pub converting: Vec<Converting>,
    pub adding: Vec<Adding>,
    pub taking: Vec<Taking>,
    pub finishing: Option<Finishing>,
    /// The next question about such a book comes no sooner, by the app's clock.
    pub finish_at: f64,
    /// A test runs the work itself, with its own server.
    #[cfg(test)]
    pub due: Option<Vec<(At, Work)>>,
    /// Instead of [`crate::ui::away::fetch::MOST_BYTES`].
    #[cfg(test)]
    pub most_bytes: Option<u64>,
}

type Answer = Box<dyn FnOnce(&mut AppState) + Send>;
type Work = Box<dyn FnOnce(&dyn Cloud) -> Answer + Send>;

impl Desk {
    pub fn known(&mut self, item: &Item) -> &mut Known {
        let reference = item.away.as_ref().map(|away| away.reference.as_str()).unwrap_or_default();
        let known = self.known.entry(item.id).or_default();
        if known.reference != reference {
            *known = Known { reference: reference.to_owned(), ..Known::default() };
        }
        known
    }

    /// [`Self::known`] of an item that was followed already.
    pub fn seen(&self, item: &Item) -> Option<&Known> {
        let reference = &item.away.as_ref()?.reference;
        self.known.get(&item.id).filter(|known| known.reference == *reference)
    }

    pub fn is_at_files(&self) -> bool {
        let is_busy = |known: &Known| known.step.is_busy();
        Arc::strong_count(&self.files) > 1
            || self.known.values().any(is_busy)
            || !self.converting.is_empty()
            || !self.adding.is_empty()
            || !self.taking.is_empty()
            || self.finishing.is_some()
    }

    pub fn is_converting(&self, id: u64) -> bool {
        self.converting.iter().any(|one| one.id == id)
    }

    pub fn forget(&mut self, id: u64) {
        self.known.remove(&id);
    }

    /// Lets go of the items that left, and of everything when the data folder is another one.
    pub fn keep(&mut self, data: &FullPath, items: &[u64]) {
        if self.data.as_ref() != Some(data) {
            self.data = Some(data.clone());
            self.known.clear();
            self.wait = Line::default();
        }
        self.known.retain(|id, _| items.contains(id));
    }

    /// When the first line that had to wait is free.
    pub fn due(&self, now: f64) -> Option<f64> {
        let lines = self.known.values().flat_map(|known| [&known.step, &known.word]);
        let waits = std::iter::once(&self.wait).filter(|_| !self.known.is_empty());
        waits.chain(lines).filter_map(|line| line.due(now)).min_by(f64::total_cmp)
    }

    /// No request that is still to be answered asks about a job.
    pub fn forget_asked(&mut self) {
        self.known.values_mut().for_each(|known| known.asked = None);
    }

    pub fn stop_steps(&self) {
        self.known.values().for_each(|known| known.step.stop());
    }

    fn line(&mut self, at: At) -> Option<&mut Line> {
        match at {
            At::Wait => Some(&mut self.wait),
            At::Step(id) => self.known.get_mut(&id).map(|known| &mut known.step),
            At::Word(id) => self.known.get_mut(&id).map(|known| &mut known.word),
        }
    }

    fn is_current(&mut self, at: At, ticket: u64) -> bool {
        self.line(at).and_then(|line| line.run.as_ref()).is_some_and(|run| run.ticket == ticket)
    }
}

/// The item is the one the work was begun for. Ids repeat in another data folder, the reference does not.
fn is_still_there(s: &AppState, at: At) -> bool {
    let (At::Step(id) | At::Word(id)) = at else { return true };
    let Some(item) = s.queue.get(id) else { return false };
    let known = s.cloud.desk.known.get(&id).map(|known| known.reference.as_str());
    known.is_some() && known == item.away.as_ref().map(|away| away.reference.as_str())
}

/// How a transfer says how far it is and learns that it must stop.
pub(super) struct Gauge {
    stop: Arc<AtomicBool>,
    tell: Latest<f32>,
    percent: Cell<u64>,
}

impl Gauge {
    pub fn stopped(&self) -> bool {
        self.stop.load(Ordering::Relaxed)
    }

    pub fn goes_on(&self, done: u64, all: u64) -> bool {
        let percent = done.min(all).saturating_mul(100) / all.max(1);
        if self.percent.replace(percent) != percent {
            self.tell.send(percent as f32 / 100.0);
        }
        !self.stopped()
    }
}

/// Runs `work` off the UI thread, then `then` with what it gave, unless the item or the data folder changed meanwhile.
/// Nothing in a scripted run.
pub(super) fn run<T: Send + 'static>(
    s: &mut AppState,
    at: At,
    work: impl FnOnce(&dyn Cloud, &Gauge) -> T + Send + 'static,
    then: impl FnOnce(&mut AppState, T) + Send + 'static,
) {
    let link = licence::link(s).filter(|_| !s.shell.scripted());
    #[cfg(test)]
    let off = link.is_none() && s.cloud.desk.due.is_none();
    #[cfg(not(test))]
    let off = link.is_none();
    if off {
        return;
    }
    let desk = &mut s.cloud.desk;
    let (ticket, stop) = (TICKETS.fetch_add(1, Ordering::Relaxed), Arc::new(AtomicBool::new(false)));
    let Some(line) = desk.line(at) else { return };
    line.run = Some(Run { ticket, stop: stop.clone() });
    let files = matches!(at, At::Step(_)).then(|| desk.files.clone());
    let work: Work = Box::new(move |cloud| {
        let _files = files;
        let tell = Latest::new(move |s, pct| {
            let At::Step(id) = at else { return false };
            s.cloud.desk.is_current(at, ticket) && is_still_there(s, at) && super::run::moved(s, id, pct)
        });
        let gauge = Gauge { stop, tell, percent: Cell::new(0) };
        let made = shell::guard(|| work(cloud, &gauge));
        Box::new(move |s| {
            if !s.cloud.desk.is_current(at, ticket) || !is_still_there(s, at) {
                return;
            }
            let now = shell::clock_now(s);
            let Some(line) = s.cloud.desk.line(at) else { return };
            line.run = None;
            match made {
                Ok(made) => then(s, made),
                Err(why) => {
                    eprintln!("mimvox: work for the cloud broke off: {why}");
                    line.later(now);
                }
            }
        })
    });
    #[cfg(test)]
    if let Some(due) = &mut desk.due {
        due.push((at, work));
        return;
    }
    let Some(link) = link else { return };
    std::thread::spawn(move || {
        let answer = work(&Server(link.clone()));
        link.post(answer);
    });
}
