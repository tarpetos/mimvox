use super::{Item, Kind, Status};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol;
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::components::Tone;
use crate::ui::{book, editor, errors, history, parts, playbar, refclip, shell, speak};
use serde_json::Value;
use std::cell::Cell;
use std::path::{Path, PathBuf};

/// An `outputs.play` request waiting for its answer.
pub struct PlayReq {
    id: u64,
    item: u64,
    /// The user chose the item; otherwise the playlist did.
    picked: bool,
}

#[derive(Debug, PartialEq)]
pub enum Next {
    File(u64),
    Live(u64),
    /// The next item has no sound to play yet.
    Wait,
    Nothing,
}

#[cfg(test)]
pub fn next_after(items: &[Item], cursor: Option<u64>, live_ready: bool) -> Next {
    next_past(items, cursor, live_ready, |_| false)
}

fn next_past(items: &[Item], cursor: Option<u64>, live_ready: bool, skips: impl Fn(&Item) -> bool) -> Next {
    let from = cursor.and_then(|id| items.iter().position(|i| i.id == id)).map_or(0, |at| at + 1);
    let passed = |i: &Item| {
        matches!(i.status, Status::Failed | Status::Stopped) || !i.has_sound() || i.made_elsewhere() || skips(i)
    };
    let next = items[from..].iter().find(|i| !passed(i));
    match next.map(|i| (i.status, i.id)) {
        None => Next::Nothing,
        Some((Status::Done, id)) => Next::File(id),
        Some((Status::Running, id)) if live_ready => Next::Live(id),
        Some(_) => Next::Wait,
    }
}

pub(super) fn next(s: &AppState, live_ready: bool) -> Next {
    let is_past_held = Cell::new(false);
    next_past(&s.queue.items, s.queue.cursor, live_ready, |i| {
        if super::is_held(s, i) {
            is_past_held.set(true);
            return true;
        }
        // A result of an earlier run plays only after the text before it.
        is_past_held.get() && s.queue.ended_before.contains(&i.id)
    })
}

/// The queue chooses what plays next.
pub fn follows(s: &AppState) -> bool {
    s.settings.autoplay && s.playbar.listening
}

/// A recording is being made, or the sound of a chapter, of a result, of its parts or of Studio's mix that the user
/// pressed is on its way.
pub(in crate::ui) fn held(s: &AppState) -> bool {
    s.record.recording()
        || refclip::recording(s)
        || book::fetching_chapter(s)
        || history::fetching_play(s)
        || parts::fetching_play(s)
        || editor::fetching_mix(s)
}

pub fn advance(s: &mut AppState) {
    while follows(s) && playbar::free(s) && s.queue.play_req.is_none() && !held(s) {
        let ready = speak::live_parts(s).is_some_and(|(.., ready)| ready);
        match next(s, ready) {
            Next::File(id) if !play_file(s, id, false) => s.queue.cursor = Some(id),
            Next::Live(_) => return play_live(s),
            _ => return,
        }
    }
}

pub fn on_autoplay(s: &mut AppState) {
    if s.settings.autoplay {
        s.playbar.listening = true;
        advance(s);
    } else {
        s.queue.play_req = None;
    }
}

pub fn pick(s: &mut AppState, id: u64) {
    let edited = s.queue.get(id).and_then(|i| i.path.as_deref()).is_some_and(|file| playbar::outdated(s, file));
    if in_player(s, id) && !edited {
        playbar::toggle_pause(s);
        return;
    }
    let Some(at) = s.queue.items.iter().position(|i| i.id == id && i.has_sound()) else { return };
    let status = s.queue.items[at].status;
    if status != Status::Done && !has_live_sound(s, id) {
        return;
    }
    s.playbar.listening = true;
    s.queue.cursor = at.checked_sub(1).map(|before| s.queue.items[before].id);
    if status == Status::Done {
        if !play_file(s, id, true) {
            drop_deleted(s, id);
            advance(s);
        }
    } else {
        play_live(s);
    }
}

/// The item is being made and has sound to play.
pub(super) fn has_live_sound(s: &AppState, id: u64) -> bool {
    speak::live_parts(s).is_some_and(|(of, parts, ..)| of == id && !parts.is_empty())
}

/// A result card started `play`, the sound of the result `file`: the same as picking its item, if the queue has it.
pub(in crate::ui) fn card_plays(s: &mut AppState, file: &Path, play: &Path) {
    let Some(id) = s.queue.items.iter().find(|i| i.path.as_deref() == Some(file)).map(|i| i.id) else { return };
    let Some(now) = s.playbar.now.as_mut() else { return };
    if now.item == Some(id) || now.path != play || now.status != playbar::Status::Playing {
        return;
    }
    now.item = Some(id);
    s.playbar.listening = true;
    s.queue.cursor = Some(id);
    s.queue.change(id, |i| i.play = Some(play.to_path_buf()));
}

/// The player's track is this item: live from the job that makes it, or its finished file. What an earlier try left
/// is neither.
pub(super) fn in_player(s: &AppState, id: u64) -> bool {
    let made = s.queue.get(id).and_then(|i| i.play.as_ref());
    let loaded = s.playbar.now.as_ref().filter(|n| n.item == Some(id));
    playbar::live_item(s) == Some(id) || loaded.is_some_and(|n| made == Some(&n.path))
}

fn play_live(s: &mut AppState) {
    let Some((id, parts, loaded, _)) = speak::live_parts(s) else { return };
    let parts = parts.to_vec();
    s.queue.cursor = Some(id);
    let title = title(s, id);
    if let Err(e) = playbar::attach(s, id, &parts, title, loaded) {
        shell::toast(s, Tone::Warning, e);
    }
}

fn title(s: &AppState, id: u64) -> String {
    s.queue.get(id).map(|i| speak::one_line(&i.text)).unwrap_or_default()
}

/// False when the item's file is gone.
fn play_file(s: &mut AppState, id: u64, picked: bool) -> bool {
    let Some(item) = s.queue.get(id) else { return false };
    let edited = |play: &PathBuf| item.path.as_ref().is_some_and(|file| history::older(play, file));
    if let Some(play) = item.play.clone().filter(|play| history::playable_now(play) && !edited(play)) {
        play_wav(s, id, play);
        return true;
    }
    let file = item.path.as_ref().and_then(|path| FullPath::full(path).ok()).filter(|file| file.is_file());
    let Some(file) = file else { return false };
    if let Some(req) = s.queue.play_req.as_mut().filter(|req| req.item == id) {
        req.picked |= picked;
        return true;
    }
    parts::drop_play(s);
    let (method, params) = protocol::outputs_play(&file);
    match shell::request(s, method, params) {
        Some(req) => s.queue.play_req = Some(PlayReq { id: req, item: id, picked }),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("history.play_no_engine"))),
    }
    true
}

fn play_wav(s: &mut AppState, id: u64, play: PathBuf) {
    s.queue.cursor = Some(id);
    let title = title(s, id);
    if let Err(e) = playbar::play_item(s, id, &play, title) {
        shell::toast(s, Tone::Danger, e);
    }
}

