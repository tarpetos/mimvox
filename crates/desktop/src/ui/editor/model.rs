//! The tracks of an edit: the pieces of sound on each, and the rows of added audio and changed voices under it.
use super::super::redub;
use super::super::theme::Palette;
use crate::engine::path::FullPath;
use crate::engine::protocol::{self, TrackClip, TrackEdit, TrackFile, TrackKind};
use crate::i18n::{t, tf};
use rune::Color;
use serde::{Deserialize, Serialize};
use std::hash::{Hash, Hasher};
use std::path::PathBuf;

/// Ends that are closer meet; a shorter piece is a leftover of the arithmetic.
const NEAR_S: f64 = 1e-6;
/// The engine changes the voice of no less sound.
pub(super) const SHORTEST_VOICE_S: f64 = 0.2;

/// A piece of a sound file of the project, in seconds.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Clip {
    pub file: String,
    pub start: f64,
    pub offset: f64,
    pub length: f64,
}

impl Clip {
    pub fn whole(file: String, start: f64, length: f64) -> Self {
        Clip { file, start, offset: 0.0, length }
    }

    pub fn end(&self) -> f64 {
        self.start + self.length
    }

    pub fn moved(self, by: f64) -> Self {
        Clip { start: self.start + by, ..self }
    }

    pub fn wire(&self) -> TrackClip {
        TrackClip { file: self.file.clone(), start_s: self.start, offset_s: self.offset, length_s: self.length }
    }
}

/// Takes what is between two times out of the clips.
pub(super) fn take(clips: &mut Vec<Clip>, from: f64, to: f64) -> Vec<Clip> {
    let mut taken = Vec::new();
    let mut left = Vec::with_capacity(clips.len() + 1);
    for c in clips.drain(..) {
        let (a, b) = (c.start.max(from), c.end().min(to));
        if b - a <= NEAR_S {
            left.push(c);
            continue;
        }
        let part =
            |start: f64, end: f64| Clip { start, offset: c.offset + start - c.start, length: end - start, ..c.clone() };
        if a - c.start > NEAR_S {
            left.push(part(c.start, a));
        }
        if c.end() - b > NEAR_S {
            left.push(part(b, c.end()));
        }
        taken.push(part(a, b));
    }
    *clips = left;
    taken
}

/// In the order of time, with pieces that follow each other in one file made one again.
fn join(clips: &mut Vec<Clip>) {
    clips.sort_by(|a, b| a.start.total_cmp(&b.start));
    clips.dedup_by(|next, last| {
        let near = |a: f64, b: f64| (a - b).abs() <= NEAR_S;
        let follows =
            next.file == last.file && near(last.end(), next.start) && near(last.offset + last.length, next.offset);
        if follows {
            last.length = next.end() - last.start;
        }
        follows
    });
}

pub(super) fn extent(clips: &[Clip]) -> Option<(f64, f64)> {
    let from = clips.iter().map(|c| c.start).min_by(f64::total_cmp)?;
    Some((from, clips.iter().map(Clip::end).fold(from, f64::max)))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(in crate::ui) enum Kind {
    Speaker,
    Music,
    Effects,
    /// Audio that the user added on a track of its own.
    Own,
}

impl From<TrackKind> for Kind {
    fn from(kind: TrackKind) -> Self {
        match kind {
            TrackKind::Speaker => Kind::Speaker,
            TrackKind::Music => Kind::Music,
            TrackKind::Effects => Kind::Effects,
        }
    }
}

/// A file that the user added, by the name it had.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Added {
    pub file: String,
    pub name: String,
}

/// What a changed voice replaced.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Changed {
    pub voice_id: String,
    /// Where the file starts beside the sound it was made of.
    at: f64,
    /// The sound it was made of, where it was.
    took: Vec<Clip>,
    /// The added audio that sound is of; `None` for the track's own.
    of: Option<Added>,
}

/// Custom audio under a track: a file the user added, or a part in another voice.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Row {
    /// Unique in the project.
    pub file: String,
    /// Of the file or of the voice.
    pub name: String,
    pub clips: Vec<Clip>,
    pub voice: Option<Changed>,
}

impl Row {
    /// How far a changed voice was moved from the sound it was made of.
    fn shift(&self) -> f64 {
        match (&self.voice, self.clips.first()) {
            (Some(v), Some(c)) => c.start - c.offset - v.at,
            _ => 0.0,
        }
    }

