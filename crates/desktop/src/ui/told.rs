use std::sync::OnceLock;

use rune::{Cx, El, col, text};

use crate::engine::{BadPath, Told};
use crate::i18n::t;
use crate::ui::theme::{Palette, ty};

static TOLD: OnceLock<Told> = OnceLock::new();
static REFUSED: OnceLock<String> = OnceLock::new();

/// `main` calls this before anything else looks for a folder.
pub fn read() -> Result<(), BadPath> {
    let told = Told::read()?;
    let _ = TOLD.set(told);
    Ok(())
}

pub fn told() -> &'static Told {
    TOLD.get_or_init(|| if cfg!(test) { for_tests() } else { Told::read().unwrap_or_else(|bad| panic!("{bad}")) })
}

/// Tests write settings and drafts: never into the user's data folder, and its pointer file is not read.
fn for_tests() -> Told {
    let named = |name| crate::engine::env_path(name).unwrap_or_else(|bad| panic!("{bad}"));
    let scratch = || std::env::temp_dir().join(format!("mimvox-test-{}", std::process::id()));
    Told {
        data_dir: named("MIMVOX_DATA").unwrap_or_else(scratch),
        runtime: named("MIMVOX_RUNTIME"),
        resources: crate::engine::find_resources().unwrap_or_else(|bad| panic!("{bad}")),
        engine_src: named("MIMVOX_ENGINE_SRC"),
        ffmpeg: named("MIMVOX_FFMPEG"),
        uv: named("MIMVOX_UV"),
        frame_stats: named("MIMVOX_FRAME_STATS"),
        program: None,
    }
}

/// The sentence for a path that cannot be used; which one and why are for the log.
pub fn sentence(bad: &BadPath) -> String {
    if bad.remembered { t("paths.bad_remembered") } else { t("paths.bad_setting") }
}

pub struct Refused(String);

pub fn refuse(bad: &BadPath) {
    eprintln!("mimvox: {bad}");
    let _ = REFUSED.set(sentence(bad));
}

pub fn refused() -> Refused {
    Refused(REFUSED.get().cloned().unwrap_or_default())
}

pub fn view(s: &Refused, _cx: &mut Cx<Refused>) -> El {
    let p = Palette::new();
    col()
        .w_full()
        .grow(1.0)
        .gap(12.0)
        .padding(28.0)
        .fill(p.bg_top)
        .child(text("Mimvox").font(ty::LABEL).color(p.text_faint))
        .child(text(s.0.clone()).font(ty::BODY).color(p.text).wrap())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::errors::technical;

    #[test]
    fn a_refused_path_is_said_in_a_plain_sentence() {
        for remembered in [false, true] {
            let bad = BadPath { source: "MIMVOX_DATA".into(), remembered, problem: "path.not_absolute".into() };
            let said = sentence(&bad);
            assert!(said.ends_with('.') && !said.contains("paths."), "{said}");
            assert!(!technical(&said), "{said}");
            assert!(!said.contains("MIMVOX"), "{said}");
        }
    }
}
