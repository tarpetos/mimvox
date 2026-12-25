use super::components::Tone;
use super::formats;
use super::licence::{self, Item};
use super::playbar;
use super::redub;
use super::shell;
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::{self, EngineError, TrackEdit, TrackFile, TracksPreview};
use crate::i18n::{Said, t, tf};
use crate::state::AppState;
use model::{Clip, Row, Spot, Track};
use rune::{Drag, Key, KeyEvent, MagnifyEvent, Phase, PointerEvent, Tx, WheelEvent};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering::Relaxed};
use std::sync::{Arc, OnceLock};

mod demo;
mod from_file;
mod menus;
mod model;
mod view;

pub(super) use demo::*;
pub(super) use menus::overlays;
pub(super) use model::{Order, Project};
pub(super) use view::{Laid, TOOLBAR, toolbar, view};

const PEAKS_PER_S: f64 = 50.0;
/// The engine keeps the files of as many projects.
const KEPT: usize = 5;
/// A press that travels less is a click.
const CLICK_PT: f32 = 4.0;
const SHORTEST_VIEW_S: f64 = 1.0;
const UNDO_STEPS: usize = 100;

/// An edit whose recording made way for another file; it opens again with that recording.
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub(super) struct Kept {
    file: PathBuf,
    /// Size and time of change of the recording.
    stamp: Option<(u64, u64)>,
    project: Project,
}

pub(super) fn stamp(file: &Path) -> Option<(u64, u64)> {
    let about = FullPath::full(file).ok()?.metadata().ok()?;
    let changed = about.modified().ok()?.duration_since(std::time::UNIX_EPOCH).ok()?;
    Some((about.len(), changed.as_secs()))
}

/// Another file takes the place of `from`, whose edit is put away. The edit of `to` when there is one.
pub(super) fn swap(kept: &mut Vec<Kept>, mut left: Editor, from: Option<&Path>, to: &Path) -> Editor {
    let mut e = left.emptied();
    if let (Some(project), Some(from)) = (left.project, from) {
        kept.insert(0, Kept { file: from.to_path_buf(), stamp: stamp(from), project });
    }
    let back = kept.iter().position(|k| k.file == to && k.stamp == stamp(to)).map(|i| kept.remove(i).project);
    kept.retain(|k| k.file != to);
    kept.truncate(KEPT);
    e.restore(back);
    e
}

pub(super) fn hash_kept(kept: &[Kept], h: &mut impl std::hash::Hasher) {
    use std::hash::Hash;
    for k in kept {
        k.file.hash(h);
        model::hash(&k.project, h);
    }
}

/// A stretch of time on a lane, or on all tracks.
#[derive(Clone, Debug, PartialEq)]
struct Part {
    spot: Option<Spot>,
    from: f64,
    to: f64,
}

#[derive(Clone, Debug, PartialEq)]
enum Picked {
    Part(Part),
    /// A piece of added audio or of a changed voice.
    Clip {
        spot: Spot,
        clip: usize,
    },
}

#[derive(Clone, Debug)]
enum Grab {
    Part(Part),
    Clip { spot: Spot, clip: usize, by: f64 },
    Playhead,
}

/// What of the edit is played.
#[derive(Clone, Debug, Default, PartialEq)]
enum Heard {
    #[default]
    Mix,
    /// One track with its rows, muted or not.
    Track(String),
    /// That stretch of one lane alone or of the mix, and then no more.
    Part(Part),
}

#[derive(Default)]
struct Peaks {
    loud: Vec<u8>,
    top: u8,
}

impl Peaks {
    /// What peaks at 1 % of full scale or less is drawn as the near silence it is.
    const QUIET: u8 = 26;

    fn new(loud: Vec<u8>) -> Arc<Self> {
        let top = loud.iter().copied().max().unwrap_or(0);
        Arc::new(Self { loud, top })
    }

    /// Heights, 0 to 1, of the loudest and of the usual sound from one peak to another, next to the loudest of the file.
    fn heights(&self, from: f64, to: f64) -> (f32, f32) {
        let at = |i: usize| f32::from(self.loud.get(i).copied().unwrap_or(0));
        let (from, to) = (from.max(0.0), to.max(0.0));
        let i = from as usize;
        let most = if to - from >= 1.0 {
            (i..to.ceil() as usize).map(at).fold(0.0, f32::max)
        } else {
            at(i) + (at(i + 1) - at(i)) * (from - from.floor()) as f32
        };
        let around = i.saturating_sub(4)..to.ceil() as usize + 4;
        let usual = around.clone().map(at).sum::<f32>() / around.len() as f32;
        let top = f32::from(self.top.max(Self::QUIET));
        (most / top, usual.min(most) / top * 0.6)
    }
}

struct Asked {
    req: u64,
    edit: Vec<TrackEdit>,
    play: bool,
}

/// A mix that the engine made of an edit.
struct Preview {
    what: Heard,
    edit: Vec<TrackEdit>,
    path: PathBuf,
    /// The time of the edit at which its file starts.
    from: f64,
}

/// Where a file that the user adds goes.
#[derive(Clone, Debug, PartialEq)]
enum To {
    /// A row under this track.
    Row(String),
    NewTrack,
    /// In the place of the added audio there.
    Replace(Spot),
}

struct Adding {
    req: u64,
    to: To,
    at: f64,
    name: String,
    personal: bool,
}