    /// A changed voice of the track's own sound: it is in the lane of the track.
    pub fn in_lane(&self) -> bool {
        self.voice.as_ref().is_some_and(|v| v.of.is_none())
    }

    fn is_added(&self, file: &str) -> bool {
        self.voice.is_none() && self.file == file
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(from = "SavedTrack")]
pub(in crate::ui) struct Track {
    pub kind: Kind,
    pub number: Option<u32>,
    pub muted: bool,
    /// The audio of a track of [`Kind::Own`].
    pub own: Option<Added>,
    pub clips: Vec<Clip>,
    pub rows: Vec<Row>,
}

/// Also as saved while added audio lay among the clips of a track.
#[derive(Deserialize)]
struct SavedTrack {
    kind: Kind,
    number: Option<u32>,
    muted: bool,
    #[serde(default)]
    own: Option<Added>,
    clips: Vec<SavedClip>,
    #[serde(default)]
    rows: Vec<Row>,
}

#[derive(Deserialize)]
struct SavedClip {
    #[serde(flatten)]
    clip: Clip,
    /// The name of the user's file.
    #[serde(default)]
    own: Option<String>,
}

impl From<SavedTrack> for Track {
    fn from(saved: SavedTrack) -> Self {
        let SavedTrack { kind, number, muted, own, clips, rows } = saved;
        let mut track = Track { kind, number, muted, own, clips: Vec::new(), rows };
        for SavedClip { clip, own } in clips {
            match own {
                None => track.clips.push(clip),
                Some(name) => match track.rows.iter_mut().find(|r| r.is_added(&clip.file)) {
                    Some(row) => row.clips.push(clip),
                    None => track.rows.push(Row { file: clip.file.clone(), name, clips: vec![clip], voice: None }),
                },
            }
        }
        track
    }
}

/// A lane: a track's own (no `row`), or that of a row under it, by its file.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub(in crate::ui) struct Spot {
    pub track: String,
    pub row: Option<String>,
}

impl Spot {
    pub fn lane(track: &str) -> Self {
        Spot { track: track.to_owned(), row: None }
    }

    pub fn row(track: &str, file: &str) -> Self {
        Spot { track: track.to_owned(), row: Some(file.to_owned()) }
    }

    /// Of elements on the screen.
    pub fn key(&self) -> &str {
        self.row.as_deref().unwrap_or(&self.track)
    }
}

/// A part of a track that is to get another voice.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Order {
    pub track: String,
    of: Option<Added>,
    /// The original sound of the part.
    pub pieces: Vec<Clip>,
    /// The new voice is heard this much later than the original sound was.
    shift: f64,
}

impl Order {
    pub fn length(&self) -> f64 {
        self.pieces.iter().map(|c| c.length).sum()
    }

    /// Where the new voice will be heard.
    pub fn span(&self) -> (f64, f64) {
        let (from, to) = extent(&self.pieces).unwrap_or_default();
        (from + self.shift, to + self.shift)
    }

    /// The new voice takes the place of some of this row.
    pub fn touches(&self, row: &Row) -> bool {
        let same = match &row.voice {
            Some(voice) => voice.of == self.of,
            None => self.of.as_ref().is_some_and(|added| row.is_added(&added.file)),
        };
        let (from, to) = self.span();
        same && row.clips.iter().any(|c| c.start < to - 0.02 && c.end() > from + 0.02)
    }

    /// The new voice takes the place of the whole row.
    pub fn covers(&self, row: &Row) -> bool {
        let (from, to) = self.span();
        self.touches(row) && row.clips.iter().all(|c| c.start > from - 0.02 && c.end() < to + 0.02)
    }
}

impl Track {
    pub fn added(file: String, name: String, start: f64, length: f64) -> Self {
        let clips = vec![Clip::whole(file.clone(), start, length)];
        Track { kind: Kind::Own, number: None, muted: false, own: Some(Added { file, name }), clips, rows: Vec::new() }
    }

    pub fn key(&self) -> String {
        match &self.own {
            Some(own) => own.file.clone(),
            None => format!("{:?}{}", self.kind, self.number.unwrap_or(0)).to_lowercase(),
        }
    }

    pub fn name(&self) -> String {
        match self.kind {
            Kind::Speaker => tf("editor.speaker", &[("n", &self.number.unwrap_or(1))]),
            Kind::Music => t("redub.track_music"),
            Kind::Effects => t("redub.track_effects"),
            Kind::Own => self.own.as_ref().map(|own| own.name.clone()).unwrap_or_default(),
        }
    }

