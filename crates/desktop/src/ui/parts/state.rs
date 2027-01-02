//! The label in the row of a part that has new takes.

use super::takes::{self, Takes};
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::theme::Palette;
use rune::El;

#[derive(Clone, Copy)]
pub(super) enum State {
    /// A take of it was not played yet.
    New,
    Changed,
}

pub(super) fn of(s: &AppState, part: usize) -> Option<State> {
    let is = |of: fn(&Takes) -> bool| s.parts.takes.get(&part).is_some_and(of);
    let new = is(Takes::has_new).then_some(State::New);
    new.or_else(|| is(Takes::is_changed).then_some(State::Changed))
}

impl State {
    pub(super) fn says(self) -> String {
        match self {
            State::New => t("parts.row_new"),
            State::Changed => t("parts.row_changed"),
        }
    }

    pub(super) fn label(self, p: Palette, part: usize) -> El {
        takes::label(p, self.says(), format!("part-state{part}"), matches!(self, State::New))
    }
}

#[cfg(test)]
mod tests {
    use crate::i18n::{Lang, set_for_thread};
    use crate::state::AppState;
    use crate::ui::parts::tests::{answer, click, last_id, node, ready, redraw, rest, text_of, with_segments};
    use crate::ui::parts::turn::tests::{first_made_with, first_skipped};
    use crate::ui::queue::store::Folder;
    use crate::ui::theme::Palette;
    use crate::ui::{CPU_HEAVY, queue};
    use rune::Color;
    use rune::runtime::{Runtime, TextFit};
    use serde_json::json;

