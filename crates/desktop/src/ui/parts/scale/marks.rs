//! The marks on the scale: the parts that are selected, changed or not played yet.

use super::{Places, W};
use crate::i18n::tf;
use crate::state::AppState;
use crate::ui::parts::view::ROW_H;
use crate::ui::parts::{lock, state};
use crate::ui::speak::one_line;
use crate::ui::theme::Palette;
use rune::{El, Side, el, row};

/// Nearer parts have one mark.
const STEP: f32 = 4.0;
const LEAST_H: f32 = 6.0;
const MOST_H: f32 = 16.0;
const RADIUS: f32 = 3.0;
/// The pointer is still on a mark this far beside it.
const AROUND: f32 = 3.0;

/// What a mark says of its parts.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Says {
    /// Selected, waits or is being made.
    makes: bool,
    /// Changed, or has a take not played yet.
    new: bool,
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Mark {
    /// The first part that it stands for.
    pub(super) part: usize,
    says: Says,
    top: f32,
    h: f32,
    /// Where the pointer is on it.
    from: f32,
    to: f32,
}

impl Mark {
    pub(super) fn is_at(&self, y: f32) -> bool {
        (self.from..self.to).contains(&y)
    }

    pub(super) fn view(&self, s: &AppState, p: Palette) -> El {
        let half = |ink, corners| el().grow(1.0).h_full().fill(ink).corners(corners);
        let mark = row()
            .key(format!("parts-scale-mark{}", self.part))
            .pin(Some(2.0), Some(self.top - self.from), Some(2.0), None)
            .h(self.h)
            .radius(RADIUS);
        let mark = match self.says {
            Says { makes: true, new: true } => {
                mark.child(half(p.warn, [RADIUS, 0.0, 0.0, RADIUS])).child(half(p.accent, [0.0, RADIUS, RADIUS, 0.0]))
            }
            Says { makes: true, new: false } => mark.fill(p.accent),
            Says { makes: false, .. } => mark.fill(p.warn),
        };
        let says = one_line(s.parts.chosen_text(self.part).unwrap_or_default());
        el().key(format!("parts-scale-near{}", self.part))
            .pin(Some(0.0), Some(self.from), None, None)
            .size(W, self.to - self.from)
            .help(tf("parts.part", &[("n", &self.part), ("text", &says)]))
            .help_side(Side::Left)
            .child(mark)
    }
}

/// From the top down.
fn placed(parts: impl IntoIterator<Item = (usize, Says)>, places: Places) -> Vec<Mark> {
    let h = (ROW_H / places.all.max(1.0) * places.seen - 2.0).clamp(LEAST_H, MOST_H);
    // The mark of the last row ends with the scale.
    let by = (places.seen - h).max(0.0) / (places.all - ROW_H).max(1.0);
    let mut marks: Vec<Mark> = Vec::new();
    for (part, says) in parts {
        let top = places.of(part).0 * by;
        let (mut from, to) = ((top - AROUND).max(0.0), (top + h + AROUND).min(places.seen));
        if let Some(last) = marks.last_mut() {
            if top - last.top < STEP {
                last.says = Says { makes: last.says.makes || says.makes, new: last.says.new || says.new };
                continue;
            }
            last.h = last.h.min(top - last.top - 1.0);
            let middle = (last.top + last.h + top) / 2.0;
            (last.to, from) = (last.to.min(middle), from.max(middle));
        }
        marks.push(Mark { part, says, top, h, from, to });
    }
    marks
}

pub(super) fn marks(s: &AppState, places: Places) -> Vec<Mark> {
    let sent = lock::all(s);
    let says = |part: usize| Says {
        makes: s.parts.selection.has(part) || sent.contains(&part),
        new: state::of(s, part).is_some(),
    };
    let all = (1..=places.count).map(|part| (part, says(part)));
    placed(all.filter(|(_, says)| says.makes || says.new), places)
}

#[cfg(test)]
mod tests {
    use super::{Says, placed};
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::scale::Places;
    use crate::ui::parts::scale::tests::{parts, press, rect};
    use crate::ui::parts::selection;
    use crate::ui::parts::tests::{
        answer, click, focused, is_seen, node, opened, ready_with_two, redraw, type_key, wheel_to_the_end, with_parts,
        with_segments, write,
    };
    use crate::ui::parts::turn::tests::task_of;
    use crate::ui::theme::Palette;
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    const SELECTED: Says = Says { makes: true, new: false };
    const NEW: Says = Says { makes: false, new: true };
    const BOTH: Says = Says { makes: true, new: true };

