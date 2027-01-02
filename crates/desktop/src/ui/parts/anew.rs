//! What the engine says anew of the open parts: whether new takes can be made of them, and whether they can sound
//! different.

use super::{Named, lost};
use crate::engine::EngineMsg;
use crate::engine::protocol::{self, EngineError, OpenedParts};
use crate::state::AppState;
use crate::ui::errors;
use crate::ui::shell::{self, EngineStatus};
use serde_json::Value;

/// How often something came that can change what the engine says.
#[derive(Clone, Copy, Default)]
pub(super) struct Count {
    any: u64,
    /// The language of the app, in which the engine writes why no new takes can be made.
    language: u64,
}

/// Of the open parts.
#[derive(Default)]
pub(super) struct Anew {
    /// As the engine was asked for what the view says now.
    count: Count,
    /// The request under way, with the count as it went out.
    req: Option<(u64, Count)>,
}

impl Anew {
    pub fn since(count: Count) -> Self {
        Anew { count, req: None }
    }

    pub fn has(&self, id: u64) -> bool {
        self.req.is_some_and(|(req, _)| req == id)
    }
}

fn voice_in(data: &Value) -> Option<&str> {
    data["voice_id"].as_str().or(data["id"].as_str())
}

/// The engine writes its sentences in the language of the app from here on.
pub(in crate::ui) fn language_is_set(s: &mut AppState) {
    s.parts.news.language += 1;
}

/// The engine could not make parts, which can be why it makes none from here on.
pub(super) fn task_failed(s: &mut AppState) {
    s.parts.news.any += 1;
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Ready(_) => s.parts.news.any += 1,
        EngineMsg::Exited { .. } => s.parts.anew.req = None,
        EngineMsg::Response { .. } => {}
        EngineMsg::Event(ev) => match ev.event.as_str() {
            "voices.changed" | "models" => s.parts.news.any += 1,
            "train.done" | "voices.make_reference.done" | "voices.media.done" => {
                if let Some(voice) = voice_in(&ev.data) {
                    sounds_different(s, voice);
                }
            }
            _ => {}
        },
    }
    ask(s);
}

fn sounds_different(s: &mut AppState, voice: &str) {
    let is_it = |open: &OpenedParts| open.record.voice_id.as_deref() == Some(voice);
    if s.parts.asked.is_some() || s.parts.open.as_ref().is_some_and(is_it) {
        s.parts.news.any += 1;
    }
}

/// Asks the engine when it can say something else by now, once at a time.
fn ask(s: &mut AppState) {
    let Some(open) = &s.parts.open else { return };
    let (now, then) = (s.parts.news, s.parts.anew.count);
    let outdated = now.any != then.any || now.language != then.language && open.cannot_make.is_some();
    let can_ask = matches!(s.shell.engine, EngineStatus::Ready { .. }) && !shell::language_changes(s);
    if !outdated || !can_ask || s.parts.anew.req.is_some() {
        return;
    }
    let of = Named::of_open(open);
    request(s, &of);
}

/// Asks what these parts are now. When they are open, the answer is for them, and the one to an earlier request is not.
pub(super) fn request(s: &mut AppState, of: &Named) -> Option<u64> {
    let (method, params) = protocol::parts_open(&of.path, Some(&of.sha256));
    let req = shell::request(s, method, params);
    if s.parts.is_of(of) {
        s.parts.anew.req = req.map(|req| (req, s.parts.news));
    }
    req
}

pub(super) fn answered(s: &mut AppState, result: &Result<Value, EngineError>) {
    if let Some((_, count)) = s.parts.anew.req.take() {
        s.parts.anew.count = count;
    }
    let Some(of) = s.parts.named() else { return };
    match result.clone().and_then(protocol::parse_result::<OpenedParts>) {
        Ok(new) if s.parts.cut_off => super::show_opened(s, new, Vec::new(), s.parts.anew.count),
        Ok(new) => {
            s.parts.mode = s.shell.engine_mode;
            if let Some(open) = &mut s.parts.open {
                (open.voice_changed, open.cannot_make) = (new.voice_changed, new.cannot_make);
            }
        }
        Err(e) if lost::is_lost(&e) => lost::ends(s, &of, &e, true),
        Err(e) => {
            let is_told = lost::unrecorded(s, &of, &e);
            if !is_told && (s.parts.cut_off || s.parts.mode != s.shell.engine_mode) {
                lost::shut(s, &errors::say(&e));
            }
        }
    }
}