/// The item's saved file, a book's folder; an item whose file is gone is removed, and the user is told.
pub(super) fn file_or_drop(s: &mut AppState, id: u64) -> Option<PathBuf> {
    let item = s.queue.get(id)?;
    let is_there = |path: &FullPath| if item.kind == Kind::Book { path.is_dir() } else { path.is_file() };
    let path = item.path.clone().filter(|path| FullPath::full(path).is_ok_and(|path| is_there(&path)));
    if path.is_none() {
        drop_deleted(s, id);
    }
    path
}

/// That of the item, when it is not there for sure.
fn missing_file(s: &AppState, id: u64) -> Option<PathBuf> {
    s.queue.get(id)?.path.clone().filter(|file| history::is_missing(s, file))
}

fn drop_deleted(s: &mut AppState, id: u64) {
    let file = missing_file(s, id);
    s.queue.remove(id);
    match file {
        Some(file) => parts::gone(s, &[file], true),
        None => shell::toast(s, Tone::Warning, t("history.file_deleted")),
    }
}

/// The result of the item that is about to play ended: what is after it is next. True when the user picked the item.
pub(in crate::ui) fn pass_by(s: &mut AppState, ended: &dyn Fn(&Path, Option<&str>) -> bool) -> bool {
    let queue = &mut s.queue;
    let file = |id| queue.items.iter().find(|item| item.id == id)?.path.as_deref();
    let Some(req) = queue.play_req.take_if(|req| file(req.item).is_some_and(|file| ended(file, None))) else {
        return false;
    };
    if req.picked {
        s.queue.remove(req.item);
    } else {
        s.queue.cursor = Some(req.item);
    }
    advance(s);
    req.picked
}

pub fn on_ended(s: &mut AppState) {
    advance(s);
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    let (id, result) = match msg {
        EngineMsg::Exited { .. } => {
            s.queue.play_req = None;
            return;
        }
        EngineMsg::Ready(_) => {
            s.queue.play_req = None;
            advance(s);
            return;
        }
        EngineMsg::Response { id, result } => (id, result),
        EngineMsg::Event(_) => return,
    };
    let Some(PlayReq { item, picked, .. }) = s.queue.play_req.take_if(|req| req.id == *id) else { return };
    if s.queue.get(item).is_none() {
        advance(s);
        return;
    }
    let failed = match result {
        Ok(v) => {
            let play = v.get("path_play").and_then(Value::as_str).map(PathBuf::from);
            if let Some(play) = play.filter(|play| history::playable_now(play)) {
                s.queue.change(item, |i| i.play = Some(play.clone()));
                if picked {
                    play_wav(s, item, play)
                } else {
                    advance(s)
                }
                return;
            }
            t("history.play_failed_retry")
        }
        Err(e) if e.code == "not_found" => {
            if picked {
                drop_deleted(s, item);
            } else {
                s.queue.cursor = Some(item);
                if let Some(file) = missing_file(s, item) {
                    parts::gone(s, &[file], false);
                }
            }
            advance(s);
            return;
        }
        Err(e) => tf("history.play_failed", &[("why", &errors::say_or(e, &t("history.try_again")))]),
    };
    s.queue.cursor = Some(item);
    shell::toast(s, Tone::Danger, failed);
    advance(s);
}

#[cfg(test)]
pub(in crate::ui) const ASKED: &[shell::Asked] = &[shell::Asked {
    what: "an item of the queue to play",
    ask: |s| s.queue.play_req = Some(PlayReq { id: 7, item: 1, picked: false }),
    asks: |s| s.queue.play_req.is_some(),
    waits: None,
}];

#[cfg(test)]
pub(in crate::ui) mod tests {
    use super::super::{QueueState, Status, add, pump, retry, retry_failed, store};
    use super::*;
    use crate::engine::protocol::{EngineError, Event};
    use crate::ui::history::tests::Data;
    use crate::ui::parts::turn::tests::task_of;
    use crate::ui::{license, settings, shell::EngineStatus};
    use serde_json::{Value, json};

    pub fn item(id: u64, status: Status) -> Item {
        Item {
            id,
            kind: Default::default(),
            status,
            added: 0.0,
            text: format!("text {id}"),
            voice_id: String::new(),
            voice: String::new(),
            lang: String::new(),
            preset: String::new(),
            params: json!({}),
            accent: None,
            starts: 0,
            path: None,
            play: None,
            duration_s: 0.0,
            elapsed_s: None,
            ended: None,
            personal: false,
            made_by: None,
            error: None,
            unsent: None,
            book: None,
            job: None,
            commercial: false,
            away: None,
        }
    }

    pub fn file(items: Vec<Item>) -> store::File {
        let next_id = items.iter().map(|i| i.id).max().unwrap_or(0) + 1;
        store::File { version: 1, save: 0, paused: false, paused_why: None, next_id, items, kept: Vec::new() }
    }

    #[test]
    fn the_playlist_passes_over_a_book_and_a_press_on_one_does_not_drop_it() {
        let book = Item { kind: Kind::Book, path: Some(std::env::temp_dir()), ..item(1, Status::Done) };
        let items = [book, item(2, Status::Done)];
        assert_eq!(next_after(&items, None, false), Next::File(2));
        assert_eq!(next_after(&items[..1], None, false), Next::Nothing);
        let mut s = AppState::default();
        s.queue.items = items.to_vec();
        pick(&mut s, 1);
        assert_eq!((s.queue.items.len(), s.shell.toasts.len(), s.queue.cursor), (2, 0, None));
    }

    #[test]
    fn the_next_item_is_the_first_with_sound_after_the_cursor() {
        use Status::*;
        let items = [item(1, Done), item(2, Failed), item(3, Done), item(4, Running), item(5, Waiting)];
        assert_eq!(next_after(&items, None, false), Next::File(1));
        assert_eq!(next_after(&items, Some(1), false), Next::File(3), "a failed item is skipped");
        assert_eq!(next_after(&items, Some(3), true), Next::Live(4));
        assert_eq!(next_after(&items, Some(3), false), Next::Wait, "not enough is buffered yet");
        assert_eq!(next_after(&items, Some(4), true), Next::Wait, "the next one has not started");
        assert_eq!(next_after(&items[..3], Some(3), false), Next::Nothing);
        assert_eq!(next_after(&items, Some(99), false), Next::File(1), "an unknown cursor counts as none");
    }

    fn cloud(id: u64, status: Status) -> Item {
        Item { away: super::super::tests::away(Default::default(), "").away, ..item(id, status) }
    }

    #[test]
    fn autoplay_passes_a_cloud_item_that_is_still_being_made() {
        use Status::*;
        let items = [item(1, Done), cloud(2, Running), item(3, Done), cloud(4, Running)];
        for live_ready in [true, false] {
            assert_eq!(next_after(&items, Some(1), live_ready), Next::File(3));
            assert_eq!(next_after(&items, Some(3), live_ready), Next::Nothing);
        }
    }

    #[test]
    fn autoplay_passes_a_training() {
        let training = Item { kind: Kind::Train, ..cloud(2, Status::Done) };
        let items = [item(1, Status::Done), training, item(3, Status::Done)];
        assert_eq!(next_after(&items, Some(1), false), Next::File(3));
        assert_eq!(next_after(&items[..2], Some(1), false), Next::Nothing);
    }

