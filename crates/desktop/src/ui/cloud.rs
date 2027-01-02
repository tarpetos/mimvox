mod begun;
mod book;
mod bring;
pub mod chooser;
mod desk;
mod follow;
mod join;
mod model;
mod run;
mod texts;
mod wire;

pub use begun::{Ended, book_asks, book_ended, chapter_read};

use super::away::{self, Where, choose, pack};
use super::components::{Button, icon_button_if, icon_el, icons, with_coin};
use super::queue::view::{BOOK_ROW, FAILED_ROW, TEXT_ROW};
use super::queue::{self, Away, Chapters, Phase, Status};
use super::theme::{Palette, motion, ty};
use super::{license, redub, settings, shell, speak, speed, voicemodels};
use crate::engine::EngineMsg;
use crate::i18n::{Said, grouped, t, tf, tn};
use crate::state::{AppState, Screen};
pub(super) use book::{CHARACTER_VOICES, MOST_CHAPTERS, longest_chapter_s, longest_m4b_s, longest_text};
pub use mimvox_license::cloud::Kind;
use mimvox_license::cloud::client::{self, Refused};
use mimvox_license::cloud::{Balance, Offer, Price, Prices, State, Supply, TIERS, Unit};
pub(super) use run::{engine_wait, is_ready};
pub use run::{with_media, with_recordings};
use rune::{El, TextEdit, Tx, el, row, text};
use std::cell::Cell;
pub(super) use wire::News;

/// Launch day sets this to true.
pub const OPEN: bool = true;

/// The cloud's machines can keep the music under a dub. False until the license of the model for it is checked.
const KEEPS_MUSIC: bool = false;

/// Seconds. A shorter wait is neither said nor counted.
const LEAST_WAIT_S: u32 = 60;

/// Seconds after which an answer that the user looks at, or is about to send by, is asked for again.
const OLD_S: f64 = 60.0;

/// Seconds. A longer time is not said in hours.
const DAY_S: f32 = 86_400.0;

/// The part of the time of the last speed shown that a faster one must save to be shown.
const LEAST_GAIN: f32 = 0.25;

pub struct CloudState {
    open: bool,
    pub(super) keeps_music: bool,
    pub prices: Option<Prices>,
    pub balance: Option<i64>,
    /// The last answer to the balance request, for its waits; `None` when it failed.
    waits: Option<Balance>,
    asking: bool,
    /// When what was asked for last is too old; `None` before the first question.
    old_at: Option<f64>,
    /// The last question was not the user's own: a failure takes no number of credits away.
    is_quiet: bool,
    /// Raised when the license changes or is confirmed: an answer to an earlier question no longer counts.
    turn: u64,
    said: Option<Said>,
    desk: desk::Desk,
    question: Option<Question>,
    pricing: Pricing,
    /// Counts the frames drawn, for what a chooser's last bar showed.
    frame: Cell<u64>,
    /// The offer of the consent whose Yes is being carried out.
    answering: Option<chooser::Seen>,
    /// How often [`refresh`] would have asked: a test asks no server.
    #[cfg(test)]
    pub(super) asked: usize,
    #[cfg(all(test, not(feature = "appstore")))]
    screen: chooser::tests::Screen,
}

/// The last question for the prices.
enum Pricing {
    NotAsked,
    Asked,
    Failed(Said),
}

/// The consent dialog, with the version of the text it shows.
struct Question {
    kind: Kind,
    version: u32,
    days: u8,
    credits: u32,
    then: Box<dyn FnOnce(&mut AppState)>,
    asked_at: f64,
}

impl Default for CloudState {
    fn default() -> Self {
        CloudState {
            open: OPEN && cfg!(not(feature = "appstore")),
            keeps_music: KEEPS_MUSIC,
            prices: None,
            balance: None,
            waits: None,
            asking: false,
            old_at: None,
            is_quiet: false,
            turn: 0,
            said: None,
            desk: desk::Desk::default(),
            question: None,
            pricing: Pricing::NotAsked,
            frame: Cell::new(0),
            answering: None,
            #[cfg(test)]
            asked: 0,
            #[cfg(all(test, not(feature = "appstore")))]
            screen: chooser::tests::Screen::default(),
        }
    }
}

/// The cloud is open, this is not the App Store build, and Commercial mode is on.
pub fn usable(s: &AppState) -> bool {
    s.cloud.open && !crate::flavor::APP_STORE && license::commercial(s)
}

/// This build has the cloud, also for someone without a license: elsewhere the app needs a voice model of its own.
pub(super) fn exists(s: &AppState) -> bool {
    s.cloud.open && !crate::flavor::APP_STORE && license::available(s)
}

/// The screens that can send a job show where it is made, and the credits show, also while the cloud cannot take it.
pub(super) fn is_shown(s: &AppState) -> bool {
    s.cloud.open && !crate::flavor::APP_STORE && license::id(s).is_some()
}

/// Why the cloud does not take a job.
#[derive(Clone, Debug, PartialEq)]
pub struct Lack {
    said: String,
    /// The voice whose origin the user has to tell first.
    unknown: Option<String>,
}

impl From<String> for Lack {
    fn from(said: String) -> Lack {
        Lack { said, unknown: None }
    }
}

/// Else why no job at all can go to the cloud.
pub fn check_mode(s: &AppState) -> Result<(), String> {
    if usable(s) { Ok(()) } else { Err(t("cloud.commercial_only")) }
}

/// Else why the cloud may not read with this model.
pub fn check_model(s: &AppState, model: &str) -> Result<(), String> {
    if may_make(s, model) { Ok(()) } else { Err(t("cloud.no_model")) }
}

/// Else why this voice cannot be sent yet. Only a running engine takes the answer about its origin.
pub fn check_origin(s: &AppState, voice: &str) -> Result<(), Lack> {
    if !license::origin_open(s, voice) {
        return Ok(());
    }
    if !run::is_ready(s) {
        return Err(engine_wait(s).into());
    }
    Err(Lack { said: t("cloud.origin_first"), unknown: Some(voice.to_owned()) })
}

/// Characters. One WAV holds 4 GiB, at the engine's 88,200 bytes a second 48,695 s: this many fit at 3 a second, slower
/// than any language at Speed 1.0. A longer text belongs in a book.
const LONGEST_SPEAK: u64 = 150_000;

/// Too much for one job at any price: `cloud.too_large` says so.
fn is_too_long(kind: Kind, parts: &[u64]) -> bool {
    let sum = || parts.iter().fold(0, |sum: u64, part| sum.saturating_add(*part));
    // The cloud makes one WAV of each part.
    kind == Kind::Speak && (sum() > LONGEST_SPEAK || parts.iter().any(|part| *part > longest_text("wav")))
}

/// Whether the cloud may read with this model at all; whether it does is in the prices.
fn may_make(s: &AppState, model: &str) -> bool {
    usable(s) && model != "auto" && license::personal_only(s, license::Item::Model(model)).is_none()
}