    /// Three parts. The second has new takes, of which these were played, and this is the chosen one.
    fn second_with(played: &[bool], chosen: u32) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let texts = ["One.", "Two. ".repeat(80).trim(), "Three."].map(|text| json!({ "original": text, "end": 75.0 }));
        let mut opened = with_segments(json!(texts)).unwrap();
        opened["record"]["segments"][1]["unsaid"] = json!(true);
        let takes = (2..).zip(played).map(|(take, played)| {
            json!({ "take": take, "text": "Dos. ".repeat(80).trim(), "played": played, "unsaid": true, "duration_s": 75.0 })
        });
        opened["state"] = json!([{ "part": 2, "takes": takes.collect::<Vec<_>>(), "chosen": chosen }]);
        answer(&mut rt, 1, Ok(opened));
        rt
    }

    /// What the rows say of their parts.
    fn states(rt: &Runtime<AppState>) -> [Option<String>; 3] {
        [1, 2, 3].map(|part| text_of(rt, &format!("part-state{part}")))
    }

    fn second_says(rt: &Runtime<AppState>) -> Option<String> {
        let [None, second, None] = states(rt) else { panic!("{:?}", states(rt)) };
        second
    }

    #[test]
    fn a_row_says_whether_its_part_has_a_take_that_was_not_played_or_else_is_changed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let cases: [(&[bool], u32, Option<&str>); 6] = [
            (&[], 1, None),
            (&[true], 1, None),
            (&[true], 2, Some("changed")),
            (&[false], 2, Some("new take")),
            (&[false], 1, Some("new take")),
            (&[false, true], 3, Some("new take")),
        ];
        for (played, chosen, says) in cases {
            let mut rt = second_with(played, chosen);
            assert_eq!(second_says(&rt).as_deref(), says, "{played:?}, take {chosen} is chosen");
            click(&mut rt, "part-open2");
            assert_eq!(second_says(&rt).as_deref(), says, "{played:?}, take {chosen} is chosen, open");
        }
    }

    #[test]
    fn the_label_is_filled_for_a_new_take_and_has_only_a_border_for_a_changed_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let look = |played: bool| {
            let rt = second_with(&[played], 2);
            let all = rt.elements();
            let word = all.iter().find(|e| e.key.as_deref() == Some("part-state2")).expect("a label");
            let (around, _) = word.path.rsplit_once('/').unwrap();
            let label = all.iter().find(|e| e.path == around).unwrap();
            (label.fill, label.border_color.map(|border| border.alpha(1.0)))
        };
        let yellow = Palette::new().warn;
        assert_eq!([false, true].map(look), [(yellow, None), (Color::TRANSPARENT, Some(yellow))]);
    }

    #[test]
    fn a_row_follows_the_choice_of_a_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_with(&[true], 2);
        click(&mut rt, "part-open2");
        for (take, says) in [(1, None), (2, Some("changed"))] {
            click(&mut rt, &format!("part-take-choose2-{take}"));
            assert_eq!(second_says(&rt).as_deref(), says, "take {take}");
        }
    }

    #[test]
    fn a_screen_reader_finds_the_label_in_the_name_of_the_button_that_opens_the_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (played, state) in [(&[] as &[bool], ""), (&[true], "changed, "), (&[false], "new take, ")] {
            let rt = second_with(played, 2);
            let name = node(&rt, "part-open2").unwrap()["name"].as_str().unwrap().to_owned();
            let text = if played.is_empty() { "Two." } else { "Dos." };
            assert!(name.starts_with(&format!("Part 2: {state}{text}")), "{name}");
            assert_eq!(node(&rt, "part-state2"), None, "it says it twice");
        }
    }

    #[test]
    fn what_a_task_says_of_a_part_comes_before_its_label() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let said = |rt: &mut Runtime<AppState>| {
            redraw(rt);
            ["part-said2", "part-state2"].map(|key| text_of(rt, key))
        };
        let made: fn(&mut AppState) = |s| first_made_with(s, &json!({ "take": 3 }));
        let why = "There is nothing to say in this text.";
        for (end, after) in [(made, [None, Some("new take".into())]), (first_skipped, [Some(why.into()), None])] {
            let mut rt = second_with(&[true], 2);
            for key in ["part-select1", "part-select2", "parts-again"] {
                click(&mut rt, key);
            }
            rest(&mut rt, 0.0);
            queue::save_to(&mut rt.state, &Folder::new("state-task"));
            let id = last_id(&rt);
            answer(&mut rt, id, Ok(json!({ "job": "job-1" })));
            assert_eq!(said(&mut rt), [Some("waiting".into()), None]);
            first_made_with(&mut rt.state, &json!({}));
            assert_eq!(said(&mut rt), [Some("making…".into()), None]);
            end(&mut rt.state);
            assert_eq!(said(&mut rt), after);
        }
    }

    #[test]
    fn a_label_is_whole_and_moves_neither_play_nor_the_length_in_the_narrowest_window_in_every_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut all = [(&[] as &[bool], 1), (&[true], 2), (&[false], 2)].map(|(played, chosen)| {
            let mut rt = second_with(played, chosen);
            rt.set_viewport((1040.0, 620.0), 1.0);
            rt
        });
        for open in [false, true] {
            for lang in Lang::ALL {
                set_for_thread(lang);
                let places = all.each_mut().map(|rt| {
                    if open && rt.state.parts.part.is_none() {
                        click(rt, "part-open2");
                    }
                    redraw(rt);
                    rt.settle_all();
                    redraw(rt);
                    let what = format!("{}, {:?}, open: {open}", lang.code(), text_of(rt, "part-state2"));
                    let whole = |f: &TextFit| f.ink[0] <= f.inner[2] - f.inner[0] + 0.5 && !f.elided;
                    let fits = rt.text_fits().into_iter().filter(|f| f.path.contains("/part2/"));
                    let cut: Vec<_> = fits.filter(|f| !whole(f)).map(|f| f.path).collect();
                    assert!(
                        cut.iter().all(|path| path.ends_with("/part-name") || path.contains("-text")),
                        "{what}: {cut:?}"
                    );
                    let place = |key: &str| rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key));
                    let [x, _, w, _] = place("part-unsaid2").expect("the warning sign").rect;
                    let length = place("part-length2").expect("the length").rect;
                    let end = place("part-state2").map_or(x + w, |label| {
                        assert!(x + w < label.rect[0], "{what}: the sign is not before the label");
                        label.rect[0] + label.rect[2]
                    });
                    assert!(end < length[0], "{what}: {end} {length:?}");
                    let row = place("part2").unwrap().rect;
                    [place("part-play2").unwrap().rect, length].map(|[x, y, w, h]| [x - row[0], y - row[1], w, h])
                });
                assert!(places.iter().all(|place| *place == places[0]), "{}, open: {open}: {places:?}", lang.code());
            }
        }
    }
}