/// The menu of the right mouse button.
#[derive(Clone, Debug, PartialEq)]
struct Menu {
    /// In the window.
    at: [f32; 2],
    /// `None` on the time scale.
    spot: Option<Spot>,
    /// Of the timeline, under the pointer.
    time: f64,
}

/// The menu that asks for a voice for a lane or a part of it.
#[derive(Clone, Debug, PartialEq)]
struct VoiceMenu {
    order: Order,
    /// The key of the button that opened it, or a point in the window.
    under: Result<String, [f32; 2]>,
    /// The picked voice needs a part of the app that is not installed.
    lacks: Option<String>,
}

#[derive(Default)]
pub(super) struct Editor {
    pub(super) project: Option<Project>,
    undo: Vec<Vec<Track>>,
    redo: Vec<Vec<Track>>,
    picked: Option<Picked>,
    grab: Option<Grab>,
    head: f64,
    /// Start and length of the part shown; `None` for all of it.
    view: Option<(f64, f64)>,
    peaks: HashMap<String, Arc<Peaks>>,
    /// What the player holds or gets next.
    heard: Heard,
    /// The player is given the part of `heard`: at its end the playhead goes back to its start.
    in_part: bool,
    preview: Option<Preview>,
    asked: Option<Asked>,
    adding: Option<Adding>,
    making: Option<from_file::Making>,
    picking: bool,
    /// A file is dragged over the tracks: where it goes, and the time it starts at when it is let go.
    over: Option<(To, Option<f64>)>,
    /// The element to scroll to.
    reveal: Option<String>,
    menu: Option<Menu>,
    voices: Option<VoiceMenu>,
    pub(super) results: bool,
    pub(super) export_menu: bool,
}

impl Editor {
    pub(super) fn waiting(&self) -> bool {
        self.asked.is_some() || self.adding.is_some() || self.making.is_some()
    }

    /// Without a project, as the user has set the window up; a voice that is being made goes on.
    pub(super) fn emptied(&mut self) -> Editor {
        Editor { results: self.results, making: self.making.take(), ..Default::default() }
    }

    fn tracks(&self) -> &[Track] {
        self.project.as_ref().map(|p| p.tracks.as_slice()).unwrap_or_default()
    }

    fn window(&self) -> (f64, f64) {
        let total = self.project.as_ref().map_or(1.0, Project::total).max(0.1);
        let (from, len) = self.view.unwrap_or((0.0, total));
        let len = len.min(total);
        (from.clamp(0.0, total - len), len)
    }

    fn read_peaks(&mut self) {
        let Some(p) = &self.project else { return };
        for file in [&p.tracks].into_iter().chain(&self.undo).chain(&self.redo).flat_map(|t| model::files(t)) {
            if self.peaks.contains_key(file) {
                continue;
            }
            let path = FullPath::full(p.folder.join(file).with_extension("peaks"));
            let peaks = path.ok().and_then(|path| path.read().ok()).unwrap_or_default();
            self.peaks.insert(file.to_owned(), Peaks::new(peaks));
        }
    }

    pub(super) fn hash(&self, h: &mut impl std::hash::Hasher) {
        if let Some(p) = &self.project {
            model::hash(p, h);
        }
    }

    /// A project saved before a restart; dropped when the engine has removed its files since.
    pub(super) fn restore(&mut self, saved: Option<Project>) {
        self.project = saved.filter(Project::is_there);
        self.read_peaks();
    }

    fn clip(&self, spot: &Spot, clip: usize) -> Option<&Clip> {
        model::clips(self.tracks(), spot)?.get(clip)
    }

    fn row(&self, spot: &Spot) -> Option<&Row> {
        model::track(self.tracks(), &spot.track)?.row(spot.row.as_deref()?)
    }

    /// The picked part, or that of the picked piece.
    fn picked_part(&self) -> Option<Part> {
        match self.picked.as_ref()? {
            Picked::Part(part) => Some(part.clone()),
            Picked::Clip { spot, clip } => {
                let c = self.clip(spot, *clip)?;
                Some(Part { spot: Some(spot.clone()), from: c.start, to: c.end() })
            }
        }
    }

    /// What the engine mixes for it; `None` when it is not there any more.
    fn edit_of(&self, what: &Heard) -> Option<Vec<TrackEdit>> {
        let p = self.project.as_ref()?;
        let alone = |clips: Vec<Clip>| vec![TrackEdit { muted: false, clips: clips.iter().map(Clip::wire).collect() }];
        Some(match what {
            Heard::Mix => p.edit(),
            Heard::Track(key) => alone(model::track(&p.tracks, key)?.sound().cloned().collect()),
            Heard::Part(Part { spot: None, from, to }) => {
                let cut = |t: &Track| {
                    let mut clips = t.sound().cloned().collect();
                    let clips = model::take(&mut clips, *from, *to);
                    TrackEdit { muted: t.muted, clips: clips.iter().map(Clip::wire).collect() }
                };
                p.tracks.iter().map(cut).collect()
            }
            Heard::Part(Part { spot: Some(spot), from, to }) => {
                let track = model::track(&p.tracks, &spot.track)?;
                let mut clips = match &spot.row {
                    None => track.sound().cloned().collect(),
                    Some(file) => track.row(file)?.clips.clone(),
                };
                alone(model::take(&mut clips, *from, *to))
            }
        })
    }

    /// There is something to hear in it.
    fn sounds(&self, what: &Heard) -> bool {
        self.edit_of(what).is_some_and(|edit| edit.iter().any(|t| !t.muted && !t.clips.is_empty()))
    }

