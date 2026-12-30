//! The one held request for all jobs, and what a view of a job changes.

use super::desk::{self, At, Cloud, Known, Over, Unheard};
use super::{bring, run, texts, wire};
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::queue::{Away, Item, Kind, Phase};
use crate::ui::{licence, shell};
use mimvox_licence::cloud::{Fault, MAX_FILE, Seen, State, View};

/// A smaller step of the bar is not worth saving the queue for.
const STEP: f32 = 0.005;

/// The server refuses a request about more jobs.
const MOST: usize = 50;

/// Seconds. The server holds a request with no news much longer: after an empty answer that comes sooner, the next
/// request waits.
const HELD: f64 = 1.0;

/// Asks for the news of every job, unless that is being asked already.
pub(super) fn wait(s: &mut AppState) {
    let now = shell::clock_now(s);
    let Some(licence) = licence::id(s).map(str::to_owned) else { return };
    if !s.cloud.desk.wait.is_free(now) {
        return;
    }
    s.cloud.desk.forget_asked();
    let mut seen = Vec::new();
    let mut jobs = followed(s);
    if jobs.len() > MOST {
        jobs.sort_by_key(|(id, _)| run::known(s, *id).map(|known| known.turn));
    }
    s.cloud.desk.waits += 1;
    let turn = s.cloud.desk.waits;
    for (id, mut news) in jobs.into_iter().take(MOST) {
        let Some(known) = run::known(s, id) else { continue };
        known.turn = turn;
        known.asked = Some((news.seq, news.after));
        // Nothing is known in this run, or no longer: 0 is behind every job, so the answer comes at once.
        if known.state.is_none() {
            news.seq = 0;
        }
        seen.push(news);
    }
    if !seen.is_empty() {
        s.cloud.desk.wait_began = now;
        let ask = move |cloud: &dyn Cloud| Ok(cloud.wait(&desk::proof_of(cloud, &licence)?, &seen)?);
        desk::run(s, At::Wait, move |cloud, _| ask(cloud), heard);
    }
}

/// The server has more to say of the job than the item knows.
fn is_followed(away: &Away, known: &Known) -> bool {
    let is_made = matches!(away.phase, Phase::Starting | Phase::Making | Phase::Fetching);
    away.job.is_some() && is_made && known.over.is_none() && known.gone.is_none() && !known.is_settled()
}

fn followed(s: &mut AppState) -> Vec<(u64, Seen)> {
    let open: Vec<Item> = s.queue.away_open().cloned().collect();
    let now = shell::clock_now(s);
    let (mut followed, mut stuck) = (Vec::new(), Vec::new());
    for item in open {
        let Some(away) = &item.away else { continue };
        let Some(job) = away.job.clone().filter(|_| !run::is_of_another_licence(s, away)) else { continue };
        let known = s.cloud.desk.known(&item);
        if is_followed(away, known) {
            let is_stuck = away.held.is_some() || known.step.is_late(now);
            let list = if is_stuck { &mut stuck } else { &mut followed };
            list.push((item.id, Seen { job, seq: away.seq, after: known.after }));
        }
    }
    // The server links results in this order, and at most so many in one answer.
    followed.append(&mut stuck);
    followed
}

