//! The life of one item: packed, taken, sent, started, fetched, put in place, reported. A held item keeps its phase.

use super::chooser::says_once;
use super::desk::{self, At, Cloud, Gauge, Over, Unheard};
use super::wire::{self, Trouble};
use super::{begun, book, bring, follow, join, model, texts};
use crate::engine::path::FullPath;
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::away::{self, pack, recordings};
use crate::ui::components::Tone;
use crate::ui::licence::{self, Item as Asset};
use crate::ui::queue::{self, Away, Item, Kind, Phase, Status};
use crate::ui::shell::{self, EngineStatus};
use mimvox_licence::cloud::client::Refused;
use mimvox_licence::cloud::{self, Created, FileIn, Kind as JobKind, Link, MAX_FILE, NewJob, Proof, State, View};
use std::io;

/// Changes the item's job, and saves the queue only when that changed something.
pub(super) fn note(s: &mut AppState, id: u64, change: impl FnOnce(&mut Away)) {
    let Some(away) = s.queue.get(id).and_then(|item| item.away.as_ref()) else { return };
    let mut new = away.clone();
    change(&mut new);
    let is_started = !matches!(new.phase, Phase::Packing | Phase::Sending);
    let was = new.was.take_if(|_| is_started);
    if new != *away {
        s.queue.away_mut(id, |away| *away = new);
    }
    if let Some(was) = was {
        s.queue.has_gone(id, &was);
    }
}

/// The job's own licence is not the one here now: no request about it can be sent.
pub(super) fn is_of_another_licence(s: &AppState, away: &Away) -> bool {
    away.licence.is_none() || away.licence.as_deref() != licence::id(s)
}

/// The chapters of a book are paid for one by one: its job is never left to another licence.
fn waits_for_licence(s: &AppState, id: u64) -> bool {
    let is_taken = |item: &Item| item.kind == Kind::Book && item.away.as_ref().is_some_and(|away| away.job.is_some());
    s.queue.get(id).is_some_and(is_taken)
}

/// The book's job was sent under a licence that is not here: it can only wait or be removed.
pub(super) fn is_stranded(s: &AppState, item: &Item) -> bool {
    let is_foreign = item.away.as_ref().is_some_and(|away| is_of_another_licence(s, away));
    is_foreign && !licence::reading(s) && item.made_elsewhere() && waits_for_licence(s, item.id)
}

/// Does what the item needs next, if anything can be done now.
pub(super) fn step(s: &mut AppState, id: u64) {
    let Some(item) = s.queue.get(id).cloned() else { return };
    let Some(away) = &item.away else { return };
    if !item.made_elsewhere() {
        return report(s, &item, away);
    }
    if s.cloud.desk.known(&item).over.is_some() {
        return finish(s, &item);
    }
    // Nothing is asked of the server for it.
    if away.phase == Phase::Joining {
        if !s.relocate.busy() {
            join::step(s, &item, away);
        }
        return;
    }
    if is_of_another_licence(s, away) {
        if !s.relocate.busy() && is_step_free(s, &item) && begun::takes(s, &item) {
            return;
        }
        if away.cancelling && !waits_for_licence(s, id) {
            return goes_on(s, id);
        }
        note(s, id, |away| away.held = Some(t("cloud.no_licence")));
        return;
    }
    if away.cancelling {
        return call_off(s, &item, away);
    }
    if s.relocate.busy() {
        return;
    }
    match away.phase {
        Phase::Packing => pack_again(s, &item, away),
        Phase::Sending => send(s, &item, away),
        Phase::Starting | Phase::Making | Phase::Fetching => bring::gather(s, &item, away),
        Phase::Joining => {}
    }
}

pub(super) fn is_step_free(s: &mut AppState, item: &Item) -> bool {
    let now = shell::clock_now(s);
    s.cloud.desk.known(item).step.is_free(now)
}

pub(super) fn known(s: &mut AppState, id: u64) -> Option<&mut desk::Known> {
    let item = s.queue.get(id)?;
    Some(s.cloud.desk.known(item))
}

/// The next try follows a later event, and not at once.
pub(super) fn hold(s: &mut AppState, id: u64, why: String) {
    let now = shell::clock_now(s);
    if let Some(known) = known(s, id) {
        known.step.later(now);
    }
    note(s, id, |away| away.held = Some(why));
}

/// Says once, where the user pressed, why the item is not sent yet or not at all.
pub(super) fn says_silence(s: &mut AppState, id: u64) {
    let Some(away) = s.queue.get(id).and_then(|item| item.away.as_ref()) else { return };
    let why = away.fault.clone().or_else(|| away.held.clone().filter(|_| !away.cancelling));
    if let Some(why) = why
        && known(s, id).is_some_and(|known| std::mem::take(&mut known.is_silent))
    {
        says_once(s, Tone::Warning, why);
    }
}

/// The bar of a transfer. True when it moved.
pub(super) fn moved(s: &mut AppState, id: u64, pct: f32) -> bool {
    let Some(item) = s.queue.get(id).cloned() else { return false };
    let Some(away) = &item.away else { return false };
    let shows = match away.phase {
        Phase::Sending => true,
        Phase::Fetching => s.cloud.desk.known(&item).is_listed(),
        _ => false,
    };
    let mut moves = false;
    if shows {
        note(s, id, |away| moves = follow::set_pct(&mut away.pct, pct));
    }
    moves
}