    /// The mix of what is heard, unless the edit changed since.
    fn fresh(&self) -> Option<&Preview> {
        let edit = self.edit_of(&self.heard)?;
        self.preview.as_ref().filter(|made| made.what == self.heard && made.edit == edit)
    }

    /// Another voice for a lane or a part of it, where that can be.
    fn order(&self, spot: &Spot, part: Option<(f64, f64)>) -> Option<Order> {
        let track = model::track(self.tracks(), &spot.track)?;
        (spot.row.is_some() || track.speaks()).then(|| track.order(spot.row.as_deref(), part))?
    }

    fn picked_order(&self) -> Option<Order> {
        let part = self.picked_part()?;
        self.order(part.spot.as_ref()?, Some((part.from, part.to)))
    }
}

fn editor(s: &mut AppState) -> &mut Editor {
    &mut s.redub.editor
}

/// Opens new tracks of the open file. False when an edit of it is there already, which stays.
pub(super) fn open(s: &mut AppState, project: Project) -> bool {
    if editor(s).project.is_some() {
        return false;
    }
    let e = editor(s);
    *e = Editor { project: Some(project), ..e.emptied() };
    e.read_peaks();
    true
}

/// The projects of the edits that can be opened again.
pub(super) fn edits(s: &AppState) -> impl Iterator<Item = &str> {
    let kept = s.redub.kept.iter().map(|kept| &kept.project);
    s.redub.editor.project.iter().chain(kept).map(|project| project.id.as_str())
}

fn preview_path(s: &AppState) -> Option<&PathBuf> {
    s.redub.editor.preview.as_ref().map(|made| &made.path)
}

fn playing(s: &AppState) -> bool {
    preview_path(s).is_some_and(|path| playbar::playing(s, path))
}

/// The player has the edit, playing or paused, at this time of it.
fn heard_at(s: &AppState) -> Option<f64> {
    let made = s.redub.editor.preview.as_ref()?;
    Some(made.from + playbar::heard_at(s, &made.path)?)
}

/// That is played or is on its way.
fn plays(s: &AppState, what: &Heard) -> bool {
    s.redub.editor.heard == *what && (playing(s) || fetching_mix(s))
}

/// The original or a result, by its short name, while the player holds it and not the edit.
fn other(s: &AppState) -> Option<String> {
    let now = s.playbar.now.as_ref().filter(|n| n.source == playbar::Source::Redub)?;
    if Some(&now.path) == preview_path(s) {
        return None;
    }
    Some(if redub::is_original(s, &now.path) { t("redub.ab_original") } else { t("redub.ab_result") })
}

/// The name of the one track or row that the player has instead of the mix.
fn alone(s: &AppState) -> Option<String> {
    let e = &s.redub.editor;
    let (key, row) = match &e.heard {
        Heard::Mix => return None,
        Heard::Track(key) => (key, None),
        Heard::Part(part) => {
            let spot = part.spot.as_ref()?;
            (&spot.track, spot.row.as_ref())
        }
    };
    let track = model::track(e.tracks(), key).filter(|_| heard_at(s).is_some())?;
    Some(row.and_then(|file| track.row(file)).map_or_else(|| track.name(), |row| row.name.clone()))
}

fn stop(s: &mut AppState) {
    if let Some(path) = preview_path(s).cloned() {
        playbar::stop_path(s, &[&path]);
    }
}

fn change(s: &mut AppState, f: impl FnOnce(&mut Vec<Track>)) {
    let e = editor(s);
    let Some(p) = &mut e.project else { return };
    let before = p.tracks.clone();
    f(&mut p.tracks);
    if p.tracks == before {
        return;
    }
    e.undo.push(before.clone());
    if e.undo.len() > UNDO_STEPS {
        e.undo.remove(0);
    }
    e.redo.clear();
    changed(s, &before);
}

/// What plays goes on with the change in it; a paused mix is stale. A part is picked as long as its sound is the same.
fn changed(s: &mut AppState, before: &[Track]) {
    let e = editor(s);
    let spot = match &e.picked {
        Some(Picked::Part(part)) => Some(part.spot.as_ref()),
        Some(Picked::Clip { spot, .. }) => Some(Some(spot)),
        None => None,
    };
    if spot.is_some_and(|spot| model::shown(before, spot) != model::shown(e.tracks(), spot)) {
        e.picked = None;
    }
    let part = matches!(e.heard, Heard::Part(_));
    let edit = e.edit_of(&e.heard);
    let gone = edit.is_none();
    if e.fresh().is_some() || !gone && e.asked.as_ref().map(|a| &a.edit) == edit.as_ref() {
        return;
    }
    if part || gone {
        stop(s);
        let e = editor(s);
        (e.heard, e.in_part, e.asked) = (Heard::Mix, false, None);
    } else if playing(s) {
        ask_preview(s, true);
    } else {
        stop(s);
    }
}

fn step(s: &mut AppState, back: bool) {
    let e = editor(s);
    let (from, to) = if back { (&mut e.undo, &mut e.redo) } else { (&mut e.redo, &mut e.undo) };
    if let (Some(tracks), Some(p)) = (from.pop(), &mut e.project) {
        let before = std::mem::replace(&mut p.tracks, tracks);
        to.push(before.clone());
        changed(s, &before);
    }
}

fn undo(s: &mut AppState) {
    step(s, true);
}

fn redo(s: &mut AppState) {
    step(s, false);
}

