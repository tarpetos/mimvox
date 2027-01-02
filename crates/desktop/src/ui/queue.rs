pub mod books;
pub mod jobs;
pub mod listen;
pub mod measure;
pub(super) mod models;
pub mod rest;
mod sent;
pub mod store;
pub(super) mod to_cloud;
pub mod view;

use super::cloud::chooser::Chooser;
use super::components::Tone;
use super::shell::{self, EngineStatus};
use super::{
    api, away, book, cloud, events, history, license, modules, parts, playbar, receiver, redub, setuprun, speak, train,
    voicemodels,
};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::NativeVoice;
use crate::i18n::{self, t, tf};
use crate::state::AppState;
use mimvox_api::{AwayBook, LineItem, LineState};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use std::collections::{BTreeMap, HashSet};
use std::io;
use std::path::PathBuf;

pub const MAX_STARTS: u8 = 3;
pub const KEEP_FINISHED: usize = 500;
const PLACES_SAID: usize = 3;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Waiting,
    Running,
    Paused,
    Done,
    Failed,
    Stopped,
}

impl Status {
    pub fn finished(self) -> bool {
        matches!(self, Status::Done | Status::Failed | Status::Stopped)
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    #[default]
    Speak,
    Book,
    /// A job of the Edit tab.
    Dub,
    Train,
    /// A take of the Design tab.
    Design,
    /// The search for who speaks in a book.
    Cast,
    /// A new voice for a role of a book.
    Role,
    /// New takes of parts of a result.
    Takes,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Packing,
    Sending,
    Starting,
    Making,
    Fetching,
    Joining,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Away {
    /// The client's own name for the job; the same one always means the same job.
    pub reference: String,
    #[serde(default)]
    pub job: Option<String>,
    pub tier: u8,
    pub credits: u32,
    #[serde(default)]
    pub returned: u32,
    pub phase: Phase,
    #[serde(default)]
    pub pct: f32,
    #[serde(default)]
    pub about_s: Option<f32>,
    #[serde(default)]
    pub seq: u64,
    /// Results that are on this computer already, by their name in the cloud.
    #[serde(default)]
    pub have: Vec<String>,
    /// Those that were damaged on this computer and not fetched again since.
    #[serde(default)]
    pub cut: Vec<String>,
    /// How many bytes each listed result has, until the item ends: a later run may never hear it again.
    #[serde(default)]
    pub sizes: BTreeMap<String, u64>,
    /// Why it cannot be followed now; cleared by the next answer.
    #[serde(default)]
    pub held: Option<String>,
    /// The speech model that was asked for, never "auto".
    #[serde(default)]
    pub model: String,
    /// The revision of the price table that `credits` is from.
    #[serde(default)]
    pub rev: u32,
    /// The results the job makes, each a sound with its sidecar.
    #[serde(default)]
    pub parts: u32,
    /// The id of the license that pays for the job.
    #[serde(rename = "licence", default)]
    pub license: Option<String>,
    /// The job is to be canceled, until the server has taken that.
    #[serde(rename = "cancelling", default)]
    pub canceling: bool,
    /// Why the app itself gives the job up: the item fails with it once the job is canceled.
    #[serde(default)]
    pub fault: Option<String>,
    /// The item has ended and the server does not know yet that its files can go.
    #[serde(default)]
    pub unreported: bool,
    /// Of a book.
    #[serde(default)]
    pub chapters: Option<Chapters>,
    /// The packed files are the agreed ones. The server is asked for the job only after this is saved, and then it may
    /// have taken the job, whatever answer came.
    #[serde(default)]
    pub checked: bool,
    /// The server is asked to start the job of a row only after this is saved, and then the job may have been made.
    #[serde(default)]
    pub starting: bool,
    /// The row of this computer that was sent, until the job is known to be started. It comes back when the server was
    /// never asked to start it; else only a press makes it here.
    #[serde(default, with = "books::whole", skip_serializing_if = "Option::is_none")]
    pub was: Option<Box<Item>>,
    /// Whether Normox reads the rest of a book, as the press for it said. The recipe has the job's before until then.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub normox: Option<bool>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Chapters {
    /// Stands for the book's title and the texts of its chapters.
    pub key: u64,
    /// Counted when a job of the book ends: those in its folder, and all that are read.
    pub came: usize,
    pub all: usize,
    /// The places in the request of those that did not come and can be sent alone.
    pub left: Vec<u32>,
    #[serde(default)]
    pub begun: Option<Begun>,
}

/// A book that this computer began: the job reads chapters of it, and they go into the same book.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Begun {
    /// The engine's id of the book.
    pub id: String,
    /// The `ref` the book was started with.
    #[serde(default)]
    pub reference: Option<String>,
    /// The chapters by their places in the request.
    pub sent: Vec<Sent>,
    /// The results that are in the book, by their names in the cloud.
    #[serde(default)]
    pub taken: Vec<String>,
    /// Those that the book does not take: they go into a folder of their own.
    #[serde(default)]
    pub refused: Vec<String>,
    /// The book was deleted here.
    #[serde(default)]
    pub is_lost: bool,
    /// All chapters are in, and this computer is still to make the one M4B file.
    #[serde(default)]
    pub wants_m4b: bool,
    /// The M4B was given up.
    #[serde(default)]
    pub lacks_m4b: bool,
    /// The book is to have one M4B file.
    #[serde(default)]
    pub asks_m4b: bool,
    /// Of a job that is over: the chapters asked for that did not get into the book, while its M4B waits for them.
    #[serde(default)]
    pub missing: Vec<Sent>,
    /// How many chapters that a book with an M4B is to read are not read.
    #[serde(default)]
    pub left_out: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Sent {
    /// The chapter's place in the text file, from 1.
    pub number: u32,
    /// Stands for its text.
    pub key: u64,
}

/// The engine does not say when a take of another program is made.
const ASK_AGAIN_S: f64 = 10.0;
/// A model loads in minutes even from a slow disk: one still loading after half an hour never will.
const LOADING_LIMIT_S: f64 = 1800.0;
/// Systems take two presses within 0.5 s for a double-click; a quick second press by hand came after 0.62 s.
const SECOND_PRESS_S: f64 = 0.8;

/// Speak's choice of the English accent, which `params` leave out where it does not apply.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Accent {
    pub native: bool,
    pub speaker: NativeVoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Item {
    pub id: u64,
    #[serde(default)]
    pub kind: Kind,
    pub status: Status,
    /// Unix seconds.
    pub added: f64,
    pub text: String,
    pub voice_id: String,
    /// The voice's name when the item was added.
    pub voice: String,
    pub lang: String,
    pub preset: String,
    /// The `tts.generate` params, as sent; null for a book, whose text is never in the queue's file. For a dub those of
    /// `redub.dub`, and `media_units`.
    pub params: serde_json::Value,
    #[serde(default)]
    pub accent: Option<Accent>,
    #[serde(default)]
    pub starts: u8,
    #[serde(default)]
    pub path: Option<PathBuf>,
    #[serde(default)]
    pub play: Option<PathBuf>,
    #[serde(default)]
    pub duration_s: f32,
    #[serde(default)]
    pub elapsed_s: Option<f32>,
    /// When it ended, in Unix seconds. `None` also for one that ended in a version without it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ended: Option<i64>,
    #[serde(default)]
    pub personal: bool,
    /// It was added in Commercial mode.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub commercial: bool,
    /// The id of the model that made the item, as the engine names it.
    #[serde(default)]
    pub made_by: Option<String>,
    /// Why it failed; on a waiting item, why the queue paused at it; on a stopped one, what goes on in the cloud.
    #[serde(default)]
    pub error: Option<String>,
    /// Why it did not go to the cloud, in this run.
    #[serde(skip)]
    pub unsent: Option<String>,
    #[serde(skip)]
    pub book: Option<books::Book>,
    #[serde(skip)]
    pub job: Option<jobs::Job>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub away: Option<Away>,
}

pub struct New {
    pub kind: Kind,
    pub text: String,
    pub voice_id: String,
    pub voice: String,
    pub lang: String,
    pub preset: String,
    pub params: serde_json::Value,
    pub accent: Option<Accent>,
    pub away: Option<Away>,
}

pub struct Made {
    pub path: PathBuf,
    pub play: PathBuf,
    pub duration_s: f32,
    pub elapsed_s: Option<f32>,
    pub personal: bool,
    pub made_by: Option<String>,
}

pub struct QueueState {
    /// Oldest first.
    pub items: Vec<Item>,
    /// Items of a later version, only written back.
    kept: Vec<Box<RawValue>>,
    pub paused: bool,
    /// The mode the app is in, for what is added now.
    commercial: bool,
    /// The engine's sentence, when the queue paused itself.
    paused_why: Option<String>,
    next_id: u64,
    loaded: bool,
    dirty: bool,
    /// Items that left the list or the cloud, whose work folders are to go.
    dropped: Vec<(u64, (away::Why, bool))>,
    /// How many saves were taken in this run of the app: the number of the newest one.
    pub(super) saves_taken: u64,
    place: Option<store::Place>,
    /// Items from this id on were added after the file was read.
    first_new: u64,
    /// A result on the disk that no item has.
    left_result: Option<FullPath>,
    /// The item whose trained voice is being copied to a file the user named.
    pub(super) saving: Option<u64>,
    refused: bool,
    /// When a refused item is tried again even if the engine says nothing, on the app clock.
    ask_at: Option<f64>,
    loading: Option<Loading>,
    asks: Option<Ask>,
    /// What a row is to send, and where it is made.
    chosen: Option<rest::Chosen>,
    measured: Option<measure::Measured>,
    pub(super) chooser: Chooser,
    menu: Option<models::Menu>,
    /// The item whose whole text shows.
    open_row: Option<u64>,
    /// The last item the player played; `None` is before the first item.
    pub cursor: Option<u64>,
    /// The items that had ended when the file was read.
    ended_before: HashSet<u64>,
    /// The last press on a button that Stop can take the place of.
    start_pressed: Option<StartPress>,
    pub(super) play_req: Option<listen::PlayReq>,
    /// What the queue's file is known to say.
    on_disk: HashSet<store::Fact>,
    /// The last save failed for want of space.
    pub(super) is_disk_full: bool,
    /// A test writes the files itself.
    #[cfg(test)]
    pub(super) saves: Option<Vec<store::File>>,
}

#[derive(Clone, Copy)]
struct StartPress {
    /// The row of the Queue tab; `None` is Generate in Speak.
    row: Option<u64>,
    /// On the app clock.
    at: f64,
}

/// The item that waits for a model, on the app clock.
struct Loading {
    item: u64,
    since: f64,
    asked: f64,
}

/// What the tab asks about before it does it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Ask {
    Clear,
    Remove(u64),
    MakeHere(u64),
}

impl Default for QueueState {
    fn default() -> Self {
        QueueState {
            items: Vec::new(),
            kept: Vec::new(),
            paused: false,
            commercial: false,
            paused_why: None,
            next_id: 1,
            loaded: false,
            dirty: false,
            dropped: Vec::new(),
            saves_taken: 0,
            place: None,
            first_new: 0,
            left_result: None,
            saving: None,
            refused: false,
            ask_at: None,
            loading: None,
            asks: None,
            chosen: None,
            measured: None,
            chooser: rest::chooser(),
            menu: None,
            open_row: None,
            cursor: None,
            ended_before: HashSet::new(),
            start_pressed: None,
            play_req: None,
            on_disk: HashSet::new(),
            is_disk_full: false,
            #[cfg(test)]
            saves: None,
        }
    }
}

impl Item {
    pub(super) fn made_elsewhere(&self) -> bool {
        self.status == Status::Running && self.away.is_some()
    }

    /// The queue plays it: a text, or a dub of the cloud.
    fn has_sound(&self) -> bool {
        self.kind == Kind::Speak || self.kind == Kind::Dub && self.away.is_some()
    }

    /// A row that the cloud did not take, and that only its own buttons start again.
    fn is_refused(&self) -> bool {
        self.status == Status::Failed && self.unsent.is_some()
    }

    /// The file has no field for why the cloud did not take it.
    fn into_saved(mut self) -> Item {
        if self.is_refused() {
            let said = self.error.take().into_iter().chain(self.why_unsent()).collect::<Vec<_>>().join(" ");
            self.error = Some(said);
        }
        self
    }

    /// Why the row did not go to the cloud.
    fn why_unsent(&self) -> Option<String> {
        self.unsent.as_ref().map(|why| tf("cloud.unsent", &[("why", why)]))
    }

    pub(super) fn may_be_made_here(&self) -> bool {
        self.away.as_ref().is_some_and(|away| self.kind == Kind::Speak || away.was.is_some())
    }

    /// Its work folder holds what was paid for and is in no result, or in no voice.
    fn keeps_paid_parts(&self) -> bool {
        self.away.as_ref().is_some_and(|away| match self.status {
            Status::Failed | Status::Stopped => !away.have.is_empty(),
            Status::Running => away.phase == Phase::Joining || away.held.is_some(),
            Status::Done => self.holds_a_voice(),
            _ => false,
        })
    }

    /// How many chapters a book has that is not whole.
    fn came(&self) -> Option<String> {
        let has_ended = matches!(self.status, Status::Failed | Status::Stopped);
        let book = self.away.as_ref()?.chapters.as_ref().filter(|book| has_ended && book.came > 0)?;
        Some(tf("cloud.book_part", &[("done", &book.came), ("all", &book.all)]))
    }

    /// The book of this computer that the job reads for.
    pub(super) fn begun(&self) -> Option<&Begun> {
        self.away.as_ref()?.chapters.as_ref()?.begun.as_ref()
    }

    /// A trained voice that is in this item's work folder only.
    pub(super) fn holds_a_voice(&self) -> bool {
        let has_model = self.away.as_ref().is_some_and(|away| !away.have.is_empty());
        self.kind == Kind::Train && self.status == Status::Done && has_model
    }

    /// A result of this name in its work folder can be its own.
    fn may_have_made(&self, file: &str) -> bool {
        if file == away::TRAINED {
            self.may_have_a_voice()
        } else {
            self.away.as_ref().is_some_and(|a| a.job.is_some())
        }
    }

    /// A trained voice in its work folder is its own. Otherwise it is of an item of a queue that was lost.
    pub(super) fn may_have_a_voice(&self) -> bool {
        self.kind == Kind::Train && self.away.as_ref().is_some_and(|away| away.job.is_some())
    }

    /// Why its work folder goes when the row does, and whether a trained voice in it goes too. The user was asked where
    /// that loses a result.
    fn why_folder_goes(&self) -> (away::Why, bool) {
        let why = match self.status {
            Status::Done if !self.holds_a_voice() => away::Why::Placed,
            _ if self.keeps_paid_parts() => away::Why::Agreed,
            _ => away::Why::Unused,
        };
        (why, self.may_have_a_voice())
    }

    /// JSON does not keep the last digit of `added`.
    fn same(&self, other: &Item) -> bool {
        self.id == other.id && self.text == other.text && (self.added - other.added).abs() < 0.001
    }

    /// Made, and not used yet: nothing but Remove takes it off the list.
    pub fn needed(&self) -> bool {
        self.job.as_ref().is_some_and(|job| job.needed)
    }

    fn can_go(&self) -> bool {
        self.status.finished() && !self.needed()
    }
}

impl QueueState {
    pub fn add(&mut self, new: New, now_unix: f64) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        self.items.push(Item {
            id,
            kind: new.kind,
            status: if new.away.is_some() { Status::Running } else { Status::Waiting },
            added: now_unix,
            text: new.text,
            voice_id: new.voice_id,
            voice: new.voice,
            lang: new.lang,
            preset: new.preset,
            params: if new.kind == Kind::Book { serde_json::Value::Null } else { new.params },
            accent: new.accent,
            starts: 0,
            path: None,
            play: None,
            duration_s: 0.0,
            elapsed_s: None,
            ended: None,
            personal: false,
            commercial: self.commercial,
            made_by: None,
            error: None,
            unsent: None,
            book: None,
            job: None,
            away: new.away,
        });
        self.dirty = true;
        id
    }

    pub fn get(&self, id: u64) -> Option<&Item> {
        self.items.iter().find(|i| i.id == id)
    }

    #[cfg(test)]
    pub fn first_waiting(&self) -> Option<u64> {
        self.first(Status::Waiting)
    }

    /// The item the engine of this computer makes.
    pub fn running(&self) -> Option<u64> {
        self.first(Status::Running)
    }

    fn first(&self, status: Status) -> Option<u64> {
        self.items.iter().find(|i| i.status == status && i.away.is_none()).map(|i| i.id)
    }

    /// What waits or is being made; a paused item holds nothing up.
    pub fn open(&self) -> usize {
        self.items.iter().filter(|i| matches!(i.status, Status::Waiting | Status::Running)).count()
    }