/// The speeds and prices for this job; empty when the cloud does not make it.
pub fn offers(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> Vec<Offer> {
    match &s.cloud.prices {
        Some(prices) if may_make(s, model) && row_of(s, kind, model).is_some() && !is_too_long(kind, parts) => {
            prices.offers(kind, model, parts)
        }
        _ => Vec::new(),
    }
}

/// The [`offers`] that the menu has: the slowest, and each that the cloud has the workers for and that [`saves`].
fn shown_offers(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> Vec<Offer> {
    let most = supply_of(s, model).map(|supply| supply.workers);
    let mut offers = offers(s, kind, model, parts);
    let slowest = offers.first().map(|offer| offer.tier);
    offers.retain(|offer| Some(offer.tier) == slowest || most.is_none_or(|most| u16::from(offer.workers) <= most));
    saves(s, kind, model, offers)
}

/// The offers that save enough time, no two of which say the same.
fn saves(s: &AppState, kind: Kind, model: &str, mut offers: Vec<Offer>) -> Vec<Offer> {
    let mut last: Option<(f32, Option<String>)> = None;
    offers.retain(|offer| {
        let [wait_s, start_s, work_s] = spans(s, kind, model, offer);
        let (time_s, said) = (wait_s + start_s + work_s, times_of(wait_s, start_s, work_s).0);
        let is_shown =
            last.as_ref().is_none_or(|(last_s, last_said)| time_s <= last_s * (1.0 - LEAST_GAIN) && said != *last_said);
        if is_shown {
            last = Some((time_s, said));
        }
        is_shown
    });
    offers
}

/// What the cloud can give a job with this model, by the last answer; `None` when that is not known.
fn supply_of(s: &AppState, model: &str) -> Option<Supply> {
    s.cloud.waits.as_ref()?.supply(model)
}

fn has_no_card(s: &AppState, model: &str) -> bool {
    supply_of(s, model).is_some_and(|supply| supply.workers == 0)
}

/// What the menu says of the graphics cards when there are none, or too few for all speeds.
fn shortage(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> Option<String> {
    let supply = supply_of(s, model)?;
    if supply.workers == 0 {
        let usual = supply.usual_s.and_then(|usual_s| about_time(usual_s as f32));
        return Some(usual.map_or_else(|| t("cloud.no_card"), |time| tf("cloud.no_card_usual", &[("time", &time)])));
    }
    let all = saves(s, kind, model, offers(s, kind, model, parts)).len();
    let is_short = shown_offers(s, kind, model, parts).len() < all;
    is_short.then(|| tn("cloud.few_cards", supply.workers.into(), &[]))
}

/// The prices of this kind for this model. One that few computers can run has only its own: a general row is for the
/// machines of the others.
fn row_of<'a>(s: &'a AppState, kind: Kind, model: &str) -> Option<&'a Price> {
    let row = s.cloud.prices.as_ref()?.row(kind, model)?;
    (row.model == model || !voicemodels::is_special(s, model)).then_some(row)
}

/// The cloud has a price for this model.
pub(super) fn sells(s: &AppState, kind: Kind, model: &str) -> bool {
    let has_row = || {
        let prices = s.cloud.prices.as_ref()?;
        row_of(s, kind, model).filter(|row| prices.is_whole(row))
    };
    may_make(s, model) && has_row().is_some()
}

/// Credits for ten minutes of speech, to set the models in order by.
pub(super) fn cost(s: &AppState, kind: Kind, model: &str) -> u64 {
    row_of(s, kind, model).map_or(0, |row| {
        let per_million = row.per_million.first().copied().unwrap_or(0);
        u64::from(row.base(0)) + u64::from(per_million) * 10_000 / 1_000_000
    })
}

/// What the parts cost with this model, at the speed that is chosen by itself; without them, the least of any text.
pub(super) fn price_of(s: &AppState, kind: Kind, model: &str, parts: Option<&[u64]>) -> Option<String> {
    let least = [row_of(s, kind, model)?.min_units];
    let offer = best_offer(s, &shown_offers(s, kind, model, parts.unwrap_or(&least)))?;
    let said = credits(offer.credits.into());
    Some(if parts.is_some() { said } else { tf("cloud.from", &[("credits", &said)]) })
}

/// As [`sells`], and also while the prices are not known.
pub(super) fn may_sell(s: &AppState, kind: Kind, model: &str) -> bool {
    sells(s, kind, model) || s.cloud.prices.is_none() && may_make(s, model) && voicemodels::makes(s, kind, model)
}

/// What a model that [`sells`] refuses says of the cloud; `None` in a build without it.
pub(super) fn why_not_sold(s: &AppState) -> Option<String> {
    if !s.cloud.open || crate::flavor::APP_STORE {
        None
    } else if license::id(s).is_none() {
        Some(t("speak.model_license"))
    } else if !usable(s) {
        Some(t("cloud.commercial_only"))
    } else if s.cloud.prices.is_none() {
        unpriced(s)
    } else {
        Some(t("cloud.no_offer"))
    }
}

/// The fastest speed that costs at most a quarter more than the cheapest and that the balance covers.
fn best_offer(s: &AppState, offers: &[Offer]) -> Option<Offer> {
    let least = offers.iter().map(|offer| u64::from(offer.credits)).min()?;
    let is_fair = |offer: &&Offer| u64::from(offer.credits) * 4 <= least * 5 && cannot_pay(s, offer).is_none();
    offers.iter().rfind(is_fair).or(offers.first()).cloned()
}

/// What to say of a text where starting the machines is more than half of its price at this speed.
fn too_short(s: &AppState, kind: Kind, model: &str, tier: u8, parts: &[u64], speech_s: f32) -> Option<String> {
    let row = row_of(s, kind, model).filter(|_| matches!(kind, Kind::Speak | Kind::Book))?;
    let start = u64::from(row.base(tier.into()));
    let per_million = u64::from(*row.per_million.get(usize::from(tier))?);
    let enough = (start * 1_000_000).checked_div(per_million)?;
    let units = parts.iter().fold(0, |sum: u64, part| sum.saturating_add(*part));
    let minutes = (speech_s * enough as f32 / units.max(1) as f32 / 60.0).ceil();
    let said =
        || tf("cloud.short_dear", &[("start", &credits(start)), ("time", &super::book::fmt_len(minutes * 60.0))]);
    (units < enough).then(said)
}

/// Starting the machines is more than half of what a text costs at one of its speeds.
fn longer_is_cheaper(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> bool {
    let Some(row) = row_of(s, kind, model).filter(|_| matches!(kind, Kind::Speak | Kind::Book)) else { return false };
    offers(s, kind, model, parts).iter().any(|offer| row.base(offer.tier.into()).saturating_mul(2) > offer.credits)
}

/// Why a book has fewer speeds than the price list, where more chapters would bring one that the menu shows.
pub(super) fn few_chapters(s: &AppState, draft: &pack::Draft) -> Option<String> {
    let params = &draft.recipe.params;
    let is_whole = params["m4b"] == true || pack::has_character_voices(params);
    if draft.recipe.kind != Kind::Book || is_whole || draft.is_rest {
        return None;
    }
    let row = row_of(s, Kind::Book, &draft.model)?;
    let workers = s.cloud.prices.as_ref()?.workers.iter().take(TIERS);
    let mut speeds: Vec<_> = workers.clone().enumerate().map(|(tier, workers)| (*workers, row.cards(tier))).collect();
    speeds.dedup();
    let chapters = draft.parts.len() as u64;
    let offered = offers(s, Kind::Book, &draft.model, &draft.parts).len();
    let shown = |parts: &[u64]| shown_offers(s, Kind::Book, &draft.model, parts).into_iter().map(|offer| offer.tier);
    let now: Vec<u8> = shown(&draft.parts).collect();
    let units: u64 = draft.parts.iter().sum();
    let brings = |n: u64| shown(&vec![units.div_ceil(n); n as usize]).any(|tier| !now.contains(&tier));
    let is_worth = || workers.map(|n| u64::from(*n)).any(|n| n > chapters && brings(n));
    ((1..speeds.len()).contains(&offered) && is_worth()).then(|| tn("cloud.few_chapters", chapters, &[]))
}

/// Adds a cloud item for this draft at this tier and starts packing it. `None` when the cloud is not usable or does
/// not make such a draft.
fn add(s: &mut AppState, new: queue::New, draft: pack::Draft, offer: &Offer) -> Option<u64> {
    let away = Away { chapters: chapters_of(&new.text, &draft), ..away_for(s, &draft, offer)? };
    let id = queue::add(s, queue::New { away: Some(away), ..new });
    if !s.relocate.busy() {
        run::begin_packing(s, id, draft);
    }
    Some(id)
}

/// [`add`] for the row `id` of this computer, which is the cloud item then.
fn add_row(s: &mut AppState, id: u64, draft: pack::Draft, offer: &Offer) -> Option<u64> {
    let item = s.queue.get(id).filter(|item| queue::to_cloud::may_go(item))?;
    let sent = queue::to_cloud::sent(s, item, &draft)?;
    let away = Away { chapters: chapters_of(&item.text, &draft), ..away_for(s, &draft, offer)? };
    s.queue.goes_to_cloud(id, sent, away);
    if !s.relocate.busy() {
        run::begin_packing(s, id, draft);
    }
    Some(id)
}

fn chapters_of(title: &str, draft: &pack::Draft) -> Option<Chapters> {
    let texts = draft.recipe.params["chapters"].as_array().filter(|_| draft.recipe.kind == Kind::Book)?;
    let texts = texts.iter().map(|chapter| chapter["text"].as_str().unwrap_or_default());
    Some(Chapters { key: super::book::book_key(title, texts), ..Chapters::default() })
}

fn away_for(s: &AppState, draft: &pack::Draft, offer: &Offer) -> Option<Away> {
    let rev = s.cloud.prices.as_ref().filter(|_| usable(s))?.rev;
    run::draft_fits(draft).then(|| Away {
        reference: uuid::Uuid::new_v4().to_string(),
        job: None,
        tier: offer.tier,
        credits: offer.credits,
        returned: 0,
        phase: Phase::Packing,
        pct: 0.0,
        about_s: None,
        seq: 0,
        have: Vec::new(),
        cut: vec![],
        sizes: Default::default(),
        held: None,
        model: draft.model.clone(),
        rev,
        parts: draft.parts.len() as u32,
        license: license::id(s).map(str::to_owned),
        canceling: false,
        fault: None,
        unreported: false,
        chapters: None,
        checked: false,
        starting: false,
        was: None,
        normox: None,
    })
}

/// Whether the chapters of the ended book that did not come can be sent alone.
pub fn has_rest(s: &AppState, item: &queue::Item) -> bool {
    keeps_rest(s, item) && !is_untold(s, item)
}

/// The rest of the ended book can be sent once the server knows that the others are here.
pub fn rest_waits(s: &AppState, item: &queue::Item) -> bool {
    keeps_rest(s, item) && is_untold(s, item)
}

fn keeps_rest(s: &AppState, item: &queue::Item) -> bool {
    let has_ended = matches!(item.status, Status::Failed | Status::Stopped);
    usable(s) && has_ended && run::keeps_rest(item)
}

/// The job's name goes with the next one.
fn is_untold(s: &AppState, item: &queue::Item) -> bool {
    item.away.as_ref().is_some_and(|away| away.unreported && !run::is_of_another_license(s, away))
}

/// What is left of the ended book `id`.
pub fn rest(s: &AppState, id: u64) -> Option<pack::Draft> {
    let left = &s.queue.get(id)?.away.as_ref()?.chapters.as_ref()?.left;
    let draft = pack::rest(&away::folder(s, id)?, left);
    draft.inspect_err(|e| eprintln!("mimvox: the rest of a book cannot be read: {e}")).ok()
}

/// Why it cannot be sent now, at any price.
pub fn no_rest(s: &AppState, id: u64) -> Option<String> {
    run::no_rest(s, id)
}

/// Sends what is left of the ended book `id`, which is a running item again.
fn add_rest(s: &mut AppState, id: u64, draft: pack::Draft, offer: &Offer) -> Option<u64> {
    let item = s.queue.get(id).filter(|item| has_rest(s, item))?;
    let chapters = item.away.as_ref()?.chapters.clone();
    let away = Away { chapters, normox: Some(draft.has_normox()), ..away_for(s, &draft, offer)? };
    s.cloud.desk.forget(id);
    s.queue.goes_again(id, away);
    run::begin_packing(s, id, draft);
    Some(id)
}

/// This computer, which takes the time `here`, or cannot make it at all.
fn here_row(here: Option<String>, off: Option<String>) -> choose::Row {
    let is_on = off.is_none();
    choose::Row {
        place: Where::Here,
        title: t("away.here"),
        time: here.filter(|_| is_on).map(about),
        split: Vec::new(),
        cost: is_on.then(|| t("away.free")),
        off,
    }
}

fn offer_rows(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> Vec<choose::Row> {
    let is_unknown = supply_of(s, model) == Some(Supply { workers: 0, usual_s: None });
    let after_start = |time: String| tf("cloud.after_start", &[("time", &time)]);
    let row = |(at, offer): (usize, Offer)| {
        let [wait_s, start_s, work_s] = spans(s, kind, model, &offer);
        let (time, split) = times_of(wait_s, start_s, work_s);
        choose::Row {
            place: Where::Cloud { tier: offer.tier },
            title: speed_name(at),
            time: if is_unknown { time.map(after_start) } else { time },
            split,
            cost: Some(credits(offer.credits.into())),
            off: cannot_pay(s, &offer),
        }
    };
    shown_offers(s, kind, model, parts).into_iter().enumerate().map(row).collect()
}

/// Seconds of the wait, the start and the work.
fn spans(s: &AppState, kind: Kind, model: &str, offer: &Offer) -> [f32; 3] {
    let start_s = row_of(s, kind, model).map_or(0.0, |row| row.start_s).min(offer.about_s);
    [wait_of(s, model, offer.tier), start_s, offer.about_s - start_s]
}

/// The speeds while the cloud does not take the job.
fn grayed_rows(s: &AppState) -> Vec<choose::Row> {
    let tiers = s.cloud.prices.as_ref().map_or(TIERS, |prices| prices.workers.len().min(TIERS));
    let row = |at| choose::Row {
        place: Where::Cloud { tier: at as u8 },
        title: speed_name(at),
        time: None,
        split: Vec::new(),
        cost: None,
        off: None,
    };
    (0..tiers).map(row).collect()
}

/// By the place among the speeds that are shown.
fn speed_name(at: usize) -> String {
    match at {
        0 => t("cloud.tier_0"),
        1 => t("cloud.tier_1"),
        _ => t("cloud.tier_2"),
    }
}

fn about(time: String) -> String {
    tf("cloud.about", &[("time", &time)])
}

fn about_time(seconds: f32) -> Option<String> {
    if seconds > DAY_S { Some(t("cloud.over_a_day")) } else { time_of(seconds).map(about) }
}

fn time_of(seconds: f32) -> Option<String> {
    speed::time_for(&[(Some(speed::Rate::Measured(1.0)), seconds)])
}

/// Seconds until a machine of this speed is free, or the usual wait while none can start; 0 when the server tells no
/// wait worth saying.
fn wait_of(s: &AppState, model: &str, tier: u8) -> f32 {
    if let Some(Supply { workers: 0, usual_s }) = supply_of(s, model) {
        return usual_s.unwrap_or(0) as f32;
    }
    let waits = s.cloud.waits.as_ref().map_or(&[][..], |balance| balance.waits(model));
    let told = waits.get(usize::from(tier)).filter(|wait_s| **wait_s >= LEAST_WAIT_S);
    told.map_or(0.0, |wait_s| *wait_s as f32)
}

/// The total and its parts. It is the sum of the parts as they are read: a user adds them up.
fn times_of(wait_s: f32, start_s: f32, work_s: f32) -> (Option<String>, Vec<choose::Part>) {
    let [wait_s, start_s, work_s] = [wait_s, start_s, work_s].map(speed::as_read);
    let said = |seconds: f32| if seconds > DAY_S { Some(t("cloud.over_a_day")) } else { time_of(seconds) };
    let part = |glyph, seconds: f32, words: fn(&str) -> String| {
        let time = said(seconds).filter(|_| seconds > 0.0)?;
        Some(choose::Part { glyph, said: words(&time) })
    };
    let parts = [
        part(&icons::HOURGLASS, wait_s, |time| tf("cloud.time_wait", &[("time", &time)])),
        part(&icons::POWER, start_s, |time| tf("cloud.time_start", &[("time", &time)])),
        part(&icons::SPARKLE, work_s, |time| tf("cloud.time_work", &[("time", &time)])),
    ];
    let parts: Vec<_> = parts.into_iter().flatten().collect();
    (about_time(wait_s + start_s + work_s), if parts.len() > 1 { parts } else { Vec::new() })
}

/// What an item says while no worker has begun its job, with what is known of the wait now.
pub fn waiting(s: &AppState, item: &queue::Item) -> String {
    let known = s.cloud.desk.seen(item);
    let left = known.and_then(|known| known.ahead.as_ref()).map(|ahead| ahead.left(shell::clock_now(s)));
    let left = left.filter(|left| *left >= LEAST_WAIT_S.into()).and_then(|left| about_time(left as f32));
    let of_shortage = |supply: Supply| {
        let time = about_time(supply.usual_s? as f32)?;
        Some(tf("cloud.usually", &[("time", &time)]))
    };
    let supply = known.and_then(|known| known.supply).filter(|supply| supply.workers == 0);
    let wait = left.or_else(|| supply.and_then(of_shortage));
    // In a state of a newer server the work may have begun.
    let has_begun = known.is_some_and(|known| known.state == Some(State::Unknown));
    let held = item.away.as_ref().filter(|_| !has_begun).map(|away| {
        let n = away.credits.into();
        tn("cloud.held", n, &[("n", &grouped(n))])
    });
    let parts = std::iter::once(t("cloud.waiting")).chain(wait).chain(held);
    parts.collect::<Vec<_>>().join(" · ")
}

fn credits(n: u64) -> String {
    tn("cloud.credits", n, &[("n", &grouped(n))])
}

/// `None` also while the balance is not known: the server has the last word.
fn cannot_pay(s: &AppState, offer: &Offer) -> Option<String> {
    let balance = s.cloud.balance.filter(|balance| *balance < offer.credits.into())?;
    Some(texts::refused(&Refused::NoCredits { balance }))
}

/// True once the user agreed to this version of the kind's text; else it opens the dialog, which names the `credits`
/// and whose Yes runs `then`, and returns false. Without prices it asks for them and opens nothing.
fn agreed(s: &mut AppState, kind: Kind, credits: u32, then: impl FnOnce(&mut AppState) + 'static) -> bool {
    if !usable(s) {
        return false;
    }
    let Some(prices) = &s.cloud.prices else {
        refresh(s);
        return false;
    };
    let (version, days) = (prices.consent, prices.keep_days);
    if s.settings.agreed_to(kind) == Some(version) {
        return true;
    }
    s.cloud.question =
        Some(Question { kind, version, days, credits, then: Box::new(then), asked_at: shell::clock_now(s) });
    false
}

fn answer(s: &mut AppState, yes: bool) {
    if s.cloud.question.as_ref().is_some_and(|question| choose::is_too_soon(s, question.asked_at)) {
        return;
    }
    let Some(question) = s.cloud.question.take().filter(|_| yes) else { return };
    settings::agree_to_cloud(s, question.kind, question.version);
    (question.then)(s);
}

/// As after a question that the user had time to read.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_yes(s: &mut AppState) {
    s.shell.now += 2.0;
    answer(s, true);
}

pub(super) fn is_asking(s: &AppState) -> bool {
    s.cloud.question.is_some()
}

fn consent_text(kind: Kind, days: u8) -> String {
    let days = tn("cloud.consent_days", days.into(), &[]);
    let days: [(&str, &dyn std::fmt::Display); 1] = [("days", &days)];
    match kind {
        Kind::Speak => tf("cloud.consent_text", &days),
        Kind::Book => tf("cloud.consent_text_book", &days),
        Kind::Dub => tf("cloud.consent_text_dub", &days),
        Kind::Train => tf("cloud.consent_text_train", &days),
    }
}

pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    let question = s.cloud.question.as_ref().filter(|_| usable(s))?;
    let button = |label: String, key: &str| Button::new(label).key(key);
    let buttons = row()
        .w_full()
        .gap(8.0)
        .pt(4.0)
        .justify_end()
        .child(button(t("cloud.consent_no"), "cloud-consent-no").on_press(|s| answer(s, false)).build(p))
        .child(button(t("cloud.consent_yes"), "cloud-consent-yes").primary().on_press(|s| answer(s, true)).build(p));
    let said = consent_text(question.kind, question.days);
    let card = license::dialog_card(p, t("cloud.consent_title"), |s: &mut AppState| answer(s, false))
        .key("cloud-consent")
        .child(text(said).font(ty::BODY).color(p.text_dim).wrap())
        .child(with_coin(text(credits(question.credits.into())).font(ty::LABEL), 14.0, p.text))
        .child(buttons);
    Some(license::dialog_layer(card).key("cloud-consent-layer"))
}

/// Stops what is sent or fetched for the item and asks the server to cancel its job. The item ends once the server has
/// taken that; until then `Away::canceling` is set.
pub fn cancel(s: &mut AppState, id: u64) {
    run::cancel(s, id);
}

/// Whether Cancel can still do something for the item: not once its job is known to be done, and so paid for.
pub fn cancellable(s: &AppState, id: u64) -> bool {
    let is_open = |item: &&queue::Item| {
        item.made_elsewhere() && item.away.as_ref().is_some_and(|away| away.phase != Phase::Joining)
    };
    let Some(item) = s.queue.get(id).filter(is_open).filter(|item| !run::is_stranded(s, item)) else { return false };
    let is_open = |known: &desk::Known| {
        known.over.is_none() && known.gone.is_none() && known.state != Some(State::Done) && !known.has_ended
    };
    s.cloud.desk.seen(item).is_none_or(is_open)
}

/// Removes an item whose join is held, with its parts, a held result that only this computer has, or a book whose last
/// chapters cannot be had now.
pub fn discard(s: &mut AppState, id: u64) {
    run::discard(s, id);
}

pub fn can_discard(s: &AppState, id: u64) -> bool {
    if s.queue.get(id).is_some_and(|item| item.made_elsewhere() && item.kind == queue::Kind::Book) {
        return s.queue.get(id).is_some_and(|item| book::is_stuck(s, item));
    }
    let is_held =
        |item: &&queue::Item| item.made_elsewhere() && item.away.as_ref().is_some_and(|away| away.held.is_some());
    let Some(item) = s.queue.get(id).filter(is_held) else { return false };
    let is_joining = item.away.as_ref().is_some_and(|away| away.phase == Phase::Joining);
    let known = s.cloud.desk.seen(item);
    let is_last_copy = known.is_some_and(|known| known.gone.is_some() || known.over.is_some());
    (is_joining || is_last_copy) && !s.cloud.desk.is_converting(id)
}

/// Makes a voice of a finished training's model. The engine cannot put it into the voice it was trained for.
pub fn add_voice(s: &mut AppState, id: u64) {
    model::add_voice(s, id);
}

/// Why no voice can be made of a trained model now.
pub fn cannot_add_voice(s: &AppState) -> Option<String> {
    if s.relocate.busy() {
        return Some(t("data.moving"));
    }
    (!run::is_ready(s)).then(|| run::engine_wait(s))
}

/// Lets the user save a finished training's model as a voice file.
pub fn save_voice(s: &mut AppState, id: u64) {
    model::save_voice(s, id);
}

/// The engine makes a voice of this item's model.
pub fn is_adding(s: &AppState, id: u64) -> bool {
    s.cloud.desk.adding.iter().any(|one| one.id == id)
}

pub(super) fn is_adding_any(s: &AppState) -> bool {
    !s.cloud.desk.adding.is_empty()
}

/// When something is asked again though nothing happens.
pub fn due(s: &AppState) -> Option<f64> {
    let line = s.cloud.desk.due(shell::clock_now(s)).filter(|_| is_reached(s));
    begun::due(s).into_iter().chain(line).chain(asks_at(s)).min_by(f64::total_cmp)
}

/// When the balance and the prices are asked for again, for what the user looks at.
fn asks_at(s: &AppState) -> Option<f64> {
    s.cloud.old_at.filter(|_| usable(s) && !s.cloud.asking && is_watched(s))
}

fn is_watched(s: &AppState) -> bool {
    #[cfg(all(test, not(feature = "appstore")))]
    if s.cloud.screen.is_watched() {
        return true;
    }
    match s.screen {
        Screen::Speak if s.book.shown => s.book.chooser.is_watched(),
        Screen::Speak => s.speak.chooser.is_watched(),
        Screen::Redub => s.redub.chooser.is_watched(),
        Screen::Train => s.train.chooser.is_watched(),
        Screen::Queue => s.queue.chooser.is_watched(),
        Screen::Onboarding | Screen::Voices | Screen::Record | Screen::Design | Screen::Receiver => false,
    }
}

/// Follows every unfinished cloud item: starts what waits for the engine, and one held request if none runs.
pub fn settle(s: &mut AppState) {
    if !usable(s) {
        s.cloud.question = None;
    }
    if asks_at(s).is_some_and(|at| at <= shell::clock_now(s)) {
        ask_server(s, true);
    }
    follow_items(s);
    begun::make_files(s);
    let open: Vec<queue::Item> = if is_reached(s) { s.queue.away_open().cloned().collect() } else { Vec::new() };
    let moves = open.iter().any(|item| run::is_moving(s, item));
    s.shell.work.away(moves);
}

fn follow_items(s: &mut AppState) {
    if !is_reached(s) {
        return;
    }
    let is_unreported = |i: &queue::Item| i.away.as_ref().is_some_and(|away| away.unreported);
    let is_open = |i: &queue::Item| i.status == Status::Running && i.away.is_some();
    let items: Vec<u64> = s.queue.items.iter().filter(|i| is_open(i) || is_unreported(i)).map(|i| i.id).collect();
    s.cloud.desk.keep(&s.shell.data_dir, &items);
    if items.is_empty() || license::reading(s) || !has_data(s) {
        return;
    }
    if s.relocate.busy() {
        s.cloud.desk.stop_steps();
    }
    for id in items {
        run::step(s, id);
        run::says_silence(s, id);
    }
    follow::wait(s);
    queue::save(s);
}

/// A thread sends, fetches, joins or places a file of an item, or the engine converts one.
pub(super) fn is_at_files(s: &AppState) -> bool {
    s.cloud.desk.is_at_files()
}

/// Whether requests may leave this app at all: jobs that were taken are followed in Personal mode too.
fn is_reached(s: &AppState) -> bool {
    #[cfg(test)]
    let runs = !s.shell.scripted() || s.cloud.desk.due.is_some();
    #[cfg(not(test))]
    let runs = !s.shell.scripted();
    runs && s.cloud.open && !crate::flavor::APP_STORE
}

fn has_data(s: &AppState) -> bool {
    #[cfg(test)]
    if s.away.root.is_some() {
        return true;
    }
    s.queue.is_of(&s.shell.data_dir)
}

/// The engine writes a cloud result in the format that was asked for.
pub(super) fn is_converting(s: &AppState) -> bool {
    !s.cloud.desk.converting.is_empty()
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    join::on_engine(s, msg);
    model::on_engine(s, msg);
    begun::on_engine(s, msg);
    let before = pack::running(s);
    for (id, exported) in pack::on_engine(s, msg) {
        match exported {
            Ok(exported) => run::pack(s, id, exported),
            Err(why) => run::packed(s, id, Err(why)),
        }
    }
    // An export that ended after its item did has made the item's folder again.
    for id in before {
        if !pack::is_running(s, id) && !s.queue.away_open().any(|item| item.id == id) {
            run::clear(s, id, away::Why::Unused);
        }
    }
}

/// What stands in place of offers for this job.
fn note(s: &AppState, kind: Kind, model: &str, parts: &[u64]) -> Option<String> {
    if is_too_long(kind, parts) {
        return Some(t("cloud.too_large"));
    }
    if s.cloud.prices.is_some() {
        return offers(s, kind, model, parts).is_empty().then(|| t("cloud.no_offer"));
    }
    unpriced(s)
}

/// Why there are no prices, unless the line of the balance says it.
fn unpriced(s: &AppState) -> Option<String> {
    match &s.cloud.pricing {
        Pricing::NotAsked => None,
        Pricing::Asked => Some(t("cloud.loading")),
        Pricing::Failed(why) => s.cloud.said.is_none().then(|| why.get()),
    }
}

fn unpriced_for(why: &Refused) -> Pricing {
    Pricing::Failed(match why {
        Refused::Closed => Said::key("cloud.closed"),
        _ => Said::key("cloud.balance_held"),
    })
}

/// Asks for the prices and the balance, off the UI thread. Nothing in a scripted run.
pub fn refresh(s: &mut AppState) {
    ask_server(s, false);
}

fn ask_server(s: &mut AppState, is_quiet: bool) {
    if !usable(s) {
        return;
    }
    if s.cloud.asking {
        s.cloud.is_quiet &= is_quiet;
        return;
    }
    s.cloud.is_quiet = is_quiet;
    s.cloud.old_at = Some(shell::clock_now(s) + OLD_S);
    #[cfg(test)]
    {
        s.cloud.asked += 1;
    }
    if s.shell.scripted() {
        return;
    }
    let Some(link) = license::link(s) else {
        s.cloud.balance = None;
        s.cloud.pricing = Pricing::Failed(Said::key("cloud.no_license"));
        return;
    };
    now_asking(s);
    let turn = s.cloud.turn;
    std::thread::spawn(move || {
        let Some((id, proof)) = client::proof(&link.store()) else {
            link.post(move |s| no_proof(s, turn));
            return;
        };
        wire::ask_all(&link.server, &proof, |news| {
            let id = id.clone();
            link.post(move |s| told(s, turn, &id, news));
        });
    });
}

/// [`refresh`] while the prices are not known.
pub(super) fn ask_prices(s: &mut AppState) {
    if s.cloud.prices.is_none() {
        refresh(s);
    }
}

fn now_asking(s: &mut AppState) {
    (s.cloud.asking, s.cloud.said, s.cloud.pricing) = (true, None, Pricing::Asked);
}

/// [`refresh`] after a job's answer: a question that is under way may bring what was before.
fn ask_again(s: &mut AppState) {
    next_turn(s);
    ask_server(s, true);
}

fn ask_prices_again(s: &mut AppState) {
    s.cloud.prices = None;
    ask_again(s);
}

fn no_proof(s: &mut AppState, turn: u64) {
    if s.cloud.turn == turn {
        forget(s);
        s.cloud.pricing = Pricing::Failed(Said::key("cloud.no_license"));
    }
}

/// `turn` is the one the question was asked in, `id` the license whose file was its proof.
pub(super) fn told(s: &mut AppState, turn: u64, id: &str, news: News) {
    let balance = match news {
        News::Prices(Ok(prices)) => {
            if s.cloud.turn == turn {
                s.cloud.prices = Some(prices);
                s.cloud.pricing = Pricing::NotAsked;
            }
            return;
        }
        News::Prices(Err(why)) => {
            eprintln!("mimvox: the cloud gave no prices: {why:?}");
            if s.cloud.turn == turn {
                s.cloud.pricing = unpriced_for(&why);
            }
            return;
        }
        News::Balance(balance) => balance,
    };
    if s.cloud.turn != turn {
        return;
    }
    s.cloud.asking = false;
    s.cloud.old_at = Some(shell::clock_now(s) + if balance.is_ok() { OLD_S } else { desk::LATER });
    // `ask_all` does not ask such a server for the prices.
    if let Err(why @ (Refused::Unreachable(_) | Refused::Busy)) = &balance
        && matches!(s.cloud.pricing, Pricing::Asked)
    {
        s.cloud.pricing = unpriced_for(why);
    }
    // A new license's file is saved before a running job lets the app go over to it.
    if license::id(s) != Some(id) {
        return;
    }
    let refused = match balance {
        Ok(balance) => {
            let credits = balance.credits;
            s.cloud.waits = Some(balance);
            return took(s, credits);
        }
        Err(why) => why,
    };
    eprintln!("mimvox: the cloud gave no balance: {refused:?}");
    if refused == Refused::Revoked {
        // The license server's signed receipt ends Commercial mode, not this answer.
        license::ask(s);
    }
    s.cloud.waits = None;
    if s.cloud.is_quiet && s.cloud.balance.is_some() {
        return;
    }
    s.cloud.balance = None;
    s.cloud.said = match refused {
        Refused::NotActive => Some(Said::key("cloud.not_active")),
        // Commercial mode is still on: the banner says that the license has ended once the check has ended the mode.
        Refused::Revoked | Refused::NotALicense => Some(Said::key("license.not_accepted")),
        Refused::Closed => Some(Said::key("cloud.closed")),
        Refused::Busy => Some(Said::key("cloud.balance_busy")),
        _ => Some(Said::key("cloud.balance_held")),
    };
}

pub fn took(s: &mut AppState, balance: i64) {
    s.cloud.balance = Some(balance);
    s.cloud.said = None;
}

/// The balance belongs to the license, and to the data folder it is in.
pub(super) fn forget(s: &mut AppState) {
    (s.cloud.balance, s.cloud.waits) = (None, None);
    next_turn(s);
}

fn next_turn(s: &mut AppState) {
    s.cloud.turn += 1;
    (s.cloud.asking, s.cloud.said, s.cloud.pricing) = (false, None, Pricing::NotAsked);
}

/// Commercial mode came on, or the license was confirmed for this computer: an earlier refusal may no longer hold.
pub(super) fn confirmed(s: &mut AppState) {
    forget(s);
    refresh(s);
}

fn page(server: &str, label: &str) -> String {
    format!("{}/credits/{label}", server.trim_end_matches('/'))
}

fn shop(s: &AppState) -> Option<String> {
    let label = license::label(s).filter(|_| usable(s))?;
    Some(page(license::server(s), &label))
}

pub fn buy(s: &mut AppState, tx: &mut Tx) {
    if let Some(url) = shop(s) {
        let _ = tx.open_url(&url);
    }
}

/// What the last question came to, else the balance; `None` before the first answer.
pub(super) fn words(s: &AppState) -> Option<String> {
    if let Some(said) = &s.cloud.said {
        return Some(said.get());
    }
    let balance = s.cloud.balance?;
    let (n, shown) = (balance.unsigned_abs(), grouped(balance.unsigned_abs()));
    let n_shown: [(&str, &dyn std::fmt::Display); 1] = [("n", &shown)];
    Some(if balance < 0 { tn("cloud.debt", n, &n_shown) } else { credits(n) })
}

/// [`words`], or why there are none: nothing is asked in Personal mode.
fn words_or_mode(s: &AppState) -> Option<String> {
    if s.cloud.balance.is_none() && !usable(s) { Some(t("cloud.balance_personal")) } else { words(s) }
}

/// What the tag with the credits shows, `None` when there is no tag: the balance, if it is known, and its words.
pub fn credits_tag(s: &AppState) -> Option<(Option<i64>, String)> {
    let unknown = || if s.cloud.asking { t("cloud.loading") } else { t("cloud.balance_unknown") };
    let said = || words_or_mode(s).or_else(|| unpriced(s)).unwrap_or_else(unknown);
    has_tag(s).then(|| (s.cloud.balance, said()))
}

pub fn has_tag(s: &AppState) -> bool {
    // Nothing is asked in Personal mode, so there may never be a number to show.
    let has_words = s.cloud.balance.is_some() || usable(s);
    is_shown(s) && has_words && s.screen != Screen::Receiver
}

/// `None` while the balance is not known: the tag is the coin alone.
fn tag_number(balance: Option<i64>) -> Option<String> {
    balance.map(|n| format!("{}{}", if n < 0 { "\u{2212}" } else { "" }, grouped(n.unsigned_abs())))
}

/// How wide [`tag`] is, with its number or without it, `None` when there is none.
pub fn tag_width(s: &AppState, numbered: bool) -> Option<f32> {
    let number = tag_number(s.cloud.balance).filter(|_| numbered);
    let number = number.map(|n| 5.0 + rune::text::measure(&n, &[], ty::CAPTION, None).0.ceil() + 8.0);
    has_tag(s).then(|| 6.0 + 14.0 + number.unwrap_or(6.0))
}

/// The credits in the button of Commercial mode: a press opens them.
pub fn tag(s: &AppState, p: Palette, numbered: bool) -> Option<El> {
    let (balance, said) = credits_tag(s)?;
    let number = tag_number(balance).filter(|_| numbered);
    let number = number.map(|n| text(n).font(ty::CAPTION).color(p.warn).offset(0.0, -0.5).ml(5.0).a11y_hidden());
    let tag = row()
        .key("credits-tag")
        .role("button")
        .label(said.clone())
        .size(tag_width(s, numbered)?, 20.0)
        .pl(6.0)
        .center_y()
        .radius(10.0)
        .fill(rune::oklcha(0.335, 0.018, 95.0, 1.0))
        .border(1.0, p.warn.alpha(0.4))
        .child(icon_el(&icons::COIN, 14.0, p.warn).a11y_hidden())
        .children(number);
    let tag = tag.hover(p.glass_hover).press(p.glass_press).focusable(true).motion(motion::UI).help(said);
    Some(tag.on_press_tx(settings::open_credits))
}

pub fn balance_line(s: &AppState, p: Palette) -> El {
    let is_usable = usable(s);
    let fine = (!is_usable || s.cloud.said.is_none()) && s.cloud.balance.is_none_or(|n| n >= 0);
    let words = words_or_mode(s).map(|said| {
        let said = text(said).role("status").font(ty::LABEL).min_w(0.0).wrap();
        if fine { with_coin(said.grow(1.0), 14.0, p.text).w_full() } else { said.color(p.warn) }
    });
    let again = || icon_button_if(p, "cloud-refresh", &icons::REFRESH, &t("cloud.refresh"), !s.cloud.asking, refresh);
    let more = || Button::new(t("cloud.buy")).small().icon(&icons::OPEN).key("cloud-buy").on_press_tx(buy).build(p);
    row()
        .key("cloud-balance")
        .w_full()
        .gap(8.0)
        .center_y()
        .child(el().grow(1.0).min_w(0.0).children(words))
        .children(is_usable.then(again))
        .children(is_usable.then(more))
}

pub(super) fn scene_balance(s: &mut AppState) {
    super::settings::scene_license(s);
    license::demo(s, true, true);
    s.cloud.open = true;
    s.cloud.balance = Some(5_300);
}

fn scene_tag(s: &mut AppState, credits: Option<i64>, commercial: bool) {
    speak::scene_models(s);
    license::demo(s, true, commercial);
    s.cloud.open = true;
    s.cloud.balance = credits;
}

fn scene_row(s: &mut AppState, id: u64, change: fn(&mut AppState)) {
    queue::view::scene_row(s, id, true, change);
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("credits-tag", |s| scene_tag(s, Some(12_345), true)),
        ("credits-tag-personal", |s| scene_tag(s, Some(12_345), false)),
        ("credits-tag-long", |s| scene_tag(s, Some(1_234_567), true)),
        ("credits-tag-unknown", |s| scene_tag(s, None, true)),
        ("speak-where-menu", speak::scene_where_menu),
        ("speak-where-sold", speak::scene_where_sold),
        ("speak-where-busy", speak::scene_where_busy),
        ("speak-where-small", |s| speak::scene_where_small(s, 60_000)),
        ("speak-where-small-short", |s| speak::scene_where_small(s, 3_000)),
        ("speak-small-menu", |s| speak::scene_small_menu(s, |_| ())),
        ("speak-small-menu-mode", |s| speak::scene_small_menu(s, |s| license::demo(s, true, false))),
        ("speak-small-menu-personal", |s| speak::scene_small_menu(s, license::demo_none)),
        ("speak-small-menu-closed", |s| speak::scene_small_menu(s, |s| s.cloud.open = false)),
        ("speak-small-chosen", speak::scene_small_chosen),
        ("book-where-small", super::book::scene_where_small),
        ("book-where-one-chapter", super::book::scene_where_one_chapter),
        ("queue-small-waits", |s| queue::view::scene_small_row(s, TEXT_ROW, false)),
        ("queue-small-menu", |s| queue::view::scene_small_row(s, TEXT_ROW, true)),
        ("speak-where-wait", scene_wait),
        ("speak-where-no-card", |s| scene_supply(s, 0, None)),
        ("speak-where-no-card-usual", |s| scene_supply(s, 0, Some(740))),
        ("speak-where-few-cards", |s| scene_supply(s, 3, None)),
        ("speak-no-card", |s| scene_no_card(s, speak::scene_where_menu)),
        ("speak-sent-waits", |s| speak::scene_sent(s, queue::Phase::Starting)),
        ("speak-sent-making", |s| speak::scene_sent(s, queue::Phase::Making)),
        ("speak-sent-failed", speak::scene_sent_failed),
        ("redub-sent-waits", |s| redub::scene_sent(s, queue::Phase::Starting)),
        ("redub-sent-making", |s| redub::scene_sent(s, queue::Phase::Making)),
        ("book-sent-waits", |s| super::book::scene_sent(s, queue::Phase::Starting)),
        ("book-no-card", |s| scene_no_card(s, super::book::scene_for_cloud)),
        ("book-no-card-begun", |s| scene_no_card(s, super::book::scene_begun_for_cloud)),
        ("speak-where-text-short", |s| {
            speak::scene_where_lacks(s, |s| s.speak.text.edit = TextEdit::new("Hello there."))
        }),
        ("speak-where-personal", |s| speak::scene_where_lacks(s, |s| license::demo(s, true, false))),
        ("speak-where-origin", |s| speak::scene_where_lacks(s, |s| s.shell.voices[0].origin_unknown = true)),
        ("speak-where-no-voice", |s| speak::scene_where_lacks(s, |s| s.shell.active_voice = None)),
        ("book-where-origin", super::book::scene_where_origin),
        ("redub-where-origin", redub::scene_where_origin),
        ("book-where-begun", super::book::scene_where_begun),
        ("book-where-begun-m4b", super::book::scene_where_begun_m4b),
        ("book-where-begun-runs", super::book::scene_where_begun_runs),
        ("book-cloud-reads", super::book::scene_cloud_reads),
        ("book-cloud-reads-m4b", super::book::scene_cloud_reads_m4b),
        ("book-cloud-done", super::book::scene_cloud_done),
        ("book-where-begun-left", super::book::scene_where_begun_left),
        ("book-cloud-reads-left", super::book::scene_cloud_reads_left),
        ("book-begun-left", super::book::scene_begun_left),
        ("book-begun-deselected", super::book::scene_begun_deselected),
        ("book-m4b-missing", super::book::scene_m4b_missing),
        ("book-where-finished", super::book::scene_where_finished),
        ("redub-where-review", redub::scene_where_review),
        ("redub-where-convert", redub::scene_where_convert),
        ("book-where-menu", super::book::scene_where_menu),
        ("book-where-short", super::book::scene_where_short),
        ("book-where-one-machine", |s| super::book::scene_where_one(s, false)),
        ("book-where-only-here", |s| super::book::scene_where_one(s, true)),
        ("book-where-again", super::book::scene_where_again),
        ("book-where-too-long", super::book::scene_where_too_long),
        ("queue-again-cloud", queue::view::scene_again_cloud),
        ("queue-where-text", |s| scene_row(s, TEXT_ROW, |_| ())),
        ("queue-where-book", |s| scene_row(s, BOOK_ROW, |_| ())),
        ("queue-where-failed", |s| scene_row(s, FAILED_ROW, |_| ())),
        ("queue-where-text-poor", |s| scene_row(s, TEXT_ROW, |s| s.cloud.balance = Some(300))),
        ("queue-where-book-poor", |s| scene_row(s, BOOK_ROW, |s| s.cloud.balance = Some(300))),
        ("queue-where-failed-poor", |s| scene_row(s, FAILED_ROW, |s| s.cloud.balance = Some(300))),
        ("queue-where-busy", |s| scene_row(s, TEXT_ROW, |s| demo_line(s, &[720, 60, 0]))),
        ("queue-where-personal", |s| scene_row(s, TEXT_ROW, |s| license::demo(s, true, false))),
        ("queue-where-origin", |s| scene_row(s, TEXT_ROW, |s| s.shell.voices[0].origin_unknown = true)),
        ("cloud-consent", |s| scene_consent(s, Kind::Speak)),
        ("cloud-consent-book", |s| scene_consent(s, Kind::Book)),
        ("cloud-consent-dub", |s| scene_consent(s, Kind::Dub)),
        ("cloud-consent-train", |s| scene_consent(s, Kind::Train)),
    ]
}

