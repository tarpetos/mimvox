use super::components::{TextArea, icon_button_if, icons};
use super::theme::Palette;
use super::{marks, normox, parts, speak, stress};
use crate::i18n::tf;
use crate::state::AppState;
use rune::{El, TextEdit};

/// A text box, what Normox keeps of its text and its open menu.
#[derive(Default)]
pub struct TextBox {
    pub edit: TextEdit,
    pub(super) normox: normox::Places,
    pub(super) marks_menu: bool,
    /// The guide to marks and stress.
    pub(super) guide: bool,
}

impl TextBox {
    pub fn new(edit: TextEdit) -> Self {
        TextBox { edit, ..TextBox::default() }
    }

    /// It leaves the screen: its text and what is marked there stay for the next time.
    pub(super) fn put_away(&mut self) {
        self.edit.focused = false;
        self.normox.put_away();
        (self.marks_menu, self.guide) = (false, false);
    }
}

/// The field of the box on the screen, with its marks and places of Normox and what works on them.
pub(super) fn with_tools<'a>(field: TextArea<'a>, s: &AppState, p: Palette) -> TextArea<'a> {
    field
        .on_step(normox::step)
        .on_menu(normox::ask_selected)
        .on_physical(speak::stress_press)
        .spans([marks::spans(s, p), normox::spans(s, p)].concat())
        .links(normox::links(s), normox::open)
}

/// What a tool of the box on the screen does on a press, as long as that box is there.
pub(super) fn in_this_box<F: Fn(&mut AppState)>(s: &AppState, act: F) -> impl Fn(&mut AppState) + use<F> {
    let row = s.parts.row();
    move |s| {
        if s.parts.row() == row {
            act(s);
        }
    }
}

/// Undo and redo for the box on the screen, which is `shown`.
pub(super) fn step_buttons(s: &AppState, p: Palette, shown: &Reading) -> [El; 2] {
    [
        ("speak-undo", &icons::UNDO, tf("speak.undo", &[("keys", &speak::UNDO_KEYS)]), true),
        ("speak-redo", &icons::REDO, tf("speak.redo", &[("keys", &speak::REDO_KEYS)]), false),
    ]
    .map(|(key, glyph, help, back)| {
        let button =
            icon_button_if(p, key, glyph, &help, shown.can_step(back), in_this_box(s, move |s| normox::step(s, back)));
        button.label(s.parts.tool_name(help))
    })
}

/// The Stress action for the box on the screen, which is `shown`, if its language has stresses.
pub(super) fn stress_button(s: &AppState, p: Palette, shown: &Reading) -> Option<El> {
    if !stress::applies(&shown.language) {
        return None;
    }
    let help = tf("speak.stress_button", &[("keys", &stress::stress_keys(s.platform))]);
    let on = speak::can_stress(s, shown);
    let press = in_this_box(s, speak::stress_on_screen);
    let button = icon_button_if(p, "speak-stress", &icons::STRESS, &help, on, press);
    Some(button.label(s.parts.tool_name(help)))
}

/// The two boxes there can be at a time.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum BoxOf {
    Speak,
    OpenPart,
}

/// A text box and what its text is read with.
pub struct Reading<'a> {
    pub input: &'a TextBox,
    /// Of its field; `<key>-scroll` is what that scrolls in.
    pub key: &'static str,
    pub language: String,
    pub model: String,
    /// HolosTTS reads it in the model's place.
    pub exact_stress: bool,
    /// It only shows its text: a task makes that now.
    pub locked: bool,
}

impl Reading<'_> {
    /// Undo, with `back`, or redo has a step here.
    pub(super) fn can_step(&self, back: bool) -> bool {
        let TextBox { edit, normox, .. } = self.input;
        !self.locked && (normox.can_step(back) || if back { speak::can_undo(edit) } else { speak::can_redo(edit) })
    }

    /// The id of the model that reads the text after all.
    pub fn reader(&self) -> &str {
        if self.exact_stress { "holos" } else { &self.model }
    }
}

