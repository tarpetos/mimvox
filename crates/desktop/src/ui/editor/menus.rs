use super::super::components::{glass_edge, icon_el, icons, menu_panel, popover};
use super::super::theme::{Palette, motion, radius, ty};
use super::super::{redub, setuprun, shell};
use super::model::Spot;
use super::*;
use rune::{Align, El, Side, Transition, col, el, row, text};

/// Where the right mouse button was pressed.
const POINT: &str = "ed-menu-at";
const MENU_W: f32 = 240.0;

pub(in crate::ui) fn overlays(s: &AppState, p: Palette) -> Vec<El> {
    let open = |menu: Option<El>| menu.filter(|_| shown(s));
    [open(export_menu(s, p)), open(context_menu(s, p)), open(voice_menu(s, p))].into_iter().flatten().collect()
}

fn item(p: Palette, key: &str, label: String, glyph: &'static rune::Icon, f: impl Fn(&mut AppState) + 'static) -> El {
    row()
        .key(key.to_owned())
        .role("menuitem")
        .label(label.clone())
        .w_full()
        .h(36.0)
        .px(10.0)
        .gap(10.0)
        .center_y()
        .radius(radius::CONTROL)
        .hover(p.glass_hover)
        .focusable(true)
        .motion(motion::UI)
        .on_press(f)
        .child(icon_el(glyph, 16.0, p.accent))
        .child(text(label).font(ty::LABEL).color(p.text).a11y_hidden())
}

fn export_menu(s: &AppState, p: Palette) -> Option<El> {
    if !s.redub.editor.export_menu || !shown(s) || redub::rendering(s).is_some() {
        return None;
    }
    let export = |video: bool| {
        move |s: &mut AppState| {
            editor(s).export_menu = false;
            redub::export_tracks(s, video);
        }
    };
    let items = col()
        .w_full()
        .role("menu")
        .gap(2.0)
        .child(item(p, "export-video", t("formats.group_video"), &icons::VIDEO, export(true)))
        .child(item(p, "export-audio", t("formats.group_audio"), &icons::VOLUME, export(false)));
    let close = |s: &mut AppState| editor(s).export_menu = false;
    Some(popover(p, "ed-export-menu", "ed-export", 180.0, Align::End, close, items))
}

/// A point of the window that a menu opens at.
fn point([x, y]: [f32; 2]) -> El {
    el().key(POINT).pin(Some(x), Some(y), None, None).size(1.0, 1.0)
}

fn context_menu(s: &AppState, p: Palette) -> Option<El> {
    let e = &s.redub.editor;
    let menu = e.menu.as_ref()?;
    let close = |s: &mut AppState| editor(s).menu = None;
    let does = |f: fn(&mut AppState)| {
        move |s: &mut AppState| {
            close(s);
            f(s);
        }
    };
    let at = menu.at;
    let voice = |spot: Option<Spot>| {
        move |s: &mut AppState| {
            let e = &s.redub.editor;
            let order = spot.as_ref().map_or_else(|| e.picked_order(), |spot| e.order(spot, None));
            ask_voice(s, order, Err(at));
        }
    };
    let part = e.picked_part();
    let add_at = |time: f64| {
        let track = menu.spot.as_ref()?.track.clone();
        Some(item(p, "menu-add", t("editor.add_audio_here"), &icons::PLUS, move |s| {
            close(s);
            choose_audio(s, To::Row(track.clone()), Some(time));
        }))
    };
    let items: Vec<El> = match &e.picked {
        Some(Picked::Part(part)) => {
            let plays = e.sounds(&Heard::Part(part.clone()));
            let voiced = e.picked_order().is_some();
            let play = || item(p, "menu-play", t("editor.play_part"), &icons::PLAY, does(play_picked));
            let change = || item(p, "menu-voice", t("editor.change_voice_ask"), &icons::USER, voice(None));
            [
                plays.then(play),
                voiced.then(change),
                add_at(part.from),
                Some(item(p, "menu-cut", t("editor.cut"), &icons::TRASH, does(delete_picked))),
            ]
            .into_iter()
            .flatten()
            .collect()
        }
        Some(Picked::Clip { spot, .. }) => {
            let added = e.row(spot).is_none_or(|row| row.voice.is_none());
            let voiced = added && e.order(spot, None).is_some();
            let replaced = spot.clone();
            let change =
                || item(p, "menu-voice", t("editor.change_voice_ask"), &icons::USER, voice(Some(spot.clone())));
            [
                part.map(|_| item(p, "menu-play", t("editor.play_audio"), &icons::PLAY, does(play_picked))),
                Some(item(p, "menu-replace", t("editor.replace_ask"), &icons::SWAP, move |s| {
                    close(s);
                    replace_sound(s, &replaced, Err(at));
                })),
                voiced.then(change),
                Some(item(p, "menu-cut", t("editor.delete"), &icons::TRASH, does(delete_picked))),
            ]
            .into_iter()
            .flatten()
            .collect()
        }
        None => add_at(menu.time).into_iter().collect(),
    };
    let all = Some(0.0);
    let scrim = el()
        .key("ed-menu-scrim")
        .pin(all, all, all, all)
        .on_press(close)
        .on_secondary_press(move |s: &mut AppState, _, _| close(s));
    let panel = menu_panel(p)
        .key("ed-menu")
        .role("menu")
        .w(MENU_W)
        .padding(6.0)
        .gap(2.0)
        .radius(radius::CARD)
        .on_press(|_: &mut AppState| {})
        .anchored_fit(POINT, Side::Bottom, Align::Start, 2.0)
        .transition(Transition::scale(0.98))
        .children(items);
    let layer = el().key("ed-menu-layer").pin(all, all, all, all);
    Some(layer.child(scrim).child(point(menu.at)).child(glass_edge(p, panel)))
}

fn voice_menu(s: &AppState, p: Palette) -> Option<El> {
    let menu = s.redub.editor.voices.as_ref()?;
    let voice = menu.lacks.as_ref().and_then(|id| s.shell.voices.iter().find(|v| v.id == *id));
    let lacks = voice.filter(|v| redub::convert_lacks(s, Some(v)).is_some());
    let content = match lacks {
        Some(v) => {
            let module = redub::convert_module(Some(v));
            let title = tf("editor.voice_needs", &[("voice", &v.name)]);
            col()
                .w_full()
                .gap(12.0)
                .child(text(title).key("ed-voice-needs-name").font(ty::LABEL).color(p.text).wrap())
                .child(setuprun::install_card(s, p, module, ""))
        }
        None => col()
            .w_full()
            .gap(6.0)
            .child(text(t("editor.choose_voice")).font(ty::LABEL).color(p.text).wrap().px(12.0))
            .children(s.redub.editor.making.is_none().then(|| {
                item(p, "ed-voice-file", t("editor.voice_from_file"), &icons::FOLDER, from_file::choose)
                    .help(t("editor.voice_from_file_help"))
            }))
            .child(shell::voice_list(s, p, "ed-pick", true, choose_voice)),
    };
    let close = |s: &mut AppState| editor(s).voices = None;
    let (anchor, at) = match &menu.under {
        Ok(key) => (key.as_str(), None),
        Err(at) => (POINT, Some(point(*at))),
    };
    let w = if lacks.is_some() { 600.0 } else { 340.0 };
    let menu = popover(p, "ed-voices", anchor, w, Align::Start, close, content);
    Some(el().pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0)).children(at).child(menu))
}
