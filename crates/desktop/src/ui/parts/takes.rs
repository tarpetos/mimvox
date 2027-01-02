//! The takes of a part: the sounds that were made of it, of which one is the chosen one.

use super::outbox::{Act, Change};
use super::{box_of, lock, meant, playing, stored, turn};
use crate::engine::protocol::{KeptPart, PartTake};
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::components::{Button, icon_button_if, icons};
use crate::ui::speak::fmt_time;
use crate::ui::theme::{Palette, radius, ty};
use crate::ui::{marks, shell};
use rune::{Color, El, TextStyle, Tx, col, el, row, text};

/// Every row of the list, so that its height follows from their number.
const ROW_H: f32 = 36.0;
const GAP: f32 = 4.0;
/// The number of the take that the result was saved with.
pub(super) const ORIGINAL: u32 = 1;

/// The new takes of a part, in the order of their numbers, and which take is the chosen one.
#[derive(Default)]
pub(super) struct Takes {
    new: Vec<PartTake>,
    /// `None` for the original one.
    chosen: Option<u32>,
}

impl Takes {
    /// `None` when the engine keeps only an edit of the part.
    pub(super) fn of(kept: KeptPart) -> Option<Takes> {
        let whole = |take: PartTake| PartTake { says: stored(&take.says.text, take.says.pieces.as_ref()), ..take };
        let new: Vec<_> = kept.takes.into_iter().map(whole).collect();
        (!new.is_empty()).then_some(Takes { new, chosen: kept.chosen })
    }

    /// The chosen take, where that is not the original one.
    pub(super) fn chosen(&self) -> Option<&PartTake> {
        self.get(self.chosen_take())
    }

    /// `None` for the original one.
    pub(super) fn get(&self, number: u32) -> Option<&PartTake> {
        self.new.iter().find(|take| take.take == number)
    }

    /// Its number.
    pub(super) fn chosen_take(&self) -> u32 {
        self.chosen.unwrap_or(ORIGINAL)
    }

    /// This one was made just now.
    pub(super) fn made(&mut self, take: PartTake) {
        self.chosen = Some(take.take);
        self.add(take);
    }

    /// In its place, if it is not there yet.
    pub(super) fn add(&mut self, take: PartTake) {
        if let Err(at) = self.new.binary_search_by_key(&take.take, |take| take.take) {
            self.new.insert(at, take);
        }
    }

    pub(super) fn choose(&mut self, take: u32) {
        self.chosen = Some(take).filter(|take| *take != ORIGINAL);
    }

    /// The one before a chosen one is chosen then.
    pub(super) fn delete(&mut self, gone: u32) {
        self.new.retain(|take| take.take != gone);
        if self.chosen == Some(gone) {
            self.chosen = self.new.iter().map(|take| take.take).take_while(|take| *take < gone).last();
        }
    }

    /// The chosen take is not the original one.
    pub(super) fn is_changed(&self) -> bool {
        self.chosen_take() != ORIGINAL
    }

    /// One of them was not played yet, also when it is not the chosen one.
    pub(super) fn has_new(&self) -> bool {
        self.new.iter().any(|take| !take.played)
    }

    pub(super) fn is_new(&self, number: u32) -> bool {
        self.new.iter().any(|take| take.take == number && !take.played)
    }

    pub(super) fn played(&mut self, number: u32) {
        for take in self.new.iter_mut().filter(|take| take.take == number) {
            take.played = true;
        }
    }

    fn has(&self, take: u32) -> bool {
        self.new.iter().any(|new| new.take == take)
    }

    pub(super) fn is_empty(&self) -> bool {
        self.new.is_empty()
    }
}

/// A row of the list as it was drawn: Rune can hand it a press after the parts changed and before it draws them again.
#[derive(Clone, Copy)]
struct Drawn {
    opening: u64,
    part: usize,
    take: u32,
}

impl Drawn {
    fn is_there(self, s: &AppState) -> bool {
        let parts = &s.parts;
        (parts.opening, parts.part) == (self.opening, Some(self.part))
            && (self.take == ORIGINAL || parts.takes.get(&self.part).is_some_and(|takes| takes.has(self.take)))
    }

    /// The row is still there and its part is not sent: one whose Make again waits for Normox counts as sent.
    fn is_live(self, s: &AppState) -> bool {
        self.is_there(s) && !s.parts.text.normox.waits() && lock::of(s, self.part).is_none()
    }

    /// What a press on a control of the row does.
    fn press(self, act: impl Fn(&mut AppState, &mut Tx)) -> impl Fn(&mut AppState, &mut Tx) {
        move |s, tx| {
            if self.is_live(s) {
                act(s, tx);
            }
        }
    }

    /// [`Drawn::press`] for an answer to the question in the row.
    fn answer(self, act: impl Fn(&mut AppState, &mut Tx)) -> impl Fn(&mut AppState, &mut Tx) {
        self.press(move |s, tx| {
            if s.parts.asks.take_if(|asked| *asked == (self.part, self.take)).is_some() {
                act(s, tx);
            }
        })
    }
}

/// The user presses a take of the open part.
fn choose(s: &mut AppState, part: usize, take: u32) {
    set_chosen(s, part, take);
    playing::after_choice(s, (part, take));
}

/// The take is the chosen one of the open part from now on.
fn set_chosen(s: &mut AppState, part: usize, take: u32) {
    let now = shell::clock_now(s);
    let parts = &mut s.parts;
    let Some(of) = parts.named() else { return };
    parts.change(&of, Change { part, act: Act::Choose(take) });
    let Some(says) = parts.chosen(part) else { return };
    (parts.text, parts.edit) = (box_of(&says), None);
    parts.text.normox.shown_at(now);
    parts.selection.follow(part, false);
    turn::pass(s, &of, part);
}

/// The user confirms that a take of the open part goes.
fn delete(s: &mut AppState, part: usize, take: u32) {
    let is_chosen = s.parts.takes.get(&part).is_some_and(|takes| takes.chosen == Some(take));
    if !is_chosen {
        super::hand_in(s);
    }
    let Some(of) = s.parts.named() else { return };
    playing::before_deletion(s, &of, (part, take));
    s.parts.change(&of, Change { part, act: Act::Delete(take) });
    if is_chosen {
        let before = s.parts.takes.get(&part).and_then(|takes| takes.chosen);
        set_chosen(s, part, before.unwrap_or(ORIGINAL));
    }
}

pub(super) fn length(p: Palette, seconds: f32) -> El {
    text(fmt_time(seconds)).font(ty::NUM).color(p.text_faint)
}

/// Filled for what is new, else with a border. The name of what it stands in says it to a screen reader.
pub(super) fn label(p: Palette, says: String, key: String, new: bool) -> El {
    let word = text(says).key(key).font(TextStyle::new(10.5, if new { 600.0 } else { 400.0 }).lh(14.0));
    let label = row().h(18.0).px(7.0).center().radius(9.0).a11y_hidden();
    if new {
        label.fill(p.warn).child(word.color(p.on_accent))
    } else {
        label.border(1.0, p.warn.alpha(0.45)).child(word.color(p.warn))
    }
}

/// What gets the focus after a deletion.
fn after_deletion(s: &AppState, part: usize) -> String {
    match s.parts.takes.get(&part) {
        Some(takes) => format!("part-take-choose{part}-{}", takes.chosen_take()),
        None => format!("part-open{part}"),
    }
}

/// How high the list of a part is, if it has one.
pub(super) fn list_h(s: &AppState, part: usize) -> Option<f32> {
    s.parts.takes.get(&part).map(|takes| (takes.new.len() + 1) as f32 * (ROW_H + GAP) - GAP)
}

/// None for a part that has only its original take. `kept` is for each button.
pub(super) fn list(s: &AppState, p: Palette, part: usize, kept: impl Fn(El) -> El) -> Option<El> {
    let takes = s.parts.takes.get(&part)?;
    let original = s.parts.original(part)?;
    let all = || std::iter::once(&original).chain(&takes.new);
    let differ = all().any(|take| meant(&take.says) != meant(&original.says));
    let rows = all().map(|take| take_row(s, p, part, take, takes.chosen_take() == take.take, differ, &kept));
    Some(
        col()
            .key(format!("part-takes{part}"))
            .role("radiogroup")
            .label(tf("parts.takes_of", &[("n", &part)]))
            .w_full()
            .gap(GAP)
            .children(rows),
    )
}