/// The two faster speeds have to wait, and the balance does not cover the last.
fn scene_wait(s: &mut AppState) {
    speak::scene_where_menu(s);
    demo_line(s, &[0, 120, 120]);
}

fn scene_supply(s: &mut AppState, workers: u16, usual_s: Option<u32>) {
    speak::scene_where_menu(s);
    demo_supply(s, Some(Supply { workers, usual_s }));
}

/// The bars while no menu is open.
fn scene_no_card(s: &mut AppState, scene: fn(&mut AppState)) {
    scene(s);
    demo_supply(s, Some(Supply { workers: 0, usual_s: None }));
    (s.speak.chooser.choosing, s.book.chooser.choosing) = (false, false);
}

fn scene_consent(s: &mut AppState, kind: Kind) {
    let credits = if kind == Kind::Dub {
        redub::scene_to_cloud(s);
        1_176
    } else {
        speak::scene_where_menu(s);
        s.speak.chooser.choosing = false;
        4_927
    };
    agreed(s, kind, credits, |_| {});
}

fn demo_price(row: serde_json::Value) -> Price {
    serde_json::from_value(row).expect("it has the fields of a price")
}

/// The cloud is open to those who have no license yet.
pub(super) fn demo_open(s: &mut AppState) {
    license::demo_none(s);
    s.cloud.open = true;
}

