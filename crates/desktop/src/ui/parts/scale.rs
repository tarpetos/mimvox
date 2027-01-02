//! The scale beside the list of parts: its scroll bar, which stands for all parts from top to bottom.

mod marks;

use super::view::{GAP, ROW_H};
use crate::state::AppState;
use crate::ui::theme::Palette;
use rune::{Drag, El, Live, Phase, ScrollPos, Tx, el};
use std::cell::Cell;
use std::rc::Rc;

pub(super) const W: f32 = 16.0;
/// The thumb of a long list would be too low to grab.
const LEAST_H: f32 = 24.0;

/// What the list shows: `seen` points from `top` on, of `all`. The scale is as high as the list.
#[derive(Clone, Copy, Default)]
struct Stretch {
    all: f32,
    top: f32,
    seen: f32,
}

impl Stretch {
    /// The top and the height of the thumb.
    fn thumb(&self) -> (f32, f32) {
        let h = (self.seen * self.seen / self.all.max(1.0)).max(LEAST_H).min(self.seen);
        let part = (self.top / (self.all - self.seen).max(1.0)).clamp(0.0, 1.0);
        (part * (self.seen - h), h)
    }

    /// Whether the screen shows this row, at least the part of it that is at `y`.
    fn shows(&self, (row, h): (f32, f32), y: f32) -> bool {
        let end = self.top + self.seen;
        let shown = (row + h).min(end) - row.max(self.top);
        if (self.top..=end).contains(&y) { shown > 0.0 } else { shown >= h }
    }

    /// The top of the list with this row in its middle.
    fn top_for(&self, (row, h): (f32, f32)) -> f32 {
        (row - (self.seen - h).max(0.0) / 2.0).min(self.all - self.seen).max(0.0)
    }

    /// The top of the list with the top of the thumb here, if the thumb can move.
    fn top_with(&self, thumb: f32) -> Option<f32> {
        let way = self.seen - self.thumb().1;
        (way > 0.0).then(|| (thumb / way).clamp(0.0, 1.0) * (self.all - self.seen).max(0.0))
    }
}

/// The pointer on the scale, and how far it is below the top of the thumb.
#[derive(Clone, Copy)]
struct Held {
    y: f32,
    below: f32,
    click: Option<Click>,
}

/// What the user pressed and did not move yet.
#[derive(Clone, Copy)]
enum Click {
    Thumb,
    /// The mark that opens this part.
    Mark(usize),
}

#[derive(Clone)]
pub(super) struct Thumb {
    /// `[x, y, width, height]` on the scale.
    rect: Live<[f32; 4]>,
    list: Rc<Cell<Stretch>>,
    held: Rc<Cell<Option<Held>>>,
}

impl Default for Thumb {
    fn default() -> Self {
        Thumb { rect: Live::new([0.0; 4]), list: Rc::default(), held: Rc::default() }
    }
}

impl Thumb {
    /// The top of what the list shows.
    pub(super) fn top(&self) -> f32 {
        self.list.get().top
    }

    pub(super) fn follow(&self, at: ScrollPos) {
        let list = Stretch { all: at.max[1] + at.viewport[1], top: at.offset[1], seen: at.drawn[1] };
        let before = self.list.replace(list);
        let (top, h) = list.thumb();
        self.rect.set([0.0, top, W, h]);
        if (before.all, before.seen) != (list.all, list.seen) {
            // Otherwise the next move of a drag would first bring the thumb back to where it was.
            self.held.update(|held| held.map(|held| Held { below: held.y - top, ..held }));
        }
    }
}

/// Where the rows are in the whole list.
#[derive(Clone, Copy)]
pub(super) struct Places {
    pub(super) count: usize,
    /// The part whose row is open.
    pub(super) open: Option<usize>,
    /// The height of the list.
    pub(super) all: f32,
    /// The top and the height of its stretch on the screen.
    pub(super) top: f32,
    pub(super) seen: f32,
}

impl Places {
    /// How much higher the open row is than a closed one.
    fn more(&self) -> f32 {
        self.all - (self.count as f32 * (ROW_H + GAP) - GAP)
    }

