use super::model::{Kind, SHORTEST_VOICE_S};
use super::view::{RULER, WHEEL_KEY, job_key, mark_step, row_key};
use super::*;
use crate::ui::parts;
use crate::ui::queue::{self, listen};
use rune::runtime::{Env, Runtime};
use serde_json::json;

fn opened(has_video: bool) -> AppState {
    let mut s = AppState::default();
    s.shell.asked = Some(Vec::new());
    open_two_tracks(&mut s, has_video);
    s
}

fn open_two_tracks(s: &mut AppState, has_video: bool) {
    let track = |kind: &str, number: Option<u32>, file: &str| {
        json!({"track": kind, "number": number, "file": file, "path": format!("/p/{file}"),
               "peaks": "/p/none.peaks", "duration_s": 60.0})
    };
    let made = json!({
        "id": "0123456789ab", "folder": "/p", "duration_s": 60.0, "has_video": has_video,
        "tracks": [track("speaker", Some(1), "speaker-1.flac"), track("music", None, "music.flac")],
    });
    redub::open_for_test(s, "/a/interview.mp4");
    open(s, Project::new(serde_json::from_value(made).unwrap(), false));
}

fn spans(s: &AppState, track: usize) -> Vec<(f64, f64, f64)> {
    let p = s.redub.editor.project.as_ref().unwrap();
    p.tracks[track].clips.iter().map(|c| (c.start, c.offset, c.length)).collect()
}

fn part(track: &str, from: f64, to: f64) -> Option<Picked> {
    Some(Picked::Part(Part { spot: Some(Spot::lane(track)), from, to }))
}

fn rows(s: &AppState, track: usize) -> Vec<(&str, f64, f64)> {
    let rows = &s.redub.editor.tracks()[track].rows;
    rows.iter().flat_map(|r| r.clips.iter().map(|c| (r.name.as_str(), c.start, c.length))).collect()
}

fn answer(s: &mut AppState, id: u64, result: Result<serde_json::Value, EngineError>) {
    on_engine(s, &EngineMsg::Response { id, result });
}

fn asked(s: &AppState) -> &[(String, serde_json::Value)] {
    s.shell.asked.as_deref().unwrap()
}

/// Studio with a mix the player can open, while the queue makes a text.
fn beside_the_queue(mix: &str) -> AppState {
    let mut s = listen::tests::app();
    queue::add(&mut s, listen::tests::new("a text"));
    listen::tests::begin(&mut s, "text");
    open_two_tracks(&mut s, false);
    let edit = s.redub.editor.project.as_ref().unwrap().edit();
    editor(&mut s).preview = Some(Preview { what: Heard::Mix, edit, path: mix.into(), from: 0.0 });
    s
}

fn heard(s: &AppState) -> Option<(&Path, playbar::Status)> {
    s.playbar.now.as_ref().map(|n| (n.path.as_path(), n.status))
}

#[test]
fn a_queued_text_that_is_made_leaves_the_mix_in_the_player() {
    let (mix, text) = ("/p/mix.wav", listen::tests::Made::new("beside-studio.wav"));
    let mut s = beside_the_queue(mix);
    toggle_play(&mut s);
    listen::tests::finish(&mut s, "text", &text);
    assert_eq!(heard(&s), Some((Path::new(mix), playbar::Status::Playing)));
    toggle_play(&mut s);
    listen::advance(&mut s);
    assert_eq!(heard(&s), Some((Path::new(mix), playbar::Status::Paused)));
    change(&mut s, |tracks| tracks.truncate(1));
    listen::advance(&mut s);
    assert_eq!(heard(&s), None, "a change after a pause starts nothing");
    toggle_play(&mut s);
    listen::advance(&mut s);
    assert_eq!(heard(&s), None, "the mix with the change is on its way");
    let req = s.redub.editor.asked.as_ref().unwrap().req;
    answer(&mut s, req, Ok(json!({ "path": "/p/changed.wav", "duration_s": 60.0 })));
    listen::advance(&mut s);
    assert_eq!(heard(&s), Some((Path::new("/p/changed.wav"), playbar::Status::Playing)));
    s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
    listen::on_ended(&mut s);
    assert_eq!(heard(&s), Some((text.0.as_path(), playbar::Status::Playing)), "its turn is after the mix");
}

#[test]
fn a_mix_that_does_not_come_gives_the_player_to_the_queue() {
    let text = listen::tests::Made::new("no-mix.wav");
    let mut s = beside_the_queue("/p/mix.wav");
    change(&mut s, |tracks| tracks.truncate(1));
    toggle_play(&mut s);
    listen::tests::finish(&mut s, "text", &text);
    assert_eq!(heard(&s), None);
    let id = s.redub.editor.asked.as_ref().unwrap().req;
    let failed = Err(EngineError::new("internal", "No mix."));
    shell::engine_says(&mut s, &EngineMsg::Response { id, result: failed });
    assert_eq!(heard(&s), Some((text.0.as_path(), playbar::Status::Playing)));
}

#[test]
fn a_press_on_the_mix_takes_the_sound_of_parts_back() {
    let mut s = beside_the_queue("/p/mix.wav");
    change(&mut s, |tracks| tracks.truncate(1));
    parts::asks_to_play(&mut s);
    toggle_play(&mut s);
    assert!(fetching_mix(&s) && !parts::is_to_play(&s));
}

/// The mix that plays is made again after a change of it, and the user presses a part of a result meanwhile.
#[test]
fn a_mix_that_comes_after_the_parts_were_pressed_does_not_play_and_leaves_them_to_play() {
    let mut s = beside_the_queue("/p/mix.wav");
    toggle_play(&mut s);
    change(&mut s, |tracks| tracks.truncate(1));
    assert!(fetching_mix(&s));
    playbar::forget_pressed(&mut s);
    parts::asks_to_play(&mut s);
    let id = s.redub.editor.asked.as_ref().unwrap().req;
    let made = Ok(json!({ "path": "/p/changed.wav", "duration_s": 60.0 }));
    shell::engine_says(&mut s, &EngineMsg::Response { id, result: made });
    assert_eq!(heard(&s), None);
    assert!(parts::is_to_play(&s));
    assert!(s.redub.editor.fresh().is_some(), "a press on the mix plays it at once then");
}

#[test]
fn a_deleted_part_leaves_the_rest_in_place_and_comes_back() {
    let mut s = opened(false);
    editor(&mut s).picked = part("speaker1", 10.0, 20.0);
    delete_picked(&mut s);
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 10.0), (20.0, 20.0, 40.0)]);
    assert_eq!(spans(&s, 1), [(0.0, 0.0, 60.0)]);
    editor(&mut s).picked = part("speaker1", 5.0, 30.0);
    delete_picked(&mut s);
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 5.0), (30.0, 30.0, 30.0)]);
    undo(&mut s);
    undo(&mut s);
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 60.0)]);
    assert!(s.redub.editor.undo.is_empty());
}