    /// The places of so many rows on a list of this height, with an open one that is so much higher.
    fn places(count: usize, seen: f32, open: Option<usize>, more: f32) -> Places {
        let all = count as f32 * 50.0 - 6.0 + if open.is_some() { more } else { 0.0 };
        Places { count, open, all, top: 0.0, seen }
    }

    const HEIGHTS: [f32; 6] = [120.0, 300.0, 437.0, 560.5, 733.25, 1400.0];

    /// Where a mark for this part alone would be.
    fn alone(part: usize, at: Places) -> f32 {
        placed([(part, SELECTED)], at)[0].top
    }

    #[test]
    fn marks_nearer_than_4_points_become_one_that_opens_the_first() {
        for seen in HEIGHTS {
            for open in [None, Some(1), Some(500), Some(1000)] {
                let at = places(1000, seen, open, 300.0);
                let marks = placed((1..=1000).map(|part| (part, SELECTED)), at);
                let what = format!("{seen} high, {open:?} open");
                assert!((seen / 5.0..=seen / 4.0 + 1.0).contains(&(marks.len() as f32)), "{what}: {}", marks.len());
                assert_eq!(marks[0].part, 1, "{what}");
                for two in marks.windows(2) {
                    let [a, b] = [two[0], two[1]];
                    assert_eq!(b.top, alone(b.part, at), "{what}: {b:?}");
                    assert!(b.top - a.top >= 4.0, "{what}: {a:?} {b:?}");
                    assert!(alone(b.part - 1, at) - a.top < 4.0, "{what}: part {} joins {a:?}", b.part - 1);
                }
            }
        }
    }

    #[test]
    fn a_mark_covers_no_other_and_stays_on_the_scale() {
        for seen in HEIGHTS {
            for (count, open) in [(20, None), (100, Some(100)), (1000, None), (1000, Some(3)), (1000, Some(1000))] {
                let marks = placed((1..=count).map(|part| (part, SELECTED)), places(count, seen, open, 300.0));
                let what = format!("{seen} high, {count} parts, {open:?} open");
                let [first, last] = [marks[0], marks[marks.len() - 1]];
                assert!(first.top >= 0.0 && last.top + last.h <= seen + 0.01, "{what}: {first:?} {last:?}");
                assert!(marks.iter().all(|mark| (3.0..=16.0).contains(&mark.h)), "{what}: {marks:?}");
                let covers = marks.windows(2).find(|two| two[0].top + two[0].h > two[1].top - 0.99);
                assert!(covers.is_none(), "{what}: {covers:?}");
            }
        }
    }

    #[test]
    fn a_mark_says_what_is_true_of_any_of_its_parts() {
        // Nine parts are 5 points high.
        let at = places(1000, 560.0, None, 0.0);
        let says = |parts: &[(usize, Says)]| -> Vec<(usize, Says)> {
            placed(parts.iter().copied(), at).iter().map(|mark| (mark.part, mark.says)).collect()
        };
        assert_eq!(says(&[(100, SELECTED), (103, NEW), (200, NEW)]), [(100, BOTH), (200, NEW)]);
        assert_eq!(says(&[(100, NEW), (101, NEW), (103, NEW)]), [(100, NEW)]);
        assert_eq!(says(&[(100, SELECTED), (109, NEW)]), [(100, SELECTED), (109, NEW)]);
        assert_eq!(says(&[(100, BOTH), (103, NEW)]), [(100, BOTH)]);
        assert_eq!(says(&[]), []);
    }

    #[test]
    fn the_pointer_is_on_one_mark_at_most_and_on_each_somewhat_beside_it() {
        for count in [20, 100, 1000] {
            let marks = placed((1..=count).map(|part| (part, SELECTED)), places(count, 560.0, None, 0.0));
            let on = |y: f32| marks.iter().filter(|mark| mark.is_at(y)).map(|mark| mark.part).collect::<Vec<_>>();
            for y in 0..5600 {
                assert!(on(y as f32 / 10.0).len() < 2, "{count} parts, {}", y as f32 / 10.0);
            }
            for mark in &marks {
                assert_eq!(on(mark.top + mark.h / 2.0), [mark.part], "{count} parts");
            }
        }
        let [mark] = placed([(50, SELECTED)], places(100, 560.0, None, 0.0))[..] else { panic!() };
        let end = mark.top + mark.h;
        let near = [mark.top - 3.5, mark.top - 2.5, end + 2.5, end + 3.5].map(|y| mark.is_at(y));
        assert_eq!(near, [false, true, true, false]);
    }