fn delete_picked(s: &mut AppState) {
    match editor(s).picked.clone() {
        Some(Picked::Part(Part { spot, from, to })) => change(s, |tracks| {
            let Some(spot) = &spot else {
                for t in tracks {
                    let under: Vec<String> = t.under().map(|r| r.file.clone()).collect();
                    t.cut(None, from, to);
                    under.iter().for_each(|file| t.cut(Some(file), from, to));
                }
                return;
            };
            if let Some(t) = model::track_mut(tracks, &spot.track) {
                t.cut(spot.row.as_deref(), from, to);
            }
        }),
        Some(Picked::Clip { spot, clip }) => {
            let lane = model::clips(s.redub.editor.tracks(), &spot).map_or(0, Vec::len);
            match (&spot.row, lane) {
                (Some(file), 1) => remove_row(s, &spot.track, file),
                (None, 1) if track_has_no_rows(s, &spot.track) => remove_track(s, &spot.track),
                _ => change(s, |tracks| {
                    if let Some(clips) = model::clips_mut(tracks, &spot).filter(|clips| clip < clips.len()) {
                        clips.remove(clip);
                    }
                }),
            }
        }
        None => {}
    }
}

fn track_has_no_rows(s: &AppState, key: &str) -> bool {
    model::track(s.redub.editor.tracks(), key).is_some_and(|t| t.rows.is_empty())
}

fn remove_track(s: &mut AppState, key: &str) {
    change(s, |tracks| tracks.retain(|t| t.key() != key));
}

fn remove_row(s: &mut AppState, track: &str, file: &str) {
    change(s, |tracks| {
        if let Some(t) = model::track_mut(tracks, track) {
            t.remove_row(file);
        }
    });
}

fn mute(s: &mut AppState, key: &str) {
    change(s, |tracks| {
        if let Some(t) = model::track_mut(tracks, key) {
            t.muted = !t.muted;
        }
    });
}

fn ask_preview(s: &mut AppState, play: bool) {
    let e = &s.redub.editor;
    let Some((id, edit)) = e.project.as_ref().map(|p| p.id.clone()).zip(e.edit_of(&e.heard)) else { return };
    let (method, params) = protocol::redub_tracks_preview(&id, &edit);
    match shell::request(s, method, params) {
        Some(req) => editor(s).asked = Some(Asked { req, edit, play }),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("redub.no_engine"))),
    }
}

/// The user pressed play and the mix is on its way.
pub(super) fn fetching_mix(s: &AppState) -> bool {
    s.redub.editor.asked.as_ref().is_some_and(|a| a.play)
}

fn toggle_play(s: &mut AppState) {
    listen(s, Heard::Mix);
}

/// Plays or pauses it; anything else of the edit that plays makes way. As in the bar: after a pause the queue plays
/// nothing by itself until the user presses play.
fn listen(s: &mut AppState, what: Heard) {
    if plays(s, &what) {
        if playing(s) {
            playbar::toggle_pause(s);
        } else {
            s.playbar.listening = false;
            editor(s).asked = None;
        }
        return;
    }
    let e = &s.redub.editor;
    let Some(total) = e.project.as_ref().map(Project::total).filter(|_| e.edit_of(&what).is_some()) else { return };
    if e.heard != what {
        stop(s);
        let e = editor(s);
        (e.heard, e.asked, e.in_part) = (what, None, false);
    }
    s.playbar.listening = true;
    let e = editor(s);
    match &e.heard {
        Heard::Part(_) if e.in_part => {}
        Heard::Part(part) => e.head = part.from,
        _ if e.head >= total - 0.05 => e.head = 0.0,
        _ => {}
    }
    if e.fresh().is_some() { play_from_head(s) } else { ask_preview(s, true) }
}

fn play_picked(s: &mut AppState) {
    if let Some(part) = s.redub.editor.picked_part() {
        listen(s, Heard::Part(part));
    }
}

fn play_from_head(s: &mut AppState) {
    let e = &s.redub.editor;
    let Some(made) = &e.preview else { return };
    let (path, at) = (made.path.clone(), (e.head - made.from) as f32);
    let part = matches!(made.what, Heard::Part(_));
    let video = !part && e.project.as_ref().is_some_and(|p| p.has_video);
    let (source, name) = redub::source(s);
    editor(s).in_part = part;
    if s.playbar.now.as_ref().is_some_and(|n| n.path == path) {
        playbar::seek(s, at);
        playbar::resume(s);
        return;
    }
    if let Err(e) = playbar::play(s, &path, name, Said::key("redub.what_mix"), playbar::Source::Redub) {
        editor(s).in_part = false;
        shell::toast(s, Tone::Danger, e);
        return;
    }
    playbar::set_video(s, &path, source.filter(|_| video));
    playbar::seek(s, at);
}

/// A played part does not go on outside of itself.
fn seek(s: &mut AppState, at: f64) {
    let e = editor(s);
    let total = e.project.as_ref().map_or(0.0, Project::total);
    e.head = at.clamp(0.0, total);
    if let Heard::Part(part) = &e.heard
        && !(part.from..part.to).contains(&e.head)
    {
        e.in_part = false;
        return stop(s);
    }
    if heard_at(s).is_some() {
        let e = &s.redub.editor;
        let at = e.head - e.preview.as_ref().map_or(0.0, |made| made.from);
        playbar::seek(s, at as f32);
    }
}

