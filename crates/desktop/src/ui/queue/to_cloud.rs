//! A row of this computer as a job for the cloud. Each kind the cloud takes has its arm in [`of`].

use super::books::Step;
use super::measure::Measure;
use super::{Item, Kind, Status, models};
use crate::i18n::{grouped, t, tf};
use crate::state::AppState;
use crate::ui::away::pack::{self, Draft};
use crate::ui::cloud::{self, Lack, chooser::Order};
use crate::ui::shell::{self, EngineStatus};
use crate::ui::{book, license, normox, redub, speak, train, voicemodels};
use serde_json::Value;

/// How the rows of one kind go to the cloud, by the rules of the screen that adds them.
pub(in crate::ui) struct Job {
    /// Nothing of it is made here.
    pub is_whole: fn(&Item) -> bool,
    /// What the row does not say of its files.
    pub measure: Option<Measure>,
    /// The model that would make it, else why it is no job now. The window asks this in every frame.
    pub model: fn(&AppState, &Item) -> Result<String, Lack>,
    pub draft: fn(&AppState, &Item, &str) -> Result<Draft, Lack>,
    pub order: fn(&AppState, &Item, &Draft) -> Option<Order>,
    /// Why the cloud cannot make it at any price.
    pub refuses: fn(&AppState, &Item, &Draft, &Order) -> Option<String>,
    /// The lines under the offers.
    pub says: fn(&AppState, &Item, &Draft) -> Vec<String>,
    /// Why what was measured is not what is there now. Asked at the press.
    pub is_stale: fn(&AppState, &Item) -> Option<String>,
    /// Makes the row the item that its screen would add. False when it cannot be.
    pub goes: fn(&AppState, &mut Item, &Draft) -> bool,
}

fn of(kind: Kind) -> Option<&'static Job> {
    match kind {
        Kind::Speak => Some(&SPEAK),
        Kind::Book => Some(&BOOK),
        Kind::Dub => Some(&redub::to_cloud::ROW),
        Kind::Train => Some(&train::to_cloud::ROW),
        Kind::Design | Kind::Cast | Kind::Role | Kind::Takes => None,
    }
}

const SPEAK: Job = Job {
    is_whole: |_| true,
    measure: None,
    model: speak_model,
    draft: |_, item, model| Ok(pack::speak(item.params.clone(), model)),
    order: |_, _, draft| Order::speak(draft),
    refuses: |_, _, _, _| None,
    says: |_, _, _| Vec::new(),
    is_stale: |_, _| None,
    goes: |_, _, _| true,
};

const BOOK: Job = Job {
    is_whole: |item| item.book.as_ref().is_some_and(|b| b.step == Step::Start && b.id.is_none() && !b.begun),
    measure: None,
    model: book_model,
    draft: book_draft,
    order: |_, _, draft| Order::book(draft),
    refuses: book_refuses,
    says: book_says,
    is_stale: |_, _| None,
    goes: |_, _, _| true,
};

/// The row can still be made elsewhere, whatever the cloud says of it.
pub(in crate::ui) fn may_go(item: &Item) -> bool {
    let waits = matches!(item.status, Status::Waiting | Status::Failed | Status::Stopped) || item.is_interrupted();
    waits && item.away.is_none() && of(item.kind).is_some_and(|job| (job.is_whole)(item))
}

/// A training that goes on here has the button too: its menu says why the cloud does not take it.
pub(super) fn has_button(item: &Item) -> bool {
    let is_begun = item.goes_on() && matches!(item.status, Status::Waiting | Status::Paused | Status::Failed);
    may_go(item) || is_begun && item.away.is_none() && of(item.kind).is_some()
}

pub(super) fn measure(kind: Kind) -> Option<&'static Measure> {
    of(kind)?.measure.as_ref()
}

pub(super) fn is_stale(s: &AppState, item: &Item) -> Option<String> {
    (of(item.kind)?.is_stale)(s, item)
}

