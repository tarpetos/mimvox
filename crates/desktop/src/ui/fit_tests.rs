use rune::runtime::{Env, Runtime};
use rune::text::TextSystem;

use crate::i18n::{self, Lang};
use crate::state::AppState;

/// The smallest window (`AppSpec::min_size`) and one a little taller.
const SIZES: [(f32, f32); 2] = [(1040.0, 620.0), (1040.0, 700.0)];
const SLACK: f32 = 0.5;

thread_local! {
    /// Handed from one drawing to the next: with the lines it has shaped, the next one takes a fraction of the time.
    static TEXT: std::cell::Cell<Option<TextSystem>> = const { std::cell::Cell::new(None) };
}

fn outside(inner: [f32; 4], outer: [f32; 4]) -> f32 {
    [outer[0] - inner[0], outer[1] - inner[1], inner[2] - outer[2], inner[3] - outer[3]].into_iter().fold(0.0, f32::max)
}

fn misfits(scene: &str, apply: impl Fn(&mut AppState), size: (f32, f32)) -> Vec<String> {
    let mut state = AppState::default();
    apply(&mut state);
    let text = TEXT
        .take()
        .unwrap_or_else(|| TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans")));
    let mut rt = Runtime::with_text(state, super::view, size, Env::new(true, 1.0), text);
    rt.frame(0.0);
    for _ in 0..40 {
        if !rt.frame(0.1) {
            break;
        }
    }
    let mut out = Vec::new();
    for f in rt.text_fits().into_iter().filter(|f| !f.editable) {
        let w = f.inner[2] - f.inner[0];
        let h = f.inner[3] - f.inner[1];
        let mut why = Vec::new();
        // Only user-given names and texts may be cut, and their texts' keys say so.
        let name = f.path.rsplit('/').next().is_some_and(|k| k.contains("-name") || k.starts_with("part-take-text"));
        if f.elided {
            if !name {
                why.push("cut with an ellipsis".to_owned());
            }
        } else if f.ink[0] > w + SLACK {
            why.push(format!("{:.0} too wide", f.ink[0] - w));
        }
        if f.ink[1] > h + SLACK {
            why.push(format!("{:.0} too tall", f.ink[1] - h));
        }
        if f.scroll_view.is_none_or(|v| outside(f.target, v) <= SLACK) {
            let by = outside(f.target, f.clip);
            if by > SLACK {
                why.push(format!("{by:.0} clipped"));
            }
        }
        if let Some(r) = f.room {
            let by = outside(f.target, r);
            if by > SLACK {
                why.push(format!("{by:.0} outside its parents"));
            }
        }
        if let Some(b) = f.boxed {
            let by = outside(f.target, b);
            if by > SLACK {
                why.push(format!("{by:.0} outside its panel"));
            }
        }
        if !why.is_empty() {
            out.push(format!("{scene} {}x{} {:?} {}: {}", size.0, size.1, f.text, f.path, why.join(", ")));
        }
    }
    TEXT.set(Some(rt.text));
    out
}

#[test]
fn the_sentences_a_cloud_job_stores_fit_in_every_language() {
    let _heavy = super::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut all = Vec::new();
    for lang in Lang::ALL {
        i18n::set_for_thread(lang);
        rune::text::set_language(Some(lang.code()));
        for said in super::queue::view::stored_sentences() {
            let row = |s: &mut AppState| super::queue::view::demo_stored(s, &said);
            all.extend(misfits("stored", row, SIZES[0]).into_iter().map(|m| format!("{}: {m}", lang.code())));
        }
    }
    assert!(all.is_empty(), "{} texts do not fit:\n{}", all.len(), all.join("\n"));
}

#[test]
fn every_text_fits_its_box_in_every_language() {
    let _heavy = super::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut all = Vec::new();
    for lang in Lang::ALL {
        // Rune keeps one language for the whole process, so the threads share the scenes, not the languages.
        rune::text::set_language(Some(lang.code()));
        let found = super::each_scene(|scene, apply| {
            i18n::set_for_thread(lang);
            SIZES.into_iter().flat_map(|size| misfits(scene, apply, size)).collect()
        });
        all.extend(found.into_iter().map(|m| format!("{}: {m}", lang.code())));
    }
    assert!(all.is_empty(), "{} texts do not fit:\n{}", all.len(), all.join("\n"));
}

/// The menu grows with what it has to say. It would scroll in a window that is too low for it.
#[test]
#[cfg(not(feature = "appstore"))]
fn the_menu_of_the_place_is_whole_in_the_smallest_window_in_every_language() {
    let _heavy = super::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let window = [0.0, 0.0, SIZES[0].0, SIZES[0].1];
    let mut all = Vec::new();
    for lang in Lang::ALL {
        i18n::set_for_thread(lang);
        rune::text::set_language(Some(lang.code()));
        for &(scene, apply) in super::cloud::scenes().iter().filter(|(scene, _)| scene.contains("-where-")) {
            let mut state = AppState::default();
            apply(&mut state);
            let text = TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let mut rt = Runtime::with_text(state, super::view, SIZES[0], Env::new(true, 1.0), text);
            rt.frame(0.0);
            for _ in 0..40 {
                if !rt.frame(0.1) {
                    break;
                }
            }
            let its = rt.elements();
            let Some(list) = its.iter().find(|e| e.key.as_deref().is_some_and(|key| key.ends_with("-where-list")))
            else {
                assert_eq!(scene, "speak-where-busy", "its menu is open");
                continue;
            };
            let inside = format!("{}/", list.path);
            let by = its.iter().filter(|e| e.path.starts_with(&inside)).map(|e| outside(e.rect, list.rect));
            let by = by.fold(outside(list.rect, window), f32::max);
            if by > SLACK {
                all.push(format!("{} {scene}: {by:.0}", lang.code()));
            }
        }
    }
    assert!(all.is_empty(), "{} menus are not whole:\n{}", all.len(), all.join("\n"));
}
