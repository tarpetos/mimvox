use super::Where;
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::components::{dropdown, icon_el, icons, radio_line, radio_row, with_coin};
use crate::ui::license;
use crate::ui::shell;
use crate::ui::speak;
use crate::ui::theme::{Palette, ty};
use rune::{El, Icon, Side, el, row, text};

/// A second press of a double click comes sooner than this.
const PRESS_DELAY_S: f64 = 0.5;

/// Whether a press now was meant for what stood there before `changed_at`.
pub fn is_too_soon(s: &AppState, changed_at: f64) -> bool {
    shell::clock_now(s) - changed_at < PRESS_DELAY_S
}

/// A part of the time of a place.
pub struct Part {
    pub glyph: &'static Icon,
    pub said: String,
}

pub struct Row {
    pub place: Where,
    pub title: String,
    pub time: Option<String>,
    /// Where the time goes; empty when it all goes to one part.
    pub split: Vec<Part>,
    /// `None` while the place does not take the job: it cannot be chosen, and is grayed if `off` does not say why.
    pub cost: Option<String>,
    /// Why the place cannot be chosen.
    pub off: Option<String>,
}

pub fn chip(
    p: Palette,
    key: &str,
    glyph: &'static rune::Icon,
    label: String,
    open: impl Fn(&mut AppState) + 'static,
) -> El {
    let what = t("away.where");
    let a11y = if label == what { what } else { format!("{what}: {label}") };
    dropdown(p, key, glyph, text(label), a11y, true, open)
}

fn total(p: Palette, time: String) -> El {
    let time = text(time).font(ty::TITLE).color(p.text).wrap().a11y_hidden();
    row().gap(6.0).center_y().child(icon_el(&icons::CLOCK, 14.0, p.text).a11y_hidden()).child(time)
}

fn split_line(p: Palette, parts: &[Part]) -> Option<El> {
    let part = |part: &Part| {
        let said = text(part.said.clone()).font(ty::CAPTION).color(p.text_dim).a11y_hidden();
        row().gap(4.0).center_y().child(icon_el(part.glyph, 12.0, p.text_dim).a11y_hidden()).child(said)
    };
    (!parts.is_empty()).then(|| row().w_full().gap(8.0).flex_wrap().children(parts.iter().map(part)))
}

/// One radio row per place, then `footer`.
#[allow(clippy::too_many_arguments)]
pub fn menu(
    p: Palette,
    key: &str,
    (anchor, side): (&str, Side),
    rows: &[Row],
    chosen: Option<Where>,
    pick: impl Fn(&mut AppState, Where) + Clone + 'static,
    close: impl Fn(&mut AppState) + 'static,
    footer: El,
) -> El {
    let rows = rows.iter().map(|row| {
        let place = row.place;
        let key = match place {
            Where::Here => format!("{key}-here"),
            Where::Cloud { tier } => format!("{key}-cloud-{tier}"),
        };
        let split = row.split.iter().map(|part| part.said.as_str()).collect::<Vec<_>>().join(" · ");
        let split = Some(split).filter(|split| !split.is_empty());
        let said = [Some(row.title.clone()), row.cost.clone(), row.time.clone(), split, row.off.clone()];
        let said: Vec<_> = said.into_iter().flatten().collect();
        let time = row.time.clone().map(|time| total(p, time));
        let off = row.off.clone().map(|off| radio_line(off, p.text_dim));
        let subs = time.into_iter().chain(split_line(p, &row.split)).chain(off);
        let cost = row.cost.clone().map(|cost| {
            let cost = text(cost).font(ty::LABEL).a11y_hidden();
            match place {
                Where::Here => cost.color(p.text),
                Where::Cloud { .. } => with_coin(cost, 14.0, p.text),
            }
        });
        let dim = if row.cost.is_some() || row.off.is_some() { 1.0 } else { license::GRAYED };
        let pick = pick.clone();
        let on_pick = (row.off.is_none() && row.cost.is_some()).then_some(move |s: &mut AppState| pick(s, place));
        radio_row(p, &key, Some(place) == chosen, row.title.clone(), cost, subs, on_pick)
            .label(said.join(", "))
            .opacity(dim)
    });
    let footer = el().w_full().px(6.0).pt(8.0).child(footer);
    speak::model_menu(p, key, (anchor.to_owned(), side), 400.0, close, rows.chain([footer]))
}
