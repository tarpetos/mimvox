use super::super::components::{Button, Tone, accent_glass, icon_button_if, icon_el, icons, status_dot, well};
use super::super::redub::turn::VoiceJob;
use super::super::theme::{Palette, motion, radius, ty};
use super::super::{formats, handoff, playbar, redub, setuprun, shell, speak};
use super::model::{self, Clip, Row, Spot, Track};
use super::*;
use rune::{Align, Color, Cx, El, Shape, TextStyle, col, el, row, text};

const RULER_H: f32 = 28.0;
/// Of the ruler, for its numbers; the playhead starts under them.
pub(super) const NUMBERS_H: f32 = 17.0;
const LANE_MIN_H: f32 = 56.0;
const LANE_GAP: f32 = 6.0;
/// Of added audio, its changed voice and the button that adds a track.
const ROW_H: f32 = 30.0;
/// Of a voice under the buttons of its track.
const CHIP_H: f32 = 24.0;
const CHIP_GAP: f32 = 4.0;
const STRIP_W: f32 = 4.0;
const HEAD_PAD: f32 = 10.0;
const BUTTON_GAP: f32 = 5.0;
const EXPORT_H: f32 = 34.0;

pub(super) const RULER: &str = "ed-ruler";
pub(super) const LANES: &str = "ed-lanes";
const TOOLS: &str = "ed-tools";
pub(in crate::ui) const TOOLBAR: &str = "ed-toolbar";

pub(super) const WHEEL_KEY: &str = if cfg!(target_os = "macos") { "Cmd" } else { "Ctrl" };

pub(super) fn track_key(key: &str) -> String {
    format!("ed-track-{key}")
}

pub(super) fn row_key(file: &str) -> String {
    format!("ed-sub-{file}")
}

/// Of a voice that is being made: the item of the queue, or `None` while a file becomes a voice first.
pub(super) fn job_key(item: Option<u64>) -> String {
    format!("ed-voice-job-{}", item.unwrap_or_default())
}

struct Bar {
    peaks: Arc<Peaks>,
    start: f64,
    offset: f64,
    length: f64,
    ink: Color,
    back: Color,
}

struct Lane {
    from: f64,
    len: f64,
    bars: Vec<Bar>,
    part: Option<(f64, f64)>,
    part_ink: Color,
}

/// Whether another piece ends where this one starts, and another starts where it ends.
fn joins(bars: &[Bar], k: usize) -> (bool, bool) {
    let near = |a: f64, b: f64| (a - b).abs() < 0.001;
    let (from, to) = (bars[k].start, bars[k].start + bars[k].length);
    let other = |meets: &dyn Fn(&Bar) -> bool| bars.iter().enumerate().any(|(i, b)| i != k && meets(b));
    (other(&|b| near(b.start + b.length, from)), other(&|b| near(b.start, to)))
}

fn draw(l: &Lane, [w, h]: [f32; 2]) -> Shape {
    let x = |t: f64| ((t - l.from) / l.len * f64::from(w)) as f32;
    let per_pt = l.len / f64::from(w);
    let mut shape = Shape::new();
    for (k, b) in l.bars.iter().enumerate() {
        let (before, after) = joins(&l.bars, k);
        let edge = |at: f32, joined: bool| if joined { at.round() } else { at };
        let (a, z) = (edge(x(b.start), before).max(0.0), edge(x(b.start + b.length), after).min(w));
        if z <= a {
            continue;
        }
        let round = |joined: bool| if joined { 0.0 } else { radius::SMALL };
        let (left, right) = (round(before), round(after));
        shape = shape.rounded_rect_corners([a, 0.0, z - a, h], [left, right, right, left], b.back);
        for i in a.ceil() as u32..z.floor() as u32 {
            let at = (l.from + f64::from(i) * per_pt - b.start + b.offset) * PEAKS_PER_S;
            let (most, usual) = b.peaks.heights(at, at + per_pt * PEAKS_PER_S);
            for (height, ink) in [(most, b.ink.alpha(0.5)), (usual, b.ink)] {
                let tall = (height * (h - 10.0_f32.min(h * 0.25))).max(1.0);
                shape = shape.rect([i as f32, (h - tall) / 2.0, 1.0, tall], ink);
            }
        }
    }
    if let Some((from, to)) = l.part {
        let (a, z) = (x(from).max(0.0), x(to).min(w));
        if z > a {
            shape = shape
                .rect([a, 0.0, z - a, h], l.part_ink.alpha(0.22))
                .rect([a, 0.0, 1.5, h], l.part_ink)
                .rect([z - 1.5, 0.0, 1.5, h], l.part_ink);
        }
    }
    shape
}

/// Next to the sound that the track came with.
fn voice_ink(p: Palette, track: &Track) -> Color {
    if track.muted { p.text_faint } else { rune::oklcha(0.84, 0.09, 185.0, 1.0) }
}

/// The picked part, also while it is being picked, where it covers this lane; `None` for the time scale.
fn part_on(e: &Editor, spot: Option<&Spot>) -> Option<(f64, f64)> {
    let part = match (&e.grab, &e.picked) {
        (Some(Grab::Part(part)), _) | (None, Some(Picked::Part(part))) => part,
        _ => return None,
    };
    let here = part.spot.is_none() || part.spot.as_ref() == spot;
    here.then(|| (part.from.min(part.to), part.from.max(part.to)))
}

