//! A result that is deleted, or another one by now. All that the app has of it goes, whoever finds that out.

use super::{Named, Track, close, forget_result, save, stop_of, turn};
use crate::engine::protocol::{EngineError, OutputEntry};
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::components::Tone;
use crate::ui::queue::listen;
use crate::ui::trash;
use crate::ui::{errors, history, shell};
use std::collections::{HashMap, HashSet};
use std::ffi::OsStr;
use std::path::{Path, PathBuf};

/// What the user misses of results that ended.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum News {
    Nothing,
    /// The user has just asked something of it.
    File,
    Parts,
}

/// Whether this file of a result ended, with this `sha256` when the app knows it.
type Ended<'a> = &'a dyn Fn(&Path, Option<&str>) -> bool;

fn outdate(s: &mut AppState, file: &Path, sha256: Option<&str>) {
    history::outdate(s, file, sha256);
    save::outdate(s, file, sha256);
}

/// The user has this result deleted. Another one can have its name by now.
pub(in crate::ui) fn deleted(s: &mut AppState, file: &Path, sha256: Option<&str>) {
    outdate(s, file, sha256);
    drop_all(s, &|other, now| (other, now) == (file, sha256));
}

/// These files of results are gone. `awaited`: the user has just asked something of them.
pub(in crate::ui) fn gone(s: &mut AppState, files: &[PathBuf], awaited: bool) {
    files.iter().for_each(|file| outdate(s, file, None));
    let is_news = awaited && !files.iter().all(|file| trash::deletes(s, file));
    let news = drop_with_news(s, &|file, _| files.iter().any(|gone| gone == file));
    say(s, news.max(if is_news { News::File } else { News::Nothing }));
}

fn say(s: &mut AppState, news: News) {
    let says = match news {
        News::Nothing => return,
        News::File => t("history.file_deleted"),
        News::Parts => t("parts.deleted"),
    };
    shell::toast(s, Tone::Warning, says);
}

/// Another result has taken the place of this one, whose card comes with the next page. False when the user does not
/// miss it.
pub(super) fn replaced(s: &mut AppState, of: &Named, awaited: bool) -> bool {
    outdate(s, &of.path, Some(&of.sha256));
    let is_news = awaited && !trash::deletes(s, &of.path);
    let news = drop_with_news(s, &|file, sha256| file == of.path && sha256 == Some(&of.sha256));
    history::list_again(s);
    is_news || news != News::Nothing
}

/// By its answer the engine has no such result anymore.
pub(super) fn is_lost(e: &EngineError) -> bool {
    e.reason_is("result_gone") || e.reason_is("result_changed")
}

/// The engine says with `e` that this result is lost. `awaited`: the user did something with it.
pub(super) fn ends(s: &mut AppState, of: &Named, e: &EngineError, awaited: bool) {
    if e.reason_is("result_gone") {
        return gone(s, std::slice::from_ref(&of.path), awaited);
    }
    let (why, was_open) = (errors::say(e), s.parts.is_of(of));
    if replaced(s, of, awaited) {
        shell::toast(s, Tone::Danger, if was_open { tf("parts.closed", &[("why", &why)]) } else { why });
    }
}

/// The open parts close with this reason. The user can have asked for those of another result since.
pub(super) fn shut(s: &mut AppState, why: &str) {
    let open = s.parts.named();
    let asked = s.parts.asked.take().filter(|asked| open.is_none_or(|open| asked.of != open));
    close(s);
    s.parts.asked = asked;
    shell::toast(s, Tone::Danger, tf("parts.closed", &[("why", &why)]));
}

/// The engine can say with `e` that this result has no record anymore: then it stores no change of it, and its open parts
/// are of no use. True when they closed, which tells the user why.
pub(super) fn unrecorded(s: &mut AppState, of: &Named, e: &EngineError) -> bool {
    if !e.reason_is("no_record") {
        return false;
    }
    let was_open = s.parts.is_of(of);
    if was_open {
        shut_unrecorded(s, of, &errors::say(e));
    }
    // Closing hands in what was typed.
    let changes = s.parts.outbox.changes(of).len();
    if changes > 0 {
        eprintln!("mimvox: changes of parts of a result without a record were dropped: {changes}");
        s.parts.outbox.forget(|other| other == of);
    }
    was_open
}

fn shut_unrecorded(s: &mut AppState, of: &Named, why: &str) {
    shut(s, why);
    turn::told(s, of);
}