fn choose_audio(s: &mut AppState, to: To, at: Option<f64>) {
    if s.redub.editor.picking || s.redub.editor.adding.is_some() || s.shell.scripted() {
        return;
    }
    editor(s).picking = true;
    let exts = formats::import_extensions(s);
    let (title, filter) = (t("editor.pick_title"), t("redub.pick_filter"));
    std::thread::spawn(move || {
        let choice = rfd::FileDialog::new().set_title(title).add_filter(filter, &exts).pick_file();
        super::events::post(move |s| chosen(s, to, at, choice));
    });
}

/// What the file dialog answered.
fn chosen(s: &mut AppState, to: To, at: Option<f64>, choice: Option<PathBuf>) {
    editor(s).picking = false;
    if let Some(path) = choice {
        super::handoff::bring_in(s, vec![path], move |s, files| add(s, to, files, at));
    }
}

/// `at`: where it starts, else at the playhead.
fn add(s: &mut AppState, to: To, files: Vec<FullPath>, at: Option<f64>) {
    let Some(path) = files.into_iter().next() else { return };
    if s.redub.editor.adding.is_some() {
        return;
    }
    let personal = redub::file_is_personal(s, &path);
    if let Some(why) = licence::personal_only(s, Item::Result { personal }) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    let Some(p) = &s.redub.editor.project else { return };
    let head = s.redub.editor.head;
    let at = at.unwrap_or(if p.has_video && head >= p.duration - 0.05 { 0.0 } else { head });
    let at = at.min(if p.has_video { p.last_start() } else { f64::MAX });
    let (method, params) = protocol::redub_tracks_add(&p.id, &path);
    match shell::request(s, method, params) {
        Some(req) => editor(s).adding = Some(Adding { req, to, at, name: formats::file_name(&path), personal }),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("redub.no_engine"))),
    }
}

fn on_added(s: &mut AppState, got: TrackFile, asked: Adding) {
    let Adding { to, at, personal, name, .. } = asked;
    let (file, name, length) = (got.file, got.name.unwrap_or(name), got.duration_s);
    let new = if to == To::NewTrack { view::track_key(&file) } else { view::row_key(&file) };
    change(s, |tracks| match to {
        To::NewTrack => tracks.push(Track::added(file, name, at, length)),
        To::Row(key) => {
            if let Some(t) = model::track_mut(tracks, &key) {
                t.rows.push(Row { clips: vec![Clip::whole(file.clone(), at, length)], file, name, voice: None });
            }
        }
        To::Replace(spot) => {
            if let Some(t) = model::track_mut(tracks, &spot.track) {
                t.replace(spot.row.as_deref(), file, name, length);
            }
        }
    });
    let e = editor(s);
    if let Some(p) = &mut e.project {
        p.personal |= personal;
    }
    e.reveal = Some(new);
    e.read_peaks();
}

/// The order of a voice that waits or is being made is on the tracks from here on.
pub(super) fn voice_ordered(s: &mut AppState, item: u64) {
    editor(s).reveal = Some(view::job_key(item));
}

/// Puts a made voice into the edit it was ordered for, also when another file is open now.
pub(super) fn voice_made(s: &mut AppState, project: &str, order: &Order, voice_id: String, got: TrackFile) {
    let personal = licence::makes_personal(s);
    let name = got.name.unwrap_or_default();
    let put = |tracks: &mut Vec<Track>| {
        let track = model::track_mut(tracks, &order.track);
        track.is_some_and(|t| t.put_voice(order, got.file.clone(), name.clone(), voice_id))
    };
    let done = if let Some(p) = editor(s).project.as_ref().filter(|p| p.id == project) {
        let mut tracks = p.tracks.clone();
        let done = put(&mut tracks);
        if done {
            change(s, |now| *now = tracks);
            let e = editor(s);
            if let Some(p) = &mut e.project {
                p.personal |= personal;
            }
            e.reveal = Some(view::row_key(&got.file));
            e.read_peaks();
        }
        done
    } else if let Some(kept) = s.redub.kept.iter_mut().find(|k| k.project.id == project) {
        let done = put(&mut kept.project.tracks);
        kept.project.personal |= done && personal;
        done
    } else {
        false
    };
    if !done {
        shell::toast(s, Tone::Warning, tf("editor.voice_lost", &[("voice", &name)]));
    }
}

fn on_preview(s: &mut AppState, got: TracksPreview, asked: Asked) {
    let e = &s.redub.editor;
    if e.edit_of(&e.heard).as_ref() != Some(&asked.edit) {
        if asked.play {
            ask_preview(s, true);
        }
        return;
    }
    let what = e.heard.clone();
    let (path, from) = match &what {
        Heard::Part(part) => match crate::audio::cut_wav(&got.path, part.from, part.to) {
            Ok(path) => (path, part.from),
            Err(e) => {
                eprintln!("mimvox: a part of the mix could not be cut out: {e:#}");
                shell::toast(s, Tone::Danger, t("playbar.not_played"));
                return;
            }
        },
        _ => (got.path, 0.0),
    };
    stop(s);
    editor(s).preview = Some(Preview { what, edit: asked.edit, path, from });
    if asked.play {
        play_from_head(s);
    }
}