/// `voices`: those in the lane of a track; `jobs`: the voices that are being made for this lane.
#[allow(clippy::too_many_arguments)]
fn lane(
    s: &AppState,
    p: Palette,
    track: &Track,
    spot: Spot,
    clips: &[Clip],
    voices: &[&Row],
    jobs: &[&VoiceJob],
    w: f32,
) -> El {
    let e = &s.redub.editor;
    let (ink, faint) = (track.shown_ink(p), track.muted);
    let (from, len) = e.window();
    let custom = moves(e, &spot);
    let by = |spot: &Spot, k: usize| match &e.grab {
        Some(Grab::Clip { spot: at, clip, by }) if (at, *clip) == (spot, k) => *by,
        _ => 0.0,
    };
    let on =
        |spot: &Spot, k: usize| matches!(&e.picked, Some(Picked::Clip { spot: at, clip }) if (at, *clip) == (spot, k));
    let bar = |spot: &Spot, k: usize, c: &Clip, ink: Color, back: f32| Bar {
        peaks: e.peaks.get(&c.file).cloned().unwrap_or_default(),
        start: c.start + by(spot, k),
        offset: c.offset,
        length: c.length,
        ink,
        back: ink.alpha(if on(spot, k) { 0.42 } else { back }),
    };
    let back = if custom { 0.2 } else { 0.08 };
    let mut bars: Vec<Bar> = clips.iter().enumerate().map(|(k, c)| bar(&spot, k, c, ink, back)).collect();
    let mut tags = Vec::new();
    for voice in voices {
        let at = Spot::row(&spot.track, &voice.file);
        let new = voice.clips.iter().enumerate().map(|(k, c)| bar(&at, k, c, voice_ink(p, track), 0.14));
        let first = bars.len();
        bars.extend(new);
        if (clips.is_empty() && voices.len() == 1) || jobs.iter().any(|job| job.order.touches(voice)) {
            continue;
        }
        tags.extend(bars[first..].iter().filter_map(|b| {
            let x = |t: f64| (((t - from) / len) as f32 * w).clamp(0.0, w);
            let (a, z) = (x(b.start), x(b.start + b.length));
            (z - a >= 48.0).then(|| voice_tag(p, voice, a, z - a))
        }));
    }
    tags.extend(jobs.iter().map(|job| making(p, voice_ink(p, track), job, (from, len), w)));
    let drawn = Lane { from, len, bars, part: part_on(e, Some(&spot)), part_ink: p.text };
    let menu = spot.clone();
    el().key(format!("ed-lane-{}", spot.key()))
        .grow(1.0)
        .min_w(0.0)
        .h_full()
        .on_secondary_press_local(move |s: &mut AppState, at, _| open_menu(s, Some(&menu), at))
        .on_drag(move |s: &mut AppState, d: &mut Drag, _| drag_lane(s, Some(&spot), d))
        .child(rune::canvas_with(move |size, _| draw(&drawn, size)).w_full().h_full().a11y_hidden().opacity(if faint {
            0.4
        } else {
            1.0
        }))
        .children(tags)
}

/// A part of a lane that gets another voice: how far it is, and what it does as far as there is room to say it.
fn making(p: Palette, ink: Color, job: &VoiceJob, (from, len): (f64, f64), w: f32) -> El {
    let x = |t: f64| (((t - from) / len) as f32 * w).clamp(0.0, w);
    let (a, b) = job.order.span();
    let (a, b) = (x(a), x(b));
    let room = b - a - 20.0;
    let share = job.part.unwrap_or(0.0).clamp(0.0, 1.0);
    let short = match job.part {
        Some(_) => format!("{} · {:.0}%", job.voice, share * 100.0),
        None => job.voice.clone(),
    };
    let fits = |words: &String| redub::about_w(words, ty::CAPTION.size) * 1.15 <= room;
    let long = if job.item.is_some() { format!("{} · {}", job.voice, job.said) } else { job.said.clone() };
    let words = [long, short, job.voice.clone()].into_iter().find(fits);
    let words = words.or_else(|| (room >= 28.0).then(|| job.voice.clone()));
    let tag = words.map(|words| {
        let words = text(words).key("ed-making-name").font(ty::CAPTION).color(p.text).truncate();
        let tag = row().h(18.0).max_w(room + 12.0).px(6.0).center_y().radius(radius::SMALL);
        el().pin(Some(4.0), Some(4.0), None, None).child(tag.fill(p.shadow.alpha(0.55)).child(words))
    });
    let bar = el().pin(Some(0.0), None, Some(0.0), Some(0.0)).h(3.0).fill(ink.alpha(0.25));
    el().key(format!("ed-making-{}", job.item.unwrap_or_default()))
        .pin(Some(a), Some(0.0), None, Some(0.0))
        .w((b - a).max(2.0))
        .clip_rounded(2.0)
        .inert()
        .a11y_hidden()
        .fill(p.shadow.alpha(0.35))
        .child(el().pin(Some(0.0), Some(0.0), None, Some(0.0)).w_frac(share).fill(ink.alpha(0.16)))
        .child(bar.child(el().pin(Some(0.0), Some(0.0), None, Some(0.0)).w_frac(share).fill(ink)))
        .children(tag)
}

/// The name of a voice on its sound, `room` points wide from `x` on.
fn voice_tag(p: Palette, voice: &Row, x: f32, room: f32) -> El {
    let name = text(voice.name.clone()).key("ed-tag-name").font(ty::CAPTION).color(p.text).truncate();
    let tag = row().h(18.0).max_w(room - 8.0).px(6.0).center_y().radius(radius::SMALL).fill(p.shadow.alpha(0.55));
    el().key(format!("ed-tag-{}", voice.file))
        .pin(Some(x + 4.0), Some(4.0), None, None)
        .inert()
        .a11y_hidden()
        .child(tag.child(name))
}