#[test]
fn a_mix_of_an_edit_that_changed_meanwhile_is_made_again() {
    let mut s = opened(false);
    toggle_play(&mut s);
    change(&mut s, |tracks| tracks[1].muted = true);
    answer(&mut s, 1, Ok(json!({"path": "/p/preview-1.wav", "duration_s": 60.0})));
    assert!(s.redub.editor.preview.is_none());
    let (method, params) = &asked(&s)[1];
    assert_eq!((method.as_str(), &params["tracks"][1]["muted"]), ("redub.tracks_preview", &json!(true)));
    assert_eq!(
        params["tracks"][0]["clips"],
        json!([{"file": "speaker-1.flac", "start_s": 0.0, "offset_s": 0.0, "length_s": 60.0}])
    );
}

#[test]
fn a_project_the_engine_removed_is_closed() {
    let mut s = opened(false);
    toggle_play(&mut s);
    let mut gone = EngineError::new("not_found", "The tracks were removed.");
    gone.reason = Some("tracks_gone".into());
    answer(&mut s, 1, Err(gone));
    assert!(s.redub.editor.project.is_none());
    assert_eq!(s.shell.toasts.len(), 1);
}

fn window(s: AppState, size: (f32, f32)) -> Runtime<AppState> {
    let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
    let mut rt = Runtime::with_text(s, super::super::view, size, Env::new(true, 1.0), text);
    settled(&mut rt);
    rt
}

fn settled(rt: &mut Runtime<AppState>) {
    rt.frame(0.0);
    for _ in 0..40 {
        if !rt.frame(0.1) {
            break;
        }
    }
}

fn rects(rt: &Runtime<AppState>, prefix: &str) -> Vec<[f32; 4]> {
    let all = rt.elements();
    all.iter().filter(|e| e.key.as_deref().is_some_and(|k| k.starts_with(prefix))).map(|e| e.rect).collect()
}

#[test]
fn the_tracks_share_all_the_height_that_the_rows_leave() {
    for size in [(1040.0, 620.0), (1040.0, 700.0), (1320.0, 900.0), (1900.0, 1000.0), (2560.0, 1440.0)] {
        for count in [1, 2, 4, 6] {
            for plays in [false, true] {
                let case = format!("{size:?} {count} tracks, playing {plays}");
                let mut s = AppState::default();
                redub::scene_editor_many(&mut s, plays);
                editor(&mut s).project.as_mut().unwrap().tracks.truncate(count);
                let rt = window(s, size);
                let (list, lanes) = (rects(&rt, "ed-lanes")[0], rects(&rt, "ed-row-"));
                assert_eq!(lanes.len(), count, "{case}");
                assert!(lanes.iter().all(|r| (r[3] - lanes[0][3]).abs() < 1.1), "{case}: {lanes:?}");
                let last = *rects(&rt, "ed-track-").iter().rfind(|r| r[2] > 500.0).unwrap();
                let bottom = list[1] + list[3];
                let cut = lanes.iter().map(|r| (bottom - r[1]) / r[3]).find(|part| (0.4..0.6).contains(part));
                let fits = (last[1] + last[3] - bottom).abs() < 1.5;
                assert!(cut.is_some() || fits, "{case}: {lanes:?} in {list:?}");
                let add = rects(&rt, "ed-new-track")[0];
                let below = [rects(&rt, "result-card"), rects(&rt, TOOLBAR)].concat()[0];
                let gaps = (add[1] - bottom, below[1] - add[1] - add[3]);
                assert!(gaps.0 < 7.0 && gaps.1 < 15.0, "{case}: {gaps:?}");
            }
        }
    }
}

fn head_of(rt: &Runtime<AppState>) -> f64 {
    rt.state.redub.editor.head
}

#[test]
fn the_player_is_in_the_row_here_and_in_the_bar_elsewhere() {
    let bars = |rt: &Runtime<AppState>| (rects(rt, "ed-player").len(), rects(rt, "playbar-dock").len());
    for plays in [false, true] {
        let mut s = AppState::default();
        redub::scene_editor_many(&mut s, plays);
        let mut rt = window(s, (1040.0, 700.0));
        assert_eq!(bars(&rt), (1, 0));
        assert_eq!(rects(&rt, playbar::RAIL).len(), 1);
        rt.state.screen = crate::state::Screen::Speak;
        rt.invalidate();
        settled(&mut rt);
        assert_eq!(bars(&rt), (0, usize::from(plays)));
    }
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, false);
    let (status, from) = (playbar::Status::Playing, playbar::Source::Speak);
    playbar::scene_now(
        &mut s,
        "/tmp/take.wav",
        "A take".to_owned(),
        Said::key("playbar.speak_result"),
        from,
        status,
        5.0,
        14.0,
    );
    assert_eq!(bars(&window(s, (1040.0, 700.0))), (1, 1));
}

#[test]
fn the_player_row_looks_the_same_before_and_after_play() {
    let places = |plays: bool| {
        let mut s = AppState::default();
        redub::scene_editor_many(&mut s, plays);
        let rt = window(s, (1320.0, 900.0));
        ["ed-player", "pb-seek", "pb-volume", "pb-loop", "pb-speed", "ed-tools", "ed-lanes"]
            .map(|key| rects(&rt, key)[0])
    };
    assert_eq!(places(false), places(true));
}

fn press(rt: &mut Runtime<AppState>, key: &str) {
    let [left, top, w, h] = rects(rt, key)[0];
    let (x, y) = (left + w / 2.0, top + h / 2.0);
    rt.pointer_move(x, y);
    rt.pointer_down(x, y);
    rt.pointer_up(x, y);
    settled(rt);
}

#[test]
fn one_button_exports_shows_the_progress_and_cancels() {
    let sent = |rt: &Runtime<AppState>| asked(&rt.state).iter().map(|(m, p)| (m.clone(), p.clone())).next_back();
    for video in [false, true] {
        let mut s = AppState::default();
        redub::scene_editor_many(&mut s, false);
        s.shell.asked = Some(Vec::new());
        if video {
            demo_video(&mut s);
        }
        let mut rt = window(s, (1040.0, 700.0));
        press(&mut rt, "ed-export");
        if video {
            assert!(sent(&rt).is_none(), "a video asks what to make first");
            let (menu, button) = (rects(&rt, "ed-export-menu-panel")[0], rects(&rt, "ed-export")[0]);
            assert!(menu[1] + menu[3] <= button[1] + 1.0 && menu[1] > 0.0, "{menu:?} over {button:?}");
            assert!(rects(&rt, "export-video")[0][1] < rects(&rt, "export-audio")[0][1]);
            press(&mut rt, "export-video");
            assert!(rects(&rt, "ed-export-menu-panel").is_empty());
        }
        let (method, params) = sent(&rt).unwrap();
        let output = if video { "video" } else { "audio" };
        assert_eq!((method.as_str(), params["output"].as_str()), ("redub.tracks_export", Some(output)));
        press(&mut rt, "cancel-render");
        rt.update(|s, _| {
            let id = asked(s).len() as u64;
            redub::on_engine(s, &EngineMsg::Response { id, result: Ok(json!({ "job": "job1" })) });
        });
        assert_eq!(sent(&rt).unwrap().0, "redub.cancel");
    }
}

