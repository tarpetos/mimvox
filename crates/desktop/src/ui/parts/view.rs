//! The parts of the open result, in place of Speak's text.

use super::{
    again, counts, focus, from_queue, lock, notice, playing, save, scale, selection, state, takes, turn, unsaid,
};
use crate::engine::protocol::PartsRecord;
use crate::i18n::{t, tf};
use crate::state::AppState;
use crate::ui::components::{Button, TextArea, glass_panel, icon_button, icons};
use crate::ui::marks;
use crate::ui::speak::{generate, stress_key};
use crate::ui::textbox::{step_buttons, stress_button, with_tools};
use crate::ui::theme::{Palette, radius, ty};
use rune::{Current, Cx, El, GrowthSpec, ScrollSpec, TextEdit, col, el, row, text};
use std::borrow::Cow;

/// Every closed row, so that the place of one follows from its number. An open one has it above its text box.
pub(super) const ROW_H: f32 = 44.0;
pub(super) const GAP: f32 = 6.0;
/// What a row begins with, before its checkbox.
const HEAD_LEFT: f32 = 8.0;
/// The line of tools under the text of the open part.
const TOOLS_H: f32 = 32.0;
/// The longest sentence of the engine has two lines in it.
const SAID_W: f32 = 200.0;
/// A digit of [`ty::NUM`] is 6.9 wide.
const DIGIT_W: f32 = 7.0;

pub fn view(s: &AppState, p: Palette, cx: &mut Cx<AppState>) -> Option<El> {
    let open = s.parts.open.as_ref()?;
    let record = &open.record;
    let head = row()
        .w_full()
        .gap(10.0)
        .center_y()
        .child(icon_button(p, "parts-back", &icons::ARROW_LEFT, &t("parts.back"), super::back))
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(2.0)
                .child(text(t("parts.title")).font(ty::TITLE).color(p.text).wrap())
                .child(text(t("parts.hint")).font(ty::CAPTION).color(p.text_dim).wrap()),
        )
        .child(playing::run_button(s, p));
    let number_w = (record.segments.len().to_string().len() as f32 * DIGIT_W).max(20.0);
    // The rows above the first one built are no part of `parts-rows`, but its end is that of the list.
    let end = cx.layout_with("parts-rows", |[_, y, _, h]| y + h);
    let (top, seen) = cx.layout_with("parts-list", |[_, y, _, h]| (y, h)).unwrap_or_default();
    let all = end.map_or(0.0, |end| end - top);
    let places = scale::Places { count: record.segments.len(), open: s.parts.part, all, top, seen };
    // Rune measures only the rows that it builds, and the window can change the height of the open one meanwhile.
    let unbuilt = s.parts.part.filter(|number| cx.layout_with(&format!("part{number}"), |_| ()).is_none());
    let open_h = unbuilt.and_then(|_| cx.layout_with("parts-open-size", |[_, _, _, h]| ROW_H + h));
    let open_size = unbuilt.map(|number| {
        let text = TextEdit::new(s.parts.text.edit.text.as_str());
        // Only as high as the tools: a second button with the key of one could get its focus.
        let tools = el().h(TOOLS_H);
        let takes = takes::list_h(s, number).map(|h| el().h(h));
        body(text_box("parts-open-text", &text, number, false).build(p), tools)
            .children(takes)
            .key("parts-open-size")
            .pin(Some(0.0), Some(0.0), Some(scale::W + 8.0), None)
            .inert()
            .opacity(0.0)
            .a11y_hidden()
    });
    let rows = col()
        .key("parts-rows")
        .w_full()
        .gap(GAP)
        .growth(GrowthSpec::default())
        .virtual_rows(
            record.segments.len(),
            ROW_H,
            |_: &AppState, i| Cow::Owned(format!("part{}", i + 1)),
            move |s: &AppState, i| {
                let open = s.parts.open.as_ref().filter(|open| i < open.record.segments.len());
                open.map_or_else(el, |open| part_row(s, p, &open.record, i + 1, number_w, places, unbuilt.is_some()))
            },
        )
        // The keys never change.
        .virtual_rows_version(())
        // Otherwise a row that closes outside the screen would stay as high as it was when it was seen last.
        .virtual_row_heights(move |s: &AppState, i| if s.parts.part == Some(i + 1) { open_h } else { Some(ROW_H) })
        .virtual_row_heights_version((s.parts.part, open_h.map(f32::to_bits)));
    let list = col()
        .key("parts-list")
        .grow(1.0)
        .min_w(0.0)
        .h_full()
        .scroll(ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(14.0)
        .scroll_margin(14.0)
        .on_scroll_offset({
            let thumb = s.parts.thumb.clone();
            move |at| thumb.follow(at)
        })
        // The list ends here at once when a row opens, so the End key does not stop where the row has glided so far.
        .child(el().key("parts-end").pin(Some(0.0), Some(all), None, None).size(1.0, 0.0))
        .child(rows);
    // Rune keeps the scroll position of a list by its keys.
    let list = row()
        .key(format!("parts-of-{}", s.parts.opening))
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .gap(8.0)
        .focus_return("parts-back")
        .on_mount({
            let last = s.parts.scrolled();
            move |s, tx| from_queue::scroll(s, tx, last)
        })
        .child(focus::landing(s.parts.opening))
        .children(open_size)
        .child(list);
    let list = if all > seen + 0.5 { list.child(scale::scale(s, p, places)) } else { list.pr(scale::W + 8.0) };
    let panel = glass_panel(p).padding(22.0).key("parts-view").grow(1.0).min_w(0.0).h_full().gap(12.0);
    let select_all = row().pl(HEAD_LEFT).child(selection::select_all(s, p));
    let foot = row().w_full().flex_wrap().justify_end().center_y().gap(8.0);
    let buttons = row().gap(8.0).child(again::button(s, p)).child(save::button(s, p));
    let foot = foot.child(counts::line(s, p, places)).child(buttons);
    let panel = panel.child(head).children(notice::line(s, p)).child(select_all).child(list).child(foot);
    Some(panel.on_key_preview(focus::space_of_the_player))
}