/// Over the place that takes the file held over it: a line where the file will start, with the time.
fn drop_here(e: &Editor, p: Palette, head_w: f32, w: f32, words: String, at: Option<f64>) -> El {
    let all = Some(0.0);
    let area = el()
        .key("ed-drop")
        .pin(all, all, all, all)
        .radius(radius::CONTROL)
        .fill(p.accent.alpha(0.13))
        .border(2.0, p.accent);
    let chip = |words: String| {
        let words = text(words).key("ed-drop-words-name").font(ty::LABEL).color(p.text).truncate().max_w(w * 0.45);
        let back = rune::oklcha(0.2, 0.03, 255.0, 1.0);
        el().px(12.0).py(4.0).radius(13.0).fill(back).border(1.0, p.accent).child(words)
    };
    let Some(at) = at else {
        return area.child(row().pin(Some(head_w + 16.0), all, None, all).center_y().child(chip(words)));
    };
    let words = format!("{words} · {}", playbar::clock(at as f32));
    let words_w = (redub::about_w(&words, ty::LABEL.size) * 1.15).min(w * 0.45) + 40.0;
    let (from, len) = e.window();
    let place = |time: f64| ((time - from) / len) as f32 * w;
    let (x, head) = (place(at), place(e.head));
    let clear = |a: f32| a >= 0.0 && a + words_w <= w && !(a..=a + words_w).contains(&head);
    let right = clear(x) || (!clear(x - words_w) && x < w / 2.0);
    let words = if right {
        row().pin(Some(head_w + x + 10.0), all, None, all)
    } else {
        row().pin(None, all, Some(w - x + 10.0), all)
    }
    .center_y()
    .child(chip(words));
    let line = el().key("ed-drop-line").pin(Some(head_w + x - 1.0), all, None, all).w(2.0).fill(p.accent);
    area.child(line).child(words)
}

/// How many voices a track has in its lane, and how many rows under it.
#[derive(Clone, Copy)]
struct Holds {
    voices: usize,
    rows: usize,
}

/// The job that changes the voice of this row under a track.
fn on_row<'a>(track: &Track, row: &Row, jobs: &'a [VoiceJob]) -> Option<&'a VoiceJob> {
    let key = track.key();
    jobs.iter().find(|job| job.order.track == key && job.order.touches(row))
}

/// The jobs of a track that no row under it shows.
fn in_head<'a>(track: &Track, jobs: &'a [VoiceJob]) -> Vec<&'a VoiceJob> {
    let key = track.key();
    let under = |job: &VoiceJob| track.under().any(|row| job.order.touches(row));
    jobs.iter().filter(|job| job.order.track == key && !under(job)).collect()
}

impl Holds {
    fn of(track: &Track, jobs: &[VoiceJob]) -> Self {
        let mut jobs = in_head(track, jobs);
        let mut voices = 0;
        for voice in track.voices() {
            voices += 1;
            if let Some(k) = jobs.iter().position(|job| job.order.covers(voice)) {
                jobs.remove(k);
            }
        }
        Holds { voices: voices + jobs.len(), rows: track.under().count() }
    }

    /// The lane of a track, where lanes are `h` high: its voices need room under the buttons.
    fn lane_h(self, h: f32) -> f32 {
        let voices = self.voices as f32 * (CHIP_H + CHIP_GAP);
        if self.voices == 0 { h } else { h.max(LANE_MIN_H + 8.0 + voices) }
    }

    fn height(self, h: f32) -> f32 {
        self.lane_h(h) + self.rows as f32 * ROW_H + LANE_GAP
    }
}

/// The height of the tracks' own lanes: they share what the rows under them leave of the list. Lanes that do not all
/// fit are as high as leaves one cut in half at the end of the list.
fn lane_h(tracks: &[Holds], list: f32) -> f32 {
    let mut share = LANE_MIN_H.max(list);
    // Lanes that need more than their share leave less to the others.
    for _ in 0..=tracks.len() {
        let over = tracks.iter().map(|t| t.height(share)).sum::<f32>() - LANE_GAP - list;
        let sharing = tracks.iter().filter(|t| t.lane_h(share) <= share).count();
        if over <= 0.5 || sharing == 0 {
            break;
        }
        share -= over / sharing as f32;
    }
    if share >= LANE_MIN_H {
        return share;
    }
    let cuts = |h: f32| {
        let mut top = 0.0;
        tracks.iter().any(|t| {
            let shown = (list - top) / t.lane_h(h);
            top += t.height(h);
            (0.42..0.58).contains(&shown)
        })
    };
    (0..40).map(|more| LANE_MIN_H + more as f32).find(|h| cuts(*h)).unwrap_or(LANE_MIN_H)
}

fn button_d(lane: f32) -> f32 {
    (26.0 + (lane - 70.0) * 0.07).clamp(26.0, 34.0)
}

/// As wide as the buttons of a speaker with their margins.
fn head_w(lane: f32) -> f32 {
    STRIP_W + 2.0 * HEAD_PAD + 5.0 * button_d(lane) + 4.0 * BUTTON_GAP
}

fn name_font(lane: f32) -> TextStyle {
    let size = (14.0 + (lane - 70.0) * 0.035).clamp(14.0, 20.0);
    TextStyle::new(size, 700.0).lh((size * 1.3).round())
}

/// The coloured edge of a track, which goes on along its rows.
fn strip(ink: Color) -> El {
    el().pin(Some(0.0), Some(0.0), None, Some(0.0)).w(STRIP_W).fill(ink)
}

fn edge(p: Palette) -> El {
    el().pin(None, Some(0.0), Some(0.0), Some(0.0)).w(1.0).fill(p.well_rim)
}

