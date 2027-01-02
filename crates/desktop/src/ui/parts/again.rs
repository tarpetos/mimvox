//! Make again: what the user sends to the queue.

use super::origin::{self, Press};
use super::turn::{self, MAKE, Notes, Sent};
use super::{lock, notice, save};
use crate::engine::protocol::{OpenedParts, PartsRecord, Quality};
use crate::i18n::{t, tn};
use crate::state::AppState;
use crate::ui::components::{Button, icons};
use crate::ui::queue::jobs::{Made, NewJob};
use crate::ui::queue::{self, Kind, QueueState};
use crate::ui::theme::Palette;
use crate::ui::{history, normox, speak};
use rune::El;
use serde_json::json;

/// Make again in the open part. Returns what takes the focus, as [`origin::goes_on`].
pub(in crate::ui) fn press(s: &mut AppState) -> Option<String> {
    let press = Press::in_the_open_part(s);
    pressed(s, press)
}

/// Make again at the bottom, for the selected parts.
fn press_selected(s: &mut AppState) -> Option<String> {
    super::hand_in(s);
    let press = Press::at_the_bottom(s);
    pressed(s, press)
}

fn pressed(s: &mut AppState, press: Press) -> Option<String> {
    if origin::asks(s, &press) { None } else { origin::goes_on(s, press) }
}

pub(super) fn ask_for(s: &mut AppState, parts: impl IntoIterator<Item = usize>) {
    if !s.parts.text.normox.waits() {
        s.parts.asked_for.clear();
    }
    s.parts.asked_for.extend(parts);
    go_on(s);
}

/// All that was asked for waits until Normox has read what was just typed in the open part, if that is among it.
pub(in crate::ui) fn go_on(s: &mut AppState) {
    let open = s.parts.part.is_some_and(|part| s.parts.asked_for.contains(&part));
    if !(open && normox::first_of_part(s)) {
        send(s);
    }
}

/// The parts that were asked for, as their texts are now, join the task of their result that waits, or a new one goes to
/// the end of the queue.
pub(super) fn send(s: &mut AppState) {
    super::hand_in(s);
    let (locked, asked_for) = (lock::all(s), std::mem::take(&mut s.parts.asked_for));
    if notice::why_not(s).is_some() || save::is_on(s) {
        return;
    }
    // The engine answers an id that it knows with the take it made for it.
    let sent = |part| Some(Sent { id: mimvox_api::token::generate(), part, says: s.parts.to_say(part)? });
    let parts: Vec<Sent> = asked_for.into_iter().filter(|part| !locked.contains(part)).filter_map(sent).collect();
    let Some(of) = s.parts.named().filter(|_| !parts.is_empty()) else { return };
    let waits = queue::waits_turn(s);
    if !turn::join(s, &of, &parts) {
        let Some(task) = new_job(s, &parts) else { return };
        s.queue.add_job(task, history::now_unix());
    }
    for Sent { part, says, .. } in parts {
        s.parts.is_sent(part, &says);
    }
    if waits {
        queue::say_added(s);
    }
}

/// A task for these parts, which is being made.
pub(super) fn demo(s: &mut AppState, parts: &[usize]) {
    ask_for(s, parts.iter().copied());
    if let Some(task) = s.queue.items.last().map(|item| item.id) {
        s.queue.started(task);
    }
}

pub(super) fn demo_ended(s: &mut AppState) {
    type End = fn(&mut QueueState, u64);
    let ends: [(&[usize], End); 3] = [
        (&[2, 6], |queue, id| queue.job_done(id, Made { elapsed_s: 14.0, ..Made::default() })),
        (&[9, 10, 11, 15], QueueState::stopped),
        (&[14], |queue, id| queue.failed(id, t("speak.generation_failed"))),
    ];
    for (parts, end) in ends {
        demo(s, parts);
        if let Some(id) = s.queue.running() {
            end(&mut s.queue, id);
        }
    }
}

