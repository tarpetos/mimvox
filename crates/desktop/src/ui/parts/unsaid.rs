//! The mark of a part that may lack words in its chosen take.

use crate::i18n::t;
use crate::state::AppState;
use crate::ui::components::{icon_el, icons};
use crate::ui::theme::Palette;
use rune::{El, el};

pub(super) fn mark(s: &AppState, p: Palette, part: usize) -> Option<El> {
    let mark = || {
        let says = t("parts.unsaid");
        el().key(format!("part-unsaid{part}"))
            .role("img")
            .label(says.as_str())
            .help(says)
            .size(20.0, 20.0)
            .center()
            .child(icon_el(&icons::ALERT, 14.0, p.warn))
    };
    s.parts.may_lack_words(part).then(mark)
}

#[cfg(test)]
mod tests {
    use crate::i18n::{Lang, set_for_thread, t};
    use crate::state::AppState;
    use crate::ui::parts::tests::{answer, click, last_id, node, opened, ready, redraw, rest, toasts, with_segments};
    use crate::ui::parts::turn::tests::first_made_with;
    use crate::ui::queue::store::Folder;
    use crate::ui::{CPU_HEAVY, queue};
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    const SAYS: &str = "Some words may be missing. Listen to this part, and make it again if they are.";

    /// Three parts, the second with this in the record.
    fn recorded(unsaid: Value) -> Runtime<AppState> {
        opened(json!([{ "original": "One." }, { "original": "Two.", "unsaid": unsaid }, { "original": "Three." }]))
    }

    /// Which of the three parts have the mark. Each says the same to a screen reader and under the pointer.
    fn marked(rt: &Runtime<AppState>) -> Vec<usize> {
        let all = rt.elements();
        let has_mark = |part: &usize| {
            let key = format!("part-unsaid{part}");
            let drawn = all.iter().find(|e| e.key.as_deref() == Some(key.as_str()));
            let heard = node(rt, &key);
            assert_eq!(drawn.is_some(), heard.is_some(), "part {part}");
            drawn.zip(heard).is_some_and(|(drawn, heard)| {
                assert!(drawn.path.contains(&format!("/part{part}/")), "{}", drawn.path);
                assert_eq!((heard["name"].as_str(), drawn.help.as_deref()), (Some(SAYS), Some(SAYS)));
                true
            })
        };
        (1..=3).filter(has_mark).collect()
    }

