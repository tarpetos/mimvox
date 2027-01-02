//! Keeps the focus among the rows on the screen when the row of a button is no longer built, or a count is gone.

use super::lock;
use super::scale::Places;
use crate::state::AppState;
use crate::ui::{playbar, speak};
use rune::{El, Key, KeyEvent, Mods, Tx, el};

/// The button that the mouse pressed last has the focus without a ring: Space is for what plays then, as with no focus.
pub(super) fn space_of_the_player(s: &mut AppState, key: &KeyEvent, tx: &mut Tx) -> bool {
    let space = matches!(&key.key, Key::Text(text) if text == " ") && key.mods == Mods::default();
    if !space || tx.focus_visible() || tx.text_focused() {
        return false;
    }
    playbar::on_window_key(s, key, tx);
    true
}

/// Its own for each opening, so that the focus does not go from a row of one result to a row of another.
fn landing_key(opening: u64) -> String {
    format!("parts-landing-{opening}")
}

/// Rune puts the focus of a row that it removes here, not on any button near it, and [`keep`] takes it on from here in
/// the same frame.
pub(super) fn landing(opening: u64) -> El {
    el().key(landing_key(opening))
        .pin(Some(0.0), Some(0.0), None, None)
        .size(1.0, 1.0)
        .focusable(true)
        .tab_index(-1)
        .a11y_hidden()
}

/// `button` is in the row of this part, and its focus goes to `part-<name><number>` of the nearest row on the screen
/// where that is on, or else to the line of the nearest one.
pub(super) fn keep(button: El, name: &'static str, number: usize, places: Places, opening: u64) -> El {
    let landing = landing_key(opening);
    button.focus_return(landing.clone()).on_focus_change(move |_: &mut AppState, _, tx: &mut Tx| {
        if tx.focused() != Some(landing.as_str()) {
            // Otherwise the view would run once more each time.
            return tx.live_only();
        }
        let ring = tx.focus_visible();
        tx.read_layout(format!("part{number}"), move |s: &mut AppState, row, tx| {
            let Some([_, y, ..]) = row else { return };
            // A row that glides shut can leave the list beyond its end for now.
            let offset = (places.top + places.of(number).0 - y).min(places.all - places.seen);
            let rows = places.seen_from(number, offset);
            // Only the checkbox of a row can be off.
            let on = rows.iter().find(|row| name != "select" || lock::of(s, **row).is_none());
            let (name, to) = on.map_or(("open", rows[0]), |row| (name, *row));
            let button = format!("part-{name}{to}");
            let at_the_end = offset > places.all - places.seen - 0.5;
            if ring && at_the_end && places.of(to).0 < offset - 0.5 {
                // The line of a last row higher than the list. Else the list would move against the wheel or a drag.
                tx.scroll_into_view_in("parts-list", button.clone());
            }
            tx.focus_when_shown(button, ring);
        });
    })
}

/// `count` leaves when none is left or a task is being made. Its focus goes to the row of the open part, or to the
/// nearest one on the screen: beside it are buttons that do something else.
pub(super) fn from_count(count: El, places: Places, opening: u64) -> El {
    let landing = landing_key(opening);
    count.focus_return(landing.clone()).on_focus_change(move |s: &mut AppState, _, tx: &mut Tx| {
        if tx.focused() != Some(landing.as_str()) {
            return tx.live_only();
        }
        let to = places.seen_from(s.parts.part.unwrap_or(1), s.parts.scrolled())[0];
        tx.focus_when_shown(format!("part-open{to}"), tx.focus_visible());
    })
}

/// Tab from the text of a part whose row is not built, which Rune would begin at the first stop of the window. The
/// focus goes on before the next key does; a Tab sent again would come after all keys of the same frame.
pub(super) fn tab_from_text(s: &mut AppState, key: &KeyEvent, tx: &mut Tx, number: usize) -> bool {
    let back = key.mods.shift;
    if key.key != Key::Tab || key.mods != (Mods { shift: back, ..Mods::default() }) {
        return false;
    }
    tx.scroll_into_view_in("parts-list", format!("part{number}"));
    if back {
        tx.focus_when_shown(format!("part-open{number}"), true);
    } else {
        // The first tool that is on.
        let first = s.text_box().and_then(|shown| {
            let [undo, redo] = [true, false].map(|back| shown.can_step(back));
            let stress = speak::can_stress(s, &shown);
            let tools =
                [("speak-undo", undo), ("speak-redo", redo), ("speak-stress", stress), ("speak-marks", !shown.locked)];
            tools.into_iter().find(|(_, on)| *on)
        });
        // The checkbox of the next row can be off, too.
        let next = || format!("part-play{}", s.parts.count().min(number + 1));
        tx.focus_when_shown(first.map_or_else(next, |(tool, _)| tool.to_owned()), true);
    }
    true
}