fn take_row(
    s: &AppState,
    p: Palette,
    part: usize,
    take: &PartTake,
    chosen: bool,
    with_text: bool,
    kept: impl Fn(El) -> El,
) -> El {
    let (number, locked) = (take.take, lock::of(s, part).is_some());
    let drawn = Drawn { opening: s.parts.opening, part, take: number };
    let asks = s.parts.asks == Some((part, number));
    let key = |what: &str| format!("part-take{what}{part}-{number}");
    let name = if number == ORIGINAL { t("redub.ab_original") } else { tf("parts.take", &[("n", &number)]) };
    let new = (!take.played).then(|| t("parts.new"));
    let line = (with_text && !asks).then(|| take.says.text.split_whitespace().collect::<Vec<_>>().join(" "));
    let mut says = s.parts.tool_name(name.clone());
    says.extend(new.iter().map(|new| format!(", {new}")));
    says.extend(line.iter().map(|line| format!(": {line}")));
    let ring = el()
        .size(16.0, 16.0)
        .radius(8.0)
        .center()
        .border(1.5, if chosen { p.accent } else { p.text_faint })
        .children(chosen.then(|| el().size(8.0, 8.0).radius(4.0).fill(p.accent)));
    let choice = row()
        .key(key("-choose"))
        .role("radio")
        .label(says)
        .checked(chosen)
        .h_full()
        .gap(10.0)
        .center_y()
        .child(ring)
        .child(text(name.clone()).key(key("-name")).font(ty::LABEL).color(p.text).a11y_hidden())
        .children(new.map(|new| label(p, new, key("-new"), true)))
        .children(line.map(|line| {
            let model = s.parts.open.as_ref().map_or("", |open| &open.record.settings.model);
            let marks = marks::spans_in(s, p, &line, model);
            let line = text(line).key(key("-text")).font(ty::BODY).color(p.text_faint).spans(marks);
            line.min_w(0.0).truncate().a11y_hidden()
        }));
    let choice = if asks { choice } else { choice.grow(1.0).min_w(0.0) };
    let choice = if locked {
        choice.disabled(true).opacity(0.5)
    } else {
        choice.focusable(true).on_press_tx(drawn.press(move |s, _| choose(s, part, number)))
    };
    let play = || kept(playing::take_button(s, p, &key("-play"), &name, (part, number), move |s| drawn.is_there(s)));
    let delete_key = key("-delete");
    let delete_name = s.parts.tool_name(tf("parts.delete_take", &[("n", &number)]));
    let buttons = if asks {
        let cancel_name = s.parts.tool_name(format!("{}, {name}", t("trash.cancel")));
        let question = text(t("parts.delete_ask")).key(key("-ask")).font(ty::CAPTION).color(p.bad);
        let yes = Button::new(t("trash.delete")).danger().small().key(key("-yes"));
        let no = Button::new(t("trash.cancel")).ghost().small().key(key("-no"));
        vec![
            question.grow(1.0).min_w(0.0).max_lines(2),
            kept(
                yes.on_press_tx(drawn.answer(move |s, tx| {
                    delete(s, part, number);
                    tx.focus_when_shown(after_deletion(s, part), tx.by_keys());
                }))
                .build(p)
                .label(delete_name),
            ),
            kept(
                no.on_press_tx(drawn.answer(move |_, tx| tx.focus_when_shown(delete_key.as_str(), tx.by_keys())))
                    .build(p)
                    .label(cancel_name),
            ),
        ]
    } else if number == ORIGINAL {
        // As wide as the button that deletes another one.
        vec![play(), el().size(28.0, 28.0)]
    } else {
        let no = key("-no");
        let button = icon_button_if(p, &delete_key, &icons::TRASH, &delete_name, !locked, |_| {});
        let button = button.size(28.0, 28.0).radius(14.0);
        let ask = drawn.press(move |s, tx| {
            s.parts.asks = Some((part, number));
            tx.focus_when_shown(no.as_str(), tx.by_keys());
        });
        vec![play(), kept(if locked { button } else { button.on_press_tx(ask) })]
    };
    row()
        .key(key(""))
        .w_full()
        .h(ROW_H)
        .px(10.0)
        .gap(10.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(if chosen { p.accent.alpha(0.06) } else { Color::TRANSPARENT })
        .border(1.0, if chosen { p.accent.alpha(0.32) } else { Color::TRANSPARENT })
        .child(kept(choice))
        .children(take.duration_s.filter(|_| !asks).map(|s| length(p, s).key(key("-length"))))
        .children(buttons)
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::{EngineError, Event};
    use crate::state::AppState;
    use crate::ui::parts::playing::tests::{at, play};
    use crate::ui::parts::tests::{
        answer, answer_in_words, ask_to_delete, click, focused, last_id, node, places, press_at, press_in_one_frame,
        ready, redraw, rest, spoken, tab_to, text_of, toasts, type_key, wheel_to_the_end, with_parts, with_parts_of,
        with_segments, with_state, with_takes_of_the_second, write,
    };
    use crate::ui::parts::turn::all_made;
    use crate::ui::parts::turn::tests::{first_made, first_made_with, selected};
    use crate::ui::parts::{self, Named};
    use crate::ui::queue::listen::tests::Made;
    use crate::ui::queue::{jobs, store::Folder};
    use crate::ui::shell::EngineStatus;
    use crate::ui::{CPU_HEAVY, queue, shell};
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    /// What the rows of the list of this part draw under `part-take-<what>`, from the top, each with the number of its
    /// take.
    fn drawn(rt: &Runtime<AppState>, what: &str, part: usize) -> Vec<(u32, String)> {
        let of = format!("part-take-{what}{part}-");
        let number = |key: &str| key.strip_prefix(&of)?.parse().ok();
        let texts = rt.elements().into_iter().filter_map(|e| Some((number(e.key.as_deref()?)?, e.rect[1], e.text?)));
        let mut texts: Vec<(u32, f32, String)> = texts.collect();
        texts.sort_by(|a, b| a.1.total_cmp(&b.1));
        texts.into_iter().map(|(take, _, text)| (take, text)).collect()
    }

    fn of<const N: usize>(texts: [(u32, &str); N]) -> Vec<(u32, String)> {
        texts.map(|(take, text)| (take, text.to_owned())).into()
    }

    /// [`with_takes_of_the_second`] with the row of the second part open.
    fn second_open(chosen: Option<u32>) -> Runtime<AppState> {
        let mut rt = with_takes_of_the_second(chosen);
        click(&mut rt, "part-open2");
        rt
    }

    #[test]
    fn the_open_part_lists_its_takes_from_the_original_one_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = second_open(Some(2));
        assert_eq!(drawn(&rt, "name", 2), of([(1, "Original"), (2, "Take 2"), (3, "Take 3")]));
    }

    #[test]
    fn a_part_without_a_new_take_has_no_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "part-open1");
        assert_eq!([1, 2].map(|part| node(&rt, &format!("part-takes{part}"))), [None, None]);
    }

    /// What a screen reader calls the takes of the second part, and which of them it takes for the chosen one.
    fn heard(rt: &Runtime<AppState>) -> Vec<(String, bool)> {
        let list = node(rt, "part-takes2").expect("the list");
        assert_eq!((&list["role"], &list["name"]), (&json!("radio-group"), &json!("Takes of part 2")));
        let choices = drawn(rt, "name", 2).into_iter().map(|(take, _)| {
            let choice = node(rt, &format!("part-take-choose2-{take}")).expect("a choice");
            assert_eq!(choice["role"], "radio-button");
            let states = choice["states"].as_array().cloned().unwrap_or_default();
            (choice["name"].as_str().unwrap().to_owned(), states.contains(&json!("checked")))
        });
        choices.collect()
    }

    #[test]
    fn the_chosen_take_is_the_checked_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (chosen, checked) in [(None, [true, false, false]), (Some(3), [false, false, true])] {
            let heard = heard(&second_open(chosen));
            assert_eq!(heard.into_iter().map(|(_, checked)| checked).collect::<Vec<_>>(), checked, "{chosen:?}");
        }
    }

    #[test]
    fn a_take_that_never_played_is_marked_as_new() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(drawn(&second_open(Some(3)), "new", 2), of([(2, "new")]));
    }

    #[test]
    fn takes_that_say_different_things_show_their_texts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(drawn(&second_open(Some(3)), "text", 2), of([(1, "Two."), (2, "Dos."), (3, "2.")]));
    }

    /// Part 1 of one is open and has a take with this text.
    fn one_with_a_take(original: Value, says: Value) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let mut take = json!({ "take": 2, "licence": null, "played": false });
        take.as_object_mut().unwrap().extend(says.as_object().unwrap().clone());
        let mut answer_to_it = with_segments(json!([original])).unwrap();
        answer_to_it["state"] = json!([{ "part": 1, "takes": [take], "chosen": 2 }]);
        answer(&mut rt, 1, Ok(answer_to_it));
        click(&mut rt, "part-open1");
        rt
    }

    #[test]
    fn takes_that_say_the_same_show_no_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = one_with_a_take(json!({ "original": "Two.\n" }), json!({ "text": "Two." }));
        assert_eq!((drawn(&rt, "name", 1).len(), drawn(&rt, "text", 1)), (2, vec![]));
    }

    #[test]
    fn takes_with_one_text_and_other_spoken_words_show_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let pieces = json!([{ "text": "zwei", "was": "2" }, { "text": "." }]);
        let rt = one_with_a_take(json!({ "original": "2." }), json!({ "text": "2.", "pieces": pieces }));
        assert_eq!(drawn(&rt, "text", 1), of([(1, "2."), (2, "2.")]));
    }

    #[test]
    fn a_text_with_line_breaks_stays_on_one_line_of_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = one_with_a_take(json!({ "original": "One.\n\nTwo." }), json!({ "text": "Uno." }));
        assert_eq!(drawn(&rt, "text", 1), of([(1, "One. Two."), (2, "Uno.")]));
    }

    #[test]
    fn a_screen_reader_says_of_a_take_its_part_and_what_its_row_shows() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let names: Vec<_> = heard(&second_open(Some(3))).into_iter().map(|(name, _)| name).collect();
        assert_eq!(names, ["Original, part 2: Two.", "Take 2, part 2, new: Dos.", "Take 3, part 2: 2."]);
        let rt = one_with_a_take(json!({ "original": "Two." }), json!({ "text": "Two." }));
        let choice = |take| node(&rt, &format!("part-take-choose1-{take}")).unwrap()["name"].clone();
        assert_eq!([1, 2].map(choice), ["Original, part 1", "Take 2, part 1, new"]);
    }

    /// 200 parts, of which the first is open and has two new takes.
    fn first_of_many() -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let take = |take: u32| json!({ "take": take, "text": "Hallo.", "licence": null, "played": false });
        let mut parts = with_parts(200).unwrap();
        parts["state"] = json!([{ "part": 1, "takes": [take(2), take(3)], "chosen": 3 }]);
        answer(&mut rt, 1, Ok(parts));
        click(&mut rt, "part-open1");
        rt.settle_all();
        redraw(&mut rt);
        rt
    }

    #[test]
    fn end_brings_the_focus_from_a_take_to_the_line_of_a_row_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = first_of_many();
        tab_to(&mut rt, "part-take-choose1-2");
        type_key(&mut rt, Key::End);
        assert!(focused(&rt)[0].starts_with("part-open"), "{:?}", focused(&rt));
    }

    /// Rune measures only the rows that it builds.
    #[test]
    fn an_open_row_with_takes_is_as_high_as_its_hidden_copy() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = first_of_many();
        let height = |rt: &Runtime<AppState>, key: &str| {
            rt.elements().iter().find(|e| e.key.as_deref() == Some(key)).unwrap_or_else(|| panic!("no {key}")).rect[3]
        };
        let row = height(&rt, "part1");
        wheel_to_the_end(&mut rt);
        assert_eq!(height(&rt, "parts-open-size") + 44.0, row);
    }

    /// What the engine was sent of the changes of the result, without its name, in their order.
    fn changes(rt: &Runtime<AppState>) -> Vec<Value> {
        let sent = rt.state.shell.asked.iter().flatten();
        let of_it = |(method, params): &(String, Value)| {
            let mut change =
                params.as_object().filter(|_| method != "parts.open" && method.starts_with("parts."))?.clone();
            assert_eq!((change.remove("path"), change.remove("sha256")), (Some("/o/a.wav".into()), Some("a1".into())));
            Some(Value::Object(change))
        };
        sent.filter_map(of_it).collect()
    }

    fn choose(rt: &mut Runtime<AppState>, take: u32) {
        click(rt, &format!("part-take-choose2-{take}"));
        rest(rt, 0.0);
    }

    fn chosen(rt: &Runtime<AppState>) -> Vec<bool> {
        heard(rt).into_iter().map(|(_, checked)| checked).collect()
    }

    fn text(rt: &Runtime<AppState>) -> String {
        text_of(rt, "part-text").expect("an open part")
    }

    #[test]
    fn choosing_a_take_checks_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        choose(&mut rt, 2);
        assert_eq!(chosen(&rt), [false, true, false]);
        choose(&mut rt, 1);
        assert_eq!(chosen(&rt), [true, false, false]);
    }

    #[test]
    fn choosing_a_take_puts_its_text_in_the_text_box() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        choose(&mut rt, 1);
        assert_eq!(text(&rt), "Two.");
        choose(&mut rt, 3);
        assert_eq!((text(&rt).as_str(), spoken(&rt).as_deref()), ("2.", Some("zwei.")));
    }

    #[test]
    fn the_engine_hears_of_a_choice_at_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        choose(&mut rt, 1);
        assert_eq!(changes(&rt), [json!({ "part": 2, "chosen": 1 })]);
        assert_eq!(rt.state.shell.asked.as_ref().unwrap().last().unwrap().0, "parts.note");
    }

    #[test]
    fn choosing_a_take_drops_the_unmade_edit_that_the_engine_does_not_have_yet() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for take in [1, 3] {
            let mut rt = second_open(Some(3));
            write(&mut rt, "Hm.");
            choose(&mut rt, take);
            rest(&mut rt, 60.0);
            assert_eq!(changes(&rt), [json!({ "part": 2, "chosen": take })]);
        }
    }

    #[test]
    fn choosing_a_take_empties_undo_and_redo() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        write(&mut rt, "Hm.");
        type_key(&mut rt, Key::Text("!".into()));
        click(&mut rt, "speak-undo");
        choose(&mut rt, 3);
        let steps = ["speak-undo", "speak-redo"].map(|key| node(&rt, key).expect("the button")["states"].clone());
        assert!(steps.iter().all(|states| states.as_array().unwrap().contains(&json!("disabled"))), "{steps:?}");
    }

    #[test]
    fn choosing_a_take_deselects_a_part_that_a_change_selected() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        write(&mut rt, "Hm.");
        rest(&mut rt, 0.0);
        assert_eq!(selected(&rt.state), [2]);
        choose(&mut rt, 1);
        assert_eq!(selected(&rt.state), Vec::<usize>::new());
    }

    #[test]
    fn a_part_that_the_user_selected_stays_selected_as_a_take_is_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        click(&mut rt, "part-select2");
        choose(&mut rt, 1);
        assert_eq!(selected(&rt.state), [2]);
    }

    /// The second of three parts is open. In the result it is 2 seconds long, and these are its new takes.
    fn second_with(takes: Value, chosen: u32) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let second = json!({ "original": "Two.", "start": 1.5, "end": 3.5 });
        let mut parts = with_segments(json!([{ "original": "One." }, second, { "original": "Three." }])).unwrap();
        parts["state"] = json!([{ "part": 2, "takes": takes, "chosen": chosen }]);
        answer(&mut rt, 1, Ok(parts));
        click(&mut rt, "part-open2");
        rt
    }

    /// Of this take in the list of the second part, and of the part in its row.
    fn lengths(rt: &Runtime<AppState>, take: u32) -> [Option<String>; 2] {
        [format!("part-take-length2-{take}"), "part-length2".to_owned()].map(|key| text_of(rt, &key))
    }

    #[test]
    fn each_take_keeps_its_own_length_in_the_list_whichever_is_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let take = |take: u32, duration_s: f64| json!({ "take": take, "text": "Two.", "duration_s": duration_s });
        let mut rt = second_with(json!([take(2, 4.04), take(3, 65.5)]), 3);
        for chosen in [3, 1, 2] {
            choose(&mut rt, chosen);
            let list = [1, 2, 3].map(|take| lengths(&rt, take)[0].clone().unwrap_or_default());
            assert_eq!(list, ["0:02", "0:04", "1:06"], "take {chosen} is chosen");
        }
    }

    #[test]
    fn a_part_is_as_long_as_its_chosen_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let take = |take: u32, duration_s: f64| json!({ "take": take, "text": "Two.", "duration_s": duration_s });
        let mut rt = second_with(json!([take(2, 4.04), take(3, 65.5)]), 3);
        for (take, length) in [(3, "1:06"), (1, "0:02"), (2, "0:04")] {
            choose(&mut rt, take);
            assert_eq!(lengths(&rt, take), [Some(length.into()), Some(length.into())], "take {take}");
            let keys = ["length", "play"].map(|what| format!("part-take-{what}2-{take}"));
            let [length, play] = places(&mut rt, keys.each_ref().map(String::as_str));
            assert!(length.0 < play.0 - 14.0, "take {take}: {length:?} {play:?}");
        }
    }

    #[test]
    fn a_take_shows_no_length_when_the_engine_tells_none() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for odd in [None, Some(json!(null)), Some(json!("4.0")), Some(json!([4.0])), Some(json!(true))] {
            let mut take = json!({ "take": 2, "text": "Two." });
            if let Some(odd) = &odd {
                take["duration_s"] = odd.clone();
            }
            let mut rt = second_with(json!([take, { "take": 3, "text": "Two.", "duration_s": 4.0 }]), 2);
            assert_eq!(lengths(&rt, 2), [None, None], "{odd:?}");
            choose(&mut rt, 3);
            assert_eq!(lengths(&rt, 3), [Some("0:04".into()), Some("0:04".into())], "{odd:?}");
        }
    }

    #[test]
    fn a_take_that_was_just_made_shows_its_length() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (told, length) in [(json!({ "duration_s": 4.0 }), Some("0:04")), (json!({ "duration_s": "4" }), None)] {
            let mut rt = second_with(json!([]), 1);
            click(&mut rt, "part-again2");
            rest(&mut rt, 0.0);
            queue::save_to(&mut rt.state, &Folder::new("take-length"));
            let id = last_id(&rt);
            answer(&mut rt, id, Ok(json!({ "job": "job-1" })));
            first_made_with(&mut rt.state, &told);
            redraw(&mut rt);
            assert_eq!(lengths(&rt, 2), [length, length].map(|length| length.map(str::to_owned)), "{told}");
        }
    }

    #[test]
    fn the_row_of_a_part_shows_the_text_of_the_take_that_the_user_chose() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        choose(&mut rt, 2);
        click(&mut rt, "part-open2");
        assert_eq!(node(&rt, "part-open2").unwrap()["name"], "Part 2: new take, Dos.");
        click(&mut rt, "part-open2");
        assert_eq!((text(&rt).as_str(), chosen(&rt)), ("Dos.", vec![false, true, false]));
    }

    /// What the engine keeps of the second part of [`second_open`], by the protocol. The test says when it takes a
    /// request and when its answer comes.
    #[derive(Clone)]
    struct Engine {
        takes: Vec<(u32, String)>,
        chosen: u32,
        edit: Option<String>,
        /// That of the newest take, which no other one gets.
        last: u32,
    }

    impl Engine {
        fn with(chosen: Option<u32>) -> (Runtime<AppState>, Engine) {
            let takes = vec![(2, "Dos.".to_owned()), (3, "2.".to_owned())];
            (second_open(chosen), Engine { takes, chosen: chosen.unwrap_or(1), edit: None, last: 3 })
        }

        /// The change that waits for its answer.
        fn asked(rt: &Runtime<AppState>) -> Option<u64> {
            (1..=last_id(rt)).rev().find(|id| rt.state.parts.outbox.asked(*id))
        }

        /// Does what it was asked, without an answer for now.
        fn takes(&mut self, rt: &Runtime<AppState>) {
            let id = Engine::asked(rt).expect("a change on its way");
            let (_, change) = &rt.state.shell.asked.as_ref().unwrap()[id as usize - 1];
            assert_eq!(change["part"], 2);
            if change.get("played").is_some() {
                // It leaves the choice and the edit, and [`Engine::has`] does not tell of it.
            } else if let Some(gone) = change["take"].as_u64().map(|take| take as u32) {
                self.takes.retain(|(take, _)| *take != gone);
                if self.chosen == gone {
                    let before = self.takes.iter().rev().find(|(take, _)| *take < gone);
                    (self.chosen, self.edit) = (before.map_or(1, |(take, _)| *take), None);
                }
            } else if let Some(chosen) = change["chosen"].as_u64() {
                (self.chosen, self.edit) = (chosen as u32, None);
            } else {
                self.edit = change["edit"]["text"].as_str().map(str::to_owned);
            }
        }

        fn answers(&self, rt: &mut Runtime<AppState>) {
            answer(rt, Engine::asked(rt).unwrap(), Ok(json!({ "path": "/o/a.wav", "sha256": "a1" })));
            rest(rt, 0.0);
        }

        fn refuses(&self, rt: &mut Runtime<AppState>) {
            answer(rt, Engine::asked(rt).unwrap(), Err(EngineError::new("internal", "The disk is full.")));
            rest(rt, 0.0);
        }

        /// Takes and answers all that the app has for it.
        fn stores_all(&mut self, rt: &mut Runtime<AppState>) {
            rest(rt, 10.0);
            while Engine::asked(rt).is_some() {
                self.takes(rt);
                self.answers(rt);
            }
        }

        /// The user has it make the part again with this text.
        fn is_to_make(&mut self, rt: &mut Runtime<AppState>, folder: &str, text: &str) {
            write(rt, text);
            click(rt, "part-again2");
            self.begins(rt, folder);
        }

        /// The task has its turn, once the engine has the changes.
        fn begins(&mut self, rt: &mut Runtime<AppState>, folder: &str) {
            rest(rt, 0.0);
            while Engine::asked(rt).is_some() {
                self.takes(rt);
                self.answers(rt);
            }
            assert!(queue::pump(&mut rt.state) || rt.state.queue.running().is_some());
            queue::save_to(&mut rt.state, &Folder::new(folder));
            answer(rt, last_id(rt), Ok(json!({ "job": "job-1" })));
        }

        /// Makes the part, and the app hears of it at once or later.
        fn makes(&mut self, rt: &Runtime<AppState>) -> EngineMsg {
            let sent = &rt.state.queue.items.last().unwrap().params["parts"][0];
            self.last += 1;
            self.takes.push((self.last, sent["text"].as_str().unwrap().to_owned()));
            (self.chosen, self.edit) = (self.last, None);
            let data = json!({
                "path": "/o/a.wav", "sha256": "a1", "parts": "ok", "takes": 1, "counted": self.last, "id": sent["id"],
                "part": 2, "take": self.last,
            });
            EngineMsg::Event(Event { event: "parts.made".into(), job: Some("job-1".into()), data })
        }

        /// As `parts.open` answers it.
        fn state(&self) -> Value {
            let take = |(take, text): &(u32, String)| json!({ "take": take, "text": text, "licence": null });
            let mut part = json!({ "part": 2, "takes": self.takes.iter().map(take).collect::<Vec<_>>() });
            if self.chosen != 1 {
                part["chosen"] = json!(self.chosen);
            }
            if let Some(edit) = &self.edit {
                part["edit"] = json!({ "text": edit });
            }
            json!([part])
        }

        /// The takes, the chosen one, and what the text box says.
        fn has(&self) -> (Vec<u32>, u32, String) {
            let takes: Vec<u32> = self.takes.iter().map(|(take, _)| *take).collect();
            let chosen = self.takes.iter().find(|(take, _)| *take == self.chosen).map_or("Two.", |(_, text)| text);
            (takes, self.chosen, self.edit.clone().unwrap_or_else(|| chosen.to_owned()))
        }
    }

    /// [`Engine::has`] of the open parts.
    fn has(rt: &Runtime<AppState>) -> (Vec<u32>, u32, String) {
        let parts = &rt.state.parts;
        let (new, chosen) = parts
            .takes
            .get(&2)
            .map_or((vec![], None), |takes| (takes.new.iter().map(|take| take.take).collect(), takes.chosen));
        (new, chosen.unwrap_or(1), parts.to_say(2).unwrap().text)
    }

    #[test]
    fn a_choice_that_could_not_be_stored_does_not_come_back_over_a_newer_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for on_its_way in [false, true] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            choose(&mut rt, 1);
            engine.refuses(&mut rt);
            engine.is_to_make(&mut rt, "takes-choice-refused", "Vier.");
            if on_its_way {
                rest(&mut rt, 10.0);
            }
            let made = engine.makes(&rt);
            shell::engine_says(&mut rt.state, &made);
            engine.stores_all(&mut rt);
            assert_eq!(engine.has(), (vec![2, 3, 4], 4, "Vier.".to_owned()), "on its way: {on_its_way}");
            assert_eq!(has(&rt), engine.has(), "on its way: {on_its_way}");
        }
    }

    /// The engine could not store the choice of the original take, of which the user had another one made. It gets the
    /// choice once more, and stores it after the new take, of which the app does not know yet.
    fn choice_stored_over_the_new_take(folder: &str) -> (Runtime<AppState>, Engine, EngineMsg) {
        let (mut rt, mut engine) = Engine::with(Some(3));
        choose(&mut rt, 1);
        engine.refuses(&mut rt);
        click(&mut rt, "part-again2");
        engine.begins(&mut rt, folder);
        rest(&mut rt, 10.0);
        let made = engine.makes(&rt);
        engine.takes(&rt);
        assert_eq!(engine.chosen, 1);
        (rt, engine, made)
    }

    #[test]
    fn a_new_take_is_chosen_over_an_older_choice_that_was_answered_before_the_app_heard_of_the_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine, made) = choice_stored_over_the_new_take("takes-choice-overtaken");
        engine.answers(&mut rt);
        shell::engine_says(&mut rt.state, &made);
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3, 4], 4, "Two.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_take_that_the_user_chooses_once_the_new_one_is_there_stays_the_chosen_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine, made) = choice_stored_over_the_new_take("takes-choice-after-new");
        engine.answers(&mut rt);
        shell::engine_says(&mut rt.state, &made);
        redraw(&mut rt);
        choose(&mut rt, 2);
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3, 4], 2, "Dos.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    /// The engine ends before the app hears of the take, and the next one has the older choice before it tells of it.
    #[test]
    fn a_new_take_that_the_next_engine_tells_of_is_chosen_over_an_older_choice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine, made) = choice_stored_over_the_new_take("takes-choice-next-engine");
        let EngineMsg::Event(made) = made else { panic!("no event") };
        engine_ends(&mut rt);
        engine_is_back(&mut rt);
        let id = opening(&rt);
        engine.stores_all(&mut rt);
        assert_eq!(engine.chosen, 1);
        let mut opened = with_state(engine.state()).unwrap();
        opened["answers"] = json!([made.data]);
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3, 4], 4, "Two.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_text_typed_since_stays_when_the_next_engine_tells_of_a_take_with_an_older_choice_stored_over_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine, made) = choice_stored_over_the_new_take("takes-choice-typed-since");
        let EngineMsg::Event(made) = made else { panic!("no event") };
        engine_ends(&mut rt);
        engine_is_back(&mut rt);
        let (id, task) = (opening(&rt), rt.state.queue.items.last().unwrap().id);
        jobs::stop_or_remove(&mut rt.state, task);
        redraw(&mut rt);
        write(&mut rt, "Hm.");
        engine.stores_all(&mut rt);
        let mut opened = with_state(engine.state()).unwrap();
        opened["answers"] = json!([made.data]);
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3, 4], 4, "Hm.".to_owned()));
        assert_eq!((has(&rt), text(&rt)), (engine.has(), "Hm.".to_owned()));
    }

    /// The engine reads the takes for its answer while the older choice is the last that it stored.
    #[test]
    fn a_new_take_is_chosen_over_an_older_choice_that_the_result_opens_with() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine, made) = choice_stored_over_the_new_take("takes-choice-opens-with");
        let id = open_again(&mut rt);
        shell::engine_says(&mut rt.state, &made);
        let opened = with_state(engine.state());
        engine.answers(&mut rt);
        engine.stores_all(&mut rt);
        answer(&mut rt, id, opened);
        assert_eq!(engine.has(), (vec![2, 3, 4], 4, "Two.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    /// The queue of the app is behind the engine: the task of an earlier run still waits for a take, though the user chose
    /// the original one after it and typed this. What the engine tells of the take.
    fn changed_since_the_take(typed: Option<&str>) -> (Runtime<AppState>, Engine, Event) {
        let (mut rt, mut engine) = Engine::with(Some(3));
        rt.state.queue.paused = true;
        write(&mut rt, "Vier.");
        click(&mut rt, "part-again2");
        engine.stores_all(&mut rt);
        let EngineMsg::Event(made) = engine.makes(&rt) else { panic!("no event") };
        (engine.chosen, engine.edit) = (1, typed.map(str::to_owned));
        (rt, engine, made)
    }

    #[test]
    fn a_change_since_a_take_stays_as_the_parts_open_while_a_task_still_waits_for_the_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for typed in [None, Some("Hm.")] {
            let (mut rt, engine, made) = changed_since_the_take(typed);
            let id = open_again(&mut rt);
            let mut opened = with_state(engine.state()).unwrap();
            opened["answers"] = json!([made.data]);
            answer(&mut rt, id, Ok(opened));
            assert_eq!(engine.has(), (vec![2, 3, 4], 1, typed.unwrap_or("Two.").to_owned()));
            assert_eq!(has(&rt), engine.has());
        }
    }

    #[test]
    fn a_change_since_a_take_stays_when_the_engine_tells_of_the_take_once_more_as_the_parts_open() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for typed in [None, Some("Hm.")] {
            let (mut rt, engine, made) = changed_since_the_take(typed);
            let id = open_again(&mut rt);
            shell::engine_says(&mut rt.state, &EngineMsg::Event(made));
            answer(&mut rt, id, with_state(engine.state()));
            assert_eq!(engine.has(), (vec![2, 3, 4], 1, typed.unwrap_or("Two.").to_owned()));
            assert_eq!(has(&rt), engine.has());
        }
    }

    #[test]
    fn an_edit_after_a_choice_leaves_the_choice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        write(&mut rt, "Hm.");
        rest(&mut rt, 1.0);
        engine.takes(&rt);
        choose(&mut rt, 1);
        write(&mut rt, "Zwo.");
        rest(&mut rt, 1.0);
        engine.answers(&mut rt);
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3], 1, "Zwo.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_choice_takes_the_place_of_what_waits_of_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        choose(&mut rt, 1);
        choose(&mut rt, 2);
        write(&mut rt, "Hm.");
        rest(&mut rt, 1.0);
        choose(&mut rt, 3);
        engine.stores_all(&mut rt);
        assert_eq!(changes(&rt), [json!({ "part": 2, "chosen": 1 }), json!({ "part": 2, "chosen": 3 })]);
        assert_eq!(has(&rt), engine.has());
    }

    /// The user closes the parts and opens them again. The id of the request.
    fn open_again(rt: &mut Runtime<AppState>) -> u64 {
        click(rt, "parts-back");
        click(rt, "parts1");
        opening(rt)
    }

    /// The last request for the parts.
    fn opening(rt: &Runtime<AppState>) -> u64 {
        let asked = rt.state.shell.asked.as_ref().unwrap();
        asked.iter().rposition(|(method, _)| method == "parts.open").unwrap() as u64 + 1
    }

    #[test]
    fn a_choice_shows_when_the_result_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for engine_has_it in [false, true] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            choose(&mut rt, 1);
            let id = open_again(&mut rt);
            if engine_has_it {
                engine.takes(&rt);
            }
            answer(&mut rt, id, with_state(engine.state()));
            assert_eq!(has(&rt), (vec![2, 3], 1, "Two.".to_owned()), "the engine has it: {engine_has_it}");
        }
    }

    /// Rune hands on a press on the button of the card from before the parts were there.
    #[test]
    fn a_choice_stays_when_the_parts_on_the_screen_were_asked_for_again_before_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let opened = with_state(engine.state());
        parts::open(&mut rt.state, 1);
        let id = opening(&rt);
        choose(&mut rt, 1);
        engine.stores_all(&mut rt);
        answer(&mut rt, id, opened);
        assert_eq!(engine.has(), (vec![2, 3], 1, "Two.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_take_that_is_made_while_the_result_opens_is_chosen_over_a_choice_from_before_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        choose(&mut rt, 1);
        write(&mut rt, "Vier.");
        click(&mut rt, "part-again2");
        let id = open_again(&mut rt);
        engine.stores_all(&mut rt);
        engine.begins(&mut rt, "takes-choice-opening");
        let made = engine.makes(&rt);
        shell::engine_says(&mut rt.state, &made);
        answer(&mut rt, id, with_state(engine.state()));
        assert_eq!(has(&rt), (vec![2, 3, 4], 4, "Vier.".to_owned()));
    }

    /// The engine ended after it made a take of the part that the app did not hear of, and the user stopped the task.
    /// The next engine is asked what was made. The request, and its answer.
    fn made_unheard(rt: &mut Runtime<AppState>, engine: &mut Engine, folder: &str, text: &str) -> (u64, Value) {
        engine.is_to_make(rt, folder, text);
        let EngineMsg::Event(made) = engine.makes(rt) else { panic!("no event") };
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        let task = rt.state.queue.items.last().unwrap().id;
        jobs::stop_or_remove(&mut rt.state, task);
        redraw(rt);
        assert_eq!(selected(&rt.state), [2], "given back");
        (opening(rt), json!([made.data]))
    }

    #[test]
    fn a_choice_stays_once_the_engine_tells_of_an_older_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for typed_since in [None, Some("Hm.")] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            let (id, answers) = made_unheard(&mut rt, &mut engine, "takes-choice-late", "Vier.");
            choose(&mut rt, 1);
            if let Some(text) = typed_since {
                write(&mut rt, text);
            }
            let mut opened = with_state(engine.state()).unwrap();
            opened["answers"] = answers;
            answer(&mut rt, id, Ok(opened));
            engine.stores_all(&mut rt);
            assert_eq!(engine.has(), (vec![2, 3, 4], 1, typed_since.unwrap_or("Two.").to_owned()));
            assert_eq!(has(&rt), engine.has());
            assert_eq!(text(&rt), typed_since.unwrap_or("Two."));
        }
    }

    #[test]
    fn an_older_take_that_the_engine_tells_of_late_is_in_the_list_before_the_newer_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let (id, answers) = made_unheard(&mut rt, &mut engine, "takes-older-late", "Vier.");
        let state = engine.state();
        engine.stores_all(&mut rt);
        rt.state.queue.paused = false;
        engine.is_to_make(&mut rt, "takes-newer-heard", "Neu.");
        let made = engine.makes(&rt);
        shell::engine_says(&mut rt.state, &made);
        let mut opened = with_state(state).unwrap();
        opened["answers"] = answers;
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3, 4, 5], 5, "Neu.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    /// Whether these are grayed out.
    fn off<const N: usize>(rt: &Runtime<AppState>, keys: [&str; N]) -> [bool; N] {
        keys.map(|key| {
            let states = node(rt, key).unwrap_or_else(|| panic!("no {key}"))["states"].clone();
            states.as_array().is_some_and(|states| states.contains(&json!("disabled")))
        })
    }

    #[test]
    fn a_take_of_a_locked_part_cannot_be_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        let choices = ["part-take-choose2-1", "part-take-choose2-3"];
        assert_eq!(off(&rt, choices), [false, false]);
        click(&mut rt, "part-again2");
        assert_eq!(off(&rt, choices), [true, true]);
        choose(&mut rt, 1);
        assert_eq!((chosen(&rt), changes(&rt)), (vec![false, false, true], vec![]));
    }

    #[test]
    fn a_take_pressed_right_after_make_again_is_not_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        press_in_one_frame(&mut rt, ["part-again2", "part-take-choose2-1"]);
        assert_eq!((has(&rt).1, rt.state.queue.items.len()), (3, 1));
    }

    #[test]
    fn the_takes_of_a_part_that_waits_for_normox_cannot_be_pressed_and_the_wait_goes_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let presses =
            [(false, "choose2-1"), (false, "delete2-3"), (true, "delete2-2"), (true, "yes2-3"), (true, "no2-3")];
        for (asked_before, pressed) in presses {
            let mut rt = second_open(Some(2));
            rt.state.queue.paused = true;
            rt.state.shell.normox_languages = vec!["en".into()];
            redraw(&mut rt);
            click(&mut rt, "normox-live-1");
            if asked_before {
                click(&mut rt, "part-take-delete2-3");
            }
            let before = questions(&rt);
            write(&mut rt, "5 km.");
            click(&mut rt, "part-again2");
            click(&mut rt, &format!("part-take-{pressed}"));
            assert_eq!(rt.state.queue.items.len(), 0, "{pressed}");
            assert_eq!((has(&rt), questions(&rt)), ((vec![2, 3], 2, "5 km.".to_owned()), before), "{pressed}");
            answer_in_words(&mut rt);
            assert_eq!(rt.state.queue.items[0].params["parts"][0]["text"], "five kilometers.", "{pressed}");
            assert_eq!((has(&rt).0, questions(&rt)), (vec![2, 3], vec![]), "{pressed}");
        }
    }

    #[test]
    fn a_take_pressed_right_after_another_part_opened_is_not_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        press_in_one_frame(&mut rt, ["part-open1", "part-take-choose2-1"]);
        rest(&mut rt, 60.0);
        assert_eq!((has(&rt).1, text(&rt).as_str(), changes(&rt)), (3, "One.", vec![]));
    }

    #[test]
    fn a_take_pressed_right_after_its_deletion_is_not_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        click(&mut rt, "part-take-delete2-3");
        press_in_one_frame(&mut rt, ["part-take-yes2-3", "part-take-choose2-3"]);
        assert_eq!((has(&rt), chosen(&rt)), ((vec![2], 2, "Dos.".to_owned()), vec![false, true]));
    }

    /// "Open parts" in the queue opens the same part of another result.
    #[test]
    fn a_take_pressed_right_after_another_result_opened_is_not_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, engine) = Engine::with(Some(3));
        let [original] = places(&mut rt, ["part-take-choose2-1"]);
        parts::ask(&mut rt.state, Named { path: "/o/b.wav".into(), sha256: "b2".into() }, Some(2));
        let mut other = with_parts_of("/o/b.wav", "b2").unwrap();
        other["state"] = engine.state();
        let opened = EngineMsg::Response { id: last_id(&rt), result: Ok(other) };
        shell::engine_says(&mut rt.state, &opened);
        press_at(&mut rt, original);
        redraw(&mut rt);
        assert_eq!((rt.state.parts.part, has(&rt).1), (Some(2), 3));
    }

    #[test]
    fn the_space_bar_chooses_the_take_that_has_the_focus_and_leaves_the_focus_there() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        tab_to(&mut rt, "part-take-choose2-2");
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((has(&rt).1, focused(&rt)), (2, vec!["part-take-choose2-2".to_owned()]));
    }

    /// The takes of the second part that have a delete button, by what a screen reader calls it.
    fn delete_buttons(rt: &Runtime<AppState>) -> Vec<String> {
        let name =
            |take: u32| Some(node(rt, &format!("part-take-delete2-{take}"))?["name"].as_str().unwrap().to_owned());
        (1..=9).filter_map(name).collect()
    }

    #[test]
    fn every_take_but_the_original_one_has_a_delete_button() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(delete_buttons(&second_open(Some(3))), ["Delete take 2, part 2", "Delete take 3, part 2"]);
    }

    /// The takes in whose rows the user is asked, and what the question and its answers are called.
    fn questions(rt: &Runtime<AppState>) -> Vec<(u32, [String; 3])> {
        let answer = |take: u32, what: &str| {
            let button = node(rt, &format!("part-take-{what}2-{take}")).expect("an answer");
            assert_eq!(button["role"], "button");
            button["name"].as_str().unwrap().to_owned()
        };
        let asked = drawn(rt, "ask", 2).into_iter();
        asked.map(|(take, question)| (take, [question, answer(take, "yes"), answer(take, "no")])).collect()
    }

    fn asks_about(take: u32) -> Vec<(u32, [String; 3])> {
        let (yes, no) = (format!("Delete take {take}, part 2"), format!("Cancel, Take {take}, part 2"));
        vec![(take, ["Delete this take?".to_owned(), yes, no])]
    }

    #[test]
    fn the_delete_button_asks_first_in_the_row_of_its_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        click(&mut rt, "part-take-delete2-2");
        rest(&mut rt, 60.0);
        assert_eq!((questions(&rt), changes(&rt)), (asks_about(2), vec![]));
        let drawn: Vec<_> = rt.elements().into_iter().filter_map(|e| e.text).collect();
        assert!(["Delete", "Cancel"].iter().all(|answer| drawn.iter().any(|text| text == answer)), "{drawn:?}");
    }

    #[test]
    fn only_one_take_is_asked_about_at_a_time() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        click(&mut rt, "part-take-delete2-2");
        click(&mut rt, "part-take-delete2-3");
        assert_eq!(questions(&rt), asks_about(3));
    }

    #[test]
    fn a_take_stays_after_cancel() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        let before = heard(&rt);
        click(&mut rt, "part-take-delete2-3");
        click(&mut rt, "part-take-no2-3");
        rest(&mut rt, 60.0);
        assert_eq!((questions(&rt), heard(&rt), changes(&rt)), (vec![], before, vec![]));
    }

    #[test]
    fn a_question_goes_as_its_row_closes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        click(&mut rt, "part-take-delete2-3");
        click(&mut rt, "part-open1");
        click(&mut rt, "part-open2");
        assert_eq!(questions(&rt), vec![]);
    }

    #[test]
    fn a_question_goes_with_the_parts_that_are_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Leave = fn(&mut Runtime<AppState>);
        let ways: [(&str, Leave); 3] = [
            ("the user goes back", |rt| click(rt, "parts-back")),
            ("another result opens", |rt| {
                let other = Named { path: "/o/b.wav".into(), sha256: "b2".into() };
                parts::ask(&mut rt.state, other, None);
                answer(rt, last_id(rt), with_parts_of("/o/b.wav", "b2"));
            }),
            ("the result is deleted", |rt| {
                let deletion = ask_to_delete(rt, 1);
                answer(rt, deletion, Ok(json!({})));
            }),
        ];
        for (way, leave) in ways {
            let mut rt = second_open(Some(3));
            click(&mut rt, "part-take-delete2-3");
            assert_eq!(questions(&rt), asks_about(3));
            leave(&mut rt);
            assert_eq!((node(&rt, "part-takes2"), rt.state.parts.asks), (None, None), "{way}");
        }
    }

    fn delete(rt: &mut Runtime<AppState>, take: u32) {
        click(rt, &format!("part-take-delete2-{take}"));
        click(rt, &format!("part-take-yes2-{take}"));
        rest(rt, 0.0);
    }

    #[test]
    fn a_deleted_take_leaves_the_list_and_the_others_keep_their_names() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        delete(&mut rt, 2);
        assert_eq!(drawn(&rt, "name", 2), of([(1, "Original"), (3, "Take 3")]));
    }

    #[test]
    fn the_engine_hears_of_a_deletion_at_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        delete(&mut rt, 2);
        assert_eq!(changes(&rt), [json!({ "part": 2, "take": 2 })]);
        assert_eq!(rt.state.shell.asked.as_ref().unwrap().last().unwrap().0, "parts.delete_take");
    }

    #[test]
    fn a_part_whose_last_new_take_is_deleted_has_no_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        delete(&mut rt, 2);
        delete(&mut rt, 3);
        assert_eq!((node(&rt, "part-takes2"), text(&rt).as_str()), (None, "Two."));
    }

    #[test]
    fn the_take_before_a_deleted_chosen_one_is_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (chosen, deleted, then) in [(3, 3, (vec![2], 2, "Dos.")), (2, 2, (vec![3], 1, "Two."))] {
            let (mut rt, mut engine) = Engine::with(Some(chosen));
            write(&mut rt, "Hm.");
            rest(&mut rt, 0.0);
            delete(&mut rt, deleted);
            assert_eq!(has(&rt), (then.0, then.1, then.2.to_owned()), "{deleted}");
            assert_eq!((text(&rt).as_str(), selected(&rt.state)), (then.2, vec![]), "{deleted}");
            assert_eq!(off(&rt, ["speak-undo", "speak-redo"]), [true, true], "{deleted}");
            engine.stores_all(&mut rt);
            assert_eq!(engine.has(), has(&rt), "{deleted}");
        }
    }

    #[test]
    fn deleting_a_take_that_is_not_chosen_leaves_the_text_with_its_steps() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        write(&mut rt, "Hm.");
        delete(&mut rt, 2);
        assert_eq!((has(&rt), selected(&rt.state)), ((vec![3], 3, "Hm.".to_owned()), vec![2]));
        assert_eq!((text(&rt).as_str(), off(&rt, ["speak-undo", "speak-redo"])), ("Hm.", [false, true]));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), has(&rt));
    }

    #[test]
    fn a_take_of_a_locked_part_cannot_be_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        assert_eq!(off(&rt, ["part-take-delete2-2"]), [false]);
        click(&mut rt, "part-again2");
        assert_eq!(off(&rt, ["part-take-delete2-2"]), [true]);
        click(&mut rt, "part-take-delete2-2");
        assert_eq!(questions(&rt), vec![]);
    }

    #[test]
    fn a_question_goes_for_good_as_its_part_is_locked() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        click(&mut rt, "part-take-delete2-2");
        click(&mut rt, "part-again2");
        assert_eq!(questions(&rt), vec![]);
        let task = rt.state.queue.items[0].id;
        jobs::stop_or_remove(&mut rt.state, task);
        redraw(&mut rt);
        assert_eq!((off(&rt, ["part-take-delete2-2"]), questions(&rt)), ([false], vec![]));
    }

    #[test]
    fn a_deletion_confirmed_right_after_make_again_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        click(&mut rt, "part-take-delete2-2");
        press_in_one_frame(&mut rt, ["part-again2", "part-take-yes2-2"]);
        assert_eq!((has(&rt).0, rt.state.queue.items.len()), (vec![2, 3], 1));
    }

    #[test]
    fn the_delete_button_pressed_right_after_make_again_does_not_ask() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        rt.state.queue.paused = true;
        press_in_one_frame(&mut rt, ["part-again2", "part-take-delete2-2"]);
        assert_eq!((questions(&rt), rt.state.queue.items.len()), (vec![], 1));
    }

    #[test]
    fn an_answer_to_a_question_that_is_gone_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (first, then) in [("part-take-no2-2", vec![]), ("part-take-delete2-3", asks_about(3))] {
            for answer in ["part-take-yes2-2", "part-take-no2-2"] {
                let mut rt = second_open(Some(3));
                click(&mut rt, "part-take-delete2-2");
                press_in_one_frame(&mut rt, [first, answer]);
                assert_eq!((has(&rt).0, questions(&rt)), (vec![2, 3], then.clone()), "{first}, {answer}");
            }
        }
    }

    /// The user presses the button with the space bar.
    fn space_on(rt: &mut Runtime<AppState>, key: &str) {
        tab_to(rt, key);
        type_key(rt, Key::Text(" ".into()));
    }

    #[test]
    fn the_focus_goes_into_the_question_and_back_after_cancel() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        space_on(&mut rt, "part-take-delete2-2");
        assert_eq!(focused(&rt), ["part-take-no2-2"]);
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((questions(&rt), focused(&rt)), (vec![], vec!["part-take-delete2-2".to_owned()]));
    }

    #[test]
    fn the_focus_goes_to_the_chosen_take_after_a_deletion() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (deleted, then) in [(3, "part-take-choose2-2"), (2, "part-take-choose2-3")] {
            let mut rt = second_open(Some(3));
            space_on(&mut rt, &format!("part-take-delete2-{deleted}"));
            space_on(&mut rt, &format!("part-take-yes2-{deleted}"));
            assert_eq!(focused(&rt), [then]);
        }
    }

    #[test]
    fn the_focus_goes_to_the_line_of_the_part_after_its_last_new_take_is_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(Some(3));
        delete(&mut rt, 2);
        space_on(&mut rt, "part-take-delete2-3");
        space_on(&mut rt, "part-take-yes2-3");
        assert_eq!((node(&rt, "part-takes2"), focused(&rt)), (None, vec!["part-open2".to_owned()]));
    }

    /// The edit is on its way as the user deletes the chosen take, and the engine reads its state for the answer after
    /// it took so many of the changes.
    #[test]
    fn a_deletion_shows_when_the_result_opens_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for taken in 0..=3 {
            let (mut rt, mut engine) = Engine::with(Some(3));
            write(&mut rt, "Hm.");
            rest(&mut rt, 1.0);
            delete(&mut rt, 3);
            let id = open_again(&mut rt);
            for _ in 0..taken {
                engine.takes(&rt);
                engine.answers(&mut rt);
            }
            answer(&mut rt, id, with_state(engine.state()));
            assert_eq!(has(&rt), (vec![2], 2, "Dos.".to_owned()), "{taken} taken");
            engine.stores_all(&mut rt);
            assert_eq!(engine.has(), has(&rt), "{taken} taken");
        }
    }

    #[test]
    fn a_choice_of_a_take_that_is_deleted_by_now_does_not_come_back_as_the_result_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        choose(&mut rt, 2);
        choose(&mut rt, 3);
        delete(&mut rt, 2);
        write(&mut rt, "Hm.");
        let id = open_again(&mut rt);
        engine.stores_all(&mut rt);
        answer(&mut rt, id, with_state(engine.state()));
        assert_eq!(engine.has(), (vec![3], 3, "Hm.".to_owned()));
        assert_eq!((has(&rt), selected(&rt.state)), (engine.has(), vec![2]));
    }

    fn engine_ends(rt: &mut Runtime<AppState>) {
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        redraw(rt);
    }

    fn engine_is_back(rt: &mut Runtime<AppState>) {
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        let ready = || Some("ready".to_owned());
        rt.state.shell.set_engine(EngineStatus::Ready { device: None, tts: ready(), rvc: ready() });
    }

    #[test]
    fn a_part_keeps_what_its_new_engine_is_told_of_the_takes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for taken in [false, true] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            delete(&mut rt, 3);
            if taken {
                engine.takes(&rt);
            }
            engine_ends(&mut rt);
            engine_is_back(&mut rt);
            engine.stores_all(&mut rt);
            assert_eq!(engine.has(), (vec![2], 2, "Dos.".to_owned()), "the last engine took it: {taken}");
            assert_eq!(has(&rt), engine.has(), "the last engine took it: {taken}");
        }
    }

    #[test]
    fn a_deletion_while_no_engine_runs_goes_to_the_next_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        engine_ends(&mut rt);
        delete(&mut rt, 3);
        assert_eq!((changes(&rt), has(&rt)), (vec![], (vec![2], 2, "Dos.".to_owned())));
        engine_is_back(&mut rt);
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), has(&rt));
    }

    #[test]
    fn a_deletion_stays_once_the_engine_tells_of_an_older_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let (id, answers) = made_unheard(&mut rt, &mut engine, "takes-deleted-late", "Vier.");
        delete(&mut rt, 3);
        let mut opened = with_state(engine.state()).unwrap();
        opened["answers"] = answers;
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 4], 2, "Dos.".to_owned()), "the engine had the unheard one as chosen");
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_take_that_the_engine_tells_of_late_is_chosen_when_only_another_one_was_deleted_since() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let (id, answers) = made_unheard(&mut rt, &mut engine, "takes-other-deleted-late", "Vier.");
        delete(&mut rt, 2);
        let mut opened = with_state(engine.state()).unwrap();
        opened["answers"] = answers;
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![3, 4], 4, "Vier.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_take_that_the_user_deleted_does_not_come_back_with_a_late_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let (id, answers) = made_unheard(&mut rt, &mut engine, "takes-deleted-seen", "Vier.");
        let mut opened = with_state(engine.state()).unwrap();
        opened["answers"] = answers;
        let again = open_again(&mut rt);
        answer(&mut rt, again, Ok(opened.clone()));
        click(&mut rt, "part-open2");
        assert_eq!(has(&rt).0, [2, 3, 4]);
        engine.stores_all(&mut rt);
        delete(&mut rt, 4);
        answer(&mut rt, id, Ok(opened));
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![2, 3], 3, "2.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_deletion_that_could_not_be_stored_goes_to_the_engine_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        delete(&mut rt, 2);
        engine.refuses(&mut rt);
        assert_eq!(toasts(&rt).len(), 1);
        assert!(toasts(&rt)[0].starts_with("Your change to a part is not saved yet"), "{:?}", toasts(&rt));
        choose(&mut rt, 1);
        engine.stores_all(&mut rt);
        assert_eq!(engine.has(), (vec![3], 1, "Two.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_deletion_that_could_not_be_stored_does_not_change_which_newer_take_is_chosen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (deleted, on_its_way) in [(2, false), (2, true), (3, false), (3, true)] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            delete(&mut rt, deleted);
            engine.refuses(&mut rt);
            engine.is_to_make(&mut rt, "takes-deletion-refused", "Vier.");
            if on_its_way {
                rest(&mut rt, 10.0);
            }
            let made = engine.makes(&rt);
            shell::engine_says(&mut rt.state, &made);
            engine.stores_all(&mut rt);
            let stays = if deleted == 2 { 3 } else { 2 };
            assert_eq!(engine.has(), (vec![stays, 4], 4, "Vier.".to_owned()), "{deleted}, on its way: {on_its_way}");
            assert_eq!(has(&rt), engine.has(), "{deleted}, on its way: {on_its_way}");
        }
    }

    /// The engine could not store the deletion at first, and does so after it read the takes for its answer.
    #[test]
    fn a_deleted_take_does_not_come_back_when_another_one_is_made_as_the_result_opens() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        delete(&mut rt, 2);
        engine.refuses(&mut rt);
        engine.is_to_make(&mut rt, "takes-deletion-opening", "Vier.");
        let id = open_again(&mut rt);
        let made = engine.makes(&rt);
        shell::engine_says(&mut rt.state, &made);
        let opened = with_state(engine.state());
        engine.stores_all(&mut rt);
        answer(&mut rt, id, opened);
        assert_eq!(engine.has(), (vec![3, 4], 4, "Vier.".to_owned()));
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn a_deletion_leaves_the_task_that_makes_another_part_as_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        for key in ["part-open3", "part-again3"] {
            click(&mut rt, key);
        }
        engine.begins(&mut rt, "takes-deleted-meanwhile");
        let task = rt.state.queue.running();
        click(&mut rt, "part-open2");
        delete(&mut rt, 3);
        engine.stores_all(&mut rt);
        assert_eq!((engine.has(), has(&rt)), ((vec![2], 2, "Dos.".to_owned()), engine.has()));
        assert_eq!(off(&rt, ["part-take-delete2-2", "part-again2"]), [false, false], "the part is not locked");
        let asked = rt.state.shell.asked.as_ref().unwrap();
        assert!(asked.iter().all(|(method, _)| method != "tts.cancel"));
        first_made(&mut rt.state);
        assert!(task.is_some() && rt.state.queue.get(task.unwrap()).is_some_and(all_made));
    }

    /// The user plays the new one of the two takes, and the player gets into it.
    fn take_2_plays(rt: &mut Runtime<AppState>, name: &str) -> Made {
        let made = play(rt, "part-take-play2-2", name);
        at(rt, 0.5);
        made
    }

    #[test]
    fn that_a_take_was_played_waits_with_the_other_changes_and_takes_none_of_their_places() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        choose(&mut rt, 1);
        write(&mut rt, "Hm.");
        rest(&mut rt, 1.0);
        let _made = take_2_plays(&mut rt, "played-waits.wav");
        assert_eq!(changes(&rt).len(), 2, "the choice and the request for the sound");
        write(&mut rt, "Zwo.");
        rest(&mut rt, 1.0);
        engine.stores_all(&mut rt);
        let sent: Vec<_> = changes(&rt).into_iter().filter(|change| change.get("parts").is_none()).collect();
        let edit = json!({ "part": 2, "edit": { "text": "Zwo." } });
        assert_eq!(sent, [json!({ "part": 2, "chosen": 1 }), json!({ "part": 2, "played": 2 }), edit]);
        assert_eq!(has(&rt), engine.has());
    }

    #[test]
    fn that_a_take_was_played_goes_with_the_take_only() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (deleted, sent) in [
            (2, vec![json!({ "part": 2, "chosen": 1 }), json!({ "part": 2, "take": 2 })]),
            (
                3,
                vec![
                    json!({ "part": 2, "chosen": 1 }),
                    json!({ "part": 2, "played": 2 }),
                    json!({ "part": 2, "take": 3 }),
                ],
            ),
        ] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            choose(&mut rt, 1);
            let _made = take_2_plays(&mut rt, "played-and-deleted.wav");
            for what in ["delete", "yes"] {
                click(&mut rt, &format!("part-take-{what}2-{deleted}"));
            }
            engine.stores_all(&mut rt);
            let told: Vec<_> = changes(&rt).into_iter().filter(|change| change.get("parts").is_none()).collect();
            assert_eq!(told, sent, "take {deleted} is deleted");
        }
    }

    #[test]
    fn a_take_that_is_made_is_not_chosen_again_because_an_older_one_was_played() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (name, answered) in [("takes-played-waits", false), ("takes-played-late", true)] {
            let (mut rt, mut engine) = Engine::with(Some(3));
            engine.is_to_make(&mut rt, name, "Vier.");
            let _made = take_2_plays(&mut rt, "played-while-made.wav");
            if answered {
                engine.takes(&rt);
                engine.answers(&mut rt);
            }
            let made = engine.makes(&rt);
            shell::engine_says(&mut rt.state, &made);
            engine.stores_all(&mut rt);
            assert!(changes(&rt).iter().any(|change| change["played"] == 2), "{name}");
            assert!(changes(&rt).iter().all(|change| change.get("chosen").is_none()), "{name}");
            assert_eq!((has(&rt), engine.has().1), (engine.has(), 4), "{name}");
        }
    }

    /// The user did not change anything.
    #[test]
    fn the_app_does_not_say_that_a_played_take_could_not_be_stored() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, mut engine) = Engine::with(Some(3));
        let _made = take_2_plays(&mut rt, "played-refused.wav");
        engine.refuses(&mut rt);
        assert_eq!(toasts(&rt), Vec::<&str>::new());
        choose(&mut rt, 1);
        rest(&mut rt, 10.0);
        engine.refuses(&mut rt);
        assert_eq!(toasts(&rt).len(), 1, "the choice waits behind it");
        engine.stores_all(&mut rt);
        assert_eq!(has(&rt), engine.has());
    }
}
