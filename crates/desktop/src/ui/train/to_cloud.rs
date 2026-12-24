//! A waiting training that the cloud makes, by the rules of the tab's own cloud choice.

use super::*;
use crate::engine::path::FullPath;
use crate::ui::cloud::Lack;
use crate::ui::queue::Item as Row;
use crate::ui::queue::measure::{self, Found, Measure};
use crate::ui::queue::to_cloud::{Job, check_voices};

pub(in crate::ui) static ROW: Job = Job {
    is_whole: |row| !row.goes_on(),
    measure: Some(Measure {
        asks: |_, row| Some(("dataset.summary", json!({ "voice_id": row.voice_id }))),
        reads: |s, row, _, answer| {
            let level = answer["level"].as_str().unwrap_or("too_short").to_owned();
            let (data, voice) = (s.shell.data_dir.clone(), row.voice_id.clone());
            Ok(Box::new(move || Ok(Found::Voice { level, recordings: recordings::measure(&data, &voice) })))
        },
        failed: |e| errors::say_or(e, &t("train.summary_failed")),
        stamp: |_| None,
    }),
    model,
    draft: |s, row, _| Ok(drafted(&row.voice_id, measured(s, row)?.1, epochs(row)?)),
    order: |s, row, draft| Order::train(draft, priced_ms(measured(s, row).ok()?.1), epochs(row).ok()?),
    refuses: |s, row, _, order| refuses_recordings(s, measured(s, row).ok()?.1, order),
    says: |s, row, _| {
        let name = voice(s, row).map_or(&row.voice, |voice| &voice.name);
        vec![tf("cloud.comes_as_new", &[("name", name)])]
    },
    is_stale: |s, row| {
        let now = recordings::list(&s.shell.data_dir, &row.voice_id).ok();
        let is_same = measured(s, row).is_ok_and(|(_, was)| now.as_ref() == Some(&was.files));
        (!is_same).then(|| t("cloud.recordings_changed"))
    },
    goes: |s, row, draft| {
        let (Some(voice), Ok(epochs)) = (voice(s, row), epochs(row)) else { return false };
        (row.text, row.voice, row.lang) = (voice.name.clone(), voice.name.clone(), voice.lang().to_owned());
        row.params = cloud::with_recordings(epochs, draft);
        true
    },
};

fn voice<'a>(s: &'a AppState, row: &Row) -> Option<&'a shell::VoiceInfo> {
    s.shell.voices.iter().find(|voice| voice.id == row.voice_id)
}

fn epochs(row: &Row) -> Result<u32, String> {
    let epochs = row.params["epochs"].as_u64().and_then(|epochs| u32::try_from(epochs).ok());
    epochs.filter(|epochs| *epochs > 0).ok_or_else(|| t("cloud.choose_epochs"))
}

fn measured<'a>(s: &'a AppState, row: &Row) -> Result<(&'a str, &'a Recordings), String> {
    match measure::of(s, row) {
        Some(Ok(Found::Voice { level, recordings })) => Ok((level, recordings)),
        Some(Err(why)) => Err(why.clone()),
        _ => Err(t("cloud.measuring")),
    }
}

fn model(s: &AppState, row: &Row) -> Result<String, Lack> {
    if row.goes_on() || voice(s, row).is_some_and(|voice| voice.paused.is_some()) {
        return Err(t("cloud.row_training_begun").into());
    }
    if turn::of_voice(s, &row.voice_id).is_some_and(|open| open.id != row.id) {
        return Err(t("train.again_open").into());
    }
    if !crate::ui::setuprun::has(s, "training") {
        return Err(t("cloud.training_module").into());
    }
    if shell::voices_listed(s) && !s.shell.voices.iter().any(|voice| voice.id == row.voice_id) {
        return Err(tf("train.voice_gone", &[("voice", &row.voice)]).into());
    }
    check_voices(s, row, &[&row.voice_id])?;
    epochs(row)?;
    if !cloud::is_ready(s) {
        return Err(cloud::engine_wait(s).into());
    }
    let (level, _) = measured(s, row)?;
    if !level_ok(level) {
        return Err(too_little(level).into());
    }
    Ok(pack::TRAINER.to_owned())
}

pub(in crate::ui) fn demo_recordings(ms: u64) -> Found {
    let stamp = pack::Stamp { bytes: 33_868_800, modified: 0 };
    let path = FullPath::full(std::env::temp_dir().join("part1.wav"));
    let files = path.map(|path| Recording { path, stamp }).into_iter().collect();
    Found::Voice { level: "great".into(), recordings: Recordings { files, ms, refusal: None } }
}

#[cfg(all(test, not(feature = "appstore")))]
pub(in crate::ui) fn demo_found(s: &AppState, row: &Row) -> Found {
    let recordings = recordings::measure(&s.shell.data_dir, &row.voice_id);
    Found::Voice { level: "great".into(), recordings }
}