#[test]
fn the_seek_bar_and_the_playhead_move_each_other() {
    for plays in [false, true] {
        let mut s = AppState::default();
        redub::scene_editor_many(&mut s, plays);
        let mut rt = window(s, (1320.0, 900.0));
        for (key, part) in [(playbar::RAIL, 0.25), (RULER, 0.75)] {
            let [x, y, w, h] = rects(&rt, key)[0];
            rt.pointer_move(x + w * part, y + h / 2.0);
            rt.pointer_down(x + w * part, y + h / 2.0);
            rt.pointer_up(x + w * part, y + h / 2.0);
            settled(&mut rt);
            rt.update(|s, tx| {
                settle(s, tx);
            });
            let want = 161.0 * f64::from(part);
            assert!((head_of(&rt) - want).abs() < 1.5, "{key} {plays}: {}", head_of(&rt));
            if let Some(n) = &rt.state.playbar.now {
                // While it plays, the playhead runs on by the clock for up to a second after the last report.
                assert!((f64::from(n.pos_s) - head_of(&rt)).abs() < 1.1, "{key}: {}", n.pos_s);
            }
            let rail = rects(&rt, playbar::RAIL)[0];
            for knob in rects(&rt, "pb-knob-end") {
                assert!((knob[2] / rail[2] - part).abs() < 0.01, "{key}: {knob:?} on {rail:?}");
            }
        }
    }
}

#[test]
fn while_the_original_plays_the_playhead_stays_and_space_pauses_it() {
    let mut s = AppState::default();
    redub::scene_editor_original(&mut s);
    s.shell.asked = Some(Vec::new());
    let head = s.redub.editor.head;
    assert_eq!(other(&s), Some(t("redub.ab_original")));
    let mut rt = window(s, (1040.0, 700.0));
    assert_eq!(head_of(&rt), head);
    on_key(&mut rt.state, &KeyEvent { key: Key::Text(" ".into()), mods: Default::default() }, &Tx::default());
    assert_eq!(rt.state.playbar.now.as_ref().unwrap().status, playbar::Status::Paused);
    assert!(asked(&rt.state).is_empty());
    toggle_play(&mut rt.state);
    assert_eq!(asked(&rt.state)[0].0, "redub.tracks_preview");
}

#[test]
fn a_held_space_plays_or_pauses_the_edit_once() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let hold = |rt: &mut Runtime<AppState>| {
        let space = KeyEvent { key: Key::Text(" ".into()), mods: Default::default() };
        rt.on_key = Some(crate::ui::on_key);
        rt.key(space.clone());
        rt.frame(0.1);
        for _ in 0..5 {
            rt.repeat_key(space.clone());
            rt.frame(0.1);
        }
    };
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, false);
    s.shell.asked = Some(Vec::new());
    let mut rt = window(s, (1040.0, 700.0));
    hold(&mut rt);
    assert_eq!(asked(&rt.state).len(), 1);
    assert!(rt.state.redub.editor.asked.as_ref().is_some_and(|a| a.play));

    let mut s = AppState::default();
    redub::scene_editor_original(&mut s);
    let mut rt = window(s, (1040.0, 700.0));
    hold(&mut rt);
    assert_eq!(rt.state.playbar.now.as_ref().unwrap().status, playbar::Status::Paused);
}

#[test]
fn another_file_does_not_lose_the_edit_even_while_a_job_runs() {
    let folder = std::env::temp_dir().join(format!("mimvox-editor-swap-{}", std::process::id()));
    std::fs::create_dir_all(folder.join("project")).unwrap();
    let full = |name: &str| FullPath::full(folder.join(name)).unwrap();
    for name in ["first.wav", "second.wav"] {
        std::fs::write(folder.join(name), b"RIFF").unwrap();
    }
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, true);
    redub::set_file(&mut s, full("first.wav"));
    demo(&mut s);
    editor(&mut s).project.as_mut().unwrap().folder = folder.join("project");
    change(&mut s, |tracks| tracks.truncate(1));
    let edited = s.redub.editor.project.as_ref().unwrap().tracks.clone();
    playbar::scene_now(
        &mut s,
        DEMO_MIX,
        "first.wav".to_owned(),
        Said::key("redub.what_mix"),
        playbar::Source::Redub,
        playbar::Status::Playing,
        5.0,
        161.0,
    );

    redub::run_for_test(&mut s, true);
    let mut rt = window(s, (1320.0, 900.0));
    let area = rects(&rt, "file-card")[0];
    let at = Some((area[0] + area[2] / 2.0, area[1] + area[3] / 2.0));
    rt.drop_files(vec![folder.join("second.wav")], at);
    settled(&mut rt);
    assert!(rt.state.redub.editor.project.is_none() && rt.state.redub.busy());
    assert!(rt.state.playbar.now.is_none() && rt.state.shell.toasts.is_empty());
    redub::set_file(&mut rt.state, full("first.wav"));
    assert_eq!(rt.state.redub.editor.project.as_ref().unwrap().tracks, edited);

    redub::set_file(&mut rt.state, full("second.wav"));
    std::fs::write(folder.join("first.wav"), b"RIFF of another recording").unwrap();
    redub::set_file(&mut rt.state, full("first.wav"));
    assert!(rt.state.redub.editor.project.is_none(), "the tracks are not of this recording");
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn a_dragged_file_lights_the_track_under_it_or_the_place_to_open_it() {
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, false);
    let mut rt = window(s, (1320.0, 900.0));
    let middle = |r: [f32; 4]| Some((r[0] + r[2] / 2.0, r[1] + r[3] / 2.0));
    let sound = || vec![PathBuf::from("/tmp/bell.wav")];
    let (track, header) = (middle(rects(&rt, "ed-lane-music0")[0]), middle(rects(&rt, "ed-head-music0")[0]));
    let area = middle(rects(&rt, "file-card")[0]);
    for (at, start) in [(track, 80.5), (header, 0.0)] {
        rt.drag_files(sound(), at);
        settled(&mut rt);
        let (to, time) = rt.state.redub.editor.over.clone().unwrap();
        assert_eq!(to, To::Row("music0".into()));
        assert!((time.unwrap() - start).abs() < 0.5);
        assert_eq!(rects(&rt, "ed-drop-line").len(), 1);
        assert!(!rt.state.formats.over);
    }
    let free = rects(&rt, "ed-new-track")[0];
    rt.drag_files(sound(), middle(free));
    settled(&mut rt);
    assert_eq!(rt.state.redub.editor.over.as_ref().unwrap().0, To::NewTrack);
    rt.drag_files(sound(), area);
    settled(&mut rt);
    assert_eq!((rt.state.redub.editor.over.clone(), rt.state.formats.over), (None, true));
    rt.drag_files_leave();
    settled(&mut rt);
    assert_eq!((rt.state.redub.editor.over.clone(), rt.state.formats.over), (None, false));
}