/// The cloud is open, with prices and a balance.
pub(super) fn demo(s: &mut AppState) {
    license::demo(s, true, true);
    s.cloud.open = true;
    s.cloud.balance = Some(5_300);
    let speak = demo_price(serde_json::json!({
        "kind": Kind::Speak, "model": "zonos", "unit": Unit::Chars, "per_million": [20_000, 40_000, 80_000],
        "min_units": 2_000, "max_units": 2_000_000, "secs_per_unit": 0.0032, "start_s": 120.0,
    }));
    let mut book = speak.clone();
    book.kind = Kind::Book;
    let mut dub = speak.clone();
    (dub.kind, dub.model) = (Kind::Dub, String::new());
    dub.unit = Unit::MediaSeconds;
    dub.per_million = vec![400_000, 600_000, 800_000];
    dub.min_units = 60;
    dub.max_units = 36_000;
    dub.secs_per_unit = 0.4;
    let small = demo_price(serde_json::json!({
        "kind": Kind::Speak, "model": "zonos_small", "unit": Unit::Chars, "per_million": [2_300, 4_600, 9_200],
        "base": [63, 189, 503], "min_units": 2_000, "max_units": 10_000_000, "secs_per_unit": 0.002, "start_s": 240.0,
    }));
    let mut small_book = small.clone();
    small_book.kind = Kind::Book;
    let rows = vec![speak, book, dub, small, small_book];
    s.cloud.prices =
        Some(Prices { rev: 1, workers: vec![1, 3, 8], starter: 300, keep_days: 7, consent: 1, rows, packs: vec![] });
}

