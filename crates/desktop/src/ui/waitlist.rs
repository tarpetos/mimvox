use super::components::{Button, icon_button, icons};
use super::theme::{Palette, ty};
use crate::i18n::t;
use crate::state::AppState;
use rune::{El, row, text};
use serde_json::json;

const PAGE: &str = "https://hevlich.com/mimvox/waitlist";

/// Local work shorter than this gets no teaser.
pub const LONG_JOB_S: f32 = 30.0 * 60.0;

pub struct WaitlistState {
    hidden: bool,
}

impl Default for WaitlistState {
    fn default() -> Self {
        let hidden = super::onboarding::setting("waitlist_hidden").and_then(|v| v.as_bool()).unwrap_or(false);
        WaitlistState { hidden }
    }
}

/// `from` names the screen in the page's address; nothing else is sent, and only when the link is pressed.
pub fn teaser(s: &AppState, p: Palette, from: &'static str, msg: String) -> Option<El> {
    if s.waitlist.hidden {
        return None;
    }
    Some(
        row()
            .key(format!("waitlist-{from}"))
            .w_full()
            .gap(10.0)
            .center_y()
            .child(text(msg).font(ty::CAPTION).color(p.text_dim).wrap().grow(1.0).min_w(0.0))
            .child(
                Button::new(t("waitlist.join"))
                    .primary()
                    .small()
                    .icon(&icons::SPARKLE)
                    .key(format!("waitlist-join-{from}"))
                    .on_press_tx(move |_, tx| {
                        let _ = tx.open_url(&format!("{PAGE}?from={from}"));
                    })
                    .build(p),
            )
            .child(icon_button(p, &format!("waitlist-hide-{from}"), &icons::CLOSE, &t("waitlist.hide"), hide)),
    )
}

fn hide(s: &mut AppState) {
    s.waitlist.hidden = true;
    super::onboarding::save_setting("waitlist_hidden", json!(true));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_teaser_is_gone_once_hidden() {
        let mut s = AppState::default();
        let p = Palette::new();
        assert!(teaser(&s, p, "book", "x".into()).is_some());
        s.waitlist.hidden = true;
        assert!(teaser(&s, p, "book", "x".into()).is_none());
    }
}