#[test]
fn a_file_dropped_on_a_track_goes_to_that_track() {
    let folder = std::env::temp_dir().join(format!("mimvox-editor-drop-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let file = folder.join("bell.wav");
    std::fs::write(&file, b"RIFF").unwrap();
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, false);
    s.shell.asked = Some(Vec::new());
    let mut rt = window(s, (1320.0, 900.0));
    let lane = rects(&rt, "ed-lane-music0")[0];
    let at = Some((lane[0] + lane[2] / 2.0, lane[1] + lane[3] / 2.0));
    rt.drag_files(vec![file.clone()], at);
    settled(&mut rt);
    rt.drop_files(vec![file], at);
    settled(&mut rt);
    let (method, params) = asked(&rt.state).last().unwrap();
    assert_eq!(method, "redub.tracks_add");
    assert!(params["path"].as_str().unwrap().ends_with("bell.wav"));
    let adding = rt.state.redub.editor.adding.as_ref().unwrap();
    assert_eq!(adding.to, To::Row("music0".into()));
    let half = rt.state.redub.editor.project.as_ref().unwrap().total() / 2.0;
    assert!((adding.at - half).abs() < 0.5, "it starts where it is let go, not at the playhead: {}", adding.at);
    assert!(!rt.state.formats.over, "the window does not wait for the file anymore");
    assert!(rt.state.redub.editor.project.is_some(), "the window's own drop stays out of it");
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn the_file_chosen_in_the_dialog_is_added_and_closing_it_adds_nothing() {
    let folder = std::env::temp_dir().join(format!("mimvox-editor-pick-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let file = folder.join("bell.wav");
    std::fs::write(&file, b"RIFF").unwrap();
    let mut s = opened(false);
    for choice in [None, Some(file)] {
        assert!(asked(&s).is_empty());
        editor(&mut s).picking = true;
        chosen(&mut s, To::Row("speaker1".into()), None, choice);
        assert!(!s.redub.editor.picking);
    }
    assert_eq!(asked(&s)[0].0, "redub.tracks_add");
    assert_eq!(s.redub.editor.adding.as_ref().unwrap().to, To::Row("speaker1".into()));
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn a_quiet_track_is_drawn_as_tall_as_a_loud_one_but_silence_is_not() {
    let tallest = |loud: Vec<u8>| Peaks::new(loud).heights(0.0, 3.0).0;
    assert_eq!(tallest(vec![10, 250, 100]), 1.0);
    assert_eq!(tallest(vec![4, 40, 16]), 1.0);
    assert!(tallest(vec![0, 3, 1]) < 0.2);
}

#[test]
fn zooming_keeps_the_playhead_in_sight() {
    let mut s = opened(false);
    seek(&mut s, 45.0);
    zoom(&mut s, 0.5, None);
    assert_eq!(s.redub.editor.window(), (30.0, 30.0));
    zoom(&mut s, 0.5, None);
    assert_eq!(s.redub.editor.window(), (37.5, 15.0));
    zoom(&mut s, 8.0, None);
    assert_eq!(s.redub.editor.view, None);
}

#[test]
fn the_scale_keeps_its_marks_apart() {
    assert_eq!(mark_step(60.0, 700.0), 10.0);
    assert_eq!(mark_step(3600.0, 700.0), 600.0);
    assert_eq!(mark_step(2.0, 700.0), 1.0);
}

/// The engine has written the file that is being added.
fn added(s: &mut AppState, file: &str, length: f64) {
    let id = s.redub.editor.adding.as_ref().unwrap().req;
    let got = json!({"file": file, "path": format!("/p/{file}"), "peaks": "/p/none.peaks",
                     "duration_s": length, "name": format!("{file}.mp3")});
    answer(s, id, Ok(got));
}

fn add_file(s: &mut AppState, to: To, file: &str, length: f64, at: Option<f64>) {
    add(s, to, vec![FullPath::full(std::env::temp_dir().join("a.mp3")).unwrap()], at);
    added(s, file, length);
}

fn voice_file(file: &str, name: &str) -> TrackFile {
    let got = json!({"file": file, "path": format!("/p/{file}"), "peaks": "/p/none.peaks",
                     "duration_s": 1.0, "name": name});
    serde_json::from_value(got).unwrap()
}

/// The picked part or the whole lane gets another voice at once.
fn voiced(s: &mut AppState, track: &str, part: Option<(f64, f64)>, file: &str) -> bool {
    let toasts = s.shell.toasts.len();
    let order = s.redub.editor.order(&Spot::lane(track), part).unwrap();
    voice_made(s, "0123456789ab", &order, "pro".into(), voice_file(file, "Studio take"));
    s.shell.toasts.len() == toasts
}

#[test]
fn added_audio_goes_under_its_track_or_on_a_new_one_and_lengthens_a_recording_only() {
    for (has_video, total) in [(false, 75.0), (true, 60.0)] {
        for (to, tracks) in [(To::Row("music0".into()), 2), (To::NewTrack, 3)] {
            let mut s = opened(has_video);
            seek(&mut s, 50.0);
            add_file(&mut s, to.clone(), "own-1.flac", 25.0, None);
            assert_eq!(asked(&s)[0].0, "redub.tracks_add");
            assert_eq!(spans(&s, 1), [(0.0, 0.0, 60.0)], "the original is as it was");
            let p = s.redub.editor.project.as_ref().unwrap();
            assert_eq!((p.tracks.len(), p.total()), (tracks, total));
            if to == To::NewTrack {
                assert_eq!((p.tracks[2].kind, p.tracks[2].name()), (Kind::Own, "own-1.flac.mp3".into()));
                assert_eq!(spans(&s, 2), [(50.0, 0.0, 25.0)]);
            } else {
                assert_eq!(rows(&s, 1), [("own-1.flac.mp3", 50.0, 25.0)]);
                assert_eq!(p.edit()[1].clips.len(), 2, "both are heard");
            }
            assert!(s.redub.editor.reveal.is_some());
        }
    }
}

#[test]
fn every_change_is_undone_and_redone_and_a_new_one_ends_the_redo() {
    let mut s = opened(false);
    let tracks = |s: &AppState| s.redub.editor.tracks().to_vec();
    let mut steps = vec![tracks(&s)];
    let changes: [&dyn Fn(&mut AppState); 7] = [
        &|s| mute(s, "music0"),
        &|s| {
            editor(s).picked = part("speaker1", 10.0, 20.0);
            delete_picked(s);
        },
        &|s| add_file(s, To::Row("music0".into()), "own-1.flac", 5.0, Some(3.0)),
        &|s| add_file(s, To::NewTrack, "own-2.flac", 5.0, Some(4.0)),
        &|s| {
            let spot = Spot::row("music0", "own-1.flac");
            change(s, |tracks| model::clips_mut(tracks, &spot).unwrap()[0].start = 30.0);
        },
        &|s| assert!(voiced(s, "speaker1", Some((30.0, 40.0)), "voice-1.flac")),
        &|s| remove_track(s, "speaker1"),
    ];
    for f in changes {
        f(&mut s);
        steps.push(tracks(&s));
        assert_ne!(steps[steps.len() - 1], steps[steps.len() - 2]);
    }
    let press = |s: &mut AppState, key: &str, shift: bool| {
        let mods = rune::Mods { shift, ..Default::default() };
        let key = Key::Command(key.chars().next().unwrap());
        assert!(on_key(s, &KeyEvent { key, mods }, &Tx::default()));
    };
    redub::studio_for_test(&mut s);
    for step in steps.iter().rev().skip(1) {
        press(&mut s, "z", false);
        assert_eq!(&tracks(&s), step);
    }
    for step in &steps[1..] {
        press(&mut s, "z", true);
        assert_eq!(&tracks(&s), step);
    }
    press(&mut s, "z", false);
    mute(&mut s, "music0");
    assert!(s.redub.editor.redo.is_empty());
}

#[test]
fn one_track_is_played_alone_also_when_it_is_muted() {
    let mut s = opened(false);
    add_file(&mut s, To::Row("music0".into()), "own-1.flac", 5.0, Some(3.0));
    mute(&mut s, "music0");
    let (before, steps) = (s.redub.editor.tracks().to_vec(), s.redub.editor.undo.len());
    let sent = |s: &AppState| {
        let (method, params) = asked(s).last().unwrap();
        assert_eq!(method, "redub.tracks_preview");
        let tracks = params["tracks"].as_array().unwrap().clone();
        let files = |t: &serde_json::Value| -> Vec<String> {
            t["clips"].as_array().unwrap().iter().map(|c| c["file"].as_str().unwrap().to_owned()).collect()
        };
        tracks.iter().map(|t| (t["muted"].as_bool().unwrap(), files(t))).collect::<Vec<_>>()
    };
    listen(&mut s, Heard::Track("music0".into()));
    assert_eq!(sent(&s), [(false, vec!["music.flac".to_owned(), "own-1.flac".to_owned()])]);
    assert!(plays(&s, &Heard::Track("music0".into())) && !plays(&s, &Heard::Mix));
    listen(&mut s, Heard::Track("speaker1".into()));
    assert_eq!(sent(&s), [(false, vec!["speaker-1.flac".to_owned()])]);
    assert!(!plays(&s, &Heard::Track("music0".into())));
    toggle_play(&mut s);
    assert_eq!(sent(&s).len(), 2, "the big button plays the mix");
    assert_eq!((s.redub.editor.tracks(), s.redub.editor.undo.len()), (before.as_slice(), steps));
}

/// The player has this track, playing.
fn one_plays(s: &mut AppState, key: &str) {
    s.playbar.opened = Some(Vec::new());
    listen(s, Heard::Track(key.into()));
    let id = s.redub.editor.asked.as_ref().unwrap().req;
    answer(s, id, Ok(json!({"path": format!("/p/{key}.wav"), "duration_s": 60.0})));
    assert_eq!(heard(s).unwrap().1, playbar::Status::Playing);
}

#[test]
fn an_edit_while_one_track_plays_goes_on_with_that_track_until_it_is_deleted() {
    let mut s = opened(false);
    one_plays(&mut s, "speaker1");
    mute(&mut s, "music0");
    assert!(s.redub.editor.asked.is_none(), "it sounds the same");
    editor(&mut s).picked = part("speaker1", 10.0, 20.0);
    delete_picked(&mut s);
    let (_, params) = asked(&s).last().unwrap();
    assert_eq!(params["tracks"].as_array().unwrap().len(), 1);
    assert_eq!(params["tracks"][0]["clips"].as_array().unwrap().len(), 2);
    assert!(plays(&s, &Heard::Track("speaker1".into())));
    remove_track(&mut s, "speaker1");
    assert_eq!((heard(&s), s.redub.editor.asked.is_none()), (None, true));
}

/// Ten seconds of quiet sound.
fn wav(path: &Path) {
    let spec =
        hound::WavSpec { channels: 1, sample_rate: 1000, bits_per_sample: 16, sample_format: hound::SampleFormat::Int };
    let mut w = hound::WavWriter::create(path, spec).unwrap();
    (0..10_000).for_each(|i| w.write_sample((i % 100) as i16).unwrap());
    w.finalize().unwrap();
}

#[test]
fn a_picked_part_is_played_from_start_to_end_and_the_playhead_goes_back() {
    let folder = std::env::temp_dir().join(format!("mimvox-editor-part-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    wav(&folder.join("preview-1.wav"));
    let mut s = opened(false);
    s.playbar.opened = Some(Vec::new());
    seek(&mut s, 50.0);
    editor(&mut s).picked = part("music0", 2.0, 5.0);
    play_picked(&mut s);
    let (_, params) = asked(&s).last().unwrap();
    let clip = json!([{"file": "music.flac", "start_s": 2.0, "offset_s": 2.0, "length_s": 3.0}]);
    assert_eq!((params["tracks"].as_array().unwrap().len(), &params["tracks"][0]["clips"]), (1, &clip));
    let id = s.redub.editor.asked.as_ref().unwrap().req;
    answer(&mut s, id, Ok(json!({"path": folder.join("preview-1.wav"), "duration_s": 10.0})));
    let (path, status) = heard(&s).unwrap();
    assert_eq!((status, hound::WavReader::open(path).unwrap().duration()), (playbar::Status::Playing, 3000));
    assert_eq!(s.redub.editor.picked, part("music0", 2.0, 5.0));
    assert!((heard_at(&s).unwrap() - 2.0).abs() < 0.2);
    s.playbar.now.as_mut().unwrap().status = playbar::Status::Ended;
    assert!(part_ended(&mut s));
    assert_eq!((s.redub.editor.head, heard(&s)), (2.0, None));
    assert_eq!(s.redub.editor.picked, part("music0", 2.0, 5.0));
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn a_changed_voice_takes_the_place_of_the_part_and_gives_it_back() {
    let mut s = opened(false);
    let before = s.redub.editor.tracks().to_vec();
    assert!(voiced(&mut s, "speaker1", Some((10.0, 20.0)), "voice-1.flac"));
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 10.0), (20.0, 20.0, 40.0)]);
    assert_eq!(rows(&s, 0), [("Studio take", 10.0, 10.0)]);
    let saved = serde_json::to_string(s.redub.editor.project.as_ref().unwrap()).unwrap();
    editor(&mut s).project = Some(serde_json::from_str(&saved).unwrap());
    remove_row(&mut s, "speaker1", "voice-1.flac");
    assert_eq!(s.redub.editor.tracks(), before, "also after a restart");
}

#[test]
fn a_voice_over_a_changed_part_is_made_of_the_original_sound() {
    let mut s = opened(false);
    assert!(voiced(&mut s, "speaker1", Some((10.0, 20.0)), "voice-1.flac"));
    let order = s.redub.editor.order(&Spot::lane("speaker1"), Some((15.0, 30.0))).unwrap();
    let pieces: Vec<_> = order.pieces.iter().map(|c| (c.file.as_str(), c.start, c.length)).collect();
    assert_eq!(pieces, [("speaker-1.flac", 15.0, 15.0)]);
    assert!(voiced(&mut s, "speaker1", Some((15.0, 30.0)), "voice-2.flac"));
    assert_eq!(rows(&s, 0), [("Studio take", 10.0, 5.0), ("Studio take", 15.0, 15.0)]);
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 10.0), (30.0, 30.0, 30.0)]);
    let again = s.redub.editor.order(&Spot::row("speaker1", "voice-2.flac"), None).unwrap();
    assert_eq!(again.pieces, order.pieces, "another voice for it is made of the original too");
    undo(&mut s);
    assert_eq!(rows(&s, 0), [("Studio take", 10.0, 10.0)]);
}

#[test]
fn a_voice_for_a_track_that_changed_meanwhile_goes_to_its_part_or_says_that_it_is_gone() {
    let mut s = opened(false);
    let order = s.redub.editor.order(&Spot::lane("speaker1"), Some((10.0, 20.0))).unwrap();
    editor(&mut s).picked = part("speaker1", 12.0, 14.0);
    delete_picked(&mut s);
    voice_made(&mut s, "0123456789ab", &order, "pro".into(), voice_file("voice-1.flac", "Studio take"));
    assert_eq!(rows(&s, 0), [("Studio take", 10.0, 2.0), ("Studio take", 14.0, 6.0)]);
    remove_track(&mut s, "speaker1");
    voice_made(&mut s, "0123456789ab", &order, "pro".into(), voice_file("voice-2.flac", "Studio take"));
    assert_eq!((s.redub.editor.tracks().len(), s.shell.toasts.len()), (1, 1));
}

#[test]
fn a_voice_made_for_an_edit_that_is_put_away_is_there_when_it_opens_again() {
    let mut s = opened(false);
    let order = s.redub.editor.order(&Spot::lane("speaker1"), None).unwrap();
    let project = editor(&mut s).project.take().unwrap();
    s.redub.projects.put_for_test("/a/interview.mp4", project);
    voice_made(&mut s, "0123456789ab", &order, "pro".into(), voice_file("voice-1.flac", "Studio take"));
    let kept = s.redub.projects.tracks().next().unwrap();
    assert_eq!((kept.tracks[0].rows.len(), kept.tracks[0].clips.len(), kept.personal), (1, 0, true));
    assert!(s.shell.toasts.is_empty());
}

#[test]
fn a_voice_can_be_changed_where_somebody_speaks_and_there_is_sound() {
    let mut s = opened(false);
    let e = &s.redub.editor;
    assert!(e.order(&Spot::lane("music0"), None).is_none());
    assert!(e.order(&Spot::lane("speaker1"), Some((5.0, 5.0 + SHORTEST_VOICE_S / 2.0))).is_none());
    editor(&mut s).picked = part("speaker1", 10.0, 20.0);
    delete_picked(&mut s);
    editor(&mut s).picked = part("speaker1", 12.0, 18.0);
    let e = &s.redub.editor;
    assert!(e.picked_order().is_none() && !e.sounds(&Heard::Part(e.picked_part().unwrap())));
}

#[test]
fn another_file_or_voice_comes_in_the_place_of_the_old_one() {
    let mut s = opened(false);
    add_file(&mut s, To::Row("music0".into()), "own-1.flac", 5.0, Some(3.0));
    add_file(&mut s, To::Row("music0".into()), "own-2.flac", 5.0, Some(9.0));
    add_file(&mut s, To::Replace(Spot::row("music0", "own-1.flac")), "own-3.flac", 7.0, None);
    assert_eq!(rows(&s, 1), [("own-3.flac.mp3", 3.0, 7.0), ("own-2.flac.mp3", 9.0, 5.0)]);
    undo(&mut s);
    assert_eq!(rows(&s, 1)[0], ("own-1.flac.mp3", 3.0, 5.0));
}

#[test]
fn added_audio_of_an_older_project_opens_as_a_row() {
    let clip = |file: &str, start: f64, own: Option<&str>| json!({"file": file, "start": start, "offset": 0.0, "length": 5.0, "own": own});
    let saved = json!({"id": "0123456789ab", "folder": "/p", "duration": 60.0, "has_video": false, "personal": false,
        "tracks": [{"kind": "music", "number": null, "muted": true,
                    "clips": [clip("music.flac", 0.0, None), clip("own-1.flac", 8.0, Some("bell.mp3"))]}]});
    let p: Project = serde_json::from_value(saved).unwrap();
    assert_eq!((p.tracks[0].clips.len(), p.tracks[0].muted), (1, true));
    let row = &p.tracks[0].rows[0];
    assert_eq!((row.name.as_str(), row.clips[0].start), ("bell.mp3", 8.0));
    assert_eq!(p.edit()[0].clips.len(), 2);
}

/// The middle of the element, or this part of its width.
fn point(rt: &Runtime<AppState>, key: &str, part: f32) -> (f32, f32) {
    let [x, y, w, h] = rects(rt, key)[0];
    (x + w * part, y + h / 2.0)
}

fn right_press(rt: &mut Runtime<AppState>, (x, y): (f32, f32)) {
    rt.pointer_move(x, y);
    rt.secondary_down(x, y);
    rt.secondary_up(x, y);
    settled(rt);
}

fn edited(size: (f32, f32), scene: fn(&mut AppState)) -> Runtime<AppState> {
    let mut s = AppState::default();
    redub::scene_editor_many(&mut s, false);
    scene(&mut s);
    s.shell.asked = Some(Vec::new());
    window(s, size)
}

#[test]
fn the_right_button_opens_what_applies_under_the_pointer() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = edited((1320.0, 900.0), demo);
    let items = |rt: &Runtime<AppState>| {
        let known = ["menu-play", "menu-voice", "menu-replace", "menu-add", "menu-cut"];
        known.into_iter().filter(|key| !rects(rt, key).is_empty()).collect::<Vec<_>>()
    };
    let inside = (30.0 / 161.0) as f32;
    let picked = rt.state.redub.editor.picked.clone();
    let at = point(&rt, "ed-lane-speaker1", inside);
    right_press(&mut rt, at);
    assert_eq!(items(&rt), ["menu-play", "menu-voice", "menu-add", "menu-cut"]);
    assert_eq!(rt.state.redub.editor.picked, picked, "the part stays picked");
    rt.on_key = Some(crate::ui::on_key);
    rt.key(KeyEvent { key: Key::Escape, mods: Default::default() });
    settled(&mut rt);
    assert_eq!((items(&rt).len(), &rt.state.redub.editor.picked), (0, &picked));

    let at = point(&rt, "ed-lane-music0", 0.1);
    right_press(&mut rt, at);
    assert_eq!((items(&rt), rt.state.redub.editor.picked.is_none()), (vec!["menu-add"], true));
    rt.pointer_move(5.0, 5.0);
    rt.pointer_down(5.0, 5.0);
    rt.pointer_up(5.0, 5.0);
    settled(&mut rt);
    assert!(items(&rt).is_empty(), "a click elsewhere closes it");

    let at = point(&rt, "ed-lane-own-1.flac", 0.65);
    right_press(&mut rt, at);
    assert_eq!(items(&rt), ["menu-play", "menu-voice", "menu-replace", "menu-cut"]);
    rt.click("menu-cut");
    settled(&mut rt);
    assert!(rects(&rt, "ed-lane-own-1.flac").is_empty());
}

#[test]
fn the_menu_stays_in_the_window_at_its_edges() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let size = (1040.0, 620.0);
    let mut rt = edited(size, demo);
    let [x, y, w, _] = rects(&rt, "ed-lane-speaker2")[0];
    rt.update(|s, _| {
        editor(s).picked = Some(Picked::Part(Part { spot: Some(Spot::lane("speaker2")), from: 0.0, to: 161.0 }))
    });
    settled(&mut rt);
    right_press(&mut rt, (x + w - 3.0, y + 20.0));
    let [mx, my, mw, mh] = rects(&rt, "ed-menu")[0..].iter().copied().find(|r| (r[2] - 240.0).abs() < 1.0).unwrap();
    assert!(mx >= 0.0 && my >= 0.0 && mx + mw <= size.0 && my + mh <= size.1, "{mx} {my} {mw} {mh}");
}