    /// The marks from the top down, and what the colors say.
    fn drawn(rt: &Runtime<AppState>) -> Vec<(usize, Says)> {
        let p = Palette::new();
        let all = rt.elements();
        let of = |path: &str, color| {
            let mut inside = all.iter().filter(|e| e.path == path || e.path.starts_with(&format!("{path}/")));
            inside.any(|e| e.fill == color)
        };
        let marks = all.iter().filter_map(|e| Some((e, e.key.as_deref()?.strip_prefix("parts-scale-mark")?)));
        let mut marks: Vec<_> = marks
            .map(|(e, part)| {
                let says = Says { makes: of(&e.path, p.accent), new: of(&e.path, p.warn) };
                (e.rect[1], (part.parse().unwrap(), says))
            })
            .collect();
        marks.sort_by(|a, b| a.0.total_cmp(&b.0));
        marks.into_iter().map(|(_, mark)| mark).collect()
    }

    /// 100 parts with these new takes: the number of the part, that of its chosen take, and whether its new take was
    /// played.
    fn with_takes(takes: &[(usize, u32, bool)]) -> Runtime<AppState> {
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        let mut parts = with_segments(json!(vec![json!({ "original": "Hello." }); 100])).unwrap();
        let take = |played| json!([{ "take": 2, "text": "Hi there.", "played": played }]);
        let state = takes.iter().map(|(part, chosen, played)| {
            let takes = take(played);
            json!({ "part": part, "takes": takes, "chosen": chosen })
        });
        parts["state"] = state.collect::<Vec<Value>>().into();
        answer(&mut rt, 1, Ok(parts));
        rt
    }

    fn select(rt: &mut Runtime<AppState>, parts: &[usize]) {
        for part in parts {
            selection::press(&mut rt.state, *part);
        }
        redraw(rt);
    }

