//! The parts of a split text become one result. They stay until the queue's file has it.

use super::bring;
use super::desk::{self, At, Cloud, Converting, Gauge, Piece};
use super::run::{engine_wait, fails, hold, is_ready, is_step_free, known, note};
use crate::engine::EngineMsg;
use crate::engine::path::{FullPath, sync_file};
use crate::engine::protocol::EngineError;
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::away::{self, fetch};
use crate::ui::components::Tone;
use crate::ui::queue::{Away, Item, Phase};
use crate::ui::{errors, shell};
use serde_json::{Value, json};
use std::fs::File;
use std::io;
use std::path::PathBuf;

pub(super) fn names(at: u32) -> [String; 2] {
    [format!("out-{at:04}.wav"), format!("out-{at:04}.result.json")]
}

/// All results that the server lists are here.
pub(super) fn begin(s: &mut AppState, item: &Item, away: &Away) {
    let known = s.cloud.desk.known(item);
    if (0..away.parts).flat_map(names).all(|name| known.listed.contains_key(&name)) {
        note(s, item.id, |away| (away.phase, away.held) = (Phase::Joining, None));
        step(s, item, away);
    } else if std::mem::replace(&mut known.was_short, true) {
        bring::gone(s, item.id, t("cloud.gone"));
    } else {
        known.list_again();
    }
}

pub(super) fn step(s: &mut AppState, item: &Item, away: &Away) {
    if !is_step_free(s, item) || s.cloud.desk.is_converting(item.id) {
        return;
    }
    let Some(pieces) = s.cloud.desk.known(item).joined.clone() else { return join(s, item, away.parts) };
    match pieces.iter().position(|piece| piece.sound.is_none()) {
        Some(at) => convert(s, item, at, &pieces[at].wav),
        None => place(s, item, pieces),
    }
}

fn format(item: &Item) -> &str {
    item.params["output_format"].as_str().unwrap_or("wav")
}

fn folder(s: &mut AppState, id: u64) -> Option<FullPath> {
    let folder = away::folder(s, id);
    if folder.is_none() {
        hold(s, id, t("cloud.unwritable"));
    }
    folder
}

fn join(s: &mut AppState, item: &Item, parts: u32) {
    let Some(folder) = folder(s, item.id) else { return };
    let text = item.params["text"].as_str().unwrap_or(&item.text).to_owned();
    #[cfg(test)]
    let most = s.cloud.desk.most_bytes.unwrap_or(fetch::MOST_BYTES);
    #[cfg(not(test))]
    let most = fetch::MOST_BYTES;
    // The server may still list a part that was cut off here. Nothing can be fetched once it lists none.
    let is_gone = s.cloud.desk.known(item).gone.is_some();
    let sizes = item.away.as_ref().filter(|_| !is_gone).map(bring::saved_sizes).unwrap_or_default();
    let work = move |_: &dyn Cloud, _: &Gauge| {
        bring::are_whole(&folder, &sizes)?;
        Ok(join_in(&folder, parts, &text, most))
    };
    let (id, converts) = (item.id, format(item) != "wav");
    desk::run(s, At::Step(id), work, move |s, joined| match joined {
        Err(cut) => {
            bring::is_cut(s, id, cut);
            not_joined(s, id, &io::ErrorKind::NotFound.into());
        }
        Ok(Ok(files)) => {
            let piece = |(wav, sidecar): (String, String)| {
                let sound = (!converts).then(|| wav.clone());
                Piece { wav, sidecar, sound, unconverted: None }
            };
            if let Some(known) = known(s, id) {
                known.joined = Some(files.into_iter().map(piece).collect());
            }
            note(s, id, |away| away.held = None);
        }
        Ok(Err(e)) => not_joined(s, id, &e),
    });
}

fn delete_joined(folder: &FullPath) {
    for entry in std::fs::read_dir(folder).into_iter().flatten().flatten() {
        if entry.file_name().to_string_lossy().starts_with("joined") {
            let _ = std::fs::remove_file(entry.path());
        }
    }
}

/// The names of the joined sounds and their sidecars: one, or more when one cannot hold `most` bytes of samples.
fn join_in(folder: &FullPath, parts: u32, text: &str, most: u64) -> io::Result<Vec<(String, String)>> {
    let files = |kind: usize| -> io::Result<Vec<PathBuf>> {
        (0..parts).map(|at| Ok(folder.child(&names(at)[kind])?.to_path_buf())).collect()
    };
    let (sounds, sidecars) = (files(0)?, files(1)?);
    if !sounds.iter().chain(&sidecars).all(|file| file.is_file()) {
        return Err(io::ErrorKind::NotFound.into());
    }
    // A disk that was full for the last join has their room.
    delete_joined(folder);
    // `pieces` refuses parts whose comments differ.
    let (tag, first) = (fetch::comment(&sounds[0])?, fetch::read_sidecar(&sidecars[0])?);
    let of_license = first["licence"].as_str().map(|license| format!("{}, licence {license}", fetch::AI_TAG));
    if tag.is_none() || tag != of_license {
        let why = format!("the sound's comment is {tag:?}, its sidecar's license {}", first["licence"]);
        return Err(io::Error::new(io::ErrorKind::InvalidData, why));
    }
    let pieces = fetch::pieces(&sounds, most)?;
    let mut joined = Vec::new();
    for (at, piece) in pieces.iter().cloned().enumerate() {
        let is_all = pieces.len() == 1;
        let stem = if is_all { "joined".to_owned() } else { format!("joined-{}", at + 1) };
        let (wav, sidecar) = (format!("{stem}.wav"), format!("{stem}.result.json"));
        let (sounds, sidecars) = (&sounds[piece.clone()], &sidecars[piece]);
        let duration_s = fetch::join_wavs(sounds, &folder.child(&wav)?)?;
        let text = if is_all { text.to_owned() } else { text_of(sidecars)? };
        let mut about = fetch::sidecar_of_all(sounds, sidecars, duration_s, &text)?;
        // Results shows the newest first and goes on from a time: the first piece is on top, no two are of one time.
        if let Some(created) = first["created"].as_f64() {
            about["created"] = json!(created - at as f64 / 1000.0);
        }
        // Beside the sound: the engine takes the license from it when it cannot read the sound's comment.
        folder.child(&sidecar)?.write_whole(serde_json::to_vec(&about)?)?;
        joined.push((wav, sidecar));
    }
    Ok(joined)
}