#[test]
fn the_wheel_with_its_key_zooms_around_the_pointer_and_alone_scrolls_the_list() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = edited((1040.0, 620.0), demo_many);
    let under = |rt: &Runtime<AppState>, part: f64| {
        let (from, len) = rt.state.redub.editor.window();
        from + part * len
    };
    let (x, y) = point(&rt, "ed-lane-speaker1", 0.25);
    let top = |rt: &Runtime<AppState>| rects(rt, "ed-row-speaker1")[0][1];
    let turn = |rt: &mut Runtime<AppState>, up: bool| {
        let dy = if up { 40.0 } else { -40.0 };
        if WHEEL_KEY == "Cmd" {
            let mut ev = WheelEvent::default();
            (ev.x, ev.y, ev.dy, ev.mods.cmd) = (x, y, dy, true);
            rt.wheel_event(ev);
        } else {
            let mut ev = MagnifyEvent::default();
            (ev.x, ev.y, ev.delta, ev.wheel) = (x, y, if up { 0.2 } else { 1.0 / 1.2 - 1.0 }, true);
            rt.magnify_event(ev);
        }
        settled(rt);
    };
    rt.pointer_move(x, y);
    let (time, start) = (under(&rt, 0.25), top(&rt));
    turn(&mut rt, true);
    let len = rt.state.redub.editor.window().1;
    assert!(len < 160.0 && len > 100.0, "a small step: {len}");
    assert!((under(&rt, 0.25) - time).abs() < 0.2, "{} for {time}", under(&rt, 0.25));
    assert_eq!(top(&rt), start, "the list stays");
    let from = rt.state.redub.editor.window().0;
    let mut side = WheelEvent::default();
    (side.x, side.y, side.dx) = (x, y, -40.0);
    rt.wheel_event(side);
    settled(&mut rt);
    assert!(rt.state.redub.editor.window().0 > from, "it moves sideways");
    turn(&mut rt, false);
    turn(&mut rt, false);
    assert_eq!(rt.state.redub.editor.view, None, "no further than all of it");
    let mut down = WheelEvent::default();
    (down.x, down.y, down.dy) = (x, y, -40.0);
    rt.wheel_event(down);
    settled(&mut rt);
    assert!(top(&rt) < start && rt.state.redub.editor.view.is_none());
}

