//! A part that a task has still to make is locked: nothing changes what was sent, and no other task gets it. So are all
//! parts of a result that is being saved.

use super::{save, stored, turn};
use crate::engine::protocol::PartEdit;
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::queue::Status;
use serde::Deserialize;
use serde_json::Value;
use std::collections::HashSet;

#[derive(Clone, Copy)]
pub(super) enum Lock {
    Waits,
    IsMade,
    IsSaved,
}

impl Lock {
    /// In the row of the part.
    pub(super) fn says(self) -> Option<String> {
        match self {
            Lock::Waits => Some(t("parts.waiting")),
            Lock::IsMade => Some(t("parts.making")),
            Lock::IsSaved => None,
        }
    }
}

/// The parts of the open result that tasks have still to make, and what was sent of each.
fn locked(s: &AppState) -> impl Iterator<Item = (usize, Lock, &Value)> {
    let of_it = |item: &&_| turn::result(item).is_some_and(|of| s.parts.is_of(&of));
    turn::unfinished(s).filter(of_it).flat_map(|item| {
        let parts = item.params["parts"].as_array().into_iter().flatten();
        parts.enumerate().filter_map(|(at, sent)| {
            // The engine makes them in their order.
            let lock = if item.status == Status::Running && at == 0 { Lock::IsMade } else { Lock::Waits };
            Some((sent["part"].as_u64()?.try_into().ok()?, lock, sent))
        })
    })
}

/// Those that tasks have still to make.
pub(super) fn all(s: &AppState) -> HashSet<usize> {
    locked(s).map(|(part, ..)| part).collect()
}

pub(super) fn of(s: &AppState, part: usize) -> Option<Lock> {
    let sent = locked(s).find(|(locked, ..)| *locked == part).map(|(_, lock, _)| lock);
    sent.or_else(|| save::is_on(s).then_some(Lock::IsSaved))
}

pub(super) fn sent(s: &AppState, part: usize) -> Option<PartEdit> {
    let (.., sent) = locked(s).find(|(locked, ..)| *locked == part)?;
    let says = PartEdit::deserialize(sent).ok()?;
    Some(stored(&says.text, says.pieces.as_ref()))
}

