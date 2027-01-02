//! The task of the queue that makes parts of a result again.

use super::{Named, anew, from_queue, lost, meant, stored};
use crate::engine::EngineMsg;
use crate::engine::protocol::{self, EngineError, OpenedParts, PartEdit, PartTake};
use crate::i18n::{t, tf, tn};
use crate::state::AppState;
use crate::ui::book::{self, fmt_len};
use crate::ui::queue::jobs::{self, Again, Maker, Row};
use crate::ui::queue::view::{made_in, ranges};
use crate::ui::queue::{Item, Kind, MAX_STARTS, Status};
use crate::ui::speed::Rate;
use crate::ui::theme::Palette;
use crate::ui::{errors, shell, speak};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashMap};
use std::sync::Arc;

pub(super) const MAKE: &str = "parts.make";

pub(in crate::ui) static MAKER: Maker = Maker {
    methods: &[MAKE],
    label: || t("record.parts_heading"),
    begin,
    cancel,
    left,
    row: queue_row,
    asks: |_| None,
    pauses: None,
    by_itself: true,
    // The parts that were not made are selected in their view.
    again: |_, _| Again::NotShown,
};

/// What the task shows: it stays as the made parts leave the request.
#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Notes {
    /// That of the file.
    pub name: String,
    pub sha256: String,
    /// The numbers of all parts that were sent.
    pub parts: Vec<usize>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub skipped: Vec<Skipped>,
    /// The user pressed Stop: it does not go on by itself when the app closes before the job ends.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub stopping: bool,
}

/// A part in whose text the engine found nothing to say.
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Skipped {
    part: usize,
    #[serde(flatten)]
    says: PartEdit,
    /// The sentence of the engine.
    why: String,
}

/// The task that is being made.
pub(super) struct Run {
    item: u64,
    /// The newest save of the queue as it began, which does not have the start yet.
    save: u64,
    /// `None` until the file of the queue has the start of the task.
    req: Option<u64>,
    job: Option<String>,
    canceling: bool,
    /// As in [`told`].
    told: bool,
    /// On the app clock.
    started: f64,
}

/// A task of which the engine can have made parts that the app did not hear of.
pub(super) struct Check {
    item: u64,
    pub of: Named,
    /// What it had still to make.
    parts: Vec<Sent>,
    /// Those of them of which a newer take, or one that the user chose since, stays the chosen one.
    passed: BTreeSet<usize>,
    /// The request for what the engine answered, which waits for the next engine when this one ends.
    req: Option<u64>,
    /// As in [`told`].
    told: bool,
}

/// A part in the request.
#[derive(Debug, PartialEq, Serialize, Deserialize)]
pub(super) struct Sent {
    pub id: String,
    pub part: usize,
    #[serde(flatten)]
    pub says: PartEdit,
}

pub(super) fn notes(item: &Item) -> Arc<Notes> {
    item.job.as_ref().map(|job| job.about.read()).unwrap_or_default()
}

/// The tasks that wait or are being made.
pub(super) fn unfinished(s: &AppState) -> impl Iterator<Item = &Item> {
    s.queue.items.iter().filter(|item| item.kind == Kind::Takes && !item.status.finished())
}

/// Those of [`unfinished`] that make parts of this result.
fn tasks_of<'a>(s: &'a AppState, of: &'a Named) -> impl Iterator<Item = &'a Item> {
    unfinished(s).filter(move |item| result(item).as_ref() == Some(of))
}

/// The result whose parts the task makes, also once it is done and has no `params` anymore.
pub(super) fn result(item: &Item) -> Option<Named> {
    Some(Named { path: item.job.as_ref()?.source.clone()?, sha256: notes(item).sha256.clone() })
}

/// What the task has to make, by what the request has of each part.
fn sent(item: &Item) -> Vec<Sent> {
    Vec::deserialize(&item.params["parts"]).unwrap_or_default()
}

/// How far a task is.
#[derive(Clone, Copy)]
pub(super) struct Progress {
    made: usize,
    total: usize,
}

impl Progress {
    fn of(item: &Item) -> Self {
        let (total, left) = (notes(item).parts.len(), item.params["parts"].as_array().map_or(0, Vec::len));
        Progress { made: total.saturating_sub(left), total }
    }

    /// The place of the part that is being made or is next.
    fn place(self) -> usize {
        (self.made + 1).min(self.total)
    }

    /// 0 to 1, in the middle of that part.
    pub(super) fn share(self) -> f32 {
        (self.made as f32 + 0.5) / self.total.max(1) as f32
    }

    pub(super) fn says(self) -> String {
        tf("parts.making_part", &[("k", &self.place()), ("total", &self.total)])
    }
}

/// What the queue does with the parts of a result.
pub(super) enum Doing {
    Makes(Progress),
    Waits,
}

/// Also of a result whose parts are closed.
pub(super) fn doing(s: &AppState, is_it: impl Fn(&Named) -> bool) -> Option<Doing> {
    let tasks = || unfinished(s).filter(|item| result(item).is_some_and(|of| is_it(&of)));
    let made = tasks().find(|item| item.status == Status::Running);
    made.map(|item| Doing::Makes(Progress::of(item))).or_else(|| tasks().next().map(|_| Doing::Waits))
}

/// The engine had the task before.
fn was_begun(item: &Item) -> bool {
    item.starts > 0 || sent(item).len() < notes(item).parts.len()
}

/// The engine can have made this part by now, in a task that goes on.
pub(super) fn has_begun(s: &AppState, of: &Named, part: usize) -> bool {
    tasks_of(s, of).filter(|item| was_begun(item)).flat_map(sent).any(|sent| sent.part == part)
}

/// The parts go into a task of their result that waits for its first turn. False when there is none.
pub(super) fn join(s: &mut AppState, of: &Named, parts: &[Sent]) -> bool {
    let of_it = |item: &&Item| item.kind == Kind::Takes && result(item).as_ref() == Some(of);
    let mut waiting = s.queue.items.iter().filter(of_it).filter(|item| s.queue.takes_more(item));
    let Some(item) = waiting.find(|item| !was_begun(item)) else { return false };
    let (id, mut params, mut notes) = (item.id, item.params.clone(), Notes::clone(&notes(item)));
    let Some(waiting) = params["parts"].as_array_mut() else { return false };
    waiting.extend(parts.iter().map(|part| json!(part)));
    notes.parts.extend(parts.iter().map(|part| part.part));
    s.queue.next_turn(id, MAKE, params);
    s.queue.note_job(id, json!(notes));
    true
}

/// Nothing is left to make, however the job of the task ends.
pub(in crate::ui) fn all_made(item: &Item) -> bool {
    item.kind == Kind::Takes && item.params["parts"].as_array().is_some_and(Vec::is_empty)
}

fn begin(s: &mut AppState, item: &Item) -> bool {
    s.parts.outbox.read_now();
    if item.starts >= MAX_STARTS {
        if !s.parts.checks.iter().any(|check| check.item == item.id && check.req.is_some()) {
            to_check(s, item);
            check(s);
        }
        return false;
    }
    if result(item).is_some_and(|of| s.parts.outbox.sends(&of)) {
        return false;
    }
    let (save, started) = (s.queue.saves_taken, shell::clock_now(s));
    s.parts.run = Some(Run { item: item.id, save, req: None, job: None, canceling: false, told: false, started });
    true
}

/// The task that began but was not sent yet, which is over now.
fn unsent(s: &mut AppState) -> Option<u64> {
    s.parts.run.take_if(|run| run.req.is_none()).map(|run| run.item)
}

/// The save can have the start of the task that is being made.
pub(in crate::ui) fn began_before(s: &AppState, save: u64) -> bool {
    s.parts.run.as_ref().is_some_and(|run| run.save < save)
}

/// The file of the queue has the start of the task, which counts now whenever the app ends: the engine may hear of it.
pub(in crate::ui) fn saved(s: &mut AppState) -> bool {
    let Some(run) = s.parts.run.as_ref().filter(|run| run.req.is_none()) else { return false };
    let id = run.item;
    let req = s.queue.get(id).map(|item| item.params.clone()).and_then(|params| shell::request(s, MAKE, params));
    match &mut s.parts.run {
        Some(run) if req.is_some() => run.req = req,
        run => {
            *run = None;
            s.queue.put_back(id);
        }
    }
    true
}

fn to_check(s: &mut AppState, item: &Item) {
    let Some(of) = result(item) else { return };
    s.parts.checks.retain(|check| check.item != item.id);
    s.parts.checks.push(Check {
        item: item.id,
        of,
        parts: sent(item),
        passed: BTreeSet::new(),
        req: None,
        told: false,
    });
}

/// Asks what became of these tasks. Whatever the user does in the open parts goes on.
fn check(s: &mut AppState) {
    let mut checks = std::mem::take(&mut s.parts.checks);
    for check in checks.iter_mut().filter(|check| check.req.is_none()) {
        let (method, params) = protocol::parts_open(&check.of.path, Some(&check.of.sha256));
        check.req = shell::request(s, method, params);
    }
    s.parts.checks = checks;
}

fn checked(s: &mut AppState, item: u64, result: Result<Value, EngineError>) {
    let mut is_told = false;
    let why = match result.and_then(protocol::parse_result::<OpenedParts>) {
        Ok(opened) => {
            answered(s, &Named::of_open(&opened), &opened.answers);
            t("queue.engine_stopped")
        }
        Err(e) => {
            if let Some(of) = s.queue.get(item).and_then(self::result) {
                if lost::is_lost(&e) {
                    return lost::ends(s, &of, &e, true);
                }
                lost::unrecorded(s, &of, &e);
                is_told =
                    e.reason_is("no_record") && s.parts.checks.iter().any(|check| check.item == item && check.told);
            }
            errors::say_or(&e, &t("speak.generation_failed"))
        }
    };
    s.parts.checks.retain(|check| check.item != item);
    began_too_often(s, item, why, is_told);
}

/// The user has just heard that this result has no record: what the engine says of its tasks by then does not tell it
/// again.
pub(super) fn told(s: &mut AppState, of: &Named) {
    let made = s.parts.run.as_mut().filter(|run| s.queue.get(run.item).and_then(result).as_ref() == Some(of));
    let checked = s.parts.checks.iter_mut().filter(|check| check.of == *of);
    made.map(|run| &mut run.told).into_iter().chain(checked.map(|check| &mut check.told)).for_each(|told| *told = true);
}

/// A take of this part that the engine tells of later is not the chosen one anymore.
pub(super) fn pass(s: &mut AppState, of: &Named, part: usize) {
    for check in s.parts.checks.iter_mut().filter(|check| check.of == *of) {
        check.passed.insert(part);
    }
}

/// The task fails, unless it got on meanwhile or left the queue.
fn began_too_often(s: &mut AppState, id: u64, why: String, is_told: bool) {
    if s.queue.get(id).is_some_and(|item| item.status == Status::Waiting && item.starts >= MAX_STARTS) {
        end(s, id, |s| if is_told { s.queue.failed(id, why) } else { jobs::fail(s, id, why) });
    }
}

fn cancel(s: &mut AppState) {
    if let Some(id) = unsent(s) {
        return end(s, id, |s| s.queue.stopped(id));
    }
    let Some(run) = s.parts.run.as_mut().filter(|run| !run.canceling) else { return };
    run.canceling = true;
    let (item, job) = (run.item, run.job.clone());
    if let Some(notes) = s.queue.get(item).map(notes) {
        s.queue.note_job(item, json!(Notes { stopping: true, ..Notes::clone(&notes) }));
    }
    if let Some(job) = job {
        shell::request(s, "tts.cancel", json!({ "job": job }));
    }
}

/// The result of these tasks is not there anymore. True when there were some. No part of them is selected again, and
/// nothing else is made before the engine has ended the job.
pub(super) fn drop_tasks(s: &mut AppState, is_it: impl Fn(&Named) -> bool) -> bool {
    let of_it = |item: &&Item| result(item).is_some_and(|of| is_it(&of));
    let tasks: Vec<u64> = unfinished(s).filter(of_it).map(|item| item.id).collect();
    if s.parts.run.as_ref().is_some_and(|run| tasks.contains(&run.item)) && unsent(s).is_none() {
        cancel(s);
    }
    tasks.iter().for_each(|id| s.queue.remove(*id));
    !tasks.is_empty()
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } if s.parts.run.as_ref().is_some_and(|run| run.req == Some(*id)) => {
            match result {
                Ok(answer) => started(s, answer),
                Err(e) => not_made(s, e),
            }
        }
        EngineMsg::Response { id, result } => {
            if let Some(check) = s.parts.checks.iter().find(|check| check.req == Some(*id)) {
                checked(s, check.item, result.clone());
            }
        }
        EngineMsg::Event(ev) if ["parts.made", "parts.skipped"].contains(&ev.event.as_str()) => {
            if let Ok(of) = Named::deserialize(&ev.data) {
                answered(s, &of, std::slice::from_ref(&ev.data));
            }
        }
        EngineMsg::Event(ev) if s.parts.run.as_ref().is_some_and(|run| run.job.is_some() && run.job == ev.job) => {
            match ev.event.as_str() {
                "parts.done" => done(s),
                "parts.error" | "job.error" => {
                    let e = EngineError::deserialize(&ev.data);
                    not_made(s, &e.unwrap_or_else(|_| EngineError::new("internal", "")));
                }
                _ => {}
            }
        }
        EngineMsg::Ready(_) => check(s),
        EngineMsg::Exited { .. } => engine_gone(s),
        EngineMsg::Event(_) => {}
    }
}

fn started(s: &mut AppState, answer: &Value) {
    let Some(run) = &mut s.parts.run else { return };
    run.job = answer["job"].as_str().map(str::to_owned);
    if std::mem::take(&mut run.canceling) {
        cancel(s);
    }
}

/// The task got on, and this is left of it.
fn goes_on_with(s: &mut AppState, item: u64, left: &[Sent]) {
    let Some(mut params) = s.queue.get(item).map(|item| item.params.clone()) else { return };
    params["parts"] = json!(left);
    s.queue.next_turn(item, MAKE, params);
    s.queue.got_on(item);
}

