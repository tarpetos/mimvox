//! Which parts are selected to be made again.

use super::{lock, save};
use crate::i18n::{t, tn};
use crate::state::AppState;
use crate::ui::theme::{Palette, ty};
use crate::ui::voices::kit;
use rune::{El, el, row, text};
use std::collections::{BTreeSet, HashMap};

/// Of a checkbox that is off, as of a button.
pub(super) const OFF: f32 = 0.42;

#[derive(Clone, Copy, PartialEq)]
enum By {
    User,
    /// A change of the text or of the spoken words.
    Change,
}

/// The numbers of the selected parts, and who selected them.
#[derive(Default)]
pub(super) struct Selection(HashMap<usize, By>);

impl Selection {
    pub(super) fn of_changed(parts: impl Iterator<Item = usize>) -> Self {
        Selection(parts.map(|part| (part, By::Change)).collect())
    }

    pub(super) fn has(&self, part: usize) -> bool {
        self.0.contains_key(&part)
    }

    /// In the order of the text.
    pub(super) fn all(&self) -> BTreeSet<usize> {
        self.0.keys().copied().collect()
    }

    /// The text or the spoken words of a part changed, and now it differs from its chosen take or not.
    pub(super) fn follow(&mut self, part: usize, differs: bool) {
        if differs {
            self.0.entry(part).or_insert(By::Change);
        } else if self.0.get(&part) == Some(&By::Change) {
            self.0.remove(&part);
        }
    }

    /// The part was sent and not made. Its select is that of its change, as long as there is one.
    pub(super) fn again(&mut self, part: usize, changed: bool) {
        self.0.insert(part, if changed { By::Change } else { By::User });
    }

    pub(super) fn set_by_user(&mut self, part: usize, selected: bool) {
        if selected {
            self.0.insert(part, By::User);
        } else {
            self.0.remove(&part);
        }
    }
}

/// The parts that Select all selects and deselects.
fn selectable(s: &AppState) -> Vec<usize> {
    if save::is_on(s) {
        return Vec::new();
    }
    let locked = lock::all(s);
    (1..=s.parts.count()).filter(|part| !locked.contains(part)).collect()
}

/// `None` when only some are.
fn all_selected(s: &AppState, parts: &[usize]) -> Option<bool> {
    match parts.iter().filter(|part| s.parts.selection.has(**part)).count() {
        0 => Some(false),
        selected if selected == parts.len() => Some(true),
        _ => None,
    }
}

/// All that can be.
pub(super) fn all_are_selected(s: &AppState) -> bool {
    all_selected(s, &selectable(s)) == Some(true)
}

pub(super) fn press(s: &mut AppState, part: usize) {
    let selection = &mut s.parts.selection;
    selection.set_by_user(part, !selection.has(part));
}

fn press_all(s: &mut AppState) {
    let selected = !all_are_selected(s);
    for part in selectable(s) {
        s.parts.selection.set_by_user(part, selected);
    }
}

/// The mark of a checkbox with room around it to press.
fn mark(p: Palette, selected: Option<bool>) -> El {
    el().size(28.0, 28.0).center().child(kit::check_mark(&p, selected))
}

pub(super) fn checkbox(s: &AppState, p: Palette, part: usize) -> El {
    let selected = s.parts.selection.has(part);
    let mark = mark(p, Some(selected))
        .key(format!("part-select{part}"))
        .role("checkbox")
        .label(tn("parts.again", 1, &[("n", &part)]))
        .checked(selected);
    if lock::of(s, part).is_some() {
        return mark.disabled(true).opacity(OFF);
    }
    mark.focusable(true).on_press(move |s| press(s, part))
}

pub(super) fn select_all(s: &AppState, p: Palette) -> El {
    let parts = selectable(s);
    let (label, selected) = (t("book.select_all"), all_selected(s, &parts));
    let line = row().key("parts-all").role("checkbox").label(label.clone());
    let line = match selected {
        Some(selected) => line.checked(selected),
        None => line.checked_mixed(),
    };
    let line =
        line.pr(8.0).gap(6.0).center_y().child(mark(p, selected)).child(text(label).font(ty::LABEL).color(p.text_dim));
    if parts.is_empty() { line.disabled(true).opacity(OFF) } else { line.focusable(true).on_press(press_all) }
}

