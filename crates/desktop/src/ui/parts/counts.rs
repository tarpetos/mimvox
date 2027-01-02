//! The line at the bottom of the parts: how many there are and which of them are left to look at, or how far their task
//! is. While they are closed, the card of their result says it.

use super::focus;
use super::scale::Places;
use super::takes::Takes;
use super::turn::{self, Doing};
use crate::i18n::{t, tn};
use crate::state::AppState;
use crate::ui::components::progress_bar;
use crate::ui::speak::Take;
use crate::ui::theme::{Palette, motion, radius, ty};
use rune::{El, Span, Tx, row, text};

const BAR_W: f32 = 130.0;

type Of = fn(&Takes) -> bool;

/// The parts with new takes of which this is so, in the order of the text.
fn parts(s: &AppState, of: Of) -> impl Iterator<Item = usize> {
    (1..=s.parts.count()).filter(move |part| s.parts.takes.get(part).is_some_and(of))
}

/// The next of them below the open part, and the first one after the last.
fn next(s: &AppState, of: Of) -> Option<usize> {
    let open = s.parts.part.unwrap_or(0);
    parts(s, of).find(|part| *part > open).or_else(|| parts(s, of).next())
}

/// How many parts there are, are changed, and have a take not played yet.
fn said(all: usize, changed: usize, new: usize) -> [String; 3] {
    [
        tn("record.parts_count", all as u64, &[]),
        tn("parts.changed", changed as u64, &[]),
        tn("parts.not_played", new as u64, &[]),
    ]
}

fn count(s: &AppState, p: Palette, key: &str, said: String, of: Of, places: Places) -> El {
    let opening = s.parts.opening;
    let press = move |s: &mut AppState, tx: &mut Tx| {
        // Rune can hand it a press after the parts of another result opened and before it draws them.
        if let Some(part) = next(s, of).filter(|_| s.parts.opening == opening) {
            super::go_to(s, tx, part);
        }
    };
    let line = Span::new(0, said.len()).underline(p.warn.alpha(0.4));
    let count = row()
        .key(key)
        .role("button")
        .label(said.clone())
        .h(28.0)
        .px(6.0)
        .center()
        .radius(radius::SMALL)
        .hover(p.glass_hover)
        .press(p.glass_press)
        .motion(motion::UI)
        .cursor(rune::Cursor::Pointer)
        .focusable(true)
        .on_press_tx(press)
        .child(text(said).font(ty::LABEL).color(p.warn).spans(vec![line]).a11y_hidden());
    focus::from_count(count, places, opening)
}

pub(super) fn line(s: &AppState, p: Palette, places: Places) -> El {
    // Its own for each opening, so that the focus does not go from a count of one result to that of another.
    let of_it = row().key(format!("parts-line-of-{}", s.parts.opening)).grow(1.0).focus_return("parts-back");
    let line = row().key("parts-line").h(34.0).center_y();
    let plain = |said: String| text(said).font(ty::LABEL).color(p.text_dim);
    if let Some(Doing::Makes(progress)) = turn::doing(s, |of| s.parts.is_of(of)) {
        let bar = progress_bar(p, Some(progress.share())).key("parts-progress").w(BAR_W).a11y_hidden();
        return of_it.child(line.gap(10.0).child(plain(progress.says())).child(bar));
    }
    let counts: [(&str, Of); 2] = [("parts-next-changed", Takes::is_changed), ("parts-next-new", Takes::has_new)];
    let [changed, new] = counts.map(|(_, of)| parts(s, of).count());
    let [all, said @ ..] = said(s.parts.count(), changed, new);
    let counts = counts.into_iter().zip([changed, new]).zip(said).filter(|((_, n), _)| *n > 0);
    let counts = counts.flat_map(|(((key, of), _), said)| {
        let between = text("·").font(ty::LABEL).color(p.text_faint).a11y_hidden();
        [between, count(s, p, key, said, of, places)]
    });
    of_it.child(line.child(plain(all).pr(6.0)).children(counts))
}

pub(super) fn on_card(s: &AppState, take: &Take) -> Option<String> {
    if s.parts.shows(take) {
        return None;
    }
    match turn::doing(s, |of| of.names(take)) {
        Some(Doing::Makes(progress)) => Some(progress.says()),
        Some(Doing::Waits) => Some(t("train.waiting_title")),
        None => (take.takes > 0).then(|| tn("parts.new_takes", take.takes.into(), &[])),
    }
}