/// The row as its screen would have sent it; `None` when it cannot be.
pub(in crate::ui) fn sent(s: &AppState, item: &Item, draft: &Draft) -> Option<Item> {
    let mut sent = item.clone();
    (of(item.kind)?.goes)(s, &mut sent, draft).then_some(sent)
}

pub(in crate::ui) fn model(s: &AppState, item: &Item) -> Result<String, Lack> {
    let job = of(item.kind).ok_or_else(|| t("cloud.no_offer"))?;
    cloud::check_mode(s)?;
    let model = (job.model)(s, item)?;
    cloud::check_model(s, &model)?;
    Ok(model)
}

pub(in crate::ui) fn draft(s: &AppState, item: &Item, model: &str) -> Result<Draft, Lack> {
    let job = of(item.kind).ok_or_else(|| t("cloud.no_offer"))?;
    (job.draft)(s, item, model)
}

pub(in crate::ui) fn order(s: &AppState, item: &Item, draft: &Draft) -> Option<Order> {
    (of(item.kind)?.order)(s, item, draft)
}

pub(super) fn refuses(s: &AppState, item: &Item, draft: &Draft, order: &Order) -> Option<String> {
    (of(item.kind)?.refuses)(s, item, draft, order)
}

pub(super) fn says(s: &AppState, item: &Item, draft: &Draft) -> Option<String> {
    let said = (of(item.kind)?.says)(s, item, draft);
    (!said.is_empty()).then(|| said.join(" "))
}

/// Whether both ask for the same: the order of a row alone does not tell a text from another one of its length.
pub(super) fn is_same(a: &Item, b: &Item) -> bool {
    let book = |item: &Item| item.book.as_ref().map(|book| (book.step, book.text.clone(), book.source.clone()));
    let of = |item: &Item| (item.id, item.kind, item.text.clone(), item.voice_id.clone(), item.lang.clone());
    of(a) == of(b) && a.params == b.params && book(a) == book(b) && a.job == b.job
}

pub(in crate::ui) fn check_voices(s: &AppState, item: &Item, voices: &[&str]) -> Result<(), Lack> {
    if let Some(why) = models::engine_off(s).or_else(|| models::no_voice(s, item)) {
        return Err(why.into());
    }
    let is_grayed = |id: &&str| {
        let voice = s.shell.voices.iter().find(|voice| voice.id == **id);
        voice.is_some_and(|voice| license::personal_only(s, license::Item::Voice(voice)).is_some())
    };
    if voices.iter().any(is_grayed) {
        return Err(t("license.choose_voice").into());
    }
    cloud::check_origin(s, &item.voice_id)
}

/// The model of the item's own settings, never the one that another mode would put in its place.
pub(in crate::ui) fn model_of(s: &AppState, item: &Item) -> String {
    let model = item.params["model"].as_str().unwrap_or("auto");
    if speak::holos_chosen(s, &item.lang, model, item.params["exact_stress"] == true) {
        return "holos".into();
    }
    speak::read_by(s, &item.lang, model, false)
}

/// [`model_of`], where Auto finds no model on this computer the one that the cloud takes for it.
pub(in crate::ui) fn cloud_model(s: &AppState, item: &Item) -> String {
    let model = model_of(s, item);
    let is_auto = item.params["model"].as_str().is_none_or(|asked| asked == "auto");
    let auto = voicemodels::kind_of(item.kind).filter(|_| is_auto).and_then(|kind| match model.as_str() {
        "auto" => voicemodels::cloud_auto_for(s, kind, &item.lang),
        _ => voicemodels::for_ukrainian_dub(s, kind, &item.lang),
    });
    auto.map_or(model, str::to_owned)
}

fn speak_model(s: &AppState, item: &Item) -> Result<String, Lack> {
    if item.params["text"].as_str().unwrap_or_default().trim().chars().count() < pack::MIN_PART {
        return Err(tf("cloud.text_short", &[("n", &grouped(pack::MIN_PART as u64))]).into());
    }
    check_voices(s, item, &[&item.voice_id])?;
    if normox::is_left_unread(s, &item.params, &item.lang) {
        return Err(tf("cloud.row_unread", &[("tab", &t("tab.speak"))]).into());
    }
    Ok(cloud_model(s, item))
}