fn head(s: &AppState, p: Palette, track: &Track, jobs: &[&VoiceJob], lane: f32) -> El {
    let e = &s.redub.editor;
    let key = track.key();
    let ink = track.shown_ink(p);
    let picked = e.picked_part().is_some_and(|part| part.spot == Some(Spot::lane(&key)));
    let b = button_d(lane);
    let sized = |button: El| button.size(b, b).radius(b / 2.0);
    let what = Heard::Track(key.clone());
    let on = plays(s, &what);
    let can_play = e.sounds(&what);
    let id = |what: &str| format!("ed-{what}-{key}");
    let play = if on {
        playbar::round_button(p, &id("play"), &icons::PAUSE, &t("redub.pause"), true, move |s| listen(s, what.clone()))
            .checked(true)
    } else {
        icon_button_if(p, &id("play"), &icons::PLAY, &t("editor.play_track"), can_play, move |s| {
            listen(s, what.clone());
        })
    };
    let of = key.clone();
    let mute = if track.muted {
        playbar::round_button(p, &id("mute"), &MUTED, &t("editor.unmute"), true, move |s| mute(s, &of)).checked(true)
    } else {
        icon_button_if(p, &id("mute"), &icons::VOLUME, &t("editor.mute"), true, move |s| mute(s, &of))
    };
    let voice = track.speaks().then(|| {
        let (spot, under) = (Spot::lane(&key), id("voice"));
        let free = e.order(&spot, None).is_some();
        icon_button_if(p, &id("voice"), &icons::USER, &t("editor.voice_help"), free, move |s| {
            let order = s.redub.editor.order(&spot, None);
            ask_voice(s, order, Ok(under.clone()));
        })
    });
    let of = key.clone();
    let add = icon_button_if(p, &id("add"), &icons::PLUS, &t("editor.add"), e.adding.is_none(), move |s| {
        choose_audio(s, To::Row(of.clone()), None);
    });
    let of = key.clone();
    let remove = icon_button_if(p, &id("remove"), &icons::TRASH, &t("editor.remove"), true, move |s| {
        remove_track(s, &of);
    });
    let name = text(track.name())
        .key("ed-track-name")
        .font(name_font(lane))
        .color(if on {
            p.accent
        } else if track.muted {
            p.text_faint
        } else {
            p.text
        })
        .help(track.name())
        .truncate()
        .w_full();
    let buttons = [Some(play), Some(mute), voice, Some(add), Some(remove)].into_iter().flatten().map(sized);
    let buttons = row().gap(BUTTON_GAP).center_y().children(buttons);
    let body = col().w_full().gap((lane * 0.08).clamp(3.0, 8.0)).child(name).child(buttons);
    let mut left: Vec<&VoiceJob> = jobs.to_vec();
    let mut chips: Vec<El> = Vec::new();
    for voice in track.voices() {
        // The new voice stands where the one is that it will replace.
        chips.push(match left.iter().position(|job| job.order.covers(voice)) {
            Some(k) => job_chip(p, track, left.remove(k)),
            None => chip(s, p, track, voice),
        });
    }
    chips.extend(left.into_iter().map(|job| job_chip(p, track, job)));
    let body = if chips.is_empty() { body } else { body.child(col().w_full().gap(CHIP_GAP).children(chips)) };
    let tint = |a: f32| ink.alpha(if track.muted { a * 0.6 } else { a });
    row()
        .key(format!("ed-head-{key}"))
        .w(head_w(lane))
        .h_full()
        .center_y()
        .pl(STRIP_W + HEAD_PAD)
        .pr(HEAD_PAD)
        .fill(tint(if picked || on { 0.22 } else { 0.12 }))
        .group_fill(tint(0.22))
        .child(strip(ink))
        .child(edge(p))
        .child(body)
}

/// A voice in the lane of a track, under the buttons of the track. A press picks its sound.
fn chip(s: &AppState, p: Palette, track: &Track, voice: &Row) -> El {
    let ink = voice_ink(p, track);
    let spot = Spot::row(&track.key(), &voice.file);
    let picked = matches!(&s.redub.editor.picked, Some(Picked::Clip { spot: at, .. }) if *at == spot);
    let name = text(voice.name.clone())
        .key("ed-chip-name")
        .font(ty::CAPTION)
        .color(p.text)
        .help(voice.name.clone())
        .truncate()
        .grow(1.0)
        .min_w(0.0);
    let (replace, remove) = swap_and_remove(s, p, track, voice);
    let tight = |button: El| button.size(20.0, 20.0).radius(10.0);
    row()
        .key(row_key(&voice.file))
        .role("group")
        .label(voice.name.clone())
        .w_full()
        .h(CHIP_H)
        .pl(9.0)
        .pr(2.0)
        .gap(3.0)
        .center_y()
        .radius(CHIP_H / 2.0)
        .fill(ink.alpha(if picked { 0.36 } else { 0.18 }))
        .hover(ink.alpha(0.12))
        .on_press(move |s: &mut AppState| {
            editor(s).picked = Some(Picked::Clip { spot: spot.clone(), clip: 0 });
        })
        .child(name)
        .child(tight(replace))
        .child(tight(remove))
}

/// A voice that is being made for the track, or waits to be, in the place of its [`chip`].
fn job_chip(p: Palette, track: &Track, job: &VoiceJob) -> El {
    let ink = voice_ink(p, track);
    let share = job.part.unwrap_or(0.0).clamp(0.0, 1.0);
    let name = text(job.voice.clone())
        .key("ed-chip-name")
        .font(ty::CAPTION)
        .color(p.text)
        .help(format!("{} · {}", job.voice, job.said))
        .truncate()
        .grow(1.0)
        .min_w(0.0);
    row()
        .key(job_key(job.item))
        .role("group")
        .label(format!("{} · {}", job.voice, job.said))
        .w_full()
        .h(CHIP_H)
        .pl(9.0)
        .pr(2.0)
        .gap(6.0)
        .center_y()
        .radius(CHIP_H / 2.0)
        .clip_rounded(CHIP_H / 2.0)
        .fill(ink.alpha(0.1))
        .child(el().pin(Some(0.0), Some(0.0), None, Some(0.0)).w_frac(share).fill(ink.alpha(0.24)))
        .child(status_dot(p, Tone::Accent, true))
        .child(name)
        .children(stop_making(p, job).map(|stop| stop.size(20.0, 20.0).radius(10.0)))
}

/// Gives up the voice that is being made.
fn stop_making(p: Palette, job: &VoiceJob) -> Option<El> {
    let item = job.item?;
    let key = format!("ed-voice-cancel-{item}");
    let stop = move |s: &mut AppState| redub::turn::cancel_voice(s, item);
    Some(icon_button_if(p, &key, &icons::CLOSE, &t("redub.cancel"), true, stop))
}