/// The user's own deletion says so itself.
fn drop_with_news(s: &mut AppState, ended: Ended) -> News {
    let by_user = trash::files(s);
    drop_all(s, &|file, sha256| by_user.iter().any(|own| own == file) && ended(file, sha256));
    drop_all(s, ended)
}

fn drop_all(s: &mut AppState, ended: Ended) -> News {
    let is_it = |of: &Named| ended(&of.path, Some(&of.sha256));
    let was_to_play = history::drop_cards(s, ended);
    stop_of(s, is_it);
    let was_open = forget_result(s, is_it);
    let had_tasks = turn::drop_tasks(s, is_it);
    // Last, as the next sound can start with it.
    let was_picked = listen::pass_by(s, ended);
    if was_open || had_tasks {
        News::Parts
    } else if was_to_play || was_picked {
        News::File
    } else {
        News::Nothing
    }
}

pub(super) fn card_of(s: &AppState, of: &Named) -> Option<u64> {
    s.speak.takes.iter().find(|take| of.names(take)).map(|take| take.id)
}

/// The file and the `sha256` of every result that the app has something of.
fn known(s: &AppState) -> Vec<(PathBuf, Option<String>)> {
    let cards = s.speak.takes.iter().map(|take| (take.path.clone(), take.sha256.clone()));
    let asked = s.parts.asked.iter().map(|asked| asked.of.clone());
    let tasks = turn::unfinished(s).filter_map(turn::result);
    let plays = s.playbar.now.iter().filter_map(|now| now.parts.as_ref()).map(Track::of).cloned();
    let named = asked.chain(s.parts.named()).chain(tasks).chain(s.parts.outbox.results().cloned()).chain(plays);
    cards.chain(named.map(|of| (of.path, Some(of.sha256)))).collect()
}