    pub fn away_open(&self) -> impl Iterator<Item = &Item> {
        self.items.iter().filter(|i| i.made_elsewhere())
    }

    /// The newest item of this kind that the cloud makes, else the last of the kind when the cloud could not make it.
    fn sent(&self, kind: Kind) -> Option<&Item> {
        let newest = |is: fn(&Item) -> bool| {
            self.items.iter().filter(|item| item.kind == kind && is(item)).max_by_key(|item| item.id)
        };
        let is_lost = |item: &&Item| item.status == Status::Failed && (item.away.is_some() || item.unsent.is_some());
        newest(Item::made_elsewhere).or_else(|| newest(|_| true).filter(is_lost))
    }

    /// The cloud makes the same already: a press on the send button makes and pays for it again.
    pub fn is_on_its_way(&self, new: &New) -> bool {
        // What Normox read of the text is not known again after a restart.
        let asks = |params: &serde_json::Value| {
            let all = params.as_object().cloned().unwrap_or_default();
            all.into_iter()
                .filter(|(name, _)| !["spoken", "spoken_pieces"].contains(&name.as_str()))
                .collect::<BTreeMap<_, _>>()
        };
        let is_same = |item: &Item| {
            (item.kind, &item.text, &item.voice_id) == (new.kind, &new.text, &new.voice_id)
                && asks(&item.params) == asks(&new.params)
        };
        self.away_open().any(is_same)
    }

    pub fn away_mut(&mut self, id: u64, change: impl FnOnce(&mut Away)) {
        if let Some(away) = self.items.iter_mut().find(|i| i.id == id).and_then(|i| i.away.as_mut()) {
            change(away);
            self.dirty = true;
        }
    }

    pub fn started(&mut self, id: u64) {
        self.menu.take_if(|menu| *menu == models::Menu::Change(id));
        self.change(id, |i| {
            i.status = Status::Running;
            i.starts = i.starts.saturating_add(1);
            (i.error, i.unsent) = (None, None);
        });
    }

    pub fn put_back(&mut self, id: u64) {
        self.change(id, |i| {
            i.status = Status::Waiting;
            i.starts = i.starts.saturating_sub(1);
        });
    }

    pub fn done(&mut self, id: u64, made: Made) {
        self.ended_before.remove(&id);
        self.change(id, |i| {
            i.status = Status::Done;
            i.path = Some(made.path);
            i.play = Some(made.play);
            i.duration_s = made.duration_s;
            i.elapsed_s = made.elapsed_s;
            i.personal = made.personal;
            i.made_by = made.made_by;
        });
        self.drop_oldest_finished();
    }

    /// The folder that the chapters of a book are in, as soon as there is one.
    pub fn kept_in(&mut self, id: u64, folder: Option<PathBuf>) {
        if self.get(id).is_some_and(|i| i.path != folder) {
            self.change(id, |i| i.path = folder);
        }
    }

    /// All chapters are in the book's folder. The queue plays none of them.
    pub fn away_book_done(&mut self, id: u64) {
        self.change(id, |i| {
            i.status = Status::Done;
            i.made_by = i.away.as_ref().map(|away| away.model.clone());
        });
        self.drop_oldest_finished();
    }

    /// The new item `id` reads for a book of this computer, whose files are in `folder`.
    pub(super) fn begins(&mut self, id: u64, begun: Begun, folder: Option<PathBuf>) {
        self.away_mut(id, |away| away.chapters = Some(Chapters { begun: Some(begun), ..Chapters::default() }));
        self.kept_in(id, folder);
    }

    /// The unfinished job that reads chapters of the book `book` of this computer.
    pub(super) fn reads_for(&self, book: &str) -> Option<&Item> {
        self.away_open().find(|item| item.begun().is_some_and(|begun| begun.id == book && !begun.is_lost))
    }

    /// The books of this computer that [`QueueState::reads_for`] finds a job for.
    fn away_books(&self) -> Vec<AwayBook> {
        let begun = self.away_open().filter_map(Item::begun).filter(|begun| !begun.is_lost);
        begun.map(|begun| AwayBook { id: begun.id.clone(), reference: begun.reference.clone() }).collect()
    }

    /// What the item had is gone, and the server has it still.
    pub(super) fn fetch_again(&mut self, id: u64) {
        let Some(item) = self.items.iter_mut().find(|i| i.id == id) else { return };
        let Some(away) = item.away.as_mut() else { return };
        self.on_disk.remove(&store::Fact::Ended(away.reference.clone()));
        away.have.clear();
        (away.phase, away.unreported) = (Phase::Fetching, false);
        (item.status, item.ended) = (Status::Running, None);
        self.dirty = true;
    }

    /// Why the trained voice is in no voice yet.
    pub(super) fn not_added(&mut self, id: u64, why: Option<String>) {
        self.change(id, |i| i.error = why);
    }

    /// The trained voice is in the item's work folder.
    pub(super) fn trained(&mut self, id: u64, elapsed_s: Option<f32>) {
        self.change(id, |i| (i.status, i.elapsed_s) = (Status::Done, elapsed_s));
        // The user was asked before there was this voice to lose.
        self.asks.take_if(|asked| *asked == Ask::Clear);
        self.drop_oldest_finished();
    }

    pub fn failed(&mut self, id: u64, why: String) {
        self.change(id, |i| {
            i.status = Status::Failed;
            i.error = Some(why);
        });
        self.drop_oldest_finished();
    }

    /// The item keeps its place, and the queue pauses: the next items would hardly fit either.
    pub fn out_of_memory(&mut self, id: u64, why: String) {
        self.put_back(id);
        self.change(id, |i| i.error = Some(why.clone()));
        self.play_again(id);
        if !self.paused {
            self.paused = true;
            self.paused_why = Some(why);
        }
    }

    /// The item will not run out of memory as it did: the pause it caused ends, one the user made stays.
    pub fn memory_eased(&mut self, id: u64) {
        if !self.get(id).is_some_and(|i| i.status == Status::Waiting && i.error.is_some()) {
            return;
        }
        self.change(id, |i| i.error = None);
        if self.paused_why.is_some() {
            self.set_paused(false);
        }
    }

    /// The same reason in the language the app has now: the engine's sentence was in the one before.
    pub fn memory_said_again(&mut self) {
        let why = t("errors.no_memory");
        let held = self.items.iter_mut().filter(|i| i.status == Status::Waiting).filter_map(|i| i.error.as_mut());
        for said in held.chain(self.paused_why.as_mut()) {
            said.clone_from(&why);
            self.dirty = true;
        }
    }

    /// The same for what a cloud item says: it is stored as it was said.
    pub fn cloud_said_again(&mut self) {
        for item in &mut self.items {
            let of_job = item.away.as_mut().map(|away| [&mut item.error, &mut away.held, &mut away.fault]);
            let said = of_job.into_iter().flatten().chain([&mut item.unsent]);
            for said in said.flatten() {
                if let Some(again) = i18n::said_again(said, "cloud.").filter(|again| again != said) {
                    *said = again;
                    self.dirty = true;
                }
            }
        }
    }

    pub fn paused_why(&self) -> Option<&str> {
        self.paused_why.as_deref()
    }

    pub fn stopped(&mut self, id: u64) {
        self.change(id, |i| i.status = Status::Stopped);
        self.drop_oldest_finished();
    }

    /// `note` says what the cancel did not do.
    pub fn stopped_with(&mut self, id: u64, note: Option<String>) {
        self.change(id, |i| i.error = note);
        self.stopped(id);
    }

    /// What a finished item says beside its time.
    pub fn noted(&mut self, id: u64, note: String) {
        self.change(id, |i| i.error = Some(note));
    }

    pub fn interrupted(&mut self, id: u64, why: String) {
        if self.get(id).is_some_and(|i| i.starts >= MAX_STARTS) {
            self.failed(id, why);
        } else {
            self.change(id, |i| i.status = Status::Waiting);
            self.play_again(id);
        }
    }

    /// The app or the engine stopped. What the engine keeps, to go on from later, is paused.
    pub fn cut_off(&mut self, id: u64, why: String) {
        if self.get(id).and_then(|i| i.book.as_ref()).is_some_and(|b| b.begun) {
            self.book_paused(id, true);
        } else if self.get(id).is_some_and(Item::goes_on) {
            self.change(id, |i| (i.status, i.starts) = (Status::Paused, 0));
        } else {
            self.interrupted(id, why);
        }
    }

    pub fn retry(&mut self, id: u64) {
        if self.get(id).is_some_and(Item::is_interrupted) {
            return self.go_on(id);
        }
        self.wait_at_the_end(id, |i| i.away.is_none());
    }

    /// A cloud item that failed or was canceled becomes a waiting item made here.
    pub fn make_here(&mut self, id: u64) {
        self.wait_at_the_end(id, Item::may_be_made_here);
    }

    /// An ended cloud item is made elsewhere again, as the newest.
    pub fn goes_again(&mut self, id: u64, away: Away) {
        let has_ended = |i: &Item| i.id == id && i.status.finished() && i.away.is_some();
        let Some(at) = self.items.iter().position(has_ended) else { return };
        let item = self.items.remove(at);
        self.items.push(Item { status: Status::Running, ended: None, error: None, away: Some(away), ..item });
        self.dirty = true;
    }

    #[cfg(test)]
    pub fn demo_goes_to_cloud(&mut self, id: u64) {
        let Some(item) = self.get(id).cloned() else { return };
        let away = tests::away(item.kind, "cloud").away.expect("it is made elsewhere");
        self.goes_to_cloud(id, item, away);
    }

    /// The row of this computer is made elsewhere, in the same place, and keeps what it was in `away`.
    pub(super) fn goes_to_cloud(&mut self, id: u64, sent: Item, away: Away) {
        self.menu.take_if(|menu| *menu == models::Menu::Change(id));
        self.change(id, |i| {
            let was = Some(Box::new(std::mem::replace(i, sent)));
            if i.book.take().is_some() {
                i.params = serde_json::Value::Null;
            }
            i.job = None;
            (i.status, i.starts, i.error, i.unsent) = (Status::Running, 0, None, None);
            i.away = Some(Away { was, ..away });
        });
    }

    /// Nothing was made of the row that was sent. It is what it was, or a new row of a text that was sent from Speak,
    /// but does not wait: only a press starts it here.
    /// `unsent` says why the cloud did not take it; without one the user canceled it.
    pub(super) fn comes_back(&mut self, id: u64, unsent: Option<String>) {
        let mut paused_here = false;
        self.change(id, |i| {
            let Some(away) = i.away.take() else { return };
            let was = away.was.unwrap_or_else(|| Box::new(i.clone()));
            // What a waiting row says is why the queue paused at it.
            paused_here = was.status == Status::Waiting && was.error.is_some();
            let error = was.error.filter(|_| was.status != Status::Waiting);
            let status = if unsent.is_some() { Status::Failed } else { Status::Stopped };
            *i = Item { id, status, error, unsent, ..*was };
        });
        if paused_here && self.paused_why.is_some() {
            self.set_paused(false);
        }
    }

    /// The job of the row that was `was` is started: nothing brings the row back.
    pub(super) fn has_gone(&mut self, id: u64, was: &Item) {
        if was.status == Status::Waiting {
            if was.error.is_some() && self.paused_why.is_some() {
                self.set_paused(false);
            }
            return;
        }
        // The newest results are the last to go from a full list.
        self.play_again(id);
        if let Some(at) = self.items.iter().position(|i| i.id == id) {
            let item = self.items.remove(at);
            self.items.push(item);
            self.dirty = true;
        }
    }

    /// The newest cloud item of the book `key` that is being made or gave chapters.
    pub(super) fn same_book(&self, key: u64) -> Option<&Item> {
        let is_same = |i: &&Item| {
            let chapters = i.away.as_ref().and_then(|away| away.chapters.as_ref()).filter(|book| book.key == key);
            chapters.is_some_and(|book| book.came > 0 || matches!(i.status, Status::Running | Status::Done))
        };
        self.items.iter().rev().find(is_same)
    }

    fn wait_at_the_end(&mut self, id: u64, may: impl Fn(&Item) -> bool) {
        let again = |i: &Item| i.id == id && matches!(i.status, Status::Failed | Status::Stopped) && may(i);
        let Some(at) = self.items.iter().position(again) else { return };
        self.play_again(id);
        let item = self.items.remove(at);
        self.dropped.extend(item.away.is_some().then(|| (id, item.why_folder_goes())));
        let commercial = item.commercial || self.commercial;
        // A text is still in its row, with a model that may have been chosen since.
        let was =
            item.away.as_ref().and_then(|away| away.was.as_deref()).filter(|was| was.kind != Kind::Speak).cloned();
        let item = was.map_or(item, |was| Item { id, ..was });
        let (status, added) = (Status::Waiting, history::now_unix());
        let item = Item { ended: None, error: None, unsent: None, away: None, ..item };
        self.items.push(Item { status, starts: 0, added, commercial, ..item });
        self.dirty = true;
    }

    /// The item goes before the others that wait.
    pub fn make_next(&mut self, id: u64) {
        let waiting = |i: &Item| i.status == Status::Waiting;
        let first = self.items.iter().position(waiting);
        let at = self.items.iter().position(|i| i.id == id && waiting(i));
        if let (Some(first), Some(at)) = (first, at)
            && first < at
        {
            self.items[first..=at].rotate_right(1);
            self.dirty = true;
        }
    }

    pub fn remove(&mut self, id: u64) {
        if self.saving == Some(id) || self.away_open().any(|i| i.id == id) {
            return;
        }
        self.memory_eased(id);
        self.keep(|i| i.id != id);
    }

    pub fn clear_finished(&mut self) {
        let saving = self.saving;
        self.keep(|i| !i.can_go() || saving == Some(i.id));
    }

    pub fn set_paused(&mut self, on: bool) {
        self.dirty |= self.paused != on;
        self.paused = on;
        if !on {
            self.paused_why = None;
            self.items.iter_mut().filter(|i| i.status == Status::Waiting).for_each(|i| i.error = None);
        }
    }

    pub fn file(&self) -> store::File {
        store::File {
            version: store::VERSION,
            save: self.saves_taken,
            paused: self.paused,
            paused_why: self.paused_why.clone(),
            next_id: self.next_id,
            items: self.items.iter().cloned().map(Item::into_saved).collect(),
            kept: self.kept.clone(),
        }
    }

    pub fn load(&mut self, file: store::File) {
        // Results of earlier runs do not start by themselves; what still waits does, and what comes after it.
        let waits = file.items.iter().position(|i| !i.status.finished() && i.away.is_none() && i.has_sound());
        let before = &file.items[..waits.unwrap_or(file.items.len())];
        let cursor = before.iter().rfind(|i| i.status.finished()).map(|i| i.id);
        let ended_before = file.items.iter().filter(|i| i.status.finished()).map(|i| i.id).collect();
        let file_holds = file.facts().into_iter().collect();
        *self = QueueState {
            items: file.items,
            kept: file.kept,
            paused: file.paused,
            commercial: self.commercial,
            paused_why: file.paused_why,
            next_id: file.next_id,
            loaded: true,
            dirty: false,
            dropped: std::mem::take(&mut self.dropped),
            saves_taken: self.saves_taken,
            place: self.place.take(),
            first_new: self.first_new,
            left_result: self.left_result.take(),
            saving: self.saving,
            refused: self.refused,
            ask_at: self.ask_at,
            loading: self.loading.take(),
            asks: None,
            chosen: None,
            measured: None,
            chooser: rest::chooser(),
            menu: None,
            open_row: None,
            cursor,
            ended_before,
            start_pressed: self.start_pressed,
            on_disk: file_holds,
            is_disk_full: false,
            play_req: None,
            #[cfg(test)]
            saves: None,
        };
    }

    /// True when it read a queue. The folder in use can change without a restart: in onboarding, or when the data moves.
    pub(super) fn follow(&mut self, data_dir: &FullPath, path: impl FnOnce() -> Option<FullPath>) -> bool {
        if self.loaded && self.is_of(data_dir) && !self.dirty {
            return false;
        }
        let was = self.place.as_ref().map(|place| &place.path);
        let Some(path) = path().filter(|path| Some(path) != was) else { return false };
        self.read(path);
        true
    }

    /// The data folder `from`, with the file of the queue in it, is `to` now.
    pub fn moved(&mut self, from: &FullPath, to: &FullPath) {
        let Some(place) = self.place.as_mut().filter(|place| place.path.parent().as_ref() == Some(from)) else {
            return;
        };
        place.path = to.join("queue.json");
        store::moved(&mut self.items, from, to);
        self.dirty = true;
    }