/// The names' side of a thin row under a track.
fn row_head(p: Palette, key: String, ink: Color, w: f32, glyph: &'static rune::Icon, name: String) -> El {
    let name = text(name.clone())
        .key("ed-sub-name")
        .font(ty::CAPTION)
        .color(p.text)
        .help(name)
        .truncate()
        .grow(1.0)
        .min_w(0.0);
    row()
        .key(key)
        .w(w)
        .h_full()
        .center_y()
        .gap(BUTTON_GAP)
        .pl(STRIP_W + HEAD_PAD)
        .pr(HEAD_PAD)
        .fill(ink.alpha(0.06))
        .child(strip(ink))
        .child(edge(p))
        .child(icon_el(glyph, 12.0, ink))
        .child(name)
}

/// Shown from the first to the last of its rows as a part of the track.
fn thin(p: Palette, key: String) -> El {
    let line = el().pin(Some(0.0), Some(0.0), Some(0.0), None).h(1.0).fill(p.well_rim);
    row().key(key).w_full().h(ROW_H).child(line)
}

fn small(button: El) -> El {
    button.size(22.0, 22.0).radius(11.0)
}

/// The buttons of added audio or of a changed voice.
fn swap_and_remove(s: &AppState, p: Palette, track: &Track, sub: &Row) -> (El, El) {
    let e = &s.redub.editor;
    let (key, file) = (track.key(), sub.file.clone());
    let spot = Spot::row(&key, &file);
    let (replace, remove) = match &sub.voice {
        Some(_) => (t("editor.replace_voice"), t("editor.remove_voice")),
        None => (t("editor.replace"), t("editor.remove_audio")),
    };
    let voice = sub.voice.is_some();
    let free = if voice { e.order(&spot, None).is_some() } else { e.adding.is_none() };
    let (at, under) = (spot.clone(), format!("ed-replace-{file}"));
    let replace = icon_button_if(p, &under.clone(), &icons::SWAP, &replace, free, move |s| {
        replace_sound(s, &at, Ok(under.clone()));
    });
    let gone = file.clone();
    let remove = icon_button_if(p, &format!("ed-delete-{file}"), &icons::TRASH, &remove, true, move |s| {
        remove_row(s, &key, &gone);
    });
    (replace, remove)
}

/// Added audio or its changed voice, right under the lane of its track.
fn sub_row(s: &AppState, p: Palette, track: &Track, sub: &Row, job: Option<&VoiceJob>, w: f32, lane_w: f32) -> El {
    let (file, ink) = (&sub.file, track.shown_ink(p));
    let glyph = if sub.voice.is_some() { &icons::USER } else { &icons::WAVE };
    let spot = Spot::row(&track.key(), file);
    let name = job.map_or(&sub.name, |job| &job.voice).clone();
    let head = row_head(p, format!("ed-sub-head-{file}"), ink, w, glyph, name);
    let head = match job {
        Some(job) => head.child(status_dot(p, Tone::Accent, true)).children(stop_making(p, job).map(small)),
        None => {
            let (replace, remove) = swap_and_remove(s, p, track, sub);
            head.child(small(replace)).child(small(remove))
        }
    };
    let jobs: Vec<&VoiceJob> = job.into_iter().collect();
    let lane = lane(s, p, track, spot, &sub.clips, &[], &jobs, lane_w);
    thin(p, row_key(file)).role("group").label(sub.name.clone()).child(head).child(lane)
}

/// Seconds between the marks of the scale, at least 70 pt apart.
pub(super) fn mark_step(len: f64, w: f32) -> f64 {
    let least = len * 70.0 / f64::from(w.max(70.0));
    let steps = [1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0, 300.0, 600.0, 1800.0, 3600.0];
    steps.into_iter().find(|step| *step >= least).unwrap_or(7200.0)
}

fn ruler(s: &AppState, p: Palette, w: f32) -> El {
    let (from, len) = s.redub.editor.window();
    let step = mark_step(len, w);
    let first = (from / step).ceil() as u64;
    let marks = (first..).map(|k| k as f64 * step).take_while(|at| *at < from + len - step * 0.02).flat_map(|at| {
        let x = ((at - from) / len) as f32 * w;
        // Without a key each mark would take the place of its neighbour when a part is picked.
        let key = |of: &str| format!("ed-mark-{of}-{at}");
        let line = el().key(key("line")).pin(Some(x), None, None, Some(0.0)).size(1.0, 6.0).fill(p.text_faint);
        let fits = x + 40.0 < w;
        let label = text(playbar::clock(at as f32)).key(key("time")).font(ty::CAPTION).color(p.text_faint);
        let label = label.pin(Some(x), Some(0.0), None, None);
        [Some(line), fits.then_some(label)].into_iter().flatten()
    });
    let part = part_on(&s.redub.editor, None).and_then(|(a, b)| {
        let x = |t: f64| (((t - from) / len) as f32 * w).clamp(0.0, w);
        let (a, b) = (x(a), x(b));
        let area = el().key("ed-scale-part").pin(Some(a), Some(0.0), None, Some(0.0)).w(b - a);
        (b > a).then(|| area.radius(radius::SMALL).fill(p.text.alpha(0.22)).inert())
    });
    el().key(RULER)
        .role("slider")
        .label(t("editor.scale"))
        .help(t("editor.hint"))
        .grow(1.0)
        .min_w(0.0)
        .h(RULER_H)
        .cursor(rune::Cursor::Pointer)
        .on_secondary_press_local(|s: &mut AppState, at, _| open_menu(s, None, at))
        .on_drag(|s: &mut AppState, d: &mut Drag, _| drag_scale(s, d))
        .children(part)
        .children(marks)
}

fn scrollbar(s: &AppState, p: Palette, w: f32, head_w: f32) -> Option<El> {
    let e = &s.redub.editor;
    let total = e.project.as_ref()?.total();
    let (from, len) = e.window();
    e.view?;
    let thumb = el()
        .pin(Some((from / total) as f32 * w), Some(3.0), None, None)
        .size(((len / total) as f32 * w).max(16.0), 6.0)
        .radius(3.0)
        .fill(p.text_faint);
    let bar = el()
        .key("ed-scroll")
        .role("scrollbar")
        .label(t("editor.scroll"))
        .grow(1.0)
        .min_w(0.0)
        .h(12.0)
        .on_drag(move |s: &mut AppState, d: &mut Drag, _| {
            let at = f64::from((d.x / d.w.max(1.0)).clamp(0.0, 1.0)) * total;
            editor(s).view = Some(((at - len / 2.0).clamp(0.0, total - len), len));
        })
        .child(thumb);
    Some(row().w_full().child(el().w(head_w)).child(bar))
}