pub(super) fn heard(s: &mut AppState, views: Result<Vec<View>, Unheard>) {
    let now = shell::clock_now(s);
    let views = match views {
        Ok(views) => views,
        Err(why) => {
            eprintln!("mimvox: the cloud's jobs could not be followed: {why:?}");
            s.cloud.desk.wait.later(now);
            for (id, _) in followed(s) {
                run::note(s, id, |away| away.held = Some(texts::unheard(&why)));
                if let Some(known) = run::known(s, id) {
                    known.was_unknown = false;
                }
            }
            return;
        }
    };
    if views.is_empty() && now - s.cloud.desk.wait_began < HELD {
        s.cloud.desk.wait.later(now);
    }
    for (id, _) in followed(s) {
        let Some(item) = s.queue.get(id).cloned() else { continue };
        let known = s.cloud.desk.known(&item);
        if !known.step.is_late(now) && !known.word.is_late(now) {
            run::note(s, id, |away| away.held = None);
        }
    }
    if !views.iter().any(|view| view.more) {
        give_up_unknown(s, &views);
    }
    for view in views {
        let of = |item: &&Item| item.away.as_ref().is_some_and(|away| away.job.as_ref() == Some(&view.job));
        let id = s.queue.away_open().find(of).map(|item| item.id);
        if let Some(id) = id
            && is_awaited(s, id)
        {
            apply(s, id, view);
        }
    }
}

/// Every job is ahead of `seq` 0, so the server does not know one that was asked with it and is not in the whole answer.
/// A server that stops can answer so too: only the second such answer in a row is believed.
fn give_up_unknown(s: &mut AppState, views: &[View]) {
    for (id, asked) in followed(s) {
        let is_cancelled = s.queue.get(id).and_then(|item| item.away.as_ref()).is_none_or(|away| away.cancelling);
        let is_unknown = !is_cancelled && !views.iter().any(|view| view.job == asked.job);
        let was_asked = |known: &mut Known| known.state.is_none() && known.asked == Some((asked.seq, asked.after));
        if !is_unknown || !run::known(s, id).is_some_and(was_asked) {
            continue;
        }
        if run::known(s, id).is_some_and(|known| std::mem::replace(&mut known.was_unknown, true)) {
            bring::gone(s, id, t("cloud.gone"));
        } else {
            let now = shell::clock_now(s);
            s.cloud.desk.wait.later(now);
        }
    }
}

/// False when another answer moved the item on meanwhile: this one would skip results, or look like a restored server.
fn is_awaited(s: &mut AppState, id: u64) -> bool {
    let Some(seq) = s.queue.get(id).and_then(|item| item.away.as_ref()).map(|away| away.seq) else { return false };
    run::known(s, id).is_some_and(|known| known.asked.take().is_none_or(|asked| asked == (seq, known.after)))
}