/// The open part is locked.
pub(in crate::ui) fn is_on(s: &AppState) -> bool {
    s.parts.part.is_some_and(|part| of(s, part).is_some())
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::state::AppState;
    use crate::ui::parts::tests::{
        a_lock, a_thousand_parts, answer, click, focused, node, open_parts, opened, over_a_number,
        press_the_stress_shortcut, redraw, rest, second_changed, tab_to, three_parts, type_key, wheel_to_the_end,
        with_state, write,
    };
    use crate::ui::parts::turn::tests::{asked, engine_tells, selected};
    use crate::ui::parts::{self, again};
    use crate::ui::queue::store::Folder;
    use crate::ui::queue::{self, jobs};
    use crate::ui::{CPU_HEAVY, normox, shell};
    use rune::runtime::Runtime;
    use rune::{Key, KeyEvent, Mods};
    use serde_json::{Value, json};

    /// Makes these parts again, whose rows can be closed, while the queue is paused.
    fn send(rt: &mut Runtime<AppState>, parts: &[usize]) {
        rt.state.queue.paused = true;
        rest(rt, 0.0);
        for part in 1..=3 {
            if parts.contains(&part) != selected(&rt.state).contains(&part) {
                click(rt, &format!("part-select{part}"));
            }
        }
        click(rt, "parts-again");
        assert_eq!(sent(rt).len(), 1);
    }

    /// The parts that each task has still to make.
    fn sent(rt: &Runtime<AppState>) -> Vec<Vec<u64>> {
        let part = |part: &Value| part["part"].as_u64().unwrap();
        let parts = |params: &Value| params["parts"].as_array().unwrap().iter().map(part).collect();
        rt.state.queue.items.iter().map(|item| parts(&item.params)).collect()
    }

    /// The engine takes the task.
    fn make(rt: &mut Runtime<AppState>, folder: &str) {
        rt.state.queue.paused = false;
        while let Some(note) = asked(&rt.state).iter().rposition(|(method, _)| *method == "parts.note") {
            if !rt.state.parts.outbox.asked(note as u64 + 1) {
                break;
            }
            answer(rt, note as u64 + 1, Ok(json!({})));
            rest(rt, 0.0);
        }
        assert!(queue::pump(&mut rt.state));
        queue::save_to(&mut rt.state, &Folder::new(folder));
        let request = asked(&rt.state).len() as u64;
        answer(rt, request, Ok(json!({ "job": "job-1" })));
    }

    /// The engine is through with the first part that is sent.
    fn event(rt: &mut Runtime<AppState>, name: &str) {
        let params = rt.state.queue.items[0].params.clone();
        let (first, take) = (&params["parts"][0], if name == "parts.made" { json!(2) } else { json!(null) });
        let data = json!({
            "path": params["path"], "sha256": params["sha256"], "id": first["id"], "part": first["part"], "take": take,
            "code": "internal", "message": "No.",
        });
        engine_tells(&mut rt.state, name, data);
        redraw(rt);
    }

    fn says(rt: &Runtime<AppState>, part: usize) -> Option<String> {
        let key = format!("part-said{part}");
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(&key)).and_then(|e| e.text)
    }

    fn all_say<const N: usize>(rt: &Runtime<AppState>) -> [Option<String>; N] {
        std::array::from_fn(|n| says(rt, n + 1))
    }

    fn said<const N: usize>(texts: [&str; N]) -> [Option<String>; N] {
        texts.map(|text| (!text.is_empty()).then(|| text.to_owned()))
    }

    fn is(rt: &Runtime<AppState>, key: &str, state: &str) -> bool {
        let found = node(rt, key).unwrap_or_else(|| panic!("no {key}"));
        found["states"].as_array().is_some_and(|states| states.contains(&json!(state)))
    }

    fn text(rt: &Runtime<AppState>) -> String {
        let all = rt.elements();
        all.into_iter().find(|e| e.key.as_deref() == Some("part-text")).and_then(|e| e.text).expect("an open part")
    }

    #[test]
    fn a_part_that_waits_has_a_text_box_that_only_shows_and_no_tool_that_works() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        write(&mut rt, "Висел за");
        let works = ["speak-undo", "speak-stress", "speak-marks", "part-again1", "part-select1"];
        assert_eq!(works.map(|tool| is(&rt, tool, "disabled")), [false; 5]);
        assert!(!is(&rt, "part-text", "read-only"));
        send(&mut rt, &[1]);
        assert_eq!(works.map(|tool| is(&rt, tool, "disabled")), [true; 5]);
        assert_eq!((is(&rt, "part-text", "read-only"), says(&rt, 1).as_deref()), (true, Some("waiting")));
        assert_eq!((is(&rt, "part-play1", "disabled"), is(&rt, "part-open1", "disabled")), (false, false));
        assert_eq!((is(&rt, "part-select2", "disabled"), says(&rt, 2)), (false, None));
    }

    #[test]
    fn no_key_and_no_press_changes_a_locked_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        write(&mut rt, "Висел замок");
        rt.state.with_text_box(|input| input.edit.set_caret("Висел зам".len()));
        send(&mut rt, &[1]);
        click(&mut rt, "part-text");
        let command = |key| KeyEvent { key: Key::Command(key), mods: Mods { cmd: true, ..Mods::default() } };
        for key in [Key::Text("Ой".into()), Key::Enter, Key::Backspace, Key::Delete] {
            type_key(&mut rt, key);
        }
        for key in ['z', 'y', 'x', 'v'] {
            rt.key(command(key));
        }
        rt.key(KeyEvent { key: Key::Enter, mods: Mods { cmd: true, ..Mods::default() } });
        press_the_stress_shortcut(&mut rt);
        for button in ["speak-undo", "speak-redo", "speak-stress", "speak-marks", "part-select1", "part-again1"] {
            click(&mut rt, button);
        }
        again::press(&mut rt.state);
        normox::step(&mut rt.state, true);
        assert_eq!((text(&rt), sent(&rt), selected(&rt.state)), ("Висел замок".to_owned(), vec![vec![1]], vec![]));
        assert!(!rt.state.text_box().unwrap().input.marks_menu);
    }

    #[test]
    fn the_first_part_of_the_task_that_the_engine_has_is_being_made_and_all_others_wait() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        send(&mut rt, &[1, 2]);
        make(&mut rt, "takes-lock-making");
        assert_eq!(all_say(&rt), said(["making…", "waiting", ""]));
        click(&mut rt, "part-select3");
        click(&mut rt, "parts-again");
        assert_eq!((sent(&rt), all_say(&rt)), (vec![vec![1, 2], vec![3]], said(["making…", "waiting", "waiting"])));
        event(&mut rt, "parts.made");
        assert_eq!(all_say(&rt), said(["", "making…", "waiting"]));
    }

    #[test]
    fn a_locked_row_still_opens_and_closes_and_shows_what_was_sent() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        send(&mut rt, &[2, 3]);
        for (part, shows) in [(3, "Three."), (2, "Dos.")] {
            click(&mut rt, &format!("part-open{part}"));
            assert_eq!((open_parts(&rt), text(&rt).as_str()), (vec![part], shows));
            assert!(is(&rt, "part-text", "read-only"));
        }
        click(&mut rt, "part-open2");
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
        assert_eq!((selected(&rt.state), sent(&rt)), (vec![], vec![vec![2, 3]]));
    }

    #[test]
    fn an_emptied_text_box_shows_the_text_that_was_sent_for_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for part in [1, 2] {
            click(&mut rt, &format!("part-open{part}"));
            write(&mut rt, "");
        }
        send(&mut rt, &[1, 2]);
        assert_eq!(text(&rt), "Two.");
        click(&mut rt, "part-open1");
        assert_eq!(text(&rt), "One.");
        make(&mut rt, "takes-lock-emptied");
        event(&mut rt, "parts.made");
        assert_eq!((text(&rt), is(&rt, "part-text", "read-only")), ("One.".to_owned(), false));
    }

    #[test]
    fn select_all_leaves_locked_parts_out() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        send(&mut rt, &[2]);
        click(&mut rt, "parts-all");
        assert_eq!((selected(&rt.state), is(&rt, "parts-all", "checked")), (vec![1, 3], true));
        click(&mut rt, "parts-all");
        assert_eq!(selected(&rt.state), Vec::<usize>::new());
        click(&mut rt, "parts-all");
        click(&mut rt, "parts-again");
        assert_eq!(sent(&rt), [[2, 1, 3]]);
        assert_eq!((is(&rt, "parts-all", "disabled"), is(&rt, "parts-again", "disabled")), (true, true));
    }

    #[test]
    fn a_lock_goes_when_its_part_leaves_the_task_and_when_the_task_ends() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type End = fn(&mut Runtime<AppState>);
        let ends: [(&str, End, [&str; 2]); 6] = [
            ("takes-lock-made", |rt| event(rt, "parts.made"), ["", "making…"]),
            ("takes-lock-skipped", |rt| event(rt, "parts.skipped"), ["No.", "making…"]),
            ("takes-lock-failed", |rt| event(rt, "parts.error"), ["", ""]),
            (
                "takes-lock-stopped",
                |rt| {
                    let id = rt.state.queue.items[0].id;
                    jobs::stop_or_remove(&mut rt.state, id);
                    event(rt, "parts.error");
                },
                ["", ""],
            ),
            (
                "takes-lock-restart",
                |rt| {
                    shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
                    redraw(rt);
                },
                ["waiting", "waiting"],
            ),
            ("takes-lock-nothing", |_| (), ["making…", "waiting"]),
        ];
        for (name, end, rows) in ends {
            let mut rt = three_parts();
            send(&mut rt, &[1, 2]);
            make(&mut rt, name);
            click(&mut rt, "part-open1");
            end(&mut rt);
            assert_eq!(all_say(&rt), said(rows), "{name}");
            let locked = ["part-select1", "part-again1", "part-select2"].map(|key| is(&rt, key, "disabled"));
            let [first, second] = rows.map(|text| ["waiting", "making…"].contains(&text));
            assert_eq!((locked, is(&rt, "part-text", "read-only")), ([first, first, second], first), "{name}");
        }
    }

    #[test]
    fn a_lock_goes_with_a_waiting_task_that_the_user_removes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        send(&mut rt, &[1, 2]);
        let id = rt.state.queue.items[0].id;
        jobs::stop_or_remove(&mut rt.state, id);
        redraw(&mut rt);
        assert_eq!((all_say(&rt), is(&rt, "part-select1", "disabled")), (said(["", "", ""]), false));
    }

    #[test]
    fn a_locked_part_is_locked_with_what_was_sent_when_its_result_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        send(&mut rt, &[2]);
        click(&mut rt, "parts-back");
        // The app was closed before the engine had the edit.
        rt.state.parts.outbox = parts::Outboxes::default();
        for edit in [json!([]), json!([{ "part": 2, "edit": { "text": "Dos." } }])] {
            click(&mut rt, "parts1");
            let request = asked(&rt.state).len() as u64;
            answer(&mut rt, request, with_state(edit));
            assert_eq!((selected(&rt.state), says(&rt, 2).as_deref()), (vec![], Some("waiting")));
            click(&mut rt, "part-open2");
            rest(&mut rt, 0.0);
            assert_eq!((text(&rt).as_str(), is(&rt, "part-text", "read-only")), ("Dos.", true));
            assert_eq!(selected(&rt.state), Vec::<usize>::new());
            click(&mut rt, "parts-back");
        }
    }

    #[test]
    fn normox_does_nothing_with_a_locked_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = over_a_number();
        let off = |rt: &Runtime<AppState>| ["normox-replace", "normox-highlight"].map(|key| is(rt, key, "disabled"));
        assert_eq!(off(&rt), [false; 2]);
        send(&mut rt, &[2]);
        assert_eq!(off(&rt), [true; 2]);
        let before = asked(&rt.state).len();
        click(&mut rt, "normox-replace");
        click(&mut rt, "normox-live-1");
        rest(&mut rt, 60.0);
        let asked: Vec<&str> = asked(&rt.state)[before..].iter().map(|(method, _)| *method).collect();
        assert!(!asked.contains(&"text.normox"), "{asked:?}");
        assert_eq!(text(&rt), "5 km.");
    }

    #[test]
    fn the_places_of_normox_in_a_locked_part_open_no_menu() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let words = json!([{ "text": "five kilometers", "was": "5 km" }, { "text": "." }]);
        let mut rt = opened(json!([{ "original": "Hello." }]));
        rt.state.shell.normox_languages = vec!["en".into()];
        parts::open(&mut rt.state, 1);
        let request = asked(&rt.state).len() as u64;
        answer(&mut rt, request, with_state(json!([{ "part": 2, "edit": { "text": "5 km.", "pieces": words } }])));
        click(&mut rt, "part-open2");
        assert_eq!(normox::links(&rt.state).len(), 1);
        normox::open(&mut rt.state, "0", Some([0.0; 4]));
        assert!(rt.state.text_box().unwrap().input.normox.has_menu());
        send(&mut rt, &[2]);
        assert!(!rt.state.text_box().unwrap().input.normox.has_menu(), "it closes");
        assert_eq!(normox::links(&rt.state).len(), 0);
        normox::open(&mut rt.state, "0", Some([0.0; 4]));
        assert!(!rt.state.text_box().unwrap().input.normox.has_menu());
    }

    #[test]
    fn the_focus_goes_to_the_line_of_a_part_that_is_sent_by_the_keyboard() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        tab_to(&mut rt, "part-again2");
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((sent(&rt), focused(&rt)), (vec![vec![2]], vec!["part-open2".to_owned()]));
    }

    #[test]
    fn tab_goes_on_from_the_text_of_a_locked_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        click(&mut rt, "part-open1");
        send(&mut rt, &[1]);
        click(&mut rt, "part-text");
        wheel_to_the_end(&mut rt);
        type_key(&mut rt, Key::Tab);
        assert_eq!(focused(&rt), ["part-play2"]);
    }
}
