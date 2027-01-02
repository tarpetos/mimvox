use super::books::{NewBook, Step};
use super::jobs::{Again, Question};
use super::{Ask, Away, Chapters, Item, Kind, Made, New, Phase, Status, Turn, jobs, listen, measure, models, rest};
use crate::engine::path::FullPath;
#[cfg(test)]
use crate::i18n::Lang;
use crate::i18n::{self, Said, grouped, t, tf, tn};
use crate::state::{AppState, Screen};
use crate::ui::away::{TRAINED, pack};
use crate::ui::components::{
    Button, Tone, badge, empty_state, glass_card, glass_panel, icon_button, icon_el, icons, play_button, progress_bar,
    status_dot, with_coin,
};
use crate::ui::onboarding::DeviceInfo;
use crate::ui::shell::{self, EngineStatus};
use crate::ui::speak::{self, fmt_time, one_line};
use crate::ui::theme::{self, Palette, ty};
use crate::ui::{api, book, cloud, design, formats, lang, license, modules, playbar, receivers, redub, train};
use chrono::{DateTime, Datelike, Local, NaiveDate};
use mimvox_api::{LineItem, LineState};
use rune::{Cx, El, GrowthSpec, ScrollSpec, col, el, row, text};
use serde_json::json;
use std::borrow::Cow;
use std::cmp::Reverse;

pub static ICON: rune::Icon = rune::Icon {
    name: "queue",
    view: 16.0,
    body: concat!(
        r#"<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">"#,
        r#"<path d="M6.4 4H13.4M6.4 8H13.4M6.4 12H13.4M2.8 4V4.01M2.8 8V8.01M2.8 12V12.01"/>"#,
        "</g>"
    ),
};

static NEXT: rune::Icon = rune::Icon {
    name: "make-next",
    view: 16.0,
    body: concat!(
        r#"<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">"#,
        r#"<path d="M3.2 2.8H12.8M8 13.2V6M4.8 9.2L8 6L11.2 9.2"/>"#,
        "</g>"
    ),
};

/// The height of a whole text before it scrolls.
const WHOLE_H: f32 = 200.0;
const SLOT: f32 = 36.0;
const PROGRESS_W: f32 = 160.0;
const BOOK_BAR_W: f32 = 120.0;
const ROW_H: f32 = 64.0;

#[derive(Clone, Debug, PartialEq)]
enum Line {
    Now,
    Cloud,
    Paused,
    Waiting(usize),
    Finished,
    /// What ended on this day, or at a time that is not known.
    Day(Option<NaiveDate>),
    Item(u64),
    /// A job of the API's line.
    Api(String),
}

fn lines(s: &AppState) -> Vec<Line> {
    let ids = |of: fn(&Item) -> bool| s.queue.items.iter().filter(move |i| of(i)).map(|i| Line::Item(i.id));
    let api = |job: &LineItem| Line::Api(job.id.clone());
    let own = ids(|i| i.status == Status::Running && !i.made_elsewhere());
    let now: Vec<Line> = own.chain(super::line_running(s).map(api)).collect();
    let cloud: Vec<Line> = ids(Item::made_elsewhere).collect();
    let turn = |turn| match turn {
        Turn::Own(item) => Line::Item(item.id),
        Turn::Line(job) => api(job),
    };
    let waiting: Vec<Line> = super::waiting(s).into_iter().map(turn).collect();
    let finished = by_day(&s.queue.items);
    let paused: Vec<Line> = ids(|i| i.status == Status::Paused).collect();
    let waits = Line::Waiting(waiting.len());
    [(Line::Now, now), (Line::Cloud, cloud), (Line::Paused, paused), (waits, waiting), (Line::Finished, finished)]
        .into_iter()
        .filter(|(_, items)| !items.is_empty())
        .flat_map(|(head, items)| std::iter::once(head).chain(items))
        .collect()
}

/// What has ended, the newest first, each day under its own heading.
fn by_day(items: &[Item]) -> Vec<Line> {
    let mut ended: Vec<&Item> = items.iter().rev().filter(|i| i.status.finished()).collect();
    ended.sort_by_key(|item| Reverse(item.ended));
    let day = |item: &Item| Some(DateTime::from_timestamp(item.ended?, 0)?.with_timezone(&Local).date_naive());
    let mut lines = Vec::new();
    let mut last = None;
    for item in ended {
        let day = day(item);
        if last.replace(day) != Some(day) {
            lines.push(Line::Day(day));
        }
        lines.push(Line::Item(item.id));
    }
    lines
}

fn day_name(day: Option<NaiveDate>, today: NaiveDate) -> String {
    let Some(day) = day else { return t("queue.earlier") };
    match today.signed_duration_since(day).num_days() {
        0 => return t("common.today"),
        1 => return t("common.yesterday"),
        _ => {}
    }
    let months = t("common.months");
    let month = months.split('|').nth(day.month0() as usize).unwrap_or_default();
    let first = day.day() == 1 && i18n::lang() == i18n::Lang::Fr;
    let number = if first { "1er".to_owned() } else { day.day().to_string() };
    if day.year() == today.year() {
        return tf("common.date", &[("day", &number), ("month", &month)]);
    }
    tf("common.date_year", &[("day", &number), ("month", &month), ("year", &day.year())])
}

pub fn view(s: &AppState, cx: &mut Cx<AppState>) -> El {
    let p = theme::palette(s, cx);
    let note = |key: &str, said: String| text(said).key(key.to_owned()).font(ty::CAPTION).color(p.warn).wrap();
    let clearable = s.queue.items.iter().any(|i| i.can_go() && s.queue.saving != Some(i.id));
    let panel = glass_panel(p)
        .key("queue-panel")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .padding(22.0)
        .gap(14.0)
        .child(header(s, p, clearable))
        .children(question(s).map(|asked| asked_above(s, p, asked)))
        .children(s.queue.left_result.as_ref().map(|file| left_result(p, file)))
        .children(paused_note(s).map(|said| note("queue-paused", said)))
        .children(waits_for(s).map(|why| note("queue-waits", tf("queue.waits_for", &[("why", &why)]))))
        .child(if s.queue.items.is_empty() && s.api.line.is_empty() { empty(p) } else { list(s, p) });
    col().key("queue").w_full().h_full().px(16.0).pb(16.0).child(panel)
}

/// `file` belongs to no item of the list.
fn left_result(p: Palette, file: &FullPath) -> El {
    let is_voice = file.file_name().is_some_and(|name| name == TRAINED);
    let said =
        if is_voice { tf("cloud.left_voice", &[("button", &t("voices.import"))]) } else { t("cloud.left_result") };
    let show = Button::new(t("speak.show_in_folder")).small().key("queue-left-voice-show").on_press(|s| {
        s.queue.look_for_left_result();
        if let Some(Err(e)) = s.queue.left_result.as_ref().map(|file| speak::reveal_file(file)) {
            shell::toast(s, Tone::Danger, e);
        }
    });
    row()
        .key("queue-left-voice")
        .w_full()
        .gap(10.0)
        .center_y()
        .child(text(said).font(ty::CAPTION).color(p.warn).wrap().shrink())
        .child(show.build(p))
}

pub(in crate::ui) fn paused_note(s: &AppState) -> Option<String> {
    s.queue.paused.then(|| match s.queue.paused_why() {
        Some(why) => tf("queue.paused_why", &[("why", &why)]),
        None => t("queue.paused_note"),
    })
}

pub(in crate::ui) fn why_it_waits(s: &AppState) -> Option<String> {
    paused_note(s).or_else(|| held_by(s).map(|why| tf("queue.waits_for", &[("why", &why)])))
}

/// Why what is added now would not start.
pub(in crate::ui) fn why_it_would_wait(s: &AppState) -> Option<String> {
    paused_note(s).or_else(|| held_by(s).map(|why| tf("queue.starts_after", &[("why", &why)])))
}

/// "In the queue", how many are made before the item, and why nothing starts.
pub(in crate::ui) fn where_it_waits(s: &AppState, id: u64) -> String {
    let running = usize::from(s.queue.running().is_some()) + super::line_running(s).count();
    let its = |turn: &Turn| matches!(turn, Turn::Own(item) if item.id == id);
    if let Some(why) = s.queue.get(id).and_then(|item| why_held(s, item)) {
        return format!("{} · {why}", t("book.in_queue"));
    }
    let made = |turn: &Turn| match turn {
        Turn::Own(item) => !super::is_held(s, item),
        Turn::Line(job) => !job.is_held(),
    };
    let before = running + super::waiting(s).into_iter().filter(made).position(|turn| its(&turn)).unwrap_or(0);
    let place = if before > 0 { tf("queue.in_line", &[("n", &before)]) } else { t("book.in_queue") };
    std::iter::once(place).chain(why_it_waits(s)).collect::<Vec<_>>().join(" · ")
}

/// Why an item that needs the license or another model is not made, and what to do.
fn why_held(s: &AppState, item: &Item) -> Option<String> {
    let waits = super::waits_for_license(s, item).then(|| t("queue.waits_license"));
    waits.or_else(|| super::lacks_model(s, item).filter(|_| item.status == Status::Waiting))
}

/// The item waits, and another one is made before it.
fn can_be_next(s: &AppState, item: &Item) -> bool {
    super::can_start(s, item) && super::next(s) != Some(item.id)
}

fn held_by(s: &AppState) -> Option<String> {
    let away = || shell::models_away(s).or_else(|| s.queue.waits_for_loading().then(|| t("engine.loading")));
    // Elsewhere the reason for a book asks to pause it, and an item of the queue needs no pause.
    let book = s.book.running().then(|| t("queue.busy_book"));
    book.or_else(|| modules::busy_job(s)).or_else(away).or_else(|| train::turn::no_voices(s))
}

fn waits_for(s: &AppState) -> Option<String> {
    let ready = matches!(s.shell.engine, EngineStatus::Ready { .. });
    let makes = s.queue.running().is_some() || super::line_running(s).next().is_some();
    let waits = ready && !s.queue.paused && !makes && super::next(s).is_some();
    waits.then(|| held_by(s)).flatten()
}

fn left(s: &AppState) -> Option<String> {
    let waiting = super::waiting(s).len();
    let count = (waiting > 0).then(|| tf("queue.count_waiting", &[("n", &waiting)]))?;
    // How long a job of the API takes is not known.
    let time = speak::queue_time(s).filter(|_| s.queue.open() == super::open(s));
    let time = time.map(|time| tf("book.left", &[("len", &time)]));
    Some(std::iter::once(count).chain(time).collect::<Vec<_>>().join(" · "))
}

fn header(s: &AppState, p: Palette, clearable: bool) -> El {
    let paused = s.queue.paused;
    let pause = Button::new(if paused { t("queue.resume") } else { t("queue.pause") })
        .small()
        .icon(if paused { &icons::PLAY } else { &icons::PAUSE })
        .key("queue-pause")
        .on_press(|s| s.queue.set_paused(!s.queue.paused));
    let pause = if paused { pause } else { pause.help(t("queue.pause_help")) };
    let is_failed = |i: &Item| i.status == Status::Failed && i.away.is_none() && !i.is_refused();
    let may_again = |i: &Item| is_failed(i) && jobs::can_try_again(s, i);
    let failed = s.queue.items.iter().any(may_again);
    let again = Button::new(t("queue.retry_failed")).small().key("queue-try-failed").on_press(|s| {
        s.queue.asks = None;
        super::retry_failed(s);
    });
    let clearable = clearable && !cloud::is_adding_any(s);
    let clear = Button::new(t("queue.clear"))
        .small()
        .icon(&icons::TRASH)
        .key("queue-clear")
        .disabled(!clearable || s.queue.asks == Some(Ask::Clear))
        .on_press(|s| {
            redub::turn::keep_lines(s);
            s.queue.asks = s.queue.items.iter().any(Item::can_go).then_some(Ask::Clear);
        });
    let only_needed = !clearable && s.queue.items.iter().any(Item::needed);
    let clear = if only_needed { clear.help(t("queue.clear_keeps")) } else { clear };
    let clear = if !clearable && s.queue.saving.is_some() { clear.help(t("modules.busy_export")) } else { clear };
    row()
        .key("queue-head")
        .w_full()
        .gap(8.0)
        .center_y()
        .child(
            col().grow(1.0).min_w(0.0).gap(1.0).child(text(t("queue.title")).font(ty::TITLE).color(p.text)).children(
                left(s).map(|said| text(said).key("queue-left").font(ty::CAPTION).color(p.text_faint).wrap()),
            ),
        )
        .child(playbar::autoplay_button(s, p))
        .children(failed.then(|| again.build(p)))
        .child(pause.build(p))
        .child(clear.build(p))
}

/// None once its row has changed, and for the job of a row that asks by itself.
fn question(s: &AppState) -> Option<Ask> {
    let stays = |id| s.queue.saving == Some(id);
    s.queue.asks.filter(|asked| match *asked {
        Ask::Clear => s.queue.items.iter().any(|i| i.can_go() && !stays(i.id)),
        Ask::Remove(id) | Ask::MakeHere(id) => s.queue.get(id).is_some_and(|item| {
            !stays(id) && item.keeps_paid_parts() && (item.status.finished() || cloud::can_discard(s, id))
        }),
    })
}

/// What goes with an item that keeps something paid.
fn lost(item: &Item) -> String {
    let is_split = item.away.as_ref().is_some_and(|away| away.parts > 1);
    match item.kind {
        Kind::Book => t("cloud.chapters_lost"),
        Kind::Train => t("cloud.model_lost"),
        _ if is_split => t("cloud.parts_lost"),
        _ => t("cloud.result_lost"),
    }
}

fn asked_above(s: &AppState, p: Palette, asked: Ask) -> El {
    let said = match asked {
        Ask::Clear => {
            let is_lost = |i: &&Item| i.can_go() && i.keeps_paid_parts() && s.queue.saving != Some(i.id);
            let mut lost: Vec<String> = s.queue.items.iter().filter(is_lost).map(lost).collect();
            lost.sort();
            lost.dedup();
            let stays = s.queue.items.iter().any(Item::needed).then(|| t("queue.clear_keeps"));
            std::iter::once(t("queue.clear_confirm")).chain(lost).chain(stays).collect::<Vec<_>>().join(" ")
        }
        Ask::Remove(id) | Ask::MakeHere(id) => s.queue.get(id).map(lost).unwrap_or_default(),
    };
    let mut asks = Question::remove(said);
    if matches!(asked, Ask::MakeHere(_)) {
        asks.yes = t("cloud.make_here");
    }
    confirm(p, "queue-clear", asks, move |s| match asked {
        Ask::Clear => {
            redub::turn::keep_lines(s);
            s.queue.clear_finished();
        }
        Ask::Remove(id) => super::remove(s, id),
        Ask::MakeHere(id) => super::make_here(s, id),
    })
}

fn confirm(p: Palette, key: &str, asks: Question, yes: impl Fn(&mut AppState) + 'static) -> El {
    row()
        .key(format!("{key}-confirm"))
        .w_full()
        .gap(8.0)
        .center_y()
        .child(text(asks.said).font(ty::CAPTION).color(p.bad).grow(1.0).min_w(0.0).wrap())
        .child(
            Button::new(asks.yes)
                .danger()
                .small()
                .key(format!("{key}-yes"))
                .on_press(move |s| {
                    s.queue.asks = None;
                    yes(s);
                })
                .build(p),
        )
        .child(Button::new(asks.no).ghost().small().key(format!("{key}-no")).on_press(|s| s.queue.asks = None).build(p))
}

fn empty(p: Palette) -> El {
    col().key("queue-empty").w_full().grow(1.0).justify_center().child(empty_state(
        p,
        &ICON,
        &t("queue.empty_title"),
        &t("queue.empty_sub"),
    ))
}

