//! The changes that the engine has not answered, in a file for the next start of the app.

use super::{ASK_AGAIN_S, Change, Named, Outboxes};
use crate::engine::path::FullPath;
use crate::engine::protocol::Request;
use crate::ui::queue::store;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::io::{self, ErrorKind};

const FILE: &str = "parts-unsent.json";
const UNREADABLE: &str = "parts-unsent.unreadable.json";
const VERSION: u32 = 1;
/// The longest line that the engine reads (`read_lines` in `aio.py`): a longer one ends it.
const LINE: usize = 64 << 20;

#[derive(Default)]
pub struct Kept {
    /// The file that was read, and is written now.
    place: Option<FullPath>,
    has: Has,
    /// When it is read or written again, after that failed.
    pub again_at: Option<f64>,
}

/// What is in the file.
#[derive(Default, PartialEq)]
enum Has {
    #[default]
    Nothing,
    Changes(Vec<u8>),
    /// It is of another version, or damaged.
    Foreign,
    /// It is there, but could not be read yet.
    Unread,
    /// It could not be read before the app did something with parts.
    GivenUp,
}

#[derive(Serialize, Deserialize)]
struct File<R> {
    version: u32,
    results: Vec<R>,
}

#[derive(Serialize, Deserialize)]
struct Unsent<C> {
    #[serde(flatten)]
    of: Named,
    /// In the order of the user's actions.
    changes: Vec<C>,
}

/// Without the changes that are damaged. None when the whole file is, or is of another version.
fn read(text: &[u8]) -> Option<Vec<(Named, Vec<Change>)>> {
    let file = serde_json::from_slice::<File<Value>>(text).ok().filter(|file| file.version == VERSION)?;
    let results = file.results.into_iter();
    let results = results.filter_map(|result| serde_json::from_value::<Unsent<Value>>(result).ok());
    let changes = |all: Vec<Value>| all.into_iter().filter_map(|change| serde_json::from_value(change).ok()).collect();
    Some(results.map(|Unsent { of, changes: all }| (of, changes(all))).collect())
}

fn is_line((method, params): Request) -> bool {
    json!({ "id": u64::MAX.to_string(), "method": method, "params": params }).to_string().len() <= LINE
}

fn is_there(done: io::Result<()>) -> io::Result<()> {
    done.or_else(|e| if e.kind() == ErrorKind::NotFound { Ok(()) } else { Err(e) })
}

impl Outboxes {
    /// Reads the file of the data folder that is in use now, unless that was done.
    pub fn follow(&mut self, now: f64, data_dir: &FullPath, in_use: impl FnOnce() -> Option<FullPath>) {
        let place = &self.kept.place;
        if place.as_ref().and_then(FullPath::parent).as_ref() == Some(data_dir) {
            return;
        }
        let Some(folder) = in_use().filter(|folder| place.as_ref() != Some(&folder.join(FILE))) else { return };
        self.kept = Kept { place: Some(folder.join(FILE)), has: Has::Unread, again_at: None };
        self.read_again(now);
    }

    fn waits(&self, now: f64) -> bool {
        self.kept.again_at.is_some_and(|at| now + 1e-3 < at)
    }

    /// Once a frame. Reads the file if that failed until now.
    pub fn read_again(&mut self, now: f64) {
        if !self.waits(now) && !self.read() {
            self.kept.again_at = Some(now + ASK_AGAIN_S);
        }
    }

    /// The data folder `from`, with the file in it, is `to` now.
    pub fn moved(&mut self, from: &FullPath, to: &FullPath) {
        self.kept.place.iter_mut().filter(|place| **place == from.join(FILE)).for_each(|place| *place = to.join(FILE));
    }