/// What the parts were asked to say: joined, they are the text again.
fn text_of(sidecars: &[PathBuf]) -> io::Result<String> {
    let text = |sidecar: &PathBuf| Ok(fetch::read_sidecar(sidecar)?["text"].as_str().unwrap_or_default().to_owned());
    sidecars.iter().map(text).collect()
}

pub(super) fn not_joined(s: &mut AppState, id: u64, e: &io::Error) {
    eprintln!("mimvox: the parts of a cloud result were not joined: {e}");
    if away::data(s).is_none_or(|data| !data.is_dir()) {
        return hold(s, id, t("cloud.unwritable"));
    }
    let Some(known) = known(s, id) else { return };
    // Nothing is listed after a restart: the parts were not checked in this run.
    let is_checked = !known.listed.is_empty() || known.gone.is_some();
    match e.kind() {
        io::ErrorKind::NotFound => bring::fetch_again(s, id),
        io::ErrorKind::InvalidData | io::ErrorKind::UnexpectedEof if !is_checked => bring::fetch_again(s, id),
        io::ErrorKind::InvalidData | io::ErrorKind::UnexpectedEof | io::ErrorKind::FileTooLarge => {
            known.unjoinable = true;
            fails(s, id, t("cloud.join_failed"));
        }
        // A full disk, for one: it can go away by itself.
        _ => hold(s, id, t("cloud.unwritable")),
    }
}

fn convert(s: &mut AppState, item: &Item, at: usize, wav: &str) {
    if !is_ready(s) {
        let why = engine_wait(s);
        return note(s, item.id, |away| away.held = Some(why));
    }
    let Some(folder) = folder(s, item.id) else { return };
    let Ok(wav) = folder.child(wav) else { return };
    // The quality that the engine saves its own results with.
    let params = json!({ "path": wav, "format": format(item), "quality": "high" });
    let Some(request) = shell::request(s, "audio.export", params) else { return };
    let reference = item.away.as_ref().map(|away| away.reference.clone()).unwrap_or_default();
    s.cloud.desk.converting.push(Converting { id: item.id, at, reference, request });
    note(s, item.id, |away| away.held = None);
}

pub(super) fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    let converting = &mut s.cloud.desk.converting;
    match msg {
        EngineMsg::Exited { .. } => converting.clear(),
        EngineMsg::Response { id, result } => {
            if let Some(at) = converting.iter().position(|one| one.request == *id) {
                let one = converting.swap_remove(at);
                converted(s, &one, result);
            }
        }
        _ => {}
    }
}

fn converted(s: &mut AppState, one: &Converting, result: &Result<Value, EngineError>) {
    let is_it =
        |item: &&Item| item.made_elsewhere() && item.away.as_ref().is_some_and(|away| away.reference == one.reference);
    if s.queue.get(one.id).filter(is_it).is_none() {
        return;
    }
    let folder = away::folder(s, one.id);
    let made = |answer: &Value| {
        let name = PathBuf::from(answer["path"].as_str()?).file_name()?.to_str()?.to_owned();
        folder?.child(&name).is_ok_and(|file| file.is_file()).then_some(name)
    };
    let ready = match result {
        Ok(answer) => made(answer).ok_or_else(|| t("errors.unknown")),
        Err(e) => Err(errors::say(e)),
    };
    let piece = known(s, one.id).and_then(|known| known.joined.as_mut()?.get_mut(one.at));
    if let Some(piece) = piece {
        (piece.sound, piece.unconverted) = match ready {
            Ok(sound) => (Some(sound), None),
            Err(why) => (Some(piece.wav.clone()), Some(why)),
        };
    }
}

fn place(s: &mut AppState, item: &Item, pieces: Vec<Piece>) {
    let Some(folder) = folder(s, item.id) else { return };
    let Some(data) = away::data(s) else { return };
    let (id, voice) = (item.id, (item.voice_id.clone(), item.voice.clone()));
    let unconverted = pieces.iter().find_map(|piece| piece.unconverted.clone());
    let files: Vec<_> = pieces.into_iter().filter_map(|piece| Some((piece.sound?, piece.sidecar))).collect();
    let work = move |_: &dyn Cloud, _: &Gauge| {
        for (sound, _) in &files {
            // The server deletes its copies once the app has the result, and the engine does not wait for the disk.
            sync_file(&folder.child(sound)?.open_with(File::options().write(true))?)?;
        }
        bring::place(&data, &folder, &files, voice)
    };
    desk::run(s, At::Step(id), work, move |s, placed| match placed {
        Ok(placed) => {
            bring::lands(s, id, placed);
            if let Some(why) = unconverted {
                shell::toast(s, Tone::Danger, why);
            }
        }
        Err(e) => {
            eprintln!("mimvox: a joined result was not put in place: {e}");
            use io::ErrorKind::{InvalidData, NotFound, UnexpectedEof};
            let is_lost = matches!(e.kind(), NotFound | InvalidData | UnexpectedEof);
            if let Some(known) = known(s, id).filter(|_| is_lost) {
                known.joined = None;
            }
            hold(s, id, t("cloud.unwritable"));
        }
    });
}