enum May {
    Yes,
    /// Not known yet, or not now: with what the item says meanwhile.
    Later(String),
    Never(String),
}

/// Whether credits may be spent on the item: what Speak asks before it makes anything, for this voice and model.
fn may_take(s: &AppState, item: &Item, away: &Away) -> May {
    if !super::usable(s) {
        let comes_back = licence::comes_back(s);
        return if comes_back { May::Later(t("licence.unconfirmed")) } else { May::Never(t("cloud.commercial_only")) };
    }
    if let Some(why) = licence::personal_only(s, Asset::Model(&away.model)) {
        return May::Never(why);
    }
    let Some(voice) = s.shell.voices.iter().find(|voice| voice.id == item.voice_id) else {
        return if shell::voices_listed(s) {
            May::Never(t("speak.voice_not_found"))
        } else {
            May::Later(engine_wait(s))
        };
    };
    if licence::personal_only(s, Asset::Voice(voice)).is_some() {
        return May::Never(t("licence.choose_voice"));
    }
    if licence::origin_open(s, &voice.id) {
        return May::Never(t("licence.origin_refused"));
    }
    May::Yes
}

/// The server may have the job although its answer never came: only the server can say, and give the credits back.
fn may_be_taken(s: &AppState, away: &Away) -> bool {
    s.queue.is_check_saved(&away.reference)
}

/// False when the item has to wait or has ended.
fn is_allowed(s: &mut AppState, item: &Item, away: &Away) -> bool {
    match may_take(s, item, away) {
        May::Later(why) => note(s, item.id, |away| away.held = Some(why)),
        May::Never(why) if !may_be_taken(s, away) => fails(s, item.id, why),
        May::Yes | May::Never(_) => {
            let is_unsaved = away.checked && !may_be_taken(s, away);
            let held = (is_unsaved && s.queue.is_disk_full).then(|| t("setup.reason_sentence.disk"));
            note(s, item.id, |away| away.held = held);
            return true;
        }
    }
    false
}

/// After a restart, or when the engine was not ready or ended meanwhile.
fn pack_again(s: &mut AppState, item: &Item, away: &Away) {
    if pack::is_running(s, item.id) || !is_step_free(s, item) {
        return;
    }
    // The queue's file does not have the text of a book, but for a row that was sent. The rest of one is still in the
    // work folder.
    let is_known = s.cloud.desk.known(item).unpacked.is_some();
    if item.kind == Kind::Book && !keeps_rest(item) && away.was.is_none() && !is_known {
        return fails(s, item.id, t("cloud.book_unsent"));
    }
    if !is_ready(s) {
        let why = engine_wait(s);
        return note(s, item.id, |away| away.held = Some(why));
    }
    if !is_allowed(s, item, away) {
        return;
    }
    let (draft, why) = match item.kind {
        Kind::Speak | Kind::Book if away.was.is_some() => (row_again(s, away), texts::failed("missing_input")),
        Kind::Speak => (Some(pack::speak(item.params.clone(), &away.model)), String::new()),
        Kind::Book if is_known => (s.cloud.desk.known(item).unpacked.clone(), String::new()),
        Kind::Book => (rest_again(s, item.id, away), texts::failed("missing_input")),
        Kind::Dub => (dub_again(item, &away.model), t("cloud.media_changed")),
        Kind::Train => (training(s, item), texts::no_files(item.kind)),
        Kind::Design | Kind::Cast | Kind::Role => (None, texts::failed("missing_input")),
    };
    match draft {
        Some(draft) => begin_packing(s, item.id, draft),
        None => fails(s, item.id, why),
    }
}

/// The rest of a book as it was agreed to.
fn rest_again(s: &AppState, id: u64, away: &Away) -> Option<pack::Draft> {
    let mut draft = super::rest(s, id)?;
    away.normox.into_iter().for_each(|on| draft.set_normox(on));
    Some(draft)
}

/// The row as it was agreed to.
fn row_again(s: &AppState, away: &Away) -> Option<pack::Draft> {
    let draft = queue::to_cloud::draft(s, away.was.as_ref()?, &away.model).ok()?;
    (draft.parts.len() == away.parts as usize).then_some(draft)
}

const RECORDINGS: &str = "recordings";

/// The params of a training's item: what was priced, and of which files.
pub fn with_recordings(epochs: u32, draft: &pack::Draft) -> serde_json::Value {
    serde_json::json!({ "epochs": epochs, "units": draft.parts[0], RECORDINGS: stamps(&draft.recordings) })
}

fn stamps(recordings: &[recordings::Recording]) -> serde_json::Value {
    recordings.iter().map(|file| serde_json::json!(file.stamp)).collect()
}