    /// Puts what is in the file before what the user did since. False while it cannot be read.
    pub fn read(&mut self) -> bool {
        let place = self.kept.place.as_ref().filter(|_| self.kept.has == Has::Unread);
        let Some((place, folder)) = place.and_then(|place| Some((place, place.parent()?))) else { return true };
        let (has, kept) = match place.read() {
            Ok(text) => read(&text).map_or((Has::Foreign, Vec::new()), |kept| (Has::Changes(text), kept)),
            Err(e) if e.kind() == ErrorKind::NotFound => (Has::Nothing, Vec::new()),
            Err(e) => {
                eprintln!("mimvox: the changes of parts from the last run could not be read: {e}");
                return false;
            }
        };
        (self.kept.has, self.kept.again_at) = (has, None);
        let before = kept.into_iter().map(|(Named { path, sha256 }, mut changes)| {
            let of = Named { path: store::from_file(&path, &folder).unwrap_or(path), sha256 };
            changes.retain(|change| is_line(change.request(&of)));
            (of, changes)
        });
        let since = std::mem::take(&mut self.all).into_iter().map(|outbox| (outbox.of, outbox.changes.into()));
        for (of, changes) in before.chain(since) {
            changes.into_iter().for_each(|change| self.put(&of, change));
        }
        true
    }

    /// A newer change is about to be sent or written, or a task begins: what is in the file is read now, or never.
    pub fn read_now(&mut self) {
        self.read();
        self.give_up();
    }

    /// What is in the file would come too late from now on.
    pub fn give_up(&mut self) {
        if self.kept.has == Has::Unread {
            (self.kept.has, self.kept.again_at) = (Has::GivenUp, None);
        }
    }

    /// Once a frame. Brings the file up to the changes that have no answer, so that it never has one that the engine
    /// answered. Without a file one is only made when it `is_needed`.
    pub fn keep(&mut self, now: f64, is_needed: bool) {
        if self.waits(now) || self.kept.has == Has::Unread {
            return;
        }
        let is_there = matches!(self.kept.has, Has::Changes(_) | Has::GivenUp);
        let failed = (is_needed || is_there) && self.write().is_err();
        self.kept.again_at = failed.then_some(now + ASK_AGAIN_S);
    }

    /// The app or its engine is about to end.
    pub fn keep_last(&mut self) {
        if !self.all.is_empty() {
            self.read_now();
        }
        _ = self.write();
    }

    fn write(&mut self) -> io::Result<()> {
        let Some(place) = &self.kept.place else { return Ok(()) };
        let text = self.text();
        match (&text, &self.kept.has) {
            (None, Has::Nothing | Has::Foreign | Has::Unread) => return Ok(()),
            (Some(text), Has::Changes(has)) if text == has => return Ok(()),
            _ => {}
        }
        let aside = || is_there(place.rename(&place.with_file_name(UNREADABLE)?));
        let ready = if self.kept.has == Has::Foreign { aside() } else { Ok(()) };
        let written = ready.and_then(|()| match &text {
            Some(text) => place.write_whole(text),
            None => is_there(place.remove_file()),
        });
        match &written {
            Ok(()) => self.kept.has = text.map_or(Has::Nothing, Has::Changes),
            Err(e) => eprintln!("mimvox: the changes of parts could not be saved: {e}"),
        }
        written
    }

    fn text(&self) -> Option<Vec<u8>> {
        if self.all.is_empty() {
            return None;
        }
        let folder = self.kept.place.as_ref()?.parent()?;
        let results = self.all.iter().map(|outbox| {
            let Named { path, sha256 } = outbox.of.clone();
            let path = store::for_file(&path, &folder).unwrap_or(path);
            Unsent { of: Named { path, sha256 }, changes: outbox.changes.iter().cloned().collect() }
        });
        serde_json::to_vec(&File { version: VERSION, results: results.collect() }).ok()
    }
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::EngineError;
    use crate::state::AppState;
    use crate::ui::parts::tests::{answer, click, ready, with_parts};
    use crate::ui::parts::turn::tests::task_of;
    use crate::ui::parts::{self, Act, Change, Named};
    use crate::ui::queue::listen::tests::app;
    use crate::ui::queue::store::{self, Folder};
    use crate::ui::{CPU_HEAVY, queue, shell, train};
    use serde_json::{Value, json};