#[test]
fn the_window_is_that_of_the_studio_before_the_file_is_split() {
    let places = |project: bool| {
        let mut s = AppState::default();
        redub::scene_editor_many(&mut s, false);
        if !project {
            *editor(&mut s) = Editor::default();
        }
        redub::studio_for_test(&mut s);
        let rt = window(s, (1320.0, 900.0));
        ["redub-top", "editor", TOOLBAR, "projects-panel", "results-panel"].map(|key| rects(&rt, key)[0])
    };
    assert_eq!(places(false), places(true));
}

#[test]
fn the_side_panel_hides_and_the_tracks_take_its_place() {
    let mut rt = edited((1320.0, 900.0), demo);
    let lists = |rt: &Runtime<AppState>| ["projects-panel", "results-panel"].map(|key| rects(rt, key).len());
    let narrow = rects(&rt, "ed-lanes")[0][2];
    assert_eq!(lists(&rt), [1, 1]);
    press(&mut rt, "side-toggle");
    assert_eq!(lists(&rt), [0, 0]);
    assert!(rects(&rt, "ed-lanes")[0][2] > narrow + 300.0);
    let edge = rects(&rt, "side-edge")[0];
    let tab = rects(&rt, "side-toggle")[0];
    assert_eq!((edge[0] + edge[2], tab[0] + tab[2]), (1322.0, 1322.0));
    assert!((2.0 * tab[1] + tab[3] - 2.0 * edge[1] - edge[3]).abs() <= 1.0, "{tab:?} in {edge:?}");
    press(&mut rt, "side-toggle");
    assert_eq!((lists(&rt), rects(&rt, "ed-lanes")[0][2]), ([1, 1], narrow));
}