fn skipped(s: &mut AppState, item: u64, of: &Named, sent: Sent, answer: &Value) {
    if let Some(notes) = s.queue.get(item).map(notes) {
        let why = answer["message"].as_str().unwrap_or_default().to_owned();
        let mut notes = Notes::clone(&notes);
        notes.skipped.push(Skipped { part: sent.part, says: sent.says.clone(), why });
        s.queue.note_job(item, json!(notes));
    }
    s.parts.select_again(of.clone(), sent);
}

/// The engine has answered these requests for parts of a result, and each part leaves its task. The app or the engine
/// can have ended before the app heard of it. A damaged answer can have another part than was sent, and does not count.
/// The part of a task that ended can have a newer edit by now.
pub(super) fn answered(s: &mut AppState, of: &Named, answers: &[Value]) {
    let by_id: HashMap<_, _> = answers.iter().map(|answer| (answer["id"].as_str(), answer)).collect();
    let answer_to =
        |sent: &Sent| by_id.get(&Some(sent.id.as_str())).copied().filter(|answer| answer["part"] == sent.part);
    let take_of = |sent: &Sent| {
        let answer = answer_to(sent)?;
        let take = u32::deserialize(&answer["take"]).ok()?;
        let says = stored(&sent.says.text, sent.says.pieces.as_ref());
        let duration_s = answer["duration_s"].as_f64().map(|s| s as f32);
        Some(PartTake { take, says, played: false, duration_s, unsaid: answer["unsaid"] == true })
    };
    for (item, parts) in tasks_of(s, of).map(|item| (item.id, sent(item))).collect::<Vec<_>>() {
        let (told, left): (Vec<_>, Vec<_>) = parts.into_iter().partition(|sent| answer_to(sent).is_some());
        if told.is_empty() {
            continue;
        }
        goes_on_with(s, item, &left);
        for sent in told {
            let Some(answer) = answer_to(&sent) else { continue };
            if let Some(take) = take_of(&sent) {
                super::made(s, of, sent.part, take);
                s.parts.checks.iter_mut().for_each(|check| check.parts.retain(|part| part.id != sent.id));
                pass(s, of, sent.part);
            } else {
                skipped(s, item, of, sent, answer);
            }
        }
    }
    s.parts.left.retain(|(left, sent)| left != of || take_of(sent).is_none());
    let checks = s.parts.checks.iter_mut().filter(|check| check.of == *of);
    let given_back = checks.flat_map(|Check { parts, passed, .. }| {
        let made = parts.extract_if(.., |sent| take_of(sent).is_some());
        made.map(|sent| (passed.contains(&sent.part), sent))
    });
    for (passed, sent) in given_back.collect::<Vec<_>>() {
        let Some(take) = take_of(&sent) else { continue };
        if passed {
            super::made_before(s, of, sent.part, take);
        } else {
            super::made_after_all(s, of, sent.part, take);
        }
    }
    s.parts.run.take_if(|run| run.req.is_none() && s.queue.get(run.item).is_some_and(all_made));
    // The job of a task that was sent still tells its end.
    let sent = s.parts.run.as_ref().map(|run| run.item);
    let nothing_left = unfinished(s).filter(|item| Some(item.id) != sent && all_made(item));
    for id in nothing_left.map(|item| item.id).collect::<Vec<_>>() {
        s.queue.job_done(id, jobs::Made::default());
    }
}

/// Why a part of the open result has no take of the text that it has now.
pub(super) fn why_skipped(s: &AppState, part: usize) -> Option<String> {
    let of_it = |item: &&Item| item.kind == Kind::Takes && result(item).is_some_and(|of| s.parts.is_of(&of));
    let same = |skipped: &&Skipped| {
        let says = stored(&skipped.says.text, skipped.says.pieces.as_ref());
        skipped.part == part && s.parts.to_say(part).is_some_and(|now| meant(&now) == meant(&says))
    };
    let mut tasks = s.queue.items.iter().filter(of_it).map(notes);
    tasks.find_map(|notes| notes.skipped.iter().find(same).map(|skipped| skipped.why.clone()))
}

/// The job ended before it was done. With every part made there is nothing left to stop or to make again: then the task
/// is done, and None is answered.
fn ended_early(s: &mut AppState) -> Option<Run> {
    let item = s.parts.run.as_ref().and_then(|run| s.queue.get(run.item));
    if item.is_some_and(all_made) {
        done(s);
    }
    s.parts.run.take()
}

fn done(s: &mut AppState) {
    let Some(run) = s.parts.run.take() else { return };
    let elapsed_s = (shell::clock_now(s) - run.started) as f32;
    jobs::end(s, run.item, |queue| queue.job_done(run.item, jobs::Made { elapsed_s, ..Default::default() }));
}

fn not_made(s: &mut AppState, e: &EngineError) {
    let Some(run) = ended_early(s) else { return };
    let of = s.queue.get(run.item).and_then(result);
    if let Some(of) = of.as_ref().filter(|_| lost::is_lost(e)) {
        return lost::ends(s, of, e, true);
    }
    let closes = of.is_some_and(|of| lost::unrecorded(s, &of, e));
    let is_told = closes || run.told && e.reason_is("no_record");
    end(s, run.item, |s| {
        if run.canceling {
            jobs::end(s, run.item, |queue| queue.stopped(run.item));
        } else if is_told {
            s.queue.failed(run.item, says(e));
        } else if jobs::not_made(s, run.item, e, says(e)) {
            anew::task_failed(s);
        }
    });
}

/// Why the engine did not make the parts. A sentence of its own stays as it is: the name of a voice in it can look like
/// one of code or start with a small letter.
fn says(e: &EngineError) -> String {
    let names = ["not_found", "not_ready"].contains(&e.code.as_str())
        || ["personal_voice", "commercial"].iter().any(|reason| e.reason_is(reason));
    if names && !e.message.is_empty() {
        return e.message.clone();
    }
    errors::say_or(e, &t("speak.generation_failed"))
}

fn engine_gone(s: &mut AppState) {
    let asked = s.parts.checks.iter_mut().filter_map(|check| check.req.take().map(|_| check.item));
    for item in asked.collect::<Vec<_>>() {
        began_too_often(s, item, t("queue.engine_stopped"), false);
    }
    if let Some(id) = unsent(s) {
        return s.queue.put_back(id);
    }
    let Some(run) = ended_early(s) else { return };
    if let Some(item) = s.queue.get(run.item).cloned() {
        to_check(s, &item);
    }
    end(s, run.item, |s| jobs::end(s, run.item, |queue| queue.app_closed(run.item)));
}

/// The app is about to close. A task that was not sent does not reach the engine anymore, so its start does not count.
pub(in crate::ui) fn closing(s: &mut AppState) {
    if let Some(id) = unsent(s) {
        s.queue.put_back(id);
    }
}

/// The queue could not be saved with the start of the task.
pub(in crate::ui) fn not_saved(s: &mut AppState) -> bool {
    let Some(id) = unsent(s) else { return false };
    let why = tf("parts.not_made", &[("why", &t("parts.queue_not_saved"))]);
    end(s, id, |s| jobs::fail(s, id, why));
    true
}

/// The user took the task off the queue, before it was made or after.
pub(in crate::ui) fn removed(s: &mut AppState, item: &Item) {
    if item.kind == Kind::Takes && !item.status.finished() {
        select_what_is_left(s, item);
    }
}

/// What a task that ended early did not make is selected again. A full history drops its row as it ends.
fn end(s: &mut AppState, id: u64, end: impl FnOnce(&mut AppState)) {
    let Some(item) = s.queue.get(id).cloned() else { return };
    end(s);
    if s.queue.get(id).is_none_or(|now| matches!(now.status, Status::Failed | Status::Stopped)) {
        select_what_is_left(s, &item);
    }
}

fn select_what_is_left(s: &mut AppState, item: &Item) {
    let Some(of) = result(item) else { return };
    sent(item).into_iter().for_each(|sent| s.parts.select_again(of.clone(), sent));
}

fn left(s: &AppState, item: &Item) -> (Option<Rate>, f32) {
    let speech_s = sent(item).iter().map(|part| speak::speech_s(&part.says.text, 1.0)).sum();
    (book::rate_of(s, &item.preset), speech_s)
}

fn queue_row(_: &AppState, p: Palette, item: &Item) -> Row {
    let (notes, progress) = (notes(item), Progress::of(item));
    let at = || tf("queue.part", &[("k", &progress.place()), ("total", &progress.total)]);
    let state = match item.status {
        Status::Running if progress.total > 1 => Some(at()),
        Status::Running => Some(t("speak.generating")),
        // It was cut off.
        Status::Waiting if progress.made > 0 => Some(at()),
        Status::Stopped => Some(t("queue.stopped")),
        Status::Failed => item.error.clone(),
        Status::Done => made_in(item, fmt_len),
        Status::Waiting | Status::Paused => None,
    };
    let skipped: Vec<usize> = notes.skipped.iter().map(|skipped| skipped.part).collect();
    let why = notes.skipped.last().map(|last| {
        let (form, parts) = numbers(&skipped);
        tn("parts.skipped", form, &[("n", &parts), ("why", &last.why)])
    });
    let (form, parts) = numbers(&notes.parts);
    let makes = tn("parts.again", form, &[("n", &parts)]);
    let said = [Some(makes), state, why].into_iter().flatten().collect::<Vec<_>>().join(" · ");
    let part = (item.status == Status::Running).then(|| progress.share());
    let buttons = from_queue::button(p, item).into_iter().collect();
    Row { said, part, buttons, ..Row::default() }
}

/// "1–3, 7", and the number by which [`tn`] finds its form: Russian says "часть" for 21 parts too.
fn numbers(parts: &[usize]) -> (u64, String) {
    let parts: BTreeSet<u32> = parts.iter().filter_map(|part| u32::try_from(*part).ok()).collect();
    (if parts.len() > 1 { 2 } else { 1 }, ranges(&parts.into_iter().collect::<Vec<_>>()))
}

#[cfg(test)]
pub(super) fn asked_what_was_made(s: &mut AppState) {
    let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
    s.parts.checks.push(Check { item: 0, of, parts: Vec::new(), passed: BTreeSet::new(), req: Some(7), told: false });
}

#[cfg(test)]
pub(super) fn checks(s: &AppState) -> bool {
    s.parts.checks.iter().any(|check| check.req.is_some())
}

#[cfg(test)]
pub(super) fn asked(s: &mut AppState) {
    s.parts.run = Some(Run { item: 0, save: 0, req: Some(7), job: None, canceling: false, told: false, started: 0.0 });
}

#[cfg(test)]
pub(in crate::ui) mod tests {
    use super::MAKE;
    use crate::engine::EngineMsg;
    use crate::engine::path::FullPath;
    use crate::engine::protocol::{EngineError, Event};
    use crate::i18n::Lang;
    use crate::state::{AppState, Screen};
    use crate::ui::CPU_HEAVY;
    use crate::ui::license;
    use crate::ui::parts::tests::{
        answer as answer_parts, click, focused, node, ready_with_two, rest, shown, wheel_down, window, with_parts_of,
        with_segments, with_state, write,
    };
    use crate::ui::parts::{self, Act, Change, Named, demo};
    use crate::ui::queue::jobs::{self, NewJob};
    use crate::ui::queue::listen::tests::{app, new};
    use crate::ui::queue::store::{self, Folder};
    use crate::ui::queue::{self, Kind, MAX_STARTS, Status};
    use crate::ui::shell::{self, EngineStatus};
    use crate::ui::theme::Palette;
    use mimvox_license::Mode;
    use rune::TextEdit;
    use rune::runtime::Runtime;
    use serde::Deserialize;
    use serde_json::{Value, json};
    use std::sync::atomic::{AtomicU64, Ordering};

    const PATH: &str = "/data/outputs/20261113_150102.mp3";

    fn part(id: &str, number: usize, text: &str) -> Value {
        json!({ "id": id, "part": number, "text": text })
    }

    fn both() -> Value {
        json!([part("a", 2, "Dos."), part("b", 3, "Tres.")])
    }

    fn task(parts: Value) -> NewJob {
        task_of(PATH, "made-now", parts)
    }

    /// A task for parts of this result.
    pub fn task_of(path: &str, sha256: &str, parts: Value) -> NewJob {
        let numbers: Vec<&Value> = parts.as_array().unwrap().iter().map(|part| &part["part"]).collect();
        let name = std::path::Path::new(path).file_name().unwrap().to_str();
        NewJob {
            kind: Kind::Takes,
            title: "One. Two. Three.".into(),
            voice_id: "v".into(),
            voice: "V".into(),
            lang: "uk".into(),
            preset: String::new(),
            method: MAKE,
            about: json!({ "name": name, "sha256": sha256, "parts": numbers }),
            params: json!({ "path": path, "sha256": sha256, "parts": parts }),
            source: Some(path.into()),
            chapters: None,
        }
    }

    /// The parts of a result are open, and the queue has a task for two of them that is not in the file yet.
    fn queued() -> (AppState, u64) {
        crate::i18n::set_for_thread(Lang::En);
        let mut s = app();
        demo(&mut s);
        let id = s.queue.add_job(task(both()), 1.0);
        (s, id)
    }

    /// The same, and the task is being made as `job-1`.
    fn making(folder: &Folder) -> (AppState, u64) {
        let (mut s, id) = queued();
        assert!(queue::pump(&mut s));
        queue::save_to(&mut s, folder);
        answer(&mut s, Ok(json!({ "job": "job-1", "path": PATH, "sha256": "made-now", "parts": "ok" })));
        (s, id)
    }

    pub fn asked(s: &AppState) -> Vec<(&str, &Value)> {
        s.shell.asked.iter().flatten().map(|(method, params)| (method.as_str(), params)).collect()
    }

    /// The engine answers the last request for takes, and the queue goes on.
    fn answer(s: &mut AppState, result: Result<Value, EngineError>) {
        let at = asked(s).iter().rposition(|(method, _)| *method == MAKE).expect("a request for takes");
        shell::engine_says(s, &EngineMsg::Response { id: at as u64 + 1, result });
    }

    /// The engine tells this of the result whose parts it makes.
    fn event(s: &mut AppState, name: &str, more: Value) {
        let of = s.queue.running().and_then(|id| super::result(s.queue.get(id)?));
        let of = of.unwrap_or(Named { path: PATH.into(), sha256: "made-now".into() });
        let mut data = json!({ "path": of.path, "sha256": of.sha256 });
        data.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
        engine_tells(s, name, data);
    }

