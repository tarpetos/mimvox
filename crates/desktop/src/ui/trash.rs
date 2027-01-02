use super::components::{Button, Tone, icon_button, icons};
use super::parts;
use super::playbar;
use super::shell;
use super::theme::{Palette, ty};
use crate::engine::EngineMsg;
use crate::i18n::t;
use crate::state::AppState;
use rune::{El, row, text};
use serde::Deserialize;
use serde_json::json;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Speak,
    Redub,
}

/// An `outputs.delete` request waiting for its answer.
struct Pending {
    req: u64,
    kind: Kind,
    /// The card.
    id: u64,
    path: PathBuf,
    /// Of a result of Speak, when its card has it.
    sha256: Option<String>,
}

#[derive(Default)]
pub struct TrashState {
    confirm: Option<(Kind, u64)>,
    pending: Vec<Pending>,
}

fn key(kind: Kind, id: u64) -> String {
    format!("{}{id}", if kind == Kind::Speak { "take" } else { "redub" })
}

pub fn button(p: Palette, kind: Kind, id: u64) -> El {
    icon_button(p, &format!("trash-{}", key(kind, id)), &icons::TRASH, &t("trash.delete_help"), move |s| {
        s.trash.confirm = Some((kind, id))
    })
}

pub(super) fn busy(s: &AppState) -> bool {
    !s.trash.pending.is_empty()
}

pub fn confirming(s: &AppState, kind: Kind, id: u64) -> bool {
    s.trash.confirm == Some((kind, id)) || deleting(s, kind, id)
}

pub(super) fn deleting(s: &AppState, kind: Kind, id: u64) -> bool {
    s.trash.pending.iter().any(|pending| (pending.kind, pending.id) == (kind, id))
}

/// The user here has this file of a result deleted, and the engine has not answered yet.
pub(super) fn deletes(s: &AppState, file: &Path) -> bool {
    s.trash.pending.iter().any(|pending| pending.path == file)
}

/// Those of [`deletes`].
pub(super) fn files(s: &AppState) -> Vec<PathBuf> {
    s.trash.pending.iter().map(|pending| pending.path.clone()).collect()
}

/// `play` is the playback WAV (the same file for a WAV result).
pub fn confirm_row(s: &AppState, p: Palette, kind: Kind, id: u64, path: &Path, play: &Path) -> El {
    let k = key(kind, id);
    if deleting(s, kind, id) {
        return row()
            .key(format!("trash-confirm-{k}"))
            .w_full()
            .h(28.0)
            .center_y()
            .child(text(t("trash.deleting")).font(ty::CAPTION).color(p.text_dim));
    }
    let (path, play) = (path.to_path_buf(), play.to_path_buf());
    row()
        .key(format!("trash-confirm-{k}"))
        .w_full()
        .gap(8.0)
        .center_y()
        .child(text(t("trash.ask")).font(ty::CAPTION).color(p.bad).grow(1.0).min_w(0.0).wrap())
        .child(
            Button::new(t("trash.delete"))
                .danger()
                .small()
                .key(format!("trash-yes-{k}"))
                .on_press(move |s| delete(s, kind, id, &path, &play))
                .build(p),
        )
        .child(
            Button::new(t("trash.cancel"))
                .ghost()
                .small()
                .key(format!("trash-no-{k}"))
                .on_press(|s| s.trash.confirm = None)
                .build(p),
        )
}

pub(super) fn delete(s: &mut AppState, kind: Kind, id: u64, path: &PathBuf, play: &PathBuf) {
    s.trash.confirm = None;
    playbar::stop_path(s, &[path.as_path(), play.as_path()]);
    parts::stop_of(s, |of| of.path == *path);
    let take = s.speak.takes.iter().find(|take| kind == Kind::Speak && take.id == id);
    let sha256 = take.and_then(|take| take.sha256.clone());
    let mut params = json!({ "path": path });
    if play != path {
        params["path_play"] = json!(play);
    }
    match shell::request(s, "outputs.delete", params) {
        Some(req) => s.trash.pending.push(Pending { req, kind, id, path: path.clone(), sha256 }),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("trash.no_engine"))),
    }
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Response { id, result } => {
            let Some(i) = s.trash.pending.iter().position(|pending| pending.req == *id) else { return };
            let Pending { kind, id, path, sha256, .. } = s.trash.pending.remove(i);
            match result {
                Ok(_) if kind == Kind::Redub => super::redub::remove_result(s, id),
                Ok(_) => parts::deleted(s, &path, sha256.as_deref()),
                Err(e) => shell::toast(s, Tone::Danger, super::errors::say_or(e, &t("trash.failed"))),
            }
        }
        // The engine tells every program, also the one that asked for the deletion.
        EngineMsg::Event(ev) if ev.event == "outputs.deleted" => {
            let files = Vec::<PathBuf>::deserialize(&ev.data["paths"]).unwrap_or_default();
            let redubs = s.trash.pending.iter().filter(|own| own.kind == Kind::Redub && files.contains(&own.path));
            for id in redubs.map(|own| own.id).collect::<Vec<_>>() {
                super::redub::remove_result(s, id);
            }
            parts::gone(s, &files, false);
        }
        EngineMsg::Exited { .. } if !s.trash.pending.is_empty() => {
            s.trash.pending.clear();
            shell::toast(s, Tone::Danger, t("trash.engine_stopped"));
        }
        _ => {}
    }
}

pub fn scene_confirm(s: &mut AppState, kind: Kind, id: u64) {
    s.trash.confirm = Some((kind, id));
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[shell::Asked {
    what: "a result deleted",
    ask: |s| s.trash.pending.push(Pending { req: 7, kind: Kind::Speak, id: 1, path: PathBuf::new(), sha256: None }),
    asks: |s| !s.trash.pending.is_empty(),
    waits: Some("modules.busy_saving"),
}];