/// The training as it was agreed to; `None` when the recordings are others now.
fn training(s: &AppState, item: &Item) -> Option<pack::Draft> {
    let recordings = recordings::list(&s.shell.data_dir, &item.voice_id).ok()?;
    let epochs = item.params["epochs"].as_u64().and_then(|epochs| u32::try_from(epochs).ok())?;
    let units = item.params["units"].as_u64()?;
    if item.params[RECORDINGS] != stamps(&recordings) {
        return None;
    }
    Some(pack::train(&item.voice_id, recordings, epochs, units)).filter(draft_fits)
}

const MEDIA_UNITS: &str = "media_units";
const MEDIA_STAMP: &str = "media_stamp";

/// The params of a dub's item: the tab's request, and what was priced.
pub fn with_media(mut params: serde_json::Value, units: u64, stamp: pack::Stamp) -> serde_json::Value {
    (params[MEDIA_UNITS], params[MEDIA_STAMP]) = (units.into(), serde_json::json!(stamp));
    params
}

/// The user's file; `None` when it is not the one that was priced.
fn media(item: &Item) -> Option<FullPath> {
    let path = FullPath::full(item.params["path"].as_str()?).ok()?;
    (item.params[MEDIA_STAMP] == serde_json::json!(pack::Stamp::of(&path).ok()?)).then_some(path)
}

fn has_lost_media(item: &Item) -> bool {
    item.kind == Kind::Dub && media(item).is_none()
}

fn dub_again(item: &Item, model: &str) -> Option<pack::Draft> {
    let (path, units) = (media(item)?, item.params[MEDIA_UNITS].as_u64()?);
    let mut params = item.params.clone();
    params.as_object_mut()?.retain(|key, _| key != MEDIA_UNITS && key != MEDIA_STAMP);
    Some(pack::dub(params, &path, units as f32, model))
}

/// Why the files of an item cannot be read.
fn no_files(s: &AppState, id: u64) -> String {
    match s.queue.get(id) {
        Some(item) if has_lost_media(item) => t("cloud.media_changed"),
        item => texts::no_files(item.map(|item| item.kind).unwrap_or_default()),
    }
}

pub fn engine_wait(s: &AppState) -> String {
    match s.shell.engine {
        EngineStatus::Stopped { .. } | EngineStatus::Unavailable { .. } => {
            shell::engine_down(s, t("voices.engine_not_running"))
        }
        _ => t("speak.wait_engine"),
    }
}

pub fn is_ready(s: &AppState) -> bool {
    matches!(s.shell.engine, EngineStatus::Ready { .. })
}

pub(super) fn begin_packing(s: &mut AppState, id: u64, draft: pack::Draft) {
    if away::data(s).is_none() {
        return;
    }
    let is_kept = draft.recipe.kind == JobKind::Book && !draft.is_rest;
    if let Some(known) = known(s, id).filter(|_| is_kept) {
        known.unpacked = Some(draft.clone());
    }
    if pack::start(s, id, draft) {
        if let Some(known) = known(s, id) {
            known.pack_refused = false;
        }
        note(s, id, |away| away.held = None);
        return;
    }
    if !is_ready(s) {
        return;
    }
    let now = shell::clock_now(s);
    let Some(known) = known(s, id) else { return };
    if std::mem::replace(&mut known.pack_refused, true) {
        fails(s, id, t("voices.save_file_failed"));
    } else {
        known.step.later(now);
    }
}

pub(super) fn pack(s: &mut AppState, id: u64, exported: pack::Exported) {
    desk::run(s, At::Step(id), move |_, _| exported.pack(), move |s, pack| packed(s, id, pack));
}

pub(super) fn packed(s: &mut AppState, id: u64, pack: Result<pack::Pack, String>) {
    let waits = |item: &Item| item.made_elsewhere() && item.away.as_ref().is_some_and(|a| a.phase == Phase::Packing);
    let Some(item) = s.queue.get(id).filter(|item| waits(item)) else { return };
    let has_lost_media = has_lost_media(item);
    let pack = match pack {
        Ok(pack) => pack,
        Err(_) if has_lost_media => return fails(s, id, t("cloud.media_changed")),
        Err(why) => return fails(s, id, why),
    };
    let folder = away::folder(s, id);
    let is_media = |file: &pack::File| Some(&file.name) == pack.draft.recipe.media.as_ref();
    // Recordings stay where they are; the recipe is in the folder that the pack was made in.
    let made_in = pack.files.first().and_then(|recipe| recipe.path.parent());
    if folder.is_none() || made_in != folder {
        return;
    }
    if pack.files.iter().any(|file| is_media(file) && file.bytes > MAX_FILE) {
        return fails(s, id, t("cloud.too_big"));
    }
    if has_lost_media {
        return fails(s, id, t("cloud.media_changed"));
    }
    if pack.files.iter().any(|file| file.bytes > MAX_FILE) {
        return fails(s, id, t("cloud.too_large"));
    }
    if let Some(known) = known(s, id) {
        known.unpacked = None;
    }
    // Before the server is asked: from here on it may know the reference, so the same files must be sent.
    note(s, id, |away| {
        (away.phase, away.pct) = (Phase::Sending, 0.0);
        away.parts = pack.draft.parts.len() as u32;
    });
}