#[test]
fn the_side_panel_hides_in_one_step() {
    let mut rt = edited((1320.0, 900.0), demo);
    let [left, top, w, h] = rects(&rt, "side-toggle")[0];
    let (x, y) = (left + w / 2.0, top + h / 2.0);
    rt.pointer_move(x, y);
    rt.pointer_down(x, y);
    rt.pointer_up(x, y);
    rt.frame(0.001);
    let places = |rt: &Runtime<AppState>| ["redub-panel", "modes", "ed-lanes"].map(|key| rects(rt, key)[0]);
    let first = places(&rt);
    settled(&mut rt);
    assert_eq!(first, places(&rt));
}

#[test]
fn a_track_that_is_added_out_of_sight_is_scrolled_to() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = edited((1040.0, 620.0), demo_many);
    rt.update(|s, tx| {
        add_file(s, To::NewTrack, "own-9.flac", 5.0, Some(4.0));
        settle(s, tx);
    });
    settled(&mut rt);
    let (list, lane) = (rects(&rt, "ed-lanes")[0], rects(&rt, "ed-lane-own-9.flac")[0]);
    assert!(lane[1] >= list[1] && lane[1] + lane[3] <= list[1] + list[3] + 1.0, "{lane:?} in {list:?}");
}

fn drag(rt: &mut Runtime<AppState>, from: (f32, f32), to: (f32, f32)) {
    rt.pointer_move(from.0, from.1);
    rt.pointer_down(from.0, from.1);
    rt.pointer_move((from.0 + to.0) / 2.0, to.1);
    rt.pointer_move(to.0, to.1);
    rt.pointer_up(to.0, to.1);
    settled(rt);
}

#[test]
fn a_part_of_all_tracks_is_picked_on_the_scale_and_the_knob_moves_the_playhead() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = edited((1320.0, 900.0), demo);
    let (a, b) = (point(&rt, RULER, 0.6), point(&rt, RULER, 0.7));
    let head = head_of(&rt);
    drag(&mut rt, b, a);
    let Some(Picked::Part(part)) = rt.state.redub.editor.picked.clone() else { panic!("no part") };
    assert!(part.spot.is_none() && (part.from - 96.6).abs() < 1.0 && (part.to - 112.7).abs() < 1.0, "{part:?}");
    assert_eq!((head_of(&rt), rects(&rt, "ed-scale-part").len()), (head, 1));
    let [x, y, w, h] = rects(&rt, RULER)[0];
    let knob = (x + w * (head / 161.0) as f32, y + h - 5.0);
    drag(&mut rt, knob, (x + w * 0.25, knob.1));
    assert!((head_of(&rt) - 40.25).abs() < 1.0, "{}", head_of(&rt));
    assert_eq!(rt.state.redub.editor.picked, Some(Picked::Part(part.clone())), "the part stays");
    let at = point(&rt, RULER, 0.65);
    right_press(&mut rt, at);
    assert!(!rects(&rt, "menu-cut").is_empty() && rects(&rt, "menu-add").is_empty());
    rt.click("menu-cut");
    settled(&mut rt);
    let silent = |c: &&Clip| c.start < part.to - 0.01 && c.end() > part.from + 0.01;
    assert_eq!(rt.state.redub.editor.tracks().iter().flat_map(Track::sound).filter(silent).count(), 0);
    right_press(&mut rt, at);
    assert!(rects(&rt, "ed-menu").is_empty(), "nothing is picked there now");
}