    /// An event with all that the engine says in it: `data`, which names the result, and how many parts have new takes
    /// by then. Of closed parts that is one more than the app heard last, so none of them can be made twice.
    pub fn engine_tells(s: &mut AppState, name: &str, mut data: Value) {
        static COUNTS: AtomicU64 = AtomicU64::new(1);
        let of = Named::deserialize(&data).unwrap();
        let made = data["part"].as_u64().filter(|_| name == "parts.made").map(|part| part as usize);
        let (takes, is_there) = if s.parts.is_of(&of) {
            let takes = &s.parts.takes;
            (takes.len(), made.is_some_and(|part| takes.contains_key(&part)))
        } else {
            let card = s.speak.takes.iter().find(|card| of.names(card));
            (card.map_or(0, |card| card.takes as usize), false)
        };
        data["parts"] = json!("ok");
        data["takes"] = json!(takes + usize::from(made.is_some() && !is_there));
        data["counted"] = json!(COUNTS.fetch_add(1, Ordering::Relaxed));
        let event = Event { event: name.into(), job: Some("job-1".into()), data };
        shell::engine_says(s, &EngineMsg::Event(event));
    }

    fn made(s: &mut AppState, id: &str, number: usize) {
        event(s, "parts.made", json!({ "id": id, "part": number, "take": 2 }));
    }

    /// The engine has a take of the part that is being made.
    pub fn first_made(s: &mut AppState) {
        first_made_with(s, &json!({}));
    }

    /// The same, and the event has this too.
    pub fn first_made_with(s: &mut AppState, more: &Value) {
        let part = to_make(s, s.queue.running().expect("a task that is being made"))[0].clone();
        let mut told = json!({ "id": part["id"], "part": part["part"], "take": 2 });
        told.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
        event(s, "parts.made", told);
    }

    /// The engine finds nothing to say in the part that is being made.
    pub fn first_skipped(s: &mut AppState) {
        let part = to_make(s, s.queue.running().expect("a task that is being made"))[0].clone();
        skipped(s, part["id"].as_str().unwrap(), part["part"].as_u64().unwrap() as usize);
    }

    /// The engine is done with the task that is being made.
    pub fn all_done(s: &mut AppState) {
        event(s, "parts.done", json!({}));
    }

    const NOTHING: &str = "There is nothing to say in this text.";

    fn skipped(s: &mut AppState, id: &str, number: usize) {
        event(s, "parts.skipped", json!({ "id": id, "part": number, "code": "nothing_to_say", "message": NOTHING }));
    }