fn failed(s: &mut AppState, e: &EngineError) {
    if e.reason_is("tracks_gone") {
        stop(s);
        let e = editor(s);
        *e = e.emptied();
    }
    let why = redub::friendly_error(e);
    shell::toast(s, Tone::Danger, why);
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } => {
            if s.redub.editor.asked.as_ref().is_some_and(|a| a.req == *id)
                && let Some(asked) = editor(s).asked.take()
            {
                match result.clone().and_then(protocol::parse_result) {
                    Ok(got) => on_preview(s, got, asked),
                    Err(e) => failed(s, &e),
                }
            } else if s.redub.editor.adding.as_ref().is_some_and(|a| a.req == *id)
                && let Some(asked) = editor(s).adding.take()
            {
                match result.clone().and_then(protocol::parse_result) {
                    Ok(got) => on_added(s, got, asked),
                    Err(e) => failed(s, &e),
                }
            } else {
                from_file::on_answer(s, *id, result);
            }
        }
        EngineMsg::Exited { .. } => {
            editor(s).making = None;
            editor(s).asked = None;
            editor(s).adding = None;
        }
        _ => {}
    }
}

pub(super) fn export_request(s: &AppState, video: bool) -> Option<protocol::Request> {
    let p = s.redub.editor.project.as_ref()?;
    Some(protocol::redub_tracks_export(&p.id, &p.edit(), video, &formats::output_format(s)))
}

/// Also before the file is split.
fn has_video(s: &AppState) -> bool {
    s.redub
        .editor
        .project
        .as_ref()
        .map_or_else(|| redub::file_is_open(s) && redub::source_is_video(&s.redub), |p| p.has_video)
}

/// The video and the playhead, for its picture while the player holds nothing of it.
pub(super) fn still(s: &AppState) -> Option<(PathBuf, f32)> {
    (shown(s) && has_video(s)).then(|| redub::source(s).0.map(|path| (path, s.redub.editor.head as f32)))?
}

pub(super) fn personal(s: &AppState) -> bool {
    s.redub.editor.project.as_ref().is_some_and(|p| p.personal)
}

pub(super) fn shown(s: &AppState) -> bool {
    s.screen == crate::state::Screen::Redub && redub::splitting(s)
}

/// The played part ended, or the player went on to something else: the playhead goes back to its start.
fn part_ended(s: &mut AppState) -> bool {
    let e = &s.redub.editor;
    let Heard::Part(part) = &e.heard else { return false };
    let holds = |n: &playbar::Now| Some(&n.path) == preview_path(s) && n.status != playbar::Status::Ended;
    if !e.in_part || s.playbar.now.as_ref().is_some_and(holds) {
        return false;
    }
    let from = part.from;
    stop(s);
    let e = editor(s);
    (e.head, e.in_part) = (from, false);
    true
}

/// The playhead follows what plays; true when the part shown moved with it.
pub(super) fn settle(s: &mut AppState, tx: &mut Tx) -> bool {
    let mut moved = part_ended(s) | from_file::settle(s);
    if !shown(s) {
        return moved;
    }
    if let Some(key) = editor(s).reveal.take() {
        tx.scroll_into_view_in(view::LANES, key);
        moved = true;
    }
    if let Some(at) = heard_at(s) {
        let e = editor(s);
        moved |= at.floor() != e.head.floor();
        e.head = at;
        let (from, len) = e.window();
        if playing(s) {
            let e = editor(s);
            if e.view.is_some() && !(from..=from + len).contains(&at) {
                e.view = Some((at, len));
                moved = true;
            }
            tx.wake_at(((tx.clock() * 30.0).floor() + 1.0) / 30.0);
        }
    }
    place_head(&s.redub.editor);
    moved
}

pub(super) fn on_key(s: &mut AppState, ev: &KeyEvent, tx: &Tx) -> bool {
    if !shown(s) {
        return false;
    }
    match &ev.key {
        Key::Escape if s.redub.editor.menu.is_some() || s.redub.editor.voices.is_some() => {
            let e = editor(s);
            (e.menu, e.voices) = (None, None);
        }
        Key::Delete | Key::Backspace => delete_picked(s),
        Key::Command('z') if !ev.mods.shift => undo(s),
        Key::Command('z') => redo(s),
        Key::Command('y') if cfg!(not(target_os = "macos")) => redo(s),
        Key::Text(t) if t == " " && !(ev.mods.cmd || ev.mods.ctrl || ev.mods.alt) => {
            if !tx.key_repeat() {
                if other(s).is_some() {
                    playbar::toggle_pause(s);
                } else if heard_at(s).is_some() || fetching_mix(s) {
                    let what = s.redub.editor.heard.clone();
                    listen(s, what);
                } else {
                    toggle_play(s);
                }
            }
        }
        _ => return false,
    }
    true
}

static LANE_W: AtomicU32 = AtomicU32::new(0);

fn head_at() -> &'static rune::Live<[f32; 2]> {
    static L: OnceLock<rune::Live<[f32; 2]>> = OnceLock::new();
    L.get_or_init(|| rune::Live::new([-10_000.0, 0.0]))
}

fn place_head(e: &Editor) {
    let (from, len) = e.window();
    let w = f32::from_bits(LANE_W.load(Relaxed));
    let x = ((e.head - from) / len) as f32 * w;
    head_at().set([if (0.0..=w).contains(&x) { x } else { -10_000.0 }, 0.0]);
}

fn time_at(e: &Editor, x: f32, w: f32) -> f64 {
    let (from, len) = e.window();
    from + f64::from((x / w.max(1.0)).clamp(0.0, 1.0)) * len
}

/// Where on the scale, `w` points wide, a file at `at` of a track's row starts when it is let go.
fn landing(e: &Editor, at: PointerEvent, w: f32) -> Option<f64> {
    let p = e.project.as_ref()?;
    let time = time_at(e, at.x - (at.w - w), w);
    Some(if p.has_video { time.min(p.last_start()) } else { time })
}