    /// What to write and where; a change made while the folder is away or another one stays to be saved.
    fn take_save(&mut self, path: impl FnOnce() -> Option<FullPath>) -> Option<(store::Place, store::File)> {
        if !self.dirty {
            return None;
        }
        let path = path()?;
        let place = self.place.clone().filter(|place| place.path == path)?;
        self.dirty = false;
        self.saves_taken += 1;
        Some((place, self.file()))
    }

    /// The question about removing goes when the user does something else.
    pub fn stop_asking(&mut self) {
        self.asks = None;
    }

    /// The data folder of this queue; none while it is away or another one is in use.
    pub(super) fn data_dir(&self, path: impl FnOnce() -> Option<FullPath>) -> Option<FullPath> {
        let path = path()?;
        self.place.as_ref().filter(|place| place.path == path)?.path.parent()
    }

    /// [`Self::data_dir`] without a look at the disk.
    pub(super) fn is_of(&self, data_dir: &FullPath) -> bool {
        self.place.as_ref().is_some_and(|place| place.path.parent().as_ref() == Some(data_dir))
    }

    fn forget_dropped(&mut self, path: impl Fn() -> Option<FullPath>) {
        if self.dropped.is_empty() {
            return;
        }
        for (id, why) in std::mem::take(&mut self.dropped) {
            away::removed(self, id, why, &path);
        }
        // What held a result has stayed, and no row names it now.
        self.look_for_left_result();
    }

    pub fn save_again(&mut self) {
        self.dirty = true;
    }

    /// True when it is news that the disk is full.
    pub fn not_saved(&mut self, e: &io::Error) -> bool {
        self.dirty = true;
        let is_full = matches!(e.kind(), io::ErrorKind::StorageFull | io::ErrorKind::QuotaExceeded);
        std::mem::replace(&mut self.is_disk_full, is_full) != is_full
    }

    /// The file says this, whatever happens to the app now.
    pub fn saved(&mut self, facts: Vec<store::Fact>) {
        self.on_disk.extend(facts);
        self.is_disk_full = false;
    }

    pub(super) fn is_end_saved(&self, reference: &str) -> bool {
        self.on_disk.contains(&store::Fact::Ended(reference.to_owned()))
    }

    pub(super) fn is_check_saved(&self, reference: &str) -> bool {
        self.on_disk.contains(&store::Fact::Checked(reference.to_owned()))
    }

    pub(super) fn is_start_saved(&self, reference: &str) -> bool {
        self.on_disk.contains(&store::Fact::Starting(reference.to_owned()))
    }

    /// The item waits, and what is added now is made in its mode: Personal work would wait with it for a license.
    pub fn takes_more(&self, item: &Item) -> bool {
        item.status == Status::Waiting && item.commercial == self.commercial
    }

    /// Reads the queue of the data folder now in use.
    fn read(&mut self, path: FullPath) {
        let (file, unreadable) = store::open(&path, &t("queue.engine_stopped"));
        let to = path.parent();
        let from = self.place.replace(store::Place::new(path, unreadable)).and_then(|place| place.path.parent());
        let moved = |file: &store::File| file.items.iter().any(|i| self.items.iter().any(|own| own.same(i)));
        match file {
            Some(file) if !moved(&file) => self.join(file),
            file => {
                match (file, from, &to) {
                    (Some(_), Some(from), Some(to)) => store::moved(&mut self.items, &from, to),
                    (_, None, Some(to)) => {
                        let early = self.items.iter().filter(|i| i.away.is_some());
                        away::clear(to, early.map(|i| i.id).collect());
                    }
                    _ => {}
                }
                self.dirty |= !(self.items.is_empty() && self.kept.is_empty());
                self.loaded = true;
            }
        }
        if let Some(to) = &to {
            self.next_id = self.next_id.max(away::free_id(to));
        }
        self.first_new = self.next_id;
        self.look_for_left_result();
    }

    pub(super) fn look_for_left_result(&mut self) {
        let data = self.place.as_ref().and_then(|place| place.path.parent());
        let is_own = |id, file: &str| self.get(id).is_some_and(|item| item.may_have_made(file));
        self.left_result = data.and_then(|data| away::left_result(&data, is_own));
    }

    /// The items added in this run keep their ids: a job may be making one of them.
    fn join(&mut self, mut file: store::File) {
        let new: Vec<Item> = self.items.iter().filter(|i| i.id >= self.first_new).cloned().collect();
        let added = !new.is_empty();
        let own: Vec<u64> = new.iter().map(|i| i.id).collect();
        let ended = new.iter().rfind(|i| i.status.finished()).map(|i| i.id);
        let cursor = self.cursor.filter(|id| new.iter().any(|i| i.id == *id)).or(ended);
        if added {
            if let Some(data) = self.place.as_ref().and_then(|place| place.path.parent()) {
                let away = |items: &[Item]| items.iter().filter(|i| i.away.is_some()).map(|i| i.id).collect();
                away::renumber(&data, away(&file.items), self.next_id);
                away::clear(&data, away(&new));
            }
            file.items.iter_mut().for_each(|i| {
                i.id += self.next_id;
                let awaits = i.book.iter_mut().flat_map(|b| b.awaits.values_mut());
                awaits.for_each(|awaited| awaited.item += self.next_id);
            });
            file.next_id += self.next_id;
            let by_user = file.paused && file.paused_why.is_none() || self.paused && self.paused_why.is_none();
            file.paused |= self.paused;
            file.paused_why = file.paused_why.or(self.paused_why.take()).filter(|_| !by_user);
            file.items.extend(new);
        }
        self.load(file);
        self.ended_before.retain(|id| !own.contains(id));
        self.cursor = cursor.or(self.cursor);
        self.dirty = added;
    }

    /// The engine cannot take the item now; it is asked again after the engine's next message.
    pub fn refuse(&mut self, id: u64) {
        self.put_back(id);
        self.refused = true;
    }

    /// The engine says that a model still loads. False once that takes too long to believe.
    pub fn still_loads(&mut self, id: u64, now: f64) -> bool {
        let same = self.loading.take().filter(|l| l.item == id && now - l.asked < 6.0 * ASK_AGAIN_S);
        let since = same.map_or(now, |l| l.since);
        let waits = now - since < LOADING_LIMIT_S;
        self.loading = waits.then_some(Loading { item: id, since, asked: now });
        waits
    }

    /// The engine has just said so of an item, whatever its status shows.
    fn waits_for_loading(&self) -> bool {
        self.refused && self.loading.is_some()
    }

    fn change(&mut self, id: u64, change: impl FnOnce(&mut Item)) {
        if let Some(item) = self.items.iter_mut().find(|i| i.id == id) {
            let had_ended = item.status.finished();
            change(item);
            if item.status.finished() != had_ended {
                item.ended = (!had_ended).then(|| history::now_unix() as i64);
            }
            self.dirty = true;
        }
    }

    /// An item that ended in silence: the player goes past it.
    pub fn pass(&mut self, id: u64) {
        let at = |id| self.items.iter().position(|i| i.id == id);
        if at(id) > self.cursor.and_then(at) && self.get(id).is_some_and(|i| i.status.finished()) {
            self.cursor = Some(id);
        }
    }

    /// The item is made again: the player has not played it yet.
    fn play_again(&mut self, id: u64) {
        if self.cursor == Some(id) {
            let at = self.items.iter().position(|i| i.id == id);
            self.cursor = at.and_then(|at| at.checked_sub(1)).map(|before| self.items[before].id);
        }
    }

    fn keep(&mut self, mut keep: impl FnMut(&Item) -> bool) {
        let before = self.items.len();
        let (mut last_kept, mut cursor) = (None, self.cursor);
        self.items.retain(|i| {
            let kept = keep(i);
            if kept {
                last_kept = Some(i.id);
            } else if i.away.is_some() {
                self.dropped.push((i.id, i.why_folder_goes()));
            }
            if self.cursor == Some(i.id) {
                cursor = last_kept;
            }
            kept
        });
        self.cursor = cursor;
        self.dirty |= self.items.len() != before;
    }

    fn full(&self) -> bool {
        self.items.iter().filter(|i| i.can_go()).count() >= KEEP_FINISHED
    }

    fn drop_oldest_finished(&mut self) {
        let mut extra = self.items.iter().filter(|i| i.can_go()).count().saturating_sub(KEEP_FINISHED);
        self.keep(|i| {
            let drop = extra > 0 && i.can_go() && !i.keeps_paid_parts();
            extra -= usize::from(drop);
            !drop
        });
    }
}

pub fn add(s: &mut AppState, new: New) -> u64 {
    let alone = no_texts(s);
    let elsewhere = new.away.is_some();
    let id = s.queue.add(new, history::now_unix());
    if elsewhere {
        return id;
    }
    if let Some(why) = s.queue.get(id).and_then(|item| lacks_model(s, item)) {
        shell::toast(s, Tone::Warning, why);
        return id;
    }
    if alone {
        play_last_next(s);
    }
    if to_make(s) > 1 || held_back(s) {
        say_added(s);
    }
    id
}

pub(super) fn say_added(s: &mut AppState) {
    let added = tf("queue.added", &[("n", &waiting(s).len())]);
    let said = std::iter::once(added).chain(view::paused_note(s)).collect::<Vec<_>>().join(" ");
    shell::toast(s, Tone::Neutral, said);
}

/// What was added in Commercial mode is not made as personal because the license is gone: it waits for the license.
pub(super) fn waits_for_license(s: &AppState, item: &Item) -> bool {
    let its_own = |i: &Item| {
        let method = i.job.as_ref().map_or("tts.generate", |job| job.method);
        i.commercial && (i.kind == Kind::Book || mimvox_api::needs_license(method, &i.params))
    };
    // A book is not read before its voices are made.
    let voices = || item.book.iter().filter(|b| !b.begun).flat_map(|b| b.awaits.values());
    let voice_waits = || {
        voices()
            .filter(|v| v.voice.is_none())
            .filter_map(|v| s.queue.get(v.item))
            .any(|i| !i.status.finished() && its_own(i))
    };
    item.status == Status::Waiting && license::is_lost(s) && (its_own(item) || voice_waits())
}

/// Why this computer cannot make the item: its model is not installed.
pub(super) fn lacks_model(s: &AppState, item: &Item) -> Option<String> {
    if item.kind == Kind::Book {
        return book::turn::lacks_model(s, item);
    }
    voicemodels::row_lacks(s, item.kind, item.params["model"].as_str()?, to_cloud::may_go(item))
}

/// The item waits for something that no turn brings, and holds nothing up.
fn is_held(s: &AppState, item: &Item) -> bool {
    item.status == Status::Waiting && (waits_for_license(s, item) || lacks_model(s, item).is_some())
}

/// Whether anything in the queue, of the app or of the API, waits for the license.
pub(super) fn has_license_waits(s: &AppState) -> bool {
    s.queue.items.iter().any(|i| waits_for_license(s, i)) || s.api.line.iter().any(|i| i.waits_for_license)
}

/// The app's item that is made next.
pub(super) fn next(s: &AppState) -> Option<u64> {
    s.queue.items.iter().find(|i| can_start(s, i)).map(|i| i.id)
}

fn can_start(s: &AppState, item: &Item) -> bool {
    item.status == Status::Waiting && !is_held(s, item)
}

/// The queue plays only texts, so nothing else keeps a text from being the next to play.
fn no_texts(s: &AppState) -> bool {
    let open = |i: &Item| i.kind == Kind::Speak && i.away.is_none() && (i.status == Status::Running || can_start(s, i));
    !s.queue.items.iter().any(open)
}

/// Says that the book `key` was sent before.
pub fn book_again(s: &AppState, key: u64) -> Option<String> {
    let item = s.queue.same_book(key)?;
    Some(std::iter::once(t("cloud.book_again")).chain(item.came()).collect::<Vec<_>>().join(" "))
}

/// The message goes away by itself; the item says it until its row goes.
pub(super) fn may_lack_words(s: &mut AppState, item: Option<u64>, unsaid: &[String]) {
    if unsaid.is_empty() {
        return;
    }
    let more = if unsaid.len() > PLACES_SAID { " / …" } else { "" };
    let places = unsaid.iter().take(PLACES_SAID).map(|text| beginning(text)).collect::<Vec<_>>().join(" / ");
    let says = tf("queue.unsaid", &[("places", &(places + more))]);
    if let Some(item) = item.and_then(|id| s.queue.get(id)) {
        let (id, said) = (item.id, item.error.iter().chain([&says]).cloned().collect::<Vec<_>>().join(" "));
        s.queue.noted(id, said);
    }
    shell::toast(s, Tone::Warning, says);
}

fn beginning(text: &str) -> String {
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let Some((end, _)) = text.char_indices().nth(40) else { return text };
    let cut = &text[..end];
    format!("{}…", cut.rsplit_once(' ').map_or(cut, |(words, _)| words))
}

/// A result of the cloud does not start by itself.
pub(super) fn arrived(s: &mut AppState, id: u64, made: Made) {
    s.queue.done(id, made);
    if listen::next(s, false) == listen::Next::File(id) {
        s.queue.cursor = Some(id);
    }
}

pub fn retry(s: &mut AppState, id: u64) {
    if !s.queue.get(id).is_some_and(|item| jobs::can_try_again(s, item)) {
        return;
    }
    waits_again(s, id, |queue| queue.retry(id));
}

pub fn remove(s: &mut AppState, id: u64) {
    if s.queue.get(id).is_some_and(Item::made_elsewhere) {
        cloud::discard(s, id);
    } else {
        s.queue.remove(id);
    }
}

pub fn make_here(s: &mut AppState, id: u64) {
    if !s.queue.get(id).is_some_and(|item| jobs::can_try_again(s, item)) {
        return;
    }
    waits_again(s, id, |queue| queue.make_here(id));
}

fn waits_again(s: &mut AppState, id: u64, change: impl FnOnce(&mut QueueState)) {
    let alone = no_texts(s);
    book::samples::asked_again(s, id);
    change(&mut s.queue);
    if alone && !no_texts(s) {
        play_last_next(s);
    }
}

pub fn retry_failed(s: &mut AppState) {
    let failed = |i: &&Item| i.status == Status::Failed && !i.is_refused();
    let failed: Vec<u64> = s.queue.items.iter().filter(failed).map(|i| i.id).collect();
    for id in failed {
        retry(s, id);
    }
}

pub(super) fn start_pressed(s: &mut AppState, row: Option<u64>) {
    s.queue.start_pressed = Some(StartPress { row, at: shell::clock_now(s) });
}

/// The press on Stop was meant for the button that was there a moment ago.
pub(super) fn stop_too_soon(s: &AppState, row: Option<u64>) -> bool {
    s.queue.start_pressed.is_some_and(|press| press.row == row && shell::clock_now(s) - press.at < SECOND_PRESS_S)
}

/// The queue starts nothing now, however many items wait.
fn held_back(s: &AppState) -> bool {
    s.queue.paused || modules::busy_job(s).is_some() || line_goes_first(s)
}

/// What is added now waits its turn.
pub(super) fn waits_turn(s: &AppState) -> bool {
    to_make(s) > 0 || held_back(s)
}

/// The last item is the only one to make: it is the next to play, unless an item of the queue plays now.
fn play_last_next(s: &mut AppState) {
    let playing = s.playbar.now.as_ref().filter(|n| n.status == playbar::Status::Playing);
    let (plays, item_plays) = (playing.is_some(), playing.is_some_and(|n| n.item.is_some()));
    if item_plays || !s.settings.autoplay {
        return;
    }
    s.queue.cursor = s.queue.items.iter().rev().nth(1).map(|i| i.id);
    s.playbar.listening = true;
    if !(plays && held_back(s)) {
        shell::stop_audio(s);
    }
}

/// The app's items and the jobs of the API's line that wait or are being made.
pub(super) fn open(s: &AppState) -> usize {
    s.queue.open() + line_running(s).count() + s.api.line.iter().filter(|i| i.state == LineState::Waiting).count()
}

/// As [`open`], without what the cloud makes and what waits for it, for the license or for a model.
fn to_make(s: &AppState) -> usize {
    let own = s.queue.items.iter().filter(|i| is_held(s, i)).count();
    open(s) - s.queue.away_open().count() - own - s.api.line.iter().filter(|i| i.is_held()).count()
}

/// The jobs of the line that run, without those that have a row of the app's own: it adds one for every book, training
/// and search for speakers that another program starts.
fn line_running(s: &AppState) -> impl Iterator<Item = &LineItem> {
    let own = s.queue.running().and_then(|id| s.queue.get(id)).map(|i| i.kind);
    let has_row = move |method: &str| match own {
        Some(Kind::Cast) => method == "book.cast",
        Some(Kind::Book) => method.starts_with("book.") && method != "book.cast",
        Some(Kind::Train) => method.starts_with("train."),
        _ => false,
    };
    s.api.line.iter().filter(move |i| i.state == LineState::Running && !has_row(&i.method))
}