pub(super) fn button(s: &AppState, p: Palette) -> El {
    let selected = s.parts.selection.all().len();
    let line = if selected == 0 { t("parts.make_again") } else { tn("parts.again_selected", selected as u64, &[]) };
    notice::make_again(s, Button::new(line).icon(&icons::REFRESH), selected == 0 || save::is_on(s))
        .key("parts-again")
        .on_press_tx(|s, tx| {
            if let Some(next) = press_selected(s) {
                tx.focus_when_shown(next, tx.by_keys());
            }
        })
        .build(p)
}

fn new_job(s: &AppState, parts: &[Sent]) -> Option<NewJob> {
    let OpenedParts { path, sha256, record, .. } = s.parts.open.as_ref()?;
    let text: String = record.segments.iter().map(|segment| segment.original.as_str()).collect();
    let notes = Notes {
        name: path.file_name()?.to_string_lossy().into_owned(),
        sha256: sha256.clone(),
        parts: parts.iter().map(|part| part.part).collect(),
        ..Notes::default()
    };
    Some(NewJob {
        kind: Kind::Takes,
        title: speak::one_line(&text),
        voice_id: record.voice_id.clone().unwrap_or_default(),
        voice: record.voice_name.clone().unwrap_or_default(),
        lang: record.language.clone(),
        preset: preset(s, record),
        method: MAKE,
        params: json!({ "path": path, "sha256": sha256, "parts": parts }),
        source: Some(path.clone()),
        about: json!(notes),
        chapters: None,
    })
}