fn list(s: &AppState, p: Palette) -> El {
    let lines = lines(s);
    let keys = lines.clone();
    let rows = col().key("queue-rows").w_full().gap(8.0).growth(GrowthSpec::default()).virtual_rows(
        lines.len(),
        ROW_H,
        move |_: &AppState, i| match &keys[i] {
            // Rune keeps the first row in view where it is: at the top that must be a row that never leaves.
            _ if i == 0 => Cow::Borrowed("queue-top"),
            Line::Now => Cow::Borrowed("queue-now"),
            Line::Cloud => Cow::Borrowed("queue-cloud"),
            Line::Paused => Cow::Borrowed("queue-paused-items"),
            Line::Waiting(_) => Cow::Borrowed("queue-waiting"),
            Line::Finished => Cow::Borrowed("queue-finished"),
            Line::Day(Some(day)) => Cow::Owned(format!("queue-day-{day}")),
            Line::Day(None) => Cow::Borrowed("queue-day-unknown"),
            Line::Item(id) => Cow::Owned(format!("queue-item-{id}")),
            Line::Api(id) => Cow::Owned(format!("queue-api-{id}")),
        },
        move |s: &AppState, i| match &lines[i] {
            Line::Now => heading(p, t("queue.now")),
            Line::Cloud => heading(p, t("cloud.section")),
            Line::Paused => heading(p, t("book.status_paused")),
            Line::Waiting(n) => heading(p, tf("queue.waiting", &[("n", &n)])),
            Line::Finished => heading(p, t("queue.finished")),
            Line::Day(day) => heading(p, day_name(*day, Local::now().date_naive())),
            Line::Api(id) => s.api.line.iter().find(|job| job.id == *id).map_or_else(el, |job| api_row(s, p, job)),
            Line::Item(id) => s.queue.get(*id).map_or_else(el, |item| match item.kind {
                _ if item.away.is_some() => item_row(s, p, item),
                Kind::Speak => item_row(s, p, item),
                Kind::Book => book_row(s, p, item),
                kind => jobs::maker(kind).map_or_else(el, |maker| job_row(s, p, item, maker)),
            }),
        },
    );
    col()
        .key("queue-list")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .scroll(ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(14.0)
        .child(rows)
}

fn heading(p: Palette, said: String) -> El {
    row().w_full().pt(4.0).child(text(said).role("heading").font(ty::LABEL).color(p.text_dim))
}

/// "made in 6 s", for a time that is known and does not round to 0 s.
pub(in crate::ui) fn made_in(item: &Item, said: fn(f32) -> String) -> Option<String> {
    let time = item.elapsed_s.filter(|secs| *secs >= 0.5)?;
    Some(tf("queue.made_in", &[("time", &said(time))]))
}

/// What the row says of its item: a training has no text.
fn title(item: &Item) -> String {
    if item.kind == Kind::Train { tf("cloud.training_of", &[("name", &item.voice)]) } else { item.text.clone() }
}

pub(in crate::ui) fn meta(s: &AppState, item: &Item) -> String {
    let is_training = item.kind == Kind::Train;
    let epochs = || item.params["epochs"].as_u64().map(|n| tn("train.epochs", n, &[]));
    let mut parts = if is_training { Vec::from_iter(epochs()) } else { vec![item.voice.clone()] };
    if !models::has_chip(s, item) && !is_training {
        parts.push(models::name(s, item));
    }
    // Two dubs of one file differ in it.
    if item.kind == Kind::Dub {
        parts.push(lang::name(&item.lang));
    }
    if let Some(begun) = item.begun() {
        let n = begun.sent.len() as u64;
        parts.push(tn("cloud.chapters", n, &[("n", &grouped(n))]));
    }
    match item.status {
        Status::Waiting => {
            parts.extend((item.kind != Kind::Dub).then(|| lang::name(&item.lang)));
            parts.extend(why_held(s, item).or_else(|| item.error.clone()));
            parts.extend(item.why_unsent());
        }
        Status::Running => match &item.away {
            Some(away) => parts.extend(cloud_state(s, item, away)),
            None => {
                parts.extend((item.kind != Kind::Dub).then(|| lang::name(&item.lang)));
                parts.extend(receivers::computers(s));
            }
        },
        Status::Done => {
            let is_known = has_a_sound(item.kind) && (item.away.is_none() || item.duration_s > 0.0);
            parts.extend(is_known.then(|| fmt_time(item.duration_s)));
            parts.extend(made_in(item, fmt_time));
            parts.extend(item.holds_a_voice().then(|| t("cloud.voice_waits")));
            parts.extend(item.error.clone());
        }
        Status::Failed => parts.push(ended(s, item)),
        Status::Stopped => parts.extend([t("queue.stopped"), ended(s, item)]),
        Status::Paused => {}
    }
    if item.status.finished() {
        parts.extend(m4b_says(s, item));
    }
    if matches!(item.status, Status::Failed | Status::Stopped) {
        parts.extend(item.away.as_ref().and_then(came_back));
    }
    parts.retain(|part| !part.is_empty());
    parts.join(" · ")
}

/// Why the item ended without its result, and what of it came.
fn ended(s: &AppState, item: &Item) -> String {
    let waits = cloud::rest_waits(s, item).then(|| t("cloud.rest_waits"));
    let said = item.error.clone().into_iter().chain(item.came()).chain(waits).chain(item.why_unsent());
    said.collect::<Vec<_>>().join(" ")
}

fn came_back(away: &Away) -> Option<String> {
    let n = away.returned;
    let part = || tn("cloud.came_back", n.into(), &[("n", &grouped(n.into()))]);
    let is_free = n >= away.credits && away.chapters.as_ref().is_none_or(|book| book.came == 0);
    (n > 0).then(|| if is_free { t("cloud.nothing_charged") } else { part() })
}

/// What becomes of the M4B of the book that the item read for.
pub(in crate::ui) fn m4b_says(s: &AppState, item: &Item) -> Option<String> {
    let begun = item.begun()?;
    let button = super::super::book::goes_on_with(s, &begun.id);
    if begun.lacks_m4b {
        return no_aac(s).or_else(|| Some(tf("cloud.m4b_not_made", &[("button", &button)])));
    }
    if !begun.wants_m4b && !begun.missing.is_empty() {
        let numbers: Vec<u32> = begun.missing.iter().map(|sent| sent.number).collect();
        let missing = tn("cloud.not_got", numbers.len() as u64, &[("list", &ranges(&numbers))]);
        let when = no_aac(s).unwrap_or_else(|| tf("cloud.m4b_waits", &[("button", &button)]));
        return Some(format!("{missing} {when}"));
    }
    (begun.wants_m4b || begun.left_out > 0).then(|| m4b_line(s, begun.left_out))
}

/// "3–7, 9": rising numbers for a sentence, the first few of many.
pub(in crate::ui) fn ranges(numbers: &[u32]) -> String {
    const MOST: usize = 6;
    let mut runs: Vec<(u32, u32)> = Vec::new();
    for &n in numbers {
        match runs.last_mut() {
            Some((_, last)) if *last + 1 == n => *last = n,
            _ => runs.push((n, n)),
        }
    }
    let said = |(first, last): &(u32, u32)| if first == last { first.to_string() } else { format!("{first}–{last}") };
    let more = (runs.len() > MOST).then(|| "…".to_owned());
    runs.iter().take(MOST).map(said).chain(more).collect::<Vec<_>>().join(&t("common.list_separator"))
}

/// Why this computer cannot make an M4B: the ffmpeg it has lacks AAC, or there is none.
pub(in crate::ui) fn no_aac(s: &AppState) -> Option<String> {
    (!s.formats.export.iter().any(|format| format == "m4a")).then(|| t("book.m4b_needs_aac"))
}

/// When the M4B of a book is made whose chapters the cloud reads, all but `left_out` of those that it waits for.
pub(in crate::ui) fn m4b_line(s: &AppState, left_out: usize) -> String {
    if let Some(why) = no_aac(s) {
        return why;
    }
    t(if left_out == 0 { "cloud.m4b_here" } else { "book.m4b_when_all" })
}

fn phase_name(s: &AppState, item: &Item, phase: Phase) -> String {
    match phase {
        Phase::Packing => t("cloud.packing"),
        Phase::Sending => t("cloud.sending"),
        Phase::Starting => cloud::waiting(s, item),
        Phase::Making => t("cloud.making"),
        Phase::Fetching => t("cloud.fetching"),
        Phase::Joining => t("cloud.joining"),
    }
}

fn cloud_state(s: &AppState, item: &Item, away: &Away) -> Vec<String> {
    let state = match (&away.fault, &away.held) {
        (Some(why), _) => Some(why.clone()),
        _ if away.canceling => Some(t("cloud.canceling")),
        (None, Some(_)) => None,
        (None, None) => Some(phase_name(s, item, away.phase)),
    };
    let is_known = !away.canceling && away.held.is_none() && away.phase != Phase::Starting;
    let left = away.about_s.filter(|_| is_known);
    let left = left.map(|about_s| tf("cloud.left", &[("time", &book::fmt_len(about_s))]));
    state.into_iter().chain(away.held.clone()).chain(left).collect()
}

/// What became of the newest job that this screen sent to the cloud, until its result is there.
pub(in crate::ui) fn sent_card(s: &AppState, p: Palette, kind: Kind) -> Option<El> {
    let item = s.queue.sent(kind)?;
    let away = item.away.as_ref().filter(|_| item.made_elsewhere());
    let (state, ink, tone) = match away {
        Some(away) if away.held.is_some() || away.fault.is_some() => {
            (cloud_state(s, item, away), p.warn, Tone::Warning)
        }
        Some(away) => (cloud_state(s, item, away), p.text_dim, Tone::Accent),
        None => {
            let back = item.away.as_ref().and_then(came_back);
            (std::iter::once(ended(s, item)).chain(back).collect(), p.bad, Tone::Danger)
        }
    };
    let (name, state) = (one_line(&title(item)), state.join(" · "));
    let open = |s: &mut AppState| {
        s.queue.open_row = None;
        shell::set_screen(s, Screen::Queue);
    };
    let card = glass_card(p)
        .key("sent")
        .role("button")
        .label(format!("{name} · {state}"))
        .help(t("train.open_queue"))
        .w_full()
        .padding(10.0)
        .gap(6.0)
        .hover(p.glass_hover)
        .focusable(true)
        .on_press(open)
        .child(
            row()
                .w_full()
                .gap(8.0)
                .center_y()
                .child(status_dot(p, tone, away.is_some()))
                .child(text(name).key("sent-name").font(ty::LABEL).color(p.text).grow(1.0).min_w(0.0).truncate())
                .child(icon_el(&ICON, 14.0, p.text_faint).a11y_hidden()),
        )
        .child(text(state).key("sent-state").font(ty::CAPTION).color(ink).wrap())
        .children(away.filter(|away| moves(away)).map(|away| progress_bar(p, Some(away.pct))));
    Some(card)
}

/// [`sent_card`] for the main panel, while the side panel that has it is hidden.
pub(in crate::ui) fn sent_beside(s: &AppState, p: Palette, kind: Kind) -> Option<El> {
    (!s.settings.side).then(|| sent_card(s, p, kind))?
}

/// Whether what is made is one file that can be heard.
fn has_a_sound(kind: Kind) -> bool {
    matches!(kind, Kind::Speak | Kind::Dub)
}

fn item_row(s: &AppState, p: Palette, item: &Item) -> El {
    let id = item.id;
    let in_cloud = item.away.as_ref().filter(|_| item.made_elsewhere());
    let is_speech = item.kind == Kind::Speak;
    let loaded = player_item(s).filter(|(of, _)| *of == id);
    let mark = |glyph, ink| el().size(SLOT, SLOT).center().child(icon_el(glyph, 16.0, ink).a11y_hidden());
    let has_sound = item.status == Status::Done && has_a_sound(item.kind) || listen::has_live_sound(s, id);
    let lead = match item.status {
        Status::Running | Status::Done if has_sound => {
            let on = loaded.is_some_and(|(_, playing)| playing);
            let label = if on { t("speak.pause") } else { t("speak.play") };
            play_button(p, format!("queue-play-{id}"), label, on, move |s| play(s, id))
        }
        Status::Waiting | Status::Running | Status::Done | Status::Paused => el().size(SLOT, SLOT),
        Status::Failed => mark(&icons::ALERT, p.bad),
        Status::Stopped => mark(&icons::STOP, p.text_faint),
    };
    let why = license::personal_only(s, license::Item::Result { personal: item.personal });
    let open = s.queue.open_row == Some(id);
    let ink = match item.status {
        Status::Failed => p.bad,
        Status::Waiting if super::is_held(s, item) => p.warn,
        Status::Waiting if item.error.is_some() => p.bad,
        Status::Waiting if item.unsent.is_some() => p.warn,
        Status::Done if item.holds_a_voice() && item.error.is_some() => p.bad,
        Status::Running if in_cloud.is_some_and(|away| away.held.is_some() || away.fault.is_some()) => p.warn,
        _ => p.text_faint,
    };
    let from_cloud = item.status.finished() && item.away.is_some();
    let said = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(1.0)
        .child(said_text(p, item, open).opacity(if why.is_some() { license::GRAYED } else { 1.0 }))
        .child(
            row()
                .w_full()
                .gap(8.0)
                .center_y()
                .child(text(meta(s, item)).font(ty::CAPTION).color(ink).wrap().shrink())
                .children(
                    from_cloud
                        .then(|| badge(p, &t("cloud.badge"), Tone::Neutral).key(format!("queue-cloud-badge-{id}"))),
                )
                .children(why.clone().map(|why| license::personal_note(p, format!("queue-personal{id}"), why))),
        );
    let ended_badly = matches!(item.status, Status::Failed | Status::Stopped);
    let last = match in_cloud {
        Some(away) if !away.canceling && cloud::cancellable(s, id) => Some(cancel_button(p, id)),
        Some(_) => cloud::can_discard(s, id).then(|| remove_button(s, p, item)),
        None if item.status == Status::Running => Some(stop_button(p, id, speak::cancel)),
        None => Some(remove_button(s, p, item)),
    };
    let is_book = item.kind == Kind::Book;
    let has_file = item.status == Status::Done && !is_book;
    let has_folder = is_book && item.path.is_some() && (item.status.finished() || item.begun().is_some());
    let card = glass_card(p).w_full().padding(10.0);
    let card = if loaded.is_some() { card.border(1.5, p.accent) } else { card };
    card.child(
        row()
            .w_full()
            .gap(10.0)
            .center_y()
            .child(lead)
            .child(said)
            .children((s.queue.running() == Some(id)).then(|| progress(s)).flatten().map(|made| part(p, made)))
            .children(in_cloud.map(|away| cloud_progress(p, id, away)).unwrap_or_default())
            .children(models::has_chip(s, item).then(|| models::chip(s, p, item)))
            .children(if has_file { done_buttons(s, p, item, why) } else { Vec::new() })
            .children(has_folder.then(|| reveal_button(p, id)))
            .children(can_be_next(s, item).then(|| next_button(p, id)))
            .children(is_speech.then(|| speak_button(p, id)))
            .children((ended_badly && item.away.is_none()).then(|| retry_button(p, id, super::lacks_model(s, item))))
            .children((ended_badly && item.may_be_made_here()).then(|| here_button(s, p, item)))
            .children(rest::button(s, p, item))
            .children(last),
    )
}

pub(in crate::ui) fn book_meta(s: &AppState, item: &Item) -> String {
    let (state, left) = book::turn::state(s, item);
    let mut parts = vec![state];
    match item.status {
        Status::Running => parts.extend(left),
        Status::Done => {
            parts.push(book::fmt_len(item.duration_s));
            parts.extend(made_in(item, book::fmt_len));
        }
        _ => {}
    }
    let narrator = item.book.as_ref().and_then(|b| b.awaits.get("narrator"));
    let to_make = narrator.is_some_and(|awaited| awaited.voice.is_none());
    let voice = if to_make { String::new() } else { item.voice.clone() };
    parts.extend([voice, lang::name(&item.lang)]);
    match item.status {
        Status::Running => parts.extend(book::turn::computers(s)),
        Status::Waiting => {
            let why = why_held(s, item).or_else(|| book::turn::cannot_go_on(s, item));
            parts.extend(why.or_else(|| book::turn::waits_for(item)));
        }
        Status::Paused => parts.extend(book::turn::cannot_resume(s, item).or_else(|| book::turn::notice(s, item))),
        Status::Failed => {
            parts.truncate(1);
            parts.extend(item.error.clone());
        }
        _ => {}
    }
    parts.extend(item.why_unsent());
    parts.retain(|part| !part.is_empty());
    parts.join(" · ")
}

fn book_row(s: &AppState, p: Palette, item: &Item) -> El {
    let id = item.id;
    let mark = |glyph, ink| el().size(SLOT, SLOT).center().child(icon_el(glyph, 16.0, ink).a11y_hidden());
    let lead = match item.status {
        Status::Failed => mark(&icons::ALERT, p.bad),
        Status::Stopped => mark(&icons::STOP, p.text_faint),
        Status::Paused => mark(&icons::PAUSE, p.warn),
        Status::Done => mark(&icons::CHECK, p.ok),
        Status::Waiting | Status::Running => el().size(SLOT, SLOT),
    };
    let why = match item.status {
        Status::Paused => book::turn::cannot_resume(s, item),
        _ => book::turn::cannot_go_on(s, item),
    };
    let blocked = why.is_some() && matches!(item.status, Status::Waiting | Status::Paused) || super::is_held(s, item);
    // Cancel asks the engine.
    let can_cancel =
        book::turn::cannot_go_on(s, item).is_none() && matches!(s.shell.engine, EngineStatus::Ready { .. });
    let ink = match item.status {
        Status::Failed => p.bad,
        _ if blocked || item.unsent.is_some() || book::turn::notice(s, item).is_some() => p.warn,
        _ => p.text_faint,
    };
    let title = row().w_full().gap(8.0).center_y().child(badge(p, &t("book.mode_book"), Tone::Neutral)).child(
        text(one_line(&item.text)).key("queue-name").font(ty::LABEL).color(p.text).truncate().shrink().min_w(0.0),
    );
    let said = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(3.0)
        .child(title)
        .child(text(book_meta(s, item)).key(format!("queue-book-{id}")).font(ty::CAPTION).color(ink).wrap());
    let made = (item.status == Status::Running).then(|| book::turn::fraction(s, item)).flatten();
    let opens = icon_button(
        p,
        &format!("queue-book-open-{id}"),
        &icons::OPEN,
        &tf("book.open_entry", &[("title", &one_line(&item.text))]),
        move |s| {
            s.queue.asks = None;
            if let Some(item) = s.queue.get(id).cloned() {
                book::turn::open(s, &item);
            }
        },
    );
    let ends = match item.status {
        Status::Running => vec![pause_book(s, p, item), cancel_book(s, p, item)],
        Status::Paused if can_cancel && !item.reads_more() => {
            vec![resume_book(s, p, id, why), cancel_book(s, p, item)]
        }
        Status::Paused => vec![resume_book(s, p, id, why), remove_button(s, p, item)],
        Status::Failed | Status::Stopped => {
            vec![retry_button(p, id, why), remove_button(s, p, item)]
        }
        Status::Waiting | Status::Done => vec![remove_button(s, p, item)],
    };
    glass_card(p).w_full().padding(10.0).child(
        row()
            .w_full()
            .gap(10.0)
            .center_y()
            .child(lead)
            .child(said)
            .children(made.map(|part| el().w(BOOK_BAR_W).child(progress_bar(p, Some(part)))))
            .children(can_be_next(s, item).then(|| next_button(p, id)))
            .child(opens)
            .children(rest::button(s, p, item))
            .children(ends),
    )
}

fn job_row(s: &AppState, p: Palette, item: &Item, maker: &jobs::Maker) -> El {
    let id = item.id;
    let jobs::Row { said, part, play, buttons } = (maker.row)(s, p, item);
    let said = if item.is_interrupted() { format!("{} · {said}", t("queue.interrupted")) } else { said };
    let waits = why_held(s, item);
    let mark = |glyph, ink| el().size(SLOT, SLOT).center().child(icon_el(glyph, 16.0, ink).a11y_hidden());
    let lead = play.unwrap_or_else(|| match item.status {
        Status::Failed => mark(&icons::ALERT, p.bad),
        Status::Stopped => mark(&icons::STOP, p.text_faint),
        Status::Done => mark(&icons::CHECK, p.ok),
        Status::Paused => mark(&icons::PAUSE, p.warn),
        Status::Waiting | Status::Running => el().size(SLOT, SLOT),
    });
    let name =
        text(one_line(&item.text)).key("queue-name").font(ty::LABEL).color(p.text).truncate().shrink().min_w(0.0);
    let ink = match item.status {
        Status::Failed => p.bad,
        _ if waits.is_some() || item.unsent.is_some() => p.warn,
        _ => p.text_faint,
    };
    let said = std::iter::once(said).chain(waits).chain(item.why_unsent()).filter(|part| !part.is_empty());
    let said = said.collect::<Vec<_>>().join(" · ");
    let why = license::personal_only(s, license::Item::Result { personal: item.personal });
    let said = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(3.0)
        .child(row().w_full().gap(8.0).center_y().child(badge(p, &(maker.label)(), Tone::Neutral)).child(name))
        .child(
            row()
                .w_full()
                .gap(8.0)
                .center_y()
                .child(text(said).key(format!("queue-job-{id}")).font(ty::CAPTION).color(ink).wrap().shrink())
                .children(why.map(|why| license::personal_note(p, format!("queue-personal{id}"), why))),
        );
    let ended = matches!(item.status, Status::Failed | Status::Stopped) || item.is_interrupted();
    let again = match ended.then(|| jobs::again(s, item)) {
        None | Some(Again::NotShown) => None,
        Some(Again::Offered) => Some(retry_button(p, id, None)),
        Some(Again::Refused(why)) => Some(retry_button(p, id, Some(why))),
    };
    let end = match item.status {
        Status::Running => stop_button(p, id, move |s| ask_or_end(s, id)),
        _ => remove_button(s, p, item),
    };
    let asks = (s.queue.asks == Some(Ask::Remove(id))).then(|| (maker.asks)(item)).flatten();
    let asks = asks.map(|asks| confirm(p, "queue-remove-ask", asks, move |s| jobs::stop_or_remove(s, id)));
    glass_card(p)
        .w_full()
        .padding(10.0)
        .gap(8.0)
        .child(
            row()
                .w_full()
                .gap(10.0)
                .center_y()
                .child(lead)
                .child(said)
                .children(part.map(|part| el().w(BOOK_BAR_W).child(progress_bar(p, Some(part)))))
                .children(can_be_next(s, item).then(|| next_button(p, id)))
                .children(buttons)
                .children(again)
                .children(maker.pauses.as_ref().and_then(|pauses| pause_or_resume(s, p, item, pauses)))
                .children(rest::button(s, p, item))
                .child(end),
        )
        .children(asks)
}

/// The label of the row and, where that says too little, what is made: in the words of the app's own rows.
pub(super) fn api_work(method: &str) -> (Option<String>, Option<String>) {
    let label = match method {
        "tts.generate" => t("tab.speak"),
        "video.export" => t("formats.group_video"),
        "watermark.read" => t("check.title"),
        "voices.design" => t("tab.design"),
        _ if method.starts_with("book.") => t("book.mode_book"),
        _ if method.starts_with("redub.") => t("tab.redub"),
        _ if method.starts_with("train.") => t("tab.train"),
        _ if method.starts_with("voices.") => t("refclip.title"),
        _ => return (None, None),
    };
    let what = match method {
        "book.cast" => Some(t("book.find")),
        "redub.dub" => Some(t("redub.mode_dub")),
        _ => redub::turn::step(method),
    };
    (Some(label), what)
}

/// What it is, and why it is not made at its turn.
pub(super) fn api_row_says(s: &AppState, job: &LineItem) -> String {
    let what = api_work(&job.method).1;
    let voice =
        job.voice_id.as_ref().and_then(|id| s.shell.voices.iter().find(|v| v.id == *id)).map(|v| v.name.clone());
    let waits = job.waits_for_license.then(|| t("queue.waits_license"));
    let waits = waits.or_else(|| job.waits_for_cloud.then(|| t("cloud.book_reads")));
    what.into_iter().chain(voice).chain([t("queue.from_api")]).chain(waits).collect::<Vec<_>>().join(" · ")
}

fn api_row(s: &AppState, p: Palette, job: &LineItem) -> El {
    let label = api_work(&job.method).0;
    let said = api_row_says(s, job);
    let ink = if job.is_held() { p.warn } else { p.text_faint };
    let name = text(one_line(&job.title)).key("queue-name").font(ty::LABEL).color(p.text);
    let title = row()
        .w_full()
        .gap(8.0)
        .center_y()
        .children(label.map(|label| badge(p, &label, Tone::Neutral)))
        .child(name.truncate().shrink().min_w(0.0));
    let id = job.id.clone();
    let end = match job.state {
        LineState::Running => Button::new(t("queue.stop")).small().icon(&icons::STOP),
        LineState::Waiting => Button::new(t("queue.remove")).ghost().small().help(t("queue.remove_api_help")),
    };
    let end = end.key(format!("queue-api-end-{id}")).on_press(move |s| {
        s.queue.asks = None;
        api::leave_line(s, &id);
    });
    glass_card(p).w_full().padding(10.0).child(
        row()
            .w_full()
            .gap(10.0)
            .center_y()
            .child(el().size(SLOT, SLOT))
            .child(
                col().grow(1.0).min_w(0.0).gap(3.0).child(title).child(text(said).font(ty::CAPTION).color(ink).wrap()),
            )
            .child(end.build(p)),
    )
}

fn pause_or_resume(s: &AppState, p: Palette, item: &Item, pauses: &jobs::Pauses) -> Option<El> {
    let id = item.id;
    let running = item.status == Status::Running;
    if running || item.status == Status::Waiting && item.goes_on() {
        let pausing = running && (pauses.pausing)(s);
        let pause = Button::new(if pausing { t("book.pausing") } else { t("book.pause") })
            .small()
            .icon(&icons::PAUSE)
            .key(format!("queue-job-pause-{id}"))
            .disabled(running && !(pauses.can_pause)(s))
            .on_press(move |s| {
                s.queue.asks = None;
                jobs::pause(s, id);
            });
        return Some(pause.build(p));
    }
    let why = (pauses.blocked)(s, item);
    (item.status == Status::Paused && !item.is_interrupted()).then(|| {
        resume_button(s, p, format!("queue-job-resume-{id}"), why, move |s| {
            s.queue.asks = None;
            jobs::resume(s, id);
        })
    })
}

fn resume_button(
    s: &AppState,
    p: Palette,
    key: String,
    why: Option<String>,
    resume: impl Fn(&mut AppState) + 'static,
) -> El {
    let button = Button::new(t("book.resume")).small().icon(&icons::PLAY).key(key).disabled(why.is_some());
    let help = why.or_else(|| super::waits_turn(s).then(|| t("queue.resume_in_line")));
    let button = button.on_press(resume);
    match help {
        Some(help) => button.help(help).build(p),
        None => button.build(p),
    }
}

/// The engine's id of the item's book.
fn book_id(s: &AppState, id: u64) -> Option<String> {
    s.queue.get(id)?.book.as_ref()?.id.clone()
}

fn stop_book(s: &mut AppState, id: u64, how: &'static str) {
    s.queue.asks = None;
    if let Some(book) = book_id(s, id) {
        book::stop_book(s, &book, how);
    }
}

fn pause_book(s: &AppState, p: Palette, item: &Item) -> El {
    let id = item.id;
    Button::new(t("book.pause"))
        .small()
        .icon(&icons::PAUSE)
        .key(format!("queue-book-pause-{id}"))
        .disabled(!book::turn::can_stop(s, item))
        .on_press(move |s| stop_book(s, id, "pause"))
        .build(p)
}

fn resume_book(s: &AppState, p: Palette, id: u64, why: Option<String>) -> El {
    resume_button(s, p, format!("queue-book-resume-{id}"), why, move |s| {
        s.queue.asks = None;
        if let Some(item) = s.queue.get(id).cloned() {
            book::turn::resume(s, &item);
        }
    })
}

fn cancel_book(s: &AppState, p: Palette, item: &Item) -> El {
    let id = item.id;
    Button::new(t("book.cancel"))
        .ghost()
        .small()
        .key(format!("queue-book-cancel-{id}"))
        .help(book_id(s, id).map_or_else(|| t("book.cancel_help"), |book| book::turn::cancel_help(s, &book)))
        .disabled(item.status == Status::Running && !book::turn::can_stop(s, item))
        .on_press(move |s| stop_book(s, id, "cancel"))
        .build(p)
}

/// The item's text: one line, or all of it once it is pressed.
fn said_text(p: Palette, item: &Item, open: bool) -> El {
    let id = item.id;
    let title = title(item);
    let line = one_line(&title);
    let shown = if open {
        let whole = text(title).font(ty::LABEL).color(p.text).wrap();
        col()
            .key("queue-whole")
            .w_full()
            .max_h(WHOLE_H)
            .scroll(ScrollSpec { stick_bottom: false })
            .scroll_edge_fade(14.0)
            .child(whole)
    } else {
        text(line.clone()).key("queue-name").font(ty::LABEL).color(p.text).truncate()
    };
    col()
        .key(format!("queue-text-{id}"))
        .role("button")
        .label(line)
        .expanded(open)
        .w_full()
        .min_w(0.0)
        .focusable(true)
        .on_press(move |s: &mut AppState| {
            s.queue.open_row = Some(id).filter(|id| s.queue.open_row != Some(*id));
        })
        .child(shown)
}

fn next_button(p: Palette, id: u64) -> El {
    icon_button(p, &format!("queue-next-{id}"), &NEXT, &t("queue.make_next"), move |s| {
        s.queue.asks = None;
        s.queue.make_next(id);
    })
}

fn speak_button(p: Palette, id: u64) -> El {
    let help = t("queue.open_in_speak");
    icon_button(p, &format!("queue-speak-{id}"), &icons::VOLUME, &help, move |s| open_in_speak(s, id))
}

fn add_button(s: &AppState, p: Palette, id: u64) -> El {
    let why = cloud::cannot_add_voice(s);
    let button = Button::new(t("cloud.as_new_voice"))
        .small()
        .key(format!("queue-cloud-add-{id}"))
        .disabled(cloud::is_adding(s, id) || why.is_some())
        .on_press(move |s| {
            s.queue.asks = None;
            cloud::add_voice(s, id);
        });
    if let Some(why) = why { button.help(why) } else { button }.build(p)
}

fn save_button(s: &AppState, p: Palette, id: u64) -> El {
    let button = Button::new(t("voices.save_file"))
        .small()
        .key(format!("queue-cloud-save-{id}"))
        .disabled(s.relocate.busy() || s.queue.saving.is_some())
        .on_press(move |s| cloud::save_voice(s, id));
    if s.relocate.busy() {
        button.help(t("data.moving"))
    } else if s.queue.saving.is_some() {
        button.help(t("modules.busy_export"))
    } else {
        button
    }
    .build(p)
}

fn done_buttons(s: &AppState, p: Palette, item: &Item, refused: Option<String>) -> Vec<El> {
    let id = item.id;
    if item.kind == Kind::Train {
        return if item.holds_a_voice() { vec![add_button(s, p, id), save_button(s, p, id)] } else { Vec::new() };
    }
    let anchor = format!("queue-export-{id}");
    let menu = formats::Menu { anchor: anchor.clone(), ..Default::default() };
    let allowed = refused.is_none();
    let mut export = formats::export_button(p, menu, false, refused);
    if allowed {
        export = export.on_press(move |s: &mut AppState| export_menu(s, id, &anchor));
    }
    let again = (item.kind == Kind::Speak).then(|| models::again_button(s, p, item));
    again.into_iter().chain([export, reveal_button(p, id)]).collect()
}

fn reveal_button(p: Palette, id: u64) -> El {
    icon_button(p, &format!("queue-reveal-{id}"), &icons::FOLDER, &t("speak.show_in_folder"), move |s| {
        if let Some(Err(e)) = listen::file_or_drop(s, id).map(|path| speak::reveal_file(&path)) {
            shell::toast(s, Tone::Danger, e);
        }
    })
}

fn export_menu(s: &mut AppState, id: u64, anchor: &str) {
    let Some(src) = listen::file_or_drop(s, id) else { return };
    let Some(item) = s.queue.get(id) else { return };
    let audio = item.play.clone().unwrap_or_else(|| src.clone());
    // The file of a dub is its video, if it has one, and its sound is beside it.
    let video = src.to_str().is_some_and(redub::is_video_name).then(|| src.clone());
    let menu = formats::Menu {
        anchor: anchor.to_owned(),
        src: if video.is_some() { audio.clone() } else { src },
        audio,
        video,
        duration_s: item.duration_s,
        ..Default::default()
    };
    formats::toggle_menu(s, menu);
}

fn part(p: Palette, (k, total, fraction): (usize, usize, Option<f32>)) -> El {
    col()
        .key("queue-part")
        .w(PROGRESS_W)
        .gap(6.0)
        .child(text(tf("queue.part", &[("k", &k), ("total", &total)])).font(ty::CAPTION).color(p.text_dim).wrap())
        .child(progress_bar(p, fraction))
}

fn moves(away: &Away) -> bool {
    !away.canceling && matches!(away.phase, Phase::Sending | Phase::Making | Phase::Fetching)
}

fn cloud_progress(p: Palette, id: u64, away: &Away) -> Vec<El> {
    let bar = || el().key(format!("queue-cloud-bar-{id}")).w(PROGRESS_W).child(progress_bar(p, Some(away.pct)));
    let held = tn("cloud.credits", away.credits.into(), &[("n", &grouped(away.credits.into()))]);
    let credits = with_coin(text(held).font(ty::CAPTION), 12.0, p.text_dim).key(format!("queue-cloud-credits-{id}"));
    moves(away).then(bar).into_iter().chain([credits]).collect()
}

fn cancel_button(p: Palette, id: u64) -> El {
    Button::new(t("cloud.cancel"))
        .small()
        .key(format!("queue-cloud-cancel-{id}"))
        .on_press(move |s| cloud::cancel(s, id))
        .build(p)
}

fn here_button(s: &AppState, p: Palette, item: &Item) -> El {
    let (id, asks) = (item.id, item.keeps_paid_parts());
    let why = jobs::not_again(s, item).or_else(|| super::lacks_model(s, item));
    let here = Button::new(t("cloud.make_here"))
        .small()
        .key(format!("queue-cloud-here-{id}"))
        .disabled(why.is_some())
        .on_press(move |s| {
            s.queue.asks = asks.then_some(Ask::MakeHere(id));
            if !asks {
                super::start_pressed(s, Some(id));
                super::make_here(s, id);
            }
        });
    match why {
        Some(why) => here.help(why).build(p),
        None => here.build(p),
    }
}

fn stop_button(p: Palette, id: u64, stop: impl Fn(&mut AppState) + 'static) -> El {
    let stop = move |s: &mut AppState| {
        if !super::stop_too_soon(s, Some(id)) {
            stop(s);
        }
    };
    Button::new(t("queue.stop")).small().icon(&icons::STOP).key("queue-stop").on_press(stop).build(p)
}

fn retry_button(p: Palette, id: u64, why: Option<String>) -> El {
    let retry =
        Button::new(t("queue.retry")).small().key(format!("queue-retry-{id}")).disabled(why.is_some()).on_press(
            move |s| {
                s.queue.asks = None;
                super::start_pressed(s, Some(id));
                super::retry(s, id);
            },
        );
    match why {
        Some(why) => retry.help(why).build(p),
        None => retry.build(p),
    }
}

fn remove_button(s: &AppState, p: Palette, item: &Item) -> El {
    let (id, asks, is_away) = (item.id, item.keeps_paid_parts(), item.away.is_some());
    let is_saving = s.queue.saving == Some(id);
    let help = match (is_saving, asks) {
        (true, _) => t("modules.busy_export"),
        (_, true) => lost(item),
        _ if item.book.is_some() => t("queue.remove_book_help"),
        _ => jobs::question(item).filter(|_| !is_away).map_or_else(|| t("queue.remove_help"), |asks| asks.help),
    };
    Button::new(t("queue.remove"))
        .ghost()
        .small()
        .key(format!("queue-remove-{id}"))
        .disabled(is_saving || cloud::is_adding(s, id))
        .help(help)
        .on_press(move |s| {
            if is_away {
                s.queue.asks = asks.then_some(Ask::Remove(id));
                if !asks {
                    super::remove(s, id);
                }
                return;
            }
            redub::turn::keep_lines(s);
            ask_or_end(s, id);
        })
        .build(p)
}

fn ask_or_end(s: &mut AppState, id: u64) {
    let asks = s.queue.get(id).and_then(jobs::question);
    s.queue.asks = asks.map(|_| Ask::Remove(id));
    if s.queue.asks.is_none() {
        jobs::stop_or_remove(s, id);
    }
}

fn demo(s: &mut AppState, said: &str, voice: &str, lang: &str, model: &str) -> u64 {
    s.queue.add(demo_new(said, voice, lang, model), 0.0)
}

fn demo_new(said: &str, voice: &str, lang: &str, model: &str) -> New {
    New {
        kind: Kind::Speak,
        text: said.into(),
        voice_id: "me".into(),
        voice: voice.into(),
        lang: lang.into(),
        preset: String::new(),
        params: json!({ "model": model, "exact_stress": true }),
        accent: None,
        away: None,
    }
}

fn demo_cloud(s: &mut AppState, kind: Kind, phase: Phase, change: impl FnOnce(&mut Away)) -> u64 {
    let said = match kind {
        Kind::Speak => "A long text that is made in the cloud.",
        Kind::Book => "The Long Winter",
        Kind::Train => "Sage",
        _ => "game-tour.mp4",
    };
    demo_in_cloud(s, New { kind, ..demo_new(said, "Sage", "en", "auto") }, phase, change)
}

/// `new` as the cloud has it.
pub(in crate::ui) fn demo_in_cloud(s: &mut AppState, new: New, phase: Phase, change: impl FnOnce(&mut Away)) -> u64 {
    let mut away = Away {
        reference: "demo".into(),
        job: Some("job".into()),
        tier: 1,
        credits: 1_240,
        returned: 0,
        phase,
        pct: 0.4,
        about_s: Some(260.0),
        seq: 0,
        have: Vec::new(),
        cut: vec![],
        sizes: Default::default(),
        held: None,
        model: "zonos".into(),
        rev: 1,
        parts: 1,
        license: Some("demo".into()),
        canceling: false,
        fault: None,
        unreported: false,
        chapters: None,
        checked: false,
        starting: false,
        was: None,
        normox: None,
    };
    change(&mut away);
    s.queue.add(New { away: Some(away), ..new }, 0.0)
}

pub(in crate::ui) fn demo_waiting(s: &mut AppState) {
    demo(
        s,
        "The second chapter starts on a cold morning, long before anyone in the house is awake.",
        "Sage",
        "en",
        "zonos",
    );
    demo(s, "Привіт! За хвилину цей абзац прозвучить моїм власним голосом.", "Anna", "uk", "auto");
}

/// A job of the API runs, and another one waits between the items of the app.
fn scene_api(s: &mut AppState) {
    scene_mixed(s);
    playbar::close(s);
    s.queue.items.retain(|i| i.status != Status::Running && i.status != Status::Stopped);
    demo_book(s, "The Time Machine", "Sage", None);
    s.queue.items.iter_mut().zip(1..).for_each(|(i, n)| i.added = f64::from(n));
    let said = "A letter that a script reads aloud every morning, with the news of the day and the weather, and then \
                the list of what is planned until the evening.";
    s.api.line = vec![
        demo_job("queue-1", "redub.transcribe", "Interview with the harbor master.mp3", 0.0, LineState::Running),
        LineItem {
            voice_id: s.shell.active_voice.clone(),
            ..demo_job("queue-2", "tts.generate", said, 3.5, LineState::Waiting)
        },
    ];
}

/// The license was lost: what was added in Commercial mode waits, one of each look, and a text of Personal mode is made.
fn scene_license(s: &mut AppState) {
    scene_side_jobs(s);
    s.queue.items.retain(|i| i.status == Status::Waiting);
    s.queue.items.iter_mut().for_each(|i| i.commercial = true);
    let own = demo(s, "A short note for myself.", "Sage", "en", "auto");
    s.queue.started(own);
    speak::demo_part(s, own, 3, 9);
    let waits = demo_job("queue-1", "tts.generate", "The news of the day.", 9.0, LineState::Waiting);
    s.api.line = vec![LineItem { waits_for_license: true, ..waits }];
    license::demo_lost(s);
}

pub(in crate::ui) fn demo_job(id: &str, method: &str, title: &str, added: f64, state: LineState) -> LineItem {
    LineItem {
        id: id.into(),
        method: method.into(),
        title: title.into(),
        voice_id: None,
        added,
        state,
        was: None,
        waits_for_license: false,
        waits_for_cloud: false,
    }
}

/// A text of six paragraphs in the cloud, next in line, made, failed and stopped.
fn scene_long_text(s: &mut AppState) {
    scene_commercial(s);
    let said =
        ["The old lighthouse stood at the very edge of the cape, where the land ended and the open sea began."; 6];
    let said = said.join("\n\n");
    for phase in [Phase::Starting, Phase::Making] {
        let id = demo_cloud(s, Kind::Speak, phase, |_| ());
        s.queue.change(id, |item| item.text.clone_from(&said));
    }
    for status in [Status::Waiting, Status::Done, Status::Failed, Status::Stopped] {
        let id = demo(s, &said, "Sage", "en", "auto");
        s.queue.change(id, |item| item.status = status);
    }
}

/// Ended today, yesterday, some days ago, last year, and in a version that did not keep when.
fn scene_days(s: &mut AppState) {
    scene_empty(s);
    demo_waiting(s);
    let days = [None, Some(400), Some(9), Some(1), Some(1), Some(0), Some(0)];
    let said = [
        "A text from long ago.",
        "The first chapter of the winter book.",
        "A greeting for the answering machine.",
        "The news of the week, read in two minutes.",
        YESTERDAY,
        "A text that could not be made.",
        "The old lighthouse stood at the very edge of the cape.",
    ];
    for (days, said) in days.into_iter().zip(said) {
        let id = demo(s, said, "Sage", "en", "auto");
        let failed = said.contains("not be made");
        s.queue.change(id, |item| item.status = if failed { Status::Failed } else { Status::Done });
        s.queue.change(id, |item| item.ended = days.map(|days| noon(days).timestamp()));
    }
}

fn noon(days_ago: u64) -> DateTime<Local> {
    let day = Local::now().date_naive() - chrono::Days::new(days_ago);
    day.and_hms_opt(12, 0, 0).and_then(|noon| noon.and_local_timezone(Local).earliest()).unwrap_or_default()
}

fn scene_empty(s: &mut AppState) {
    speak::demo_voice(s, true);
    speak::demo_models(s);
    s.screen = Screen::Queue;
}

const YESTERDAY: &str = "Yesterday's text, made while the computer had nothing else to do.";

pub(in crate::ui) fn scene_mixed(s: &mut AppState) {
    scene_empty(s);
    let done = demo(s, YESTERDAY, "Sage", "en", "auto");
    s.queue.started(done);
    let made = Made {
        path: "/tmp/queue1.mp3".into(),
        play: "/tmp/queue1.wav".into(),
        duration_s: 151.0,
        elapsed_s: Some(48.0),
        personal: false,
        made_by: Some("omnivoice".into()),
    };
    s.queue.done(done, made);
    let failed = demo(s, "A text that could not be made.", "Sage", "pl", "voxcpm");
    s.queue.started(failed);
    s.queue.failed(
        failed,
        "No installed voice model speaks Polish, and the one that did was removed while this text was waiting. \
         Install one in Settings > Modules, choose it in Speak, and then try this text again."
            .into(),
    );
    let stopped = demo(s, "A text that was stopped half way.", "Sage", "en", "auto");
    s.queue.started(stopped);
    s.queue.stopped(stopped);
    let running = demo(
        s,
        "The first sentence of the text is long enough to be cut at the end of its line, because a queue is made for \
         long texts.\n\nA second paragraph follows it.",
        "Sage",
        "en",
        "chatterbox",
    );
    s.queue.started(running);
    speak::demo_part(s, running, 12, 47);
    demo_waiting(s);
    let what = Said::key("playbar.speak_result");
    let (source, status) = (playbar::Source::Speak, playbar::Status::Playing);
    playbar::scene_now(s, "/tmp/queue1.wav", one_line(YESTERDAY), what, source, status, 42.0, 151.0);
    s.playbar.now.as_mut().unwrap().item = Some(done);
}

/// One queue with results of both modes, in Commercial mode.
pub(in crate::ui) fn scene_both_modes(s: &mut AppState) {
    scene_mixed(s);
    license::demo(s, true, true);
    let voice = "The narrator of the long winter evenings by the fire. ".repeat(3);
    let personal = Item { id: 100, personal: true, voice, ..s.queue.items[0].clone() };
    s.queue.items.truncate(1);
    s.queue.items.push(personal);
}

fn demo_book(s: &mut AppState, title: &str, voice: &str, id: Option<&str>) -> u64 {
    let new = NewBook {
        step: Step::Start,
        id: id.map(str::to_owned),
        source: Some(format!("/home/me/Books/{title}.epub").into()),
        title: title.into(),
        voice_id: "me".into(),
        voice: voice.into(),
        lang: "en".into(),
        preset: String::new(),
        params: json!({ "speed": 1.0 }),
        chapters: Some(json!([])),
        audio_s: 5400.0,
        awaits: Default::default(),
        numbers: Vec::new(),
    };
    s.queue.put_book(new, 0.0)
}

/// A book in every state among texts, one of them being read.
fn scene_books(s: &mut AppState) {
    book::scene_generating(s);
    s.screen = Screen::Queue;
    let read = s.book.project.clone().unwrap_or_default();
    let done = demo_book(s, "The Time Machine", "Sage", Some("time-machine"));
    s.queue.started(done);
    s.queue.book_done(done, 14_400.0, 4_300.0);
    let failed = demo_book(s, "Dracula", "Sage", Some("dracula"));
    s.queue.started(failed);
    s.queue.failed(failed, "There is not enough free space on the disk to go on with this book.".into());
    let canceled = demo_book(s, "Emma", "Sage", Some("emma"));
    s.queue.started(canceled);
    s.queue.stopped(canceled);
    let paused = demo_book(s, "Around the World in Eighty Days", "Sage", Some("eighty-days"));
    s.queue.started(paused);
    s.queue.book_paused(paused, false);
    let mut stopped = read.clone();
    (stopped.id, stopped.status, stopped.license) = ("eighty-days".into(), "paused".into(), None);
    s.book.recent.push(stopped);
    let running = demo_book(s, &read.title, "Sage", Some(&read.id));
    s.queue.started(running);
    demo_waiting(s);
    demo_book(s, "The Count of Monte Cristo, in five volumes with the notes of every edition", "Anna", None);
}

/// Jobs of the Edit tab in every state, with a text and a book that wait.
fn scene_edits(s: &mut AppState) {
    redub::turn::scene_queue(s);
    demo_waiting(s);
    s.queue.items.pop();
    demo_book(s, "The Time Machine", "Sage", None);
}

pub(in crate::ui) fn demo_text(s: &mut AppState) {
    demo_waiting(s);
    let last = s.queue.items.last().map(|i| i.id);
    s.queue.items.retain(|i| i.kind != Kind::Speak || Some(i.id) == last);
}

fn scene_trainings(s: &mut AppState) {
    train::turn::scene_queue(s);
    s.screen = Screen::Queue;
}

fn scene_pausing(s: &mut AppState) {
    scene_trainings(s);
    s.train.pausing = true;
}

/// The jobs of Design and of the Book screen beside a training, a text and a book.
fn scene_side_jobs(s: &mut AppState) {
    scene_trainings(s);
    s.queue.items.retain(|i| matches!(i.status, Status::Running));
    design::turn::demo_queue(s);
    let queue = std::mem::take(&mut s.queue);
    book::scene_cast_found(s);
    s.queue = queue;
    book::side_jobs(s);
    s.shell.toasts.clear();
    s.screen = Screen::Queue;
    demo_waiting(s);
    s.queue.items.pop();
    demo_book(s, "The Time Machine", "Sage", None);
    let again = demo_book(s, "Dracula", "Sage", Some("dracula"));
    let item = s.queue.items.iter_mut().find(|i| i.id == again).expect("added");
    item.params = serde_json::json!({ "chapters": [2, 5] });
    item.book.as_mut().expect("a book").step = Step::Reread;
}

/// The app was closed while a job was made, one of each kind that begins again.
fn scene_interrupted(s: &mut AppState) {
    scene_edits(s);
    let edit = s.queue.running().and_then(|id| s.queue.get(id)).cloned().expect("an edit job");
    scene_side_jobs(s);
    (s.redub, s.train, s.design, s.book) = Default::default();
    s.queue.items.insert(0, Item { id: s.queue.next_id, ..edit });
    s.queue.next_id += 1;
    let mut kinds = Vec::new();
    s.queue.items.retain_mut(|i| {
        let job = i.job.is_some() && !i.goes_on() && i.status != Status::Done;
        if job && !kinds.contains(&i.kind) {
            kinds.push(i.kind);
            i.status = Status::Paused;
        }
        i.status != Status::Running && (i.job.is_none() || i.status == Status::Paused)
    });
}

fn scene_discard(s: &mut AppState) {
    scene_trainings(s);
    s.queue.asks = s.queue.items.iter().find(|i| i.goes_on()).map(|i| Ask::Remove(i.id));
}

fn scene_remove_lines(s: &mut AppState) {
    scene_edits(s);
    s.queue.asks = s.queue.items.iter().find(|i| i.needed()).map(|i| Ask::Remove(i.id));
}

/// The paused book was begun in Personal mode, and Commercial mode is on.
fn scene_books_commercial(s: &mut AppState) {
    scene_books(s);
    s.queue.items.retain(|i| i.status == Status::Paused);
    license::demo(s, true, true);
}

/// The paused book is open on the Book screen, with another voice picked since.
fn scene_books_other_voice(s: &mut AppState) {
    scene_books(s);
    s.queue.items.retain(|i| i.status == Status::Running);
    let id = s.queue.items[0].id;
    s.queue.book_paused(id, false);
    let read = s.book.project.as_mut().expect("the book");
    (read.status, read.voice_id) = ("paused".into(), Some("sage".into()));
}

/// A pause of the book holds its new chapters too, beside a chapter that an earlier Cancel stopped.
fn scene_book_held(s: &mut AppState) {
    scene_books_other_voice(s);
    let read = s.book.project.as_mut().expect("the book");
    read.voice_id = Some("me".into());
    let id = read.id.clone();
    let rows = [
        (Step::Reread, Status::Stopped, vec![3]),
        (Step::Reread, Status::Paused, vec![6]),
        (Step::Add, Status::Paused, vec![7, 8, 9]),
    ];
    for (step, status, numbers) in rows {
        let new = s.queue.next_id;
        let mut item = s.queue.items[0].clone();
        (item.id, item.status) = (new, status);
        item.params = json!({ "id": id, "chapters": numbers.iter().map(|n| n - 1).collect::<Vec<u32>>() });
        let book = item.book.as_mut().expect("a book");
        (book.step, book.begun, book.numbers) = (step, false, numbers);
        s.queue.items.push(item);
        s.queue.next_id += 1;
    }
    demo_waiting(s);
    s.queue.items.pop();
}

fn scene_paused(s: &mut AppState) {
    scene_empty(s);
    demo_waiting(s);
    s.queue.set_paused(true);
}

/// Each item of the mixed scene alone, with its whole text.
fn scene_open(s: &mut AppState, id: u64) {
    scene_mixed(s);
    s.queue.items.retain(|i| i.id == id);
    s.queue.items[0].text = "A paragraph of a long text, as it was typed in Speak.\n\n".repeat(20);
    s.queue.open_row = Some(id);
}

const NO_MEMORY: &str =
    "ZONOS3-Mini cannot run now: there is not enough free RAM. Close other apps, or choose a smaller model.";

fn scene_put_back(s: &mut AppState) {
    scene_mixed(s);
    s.queue.items[4..].iter_mut().for_each(|i| i.error = Some(NO_MEMORY.into()));
}

fn scene_model_menu(s: &mut AppState) {
    scene_mixed(s);
    s.queue.menu = Some(models::Menu::Change(6));
}

fn scene_again_menu(s: &mut AppState) {
    scene_mixed(s);
    s.queue.items.truncate(1);
    s.queue.menu = Some(models::Menu::Again(1));
}

/// The menu to make a result of the cloud again.
pub(in crate::ui) fn scene_again_cloud(s: &mut AppState) {
    scene_rows(s);
    crate::ui::voicemodels::demo_missing(s);
    s.screen = crate::state::Screen::Queue;
    let done = demo_cloud(s, Kind::Speak, Phase::Fetching, |_| ());
    let text = s.queue.get(TEXT_ROW).map(|item| item.params["text"].clone());
    s.queue.change(done, |i| i.params["text"] = text.unwrap_or_default());
    s.queue.done(
        done,
        Made {
            path: "/tmp/queue5.wav".into(),
            play: "/tmp/queue5.wav".into(),
            duration_s: 151.0,
            elapsed_s: Some(48.0),
            personal: false,
            made_by: Some("zonos".into()),
        },
    );
    s.queue.menu = Some(models::Menu::Again(done));
}

fn scene_model_menu_commercial(s: &mut AppState) {
    scene_model_menu(s);
    license::demo(s, true, true);
}

pub(in crate::ui) fn scene_paused_memory(s: &mut AppState) {
    scene_empty(s);
    demo_waiting(s);
    s.queue.items[1].params["model"] = json!("zonos");
    s.queue.started(1);
    let why = "ZONOS3-Mini cannot run now: the graphics card does not have enough free memory for it (1.5 of the card's \
               4.0 GB were free). Close programs that use the graphics card, or pick another model.";
    s.queue.out_of_memory(1, why.into());
}

fn scene_failed(s: &mut AppState) {
    scene_empty(s);
    for (said, failed) in [("The first text.", true), ("The second text.", false), ("The third text.", true)] {
        let id = demo(s, said, "Sage", "en", "auto");
        s.queue.started(id);
        if failed {
            s.queue.failed(id, "The voice model stopped while it was speaking.".into());
        } else {
            s.queue.stopped(id);
        }
    }
}

fn scene_left(s: &mut AppState) {
    scene_empty(s);
    s.onboarding.device = Some(DeviceInfo {
        backend: Some("cuda".into()),
        name: Some("NVIDIA GeForce RTX 4070".into()),
        vram_gb: Some(12.0),
        version: None,
        vendor: Some("nvidia".into()),
        cpu_fallback: Vec::new(),
    });
    for _ in 0..2 {
        demo(s, &"A long text that waits for its turn. ".repeat(400), "Sage", "en", "omnivoice");
    }
    s.queue.items.iter_mut().for_each(|i| i.preset = "speak omnivoice Best me en 1".into());
}

fn scene_left_failed(s: &mut AppState) {
    scene_left(s);
    let failed = demo(s, "A text that could not be made.", "Sage", "en", "auto");
    s.queue.started(failed);
    s.queue.failed(failed, "The voice model stopped while it was speaking.".into());
}

/// The whole tab in the smallest window: the header, and a row of each kind but the one being made.
fn scene_whole(s: &mut AppState) {
    scene_mixed(s);
    playbar::close(s);
    s.queue.items.retain(|i| !matches!(i.status, Status::Running | Status::Stopped));
    let rows = [
        (5, "speak zonos Best me+rvc en 1", "The second chapter starts on a cold morning. ".repeat(200)),
        (6, "speak holos Best me+rvc uk 1", "Привіт! Це перший абзац.\n\nА це другий абзац того самого тексту.".into()),
    ];
    for (id, preset, text) in rows {
        book::note_speed(s, preset.into(), 0.3);
        s.queue.change(id, |i| (i.preset, i.text) = (preset.into(), text));
    }
    s.queue.set_paused(true);
    s.queue.open_row = Some(6);
}

fn scene_clear_confirm(s: &mut AppState) {
    scene_mixed(s);
    s.queue.asks = Some(Ask::Clear);
}

fn scene_parts_lost(s: &mut AppState, asks: impl Fn(u64) -> Ask) {
    scene_commercial(s);
    let parts = |away: &mut Away| (away.parts, away.have) = (3, vec!["out-0000.wav".into()]);
    let id = demo_cloud(s, Kind::Speak, Phase::Joining, parts);
    s.queue.failed(id, "The cloud no longer has the result.".into());
    s.queue.asks = Some(asks(id));
}

const PHASES: [Phase; 6] =
    [Phase::Packing, Phase::Sending, Phase::Starting, Phase::Making, Phase::Fetching, Phase::Joining];

const HELD: &str = "The cloud cannot be reached. It will be asked again.";

fn scene_commercial(s: &mut AppState) {
    scene_empty(s);
    license::demo(s, true, true);
}

fn scene_cloud(s: &mut AppState) {
    scene_commercial(s);
    for phase in PHASES {
        let about_s = matches!(phase, Phase::Starting | Phase::Making).then_some(260.0);
        demo_cloud(s, Kind::Speak, phase, |away| away.about_s = about_s);
    }
    demo_cloud(s, Kind::Speak, Phase::Making, |away| away.held = Some(HELD.into()));
}

/// The rows that [`scene_cloud`] has below the edge of the smallest window.
fn scene_cloud_held(s: &mut AppState) {
    scene_commercial(s);
    demo_cloud(s, Kind::Speak, Phase::Making, |away| away.held = Some(HELD.into()));
    demo_cloud(s, Kind::Speak, Phase::Making, |_| ());
    demo_cloud(s, Kind::Speak, Phase::Joining, |away| away.about_s = None);
    demo_cloud(s, Kind::Speak, Phase::Making, |away| (away.canceling, away.held) = (true, Some(HELD.into())));
    demo_cloud(s, Kind::Book, Phase::Fetching, |_| ());
}

/// The first job waits for a computer, the second for less than a minute more, the third is about to start.
fn scene_cloud_waits(s: &mut AppState) {
    scene_commercial(s);
    for wait_s in [Some(720), Some(30), None] {
        let id = demo_cloud(s, Kind::Speak, Phase::Starting, |_| ());
        if let Some(wait_s) = wait_s {
            cloud::demo_waits(s, id, wait_s);
        }
    }
    for usual_s in [Some(740), None] {
        let id = demo_cloud(s, Kind::Speak, Phase::Starting, |_| ());
        cloud::demo_no_card(s, id, usual_s);
    }
}

fn scene_cloud_finished(s: &mut AppState) {
    scene_commercial(s);
    let made = |path: &str| Made {
        path: path.into(),
        play: path.into(),
        duration_s: 151.0,
        elapsed_s: Some(48.0),
        personal: false,
        made_by: Some("zonos".into()),
    };
    let book = demo_cloud(s, Kind::Book, Phase::Joining, |_| ());
    s.queue.done(book, made("/tmp/The Long Winter"));
    let failed_book = demo_cloud(s, Kind::Book, Phase::Making, |away| away.returned = 1);
    s.queue.failed(failed_book, "This took too long in the cloud.".into());
    let stopped = demo_cloud(s, Kind::Speak, Phase::Making, |away| away.returned = 320);
    s.queue.stopped(stopped);
    let failed = demo_cloud(s, Kind::Speak, Phase::Making, |away| away.returned = 1_240);
    s.queue.failed(failed, "The computer in the cloud did not get ready.".into());
    let done = demo_cloud(s, Kind::Speak, Phase::Fetching, |_| ());
    s.queue.done(done, made("/tmp/queue5.wav"));
}

fn scene_book(s: &mut AppState) {
    scene_commercial(s);
    let some = |away: &mut Away| {
        away.returned = 880;
        away.chapters = Some(Chapters { came: 7, all: 24, left: (7..24).collect(), ..Default::default() });
    };
    let folder = || Some("/tmp/The Long Winter".into());
    demo_cloud(s, Kind::Book, Phase::Making, |away| away.about_s = Some(2_600.0));
    let failed = demo_cloud(s, Kind::Book, Phase::Making, some);
    s.queue.failed(failed, t("cloud.failed_timeout"));
    let stopped = demo_cloud(s, Kind::Book, Phase::Making, some);
    s.queue.stopped(stopped);
    let done = demo_cloud(s, Kind::Book, Phase::Fetching, |_| ());
    s.queue.away_book_done(done);
    for id in [failed, stopped, done] {
        s.queue.kept_in(id, folder());
    }
}

/// The request of a book with chapters of `chars` characters.
pub(in crate::ui) fn demo_book_params(chapters: usize, chars: usize) -> serde_json::Value {
    let text = "word ".repeat(chars.div_ceil(5));
    let chapter = |n| json!({ "title": format!("Part {n}"), "text": &text[..chars - 6] });
    json!({ "title": "The Long Winter", "voice_id": "me", "chapters": (1..=chapters).map(chapter).collect::<Vec<_>>() })
}

/// A book that ended with three of its five chapters, below one that is being made.
pub(in crate::ui) fn scene_book_rest(s: &mut AppState) {
    scene_commercial(s);
    cloud::demo(s);
    s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
    demo_cloud(s, Kind::Book, Phase::Making, |away| away.about_s = Some(2_600.0));
    let id = demo_cloud(s, Kind::Book, Phase::Making, |away| {
        away.returned = 880;
        away.chapters = Some(Chapters { came: 3, all: 5, left: vec![3, 4], ..Default::default() });
    });
    s.queue.failed(id, t("cloud.failed_timeout"));
    s.queue.kept_in(id, Some("/tmp/The Long Winter".into()));
}

/// A book that ended with some of its chapters.
pub(in crate::ui) fn demo_sent(s: &mut AppState, key: u64) {
    let came = Chapters { key, came: 1_999, all: 2_000, left: vec![1_999], ..Default::default() };
    let id = demo_cloud(s, Kind::Book, Phase::Making, |away| away.chapters = Some(came));
    s.queue.stopped(id);
}

/// The cloud reads these chapters of a book of this computer, and the first of them are in it.
pub(in crate::ui) fn demo_begun(s: &mut AppState, book: &str, keys: &[u64], taken: usize) {
    let sent: Vec<_> = (4..).zip(keys).map(|(number, key)| super::Sent { number, key: *key }).collect();
    let all = sent.len();
    let taken_names = (0..taken).map(|n| format!("out-{n:04}.mp3")).collect();
    let begun = super::Begun { id: book.into(), sent, taken: taken_names, ..Default::default() };
    let id = demo_cloud(s, Kind::Book, Phase::Making, |away| {
        (away.parts, away.about_s) = (all as u32, Some(1_500.0));
        away.chapters = Some(Chapters { came: taken, all, begun: Some(begun), ..Default::default() });
    });
    s.queue.change(id, |item| item.text = "Moby-Dick".into());
    s.queue.kept_in(id, Some("/tmp/books".into()));
}

fn scene_book_begun(s: &mut AppState) {
    scene_commercial(s);
    cloud::demo(s);
    demo_begun(s, "book", &[0; 6], 2);
}

/// Three books are over: one has chapters left out, the M4B of the next was not made, and two chapters of the last did
/// not come.
fn scene_book_begun_m4b(s: &mut AppState) {
    scene_commercial(s);
    cloud::demo(s);
    for (left_out, lacks_m4b, taken) in [(2, false, 6), (0, true, 6), (0, false, 4)] {
        demo_begun(s, "book", &[0; 6], taken);
        let id = s.queue.items.last().map_or(0, |item| item.id);
        s.queue.away_mut(id, |away| {
            let begun = away.chapters.as_mut().and_then(|chapters| chapters.begun.as_mut()).expect("it reads for one");
            (begun.left_out, begun.lacks_m4b) = (left_out, lacks_m4b);
            begun.missing = begun.sent[taken..].to_vec();
        });
        s.queue.change(id, |item| item.status = if taken < 6 { Status::Stopped } else { Status::Done });
    }
}

/// The rest of the book is to be sent: the menu, or what stands in the row once an offer is chosen.
fn scene_rest(s: &mut AppState, is_open: bool) {
    scene_book_rest(s);
    let id = s.queue.items.last().map_or(0, |item| item.id);
    rest::demo(s, id, pack::book(demo_book_params(2, 60_000), "zonos"), is_open);
}

/// A text and a book of this computer wait below one that is being made, and a text has failed. Each is long enough for
/// the cloud.
pub(in crate::ui) fn scene_rows(s: &mut AppState) {
    scene_commercial(s);
    cloud::demo(s);
    s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
    let running = demo(s, "The first text of the queue is being made now.", "Sage", "en", "zonos");
    s.queue.started(running);
    let line = "The second chapter starts on a cold morning, long before anyone in the house is awake.\n";
    let text = |s: &mut AppState, model| {
        let said = line.repeat(300);
        let id = demo(s, said.trim(), "Sage", "en", model);
        s.queue.change(id, |i| i.params["text"] = said.trim().into());
        id
    };
    let failed = text(s, "zonos");
    s.queue.started(failed);
    s.queue.failed(failed, "There is not enough memory for this. Close other programs and try again.".into());
    text(s, "zonos");
    let book = demo_book(s, "The Long Winter", "Sage", None);
    let mut params = demo_book_params(5, 10_000);
    let chapters = params["chapters"].take();
    (params["model"], params["output_format"]) = (json!("zonos"), json!("mp3"));
    s.queue.change(book, |i| {
        i.params = params;
        if let Some(book) = &mut i.book {
            book.chapters = Some(std::sync::Arc::new(chapters));
        }
    });
}

pub(in crate::ui) const FAILED_ROW: u64 = 2;
pub(in crate::ui) const TEXT_ROW: u64 = 3;
pub(in crate::ui) const BOOK_ROW: u64 = 4;

/// The menu of a row, or what stands in it once an offer is chosen.
pub(in crate::ui) fn scene_row(s: &mut AppState, id: u64, is_open: bool, change: impl FnOnce(&mut AppState)) {
    scene_rows(s);
    change(s);
    rest::demo_row(s, id, is_open);
}

/// The menu of models of the row `id`, or the row once ZONOS3-Small is picked for it.
pub(in crate::ui) fn scene_small_row(s: &mut AppState, id: u64, has_menu: bool) {
    scene_rows(s);
    crate::ui::voicemodels::demo_missing(s);
    s.screen = crate::state::Screen::Queue;
    if has_menu {
        s.shell.speech_models.retain(|m| m.id == "zonos");
        s.queue.menu = Some(models::Menu::Change(id));
    } else {
        s.queue.change(id, |i| i.params["model"] = json!("zonos_small"));
    }
}

/// [`scene_row`] for a waiting job of Edit, or for a training.
fn scene_job_row(s: &mut AppState, kind: Kind, is_open: bool) {
    scene_rows(s);
    cloud::demo_training(s);
    let voice = s.queue.get(BOOK_ROW).map(|book| book.voice_id.clone());
    let job = |kind, title: &str, method, params, about| jobs::NewJob {
        kind,
        title: title.into(),
        voice_id: voice.clone().unwrap_or_default(),
        voice: "Sage".into(),
        lang: "en".into(),
        preset: String::new(),
        method,
        params,
        source: None,
        about,
        chapters: None,
    };
    let film = std::env::temp_dir().join("game-tour.mp4");
    let params = json!({
        "path": film, "voice_id": voice, "target_language": "en", "model": "zonos", "output": "video",
        "keep_background": false, "output_format": "mp3",
    });
    let about = json!({ "mode": "dub", "to": "en", "audio_s": 2_940.0 });
    let dub = s.queue.add_job(job(Kind::Dub, "game-tour.mp4", "redub.dub", params, about), 0.0);
    let params = json!({ "voice_id": voice, "epochs": 300 });
    let training = s.queue.add_job(job(Kind::Train, "My voice", "train.start", params, json!({ "epochs": 300 })), 0.0);
    let (id, found) = match kind {
        Kind::Train => (training, train::to_cloud::demo_recordings(384_000)),
        _ => (dub, redub::to_cloud::demo_film(2_940.0)),
    };
    if let Some(row) = s.queue.get(id).cloned() {
        measure::demo(s, &row, found);
    }
    rest::demo_row(s, id, is_open);
}

/// The rows after nothing came of sending them.
fn scene_unsent(s: &mut AppState) {
    scene_rows(s);
    for id in [FAILED_ROW, TEXT_ROW, BOOK_ROW] {
        s.queue.change(id, |i| (i.status, i.unsent) = (Status::Failed, Some(t("cloud.balance_held"))));
    }
}

/// Nobody knows what became of the jobs of a text and a book.
fn scene_unknown(s: &mut AppState) {
    scene_rows(s);
    let away = |s: &mut AppState, id: u64| {
        let of = demo_cloud(s, Kind::Speak, Phase::Sending, |away| away.starting = true);
        let away = s.queue.get(of).and_then(|item| item.away.clone());
        s.queue.items.retain(|item| item.id != of);
        let row = s.queue.get(id).cloned().expect("a row");
        s.queue.goes_to_cloud(id, row, away.expect("demo_cloud adds one"));
        s.queue.failed(id, t("cloud.unknown"));
    };
    for id in [TEXT_ROW, BOOK_ROW] {
        away(s, id);
    }
}

/// All is made, and the last chapters cannot be written.
fn scene_book_stuck(s: &mut AppState) {
    scene_commercial(s);
    let id = demo_cloud(s, Kind::Book, Phase::Fetching, |away| {
        (away.held, away.about_s) = (Some(t("cloud.unwritable")), None);
    });
    cloud::demo_ended(s, id);
    s.queue.asks = Some(Ask::Remove(id));
}

/// The license was replaced while the book was being made.
fn scene_book_foreign(s: &mut AppState) {
    scene_commercial(s);
    let id = demo_cloud(s, Kind::Book, Phase::Making, |away| {
        (away.license, away.job) = (Some("before".into()), Some("job".into()));
        (away.held, away.about_s) = (Some(t("cloud.no_license")), None);
    });
    s.queue.asks = Some(Ask::Remove(id));
}

fn demo_training(s: &mut AppState, phase: Phase, change: impl FnOnce(&mut Away)) -> u64 {
    let id = demo_cloud(s, Kind::Train, phase, change);
    s.queue.change(id, |i| (i.text, i.params) = (i.voice.clone(), json!({ "epochs": 300, "units": 1_920 })));
    id
}

/// A training that ended, one whose voice was added, one that failed and one that goes on.
fn scene_training(s: &mut AppState) {
    scene_commercial(s);
    s.shell.set_engine(shell::EngineStatus::Ready { device: None, tts: None, rvc: None });
    let has_model = |away: &mut Away| away.have = vec!["out-0000.mimvoice".into()];
    let waits = demo_training(s, Phase::Fetching, has_model);
    s.queue.trained(waits, Some(3_310.0));
    let added = demo_training(s, Phase::Fetching, |_| ());
    s.queue.trained(added, Some(3_310.0));
    let failed = demo_training(s, Phase::Making, |away| away.returned = 1_240);
    s.queue.failed(failed, t("cloud.failed_recordings"));
    demo_training(s, Phase::Making, |_| ());
}

fn scene_left_result(s: &mut AppState) {
    scene_training(s);
    s.queue.left_result = Some(s.shell.data_dir.join("away/1-kept-1/out-0000.mp3"));
}

fn scene_left_voice(s: &mut AppState) {
    scene_training(s);
    s.queue.left_result = Some(s.shell.data_dir.join("away/1").join(TRAINED));
}

/// A dub on its way, one that failed and one that is done.
fn scene_cloud_dub(s: &mut AppState) {
    scene_commercial(s);
    demo_cloud(s, Kind::Dub, Phase::Sending, |away| away.about_s = None);
    demo_cloud(s, Kind::Dub, Phase::Making, |_| ());
    let failed = demo_cloud(s, Kind::Dub, Phase::Making, |away| away.returned = 1_240);
    s.queue.failed(failed, t("cloud.media_changed"));
    let done = demo_cloud(s, Kind::Dub, Phase::Fetching, |_| ());
    let made = Made {
        path: "/tmp/redub_1.mp4".into(),
        play: "/tmp/redub_1.wav".into(),
        duration_s: 2_940.0,
        elapsed_s: Some(1_260.0),
        personal: false,
        made_by: Some("zonos".into()),
    };
    s.queue.done(done, made);
}

fn scene_waits(s: &mut AppState) {
    train::scene_running(s);
    s.screen = Screen::Queue;
    demo_waiting(s);
}

pub fn scenes() -> &'static [crate::ui::Scene] {
    &[
        ("queue_empty", scene_empty),
        ("queue_mixed", scene_mixed),
        ("queue_both_modes", scene_both_modes),
        ("queue_books", scene_books),
        ("queue_edits", scene_edits),
        ("queue_remove_lines", scene_remove_lines),
        ("queue_trainings", scene_trainings),
        ("queue_pausing", scene_pausing),
        ("queue_side_jobs", scene_side_jobs),
        ("queue_interrupted", scene_interrupted),
        ("queue_discard_training", scene_discard),
        ("queue_books_commercial", scene_books_commercial),
        ("queue_books_other_voice", scene_books_other_voice),
        ("queue_book_held", scene_book_held),
        ("queue_paused", scene_paused),
        ("queue_open_done", |s| scene_open(s, 1)),
        ("queue_open_failed", |s| scene_open(s, 2)),
        ("queue_open_stopped", |s| scene_open(s, 3)),
        ("queue_open_running", |s| scene_open(s, 4)),
        ("queue_open_waiting", |s| {
            scene_open(s, 5);
            demo_waiting(s);
            s.queue.open_row = Some(7);
        }),
        ("queue_put_back", scene_put_back),
        ("queue_model_menu", scene_model_menu),
        ("queue_again_menu", scene_again_menu),
        ("queue_model_menu_commercial", scene_model_menu_commercial),
        ("queue_paused_memory", scene_paused_memory),
        ("queue_failed", scene_failed),
        ("queue_left", scene_left),
        ("queue_left_failed", scene_left_failed),
        ("queue_whole", scene_whole),
        ("queue_clear_confirm", scene_clear_confirm),
        ("queue-cloud-parts-lost", |s| scene_parts_lost(s, Ask::Remove)),
        ("queue-cloud-parts-lost-here", |s| scene_parts_lost(s, Ask::MakeHere)),
        ("queue-cloud-parts-lost-clear", |s| scene_parts_lost(s, |_| Ask::Clear)),
        ("queue_waits", scene_waits),
        ("queue_api", scene_api),
        ("queue_license", scene_license),
        ("queue-cloud", scene_cloud),
        ("queue-cloud-held", scene_cloud_held),
        ("queue-cloud-waits", scene_cloud_waits),
        ("queue-long-text", scene_long_text),
        ("queue-days", scene_days),
        ("queue-cloud-finished", scene_cloud_finished),
        ("queue-cloud-book", scene_book),
        ("queue-cloud-book-stuck", scene_book_stuck),
        ("queue-cloud-book-rest", scene_book_rest),
        ("queue-cloud-book-begun", scene_book_begun),
        ("queue-cloud-book-begun-m4b", scene_book_begun_m4b),
        ("queue-cloud-book-foreign", scene_book_foreign),
        ("queue-cloud-book-rest-waits", |s| {
            scene_book_rest(s);
            let id = s.queue.items.last().map_or(0, |item| item.id);
            s.queue.away_mut(id, |away| away.unreported = true);
        }),
        ("queue-cloud-book-rest-menu", |s| scene_rest(s, true)),
        ("queue-cloud-book-rest-chosen", |s| scene_rest(s, false)),
        ("queue-rows", scene_rows),
        ("queue-rows-unsent", scene_unsent),
        ("queue-rows-unknown", scene_unknown),
        ("queue-row-text-chosen", |s| scene_row(s, TEXT_ROW, false, |_| ())),
        ("queue-row-book-chosen", |s| scene_row(s, BOOK_ROW, false, |_| ())),
        ("queue-row-failed-chosen", |s| scene_row(s, FAILED_ROW, false, |_| ())),
        ("queue-row-dub-menu", |s| scene_job_row(s, Kind::Dub, true)),
        ("queue-row-dub-chosen", |s| scene_job_row(s, Kind::Dub, false)),
        ("queue-row-train-menu", |s| scene_job_row(s, Kind::Train, true)),
        ("queue-row-train-chosen", |s| scene_job_row(s, Kind::Train, false)),
        ("queue-cloud-train", scene_training),
        ("queue-left-voice", scene_left_voice),
        ("queue-left-result", scene_left_result),
        ("queue-cloud-train-refused", |s| {
            scene_training(s);
            let why = "This voice file is damaged. Ask for a new copy.";
            let args: [(&str, &dyn std::fmt::Display); 3] =
                [("why", &why), ("mail", &"mimvox@hevlich.com"), ("job", &"b6aab4d6-3bc7-4c79-9cff-8738e4a6b933")];
            s.queue.not_added(1, Some(tf("cloud.not_added", &args)));
        }),
        ("queue-cloud-train-lost", |s| {
            scene_training(s);
            s.queue.asks = Some(Ask::Remove(1));
        }),
        ("queue-cloud-dub", scene_cloud_dub),
    ]
}