#[derive(Clone, Copy)]
enum Turn<'a> {
    Own(&'a Item),
    Line(&'a LineItem),
}

/// What waits, in the order it is made: while the oldest waiting item is the app's, the first one of the app's list has
/// the turn, whenever it was added itself.
fn waiting(s: &AppState) -> Vec<Turn<'_>> {
    let own: Vec<&Item> = s.queue.items.iter().filter(|i| i.status == Status::Waiting).collect();
    let mut line = s.api.line.iter().filter(|i| i.state == LineState::Waiting).rev().peekable();
    let mut turns = Vec::new();
    let mut oldest = f64::INFINITY;
    for item in own.into_iter().rev() {
        if !is_held(s, item) {
            oldest = oldest.min(item.added);
        }
        turns.extend(std::iter::from_fn(|| line.next_if(|job| job.added > oldest)).map(Turn::Line));
        turns.push(Turn::Own(item));
    }
    turns.extend(line.map(Turn::Line));
    turns.reverse();
    turns
}

fn waits_since(s: &AppState) -> Option<f64> {
    oldest(s, |i| can_start(s, i))
}

/// With the item that was sent: the engine may still refuse it, and a job of the line could take its turn meanwhile.
fn takes_turn_since(s: &AppState) -> Option<f64> {
    oldest(s, |i| i.status == Status::Running && i.away.is_none() || can_start(s, i))
}

fn oldest(s: &AppState, of: impl Fn(&Item) -> bool) -> Option<f64> {
    s.queue.items.iter().filter(|i| of(i)).map(|i| i.added).reduce(f64::min)
}

/// The line asks the same question the other way around, so exactly one of the two has the turn: of two added at once,
/// the line's goes.
fn line_goes_first(s: &AppState) -> bool {
    api::line_waits_since(s).is_some_and(|job| waits_since(s).is_some_and(|own| job <= own))
}

/// The line starts nothing. It goes on by itself between two jobs, so what waits for a free engine would wait for all
/// of them.
pub(super) fn holds_line(s: &AppState) -> bool {
    s.queue.paused || receiver::on(s) || license::waits_for_the_engine(s) || setuprun::restart_waits(s)
}

pub fn pump(s: &mut AppState) -> bool {
    if s.queue.paused
        || s.queue.refused
        || !matches!(s.shell.engine, EngineStatus::Ready { .. })
        || s.queue.running().is_some()
        || modules::busy_job(s).is_some()
        || receiver::on(s)
    {
        return false;
    }
    let mut changed = false;
    while let Some(item) = next(s).and_then(|id| s.queue.get(id)).cloned() {
        if line_goes_first(s) {
            break;
        }
        let started = match item.kind {
            Kind::Speak => speak::start(s, &item),
            Kind::Book => book::turn::begin(s, &item),
            kind => jobs::maker(kind).is_some_and(|maker| (maker.begin)(s, &item)),
        };
        if started {
            s.queue.started(item.id);
            return true;
        }
        // An item that cannot be made has failed by now, and the next one gets the turn.
        if next(s) == Some(item.id) {
            break;
        }
        changed = true;
    }
    changed
}

/// What to write now, and where. What waits for the file fails while there is no place for one.
pub(super) fn to_save(
    s: &mut AppState,
    path: impl FnOnce() -> Option<FullPath>,
) -> Option<(store::Place, store::File)> {
    let save = s.queue.take_save(path);
    if save.is_none() && s.queue.dirty {
        parts::turn::not_saved(s);
        parts::save::queue_has_no_place(s);
    }
    save
}

/// What became of a save. True when it let a task start or fail. One into a folder that is not in use anymore says
/// nothing of the queue here.
pub(super) fn saved(s: &mut AppState, written: store::Written) -> bool {
    if s.queue.place.as_ref().is_none_or(|place| place.path != written.path) {
        return false;
    }
    let failed = written.saved.is_err();
    match written.saved {
        Ok(facts) => s.queue.saved(facts),
        Err(e) => _ = s.queue.not_saved(&e),
    }
    // A task that changed since is in the next save.
    let as_now = written.running.as_ref().is_some_and(|item| s.queue.get(item.id) == Some(item));
    let waits = as_now && parts::turn::began_before(s, written.save);
    let begins = waits && if failed { parts::turn::not_saved(s) } else { parts::turn::saved(s) };
    parts::save::queue_saved(s, written.save, failed) || begins
}

/// Saves the queue there, as the app does after a change.
#[cfg(test)]
pub(super) fn save_to(s: &mut AppState, folder: &store::Folder) {
    s.queue.place = Some(store::Place::new(folder.path(), false));
    if let Some((place, file)) = to_save(s, || Some(folder.path())) {
        let written = store::write(&place, file);
        saved(s, written);
    }
}

/// Written before it returns: the app is about to close.
pub fn save_now(s: &mut AppState) {
    parts::turn::closing(s);
    let own = s.queue.place.as_ref().map(|place| place.path.clone());
    let scripted = s.shell.scripted();
    // Once more after a write that failed, also one that was under way.
    for _ in 0..2 {
        if let Some((place, file)) = s.queue.take_save(|| if scripted { own.clone() } else { store::path() }) {
            store::save_next(place, file);
        }
        if store::finish() {
            break;
        }
        s.queue.save_again();
    }
}

pub fn asks_again_at(s: &AppState) -> Option<f64> {
    s.queue.ask_at
}

/// The queue's file, as a save writes it.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_save(path: FullPath, file: store::File) {
    store::save(&store::Place::new(path, false), file).unwrap();
}

/// The queue of an app that starts with this file.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_read(path: FullPath) -> QueueState {
    let mut queue = QueueState::default();
    queue.read(path);
    queue.saves = Some(Vec::new());
    queue
}

pub fn settle(s: &mut AppState) -> bool {
    if !s.shell.scripted() {
        // Before another folder's queue is read: the ids are of this one.
        s.queue.forget_dropped(store::path);
    }
    let mut read = !s.shell.scripted() && s.queue.follow(&s.shell.data_dir, store::path);
    read |= train::turn::listed(s);
    s.queue.commercial = !license::makes_personal(s);
    if s.queue.ask_at.is_some_and(|at| at <= s.shell.now) {
        s.queue.refused = false;
    }
    let started = pump(s);
    let books = s.queue.away_books();
    api::tell_line(
        s,
        api::Told { waits_since: takes_turn_since(s), held: holds_line(s), mode: license::for_line(s), books },
    );
    // After it: a paused queue holds what was saved too.
    read |= api::keep_line(s);
    s.queue.ask_at = s.queue.refused.then(|| s.queue.ask_at.unwrap_or(s.shell.now + ASK_AGAIN_S));
    let turned = rest::follow(s);
    save(s);
    read || started || turned
}

/// Writes what changed since the last time.
pub(super) fn save(s: &mut AppState) {
    #[cfg(test)]
    if let Some(mut saves) = s.queue.saves.take() {
        saves.extend(std::mem::take(&mut s.queue.dirty).then(|| s.queue.file()));
        s.queue.saves = Some(saves);
        return;
    }
    if !s.shell.scripted()
        && let Some((place, file)) = to_save(s, store::path)
    {
        store::save_in_background(place, file, |written| {
            let has_facts = written.saved.as_ref().is_ok_and(|facts| !facts.is_empty());
            let tell = move |s: &mut AppState| {
                let was_full = s.queue.is_disk_full;
                if saved(s, written) {
                    events::post(|_| ());
                }
                s.queue.is_disk_full != was_full
            };
            // Not quietly: `settle` goes to the server next.
            if has_facts { events::post_if(tell) } else { events::post_quietly(tell) }
        });
    }
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    if matches!(msg, EngineMsg::Event(_) | EngineMsg::Ready(_)) {
        s.queue.refused = false;
    }
    let ends = |ev: &crate::engine::protocol::Event| !ev.event.ends_with("progress");
    if s.queue.full() && matches!(msg, EngineMsg::Event(ev) if ends(ev)) {
        redub::turn::keep_lines(s);
    }
    measure::on_engine(s, msg);
}

/// As when a job of the book `id` ended with so many of its chapters.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_came(s: &mut AppState, id: u64, came: usize, all: usize) {
    s.queue.away_mut(id, |away| {
        let chapters = away.chapters.get_or_insert_default();
        (chapters.came, chapters.all) = (came, all);
        chapters.left = (came as u32..all as u32).collect();
    });
}

#[cfg(test)]
pub(super) mod tests {
    use super::*;
    use serde_json::json;

    pub(in crate::ui) fn new(text: &str) -> New {
        New {
            kind: Kind::Speak,
            text: text.into(),
            voice_id: "v".into(),
            voice: "V".into(),
            lang: "en".into(),
            preset: String::new(),
            params: json!({ "text": text }),
            accent: None,
            away: None,
        }
    }

    pub(super) fn away(kind: Kind, text: &str) -> New {
        let away = Away {
            reference: format!("ref-{text}"),
            job: Some(format!("job-{text}")),
            tier: 2,
            credits: 120,
            returned: 0,
            phase: Phase::Making,
            pct: 0.5,
            about_s: Some(60.0),
            seq: 7,
            have: vec!["a.wav".into()],
            cut: vec![],
            sizes: BTreeMap::new(),
            held: None,
            model: "zonos".into(),
            rev: 1,
            parts: 1,
            license: None,
            canceling: false,
            fault: None,
            unreported: false,
            chapters: None,
            checked: false,
            starting: false,
            was: None,
            normox: None,
        };
        New { kind, away: Some(away), ..new(text) }
    }

    fn made() -> Made {
        Made {
            path: "/o/a.mp3".into(),
            play: "/o/a.wav".into(),
            duration_s: 3.0,
            elapsed_s: Some(1.0),
            personal: false,
            made_by: None,
        }
    }

    #[test]
    fn items_run_in_the_order_they_were_added() {
        let mut q = QueueState::default();
        let (a, b) = (q.add(new("a"), 1.0), q.add(new("b"), 2.0));
        assert_eq!((q.first_waiting(), q.open()), (Some(a), 2));
        q.started(a);
        assert_eq!((q.running(), q.first_waiting()), (Some(a), Some(b)));
        q.done(a, made());
        assert_eq!((q.get(a).unwrap().status, q.running(), q.open()), (Status::Done, None, 1));
    }

    #[test]
    fn an_item_made_elsewhere_does_not_hold_the_local_queue() {
        let mut q = QueueState::default();
        let (cloud, local) = (q.add(away(Kind::Speak, "cloud"), 1.0), q.add(new("local"), 2.0));
        assert_eq!((q.get(cloud).unwrap().status, q.get(cloud).unwrap().starts), (Status::Running, 0));
        assert_eq!((q.running(), q.first_waiting()), (None, Some(local)));
        q.started(local);
        assert_eq!(q.running(), Some(local));
    }

    #[test]
    fn two_cloud_items_and_a_local_one_can_all_be_open() {
        let mut q = QueueState::default();
        let ids = [q.add(away(Kind::Speak, "a"), 1.0), q.add(new("b"), 2.0), q.add(away(Kind::Book, "c"), 3.0)];
        q.started(ids[1]);
        assert_eq!(q.open(), 3);
        assert_eq!(q.away_open().map(|i| i.id).collect::<Vec<_>>(), [ids[0], ids[2]]);
        q.failed(ids[0], "no".into());
        assert_eq!((q.open(), q.away_open().count()), (2, 1));
    }

    #[test]
    fn an_unfinished_cloud_item_cannot_be_removed() {
        let mut q = QueueState::default();
        let id = q.add(away(Kind::Speak, "a"), 1.0);
        q.remove(id);
        q.clear_finished();
        assert_eq!(texts(&q), ["a"]);
        q.stopped(id);
        q.remove(id);
        assert!(q.items.is_empty());
    }

    #[test]
    fn a_failed_cloud_speak_item_can_be_made_here() {
        for end in [|q: &mut QueueState, id| q.failed(id, "no".into()), QueueState::stopped] {
            let mut q = QueueState::default();
            let speak = q.add(away(Kind::Speak, "speak"), 1.0);
            let book = q.add(away(Kind::Book, "book"), 2.0);
            q.make_here(speak);
            assert_eq!((texts(&q), q.away_open().count()), (vec!["speak", "book"], 2), "both are still being made");
            end(&mut q, speak);
            end(&mut q, book);
            let was = q.get(book).unwrap().clone();
            q.make_here(book);
            q.make_here(speak);
            assert_eq!((texts(&q), q.get(book)), (vec!["book", "speak"], Some(&was)));
            let item = q.get(speak).unwrap();
            assert_eq!((&item.away, item.status, item.starts, &item.error), (&None, Status::Waiting, 0, &None));
            assert_eq!(q.first_waiting(), Some(speak));
        }
    }

    #[test]
    fn a_text_of_a_lost_job_is_made_here_by_the_model_that_was_chosen_since() {
        let mut q = QueueState::default();
        let id = q.add(new("a"), 1.0);
        q.goes_to_cloud(id, q.get(id).unwrap().clone(), away(Kind::Speak, "a").away.unwrap());
        q.failed(id, "no".into());
        q.change(id, |i| i.params["model"] = "omnivoice".into());
        q.make_here(id);
        let item = q.get(id).unwrap();
        assert_eq!(
            (item.status, &item.away, item.params["model"].as_str()),
            (Status::Waiting, &None, Some("omnivoice"))
        );
    }

    #[test]
    fn trying_again_does_not_bring_a_cloud_item_to_the_local_queue() {
        let mut q = QueueState::default();
        let id = q.add(away(Kind::Speak, "a"), 1.0);
        q.failed(id, "no".into());
        q.retry(id);
        assert_eq!((q.get(id).unwrap().status, q.first_waiting()), (Status::Failed, None));
    }

    #[test]
    fn only_an_item_made_elsewhere_has_its_progress_changed() {
        let mut q = QueueState::default();
        let (cloud, local) = (q.add(away(Kind::Speak, "a"), 1.0), q.add(new("b"), 2.0));
        q.load(q.file());
        q.away_mut(local, |_| panic!("it is made here"));
        assert!(!q.dirty);
        q.away_mut(cloud, |a| a.phase = Phase::Fetching);
        assert_eq!((q.get(cloud).unwrap().away.as_ref().unwrap().phase, q.dirty), (Phase::Fetching, true));
    }

    #[test]
    fn the_work_folder_moves_with_the_data_folder() {
        use crate::ui::away;
        let (from, to) = (store::Folder::new("work-from"), store::Folder::new("work-to"));
        let mut q = QueueState::default();
        assert!(away::made(&q, 1, || Some(from.path())).is_none(), "the queue was not read yet");
        q.read(from.path());
        let id = q.add(self::away(Kind::Speak, "a"), 1.0);
        let first = away::made(&q, id, || Some(from.path())).unwrap();
        assert!(first == from.dir().join("away/1") && first.is_dir());
        assert!(away::made(&q, id, || None).is_none(), "the data folder is away");
        assert!(away::made(&q, id, || Some(to.path())).is_none(), "the queue there was not read yet");

        to.write(&serde_json::to_string(&q.file()).unwrap());
        q.read(to.path());
        let second = away::made(&q, id, || Some(to.path())).unwrap();
        assert!(second == to.dir().join("away/1") && second.is_dir());
        assert!(away::folder(&AppState::default(), id).is_none(), "a scripted run makes no folder");
    }

    #[test]
    fn work_folders_follow_the_new_ids_of_another_queue() {
        use crate::ui::away;
        let (first, second) = (store::Folder::new("ids-one"), store::Folder::new("ids-two"));
        let mut theirs = QueueState::default();
        theirs.read(second.path());
        for text in ["x", "y", "z"] {
            let id = theirs.add(self::away(Kind::Speak, text), 1.0);
            away::made(&theirs, id, || Some(second.path())).unwrap().join("name").write(text).unwrap();
        }
        second.write(&serde_json::to_string(&theirs.file()).unwrap());

        let mut q = QueueState::default();
        q.read(first.path());
        let mine = q.add(self::away(Kind::Speak, "mine"), 2.0);
        q.read(second.path());
        for item in q.items.iter().filter(|i| i.id != mine) {
            let folder = away::made(&q, item.id, || Some(second.path())).unwrap();
            assert_eq!(folder.join("name").read_to_string().unwrap(), item.text);
        }
        assert!(!away::made(&q, mine, || Some(second.path())).unwrap().join("name").exists());
    }