/// The sound of the lane was added, so it can be moved.
fn moves(e: &Editor, spot: &Spot) -> bool {
    spot.row.is_some() || model::track(e.tracks(), &spot.track).is_some_and(|t| t.own.is_some())
}

/// The piece of added audio or of a changed voice there; a voice is in the lane of its track.
fn piece_at(e: &Editor, spot: &Spot, at: f64) -> Option<(Spot, usize)> {
    let find = |clips: &[Clip]| clips.iter().rposition(|c| c.start <= at && at < c.end());
    let track = model::track(e.tracks(), &spot.track)?;
    let voice = track.voices().filter(|_| spot.row.is_none());
    let voice = voice.filter_map(|r| Some((Spot::row(&spot.track, &r.file), find(&r.clips)?))).last();
    voice.or_else(|| {
        let clips = model::clips(e.tracks(), spot).filter(|_| moves(e, spot))?;
        Some((spot.clone(), find(clips)?))
    })
}

/// On the time scale: the playhead is moved by its knob; anything else is a part of all tracks.
fn drag_scale(s: &mut AppState, d: &Drag) {
    let e = editor(s);
    if d.phase == Phase::Down {
        let (from, len) = e.window();
        let knob = ((e.head - from) / len) as f32 * d.w;
        if d.y >= view::NUMBERS_H - 3.0 && (d.x - knob).abs() <= 8.0 {
            e.grab = Some(Grab::Playhead);
        }
    }
    if !matches!(e.grab, Some(Grab::Playhead)) {
        return drag_lane(s, None, d);
    }
    if d.cancelled() || d.phase == Phase::Up {
        e.grab = None;
    }
    drag_head(s, d);
}

/// `spot`: `None` for all tracks.
fn drag_lane(s: &mut AppState, spot: Option<&Spot>, d: &Drag) {
    let e = editor(s);
    let at = time_at(e, d.x, d.w);
    let Some(p) = &e.project else { return };
    if d.phase == Phase::Down {
        let clip = spot.filter(|spot| moves(e, spot) && !d.press_mods().shift).and_then(|spot| piece_at(e, spot, at));
        e.grab = Some(match clip {
            Some((spot, clip)) => Grab::Clip { spot, clip, by: 0.0 },
            None => Grab::Part(Part { spot: spot.cloned(), from: at, to: at }),
        });
        return;
    }
    let per_pt = e.window().1 / f64::from(d.w.max(1.0));
    let far = d.dx.abs() >= CLICK_PT;
    let grab = match e.grab.clone() {
        Some(Grab::Clip { spot, clip, .. }) => {
            let start = e.clip(&spot, clip).map_or(0.0, |c| c.start);
            let to = (start + f64::from(d.dx) * per_pt).clamp(0.0, p.last_start().max(start));
            Grab::Clip { spot, clip, by: if far { to - start } else { 0.0 } }
        }
        Some(Grab::Part(part)) => {
            let to = if far { at } else { part.from };
            Grab::Part(Part { to, ..part })
        }
        Some(Grab::Playhead) | None => return,
    };
    if d.phase == Phase::Move {
        e.grab = Some(grab);
        return;
    }
    e.grab = None;
    if d.cancelled() {
        return;
    }
    match grab {
        Grab::Clip { spot, clip, by } => {
            if by != 0.0 {
                change(s, |tracks| {
                    if let Some(c) = model::clips_mut(tracks, &spot).and_then(|clips| clips.get_mut(clip)) {
                        c.start += by;
                    }
                });
            }
            editor(s).picked = Some(Picked::Clip { spot, clip });
        }
        Grab::Part(Part { spot, from, to }) if from != to => {
            e.picked = Some(Picked::Part(Part { spot, from: from.min(to), to: from.max(to) }));
        }
        Grab::Playhead => {}
        Grab::Part(part) => {
            // A part that is listened to stays picked, to be heard again.
            let inside = |part: &Part| (part.from..part.to).contains(&at);
            let kept = e.in_part && matches!(&e.heard, Heard::Part(part) if inside(part));
            if !kept {
                let piece = part.spot.and_then(|spot| piece_at(e, &spot, at));
                e.picked = piece.map(|(spot, clip)| Picked::Clip { spot, clip });
            }
            seek(s, at);
        }
    }
}

fn drag_head(s: &mut AppState, d: &Drag) {
    let at = time_at(editor(s), d.x, d.w) as f32;
    scrub(s, (!d.cancelled()).then_some(at), d.cancelled() || d.phase == Phase::Up);
}

/// [`playbar::scrub`] of the edit, also before the player holds it. A played part does not go on outside of itself.
fn scrub(s: &mut AppState, at: Option<f32>, done: bool) {
    let e = &s.redub.editor;
    if let (Heard::Part(part), Some(at)) = (&e.heard, at)
        && !(part.from..part.to).contains(&f64::from(at))
    {
        editor(s).in_part = false;
        stop(s);
    }
    if heard_at(s).is_some() {
        let from = s.redub.editor.preview.as_ref().map_or(0.0, |made| made.from) as f32;
        playbar::scrub(s, at.map(|at| at - from), done);
    }
    if let Some(at) = at {
        let e = editor(s);
        e.head = f64::from(at).clamp(0.0, e.project.as_ref().map_or(0.0, Project::total));
        place_head(e);
    }
}