#[cfg(test)]
mod tests {
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::tests::{
        a_thousand_parts, all_seen, answer, click, focused, is_seen, opened, press_the_stress_shortcut, ready_with_two,
        redraw, tab_to, type_key, wheel_to_the_end, with_parts,
    };
    use crate::ui::parts::turn::tests::task_of;
    use crate::ui::parts::{demo_take, press};
    use rune::runtime::Runtime;
    use rune::{Key, KeyEvent, Mods, TextEdit};
    use serde_json::json;

    /// 1,000 parts, of which the button of one has the focus, by the keyboard.
    fn with_the_focus_on(button: &str) -> Runtime<AppState> {
        let mut rt = a_thousand_parts();
        tab_to(&mut rt, button);
        rt
    }

    /// The first and the last part whose whole row is on the screen.
    fn on_the_screen(rt: &Runtime<AppState>) -> [usize; 2] {
        let seen = all_seen(rt);
        [seen[0], seen[seen.len() - 1]]
    }

    fn wheel(rt: &mut Runtime<AppState>, down: f32) {
        let (x, y) = rt.find("parts-list").unwrap();
        rt.wheel(x, y, -down);
        redraw(rt);
    }

    #[test]
    fn end_brings_the_focus_to_the_same_button_of_the_first_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in ["part-select", "part-play", "part-open"] {
            let mut rt = with_the_focus_on(&format!("{button}3"));
            type_key(&mut rt, Key::End);
            let [first, last] = on_the_screen(&rt);
            assert_eq!(last, 1000);
            assert_eq!(focused(&rt), [format!("{button}{first}")]);
        }
    }

    /// The task of these parts waits.
    fn lock(rt: &mut Runtime<AppState>, parts: impl IntoIterator<Item = usize>) {
        let parts: Vec<_> =
            parts.into_iter().map(|n| json!({ "id": n.to_string(), "part": n, "text": "Hi." })).collect();
        rt.state.queue.add_job(task_of("/o/a.wav", "a1", json!(parts)), 1.0);
        redraw(rt);
    }

    #[test]
    fn end_brings_the_focus_of_a_checkbox_to_the_nearest_one_that_is_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-select3");
        lock(&mut rt, 900..=992);
        type_key(&mut rt, Key::End);
        assert!(on_the_screen(&rt)[0] < 992, "{:?}", on_the_screen(&rt));
        assert_eq!(focused(&rt), ["part-select993"]);
    }

    #[test]
    fn home_brings_the_focus_of_a_checkbox_to_the_nearest_one_that_is_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-select3");
        type_key(&mut rt, Key::End);
        lock(&mut rt, 5..=100);
        type_key(&mut rt, Key::Home);
        assert!(on_the_screen(&rt)[1] > 5, "{:?}", on_the_screen(&rt));
        assert_eq!(focused(&rt), ["part-select4"]);
    }

    #[test]
    fn end_brings_the_focus_of_a_checkbox_to_the_line_of_the_first_row_when_no_checkbox_there_is_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-select3");
        lock(&mut rt, 900..=1000);
        type_key(&mut rt, Key::End);
        assert_eq!(focused(&rt), [format!("part-open{}", on_the_screen(&rt)[0])]);
    }

    #[test]
    fn end_brings_the_focus_of_the_other_buttons_to_a_locked_row_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in ["part-play", "part-open"] {
            let mut rt = with_the_focus_on(&format!("{button}3"));
            lock(&mut rt, 900..=1000);
            type_key(&mut rt, Key::End);
            assert_eq!(focused(&rt), [format!("{button}{}", on_the_screen(&rt)[0])]);
        }
    }

    /// 100 parts, of which this one is open with so many new takes, with the list at its top.
    fn with_one_open(number: usize, takes: u32) -> Runtime<AppState> {
        let mut rt = opened(json!(vec![json!({ "original": "Hello." }); 100]));
        press(&mut rt.state, number);
        for take in 2..2 + takes {
            let made = demo_take(take, "Hi.", true);
            rt.state.parts.takes.entry(number).or_default().made(made);
        }
        redraw(&mut rt);
        rt
    }

    /// What of this element is on the screen, and its place, both from top to bottom.
    fn stretches(rt: &Runtime<AppState>, key: &str) -> [[f32; 2]; 2] {
        let it =
            rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}"));
        [it.visible, it.rect].map(|[_, y, _, h]| [y, y + h])
    }

    #[test]
    fn end_shows_the_button_with_the_focus_in_a_last_row_that_is_higher_than_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (from, locked, to) in [
            ("part-select3", false, "part-select100"),
            ("part-play3", false, "part-play100"),
            ("part-open3", false, "part-open100"),
            ("part-select3", true, "part-open100"),
            ("part-play3", true, "part-play100"),
            ("part-open3", true, "part-open100"),
        ] {
            let mut rt = with_one_open(100, 13);
            if locked {
                lock(&mut rt, [100]);
            }
            tab_to(&mut rt, from);
            type_key(&mut rt, Key::End);
            come_to_rest(&mut rt);
            assert_eq!(focused(&rt), [to], "{from}, locked: {locked}");
            let [seen, all] = stretches(&rt, to);
            assert_eq!(seen, all, "{to} from {from}, locked: {locked}");
            let [list, row] = ["parts-list", "part100"].map(|key| stretches(&rt, key)[1]);
            assert!(row[1] > list[1] && row[0] - list[0] < 14.0, "no further than needed: {row:?} in {list:?}");
        }
    }

    #[test]
    fn end_leaves_the_list_at_its_end_when_the_last_row_fits() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // The first whole row is another bit further down in each window.
        for height in (780..830).step_by(6) {
            for button in ["part-select", "part-play", "part-open"] {
                let mut rt = with_one_open(100, 1);
                rt.set_viewport((1320.0, height as f32), 1.0);
                redraw(&mut rt);
                tab_to(&mut rt, &format!("{button}3"));
                type_key(&mut rt, Key::End);
                come_to_rest(&mut rt);
                assert_eq!(focused(&rt), [format!("{button}{}", on_the_screen(&rt)[0])]);
                let [list, row] = ["parts-list", "part100"].map(|key| stretches(&rt, key)[1]);
                assert!((row[1] - list[1]).abs() < 0.5, "{row:?} in {list:?}, {height} high, {button}");
            }
        }
    }

    /// Each turn moves the list further down, by the wheel, the PageDown key or a drag of the scale.
    fn go_down(rt: &mut Runtime<AppState>, by: &str, turns: usize) -> Vec<f32> {
        let scale = stretches(rt, "parts-scale")[1];
        let x = rt.find("parts-scale").unwrap().0;
        if by == "drag" {
            rt.pointer_move(x, scale[0] + 10.0);
            rt.pointer_down(x, scale[0] + 10.0);
        }
        let turn = |turn| {
            match by {
                "wheel" => wheel(rt, 60.0),
                "page" => type_key(rt, Key::PageDown),
                _ => rt.pointer_move(x, scale[0] + 10.0 + 7.0 * turn as f32),
            }
            come_to_rest(rt);
            rt.state.parts.scrolled()
        };
        (1..=turns).map(turn).collect()
    }

    #[test]
    fn the_list_does_not_jump_back_as_the_focus_goes_to_an_open_row_that_is_higher_than_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let jumps = [("wheel", 21), ("page", 3), ("drag", 17)].map(|(by, turns)| {
            let mut rt = with_one_open(18, 30);
            tab_to(&mut rt, "part-select3");
            let tops = go_down(&mut rt, by, turns);
            assert_eq!((focused(&rt), all_seen(&rt)), (vec!["part-select18".into()], vec![]), "{by}: {tops:?}");
            tops.windows(2).filter(|tops| tops[1] <= tops[0]).map(<[f32]>::to_vec).collect::<Vec<_>>()
        });
        assert_eq!(jumps, [const { Vec::<Vec<f32>>::new() }; 3]);
    }

    #[test]
    fn the_pointer_brings_the_list_to_its_end_beside_a_last_row_that_is_higher_than_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let ends = [("click", "wheel"), ("click", "drag"), ("tab", "drag")].map(|(focus, by)| {
            let mut rt = with_one_open(100, 13);
            if focus == "click" {
                click(&mut rt, "part-select3");
            } else {
                tab_to(&mut rt, "part-select3");
            }
            if by == "wheel" {
                wheel_to_the_end(&mut rt);
            } else {
                let [x, y] = [rt.find("parts-scale").unwrap().0, stretches(&rt, "parts-scale")[1][0] + 10.0];
                rt.pointer_move(x, y);
                rt.pointer_down(x, y);
                rt.pointer_move(x, y + 1000.0);
            }
            come_to_rest(&mut rt);
            assert_eq!(focused(&rt), ["part-select100"], "{by} after {focus}");
            let [list, row] = ["parts-list", "part100"].map(|key| stretches(&rt, key)[1][1]);
            (row - list).round()
        });
        assert_eq!(ends, [0.0; 3]);
    }

    #[test]
    fn end_after_a_click_shows_the_button_with_the_focus_in_a_last_row_that_is_higher_than_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_one_open(100, 13);
        click(&mut rt, "part-select3");
        type_key(&mut rt, Key::End);
        come_to_rest(&mut rt);
        let [seen, all] = stretches(&rt, "part-select100");
        assert_eq!((focused(&rt), seen), (vec!["part-select100".into()], all));
    }

    /// The parts of a result that has these bytes take the place of the open ones.
    fn open_another(rt: &mut Runtime<AppState>, sha256: &str, count: usize) {
        let mut other = with_parts(count).unwrap();
        (other["path"], other["sha256"]) = ("/o/b.wav".into(), sha256.into());
        answer(rt, 2, Ok(other));
    }

    #[test]
    fn the_parts_of_another_result_put_the_focus_of_the_list_on_the_way_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (from, scrolled) in
            [("part-play1", false), ("part-open3", false), ("part-text", false), ("part-text", true)]
        {
            // The second is a copy of the open one.
            for (sha256, count) in [("b2", 2), ("a1", 1000)] {
                let mut rt = ready_with_two();
                click(&mut rt, "parts1");
                answer(&mut rt, 1, with_parts(1000));
                click(&mut rt, "part-open3");
                rt.settle_all();
                click(&mut rt, "parts2");
                tab_to(&mut rt, from);
                if scrolled {
                    wheel_to_the_end(&mut rt);
                }
                open_another(&mut rt, sha256, count);
                assert_eq!(focused(&rt), ["parts-back"], "{from} to {sha256}, scrolled: {scrolled}");
            }
        }
    }

    #[test]
    fn the_list_of_another_result_begins_at_its_top() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for sha256 in ["b2", "a1"] {
            let mut rt = ready_with_two();
            click(&mut rt, "parts1");
            answer(&mut rt, 1, with_parts(1000));
            wheel_to_the_end(&mut rt);
            click(&mut rt, "parts2");
            open_another(&mut rt, sha256, 1000);
            assert!(is_seen(&rt, 1), "{sha256}");
        }
    }

    /// 1,000 parts in the whole app, with the focus in the text of this one, whose row is built or not.
    fn in_the_text_of(number: usize, built: bool) -> Runtime<AppState> {
        let mut rt = a_thousand_parts();
        rt.poll = Some(crate::ui::shell::on_frame);
        rt.on_key = Some(crate::ui::on_key);
        if number == 1000 {
            wheel_to_the_end(&mut rt);
        }
        click(&mut rt, &format!("part-open{number}"));
        rt.settle_all();
        redraw(&mut rt);
        click(&mut rt, "part-text");
        if !built {
            wheel(&mut rt, if number == 1000 { -1e6 } else { 1e6 });
        }
        assert_eq!(rt.elements().iter().any(|e| e.key.as_deref() == Some("part-text")), built);
        rt
    }

    fn tab(shift: bool) -> KeyEvent {
        KeyEvent { key: Key::Tab, mods: Mods { shift, ..Mods::default() } }
    }

    #[test]
    fn tab_goes_on_from_the_text_of_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for number in [3, 1000] {
            for shift in [false, true] {
                let [near, far] = [true, false].map(|built| {
                    let mut rt = in_the_text_of(number, built);
                    rt.key(tab(shift));
                    come_to_rest(&mut rt);
                    (focused(&rt), is_seen(&rt, number))
                });
                assert_eq!(far, near, "part {number}, shift: {shift}");
                assert_ne!(far.0, ["part-text"]);
            }
        }
    }

    #[test]
    fn a_key_after_tab_does_not_reach_the_text_of_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (number, shift, to) in [
            (3, false, "speak-marks"),
            (3, true, "part-open3"),
            (1000, false, "speak-marks"),
            (1000, true, "part-open1000"),
        ] {
            let mut rt = in_the_text_of(number, false);
            // Both before the next frame.
            rt.key(tab(shift));
            rt.key(KeyEvent { key: Key::Text("x".into()), mods: Mods::default() });
            come_to_rest(&mut rt);
            assert_eq!((rt.state.parts.text.edit.text.as_str(), focused(&rt)), ("Hello.", vec![to.to_owned()]));
        }
    }

    #[test]
    fn tab_goes_on_to_the_first_tool_that_is_on_from_the_text_of_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (steps, tool) in [(0, "speak-marks"), (1, "speak-undo"), (2, "speak-redo")] {
            let [near, far] = [true, false].map(|built| {
                let mut rt = in_the_text_of(3, built);
                if steps > 0 {
                    rt.state.with_text_box(|input| input.edit.insert("Hm. "));
                }
                if steps == 2 {
                    crate::ui::normox::step(&mut rt.state, true);
                }
                redraw(&mut rt);
                rt.key(tab(false));
                come_to_rest(&mut rt);
                (focused(&rt), is_seen(&rt, 3))
            });
            assert_eq!((far, near), ((vec![tool.to_owned()], true), (vec![tool.to_owned()], true)));
        }
    }

    /// 1,000 parts in Russian, of which part 3 is open with a vowel to stress.
    fn in_a_russian_part(built: bool) -> Runtime<AppState> {
        let mut rt = in_the_text_of(3, true);
        rt.state.parts.open.as_mut().unwrap().record.language = "ru".into();
        rt.state.with_text_box(|input| input.edit = TextEdit::new("он"));
        redraw(&mut rt);
        click(&mut rt, "part-text");
        rt.state.with_text_box(|input| input.edit.set_caret(0));
        redraw(&mut rt);
        if !built {
            wheel(&mut rt, 1e6);
        }
        rt
    }

    #[test]
    fn tab_goes_on_to_the_stress_button_from_the_text_of_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let [near, far] = [true, false].map(|built| {
            let mut rt = in_a_russian_part(built);
            rt.key(tab(false));
            come_to_rest(&mut rt);
            focused(&rt)
        });
        assert_eq!((far, near), (vec!["speak-stress".to_owned()], vec!["speak-stress".to_owned()]));
    }

    #[test]
    fn the_stress_shortcut_changes_and_shows_the_text_of_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = in_a_russian_part(false);
        press_the_stress_shortcut(&mut rt);
        come_to_rest(&mut rt);
        assert_eq!((rt.state.parts.text.edit.text.as_str(), is_seen(&rt, 3)), ("о\u{301}н", true));
    }

    #[test]
    fn end_brings_the_focus_from_the_stress_button_to_the_line_of_the_first_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = in_a_russian_part(true);
        tab_to(&mut rt, "speak-stress");
        type_key(&mut rt, Key::End);
        assert_eq!(focused(&rt), [format!("part-open{}", on_the_screen(&rt)[0])]);
    }

    #[test]
    fn end_brings_the_focus_from_a_tool_to_the_line_of_the_first_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for tool in ["speak-undo", "speak-marks", "part-again3"] {
            let mut rt = in_the_text_of(3, true);
            rt.state.with_text_box(|input| input.edit.insert("Hm. "));
            redraw(&mut rt);
            tab_to(&mut rt, tool);
            type_key(&mut rt, Key::End);
            assert_eq!(focused(&rt), [format!("part-open{}", on_the_screen(&rt)[0])], "{tool}");
        }
    }

    #[test]
    fn a_click_on_the_way_back_right_after_tab_keeps_the_focus_in_speaks_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for number in [3, 1000] {
            let mut rt = in_the_text_of(number, false);
            let (x, y) = rt.find("parts-back").unwrap();
            // All before the next frame.
            rt.key(tab(false));
            rt.pointer_move(x, y);
            rt.pointer_down(x, y);
            rt.pointer_up(x, y);
            come_to_rest(&mut rt);
            assert_eq!(focused(&rt), ["speak-text"], "{number}");
        }
    }

    #[test]
    fn home_brings_the_focus_to_the_same_button_of_the_last_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in ["part-select", "part-play", "part-open"] {
            let mut rt = with_the_focus_on(&format!("{button}3"));
            type_key(&mut rt, Key::End);
            type_key(&mut rt, Key::Home);
            let [first, last] = on_the_screen(&rt);
            assert_eq!(first, 1);
            assert_eq!(focused(&rt), [format!("{button}{last}")]);
        }
    }

    #[test]
    fn a_press_at_the_end_of_the_scale_brings_the_focus_to_the_first_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        let scale = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("parts-scale")).unwrap().rect;
        let [x, y] = [scale[0] + 8.0, scale[1] + scale[3] - 0.5];
        rt.pointer_move(x, y);
        rt.pointer_down(x, y);
        redraw(&mut rt);
        rt.pointer_up(x, y);
        redraw(&mut rt);
        let [first, last] = on_the_screen(&rt);
        assert_eq!(last, 1000);
        assert_eq!(focused(&rt), [format!("part-open{first}")]);
    }

    #[test]
    fn the_wheel_takes_the_focus_along_once_its_row_is_no_longer_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        click(&mut rt, "part-open3");
        click(&mut rt, "part-open3");
        let mut passed = vec![3];
        for turn in 1..=60 {
            wheel(&mut rt, 200.0);
            let [button] = &focused(&rt)[..] else { panic!("{:?}", focused(&rt)) };
            let number: usize = button.strip_prefix("part-open").unwrap_or_else(|| panic!("{button}")).parse().unwrap();
            if passed.last() != Some(&number) {
                assert_eq!(number, on_the_screen(&rt)[0], "turn {turn}");
                passed.push(number);
            }
        }
        // 12,000 points down.
        assert_eq!(on_the_screen(&rt)[0], 241);
        assert!((3..20).contains(&passed.len()), "{passed:?}");
    }

    #[test]
    fn the_space_bar_after_end_opens_a_part_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        type_key(&mut rt, Key::End);
        let [first, _] = on_the_screen(&rt);
        type_key(&mut rt, Key::Text(" ".into()));
        let open: Vec<_> =
            rt.elements().into_iter().filter(|e| e.expanded == Some(true)).filter_map(|e| e.key).collect();
        assert_eq!(open, [format!("part-open{first}")]);
    }

    #[test]
    fn the_focus_ring_goes_along_with_a_focus_from_the_keyboard() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        type_key(&mut rt, Key::End);
        let [first, _] = on_the_screen(&rt);
        let ringed: Vec<_> = rt.elements().into_iter().filter(|e| e.focus_visible).filter_map(|e| e.key).collect();
        assert_eq!(ringed, [format!("part-open{first}")]);
    }

    #[test]
    fn a_row_that_is_still_built_keeps_the_focus() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        type_key(&mut rt, Key::PageDown);
        assert!(!is_seen(&rt, 3));
        assert_eq!(focused(&rt), ["part-open3"]);
    }

    #[test]
    fn the_height_of_an_open_row_counts_for_the_row_that_gets_the_focus() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        type_key(&mut rt, Key::Text(" ".into()));
        rt.settle_all();
        redraw(&mut rt);
        type_key(&mut rt, Key::End);
        let [first, last] = on_the_screen(&rt);
        assert_eq!((focused(&rt), last), (vec![format!("part-open{first}")], 1000));
        type_key(&mut rt, Key::Home);
        let [first, last] = on_the_screen(&rt);
        assert_eq!((focused(&rt), first), (vec![format!("part-open{last}")], 1));
        assert!(last < 13, "{last}");
    }

    /// The user presses Space and End, so many frames apart.
    fn space_then_end(rt: &mut Runtime<AppState>, frames: usize) {
        rt.key(KeyEvent { key: Key::Text(" ".into()), mods: Mods::default() });
        for _ in 0..frames {
            rt.frame(1.0 / 60.0);
        }
        rt.key(KeyEvent { key: Key::End, mods: Mods::default() });
        rt.frame(1.0 / 60.0);
    }

    fn come_to_rest(rt: &mut Runtime<AppState>) {
        for _ in 0..120 {
            rt.frame(1.0 / 60.0);
        }
    }

    #[test]
    fn end_goes_to_the_end_of_the_list_while_a_row_still_glides() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (closes, frames) in [(false, 0), (false, 1), (false, 5), (true, 0), (true, 1), (true, 5)] {
            let mut rt = with_the_focus_on("part-open3");
            if closes {
                type_key(&mut rt, Key::Text(" ".into()));
                come_to_rest(&mut rt);
            }
            space_then_end(&mut rt, frames);
            come_to_rest(&mut rt);
            let [first, last] = on_the_screen(&rt);
            let expected = (vec![format!("part-open{first}")], 1000);
            assert_eq!((focused(&rt), last), expected, "closes: {closes}, {frames} frames later");
        }
    }

    #[test]
    fn the_wheel_after_end_moves_the_list_away_from_its_end_while_a_row_still_glides() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_the_focus_on("part-open3");
        space_then_end(&mut rt, 1);
        wheel(&mut rt, -1000.0);
        come_to_rest(&mut rt);
        assert_eq!(on_the_screen(&rt)[1], 980);
    }
}