    #[test]
    fn a_leftover_work_folder_is_not_taken_for_another_items() {
        use crate::ui::away;
        let (first, second) = (store::Folder::new("left-one"), store::Folder::new("left-two"));
        let mut theirs = QueueState::default();
        theirs.add(self::away(Kind::Speak, "theirs"), 1.0);
        second.write(&serde_json::to_string(&theirs.file()).unwrap());
        let left = |id: &str, name: &str| {
            let folder = second.dir().join("away").child(id).unwrap();
            folder.create_dir_all().unwrap();
            folder.child(name).unwrap().write("").unwrap();
        };
        // Theirs, id 1, becomes 1 + 3; ids 2 and 4 belong to no item there.
        left("1", "theirs");
        left("2", "stray");
        left("4", "stray");

        let mut q = QueueState::default();
        q.read(first.path());
        q.add(new("local"), 2.0);
        let mine = q.add(self::away(Kind::Speak, "mine"), 3.0);
        q.read(second.path());
        assert_eq!((mine, q.items[0].id), (2, 4));
        let has = |id, name| {
            let folder = away::made(&q, id, || Some(second.path())).unwrap();
            folder.child(name).unwrap().exists()
        };
        assert!(has(4, "theirs") && !has(4, "stray") && !has(mine, "stray"));
    }

    #[test]
    fn an_item_that_goes_or_is_made_here_loses_its_work_folder() {
        use crate::ui::away;
        type End = fn(&mut QueueState);
        let ends: [(&str, End); 4] = [
            ("removed", |q| q.remove(1)),
            ("cleared", |q| q.clear_finished()),
            ("made-here", |q| q.make_here(1)),
            ("limit", |q| {
                q.away_mut(1, |away| away.have.clear());
                for _ in 0..KEEP_FINISHED {
                    let id = q.add(new("x"), 2.0);
                    q.stopped(id);
                }
            }),
        ];
        for (name, end) in ends {
            let folder = store::Folder::new(name);
            let mut q = QueueState::default();
            q.read(folder.path());
            let made = |q: &QueueState, id| away::made(q, id, || Some(folder.path())).unwrap();
            q.add(self::away(Kind::Speak, "a"), 1.0);
            q.add(self::away(Kind::Speak, "still made"), 1.0);
            let (gone, kept) = (made(&q, 1), made(&q, 2));
            q.remove(1);
            q.forget_dropped(|| Some(folder.path()));
            assert!(gone.is_dir(), "{name}: it is still made");
            q.stopped(1);
            end(&mut q);
            q.forget_dropped(|| Some(folder.path()));
            assert!(!gone.exists() && kept.is_dir(), "{name}");
        }
    }

    #[test]
    fn a_refused_start_does_not_count() {
        let mut q = QueueState::default();
        let a = q.add(new("a"), 1.0);
        q.started(a);
        q.put_back(a);
        assert_eq!((q.get(a).unwrap().status, q.get(a).unwrap().starts), (Status::Waiting, 0));
    }

    #[test]
    fn the_third_interruption_fails_the_item() {
        let mut q = QueueState::default();
        let a = q.add(new("a"), 1.0);
        for _ in 0..2 {
            q.started(a);
            q.interrupted(a, "stopped".into());
            assert_eq!(q.get(a).unwrap().status, Status::Waiting);
        }
        q.started(a);
        q.interrupted(a, "stopped".into());
        assert_eq!((q.get(a).unwrap().status, q.get(a).unwrap().error.as_deref()), (Status::Failed, Some("stopped")));
    }

    #[test]
    fn trying_again_moves_the_item_to_the_end() {
        let mut q = QueueState::default();
        let (a, b) = (q.add(new("a"), 1.0), q.add(new("b"), 2.0));
        q.started(a);
        q.failed(a, "no".into());
        q.retry(a);
        let ids: Vec<u64> = q.items.iter().map(|i| i.id).collect();
        assert_eq!((ids, q.get(a).unwrap().status, q.get(a).unwrap().starts), (vec![b, a], Status::Waiting, 0));
    }

    #[test]
    fn a_waiting_item_made_next_goes_before_the_others_that_wait() {
        let mut q = QueueState::default();
        for text in ["done", "running", "a", "b", "c"] {
            q.add(new(text), 1.0);
        }
        q.started(1);
        q.done(1, made());
        q.started(2);
        q.cursor = Some(2);
        q.load(q.file());
        q.cursor = Some(2);
        for id in [1, 2, 3, 99] {
            q.make_next(id);
            assert_eq!((texts(&q), q.dirty), (vec!["done", "running", "a", "b", "c"], false), "{id}");
        }
        q.make_next(5);
        assert_eq!((texts(&q), q.dirty), (vec!["done", "running", "c", "a", "b"], true));
        assert_eq!((q.cursor, q.first_waiting()), (Some(2), Some(5)));
    }

    #[test]
    fn only_the_newest_finished_items_are_kept() {
        let mut q = QueueState::default();
        for n in 0..KEEP_FINISHED + 2 {
            let id = q.add(new("x"), n as f64);
            q.started(id);
            q.done(id, made());
        }
        let waiting = q.add(new("w"), 0.0);
        assert_eq!(q.items.len(), KEEP_FINISHED + 1);
        assert_eq!((q.items[0].id, q.items.last().unwrap().id), (3, waiting));
    }

    #[test]
    fn the_limit_never_drops_parts_that_were_paid_for() {
        let mut q = QueueState::default();
        let paid = q.add(self::away(Kind::Speak, "paid"), 0.0);
        q.failed(paid, "no".into());
        let canceled = q.add(self::away(Kind::Speak, "cancelled"), 0.0);
        q.stopped(canceled);
        for n in 0..KEEP_FINISHED + 2 {
            let id = q.add(new("x"), n as f64);
            q.stopped(id);
        }
        assert_eq!((q.items.len(), q.items[0].id, q.items[1].id), (KEEP_FINISHED, paid, canceled));
    }

    #[test]
    fn clearing_keeps_what_is_not_finished() {
        let mut q = QueueState::default();
        let (a, b) = (q.add(new("a"), 1.0), q.add(new("b"), 2.0));
        q.started(a);
        q.done(a, made());
        q.clear_finished();
        assert_eq!(q.items.iter().map(|i| i.id).collect::<Vec<_>>(), [b]);
    }

    fn texts(q: &QueueState) -> Vec<&str> {
        q.items.iter().map(|i| i.text.as_str()).collect()
    }

    #[test]
    fn another_folder_brings_its_queue_and_keeps_what_was_added_in_this_run() {
        let (first, second) = (store::Folder::new("first"), store::Folder::new("second"));
        let mut old = QueueState::default();
        old.add(new("old"), 1.0);
        first.write(&serde_json::to_string(&old.file()).unwrap());
        let mut picked = QueueState::default();
        picked.add(new("theirs"), 2.0);
        second.write(&serde_json::to_string(&picked.file()).unwrap());

        let mut q = QueueState::default();
        q.read(first.path());
        assert_eq!((texts(&q), q.dirty), (vec!["old"], false));
        let mine = q.add(new("mine"), 3.0);
        q.set_paused(true);
        q.read(second.path());
        assert_eq!((texts(&q), q.dirty, q.paused), (vec!["theirs", "mine"], true, true));
        assert_eq!(q.get(mine).unwrap().text, "mine", "its job knows it by this id");
        let next = q.add(new("next"), 4.0);
        let mut ids: Vec<u64> = q.items.iter().map(|i| i.id).collect();
        ids.sort_unstable();
        ids.dedup();
        assert_eq!((ids.len(), q.get(next).unwrap().text.as_str()), (3, "next"));
    }

    #[test]
    fn the_cursor_stays_on_an_item_of_this_run_when_the_folder_changes() {
        for (on_mine, after) in [(true, "mine"), (false, "ended")] {
            let (first, second) = (store::Folder::new("cursor-one"), store::Folder::new("cursor-two"));
            saved(&first, "old");
            saved(&second, "theirs");
            let mut q = QueueState::default();
            q.read(first.path());
            let (mine, ended) = (q.add(new("mine"), 2.0), q.add(new("ended"), 3.0));
            q.stopped(mine);
            q.stopped(ended);
            q.cursor = Some(if on_mine { mine } else { 1 });
            q.read(second.path());
            assert_eq!(q.get(q.cursor.unwrap()).unwrap().text, after);
        }
    }

    fn saved(folder: &store::Folder, text: &str) {
        let mut q = QueueState::default();
        q.add(new(text), 1.0);
        folder.write(&serde_json::to_string(&q.file()).unwrap());
    }

    #[test]
    fn the_queue_is_read_again_only_when_the_folder_changes() {
        let (first, second) = (store::Folder::new("one"), store::Folder::new("two"));
        saved(&first, "first");
        saved(&second, "second");
        let mut q = QueueState::default();
        assert!(q.follow(&first.dir(), || Some(first.path())));
        assert!(!q.follow(&first.dir(), || panic!("looked up with nothing to save")));
        q.set_paused(true);
        assert!(!q.follow(&first.dir(), || Some(first.path())));
        assert!(q.take_save(|| Some(second.path())).is_none() && q.dirty, "never over a queue that was not read");
        assert!(q.take_save(|| Some(first.path())).is_some() && !q.dirty);

        assert!(q.follow(&second.dir(), || Some(second.path())));
        assert_eq!(texts(&q), ["second"]);
    }

    #[test]
    fn a_queue_that_starts_anew_takes_no_number_of_a_folder_that_is_there() {
        for text in [None, Some("damaged")] {
            let folder = store::Folder::new("numbers");
            let data = folder.dir();
            text.into_iter().for_each(|text| folder.write(text));
            for name in ["2", "14", "notes"] {
                data.join("away").child(name).unwrap().create_dir_all().unwrap();
            }
            let mut q = QueueState::default();
            assert!(q.follow(&data, || Some(folder.path())));
            assert_eq!(q.add(new("a"), 1.0), 15, "{text:?}");
        }
    }

    /// An item can be added before the first look at the folder: it has an id from an empty queue.
    #[test]
    fn a_trained_voice_of_a_lost_queue_is_in_no_new_items_folder() {
        use crate::ui::away;
        let readable = serde_json::to_string(&{
            let mut q = QueueState::default();
            for n in 1..=3 {
                q.add(self::away(Kind::Train, &format!("theirs {n}")), 1.0);
            }
            q.items.retain(|item| item.id == 3);
            q.file()
        });
        for text in [None, Some("damaged".to_owned()), Some(readable.unwrap())] {
            let folder = store::Folder::new("early");
            let data = folder.dir();
            text.iter().for_each(|text| folder.write(text));
            for id in ["1", "4"] {
                let old = data.join("away").child(id).unwrap();
                old.create_dir_all().unwrap();
                old.join(away::TRAINED).write(format!("old {id}")).unwrap();
            }
            let mut q = QueueState::default();
            let early = q.add(self::away(Kind::Train, "early"), 2.0);
            assert_eq!(early, 1);
            assert!(q.follow(&data, || Some(folder.path())));
            q.add(self::away(Kind::Train, "late"), 3.0);
            for item in &q.items {
                let own = away::made(&q, item.id, || Some(folder.path())).unwrap();
                assert!(!own.join(away::TRAINED).exists(), "{text:?}: {}", item.text);
            }
            let folders = data.join("away").read_dir().unwrap();
            let mut old: Vec<_> =
                folders.filter_map(|(folder, _)| folder.join(away::TRAINED).read_to_string().ok()).collect();
            old.sort();
            assert_eq!(old, ["old 1", "old 4"], "{text:?}");
        }
    }

    #[test]
    fn a_trained_voice_that_no_item_has_is_named_until_its_file_is_gone() {
        use crate::ui::away;
        let folder = store::Folder::new("left-voice");
        let mut q = QueueState::default();
        q.follow(&folder.dir(), || Some(folder.path()));
        let id = q.add(self::away(Kind::Train, "a"), 1.0);
        let file = away::made(&q, id, || Some(folder.path())).unwrap().join(away::TRAINED);
        file.write("PK").unwrap();
        folder.write(&serde_json::to_string(&q.file()).unwrap());
        for (text, left) in [(None, None), (Some("damaged"), Some(&file))] {
            text.into_iter().for_each(|text| folder.write(text));
            let mut q = QueueState::default();
            q.follow(&folder.dir(), || Some(folder.path()));
            assert_eq!(q.left_result.as_ref(), left);
            if left.is_some() {
                file.remove_file().unwrap();
                q.look_for_left_result();
                assert_eq!(q.left_result, None);
            }
        }
    }

    #[test]
    fn an_item_made_here_does_not_hide_the_trained_voice_in_a_folder_with_its_number() {
        use crate::ui::away;
        let folder = store::Folder::new("left-number");
        saved(&folder, "made here");
        let left = folder.dir().join("away/1");
        left.create_dir_all().unwrap();
        left.join(away::TRAINED).write("PK").unwrap();
        let mut q = QueueState::default();
        q.follow(&folder.dir(), || Some(folder.path()));
        assert_eq!((q.items[0].id, &q.left_result), (1, &Some(left.join(away::TRAINED))));
    }

    #[test]
    fn an_item_that_goes_takes_no_trained_voice_of_another_with_it() {
        use crate::ui::away;
        for (kind, has_job) in [(Kind::Train, false), (Kind::Speak, true), (Kind::Train, true)] {
            let folder = store::Folder::new("left-gone");
            let mut q = QueueState::default();
            q.read(folder.path());
            let id = q.add(self::away(kind, "a"), 1.0);
            q.away_mut(id, |away| away.job = away.job.take().filter(|_| has_job));
            let file = away::made(&q, id, || Some(folder.path())).unwrap().join(away::TRAINED);
            file.write("PK").unwrap();
            q.trained(id, None);
            let is_own = kind == Kind::Train;
            let why = if is_own { away::Why::Agreed } else { away::Why::Placed };
            assert_eq!(q.get(id).unwrap().why_folder_goes(), (why, is_own && has_job));
            q.stopped(id);
            q.remove(id);
            q.forget_dropped(|| Some(folder.path()));
            assert_eq!(file.is_file(), !(kind == Kind::Train && has_job), "{kind:?} {has_job}");
        }
    }

    #[test]
    fn a_trained_voice_is_named_while_the_item_with_its_number_is_there_and_once_it_is_moved() {
        use crate::ui::away::{self, pack};
        let folder = store::Folder::new("left-moved");
        let mut s = AppState::default();
        s.away.root = Some(folder.dir());
        s.shell.asked = Some(Vec::new());
        s.shell.set_engine(shell::EngineStatus::Ready { device: None, tts: None, rvc: None });
        s.queue.read(folder.path());
        let id = s.queue.add(self::away(Kind::Speak, "a"), 1.0);
        let left = away::folder(&s, id).unwrap().join(away::TRAINED);
        left.write("PK").unwrap();
        s.queue.look_for_left_result();
        assert_eq!(s.queue.left_result.as_ref(), Some(&left));
        assert!(pack::start(
            &mut s,
            id,
            pack::speak(serde_json::json!({ "voice_id": "anna", "text": "Hi." }), "zonos")
        ));
        let kept = folder.dir().join("away/1-kept-1").join(away::TRAINED);
        assert_eq!((left.exists(), s.queue.left_result.as_ref()), (false, Some(&kept)));
    }

    #[test]
    fn a_result_that_stays_when_its_row_goes_is_named_above_the_list() {
        use crate::ui::away;
        for name in ["out-0000.wav", away::TRAINED] {
            let folder = store::Folder::new("left-row");
            let mut q = QueueState::default();
            q.read(folder.path());
            let id = q.add(self::away(Kind::Speak, "a"), 1.0);
            let file = away::made(&q, id, || Some(folder.path())).unwrap().join(name);
            file.write("x").unwrap();
            q.away_mut(id, |away| away.have.clear());
            q.stopped(id);
            q.remove(id);
            q.forget_dropped(|| Some(folder.path()));
            assert!(file.is_file() && q.left_result.as_ref() == Some(&file), "{name}: {:?}", q.left_result);
        }
    }

    #[test]
    fn a_folder_that_was_away_does_not_bring_removed_items_back() {
        let (folder, fallback) = (store::Folder::new("away"), store::Folder::new("fallback"));
        saved(&folder, "a");
        let mut q = QueueState::default();
        q.follow(&folder.dir(), || Some(folder.path()));
        q.remove(1);
        assert!(!q.follow(&fallback.dir(), || None));
        assert!(q.take_save(|| None).is_none() && q.dirty);

        assert!(!q.follow(&folder.dir(), || Some(folder.path())));
        assert!(q.items.is_empty());
        let (place, file) = q.take_save(|| Some(folder.path())).unwrap();
        assert!(place.path == folder.path() && file.items.is_empty());
    }

    #[test]
    fn a_queue_that_moved_with_its_folder_is_not_doubled() {
        let (from, to) = (store::Folder::new("from"), store::Folder::new("to"));
        let mut q = QueueState::default();
        q.read(from.path());
        q.add(new("a"), 1.1);
        q.add(new("b"), 2.2);
        to.write(&serde_json::to_string(&q.file()).unwrap());
        q.remove(2);
        q.read(to.path());
        assert_eq!((texts(&q), q.dirty), (vec!["a"], true));
    }

