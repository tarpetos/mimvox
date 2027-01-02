//! What plays of the parts of a result: one take of a part, or a run of parts as one sound.

use super::lost;
use super::outbox::{Act, Change, Named};
use super::takes::ORIGINAL;
use crate::engine::protocol::{self, EngineError, PartsSound, TakeTime};
use crate::i18n::{Said, t, tf};
use crate::state::AppState;
use crate::ui::components::{Button, Tone, icons, play_button};
use crate::ui::playbar::{self, Source, Status};
use crate::ui::queue::listen;
use crate::ui::theme::{Palette, radius};
use crate::ui::{errors, history, shell, speak};
use rune::{El, el};
use serde_json::Value;
use std::path::PathBuf;

/// The player says so often where it is.
const REPORT_S: f64 = 1.0 / 30.0;

/// The player goes back by up to 10 ms when its speed changes (the `tol` of its `Stretcher`).
const BACK_S: f32 = 0.05;
/// The engine rounds the times to a millisecond.
const ROUNDED_S: f32 = 0.001;

/// The part and the number of its take.
type TakeOf = (usize, u32);

/// Takes that play one after another.
#[derive(Clone, Debug, PartialEq)]
struct Wanted {
    of: Named,
    takes: Vec<TakeOf>,
    /// Of the button of the run. Otherwise it is one take alone.
    run: bool,
}

impl Wanted {
    fn has(&self, of: &Named, take: TakeOf) -> bool {
        self.of == *of && self.takes.contains(&take)
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Of {
    Run,
    /// The chosen take of this part.
    Part(usize),
    Take(TakeOf),
}

struct ToPlay {
    req: u64,
    /// Whose button was pressed.
    of: Of,
    wanted: Wanted,
}

/// The sounds that the engine was asked for.
#[derive(Default)]
pub(super) struct Asked {
    /// The requests that it has not answered, and their results.
    unanswered: Vec<(u64, Named)>,
    /// What was pressed last, as long as it is to play.
    to_play: Option<ToPlay>,
}

impl Asked {
    pub(super) fn has(&self, id: u64) -> bool {
        self.unanswered.iter().any(|(asked, _)| *asked == id)
    }
}

/// The sound of parts that the player has.
#[derive(Clone, Debug)]
pub struct Track {
    wanted: Wanted,
    times: Vec<TakeTime>,
    /// Those that never played.
    new: Vec<TakeTime>,
    /// What the player played up to here is counted, or the user put it here since.
    from_s: f32,
}

impl Track {
    /// The result.
    pub(super) fn of(&self) -> &Named {
        &self.wanted.of
    }

    /// That of its result.
    pub(super) fn path(&mut self) -> &mut PathBuf {
        &mut self.wanted.of.path
    }

    pub(in crate::ui) fn has_new(&self) -> bool {
        !self.new.is_empty()
    }

    /// The player did not play its way to here.
    pub(in crate::ui) fn leaps(&mut self, pos_s: f32) {
        self.from_s = pos_s;
    }

    /// The new takes that the player was in on its way to here. Behind `from_s` it began the track again.
    fn begun(&mut self, pos_s: f32) -> Vec<TakeOf> {
        let (from_s, again) = (self.from_s, pos_s < self.from_s - BACK_S);
        if !again && pos_s <= from_s {
            return Vec::new();
        }
        self.from_s = pos_s;
        let begun = |take: &mut TakeTime| {
            let (before, after) = (take.start < pos_s, take.end > from_s + ROUNDED_S);
            if again { before || after } else { before && after }
        };
        self.new.extract_if(.., begun).map(|take| (take.part, take.take)).collect()
    }

    /// The take that the player is in: in the pause after a part it is still that one.
    fn at(&self, pos_s: f32) -> Option<TakeOf> {
        let begun = self.times.iter().rfind(|time| time.start <= pos_s);
        begun.or(self.times.first()).map(|time| (time.part, time.take))
    }
}

/// What the player has of the open result.
fn track(s: &AppState) -> Option<(&Track, Status)> {
    let now = s.playbar.now.as_ref()?;
    let track = now.parts.as_ref().filter(|track| s.parts.is_of(&track.wanted.of))?;
    Some((track, now.status))
}

/// The take of the open result that the player is in, and whether it plays or is paused.
pub(super) fn heard(s: &AppState) -> Option<(TakeOf, bool)> {
    let (track, status) = track(s).filter(|(_, status)| *status != Status::Ended)?;
    Some((track.at(playbar::reported(s)?)?, status == Status::Playing))
}

fn run_plays(s: &AppState) -> bool {
    track(s).is_some_and(|(track, status)| track.wanted.run && status == Status::Playing)
}

/// All parts, or those from the one before the open one on.
fn run(s: &AppState) -> Option<Wanted> {
    let first = s.parts.part.map_or(1, |open| open.saturating_sub(1).max(1));
    let takes = (first..=s.parts.count()).map(|part| (part, s.parts.chosen_take(part))).collect();
    Some(Wanted { of: s.parts.named()?, takes, run: true })
}

fn alone(s: &AppState, take: TakeOf) -> Option<Wanted> {
    Some(Wanted { of: s.parts.named()?, takes: vec![take], run: false })
}

/// What the button would play now.
fn sound_of(s: &AppState, of: Of) -> Option<Wanted> {
    match of {
        Of::Run => run(s),
        Of::Part(part) => alone(s, (part, s.parts.chosen_take(part))),
        Of::Take(take) => alone(s, take),
    }
}

/// The sound of this button, whatever it would play by now.
fn is_on_its_way(s: &AppState, of: Of) -> bool {
    s.parts.sounds.to_play.as_ref().is_some_and(|asked| asked.of == of)
}

/// [`drop_play`], if this is true of it.
fn drop_asked(s: &mut AppState, is_over: impl Fn(&Wanted) -> bool) {
    s.parts.sounds.to_play.take_if(|asked| is_over(&asked.wanted));
}

/// What is on its way is not to play anymore.
pub(in crate::ui) fn drop_play(s: &mut AppState) {
    drop_asked(s, |_| true);
}

/// The user chose this take of the open result.
pub(super) fn after_choice(s: &mut AppState, (part, take): TakeOf) {
    drop_asked(s, |wanted| wanted.takes.iter().any(|(at, other)| *at == part && *other != take));
}

/// The user deletes this take. What has just played of it counts first, so that the deletion voids that.
pub(super) fn before_deletion(s: &mut AppState, of: &Named, take: TakeOf) {
    drop_asked(s, |wanted| wanted.has(of, take));
    if stop_if(s, |loaded| loaded.has(of, take)) {
        listen::advance(s);
    }
}

/// These results are deleted, or not to play anymore.
pub(in crate::ui) fn stop_of(s: &mut AppState, is_it: impl Fn(&Named) -> bool) {
    drop_asked(s, |wanted| is_it(&wanted.of));
    stop_if(s, |loaded| is_it(&loaded.of));
}

/// The takes of this result go, and the next ones get their numbers. What plays goes on as none of them.
pub(super) fn takes_went(s: &mut AppState, of: &Named) {
    let loaded = s.playbar.now.as_mut().and_then(|now| now.parts.as_mut());
    if let Some(track) = loaded.filter(|track| track.wanted.of == *of) {
        track.wanted.takes.clear();
        track.times.clear();
        track.new.clear();
    }
}

/// True when it stopped the player. What is on its way plays then all the same.
fn stop_if(s: &mut AppState, is_over: impl Fn(&Wanted) -> bool) -> bool {
    let loaded = s.playbar.now.as_ref().and_then(|now| now.parts.as_ref());
    let stops = loaded.is_some_and(|track| is_over(&track.wanted));
    if stops {
        playbar::unload(s);
    }
    stops
}

fn pause(s: &mut AppState) {
    if track(s).is_some_and(|(_, status)| status == Status::Playing) {
        playbar::toggle_pause(s);
    }
}

/// `plays`: the button says "Pause". A press before the sound is there takes the one before it back.
fn press(s: &mut AppState, of: Of, plays: bool) {
    if is_on_its_way(s, of) {
        return drop_play(s);
    }
    if plays {
        return pause(s);
    }
    match (of, heard(s)) {
        (Of::Run, _) | (_, None) => play(s, of),
        (_, Some((at, plays))) => match sound_of(s, of) {
            Some(alone) if alone.takes != [at] => play(s, of),
            Some(_) if !plays => playbar::toggle_pause(s),
            _ => {}
        },
    }
}

fn play(s: &mut AppState, of: Of) {
    let Some(wanted) = sound_of(s, of) else { return };
    playbar::forget_pressed(s);
    let loaded = track(s).is_some_and(|(track, _)| track.wanted == wanted);
    if loaded && !playbar::outdated(s, &wanted.of.path) {
        return playbar::toggle_pause(s);
    }
    let (method, params) = protocol::parts_play(&wanted.of.path, &wanted.of.sha256, &wanted.takes);
    match shell::request(s, method, params) {
        Some(req) => {
            s.parts.sounds.unanswered.push((req, wanted.of.clone()));
            s.parts.sounds.to_play = Some(ToPlay { req, of, wanted });
        }
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("history.play_no_engine"))),
    }
}

fn start(s: &mut AppState, wanted: Wanted, PartsSound { play: sound, times }: PartsSound) {
    let Some(record) = s.parts.open.as_ref().map(|open| &open.record) else { return };
    let title = match *wanted.takes {
        [(part, take)] if !wanted.run => {
            let text = s.parts.says(part, take).map_or(String::new(), |says| speak::one_line(&says.text));
            Said::new(move || tf("parts.part", &[("n", &part), ("text", &text)]))
        }
        _ => {
            let text: String = record.segments.iter().map(|segment| segment.original.as_str()).collect();
            speak::one_line(&text).into()
        }
    };
    let is_new = |time: &&TakeTime| s.parts.takes.get(&time.part).is_some_and(|takes| takes.is_new(time.take));
    let new = times.iter().filter(is_new).cloned().collect();
    // Studio asks for its mix again by itself after an edit.
    playbar::forget_pressed(s);
    match playbar::play(s, &sound, title, Said::key("speak.playbar_result"), Source::Speak) {
        Ok(()) => {
            s.playbar.listening = true;
            if let Some(now) = s.playbar.now.as_mut() {
                now.parts = Some(Track { wanted, times, new, from_s: 0.0 });
            }
        }
        Err(e) => shell::toast(s, Tone::Danger, e),
    }
}

/// The player is in this part, in the run that the button would start now.
pub(super) fn demo(s: &mut AppState, part: usize, status: Status) {
    let Some(wanted) = run(s) else { return };
    let first = wanted.takes[0].0;
    let segments = s.parts.open.iter().flat_map(|open| &open.record.segments).skip(first - 1);
    let from_s = segments.clone().next().map_or(0.0, |segment| segment.start);
    let place = |(segment, (part, take)): (&protocol::PartsSegment, &TakeOf)| TakeTime {
        part: *part,
        take: *take,
        start: segment.start - from_s,
        end: segment.end - from_s,
    };
    let times: Vec<_> = segments.zip(&wanted.takes).map(place).collect();
    let (pos_s, len_s) = (times[part - first].start + 1.0, times.last().map_or(0.0, |time| time.end));
    let what = Said::key("speak.playbar_result");
    let title = speak::one_line(&s.speak.takes[0].text);
    playbar::scene_now(s, "/data/tmp/play/parts-1.wav", title, what, Source::Speak, status, pos_s, len_s);
    if let Some(takes) = s.parts.takes.get_mut(&part) {
        takes.played(takes.chosen_take());
    }
    if let Some(now) = s.playbar.now.as_mut() {
        now.parts = Some(Track { wanted, times, new: Vec::new(), from_s: pos_s });
    }
}