fn send(s: &mut AppState, item: &Item, away: &Away) {
    if !is_step_free(s, item) {
        return;
    }
    let known = s.cloud.desk.known(item);
    match (&away.job, known.all_sent, known.links.clone()) {
        (Some(job), true, _) if may_start(s, item.id, away) => begin_job(s, item.id, job.clone()),
        (Some(_), true, _) => {}
        (Some(_), false, Some(links)) => upload(s, item.id, links),
        // A job that was taken is paid for: only its links are asked for.
        (Some(_), ..) => take(s, item.id, away),
        (None, ..) if is_allowed(s, item, away) => take(s, item.id, away),
        _ => {}
    }
}

/// A row that was sent is noted first: once the server may have started its job, it does not come back by itself.
fn may_start(s: &mut AppState, id: u64, away: &Away) -> bool {
    if away.was.is_none() || s.queue.is_start_saved(&away.reference) {
        return true;
    }
    let held = s.queue.is_disk_full.then(|| t("setup.reason_sentence.disk"));
    note(s, id, |away| (away.starting, away.held) = (true, held));
    false
}

/// The licence may have been replaced while its job was asked for.
fn took_balance(s: &mut AppState, licence: &str, balance: i64) {
    if licence::id(s) == Some(licence) {
        super::took(s, balance);
    }
}

enum Untaken {
    NoFiles(io::Error),
    Unheard(Unheard),
}

fn take(s: &mut AppState, id: u64, away: &Away) {
    let Some(folder) = away::folder(s, id) else { return };
    let is_first = away.job.is_none();
    if is_first && away.checked && !s.queue.is_check_saved(&away.reference) {
        return;
    }
    if is_first && !away.checked && !away.cancelling {
        return desk::run(
            s,
            At::Step(id),
            move |_, _| pack::read(&folder)?.has_all(),
            move |s, is_as_agreed| match is_as_agreed {
                Ok(()) => {
                    if let Some(known) = known(s, id) {
                        known.is_unasked = true;
                    }
                    note(s, id, |away| away.checked = true);
                }
                Err(e) => took(s, id, Err(Untaken::NoFiles(e)), false),
            },
        );
    }
    let away = away.clone();
    let may_exist = known(s, id).is_none_or(|known| !std::mem::take(&mut known.is_unasked));
    let then = move |s: &mut AppState, taken| took(s, id, taken, may_exist);
    desk::run(s, At::Step(id), move |cloud, _| ask_for_job(cloud, &folder, away), then);
}

fn ask_for_job(cloud: &dyn Cloud, folder: &FullPath, away: Away) -> Result<(String, Created), Untaken> {
    let pack = pack::agreed(folder).map_err(Untaken::NoFiles)?;
    let licence = away.licence.unwrap_or_default();
    let proof = desk::proof_of(cloud, &licence).map_err(Untaken::Unheard)?;
    let files = pack.files.iter().map(|file| FileIn { name: file.name.clone(), bytes: file.bytes }).collect();
    let job = NewJob {
        proof,
        r#ref: away.reference,
        kind: pack.draft.recipe.kind,
        model: pack.draft.model,
        tier: away.tier,
        parts: pack.draft.parts,
        credits: away.credits,
        rev: away.rev,
        language: pack.draft.language,
        files,
    };
    cloud.take(&job).map(|created| (licence, created)).map_err(|why| Untaken::Unheard(why.into()))
}

/// `may_exist`: the server may have made the job before this answer.
fn took(s: &mut AppState, id: u64, taken: Result<(String, Created), Untaken>, may_exist: bool) {
    let Some(item) = s.queue.get(id).cloned() else { return };
    let Some(away) = &item.away else { return };
    let never = match may_take(s, &item, away) {
        May::Never(why) if away.job.is_none() => Some(why),
        _ => None,
    };
    let why = match taken {
        Ok((licence, created)) => {
            took_balance(s, &licence, created.balance);
            let is_new = away.job.as_ref() != Some(&created.job);
            // The server gives links only for a job that was never started.
            let unstarted = never.filter(|_| !created.uploads.is_empty());
            if let Some(known) = known(s, id) {
                if is_new {
                    known.sent.clear();
                    known.list_again();
                }
                known.all_sent = created.uploads.is_empty();
                known.links = Some(created.uploads);
                known.is_silent &= unstarted.is_some();
            }
            note(s, id, |away| {
                away.seq = if is_new { 0 } else { away.seq };
                (away.job, away.held) = (Some(created.job), None);
            });
            if is_new {
                super::ask_again(s);
            }
            if let Some(why) = unstarted {
                give_up(s, id, why);
            } else if away.job.is_none() && !away.cancelling {
                let said = if item.kind == Kind::Book { t("cloud.book_sent") } else { t("cloud.sent") };
                let cost = super::credits(away.credits.into());
                shell::toast(s, Tone::Success, format!("{said} {cost}"));
            }
            return;
        }
        Err(Untaken::NoFiles(_)) if s.relocate.busy() => return,
        Err(Untaken::NoFiles(e)) => {
            eprintln!("mimvox: the files for the cloud cannot be read: {e}");
            let why = no_files(s, id);
            return give_up(s, id, why);
        }
        Err(Untaken::Unheard(Unheard::AnotherLicence)) if away.cancelling && !waits_for_licence(s, id) => {
            return goes_on(s, id);
        }
        Err(Untaken::Unheard(why @ Unheard::AnotherLicence)) => return hold(s, id, texts::unheard(&why)),
        Err(Untaken::Unheard(Unheard::Refused(why))) => why,
    };
    eprintln!("mimvox: the cloud did not take a job: {why:?}");
    // The user is told at once that a row was not sent, and has it back.
    if away.was.is_some() && away.job.is_none() && !may_exist && wire::is_unsent(&why) {
        let why = if why == Refused::Busy { t("cloud.balance_busy") } else { t("cloud.balance_held") };
        return ends(s, id, Over { failed: (!away.cancelling).then_some(why), ..Over::default() });
    }
    if let (Refused::NoCredits { balance }, Some(licence)) = (&why, &away.licence) {
        took_balance(s, licence, *balance);
    }
    let asks_again = match &why {
        why if wire::is_malformed(why) => return give_up(s, id, texts::refused(why)),
        Refused::Unreachable(_) | Refused::Busy => true,
        Refused::Revoked if away.cancelling && away.job.is_none() => false,
        // The licence comes first at the server: this says nothing about a job that is paid for. Each can be reversed.
        Refused::NotActive | Refused::NotALicence | Refused::Revoked | Refused::Closed => may_exist,
        _ => false,
    };
    if asks_again {
        return hold(s, id, texts::held(&why));
    }
    if why == Refused::PriceChanged {
        super::ask_prices_again(s);
    }
    // The credits of a job that was taken come back only with a cancel.
    if away.job.is_some() {
        return give_up(s, id, texts::refused(&why));
    }
    let failed = (!away.cancelling).then(|| never.unwrap_or_else(|| texts::refused(&why)));
    ends(s, id, Over { failed, ..Over::default() });
}