    #[test]
    fn the_row_of_a_part_that_may_lack_words_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = recorded(json!(true));
        assert_eq!(marked(&rt), [2], "closed");
        for open in [2, 1] {
            click(&mut rt, &format!("part-open{open}"));
            assert_eq!(marked(&rt), [2], "part {open} is open");
        }
    }

    /// The same with two new takes of the second part, which is open. The last one is the chosen one.
    fn with_takes(original: bool, new: [bool; 2]) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let texts = ["One.", "Two.", "Three."].map(|text| json!({ "original": text, "unsaid": original }));
        let mut opened = with_segments(json!(texts)).unwrap();
        let take = |(number, unsaid)| json!({ "take": number, "text": "Two.", "played": true, "unsaid": unsaid });
        let takes: Vec<_> = (2..).zip(new).map(take).collect();
        opened["state"] = json!([{ "part": 2, "takes": takes, "chosen": 3 }]);
        answer(&mut rt, 1, Ok(opened));
        click(&mut rt, "part-open2");
        rt
    }

    #[test]
    fn only_the_chosen_take_of_a_part_counts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for lacking in 1..=3 {
            let mut rt = with_takes(lacking == 1, [lacking == 2, lacking == 3]);
            for chosen in [3, 2, 1] {
                click(&mut rt, &format!("part-take-choose2-{chosen}"));
                let says = marked(&rt).contains(&2);
                assert_eq!(says, chosen == lacking, "take {lacking} lacks words, take {chosen} is chosen");
            }
        }
    }

    #[test]
    fn the_take_that_is_chosen_after_a_deletion_decides() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes(false, [true, false]);
        for (deleted, says) in [(3, true), (2, false)] {
            assert_ne!(marked(&rt) == [2], says, "before");
            click(&mut rt, &format!("part-take-delete2-{deleted}"));
            click(&mut rt, &format!("part-take-yes2-{deleted}"));
            assert_eq!(marked(&rt) == [2], says, "take {deleted} is deleted");
        }
    }

    /// In the window, as `[left, top, right, bottom]`.
    fn place(rt: &Runtime<AppState>, key: &str) -> [f32; 4] {
        let [x, y, w, h] = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap().rect;
        [x, y, x + w, y + h]
    }

    #[test]
    fn the_mark_is_whole_and_moves_nothing_in_the_narrowest_window_in_every_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let window = [0.0, 0.0, 1040.0, 620.0];
        let is_in = |[a, b, c, d]: [f32; 4], [x, y, z, w]: [f32; 4]| a >= x && b >= y && c <= z && d <= w;
        let long = "How are you today? ".repeat(20);
        let mut both = [false, true].map(|unsaid| {
            let second = json!({ "original": long, "start": 1.0, "end": 75.0, "unsaid": unsaid });
            opened(json!([{ "original": "One." }, second, { "original": "Three." }]))
        });
        for what in ["closed", "open", "waits"] {
            for rt in &mut both {
                match what {
                    "open" => click(rt, "part-open2"),
                    "waits" => {
                        click(rt, "part-again2");
                        place(rt, "part-said2");
                    }
                    _ => rt.set_viewport((window[2], window[3]), 1.0),
                }
            }
            for lang in Lang::ALL {
                set_for_thread(lang);
                let what = format!("{}, {what}", lang.code());
                let [without, with] = both.each_mut().map(|rt| {
                    redraw(rt);
                    rt.settle_all();
                    redraw(rt);
                    let fits = rt.text_fits().into_iter().filter(|fit| fit.path.contains("/part2/"));
                    let texts = fits.filter(|fit| !fit.path.ends_with("/part-name")).map(|fit| (fit.text, fit.inner));
                    (texts.collect::<Vec<_>>(), ["part2", "part-play2", "part-select2"].map(|key| place(rt, key)))
                });
                assert!(with.0.iter().any(|(text, _)| text == "1:14"), "{what}: {with:?}");
                assert_eq!(without, with, "{what}");

                let rt = &mut both[1];
                let [mark, name, row] = ["part-unsaid2", "part-open2", "part2"].map(|key| place(rt, key));
                let length = with.0.iter().find(|(text, _)| text == "1:14").unwrap().1;
                assert!(is_in(mark, row) && name[2] <= mark[0] && mark[2] <= length[0], "{what}: {mark:?}");
                rt.pointer_move((mark[0] + mark[2]) / 2.0, (mark[1] + mark[3]) / 2.0);
                for _ in 0..30 {
                    rt.frame(0.1);
                }
                let (says, [x, y, w, h]) = rt.help_tooltip().unwrap();
                assert_eq!(says, t("parts.unsaid"), "{what}");
                assert!(is_in([x, y, x + w, y + h], window), "{what}: {x} {y} {w} {h}");
                rt.pointer_move(1.0, 1.0);
            }
        }
    }

    /// The second part was made again, and the engine told this of the new take.
    fn made_again(recorded_as: bool, told: &Value, folder: &str) -> Runtime<AppState> {
        let mut rt = recorded(json!(recorded_as));
        click(&mut rt, "part-open2");
        click(&mut rt, "part-again2");
        rest(&mut rt, 0.0);
        assert!(queue::pump(&mut rt.state) || rt.state.queue.running().is_some());
        queue::save_to(&mut rt.state, &Folder::new(folder));
        let id = last_id(&rt);
        answer(&mut rt, id, Ok(json!({ "job": "job-1" })));
        first_made_with(&mut rt.state, told);
        redraw(&mut rt);
        rt
    }

    #[test]
    fn a_new_take_decides_as_soon_as_it_is_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (before, told, says) in [(true, json!({}), false), (false, json!({ "unsaid": true }), true)] {
            let rt = made_again(before, &told, if says { "unsaid-new" } else { "unsaid-whole" });
            assert_eq!(marked(&rt) == [2], says, "{told}");
        }
    }

    #[test]
    fn a_new_take_that_may_lack_words_is_told_only_in_its_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = made_again(false, &json!({ "unsaid": true }), "unsaid-quiet");
        let said: Vec<_> = rt.state.queue.items.iter().filter_map(|item| item.error.as_deref()).collect();
        assert_eq!((toasts(&rt), said, marked(&rt)), (vec![], vec![], vec![2]));
    }

    #[test]
    fn what_is_not_true_counts_as_whole_speech() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for odd in [json!(null), json!(false), json!(1), json!("true"), json!(["One."]), json!({ "a": 1 })] {
            let rt = recorded(odd.clone());
            assert!(rt.state.parts.is_open(), "the record: {odd}");
            assert_eq!(marked(&rt), [0; 0], "the record: {odd}");
            let mut rt = ready();
            click(&mut rt, "parts1");
            let mut opened = with_segments(json!([{ "original": "One." }])).unwrap();
            let take = json!({ "take": 2, "text": "One.", "unsaid": odd });
            opened["state"] = json!([{ "part": 1, "takes": [take], "chosen": 2 }]);
            answer(&mut rt, 1, Ok(opened));
            assert!(rt.state.parts.is_open(), "a take: {odd}");
            assert_eq!(marked(&rt), [0; 0], "a take: {odd}");
            assert_eq!(marked(&made_again(false, &json!({ "unsaid": odd }), "unsaid-odd")), [0; 0], "the event: {odd}");
        }
    }
}