impl AppState {
    /// The one on the screen: Speak's own, or in the parts of a result that of the open part, if there is one.
    pub fn text_box(&self) -> Option<Reading<'_>> {
        self.box_of(self.box_on_screen())
    }

    pub fn text_box_mut(&mut self) -> Option<&mut TextBox> {
        self.box_of_mut(self.box_on_screen())
    }

    /// The parts of a result hide Speak's box also while none of them is open.
    pub(super) fn box_on_screen(&self) -> BoxOf {
        if self.parts.is_open() { BoxOf::OpenPart } else { BoxOf::Speak }
    }

    pub(super) fn box_of(&self, of: BoxOf) -> Option<Reading<'_>> {
        match of {
            BoxOf::Speak => Some(self.speak_box()),
            BoxOf::OpenPart => self.parts.text_box(parts::lock::is_on(self)),
        }
    }

    /// None for a locked one.
    pub(super) fn box_of_mut(&mut self, of: BoxOf) -> Option<&mut TextBox> {
        match of {
            BoxOf::Speak => Some(&mut self.speak.text),
            BoxOf::OpenPart if parts::lock::is_on(self) => None,
            BoxOf::OpenPart => self.parts.text_box_mut(),
        }
    }

    /// The language of the text on the screen, also while the parts of a result are there and none is open.
    pub(super) fn text_language(&self) -> String {
        self.parts.language().map_or_else(|| speak::language(self), str::to_owned)
    }

    /// Does nothing while none is on the screen.
    pub fn with_text_box(&mut self, change: impl FnOnce(&mut TextBox)) {
        if let Some(input) = self.text_box_mut() {
            change(input);
        }
    }

    /// Speak's own, also while it is not on the screen.
    pub fn speak_box(&self) -> Reading<'_> {
        let language = speak::language(self);
        let choice = speak::model_for(self, &language);
        Reading {
            input: &self.speak.text,
            key: "speak-text",
            model: speak::reads(self, &language),
            exact_stress: speak::holos_reads(self, &language, &choice, self.speak.exact_stress),
            locked: false,
            language,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::{book, parts, speak};
    use crate::state::AppState;
    use rune::TextEdit;

    #[test]
    fn a_book_on_the_screen_does_not_lend_speaks_box_its_language() {
        let mut s = AppState::default();
        book::scene_imported(&mut s);
        speak::set_language(&mut s, "uk");
        assert_eq!((speak::style_language(&s).as_str(), s.speak_box().language.as_str()), ("uk", "en"));
    }

    #[test]
    fn with_auto_the_box_has_the_model_that_reads_it() {
        let mut s = AppState::default();
        speak::scene_typed(&mut s);
        speak::demo_models(&mut s);
        s.speak.model = "auto".into();
        assert_eq!(s.speak_box().model, "omnivoice");
    }

    #[test]
    fn the_box_has_exact_stress_as_long_as_style_has_it_on() {
        let mut s = AppState::default();
        speak::scene_language_uk(&mut s);
        speak::demo_models(&mut s);
        s.speak.model = "auto".into();
        let read = [true, false].map(|on| {
            s.speak.exact_stress = on;
            s.speak_box().exact_stress
        });
        assert_eq!(read, [true, false]);
    }

    /// Speak has an English text, and part 1 of a Ukrainian result is open.
    fn in_a_part_made_with(model: &str) -> AppState {
        let mut s = AppState::default();
        speak::scene_typed(&mut s);
        speak::demo_models(&mut s);
        parts::demo_of(&mut s, "uk", model);
        assert!(s.text_box().is_none());
        parts::press(&mut s, 1);
        s
    }

    #[test]
    fn the_box_on_the_screen_is_that_of_the_open_part() {
        let s = in_a_part_made_with("omnivoice");
        assert_eq!(s.text_box().unwrap().input.edit.text, "Уранці ми вийшли до старого замку.");
    }

    #[test]
    fn the_box_of_a_part_has_the_language_of_its_result() {
        let s = in_a_part_made_with("omnivoice");
        assert_eq!((s.text_box().unwrap().language.as_str(), s.speak_box().language.as_str()), ("uk", "en"));
    }

    #[test]
    fn the_box_of_a_part_is_read_by_the_model_that_made_its_result() {
        let read = ["chatterbox", "holos"].map(|model| {
            let s = in_a_part_made_with(model);
            let on_screen = s.text_box().unwrap();
            (on_screen.reader().to_owned(), on_screen.exact_stress)
        });
        assert_eq!(read, [("chatterbox".into(), false), ("holos".into(), true)]);
    }

    /// The Stress action before the `О` of `МінОборони` in the box on the screen, after this text.
    fn stressed_after(s: &mut AppState, before: &str) -> String {
        s.with_text_box(|input| {
            input.edit = TextEdit::new(format!("{before}МінОборони"));
            input.edit.set_selection(before.len() + "Мін".len(), before.len() + "Мін".len());
        });
        speak::stress_on_screen(s);
        s.text_box().unwrap().input.edit.text.clone()
    }

    #[test]
    fn a_name_in_a_part_is_read_after_the_marks_that_the_model_of_its_result_uses() {
        let read = ["zonos", "chatterbox"].map(|model| {
            let mut s = in_a_part_made_with(model);
            s.speak.model = "omnivoice".into();
            stressed_after(&mut s, "від [sad] ")
        });
        assert_eq!(read, ["від [sad] Міноборони", "від [sad] МінО\u{301}борони"]);
    }

    /// [`in_a_part_made_with`] this model, when only VoxCPM2 is installed by now.
    fn in_a_part_of_a_model_that_is_gone(model: &str) -> AppState {
        let mut s = in_a_part_made_with(model);
        s.shell.speech_models.retain(|m| m.id == "voxcpm");
        s
    }

    #[test]
    fn a_name_in_a_part_is_read_after_the_marks_of_a_model_that_is_not_installed_anymore() {
        let read = ["zonos", "omnivoice", "holos"].map(|model| {
            let mut s = in_a_part_of_a_model_that_is_gone(model);
            stressed_after(&mut s, "від [sad] ")
        });
        let dropped = "від [sad] МінО\u{301}борони";
        assert_eq!(read, ["від [sad] Міноборони", dropped, dropped]);
    }

    #[test]
    fn a_part_of_a_model_that_the_engine_does_not_know_may_use_every_mark() {
        let mut s = in_a_part_of_a_model_that_is_gone("of a later version");
        assert_eq!(stressed_after(&mut s, "від [sad] "), "від [sad] Міноборони");
    }

    #[test]
    fn a_name_in_speaks_box_is_read_after_the_marks_that_holostts_uses_in_the_place_of_its_model() {
        let read = [true, false].map(|exact| {
            let mut s = AppState::default();
            speak::scene_language_uk(&mut s);
            speak::demo_models(&mut s);
            (s.speak.model, s.speak.exact_stress) = ("omnivoice".into(), exact);
            // A sound that the model makes stays in the text, like a word in the sentence.
            stressed_after(&mut s, "Так. [laugh] ")
        });
        assert_eq!(read, ["Так. [laugh] Міноборони", "Так. [laugh] МінО\u{301}борони"]);
    }

    #[test]
    fn a_change_of_the_box_on_the_screen_changes_the_open_part() {
        let mut s = in_a_part_made_with("omnivoice");
        s.with_text_box(|input| input.edit.text = "Ранок.".into());
        assert_eq!(
            (s.text_box().unwrap().input.edit.text.as_str(), s.speak.text.edit.text == "Ранок."),
            ("Ранок.", false)
        );
    }
}