    fn ink(&self, p: Palette) -> Color {
        match self.kind {
            Kind::Speaker => p.accent,
            Kind::Music => p.ok,
            Kind::Effects => p.warn,
            Kind::Own => rune::oklcha(0.74, 0.14, 325.0, 1.0),
        }
    }

    /// Grey while muted.
    pub fn shown_ink(&self, p: Palette) -> Color {
        if self.muted { p.text_faint } else { self.ink(p) }
    }

    /// Its own sound is speech, or can be.
    pub fn speaks(&self) -> bool {
        matches!(self.kind, Kind::Speaker | Kind::Own)
    }

    pub fn row(&self, file: &str) -> Option<&Row> {
        self.rows.iter().find(|r| r.file == file)
    }

    pub fn voices(&self) -> impl Iterator<Item = &Row> {
        self.rows.iter().filter(|r| r.in_lane())
    }

    pub fn under(&self) -> impl Iterator<Item = &Row> {
        self.rows.iter().filter(|r| !r.in_lane())
    }

    /// All that is heard of it.
    pub fn sound(&self) -> impl Iterator<Item = &Clip> {
        self.clips.iter().chain(self.rows.iter().flat_map(|r| &r.clips))
    }

    fn made_of<'a>(&'a self, of: Option<&'a Added>) -> impl Iterator<Item = &'a Row> {
        self.rows.iter().filter(move |r| r.voice.as_ref().is_some_and(|v| v.of.as_ref() == of))
    }

    /// The sound of a lane as it was before any change of its voice.
    fn originals(&self, of: Option<&Added>) -> Vec<Clip> {
        let lane = match of {
            None => Some(&self.clips),
            Some(added) => self.rows.iter().find(|r| r.is_added(&added.file)).map(|r| &r.clips),
        };
        let took = self.made_of(of).filter_map(|r| r.voice.as_ref()).flat_map(|v| &v.took);
        let mut all: Vec<Clip> = lane.into_iter().flatten().chain(took).cloned().collect();
        join(&mut all);
        all
    }

    /// Another voice for a lane, or for a part of it, made of the original sound. `None` without enough of it.
    pub fn order(&self, row: Option<&str>, part: Option<(f64, f64)>) -> Option<Order> {
        let whole = |added: Option<Added>| (self.originals(added.as_ref()), added, 0.0);
        // A voice that has taken all of the lane may have been moved since.
        let mut voices = self.voices();
        let only = voices.next().filter(|_| self.clips.is_empty() && voices.next().is_none());
        let row = row.or(only.map(|r| r.file.as_str()));
        let (mut pieces, of, shift) = match row.map(|file| self.row(file)) {
            None => whole(None),
            Some(row) => {
                let row = row?;
                match &row.voice {
                    None => whole(Some(Added { file: row.file.clone(), name: row.name.clone() })),
                    Some(v) => (v.took.clone(), v.of.clone(), row.shift()),
                }
            }
        };
        if let Some((from, to)) = part {
            pieces = take(&mut pieces, from - shift, to - shift);
        }
        let order = Order { track: self.key(), of, pieces, shift };
        (order.length() >= SHORTEST_VOICE_S).then_some(order)
    }