/// What the last layout came to; `None` before the first one.
#[derive(Default)]
pub(in crate::ui) struct Laid {
    player: playbar::Place,
    /// The width and height of the list of tracks.
    lanes: Option<[f32; 2]>,
    toolbar_w: Option<f32>,
    /// Of the window.
    pub(in crate::ui) window_h: f32,
}

impl Laid {
    pub(in crate::ui) fn read(s: &AppState, p: Palette, cx: &mut Cx<AppState>) -> Self {
        let rail = cx.layout_with(playbar::RAIL, |r| r);
        // Only the native strip of Windows has to know.
        let covered = cfg!(windows) && !shell::overlays(s, p).is_empty();
        Laid {
            player: playbar::Place { rail, scale: cx.env().scale, covered },
            lanes: cx.layout_with(LANES, |[_, _, w, h]| [w, h]),
            toolbar_w: cx.layout_with(TOOLBAR, |r| r[2]),
            window_h: cx.layout_with("root", |r| r[3]).unwrap_or(0.0),
        }
    }
}

/// What the engine does for the editor now.
fn doing(s: &AppState) -> Option<String> {
    let e = &s.redub.editor;
    match (&e.adding, &e.asked) {
        (Some(a), _) => Some(tf("editor.adding", &[("name", &a.name)])),
        (None, Some(a)) if a.play => Some(t("editor.preparing")),
        _ => None,
    }
}

/// What goes on, in the free corner over the names; else how the tracks are used.
fn corner(s: &AppState, p: Palette, head_w: f32) -> El {
    let area = |h: f32| row().key("ed-corner").w(head_w).h(h).pr(12.0).gap(7.0).center_y();
    let busy = |words: El, help: String| {
        let words =
            words.font(ty::CAPTION.lh(RULER_H / 2.0)).color(p.text_dim).help(help).grow(1.0).min_w(0.0).max_lines(2);
        area(RULER_H).child(status_dot(p, Tone::Accent, true)).child(words)
    };
    if let Some(doing) = doing(s) {
        return busy(text(doing.clone()).key("ed-doing-name"), doing);
    }
    if let Some(run) = redub::rendering(s) {
        return busy(text(run.stage).key("ed-stage"), run.about);
    }
    if let Some((why, _)) = redub::render_blocker(s).filter(|_| redub::soon(s)) {
        return busy(text(why.clone()).key("ed-stage"), why);
    }
    area(NUMBERS_H).child(
        el().key("ed-help")
            .role("img")
            .label(t("editor.hint"))
            .help(t("editor.hint"))
            .size(NUMBERS_H, NUMBERS_H)
            .center()
            .child(icon_el(&icons::HELP, 14.0, p.text_faint)),
    )
}

fn export_label(s: &AppState) -> String {
    let queued = s.redub.editor.project.is_some() && redub::turn::waits(s);
    if queued { t("speak.add_to_queue") } else { t("editor.export") }
}

/// As wide while it shows the progress, so that nothing moves.
fn export_w(s: &AppState) -> f32 {
    let menu = if has_video(s) { 20.0 } else { 0.0 };
    (redub::about_w(&export_label(s), ty::LABEL.size) * 1.15 + 36.0 + menu).max(96.0)
}

/// Exports, or offers video and audio; while a job runs, its progress, and a press cancels it.
fn export_button(s: &AppState, p: Palette) -> El {
    let w = export_w(s);
    if let Some(run) = redub::rendering(s) {
        let share = run.part.unwrap_or(0.0).clamp(0.0, 1.0);
        let words = if run.part.is_some() { format!("{:.0} %", share * 100.0) } else { "…".to_owned() };
        return row()
            .key("cancel-render")
            .role("button")
            .label(t("redub.cancel"))
            .help(format!("{} · {}", t("redub.cancel"), run.stage))
            .min_w(w)
            .h(EXPORT_H)
            .gap(8.0)
            .center()
            .radius(EXPORT_H / 2.0)
            .clip_rounded(EXPORT_H / 2.0)
            .fill(p.accent.alpha(0.16))
            .border(1.0, p.accent.alpha(0.6))
            .hover(p.glass_hover)
            .focusable(true)
            .on_press(redub::turn::cancel)
            .child(
                el().key("ed-export-part")
                    .pin(Some(0.0), Some(0.0), None, Some(0.0))
                    .w_frac(share)
                    .fill(p.accent.alpha(0.4)),
            )
            .child(text(words).font(ty::NUM).color(p.text).a11y_hidden())
            .child(icon_el(&icons::CLOSE, 12.0, p.text));
    }
    let block = redub::render_blocker(s);
    let free = block.is_none() && s.redub.editor.project.is_some();
    let video = has_video(s);
    let ink = p.on_accent;
    let b = row()
        .key("ed-export")
        .role("button")
        .label(export_label(s))
        .min_w(w)
        .h(EXPORT_H)
        .gap(6.0)
        .center()
        .radius(EXPORT_H / 2.0)
        .motion(motion::UI)
        .child(text(export_label(s)).font(TextStyle::new(ty::LABEL.size, 600.0).lh(17.0)).color(ink).a11y_hidden())
        .children(video.then(|| icon_el(&icons::CHEVRON_DOWN, 12.0, ink).rotate(std::f32::consts::PI)));
    let b = accent_glass(p, b);
    let b = if let Some((why, _)) = block { b.help(why) } else { b };
    if !free {
        return b.disabled(true).opacity(0.42);
    }
    b.hover(Color::WHITE.alpha(0.1)).focusable(true).on_press(move |s: &mut AppState| {
        if video { editor(s).export_menu = !editor(s).export_menu } else { redub::export_tracks(s, false) }
    })
}

