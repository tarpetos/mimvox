//! What the view says when no new takes can be made, or when they can sound different.

use crate::i18n::t;
use crate::state::AppState;
use crate::ui::components::Button;
use crate::ui::theme::{Palette, ty};
use rune::{El, text};

/// The engine's sentence on why no new takes of the open parts can be made.
pub(super) fn why_not(s: &AppState) -> Option<&str> {
    Some(&s.parts.open.as_ref()?.cannot_make.as_ref()?.message)
}

/// Make again: `off` does not need a reason.
pub(super) fn make_again(s: &AppState, button: Button, off: bool) -> Button {
    match why_not(s) {
        Some(why) => button.disabled(true).help(why),
        None => button.disabled(off),
    }
}

pub(super) fn line(s: &AppState, p: Palette) -> Option<El> {
    let changed = || s.parts.open.as_ref().is_some_and(|open| open.voice_changed).then(|| t("parts.voice_changed"));
    let said = why_not(s).map(str::to_owned).or_else(changed)?;
    Some(text(said).key("parts-notice").role("status").font(ty::CAPTION).color(p.warn).wrap())
}

#[cfg(test)]
mod tests {
    use crate::engine::protocol::EngineError;
    use crate::i18n::{Lang, set_for_thread};
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::tests::{
        answer, answer_in_words, click, node, ready, redraw, rest, text_of, with_parts, with_takes_of_the_second, write,
    };
    use crate::ui::parts::turn::tests::{asked, selected};
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    const DIFFERENT: &str = "The voice was changed after this result was made, so new takes can sound different.";
    const GONE: &str = "“Anna” was deleted, so no new takes can be made.";