#[cfg(test)]
pub(super) fn asked(s: &mut AppState) {
    s.parts.anew.req = Some((7, s.parts.news));
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::{EngineError, Event, Hello};
    use crate::i18n::t;
    use crate::state::AppState;
    use crate::ui::parts::playing::tests::play;
    use crate::ui::parts::tests::{
        answer, click, node, open_parts, opened, ready, ready_with_two, redraw, refusal, rest, shown, text_of,
        three_parts, toasts, wheel_down, with_parts, with_parts_of, with_segments, with_state,
        with_takes_of_the_second, write,
    };
    use crate::ui::parts::turn::tests::asked;
    use crate::ui::shell::EngineStatus;
    use crate::ui::speak::Take;
    use crate::ui::trash::Kind;
    use crate::ui::{CPU_HEAVY, history, license, playbar, shell};
    use mimvox_license::Mode;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};
    use std::collections::BTreeSet;

    const DELETED: &str = "The result was deleted, so its parts are gone too.";
    const TAKES: &str = "Save or delete its new takes in Personal mode first.";
    /// With the number of the license of [`license::demo`].
    const COMMERCIAL: Mode = Mode::Commercial { number: 427_193 };

    /// Another engine starts, in this mode.
    fn changes_to(rt: &mut Runtime<AppState>, mode: Mode) {
        license::demo(&mut rt.state, true, mode == COMMERCIAL);
        shell::engine_follows_mode(&mut rt.state);
        if !matches!(rt.state.shell.engine, EngineStatus::Starting { .. }) {
            shell::restart_engine(&mut rt.state);
        }
        assert_eq!(rt.state.shell.engine_mode, Some(mode));
        redraw(rt);
        let commercial = mode == COMMERCIAL;
        let license = commercial.then(|| "MVX-0427193".to_owned());
        shell::engine_says(
            &mut rt.state,
            &EngineMsg::Ready(Box::new(Hello { commercial, license, ..Hello::default() })),
        );
        language_is_set(rt);
    }

    /// The engine writes its sentences in the language of the app from here on.
    fn language_is_set(rt: &mut Runtime<AppState>) {
        let id = last(rt, "engine.language");
        answer(rt, id, Ok(json!({})));
    }

    /// The id of the last request with this method.
    fn last(rt: &Runtime<AppState>, method: &str) -> u64 {
        asked(&rt.state).iter().rposition(|(asked, _)| *asked == method).expect(method) as u64 + 1
    }

    /// The ids of the requests for the parts of a result.
    fn openings(rt: &Runtime<AppState>) -> Vec<u64> {
        let asked = asked(&rt.state).into_iter().zip(1..);
        asked.filter(|((method, _), _)| *method == "parts.open").map(|(_, id)| id).collect()
    }

    /// The engine answers the last of [`openings`].
    fn answers(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        let id = *openings(rt).last().unwrap();
        answer(rt, id, result);
    }

    #[test]
    fn the_parts_close_with_the_reason_when_the_engine_of_the_other_mode_refuses_their_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        changes_to(&mut rt, COMMERCIAL);
        assert_eq!((openings(&rt).len(), shown(&rt)), (2, (3, false)));
        answers(&mut rt, refusal("bad_request", Some("personal_file")));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec!["The parts were closed. Why."]));
    }

    #[test]
    fn the_changes_of_a_result_go_when_the_engine_of_the_other_mode_finds_no_record_of_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        changes_to(&mut rt, COMMERCIAL);
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        answers(&mut rt, refusal("bad_request", Some("no_record")));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec!["The parts were closed. Why."]));
        assert_eq!(rt.state.parts.outbox.results().count(), 0);
    }

    #[test]
    fn a_sound_of_parts_leaves_the_player_with_the_mode_that_it_was_made_in() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (to, stays) in [(COMMERCIAL, false), (Mode::Personal, true)] {
            for paused in [false, true] {
                for open in [true, false] {
                    let mut rt = three_parts();
                    changes_to(&mut rt, Mode::Personal);
                    let _made = play(&mut rt, "part-play2", "of-the-other-mode.wav");
                    if paused {
                        playbar::toggle_pause(&mut rt.state);
                    }
                    if !open {
                        click(&mut rt, "parts-back");
                    }
                    changes_to(&mut rt, to);
                    assert_eq!(rt.state.playbar.now.is_some(), stays, "{to:?}, paused: {paused}, open: {open}");
                }
            }
        }
    }

    const GONE: &str = "“Anna” was deleted, so no new takes can be made.";

    /// The answer for three parts with the voice `v1`, with this in it.
    fn said(more: Value) -> Result<Value, EngineError> {
        let mut opened = with_state(json!([]))?;
        opened["record"]["voice_id"] = json!("v1");
        let Value::Object(more) = more else { panic!("{more}") };
        opened.as_object_mut().unwrap().extend(more);
        Ok(opened)
    }

    fn cannot_make(why: &str) -> Value {
        json!({ "voice_changed": true, "cannot_make": { "code": "not_found", "message": why } })
    }

    /// The parts of [`said`].
    fn open_with(more: Value) -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, said(more));
        rt
    }

    fn tells(rt: &mut Runtime<AppState>, event: &str, data: Value) {
        shell::engine_says(&mut rt.state, &EngineMsg::Event(Event { event: event.into(), job: None, data }));
        redraw(rt);
    }

    /// The line of the view over its list.
    fn notice(rt: &Runtime<AppState>) -> Option<String> {
        text_of(rt, "parts-notice")
    }

    #[test]
    fn the_engine_is_asked_anew_after_what_can_change_its_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Happens = fn(&mut Runtime<AppState>);
        // Whether it asks when nothing is in the way of new takes, and when something is.
        let all: [(&str, [bool; 2], Happens); 6] = [
            ("the engine started again", [true, true], |rt| changes_to(rt, Mode::Personal)),
            ("the voices changed", [true, true], |rt| tells(rt, "voices.changed", json!({}))),
            // Both can stay as they are while one model fails.
            ("the models", [true, true], |rt| tells(rt, "models", json!({ "tts": "ready", "rvc": "ready" }))),
            ("another language", [false, true], |rt| {
                shell::language_changed(&mut rt.state);
                language_is_set(rt);
            }),
            ("a training goes on", [false, false], |rt| tells(rt, "train.progress", json!({ "voice_id": "v1" }))),
            ("a list", [false, false], |rt| {
                let id = shell::request(&mut rt.state, "outputs.list", json!({})).unwrap();
                answer(rt, id, Ok(json!({})));
            }),
        ];
        for (what, asks, happens) in all {
            for (more, asks) in [json!({}), cannot_make(GONE)].into_iter().zip(asks) {
                let mut rt = open_with(more);
                happens(&mut rt);
                assert_eq!(openings(&rt).len(), if asks { 2 } else { 1 }, "{what}");
                let mut sent = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.open");
                assert_eq!(sent.next_back().unwrap().1, &json!({ "path": "/o/a.wav", "sha256": "a1" }), "{what}");
            }
        }
    }

    #[test]
    fn the_engine_is_asked_anew_once_the_voice_of_the_result_sounds_different() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (voice, openings_then) in [("v1", 2), ("v2", 1)] {
            for (event, named) in
                [("train.done", "voice_id"), ("voices.make_reference.done", "id"), ("voices.media.done", "id")]
            {
                let mut rt = open_with(json!({}));
                tells(&mut rt, event, json!({ named: voice }));
                assert_eq!(openings(&rt).len(), openings_then, "{event} of {voice}");
            }
        }
    }

    #[test]
    fn the_view_says_what_the_engine_answers_anew() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with(json!({}));
        for (more, says) in [
            (cannot_make(GONE), Some(GONE.to_owned())),
            (cannot_make("Its recording is gone."), Some("Its recording is gone.".to_owned())),
            (json!({ "voice_changed": true }), Some(t("parts.voice_changed"))),
            (json!({ "voice_changed": false }), None),
        ] {
            tells(&mut rt, "voices.changed", json!({}));
            answers(&mut rt, said(more));
            assert_eq!(notice(&rt), says);
        }
    }

    #[test]
    fn the_engine_is_asked_once_at_a_time_and_once_more_after_what_came_meanwhile() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with(cannot_make(GONE));
        for _ in 0..3 {
            tells(&mut rt, "voices.changed", json!({}));
        }
        assert_eq!(openings(&rt).len(), 2);
        for _ in 0..3 {
            answers(&mut rt, said(cannot_make(GONE)));
            rest(&mut rt, 1.0);
        }
        assert_eq!(openings(&rt).len(), 3);
    }

    /// The sentence is the engine's, so it has to be in the language of the app by then.
    #[test]
    fn the_engine_is_asked_anew_after_it_took_the_language_of_the_app() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with(cannot_make(GONE));
        shell::language_changed(&mut rt.state);
        tells(&mut rt, "voices.changed", json!({}));
        assert_eq!(openings(&rt).len(), 1);
        language_is_set(&mut rt);
        assert_eq!(openings(&rt).len(), 2);
    }

    #[test]
    fn a_sentence_that_was_asked_for_before_the_language_changed_is_asked_for_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (more, openings_then) in [(cannot_make(GONE), 3), (json!({}), 2)] {
            let mut rt = open_with(json!({}));
            tells(&mut rt, "voices.changed", json!({}));
            shell::language_changed(&mut rt.state);
            language_is_set(&mut rt);
            answers(&mut rt, said(more.clone()));
            assert_eq!(openings(&rt).len(), openings_then, "{more}");
        }
    }

    #[test]
    fn what_happens_while_a_result_opens_counts_for_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Happens = fn(&mut Runtime<AppState>);
        let all: [(&str, Happens); 3] = [
            ("the voices changed", |rt| tells(rt, "voices.changed", json!({}))),
            ("a training ended", |rt| tells(rt, "train.done", json!({ "voice_id": "v1" }))),
            ("another language", |rt| {
                shell::language_changed(&mut rt.state);
                language_is_set(rt);
            }),
        ];
        for (what, happens) in all {
            let mut rt = ready();
            click(&mut rt, "parts1");
            happens(&mut rt);
            assert_eq!(openings(&rt), [1], "{what}");
            answer(&mut rt, 1, said(cannot_make(GONE)));
            assert_eq!(openings(&rt).len(), 2, "{what}");
            answers(&mut rt, said(cannot_make(GONE)));
            assert_eq!(openings(&rt).len(), 2, "{what}");
        }
    }

    #[test]
    fn nothing_is_asked_anew_without_open_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with(cannot_make(GONE));
        click(&mut rt, "parts-back");
        tells(&mut rt, "voices.changed", json!({}));
        assert_eq!(openings(&rt), [1]);
    }

    #[test]
    fn the_next_engine_is_asked_what_the_last_one_did_not_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = open_with(json!({}));
        tells(&mut rt, "voices.changed", json!({}));
        let exited = EngineMsg::Exited { code: Some(1), stderr_tail: String::new() };
        shell::engine_says(&mut rt.state, &exited);
        redraw(&mut rt);
        assert_eq!(openings(&rt).len(), 2);
        changes_to(&mut rt, Mode::Personal);
        assert_eq!(openings(&rt).len(), 3);
        answers(&mut rt, said(cannot_make(GONE)));
        assert_eq!(notice(&rt).as_deref(), Some(GONE));
    }

    #[test]
    fn only_a_lost_result_closes_the_view_in_the_same_mode() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (code, reason, stays) in [
            ("internal", None, true),
            ("bad_request", Some("personal_file"), true),
            ("bad_request", Some("no_record"), false),
            ("bad_request", Some("result_gone"), false),
            ("bad_request", Some("result_changed"), false),
        ] {
            let mut rt = open_with(cannot_make(GONE));
            changes_to(&mut rt, Mode::Personal);
            answers(&mut rt, said(cannot_make(GONE)));
            tells(&mut rt, "voices.changed", json!({}));
            answers(&mut rt, refusal(code, reason));
            let is_there = (shown(&rt) == (3, false), notice(&rt).is_some(), toasts(&rt).is_empty());
            assert_eq!(is_there, (stays, stays, stays), "{code}, {reason:?}");
            assert_eq!(openings(&rt).len(), 3, "{code}, {reason:?}");
        }
    }

    #[test]
    fn the_app_says_that_the_result_was_deleted_when_the_engine_of_the_other_mode_does_not_find_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        changes_to(&mut rt, COMMERCIAL);
        answers(&mut rt, refusal("bad_request", Some("result_gone")));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![DELETED]));
        assert_eq!(rt.state.speak.takes.len(), 0);
    }

    /// Forty parts with the third one selected, and one down the list open: its text was typed in two steps, the caret
    /// stands in it and the list was moved since.
    fn in_the_middle_of_work() -> Runtime<AppState> {
        let mut rt = opened(json!(vec![json!({ "original": "Hello." }); 40]));
        click(&mut rt, "part-select3");
        click(&mut rt, "part-open8");
        for text in ["Good day.", "Good evening."] {
            write(&mut rt, text);
            rest(&mut rt, 2.0);
        }
        let edit = &mut rt.state.parts.text.edit;
        (edit.anchor, edit.focus) = (5, 9);
        wheel_down(&mut rt, 60.0);
        rt
    }

    /// The open part with its text and what is selected in it, the selection and how far the list is scrolled.
    fn work(rt: &Runtime<AppState>) -> (Vec<usize>, String, (usize, usize), BTreeSet<usize>, f32) {
        let parts = &rt.state.parts;
        let edit = &parts.text.edit;
        (open_parts(rt), edit.text.clone(), (edit.anchor, edit.focus), parts.selection.all(), parts.scrolled())
    }

    #[test]
    fn the_parts_stay_as_the_user_has_them_when_the_engine_of_the_other_mode_does_not_refuse() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = in_the_middle_of_work();
        let before = work(&rt);
        assert!(before.4 > 0.0, "the list was not moved");
        assert_eq!((&before.0, &before.3), (&vec![8], &BTreeSet::from([3, 8])));
        changes_to(&mut rt, COMMERCIAL);
        answers(&mut rt, with_segments(json!(vec![json!({ "original": "Hello." }); 40])));
        assert_eq!((work(&rt), toasts(&rt)), (before, vec![]));
        click(&mut rt, "speak-undo");
        assert_eq!(work(&rt).1, "Good day.");
    }

    #[test]
    fn a_take_that_the_engine_has_not_deleted_yet_does_not_come_back_with_the_other_mode() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "part-open2");
        click(&mut rt, "part-take-delete2-3");
        click(&mut rt, "part-take-yes2-3");
        changes_to(&mut rt, COMMERCIAL);
        let takes = json!([{ "take": 2, "text": "Dos." }, { "take": 3, "text": "2." }]);
        answers(&mut rt, with_state(json!([{ "part": 2, "takes": takes, "chosen": 2 }])));
        let takes = |take: u32| node(&rt, &format!("part-take-delete2-{take}")).is_some();
        assert_eq!([takes(2), takes(3)], [true, false]);
    }

    /// The mode changes within the second in which the text rests.
    #[test]
    fn an_edit_made_just_before_the_change_reaches_the_engine_although_it_refuses_the_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        click(&mut rt, "part-open2");
        write(&mut rt, "Dos.");
        changes_to(&mut rt, COMMERCIAL);
        answers(&mut rt, refusal("bad_request", Some("personal_file")));
        rest(&mut rt, 0.0);
        let notes = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.note");
        let edits: Vec<_> = notes.map(|(_, note)| (note["part"].clone(), note["edit"]["text"].clone())).collect();
        assert_eq!(edits, [(json!(2), json!("Dos."))]);
    }

    #[test]
    fn the_answer_for_parts_that_the_user_left_does_nothing_to_the_ones_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        changes_to(&mut rt, COMMERCIAL);
        let first = *openings(&rt).last().unwrap();
        click(&mut rt, "parts2");
        answers(&mut rt, with_parts_of("/o/b.wav", "b2"));
        answer(&mut rt, first, refusal("bad_request", Some("personal_file")));
        assert_eq!((shown(&rt), toasts(&rt)), ((2, false), vec![]));
    }

    #[test]
    fn another_result_opens_that_the_user_asked_for_before_the_engine_refused_the_open_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_parts(3));
        changes_to(&mut rt, COMMERCIAL);
        let first = *openings(&rt).last().unwrap();
        click(&mut rt, "parts2");
        answer(&mut rt, first, refusal("bad_request", Some("personal_file")));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec!["The parts were closed. Why."]));
        answers(&mut rt, with_parts_of("/o/b.wav", "b2"));
        assert_eq!(shown(&rt), (2, false));
    }

    /// Speak's results from 1 to 120 as the engine lists them, the newest one first.
    fn entries(parts: &str) -> Value {
        let entry = |created: usize| {
            json!({
                "id": "a", "kind": "speak", "path": format!("/o/{created}.wav"), "text": "Hello.", "created": created,
                "sha256": "a1", "parts": parts,
            })
        };
        (1..=120).rev().map(entry).collect()
    }

    /// The y of the first card that is wholly on the screen, and its key.
    fn first_seen(rt: &Runtime<AppState>) -> (String, f32) {
        let is_card = |key: &str| key.strip_prefix("take").is_some_and(|id| id.parse::<u64>().is_ok());
        let all = rt.elements();
        let mut seen = all.iter().filter(|e| e.visible[3] == e.rect[3] && e.key.as_deref().is_some_and(is_card));
        let first = seen.next().expect("a card on the screen");
        (first.key.clone().unwrap(), first.rect[1])
    }

    #[test]
    fn the_cards_follow_the_mode_and_the_list_keeps_its_place() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (list, height) in [("takes", 820.0), ("side", 560.0)] {
            let mut rt = ready();
            rt.set_viewport((1320.0, height), 1.0);
            rt.state.speak.takes.clear();
            history::scene_page(&mut rt.state, Kind::Speak, serde_json::from_value(entries("ok")).unwrap(), false);
            redraw(&mut rt);
            let (x, y) = rt.find(list).unwrap();
            rt.wheel(x, y, -6000.0);
            redraw(&mut rt);
            rt.settle_all();
            let before = first_seen(&rt);
            changes_to(&mut rt, COMMERCIAL);
            history::ask_lists(&mut rt.state);
            let asked = rt.state.shell.asked.iter().flatten().zip(1..);
            let (_, id) = asked.filter(|((_, params), _)| params["kind"] == "speak").last().unwrap();
            let made = json!({ "id": "b", "kind": "speak", "path": "/o/new.wav", "text": "Hi.", "created": 200.0 });
            let made = Take::from_entry(1000, serde_json::from_value(made).unwrap());
            history::add_made(&mut rt.state, made);
            redraw(&mut rt);
            answer(&mut rt, id, Ok(json!({ "results": entries("personal_takes"), "more": false })));
            rt.settle_all();
            redraw(&mut rt);
            let now = first_seen(&rt);
            // The card at the edge above it can have a line more now.
            assert!(now.0 == before.0 && (now.1 - before.1).abs() < 16.0, "{list}: {before:?}, {now:?}");
            assert_eq!(rt.state.speak.takes[0].id, 1000);
            let why = before.0.replace("take", "parts-why");
            assert_eq!(text_of(&rt, &why).as_deref(), Some(TAKES), "{list}");
        }
    }
}