    #[test]
    fn a_cloud_result_that_arrives_does_not_start_by_itself() {
        let made = Made::new("cloud.wav");
        let waits = Item { commercial: true, params: json!({ "text": "Hi." }), ..item(4, Status::Waiting) };
        let none = Vec::new;
        for (before, after, plays) in
            [(none(), none(), None), (none(), vec![done(3, &made)], Some(3)), (vec![waits], none(), None)]
        {
            let mut s = app();
            license::demo_lost(&mut s);
            let items = [item(1, Status::Done)].into_iter().chain(before).chain([cloud(2, Status::Running)]);
            s.queue.load(file(items.chain(after).collect()));
            s.queue.cursor = Some(1);
            s.playbar.listening = true;
            let result = super::super::Made {
                path: made.0.clone(),
                play: made.0.clone(),
                duration_s: 1.0,
                elapsed_s: None,
                personal: false,
                made_by: None,
            };
            super::super::arrived(&mut s, 2, result);
            advance(&mut s);
            assert_eq!(now(&s).map(|(id, _)| id), plays);
        }
    }

    #[test]
    fn after_a_restart_a_local_item_plays_before_the_cloud_result_behind_it() {
        use Status::*;
        let mut q = QueueState::default();
        q.load(file(vec![item(1, Done), item(2, Waiting), cloud(3, Done)]));
        assert_eq!((q.cursor, next_after(&q.items, q.cursor, false)), (Some(1), Next::Wait));
        q.items[1].status = Done;
        assert_eq!(next_after(&q.items, q.cursor, false), Next::File(2));
        assert_eq!(next_after(&q.items, Some(2), false), Next::File(3));

        q.load(file(vec![item(1, Waiting), cloud(2, Done)]));
        assert_eq!(q.cursor, None);
        q.load(file(vec![item(1, Done), cloud(2, Running), item(3, Done)]));
        assert_eq!(q.cursor, Some(3), "a cloud item that is not ended holds nothing back");
    }

    #[test]
    fn old_results_do_not_start_by_themselves_after_a_restart() {
        let mut q = QueueState::default();
        q.load(file(vec![item(1, Status::Done), item(2, Status::Done)]));
        assert_eq!(next_after(&q.items, q.cursor, false), Next::Nothing);
    }

    #[test]
    fn a_text_that_is_held_lets_new_results_play_after_a_restart_and_no_old_ones() {
        let (old, new) = (Made::new("old.wav"), Made::new("new.wav"));
        let mut s = app();
        license::demo_lost(&mut s);
        let held = Item { commercial: true, params: json!({ "text": "Hi." }), ..item(1, Status::Waiting) };
        s.queue.load(file(vec![held, done(2, &old)]));
        assert!(super::super::is_held(&s, &s.queue.items[0]));
        assert_eq!(next(&s, false), Next::Nothing);
        s.queue.items.push(done(3, &new));
        assert_eq!(next(&s, false), Next::File(3));
        s.queue.items[0].status = Status::Done;
        s.queue.cursor = Some(1);
        assert_eq!(next(&s, false), Next::File(2), "the text before it was heard");
    }

    #[test]
    fn a_job_without_sound_does_not_bring_old_results_back_after_a_restart() {
        use Status::*;
        for (kind, status) in
            [(Kind::Train, Paused), (Kind::Train, Waiting), (Kind::Dub, Waiting), (Kind::Book, Paused)]
        {
            let job = Item { kind, ..item(1, status) };
            let mut q = QueueState::default();
            q.load(file(vec![job, item(2, Done)]));
            assert_eq!(next_after(&q.items, q.cursor, false), Next::Nothing, "{kind:?} {status:?}");
            q.items.push(item(3, Done));
            assert_eq!(next_after(&q.items, q.cursor, false), Next::File(3), "{kind:?} {status:?}");
        }
    }

    #[test]
    fn items_still_waiting_at_a_restart_are_played_when_they_are_made() {
        let mut q = QueueState::default();
        q.load(file(vec![item(1, Status::Done), item(2, Status::Waiting), item(3, Status::Waiting)]));
        assert_eq!((q.cursor, next_after(&q.items, q.cursor, false)), (Some(1), Next::Wait));
        q.items[1].status = Status::Done;
        assert_eq!(next_after(&q.items, q.cursor, false), Next::File(2));
    }

    #[test]
    fn pausing_stops_the_queue_from_choosing_and_picking_brings_it_back() {
        let mut s = AppState::default();
        assert!(follows(&s));
        playbar::scene_now(&mut s, "/o/a.wav", "a", "a", playbar::Source::Speak, playbar::Status::Playing, 1.0, 9.0);
        s.playbar.now.as_mut().unwrap().item = Some(1);
        playbar::toggle_pause(&mut s);
        assert!(!follows(&s));
        s.queue.load(file(vec![Item { play: Some("/o/a.wav".into()), ..item(1, Status::Done) }]));
        pick(&mut s, 1);
        assert!(follows(&s));
        assert_eq!(s.playbar.now.as_ref().unwrap().status, playbar::Status::Playing);
    }

    #[test]
    fn autoplay_off_means_nothing_follows() {
        let mut s = AppState::default();
        settings::set_autoplay(&mut s, false);
        assert!(!follows(&s));
    }

    #[test]
    fn removing_the_item_at_the_cursor_moves_the_cursor_back() {
        let mut q = QueueState::default();
        q.load(file(vec![item(1, Status::Done), item(2, Status::Done), item(3, Status::Done)]));
        q.cursor = Some(2);
        q.remove(2);
        assert_eq!(q.cursor, Some(1));
        q.clear_finished();
        assert_eq!(q.cursor, None);
    }

    #[test]
    fn an_item_that_is_made_again_is_ahead_of_the_cursor_again() {
        let mut q = QueueState::default();
        q.load(file(vec![item(1, Status::Done), item(2, Status::Failed), item(3, Status::Waiting)]));
        q.cursor = Some(2);
        q.retry(2);
        assert_eq!(q.cursor, Some(1), "item 3 comes next, then item 2");
        q.started(3);
        q.cursor = Some(3);
        q.interrupted(3, "stopped".into());
        assert_eq!(q.cursor, Some(1));
    }

    #[test]
    fn a_deleted_file_removes_the_item_and_says_so() {
        let mut s = AppState::default();
        let mut gone = item(1, Status::Done);
        (gone.path, gone.play) = (Some("/nowhere/a.mp3".into()), Some("/nowhere/a.mp3".into()));
        s.queue.load(file(vec![gone]));
        pick(&mut s, 1);
        assert!(s.queue.items.is_empty());
        assert_eq!(s.shell.toasts.len(), 1);
    }

    /// The result of item 1, compressed, is about to play. Its parts wait to be made again, and there is another result.
    fn about_to_play(picked: bool) -> (Data, AppState) {
        let data = Data::new("queue-goes-before-it-plays");
        data.outputs().join("b.wav").write("").unwrap();
        let mut s = app();
        s.shell.data_dir = data.0.clone();
        s.queue.load(file(vec![Item { path: Some(data.result().to_path_buf()), ..item(1, Status::Done) }]));
        (s.queue.paused, s.queue.cursor) = (true, None);
        let parts = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
        s.queue.add_job(task_of(data.result().to_str().unwrap(), "a1", parts), 1.0);
        if picked {
            pick(&mut s, 1)
        } else {
            advance(&mut s)
        }
        assert_eq!(s.queue.play_req.as_ref().map(|req| req.picked), Some(picked));
        data.result().remove_file().unwrap();
        (data, s)
    }