#[cfg(test)]
pub(in crate::ui) fn asks_to_play(s: &mut AppState) {
    let of = Named { path: "/o/a.wav".into(), sha256: "a1".into() };
    let wanted = Wanted { of: of.clone(), takes: vec![(1, ORIGINAL)], run: false };
    s.parts.sounds = Asked { unanswered: vec![(7, of)], to_play: Some(ToPlay { req: 7, of: Of::Part(1), wanted }) };
}

#[cfg(test)]
pub(in crate::ui) fn is_to_play(s: &AppState) -> bool {
    s.parts.sounds.to_play.is_some()
}

/// The engine makes sounds of parts, whether one is still to play or not: the queue waits for all answers.
pub(in crate::ui) fn fetching_play(s: &AppState) -> bool {
    !s.parts.sounds.unanswered.is_empty()
}

/// The engine has made a sound that it was asked for, or says why not.
pub(super) fn answered(s: &mut AppState, id: u64, result: &Result<Value, EngineError>) {
    let sounds = &mut s.parts.sounds;
    let of = sounds.unanswered.extract_if(.., |(asked, _)| *asked == id).next();
    let to_play = sounds.to_play.take_if(|asked| asked.req == id);
    if let (Some((_, of)), Err(e)) = (of, result) {
        if lost::is_lost(e) {
            return lost::ends(s, &of, e, to_play.is_some());
        }
        if lost::unrecorded(s, &of, e) {
            return;
        }
    }
    let Some(ToPlay { wanted, .. }) = to_play else { return };
    match result.clone().and_then(protocol::parse_result::<PartsSound>) {
        Ok(sound) if history::playable_now(&sound.play) => start(s, wanted, sound),
        Ok(_) => shell::toast(s, Tone::Danger, t("history.play_failed_retry")),
        Err(e) => {
            let why = errors::say_or(&e, &t("history.try_again"));
            shell::toast(s, Tone::Danger, tf("history.play_failed", &[("why", &why)]));
        }
    }
}

/// The player played its way to here. Whether a take of it is not new anymore.
pub(in crate::ui) fn plays_to(s: &mut AppState, pos_s: f32) -> bool {
    let Some(track) = s.playbar.now.as_mut().and_then(|now| now.parts.as_mut()) else { return false };
    let begun = track.begun(pos_s);
    if begun.is_empty() {
        return false;
    }
    let of = track.wanted.of.clone();
    for (part, take) in begun {
        s.parts.change(&of, Change { part, act: Act::Played(take) });
    }
    true
}

/// Once a frame. Whether the parts have something else to show of what plays, and when to look again.
pub(super) fn settle(s: &mut AppState) -> (bool, Option<f64>) {
    let counted = playbar::count_played(s);
    let heard = heard(s);
    let moved = std::mem::replace(&mut s.parts.heard, heard) != heard;
    (counted || moved, looks_again_at(s))
}

/// The player tells the window of its position about once a second only.
fn looks_again_at(s: &AppState) -> Option<f64> {
    let now = s.playbar.now.as_ref().filter(|now| now.status == Status::Playing)?;
    let (track, pos_s) = (now.parts.as_ref()?, playbar::reported(s)?);
    let begins = track.new.iter().any(|take| (take.start..take.end).contains(&pos_s));
    let next = track.times.iter().map(|time| time.start).find(|start| *start > pos_s).unwrap_or(now.len_s);
    let wait_s = if begins { 0.0 } else { f64::from((next - pos_s) / s.playbar.speed) };
    Some(shell::clock_now(s) + wait_s.max(REPORT_S))
}

pub(super) fn run_button(s: &AppState, p: Palette) -> El {
    let (plays, drawn, comes) = (run_plays(s), s.parts.row(), is_on_its_way(s, Of::Run));
    let label = match s.parts.part {
        _ if plays => t("playbar.pause"),
        Some(_) => t("parts.play_from_here"),
        None => t("parts.play_all"),
    };
    let button = Button::new(label)
        .icon(if plays { &icons::PAUSE } else { &icons::PLAY })
        .key("parts-play")
        .on_press(move |s: &mut AppState| {
            if comes || plays || s.parts.row() == drawn {
                press(s, Of::Run, plays);
            }
        })
        .build(p);
    coming(button, comes)
}

/// In the row of a part, for its chosen take. It pauses whatever take of the part plays.
pub(super) fn part_button(s: &AppState, p: Palette, part: usize) -> El {
    let plays = heard(s).is_some_and(|((at, _), plays)| plays && at == part);
    let label = if plays { tf("parts.pause", &[("n", &part)]) } else { tf("parts.play", &[("n", &part)]) };
    let opening = s.parts.opening;
    round(s, p, &format!("part-play{part}"), label, plays, Of::Part(part), move |s| s.parts.opening == opening)
}

/// In the list of takes, for the one that is called `name` there. `is_there`: its row still is.
pub(super) fn take_button(
    s: &AppState,
    p: Palette,
    key: &str,
    name: &str,
    take: TakeOf,
    is_there: impl Fn(&AppState) -> bool + 'static,
) -> El {
    let plays = heard(s) == Some((take, true));
    let label = match take.1 {
        _ if plays => format!("{}, {name}", t("playbar.pause")),
        ORIGINAL => t("redub.play_original"),
        number => tf("parts.play_take", &[("n", &number)]),
    };
    round(s, p, key, s.parts.tool_name(label), plays, Of::Take(take), is_there)
}

fn round(
    s: &AppState,
    p: Palette,
    key: &str,
    label: String,
    plays: bool,
    of: Of,
    is_there: impl Fn(&AppState) -> bool + 'static,
) -> El {
    let act = move |s: &mut AppState| {
        if is_there(s) {
            press(s, of, plays);
        }
    };
    let button = play_button(p, key.to_owned(), label, plays, act).size(28.0, 28.0).radius(14.0);
    coming(button, is_on_its_way(s, of))
}

/// Its sound is on its way.
fn coming(button: El, comes: bool) -> El {
    if comes { button.busy(true).opacity(0.5) } else { button }
}

/// At the left edge of the row of the part that the player is in.
pub(super) fn mark(p: Palette, part: usize) -> El {
    let bar = el().key(format!("part-playing{part}")).w(3.0).h_full().fill(p.accent);
    let edge = el()
        .key("part-mark")
        .pin(Some(0.0), Some(0.0), None, Some(0.0))
        .w(2.0 * radius::CARD)
        .clip_rounded(radius::CARD);
    edge.child(bar).a11y_hidden()
}

#[cfg(test)]
pub(super) mod tests {
    use crate::audio::{Player, write_wav};
    use crate::engine::EngineMsg;
    use crate::engine::path::FullPath;
    use crate::engine::protocol::{EngineError, Event};
    use crate::state::AppState;
    use crate::ui::history::tests::Data;
    use crate::ui::parts::tests::{
        answer, ask_to_delete, click, focused, list, node, press_in_one_frame, ready, ready_with_two, redraw, refusal,
        rest, tab_to, three_parts, toasts, type_key, with_segments, with_state, with_takes_of_the_second,
    };
    use crate::ui::parts::turn::tests::{asked, selected};
    use crate::ui::playbar::{self, Status};
    use crate::ui::queue::listen::tests::{Made, begin, file, item, new};
    use crate::ui::queue::{self, Item, Status::Done, listen};
    use crate::ui::{CPU_HEAVY, editor, parts, record, refclip, shell};
    use rune::Key;
    use rune::runtime::Runtime;
    use serde_json::{Value, json};