    /// An empty queue is in the file, which moves with the data folder before the first save with these jobs.
    #[test]
    fn a_job_that_the_file_does_not_have_yet_moves_with_the_data_folder() {
        for (kind, method) in [(Kind::Takes, "parts.make"), (Kind::Dub, "redub.dub")] {
            let (from, to) = (store::Folder::new("moves-from"), store::Folder::new("moves-to"));
            let [old, new] = [&from, &to].map(|folder| folder.dir().plain().unwrap().join("outputs").join("a.wav"));
            let empty = serde_json::to_string(&QueueState::default().file()).unwrap();
            [&from, &to].iter().for_each(|folder| folder.write(&empty));
            let mut q = QueueState::default();
            q.follow(&from.dir(), || Some(from.path()));
            let params = json!({ "path": old, "sha256": "a1" });
            let id = q.add_job(
                jobs::NewJob { kind, method, params, source: Some(old.clone()), ..jobs::tests::job("a") },
                1.0,
            );
            q.moved(&from.dir(), &to.dir());
            q.follow(&to.dir(), || Some(to.path()));
            let item = q.get(id).unwrap();
            assert_eq!((&item.params["path"], item.job.as_ref().unwrap().source.as_ref()), (&json!(new), Some(&new)));
            let (place, file) = q.take_save(|| Some(to.path())).expect("the new folder has no file with it");
            assert_eq!((place.path, file.items.len()), (to.path(), 1), "{method}");
        }
    }

    #[test]
    fn a_folder_without_a_readable_queue_takes_the_one_in_memory() {
        let (from, to, damaged) = (store::Folder::new("held"), store::Folder::new("none"), store::Folder::new("bad"));
        let mut old = QueueState::default();
        old.add(new("a"), 1.0);
        from.write(&serde_json::to_string(&old.file()).unwrap());
        damaged.write("{");
        let mut q = QueueState::default();
        q.read(from.path());
        for folder in [to, damaged] {
            q.dirty = false;
            q.read(folder.path());
            assert_eq!((texts(&q), q.dirty), (vec!["a"], true));
        }
    }

    #[test]
    fn every_change_is_to_be_saved_and_a_loaded_queue_is_not() {
        let changes: [fn(&mut QueueState); 10] = [
            |q| {
                q.add(new("b"), 2.0);
            },
            |q| q.started(1),
            |q| q.put_back(1),
            |q| q.done(1, made()),
            |q| q.failed(1, "no".into()),
            |q| q.stopped(1),
            |q| q.interrupted(1, "stopped".into()),
            |q| q.set_paused(true),
            |q| q.out_of_memory(1, "no room".into()),
            |q| q.remove(1),
        ];
        let mut q = QueueState::default();
        q.add(new("a"), 1.0);
        for (n, change) in changes.iter().enumerate() {
            q.load(q.file());
            assert!(!q.dirty, "{n}: load");
            change(&mut q);
            assert!(q.dirty, "{n}");
        }
        q.add(new("c"), 3.0);
        let finished: [fn(&mut QueueState); 2] = [|q| q.retry(2), |q| q.clear_finished()];
        for change in finished {
            q.failed(2, "no".into());
            q.load(q.file());
            change(&mut q);
            assert!(q.dirty);
        }
    }
}

#[cfg(test)]
mod run_tests {
    use super::super::speak;
    use super::tests::{away, new};
    use super::*;
    use crate::engine::protocol::{EngineError, Event};
    use serde_json::{Value, json};

