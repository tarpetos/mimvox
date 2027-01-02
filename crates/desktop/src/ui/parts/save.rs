//! Save as a new result: the chosen takes of the open parts.

use super::takes::Takes;
use super::{Asked, Named, anew, lost, playing, selection, turn};
use crate::engine::protocol::{self, EngineError, OutputEntry};
use crate::i18n::{t, tf, tn};
use crate::state::AppState;
use crate::ui::components::{Button, Tone};
use crate::ui::shell::EngineStatus;
use crate::ui::speak::Take;
use crate::ui::theme::{Palette, ty};
use crate::ui::{errors, formats, history, license, shell};
use rune::{Color, El, el, row, text};
use serde::Deserialize;
use serde_json::Value;
use std::path::Path;

/// The chosen takes of a result on their way to a new one.
pub(super) struct Save {
    of: Named,
    /// That of Save as in Results at the press.
    format: String,
    waits: Waits,
    /// The engine does not know what became of it, and was asked to open the parts: then it ends or undoes it.
    unsure: bool,
    /// The result ended since the engine was asked, and the user knows it.
    gone: bool,
    /// The new one can be among them.
    ended: history::Ended,
}

/// What a save waits for.
enum Waits {
    /// The file of the queue, saved after the save with this number: it can have a task of the result that is over by
    /// now, and the next start would make its takes again.
    Queue(u64),
    /// The engine has yet to store changes of the result.
    Changes,
    /// The answer to this request.
    Engine(u64),
}

impl Save {
    fn waits_for(&self, id: u64) -> bool {
        matches!(self.waits, Waits::Engine(asked) if asked == id)
    }
}

/// A part is changed, and no takes are on their way: from a task, also one that was cut off, or from a Make again that
/// waits for Normox.
fn can_save(s: &AppState) -> bool {
    let is_checked = s.parts.checks.iter().any(|check| s.parts.is_of(&check.of));
    let comes = is_checked || s.parts.text.normox.waits() || turn::doing(s, |of| s.parts.is_of(of)).is_some();
    !comes && !is_on(s) && s.parts.takes.values().any(Takes::is_changed)
}

fn saves_open(s: &AppState) -> bool {
    s.parts.saves.iter().any(|save| s.parts.is_of(&save.of))
}

/// Nothing changes the open parts now.
pub(super) fn is_on(s: &AppState) -> bool {
    saves_open(s) || s.parts.cut_off
}

/// How many parts have an unmade edit, once that of the open one is handed in.
fn unmade(s: &AppState) -> usize {
    s.parts.edits.iter().filter(|(part, edit)| s.parts.differs(**part, edit)).count()
}

fn press(s: &mut AppState) {
    super::hand_in(s);
    s.parts.asks_to_save = can_save(s) && unmade(s) > 0;
    if !s.parts.asks_to_save {
        begin(s);
    }
}

fn begin(s: &mut AppState) {
    let Some(of) = s.parts.named().filter(|_| can_save(s)) else { return };
    let waits = Waits::Queue(s.queue.saves_taken);
    s.parts.asks = None;
    s.queue.save_again();
    s.parts.outbox.send_again(&of);
    let format = formats::output_format(s);
    s.parts.saves.push(Save { of, format, waits, unsure: false, gone: false, ended: Default::default() });
}

/// What became of the save of the queue with this number. True when a save of parts waited for it.
pub(in crate::ui) fn queue_saved(s: &mut AppState, number: u64, failed: bool) -> bool {
    let waited = |save: &Save| matches!(save.waits, Waits::Queue(before) if before < number);
    if failed {
        return give_up(s, waited, &t("parts.queue_not_saved"));
    }
    s.parts.saves.iter_mut().filter(|save| waited(save)).map(|save| save.waits = Waits::Changes).count() > 0
}

/// There is no place for the file of the queue.
pub(in crate::ui) fn queue_has_no_place(s: &mut AppState) {
    give_up(s, |save| matches!(save.waits, Waits::Queue(_)), &t("parts.queue_not_saved"));
}

/// The engine could not store a change of this result. True when a save waited for it.
pub(super) fn not_stored(s: &mut AppState, of: &Named, e: &EngineError) -> bool {
    give_up(s, |save| save.of == *of && !matches!(save.waits, Waits::Engine(_)), &errors::say(e))
}

/// The engine is not asked for these saves anymore. True when there were some.
fn give_up(s: &mut AppState, is_it: impl Fn(&Save) -> bool, why: &str) -> bool {
    let ended = s.parts.saves.extract_if(.., |save| is_it(save)).count() > 0;
    if ended {
        not_saved(s, why);
    }
    ended
}

fn not_saved(s: &mut AppState, why: &str) {
    shell::toast(s, Tone::Danger, tf("parts.save_failed", &[("why", &why)]));
}

/// Asks for the saves that wait for nothing else.
pub(super) fn go_on(s: &mut AppState) {
    if !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        let why = shell::engine_down(s, t("speak.engine_not_running"));
        give_up(s, |save| !matches!(save.waits, Waits::Engine(_)), &why);
    }
    let mut saves = std::mem::take(&mut s.parts.saves);
    for save in saves.iter_mut().filter(|save| matches!(save.waits, Waits::Changes)) {
        if s.parts.outbox.changes(&save.of).is_empty() {
            let (method, params) = protocol::parts_save(&save.of.path, &save.of.sha256, &save.format);
            save.waits = shell::request(s, method, params).map_or(Waits::Changes, Waits::Engine);
        }
    }
    s.parts.saves = saves;
}

pub(super) fn has(s: &AppState, id: u64) -> bool {
    s.parts.saves.iter().any(|save| save.waits_for(id))
}

/// Those that the engine is saving. It gets no change of them meanwhile, which would go with their takes.
pub(super) fn asked_for(s: &AppState) -> Vec<Named> {
    let asked = s.parts.saves.iter().filter(|save| matches!(save.waits, Waits::Engine(_)));
    asked.map(|save| save.of.clone()).collect()
}

/// These results ended. True when the user was having one of them saved.
pub(super) fn forget(saves: &mut Vec<Save>, is_it: impl Fn(&Named) -> bool) -> bool {
    let mut was_saved = false;
    saves.retain_mut(|save| {
        if is_it(&save.of) {
            was_saved |= !save.gone;
            save.gone = true;
        }
        !save.gone || matches!(save.waits, Waits::Engine(_))
    });
    was_saved
}

/// This result ended, or whatever has its file.
pub(super) fn outdate(s: &mut AppState, file: &Path, sha256: Option<&str>) {
    let asked = s.parts.saves.iter_mut().filter(|save| matches!(save.waits, Waits::Engine(_)));
    asked.for_each(|save| save.ended.add(file, sha256));
}

pub(super) fn answered(s: &mut AppState, id: u64, result: &Result<Value, EngineError>) {
    let Some(save) = s.parts.saves.extract_if(.., |save| save.waits_for(id)).next() else { return };
    if save.unsure {
        return settled(s, id, result);
    }
    match result {
        Ok(answer) => {
            let new = OutputEntry::deserialize(&answer["result"]).ok();
            let has_ended = new.as_ref().is_some_and(|new| save.ended.has(new));
            saved(s, &save.of, new.filter(|_| !has_ended));
            if !save.gone && !has_ended {
                shell::toast(s, Tone::Success, t("parts.saved"));
            }
        }
        Err(e) if lost::is_lost(e) => lost::ends(s, &save.of, e, !save.gone),
        Err(e) if e.reason_is("save_unsure") => {
            shell::toast(s, Tone::Danger, errors::say(e));
            settle(s, save);
        }
        Err(e) => {
            if !lost::unrecorded(s, &save.of, e) {
                not_saved(s, &errors::say_or(e, &t("history.try_again")));
            }
        }
    }
}

