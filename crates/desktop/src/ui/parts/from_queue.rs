//! Open parts, in the row of a task that ended.

use super::{Named, turn};
use crate::i18n::t;
use crate::state::{AppState, Screen};
use crate::ui::components::{Button, icons};
use crate::ui::queue::Item;
use crate::ui::theme::Palette;
use crate::ui::{book, shell};
use rune::{El, Tx};

pub(super) fn button(p: Palette, item: &Item) -> Option<El> {
    if !item.status.finished() {
        return None;
    }
    let (of, first) = (turn::result(item)?, *turn::notes(item).parts.iter().min()?);
    let open = Button::new(t("parts.open")).small().icon(&icons::PARTS).key(format!("queue-parts-open-{}", item.id));
    let press = move |s: &mut AppState, tx: &mut Tx| {
        press(s, &of, first);
        tx.focus_when_shown("parts-back", tx.by_keys());
    };
    Some(open.on_press_tx(press).build(p))
}

fn press(s: &mut AppState, of: &Named, first: usize) {
    if s.parts.is_of(of) {
        s.parts.asked = None;
        to_speak(s);
        go_to(s, first);
    } else {
        super::ask(s, of.clone(), Some(first));
    }
}

/// From the row, where the user is until the parts are there, but for one who has gone on to another screen.
pub(super) fn to_speak(s: &mut AppState) {
    if s.screen == Screen::Queue {
        shell::set_screen(s, Screen::Speak);
        book::set_mode(s, false);
    }
}

/// This part is open, and the list shows it as it comes on the screen.
pub(super) fn go_to(s: &mut AppState, part: usize) {
    super::open_row(s, part);
    s.parts.go_to = Some(part);
}

/// The list of the parts comes on the screen, which it left scrolled down so far.
pub(super) fn scroll(s: &mut AppState, tx: &mut Tx, last: f32) {
    if let Some(part) = s.parts.go_to.take() {
        tx.scroll_into_view_in("parts-list", format!("part{part}"));
    } else if last > 0.0 {
        tx.scroll_to_y("parts-list", last);
    }
}

#[cfg(test)]
mod tests {
    use crate::engine::protocol::{EngineError, PartEdit};
    use crate::state::{AppState, Screen};
    use crate::ui::parts::Named;
    use crate::ui::parts::tests::{
        a_thousand_parts, all_seen, answer, click, focused, is_seen, last_id, node, open_parts, ready, ready_with_two,
        redraw, rest, shown, tab_to, text_of, three_parts, toasts, type_key, wheel_to_the_end, with_parts_of,
        with_segments, with_state, write,
    };
    use crate::ui::parts::turn::Sent;
    use crate::ui::parts::turn::tests::{asked, first_made, opening_during_a_task, task_of};
    use crate::ui::queue::Status;
    use crate::ui::queue::jobs::Made;
    use crate::ui::{CPU_HEAVY, parts, shell};
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::json;

    /// How often the parts of a result were asked for.
    fn openings(rt: &Runtime<AppState>) -> usize {
        asked(&rt.state).iter().filter(|(method, _)| *method == "parts.open").count()
    }

    /// The queue is on the screen, with a finished task for these parts of the first result. Its button.
    fn queue_with(rt: &mut Runtime<AppState>, parts: &[usize]) -> String {
        shell::set_screen(&mut rt.state, Screen::Queue);
        let button = task_for(rt, parts);
        redraw(rt);
        button
    }

    fn task_for(rt: &mut Runtime<AppState>, parts: &[usize]) -> String {
        let sent = parts.iter().map(|part| json!({ "id": part.to_string(), "part": part, "text": "Dos." })).collect();
        let id = rt.state.queue.add_job(task_of("/o/a.wav", "a1", sent), 1.0);
        rt.state.queue.job_done(id, Made::default());
        format!("queue-parts-open-{id}")
    }