fn play(s: &mut AppState, id: u64) {
    listen::pick(s, id);
}

fn player_item(s: &AppState) -> Option<(u64, bool)> {
    let now = s.playbar.now.as_ref()?;
    let id = now.item.filter(|id| listen::in_player(s, *id))?;
    Some((id, now.status == playbar::Status::Playing))
}

fn progress(s: &AppState) -> Option<(usize, usize, Option<f32>)> {
    speak::item_made(s).filter(|item| s.queue.running() == Some(*item)).and_then(|_| speak::progress(s))
}

fn open_in_speak(s: &mut AppState, id: u64) {
    s.queue.asks = None;
    if let Some(item) = s.queue.get(id).cloned() {
        speak::load_item(s, &item);
    }
}

/// Every sentence the transport can store with an item, in the language of now. The scenes cannot show them all, and
/// not in this language: once stored, a sentence keeps its own.
#[cfg(test)]
pub(in crate::ui) fn stored_sentences() -> Vec<String> {
    let english: std::collections::BTreeMap<String, String> = serde_json::from_str(Lang::En.source()).unwrap();
    let is_plural = |key: &str| key.ends_with(".one") || key.ends_with(".other");
    let of_cloud = english.iter().filter(|(key, said)| key.starts_with("cloud.") && said.ends_with('.'));
    let others = [
        "errors.unknown",
        "license.choose_voice",
        "license.origin_refused",
        "license.revoked",
        "license.unconfirmed",
        "license.why_model",
        "license.why_stress",
        "speak.voice_not_found",
        "speak.wait_engine",
        "voices.engine_not_running",
        "voices.save_file_failed",
    ];
    let keys = of_cloud.map(|(key, _)| key.as_str()).filter(|key| !is_plural(key)).chain(others);
    let owed: [(&str, &dyn std::fmt::Display); 1] = [("n", &grouped(1_240))];
    let plurals =
        [tn("cloud.debt", 1_240, &owed), tn("cloud.short", 1_240, &owed), tn("cloud.several_files", 12, &[("n", &12)])];
    let count = tf("cloud.book_part", &[("done", &1_999), ("all", &2_000)]);
    let of_a_book = ["cloud.failed_timeout", "cloud.failed_not_ready"].map(|why| format!("{} {count}", t(why)));
    let is_whole = |key: &&str| !["cloud.book_part", "cloud.book_again"].contains(key) && !key.contains("too_long");
    keys.filter(is_whole).map(t).chain(plurals).chain(of_a_book).collect()
}