/// As [`book::preset`] names what Speak makes with these settings: it is measured there.
fn preset(s: &AppState, record: &PartsRecord) -> String {
    let quality = if record.settings.quality.as_deref() == Some("fast") { Quality::Fast } else { Quality::Best };
    let voice = s.shell.voices.iter().find(|voice| record.voice_id.as_ref() == Some(&voice.id));
    let voice = voice.map_or(String::new(), |v| format!("{}{}", v.id, if v.trained { "+rvc" } else { "" }));
    format!("speak {} {quality:?} {voice} {} 1", record.settings.model, record.language)
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::Quality;
    use crate::i18n::tf;
    use crate::state::AppState;
    use crate::ui::parts::tests::{
        answer as answer_parts, answer_in_words, ask_to_delete, click, focused, node, opened, press_in_one_frame,
        ready, ready_with_two, redraw, rest, second_changed, tab_to, three_parts, type_key, with_parts_of, with_state,
        with_takes_of_the_second, write,
    };
    use crate::ui::parts::turn::MAKE;
    use crate::ui::parts::turn::tests::{asked, selected, toasts};
    use crate::ui::parts::{self, turn};
    use crate::ui::queue::listen::tests::{app, new};
    use crate::ui::queue::store::Folder;
    use crate::ui::queue::view::{demo_job, where_it_waits};
    use crate::ui::queue::{self, Item, Kind, Status};
    use crate::ui::{CPU_HEAVY, book, shell, speak};
    use mimvox_api::LineState;
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};
    use std::path::Path;

    /// The user presses Make again in this part, which is open.
    fn press_again(rt: &mut Runtime<AppState>, part: usize) {
        click(rt, &format!("part-again{part}"));
    }

    /// What the tasks in the queue make, without the ids.
    fn tasks(rt: &Runtime<AppState>) -> Vec<Value> {
        let without_ids = |mut parts: Value| {
            parts.as_array_mut().unwrap().iter_mut().for_each(|part| _ = part.as_object_mut().unwrap().remove("id"));
            parts
        };
        let takes = rt.state.queue.items.iter().filter(|item| item.kind == Kind::Takes);
        takes.map(|item| without_ids(item.params["parts"].clone())).collect()
    }

    #[test]
    fn make_again_stands_at_the_end_of_the_tools_of_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rt.settle_all();
        redraw(&mut rt);
        let button = node(&rt, "part-again2").expect("the button");
        assert_eq!((&button["role"], &button["name"]), (&json!("button"), &json!("Make again, part 2")));
        let all = rt.elements();
        let [row, text, marks, again] = ["part2", "part-text", "speak-marks", "part-again2"]
            .map(|key| all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect);
        assert!(again[0] > marks[0] + marks[2] && again[1] >= text[1] + text[3], "{text:?}, {marks:?}, {again:?}");
        assert_eq!((row[0] + row[2] - again[0] - again[2]).round(), 12.0, "at the end of the line");
        assert!(all.iter().any(|e| e.text.as_deref() == Some("Make again")));
        assert_eq!([1, 3].map(|part| node(&rt, &format!("part-again{part}")).is_some()), [false, false]);
    }

    #[test]
    fn make_again_puts_a_task_for_the_open_part_into_the_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        press_again(&mut rt, 2);
        let [item] = rt.state.queue.items.as_slice() else { panic!("{} items", rt.state.queue.items.len()) };
        let id = item.params["parts"][0]["id"].as_str().expect("an id");
        assert_eq!(
            item.params,
            json!({ "path": "/o/a.wav", "sha256": "a1", "parts": [{ "id": id, "part": 2, "text": "Dos." }] })
        );
        assert_eq!((item.kind, item.text.as_str(), item.lang.as_str()), (Kind::Takes, "One.Two.Three.", "en"));
        let job = item.job.as_ref().unwrap();
        assert_eq!((job.method, job.source.as_deref()), (MAKE, Some(Path::new("/o/a.wav"))));
        let notes = job.about.read::<turn::Notes>();
        assert_eq!((notes.name.as_str(), notes.sha256.as_str(), &notes.parts), ("a.wav", "a1", &vec![2]));
    }

    #[test]
    fn make_again_pressed_right_after_another_part_opened_sends_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        press_in_one_frame(&mut rt, ["part-open1", "part-again2"]);
        assert_eq!((rt.state.parts.part, tasks(&rt)), (Some(1), vec![]));
    }

    #[test]
    fn a_part_is_sent_without_the_white_space_around_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        write(&mut rt, "\n Dos.\n\nTres. ");
        press_again(&mut rt, 2);
        assert_eq!(tasks(&rt), [json!([{ "part": 2, "text": "Dos.\n\nTres." }])]);
    }

    #[test]
    fn an_emptied_part_is_sent_with_what_its_chosen_take_says() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let words = json!([{ "text": "zwei", "was": "2" }, { "text": "." }]);
        for (chosen, says) in [
            (None, json!([{ "part": 2, "text": "Two." }])),
            (Some(2), json!([{ "part": 2, "text": "Dos." }])),
            (Some(3), json!([{ "part": 2, "text": "2.", "pieces": words }])),
        ] {
            for emptied in ["", " \n"] {
                let mut rt = with_takes_of_the_second(chosen);
                click(&mut rt, "part-open2");
                write(&mut rt, emptied);
                press_again(&mut rt, 2);
                assert_eq!(tasks(&rt), std::slice::from_ref(&says), "{chosen:?} {emptied:?}");
            }
        }
    }

    #[test]
    fn a_part_is_sent_with_the_words_that_are_said_for_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let words = json!([{ "text": "zwei", "was": "2" }, { "text": "." }]);
        let mut rt = ready();
        click(&mut rt, "parts1");
        answer_parts(&mut rt, 1, with_state(json!([{ "part": 2, "edit": { "text": "2.", "pieces": words } }])));
        click(&mut rt, "part-open2");
        press_again(&mut rt, 2);
        assert_eq!(tasks(&rt), [json!([{ "part": 2, "text": "2.", "pieces": words }])]);
    }

    #[test]
    fn a_part_without_a_change_is_sent_as_it_was_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        click(&mut rt, "part-open3");
        press_again(&mut rt, 3);
        assert_eq!(tasks(&rt), [json!([{ "part": 3, "text": "Three." }])]);
    }

    #[test]
    fn the_same_part_has_another_id_the_next_time() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        let ids = [(); 2].map(|()| {
            press_again(&mut rt, 2);
            let task = rt.state.queue.items.pop().expect("a task");
            redraw(&mut rt);
            task.params["parts"][0]["id"].as_str().expect("an id").to_owned()
        });
        assert_ne!(ids[0], ids[1]);
    }

    /// The user makes a part again whose row is closed.
    fn send(rt: &mut Runtime<AppState>, part: usize) {
        click(rt, &format!("part-open{part}"));
        press_again(rt, part);
    }

    /// The task for part 1 waits, saved in this folder, as the queue is paused.
    fn first_waits(folder: &Folder) -> Runtime<AppState> {
        let mut rt = three_parts();
        rt.state.queue.paused = true;
        send(&mut rt, 1);
        queue::save_to(&mut rt.state, folder);
        rt
    }

    #[test]
    fn parts_join_a_task_of_their_result_that_waits() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = first_waits(&Folder::new("takes-join"));
        let first = rt.state.queue.items[0].params["parts"][0].clone();
        for part in ["part-select3", "part-select2", "parts-again"] {
            click(&mut rt, part);
        }
        let says = |part: usize, text: &str| json!({ "part": part, "text": text });
        assert_eq!(tasks(&rt), [json!([says(1, "One."), says(2, "Two."), says(3, "Three.")])]);
        let item = &rt.state.queue.items[0];
        assert_eq!(item.params["parts"][0], first, "with its id");
        let ids: Vec<&str> = (0..3).map(|n| item.params["parts"][n]["id"].as_str().expect("an id")).collect();
        assert!(ids[0] != ids[1] && ids[1] != ids[2]);
        assert_eq!(item.job.as_ref().unwrap().about.read::<turn::Notes>().parts, [1, 2, 3]);
        assert_eq!(selected(&rt.state), Vec::<usize>::new());
    }

    #[test]
    fn a_task_that_others_join_keeps_its_place_among_the_jobs_of_other_programs() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = first_waits(&Folder::new("takes-join-place"));
        rt.state.queue.items[0].added = 2.0;
        let job = |id: &str, added| demo_job(id, "tts.generate", "From a script.", added, LineState::Waiting);
        rt.state.api.line = vec![job("queue-1", 1.0), job("queue-2", 3.0)];
        queue::add(&mut rt.state, new("a text"));
        let place = |rt: &Runtime<AppState>| {
            let item = rt.state.queue.items.iter().find(|item| item.kind == Kind::Takes).unwrap();
            (item.id, item.added, where_it_waits(&rt.state, item.id))
        };
        let before = place(&rt);
        assert!(before.2.starts_with(&tf("queue.in_line", &[("n", &1)])), "{before:?}");
        send(&mut rt, 3);
        assert_eq!((tasks(&rt).len(), place(&rt)), (1, before));
    }

    #[test]
    fn a_task_that_others_joined_is_sent_once_the_file_has_it_with_them() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("takes-join-saved");
        let mut rt = first_waits(&folder);
        send(&mut rt, 3);
        rt.state.queue.paused = false;
        assert!(queue::pump(&mut rt.state));
        queue::save_to(&mut rt.state, &folder);
        let (method, params) = *asked(&rt.state).last().unwrap();
        assert_eq!((method, params["parts"].as_array().unwrap().len()), (MAKE, 2));
    }

    #[test]
    fn parts_do_not_join_a_task_whose_request_is_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = first_waits(&Folder::new("takes-join-late"));
        rt.state.queue.paused = false;
        assert!(queue::pump(&mut rt.state));
        for part in [2, 3] {
            send(&mut rt, part);
        }
        let says = |part: usize, text: &str| json!({ "part": part, "text": text });
        assert_eq!(tasks(&rt), [json!([says(1, "One.")]), json!([says(2, "Two."), says(3, "Three.")])]);
    }

    #[test]
    fn parts_join_no_task_that_was_begun_or_is_of_another_result_or_mode() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&mut Item);
        let changes: [(&str, Change); 6] = [
            ("stopped", |item| item.status = Status::Stopped),
            ("interrupted", |item| item.starts = 1),
            ("begun, and put back when the memory ran out", |item| {
                item.job.as_mut().unwrap().about = json!({ "name": "a.wav", "sha256": "a1", "parts": [1, 2] }).into();
            }),
            ("another file", |item| item.job.as_mut().unwrap().source = Some("/o/b.wav".into())),
            ("another mode", |item| item.commercial = !item.commercial),
            ("a text", |item| item.kind = Kind::Speak),
        ];
        for (what, change) in changes {
            let mut rt = first_waits(&Folder::new("takes-join-not"));
            change(&mut rt.state.queue.items[0]);
            send(&mut rt, 3);
            assert_eq!(rt.state.queue.items.len(), 2, "{what}");
        }
    }

    #[test]
    fn a_made_part_of_a_task_that_the_app_cut_off_is_sent_as_a_task_of_its_own_while_the_rest_is_locked() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("takes-cut-off-again");
        let mut last = first_waits(&folder);
        send(&mut last, 2);
        last.state.queue.paused = false;
        assert!(queue::pump(&mut last.state));
        queue::save_to(&mut last.state, &folder);
        turn::tests::first_made(&mut last.state);
        last.state.queue.paused = true;
        queue::save_to(&mut last.state, &folder);
        let mut rt = three_parts();
        assert!(rt.state.queue.follow(&folder.dir(), || Some(folder.path())));
        assert!(rt.state.queue.paused);
        assert_eq!(parts::lock::all(&rt.state), [2].into());
        send(&mut rt, 1);
        let says = |part: usize, text: &str| json!([{ "part": part, "text": text }]);
        assert_eq!(tasks(&rt), [says(2, "Two."), says(1, "One.")]);
    }

    #[test]
    fn the_sent_part_is_no_longer_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for by_hand in [false, true] {
            let mut rt = second_changed();
            rest(&mut rt, 0.0);
            click(&mut rt, "part-select1");
            if by_hand {
                click(&mut rt, "part-select2");
                click(&mut rt, "part-select2");
            }
            assert_eq!(selected(&rt.state), [1, 2]);
            press_again(&mut rt, 2);
            rest(&mut rt, 60.0);
            assert_eq!(selected(&rt.state), [1], "selected by hand: {by_hand}");
        }
    }

    /// The edits that the engine was sent.
    fn edits(rt: &Runtime<AppState>) -> Vec<Value> {
        let notes = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.note");
        notes.map(|(_, params)| params.get("edit").expect("an edit").clone()).collect()
    }

    #[test]
    fn make_again_does_not_wait_for_the_edit_to_rest_and_none_comes_after_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        press_again(&mut rt, 2);
        rest(&mut rt, 0.0);
        assert_eq!(edits(&rt), [json!({ "text": "Dos." })]);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 60.0);
        assert_eq!(edits(&rt).len(), 1);
    }

    #[test]
    fn make_again_with_an_emptied_text_box_drops_the_edit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 1.0);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        write(&mut rt, "");
        press_again(&mut rt, 2);
        rest(&mut rt, 0.0);
        assert_eq!(edits(&rt), [json!({ "text": "Dos." }), json!(null)]);
    }

    #[test]
    fn the_engine_is_asked_once_it_has_the_edit_and_the_file_has_the_task() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        press_again(&mut rt, 2);
        rest(&mut rt, 0.0);
        assert_eq!(asked(&rt.state).last().unwrap().0, "parts.note");
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 0.0);
        queue::save_to(&mut rt.state, &Folder::new("takes-press"));
        let (method, params) = *asked(&rt.state).last().unwrap();
        assert_eq!((method, params), (MAKE, &rt.state.queue.items[0].params));
        assert_eq!(toasts(&rt), Vec::<&str>::new(), "it is made at once");
    }

    #[test]
    fn a_task_goes_to_the_end_of_the_queue_and_the_app_says_that_it_waits() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        let text = queue::add(&mut rt.state, new("a text"));
        press_again(&mut rt, 2);
        let kinds: Vec<Kind> = rt.state.queue.items.iter().map(|item| item.kind).collect();
        assert_eq!((kinds, rt.state.queue.items[0].id), (vec![Kind::Speak, Kind::Takes], text));
        assert_eq!(toasts(&rt).len(), 1);
        assert!(toasts(&rt)[0].starts_with("Added to the queue."), "{:?}", toasts(&rt));
    }

    /// While I type reads "5 km." in part 2 of three, Make again waits for it, and the user typed "7 miles." since.
    fn typed_on_during_the_wait() -> Runtime<AppState> {
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer_parts(&mut rt, 1, with_state(json!([])));
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "part-open2");
        click(&mut rt, "normox-live-1");
        write(&mut rt, "5 km.");
        press_again(&mut rt, 2);
        write(&mut rt, "7 miles.");
        rt
    }

    /// The cards of Results stand under the panel of Normox, below the end of the window.
    fn scroll_to_the_cards(rt: &mut Runtime<AppState>) {
        let (x, y) = rt.find("normox-panel").unwrap();
        rt.wheel(x, y, -1e6);
        redraw(rt);
        rt.settle_all();
        redraw(rt);
    }

    #[test]
    fn a_part_that_waits_for_normox_is_sent_once_as_it_stands_when_it_closes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Close = fn(&mut Runtime<AppState>);
        let ways: [(&str, Close); 5] = [
            ("its own button", |rt| click(rt, "part-open2")),
            ("another row", |rt| click(rt, "part-open3")),
            ("back", |rt| click(rt, "parts-back")),
            ("another result", |rt| {
                scroll_to_the_cards(rt);
                click(rt, "parts2");
                let id = asked(&rt.state).len() as u64;
                answer_parts(rt, id, with_parts_of("/o/b.wav", "b2"));
            }),
            ("Open in Speak", |rt| speak::take_text(&mut rt.state, "Another text.")),
        ];
        for (way, close) in ways {
            let mut rt = typed_on_during_the_wait();
            assert_eq!(tasks(&rt), Vec::<Value>::new(), "before {way}");
            close(&mut rt);
            assert_eq!(tasks(&rt), [json!([{ "part": 2, "text": "7 miles." }])], "{way}");
            let of = &rt.state.queue.items[0].params;
            assert_eq!((&of["path"], &of["sha256"]), (&json!("/o/a.wav"), &json!("a1")), "{way}");
            answer_in_words(&mut rt);
            assert_eq!(rt.state.queue.items.len(), 1, "after the answer, {way}");
        }
    }

    #[test]
    fn a_deleted_result_sends_nothing_of_a_part_that_waited_for_normox() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = typed_on_during_the_wait();
        scroll_to_the_cards(&mut rt);
        let deletion = ask_to_delete(&mut rt, 1);
        answer_parts(&mut rt, deletion, Ok(json!({})));
        answer_in_words(&mut rt);
        assert_eq!((rt.state.parts.is_open(), rt.state.queue.items.len()), (false, 0));
    }

    #[test]
    fn a_task_is_timed_by_the_speed_of_speak_with_the_settings_of_the_result() {
        for (recorded, quality) in [("best", Quality::Best), ("fast", Quality::Fast)] {
            let mut s = app();
            speak::scene_models(&mut s);
            (s.speak.model, s.speak.quality) = ("omnivoice".into(), quality);
            parts::demo_of(&mut s, "en", "omnivoice");
            s.parts.open.as_mut().unwrap().record.settings.quality = Some(recorded.into());
            parts::press(&mut s, 2);
            super::press(&mut s);
            assert_eq!(s.queue.items[0].preset, book::preset(&s, book::Job::Speak));
        }
    }

    /// The name of Make again at the bottom, what is written on it and whether it is off.
    fn at_the_bottom(rt: &Runtime<AppState>) -> (String, String, bool) {
        let button = node(rt, "parts-again").expect("the button at the bottom");
        assert_eq!(button["role"], "button");
        let off = button["states"].as_array().is_some_and(|states| states.contains(&json!("disabled")));
        let all = rt.elements();
        let written = all.iter().find(|e| e.path.contains("/parts-again/") && e.text.is_some());
        (button["name"].as_str().unwrap().into(), written.and_then(|e| e.text.clone()).expect("a text"), off)
    }

    #[test]
    fn make_again_at_the_bottom_says_how_many_parts_are_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        let says = |line: &str, off| (line.to_owned(), line.to_owned(), off);
        assert_eq!(at_the_bottom(&rt), says("Make again", true));
        for (part, selected) in [(3, 1), (1, 2)] {
            click(&mut rt, &format!("part-select{part}"));
            assert_eq!(at_the_bottom(&rt), says(&format!("Make again: {selected} selected"), false));
        }
    }

    #[test]
    fn make_again_and_after_it_save_stand_under_the_list_at_the_end_of_its_line() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        rt.settle_all();
        redraw(&mut rt);
        let all = rt.elements();
        let [view, list, again, save] = ["parts-view", "parts-list", "parts-again", "parts-save"]
            .map(|key| all.iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect);
        assert!(again[1] >= list[1] + list[3] && again[0] + again[2] <= save[0], "{list:?}, {again:?}, {save:?}");
        assert_eq!((again[1], (save[0] + save[2]).round()), (save[1], (view[0] + view[2] - 22.0).round()));
    }

    #[test]
    fn make_again_at_the_bottom_sends_the_selected_parts_as_one_task_in_the_order_of_the_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for part in ["part-select3", "part-select1", "parts-again"] {
            click(&mut rt, part);
        }
        assert_eq!(tasks(&rt), [json!([{ "part": 1, "text": "One." }, { "part": 3, "text": "Three." }])]);
        let item = &rt.state.queue.items[0];
        assert_eq!(item.job.as_ref().unwrap().about.read::<turn::Notes>().parts, [1, 3]);
        let ids: Vec<&Value> = item.params["parts"].as_array().unwrap().iter().map(|part| &part["id"]).collect();
        assert_ne!(ids[0], ids[1]);
        assert_eq!((selected(&rt.state), at_the_bottom(&rt).2), (vec![], true));
    }

    #[test]
    fn each_selected_part_is_sent_with_its_own_text_whether_its_row_is_open_or_not() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        click(&mut rt, "part-open1");
        write(&mut rt, "");
        click(&mut rt, "part-open3");
        write(&mut rt, "Tres.");
        click(&mut rt, "part-select1");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt.state), [1, 2, 3]);
        click(&mut rt, "parts-again");
        let says = |part: usize, text: &str| json!({ "part": part, "text": text });
        assert_eq!(tasks(&rt), [json!([says(1, "One."), says(2, "Dos."), says(3, "Tres.")])]);
    }

    #[test]
    fn make_again_at_the_bottom_hands_in_the_edit_of_the_open_part_before_the_task_is_sent() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        click(&mut rt, "parts-again");
        rest(&mut rt, 0.0);
        assert_eq!((edits(&rt), asked(&rt.state).last().unwrap().0), (vec![json!({ "text": "Dos." })], "parts.note"));
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 60.0);
        queue::save_to(&mut rt.state, &Folder::new("takes-bottom"));
        assert_eq!((edits(&rt).len(), asked(&rt.state).last().unwrap().0), (1, MAKE));
    }

    /// While I type reads "5 km." in part 2, which is open, and part 1 is selected too.
    fn five_kilometers_typed() -> Runtime<AppState> {
        let mut rt = three_parts();
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "part-select1");
        click(&mut rt, "part-open2");
        click(&mut rt, "normox-live-1");
        write(&mut rt, "5 km.");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt.state), [1, 2]);
        rt
    }

    /// Parts 1 and 2 in one task, once Normox has read part 2.
    fn both_after_normox() -> Value {
        json!([{ "part": 1, "text": "One." }, { "part": 2, "text": "five kilometers." }])
    }

    #[test]
    fn all_selected_parts_wait_until_normox_has_read_the_open_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers_typed();
        click(&mut rt, "parts-again");
        assert_eq!(tasks(&rt), Vec::<Value>::new());
        answer_in_words(&mut rt);
        assert_eq!((tasks(&rt), selected(&rt.state)), (vec![both_after_normox()], vec![]));
    }

    #[test]
    fn selected_parts_do_not_wait_for_an_open_one_that_is_not_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers_typed();
        click(&mut rt, "part-select2");
        click(&mut rt, "parts-again");
        assert_eq!(tasks(&rt), [json!([{ "part": 1, "text": "One." }])]);
    }

    #[test]
    fn both_buttons_pressed_during_one_wait_send_one_task() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for bottom_first in [false, true] {
            let mut rt = five_kilometers_typed();
            let mut presses = ["part-again2", "parts-again", "parts-again"];
            if bottom_first {
                presses.reverse();
            }
            presses.iter().for_each(|button| click(&mut rt, button));
            assert_eq!(tasks(&rt), Vec::<Value>::new());
            answer_in_words(&mut rt);
            assert_eq!(tasks(&rt), [both_after_normox()], "the bottom first: {bottom_first}");
        }
    }

    #[test]
    fn a_wait_that_ends_with_a_text_as_it_was_made_still_sends_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "five kilometers." }]));
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "part-open1");
        click(&mut rt, "normox-live-1");
        write(&mut rt, "5 km.");
        rest(&mut rt, 0.0);
        click(&mut rt, "parts-again");
        answer_in_words(&mut rt);
        assert_eq!(tasks(&rt), [json!([{ "part": 1, "text": "five kilometers." }])]);
    }

    #[test]
    fn the_others_go_with_the_open_part_when_its_row_closes_during_the_wait() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for close in ["part-open2", "part-open3", "parts-back"] {
            let mut rt = five_kilometers_typed();
            click(&mut rt, "parts-again");
            click(&mut rt, close);
            let both = json!([{ "part": 1, "text": "One." }, { "part": 2, "text": "5 km." }]);
            assert_eq!(tasks(&rt), [both], "{close}");
        }
    }

    #[test]
    fn a_press_after_an_engine_ended_the_wait_sends_only_what_it_was_for() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers_typed();
        click(&mut rt, "parts-again");
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        redraw(&mut rt);
        press_again(&mut rt, 2);
        assert_eq!((tasks(&rt), selected(&rt.state)), (vec![json!([{ "part": 2, "text": "5 km." }])], vec![1]));
    }

    #[test]
    fn the_focus_stays_in_the_parts_after_a_press_by_the_keyboard() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        tab_to(&mut rt, "parts-again");
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((tasks(&rt).len(), focused(&rt)), (1, vec!["parts-all".to_owned()]));
    }

    #[test]
    fn the_focus_goes_to_the_button_back_after_a_press_by_the_keyboard_that_sends_every_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        click(&mut rt, "parts-all");
        assert_eq!(selected(&rt.state), [1, 2, 3]);
        tab_to(&mut rt, "parts-again");
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((tasks(&rt).len(), focused(&rt)), (1, vec!["parts-back".to_owned()]));
    }
}