    /// Three parts, with this in the answer that opened them.
    fn opened_with(more: &Value) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let mut opened = with_parts(3).unwrap();
        opened.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
        answer(&mut rt, 1, Ok(opened));
        rt
    }

    fn cannot_make() -> Value {
        json!({ "code": "not_found", "message": GONE })
    }

    #[test]
    fn the_view_says_what_the_engine_answers_of_the_voice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (more, says) in [
            (json!({}), None),
            (json!({ "voice_changed": false }), None),
            (json!({ "voice_changed": true }), Some(DIFFERENT)),
            (json!({ "voice_changed": false, "cannot_make": cannot_make() }), Some(GONE)),
            (json!({ "voice_changed": true, "cannot_make": cannot_make() }), Some(GONE)),
        ] {
            let rt = opened_with(&more);
            assert_eq!(text_of(&rt, "parts-notice").as_deref(), says, "{more}");
        }
    }

    /// The longest name that a voice can have, in a sentence as long as those of the engine.
    fn long() -> String {
        let name = "Wolfeschlegelsteinhausenbergerdorff ".repeat(3);
        format!("Die Stimme „{}“ ist nicht mehr da, daher können keine neuen Takes erstellt werden.", name.trim())
    }

    #[test]
    fn what_the_view_says_is_whole_between_its_heading_and_the_list_in_the_narrowest_window() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let long = json!({ "code": "not_found", "message": long() });
        for more in [json!({ "voice_changed": true }), json!({ "cannot_make": long })] {
            let mut rt = opened_with(&more);
            rt.set_viewport((1040.0, 620.0), 1.0);
            for lang in Lang::ALL {
                set_for_thread(lang);
                redraw(&mut rt);
                rt.settle_all();
                let place = |key: &str| {
                    let all = rt.elements();
                    let [x, y, w, h] = all.iter().find(|e| e.key.as_deref() == Some(key)).expect(key).rect;
                    [x, y, x + w, y + h]
                };
                let [view, back, line, list] = ["parts-view", "parts-back", "parts-notice", "parts-list"].map(place);
                let at = format!("{}: {line:?} below {back:?} and above {list:?} in {view:?}", lang.code());
                assert!(line[1] >= back[3] && line[3] <= list[1], "{at}");
                assert!(line[0] >= view[0] && line[2] <= view[2], "{at}");
                let fits: Vec<_> = rt.text_fits().into_iter().filter(|f| f.path.ends_with("/parts-notice")).collect();
                let [fit] = fits.as_slice() else { panic!("{} texts", fits.len()) };
                assert!(!fit.elided && fit.ink[0] <= fit.inner[2] - fit.inner[0] + 0.5, "{at}");
                assert!(fit.ink[1] <= fit.inner[3] - fit.inner[1] + 0.5, "{at}");
            }
        }
    }

    /// Whether these buttons are off, and what a screen reader adds to each.
    fn both_buttons(rt: &Runtime<AppState>) -> [(bool, Option<String>); 2] {
        ["parts-again", "part-again2"].map(|key| {
            let button = node(rt, key).expect(key);
            let off = button["states"].as_array().is_some_and(|states| states.contains(&json!("disabled")));
            (off, button["description"].as_str().map(str::to_owned))
        })
    }

    #[test]
    fn make_again_is_off_with_the_whole_reason_only_when_no_new_takes_can_be_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (more, state) in [
            (json!({}), (false, None)),
            (json!({ "voice_changed": true }), (false, None)),
            (json!({ "cannot_make": cannot_make() }), (true, Some(GONE.to_owned()))),
        ] {
            let mut rt = opened_with(&more);
            click(&mut rt, "part-select1");
            click(&mut rt, "part-open2");
            assert_eq!(both_buttons(&rt), [state.clone(), state], "{more}");
            for button in ["parts-again", "part-again2"] {
                click(&mut rt, button);
            }
            let sent = if more["cannot_make"].is_null() { 1 } else { 0 };
            assert_eq!(rt.state.queue.items.len(), sent, "{more}");
        }
    }

    #[test]
    fn a_screen_reader_has_the_words_that_the_view_shows() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for more in [json!({ "voice_changed": true }), json!({ "cannot_make": cannot_make() })] {
            let rt = opened_with(&more);
            let heard = node(&rt, "parts-notice").expect("the line");
            assert_eq!(heard["name"].as_str(), text_of(&rt, "parts-notice").as_deref());
        }
    }

    #[test]
    fn everything_else_goes_on_when_no_new_takes_can_be_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let work = |why: Option<EngineError>| {
            let mut rt = with_takes_of_the_second(Some(2));
            rt.state.parts.open.as_mut().unwrap().cannot_make = why;
            redraw(&mut rt);
            let stored = |rt: &mut Runtime<AppState>| {
                rest(rt, 2.0);
                let last = asked(&rt.state).len() as u64;
                answer(rt, last, Ok(json!({})));
            };
            click(&mut rt, "part-select1");
            click(&mut rt, "part-open2");
            click(&mut rt, "part-take-choose2-3");
            stored(&mut rt);
            click(&mut rt, "part-take-delete2-2");
            click(&mut rt, "part-take-yes2-2");
            stored(&mut rt);
            write(&mut rt, "Tres.");
            stored(&mut rt);
            click(&mut rt, "part-play3");
            let counts = ["parts-next-changed", "parts-next-new"].map(|key| text_of(&rt, key));
            let sent = asked(&rt.state).into_iter().map(|(method, params)| (method.to_owned(), params.clone()));
            (sent.collect::<Vec<_>>(), selected(&rt.state), counts)
        };
        let (sent, selection, counts) = work(Some(EngineError::new("not_found", GONE)));
        let methods: Vec<_> = sent.iter().map(|(method, _)| method.as_str()).collect();
        assert_eq!(
            (methods, &selection),
            (vec!["parts.open", "parts.note", "parts.delete_take", "parts.note", "parts.play"], &vec![1, 2])
        );
        assert_eq!((sent, selection, counts), work(None));
    }

    /// Normox is still to read what was typed when the reason comes.
    #[test]
    fn a_press_that_waits_makes_nothing_once_no_new_takes_can_be_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (why, made) in [(None, 1), (Some(EngineError::new("not_found", GONE)), 0)] {
            let mut rt = opened_with(&json!({}));
            rt.state.shell.normox_languages = vec!["en".into()];
            click(&mut rt, "part-open2");
            click(&mut rt, "normox-live-1");
            write(&mut rt, "5 km.");
            rest(&mut rt, 0.0);
            click(&mut rt, "part-again2");
            assert_eq!(rt.state.queue.items.len(), 0, "it is not read yet");
            rt.state.parts.open.as_mut().unwrap().cannot_make = why;
            rest(&mut rt, 1.0);
            answer_in_words(&mut rt);
            assert_eq!(
                (rt.state.queue.items.len(), selected(&rt.state)),
                (made, if made == 0 { vec![2] } else { vec![] })
            );
        }
    }
}
