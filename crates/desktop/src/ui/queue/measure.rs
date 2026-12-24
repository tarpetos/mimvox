//! What the price of an Edit row and of a training needs of their files. It is measured when the menu of the row opens
//! and is not in the queue's file.

use super::{Item, to_cloud};
use crate::engine::EngineMsg;
use crate::engine::protocol::{EngineError, Request};
use crate::state::AppState;
use crate::ui::away::pack::Stamp;
use crate::ui::away::recordings::Recordings;
use crate::ui::{events, redub, shell};
use serde_json::Value;
use std::sync::atomic::{AtomicU64, Ordering};

static TURNS: AtomicU64 = AtomicU64::new(1);

/// Reads the files, off the UI thread.
pub type Read = Box<dyn FnOnce() -> Result<Found, String> + Send>;

pub struct Measure {
    /// What the engine is asked first.
    pub asks: fn(&AppState, &Item) -> Option<Request>,
    /// With the stamp from before it was asked.
    pub reads: fn(&AppState, &Item, Option<Stamp>, Value) -> Result<Read, String>,
    pub failed: fn(&EngineError) -> String,
    /// The file that the engine reads.
    pub stamp: fn(&Item) -> Option<Stamp>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Found {
    Media(redub::Size),
    Voice { level: String, recordings: Recordings },
}

pub struct Measured {
    item: Box<Item>,
    /// Of this measurement alone: its files can be read after the next one began.
    turn: u64,
    request: Option<u64>,
    was: Option<Stamp>,
    found: Option<Result<Found, String>>,
}

impl Measured {
    pub(super) fn is_refused(&self) -> bool {
        matches!(self.found, Some(Err(_)))
    }
}

/// `None` until it is measured.
pub(in crate::ui) fn of<'a>(s: &'a AppState, item: &Item) -> Option<&'a Result<Found, String>> {
    s.queue.measured.as_ref().filter(|measured| to_cloud::is_same(&measured.item, item))?.found.as_ref()
}

/// Begins for the row whose menu is open, once the engine can answer. Nothing while the cloud is not usable.
pub(super) fn follow(s: &mut AppState, item: &Item) {
    let is_begun = s.queue.measured.as_ref().is_some_and(|measured| to_cloud::is_same(&measured.item, item));
    if is_begun || !to_cloud::may_go(item) || !crate::ui::cloud::is_ready(s) || !crate::ui::cloud::usable(s) {
        return;
    }
    let Some(measure) = to_cloud::measure(item.kind) else { return };
    let Some((method, params)) = (measure.asks)(s, item) else { return };
    let was = (measure.stamp)(item);
    let Some(request) = shell::request(s, method, params) else { return };
    let (item, turn) = (Box::new(item.clone()), TURNS.fetch_add(1, Ordering::Relaxed));
    s.queue.measured = Some(Measured { item, turn, request: Some(request), was, found: None });
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Exited { .. } => s.queue.measured = None,
        EngineMsg::Response { id, result } => {
            let is_ours = |measured: &&mut Measured| measured.request == Some(*id);
            let Some(measured) = s.queue.measured.as_mut().filter(is_ours) else { return };
            measured.request = None;
            let (item, turn, was) = (measured.item.clone(), measured.turn, measured.was);
            let Some(measure) = to_cloud::measure(item.kind) else { return };
            let read = match result {
                Ok(answer) => (measure.reads)(s, &item, was, answer.clone()),
                Err(e) => Err((measure.failed)(e)),
            };
            match read {
                Err(why) => found(s, turn, Err(why)),
                Ok(read) if s.shell.scripted() => found(s, turn, read()),
                Ok(read) => {
                    std::thread::spawn(move || {
                        let what = read();
                        events::post(move |s| found(s, turn, what));
                    });
                }
            }
        }
        _ => {}
    }
}

fn found(s: &mut AppState, turn: u64, found: Result<Found, String>) {
    if let Some(measured) = s.queue.measured.as_mut().filter(|measured| measured.turn == turn) {
        measured.found = Some(found);
    }
}

pub(in crate::ui) fn demo(s: &mut AppState, item: &Item, found: Found) {
    let item = Box::new(item.clone());
    s.queue.measured = Some(Measured { item, turn: 0, request: None, was: None, found: Some(Ok(found)) });
}

#[cfg(all(test, not(feature = "appstore")))]
mod tests;