struct Sent {
    names: Vec<String>,
    end: Result<(), Trouble>,
}

fn upload(s: &mut AppState, id: u64, links: Vec<Link>) {
    let Some(folder) = away::folder(s, id) else { return };
    let sent = known(s, id).map(|known| known.sent.clone()).unwrap_or_default();
    let links: Vec<Link> = links.into_iter().filter(|link| !sent.contains(&link.name)).collect();
    let work = move |cloud: &dyn Cloud, gauge: &Gauge| put_all(cloud, gauge, &folder, &links);
    desk::run(s, At::Step(id), work, move |s, sent| uploaded(s, id, sent));
}

fn put_all(cloud: &dyn Cloud, gauge: &Gauge, folder: &FullPath, links: &[Link]) -> Sent {
    let mut names = Vec::new();
    let end = (|| {
        let pack = pack::read(folder).map_err(|_| Trouble::Unreadable)?;
        let file = |link: &Link| pack.files.iter().find(|file| file.name == link.name).ok_or(Trouble::Unreadable);
        let files = links.iter().map(file).collect::<Result<Vec<_>, _>>()?;
        let all = files.iter().map(|file| file.bytes).sum();
        let mut before = 0;
        for (link, file) in links.iter().zip(files) {
            if gauge.stopped() {
                return Err(Trouble::Stopped);
            }
            cloud.put(&link.url, &file.path, &|sent| gauge.goes_on(before + sent, all))?;
            before += file.bytes;
            names.push(link.name.clone());
        }
        // A file that was written to meanwhile was sent as a mix of both.
        pack::read(folder).map(|_| ()).map_err(|_| Trouble::Unreadable)
    })();
    Sent { names, end }
}

fn uploaded(s: &mut AppState, id: u64, sent: Sent) {
    let moves_data = s.relocate.busy();
    let Some(known) = known(s, id) else { return };
    known.sent.extend(sent.names);
    let Err(trouble) = sent.end else {
        (known.all_sent, known.new_links) = (true, false);
        return note(s, id, |away| away.held = None);
    };
    eprintln!("mimvox: a file was not sent to the cloud: {trouble}");
    known.links = None;
    match trouble {
        Trouble::Stopped => {}
        Trouble::LinkRefused | Trouble::Ended if !known.new_links => known.new_links = true,
        Trouble::Unreadable if !moves_data => {
            let why = no_files(s, id);
            give_up(s, id, why);
        }
        Trouble::NotAllowed => give_up(s, id, texts::failed("internal")),
        _ => hold(s, id, t("cloud.held")),
    }
}

/// Asks about a job in the name of the licence that pays for it.
fn ask<T: Send + 'static>(
    s: &mut AppState,
    at: At,
    id: u64,
    request: impl FnOnce(&dyn Cloud, &Proof) -> Result<T, Refused> + Send + 'static,
    then: impl FnOnce(&mut AppState, Result<T, Unheard>) + Send + 'static,
) {
    let licence = s.queue.get(id).and_then(|item| item.away.as_ref()?.licence.clone()).unwrap_or_default();
    desk::run(s, at, move |cloud, _| Ok(request(cloud, &desk::proof_of(cloud, &licence)?)?), then);
}

fn begin_job(s: &mut AppState, id: u64, job: String) {
    ask(s, At::Step(id), id, move |cloud, proof| cloud.start(proof, &job), move |s, view| begun(s, id, view));
}