    /// The parts, each with its take, of every sound that the engine was asked for.
    fn asked_for(rt: &Runtime<AppState>) -> Vec<Vec<(u64, u64)>> {
        let runs = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.play").map(|(_, params)| {
            assert_eq!((&params["path"], &params["sha256"]), (&json!("/o/a.wav"), &json!("a1")));
            let part = |part: &Value| (part["part"].as_u64().unwrap(), part["take"].as_u64().unwrap());
            params["parts"].as_array().unwrap().iter().map(part).collect()
        });
        runs.collect()
    }

    /// The id of the last request of this method.
    fn request(rt: &Runtime<AppState>, method: &str) -> u64 {
        asked(&rt.state).iter().rposition(|(asked, _)| *asked == method).expect("a request") as u64 + 1
    }

    /// The engine's answer to the request with this id: every take lasts 2 s, with 0.5 s before the next one.
    fn sound(rt: &Runtime<AppState>, id: u64, made: &Made) -> Value {
        let (_, params) = asked(&rt.state)[id as usize - 1];
        let parts = params["parts"].as_array().unwrap().iter().enumerate();
        let times = parts.map(|(at, part)| {
            let start = at as f32 * 2.5;
            json!({ "part": part["part"], "take": part["take"], "start": start, "end": start + 2.0 })
        });
        json!({
            "path": params["path"], "sha256": params["sha256"], "parts": "ok", "takes": 0, "counted": 1,
            "play": made.0, "times": times.collect::<Vec<_>>(),
        })
    }

    fn answer_with(rt: &mut Runtime<AppState>, made: &Made) {
        let id = request(rt, "parts.play");
        let sound = sound(rt, id, made);
        answer(rt, id, Ok(sound));
        rest(rt, 0.0);
    }

    /// The user presses this, and the engine answers with the sound.
    pub fn play(rt: &mut Runtime<AppState>, key: &str, name: &str) -> Made {
        let made = Made::new(name);
        click(rt, key);
        answer_with(rt, &made);
        assert_eq!(opened(rt).last(), Some(&made.0));
        made
    }

    /// The files that the player was given.
    fn opened(rt: &Runtime<AppState>) -> Vec<std::path::PathBuf> {
        rt.state.playbar.opened.clone().unwrap()
    }

    fn status(rt: &Runtime<AppState>) -> Option<Status> {
        rt.state.playbar.now.as_ref().map(|now| now.status)
    }

    /// The sound went on to here.
    pub fn at(rt: &mut Runtime<AppState>, pos_s: f32) {
        rt.state.playbar.now.as_mut().expect("a sound").pos_s = pos_s;
        rest(rt, 0.0);
    }

    fn ends(rt: &mut Runtime<AppState>) {
        playbar::ends(&mut rt.state);
        rest(rt, 0.0);
    }

    fn drawn(rt: &Runtime<AppState>, key: &str) -> Option<[f32; 4]> {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).map(|e| e.rect)
    }

    /// The parts whose rows show that they play. The mark and what a screen reader hears as the current part agree.
    fn marked(rt: &Runtime<AppState>) -> Vec<usize> {
        let count = rt.state.parts.count();
        let marks: Vec<_> = (1..=count).filter(|part| drawn(rt, &format!("part-playing{part}")).is_some()).collect();
        let current = |part: &usize| node(rt, &format!("part-open{part}")).unwrap()["current"] == "true";
        assert_eq!((1..=count).filter(current).collect::<Vec<_>>(), marks);
        marks
    }

    fn name(rt: &Runtime<AppState>, key: &str) -> String {
        let button = node(rt, key).unwrap_or_else(|| panic!("no {key}"));
        assert_eq!(button["role"], "button");
        button["name"].as_str().unwrap().to_owned()
    }

    /// The parts whose play button pauses them.
    fn pauses(rt: &Runtime<AppState>) -> Vec<usize> {
        let named = |part: &usize| {
            let name = name(rt, &format!("part-play{part}"));
            assert!([format!("Play part {part}"), format!("Pause part {part}")].contains(&name), "{name}");
            name.starts_with("Pause")
        };
        (1..=rt.state.parts.count()).filter(named).collect()
    }

    fn space_on(rt: &mut Runtime<AppState>, key: &str) {
        tab_to(rt, key);
        type_key(rt, Key::Text(" ".into()));
    }

    #[test]
    fn play_all_asks_for_the_chosen_takes_of_all_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "parts-play");
        assert_eq!(asked_for(&rt), [[(1, 1), (2, 2), (3, 1)]]);
    }

    #[test]
    fn play_from_here_starts_one_part_before_the_open_one() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (open, run) in
            [(1, vec![(1, 1), (2, 3), (3, 1)]), (2, vec![(1, 1), (2, 3), (3, 1)]), (3, vec![(2, 3), (3, 1)])]
        {
            let mut rt = with_takes_of_the_second(Some(3));
            click(&mut rt, &format!("part-open{open}"));
            click(&mut rt, "parts-play");
            assert_eq!(asked_for(&rt), [run], "part {open} is open");
        }
    }

    #[test]
    fn a_choice_that_the_engine_has_not_stored_yet_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        for key in ["part-open2", "part-take-choose2-2", "part-play2"] {
            click(&mut rt, key);
        }
        assert_eq!(asked_for(&rt), [[(2, 2)]]);
    }

    /// The parts of the result in `data`, which play for 2 s each with 0.5 s before the next one.
    fn on_disk(data: &Data) -> Runtime<AppState> {
        let path = data.result();
        let mut rt = ready();
        (rt.state.speak.takes[0].path, rt.state.speak.takes[0].play) = (path.plain().unwrap(), path.plain().unwrap());
        rt.state.shell.data_dir = data.0.clone();
        redraw(&mut rt);
        click(&mut rt, "parts1");
        let segment = |at: u32| json!({ "original": "Hm.", "start": at as f32 * 2.5, "end": at as f32 * 2.5 + 2.0 });
        let mut opened = with_segments(json!([segment(0), segment(1), segment(2)])).unwrap();
        opened["path"] = json!(path);
        answer(&mut rt, 1, Ok(opened));
        rt
    }

    /// As when another program wrote a file of that name: only the engine sees that it is not this result anymore.
    #[test]
    fn a_run_without_a_new_take_is_asked_of_the_engine_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (open, first) in [(None, 1), (Some(1), 1), (Some(2), 1), (Some(3), 2)] {
            let data = Data::new("parts-play-all");
            let mut rt = on_disk(&data);
            if let Some(open) = open {
                click(&mut rt, &format!("part-open{open}"));
            }
            click(&mut rt, "parts-play");
            let (method, params) = asked(&rt.state).pop().unwrap();
            let takes: Vec<_> = (first..=3).map(|part| json!({ "part": part, "take": 1 })).collect();
            assert_eq!(
                (method, &params["parts"], opened(&rt)),
                ("parts.play", &json!(takes), vec![]),
                "{open:?} is open"
            );
        }
    }

    /// The record of this result has no times.
    #[test]
    fn the_file_of_the_result_plays_with_the_times_of_the_answer() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        let made = play(&mut rt, "parts-play", "the-result.wav");
        for (pos_s, part) in [(0.0, 1), (2.6, 2), (6.9, 3)] {
            at(&mut rt, pos_s);
            assert_eq!(marked(&rt), [part], "at {pos_s} s");
        }
        assert_eq!(opened(&rt), names(&[&made.0]));
        assert_ne!(rt.state.speak.takes[0].play, made.0, "its card can have another sound than a run");
    }

    #[test]
    fn the_card_of_the_result_pauses_its_file_in_a_run() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = three_parts();
        let made = Made::new("card-and-run.wav");
        rt.state.speak.takes[0].play = made.0.clone();
        click(&mut rt, "parts-play");
        answer_with(&mut rt, &made);
        click(&mut rt, "play1");
        assert_eq!((status(&rt), opened(&rt).len()), (Some(Status::Paused), 1));
    }

    #[test]
    fn the_play_button_of_a_part_plays_its_chosen_take_alone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        let first = play(&mut rt, "part-play2", "part-2.wav");
        assert_eq!((marked(&rt), pauses(&rt)), (vec![2], vec![2]));
        let second = play(&mut rt, "part-play1", "part-1.wav");
        assert_eq!((marked(&rt), pauses(&rt)), (vec![1], vec![1]));
        assert_eq!(
            (asked_for(&rt), opened(&rt)),
            (vec![vec![(2, 3)], vec![(1, 1)]], vec![first.0.clone(), second.0.clone()])
        );
    }

    #[test]
    fn the_list_shows_the_part_of_a_run_that_the_player_is_in() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        assert_eq!((marked(&rt), pauses(&rt)), (vec![], vec![]));
        let _made = play(&mut rt, "parts-play", "run-marks.wav");
        for (pos_s, part) in [(0.0, 1), (1.9, 1), (2.5, 2), (4.4, 2), (5.1, 3)] {
            at(&mut rt, pos_s);
            assert_eq!((marked(&rt), pauses(&rt)), (vec![part], vec![part]), "at {pos_s} s");
        }
        ends(&mut rt);
        assert_eq!((marked(&rt), pauses(&rt)), (vec![], vec![]), "after its end");
    }

    #[test]
    fn the_mark_is_a_bar_at_the_left_edge_of_the_row() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for open in [false, true] {
            let mut rt = with_takes_of_the_second(Some(3));
            if open {
                click(&mut rt, "part-open2");
            }
            rt.settle_all();
            redraw(&mut rt);
            let before = drawn(&rt, "part2").unwrap();
            let _made = play(&mut rt, "part-play2", "part-mark.wav");
            rt.settle_all();
            redraw(&mut rt);
            let [[x, y, w, h], bar] = ["part2", "part-playing2"].map(|key| drawn(&rt, key).unwrap());
            assert_eq!([x, y, w, h], before, "the row stays as it was");
            assert!(bar[0] - x <= 1.0 && bar[2] == 3.0 && bar[3] >= h - 2.0, "{bar:?} in {:?}", [x, y, w, h]);
            click(&mut rt, "part-select2");
            assert_eq!(selected(&rt.state), [2], "it takes no press from what is under it");
        }
    }

    #[test]
    fn the_button_of_the_run_says_what_it_does() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        let both = |rt: &Runtime<AppState>| {
            let name = name(rt, "parts-play");
            assert!(rt.elements().iter().any(|e| e.path.contains("/parts-play/") && e.text.as_ref() == Some(&name)));
            name
        };
        assert_eq!(both(&rt), "Play all");
        click(&mut rt, "part-open3");
        assert_eq!(both(&rt), "Play from here");
        let _made = play(&mut rt, "parts-play", "run-button.wav");
        assert_eq!(both(&rt), "Pause");
        click(&mut rt, "parts-play");
        assert_eq!((both(&rt), status(&rt)), ("Play from here".to_owned(), Some(Status::Paused)));
        click(&mut rt, "parts-play");
        assert_eq!(both(&rt), "Pause");
        ends(&mut rt);
        assert_eq!(both(&rt), "Play from here");
        let _alone = play(&mut rt, "part-play1", "not-a-run.wav");
        assert_eq!(both(&rt), "Play from here", "one part is no run");
    }

    #[test]
    fn the_button_of_the_run_stands_at_the_right_end_of_the_head() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = three_parts();
        let [head, view, button] = ["parts-back", "parts-view", "parts-play"].map(|key| drawn(&rt, key).unwrap());
        assert!((button[1] + button[3] / 2.0 - head[1] - head[3] / 2.0).abs() < 1.0, "{button:?}, {head:?}");
        assert_eq!((view[0] + view[2] - button[0] - button[2]).round(), 22.0);
    }

    #[test]
    fn a_pause_keeps_the_mark_of_the_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        let _made = play(&mut rt, "parts-play", "run-pause.wav");
        at(&mut rt, 3.0);
        click(&mut rt, "part-play2");
        assert_eq!((marked(&rt), pauses(&rt), status(&rt)), (vec![2], vec![], Some(Status::Paused)));
    }

    #[test]
    fn the_play_button_of_the_row_goes_on_after_a_pause() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (key, pos_s) in [("parts-play", 3.0), ("part-play2", 1.0)] {
            let mut rt = with_takes_of_the_second(Some(3));
            let _made = play(&mut rt, key, "row-goes-on.wav");
            at(&mut rt, pos_s);
            for status_then in [Status::Paused, Status::Playing] {
                click(&mut rt, "part-play2");
                assert_eq!(status(&rt), Some(status_then), "{key}");
            }
            let now = rt.state.playbar.now.as_ref().unwrap();
            assert_eq!((asked_for(&rt).len(), now.pos_s), (1, pos_s), "{key}");
        }
    }

    #[test]
    fn after_a_pause_another_take_that_was_chosen_since_plays_alone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "part-open2");
        let _made = play(&mut rt, "part-play2", "before-a-choice.wav");
        for key in ["part-play2", "part-take-choose2-2", "part-play2"] {
            click(&mut rt, key);
        }
        assert_eq!(asked_for(&rt), [[(2, 3)], [(2, 2)]]);
    }

    #[test]
    fn after_a_pause_the_button_of_the_run_goes_on_with_the_same_run_only() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (open, runs) in [(None, 1), (Some(1), 1), (Some(3), 2)] {
            let mut rt = with_takes_of_the_second(Some(3));
            let _made = play(&mut rt, "parts-play", "same-run.wav");
            at(&mut rt, 3.0);
            click(&mut rt, "parts-play");
            if let Some(open) = open {
                click(&mut rt, &format!("part-open{open}"));
            }
            click(&mut rt, "parts-play");
            assert_eq!(asked_for(&rt).len(), runs, "{open:?} is open");
            assert_eq!(status(&rt) == Some(Status::Playing), runs == 1, "{open:?} is open");
        }
    }

    #[test]
    fn a_sound_that_ended_plays_again_from_its_start_without_the_engine() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["parts-play", "part-play2"] {
            let mut rt = with_takes_of_the_second(Some(3));
            let _made = play(&mut rt, key, "once-more.wav");
            ends(&mut rt);
            click(&mut rt, key);
            let now = rt.state.playbar.now.as_ref().unwrap();
            assert_eq!((asked_for(&rt).len(), now.status, now.pos_s), (1, Status::Playing, 0.0), "{key}");
        }
    }

    #[test]
    fn space_on_the_play_button_of_a_part_plays_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        rt.on_key = Some(crate::ui::on_key);
        let made = Made::new("space.wav");
        space_on(&mut rt, "part-play2");
        answer_with(&mut rt, &made);
        assert_eq!((opened(&rt), focused(&rt)), (vec![made.0.clone()], vec!["part-play2".to_owned()]));
        type_key(&mut rt, Key::Text(" ".into()));
        assert_eq!((status(&rt), focused(&rt)), (Some(Status::Paused), vec!["part-play2".to_owned()]));
    }

    #[test]
    fn typing_goes_on_as_a_run_comes_to_the_open_part() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(2));
        click(&mut rt, "part-open2");
        let _made = play(&mut rt, "parts-play", "typing.wav");
        click(&mut rt, "part-text");
        assert_eq!((marked(&rt), focused(&rt)), (vec![1], vec!["part-text".to_owned()]));
        at(&mut rt, 3.0);
        assert_eq!((marked(&rt), focused(&rt)), (vec![2], vec!["part-text".to_owned()]));
    }

    #[test]
    fn the_player_bar_names_what_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        let title = |rt: &Runtime<AppState>| rt.state.playbar.now.as_ref().unwrap().title.get();
        let _run = play(&mut rt, "parts-play", "title-run.wav");
        assert_eq!(title(&rt), "One.Two.Three.");
        let _part = play(&mut rt, "part-play2", "title-part.wav");
        ends(&mut rt);
        let _other = play(&mut rt, "part-play3", "title-other.wav");
        assert_eq!(title(&rt), "Part 3: Three.");
        click(&mut rt, "part-open2");
        for (take, text) in [(1, "Two."), (2, "Dos."), (3, "2.")] {
            let _take = play(&mut rt, &format!("part-take-play2-{take}"), "title-take.wav");
            assert_eq!(title(&rt), format!("Part 2: {text}"));
        }
    }

    #[test]
    fn the_app_says_why_a_part_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "part-play2");
        let id = request(&rt, "parts.play");
        answer(&mut rt, id, Err(EngineError::new("not_found", "Take 3 of part 2 is gone.")));
        assert_eq!(toasts(&rt), ["The result could not be played. Take 3 of part 2 is gone."]);
        assert_eq!((status(&rt), marked(&rt)), (None, vec![]));
    }

    #[test]
    fn an_answer_with_a_file_that_is_gone_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "part-play2");
        let gone = Made::new("gone.wav");
        std::fs::remove_file(&gone.0).unwrap();
        answer_with(&mut rt, &gone);
        assert_eq!((toasts(&rt), status(&rt)), (vec!["The result could not be played. Try again."], None));
    }

    #[test]
    fn a_result_that_is_gone_leaves_the_list_as_its_parts_are_to_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "parts-play");
        let id = request(&rt, "parts.play");
        answer(&mut rt, id, refusal("not_found", Some("result_gone")));
        assert_eq!((rt.state.speak.takes.len(), rt.state.parts.is_open()), (0, false));
        assert_eq!(toasts(&rt), ["The result was deleted, so its parts are gone too."]);
    }

    #[test]
    fn the_parts_of_a_result_that_is_another_one_now_close_as_they_are_to_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "parts-play");
        let id = request(&rt, "parts.play");
        answer(&mut rt, id, refusal("bad_request", Some("result_changed")));
        assert_eq!((rt.state.parts.is_open(), toasts(&rt)), (false, vec!["The parts were closed. Why."]));
    }

    #[test]
    fn without_an_engine_the_app_says_that_nothing_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["parts-play", "part-play2"] {
            let mut rt = with_takes_of_the_second(Some(3));
            rt.state.shell.asked = None;
            click(&mut rt, key);
            assert_eq!(toasts(&rt), ["Could not play the result: the engine is not running."], "{key}");
            assert_eq!(name(&rt, "parts-play"), "Play all");
        }
    }

    /// The user opens a part and presses the button before the window draws it with its other words.
    #[test]
    fn a_press_on_a_button_of_the_run_that_says_something_else_by_now_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        press_in_one_frame(&mut rt, ["part-open3", "parts-play"]);
        assert_eq!((name(&rt, "parts-play").as_str(), asked_for(&rt).len()), ("Play from here", 0));
    }

    #[test]
    fn loop_repeats_the_run_as_one_sound() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        playbar::set_loop(&mut rt.state, true);
        click(&mut rt, "part-open3");
        let made = play(&mut rt, "parts-play", "loop.wav");
        for (pos_s, part) in [(0.0, 2), (3.0, 3), (9.9, 3), (0.1, 2), (2.6, 3), (9.9, 3), (0.2, 2)] {
            at(&mut rt, pos_s);
            assert_eq!((marked(&rt), name(&rt, "parts-play")), (vec![part], "Pause".to_owned()), "at {pos_s} s");
        }
        assert_eq!((asked_for(&rt), opened(&rt)), (vec![vec![(2, 3), (3, 1)]], vec![made.0.clone()]));
        at(&mut rt, 9.0);
        let due = super::settle(&mut rt.state).1.expect("a look at the next round");
        assert!((due - rt.state.shell.now - 1.0).abs() < 1e-3, "{due}");
    }

    #[test]
    fn the_window_looks_again_when_the_next_part_begins() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        rt.poll = Some(shell::on_frame);
        let _made = play(&mut rt, "parts-play", "wakes.wav");
        at(&mut rt, 1.0);
        let looks = |rt: &mut Runtime<AppState>| {
            let now = rt.state.shell.now;
            super::settle(&mut rt.state).1.map(|due| ((due - now) * 100.0).round() / 100.0)
        };
        assert_eq!(looks(&mut rt), Some(1.5));
        rt.state.playbar.speed = 2.0;
        assert_eq!(looks(&mut rt), Some(0.75));
        playbar::toggle_pause(&mut rt.state);
        assert_eq!(looks(&mut rt), None, "a paused sound stays where it is");
    }

    #[test]
    fn the_view_is_drawn_again_only_when_another_part_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        let _made = play(&mut rt, "parts-play", "redraws.wav");
        let mut changes = |pos_s: f32| {
            rt.state.playbar.now.as_mut().unwrap().pos_s = pos_s;
            super::settle(&mut rt.state).0
        };
        assert_eq!([0.5, 1.5, 2.4, 2.6, 4.0, 5.2].map(&mut changes), [false, false, false, true, false, true]);
    }

    /// The row of the second part is open, which has the takes 2 and 3 beside the original one.
    fn second_open(chosen: u32) -> Runtime<AppState> {
        let mut rt = with_takes_of_the_second(Some(chosen));
        click(&mut rt, "part-open2");
        rt.settle_all();
        redraw(&mut rt);
        rt
    }

    fn take_names(rt: &Runtime<AppState>) -> [String; 3] {
        [1, 2, 3].map(|take| name(rt, &format!("part-take-play2-{take}")))
    }

    #[test]
    fn each_take_has_a_play_button_that_plays_it_without_choosing_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        assert_eq!(take_names(&rt), ["Play original, part 2", "Play take 2, part 2", "Play take 3, part 2"]);
        for (at, paused) in
            ["Pause, Original, part 2", "Pause, Take 2, part 2", "Pause, Take 3, part 2"].iter().enumerate()
        {
            let key = format!("part-take-play2-{}", at + 1);
            let _made = play(&mut rt, &key, "take-button.wav");
            let names = take_names(&rt);
            let pausing: Vec<_> = names.iter().filter(|name| name.starts_with("Pause")).collect();
            assert_eq!((pausing, marked(&rt), pauses(&rt)), (vec![&names[at]], vec![2], vec![2]));
            assert_eq!(&names[at], paused);
            for status_then in [Status::Paused, Status::Playing] {
                click(&mut rt, &key);
                assert_eq!(status(&rt), Some(status_then), "{key}");
            }
        }
        assert_eq!(asked_for(&rt), [[(2, 1)], [(2, 2)], [(2, 3)]]);
        assert_eq!((rt.state.parts.chosen_take(2), changes(&rt)), (3, 0));
    }

    /// How many changes of parts the engine was sent.
    fn changes(rt: &Runtime<AppState>) -> usize {
        asked(&rt.state).iter().filter(|(method, _)| ["parts.note", "parts.choose"].contains(method)).count()
    }

    #[test]
    fn the_button_of_a_take_pauses_it_in_a_run_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let _made = play(&mut rt, "parts-play", "take-in-a-run.wav");
        at(&mut rt, 3.0);
        assert_eq!(take_names(&rt)[2], "Pause, Take 3, part 2");
        click(&mut rt, "part-take-play2-3");
        assert_eq!((status(&rt), asked_for(&rt).len()), (Some(Status::Paused), 1));
        click(&mut rt, "part-take-play2-3");
        assert_eq!((status(&rt), asked_for(&rt).len()), (Some(Status::Playing), 1));
    }

    #[test]
    fn space_on_the_play_button_of_a_take_plays_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        rt.on_key = Some(crate::ui::on_key);
        let made = Made::new("space-take.wav");
        space_on(&mut rt, "part-take-play2-2");
        answer_with(&mut rt, &made);
        assert_eq!((opened(&rt), focused(&rt)), (vec![made.0.clone()], vec!["part-take-play2-2".to_owned()]));
    }

    #[test]
    fn a_take_of_a_locked_part_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (key, take) in [("part-play2", 3), ("part-take-play2-2", 2), ("part-take-play2-1", 1)] {
            let mut rt = second_open(3);
            rt.state.queue.paused = true;
            click(&mut rt, "part-again2");
            let locked = node(&rt, "part-take-choose2-2").unwrap();
            assert!(locked["states"].as_array().unwrap().contains(&json!("disabled")));
            let _made = play(&mut rt, key, "locked.wav");
            assert_eq!((asked_for(&rt), status(&rt)), (vec![vec![(2, take)]], Some(Status::Playing)), "{key}");
        }
    }

    #[test]
    fn a_press_on_the_play_button_of_a_take_whose_row_closed_does_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for other in ["part-open2", "part-open1", "parts-back"] {
            let mut rt = second_open(3);
            press_in_one_frame(&mut rt, [other, "part-take-play2-2"]);
            assert_eq!(asked_for(&rt).len(), 0, "{other}");
        }
    }

    fn delete_take(rt: &mut Runtime<AppState>, take: u32) {
        for what in ["delete", "yes"] {
            click(rt, &format!("part-take-{what}2-{take}"));
        }
        rest(rt, 0.0);
    }

    #[test]
    fn a_take_stops_when_it_is_deleted() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["part-take-play2-3", "part-play2", "parts-play"] {
            for paused in [false, true] {
                for (deleted, stops) in [(3, true), (2, false)] {
                    let mut rt = second_open(3);
                    let _made = play(&mut rt, key, "deleted.wav");
                    if paused {
                        click(&mut rt, key);
                    }
                    let before = status(&rt);
                    assert_eq!(before, Some(if paused { Status::Paused } else { Status::Playing }));
                    delete_take(&mut rt, deleted);
                    let after = if stops { None } else { before };
                    assert_eq!(status(&rt), after, "take {deleted} is deleted after a press on {key}, {paused}");
                }
            }
        }
    }

    /// What is open, selected and asked of the user.
    fn all_of_it(rt: &Runtime<AppState>) -> String {
        let parts = &rt.state.parts;
        format!("{:?}", (parts.open.is_some(), parts.part, parts.selection.all(), parts.asks))
    }

    #[test]
    fn the_space_bar_is_that_of_the_player_after_a_press_of_the_mouse() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let space = |rt: &mut Runtime<AppState>| type_key(rt, Key::Text(" ".into()));
        let mut rt = second_open(2);
        rt.on_key = Some(crate::ui::on_key);
        let opened = all_of_it(&rt);
        space(&mut rt);
        assert_eq!((status(&rt), all_of_it(&rt)), (None, opened), "nothing plays");
        let _made = play(&mut rt, "parts-play", "paused-by-space.wav");
        let mut playing = true;
        for key in ["parts-all", "part-select1", "part-open1", "part-open2", "part-take-delete2-2", "part-take-no2-2"] {
            click(&mut rt, key);
            let before = all_of_it(&rt);
            space(&mut rt);
            playing = !playing;
            let wanted = if playing { Status::Playing } else { Status::Paused };
            assert_eq!((status(&rt), all_of_it(&rt)), (Some(wanted), before), "{key}");
        }
        click(&mut rt, "part-text");
        let text = rt.state.parts.text.edit.text.clone();
        space(&mut rt);
        assert_eq!(rt.state.parts.text.edit.text.len(), text.len() + 1, "a space in the text");
        tab_to(&mut rt, "part-select1");
        let selected = rt.state.parts.selection.has(1);
        space(&mut rt);
        assert_ne!(rt.state.parts.selection.has(1), selected, "the focus of the keyboard");
    }

    #[test]
    fn a_take_that_is_deleted_as_it_begins_is_not_told_of_as_played() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = play(&mut rt, "parts-play", "deleted-as-it-begins.wav");
        rt.state.playbar.now.as_mut().unwrap().pos_s = 2.6;
        delete_take(&mut rt, 2);
        let id = request(&rt, "parts.delete_take");
        answer(&mut rt, id, Ok(json!({})));
        rest(&mut rt, 0.0);
        assert_eq!((status(&rt), played(&rt)), (None, vec![]));
    }

    /// A run with the third take of the second part is paused, and the user asked for the third part alone since.
    #[test]
    fn a_deletion_that_stops_a_run_leaves_the_sound_of_another_take_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let run = play(&mut rt, "parts-play", "stopped-run.wav");
        click(&mut rt, "parts-play");
        click(&mut rt, "part-play3");
        delete_take(&mut rt, 3);
        assert_eq!(status(&rt), None);
        let alone = Made::new("still-wanted.wav");
        let id = request(&rt, "parts.play");
        let sound = sound(&rt, id, &alone);
        answer(&mut rt, id, Ok(sound));
        assert_eq!(opened(&rt), names(&[&run.0, &alone.0]));
    }

    #[test]
    fn a_deletion_that_stops_a_run_leaves_an_item_of_the_queue_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let run = play(&mut rt, "parts-play", "stopped-before-an-item.wav");
        click(&mut rt, "parts-play");
        let (saved, wav) = (Made::new("still-picked.mp3"), Made::new("still-picked.wav"));
        has_a_finished_item(&mut rt, &saved, None);
        // With Autoplay the queue would ask for a forgotten item again.
        rt.state.settings.autoplay = false;
        listen::pick(&mut rt.state, 1);
        delete_take(&mut rt, 3);
        let id = request(&rt, "outputs.play");
        answer(&mut rt, id, Ok(json!({ "path_play": wav.0, "duration_s": 1.0 })));
        assert_eq!(opened(&rt), names(&[&run.0, &wav.0]));
    }

    #[test]
    fn the_queue_goes_on_after_a_deletion_stopped_a_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (autoplay, paused, goes_on) in [(true, false, true), (true, true, false), (false, false, false)] {
            let mut rt = second_open(3);
            rt.state.settings.autoplay = autoplay;
            let take = play(&mut rt, "part-play2", "stopped-take.wav");
            let item = Made::new("item-after-a-deletion.wav");
            has_a_finished_item(&mut rt, &item, Some(&item));
            if paused {
                click(&mut rt, "part-play2");
            }
            delete_take(&mut rt, 2);
            assert_eq!(opened(&rt), names(&[&take.0]), "the deletion of another take");
            delete_take(&mut rt, 3);
            let all = names(&[&take.0, &item.0]);
            assert_eq!(opened(&rt), all[..if goes_on { 2 } else { 1 }], "Autoplay {autoplay}, paused {paused}");
        }
    }

    #[test]
    fn the_queue_waits_after_a_deletion_for_the_sound_of_another_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let run = play(&mut rt, "parts-play", "stopped-and-waits.wav");
        let item = Made::new("item-that-waits.wav");
        has_a_finished_item(&mut rt, &item, Some(&item));
        click(&mut rt, "part-play3");
        delete_take(&mut rt, 3);
        assert_eq!((opened(&rt), status(&rt)), (names(&[&run.0]), None));
        let id = request(&rt, "parts.play");
        answer(&mut rt, id, Err(EngineError::new("internal", "The disk is full.")));
        assert_eq!(opened(&rt), names(&[&run.0, &item.0]));
    }

    /// The engine answers late, after the user did this.
    fn plays_after(keys: &[&str], then: impl Fn(&mut Runtime<AppState>)) -> bool {
        plays_with(3, keys, then)
    }

    /// As [`plays_after`], with this take of the second part chosen at first.
    fn plays_with(chosen: u32, keys: &[&str], then: impl Fn(&mut Runtime<AppState>)) -> bool {
        let mut rt = second_open(chosen);
        for key in keys {
            click(&mut rt, key);
        }
        let id = request(&rt, "parts.play");
        then(&mut rt);
        let late = Made::new("late.wav");
        let sound = sound(&rt, id, &late);
        answer(&mut rt, id, Ok(sound));
        rest(&mut rt, 0.0);
        assert_eq!(toasts(&rt), Vec::<&str>::new());
        opened(&rt).contains(&late.0)
    }

    #[test]
    fn a_sound_that_comes_after_a_deletion_or_another_choice_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["part-play2", "parts-play", "part-take-play2-3"] {
            assert!(!plays_after(&[key], |rt| delete_take(rt, 3)), "{key}, its take is deleted");
            assert!(plays_after(&[key], |rt| delete_take(rt, 2)), "{key}, another take is deleted");
            assert!(!plays_after(&[key], |rt| click(rt, "part-take-choose2-2")), "{key}, another choice");
            assert!(plays_after(&[key], |rt| click(rt, "part-take-choose2-3")), "{key}, the same choice");
        }
        assert!(plays_after(&["part-take-play2-2"], |rt| click(rt, "part-take-choose2-2")), "the take that comes");
    }

    #[test]
    fn a_deletion_takes_back_the_sound_of_its_own_take_only() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for chosen in 1..=3 {
            for pressed in 1..=3 {
                for deleted in 2..=3 {
                    let key = format!("part-take-play2-{pressed}");
                    let plays = plays_with(chosen, &[&key], |rt| delete_take(rt, deleted));
                    assert_eq!(plays, pressed != deleted, "{pressed} is pressed, {deleted} deleted, {chosen} chosen");
                }
            }
        }
    }

    #[test]
    fn a_sound_that_comes_after_a_second_press_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["part-play2", "parts-play", "part-take-play2-2"] {
            assert!(!plays_after(&[key], |rt| click(rt, key)), "{key}");
        }
    }

    /// The run reaches the part while its sound alone is on its way, so its button says "Pause" by the second press.
    #[test]
    fn a_second_press_only_takes_the_sound_back_whatever_the_button_says_by_then() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["part-play2", "part-take-play2-3"] {
            let mut rt = second_open(3);
            let run = play(&mut rt, "parts-play", "reached-meanwhile.wav");
            at(&mut rt, 1.0);
            click(&mut rt, key);
            at(&mut rt, 3.0);
            assert_eq!(pauses(&rt), [2]);
            click(&mut rt, key);
            assert_eq!(status(&rt), Some(Status::Playing), "{key}: the run goes on");
            answer_with(&mut rt, &Made::new("taken-back.wav"));
            assert_eq!(opened(&rt), names(&[&run.0]), "{key}");
        }
    }

    #[test]
    fn a_second_press_takes_a_run_back_after_another_part_was_opened() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_takes_of_the_second(Some(3));
        click(&mut rt, "parts-play");
        click(&mut rt, "part-open3");
        assert_eq!(name(&rt, "parts-play"), "Play from here");
        click(&mut rt, "parts-play");
        answer_with(&mut rt, &Made::new("run-taken-back.wav"));
        assert_eq!((asked_for(&rt).len(), opened(&rt)), (1, vec![]));
        click(&mut rt, "parts-play");
        press_in_one_frame(&mut rt, ["part-open1", "parts-play"]);
        answer_with(&mut rt, &Made::new("run-taken-back-at-once.wav"));
        assert_eq!((asked_for(&rt).len(), opened(&rt)), (2, vec![]), "before the button is drawn again");
    }

    #[test]
    fn another_button_of_a_take_that_is_on_its_way_plays_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for keys in [["part-play2", "part-take-play2-3"], ["part-take-play2-3", "part-play2"]] {
            let mut rt = second_open(3);
            click(&mut rt, keys[0]);
            click(&mut rt, keys[1]);
            let made = Made::new("another-button.wav");
            answer_with(&mut rt, &made);
            assert_eq!(opened(&rt), names(&[&made.0]), "{keys:?}");
        }
    }

    /// The second part has a new take now, which is the chosen one.
    fn a_take_is_made(rt: &mut Runtime<AppState>) {
        let take = json!({ "take": 4, "text": "Deux.", "licence": null, "played": false });
        let of = rt.state.parts.named().unwrap();
        parts::made(&mut rt.state, &of, 2, serde_json::from_value(take).unwrap());
        redraw(rt);
        assert_eq!(rt.state.parts.chosen_take(2), 4);
    }

    #[test]
    fn a_take_that_is_made_meanwhile_changes_nothing_of_what_was_pressed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (key, pos_s) in [("parts-play", 3.0), ("part-play2", 1.0), ("part-take-play2-3", 1.0)] {
            assert!(plays_after(&[key], a_take_is_made), "{key}");
            let mut rt = second_open(3);
            click(&mut rt, key);
            a_take_is_made(&mut rt);
            answer_with(&mut rt, &Made::new("as-it-was-pressed.wav"));
            at(&mut rt, pos_s);
            assert_eq!(super::heard(&rt.state), Some(((2, 3), true)), "{key}");
            assert!(!plays_after(&[key, key], a_take_is_made), "{key}: taken back before");
            let mut rt = second_open(3);
            click(&mut rt, key);
            a_take_is_made(&mut rt);
            click(&mut rt, key);
            answer_with(&mut rt, &Made::new("taken-back-after.wav"));
            assert_eq!((asked_for(&rt).len(), opened(&rt)), (1, vec![]), "{key}: taken back after");
        }
    }

    /// The user plays another result, which has no WAV yet. The request for one.
    fn plays_another_card(rt: &mut Runtime<AppState>, saved: &Made) -> u64 {
        list(&mut rt.state, json!({ "id": "b", "path": saved.0, "created": 0.5 }));
        redraw(rt);
        click(rt, "play2");
        request(rt, "outputs.play")
    }

    #[test]
    fn a_sound_that_comes_after_another_one_was_pressed_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert!(!plays_after(&["parts-play"], |rt| click(rt, "part-play1")));
        let wav = Made::new("another-card.wav");
        let card = |rt: &mut Runtime<AppState>| {
            rt.state.speak.takes[0].play = wav.0.clone();
            click(rt, "play1");
            assert_eq!(opened(rt), names(&[&wav.0]));
        };
        assert!(!plays_after(&["parts-play"], card), "a sound that plays at once");
        let other = Made::new("another-card.mp3");
        let without_a_wav = |rt: &mut Runtime<AppState>| _ = plays_another_card(rt, &other);
        assert!(!plays_after(&["parts-play"], without_a_wav), "a sound that is on its way itself");
        let in_vain = |rt: &mut Runtime<AppState>| {
            let asked = plays_another_card(rt, &other);
            answer(rt, asked, Err(EngineError::new("internal", "The disk is full.")));
            rt.state.shell.toasts.clear();
        };
        assert!(!plays_after(&["parts-play"], in_vain), "a sound that did not come");
        let saved = Made::new("picked.mp3");
        let picked = |rt: &mut Runtime<AppState>| {
            let made = Item { path: Some(saved.0.clone()), ..item(1, Done) };
            rt.state.queue.load(file(vec![made]));
            listen::pick(&mut rt.state, 1);
            request(rt, "outputs.play");
        };
        assert!(!plays_after(&["parts-play"], picked), "an item of the queue that is on its way");
        let closed = |rt: &mut Runtime<AppState>| playbar::close(&mut rt.state);
        assert!(!plays_after(&["parts-play"], closed), "the player was closed");
    }

    #[test]
    fn a_sound_that_comes_during_or_after_a_recording_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Press = fn(&mut AppState);
        let of_a_language: Press = |s| {
            s.voices.refclip.adding.get_or_insert_default();
            refclip::toggle_capture(s);
        };
        let of_a_voice: Press = |s| {
            if !s.record.recording() {
                record::scene_recording(s);
                s.record.active = None;
            }
            record::toggle_recording(s);
        };
        for (what, press) in [("a clip of a language", of_a_language), ("a reading", of_a_voice)] {
            for ended in [false, true] {
                let data = Data::new("parts-play-recorded");
                let records = |rt: &mut Runtime<AppState>| {
                    (rt.state.shell.data_dir, rt.state.record.data_dir) = (data.0.clone(), Some(data.0.clone()));
                    press(&mut rt.state);
                    assert!(refclip::recording(&rt.state) || rt.state.record.recording());
                    if ended {
                        press(&mut rt.state);
                        assert!(!refclip::recording(&rt.state) && !rt.state.record.recording());
                    }
                };
                assert!(!plays_after(&["parts-play"], records), "{what}, ended: {ended}");
            }
        }
    }

    #[test]
    fn a_sound_that_was_pressed_after_another_one_plays_whichever_comes_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let saved = Made::new("earlier-card.mp3");
        for card_first in [false, true] {
            let mut rt = second_open(3);
            let card = plays_another_card(&mut rt, &saved);
            click(&mut rt, "parts-play");
            let [of_the_card, run] = ["earlier-card.wav", "later-run.wav"].map(Made::new);
            let card_comes = |rt: &mut Runtime<AppState>| {
                answer(rt, card, Ok(json!({ "path_play": of_the_card.0, "duration_s": 1.0 })));
            };
            if card_first {
                card_comes(&mut rt);
            }
            answer_with(&mut rt, &run);
            if !card_first {
                card_comes(&mut rt);
            }
            assert_eq!(opened(&rt), names(&[&run.0]), "the card first: {card_first}");
        }
    }

    /// Sounds that the user pressed and that the engine makes: their request is the 7th.
    fn earlier_presses() -> impl Iterator<Item = &'static shell::Asked> {
        let sounds = ["a chapter to play", "a result to play", "a mix of the tracks"];
        let asked: Vec<_> = shell::all_asked().filter(|asked| sounds.contains(&asked.what)).collect();
        assert_eq!(asked.len(), sounds.len());
        asked.into_iter()
    }

    #[test]
    fn a_sound_of_parts_that_was_pressed_last_is_the_one_that_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for earlier in earlier_presses() {
            for earlier_first in [false, true] {
                let mut rt = second_open(3);
                (earlier.ask)(&mut rt.state);
                click(&mut rt, "parts-play");
                let [of_the_earlier, run] = ["pressed-earlier.wav", "pressed-last.wav"].map(Made::new);
                let earlier_comes = |rt: &mut Runtime<AppState>| {
                    answer(rt, 7, Ok(json!({ "path_play": of_the_earlier.0, "duration_s": 1.0 })));
                };
                if earlier_first {
                    earlier_comes(&mut rt);
                }
                answer_with(&mut rt, &run);
                if !earlier_first {
                    earlier_comes(&mut rt);
                }
                assert_eq!(opened(&rt), names(&[&run.0]), "{}, which comes first: {earlier_first}", earlier.what);
                assert!(!editor::fetching_mix(&rt.state));
            }
        }
    }

    /// As it does by itself when the user changes the tracks while it plays.
    #[test]
    fn a_mix_that_studio_asks_for_again_leaves_the_part_that_plays_by_then() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        click(&mut rt, "part-play2");
        let mix = earlier_presses().find(|sound| sound.what == "a mix of the tracks").unwrap();
        (mix.ask)(&mut rt.state);
        let part = Made::new("beside-a-new-mix.wav");
        answer_with(&mut rt, &part);
        assert_eq!((opened(&rt), editor::fetching_mix(&rt.state)), (names(&[&part.0]), false));
    }

    #[test]
    fn a_part_that_goes_on_after_a_pause_is_the_one_that_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for earlier in earlier_presses() {
            for in_the_bar in [false, true] {
                let mut rt = second_open(3);
                let part = play(&mut rt, "part-play2", "goes-on-last.wav");
                click(&mut rt, "part-play2");
                (earlier.ask)(&mut rt.state);
                if in_the_bar {
                    playbar::toggle_pause(&mut rt.state);
                } else {
                    click(&mut rt, "part-play2");
                }
                let late = Made::new("pressed-before-it.wav");
                answer(&mut rt, 7, Ok(json!({ "path_play": late.0, "duration_s": 1.0 })));
                assert_eq!((opened(&rt), status(&rt)), (names(&[&part.0]), Some(Status::Playing)), "{}", earlier.what);
                assert!(!editor::fetching_mix(&rt.state));
            }
        }
    }

    #[test]
    fn a_track_that_has_no_parts_goes_on_without_a_word_to_what_was_pressed() {
        for earlier in earlier_presses() {
            let mut s = AppState::default();
            playbar::scene_now(&mut s, "/o/b.wav", "", "", playbar::Source::Speak, Status::Paused, 1.0, 9.0);
            (earlier.ask)(&mut s);
            playbar::toggle_pause(&mut s);
            assert_eq!(s.playbar.now.as_ref().unwrap().status, Status::Playing);
            assert!((earlier.asks)(&s), "{}", earlier.what);
        }
    }

    #[test]
    fn a_sound_that_comes_after_the_parts_closed_or_changed_does_not_play() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert!(!plays_after(&["part-play2"], |rt| click(rt, "parts-back")), "back");
        let again = |rt: &mut Runtime<AppState>| {
            click(rt, "parts-back");
            click(rt, "parts1");
            let id = request(rt, "parts.open");
            answer(rt, id, with_segments(json!([{ "original": "One." }, { "original": "Two." }])));
        };
        assert!(!plays_after(&["part-play2"], again), "open again");
        let other = |rt: &mut Runtime<AppState>| {
            let mut opened = with_segments(json!([{ "original": "Eins." }])).unwrap();
            (opened["path"], opened["sha256"]) = (json!("/o/b.wav"), json!("b2"));
            click(rt, "parts2");
            let id = request(rt, "parts.open");
            answer(rt, id, Ok(opened));
        };
        let mut rt = with_another_result();
        click(&mut rt, "part-play2");
        let id = request(&rt, "parts.play");
        other(&mut rt);
        let late = Made::new("other-result.wav");
        let sound = sound(&rt, id, &late);
        answer(&mut rt, id, Ok(sound));
        assert_eq!((opened(&rt).len(), marked(&rt)), (0, vec![]), "another result");
    }

    /// The parts of the first of two results are open.
    fn with_another_result() -> Runtime<AppState> {
        let mut rt = ready_with_two();
        click(&mut rt, "parts1");
        answer(&mut rt, 1, with_segments(json!([{ "original": "One." }, { "original": "Two." }])));
        rt
    }

    #[test]
    fn the_sound_of_the_parts_of_a_result_stops_as_the_user_deletes_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (card, stops) in [(1, true), (2, false)] {
            let mut rt = with_another_result();
            let _made = play(&mut rt, "part-play2", "result-deleted.wav");
            ask_to_delete(&mut rt, card);
            assert_eq!(status(&rt).is_none(), stops, "card {card} is deleted");
        }
        let mut rt = with_another_result();
        click(&mut rt, "part-play2");
        let play = request(&rt, "parts.play");
        let deletion = ask_to_delete(&mut rt, 1);
        let late = Made::new("deleted-result.wav");
        let sound = sound(&rt, play, &late);
        answer(&mut rt, play, Ok(sound));
        answer(&mut rt, deletion, Ok(json!({})));
        assert_eq!((opened(&rt).len(), rt.state.parts.is_open()), (0, false));
    }

    #[test]
    fn no_sound_comes_from_an_engine_that_ended() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let ended = |rt: &mut Runtime<AppState>| {
            shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
            rt.state.shell.toasts.clear();
        };
        assert!(!plays_after(&["part-play2"], ended));
    }

    #[test]
    fn a_sound_goes_on_when_the_parts_close_and_open_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = with_another_result();
        let _made = play(&mut rt, "part-play2", "goes-on.wav");
        click(&mut rt, "parts-back");
        assert_eq!(status(&rt), Some(Status::Playing));
        click(&mut rt, "parts1");
        let id = request(&rt, "parts.open");
        answer(&mut rt, id, with_segments(json!([{ "original": "One." }, { "original": "Two." }])));
        rest(&mut rt, 0.0);
        assert_eq!((marked(&rt), pauses(&rt)), (vec![2], vec![2]));
    }

    #[test]
    fn the_part_that_plays_is_marked_after_the_data_folder_moved() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let data = Data::new("parts-play-moved");
        let mut rt = on_disk(&data);
        let _made = play(&mut rt, "part-play2", "moved.wav");
        let to = FullPath::full(std::env::temp_dir().join("parts-play-moved-to")).unwrap();
        parts::moved(&mut rt.state, &data.0, &to);
        rest(&mut rt, 0.0);
        assert_eq!((marked(&rt), pauses(&rt)), (vec![2], vec![2]));
    }

    #[test]
    fn a_choice_does_not_stop_what_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let _made = play(&mut rt, "part-play2", "chosen-since.wav");
        click(&mut rt, "part-take-choose2-2");
        assert_eq!((status(&rt), marked(&rt), pauses(&rt)), (Some(Status::Playing), vec![2], vec![2]));
    }

    /// Every take that the engine was told of as played, with its part.
    fn played(rt: &Runtime<AppState>) -> Vec<(u64, u64)> {
        let notes = asked(&rt.state).into_iter().filter(|(method, _)| *method == "parts.note");
        let told = notes.filter_map(|(_, note)| {
            let take = note.get("played")?.as_u64()?;
            assert_eq!(note, &json!({ "path": "/o/a.wav", "sha256": "a1", "part": note["part"], "played": take }));
            Some((note["part"].as_u64()?, take))
        });
        told.collect()
    }

    /// The takes of the open second part that are marked as new.
    fn new_ones(rt: &Runtime<AppState>) -> Vec<u32> {
        (1..=3).filter(|take| drawn(rt, &format!("part-take-new2-{take}")).is_some()).collect()
    }

    #[test]
    fn a_take_is_not_new_anymore_once_it_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["part-take-play2-2", "part-play2"] {
            let mut rt = second_open(2);
            let _made = play(&mut rt, key, "played.wav");
            assert_eq!((new_ones(&rt), played(&rt)), (vec![2], vec![]), "{key}: no sound of it yet");
            at(&mut rt, 0.1);
            assert_eq!((new_ones(&rt), played(&rt)), (vec![], vec![(2, 2)]), "{key}");
            at(&mut rt, 1.0);
            ends(&mut rt);
            click(&mut rt, key);
            at(&mut rt, 1.0);
            assert_eq!((status(&rt), played(&rt)), (Some(Status::Playing), vec![(2, 2)]), "{key}: once is enough");
        }
    }

    #[test]
    fn a_take_that_was_played_before_or_is_the_original_one_is_not_told_of() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let _made = play(&mut rt, "parts-play", "played-before.wav");
        for pos_s in [0.1, 2.6, 5.1, 6.0] {
            at(&mut rt, pos_s);
        }
        assert_eq!((new_ones(&rt), played(&rt)), (vec![2], vec![]));
    }

    #[test]
    fn a_take_in_a_run_counts_as_played_when_the_run_reaches_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = play(&mut rt, "parts-play", "played-in-a-run.wav");
        for (pos_s, new) in [(0.5, vec![2]), (2.4, vec![2]), (2.6, vec![]), (5.5, vec![])] {
            at(&mut rt, pos_s);
            assert_eq!(new_ones(&rt), new, "at {pos_s} s");
        }
        assert_eq!(played(&rt), [(2, 2)]);
    }

    /// A run in which the second part has a new take, from 2.5 s to 4.5 s. The player has come to 1 s.
    fn before_a_new_take(name: &str) -> (Runtime<AppState>, Made) {
        let mut rt = second_open(2);
        let made = play(&mut rt, "parts-play", name);
        at(&mut rt, 1.0);
        (rt, made)
    }

    #[test]
    fn dragging_the_seek_bar_over_a_take_does_not_count_as_playing_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (to, goes_on_at, counts) in [
            (Some(6.0), 6.2, false),
            (Some(4.6), 4.7, false),
            (Some(2.0), 2.4, false),
            (Some(3.0), 3.1, true),
            (Some(2.0), 2.6, true),
            (None, 1.1, false),
        ] {
            let (mut rt, _made) = before_a_new_take("dragged-over.wav");
            for over in [2.6, 3.0, 4.4, 6.0] {
                playbar::scrub(&mut rt.state, Some(over), false);
                rest(&mut rt, 0.0);
            }
            playbar::scrub(&mut rt.state, to, true);
            rest(&mut rt, 0.0);
            assert_eq!((status(&rt), played(&rt)), (Some(Status::Playing), vec![]), "let go at {to:?}");
            at(&mut rt, goes_on_at);
            assert_eq!(played(&rt), if counts { vec![(2, 2)] } else { vec![] }, "from {to:?} to {goes_on_at}");
        }
    }

    #[test]
    fn a_press_on_the_seek_bar_does_not_play_what_it_leaps_over() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("pressed-over.wav");
        playbar::scrub(&mut rt.state, Some(6.0), true);
        rest(&mut rt, 0.0);
        at(&mut rt, 6.1);
        playbar::scrub(&mut rt.state, Some(0.5), true);
        rest(&mut rt, 0.0);
        at(&mut rt, 0.6);
        assert_eq!(played(&rt), []);
        at(&mut rt, 2.6);
        assert_eq!(played(&rt), [(2, 2)]);
    }

    #[test]
    fn a_pause_in_a_take_does_not_count_as_playing_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("paused-in-it.wav");
        click(&mut rt, "parts-play");
        playbar::scrub(&mut rt.state, Some(3.0), false);
        playbar::scrub(&mut rt.state, Some(3.0), true);
        rest(&mut rt, 5.0);
        assert_eq!((status(&rt), marked(&rt), played(&rt)), (Some(Status::Paused), vec![2], vec![]));
        click(&mut rt, "parts-play");
        assert_eq!((status(&rt), played(&rt)), (Some(Status::Playing), vec![]));
        at(&mut rt, 3.1);
        assert_eq!(played(&rt), [(2, 2)]);
    }

    /// As [`play`], with the app's own player: [`hears`] stands in for its output. A part lasts as long as [`sound`] says.
    fn plays_for_real(rt: &mut Runtime<AppState>, key: &str, name: &str) -> Made {
        (rt.state.player, rt.state.playbar.opened) = (Some(Player::silent()), None);
        let made = Made::new(name);
        click(rt, key);
        let parts = asked_for(rt).last().unwrap().len() as f32;
        // The engine rounds its times to a millisecond.
        let samples = 0..((parts * 2.5 - 0.5) * 48_000.0) as usize - 10;
        let hum = |at: usize| (at as f32 * 0.021).sin() * (at as f32 * 0.0047).cos() * 0.5;
        write_wav(&FullPath::full(&made.0).unwrap(), &samples.map(hum).collect::<Vec<_>>(), 48_000).unwrap();
        answer_with(rt, &made);
        assert_eq!(status(rt), Some(Status::Playing));
        made
    }

    fn hears(rt: &Runtime<AppState>, seconds: f32) {
        rt.state.player.as_ref().unwrap().hear(seconds);
    }

    /// Where the player is.
    fn place(rt: &Runtime<AppState>) -> f32 {
        rt.state.player.as_ref().unwrap().position_s()
    }

    fn drags(rt: &mut Runtime<AppState>, to: Option<f32>, done: bool) {
        shell::with_files(&mut rt.state, |s| playbar::scrub(s, to, done));
    }

    #[test]
    fn what_played_since_the_last_look_counts_whatever_ends_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type End = fn(&mut Runtime<AppState>);
        let ends: [(&str, End); 7] = [
            ("a pause", |rt| playbar::toggle_pause(&mut rt.state)),
            ("a press on the seek bar", |rt| drags(rt, Some(6.0), true)),
            ("a drag", |rt| {
                drags(rt, Some(5.0), false);
                drags(rt, Some(6.0), true);
            }),
            ("the end of the player", |rt| playbar::close(&mut rt.state)),
            ("the deletion of another take in it", |rt| {
                let of = rt.state.parts.named().unwrap();
                super::before_deletion(&mut rt.state, &of, (1, 1));
            }),
            ("another sound", |rt| {
                let other = Made::new("ends-a-run.wav");
                write_wav(&FullPath::full(&other.0).unwrap(), &[0.0; 4800], 48_000).unwrap();
                playbar::play(&mut rt.state, &other.0, "", "", playbar::Source::Speak).unwrap();
            }),
            ("another part", |rt| {
                plays_for_real_again(rt, "part-play3");
            }),
        ];
        for (what, end) in ends {
            for (until_s, counts) in [(2.45, false), (2.55, true)] {
                let mut rt = second_open(2);
                let _made = plays_for_real(&mut rt, "parts-play", "ends-a-stretch.wav");
                hears(&rt, 2.3);
                rest(&mut rt, 0.0);
                hears(&rt, until_s - 2.3);
                end(&mut rt);
                rest(&mut rt, 0.0);
                assert_eq!(played(&rt), if counts { vec![(2, 2)] } else { vec![] }, "{what} at {until_s} s");
            }
        }
    }

    /// With the player that is there.
    fn plays_for_real_again(rt: &mut Runtime<AppState>, key: &str) {
        let made = Made::new("another-real-one.wav");
        write_wav(&FullPath::full(&made.0).unwrap(), &[0.0; 4800], 48_000).unwrap();
        click(rt, key);
        answer_with(rt, &made);
        assert_eq!(rt.state.playbar.now.as_ref().unwrap().path, made.0);
    }

    #[test]
    fn a_canceled_drag_changes_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for paused in [false, true] {
            let mut rt = second_open(2);
            let _made = plays_for_real(&mut rt, "parts-play", "canceled-drag.wav");
            drags(&mut rt, Some(6.0), true);
            hears(&rt, 0.1);
            if paused {
                playbar::toggle_pause(&mut rt.state);
            }
            let (before, heard) = (status(&rt), place(&rt));
            for over in [4.0, 3.0, 1.0] {
                drags(&mut rt, Some(over), false);
                rest(&mut rt, 0.0);
            }
            drags(&mut rt, None, true);
            let now = rt.state.playbar.now.as_ref().unwrap();
            assert!(heard > 6.05 && (now.pos_s - heard).abs() < 0.01, "{} and {heard}", now.pos_s);
            assert_eq!((status(&rt), place(&rt)), (before, heard));
            hears(&rt, 0.1);
            rest(&mut rt, 0.0);
            assert_eq!((played(&rt), marked(&rt)), (vec![], vec![3]), "paused: {paused}");
        }
    }

    /// The last one of three parts has a new take, from 5 s to 7 s of a run.
    fn new_at_the_end() -> Runtime<AppState> {
        let mut rt = ready();
        click(&mut rt, "parts1");
        let take = json!({ "take": 2, "text": "Tres.", "licence": null, "played": false });
        answer(&mut rt, 1, with_state(json!([{ "part": 3, "takes": [take], "chosen": 2 }])));
        rt
    }

    #[test]
    fn what_played_before_loop_began_the_run_again_counts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (from_s, counts) in [(6.98, true), (7.0, false)] {
            let mut rt = new_at_the_end();
            playbar::set_loop(&mut rt.state, true);
            let _made = plays_for_real(&mut rt, "parts-play", "round-the-loop.wav");
            playbar::set_loop(&mut rt.state, true);
            drags(&mut rt, Some(from_s), true);
            hears(&rt, 0.1);
            assert!(place(&rt) < 0.2, "it began again: {}", place(&rt));
            playbar::close(&mut rt.state);
            rest(&mut rt, 0.0);
            assert_eq!(played(&rt), if counts { vec![(3, 2)] } else { vec![] }, "from {from_s} s");
        }
    }

    #[test]
    fn a_take_counts_in_the_round_in_which_it_plays() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = plays_for_real(&mut rt, "parts-play", "next-round.wav");
        playbar::set_loop(&mut rt.state, true);
        drags(&mut rt, Some(6.9), true);
        for (seconds, new) in [(0.2, vec![2]), (2.2, vec![2]), (0.3, vec![])] {
            hears(&rt, seconds);
            rest(&mut rt, 0.0);
            assert_eq!(new_ones(&rt), new, "at {} s", place(&rt));
        }
    }

    /// The player goes back by some milliseconds then.
    #[test]
    fn another_speed_is_no_new_round() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = plays_for_real(&mut rt, "parts-play", "other-speeds.wav");
        let mut went_back = false;
        for turn in 0..60 {
            playbar::set_speed(&mut rt.state, if turn % 2 == 0 { 2.0 } else { 1.0 });
            for _ in 0..4 {
                let before = place(&rt);
                hears(&rt, 0.005);
                went_back |= place(&rt) < before;
                super::settle(&mut rt.state);
            }
        }
        rest(&mut rt, 0.0);
        assert!(went_back && place(&rt) < 2.4, "{went_back}, {}", place(&rt));
        assert_eq!(played(&rt), []);
    }

    #[test]
    fn a_run_goes_on_after_a_pause_where_it_was() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = plays_for_real(&mut rt, "parts-play", "goes-on-for-real.wav");
        hears(&rt, 1.0);
        playbar::toggle_pause(&mut rt.state);
        let paused_at = place(&rt);
        hears(&rt, 1.0);
        assert_eq!((status(&rt), place(&rt)), (Some(Status::Paused), paused_at));
        shell::with_files(&mut rt.state, playbar::toggle_pause);
        assert_eq!((status(&rt), place(&rt)), (Some(Status::Playing), paused_at));
        for (seconds, tells) in [(0.1, vec![]), (1.6, vec![(2, 2)])] {
            hears(&rt, seconds);
            rest(&mut rt, 0.0);
            assert_eq!(played(&rt), tells, "at {} s", place(&rt));
        }
    }

    #[test]
    fn a_run_that_plays_again_after_its_end_counts_only_what_it_reaches() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = plays_for_real(&mut rt, "parts-play", "again-for-real.wav");
        drags(&mut rt, Some(6.0), true);
        hears(&rt, 1.5);
        ends(&mut rt);
        assert_eq!((status(&rt), played(&rt)), (Some(Status::Ended), vec![]));
        shell::with_files(&mut rt.state, playbar::toggle_pause);
        for (seconds, tells) in [(0.1, vec![]), (2.6, vec![(2, 2)])] {
            hears(&rt, seconds);
            rest(&mut rt, 0.0);
            assert_eq!(played(&rt), tells, "at {} s", place(&rt));
        }
    }

    #[test]
    fn a_stale_output_that_is_opened_again_plays_nothing_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("stale-output.wav");
        playbar::restarts(&mut rt.state);
        rest(&mut rt, 0.0);
        at(&mut rt, 1.1);
        assert_eq!((played(&rt), marked(&rt)), (vec![], vec![1]));
        at(&mut rt, 2.6);
        assert_eq!(played(&rt), [(2, 2)]);
    }

    #[test]
    fn a_stale_output_that_is_opened_again_leaves_what_is_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, run) = before_a_new_take("stale-beside-a-press.wav");
        click(&mut rt, "part-play3");
        playbar::restarts(&mut rt.state);
        let part = Made::new("pressed-before-stale.wav");
        answer_with(&mut rt, &part);
        assert_eq!(opened(&rt), names(&[&run.0, &run.0, &part.0]));
    }

    /// The new output has nothing to play when the file could not be opened again.
    #[test]
    fn an_output_without_the_run_plays_nothing_of_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = plays_for_real(&mut rt, "parts-play", "lost-output.wav");
        hears(&rt, 1.0);
        rest(&mut rt, 0.0);
        rt.state.player = Some(Player::silent());
        rest(&mut rt, 0.0);
        playbar::close(&mut rt.state);
        rest(&mut rt, 0.0);
        assert_eq!(played(&rt), []);
    }

    /// The window can sleep longer than a take lasts.
    #[test]
    fn a_take_that_played_while_nothing_was_drawn_counts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("slept.wav");
        at(&mut rt, 6.0);
        assert_eq!(played(&rt), [(2, 2)]);
        let mut rt = second_open(2);
        let _made = play(&mut rt, "part-play2", "short.wav");
        ends(&mut rt);
        assert_eq!(played(&rt), [(2, 2)]);
    }

    #[test]
    fn a_take_counts_as_played_while_the_parts_are_closed_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("closed-parts.wav");
        click(&mut rt, "parts-back");
        at(&mut rt, 2.6);
        assert_eq!(played(&rt), [(2, 2)]);
    }

    /// The engine read the takes for its answer before it heard that one was played.
    #[test]
    fn an_older_answer_does_not_make_a_played_take_new_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (asked_first, note_is_answered) in [(true, false), (true, true), (false, false)] {
            let (mut rt, _made) = before_a_new_take("older-answer.wav");
            click(&mut rt, "parts-back");
            if !asked_first {
                at(&mut rt, 2.6);
            }
            click(&mut rt, "parts1");
            let opening = request(&rt, "parts.open");
            if asked_first {
                at(&mut rt, 2.6);
            }
            if note_is_answered {
                let note = request(&rt, "parts.note");
                answer(&mut rt, note, Ok(json!({})));
            }
            let take = json!({ "take": 2, "text": "Dos.", "licence": null, "played": false });
            answer(&mut rt, opening, with_state(json!([{ "part": 2, "takes": [take], "chosen": 2 }])));
            click(&mut rt, "part-open2");
            assert!(drawn(&rt, "part-take-name2-2").is_some());
            assert_eq!(new_ones(&rt), Vec::<u32>::new(), "asked first: {asked_first}, answered: {note_is_answered}");
        }
    }

    #[test]
    fn the_window_looks_often_only_until_a_new_take_has_begun() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(2);
        let _made = play(&mut rt, "part-play2", "looks-often.wav");
        let due = |rt: &mut Runtime<AppState>| {
            let (changed, due) = super::settle(&mut rt.state);
            (changed, due.map(|due| ((due - rt.state.shell.now) * 100.0).round() / 100.0))
        };
        assert_eq!(due(&mut rt), (false, Some(0.03)));
        rt.state.playbar.now.as_mut().unwrap().pos_s = 0.02;
        assert_eq!(due(&mut rt), (true, Some(9.98)), "the mark goes, and nothing else is to come");
        assert_eq!(due(&mut rt), (false, Some(9.98)));
    }

    #[test]
    fn a_take_that_loop_repeats_counts_once() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let (mut rt, _made) = before_a_new_take("looped-once.wav");
        for pos_s in [2.6, 6.0, 0.1, 2.7, 6.0] {
            at(&mut rt, pos_s);
        }
        assert_eq!(played(&rt), [(2, 2)]);
    }

    /// A text of the queue is being made and has sound to play. The user asked for the parts before that.
    fn asked_before_a_text_was_made() -> Runtime<AppState> {
        let mut rt = second_open(3);
        queue::add(&mut rt.state, new("Hello."));
        begin(&mut rt.state, "job-1");
        click(&mut rt, "parts-play");
        a_piece_is_made(&mut rt, "first");
        rt
    }

    fn a_piece_is_made(rt: &mut Runtime<AppState>, path: &str) {
        let data = json!({ "path": path, "duration_s": 10.0, "segments": 3, "rtf": 0.1 });
        let made = Event { event: "tts.chunk".into(), job: Some("job-1".into()), data };
        shell::engine_says(&mut rt.state, &EngineMsg::Event(made));
        rest(rt, 0.0);
    }

    fn names(files: &[&std::path::Path]) -> Vec<std::path::PathBuf> {
        files.iter().map(|file| file.to_path_buf()).collect()
    }

    #[test]
    fn a_text_that_is_being_made_waits_for_the_parts_and_plays_after_them() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = asked_before_a_text_was_made();
        assert_eq!(opened(&rt), names(&[]), "while the sound of the parts is on its way");
        let run = Made::new("before-the-text.wav");
        answer_with(&mut rt, &run);
        a_piece_is_made(&mut rt, "second");
        assert_eq!(opened(&rt), names(&[&run.0]), "while the parts play");
        ends(&mut rt);
        assert_eq!(opened(&rt), names(&[&run.0, "first".as_ref(), "second".as_ref()]));
    }

    #[test]
    fn a_text_that_is_being_made_plays_when_the_parts_do_not() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Then = fn(&mut Runtime<AppState>);
        let ways: [(&str, Then); 4] = [
            ("the engine could not make the sound", |_| {}),
            ("a second press", |rt| click(rt, "parts-play")),
            ("another choice", |rt| click(rt, "part-take-choose2-2")),
            ("back", |rt| click(rt, "parts-back")),
        ];
        for (way, then) in ways {
            let mut rt = asked_before_a_text_was_made();
            then(&mut rt);
            assert_eq!(opened(&rt), names(&[]), "{way}: until the engine answers");
            let id = request(&rt, "parts.play");
            answer(&mut rt, id, Err(EngineError::new("internal", "The disk is full.")));
            assert_eq!(opened(&rt), names(&["first".as_ref()]), "{way}");
        }
    }

    #[test]
    fn nothing_starts_when_the_sound_from_before_ends_while_that_of_the_parts_is_on_its_way() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        let before = play(&mut rt, "part-play1", "ends-meanwhile.wav");
        let item = Made::new("item-meanwhile.wav");
        has_a_finished_item(&mut rt, &item, Some(&item));
        click(&mut rt, "parts-play");
        ends(&mut rt);
        assert_eq!(opened(&rt), names(&[&before.0]));
        let run = Made::new("run-meanwhile.wav");
        answer_with(&mut rt, &run);
        ends(&mut rt);
        assert_eq!(opened(&rt), names(&[&before.0, &run.0, &item.0]));
    }

    /// The user asked for one part and then for another one, and took that back.
    fn two_are_on_their_way(item: &Made) -> (Runtime<AppState>, [u64; 2]) {
        let mut rt = second_open(3);
        has_a_finished_item(&mut rt, item, Some(item));
        let ids = ["part-play1", "part-play3"].map(|key| {
            click(&mut rt, key);
            request(&rt, "parts.play")
        });
        click(&mut rt, "part-play3");
        (rt, ids)
    }

    #[test]
    fn the_queue_waits_for_every_sound_that_was_asked_for() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for turned in [false, true] {
            let item = Made::new("after-two-answers.wav");
            let (mut rt, mut ids) = two_are_on_their_way(&item);
            if turned {
                ids.reverse();
            }
            let late = Made::new("of-two-answers.wav");
            for (id, playing) in ids.into_iter().zip([names(&[]), names(&[&item.0])]) {
                let sound = sound(&rt, id, &late);
                answer(&mut rt, id, Ok(sound));
                assert_eq!(opened(&rt), playing, "the later one first: {turned}");
            }
        }
    }

    #[test]
    fn the_queue_does_not_wait_for_an_engine_that_ended() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let item = Made::new("after-the-engine.wav");
        let (mut rt, _) = two_are_on_their_way(&item);
        shell::engine_says(&mut rt.state, &EngineMsg::Exited { code: Some(1), stderr_tail: String::new() });
        assert_eq!(opened(&rt), names(&[&item.0]));
    }

    /// The queue has a finished item that was not played.
    fn has_a_finished_item(rt: &mut Runtime<AppState>, saved: &Made, play: Option<&Made>) {
        let play = play.map(|made| made.0.clone());
        rt.state.queue.load(file(vec![Item { path: Some(saved.0.clone()), play, ..item(1, Done) }]));
        rt.state.queue.cursor = None;
    }

    #[test]
    fn an_item_that_the_queue_asked_for_itself_waits_for_the_parts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for item_first in [false, true] {
            let mut rt = second_open(3);
            let (saved, wav, run) = (Made::new("own.mp3"), Made::new("own.wav"), Made::new("own-run.wav"));
            has_a_finished_item(&mut rt, &saved, None);
            listen::advance(&mut rt.state);
            let asked_by_itself = request(&rt, "outputs.play");
            click(&mut rt, "parts-play");
            let comes = |rt: &mut Runtime<AppState>| {
                answer(rt, asked_by_itself, Ok(json!({ "path_play": wav.0, "duration_s": 1.0 })));
            };
            if item_first {
                comes(&mut rt);
            }
            answer_with(&mut rt, &run);
            if !item_first {
                comes(&mut rt);
            }
            assert_eq!(opened(&rt), names(&[&run.0]), "its answer comes first: {item_first}");
            ends(&mut rt);
            let id = request(&rt, "outputs.play");
            answer(&mut rt, id, Ok(json!({ "path_play": wav.0, "duration_s": 1.0 })));
            assert_eq!(opened(&rt), names(&[&run.0, &wav.0]), "after the run");
        }
    }

    #[test]
    fn the_queue_goes_on_after_the_parts_although_the_player_was_closed_before() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = second_open(3);
        playbar::close(&mut rt.state);
        let item = Made::new("item-after-close.wav");
        has_a_finished_item(&mut rt, &item, Some(&item));
        let run = play(&mut rt, "parts-play", "run-after-close.wav");
        ends(&mut rt);
        assert_eq!(opened(&rt), names(&[&run.0, &item.0]));
    }

    /// Then the user wants no sound that the queue chooses.
    #[test]
    fn nothing_plays_after_a_run_that_the_user_paused() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = asked_before_a_text_was_made();
        let run = Made::new("paused-run.wav");
        answer_with(&mut rt, &run);
        click(&mut rt, "parts-play");
        a_piece_is_made(&mut rt, "second");
        assert_eq!((opened(&rt), status(&rt)), (names(&[&run.0]), Some(Status::Paused)));
    }
}