#[cfg(test)]
mod tests {
    use super::said;
    use crate::engine::protocol;
    use crate::i18n::{Lang, set_for_thread};
    use crate::state::{AppState, Screen};
    use crate::ui::parts::demo_take;
    use crate::ui::parts::tests::{
        all_seen, answer, click, focused, is_seen, last_id, node, open_parts, places, press_at, ready, redraw, rest,
        second_changed, tab_to, type_key, wheel_to_the_end, with_parts_of, with_segments, write,
    };
    use crate::ui::parts::turn::tests::{all_done, asked, first_made, first_skipped, task_of};
    use crate::ui::queue::store::Folder;
    use crate::ui::{CPU_HEAVY, queue, shell};
    use rune::runtime::{Runtime, TextFit};
    use rune::{Key, KeyEvent, Mods};
    use serde_json::{Value, json};

    /// So many parts, some with new takes: the number of the part, that of its chosen take, and whether each new take
    /// was played.
    fn with_takes(count: usize, takes: &[(usize, u32, &[bool])]) -> Runtime<AppState> {
        let of = |(part, chosen, played): &(usize, u32, &[bool])| {
            let new = (2..).zip(*played).map(|(take, played)| json!({ "take": take, "text": "Hi.", "played": played }));
            json!({ "part": part, "takes": new.collect::<Vec<_>>(), "chosen": chosen })
        };
        let mut rt = ready();
        click(&mut rt, "parts1");
        let mut parts = with_segments(json!(vec![json!({ "original": "Hello." }); count])).unwrap();
        parts["state"] = takes.iter().map(of).collect();
        answer(&mut rt, 1, Ok(parts));
        rt
    }

    /// The texts of the line from left to right.
    fn line(rt: &Runtime<AppState>) -> String {
        let all = rt.elements().into_iter().filter(|e| e.path.contains("/parts-line/"));
        let mut texts: Vec<_> = all.filter_map(|e| e.text.map(|text| (text, e.rect[0]))).collect();
        texts.sort_by(|a, b| a.1.total_cmp(&b.1));
        texts.into_iter().map(|(text, _)| text).collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn the_line_counts_the_parts_the_changed_ones_and_those_with_a_take_not_played_yet() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = with_takes(3, &[(1, 2, &[true]), (2, 2, &[false])]);
        assert_eq!(line(&rt), "3 parts · 2 changed · 1 not played yet");
    }