/// What the server says of the item's job, whichever request it answers.
pub(super) fn apply(s: &mut AppState, id: u64, view: View) {
    let Some(item) = s.queue.get(id).filter(|item| item.made_elsewhere()).cloned() else { return };
    let Some(away) = &item.away else { return };
    let has_ended = matches!(view.state, State::Done | State::Failed | State::Cancelled);
    if !run::is_of_another_licence(s, away) {
        super::took(s, view.balance);
        if has_ended && view.seq != away.seq {
            super::ask_again(s);
        }
    }
    let now = shell::clock_now(s);
    let known = s.cloud.desk.known(&item);
    if known.over.is_some() || away.phase == Phase::Joining {
        return;
    }
    // The server's data was restored: the results come from the first again.
    if view.seq < away.seq {
        known.list_again();
    }
    (known.state, known.after, known.more) = (Some(view.state), view.next, view.more);
    known.was_unknown = false;
    known.supply = view.supply;
    known.ahead =
        view.wait_s.filter(|wait_s| *wait_s >= super::LEAST_WAIT_S).map(|wait_s| desk::Ahead::new(wait_s, now));
    let is_book = item.kind == Kind::Book;
    let mut are_plain = true;
    let mut sizes = Vec::new();
    for made in view.results {
        if !wire::is_result_name(&made.name) || made.bytes > MAX_FILE {
            eprintln!("mimvox: the cloud listed a result that no job makes, of {} bytes", made.bytes);
            // One bad name does not end a book: its other chapters are paid for.
            are_plain = is_book;
            continue;
        }
        if known.here.get(&made.name).is_some_and(|sha256| *sha256 != made.sha256) {
            known.here.remove(&made.name);
        }
        sizes.push((made.name.clone(), made.bytes));
        known.listed.insert(made.name.clone(), made);
    }
    for name in item.begun().into_iter().flat_map(|begun| begun.taken.iter().chain(&begun.refused)) {
        if let Some(made) = known.listed.get(name) {
            known.here.insert(name.clone(), made.sha256.clone());
        }
    }
    if view.charged > away.credits && view.seq != away.seq {
        eprintln!("mimvox: the cloud charged {} credits for a job of {}", view.charged, away.credits);
    }
    let is_missing = known.missing().is_some();
    let has_failed = matches!(view.state, State::Failed | State::Cancelled);
    // A row whose job was not started, or was cancelled, and all its credits are back.
    let was_not_started =
        view.error.as_ref().is_some_and(|fault| matches!(fault.code.as_str(), "not_started" | "no_card"));
    let is_row = away.was.is_some() && (!away.starting || view.state == State::Cancelled || was_not_started);
    let is_unmade = has_failed && is_row && known.listed.is_empty() && view.returned >= away.credits;
    if view.state == State::Uploading {
        (known.links, known.all_sent) = (None, false);
        known.sent.clear();
    }
    let phase = match view.state {
        State::Uploading => Phase::Sending,
        State::Starting if !is_missing => Phase::Starting,
        State::Making if !is_missing => Phase::Making,
        State::Unknown if !is_missing => match away.phase {
            Phase::Starting | Phase::Making | Phase::Fetching => away.phase,
            _ => Phase::Starting,
        },
        State::Starting | State::Making | State::Unknown | State::Done => Phase::Fetching,
        _ if is_unmade => away.phase,
        // What was made of a book is paid for and still to be fetched.
        State::Failed | State::Cancelled if is_book => Phase::Fetching,
        State::Failed | State::Cancelled => away.phase,
    };
    known.has_ended |= is_book && has_ended && !is_unmade;
    let is_new_fetch = view.state == State::Done && away.phase != Phase::Fetching;
    run::note(s, id, |away| {
        (away.seq, away.phase) = (view.seq, phase);
        away.sizes.extend(sizes);
        // It is paid for: no cancel gives the credits back now, so the result is fetched.
        if view.state == State::Done {
            (away.cancelling, away.fault) = (false, None);
        } else if is_book && has_ended {
            away.cancelling = false;
        }
        away.about_s = view.about_s.filter(|about_s| about_s.is_finite());
        if is_new_fetch {
            away.pct = 0.0;
        } else if view.state != State::Done {
            set_pct(&mut away.pct, view.pct);
        }
        if has_failed {
            away.returned = view.returned;
        }
        if has_failed && !is_unmade {
            away.was = None;
        }
    });
    match view.state {
        State::Failed => {
            eprintln!("mimvox: a job failed in the cloud: {:?}", view.error);
            let fault = view.error.unwrap_or_else(|| Fault { code: String::new(), message: String::new() });
            let failed = Some(texts::failed_as(item.kind, &fault));
            if is_book && !is_unmade {
                if let Some(known) = run::known(s, id) {
                    known.why = failed;
                }
                return;
            }
            run::ends(s, id, Over { failed, reports: true, ..Over::default() });
        }
        State::Cancelled if is_book && !is_unmade => {}
        State::Cancelled => run::ends(s, id, Over { reports: true, ..Over::default() }),
        State::Done if !are_plain => run::fails(s, id, texts::failed("internal")),
        _ if !are_plain => run::give_up(s, id, texts::failed("internal")),
        _ => {}
    }
}

/// True when the bar moved. JSON has no NaN: a queue saved with one could not be read again.
pub(super) fn set_pct(pct: &mut f32, new: f32) -> bool {
    let moves = new.is_finite() && (new.clamp(0.0, 1.0) - *pct).abs() >= STEP;
    if moves {
        *pct = new.clamp(0.0, 1.0);
    }
    moves
}
