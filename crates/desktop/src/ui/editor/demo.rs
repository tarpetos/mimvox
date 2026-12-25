use super::model::Kind;
use super::*;

pub(in crate::ui) const DEMO_MIX: &str = "/tmp/mix.wav";

const DURATION: f64 = 161.0;

/// Phrases of a few seconds with rests between them, each track at its own pace.
fn sound(pace: f64, phase: f64, rest: f64) -> Arc<Peaks> {
    let loud = move |k: u32| {
        let at = f64::from(k) / PEAKS_PER_S;
        let phrase = ((at / pace + phase).sin() - rest).max(0.0);
        (255.0 * phrase * (0.55 + 0.45 * (at * 9.1 + phase).sin().abs())) as u8
    };
    Peaks::new((0..(DURATION * PEAKS_PER_S) as u32).map(loud).collect())
}

fn added(file: &str, name: &str, start: f64, length: f64) -> Row {
    let clips = vec![Clip::whole(file.into(), start, length)];
    Row { file: file.into(), name: name.into(), clips, voice: None }
}

pub(in crate::ui) fn demo(s: &mut AppState) {
    let track = |kind, number, file: &str| Track {
        kind,
        number,
        muted: false,
        own: None,
        clips: vec![Clip::whole(file.into(), 0.0, DURATION)],
        rows: Vec::new(),
    };
    let mut tracks = vec![
        track(Kind::Speaker, Some(1), "speaker-1.flac"),
        track(Kind::Speaker, Some(2), "speaker-2.flac"),
        track(Kind::Music, None, "music.flac"),
        track(Kind::Effects, None, "effects.flac"),
    ];
    tracks[1].cut(None, 52.0, 78.0);
    tracks[2].cut(None, 90.0, 130.0);
    tracks[2].rows.push(added("own-1.flac", "jingle.mp3", 96.0, 31.0));
    tracks[3].muted = true;
    let e = editor(s);
    *e = Editor {
        project: Some(Project {
            id: "0123456789ab".into(),
            folder: "/tmp/tracks".into(),
            duration: DURATION,
            has_video: false,
            personal: false,
            tracks,
        }),
        picked: Some(Picked::Part(Part { spot: Some(Spot::lane("speaker1")), from: 20.0, to: 41.0 })),
        head: 63.0,
        ..Default::default()
    };
    e.undo.push(Vec::new());
    e.preview = Some(Preview { what: Heard::Mix, edit: Vec::new(), path: DEMO_MIX.into(), from: 0.0 });
    e.peaks = HashMap::from([
        ("speaker-1.flac".into(), sound(5.0, 0.0, 0.1)),
        ("speaker-2.flac".into(), sound(5.0, 3.1, 0.2)),
        ("music.flac".into(), sound(40.0, 1.2, -0.8)),
        ("effects.flac".into(), sound(2.3, 0.7, 0.6)),
        ("own-1.flac".into(), sound(9.0, 0.4, -0.4)),
        ("own-2.flac".into(), sound(1.1, 0.9, 0.3)),
        ("own-3.flac".into(), sound(4.2, 1.9, 0.0)),
        ("voice-1.flac".into(), sound(5.0, 4.0, 0.1)),
        ("voice-2.flac".into(), sound(5.0, 3.1, 0.2)),
    ]);
}

/// [`demo`] with four people.
pub(in crate::ui) fn demo_many(s: &mut AppState) {
    demo(s);
    if let Some(p) = &mut editor(s).project {
        for number in [3, 4] {
            let track = Track { number: Some(number), ..p.tracks[number as usize - 3].clone() };
            p.tracks.insert(number as usize - 1, track);
        }
    }
}

pub(in crate::ui) fn demo_video(s: &mut AppState) {
    if let Some(p) = &mut editor(s).project {
        p.has_video = true;
    }
}

/// A file is held over the music, or over the free space under the tracks.
pub(in crate::ui) fn demo_drop(s: &mut AppState, new: bool) {
    let to = if new { To::NewTrack } else { To::Row("music0".into()) };
    editor(s).over = Some((to, Some(30.0)));
}

/// A track of the user's own and two files under the music.
pub(in crate::ui) fn demo_added(s: &mut AppState) {
    demo(s);
    let e = editor(s);
    if let Some(p) = &mut e.project {
        p.tracks[2].rows.push(added("own-2.flac", "bell-of-the-old-town-hall.wav", 24.0, 18.0));
        let narration = "narration-second-take.wav".to_owned();
        p.tracks.push(Track::added("own-3.flac".into(), narration, 48.0, 64.0));
    }
    e.picked = Some(Picked::Clip { spot: Spot::row("music0", "own-2.flac"), clip: 0 });
}

/// The picked part in another voice, and all of the second speaker.
pub(in crate::ui) fn demo_voiced(s: &mut AppState) {
    demo(s);
    let e = editor(s);
    let order = e.picked_order();
    if let Some((p, order)) = e.project.as_mut().zip(order) {
        p.tracks[0].put_voice(&order, "voice-1.flac".into(), "Studio take".into(), "pro".into());
        if let Some(order) = p.tracks[1].order(None, None) {
            p.tracks[1].put_voice(&order, "voice-2.flac".into(), "Deep, male, old #1".into(), "deep".into());
        }
        p.tracks[0].rows.push(added("own-2.flac", "bell.wav", 84.0, 18.0));
    }
    e.picked = None;
}

/// A part of all tracks is picked on the time scale.
pub(in crate::ui) fn demo_all(s: &mut AppState) {
    demo_voiced(s);
    editor(s).picked = Some(Picked::Part(Part { spot: None, from: 34.0, to: 61.0 }));
}

/// Only the second speaker is played.
pub(in crate::ui) fn demo_alone(s: &mut AppState) {
    demo(s);
    let e = editor(s);
    e.heard = Heard::Track("speaker2".into());
    if let Some(made) = &mut e.preview {
        made.what = e.heard.clone();
    }
}

pub(in crate::ui) fn demo_voice_menu(s: &mut AppState) {
    demo(s);
    let order = s.redub.editor.picked_order();
    ask_voice(s, order, Ok("ed-voice-part".into()));
}

/// The voice that was picked needs a part of the app that is not installed.
pub(in crate::ui) fn demo_voice_lacks(s: &mut AppState) {
    demo_voice_menu(s);
    choose_voice(s, "me");
}

/// The right mouse button was pressed on the picked part.
pub(in crate::ui) fn demo_menu(s: &mut AppState) {
    demo(s);
    editor(s).menu = Some(Menu { at: [420.0, 230.0], spot: Some(Spot::lane("speaker1")), time: 30.0 });
}

pub(in crate::ui) fn demo_replacing(s: &mut AppState) {
    editor(s).picked = Some(Picked::Clip { spot: Spot::row("speaker1", "voice-1.flac"), clip: 0 });
    redub::turn::demo_voice(s);
    editor(s).picked = None;
    if let Some(order) = s.redub.editor.order(&Spot::row("speaker2", "voice-2.flac"), None) {
        from_file::demo(s, order);
    }
}

pub(in crate::ui) fn demo_order(s: &AppState) -> Option<Order> {
    s.redub.editor.picked_order()
}
