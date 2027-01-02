//! What the user changed in the parts of results, on its way to the engine.

mod unsent;

use crate::engine::protocol::{self, EngineError, OpenedParts, PartEdit, Request};
use crate::ui::speak::Take;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::VecDeque;
use std::path::PathBuf;
use unsent::Kept;

/// How long a change rests that the engine could not store now, or that could not be written to the file.
const ASK_AGAIN_S: f64 = 10.0;

/// By which a request names a result.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Named {
    pub path: PathBuf,
    pub sha256: String,
}

impl Named {
    /// None for a result that has no parts to open.
    pub fn of(take: &Take) -> Option<Named> {
        Some(Named { path: take.path.clone(), sha256: take.sha256.clone()? })
    }

    pub fn of_open(open: &OpenedParts) -> Named {
        Named { path: open.path.clone(), sha256: open.sha256.clone() }
    }

    pub fn names(&self, take: &Take) -> bool {
        take.path == self.path && take.sha256.as_ref() == Some(&self.sha256)
    }
}

/// What the user did to a part.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Change {
    pub part: usize,
    #[serde(flatten)]
    pub act: Act,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Act {
    /// The whole unmade edit, or that there is none anymore.
    Edit(Option<PartEdit>),
    /// The take with this number is the chosen one, and there is no unmade edit anymore.
    Choose(u32),
    /// The take with this number is gone.
    Delete(u32),
    /// The take with this number began to play for the first time.
    Played(u32),
}

impl Act {
    /// Nothing is left of the older one once this one is done.
    fn voids(&self, older: &Act) -> bool {
        match self {
            Act::Edit(_) => matches!(older, Act::Edit(_)),
            Act::Choose(_) => matches!(older, Act::Edit(_) | Act::Choose(_)),
            Act::Delete(take) => *older == Act::Played(*take),
            Act::Played(_) => false,
        }
    }

    /// The user did not change the part with it.
    fn is_silent(&self) -> bool {
        matches!(self, Act::Played(_))
    }
}

impl Change {
    /// As [`Act::voids`], for two changes of a result.
    pub fn voids(&self, older: &Change) -> bool {
        self.part == older.part && self.act.voids(&older.act)
    }

    fn request(&self, Named { path, sha256 }: &Named) -> Request {
        match &self.act {
            Act::Edit(edit) => protocol::parts_note(path, sha256, self.part, edit.as_ref()),
            Act::Choose(take) => protocol::parts_choose(path, sha256, self.part, *take),
            Act::Delete(take) => protocol::parts_delete_take(path, sha256, self.part, *take),
            Act::Played(take) => protocol::parts_played(path, sha256, self.part, *take),
        }
    }
}

struct Outbox {
    of: Named,
    /// In the order of the user's actions.
    changes: VecDeque<Change>,
    /// The request with the first change, as long as the engine has not answered it.
    req: Option<u64>,
    /// When it is sent again, after the engine could not store it.
    again_at: Option<f64>,
}

#[derive(Default)]
pub struct Outboxes {
    /// One for each result.
    all: Vec<Outbox>,
    /// The parts of which a change was stored after a task began to make them: a new take that the app does not know yet
    /// can be the older one of the two.
    stored_late: Vec<(Named, usize)>,
    /// The user knows why nothing can be stored now.
    said_why: bool,
    kept: Kept,
}

/// What the user is to hear of a change that was not stored.
pub enum Unstored {
    /// None of the changes of this result can be stored anymore.
    Lost,
    /// The engine could not store it now, and gets it again.
    Waits,
}

impl Outboxes {
    /// What waits of the same part goes when this change makes it void.
    pub fn put(&mut self, of: &Named, change: Change) {
        let at = self.all.iter().position(|outbox| outbox.of == *of).unwrap_or_else(|| {
            self.all.push(Outbox { of: of.clone(), changes: VecDeque::new(), req: None, again_at: None });
            self.all.len() - 1
        });
        let outbox = &mut self.all[at];
        let mut under_way = outbox.req.is_some();
        outbox.changes.retain(|old| std::mem::take(&mut under_way) || !change.voids(old));
        outbox.changes.push_back(change);
    }

    /// Those of this result that the engine has not answered.
    pub fn changes(&self, of: &Named) -> Vec<Change> {
        self.all.iter().filter(|outbox| outbox.of == *of).flat_map(|outbox| outbox.changes.clone()).collect()
    }

    /// The engine has this new take as the chosen one and dropped its edit of the part, unless a change from before the
    /// take came after it: then the engine is to choose the take again, and this is true.
    pub fn made(&mut self, of: &Named, part: usize, take: u32) -> bool {
        let late = self.stored_late.extract_if(.., |(late, late_part)| late == of && *late_part == part).count() > 0;
        let again = late || self.changes(of).iter().any(|change| change.part == part && !change.act.is_silent());
        if again {
            self.put(of, Change { part, act: Act::Choose(take) });
        }
        again
    }