    fn engine(tts: &str, rvc: &str) -> AppState {
        let mut s = AppState::default();
        s.shell.asked = Some(Vec::new());
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: Some(tts.into()), rvc: Some(rvc.into()) });
        s
    }

    fn ready() -> AppState {
        engine("ready", "ready")
    }

    #[test]
    fn a_cloud_item_is_not_sent_to_the_engine_and_the_local_one_is_the_next_to_play() {
        let mut s = ready();
        s.playbar.listening = false;
        let cloud = add(&mut s, away(Kind::Speak, "cloud"));
        assert!(!pump(&mut s) && asked(&s).is_empty() && s.shell.toasts.is_empty() && !s.playbar.listening);
        let local = add(&mut s, new("local"));
        assert_eq!((s.queue.cursor, s.shell.toasts.len()), (Some(cloud), 0));
        assert!(pump(&mut s));
        assert_eq!((s.queue.running(), asked(&s).len()), (Some(local), 1));
    }

    fn asked(s: &AppState) -> Vec<(String, Value)> {
        s.shell.asked.clone().unwrap()
    }

    fn answer(s: &mut AppState, id: u64, result: Result<Value, EngineError>) {
        speak::on_engine(s, &EngineMsg::Response { id, result });
    }

    fn event(name: &str, job: &str, data: Value) -> EngineMsg {
        EngineMsg::Event(Event { event: name.into(), job: Some(job.into()), data })
    }

    fn status(s: &AppState, id: u64) -> Status {
        s.queue.get(id).unwrap().status
    }

    #[test]
    fn a_lone_item_starts_at_once() {
        let mut s = ready();
        let id = add(&mut s, new("Hello."));
        assert!(pump(&mut s));
        assert_eq!(asked(&s), [("tts.generate".to_owned(), json!({ "text": "Hello." }))]);
        assert_eq!((s.queue.running(), s.speak.is_generating()), (Some(id), true));
        assert!(s.shell.toasts.is_empty());
    }

    #[test]
    fn a_made_item_keeps_the_model_that_the_engine_names() {
        for (data, wanted) in
            [(json!({ "path": "/o/a.wav", "model": "holos" }), Some("holos")), (json!({ "path": "/o/a.wav" }), None)]
        {
            let mut s = ready();
            let id = add(&mut s, new("a"));
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
            speak::on_engine(&mut s, &event("tts.done", "job-1", data));
            assert_eq!((status(&s, id), s.queue.get(id).unwrap().made_by.as_deref()), (Status::Done, wanted));
        }
    }

    #[test]
    fn a_second_item_waits_for_the_first() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = ready();
        add(&mut s, new("a"));
        pump(&mut s);
        let b = add(&mut s, new("b"));
        assert!(!pump(&mut s));
        assert_eq!((asked(&s).len(), s.queue.first_waiting()), (1, Some(b)));
        assert_eq!(s.shell.toasts.last().unwrap().text, tf("queue.added", &[("n", &1)]));
    }

    fn job(n: usize, added: f64) -> LineItem {
        view::demo_job(&format!("queue-{n}"), "tts.generate", "From a script.", added, LineState::Waiting)
    }

    fn with_line(own: &[f64], line: &[f64]) -> (AppState, Vec<u64>) {
        let mut s = ready();
        let ids = own.iter().map(|added| s.queue.add(new("a"), *added)).collect();
        s.api.line = line.iter().enumerate().map(|(n, added)| job(n + 1, *added)).collect();
        (s, ids)
    }

    #[test]
    fn what_was_added_first_goes_first_on_both_sides() {
        let (mut s, ids) = with_line(&[2.0], &[1.0]);
        assert!(!pump(&mut s) && asked(&s).is_empty(), "the job of the API is older");
        s.api.line[0].added = 3.0;
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(ids[0]));
    }

    /// Items added in Commercial mode, whose license was lost since.
    fn lost(own: &[f64], line: &[f64]) -> (AppState, Vec<u64>) {
        let (mut s, _) = with_line(&[], line);
        license::demo(&mut s, true, true);
        s.queue.paused = true;
        settle(&mut s);
        let ids = own.iter().map(|added| s.queue.add(new("paid"), *added)).collect();
        license::demo_lost(&mut s);
        settle(&mut s);
        s.queue.paused = false;
        (s, ids)
    }

    #[test]
    fn what_waits_for_the_license_holds_nothing_up() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let (mut s, ids) = lost(&[1.0, 2.0], &[]);
        assert!(!pump(&mut s) && asked(&s).is_empty());
        assert_eq!((open(&s), waits_turn(&s), waits_since(&s), has_license_waits(&s)), (2, false, None, true));
        let own = add(&mut s, new("own"));
        assert!(s.shell.toasts.is_empty(), "it does not wait");
        s.api.line = vec![job(1, 3.0)];
        assert!(!pump(&mut s), "the job of the API is older than what can be made");
        s.api.line.clear();
        assert!(pump(&mut s) && s.queue.running() == Some(own));
        assert_eq!(asked(&s), [("tts.generate".to_owned(), json!({ "text": "own" }))]);

        let why = t("queue.waits_license");
        assert_eq!(view::where_it_waits(&s, ids[0]), format!("{} · {why}", t("book.in_queue")));
        s.queue.done(
            own,
            Made {
                path: "/o/a.wav".into(),
                play: "/o/a.wav".into(),
                duration_s: 1.0,
                elapsed_s: None,
                personal: true,
                made_by: None,
            },
        );
        jobs::stop_or_remove(&mut s, ids[0]);
        assert!(s.queue.get(ids[0]).is_none());
        s.speak = Default::default();
        license::demo(&mut s, true, true);
        assert!(pump(&mut s) && s.queue.running() == Some(ids[1]), "the license is back");
    }

    #[test]
    fn a_job_of_the_line_that_waits_for_the_license_does_not_hold_the_app() {
        let (mut s, ids) = with_line(&[2.0], &[1.0]);
        assert!(!pump(&mut s));
        s.api.line[0].waits_for_license = true;
        assert_eq!((api::line_waits_since(&s), has_license_waits(&s)), (None, true));
        assert!(pump(&mut s) && s.queue.running() == Some(ids[0]));
    }

    #[test]
    fn a_job_of_the_line_whose_book_the_cloud_reads_holds_nothing_up_and_says_why() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let (mut s, ids) = with_line(&[2.0], &[1.0]);
        s.api.line[0].method = "book.resume".into();
        assert!(!pump(&mut s));
        s.api.line[0].waits_for_cloud = true;
        assert_eq!((to_make(&s), has_license_waits(&s)), (1, false));
        let said = view::api_row_says(&s, &s.api.line[0]);
        assert!(said.ends_with(&t("cloud.book_reads")), "{said}");
        assert!(pump(&mut s) && s.queue.running() == Some(ids[0]));
    }

    #[test]
    fn an_item_keeps_the_mode_it_was_added_in() {
        let (mut s, ids) = lost(&[1.0], &[]);
        let personal = add(&mut s, new("own"));
        let commercial = |s: &AppState, id| s.queue.get(id).unwrap().commercial;
        assert!(commercial(&s, ids[0]) && !commercial(&s, personal));
        for id in [ids[0], personal] {
            s.queue.failed(id, "no".into());
            retry(&mut s, id);
        }
        assert!(commercial(&s, ids[0]) && !commercial(&s, personal));
        assert_eq!(next(&s), Some(personal));
        s.queue.failed(personal, "no".into());
        license::demo(&mut s, true, true);
        s.queue.paused = true;
        settle(&mut s);
        retry(&mut s, personal);
        assert!(commercial(&s, personal), "asked for again in Commercial mode");
    }

    #[test]
    fn what_the_cloud_makes_holds_neither_side_of_the_line_up() {
        let (mut s, ids) = with_line(&[2.0], &[3.0]);
        s.queue.add(away(Kind::Speak, "cloud"), 1.0);
        assert_eq!((takes_turn_since(&s), s.queue.running()), (Some(2.0), None));
        s.queue.remove(ids[0]);
        s.api.line.clear();
        assert_eq!((takes_turn_since(&s), waits_turn(&s), open(&s)), (None, false, 1));
        s.queue.add(new("a"), 4.0);
        assert!(waits_turn(&s) && pump(&mut s), "it starts beside the cloud's");
    }

    #[test]
    fn a_cloud_item_that_is_made_here_again_waits_for_the_license() {
        let (mut s, _) = lost(&[], &[]);
        for (kind, commercial) in [(Kind::Speak, true), (Kind::Speak, false)] {
            s.queue.commercial = commercial;
            let id = s.queue.add(away(kind, "cloud"), 1.0);
            assert!(!waits_for_license(&s, s.queue.get(id).unwrap()), "the server is making it");
            s.queue.commercial = false;
            s.queue.failed(id, "no".into());
            make_here(&mut s, id);
            assert_eq!(s.queue.get(id).unwrap().status, Status::Waiting);
            assert_eq!(next(&s), (!commercial).then_some(id));
        }
    }

    #[test]
    fn work_that_makes_no_speech_goes_on_without_the_license() {
        let (mut s, _) = lost(&[], &[]);
        s.queue.commercial = true;
        let job = |kind, method, params| jobs::NewJob {
            kind,
            title: "a".into(),
            voice_id: String::new(),
            voice: String::new(),
            lang: String::new(),
            preset: String::new(),
            method,
            params,
            source: None,
            about: Value::Null,
            chapters: None,
        };
        for (kind, method, params, waits) in [
            (Kind::Train, "train.start", json!({}), false),
            (Kind::Cast, "book.cast", json!({}), false),
            (Kind::Dub, "redub.transcribe", json!({}), false),
            (Kind::Dub, "redub.render", json!({ "mode": "subtitles" }), false),
            (Kind::Dub, "redub.render", json!({ "mode": "convert" }), true),
            (Kind::Dub, "redub.dub", json!({}), true),
            (Kind::Design, "voices.design", json!({}), true),
            (Kind::Role, "voices.design", json!({}), true),
            (Kind::Takes, "parts.make", json!({}), true),
        ] {
            let id = s.queue.add_job(job(kind, method, params), 1.0);
            assert_eq!(waits_for_license(&s, s.queue.get(id).unwrap()), waits, "{method}");
        }
    }

    #[test]
    fn a_design_of_the_api_is_named_as_one() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        assert_eq!(view::api_work("voices.design").0, Some(t("tab.design")));
        assert_eq!(view::api_work("voices.make_reference").0, Some(t("refclip.title")));
    }

    /// An engine whose requests are tasks of their own: the one sent later can take the slot first.
    #[test]
    fn a_younger_job_of_the_line_does_not_overtake_the_item_that_was_sent() {
        use crate::engine::path::FullPath;
        use crate::engine::{EngineClient, EngineConfig};
        use std::time::Duration;
        let python = std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default())
            .flat_map(|dir| ["python3", "python", "python.exe"].map(|name| dir.join(name)))
            .find(|p| {
                p.is_file() && std::process::Command::new(p).arg("--version").output().is_ok_and(|o| o.status.success())
            })
            .expect("python3 on PATH");
        let dir = std::env::temp_dir().join(format!("mimvox-both-queues-{}", std::process::id()));
        let data = dir.join("data");
        std::fs::create_dir_all(&data).unwrap();
        let python = python.display().to_string().replace('\\', "/");
        std::fs::write(dir.join("runtime.toml"), format!("[python]\nengine = \"{python}\"\n")).unwrap();
        let job = json!({ "id": "queue-1", "method": "tts.generate", "params": { "text": "One." }, "added": 2.0,
            "running": false, "starts": 0 });
        let line = json!({ "version": 1, "next_id": 2, "items": [job] });
        std::fs::write(data.join("api-queue.json"), line.to_string()).unwrap();
        let full = |path: std::path::PathBuf| FullPath::full(path).unwrap();
        let crates = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        let cfg = EngineConfig {
            runtime_toml: full(dir.join("runtime.toml")),
            engine_src: full(crates.join("api/tests/fake_engine_src")),
            data_dir: full(data),
        };

        let mut s = AppState::default();
        let item = s.queue.add(new("slow"), 1.0);
        settle(&mut s);
        let (tx, said) = std::sync::mpsc::channel();
        let client = EngineClient::spawn(&cfg, s.api.hub.tee_sink(move |_, msg| drop(tx.send(msg)))).unwrap();
        api::attach(&mut s, client);
        s.api.hub.keep_line_in(&cfg.data_dir);
        let hears = |is: fn(&EngineMsg) -> bool| loop {
            let msg = said.recv_timeout(Duration::from_secs(20)).expect("the engine says nothing");
            if is(&msg) {
                break msg;
            }
        };
        hears(|msg| matches!(msg, EngineMsg::Ready(_)));
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: Some("ready".into()), rvc: None });
        assert!(settle(&mut s));
        assert_eq!(s.queue.running(), Some(item));
        let answer = hears(|msg| matches!(msg, EngineMsg::Response { .. }));
        let line = s.api.hub.line();
        drop(api::detach(&mut s));
        let _ = std::fs::remove_dir_all(&dir);
        assert!(matches!(answer, EngineMsg::Response { result: Ok(_), .. }), "{answer:?}");
        assert_eq!((line.len(), &line[0].state), (1, &LineState::Waiting));
    }

    #[test]
    fn a_job_of_the_line_goes_before_the_item_after_one_that_cannot_be_made() {
        let (mut s, _) = with_line(&[], &[2.0]);
        let gone = jobs::NewJob {
            kind: Kind::Cast,
            title: "gone".into(),
            voice_id: String::new(),
            voice: String::new(),
            lang: String::new(),
            preset: String::new(),
            method: "book.cast",
            params: json!({}),
            source: None,
            about: json!({}),
            chapters: None,
        };
        s.queue.add_job(gone, 1.0);
        let text = s.queue.add(new("a"), 3.0);
        assert!(pump(&mut s));
        assert_eq!((s.queue.items[0].status, status(&s, text)), (Status::Failed, Status::Waiting));
        assert!(asked(&s).is_empty());
    }

    /// The order both sides come to when each looks only at its own turn.
    fn made(s: &mut AppState) -> Vec<String> {
        let mut made = Vec::new();
        while open(s) > 0 {
            if pump(s) {
                let id = s.queue.running().unwrap();
                made.push(id.to_string());
                s.queue.remove(id);
                (s.speak, s.shell.asked) = (Default::default(), Some(Vec::new()));
            } else {
                assert!(waits_since(s).is_none_or(|own| s.api.line[0].added <= own), "both sides wait");
                made.push(s.api.line.remove(0).id);
            }
        }
        made
    }

    #[test]
    fn neither_side_waits_for_the_other_and_the_tab_shows_the_order() {
        let own = [1.0, 4.0, 6.0];
        for first in 0..own.len() {
            for line in [&[][..], &[0.5], &[2.0, 3.0], &[4.0], &[0.5, 2.0, 5.0, 7.0], &[1.0, 6.0]] {
                let (mut s, ids) = with_line(&own, line);
                s.queue.make_next(ids[first]);
                let shown: Vec<String> = waiting(&s)
                    .into_iter()
                    .map(|turn| match turn {
                        Turn::Own(item) => item.id.to_string(),
                        Turn::Line(job) => job.id.clone(),
                    })
                    .collect();
                assert_eq!(shown.len(), own.len() + line.len());
                assert_eq!(shown, made(&mut s), "{first} {line:?}");
            }
        }
    }

    #[test]
    fn an_item_made_next_takes_the_turn_of_the_oldest_and_keeps_its_time() {
        let (mut s, ids) = with_line(&[1.0, 5.0], &[3.0]);
        s.queue.make_next(ids[1]);
        assert_eq!(s.queue.items.iter().map(|i| i.added).collect::<Vec<_>>(), [5.0, 1.0]);
        assert_eq!(made(&mut s), [ids[1].to_string(), ids[0].to_string(), "queue-1".into()]);

        let (mut s, ids) = with_line(&[4.0, 5.0], &[3.0]);
        s.queue.make_next(ids[1]);
        assert_eq!(made(&mut s), ["queue-1".into(), ids[1].to_string(), ids[0].to_string()]);
    }

    #[test]
    fn an_item_tried_again_goes_after_the_jobs_that_wait() {
        let (mut s, ids) = with_line(&[1.0], &[2.0]);
        s.queue.failed(ids[0], "no".into());
        retry(&mut s, ids[0]);
        assert!(!pump(&mut s));
        assert_eq!(made(&mut s), ["queue-1".into(), ids[0].to_string()]);
    }

    #[test]
    fn a_text_added_after_a_job_of_the_line_says_that_it_waits() {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let (mut s, _) = with_line(&[], &[1.0]);
        assert!(waits_turn(&s));
        let id = add(&mut s, new("a"));
        assert_eq!(s.shell.toasts.last().unwrap().text, tf("queue.added", &[("n", &2)]));
        assert_eq!((open(&s), view::where_it_waits(&s, id)), (2, tf("queue.in_line", &[("n", &1)])));
    }

    #[test]
    fn a_running_job_with_a_row_of_the_app_is_counted_once() {
        let (mut s, _) = with_line(&[], &[1.0]);
        (s.api.line[0].method, s.api.line[0].state) = ("book.start".into(), LineState::Running);
        assert_eq!(open(&s), 1);
        s.queue.adopt("dracula", books::tests::book("Dracula"), 2.0);
        assert_eq!((s.queue.open(), open(&s)), (1, 1));
        s.api.line[0].method = "tts.generate".into();
        assert_eq!(open(&s), 2);
    }

    #[test]
    fn a_book_of_another_program_has_one_row_when_the_engine_stops_and_when_it_is_read_on() {
        let (mut s, _) = with_line(&[], &[1.0]);
        (s.api.line[0].method, s.api.line[0].state) = ("book.start".into(), LineState::Running);
        s.queue.adopt("dracula", books::tests::book("Dracula"), 2.0);
        let id = s.queue.running().unwrap();
        s.queue.cut_off(id, "stopped".into());
        s.api.line.clear();
        assert_eq!((status(&s, id), open(&s), s.queue.items.len()), (Status::Paused, 0, 1));
        s.api.line = vec![LineItem { state: LineState::Running, method: "book.resume".into(), ..job(2, 3.0) }];
        s.queue.goes_on(id, "dracula");
        assert_eq!((status(&s, id), open(&s), s.queue.items.len()), (Status::Running, 1, 1));
    }

    #[test]
    fn the_message_of_a_paused_queue_is_two_sentences_in_every_language() {
        for lang in crate::i18n::Lang::ALL {
            crate::i18n::set_for_thread(lang);
            let mut s = ready();
            s.queue.set_paused(true);
            add(&mut s, new("a"));
            let said = &s.shell.toasts.last().unwrap().text;
            let added = said.strip_suffix(&t("queue.paused_note")).unwrap().trim_end();
            assert!(added.ends_with(['.', '。', '।']), "{lang:?}: {said}");
        }
    }

    #[test]
    fn nothing_starts_while_the_queue_is_paused_or_something_else_works() {
        let mut s = ready();
        add(&mut s, new("a"));
        s.queue.set_paused(true);
        assert!(!pump(&mut s));
        s.queue.set_paused(false);
        s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        assert!(!pump(&mut s));
    }

    fn refusal(code: &str, reason: Option<&str>) -> EngineError {
        EngineError { reason: reason.map(str::to_owned), ..EngineError::new(code, "Why.") }
    }

    #[test]
    fn a_busy_engine_puts_the_item_back_until_its_next_message() {
        for (code, reason, tts, rvc) in [
            ("busy", "generation", "ready", "ready"),
            ("busy", "book", "ready", "ready"),
            ("not_ready", "loading", "loading", "ready"),
            ("not_ready", "loading", "ready", "loading"),
            ("not_ready", "paused", "ready", "ready"),
        ] {
            let mut s = engine(tts, rvc);
            let id = add(&mut s, new("a"));
            pump(&mut s);
            answer(&mut s, 1, Err(refusal(code, Some(reason))));
            assert_eq!((status(&s, id), s.queue.get(id).unwrap().starts), (Status::Waiting, 0), "{code} {reason}");
            assert!(s.shell.toasts.is_empty() && !s.speak.is_generating());
            assert!(!pump(&mut s), "not before the engine says something");
            on_engine(&mut s, &event("tts.done", "job-9", json!({})));
            assert!(pump(&mut s));
        }
    }

    #[test]
    fn an_engine_that_will_never_be_ready_for_the_item_fails_it() {
        for reason in [None, Some("path.listed")] {
            let mut s = ready();
            let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
            pump(&mut s);
            answer(&mut s, 1, Err(refusal("not_ready", reason)));
            let item = s.queue.get(a).unwrap();
            assert_eq!((item.status, item.error.as_deref()), (Status::Failed, Some("Why.")), "{reason:?}");
            assert_eq!(s.shell.toasts.last().unwrap().text, "Why.");
            assert!(pump(&mut s));
            assert_eq!(s.queue.running(), Some(b));
        }
    }

    /// Seconds until the item fails, while the engine refuses it for `reason`; `None` when it still waits after a day.
    fn gives_up_after(s: &mut AppState, a: u64, reason: &str) -> Option<f64> {
        let start = s.shell.now;
        while s.shell.now - start < 86400.0 {
            settle(s);
            let asked = asked(s).len() as u64;
            if s.queue.running().is_some() {
                answer(s, asked, Err(refusal("not_ready", Some(reason))));
            }
            if status(s, a) == Status::Failed {
                return Some(s.shell.now - start);
            }
            s.shell.now += 5.0;
        }
        None
    }

    #[test]
    fn a_model_that_loads_is_waited_for_far_longer_than_any_loads_and_not_for_ever() {
        for (tts, rvc) in [("ready", "ready"), ("ready", "missing"), ("loading", "ready")] {
            let mut s = engine(tts, rvc);
            let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
            let gave_up = gives_up_after(&mut s, a, "loading").unwrap();
            assert!((1800.0..1900.0).contains(&gave_up), "{tts} {rvc}: {gave_up}");
            assert_eq!(s.queue.get(a).unwrap().error, Some(t("speak.still_loading")));
            assert_eq!(s.shell.toasts.last().unwrap().text, t("speak.still_loading"));
            s.queue.stopped(b);
            s.queue.retry(a);
            assert!(gives_up_after(&mut s, a, "loading").unwrap() >= 1800.0, "Try again waits as long");
        }
    }

    #[test]
    fn a_training_that_the_app_knows_of_is_waited_for_to_its_end() {
        let mut s = engine("paused", "ready");
        let a = add(&mut s, new("a"));
        assert_eq!(gives_up_after(&mut s, a, "paused"), None);
        let mut s = engine("ready", "ready");
        let a = add(&mut s, new("a"));
        assert!(gives_up_after(&mut s, a, "paused").unwrap() >= 1800.0);
    }

    #[test]
    fn two_loadings_apart_are_not_one_long_one() {
        let mut s = engine("ready", "ready");
        let a = add(&mut s, new("a"));
        for _ in 0..3 {
            pump(&mut s);
            let asked = asked(&s).len() as u64;
            answer(&mut s, asked, Err(refusal("not_ready", Some("loading"))));
            assert_eq!(status(&s, a), Status::Waiting);
            s.shell.now += 1000.0;
            s.queue.refused = false;
        }
    }

    #[test]
    fn a_failed_item_lets_the_next_one_start() {
        for code in ["bad_request", "not_found"] {
            let mut s = ready();
            let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
            pump(&mut s);
            answer(&mut s, 1, Err(EngineError::new(code, "This voice is for personal use.")));
            let item = s.queue.get(a).unwrap();
            assert_eq!((item.status, item.error.as_deref()), (Status::Failed, Some("This voice is for personal use.")));
            assert_eq!(s.shell.toasts.last().unwrap().text, "This voice is for personal use.");
            assert!(pump(&mut s));
            assert_eq!(s.queue.running(), Some(b));
        }
    }

    #[test]
    fn a_finished_item_keeps_what_was_made_and_the_next_one_starts() {
        let mut s = ready();
        let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
        pump(&mut s);
        answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
        let data = json!({ "path": "/o/a.mp3", "path_play": "/o/a.wav", "duration_s": 2.0, "elapsed_s": 1.0 });
        speak::on_engine(&mut s, &event("tts.done", "job-1", data));
        let (item, take) = (s.queue.get(a).unwrap(), &s.speak.takes[0]);
        assert_eq!(
            (item.status, item.path.as_ref(), item.play.as_ref()),
            (Status::Done, Some(&take.path), Some(&take.play))
        );
        assert_eq!((item.duration_s, item.elapsed_s, item.personal), (2.0, Some(1.0), take.personal));
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(b));
    }

    #[test]
    fn words_that_may_be_missing_are_told_and_stay_on_the_item() {
        const SAYS: &str = "Some words may be missing. Listen to the result, and make it again if they are. Where: ";
        let long = "He liked the hour before the town woke up and the street was still.";
        let ends = [
            (json!({}), None),
            (json!({ "unsaid": [] }), None),
            (json!({ "unsaid": [long] }), Some("He liked the hour before the town woke…")),
            (json!({ "unsaid": ["One.", "Two.\n", "Three."] }), Some("One. / Two. / Three.")),
            (json!({ "unsaid": ["One.", "Two.", "Three.", "Four."] }), Some("One. / Two. / Three. / …")),
        ];
        for (more, places) in ends {
            let mut s = ready();
            let id = add(&mut s, new("a"));
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
            let mut data = json!({ "path": "/o/a.wav", "duration_s": 2.0, "of_a_newer_engine": [1] });
            data.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
            s.shell.toasts.clear();
            speak::on_engine(&mut s, &event("tts.done", "job-1", data));
            let said = places.map(|places| format!("{SAYS}{places}"));
            let told: Vec<_> = s.shell.toasts.iter().map(|toast| (toast.tone, toast.text.clone())).collect();
            assert_eq!(told, Vec::from_iter(said.clone().map(|said| (Tone::Warning, said))));
            let item = s.queue.get(id).unwrap();
            assert_eq!((item.status, &item.error), (Status::Done, &said));
            let saved = serde_json::to_value(item).unwrap();
            assert_eq!(saved["error"], json!(said), "it is still there after a restart");
        }
    }

    #[test]
    fn the_beginning_of_a_text_without_spaces_is_cut_too() {
        let text = "他喜欢小镇醒来之前的那个时辰".repeat(5);
        assert_eq!(beginning(&text), text.chars().take(40).chain(['…']).collect::<String>());
    }

    #[test]
    fn a_job_that_ends_with_an_error_ends_its_item() {
        for (event_name, code, want) in [
            ("tts.error", "internal", Status::Failed),
            ("job.error", "internal", Status::Failed),
            ("tts.error", "cancelled", Status::Stopped),
            ("job.error", "cancelled", Status::Stopped),
        ] {
            let mut s = ready();
            let a = add(&mut s, new("a"));
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
            speak::on_engine(&mut s, &event(event_name, "job-1", json!({ "code": code, "message": "No." })));
            assert_eq!((status(&s, a), s.shell.toasts.len()), (want, usize::from(want == Status::Failed)));
        }
    }

    const NO_ROOM: &str = "VoxCPM2 cannot run now: there is not enough free RAM for it.";

    fn runs_out_of_memory(s: &mut AppState, event_name: &str) {
        assert!(pump(s));
        let id = asked(s).len() as u64;
        answer(s, id, Ok(json!({ "job": "job-1" })));
        speak::on_engine(s, &event(event_name, "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
    }

    #[test]
    fn an_item_that_does_not_fit_in_memory_waits_in_its_place_and_pauses_the_queue() {
        for event_name in ["tts.error", "job.error"] {
            let mut s = ready();
            let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
            for _ in 0..=MAX_STARTS {
                runs_out_of_memory(&mut s, event_name);
                assert_eq!((status(&s, a), s.queue.get(a).unwrap().starts), (Status::Waiting, 0), "{event_name}");
                assert_eq!((s.queue.first_waiting(), status(&s, b)), (Some(a), Status::Waiting));
                assert!(s.queue.paused && !s.speak.is_generating() && !pump(&mut s));
                assert_eq!(s.queue.paused_why(), Some(NO_ROOM));
                assert_eq!(s.queue.get(a).unwrap().error.as_deref(), Some(NO_ROOM));
                assert_eq!(s.shell.toasts.last().unwrap().text, NO_ROOM);
                s.queue.set_paused(false);
                assert_eq!((s.queue.paused_why(), s.queue.get(a).unwrap().error.as_deref()), (None, None));
            }
            assert!(pump(&mut s));
            assert_eq!(s.queue.running(), Some(a));
        }
    }

    fn is_made(s: &mut AppState) {
        let id = asked(s).len() as u64;
        answer(s, id, Ok(json!({ "job": "job-1" })));
        speak::on_engine(s, &event("tts.done", "job-1", json!({ "path": "/o/a.wav" })));
    }

    /// The queue with a text for each language and model, on an engine that has these models installed.
    fn with_models(installed: &[&str], texts: &[(&str, &str)]) -> (AppState, Vec<u64>) {
        let mut s = ready();
        speak::demo_models(&mut s);
        s.shell.speech_models.retain(|m| installed.contains(&m.id.as_str()));
        let mut ids = Vec::new();
        for (lang, model) in texts {
            let (exact, model) = (*model == "holos", if *model == "holos" { "auto" } else { model });
            let params = json!({ "model": model, "exact_stress": exact });
            ids.push(add(&mut s, New { lang: (*lang).into(), params, ..new("a") }));
        }
        (s, ids)
    }

    #[test]
    fn a_text_that_does_not_fit_in_memory_fails_when_another_text_needs_another_model() {
        let (mut s, ids) = with_models(&["voxcpm", "zonos"], &[("en", "voxcpm"), ("en", "zonos")]);
        let (a, b) = (ids[0], ids[1]);
        runs_out_of_memory(&mut s, "tts.error");
        assert_eq!((status(&s, a), s.queue.get(a).unwrap().error.as_deref()), (Status::Failed, Some(NO_ROOM)));
        assert_eq!((s.queue.paused, s.queue.paused_why()), (false, None));

        s.queue.items[0].added = 1.0;
        let mut restarted = QueueState::default();
        restarted.load(serde_json::from_value(json!(s.queue.file())).unwrap());
        assert_eq!((restarted.paused, restarted.get(a), restarted.first_waiting()), (false, s.queue.get(a), Some(b)));

        s.queue.memory_eased(a);
        s.queue.memory_said_again();
        assert_eq!((status(&s, a), s.queue.get(a).unwrap().error.as_deref()), (Status::Failed, Some(NO_ROOM)));
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(b));
        retry_failed(&mut s);
        assert_eq!((status(&s, a), &s.queue.get(a).unwrap().error), (Status::Waiting, &None));
        is_made(&mut s);
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(a));
    }

    #[test]
    fn a_users_pause_stays_when_the_text_that_does_not_fit_fails() {
        let (mut s, ids) = with_models(&["voxcpm", "zonos"], &[("en", "voxcpm"), ("en", "zonos")]);
        pump(&mut s);
        answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
        s.queue.set_paused(true);
        speak::on_engine(&mut s, &event("tts.error", "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
        assert_eq!((status(&s, ids[0]), s.queue.paused, s.queue.paused_why()), (Status::Failed, true, None));
        assert!(!pump(&mut s));
        s.queue.set_paused(false);
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(ids[1]));
    }

    #[test]
    fn the_queue_pauses_for_memory_only_when_all_that_waits_needs_the_same_model() {
        let all: &[&str] = &["omnivoice", "voxcpm", "chatterbox", "zonos", "dots", "qwen"];
        let (en_auto, uk_auto) = (("en", "auto"), ("uk", "auto"));
        for (installed, texts, said, pauses) in [
            (all, vec![("en", "zonos"), ("uk", "zonos"), ("en", "zonos")], None, true),
            (all, vec![("en", "zonos"), ("en", "zonos"), ("en", "voxcpm")], None, false),
            (all, vec![("en", "voxcpm"), en_auto], None, false),
            // Auto takes another model once the first ran out of memory, when one speaks the language.
            (all, vec![en_auto, en_auto], None, false),
            (&["omnivoice"], vec![en_auto, uk_auto], None, true),
            (&["omnivoice"], vec![("en", "omnivoice"), en_auto], None, true),
            (&["omnivoice", "voxcpm"], vec![uk_auto, uk_auto], None, true),
            (&["omnivoice", "voxcpm"], vec![uk_auto, en_auto], None, false),
            // HolosTTS reads Ukrainian with exact stress.
            (all, vec![("uk", "holos"), ("uk", "holos")], None, true),
            (&["omnivoice"], vec![("uk", "omnivoice"), ("uk", "holos")], None, false),
            // What the engine said counts more than what the app expects of Auto.
            (all, vec![en_auto, ("en", "zonos")], Some("zonos"), true),
            (all, vec![en_auto, ("en", "omnivoice")], Some("zonos"), false),
        ] {
            let (mut s, ids) = with_models(installed, &texts);
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1", "model": said })));
            speak::on_engine(&mut s, &event("tts.error", "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
            let ended = if pauses { Status::Waiting } else { Status::Failed };
            assert_eq!((s.queue.paused, status(&s, ids[0])), (pauses, ended), "{texts:?} {said:?} of {installed:?}");
        }
    }

    #[test]
    fn texts_for_a_model_that_does_not_fit_never_block_those_for_a_smaller_one() {
        let (big, small) = (("en", "voxcpm"), ("en", "zonos"));
        let (mut s, ids) = with_models(&["voxcpm", "zonos"], &[big, small, big, big, small, big]);
        for (n, id) in ids.iter().enumerate() {
            if n % 3 == 1 {
                assert!(pump(&mut s));
                assert_eq!(s.queue.running(), Some(*id));
                is_made(&mut s);
                assert_eq!(status(&s, *id), Status::Done, "{n}");
            } else {
                runs_out_of_memory(&mut s, "tts.error");
                assert_eq!((status(&s, *id), s.queue.paused), (Status::Failed, false), "{n}");
            }
        }
        assert_eq!(s.queue.open(), 0);
    }

    #[test]
    fn a_request_refused_for_memory_pauses_the_queue_too() {
        let mut s = ready();
        let (a, _) = (add(&mut s, new("a")), add(&mut s, new("b")));
        pump(&mut s);
        answer(&mut s, 1, Err(EngineError::new("no_memory", NO_ROOM)));
        assert_eq!((status(&s, a), s.queue.paused_why()), (Status::Waiting, Some(NO_ROOM)));
    }

    #[test]
    fn a_lone_item_that_does_not_fit_in_memory_fails_and_the_next_text_is_made() {
        let mut s = ready();
        let done = add(&mut s, new("done"));
        s.queue.stopped(done);
        let a = add(&mut s, new("a"));
        runs_out_of_memory(&mut s, "tts.error");
        let item = s.queue.get(a).unwrap();
        assert_eq!((item.status, item.error.as_deref()), (Status::Failed, Some(NO_ROOM)));
        assert_eq!((s.queue.paused, s.queue.paused_why()), (false, None));
        assert_eq!(s.shell.toasts.last().unwrap().text, NO_ROOM);
        let b = add(&mut s, new("with another model"));
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(b));
    }

    #[test]
    fn a_text_added_while_a_lone_item_is_made_keeps_that_item_from_failing_for_memory() {
        let mut s = ready();
        let a = add(&mut s, new("a"));
        pump(&mut s);
        answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
        let b = add(&mut s, new("b"));
        speak::on_engine(&mut s, &event("tts.error", "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
        assert_eq!((status(&s, a), status(&s, b)), (Status::Waiting, Status::Waiting));
        assert_eq!((pump(&mut s), s.queue.paused_why()), (false, Some(NO_ROOM)));
    }

    #[test]
    fn an_item_that_starts_has_no_reason_from_before() {
        let mut s = ready();
        let (a, _) = (add(&mut s, new("a")), add(&mut s, new("b")));
        runs_out_of_memory(&mut s, "tts.error");
        // As a queue file can have it: the reason, and no pause.
        s.queue.paused = false;
        assert!(pump(&mut s) && s.queue.get(a).unwrap().error.is_none());
        speak::on_engine(&mut s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        assert_eq!((status(&s, a), &s.queue.get(a).unwrap().error), (Status::Waiting, &None));
    }

    #[test]
    fn a_users_pause_stays_the_users_when_the_running_item_runs_out_of_memory() {
        let begun = |others: bool| {
            let mut s = ready();
            let a = add(&mut s, new("a"));
            let b = others.then(|| add(&mut s, new("b")));
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
            s.queue.set_paused(true);
            speak::on_engine(&mut s, &event("tts.error", "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
            assert_eq!((s.queue.paused, s.queue.paused_why()), (true, None));
            (s, a, b)
        };
        let (mut s, a, _) = begun(true);
        assert_eq!((status(&s, a), s.queue.get(a).unwrap().error.as_deref()), (Status::Waiting, Some(NO_ROOM)));
        s.queue.set_paused(false);
        assert_eq!(s.queue.get(a).unwrap().error, None);
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(a), "one Resume is enough");

        let (mut s, a, b) = begun(true);
        s.queue.memory_eased(a);
        assert_eq!((s.queue.paused, s.queue.get(a).unwrap().error.as_deref()), (true, None));
        s.queue.remove(a);
        assert!(s.queue.paused && !pump(&mut s) && s.queue.first_waiting() == b);

        let (s, a, _) = begun(false);
        assert_eq!(status(&s, a), Status::Failed);
    }

    #[test]
    fn a_pause_for_memory_ends_with_the_item_it_paused_at_and_no_other() {
        let paused = || {
            let mut s = ready();
            let ids = ["a", "b", "c"].map(|text| add(&mut s, new(text)));
            runs_out_of_memory(&mut s, "tts.error");
            (s, ids)
        };
        let (mut s, [a, b, _]) = paused();
        s.queue.memory_eased(b);
        s.queue.remove(b);
        assert_eq!((s.queue.paused, s.queue.paused_why()), (true, Some(NO_ROOM)));
        s.queue.dirty = false;
        s.queue.memory_eased(a);
        assert_eq!((s.queue.paused, s.queue.paused_why(), s.queue.dirty), (false, None, true));
        assert_eq!(s.queue.get(a).unwrap().error, None);
        assert!(pump(&mut s));
        assert_eq!(s.queue.running(), Some(a));

        let (mut s, [a, b, c]) = paused();
        s.queue.remove(b);
        s.queue.remove(c);
        assert!(s.queue.paused);
        s.queue.remove(a);
        assert_eq!((s.queue.paused, s.queue.paused_why(), s.queue.items.len()), (false, None, 0));
    }

    #[test]
    fn a_reason_about_memory_follows_the_apps_language() {
        use crate::i18n::{Lang, set_for_thread};
        for by_user in [false, true] {
            set_for_thread(Lang::En);
            let mut s = ready();
            let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
            pump(&mut s);
            answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
            s.queue.set_paused(by_user);
            speak::on_engine(&mut s, &event("tts.error", "job-1", json!({ "code": "no_memory", "message": NO_ROOM })));
            s.queue.dirty = false;
            set_for_thread(Lang::Uk);
            shell::language_changed(&mut s);
            let why = t("errors.no_memory");
            assert_eq!(s.queue.paused_why(), (!by_user).then_some(why.as_str()));
            assert_eq!((s.queue.get(a).unwrap().error.as_ref(), &s.queue.get(b).unwrap().error), (Some(&why), &None));
            assert!(s.queue.dirty);
        }
        set_for_thread(Lang::En);
    }

    #[test]
    fn a_users_pause_joined_with_a_pause_for_memory_is_the_users() {
        let folder = store::Folder::new("both-paused");
        for user_first in [false, true] {
            let mut s = ready();
            add(&mut s, new("a"));
            add(&mut s, new("b"));
            runs_out_of_memory(&mut s, "tts.error");
            let mut other = QueueState::default();
            other.add(new("c"), 1.0);
            other.set_paused(true);
            let (saved, mut q) = if user_first { (other, s.queue) } else { (s.queue, other) };
            folder.write(&serde_json::to_string(&saved.file()).unwrap());
            q.read(folder.path());
            assert_eq!((q.items.len(), q.paused, q.paused_why()), (3, true, None), "{user_first}");
        }
    }

    #[test]
    fn a_sentence_about_memory_with_another_code_fails_the_item() {
        let mut s = ready();
        let a = add(&mut s, new("a"));
        pump(&mut s);
        answer(&mut s, 1, Err(EngineError::new("internal", NO_ROOM)));
        assert_eq!((status(&s, a), s.queue.paused), (Status::Failed, false));
    }

    #[test]
    fn a_pause_for_memory_and_its_reason_are_saved_and_a_users_pause_has_none() {
        let mut s = ready();
        add(&mut s, new("a"));
        add(&mut s, new("b"));
        s.queue.set_paused(true);
        assert_eq!((s.queue.paused, s.queue.paused_why()), (true, None));
        s.queue.set_paused(false);
        runs_out_of_memory(&mut s, "tts.error");
        let text = serde_json::to_string(&s.queue.file()).unwrap();
        let mut q = QueueState::default();
        q.load(serde_json::from_str(&text).unwrap());
        assert_eq!((q.paused, q.paused_why()), (true, Some(NO_ROOM)));

        let mut old: Value = serde_json::from_str(&text).unwrap();
        old.as_object_mut().unwrap().remove("paused_why");
        q.load(serde_json::from_value(old).unwrap());
        assert_eq!((q.paused, q.paused_why()), (true, None), "a queue saved before reasons were");
    }

    #[test]
    fn a_cloud_item_saved_before_sizes_were_is_read() {
        let mut q = QueueState::default();
        q.add(super::tests::away(Kind::Speak, "a"), 1.0);
        let mut old = serde_json::to_value(q.file()).unwrap();
        let away = old["items"][0]["away"].as_object_mut().unwrap();
        assert!(away.remove("sizes").is_some() && away.remove("cut").is_some());
        q.load(serde_json::from_value(old).unwrap());
        assert_eq!(q.items[0].away.as_ref().unwrap().job.as_deref(), Some("job-a"));
    }

    #[test]
    fn stop_marks_the_item_stopped() {
        let mut s = ready();
        let a = add(&mut s, new("a"));
        pump(&mut s);
        answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
        speak::cancel(&mut s);
        assert_eq!((status(&s, a), s.speak.is_generating()), (Status::Stopped, false));
    }

    #[test]
    fn a_stopped_item_does_not_come_back_when_the_engine_refused_it_or_ended() {
        let refused = || EngineMsg::Response { id: 1, result: Err(EngineError::new("busy", "x")) };
        let exited = || EngineMsg::Exited { code: Some(1), stderr_tail: String::new() };
        for msg in [refused(), exited()] {
            let mut s = ready();
            let a = add(&mut s, new("a"));
            pump(&mut s);
            speak::cancel(&mut s);
            assert_eq!(status(&s, a), Status::Running, "the job has no id yet");
            speak::on_engine(&mut s, &msg);
            assert_eq!((status(&s, a), s.speak.is_generating()), (Status::Stopped, false));
        }
    }

    #[test]
    fn a_late_message_changes_no_item() {
        let mut s = ready();
        let (a, b) = (add(&mut s, new("a")), add(&mut s, new("b")));
        pump(&mut s);
        answer(&mut s, 1, Ok(json!({ "job": "job-1" })));
        speak::cancel(&mut s);
        pump(&mut s);
        let id = asked(&s).len() as u64;
        answer(&mut s, id, Ok(json!({ "job": "job-2" })));
        let done = json!({ "path": "/o/a.wav", "duration_s": 2.0 });
        for (name, data) in [("tts.done", done), ("tts.error", json!({ "code": "cancelled", "message": "" }))] {
            speak::on_engine(&mut s, &event(name, "job-1", data));
        }
        answer(&mut s, 1, Err(EngineError::new("busy", "x")));
        assert_eq!((status(&s, a), status(&s, b)), (Status::Stopped, Status::Running));

        s.queue.stopped(b);
        speak::on_engine(&mut s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        assert_eq!((status(&s, a), status(&s, b)), (Status::Stopped, Status::Stopped));
    }

    #[test]
    fn an_engine_that_exits_makes_the_item_wait_again() {
        let mut s = ready();
        let a = add(&mut s, new("a"));
        pump(&mut s);
        speak::on_engine(&mut s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        assert_eq!((status(&s, a), s.queue.get(a).unwrap().starts), (Status::Waiting, 1));
    }

    #[test]
    fn the_computer_stays_awake_only_while_an_item_is_made() {
        let awake = |s: &mut AppState| {
            let mut asked = false;
            s.shell.work.update(false, || unreachable!());
            s.shell.work.update(true, || {
                asked = true;
                std::sync::mpsc::channel().0
            });
            asked
        };
        let hear = |s: &mut AppState, msg: EngineMsg| shell::engine_says(s, &msg);
        let done = || event("tts.done", "job-1", json!({ "path": "/o/a.wav", "duration_s": 2.0 }));
        let mut s = ready();
        for text in ["a", "b", "c"] {
            add(&mut s, new(text));
        }
        assert!(!awake(&mut s), "nothing is made yet");
        pump(&mut s);
        assert!(awake(&mut s));
        let id = asked(&s).len() as u64;
        hear(&mut s, EngineMsg::Response { id, result: Ok(json!({ "job": "job-1" })) });
        s.queue.set_paused(true);
        assert!(awake(&mut s), "the item of a paused queue is still being made");
        hear(&mut s, done());
        pump(&mut s);
        assert!(!awake(&mut s), "paused");

        s.queue.set_paused(false);
        pump(&mut s);
        let id = asked(&s).len() as u64;
        hear(&mut s, EngineMsg::Response { id, result: Err(EngineError::new("busy", "x")) });
        assert_eq!((s.queue.running(), awake(&mut s)), (None, false), "it waits for other work");

        hear(&mut s, event("models", "", json!({})));
        pump(&mut s);
        let id = asked(&s).len() as u64;
        hear(&mut s, EngineMsg::Response { id, result: Ok(json!({ "job": "job-2" })) });
        assert!(awake(&mut s));
        hear(&mut s, event("tts.error", "job-2", json!({ "code": "internal", "message": "No." })));
        assert!(!awake(&mut s), "it failed");
    }

    #[test]
    fn a_test_run_starts_items_but_neither_reads_nor_saves_the_queue() {
        let mut s = ready();
        add(&mut s, new("a"));
        assert!(settle(&mut s));
        assert!(!s.queue.loaded && s.queue.dirty && s.speak.is_generating());
    }
}