fn settle(s: &mut AppState, save: Save) {
    cut_off(s, &save.of);
    let asked = s.parts.asked.take_if(|asked| asked.of == save.of);
    if let Some(req) = anew::request(s, &save.of) {
        s.parts.saves.push(Save { waits: Waits::Engine(req), unsure: true, ..save });
    }
    ask_again(s, asked);
}

/// Whatever the engine answers, only now its list tells whether there is a new result.
fn settled(s: &mut AppState, id: u64, result: &Result<Value, EngineError>) {
    if s.parts.anew.has(id) {
        anew::answered(s, result);
    }
    history::list_again(s);
}

/// All that the app has of the takes of the first result goes with them. `new`: `None` when the list has to tell
/// of it, as it could not be read or has ended.
fn saved(s: &mut AppState, first: &Named, new: Option<OutputEntry>) {
    let asked = s.parts.asked.take_if(|asked| asked.of == *first);
    super::forget_result(s, |of| of == first);
    playing::takes_went(s, first);
    match new {
        Some(new) => {
            let id = s.speak.new_take_id();
            history::add_made(s, Take::from_entry(id, new));
        }
        None => history::list_again(s),
    }
    ask_again(s, asked);
}

/// The answer that is on its way can have the takes still.
fn ask_again(s: &mut AppState, asked: Option<Asked>) {
    if let Some(asked) = asked {
        super::ask(s, asked.of, asked.part);
    }
}

pub(super) fn button(s: &AppState, p: Palette) -> El {
    let (opening, saves) = (s.parts.opening, saves_open(s));
    let button = Button::new(if saves { t("design.saving") } else { t("parts.save") }).primary().key("parts-save");
    let (button, next) = if saves {
        let button = button.build(p).hover(Color::TRANSPARENT).press(Color::TRANSPARENT);
        // The focus stays on it, as the user may have to press it again.
        let next = if s.parts.cut_off { "parts-back" } else { "speak-text" };
        (button.aria_disabled(true).focusable(true).opacity(selection::OFF), next)
    } else {
        // Rune can hand it a press after other parts opened and before it draws them.
        let pressed = move |s: &mut AppState| {
            if s.parts.opening == opening {
                press(s);
            }
        };
        (button.disabled(!can_save(s)).on_press(pressed).build(p), "parts-back")
    };
    el().key(format!("parts-save-of-{opening}")).focus_return(next).child(button)
}

/// The engine is gone, and the next one finishes what it was saving, or undoes it: only that one knows which takes are
/// left.
pub(super) fn engine_gone(s: &mut AppState) {
    for of in asked_for(s) {
        cut_off(s, &of);
    }
    s.parts.saves.retain(|save| !matches!(save.waits, Waits::Engine(_)));
}

/// The takes of this result can be gone. Its open parts are locked until the engine opens them anew.
fn cut_off(s: &mut AppState, of: &Named) {
    s.parts.outbox.forget(|other| other == of);
    playing::takes_went(s, of);
    s.parts.cut_off |= s.parts.is_of(of);
}

/// The question about the unmade edits.
pub(in crate::ui) fn overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.parts.asks_to_save || !super::on_screen(s) {
        return None;
    }
    let back = |s: &mut AppState| s.parts.asks_to_save = false;
    let anyway = |s: &mut AppState| {
        if std::mem::take(&mut s.parts.asks_to_save) {
            begin(s);
        }
    };
    let buttons = row()
        .w_full()
        .gap(8.0)
        .pt(4.0)
        .justify_end()
        .child(Button::new(t("parts.save_back")).ghost().key("parts-save-back").on_press(back).build(p))
        .child(Button::new(t("parts.save_anyway")).primary().key("parts-save-anyway").on_press(anyway).build(p));
    let card = license::dialog_card(p, t("parts.save_question"), back)
        .key("parts-save-question")
        .child(text(tn("parts.save_unmade", unmade(s) as u64, &[])).font(ty::BODY).color(p.text_dim).wrap())
        .child(buttons);
    Some(license::dialog_layer(card))
}

pub(super) fn demo(s: &mut AppState) {
    let of = s.parts.named().expect("scene parts");
    s.parts.saves.push(Save {
        of,
        format: "mp3".into(),
        waits: Waits::Engine(7),
        unsure: false,
        gone: false,
        ended: Default::default(),
    });
}

#[cfg(test)]
pub(super) fn asked(s: &mut AppState) {
    let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
    s.parts.saves.push(Save {
        of,
        format: "wav".into(),
        waits: Waits::Engine(7),
        unsure: false,
        gone: false,
        ended: Default::default(),
    });
}

#[cfg(test)]
mod tests {
    use crate::engine::EngineMsg;
    use crate::engine::protocol::{self, EngineError, Event};
    use crate::i18n::{Lang, set_for_thread, t};
    use crate::state::AppState;
    use crate::ui::CPU_HEAVY;
    use crate::ui::parts::playing::tests::{at, play};
    use crate::ui::parts::tests::{
        answer, answer_in_words, click, focused, last_id, list, node, open_parts, places, press_at, press_in_one_frame,
        ready, redraw, refusal, rest, shown, tab_to, text_of, toasts, told, type_key, with_parts_of, with_state,
        with_takes_of_the_second, write,
    };
    use crate::ui::parts::turn;
    use crate::ui::parts::turn::tests::{asked, next_run_of, selected, task_of};
    use crate::ui::parts::{Act, Change, again};
    use crate::ui::playbar::Status;
    use crate::ui::queue::store::{self, Folder};
    use crate::ui::trash::Kind;
    use crate::ui::{formats, history, modules, parts, queue, shell};
    use rune::runtime::{ElementInfo, Runtime};
    use rune::{Key, TextEdit};
    use serde_json::{Value, json};

    /// What this card says after the length of its result.
    fn came_about(rt: &Runtime<AppState>, card: u64) -> String {
        let within = format!("/take{card}/");
        let texts = rt.elements().into_iter().filter(|e| e.path.contains(&within)).filter_map(|e| e.text);
        texts.filter_map(|text| Some(text.split_once(" · ")?.1.to_owned())).next().expect("a card")
    }