    fn exit(s: &mut AppState) {
        shell::engine_says(s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
    }

    fn restarted(s: &mut AppState) {
        let ready = || Some("ready".to_owned());
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: ready(), rvc: ready() });
    }

    fn refused(code: &str, reason: Option<&str>) -> EngineError {
        EngineError { reason: reason.map(str::to_owned), ..EngineError::new(code, "The voice is gone.") }
    }

    fn status(s: &AppState, id: u64) -> Status {
        s.queue.get(id).unwrap().status
    }

    fn why(s: &AppState, id: u64) -> Option<&str> {
        s.queue.get(id).unwrap().error.as_deref()
    }

    /// The parts that the task still has to make.
    fn to_make(s: &AppState, id: u64) -> &Value {
        &s.queue.get(id).unwrap().params["parts"]
    }

    pub fn selected(s: &AppState) -> Vec<usize> {
        (1..=24).filter(|part| s.parts.selection.has(*part)).collect()
    }

    const NOT_SAVED: &str = "The parts were not made. The queue could not be saved. Check that the disk has free \
                             space and that the data folder is not read-only.";

    /// A folder in the place of the file fails the write, as a full disk does.
    fn full(name: &str) -> Folder {
        let folder = Folder::new(name);
        folder.path().create_dir_all().unwrap();
        folder
    }

    #[test]
    fn a_task_is_sent_once_the_file_of_the_queue_has_it() {
        let (mut s, id) = queued();
        assert!(queue::pump(&mut s));
        assert_eq!((asked(&s), status(&s, id)), (vec![], Status::Running));
        queue::save_to(&mut s, &Folder::new("takes-first"));
        let params = json!({ "path": PATH, "sha256": "made-now", "parts": both() });
        assert_eq!((asked(&s), status(&s, id)), (vec![("parts.make", &params)], Status::Running));
    }

    #[test]
    fn a_task_that_changed_is_sent_once_the_file_has_the_change() {
        let (mut s, id) = queued();
        let folder = Folder::new("takes-changed");
        s.queue.follow(&folder.dir(), || Some(folder.path()));
        queue::pump(&mut s);
        let (place, file) = queue::to_save(&mut s, || Some(folder.path())).unwrap();
        let params = json!({ "path": "/moved/a.mp3", "sha256": "made-now", "parts": both() });
        s.queue.next_turn(id, MAKE, params.clone());
        assert!(!queue::saved(&mut s, store::write(&place, file)));
        queue::save_to(&mut s, &folder);
        assert_eq!(asked(&s), [("parts.make", &params)]);
    }

    #[test]
    fn a_task_whose_queue_cannot_be_saved_fails_with_the_reason_and_its_parts_are_selected_again() {
        let (mut s, id) = queued();
        let text = queue::add(&mut s, new("a text"));
        s.shell.toasts.clear();
        queue::pump(&mut s);
        queue::save_to(&mut s, &full("takes-full"));
        assert_eq!((status(&s, id), why(&s, id)), (Status::Failed, Some(NOT_SAVED)));
        let toasts: Vec<&str> = s.shell.toasts.iter().map(|t| t.text.as_str()).collect();
        assert_eq!((toasts, selected(&s)), (vec![NOT_SAVED], vec![2, 3]));
        assert_eq!(asked(&s), []);
        assert!(queue::pump(&mut s) && s.queue.running() == Some(text), "a text does not need the file");
    }

    #[test]
    fn a_task_that_the_file_has_does_not_fail_with_a_later_save() {
        let (mut s, id) = making(&Folder::new("takes-saved"));
        queue::add(&mut s, new("a text"));
        queue::save_to(&mut s, &full("takes-full-later"));
        assert_eq!(status(&s, id), Status::Running);
    }

    #[test]
    fn a_task_fails_while_the_data_folder_is_away() {
        let (mut s, id) = queued();
        queue::pump(&mut s);
        assert!(queue::to_save(&mut s, || None).is_none());
        assert_eq!((status(&s, id), why(&s, id), selected(&s)), (Status::Failed, Some(NOT_SAVED), vec![2, 3]));
    }

    #[test]
    fn a_task_has_no_try_again_however_it_ended() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type End = fn(&mut AppState, u64);
        let ends: [(End, Status); 3] = [
            (|s, _| event(s, "parts.error", json!({ "code": "x", "message": "No." })), Status::Failed),
            (|s, id| s.queue.stopped(id), Status::Stopped),
            (|s, id| s.queue.app_closed(id), Status::Waiting),
        ];
        for (end, ended) in ends {
            let (mut s, id) = making(&Folder::new("takes-again"));
            made(&mut s, "a", 2);
            end(&mut s, id);
            assert_eq!(status(&s, id), ended);
            s.screen = Screen::Queue;
            let mut rt = window(s);
            let there = |key: &str| node(&rt, key).is_some();
            assert_eq!([there(&format!("queue-retry-{id}")), there("queue-try-failed")], [false; 2], "{ended:?}");
            queue::retry(&mut rt.state, id);
            assert_eq!(status(&rt.state, id), ended);
        }
    }

    #[test]
    fn the_parts_of_a_task_that_is_removed_before_it_is_made_are_selected_again() {
        let (mut s, id) = queued();
        jobs::stop_or_remove(&mut s, id);
        assert_eq!((s.queue.items.len(), selected(&s)), (0, vec![2, 3]));
    }

    /// The history of the queue is full of items that came after the task, so it leaves the list as it ends.
    #[test]
    fn a_task_that_leaves_the_full_history_as_it_ends_has_its_parts_selected_again() {
        type End = fn(&mut AppState, u64);
        let ends: [(&str, bool, End); 7] = [
            ("an error", true, |s, _| event(s, "parts.error", json!({ "code": "x", "message": "No." }))),
            ("Stop", true, |s, id| {
                jobs::stop_or_remove(s, id);
                event(s, "parts.error", json!({ "code": "cancelled", "message": "Canceled." }));
            }),
            ("Stop, and the engine ended", true, |s, id| {
                jobs::stop_or_remove(s, id);
                exit(s);
            }),
            ("Stop before it was sent", false, jobs::stop_or_remove),
            ("a queue that is not saved", false, |s, _| queue::save_to(s, &full("takes-history-full"))),
            ("nothing made in three starts", false, |s, id| {
                s.queue.put_back(id);
                s.parts.run = None;
                s.queue.items[0].starts = MAX_STARTS;
                answer_the_check(s, Ok(json!([])));
            }),
            ("a refusal", false, |s, _| {
                queue::save_to(s, &Folder::new("takes-history-refused"));
                answer(s, Err(refused("not_found", None)));
            }),
        ];
        for (way, sent, end) in ends {
            let (mut s, id) = if sent { making(&Folder::new("takes-history")) } else { begun() };
            for _ in 0..queue::KEEP_FINISHED {
                let text = s.queue.add(new("a text"), 2.0);
                s.queue.stopped(text);
            }
            end(&mut s, id);
            assert_eq!((s.queue.get(id).map(|item| item.status), selected(&s)), (None, vec![2, 3]), "{way}");
        }
    }

    #[test]
    fn a_task_that_ended_does_not_select_its_parts_once_more_when_it_is_removed() {
        for end in ["parts.error", "parts.done"] {
            let (mut s, id) = making(&Folder::new("takes-removed"));
            made(&mut s, "a", 2);
            event(&mut s, end, json!({ "code": "not_found", "message": "The voice is gone." }));
            (2..=3).for_each(|part| s.parts.selection.set_by_user(part, false));
            jobs::stop_or_remove(&mut s, id);
            assert_eq!((s.queue.items.len(), selected(&s)), (0, vec![]), "{end}");
        }
    }

    #[test]
    fn the_row_of_a_task_that_ended_names_all_its_parts() {
        type End = fn(&mut AppState, u64);
        let ends: [(End, &str); 3] = [
            (|s, _| event(s, "parts.done", json!({})), "Make parts 2–3 again"),
            (|s, _| event(s, "parts.error", json!({ "code": "x", "message": "No." })), "Make parts 2–3 again · No."),
            (
                |s, id| {
                    jobs::stop_or_remove(s, id);
                    event(s, "parts.error", json!({ "code": "cancelled", "message": "Stopped." }));
                },
                "Make parts 2–3 again · Stopped",
            ),
        ];
        for (end, line) in ends {
            let (mut s, id) = making(&Folder::new("takes-row-ended"));
            made(&mut s, "a", 2);
            end(&mut s, id);
            assert_eq!(says(&s, id).0, line);
        }
    }

    #[test]
    fn a_move_of_the_data_folder_changes_both_paths_of_a_task_and_its_parts_stay_locked() {
        let [from, to] = ["takes-old-place", "takes-new-place"]
            .map(|name| FullPath::full(std::env::temp_dir().join(name)).expect("a folder"));
        let [old, new] = [&from, &to].map(|folder| folder.plain().unwrap().join("outputs").join("a.wav"));
        let (mut s, id) = queued();
        let item = s.queue.items.iter_mut().find(|item| item.id == id).unwrap();
        item.params["path"] = json!(old);
        item.job.as_mut().unwrap().source = Some(old.clone());
        s.parts.open.as_mut().unwrap().path = old;
        store::moved(&mut s.queue.items, &from, &to);
        parts::moved(&mut s, &from, &to);
        let item = s.queue.get(id).unwrap();
        assert_eq!((&item.params["path"], item.job.as_ref().unwrap().source.as_ref()), (&json!(new), Some(&new)));
        assert_eq!(parts::lock::all(&s).len(), 2);
    }

    /// The user has deleted the open result, whose parts the tasks of [`task`] make.
    fn deleted(s: &mut AppState) {
        parts::deleted(s, std::path::Path::new(PATH), Some("made-now"));
        let tasks = s.queue.items.iter().filter(|item| item.kind == Kind::Takes).count();
        assert_eq!((tasks, s.parts.is_open(), s.parts.left.len()), (0, false, 0));
    }

    #[test]
    fn a_task_that_waits_leaves_the_queue_with_its_result() {
        for (paused, starts) in [(false, 0), (true, 0), (true, 1)] {
            let (mut s, _) = queued();
            s.queue.items[0].starts = starts;
            s.queue.paused = paused;
            deleted(&mut s);
            assert_eq!(asked(&s), []);
        }
    }

    #[test]
    fn a_task_of_another_result_stays_in_the_queue_when_a_result_is_deleted() {
        let (mut s, _) = queued();
        s.queue.items.clear();
        let others = [("/data/outputs/b.mp3", "made-now"), (PATH, "z9")];
        let ids = others.map(|(path, sha256)| s.queue.add_job(task_of(path, sha256, both()), 1.0));
        parts::deleted(&mut s, std::path::Path::new(PATH), Some("made-now"));
        assert_eq!(s.queue.items.iter().map(|item| item.id).collect::<Vec<_>>(), ids);
    }

    #[test]
    fn the_task_that_is_being_made_is_canceled_when_its_result_is_deleted() {
        let (mut s, _) = making(&Folder::new("takes-deleted"));
        let text = queue::add(&mut s, new("a text"));
        deleted(&mut s);
        assert_eq!(asked(&s).last(), Some(&("tts.cancel", &json!({ "job": "job-1" }))));
        assert!(!queue::pump(&mut s), "the engine still makes it");
        engine_tells(
            &mut s,
            "parts.error",
            json!({
                "path": PATH, "sha256": "made-now", "code": "cancelled", "message": "Stopped.",
            }),
        );
        assert_eq!((s.parts.left.len(), queue::pump(&mut s), s.queue.running()), (0, true, Some(text)));
    }

    #[test]
    fn a_task_whose_result_is_deleted_before_the_engine_answered_the_request_is_canceled_after() {
        let (mut s, _) = queued();
        queue::pump(&mut s);
        queue::save_to(&mut s, &Folder::new("takes-deleted-sent"));
        deleted(&mut s);
        assert_eq!(asked(&s).len(), 1);
        answer(&mut s, Ok(json!({ "job": "job-1" })));
        assert_eq!(asked(&s).last(), Some(&("tts.cancel", &json!({ "job": "job-1" }))));
    }

    #[test]
    fn a_task_whose_result_is_deleted_before_it_was_sent_is_not_sent() {
        let (mut s, _) = begun();
        deleted(&mut s);
        let text = queue::add(&mut s, new("a text"));
        assert!(queue::pump(&mut s) && s.queue.running() == Some(text));
        queue::save_to(&mut s, &Folder::new("takes-deleted-unsent"));
        assert_eq!(asked(&s).iter().filter(|(method, _)| *method == MAKE).count(), 0);
    }

    /// The mode is this one from now on, as the next frame tells the queue.
    fn turn_mode(s: &mut AppState, change: fn(&mut AppState)) {
        change(s);
        let paused = std::mem::replace(&mut s.queue.paused, true);
        queue::settle(s);
        s.queue.paused = paused;
    }

    fn with_the_license(s: &mut AppState) {
        license::demo(s, true, true);
    }

    /// A task that was sent in Commercial mode waits, and the license was lost since.
    fn without_the_license() -> (AppState, u64) {
        let (mut s, _) = queued();
        s.queue.items.clear();
        turn_mode(&mut s, with_the_license);
        let id = s.queue.add_job(task(both()), 1.0);
        turn_mode(&mut s, license::demo_lost);
        (s, id)
    }

    /// Part 1 of the open result is sent. What each task makes then.
    fn sent_beside(s: &mut AppState) -> Vec<Vec<usize>> {
        s.parts.part = Some(1);
        parts::again::press(s);
        let tasks = s.queue.items.iter().filter(|item| item.kind == Kind::Takes);
        tasks.map(|item| super::sent(item).iter().map(|sent| sent.part).collect()).collect()
    }

    #[test]
    fn a_task_of_commercial_mode_goes_on_once_the_license_is_back() {
        let (mut s, id) = without_the_license();
        assert_eq!((queue::pump(&mut s), status(&s, id)), (false, Status::Waiting));
        turn_mode(&mut s, with_the_license);
        assert_eq!(goes_on(&mut s, &Folder::new("takes-license-back")), both());
        assert_eq!(status(&s, id), Status::Running);
    }

    #[test]
    fn parts_that_are_sent_in_personal_mode_do_not_join_a_task_that_waits_for_the_license() {
        let (mut s, _) = without_the_license();
        assert_eq!(sent_beside(&mut s), [vec![2, 3], vec![1]]);
        assert_eq!(goes_on(&mut s, &Folder::new("takes-license-own"))[0]["part"], 1, "and do not wait with it");
    }

    #[test]
    fn parts_that_are_sent_in_commercial_mode_do_not_join_a_personal_task() {
        let (mut s, _) = queued();
        turn_mode(&mut s, with_the_license);
        assert_eq!(sent_beside(&mut s), [vec![2, 3], vec![1]]);
    }

    #[test]
    fn a_task_of_commercial_mode_is_made_as_personal_once_the_user_chooses_personal_mode() {
        let (mut s, id) = without_the_license();
        turn_mode(&mut s, with_the_license);
        turn_mode(&mut s, |s| license::choose(s, false));
        restarted(&mut s);
        assert_eq!((license::mode(&s), goes_on(&mut s, &Folder::new("takes-personal"))), (Mode::Personal, both()));
        assert_eq!(status(&s, id), Status::Running);
    }

    /// The app closes with its queue saved in this folder, and starts again.
    fn next_run(mut last: AppState, folder: &Folder) -> AppState {
        queue::save_to(&mut last, folder);
        next_run_of(folder)
    }

    /// The app starts with the queue of this folder.
    pub fn next_run_of(folder: &Folder) -> AppState {
        let mut s = app();
        assert!(s.queue.follow(&folder.dir(), || Some(folder.path())));
        s
    }

    /// The queue is written, and the task that waits in it is sent. What of it the engine is asked for.
    fn goes_on(s: &mut AppState, folder: &Folder) -> Value {
        assert!(queue::pump(s));
        queue::save_to(s, folder);
        answer(s, Ok(json!({ "job": "job-1" })));
        asked(s).last().unwrap().1["parts"].clone()
    }

    #[test]
    fn a_task_from_the_file_of_the_last_run_is_sent() {
        let folder = Folder::new("takes-restart");
        let mut s = next_run(queued().0, &folder);
        assert_eq!(goes_on(&mut s, &folder), both());
    }

    #[test]
    fn a_task_that_was_cut_off_goes_on_by_itself_with_what_is_missing() {
        type Before = fn(&mut AppState);
        let ends: [(&str, Before); 2] = [("the app closed", |_| ()), ("the engine had stopped before that", exit)];
        for (what, before) in ends {
            let folder = Folder::new("takes-cut-off");
            let (mut last, id) = making(&folder);
            made(&mut last, "a", 2);
            before(&mut last);
            let mut s = next_run(last, &folder);
            assert_eq!(status(&s, id), Status::Waiting, "{what}");
            assert_eq!(goes_on(&mut s, &folder), json!([part("b", 3, "Tres.")]), "{what}");
        }
    }

    /// A take has the id of its request, and the engine makes no other one for an id that it knows.
    #[test]
    fn what_the_app_did_not_hear_of_before_it_ended_is_asked_for_with_the_same_ids() {
        type Tell = fn(&mut AppState, &str, usize);
        let ends: [(&str, bool, Tell); 3] =
            [("a part", false, made), ("the last part", true, made), ("a skipped part", true, skipped)];
        for (what, first_was_heard, tell) in ends {
            let folder = Folder::new("takes-not-heard");
            let (mut last, id) = making(&folder);
            if first_was_heard {
                made(&mut last, "a", 2);
            }
            let left = to_make(&last, id).clone();
            let mut s = next_run(last, &folder);
            assert_eq!(goes_on(&mut s, &folder), left, "{what}");
            for sent in left.as_array().unwrap() {
                tell(&mut s, sent["id"].as_str().unwrap(), sent["part"].as_u64().unwrap() as usize);
            }
            event(&mut s, "parts.done", json!({}));
            assert_eq!((status(&s, id), queue::pump(&mut s)), (Status::Done, false), "{what}");
        }
    }

    #[test]
    fn the_file_has_the_start_of_a_task_before_its_request_goes_out() {
        let folder = Folder::new("takes-start");
        let (mut s, id) = queued();
        queue::save_to(&mut s, &folder);
        for run in 1..MAX_STARTS {
            queue::pump(&mut s);
            if asked(&s).is_empty() {
                queue::save_to(&mut s, &folder);
            }
            assert_eq!(asked(&s).len(), 1);
            s = next_run_of(&folder);
            assert_eq!((status(&s, id), s.queue.get(id).unwrap().starts), (Status::Waiting, run), "killed at once");
        }
    }

    /// The queue as this version saves it while part 3 is being made and part 2 was.
    const SAVED: &str = r#"{"version":1,"paused":false,"paused_why":null,"next_id":2,"items":[{"id":1,"kind":"takes",
        "status":"running","added":1.0,"after":0,"title":"One.Two.Three.","voice_id":"v","voice":"V","lang":"en",
        "preset":"","method":"parts.make","params":{"parts":[{"id":"b","part":3,"text":"Tres."}],
        "path":"outputs/a.wav","sha256":"a1"},"source":"outputs/a.wav",
        "about":{"name":"a.wav","parts":[2,3],"sha256":"a1"},"needed":false,"starts":1,"path":null,"video":null,
        "duration_s":0.0,"elapsed_s":null,"personal":false,"error":null}]}"#;

    #[test]
    fn an_older_version_that_has_the_queue_for_a_while_keeps_the_task_which_goes_on_after_it() {
        let folder = Folder::new("takes-older");
        folder.write(SAVED);
        let there = store::by_the_released_version(&folder, |q| _ = q.add(new("a text"), 6.0));
        assert_eq!(there.items.iter().map(|item| item.kind).collect::<Vec<_>>(), [Kind::Speak]);
        let written: Value = serde_json::from_str(&folder.path().read_to_string().unwrap()).unwrap();
        assert_eq!(written["items"][1], serde_json::from_str::<Value>(SAVED).unwrap()["items"][0]);
        let mut s = next_run_of(&folder);
        assert_eq!((status(&s, 1), goes_on(&mut s, &folder)), (Status::Waiting, json!([part("b", 3, "Tres.")])));
        let path = folder.dir().join("outputs/a.wav").to_path_buf();
        assert_eq!(asked(&s).last().unwrap().1["path"], json!(path));
    }

    #[test]
    fn a_task_that_makes_no_part_in_three_runs_of_the_app_fails() {
        let folder = Folder::new("takes-runs");
        let (mut s, id) = making(&folder);
        for _ in 1..MAX_STARTS {
            s = next_run(s, &folder);
            assert_eq!(goes_on(&mut s, &folder), both());
        }
        s = next_run(s, &folder);
        demo(&mut s);
        assert_eq!((answer_the_check(&mut s, Ok(json!([]))), status(&s, id)), (1, Status::Failed));
        assert_eq!((why(&s, id), selected(&s)), (Some(THREE_TIMES), vec![2, 3]));
    }

    const THREE_TIMES: &str = "The engine stopped three times while making this.";

    /// The queue goes on, and the engine tells what it has answered of the task. How often it was asked.
    fn answer_the_check(s: &mut AppState, answers: Result<Value, EngineError>) -> usize {
        assert!(!queue::pump(s) && !queue::pump(s));
        let checks: Vec<usize> =
            asked(s).iter().enumerate().filter(|(_, (method, _))| *method == "parts.open").map(|(at, _)| at).collect();
        assert_eq!(asked(s)[checks[0]].1, &json!({ "path": PATH, "sha256": "made-now" }));
        let result = answers.and_then(|answers| {
            let mut opened = with_answers(json!([]), answers)?;
            (opened["path"], opened["sha256"]) = (json!(PATH), json!("made-now"));
            Ok(opened)
        });
        shell::engine_says(s, &EngineMsg::Response { id: checks[0] as u64 + 1, result });
        checks.len()
    }

    /// A task that was cut off as often as it may be without a part.
    fn at_its_last_start() -> (AppState, u64) {
        let (mut s, id) = queued();
        s.queue.items.iter_mut().for_each(|item| item.starts = MAX_STARTS);
        (s, id)
    }

    #[test]
    fn a_task_whose_part_was_made_without_the_app_hearing_of_it_goes_on_after_the_third_time() {
        let (mut s, id) = at_its_last_start();
        answer_the_check(&mut s, Ok(serde_json::from_str(MADE).unwrap()));
        assert_eq!((status(&s, id), selected(&s)), (Status::Waiting, vec![]));
        assert_eq!(goes_on(&mut s, &Folder::new("takes-third")), json!([part("b", 3, "Tres.")]));
    }

    #[test]
    fn a_task_fails_after_the_third_time_when_only_another_part_than_was_sent_was_made() {
        let (mut s, id) = at_its_last_start();
        let [made, _] = of_another_part();
        answer_the_check(&mut s, Ok(made));
        assert_eq!((status(&s, id), selected(&s)), (Status::Failed, vec![2, 3]));
    }

    #[test]
    fn a_task_whose_result_the_engine_refuses_after_the_third_time_fails_with_its_sentence() {
        let (mut s, id) = at_its_last_start();
        answer_the_check(&mut s, Err(refused("bad_request", Some("personal_file"))));
        let ended = (status(&s, id), why(&s, id), selected(&s));
        assert_eq!(ended, (Status::Failed, Some("The voice is gone."), vec![2, 3]));
    }

    #[test]
    fn the_parts_close_when_a_task_finds_no_record_of_its_result_after_the_third_time() {
        let (mut s, id) = at_its_last_start();
        answer_the_check(&mut s, Err(refused("bad_request", Some("no_record"))));
        assert_eq!(
            (status(&s, id), why(&s, id), s.parts.is_open()),
            (Status::Failed, Some("The voice is gone."), false)
        );
        let toasts: Vec<&str> = s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
        assert_eq!(toasts, ["The parts were closed. The voice is gone."]);
    }

    /// The engine finds no result, or another one, when the task begins, while it is made, and when it was cut off too
    /// often.
    #[test]
    fn a_task_whose_result_is_gone_or_another_one_leaves_the_queue_as_its_parts_close() {
        type End = fn(EngineError) -> AppState;
        let ends: [(&str, End); 3] = [
            ("a refusal", |e| {
                let (mut s, _) = begun();
                queue::save_to(&mut s, &Folder::new("takes-lost-refused"));
                answer(&mut s, Err(e));
                s
            }),
            ("an error", |e| {
                let (mut s, _) = making(&Folder::new("takes-lost"));
                event(&mut s, "parts.error", json!({ "code": e.code, "message": e.message, "reason": e.reason }));
                s
            }),
            ("a check", |e| {
                let (mut s, _) = at_its_last_start();
                answer_the_check(&mut s, Err(e));
                s
            }),
        ];
        for (reason, says) in [
            ("result_gone", "The result was deleted, so its parts are gone too."),
            ("result_changed", "The parts were closed. The voice is gone."),
        ] {
            for (what, end) in ends {
                let s = end(refused("bad_request", Some(reason)));
                let left = (s.queue.items.len(), s.parts.is_open(), s.parts.left.len());
                let toasts: Vec<&str> = s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
                assert_eq!((left, toasts), ((0, false, 0), vec![says]), "{what}: {reason}");
            }
        }
    }

    #[test]
    fn a_task_fails_when_the_engine_ends_as_it_tells_what_was_made() {
        let (mut s, id) = at_its_last_start();
        queue::pump(&mut s);
        assert_eq!((status(&s, id), asked(&s).len()), (Status::Waiting, 1));
        exit(&mut s);
        assert_eq!((status(&s, id), why(&s, id), selected(&s)), (Status::Failed, Some(THREE_TIMES), vec![2, 3]));
    }

    #[test]
    fn a_task_that_makes_a_part_each_time_goes_on_however_often_it_is_cut_off() {
        let ids = ["a", "b", "c", "d", "e"];
        let parts = |ids: &[&str]| ids.iter().map(|id| part(id, 2, "Dos.")).collect::<Value>();
        assert!(ids.len() > MAX_STARTS.into());
        type CutOff = fn(AppState, &Folder) -> AppState;
        let ways: [(&str, CutOff); 2] = [
            ("the app closes", next_run),
            ("the engine stops", |mut s, _| {
                exit(&mut s);
                restarted(&mut s);
                s
            }),
        ];
        for (way, cut_off) in ways {
            let folder = Folder::new("takes-part-each-time");
            let (mut s, id) = queued();
            s.queue.next_turn(id, MAKE, task(parts(&ids)).params);
            for (at, made_now) in ids.iter().enumerate() {
                assert_eq!(goes_on(&mut s, &folder), parts(&ids[at..]), "{way}");
                made(&mut s, made_now, 2);
                s = cut_off(s, &folder);
            }
            queue::pump(&mut s);
            assert_eq!(status(&s, id), Status::Done, "{way}");
        }
    }

    /// The user quits the app, and it starts again.
    fn after_a_quit(mut last: AppState, folder: &Folder) -> AppState {
        let _one = store::SAVES.lock().unwrap_or_else(|e| e.into_inner());
        queue::save_now(&mut last);
        next_run_of(folder)
    }

    #[test]
    fn a_task_that_was_not_sent_as_the_app_quits_waits_with_the_starts_that_it_had() {
        for starts in [0, 1] {
            let folder = Folder::new("takes-quit-unsent");
            let (mut s, id) = queued();
            s.queue.follow(&folder.dir(), || Some(folder.path()));
            s.queue.items[0].starts = starts;
            assert!(queue::pump(&mut s));
            let (place, file) = queue::to_save(&mut s, || Some(folder.path())).unwrap();
            store::write(&place, file);
            let s = after_a_quit(s, &folder);
            assert_eq!((status(&s, id), s.queue.get(id).unwrap().starts), (Status::Waiting, starts));
        }
    }

    #[test]
    fn a_task_that_was_not_sent_as_the_app_quits_does_not_begin_again() {
        let _one = store::SAVES.lock().unwrap_or_else(|e| e.into_inner());
        let (mut s, id) = begun();
        s.train.quit_requested = true;
        for _ in 0..2 {
            shell::settle(&mut s, &mut rune::Tx::default());
        }
        assert_eq!(status(&s, id), Status::Waiting);
    }

    #[test]
    fn a_task_that_was_being_stopped_as_the_app_closed_does_not_go_on() {
        let folder = Folder::new("takes-stop-close");
        let (mut last, id) = making(&folder);
        jobs::stop_or_remove(&mut last, id);
        let mut s = after_a_quit(last, &folder);
        queue::save_to(&mut s, &folder);
        assert!(!queue::pump(&mut s));
        assert_eq!((status(&s, id), asked(&s)), (Status::Stopped, vec![]));
    }

    #[test]
    fn a_save_into_the_folder_that_was_in_use_before_does_not_count() {
        let (from, to) = (Folder::new("takes-from"), Folder::new("takes-to"));
        let (mut s, id) = queued();
        s.queue.follow(&from.dir(), || Some(from.path()));
        queue::pump(&mut s);
        let (place, file) = queue::to_save(&mut s, || Some(from.path())).unwrap();
        let late = store::write(&place, file);
        s.queue.follow(&to.dir(), || Some(to.path()));
        queue::saved(&mut s, late);
        assert_eq!((status(&s, id), asked(&s)), (Status::Running, vec![]));
        queue::save_to(&mut s, &to);
        assert_eq!(asked(&s).len(), 1);
    }

    /// A task that begins anew after the engine was busy, and a save of its first start that the app hears of only now.
    fn begun_anew(folder: &Folder) -> (AppState, u64, store::Written) {
        let (mut s, id) = begun();
        queue::save_to(&mut s, folder);
        s.queue.not_saved(&std::io::ErrorKind::StorageFull.into());
        let (place, file) = queue::to_save(&mut s, || Some(folder.path())).unwrap();
        let late = store::write(&place, file);
        answer(&mut s, Err(refused("busy", None)));
        queue::save_to(&mut s, folder);
        let heard = Event { event: "another.event".into(), job: None, data: json!({}) };
        shell::engine_says(&mut s, &EngineMsg::Event(heard));
        assert!(queue::pump(&mut s));
        (s, id, late)
    }

    #[test]
    fn a_task_that_begins_anew_is_not_sent_with_a_save_of_its_earlier_start() {
        let folder = Folder::new("takes-anew");
        let (mut s, _, late) = begun_anew(&folder);
        assert!(!queue::saved(&mut s, late));
        assert_eq!(asked(&s).len(), 1);
        queue::save_to(&mut s, &folder);
        assert_eq!(asked(&s).len(), 2);
    }

    #[test]
    fn a_task_that_begins_anew_does_not_fail_with_a_failed_save_of_its_earlier_start() {
        let (mut s, id, late) = begun_anew(&Folder::new("takes-anew-full"));
        let saved = Err(std::io::ErrorKind::StorageFull.into());
        queue::saved(&mut s, store::Written { saved, ..late });
        assert_eq!((status(&s, id), selected(&s)), (Status::Running, vec![]));
    }

    /// A task that begins while the app went on from a folder that takes no file to this one, and that failed save.
    fn failed_save_of_the_folder_before(to: &Folder) -> (AppState, u64, store::Written) {
        let from = Folder::new("takes-from-full");
        let (mut s, id) = queued();
        s.queue.follow(&from.dir(), || Some(from.path()));
        queue::pump(&mut s);
        from.path().create_dir_all().unwrap();
        let (place, file) = queue::to_save(&mut s, || Some(from.path())).unwrap();
        let late = store::write(&place, file);
        assert!(late.saved.is_err());
        s.queue.follow(&to.dir(), || Some(to.path()));
        (s, id, late)
    }

    #[test]
    fn a_task_does_not_fail_with_a_save_into_the_folder_that_was_in_use_before() {
        let to = Folder::new("takes-to-after-full");
        let (mut s, id, late) = failed_save_of_the_folder_before(&to);
        queue::saved(&mut s, late);
        assert_eq!((status(&s, id), selected(&s)), (Status::Running, vec![]));
        queue::save_to(&mut s, &to);
        assert_eq!(asked(&s).len(), 1);
    }

    #[test]
    fn a_saved_queue_is_not_written_again_for_the_folder_that_was_in_use_before() {
        let to = Folder::new("takes-to-saved");
        let (mut s, _, late) = failed_save_of_the_folder_before(&to);
        queue::save_to(&mut s, &to);
        queue::saved(&mut s, late);
        assert!(queue::to_save(&mut s, || Some(to.path())).is_none());
    }

    #[test]
    fn a_made_part_leaves_its_task() {
        let folder = Folder::new("takes-made");
        let (mut s, id) = making(&folder);
        queue::save_to(&mut s, &folder);
        made(&mut s, "a", 2);
        assert_eq!((status(&s, id), to_make(&s, id)), (Status::Running, &json!([part("b", 3, "Tres.")])));
        queue::save_to(&mut s, &folder);
        let saved: Value = serde_json::from_str(&folder.path().read_to_string().unwrap()).unwrap();
        assert_eq!(saved["items"][0]["params"]["parts"], json!([part("b", 3, "Tres.")]));
        assert_eq!(saved["items"][0]["about"]["parts"], json!([2, 3]), "what its row shows stays");
    }

    #[test]
    fn an_event_that_does_not_match_what_was_sent_leaves_the_task_as_it_is() {
        for wrong in [json!({ "part": 3 }), json!({ "sha256": "another" }), json!({ "path": "/o/b.wav" })] {
            let (mut s, id) = making(&Folder::new("takes-event-wrong"));
            let mut told = json!({ "id": "a", "part": 2, "take": 2 });
            told.as_object_mut().unwrap().extend(wrong.as_object().unwrap().clone());
            event(&mut s, "parts.made", told);
            assert_eq!(to_make(&s, id), &both(), "{wrong}");
        }
    }

    #[test]
    fn a_skipped_part_leaves_its_task_is_selected_again_and_says_why() {
        let (mut s, id) = making(&Folder::new("takes-skipped"));
        typed(&mut s, "Dos.");
        parts::press(&mut s, 2);
        s.parts.selection.set_by_user(2, false);
        skipped(&mut s, "a", 2);
        assert_eq!((status(&s, id), to_make(&s, id)), (Status::Running, &json!([part("b", 3, "Tres.")])));
        assert_eq!((selected(&s), super::why_skipped(&s, 2).as_deref()), (vec![2], Some(NOTHING)));
        made(&mut s, "b", 3);
        event(&mut s, "parts.done", json!({}));
        assert_eq!((status(&s, id), selected(&s)), (Status::Done, vec![2]));
        assert_eq!([2, 3].map(|part| super::why_skipped(&s, part)), [Some(NOTHING.to_owned()), None]);
    }

    #[test]
    fn a_part_says_why_it_was_skipped_as_long_as_its_text_is_that_one() {
        let (mut s, _) = making(&Folder::new("takes-skipped-text"));
        typed(&mut s, "Dos.");
        skipped(&mut s, "a", 2);
        for (text, says) in [("Dos!", false), (" Dos.", true), ("", false)] {
            typed(&mut s, text);
            assert_eq!(super::why_skipped(&s, 2).is_some(), says, "{text}");
        }
        typed(&mut s, "Dos.");
        parts::press(&mut s, 2);
        assert!(super::why_skipped(&s, 2).is_some(), "in a closed row too");
        s.parts.open.as_mut().unwrap().sha256 = "another".into();
        assert_eq!(super::why_skipped(&s, 2), None);
    }

    #[test]
    fn a_selection_that_comes_back_goes_when_the_change_is_taken_back() {
        let (mut s, _) = making(&Folder::new("takes-skipped-selection"));
        let text = text_of(&s, 2);
        typed(&mut s, "Dos.");
        s.parts.selection.set_by_user(2, false);
        for (id, number) in [("a", 2), ("b", 3)] {
            skipped(&mut s, id, number);
        }
        assert_eq!(selected(&s), [2, 3]);
        typed(&mut s, &text);
        assert_eq!(selected(&s), [3], "nothing changed in part 3, so its selection is the user's");
    }

    #[test]
    fn a_task_ends_with_the_job_of_the_engine() {
        let (mut s, id) = making(&Folder::new("takes-done"));
        made(&mut s, "a", 2);
        made(&mut s, "b", 3);
        assert_eq!(status(&s, id), Status::Running);
        event(&mut s, "parts.done", json!({}));
        assert_eq!((status(&s, id), selected(&s)), (Status::Done, vec![]));
        assert!(!parts::making(&s));
    }

    #[test]
    fn an_error_ends_the_task_and_selects_the_parts_that_were_not_made() {
        for name in ["parts.error", "job.error"] {
            let (mut s, id) = making(&Folder::new("takes-error"));
            made(&mut s, "a", 2);
            event(&mut s, name, json!({ "code": "not_found", "message": "The voice is gone." }));
            assert_eq!((status(&s, id), why(&s, id)), (Status::Failed, Some("The voice is gone.")), "{name}");
            assert_eq!((to_make(&s, id), selected(&s)), (&json!([part("b", 3, "Tres.")]), vec![3]));
            assert!(!parts::making(&s));
        }
    }

    #[test]
    fn an_event_of_another_job_does_not_end_the_task() {
        let (mut s, id) = making(&Folder::new("takes-other"));
        let done = Event { event: "parts.done".into(), job: Some("job-2".into()), data: json!({}) };
        shell::engine_says(&mut s, &EngineMsg::Event(done));
        assert_eq!(status(&s, id), Status::Running);
    }

    #[test]
    fn a_task_waits_for_an_engine_that_is_not_free() {
        for (code, reason) in [("busy", None), ("not_ready", Some("loading")), ("not_ready", Some("paused"))] {
            let (mut s, id) = queued();
            queue::pump(&mut s);
            queue::save_to(&mut s, &Folder::new("takes-busy"));
            answer(&mut s, Err(refused(code, reason)));
            assert_eq!((status(&s, id), selected(&s)), (Status::Waiting, vec![]), "{code} {reason:?}");
            assert_eq!(s.queue.get(id).unwrap().starts, 0, "it does not count as a start");
            assert!(!parts::making(&s) && !queue::pump(&mut s), "not at once");
            let heard = Event { event: "another.event".into(), job: None, data: json!({}) };
            shell::engine_says(&mut s, &EngineMsg::Event(heard));
            assert!(queue::pump(&mut s) && s.queue.running() == Some(id), "{code} {reason:?}");
        }
    }

    #[test]
    fn a_refused_task_fails_with_the_sentence_of_the_engine() {
        for (code, reason) in [("not_found", None), ("bad_request", Some("path.denied")), ("internal", None)] {
            let (mut s, id) = queued();
            queue::pump(&mut s);
            queue::save_to(&mut s, &Folder::new("takes-refused"));
            answer(&mut s, Err(refused(code, reason)));
            assert_eq!((status(&s, id), why(&s, id)), (Status::Failed, Some("The voice is gone.")), "{code}");
            assert_eq!((selected(&s), parts::making(&s)), (vec![2, 3], false), "{code}");
        }
    }

    /// How often the engine was asked what it says of the open parts.
    fn asked_anew(s: &AppState) -> usize {
        asked(s).iter().filter(|(method, _)| *method == "parts.open").count()
    }

    /// A voice can have a name that looks like one of code.
    #[test]
    fn a_task_whose_voice_or_model_cannot_speak_at_its_turn_fails_with_the_whole_sentence() {
        const WHY: &str = "The voice anna_v2 is not there anymore, so no new takes can be made.";
        for (code, reason) in [
            ("not_found", None),
            ("not_ready", None),
            ("bad_request", Some("personal_voice")),
            ("bad_request", Some("commercial")),
        ] {
            let (mut s, id) = queued();
            queue::pump(&mut s);
            queue::save_to(&mut s, &Folder::new("takes-cannot-speak"));
            let before = asked_anew(&s);
            answer(&mut s, Err(EngineError { message: WHY.into(), ..refused(code, reason) }));
            assert_eq!((status(&s, id), why(&s, id)), (Status::Failed, Some(WHY)), "{code}, {reason:?}");
            assert_eq!(s.shell.toasts.iter().map(|toast| &toast.text).collect::<Vec<_>>(), [WHY], "{code}, {reason:?}");
            assert_eq!((selected(&s), asked_anew(&s) - before), (vec![2, 3], 1), "{code}, {reason:?}");
        }
    }

    #[test]
    fn a_name_at_the_start_of_the_sentence_of_the_engine_keeps_its_small_letters() {
        const WHY: &str = "anna_v2 sesi artık yok, bu yüzden yeni deneme yapılamaz.";
        let (mut s, id) = queued();
        queue::pump(&mut s);
        queue::save_to(&mut s, &Folder::new("takes-small-letters"));
        answer(&mut s, Err(EngineError { message: WHY.into(), ..refused("not_found", None) }));
        assert_eq!((why(&s, id), s.shell.toasts.last().unwrap().text.as_str()), (Some(WHY), WHY));
    }

    #[test]
    fn a_task_that_waits_for_the_engine_changes_nothing_in_what_it_says_of_the_parts() {
        let (mut s, _) = queued();
        queue::pump(&mut s);
        queue::save_to(&mut s, &Folder::new("takes-not-anew"));
        let before = asked_anew(&s);
        answer(&mut s, Err(refused("not_ready", Some("loading"))));
        assert_eq!(asked_anew(&s), before);
    }

    #[test]
    fn a_stopped_task_ends_with_its_job_and_leaves_the_part_that_was_still_made() {
        let (mut s, id) = making(&Folder::new("takes-stop"));
        jobs::stop_or_remove(&mut s, id);
        jobs::stop_or_remove(&mut s, id);
        assert_eq!(asked(&s)[1..], [("tts.cancel", &json!({ "job": "job-1" }))], "once");
        made(&mut s, "a", 2);
        event(&mut s, "parts.error", json!({ "code": "cancelled", "message": "Canceled." }));
        assert_eq!((status(&s, id), to_make(&s, id)), (Status::Stopped, &json!([part("b", 3, "Tres.")])));
        assert_eq!((selected(&s), parts::making(&s)), (vec![3], false));
    }

    /// A task whose turn has come, while the file of the queue does not have it as begun yet.
    fn begun() -> (AppState, u64) {
        let (mut s, id) = queued();
        assert!(queue::pump(&mut s));
        (s, id)
    }

    #[test]
    fn a_task_stopped_before_it_was_sent_ends_at_once() {
        let (mut s, id) = begun();
        jobs::stop_or_remove(&mut s, id);
        assert_eq!((status(&s, id), selected(&s), parts::making(&s)), (Status::Stopped, vec![2, 3], false));
        queue::save_to(&mut s, &Folder::new("takes-stop-unsent"));
        assert_eq!(asked(&s), []);
    }

    #[test]
    fn a_task_that_the_engine_never_heard_of_when_it_ended_has_no_start_more() {
        let (mut s, id) = begun();
        exit(&mut s);
        assert_eq!((status(&s, id), s.queue.get(id).unwrap().starts), (Status::Waiting, 0));
        assert!(!parts::making(&s));
    }

    #[test]
    fn a_task_stopped_before_the_answer_is_canceled_with_it() {
        let (mut s, id) = queued();
        queue::pump(&mut s);
        queue::save_to(&mut s, &Folder::new("takes-stop-early"));
        jobs::stop_or_remove(&mut s, id);
        assert_eq!(asked(&s).len(), 1);
        answer(&mut s, Ok(json!({ "job": "job-1" })));
        assert_eq!(asked(&s)[1..], [("tts.cancel", &json!({ "job": "job-1" }))]);
    }

    #[test]
    fn a_task_stopped_before_a_refusal_does_not_wait_for_the_engine() {
        let (mut s, id) = queued();
        queue::pump(&mut s);
        queue::save_to(&mut s, &Folder::new("takes-stop-busy"));
        jobs::stop_or_remove(&mut s, id);
        answer(&mut s, Err(refused("busy", None)));
        assert_eq!((status(&s, id), selected(&s)), (Status::Stopped, vec![2, 3]));
    }

    #[test]
    fn a_new_engine_gets_what_the_last_one_did_not_make() {
        let folder = Folder::new("takes-exit");
        let (mut s, id) = making(&folder);
        made(&mut s, "a", 2);
        exit(&mut s);
        assert_eq!((status(&s, id), parts::making(&s)), (Status::Waiting, false));
        restarted(&mut s);
        assert!(queue::pump(&mut s));
        queue::save_to(&mut s, &folder);
        assert_eq!(asked(&s).last().unwrap().1["parts"], json!([part("b", 3, "Tres.")]));
    }

    #[test]
    fn a_task_that_ends_the_engine_each_time_fails() {
        let folder = Folder::new("takes-exits");
        let (mut s, id) = making(&folder);
        for _ in 1..MAX_STARTS {
            exit(&mut s);
            restarted(&mut s);
            assert!(queue::pump(&mut s));
            queue::save_to(&mut s, &folder);
        }
        exit(&mut s);
        assert_eq!((status(&s, id), selected(&s)), (Status::Waiting, vec![]));
        restarted(&mut s);
        answer_the_check(&mut s, Ok(json!([])));
        assert_eq!((status(&s, id), selected(&s)), (Status::Failed, vec![2, 3]));
    }

    #[test]
    fn a_task_is_stopped_when_the_engine_ends_before_the_cancel_does() {
        let (mut s, id) = making(&Folder::new("takes-stop-exit"));
        jobs::stop_or_remove(&mut s, id);
        exit(&mut s);
        assert_eq!((status(&s, id), selected(&s)), (Status::Stopped, vec![2, 3]));
    }

    #[test]
    fn a_task_whose_last_part_was_made_is_done_however_its_job_ends() {
        type End = fn(&mut AppState);
        let canceled = |s: &mut AppState| {
            event(s, "parts.error", json!({ "code": "cancelled", "message": "Canceled." }));
        };
        let failed = |s: &mut AppState| {
            event(s, "parts.error", json!({ "code": "internal", "message": "The folder is in use." }));
        };
        let ways: [(&str, bool, u8, End); 6] = [
            ("the engine stops", false, 1, exit),
            ("the engine stops for the third time", false, MAX_STARTS, exit),
            ("the engine stops after Stop", true, 1, exit),
            ("Stop", true, 1, canceled),
            ("a cancel of another program", false, 1, canceled),
            ("an error", false, 1, failed),
        ];
        for (way, stop, starts, end) in ways {
            let folder = Folder::new("takes-last");
            let (mut s, id) = making(&folder);
            for _ in 1..starts {
                exit(&mut s);
                restarted(&mut s);
                assert!(queue::pump(&mut s));
                queue::save_to(&mut s, &folder);
                answer(&mut s, Ok(json!({ "job": "job-1" })));
            }
            made(&mut s, "a", 2);
            if stop {
                jobs::stop_or_remove(&mut s, id);
            }
            made(&mut s, "b", 3);
            end(&mut s);
            assert_eq!((status(&s, id), why(&s, id), selected(&s)), (Status::Done, None, vec![]), "{way}");
            assert!(!parts::making(&s), "{way}");
        }
    }

    #[test]
    fn a_task_that_the_last_run_of_the_app_left_with_every_part_made_is_done() {
        for stop in [false, true] {
            let folder = Folder::new("takes-all-made");
            let (mut last, id) = making(&folder);
            made(&mut last, "a", 2);
            if stop {
                jobs::stop_or_remove(&mut last, id);
            }
            made(&mut last, "b", 3);
            last.queue.paused = true;
            let s = next_run(last, &folder);
            assert_eq!(status(&s, id), Status::Done, "Stop was pressed: {stop}");
        }
    }

    fn text_of(s: &AppState, part: usize) -> String {
        s.parts.chosen(part).unwrap().text
    }

    /// Part 2 is open, and its text is this now.
    fn typed(s: &mut AppState, text: &str) {
        if s.parts.part != Some(2) {
            parts::press(s, 2);
        }
        s.parts.text.edit = TextEdit::new(text);
        parts::hand_in(s);
    }

    /// The changes of a part that go to the engine now, without the name of their result.
    fn notes(s: &mut AppState) -> Vec<Value> {
        let before = asked(s).len();
        parts::settle(s);
        let sent = asked(s).split_off(before).into_iter().filter(|(method, _)| *method == "parts.note");
        let change = |params: &Value| {
            let mut change = params.as_object().unwrap().clone();
            assert!(change.remove("path").is_some() && change.remove("sha256").is_some());
            Value::Object(change)
        };
        sent.map(|(_, params)| change(params)).collect()
    }

    fn edited(text: &str) -> Value {
        json!({ "part": 2, "edit": { "text": text } })
    }

    fn chosen(take: u32) -> Value {
        json!({ "part": 2, "chosen": take })
    }

    #[test]
    fn a_made_part_has_the_text_of_its_new_take() {
        let (mut s, _) = queued();
        typed(&mut s, "Dos.");
        assert_eq!(notes(&mut s), [edited("Dos.")]);
        parts::answer_note(&mut s, Ok(json!({})));
        goes_on(&mut s, &Folder::new("takes-text"));
        made(&mut s, "a", 2);
        assert_eq!((text_of(&s, 2), selected(&s)), ("Dos.".to_owned(), vec![]));
        assert_eq!(notes(&mut s), Vec::<Value>::new(), "the engine has dropped the edit that it made");
    }

    #[test]
    fn a_part_of_another_result_with_the_same_name_does_not_get_the_take() {
        let (mut s, _) = making(&Folder::new("takes-replaced"));
        s.parts.open.as_mut().unwrap().sha256 = "another".into();
        let text = text_of(&s, 2);
        made(&mut s, "a", 2);
        assert_eq!(text_of(&s, 2), text);
    }

    #[test]
    fn a_task_waits_until_the_engine_has_the_changes_of_its_result() {
        let (mut s, id) = queued();
        typed(&mut s, "Dos.");
        assert_eq!(notes(&mut s).len(), 1);
        queue::save_to(&mut s, &Folder::new("takes-notes"));
        assert!(!queue::pump(&mut s), "the change would be stored after its take");
        parts::answer_note(&mut s, Ok(json!({})));
        assert!(queue::pump(&mut s) && s.queue.running() == Some(id));
    }

    /// The engine has "Uno." as the edit of part 2 and could not store the newer "Dos.", which it makes now.
    fn making_over_an_older_edit() -> AppState {
        let (mut s, id) = queued();
        for (text, answer) in [("Uno.", Ok(json!({}))), ("Dos.", Err(refused("internal", None)))] {
            typed(&mut s, text);
            assert_eq!(notes(&mut s), [edited(text)]);
            parts::answer_note(&mut s, answer);
        }
        assert!(queue::pump(&mut s) && s.queue.running() == Some(id), "it does not wait for what cannot be stored");
        queue::save_to(&mut s, &Folder::new("takes-notes-full"));
        s
    }

    /// The changes that the engine is sent and stores once it can again.
    fn stored(s: &mut AppState) -> Vec<Value> {
        s.shell.now += 10.0;
        let mut all = Vec::new();
        while let [note] = notes(s).as_slice() {
            all.push(note.clone());
            parts::answer_note(s, Ok(json!({})));
        }
        all
    }

    #[test]
    fn a_new_take_takes_the_place_of_the_older_edit_of_its_part() {
        let (mut s, _) = making(&Folder::new("takes-older-edit"));
        s.parts.edits.insert(2, serde_json::from_value(json!({ "text": "Uno." })).unwrap());
        s.parts.selection.again(2, true);
        made(&mut s, "a", 2);
        assert_eq!((s.parts.to_say(2).unwrap().text.as_str(), selected(&s)), ("Dos.", vec![]));
    }

    #[test]
    fn the_choice_of_a_new_take_takes_the_place_of_a_change_that_the_engine_could_not_store() {
        let mut s = making_over_an_older_edit();
        made(&mut s, "a", 2);
        assert_eq!(stored(&mut s), [chosen(2)]);
    }

    /// The app can end before the engine has the change of a part, and the next run knows it from the task alone.
    #[test]
    fn a_part_that_was_not_made_has_the_text_that_was_sent_and_the_engine_gets_what_it_lacks_of_it() {
        for engine_has_it in [false, true] {
            let (mut s, id) = making(&Folder::new("takes-lost-change"));
            if engine_has_it {
                typed(&mut s, "Dos.");
                parts::press(&mut s, 2);
                assert_eq!(stored(&mut s), [edited("Dos.")]);
            }
            made(&mut s, "b", 3);
            jobs::stop_or_remove(&mut s, id);
            event(&mut s, "parts.error", json!({ "code": "cancelled", "message": "Canceled." }));
            assert_eq!((s.parts.to_say(2).unwrap().text.as_str(), selected(&s)), ("Dos.", vec![2]));
            let missing = if engine_has_it { vec![] } else { vec![edited("Dos.")] };
            assert_eq!(stored(&mut s), missing, "the engine has the change: {engine_has_it}");
        }
    }

    #[test]
    fn a_new_take_is_chosen_again_after_a_change_that_is_on_its_way_as_it_is_made() {
        let mut s = making_over_an_older_edit();
        s.shell.now += 10.0;
        assert_eq!(notes(&mut s), [edited("Dos.")]);
        made(&mut s, "a", 2);
        parts::answer_note(&mut s, Ok(json!({})));
        assert_eq!(stored(&mut s), [chosen(2)], "the engine can have stored it after the take");
    }

    #[test]
    fn a_text_typed_after_the_take_is_stored_last() {
        let mut s = making_over_an_older_edit();
        s.shell.now += 10.0;
        assert_eq!(notes(&mut s).len(), 1);
        made(&mut s, "a", 2);
        typed(&mut s, "Dos!");
        parts::answer_note(&mut s, Ok(json!({})));
        assert_eq!((stored(&mut s), selected(&s)), (vec![chosen(2), edited("Dos!")], vec![2]));
    }

    /// What the row says of the task, and how much of it is made.
    fn says(s: &AppState, id: u64) -> (String, Option<f32>) {
        let row = (super::MAKER.row)(s, Palette::new(), s.queue.get(id).unwrap());
        (row.said, row.part)
    }

    #[test]
    fn the_row_of_a_task_says_which_parts_it_makes() {
        let many: Vec<usize> = (1..=40).step_by(2).collect();
        for (sent, line) in [
            (vec![2], "Make part 2 again"),
            (vec![1, 3], "Make parts 1, 3 again"),
            (vec![1, 2, 3], "Make parts 1–3 again"),
            (vec![9, 1, 2, 3, 9], "Make parts 1–3, 9 again"),
            (many, "Make parts 1, 3, 5, 7, 9, 11, … again"),
        ] {
            let (mut s, _) = queued();
            let id = s.queue.add_job(task(sent.into_iter().map(|number| part("a", number, "Dos.")).collect()), 1.0);
            assert_eq!(says(&s, id), (line.to_owned(), None));
        }
    }

    #[test]
    fn the_row_of_a_task_shows_its_progress_by_parts() {
        let (mut s, id) = making(&Folder::new("takes-row"));
        assert_eq!(says(&s, id), ("Make parts 2–3 again · part 1 of 2".to_owned(), Some(0.25)));
        made(&mut s, "a", 2);
        assert_eq!(says(&s, id), ("Make parts 2–3 again · part 2 of 2".to_owned(), Some(0.75)));
        event(&mut s, "parts.error", json!({ "code": "not_found", "message": "The voice is gone." }));
        assert_eq!(says(&s, id), ("Make parts 2–3 again · The voice is gone.".to_owned(), None));
    }

    #[test]
    fn the_row_of_a_task_that_was_cut_off_shows_the_progress_it_had() {
        let folder = Folder::new("takes-row-cut-off");
        for (made_before, waits, goes) in [(false, "", " · part 1 of 2"), (true, " · part 2 of 2", " · part 2 of 2")]
        {
            let (mut last, id) = making(&folder);
            if made_before {
                made(&mut last, "a", 2);
            }
            let mut s = next_run(last, &folder);
            assert_eq!(says(&s, id), (format!("Make parts 2–3 again{waits}"), None));
            goes_on(&mut s, &folder);
            assert_eq!(says(&s, id).0, format!("Make parts 2–3 again{goes}"));
        }
    }

    #[test]
    fn the_row_of_a_task_says_which_parts_were_skipped_and_why() {
        let (mut s, id) = making(&Folder::new("takes-row-skipped"));
        skipped(&mut s, "a", 2);
        let one = format!("Make parts 2–3 again · part 2 of 2 · Part 2 was skipped. {NOTHING}");
        assert_eq!(says(&s, id), (one, Some(0.75)));
        skipped(&mut s, "b", 3);
        event(&mut s, "parts.done", json!({}));
        let both = format!("Make parts 2–3 again · Parts 2–3 were skipped. {NOTHING}");
        assert_eq!(says(&s, id), (both, None));
    }

    #[test]
    fn a_task_for_one_part_does_not_count_its_parts() {
        let (mut s, id) = queued();
        s.queue.next_turn(id, MAKE, task(json!([part("a", 2, "Dos.")])).params);
        s.queue.note_job(id, json!({ "name": "a.wav", "sha256": "a1", "parts": [2] }));
        assert!(queue::pump(&mut s));
        queue::save_to(&mut s, &Folder::new("takes-row-one"));
        assert_eq!(says(&s, id), ("Make part 2 again · Generating…".to_owned(), Some(0.5)));
    }

    #[test]
    fn a_task_goes_on_as_its_view_closes() {
        let (mut s, id) = making(&Folder::new("takes-closed"));
        parts::close(&mut s);
        made(&mut s, "a", 2);
        assert_eq!(to_make(&s, id), &json!([part("b", 3, "Tres.")]));
        event(&mut s, "parts.done", json!({}));
        assert_eq!(status(&s, id), Status::Done);
    }

    /// The user asks for the parts of card 1 while the engine makes parts 2 and 3 of its result.
    pub fn opening_during_a_task(name: &str) -> Runtime<AppState> {
        let mut rt = ready_with_two();
        rt.state.queue.add_job(task_of("/o/a.wav", "a1", both()), 1.0);
        assert!(queue::pump(&mut rt.state));
        queue::save_to(&mut rt.state, &Folder::new(name));
        answer(&mut rt.state, Ok(json!({ "job": "job-1" })));
        click(&mut rt, "parts1");
        rt
    }

    /// How often the parts of a result were asked for.
    fn openings(rt: &Runtime<AppState>) -> usize {
        asked(&rt.state).iter().filter(|(method, _)| *method == "parts.open").count()
    }

    /// The engine answers the last request for the parts.
    fn answer_opening(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        let at = asked(&rt.state).iter().rposition(|(method, _)| *method == "parts.open").unwrap();
        answer_parts(rt, at as u64 + 1, result);
    }

    /// The state of part 2 before "Dos." was made of its edit, and after it.
    fn before() -> Value {
        json!([{ "part": 2, "edit": { "text": "Dos." } }])
    }

    fn after() -> Value {
        json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos.", "licence": null, "played": false }], "chosen": 2 }])
    }

    /// The task that the last run of the app left waits in a paused queue, and the user asks for the parts of card 1.
    fn opening_while_the_queue_is_paused() -> (Runtime<AppState>, u64) {
        let mut rt = ready_with_two();
        rt.state.queue.paused = true;
        let id = rt.state.queue.add_job(task_of("/o/a.wav", "a1", both()), 1.0);
        click(&mut rt, "parts1");
        (rt, id)
    }

    /// The parts, and what the engine answered of the requests for new takes.
    fn with_answers(state: Value, answers: Value) -> Result<Value, EngineError> {
        let mut opened = with_state(state)?;
        opened["answers"] = answers;
        Ok(opened)
    }

    const MADE: &str = r#"[{ "id": "a", "part": 2, "take": 2 }]"#;

    fn first_was_made() -> Result<Value, EngineError> {
        with_answers(after(), serde_json::from_str(MADE).unwrap())
    }

    fn both_were_made() -> Result<Value, EngineError> {
        with_answers(after(), json!([{ "id": "a", "part": 2, "take": 2 }, { "id": "b", "part": 3, "take": 2 }]))
    }

    /// The parts of card 2, where the same id was answered.
    fn first_was_made_of_the_other() -> Result<Value, EngineError> {
        let mut opened = with_parts_of("/o/b.wav", "b2")?;
        opened["answers"] = serde_json::from_str(MADE).unwrap();
        Ok(opened)
    }

    #[test]
    fn a_part_that_was_made_without_the_app_hearing_of_it_leaves_its_task_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        answer_opening(&mut rt, first_was_made());
        assert_eq!(to_make(&rt.state, id), &json!([part("b", 3, "Tres.")]));
        assert_eq!((parts::lock::all(&rt.state), selected(&rt.state)), ([3].into(), vec![]));
        jobs::stop_or_remove(&mut rt.state, id);
        assert_eq!(selected(&rt.state), [3], "only what is missing");
    }

    #[test]
    fn a_part_that_was_skipped_without_the_app_hearing_of_it_is_selected_and_says_why_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _) = opening_while_the_queue_is_paused();
        let skipped = json!([{ "id": "a", "part": 2, "code": "nothing_to_say", "message": NOTHING }]);
        answer_opening(&mut rt, with_answers(before(), skipped));
        assert_eq!((selected(&rt.state), said(&rt, 2).as_deref()), (vec![2], Some(NOTHING)));
    }

    /// What a damaged state has of the request for part 2 with this id.
    fn of_another_part() -> [Value; 2] {
        [
            json!([{ "id": "a", "part": 3, "take": 2 }]),
            json!([{ "id": "a", "part": 3, "code": "nothing_to_say", "message": NOTHING }]),
        ]
    }

    #[test]
    fn an_answer_for_another_part_than_was_sent_leaves_the_task_as_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for answers in of_another_part() {
            let (mut rt, id) = opening_while_the_queue_is_paused();
            answer_opening(&mut rt, with_answers(json!([]), answers.clone()));
            assert_eq!((to_make(&rt.state, id), selected(&rt.state)), (&both(), vec![]), "{answers}");
        }
    }

    #[test]
    fn an_answer_for_a_part_of_another_result_leaves_the_task_as_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        click(&mut rt, "parts2");
        answer_opening(&mut rt, first_was_made_of_the_other());
        assert_eq!(to_make(&rt.state, id), &both());
    }

    #[test]
    fn a_part_that_was_left_stays_selected_after_an_answer_for_another_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        jobs::stop_or_remove(&mut rt.state, id);
        let [made, _] = of_another_part();
        answer_opening(&mut rt, with_answers(json!([]), made));
        assert_eq!(selected(&rt.state), [2, 3]);
    }

    #[test]
    fn a_part_that_was_left_is_selected_after_an_answer_for_a_part_of_another_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        jobs::stop_or_remove(&mut rt.state, id);
        click(&mut rt, "parts2");
        answer_opening(&mut rt, first_was_made_of_the_other());
        click(&mut rt, "parts1");
        answer_opening(&mut rt, with_state(json!([])));
        assert_eq!(selected(&rt.state), [2, 3]);
    }

    #[test]
    fn a_waiting_task_whose_parts_were_all_made_is_done_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        answer_opening(&mut rt, both_were_made());
        assert_eq!(status(&rt.state, id), Status::Done);
    }

    #[test]
    fn a_task_whose_parts_turn_out_to_be_made_before_it_is_sent_is_done_at_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        rt.state.queue.paused = false;
        assert!(queue::pump(&mut rt.state));
        answer_opening(&mut rt, both_were_made());
        assert_eq!((status(&rt.state, id), parts::making(&rt.state)), (Status::Done, false));
        queue::save_to(&mut rt.state, &Folder::new("takes-made-unsent"));
        assert!(asked(&rt.state).iter().all(|(method, _)| *method != MAKE));
    }

    #[test]
    fn a_text_typed_since_a_task_ended_stays_as_the_parts_open_with_a_take_of_that_task() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        rt.state.queue.stopped(id);
        answer_opening(&mut rt, with_state(json!([])));
        typed(&mut rt.state, "Dos!");
        parts::press(&mut rt.state, 2);
        parts::open(&mut rt.state, 1);
        answer_opening(&mut rt, first_was_made());
        assert_eq!((rt.state.parts.to_say(2).unwrap().text.as_str(), selected(&rt.state)), ("Dos!", vec![2]));
    }

    #[test]
    fn a_part_that_was_made_is_not_selected_when_its_task_was_removed_before_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = opening_while_the_queue_is_paused();
        jobs::stop_or_remove(&mut rt.state, id);
        answer_opening(&mut rt, first_was_made());
        assert_eq!(selected(&rt.state), [3]);
    }

    #[test]
    fn parts_that_were_read_before_a_part_was_made_are_asked_for_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening");
        made(&mut rt.state, "a", 2);
        answer_opening(&mut rt, with_state(before()));
        assert_eq!((shown(&rt), openings(&rt)), ((0, true), 2), "nothing of the older answer");
        answer_opening(&mut rt, with_state(after()));
        assert_eq!((shown(&rt), openings(&rt)), ((3, false), 2));
        assert_eq!((text_of(&rt.state, 2), selected(&rt.state)), ("Dos.".to_owned(), vec![]));
    }

    #[test]
    fn parts_that_were_read_after_a_part_was_made_are_shown_at_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-new");
        made(&mut rt.state, "a", 2);
        answer_opening(&mut rt, with_state(after()));
        assert_eq!((shown(&rt), openings(&rt)), ((3, false), 1));
    }

    #[test]
    fn a_part_that_is_made_during_the_second_request_for_the_parts_is_looked_for_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let both = || {
            let take = |text: &str| json!([{ "take": 2, "text": text, "licence": null, "played": false }]);
            json!([{ "part": 2, "takes": take("Dos."), "chosen": 2 }, { "part": 3, "takes": take("Tres."), "chosen": 2 }])
        };
        for (second, asked_for) in [(after(), 3), (both(), 2)] {
            let mut rt = opening_during_a_task("takes-opening-twice");
            made(&mut rt.state, "a", 2);
            answer_opening(&mut rt, with_state(before()));
            made(&mut rt.state, "b", 3);
            answer_opening(&mut rt, with_state(second));
            answer_opening(&mut rt, with_state(both()));
            assert_eq!((shown(&rt), openings(&rt)), ((3, false), asked_for));
            assert_eq!([2, 3].map(|part| text_of(&rt.state, part)), ["Dos.", "Tres."]);
        }
    }

    #[test]
    fn a_take_that_is_deleted_by_now_does_not_keep_the_parts_from_opening() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-deleted");
        made(&mut rt.state, "a", 2);
        for _ in 0..2 {
            answer_opening(&mut rt, with_state(json!([])));
        }
        assert_eq!((shown(&rt), openings(&rt)), ((3, false), 2));
    }

    #[test]
    fn a_change_that_the_engine_does_not_have_yet_is_there_after_the_second_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-change");
        answer_opening(&mut rt, with_state(before()));
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        click(&mut rt, "parts-back");
        click(&mut rt, "parts1");
        made(&mut rt.state, "a", 2);
        answer_opening(&mut rt, with_state(before()));
        answer_opening(&mut rt, with_state(after()));
        assert_eq!((shown(&rt), openings(&rt), selected(&rt.state)), ((3, false), 3, vec![1]));
        click(&mut rt, "part-open1");
        assert_eq!(rt.state.parts.text.edit.text, "Uno.");
    }

    #[test]
    fn a_refusal_of_the_second_request_for_the_parts_says_why() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-refused");
        made(&mut rt.state, "a", 2);
        answer_opening(&mut rt, with_state(before()));
        answer_opening(&mut rt, Err(refused("internal", None)));
        assert_eq!(toasts(&rt), ["The parts could not be opened. The voice is gone."]);
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn a_made_part_does_not_hold_up_the_parts_of_another_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-other");
        made(&mut rt.state, "a", 2);
        click(&mut rt, "parts2");
        made(&mut rt.state, "b", 3);
        answer_opening(&mut rt, with_parts_of("/o/b.wav", "b2"));
        assert_eq!((shown(&rt), openings(&rt)), ((2, false), 2));
    }

    #[test]
    fn a_part_that_is_skipped_while_its_view_is_closed_is_selected_and_says_why_when_it_opens_next() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-skipped-closed");
        let id = rt.state.queue.running().unwrap();
        let unchanged = json!([part("a", 2, "Dos."), part("b", 3, "Three.")]);
        rt.state.queue.next_turn(id, MAKE, json!({ "path": "/o/a.wav", "sha256": "a1", "parts": unchanged }));
        click(&mut rt, "parts2");
        let state = |text: &str| with_state(json!([{ "part": 2, "edit": { "text": text } }]));
        skipped(&mut rt.state, "b", 3);
        skipped(&mut rt.state, "a", 2);
        answer_opening(&mut rt, with_parts_of("/o/b.wav", "b2"));
        assert_eq!(selected(&rt.state), Vec::<usize>::new(), "the parts of another result");
        for (text, says, selection) in [("Dos.", Some(NOTHING), vec![2, 3]), ("Dos!", None, vec![2])] {
            click(&mut rt, "parts1");
            answer_opening(&mut rt, state(text));
            assert_eq!(said(&rt, 2).as_deref(), says);
            assert_eq!(selected(&rt.state), selection, "the next time only what changed is selected");
            click(&mut rt, "parts-back");
        }
    }

    #[test]
    fn a_part_that_was_left_while_its_view_was_closed_has_the_text_that_was_sent_when_it_opens_next() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-left-text");
        answer_opening(&mut rt, with_state(json!([])));
        click(&mut rt, "parts-back");
        skipped(&mut rt.state, "a", 2);
        click(&mut rt, "parts1");
        answer_opening(&mut rt, with_state(json!([])));
        assert_eq!((rt.state.parts.to_say(2).unwrap().text.as_str(), selected(&rt.state)), ("Dos.", vec![2]));
    }

    #[test]
    fn a_part_that_was_left_while_its_view_was_closed_moves_with_the_data_folder_and_goes_with_its_result() {
        let [from, to] = ["left-from", "left-to"].map(|name| std::env::temp_dir().join(name));
        let [old, new] = [&from, &to].map(|folder| FullPath::full(folder.clone()).unwrap());
        let named =
            |folder: &FullPath| Named { path: folder.join("outputs/a.wav").plain().unwrap(), sha256: "a1".into() };
        let mut s = app();
        let sent = || serde_json::from_value(part("a", 2, "Dos.")).unwrap();
        s.parts.select_again(named(&old), sent());
        parts::moved(&mut s, &old, &new);
        assert_eq!(s.parts.left, [(named(&new), sent())]);
        parts::deleted(&mut s, &named(&new).path, Some("a1"));
        assert_eq!(s.parts.left, []);
    }

    /// What the row of a part says of it.
    fn said(rt: &Runtime<AppState>, part: usize) -> Option<String> {
        let key = format!("part-said{part}");
        let row = node(rt, &format!("part{part}")).unwrap_or_else(|| panic!("no row of part {part}"));
        let shown = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(&key)).and_then(|e| e.text);
        let aloud = shown.as_ref().is_none_or(|text| row.to_string().contains(text));
        assert!(aloud, "a screen reader does not hear {shown:?}");
        shown
    }

    /// The parts of card 1 are open, with this in part 1, and are asked for again.
    fn opened_again(name: &str, typed: &str) -> Runtime<AppState> {
        let mut rt = opening_during_a_task(name);
        answer_opening(&mut rt, with_state(before()));
        parts::open(&mut rt.state, 1);
        click(&mut rt, "part-open1");
        write(&mut rt, typed);
        rt
    }

    #[test]
    fn open_parts_keep_the_new_take_while_they_are_asked_for_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened_again("takes-opened-again", "One.");
        made(&mut rt.state, "a", 2);
        for state in [before(), after()] {
            assert_eq!((text_of(&rt.state, 2), selected(&rt.state)), ("Dos.".to_owned(), vec![]));
            answer_opening(&mut rt, with_state(state));
        }
        assert_eq!((text_of(&rt.state, 2), selected(&rt.state), openings(&rt)), ("Dos.".to_owned(), vec![], 3));
    }

    #[test]
    fn what_was_typed_in_open_parts_that_were_asked_for_again_stays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened_again("takes-opened-typed", "Uno.");
        answer_opening(&mut rt, with_state(before()));
        assert_eq!(selected(&rt.state), [1], "part 2 is being made");
        click(&mut rt, "part-open1");
        assert_eq!(rt.state.parts.text.edit.text, "Uno.");
    }

    /// The parts of card 1 are open while the engine makes parts 2 and 3 of it, and the queue will not go on by itself.
    fn open_during_a_task(name: &str) -> (Runtime<AppState>, u64) {
        let mut rt = opening_during_a_task(name);
        answer_opening(&mut rt, with_state(json!([])));
        rt.state.queue.paused = true;
        let id = rt.state.queue.running().unwrap();
        (rt, id)
    }

    /// The engine ends, and the next one is there.
    fn engine_comes_back(s: &mut AppState) {
        exit(s);
        shell::engine_says(s, &EngineMsg::Ready(Box::default()));
    }

    #[test]
    fn a_part_that_was_made_as_the_engine_ended_is_unlocked_in_the_open_parts_once_it_is_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = open_during_a_task("takes-back");
        engine_comes_back(&mut rt.state);
        assert_eq!(openings(&rt), 2);
        answer_opening(&mut rt, first_was_made());
        assert_eq!(to_make(&rt.state, id), &json!([part("b", 3, "Tres.")]));
        assert_eq!((parts::lock::all(&rt.state), text_of(&rt.state, 2)), ([3].into(), "Dos.".to_owned()));
    }

    #[test]
    fn the_open_parts_stay_as_the_user_has_them_while_a_new_engine_tells_what_was_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-back-view");
        let mut opened = with_segments(json!(vec![json!({ "original": "Hello." }); 40])).unwrap();
        answer_opening(&mut rt, Ok(opened.clone()));
        rt.state.queue.paused = true;
        click(&mut rt, "part-select4");
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        wheel_down(&mut rt, 40.0);
        rest(&mut rt, 0.0);
        let seen = |rt: &Runtime<AppState>| {
            let parts = &rt.state.parts;
            (parts.text.edit.text.clone(), selected(&rt.state), focused(rt), parts.scrolled())
        };
        let before = seen(&rt);
        assert!(before.3 > 0.0, "{before:?}");
        engine_comes_back(&mut rt.state);
        opened["answers"] = serde_json::from_str(MADE).unwrap();
        answer_opening(&mut rt, Ok(opened));
        rt.settle_all();
        assert_eq!((parts::lock::all(&rt.state), seen(&rt)), ([3].into(), before));
    }

    /// The task ends as the engine does or before the next one tells what was made of it: its parts are selected again.
    fn ended_as_the_engine_comes_back(name: &str, stop: bool) -> Runtime<AppState> {
        let (mut rt, id) = open_during_a_task(name);
        if stop {
            jobs::stop_or_remove(&mut rt.state, id);
        }
        engine_comes_back(&mut rt.state);
        if !stop {
            jobs::stop_or_remove(&mut rt.state, id);
        }
        assert_eq!(selected(&rt.state), [2, 3]);
        rt
    }

    #[test]
    fn a_part_that_was_made_as_the_engine_ended_is_not_selected_anymore_after_its_task_ended() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for stop in [true, false] {
            let mut rt = ended_as_the_engine_comes_back("takes-back-ended", stop);
            answer_opening(&mut rt, first_was_made());
            assert_eq!((selected(&rt.state), text_of(&rt.state, 2)), (vec![3], "Dos.".to_owned()), "Stop: {stop}");
            assert_eq!(rt.state.parts.to_say(2).unwrap().text, "Dos.");
        }
    }

    #[test]
    fn a_task_whose_parts_are_closed_has_only_what_is_missing_once_the_engine_is_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = open_during_a_task("takes-back-closed");
        click(&mut rt, "parts-back");
        engine_comes_back(&mut rt.state);
        answer_opening(&mut rt, first_was_made());
        assert_eq!((to_make(&rt.state, id), shown(&rt)), (&json!([part("b", 3, "Tres.")]), (0, true)));
    }

    #[test]
    fn a_part_that_was_made_as_the_engine_ended_is_not_selected_when_its_result_opens_after_its_task_was_removed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, id) = open_during_a_task("takes-back-left");
        click(&mut rt, "parts-back");
        engine_comes_back(&mut rt.state);
        jobs::stop_or_remove(&mut rt.state, id);
        answer_opening(&mut rt, first_was_made());
        click(&mut rt, "parts1");
        answer_opening(&mut rt, with_state(after()));
        assert_eq!(selected(&rt.state), [3]);
    }

    #[test]
    fn a_text_typed_since_a_task_ended_stays_once_the_engine_tells_of_an_older_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ended_as_the_engine_comes_back("takes-back-typed", false);
        typed(&mut rt.state, "Dos!");
        parts::press(&mut rt.state, 2);
        answer_opening(&mut rt, first_was_made());
        assert_eq!((rt.state.parts.to_say(2).unwrap().text.as_str(), selected(&rt.state)), ("Dos!", vec![2, 3]));
    }

    /// This part of card 1 is sent once more and made before the engine tells of the task that ended.
    fn made_since(s: &mut AppState, id: &str, number: usize, text: &str) {
        s.queue.add_job(task_of("/o/a.wav", "a1", json!([part(id, number, text)])), 2.0);
        s.queue.paused = false;
        while let [_] = notes(s).as_slice() {
            parts::answer_note(s, Ok(json!({})));
        }
        goes_on(s, &Folder::new("takes-back-since"));
        made(s, id, number);
    }

    #[test]
    fn a_newer_take_stays_once_the_engine_tells_of_an_older_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ended_as_the_engine_comes_back("takes-back-newer", false);
        made_since(&mut rt.state, "c", 2, "Drei.");
        answer_opening(&mut rt, first_was_made());
        assert_eq!(text_of(&rt.state, 2), "Drei.");
    }

    #[test]
    fn a_take_shows_once_the_engine_tells_of_it_although_another_part_was_made_since() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ended_as_the_engine_comes_back("takes-back-other", false);
        made_since(&mut rt.state, "c", 3, "Drei.");
        answer_opening(&mut rt, first_was_made());
        assert_eq!(text_of(&rt.state, 2), "Dos.");
    }

    #[test]
    fn a_take_is_chosen_over_the_change_that_its_task_gave_back_once_the_engine_tells_of_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ended_as_the_engine_comes_back("takes-back-note", false);
        assert_eq!(notes(&mut rt.state), [edited("Dos.")]);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        answer_opening(&mut rt, first_was_made());
        let third = json!({ "part": 3, "edit": { "text": "Tres." } });
        assert_eq!(stored(&mut rt.state), [third, chosen(2)], "the engine can have stored it over the take");
    }

    /// The engine ends while it makes parts of a result in this folder. How the app names the result.
    fn cut_off_in(folder: &FullPath) -> (AppState, Named) {
        let of = Named { path: folder.join("outputs/a.wav").plain().unwrap(), sha256: "a1".into() };
        let mut s = app();
        s.queue.add_job(task_of(of.path.to_str().unwrap(), "a1", both()), 1.0);
        goes_on(&mut s, &Folder::new("takes-back-in"));
        exit(&mut s);
        (s, of)
    }

    /// The results that a new engine is asked for.
    fn asked_when_back(s: &mut AppState) -> Vec<Value> {
        let before = asked(s).len();
        shell::engine_says(s, &EngineMsg::Ready(Box::default()));
        let new = asked(s).split_off(before).into_iter().filter(|(method, _)| *method == "parts.open");
        new.map(|(_, params)| params["path"].clone()).collect()
    }

    #[test]
    fn a_new_engine_is_asked_for_the_result_where_it_is_after_the_data_folder_moved() {
        let [old, new] = ["back-from", "back-to"].map(|name| FullPath::full(std::env::temp_dir().join(name)).unwrap());
        let (mut s, _) = cut_off_in(&old);
        parts::moved(&mut s, &old, &new);
        assert_eq!(asked_when_back(&mut s), [json!(new.join("outputs/a.wav").plain().unwrap())]);
    }

    /// The change is stored after the task began, and the engine ends before it makes the part.
    #[test]
    fn a_new_take_is_chosen_over_an_older_change_after_the_data_folder_moved() {
        let [old, new] = ["late-from", "late-to"].map(|name| FullPath::full(std::env::temp_dir().join(name)).unwrap());
        let (mut s, of) = cut_off_in(&old);
        let older = serde_json::from_value(json!({ "text": "Uno." })).unwrap();
        s.parts.change(&of, Change { part: 2, act: Act::Edit(Some(older)) });
        restarted(&mut s);
        assert_eq!(stored(&mut s), [edited("Uno.")]);
        exit(&mut s);
        store::moved(&mut s.queue.items, &old, &new);
        parts::moved(&mut s, &old, &new);
        restarted(&mut s);
        goes_on(&mut s, &Folder::new("takes-late-moved"));
        made(&mut s, "a", 2);
        assert_eq!(stored(&mut s), [chosen(2)]);
    }

    #[test]
    fn a_new_engine_is_not_asked_for_a_deleted_result() {
        let (mut s, of) = cut_off_in(&FullPath::full(std::env::temp_dir().join("back-deleted")).unwrap());
        parts::deleted(&mut s, &of.path, Some(&of.sha256));
        assert_eq!(asked_when_back(&mut s), Vec::<Value>::new());
    }

    #[test]
    fn a_new_engine_is_asked_again_when_the_last_one_ended_before_it_told_what_was_made() {
        let (mut s, of) = cut_off_in(&FullPath::full(std::env::temp_dir().join("back-twice")).unwrap());
        s.queue.paused = true;
        for _ in 0..2 {
            assert_eq!(asked_when_back(&mut s), [json!(of.path)]);
            exit(&mut s);
        }
    }

    pub fn toasts(rt: &Runtime<AppState>) -> Vec<&str> {
        rt.state.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
    }
}