/// A page of Results shows by its `entries`, each with [`history::name_of`] its file, what the app has of results that
/// ended, and so does the disk when the newest ones are not among them.
pub(in crate::ui) fn listed(s: &mut AppState, entries: &HashMap<&OsStr, &OutputEntry>, older: bool) {
    let entry_of = |file: &Path| entries.get(history::name_of(file)).copied();
    let known = known(s);
    let (mut gone, mut replaced) = (HashSet::new(), HashSet::new());
    for (file, sha256) in &known {
        match (entry_of(file).map(|entry| &entry.sha256), sha256) {
            (Some(Some(now)), Some(before)) if now != before => _ = replaced.insert((file.as_path(), before.as_str())),
            (None, _) if !older && history::is_missing(s, file) => _ = gone.insert(file.as_path()),
            _ => {}
        }
    }
    let ended = |file: &Path, sha256: Option<&str>| {
        gone.contains(file) || sha256.is_some_and(|sha256| replaced.contains(&(file, sha256)))
    };
    let news = drop_with_news(s, &ended);
    say(s, news);
    // The user's own deletion closes them once it is done.
    let open = s.parts.named().filter(|of| !trash::deletes(s, &of.path));
    let has_no_record = |of: &Named| entry_of(&of.path).is_some_and(|entry| entry.sha256.is_none());
    if let Some(of) = open.filter(has_no_record) {
        shut_unrecorded(s, &of, &t("parts.no_record"));
    }
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::{EngineError, Event};
    use crate::i18n::Said;
    use crate::state::AppState;
    use crate::ui::history::tests::Data;
    use crate::ui::parts::tests::{
        answer, ask_to_delete, click, ready_with_two, redraw, refusal, rest, shown, toasts, with_parts, with_parts_of,
        write,
    };
    use crate::ui::parts::turn::tests::{asked, task_of};
    use crate::ui::parts::{self, Named, playing::tests::play};
    use crate::ui::playbar::{self, Source, Status};
    use crate::ui::queue::store::Folder;
    use crate::ui::queue::{self, Kind};
    use crate::ui::{CPU_HEAVY, history, shell, speak, trash};
    use rune::runtime::Runtime;
    use serde_json::{Value, json};
    use std::path::PathBuf;

    const DELETED: &str = "The result was deleted, so its parts are gone too.";
    const FILE_DELETED: &str = "That result's file was deleted, so it was removed from the list.";

    /// The parts of card 1 are open beside card 2, with an edit that was typed just now, and their task waits in a paused
    /// queue.
    fn open_with_a_task() -> Runtime<AppState> {
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        rt.state.queue.paused = true;
        let parts = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
        rt.state.queue.add_job(task_of("/o/a.wav", "a1", parts), 1.0);
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        rt
    }

    /// The engine tells that these results went.
    fn deleted(rt: &mut Runtime<AppState>, paths: &[&str]) {
        let data = json!({ "paths": paths });
        shell::engine_says(
            &mut rt.state,
            &EngineMsg::Event(Event { event: "outputs.deleted".into(), job: None, data }),
        );
        redraw(rt);
    }

    fn cards(rt: &Runtime<AppState>) -> Vec<u64> {
        rt.state.speak.takes.iter().map(|take| take.id).collect()
    }

    fn tasks(rt: &Runtime<AppState>) -> usize {
        rt.state.queue.items.iter().filter(|item| item.kind == Kind::Takes).count()
    }

    #[test]
    fn a_result_that_another_program_deleted_goes_with_all_that_the_app_has_of_its_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        deleted(&mut rt, &["/o/a.wav"]);
        assert_eq!((shown(&rt), tasks(&rt), cards(&rt)), ((0, true), 0, vec![2]));
        assert_eq!(toasts(&rt), [DELETED]);
        rest(&mut rt, 60.0);
        assert!(!asked(&rt.state).iter().any(|(method, _)| *method == "parts.note"));
    }

    #[test]
    fn the_parts_of_a_result_stay_open_when_another_program_deletes_another_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        deleted(&mut rt, &["/o/b.wav"]);
        assert_eq!((shown(&rt), tasks(&rt), cards(&rt), toasts(&rt)), ((3, false), 1, vec![1], vec![]));
    }

    #[test]
    fn the_app_says_once_that_results_with_parts_were_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        rt.state.queue.add_job(task_of("/o/b.wav", "b2", json!([{ "id": "b", "part": 1, "text": "Uno." }])), 1.0);
        deleted(&mut rt, &["/o/a.wav", "/o/b.wav"]);
        assert_eq!((tasks(&rt), toasts(&rt)), (0, vec![DELETED]));
    }

    #[test]
    fn the_user_does_not_hear_of_the_own_deletion_when_the_engine_tells_every_program() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        let id = ask_to_delete(&mut rt, 1);
        deleted(&mut rt, &["/o/a.wav"]);
        assert_eq!((shown(&rt), tasks(&rt)), ((0, true), 0));
        answer(&mut rt, id, Ok(json!({})));
        assert_eq!((cards(&rt), toasts(&rt)), (vec![2], vec![]));
    }

    #[test]
    fn the_sound_of_a_result_stops_when_another_program_deletes_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, stops) in [("/o/a.wav", true), ("/o/b.wav", false)] {
            let mut rt = open_with_a_task();
            let _made = play(&mut rt, "part-play2", "deleted-elsewhere.wav");
            deleted(&mut rt, &[path]);
            assert_eq!(rt.state.playbar.now.is_none(), stops, "{path}");
        }
    }

    #[test]
    fn the_card_of_a_result_stops_playing_when_another_program_deletes_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, stops) in [("/o/a.wav", true), ("/o/b.wav", false)] {
            for plays in ["/o/a.wav", "/data/tmp/play/a.wav"] {
                let mut rt = ready_with_two();
                rt.state.speak.takes[0].play = plays.into();
                let what = Said::key("speak.playbar_result");
                playbar::scene_now(&mut rt.state, plays, "Hello.", what, Source::Speak, Status::Playing, 1.0, 2.0);
                deleted(&mut rt, &[path]);
                assert_eq!(rt.state.playbar.now.is_none(), stops, "{plays}, {path}");
            }
        }
    }

    #[test]
    fn an_item_of_the_queue_stops_playing_when_another_program_deletes_its_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, stops) in [("/o/a.wav", true), ("/o/b.wav", false)] {
            let mut rt = ready_with_two();
            let made = queue::listen::tests::Made::new("deleted-in-the-queue.wav");
            let mut item = queue::listen::tests::item(9, queue::Status::Done);
            (item.path, item.play) = (Some("/o/a.wav".into()), Some(made.0.clone()));
            rt.state.queue.items.push(item);
            playbar::play_item(&mut rt.state, 9, &made.0, "Hello.".into()).unwrap();
            deleted(&mut rt, &[path]);
            assert_eq!(rt.state.playbar.now.is_none(), stops, "{path}");
        }
    }

    /// The turn of the task that waited has come. The id of its request.
    fn begin(rt: &mut Runtime<AppState>) -> u64 {
        rest(rt, 1.0);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rt.state.queue.paused = false;
        rest(rt, 0.0);
        queue::save_to(&mut rt.state, &Folder::new("lost-as-it-begins"));
        asked(&rt.state).iter().rposition(|(method, _)| *method == "parts.make").expect("the task") as u64 + 1
    }

    #[test]
    fn the_card_of_a_result_leaves_when_its_task_finds_it_gone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        let task = begin(&mut rt);
        answer(&mut rt, task, refusal("not_found", Some("result_gone")));
        assert_eq!((shown(&rt), tasks(&rt), cards(&rt), toasts(&rt)), ((0, true), 0, vec![2], vec![DELETED]));
    }

    #[test]
    fn the_user_does_not_hear_of_a_task_that_finds_the_result_gone_while_it_is_being_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        let task = begin(&mut rt);
        let deletion = ask_to_delete(&mut rt, 1);
        answer(&mut rt, task, refusal("not_found", Some("result_gone")));
        answer(&mut rt, deletion, Ok(json!({})));
        assert_eq!((shown(&rt), tasks(&rt), cards(&rt), toasts(&rt)), ((0, true), 0, vec![2], vec![]));
    }

    /// The parts of the result in `data` are open.
    fn open_in(data: &Data) -> Runtime<AppState> {
        let mut rt = ready_with_two();
        rt.state.shell.data_dir = data.0.clone();
        rt.state.speak.takes[0].path = data.result().to_path_buf();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts_of(data.result().to_str().unwrap(), "a1"));
        rt
    }

    /// Results are asked for anew, and the engine lists this of the open one, or nothing.
    fn refreshed(rt: &mut Runtime<AppState>, data: &Data, listed: Option<Value>) {
        let entry = |sha256| {
            let path = data.result().to_path_buf();
            let entry =
                json!({ "id": "a", "kind": "speak", "path": path, "text": "Hello.", "created": 1.0, "sha256": sha256 });
            serde_json::from_value(entry).unwrap()
        };
        let page = listed.map(entry).into_iter().collect();
        shell::with_files(&mut rt.state, |s| history::scene_page(s, trash::Kind::Speak, page, false));
        redraw(rt);
    }

    const NO_RECORD: &str = "The parts were closed. Mimvox has no record of how this file was made.";

    #[test]
    fn a_refresh_closes_the_parts_of_a_result_that_is_not_there_anymore() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&Data);
        let no_file: Change = |data| data.result().remove_file().unwrap();
        for (what, change, listed, says) in [
            ("nothing changed", (|_| ()) as Change, Some(json!("a1")), None),
            ("it is not in the page", |_| (), None, None),
            ("its file is gone", no_file, None, Some(DELETED)),
            ("its record is gone", |_| (), Some(json!(null)), Some(NO_RECORD)),
            ("another one has its name", |_| (), Some(json!("z9")), Some(DELETED)),
            ("the drive may be away", |data| data.outputs().remove_dir_all().unwrap(), None, None),
        ] {
            for has_card in [true, false] {
                let data = Data::new("lost-refresh");
                data.outputs().join("b.wav").write("").unwrap();
                let mut rt = open_in(&data);
                if !has_card {
                    rt.state.speak.takes.remove(0);
                }
                change(&data);
                refreshed(&mut rt, &data, listed.clone());
                assert_eq!(shown(&rt).1, says.is_some(), "{what}, a card: {has_card}");
                assert_eq!(toasts(&rt), says.into_iter().collect::<Vec<_>>(), "{what}, a card: {has_card}");
            }
        }
    }

    #[test]
    fn the_sound_of_a_result_stops_when_a_refresh_finds_its_file_gone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-refresh-sound");
        data.outputs().join("b.wav").write("").unwrap();
        let mut rt = open_in(&data);
        let _made = play(&mut rt, "part-play2", "gone-since.wav");
        data.result().remove_file().unwrap();
        refreshed(&mut rt, &data, None);
        assert!(rt.state.playbar.now.is_none());
    }

    #[test]
    fn the_app_says_nothing_of_a_refresh_while_the_user_deletes_the_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-refresh-own");
        data.outputs().join("b.wav").write("").unwrap();
        let mut rt = open_in(&data);
        ask_to_delete(&mut rt, 1);
        data.result().remove_file().unwrap();
        refreshed(&mut rt, &data, None);
        assert_eq!(toasts(&rt), Vec::<&str>::new());
    }

    #[test]
    fn the_app_says_that_a_result_was_deleted_whose_parts_are_about_to_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        deleted(&mut rt, &["/o/a.wav"]);
        assert_eq!(toasts(&rt), [DELETED]);
        answer(&mut rt, 1, with_parts(3));
        assert_eq!(shown(&rt), (0, true));
    }

    #[test]
    fn a_card_without_parts_leaves_in_silence_when_another_program_deletes_its_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        deleted(&mut rt, &["/o/a.wav"]);
        assert_eq!((cards(&rt), toasts(&rt)), (vec![2], vec![]));
    }

    /// What the app has of the first result: its parts and its tasks, its card, its sound, and whether its changes wait.
    fn has(rt: &Runtime<AppState>) -> (usize, usize, bool, bool, bool) {
        let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
        let card = rt.state.speak.takes.iter().any(|take| take.path == of.path);
        (shown(rt).0, tasks(rt), card, rt.state.playbar.now.is_some(), !rt.state.parts.outbox.changes(&of).is_empty())
    }

    fn last(rt: &Runtime<AppState>, method: &str) -> u64 {
        asked(&rt.state).iter().rposition(|(asked, _)| *asked == method).expect("a request") as u64 + 1
    }

    /// The user does something with the result. The id of the request for it.
    type Act = fn(&mut Runtime<AppState>) -> u64;
    const ACTS: [(&str, Act); 5] = [
        ("noting", |rt| {
            rest(rt, 1.0);
            last(rt, "parts.note")
        }),
        ("noting, closed", |rt| {
            click(rt, "parts-back");
            rest(rt, 0.0);
            last(rt, "parts.note")
        }),
        ("playing", |rt| {
            click(rt, "part-play3");
            last(rt, "parts.play")
        }),
        ("opening", |rt| {
            click(rt, "parts-back");
            click(rt, "parts1");
            last(rt, "parts.open")
        }),
        ("making", begin),
    ];

    #[test]
    fn whatever_the_app_asked_when_the_engine_finds_a_result_lost_all_that_it_has_of_it_goes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for reason in ["result_gone", "result_changed"] {
            for (act, ask) in ACTS {
                let mut rt = open_with_a_task();
                let _made = play(&mut rt, "part-play2", "lost-by-an-answer.wav");
                let id = ask(&mut rt);
                assert_eq!((has(&rt).1, has(&rt).2, has(&rt).3), (1, true, true), "{act}");
                answer(&mut rt, id, refusal("not_found", Some(reason)));
                assert_eq!(has(&rt), (0, 0, false, false, false), "{act}: {reason}");
                assert_eq!(toasts(&rt).len(), 1, "{act}: {reason}: {:?}", toasts(&rt));
                deleted(&mut rt, &["/o/a.wav"]);
                rest(&mut rt, 0.0);
                assert_eq!(toasts(&rt).len(), 1, "{act}: {reason}: {:?}", toasts(&rt));
                assert_eq!(cards(&rt), [2]);
            }
        }
    }

    #[test]
    fn the_user_hears_nothing_of_an_answer_that_comes_after_the_deletion() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for by_user in [true, false] {
            for (act, ask) in ACTS {
                let mut rt = open_with_a_task();
                let id = ask(&mut rt);
                if by_user {
                    let deletion = ask_to_delete(&mut rt, 1);
                    deleted(&mut rt, &["/o/a.wav"]);
                    answer(&mut rt, deletion, Ok(json!({})));
                } else {
                    deleted(&mut rt, &["/o/a.wav"]);
                }
                let says = if by_user { vec![] } else { vec![DELETED] };
                assert_eq!(toasts(&rt), says, "{act}, by the user: {by_user}");
                answer(&mut rt, id, refusal("not_found", Some("result_gone")));
                assert_eq!(toasts(&rt), says, "{act}, by the user: {by_user}");
            }
        }
    }

    /// The user pressed another button before the engine answered the first one.
    #[test]
    fn an_answer_about_a_sound_that_is_not_to_play_anymore_counts_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        click(&mut rt, "part-play2");
        let first = last(&rt, "parts.play");
        click(&mut rt, "part-play3");
        answer(&mut rt, first, refusal("not_found", Some("result_gone")));
        assert_eq!((has(&rt).0, has(&rt).1, toasts(&rt)), (0, 0, vec![DELETED]));
    }

    #[test]
    fn a_refresh_ends_a_result_whose_parts_are_closed_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (what, listed) in [("its file is gone", None), ("another one has its name", Some(json!("z9")))] {
            for has_card in [true, false] {
                let data = Data::new("lost-refresh-closed");
                data.outputs().join("b.wav").write("").unwrap();
                let mut rt = open_in(&data);
                rt.state.queue.paused = true;
                let path = data.result();
                let parts = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
                rt.state.queue.add_job(task_of(path.to_str().unwrap(), "a1", parts), 1.0);
                let _made = play(&mut rt, "part-play2", "lost-by-a-refresh.wav");
                click(&mut rt, "parts-back");
                if !has_card {
                    rt.state.speak.takes.remove(0);
                }
                if listed.is_none() {
                    data.result().remove_file().unwrap();
                }
                refreshed(&mut rt, &data, listed.clone());
                let left = (tasks(&rt), rt.state.playbar.now.is_some(), toasts(&rt));
                assert_eq!(left, (0, false, vec![DELETED]), "{what}, a card: {has_card}");
                assert!(!rt.state.speak.takes.iter().any(|take| take.sha256.as_deref() == Some("a1")));
            }
        }
    }

    /// A result lost its record, and a refresh took the `sha256` off its card. Its task waits.
    fn without_a_sha256() -> Runtime<AppState> {
        let mut rt = open_with_a_task();
        click(&mut rt, "parts-back");
        rt.state.speak.takes[0].sha256 = None;
        redraw(&mut rt);
        rt
    }

    #[test]
    fn the_task_goes_with_a_result_that_the_user_deletes_without_a_record() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = without_a_sha256();
        let deletion = ask_to_delete(&mut rt, 1);
        deleted(&mut rt, &["/o/a.wav"]);
        answer(&mut rt, deletion, Ok(json!({})));
        assert_eq!((tasks(&rt), cards(&rt), toasts(&rt)), (0, vec![2], vec![]));
    }

    /// The sound went, and the system refused to delete the record.
    #[test]
    fn a_result_goes_also_when_the_deletion_by_the_user_fails_after_its_file() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for mut rt in [open_with_a_task(), without_a_sha256()] {
            let deletion = ask_to_delete(&mut rt, 1);
            deleted(&mut rt, &["/o/a.wav"]);
            answer(&mut rt, deletion, refusal("internal", None));
            assert_eq!((shown(&rt), tasks(&rt), cards(&rt), toasts(&rt)), ((0, true), 0, vec![2], vec!["Why."]));
        }
    }

    /// The card of a compressed result that has no sound to play yet, and another one, both with files.
    fn compressed(data: &Data) -> Runtime<AppState> {
        data.outputs().join("b.wav").write("").unwrap();
        let mut rt = ready_with_two();
        rt.state.shell.data_dir = data.0.clone();
        let card = &mut rt.state.speak.takes[0];
        (card.path, card.play) = (data.result().to_path_buf(), PathBuf::new());
        redraw(&mut rt);
        rt
    }

    #[test]
    fn the_user_hears_once_of_a_result_that_goes_before_it_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (by_user, says) in [(true, vec![]), (false, vec![FILE_DELETED])] {
            let data = Data::new("lost-before-it-plays");
            let mut rt = compressed(&data);
            speak::toggle_take(&mut rt.state, 1);
            let play = last(&rt, "outputs.play");
            let deletion = by_user.then(|| ask_to_delete(&mut rt, 1));
            data.result().remove_file().unwrap();
            deleted(&mut rt, &[data.result().to_str().unwrap()]);
            if let Some(deletion) = deletion {
                answer(&mut rt, deletion, Ok(json!({})));
            }
            answer(&mut rt, play, refusal("not_found", None));
            assert_eq!((cards(&rt), toasts(&rt)), (vec![2], says), "by the user: {by_user}");
        }
    }

    #[test]
    fn the_user_hears_of_a_result_that_a_refresh_finds_gone_before_it_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-before-it-plays-refresh");
        let mut rt = compressed(&data);
        speak::toggle_take(&mut rt.state, 1);
        data.result().remove_file().unwrap();
        refreshed(&mut rt, &data, None);
        assert_eq!(toasts(&rt), [FILE_DELETED]);
    }

    #[test]
    fn the_task_of_a_result_goes_when_its_card_finds_no_file_to_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-as-it-plays");
        let mut rt = compressed(&data);
        rt.state.queue.paused = true;
        let parts = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
        rt.state.queue.add_job(task_of(data.result().to_str().unwrap(), "a1", parts), 1.0);
        speak::toggle_take(&mut rt.state, 1);
        data.result().remove_file().unwrap();
        let play = last(&rt, "outputs.play");
        answer(&mut rt, play, refusal("not_found", None));
        assert_eq!((tasks(&rt), cards(&rt), toasts(&rt)), (0, vec![2], vec![DELETED]));
    }

    /// The id of the request for Speak's results.
    fn ask_for_results(rt: &mut Runtime<AppState>) -> u64 {
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        history::ask_lists(&mut rt.state);
        let asked = asked(&rt.state);
        asked.iter().rposition(|(_, params)| params["kind"] == "speak").expect("a request") as u64 + 1
    }

    /// The page can be from before the deletion.
    #[test]
    fn a_page_that_was_asked_for_before_a_deletion_does_not_bring_the_card_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type End = fn(&mut Runtime<AppState>);
        let ends: [(&str, End); 3] = [
            ("another program", |rt| deleted(rt, &["/o/a.wav"])),
            ("the user", |rt| {
                let deletion = ask_to_delete(rt, 1);
                answer(rt, deletion, Ok(json!({})));
            }),
            ("an answer", |rt| {
                click(rt, "parts1");
                let id = last(rt, "parts.open");
                answer(rt, id, refusal("not_found", Some("result_gone")));
            }),
        ];
        let page = || {
            let entry = |id: &str, sha256: &str| {
                json!({ "id": id, "kind": "speak", "path": format!("/o/{id}.wav"), "text": "Hello.", "created": 1.0,
                    "sha256": sha256, "parts": "ok" })
            };
            Ok(json!({ "results": [entry("a", "a1"), entry("b", "b2")], "more": false }))
        };
        for (what, end) in ends {
            let mut rt = ready_with_two();
            let list = ask_for_results(&mut rt);
            end(&mut rt);
            answer(&mut rt, list, page());
            assert_eq!(cards(&rt), [2], "{what}");
            let list = ask_for_results(&mut rt);
            answer(&mut rt, list, page());
            assert_eq!(cards(&rt).len(), 2, "{what}: a later page is right");
        }
    }

    #[test]
    fn the_results_are_asked_for_again_when_another_one_has_the_place_of_a_card() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (reason, asks_again) in [("result_changed", true), ("result_gone", false)] {
            let mut rt = open_with_a_task();
            let list = ask_for_results(&mut rt);
            click(&mut rt, "part-play2");
            let id = last(&rt, "parts.play");
            answer(&mut rt, id, refusal("bad_request", Some(reason)));
            let before = asked(&rt.state).len();
            history::ask_lists(&mut rt.state);
            assert_eq!(asked(&rt.state).len() > before, asks_again, "{reason}");
            assert!(list < id);
        }
    }

    const CLOSED: &str = "The parts were closed. Why.";

    fn no_record() -> Result<Value, EngineError> {
        refusal("bad_request", Some("no_record"))
    }

    #[test]
    fn the_parts_of_a_result_without_a_record_close_when_the_engine_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (act, ask) in ACTS.into_iter().filter(|(act, _)| ["noting", "playing", "making"].contains(act)) {
            let mut rt = open_with_a_task();
            let id = ask(&mut rt);
            answer(&mut rt, id, no_record());
            assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![CLOSED]), "{act}");
            let task = rt.state.queue.items.iter().find(|item| item.kind == Kind::Takes).expect("the task");
            let fails = if act == "making" { queue::Status::Failed } else { queue::Status::Waiting };
            assert_eq!((task.status, cards(&rt)), (fails, vec![1, 2]), "{act}");
        }
    }

    #[test]
    fn the_changes_of_a_result_without_a_record_go_whatever_the_app_asked() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (act, ask) in ACTS {
            let mut rt = open_with_a_task();
            let id = ask(&mut rt);
            if shown(&rt).0 > 0 {
                write(&mut rt, "Eins.");
            }
            answer(&mut rt, id, no_record());
            assert!(!has(&rt).4, "{act}");
            let notes = asked(&rt.state).iter().filter(|(method, _)| *method == "parts.note").count();
            rest(&mut rt, 60.0);
            assert_eq!(asked(&rt.state).iter().filter(|(method, _)| *method == "parts.note").count(), notes, "{act}");
        }
    }

    #[test]
    fn the_app_says_nothing_of_the_changes_of_a_result_without_a_record_whose_parts_are_closed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        click(&mut rt, "parts-back");
        rest(&mut rt, 0.0);
        let id = last(&rt, "parts.note");
        click(&mut rt, "parts2");
        let other = last(&rt, "parts.open");
        answer(&mut rt, other, with_parts_of("/o/b.wav", "b2"));
        answer(&mut rt, id, no_record());
        assert_eq!((shown(&rt), toasts(&rt), cards(&rt)), ((2, false), vec![], vec![1, 2]));
    }

    /// The engine was asked for all of it before the first answer.
    #[test]
    fn the_user_hears_once_that_a_result_has_no_record_however_many_answers_say_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for order in [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]] {
            let mut rt = open_with_a_task();
            let task = begin(&mut rt);
            write(&mut rt, "Eins.");
            rest(&mut rt, 1.0);
            click(&mut rt, "part-play3");
            let ids = [task, last(&rt, "parts.note"), last(&rt, "parts.play")];
            for which in order {
                answer(&mut rt, ids[which], no_record());
            }
            assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![CLOSED]), "{order:?}");
            let task = rt.state.queue.items.iter().find(|item| item.kind == Kind::Takes).expect("the task");
            assert_eq!((task.status, task.error.as_deref()), (queue::Status::Failed, Some("Why.")), "{order:?}");
        }
    }

    /// The task was cut off too often, and the engine is asked what it made of it.
    #[test]
    fn the_user_hears_once_that_a_result_has_no_record_when_a_change_finds_it_before_the_check_of_a_task() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with_a_task();
        rt.state.queue.items.iter_mut().for_each(|item| item.starts = queue::MAX_STARTS);
        rt.state.queue.paused = false;
        rest(&mut rt, 1.0);
        let (note, check) = (last(&rt, "parts.note"), last(&rt, "parts.open"));
        assert!(check > 1, "the task is not checked");
        for id in [note, check] {
            answer(&mut rt, id, no_record());
        }
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![CLOSED]));
        assert_eq!(rt.state.queue.items[0].status, queue::Status::Failed);
    }

    #[test]
    fn the_user_hears_once_that_a_result_has_no_record_when_a_refresh_finds_it_while_its_task_is_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-record-task");
        let mut rt = open_in(&data);
        let parts = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
        rt.state.queue.paused = true;
        rt.state.queue.add_job(task_of(data.result().to_str().unwrap(), "a1", parts), 1.0);
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        let task = begin(&mut rt);
        refreshed(&mut rt, &data, Some(json!(null)));
        answer(&mut rt, task, no_record());
        assert_eq!((rt.state.queue.items[0].status, toasts(&rt)), (queue::Status::Failed, vec![NO_RECORD]));
    }

    #[test]
    fn the_changes_go_in_silence_after_a_refresh_closed_the_parts_of_a_result_without_a_record() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-record-edit");
        let mut rt = open_in(&data);
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        refreshed(&mut rt, &data, Some(json!(null)));
        rest(&mut rt, 0.0);
        let id = last(&rt, "parts.note");
        answer(&mut rt, id, no_record());
        assert_eq!((toasts(&rt), rt.state.parts.outbox.results().count()), (vec![NO_RECORD], 0));
    }

    #[test]
    fn another_result_opens_that_the_user_asked_for_before_the_parts_closed_without_a_record() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("lost-record-other");
        let second = data.outputs().join("b.wav");
        second.write("").unwrap();
        let mut rt = open_in(&data);
        rt.state.speak.takes[1].path = second.to_path_buf();
        click(&mut rt, "parts2");
        let other = last(&rt, "parts.open");
        refreshed(&mut rt, &data, Some(json!(null)));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![NO_RECORD]));
        answer(&mut rt, other, with_parts_of(second.to_str().unwrap(), "b2"));
        assert_eq!(shown(&rt), (2, false));
    }
}
