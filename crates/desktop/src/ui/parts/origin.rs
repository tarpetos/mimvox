//! Make again with a voice of unknown origin: Commercial mode has to know first whether a model made it.

use super::{again, lock, selection};
use crate::state::AppState;
use crate::ui::license::{self, Pick};
use std::collections::BTreeSet;

/// A press on Make again.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Press {
    /// As in [`super::PartsState`].
    opening: u64,
    /// At the bottom, for the selected parts.
    selected: bool,
    parts: BTreeSet<usize>,
}

impl Press {
    pub(super) fn in_the_open_part(s: &AppState) -> Self {
        Press { opening: s.parts.opening, selected: false, parts: s.parts.part.into_iter().collect() }
    }

    pub(super) fn at_the_bottom(s: &AppState) -> Self {
        Press { opening: s.parts.opening, selected: true, parts: s.parts.selection.all() }
    }
}

/// True when the question is open, and the press waits for its answer.
pub(super) fn asks(s: &mut AppState, press: &Press) -> bool {
    let voice = s.parts.open.as_ref().and_then(|open| open.record.voice_id.clone());
    voice.is_some_and(|voice| license::asks_origin(s, &voice, Pick::Again(press.clone())))
}

/// The voice may be used. The engine and what was asked for before the press can have changed the parts meanwhile.
/// Returns what takes the focus when the pressed button grays out.
pub(in crate::ui) fn goes_on(s: &mut AppState, press: Press) -> Option<String> {
    if press.opening != s.parts.opening {
        return None;
    }
    let is_shown =
        |part: &usize| if press.selected { s.parts.selection.has(*part) } else { s.parts.part == Some(*part) };
    let parts: Vec<usize> = press.parts.into_iter().filter(is_shown).collect();
    // Select all grays out with the button at the bottom when nothing is left to select.
    let at_the_bottom = if selection::all_are_selected(s) { "parts-back" } else { "parts-all" };
    again::ask_for(s, parts.iter().copied());
    if press.selected {
        return Some(at_the_bottom.into());
    }
    parts.into_iter().find(|part| lock::of(s, *part).is_some()).map(|part| format!("part-open{part}"))
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::{self, EngineError, Event};
    use crate::i18n::t;
    use crate::state::AppState;
    use crate::ui::parts;
    use crate::ui::parts::tests::{
        answer, answer_in_words, click, focused, ready, redraw, rest, tab_to, text_of, type_key, with_parts,
        with_parts_of, write,
    };
    use crate::ui::parts::turn::tests::{asked, selected};
    use crate::ui::queue::store::Folder;
    use crate::ui::queue::{self, Kind, Status};
    use crate::ui::shell::{self, VoiceInfo};
    use crate::ui::{CPU_HEAVY, license};
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    const ASKED: &str = "license-origin-name";
    const MAY_BE_USED: &str = "license-origin-no";
    const A_MODEL_MADE_IT: &str = "license-origin-yes";
    /// Both buttons, each of which makes part 2 here.
    const BUTTONS: [&str; 2] = ["part-again2", "parts-again"];

    fn voice(id: &str, name: &str, origin_unknown: bool) -> VoiceInfo {
        VoiceInfo { id: id.into(), name: name.into(), origin_unknown, ..VoiceInfo::default() }
    }

    /// In Commercial mode the text of part 2 of three was changed. Nobody has told where the voice of the result comes
    /// from, and another voice is chosen at the top.
    fn changed() -> Runtime<AppState> {
        let mut rt = ready();
        license::demo(&mut rt.state, true, true);
        rt.state.shell.voices = vec![voice("chosen", "Boris", false), voice("old", "Anna", true)];
        rt.state.shell.active_voice = Some("chosen".into());
        click(&mut rt, "parts1");
        let mut opened = with_parts(3).unwrap();
        opened["record"]["voice_id"] = json!("old");
        answer(&mut rt, 1, Ok(opened));
        click(&mut rt, "part-open2");
        write(&mut rt, "Dos.");
        rest(&mut rt, 0.0);
        rt
    }

    /// What the tasks in the queue make.
    fn tasks(rt: &Runtime<AppState>) -> Vec<Vec<(u64, String)>> {
        let made = |part: &Value| (part["part"].as_u64().unwrap(), part["text"].as_str().unwrap().to_owned());
        let takes = rt.state.queue.items.iter().filter(|item| item.kind == Kind::Takes);
        takes.map(|item| item.params["parts"].as_array().unwrap().iter().map(made).collect()).collect()
    }

    #[test]
    fn make_again_asks_about_the_voice_of_the_result_before_anything_is_sent() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            let mut rt = changed();
            click(&mut rt, button);
            assert_eq!(text_of(&rt, ASKED).as_deref(), Some("Anna"), "{button}");
            assert_eq!((tasks(&rt), selected(&rt.state)), (vec![], vec![2]), "{button}");
        }
    }

    #[test]
    fn the_answer_that_the_voice_may_be_used_goes_on_with_the_press() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            let mut rt = changed();
            click(&mut rt, button);
            click(&mut rt, MAY_BE_USED);
            assert_eq!(text_of(&rt, ASKED), None, "{button}");
            assert_eq!((tasks(&rt), selected(&rt.state)), (vec![vec![(2, "Dos.".into())]], vec![]), "{button}");
        }
    }

    /// Without a press by the user: the question covers the window, but the engine and what was pressed before go on.
    #[test]
    fn what_the_user_does_not_see_anymore_as_the_answer_comes_is_not_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&mut Runtime<AppState>);
        let changes: [(&str, [bool; 2], Change); 7] = [
            ("another result is open", [false, false], |rt| show_again(rt, "/o/b.wav", "b2")),
            ("the same result opened again", [false, false], |rt| show_again(rt, "/o/a.wav", "a1")),
            ("the parts are closed", [false, false], |rt| parts::close(&mut rt.state)),
            ("the result was deleted", [false, false], |rt| {
                let data = json!({ "paths": ["/o/a.wav"] });
                let deleted = Event { event: "outputs.deleted".into(), job: None, data };
                shell::engine_says(&mut rt.state, &EngineMsg::Event(deleted));
            }),
            ("no new takes can be made", [false, false], |rt| {
                let open = rt.state.parts.open.as_mut().unwrap();
                open.cannot_make = Some(EngineError::new("not_found", "Why."));
            }),
            ("the row is closed", [false, true], |rt| parts::press(&mut rt.state, 2)),
            ("the part is not selected", [true, false], |rt| rt.state.parts.selection.set_by_user(2, false)),
        ];
        for (what, sends, change) in changes {
            for (button, sends) in BUTTONS.into_iter().zip(sends) {
                let mut rt = changed();
                click(&mut rt, button);
                change(&mut rt);
                redraw(&mut rt);
                click(&mut rt, MAY_BE_USED);
                assert_eq!(!tasks(&rt).is_empty(), sends, "{button}, {what}");
            }
        }
    }

    /// A result that was asked for before the press opens.
    fn show_again(rt: &mut Runtime<AppState>, path: &str, sha256: &str) {
        let mut opened = with_parts_of(path, sha256).unwrap();
        opened["record"]["voice_id"] = json!("old");
        opened["state"] = json!([{ "part": 2, "edit": { "text": "Deux." } }]);
        parts::show(&mut rt.state, Some(protocol::parse_result(opened).unwrap()));
        rt.state.parts.select_changed(&[].into());
        assert_eq!(selected(&rt.state), [2]);
    }

    #[test]
    fn closing_the_question_leaves_everything_as_it_was() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Close = fn(&mut Runtime<AppState>);
        let ways: [(&str, Close); 2] =
            [("Cancel", |rt| click(rt, "license-origin-cancel")), ("Escape", |rt| type_key(rt, Key::Escape))];
        for button in BUTTONS {
            for (way, close) in ways {
                let mut rt = changed();
                click(&mut rt, button);
                let asked = rt.state.shell.asked.clone();
                close(&mut rt);
                assert_eq!(text_of(&rt, ASKED), None, "{way}");
                assert_eq!((tasks(&rt), selected(&rt.state)), (vec![], vec![2]), "{button}, {way}");
                assert_eq!(rt.state.shell.asked, asked, "{button}, {way}");
                click(&mut rt, button);
                assert_eq!(text_of(&rt, ASKED).as_deref(), Some("Anna"), "{button} again after {way}");
            }
        }
    }

    #[test]
    fn the_answer_that_a_model_made_the_voice_makes_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            let mut rt = changed();
            click(&mut rt, button);
            click(&mut rt, A_MODEL_MADE_IT);
            assert_eq!((tasks(&rt), selected(&rt.state)), (vec![], vec![2]), "{button}");
            let (method, params) = rt.state.shell.asked.as_ref().unwrap().last().unwrap();
            assert_eq!((method.as_str(), params), ("voices.rename", &json!({ "id": "old", "designed_by": "unknown" })));
        }
    }

    #[test]
    fn personal_mode_asks_nothing_about_the_voice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            let mut rt = changed();
            license::demo(&mut rt.state, true, false);
            click(&mut rt, button);
            assert_eq!((text_of(&rt, ASKED), tasks(&rt).len()), (None, 1), "{button}");
        }
    }

    /// While I type is on in [`changed`], and the user types a number in part 2.
    fn typed_a_number() -> Runtime<AppState> {
        let mut rt = changed();
        rt.state.shell.normox_languages = vec!["en".into()];
        click(&mut rt, "normox-live-1");
        write(&mut rt, "5 km.");
        rest(&mut rt, 0.0);
        rt
    }

    #[test]
    fn the_text_that_was_just_typed_is_read_before_it_is_sent_whenever_the_user_answers() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            for read_first in [false, true] {
                let mut rt = typed_a_number();
                click(&mut rt, button);
                if read_first {
                    rest(&mut rt, 1.0);
                    answer_in_words(&mut rt);
                }
                click(&mut rt, MAY_BE_USED);
                if !read_first {
                    assert_eq!(tasks(&rt), Vec::<Vec<_>>::new(), "{button}: it is not read yet");
                    answer_in_words(&mut rt);
                }
                let read = vec![vec![(2, "five kilometers.".into())]];
                assert_eq!(tasks(&rt), read, "{button}, read before the answer: {read_first}");
            }
        }
    }

    /// The ids of the requests with this method that the engine was sent.
    fn requests(rt: &Runtime<AppState>, method: &str) -> Vec<u64> {
        let all = asked(&rt.state).into_iter().zip(1..);
        all.filter(|((name, _), _)| *name == method).map(|(_, id)| id).collect()
    }

    /// The engine refuses a voice of which it has not stored the answer yet.
    #[test]
    fn the_engine_is_asked_for_the_part_once_it_has_stored_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = changed();
        click(&mut rt, "part-again2");
        click(&mut rt, MAY_BE_USED);
        rest(&mut rt, 0.0);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        let folder = Folder::new("takes-voice-may-be-used");
        let turn = |rt: &mut Runtime<AppState>| {
            for _ in 0..3 {
                rest(rt, 0.0);
                queue::save_to(&mut rt.state, &folder);
            }
            requests(rt, "parts.make").len()
        };
        assert_eq!(turn(&mut rt), 0);
        let [stored] = requests(&rt, "voices.rename")[..] else { panic!("the answer goes to the engine once") };
        answer(&mut rt, stored, Ok(json!({})));
        assert_eq!(turn(&mut rt), 1);
    }

    #[test]
    fn a_refusal_of_something_else_leaves_the_press_to_the_open_question() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for voice in ["old", "chosen"] {
            let mut rt = changed();
            click(&mut rt, "part-again2");
            let mut refusal = EngineError::new("bad_request", "Why.").with_detail(voice);
            refusal.reason = Some(license::ORIGIN_UNKNOWN.into());
            answer(&mut rt, 99, Err(refusal));
            click(&mut rt, MAY_BE_USED);
            assert_eq!(tasks(&rt).len(), 1, "{voice}");
        }
    }

    /// The engine answers the last request for the voices: "chosen", and this one.
    fn lists(rt: &mut Runtime<AppState>, voice: Value) {
        let id = *requests(rt, "voices.list").last().expect("a request for the voices");
        answer(rt, id, Ok(json!({ "voices": [{ "id": "chosen", "name": "Boris" }, voice] })));
    }

    #[test]
    fn make_again_asks_about_a_voice_that_a_job_of_another_program_gave_a_sample_of_unknown_origin() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for job in ["voices.media.done", "voices.make_reference.done"] {
            let mut rt = changed();
            rt.state.shell.voices[1].origin_unknown = false;
            let done = Event { event: job.into(), job: Some("theirs".into()), data: json!({ "id": "old" }) };
            shell::engine_says(&mut rt.state, &EngineMsg::Event(done));
            lists(&mut rt, json!({ "id": "old", "name": "Anna", "origin_unknown": true }));
            click(&mut rt, "part-again2");
            assert_eq!((text_of(&rt, ASKED).as_deref(), tasks(&rt).len()), (Some("Anna"), 0), "{job}");
        }
    }

    /// The engine gives the id of a deleted voice to a new one.
    #[test]
    fn the_question_about_a_deleted_voice_does_not_come_back_for_a_new_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            let mut rt = changed();
            click(&mut rt, button);
            assert_eq!(text_of(&rt, ASKED).as_deref(), Some("Anna"), "{button}");
            for voice in [
                json!({ "id": "else", "name": "Clara" }),
                json!({ "id": "old", "name": "Anna!", "origin_unknown": true }),
            ] {
                let changed = Event { event: "voices.changed".into(), job: None, data: json!({}) };
                shell::engine_says(&mut rt.state, &EngineMsg::Event(changed));
                lists(&mut rt, voice);
                assert_eq!(text_of(&rt, ASKED), None, "{button}");
            }
        }
    }

    /// The user presses this with Space, and then this in the question.
    fn answer_by_keys(rt: &mut Runtime<AppState>, button: &str, by: &str) {
        tab_to(rt, button);
        type_key(rt, Key::Text(" ".into()));
        tab_to(rt, by);
        type_key(rt, Key::Text(" ".into()));
        rest(rt, 0.0);
    }

    #[test]
    fn the_focus_goes_back_to_the_button_when_nothing_was_sent() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for button in BUTTONS {
            for by in [A_MODEL_MADE_IT, "license-origin-cancel"] {
                let mut rt = changed();
                answer_by_keys(&mut rt, button, by);
                assert_eq!(focused(&rt), [button], "{by}");
            }
        }
    }

    #[test]
    fn the_focus_stays_in_the_parts_when_the_press_goes_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (button, goes_to) in BUTTONS.into_iter().zip(["part-open2", "parts-all"]) {
            let mut rt = changed();
            answer_by_keys(&mut rt, button, MAY_BE_USED);
            assert_eq!(focused(&rt), [goes_to]);
        }
    }

    /// Another program told the engine less of the voice than the app knew as the task went into the queue.
    #[test]
    fn a_task_that_the_engine_refuses_for_the_voice_selects_its_part_and_opens_the_question() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = changed();
        rt.state.shell.voices[1].origin_unknown = false;
        click(&mut rt, "part-again2");
        assert_eq!((text_of(&rt, ASKED), tasks(&rt).len(), selected(&rt.state)), (None, 1, vec![]));
        rest(&mut rt, 0.0);
        parts::answer_note(&mut rt.state, Ok(json!({})));
        for _ in 0..3 {
            rest(&mut rt, 0.0);
            queue::save_to(&mut rt.state, &Folder::new("takes-voice-unknown"));
        }
        let [make] = requests(&rt, "parts.make")[..] else { panic!("the task goes to the engine once") };
        let mut refusal = EngineError::new("bad_request", "Why.").with_detail("old");
        refusal.reason = Some(license::ORIGIN_UNKNOWN.into());
        answer(&mut rt, make, Err(refusal));
        assert_eq!((text_of(&rt, ASKED).as_deref(), selected(&rt.state)), (Some("Anna"), vec![2]));
        let task = |rt: &Runtime<AppState>| {
            let task = rt.state.queue.items.iter().find(|item| item.kind == Kind::Takes).unwrap();
            (task.status, task.error.clone())
        };
        assert_eq!(task(&rt), (Status::Failed, Some(t("license.origin_refused"))));
        click(&mut rt, MAY_BE_USED);
        assert_eq!(tasks(&rt).len(), 1, "the user presses again");
        click(&mut rt, "part-again2");
        assert_eq!(tasks(&rt).len(), 2);
    }
}