fn book_model(s: &AppState, item: &Item) -> Result<String, Lack> {
    let role = |role: &str| item.params["voices"][role].as_str();
    let voices: Vec<&str> = [Some(item.voice_id.as_str()), role("men"), role("women")].into_iter().flatten().collect();
    if book::turn::needs_voices(item) {
        return Err(t("book.wait_voice").into());
    }
    check_voices(s, item, &voices)?;
    match &s.shell.engine {
        EngineStatus::Ready { .. } => Ok(cloud_model(s, item)),
        EngineStatus::Idle | EngineStatus::Starting { .. } => Err(t("book.wait_engine").into()),
        _ => Err(shell::engine_down(s, t("book.engine_down")).into()),
    }
}

fn book_draft(s: &AppState, item: &Item, model: &str) -> Result<Draft, Lack> {
    let chapters = s.queue.chapters(item).ok_or_else(|| t("queue.book_text_gone"))?;
    let mut params = item.params.clone();
    params["chapters"] = (*chapters).clone();
    let draft = pack::book(params, model);
    if draft.parts.iter().sum::<u64>() < pack::MIN_PART as u64 {
        return Err(tf("cloud.book_short", &[("n", &grouped(pack::MIN_PART as u64))]).into());
    }
    Ok(draft)
}

fn book_refuses(s: &AppState, item: &Item, draft: &Draft, order: &Order) -> Option<String> {
    let params = &draft.recipe.params;
    if pack::has_character_voices(params) && !cloud::CHARACTER_VOICES {
        return Some(t("cloud.no_characters"));
    }
    let format = params["output_format"].as_str().unwrap_or("wav");
    if let Some(chapter) = too_long(item, draft, format) {
        let title = speak::one_line(chapter["title"].as_str().unwrap_or_default());
        let fits_mp3 = too_long(item, draft, "mp3").is_none();
        let key = if fits_mp3 { "cloud.chapter_too_long" } else { "cloud.chapter_too_long_split" };
        return Some(tf(key, &[("title", &title)]));
    }
    let audio_s = item.book.as_ref().map_or(0.0, |book| book.audio_s);
    let is_too_large = draft.recipe.chapters.len() > cloud::MOST_CHAPTERS
        || params["m4b"] == true && audio_s > cloud::longest_m4b_s()
        || order.is_over_the_most(s);
    is_too_large.then(|| t("cloud.too_large"))
}

/// The first chapter whose sound would be larger than the cloud can hand over. The row knows the length of all of them,
/// and each has its share by its characters.
fn too_long<'a>(item: &Item, draft: &'a Draft, format: &str) -> Option<&'a Value> {
    let size = |chapter: &Value| {
        ["title", "text"].iter().filter_map(|key| chapter[key].as_str()).map(|said| said.chars().count() as u64).sum()
    };
    let chapters = draft.recipe.params["chapters"].as_array()?;
    let all: u64 = chapters.iter().map(size).sum();
    let audio_s = item.book.as_ref().map_or(0.0, |book| book.audio_s);
    chapters.iter().find(|chapter| {
        let chars: u64 = size(chapter);
        if audio_s > 0.0 {
            return audio_s * (chars as f32 / all as f32) > cloud::longest_chapter_s(format);
        }
        chars > cloud::longest_text(format)
    })
}

fn book_says(s: &AppState, item: &Item, draft: &Draft) -> Vec<String> {
    let chapters = draft.recipe.params["chapters"].as_array().map(Vec::as_slice).unwrap_or_default();
    let key = book::book_key(&item.text, chapters.iter().map(|chapter| chapter["text"].as_str().unwrap_or_default()));
    let is_one_file = draft.recipe.params["m4b"] == true;
    super::book_again(s, key).into_iter().chain(is_one_file.then(|| t("cloud.one_machine"))).collect()
}