#[cfg(test)]
mod tests {
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::tests::{
        a_lock, a_thousand_parts, answer, answer_in_words, click, five_kilometers, five_kilometers_in_two_places,
        last_id, node, open_parts, opened, over_a_number, read_as_one_place, ready, redraw, rest, second_changed,
        tab_to, three_parts, type_key, wheel_to_the_end, with_state, write,
    };
    use rune::runtime::{ElementInfo, Runtime};
    use rune::{Key, KeyEvent, Mods};
    use serde_json::{Value, json};

    /// What a screen reader has under `key`: that it is a checkbox, its name and whether it is selected.
    fn checkbox(rt: &Runtime<AppState>, key: &str) -> (String, &'static str) {
        let found = node(rt, key).unwrap_or_else(|| panic!("no {key}"));
        assert_eq!(found["role"], "check-box");
        let states: Vec<_> = found["states"].as_array().into_iter().flatten().map(|state| state.as_str()).collect();
        let state = ["checked", "mixed", "unchecked"].into_iter().find(|state| states.contains(&Some(state)));
        (found["name"].as_str().unwrap().to_owned(), state.expect("selected or not"))
    }

    /// The parts that are selected, of the first three.
    fn selected(rt: &Runtime<AppState>) -> Vec<usize> {
        (1..=3).filter(|part| checkbox(rt, &format!("part-select{part}")).1 == "checked").collect()
    }