fn begun(s: &mut AppState, id: u64, view: Result<View, Unheard>) {
    match view {
        Ok(view) => {
            let lacks_files = view.state == State::Uploading;
            let is_started = !lacks_files && !matches!(view.state, State::Failed | State::Cancelled);
            note(s, id, |away| {
                away.phase = if is_started { Phase::Starting } else { away.phase };
                (away.pct, away.held) = (0.0, None);
            });
            follow::apply(s, id, view);
            let now = shell::clock_now(s);
            if let Some(known) = known(s, id).filter(|_| lacks_files) {
                known.step.later(now);
            }
        }
        Err(Unheard::Refused(Refused::NotFound)) => fails(s, id, texts::failed("")),
        Err(Unheard::Refused(why)) if wire::is_malformed(&why) => give_up(s, id, texts::refused(&why)),
        Err(Unheard::Refused(why @ (Refused::NoCredits { .. } | Refused::PriceChanged | Refused::TooMany))) => {
            eprintln!("mimvox: the cloud did not start a job: {why:?}");
            let licence = s.queue.get(id).and_then(|item| item.away.as_ref()?.licence.clone());
            if let (Refused::NoCredits { balance }, Some(licence)) = (&why, licence) {
                took_balance(s, &licence, *balance);
            }
            if why == Refused::PriceChanged {
                super::ask_prices_again(s);
            }
            says_once(s, Tone::Warning, texts::refused(&why));
            give_up(s, id, texts::refused(&why));
        }
        Err(why) => {
            eprintln!("mimvox: a job was not started in the cloud: {why:?}");
            hold(s, id, texts::unheard(&why));
        }
    }
}

/// Why the rest of an ended book cannot be sent now.
pub(super) fn no_rest(s: &AppState, id: u64) -> Option<String> {
    let item = s.queue.get(id)?;
    match may_take(s, item, item.away.as_ref()?) {
        _ if s.relocate.busy() => Some(t("data.moving")),
        May::Later(why) | May::Never(why) => Some(why),
        May::Yes => (!is_ready(s)).then(|| engine_wait(s)),
    }
}

/// Chapters of a book did not come, and what they are made from is in the work folder.
pub(super) fn keeps_rest(item: &Item) -> bool {
    item.away.as_ref().and_then(|away| away.chapters.as_ref()).is_some_and(|chapters| !chapters.left.is_empty())
}

/// The files of an ended item go, but for those that the rest of its book is made from.
pub(super) fn clear(s: &AppState, id: u64, why: away::Why) {
    if !s.queue.get(id).is_some_and(keeps_rest) {
        return away::forget(s, id, why);
    }
    if let Some(Err(e)) = away::folder(s, id).map(|folder| pack::keep_rest(&folder, false)) {
        eprintln!("mimvox: the files of a book that ended could not be removed: {e}");
    }
}

/// The item's work is over: its files go. While the data folder moves they stay, until the item leaves the list.
pub(super) fn leave(s: &mut AppState, id: u64, why: away::Why) {
    s.cloud.desk.forget(id);
    if !s.relocate.busy() {
        clear(s, id, why);
    }
}

pub(super) fn cancel(s: &mut AppState, id: u64) {
    if !super::cancellable(s, id) {
        return;
    }
    let Some(item) = s.queue.get(id).cloned() else { return };
    s.cloud.desk.known(&item).step.stop();
    note(s, id, |away| (away.cancelling, away.held) = (true, None));
    // Until the licence is read, its link would drop the answer.
    if !licence::reading(s) {
        step(s, id);
    }
}

/// The server is not told: it deletes its copies when their time is over.
pub(super) fn discard(s: &mut AppState, id: u64) {
    if super::can_discard(s, id) {
        if let Some(known) = known(s, id) {
            known.over = None;
            known.step.at_once();
        }
        ends(s, id, Over { leaves: true, ..Over::default() });
    }
}

/// The app cannot go on with the job: it is cancelled, so that its credits come back, and the item fails.
pub(super) fn give_up(s: &mut AppState, id: u64, why: String) {
    let Some(away) = s.queue.get(id).and_then(|item| item.away.as_ref()) else { return };
    if away.job.is_none() {
        let failed = (!away.cancelling).then_some(why);
        return ends(s, id, Over { failed, ..Over::default() });
    }
    if away.cancelling {
        return;
    }
    note(s, id, |away| {
        (away.cancelling, away.fault) = (true, Some(why));
    });
}

fn call_off(s: &mut AppState, item: &Item, away: &Away) {
    let Some(job) = away.job.clone() else {
        if s.cloud.desk.known(item).step.is_busy() {
            // The answer to `take` names the job to cancel.
        } else if !may_be_taken(s, away) {
            ends(s, item.id, Over::default());
        } else if is_step_free(s, item) && !s.relocate.busy() {
            take(s, item.id, away);
        }
        return;
    };
    let (id, now) = (item.id, shell::clock_now(s));
    if s.cloud.desk.known(item).word.is_free(now) {
        ask(s, At::Word(id), id, move |cloud, proof| cloud.cancel(proof, &job), move |s, view| called_off(s, id, view));
    }
}