    #[test]
    fn a_task_that_ended_has_open_parts_in_its_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let button = queue_with(&mut rt, &[2, 3]);
        for (status, ended) in [
            (Status::Waiting, false),
            (Status::Running, false),
            (Status::Done, true),
            (Status::Stopped, true),
            (Status::Failed, true),
        ] {
            rt.state.queue.items[0].status = status;
            redraw(&mut rt);
            let says = rt.elements().iter().any(|e| e.text.as_deref() == Some("Open parts"));
            assert_eq!((rt.find(&button).is_some(), says), (ended, ended), "{status:?}");
        }
    }

    #[test]
    fn open_parts_shows_the_first_part_of_the_task_in_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for a_book_is_there in [false, true] {
            let mut rt = ready();
            rt.state.book.shown = a_book_is_there;
            let button = queue_with(&mut rt, &[3, 2]);
            click(&mut rt, &button);
            let request = ("parts.open", &json!({ "path": "/o/a.wav", "sha256": "a1" }));
            assert_eq!((asked(&rt.state).last(), rt.state.screen), (Some(&request), Screen::Queue));
            answer(&mut rt, 1, with_state(json!([])));
            assert_eq!((rt.state.screen, shown(&rt), open_parts(&rt)), (Screen::Speak, (3, false), vec![2]));
        }
    }

    #[test]
    fn open_parts_moves_the_focus_as_the_button_of_a_card_does() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for by_keys in [false, true] {
            let mut rt = ready();
            let button = queue_with(&mut rt, &[2]);
            if by_keys {
                tab_to(&mut rt, &button);
                type_key(&mut rt, Key::Text(" ".into()));
            } else {
                click(&mut rt, &button);
            }
            answer(&mut rt, 1, with_state(json!([])));
            assert_eq!(focused(&rt), ["parts-back"], "by keys: {by_keys}");
        }
    }

    #[test]
    fn the_first_part_of_the_task_is_on_the_screen_however_far_down_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (is_open, is_scrolled) in [(false, false), (true, false), (true, true)] {
            let mut rt = if is_open { a_thousand_parts() } else { ready() };
            if is_scrolled {
                wheel_to_the_end(&mut rt);
            }
            let button = queue_with(&mut rt, &[700, 900]);
            click(&mut rt, &button);
            if !is_open {
                answer(&mut rt, 1, with_segments(json!(vec![json!({ "original": "Hello." }); 1000])));
            }
            rt.settle_all();
            let what = format!("the parts were open: {is_open}, scrolled: {is_scrolled}");
            assert!(node(&rt, "part-text").is_some() && is_seen(&rt, 700), "{what}");
        }
    }

    #[test]
    fn the_list_is_where_the_user_left_it_after_another_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (open, down) in [(None, 5000.0), (Some(3), 5000.0), (Some(3), 1e6), (Some(998), 1e6)] {
            let mut rt = a_thousand_parts();
            open.into_iter().for_each(|part| parts::press(&mut rt.state, part));
            rt.settle_all();
            redraw(&mut rt);
            let (x, y) = rt.find("parts-list").unwrap();
            rt.wheel(x, y, -down);
            redraw(&mut rt);
            let before = all_seen(&rt);
            assert!(before[0] > 90, "{before:?}");
            for screen in [Screen::Queue, Screen::Speak] {
                shell::set_screen(&mut rt.state, screen);
                redraw(&mut rt);
                rt.settle_all();
                redraw(&mut rt);
            }
            assert_eq!(all_seen(&rt), before, "part {open:?} is open, {down} down");
        }
    }

    #[test]
    fn open_parts_of_the_open_result_asks_for_nothing_and_keeps_what_was_typed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (first, text) in [(2, "Dos."), (3, "Three.")] {
            let mut rt = three_parts();
            click(&mut rt, "part-open2");
            write(&mut rt, "Dos.");
            let button = queue_with(&mut rt, &[first]);
            click(&mut rt, &button);
            assert_eq!((openings(&rt), rt.state.screen, open_parts(&rt)), (1, Screen::Speak, vec![first]));
            assert_eq!(text_of(&rt, "part-text").as_deref(), Some(text));
            assert_eq!(rt.state.parts.to_say(2).unwrap().text, "Dos.");
        }
    }

    #[test]
    fn open_parts_of_the_open_result_takes_back_the_request_for_another() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_state(json!([])));
        click(&mut rt, "parts2");
        let button = queue_with(&mut rt, &[2]);
        click(&mut rt, &button);
        answer(&mut rt, 2, with_parts_of("/o/b.wav", "b2"));
        assert_eq!((shown(&rt).0, open_parts(&rt)), (3, vec![2]));
    }

    #[test]
    fn the_engine_gets_what_was_typed_in_the_parts_that_give_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts2");
        answer(&mut rt, 1, with_parts_of("/o/b.wav", "b2"));
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        let button = queue_with(&mut rt, &[2]);
        click(&mut rt, &button);
        rest(&mut rt, 0.0);
        let sent = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.note");
        let sent: Vec<_> =
            sent.map(|(_, note)| (note["path"].clone(), note.get("edit").expect("an edit").clone())).collect();
        assert_eq!(sent, [(json!("/o/b.wav"), json!({ "text": "Uno." }))]);
    }

    #[test]
    fn a_second_press_before_the_engine_answers_asks_for_nothing_and_the_last_one_counts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let buttons = [task_for(&mut rt, &[2]), queue_with(&mut rt, &[3])];
        for button in [&buttons[0], &buttons[0], &buttons[1]] {
            click(&mut rt, button);
        }
        answer(&mut rt, 1, with_state(json!([])));
        assert_eq!((openings(&rt), open_parts(&rt)), (1, vec![3]));
    }

    #[test]
    fn the_part_of_the_task_opens_also_when_the_first_answer_is_older_than_a_new_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opening_during_a_task("takes-opening-queue");
        let button = queue_with(&mut rt, &[3]);
        click(&mut rt, &button);
        first_made(&mut rt.state);
        let new = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos.", "licence": null, "played": false }] }]);
        for state in [json!([]), new] {
            let id = last_id(&rt);
            answer(&mut rt, id, with_state(state));
        }
        assert_eq!((openings(&rt), rt.state.screen, open_parts(&rt)), (2, Screen::Speak, vec![3]));
    }

    #[test]
    fn a_result_that_does_not_open_says_why_in_the_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (reason, says) in [
            ("result_changed", "The parts could not be opened. The file was changed after it was made."),
            ("result_gone", "That result's file was deleted, so it was removed from the list."),
        ] {
            let mut rt = ready();
            let button = queue_with(&mut rt, &[2]);
            click(&mut rt, &button);
            let why = EngineError::new("bad_request", "The file was changed after it was made.");
            answer(&mut rt, 1, Err(EngineError { reason: Some(reason.into()), ..why }));
            assert_eq!((toasts(&rt), rt.state.screen), (vec![says], Screen::Queue));
            assert_eq!(rt.state.speak.takes.len(), 0, "{reason}");
        }
    }

    #[test]
    fn a_deleted_result_without_a_card_says_so_and_loses_what_waits_for_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        rt.state.speak.takes.clear();
        let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
        let says = PartEdit { text: "Dos.".into(), pieces: None };
        rt.state.parts.select_again(of, Sent { id: "a".into(), part: 2, says });
        let button = queue_with(&mut rt, &[2]);
        click(&mut rt, &button);
        answer(
            &mut rt,
            1,
            Err(EngineError { reason: Some("result_gone".into()), ..EngineError::new("bad_request", "") }),
        );
        assert_eq!(toasts(&rt), ["That result's file was deleted, so it was removed from the list."]);
        assert_eq!(rt.state.parts.left, []);
    }

    #[test]
    fn without_an_engine_open_parts_says_why() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let button = queue_with(&mut rt, &[2]);
        rt.state.shell.asked = None;
        click(&mut rt, &button);
        assert_eq!(toasts(&rt), ["The parts could not be opened. The engine is not running. Press Retry above."]);
        assert_eq!(rt.state.screen, Screen::Queue);
    }

    #[test]
    fn a_user_who_went_on_to_another_screen_stays_there_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let button = queue_with(&mut rt, &[2]);
        click(&mut rt, &button);
        shell::set_screen(&mut rt.state, Screen::Redub);
        answer(&mut rt, 1, with_state(json!([])));
        assert_eq!(rt.state.screen, Screen::Redub);
        shell::set_screen(&mut rt.state, Screen::Speak);
        redraw(&mut rt);
        assert_eq!(open_parts(&rt), [2]);
    }
}