/// `about`: the time that stays where it is on the screen; else the playhead gets to the middle.
fn zoom(s: &mut AppState, by: f64, about: Option<f64>) {
    let e = editor(s);
    let Some(total) = e.project.as_ref().map(Project::total) else { return };
    let (from, len) = e.window();
    let new = (len * by).clamp(SHORTEST_VIEW_S.min(total), total);
    let start = match about {
        Some(at) => at - (at - from) / len * new,
        None if (from..=from + len).contains(&e.head) => e.head - new / 2.0,
        None => from + (len - new) / 2.0,
    };
    e.view = (new < total).then(|| (start.clamp(0.0, total - new), new));
}

/// The scale is `w` points wide at the end of the element under the pointer, after `head_w` points of names.
fn pinch(s: &mut AppState, ev: MagnifyEvent, head_w: f32, w: f32) -> bool {
    let at = time_at(editor(s), ev.x - head_w, w);
    zoom(s, 1.0 / f64::from((1.0 + ev.delta).clamp(0.5, 2.0)), Some(at));
    true
}

fn wheel(s: &mut AppState, ev: WheelEvent, head_w: f32, w: f32) -> bool {
    if cfg!(target_os = "macos") && ev.mods.cmd {
        let by = 2.0_f64.powf(f64::from(-ev.dy) / 120.0);
        let at = time_at(editor(s), ev.x - head_w, w);
        zoom(s, by.clamp(0.5, 2.0), Some(at));
        return true;
    }
    let e = editor(s);
    let Some(total) = e.project.as_ref().map(Project::total).filter(|_| e.view.is_some()) else { return false };
    if ev.dx.abs() <= ev.dy.abs() {
        return false;
    }
    let (from, len) = e.window();
    let from = from - f64::from(ev.dx) * len / f64::from(w.max(1.0));
    e.view = Some((from.clamp(0.0, total - len), len));
    true
}

/// Opens the menu of what is under the pointer. A picked part stays picked when the pointer is on it. `spot`: `None` on
/// the time scale, which has a menu only there.
fn open_menu(s: &mut AppState, spot: Option<&Spot>, at: PointerEvent) {
    let e = editor(s);
    if e.project.is_none() {
        return;
    }
    let time = time_at(e, at.x, at.w);
    let on_picked = e
        .picked_part()
        .is_some_and(|p| (p.spot.is_none() || p.spot.as_ref() == spot) && (p.from..p.to).contains(&time));
    if !on_picked {
        let Some(spot) = spot else { return };
        e.picked = piece_at(e, spot, time).map(|(spot, clip)| Picked::Clip { spot, clip });
    }
    (e.grab, e.voices) = (None, None);
    e.menu = Some(Menu { at: [at.window_x, at.window_y], spot: spot.cloned(), time });
}

fn ask_voice(s: &mut AppState, order: Option<Order>, under: Result<String, [f32; 2]>) {
    let Some(order) = order else { return };
    let e = editor(s);
    (e.menu, e.voices) = (None, Some(VoiceMenu { order, under, lacks: None }));
}

/// Asks for another file in the place of added audio, or for another voice in the place of a changed one.
fn replace_sound(s: &mut AppState, spot: &Spot, under: Result<String, [f32; 2]>) {
    let e = &s.redub.editor;
    if e.row(spot).is_some_and(|row| row.voice.is_some()) {
        let order = e.order(spot, None);
        ask_voice(s, order, under);
    } else {
        choose_audio(s, To::Replace(spot.clone()), None);
    }
}

/// The user picked the voice: what Convert voice needs is needed here too.
fn choose_voice(s: &mut AppState, id: &str) {
    if let Some(asked) = editor(s).voices.take() {
        use_voice(s, asked, id);
    }
}

fn use_voice(s: &mut AppState, asked: VoiceMenu, id: &str) {
    let Some(voice) = s.shell.voices.iter().find(|v| v.id == id).cloned() else { return };
    if licence::personal_only(s, Item::Voice(&voice)).is_some() {
        return;
    }
    if redub::convert_lacks(s, Some(&voice)).is_some() {
        editor(s).voices = Some(VoiceMenu { lacks: Some(id.to_owned()), ..asked });
        return;
    }
    if licence::asks_origin(s, id, licence::Pick::Nothing) {
        return;
    }
    if let Some((why, _)) = redub::render_blocker(s) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    let Some(p) = &s.redub.editor.project else { return };
    let clips: Vec<_> = asked.order.pieces.iter().map(Clip::wire).collect();
    let request = protocol::redub_tracks_voice(&p.id, &clips, id, s.speak.voice_match);
    redub::turn::change_voice(s, request, asked.order, &voice);
}

/// The user picks this voice for the picked part.
#[cfg(test)]
pub(super) fn pick_voice_for_test(s: &mut AppState, id: &str) {
    let order = s.redub.editor.picked_order();
    ask_voice(s, order, Ok(String::new()));
    choose_voice(s, id);
}

#[cfg(test)]
pub(super) fn voices_come_for_test(s: &mut AppState) {
    from_file::settle(s);
}

/// The user picks this file for the voice of the picked part.
#[cfg(test)]
pub(super) fn pick_voice_file_for_test(s: &mut AppState, path: &Path) {
    let order = s.redub.editor.picked_order();
    ask_voice(s, order, Ok(String::new()));
    let asked = editor(s).voices.take().unwrap();
    from_file::start(s, asked, vec![FullPath::full(path).unwrap()]);
}

#[cfg(test)]
impl Editor {
    pub(super) fn ask_for_test(&mut self, req: u64) {
        self.asked = Some(Asked { req, edit: Vec::new(), play: true });
    }
}

#[cfg(test)]
mod tests;
