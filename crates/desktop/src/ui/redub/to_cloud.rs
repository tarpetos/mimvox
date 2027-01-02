//! A row of this tab that the cloud makes, by the rules of the tab's own cloud choice.

use super::*;
use crate::ui::cloud::Lack;
use crate::ui::queue::Item as Row;
use crate::ui::queue::measure::{self, Found, Measure};
use crate::ui::queue::to_cloud::{Job, check_voices, cloud_model};

pub(in crate::ui) static ROW: Job = Job {
    is_whole: |_| true,
    measure: Some(Measure {
        asks: |_, row| Some(protocol::redub_probe(&path(row)?)),
        reads: |_, row, was, answer| {
            let probe: RedubProbe = protocol::parse_result(answer).map_err(|e| friendly_error(&e))?;
            if !probe.has_audio {
                return Err(t("redub.no_audio_track"));
            }
            let file = row.params["path"].as_str().map(PathBuf::from).unwrap_or_default();
            Ok(Box::new(move || size_of(&file, was, &probe).map(Found::Media).map_err(NoSize::says)))
        },
        failed: friendly_error,
        stamp: |row| pack::Stamp::of(&path(row)?).ok(),
    }),
    model,
    draft: |s, row, model| {
        let file = path(row).ok_or_else(|| t("cloud.media_changed"))?;
        Ok(pack::dub(row.params.clone(), &file, seconds(s, row)?, model))
    },
    order: |s, row, draft| Order::dub(draft, seconds(s, row).ok()?.into()),
    refuses: |s, row, _, order| {
        let is = |key: &str, value: &str| row.params[key] == value;
        let output = RedubOutput {
            video: is("output", "video"),
            subtitles: (row.params["subtitles"] == true).then_some(SubtitlePosition::Bottom),
            ..RedubOutput::default()
        };
        let format = row.params["output_format"].as_str().unwrap_or("wav");
        refuses_file(s, order, size(s, row).ok()?, output, format)
    },
    says: |_, _, _| Vec::new(),
    is_stale: |s, row| {
        let now = path(row).and_then(|path| pack::Stamp::of(&path).ok());
        let was = size(s, row).ok().map(stamp);
        (now.is_none() || now != was).then(|| t("cloud.media_changed"))
    },
    goes: |s, row, draft| {
        let Ok(size) = size(s, row) else { return false };
        row.params = cloud::with_media(row.params.take(), draft.parts.iter().sum(), stamp(size));
        row.preset = String::new();
        true
    },
};

fn path(row: &Row) -> Option<FullPath> {
    FullPath::full(row.params["path"].as_str()?).ok()
}

fn stamp(size: Size) -> pack::Stamp {
    pack::Stamp { bytes: size.bytes, modified: size.modified }
}

fn size(s: &AppState, row: &Row) -> Result<Size, String> {
    match measure::of(s, row) {
        Some(Ok(Found::Media(size))) => Ok(*size),
        Some(Err(why)) => Err(why.clone()),
        _ => Err(t("redub.reading_file")),
    }
}

fn seconds(s: &AppState, row: &Row) -> Result<f32, String> {
    priced_seconds(size(s, row)?, turn::length(row))
}

fn model(s: &AppState, row: &Row) -> Result<String, Lack> {
    if !turn::is_dub(row) {
        return Err(t("cloud.row_only_dub").into());
    }
    if row.params["review"] == true {
        return Err(t("cloud.row_review").into());
    }
    if row.params["images"].as_array().is_some_and(|images| !images.is_empty()) {
        return Err(t("cloud.row_photos").into());
    }
    let keeps_music = row.params["keep_background"].as_bool().unwrap_or(row.params["output"] == "video");
    if keeps_music && !s.cloud.keeps_music {
        return Err(t("cloud.row_music").into());
    }
    if let Some(why) = license::personal_only(s, Item::Result { personal: turn::is_personal(s, row) }) {
        return Err(why.into());
    }
    if shell::voices_listed(s) && !s.shell.voices.iter().any(|voice| voice.id == row.voice_id) {
        return Err(tf("redub.voice_gone", &[("voice", &row.voice)]).into());
    }
    check_voices(s, row, &[&row.voice_id])?;
    if !cloud::is_ready(s) {
        return Err(t("redub.wait_engine").into());
    }
    seconds(s, row)?;
    Ok(cloud_model(s, row))
}

/// Why this computer cannot make the dub of a row that failed or comes back from the cloud.
pub(in crate::ui) fn lacks_here(s: &AppState, row: &Row) -> Option<String> {
    let was = row.away.as_ref().and_then(|away| away.was.as_deref());
    if !turn::is_dub(was.unwrap_or(row)) {
        return None;
    }
    if !crate::ui::setuprun::has(s, "translation") {
        return Some(t("redub.dub_needs_translation"));
    }
    let why = if license::commercial(s) { "speak.none_here" } else { "no_model.choose" };
    crate::ui::nomodel::is_on(s).then(|| t(why))
}

pub(in crate::ui) fn demo_film(seconds: f32) -> Found {
    Found::Media(Size { bytes: 700 << 20, modified: 0, seconds: Some(seconds) })
}

#[cfg(all(test, not(feature = "appstore")))]
pub(in crate::ui) fn demo_found(row: &Row, seconds: f32) -> Found {
    let pack::Stamp { bytes, modified } = path(row).and_then(|path| pack::Stamp::of(&path).ok()).expect("a real file");
    Found::Media(Size { bytes, modified, seconds: Some(seconds) })
}