    pub fn forget(&mut self, is_it: impl Fn(&Named) -> bool) {
        self.all.retain(|outbox| !is_it(&outbox.of));
    }

    /// Sends what no other change of the same result is before, but nothing of the results `held`; `ask` gives the id of
    /// the request.
    pub fn send(&mut self, now: f64, held: &[Named], mut ask: impl FnMut(Request) -> Option<u64>) {
        let is_due = |outbox: &Outbox| {
            outbox.req.is_none() && outbox.again_at.is_none_or(|at| now + 1e-3 >= at) && !held.contains(&outbox.of)
        };
        if self.all.iter().any(is_due) {
            self.read_now();
        }
        for outbox in self.all.iter_mut().filter(|outbox| is_due(outbox)) {
            let Some(change) = outbox.changes.front() else { continue };
            outbox.again_at = None;
            outbox.req = ask(change.request(&outbox.of));
        }
    }

    /// What the engine could not store of this result does not rest any longer.
    pub fn send_again(&mut self, of: &Named) {
        self.all.iter_mut().filter(|outbox| outbox.of == *of).for_each(|outbox| outbox.again_at = None);
    }

    /// The engine could not store the first change of this result.
    pub fn rests(&self, of: &Named) -> bool {
        self.all.iter().any(|outbox| outbox.of == *of && outbox.again_at.is_some())
    }

    pub fn due(&self) -> Option<f64> {
        self.all.iter().filter_map(|outbox| outbox.again_at).chain(self.kept.again_at).reduce(f64::min)
    }

    /// Nothing waits, but for what the engine could not store.
    pub fn is_free(&self) -> bool {
        self.all.iter().all(|outbox| outbox.again_at.is_some())
    }

    /// Changes of this result are on their way, but for those that the engine could not store.
    pub fn sends(&self, of: &Named) -> bool {
        self.all.iter().any(|outbox| outbox.of == *of && outbox.again_at.is_none())
    }

    /// Those with changes that the engine has not answered.
    pub fn results(&self) -> impl Iterator<Item = &Named> {
        self.all.iter().map(|outbox| &outbox.of)
    }

    pub fn paths(&mut self) -> impl Iterator<Item = &mut PathBuf> {
        let late = self.stored_late.iter_mut().map(|(of, _)| of);
        self.all.iter_mut().map(|outbox| &mut outbox.of).chain(late).map(|of| &mut of.path)
    }

    pub fn asked(&self, id: u64) -> bool {
        self.all.iter().any(|outbox| outbox.req == Some(id))
    }

    /// The result and the change that this request is about.
    pub fn request(&self, id: u64) -> Option<(&Named, &Change)> {
        let outbox = self.all.iter().find(|outbox| outbox.req == Some(id))?;
        Some((&outbox.of, outbox.changes.front()?))
    }

    /// `late`: a task began to make the part. That a change waits is told once, until one is stored again.
    pub fn on_answer(
        &mut self,
        id: u64,
        result: &Result<Value, EngineError>,
        late: bool,
        now: f64,
    ) -> Option<Unstored> {
        let at = self.all.iter().position(|outbox| outbox.req == Some(id))?;
        let outbox = &mut self.all[at];
        outbox.req = None;
        match result {
            Err(e) if ["result_gone", "result_changed", "no_record"].iter().any(|reason| e.reason_is(reason)) => {
                let of = outbox.of.clone();
                self.forget(|other| *other == of);
                return Some(Unstored::Lost);
            }
            Err(e) if e.code != "bad_request" || e.reason.is_some() => {
                outbox.again_at = Some(now + ASK_AGAIN_S);
                if outbox.changes.iter().all(|change| change.act.is_silent()) {
                    return None;
                }
                return (!std::mem::replace(&mut self.said_why, true)).then_some(Unstored::Waits);
            }
            Err(_) => {}
            Ok(_) => self.said_why = false,
        }
        let counts = |change: &Change| late && result.is_ok() && !change.act.is_silent();
        if let Some(Change { part, .. }) = outbox.changes.pop_front().filter(counts) {
            self.stored_late.push((outbox.of.clone(), part));
        }
        self.all.retain(|outbox| !outbox.changes.is_empty());
        None
    }

    /// The engine is gone, and the next one gets again what had no answer.
    pub fn on_exit(&mut self) {
        for outbox in &mut self.all {
            (outbox.req, outbox.again_at) = (None, None);
        }
    }
}