#[test]
fn a_part_of_all_tracks_is_played_as_it_sounds_in_the_mix() {
    let mut s = opened(false);
    add_file(&mut s, To::Row("music0".into()), "own-1.flac", 5.0, Some(3.0));
    mute(&mut s, "speaker1");
    editor(&mut s).picked = Some(Picked::Part(Part { spot: None, from: 4.0, to: 6.0 }));
    play_picked(&mut s);
    let (_, params) = asked(&s).last().unwrap();
    let clip = |file: &str, offset: f64| json!({"file": file, "start_s": 4.0, "offset_s": offset, "length_s": 2.0});
    let tracks = json!([{"muted": true, "clips": [clip("speaker-1.flac", 4.0)]},
                        {"muted": false, "clips": [clip("music.flac", 4.0), clip("own-1.flac", 1.0)]}]);
    assert_eq!(params["tracks"], tracks);
    let steps = s.redub.editor.undo.len();
    delete_picked(&mut s);
    assert_eq!((spans(&s, 0).len(), spans(&s, 1).len()), (2, 2));
    assert_eq!(rows(&s, 1), [("own-1.flac.mp3", 3.0, 1.0), ("own-1.flac.mp3", 6.0, 2.0)]);
    assert_eq!(s.redub.editor.undo.len(), steps + 1, "one step back");
}

#[test]
fn a_new_voice_is_in_the_lane_of_its_track_with_its_buttons_under_the_name() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    for size in [(1320.0, 900.0), (1040.0, 755.0)] {
        let mut rt = edited(size, demo_voiced);
        assert!(rects(&rt, "ed-lane-voice-").is_empty(), "no thin row");
        assert_eq!(rects(&rt, "ed-tag-voice-").len(), 1, "the name is on a part, not on a whole track");
        for (track, voice) in [("speaker1", "voice-1.flac"), ("speaker2", "voice-2.flac")] {
            let ([hx, hy, hw, hh], [x, y, w, h]) =
                (rects(&rt, &format!("ed-head-{track}"))[0], rects(&rt, &row_key(voice))[0]);
            assert!(x >= hx && x + w <= hx + hw && y >= hy && y + h <= hy + hh, "{size:?} {voice}");
            let [_, by, _, bh] = rects(&rt, &format!("ed-play-{track}"))[0];
            assert!(by + bh <= y, "{size:?} {voice}: the buttons of the track are above");
        }
        let at = point(&rt, "ed-lane-speaker1", (30.0 / 161.0) as f32);
        right_press(&mut rt, at);
        assert!(!rects(&rt, "menu-replace").is_empty(), "the menu is that of the voice");
        rt.pointer_move(5.0, 5.0);
        rt.pointer_down(5.0, 5.0);
        rt.pointer_up(5.0, 5.0);
        settled(&mut rt);
        rt.click("ed-delete-voice-2.flac");
        settled(&mut rt);
        let track = &rt.state.redub.editor.tracks()[1];
        assert_eq!((track.voices().count(), track.clips.is_empty()), (0, false), "the original is back");
    }
}

#[test]
fn a_part_cut_out_of_a_new_voice_does_not_come_back_with_the_original() {
    let mut s = opened(false);
    assert!(voiced(&mut s, "speaker1", Some((10.0, 20.0)), "voice-1.flac"));
    editor(&mut s).picked = part("speaker1", 5.0, 14.0);
    delete_picked(&mut s);
    assert_eq!(rows(&s, 0), [("Studio take", 14.0, 6.0)]);
    remove_row(&mut s, "speaker1", "voice-1.flac");
    assert_eq!(spans(&s, 0), [(0.0, 0.0, 5.0), (14.0, 14.0, 46.0)]);
    undo(&mut s);
    editor(&mut s).picked = part("speaker1", 13.0, 21.0);
    delete_picked(&mut s);
    assert!(rows(&s, 0).is_empty(), "nothing is left of the voice");
}

/// The numbers of the time scale where they are drawn now.
fn numbers(rt: &Runtime<AppState>) -> Vec<(String, [i32; 4])> {
    let [x, y, _, h] = rects(rt, RULER)[0];
    let all = rt.elements();
    let here = all.iter().filter(|e| e.rect[0] >= x - 1.0 && e.rect[1] >= y - 1.0 && e.rect[1] < y + h);
    let texts = here.filter_map(|e| Some((e.text.as_deref()?.to_owned(), e.rect.map(|v| v.round() as i32))));
    texts.filter(|(text, _)| text.contains(':')).collect()
}

#[test]
fn the_numbers_of_the_time_scale_stay_while_a_part_is_picked_and_cleared() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = edited((1320.0, 900.0), demo);
    let before = numbers(&rt);
    assert!(before.len() > 5, "{before:?}");
    let steady = |rt: &mut Runtime<AppState>, when: &str| {
        for _ in 0..4 {
            rt.frame(0.016);
            assert_eq!(numbers(rt), before, "{when}");
        }
    };
    let ((ax, y), (bx, _)) = (point(&rt, RULER, 0.3), point(&rt, RULER, 0.4));
    rt.pointer_move(ax, y);
    rt.pointer_down(ax, y);
    steady(&mut rt, "pressed");
    rt.pointer_move(bx, y);
    steady(&mut rt, "while it is picked");
    rt.pointer_up(bx, y);
    steady(&mut rt, "let go");
    assert_eq!(rects(&rt, "ed-scale-part").len(), 1);
    let (x, y) = point(&rt, RULER, 0.8);
    rt.pointer_move(x, y);
    rt.pointer_down(x, y);
    rt.pointer_up(x, y);
    steady(&mut rt, "cleared");
    assert!(rects(&rt, "ed-scale-part").is_empty());
}

#[test]
fn a_voice_that_is_being_made_stands_where_the_new_voice_will_be_and_moves_nothing() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let rows =
        |rt: &Runtime<AppState>| ["ed-row-speaker1", "ed-row-speaker2", "ed-row-music0"].map(|k| rects(rt, k)[0]);
    let mut rt = edited((1320.0, 900.0), demo_voiced);
    let (before, chips) = (rows(&rt), ["voice-1.flac", "voice-2.flac"].map(|voice| rects(&rt, &row_key(voice))[0]));
    rt.update(|s, _| demo_replacing(s));
    settled(&mut rt);
    assert_eq!(rows(&rt), before);
    let item = rt.state.queue.items.last().unwrap().id;
    let jobs = [Some(item), None].map(|item| rects(&rt, &job_key(item))[0]);
    assert_eq!(jobs, chips, "in the queue, and while a file becomes a voice");
    let (part, lane) = (rects(&rt, &format!("ed-making-{item}"))[0], rects(&rt, "ed-lane-speaker1")[0]);
    assert!(part[0] > lane[0] && part[2] < lane[2] / 2.0, "{part:?} in {lane:?}");
    let name = rects(&rt, "ed-making-name");
    assert!(name.iter().any(|n| n[0] >= part[0] && n[0] + n[2] <= part[0] + part[2]), "{name:?} in {part:?}");
}