    /// The app starts with this data folder, and its engine is ready.
    fn start(folder: &Folder) -> AppState {
        let mut s = app();
        follow(&mut s, folder);
        s
    }

    fn follow(s: &mut AppState, folder: &Folder) {
        s.parts.outbox.follow(s.shell.now, &folder.dir(), || Some(folder.dir()));
    }

    /// The result `a.wav` in this data folder.
    fn result(folder: &Folder) -> Named {
        Named { path: folder.dir().join("outputs/a.wav").plain().unwrap(), sha256: "a1".into() }
    }

    fn edit(text: &str) -> Act {
        Act::Edit(Some(serde_json::from_value(json!({ "text": text })).unwrap()))
    }

    fn change(s: &mut AppState, of: &Named, part: usize, act: Act) {
        s.parts.change(of, Change { part, act });
    }

    fn written(folder: &Folder) -> Option<String> {
        folder.dir().join(super::FILE).read_to_string().ok()
    }

    fn engine_ends(s: &mut AppState) {
        shell::engine_says(s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
    }

    fn quit(mut s: AppState) {
        let _one = store::SAVES.lock().unwrap_or_else(|e| e.into_inner());
        s.train.quit_requested = true;
        if !train::take_quit(&mut s, &mut rune::Tx::default()) {
            s.shell.now += 2.0;
            assert!(train::take_quit(&mut s, &mut rune::Tx::default()));
        }
    }

    /// What the engine gets, one after the other, when it answers each with this. A deletion is the number of its take.
    fn sent(s: &mut AppState, answer: impl Fn() -> Result<Value, EngineError>) -> Vec<Value> {
        let mut all = Vec::new();
        loop {
            let before = s.shell.asked.as_ref().unwrap().len();
            parts::settle(s);
            let asked = s.shell.asked.as_ref().unwrap();
            let Some((_, params)) = asked.get(before) else { return all };
            let what = |name: &&str| params.get(*name).is_some();
            let what = ["edit", "chosen", "take", "played"].into_iter().find(what).expect("a change");
            all.push(json!([params["part"], what, params[what]]));
            let id = asked.len() as u64;
            shell::engine_says(s, &EngineMsg::Response { id, result: answer() });
        }
    }

    fn stored(s: &mut AppState) -> Vec<Value> {
        sent(s, || Ok(json!({})))
    }

    #[test]
    fn a_change_that_was_made_without_an_engine_goes_to_the_one_of_the_next_start() {
        let folder = Folder::new("unsent-crash");
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &result(&folder), 2, edit("Dos."));
        parts::settle(&mut s);
        assert_eq!(stored(&mut start(&folder)), [json!([2, "edit", { "text": "Dos." }])]);
    }

    /// `{"text": …}` of the user, `null` after the user took it back, and numbers of takes.
    const FILE: &str = concat!(
        r#"{"version":1,"results":[{"path":"outputs/a.wav","sha256":"a1","changes":["#,
        r#"{"part":2,"edit":{"text":"Go 5 km.","pieces":[{"text":"Go "},{"text":"five","was":"5"},{"text":" km."}]}},"#,
        r#"{"part":3,"choose":2},{"part":2,"delete":3},{"part":3,"played":2},{"part":1,"edit":null}]}]}"#
    );

    #[test]
    fn the_file_has_every_kind_of_change_in_the_order_of_the_user() {
        let folder = Folder::new("unsent-form");
        let mut s = start(&folder);
        engine_ends(&mut s);
        let words = json!([{ "text": "Go " }, { "text": "five", "was": "5" }, { "text": " km." }]);
        let said = json!({ "text": "Go 5 km.", "pieces": words });
        let read = Act::Edit(Some(serde_json::from_value(said.clone()).unwrap()));
        let acts = [(2, read), (3, Act::Choose(2)), (2, Act::Delete(3)), (3, Act::Played(2)), (1, Act::Edit(None))];
        for (part, act) in acts {
            change(&mut s, &result(&folder), part, act);
        }
        parts::settle(&mut s);
        assert_eq!(written(&folder).as_deref(), Some(FILE));
        let all = [json!([2, "edit", said]), json!([3, "chosen", 2]), json!([2, "take", 3]), json!([3, "played", 2])];
        assert_eq!(stored(&mut start(&folder)), all.into_iter().chain([json!([1, "edit", null])]).collect::<Vec<_>>());
    }