    #[test]
    fn the_card_of_a_saved_result_says_how_many_parts_were_made_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = ready();
        let saved = json!({ "id": "b", "path": "/o/b.wav", "elapsed_s": 2.0, "made_again": { "parts": 3, "of": 24 } });
        list(&mut rt.state, saved);
        redraw(&mut rt);
        assert_eq!(came_about(&rt, 2), "3 of 24 parts made again");
    }

    fn is(rt: &Runtime<AppState>, key: &str, state: &str) -> bool {
        let node = node(rt, key).unwrap_or_else(|| panic!("no {key}"));
        node["states"].as_array().is_some_and(|states| states.contains(&json!(state)))
    }

    /// Whether the button is on, in the window and for a screen reader.
    fn is_on(rt: &Runtime<AppState>) -> bool {
        let drawn = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("parts-save")).expect("the button");
        let off = is(rt, "parts-save", "disabled");
        assert!(!off || drawn.opacity < 1.0, "grayed out as a screen reader hears it");
        !off
    }

    /// What the button says, in the window and for a screen reader.
    fn says(rt: &Runtime<AppState>) -> String {
        let drawn = rt.elements().into_iter().filter(|e| e.path.contains("/parts-save/")).find_map(|e| e.text);
        assert_eq!(node(rt, "parts-save").expect("the button")["name"].as_str(), drawn.as_deref());
        drawn.expect("a text")
    }

    #[test]
    fn saving_is_possible_with_a_changed_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (chosen, on) in [(None, false), (Some(1), false), (Some(2), true)] {
            let rt = with_takes_of_the_second(chosen);
            assert_eq!(is_on(&rt), on, "{chosen:?}");
            assert_eq!(says(&rt), "Save as a new result");
        }
    }

    #[test]
    fn saving_is_not_possible_while_a_task_of_the_result_waits_or_is_being_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (path, sha256, on) in [("/o/a.wav", "a1", false), ("/o/b.wav", "b2", true)] {
            for is_made in [false, true] {
                let mut rt = with_takes_of_the_second(Some(2));
                let parts = json!([{ "id": "a", "part": 3, "text": "Tres." }]);
                let id = rt.state.queue.add_job(task_of(path, sha256, parts), 1.0);
                if is_made {
                    rt.state.queue.started(id);
                }
                redraw(&mut rt);
                assert_eq!(is_on(&rt), on, "{path}, is made: {is_made}");
            }
        }
    }

    #[test]
    fn saving_waits_until_the_engine_has_said_what_a_task_made_before_it_was_cut_off() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        turn::asked_what_was_made(&mut rt.state);
        redraw(&mut rt);
        assert!(!is_on(&rt));
    }

    #[test]
    fn saving_is_not_possible_while_make_again_waits_for_normox() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        rt.state.shell.normox_languages = vec!["en".into()];
        for key in ["part-open1", "normox-live-1"] {
            click(&mut rt, key);
        }
        write(&mut rt, "5 km.");
        rest(&mut rt, 0.0);
        assert!(is_on(&rt));
        click(&mut rt, "part-again1");
        assert!(!is_on(&rt));
    }

    /// The user presses the button, and the queue is written to its file.
    fn save(rt: &mut Runtime<AppState>, folder: &Folder) {
        click(rt, "parts-save");
        queue_is_written(rt, folder);
    }

    fn queue_is_written(rt: &mut Runtime<AppState>, folder: &Folder) {
        rest(rt, 0.0);
        queue::save_to(&mut rt.state, folder);
        rest(rt, 0.0);
    }

    /// What the engine was asked to save.
    fn requests(rt: &Runtime<AppState>) -> Vec<&Value> {
        asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.save").map(|(_, params)| params).collect()
    }

    #[test]
    fn a_press_asks_the_engine_to_save_the_result_in_the_format_of_results() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        formats::pick_output(&mut rt.state, "flac");
        redraw(&mut rt);
        save(&mut rt, &Folder::new("save-asks"));
        rest(&mut rt, 60.0);
        assert_eq!(requests(&rt), [&json!({ "path": "/o/a.wav", "sha256": "a1", "format": "flac" })]);
    }

    #[test]
    fn a_save_waits_until_the_engine_has_every_change_of_the_result() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        for key in ["part-open2", "part-take-choose2-3"] {
            click(&mut rt, key);
        }
        save(&mut rt, &Folder::new("save-changes"));
        assert_eq!((asked(&rt.state).last().unwrap().0, requests(&rt).len()), ("parts.note", 0));
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 0.0);
        assert_eq!(requests(&rt).len(), 1);
    }

    /// The file can have a task that is made by now, and the next start would make it again, of takes that are gone.
    #[test]
    fn a_save_waits_until_the_file_of_the_queue_was_written_after_the_press() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("save-queue");
        let mut rt = with_takes_of_the_second(Some(2));
        rt.state.queue.follow(&folder.dir(), || Some(folder.path()));
        rt.state.queue.save_again();
        let (place, file) = queue::to_save(&mut rt.state, || Some(folder.path())).unwrap();
        click(&mut rt, "parts-save");
        let before = store::write(&place, file);
        queue::saved(&mut rt.state, before);
        rest(&mut rt, 0.0);
        assert_eq!(requests(&rt).len(), 0);
        queue_is_written(&mut rt, &folder);
        assert_eq!(requests(&rt).len(), 1);
    }

    #[test]
    fn the_next_start_makes_nothing_when_the_app_ends_right_after_the_save() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("save-app-ends");
        let mut rt = with_takes_of_the_second(Some(2));
        rt.state.queue.add_job(task_of("/o/a.wav", "a1", json!([{ "id": "a", "part": 3, "text": "Tres." }])), 1.0);
        queue::save_to(&mut rt.state, &folder);
        assert!(queue::pump(&mut next_run_of(&folder)), "the file has the task");
        rt.state.queue.items[0].status = queue::Status::Done;
        redraw(&mut rt);
        click(&mut rt, "parts-save");
        rest(&mut rt, 0.0);
        if requests(&rt).is_empty() {
            queue_is_written(&mut rt, &folder);
        }
        is_saved(&mut rt, json!({}));
        assert!(!queue::pump(&mut next_run_of(&folder)));
    }

    /// The engine takes minutes for a long result.
    #[test]
    fn a_save_holds_back_what_restarts_the_engine_from_the_press_to_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        for key in ["part-open2", "part-take-choose2-3"] {
            click(&mut rt, key);
        }
        type Step = fn(&mut Runtime<AppState>);
        let steps: [(&str, Step); 3] = [
            ("the queue", |rt| click(rt, "parts-save")),
            ("a change", |rt| queue_is_written(rt, &Folder::new("save-busy"))),
            ("the engine", |rt| {
                parts::answer_note(&mut rt.state, Ok(json!({})));
                rest(rt, 0.0);
            }),
        ];
        assert_eq!(modules::busy_job(&rt.state), None);
        for (waits_for, step) in steps {
            step(&mut rt);
            assert_eq!(modules::busy_job(&rt.state), Some(t("modules.busy_saving")), "{waits_for}");
        }
        is_saved(&mut rt, json!({}));
        assert_eq!(modules::busy_job(&rt.state), None);
    }

    /// Part 2 of three is open and has two new takes, the second of which is the chosen one, and part 1 is selected. The
    /// engine saves them.
    fn saving(folder: &str) -> Runtime<AppState> {
        let mut rt = with_takes_of_the_second(Some(3));
        for key in ["part-open2", "part-select1"] {
            click(&mut rt, key);
        }
        save(&mut rt, &Folder::new(folder));
        assert_eq!(requests(&rt).len(), 1);
        rt
    }

    #[test]
    fn the_button_says_from_the_press_on_that_the_parts_are_being_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-save");
        assert_eq!((says(&rt).as_str(), is_on(&rt)), ("Saving…", false));
        queue_is_written(&mut rt, &Folder::new("save-says"));
        assert_eq!((says(&rt).as_str(), is_on(&rt)), ("Saving…", false));
    }

    #[test]
    fn two_presses_save_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        press_in_one_frame(&mut rt, ["parts-save"; 2]);
        queue_is_written(&mut rt, &Folder::new("save-twice"));
        click(&mut rt, "parts-save");
        queue_is_written(&mut rt, &Folder::new("save-twice"));
        assert_eq!(requests(&rt).len(), 1);
    }

    #[test]
    fn nothing_in_the_parts_can_be_changed_while_they_are_being_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-locks");
        let changes = [
            "part-select1",
            "part-select3",
            "parts-all",
            "parts-again",
            "part-again2",
            "part-take-choose2-1",
            "part-take-delete2-2",
            "speak-undo",
            "speak-marks",
        ];
        assert_eq!(changes.map(|key| is(&rt, key, "disabled")), [true; 9]);
        assert!(is(&rt, "part-text", "read-only"));
        write(&mut rt, "Zwei.");
        for key in changes {
            click(&mut rt, key);
        }
        again::press(&mut rt.state);
        rest(&mut rt, 60.0);
        assert_eq!((text_of(&rt, "part-text").as_deref(), rt.state.queue.items.len()), (Some("2."), 0));
        assert_eq!(asked(&rt.state).last().unwrap().0, "parts.save");
    }

    #[test]
    fn the_parts_can_still_be_looked_at_and_left_while_they_are_being_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-looks");
        for key in ["parts-play", "part-play2", "part-take-play2-2", "part-open1", "parts-back"] {
            assert!(!is(&rt, key, "disabled"), "{key}");
        }
        click(&mut rt, "part-open1");
        assert_eq!((open_parts(&rt), says(&rt).as_str()), (vec![1], "Saving…"));
        click(&mut rt, "parts-back");
        assert_eq!(shown(&rt), (0, true));
    }

    /// What a task locks says so in its row; here the button says it for all.
    #[test]
    fn no_row_says_that_its_part_waits_while_the_parts_are_being_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = saving("save-rows");
        assert_eq!([1, 2, 3].map(|part| text_of(&rt, &format!("part-said{part}"))), [None, None, None]);
    }

    /// The engine answers that it saved them, with this in the entry of the new result.
    fn is_saved(rt: &mut Runtime<AppState>, more: Value) {
        let mut entry = json!({
            "id": "c", "kind": "speak", "path": "/o/c.wav", "text": "One. Dos. Three.", "created": 9.0, "duration_s": 6.0,
            "sha256": "c3", "parts": "ok", "takes": 0, "made_again": { "parts": 1, "of": 3 },
        });
        entry.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
        let mut answer = told("a1", 0, 8);
        (answer["result"], answer["made_again"]) = (entry, json!({ "parts": 1, "of": 3 }));
        answers(rt, Ok(answer));
    }

    fn answers(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        let id =
            asked(&rt.state).iter().rposition(|(method, _)| *method == "parts.save").expect("a request") as u64 + 1;
        answer(rt, id, result);
        rest(rt, 0.0);
    }

    /// The files on the cards, from the top.
    fn cards(rt: &Runtime<AppState>) -> Vec<&str> {
        rt.state.speak.takes.iter().map(|take| take.path.to_str().unwrap()).collect()
    }

    #[test]
    fn the_text_of_speak_comes_back_once_the_parts_are_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-text");
        rt.state.speak.text.edit = TextEdit::new("A draft.");
        is_saved(&mut rt, json!({}));
        assert_eq!((shown(&rt), text_of(&rt, "speak-text").as_deref()), ((0, true), Some("A draft.")));
        assert_eq!(toasts(&rt), ["Saved as a new result. The first one is as it was."]);
    }

    #[test]
    fn the_new_result_has_the_first_card_which_says_how_it_came_about() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-card");
        is_saved(&mut rt, json!({}));
        assert_eq!(cards(&rt), ["/o/c.wav", "/o/a.wav"]);
        let new = rt.state.speak.takes[0].id;
        assert_eq!(came_about(&rt, new), "1 of 3 parts made again");
    }

    /// How often the engine was asked for a list of results.
    fn lists(rt: &mut Runtime<AppState>) -> usize {
        history::ask_lists(&mut rt.state);
        asked(&rt.state).iter().filter(|(method, _)| *method == "outputs.list").count()
    }

    #[test]
    fn the_results_are_asked_for_when_the_new_one_cannot_be_read() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-unreadable");
        let before = lists(&mut rt);
        answers(&mut rt, Ok(json!({ "result": 7 })));
        assert_eq!((lists(&mut rt), cards(&rt)), (before + 1, vec!["/o/a.wav"]));
        assert_eq!(toasts(&rt), ["Saved as a new result. The first one is as it was."]);
    }

    /// Whatever the mode is.
    #[test]
    fn the_new_card_is_personal_when_the_engine_gave_the_result_no_license() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (license, personal) in [(json!(null), true), (json!("MVX-0427193"), false)] {
            let mut rt = saving("save-license");
            is_saved(&mut rt, json!({ "ai_generated": true, "licence": license }));
            assert_eq!(rt.state.speak.takes[0].personal, personal, "{license}");
        }
    }

    #[test]
    fn the_first_card_loses_its_new_takes_also_when_a_page_from_before_comes_after() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-takes");
        assert_eq!(rt.state.speak.takes[0].takes, 1);
        history::show_older(&mut rt.state, Kind::Speak);
        let page = last_id(&rt);
        is_saved(&mut rt, json!({}));
        assert_eq!(text_of(&rt, "parts-new1"), None);
        let first =
            json!({ "id": "a", "kind": "speak", "path": "/o/a.wav", "sha256": "a1", "parts": "ok", "takes": 1 });
        answer(&mut rt, page, Ok(json!({ "results": [first] })));
        assert_eq!((cards(&rt).len(), text_of(&rt, "parts-new1")), (2, None));
    }

    #[test]
    fn a_sound_that_was_read_before_the_save_does_not_give_the_first_card_its_new_takes_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-late-sound");
        click(&mut rt, "part-play2");
        let sound = last_id(&rt);
        is_saved(&mut rt, json!({}));
        let mut read = told("a1", 1, 7);
        read.as_object_mut().unwrap().extend(json!({ "play": "/o/x.wav", "times": [] }).as_object().unwrap().clone());
        answer(&mut rt, sound, Ok(read));
        assert_eq!((cards(&rt), text_of(&rt, "parts-new1")), (vec!["/o/c.wav", "/o/a.wav"], None));
    }

    #[test]
    fn the_first_card_loses_its_new_takes_when_its_parts_were_closed_before_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-closed");
        click(&mut rt, "parts-back");
        assert!(text_of(&rt, "parts-new1").is_some());
        is_saved(&mut rt, json!({}));
        assert_eq!((cards(&rt).len(), text_of(&rt, "parts-new1")), (2, None));
    }

    #[test]
    fn what_the_engine_was_not_told_of_the_first_result_yet_goes_with_its_takes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-outbox");
        let of = rt.state.parts.named().unwrap();
        rt.state.parts.change(&of, Change { part: 2, act: Act::Played(2) });
        rest(&mut rt, 60.0);
        assert_eq!(asked(&rt.state).last().unwrap().0, "parts.save", "it waits for the answer");
        is_saved(&mut rt, json!({}));
        rest(&mut rt, 60.0);
        assert_eq!(asked(&rt.state).last().unwrap().0, "parts.save");
        assert_eq!(rt.state.parts.outbox.results().count(), 0);
    }

    const FAILED: &str = "The new result could not be saved. ";

    #[test]
    fn a_refusal_says_the_whole_sentence_of_the_engine_and_leaves_the_parts_as_they_were() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-refused");
        let why = "The sound of take 3 of part 2 is missing or damaged. Choose another take, or make the part again.";
        answers(&mut rt, Err(EngineError { reason: Some("take_lost".into()), ..EngineError::new("not_found", why) }));
        assert_eq!(toasts(&rt), [format!("{FAILED}{why}")]);
        assert_eq!((says(&rt).as_str(), is_on(&rt)), ("Save as a new result", true));
        assert_eq!((open_parts(&rt), selected(&rt.state), cards(&rt)), (vec![2], vec![1], vec!["/o/a.wav"]));
        assert_eq!(["part-text", "part-take-choose2-3"].map(|key| is(&rt, key, "read-only")), [false; 2]);
        assert!(is(&rt, "part-take-choose2-3", "checked"));
        click(&mut rt, "part-take-choose2-2");
        rest(&mut rt, 0.0);
        assert_eq!(asked(&rt.state).last().unwrap().0, "parts.note");
    }

    #[test]
    fn a_result_that_ended_before_it_was_saved_goes_as_everywhere() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (code, reason, says) in [
            ("not_found", "result_gone", "The result was deleted, so its parts are gone too."),
            ("bad_request", "result_changed", "The parts were closed. Why."),
            ("bad_request", "no_record", "The parts were closed. Why."),
        ] {
            let mut rt = saving("save-ended");
            answers(&mut rt, refusal(code, Some(reason)));
            assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec![says]), "{reason}");
        }
    }

    #[test]
    fn a_queue_that_cannot_be_written_stops_the_save_and_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("save-full");
        let mut rt = with_takes_of_the_second(Some(2));
        folder.path().create_dir_all().unwrap();
        save(&mut rt, &folder);
        let why = "The queue could not be saved. Check that the disk has free space and that the data folder is not \
                   read-only.";
        assert_eq!((requests(&rt).len(), toasts(&rt), is_on(&rt)), (0, vec![format!("{FAILED}{why}").as_str()], true));
        folder.path().remove_dir_all().unwrap();
        queue_is_written(&mut rt, &folder);
        assert_eq!(requests(&rt).len(), 0, "the user has to press again");
    }

    #[test]
    fn a_queue_without_a_place_for_its_file_stops_the_save() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-save");
        assert!(queue::to_save(&mut rt.state, || None).is_none());
        redraw(&mut rt);
        assert_eq!((toasts(&rt).len(), is_on(&rt)), (1, true));
    }

    /// A change that the engine could not store rests for a while before it is sent again.
    #[test]
    fn a_save_does_not_wait_for_a_change_that_the_engine_cannot_store() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        for key in ["part-open2", "part-take-choose2-3"] {
            click(&mut rt, key);
        }
        rest(&mut rt, 0.0);
        let full = || refusal("internal", Some("disk_full"));
        parts::answer_note(&mut rt.state, full());
        rt.state.shell.toasts.clear();
        save(&mut rt, &Folder::new("save-unstored"));
        parts::answer_note(&mut rt.state, full());
        rest(&mut rt, 0.0);
        assert_eq!((toasts(&rt), is_on(&rt), requests(&rt).len()), (vec![format!("{FAILED}Why.").as_str()], true, 0));
    }

    #[test]
    fn without_an_engine_nothing_is_saved_and_the_app_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        rt.state.shell.toasts.clear();
        click(&mut rt, "parts-save");
        rest(&mut rt, 0.0);
        let why = t("speak.engine_not_running");
        assert_eq!((toasts(&rt), says(&rt)), (vec![format!("{FAILED}{why}").as_str()], t("parts.save")));
    }

    /// Part 2 of three has a new take, and part 3 is open with a text that was typed just now.
    fn with_an_unmade_edit() -> Runtime<AppState> {
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "part-open3");
        write(&mut rt, "Tres.");
        rt
    }

    /// The texts of the question from the top, its answers among them.
    fn question(rt: &Runtime<AppState>) -> Vec<String> {
        let within = |e: &ElementInfo| e.path.contains("/parts-save-question/") && !e.exiting;
        rt.elements().into_iter().filter(within).filter_map(|e| e.text).collect()
    }

    #[test]
    fn saving_asks_first_about_the_edits_that_were_not_made() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_an_unmade_edit();
        save(&mut rt, &Folder::new("save-asks-first"));
        let text =
            "1 part has changed text that was not made again. The new result will not have it, and it will be lost.";
        assert_eq!(question(&rt), ["Save without the changed texts?", text, "Go back", "Save without them"]);
        click(&mut rt, "parts-save-back");
        assert_eq!((requests(&rt).len(), says(&rt).as_str()), (0, "Save as a new result"));
        click(&mut rt, "part-open1");
        write(&mut rt, "Uno.");
        click(&mut rt, "parts-save");
        assert!(question(&rt)[1].starts_with("2 parts have changed text that was not made again. "));
    }

    #[test]
    fn the_way_back_from_the_question_leaves_everything_as_it_was() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Back = fn(&mut Runtime<AppState>);
        let ways: [(&str, Back); 2] =
            [("the answer", |rt| click(rt, "parts-save-back")), ("the Escape key", |rt| type_key(rt, Key::Escape))];
        for (way, back) in ways {
            let mut rt = with_an_unmade_edit();
            tab_to(&mut rt, "parts-save");
            type_key(&mut rt, Key::Text(" ".into()));
            assert_eq!(question(&rt).len(), 4, "{way}");
            back(&mut rt);
            queue_is_written(&mut rt, &Folder::new("save-back"));
            assert_eq!((question(&rt), requests(&rt).len(), is_on(&rt)), (vec![], 0, true), "{way}");
            assert_eq!((text_of(&rt, "part-text").as_deref(), selected(&rt.state)), (Some("Tres."), vec![3]), "{way}");
            assert_eq!(focused(&rt), ["parts-save"], "{way}");
        }
    }

    #[test]
    fn the_answer_to_save_without_the_edits_saves() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_an_unmade_edit();
        click(&mut rt, "parts-save");
        click(&mut rt, "parts-save-anyway");
        assert_eq!((question(&rt), says(&rt).as_str()), (vec![], "Saving…"));
        queue_is_written(&mut rt, &Folder::new("save-anyway"));
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 0.0);
        assert_eq!(requests(&rt).len(), 1);
    }

    #[test]
    fn a_text_that_was_put_back_is_no_question() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for text in ["Three.", ""] {
            let mut rt = with_an_unmade_edit();
            write(&mut rt, text);
            click(&mut rt, "parts-save");
            assert_eq!((question(&rt), says(&rt).as_str()), (vec![], "Saving…"), "{text:?}");
        }
    }

    #[test]
    fn the_question_is_whole_in_the_narrowest_window_in_every_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_an_unmade_edit();
        rt.set_viewport((1040.0, 620.0), 1.0);
        click(&mut rt, "parts-save");
        for lang in Lang::ALL {
            set_for_thread(lang);
            redraw(&mut rt);
            rt.settle_all();
            redraw(&mut rt);
            let fits: Vec<_> =
                rt.text_fits().into_iter().filter(|fit| fit.path.contains("/parts-save-question/")).collect();
            assert_eq!(fits.len(), 4, "{}", lang.code());
            for fit in fits {
                let room = [fit.inner[2] - fit.inner[0], fit.inner[3] - fit.inner[1]];
                let whole = !fit.elided && fit.ink[0] <= room[0] + 0.5 && fit.ink[1] <= room[1] + 0.5;
                assert!(whole, "{}: {fit:?}", lang.code());
            }
        }
    }

    fn press_the_space_bar_on(rt: &mut Runtime<AppState>, key: &str) {
        tab_to(rt, key);
        type_key(rt, Key::Text(" ".into()));
    }

    #[test]
    fn the_focus_stays_on_the_button_until_the_parts_are_saved_and_goes_to_the_text_then() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for asks in [false, true] {
            let mut rt = if asks { with_an_unmade_edit() } else { with_takes_of_the_second(Some(2)) };
            press_the_space_bar_on(&mut rt, "parts-save");
            if asks {
                press_the_space_bar_on(&mut rt, "parts-save-anyway");
            }
            assert_eq!((focused(&rt), is_on(&rt)), (vec!["parts-save".into()], false), "it asked: {asks}");
            queue_is_written(&mut rt, &Folder::new("save-focus"));
            if asks {
                parts::answer_note(&mut rt.state, Ok(json!({})));
                rest(&mut rt, 0.0);
            }
            is_saved(&mut rt, json!({}));
            assert_eq!(focused(&rt), ["speak-text"], "it asked: {asks}");
        }
    }

    #[test]
    fn the_focus_is_still_on_the_button_after_a_refusal() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        press_the_space_bar_on(&mut rt, "parts-save");
        queue_is_written(&mut rt, &Folder::new("save-focus-refused"));
        answers(&mut rt, refusal("internal", None));
        assert_eq!((focused(&rt), is_on(&rt)), (vec!["parts-save".into()], true));
    }

    #[test]
    fn the_focus_elsewhere_stays_there_as_the_parts_of_another_result_are_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-focus-elsewhere");
        another_opens(&mut rt);
        tab_to(&mut rt, "part-select1");
        is_saved(&mut rt, json!({}));
        assert_eq!((shown(&rt), focused(&rt)), ((2, false), vec!["part-select1".into()]));
        assert_eq!(cards(&rt), ["/o/c.wav", "/o/a.wav", "/o/b.wav"]);
    }

    /// Rune can hand the button a press after other parts opened and before it draws them.
    #[test]
    fn a_press_does_not_save_the_parts_that_have_just_opened_in_the_place_of_those_on_the_screen() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        let [save] = places(&mut rt, ["parts-save"]);
        let changed = json!([{ "part": 1, "takes": [{ "take": 2, "text": "Uno." }], "chosen": 2 }]);
        let mut opened = with_parts_of("/o/b.wav", "b2").unwrap();
        opened["state"] = changed;
        parts::show(&mut rt.state, Some(protocol::parse_result(opened).unwrap()));
        press_at(&mut rt, save);
        redraw(&mut rt);
        assert_eq!((says(&rt).as_str(), is_on(&rt)), ("Save as a new result", true));
    }

    #[test]
    fn the_question_about_a_take_goes_as_the_parts_are_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        for key in ["part-open2", "part-take-delete2-2"] {
            click(&mut rt, key);
        }
        assert!(node(&rt, "part-take-yes2-2").is_some());
        click(&mut rt, "parts-save");
        assert!(node(&rt, "part-take-yes2-2").is_none());
    }

    #[test]
    fn what_normox_answers_while_the_parts_are_being_saved_waits_for_a_refusal() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        rt.state.shell.normox_languages = vec!["en".into()];
        for key in ["part-open1", "normox-live-1"] {
            click(&mut rt, key);
        }
        write(&mut rt, "5 km.");
        rest(&mut rt, 60.0);
        for key in ["parts-save", "parts-save-anyway"] {
            click(&mut rt, key);
        }
        answer_in_words(&mut rt);
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some("5 km."));
        queue_is_written(&mut rt, &Folder::new("save-normox"));
        parts::answer_note(&mut rt.state, Ok(json!({})));
        rest(&mut rt, 0.0);
        answers(&mut rt, refusal("internal", None));
        rest(&mut rt, 60.0);
        answer_in_words(&mut rt);
        assert_eq!(text_of(&rt, "part-text").as_deref(), Some("five kilometers."));
    }

    fn engine_ends(rt: &mut Runtime<AppState>) {
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        rt.state.shell.toasts.clear();
        rest(rt, 0.0);
    }

    /// The next engine is ready, and answers with this what the open parts are.
    fn engine_comes_back(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        rt.state.shell.asked = Some(Vec::new());
        shell::engine_says(&mut rt.state, &EngineMsg::Ready(Box::default()));
        let language = asked(&rt.state).iter().position(|(method, _)| *method == "engine.language");
        answer(rt, language.expect("the language") as u64 + 1, Ok(json!({})));
        let opening = asked(&rt.state).iter().position(|(method, _)| *method == "parts.open");
        answer(rt, opening.expect("the parts") as u64 + 1, result);
        rest(rt, 0.0);
    }

    /// The next engine finishes or undoes the save as it starts.
    #[test]
    fn the_parts_begin_again_with_what_the_next_engine_has_after_a_save_that_was_cut_off() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let kept = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos." }], "chosen": 2 }]);
        for (state, changed) in [(json!([]), false), (kept, true)] {
            let mut rt = saving("save-cut-off");
            engine_ends(&mut rt);
            assert_eq!(
                (is_on(&rt), is(&rt, "part-select1", "disabled")),
                (false, true),
                "nobody knows yet what is left"
            );
            engine_comes_back(&mut rt, with_state(state));
            assert_eq!((open_parts(&rt), selected(&rt.state), is_on(&rt)), (vec![], vec![], changed));
            let line = if changed { "new take, Dos." } else { "Two." };
            assert_eq!(node(&rt, "part-open2").unwrap()["name"], format!("Part 2: {line}"));
            assert_eq!((is(&rt, "part-select1", "disabled"), toasts(&rt).len()), (false, 0));
        }
    }

    /// Its numbers begin again, below those of the one before it.
    #[test]
    fn the_first_card_has_what_the_next_engine_counts_after_a_save_that_was_cut_off() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-cut-off-counts");
        let made = Event { event: "parts.done".into(), job: None, data: told("a1", 1, 7) };
        shell::engine_says(&mut rt.state, &EngineMsg::Event(made));
        engine_ends(&mut rt);
        let mut opened = with_state(json!([])).unwrap();
        opened.as_object_mut().unwrap().extend(told("a1", 0, 1).as_object().unwrap().clone());
        engine_comes_back(&mut rt, Ok(opened));
        click(&mut rt, "parts-back");
        assert_eq!(text_of(&rt, "parts-new1"), None);
    }

    #[test]
    fn the_parts_close_when_the_next_engine_does_not_open_them_after_a_save_that_was_cut_off() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-cut-off-refused");
        engine_ends(&mut rt);
        engine_comes_back(&mut rt, refusal("internal", None));
        assert_eq!((shown(&rt), toasts(&rt)), ((0, true), vec!["The parts were closed. Why."]));
    }

    /// The sound goes on. It is not what the open part 2 has, and nothing tells the engine that a take was played.
    fn plays_none_of_the_takes(rt: &Runtime<AppState>) -> bool {
        assert_eq!(rt.state.playbar.now.as_ref().map(|now| now.status), Some(Status::Playing));
        let is_told = asked(&rt.state).iter().any(|(method, _)| *method == "parts.note");
        node(rt, "part-play2").unwrap()["name"] == "Play part 2" && !is_told
    }

    #[test]
    fn what_plays_is_none_of_the_takes_after_a_save_that_was_cut_off() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-cut-off-plays");
        let _made = play(&mut rt, "part-play2", "cut-off.wav");
        engine_ends(&mut rt);
        engine_comes_back(&mut rt, with_state(json!([])));
        at(&mut rt, 1.0);
        rest(&mut rt, 60.0);
        assert!(plays_none_of_the_takes(&rt));
    }

    #[test]
    fn a_take_that_played_while_the_parts_were_saved_is_not_told_to_the_next_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-cut-off-played");
        let of = rt.state.parts.named().unwrap();
        rt.state.parts.change(&of, Change { part: 2, act: Act::Played(2) });
        engine_ends(&mut rt);
        engine_comes_back(&mut rt, with_state(json!([])));
        rest(&mut rt, 60.0);
        assert!(!asked(&rt.state).iter().any(|(method, _)| *method == "parts.note"));
    }

    /// How often the engine was asked to open parts.
    fn openings(rt: &Runtime<AppState>) -> usize {
        asked(&rt.state).iter().filter(|(method, _)| *method == "parts.open").count()
    }

    /// The engine does not know whether the new result is whole.
    fn is_unsure(rt: &mut Runtime<AppState>) {
        answers(rt, refusal("bad_request", Some("save_unsure")));
    }

    /// The engine has ended or undone the save that it was unsure of, and answers with this what the parts are.
    fn is_settled(rt: &mut Runtime<AppState>, result: Result<Value, EngineError>) {
        let opening = asked(&rt.state).iter().rposition(|(method, _)| *method == "parts.open").unwrap() as u64 + 1;
        answer(rt, opening, result);
        rest(rt, 0.0);
    }

    #[test]
    fn the_parts_begin_again_after_a_save_that_the_engine_is_unsure_of() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let kept = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos." }], "chosen": 2 }]);
        for (state, changed) in [(json!([]), false), (kept, true)] {
            let mut rt = saving("save-unsure");
            let (opened, listed) = (openings(&rt), lists(&mut rt));
            is_unsure(&mut rt);
            assert_eq!((toasts(&rt), openings(&rt)), (vec!["Why."], opened + 1), "nobody knows that nothing was saved");
            assert_eq!((is_on(&rt), is(&rt, "part-select1", "disabled")), (false, true), "nor what is left");
            assert_eq!(lists(&mut rt), listed, "nor whether there is a new result");
            is_settled(&mut rt, with_state(state));
            assert_eq!((open_parts(&rt), selected(&rt.state), is_on(&rt)), (vec![], vec![], changed));
            let line = if changed { "new take, Dos." } else { "Two." };
            assert_eq!(node(&rt, "part-open2").unwrap()["name"], format!("Part 2: {line}"));
            assert_eq!((is(&rt, "part-select1", "disabled"), toasts(&rt).len()), (false, 1));
            assert_eq!((lists(&mut rt), openings(&rt)), (listed + 1, opened + 1));
        }
    }

    /// What the parts are, with this number of new takes for the card.
    fn left(state: Value, takes: u32) -> Result<Value, EngineError> {
        let mut opened = with_state(state)?;
        opened.as_object_mut().unwrap().extend(told("a1", takes, 9).as_object().unwrap().clone());
        Ok(opened)
    }

    /// The list of results has the new one too.
    fn new_result_is_listed(rt: &mut Runtime<AppState>) {
        history::ask_lists(&mut rt.state);
        let page =
            asked(&rt.state).iter().rposition(|(_, params)| params["kind"] == "speak").expect("a list") as u64 + 1;
        let first = json!({ "id": "a", "kind": "speak", "path": "/o/a.wav", "sha256": "a1", "created": 1.0 });
        let new = json!({ "id": "c", "kind": "speak", "path": "/o/c.wav", "sha256": "c3", "created": 9.0 });
        answer(rt, page, Ok(json!({ "results": [new, first] })));
    }

    #[test]
    fn the_new_card_comes_with_the_list_after_a_save_that_turns_out_whole() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-unsure-whole");
        is_unsure(&mut rt);
        is_settled(&mut rt, left(json!([]), 0));
        new_result_is_listed(&mut rt);
        assert_eq!((cards(&rt), shown(&rt), is_on(&rt)), (vec!["/o/c.wav", "/o/a.wav"], (3, false), false));
        click(&mut rt, "parts-back");
        assert_eq!(text_of(&rt, "parts-new1"), None);
    }

    #[test]
    fn a_save_that_was_undone_can_be_made_again_however_often_the_engine_is_unsure() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-unsure-twice");
        let (opened, listed) = (openings(&rt), lists(&mut rt));
        let kept = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos." }], "chosen": 2 }]);
        for times in 1..=2 {
            is_unsure(&mut rt);
            is_settled(&mut rt, left(kept.clone(), 1));
            rest(&mut rt, 60.0);
            assert_eq!((openings(&rt), lists(&mut rt)), (opened + times, listed + times));
            save(&mut rt, &Folder::new("save-unsure-twice"));
            assert_eq!(requests(&rt).len(), times + 1);
        }
        is_saved(&mut rt, json!({}));
        assert_eq!((cards(&rt), shown(&rt)), (vec!["/o/c.wav", "/o/a.wav"], (0, true)));
    }

    #[test]
    fn the_parts_close_when_they_do_not_open_after_a_save_that_the_engine_is_unsure_of() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (code, reason, says) in [
            ("internal", None, "The parts were closed. Why."),
            ("bad_request", Some("save_unsure"), "The parts were closed. Why."),
            ("bad_request", Some("no_record"), "The parts were closed. Why."),
            ("bad_request", Some("result_changed"), "The parts were closed. Why."),
            ("not_found", Some("result_gone"), "The result was deleted, so its parts are gone too."),
        ] {
            let mut rt = saving("save-unsure-refused");
            let (opened, listed) = (openings(&rt), lists(&mut rt));
            is_unsure(&mut rt);
            is_settled(&mut rt, refusal(code, reason));
            assert_eq!((shown(&rt), toasts(&rt).last()), ((0, true), Some(&says)), "{reason:?}");
            rest(&mut rt, 60.0);
            assert_eq!((openings(&rt), lists(&mut rt)), (opened + 1, listed + 1), "{reason:?}");
        }
    }

    fn another_opens(rt: &mut Runtime<AppState>) {
        click(rt, "parts-back");
        list(&mut rt.state, json!({ "id": "b", "path": "/o/b.wav", "sha256": "b2", "parts": "ok", "created": 0.5 }));
        redraw(rt);
        click(rt, "parts2");
        let opening = last_id(rt);
        answer(rt, opening, with_parts_of("/o/b.wav", "b2"));
    }

    /// Only an opening ends or undoes the save.
    #[test]
    fn the_engine_opens_the_parts_also_when_they_are_not_on_the_screen_anymore() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Step = fn(&mut Runtime<AppState>);
        let ways: [(&str, Step, (usize, bool)); 3] = [
            ("closed", |rt| click(rt, "parts-back"), (0, true)),
            ("another", another_opens, (2, false)),
            ("deleted", first_is_deleted, (0, true)),
        ];
        for ((way, leave, on_screen), before) in ways.into_iter().flat_map(|way| [(way, true), (way, false)]) {
            let (case, is_deleted) = (format!("{way}, before the answer to the save: {before}"), way == "deleted");
            let mut rt = saving("save-unsure-left");
            if before {
                leave(&mut rt);
            }
            let (opened, listed) = (openings(&rt), lists(&mut rt));
            is_unsure(&mut rt);
            let (request, opening) = (json!({ "path": "/o/a.wav", "sha256": "a1" }), last_id(&rt));
            assert_eq!((openings(&rt), asked(&rt.state).last().unwrap().1), (opened + 1, &request), "{case}");
            if !before {
                leave(&mut rt);
            }
            let opened = openings(&rt);
            assert_eq!(lists(&mut rt), listed, "{case}");
            let gone = refusal("not_found", Some("result_gone"));
            answer(&mut rt, opening, if is_deleted { gone } else { left(json!([]), 0) });
            assert_eq!((shown(&rt), toasts(&rt).len()), (on_screen, 1 + usize::from(is_deleted)), "{case}");
            assert_eq!(text_of(&rt, "parts-new1"), None, "{case}");
            rest(&mut rt, 60.0);
            assert_eq!((openings(&rt), lists(&mut rt)), (opened, listed + 1), "{case}");
            assert!(parts::store(&mut rt.state), "nothing waits anymore: {case}");
        }
    }

    #[test]
    fn the_next_engine_opens_the_parts_when_the_one_that_was_unsure_of_the_save_ends() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-unsure-ends");
        is_unsure(&mut rt);
        assert!(!parts::store(&mut rt.state), "a switch of the mode waits for the answer");
        engine_ends(&mut rt);
        assert_eq!((is_on(&rt), is(&rt, "part-select1", "disabled")), (false, true));
        engine_comes_back(&mut rt, with_state(json!([])));
        assert_eq!((shown(&rt), is(&rt, "part-select1", "disabled"), openings(&rt)), ((3, false), false, 1));
        assert!(parts::store(&mut rt.state));
    }

    #[test]
    fn what_the_engine_answers_of_the_parts_as_they_were_before_the_end_of_the_save_does_not_count() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let kept = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos." }], "chosen": 2 }]);
        let mut rt = saving("save-unsure-late");
        let changed = Event { event: "voices.changed".into(), job: None, data: json!({}) };
        shell::engine_says(&mut rt.state, &EngineMsg::Event(changed));
        let late = last_id(&rt);
        is_unsure(&mut rt);
        assert_eq!(openings(&rt), 3);
        answer(&mut rt, late, with_state(kept.clone()));
        assert_eq!((is_on(&rt), is(&rt, "part-select1", "disabled")), (false, true));
        is_settled(&mut rt, with_state(json!([])));
        assert_eq!((is_on(&rt), is(&rt, "part-select1", "disabled")), (false, false));

        let mut rt = saving("save-unsure-opens");
        click(&mut rt, "parts-back");
        click(&mut rt, "parts1");
        let late = last_id(&rt);
        is_unsure(&mut rt);
        answer(&mut rt, late, with_state(kept));
        assert_eq!(shown(&rt), (0, true), "it was read before");
        for id in late + 1..=last_id(&rt) {
            answer(&mut rt, id, with_state(json!([])));
        }
        assert_eq!((shown(&rt), is_on(&rt), is(&rt, "part-select1", "disabled")), ((3, false), false, false));
    }

    #[test]
    fn what_plays_is_none_of_the_takes_after_a_save_that_the_engine_is_unsure_of() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-unsure-plays");
        let _made = play(&mut rt, "part-play2", "unsure.wav");
        let of = rt.state.parts.named().unwrap();
        rt.state.parts.change(&of, Change { part: 2, act: Act::Played(2) });
        is_unsure(&mut rt);
        is_settled(&mut rt, with_state(json!([])));
        at(&mut rt, 1.0);
        rest(&mut rt, 60.0);
        assert!(plays_none_of_the_takes(&rt));
    }

    #[test]
    fn the_focus_stays_on_the_button_until_the_parts_begin_again_and_goes_to_the_way_back_then() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        press_the_space_bar_on(&mut rt, "parts-save");
        queue_is_written(&mut rt, &Folder::new("save-unsure-focus"));
        is_unsure(&mut rt);
        assert_eq!((focused(&rt), is_on(&rt)), (vec!["parts-save".into()], false));
        is_settled(&mut rt, with_state(json!([])));
        assert_eq!(focused(&rt), ["parts-back"]);
    }

    #[test]
    fn a_save_that_the_engine_had_not_begun_as_it_ended_is_not_made_by_the_next_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-save");
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        rt.state.shell.toasts.clear();
        rest(&mut rt, 0.0);
        assert!(toasts(&rt)[0].starts_with(FAILED));
        engine_comes_back(&mut rt, with_state(json!([])));
        queue_is_written(&mut rt, &Folder::new("save-not-begun"));
        assert_eq!((requests(&rt).len(), is_on(&rt)), (0, true), "the parts are as they were");
    }

    /// Whoever deleted them.
    fn are_deleted(rt: &mut Runtime<AppState>, paths: Value) {
        let deleted = Event { event: "outputs.deleted".into(), job: None, data: json!({ "paths": paths }) };
        shell::engine_says(&mut rt.state, &EngineMsg::Event(deleted));
        redraw(rt);
    }

    fn first_is_deleted(rt: &mut Runtime<AppState>) {
        are_deleted(rt, json!(["/o/a.wav"]));
    }

    #[test]
    fn a_result_that_is_deleted_before_the_engine_was_asked_to_save_it_is_not_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-save");
        first_is_deleted(&mut rt);
        queue_is_written(&mut rt, &Folder::new("save-deleted-before"));
        let says = "The result was deleted, so its parts are gone too.";
        assert_eq!((requests(&rt).len(), toasts(&rt), shown(&rt)), (0, vec![says], (0, true)));
    }

    #[test]
    fn a_result_that_is_deleted_while_it_is_being_saved_is_told_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for reason in ["result_gone", "result_changed"] {
            let mut rt = saving("save-deleted-while");
            first_is_deleted(&mut rt);
            answers(&mut rt, refusal("not_found", Some(reason)));
            assert_eq!(toasts(&rt), ["The result was deleted, so its parts are gone too."], "{reason}");
        }
    }

    /// By another program, which sees the new result as soon as it is there.
    #[test]
    fn no_card_comes_of_a_new_result_that_was_deleted_before_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for paths in [json!(["/o/c.wav"]), json!(["/o/x.wav", "/o/c.wav", "/o/y.wav"])] {
            let mut rt = saving("save-new-deleted");
            are_deleted(&mut rt, paths);
            assert_eq!(shown(&rt), (3, false), "the first one is there");
            is_saved(&mut rt, json!({}));
            assert_eq!((cards(&rt), shown(&rt), toasts(&rt)), (vec!["/o/a.wav"], (0, true), vec![]));
            assert_eq!(text_of(&rt, "parts-new1"), None);
        }
    }

    #[test]
    fn a_later_result_with_the_name_of_the_deleted_one_comes_with_the_next_page() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-new-replaced");
        history::ask_lists(&mut rt.state);
        are_deleted(&mut rt, json!(["/o/c.wav"]));
        is_saved(&mut rt, json!({}));
        history::ask_lists(&mut rt.state);
        assert_eq!(asked(&rt.state).last().unwrap().0, "outputs.list");
        let page = last_id(&rt);
        let later = json!({ "id": "c", "kind": "speak", "path": "/o/c.wav", "sha256": "d4", "created": 9.5 });
        answer(&mut rt, page, Ok(json!({ "results": [later] })));
        assert_eq!(cards(&rt), ["/o/c.wav", "/o/a.wav"]);
    }

    #[test]
    fn the_card_of_a_new_result_goes_when_it_is_deleted_right_after_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-new-deleted-after");
        is_saved(&mut rt, json!({}));
        are_deleted(&mut rt, json!(["/o/c.wav"]));
        assert_eq!(cards(&rt), ["/o/a.wav"]);
    }

    #[test]
    fn a_new_result_comes_also_when_the_first_one_was_deleted_meanwhile() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-deleted-saved");
        first_is_deleted(&mut rt);
        is_saved(&mut rt, json!({}));
        assert_eq!(cards(&rt), ["/o/c.wav"]);
        assert_eq!(
            toasts(&rt),
            ["The result was deleted, so its parts are gone too."],
            "the first one is not as it was"
        );
    }

    #[test]
    fn parts_that_are_opened_again_while_they_are_being_saved_have_no_takes_once_they_are_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let kept = json!([{ "part": 2, "takes": [{ "take": 2, "text": "Dos." }], "chosen": 2 }]);
        for answered_before in [true, false] {
            let mut rt = saving("save-opened-again");
            click(&mut rt, "parts-back");
            click(&mut rt, "parts1");
            let opening = last_id(&rt);
            if answered_before {
                answer(&mut rt, opening, with_state(kept.clone()));
                assert_eq!((says(&rt).as_str(), is(&rt, "part-select1", "disabled")), ("Saving…", true));
                is_saved(&mut rt, json!({}));
                assert_eq!(shown(&rt), (0, true));
                continue;
            }
            is_saved(&mut rt, json!({}));
            answer(&mut rt, opening, with_state(kept.clone()));
            assert_eq!(shown(&rt), (0, true), "it was read before");
            let again = last_id(&rt);
            answer(&mut rt, again, with_state(json!([])));
            assert_eq!((shown(&rt), is_on(&rt)), ((3, false), false));
        }
    }

    /// The next takes of the first result get the numbers of those that are gone.
    #[test]
    fn what_plays_goes_on_after_the_save_and_is_none_of_the_takes_that_come_next() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-plays");
        let _made = play(&mut rt, "part-play2", "saved.wav");
        is_saved(&mut rt, json!({}));
        click(&mut rt, "parts1");
        let (opening, takes) = (last_id(&rt), [2, 3].map(|take| json!({ "take": take, "text": "Dos." })));
        answer(&mut rt, opening, with_state(json!([{ "part": 2, "takes": takes, "chosen": 3 }])));
        at(&mut rt, 1.0);
        rest(&mut rt, 60.0);
        assert!(plays_none_of_the_takes(&rt));
    }

    /// The queue of another data folder can have one.
    #[test]
    fn a_task_of_the_result_does_not_begin_while_it_is_being_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = saving("save-task");
        let parts = json!([{ "id": "a", "part": 3, "text": "Tres." }]);
        rt.state.queue.add_job(task_of("/o/a.wav", "a1", parts), 1.0);
        assert!(!queue::pump(&mut rt.state));
        answers(&mut rt, refusal("internal", None));
        assert!(rt.state.queue.running().is_some());
    }

    #[test]
    fn a_change_of_the_mode_waits_until_the_parts_are_saved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-save");
        assert!(!parts::store(&mut rt.state), "it was not asked for yet");
        queue_is_written(&mut rt, &Folder::new("save-mode"));
        assert!(!parts::store(&mut rt.state));
        is_saved(&mut rt, json!({}));
        assert!(parts::store(&mut rt.state));
    }
}