    /// The top and the height of the row of a part.
    pub(super) fn of(&self, number: usize) -> (f32, f32) {
        let step = ROW_H + GAP;
        let top = (number - 1) as f32 * step;
        match self.open {
            Some(open) if open < number => (top + self.more(), ROW_H),
            Some(open) if open == number => (top, ROW_H + self.more()),
            _ => (top, ROW_H),
        }
    }

    /// The parts whose rows are wholly on the screen with the list scrolled down so far, the nearest to `number` first.
    pub(super) fn seen_from(&self, number: usize, offset: f32) -> Vec<usize> {
        let whole = |number: &usize| {
            let (top, h) = self.of(*number);
            top > offset - 0.5 && top + h < offset + self.seen + 0.5
        };
        let mut rows: Vec<_> = (1..=self.count).filter(whole).collect();
        rows.sort_by_key(|row| row.abs_diff(number));
        if rows.is_empty() {
            // An open row can be higher than the list.
            rows.push(self.at(offset + self.seen / 2.0));
        }
        rows
    }

    /// The part whose row, with the gap after it, is this far below the top of the list.
    fn at(&self, y: f32) -> usize {
        let step = ROW_H + GAP;
        let closed = |y: f32| (y / step) as usize + 1;
        let number = match self.open {
            Some(open) if closed(y) > open => closed(y - self.more()).max(open),
            _ => closed(y),
        };
        number.min(self.count)
    }
}

pub(super) fn scale(s: &AppState, p: Palette, places: Places) -> El {
    let marks = marks::marks(s, places);
    let drawn: Vec<_> = marks.iter().map(|mark| mark.view(s, p)).collect();
    let thumb = el()
        .key("parts-scale-thumb")
        .pin(Some(0.0), Some(0.0), None, None)
        .live_rect(&s.parts.thumb.rect)
        .radius(W / 2.0)
        .fill(p.well_rim.alpha(0.3))
        .border(1.0, p.well_rim.alpha(0.5));
    el().key("parts-scale")
        .a11y_hidden()
        .w(W)
        .h_full()
        .radius(W / 2.0)
        .fill(p.text_faint.alpha(0.13))
        .cursor(rune::Cursor::Pointer)
        .wheel_scrolls("parts-list")
        .preserve_focus_on_press(true)
        .on_drag(move |s: &mut AppState, d: &mut Drag, tx| {
            let thumb = &s.parts.thumb;
            let list = thumb.list.get();
            if list.seen <= 0.0 {
                return;
            }
            // Not `d.y`, as a banner can move the scale under the pointer.
            let at = d.start_y + d.dy;
            let still = (d.dx, d.dy) == (0.0, 0.0);
            let y = at / list.seen * list.all;
            let row = places.of(places.at(y));
            match d.phase {
                Phase::Down => {
                    let (mut top, h) = list.thumb();
                    let on_thumb = (top..=top + h).contains(&at);
                    let mark = marks.iter().find(|mark| mark.is_at(at)).map(|mark| mark.part);
                    if !on_thumb {
                        let to = list.top_for(mark.map_or(row, |part| places.of(part)));
                        top = Stretch { top: to, ..list }.thumb().0;
                        tx.scroll_to_y("parts-list", to);
                    }
                    let click = mark.map(Click::Mark).or(on_thumb.then_some(Click::Thumb));
                    thumb.held.set(Some(Held { y: at, below: at - top, click }));
                }
                Phase::Move => {
                    let Some(held) = thumb.held.get() else { return };
                    thumb.held.set(Some(Held { y: at, click: held.click.filter(|_| still), ..held }));
                    if let Some(to) = list.top_with(at - held.below) {
                        tx.scroll_to_y("parts-list", to);
                    }
                }
                Phase::Up => {
                    let click = thumb.held.take().and_then(|held| held.click);
                    match click.filter(|_| still && !d.cancelled()) {
                        Some(Click::Mark(part)) => open(s, tx, part),
                        // The thumb of a long list covers more than the screen shows.
                        Some(Click::Thumb) if !list.shows(row, y) => {
                            tx.scroll_to_y("parts-list", list.top_for(row));
                        }
                        _ => {}
                    }
                }
            }
        })
        .child(thumb)
        .children(drawn)
}