    /// The made voice takes the place of the sound it was ordered for, and of voices made of that sound before. False
    /// when nothing is left of that sound.
    pub fn put_voice(&mut self, order: &Order, file: String, name: String, voice_id: String) -> bool {
        let spans: Vec<(f64, f64)> = order.pieces.iter().map(|c| (c.start, c.end())).collect();
        let take_all = |clips: &mut Vec<Clip>| -> Vec<Clip> {
            spans.iter().flat_map(|(from, to)| take(clips, *from, *to)).collect()
        };
        let mut place = None;
        let mut took = Vec::new();
        if order.of.is_none() {
            took = take_all(&mut self.clips);
        }
        for (i, row) in self.rows.iter_mut().enumerate() {
            if order.of.as_ref().is_some_and(|added| row.is_added(&added.file)) {
                took.extend(take_all(&mut row.clips));
                if row.clips.is_empty() {
                    place.get_or_insert(i);
                }
            } else if let Some(v) = row.voice.as_mut().filter(|v| v.of == order.of) {
                let given = take_all(&mut v.took);
                if given.is_empty() {
                    continue;
                }
                took.extend(given);
                if v.took.is_empty() {
                    place.get_or_insert(i);
                }
                let at = v.at;
                let cut = |c: Clip| {
                    let by = c.start - c.offset - at;
                    let mut left = vec![c.moved(-by)];
                    take_all(&mut left);
                    left.into_iter().map(move |c| c.moved(by))
                };
                row.clips = row.clips.drain(..).flat_map(cut).collect();
            }
        }
        let Some((from, to)) = extent(&order.pieces).filter(|_| !took.is_empty()) else { return false };
        self.rows.retain(|r| match &r.voice {
            Some(v) => !v.took.is_empty(),
            None => !r.clips.is_empty(),
        });
        join(&mut took);
        // What was deleted while the voice was being made stays deleted.
        let mut deleted = order.pieces.clone();
        for c in &took {
            take(&mut deleted, c.start, c.end());
        }
        let mut clips = vec![Clip::whole(file.clone(), from, to - from)];
        for c in &deleted {
            take(&mut clips, c.start, c.end());
        }
        let clips = clips.into_iter().map(|c| c.moved(order.shift)).collect();
        let voice = Some(Changed { voice_id, at: from, took, of: order.of.clone() });
        let place = place.unwrap_or(self.rows.len()).min(self.rows.len());
        self.rows.insert(place, Row { file, name, clips, voice });
        true
    }

    /// Added audio goes; a changed voice gives the original sound back.
    pub fn remove_row(&mut self, file: &str) {
        let Some(i) = self.rows.iter().position(|r| r.file == file) else { return };
        let Some(Changed { took, of, .. }) = self.rows.remove(i).voice else { return };
        let clips = match of {
            None => &mut self.clips,
            Some(added) => {
                let there = self.rows.iter().position(|r| r.is_added(&added.file));
                let at = there.unwrap_or_else(|| {
                    self.rows.insert(i, Row { file: added.file, name: added.name, clips: Vec::new(), voice: None });
                    i
                });
                &mut self.rows[at].clips
            }
        };
        clips.extend(took);
        join(clips);
    }

    /// Cuts a part out of a lane, with the voices in it. An added file goes with the last of its sound; the row of its
    /// changed voice stays, to bring the original back.
    pub fn cut(&mut self, row: Option<&str>, from: f64, to: f64) {
        match row {
            None => {
                take(&mut self.clips, from, to);
                for row in self.rows.iter_mut().filter(|r| r.in_lane()) {
                    let by = row.shift();
                    take(&mut row.clips, from, to);
                    if let Some(v) = &mut row.voice {
                        take(&mut v.took, from - by, to - by);
                    }
                }
                self.rows.retain(|r| !r.in_lane() || !r.clips.is_empty());
            }
            Some(file) => {
                if let Some(row) = self.rows.iter_mut().find(|r| r.file == file) {
                    take(&mut row.clips, from, to);
                }
                self.rows.retain(|r| r.voice.is_some() || !r.clips.is_empty());
            }
        }
    }

    /// Another file in the place of added audio, from where that started.
    pub fn replace(&mut self, row: Option<&str>, file: String, name: String, length: f64) {
        let start = |clips: &[Clip]| extent(clips).map_or(0.0, |(from, _)| from);
        let clip = |start: f64| vec![Clip::whole(file.clone(), start, length)];
        match row {
            None if self.own.is_some() => {
                self.clips = clip(start(&self.originals(None)));
                self.rows.retain(|r| !r.in_lane());
                self.own = Some(Added { file, name });
            }
            None => {}
            Some(old) => {
                if let Some(row) = self.rows.iter_mut().find(|r| r.is_added(old)) {
                    row.clips = clip(start(&row.clips));
                    (row.file, row.name) = (file, name);
                }
            }
        }
    }
}

pub(super) fn track<'a>(tracks: &'a [Track], key: &str) -> Option<&'a Track> {
    tracks.iter().find(|t| t.key() == key)
}

pub(super) fn track_mut<'a>(tracks: &'a mut [Track], key: &str) -> Option<&'a mut Track> {
    tracks.iter_mut().find(|t| t.key() == key)
}

pub(super) fn clips<'a>(tracks: &'a [Track], spot: &Spot) -> Option<&'a Vec<Clip>> {
    let track = track(tracks, &spot.track)?;
    match &spot.row {
        None => Some(&track.clips),
        Some(file) => track.row(file).map(|r| &r.clips),
    }
}