/// The one row under the tracks: the player, the tools and the export. Short of room, the seek bar shrinks first, then
/// the tools for a part lose their words, the volume folds, and at last the tools go to a line of their own.
pub(in crate::ui) fn toolbar(s: &AppState, p: Palette, laid: &Laid) -> El {
    const GAP: f32 = 8.0;
    const APART: f32 = 14.0;
    let e = &s.redub.editor;
    let open = e.project.is_some();
    let on = plays(s, &Heard::Mix);
    let help = if on { t("redub.pause") } else { t("editor.play") };
    let play = playbar::play_button(p, "ed-play", on, help, toggle_play);
    let play = if open { play } else { play.disabled(true).opacity(0.42) };
    let len = e.project.as_ref().map_or_else(|| redub::source_duration(s), |p| p.total() as f32);
    let rest = playbar::Rest { at: e.head as f32, len, scrub, picture: has_video(s) };
    let word_w = |words: &str| redub::about_w(words, 12.0) * 1.15;
    // Of undo, redo, the three tools for a part without their words, the two zooms and the export.
    let least = 7.0 * 32.0 + export_w(s) + 7.0 * GAP;
    let names = [t("editor.play_part"), t("editor.change_voice"), t("editor.cut")];
    let named = least + names.iter().map(|name| word_w(name) + 12.0).sum::<f32>();
    let wide = laid.toolbar_w.unwrap_or(0.0);
    let need = playbar::row_need(&rest) + APART;
    let one_line = wide >= least + need - playbar::row_spare(&rest);
    let named_fits = if one_line { wide >= named + need } else { wide >= named };
    let tools_w = if named_fits { named } else { least };
    let tool = |key: &str, glyph: &'static rune::Icon, name: &str, help: String, free: bool, f: fn(&mut AppState)| {
        if named_fits {
            let button = Button::new(name).small().icon(glyph).key(key).help(help);
            button.disabled(!free).on_press(f).build(p)
        } else {
            icon_button_if(p, key, glyph, &help, free, f).label(name.to_owned())
        }
    };
    let part = e.picked_part().map(Heard::Part);
    let part_on = part.as_ref().is_some_and(|part| plays(s, part));
    let can_play = part.as_ref().is_some_and(|part| e.sounds(part));
    let glyph = if part_on { &icons::PAUSE } else { &icons::PLAY };
    let tools = [
        tool("ed-play-part", glyph, &names[0], t("editor.play_part_help"), can_play, play_picked),
        tool("ed-voice-part", &icons::USER, &names[1], t("editor.voice_part_help"), e.picked_order().is_some(), |s| {
            let order = s.redub.editor.picked_order();
            ask_voice(s, order, Ok("ed-voice-part".to_owned()));
        }),
        tool("ed-cut", &icons::TRASH, &names[2], t("editor.cut_help"), part.is_some(), delete_picked),
    ];
    let undo_help = tf("speak.undo", &[("keys", &speak::UNDO_KEYS)]);
    let redo_help = tf("speak.redo", &[("keys", &speak::REDO_KEYS)]);
    let closer = open && e.window().1 > SHORTEST_VIEW_S;
    let zoom_in = tf("editor.zoom_in", &[("key", &WHEEL_KEY)]);
    let zoom_out = tf("editor.zoom_out", &[("key", &WHEEL_KEY)]);
    let tools = row()
        .key(TOOLS)
        .gap(GAP)
        .center_y()
        .child(icon_button_if(p, "ed-undo", &icons::UNDO, &undo_help, !e.undo.is_empty(), undo))
        .child(icon_button_if(p, "ed-redo", &icons::REDO, &redo_help, !e.redo.is_empty(), redo))
        .children(tools)
        .child(icon_button_if(p, "ed-zoom-out", &ZOOM_OUT, &zoom_out, e.view.is_some(), |s| zoom(s, 2.0, None)))
        .child(icon_button_if(p, "ed-zoom-in", &ZOOM_IN, &zoom_in, closer, |s| zoom(s, 0.5, None)))
        .children((!one_line).then(|| el().grow(1.0)))
        .child(export_button(s, p));
    let room = if one_line { wide - tools_w - APART } else { wide };
    let word = other(s).or_else(|| alone(s).map(|name| model::short(&name)));
    let player = playbar::row_view(s, p, laid.player, room, play, word, &rest);
    let bar = if one_line {
        row().gap(APART).center_y().child(player).child(tools)
    } else {
        col().gap(GAP).child(player.w_full()).child(tools.w_full())
    };
    bar.key(TOOLBAR).w_full()
}

/// Makes the element take files: they go to `to`, starting at the time under the pointer.
fn takes_files(s: &AppState, area: El, to: To, w: f32) -> El {
    let exts = formats::import_extensions(s);
    let (hovered, moved) = (to.clone(), to.clone());
    area.on_drop_files(move |s: &mut AppState, files, tx| {
        let at = tx.drop_point().and_then(|at| landing(editor(s), at, w));
        let to = to.clone();
        handoff::bring_in(s, files.to_vec(), move |s, files| add(s, to, files, at));
    })
    .accepts_files(move |path| formats::has_ext(path, &exts))
    .on_drop_hover(move |s: &mut AppState, over, tx| {
        let at = tx.drop_point().and_then(|at| landing(editor(s), at, w));
        editor(s).over = over.then(|| (hovered.clone(), at));
    })
    .on_drop_move(move |s: &mut AppState, at, _| {
        let e = editor(s);
        e.over = Some((moved.clone(), landing(e, at, w)));
    })
}