    /// What the queue has, the item it is at and the messages.
    fn left(s: &AppState) -> (Vec<Kind>, Option<u64>, Vec<&str>) {
        let toasts = s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
        (s.queue.items.iter().map(|item| item.kind).collect(), s.queue.cursor, toasts)
    }

    const GONE: &str = "The result was deleted, so its parts are gone too.";

    #[test]
    fn a_result_that_another_program_deletes_before_the_queue_plays_it_is_told_of_once() {
        for (picked, kinds, cursor) in [(true, vec![], None), (false, vec![Kind::Speak], Some(1))] {
            let (data, mut s) = about_to_play(picked);
            let id = s.queue.play_req.as_ref().unwrap().id;
            let deleted =
                Event { event: "outputs.deleted".into(), job: None, data: json!({ "paths": [data.result()] }) };
            shell::engine_says(&mut s, &EngineMsg::Event(deleted));
            assert_eq!(left(&s), (kinds.clone(), cursor, vec![GONE]), "picked: {picked}");
            shell::with_files(&mut s, |s| {
                shell::engine_says(s, &EngineMsg::Response { id, result: Err(EngineError::new("not_found", "No.")) });
            });
            assert_eq!(left(&s), (kinds, cursor, vec![GONE]), "picked: {picked}");
        }
    }

    #[test]
    fn the_task_of_a_result_goes_when_the_queue_finds_no_file_to_play() {
        for (picked, kinds, cursor) in [(true, vec![], None), (false, vec![Kind::Speak], Some(1))] {
            let (_data, mut s) = about_to_play(picked);
            let id = s.queue.play_req.as_ref().unwrap().id;
            shell::with_files(&mut s, |s| {
                shell::engine_says(s, &EngineMsg::Response { id, result: Err(EngineError::new("not_found", "No.")) });
            });
            assert_eq!(left(&s), (kinds, cursor, vec![GONE]), "picked: {picked}");
        }
    }

    /// An empty file on disk: the tests' player opens nothing.
    pub struct Made(pub std::path::PathBuf);

    impl Made {
        pub fn new(name: &str) -> Made {
            let path = std::env::temp_dir().join(format!("mimvox-listen-{}-{name}", store::one_more()));
            std::fs::write(&path, "").unwrap();
            Made(path)
        }

        /// Saved by another program `after` seconds from now.
        fn edited(&self, after: u64) {
            let at = std::time::SystemTime::now() + std::time::Duration::from_secs(after);
            std::fs::File::options().write(true).open(&self.0).unwrap().set_modified(at).unwrap();
        }
    }

    impl Drop for Made {
        fn drop(&mut self) {
            let _ = std::fs::remove_file(&self.0);
        }
    }

    fn done(id: u64, made: &Made) -> Item {
        Item { path: Some(made.0.clone()), play: Some(made.0.clone()), ..item(id, Status::Done) }
    }