    #[test]
    fn a_change_that_the_engine_can_have_stored_before_the_app_ended_is_sent_once_more() {
        let folder = Folder::new("unsent-twice");
        let mut s = start(&folder);
        change(&mut s, &result(&folder), 2, Act::Delete(3));
        parts::settle(&mut s);
        quit(s);
        let mut s = start(&folder);
        assert_eq!(stored(&mut s), [json!([2, "take", 3])]);
        assert_eq!(written(&folder), None, "the engine has them all");
    }

    /// The file is read by the start, however many frames follow.
    fn frame(s: &mut AppState, folder: &Folder) {
        follow(s, folder);
        parts::settle(s);
    }

    #[test]
    fn changes_go_to_the_first_engine_that_runs_however_often_the_app_was_closed_before() {
        let folder = Folder::new("unsent-closed-twice");
        for take in [2, 3] {
            let mut s = start(&folder);
            engine_ends(&mut s);
            frame(&mut s, &folder);
            change(&mut s, &result(&folder), take, Act::Choose(2));
            frame(&mut s, &folder);
            quit(s);
        }
        assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 2]), json!([3, "chosen", 2])]);
    }

    #[test]
    fn a_write_that_was_cut_off_leaves_the_changes_from_before_it() {
        let folder = Folder::new("unsent-cut-off");
        let mut s = start(&folder);
        change(&mut s, &result(&folder), 2, Act::Choose(2));
        quit(s);
        folder.dir().join("parts-unsent.json.part").write(&FILE[..90]).unwrap();
        assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 2])]);
    }

    #[test]
    fn the_file_from_before_stays_whole_while_the_next_one_is_written() {
        let folder = Folder::new("unsent-whole");
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &result(&folder), 2, Act::Choose(2));
        parts::settle(&mut s);
        let [file, same] = [super::FILE, "same.json"].map(|name| folder.dir().join(name));
        std::fs::hard_link(file.plain().unwrap(), same.plain().unwrap()).unwrap();
        let before = written(&folder);
        change(&mut s, &result(&folder), 3, Act::Choose(2));
        parts::settle(&mut s);
        assert_ne!(written(&folder), before);
        assert_eq!(same.read_to_string().ok(), before);
    }

    #[test]
    fn a_file_that_is_no_list_of_changes_is_left_alone_until_there_are_some_and_kept_aside_then() {
        let newer = FILE.replace(r#""version":1"#, r#""version":2"#);
        assert_ne!(newer, FILE);
        for text in ["", "{", "[]", r#"{"version":1}"#, &newer, &FILE[..90]] {
            let folder = Folder::new("unsent-damaged");
            folder.dir().join(super::FILE).write(text).unwrap();
            let mut s = start(&folder);
            let aside = || folder.dir().join("parts-unsent.unreadable.json").read_to_string().ok();
            assert_eq!((stored(&mut s), written(&folder).as_deref(), aside()), (vec![], Some(text), None));
            change(&mut s, &result(&folder), 2, Act::Choose(2));
            quit(s);
            assert_eq!(aside().as_deref(), Some(text));
            assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 2])], "{text}");
            assert_eq!(aside().as_deref(), Some(text));
        }
    }

    /// The file cannot be read, nor written or removed: a folder is in its place. What `ends` it puts the file there.
    fn blocked(folder: &Folder) {
        folder.dir().join(super::FILE).create_dir_all().unwrap();
    }

    fn ends(folder: &Folder) {
        let there = folder.dir().join(super::FILE);
        there.remove_dir_all().unwrap();
        there.write(TWO).unwrap();
    }

    const TWO: &str = concat!(
        r#"{"version":1,"results":[{"path":"outputs/a.wav","sha256":"a1","changes":["#,
        r#"{"part":2,"choose":2},{"part":3,"choose":2}]}]}"#
    );

    #[test]
    fn a_file_that_could_not_be_read_is_read_ten_seconds_later() {
        let folder = Folder::new("unsent-unread");
        blocked(&folder);
        let mut s = start(&folder);
        let due = s.shell.now + 10.0;
        assert_eq!(parts::settle(&mut s).1, Some(due));
        ends(&folder);
        assert_eq!(stored(&mut s), Vec::<Value>::new());
        s.shell.now = due;
        assert_eq!(stored(&mut s), [json!([2, "chosen", 2]), json!([3, "chosen", 2])]);
        assert_eq!(written(&folder), None);
    }

    #[test]
    fn a_file_that_can_be_read_by_then_goes_before_the_first_change() {
        for engine in [true, false] {
            let folder = Folder::new("unsent-unread-first");
            blocked(&folder);
            let mut s = start(&folder);
            if !engine {
                engine_ends(&mut s);
            }
            parts::settle(&mut s);
            ends(&folder);
            change(&mut s, &result(&folder), 2, Act::Choose(4));
            if !engine {
                quit(s);
                s = start(&folder);
            }
            assert_eq!(stored(&mut s), [json!([3, "chosen", 2]), json!([2, "chosen", 4])], "an engine: {engine}");
            assert_eq!(written(&folder), None);
        }
    }

    #[test]
    fn a_file_that_cannot_be_read_when_the_first_change_is_sent_goes_as_soon_as_it_can() {
        for quits in [true, false] {
            let folder = Folder::new("unsent-given-up");
            blocked(&folder);
            let mut s = start(&folder);
            change(&mut s, &result(&folder), 2, Act::Choose(4));
            assert_eq!(stored(&mut s), [json!([2, "chosen", 4])]);
            ends(&folder);
            if quits {
                quit(s);
            } else {
                s.shell.now += 10.0;
                assert_eq!((stored(&mut s), parts::settle(&mut s).1), (vec![], None));
            }
            assert_eq!(written(&folder), None, "the app quits: {quits}");
        }
    }

    /// The file cannot be read until the app has done `this`, and nothing of it is sent then.
    fn is_given_up_by(folder: &Folder, mut s: AppState, this: impl FnOnce(&mut AppState)) {
        this(&mut s);
        ends(folder);
        s.shell.now += 10.0;
        assert_eq!((stored(&mut s), written(folder)), (vec![], None));
    }

    #[test]
    fn a_file_that_cannot_be_read_when_the_parts_of_a_result_are_asked_for_is_given_up() {
        let folder = Folder::new("unsent-given-up-open");
        blocked(&folder);
        is_given_up_by(&folder, start(&folder), |s| parts::ask(s, result(&folder), None));
    }

    #[test]
    fn a_file_that_cannot_be_read_when_a_task_begins_is_given_up() {
        for starts in [0, queue::MAX_STARTS] {
            let folder = Folder::new("unsent-given-up-task");
            blocked(&folder);
            is_given_up_by(&folder, start(&folder), |s| {
                add_task(s, &folder);
                s.queue.items[0].starts = starts;
                queue::pump(s);
            });
        }
    }

    #[test]
    fn a_file_that_cannot_be_read_is_not_given_up_for_parts_that_no_engine_is_asked_for() {
        let folder = Folder::new("unsent-no-engine-open");
        blocked(&folder);
        let mut s = start(&folder);
        let asked = s.shell.asked.take();
        parts::ask(&mut s, result(&folder), None);
        s.shell.asked = asked;
        ends(&folder);
        s.shell.now += 10.0;
        assert_eq!(stored(&mut s).len(), 2);
    }

    #[test]
    fn an_answered_change_that_could_not_leave_the_file_is_not_sent_again_after_the_data_folder_moved() {
        let [old, new] = ["unsent-stuck-from", "unsent-stuck-to"].map(Folder::new);
        blocked(&old);
        let mut s = start(&old);
        change(&mut s, &result(&old), 2, Act::Choose(4));
        assert_eq!(stored(&mut s), [json!([2, "chosen", 4])]);
        new.dir().join(super::FILE).write(TWO).unwrap();
        parts::moved(&mut s, &old.dir(), &new.dir());
        follow(&mut s, &new);
        s.shell.now += 10.0;
        assert_eq!((stored(&mut s), written(&new)), (vec![], None));
    }

    /// A link to itself cannot be read either, but it can be replaced.
    #[cfg(unix)]
    #[test]
    fn what_the_user_did_without_an_engine_replaces_a_file_that_cannot_be_read_only_as_the_app_quits() {
        let folder = Folder::new("unsent-unread-quit");
        let file = folder.dir().join(super::FILE);
        file.symlink_to(&file).unwrap();
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &result(&folder), 2, Act::Choose(4));
        parts::settle(&mut s);
        assert!(file.read_link().is_ok());
        quit(s);
        assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 4])]);
    }

    #[cfg(unix)]
    #[test]
    fn a_file_that_cannot_be_read_stays_when_the_app_quits_with_nothing_to_write() {
        let folder = Folder::new("unsent-unread-left");
        let file = folder.dir().join(super::FILE);
        file.symlink_to(&file).unwrap();
        quit(start(&folder));
        assert!(file.read_link().is_ok());
    }

    #[test]
    fn a_damaged_change_does_not_take_the_others_with_it() {
        let folder = Folder::new("unsent-damaged-one");
        let changes =
            r#"[{"part":1,"edit":7},{"part":-1,"choose":2},{"part":1},{"part":1,"sing":2},4,{"part":2,"choose":2}]"#;
        let of = r#""path":"outputs/a.wav","sha256":"a1""#;
        let results = format!(r#"[7,{{{of}}},{{"path":5,"sha256":"a1","changes":[]}},{{{of},"changes":{changes}}}]"#);
        let text = format!(r#"{{"version":1,"results":{results}}}"#);
        folder.dir().join(super::FILE).write(text).unwrap();
        assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 2])]);
    }

    /// It would end every engine that gets it.
    #[test]
    fn a_change_that_is_longer_than_a_line_of_the_engine_is_not_taken_from_the_file() {
        let folder = Folder::new("unsent-long");
        let long = "a".repeat(super::LINE);
        let changes = format!(r#"[{{"part":1,"edit":{{"text":"{long}"}}}},{{"part":2,"choose":2}}]"#);
        let text =
            format!(r#"{{"version":1,"results":[{{"path":"outputs/a.wav","sha256":"a1","changes":{changes}}}]}}"#);
        folder.dir().join(super::FILE).write(text).unwrap();
        let sent = stored(&mut start(&folder));
        assert!(sent == [json!([2, "chosen", 2])], "{} changes were sent", sent.len());
        assert_eq!(written(&folder), None);
    }

    #[test]
    fn what_the_user_did_before_the_file_was_read_goes_after_what_is_in_it() {
        let folder = Folder::new("unsent-later");
        folder.dir().join(super::FILE).write(FILE).unwrap();
        let mut s = app();
        for (part, act) in [(3, Act::Choose(4)), (2, edit("Dos."))] {
            change(&mut s, &result(&folder), part, act);
        }
        follow(&mut s, &folder);
        let last = [json!([3, "chosen", 4]), json!([2, "edit", { "text": "Dos." }])];
        let first = [json!([2, "take", 3]), json!([3, "played", 2]), json!([1, "edit", null])];
        assert_eq!(stored(&mut s), [&first[..], &last].concat());
    }

    #[test]
    fn a_file_that_could_not_be_written_is_written_ten_seconds_later() {
        let folder = Folder::new("unsent-full");
        // A folder in the place of the file fails the write, as a full disk does.
        let there = folder.dir().join(super::FILE);
        there.create_dir_all().unwrap();
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &result(&folder), 2, Act::Choose(2));
        let due = s.shell.now + 10.0;
        assert_eq!(parts::settle(&mut s).1, Some(due));
        there.remove_dir_all().unwrap();
        s.shell.now += 9.0;
        assert_eq!((parts::settle(&mut s).1, written(&folder)), (Some(due), None));
        s.shell.now += 1.0;
        assert_eq!((parts::settle(&mut s).1, written(&folder).is_some()), (None, true));
    }

    #[test]
    fn the_app_tries_once_more_to_write_the_file_as_it_quits() {
        let folder = Folder::new("unsent-full-quit");
        let there = folder.dir().join(super::FILE);
        there.create_dir_all().unwrap();
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &result(&folder), 2, Act::Choose(2));
        parts::settle(&mut s);
        there.remove_dir_all().unwrap();
        quit(s);
        assert!(written(&folder).is_some());
    }

    #[test]
    fn a_file_that_someone_deleted_is_not_missed() {
        let folder = Folder::new("unsent-deleted");
        folder.dir().join(super::FILE).write(FILE).unwrap();
        let mut s = start(&folder);
        folder.dir().join(super::FILE).remove_file().unwrap();
        parts::deleted(&mut s, &result(&folder).path, Some("a1"));
        assert_eq!(parts::settle(&mut s).1, None);
    }

    /// The paths of the results that these changes are for.
    fn paths(s: &AppState) -> Vec<&Value> {
        s.shell.asked.iter().flatten().map(|(_, params)| &params["path"]).collect()
    }

    #[test]
    fn the_file_goes_with_the_data_folder() {
        let [old, new] = ["unsent-from", "unsent-to"].map(Folder::new);
        let mut s = start(&old);
        engine_ends(&mut s);
        change(&mut s, &result(&old), 2, Act::Choose(2));
        frame(&mut s, &old);
        old.dir().join(super::FILE).rename(&new.dir().join(super::FILE)).unwrap();
        parts::moved(&mut s, &old.dir(), &new.dir());
        frame(&mut s, &new);
        change(&mut s, &result(&new), 3, Act::Choose(2));
        frame(&mut s, &new);
        assert_eq!(written(&old), None);
        let mut s = start(&new);
        assert_eq!(stored(&mut s), [json!([2, "chosen", 2]), json!([3, "chosen", 2])]);
        assert_eq!(paths(&s), [&json!(result(&new).path); 2]);
    }

    /// Windows has no such name.
    #[cfg(not(windows))]
    #[test]
    fn a_backslash_in_the_name_of_a_result_stays_one() {
        let folder = Folder::new("unsent-backslash");
        let of = Named { path: folder.dir().plain().unwrap().join(r"outputs/a\b.wav"), sha256: "a1".into() };
        let mut s = start(&folder);
        engine_ends(&mut s);
        change(&mut s, &of, 2, Act::Choose(2));
        parts::settle(&mut s);
        let mut s = start(&folder);
        assert_eq!(stored(&mut s), [json!([2, "chosen", 2])]);
        assert_eq!(paths(&s), [&json!(of.path)]);
    }

    /// A task of the result in this data folder waits.
    fn add_task(s: &mut AppState, folder: &Folder) {
        let (of, parts) = (result(folder), json!([{ "id": "a", "part": 2, "text": "Dos." }]));
        s.queue.add_job(task_of(of.path.to_str().unwrap(), &of.sha256, parts), 1.0);
    }

    #[test]
    fn a_task_of_the_result_waits_until_the_engine_has_the_changes_of_the_last_run() {
        let folder = Folder::new("unsent-task");
        folder.dir().join(super::FILE).write(FILE).unwrap();
        let mut s = start(&folder);
        add_task(&mut s, &folder);
        assert!(!queue::pump(&mut s));
        assert_eq!((stored(&mut s).len(), queue::pump(&mut s)), (5, true));
    }

    #[test]
    fn a_task_of_the_result_waits_for_the_changes_of_a_file_that_can_be_read_by_then() {
        let folder = Folder::new("unsent-unread-task");
        blocked(&folder);
        let mut s = start(&folder);
        add_task(&mut s, &folder);
        ends(&folder);
        assert!(!queue::pump(&mut s));
        assert_eq!((stored(&mut s).len(), queue::pump(&mut s)), (2, true));
    }

    #[test]
    fn a_result_opens_with_the_changes_of_the_last_run() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("unsent-open");
        let text = FILE.replace("outputs/a.wav", "/o/a.wav");
        folder.dir().join(super::FILE).write(text).unwrap();
        let mut rt = ready();
        follow(&mut rt.state, &folder);
        click(&mut rt, "parts1");
        let open = rt.state.shell.asked.as_ref().unwrap().iter().position(|(method, _)| method == "parts.open");
        answer(&mut rt, open.unwrap() as u64 + 1, with_parts(3));
        assert_eq!(rt.state.parts.to_say(2).unwrap().text, "Go 5 km.");
    }

    #[test]
    fn a_result_opens_with_the_changes_of_a_file_that_can_be_read_by_then() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("unsent-unread-open");
        blocked(&folder);
        let mut rt = ready();
        follow(&mut rt.state, &folder);
        ends(&folder);
        folder.dir().join(super::FILE).write(FILE.replace("outputs/a.wav", "/o/a.wav")).unwrap();
        click(&mut rt, "parts1");
        let open = rt.state.shell.asked.as_ref().unwrap().iter().position(|(method, _)| method == "parts.open");
        answer(&mut rt, open.unwrap() as u64 + 1, with_parts(3));
        assert_eq!(rt.state.parts.to_say(2).unwrap().text, "Go 5 km.");
    }

    #[test]
    fn nothing_is_written_while_an_engine_runs() {
        let folder = Folder::new("unsent-ready");
        let mut s = start(&folder);
        change(&mut s, &result(&folder), 2, edit("Dos."));
        parts::settle(&mut s);
        assert_eq!(written(&folder), None);
    }

    #[test]
    fn a_file_that_is_there_never_has_a_change_that_the_engine_answered() {
        let folder = Folder::new("unsent-left");
        let mut s = start(&folder);
        for part in [1, 2] {
            change(&mut s, &result(&folder), part, Act::Choose(2));
        }
        quit(s);
        let mut s = start(&folder);
        parts::settle(&mut s);
        shell::engine_says(&mut s, &EngineMsg::Response { id: 1, result: Ok(json!({})) });
        change(&mut s, &result(&folder), 3, Act::Choose(2));
        parts::settle(&mut s);
        assert_eq!(stored(&mut start(&folder)), [json!([2, "chosen", 2]), json!([3, "chosen", 2])]);
    }

    #[test]
    fn the_changes_of_a_result_that_is_gone_or_has_no_record_are_not_kept() {
        for reason in ["result_gone", "result_changed", "no_record"] {
            let folder = Folder::new("unsent-gone");
            let mut s = start(&folder);
            engine_ends(&mut s);
            for act in [edit("Dos."), Act::Delete(3)] {
                change(&mut s, &result(&folder), 2, act);
            }
            parts::settle(&mut s);
            let mut s = start(&folder);
            let refused = EngineError { reason: Some(reason.into()), ..EngineError::new("not_found", "Why.") };
            assert_eq!(sent(&mut s, || Err(refused.clone())), [json!([2, "edit", { "text": "Dos." }])]);
            assert_eq!(written(&folder), None, "{reason}");
        }
    }

    #[test]
    fn what_was_typed_goes_to_the_next_engine_after_the_app_quit_without_an_answer() {
        let folder = Folder::new("unsent-quit");
        let mut s = app();
        parts::typed_in(&mut s, &folder.dir());
        follow(&mut s, &folder);
        quit(s);
        assert_eq!(stored(&mut start(&folder)), [json!([1, "edit", { "text": "Edited." }])]);
    }
}