    #[test]
    fn a_count_of_nothing_is_not_there() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(line(&with_takes(1, &[])), "1 part");
        assert_eq!(line(&with_takes(2, &[(1, 2, &[true])])), "2 parts · 1 changed");
    }

    #[test]
    fn a_part_with_its_original_take_chosen_is_not_changed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = with_takes(3, &[(2, 1, &[true, false])]);
        assert_eq!(line(&rt), "3 parts · 1 not played yet");
    }

    #[test]
    fn a_part_with_two_takes_not_played_yet_counts_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = with_takes(3, &[(2, 4, &[false, false, true])]);
        assert_eq!(line(&rt), "3 parts · 1 changed · 1 not played yet");
    }

    #[test]
    fn an_unmade_edit_is_no_changed_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        click(&mut rt, "part-open1");
        assert!(rt.state.parts.selection.has(2));
        assert_eq!(line(&rt), "3 parts");
    }

    #[test]
    fn the_counts_follow_the_choice_of_a_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(3, &[(2, 2, &[true])]);
        for key in ["part-open2", "part-take-choose2-1"] {
            click(&mut rt, key);
        }
        assert_eq!(line(&rt), "3 parts");
        click(&mut rt, "part-take-choose2-2");
        assert_eq!(line(&rt), "3 parts · 1 changed");
    }

    /// The role and the name of all that a screen reader has in the line.
    fn heard(rt: &Runtime<AppState>) -> Vec<(String, String)> {
        fn names(node: &Value, out: &mut Vec<(String, String)>) {
            if let Some(name) = node["name"].as_str().filter(|name| !name.is_empty()) {
                out.push((node["role"].as_str().unwrap().to_owned(), name.to_owned()));
            }
            node["children"].as_array().into_iter().flatten().for_each(|child| names(child, out));
        }
        let mut heard = Vec::new();
        names(&node(rt, "parts-line").expect("the line"), &mut heard);
        heard
    }

    #[test]
    fn a_screen_reader_hears_the_counts_to_press_as_buttons_and_the_number_of_parts_as_a_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = with_takes(3, &[(1, 2, &[true]), (2, 2, &[false])]);
        let heard = heard(&rt);
        let buttons = ["2 changed", "1 not played yet"].map(|name| ("button".to_owned(), name.to_owned()));
        assert_eq!((heard[0].1.as_str(), &heard[1..]), ("3 parts", &buttons[..]));
        assert_ne!(heard[0].0, "button");
        let stops = rt.elements().into_iter().filter(|e| e.path.contains("/parts-line") && e.focusable);
        assert_eq!(stops.filter_map(|e| e.key).collect::<Vec<_>>(), ["parts-next-changed", "parts-next-new"]);
    }

    const CHANGED: &str = "parts-next-changed";
    const NEW: &str = "parts-next-new";

    /// The part that is open after each press on this count, which begins with this one open.
    fn opened_by(rt: &mut Runtime<AppState>, count: &str, from: Option<usize>, presses: usize) -> Vec<usize> {
        if let Some(from) = from {
            click(rt, &format!("part-open{from}"));
        }
        let mut press = || {
            click(rt, count);
            rt.state.parts.part.expect("an open part")
        };
        (0..presses).map(|_| press()).collect()
    }

    #[test]
    fn a_press_on_the_changed_ones_opens_the_next_of_them_below_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let changed = [(2, 2, &[true][..]), (3, 1, &[true]), (4, 2, &[true]), (6, 2, &[true])];
        for (from, opened) in [
            (None, [2, 4, 6, 2]),
            (Some(1), [2, 4, 6, 2]),
            (Some(2), [4, 6, 2, 4]),
            (Some(3), [4, 6, 2, 4]),
            (Some(6), [2, 4, 6, 2]),
            (Some(7), [2, 4, 6, 2]),
        ] {
            assert_eq!(opened_by(&mut with_takes(7, &changed), CHANGED, from, 4), opened, "from {from:?}");
        }
    }

    #[test]
    fn a_press_on_those_not_played_yet_opens_the_next_of_them_below_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let new = [(1, 2, &[false][..]), (3, 2, &[true]), (4, 1, &[false]), (5, 3, &[false, true])];
        for (from, opened) in [
            (None, [1, 4, 5, 1]),
            (Some(1), [4, 5, 1, 4]),
            (Some(3), [4, 5, 1, 4]),
            (Some(5), [1, 4, 5, 1]),
            (Some(6), [1, 4, 5, 1]),
        ] {
            assert_eq!(opened_by(&mut with_takes(6, &new), NEW, from, 4), opened, "from {from:?}");
        }
    }

    #[test]
    fn a_press_brings_the_next_part_to_the_screen_however_far_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(1000, &[(3, 2, &[true]), (700, 2, &[true]), (999, 2, &[true])]);
        for part in [3, 700, 999, 3] {
            assert_eq!(opened_by(&mut rt, CHANGED, None, 1), [part]);
            rt.settle_all();
            redraw(&mut rt);
            assert!(is_seen(&rt, part), "{part}");
        }
    }

    #[test]
    fn a_press_brings_the_only_one_back_to_the_screen_when_it_is_open_already() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(200, &[(3, 2, &[true])]);
        assert_eq!(opened_by(&mut rt, CHANGED, None, 1), [3]);
        wheel_to_the_end(&mut rt);
        assert!(!is_seen(&rt, 3));
        assert_eq!(opened_by(&mut rt, CHANGED, None, 1), [3]);
        rt.settle_all();
        redraw(&mut rt);
        assert!(is_seen(&rt, 3));
    }

    #[test]
    fn a_press_leaves_the_list_where_the_user_scrolls_it_afterward() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(200, &[(3, 2, &[true])]);
        click(&mut rt, CHANGED);
        let on_the_screen = |rt: &mut Runtime<AppState>| {
            rt.settle_all();
            redraw(rt);
            all_seen(rt)
        };
        assert!(on_the_screen(&mut rt).contains(&3));
        wheel_to_the_end(&mut rt);
        let scrolled_to = on_the_screen(&mut rt);
        assert!(scrolled_to[0] > 150 && scrolled_to.contains(&200), "{scrolled_to:?}");
        shell::set_screen(&mut rt.state, Screen::Queue);
        assert!(on_the_screen(&mut rt).is_empty(), "the queue is on the screen");
        shell::set_screen(&mut rt.state, Screen::Speak);
        assert_eq!(on_the_screen(&mut rt), scrolled_to);
    }

    #[test]
    fn a_press_hands_in_what_was_typed_in_the_part_that_closes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(3, &[(3, 2, &[true])]);
        click(&mut rt, "part-open1");
        write(&mut rt, "Good day.");
        assert_eq!(opened_by(&mut rt, CHANGED, None, 1), [3]);
        rest(&mut rt, 0.0);
        let note = json!({ "path": "/o/a.wav", "sha256": "a1", "part": 1, "edit": { "text": "Good day." } });
        assert_eq!(asked(&rt.state).last(), Some(&("parts.note", &note)));
    }

    #[test]
    fn the_focus_stays_on_the_count_so_that_the_space_bar_goes_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(5, &[(2, 2, &[true]), (3, 2, &[true]), (5, 2, &[true])]);
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        tab_to(&mut rt, CHANGED);
        for part in [2, 3, 5, 2] {
            type_key(&mut rt, Key::Text(" ".into()));
            assert_eq!((open_parts(&rt), focused(&rt)), (vec![part], vec![CHANGED.to_owned()]));
        }
    }

    /// The state of a second part.
    fn with_a_new_take() -> Value {
        json!([{ "part": 2, "takes": [{ "take": 2, "text": "Hi.", "played": false }], "chosen": 2 }])
    }

    #[test]
    fn a_press_right_after_another_result_opened_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(3, &[(3, 2, &[true])]);
        let [count] = places(&mut rt, [CHANGED]);
        let changed = |sha256: &str| {
            let mut answer = with_parts_of("/o/b.wav", sha256).unwrap();
            answer["state"] = with_a_new_take();
            protocol::parse_result(answer).unwrap()
        };
        crate::ui::parts::show(&mut rt.state, Some(changed("b2")));
        press_at(&mut rt, count);
        redraw(&mut rt);
        assert_eq!((open_parts(&rt), line(&rt).as_str()), (vec![], "2 parts · 1 changed · 1 not played yet"));
        click(&mut rt, CHANGED);
        assert_eq!(open_parts(&rt), [2]);
    }

    #[test]
    fn a_press_right_after_the_last_such_take_went_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(3, &[(3, 2, &[false])]);
        let [count] = places(&mut rt, [NEW]);
        rt.state.parts.takes.get_mut(&3).unwrap().played(2);
        press_at(&mut rt, count);
        redraw(&mut rt);
        assert_eq!((open_parts(&rt), line(&rt).as_str()), (vec![], "3 parts · 1 changed"));
    }

    /// The user selects these parts and presses Make again.
    fn make_again(rt: &mut Runtime<AppState>, parts: &[usize]) {
        for part in parts {
            click(rt, &format!("part-select{part}"));
        }
        click(rt, "parts-again");
    }

    /// The task that waits is being made now.
    fn begin(rt: &mut Runtime<AppState>, folder: &Folder) {
        assert!(queue::pump(&mut rt.state));
        queue::save_to(&mut rt.state, folder);
        let id = last_id(rt);
        assert_eq!(asked(&rt.state)[id as usize - 1].0, "parts.make");
        answer(rt, id, Ok(json!({ "job": "job-1" })));
    }

    #[test]
    fn the_line_says_the_place_in_the_task_that_is_being_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(9, &[(1, 2, &[false])]);
        make_again(&mut rt, &[4, 7, 9]);
        make_again(&mut rt, &[2]);
        assert_eq!(line(&rt), "9 parts · 1 changed · 1 not played yet", "while it waits");
        begin(&mut rt, &Folder::new("line-place"));
        assert_eq!(line(&rt), "Making part 1 of 4");
        for (act, place) in [(first_made as fn(&mut AppState), 2), (first_skipped, 3), (first_made, 4), (first_made, 4)]
        {
            act(&mut rt.state);
            redraw(&mut rt);
            assert_eq!(line(&rt), format!("Making part {place} of 4"));
        }
        all_done(&mut rt.state);
        redraw(&mut rt);
        assert_eq!(line(&rt), "9 parts · 4 changed · 4 not played yet");
    }

    #[test]
    fn a_task_that_goes_on_after_a_restart_of_the_app_says_the_place_it_had() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("line-restart");
        let mut last = with_takes(9, &[]);
        make_again(&mut last, &[4, 7, 9]);
        begin(&mut last, &folder);
        first_made(&mut last.state);
        queue::save_to(&mut last.state, &folder);
        let mut rt = with_takes(9, &[]);
        assert!(rt.state.queue.follow(&folder.dir(), || Some(folder.path())));
        redraw(&mut rt);
        assert_eq!(line(&rt), "9 parts", "while it waits");
        begin(&mut rt, &folder);
        assert_eq!(line(&rt), "Making part 2 of 3");
    }

    /// The line on the card of the result.
    fn card(rt: &Runtime<AppState>) -> Option<String> {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some("parts-new1"))?.text
    }

    const NOT_SAVED: &str = "New takes in 1 part, not saved";

    #[test]
    fn a_card_says_how_far_the_task_of_its_closed_parts_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(9, &[(1, 2, &[false])]);
        make_again(&mut rt, &[4, 7]);
        assert_eq!(card(&rt), None, "the parts are open");
        click(&mut rt, "parts-back");
        assert_eq!(card(&rt).as_deref(), Some("Waiting in the queue"));
        rt.state.queue.paused = true;
        redraw(&mut rt);
        assert_eq!(card(&rt).as_deref(), Some("Waiting in the queue"), "the queue is paused");
        rt.state.queue.paused = false;
        begin(&mut rt, &Folder::new("card-place"));
        assert_eq!(card(&rt).as_deref(), Some("Making part 1 of 2"));
        first_made(&mut rt.state);
        redraw(&mut rt);
        assert_eq!(card(&rt).as_deref(), Some("Making part 2 of 2"));
        first_made(&mut rt.state);
        all_done(&mut rt.state);
        redraw(&mut rt);
        assert_eq!(card(&rt).as_deref(), Some("New takes in 3 parts, not saved"));
    }

    #[test]
    fn a_card_says_that_a_task_waits_after_a_restart_of_the_app_with_a_paused_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("card-restart");
        let mut last = with_takes(9, &[]);
        make_again(&mut last, &[4, 7, 9]);
        begin(&mut last, &folder);
        first_made(&mut last.state);
        last.state.queue.set_paused(true);
        queue::save_to(&mut last.state, &folder);
        let mut rt = ready();
        rt.state.speak.takes[0].takes = 1;
        assert!(rt.state.queue.follow(&folder.dir(), || Some(folder.path())));
        redraw(&mut rt);
        assert!(rt.state.queue.paused);
        assert_eq!(card(&rt).as_deref(), Some("Waiting in the queue"));
        rt.state.queue.set_paused(false);
        begin(&mut rt, &folder);
        assert_eq!(card(&rt).as_deref(), Some("Making part 2 of 3"));
    }

    #[test]
    fn a_card_says_nothing_of_a_task_of_another_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, sha256) in [("/o/b.wav", "b2"), ("/o/a.wav", "b2"), ("/o/b.wav", "a1")] {
            for takes in [0, 1] {
                let mut rt = ready();
                rt.state.speak.takes[0].takes = takes;
                let sent = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
                let task = rt.state.queue.add_job(task_of(path, sha256, sent), 1.0);
                for is_made in [false, true] {
                    if is_made {
                        rt.state.queue.started(task);
                    }
                    redraw(&mut rt);
                    assert_eq!(card(&rt).as_deref(), (takes > 0).then_some(NOT_SAVED), "{path} {sha256} {is_made}");
                }
            }
        }
    }

    #[test]
    fn the_line_says_nothing_of_a_task_of_another_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, sha256) in [("/o/b.wav", "b2"), ("/o/a.wav", "b2"), ("/o/b.wav", "a1")] {
            let mut rt = with_takes(3, &[(1, 2, &[true])]);
            let sent = json!([{ "id": "a", "part": 2, "text": "Dos." }]);
            let task = rt.state.queue.add_job(task_of(path, sha256, sent), 1.0);
            rt.state.queue.started(task);
            redraw(&mut rt);
            assert_eq!(line(&rt), "3 parts · 1 changed", "{path} {sha256}");
        }
    }

    #[test]
    fn a_screen_reader_hears_the_progress_as_a_text_without_its_bar() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(3, &[(1, 2, &[true])]);
        make_again(&mut rt, &[2, 3]);
        begin(&mut rt, &Folder::new("line-heard"));
        let heard = heard(&rt);
        assert_eq!(heard.iter().map(|(_, name)| name.as_str()).collect::<Vec<_>>(), ["Making part 1 of 2"]);
        assert_ne!(heard[0].0, "button");
        assert!(rt.elements().iter().any(|e| e.key.as_deref() == Some("parts-progress")), "the bar");
        assert_eq!(node(&rt, "parts-progress"), None);
    }

    /// 200 parts, of which part 100 has a new take, is open and on the screen, and the focus is on this count, by the
    /// keyboard.
    fn on_a_count(count: &str) -> Runtime<AppState> {
        let mut rt = with_takes(200, &[(100, 2, &[false])]);
        click(&mut rt, count);
        for shift in [false, true] {
            rt.key(KeyEvent { key: Key::Tab, mods: Mods { shift, ..Mods::default() } });
            redraw(&mut rt);
        }
        type_key(&mut rt, Key::Text(" ".into()));
        rt.settle_all();
        redraw(&mut rt);
        assert_eq!((rt.state.parts.part, focused(&rt)), (Some(100), vec![count.to_owned()]));
        rt
    }

    fn is_played(rt: &mut Runtime<AppState>) {
        rt.state.parts.takes.get_mut(&100).unwrap().played(2);
        redraw(rt);
    }

    #[test]
    fn the_focus_of_a_count_goes_to_the_row_of_the_open_part_as_the_count_goes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for count in [CHANGED, NEW] {
            let mut rt = on_a_count(count);
            if count == NEW {
                is_played(&mut rt);
            } else {
                rt.state.parts.takes.get_mut(&100).unwrap().choose(1);
                redraw(&mut rt);
            }
            let ringed: Vec<_> = rt.elements().into_iter().filter(|e| e.focus_visible).filter_map(|e| e.key).collect();
            assert_eq!((focused(&rt), ringed), (vec!["part-open100".into()], vec!["part-open100".into()]), "{count}");
        }
    }

    #[test]
    fn the_focus_of_a_count_goes_to_the_row_of_the_open_part_as_its_task_is_being_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for count in [CHANGED, NEW] {
            let mut rt = on_a_count(count);
            let task = rt.state.queue.add_job(task_of("/o/a.wav", "a1", json!([{ "id": "a", "part": 2 }])), 1.0);
            rt.state.queue.started(task);
            redraw(&mut rt);
            assert_eq!((line(&rt).as_str(), focused(&rt)), ("Making part 1 of 1", vec!["part-open100".into()]));
        }
    }

    #[test]
    fn the_focus_of_a_count_goes_to_a_row_on_the_screen_when_the_open_part_is_not_there() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (wheel, last) in [(-1e6, true), (1e6, false)] {
            let mut rt = on_a_count(NEW);
            let (x, y) = rt.find("parts-list").unwrap();
            rt.wheel(x, y, wheel);
            redraw(&mut rt);
            is_played(&mut rt);
            let focus = focused(&rt)[0].strip_prefix("part-open").and_then(|part| part.parse().ok()).expect("a row");
            assert!(is_seen(&rt, focus) && (focus > 100) == last, "{focus}");
        }
    }

    #[test]
    fn the_focus_of_a_count_goes_to_the_first_row_on_the_screen_when_no_part_is_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(200, &[(100, 2, &[false])]);
        tab_to(&mut rt, "part-open1");
        type_key(&mut rt, Key::End);
        tab_to(&mut rt, NEW);
        is_played(&mut rt);
        let first = (1..=200).find(|part| is_seen(&rt, *part)).unwrap();
        assert_eq!((focused(&rt), is_seen(&rt, 200)), (vec![format!("part-open{first}")], true));
    }

    #[test]
    fn the_list_stays_in_its_place_as_a_count_goes_beside_an_open_row_that_is_higher_than_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = on_a_count(NEW);
        for take in 3..16 {
            let made = demo_take(take, "Hi.", true);
            rt.state.parts.takes.get_mut(&100).unwrap().made(made);
        }
        redraw(&mut rt);
        let (x, y) = rt.find("parts-list").unwrap();
        rt.wheel(x, y, rt.state.parts.scrolled() - (99.0 * 50.0 + 100.0));
        redraw(&mut rt);
        let before = rt.state.parts.scrolled();
        assert_eq!((before, all_seen(&rt)), (5050.0, vec![]));
        is_played(&mut rt);
        rest(&mut rt, 1.0);
        assert_eq!((focused(&rt), rt.state.parts.scrolled()), (vec!["part-open100".into()], before));
    }

    #[test]
    fn a_count_that_another_result_has_not_leaves_its_focus_on_the_way_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (sha256, state) in [("b2", json!([])), ("a1", json!([])), ("b2", with_a_new_take())] {
            let mut rt = on_a_count(NEW);
            let mut other = with_parts_of("/o/b.wav", sha256).unwrap();
            other["state"] = state;
            crate::ui::parts::show(&mut rt.state, Some(protocol::parse_result(other).unwrap()));
            redraw(&mut rt);
            assert_eq!(focused(&rt), ["parts-back"], "{}", line(&rt));
        }
    }

    #[test]
    fn a_count_leaves_the_focus_to_what_the_user_goes_on_to() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = on_a_count(NEW);
        type_key(&mut rt, Key::Tab);
        assert_ne!(focused(&rt), [NEW]);
        let next = focused(&rt);
        is_played(&mut rt);
        assert_eq!(focused(&rt), next);
    }

    /// 1,000 parts, all with a new take that is not played yet, and all selected.
    fn a_thousand_of_each() -> Runtime<AppState> {
        let mut rt = with_takes(1000, &[]);
        for part in 1..=1000 {
            let take = demo_take(2, "Hi.", false);
            rt.state.parts.takes.entry(part).or_default().made(take);
            rt.state.parts.selection.set_by_user(part, true);
        }
        rt
    }

    #[test]
    fn the_line_and_its_buttons_fit_in_the_narrowest_window_in_every_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_of_each();
        rt.set_viewport((1040.0, 620.0), 1.0);
        for lang in Lang::ALL {
            set_for_thread(lang);
            redraw(&mut rt);
            rt.settle_all();
            redraw(&mut rt);
            let place = |key: &str| {
                let [x, y, w, h] = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap().rect;
                [x, y, x + w, y + h]
            };
            let [view, again, save, ends] = ["parts-view", "parts-again", "parts-save", "parts-next-new"].map(place);
            let fits: Vec<_> = rt.text_fits().into_iter().filter(|f| f.path.contains("/parts-line")).collect();
            let whole = |f: &&TextFit| f.ink[0] <= f.inner[2] - f.inner[0] + 0.5 && !f.elided;
            assert_eq!(fits.iter().filter(whole).count(), 5, "{}: whole texts", lang.code());
            let buttons = rt
                .text_fits()
                .into_iter()
                .filter(|f| ["/parts-again/", "/parts-save/"].iter().any(|key| f.path.contains(key)));
            assert_eq!(buttons.filter(|f| whole(&f)).count(), 2, "{}: whole buttons", lang.code());
            let level = |f: &TextFit| f.inner[1] < fits[0].inner[3] && fits[0].inner[1] < f.inner[3];
            assert!(fits.iter().all(level), "{}: not one line", lang.code());
            let apart = (ends[2] <= again[0] || ends[3] <= again[1]) && again[2] <= save[0] && again[1] == save[1];
            let inside = [again, save, ends].iter().all(|at| at[0] > view[0] && at[2] < view[2] && at[3] < view[3]);
            assert!(apart && inside, "{}: {ends:?}, {again:?} and {save:?} in {view:?}", lang.code());
        }
    }

    /// For each language the line with the same number three times, by the numbers that say it so.
    type Forms = (Lang, &'static [(&'static [usize], &'static str)]);

    const FORMS: [Forms; 16] = [
        (
            Lang::En,
            &[
                (&[1], "{n} part, {n} changed, {n} not played yet"),
                (MORE, "{n} parts, {n} changed, {n} not played yet"),
            ],
        ),
        (
            Lang::Uk,
            &[
                (&[1, 21, 101], "{n} частина, {n} змінена, {n} ще не прослухана"),
                (&[2, 3, 24], "{n} частини, {n} змінені, {n} ще не прослухані"),
                (&[5, 11, 12, 111], "{n} частин, {n} змінено, {n} ще не прослухано"),
            ],
        ),
        (
            Lang::Ru,
            &[
                (&[1, 21, 101], "{n} часть, {n} изменена, {n} ещё не прослушана"),
                (&[2, 3, 24], "{n} части, {n} изменены, {n} ещё не прослушаны"),
                (&[5, 11, 12, 111], "{n} частей, {n} изменено, {n} ещё не прослушано"),
            ],
        ),
        (
            Lang::De,
            &[
                (&[1], "{n} Teil, {n} geändert, {n} noch nicht abgespielt"),
                (MORE, "{n} Teile, {n} geändert, {n} noch nicht abgespielt"),
            ],
        ),
        (
            Lang::Fr,
            &[
                (&[1], "{n} partie, {n} modifiée, {n} pas encore écoutée"),
                (MORE, "{n} parties, {n} modifiées, {n} pas encore écoutées"),
            ],
        ),
        (
            Lang::Es,
            &[
                (&[1], "{n} parte, {n} cambiada, {n} aún sin escuchar"),
                (MORE, "{n} partes, {n} cambiadas, {n} aún sin escuchar"),
            ],
        ),
        (
            Lang::It,
            &[
                (&[1], "{n} parte, {n} modificata, {n} non ancora ascoltata"),
                (MORE, "{n} parti, {n} modificate, {n} non ancora ascoltate"),
            ],
        ),
        (Lang::Ja, &[(ANY, "{n}パート, {n} 件変更済み, {n} 件未再生")]),
        (Lang::ZhHans, &[(ANY, "{n} 段, 已更改 {n} 段, {n} 段尚未播放")]),
        (
            Lang::PtBr,
            &[
                (&[1], "{n} parte, {n} alterada, {n} ainda não ouvida"),
                (MORE, "{n} partes, {n} alteradas, {n} ainda não ouvidas"),
            ],
        ),
        (Lang::Ko, &[(ANY, "{n}개 파트, {n}개 변경됨, {n}개 아직 재생 안 됨")]),
        (
            Lang::Hi,
            &[
                (&[1], "{n} भाग, {n} बदला गया, {n} अभी तक नहीं सुना गया"),
                (MORE, "{n} भाग, {n} बदले गए, {n} अभी तक नहीं सुने गए"),
            ],
        ),
        (Lang::Tr, &[(ANY, "{n} parça, {n} değiştirildi, {n} henüz dinlenmedi")]),
        (
            Lang::Pl,
            &[
                (&[1], "{n} część, {n} zmieniona, {n} jeszcze nieodsłuchana"),
                (&[2, 3, 24], "{n} części, {n} zmienione, {n} jeszcze nieodsłuchane"),
                (&[5, 11, 12, 21, 101], "{n} części, {n} zmienionych, {n} jeszcze nieodsłuchanych"),
            ],
        ),
        (Lang::Id, &[(ANY, "{n} bagian, {n} diubah, {n} belum diputar")]),
        (
            Lang::Cs,
            &[
                (&[1], "{n} část, {n} změněná, {n} ještě nepřehraná"),
                (&[2, 3, 4], "{n} části, {n} změněné, {n} ještě nepřehrané"),
                (&[5, 11, 21, 22, 101], "{n} částí, {n} změněných, {n} ještě nepřehraných"),
            ],
        ),
    ];

    const MORE: &[usize] = &[2, 5, 11, 21, 101];
    const ANY: &[usize] = &[1, 2, 5, 11, 21, 101];

    #[test]
    fn the_counts_have_the_plural_forms_of_every_language() {
        assert!(Lang::ALL.iter().all(|lang| FORMS.iter().any(|(of, _)| of == lang)));
        for (lang, forms) in FORMS {
            set_for_thread(lang);
            for (numbers, line) in forms {
                for n in *numbers {
                    assert_eq!(said(*n, *n, *n).join(", "), line.replace("{n}", &n.to_string()), "{}", lang.code());
                }
            }
        }
    }
}