    fn element(rt: &Runtime<AppState>, key: &str) -> ElementInfo {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}"))
    }

    #[test]
    fn each_row_has_a_checkbox_that_is_named_after_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = three_parts();
        for part in 1..=3 {
            let expected = (format!("Make part {part} again"), "unchecked");
            assert_eq!(checkbox(&rt, &format!("part-select{part}")), expected);
        }
    }

    #[test]
    fn a_press_on_the_checkbox_selects_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        click(&mut rt, "part-select2");
        assert_eq!(selected(&rt), [2]);
    }

    #[test]
    fn a_press_on_the_checkbox_of_a_selected_part_deselects_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for part in ["part-select2", "part-select3", "part-select2"] {
            click(&mut rt, part);
        }
        assert_eq!(selected(&rt), [3]);
    }

    #[test]
    fn the_space_bar_selects_the_part_whose_checkbox_has_the_focus() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        tab_to(&mut rt, "part-select2");
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!(selected(&rt), [2]);
    }

    #[test]
    fn a_press_on_the_checkbox_does_not_open_the_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        click(&mut rt, "part-select2");
        assert_eq!(open_parts(&rt), Vec::<usize>::new());
    }

    #[test]
    fn the_checkbox_is_the_first_thing_in_its_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = three_parts();
        let [x, _, w, _] = element(&rt, "part-select1").rect;
        let others =
            rt.elements().into_iter().filter(|e| e.path.contains("/part1/") && !e.path.contains("part-select1"));
        let others: Vec<_> = others.filter(|e| e.text.is_some() || e.role == "button").map(|e| e.rect[0]).collect();
        assert!(others.len() > 2 && others.iter().all(|other| *other >= x + w), "{x} to {}, {others:?}", x + w);
    }

    #[test]
    fn a_checkbox_can_be_pressed_on_28_points() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for [right, below] in [[1.0, 1.0], [27.0, 27.0]] {
            let [x, y, ..] = element(&rt, "part-select1").rect;
            rt.pointer_move(x + right, y + below);
            rt.pointer_down(x + right, y + below);
            rt.pointer_up(x + right, y + below);
            redraw(&mut rt);
            assert_eq!(selected(&rt).len(), usize::from(right < 2.0), "{right} to the right");
        }
    }

    #[test]
    fn a_row_with_a_selected_part_is_as_high_as_the_others() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!([{ "original": "Hello." }, { "original": "Bye." }]));
        click(&mut rt, "part-select2");
        assert_eq!(["part1", "part2"].map(|key| element(&rt, key).rect[3]), [44.0, 44.0]);
    }

    #[test]
    fn a_row_with_a_selected_part_has_another_color() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        let look = |rt: &Runtime<AppState>, key: &str| {
            let row = element(rt, key);
            (row.fill, row.border_color)
        };
        let plain = look(&rt, "part2");
        click(&mut rt, "part-select2");
        rt.settle_all();
        redraw(&mut rt);
        let (fill, border) = look(&rt, "part2");
        assert_eq!(look(&rt, "part1"), plain);
        assert!(fill != plain.0 && border != plain.1, "{fill:?}, {border:?}");
    }
    #[test]
    fn a_stress_in_the_text_of_a_part_selects_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_lock("ru", "en");
        let is_selected = |rt: &Runtime<AppState>| checkbox(rt, "part-select1").1 == "checked";
        let before = is_selected(&rt);
        click(&mut rt, "speak-stress");
        rest(&mut rt, 0.0);
        assert_eq!([before, is_selected(&rt)], [false, true]);
    }

    #[test]
    fn select_all_shows_whether_every_part_is_selected_or_only_some_are() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        let mut after = |parts: &[&str]| {
            parts.iter().for_each(|part| click(&mut rt, part));
            checkbox(&rt, "parts-all")
        };
        let shown =
            [after(&[]), after(&["part-select2"]), after(&["part-select1", "part-select3"]), after(&["part-select3"])];
        assert_eq!(shown, ["unchecked", "mixed", "checked", "mixed"].map(|state| ("Select all".to_owned(), state)));
    }

    #[test]
    fn a_press_on_select_all_selects_every_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for before in [&[][..], &["part-select2"]] {
            let mut rt = three_parts();
            before.iter().for_each(|part| click(&mut rt, part));
            click(&mut rt, "parts-all");
            assert_eq!(selected(&rt), [1, 2, 3], "{before:?}");
        }
    }

    #[test]
    fn a_press_on_select_all_with_every_part_selected_deselects_them() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        for part in 1..=3 {
            click(&mut rt, &format!("part-select{part}"));
        }
        click(&mut rt, "parts-all");
        assert_eq!(selected(&rt), Vec::<usize>::new());
    }

    #[test]
    fn select_all_selects_a_part_whose_row_is_not_built() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        click(&mut rt, "parts-all");
        wheel_to_the_end(&mut rt);
        assert_eq!(checkbox(&rt, "part-select1000").1, "checked");
    }

    #[test]
    fn select_all_stands_above_the_list_in_line_with_the_checkboxes_of_the_rows() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = three_parts();
        let mark = |key: &str| {
            let of_it = |e: &ElementInfo| e.path.contains(&format!("/{key}/")) && e.rect[2..] == [20.0, 20.0];
            rt.elements().into_iter().find(of_it).unwrap_or_else(|| panic!("no mark in {key}")).rect
        };
        let [all, first] = ["parts-all", "part-select1"].map(mark);
        assert_eq!(all[0], first[0]);
        assert!(all[1] + all[3] <= element(&rt, "parts-list").rect[1]);
        let label = rt.elements().into_iter().find(|e| e.text.as_deref() == Some("Select all")).expect("a label");
        assert!(label.path.contains("/parts-all/") && label.rect[0] > all[0] + all[2]);
    }
    #[test]
    fn a_change_of_its_text_selects_a_part_with_the_key_that_makes_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        rt.poll = Some(crate::ui::shell::on_frame);
        click(&mut rt, "part-open2");
        click(&mut rt, "part-text");
        rt.key(KeyEvent { key: Key::Text("!".into()), mods: Mods::default() });
        rt.frame(1.0 / 60.0);
        assert_eq!(selected(&rt), [2]);
    }

    #[test]
    fn undo_deselects_a_part_that_a_change_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt), [2]);
        click(&mut rt, "speak-undo");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt), Vec::<usize>::new());
    }

    /// What counts as no change of "Two.".
    const UNCHANGED: [&str; 4] = ["", " \u{1d}\n", "\u{1f}Two.\n", "Two."];

    #[test]
    fn an_emptied_text_box_or_white_space_around_the_text_does_not_select_a_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for typed in UNCHANGED {
            let mut rt = three_parts();
            click(&mut rt, "part-open2");
            write(&mut rt, typed);
            rest(&mut rt, 60.0);
            assert_eq!(selected(&rt), Vec::<usize>::new(), "{typed:?}");
        }
    }

    #[test]
    fn a_text_that_counts_as_no_change_again_deselects_a_part_that_a_change_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for typed in UNCHANGED {
            let mut rt = second_changed();
            rest(&mut rt, 60.0);
            assert_eq!(selected(&rt), [2]);
            write(&mut rt, typed);
            rest(&mut rt, 0.0);
            assert_eq!(selected(&rt), Vec::<usize>::new(), "{typed:?}");
        }
    }

    #[test]
    fn a_part_that_the_user_selected_stays_selected_when_a_change_is_taken_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // Pressed so often before the change and after it.
        for presses in [[1, 0], [0, 2]] {
            let mut rt = three_parts();
            (0..presses[0]).for_each(|_| click(&mut rt, "part-select2"));
            click(&mut rt, "part-open2");
            write(&mut rt, "Dos.");
            rest(&mut rt, 0.0);
            (0..presses[1]).for_each(|_| click(&mut rt, "part-select2"));
            click(&mut rt, "speak-undo");
            rest(&mut rt, 0.0);
            assert_eq!(selected(&rt), [2], "{presses:?}");
        }
    }

    #[test]
    fn a_changed_part_that_the_user_deselected_stays_so_until_it_changes_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        let mut after = |act: &dyn Fn(&mut Runtime<AppState>)| {
            act(&mut rt);
            rest(&mut rt, 60.0);
            selected(&rt)
        };
        let same = [
            after(&|rt| click(rt, "part-select2")),
            after(&|rt| write(rt, " Dos.\n")),
            after(&|rt| click(rt, "part-open3")),
            after(&|rt| click(rt, "part-open2")),
        ];
        assert_eq!(same, [const { Vec::<usize>::new() }; 4]);
        assert_eq!(after(&|rt| write(rt, "Deux.")), [2]);
    }

    #[test]
    fn an_answer_of_normox_selects_the_part_whose_text_or_words_it_changes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for how in ["normox-replace", "normox-highlight"] {
            let mut rt = over_a_number();
            let mut after = |act: &dyn Fn(&mut Runtime<AppState>)| {
                act(&mut rt);
                rest(&mut rt, 0.0);
                checkbox(&rt, "part-select2").1
            };
            let shown = [after(&|rt| click(rt, how)), after(&answer_in_words), after(&|rt| click(rt, "speak-undo"))];
            assert_eq!(shown, ["unchecked", "checked", "unchecked"], "{how}");
        }
    }

    #[test]
    fn a_part_that_says_the_same_words_in_other_places_is_not_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers_in_two_places();
        read_as_one_place(&mut rt);
        rest(&mut rt, 0.0);
        assert_eq!(checkbox(&rt, "part-select1").1, "unchecked");
    }

    #[test]
    fn a_part_with_other_words_than_its_text_is_not_selected_as_it_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = five_kilometers();
        rest(&mut rt, 60.0);
        assert_eq!(checkbox(&rt, "part-select1").1, "unchecked");
    }

    #[test]
    fn a_change_is_seen_when_its_part_closes_before_the_next_frame() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        click(&mut rt, "part-open3");
        assert_eq!(selected(&rt), [2]);
    }

    /// The parts of the result of the first card, for which the engine keeps this.
    fn opened_with(rt: &mut Runtime<AppState>, state: Value) {
        click(rt, "parts1");
        let id = last_id(rt);
        answer(rt, id, with_state(state));
    }

    #[test]
    fn a_view_opens_with_its_changed_parts_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let kept = json!([{ "part": 2, "edit": { "text": "Dos." } }, { "part": 3, "edit": { "text": "Three." } }]);
        opened_with(&mut rt, kept);
        assert_eq!(selected(&rt), [2]);
    }

    #[test]
    fn a_view_opens_with_the_parts_selected_whose_changes_the_engine_has_not_stored() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let kept = json!([{ "part": 1, "edit": { "text": "Uno." } }]);
        opened_with(&mut rt, kept.clone());
        for (part, typed) in [("part-open1", "One."), ("part-open3", "Tres.")] {
            click(&mut rt, part);
            write(&mut rt, typed);
        }
        click(&mut rt, "parts-back");
        opened_with(&mut rt, kept);
        assert_eq!(selected(&rt), [3]);
    }

    #[test]
    fn a_change_from_before_the_view_opened_is_deselected_when_it_is_taken_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        opened_with(&mut rt, json!([{ "part": 2, "edit": { "text": "Dos." } }]));
        assert_eq!(selected(&rt), [2]);
        click(&mut rt, "part-open2");
        write(&mut rt, "Two.");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt), Vec::<usize>::new());
    }

    #[test]
    fn a_selection_without_a_change_is_gone_when_the_view_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        opened_with(&mut rt, json!([]));
        click(&mut rt, "part-select2");
        click(&mut rt, "parts-back");
        opened_with(&mut rt, json!([]));
        assert_eq!(selected(&rt), Vec::<usize>::new());
    }

    #[test]
    fn a_part_that_select_all_selected_stays_selected_when_a_change_is_taken_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_changed();
        rest(&mut rt, 0.0);
        click(&mut rt, "parts-all");
        click(&mut rt, "speak-undo");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt), [1, 2, 3]);
    }
}