fn called_off(s: &mut AppState, id: u64, view: Result<View, Unheard>) {
    let why = match view {
        Ok(view) => {
            if !matches!(view.state, State::Done | State::Failed | State::Cancelled) {
                wait_with_word(s, id, None);
            }
            return follow::apply(s, id, view);
        }
        Err(why) => why,
    };
    // The job was done before, as `wait` has said meanwhile: its result is fetched.
    if s.queue.get(id).and_then(|item| item.away.as_ref()).is_none_or(|away| !away.cancelling) {
        return;
    }
    match why {
        Unheard::AnotherLicence if !waits_for_licence(s, id) => goes_on(s, id),
        Unheard::Refused(Refused::NotFound) if !is_book(s, id) && away::holds(s, id) => {
            note(s, id, |away| away.cancelling = false);
            bring::gone(s, id, t("cloud.gone"));
        }
        Unheard::Refused(why @ (Refused::NotFound | Refused::Revoked)) => {
            // Nobody says that a job of a revoked licence was not made.
            note(s, id, |away| away.was = away.was.take().filter(|_| away.starting || why == Refused::NotFound));
            ends(s, id, Over::default());
        }
        why => {
            eprintln!("mimvox: a job was not cancelled in the cloud: {why:?}");
            wait_with_word(s, id, Some(texts::unheard(&why)));
        }
    }
}

fn is_book(s: &AppState, id: u64) -> bool {
    s.queue.get(id).is_some_and(|item| item.kind == Kind::Book)
}

/// Ends the cancelled item here, which is all that can be done without the job's licence.
fn goes_on(s: &mut AppState, id: u64) {
    let note = s.queue.get(id).and_then(|item| item.away.as_ref()).and_then(|away| match away.job {
        Some(_) => Some(t("cloud.goes_on")),
        None => may_be_taken(s, away).then(|| t("cloud.may_have_it")),
    });
    ends(s, id, Over { note, ..Over::default() });
}

fn wait_with_word(s: &mut AppState, id: u64, held: Option<String>) {
    let now = shell::clock_now(s);
    if let Some(known) = known(s, id) {
        known.word.later(now);
    }
    note(s, id, |away| away.held = held);
}

pub(super) fn fails(s: &mut AppState, id: u64, why: String) {
    ends(s, id, Over { failed: Some(why), ..Over::default() });
}

/// The item ends now, or as soon as its thread has let go of its files.
pub(super) fn ends(s: &mut AppState, id: u64, over: Over) {
    let Some(item) = s.queue.get(id).filter(|item| item.made_elsewhere()).cloned() else { return };
    let known = s.cloud.desk.known(&item);
    known.step.stop();
    known.over.get_or_insert(over);
    finish(s, &item);
}

/// The one end of every item without a result in place: what is here of one is put in place first.
fn finish(s: &mut AppState, item: &Item) {
    let known = s.cloud.desk.known(item);
    if known.step.is_busy() || s.relocate.busy() {
        return;
    }
    if comes_back(s, item) {
        return;
    }
    let known = s.cloud.desk.known(item);
    let leaves = known.over.as_ref().is_some_and(|over| over.leaves);
    // Without a job, a trained voice in a training's folder is of an item of a queue that was lost.
    let may_hold = if item.kind == Kind::Train { item.may_have_a_voice() } else { item.kind != Kind::Book };
    if may_hold && !leaves && known.kept.is_none() && away::holds(s, item.id) {
        return bring::keep(s, item);
    }
    let known = s.cloud.desk.known(item);
    let is_book = item.kind == Kind::Book;
    let was_taken = item.away.as_ref().is_some_and(|away| away.job.is_some());
    if is_book && was_taken && known.count.is_none() && (!leaves || item.begun().is_some()) {
        return book::count(s, item);
    }
    let count = known.count.take();
    if count.is_none() {
        begun::got_nothing(s, item.id);
    }
    begun::is_over(s, item.id, leaves);
    let known = s.cloud.desk.known(item);
    let is_whole = known.is_all_here();
    let kept = away::results(known.kept.take().unwrap_or_default());
    let Some(over) = known.over.take() else { return };
    let fault = item.away.as_ref().and_then(|away| away.fault.clone());
    // Parts of a split text that are here were paid for. They stay as long as the row does.
    let keeps = !kept.is_empty();
    let damaged = count.is_some().then(|| bring::says_cut(s, item.id)).flatten();
    let stays = is_book && damaged.is_some();
    let damaged = both(damaged, begun::says(s, item.id));
    let reports = over.reports && is_whole && was_taken && !stays;
    // Only the user's press makes such a row here, for it may have been made and paid for.
    let was = item.away.as_ref().filter(|away| away.starting && !over.leaves && over.note.is_none());
    let was = was.and_then(|away| away.was.clone());
    note(s, item.id, |away| {
        (away.held, away.about_s) = (None, None);
        away.was.clone_from(&was);
        away.unreported = reports;
        away.have = kept;
        away.sizes.clear();
        if let Some(count) = count {
            book::note_count(away, count);
        }
    });
    let is_refunded = item.away.as_ref().is_some_and(|away| away.returned >= away.credits);
    let unknown = (was.is_some() && !is_refunded).then(|| t("cloud.unknown"));
    match unknown.or(fault).or(over.failed) {
        Some(why) => {
            let why = both(both(Some(why), over.note), damaged).unwrap_or_default();
            if !was_taken && !over.leaves {
                says_once(s, Tone::Warning, why.clone());
            }
            s.queue.failed(item.id, why);
        }
        None => s.queue.stopped_with(item.id, both(over.note, damaged)),
    }
    if let Some(was) = was {
        s.queue.has_gone(item.id, &was);
    }
    // A run after a crash learns from the work folder which chapters are placed: `report` removes it.
    if keeps || stays || is_book && reports {
        s.cloud.desk.forget(item.id);
    } else {
        leave(s, item.id, if over.leaves { away::Why::Agreed } else { away::Why::Unused });
    }
    if over.leaves {
        let m4b = s.queue.get(item.id).and_then(|item| queue::view::m4b_says(s, item));
        if let Some(says) = both(begun::says(s, item.id), m4b) {
            shell::toast(s, Tone::Warning, says);
        }
        s.queue.remove(item.id);
    }
}