fn track_view(s: &AppState, p: Palette, track: &Track, jobs: &[VoiceJob], lane_h: f32, w: f32) -> El {
    let e = &s.redub.editor;
    let (key, names) = (track.key(), head_w(lane_h));
    let to = To::Row(key.clone());
    let over = e
        .over
        .as_ref()
        .filter(|over| over.0 == to)
        .map(|over| drop_here(e, p, names, w, tf("editor.drop_row", &[("track", &track.name())]), over.1));
    let voices: Vec<&Row> = track.voices().collect();
    let own_h = Holds::of(track, jobs).lane_h(lane_h);
    let here = in_head(track, jobs);
    let own = lane(s, p, track, Spot::lane(&key), &track.clips, &voices, &here, w);
    let main = row().key(format!("ed-row-{key}")).w_full().h(own_h).child(head(s, p, track, &here, lane_h)).child(own);
    let area = col()
        .key(track_key(&key))
        .role("group")
        .label(track.name())
        .w_full()
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
        .clip_rounded(radius::CONTROL)
        .hover_group()
        .child(main)
        .children(track.under().map(|sub| sub_row(s, p, track, sub, on_row(track, sub, jobs), names, w)))
        .children(over);
    takes_files(s, area, to, w)
}

/// Under the tracks: the button that adds one, and beside it free space to drop a file on.
fn add_track(s: &AppState, p: Palette, head_w: f32, w: f32) -> El {
    let e = &s.redub.editor;
    let button = Button::new(t("editor.add_track"))
        .ghost()
        .small()
        .icon(&icons::PLUS)
        .key("ed-add-track")
        .help(t("editor.add_track_help"))
        .disabled(e.adding.is_some())
        .on_press(|s| choose_audio(s, To::NewTrack, None))
        .build(p);
    let over = e.over.as_ref().filter(|over| over.0 == To::NewTrack);
    row()
        .key("ed-new-track")
        .w_full()
        .h(ROW_H + 2.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(p.well.alpha(p.well.a * 0.5))
        .child(row().w(head_w).child(button))
        .children(over.map(|over| drop_here(e, p, head_w, w, t("editor.drop_track"), over.1)))
}

pub(in crate::ui) fn view(s: &AppState, p: Palette, laid: &Laid) -> El {
    let e = &s.redub.editor;
    let Some(project) = &e.project else { return start(s, p) };
    place_head(e);
    let mut jobs = redub::turn::voice_jobs(s, &project.id);
    jobs.extend(from_file::job(s, &project.id));
    let holds: Vec<Holds> = project.tracks.iter().map(|track| Holds::of(track, &jobs)).collect();
    let [lanes_w, lanes_h] = laid.lanes.unwrap_or_default();
    let lane_h = lane_h(&holds, lanes_h);
    let names = head_w(lane_h);
    let w = (lanes_w - names).max(0.0);
    LANE_W.store(w.to_bits(), Relaxed);
    let lanes = col()
        .key(LANES)
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .gap(LANE_GAP)
        .scroll(rune::ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(10.0)
        .children(project.tracks.iter().map(|track| track_view(s, p, track, &jobs, lane_h, w)));
    let line = el()
        .key("ed-playhead")
        .pin(Some(-5.0), Some(NUMBERS_H), None, Some(0.0))
        .w(10.0)
        .live_offset(head_at())
        .child(el().pin(Some(4.0), Some(4.0), None, Some(0.0)).w(2.0).fill(p.text))
        .child(el().pin(Some(0.0), Some(0.0), None, None).size(10.0, 10.0).radius(5.0).fill(p.text));
    let over = el().pin(Some(names), Some(0.0), Some(0.0), Some(0.0)).child(line);
    let timeline = col()
        .key("ed-timeline")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .gap(2.0)
        .child(row().w_full().child(corner(s, p, names)).child(ruler(s, p, w)))
        .child(lanes)
        .child(over);
    let area = col()
        .key("editor")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .gap(6.0)
        .on_magnify(move |s: &mut AppState, ev, _| pinch(s, ev, names, w))
        .on_wheel(move |s: &mut AppState, ev, _| wheel(s, ev, names, w))
        .child(timeline)
        .children(scrollbar(s, p, w, names))
        .child(add_track(s, p, names, w));
    takes_files(s, area, To::NewTrack, w)
}

/// In the place of the tracks until the file is split.
fn start(s: &AppState, p: Palette) -> El {
    let (what, block) = (t("redub.tracks_line"), redub::render_blocker(s));
    let said = |words: String, ink: Color| text(words).font(ty::CAPTION).color(ink).align(Align::Center).wrap();
    let missing = !setuprun::has(s, "tracks");
    let state = if redub::file_is_open(s) { redub::splitting_state(s, p) } else { Vec::new() };
    let soon = redub::soon(s) || !redub::file_is_open(s);
    let why = block.filter(|_| !missing && redub::turn::split_here(s).is_none() && redub::file_is_open(s));
    let body = col()
        .key("studio-start")
        .w_full()
        .max_w(560.0)
        .gap(16.0)
        .center()
        .child(icon_el(&icons::WAVE, 30.0, p.accent))
        .child(text(what).font(ty::TITLE).color(p.text).align(Align::Center).wrap())
        .children(state)
        .children(why.map(|(why, _)| said(why, if soon { p.text_faint } else { p.warn })));
    well(p).key("editor").w_full().grow(1.0).min_h(0.0).center().px(24.0).child(body)
}

static MUTED: rune::Icon = rune::Icon {
    name: "muted",
    view: 16.0,
    body: r#"<g fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="M2.6 6.2H5L8.2 3.4V12.6L5 9.8H2.6Z"/><path d="M10.8 6.2L14 9.8M14 6.2L10.8 9.8"/></g>"#,
};

static ZOOM_IN: rune::Icon = rune::Icon {
    name: "zoom-in",
    view: 16.0,
    body: r#"<g fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="7" cy="7" r="4.4"/><path d="M10.4 10.4L13.6 13.6M5 7H9M7 5V9"/></g>"#,
};

static ZOOM_OUT: rune::Icon = rune::Icon {
    name: "zoom-out",
    view: 16.0,
    body: r#"<g fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="7" cy="7" r="4.4"/><path d="M10.4 10.4L13.6 13.6M5 7H9"/></g>"#,
};