/// A held, a given up, a failed, a stopped and a finished row with the sentence.
#[cfg(test)]
pub(in crate::ui) fn demo_stored(s: &mut AppState, said: &str) {
    scene_commercial(s);
    let said = || Some(said.to_owned());
    demo_cloud(s, Kind::Speak, Phase::Making, |away| away.held = said());
    demo_cloud(s, Kind::Speak, Phase::Making, |away| {
        (away.canceling, away.fault, away.held) = (true, said(), Some(t("cloud.held")));
    });
    for status in [Status::Failed, Status::Stopped, Status::Done] {
        let id = demo_cloud(s, Kind::Speak, Phase::Making, |away| away.returned = 1_240);
        s.queue.change(id, |i| (i.status, i.error) = (status, said()));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::EngineMsg;
    use crate::engine::protocol::Event;
    use crate::ui::queue::listen::tests::Made;
    use crate::ui::{CPU_HEAVY, queue, settings};
    use rune::runtime::{Env, Runtime};
    use std::path::Path;

    fn drawn(scene: impl FnOnce(&mut AppState)) -> Runtime<AppState> {
        crate::i18n::set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene(&mut s);
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1320.0, 1200.0), Env::new(true, 1.0), text);
        rt.frame(0.1);
        rt
    }

    fn click(rt: &mut Runtime<AppState>, key: &str) {
        rt.click(key);
        rt.frame(0.1);
    }

    fn keys(rt: &Runtime<AppState>, prefix: &str) -> Vec<String> {
        rt.elements().iter().filter_map(|e| e.key.as_deref()?.strip_prefix(prefix).map(str::to_owned)).collect()
    }

    #[test]
    fn the_tab_counts_what_is_not_finished() {
        let mut s = AppState::default();
        assert_eq!(shell::tab_name(Screen::Queue, &s), t("tab.queue"));
        scene_mixed(&mut s);
        assert_eq!(shell::tab_name(Screen::Queue, &s), tf("tab.queue_count", &[("n", &3)]));
    }

    #[test]
    fn a_second_press_on_try_again_does_not_stop_the_item() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_empty(s);
            s.shell.asked = Some(Vec::new());
            let id = demo(s, "The first text.", "Sage", "en", "auto");
            s.queue.started(id);
            s.queue.stopped(id);
        });
        // In English the two buttons do not meet.
        crate::i18n::set_for_thread(Lang::Ru);
        rt.settle_all();
        rt.frame(0.1);
        let mut press = |at, key: &str| {
            let button = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap().rect;
            let (x, y) = (button[0] + button[2] - 12.0, button[1] + button[3] / 2.0);
            rt.state.shell.now = at;
            rt.pointer_move(x, y);
            rt.pointer_down(x, y);
            rt.pointer_up(x, y);
            rt.frame(0.1);
            queue::pump(&mut rt.state);
            rt.settle_all();
            rt.frame(0.1);
            // Stop asks the engine only once the job is known.
            speak::on_engine(&mut rt.state, &EngineMsg::Response { id: 1, result: Ok(json!({ "job": "job-1" })) });
            rt.state.queue.items[0].status
        };
        let (retry, stop) = ("queue-retry-1", "queue-stop");
        let heard = [press(10.0, retry), press(10.62, stop), press(10.9, stop)];
        assert_eq!(heard, [Status::Running, Status::Running, Status::Stopped]);
    }

    #[test]
    fn try_again_on_one_row_leaves_stop_on_another_as_it_is() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_empty(s);
            s.shell.asked = Some(Vec::new());
            demo(s, "The first text.", "Sage", "en", "auto");
            let second = demo(s, "The second text.", "Sage", "en", "auto");
            s.queue.started(second);
            s.queue.stopped(second);
            queue::pump(s);
            speak::on_engine(s, &EngineMsg::Response { id: 1, result: Ok(json!({ "job": "job-1" })) });
        });
        rt.state.shell.now = 10.0;
        click(&mut rt, "queue-retry-2");
        rt.state.shell.now = 10.2;
        let status = |rt: &Runtime<AppState>, id| rt.state.queue.get(id).unwrap().status;
        assert_eq!([status(&rt, 1), status(&rt, 2)], [Status::Running, Status::Waiting]);
        click(&mut rt, "queue-stop");
        assert_eq!(status(&rt, 1), Status::Stopped);
    }

    #[test]
    fn a_cloud_item_does_not_turn_generate_into_add_to_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        for local in [false, true] {
            let mut s = AppState::default();
            speak::scene_typed(&mut s);
            s.queue.add(super::super::tests::away(Kind::Speak, "cloud"), 0.0);
            if local {
                demo_waiting(&mut s);
            }
            let texts = crate::ui::language_tests::texts(s);
            let shown = [t("speak.generate"), t("speak.add_to_queue")].map(|said| texts.contains(&said));
            assert_eq!(shown, [!local, local]);
        }
    }

    #[test]
    fn what_a_cloud_item_says_follows_the_language() {
        use crate::i18n::set_for_thread;
        set_for_thread(Lang::Uk);
        let mut s = AppState::default();
        scene_book(&mut s);
        let held = demo_cloud(&mut s, Kind::Book, Phase::Fetching, |away| away.held = Some(t("cloud.unwritable")));
        let own = demo_cloud(&mut s, Kind::Book, Phase::Making, |_| ());
        s.queue.failed(own, "A sentence of the engine.".into());
        let numbers = [("cloud.short", 1_234), ("cloud.debt", 1), ("cloud.short", 3)].map(|(key, n)| {
            let id = demo_cloud(&mut s, Kind::Book, Phase::Making, |_| ());
            s.queue.failed(id, tn(key, n, &[("n", &grouped(n))]));
            id
        });
        set_for_thread(Lang::En);
        shell::language_changed(&mut s);
        let says = |id| meta(&s, s.queue.get(id).unwrap());
        assert!(says(2).contains("This took too long in the cloud. 7 of 24 chapters arrived."), "{}", says(2));
        assert!(says(held).ends_with("The result cannot be saved. Check the free disk space."), "{}", says(held));
        assert!(says(own).ends_with("A sentence of the engine."), "{}", says(own));
        let said = [
            "Not enough credits: you have 1,234.",
            "1 credit is owed after a refund.",
            "Not enough credits: you have 3.",
        ];
        for (id, said) in numbers.into_iter().zip(said) {
            assert!(says(id).ends_with(said), "{}", says(id));
        }
    }

    #[test]
    fn the_queue_tab_is_remembered_like_the_others() {
        assert_eq!(Screen::from_key("queue"), Some(Screen::Queue));
        assert_eq!(Screen::Queue.key(), Some("queue"));
    }

    #[test]
    fn a_job_cut_off_by_closing_the_app_says_so_and_can_be_tried_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_interrupted);
        let cut: Vec<(Kind, String)> = rt
            .state
            .queue
            .items
            .iter()
            .filter(|i| i.status == Status::Paused)
            .map(|i| (i.kind, i.id.to_string()))
            .collect();
        assert_eq!(cut.len(), 5, "{cut:?}");
        for (kind, id) in &cut {
            let key = format!("queue-job-{id}");
            let said = rt.elements().into_iter().find(|e| e.key.as_ref() == Some(&key)).and_then(|e| e.text).unwrap();
            assert!(said.starts_with(&format!("{} · ", t("queue.interrupted"))), "{kind:?}: {said}");
        }
        let ids: Vec<String> = cut.into_iter().map(|(_, id)| id).collect();
        assert_eq!((keys(&rt, "queue-retry-"), keys(&rt, "queue-job-resume-")), (ids.clone(), vec![]));
        assert!(!keys(&rt, "queue-clear").is_empty() && !rt.state.queue.items.iter().any(Item::can_go));
        click(&mut rt, &format!("queue-retry-{}", ids[0]));
        let first = rt.state.queue.running().or(rt.state.queue.first_waiting());
        assert_eq!(first.map(|id| id.to_string()), Some(ids[0].clone()), "before all others that wait");
    }

    #[test]
    fn an_edit_job_has_the_buttons_of_its_status() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_edits);
        let id = |rt: &Runtime<AppState>, status| {
            let of = |i: &&Item| i.kind == Kind::Dub && i.status == status;
            rt.state.queue.items.iter().find(of).unwrap().id.to_string()
        };
        let [running, waiting, failed] = [Status::Running, Status::Waiting, Status::Failed].map(|s| id(&rt, s));
        assert_eq!(keys(&rt, "queue-stop"), [""]);
        assert_eq!(keys(&rt, "queue-retry-"), std::slice::from_ref(&failed));
        let opens = keys(&rt, "queue-edit-open-");
        assert!([&running, &waiting, &failed].iter().all(|id| opens.contains(id)), "{opens:?}");
        assert!(!keys(&rt, "queue-remove-").contains(&running));
        click(&mut rt, "queue-stop");
        assert_eq!(rt.state.queue.get(running.parse().unwrap()).unwrap().status, Status::Stopped);
        assert!(!rt.state.redub.busy());
        click(&mut rt, &format!("queue-retry-{failed}"));
        let again = rt.state.queue.items.iter().rfind(|i| i.kind == Kind::Dub).unwrap();
        assert_eq!((again.id.to_string(), again.error.as_ref()), (failed, None));
    }

    #[test]
    fn each_item_has_the_buttons_of_its_status_and_finished_is_newest_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_mixed);
        assert_eq!(keys(&rt, "queue-item-"), ["4", "5", "6", "3", "2", "1"]);
        assert_eq!(keys(&rt, "queue-play-"), ["4", "1"]);
        assert_eq!(keys(&rt, "queue-stop"), [""]);
        assert_eq!(keys(&rt, "queue-retry-"), ["3", "2"]);
        assert_eq!(keys(&rt, "queue-remove-"), ["5", "6", "3", "2", "1"]);
    }

    #[test]
    fn jobs_of_the_api_are_in_their_place_and_can_only_be_taken_out() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_api);
        assert_eq!(shell::tab_name(Screen::Queue, &rt.state), tf("tab.queue_count", &[("n", &5)]));
        let rows: Vec<String> = rt
            .elements()
            .iter()
            .filter_map(|e| e.key.clone())
            .filter(|key| key.starts_with("queue-item-") || key.starts_with("queue-api-queue"))
            .map(|key| key.replace("queue-item-", "").replace("queue-api-queue-", "api-"))
            .collect();
        assert_eq!(rows, ["api-1", "5", "api-2", "6", "7", "2", "1"]);
        assert_eq!(keys(&rt, "queue-api-end-"), ["queue-1", "queue-2"]);
        click(&mut rt, "queue-api-end-queue-2");
        assert_eq!(keys(&rt, "queue-api-end-"), ["queue-1"]);
        assert_eq!(shell::tab_name(Screen::Queue, &rt.state), tf("tab.queue_count", &[("n", &4)]));
    }

    #[test]
    fn a_row_that_waits_for_the_license_says_so_and_can_be_removed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_license);
        let waits = |rt: &Runtime<AppState>| {
            let state = &rt.state;
            state
                .queue
                .items
                .iter()
                .filter(|i| super::super::waits_for_license(state, i))
                .map(|i| i.id)
                .collect::<Vec<_>>()
        };
        let why = t("queue.waits_license");
        let said = |rt: &Runtime<AppState>| {
            rt.elements().iter().filter(|e| e.text.as_deref().is_some_and(|said| said.contains(&why))).count()
        };
        let own = waits(&rt);
        assert!(own.len() >= 3);
        assert_eq!(said(&rt), own.len() + 1);
        assert!(keys(&rt, "queue-next-").iter().all(|id| own.iter().all(|own| own.to_string() != *id)));
        let text = rt.state.queue.items.iter().find(|i| i.kind == Kind::Speak && own.contains(&i.id)).unwrap().id;
        click(&mut rt, &format!("queue-remove-{text}"));
        assert_eq!((waits(&rt).len(), said(&rt)), (own.len() - 1, own.len()));
    }

    #[test]
    fn a_tab_with_only_a_job_of_the_api_is_not_empty() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_api(s);
            s.queue.items.clear();
        });
        assert!(keys(&rt, "queue-empty").is_empty() && !keys(&rt, "queue-api-end-").is_empty());
        assert!(keys(&rt, "queue-waits").is_empty());
    }

    #[test]
    fn the_row_of_what_is_being_read_says_how_many_computers_read_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let computers = crate::i18n::tn("receivers.computers", 3, &[]);
        let rows = |rt: Runtime<AppState>| {
            let said =
                |e: &rune::runtime::ElementInfo| e.text.as_deref().is_some_and(|said| said.ends_with(&computers));
            rt.elements().iter().filter(|e| said(e)).count()
        };
        assert_eq!((rows(drawn(scene_mixed)), rows(drawn(receivers::scene_queue))), (0, 1));
        assert_eq!((rows(drawn(scene_books)), rows(drawn(receivers::scene_queue_books))), (0, 1));
        assert_eq!((rows(drawn(scene_edits)), rows(drawn(receivers::scene_queue_edits))), (0, 1));
    }

    #[test]
    fn a_waiting_item_says_that_the_models_are_not_back() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let said = |tts: &str, rvc: &str, scene: fn(&mut AppState)| {
            let rt = drawn(|s| {
                scene(s);
                let engine = EngineStatus::Ready { device: None, tts: Some(tts.into()), rvc: Some(rvc.into()) };
                s.shell.set_engine(engine);
            });
            (keys(&rt, "queue-waits"), why_it_waits(&rt.state))
        };
        let waits = |s: &mut AppState| {
            demo_waiting(s);
            s.screen = Screen::Queue;
        };
        let line = |key: &str| Some(tf("queue.waits_for", &[("why", &t(key))]));
        assert_eq!(said("paused", "paused", waits), (vec![String::new()], line("engine.training")));
        assert_eq!(said("loading", "loading", waits), (vec![String::new()], line("engine.loading")));
        assert_eq!(said("ready", "paused", waits), (vec![String::new()], line("engine.training")));
        assert_eq!(said("ready", "missing", waits), (vec![], None));
        assert!(said("paused", "paused", scene_empty).0.is_empty());
    }

    #[test]
    fn the_list_stays_at_its_top_and_a_scrolled_one_where_it_was_scrolled() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_trainings(s);
            for _ in 0..30 {
                let id = s.queue.add(queue::tests::new("a"), 1.0);
                s.queue.stopped(id);
            }
        });
        let top = |rt: &Runtime<AppState>, key: &str| {
            rt.elements().iter().find(|e| !e.exiting && e.key.as_deref() == Some(key)).map(|e| e.rect[1])
        };
        let settled = |rt: &mut Runtime<AppState>| {
            rt.invalidate();
            (0..60).for_each(|_| _ = rt.frame(0.1));
        };
        let all = |s: &AppState, status| -> Vec<u64> {
            s.queue.items.iter().filter(|i| i.status == status).map(|i| i.id).collect()
        };
        settled(&mut rt);
        let list = top(&rt, "queue-list").unwrap();
        let paused = format!("queue-item-{}", all(&rt.state, Status::Paused)[0]);
        for id in [all(&rt.state, Status::Waiting), all(&rt.state, Status::Running)].concat() {
            rt.state.queue.stopped(id);
        }
        settled(&mut rt);
        let at = top(&rt, &paused).map(|y| y - list);
        assert!(at.is_some_and(|y| (0.0..60.0).contains(&y)), "{at:?}");

        rt.wheel(600.0, list + 300.0, -900.0);
        settled(&mut rt);
        assert_eq!(top(&rt, &paused).filter(|y| *y > list), None, "scrolled");
        let stopped = all(&rt.state, Status::Stopped);
        let rows = || stopped.iter().map(|id| format!("queue-item-{id}"));
        let row = rows().find(|row| top(&rt, row).is_some_and(|y| y > list + 200.0)).unwrap();
        let before = top(&rt, &row);
        let next = rt.state.queue.add(queue::tests::new("b"), 1.0);
        rt.state.queue.started(next);
        settled(&mut rt);
        assert_eq!(top(&rt, &row), before);
    }

    #[test]
    fn a_done_dub_can_be_played_and_says_its_length_and_a_training_has_neither() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_cloud_dub);
        let dub = rt.state.queue.items.last().unwrap();
        assert_eq!(keys(&rt, "queue-play-"), [dub.id.to_string()]);
        assert!(meta(&rt.state, dub).contains(&fmt_time(dub.duration_s)));
        assert!(keys(&drawn(scene_training), "queue-play-").is_empty());
    }

    #[test]
    fn a_dub_is_exported_as_its_video_and_as_its_sound() {
        let made = [Made::new("dub.mp4"), Made::new("dub.wav")];
        for (path, has_video) in [(&made[0].0, true), (&made[1].0, false)] {
            let mut s = AppState::default();
            scene_cloud_dub(&mut s);
            let id = s.queue.items.last().unwrap().id;
            s.queue.change(id, |i| (i.path, i.play) = (Some(path.clone()), Some(made[1].0.clone())));
            export_menu(&mut s, id, "queue-export");
            let menu = s.formats.menu.as_ref().unwrap();
            assert_eq!(
                (menu.video.as_ref(), &menu.src, &menu.audio),
                (has_video.then_some(path), &made[1].0, &made[1].0)
            );
        }
    }

    #[test]
    fn the_buttons_change_the_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_mixed);
        click(&mut rt, "queue-pause");
        assert!(rt.state.queue.paused);
        click(&mut rt, "queue-pause");
        assert!(!rt.state.queue.paused);
        click(&mut rt, "queue-retry-2");
        assert_eq!(rt.state.queue.get(2).unwrap().status, Status::Waiting);
        click(&mut rt, "queue-remove-5");
        assert!(rt.state.queue.get(5).is_none());
    }

    #[test]
    fn stop_ends_the_running_item_and_the_next_one_can_start() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_empty(s);
            s.shell.asked = Some(Vec::new());
            demo_waiting(s);
            assert!(queue::pump(s));
            speak::on_engine(s, &EngineMsg::Response { id: 1, result: Ok(json!({ "job": "job-1" })) });
        });
        assert_eq!(rt.state.queue.running(), Some(1));
        click(&mut rt, "queue-stop");
        assert_eq!(rt.state.queue.get(1).unwrap().status, Status::Stopped);
        queue::pump(&mut rt.state);
        assert_eq!(rt.state.queue.running(), Some(2));
        let asked: Vec<_> = rt.state.shell.asked.iter().flatten().map(|(method, _)| method.as_str()).collect();
        assert_eq!(asked, ["tts.generate", "tts.cancel", "tts.generate"]);
    }

    #[test]
    fn clearing_asks_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_mixed);
        click(&mut rt, "queue-clear");
        click(&mut rt, "queue-clear-no");
        assert_eq!((rt.state.queue.items.len(), keys(&rt, "queue-clear-yes").len()), (6, 0));
        click(&mut rt, "queue-clear");
        click(&mut rt, "queue-clear-yes");
        assert_eq!(keys(&rt, "queue-item-"), ["4", "5", "6"]);
    }

    #[test]
    fn every_row_names_its_model_after_the_voice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_mixed);
        let line = |parts: &[&str]| parts.join(" · ");
        let made = tf("queue.made_in", &[("time", &fmt_time(48.0))]);
        assert!(says(&rt, &line(&["Sage", "OmniVoice", &fmt_time(151.0), &made])), "made as Auto");
        assert!(says(&rt, &line(&["Sage", "Chatterbox", &lang::name("en")])), "being made");
        for (lang, model) in [("en", t("speak.model_auto")), ("uk", "HolosTTS".into())] {
            let rt = drawn(|s| {
                scene_mixed(s);
                (s.queue.items[0].made_by, s.queue.items[0].lang) = (None, lang.into());
            });
            assert!(says(&rt, &line(&["Sage", &model, &fmt_time(151.0), &made])), "the engine did not say: {lang}");
        }
    }

    #[test]
    fn a_row_says_no_time_that_rounds_to_nothing() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (secs, says_it) in [(0.4, false), (0.6, true)] {
            let rt = drawn(|s| {
                scene_mixed(s);
                s.queue.items[0].elapsed_s = Some(secs);
            });
            let line = ["Sage", "OmniVoice", &fmt_time(151.0)].join(" · ");
            let made = format!("{line} · {}", tf("queue.made_in", &[("time", &fmt_time(secs))]));
            assert_eq!((says(&rt, &made), says(&rt, &line)), (says_it, !says_it), "{secs}");
        }
    }

    #[test]
    fn the_model_of_a_waiting_failed_or_stopped_item_is_changed_in_its_menu() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_mixed);
        assert_eq!(keys(&rt, "queue-model-"), ["5", "5-name", "6", "6-name", "3", "3-name", "2", "2-name"]);
        for id in [5, 3, 2] {
            let was = rt.state.queue.get(id).unwrap().clone();
            click(&mut rt, &format!("queue-model-{id}"));
            click(&mut rt, "queue-pick-dots");
            let item = rt.state.queue.get(id).unwrap();
            assert_eq!((&item.params["model"], item.status), (&json!("dots"), was.status), "{id}");
            assert_eq!(label(&rt, &format!("queue-model-{id}")), tf("speak.model_chip", &[("model", &"dots.tts")]));
            assert_eq!(keys(&rt, "queue-pick-").len(), 0, "the menu closed");
        }
        assert_eq!(rt.state.queue.items.iter().map(|i| i.id).collect::<Vec<_>>(), [1, 2, 3, 4, 5, 6]);
    }

    #[test]
    fn the_menu_offers_what_speak_offers_and_dims_what_cannot_read_the_item() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (commercial, cannot) in
            [(false, vec!["voxcpm", "chatterbox", "qwen"]), (true, vec!["omnivoice", "holos", "voxcpm"])]
        {
            let setup = move |s: &mut AppState| {
                scene_mixed(s);
                s.queue.items[5].params = json!({ "model": "zonos", "exact_stress": false });
                license::demo(s, true, commercial);
            };
            let mut rt = drawn(setup);
            click(&mut rt, "queue-model-6");
            let mut speak = drawn(|s| {
                setup(s);
                s.screen = Screen::Speak;
                speak::set_language(s, "uk");
                s.speak.model_menu = true;
            });
            speak.frame(0.1);
            let offered = keys(&speak, "speak-model-");
            let ours = keys(&rt, "queue-pick-");
            assert!(ours.len() == 8 && ours.iter().all(|id| offered.contains(id)), "{ours:?} {offered:?}");
            let order: Vec<_> = offered.into_iter().filter(|id| ours.contains(id)).collect();
            assert_eq!(ours, order);
            let was = rt.state.queue.get(6).unwrap().clone();
            for id in cannot {
                assert!(ours.iter().any(|offered| offered == id), "{id}");
                click(&mut rt, &format!("queue-pick-{id}"));
                assert_eq!(rt.state.queue.get(6), Some(&was), "{id}");
                assert!(!keys(&rt, "queue-pick-").is_empty(), "the menu stays");
            }
            let why = tf("queue.model_language", &[("model", &"VoxCPM2"), ("lang", &lang::name("uk"))]);
            assert!(says(&rt, &why));
            assert_eq!(says(&rt, &t("license.why_stress")), commercial);
            if !commercial {
                click(&mut rt, "queue-pick-holos");
                let params = &rt.state.queue.get(6).unwrap().params;
                assert_eq!((&params["model"], &params["exact_stress"]), (&json!("omnivoice"), &json!(true)));
                assert_eq!(label(&rt, "queue-model-6"), tf("speak.model_chip", &[("model", &"HolosTTS")]));
            }
        }
    }

    fn off_and_label(rt: &Runtime<AppState>, key: &str) -> (bool, String) {
        let e = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).unwrap();
        (!e.focusable, e.label.unwrap())
    }

    #[test]
    fn a_finished_item_is_made_again_with_the_model_picked_in_its_menu() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_mixed);
        assert_eq!(keys(&rt, "queue-again-"), ["1"]);
        assert_eq!(off_and_label(&rt, "queue-again-1"), (false, t("queue.make_again")));
        let was = rt.state.queue.items.clone();
        for (at, model) in ["omnivoice", "zonos"].into_iter().enumerate() {
            click(&mut rt, "queue-again-1");
            click(&mut rt, &format!("queue-pick-{model}"));
            let items = &rt.state.queue.items;
            assert_eq!((items.len(), &items[..6]), (7 + at, &was[..]));
            let new = items.last().unwrap();
            assert_eq!((new.status, &new.params["model"], &new.text), (Status::Waiting, &json!(model), &was[0].text));
            assert_eq!((&new.made_by, &new.path, new.starts), (&None, &None, 0));
            assert_eq!(keys(&rt, "queue-pick-").len(), 0);
        }
    }

    #[test]
    fn an_item_that_cannot_be_made_again_says_why() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let gone: fn(&mut AppState) = |s| s.shell.voices.remove(0).name.clear();
        let personal: fn(&mut AppState) = |s| {
            license::demo(s, true, true);
            s.shell.voices[0].not_commercial = true;
        };
        for (cause, why) in [(gone, t("queue.voice_gone")), (personal, t("license.why_voice"))] {
            let mut rt = drawn(|s| {
                scene_mixed(s);
                cause(s);
            });
            assert_eq!(off_and_label(&rt, "queue-again-1"), (true, why));
            let _ = rt.try_click("queue-again-1");
            rt.frame(0.1);
            assert_eq!(keys(&rt, "queue-pick-").len(), 0);
        }
    }

    #[test]
    fn a_finished_item_is_exported_as_on_its_results_card() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let made = Made::new("view-export.wav");
        let mut rt = mixed(&made.0);
        rt.state.queue.items[0].path = Some(made.0.clone());
        assert_eq!((keys(&rt, "queue-export-"), keys(&rt, "queue-reveal-")), (vec!["1".into()], vec!["1".into()]));
        assert_eq!(label(&rt, "queue-reveal-1"), t("speak.show_in_folder"));
        click(&mut rt, "queue-export-1");
        let menu = rt.state.formats.menu.as_ref().unwrap();
        assert_eq!((menu.anchor.as_str(), &menu.src, &menu.audio), ("queue-export-1", &made.0, &made.0));
        assert_eq!((menu.duration_s, keys(&rt, "export-menu").len()), (151.0, 2));
        let personal = drawn(scene_both_modes);
        assert!(off_and_label(&personal, "queue-export-100").0, "grayed as in Results");
        assert!(!off_and_label(&personal, "queue-export-1").0);
    }

    #[test]
    fn export_and_show_in_folder_remove_an_item_whose_file_is_gone() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for key in ["queue-export-1", "queue-reveal-1"] {
            let mut rt = mixed(Path::new("/nowhere/a.wav"));
            rt.state.queue.items[0].path = Some("/nowhere/a.mp3".into());
            click(&mut rt, key);
            assert!(rt.state.queue.get(1).is_none() && rt.state.formats.menu.is_none(), "{key}");
            assert!(says(&rt, &t("history.file_deleted")));
        }
    }

    #[test]
    fn a_click_on_the_text_shows_it_whole_and_the_next_click_hides_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_mixed(s);
            s.queue.items[4].text = "A long text.\n\n".repeat(400);
        });
        let whole = |rt: &Runtime<AppState>, id| says(rt, &rt.state.queue.get(id).unwrap().text);
        assert_eq!((whole(&rt, 4), whole(&rt, 5)), (false, false));
        click(&mut rt, "queue-text-4");
        assert_eq!((whole(&rt, 4), whole(&rt, 5)), (true, false));
        click(&mut rt, "queue-text-5");
        assert_eq!((whole(&rt, 4), whole(&rt, 5)), (false, true), "one row at a time");
        let row = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("queue-item-5")).unwrap();
        assert!((200.0..300.0).contains(&row.rect[3]), "{:?}", row.rect);
        click(&mut rt, "queue-model-5");
        click(&mut rt, "queue-pick-dots");
        assert!(whole(&rt, 5), "a button does not close it");
        click(&mut rt, "queue-text-5");
        assert!(!whole(&rt, 5));
    }

    #[test]
    fn a_waiting_item_that_is_not_the_first_can_be_made_next() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_mixed);
        assert_eq!(keys(&rt, "queue-next-"), ["6"]);
        assert_eq!(label(&rt, "queue-next-6"), t("queue.make_next"));
        click(&mut rt, "queue-next-6");
        assert_eq!(keys(&rt, "queue-item-"), ["4", "6", "5", "3", "2", "1"]);
        assert_eq!(keys(&rt, "queue-next-"), ["5"]);
    }

    #[test]
    fn every_row_has_the_button_for_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_mixed);
        assert_eq!(keys(&rt, "queue-speak-"), ["4", "5", "6", "3", "2", "1"]);
        assert_eq!(label(&rt, "queue-speak-1"), t("queue.open_in_speak"));
    }

    #[test]
    fn the_button_of_a_row_opens_its_text_and_settings_in_speak() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_mixed(s);
            s.speak.model = "zonos".into();
            s.queue.items[1].params = json!({ "model": "voxcpm", "speed": 1.2, "quality": "fast" });
        });
        let was = rt.state.queue.items.clone();
        click(&mut rt, "queue-speak-2");
        let s = &rt.state;
        assert_eq!((s.screen, s.speak.text.edit.text.as_str()), (Screen::Speak, "A text that could not be made."));
        assert_eq!((s.speak.model.as_str(), speak::language(s).as_str()), ("voxcpm", "pl"));
        assert_eq!((s.speak.speed, s.speak.quality), (1.2, crate::engine::protocol::Quality::Fast));
        assert_eq!(s.queue.items, was);
        assert!(keys(&rt, "queue-item-").is_empty() && !keys(&rt, "speak-model-chip").is_empty(), "Speak shows");
    }

    #[test]
    fn a_text_opened_in_speak_takes_the_question_about_clearing_away() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_clear_confirm);
        assert_eq!(keys(&rt, "queue-clear-yes").len(), 1);
        click(&mut rt, "queue-speak-5");
        shell::set_screen(&mut rt.state, Screen::Queue);
        rt.invalidate();
        rt.frame(0.1);
        assert_eq!((keys(&rt, "queue-item-").len(), keys(&rt, "queue-clear-yes").len()), (6, 0));
    }

    #[test]
    fn a_waiting_item_says_why_it_went_back_until_its_model_changes() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_put_back);
        let line = ["Sage", &lang::name("en"), NO_MEMORY].join(" · ");
        assert!(says(&rt, &line));
        click(&mut rt, "queue-model-5");
        click(&mut rt, "queue-pick-dots");
        assert!(rt.state.queue.get(5).unwrap().error.is_none() && !says(&rt, &line));
    }

    /// The first of two texts for one model did not fit in memory while it was made.
    fn out_of_memory(paused_by_user: bool) -> Runtime<AppState> {
        drawn(|s| {
            scene_empty(s);
            s.shell.asked = Some(Vec::new());
            demo_waiting(s);
            s.queue.items[1].params["model"] = json!("zonos");
            assert!(queue::pump(s));
            speak::on_engine(s, &EngineMsg::Response { id: 1, result: Ok(json!({ "job": "job-1" })) });
            s.queue.set_paused(paused_by_user);
            let data = json!({ "code": "no_memory", "message": NO_MEMORY });
            speak::on_engine(
                s,
                &EngineMsg::Event(Event { event: "tts.error".into(), job: Some("job-1".into()), data }),
            );
        })
    }

    #[test]
    fn a_text_that_did_not_fit_in_memory_says_so_in_its_row_whoever_paused_the_queue() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for by_user in [false, true] {
            let mut rt = out_of_memory(by_user);
            assert_eq!(rt.state.queue.paused_why().is_none(), by_user);
            let line = |why: &str| ["Sage", &lang::name("en"), why].join(" · ");
            assert!(says(&rt, &line(NO_MEMORY)), "{by_user}");
            crate::i18n::set_for_thread(Lang::Uk);
            shell::language_changed(&mut rt.state);
            rt.invalidate();
            rt.frame(0.1);
            let said = says(&rt, &line(&t("errors.no_memory")));
            crate::i18n::set_for_thread(Lang::En);
            assert!(said, "{by_user}: in the language the app has now");
        }
    }

    #[test]
    fn changing_the_model_of_the_text_the_queue_paused_at_lets_the_queue_go_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for by_user in [false, true] {
            let mut rt = out_of_memory(by_user);
            let mut pick_dots = |id: u64| {
                click(&mut rt, &format!("queue-model-{id}"));
                click(&mut rt, "queue-pick-dots");
                (rt.state.queue.paused, rt.state.queue.get(1).unwrap().error.is_some())
            };
            assert_eq!(pick_dots(2), (true, true), "another text's model");
            assert_eq!(pick_dots(1), (by_user, false));
            assert_eq!(queue::pump(&mut rt.state), !by_user);
            if !by_user {
                assert_eq!(rt.state.queue.running(), Some(1));
                let asked = rt.state.shell.asked.as_ref().unwrap();
                assert_eq!((asked.len(), &asked[1].1["model"]), (2, &json!("dots")));
            }
        }
    }

    #[test]
    fn the_smallest_window_shows_the_header_and_a_row_of_each_kind() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_whole);
        rt.set_viewport((1040.0, 620.0), 1.0);
        rt.frame(0.1);
        let all = rt.elements();
        let rect = |key: &str| all.iter().find(|e| e.key.as_deref() == Some(key)).expect(key).rect;
        let list = rect("queue-list");
        for key in ["queue-next-6", "queue-model-6", "queue-retry-2", "queue-export-1", "queue-item-1"] {
            assert!(rect(key)[1] + rect(key)[3] <= list[1] + list[3], "{key}");
        }
        assert_eq!((keys(&rt, "queue-try-failed").len(), keys(&rt, "queue-whole").len()), (1, 1));
        assert!(left_in(&rt).unwrap().starts_with("2 waiting · about "));
    }

    #[test]
    fn the_headers_time_follows_the_model_picked_for_a_waiting_text() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // 260 words are 100 s of speech.
        let mut rt = drawn(|s| {
            scene_empty(s);
            let id = demo(s, &"word ".repeat(260), "Sage", "en", "zonos");
            s.queue.change(id, |i| i.preset = "speak zonos Best me+rvc en 1".into());
            book::note_speed(s, "speak zonos Best me+rvc en 1".into(), 1.2);
            book::note_speed(s, "speak dots Best me+rvc en 1".into(), 6.0);
        });
        assert_eq!(left_in(&rt).as_deref(), Some("1 waiting · about 2\u{a0}min left"));
        for (model, said) in [
            ("dots", "1 waiting · about 10\u{a0}min left"),
            ("chatterbox", "1 waiting"),
            ("zonos", "1 waiting · about 2\u{a0}min left"),
        ] {
            click(&mut rt, "queue-model-1");
            click(&mut rt, &format!("queue-pick-{model}"));
            assert_eq!(left_in(&rt).as_deref(), Some(said), "{model}");
        }
    }

    #[test]
    fn the_menu_closes_when_the_item_starts() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_paused);
        click(&mut rt, "queue-model-1");
        assert!(!keys(&rt, "queue-pick-").is_empty());
        rt.state.queue.started(1);
        rt.state.queue.failed(1, "no".into());
        assert!(rt.state.queue.menu.is_none());
    }

    #[test]
    fn without_a_choice_of_models_only_a_removed_model_has_a_button() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_mixed(s);
            s.shell.speech_models.truncate(1);
        });
        let mut there = keys(&rt, "queue-model-");
        there.retain(|key| !key.ends_with("-name"));
        assert_eq!(there, ["5", "6", "2"], "HolosTTS is a choice in Ukrainian");
        assert!(says(&rt, &["Sage", &t("speak.model_auto"), &t("queue.stopped")].join(" · ")));
        let chip = |model: String| tf("speak.model_chip", &[("model", &model)]);
        assert_eq!(label(&rt, "queue-model-5"), chip("ZONOS3-Mini".into()));
        assert_eq!(label(&rt, "queue-model-2"), chip("VoxCPM2".into()));
        click(&mut rt, "queue-model-5");
        assert_eq!(keys(&rt, "queue-pick-"), ["auto", "omnivoice"]);
        click(&mut rt, "queue-pick-omnivoice");
        assert_eq!(rt.state.queue.get(5).unwrap().params["model"], "omnivoice");
        assert!(!keys(&rt, "queue-model-").contains(&"5".to_owned()), "an installed model is plain text");
        assert!(says(&rt, &["Sage", "OmniVoice", &lang::name("en")].join(" · ")));
    }

    #[test]
    fn a_model_is_not_called_removed_before_the_engine_names_its_models() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_mixed(s);
            s.shell.speech_models.clear();
        });
        assert!(!keys(&rt, "queue-model-").contains(&"5".to_owned()));
        assert!(says(&rt, &["Sage", "ZONOS3-Mini", &lang::name("en")].join(" · ")));
    }

    #[test]
    fn an_item_whose_voice_is_gone_says_so_and_keeps_its_model() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_mixed(s);
            s.queue.items.iter_mut().for_each(|i| i.voice_id = "gone".into());
        });
        let was = rt.state.queue.items.clone();
        for id in [5, 6, 3, 2] {
            let key = format!("queue-model-{id}");
            let help = rt.elements().into_iter().find(|e| e.key.as_deref() == Some(&key)).expect(&key).help;
            assert_eq!(help, Some(t("queue.voice_gone")), "{key}");
            click(&mut rt, &key);
            assert_eq!(keys(&rt, "queue-pick-").len(), 0, "{key}");
        }
        assert_eq!(rt.state.queue.items, was);
    }

    #[test]
    fn a_row_names_holostts_in_commercial_mode_too_until_another_model_is_picked() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let chip = |model| tf("speak.model_chip", &[("model", &model)]);
        for model in ["auto", "omnivoice"] {
            let params = json!({ "model": model, "exact_stress": true });
            let mut rt = drawn(|s| {
                scene_mixed(s);
                s.queue.items[5].params = params.clone();
                license::demo(s, true, true);
            });
            assert_eq!(label(&rt, "queue-model-6"), chip("HolosTTS".to_owned()), "{model}");
            click(&mut rt, "queue-model-6");
            click(&mut rt, "queue-pick-holos");
            assert_eq!(rt.state.queue.get(6).unwrap().params, params, "{model}: it cannot be picked");
            click(&mut rt, "queue-pick-auto");
            let picked = rt.state.queue.get(6).unwrap().params.clone();
            assert_eq!((&picked["model"], &picked["exact_stress"]), (&json!("auto"), &json!(false)), "{model}");
            assert_eq!(label(&rt, "queue-model-6"), chip(t("speak.model_auto")), "{model}");
        }
    }

    fn says(rt: &Runtime<AppState>, line: &str) -> bool {
        rt.elements().iter().any(|e| e.text.as_deref() == Some(line))
    }

    #[test]
    fn the_running_item_shows_its_part_and_the_bar() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_mixed);
        assert!(says(&rt, &tf("queue.part", &[("k", &12), ("total", &47)])));
        assert_eq!((keys(&rt, "queue-part").len(), keys(&rt, "bar").len()), (1, 1));
        let other_job = drawn(|s| {
            scene_mixed(s);
            speak::demo_part(s, 0, 12, 47);
        });
        assert_eq!(keys(&other_job, "queue-part").len(), 0);
    }

    #[test]
    fn a_waiting_queue_says_what_it_waits_for_unless_it_is_paused() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let waits = |scene: fn(&mut AppState)| {
            let rt = drawn(scene);
            says(&rt, &tf("queue.waits_for", &[("why", &t("modules.busy_training"))]))
        };
        let paused: fn(&mut AppState) = |s| {
            scene_waits(s);
            s.queue.set_paused(true);
        };
        assert_eq!([waits(scene_waits), waits(scene_mixed), waits(paused)], [true, false, false]);
        assert!(says(&drawn(paused), &t("queue.paused_note")));
    }

    #[test]
    fn a_pause_for_memory_says_why_in_the_queue_and_in_speak_until_it_is_resumed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_paused_memory);
        let line = tf("queue.paused_why", &[("why", &rt.state.queue.paused_why().unwrap())]);
        assert!(says(&rt, &line) && !says(&rt, &t("queue.paused_note")));
        assert!(says(&drawn(speak::scene_paused_memory), &line));
        click(&mut rt, "queue-pause");
        assert!(!rt.state.queue.paused && !says(&rt, &line));

        let by_the_user = drawn(speak::scene_idle_queue);
        assert_eq!(keys(&by_the_user, "speak-queue-paused").len(), 0);
    }

    #[test]
    fn all_failed_items_are_tried_again_by_one_button() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_failed);
        assert_eq!(keys(&rt, "queue-try-failed").len(), 1);
        click(&mut rt, "queue-try-failed");
        let items: Vec<_> = rt.state.queue.items.iter().map(|i| (i.id, i.status, i.starts)).collect();
        assert_eq!(items, [(2, Status::Stopped, 1), (1, Status::Waiting, 0), (3, Status::Waiting, 0)]);
        assert_eq!(keys(&rt, "queue-try-failed").len(), 0, "a stopped item alone does not show it");
    }

    fn left_in(rt: &Runtime<AppState>) -> Option<String> {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some("queue-left")).and_then(|e| e.text)
    }

    /// What the header says of the queue made by `scene`.
    fn summary(scene: impl FnOnce(&mut AppState)) -> Option<String> {
        left_in(&drawn(scene))
    }

    #[test]
    fn the_header_says_how_many_wait_and_how_long_they_take() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // 260 words are 100 s of speech: 50 s, 100 s at half the speed, and 25 s to make.
        let queue = |s: &mut AppState| {
            scene_empty(s);
            for (preset, speed) in [("speak zonos Best me en 1", 1.0), ("speak voxcpm Best me en 1", 0.5)] {
                let id = demo(s, &"word ".repeat(260), "Sage", "en", "auto");
                let item = s.queue.items.iter_mut().find(|i| i.id == id).unwrap();
                (item.preset, item.params) = (preset.into(), json!({ "speed": speed }));
            }
            book::note_speed(s, "speak zonos Best me en 1".into(), 0.5);
        };
        let left = |n: usize, time: &str| Some(format!("{n} waiting · about {time} left"));
        assert_eq!(summary(queue).as_deref(), Some("2 waiting"), "one model was never timed");
        let timed = |s: &mut AppState| {
            queue(s);
            book::note_speed(s, "speak voxcpm Best me en 1".into(), 0.25);
        };
        assert_eq!(summary(timed), left(2, "2\u{a0}min"));
        let making = |k: usize| {
            move |s: &mut AppState| {
                timed(s);
                s.queue.started(1);
                speak::demo_part(s, 1, k, 5);
            }
        };
        assert_eq!(summary(making(2)), left(1, "2\u{a0}min"));
        assert_eq!(summary(making(5)), left(1, "1\u{a0}min"), "a part arrived");
        assert_eq!(summary(scene_failed), None, "nothing waits");
    }

    #[test]
    fn the_header_counts_text_without_spaces_by_its_characters() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        // Each text is 600 s of speech, or 300 s at double the speed.
        for (text, speed, time) in [
            ("今日は".repeat(1000), 1.0, "10"),
            ("你好".repeat(1500), 2.0, "5"),
            ("word ".repeat(1560), 1.0, "10"),
            ("слово ".repeat(1560), 2.0, "5"),
        ] {
            let said = summary(|s| {
                scene_empty(s);
                let id = demo(s, &text, "Sage", "en", "auto");
                let item = s.queue.items.iter_mut().find(|i| i.id == id).unwrap();
                (item.preset, item.params) = ("speak zonos Best me en 1".into(), json!({ "speed": speed }));
                book::note_speed(s, "speak zonos Best me en 1".into(), 1.0);
            });
            assert_eq!(said, Some(format!("1 waiting · about {time}\u{a0}min left")), "{:.12}", text);
        }
    }

    #[test]
    fn the_header_gives_the_same_guess_as_speak_before_the_first_measurement() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert_eq!(summary(scene_left).as_deref(), Some("2 waiting · about 5\u{a0}min – 10\u{a0}min left"));
    }

    #[test]
    fn removing_the_item_that_did_not_fit_ends_the_pause() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_paused_memory);
        click(&mut rt, "queue-remove-1");
        assert_eq!((rt.state.queue.paused, keys(&rt, "queue-paused").len()), (false, 0));
        assert_eq!(rt.state.queue.first_waiting(), Some(2));
    }

    #[test]
    fn a_result_for_personal_use_only_says_so_in_commercial_mode() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_both_modes);
        assert_eq!(keys(&rt, "queue-item-"), ["100", "1"]);
        assert_eq!(keys(&rt, "queue-personal"), ["100"]);
        assert!(says(&rt, &t("license.personal_only")));
        let personal = drawn(|s| {
            scene_both_modes(s);
            license::demo(s, true, false);
        });
        assert_eq!(keys(&personal, "queue-personal").len(), 0);
    }

    /// The mixed scene with nothing in the player and `made` as the finished item's file.
    fn mixed(made: &Path) -> Runtime<AppState> {
        drawn(|s| {
            scene_mixed(s);
            playbar::stop(s);
            s.playbar.opened = Some(Vec::new());
            s.queue.items[0].play = Some(made.to_path_buf());
        })
    }

    fn label(rt: &Runtime<AppState>, key: &str) -> String {
        rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).and_then(|e| e.label).unwrap()
    }

    fn loaded(rt: &Runtime<AppState>) -> Option<(u64, bool, playbar::Status)> {
        rt.state.playbar.now.as_ref().and_then(|n| Some((n.item?, n.live, n.status)))
    }

    /// The rows with the accent border, once it has faded in.
    fn accented(rt: &mut Runtime<AppState>) -> Vec<String> {
        for _ in 0..20 {
            rt.frame(0.1);
        }
        let accent = Some(Palette::new().accent);
        let rows = rt.elements().into_iter().filter(|e| e.border_color == accent);
        rows.filter_map(|e| e.key?.strip_prefix("queue-item-").map(str::to_owned)).collect()
    }

    #[test]
    fn play_on_a_made_item_loads_it_and_then_pauses_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let made = Made::new("view-done.wav");
        let mut rt = mixed(&made.0);
        assert_eq!((label(&rt, "queue-play-1"), accented(&mut rt)), (t("speak.play"), vec![]));
        click(&mut rt, "queue-play-1");
        assert_eq!(loaded(&rt), Some((1, false, playbar::Status::Playing)));
        assert_eq!((label(&rt, "queue-play-1"), label(&rt, "queue-play-4")), (t("speak.pause"), t("speak.play")));
        assert_eq!(accented(&mut rt), ["1"]);
        click(&mut rt, "queue-play-1");
        assert_eq!(loaded(&rt), Some((1, false, playbar::Status::Paused)));
        assert_eq!((label(&rt, "queue-play-1"), accented(&mut rt)), (t("speak.play"), vec!["1".to_owned()]));
    }

    #[test]
    fn play_on_the_running_item_plays_it_live() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let made = Made::new("view-live.wav");
        let mut rt = mixed(&made.0);
        click(&mut rt, "queue-play-1");
        speak::making(&mut rt.state, 4, &["a0".into()]);
        click(&mut rt, "queue-play-4");
        assert_eq!(loaded(&rt), Some((4, true, playbar::Status::Playing)));
        assert_eq!((label(&rt, "queue-play-4"), accented(&mut rt)), (t("speak.pause"), vec!["4".to_owned()]));
    }

    #[test]
    fn every_autoplay_control_starts_and_stops_the_playlist() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let settings: fn(&mut AppState) = |s| {
            s.screen = Screen::Voices;
            s.settings.open = true;
            s.settings.fold = Some(settings::Section::General);
        };
        let places: [fn(&mut AppState); 3] = [settings, |s| s.screen = Screen::Speak, |s| s.screen = Screen::Queue];
        for (n, place) in places.into_iter().enumerate() {
            let mut rt = drawn(|s| {
                scene_mixed(s);
                playbar::stop(s);
                s.playbar.opened = Some(Vec::new());
                (s.playbar.listening, s.settings.autoplay, s.queue.cursor) = (false, false, Some(3));
                speak::making(s, 4, &["a0".into()]);
                place(s);
            });
            click(&mut rt, "autoplay");
            assert!(rt.state.settings.autoplay && listen::follows(&rt.state), "{n}");
            assert_eq!(loaded(&rt), Some((4, true, playbar::Status::Playing)), "{n}");
            (listen::ASKED[0].ask)(&mut rt.state);
            click(&mut rt, "autoplay");
            assert!(!rt.state.settings.autoplay && rt.state.queue.play_req.is_none(), "{n}");
        }
    }

    #[test]
    fn the_autoplay_button_keeps_its_width_in_every_language() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| s.screen = Screen::Queue);
        for lang in Lang::ALL {
            crate::i18n::set_for_thread(lang);
            let [on, off] = [true, false].map(|on| {
                rt.state.settings.autoplay = on;
                (0..20).for_each(|_| _ = rt.frame(0.1));
                rt.elements().into_iter().find(|e| e.key.as_deref() == Some("autoplay")).unwrap().rect[2]
            });
            assert_eq!(on, off, "{}", lang.code());
        }
    }
    #[test]
    fn what_a_failed_try_left_in_the_player_is_not_the_item() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_mixed(s);
            s.playbar.now.as_mut().unwrap().item = Some(4);
        });
        assert_eq!((label(&rt, "queue-play-4"), accented(&mut rt)), (t("speak.play"), vec![]));
    }

    #[test]
    fn play_on_an_item_without_its_file_removes_it_and_says_so() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = mixed(Path::new("/nowhere/a.wav"));
        rt.state.queue.items[0].path = Some("/nowhere/a.mp3".into());
        click(&mut rt, "queue-play-1");
        assert!(rt.state.queue.get(1).is_none());
        assert_eq!(loaded(&rt), Some((4, true, playbar::Status::Playing)), "the playlist goes on");
        assert!(says(&rt, &t("history.file_deleted")));
    }

    #[test]
    fn the_running_item_has_a_play_button_once_it_has_sound() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (parts, buttons) in [(vec![], vec!["1"]), (vec!["a0".into()], vec!["4", "1"])] {
            for autoplay in [true, false] {
                let rt = drawn(|s| {
                    scene_mixed(s);
                    speak::making(s, 4, &parts);
                    s.settings.autoplay = autoplay;
                });
                assert_eq!(keys(&rt, "queue-play-"), buttons);
            }
        }
    }

    #[test]
    fn a_book_has_the_buttons_of_its_status() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(scene_books);
        assert_eq!(keys(&rt, "queue-item-"), ["5", "4", "6", "7", "8", "3", "2", "1"]);
        assert_eq!(keys(&rt, "queue-book-pause-"), ["5"]);
        assert_eq!(keys(&rt, "queue-book-resume-"), ["4"]);
        assert_eq!(keys(&rt, "queue-book-cancel-"), ["5", "4"]);
        assert_eq!(keys(&rt, "queue-book-open-"), ["5", "4", "8", "3", "2", "1"]);
        assert_eq!(keys(&rt, "queue-retry-"), ["3", "2"]);
        assert_eq!(keys(&rt, "queue-remove-"), ["6", "7", "8", "3", "2", "1"]);
        assert_eq!(keys(&rt, "queue-speak-"), ["6", "7"]);
        assert_eq!(keys(&rt, "queue-play-"), Vec::<String>::new());
        assert_eq!(keys(&rt, "queue-model-"), ["7", "7-name"], "a book's model is not changed here");
        let all = rt.elements();
        let said = |id: u64| {
            let key = format!("queue-book-{id}");
            all.iter().find(|e| e.key.as_deref() == Some(&key)).and_then(|e| e.text.clone()).unwrap()
        };
        let read = book::turn::state(&rt.state, rt.state.queue.get(5).unwrap());
        assert!(read.0.starts_with("Chapter 4 of 9 · "), "{}", read.0);
        assert!(said(5).starts_with(&format!("{} · {}", read.0, read.1.unwrap())), "{}", said(5));
        assert!(said(4).starts_with(&t("book.status_paused")), "{}", said(4));
        assert!(said(3).starts_with(&t("book.status_canceled")), "{}", said(3));
        assert_eq!(said(2), "There is not enough free space on the disk to go on with this book.");
    }

    #[test]
    fn a_books_buttons_pause_cancel_resume_and_open_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let asked = |rt: &Runtime<AppState>| rt.state.shell.asked.clone().unwrap().pop();
        let scene = |s: &mut AppState| {
            scene_books(s);
            s.shell.asked = Some(Vec::new());
        };
        for (key, method, id) in [
            ("queue-book-pause-5", "book.pause", "under-the-old-lime-tree-20261113-101500"),
            ("queue-book-cancel-5", "book.cancel", "under-the-old-lime-tree-20261113-101500"),
            ("queue-book-cancel-4", "book.cancel", "eighty-days"),
        ] {
            let mut rt = drawn(scene);
            click(&mut rt, key);
            assert_eq!(asked(&rt), Some((method.to_owned(), json!({ "id": id }))));
        }
        let mut rt = drawn(scene);
        click(&mut rt, "queue-book-resume-4");
        assert_eq!(rt.state.queue.first_waiting(), Some(4));
        click(&mut rt, "queue-book-open-5");
        assert!(rt.state.screen == Screen::Speak && rt.state.book.shown);
    }

    #[test]
    fn a_book_of_the_other_mode_says_why_it_does_not_go_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_books_commercial);
        click(&mut rt, "queue-book-resume-4");
        assert_eq!(rt.state.queue.get(4).unwrap().status, Status::Paused);
        let why = t("license.why_made");
        assert!(rt.elements().iter().any(|e| e.text.as_deref().is_some_and(|said| said.ends_with(&why))));
        rt.state.shell.asked = Some(Vec::new());
        click(&mut rt, "queue-remove-4");
        assert!(rt.state.queue.get(4).is_none());
        assert!(rt.state.book.recent.iter().any(|b| b.id == "eighty-days"), "it stays in Your books");
        assert_eq!(rt.state.shell.asked, Some(Vec::new()));
    }

    fn row_says(rt: &Runtime<AppState>, id: u64, said: &str) -> bool {
        let row = format!("queue-item-{id}");
        rt.elements().iter().any(|e| e.path.split('/').any(|key| key == row) && e.text.as_deref() == Some(said))
    }

    /// Of the row, without its number: `cancel` for `queue-cloud-cancel-7`.
    fn cloud_keys(rt: &Runtime<AppState>, id: u64) -> Vec<String> {
        let id = format!("-{id}");
        keys(rt, "queue-cloud-").iter().filter_map(|key| key.strip_suffix(&id).map(str::to_owned)).collect()
    }

    fn of_phase(s: &mut AppState, phase: Phase, change: impl FnOnce(&mut Away)) -> u64 {
        demo_cloud(s, Kind::Speak, phase, change)
    }

    #[test]
    fn cloud_items_have_their_own_section_between_now_and_waiting() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_mixed(s);
            of_phase(s, Phase::Making, |_| ());
            let done = of_phase(s, Phase::Fetching, |_| ());
            s.queue.stopped(done);
            of_phase(s, Phase::Packing, |_| ());
        });
        let is_line =
            |key: &String| matches!(key.as_str(), "top" | "cloud" | "waiting" | "finished") || key.starts_with("item-");
        let lines: Vec<String> = keys(&rt, "queue-").into_iter().filter(is_line).collect();
        let cloud = ["cloud", "item-7", "item-9"];
        let finished = ["finished", "item-8", "item-3", "item-2", "item-1"];
        let wanted = [&["top", "item-4"][..], &cloud, &["waiting", "item-5", "item-6"], &finished].concat();
        assert_eq!(lines, wanted);
        assert!(says(&rt, "In the cloud"));
    }

    #[test]
    fn without_an_unfinished_cloud_item_there_is_no_section() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for rt in [drawn(scene_mixed), drawn(scene_cloud_finished)] {
            assert!(!keys(&rt, "queue-item-").is_empty() && !keys(&rt, "queue-").contains(&"cloud".to_owned()));
            assert!(!says(&rt, "In the cloud"));
        }
        assert_eq!(keys(&drawn(scene_mixed), "queue-cloud"), [""; 0]);
    }

    const WAITING: &str = "Waiting for a free graphics card · 1,240 credits are held until it starts";

    #[test]
    fn each_phase_has_its_caption() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let captions = ["Getting ready", "Sending", WAITING, "Making", "Fetching", "Putting it together"];
        for (phase, caption) in PHASES.into_iter().zip(captions) {
            for (about_s, left) in [(None, ""), (Some(260.0), " · about 4\u{a0}min left")] {
                let rt = drawn(|s| {
                    scene_empty(s);
                    of_phase(s, phase, |away| away.about_s = about_s);
                });
                let model = speak::model_label(&rt.state, "zonos");
                let left = if phase == Phase::Starting { "" } else { left };
                assert!(row_says(&rt, 1, &format!("Sage · {model} · {caption}{left}")), "{phase:?}");
                assert!(row_says(&rt, 1, "1,240 credits"), "{phase:?}");
                let has_bar = matches!(phase, Phase::Sending | Phase::Making | Phase::Fetching);
                assert_eq!(cloud_keys(&rt, 1).contains(&"bar".to_owned()), has_bar, "{phase:?}");
                assert_eq!(keys(&rt, "bar").len(), usize::from(has_bar), "{phase:?}");
            }
        }
    }

    #[test]
    fn finished_items_are_under_the_day_they_ended_the_newest_first() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_days);
        rt.set_viewport((1040.0, 2_000.0), 1.0);
        rt.frame(0.1);
        let ids = |s: &AppState| -> Vec<u64> { s.queue.items.iter().map(|i| i.id).collect() };
        let [.., old, last_year, week, a, b, c, d] = ids(&rt.state)[..] else { panic!() };
        let day = |days: u64| Line::Day(Some(noon(days).date_naive()));
        let item = Line::Item;
        let want = [
            vec![Line::Finished, day(0), item(d), item(c), day(1), item(b), item(a), day(9), item(week)],
            vec![day(400), item(last_year), Line::Day(None), item(old)],
        ]
        .concat();
        assert!(lines(&rt.state).ends_with(&want));
        let headings: Vec<String> =
            rt.elements().into_iter().filter(|e| e.role == "heading").filter_map(|e| e.text).collect();
        let at = headings.iter().position(|said| *said == t("queue.finished")).expect("a heading");
        assert_eq!(headings[at + 1..at + 3], ["Today", "Yesterday"]);
        assert_eq!((headings.len(), headings.last().unwrap().as_str()), (at + 6, "Earlier"));

        rt.state.queue.retry(c);
        rt.state.queue.started(c);
        assert_eq!(rt.state.queue.get(c).unwrap().ended, None);
        rt.state.queue.failed(c, "no".into());
        let shown: Vec<Line> = lines(&rt.state).into_iter().skip_while(|line| *line != Line::Finished).collect();
        assert!(rt.state.queue.get(c).unwrap().ended.is_some() && shown.contains(&item(c)));
        rt.state.queue.clear_finished();
        assert!(!lines(&rt.state).iter().any(|line| matches!(line, Line::Finished | Line::Day(_))));
    }

    #[test]
    fn a_day_is_named_by_how_far_it_is_from_today() {
        let on = |y, m, d| NaiveDate::from_ymd_opt(y, m, d).unwrap();
        let said = |lang, day, today| {
            crate::i18n::set_for_thread(lang);
            day_name(day, today)
        };
        let (eve, new_year) = (on(2026, 12, 31), on(2027, 1, 1));
        assert_eq!(said(Lang::En, Some(eve), eve), "Today");
        assert_eq!(said(Lang::En, Some(eve), new_year), "Yesterday");
        assert_eq!(said(Lang::En, Some(eve), on(2027, 1, 2)), "31 December 2026");
        assert_eq!(said(Lang::En, Some(new_year), on(2027, 3, 9)), "1 January");
        assert_eq!(said(Lang::Uk, Some(eve), on(2027, 3, 9)), "31 грудня 2026 р.");
        assert_eq!(said(Lang::Ja, Some(eve), on(2027, 3, 9)), "2026年12月31日");
        assert_eq!(said(Lang::Fr, Some(new_year), on(2027, 3, 9)), "1er janvier");
        assert_eq!(said(Lang::En, None, eve), "Earlier");
        for lang in Lang::ALL {
            crate::i18n::set_for_thread(lang);
            assert_eq!(t("common.months").split('|').count(), 12, "{}", lang.code());
        }
        crate::i18n::set_for_thread(Lang::En);
    }

    #[test]
    fn a_row_has_the_beginning_of_a_long_text_on_one_line() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_long_text(s);
            let said = s.queue.items[0].text.clone();
            for (kind, status) in
                [(Kind::Book, Status::Paused), (Kind::Dub, Status::Done), (Kind::Design, Status::Failed)]
            {
                let id = s.queue.add(New { kind, ..demo_new(&said, "Sage", "en", "auto") }, 0.0);
                s.queue.change(id, |item| item.status = status);
            }
            s.api.line = vec![demo_job("queue-1", "tts.generate", &said, 9.0, LineState::Waiting)];
        });
        rt.set_viewport((1040.0, 2_000.0), 1.0);
        rt.frame(0.1);
        let of = |rt: &Runtime<AppState>, key: &str| -> Vec<_> {
            rt.elements().into_iter().filter(|e| e.key.as_deref() == Some(key)).collect()
        };
        let names = of(&rt, "queue-name");
        assert_eq!(names.len(), 10);
        for name in names {
            let said = name.text.unwrap();
            assert!(said.starts_with("The old lighthouse") && said.ends_with('…') && !said.contains('\n'), "{said}");
            assert!(name.rect[3] < 24.0, "{:?}", name.rect);
        }
        click(&mut rt, "queue-text-1");
        let whole = rt.state.queue.items[0].text.clone();
        assert!(says(&rt, &whole) && of(&rt, "queue-name").len() == 9);
    }

    #[test]
    fn a_job_that_waits_for_a_graphics_card_says_what_is_known_of_the_wait() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_cloud_waits(s);
            let making = of_phase(s, Phase::Making, |_| ());
            cloud::demo_waits(s, making, 720);
        });
        let model = speak::model_label(&rt.state, "zonos");
        let says = |rt: &Runtime<AppState>, id, said: &str| row_says(rt, id, &format!("Sage · {model} · {said}"));
        let waits = |wait: &str| WAITING.replace(" · ", &format!(" · {wait} · "));
        assert!(says(&rt, 1, &waits("about 12\u{a0}min")));
        assert!(says(&rt, 2, WAITING) && says(&rt, 3, WAITING));
        assert!(says(&rt, 4, &waits("usually about 12\u{a0}min")));
        assert!(says(&rt, 5, WAITING));
        assert!(says(&rt, 6, "Making · about 4\u{a0}min left"));
        rt.update(|s, _| s.queue.away_mut(1, |away| away.held = Some(HELD.into())));
        rt.update(|s, _| s.queue.away_mut(2, |away| away.canceling = true));
        rt.frame(0.1);
        assert!(says(&rt, 1, HELD) && says(&rt, 2, "Canceling"));
    }

    #[test]
    fn a_cloud_row_never_shows_or_stops_what_is_made_here() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_empty(s);
            of_phase(s, Phase::Packing, |_| ());
            let here = demo(s, "Made here.", "Sage", "en", "zonos");
            s.queue.started(here);
            speak::demo_part(s, here, 12, 47);
        });
        assert_eq!(keys(&rt, "queue-item-"), ["2", "1"]);
        let part = tf("queue.part", &[("k", &12), ("total", &47)]);
        assert_eq!((row_says(&rt, 2, &part), row_says(&rt, 1, &part)), (true, false));
        assert_eq!((keys(&rt, "queue-stop").len(), keys(&rt, "queue-part").len()), (1, 1));
        click(&mut rt, "queue-cloud-cancel-1");
        assert_eq!((speak::item_made(&rt.state), rt.state.queue.running()), (Some(2), Some(2)));
    }

    #[test]
    fn a_held_item_says_why_and_has_only_cancel() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let why = "The license is in use on another computer.";
        let rt = drawn(|s| {
            scene_empty(s);
            of_phase(s, Phase::Making, |away| away.held = Some(why.into()));
            of_phase(s, Phase::Making, |_| ());
        });
        let model = speak::model_label(&rt.state, "zonos");
        assert!(row_says(&rt, 1, &format!("Sage · {model} · {why}")), "in place of the phase and the time");
        for id in [1, 2] {
            assert_eq!(cloud_keys(&rt, id), ["bar", "credits", "cancel"], "{id}");
        }
        assert!(crate::ui::components::has_icon(&rt, "1,240 credits"));
        let row = |key: &str| rt.elements().into_iter().filter(|e| e.path.contains(key)).count();
        assert_eq!(row("queue-item-1"), row("queue-item-2"), "a held row has nothing more");
    }

    #[test]
    fn cancel_calls_the_cloud_and_remove_is_not_offered() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_commercial(s);
            of_phase(s, Phase::Making, |_| ());
        });
        assert_eq!((keys(&rt, "queue-remove-").len(), label(&rt, "queue-cloud-cancel-1")), (0, "Cancel".into()));
        click(&mut rt, "queue-cloud-cancel-1");
        let item = rt.state.queue.get(1).unwrap();
        assert!(item.away.as_ref().unwrap().canceling && item.status == Status::Running);
    }

    #[test]
    fn an_item_whose_parts_are_joined_says_so_and_cannot_be_canceled() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let why = "The result cannot be saved. Check the free disk space.";
        for (held, said, removes) in [(None, "Putting it together", 0), (Some(why.to_owned()), why, 1)] {
            let rt = drawn(|s| {
                scene_commercial(s);
                of_phase(s, Phase::Joining, |away| (away.about_s, away.held) = (None, held));
            });
            assert!(row_says(&rt, 1, &format!("Sage · {} · {said}", speak::model_label(&rt.state, "zonos"))));
            assert_eq!((cloud_keys(&rt, 1), keys(&rt, "queue-remove-").len()), (vec!["credits".into()], removes));
        }
    }

    /// A row that keeps paid parts, one of the cloud without any and one of this computer: 1, 2 and 3, all failed.
    fn scene_paid(s: &mut AppState) {
        scene_commercial(s);
        of_phase(s, Phase::Joining, |away| (away.parts, away.have) = (3, vec!["out-0000.wav".into()]));
        of_phase(s, Phase::Making, |away| away.parts = 3);
        demo(s, "A text that could not be made.", "Sage", "en", "auto");
        (1..=3).for_each(|id| s.queue.failed(id, "No.".into()));
    }

    #[test]
    fn a_row_with_paid_parts_goes_only_after_a_question_that_names_them() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let lost = "Parts made in the cloud that are not put together yet will be deleted. \
                    They were paid for and cannot be fetched again.";
        let all = format!("Remove all finished items from this list? The files stay. {lost}");
        for (key, said, left) in [
            ("queue-remove-1", lost, vec![(2, Status::Failed), (3, Status::Failed)]),
            ("queue-cloud-here-1", lost, vec![(2, Status::Failed), (3, Status::Failed), (1, Status::Waiting)]),
            ("queue-clear", all.as_str(), vec![]),
        ] {
            let mut rt = drawn(scene_paid);
            let before = rt.state.queue.items.clone();
            click(&mut rt, key);
            assert!(says(&rt, said), "{key}");
            click(&mut rt, "queue-clear-no");
            assert!(rt.state.queue.items == before && !says(&rt, said), "{key}");
            click(&mut rt, key);
            click(&mut rt, "queue-clear-yes");
            let rows: Vec<_> = rt.state.queue.items.iter().map(|item| (item.id, item.status)).collect();
            assert_eq!((rows, keys(&rt, "queue-clear-yes").len()), (left, 0), "{key}");
        }
    }

    #[test]
    fn the_row_of_a_training_names_the_voice_and_offers_to_add_it() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_training);
        for id in 1..=4 {
            assert!(row_says(&rt, id, "Training of Sage"), "{id}");
            for prefix in ["play", "speak", "export", "reveal", "again", "model", "cloud-here", "retry"] {
                assert!(!keys(&rt, "queue-").contains(&format!("{prefix}-{id}")), "{prefix}-{id}");
            }
        }
        assert!(row_says(&rt, 1, "300 epochs · made in 55:10 · not among your voices yet"));
        assert!(row_says(&rt, 2, "300 epochs · made in 55:10"));
        assert!(row_says(&rt, 4, "300 epochs · Making · about 4\u{a0}min left"));
        assert_eq!(keys(&rt, "queue-cloud-add-"), ["1"]);
        assert_eq!(label(&rt, "queue-cloud-add-1"), "Add as a new voice");
        assert_eq!(keys(&rt, "queue-cloud-save-"), ["1"]);
        assert_eq!(label(&rt, "queue-cloud-save-1"), "Save to a file…");
        rt.update(|s, _| cloud::demo_adding(s, 1));
        rt.frame(0.1);
        for key in ["queue-cloud-add-1", "queue-remove-1", "queue-clear"] {
            click(&mut rt, key);
            assert!(keys(&rt, "queue-clear-yes").is_empty(), "{key}");
        }
        assert_eq!(rt.state.queue.items.len(), 4);
    }

    #[test]
    fn a_gray_button_of_a_trained_voice_says_why() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        type Change = fn(&mut AppState);
        let starts: Change = |s| s.shell.set_engine(shell::EngineStatus::Starting { since: 0.0 });
        let moves: Change = |s| {
            let data = s.shell.data_dir.clone();
            crate::ui::relocate::scene_confirm(s);
            (s.shell.data_dir, s.screen) = (data, crate::state::Screen::Queue);
        };
        for (change, why) in [(starts, t("speak.wait_engine")), (moves, t("data.moving"))] {
            let mut rt = drawn(scene_training);
            rt.update(|s, _| change(s));
            rt.frame(0.1);
            let help = |key: &str| rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).expect(key).help;
            assert_eq!(help("queue-cloud-add-1"), Some(why));
        }
    }

    #[test]
    fn a_trained_voice_stays_while_it_is_copied_to_a_file() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let ids = |rt: &Runtime<AppState>| rt.state.queue.items.iter().map(|item| item.id).collect::<Vec<_>>();
        let help = |rt: &Runtime<AppState>, key: &str| {
            rt.elements().into_iter().find(|e| e.key.as_deref() == Some(key)).expect(key).help
        };
        let mut rt = drawn(scene_training);
        click(&mut rt, "queue-remove-1");
        rt.update(|s, _| s.queue.saving = Some(1));
        rt.frame(0.1);
        assert!(keys(&rt, "queue-clear-yes").is_empty(), "the open question");
        click(&mut rt, "queue-remove-1");
        assert!(keys(&rt, "queue-clear-yes").is_empty());
        for key in ["queue-remove-1", "queue-cloud-save-1"] {
            assert_eq!(help(&rt, key), Some(t("modules.busy_export")), "{key}");
        }
        click(&mut rt, "queue-clear");
        assert!(says(&rt, "Remove all finished items from this list? The files stay."));
        click(&mut rt, "queue-clear-yes");
        assert_eq!(ids(&rt), [1, 4]);
        click(&mut rt, "queue-clear");
        assert_eq!((keys(&rt, "queue-clear-yes").len(), help(&rt, "queue-clear")), (0, Some(t("modules.busy_export"))));
        rt.update(|s, _| s.queue.saving = None);
        rt.frame(0.1);
        click(&mut rt, "queue-remove-1");
        click(&mut rt, "queue-clear-yes");
        assert_eq!(ids(&rt), [4]);
    }

    #[test]
    fn a_trained_voice_of_a_lost_list_is_named_above_the_list() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        assert!(keys(&drawn(scene_empty), "queue-left-voice").is_empty());
        let rt = drawn(scene_left_voice);
        let said = "A trained voice that is no longer in this list is still on this computer. \
                    Add it with \"Import voice model…\" in Voices, then delete its folder.";
        assert!(says(&rt, said));
        assert_eq!(label(&rt, "queue-left-voice-show"), "Show in folder");
        let rt = drawn(scene_left_result);
        let said = "A result from the cloud that is no longer in this list is still on this computer. \
                    Move its files where you want them, then delete the folder.";
        assert!(says(&rt, said));
        assert_eq!(label(&rt, "queue-left-voice-show"), "Show in folder");
    }

    #[test]
    fn a_training_that_ends_closes_the_question_about_the_finished_ones() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_training);
        click(&mut rt, "queue-clear");
        assert_eq!(keys(&rt, "queue-clear-yes").len(), 1);
        rt.update(|s, _| s.queue.trained(4, None));
        rt.frame(0.1);
        assert!(keys(&rt, "queue-clear-yes").is_empty());
    }

    #[test]
    fn a_trained_voice_that_is_in_no_voice_goes_only_after_a_question() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let lost = "A trained voice that is not among your voices yet will be deleted. \
                    It was paid for and cannot be fetched again.";
        let all = format!("Remove all finished items from this list? The files stay. {lost}");
        for (key, said, left) in [("queue-remove-1", lost, vec![2, 3, 4]), ("queue-clear", all.as_str(), vec![4])] {
            let mut rt = drawn(scene_training);
            click(&mut rt, key);
            assert!(says(&rt, said), "{key}");
            click(&mut rt, "queue-clear-no");
            assert_eq!(rt.state.queue.items.len(), 4);
            click(&mut rt, key);
            click(&mut rt, "queue-clear-yes");
            assert_eq!(rt.state.queue.items.iter().map(|item| item.id).collect::<Vec<_>>(), left, "{key}");
        }
        let mut rt = drawn(scene_training);
        click(&mut rt, "queue-remove-2");
        assert_eq!(rt.state.queue.items.len(), 3, "its voice was added");
    }

    #[test]
    fn a_trained_voice_that_is_in_no_voice_is_never_dropped_for_the_length_of_the_list() {
        let mut s = AppState::default();
        scene_training(&mut s);
        for _ in 0..=queue::KEEP_FINISHED {
            let id = demo(&mut s, "A text.", "Sage", "en", "auto");
            s.queue.stopped(id);
        }
        assert!(s.queue.get(1).is_some() && s.queue.get(2).is_none());
    }

    #[test]
    fn a_row_without_paid_parts_goes_without_a_question() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let ids = |rt: &Runtime<AppState>| rt.state.queue.items.iter().map(|item| item.id).collect::<Vec<_>>();
        let mut rt = drawn(scene_paid);
        click(&mut rt, "queue-remove-3");
        assert_eq!(ids(&rt), [1, 2]);
        click(&mut rt, "queue-cloud-here-2");
        assert_eq!(rt.state.queue.get(2).unwrap().status, Status::Waiting);
        let mut rt = drawn(scene_paid);
        click(&mut rt, "queue-remove-2");
        rt.state.queue.remove(1);
        rt.invalidate();
        rt.frame(0.1);
        click(&mut rt, "queue-clear");
        assert!(says(&rt, "Remove all finished items from this list? The files stay."));
    }

    #[test]
    fn a_held_join_is_removed_after_the_question_and_not_once_it_goes_on() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let held = |s: &mut AppState| {
            scene_commercial(s);
            of_phase(s, Phase::Joining, |away| (away.parts, away.held) = (3, Some(HELD.into())));
        };
        let mut rt = drawn(held);
        click(&mut rt, "queue-remove-1");
        assert_eq!((rt.state.queue.items.len(), keys(&rt, "queue-clear-yes").len()), (1, 1));
        click(&mut rt, "queue-clear-yes");
        assert!(rt.state.queue.items.is_empty());

        let mut rt = drawn(held);
        click(&mut rt, "queue-remove-1");
        rt.state.queue.away_mut(1, |away| away.held = None);
        rt.invalidate();
        rt.frame(0.1);
        assert!(keys(&rt, "queue-clear-yes").is_empty() && keys(&rt, "queue-remove-").is_empty());
    }

    #[test]
    fn an_item_that_is_being_canceled_says_so_and_is_not_canceled_twice() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_empty(s);
            of_phase(s, Phase::Making, |away| away.canceling = true);
            of_phase(s, Phase::Making, |away| (away.canceling, away.held) = (true, Some(HELD.into())));
        });
        let model = speak::model_label(&rt.state, "zonos");
        assert!(row_says(&rt, 1, &format!("Sage · {model} · Canceling")));
        assert!(row_says(&rt, 2, &format!("Sage · {model} · Canceling · {HELD}")));
        assert_eq!((cloud_keys(&rt, 1), cloud_keys(&rt, 2)), (vec!["credits".into()], vec!["credits".into()]));
    }

    #[test]
    fn a_job_the_app_gives_up_says_why_and_not_that_it_is_canceled() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let why = "The result arrived damaged.";
        for (held, more) in [(None, String::new()), (Some(HELD.to_owned()), format!(" · {HELD}"))] {
            let rt = drawn(|s| {
                scene_empty(s);
                of_phase(s, Phase::Making, |away| {
                    (away.canceling, away.fault, away.held) = (true, Some(why.into()), held);
                });
            });
            let said = format!("Sage · {} · {why}{more}", speak::model_label(&rt.state, "zonos"));
            assert!(row_says(&rt, 1, &said), "{said}");
            let rows = rt.elements();
            let line = rows.iter().find(|e| e.text.as_deref() == Some(&said)).unwrap();
            assert_eq!(line.text_color, Some(Palette::new().warn));
            assert_eq!(cloud_keys(&rt, 1), ["credits"]);
        }
    }

    #[test]
    fn the_section_shows_in_personal_mode_too() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_cloud(s);
            license::demo(s, true, false);
        });
        assert!(!cloud::usable(&rt.state) && says(&rt, "In the cloud"));
        assert_eq!(cloud_keys(&rt, 1), ["credits", "cancel"]);
    }

    #[test]
    fn a_cloud_row_without_a_choice_of_models_names_the_one_the_cloud_was_asked_for() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for status in [Status::Running, Status::Failed, Status::Stopped] {
            let rt = drawn(|s| {
                scene_empty(s);
                s.shell.speech_models.retain(|m| m.id == "zonos");
                let id = of_phase(s, Phase::Making, |_| ());
                s.queue.change(id, |i| i.status = status);
            });
            assert_eq!(keys(&rt, "queue-model-").len(), 0);
            let name = format!("Sage · {}", speak::model_label(&rt.state, "zonos"));
            let is_named = rt.elements().iter().any(|e| e.text.as_deref().is_some_and(|t| t.starts_with(&name)));
            assert!(is_named, "{status:?}");
        }
    }

    #[test]
    fn made_here_a_lone_item_is_the_next_to_play_and_another_waits_its_turn() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        for (has_waiting, next) in [(false, listen::Next::File(1)), (true, listen::Next::File(2))] {
            let mut rt = drawn(|s| {
                scene_empty(s);
                let failed = of_phase(s, Phase::Making, |_| ());
                s.queue.failed(failed, "no".into());
                let done = demo(s, "Made before.", "Sage", "en", "zonos");
                s.queue.change(done, |i| i.status = Status::Done);
                if has_waiting {
                    demo(s, "Waits.", "Sage", "en", "zonos");
                }
                (s.queue.cursor, s.playbar.listening) = (None, false);
            });
            click(&mut rt, "queue-cloud-here-1");
            let queue = &mut rt.state.queue;
            assert_eq!(queue.items.last().map(|i| (i.id, i.status)), Some((1, Status::Waiting)));
            queue.change(1, |i| i.status = Status::Done);
            assert_eq!(listen::next_after(&queue.items, queue.cursor, false), next, "{has_waiting}");
            assert_eq!(rt.state.playbar.listening, !has_waiting);
        }
    }

    #[test]
    fn a_finished_cloud_item_has_the_badge_and_plays_like_any_other() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let made = Made::new("view-cloud.wav");
        let mut rt = drawn(|s| {
            scene_mixed(s);
            playbar::stop(s);
            s.playbar.opened = Some(Vec::new());
            s.queue.items.truncate(1);
            s.queue.items[0].play = Some(made.0.clone());
            let id = of_phase(s, Phase::Fetching, |away| away.returned = 5);
            let result = Item { id, away: s.queue.get(id).unwrap().away.clone(), ..s.queue.items[0].clone() };
            s.queue.items[1] = result;
        });
        assert_eq!(keys(&rt, "queue-item-"), ["7", "1"]);
        assert!(row_says(&rt, 7, "cloud") && !row_says(&rt, 1, "cloud"));
        assert_eq!(cloud_keys(&rt, 7), ["badge"]);
        for buttons in ["play", "again", "export", "reveal", "speak", "remove"] {
            assert_eq!(keys(&rt, &format!("queue-{buttons}-")), ["7", "1"], "{buttons}");
        }
        click(&mut rt, "queue-play-7");
        assert_eq!(loaded(&rt), Some((7, false, playbar::Status::Playing)));
    }

    #[test]
    fn a_failed_one_shows_what_came_back_and_can_be_made_here() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let why = "The cloud could not make this.";
        let ended = |status: Status, returned: u32, error: Option<&str>| {
            drawn(|s| {
                scene_empty(s);
                let id = of_phase(s, Phase::Making, |away| (away.returned, away.canceling) = (returned, true));
                s.queue.change(id, |i| (i.status, i.error) = (status, error.map(str::to_owned)));
            })
        };
        let note = "It goes on in the cloud.";
        for (status, returned, error, said) in [
            (Status::Failed, 0, Some(why), format!("Sage · {why}")),
            (Status::Failed, 1, Some(why), format!("Sage · {why} · 1 credit came back")),
            (Status::Failed, 1_239, Some(why), format!("Sage · {why} · 1,239 credits came back")),
            (Status::Failed, 1_240, Some(why), format!("Sage · {why} · Nothing was charged.")),
            (Status::Stopped, 1_240, None, "Sage · Stopped · Nothing was charged.".into()),
            (Status::Stopped, 2, None, "Sage · Stopped · 2 credits came back".into()),
            (Status::Stopped, 0, None, "Sage · Stopped".into()),
            (Status::Stopped, 0, Some(note), format!("Sage · Stopped · {note}")),
        ] {
            let mut rt = ended(status, returned, error);
            assert!(row_says(&rt, 1, &said), "{said}");
            assert_eq!(cloud_keys(&rt, 1), ["badge", "here"], "{said}");
            assert_eq!(label(&rt, "queue-cloud-here-1"), "Make it here");
            click(&mut rt, "queue-cloud-here-1");
            let item = rt.state.queue.get(1).unwrap();
            assert_eq!((item.status, &item.away), (Status::Waiting, &None), "{said}");
        }
    }

    #[test]
    fn no_cloud_item_is_tried_again() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(scene_cloud_finished);
        assert_eq!((keys(&rt, "queue-item-").len(), keys(&rt, "queue-retry-").len()), (5, 0));
        assert_eq!(keys(&rt, "queue-try-failed").len(), 0);
        let here = demo(&mut rt.state, "Made here.", "Sage", "en", "zonos");
        rt.state.queue.failed(here, "no".into());
        rt.invalidate();
        rt.frame(0.1);
        assert_eq!((keys(&rt, "queue-retry-"), keys(&rt, "queue-try-failed").len()), (vec![here.to_string()], 1));
    }

    #[test]
    fn a_book_has_only_the_buttons_that_fit_a_folder() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let of_book = |status: Status| {
            drawn(move |s| {
                scene_empty(s);
                license::demo(s, true, false);
                let id = demo_cloud(s, Kind::Book, Phase::Making, |_| ());
                let path = Some(std::env::temp_dir());
                s.queue.change(id, |i| (i.status, i.path, i.duration_s) = (status, path, 151.0));
            })
        };
        for (status, buttons) in [
            (Status::Running, vec!["cloud-bar-1", "cloud-credits-1", "cloud-cancel-1"]),
            (Status::Done, vec!["cloud-badge-1", "reveal-1", "remove-1"]),
            (Status::Failed, vec!["cloud-badge-1", "reveal-1", "remove-1"]),
            (Status::Stopped, vec!["cloud-badge-1", "reveal-1", "remove-1"]),
        ] {
            let mut rt = of_book(status);
            let of_row = |key: &String| key.ends_with("-1") && !key.starts_with("item-") && !key.starts_with("text-");
            assert_eq!(keys(&rt, "queue-").into_iter().filter(of_row).collect::<Vec<_>>(), buttons, "{status:?}");
            let model = speak::model_label(&rt.state, "zonos");
            assert!(rt.elements().iter().any(|e| e.text.as_deref().is_some_and(|t| t.contains(&model))), "{status:?}");
            rt.state.queue.menu = Some(models::Menu::Again(1));
            rt.invalidate();
            rt.frame(0.1);
            assert_eq!(keys(&rt, "queue-pick-").len(), 0, "{status:?}");
            rt.state.queue.menu = Some(models::Menu::Change(1));
            rt.invalidate();
            rt.frame(0.1);
            assert_eq!(keys(&rt, "queue-pick-").len(), 0, "{status:?}");
        }
    }

    #[test]
    fn a_books_folder_is_found_and_a_deleted_one_removes_the_item() {
        let mut s = AppState::default();
        let id = demo_cloud(&mut s, Kind::Book, Phase::Joining, |_| ());
        for (path, is_there) in [(std::env::temp_dir(), true), ("/nowhere/a book".into(), false)] {
            s.queue.change(id, |i| (i.status, i.path) = (Status::Done, Some(path.clone())));
            assert_eq!(listen::file_or_drop(&mut s, id), is_there.then_some(path));
            assert_eq!(s.queue.get(id).is_some(), is_there);
        }
    }

    #[test]
    fn a_book_without_a_chapter_has_no_folder_to_show() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let rt = drawn(|s| {
            scene_empty(s);
            let id = demo_cloud(s, Kind::Book, Phase::Making, |_| ());
            s.queue.failed(id, "No.".into());
        });
        assert!(keys(&rt, "queue-reveal-").is_empty());
    }

    #[test]
    fn a_finished_book_says_no_length() {
        crate::i18n::set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene_empty(&mut s);
        let id = demo_cloud(&mut s, Kind::Book, Phase::Fetching, |_| ());
        s.queue.away_book_done(id);
        assert_eq!(meta(&s, s.queue.get(id).unwrap()), format!("Sage · {}", speak::model_label(&s, "zonos")));
    }

    #[test]
    fn a_book_of_another_license_is_removed_after_the_question_and_not_canceled() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_book_foreign(s);
            s.queue.asks = None;
        });
        assert!(keys(&rt, "queue-cloud-cancel-").is_empty());
        assert_eq!(keys(&rt, "queue-remove-"), ["1"]);
        click(&mut rt, "queue-remove-1");
        let lost = t("cloud.chapters_lost");
        assert!(rt.elements().iter().any(|e| e.text.as_ref() == Some(&lost)));
        rt.update(|s, _| license::demo_replaced(s, "before"));
        rt.frame(0.1);
        rt.frame(0.1);
        assert_eq!((keys(&rt, "queue-cloud-cancel-"), keys(&rt, "queue-remove-").len()), (vec!["1".to_owned()], 0));
    }

    #[test]
    fn the_question_names_what_is_lost() {
        let mut s = AppState::default();
        for (kind, parts, key) in [
            (Kind::Speak, 1, "cloud.result_lost"),
            (Kind::Dub, 1, "cloud.result_lost"),
            (Kind::Speak, 3, "cloud.parts_lost"),
            (Kind::Book, 3, "cloud.chapters_lost"),
            (Kind::Train, 1, "cloud.model_lost"),
        ] {
            let id = demo_cloud(&mut s, kind, Phase::Fetching, |away| away.parts = parts);
            assert_eq!(lost(s.queue.get(id).unwrap()), t(key), "{kind:?} {parts}");
        }
    }

    #[test]
    fn a_book_whose_last_chapters_do_not_come_asks_before_it_is_removed() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut rt = drawn(|s| {
            scene_book_stuck(s);
            s.queue.asks = None;
        });
        assert_eq!(keys(&rt, "queue-remove-"), ["1"]);
        click(&mut rt, "queue-remove-1");
        assert_eq!(rt.state.queue.items.len(), 1);
        let lost = t("cloud.chapters_lost");
        assert!(rt.elements().iter().any(|e| e.text.as_ref() == Some(&lost)));
        assert!(!rt.elements().iter().any(|e| e.text.as_ref() == Some(&t("cloud.parts_lost"))));
    }
}