/// All that a lane shows, or all tracks do.
pub(super) fn shown<'a>(tracks: &'a [Track], spot: Option<&Spot>) -> Vec<&'a Clip> {
    match spot {
        None => tracks.iter().flat_map(Track::sound).collect(),
        Some(spot) => {
            let voices = track(tracks, &spot.track).filter(|_| spot.row.is_none()).into_iter().flat_map(Track::voices);
            clips(tracks, spot).into_iter().flatten().chain(voices.flat_map(|r| &r.clips)).collect()
        }
    }
}

pub(super) fn clips_mut<'a>(tracks: &'a mut [Track], spot: &Spot) -> Option<&'a mut Vec<Clip>> {
    let track = track_mut(tracks, &spot.track)?;
    match &spot.row {
        None => Some(&mut track.clips),
        Some(file) => track.rows.iter_mut().find(|r| r.file == *file).map(|r| &mut r.clips),
    }
}

/// Every file whose waveform can be shown, also after a step back.
pub(super) fn files(tracks: &[Track]) -> impl Iterator<Item = &str> {
    let took = tracks.iter().flat_map(|t| &t.rows).filter_map(|r| r.voice.as_ref()).flat_map(|v| &v.took);
    tracks.iter().flat_map(Track::sound).chain(took).map(|c| c.file.as_str())
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(in crate::ui) struct Project {
    pub id: String,
    pub folder: PathBuf,
    /// Of the recording.
    pub duration: f64,
    pub has_video: bool,
    /// Holds something made in Personal mode.
    pub personal: bool,
    pub tracks: Vec<Track>,
}

impl Project {
    pub fn new(made: protocol::TracksProject, personal: bool) -> Self {
        let whole = |sound: TrackFile| Clip::whole(sound.file, 0.0, sound.duration_s);
        let tracks = made.tracks.into_iter().map(|t| Track {
            kind: t.track.into(),
            number: t.number,
            muted: false,
            own: None,
            clips: vec![whole(t.sound)],
            rows: Vec::new(),
        });
        Project {
            id: made.id,
            folder: made.folder,
            duration: made.duration_s,
            has_video: made.has_video,
            personal,
            tracks: tracks.collect(),
        }
    }

    pub fn in_folder(self, folder: PathBuf) -> Self {
        Self { folder, ..self }
    }

    /// Whether the engine still has its files.
    pub fn is_there(&self) -> bool {
        FullPath::full(&self.folder).is_ok_and(|f| f.is_dir())
    }

    /// Sound added past the end makes a recording longer, not a video.
    pub fn total(&self) -> f64 {
        let ends = self.tracks.iter().flat_map(Track::sound).map(Clip::end);
        if self.has_video { self.duration } else { ends.fold(self.duration, f64::max) }
    }

    /// The last time at which added audio can start.
    pub fn last_start(&self) -> f64 {
        if self.has_video { (self.duration - 0.1).max(0.0) } else { self.total() }
    }

    pub fn edit(&self) -> Vec<TrackEdit> {
        let edit = |t: &Track| TrackEdit { muted: t.muted, clips: t.sound().map(Clip::wire).collect() };
        self.tracks.iter().map(edit).collect()
    }
}

/// Changes when anything that is saved does.
pub(super) fn hash(p: &Project, h: &mut impl Hasher) {
    let clips = |clips: &[Clip], h: &mut _| {
        clips.len().hash(h);
        for c in clips {
            (&c.file, c.start.to_bits(), c.offset.to_bits(), c.length.to_bits()).hash(h);
        }
    };
    (&p.id, p.personal).hash(h);
    for t in &p.tracks {
        (t.kind, t.number, t.muted, t.key(), t.rows.len()).hash(h);
        clips(&t.clips, h);
        for r in &t.rows {
            (&r.file, &r.name).hash(h);
            clips(&r.clips, h);
            clips(r.voice.as_ref().map(|v| v.took.as_slice()).unwrap_or_default(), h);
        }
    }
}

/// What a badge has room for.
pub(super) fn short(name: &str) -> String {
    const ROOM: f32 = 62.0;
    if redub::about_w(name, 11.0) <= ROOM {
        return name.to_owned();
    }
    let mut cut: String = name.to_owned();
    while !cut.is_empty() && redub::about_w(&cut, 11.0) > ROOM - 9.0 {
        cut.pop();
    }
    format!("{}…", cut.trim_end())
}
