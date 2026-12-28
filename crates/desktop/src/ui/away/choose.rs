use super::Where;
use crate::i18n::t;
use crate::state::AppState;
use crate::ui::components::{dropdown, radio_row, with_coin};
use crate::ui::licence;
use crate::ui::shell;
use crate::ui::speak;
use crate::ui::theme::{Palette, ty};
use rune::{El, Side, el, text};

/// A second press of a double click comes sooner than this.
const PRESS_DELAY_S: f64 = 0.5;

/// Whether a press now was meant for what stood there before `changed_at`.
pub fn is_too_soon(s: &AppState, changed_at: f64) -> bool {
    shell::clock_now(s) - changed_at < PRESS_DELAY_S
}

pub struct Row {
    pub place: Where,
    pub title: String,
    pub time: Option<String>,
    /// Where the time goes.
    pub split: Option<String>,
    /// `None` while the place does not take the job: it cannot be chosen.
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
    let a11y = format!("{}: {label}", t("away.where"));
    dropdown(p, key, glyph, text(label), a11y, true, open)
}

/// One radio row per place, then `footer`.
#[allow(clippy::too_many_arguments)]
pub fn menu(
    p: Palette,
    key: &str,
    (anchor, side): (&str, Side),
    rows: &[Row],
    chosen: Where,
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
        let lines = [(&row.time, p.text_dim), (&row.split, p.text_dim), (&row.off, p.text_dim)];
        let subs = || lines.into_iter().filter_map(|(line, ink)| Some((line.clone()?, ink)));
        let said = std::iter::once(row.title.clone()).chain(subs().map(|(line, _)| line)).chain(row.cost.clone());
        let said: Vec<_> = said.collect();
        let cost = row.cost.clone().map(|cost| {
            let cost = text(cost).font(ty::LABEL).a11y_hidden();
            match place {
                Where::Here => cost.color(p.text),
                Where::Cloud { .. } => with_coin(cost, 14.0, p.text),
            }
        });
        let dim = if row.cost.is_some() { 1.0 } else { licence::GREYED };
        let pick = pick.clone();
        let on_pick = (row.off.is_none() && row.cost.is_some()).then_some(move |s: &mut AppState| pick(s, place));
        radio_row(p, &key, place == chosen, row.title.clone(), subs(), on_pick)
            .label(said.join(", "))
            .opacity(dim)
            .children(cost)
    });
    let footer = el().w_full().px(6.0).pt(8.0).child(footer);
    speak::model_menu(p, key, (anchor.to_owned(), side), 400.0, close, rows.chain([footer]))
}