fn open(s: &mut AppState, tx: &mut Tx, part: usize) {
    if s.parts.part != Some(part) {
        // As after a press on its row; the text box with the focus can be gone.
        tx.focus_when_shown(format!("part-open{part}"), false);
    }
    super::go_to(s, tx, part);
}

#[cfg(test)]
mod tests {
    use super::{Places, Stretch};
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::tests::{
        a_thousand_parts, click, focused, is_seen, node, opened, redraw, tab_to, type_key, wheel_to_the_end,
    };
    use crate::ui::shell::EngineStatus;
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::json;

    /// `[x, y, width, height]` on the screen.
    pub fn rect(rt: &Runtime<AppState>, key: &str) -> Option<[f32; 4]> {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).map(|e| e.rect)
    }

    pub fn parts(count: usize) -> Runtime<AppState> {
        opened(json!(vec![json!({ "original": "Hello." }); count]))
    }

    #[test]
    fn the_scale_is_there_as_long_as_the_list_does_not_fit() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(11);
        let mut after = |act: &dyn Fn(&mut Runtime<AppState>)| {
            act(&mut rt);
            redraw(&mut rt);
            rect(&rt, "parts-scale").is_some()
        };
        let one_row_less = (1320.0, 770.0);
        let shown = [
            after(&|_| {}),
            after(&|rt| click(rt, "part-open2")),
            after(&|rt| click(rt, "part-open2")),
            after(&|rt| rt.set_viewport(one_row_less, 1.0)),
            after(&|rt| rt.set_viewport((1320.0, 820.0), 1.0)),
        ];
        assert_eq!(shown, [false, true, false, true, false]);
    }

    /// The stretch of the list on the screen, in points from the top of 40 closed rows, which are 1994 high.
    fn stretch(rt: &Runtime<AppState>) -> [f32; 2] {
        let ([_, top, _, seen], [_, first, ..]) = (rect(rt, "parts-list").unwrap(), rect(rt, "part20").unwrap());
        let from = 950.0 - (first - top);
        [from, from + seen]
    }

    /// The stretch that the thumb shows.
    fn thumb(rt: &Runtime<AppState>) -> [f32; 2] {
        let ([_, top, _, all], [_, from, _, h]) =
            (rect(rt, "parts-scale").unwrap(), rect(rt, "parts-scale-thumb").unwrap());
        [from - top, from - top + h].map(|y| y / all * 1994.0)
    }

    fn near(a: [f32; 2], b: [f32; 2]) -> bool {
        a.iter().zip(b).all(|(a, b)| (a - b).abs() < 1.0)
    }

    #[test]
    fn the_thumb_shows_the_stretch_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(40);
        let shown = |rt: &Runtime<AppState>, way: &str| {
            let on_the_screen = stretch(rt);
            assert!(near(thumb(rt), on_the_screen), "{way}: {:?}, not {on_the_screen:?}", thumb(rt));
            on_the_screen[0]
        };
        let at_first = shown(&rt, "at first");
        let (x, y) = rt.find("parts-list").unwrap();
        rt.wheel(x, y, -500.0);
        redraw(&mut rt);
        let after_the_wheel = shown(&rt, "wheel");
        tab_to(&mut rt, "part-open30");
        let after_the_keys = shown(&rt, "keyboard");
        assert!([at_first, after_the_wheel, after_the_keys].is_sorted_by(|a, b| a < b));
    }

    #[test]
    fn a_thumb_of_24_points_stands_at_the_ends_of_the_scale_with_the_list_at_its_ends() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        // Above and below the thumb.
        let room = |rt: &Runtime<AppState>| {
            let [[_, top, _, all], [_, y, _, h]] =
                ["parts-scale", "parts-scale-thumb"].map(|key| rect(rt, key).unwrap());
            [y - top, top + all - y - h].map(f32::round)
        };
        let all = rect(&rt, "parts-scale").unwrap()[3];
        assert_eq!(room(&rt), [0.0, all - 24.0]);
        wheel_to_the_end(&mut rt);
        assert_eq!(room(&rt), [all - 24.0, 0.0]);
    }

    /// The user presses the scale this far below its top, or below that of its thumb, and holds the button.
    pub fn press(rt: &mut Runtime<AppState>, key: &str, below: f32) -> [f32; 2] {
        let [x, y, w, _] = rect(rt, key).unwrap();
        let at = [x + w / 2.0, y + below];
        rt.pointer_move(at[0], at[1]);
        rt.pointer_down(at[0], at[1]);
        redraw(rt);
        at
    }

    #[test]
    fn the_list_follows_the_thumb_that_the_user_drags() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(40);
        let all = rect(&rt, "parts-scale").unwrap()[3];
        let [x, y] = press(&mut rt, "parts-scale-thumb", 10.0);
        assert_eq!(stretch(&rt)[0], 0.0);
        let mut drag = |down: f32| {
            rt.pointer_move(x, y + down);
            redraw(&mut rt);
            assert!(near(thumb(&rt), stretch(&rt)));
            stretch(&rt)
        };
        let after_100 = [100.0 / all * 1994.0, 100.0 / all * 1994.0 + all];
        assert!(near(drag(100.0), after_100));
        assert!(near(drag(2000.0), [1994.0 - all, 1994.0]));
        assert!(near(drag(100.0), after_100));
        rt.pointer_up(x, y + 100.0);
        rt.pointer_move(x, y + 200.0);
        redraw(&mut rt);
        assert!(near(stretch(&rt), after_100));
    }

    /// How far the thumb is below the top of the scale, and how far down it can go.
    fn way(rt: &Runtime<AppState>) -> [f32; 2] {
        let [[_, top, _, all], [_, y, _, h]] = ["parts-scale", "parts-scale-thumb"].map(|key| rect(rt, key).unwrap());
        [y - top, all - h]
    }

    /// Drags the thumb so far down, does this to the window or the list, and drags it 20 points further.
    fn the_thumb_goes_on_from_its_place(
        rt: &mut Runtime<AppState>,
        what: &str,
        down: f32,
        act: impl Fn(&mut Runtime<AppState>),
    ) {
        let [x, y] = press(rt, "parts-scale-thumb", 10.0);
        rt.pointer_move(x, y + down);
        redraw(rt);
        act(rt);
        rt.settle_all();
        redraw(rt);
        let ([before, end], list) = (way(rt), rect(rt, "parts-rows").unwrap()[1]);
        rt.pointer_move(x, y + down + 20.0);
        redraw(rt);
        let after = way(rt)[0];
        assert!((after - before - 20.0).abs() < 0.5, "{what}: {before} to {after} of {end}");
        assert!(rect(rt, "parts-rows").unwrap()[1] < list, "{what}: the list does not go down");
        rt.pointer_up(x, y + down + 20.0);
        redraw(rt);
    }

    #[test]
    fn a_drag_goes_on_from_the_place_of_the_thumb_after_the_window_changed_its_height() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let cases = [
            (14, 0.0, 620.0, 820.0),
            (40, 100.0, 620.0, 820.0),
            (40, 100.0, 820.0, 620.0),
            (1000, 100.0, 620.0, 820.0),
        ];
        for (count, down, from, to) in cases {
            let mut rt = parts(count);
            rt.set_viewport((1320.0, from), 1.0);
            redraw(&mut rt);
            let what = format!("{count} parts, {from} to {to}");
            the_thumb_goes_on_from_its_place(&mut rt, &what, down, |rt| rt.set_viewport((1320.0, to), 1.0));
        }
    }

    #[test]
    fn a_drag_goes_on_from_the_place_of_the_thumb_after_a_row_opened_or_closed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = opened(json!(vec![json!({ "original": "Hello.\n".repeat(10) }); 40]));
        for what in ["opens", "closes"] {
            let all = rect(&rt, "parts-scale-thumb").unwrap()[3];
            the_thumb_goes_on_from_its_place(&mut rt, what, 100.0, |rt| {
                crate::ui::parts::press(&mut rt.state, 3);
                redraw(rt);
            });
            assert!((rect(&rt, "parts-scale-thumb").unwrap()[3] - all).abs() > 5.0, "{what}");
        }
    }

    #[test]
    fn a_drag_goes_on_from_the_place_of_the_thumb_after_a_banner_moved_the_scale() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(40);
        let running = std::mem::replace(&mut rt.state.shell.engine, EngineStatus::Idle);
        let stopped = EngineStatus::Stopped { code: None, detail: String::new().into() };
        for (what, engine) in [("comes", stopped), ("goes", running)] {
            let top = rect(&rt, "parts-scale").unwrap()[1];
            let engine = std::cell::Cell::new(Some(engine));
            the_thumb_goes_on_from_its_place(&mut rt, what, 100.0, |rt| {
                rt.state.shell.engine = engine.take().unwrap();
                redraw(rt);
            });
            assert!((rect(&rt, "parts-scale").unwrap()[1] - top).abs() > 40.0, "{what}");
        }
    }

    #[test]
    fn a_thumb_as_high_as_the_scale_does_not_move() {
        // The last two lists fit, and the last one is not laid out yet.
        for (all, seen) in [(1994.0, 24.0), (1994.0, 10.0), (100.0, 100.0), (0.0, 0.0)] {
            let list = Stretch { all, top: 0.0, seen };
            let at_the_end = Stretch { top: all - seen, ..list };
            assert_eq!([list, at_the_end].map(|list| list.thumb()), [(0.0, seen); 2], "{seen} of {all}");
            assert_eq!([-5.0, 0.0, 5.0].map(|y| list.top_with(y)), [None; 3], "{seen} of {all}");
        }
    }

    #[test]
    fn the_scale_of_a_list_without_height_moves_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for moves in [false, true] {
            let mut rt = parts(40);
            let [x, y] = press(&mut rt, "parts-scale-thumb", 18.0);
            let list = &rt.state.parts.thumb.list;
            list.set(Stretch { seen: 0.0, ..list.get() });
            if moves {
                rt.pointer_move(x, y + 20.0);
            }
            rt.pointer_up(x, y);
            redraw(&mut rt);
            assert_eq!(stretch(&rt)[0], 0.0, "moves: {moves}");
        }
    }

    #[test]
    fn a_drag_ends_when_the_whole_list_fits() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(12);
        let [x, y] = press(&mut rt, "parts-scale-thumb", 10.0);
        rt.set_viewport((1320.0, 900.0), 1.0);
        redraw(&mut rt);
        assert_eq!(rect(&rt, "parts-scale"), None);
        rt.pointer_move(x, y + 20.0);
        redraw(&mut rt);
        rt.set_viewport((1320.0, 820.0), 1.0);
        redraw(&mut rt);
        rt.pointer_move(x, y + 40.0);
        redraw(&mut rt);
        assert_eq!(way(&rt)[0], 0.0);
    }

    /// The user presses the scale at this part (0..1) of its height.
    fn press_at(rt: &mut Runtime<AppState>, part: f32) -> [f32; 2] {
        let all = rect(rt, "parts-scale").unwrap()[3];
        press(rt, "parts-scale", all * part)
    }

    /// How far the middle of the row of a part is below that of the list.
    fn off_the_middle(rt: &Runtime<AppState>, number: usize) -> f32 {
        let middle = |key: &str| rect(rt, key).map(|[_, y, _, h]| y + h / 2.0);
        let row = middle(&format!("part{number}")).unwrap_or_else(|| panic!("no row of part {number}"));
        row - middle("parts-list").unwrap()
    }

    #[test]
    fn a_press_beside_the_thumb_brings_the_part_at_that_place_to_the_middle() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        // 699 rows of 44 points with their gaps of 6 are above it, and 49994 are all.
        for y in [34_951.0, 34_972.0, 34_993.0] {
            wheel_to_the_end(&mut rt);
            press_at(&mut rt, y / 49_994.0);
            assert!(off_the_middle(&rt, 700).abs() < 1.0, "{y}: {}", off_the_middle(&rt, 700));
        }
    }

    #[test]
    fn a_click_inside_the_thumb_brings_a_part_that_is_not_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        // The thumb is 24 points high, and what the screen shows takes 6.2 of them.
        let [x, y] = press(&mut rt, "parts-scale-thumb", 18.0);
        assert!(is_seen(&rt, 1), "before the user lets go");
        rt.pointer_up(x, y);
        redraw(&mut rt);
        assert!(off_the_middle(&rt, 33).abs() < 1.0, "{}", off_the_middle(&rt, 33));
    }

    #[test]
    fn a_click_inside_the_thumb_leaves_a_part_on_the_screen_where_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let few = parts(40);
        let seen = rect(&few, "parts-scale").unwrap()[3];
        let shown = seen * seen / 1994.0;
        for (mut rt, places) in [(a_thousand_parts(), [0.5, 6.0]), (few, [0.5, shown - 0.5])] {
            let before = rect(&rt, "parts-rows");
            for below in places {
                let [x, y] = press(&mut rt, "parts-scale-thumb", below);
                rt.pointer_up(x, y);
                redraw(&mut rt);
                assert_eq!(rect(&rt, "parts-rows"), before, "{below}");
            }
        }
    }

    #[test]
    fn a_drag_that_comes_back_or_is_canceled_is_no_click() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        let [x, y] = press(&mut rt, "parts-scale-thumb", 18.0);
        for down in [5.0, 0.0] {
            rt.pointer_move(x, y + down);
            redraw(&mut rt);
        }
        rt.pointer_up(x, y);
        redraw(&mut rt);
        assert!(is_seen(&rt, 1), "back");
        press(&mut rt, "parts-scale-thumb", 18.0);
        type_key(&mut rt, Key::Escape);
        assert!(is_seen(&rt, 1), "canceled");
    }

    #[test]
    fn a_click_inside_the_thumb_on_the_gap_after_a_part_brings_that_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        for (gap, part) in [(2896.0, 58), (2549.0, 51)] {
            assert!(!is_seen(&rt, part), "{part}");
            let [x, y] = press_at(&mut rt, gap / 49_994.0);
            rt.pointer_up(x, y);
            redraw(&mut rt);
            assert!(off_the_middle(&rt, part).abs() < 1.0, "{part}: {}", off_the_middle(&rt, part));
        }
    }

    #[test]
    fn a_press_that_leaves_the_thumb_sideways_is_no_click() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for back in [false, true] {
            let mut rt = a_thousand_parts();
            let [x, y] = press(&mut rt, "parts-scale-thumb", 18.0);
            rt.pointer_move(x + 30.0, y);
            redraw(&mut rt);
            rt.pointer_up(if back { x } else { x + 30.0 }, y);
            redraw(&mut rt);
            assert!(is_seen(&rt, 1), "back: {back}");
        }
    }

    #[test]
    fn a_press_at_the_end_of_the_scale_shows_the_whole_last_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (mut rt, last) in [(parts(40), 40), (a_thousand_parts(), 1000)] {
            let all = rect(&rt, "parts-scale").unwrap()[3];
            press(&mut rt, "parts-scale", all - 0.5);
            assert!(is_seen(&rt, last), "{last}");
        }
    }

    #[test]
    fn a_press_beside_the_thumb_goes_on_as_a_drag() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        let [x, y] = press_at(&mut rt, 0.3);
        let top = |rt: &Runtime<AppState>| rect(rt, "parts-scale-thumb").unwrap()[1];
        let before = top(&rt);
        rt.pointer_move(x, y + 100.0);
        redraw(&mut rt);
        assert!((top(&rt) - before - 100.0).abs() < 1.0, "{before} to {}", top(&rt));
    }

    #[test]
    fn the_places_follow_from_the_numbers_and_the_height_of_the_open_row() {
        let places = Places { count: 4, open: Some(2), all: 4.0 * 44.0 + 3.0 * 6.0 + 100.0, top: 0.0, seen: 100.0 };
        assert_eq!(
            [1, 2, 3, 4].map(|number| places.of(number)),
            [(0.0, 44.0), (50.0, 144.0), (200.0, 44.0), (250.0, 44.0)]
        );
        assert_eq!([0.0, 49.0, 50.0, 199.0, 200.0, 294.0].map(|y| places.at(y)), [1, 1, 2, 2, 3, 4]);
    }

    #[test]
    fn the_part_at_a_place_is_the_one_whose_row_is_there() {
        for open in [None, Some(1), Some(3), Some(5)] {
            let more = if open.is_some() { 117.0 } else { 0.0 };
            let places = Places { count: 5, open, all: 5.0 * 44.0 + 4.0 * 6.0 + more, top: 0.0, seen: 100.0 };
            for number in 1..=5 {
                let (top, h) = places.of(number);
                let ends = [top, top + 1.0, top + h, top + h + 5.0].map(|y| places.at(y));
                assert_eq!(ends, [number; 4], "{number} with {open:?} open");
            }
            assert_eq!([-10.0, 1e6].map(|y| places.at(y)), [1, 5]);
        }
    }

    #[test]
    fn a_row_higher_than_the_list_is_the_nearest_one_when_no_whole_row_is_on_the_screen() {
        // The third row goes from 100 to 344.
        let places = Places { count: 10, open: Some(3), all: 694.0, top: 0.0, seen: 150.0 };
        let nearest = |offset: f32| [1, 10].map(|number| places.seen_from(number, offset)[0]);
        assert_eq!([80.0, 150.0, 340.0].map(nearest), [[3, 3], [3, 3], [4, 5]]);
    }

    /// So many parts, of which the first is open and has ten lines of text, and the height of its row.
    fn with_a_long_one_open(count: usize) -> (Runtime<AppState>, f32) {
        let mut all = vec![json!({ "original": "Hello.\n".repeat(10) })];
        all.resize(count, json!({ "original": "Bye." }));
        let mut rt = opened(json!(all));
        click(&mut rt, "part-open1");
        rt.settle_all();
        redraw(&mut rt);
        let row = rect(&rt, "part1").unwrap()[3];
        assert!(row > 200.0, "{row}");
        (rt, row)
    }

    #[test]
    fn an_open_row_moves_the_places_of_the_parts_after_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, open) = with_a_long_one_open(40);
        let more = open - 44.0;
        press_at(&mut rt, (more + 19.0 * 50.0 + 22.0) / (more + 1994.0));
        assert!(off_the_middle(&rt, 20).abs() < 1.0, "{}", off_the_middle(&rt, 20));
    }

    #[test]
    fn a_row_that_closes_outside_the_screen_moves_the_places_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _) = with_a_long_one_open(100);
        wheel_to_the_end(&mut rt);
        assert_eq!(rect(&rt, "part1"), None);
        // The first closes as the last opens, which closes too.
        for _ in 0..2 {
            click(&mut rt, "part-open100");
        }
        rt.settle_all();
        redraw(&mut rt);
        press_at(&mut rt, (49.0 * 50.0 + 22.0) / 4994.0);
        assert!(off_the_middle(&rt, 50).abs() < 1.0, "{}", off_the_middle(&rt, 50));
        let [seen, h] = ["parts-list", "parts-scale-thumb"].map(|key| rect(&rt, key).unwrap()[3]);
        assert!((h - seen * seen / 4994.0).abs() < 0.1, "{h}");
    }

    #[test]
    fn the_thumb_shows_the_stretch_on_the_screen_after_the_window_changed_its_size() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(40);
        wheel_to_the_end(&mut rt);
        for size in [(1320.0, 640.0), (1100.0, 1000.0), (1320.0, 820.0)] {
            let before = stretch(&rt);
            rt.set_viewport(size, 1.0);
            redraw(&mut rt);
            let on_the_screen = stretch(&rt);
            assert!(!near(on_the_screen, before), "{size:?}");
            assert!(near(thumb(&rt), on_the_screen), "{size:?}: {:?}, not {on_the_screen:?}", thumb(&rt));
        }
    }

    #[test]
    fn the_places_follow_the_open_row_as_the_window_makes_it_higher() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut all = vec![json!({ "original": "Hello, how are you today? ".repeat(9) })];
        all.resize(40, json!({ "original": "Bye." }));
        let mut rt = opened(json!(all));
        click(&mut rt, "part-open1");
        let height = |rt: &mut Runtime<AppState>| {
            rt.settle_all();
            redraw(rt);
            rect(rt, "part1").unwrap()[3]
        };
        let wide = height(&mut rt);
        rt.set_viewport((1000.0, 820.0), 1.0);
        let more = height(&mut rt) - 44.0;
        assert!(more + 44.0 > wide, "{wide} to {}", more + 44.0);
        press_at(&mut rt, (more + 19.0 * 50.0 + 22.0) / (more + 1994.0));
        assert!(off_the_middle(&rt, 20).abs() < 1.0, "{}", off_the_middle(&rt, 20));
    }

    #[test]
    fn the_places_follow_the_open_row_as_the_window_changes_its_height_outside_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut all = vec![json!({ "original": "Hello, how are you today? ".repeat(9) })];
        all.resize(100, json!({ "original": "Bye." }));
        let mut rt = opened(json!(all));
        click(&mut rt, "part-open1");
        let resize = |rt: &mut Runtime<AppState>, width: f32| {
            rt.set_viewport((width, 820.0), 1.0);
            rt.settle_all();
            redraw(rt);
        };
        let [narrow, wide] = [1000.0, 1320.0].map(|width| {
            resize(&mut rt, width);
            (width, rect(&rt, "part1").unwrap()[3] - 44.0)
        });
        assert!(narrow.1 > wide.1 + 10.0, "{narrow:?}, {wide:?}");
        for (width, more) in [narrow, wide] {
            wheel_to_the_end(&mut rt);
            resize(&mut rt, width);
            assert_eq!(rect(&rt, "part1"), None);
            let (middle, all) = (more + 49.0 * 50.0 + 22.0, more + 4994.0);
            let [x, y] = press_at(&mut rt, middle / all);
            rt.pointer_up(x, y);
            assert!(off_the_middle(&rt, 50).abs() < 1.0, "{width}: {}", off_the_middle(&rt, 50));
            let [[_, top, _, seen], [_, y, _, h]] =
                ["parts-scale", "parts-scale-thumb"].map(|key| rect(&rt, key).unwrap());
            let shown = [y - top, h].map(|points| points / seen * all);
            assert!(near(shown, [middle - seen / 2.0, seen]), "{width}: {shown:?}");
        }
    }

    #[test]
    fn the_wheel_over_the_scale_scrolls_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(40);
        let (x, y) = rt.find("parts-scale").unwrap();
        rt.wheel(x, y, -100.0);
        redraw(&mut rt);
        assert_eq!(stretch(&rt)[0], 100.0);
    }

    #[test]
    fn a_press_on_the_scale_leaves_the_focus_in_the_text_of_a_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = a_thousand_parts();
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        let [x, y] = press_at(&mut rt, 0.999);
        rt.pointer_up(x, y);
        redraw(&mut rt);
        assert!(is_seen(&rt, 1000));
        type_key(&mut rt, Key::Text("!".into()));
        assert_eq!((focused(&rt), is_seen(&rt, 1)), (vec!["part-text".to_owned()], true));
    }

    /// The list tells its place itself, and lets it scroll.
    #[test]
    fn a_screen_reader_finds_the_list_without_the_scale() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = parts(40);
        assert!(rect(&rt, "parts-scale").is_some());
        assert_eq!(["parts-list", "parts-scale"].map(|key| node(&rt, key).is_some()), [true, false]);
    }

    #[test]
    fn tab_does_not_go_to_the_scale() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = parts(40);
        let scale = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("parts-scale")).unwrap();
        assert!(!scale.focusable);
    }
}
