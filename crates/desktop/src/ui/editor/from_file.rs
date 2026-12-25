//! A new voice from a recording, made for a track.
use super::super::{errors, record};
use super::*;
use serde_json::Value;

enum Step {
    Create,
    Clean { voice: String },
    Save { voice: String },
    List { voice: String },
}

pub(super) struct Making {
    /// `None` while the voices are listed.
    req: Option<u64>,
    step: Step,
    pub(super) name: String,
    file: FullPath,
    /// The menu the file was chosen in, and the project it is of.
    asked: VoiceMenu,
    project: String,
}

pub(super) fn choose(s: &mut AppState) {
    if s.redub.editor.picking || s.redub.editor.making.is_some() || s.shell.scripted() {
        return;
    }
    let Some(asked) = editor(s).voices.take() else { return };
    editor(s).picking = true;
    let exts = formats::import_extensions(s);
    let (title, filter) = (t("dialog.voice_recordings_title"), t("dialog.filter_audio_video"));
    std::thread::spawn(move || {
        let choice = rfd::FileDialog::new().set_title(title).add_filter(filter, &exts).pick_file();
        super::super::events::post(move |s| {
            editor(s).picking = false;
            if let Some(path) = choice {
                super::super::handoff::bring_in(s, vec![path], move |s, files| start(s, asked, files));
            }
        });
    });
}

pub(super) fn start(s: &mut AppState, asked: VoiceMenu, files: Vec<FullPath>) {
    let Some(file) = files.into_iter().next() else { return };
    let Some(project) = s.redub.editor.project.as_ref().map(|p| p.id.clone()) else { return };
    if s.redub.editor.making.is_some() {
        return;
    }
    let personal = redub::file_is_personal(s, &file);
    if let Some(why) = licence::personal_only(s, Item::Result { personal }) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    let name = record::voice_name_of(&file);
    let request = record::create_request(&name, s.record.lang());
    let making = Making { req: None, step: Step::Create, name, file, asked, project };
    send(s, making, request);
    editor(s).reveal = Some(view::job_key(None));
}

pub(super) fn demo(s: &mut AppState, order: Order) {
    let Some(project) = s.redub.editor.project.as_ref().map(|p| p.id.clone()) else { return };
    let Ok(file) = FullPath::full(std::env::temp_dir().join("narrator.mp3")) else { return };
    let asked = VoiceMenu { order, under: Ok(String::new()), lacks: None };
    editor(s).making = Some(Making { req: None, step: Step::Create, name: "narrator".into(), file, asked, project });
}

/// The voice that is being made of a file, as a job on the track that will get it.
pub(super) fn job(s: &AppState, project: &str) -> Option<redub::turn::VoiceJob> {
    let making = s.redub.editor.making.as_ref().filter(|m| m.project == project)?;
    Some(redub::turn::VoiceJob {
        item: None,
        order: making.asked.order.clone(),
        voice: making.name.clone(),
        said: tf("editor.making_voice", &[("name", &making.name)]),
        part: None,
    })
}

fn send(s: &mut AppState, making: Making, (method, params): protocol::Request) {
    match shell::request(s, method, params) {
        Some(req) => editor(s).making = Some(Making { req: Some(req), ..making }),
        None => {
            let why = shell::engine_down(s, t("redub.no_engine"));
            shell::toast(s, Tone::Danger, why);
        }
    }
}

/// False when the answer is to another request.
pub(super) fn on_answer(s: &mut AppState, id: u64, result: &Result<Value, EngineError>) -> bool {
    if s.redub.editor.making.as_ref().is_none_or(|m| m.req != Some(id)) {
        return false;
    }
    let Some(making) = editor(s).making.take() else { return false };
    let text = |v: &Value, at: &str| v.pointer(at).and_then(Value::as_str).map(str::to_owned);
    match (making.step, result) {
        (Step::Create, Ok(v)) => {
            let Some(voice) = text(v, "/voice/id") else {
                shell::toast(s, Tone::Danger, t("record.voice_not_made"));
                return true;
            };
            let request = record::combine_request(&voice, &[making.file.to_path_buf()]);
            send(s, Making { step: Step::Clean { voice }, ..making }, request);
        }
        (Step::Clean { voice }, Ok(v)) => {
            let request = record::add_request(&voice, &text(v, "/path").unwrap_or_default());
            send(s, Making { step: Step::Save { voice }, ..making }, request);
        }
        (Step::Save { voice }, Ok(_)) => {
            editor(s).making = Some(Making { req: None, step: Step::List { voice }, ..making });
            shell::refresh_voices(s);
        }
        (Step::Create, Err(e)) => shell::toast(s, Tone::Danger, errors::say_or(e, &t("record.voice_not_made"))),
        (Step::Clean { voice }, Err(e)) => {
            give_up(s, &voice, Tone::Danger, errors::say_or(e, &t("record.files_unusable")));
        }
        (Step::Save { voice }, Err(e)) => give_up(s, &voice, Tone::Danger, errors::say_or(e, &errors::not_saved())),
        (Step::List { .. }, _) => {}
    }
    true
}

/// The voice goes: nothing can be done with it.
fn give_up(s: &mut AppState, voice: &str, tone: Tone, why: String) {
    let (method, params) = protocol::voices_delete(voice);
    shell::request(s, method, params);
    shell::refresh_voices(s);
    shell::toast(s, tone, why);
}

/// Once the new voice is in the list, the track gets it.
pub(super) fn settle(s: &mut AppState) -> bool {
    let listed = |m: &Making| matches!(m.step, Step::List { .. });
    if !s.redub.editor.making.as_ref().is_some_and(listed) || shell::voices_loading(s) {
        return false;
    }
    let Some(Making { step: Step::List { voice }, name, asked, project, .. }) = editor(s).making.take() else {
        return false;
    };
    let Some(info) = s.shell.voices.iter().find(|v| v.id == voice) else {
        shell::toast(s, Tone::Danger, t("record.voice_not_made"));
        return true;
    };
    if let Some(why) = licence::personal_only(s, Item::Voice(info)) {
        give_up(s, &voice, Tone::Warning, why);
    } else if s.redub.editor.project.as_ref().is_some_and(|p| p.id == project) {
        use_voice(s, asked, &voice);
    } else {
        shell::toast(s, Tone::Success, tf("editor.voice_ready", &[("voice", &name)]));
    }
    true
}