    #[test]
    fn the_scale_marks_selected_changed_and_unplayed_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(40, 2, true), (60, 1, false), (70, 1, true), (80, 2, false)]);
        assert_eq!(drawn(&rt), [(40, NEW), (60, NEW), (80, NEW)]);
        select(&mut rt, &[20, 80]);
        assert_eq!(drawn(&rt), [(20, SELECTED), (40, NEW), (60, NEW), (80, BOTH)]);
    }

    #[test]
    fn the_scale_marks_a_part_that_waits_or_is_being_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(60, 2, true)]);
        let sent = |parts: [usize; 2]| parts.map(|n| json!({ "id": n.to_string(), "part": n, "text": "Hi." }));
        let task = rt.state.queue.add_job(task_of("/o/a.wav", "a1", json!(sent([30, 60]))), 1.0);
        rt.state.queue.add_job(task_of("/o/b.wav", "b2", json!(sent([10, 90]))), 1.0);
        for is_made in [false, true] {
            if is_made {
                rt.state.queue.started(task);
            }
            redraw(&mut rt);
            assert_eq!(drawn(&rt), [(30, SELECTED), (60, BOTH)], "is made: {is_made}");
        }
    }

    #[test]
    fn a_thousand_marked_parts_have_few_marks_that_cover_none() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(1000);
        select(&mut rt, &(1..=1000).collect::<Vec<_>>());
        click(&mut rt, "part-open2");
        for height in [620.0, 820.0, 1300.0] {
            rt.set_viewport((1320.0, height), 1.0);
            rt.settle_all();
            redraw(&mut rt);
            let scale = rect(&rt, "parts-scale").unwrap();
            let inside = rt.elements().iter().filter(|e| e.path.contains("/parts-scale/")).count();
            assert!(inside < 700, "{height}: {inside}");
            let marks = drawn(&rt);
            assert!(marks.len() as f32 > scale[3] / 5.0, "{height}: {}", marks.len());
            let rects: Vec<_> =
                marks.iter().map(|(part, _)| rect(&rt, &format!("parts-scale-mark{part}")).unwrap()).collect();
            assert!(rects.windows(2).all(|two| two[0][1] + two[0][3] < two[1][1]), "{height}: {rects:?}");
            let [_, y, _, h] = rects[rects.len() - 1];
            assert!(rects[0][1] >= scale[1] && y + h <= scale[1] + scale[3] + 0.01, "{height}: {scale:?} {rects:?}");
        }
    }

    #[test]
    fn a_list_that_fits_has_no_marks() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(11);
        select(&mut rt, &[3]);
        assert_eq!(drawn(&rt), []);
        rt.set_viewport((1320.0, 620.0), 1.0);
        redraw(&mut rt);
        assert_eq!(drawn(&rt), [(3, SELECTED)]);
    }

    /// How far the middle of a mark is down the scale, of 1.
    fn place(rt: &Runtime<AppState>, part: usize) -> f32 {
        let [_, top, _, all] = rect(rt, "parts-scale").unwrap();
        let [_, y, _, h] = rect(rt, &format!("parts-scale-mark{part}")).unwrap();
        (y + h / 2.0 - top) / all
    }

    #[test]
    fn a_mark_is_at_the_place_of_its_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(1, 2, true), (60, 2, true), (100, 2, true)]);
        let part = |n: usize| (n as f32 - 0.5) * 50.0;
        for n in [1, 60, 100] {
            assert!((place(&rt, n) - part(n) / 4994.0).abs() < 0.005, "{n}: {}", place(&rt, n));
        }
        click(&mut rt, "part-open2");
        rt.settle_all();
        redraw(&mut rt);
        let more = rect(&rt, "part2").unwrap()[3] - 44.0;
        assert!(more > 80.0, "{more}");
        for (n, more_above) in [(1, 0.0), (60, more), (100, more)] {
            let middle = (part(n) + more_above) / (4994.0 + more);
            assert!((place(&rt, n) - middle).abs() < 0.005, "{n}: {}, not {middle}", place(&rt, n));
        }
    }

    /// The user presses the middle of this mark and holds the button.
    fn press_mark(rt: &mut Runtime<AppState>, part: usize) -> [f32; 2] {
        let key = format!("parts-scale-mark{part}");
        let h = rect(rt, &key).unwrap()[3];
        press(rt, &key, h / 2.0)
    }

    fn click_mark(rt: &mut Runtime<AppState>, part: usize) {
        let [x, y] = press_mark(rt, part);
        rt.pointer_up(x, y);
        redraw(rt);
        rt.settle_all();
        redraw(rt);
    }

    #[test]
    fn a_click_on_a_mark_opens_its_part_and_brings_it_to_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(60, 2, true), (99, 2, true)]);
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        write(&mut rt, "Changed.");
        for part in [60, 99, 1] {
            click_mark(&mut rt, part);
            assert_eq!((rt.state.parts.part, is_seen(&rt, part)), (Some(part), true), "{part}");
            assert_eq!(focused(&rt), [format!("part-open{part}")]);
        }
        assert_eq!(rt.state.parts.text.edit.text, "Changed.");
    }

    #[test]
    fn a_click_on_the_mark_of_the_open_part_brings_it_back_and_leaves_it_open_with_the_focus_in_its_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(1, 2, true)]);
        click(&mut rt, "part-open1");
        click(&mut rt, "part-text");
        wheel_to_the_end(&mut rt);
        assert!(!is_seen(&rt, 1));
        click_mark(&mut rt, 1);
        assert_eq!((rt.state.parts.part, is_seen(&rt, 1)), (Some(1), true));
        assert_eq!(focused(&rt), ["part-text"]);
    }

    #[test]
    fn a_click_on_a_mark_that_lies_on_the_thumb_opens_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = parts(1000);
        // The thumb is 24 points high, and part 30 is 16 points down the scale but not on the screen.
        select(&mut rt, &[30]);
        let [[_, top, _, h], [_, y, ..]] =
            ["parts-scale-thumb", "parts-scale-mark30"].map(|key| rect(&rt, key).unwrap());
        assert!((top..top + h - 3.0).contains(&y));
        let [x, y] = press_mark(&mut rt, 30);
        assert_eq!((rt.state.parts.part, is_seen(&rt, 1)), (None, true), "before the user lets go");
        rt.pointer_up(x, y);
        redraw(&mut rt);
        rt.settle_all();
        redraw(&mut rt);
        assert_eq!((rt.state.parts.part, is_seen(&rt, 30)), (Some(30), true));
    }

    #[test]
    fn a_press_on_a_mark_that_moves_is_a_drag_of_the_thumb() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (marked, back) in [(2, false), (2, true), (60, false), (60, true)] {
            let mut rt = with_takes(&[(marked, 2, true)]);
            let what = format!("{marked}, back: {back}");
            let thumb = |rt: &Runtime<AppState>| rect(rt, "parts-scale-thumb").unwrap()[1];
            let [x, y] = press_mark(&mut rt, marked);
            let before = thumb(&rt);
            rt.pointer_move(x, y + 60.0);
            redraw(&mut rt);
            assert!((thumb(&rt) - before - 60.0).abs() < 1.0, "{what}: {before} to {}", thumb(&rt));
            if back {
                rt.pointer_move(x, y);
                redraw(&mut rt);
            }
            rt.pointer_up(x, if back { y } else { y + 60.0 });
            redraw(&mut rt);
            assert_eq!(rt.state.parts.part, None, "{what}");
        }
    }

    #[test]
    fn a_canceled_press_on_a_mark_opens_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(2, 2, true)]);
        let [x, y] = press_mark(&mut rt, 2);
        type_key(&mut rt, Key::Escape);
        rt.pointer_up(x, y);
        redraw(&mut rt);
        assert_eq!(rt.state.parts.part, None);
    }

    /// The parts of the second result come while the user presses a mark, and are on the screen at once or not yet.
    #[test]
    fn a_press_on_a_mark_of_another_result_opens_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (before_the_press, is_drawn) in [(true, false), (false, false), (false, true)] {
            let mut rt = with_takes(&[(60, 2, true)]);
            click(&mut rt, "parts2");
            let [x, y, w, h] = rect(&rt, "parts-scale-mark60").unwrap();
            let (x, y) = (x + w / 2.0, y + h / 2.0);
            let mut other = with_parts(100).unwrap();
            (other["path"], other["sha256"]) = ("/o/b.wav".into(), "b2".into());
            let comes = |rt: &mut Runtime<AppState>| {
                let msg = crate::engine::EngineMsg::Response { id: 2, result: Ok(other.clone()) };
                crate::ui::shell::engine_says(&mut rt.state, &msg);
                if is_drawn {
                    redraw(rt);
                }
            };
            rt.pointer_move(x, y);
            if before_the_press {
                comes(&mut rt);
            }
            rt.pointer_down(x, y);
            if !before_the_press {
                comes(&mut rt);
            }
            rt.pointer_up(x, y);
            redraw(&mut rt);
            let of = rt.state.parts.open.as_ref().unwrap().sha256.clone();
            let what = format!("before the press: {before_the_press}, drawn: {is_drawn}");
            assert_eq!((of.as_str(), rt.state.parts.part), ("b2", None), "{what}");
            assert!(is_seen(&rt, 1), "{what}");
        }
    }

    fn point_at(rt: &mut Runtime<AppState>, key: &str, below: f32) {
        let [x, y, w, _] = rect(rt, key).unwrap();
        rt.pointer_move(x + w / 2.0, y + below);
        for _ in 0..30 {
            rt.frame(0.1);
        }
    }

    #[test]
    fn pointing_at_a_mark_shows_the_number_and_the_text_of_its_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(&[(60, 2, true), (99, 1, false)]);
        for (part, says) in [(60, "Part 60: Hi there."), (99, "Part 99: Hello.")] {
            point_at(&mut rt, &format!("parts-scale-mark{part}"), 2.0);
            assert_eq!(rt.help_tooltip().map(|(says, _)| says), Some(says));
        }
        point_at(&mut rt, "parts-scale", 200.0);
        assert_eq!(rt.help_tooltip(), None);
    }

    #[test]
    fn the_text_of_a_long_part_at_a_mark_is_short_and_inside_the_window() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let long = "Hello, how are you today?\n\n".repeat(80);
        let mut rt = opened(json!(vec![json!({ "original": long }); 100]));
        select(&mut rt, &[1, 50, 100]);
        let [w, h] = [1040.0, 620.0];
        rt.set_viewport((w, h), 1.0);
        rt.settle_all();
        redraw(&mut rt);
        for part in [1, 50, 100] {
            point_at(&mut rt, &format!("parts-scale-mark{part}"), 2.0);
            let (says, [x, y, width, height]) = rt.help_tooltip().unwrap();
            assert!(says.starts_with(&format!("Part {part}: Hello, how are you today? Hello,")), "{says}");
            assert!(says.ends_with('…') && says.chars().count() < 160, "{says}");
            let scale = rect(&rt, "parts-scale").unwrap()[0];
            assert!(x >= 0.0 && x + width <= scale, "{part}: {x} {width}, {scale}");
            assert!(y >= 0.0 && y + height <= h && height < 100.0, "{part}: {y} {height}");
        }
    }

    #[test]
    fn a_screen_reader_finds_no_marks() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = with_takes(&[(60, 2, true)]);
        assert_eq!(drawn(&rt), [(60, NEW)]);
        assert_eq!(node(&rt, "parts-scale-mark60"), None);
        assert!(rt.elements().iter().all(|e| !e.path.contains("/parts-scale") || !e.focusable));
    }
}