/// The prices of revision 10 of the server's list: the tour in the docs shows them.
pub(super) fn demo_sold(s: &mut AppState) {
    let speak = demo_price(serde_json::json!({
        "kind": Kind::Speak, "model": "zonos", "unit": Unit::Chars, "per_million": [620, 930, 1_240],
        "base": [25, 50, 75], "min_units": 2_000, "max_units": 1_450_000, "secs_per_unit": 0.0085, "start_s": 330.0,
    }));
    if let Some(prices) = &mut s.cloud.prices {
        (prices.rev, prices.workers, prices.keep_days, prices.rows) = (10, vec![1, 2, 3], 1, vec![speak]);
    }
    s.cloud.balance = Some(1_300);
}

/// As when the job of a book has ended.
pub(super) fn demo_ended(s: &mut AppState, id: u64) {
    if let Some(known) = run::known(s, id) {
        known.has_ended = true;
    }
}

fn balance_of(credits: i64, wait_s: &[u32]) -> Balance {
    let (wait_of, supply_of) = Default::default();
    Balance { credits, wait_s: wait_s.to_vec(), wait_of, supply: None, supply_of }
}

/// As when the server said how long each speed waits for a machine.
fn demo_line(s: &mut AppState, wait_s: &[u32]) {
    s.cloud.waits = Some(balance_of(0, wait_s));
}

pub(super) fn demo_supply(s: &mut AppState, supply: Option<Supply>) {
    s.cloud.waits = Some(Balance { supply, ..balance_of(0, &[]) });
}

/// As when the server just said that the job waits so long.
pub(super) fn demo_waits(s: &mut AppState, id: u64, wait_s: u32) {
    let now = shell::clock_now(s);
    if let Some(known) = run::known(s, id) {
        known.ahead = Some(desk::Ahead::new(wait_s, now));
    }
}

pub(super) fn demo_no_card(s: &mut AppState, id: u64, usual_s: Option<u32>) {
    if let Some(known) = run::known(s, id) {
        known.supply = Some(Supply { workers: 0, usual_s });
    }
}