fn part_row(
    s: &AppState,
    p: Palette,
    record: &PartsRecord,
    number: usize,
    number_w: f32,
    places: scale::Places,
    unbuilt: bool,
) -> El {
    let open = s.parts.part == Some(number);
    let line = s.parts.chosen_text(number).unwrap_or_default().split_whitespace().collect::<Vec<_>>().join(" ");
    let marks = marks::spans_in(s, p, &line, &record.settings.model);
    let lock = lock::of(s, number);
    let said = match lock.and_then(lock::Lock::says) {
        Some(said) => Some((said, p.accent)),
        None => turn::why_skipped(s, number).map(|why| (why, p.warn)),
    };
    let state = state::of(s, number).filter(|_| said.is_none());
    let called = state.map_or_else(|| line.clone(), |state| format!("{}, {line}", state.says()));
    let opener = row()
        .key(format!("part-open{number}"))
        .role("button")
        .label(tf("parts.part", &[("n", &number), ("text", &called)]))
        .expanded(open)
        .focusable(true)
        .h(32.0)
        .center_y()
        .grow(1.0)
        .min_w(0.0)
        .on_press_tx(move |s, tx| {
            super::press(s, number);
            tx.scroll_into_view_in("parts-list", format!("part{number}"));
        })
        .child(
            text(line)
                .key("part-name")
                .font(ty::BODY)
                .color(if open { p.text_dim } else { p.text })
                .spans(marks)
                .truncate()
                .a11y_hidden(),
        );
    let heard = playing::heard(s).is_some_and(|((part, _), _)| part == number);
    let opener = if heard { opener.current(Current::True) } else { opener };
    let play = playing::part_button(s, p, number);
    let head = row()
        .w_full()
        .h(ROW_H)
        .pl(HEAD_LEFT)
        .pr(12.0)
        .gap(10.0)
        .center_y()
        .child(focus::keep(selection::checkbox(s, p, number), "select", number, places, s.parts.opening))
        .child(row().w(number_w).justify_end().child(text(number.to_string()).font(ty::NUM).color(p.text_faint)))
        .child(focus::keep(play, "play", number, places, s.parts.opening))
        .child(focus::keep(opener, "open", number, places, s.parts.opening))
        .children(unsaid::mark(s, p, number))
        .children(said.map(|(said, ink)| {
            text(said).key(format!("part-said{number}")).font(ty::CAPTION).color(ink).max_lines(2).max_w(SAID_W)
        }))
        .children(state.map(|state| state.label(p, number)))
        .children(s.parts.length(number).map(|s| takes::length(p, s).key(format!("part-length{number}"))));
    let selected = s.parts.selection.has(number);
    let border = match (open, selected) {
        (true, _) => p.accent.alpha(0.6),
        (false, true) => p.accent.alpha(0.3),
        (false, false) => p.well_rim.alpha(p.well_rim.a * 1.3),
    };
    col()
        .w_full()
        .radius(radius::CARD)
        .fill(if selected { p.accent.alpha(0.07) } else { p.glass })
        .border(1.0, border)
        .child(head)
        .children(open.then(|| {
            let field = text_box("part-text", &s.parts.text.edit, number, unbuilt).read_only(lock.is_some());
            let field = with_tools(field, s, p).build(p);
            // The other rows have no tools, so the focus goes to the line of one.
            let kept = |tool| focus::keep(tool, "open", number, places, s.parts.opening);
            let tools = row().w_full().h(TOOLS_H).gap(8.0).center_y();
            let shown = s.text_box();
            let steps = shown.iter().flat_map(|shown| step_buttons(s, p, shown));
            let stress = shown.as_ref().and_then(|shown| stress_button(s, p, shown));
            let buttons = steps.chain(stress).chain([marks::button(s, p)]);
            let row_drawn = s.parts.row();
            let button = Button::new(t("parts.make_again")).primary().small().icon(&icons::REFRESH);
            let button = notice::make_again(s, button, lock.is_some())
                .key(format!("part-again{number}"))
                .on_press_tx(move |s, tx| {
                    if s.parts.row() != row_drawn {
                        return;
                    }
                    if let Some(next) = again::press(s) {
                        tx.focus_when_shown(next, tx.by_keys());
                    }
                })
                .build(p)
                .label(s.parts.tool_name(t("parts.make_again")));
            let tools = tools.children(buttons.map(kept)).child(el().grow(1.0)).child(kept(button));
            body(field, tools).children(takes::list(s, p, number, kept))
        }))
        // Last, as Rune finds what has the focus by its place among the others.
        .children(heard.then(|| playing::mark(p, number)))
}

/// What an open row has under its line.
fn body(field: El, tools: El) -> El {
    col().w_full().pt(2.0).pb(12.0).pl(42.0).pr(12.0).gap(10.0).child(field).child(tools)
}

fn text_box<'a>(key: &str, edit: &'a TextEdit, number: usize, unbuilt: bool) -> TextArea<'a> {
    TextArea::new(key, edit, |s| &mut s.parts.text.edit)
        .label(tf("parts.text_of", &[("n", &number)]))
        .on_submit(generate)
        .on_key(move |s, key, tx| stress_key(s, key, tx) || unbuilt && focus::tab_from_text(s, key, tx, number))
        .grow_lines(2, 10)
}
