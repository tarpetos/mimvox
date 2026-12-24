//! The model of a finished training. It stays in the item's folder until it is in a voice.

use super::bring;
use super::desk::{self, Adding, At, Cloud, Gauge};
use super::run::{fails, note};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::away::{self, TRAINED as MODEL};
use crate::ui::components::Tone;
use crate::ui::queue::{Item, Kind};
use crate::ui::{errors, formats, handoff, shell, voices};
use serde_json::{Value, json};
use std::path::PathBuf;

const MAIL: &str = "mimvox@hevlich.com";
const TOLD: &str = "out-0000.done.json";

fn file(s: &AppState, id: u64) -> Option<FullPath> {
    away::folder(s, id)?.child(MODEL).ok().filter(|file| file.is_file())
}

/// The item's model was fetched and checked: only a whole file gets this name, and the packing empties the folder.
pub(super) fn is_here(s: &AppState, item: &Item) -> bool {
    let has_job = item.away.as_ref().is_some_and(|away| away.job.is_some());
    item.kind == Kind::Train && has_job && file(s, item.id).is_some()
}

/// All results that the server lists are here.
pub(super) fn keep(s: &mut AppState, item: &Item) {
    let known = s.cloud.desk.known(item);
    let Some(bytes) = known.listed.get(MODEL).map(|made| made.bytes) else {
        if std::mem::replace(&mut known.was_short, true) {
            fails(s, item.id, t("cloud.gone"));
        } else {
            known.list_again();
        }
        return;
    };
    let Some(folder) = away::folder(s, item.id) else { return };
    let work = move |_: &dyn Cloud, _: &Gauge| {
        let is_whole = folder.child(MODEL).is_ok_and(|file| file.metadata().is_ok_and(|about| about.len() == bytes));
        is_whole.then(|| took(&folder))
    };
    let id = item.id;
    desk::run(s, At::Step(id), work, move |s, whole| match whole {
        Some(elapsed_s) => lands(s, id, elapsed_s),
        None => bring::fetch_again(s, id),
    });
}

/// How long the training took, as the worker told it.
pub(super) fn took(folder: &FullPath) -> Option<f32> {
    let told: Value = serde_json::from_slice(&folder.child(TOLD).ok()?.read().ok()?).ok()?;
    told["elapsed_s"].as_f64().map(|seconds| seconds as f32)
}

pub(super) fn lands(s: &mut AppState, id: u64, elapsed_s: Option<f32>) {
    note(s, id, |away| {
        // The server keeps its copy of a voice that was damaged here.
        (away.unreported, away.pct, away.held, away.about_s) = (away.cut.is_empty(), 1.0, None, None);
        away.cancelling = false;
        away.sizes.clear();
        away.have = vec![MODEL.into()];
    });
    s.queue.trained(id, elapsed_s);
    if let Some(says) = bring::says_cut(s, id) {
        s.queue.noted(id, says);
    }
    s.cloud.desk.forget(id);
    if let Some(name) = s.queue.get(id).map(|item| item.voice.clone()) {
        shell::toast(s, Tone::Success, tf("cloud.trained_here", &[("name", &name)]));
    }
}

/// The kept model of this item; without one it is fetched again, or the user hears that it is gone.
fn held(s: &mut AppState, id: u64) -> Option<(Item, FullPath)> {
    let item = s.queue.get(id).filter(|item| item.holds_a_voice()).cloned()?;
    away::folder(s, id)?;
    if let Some(model) = file(s, id) {
        return Some((item, model));
    }
    if item.away.as_ref().is_some_and(|away| away.unreported) {
        s.queue.fetch_again(id);
    } else {
        shell::toast(s, Tone::Danger, t("cloud.gone"));
    }
    None
}

fn name_of(item: &Item) -> String {
    tf("cloud.trained_name", &[("name", &item.voice)])
}

pub(super) fn add_voice(s: &mut AppState, id: u64) {
    if super::cannot_add_voice(s).is_some() || super::is_adding(s, id) {
        return;
    }
    let Some((item, model)) = held(s, id) else { return };
    let Some(reference) = item.away.as_ref().map(|away| away.reference.clone()) else { return };
    if let Some(request) = shell::request(s, "voices.import", json!({ "bundle": model, "name": name_of(&item) })) {
        s.queue.not_added(id, None);
        s.cloud.desk.adding.push(Adding { id, reference, request });
    }
}

pub(super) fn save_voice(s: &mut AppState, id: u64) {
    if s.shell.scripted() || s.relocate.busy() || s.handoff.saving() {
        return;
    }
    if let Some((item, _)) = held(s, id) {
        voices::ask_for_file(name_of(&item), move |s, dest| save_to(s, id, dest));
    }
}

pub(super) fn save_to(s: &mut AppState, id: u64, dest: PathBuf) {
    if s.relocate.busy() {
        return shell::toast(s, Tone::Danger, t("data.moving"));
    }
    // Two copies to the same name would share one `.part`.
    if s.handoff.saving() {
        return shell::toast(s, Tone::Danger, t("handoff.busy"));
    }
    let Some((_, model)) = held(s, id) else { return };
    match voices::voice_file(dest) {
        Ok(dest) => {
            let to = dest.clone();
            let copy = move || handoff::copy_out(&model, &to);
            s.queue.saving = Some(id);
            handoff::save_beside(s, &dest.clone(), copy, move |s, copied| {
                s.queue.saving = None;
                formats::say_saved(s, &dest, copied);
            });
        }
        Err(why) => shell::toast(s, Tone::Danger, why),
    }
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    let adding = &mut s.cloud.desk.adding;
    match msg {
        EngineMsg::Exited { .. } => adding.clear(),
        EngineMsg::Response { id, result } => {
            let Some(at) = adding.iter().position(|one| one.request == *id) else { return };
            let one = adding.swap_remove(at);
            match result {
                Ok(answer) => added(s, &one, answer),
                Err(e) => not_added(s, &one, &errors::say_or(e, &t("errors.unknown"))),
            }
        }
        _ => {}
    }
}

fn is_of(one: &Adding) -> impl Fn(&&Item) -> bool {
    |item| item.away.as_ref().is_some_and(|away| away.reference == one.reference)
}

fn not_added(s: &mut AppState, one: &Adding, why: &str) {
    if s.queue.get(one.id).filter(is_of(one)).is_some() {
        let said = tf("cloud.not_added", &[("why", &why), ("mail", &MAIL), ("job", &one.reference)]);
        s.queue.not_added(one.id, Some(said));
    }
}

fn added(s: &mut AppState, one: &Adding, answer: &Value) {
    if answer["voice"]["trained"] != true {
        not_added(s, one, &t("cloud.added_untrained"));
    } else if let Some(item) = s.queue.get(one.id).filter(is_of(one)) {
        let name = answer["voice"]["name"].as_str().unwrap_or(&item.voice).to_owned();
        note(s, one.id, |away| away.have.clear());
        away::forget(s, one.id, away::Why::Placed);
        shell::toast(s, Tone::Success, tf("cloud.trained", &[("name", &name)]));
    }
    shell::refresh_voices(s);
}