/// [`demo`] with a price for trainings.
pub(super) fn demo_training(s: &mut AppState) {
    demo(s);
    let row = demo_price(serde_json::json!({
        "kind": Kind::Train, "model": "", "unit": Unit::TrainSteps, "per_million": [150_000, 260_000, 450_000],
        "min_units": 1, "max_units": 1_000_000, "secs_per_unit": 1.72, "start_s": 90.0, "cards": [1, 2, 4],
        "speed": [1.0, 1.8, 3.0],
    }));
    s.cloud.prices.as_mut().expect("demo sets them").rows.push(row);
}

#[cfg(test)]
pub(super) fn demo_asked(s: &mut AppState) {
    s.cloud.pricing = Pricing::Asked;
}

#[cfg(test)]
pub(super) fn demo_closed(s: &mut AppState) {
    s.cloud.open = false;
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_credits(s: &mut AppState) {
    (s.cloud.open, s.cloud.balance) = (true, Some(5_300));
}

/// As when the server refused the price of a job.
#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_repriced(s: &mut AppState) {
    ask_prices_again(s);
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_refused(s: &mut AppState) {
    s.cloud.balance = None;
    s.cloud.said = Some(Said::key("cloud.not_active"));
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn is_refused(s: &AppState) -> bool {
    s.cloud.said.is_some()
}

#[cfg(test)]
pub(super) fn demo_adding(s: &mut AppState, id: u64) {
    s.cloud.desk.adding.push(desk::Adding { id, reference: String::new(), request: 7 });
}

#[cfg(test)]
pub(super) const ASKED: &[super::shell::Asked] = &[
    super::shell::Asked {
        what: "a cloud result in another format",
        ask: |s| s.cloud.desk.converting.push(desk::Converting { id: 1, at: 0, reference: String::new(), request: 7 }),
        asks: is_converting,
        waits: Some("modules.busy_export"),
    },
    super::shell::Asked {
        what: "a voice of a trained model",
        ask: |s| demo_adding(s, 1),
        asks: |s| is_adding(s, 1),
        waits: Some("modules.busy_import"),
    },
];

#[cfg(test)]
mod tests {
    use super::*;
    use crate::i18n::{Lang, set_for_thread};
    use rune::runtime::{Env, Runtime};

    /// The id of [`license::demo`]'s license.
    const DEMO: &str = "demo";

    #[cfg(not(feature = "appstore"))]
    fn rows(s: &AppState, kind: Kind, model: &str, parts: &[u64], here: Option<String>) -> Vec<choose::Row> {
        std::iter::once(here_row(here, None)).chain(offer_rows(s, kind, model, parts)).collect()
    }

    fn has(credits: i64) -> Balance {
        balance_of(credits, &[])
    }

    fn waits(s: &AppState) -> &[u32] {
        s.cloud.waits.as_ref().map_or(&[], |balance| &balance.wait_s)
    }

    fn open() -> AppState {
        let mut s = AppState::default();
        scene_balance(&mut s);
        s
    }

    fn window(s: AppState) -> Runtime<AppState> {
        let mut rt = Runtime::with_text(
            s,
            super::super::view,
            (1040.0, 1200.0),
            Env::new(true, 1.0),
            rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans")),
        );
        rt.frame(0.1);
        rt.frame(0.1);
        rt
    }

    fn shown(s: AppState) -> Vec<String> {
        let elements = window(s).elements();
        elements.into_iter().filter(|e| e.path.contains("cloud-balance")).filter_map(|e| e.text).collect()
    }

    fn with_balance(balance: Option<i64>) -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        s.cloud.balance = balance;
        s
    }

    #[test]
    fn the_credits_have_a_tag_with_a_license_while_the_cloud_is_open() {
        let has_tag = |change: fn(&mut AppState)| {
            let mut s = with_balance(Some(168));
            change(&mut s);
            credits_tag(&s).is_some()
        };
        for shows in [|_: &mut AppState| (), |s: &mut AppState| license::demo(s, true, false)] {
            assert_eq!(has_tag(shows), !crate::flavor::APP_STORE);
        }
        assert!(!has_tag(|s| s.cloud.open = false));
        assert!(!has_tag(license::demo_none));
        assert!(!has_tag(|s| s.screen = Screen::Receiver));
    }

    #[test]
    fn the_consent_counts_the_days_as_each_language_does() {
        let counted = [
            (Lang::En, ["after 1 day.", "after 2 days.", "after 7 days."]),
            (Lang::Uk, ["через 1 день.", "через 2 дні.", "через 7 днів."]),
            (Lang::Ru, ["через 1 день.", "через 2 дня.", "через 7 дней."]),
            (Lang::De, ["nach 1 Tag.", "nach 2 Tagen.", "nach 7 Tagen."]),
            (Lang::Fr, ["après 1 jour.", "après 2 jours.", "après 7 jours."]),
            (Lang::Es, ["después de 1 día.", "después de 2 días.", "después de 7 días."]),
            (Lang::It, ["dopo 1 giorno.", "dopo 2 giorni.", "dopo 7 giorni."]),
            (Lang::Ja, ["1日後", "2日後", "7日後"]),
            (Lang::ZhHans, ["1 天后", "2 天后", "7 天后"]),
            (Lang::PtBr, ["após 1 dia.", "após 2 dias.", "após 7 dias."]),
            (Lang::Ko, ["1일 후", "2일 후", "7일 후"]),
            (Lang::Hi, ["1 दिन बाद", "2 दिन बाद", "7 दिन बाद"]),
            (Lang::Tr, ["1 gün sonra", "2 gün sonra", "7 gün sonra"]),
            (Lang::Pl, ["po 1 dniu.", "po 2 dniach.", "po 7 dniach."]),
            (Lang::Id, ["setelah 1 hari.", "setelah 2 hari.", "setelah 7 hari."]),
            (Lang::Cs, ["po 1 dni.", "po 2 dnech.", "po 7 dnech."]),
        ];
        assert_eq!(counted.map(|(lang, _)| lang), Lang::ALL);
        for (lang, said) in counted {
            set_for_thread(lang);
            for (days, said) in [1, 2, 7].into_iter().zip(said) {
                for kind in [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train] {
                    let text = consent_text(kind, days);
                    assert!(text.contains(said), "{lang:?} {kind:?}: {text}");
                }
            }
        }
        set_for_thread(Lang::En);
    }

    /// `site/commercial.html` promises that the app does not contact the license server in Personal mode.
    #[test]
    #[cfg(not(feature = "appstore"))]
    fn in_personal_mode_the_credits_show_what_is_known_and_nothing_is_asked() {
        const WHY: &str = "The number of credits shows while Commercial mode is on.";
        let mut s = open();
        license::demo(&mut s, true, false);
        assert_eq!(credits_tag(&s), Some((Some(5_300), "5,300 credits".to_owned())));
        refresh(&mut s);
        assert_eq!((s.cloud.asked, shown(s)), (0, vec!["5,300 credits".to_owned()]));
        let mut s = open();
        told(&mut s, 0, DEMO, News::Balance(Err(Refused::Busy)));
        license::demo(&mut s, true, false);
        assert_eq!((credits_tag(&s), tag_width(&s, true)), (None, None), "there is nothing to say");
        assert_eq!(shown(s), [WHY]);
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_tag_says_the_balance_a_debt_or_that_it_is_not_known() {
        let tag = |s: AppState| credits_tag(&s).unwrap();
        let says = |number: Option<i64>, said: &str| (number, said.to_owned());
        assert_eq!(tag(with_balance(Some(5_300))), says(Some(5_300), "5,300 credits"));
        assert_eq!(tag(with_balance(Some(0))), says(Some(0), "0 credits"));
        assert_eq!(tag(with_balance(Some(-2))), says(Some(-2), "2 credits are owed after a refund."));
        let mut s = with_balance(None);
        assert_eq!(
            tag(with_balance(None)),
            says(None, "The number of credits is not known."),
            "nothing is being asked"
        );
        assert_eq!(tag_width(&s, true), tag_width(&s, false), "the coin alone");
        s.cloud.asking = true;
        assert_eq!(tag(s), says(None, "Asking the cloud…"));
        let mut s = with_balance(Some(5_300));
        told(&mut s, 0, DEMO, News::Balance(Err(Refused::Closed)));
        assert_eq!(tag(s), says(None, "The cloud is not open yet."), "the old balance is not said");
        let mut s = with_balance(Some(5_300));
        no_proof(&mut s, 0);
        assert_eq!(tag(s), says(None, "This computer does not hold the license now."));
        let mut s = with_balance(None);
        told(&mut s, 0, DEMO, News::Balance(Ok(has(7))));
        assert_eq!(tag(s), says(Some(7), "7 credits"));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn an_old_balance_does_not_come_back_with_the_next_question() {
        let failed = |s: &mut AppState| {
            told(s, 0, DEMO, News::Balance(Err(Refused::Busy)));
            now_asking(s);
        };
        let mode_again = |s: &mut AppState| {
            license::demo(s, true, false);
            license::demo(s, true, true);
            confirmed(s);
            now_asking(s);
        };
        for again in [failed, mode_again] {
            let mut s = with_balance(Some(5_300));
            again(&mut s);
            assert_eq!(credits_tag(&s), Some((None, "Asking the cloud…".to_owned())));
        }
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn a_dropped_answer_leaves_no_question_on_the_credits() {
        let mut s = with_balance(None);
        let prices = s.cloud.prices.take().unwrap();
        (s.cloud.asking, s.cloud.pricing) = (true, Pricing::Asked);
        told(&mut s, 0, "waiting", News::Balance(Ok(has(7))));
        told(&mut s, 0, "waiting", News::Prices(Ok(prices)));
        assert_eq!(credits_tag(&s).unwrap().1, "The number of credits is not known.");
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_credits_say_that_they_are_asked_for_after_the_license_could_not_be_read() {
        let mut s = with_balance(Some(5_300));
        no_proof(&mut s, 0);
        now_asking(&mut s);
        assert_eq!(credits_tag(&s).unwrap().1, "Asking the cloud…");
    }

    #[test]
    fn nothing_of_the_cloud_shows_while_it_is_closed() {
        let s = open();
        assert_eq!(usable(&s), !crate::flavor::APP_STORE);
        assert_eq!(shown(s).is_empty(), crate::flavor::APP_STORE);
        let mut s = open();
        s.cloud.open = false;
        assert!(!usable(&s) && shown(s).is_empty());
    }

    #[test]
    fn a_scripted_run_asks_no_server() {
        let mut s = open();
        refresh(&mut s);
        assert!(!s.cloud.asking);
        assert_eq!(s.cloud.asked, usize::from(!crate::flavor::APP_STORE));
        assert_eq!(s.cloud.balance, Some(5_300));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_refresh_button_asks_for_the_prices_too_and_an_old_table_does_not_replace_a_new_one() {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let table = |rev| Prices { rev, ..with_balance(None).cloud.prices.unwrap() };
        let rev = |s: &AppState| s.cloud.prices.as_ref().map(|prices| prices.rev);
        let mut rt = window(open());
        let asked = rt.state.cloud.asked;
        rt.click("cloud-refresh");
        assert_eq!(rt.state.cloud.asked, asked + 1);
        let s = &mut rt.state;
        now_asking(s);
        assert!(matches!(s.cloud.pricing, Pricing::Asked), "though a table is here");
        told(s, 0, DEMO, News::Prices(Ok(table(2))));
        assert_eq!(rev(s), Some(2));
        ask_prices_again(s);
        told(s, 0, DEMO, News::Prices(Ok(table(2))));
        assert_eq!(rev(s), None, "the table that the server just refused");
        told(s, 1, DEMO, News::Prices(Ok(table(3))));
        told(s, 0, DEMO, News::Prices(Ok(table(2))));
        assert_eq!(rev(s), Some(3));
        told(s, 1, DEMO, News::Prices(Err(Refused::Busy)));
        assert_eq!(rev(s), Some(3), "a failed question takes no prices away");
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_line_says_the_balance_or_the_debt() {
        set_for_thread(Lang::En);
        let said = |balance| {
            let mut s = open();
            took(&mut s, balance);
            shown(s)
        };
        assert_eq!(said(5_300), ["5,300 credits", "Buy more"]);
        assert_eq!(said(1), ["1 credit", "Buy more"]);
        assert_eq!(said(-1), ["1 credit is owed after a refund.", "Buy more"]);
        assert_eq!(said(-2), ["2 credits are owed after a refund.", "Buy more"]);
        assert_eq!(said(-400), ["400 credits are owed after a refund.", "Buy more"]);
        set_for_thread(Lang::Uk);
        assert_eq!(said(5_302)[0], "5\u{a0}302 кредити");
    }

    #[test]
    fn a_refusal_is_said_and_the_next_balance_takes_its_place() {
        const HELD: &str = "The cloud cannot be reached. Try again later.";
        set_for_thread(Lang::En);
        let mut s = open();
        for (refused, said) in [
            (Refused::NotActive, "The license is in use on another computer."),
            (Refused::Revoked, "The license server did not accept this license."),
            (Refused::NotALicense, "The license server did not accept this license."),
            (Refused::Closed, "The cloud is not open yet."),
            (Refused::Busy, "The cloud is busy. Try again later."),
            (Refused::Unreachable("could not connect to the server".into()), HELD),
            (Refused::Unreachable("the server answered 500".into()), HELD),
            (Refused::Unreachable("the reply is not what was asked for".into()), HELD),
        ] {
            s.cloud.asking = true;
            told(&mut s, 0, DEMO, News::Balance(Err(refused)));
            assert_eq!((words(&s).as_deref(), s.cloud.asking), (Some(said), false));
        }
        told(&mut s, 0, DEMO, News::Balance(Ok(has(7))));
        assert_eq!(words(&s).as_deref(), Some("7 credits"));
    }

    #[test]
    fn the_prices_are_awaited_until_they_come_or_cannot() {
        set_for_thread(Lang::En);
        let unreached = || Refused::Unreachable("could not connect to the server".into());
        let asked = || {
            let mut s = open();
            (s.cloud.prices, s.cloud.asking) = (None, true);
            demo_asked(&mut s);
            s
        };
        let mut s = asked();
        told(&mut s, 0, DEMO, News::Balance(Ok(has(7))));
        assert_eq!(unpriced(&s).as_deref(), Some("Asking the cloud…"), "the prices come after the balance");
        told(&mut s, 0, DEMO, News::Prices(Err(Refused::Closed)));
        assert_eq!(unpriced(&s).as_deref(), Some("The cloud is not open yet."));
        demo_asked(&mut s);
        told(&mut s, 0, DEMO, News::Prices(Err(unreached())));
        assert_eq!(unpriced(&s).as_deref(), Some("The cloud cannot be reached. Try again later."));
        for why in [unreached(), Refused::Busy] {
            let mut s = asked();
            told(&mut s, 0, DEMO, News::Balance(Err(why)));
            assert_eq!((unpriced(&s), words(&s).is_some()), (None, true), "the line of the balance says it");
        }
        let mut s = asked();
        no_proof(&mut s, 0);
        assert_eq!(unpriced(&s).as_deref(), Some("This computer does not hold the license now."));
        let mut s = asked();
        next_turn(&mut s);
        demo_asked(&mut s);
        told(&mut s, 0, DEMO, News::Prices(Err(Refused::Closed)));
        assert_eq!(unpriced(&s).as_deref(), Some("Asking the cloud…"), "an earlier question");
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_menu_has_a_row_for_each_speed_of_the_price_list_that_has_a_name() {
        set_for_thread(Lang::En);
        for (workers, titles) in [
            (vec![2], vec!["This computer", "Cloud"]),
            (vec![1, 3], vec!["This computer", "Cloud", "Cloud, faster"]),
            (vec![1, 3, 8], vec!["This computer", "Cloud", "Cloud, faster", "Cloud, fastest"]),
            (vec![1, 2, 3, 4, 5, 6, 7, 8], vec!["This computer", "Cloud", "Cloud, faster", "Cloud, fastest"]),
            (vec![1; 9], vec!["This computer"]),
            (vec![], vec!["This computer"]),
        ] {
            let mut s = AppState::default();
            demo(&mut s);
            let prices = s.cloud.prices.as_mut().unwrap();
            prices.rows[0].per_million = (1..=workers.len() as u32).map(|tier| 20_000 * tier).collect();
            prices.rows[0].start_s = 0.0;
            prices.workers = workers;
            let rows = rows(&s, Kind::Speak, "zonos", &[5_000; 24], None);
            assert_eq!(rows.iter().map(|row| row.title.as_str()).collect::<Vec<_>>(), titles);
        }
    }

    /// A text whose speeds take these seconds.
    #[cfg(not(feature = "appstore"))]
    fn timed(times: [f32; 3]) -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        let prices = s.cloud.prices.as_mut().unwrap();
        prices.workers = vec![1; 3];
        prices.rows[0] = demo_price(serde_json::json!({
            "kind": Kind::Speak, "model": "zonos", "unit": Unit::Chars, "per_million": [10_000, 20_000, 30_000],
            "min_units": 1, "max_units": 1_000_000, "secs_per_unit": times[0] / 10_000.0, "start_s": 0.0,
            "cards": [1, 2, 4], "speed": times.map(|time| if time > 0.0 { times[0] / time } else { 1.0 }),
        }));
        s
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn a_faster_speed_is_shown_when_it_saves_a_quarter_of_the_time_of_the_last_one_shown() {
        const NAMES: [&str; 3] = ["Cloud", "Cloud, faster", "Cloud, fastest"];
        let shown = |times, wait_s: &[u32]| -> Vec<u8> {
            let mut s = timed(times);
            demo_line(&mut s, wait_s);
            let rows = offer_rows(&s, Kind::Speak, "zonos", &[10_000]);
            let titles: Vec<_> = rows.iter().map(|row| row.title.as_str()).collect();
            assert_eq!(titles, NAMES[..rows.len()], "{times:?}");
            let tier = |row: &choose::Row| if let Where::Cloud { tier } = row.place { tier } else { panic!() };
            rows.iter().map(tier).collect()
        };
        assert_eq!(shown([360.0, 360.0, 300.0], &[]), [0]);
        assert_eq!(shown([600.0, 420.0, 300.0], &[]), [0, 1, 2]);
        assert_eq!(shown([600.0, 500.0, 440.0], &[]), [0, 2]);
        assert_eq!(shown([120.0; 3], &[120, 60, 60]), [0, 1], "exactly a quarter");
        assert_eq!(shown([120.0; 3], &[120, 61, 61]), [0], "a second less than a quarter");
        assert_eq!(shown([90.0, 89.0, 89.0], &[120; 3]), [0], "4 min and 3 min, for a second");
        assert_eq!(shown([209.0, 90.0, 90.0], &[120; 3]), [0, 1], "5 min and 4 min, for 36%");
        assert_eq!(shown([89.0, 31.0, 31.0], &[120; 3]), [0], "28% less, and both read 3 min");
        assert_eq!(shown([144_000.0, 100_000.0, 72_000.0], &[]), [0, 2], "two are more than a day");
        assert_eq!(shown([600.0, 420.0, 300.0], &[0, 300, 0]), [0, 2], "a wait counts");
        assert_eq!(shown([600.0, 600.0, 600.0], &[1_200, 0, 0]), [0, 1]);
        assert_eq!(shown([0.0; 3], &[]), [0], "a price list without times");
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn without_a_folder_for_the_license_the_menu_says_so_and_no_server_is_asked() {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        s.cloud.prices = None;
        s.shell.write_files();
        assert!(license::link(&s).is_none());
        refresh(&mut s);
        assert!(!s.cloud.asking);
        let note = note(&s, Kind::Speak, "zonos", &[56_000]);
        assert_eq!(note.as_deref(), Some("This computer does not hold the license now."));
    }

    #[test]
    fn without_a_proof_nothing_is_said() {
        let mut s = open();
        s.cloud.asking = true;
        no_proof(&mut s, 1);
        assert_eq!((s.cloud.balance, s.cloud.asking), (Some(5_300), true), "an earlier question");
        no_proof(&mut s, 0);
        assert_eq!((words(&s), s.cloud.asking), (None, false));
    }

    #[test]
    fn an_answer_from_before_the_license_was_confirmed_is_dropped() {
        let mut s = open();
        s.cloud.asking = true;
        confirmed(&mut s);
        assert_eq!(s.cloud.asked, usize::from(!crate::flavor::APP_STORE), "asked again although one was under way");
        s.cloud.asking = true;
        told(&mut s, 0, DEMO, News::Balance(Err(Refused::NotActive)));
        assert!(s.cloud.said.is_none() && s.cloud.asking);
        told(&mut s, 1, DEMO, News::Balance(Ok(has(7))));
        assert_eq!((s.cloud.balance, s.cloud.asking), (Some(7), false));
    }

    #[test]
    fn a_model_with_machines_of_its_own_has_its_own_wait() {
        let mut s = open();
        let own = std::collections::BTreeMap::from([("zonos_small".to_owned(), vec![600])]);
        s.cloud.waits = Some(Balance { wait_s: vec![120], wait_of: own, ..has(7) });
        assert_eq!((wait_of(&s, "zonos", 0), wait_of(&s, "zonos_small", 0)), (120.0, 600.0));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn a_question_of_the_user_during_a_quiet_one_says_why_it_failed() {
        for (is_loud, balance) in [(false, Some(5_300)), (true, None)] {
            let mut s = with_balance(Some(5_300));
            ask_server(&mut s, true);
            now_asking(&mut s);
            if is_loud {
                refresh(&mut s);
            }
            told(&mut s, 0, DEMO, News::Balance(Err(Refused::Busy)));
            assert_eq!((s.cloud.balance, s.cloud.said.is_some(), s.cloud.asked), (balance, is_loud, 1));
        }
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn only_the_screen_that_the_user_sees_is_kept_fresh() {
        let mut s = AppState::default();
        speak::scene_where_menu(&mut s);
        refresh(&mut s);
        let is_asked = |s: &AppState| due(s).is_some();
        assert!(is_asked(&s));
        for screen in [Screen::Voices, Screen::Redub, Screen::Train, Screen::Queue] {
            s.screen = screen;
            assert!(!is_asked(&s), "{screen:?}");
        }
        s.screen = Screen::Speak;
        s.book.shown = true;
        assert!(!is_asked(&s), "the book has a place of its own");
        s.book.shown = false;
        license::demo(&mut s, true, false);
        assert!(!is_asked(&s), "Personal mode");
    }

    #[test]
    fn a_balance_of_a_license_that_still_waits_is_not_shown() {
        let mut s = open();
        s.cloud.asking = true;
        told(&mut s, 0, "waiting", News::Balance(Ok(has(7))));
        assert_eq!((s.cloud.balance, s.cloud.asking), (Some(5_300), false));
    }

    #[test]
    fn an_answer_for_a_replaced_license_is_dropped() {
        let mut s = open();
        let number = license::number(&s);
        license::demo_replaced(&mut s, "another");
        assert_eq!(license::number(&s), number, "the number alone does not tell them apart");
        assert_eq!((words(&s), s.cloud.asking), (None, false), "the old balance is gone");
        s.cloud.asking = true;
        told(&mut s, 0, DEMO, News::Balance(Ok(has(7))));
        assert_eq!((s.cloud.balance, s.cloud.asking), (None, true));
        let turn = s.cloud.turn;
        told(&mut s, turn, "another", News::Balance(Ok(has(8))));
        assert_eq!((s.cloud.balance, s.cloud.asking), (Some(8), false));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_time_of_this_computer_is_the_one_that_the_caller_gives() {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        let time =
            |here: Option<&str>| rows(&s, Kind::Speak, "zonos", &[56_000], here.map(str::to_owned))[0].time.clone();
        assert_eq!((time(Some("5 min")).as_deref(), time(None)), (Some("about 5 min"), None));
    }

    /// The time and the split of the first speed, for one part of 50,000 characters.
    #[cfg(not(feature = "appstore"))]
    fn first_time(wait_s: &[u32], start_s: f32, secs_per_unit: f32) -> (String, Option<String>) {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        demo_line(&mut s, wait_s);
        let price = &mut s.cloud.prices.as_mut().unwrap().rows[0];
        (price.start_s, price.secs_per_unit) = (start_s, secs_per_unit);
        let row = rows(&s, Kind::Speak, "zonos", &[50_000], None).remove(1);
        (row.time.unwrap().replace('\u{a0}', " "), split(&row.split))
    }

    fn split(parts: &[choose::Part]) -> Option<String> {
        let said: Vec<_> = parts.iter().map(|part| part.said.replace('\u{a0}', " ")).collect();
        (!said.is_empty()).then(|| said.join(" · "))
    }

    #[test]
    fn the_total_is_what_the_parts_add_up_to() {
        set_for_thread(Lang::En);
        for (wait_s, work_s, total, parts) in [
            (0.0, 20.0, "about 6 min", "start 6 min · work 20 s"),
            (351.0, 12.0, "about 12 min", "in line 6 min · start 6 min · work 12 s"),
            (351.0, 8.0, "about 12 min", "in line 6 min · start 6 min · work 8 s"),
        ] {
            let (time, said) = times_of(wait_s, 330.0, work_s);
            assert_eq!((time.unwrap().replace('\u{a0}', " ").as_str(), split(&said).as_deref()), (total, Some(parts)));
        }
    }

    /// The seconds of the "1 h 05 min" at the end of what is said, and whether it has only minutes and hours.
    fn read(said: &str) -> (u32, bool) {
        let words: Vec<_> = said.split([' ', '\u{a0}']).collect();
        let of = |unit: &str| {
            let at = words.iter().position(|word| *word == unit)?;
            words[at - 1].parse::<u32>().ok()
        };
        let (h, min, s) = (of("h"), of("min"), of("s"));
        assert!(h.or(min).or(s).is_some(), "{said}");
        (h.unwrap_or(0) * 3_600 + min.unwrap_or(0) * 60 + s.unwrap_or(0), s.is_none())
    }

    #[test]
    fn the_parts_never_add_up_to_another_total() {
        set_for_thread(Lang::En);
        let some = [0.0, 0.4, 7.6, 29.0, 45.0, 59.6, 60.0, 89.0, 90.0, 329.0, 351.0, 1_770.0];
        let some = some.into_iter().chain([3_569.0, 3_570.0, 3_599.0, 3_629.0, 3_661.0, 7_199.0, 20_000.0]);
        let some: Vec<f32> = some.collect();
        let k = some.len();
        for n in 0..k.pow(3) {
            let [wait_s, start_s, work_s] = [some[n % k], some[n / k % k], some[n / k / k]];
            let (time, parts) = times_of(wait_s, start_s, work_s);
            if parts.is_empty() {
                continue;
            }
            let total = read(&time.unwrap()).0;
            let parts: Vec<_> = parts.iter().map(|part| read(&part.said)).collect();
            let sum: u32 = parts.iter().map(|(seconds, _)| seconds).sum();
            let is_whole = sum < 60 || parts.iter().all(|(_, is_whole)| *is_whole);
            let most = if is_whole { 0 } else { 59 };
            assert!(total.abs_diff(sum) <= most, "{wait_s} {start_s} {work_s}: {sum} is read as {total}");
        }
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_time_of_an_offer_has_the_wait_of_its_speed_from_a_minute_on() {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        demo(&mut s);
        s.cloud.prices.as_mut().unwrap().rows[0].secs_per_unit = 0.6;
        for (wait_s, times, waits) in [
            (vec![], ["1 h 22 min", "32 min", "12 min"], [None, None, None]),
            (vec![1_200], ["1 h 42 min", "32 min", "12 min"], [Some("20 min"), None, None]),
            (vec![59, 60, 600], ["1 h 22 min", "33 min", "22 min"], [None, Some("1 min"), Some("10 min")]),
            (vec![0, 0, 0, 1_200], ["1 h 22 min", "32 min", "12 min"], [None, None, None]),
        ] {
            told(&mut s, 0, DEMO, News::Balance(Ok(Balance { wait_s: wait_s.clone(), ..has(5_300) })));
            let rows = rows(&s, Kind::Speak, "zonos", &[1_000; 8], Some("5 min".into()));
            assert!(rows[0].split.is_empty() && rows.len() == 4);
            for ((row, time), wait) in rows[1..].iter().zip(times).zip(waits) {
                let said = |said: &Option<String>| said.as_ref().unwrap().replace('\u{a0}', " ");
                assert_eq!(said(&row.time), format!("about {time}"), "{wait_s:?}");
                let start =
                    wait.map_or("start 2 min · ".to_owned(), |wait| format!("in line {wait} · start 2 min · "));
                let split = split(&row.split).unwrap();
                assert!(split.starts_with(&format!("{start}work ")), "{split}");
            }
        }
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_split_says_the_wait_the_start_and_the_work() {
        let says = |time: &str, split: &str| (time.to_owned(), Some(split.to_owned()));
        assert_eq!(first_time(&[], 300.0, 0.0004), says("about 5 min", "start 5 min · work 20 s"));
        assert_eq!(first_time(&[600], 300.0, 0.0004), says("about 15 min", "in line 10 min · start 5 min · work 20 s"));
        assert_eq!(first_time(&[59], 300.0, 0.0004), says("about 5 min", "start 5 min · work 20 s"));
        assert_eq!(first_time(&[600], 0.0, 0.0004), says("about 10 min", "in line 10 min · work 20 s"));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn work_that_rounds_away_is_not_in_the_split() {
        assert_eq!(first_time(&[], 300.0, 0.000_008), ("about 5 min".into(), None));
        let waits = Some("in line 10 min · start 5 min".into());
        assert_eq!(first_time(&[600], 300.0, 0.000_008), ("about 15 min".into(), waits));
    }

    #[test]
    fn a_wait_is_from_the_last_answer_to_the_balance_request() {
        let mut s = open();
        let answer = |wait_s: &[u32]| News::Balance(Ok(Balance { wait_s: wait_s.to_vec(), ..has(7) }));
        told(&mut s, 0, DEMO, answer(&[600, 900]));
        assert_eq!(waits(&s), [600, 900]);
        told(&mut s, 0, "waiting", answer(&[60]));
        told(&mut s, 1, DEMO, answer(&[60]));
        told(&mut s, 0, "waiting", News::Balance(Err(Refused::Busy)));
        told(&mut s, 1, DEMO, News::Balance(Err(Refused::Busy)));
        took(&mut s, 8);
        assert_eq!((s.cloud.balance, waits(&s)), (Some(8), &[600, 900][..]), "a job's answer");
        told(&mut s, 0, DEMO, answer(&[]));
        assert!(waits(&s).is_empty());
        told(&mut s, 0, DEMO, answer(&[600]));
        forget(&mut s);
        assert!(waits(&s).is_empty());
    }

    #[test]
    fn a_failed_question_for_the_balance_ends_the_waits() {
        for refused in [Refused::Busy, Refused::Closed, Refused::Unreachable("the server answered 500".into())] {
            let mut s = open();
            told(&mut s, 0, DEMO, News::Balance(Ok(Balance { wait_s: vec![1_200], ..has(7) })));
            told(&mut s, 0, DEMO, News::Balance(Err(refused)));
            assert!(waits(&s).is_empty());
            took(&mut s, 8);
            assert!(waits(&s).is_empty(), "a job's answer does not bring them back");
        }
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn a_time_above_a_day_is_no_count_of_hours() {
        let above = |split: &str| ("more than a day".to_owned(), Some(split.to_owned()));
        assert_eq!(first_time(&[86_100], 300.0, 0.0).0, "about 24 h");
        assert_eq!(first_time(&[86_100], 300.0, 0.0004), above("in line 23 h 55 min · start 5 min · work 20 s"));
        assert_eq!(first_time(&[], 300.0, 2.0), above("start 5 min · work more than a day"));
        let all = above("in line more than a day · start 5 min · work more than a day");
        assert_eq!(first_time(&[u32::MAX], 300.0, 2.0), all);
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn a_new_version_of_the_text_asks_again() {
        let mut s = AppState::default();
        demo(&mut s);
        let then: fn(&mut AppState) = |s| s.speak.text.guide = true;
        assert!(!agreed(&mut s, Kind::Speak, 1_120, then));
        s.shell.now += 1.0;
        answer(&mut s, true);
        assert!(s.speak.text.guide, "what was asked for goes on");
        assert!(agreed(&mut s, Kind::Speak, 1_120, then));
        s.cloud.prices.as_mut().unwrap().consent = 2;
        assert!(!agreed(&mut s, Kind::Speak, 1_120, then));
        s.shell.now += 1.0;
        answer(&mut s, false);
        assert_eq!(s.settings.agreed_to(Kind::Speak), Some(1));
        assert!(!agreed(&mut s, Kind::Speak, 1_120, then));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn without_prices_the_consent_is_not_asked_and_the_prices_are() {
        let mut s = AppState::default();
        demo(&mut s);
        s.settings.cloud_consent.insert(Kind::Speak, 1);
        s.cloud.prices = None;
        assert!(!agreed(&mut s, Kind::Speak, 1_120, |_| panic!()));
        assert_eq!((s.cloud.question.is_none(), s.cloud.asked), (true, 1));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn the_question_goes_when_the_cloud_is_not_usable() {
        let mut s = AppState::default();
        demo(&mut s);
        assert!(!agreed(&mut s, Kind::Speak, 1_120, |_| panic!()));
        assert!(overlay(&s, Palette::new()).is_some());
        license::demo(&mut s, true, false);
        assert!(overlay(&s, Palette::new()).is_none());
        settle(&mut s);
        license::demo(&mut s, true, true);
        assert!(overlay(&s, Palette::new()).is_none());
    }

    #[test]
    fn credits_are_sold_only_while_the_cloud_is_usable() {
        let mut s = open();
        assert_eq!(shop(&s).is_some(), !crate::flavor::APP_STORE);
        s.cloud.open = false;
        assert_eq!(shop(&s), None);
        let mut s = open();
        license::demo(&mut s, true, false);
        assert_eq!(shop(&s), None);
    }

    #[test]
    fn credits_are_sold_on_the_page_of_the_license() {
        assert_eq!(
            page("https://hevlich.com/mimvox/licence/", "MVX-0427193"),
            "https://hevlich.com/mimvox/licence/credits/MVX-0427193"
        );
    }
}