/// A row that was sent ends, and the server was never asked to start its job: it is the row of this computer again. So
/// is a text from Speak that the server never took. A `note` says that the job goes on.
fn comes_back(s: &mut AppState, item: &Item) -> bool {
    let Some(away) = item.away.as_ref().filter(|away| !away.starting) else { return false };
    let known = s.cloud.desk.known(item);
    let has_failed = known.over.as_ref().is_some_and(|over| over.failed.is_some());
    if away.was.is_none() && (item.kind != Kind::Speak || away.job.is_some() || !has_failed) {
        return false;
    }
    let Some(over) = known.over.take_if(|over| !over.leaves && over.note.is_none()) else { return false };
    let why = away.fault.clone().or(over.failed);
    s.queue.comes_back(item.id, why.clone());
    leave(s, item.id, away::Why::Unused);
    if let Some(why) = why {
        shell::toast(s, Tone::Warning, tf("cloud.unsent", &[("why", &why)]));
    }
    true
}

pub(super) fn both(why: Option<String>, more: Option<String>) -> Option<String> {
    let said: Vec<String> = why.into_iter().chain(more).collect();
    (!said.is_empty()).then(|| said.join(" "))
}

/// Tells the server that the files of an ended item can go, once the queue's file says that it has ended: a run that
/// does not know it would ask for them again.
fn report(s: &mut AppState, item: &Item, away: &Away) {
    let (id, now) = (item.id, shell::clock_now(s));
    let Some(job) = away.job.clone().filter(|_| away.unreported) else { return };
    if !s.queue.is_end_saved(&away.reference) {
        return;
    }
    if item.holds_a_voice() && !model::is_here(s, item) {
        return s.queue.fetch_again(id);
    }
    if item.kind != Kind::Train && !s.cloud.desk.known(item).is_cleared {
        if s.relocate.busy() {
            return;
        }
        let is_placed = item.status == Status::Done;
        clear(s, id, if is_placed { away::Why::Placed } else { away::Why::Unused });
        s.cloud.desk.known(item).is_cleared = true;
    }
    if is_of_another_licence(s, away) {
        return;
    }
    if !s.cloud.desk.known(item).word.is_free(now) {
        return;
    }
    let then = move |s: &mut AppState, told: Result<(), Unheard>| {
        let is_over = match &told {
            Ok(()) | Err(Unheard::Refused(Refused::NotFound | Refused::Revoked)) => true,
            Err(Unheard::Refused(why)) => wire::is_malformed(why),
            Err(Unheard::AnotherLicence) => false,
        };
        if !is_over {
            wait_with_word(s, id, None);
        } else {
            note(s, id, |away| away.unreported = false);
            s.cloud.desk.forget(id);
        }
    };
    ask(s, At::Word(id), id, move |cloud, proof| cloud.received(proof, &job), then);
}

/// Files are on their way, and not only waited for.
pub(super) fn is_moving(s: &mut AppState, item: &Item) -> bool {
    let moves =
        item.away.as_ref().is_some_and(|away| matches!(away.phase, Phase::Sending | Phase::Fetching | Phase::Joining));
    moves && (s.cloud.desk.known(item).step.is_busy() || s.cloud.desk.is_converting(item.id))
}

pub(super) fn draft_fits(draft: &pack::Draft) -> bool {
    let kind = draft.recipe.kind;
    let is_made = match kind {
        cloud::Kind::Speak => draft.model != "auto" && !draft.recipe.texts.is_empty() && !draft.lacks_words(),
        cloud::Kind::Book => draft.model != "auto" && super::book::fits(&draft.recipe),
        cloud::Kind::Train => (1..=recordings::MOST).contains(&draft.recordings.len()),
        cloud::Kind::Dub => draft.model != "auto" && draft.media.is_some(),
    };
    is_made && !super::is_too_long(kind, &draft.parts)
}

#[cfg(all(test, not(feature = "appstore")))]
mod tests;