    pub fn app() -> AppState {
        let mut s = AppState::default();
        s.shell.asked = Some(Vec::new());
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: Some("ready".into()), rvc: Some("ready".into()) });
        s.playbar.opened = Some(Vec::new());
        s
    }

    fn hear(s: &mut AppState, msg: &EngineMsg) {
        speak::on_engine(s, msg);
        book::on_engine(s, msg);
        history::on_engine(s, msg);
        on_engine(s, msg);
    }

    fn answer(s: &mut AppState, result: Result<Value, EngineError>) {
        let id = s.shell.asked.as_ref().unwrap().len() as u64;
        hear(s, &EngineMsg::Response { id, result });
    }

    /// Through the app's own order of the screens.
    fn app_answers(s: &mut AppState, result: Result<Value, EngineError>) {
        let id = s.shell.asked.as_ref().unwrap().len() as u64;
        shell::engine_says(s, &EngineMsg::Response { id, result });
    }

    fn event(s: &mut AppState, job: &str, name: &str, data: Value) {
        hear(s, &EngineMsg::Event(Event { event: name.into(), job: Some(job.into()), data }));
    }

    pub fn begin(s: &mut AppState, job: &str) {
        assert!(pump(s));
        answer(s, Ok(json!({ "job": job })));
    }

    fn chunk(s: &mut AppState, job: &str, path: &str, of: usize) {
        event(s, job, "tts.chunk", json!({ "path": path, "duration_s": 10.0, "segments": of, "rtf": 0.1 }));
    }

    pub fn finish(s: &mut AppState, job: &str, made: &Made) {
        event(s, job, "tts.done", json!({ "path": made.0, "path_play": made.0, "duration_s": 10.0 }));
    }

    fn end_track(s: &mut AppState) {
        s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
        on_ended(s);
    }

    fn now(s: &AppState) -> Option<(u64, bool)> {
        s.playbar.now.as_ref().and_then(|n| Some((n.item?, n.live)))
    }

    fn opened(s: &AppState) -> Vec<String> {
        s.playbar.opened.iter().flatten().map(|p| p.to_string_lossy().into_owned()).collect()
    }

    pub fn new(text: &str) -> super::super::New {
        super::super::tests::new(text)
    }

    #[test]
    fn three_texts_play_one_after_another() {
        let (a, b) = (Made::new("three-a.wav"), Made::new("three-b.wav"));
        let mut s = app();
        for text in ["a", "b", "c"] {
            add(&mut s, new(text));
        }
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "a0", 2);
        assert_eq!(now(&s), Some((1, true)));
        chunk(&mut s, "j1", "a1", 2);
        assert_eq!(opened(&s), ["a0", "a1"]);
        finish(&mut s, "j1", &a);
        assert_eq!(now(&s), Some((1, false)));
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "b0", 1);
        finish(&mut s, "j2", &b);
        begin(&mut s, "j3");
        chunk(&mut s, "j3", "c0", 2);
        assert_eq!((now(&s), opened(&s).len()), (Some((1, false)), 2), "nothing cuts the first one off");
        end_track(&mut s);
        assert_eq!(now(&s), Some((2, false)));
        assert_eq!(s.playbar.now.as_ref().unwrap().path, b.0);
        chunk(&mut s, "j3", "c1", 2);
        end_track(&mut s);
        assert_eq!(now(&s), Some((3, true)));
        assert_eq!(opened(&s)[3..], ["c0", "c1"]);
    }

    #[test]
    fn an_item_made_next_plays_next() {
        let (a, c) = (Made::new("next-a.wav"), Made::new("next-c.wav"));
        let mut s = app();
        for text in ["a", "b", "c"] {
            add(&mut s, new(text));
        }
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "a0", 1);
        s.queue.make_next(3);
        assert_eq!((s.queue.cursor, now(&s)), (Some(1), Some((1, true))));
        finish(&mut s, "j1", &a);
        begin(&mut s, "j3");
        chunk(&mut s, "j3", "c0", 1);
        finish(&mut s, "j3", &c);
        end_track(&mut s);
        assert_eq!((s.queue.cursor, now(&s)), (Some(3), Some((3, false))));
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "b0", 1);
        end_track(&mut s);
        assert_eq!(now(&s), Some((2, true)), "the one it went before is not lost");
    }

    #[test]
    fn a_new_text_never_cuts_off_an_item_that_plays() {
        let (a, b) = (Made::new("new-a.wav"), Made::new("new-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), done(2, &b)]));
        pick(&mut s, 1);
        add(&mut s, new("c"));
        assert_eq!(now(&s), Some((1, false)));
        begin(&mut s, "j3");
        chunk(&mut s, "j3", "c0", 1);
        end_track(&mut s);
        assert_eq!(now(&s), Some((2, false)));
        end_track(&mut s);
        assert_eq!(now(&s), Some((3, true)));
        finish(&mut s, "j3", &a);

        add(&mut s, new("d"));
        assert_eq!(now(&s), Some((3, false)), "a finished last item is not cut off either");
        begin(&mut s, "j4");
        chunk(&mut s, "j4", "d0", 1);
        end_track(&mut s);
        assert_eq!(now(&s), Some((4, true)));
    }

    #[test]
    fn a_paused_player_stays_paused_until_the_user_resumes_it() {
        let (a, b) = (Made::new("paused-a.wav"), Made::new("paused-b.wav"));
        let mut s = app();
        add(&mut s, new("a"));
        add(&mut s, new("b"));
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "a0", 1);
        playbar::toggle_pause(&mut s);
        finish(&mut s, "j1", &a);
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "b0", 1);
        finish(&mut s, "j2", &b);
        let n = s.playbar.now.as_ref().unwrap();
        assert_eq!((n.item, n.status), (Some(1), playbar::Status::Paused));
        playbar::toggle_pause(&mut s);
        end_track(&mut s);
        assert_eq!(now(&s), Some((2, false)));
    }

    #[test]
    fn a_closed_player_stays_closed_until_a_new_lone_item() {
        let a = Made::new("closed-a.wav");
        let mut s = app();
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "a0", 2);
        playbar::close(&mut s);
        chunk(&mut s, "j1", "a1", 2);
        finish(&mut s, "j1", &a);
        assert!(s.playbar.now.is_none() && !follows(&s));
        add(&mut s, new("b"));
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "b0", 1);
        assert_eq!(now(&s), Some((2, true)));
    }

    #[test]
    fn autoplay_turned_on_plays_what_is_ready() {
        let mut s = app();
        s.settings.autoplay = false;
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "a0", 2);
        assert!(s.playbar.now.is_none());
        settings::set_autoplay(&mut s, true);
        assert_eq!(now(&s), Some((1, true)));
        settings::set_autoplay(&mut s, false);
        chunk(&mut s, "j1", "a1", 2);
        assert_eq!((now(&s), opened(&s).len()), (Some((1, true)), 2), "what plays goes on");
    }

    #[test]
    fn a_picked_item_plays_whatever_the_player_does() {
        let a = Made::new("picked-a.wav");
        let mut s = app();
        s.settings.autoplay = false;
        s.queue.load(file(vec![done(1, &a)]));
        add(&mut s, new("b"));
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "b0", 3);
        pick(&mut s, 1);
        assert_eq!((now(&s), s.queue.cursor), (Some((1, false)), Some(1)));
        pick(&mut s, 2);
        assert_eq!((now(&s), s.queue.cursor), (Some((2, true)), Some(2)));
        pick(&mut s, 2);
        assert_eq!(s.playbar.now.as_ref().unwrap().status, playbar::Status::Paused, "a track in the player toggles");
    }

    #[test]
    fn an_item_made_again_does_not_play_what_its_last_try_left() {
        let mut s = app();
        s.settings.autoplay = false;
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        chunk(&mut s, "j1", "old", 3);
        pick(&mut s, 1);
        event(&mut s, "j1", "tts.error", json!({ "code": "internal", "message": "No." }));
        retry(&mut s, 1);
        begin(&mut s, "j2");
        chunk(&mut s, "j2", "new", 3);
        assert_eq!(now(&s), Some((1, false)));
        pick(&mut s, 1);
        assert_eq!((now(&s), opened(&s)), (Some((1, true)), vec!["old".to_owned(), "new".to_owned()]));
    }

    #[test]
    fn an_item_that_did_not_fit_in_memory_plays_when_it_is_made() {
        let (a, b) = (Made::new("memory-a.wav"), Made::new("memory-b.wav"));
        for sounded in [false, true] {
            let mut s = app();
            add(&mut s, new("a"));
            add(&mut s, new("b"));
            begin(&mut s, "j1");
            if sounded {
                chunk(&mut s, "j1", "a0", 2);
            }
            event(&mut s, "j1", "tts.error", json!({ "code": "no_memory", "message": "No room." }));
            assert!(!pump(&mut s));
            if sounded {
                end_track(&mut s);
            }
            s.queue.set_paused(false);
            begin(&mut s, "j2");
            chunk(&mut s, "j2", "a1", 1);
            finish(&mut s, "j2", &a);
            assert_eq!((now(&s), opened(&s).last().unwrap().as_str()), (Some((1, false)), "a1"), "{sounded}");
            begin(&mut s, "j3");
            finish(&mut s, "j3", &b);
            end_track(&mut s);
            assert_eq!(now(&s), Some((2, false)), "{sounded}");
        }
    }

    #[test]
    fn all_failed_items_tried_again_play_in_their_order_after_what_waits() {
        let made = Made::new("again-a.wav");
        let failed =
            || vec![item(1, Status::Failed), item(2, Status::Stopped), done(3, &made), item(4, Status::Failed)];
        for waiting in [false, true] {
            let mut s = app();
            let mut items = failed();
            if waiting {
                items.push(item(5, Status::Waiting));
            }
            s.queue.load(file(items));
            retry_failed(&mut s);
            let order: Vec<u64> = s.queue.items.iter().filter(|i| i.status == Status::Waiting).map(|i| i.id).collect();
            assert_eq!(order, if waiting { vec![5, 1, 4] } else { vec![1, 4] });
            assert_eq!(s.queue.get(2).unwrap().status, Status::Stopped, "the user stopped it");
            for id in order {
                begin(&mut s, "j");
                chunk(&mut s, "j", "part", 1);
                assert_eq!(now(&s), Some((id, true)), "{waiting}");
                finish(&mut s, "j", &made);
                end_track(&mut s);
            }
        }
    }

    fn other_sound(s: &mut AppState) {
        let playing = playbar::Status::Playing;
        playbar::scene_now(s, "/o/voice.wav", "v", "v", playbar::Source::Voices, playing, 1.0, 9.0);
    }

    #[test]
    fn a_lone_new_text_plays_before_results_the_user_left_unheard() {
        let files = ["left-a.wav", "left-b.wav", "left-c.wav"].map(Made::new);
        let leave: [fn(&mut AppState); 4] = [playbar::close, playbar::toggle_pause, other_sound, |s| {
            s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended
        }];
        for (n, leave) in leave.into_iter().enumerate() {
            for again in [false, true] {
                let mut s = app();
                s.queue.load(file(vec![done(1, &files[0]), item(2, Status::Failed), done(3, &files[1])]));
                pick(&mut s, 1);
                leave(&mut s);
                let id = if again { 2 } else { 4 };
                if again {
                    retry(&mut s, 2)
                } else {
                    assert_eq!(add(&mut s, new("d")), id)
                }
                assert!(s.playbar.now.is_none() && follows(&s), "{n} {again}");
                begin(&mut s, "j");
                chunk(&mut s, "j", "d0", 2);
                assert_eq!(now(&s), Some((id, true)), "{n} {again}");
            }
        }
    }

    #[test]
    fn a_text_that_cannot_start_yet_leaves_other_sound_alone_and_says_that_it_waits() {
        let holds: [fn(&mut AppState); 2] = [|s| s.queue.set_paused(true), |s| s.book.start_req = Some(1)];
        for (n, hold) in holds.into_iter().enumerate() {
            let mut s = app();
            hold(&mut s);
            other_sound(&mut s);
            add(&mut s, new("a"));
            assert!(playbar::playing(&s, Path::new("/o/voice.wav")), "{n}");
            let added = tf("queue.added", &[("n", &1)]);
            let said = if s.queue.paused { format!("{added} {}", t("queue.paused_note")) } else { added };
            assert_eq!(s.shell.toasts.last().map(|toast| toast.text.clone()), Some(said), "{n}");
            s.queue.set_paused(false);
            s.book.start_req = None;
            begin(&mut s, "j");
            chunk(&mut s, "j", "a0", 2);
            assert_eq!(now(&s), None, "{n}: the sound goes on");
            end_track(&mut s);
            assert_eq!(now(&s), Some((1, true)), "{n}");
        }
    }

    #[test]
    fn a_retried_item_does_not_cut_off_an_item_that_plays() {
        let a = Made::new("retry-a.wav");
        let mut s = app();
        s.queue.load(file(vec![item(1, Status::Failed), done(2, &a)]));
        pick(&mut s, 2);
        retry(&mut s, 1);
        assert_eq!((now(&s), s.queue.cursor), (Some((2, false)), Some(2)));
    }

    #[test]
    fn with_autoplay_off_a_new_text_leaves_the_player_alone() {
        let a = Made::new("silent-a.wav");
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), item(2, Status::Failed)]));
        pick(&mut s, 1);
        playbar::toggle_pause(&mut s);
        s.settings.autoplay = false;
        add(&mut s, new("c"));
        assert_eq!((now(&s), s.queue.cursor, s.playbar.listening), (Some((1, false)), Some(1), false));
    }

    #[test]
    fn the_playlist_goes_on_after_a_track_that_is_not_the_queues() {
        let a = Made::new("other-a.wav");
        let mut s = app();
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        other_sound(&mut s);
        chunk(&mut s, "j1", "a0", 1);
        finish(&mut s, "j1", &a);
        assert_eq!(now(&s), None);
        end_track(&mut s);
        assert_eq!(now(&s), Some((1, false)));
    }

    #[test]
    fn what_was_made_with_autoplay_off_is_not_played_when_it_is_turned_on() {
        let a = Made::new("off-a.wav");
        let mut s = app();
        s.settings.autoplay = false;
        for text in ["a", "b", "c", "d"] {
            add(&mut s, new(text));
        }
        begin(&mut s, "j1");
        finish(&mut s, "j1", &a);
        assert_eq!(s.queue.cursor, Some(1));
        begin(&mut s, "j2");
        event(&mut s, "j2", "tts.error", json!({ "code": "internal", "message": "No." }));
        assert_eq!(s.queue.cursor, Some(2));
        begin(&mut s, "j3");
        chunk(&mut s, "j3", "c0", 2);
        chunk(&mut s, "j3", "c1", 2);
        settings::set_autoplay(&mut s, true);
        assert_eq!((now(&s), opened(&s)), (Some((3, true)), vec!["c0".to_owned(), "c1".to_owned()]));
    }

    #[test]
    fn an_item_that_ends_with_autoplay_off_never_moves_the_cursor_back() {
        let a = Made::new("back-a.wav");
        let mut s = app();
        s.settings.autoplay = false;
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        s.queue.items.push(done(9, &a));
        s.queue.cursor = Some(9);
        finish(&mut s, "j1", &a);
        assert_eq!(s.queue.cursor, Some(9));
    }

    #[test]
    fn nothing_starts_into_an_open_microphone() {
        let a = Made::new("mic-a.wav");
        let begins: [fn(&mut AppState); 2] = [
            |s| crate::ui::record::scene_recording(s),
            |s| {
                let mut adding = refclip::LangRef::default();
                adding.phase = refclip::AddPhase::Recording;
                s.voices.refclip.adding = Some(adding);
            },
        ];
        for (n, recording) in begins.into_iter().enumerate() {
            let mut s = app();
            recording(&mut s);
            s.queue.load(file(vec![done(1, &a)]));
            s.queue.cursor = None;
            advance(&mut s);
            assert!(s.playbar.now.is_none(), "{n}");
            if n == 0 {
                crate::ui::record::toggle_recording(&mut s);
            } else {
                s.voices.refclip.adding = None;
                advance(&mut s);
            }
            assert_eq!(now(&s), Some((1, false)), "{n}");
        }
    }

    /// A book's chapter 2 has just ended, its last one is an MP3 the engine is asked for, and item 1 of the queue is
    /// made meanwhile.
    fn between_chapters(made: &Made) -> AppState {
        let mut s = app();
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        book::scene_finished(&mut s);
        let chapters = &mut s.book.project.as_mut().unwrap().chapter_list;
        chapters.truncate(3);
        chapters[2].path = Some("/o/03.mp3".into());
        s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
        book::on_track_ended(&mut s);
        on_ended(&mut s);
        assert_eq!(s.shell.asked.as_ref().unwrap().last().unwrap().0, "book.play");
        chunk(&mut s, "j1", "a0", 1);
        finish(&mut s, "j1", made);
        s
    }

    #[test]
    fn nothing_of_the_queue_plays_between_two_chapters_of_a_book() {
        let (a, chapter) = (Made::new("book-a.wav"), Made::new("book-3.wav"));
        let mut s = between_chapters(&a);
        assert_eq!((opened(&s).len(), s.queue.cursor), (0, None));
        answer(&mut s, Ok(json!({ "path_play": chapter.0 })));
        assert_eq!((opened(&s), now(&s)), (vec![chapter.0.to_string_lossy().into_owned()], None));
        assert_eq!(s.queue.cursor, None, "the item is still to be heard");
        s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
        book::on_track_ended(&mut s);
        on_ended(&mut s);
        assert_eq!(now(&s), Some((1, false)));
    }

    #[test]
    fn a_chapter_that_cannot_be_played_gives_the_player_back() {
        let a = Made::new("book-b.wav");
        let mut s = between_chapters(&a);
        assert!(opened(&s).is_empty());
        app_answers(&mut s, Err(EngineError::new("not_found", "No.")));
        assert_eq!(now(&s), Some((1, false)));
    }

    /// The user pressed play on a result card without a WAV, and item 1 of the queue is made meanwhile.
    fn card_pressed(made: &Made, card: &Made) -> AppState {
        let mut s = app();
        add(&mut s, new("a"));
        begin(&mut s, "j1");
        s.speak.takes = vec![self::card(70, card)];
        speak::toggle_take(&mut s, 70);
        assert_eq!(s.shell.asked.as_ref().unwrap().last().unwrap().0, "outputs.play");
        chunk(&mut s, "j1", "a0", 1);
        finish(&mut s, "j1", made);
        s
    }

    #[test]
    fn nothing_of_the_queue_plays_while_a_pressed_result_is_on_its_way() {
        let (a, card, wav) = (Made::new("card-a.wav"), Made::new("card.mp3"), Made::new("card.wav"));
        let mut s = card_pressed(&a, &card);
        assert_eq!((opened(&s).len(), s.queue.cursor), (0, None));
        answer(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert_eq!((opened(&s), now(&s)), (vec![wav.0.to_string_lossy().into_owned()], None));
        assert_eq!(s.queue.cursor, None, "the item is still to be heard");
        end_track(&mut s);
        assert_eq!(now(&s), Some((1, false)));
    }

    #[test]
    fn a_result_that_does_not_come_gives_the_player_back() {
        let (a, card) = (Made::new("lost-a.wav"), Made::new("lost.mp3"));
        let mut s = card_pressed(&a, &card);
        assert!(opened(&s).is_empty());
        app_answers(&mut s, Err(EngineError::new("not_found", "No.")));
        assert_eq!(now(&s), Some((1, false)));
    }

    #[test]
    fn an_answer_without_a_sound_gives_the_player_back() {
        let (a, card) = (Made::new("empty-a.wav"), Made::new("empty.mp3"));
        let lost: [fn(&mut AppState) -> Value; 3] = [
            |_| json!({}),
            |_| json!({ "path_play": "/nowhere/a.wav" }),
            |s| {
                s.speak.takes.clear();
                json!({ "path_play": s.queue.get(1).unwrap().play })
            },
        ];
        for (n, lost) in lost.into_iter().enumerate() {
            let mut s = card_pressed(&a, &card);
            let v = lost(&mut s);
            app_answers(&mut s, Ok(v));
            assert_eq!(now(&s), Some((1, false)), "{n}");
        }
        let mut s = between_chapters(&a);
        app_answers(&mut s, Ok(json!({})));
        assert_eq!(now(&s), Some((1, false)));
    }

    #[test]
    fn the_end_of_the_wait_starts_nothing_the_user_does_not_want() {
        let (a, card) = (Made::new("quiet-a.wav"), Made::new("quiet.mp3"));
        let quiet: [fn(&mut AppState); 5] = [
            |s| s.settings.autoplay = false,
            |s| s.playbar.listening = false,
            |s| {
                other_sound(s);
                playbar::toggle_pause(s);
            },
            |s| crate::ui::record::scene_recording(s),
            |s| {
                let mut adding = refclip::LangRef::default();
                adding.phase = refclip::AddPhase::Recording;
                s.voices.refclip.adding = Some(adding);
            },
        ];
        for (n, quiet) in quiet.into_iter().enumerate() {
            let mut s = card_pressed(&a, &card);
            quiet(&mut s);
            app_answers(&mut s, Err(EngineError::new("internal", "No.")));
            assert!(opened(&s).is_empty(), "{n}");
        }
    }

    #[test]
    fn an_answer_nothing_waited_for_does_not_start_the_playlist() {
        let (a, b) = (Made::new("stopped-a.wav"), Made::new("stopped-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), done(2, &b)]));
        pick(&mut s, 1);
        // As a book does when its reading starts; its answer comes next.
        shell::stop_audio(&mut s);
        shell::request(&mut s, "book.start", json!({}));
        app_answers(&mut s, Ok(json!({})));
        assert_eq!((now(&s), s.queue.cursor), (None, Some(1)));
    }

    #[test]
    fn a_new_engine_is_asked_again_for_a_result_to_play() {
        let a = Made::new("engine-a.mp3");
        let mut s = app();
        s.queue.load(file(vec![done(1, &a)]));
        pick(&mut s, 1);
        hear(&mut s, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        assert!(s.queue.play_req.is_none());
        hear(&mut s, &EngineMsg::Ready(Default::default()));
        assert!(s.queue.play_req.is_some());
        assert_eq!(s.shell.asked.as_ref().unwrap().len(), 2);
    }

    #[test]
    fn the_playlist_skips_a_deleted_file_and_keeps_its_item() {
        let (a, c, mp3) = (Made::new("skip-a.wav"), Made::new("skip-c.wav"), Made::new("skip-b.mp3"));
        let mut s = app();
        let gone = Item { path: Some("/nowhere/b.wav".into()), ..item(2, Status::Done) };
        s.queue.load(file(vec![done(1, &a), gone, done(3, &mp3), done(4, &c)]));
        pick(&mut s, 1);
        end_track(&mut s);
        answer(&mut s, Err(EngineError::new("not_found", "No.")));
        assert_eq!(now(&s), Some((4, false)));
        assert_eq!((s.queue.items.len(), s.shell.toasts.len()), (4, 0));
    }

    #[test]
    fn a_result_that_cannot_be_played_does_not_hold_the_ones_behind_it() {
        let (a, b) = (Made::new("hold-a.mp3"), Made::new("hold-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), done(2, &b)]));
        pick(&mut s, 1);
        answer(&mut s, Err(EngineError::new("internal", "No.")));
        assert_eq!((now(&s), s.shell.toasts.len()), (Some((2, false)), 1));
    }

    #[test]
    fn a_result_without_a_wav_is_asked_for_once_and_played() {
        let (a, wav) = (Made::new("ask-a.mp3"), Made::new("ask-a.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), item(2, Status::Waiting)]));
        s.queue.cursor = None;
        advance(&mut s);
        advance(&mut s);
        assert_eq!(s.shell.asked.as_ref().unwrap(), &[("outputs.play".to_owned(), json!({ "path": a.0 }))]);
        assert!(s.playbar.now.is_none());
        answer(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert_eq!((now(&s), s.queue.cursor), (Some((1, false)), Some(1)));
        assert_eq!(s.queue.get(1).unwrap().play.as_ref(), Some(&wav.0));
        assert!(s.queue.play_req.is_none());
    }

    #[test]
    fn an_answer_that_comes_after_the_player_was_stopped_plays_nothing() {
        let (a, wav) = (Made::new("late-a.mp3"), Made::new("late-a.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a)]));
        pick(&mut s, 1);
        playbar::stop(&mut s);
        answer(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert!(s.playbar.now.is_none());
    }

    #[test]
    fn an_answer_that_comes_after_the_track_before_it_was_stopped_plays_nothing() {
        let (mix, a, wav) = (Made::new("stopped-mix.wav"), Made::new("stopped-a.mp3"), Made::new("stopped-a.wav"));
        type Stop = fn(&mut AppState, &Path);
        let stops: [Stop; 2] =
            [|s, _| playbar::stop_from(s, playbar::Source::Redub), |s, mix| playbar::stop_path(s, &[mix])];
        for stop in stops {
            let mut s = app();
            s.queue.load(file(vec![done(1, &a)]));
            playbar::play(&mut s, &mix.0, "", "", playbar::Source::Redub).unwrap();
            pick(&mut s, 1);
            stop(&mut s, &mix.0);
            answer(&mut s, Ok(json!({ "path_play": wav.0 })));
            assert!(s.playbar.now.is_none());
        }
    }

    #[test]
    fn an_item_removed_while_its_wav_is_made_is_passed() {
        let (a, wav, b) = (Made::new("removed-a.mp3"), Made::new("removed-a.wav"), Made::new("removed-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), done(2, &b)]));
        pick(&mut s, 1);
        s.queue.remove(1);
        answer(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert_eq!(now(&s), Some((2, false)));
    }

    #[test]
    fn a_result_the_engine_cannot_play_is_said_and_passed() {
        let a = Made::new("bad-a.mp3");
        for (code, left) in [("not_found", 0), ("internal", 1)] {
            let mut s = app();
            s.queue.load(file(vec![done(1, &a)]));
            pick(&mut s, 1);
            answer(&mut s, Err(EngineError::new(code, "No.")));
            assert_eq!((s.queue.items.len(), s.shell.toasts.len()), (left, 1), "{code}");
            assert_eq!(next_after(&s.queue.items, s.queue.cursor, false), Next::Nothing);
        }
    }

    fn card(id: u64, made: &Made) -> speak::Take {
        speak::Take {
            id,
            text: "card".into(),
            voice: String::new(),
            path: made.0.clone(),
            play: made.0.clone(),
            duration_s: 1.0,
            elapsed_s: None,
            created: 1.0,
            personal: false,
            sha256: None,
            parts: None,
            takes: 0,
            made_again: None,
        }
    }

    /// `press` is the play button of a result: `file`, with the playback copy `wav`.
    fn heard_again_after_an_edit(mut s: AppState, file: &Made, wav: &Made, press: fn(&mut AppState)) {
        let seen = |s: &AppState| (opened(s).len(), s.shell.asked.as_ref().unwrap().len());
        press(&mut s);
        assert_eq!(seen(&s), (1, 0));
        file.edited(60);
        press(&mut s);
        assert_eq!(s.playbar.now.as_ref().unwrap().status, playbar::Status::Paused, "what plays can be paused");
        assert_eq!(seen(&s), (1, 0));
        press(&mut s);
        assert_eq!(seen(&s), (1, 1));
        wav.edited(60);
        app_answers(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert_eq!(seen(&s), (2, 1), "the new WAV is loaded, and not asked for again");
        assert_eq!(s.playbar.now.as_ref().unwrap().status, playbar::Status::Playing);
    }

    #[test]
    fn a_queue_item_edited_in_another_program_is_heard_as_it_is_now() {
        let (mp3, wav) = (Made::new("edited-item.mp3"), Made::new("edited-item.wav"));
        let mut s = app();
        s.queue.load(file(vec![Item { path: Some(mp3.0.clone()), ..done(1, &wav) }]));
        heard_again_after_an_edit(s, &mp3, &wav, |s| pick(s, 1));
    }

    #[test]
    fn a_result_card_edited_in_another_program_is_heard_as_it_is_now() {
        let (mp3, wav) = (Made::new("edited-card.mp3"), Made::new("edited-card.wav"));
        let mut s = app();
        s.speak.takes = vec![speak::Take { path: mp3.0.clone(), ..card(70, &wav) }];
        heard_again_after_an_edit(s, &mp3, &wav, |s| speak::toggle_take(s, 70));
    }

    #[test]
    fn a_paused_wav_goes_on_unless_it_was_edited() {
        let wav = Made::new("edited.wav");
        let mut s = app();
        s.speak.takes = vec![card(70, &wav)];
        speak::toggle_take(&mut s, 70);
        speak::toggle_take(&mut s, 70);
        assert!(!playbar::outdated(&s, &wav.0));
        wav.edited(60);
        assert!(playbar::outdated(&s, &wav.0));
        s.playbar.now.as_mut().unwrap().pos_s = 5.0;
        speak::toggle_take(&mut s, 70);
        let n = s.playbar.now.as_ref().unwrap();
        assert_eq!((n.status, n.pos_s), (playbar::Status::Playing, 0.0));
        assert!(s.shell.asked.as_ref().unwrap().is_empty());
    }

    #[test]
    fn a_result_card_plays_as_its_item() {
        let (a, b) = (Made::new("as-item-a.wav"), Made::new("as-item-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a), done(2, &b)]));
        s.speak.takes = vec![card(70, &a)];
        playbar::close(&mut s);
        speak::toggle_take(&mut s, 70);
        assert_eq!((now(&s), s.queue.cursor, in_player(&s, 1)), (Some((1, false)), Some(1), true));
        add(&mut s, new("c"));
        assert_eq!(now(&s), Some((1, false)), "a lone new text does not cut it off");
        s.queue.cursor = Some(2);
        speak::toggle_take(&mut s, 70);
        let n = s.playbar.now.as_ref().unwrap();
        assert_eq!((n.status, s.queue.cursor), (playbar::Status::Paused, Some(2)), "a pause chooses nothing");
        speak::toggle_take(&mut s, 70);
        end_track(&mut s);
        begin(&mut s, "j3");
        chunk(&mut s, "j3", "c0", 1);
        assert_eq!(now(&s), Some((3, true)));
    }

    #[test]
    fn a_result_card_that_was_fetched_plays_as_its_item() {
        let (a, wav) = (Made::new("fetched.mp3"), Made::new("fetched.wav"));
        let mut s = app();
        s.queue.load(file(vec![Item { play: None, ..done(1, &a) }]));
        s.speak.takes = vec![card(70, &a)];
        speak::toggle_take(&mut s, 70);
        answer(&mut s, Ok(json!({ "path_play": wav.0 })));
        assert_eq!((now(&s), in_player(&s, 1)), (Some((1, false)), true));
    }

    #[test]
    fn a_result_that_is_not_in_the_queue_is_no_item() {
        let (a, b) = (Made::new("no-item-a.wav"), Made::new("no-item-b.wav"));
        let mut s = app();
        s.queue.load(file(vec![done(1, &a)]));
        s.speak.takes = vec![card(70, &b)];
        speak::toggle_take(&mut s, 70);
        assert!(s.playbar.now.is_some() && now(&s).is_none());
    }

    #[test]
    fn the_running_item_can_be_picked_once_it_has_sound() {
        let a = Made::new("sound-a.wav");
        for autoplay in [true, false] {
            let mut s = app();
            s.settings.autoplay = autoplay;
            s.queue.load(file(vec![done(1, &a)]));
            add(&mut s, new("b"));
            pick(&mut s, 1);
            begin(&mut s, "j2");
            pick(&mut s, 2);
            assert_eq!((now(&s), s.queue.cursor), (Some((1, false)), Some(1)), "{autoplay}: nothing to play yet");
            event(&mut s, "j2", "tts.chunk", json!({ "path": "b0", "duration_s": 1.0, "segments": 9, "rtf": 9.0 }));
            pick(&mut s, 2);
            assert_eq!(now(&s), Some((2, true)), "{autoplay}");
        }
    }
}
