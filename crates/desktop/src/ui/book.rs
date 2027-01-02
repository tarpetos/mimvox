//! Book mode of Speak: read a whole book in the active voice, one file per chapter.

pub(super) mod samples;
pub(super) mod search;
pub(super) mod turn;

use super::away::{Where, pack};
use super::cloud::{
    self,
    chooser::{self, Chooser, Order, Press},
};
use super::components::{
    Button, Tone, accent_glass, action_row, dropdown_chip, empty_state, glass_card, icon_button, icon_el, icons,
    popover, progress_bar, progress_pieces, section_panel, segmented, status_dot,
};
use super::license::{self, Item, Pick};
use super::shell::{self, EngineStatus, VoiceInfo};
use super::theme::{Palette, motion, radius, ty};
use super::voices::kit;
use super::{api, playbar, queue, voicemodels};
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::{
    self, BookCast, BookChapterDone, BookChapterIn, BookChapterRow, BookDone, BookParams, BookProgress, BookStarted,
    BookSummary, CastMode, CastVoices, TextImport,
};
use crate::i18n::{Said, grouped, t, tf, tn};
use crate::state::{AppState, Screen};
use crate::ui::queue::{Status, books::Step};
use mimvox_api::AwayBook;
use rune::{Align, El, GrowthSpec, ScrollSpec, TextEdit, col, el, row, text};
use serde_json::{Value, json};
use std::borrow::Cow;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use turn::End;

/// Longer texts open in Book mode instead of the Speak editor.
pub const LONG_WORDS: u32 = 5000;

/// File types the engine's `text.import` reads.
pub const TEXT_EXTS: &[&str] =
    &["txt", "md", "markdown", "html", "htm", "xhtml", "epub", "docx", "odt", "rtf", "fb2", "pdf", "srt", "vtt"];

pub fn is_text_path(p: &Path) -> bool {
    let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("").to_lowercase();
    name.ends_with(".fb2.zip")
        || p.extension().and_then(|e| e.to_str()).is_some_and(|e| TEXT_EXTS.iter().any(|x| x.eq_ignore_ascii_case(e)))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Purpose {
    /// A short text goes into the editor, a long one opens as a book.
    Auto,
    Book,
}

/// What is read from a whole text once: a 46-chapter book took 0.8 ms a commit to hash in a release build.
#[derive(Clone, Copy, Debug)]
struct TextKey {
    /// [`text_key`] of the text.
    key: u64,
    /// Characters; `None` when there is no word in it.
    chars: Option<usize>,
}

/// Cached scene-break counts for one chapter's text, computed once on first view.
#[derive(Clone, Debug)]
struct SceneBreaks {
    /// Auto-detected plain `[pause]` paragraphs (toggled by `Draft::scene_pauses`).
    detected: usize,
    /// Explicit timed pause-only paragraphs such as `[pause 5s]`.
    timed: usize,
    /// Standalone short paragraphs (`<= 80` chars, not pause-only), with their occurrence counts.
    short: HashMap<String, usize>,
}

impl SceneBreaks {
    fn of(text: &str) -> Self {
        let mut detected = 0;
        let mut timed = 0;
        let mut short = HashMap::new();
        for par in text.split("\n\n") {
            let trimmed = par.trim();
            if trimmed.is_empty() {
                continue;
            }
            if is_plain_pause_para(trimmed) {
                detected += 1;
            } else if is_pause_only_para(trimmed) {
                timed += 1;
            } else if trimmed.chars().count() <= 80 {
                *short.entry(trimmed.to_owned()).or_insert(0) += 1;
            }
        }
        Self { detected, timed, short }
    }
}

fn yes() -> bool {
    true
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct DraftChapter {
    pub title: String,
    pub text: String,
    pub words: u32,
    pub est_s: f32,
    pub include: bool,
    #[serde(skip)]
    key: OnceLock<TextKey>,
    #[serde(skip)]
    breaks: OnceLock<SceneBreaks>,
}

impl DraftChapter {
    fn text_key(&self) -> TextKey {
        *self.key.get_or_init(|| TextKey {
            key: text_key(&self.text),
            chars: pack::has_words(&self.text).then(|| self.text.chars().count()),
        })
    }

    fn scene_breaks(&self) -> &SceneBreaks {
        self.breaks.get_or_init(|| SceneBreaks::of(&self.text))
    }

    pub(super) fn key(&self) -> u64 {
        self.text_key().key
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct Draft {
    pub file: TextImport,
    pub chapters: Vec<DraftChapter>,
    /// The engine's suggested split: how it was found, and the chapters.
    pub auto: Option<(String, Vec<DraftChapter>)>,
    /// For "Undo split"; edits made since are dropped with it.
    pub before_split: Option<Vec<DraftChapter>>,
    /// The book its chapters are read into: one book, more chapters added to it as they are picked.
    #[serde(default)]
    pub book_id: Option<String>,
    /// The native speaker of the book this one is a copy of; Auto picks the closest one for each voice.
    #[serde(default)]
    native_voice: protocol::NativeVoice,
    #[serde(default)]
    pub(super) unsure: super::unsure::Unsure,
    /// User-added standalone lines that also act as scene breaks.
    #[serde(default)]
    pub scene_separators: Vec<String>,
    /// Whether auto-detected scene breaks (`[pause]`) insert a 2-second pause.
    #[serde(default = "yes")]
    pub scene_pauses: bool,
    /// True once the draft has taken over its book's scene settings (or edited them).
    #[serde(default)]
    scene_separators_known: bool,
}

impl Draft {
    fn take_scene_settings(&mut self, settings: &Value) {
        if self.scene_separators_known {
            return;
        }
        if self.scene_separators.is_empty()
            && let Some(seps) = settings["scene_separators"].as_array()
        {
            self.scene_separators = seps.iter().filter_map(|v| v.as_str().map(str::to_owned)).collect();
        }
        if let Some(on) = settings["scene_pauses"].as_bool() {
            self.scene_pauses = on;
        }
        self.scene_separators_known = true;
    }
}

fn draft_chapters(list: &[protocol::TextChapter]) -> Vec<DraftChapter> {
    list.iter()
        .map(|c| DraftChapter {
            title: c.title.clone(),
            text: c.text.clone(),
            words: c.words,
            est_s: c.est_s,
            include: true,
            key: OnceLock::new(),
            breaks: OnceLock::new(),
        })
        .collect()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Role {
    Narrator,
    Men,
    Women,
}

impl Role {
    fn id(self) -> &'static str {
        match self {
            Role::Narrator => "narrator",
            Role::Men => "men",
            Role::Women => "women",
        }
    }

    fn from_id(id: &str) -> Option<Role> {
        [Role::Narrator, Role::Men, Role::Women].into_iter().find(|r| r.id() == id)
    }

    fn name(self) -> String {
        match self {
            Role::Narrator => t("book.role_narrator"),
            Role::Men => t("book.role_men"),
            Role::Women => t("book.role_women"),
        }
    }

    fn lower(self) -> String {
        match self {
            Role::Narrator => t("book.role_narrator_lower"),
            Role::Men => t("book.role_men_lower"),
            Role::Women => t("book.role_women_lower"),
        }
    }

    fn description(self, v: &CastVoices) -> &str {
        match self {
            Role::Narrator => &v.narrator,
            Role::Men => &v.men,
            Role::Women => &v.women,
        }
    }
}

#[derive(Default)]
struct Cast {
    /// `book.cast` for chapters that were all searched before: the engine answers from what it kept.
    kept_req: Option<u64>,
    /// [`chapter_fingerprint`]s of the chapters the engine has searched (`book.cast_status`), in any grouping.
    searched: Vec<u64>,
    /// Chapters without dialogue: nothing for Gemma to read, so they are not marked as read by it.
    speechless: Vec<u64>,
    status_req: Option<u64>,
    /// [`included_key`] of the last search asked: its error goes once other chapters are picked.
    asked_key: u64,
    /// [`status_key`] of the chapters `searched` answers for.
    status_for: u64,
    found: Option<BookCast>,
    error: Option<String>,
    /// The book's narrator; the voice picked at the top when none is set.
    narrator: Option<String>,
    men: Option<String>,
    women: Option<String>,
    /// Generated samples, one per role at most: they become voices only when the book starts.
    samples: Vec<(Role, Value)>,
    /// `voices.import` requests that turn samples into voices before the book starts.
    imports: Vec<(u64, Role)>,
    /// The gender picked for a role's Generate ("male" or "female"); a role not listed takes Gemma's or the default.
    genders: Vec<(Role, String)>,
    /// The roles whose voice the user picked after the last sample for them was asked for.
    picked: Vec<Role>,
}

impl Cast {
    fn voice(&self, role: Role) -> Option<&str> {
        match role {
            Role::Narrator => self.narrator.as_deref(),
            Role::Men => self.men.as_deref(),
            Role::Women => self.women.as_deref(),
        }
    }

    /// The voice takes the place of the role's sample.
    fn set_voice(&mut self, role: Role, id: &str) {
        self.samples.retain(|(r, _)| *r != role);
        let voice = match role {
            Role::Narrator => &mut self.narrator,
            Role::Men => &mut self.men,
            Role::Women => &mut self.women,
        };
        *voice = Some(id.to_owned());
    }
}

pub struct BookState {
    pub shown: bool,
    /// Files with a draft kept (and their titles), for Your books.
    drafts: Vec<(PathBuf, String)>,
    /// Seconds of work per second of speech, per preset (see `preset`).
    pub(crate) rates: HashMap<String, f32>,
    /// The preset of the book being read, for its chapter timings.
    run_preset: Option<String>,
    picking: bool,
    importing: Option<(u64, Purpose)>,
    pub draft: Option<Draft>,
    /// Where the draft is read.
    pub(super) chooser: Chooser,
    /// The [`draft_key`] that the user chose the cloud for again, told that it is in the queue.
    again_for: Option<u64>,
    /// The book being read, or else the last one loaded.
    pub project: Option<BookSummary>,
    /// The draft's book while another one is being read.
    aside: Option<BookSummary>,
    /// "pause" or "cancel" until the job's end event arrives.
    stopping: Option<&'static str>,
    pub(super) start_req: Option<u64>,
    resume_req: Option<u64>,
    /// `book.get` with the texts, for a draft made from the book, and the path it is kept under.
    text_req: Option<(u64, PathBuf, FromBook)>,
    get_req: Option<u64>,
    reread_req: Option<u64>,
    /// Books being deleted, canceled or given other settings.
    changes: HashSet<u64>,
    list_req: Option<u64>,
    play_req: Option<(u64, u32)>,
    /// (book id, chapter index, file) last put in the player.
    played: Option<(String, u32, PathBuf)>,
    listed: bool,
    /// The first list after the engine started may bring back an unfinished book.
    first_list: bool,
    pub recent: Vec<BookSummary>,
    pub m4b: bool,
    pub read_titles: bool,
    pub expressiveness: f32,
    settings_loaded: bool,
    draft_restored: bool,
    draft_saved: Option<u64>,
    pub(crate) settings_dirty: bool,
    renaming: Option<(usize, TextEdit)>,
    scene_sep_input: Option<TextEdit>,
    m4b_making: bool,
    m4b_progress: (f32, Option<f32>),
    memory_wait: Option<f32>,
    /// 1 to 3: the narrator, then a voice for men's and/or women's lines.
    pub voices: u8,
    /// With two voices: whose lines the second one reads.
    pub second: Role,
    pub cast_mode: CastMode,
    cast: Cast,
    search: search::Run,
    sampling: Option<samples::Run>,
    adopting: Vec<samples::Adopting>,
    pub(super) unsure: super::unsure::Check,
    role_menu: Option<Role>,
    /// The role whose Generate asks for a man's or a woman's voice.
    gender_menu: Option<Role>,
    /// The chapters of the draft's book, by their index there.
    book_texts: Vec<BookText>,
    link_req: Option<u64>,
    link_failed: Option<LinkFailed>,
    /// The restored draft's book is asked for once the engine runs.
    relink: bool,
    /// The id of the draft's book and its settings, as the engine gave them last.
    settings: Option<(String, Value)>,
    /// `book.get` for the settings of a book that was started in this run; a refused one is not repeated.
    settings_req: Option<(u64, String)>,
    add_req: Option<u64>,
    /// `book.get` for a book the engine refused, and what it said.
    check_req: Option<(u64, protocol::EngineError)>,
    /// `book.progress` of the "cast" stage: percent.
    cast_stage: Option<f32>,
}

/// Must match the engine's `narration.EXPRESSIVENESS`.
pub const EXPRESSIVENESS: f32 = 0.6;

impl Default for BookState {
    fn default() -> Self {
        BookState {
            shown: false,
            drafts: Vec::new(),
            rates: HashMap::new(),
            run_preset: None,
            picking: false,
            importing: None,
            draft: None,
            chooser: Chooser::new("book-where", chooser, read_book).with_rules(RULES),
            again_for: None,
            project: None,
            aside: None,
            stopping: None,
            start_req: None,
            resume_req: None,
            text_req: None,
            get_req: None,
            reread_req: None,
            changes: HashSet::new(),
            list_req: None,
            play_req: None,
            played: None,
            listed: false,
            first_list: false,
            recent: Vec::new(),
            m4b: false,
            read_titles: true,
            expressiveness: EXPRESSIVENESS,
            settings_loaded: false,
            draft_restored: false,
            draft_saved: None,
            settings_dirty: false,
            renaming: None,
            scene_sep_input: None,
            m4b_making: false,
            m4b_progress: (0.0, None),
            memory_wait: None,
            voices: 1,
            second: Role::Men,
            cast_mode: CastMode::Fast,
            unsure: Default::default(),
            cast: Cast::default(),
            search: Default::default(),
            sampling: None,
            adopting: Vec::new(),
            role_menu: None,
            gender_menu: None,
            book_texts: Vec::new(),
            link_req: None,
            link_failed: None,
            relink: false,
            settings: None,
            settings_req: None,
            add_req: None,
            check_req: None,
            cast_stage: None,
        }
    }
}

impl BookState {
    pub fn running(&self) -> bool {
        self.project.as_ref().is_some_and(|p| p.status == "running")
            || self.start_req.is_some()
            || self.resume_req.is_some()
    }
}

/// The native picker runs on its own thread; the answer arrives as an event.
pub fn choose_file(s: &mut AppState, book: bool) {
    if s.book.picking || s.shell.scripted() {
        return;
    }
    s.book.picking = true;
    let purpose = if book { Purpose::Book } else { Purpose::Auto };
    std::thread::spawn(move || {
        let choice = rfd::FileDialog::new()
            .set_title(if book {
                crate::i18n::t("dialog.book_title")
            } else {
                crate::i18n::t("dialog.text_file_title")
            })
            .add_filter(crate::i18n::t("dialog.filter_books_text"), TEXT_EXTS)
            .pick_file();
        crate::ui::events::post(move |s| {
            s.book.picking = false;
            super::handoff::bring_in(s, choice.into_iter().collect(), move |s, files| {
                if let Some(path) = files.into_iter().next() {
                    import(s, path, purpose);
                }
            });
        });
    });
}

pub fn drop_file(s: &mut AppState, path: FullPath) {
    let purpose = if s.screen == Screen::Speak && s.book.shown { Purpose::Book } else { Purpose::Auto };
    shell::set_screen(s, Screen::Speak);
    import(s, path, purpose);
}

fn import(s: &mut AppState, path: FullPath, purpose: Purpose) {
    if !shell::engine_ready(s) {
        shell::toast(s, Tone::Warning, shell::engine_down(s, t("book.wait_engine_open")));
        return;
    }
    let (method, params) = protocol::text_import(&path);
    match shell::request(s, method, params) {
        Some(id) => s.book.importing = Some((id, purpose)),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("book.no_engine"))),
    }
}

pub fn set_mode(s: &mut AppState, book: bool) {
    s.book.shown = book;
    s.book.renaming = None;
}

fn opened(s: &mut AppState, file: TextImport, purpose: Purpose) {
    let to_text = purpose == Purpose::Auto && file.words <= LONG_WORDS;
    if !file.language.is_empty()
        && s.shell.languages.iter().any(|l| l.code == file.language)
        && file.language != super::speak::language(s)
    {
        // A book carries its language in its own draft; set here, it would land in the draft being left.
        if to_text {
            s.book.shown = false;
            super::speak::set_language(s, &file.language);
        }
        if file.language_detected {
            shell::toast(
                s,
                Tone::Neutral,
                tf("book.language_detected", &[("lang", &super::lang::name(&file.language))]),
            );
        }
    }
    for w in file.warnings.iter().take(2) {
        shell::toast(s, Tone::Warning, w.clone());
    }
    if to_text {
        let joined = file
            .chapters
            .iter()
            .map(|c| {
                if file.chapters.len() > 1 && !c.title.is_empty() {
                    format!("{}\n\n{}", c.title, c.text)
                } else {
                    c.text.clone()
                }
            })
            .collect::<Vec<_>>()
            .join("\n\n");
        super::speak::take_text(s, &joined);
        s.book.shown = false;
        return;
    }
    if purpose == Purpose::Auto {
        shell::toast(
            s,
            Tone::Neutral,
            tn("book.opened_long", file.words.into(), &[("name", &file.name), ("count", &group(file.words))]),
        );
    }
    stash_current(s);
    if let Some(saved) = read_slot(&file.path) {
        s.book.cast = Cast::default();
        if saved.cast.file.as_deref() == Some(saved.draft.file.path.as_path()) {
            restore_cast(&mut s.book.cast, saved.cast);
        }
        s.book.draft = Some(saved.draft);
        s.book.book_texts.clear();
        s.book.renaming = None;
        s.book.shown = true;
        link_book(s);
        return;
    }
    let chapters = draft_chapters(&file.chapters);
    let mut file = file;
    let auto = file.parts.take().filter(|p| !p.chapters.is_empty()).map(|p| (p.how, draft_chapters(&p.chapters)));
    file.chapters.clear(); // the texts live in the draft chapters (edited there)
    s.book.draft = Some(Draft {
        file,
        chapters,
        auto,
        before_split: None,
        book_id: None,
        native_voice: Default::default(),
        unsure: Default::default(),
        scene_separators: Vec::new(),
        scene_pauses: true,
        scene_separators_known: true,
    });
    // Another book: its speakers and voices are its own.
    s.book.cast = Cast::default();
    s.book.renaming = None;
    s.book.scene_sep_input = None;
    s.book.shown = true;
}

fn toggle_include(s: &mut AppState, i: usize) {
    if reading_locked(s) {
        return;
    }
    if let Some(c) = s.book.draft.as_mut().and_then(|d| d.chapters.get_mut(i)) {
        c.include = !c.include;
    }
}

fn start_rename(s: &mut AppState, i: usize) {
    commit_rename(s);
    if let Some(c) = s.book.draft.as_ref().and_then(|d| d.chapters.get(i)) {
        let mut edit = TextEdit::new(c.title.clone());
        edit.focused = true;
        s.book.renaming = Some((i, edit));
    }
}

fn commit_rename(s: &mut AppState) {
    let Some((i, edit)) = s.book.renaming.take() else { return };
    let title = edit.text.split_whitespace().collect::<Vec<_>>().join(" ");
    if let Some(c) = s.book.draft.as_mut().and_then(|d| d.chapters.get_mut(i))
        && !title.is_empty()
    {
        c.title = title;
    }
}

fn auto_split(s: &mut AppState) {
    if reading_locked(s) {
        return;
    }
    commit_rename(s);
    let Some(d) = s.book.draft.as_mut() else { return };
    let Some((_, parts)) = d.auto.as_ref() else { return };
    if d.before_split.is_none() {
        d.before_split = Some(std::mem::replace(&mut d.chapters, parts.clone()));
    }
}

fn undo_split(s: &mut AppState) {
    if reading_locked(s) {
        return;
    }
    s.book.renaming = None;
    if let Some(d) = s.book.draft.as_mut()
        && let Some(before) = d.before_split.take()
    {
        d.chapters = before;
    }
}

fn split_done(how: &str, n: u64) -> String {
    match how {
        "headings" => tn("book.split_done_headings", n, &[]),
        "breaks" => tn("book.split_done_breaks", n, &[]),
        "length" => tn("book.split_done_length", n, &[]),
        _ => tn("book.split_done_mixed", n, &[]),
    }
}

fn split_offer(how: &str, long: bool, n: u64) -> String {
    match (how, long) {
        ("headings", true) => tn("book.split_offer_none_headings", n, &[]),
        ("breaks", true) => tn("book.split_offer_none_breaks", n, &[]),
        ("length", true) => tn("book.split_offer_none_length", n, &[]),
        (_, true) => tn("book.split_offer_none_mixed", n, &[]),
        ("headings", false) => tn("book.split_offer_long_headings", n, &[]),
        ("breaks", false) => tn("book.split_offer_long_breaks", n, &[]),
        ("length", false) => tn("book.split_offer_long_length", n, &[]),
        (_, false) => tn("book.split_offer_long_mixed", n, &[]),
    }
}

/// The split's note and its button, shown under the totals.
fn split_line(p: Palette, d: &Draft) -> Option<El> {
    let (how, parts) = d.auto.as_ref()?;
    let (msg, button) = if d.before_split.is_some() {
        (
            split_done(how, d.chapters.len() as u64),
            Button::new(t("book.undo_split"))
                .ghost()
                .small()
                .icon(&icons::REFRESH)
                .key("book-undo-split")
                .help(t("book.undo_split_help"))
                .on_press(undo_split),
        )
    } else {
        let long = d.chapters.iter().filter(|c| c.words >= 600).count() <= 1;
        (
            split_offer(how, long, parts.len() as u64),
            Button::new(t("book.split_auto"))
                .secondary()
                .small()
                .icon(&icons::SPARKLE)
                .key("book-auto-split")
                .help(t("book.split_auto_help"))
                .on_press(auto_split),
        )
    };
    Some(
        row()
            .key("book-split")
            .w_full()
            .gap(10.0)
            .center_y()
            .pt(12.0)
            .border_sides([1.0, 0.0, 0.0, 0.0], p.well_rim)
            .child(text(msg).font(ty::CAPTION).color(p.text_dim).wrap().grow(1.0).min_w(0.0))
            .child(button.build(p)),
    )
}

/// Joins chapter `i + 1` into chapter `i`; its title becomes a paragraph of the text.
fn merge_next(s: &mut AppState, i: usize) {
    if reading_locked(s) {
        return;
    }
    commit_rename(s);
    let Some(d) = s.book.draft.as_mut() else { return };
    if i + 1 >= d.chapters.len() {
        return;
    }
    let b = d.chapters.remove(i + 1);
    let a = &mut d.chapters[i];
    a.text = format!("{}\n\n{}\n\n{}", a.text, b.title, b.text);
    a.key = OnceLock::new();
    a.breaks = OnceLock::new();
    a.words += b.words;
    a.est_s += b.est_s;
    a.include = a.include || b.include;
}

/// Cuts chapter `i` in two at the paragraph break nearest its middle.
fn split(s: &mut AppState, i: usize) {
    if reading_locked(s) {
        return;
    }
    commit_rename(s);
    let Some(d) = s.book.draft.as_mut() else { return };
    let Some(c) = d.chapters.get(i).cloned() else { return };
    let half = c.text.len() / 2;
    let cut = c.text.match_indices("\n\n").map(|(k, _)| k).min_by_key(|k| k.abs_diff(half));
    let Some(cut) = cut.filter(|k| *k > 0 && *k + 2 < c.text.len()) else {
        shell::toast(s, Tone::Warning, t("book.split_one_paragraph"));
        return;
    };
    let (head, tail) = (c.text[..cut].trim().to_owned(), c.text[cut..].trim().to_owned());
    let wa = head.split_whitespace().count() as u32;
    let wb = tail.split_whitespace().count() as u32;
    let total = (wa + wb).max(1) as f32;
    let first = DraftChapter {
        title: c.title.clone(),
        text: head,
        words: wa,
        est_s: c.est_s * wa as f32 / total,
        include: c.include,
        key: OnceLock::new(),
        breaks: OnceLock::new(),
    };
    let second = DraftChapter {
        title: format!("{} (2)", c.title),
        text: tail,
        words: wb,
        est_s: c.est_s * wb as f32 / total,
        include: c.include,
        key: OnceLock::new(),
        breaks: OnceLock::new(),
    };
    d.chapters.splice(i..=i, [first, second]);
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum FromBook {
    Copy,
    /// The book's own draft is lost, and there is no file to read again.
    Reopen,
}

fn start_blocker(s: &AppState) -> Option<String> {
    let none_selected = || s.book.draft.as_ref().is_some_and(|d| !d.chapters.iter().any(|c| c.include));
    readers_blocker(s).or_else(|| none_selected().then(|| t("book.select_one"))).or_else(|| cast_blocker(s))
}

fn readers_blocker(s: &AppState) -> Option<String> {
    match &s.shell.engine {
        EngineStatus::Ready { .. } => {}
        EngineStatus::Idle | EngineStatus::Starting { .. } => return Some(t("book.wait_engine")),
        _ => return Some(shell::engine_down(s, t("book.engine_down"))),
    }
    if !role_filled(s, Role::Narrator) {
        return Some(t("book.need_narrator"));
    }
    if used_roles(s).into_iter().any(|role| !samples::coming(s, role) && role_grayed(s, role).is_some()) {
        return Some(t("license.choose_voice"));
    }
    None
}

fn cast_blocker(s: &AppState) -> Option<String> {
    if !s.book.cast.imports.is_empty() {
        return Some(t("book.wait_voice"));
    }
    if s.book.voices > 1 {
        if !super::setuprun::has(s, "cast") {
            return Some(t("book.install_cast"));
        }
        // The engine finds who speaks in the chapters not searched yet before it reads them.
        for role in character_roles(s.book.voices, s.book.second) {
            if !role_filled(s, *role) {
                return Some(if *role == Role::Men { t("book.need_men") } else { t("book.need_women") });
            }
        }
    }
    None
}

/// A voice for the book is still to be made or brought in.
fn waits_for_voice(s: &AppState) -> bool {
    !s.book.cast.imports.is_empty() || used_roles(s).into_iter().any(|role| samples::coming(s, role))
}

fn character_roles(voices: u8, second: Role) -> &'static [Role] {
    match (voices, second) {
        (3, _) => &[Role::Men, Role::Women],
        (2, Role::Women) => &[Role::Women],
        (2, _) => &[Role::Men],
        _ => &[],
    }
}

pub(super) fn role_voice(s: &AppState, role: Role) -> Option<&VoiceInfo> {
    let find = |id: Option<&str>| id.and_then(|id| s.shell.voices.iter().find(|v| v.id == id));
    match role {
        Role::Narrator => find(s.book.cast.narrator.as_deref()).or_else(|| find(s.shell.active_voice.as_deref())),
        Role::Men => find(s.book.cast.men.as_deref()),
        Role::Women => find(s.book.cast.women.as_deref()),
    }
}

fn sample(s: &AppState, role: Role) -> Option<&Value> {
    s.book.cast.samples.iter().find(|(r, _)| *r == role).map(|(_, t)| t)
}

/// A generated sample, or else a voice picked for the role.
fn role_ready(s: &AppState, role: Role) -> bool {
    sample(s, role).is_some() || role_voice(s, role).is_some()
}

/// It has a voice, or gets one before the book's turn.
fn role_filled(s: &AppState, role: Role) -> bool {
    role_ready(s, role) || samples::coming(s, role)
}

fn role_grayed(s: &AppState, role: Role) -> Option<String> {
    let sample = sample(s, role).map(|t| t.get("not_commercial").and_then(Value::as_bool).unwrap_or(false));
    match (sample, role_voice(s, role)) {
        (Some(not_commercial), _) => license::personal_only(s, Item::Take { not_commercial }),
        (None, Some(v)) => license::personal_only(s, Item::Voice(v)),
        (None, None) => None,
    }
}

fn asks_origin(s: &mut AppState) -> bool {
    let voices: Vec<String> = used_roles(s)
        .into_iter()
        .filter(|role| sample(s, *role).is_none() && !samples::coming(s, *role))
        .filter_map(|role| role_voice(s, role).map(|v| v.id.clone()))
        .collect();
    voices.iter().any(|id| license::asks_origin(s, id, Pick::Nothing))
}

/// The roles this reading uses: the narrator and the character voices.
fn used_roles(s: &AppState) -> Vec<Role> {
    std::iter::once(Role::Narrator).chain(character_roles(s.book.voices, s.book.second).iter().copied()).collect()
}

/// A book voice made earlier for this book and role (opened again), for a role nobody picked yet.
fn reuse_book_voices(s: &mut AppState) {
    let Some(title) = s.book.draft.as_ref().map(book_title) else { return };
    for role in [Role::Narrator, Role::Men, Role::Women] {
        let empty = match role {
            Role::Narrator => s.book.cast.narrator.is_none(),
            Role::Men => s.book.cast.men.is_none(),
            Role::Women => s.book.cast.women.is_none(),
        };
        let found = s
            .shell
            .voices
            .iter()
            .rev()
            .filter(|v| license::personal_only(s, Item::Voice(v)).is_none())
            .find(|v| v.book.as_deref() == Some(title.as_str()) && v.book_role.as_deref() == Some(role.id()))
            .map(|v| v.id.clone());
        if let (true, Some(id)) = (empty, found) {
            set_role_voice(s, role, &id);
        }
    }
}

fn cast_voice(s: &AppState, role: Role) -> Option<&str> {
    if !character_roles(s.book.voices, s.book.second).contains(&role) {
        return None;
    }
    role_voice(s, role).map(|v| v.id.as_str())
}

/// The language the book is read in: its own (found in the file, or picked in Style while Book is shown).
pub fn book_language(s: &AppState) -> String {
    match s.book.draft.as_ref().filter(|d| !d.file.language.is_empty()) {
        Some(d) => d.file.language.clone(),
        None => super::speak::language(s),
    }
}

pub(super) fn set_role_voice(s: &mut AppState, role: Role, id: &str) {
    s.book.cast.set_voice(role, id);
}

/// The user's own choice of a voice, which no sample asked for before replaces.
pub(super) fn pick_role_voice(s: &mut AppState, role: Role, id: &str) {
    set_role_voice(s, role, id);
    s.book.cast.picked.retain(|r| *r != role);
    s.book.cast.picked.push(role);
}

/// The draft of this file is open, or kept while another one is.
fn has_draft(s: &AppState, path: &Path) -> bool {
    s.book.draft.as_ref().is_some_and(|d| d.file.path == path) || s.book.drafts.iter().any(|(p, _)| p == path)
}

/// Reads the speakers and voices of a book, also while another one is open.
fn with_cast<R>(s: &AppState, path: &Path, read: impl FnOnce(&Cast) -> R) -> Option<R> {
    if s.book.draft.as_ref().is_some_and(|d| d.file.path == path) {
        return Some(read(&s.book.cast));
    }
    let mut cast = Cast::default();
    restore_cast(&mut cast, read_slot(path)?.cast);
    Some(read(&cast))
}

fn change_cast(s: &mut AppState, path: &Path, change: impl FnOnce(&mut Cast)) {
    if s.book.draft.as_ref().is_some_and(|d| d.file.path == path) {
        return change(&mut s.book.cast);
    }
    let (Some(mut saved), Some(slot)) = (read_slot(path), slot_path(path)) else { return };
    let mut cast = Cast::default();
    if saved.cast.file.as_deref() == Some(path) {
        restore_cast(&mut cast, saved.cast);
    }
    change(&mut cast);
    saved.cast = saved_cast(&cast, Some(path));
    if let Ok(b) = serde_json::to_vec(&saved) {
        let _ = slot.write_whole(b);
    }
}

/// A new job takes the place of the ended ones for the same thing.
fn drop_ended(s: &mut AppState, ended: impl Fn(&super::queue::Item) -> bool) {
    let old: Vec<u64> = s.queue.items.iter().filter(|i| ended(i)).map(|i| i.id).collect();
    for id in old {
        s.queue.remove(id);
    }
}

/// Opens the book of a queue row.
fn open_button(p: Palette, item: &super::queue::Item) -> Option<El> {
    let path = item.job.as_ref()?.source.clone()?;
    let help = tf("book.open_entry", &[("title", &item.text)]);
    Some(icon_button(p, &format!("queue-book-open-{}", item.id), &icons::OPEN, &help, move |s| {
        shell::set_screen(s, Screen::Speak);
        open_entry(s, Some(path.clone()), None);
    }))
}

fn included(d: &Draft) -> Vec<BookChapterIn<'_>> {
    let chapters = (1..).zip(&d.chapters).filter(|(_, c)| c.include);
    chapters.map(|(at, c)| BookChapterIn { title: &c.title, text: &c.text, number: Some(at) }).collect()
}

fn book_title(d: &Draft) -> String {
    if d.file.title.trim().is_empty() { d.file.name.clone() } else { d.file.title.clone() }
}

/// Length and opening stand for the text: the draft changes a text only by splitting or joining chapters.
fn chapter_fingerprint(c: &DraftChapter) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    c.text.len().hash(&mut h);
    c.text.chars().take(32).for_each(|ch| ch.hash(&mut h));
    h.finish()
}

/// What `book.cast_status` depends on: every chapter's text (not whether it is picked), the mode and the language.
fn status_key(s: &AppState) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    for c in s.book.draft.iter().flat_map(|d| &d.chapters) {
        chapter_fingerprint(c).hash(&mut h);
    }
    (s.book.cast_mode.as_str(), book_language(s)).hash(&mut h);
    h.finish()
}

fn included_key(s: &AppState) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    for c in s.book.draft.iter().flat_map(|d| &d.chapters).filter(|c| c.include) {
        chapter_fingerprint(c).hash(&mut h);
    }
    s.book.cast_mode.as_str().hash(&mut h);
    h.finish()
}

/// Every picked chapter was searched before: the engine answers from what it kept, without Gemma.
fn fetch_kept_cast(s: &AppState) -> bool {
    s.book.voices > 1
        && s.book.cast.found.is_none()
        && s.book.cast.error.is_none()
        && s.book.cast.kept_req.is_none()
        && !search::runs(s)
        && status_known(s)
        && s.book.draft.as_ref().is_some_and(|d| d.chapters.iter().any(|c| c.include))
        && unsearched_note(s).is_none()
}

fn status_known(s: &AppState) -> bool {
    s.book.cast.status_req.is_none() && s.book.cast.status_for == status_key(s)
}

/// Asks the engine which chapters were searched before, whenever the chapters, the mode or the language change.
fn ask_status(s: &mut AppState) {
    if s.book.voices < 2
        || search::runs(s)
        || s.book.cast.status_req.is_some()
        || !shell::engine_ready(s)
        || !super::setuprun::has(s, "cast")
    {
        return;
    }
    let key = status_key(s);
    if key == s.book.cast.status_for {
        return;
    }
    let Some(d) = s.book.draft.as_ref() else { return };
    let all: Vec<BookChapterIn<'_>> =
        d.chapters.iter().map(|c| BookChapterIn { title: &c.title, text: &c.text, number: None }).collect();
    let (_, params) = protocol::book_cast(&all, &book_language(s), s.book.cast_mode);
    s.book.cast.status_req = shell::request(s, "book.cast_status", params);
    s.book.cast.status_for = key;
}

/// "10 of 40 chapters…" when chapters picked after the last search have no speakers found.
fn unsearched_note(s: &AppState) -> Option<String> {
    let d = s.book.draft.as_ref()?;
    let picked: Vec<&DraftChapter> = d.chapters.iter().filter(|c| c.include).collect();
    if !status_known(s) {
        return None;
    }
    let todo = picked.iter().filter(|c| !chapter_searched(s, c)).count();
    (todo > 0).then(|| tn("book.unsearched", picked.len() as u64, &[("todo", &todo)]))
}

/// A search ended: ask again which chapters are searched.
fn searched(c: &mut Cast) {
    c.status_for = 0;
}

/// Gemma has read this chapter's lines for the mode picked now.
fn chapter_searched(s: &AppState, c: &DraftChapter) -> bool {
    s.book.cast.searched.contains(&chapter_fingerprint(c))
}

/// A file or a book's texts are on their way into the workspace.
pub(super) fn opening(s: &AppState) -> bool {
    s.book.importing.is_some() || s.book.text_req.is_some()
}

pub(super) fn making_voice(s: &AppState) -> bool {
    s.book.sampling.is_some()
}

/// The engine is changing a book, or keeping a role's take as a voice.
pub(super) fn saving(s: &AppState) -> bool {
    let (b, c) = (&s.book, &s.book.cast);
    b.add_req.is_some()
        || b.reread_req.is_some()
        || b.check_req.is_some()
        || !b.changes.is_empty()
        || !c.imports.is_empty()
        || !b.adopting.is_empty()
}

/// Book's speaker search has the GPU: the speech models are paused until it ends.
pub fn finding_speakers(s: &AppState) -> bool {
    s.book.search.on() || s.book.cast.kept_req.is_some()
}

/// Only another mode drops the speakers found: chapters not searched yet are searched on their own, and the language
/// settles only after the voices load (a passing value dropped them).
fn drop_stale_cast(s: &mut AppState) -> bool {
    let c = &s.book.cast;
    if search::runs(s) || (c.found.is_none() && c.error.is_none()) {
        return false;
    }
    if c.error.is_some() && c.asked_key != included_key(s) {
        s.book.cast.error = None;
        return true;
    }
    if c.found.as_ref().is_none_or(|f| f.mode.is_empty() || f.mode == s.book.cast_mode.as_str()) {
        return false;
    }
    s.book.cast.found = None;
    s.book.cast.error = None;
    true
}

/// The speakers of chapters that were all searched before, which the engine answers at once.
fn ask_kept_cast(s: &mut AppState) {
    let Some(d) = s.book.draft.as_ref() else { return };
    let (method, params) = protocol::book_cast(&included(d), &book_language(s), s.book.cast_mode);
    let key = included_key(s);
    let req = shell::request(s, method, params);
    let error = req.is_none().then(|| shell::engine_down(s, t("book.no_engine")));
    let c = &mut s.book.cast;
    (c.asked_key, c.kept_req, c.error) = (key, req, error);
}

/// Why the roles get no new voice now, for a reason that the queue does not take away.
pub(super) fn generate_blocker(s: &AppState) -> Option<String> {
    if super::nomodel::is_on(s) {
        Some(t("no_model.new_voice"))
    } else if role_designer(s, &book_language(s)).is_none() {
        Some(t("book.gen_no_designer"))
    } else if s.book.voices < 2 || search::of_draft(s).is_some() {
        None
    } else if s.book.cast.found.is_none() {
        Some(t("book.find_first"))
    } else {
        unsearched_note(s)
    }
}

/// The model that makes a role's voice: OmniVoice, or in Commercial mode another one that speaks the book's language.
fn role_designer(s: &AppState, lang: &str) -> Option<String> {
    if super::speak::usable(s, "omnivoice") {
        return Some("omnivoice".into());
    }
    let mut designers = super::design::designers(s).into_iter().filter(|m| super::speak::usable(s, &m.id));
    designers.find(|m| m.design_languages.iter().any(|l| l == lang)).map(|m| m.id.clone())
}

fn sample_text(lang: &str, d: &Draft) -> String {
    let known = super::design::default_text(lang);
    if !known.is_empty() {
        return known.to_owned();
    }
    let mut out = String::new();
    for w in d.chapters.iter().filter(|c| c.include).flat_map(|c| c.text.split_whitespace()) {
        if !out.is_empty() {
            out.push(' ');
        }
        out.push_str(w);
        let n = out.chars().count();
        if (n >= 80 && w.ends_with(['.', '!', '?', '…'])) || n >= 200 {
            break;
        }
    }
    out
}

/// The design terms with the gender the user picked in place of Gemma's or the default one.
fn with_gender(description: &str, gender: Option<&str>) -> String {
    let Some(gender) = gender else { return description.to_owned() };
    let rest: Vec<&str> = description.split(", ").filter(|t| !matches!(t.trim(), "male" | "female")).collect();
    std::iter::once(gender).chain(rest).collect::<Vec<_>>().join(", ")
}

/// Turns the samples of the roles in use into voices (marked as this book's); the book starts once all are made.
fn import_samples(s: &mut AppState) -> bool {
    let Some(title) = s.book.draft.as_ref().map(book_title) else { return false };
    let lang = book_language(s);
    let wanted: Vec<(Role, Value)> = used_roles(s)
        .into_iter()
        .filter(|r| !samples::coming(s, *r))
        .filter_map(|r| sample(s, r).map(|t| (r, t.clone())))
        .collect();
    for (role, take) in wanted {
        let Some(params) = import_params(&title, &lang, role, &take) else { continue };
        match shell::request(s, "voices.import", params) {
            Some(id) => s.book.cast.imports.push((id, role)),
            None => {
                shell::toast(s, Tone::Danger, shell::engine_down(s, t("book.no_engine")));
                s.book.cast.imports.clear();
                return false;
            }
        }
    }
    !s.book.cast.imports.is_empty()
}

fn import_params(title: &str, lang: &str, role: Role, take: &Value) -> Option<Value> {
    let reference = take.get("reference").and_then(Value::as_str)?;
    Some(json!({
        "name": tf("book.voice_name", &[("title", &title), ("role", &role.lower())]),
        "reference_path": reference,
        "language": take.get("language").and_then(Value::as_str).unwrap_or(lang),
        "book": title,
        "book_role": role.id(),
    }))
}

fn sample_path(s: &AppState, role: Role) -> Option<PathBuf> {
    sample(s, role).and_then(|t| t.get("path")).and_then(Value::as_str).map(PathBuf::from)
}

/// What the role's ▶ plays: its generated sample, else the clip its voice speaks from in the book's language.
fn role_audio(s: &AppState, role: Role) -> Option<PathBuf> {
    if let Some(path) = sample_path(s, role) {
        return Some(path);
    }
    let v = role_voice(s, role)?;
    let lang = book_language(s);
    let file = if v.references.contains(&lang) { format!("reference_{lang}.wav") } else { "reference.wav".into() };
    let voices = super::onboarding::data_dir().join("voices");
    voices.child(&v.id).and_then(|voice| voice.child(file)).ok().map(|path| path.to_path_buf())
}

fn take_playing(s: &AppState, path: &Path) -> bool {
    s.playbar.now.as_ref().is_some_and(|n| n.path == path && n.status == playbar::Status::Playing)
}

fn play_take(s: &mut AppState, role: Role) {
    let Some(path) = role_audio(s, role) else { return };
    let name = match role_voice(s, role) {
        Some(v) if sample(s, role).is_none() => Said::plain(v.name.clone()),
        _ => Said::new(move || tf("book.play_new_voice", &[("role", &role.lower())])),
    };
    let what = Said::new(move || tf("book.play_role", &[("role", &role.lower())]));
    if let Err(e) = playbar::toggle(s, &path, name, what, playbar::Source::Speak) {
        shell::toast(s, Tone::Danger, e);
    }
}

/// The engine's estimate of a text's length.
const WORDS_A_MINUTE: f32 = 145.0;

const CAST_NAMES: usize = 3;

fn cast_caption(c: &BookCast) -> String {
    let (men, women, narrator) = c.lines.as_ref().map_or((0, 0, 0), |l| (l.men, l.women, l.narrator));
    let mut parts = vec![
        tn("book.cast_men", men.into(), &[("count", &group(men))]),
        tn("book.cast_women", women.into(), &[("count", &group(women))]),
        tf("book.cast_narrator", &[("count", &group(narrator))]),
    ];
    let mut cast: Vec<_> = c.characters.iter().collect();
    cast.sort_by_key(|x| std::cmp::Reverse(x.lines));
    if !cast.is_empty() {
        let mut names: Vec<&str> = cast.iter().take(CAST_NAMES).map(|x| x.name.as_str()).collect();
        if cast.len() > CAST_NAMES {
            names.push("…");
        }
        parts.push(names.join(&t("common.list_separator")));
    }
    parts.join(" · ")
}

fn start(s: &mut AppState) {
    commit_rename(s);
    drop_stale_cast(s);
    if let Some(why) = start_blocker(s) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    if asks_origin(s) || import_samples(s) {
        return;
    }
    if refuses_here(s) {
        return;
    }
    let model = super::speak::asked_model(s, &book_language(s), false);
    let Some((_, mut params)) = start_request(s, &model) else { return };
    let chapters = params["chapters"].take();
    params.as_object_mut().map(|p| p.remove("chapters"));
    await_voices(s, &mut params);
    let picked = s.book.draft.iter().flat_map(|d| &d.chapters).filter(|c| c.include);
    let audio_s = picked.map(|c| c.est_s).sum();
    turn::add(s, Step::Start, params, Some(chapters), audio_s);
}

fn start_request(s: &AppState, model: &str) -> Option<protocol::Request> {
    let d = s.book.draft.as_ref()?;
    let voice = role_voice(s, Role::Narrator).map(|v| v.id.as_str()).unwrap_or_default();
    let lang = book_language(s);
    let reader = super::speak::read_by(s, &lang, model, false);
    let out = super::formats::output_format(s);
    let title = book_title(d);
    Some(protocol::book_start(&BookParams {
        title: &title,
        source: d.file.path.to_str(),
        format: Some(&d.file.format),
        chapters: included(d),
        total: d.chapters.len(),
        voice_id: voice,
        language: &lang,
        expressiveness: s.book.expressiveness,
        voice_match: s.speak.voice_match,
        quality: s.speak.quality,
        speed: s.speak.speed,
        accent: super::speak::accent_with(s, &lang, &reader).map(|_| d.native_voice),
        output_format: &out,
        m4b: s.book.m4b,
        read_titles: s.book.read_titles,
        exact_stress: super::speak::exact_stress(s),
        normox: super::normox::wanted(s, &lang),
        readings: d.unsure.readings(&lang),
        scene_separators: &d.scene_separators,
        scene_pauses: d.scene_pauses,
        model,
        men: cast_voice(s, Role::Men),
        women: cast_voice(s, Role::Women),
        cast: if s.book.voices > 1 { s.book.cast_mode } else { CastMode::Fast },
    }))
}

fn resume(s: &mut AppState) {
    let Some(id) = on_show(s).map(|p| p.id.clone()) else { return };
    let mut params = json!({ "id": id });
    if lacks_only_m4b(s) {
        output_now(s, &mut params);
    } else {
        settings_now(s, &mut params);
    }
    places_now(s, &mut params);
    skip_now(s, &mut params);
    let audio_s = unread_s(s);
    turn::add(s, Step::Resume, params, None, audio_s);
}

/// Seconds of speech in the selected chapters that are not read yet, at the speed 1.
fn unread_s(s: &AppState) -> f32 {
    unread(s).into_iter().map(|(_, c)| c.est_s).sum()
}

/// `chapters`: the chapters to read again, all of them when `None`.
fn reread(s: &mut AppState, chapters: Option<Vec<u32>>) {
    let Some(book) = on_show(s) else { return };
    if let Some(lack) = lacks_model(s, book) {
        return shell::toast(s, Tone::Warning, lack.why);
    }
    let id = book.id.clone();
    let audio_s = book.chapter_list.iter().filter(|c| chapters.as_ref().is_none_or(|only| only.contains(&c.index)));
    // What the book has still to read is made by its own item, if it has one in line.
    let unread = if turn::waits(s) || turn::starting(s) { 0.0 } else { unread_s(s) };
    let audio_s = audio_s.map(|c| c.audio_s).sum::<f32>() * s.speak.speed.max(0.5) + unread;
    let (_, mut p) = protocol::book_reread(&id, chapters.as_deref());
    settings_now(s, &mut p);
    places_now(s, &mut p);
    select(s, chapters.as_deref());
    skip_now(s, &mut p);
    turn::add(s, Step::Reread, p, None, audio_s);
}

/// The chapters of the book are selected in the draft, so that they are read.
fn select(s: &mut AppState, chapters: Option<&[u32]>) {
    let keys = s.book.book_texts.iter().enumerate();
    let keys = keys.filter(|(at, _)| chapters.is_none_or(|only| only.contains(&(*at as u32))));
    let keys: Vec<u64> = keys.map(|(_, b)| b.key).collect();
    let chapters = s.book.draft.iter_mut().flat_map(|d| &mut d.chapters);
    chapters.filter(|c| keys.contains(&c.key())).for_each(|c| c.include = true);
}

/// The chapters that have sound, also a half-read one, once a chapter is read: no chapter is to mix two voices.
fn begun_chapters(b: &BookSummary) -> Vec<u32> {
    let rows = &b.chapter_list;
    let is_read = rows.iter().any(|c| c.status == "done");
    rows.iter().filter(|c| is_read && (c.status == "done" || c.segment > 0)).map(|c| c.index).collect()
}

fn reread_all(s: &mut AppState) {
    if asks_origin(s) {
        return;
    }
    let Some(b) = linked(s) else { return };
    let chapters = begun_chapters(b);
    let is_whole = chapters.len() == b.chapter_list.len();
    reread(s, (!is_whole).then_some(chapters));
}

fn reread_all_button(s: &AppState, p: Palette) -> Option<El> {
    let b = linked(s)?;
    if reading_locked(s) || turn::in_line(s) {
        return None;
    }
    let chapters = begun_chapters(b).len();
    let mut sent = json!({});
    voices_now(s, &mut sent);
    let (before, after) = (Readers::of(b), Readers::of(b).after(&sent));
    let is_other = before.ids().into_iter().zip(after.ids()).any(|(before, now)| before.is_some() && before != now);
    if chapters == 0 || !is_other {
        return None;
    }
    let block = readers_blocker(s).or_else(|| kept_blocker(s, b)).or_else(|| cast_blocker(s));
    let help = block.clone().or_else(|| super::queue::waits_turn(s).then(|| t("speak.add_to_queue")));
    let button = Button::new(tn("book.reread_all", chapters as u64, &[]))
        .ghost()
        .icon(&icons::REFRESH)
        .small()
        .key("book-reread-all")
        .disabled(block.is_some() || s.book.link_req.is_some())
        .on_press(reread_all);
    Some(match help {
        Some(help) => button.help(help).build(p),
        None => button.build(p),
    })
}

/// The voice a book reads a role with.
fn book_role_voice(b: &BookSummary, role: Role) -> Option<&str> {
    match role {
        Role::Narrator => b.voice_id.as_deref(),
        _ => b.voices.as_ref().and_then(|v| v.get(role.id())).and_then(|v| v.as_deref()),
    }
}

/// Whitespace, pause-only and wordless paragraphs aside, the text a book keeps of a chapter.
fn text_key(text: &str) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    let mut kept = text
        .trim()
        .split("\n\n")
        .map(str::trim)
        .filter(|p| !p.is_empty() && !is_pause_only_para(p) && pack::has_words(p))
        .peekable();
    if kept.peek().is_none() {
        text.trim().hash(&mut h);
    } else {
        for (i, p) in kept.enumerate() {
            if i > 0 {
                "\n\n".hash(&mut h);
            }
            p.hash(&mut h);
        }
    }
    h.finish()
}

fn path_key(path: &Path) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    path.to_string_lossy().trim().hash(&mut h);
    h.finish()
}

/// A chapter's text as its book has it, with its [`text_key`].
struct BookText {
    key: u64,
    text: String,
}

fn book_texts(rows: &Value) -> Vec<BookText> {
    let text = |row: &Value| row["text"].as_str().unwrap_or_default().trim().to_owned();
    let rows = rows.as_array().into_iter().flatten().map(text);
    rows.map(|text| BookText { key: text_key(&text), text }).collect()
}

/// Stands for a book of this title and these texts.
pub(super) fn book_key<'a>(title: &str, texts: impl Iterator<Item = &'a str>) -> u64 {
    key_of(title, texts.map(text_key))
}

fn draft_key(d: &Draft) -> u64 {
    key_of(&book_title(d), d.chapters.iter().filter(|c| c.include).map(DraftChapter::key))
}

fn key_of(title: &str, keys: impl Iterator<Item = u64>) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    title.hash(&mut h);
    keys.for_each(|key| key.hash(&mut h));
    h.finish()
}

/// The book the draft's chapters are read into, while it is the one loaded.
fn linked(s: &AppState) -> Option<&BookSummary> {
    loaded(s, s.book.draft.as_ref()?.book_id.as_deref()?)
}

fn loaded<'a>(s: &'a AppState, id: &str) -> Option<&'a BookSummary> {
    s.book.project.iter().chain(&s.book.aside).find(|b| b.id == id)
}

/// The book the Book screen shows.
fn on_show(s: &AppState) -> Option<&BookSummary> {
    linked(s).or(s.book.project.as_ref())
}

/// A draft chapter's place in its book and how far it is read.
fn book_row<'a>(s: &'a AppState, c: &DraftChapter) -> Option<(&'a BookSummary, &'a BookChapterRow)> {
    let b = linked(s)?;
    let key = c.key();
    let at = s.book.book_texts.iter().position(|b| b.key == key)?;
    Some((b, b.chapter_list.iter().find(|r| r.index as usize == at)?))
}

fn other_mode(s: &AppState, b: &BookSummary) -> Option<String> {
    let commercial = license::made_commercially(s, b).then(|| t("license.made_commercial"));
    commercial.or_else(|| license::personal_only(s, Item::Book(b)))
}

/// A book read from the draft's file before: the draft goes on with it rather than making another. Of several it is
/// one that this mode goes on with.
fn same_file_book(s: &AppState) -> Option<String> {
    let d = s.book.draft.as_ref().filter(|d| d.book_id.is_none())?;
    let path = d.file.path.to_str()?;
    s.book
        .recent
        .iter()
        .filter(|b| b.source.as_deref() == Some(path))
        .max_by_key(|b| (other_mode(s, b).is_none(), b.id.clone()))
        .map(|b| b.id.clone())
}

/// Draft, In progress or Finished: the book the draft sets up, as far as it is read.
fn draft_status(s: &AppState) -> (String, Tone, bool) {
    let id = s.book.draft.as_ref().and_then(|d| d.book_id.as_deref());
    let b = id.and_then(|id| turn::summary(s, id));
    if turn::in_line(s) {
        return (t("book.in_queue"), Tone::Accent, false);
    }
    match b {
        Some(b) if b.status == "running" => (t("book.status_in_progress"), Tone::Accent, true),
        Some(b) if b.status == "paused" && !turn::starting(s) => {
            let (word, tone) = status_word(b);
            (word, tone, false)
        }
        Some(b) if b.chapters_done == 0 => (t("book.status_draft"), Tone::Neutral, false),
        Some(b) => {
            let all = s
                .book
                .draft
                .iter()
                .flat_map(|d| &d.chapters)
                .filter(|c| c.include)
                .all(|c| book_row(s, c).is_some_and(|(_, r)| r.status == "done"));
            if all && b.status == "done" {
                (t("book.status_finished"), Tone::Success, false)
            } else {
                (t("book.status_in_progress"), Tone::Warning, false)
            }
        }
        None => {
            let sent = s.book.draft.as_ref().and_then(|d| s.queue.same_book(draft_key(d)));
            match sent.map(|item| item.status) {
                None => (t("book.status_draft"), Tone::Neutral, false),
                Some(Status::Running) => (t("book.in_queue"), Tone::Accent, false),
                Some(Status::Done) => (t("book.status_finished"), Tone::Success, false),
                Some(_) => (t("book.status_in_progress"), Tone::Warning, false),
            }
        }
    }
}

/// Takes a chapter out of the draft (the file is not changed).
fn remove_chapter(s: &mut AppState, i: usize) {
    if reading_locked(s) {
        return;
    }
    commit_rename(s);
    if let Some(d) = s.book.draft.as_mut()
        && i < d.chapters.len()
        && d.chapters.len() > 1
    {
        d.chapters.remove(i);
    }
}

/// Asks the draft's book for its chapters' texts, to know which draft chapters it holds.
fn link_book(s: &mut AppState) {
    s.book.link_failed = None;
    ask_link(s);
}

fn ask_link(s: &mut AppState) {
    let Some(id) = s.book.draft.as_ref().and_then(|d| d.book_id.clone()) else {
        s.book.link_failed = None;
        return;
    };
    s.book.link_req = shell::request(s, "book.get", json!({ "id": id, "text": true }));
    s.book.relink |= s.book.link_req.is_none();
    let later = shell::clock_now(s) + LINK_LATER;
    if let Some(failed) = &mut s.book.link_failed {
        failed.again_at = later;
    }
}

const LINK_LATER: f64 = 30.0;

/// The engine did not give the draft's book.
struct LinkFailed {
    times: u8,
    why: String,
    again_at: f64,
}

/// The first failures are asked again soon and not said.
const QUIET_FAILURES: u8 = 3;

/// What the draft's book waits for while its settings are not known.
fn not_opened(s: &AppState) -> String {
    let failed = s.book.link_failed.as_ref().filter(|failed| failed.times >= QUIET_FAILURES);
    failed.map_or_else(|| t("modules.busy_opening"), |failed| failed.why.clone())
}

/// When the draft's book is asked for again.
pub fn due(s: &AppState) -> Option<f64> {
    let failed = s.book.link_failed.as_ref().filter(|_| s.book.link_req.is_none())?;
    Some(failed.again_at).filter(|at| *at > shell::clock_now(s))
}

fn cloud_mark(p: Palette) -> (El, String) {
    (icon_el(&icons::CLOUD, 15.0, p.accent), t("cloud.chapter_reads"))
}

/// The cells of a chapter read into the book: how far, read again, play.
fn read_cells(
    s: &AppState,
    p: Palette,
    mut r: El,
    meta: El,
    b: &BookSummary,
    c: &BookChapterRow,
    in_the_cloud: bool,
) -> El {
    let idx = c.index;
    let running = b.status == "running";
    let (mark, help): (El, String) = match c.status.as_str() {
        _ if in_the_cloud => cloud_mark(p),
        "done" => (icon_el(&icons::CHECK, 14.0, p.ok), tf("book.chapter_read", &[("len", &fmt_len(c.audio_s))])),
        "partial" if running => (
            status_dot(p, Tone::Accent, true),
            if c.segments > 0 {
                tf("book.chapter_reading_part", &[("part", &c.segment.min(c.segments)), ("total", &c.segments)])
            } else {
                t("book.chapter_reading")
            },
        ),
        "partial" => (
            icon_el(&icons::PAUSE, 13.0, p.warn),
            tf("book.chapter_stopped", &[("part", &c.segment), ("total", &c.segments.max(c.segment))]),
        ),
        _ => (el().size(10.0, 10.0).radius(5.0).border(1.0, p.text_faint), t("book.chapter_waiting")),
    };
    if c.status == "done" && in_cloud(s).is_none() && other_mode(s, b).is_none() {
        r = r.child(turn::again_button(s, p, idx));
    }
    let state =
        el().key(format!("book-state{idx}")).size(28.0, 28.0).center().label(help.clone()).help(help).child(mark);
    if c.status == "done" {
        let playing = chapter_playing(s, idx);
        let btn = el()
            .key(format!("book-play{idx}"))
            .role("button")
            .label(if playing { t("book.pause_audio") } else { t("book.play_audio") })
            .size(28.0, 28.0)
            .radius(14.0)
            .center()
            .hover(rune::Color::WHITE.alpha(0.1))
            .focusable(true)
            .motion(motion::UI)
            .on_press(move |s: &mut AppState| play_chapter(s, idx))
            .child(icon_el(if playing { &icons::PAUSE } else { &icons::PLAY }, 12.0, p.on_accent));
        r.child(state).child(meta).child(accent_glass(p, btn))
    } else {
        r.child(meta).child(state)
    }
}

/// Who reads a book: its narrator and its character voices.
struct Readers {
    narrator: Option<String>,
    voices: Option<std::collections::BTreeMap<String, Option<String>>>,
}

impl Readers {
    fn of(b: &BookSummary) -> Self {
        Readers { narrator: b.voice_id.clone(), voices: b.voices.clone() }
    }

    /// Changed by a request as the engine does it: what the request leaves out stays.
    fn after(mut self, sent: &Value) -> Self {
        if let Some(id) = sent["voice_id"].as_str() {
            self.narrator = Some(id.to_owned());
        }
        if let Some(given) = sent["voices"].as_object() {
            let given = given.iter().map(|(role, id)| (role.clone(), id.as_str().map(str::to_owned)));
            self.voices.get_or_insert_default().extend(given);
        }
        self
    }

    /// The voices of the narration, the men's and the women's lines. The narrator reads for a role without a voice.
    fn ids(&self) -> [Option<&str>; 3] {
        let narrator = self.narrator.as_deref();
        let role = |role: Role| self.voices.as_ref().and_then(|v| v.get(role.id())?.as_deref()).or(narrator);
        [narrator, role(Role::Men), role(Role::Women)]
    }
}

/// Notes the roles whose voice is still to be made: the book gets it at its turn, and the engine never sees the note.
fn await_voices(s: &AppState, params: &mut Value) {
    for role in used_roles(s) {
        if let Some(item) = samples::item(s, role) {
            params[turn::AWAITS][role.id()] = json!(super::queue::books::Awaited { item, voice: None });
        }
    }
}

/// The voices that Resume or Read the book sends for the draft's book.
fn voices_now(s: &AppState, params: &mut Value) {
    await_voices(s, params);
    params["voice_id"] = json!(role_voice(s, Role::Narrator).map(|v| v.id.clone()));
    if s.book.voices > 1 {
        params["voices"] = json!({ "men": cast_voice(s, Role::Men), "women": cast_voice(s, Role::Women) });
        params["cast"] = json!(s.book.cast_mode.as_str());
    }
}

/// Who reads the draft's book now, and who after Resume or Read the book.
fn readers(s: &AppState, b: &BookSummary) -> (Readers, Readers) {
    let mut sent = json!({});
    if !lacks_only_m4b(s) {
        voices_now(s, &mut sent);
    }
    (Readers::of(b), Readers::of(b).after(&sent))
}

/// The draft's voices and Output choices, for the chapters its book reads from now on (resumed, read again).
fn settings_now(s: &AppState, params: &mut Value) {
    if linked(s).is_none() {
        return;
    }
    voices_now(s, params);
    output_now(s, params);
}

fn output_now(s: &AppState, params: &mut Value) {
    for (key, on) in
        [("m4b", s.book.m4b), ("read_titles", s.book.read_titles), ("exact_stress", super::speak::exact_stress(s))]
    {
        params[key] = json!(on);
    }
    let lang = book_language(s);
    params["normox"] = json!(super::normox::wanted(s, &lang));
    // Without any the book keeps its own.
    let readings = s.book.draft.as_ref().map(|d| d.unsure.readings(&lang)).unwrap_or_default();
    if readings.as_array().is_some_and(|r| !r.is_empty()) {
        params["readings"] = readings;
    }
    if let Some(d) = s.book.draft.as_ref() {
        if d.scene_separators_known || !d.scene_separators.is_empty() {
            params["scene_separators"] = json!(&d.scene_separators);
        }
        if d.scene_separators_known || !d.scene_pauses {
            params["scene_pauses"] = json!(d.scene_pauses);
        }
    }
}

/// Hands the Output choices to the draft's book at once: one being read makes its M4B by the box checked last.
fn send_settings(s: &mut AppState) {
    if turn::waits(s) {
        return;
    }
    let Some(id) = linked(s).map(|b| b.id.clone()) else { return };
    let params = json!({ "id": id, "m4b": s.book.m4b, "read_titles": s.book.read_titles });
    set_book(s, params);
}

/// Changes the settings of a book for what it reads from now on.
fn set_book(s: &mut AppState, params: Value) {
    if let Some((_, own)) = s.book.settings.as_mut().filter(|(of, _)| params["id"] == **of) {
        own["m4b"] = params["m4b"].clone();
    }
    if let Some((id, asks_m4b)) = params["id"].as_str().zip(params["m4b"].as_bool()) {
        cloud::book_asks(s, id, asks_m4b);
    }
    let req = shell::request(s, "book.settings", params);
    s.book.changes.extend(req);
}

/// A chapter of the draft's book is read and its file is there.
fn has_files(s: &AppState) -> bool {
    linked(s).is_some_and(|b| {
        b.chapter_list.iter().any(|c| c.path.as_ref().is_some_and(|p| FullPath::full(p).is_ok_and(|p| p.is_file())))
    })
}

/// A chapter of the draft's book is read already.
pub(super) fn has_read(s: &AppState) -> bool {
    linked(s).is_some_and(|b| b.chapters_done > 0)
}

/// Something of the draft's book is spoken, if only the beginning of a chapter.
pub(super) fn has_sound(s: &AppState) -> bool {
    has_read(s) || linked(s).is_some_and(|b| b.chapter_list.iter().any(|c| c.segment > 0))
}

/// While the draft's book is read, its chapters and voices stay as they are: Pause unlocks them.
pub(super) fn reading_locked(s: &AppState) -> bool {
    in_cloud(s).is_some() || linked(s).is_some_and(|b| b.status == "running") || turn::starting(s)
}

/// The job that reads chapters of the draft's book in the cloud.
fn in_cloud(s: &AppState) -> Option<&queue::Begun> {
    s.queue.reads_for(s.book.draft.as_ref()?.book_id.as_deref()?)?.begun()
}

/// The cloud has this chapter of the draft's book still to give.
fn cloud_reads(s: &AppState, c: &DraftChapter) -> bool {
    let is_sent = in_cloud(s).is_some_and(|begun| begun.sent.iter().any(|sent| sent.key == c.key()));
    is_sent && book_row(s, c).is_none_or(|(_, row)| row.status != "done")
}

fn settings(s: &AppState) -> Option<&Value> {
    let (id, settings) = s.book.settings.as_ref()?;
    linked(s).filter(|b| b.id == *id).map(|_| settings)
}

/// Only the cloud and a finished book without its M4B need them: Resume reads the book on with what the screen shows.
fn ask_settings(s: &mut AppState) {
    let is_linking = s.book.link_req.is_some() || s.book.link_failed.is_some() || s.book.relink;
    if is_linking || !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        return;
    }
    let lacks_m4b = |b: &BookSummary| b.status == "done" && s.book.m4b && b.m4b.is_none();
    let needs = |b: &&BookSummary| b.status != "running" && (cloud::usable(s) || lacks_m4b(b));
    let Some(id) = linked(s).filter(needs).map(|b| b.id.clone()) else { return };
    let is_asked = s.book.settings_req.as_ref().is_some_and(|(_, of)| *of == id);
    if is_asked || settings(s).is_some() {
        return;
    }
    let (m, p) = protocol::book_id_request("book.get", &id);
    s.book.settings_req = shell::request(s, m, p).map(|req| (req, id));
}

/// The selected chapters that are not read, with their places in the draft.
fn unread(s: &AppState) -> Vec<(usize, &DraftChapter)> {
    let is_read = |c: &DraftChapter| book_row(s, c).is_some_and(|(_, row)| row.status == "done");
    let chapters = s.book.draft.iter().flat_map(|d| d.chapters.iter().enumerate());
    chapters.filter(|(_, c)| c.include && !is_read(c)).collect()
}

/// The selected chapters the book does not have yet, with their place in the draft.
fn new_chapters(s: &AppState) -> Vec<(usize, &DraftChapter)> {
    let Some(d) = s.book.draft.as_ref() else { return Vec::new() };
    let have: Vec<u64> =
        if linked(s).is_some() { s.book.book_texts.iter().map(|b| b.key).collect() } else { Vec::new() };
    d.chapters.iter().enumerate().filter(|(_, c)| c.include && !have.contains(&c.key())).collect()
}

/// Every wanted chapter of the draft's book is read, and its reading ended before the M4B was made.
fn lacks_only_m4b(s: &AppState) -> bool {
    let was_asked = settings(s).is_some_and(|own| own["m4b"] == true);
    let is_ended = |b: &&BookSummary| match b.status.as_str() {
        "paused" | "error" | "cancelled" => in_cloud(s).is_none(),
        "done" => s.book.m4b && was_asked && b.m4b.is_none(),
        _ => false,
    };
    let left = not_now(s).unwrap_or_default();
    let is_read = |b: &BookSummary| {
        let rows = || b.chapter_list.iter();
        rows().any(|c| c.status == "done") && rows().all(|c| c.status == "done" || left.contains(&c.index))
    };
    linked(s).filter(is_ended).is_some_and(is_read) && new_chapters(s).is_empty()
}

/// Why the book cannot be read with a voice that it keeps for a role while one voice is chosen, or with its model.
fn kept_blocker(s: &AppState, b: &BookSummary) -> Option<String> {
    let roles = [(Role::Men, "book.role_men"), (Role::Women, "book.role_women")].into_iter();
    let kept = roles.filter(|_| s.book.voices < 2).filter_map(|(role, name)| Some((book_role_voice(b, role)?, name)));
    let of_voice = kept.into_iter().find_map(|(id, name)| {
        let said = [("role", &t(name) as &dyn std::fmt::Display), ("three", &t("book.voices_three"))];
        if shell::voices_listed(s) && !s.shell.voices.iter().any(|v| v.id == id) {
            return Some(tf("book.role_voice_gone", &said));
        }
        voice_grayed(s, id).then(|| tf("book.m4b_personal_role", &said))
    });
    of_voice.or_else(|| {
        let missing = lacks_model(s, b).map(|lack| lack.why);
        missing.or_else(|| license::personal_only(s, Item::Model(own_model(s, b)?)))
    })
}

fn voice_grayed(s: &AppState, id: &str) -> bool {
    let voice = s.shell.voices.iter().find(|v| v.id == id);
    voice.is_some_and(|v| license::personal_only(s, Item::Voice(v)).is_some())
}

fn read_blocker(s: &AppState) -> Option<String> {
    let Some(b) = linked(s) else { return start_blocker(s) };
    if b.status == "running" {
        return None;
    }
    if let Some(why) = other_mode(s, b) {
        return Some(why);
    }
    if in_cloud(s).is_some() {
        return Some(t("cloud.book_reads"));
    }
    let why = if lacks_only_m4b(s) {
        let why = queue::view::no_aac(s).filter(|_| s.book.m4b);
        why.map(|why| format!("{why} {}", tf("book.m4b_deselect", &[("box", &t("book.make_m4b"))])))
    } else if new_chapters(s).is_empty() {
        unread(s).is_empty().then(|| nothing_to_read(s))
    } else {
        start_blocker(s)
    };
    let grayed = |id: &str| voice_grayed(s, id);
    why.or_else(|| {
        let after = readers(s, b).1;
        after.ids().into_iter().flatten().any(grayed).then(|| {
            if !lacks_only_m4b(s) {
                return t("license.choose_voice");
            }
            let roles = [(Role::Men, "book.role_men"), (Role::Women, "book.role_women")].into_iter();
            // With one voice picked, ↻ leaves the men's and women's voices of the book as they are.
            let left = roles.filter(|(role, _)| s.book.voices < 2 && book_role_voice(b, *role).is_some_and(grayed));
            match left.map(|(_, name)| t(name)).collect::<Vec<_>>().join(", ") {
                role if role.is_empty() => t("book.m4b_personal_voice"),
                role => tf("book.m4b_personal_role", &[("role", &role), ("three", &t("book.voices_three"))]),
            }
        })
    })
}

/// The places in the draft of a book's chapters. One that was split has the place of its first part and one that was
/// joined that of the whole; `None` when the draft does not tell.
fn places_in(d: &Draft, book: &[BookText]) -> Vec<Option<u64>> {
    let all = |is: &dyn Fn(&DraftChapter) -> bool| -> Vec<usize> {
        (0..d.chapters.len()).filter(|at| is(&d.chapters[*at])).collect()
    };
    let place = |(i, b): (usize, &BookText)| {
        let twins = |of: &[BookText]| of.iter().filter(|other| other.key == b.key).count();
        let mut found = all(&|c| c.key() == b.key);
        if found.len() < twins(book) {
            found.extend(split_at(d, b));
            found.extend(all(&|c| c.key() != b.key && c.text.contains(&b.text)));
            found.sort_unstable();
        }
        found.get(twins(&book[..i])).filter(|_| found.len() == twins(book)).map(|at| *at as u64 + 1)
    };
    book.iter().enumerate().map(place).collect()
}

/// Where chapters begin that make up at least a third of the text: a short one alone can be in it by chance.
fn split_at(d: &Draft, b: &BookText) -> Vec<usize> {
    let is_part = |c: &DraftChapter| c.key() != b.key && !c.text.trim().is_empty() && b.text.contains(c.text.trim());
    let (mut at, mut found) = (0, Vec::new());
    for run in d.chapters.chunk_by(|a, b| is_part(a) == is_part(b)) {
        if is_part(&run[0]) && run.iter().map(|c| c.text.len()).sum::<usize>() * 3 >= b.text.len() {
            found.push(at);
        }
        at += run.len();
    }
    found
}

/// The places of the chapters of the book `id`, when the open document is the one it was read from.
fn numbers_in_book(s: &AppState, id: &Value) -> Option<Vec<Option<u64>>> {
    linked(s).filter(|b| *id == b.id.as_str())?;
    Some(places_in(s.book.draft.as_ref()?, &s.book.book_texts))
}

fn list_len(s: &AppState) -> usize {
    s.book.draft.as_ref().map_or(0, |d| d.chapters.len())
}

/// Tells the engine the places of the chapters of `params`' book, when the open document has every one of them.
fn places_now(s: &AppState, params: &mut Value) {
    let numbers = numbers_in_book(s, &params["id"]);
    if let Some(numbers) = numbers.filter(|numbers| numbers.iter().all(Option::is_some)) {
        (params["numbers"], params["total"]) = (json!(numbers), json!(list_len(s)));
    }
}

/// The chapters of the draft's book that are neither read nor selected, each with whether the draft has it; `None` when
/// the draft does not tell.
fn deselected(s: &AppState) -> Option<Vec<(u32, bool)>> {
    let b = linked(s).filter(|_| !s.book.book_texts.is_empty())?;
    let mut drafted: HashMap<u64, bool> = HashMap::new();
    for c in s.book.draft.iter().flat_map(|d| &d.chapters) {
        *drafted.entry(c.key()).or_default() |= c.include;
    }
    let left = |row: &BookChapterRow| {
        let selected = s.book.book_texts.get(row.index as usize).and_then(|b| drafted.get(&b.key));
        (selected != Some(&true)).then_some((row.index, selected.is_some()))
    };
    Some(b.chapter_list.iter().filter(|row| row.status != "done").filter_map(left).collect())
}

fn not_now(s: &AppState) -> Option<Vec<u32>> {
    Some(deselected(s)?.into_iter().map(|(index, _)| index).collect())
}

/// Tells the engine which chapters of `params`' book are not to be read now.
fn skip_now(s: &AppState, params: &mut Value) {
    if let Some(left) = not_now(s).filter(|_| linked(s).is_some_and(|b| params["id"] == b.id.as_str())) {
        params["skip"] = json!(left);
    }
}

fn chooser(s: &mut AppState) -> &mut Chooser {
    &mut s.book.chooser
}

const RULES: chooser::Rules = chooser::Rules { refuses, lacks, says, not_here, kept: Some(KEPT) };
const KEPT: chooser::Kept = chooser::Kept { is_cloud: is_for_cloud, picked };

fn picked(s: &mut AppState, is_cloud: bool) {
    super::speak::read_in(s, is_cloud);
    s.book.again_for = sent_before(s).filter(|_| is_cloud).map(|(key, _)| key);
}

/// The key of a draft that is in the queue for the cloud already, and what says so.
fn sent_before(s: &AppState) -> Option<(u64, String)> {
    let key = draft_key(unlinked(s)?);
    Some((key, queue::book_again(s, key)?))
}

/// The cloud is chosen for the draft, or its own model needs it.
fn is_for_cloud(s: &AppState) -> bool {
    match linked(s) {
        Some(b) => cloud::usable(s) && (s.speak.in_cloud || lacks_model(s, b).is_some_and(|lack| lack.is_of_cloud())),
        None => voicemodels::in_cloud(s, &book_language(s)).is_some(),
    }
}

/// Why this computer cannot read the draft.
fn not_here(s: &AppState) -> Option<voicemodels::NotHere> {
    match linked(s) {
        Some(b) => lacks_model(s, b).filter(|_| !lacks_only_m4b(s)),
        None => super::speak::not_here(s, &book_language(s)),
    }
}

fn refuses_here(s: &mut AppState) -> bool {
    let has_cloud = || order(s).is_some_and(|order| chooser::may_be_offered(s, &order));
    let why = not_here(s).map(|lack| lack.said(has_cloud()));
    why.map(|why| shell::toast(s, Tone::Warning, why)).is_some()
}

/// The model that the book was begun with, and keeps; `None` when it is Auto or not known.
fn own_model<'a>(s: &'a AppState, b: &'a BookSummary) -> Option<&'a str> {
    let told = || settings(s).filter(|_| linked(s).is_some_and(|open| open.id == b.id))?["model"].as_str();
    b.model.as_deref().or_else(told).filter(|id| *id != "auto")
}

fn lacks_model(s: &AppState, b: &BookSummary) -> Option<voicemodels::NotHere> {
    Some(voicemodels::not_here(s, own_model(s, b)?)?.keeps_model())
}

/// The draft while its bar has a place to choose.
fn placeable(s: &AppState) -> Option<&Draft> {
    let is_shown = s.screen == Screen::Speak && s.book.shown;
    let is_of_mode = linked(s).is_none_or(|b| other_mode(s, b).is_none());
    s.book.draft.as_ref().filter(|_| is_shown && is_of_mode && !turn::waits(s))
}

/// The draft while the bar has the button that starts it, or that goes on with its book.
fn startable(s: &AppState) -> Option<&Draft> {
    placeable(s).filter(|_| !is_read_here(s))
}

/// The same for a draft that is not a project yet.
fn unlinked(s: &AppState) -> Option<&Draft> {
    startable(s).filter(|d| d.book_id.is_none())
}

fn priced(s: &AppState) -> Result<Order, cloud::Lack> {
    let (_, draft) = cloud_job(s)?;
    Order::book(&draft).ok_or_else(|| t("cloud.no_offer").into())
}

fn order(s: &AppState) -> Option<Order> {
    priced(s).ok()
}

pub(super) fn cloud_parts(s: &AppState) -> Option<Vec<u64>> {
    Some(order(s)?.parts().to_vec())
}

fn lacks(s: &AppState) -> Option<cloud::Lack> {
    placeable(s).and_then(|_| priced(s).err())
}

/// Why the cloud cannot make the draft at any price.
fn refuses(s: &AppState, order: &Order) -> Option<String> {
    startable(s)?;
    let own = settings(s);
    if (s.book.voices > 1 || own.is_some_and(pack::has_character_voices)) && !cloud::CHARACTER_VOICES {
        return Some(t("cloud.no_characters"));
    }
    let format = own.and_then(|own| own["output_format"].as_str()).map(str::to_owned);
    let format = format.unwrap_or_else(|| super::formats::output_format(s));
    let too_long = |format: &str| unread(s).into_iter().find(|(_, c)| is_too_long(s, c, format));
    if let Some((_, chapter)) = too_long(&format) {
        let title = super::speak::one_line(&chapter.title);
        let fits_mp3 = too_long("mp3").is_none();
        return Some(if own.is_some() {
            tf("cloud.chapter_too_long_begun", &[("title", &title)])
        } else if fits_mp3 {
            tf("cloud.chapter_too_long", &[("title", &title)])
        } else {
            tf("cloud.chapter_too_long_split", &[("title", &title)])
        });
    }
    let is_too_large = order.parts().len() > cloud::MOST_CHAPTERS
        || own.is_none() && s.book.m4b && rest_s(s) > cloud::longest_m4b_s()
        || order.is_over_the_most(s);
    is_too_large.then(|| t("cloud.too_large"))
}

/// Whether the chapter's sound in this format would be larger than the cloud can hand over.
fn is_too_long(s: &AppState, c: &DraftChapter, format: &str) -> bool {
    let Some(chars) = c.text_key().chars else { return false };
    if c.est_s > 0.0 {
        return c.est_s / read_speed(s) > cloud::longest_chapter_s(format);
    }
    (chars + c.title.chars().count()) as u64 > cloud::longest_text(format)
}

fn says(s: &AppState) -> Option<String> {
    let again = sent_before(s).map(|(_, said)| said);
    let said: Vec<String> = again.into_iter().chain(speeds_line(s)).collect();
    (!said.is_empty()).then(|| said.join(" "))
}

/// How many chapters of the draft's book are neither read nor selected, and how many of them the draft does not have.
fn left_out(s: &AppState) -> (usize, usize) {
    let left = deselected(s).unwrap_or_default();
    (left.len(), left.iter().filter(|(_, drafted)| !drafted).count())
}

/// When the M4B of the draft's book is made, once the cloud has read what is selected.
fn m4b_line(s: &AppState) -> Option<String> {
    s.book.m4b.then(|| queue::view::m4b_line(s, 0))
}

/// The selected chapters that the M4B of the draft's book waits for, and when it is made.
fn m4b_waits(s: &AppState) -> Option<String> {
    let numbers: Vec<u32> = unread(s).into_iter().map(|(at, _)| at as u32 + 1).collect();
    let is_here = s.book.chooser.place() == Where::Here;
    let here = || queue::view::no_aac(s).unwrap_or_else(|| t("book.m4b_when_all"));
    let when = if is_here { s.book.m4b.then(here) } else { m4b_line(s) }?;
    let list = queue::view::ranges(&numbers);
    Some(format!("{} {when}", tn("book.not_read", numbers.len() as u64, &[("list", &list)])))
}

/// Why nothing is left to read: the selected chapters are read.
fn nothing_to_read(s: &AppState) -> String {
    let (n, gone) = left_out(s);
    if n == 0 {
        return t("book.all_selected_read");
    }
    let unread = Some((n - gone) as u64).filter(|n| *n > 0);
    let unread = unread.map(|n| tn("book.left_out", n, &[("n", &grouped(n))]));
    let gone = Some(gone as u64).filter(|n| *n > 0);
    let gone = gone.map(|n| tn("book.left_out_gone", n, &[("n", &grouped(n))]));
    unread.into_iter().chain(gone).collect::<Vec<_>>().join(" ")
}

fn speeds_line(s: &AppState) -> Option<String> {
    if linked(s).is_some() {
        return m4b_line(s);
    }
    if s.book.m4b || s.book.voices > 1 {
        return Some(t("cloud.one_machine"));
    }
    cloud_job(s).ok().and_then(|(_, draft)| cloud::few_chapters(s, &draft))
}

/// What Start would send for this draft, and the model that would read it; else why nothing. What this computer reads
/// now does not stand in the way.
fn request(s: &AppState) -> Result<(Value, String), cloud::Lack> {
    cloud::check_mode(s)?;
    let d = placeable(s).ok_or_else(|| t("cloud.no_offer"))?;
    if in_cloud(s).is_some() {
        return Err(t("cloud.book_reads").into());
    }
    if is_read_here(s) || turn::starting(s) {
        return Err(t("cloud.book_pause").into());
    }
    if d.book_id.is_some() && settings(s).is_none() && matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        return Err(not_opened(s).into());
    }
    if !d.chapters.iter().any(|c| c.include) {
        return Err(t("book.select_one").into());
    }
    if unread(s).is_empty() {
        return Err(nothing_to_read(s).into());
    }
    if size(s) < pack::MIN_PART {
        return Err(tf("cloud.book_short", &[("n", &grouped(pack::MIN_PART as u64))]).into());
    }
    if waits_for_voice(s) {
        return Err(t("book.wait_voice").into());
    }
    let roles = used_roles(s);
    // A sample has no voice to send before a book starts here.
    if roles.iter().any(|role| sample(s, *role).is_some()) {
        return Err(t("cloud.book_sample").into());
    }
    let voice = role_voice(s, Role::Narrator).ok_or_else(|| t("book.need_narrator"))?;
    if roles.iter().any(|role| role_grayed(s, *role).is_some()) {
        return Err(t("license.choose_voice").into());
    }
    cloud::check_origin(s, &voice.id)?;
    let own = settings(s);
    let model = match own {
        Some(own) => {
            let own = |key: &str| own[key].as_str().unwrap_or_default();
            super::speak::read_by(s, own("language"), own("model"), false)
        }
        None => voicemodels::cloud_pick(s, &book_language(s)).ok_or_else(|| t("cloud.no_model"))?.id.to_owned(),
    };
    cloud::check_model(s, &model)?;
    match &s.shell.engine {
        EngineStatus::Ready { .. } => {}
        EngineStatus::Idle | EngineStatus::Starting { .. } => return Err(t("book.wait_engine").into()),
        _ => return Err(shell::engine_down(s, t("book.engine_down")).into()),
    }
    if d.book_id.is_some() {
        let own = own.ok_or_else(|| t("cloud.no_offer"))?;
        return Ok((rest_params(s, d, own), model));
    }
    let (_, params) = start_request(s, &model).ok_or_else(|| t("cloud.no_offer"))?;
    Ok((params, model))
}

/// `book.start` of the chapters that the draft's book lacks, with the settings it goes on with here. The one file is
/// made here, of all chapters.
fn rest_params(s: &AppState, d: &Draft, own: &Value) -> Value {
    let mut params = own.clone();
    if let Some(params) = params.as_object_mut() {
        params.retain(|_, set| !set.is_null());
    }
    settings_now(s, &mut params);
    params["m4b"] = json!(false);
    params["title"] = json!(book_title(d));
    params["format"] = json!(d.file.format);
    params["chapters"] =
        unread(s).into_iter().map(|(_, c)| json!({ "title": c.title.trim(), "text": c.text })).collect();
    params
}

/// Characters that are read.
fn size(s: &AppState) -> usize {
    let title = |c: &DraftChapter| if s.book.read_titles { c.title.chars().count() } else { 0 };
    let size = |c: &DraftChapter| c.text_key().chars.map(|chars| chars + title(c));
    unread(s).into_iter().filter_map(|(_, c)| size(c)).sum()
}

/// What Start sends to the cloud, made anew for each order: the units are counted in what is sent.
fn cloud_job(s: &AppState) -> Result<(queue::New, pack::Draft), cloud::Lack> {
    let (params, model) = request(s)?;
    let voice = role_voice(s, Role::Narrator).ok_or_else(|| t("book.need_narrator"))?;
    let d = s.book.draft.as_ref().ok_or_else(|| t("cloud.no_offer"))?;
    let new = queue::New {
        kind: queue::Kind::Book,
        text: book_title(d),
        voice_id: voice.id.clone(),
        voice: voice.name.clone(),
        lang: book_language(s),
        preset: preset(s, Job::Book),
        params: Value::Null,
        accent: None,
        away: None,
    };
    Ok((new, pack::book(params, &model)))
}

fn follow_place(s: &mut AppState) -> bool {
    let order = s.book.chooser.needs_order(s).then(|| order(s)).flatten();
    chooser::follow(s, chooser, order.as_ref(), true)
}

/// Pause and Cancel, or Remove from the queue, stand in the bar in place of Start.
fn is_read_here(s: &AppState) -> bool {
    turn::waits(s) || linked(s).is_some_and(|b| b.status == "running")
}

pub fn where_overlay(s: &AppState, p: Palette) -> Option<El> {
    if !s.book.chooser.choosing || placeable(s).is_none() {
        return None;
    }
    let is_open = in_cloud(s).is_none() && !unread(s).is_empty();
    let here = startable(s).filter(|_| is_open);
    let here = here.and_then(|_| super::speed::time_for(&[(make_rate(s, Job::Book), rest_s(s))]));
    s.book.chooser.menu(s, p, order(s).as_ref(), here)
}

fn speed(s: &AppState) -> f32 {
    s.speak.speed.max(0.5)
}

/// Seconds of speech in what is not read yet: a book keeps the speed it was begun with.
fn rest_s(s: &AppState) -> f32 {
    unread_s(s) / read_speed(s)
}

fn read_speed(s: &AppState) -> f32 {
    let own = settings(s).and_then(|own| own["speed"].as_f64());
    own.map_or_else(|| speed(s), |own| (own as f32).max(0.5))
}

fn read_book(s: &mut AppState) {
    if s.book.link_req.is_some() {
        return;
    }
    if s.book.chooser.place() != Where::Here && s.book.renaming.is_some() {
        commit_rename(s);
    }
    let Some(pressed) = chooser::pressed(s, chooser, is_read_here(s)) else { return };
    if s.book.chooser.place() != Where::Here && s.relocate.busy() {
        return shell::toast(s, Tone::Warning, t("data.moving"));
    }
    let order = order(s);
    match pressed.go(s, order.as_ref()) {
        Press::Here => read_here(s),
        Press::Cloud(go) => {
            if let Some((key, said)) = sent_before(s)
                && s.book.again_for != Some(key)
            {
                return chooser::again(s, chooser, order.as_ref(), said);
            }
            if let Ok((new, draft)) = cloud_job(s) {
                let begun = begun(s);
                let book = begun.as_ref().map(|(begun, _)| (begun.id.clone(), begun.reference.clone()));
                if let Some((id, reference)) = book
                    && !api::take_book(s, AwayBook { id, reference })
                {
                    return shell::toast(s, Tone::Warning, t("cloud.book_pause"));
                }
                let sent = chooser::send(s, go, new, draft);
                s.book.again_for = None;
                if let (Some(id), Some((begun, folder))) = (sent, begun) {
                    keep_settings(s, &begun.id);
                    s.queue.begins(id, begun, folder);
                }
            }
        }
        Press::Asked | Press::Refused | Press::Covered => {}
    }
}

/// What the item keeps of the draft's book, and the folder that the book has already.
fn begun(s: &AppState) -> Option<(queue::Begun, Option<PathBuf>)> {
    let b = linked(s)?;
    let sent = unread(s).into_iter().map(|(at, c)| queue::Sent { number: at as u32 + 1, key: c.key() }).collect();
    let folder = b.folder.clone().filter(|_| has_files(s));
    Some((
        queue::Begun {
            id: b.id.clone(),
            reference: b.reference.clone(),
            sent,
            asks_m4b: s.book.m4b,
            ..Default::default()
        },
        folder,
    ))
}

/// The book goes on with what the screen shows, as when it is read on here.
fn keep_settings(s: &mut AppState, id: &str) {
    let mut params = json!({ "id": id });
    settings_now(s, &mut params);
    skip_now(s, &mut params);
    set_book(s, params);
}

/// Reads the selected chapters: a new book the first time, then more chapters into the same one.
fn read_here(s: &mut AppState) {
    if linked(s).is_none() {
        start(s);
        return;
    }
    if let Some(why) = read_blocker(s) {
        shell::toast(s, Tone::Warning, why);
        return;
    }
    if refuses_here(s) {
        return;
    }
    if !lacks_only_m4b(s) && asks_origin(s) {
        return;
    }
    let Some(id) = s.book.draft.as_ref().and_then(|d| d.book_id.clone()) else { return };
    let audio_s = unread_s(s);
    let chapters: Vec<Value> = new_chapters(s)
        .into_iter()
        .map(|(i, c)| json!({ "title": c.title, "text": c.text, "number": i + 1 }))
        .collect();
    if chapters.is_empty() {
        resume(s);
        return;
    }
    let voice = role_voice(s, Role::Narrator).map(|v| v.id.clone());
    let mut params = json!({ "id": id, "voice_id": voice });
    settings_now(s, &mut params);
    if let Some(numbers) = numbers_in_book(s, &params["id"]) {
        (params["numbers"], params["total"]) = (json!(numbers), json!(list_len(s)));
    }
    skip_now(s, &mut params);
    turn::add(s, Step::Add, params, Some(json!(chapters)), audio_s);
}

fn stop(s: &mut AppState, how: &'static str) {
    if let Some(id) = on_show(s).map(|p| p.id.clone()) {
        stop_book(s, &id, how);
    }
}

pub(super) fn stop_book(s: &mut AppState, id: &str, how: &'static str) {
    let method = if how == "pause" { "book.pause" } else { "book.cancel" };
    let (m, p) = protocol::book_id_request(method, id);
    let Some(req) = shell::request(s, m, p) else { return };
    let b = &mut s.book;
    if b.project.as_ref().is_some_and(|p| p.id == id && p.status == "running") {
        b.stopping = Some(how);
    } else if how == "cancel" {
        // A paused book: the engine just drops the unfinished chapter.
        b.changes.insert(req);
        let left = left_in(s, id);
        let b = &mut s.book;
        for p in b.project.iter_mut().chain(&mut b.aside).chain(&mut b.recent).filter(|p| p.id == id) {
            p.status = "cancelled".into();
            reset_partial(p, &left);
        }
        turn::canceled(s, id);
    }
}

fn left_in(s: &AppState, id: &str) -> Vec<u32> {
    not_now(s).filter(|_| linked(s).is_some_and(|b| b.id == id)).unwrap_or_default()
}

/// `left`: chapters left out for now, which keep the part that is read.
fn reset_partial(p: &mut BookSummary, left: &[u32]) {
    for c in &mut p.chapter_list {
        if c.status != "done" && !left.contains(&c.index) {
            c.status = "waiting".into();
            c.segment = 0;
            c.audio_s = 0.0;
        }
    }
}

/// One line of Your books: a book read or being set up, opened in the same workspace.
struct Entry {
    key: String,
    title: String,
    waits: bool,
    path: Option<PathBuf>,
    book: Option<String>,
    word: String,
    tone: Tone,
    pulse: bool,
    detail: String,
    current: bool,
    personal: Option<String>,
    commercial: bool,
}

/// Every book the engine has, and every draft kept for a file no book was read from yet.
fn book_entries(s: &AppState) -> Vec<Entry> {
    let cur = s.book.draft.as_ref();
    let cur_path = cur.map(|d| d.file.path.clone());
    let in_line = |id: Option<&str>, path: Option<&Path>| {
        let status = s.queue.of_book(id, path).map(|i| i.status);
        let again = || id.is_some_and(|id| s.queue.again(id).any(|i| i.status == Status::Waiting));
        status == Some(Status::Waiting) || status != Some(Status::Running) && again()
    };
    let mut out = Vec::new();
    let mut books: Vec<&BookSummary> = s.book.recent.iter().map(|b| loaded(s, &b.id).unwrap_or(b)).collect();
    books.sort_by_key(|b| !of_active_voice(s, b));
    for b in books.into_iter().take(12) {
        let path = b.source.as_ref().map(PathBuf::from);
        let current =
            cur.is_some_and(|d| d.book_id.as_deref() == Some(b.id.as_str())) || (path.is_some() && path == cur_path);
        let (word, tone, pulse, detail) = if current {
            let (w, t, p) = draft_status(s);
            let d = cur.expect("current");
            (w, t, p, picked_line(d))
        } else if in_line(Some(&b.id), path.as_deref()) {
            (t("book.in_queue"), Tone::Accent, false, read_so_far(b))
        } else {
            let (w, tone) = status_word(b);
            (w, tone, b.status == "running", read_so_far(b))
        };
        let path = if current { cur_path.clone() } else { path };
        out.push(Entry {
            key: b.id.clone(),
            title: b.title.clone(),
            waits: in_line(Some(&b.id), path.as_deref()),
            path,
            book: Some(b.id.clone()),
            word,
            tone,
            pulse,
            detail,
            current,
            personal: license::personal_only(s, Item::Book(b)),
            commercial: license::made_commercially(s, b),
        });
    }
    let mut drafts: Vec<(PathBuf, String)> = s.book.drafts.clone();
    if let Some(d) = cur
        && !drafts.iter().any(|(p, _)| *p == d.file.path)
    {
        drafts.push((d.file.path.clone(), book_title(d)));
    }
    for (path, title) in drafts {
        if out.iter().any(|e| e.path.as_ref() == Some(&path)) {
            continue;
        }
        let current = cur_path.as_ref() == Some(&path);
        let waits = in_line(None, Some(&path));
        let (word, tone, pulse) = if current {
            draft_status(s)
        } else if waits {
            (t("book.in_queue"), Tone::Accent, false)
        } else {
            (t("book.status_draft"), Tone::Neutral, false)
        };
        let detail = match cur.filter(|_| current) {
            Some(d) => picked_line(d),
            None => t("book.entry_not_read"),
        };
        let key = format!("draft-{:016x}", path_key(&path));
        out.push(Entry {
            key,
            title,
            waits,
            path: Some(path),
            book: None,
            word,
            tone,
            pulse,
            detail,
            current,
            personal: None,
            commercial: false,
        });
    }
    out
}

fn read_so_far(b: &BookSummary) -> String {
    if b.chapters_done == 0 && b.totals.audio_s < 1.0 {
        return t("book.entry_not_read");
    }
    let len = fmt_len(b.totals.audio_s);
    tn("book.entry_read", b.chapters.into(), &[("done", &b.chapters_done), ("len", &len)])
}

fn picked_line(d: &Draft) -> String {
    let picked = d.chapters.iter().filter(|c| c.include).count();
    tn("book.entry_picked", d.chapters.len() as u64, &[("picked", &picked)])
}

fn slot_dir() -> Option<FullPath> {
    #[cfg(test)]
    if let Some(dir) = SLOTS.with(|dir| dir.borrow().clone()) {
        return Some(dir);
    }
    super::onboarding::data_dir_in_use().map(|dir| dir.join("book-drafts"))
}

/// Where the draft of a file is kept while another book is open.
fn slot_path(path: &Path) -> Option<FullPath> {
    slot_dir()?.child(format!("{:016x}.json", path_key(path))).ok()
}

/// Until it is dropped, the drafts of the books that are not open are kept in a folder of the test.
#[cfg(test)]
struct Slots {
    _folder: super::queue::store::Folder,
}

#[cfg(test)]
impl Slots {
    fn new(name: &str) -> Slots {
        let folder = super::queue::store::Folder::new(name);
        SLOTS.with(|dir| *dir.borrow_mut() = Some(folder.dir()));
        Slots { _folder: folder }
    }
}

#[cfg(test)]
impl Drop for Slots {
    fn drop(&mut self) {
        SLOTS.with(|dir| *dir.borrow_mut() = None);
    }
}

fn save_drafts_index(drafts: &[(PathBuf, String)]) {
    let Some(dir) = slot_dir() else { return };
    let _ = dir.create_dir_all();
    if let Ok(b) = serde_json::to_vec(drafts) {
        let _ = dir.join("index.json").write(b);
    }
}

fn load_drafts_index() -> Vec<(PathBuf, String)> {
    slot_dir()
        .and_then(|dir| dir.join("index.json").read().ok())
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or_default()
}

fn keeps_slots(s: &AppState) -> bool {
    #[cfg(test)]
    if SLOTS.with(|dir| dir.borrow().is_some()) {
        return true;
    }
    !s.shell.scripted()
}

#[cfg(test)]
thread_local! {
    static SLOTS: std::cell::RefCell<Option<FullPath>> = const { std::cell::RefCell::new(None) };
    static STASHED: std::cell::RefCell<Option<std::sync::Arc<std::sync::Mutex<Option<String>>>>> = const { std::cell::RefCell::new(None) };
}

/// Keeps the open draft in its file's slot, so the book comes back as it was left.
fn stash_current(s: &mut AppState) {
    super::unsure::leave(s);
    let Some(d) = s.book.draft.clone() else { return };
    #[cfg(test)]
    STASHED.with(|k| {
        if let Some(k) = k.borrow().as_ref() {
            *k.lock().unwrap() = Some(d.file.language.clone());
        }
    });
    if !s.book.drafts.iter().any(|(p, _)| *p == d.file.path) {
        s.book.drafts.push((d.file.path.clone(), book_title(&d)));
    }
    if !keeps_slots(s) {
        return;
    }
    let saved = Saved { draft: d.clone(), cast: saved_now(s), shown: true };
    if let (Ok(b), Some(dir)) = (serde_json::to_vec(&saved), slot_dir()) {
        let _ = dir.create_dir_all();
        if let Some(slot) = slot_path(&d.file.path) {
            let _ = slot.write_whole(b);
        }
    }
    save_drafts_index(&s.book.drafts);
}

fn read_slot(path: &Path) -> Option<Saved> {
    slot_path(path)?.read().ok().and_then(|b| serde_json::from_slice::<Saved>(&b).ok())
}

/// Opens a book of the list in the workspace: its kept draft, else its file read again.
fn open_entry(s: &mut AppState, path: Option<PathBuf>, book: Option<String>) {
    s.book.shown = true;
    let Some(path) = path else {
        shell::toast(s, Tone::Warning, t("book.file_unknown"));
        return;
    };
    if s.book.draft.as_ref().is_some_and(|d| d.file.path == path) {
        return;
    }
    stash_current(s);
    if let Some(saved) = read_slot(&path) {
        let mut draft = saved.draft;
        if draft.book_id.is_none() {
            draft.book_id = book;
        }
        s.book.cast = Cast::default();
        if saved.cast.file.as_deref() == Some(draft.file.path.as_path()) {
            restore_cast(&mut s.book.cast, saved.cast);
        }
        s.book.draft = Some(draft);
        s.book.book_texts.clear();
        s.book.renaming = None;
        link_book(s);
        return;
    }
    if let Some(id) = book.filter(|_| copied_from(&path).is_some()) {
        ask_text(s, &id, path, FromBook::Reopen);
        return;
    }
    let Some(file) = FullPath::full(&path).ok().filter(|file| file.is_file()) else {
        shell::toast(s, Tone::Warning, tf("book.file_moved", &[("file", &path.display())]));
        return;
    };
    import(s, file, Purpose::Book);
}

/// Drafts and books are kept by their file, so a copy has a path of its own, which is no file.
const COPY_MARK: &str = "#commercial-";

fn copy_path(source: &Path, id: &str) -> PathBuf {
    let source = copied_from(source).unwrap_or_else(|| source.to_path_buf());
    let mut path = source.into_os_string();
    path.push(format!("{COPY_MARK}{id}"));
    path.into()
}

fn copied_from(path: &Path) -> Option<PathBuf> {
    Some(PathBuf::from(path.to_str()?.rsplit_once(COPY_MARK)?.0))
}

/// The text of a Personal book as a new one for Commercial mode; the copy made before is opened again.
fn commercial_copy(s: &mut AppState) {
    let (Some(d), Some(b)) = (s.book.draft.as_ref(), linked(s)) else { return };
    let id = b.id.clone();
    let path = copy_path(&d.file.path, &id);
    let source = path.to_str();
    let made = s.book.recent.iter().find(|b| b.source.as_deref() == source && other_mode(s, b).is_none());
    let made = made.map(|b| b.id.clone());
    if made.is_some() || read_slot(&path).is_some() {
        open_entry(s, Some(path), made);
    } else {
        ask_text(s, &id, path, FromBook::Copy);
    }
}

fn ask_text(s: &mut AppState, id: &str, path: PathBuf, how: FromBook) {
    match shell::request(s, "book.get", json!({ "id": id, "text": true })) {
        Some(req) => s.book.text_req = Some((req, path, how)),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("book.no_engine"))),
    }
}

/// The chapters of a book in the order of its M4B; those of an old one in the order of the open document, by the
/// engine's rule: it has every chapter, each at a place of its own and the one the book knows, if any.
fn in_order<'a>(book: &'a Value, draft: Option<&Draft>) -> Vec<&'a Value> {
    let mut rows: Vec<&Value> = book["chapter_list"].as_array().into_iter().flatten().collect();
    let places = draft.map_or_else(Vec::new, |d| places_in(d, &book_texts(&book["chapter_list"])));
    let fits = |(row, place): (&&Value, &Option<u64>)| {
        place.is_some() && row["number"].as_u64().is_none_or(|n| Some(n) == *place)
    };
    let is_old = rows.iter().any(|row| row["number"].is_null());
    let differ = places.iter().collect::<HashSet<_>>().len() == rows.len();
    if is_old && differ && rows.iter().zip(&places).all(fits) {
        let mut placed: Vec<_> = places.into_iter().zip(rows).collect();
        placed.sort_by_key(|(place, _)| *place);
        return placed.into_iter().map(|(_, row)| row).collect();
    }
    rows.sort_by_key(|row| row["plays"].as_u64());
    rows
}

fn open_from_book(s: &mut AppState, book: &Value, path: PathBuf, how: FromBook) {
    let Ok(b) = serde_json::from_value::<BookSummary>(book.clone()) else { return };
    let of_book = s.book.draft.as_ref().filter(|d| d.book_id.as_deref() == Some(b.id.as_str()));
    let rows = in_order(book, of_book);
    let chapters: Vec<DraftChapter> = rows
        .iter()
        .map(|row| {
            let text = row["text"].as_str().unwrap_or_default();
            let words = row["words"].as_u64().map_or_else(|| text.split_whitespace().count() as u32, |n| n as u32);
            DraftChapter {
                title: row["title"].as_str().unwrap_or_default().to_owned(),
                text: text.to_owned(),
                words,
                est_s: words as f32 / WORDS_A_MINUTE * 60.0,
                include: true,
                key: OnceLock::new(),
                breaks: OnceLock::new(),
            }
        })
        .collect();
    let file = of_book.map(|d| d.file.clone()).unwrap_or_else(|| TextImport {
        name: copied_from(&path).and_then(|p| Some(p.file_name()?.to_string_lossy().into_owned())).unwrap_or_default(),
        format: b.format.clone().unwrap_or_default(),
        ..Default::default()
    });
    let file = TextImport {
        path,
        title: b.title.clone(),
        language: b.language.clone().unwrap_or(file.language),
        words: chapters.iter().map(|c| c.words).sum(),
        est_s: chapters.iter().map(|c| c.est_s).sum(),
        ..file
    };
    stash_current(s);
    let book_id = (how == FromBook::Reopen).then(|| b.id.clone());
    let native_voice = match how {
        FromBook::Copy => {
            protocol::NativeVoice::from_str(book["settings"]["native_voice"].as_str().unwrap_or_default())
        }
        FromBook::Reopen => Default::default(),
    };
    let unsure = super::unsure::Unsure::of_book(&book["settings"]);
    let scene_separators = book["settings"]["scene_separators"]
        .as_array()
        .map(|a| a.iter().filter_map(|v| v.as_str().map(str::to_owned)).collect())
        .unwrap_or_default();
    let scene_pauses = book["settings"]["scene_pauses"].as_bool().unwrap_or(true);
    s.book.draft = Some(Draft {
        file,
        chapters,
        auto: None,
        before_split: None,
        book_id,
        native_voice,
        unsure,
        scene_separators,
        scene_pauses,
        scene_separators_known: true,
    });
    s.book.book_texts.clear();
    s.book.renaming = None;
    s.book.scene_sep_input = None;
    s.book.shown = true;
    s.book.cast = Cast {
        narrator: b.voice_id.clone(),
        men: book_role_voice(&b, Role::Men).map(str::to_owned),
        women: book_role_voice(&b, Role::Women).map(str::to_owned),
        ..Cast::default()
    };
    match how {
        FromBook::Copy => take_settings(s, &b, &book["settings"]),
        FromBook::Reopen => link_book(s),
    }
}

fn take_settings(s: &mut AppState, b: &BookSummary, was: &Value) {
    let number = |key: &str| was[key].as_f64().map(|n| n as f32);
    let flag = |key: &str| was[key].as_bool();
    let (men, women) = (book_role_voice(b, Role::Men).is_some(), book_role_voice(b, Role::Women).is_some());
    s.book.voices = 1 + u8::from(men) + u8::from(women);
    if men != women {
        s.book.second = if women { Role::Women } else { Role::Men };
    }
    s.book.cast_mode = serde_json::from_value(was["cast"].clone()).unwrap_or(s.book.cast_mode);
    s.book.m4b = flag("m4b").unwrap_or(s.book.m4b);
    s.book.read_titles = flag("read_titles").unwrap_or(s.book.read_titles);
    s.book.expressiveness = number("expressiveness").unwrap_or(s.book.expressiveness);
    s.book.settings_dirty = true;
    if let Some(format) = was["output_format"].as_str() {
        super::formats::pick_output(s, format);
    }
    super::speak::take_settings(s, was);
}

/// Takes a book off the list: its draft, and the engine's record of it (the audio files stay).
fn remove_entry(s: &mut AppState, path: Option<PathBuf>, book: Option<String>) {
    if let Some(id) = book.as_deref() {
        forget_book(s, id);
    }
    if let Some(path) = path {
        s.book.drafts.retain(|(p, _)| *p != path);
        if keeps_slots(s) {
            if let Some(slot) = slot_path(&path) {
                let _ = slot.remove_file();
            }
            save_drafts_index(&s.book.drafts);
        }
        if s.book.draft.as_ref().is_some_and(|d| d.file.path == path) {
            s.book.draft = None;
            s.book.book_texts.clear();
            s.book.cast = Cast::default();
        }
    }
}

fn forget_book(s: &mut AppState, id: &str) {
    let (m, p) = protocol::book_id_request("book.delete", id);
    if let Some(req) = shell::request(s, m, p) {
        s.book.changes.insert(req);
        cloud::book_ended(s, id, &cloud::Ended::Deleted);
        s.book.recent.retain(|b| b.id != id);
        for slot in [&mut s.book.project, &mut s.book.aside] {
            slot.take_if(|p| p.id == id);
        }
        s.queue.forget_book(id);
    }
}

fn close(s: &mut AppState) {
    s.book.renaming = None;
    stash_current(s);
    s.book.draft = None;
    s.book.book_texts.clear();
    s.book.cast = Cast::default();
    s.book.aside = None;
    if !s.book.running() {
        s.book.project = None;
    }
}

fn open_folder(s: &mut AppState) {
    let Some(folder) = on_show(s).and_then(|p| p.folder.clone()) else { return };
    let Some(folder) = shell::checked(s, &folder) else { return };
    let target = if folder.is_dir() { folder.clone() } else { folder.parent().unwrap_or_else(|| folder.clone()) };
    if let Err(e) = super::speak::open_file(&target) {
        shell::toast(s, Tone::Danger, e);
    }
}

fn play_chapter(s: &mut AppState, index: u32) {
    let Some(p) = on_show(s) else { return };
    let Some(c) = p.chapter_list.iter().find(|c| c.index == index) else { return };
    if let Some(path) = c.path.as_ref().filter(|p| p.extension().is_some_and(|e| e.eq_ignore_ascii_case("wav"))) {
        let (path, title) = (path.clone(), c.title.clone());
        toggle_play(s, &path, title, index);
        return;
    }
    let id = p.id.clone();
    if let Some(now) = s.playbar.now.as_ref().filter(|n| chapter_loaded(s, n, index)) {
        let path = now.path.clone();
        let title = now.title.clone();
        toggle_play(s, &path, title, index);
        return;
    }
    let (m, params) = protocol::book_play(&id, index);
    if let Some(r) = shell::request(s, m, params) {
        s.book.play_req = Some((r, index));
    }
}

/// The engine's answer puts a chapter in the player.
pub(super) fn fetching_chapter(s: &AppState) -> bool {
    s.book.play_req.is_some()
}

fn chapter_caption(index: u32) -> Said {
    Said::new(move || tf("book.play_chapter", &[("number", &(index + 1))]))
}

/// The player holds the chapter `index` put in it last.
fn chapter_loaded(s: &AppState, now: &playbar::Now, index: u32) -> bool {
    s.book.played.as_ref().is_some_and(|(_, i, path)| *i == index && now.path == *path)
}

fn toggle_play(s: &mut AppState, path: &Path, title: impl Into<Said>, index: u32) {
    if let Err(e) = playbar::toggle(s, path, title, chapter_caption(index), playbar::Source::Speak) {
        shell::toast(s, Tone::Danger, e);
        return;
    }
    s.book.played = on_show(s).map(|p| (p.id.clone(), index, path.to_path_buf()));
}

/// The player finished a track: a book chapter goes on to the next one when it is made.
pub fn on_track_ended(s: &mut AppState) {
    if let Some(next) = next_chapter_to_play(s) {
        play_chapter(s, next);
    }
}

fn next_chapter_to_play(s: &AppState) -> Option<u32> {
    let (id, index, _) = s.book.played.as_ref()?;
    if s.playbar.looped || !s.playbar.now.as_ref().is_some_and(|n| chapter_loaded(s, n, *index)) {
        return None;
    }
    let p = on_show(s).filter(|p| &p.id == id)?;
    p.chapter_list.iter().any(|c| c.index == index + 1 && c.status == "done").then_some(index + 1)
}

fn chapter_playing(s: &AppState, index: u32) -> bool {
    s.playbar.now.as_ref().is_some_and(|n| chapter_loaded(s, n, index) && n.status == playbar::Status::Playing)
}

fn friendly(e: &protocol::EngineError) -> String {
    super::errors::say(e)
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Ready(_) => {
            s.book.listed = false;
            s.book.first_list = true;
        }
        EngineMsg::Exited { .. } => {
            let b = &mut s.book;
            b.listed = false;
            b.stopping = None;
            (b.start_req, b.resume_req, b.add_req, b.reread_req) = (None, None, None, None);
            (b.check_req, b.settings_req) = (None, None);
            (b.importing, b.text_req) = (None, None);
            b.relink |= b.link_req.is_some() || b.link_failed.take().is_some();
            b.changes.clear();
            (b.list_req, b.get_req, b.link_req, b.play_req) = (None, None, None, None);
            let c = &mut b.cast;
            (c.status_req, c.kept_req) = (None, None);
            c.imports.clear();
            search::engine_gone(s);
            samples::engine_gone(s);
            if let Some(p) = s.book.project.as_mut().filter(|p| p.status == "running") {
                p.status = "paused".into();
                p.interrupted = true;
                p.job = None;
            }
            turn::engine_gone(s);
        }
        EngineMsg::Response { id, result } => on_response(s, *id, result),
        EngineMsg::Event(ev) if ev.event.starts_with("book.cast_") => search::on_event(s, ev),
        EngineMsg::Event(ev) if ev.event.starts_with("book.") => on_event(s, &ev.event, &ev.data),
        EngineMsg::Event(ev) if ev.event == "job.error" => on_job_error(s, ev),
        _ => {}
    }
}

fn on_response(s: &mut AppState, id: u64, result: &Result<Value, protocol::EngineError>) {
    let b = &mut s.book;
    b.changes.remove(&id);
    if let Some((req, purpose)) = b.importing.filter(|(r, _)| *r == id) {
        let _ = req;
        b.importing = None;
        match result.clone().and_then(protocol::parse_result::<TextImport>) {
            Ok(file) => opened(s, file, purpose),
            Err(e) => shell::toast(s, Tone::Danger, friendly(&e)),
        }
    } else if b.start_req == Some(id) {
        b.start_req = None;
        turn::started(s, result);
    } else if b.cast.status_req == Some(id) {
        b.cast.status_req = None;
        let answer = result.clone().ok().and_then(|v| v.get("searched").and_then(Value::as_array).cloned());
        match (answer, s.book.draft.as_ref()) {
            (Some(list), Some(d)) if list.len() == d.chapters.len() => {
                s.book.cast.searched = d
                    .chapters
                    .iter()
                    .zip(list)
                    .filter(|(_, yes)| yes.as_bool() == Some(true))
                    .map(|(c, _)| chapter_fingerprint(c))
                    .collect();
                let speech = result.as_ref().ok().and_then(|v| v.get("speech")).and_then(Value::as_array);
                s.book.cast.speechless = speech
                    .filter(|l| l.len() == d.chapters.len())
                    .map(|l| {
                        d.chapters
                            .iter()
                            .zip(l)
                            .filter(|(_, yes)| yes.as_bool() == Some(false))
                            .map(|(c, _)| chapter_fingerprint(c))
                            .collect()
                    })
                    .unwrap_or_default();
            }
            _ => s.book.cast.status_for = 0,
        }
    } else if b.cast.kept_req == Some(id) {
        b.cast.kept_req = None;
        match result.clone().and_then(protocol::parse_result::<BookCast>) {
            Ok(c) if c.job.is_some() => {
                let path = b.draft.as_ref().map(|d| d.file.path.clone());
                search::follow(s, c.key, c.job, path);
            }
            Ok(c) => {
                b.cast.found = Some(c);
                searched(&mut b.cast);
                reuse_book_voices(s);
            }
            Err(e) => b.cast.error = Some(friendly(&e)),
        }
    } else if b.search.req == Some(id) {
        search::answered(s, result);
    } else if b.sampling.as_ref().is_some_and(|run| run.req == id) {
        samples::answered(s, result);
    } else if b.adopting.iter().any(|a| a.req == id) {
        samples::adopted(s, id, result);
    } else if let Some(at) = b.cast.imports.iter().position(|(r, _)| *r == id) {
        let (_, role) = b.cast.imports.remove(at);
        match result.as_ref().map(|v| v.get("voice").and_then(VoiceInfo::from_json)) {
            Ok(Some(info)) => {
                let voice = info.id.clone();
                s.shell.voices.retain(|v| v.id != voice);
                s.shell.voices.push(info);
                shell::refresh_voices(s);
                set_role_voice(s, role, &voice);
                if s.book.cast.imports.is_empty() {
                    start(s);
                }
            }
            Ok(None) => {
                s.book.cast.imports.clear();
                shell::toast(s, Tone::Danger, t("book.no_new_voice"));
            }
            Err(e) => {
                s.book.cast.imports.clear();
                shell::toast(s, Tone::Danger, friendly(e));
            }
        }
    } else if b.resume_req == Some(id) {
        b.resume_req = None;
        turn::resumed(s, result);
    } else if let Some((_, path, how)) = b.text_req.take_if(|(r, ..)| *r == id) {
        match result {
            Ok(book) => open_from_book(s, book, path, how),
            Err(e) => shell::toast(s, Tone::Danger, friendly(e)),
        }
    } else if b.link_req == Some(id) {
        b.link_req = None;
        let failed = b.link_failed.take();
        match result.clone().and_then(protocol::parse_result::<BookSummary>) {
            Ok(p) => {
                b.book_texts = result.as_ref().map(|v| book_texts(&v["chapter_list"])).unwrap_or_default();
                b.settings = result.as_ref().ok().map(|v| (p.id.clone(), v["settings"].clone()));
                if let (Some(d), Ok(v)) = (b.draft.as_mut(), result) {
                    d.unsure.take(&v["settings"]);
                    d.take_scene_settings(&v["settings"]);
                }
                turn::load(b, p);
            }
            Err(e) => {
                if e.code == "not_found"
                    && let Some(d) = b.draft.as_mut()
                {
                    d.book_id = None;
                }
                b.book_texts.clear();
                if e.code != "not_found" {
                    let times = failed.map_or(0, |failed| failed.times).saturating_add(1);
                    let wait = if times < QUIET_FAILURES { 2.0 } else { LINK_LATER };
                    s.book.link_failed =
                        Some(LinkFailed { times, why: friendly(&e), again_at: shell::clock_now(s) + wait });
                }
            }
        }
    } else if b.add_req == Some(id) || b.reread_req == Some(id) {
        (b.add_req, b.reread_req) = (None, None);
        turn::changed(s, result);
    } else if let Some((_, e)) = b.check_req.take_if(|(r, _)| *r == id) {
        turn::checked(s, result, &e);
    } else if let Some((_, of)) = b.settings_req.take_if(|(req, _)| *req == id && result.is_ok()) {
        b.settings = result.as_ref().ok().map(|v| (of, v["settings"].clone()));
    } else if b.get_req == Some(id) {
        b.get_req = None;
        match result.clone().and_then(protocol::parse_result::<BookSummary>) {
            Ok(p) => turn::load(b, p),
            Err(e) => shell::toast(s, Tone::Danger, friendly(&e)),
        }
    } else if b.list_req == Some(id) {
        b.list_req = None;
        let list: Vec<BookSummary> = result
            .as_ref()
            .ok()
            .and_then(|v| v.get("books"))
            .and_then(|v| serde_json::from_value(v.clone()).ok())
            .unwrap_or_default();
        b.recent = list;
        turn::listed(s);
        let b = &mut s.book;
        if std::mem::replace(&mut b.first_list, false) {
            let want = match &b.project {
                Some(p) => Some(p.id.clone()),
                None if b.draft.is_none() => unfinished_of_voice(s),
                None => None,
            };
            if let Some(id) = want {
                ask_book(s, &id);
            }
        }
    } else if let Some((_, index)) = b.play_req.filter(|(r, _)| *r == id) {
        b.play_req = None;
        match result {
            Ok(v) => {
                let path = v.get("path_play").and_then(Value::as_str).map(PathBuf::from);
                let title = on_show(s)
                    .and_then(|p| p.chapter_list.iter().find(|c| c.index == index))
                    .map(|c| c.title.clone())
                    .unwrap_or_default();
                if let Some(path) = path {
                    toggle_play(s, &path, title, index);
                }
            }
            Err(e) => shell::toast(s, Tone::Danger, friendly(e)),
        }
    }
}

/// The cloud has the engine go on with a book.
pub(super) fn goes_on(s: &mut AppState, started: &Value) {
    let Ok(st) = protocol::parse_result::<BookStarted>(started.clone()) else { return };
    turn::heard(s, &st.id);
    if let Some(b) = s.book.project.as_mut().filter(|b| b.id == st.id) {
        b.job = st.job;
    }
    super::speak::job_notes(s, st.accent_note.as_deref(), st.reference_note.as_deref());
    request_list(s);
}

/// The engine has put a chapter from the cloud into this book.
pub(super) fn took(s: &mut AppState, book: &Value) {
    if let Ok(new) = protocol::parse_result::<BookSummary>(book.clone())
        && let Some(old) = s.book.project.iter_mut().chain(&mut s.book.aside).find(|old| old.id == new.id)
    {
        let has_more = new.chapter_list.len() > old.chapter_list.len();
        s.book.settings = Some((new.id.clone(), book["settings"].clone()));
        *old = new;
        if has_more {
            link_book(s);
        }
    }
    request_list(s);
}

fn of_active_voice(s: &AppState, b: &BookSummary) -> bool {
    b.voice_id.is_some() && b.voice_id == s.shell.active_voice
}

fn unfinished_of_voice(s: &AppState) -> Option<String> {
    let mut open = s.book.recent.iter().filter(|r| unfinished(r));
    open.clone().find(|r| of_active_voice(s, r)).or_else(|| open.next()).map(|r| r.id.clone())
}

fn unfinished(b: &BookSummary) -> bool {
    matches!(b.status.as_str(), "paused" | "error" | "running")
}

fn on_job_error(s: &mut AppState, ev: &protocol::Event) {
    if search::on_job_error(s, ev) {
        return;
    }
    let (b, mut data) = (&s.book, ev.data.clone());
    if let Some(book) = b.project.iter().chain(&b.recent).find(|b| b.job.is_some() && b.job == ev.job) {
        data["id"] = json!(book.id);
        on_event(s, "book.error", &data);
    }
}

fn on_event(s: &mut AppState, name: &str, data: &Value) {
    let id = data.get("id").and_then(Value::as_str).unwrap_or("");
    if name == "book.progress" {
        turn::heard(s, id);
    }
    let shown = s.book.project.as_ref().is_some_and(|p| p.id == id);
    if matches!(name, "book.done" | "book.paused" | "book.error") {
        let lacks_m4b = data["m4b_requested"] == true && data["m4b"].is_null();
        let count = |key: &str| data[key].as_u64().and_then(|n| usize::try_from(n).ok());
        let unread = count("chapters").zip(count("chapters_done")).map(|(all, done)| all.saturating_sub(done));
        let ended =
            if name == "book.done" { cloud::Ended::Done { lacks_m4b } } else { cloud::Ended::Stopped { unread } };
        cloud::book_ended(s, id, &ended);
    }
    if let Some(left) = data["chapters_left"].as_u64().filter(|_| name == "book.chapter") {
        cloud::chapter_read(s, id, usize::try_from(left).unwrap_or(usize::MAX));
    }
    match name {
        "book.progress" if shown => {
            let Ok(pr) = serde_json::from_value::<BookProgress>(data.clone()) else { return };
            let p = s.book.project.as_mut().expect("shown");
            (p.totals, p.reading) = (pr.totals, pr.reading);
            (p.current, p.place, p.chapters) = (pr.chapter, pr.place, pr.chapters);
            p.status = "running".into();
            if let Some(c) = p.chapter_list.iter_mut().find(|c| c.index == pr.chapter)
                && c.status != "done"
            {
                c.status = "partial".into();
                c.segment = pr.segment;
                c.segments = pr.segments;
                c.audio_s = pr.chapter_audio_s;
            }
            s.book.m4b_stage(pr.stage.as_deref() == Some("m4b"));
            s.book.m4b_progress = (pr.stage_pct.unwrap_or(0.0), pr.stage_eta_s);
            s.book.memory_wait = if pr.stage.as_deref() == Some("memory") { pr.retry_in_s } else { None };
            s.book.cast_stage = (pr.stage.as_deref() == Some("cast")).then(|| pr.stage_pct.unwrap_or(0.0));
        }
        "book.chapter" if shown => {
            let Ok(ch) = serde_json::from_value::<BookChapterDone>(data.clone()) else { return };
            let totals = serde_json::from_value(data.clone()).unwrap_or_default();
            if let Some(r) = ch.rtf {
                let preset = s.book.run_preset.clone().unwrap_or_else(|| preset(s, Job::Book));
                note_speed(s, preset, r);
            }
            let p = s.book.project.as_mut().expect("shown");
            (p.totals, p.reading) = (totals, ch.reading);
            p.chapters_done += 1;
            if let Some(c) = p.chapter_list.iter_mut().find(|c| c.index == ch.index) {
                c.status = "done".into();
                c.path = Some(ch.path);
                c.audio_s = ch.duration_s;
                c.rtf = ch.rtf;
                c.segment = c.segments;
            }
        }
        "book.done" => {
            if let Some((_, own)) = s.book.settings.as_mut().filter(|(of, _)| of == id) {
                own["m4b"] = data["m4b_requested"].clone();
            }
            if shown {
                let Ok(done) = serde_json::from_value::<BookDone>(data.clone()) else { return };
                let p = s.book.project.as_mut().expect("shown");
                p.status = "done".into();
                p.job = None;
                (p.totals, p.reading) = (done.totals, done.reading);
                p.m4b = done.m4b.clone();
                p.chapters = if done.chapters > 0 { done.chapters } else { p.chapters };
                p.chapters_done = p.chapters;
                let (id, totals) = (p.id.clone(), p.totals.clone());
                let len = fmt_len(p.now().totals.audio_s);
                turn::ended(s, &id, End::Done(&totals));
                let ready = if !done.m4b_requested || done.m4b.is_some() {
                    tf("book.ready", &[("len", &len)])
                } else if queue::view::no_aac(s).is_some() {
                    tf("book.ready_no_m4b", &[("len", &len)])
                } else {
                    tf("book.ready_m4b_failed", &[("len", &len)])
                };
                shell::toast(s, Tone::Success, ready);
            }
            s.book.stopping = None;
            request_list(s);
        }
        "book.paused" => {
            if shown && let Ok(sum) = serde_json::from_value::<BookSummary>(data.clone()) {
                let p = s.book.project.as_mut().expect("shown");
                p.status = "paused".into();
                p.job = None;
                (p.totals, p.reading) = (sum.totals, sum.reading);
                (p.chapters, p.chapters_done, p.place) = (sum.chapters, sum.chapters_done, sum.place);
                if sum.voice_id.is_some() {
                    (p.voice_id, p.voices) = (sum.voice_id, sum.voices);
                }
            }
            turn::ended(s, id, End::Paused);
            s.book.stopping = None;
            request_list(s);
        }
        "book.error" => {
            let canceled = data.get("code").and_then(Value::as_str) == Some("cancelled");
            let why = super::errors::say_event(data, &t("book.stopped_error"));
            turn::ended(s, id, if canceled { End::Canceled } else { End::Failed(why) });
            if shown {
                let code = data.get("code").and_then(Value::as_str).unwrap_or("internal").to_owned();
                let text = super::errors::say_event(data, &t("book.stopped_error"));
                let left = left_in(s, id);
                let p = s.book.project.as_mut().expect("shown");
                p.job = None;
                if code == "cancelled" {
                    p.status = "cancelled".into();
                    p.reading = None;
                    reset_partial(p, &left);
                } else {
                    p.status = "error".into();
                    p.error = Some(protocol::EngineError::new(&code, text.clone()));
                    shell::toast(s, Tone::Danger, text);
                }
            }
            s.book.stopping = None;
            request_list(s);
        }
        _ => {}
    }
}

impl BookState {
    fn m4b_stage(&mut self, on: bool) {
        if on {
            self.stopping = None;
        }
        self.m4b_making = on;
    }
}

fn ask_book(s: &mut AppState, id: &str) {
    let (m, p) = protocol::book_id_request("book.get", id);
    s.book.get_req = shell::request(s, m, p);
}

fn request_list(s: &mut AppState) {
    let (m, p) = ("book.list", json!({}));
    s.book.list_req = shell::request(s, m, p);
    s.book.listed = true;
}

/// What `book-draft.json` holds: the draft, and the speakers found and voices picked for it.
#[derive(serde::Serialize, serde::Deserialize)]
struct Saved {
    #[serde(flatten)]
    draft: Draft,
    #[serde(default)]
    cast: SavedCast,
    #[serde(default)]
    shown: bool,
}

#[derive(Clone, Debug, Default, PartialEq, serde::Serialize, serde::Deserialize)]
struct SavedCast {
    /// The file these speakers and voices were found for: another one's are not brought back.
    #[serde(default)]
    file: Option<PathBuf>,
    #[serde(default)]
    narrator: Option<String>,
    found: Option<BookCast>,
    men: Option<String>,
    women: Option<String>,
    samples: Vec<(String, Value)>,
    #[serde(default)]
    genders: Vec<(String, String)>,
    #[serde(default)]
    picked: Vec<String>,
}

fn saved_now(s: &AppState) -> SavedCast {
    saved_cast(&s.book.cast, s.book.draft.as_ref().map(|d| d.file.path.as_path()))
}

fn saved_cast(c: &Cast, file: Option<&Path>) -> SavedCast {
    SavedCast {
        file: file.map(Path::to_path_buf),
        narrator: c.narrator.clone(),
        found: c.found.clone(),
        men: c.men.clone(),
        women: c.women.clone(),
        samples: c.samples.iter().map(|(r, v)| (r.id().to_string(), v.clone())).collect(),
        genders: c.genders.iter().map(|(r, g)| (r.id().to_string(), g.clone())).collect(),
        picked: c.picked.iter().map(|r| r.id().to_string()).collect(),
    }
}

fn restore_cast(c: &mut Cast, saved: SavedCast) {
    c.narrator = saved.narrator;
    c.found = saved.found;
    c.men = saved.men;
    c.women = saved.women;
    c.samples = saved.samples.into_iter().filter_map(|(r, v)| Some((Role::from_id(&r)?, v))).collect();
    c.genders = saved.genders.into_iter().filter_map(|(r, g)| Some((Role::from_id(&r)?, g))).collect();
    c.picked = saved.picked.iter().filter_map(|r| Role::from_id(r)).collect();
}

fn saved_fingerprint(s: &AppState) -> Option<u64> {
    use std::hash::{Hash, Hasher};
    let d = s.book.draft.as_ref()?;
    let mut h = std::collections::hash_map::DefaultHasher::new();
    fingerprint(d).hash(&mut h);
    serde_json::to_string(&saved_now(s)).unwrap_or_default().hash(&mut h);
    s.book.shown.hash(&mut h);
    Some(h.finish())
}

fn draft_path() -> Option<FullPath> {
    super::onboarding::data_dir_in_use().map(|dir| dir.join("book-draft.json"))
}

fn fingerprint(d: &Draft) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    d.file.path.hash(&mut h);
    d.before_split.is_some().hash(&mut h);
    d.unsure.changes.hash(&mut h);
    d.scene_separators.hash(&mut h);
    d.scene_pauses.hash(&mut h);
    for c in &d.chapters {
        (&c.title, c.include, c.text.len()).hash(&mut h);
    }
    h.finish()
}

fn keep_draft(s: &mut AppState) -> bool {
    if !s.book.draft_restored {
        s.book.draft_restored = true;
        s.book.drafts = load_drafts_index();
        if s.book.draft.is_none() {
            let restored =
                draft_path().and_then(|path| path.read().ok()).and_then(|b| serde_json::from_slice::<Saved>(&b).ok());
            if let Some(saved) = restored {
                if saved.cast.file.as_deref() == Some(saved.draft.file.path.as_path()) {
                    restore_cast(&mut s.book.cast, saved.cast);
                }
                s.book.draft = Some(saved.draft);
                s.book.shown = saved.shown;
                s.book.relink = true;
                s.book.draft_saved = saved_fingerprint(s);
                return true;
            }
        }
    }
    let now = saved_fingerprint(s);
    if now == s.book.draft_saved {
        return false;
    }
    s.book.draft_saved = now;
    let saved = s.book.draft.clone().map(|draft| Saved { draft, cast: saved_now(s), shown: s.book.shown });
    std::thread::spawn(move || {
        let Some(path) = draft_path() else { return };
        match saved {
            Some(d) => {
                let tmp = path.with_extension("json.tmp");
                let ok = serde_json::to_vec(&d).ok().is_some_and(|b| tmp.write(b).is_ok());
                if ok {
                    let _ = tmp.rename(&path);
                }
            }
            None => {
                let _ = path.remove_file();
            }
        }
    });
    false
}

pub fn settle(s: &mut AppState) -> bool {
    let mut changed = drop_stale_cast(s) | super::unsure::settle(s);
    ask_settings(s);
    changed |= follow_place(s);
    ask_status(s);
    if s.book.relink && matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        s.book.relink = false;
        link_book(s);
    }
    let is_up = matches!(s.shell.engine, EngineStatus::Ready { .. });
    let is_due = s.book.link_failed.as_ref().is_some_and(|failed| failed.again_at <= shell::clock_now(s));
    if is_up && is_due && s.book.link_req.is_none() {
        ask_link(s);
        changed = true;
    }
    if s.book.cast.narrator.is_none() && s.book.cast.found.is_some() && !s.shell.voices.is_empty() {
        reuse_book_voices(s);
    }
    if let Some(id) = same_file_book(s) {
        if let Some(d) = s.book.draft.as_mut() {
            d.book_id = Some(id);
        }
        link_book(s);
        changed = true;
    }
    if fetch_kept_cast(s) && s.book.importing.is_none() && shell::engine_ready(s) {
        ask_kept_cast(s);
        changed = true;
    }
    if !s.shell.scripted() {
        changed |= keep_draft(s);
    }
    if s.book.renaming.as_ref().is_some_and(|(_, edit)| !edit.focused) {
        commit_rename(s);
        changed = true;
    }
    if !s.shell.scripted() {
        if !s.book.settings_loaded {
            s.book.settings_loaded = true;
            s.book.m4b = super::onboarding::setting("book_m4b").and_then(|v| v.as_bool()).unwrap_or(false);
            s.book.read_titles =
                super::onboarding::setting("book_read_titles").and_then(|v| v.as_bool()).unwrap_or(true);
            s.book.expressiveness = super::onboarding::setting("book_expressiveness")
                .and_then(|v| v.as_f64())
                .map(|v| v as f32)
                .unwrap_or(EXPRESSIVENESS);
            s.book.voices =
                super::onboarding::setting("book_voices").and_then(|v| v.as_u64()).map_or(1, |n| n.clamp(1, 3) as u8);
            s.book.second = match super::onboarding::setting("book_second").as_ref().and_then(Value::as_str) {
                Some("women") => Role::Women,
                _ => Role::Men,
            };
            s.book.cast_mode = super::onboarding::setting("book_cast")
                .and_then(|v| serde_json::from_value(v).ok())
                .unwrap_or_default();
            s.book.rates = super::onboarding::setting(RATES_KEY)
                .and_then(|v| serde_json::from_value::<HashMap<String, f32>>(v).ok())
                .unwrap_or_default();
            s.book.rates.retain(|_, r| *r > 0.0);
            changed = true;
        } else if s.book.settings_dirty {
            s.book.settings_dirty = false;
            super::onboarding::save_setting("book_m4b", json!(s.book.m4b));
            super::onboarding::save_setting("book_read_titles", json!(s.book.read_titles));
            super::onboarding::save_setting(
                "book_expressiveness",
                json!((s.book.expressiveness * 100.0).round() / 100.0),
            );
            super::onboarding::save_setting("book_voices", json!(s.book.voices));
            super::onboarding::save_setting("book_second", json!(s.book.second.id()));
            super::onboarding::save_setting("book_cast", json!(s.book.cast_mode.as_str()));
            let rates: HashMap<&String, f32> =
                s.book.rates.iter().map(|(k, v)| (k, (v * 1000.0).round() / 1000.0)).collect();
            super::onboarding::save_setting(RATES_KEY, json!(rates));
        }
        if !s.book.listed && shell::engine_ready(s) {
            request_list(s);
        }
    }
    changed
}

// 0.10.2 kept one speed for every model, so a HolosTTS book (about 50x real time) set the time for OmniVoice ones.
const RATES_KEY: &str = "speech_rates";

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Job {
    Speak,
    Book,
}

/// [`preset_with`] the model that is chosen for this computer.
pub fn preset(s: &AppState, job: Job) -> String {
    let lang = if job == Job::Book { book_language(s) } else { super::speak::language(s) };
    preset_with(s, job, &super::speak::asked_model(s, &lang, false))
}

/// What a measured speed holds for: the same job, model, quality, voice, language and number of voices.
pub fn preset_with(s: &AppState, job: Job, model: &str) -> String {
    let (lang, voice, voices) = match job {
        Job::Book => (book_language(s), role_voice(s, Role::Narrator), s.book.voices),
        Job::Speak => (super::speak::language(s), shell::active_voice(s), 1),
    };
    format!(
        "{} {} {:?} {} {} {voices}",
        if job == Job::Book { "book" } else { "speak" },
        super::speak::read_by(s, &lang, model, s.speak.exact_stress),
        s.speak.quality,
        voice.map_or(String::new(), |v| format!("{}{}", v.id, if v.trained { "+rvc" } else { "" })),
        lang,
    )
}

pub fn note_speed(s: &mut AppState, preset: String, rtf: f32) {
    if rtf <= 0.0 || super::receivers::note_speed(s, &preset, rtf) {
        return;
    }
    let slot = s.book.rates.entry(preset).or_insert(rtf);
    *slot = *slot * 0.7 + rtf * 0.3;
    s.book.settings_dirty = true;
}

pub fn make_rate(s: &AppState, job: Job) -> Option<super::speed::Rate> {
    rate_of(s, &preset(s, job))
}

/// The measured speed of `preset`; before one, a guess from the hardware for OmniVoice only.
pub fn rate_of(s: &AppState, preset: &str) -> Option<super::speed::Rate> {
    let mut words = preset.split(' ').skip(1);
    let omnivoice = matches!(words.next(), Some("auto" | "omnivoice"));
    let fast = words.next() == Some("Fast");
    let device = s.onboarding.device.as_ref().filter(|_| omnivoice);
    let measured = super::receivers::rate(s, preset).or_else(|| s.book.rates.get(preset).copied());
    super::speed::rate(measured, device, fast)
}

/// "3.4", "12".
pub fn fmt_times(x: f32) -> String {
    if x < 9.95 { format!("{x:.1}") } else { format!("{x:.0}") }
}

/// With no-break spaces, so a line never ends between a number and its unit.
pub fn unbroken(len: String) -> String {
    len.replace(' ', "\u{a0}")
}

/// "3 h 05 min", "12 min", "40 s".
pub fn fmt_len(secs: f32) -> String {
    let t = secs.max(0.0).round() as u64;
    let len = if t >= 3600 {
        tf("book.len_hours", &[("h", &(t / 3600)), ("min", &format!("{:02}", (t % 3600) / 60))])
    } else if t >= 60 {
        tf("book.len_minutes", &[("min", &((t + 30) / 60))])
    } else {
        tf("book.len_seconds", &[("s", &t)])
    };
    unbroken(len)
}

/// "86,400".
fn group(n: u32) -> String {
    let s = n.to_string();
    let mut out = String::new();
    for (i, ch) in s.chars().enumerate() {
        if i > 0 && (s.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

pub fn mode_switch(s: &AppState, p: Palette) -> El {
    segmented(p, "speak-mode", &[&t("book.mode_text"), &t("book.mode_book")], usize::from(s.book.shown), |s, i| {
        set_mode(s, i == 1)
    })
}

pub fn panel(s: &AppState, p: Palette) -> El {
    let head =
        row().key("book-head").pin(None, Some(14.5), Some(22.0), None).gap(10.0).center_y().child(mode_switch(s, p));
    let mut c =
        section_panel(p, &t("book.title")).key("book-panel").grow(1.0).min_w(0.0).h_full().gap(12.0).child(head);
    c = match s.book.draft.as_ref() {
        Some(d) => c.child(draft_view(s, p, d)),
        None => c.child(empty_view(s, p)),
    };
    c.children(queue::view::sent_beside(s, p, queue::Kind::Book))
}

fn no_voice_model(s: &AppState, p: Palette) -> Option<El> {
    super::nomodel::ways(s, p, super::nomodel::Work::Book, &book_language(s))
}

fn empty_view(s: &AppState, p: Palette) -> El {
    let busy = s.book.importing.is_some() || s.book.get_req.is_some();
    let open = Button::new(if busy { t("book.opening") } else { t("book.open") })
        .primary()
        .large()
        .icon(&icons::FILE)
        .key("book-open")
        .disabled(busy || !matches!(s.shell.engine, EngineStatus::Ready { .. }))
        .on_press(|s| choose_file(s, true))
        .build(p);
    col()
        .key("book-empty")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .center()
        .gap(14.0)
        .child(empty_state(p, &icons::FILE, &t("book.empty_title"), &t("book.empty_body")))
        .child(open)
        .child(text(t("book.empty_drop")).font(ty::CAPTION).color(p.text_faint))
        .children(no_voice_model(s, p))
}

fn file_card(p: Palette, title: &str, sub: String, right: El) -> El {
    glass_card(p).key("book-file").w_full().padding(12.0).child(
        row()
            .w_full()
            .gap(12.0)
            .center_y()
            .child(el().size(36.0, 36.0).radius(radius::CONTROL).center().fill(p.accent.alpha(0.14)).child(icon_el(
                &icons::FILE,
                17.0,
                p.accent,
            )))
            .child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(2.0)
                    .child(text(title.to_owned()).key("book-file-name").font(ty::TITLE).color(p.text).truncate())
                    .child(text(sub).font(ty::CAPTION).color(p.text_faint).wrap_anywhere()),
            )
            .child(right),
    )
}

fn draft_view(s: &AppState, p: Palette, d: &Draft) -> El {
    let f = &d.file;
    let mut sub = vec![if f.format_label.is_empty() { f.format.to_uppercase() } else { f.format_label.clone() }];
    if !f.language.is_empty() {
        let lang = super::lang::name(&f.language);
        sub.push(if f.language_detected { tf("book.lang_detected", &[("lang", &lang)]) } else { lang.to_string() });
    }
    if let Some(e) = f.encoding.as_ref().filter(|e| !e.is_empty()) {
        sub.push(e.to_uppercase());
    }
    let title = if f.title.trim().is_empty() { f.name.clone() } else { f.title.clone() };
    let name_line = if f.title.trim().is_empty() || f.title == f.name {
        sub.join(" · ")
    } else {
        format!("{} · {}", f.name, sub.join(" · "))
    };
    let right = row()
        .gap(8.0)
        .center_y()
        .child(
            Button::new(t("book.open_another"))
                .ghost()
                .small()
                .key("book-open-other")
                .on_press(|s| choose_file(s, true))
                .build(p),
        )
        .child(icon_button(p, "book-close", &icons::CLOSE, &t("book.close_file"), close));
    let read = as_it_reads(s, d).map(|b| (b, b.now()));
    let of = read.as_ref().map(|(_, now)| &now.indexes).filter(|of| !of.is_empty());
    let counts = |c: &&DraftChapter| match of {
        Some(of) => book_row(s, c).is_some_and(|(_, row)| of.contains(&row.index)),
        None => c.include,
    };
    let inc: Vec<&DraftChapter> = d.chapters.iter().filter(counts).collect();
    let words: u32 = inc.iter().map(|c| c.words).sum();
    let speed = s.speak.speed.max(0.5);
    let longer = longer(s, d);
    let audio = read
        .as_ref()
        .and_then(|(_, now)| now.totals.est_audio_s)
        .unwrap_or_else(|| inc.iter().map(|c| read_len(s, c).unwrap_or(c.est_s / speed * longer)).sum());
    let reading = read.as_ref().is_some_and(|(b, _)| b.status == "running");
    let left =
        read.as_ref().filter(|(b, _)| b.status != "done").and_then(|(_, now)| match reading && s.book.m4b_making {
            true => s.book.m4b_progress.1,
            false => now.totals.eta_s,
        });
    let make = make_rate(s, Job::Book).filter(|_| audio > 0.0 && !is_for_cloud(s));
    let stat = |value: String, what: String| {
        col()
            .grow(1.0)
            .min_w(0.0)
            .gap(2.0)
            .child(text(value).font(ty::TITLE).color(p.text).truncate())
            .child(text(what).font(ty::CAPTION).color(p.text_faint).truncate())
    };
    let total = d.chapters.len() as u64;
    let stats = row()
        .w_full()
        .gap(16.0)
        .child(stat(
            tf("book.stat_of", &[("picked", &inc.len()), ("total", &total)]),
            tn("book.stat_chapters", total, &[]),
        ))
        .child(stat(group(words), tn("book.stat_words", words.into(), &[])))
        .child(stat(format!("~{}", fmt_len(audio)), t("book.stat_audio")))
        .child(match make {
            _ if left.is_some_and(|s| s > 0.0) => {
                stat(format!("~{}", fmt_len(left.unwrap_or(0.0))), t("book.stat_left"))
            }
            _ if reading => stat("—".into(), t("book.stat_left")),
            Some(rate) => stat(rate.label(audio), t("book.stat_make")),
            None if inc.is_empty() => stat("—".into(), t("book.stat_make")),
            None => stat(t("book.stat_after_first"), t("book.stat_make_time")),
        });
    let totals = col()
        .key("book-totals")
        .w_full()
        .gap(11.0)
        .px(18.0)
        .py(12.0)
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
        .child(stats)
        .children(split_line(p, d));
    let list = col().key("book-chapter-rows").w_full().gap(2.0).growth(GrowthSpec::default()).virtual_rows(
        d.chapters.len(),
        40.0,
        |_: &AppState, i| Cow::Owned(format!("book-ch{i}")),
        move |s: &AppState, i| {
            let Some(d) = s.book.draft.as_ref().filter(|d| i < d.chapters.len()) else { return el() };
            draft_row(s, p, i, &d.chapters[i], i + 1 == d.chapters.len(), longer)
        },
    );
    let linked = linked(s);
    let block = read_blocker(s);
    let elsewhere = s.book.chooser.why_not_here(s, order).filter(|_| block.is_none());
    let voice = role_voice(s, Role::Narrator).map(|v| v.name.clone()).unwrap_or_else(|| t("book.no_voice"));
    let hint = |block: Option<String>| {
        if let Some(why) = block {
            let why = if in_cloud(s).is_some() { t("cloud.book_wait") } else { why };
            let at_the_end = in_cloud(s).and_then(|_| m4b_line(s));
            return std::iter::once(why).chain(at_the_end).collect::<Vec<_>>().join(" ");
        }
        if let Some(why) = &elsewhere {
            return why.clone();
        }
        if linked.is_some() {
            if lacks_only_m4b(s) {
                let button = goes_on_with(s, linked.map_or("", |b| &b.id));
                return match s.book.m4b {
                    true => tf("book.m4b_missing", &[("button", &button)]),
                    false => tf("book.only_to_finish", &[("button", &button)]),
                };
            }
            // With the line on the other voice there is no room for both in the smallest window.
            let of_m4b = m4b_waits(s).filter(|_| other_voice(s).is_none());
            let said = [Some(t("book.hint_linked")), of_m4b];
            return said.into_iter().flatten().collect::<Vec<_>>().join(" ");
        }
        let args: [(&str, &dyn std::fmt::Display); 3] = [
            ("voice", &voice),
            ("lang", &super::lang::name(&book_language(s))),
            ("format", &super::formats::output_format(s).to_uppercase()),
        ];
        match s.book.m4b {
            true => tf("book.hint_read_by_m4b", &args),
            false => tf("book.hint_read_by", &args),
        }
    };
    let starting = turn::starting(s);
    let read = match starting {
        true => t("book.starting"),
        false if super::queue::waits_turn(s) => t("speak.add_to_queue"),
        false => t("book.read"),
    };
    let mut least_h = CHAPTERS_H;
    let bar = match linked.filter(|b| b.status == "running") {
        None if turn::waits(s) => {
            let _ = s.book.chooser.bar(s, p, None, true);
            queue_bar(s, p)
        }
        Some(b) => {
            let chip = s.book.chooser.bar(s, p, None, true).chip;
            project_bar(s, p, b, chip)
        }
        None if linked.is_some_and(|b| other_mode(s, b).is_some()) => other_mode_bar(s, p),
        None if let Some(b) = linked.filter(|b| b.status == "paused" && !starting) => {
            let bar = s.book.chooser.bar(s, p, order(s).as_ref(), false);
            if bar.chip.is_some() {
                least_h = BEGUN_CHAPTERS_H;
            }
            let is_blocked = block.is_some();
            paused_bar(s, p, b, (is_blocked, hint(block)), bar)
        }
        None => {
            let chooser::Bar { chip, send } = s.book.chooser.bar(s, p, order(s).as_ref(), false);
            let send = send.map(chooser::Label::text);
            let block = block.filter(|_| send.is_none());
            let is_off = block.is_some();
            let glyph = if send.is_some() { &icons::COIN } else { &icons::SPARKLE };
            let start = send.unwrap_or(read);
            let start = Button::new(start)
                .primary()
                .large()
                .icon(glyph)
                .key("book-start")
                .disabled(is_off || starting || s.book.link_req.is_some())
                .on_press(read_book)
                .build(p);
            // A second line of buttons would leave no room for the chapters of a book with its progress.
            let (here, beside) = if linked.is_some() { (chip, None) } else { (None, chip) };
            if here.is_some() {
                least_h = BEGUN_CHAPTERS_H;
            }
            let voice = other_voice(s).filter(|_| !is_off).map(|said| (said, p.warn));
            let is_warned = is_off || elsewhere.is_some();
            let dear = s.book.chooser.warns(s, rest_s(s)).map(|said| (said, p.warn));
            let no_card = s.book.chooser.no_card(s).map(|said| (said, p.warn));
            let hint = (hint(block), if is_warned { p.warn } else { p.text_faint });
            let hints = voice.into_iter().chain([hint]).chain(dear).chain(no_card);
            let hints = hints.map(|(said, ink)| text(said).font(ty::CAPTION).color(ink).wrap()).collect();
            still_bar(s, p, t("book.ready_to_read"), here, hints, beside.into_iter().chain([start]).collect())
        }
    };
    let mut c =
        col().key("book-draft").w_full().grow(1.0).min_h(0.0).gap(12.0).child(file_card(p, &title, name_line, right));
    let crew = linked
        .filter(|b| b.status == "running" && s.book.cast_stage.is_none() && !s.book.m4b_making)
        .and_then(|_| super::receivers::crew_panel(s, p));
    let beside_crew = crew.is_some();
    // A low window has no room for everything; the progress says as much as the totals.
    let room = s.receivers.window_h.get() - super::receivers::crew_height(s);
    let ways = no_voice_model(s, p).filter(|_| linked.is_none());
    let two_ways = ways.is_some() && !cloud::usable(s);
    if !two_ways && (ways.is_none() || room >= 730.0) && (!beside_crew || !super::receivers::low(s) && room >= 590.0) {
        c = c.child(totals);
    }
    // The voices cannot be changed while the book is read: beside the computers they stand only where all of it fits.
    let voices = if s.book.voices > 1 { 150.0 } else { 0.0 };
    let tight = (beside_crew || two_ways) && room < 730.0 + voices;
    let ways_h = ways.is_some().then_some(if two_ways { 48.0 } else { BEGUN_CHAPTERS_H });
    c = c.children(ways);
    if let Some(w) = f.warnings.first() {
        c = c.child(text(w.clone()).font(ty::CAPTION).color(p.warn).wrap());
    }
    if let Some(b) = linked.filter(|b| b.status == "running" || b.chapters_done > 0) {
        c = c.child(progress_block(s, p, b)).children(crew);
    }
    let least_h = if beside_crew { 136.0 } else { ways_h.unwrap_or(least_h) };
    c = c.child(chapter_scroller(p, Some(select_all_row(p, d)), list, least_h)).children(turn::again_line(s, p));
    let cast = || {
        col()
            .key("book-cast-scroll")
            .w_full()
            .shrink_by(100.0)
            .min_h(0.0)
            .scroll(ScrollSpec { stick_bottom: false })
            .scroll_edge_fade(14.0)
            .gap(12.0)
            .children(scenes_line(s, p))
            .children(super::unsure::line(s, p))
            .child(cast_view(s, p))
    };
    c.children((!tight).then(cast)).child(bar)
}

fn is_plain_pause_para(par: &str) -> bool {
    par.trim().eq_ignore_ascii_case("[pause]")
}

fn is_pause_only_para(par: &str) -> bool {
    let trimmed = par.trim();
    if trimmed.is_empty() {
        return false;
    }
    let mut rest = trimmed;
    let mut found = false;
    while !rest.is_empty() {
        let Some(after) = rest.strip_prefix('[') else { return false };
        let Some(end) = after.find(']') else { return false };
        if !super::marks::is_pause_mark(&after[..end]) {
            return false;
        }
        found = true;
        rest = after[end + 1..].trim_start();
    }
    found
}

/// `(active scene pauses, auto-detected plain [pause] count)` across included chapters, using per-chapter caches.
fn count_scene_breaks(chapters: &[DraftChapter], scene_pauses: bool, custom: &[String]) -> (usize, usize) {
    let mut total = 0;
    let mut detected = 0;
    for ch in chapters.iter().filter(|c| c.include) {
        let b = ch.scene_breaks();
        detected += b.detected;
        if scene_pauses {
            total += b.detected;
        }
        total += b.timed;
        for sep in custom {
            if let Some(&n) = b.short.get(sep.trim()) {
                total += n;
            }
        }
    }
    (total, detected)
}

fn open_scene_sep(s: &mut AppState) {
    if reading_locked(s) {
        return;
    }
    let mut edit = TextEdit::new(String::new());
    edit.focused = true;
    s.book.scene_sep_input = Some(edit);
}

fn commit_scene_sep(s: &mut AppState) {
    let Some(edit) = s.book.scene_sep_input.take() else { return };
    let sep = edit.text.trim().to_owned();
    if sep.is_empty() || sep.chars().count() > 80 {
        return;
    }
    if let Some(d) = s.book.draft.as_mut()
        && d.scene_separators.len() < 50
        && !d.scene_separators.iter().any(|x| x == &sep)
    {
        d.scene_separators.push(sep);
        d.scene_separators_known = true;
        send_scene_separators(s);
    }
}

fn remove_scene_sep(s: &mut AppState, i: usize) {
    if reading_locked(s) {
        return;
    }
    if let Some(d) = s.book.draft.as_mut()
        && i < d.scene_separators.len()
    {
        d.scene_separators.remove(i);
        d.scene_separators_known = true;
        send_scene_separators(s);
    }
}

fn toggle_scene_pauses(s: &mut AppState) {
    if reading_locked(s) {
        return;
    }
    if let Some(d) = s.book.draft.as_mut() {
        d.scene_pauses = !d.scene_pauses;
        d.scene_separators_known = true;
        send_scene_separators(s);
    }
}

fn send_scene_separators(s: &mut AppState) {
    if turn::waits(s) {
        return;
    }
    let Some(id) = linked(s).map(|b| b.id.clone()) else { return };
    let (seps, pauses) =
        s.book.draft.as_ref().map(|d| (d.scene_separators.clone(), d.scene_pauses)).unwrap_or((Vec::new(), true));
    if let Some((_, own)) = s.book.settings.as_mut().filter(|(of, _)| *of == id) {
        own["scene_separators"] = json!(&seps);
        own["scene_pauses"] = json!(pauses);
    }
    let req = shell::request(s, "book.settings", json!({ "id": id, "scene_separators": seps, "scene_pauses": pauses }));
    s.book.changes.extend(req);
}

fn scenes_line(s: &AppState, p: Palette) -> Option<El> {
    let d = s.book.draft.as_ref()?;
    let (count, detected) = count_scene_breaks(&d.chapters, d.scene_pauses, &d.scene_separators);
    let said = if count == 0 {
        t("book.scenes_none")
    } else {
        tn("book.scenes_count", count as u64, &[("n", &group(count as u32))])
    };
    let locked = reading_locked(s);
    let right: El = match &s.book.scene_sep_input {
        Some(edit) => row()
            .gap(6.0)
            .center_y()
            .child(el().w(140.0).child(kit::submit_field(
                &p,
                edit,
                &t("book.scenes_placeholder"),
                |s: &mut AppState| s.book.scene_sep_input.as_mut().expect("scene_sep_input"),
                commit_scene_sep,
            )))
            .child(
                Button::new(t("book.scenes_save"))
                    .secondary()
                    .small()
                    .key("book-scenes-save")
                    .on_press(commit_scene_sep)
                    .build(p),
            ),
        None => Button::new(t("book.scenes_add"))
            .secondary()
            .small()
            .key("book-scenes-add")
            .disabled(locked)
            .on_press(open_scene_sep)
            .build(p),
    };
    let mut c = col().key("book-scenes").w_full().gap(6.0).child(
        row()
            .w_full()
            .gap(12.0)
            .center_y()
            .child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(1.0)
                    .child(text(t("book.scenes_title")).font(ty::LABEL).color(p.text))
                    .child(text(said).font(ty::CAPTION).color(p.text_faint).wrap()),
            )
            .child(right),
    );
    if detected > 0 || !d.scene_separators.is_empty() {
        let mut chips = row().w_full().gap(6.0).wrap();
        if detected > 0 {
            let label = if d.scene_pauses {
                tf("book.scenes_found_off", &[("n", &group(detected as u32))])
            } else {
                tf("book.scenes_found_on", &[("n", &group(detected as u32))])
            };
            chips = chips.child(
                Button::new(label)
                    .ghost()
                    .small()
                    .key("book-scene-detected")
                    .disabled(locked)
                    .on_press(toggle_scene_pauses)
                    .build(p),
            );
        }
        for (i, sep) in d.scene_separators.iter().enumerate() {
            chips = chips.child(
                Button::new(format!("{sep} ×"))
                    .ghost()
                    .small()
                    .key(format!("book-scene-sep-{i}"))
                    .disabled(locked)
                    .on_press(move |s| remove_scene_sep(s, i))
                    .build(p),
            );
        }
        c = c.child(chips);
    }
    Some(c)
}

fn folder_button(s: &AppState) -> Option<Button> {
    has_files(s).then(|| {
        Button::new(t("book.open_folder")).ghost().icon(&icons::FOLDER).key("book-open-folder").on_press(open_folder)
    })
}

fn still_bar(s: &AppState, p: Palette, title: String, chip: Option<El>, hints: Vec<El>, buttons: Vec<El>) -> El {
    let title = text(bar_title(s, title)).key("book-ready").font(ty::LABEL).color(p.text);
    let title = beside(title, chip);
    let folder = folder_button(s);
    // Beside the others "Read all chapters again" leaves the hints too little width in the smallest window.
    let (above, title, folder) = match reread_all_button(s, p) {
        Some(again) => {
            let above = row().w_full().gap(16.0).center_y().child(title.grow(1.0).min_w(0.0));
            (Some(above.children(folder.map(|b| b.small().build(p))).child(again)), None, None)
        }
        None => (None, Some(title), folder.map(|b| b.build(p))),
    };
    let said = col().gap(2.0).children(title).children(hints);
    let bar = if linked(s).is_some() {
        let said = said.grow(1.0).min_w(0.0);
        row().w_full().gap(16.0).center_y().child(said).children(folder).children(buttons)
    } else {
        action_row(said.w_full(), folder.into_iter().chain(buttons))
    };
    col().key("book-bar").w_full().gap(2.0).children(above).child(bar)
}

fn queue_bar(s: &AppState, p: Palette) -> El {
    let remove = Button::new(t("queue.remove"))
        .large()
        .key("book-unqueue")
        .help(t("queue.remove_book_help"))
        .on_press(|s| {
            if let Some(id) = turn::of_draft(s).filter(|i| i.status == Status::Waiting).map(|i| i.id) {
                s.queue.remove(id);
            }
        })
        .build(p);
    row()
        .key("book-bar")
        .w_full()
        .gap(16.0)
        .center_y()
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(2.0)
                .child(text(t("book.in_queue")).font(ty::LABEL).color(p.text))
                .child(text(t("book.in_queue_hint")).font(ty::CAPTION).color(p.text_faint).wrap()),
        )
        .children(folder_button(s).map(|b| b.build(p)))
        .child(remove)
}

/// What the bar says when the draft's book, read in part, goes on with a voice it was not read with so far.
fn other_voice(s: &AppState) -> Option<String> {
    let b = linked(s)?;
    let read = if b.status == "cancelled" { has_read(s) } else { b.totals.audio_s > 0.0 || has_sound(s) };
    if !read {
        return None;
    }
    let (before, after) = readers(s, b);
    let mut names: Vec<&str> = Vec::new();
    for (before, now) in before.ids().into_iter().zip(after.ids()) {
        let other = now.filter(|_| before.is_some() && before != now);
        let name = other.and_then(|id| super::voices::voice_name(s, id));
        names.extend(name.filter(|name| !names.contains(name)));
    }
    let voice = names.join(", ");
    match names.len() {
        0 => None,
        1 => Some(tf("book.other_voice", &[("voice", &voice)])),
        _ => Some(tf("book.other_voices", &[("voice", &voice)])),
    }
}

/// The words of the button that goes on with a book once it is open.
pub(super) fn goes_on_with(s: &AppState, id: &str) -> String {
    let known = s.book.project.iter().chain(&s.book.recent).find(|b| b.id == id);
    t(if known.is_some_and(|b| b.status == "paused") { "book.resume" } else { "book.read" })
}

/// How many chapters of the draft's book the cloud has still to give, or else `other`.
fn bar_title(s: &AppState, other: String) -> String {
    in_cloud(s).map_or(other, |begun| {
        let n = begun.sent.len().saturating_sub(begun.taken.len()) as u64;
        tn("cloud.book_reads_n", n, &[("n", &grouped(n))])
    })
}

fn paused_bar(s: &AppState, p: Palette, b: &BookSummary, (is_blocked, hint): (bool, String), bar: chooser::Bar) -> El {
    let send = bar.send.map(chooser::Label::text);
    let is_sent = send.is_some();
    let blocked = is_blocked && !is_sent;
    let hints = if blocked {
        vec![(hint, p.warn)]
    } else {
        let voice = other_voice(s).map(|said| (said, p.warn));
        let in_line = (!is_sent && super::queue::waits_turn(s)).then(|| (t("queue.resume_in_line"), p.text_faint));
        let no_card = s.book.chooser.no_card(s).map(|said| (said, p.warn));
        voice.into_iter().chain(in_line).chain([(hint, p.text_faint)]).chain(no_card).collect()
    };
    let ready = matches!(s.shell.engine, EngineStatus::Ready { .. });
    let hints = hints.into_iter().map(|(said, ink)| text(said).font(ty::CAPTION).color(ink).wrap()).collect();
    let glyph = if is_sent { &icons::COIN } else { &icons::PLAY };
    let cancel = in_cloud(s).is_none().then(|| {
        Button::new(t("book.cancel"))
            .ghost()
            .key("book-cancel")
            .help(turn::cancel_help(s, &b.id))
            .on_press(|s| stop(s, "cancel"))
            .build(p)
    });
    let resume = Button::new(send.unwrap_or_else(|| t("book.resume")))
        .primary()
        .large()
        .icon(glyph)
        .key("book-resume")
        .disabled(blocked || !ready || s.book.link_req.is_some())
        .on_press(read_book)
        .build(p);
    still_bar(s, p, status_word(b).0, bar.chip, hints, cancel.into_iter().chain([resume]).collect())
}

fn other_mode_bar(s: &AppState, p: Palette) -> El {
    let personal = linked(s).and_then(|b| license::personal_only(s, Item::Book(b)));
    let (title, why) = match &personal {
        Some(why) => (t("license.personal_only"), why.clone()),
        None => (t("license.made_commercial"), t("license.commercial_book")),
    };
    let go = if personal.is_some() {
        Some(
            Button::new(t("license.copy_book"))
                .help(t("license.copy_book_help"))
                .key("book-commercial-copy")
                .disabled(s.book.text_req.is_some() || !matches!(s.shell.engine, EngineStatus::Ready { .. }))
                .on_press(commercial_copy),
        )
    } else {
        license::available(s).then(|| {
            Button::new(t("license.turn_on")).key("book-turn-on-commercial").on_press(|s| license::choose(s, true))
        })
    };
    row()
        .key("book-bar")
        .w_full()
        .gap(16.0)
        .center_y()
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(2.0)
                .child(text(title).font(ty::LABEL).color(p.text))
                .child(text(why).font(ty::CAPTION).color(p.text_dim).wrap()),
        )
        .children(folder_button(s).map(|b| b.build(p)))
        .children(go.map(|b| b.primary().large().build(p)))
}

fn cast_view(s: &AppState, p: Palette) -> El {
    let b = &s.book;
    let label = |words: String| text(words).font(ty::LABEL).color(p.text);
    let locked = reading_locked(s);
    let lock = |e: El| if locked { e.disabled(true).opacity(0.42) } else { e };
    let count = lock(segmented(
        p,
        "book-voices",
        &[&t("book.voices_one"), &t("book.voices_two"), &t("book.voices_three")],
        usize::from(b.voices.clamp(1, 3) - 1),
        |s, i| {
            if reading_locked(s) {
                return;
            }
            s.book.voices = i as u8 + 1;
            s.book.settings_dirty = true;
        },
    ));
    let c =
        col().key("book-cast").w_full().gap(10.0).child(
            row().key("book-voices-row").w_full().gap(12.0).center_y().child(label(t("book.voices"))).child(count),
        );
    if b.voices < 2 {
        return c.child(roles_view(s, p));
    }
    if !super::setuprun::has(s, "cast") {
        let says = t("book.cast_needs_model");
        return c.child(super::setuprun::install_line_says(s, p, "cast", &t("book.character_voices"), Some(says)));
    }
    let mut c = c;
    if b.voices == 2 {
        let second = lock(segmented(
            p,
            "book-second",
            &[&Role::Men.name(), &Role::Women.name()],
            usize::from(b.second == Role::Women),
            |s, i| {
                if reading_locked(s) {
                    return;
                }
                s.book.second = if i == 1 { Role::Women } else { Role::Men };
                s.book.settings_dirty = true;
            },
        ));
        c = c.child(
            row()
                .key("book-second-row")
                .w_full()
                .gap(12.0)
                .center_y()
                .child(label(t("book.second_reads")))
                .child(second),
        );
    }
    let mode = lock(segmented(
        p,
        "book-accuracy",
        &[&t("book.accuracy_fast"), &t("book.accuracy_careful")],
        usize::from(b.cast_mode == CastMode::Careful),
        |s, i| {
            if reading_locked(s) {
                return;
            }
            s.book.cast_mode = if i == 1 { CastMode::Careful } else { CastMode::Fast };
            s.book.settings_dirty = true;
        },
    ));
    let hint = if b.cast_mode == CastMode::Careful { t("book.careful_hint") } else { t("book.fast_hint") };
    let mut block = col()
        .key("book-accuracy-row")
        .w_full()
        .gap(4.0)
        .child(
            row()
                .w_full()
                .gap(12.0)
                .center_y()
                .child(label(t("book.accuracy")))
                .child(mode)
                .child(el().grow(1.0))
                .children(search::action(s, p)),
        )
        .child(text(hint).font(ty::CAPTION).color(p.text_faint).wrap());
    if let Some(status) = search::status_line(s, p) {
        block = block.child(status);
    }
    c.child(block).child(roles_view(s, p))
}

fn roles_view(s: &AppState, p: Palette) -> El {
    let blocker = generate_blocker(s);
    let roles = std::iter::once(Role::Narrator).chain(character_roles(s.book.voices, s.book.second).iter().copied());
    let has_voice = |role| sample(s, role).is_some() || role_voice(s, role).is_some() && role_grayed(s, role).is_none();
    let needs_voice = !roles.clone().all(has_voice);
    let mut c = col().key("book-roles").w_full().gap(6.0);
    for role in roles {
        c = c.child(role_row(s, p, role, blocker.as_deref())).children(samples::waits_line(s, p, role));
    }
    if in_cloud(s).is_some() {
        return c;
    }
    if reading_locked(s) {
        return c.child(text(t("book.locked")).font(ty::CAPTION).color(p.text_faint).wrap());
    }
    let has_designer = role_designer(s, &book_language(s)).is_some();
    if let Some(why) = blocker.filter(|_| has_designer || needs_voice) {
        c = c.child(text(why).font(ty::CAPTION).color(p.warn).wrap());
    }
    c
}

/// `no_new`: why no new voice can be made for the role.
fn role_row(s: &AppState, p: Palette, role: Role, no_new: Option<&str>) -> El {
    let c = &s.book.cast;
    let voice = role_voice(s, role);
    let name = if sample(s, role).is_some() {
        t("book.new_voice_generated")
    } else {
        voice.map_or_else(|| t("book.pick_voice"), |v| v.name.clone())
    };
    let grayed = role_grayed(s, role);
    let picker = dropdown_chip(
        p,
        &format!("book-role-{}", role.id()),
        &icons::USER,
        &name,
        tf("book.role_voice", &[("role", &role.name()), ("name", &name)]),
        !reading_locked(s),
        move |s| s.book.role_menu = Some(role),
    );
    let making = role_making(s, role);
    let busy = making || !c.imports.is_empty() || reading_locked(s);
    let mut r = row()
        .key(format!("book-role-row-{}", role.id()))
        .w_full()
        .gap(10.0)
        .center_y()
        .child(text(role.name()).font(ty::LABEL).color(p.text_dim).w(80.0))
        .child(
            row()
                .grow(1.0)
                .min_w(0.0)
                .gap(10.0)
                .center_y()
                .child(picker.shrink())
                .children(grayed.map(|why| license::personal_note(p, format!("book-role-personal-{}", role.id()), why)))
                .child(role_mismatch(s, p, role, voice)),
        );
    if let Some(path) = role_audio(s, role) {
        let playing = take_playing(s, &path);
        let btn = el()
            .key(format!("book-role-play-{}", role.id()))
            .role("button")
            .label(if playing { t("book.pause_audio") } else { t("book.play_audio") })
            .size(28.0, 28.0)
            .radius(14.0)
            .center()
            .hover(rune::Color::WHITE.alpha(0.1))
            .focusable(true)
            .motion(motion::UI)
            .on_press(move |s: &mut AppState| {
                if !role_making(s, role) {
                    play_take(s, role)
                }
            })
            .child(icon_el(if playing { &icons::PAUSE } else { &icons::PLAY }, 12.0, p.on_accent));
        let btn = accent_glass(p, btn);
        r = r.child(if making { btn.disabled(true).opacity(0.42) } else { btn });
    }
    if let Some(remove) = samples::take_back(s, p, role) {
        return r.child(remove);
    }
    let generate = Button::new(samples::button_text(s, making))
        .secondary()
        .small()
        .icon(&icons::SPARKLE)
        .key(format!("book-role-gen-{}", role.id()))
        .disabled(no_new.is_some() || busy || !matches!(s.shell.engine, EngineStatus::Ready { .. }))
        .on_press(move |s| s.book.gender_menu = Some(role));
    r.child(match no_new {
        Some(why) => generate.help(why).build(p),
        None => generate.build(p),
    })
}

fn role_making(s: &AppState, role: Role) -> bool {
    samples::making(s, role) || s.book.cast.imports.iter().any(|(_, r)| *r == role)
}

/// The gender picked for the role, when it is not the one of the lines the role reads.
fn odd_gender(s: &AppState, role: Role) -> Option<String> {
    let picked = s.book.cast.genders.iter().find(|(r, _)| *r == role).map(|(_, g)| g.as_str());
    odd_for(role, picked)
}

fn odd_for(role: Role, gender: Option<&str>) -> Option<String> {
    match (role, gender) {
        (Role::Men, Some("female")) => Some(t("book.female_for_men")),
        (Role::Women, Some("male")) => Some(t("book.male_for_women")),
        _ => None,
    }
}

/// Who Generate makes for the role: Auto is Gemma's choice, or else the role's default.
fn gender_menu(s: &AppState, p: Palette, role: Role) -> El {
    let picked = s.book.cast.genders.iter().find(|(r, _)| *r == role).map(|(_, g)| g.as_str());
    let item = |gender: Option<&'static str>, label: String| {
        let odd = odd_for(role, gender);
        let item = row()
            .key(format!("book-gender-{}", gender.unwrap_or("auto")))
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
            .on_press(move |s: &mut AppState| {
                s.book.gender_menu = None;
                s.book.cast.genders.retain(|(r, _)| *r != role);
                s.book.cast.genders.extend(gender.map(|g| (role, g.to_owned())));
                samples::add(s, role);
            })
            .child(el().w(14.0).children((picked == gender).then(|| icon_el(&icons::CHECK, 14.0, p.accent))))
            .child(text(label).font(ty::LABEL).color(p.text).grow(1.0).a11y_hidden())
            .children(odd.is_some().then(|| icon_el(&icons::ALERT, 14.0, p.warn)));
        if let Some(why) = odd { item.help(why) } else { item }
    };
    let items = col()
        .w_full()
        .role("menu")
        .gap(2.0)
        .child(item(None, t("book.gender_auto")))
        .child(item(Some("male"), t("book.gender_male")))
        .child(item(Some("female"), t("book.gender_female")));
    let close = |s: &mut AppState| s.book.gender_menu = None;
    popover(p, "book-gender-menu", &format!("book-role-gen-{}", role.id()), 180.0, rune::Align::End, close, items)
}

/// A book voice made for another role than the one it is picked for, or by Generate with the other gender.
fn role_mismatch(s: &AppState, p: Palette, role: Role, voice: Option<&VoiceInfo>) -> El {
    let Some(made) = voice.and_then(|v| v.book_role.as_deref()).filter(|r| *r != role.id()) else {
        return odd_gender(s, role).map_or_else(el, |why| {
            row()
                .key(format!("book-role-odd-{}", role.id()))
                .gap(6.0)
                .center_y()
                .child(icon_el(&icons::ALERT, 14.0, p.warn))
                .child(text(why).font(ty::CAPTION).color(p.warn))
        });
    };
    let made = Role::from_id(made).map_or_else(|| made.to_owned(), Role::lower);
    let names: [(&str, &dyn std::fmt::Display); 2] = [("expected", &role.lower()), ("got", &made)];
    let why = tf("book.mismatch", &names);
    row()
        .key(format!("book-role-mismatch-{}", role.id()))
        .gap(6.0)
        .center_y()
        .label(why.clone())
        .help(tf("book.mismatch_help", &names))
        .child(icon_el(&icons::ALERT, 14.0, p.warn))
        .child(text(why).font(ty::CAPTION).color(p.warn))
}

fn voice_item(
    s: &AppState,
    p: Palette,
    key: String,
    v: &VoiceInfo,
    on: bool,
    pick: impl Fn(&mut AppState) + 'static,
) -> El {
    let why = license::personal_only(s, Item::Voice(v));
    let dim = if why.is_some() { license::GRAYED } else { 1.0 };
    let item = row()
        .key(key)
        .role("button")
        .label(v.name.clone())
        .w_full()
        .h(38.0)
        .px(12.0)
        .gap(10.0)
        .center_y()
        .radius(19.0)
        .fill(if on { p.accent.alpha(0.14) } else { rune::Color::TRANSPARENT })
        .focusable(true)
        .child(text(v.name.clone()).font(ty::LABEL).color(p.text).opacity(dim).grow(1.0).min_w(0.0).truncate())
        .children(why.is_some().then(|| license::personal_badge(p).a11y_hidden()))
        .child(el().w(16.0).children(on.then(|| icon_el(&icons::CHECK, 14.0, p.accent))));
    match why {
        Some(why) => item.aria_disabled(true).help(why),
        None => item.hover(p.glass_hover).on_press(pick),
    }
}

fn role_menu(s: &AppState, p: Palette, role: Role) -> El {
    let chosen = role_voice(s, role).map(|v| v.id.as_str());
    let mut list = col().w_full().gap(2.0);
    let (own, book) = shell::voices_for_choice(s);
    for (i, v) in own.iter().chain(&book).enumerate() {
        if i == own.len() {
            list = list.child(shell::group_heading(p, &t("voice.book_voices")));
        }
        let on = chosen == Some(v.id.as_str());
        let id = v.id.clone();
        let item = voice_item(s, p, format!("book-role-voice-{}", v.id), v, on, move |s: &mut AppState| {
            if !license::asks_origin(s, &id, Pick::Role(role)) {
                pick_role_voice(s, role, &id);
            }
            s.book.cast.genders.retain(|(r, _)| *r != role);
            s.book.role_menu = None;
        });
        list = list.child(item);
    }
    if s.shell.voices.is_empty() {
        list = list.child(text(t("voice.none")).font(ty::CAPTION).color(p.text_faint).px(12.0).py(10.0));
    }
    popover(
        p,
        "book-role-menu",
        &format!("book-role-{}", role.id()),
        280.0,
        rune::Align::Start,
        |s: &mut AppState| s.book.role_menu = None,
        list,
    )
}

/// The least height of the list of chapters.
const CHAPTERS_H: f32 = 120.0;
/// The same under the progress of a begun book, with the cloud's chip in the bar.
const BEGUN_CHAPTERS_H: f32 = 96.0;

fn chapter_scroller(p: Palette, head: Option<El>, list: El, least_h: f32) -> El {
    let scroll = col()
        .key("book-chapters-scroll")
        .w_full()
        .grow(1.0)
        .min_h(0.0)
        .scroll(ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(14.0)
        .child(list);
    super::components::well(p)
        .key("book-chapters")
        .w_full()
        .grow(1.0)
        .min_h(least_h)
        .padding(6.0)
        .child(col().w_full().grow(1.0).min_h(0.0).gap(4.0).children(head).child(scroll))
}

fn toggle_all(s: &mut AppState) {
    if reading_locked(s) {
        return;
    }
    if let Some(d) = s.book.draft.as_mut() {
        let all = d.chapters.iter().all(|c| c.include);
        for c in &mut d.chapters {
            c.include = !all;
        }
    }
}

fn select_all_row(p: Palette, d: &Draft) -> El {
    let all = d.chapters.iter().all(|c| c.include);
    let n = d.chapters.iter().filter(|c| c.include).count();
    row()
        .key("book-select-all")
        .w_full()
        .min_h(36.0)
        .px(8.0)
        .gap(10.0)
        .center_y()
        .border_sides([0.0, 0.0, 1.0, 0.0], p.well_rim)
        .child(check_box(p, "book-inc-all".into(), all, toggle_all))
        .child(
            text(if all { t("book.deselect_all") } else { t("book.select_all") })
                .key("book-select-all-label")
                .font(ty::LABEL)
                .color(p.text_dim)
                .role("button")
                .on_press(toggle_all),
        )
        .child(el().grow(1.0))
        .child(
            text(tn("book.selected", n as u64, &[("total", &d.chapters.len())])).font(ty::CAPTION).color(p.text_faint),
        )
}

fn check_box(p: Palette, key: String, on: bool, on_press: impl Fn(&mut AppState) + 'static) -> El {
    let b = el()
        .key(key)
        .role("checkbox")
        .label(t("book.include"))
        .checked(on)
        .focusable(true)
        .size(20.0, 20.0)
        .radius(radius::SMALL)
        .center()
        .motion(motion::UI)
        .on_press(on_press);
    if on {
        b.fill(p.accent).child(icon_el(&icons::CHECK, 13.0, p.on_accent))
    } else {
        b.fill(p.well).border(1.0, p.rim_top).hover(p.glass_hover)
    }
}

/// The length of a chapter that is read.
fn read_len(s: &AppState, c: &DraftChapter) -> Option<f32> {
    book_row(s, c).filter(|(_, row)| row.status == "done" && row.audio_s > 0.0).map(|(_, row)| row.audio_s)
}

/// The draft's book, when what it reads is what is selected: its own figures are the ones to show.
fn as_it_reads<'a>(s: &'a AppState, d: &Draft) -> Option<&'a BookSummary> {
    let b = linked(s)?;
    let left = not_now(s)?;
    let of = b.reading.as_ref().map(|r| &r.indexes);
    let same = |c: &DraftChapter| match book_row(s, c) {
        Some((_, row)) => row.status != "done" || c.include == of.is_none_or(|of| of.contains(&row.index)),
        None => !c.include,
    };
    let unread = || b.chapter_list.iter().filter(|row| row.status != "done");
    let as_selected = || unread().all(|row| row.skipped == left.contains(&row.index)) && d.chapters.iter().all(same);
    (b.status == "running" || as_selected()).then_some(b)
}

/// How many times longer than estimated the book comes out so far. The more is read, the more it counts.
fn longer(s: &AppState, d: &Draft) -> f32 {
    const DOUBT_S: f32 = 60.0;
    let part = |row: &BookChapterRow| match row.status.as_str() {
        "done" => 1.0,
        _ if row.segments > 0 => row.segment as f32 / row.segments as f32,
        _ => 0.0,
    };
    let of_chapter = |c: &DraftChapter| {
        let (_, row) = book_row(s, c).filter(|(_, row)| row.audio_s > 0.0)?;
        Some((row.audio_s, c.est_s / s.speak.speed.max(0.5) * part(row)))
    };
    let (real, est) = d.chapters.iter().filter_map(of_chapter).fold((0.0, 0.0), |(a, b), (c, d)| (a + c, b + d));
    (real + DOUBT_S) / (est + DOUBT_S)
}

fn draft_row(s: &AppState, p: Palette, i: usize, c: &DraftChapter, last: bool, longer: f32) -> El {
    let renaming = s.book.renaming.as_ref().filter(|(k, _)| *k == i);
    let title: El = match renaming {
        Some((_, edit)) => kit::submit_field(
            &p,
            edit,
            &t("book.chapter_title"),
            |s: &mut AppState| &mut s.book.renaming.as_mut().expect("renaming").1,
            commit_rename,
        ),
        None => text(c.title.clone())
            .key(format!("book-chapter-name{i}"))
            .font(ty::LABEL)
            .color(if c.include { p.text } else { p.text_faint })
            .truncate()
            .grow(1.0)
            .min_w(0.0)
            .role("button")
            .label(tf("book.rename", &[("title", &c.title)]))
            .help(t("book.rename_help"))
            .on_press(move |s: &mut AppState| start_rename(s, i)),
    };
    let len = read_len(s, c).unwrap_or(c.est_s / s.speak.speed.max(0.5) * longer);
    let meta = tn("book.chapter_meta", c.words.into(), &[("count", &group(c.words)), ("len", &fmt_len(len))]);
    let mut r = row()
        .key(format!("book-ch{i}"))
        .w_full()
        .min_h(40.0)
        .px(8.0)
        .gap(10.0)
        .center_y()
        .radius(radius::CONTROL)
        .hover(p.glass_hover)
        .child(check_box(p, format!("book-inc{i}"), c.include, move |s| toggle_include(s, i)))
        .child(text(format!("{}", i + 1)).font(ty::NUM).color(p.text_faint).w(26.0))
        .child(el().grow(1.0).min_w(0.0).child(title));
    // One cell follows the count in every row, so the counts line up; `min_w` holds "5,150 words · 36 min".
    let count = row()
        .min_w(112.0)
        .justify_end()
        .child(text(meta).font(ty::CAPTION).color(p.text_faint).help(t("book.chapter_meta_help")));
    let mut cells = row().gap(10.0).center_y();
    if s.book.voices > 1 {
        let speechless = s.book.cast.speechless.contains(&chapter_fingerprint(c));
        if chapter_searched(s, c) {
            let (help, color) =
                if speechless { (t("book.no_dialogue"), p.warn) } else { (t("book.speakers_found"), p.accent) };
            cells = cells.child(
                el().key(format!("book-searched{i}"))
                    .size(28.0, 28.0)
                    .center()
                    .label(help.clone())
                    .help(help)
                    .child(icon_el(&icons::BRAIN, 15.0, color)),
            );
        }
    }
    let meta = cells.child(count);
    if let Some((b, row)) = book_row(s, c) {
        r = read_cells(s, p, r, meta, b, row, cloud_reads(s, c));
    } else if cloud_reads(s, c) {
        let (mark, help) = cloud_mark(p);
        let state = el().key(format!("book-new-state{i}")).size(28.0, 28.0).center().label(help.clone()).help(help);
        r = r.child(meta).child(state.child(mark));
    } else {
        if !last {
            r = r.child(small_icon(p, format!("book-merge{i}"), &MERGE, &t("book.join_next"), move |s| {
                merge_next(s, i)
            }));
        }
        r = r
            .child(small_icon(p, format!("book-split{i}"), &SPLIT, &t("book.split_chapter"), move |s| split(s, i)))
            .child(meta)
            .child(small_icon(p, format!("book-remove{i}"), &icons::TRASH, &t("book.remove_chapter"), move |s| {
                remove_chapter(s, i)
            }));
    }
    if !c.include {
        r = r.opacity(0.7);
    }
    r
}

fn small_icon(
    p: Palette,
    key: String,
    glyph: &'static rune::Icon,
    help: &str,
    on_press: impl Fn(&mut AppState) + 'static,
) -> El {
    el().key(key)
        .role("button")
        .label(help.to_owned())
        .help(help.to_owned())
        .size(28.0, 28.0)
        .radius(14.0)
        .center()
        .hover(p.glass_hover)
        .focusable(true)
        .motion(motion::UI)
        .on_press(on_press)
        .child(icon_el(glyph, 14.0, p.text_dim))
}

fn status_word(b: &BookSummary) -> (String, Tone) {
    match b.status.as_str() {
        "running" => (t("book.status_reading"), Tone::Accent),
        "paused" if b.interrupted => (t("book.status_interrupted"), Tone::Warning),
        "paused" => (t("book.status_paused"), Tone::Warning),
        "done" => (t("book.status_finished"), Tone::Success),
        "error" => (t("book.status_error"), Tone::Danger),
        "cancelled" => (t("book.status_canceled"), Tone::Neutral),
        _ => (t("book.status_not_started"), Tone::Neutral),
    }
}

fn progress_label(s: &AppState, b: &BookSummary) -> String {
    let now = b.now();
    let tot = &now.totals;
    let k = if now.place > 0 { now.place } else { b.current + 1 }.min(now.chapters.max(1));
    let pct = |v: f32| format!("{v:.0}");
    match b.status.as_str() {
        "running" if s.book.cast_stage.is_some() => {
            tf("book.finding_pct", &[("pct", &pct(s.book.cast_stage.unwrap_or(0.0)))])
        }
        "running" if s.book.m4b_making => tf("book.m4b_pct", &[("pct", &pct(s.book.m4b_progress.0))]),
        "running" => tf("book.chapter_of_pct", &[("k", &k), ("total", &now.chapters), ("pct", &pct(tot.percent))]),
        "done" if now.chapters == 1 => t("book.one_read"),
        "done" => tn("book.all_read", now.chapters.into(), &[]),
        _ => tn("book.done_pct", now.chapters.into(), &[("done", &now.chapters_done), ("pct", &pct(tot.percent))]),
    }
}

fn time_left(s: &AppState, b: &BookSummary) -> Option<String> {
    if b.status == "running" && s.book.m4b_making {
        return Some(match s.book.m4b_progress.1 {
            Some(eta) => tf("book.left", &[("len", &fmt_len(eta))]),
            None => t("book.m4b_starting"),
        });
    }
    let eta = b.now().totals.eta_s.filter(|_| b.status != "done")?;
    Some(tf("book.ready_in", &[("len", &fmt_len(eta))]))
}

/// How much of the book, or of what is done to it now, is made: 0 to 1.
fn read_part(s: &AppState, b: &BookSummary) -> f32 {
    let running = b.status == "running";
    if let Some(pct) = s.book.cast_stage.filter(|_| running) {
        pct / 100.0
    } else if running && s.book.m4b_making {
        s.book.m4b_progress.0 / 100.0
    } else {
        (b.now().totals.percent / 100.0).max(if running { 0.01 } else { 0.0 })
    }
}

fn progress_block(s: &AppState, p: Palette, b: &BookSummary) -> El {
    let running = b.status == "running";
    let tot = &b.now().totals;
    let label = progress_label(s, b);
    let making = running && s.book.m4b_making;
    let mut facts = vec![match tot.est_audio_s.filter(|_| b.status != "done" && !making) {
        Some(est) => tf("book.audio_of_about", &[("len", &fmt_len(tot.audio_s)), ("est", &fmt_len(est))]),
        None => tf("book.audio_len", &[("len", &fmt_len(tot.audio_s))]),
    }];
    facts.extend(time_left(s, b).filter(|_| making || in_cloud(s).is_none()));
    let speed = if running { tot.speed } else { tot.rtf.filter(|r| *r > 0.0 && b.status == "done").map(|r| 1.0 / r) };
    let in_panel = running && super::receivers::has_crew(s);
    if let Some(speed) = speed.filter(|speed| *speed > 0.0 && !making && !in_panel) {
        facts.push(if speed >= 1.0 {
            tf("book.faster", &[("x", &fmt_times(speed))])
        } else {
            tf("book.slower", &[("x", &fmt_times(1.0 / speed))])
        });
    }
    if b.status == "done" && tot.elapsed_s > 0.0 {
        facts.push(tf("book.made_in", &[("len", &fmt_len(tot.elapsed_s))]));
    }
    col()
        .key("book-progress")
        .w_full()
        .gap(8.0)
        .child(
            row()
                .w_full()
                .center_y()
                .justify_between()
                .gap(10.0)
                .child(text(label).font(ty::LABEL).color(p.text))
                .child(
                    text(facts.join(" · "))
                        .font(ty::NUM)
                        .color(p.text_dim)
                        .grow(1.0)
                        .min_w(0.0)
                        .align(Align::End)
                        .wrap(),
                ),
        )
        .child(match super::receivers::pieces(s, p, tot.audio_s).filter(|_| in_panel && !making) {
            Some(pieces) => progress_pieces(p, read_part(s, b), &pieces),
            None => progress_bar(p, Some(read_part(s, b))),
        })
}

fn beside(said: El, chip: Option<El>) -> El {
    match chip {
        Some(chip) => {
            row().key("book-bar-title").w_full().gap(8.0).center_y().child(said.grow(1.0).min_w(0.0).wrap()).child(chip)
        }
        None => said,
    }
}

fn project_bar(s: &AppState, p: Palette, b: &BookSummary, chip: Option<El>) -> El {
    let going_on = s.book.stopping.is_none();
    let (title, hint) = if let Some(wait) = s.book.memory_wait.filter(|_| going_on) {
        (t("book.memory_wait"), tf("book.memory_wait_hint", &[("len", &fmt_len(wait))]))
    } else if going_on && s.book.cast_stage.is_some() {
        (t("book.finding"), t("book.finding_hint"))
    } else if going_on && s.book.m4b_making {
        (t("book.m4b_making"), t("book.m4b_hint"))
    } else {
        let title = match s.book.stopping {
            Some("pause") => t("book.pausing"),
            Some(_) => t("book.canceling"),
            None => t("book.reading"),
        };
        (title, t("book.reading_hint"))
    };
    let waiting = s.book.stopping.is_some() || s.book.resume_req.is_some();
    row()
        .key("book-bar")
        .w_full()
        .gap(12.0)
        .center_y()
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(2.0)
                .child(beside(text(title).font(ty::LABEL).color(p.text), chip))
                .child(text(hint).font(ty::CAPTION).color(p.text_faint).wrap()),
        )
        .child(
            Button::new(t("book.cancel"))
                .ghost()
                .key("book-cancel")
                .help(turn::cancel_help(s, &b.id))
                .disabled(waiting)
                .on_press(|s| stop(s, "cancel"))
                .build(p),
        )
        .child(
            Button::new(t("book.pause"))
                .large()
                .icon(&icons::PAUSE)
                .key("book-pause")
                .disabled(waiting)
                .on_press(|s| stop(s, "pause"))
                .build(p),
        )
}

pub fn voice_overlay(s: &AppState, p: Palette) -> Option<El> {
    if let Some(role) = s.book.role_menu.filter(|_| s.book.draft.is_some()) {
        return Some(role_menu(s, p, role));
    }
    if let Some(role) = s.book.gender_menu.filter(|_| s.book.draft.is_some()) {
        return Some(gender_menu(s, p, role));
    }
    None
}

pub fn side_panel(s: &AppState, p: Palette, own_scroll: bool) -> El {
    let head = row()
        .key("book-side-head")
        .pin(None, Some(16.5), Some(22.0), None)
        .gap(8.0)
        .center_y()
        .child(super::formats::output_chip(s, p, "book-outfmt"));
    let m4b = kit::checkbox(&p, s.book.m4b, &t("book.make_m4b"), |s| {
        s.book.m4b = !s.book.m4b;
        s.book.settings_dirty = true;
        send_settings(s);
    });
    let titles = kit::checkbox(&p, s.book.read_titles, &t("book.read_titles"), |s| {
        s.book.read_titles = !s.book.read_titles;
        s.book.settings_dirty = true;
    });
    // Keyed slots: both checkboxes have the same own key. The inset keeps the scroll area's clip off their border.
    let opts = col()
        .key("book-opts")
        .w_full()
        .pl(2.0)
        .gap(10.0)
        .child(el().key("book-opt-m4b").w_full().help(t("book.make_m4b_help")).child(m4b))
        .child(el().key("book-opt-titles").w_full().help(t("book.read_titles_help")).child(titles));
    let mut list = col().w_full().gap(6.0);
    let entries = book_entries(s);
    for e in &entries {
        let (path, book) = (e.path.clone(), e.book.clone());
        let (path2, book2) = (e.path.clone(), e.book.clone());
        let mut card = row()
            .key(format!("book-recent-{}", e.key))
            .w_full()
            .px(10.0)
            .py(8.0)
            .gap(8.0)
            .center_y()
            .radius(radius::CONTROL)
            .fill(if e.current { p.accent.alpha(0.12) } else { p.glass_hover.alpha(0.0) })
            .hover(p.glass_hover)
            .focusable(true)
            .role("button")
            .label(tf("book.open_entry", &[("title", &e.title)]))
            .on_press(move |s: &mut AppState| open_entry(s, path.clone(), book.clone()))
            .child(
                col()
                    .grow(1.0)
                    .min_w(0.0)
                    .gap(2.0)
                    .child(
                        text(e.title.clone())
                            .key("book-recent-name")
                            .font(ty::LABEL)
                            .color(p.text)
                            .opacity(if e.personal.is_some() { license::GRAYED } else { 1.0 })
                            .truncate(),
                    )
                    .child(
                        row().w_full().gap(6.0).center_y().child(status_dot(p, e.tone, e.pulse)).child(
                            text(format!("{} · {}", e.word, e.detail))
                                .font(ty::CAPTION)
                                .color(p.text_faint)
                                .grow(1.0)
                                .min_w(0.0)
                                .wrap(),
                        ),
                    )
                    .children(e.personal.clone().map(|why| {
                        row().pt(3.0).child(license::personal_note(p, format!("book-personal-{}", e.key), why))
                    }))
                    .children(
                        e.commercial
                            .then(|| text(t("license.made_commercial")).font(ty::CAPTION).color(p.text_dim).wrap()),
                    ),
            );
        if !e.pulse && !e.waits {
            card = card.child(small_icon(
                p,
                format!("book-forget-{}", e.key),
                &icons::TRASH,
                &t("book.forget"),
                move |s| remove_entry(s, path2.clone(), book2.clone()),
            ));
        }
        list = list.child(card);
    }
    let books = if entries.is_empty() {
        col()
            .key("book-recent-empty")
            .w_full()
            .child(text(t("book.recent_empty")).font(ty::CAPTION).color(p.text_faint).wrap())
    } else {
        col()
            .key("book-recent")
            .w_full()
            .gap(8.0)
            .child(text(t("book.recent")).font(ty::LABEL).color(p.text_dim))
            .child(list)
    };
    let sent = queue::view::sent_card(s, p, queue::Kind::Book);
    let body = col().w_full().gap(16.0).child(opts).children(sent).child(books);
    let body = if own_scroll {
        col()
            .key("book-side-scroll")
            .w_full()
            .grow(1.0)
            .min_h(0.0)
            .scroll(ScrollSpec { stick_bottom: false })
            .scroll_edge_fade(14.0)
            .child(body)
    } else {
        body
    };
    section_panel(p, &t("book.output")).key("book-side").w_full().grow(1.0).min_h(0.0).gap(12.0).child(head).child(body)
}

/// Join: two lines meeting in one.
static MERGE: rune::Icon = rune::Icon {
    name: "merge",
    view: 16.0,
    body: r#"<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 2.5V5.5A2.5 2.5 0 0 0 6.5 8H8M12 2.5V5.5A2.5 2.5 0 0 1 9.5 8H8V13.5M5.8 11.4L8 13.6L10.2 11.4"/></g>"#,
};

/// Split: one line forking in two.
static SPLIT: rune::Icon = rune::Icon {
    name: "split",
    view: 16.0,
    body: r#"<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2.5V7M8 7L4 11V13.5M8 7L12 11V13.5"/></g>"#,
};

// A public-domain book (Herman Melville, 1851) for the snapshots.
const CHAPTERS: [(&str, u32); 9] = [
    ("Etymology", 640),
    ("Chapter 1. Loomings", 2210),
    ("Chapter 2. The Carpet-Bag", 1900),
    ("Chapter 3. The Spouter-Inn", 5150),
    ("Chapter 4. The Counterpane", 1550),
    ("Chapter 5. Breakfast", 900),
    ("Chapter 6. The Street", 1100),
    ("Chapter 7. The Chapel", 1100),
    ("Chapter 8. The Pulpit", 1050),
];

fn scene_base(s: &mut AppState) {
    super::speak::scene_idle(s);
    s.book.shown = true;
    s.book.m4b = true;
    s.book.read_titles = true;
    s.shell.languages = Vec::new();
}

fn scene_file() -> TextImport {
    TextImport {
        path: "/home/me/Books/Moby-Dick.epub".into(),
        name: "Moby-Dick.epub".into(),
        format: "epub".into(),
        format_label: "EPUB".into(),
        title: "Moby-Dick".into(),
        encoding: None,
        language: "en".into(),
        language_detected: true,
        words: CHAPTERS.iter().map(|c| c.1).sum(),
        est_s: CHAPTERS.iter().map(|c| c.1 as f32 / 145.0 * 60.0).sum(),
        chapters: Vec::new(),
        scene_breaks: 0,
        parts: None,
        warnings: Vec::new(),
    }
}

fn scene_texts(chapters: std::ops::Range<usize>) -> Vec<BookText> {
    let text = |i| format!("Chapter {i}.");
    chapters.map(text).map(|text| BookText { key: text_key(&text), text }).collect()
}

fn scene_project(s: &mut AppState, status: &str, done: usize, seg: (u32, u32)) {
    scene_imported(s);
    for (i, c) in s.book.draft.as_mut().expect("draft").chapters.iter_mut().enumerate() {
        c.text = format!("Chapter {i}.");
        c.include = true;
    }
    s.book.book_texts = scene_texts(0..CHAPTERS.len());
    s.book.draft.as_mut().expect("draft").book_id = Some("under-the-old-lime-tree-20261113-101500".into());
    let rows = CHAPTERS
        .iter()
        .enumerate()
        .map(|(i, (t, w))| {
            let d = *w as f32 / 145.0 * 60.0;
            let st = if i < done {
                "done"
            } else if i == done && seg.0 > 0 {
                "partial"
            } else {
                "waiting"
            };
            BookChapterRow {
                index: i as u32,
                title: (*t).into(),
                words: *w,
                status: st.into(),
                skipped: false,
                segment: if st == "partial" { seg.0 } else { 0 },
                segments: if st == "partial" { seg.1 } else { 0 },
                audio_s: if st == "done" {
                    d
                } else if st == "partial" {
                    d * seg.0 as f32 / seg.1 as f32
                } else {
                    0.0
                },
                rtf: (st == "done").then_some(0.30 + 0.01 * i as f32),
                path: (st == "done").then(|| PathBuf::from(format!("/tmp/books/{:02} - {t}.mp3", i + 1))),
            }
        })
        .collect::<Vec<_>>();
    let audio: f32 = rows.iter().map(|r| r.audio_s).sum();
    let total: f32 = CHAPTERS.iter().map(|c| c.1 as f32 / 145.0 * 60.0).sum();
    let finished = status == "done";
    s.book.project = Some(BookSummary {
        id: "under-the-old-lime-tree-20261113-101500".into(),
        title: "Moby-Dick".into(),
        format: Some("EPUB".into()),
        language: Some("en".into()),
        voice_id: Some("me".into()),
        status: status.into(),
        job: (status == "running").then(|| "job-4".into()),
        chapters: rows.len() as u32,
        chapters_done: done as u32,
        current: done.min(rows.len() - 1) as u32,
        place: done.min(rows.len() - 1) as u32 + 1,
        folder: Some("/tmp/books/Moby-Dick".into()),
        m4b: finished.then(|| PathBuf::from("/tmp/books/Moby-Dick/Moby-Dick.m4b")),
        words: CHAPTERS.iter().map(|c| c.1).sum(),
        totals: protocol::BookTotals {
            percent: 100.0 * audio / total,
            audio_s: audio,
            elapsed_s: audio * 0.32,
            rtf: Some(0.32),
            speed: (status == "running").then_some(3.4),
            eta_s: (!finished).then_some((total - audio) * 0.32),
            est_audio_s: Some(total),
        },
        chapter_list: rows,
        ..Default::default()
    });
    s.book.recent = vec![
        s.book.project.clone().unwrap_or_default(),
        BookSummary {
            id: "kobzar-20261101-090000".into(),
            title: "Кобзар".into(),
            status: "done".into(),
            chapters: 24,
            chapters_done: 24,
            totals: protocol::BookTotals { audio_s: 31_200.0, ..Default::default() },
            ..Default::default()
        },
    ];
}

pub fn scene_imported(s: &mut AppState) {
    scene_base(s);
    let chapters = CHAPTERS
        .iter()
        .enumerate()
        .map(|(i, (t, w))| DraftChapter {
            title: (*t).into(),
            text: String::new(),
            words: *w,
            est_s: *w as f32 / 145.0 * 60.0,
            include: i > 0,
            key: OnceLock::new(),
            breaks: OnceLock::new(),
        })
        .collect();
    s.book.draft = Some(Draft {
        file: scene_file(),
        chapters,
        auto: None,
        before_split: None,
        book_id: None,
        native_voice: Default::default(),
        unsure: Default::default(),
        scene_separators: Vec::new(),
        scene_pauses: true,
        scene_separators_known: true,
    });
    s.book.recent = vec![BookSummary {
        id: "kobzar-20261101-090000".into(),
        title: "Кобзар".into(),
        status: "done".into(),
        chapters: 24,
        chapters_done: 24,
        totals: protocol::BookTotals { audio_s: 31_200.0, ..Default::default() },
        ..Default::default()
    }];
}

/// Two hours in seven chapters, sent to three machines.
pub(super) fn scene_where_menu(s: &mut AppState) {
    scene_imported(s);
    super::speak::demo_models(s);
    s.speak.model = "zonos".into();
    s.book.m4b = false;
    if let Some(d) = &mut s.book.draft {
        for chapter in &mut d.chapters {
            chapter.text = "word ".repeat(chapter.words as usize);
        }
    }
    cloud::demo(s);
    let order = order(s);
    chooser::pick(s, chooser, order.as_ref(), Where::Cloud { tier: 1 });
    s.book.chooser.choosing = true;
}

pub(super) fn scene_for_cloud(s: &mut AppState) {
    scene_where_menu(s);
    (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos".into());
}

/// The book was sent to the cloud while it had no free graphics card.
pub(super) fn scene_sent(s: &mut AppState, phase: queue::Phase) {
    scene_for_cloud(s);
    s.book.chooser.choosing = false;
    if let Ok((new, _)) = cloud_job(s) {
        let id = queue::view::demo_in_cloud(s, new, phase, |_| ());
        cloud::demo_no_card(s, id, None);
    }
}

pub(super) fn scene_begun_for_cloud(s: &mut AppState) {
    scene_where_begun(s);
    (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos".into());
}

/// The same with a model that only the cloud can run.
pub(super) fn scene_where_small(s: &mut AppState) {
    scene_where_menu(s);
    voicemodels::demo_missing(s);
    s.speak.model = "zonos_small".into();
    chooser::pick(s, chooser, None, Where::Here);
    s.book.chooser.choosing = true;
}

/// The same with a book of one chapter of 100,000 characters.
pub(super) fn scene_where_one_chapter(s: &mut AppState) {
    scene_where_small(s);
    let draft = s.book.draft.as_mut().expect("scene_imported opens one");
    draft.chapters.retain(|c| c.include);
    draft.chapters.truncate(1);
    let chapter = &mut draft.chapters[0];
    (chapter.words, chapter.text, chapter.est_s) = (20_000, "word ".repeat(20_000), 8_200.0);
}

/// The menu on a book that this computer has read, in Personal mode.
pub(super) fn scene_where_finished(s: &mut AppState) {
    scene_finished(s);
    cloud::demo(s);
    license::demo(s, true, false);
    s.book.chooser.choosing = true;
}

pub(super) fn scene_where_origin(s: &mut AppState) {
    scene_where_menu(s);
    s.shell.voices[0].origin_unknown = true;
    follow_place(s);
    s.book.chooser.choosing = true;
}

/// The menu on a book that was begun on this computer.
pub(super) fn scene_where_begun(s: &mut AppState) {
    demo_begun(s, "paused", 3, (37, 112));
    s.book.chooser.choosing = true;
}

/// The same with all that a menu can say under its offers.
pub(super) fn scene_where_begun_m4b(s: &mut AppState) {
    demo_begun(s, "paused", 3, (37, 112));
    s.book.m4b = true;
    s.cloud.balance = Some(1);
    s.book.chooser.choosing = true;
}

/// The menu while this computer reads the book.
pub(super) fn scene_where_begun_runs(s: &mut AppState) {
    demo_begun(s, "running", 3, (37, 112));
    s.book.chooser.choosing = true;
}

/// The cloud reads the last six chapters, and two of them are in the book.
pub(super) fn scene_cloud_reads(s: &mut AppState) {
    demo_begun(s, "paused", 5, (0, 0));
    let draft = s.book.draft.as_ref().expect("a book is open");
    let project = draft.book_id.clone().expect("a book is open");
    let keys: Vec<u64> = draft.chapters[3..].iter().map(DraftChapter::key).collect();
    queue::view::demo_begun(s, &project, &keys, 2);
}

pub(super) fn scene_cloud_reads_m4b(s: &mut AppState) {
    scene_cloud_reads(s);
    s.book.m4b = true;
}

/// The menu while two chapters of a book with an M4B are left out.
pub(super) fn scene_where_begun_left(s: &mut AppState) {
    scene_where_begun_m4b(s);
    deselect(s, 3..5);
}

pub(super) fn scene_cloud_reads_left(s: &mut AppState) {
    scene_cloud_reads_m4b(s);
    deselect(s, 7..9);
}

/// The selected chapters are read, and two others are not.
pub(super) fn scene_begun_left(s: &mut AppState) {
    demo_begun(s, "paused", CHAPTERS.len() - 2, (0, 0));
    s.book.m4b = true;
    deselect(s, CHAPTERS.len() - 2..CHAPTERS.len());
}

/// This computer is to read on, with two chapters deselected.
pub(super) fn scene_begun_deselected(s: &mut AppState) {
    demo_begun(s, "paused", 3, (0, 0));
    s.book.m4b = true;
    deselect(s, 3..5);
}

pub(super) fn scene_m4b_missing(s: &mut AppState) {
    demo_begun(s, "error", CHAPTERS.len(), (0, 0));
    s.book.m4b = true;
}

/// All chapters are in, some of them from the cloud.
pub(super) fn scene_cloud_done(s: &mut AppState) {
    demo_begun(s, "done", CHAPTERS.len(), (0, 0));
}

/// A book of Commercial mode with texts of their real length.
fn demo_begun(s: &mut AppState, status: &str, done: usize, seg: (u32, u32)) {
    scene_project(s, status, done, seg);
    super::speak::demo_models(s);
    s.speak.model = "zonos".into();
    s.book.m4b = false;
    cloud::demo(s);
    let chapters = &mut s.book.draft.as_mut().expect("scene_project opens one").chapters;
    for (i, chapter) in chapters.iter_mut().enumerate() {
        chapter.text = format!("{i} {}", "word ".repeat(chapter.words as usize));
    }
    s.book.book_texts = chapters.iter().map(|c| BookText { key: c.key(), text: c.text.clone() }).collect();
    let voice = role_voice(s, Role::Narrator).map(|v| v.id.clone());
    let project = s.book.project.as_mut().expect("scene_project opens one");
    project.license = Some("MVX-0427193".into());
    let settings = json!({
        "voice_id": voice, "language": "en", "model": "zonos", "speed": 1.0, "output_format": "mp3", "m4b": false,
        "voices": { "men": null, "women": null }, "cast": null, "accent": "own", "quality": "best",
    });
    s.book.settings = Some((project.id.clone(), settings));
}

/// The balance covers the first speed only.
pub(super) fn scene_where_short(s: &mut AppState) {
    scene_where_menu(s);
    let order = order(s);
    chooser::pick(s, chooser, order.as_ref(), Where::Cloud { tier: 0 });
    let offers = order.map(|order| cloud::offers(s, cloud::Kind::Book, "zonos", order.parts()));
    s.cloud.balance = offers.and_then(|offers| Some(offers.first()?.credits.into()));
    s.book.chooser.choosing = true;
}

/// A book in one file, or with character voices.
pub(super) fn scene_where_one(s: &mut AppState, characters: bool) {
    scene_where_menu(s);
    s.book.m4b = true;
    s.book.voices = if characters { 2 } else { 1 };
    let order = order(s);
    chooser::pick(s, chooser, order.as_ref(), Where::Cloud { tier: 1 });
    s.book.chooser.choosing = true;
}

/// The same draft was sent before.
pub(super) fn scene_where_again(s: &mut AppState) {
    scene_where_menu(s);
    let key = s.book.draft.as_ref().map(draft_key).unwrap_or_default();
    queue::view::demo_sent(s, key);
}

/// A chapter whose sound would be larger than the cloud can hand over.
pub(super) fn scene_where_too_long(s: &mut AppState) {
    scene_where_menu(s);
    if let Some(chapter) = s.book.draft.as_mut().and_then(|d| d.chapters.iter_mut().find(|c| c.include)) {
        chapter.title =
            "What the Captain Said to the Crew on the Morning After the Storm, and What They Answered".into();
        chapter.est_s = 20_000.0;
    }
    s.book.chooser.choosing = true;
}

pub fn scene_imported_uk(s: &mut AppState) {
    scene_imported(s);
    if let Some(v) = shell::active_voice(s).map(|v| v.id.clone()) {
        s.speak.languages.insert(v, "uk".into());
    }
}

pub fn scene_autosplit_offer(s: &mut AppState) {
    scene_base(s);
    let one = |title: &str, words: u32| DraftChapter {
        title: title.into(),
        text: String::new(),
        words,
        est_s: words as f32 / 145.0 * 60.0,
        include: true,
        key: OnceLock::new(),
        breaks: OnceLock::new(),
    };
    let parts = [1833, 1601, 1957, 1925, 1704, 2222, 1763, 1708, 1083]
        .iter()
        .enumerate()
        .map(|(i, w)| one(&format!("Частина {}", i + 1), *w))
        .collect();
    let mut file = scene_file();
    file.title = "Тіні забутих предків".into();
    file.name = "Тіні забутих предків - Михайло Коцюбинський.epub".into();
    file.language = "uk".into();
    s.book.draft = Some(Draft {
        file,
        chapters: vec![one("Тіні забутих предків", 15796)],
        auto: Some(("length".into(), parts)),
        before_split: None,
        book_id: None,
        native_voice: Default::default(),
        unsure: Default::default(),
        scene_separators: Vec::new(),
        scene_pauses: true,
        scene_separators_known: true,
    });
}

pub fn scene_autosplit_done(s: &mut AppState) {
    scene_autosplit_offer(s);
    auto_split(s);
}

pub fn scene_generating(s: &mut AppState) {
    scene_project(s, "running", 3, (37, 112));
}

pub fn scene_m4b(s: &mut AppState) {
    scene_project(s, "running", 9, (0, 0));
    s.book.m4b_making = true;
    s.book.m4b_progress = (37.0, Some(130.0));
    if let Some(r) = s.book.recent.first_mut() {
        r.status = "paused".into();
    }
}

pub fn scene_memory_wait(s: &mut AppState) {
    scene_project(s, "running", 3, (37, 112));
    waits_for_memory(s, 60.0);
}

pub fn waits_for_memory(s: &mut AppState, seconds: f32) {
    s.book.memory_wait = Some(seconds);
}

pub fn scene_paused(s: &mut AppState) {
    scene_project(s, "paused", 3, (37, 112));
}

/// Paused with another voice picked since, and the queue is paused too.
fn scene_paused_other_voice(s: &mut AppState) {
    scene_paused(s);
    if let Some(p) = s.book.project.as_mut() {
        p.voice_id = Some("sage".into());
    }
    s.queue.set_paused(true);
}

fn scene_paused_other_voices(s: &mut AppState) {
    scene_paused_other_voice(s);
    (s.book.voices, s.book.second) = (2, Role::Men);
    s.shell.voices.push(VoiceInfo { id: "sage".into(), name: "Sage".into(), ..Default::default() });
    set_role_voice(s, Role::Men, "sage");
    if let Some(p) = s.book.project.as_mut() {
        p.voices = Some([("men".to_owned(), s.shell.active_voice.clone())].into_iter().collect());
    }
}

pub fn scene_interrupted(s: &mut AppState) {
    scene_project(s, "paused", 3, (37, 112));
    if let Some(p) = s.book.project.as_mut() {
        p.interrupted = true;
    }
}

pub fn scene_finished(s: &mut AppState) {
    scene_project(s, "done", CHAPTERS.len(), (0, 0));
    s.book.played = s.book.project.as_ref().map(|p| (p.id.clone(), 1, PathBuf::from("/tmp/books/02.wav")));
    playbar::scene_now(
        s,
        "/tmp/books/02.wav",
        CHAPTERS[1].0,
        chapter_caption(1),
        playbar::Source::Speak,
        playbar::Status::Playing,
        312.0,
        2031.0,
    );
}

fn scene_finished_other_voice(s: &mut AppState) {
    scene_project(s, "done", CHAPTERS.len(), (0, 0));
    if let Some(p) = s.book.project.as_mut() {
        p.voice_id = Some("sage".into());
    }
}

pub fn scene_linked(s: &mut AppState) {
    scene_imported(s);
    for (i, c) in s.book.draft.as_mut().unwrap().chapters.iter_mut().enumerate() {
        c.text = format!("Chapter {i}.");
    }
    s.book.draft.as_mut().unwrap().book_id = Some("moby".into());
    s.book.book_texts = scene_texts(1..4);
    let row = |i: u32, status: &str| BookChapterRow {
        index: i,
        title: CHAPTERS[i as usize + 1].0.into(),
        status: status.into(),
        audio_s: 900.0,
        segment: 12,
        segments: 40,
        ..Default::default()
    };
    s.book.project = Some(BookSummary {
        id: "moby".into(),
        title: "Moby-Dick".into(),
        status: "running".into(),
        folder: Some(PathBuf::from("/tmp/books/Moby-Dick")),
        chapters: 3,
        chapters_done: 1,
        chapter_list: vec![row(0, "done"), row(1, "partial"), row(2, "waiting")],
        totals: protocol::BookTotals { audio_s: 900.0, percent: 45.0, ..Default::default() },
        ..Default::default()
    });
}

fn deselect(s: &mut AppState, chapters: std::ops::Range<usize>) {
    let draft = s.book.draft.as_mut().expect("a book is open");
    draft.chapters[chapters].iter_mut().for_each(|c| c.include = false);
}

/// The selected chapters are read, and two others are not.
fn scene_left_out(s: &mut AppState) {
    scene_project(s, "paused", CHAPTERS.len() - 2, (0, 0));
    deselect(s, CHAPTERS.len() - 2..CHAPTERS.len());
}

/// Ten chapters, of which the first three are read now. They come out longer than estimated.
pub fn scene_three_of_ten(s: &mut AppState) {
    scene_project(s, "running", 2, (37, 112));
    let (Some(d), Some(b)) = (s.book.draft.as_mut(), s.book.project.as_mut()) else { return };
    while d.chapters.len() < 10 {
        let n = d.chapters.len();
        let title = format!("Chapter {n}. {}", ["Nantucket", "Chowder"][n % 2]);
        let text = format!("Chapter {n}.");
        d.chapters.push(DraftChapter { title: title.clone(), text: text.clone(), ..d.chapters[n - 1].clone() });
        d.chapters[n].key = OnceLock::new();
        d.chapters[n].breaks = OnceLock::new();
        s.book.book_texts.push(BookText { key: text_key(&text), text });
        b.chapter_list.push(BookChapterRow { index: n as u32, title, status: "waiting".into(), ..Default::default() });
    }
    d.chapters.truncate(10);
    d.chapters[3..].iter_mut().for_each(|c| c.include = false);
    b.chapter_list[3..].iter_mut().for_each(|c| c.skipped = true);
    b.chapter_list.iter_mut().for_each(|c| c.audio_s *= 1.3);
    let audio = b.chapter_list.iter().map(|c| c.audio_s).sum::<f32>();
    let est = d.chapters[..3].iter().map(|c| c.est_s * 1.3).sum::<f32>();
    (b.chapters, b.totals.percent) = (3, 100.0 * audio / est);
    (b.totals.audio_s, b.totals.est_audio_s, b.totals.eta_s) = (audio, Some(est), Some((est - audio) / 3.4));
}

/// The third of ten chapters is read now, the two before it were read another time and are deselected.
pub fn scene_next_of_ten(s: &mut AppState) {
    scene_three_of_ten(s);
    deselect(s, 0..2);
    let (Some(d), Some(b)) = (s.book.draft.as_ref(), s.book.project.as_mut()) else { return };
    let (audio, est) = (b.chapter_list[2].audio_s, d.chapters[2].est_s * 1.3);
    b.reading = Some(protocol::BookReading {
        indexes: vec![2],
        chapters: 1,
        chapters_done: 0,
        place: 1,
        totals: protocol::BookTotals {
            percent: 100.0 * audio / est,
            audio_s: audio,
            est_audio_s: Some(est),
            eta_s: Some((est - audio) / 3.4),
            ..b.totals.clone()
        },
    });
}

impl BookState {
    /// The book on show is one for sale; its audio so far and its speed.
    pub(super) fn licensed_demo(&mut self) -> (f32, f32) {
        let label = Some(mimvox_license::label(427193));
        self.recent.iter_mut().for_each(|b| b.license.clone_from(&label));
        let b = self.project.as_mut().expect("a book is open");
        b.license = label;
        (b.now().totals.audio_s, b.totals.speed.unwrap_or_default())
    }
}

/// The book is read on with two chapters deselected.
fn scene_deselected(s: &mut AppState) {
    scene_project(s, "paused", 3, (0, 0));
    deselect(s, 3..5);
}

fn scene_m4b_left(s: &mut AppState) {
    scene_project(s, "error", CHAPTERS.len(), (0, 0));
}

/// A read Commercial book whose M4B its narrator, or its men's voice, may not make.
pub fn scene_personal_voice(s: &mut AppState, is_role: bool) {
    scene_project(s, "paused", CHAPTERS.len(), (0, 0));
    license::demo(s, true, true);
    let b = s.book.project.as_mut().expect("a book is open");
    b.license = Some(mimvox_license::label(427193));
    let own = Some(s.shell.voices[0].id.clone());
    s.shell.active_voice.clone_from(&own);
    let mut personal = s.shell.voices[0].clone();
    (personal.id, personal.not_commercial) = ("personal".into(), true);
    s.shell.voices.push(personal);
    let refused = Some("personal".to_owned());
    b.voice_id = if is_role { own } else { refused.clone() };
    b.voices = is_role.then(|| [("men".to_owned(), refused)].into());
}

/// The draft waits in the queue; with `false` it can be added, as another book is read.
fn scene_queue(s: &mut AppState, waits: bool) {
    scene_generating(s);
    let (project, recent) = (s.book.project.take(), std::mem::take(&mut s.book.recent));
    scene_imported(s);
    let d = s.book.draft.as_mut().expect("draft");
    (d.file.path, d.file.name) = ("/home/me/Books/Emma.epub".into(), "Emma.epub".into());
    d.file.title = "Emma".into();
    (s.book.project, s.book.recent) = (project, recent);
    if waits {
        turn::add(s, Step::Start, json!({}), Some(json!([])), 0.0);
        s.shell.toasts.clear();
    }
}

pub fn scene_empty(s: &mut AppState) {
    scene_base(s);
}

pub fn scene_three_voices(s: &mut AppState) {
    scene_imported(s);
    s.shell.components = None;
    s.book.voices = 3;
    s.book.cast_mode = CastMode::Careful;
}

pub fn scene_cast_found(s: &mut AppState) {
    scene_three_voices(s);
    let who = |name: &str, gender: &str, lines: u32| crate::engine::protocol::CastCharacter {
        name: name.into(),
        gender: gender.into(),
        lines,
    };
    if let Some(d) = s.book.draft.as_ref() {
        s.book.cast.searched = d.chapters.iter().map(chapter_fingerprint).collect();
    }
    s.book.cast.found = Some(BookCast {
        key: "k".into(),
        characters: vec![who("Queequeg", "m", 212), who("Captain Peleg", "m", 148), who("Mrs. Hussey", "f", 31)],
        lines: Some(crate::engine::protocol::CastLines { men: 1402, women: 68, narrator: 40 }),
        ..Default::default()
    });
    for role in [Role::Narrator, Role::Men, Role::Women] {
        let id = format!("moby-dick-{}", role.id());
        s.shell.voices.push(VoiceInfo {
            id: id.clone(),
            name: format!("Moby-Dick · {}", role.id()),
            language: "en".into(),
            book: Some("Moby-Dick".into()),
            book_role: Some(role.id().into()),
            ..Default::default()
        });
        set_role_voice(s, role, &id);
    }
}

fn scene_gender_menu(s: &mut AppState) {
    scene_cast_found(s);
    s.book.gender_menu = Some(Role::Men);
}

fn scene_odd_genders(s: &mut AppState) {
    scene_cast_found(s);
    s.book.cast.genders = vec![(Role::Men, "female".into()), (Role::Women, "male".into())];
}

/// A chapter of the book being read waits to be read again.
fn scene_again_waits(s: &mut AppState) {
    scene_generating(s);
    turn::demo_running(s);
    reread(s, Some(vec![0]));
    s.shell.toasts.clear();
}

/// Every second chapter of a book that is being read waits to be read again.
fn scene_many_again(s: &mut AppState) {
    scene_generating(s);
    let (Some(d), Some(b)) = (s.book.draft.as_mut(), s.book.project.as_mut()) else { return };
    let (chapter, row) = (d.chapters[1].clone(), b.chapter_list[1].clone());
    (d.chapters, b.chapter_list) = (Vec::new(), Vec::new());
    for i in 0..41 {
        let (title, text) = (format!("Chapter {}", i + 1), format!("Chapter {i}."));
        d.chapters.push(DraftChapter {
            title: title.clone(),
            text,
            key: OnceLock::new(),
            breaks: OnceLock::new(),
            ..chapter.clone()
        });
        let status = if i < 40 { "done" } else { "partial" };
        b.chapter_list.push(BookChapterRow { index: i, title, status: status.into(), ..row.clone() });
    }
    (b.chapters, b.chapters_done, b.current) = (41, 40, 40);
    s.book.book_texts = d.chapters.iter().map(|c| BookText { key: c.key(), text: c.text.clone() }).collect();
    turn::demo_running(s);
    (0..20).for_each(|i| reread(s, Some(vec![2 * i])));
    s.shell.toasts.clear();
}

/// The search for speakers and the voice of a role wait behind a training.
fn scene_voices_wait(s: &mut AppState) {
    super::train::scene_running(s);
    scene_cast_found(s);
    s.screen = Screen::Speak;
    side_jobs(s);
    s.shell.toasts.clear();
}

/// The men's voice waits, a woman's one, while the gender of the women's voice is chosen.
fn scene_gender_waits(s: &mut AppState) {
    super::train::scene_running(s);
    scene_cast_found(s);
    s.screen = Screen::Speak;
    s.book.cast.genders = vec![(Role::Men, "female".into())];
    samples::add(s, Role::Men);
    s.book.gender_menu = Some(Role::Women);
    s.shell.toasts.clear();
}

pub(super) fn side_jobs(s: &mut AppState) {
    search::add(s, true);
    samples::add(s, Role::Men);
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("book_gender_menu", scene_gender_menu),
        ("book_gender_waits", scene_gender_waits),
        ("book_odd_genders", scene_odd_genders),
        ("book_three_voices", scene_three_voices),
        ("book_cast_found", scene_cast_found),
        ("book_autosplit_offer", scene_autosplit_offer),
        ("book_autosplit_done", scene_autosplit_done),
        ("book_empty", scene_empty),
        ("book_imported", scene_imported),
        ("book_imported_uk", scene_imported_uk),
        ("book_generating", scene_generating),
        ("book_memory_wait", scene_memory_wait),
        ("book_m4b", scene_m4b),
        ("book_paused", scene_paused),
        ("book_paused_other_voice", scene_paused_other_voice),
        ("book_paused_other_voices", scene_paused_other_voices),
        ("book_interrupted", scene_interrupted),
        ("book_finished", scene_finished),
        ("book_finished_other_voice", scene_finished_other_voice),
        ("book_linked", scene_linked),
        ("book_three_of_ten", scene_three_of_ten),
        ("book_next_of_ten", scene_next_of_ten),
        ("book_left_out", scene_left_out),
        ("book_deselected", scene_deselected),
        ("book_m4b_left", scene_m4b_left),
        ("book_in_queue", |s| scene_queue(s, true)),
        ("book_add_to_queue", |s| scene_queue(s, false)),
        ("book_again_waits", scene_again_waits),
        ("book_many_again", scene_many_again),
        ("book_voices_wait", scene_voices_wait),
        ("book_unsure", super::unsure::scene),
        ("book_unsure_checking", super::unsure::scene_checking),
    ]
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "a file",
        ask: |s| s.book.importing = Some((7, Purpose::Book)),
        asks: |s| s.book.importing.is_some(),
        waits: Some("modules.busy_opening"),
    },
    shell::Asked {
        what: "a book's texts",
        ask: |s| s.book.text_req = Some((7, PathBuf::new(), FromBook::Copy)),
        asks: |s| s.book.text_req.is_some(),
        waits: Some("modules.busy_opening"),
    },
    shell::Asked {
        what: "a new book",
        ask: |s| s.book.start_req = Some(7),
        asks: |s| s.book.start_req.is_some(),
        waits: Some("modules.busy_book"),
    },
    shell::Asked {
        what: "a paused book",
        ask: |s| s.book.resume_req = Some(7),
        asks: |s| s.book.resume_req.is_some(),
        waits: Some("modules.busy_book"),
    },
    shell::Asked {
        what: "chapters read again",
        ask: |s| s.book.reread_req = Some(7),
        asks: |s| s.book.reread_req.is_some(),
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "more chapters",
        ask: |s| s.book.add_req = Some(7),
        asks: |s| s.book.add_req.is_some(),
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "a book forgotten",
        ask: |s| shell::recorded(s, |s| forget_book(s, "b")),
        asks: saving,
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "a paused book canceled",
        ask: |s| {
            s.book.project = Some(BookSummary { id: "b".into(), status: "paused".into(), ..Default::default() });
            shell::recorded(s, |s| stop(s, "cancel"));
        },
        asks: saving,
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "a book's settings",
        ask: |s| {
            let draft = json!({ "file": {}, "chapters": [], "auto": null, "before_split": null, "book_id": "b" });
            s.book.draft = Some(serde_json::from_value(draft).unwrap());
            s.book.project = Some(BookSummary { id: "b".into(), ..Default::default() });
            shell::recorded(s, send_settings);
        },
        asks: saving,
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "the speakers",
        ask: |s| s.book.search.req = Some(7),
        asks: |s| s.book.search.on(),
        waits: Some("modules.busy_finding"),
    },
    shell::Asked {
        what: "a role's take",
        ask: |s| s.book.sampling = Some(samples::Run::demo(7)),
        asks: |s| s.book.sampling.is_some(),
        waits: Some("modules.busy_role"),
    },
    shell::Asked {
        what: "a role's voice",
        ask: |s| s.book.cast.imports.push((7, Role::Men)),
        asks: |s| !s.book.cast.imports.is_empty(),
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "a take added to the voices",
        ask: |s| s.book.adopting.push(samples::Adopting::demo(7)),
        asks: |s| !s.book.adopting.is_empty(),
        waits: Some("modules.busy_saving"),
    },
    shell::Asked {
        what: "the searched chapters",
        ask: |s| s.book.cast.status_req = Some(7),
        asks: |s| s.book.cast.status_req.is_some(),
        waits: None,
    },
    shell::Asked { what: "a book", ask: |s| s.book.get_req = Some(7), asks: |s| s.book.get_req.is_some(), waits: None },
    shell::Asked {
        what: "the books",
        ask: |s| s.book.list_req = Some(7),
        asks: |s| s.book.list_req.is_some(),
        waits: None,
    },
    shell::Asked {
        what: "a chapter to play",
        ask: |s| s.book.play_req = Some((7, 0)),
        asks: |s| s.book.play_req.is_some(),
        waits: None,
    },
    shell::Asked {
        what: "the draft's book",
        ask: |s| s.book.link_req = Some(7),
        asks: |s| s.book.link_req.is_some(),
        waits: None,
    },
];

#[cfg(test)]
mod draft_tests {
    use super::*;

    #[test]
    fn a_holos_speed_leaves_an_omnivoice_book_to_the_guess() {
        let mut s = AppState::default();
        s.onboarding.device = Some(super::super::onboarding::DeviceInfo {
            backend: Some("cuda".into()),
            name: Some("NVIDIA GeForce RTX 4070".into()),
            vram_gb: Some(12.0),
            version: None,
            vendor: Some("nvidia".into()),
            cpu_fallback: Vec::new(),
        });
        s.book.rates.insert("book holos Best  uk 1".into(), 0.019);
        let Some(crate::ui::speed::Rate::Guess { lo, hi }) = make_rate(&s, Job::Book) else { panic!() };
        assert!(lo * 57_900.0 > 3600.0 && hi < 0.5, "{lo} {hi}");
    }

    #[test]
    fn a_speed_holds_only_for_its_own_preset() {
        let mut s = AppState::default();
        let best = preset(&s, Job::Book);
        note_speed(&mut s, best.clone(), 0.02);
        assert_eq!(make_rate(&s, Job::Book), Some(crate::ui::speed::Rate::Measured(0.02)));
        s.speak.quality = protocol::Quality::Fast;
        assert_ne!(preset(&s, Job::Book), best);
        assert!(!matches!(make_rate(&s, Job::Book), Some(crate::ui::speed::Rate::Measured(_))));
        s.speak.quality = protocol::Quality::Best;
        s.book.voices = 3;
        assert_ne!(preset(&s, Job::Book), best);
        assert_ne!(preset(&s, Job::Speak), best);
    }

    #[test]
    fn a_rate_reads_the_model_and_the_quality_that_preset_writes() {
        let device = super::super::onboarding::DeviceInfo {
            backend: Some("cuda".into()),
            name: Some("NVIDIA GeForce RTX 4070".into()),
            vram_gb: Some(12.0),
            version: None,
            vendor: Some("nvidia".into()),
            cpu_fallback: Vec::new(),
        };
        let mut s = AppState::default();
        super::super::speak::scene_models(&mut s);
        s.onboarding.device = Some(device.clone());
        for (quality, fast) in [(protocol::Quality::Best, false), (protocol::Quality::Fast, true)] {
            let guess = crate::ui::speed::guess(&device, fast);
            assert!(guess.is_some());
            s.speak.quality = quality;
            for (model, rate) in [("auto", guess), ("omnivoice", guess), ("zonos", None), ("voxcpm", None)] {
                s.speak.model = model.into();
                for job in [Job::Speak, Job::Book] {
                    let preset = preset(&s, job);
                    assert_eq!(rate_of(&s, &preset), rate, "{preset}");
                }
            }
        }
        assert_ne!(crate::ui::speed::guess(&device, true), crate::ui::speed::guess(&device, false));
    }

    fn sample() -> Draft {
        let one = |t: &str, text: &str| DraftChapter {
            title: t.into(),
            text: text.into(),
            words: 2,
            est_s: 1.0,
            include: true,
            key: OnceLock::new(),
            breaks: OnceLock::new(),
        };
        let mut file = scene_file();
        file.title = "Тіні забутих предків".into();
        Draft {
            file,
            chapters: vec![one("Частина 1", "Іван був"), one("Частина 2", "дев'ятнадцятою дитиною")],
            auto: Some(("length".into(), vec![one("1", "a")])),
            before_split: Some(vec![one("Тіні", "Іван був дев'ятнадцятою")]),
            book_id: None,
            native_voice: Default::default(),
            unsure: Default::default(),
            scene_separators: Vec::new(),
            scene_pauses: true,
            scene_separators_known: true,
        }
    }

    #[test]
    fn closing_a_draft_does_not_end_its_speaker_search() {
        let mut s = AppState::default();
        scene_imported(&mut s);
        s.shell.asked = Some(Vec::new());
        search::add(&mut s, false);
        let id = s.book.search.req.unwrap();
        close(&mut s);
        shell::engine_says(&mut s, &EngineMsg::Response { id, result: Ok(json!({"job":"j","key":"k"})) });
        let (guard, released) = std::sync::mpsc::channel();
        s.shell.work.update(true, || guard);
        assert_eq!(released.try_recv(), Err(std::sync::mpsc::TryRecvError::Empty));
        shell::engine_says(
            &mut s,
            &EngineMsg::Event(protocol::Event {
                event: "book.cast_error".into(),
                job: Some("j".into()),
                data: json!({"code":"cancelled","key":"k"}),
            }),
        );
        s.shell.work.update(true, || panic!("cancelled"));
        assert_eq!(released.try_recv(), Err(std::sync::mpsc::TryRecvError::Disconnected));
    }

    #[test]
    fn a_draft_survives_a_restart_whole() {
        let d = sample();
        let back: Draft = serde_json::from_slice(&serde_json::to_vec(&d).unwrap()).unwrap();
        assert_eq!(fingerprint(&back), fingerprint(&d));
        assert_eq!(back.file.title, "Тіні забутих предків");
        assert_eq!(back.chapters[1].text, "дев'ятнадцятою дитиною");
        assert!(back.before_split.is_some() && back.auto.is_some());
    }

    #[test]
    fn every_edit_changes_the_fingerprint() {
        let d = sample();
        let mut renamed = d.clone();
        renamed.chapters[0].title = "Пролог".into();
        let mut deselected = d.clone();
        deselected.chapters[1].include = false;
        let mut joined = d.clone();
        let second = joined.chapters.remove(1);
        joined.chapters[0].text += &second.text;
        let mut sep = d.clone();
        sep.scene_separators.push("oOo".into());
        let mut paused = d.clone();
        paused.scene_pauses = false;
        for other in [renamed, deselected, joined, sep, paused] {
            assert_ne!(fingerprint(&other), fingerprint(&d));
        }
    }
}

#[cfg(test)]
mod commercial_tests {
    use super::*;
    use crate::ui::license::scenes;

    fn scene(name: &str) -> AppState {
        let mut s = AppState::default();
        scenes().iter().find(|(known, _)| *known == name).expect(name).1(&mut s);
        s.shell.asked = Some(Vec::new());
        s
    }

    fn asked(s: &AppState) -> Vec<(String, Value)> {
        s.shell.asked.clone().unwrap()
    }

    fn answer(s: &mut AppState, book: Value) {
        let id = asked(s).len() as u64;
        on_engine(s, &EngineMsg::Response { id, result: Ok(book) });
    }

    fn personal_book(s: &AppState) -> Value {
        let mut book = serde_json::to_value(linked(s).unwrap()).unwrap();
        book["language"] = json!("uk");
        book["voices"] = json!({ "men": "pro", "women": "me" });
        book["settings"] = json!({
            "model": "omnivoice", "quality": "fast", "speed": 1.2, "voice_match": 0.5, "expressiveness": 0.3,
            "output_format": "flac", "m4b": false, "read_titles": false,
        });
        book["chapter_list"] = json!([
            { "index": 0, "title": "One", "words": 2, "status": "done", "text": "Перший розділ" },
            { "index": 1, "title": "Two", "words": 2, "status": "waiting", "text": "Другий розділ" },
        ]);
        book
    }

    #[test]
    fn a_commercial_copy_keeps_the_text_and_drops_omnivoice() {
        let mut s = scene("license-grayed-books");
        s.speak.model = "zonos".into();
        s.shell.voices[1].not_commercial = true;
        let (id, book) = (linked(&s).unwrap().id.clone(), personal_book(&s));
        commercial_copy(&mut s);
        assert_eq!(asked(&s), [("book.get".to_owned(), json!({ "id": id, "text": true }))]);
        answer(&mut s, book);
        let d = s.book.draft.as_ref().unwrap();
        let texts: Vec<_> = d.chapters.iter().map(|c| (c.title.as_str(), c.text.as_str(), c.include)).collect();
        assert_eq!(texts, [("One", "Перший розділ", true), ("Two", "Другий розділ", true)]);
        assert_eq!((d.file.title.as_str(), d.file.language.as_str(), &d.book_id), ("Moby-Dick", "uk", &None));
        assert_eq!(super::super::speak::model(&s), "auto");
        assert_eq!((s.speak.quality, s.speak.speed, s.speak.voice_match), (protocol::Quality::Fast, 1.2, 0.5));
        assert_eq!((s.book.m4b, s.book.read_titles, s.book.expressiveness, s.book.voices), (false, false, 0.3, 3));
        assert_eq!(role_voice(&s, Role::Men).map(|v| v.id.as_str()), Some("pro"), "shown grayed, not swapped");
        assert!(role_grayed(&s, Role::Men).is_some() && role_grayed(&s, Role::Women).is_none());
        assert_eq!(start_blocker(&s), Some(t("license.choose_voice")));
        assert!(s.book.recent.iter().any(|b| b.id == id), "the Personal book stays");
        assert!(same_file_book(&s).is_none(), "the copy is a book of its own");
    }

    /// The titles of a Commercial copy whose book has these chapters, each with its place; its M4B plays the last first.
    fn copied(chapters: &[(u32, Option<u32>)], list: &[u32]) -> String {
        let mut s = scene("license-grayed-books");
        let text = |n: u32| format!("The words of {n}.");
        let d = s.book.draft.as_mut().unwrap();
        d.chapters = list
            .iter()
            .map(|n| DraftChapter {
                text: text(*n),
                key: OnceLock::new(),
                breaks: OnceLock::new(),
                ..d.chapters[0].clone()
            })
            .collect();
        let mut book = personal_book(&s);
        let row = |(at, (n, place)): (usize, &(u32, Option<u32>))| json!({ "index": at, "title": n.to_string(), "text": text(*n), "number": place, "plays": chapters.len() - at });
        book["chapter_list"] = chapters.iter().enumerate().map(row).collect();
        commercial_copy(&mut s);
        answer(&mut s, book);
        s.book.draft.as_ref().unwrap().chapters.iter().map(|c| c.title.as_str()).collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn the_commercial_copy_of_an_old_book_has_the_documents_order() {
        let old = [(3, None), (5, None), (1, Some(1)), (2, Some(2)), (4, Some(4)), (6, Some(6))];
        assert_eq!(copied(&old, &[1, 2, 3, 4, 5, 6, 7]), "1 2 3 4 5 6");
        let as_joined = "6 4 2 1 5 3";
        assert_eq!(copied(&old, &[1, 2, 4, 5, 6]), as_joined, "one is not in the list");
        assert_eq!(copied(&old, &[7, 1, 2, 3, 4, 5, 6]), as_joined, "the list is not the one it was read from");
        assert_eq!(copied(&old, &[1, 2, 3, 4, 5, 6, 3]), as_joined, "one is in it twice");
        let twins = [(1, None), (3, None), (3, None), (2, Some(3))];
        assert_eq!(copied(&twins, &[1, 3, 2, 3]), "1 3 2 3", "two have one text");
        let numbered = [(1, Some(1)), (2, Some(2)), (3, Some(3))];
        assert_eq!(copied(&numbered, &[1, 2, 3]), "3 2 1", "it has places");
    }

    #[test]
    fn a_commercial_copy_has_the_order_of_the_m4b() {
        for (plays, titles) in [([2, 3, 1], ["Three", "One", "Two"]), ([1, 2, 3], ["One", "Two", "Three"])] {
            let mut s = scene("license-grayed-books");
            let mut book = personal_book(&s);
            let row =
                |at: usize, title: &str| json!({ "index": at, "title": title, "text": title, "plays": plays[at] });
            book["chapter_list"] = json!([row(0, "One"), row(1, "Two"), row(2, "Three")]);
            commercial_copy(&mut s);
            answer(&mut s, book);
            let of_copy = s.book.draft.as_ref().unwrap().chapters.iter().map(|c| c.title.as_str());
            assert_eq!(of_copy.collect::<Vec<_>>(), titles);
        }
    }

    #[test]
    fn a_commercial_copy_is_read_with_the_same_accent() {
        for (accent, native) in [("native-us", true), ("own", false)] {
            let mut s = scene("license-grayed-books");
            let mut book = personal_book(&s);
            (book["language"], book["voices"]) = (json!("en"), Value::Null);
            book["voice_id"] = json!(s.shell.active_voice);
            let was = &mut book["settings"];
            (was["language"], was["accent"], was["native_voice"]) = (json!("en"), json!(accent), json!("male"));
            for v in &mut s.shell.voices {
                (v.trained, v.language, v.reference_language) = (true, "uk".into(), Some("uk".into()));
                v.references.clear();
            }
            s.shell.zero_shot_vc = true;
            s.speak.native_accent = !native;
            commercial_copy(&mut s);
            answer(&mut s, book);
            assert_eq!(s.speak.native_accent, native, "{accent}");
            start(&mut s);
            let (method, sent) = asked(&s).pop().unwrap();
            assert_eq!(method, "book.start", "{:?}", start_blocker(&s));
            let wanted = if native { json!(["native-us", "male"]) } else { json!([null, null]) };
            assert_eq!(json!([sent["accent"], sent["native_voice"]]), wanted, "{accent}");
        }
    }

    #[test]
    fn a_ukrainian_copy_leaves_the_accent_of_english_alone() {
        let mut s = scene("license-grayed-books");
        let mut book = personal_book(&s);
        (book["settings"]["language"], book["settings"]["accent"]) = (json!("uk"), json!("own"));
        s.speak.native_accent = true;
        commercial_copy(&mut s);
        answer(&mut s, book);
        assert!(s.speak.native_accent);
    }

    #[test]
    fn the_copy_made_before_is_opened_again() {
        let mut s = scene("license-grayed-books");
        let id = linked(&s).unwrap().id.clone();
        let source = copy_path(&s.book.draft.as_ref().unwrap().file.path, &id);
        assert_eq!(copied_from(&source).as_deref(), Some(Path::new("/home/me/Books/Moby-Dick.epub")));
        assert_eq!(copy_path(&source, "x"), copy_path(Path::new("/home/me/Books/Moby-Dick.epub"), "x"));
        s.book.recent.push(BookSummary {
            id: "copy".into(),
            title: "Moby-Dick".into(),
            source: source.to_str().map(str::to_owned),
            license: license::label(&s),
            ..Default::default()
        });
        commercial_copy(&mut s);
        assert_eq!(asked(&s).last().unwrap().1["id"], "copy");
        let book = json!({ "id": "copy", "title": "Moby-Dick", "licence": license::label(&s), "chapter_list": [
            { "index": 0, "title": "One", "words": 1, "status": "done", "text": "One." },
        ]});
        answer(&mut s, book);
        assert_eq!(s.book.draft.as_ref().unwrap().book_id.as_deref(), Some("copy"));
    }

    #[test]
    fn a_read_book_with_a_personal_voice_is_read_again_with_the_picked_one() {
        let mut s = scene("license-grayed-books");
        let mut book = personal_book(&s);
        (book["licence"], book["status"], book["voices"]) = (json!("MVX-0427193"), json!("paused"), Value::Null);
        book["voice_id"] = json!("pro");
        book["chapter_list"].as_array_mut().unwrap().truncate(1);
        let d = s.book.draft.as_mut().unwrap();
        d.chapters.truncate(1);
        s.book.book_texts = vec![BookText { key: d.chapters[0].key(), text: d.chapters[0].text.clone() }];
        s.book.project = Some(serde_json::from_value(book).unwrap());
        (s.book.voices, s.book.m4b) = (1, true);
        assert!(lacks_only_m4b(&s));
        s.shell.voices.iter_mut().for_each(|v| v.not_commercial = v.id == "pro");
        for picked in ["pro", "me"] {
            s.shell.active_voice = Some(picked.into());
            assert_eq!(read_blocker(&s), Some(t("book.m4b_personal_voice")), "{picked}: it did not read the book");
        }
        reread(&mut s, Some(vec![0]));
        let (method, sent) = asked(&s).pop().unwrap();
        assert_eq!((method.as_str(), &sent["voice_id"], &sent["chapters"]), ("book.reread", &json!("me"), &json!([0])));
        s.book.project.as_mut().unwrap().voice_id = Some("me".into());
        assert_eq!(read_blocker(&s), None);
    }

    #[test]
    fn a_read_book_with_a_personal_role_voice_asks_for_that_voice_first() {
        let mut s = scene("license-read-personal-role");
        let role = |name| tf("book.m4b_personal_role", &[("role", &t(name)), ("three", &t("book.voices_three"))]);
        let sent = |s: &mut AppState| {
            reread(s, Some(vec![0]));
            s.queue.items.last().expect("to be read again").params.clone()
        };
        assert_eq!(read_blocker(&scene("license-read-personal-voice")), Some(t("book.m4b_personal_voice")));
        for name in ["license-read-personal-voice", "license-read-personal-role"] {
            let (s, hint) = (scene(name), read_blocker(&scene(name)));
            assert!(turn::tests::screen(s).0.iter().any(|e| e.text == hint), "{name}");
        }
        assert!(lacks_only_m4b(&s) && s.book.voices == 1);
        assert_eq!(read_blocker(&s), Some(role("book.role_men")));
        assert_eq!(sent(&mut s)["voices"], Value::Null, "the men's voice stays");

        let mut s = scene("license-read-personal-role");
        s.book.project.as_mut().unwrap().voices = Some([("women".to_owned(), Some("personal".to_owned()))].into());
        assert_eq!(read_blocker(&s), Some(role("book.role_women")));
        let own = s.shell.active_voice.clone().unwrap();
        for role in [Role::Men, Role::Women] {
            set_role_voice(&mut s, role, &own);
        }
        for (voices, women) in [(2, Value::Null), (3, json!(own))] {
            s.book.voices = voices;
            s.queue = Default::default();
            assert_eq!(read_blocker(&s), Some(t("book.m4b_personal_voice")), "{voices}");
            assert_eq!(sent(&mut s)["voices"], json!({ "men": own, "women": women }), "{voices}");
        }
    }

    #[test]
    fn a_book_of_the_other_mode_does_not_go_on() {
        for (name, shown, hidden) in [
            ("license-grayed-books", "book-commercial-copy", "book-turn-on-commercial"),
            ("license-commercial-book", "book-turn-on-commercial", "book-commercial-copy"),
        ] {
            let mut s = scene(name);
            assert!(read_blocker(&s).is_some(), "{name}");
            read_book(&mut s);
            let book = s.book.project.as_mut().unwrap();
            book.chapter_list[0].path = Some(concat!(env!("CARGO_MANIFEST_DIR"), "/Cargo.toml").into());
            assert!(asked(&s).iter().all(|(method, _)| !method.starts_with("book.")), "{name}: {:?}", asked(&s));
            let text =
                rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let env = rune::runtime::Env::new(true, 1.0);
            let mut rt = rune::runtime::Runtime::with_text(s, crate::ui::view, (1320.0, 2000.0), env, text);
            rt.frame(0.0);
            let all = rt.elements();
            let has = |key: &str| all.iter().any(|e| e.key.as_deref() == Some(key));
            assert!(has(shown) && !has(hidden), "{name}");
            assert!(has("book-play0") && has("book-open-folder") && !has("book-redo0"), "{name}");
            assert!(all.iter().any(|e| e.key.as_deref().is_some_and(|key| key.starts_with("book-forget-"))), "{name}");
            let badge = all.iter().any(|e| e.text.as_deref() == Some(&t("license.made_commercial")));
            assert_eq!(badge, name == "license-commercial-book");
        }
    }

    #[test]
    fn a_role_asks_where_its_voice_comes_from() {
        let mut s = scene("license-grayed-books");
        s.shell.voices[1].origin_unknown = true;
        set_role_voice(&mut s, Role::Narrator, "pro");
        assert!(asks_origin(&mut s));
        assert!(asked(&s).is_empty());
        s.shell.voices[1].origin_unknown = false;
        assert!(!asks_origin(&mut s));
    }

    #[test]
    fn a_book_voice_is_designed_with_a_model_of_the_mode() {
        let mut s = scene("license-grayed-books");
        assert_eq!(role_designer(&s, &book_language(&s)).as_deref(), Some("voxcpm"));
        s.shell.speech_models.retain(|m| !matches!(m.id.as_str(), "voxcpm" | "qwen"));
        assert_eq!(
            (role_designer(&s, &book_language(&s)), generate_blocker(&s)),
            (None, Some(t("book.gen_no_designer")))
        );
        let says = |s: AppState| {
            let text =
                rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
            let env = rune::runtime::Env::new(true, 1.0);
            let mut rt = rune::runtime::Runtime::with_text(s, crate::ui::view, (1320.0, 2000.0), env, text);
            rt.frame(0.0);
            let all = rt.elements();
            let button = all.iter().find(|e| e.key.as_deref() == Some("book-role-gen-narrator")).unwrap();
            assert_eq!((button.focusable, &button.help), (false, &Some(t("book.gen_no_designer"))));
            all.iter().any(|e| e.text.as_deref() == Some(&t("book.gen_no_designer")))
        };
        set_role_voice(&mut s, Role::Narrator, "pro");
        assert!(role_voice(&s, Role::Narrator).is_some() && role_grayed(&s, Role::Narrator).is_none());
        assert!(!says(s), "a voice is picked");
        let mut s = scene("license-grayed-books");
        s.shell.speech_models.retain(|m| !matches!(m.id.as_str(), "voxcpm" | "qwen"));
        s.shell.voices.clear();
        assert!(says(s));
        let s = scene("license-commercial-book");
        assert_eq!(role_designer(&s, &book_language(&s)).as_deref(), Some("omnivoice"), "Personal mode is as before");
    }
}

#[cfg(test)]
mod play_next_tests {
    use super::*;

    fn ended(index: u32) -> AppState {
        let mut s = AppState::default();
        scene_project(&mut s, "running", 3, (37, 112));
        let id = s.book.project.as_ref().unwrap().id.clone();
        s.book.played = Some((id, index, PathBuf::from("/tmp/c.wav")));
        playbar::scene_now(
            &mut s,
            "/tmp/c.wav",
            "Chapter",
            chapter_caption(index),
            playbar::Source::Speak,
            playbar::Status::Ended,
            60.0,
            60.0,
        );
        s
    }

    #[test]
    fn goes_on_to_a_made_chapter() {
        assert_eq!(next_chapter_to_play(&ended(1)), Some(2));
    }

    #[test]
    fn stops_before_a_chapter_not_made_yet() {
        assert_eq!(next_chapter_to_play(&ended(2)), None);
    }

    #[test]
    fn stops_when_looping_or_another_track_plays() {
        let mut s = ended(0);
        s.playbar.looped = true;
        assert_eq!(next_chapter_to_play(&s), None);
        let mut s = ended(0);
        s.book.played = Some(("other-book".into(), 0, PathBuf::from("/tmp/c.wav")));
        assert_eq!(next_chapter_to_play(&s), None);
    }
}

#[cfg(test)]
mod voice_tests {
    use super::*;
    use crate::ui::shell::VoiceInfo;

    fn book(id: &str, voice: &str, status: &str) -> BookSummary {
        BookSummary {
            id: id.into(),
            title: id.into(),
            voice_id: Some(voice.into()),
            status: status.into(),
            chapters: 3,
            chapters_done: 1,
            ..Default::default()
        }
    }

    fn state() -> AppState {
        let mut s = AppState::default();
        s.shell.voices = ["taras", "sage"]
            .iter()
            .map(|v| VoiceInfo { id: (*v).into(), name: v.to_uppercase(), ..Default::default() })
            .collect();
        s.shell.active_voice = Some("sage".into());
        s.book.recent = vec![book("a", "taras", "paused"), book("b", "sage", "paused"), book("c", "gone", "done")];
        s
    }

    #[test]
    fn a_book_with_nothing_read_shows_no_zero_length() {
        let mut b = book("a", "taras", "error");
        b.chapters_done = 0;
        assert_eq!(read_so_far(&b), t("book.entry_not_read"));
        b.totals.audio_s = 40.0;
        assert_eq!(read_so_far(&b), "0 of 3 chapters · 40\u{a0}s");
    }

    #[test]
    fn the_active_voices_unfinished_book_opens_first() {
        let mut s = state();
        assert_eq!(unfinished_of_voice(&s).as_deref(), Some("b"));
        s.shell.active_voice = Some("nobody".into());
        assert_eq!(unfinished_of_voice(&s).as_deref(), Some("a"));
    }
}

#[cfg(test)]
mod cast_tests {
    use super::*;
    use crate::engine::protocol::{CastCharacter, CastLines};

    fn found() -> BookCast {
        let who =
            |name: &str, gender: &str, lines: u32| CastCharacter { name: name.into(), gender: gender.into(), lines };
        BookCast {
            key: "k".into(),
            characters: vec![
                who("Ruth", "f", 256),
                who("Martin Eden", "m", 1312),
                who("Arthur", "m", 90),
                who("Mrs. Morse", "f", 12),
            ],
            lines: Some(CastLines { men: 1402, women: 268, narrator: 40 }),
            ..Default::default()
        }
    }

    fn state(voices: u8, second: Role) -> AppState {
        let mut s = AppState::default();
        scene_imported(&mut s);
        s.book.voices = voices;
        s.book.second = second;
        s
    }

    fn take_found(s: &mut AppState) {
        let d = s.book.draft.as_ref().unwrap();
        s.book.cast.searched = d.chapters.iter().map(chapter_fingerprint).collect();
        s.book.cast.found = Some(BookCast { mode: s.book.cast_mode.as_str().into(), ..found() });
    }

    #[test]
    fn a_generated_sample_becomes_a_voice_only_when_the_book_starts() {
        let mut s = state(3, Role::Men);
        s.shell.components = None;
        take_found(&mut s);
        let take = json!({"clear": true, "path": "/t/a.wav", "reference": "/t/voice.wav", "language": "uk"});
        s.book.cast.samples.push((Role::Men, take));
        assert!(role_ready(&s, Role::Men));
        s.book.cast.women = Some("pro".into());
        let voices = s.shell.voices.len();
        assert_eq!(start_blocker(&s), None);
        assert_eq!(s.shell.voices.len(), voices, "nothing is made before the book starts");
        s.book.cast.imports.push((9, Role::Men));
        let made = json!({"voice": {"id": "book-men", "name": "Book · men", "language": "uk", "book": "Book", "book_role": "men"}});
        on_response(&mut s, 9, &Ok(made));
        assert_eq!(s.book.cast.men.as_deref(), Some("book-men"));
        assert!(s.book.cast.samples.is_empty() && s.book.cast.imports.is_empty());
    }

    #[test]
    fn the_speakers_and_picked_voices_come_back_after_a_restart() {
        let mut s = state(3, Role::Men);
        take_found(&mut s);
        s.book.cast.women = Some("pro".into());
        s.book.cast.samples.push((Role::Men, json!({"path": "/t/a.wav", "reference": "/t/r.wav"})));
        s.book.shown = true;
        let saved = Saved { draft: s.book.draft.clone().unwrap(), cast: saved_now(&s), shown: true };
        let bytes = serde_json::to_vec(&saved).unwrap();
        let back: Saved = serde_json::from_slice(&bytes).unwrap();
        let mut t = state(3, Role::Men);
        restore_cast(&mut t.book.cast, back.cast);
        assert!(back.shown);
        assert_eq!(saved_now(&t), saved_now(&s));
        assert!(!drop_stale_cast(&mut t), "the speakers found stay with the same chapters");
        let old = serde_json::to_vec(&s.book.draft).unwrap();
        assert!(serde_json::from_slice::<Saved>(&old).is_ok(), "a draft saved before still opens");
    }

    #[test]
    fn every_role_with_a_voice_can_be_heard() {
        let mut s = state(3, Role::Men);
        assert_eq!(role_audio(&s, Role::Women), None);
        s.book.cast.women = Some(s.shell.voices[0].id.clone());
        assert!(role_audio(&s, Role::Women).is_some_and(|p| p.ends_with("reference.wav")));
        s.book.cast.samples.push((Role::Women, json!({"path": "/t/a.wav", "reference": "/t/r.wav"})));
        assert_eq!(role_audio(&s, Role::Women), Some(PathBuf::from("/t/a.wav")));
    }

    #[test]
    fn the_engines_answer_marks_the_chapters_searched() {
        let mut s = state(3, Role::Men);
        for (i, c) in s.book.draft.as_mut().unwrap().chapters.iter_mut().enumerate() {
            c.text = format!("Chapter {i} text.");
        }
        let n = s.book.draft.as_ref().unwrap().chapters.len();
        s.book.cast.status_req = Some(5);
        s.book.cast.status_for = status_key(&s);
        assert!(!status_known(&s), "not before the answer");
        let answer: Vec<bool> = (0..n).map(|i| i == 1 || i == 2).collect();
        on_response(&mut s, 5, &Ok(json!({ "searched": answer })));
        assert!(status_known(&s));
        let d = s.book.draft.as_ref().unwrap();
        assert!(chapter_searched(&s, &d.chapters[1]) && chapter_searched(&s, &d.chapters[2]));
        assert!(!chapter_searched(&s, &d.chapters[3]));
        let picked = d.chapters.iter().filter(|c| c.include).count();
        let todo = d.chapters.iter().filter(|c| c.include && !chapter_searched(&s, c)).count();
        assert_eq!(unsearched_note(&s), Some(tn("book.unsearched", picked as u64, &[("todo", &todo)])));
        s.book.cast_mode = CastMode::Fast;
        s.book.cast_mode = CastMode::Careful;
        assert!(!status_known(&s), "another mode asks the engine again");
        assert_eq!(unsearched_note(&s), None, "nothing is claimed while unknown");
    }

    #[test]
    fn chapters_searched_before_bring_their_speakers_back_by_themselves() {
        let mut s = state(3, Role::Men);
        s.shell.components = None;
        let d = s.book.draft.as_ref().unwrap();
        s.book.cast.searched = d.chapters.iter().map(chapter_fingerprint).collect();
        s.book.cast.status_for = status_key(&s);
        assert!(fetch_kept_cast(&s), "book.cast is asked, and answers from what the engine kept");
        s.book.cast.error = Some("busy".into());
        s.book.cast.asked_key = included_key(&s);
        assert!(!fetch_kept_cast(&s), "not again after an error for the same chapters");
        toggle_include(&mut s, 1);
        assert!(drop_stale_cast(&mut s), "the error goes with other chapters picked");
        assert!(fetch_kept_cast(&s));
    }

    #[test]
    fn the_list_shows_one_line_per_book_and_the_draft_of_each() {
        let mut s = state(3, Role::Men);
        let path = s.book.draft.as_ref().unwrap().file.path.clone();
        s.book.recent[0].source = Some(path.to_string_lossy().into_owned());
        s.book.draft.as_mut().unwrap().book_id = Some(s.book.recent[0].id.clone());
        let entries = book_entries(&s);
        assert_eq!(
            entries.iter().filter(|e| e.path.as_ref() == Some(&path)).count(),
            1,
            "the book and its draft are one line"
        );
        assert!(entries.iter().any(|e| e.current));
        s.book.drafts.push((PathBuf::from("/books/other.epub"), "Other".into()));
        assert!(book_entries(&s).iter().any(|e| e.title == "Other" && e.word == t("book.status_draft") && !e.current));
        close(&mut s);
        assert!(s.book.draft.is_none());
        assert!(book_entries(&s).iter().any(|e| e.path.as_ref() == Some(&path)), "a closed draft stays in the list");
    }

    #[test]
    fn the_draft_reads_more_chapters_into_its_book() {
        let mut s = AppState::default();
        scene_linked(&mut s);
        let fresh: Vec<usize> = new_chapters(&s).iter().map(|(i, _)| *i).collect();
        assert_eq!(fresh, vec![4, 5, 6, 7, 8], "selected chapters the book lacks, by their place");
        let d = s.book.draft.as_ref().unwrap();
        assert_eq!(book_row(&s, &d.chapters[1]).map(|(_, r)| r.status.as_str()), Some("done"));
        assert!(book_row(&s, &d.chapters[4]).is_none());
        assert_eq!(read_blocker(&s), None, "a running book shows its own bar");
        s.book.project.as_mut().unwrap().status = "done".into();
        for c in s.book.draft.as_mut().unwrap().chapters.iter_mut() {
            c.include = c.text == "Chapter 1.";
        }
        let left = read_blocker(&s).unwrap();
        assert!(left.starts_with("2 chapters of this book are not read yet. Select them to read them."), "{left}");
    }

    #[test]
    fn a_book_that_lacks_only_its_m4b_goes_on_with_a_press() {
        for (status, goes_on) in [("paused", true), ("error", true), ("cancelled", true), ("done", false)] {
            let mut s = AppState::default();
            scene_linked(&mut s);
            s.book.draft.as_mut().unwrap().chapters.truncate(4);
            let project = s.book.project.as_mut().unwrap();
            project.status = status.into();
            project.chapter_list.iter_mut().for_each(|c| c.status = "done".into());
            assert_eq!(read_blocker(&s).is_none(), goes_on, "{status}");
            if goes_on {
                s.shell.asked = Some(Vec::new());
                resume(&mut s);
                let asked = s.shell.asked.take().unwrap();
                let [(method, made)] = asked.as_slice() else { panic!("{asked:?}") };
                assert_eq!((method.as_str(), &made["m4b"]), ("book.resume", &json!(s.book.m4b)));
                assert!(made.get("voice_id").is_none(), "no voice is needed");
            }
        }
    }

    #[test]
    fn a_finished_book_whose_m4b_was_not_made_goes_on_with_a_press() {
        let mut s = AppState::default();
        scene_linked(&mut s);
        s.book.draft.as_mut().unwrap().chapters.truncate(4);
        let project = s.book.project.as_mut().unwrap();
        project.status = "done".into();
        project.m4b = None;
        project.chapter_list.iter_mut().for_each(|c| c.status = "done".into());
        let id = project.id.clone();
        s.book.m4b = true;
        for (asked, goes_on) in [(true, true), (false, false)] {
            s.book.settings = Some((id.clone(), json!({ "m4b": asked })));
            assert_eq!(read_blocker(&s).is_none(), goes_on, "{asked}");
        }
        s.book.settings = Some((id, json!({ "m4b": true })));
        s.book.project.as_mut().unwrap().m4b = Some("/books/a.m4b".into());
        assert!(read_blocker(&s).is_some());
    }

    #[test]
    fn a_file_read_before_goes_on_in_its_book() {
        let mut s = state(1, Role::Men);
        let path = s.book.draft.as_ref().unwrap().file.path.to_str().unwrap().to_owned();
        s.book.recent[0].source = Some(path);
        let id = s.book.recent[0].id.clone();
        assert_eq!(same_file_book(&s), Some(id.clone()));
        s.book.draft.as_mut().unwrap().book_id = Some(id);
        assert_eq!(same_file_book(&s), None);
        let before = s.book.draft.as_ref().unwrap().chapters.len();
        remove_chapter(&mut s, 0);
        assert_eq!(s.book.draft.as_ref().unwrap().chapters.len(), before - 1);
        close(&mut s);
        assert!(s.book.draft.is_none());
    }

    #[test]
    fn picking_a_voice_drops_the_roles_sample() {
        let mut s = state(3, Role::Men);
        s.book.cast.samples.push((Role::Women, json!({"path": "/t/a.wav", "reference": "/t/r.wav"})));
        set_role_voice(&mut s, Role::Women, "pro");
        assert!(sample(&s, Role::Women).is_none());
        assert_eq!(s.book.cast.women.as_deref(), Some("pro"));
    }

    #[test]
    fn the_book_keeps_its_language_and_narrator() {
        let mut s = state(3, Role::Men);
        let first = s.shell.voices[0].id.clone();
        s.shell.active_voice = None;
        s.book.draft.as_mut().unwrap().file.language = "uk".into();
        assert_eq!(book_language(&s), "uk");
        s.shell.languages = ["en", "uk"]
            .iter()
            .map(|c| crate::engine::protocol::SpeechLanguage {
                code: (*c).into(),
                name: String::new(),
                native: String::new(),
                common: true,
            })
            .collect();
        let active = s.shell.active_voice.clone();
        set_role_voice(&mut s, Role::Narrator, &first);
        assert_eq!(s.shell.active_voice, active, "the book's narrator leaves the voice at the top alone");
        assert_eq!(role_voice(&s, Role::Narrator).map(|v| v.id.as_str()), Some(first.as_str()));
        assert_eq!(book_language(&s), "uk");
    }

    #[test]
    fn one_box_selects_or_clears_every_chapter() {
        let mut s = state(1, Role::Men);
        toggle_all(&mut s);
        assert!(s.book.draft.as_ref().unwrap().chapters.iter().all(|c| c.include));
        toggle_all(&mut s);
        assert!(s.book.draft.as_ref().unwrap().chapters.iter().all(|c| !c.include));
    }

    #[test]
    fn one_voice_reads_as_before() {
        let mut s = state(1, Role::Men);
        s.shell.components = Some(Vec::new());
        assert_eq!(start_blocker(&s), None);
        assert_eq!((cast_voice(&s, Role::Men), cast_voice(&s, Role::Women)), (None, None));
    }

    #[test]
    fn character_voices_need_the_component() {
        let mut s = state(3, Role::Men);
        s.shell.components = Some(vec!["speech".into()]);
        assert_eq!(start_blocker(&s), Some(t("book.install_cast")));
    }

    #[test]
    fn two_voices_need_the_second_voice_and_no_search_before() {
        let mut s = state(2, Role::Women);
        assert_eq!(start_blocker(&s), Some(t("book.need_women")));
        take_found(&mut s);
        assert_eq!(start_blocker(&s), Some(t("book.need_women")));
        s.book.cast.men = Some("pro".into());
        assert_eq!(start_blocker(&s), Some(t("book.need_women")));
        s.book.cast.women = Some("pro".into());
        assert_eq!(start_blocker(&s), None);
        s.book.cast.found = None;
        assert_eq!(start_blocker(&s), None, "the engine finds who speaks before it reads");
        assert_eq!((cast_voice(&s, Role::Men), cast_voice(&s, Role::Women)), (None, Some("pro")));
    }

    #[test]
    fn three_voices_need_both_voices() {
        let mut s = state(3, Role::Women);
        take_found(&mut s);
        s.book.cast.women = Some("pro".into());
        assert_eq!(start_blocker(&s), Some(t("book.need_men")));
        s.book.cast.men = Some("deleted".into());
        assert_eq!(start_blocker(&s), Some(t("book.need_men")));
        s.book.cast.men = Some("me".into());
        assert_eq!(start_blocker(&s), None);
    }

    #[test]
    fn the_summary_names_the_main_characters() {
        assert_eq!(
            cast_caption(&found()),
            "Men: 1,402 lines · Women: 268 lines · Narrator: 40 · Martin Eden, Ruth, Arthur, …"
        );
        let few = BookCast { characters: found().characters[..1].to_vec(), lines: None, ..Default::default() };
        assert_eq!(cast_caption(&few), "Men: 0 lines · Women: 0 lines · Narrator: 0 · Ruth");
    }

    #[test]
    fn a_result_goes_stale_with_other_chapters_or_mode_but_not_language() {
        let mut s = state(2, Role::Men);
        take_found(&mut s);
        assert!(!drop_stale_cast(&mut s));
        toggle_include(&mut s, 0);
        assert!(!drop_stale_cast(&mut s), "a part of the chapters found needs no new search");
        toggle_include(&mut s, 0);
        assert!(!drop_stale_cast(&mut s), "nor does picking a chapter again");
        s.book.draft.as_mut().unwrap().chapters[1].text.push_str(" More.");
        assert!(!drop_stale_cast(&mut s), "a chapter not searched yet keeps what was found");
        let d = s.book.draft.as_ref().unwrap();
        let unread = chapter_fingerprint(&d.chapters[1]);
        let picked = d.chapters.iter().filter(|c| c.include).count();
        s.book.cast.searched = d.chapters.iter().map(chapter_fingerprint).filter(|f| *f != unread).collect();
        s.book.cast.status_for = status_key(&s);
        assert_eq!(generate_blocker(&s), Some(tn("book.unsearched", picked as u64, &[("todo", &1)])));
        let text = &mut s.book.draft.as_mut().unwrap().chapters[1].text;
        text.truncate(text.len() - 6);

        take_found(&mut s);
        s.book.cast_mode = CastMode::Careful;
        assert!(drop_stale_cast(&mut s));

        take_found(&mut s);
        crate::ui::speak::set_language(&mut s, "de");
        assert!(!drop_stale_cast(&mut s), "the language settles only after the voices load");

        take_found(&mut s);
        s.book.cast.error = Some("busy".into());
        search::demo_running(&mut s, 0.0);
        s.book.cast.error = Some("busy".into());
        s.book.cast_mode = CastMode::Fast;
        assert!(!drop_stale_cast(&mut s), "a search still running keeps what it shows");
    }

    #[test]
    fn a_womans_voice_for_the_men_is_made_and_warned_about() {
        let warned = |s: &AppState| [Role::Narrator, Role::Men, Role::Women].map(|r| odd_gender(s, r).is_some());
        let mut s = AppState::default();
        scene_odd_genders(&mut s);
        assert_eq!(warned(&s), [false, true, true]);
        for (men, women) in [("male", "female"), ("", "")] {
            s.book.cast.genders = vec![(Role::Men, men.into()), (Role::Women, women.into())];
            assert_eq!(warned(&s), [false; 3]);
        }
        s.book.cast.genders = vec![(Role::Narrator, "female".into())];
        assert_eq!(warned(&s), [false; 3], "a narrator can be anyone");
    }

    #[test]
    fn the_gender_menu_starts_the_voice() {
        let _alone = super::super::CPU_HEAVY.write().unwrap_or_else(|e| e.into_inner());
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        scene_cast_found(&mut s);
        s.shell.asked = Some(Vec::new());
        let noto = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::view, (1600.0, 1000.0), env, noto);
        rt.frame(0.1);
        let designs = |s: &AppState| -> Vec<String> {
            let asked = s.shell.asked.as_ref().unwrap().iter().filter(|(m, _)| m == "voices.design");
            asked.map(|(_, p)| p["description"].as_str().unwrap().to_owned()).collect()
        };
        rt.state.book.gender_menu = Some(Role::Men);
        rt.frame(0.1);
        rt.click("book-gender-female");
        rt.frame(0.1);
        assert_eq!(rt.state.book.gender_menu, None);
        assert_eq!(designs(&rt.state), ["female, young adult, moderate pitch"]);
        assert!(rt.elements().iter().any(|e| e.key.as_deref() == Some("book-role-odd-men")));
    }

    #[test]
    fn a_picked_gender_replaces_gemmas() {
        assert_eq!(
            with_gender("female, elderly, low pitch, american accent", Some("male")),
            "male, elderly, low pitch, american accent"
        );
        assert_eq!(with_gender("male, young adult", None), "male, young adult");
        assert_eq!(with_gender("young adult, moderate pitch", Some("female")), "female, young adult, moderate pitch");
    }

    #[test]
    fn opening_a_book_leaves_the_language_of_the_draft_it_leaves() {
        let mut s = AppState::default();
        s.book.shown = true;
        let mut uk = scene_file();
        uk.path = std::env::temp_dir().join("mimvox-test-uk.epub");
        uk.language = "uk".into();
        s.book.draft = Some(Draft {
            file: uk.clone(),
            chapters: vec![],
            auto: None,
            before_split: None,
            book_id: None,
            native_voice: Default::default(),
            unsure: Default::default(),
            scene_separators: Vec::new(),
            scene_pauses: true,
            scene_separators_known: true,
        });
        s.shell.languages = ["en", "uk", "de"]
            .iter()
            .map(|c| crate::engine::protocol::SpeechLanguage {
                code: (*c).into(),
                name: String::new(),
                native: String::new(),
                common: true,
            })
            .collect();
        let mut en = scene_file();
        en.path = std::env::temp_dir().join("mimvox-test-de.epub");
        en.language = "de".into();
        en.words = LONG_WORDS + 1;
        let left = std::sync::Arc::new(std::sync::Mutex::new(None));
        STASHED.with(|k| *k.borrow_mut() = Some(left.clone()));
        opened(&mut s, en, Purpose::Book);
        STASHED.with(|k| *k.borrow_mut() = None);
        assert_eq!(left.lock().unwrap().as_deref(), Some("uk"), "the draft left keeps its language");
        assert_eq!(book_language(&s), "de");
    }
}

#[cfg(test)]
mod m4b_tests {
    use super::*;
    use crate::i18n::{Lang, set_for_thread};
    use rune::runtime::{Env, Runtime};

    /// The engine's book with chapters of these states.
    fn told(states: &[&str]) -> Value {
        let is_done = states.iter().all(|state| *state == "done");
        let row = |(index, state)| BookChapterRow { index, status: String::from(state), ..Default::default() };
        let rows: Vec<BookChapterRow> = (0..).zip(states.iter().copied()).map(row).collect();
        json!({
            "id": "moby", "title": "Moby-Dick", "status": if is_done { "done" } else { "paused" },
            "chapters": rows.len(), "chapters_done": states.iter().filter(|state| **state == "done").count(),
            "chapter_list": rows,
        })
    }

    fn holds(s: &mut AppState, states: &[&str]) {
        s.book.project = Some(serde_json::from_value(told(states)).unwrap());
    }

    fn asked_for(s: &mut AppState, m4b: bool) {
        (s.book.m4b, s.book.settings) = (m4b, Some(("moby".into(), json!({ "m4b": m4b }))));
    }

    /// The draft is a paused book of three chapters: the first is not selected, the second one is read, and a fourth
    /// one is not in the book yet.
    fn begun() -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene_linked(&mut s);
        let d = s.book.draft.as_mut().unwrap();
        d.chapters.truncate(4);
        s.book.book_texts = d.chapters[..3].iter().map(|c| BookText { key: c.key(), text: c.text.clone() }).collect();
        holds(&mut s, &["waiting", "done", "partial"]);
        asked_for(&mut s, false);
        s.shell.asked = Some(Vec::new());
        s
    }

    fn chapters(s: &mut AppState) -> &mut Vec<DraftChapter> {
        &mut s.book.draft.as_mut().unwrap().chapters
    }

    /// The words of the bar under the chapters.
    fn bar(s: AppState) -> String {
        let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 900.0), Env::new(true, 1.0), text);
        rt.frame(0.0);
        rt.frame(0.6);
        let inside = |path: &str| path.split('/').any(|part| part == "book-bar");
        let said = rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text);
        said.collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn a_book_that_cannot_be_opened_is_asked_for_again() {
        let mut s = begun();
        s.book.settings = None;
        let gets = |s: &AppState| s.shell.asked.iter().flatten().filter(|(method, _)| method == "book.get").count();
        let answers = |s: &mut AppState, result: Result<Value, protocol::EngineError>| {
            let id = s.book.link_req.expect("the book is asked for");
            on_engine(s, &EngineMsg::Response { id, result });
        };
        let broken = protocol::EngineError::new("internal", "The disk cannot be read.");
        link_book(&mut s);
        for (time, wait) in [(1, 2.0), (2, 2.0), (3, LINK_LATER), (4, LINK_LATER)] {
            assert_eq!(gets(&s), time);
            answers(&mut s, Err(broken.clone()));
            settle(&mut s);
            assert_eq!(gets(&s), time, "not at once");
            let at = due(&s).expect("the app wakes for it");
            assert!((at - shell::clock_now(&s) - wait).abs() < 0.1, "{at}");
            s.shell.now = at;
            settle(&mut s);
        }
        assert_eq!(gets(&s), 5);
        on_engine(&mut s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
        assert!(s.book.relink, "the next engine is asked");
        link_book(&mut s);
        answers(&mut s, Err(broken));
        link_book(&mut s);
        answers(&mut s, Ok(told(&["waiting", "done", "partial"])));
        assert!(due(&s).is_none());
    }

    #[test]
    fn without_aac_the_line_says_why_the_m4b_is_not_made() {
        let mut s = begun();
        holds(&mut s, &["done", "done", "done"]);
        chapters(&mut s).truncate(3);
        asked_for(&mut s, true);
        assert_eq!(read_blocker(&s), None);
        s.formats.export.retain(|format| format != "m4a");
        let why = "The M4B needs ffmpeg with AAC. This computer does not have it. \
                   To finish the book without it, deselect “Also make an M4B audiobook”.";
        assert_eq!(read_blocker(&s).as_deref(), Some(why));
        let bar = bar(s);
        assert!(bar.contains(why), "{bar}");
    }

    #[test]
    fn a_book_that_wants_its_m4b_names_the_chapters_it_lacks() {
        let wants = |selected: bool| {
            let mut s = begun();
            holds(&mut s, &["done", "done", "done"]);
            asked_for(&mut s, true);
            chapters(&mut s)[3].include = selected;
            bar(s)
        };
        let lacks = "Chapter 4 is not read yet. The M4B is made when the selected chapters are read.";
        assert!(wants(true).contains(lacks), "{}", wants(true));
        assert!(
            wants(false).contains("Only the M4B is missing. Press “Read the book” to make it."),
            "{}",
            wants(false)
        );
    }

    #[test]
    fn a_read_book_that_wants_no_m4b_has_no_chapters_to_read() {
        let mut s = begun();
        chapters(&mut s).truncate(3);
        holds(&mut s, &["done", "done", "done"]);
        s.book.project.as_mut().unwrap().status = "error".into();
        let bar = bar(s);
        let said = "The selected chapters are read. Press “Read the book” to finish the book without an M4B.";
        assert!(bar.contains(said) && !bar.contains(&t("book.hint_linked")), "{bar}");
    }

    #[test]
    fn the_m4b_does_not_wait_for_chapters_left_out() {
        let mut s = begun();
        holds(&mut s, &["waiting", "done", "done"]);
        chapters(&mut s).truncate(3);
        asked_for(&mut s, true);
        assert_eq!((read_blocker(&s), unread(&s).len()), (None, 0));
        asked_for(&mut s, false);
        s.book.project.as_mut().unwrap().status = "done".into();
        let missing = "1 chapter of this book is not read yet. Select it to read it.";
        assert_eq!(read_blocker(&s).as_deref(), Some(missing));
        chapters(&mut s)[0].include = true;
        assert_eq!((read_blocker(&s), unread(&s).len()), (None, 1));
        asked_for(&mut s, true);
        chapters(&mut s)[0].include = false;
        s.book.project.as_mut().unwrap().status = "paused".into();
        let bar = bar(s);
        assert!(bar.contains("Only the M4B is missing. Press “Resume” to make it."), "{bar}");
    }

    #[test]
    fn the_engine_is_told_which_chapters_are_left_out() {
        let told = |s: &AppState, id: &str| {
            let mut params = json!({ "id": id });
            skip_now(s, &mut params);
            params.get("skip").cloned()
        };
        let mut s = begun();
        holds(&mut s, &["waiting", "done", "waiting"]);
        chapters(&mut s).remove(2);
        assert_eq!(told(&s, "moby"), Some(json!([0, 2])));
        chapters(&mut s)[0].include = true;
        assert_eq!(told(&s, "moby"), Some(json!([2])));
        assert_eq!(told(&s, "another"), None);
        s.book.draft = None;
        assert_eq!(told(&s, "moby"), None);
    }

    #[test]
    fn unread_chapters_that_have_no_row_are_not_to_be_selected() {
        let mut s = begun();
        holds(&mut s, &["waiting", "done", "waiting"]);
        s.book.project.as_mut().unwrap().status = "done".into();
        chapters(&mut s).truncate(2);
        let gone = "1 chapter of this book is not read and not in this list anymore.";
        let unread = "1 chapter of this book is not read yet. Select it to read it.";
        assert_eq!(read_blocker(&s), Some(format!("{unread} {gone}")));
        chapters(&mut s).remove(0);
        let both = "2 chapters of this book are not read and not in this list anymore.";
        assert_eq!(read_blocker(&s).as_deref(), Some(both));
    }

    #[test]
    fn the_end_of_a_sentence_is_the_languages_own() {
        for (lang, stop) in [(Lang::Ja, '。'), (Lang::ZhHans, '。'), (Lang::Hi, '।'), (Lang::En, '.')] {
            let texts: HashMap<String, String> = serde_json::from_str(lang.source()).unwrap();
            assert!(texts["book.hint_linked"].ends_with(stop), "{lang:?}");
        }
    }

    #[test]
    fn a_finished_book_without_its_m4b_is_asked_for_its_settings_once() {
        let asked = |s: &AppState| {
            let all = s.shell.asked.iter().flatten();
            all.filter(|(method, params)| method == "book.get" && params.get("text").is_none()).count()
        };
        let mut s = begun();
        (s.book.settings, s.book.m4b) = (None, true);
        settle(&mut s);
        assert_eq!(asked(&s), 0, "a paused book needs none");
        holds(&mut s, &["done", "done", "done"]);
        chapters(&mut s).truncate(3);
        settle(&mut s);
        settle(&mut s);
        assert_eq!((asked(&s), read_blocker(&s)), (1, Some(t("book.all_selected_read"))));
        let (req, _) = s.book.settings_req.clone().unwrap();
        on_response(&mut s, req, &Ok(json!({ "id": "moby", "settings": { "m4b": true } })));
        assert_eq!(read_blocker(&s), None);
    }

    #[test]
    fn an_m4b_that_failed_after_resume_can_be_made_with_a_press() {
        let mut s = begun();
        chapters(&mut s).truncate(3);
        holds(&mut s, &["done", "done", "done"]);
        s.book.project.as_mut().unwrap().status = "paused".into();
        asked_for(&mut s, false);
        s.book.m4b = true;
        let done = |m4b: Option<&str>, asked: bool| json!({ "id": "moby", "m4b": m4b, "m4b_requested": asked });
        on_event(&mut s, "book.done", &done(None, true));
        assert_eq!((linked(&s).unwrap().status.as_str(), read_blocker(&s)), ("done", None));
        on_event(&mut s, "book.done", &done(Some("/books/a.m4b"), true));
        assert_eq!(read_blocker(&s), Some(t("book.all_selected_read")));
        on_event(&mut s, "book.done", &done(None, false));
        assert_eq!(read_blocker(&s), Some(t("book.all_selected_read")), "nobody asked for it");
    }

    #[test]
    fn a_missing_m4b_is_put_down_to_ffmpeg_only_when_it_has_no_aac() {
        for (export, said) in [("m4a", "book.ready_m4b_failed"), ("wav", "book.ready_no_m4b")] {
            let mut s = begun();
            s.formats.export = vec![export.into()];
            on_event(&mut s, "book.done", &json!({ "id": "moby", "m4b": null, "m4b_requested": true }));
            let toast = s.shell.toasts.last().expect("told");
            assert_eq!(toast.text, tf(said, &[("len", &fmt_len(0.0))]), "{export}");
        }
    }

    #[test]
    fn many_chapters_are_named_as_ranges() {
        assert_eq!(queue::view::ranges(&[3, 4, 5, 6, 7, 9]), "3–7, 9");
        assert_eq!(queue::view::ranges(&[1, 3, 5, 7, 9, 11, 13]), "1, 3, 5, 7, 9, 11, …");
    }
}

#[cfg(all(test, not(feature = "appstore")))]
mod away_tests {
    use super::*;
    use crate::i18n::{Lang, set_for_thread};
    use crate::ui::cloud::chooser::tests::{ORDER_CHANGED, asks_in_the_menu, says_why};
    use crate::ui::{away::pack, queue};
    use mimvox_license::cloud::Supply;
    use rune::Tx;
    use rune::runtime::{Env, Runtime};

    const PRICE_CHANGED: &str = "The price changed. Choose again.";
    const TOO_LARGE: &str = "This is too large for the cloud.";
    const TOO_LONG: &str = "The chapter \"Part\" is too long for the cloud. Split it, or choose MP3.";
    const NO_CHARACTERS: &str =
        "The cloud cannot find who speaks in a book yet, so a book with character voices is made on this computer.";
    const ONE_MACHINE: &str = "One M4B file and character voices are made by one machine, so there is one speed.";

    /// Three selected chapters of these characters with their titles, and one that is not selected.
    fn opened(sizes: [usize; 3]) -> AppState {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        scene_imported(&mut s);
        crate::ui::speak::demo_models(&mut s);
        s.speak.model = "zonos".into();
        s.book.m4b = false;
        s.shell.asked = Some(Vec::new());
        let chapters = &mut s.book.draft.as_mut().unwrap().chapters;
        chapters.truncate(4);
        for (chapter, size) in chapters[1..].iter_mut().zip(sizes) {
            chapter.title = "Part".into();
            chapter.text = "a".repeat(size - 4);
        }
        s
    }

    fn ready(sizes: [usize; 3]) -> AppState {
        let mut s = opened(sizes);
        cloud::demo(&mut s);
        (s.speak.in_cloud, s.speak.cloud_model) = (true, "zonos".into());
        s
    }

    const SIZES: [usize; 3] = [10_000, 20_000, 26_000];

    /// The cloud is chosen, and the user agreed to its text before.
    fn chosen() -> AppState {
        let mut s = ready(SIZES);
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        choose(&mut s, 0);
        s
    }

    fn choose(s: &mut AppState, tier: u8) {
        let order = order(s);
        chooser::pick(s, chooser, order.as_ref(), Where::Cloud { tier });
        assert_eq!(s.book.chooser.place(), Where::Cloud { tier });
        seen(s);
    }

    fn choose_here(s: &mut AppState) {
        chooser::pick(s, chooser, None, Where::Here);
        seen(s);
    }

    /// As after a frame that the user had time to read.
    fn seen(s: &mut AppState) {
        let _ = draft_view(s, Palette::new(), s.book.draft.as_ref().unwrap());
        s.book.chooser.demo_read();
    }

    fn window(s: AppState) -> Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 900.0), Env::new(true, 1.0), text);
        rt.poll = Some(|s, _, tx| {
            shell::settle(s, tx);
            false
        });
        draw(&mut rt);
        rt
    }

    /// Long enough for the next press to count.
    fn draw(rt: &mut Runtime<AppState>) {
        rt.frame(0.0);
        rt.frame(0.6);
        for _ in 0..40 {
            if !rt.frame(0.1) {
                break;
            }
        }
    }

    fn click(rt: &mut Runtime<AppState>, key: &str) {
        rt.click(key);
        draw(rt);
    }

    fn has(rt: &Runtime<AppState>, key: &str) -> bool {
        rt.elements().iter().any(|e| e.path.rsplit('/').next() == Some(key))
    }

    fn said(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
        let inside = |path: &str| path.split('/').any(|part| part == key);
        rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text).collect()
    }

    fn toasts(s: &AppState) -> Vec<&str> {
        s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
    }

    /// Chapters that are each short enough, and more than 40 hours together.
    fn lengthen(s: &mut AppState) {
        let chapters = &mut s.book.draft.as_mut().unwrap().chapters;
        *chapters = vec![DraftChapter { est_s: 14_500.0, ..chapters[1].clone() }; 10];
    }

    /// The items for the cloud, and whether a book was started here.
    fn made(s: &AppState) -> (usize, bool) {
        let started = s.shell.asked.iter().flatten().any(|(method, _)| method == "book.start");
        (s.queue.items.iter().filter(|i| i.away.is_some()).count(), started)
    }

    fn heavy() -> std::sync::RwLockReadGuard<'static, ()> {
        crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner())
    }

    #[test]
    fn a_new_book_with_a_model_of_the_cloud_goes_there_with_one_press() {
        let mut s = ready(SIZES);
        voicemodels::demo_missing(&mut s);
        s.speak.cloud_model = "zonos_small".into();
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        let _heavy = heavy();
        let mut rt = window(s);
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (1, false));
        assert_eq!(rt.state.queue.items[0].away.as_ref().unwrap().model, "zonos_small");

        let mut s = ready(SIZES);
        cloud::demo_closed(&mut s);
        voicemodels::demo_missing(&mut s);
        s.speak.model = "zonos_small".into();
        let starts = |s: &AppState| {
            let asked = s.shell.asked.as_ref().unwrap();
            asked.iter().find(|(method, _)| method == "book.start").map(|(_, params)| params.clone())
        };
        read_here(&mut s);
        assert!(starts(&s).is_none(), "this computer cannot run it");
        s.shell.speech_models_missing[0].fits = true;
        read_here(&mut s);
        let params = starts(&s).expect("Auto reads it");
        assert_eq!((&params["model"], made(&s).0), (&json!("auto"), 0));
    }

    #[test]
    fn a_book_with_fewer_chapters_than_machines_says_why_it_has_fewer_speeds() {
        let _heavy = heavy();
        let menu = |chapters: usize, change: fn(&mut AppState)| {
            let mut s = ready(SIZES);
            let all = &mut s.book.draft.as_mut().unwrap().chapters;
            *all = vec![all[1].clone(); chapters];
            s.cloud.prices.as_mut().unwrap().rows[1].secs_per_unit = 0.05;
            change(&mut s);
            s.book.chooser.choosing = true;
            let rt = window(s);
            let rows = (0..3).filter(|tier| has(&rt, &format!("book-where-cloud-{tier}"))).count();
            (rows, said(&rt, "book-where-under").concat())
        };
        let note = |chapters: &str| {
            format!(
                "Each chapter is made by one machine, so with {chapters} there are fewer speeds. \
                 Split the book into more chapters to get the faster ones."
            )
        };
        assert_eq!(menu(1, |_| ()), (1, note("1 chapter")));
        assert_eq!(menu(2, |_| ()), (2, note("2 chapters")));
        assert_eq!(menu(3, |_| ()), (2, note("3 chapters")), "the last speed has eight machines");
        assert_eq!(menu(4, |_| ()), (3, String::new()));
        let to_three = |s: &mut AppState| s.cloud.prices.as_mut().unwrap().workers = vec![1, 2, 3];
        assert_eq!(menu(2, to_three), (2, note("2 chapters")));
        assert_eq!(menu(3, to_three), (3, String::new()));
        let short = |s: &mut AppState| s.cloud.prices.as_mut().unwrap().rows[1].secs_per_unit = 0.001;
        assert_eq!(menu(1, short), (1, String::new()), "no number of chapters saves enough");
        assert_eq!(menu(3, short), (1, String::new()), "no number of chapters saves enough");
        assert_eq!(menu(1, |s| s.book.m4b = true), (1, t("cloud.one_machine")));
    }

    #[test]
    fn without_the_cloud_the_tab_is_as_before() {
        let _heavy = heavy();
        let all = |s: AppState| {
            let rt = window(s);
            assert!(!has(&rt, "where"));
            rt.elements()
                .into_iter()
                .map(|e| (e.path, e.text))
                .filter(|(path, _)| path.contains("/book-panel"))
                .collect::<Vec<_>>()
        };
        let before = all(opened(SIZES));
        assert!(before.len() > 30);
        let closed: [fn(&mut AppState); 2] = [cloud::demo_closed, license::demo_none];
        for close in closed {
            let mut s = ready(SIZES);
            close(&mut s);
            assert_eq!(all(s), before);
        }
    }

    #[test]
    fn without_the_cloud_start_is_the_local_start_at_once() {
        let mut s = opened(SIZES);
        read_book(&mut s);
        assert_eq!(made(&s), (0, true));
    }

    #[test]
    fn the_order_is_what_would_be_sent() {
        let mut s = ready(SIZES);
        let chapters = &mut s.book.draft.as_mut().unwrap().chapters;
        chapters[2].text = " * * *".into();
        for (titles, m4b, parts) in [
            (true, false, vec![10_000, 26_000]),
            (false, false, vec![9_996, 25_996]),
            (true, true, vec![36_000]),
            (false, true, vec![35_992]),
        ] {
            (s.book.read_titles, s.book.m4b) = (titles, m4b);
            let order = order(&s).unwrap();
            let (params, model) = request(&s).unwrap();
            let draft = pack::book(params, &model);
            assert_eq!((order.parts(), &draft.parts, draft.model.as_str()), (&parts[..], &parts, "zonos"));
        }
        s.book.draft.as_mut().unwrap().chapters.iter_mut().for_each(|c| c.include = false);
        assert_eq!(order(&s), None);
    }

    #[test]
    fn a_draft_has_the_chip_and_so_has_a_begun_book() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        s.speak.in_cloud = false;
        let rt = window(s);
        assert_eq!((said(&rt, "where"), said(&rt, "book-start")), (vec!["This computer".into()], vec![t("book.read")]));
        assert_eq!(said(&window(ready(SIZES)), "where"), ["Cloud · 1,120 credits"]);
        let mut s = ready(SIZES);
        begin(&mut s);
        assert!(said(&window(s), "where")[0].starts_with("Cloud · "));
        assert_eq!(order(&ready([500, 500, 999])), None, "as short as in Speak");
        assert!(order(&ready([500, 500, 1_000])).is_some());
    }

    #[test]
    fn the_menu_says_why_the_cloud_does_not_take_the_book() {
        let _heavy = heavy();
        fn draft(s: &mut AppState) -> &mut Draft {
            s.book.draft.as_mut().unwrap()
        }
        fn resize(s: &mut AppState, size: usize) {
            for chapter in &mut draft(s).chapters[1..] {
                (chapter.text, chapter.key, chapter.breaks) = ("a".repeat(size), OnceLock::new(), OnceLock::new());
            }
        }
        type Change = fn(&mut AppState);
        let cases: [(Change, &str, Change); 13] = [
            (
                |s| {
                    begin(s);
                    s.book.settings = None;
                },
                "A book is being opened.",
                begin,
            ),
            (
                |s| {
                    begin(s);
                    s.book.project.as_mut().unwrap().status = "running".into();
                },
                "This book is being read here. Pause it first.",
                begin,
            ),
            (
                |s| {
                    begin(s);
                    draft(s).chapters.iter_mut().zip(0..).for_each(|(c, at)| c.include = at == 1);
                },
                "2 chapters of this book are not read yet. Select them to read them.",
                |s| draft(s).chapters[2].include = true,
            ),
            (
                |s| {
                    begin(s);
                    send_begun(s);
                },
                "The cloud is reading this book. Wait for it, or cancel it in the Queue.",
                |s| s.queue.stopped(s.queue.items[0].id),
            ),
            (
                |s| draft(s).chapters.iter_mut().for_each(|c| c.include = false),
                "Select at least one chapter.",
                |s| draft(s).chapters.iter_mut().for_each(|c| c.include = true),
            ),
            (|s| resize(s, 600), "The cloud takes 2,000 characters or more. Select more chapters.", |s| resize(s, 700)),
            (|s| samples::add(s, Role::Narrator), "Wait for the voice being made.", |s| s.queue.items.clear()),
            (
                |s| s.book.cast.imports.push((9, Role::Narrator)),
                "Wait for the voice being made.",
                |s| s.book.cast.imports.clear(),
            ),
            (
                |s| s.book.cast.samples.push((Role::Narrator, json!({ "path": "/t/a.wav", "reference": "/t/r.wav" }))),
                "A new voice made for this book is not among your voices yet. Pick another voice, or start the book \
                 here.",
                |s| s.book.cast.samples.clear(),
            ),
            (
                |s| (s.shell.active_voice, s.book.cast.narrator) = (None, None),
                "Pick or generate a voice for the narrator.",
                |s| s.shell.active_voice = Some(s.shell.voices[0].id.clone()),
            ),
            (
                |s| s.shell.voices[0].not_commercial = true,
                "Choose another voice: this one is for personal use only.",
                |s| s.shell.voices[0].not_commercial = false,
            ),
            (
                |s| s.shell.voices[0].origin_unknown = true,
                "Mimvox does not know whether a model made this voice. Answer the question, then choose the cloud.",
                |s| s.shell.voices[0].origin_unknown = false,
            ),
            (
                |s| s.shell.set_engine(EngineStatus::Starting { since: 0.0 }),
                "Waiting for the engine to start…",
                |s| s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None }),
            ),
        ];
        for (change, why, mended) in cases {
            let mut s = ready(SIZES);
            change(&mut s);
            says_why(&mut window(s), "book-where", why, mended);
        }
    }

    #[test]
    fn a_voice_of_unknown_origin_is_asked_about_also_while_this_computer_is_busy() {
        let _heavy = heavy();
        let busy: [fn(&mut AppState); 3] = [
            |s| {
                s.book.project =
                    Some(BookSummary { id: "other".into(), status: "running".into(), ..Default::default() })
            },
            |s| crate::ui::speak::making(s, 1, &[]),
            crate::ui::train::demo_training,
        ];
        for begin in busy {
            let mut s = ready(SIZES);
            begin(&mut s);
            s.shell.voices[0].origin_unknown = true;
            asks_in_the_menu(&mut window(s), "book-where");
        }
    }

    #[test]
    fn a_begun_book_goes_on_here_with_its_button() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        s.speak.in_cloud = false;
        reads_here(&mut s, true);
        let book = s.book.project.as_mut().unwrap();
        (book.status, book.license) = ("paused".into(), Some("MVX-0427193".into()));
        let mut rt = window(s);
        click(&mut rt, "book-resume");
        let asked: Vec<_> = rt.state.shell.asked.iter().flatten().map(|(method, _)| method.as_str()).collect();
        assert!(asked.contains(&"book.add") && made(&rt.state) == (0, false), "{asked:?}");
    }

    const LICENSE: &str = "MVX-0427193";

    fn row(index: u32, status: &str) -> BookChapterRow {
        BookChapterRow { index, title: "Part".into(), status: status.into(), ..Default::default() }
    }

    fn settings_told(m4b: bool) -> Value {
        json!({
            "voice_id": "old", "language": "en", "model": "zonos", "speed": 1.25, "output_format": "mp3", "m4b": m4b,
            "voices": { "men": null, "women": null }, "cast": null, "accent": "own", "quality": "best",
        })
    }

    /// The draft is a paused book of this computer: its second chapter is read, its third one in part, and the fourth
    /// one is not in the book yet.
    fn begin(s: &mut AppState) {
        let d = s.book.draft.as_mut().unwrap();
        d.book_id = Some("moby".into());
        s.book.book_texts = d.chapters[..3].iter().map(|c| BookText { key: c.key(), text: c.text.clone() }).collect();
        s.book.project = Some(BookSummary {
            id: "moby".into(),
            status: "paused".into(),
            license: Some(LICENSE.into()),
            chapters: 3,
            chapters_done: 1,
            chapter_list: vec![row(0, "waiting"), row(1, "done"), row(2, "partial")],
            ..Default::default()
        });
        s.book.settings = Some(("moby".into(), settings_told(false)));
    }

    fn send_begun(s: &mut AppState) {
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        choose(s, 0);
        read_book(s);
        assert_eq!(s.queue.items.len(), 1, "{:?}", toasts(s));
    }

    fn begun_book() -> AppState {
        let mut s = ready(SIZES);
        begin(&mut s);
        s
    }

    #[test]
    fn no_other_program_reads_a_book_while_the_cloud_reads_it() {
        let mut s = begun_book();
        s.book.project.as_mut().unwrap().reference = Some("script".into());
        let ask = |s: &AppState, method: &str, params: Value| {
            let runtime = tokio::runtime::Builder::new_current_thread().build().unwrap();
            // Without an engine nothing else than the book keeps the request from its `not_ready`.
            runtime.block_on(s.api.hub.call(method, params)).unwrap_err().reason
        };
        let asks = |s: &AppState| {
            [("book.resume", json!({ "id": "moby" })), ("book.start", json!({ "ref": "script" }))]
                .map(|(method, params)| ask(s, method, params))
        };
        assert_eq!(asks(&s), [None, None]);
        send_begun(&mut s);
        assert_eq!(asks(&s), [Some("cloud".into()), Some("cloud".into())], "from the press on");
        queue::settle(&mut s);
        assert_eq!(asks(&s), [Some("cloud".into()), Some("cloud".into())]);
        s.queue.stopped(s.queue.items[0].id);
        queue::settle(&mut s);
        assert_eq!(asks(&s), [None, None]);
    }

    #[test]
    fn a_book_that_another_program_reads_is_not_sent() {
        let mut s = begun_book();
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        s.api.is_reading = true;
        choose(&mut s, 0);
        read_book(&mut s);
        assert_eq!((s.queue.items.len(), toasts(&s)), (0, vec!["This book is being read here. Pause it first."]));
    }

    #[test]
    fn a_begun_book_is_priced_for_its_selected_chapters_that_are_not_read() {
        let mut s = begun_book();
        assert_eq!(order(&s).unwrap().parts(), [20_000, 26_000]);
        s.book.draft.as_mut().unwrap().chapters[3].include = false;
        assert_eq!(order(&s).unwrap().parts(), [20_000]);
        let _heavy = heavy();
        let mut rt = window(s);
        click(&mut rt, "where");
        assert_eq!(said(&rt, "book-where-cloud-0")[1], "400 credits");
        assert!(!has(&rt, "book-where-note") && !has(&rt, "book-where-under"));
    }

    #[test]
    fn a_begun_book_is_sent_as_it_would_go_on_here() {
        let mut s = begun_book();
        (s.book.m4b, s.book.read_titles, s.speak.speed) = (true, false, 0.8);
        let (params, model) = request(&s).unwrap();
        let voice = role_voice(&s, Role::Narrator).unwrap().id.clone();
        assert_eq!((model.as_str(), &params["voice_id"], &params["speed"]), ("zonos", &json!(voice), &json!(1.25)));
        assert_eq!((&params["output_format"], &params["m4b"]), (&json!("mp3"), &json!(false)));
        assert_eq!((&params["read_titles"], &params["title"]), (&json!(false), &json!("Moby-Dick")));
        assert!(params["chapters"].as_array().unwrap().iter().all(|chapter| chapter.get("number").is_none()));
        send_begun(&mut s);
        let item = &s.queue.items[0];
        let begun = item.begun().unwrap();
        assert_eq!((begun.id.as_str(), begun.sent.iter().map(|sent| sent.number).collect()), ("moby", vec![3, 4]));
        assert_eq!((item.text.as_str(), item.away.as_ref().unwrap().parts), ("Moby-Dick", 2));
        let asked = s.shell.asked.as_ref().unwrap();
        let (_, kept) = asked.iter().find(|(method, _)| method == "book.settings").unwrap();
        assert_eq!((&kept["id"], &kept["m4b"], &kept["voice_id"]), (&json!("moby"), &json!(true), &json!(voice)));
        assert!(!asked.iter().any(|(method, _)| method == "book.start" || method == "book.add"));
    }

    #[test]
    fn the_menu_says_that_the_one_file_of_a_begun_book_is_made_here() {
        let _heavy = heavy();
        let mut s = begun_book();
        s.book.m4b = true;
        s.book.draft.as_mut().unwrap().chapters[0].include = true;
        s.cloud.prices.as_mut().unwrap().rows[1].secs_per_unit = 0.05;
        let mut rt = window(s);
        click(&mut rt, "where");
        assert!(has(&rt, "book-where-cloud-1"), "each chapter can have a machine of its own");
        assert_eq!(said(&rt, "book-where-under"), ["This computer makes the M4B at the end."]);
    }

    #[test]
    fn a_begun_book_with_character_voices_or_a_chapter_too_long_is_refused() {
        let mut s = begun_book();
        s.book.settings.as_mut().unwrap().1["voices"]["men"] = json!("tom");
        assert_eq!(refuses(&s, &order(&s).unwrap()).as_deref(), Some(NO_CHARACTERS));
        let mut s = begun_book();
        s.formats.output = "wav".into();
        let chapters = &mut s.book.draft.as_mut().unwrap().chapters;
        (chapters[1].est_s, chapters[3].est_s) = (90_000.0, 40_000.0);
        assert_eq!(refuses(&s, &order(&s).unwrap()), None, "the book's own format is MP3, and the first one is read");
        s.book.settings.as_mut().unwrap().1["output_format"] = json!("wav");
        let why = "The chapter \"Part\" is too long for the cloud. Deselect it, or read it here.";
        assert_eq!(refuses(&s, &order(&s).unwrap()).as_deref(), Some(why));
    }

    #[test]
    fn a_book_of_personal_mode_has_no_place_to_choose() {
        let _heavy = heavy();
        let mut s = begun_book();
        s.book.project.as_mut().unwrap().license = None;
        assert!(order(&s).is_none() && lacks(&s).is_none());
        let rt = window(s);
        assert!(!has(&rt, "where") && !has(&rt, "book-start"));
    }

    #[test]
    fn while_the_cloud_reads_a_book_it_is_marked_and_not_read_here() {
        let _heavy = heavy();
        let mut s = begun_book();
        send_begun(&mut s);
        s.book.m4b = true;
        s.book.project.as_mut().unwrap().chapter_list[0].status = "done".into();
        let mut rt = window(s);
        assert_eq!(said(&rt, "book-ready"), ["The cloud is reading 2 chapters of this book"]);
        let bar = said(&rt, "book-bar").join(" ");
        assert!(bar.contains("Wait for it, or cancel it in the Queue.") && bar.contains(&t("cloud.m4b_here")), "{bar}");
        assert_eq!(bar.matches("The cloud is reading").count(), 1, "{bar}");
        let marks = |rt: &Runtime<AppState>| {
            let said = t("cloud.chapter_reads");
            let of =
                |key: &&str| rt.elements().iter().any(|e| e.path.ends_with(key) && e.label.as_ref() == Some(&said));
            ["book-state1", "book-state2", "book-new-state3"].iter().filter(|key| of(key)).copied().collect::<Vec<_>>()
        };
        assert_eq!(marks(&rt), ["book-state2", "book-new-state3"]);
        assert!(has(&rt, "book-play1") && !has(&rt, "book-redo1"));
        assert!(!rt.elements().iter().any(|e| e.text.as_ref() == Some(&t("book.locked"))), "no pause is offered");
        rt.update(|s, _| {
            s.shell.asked = Some(Vec::new());
            read_here(s);
            toggle_include(s, 1);
        });
        assert!(rt.state.book.draft.as_ref().unwrap().chapters[1].include);
        assert!(!rt.state.shell.asked.iter().flatten().any(|(method, _)| method.starts_with("book.")));
        rt.update(|s, _| {
            let id = s.queue.items[0].id;
            s.queue.away_mut(id, |away| {
                away.chapters.as_mut().unwrap().begun.as_mut().unwrap().taken.push("out-0000.mp3".into());
            });
            took(s, &taken_book(&["waiting", "done", "done"]));
        });
        draw(&mut rt);
        assert_eq!(said(&rt, "book-ready"), ["The cloud is reading 1 chapter of this book"]);
        assert!(marks(&rt) == ["book-new-state3"] && has(&rt, "book-play2"));
        rt.update(|s, _| s.queue.stopped(s.queue.items[0].id));
        draw(&mut rt);
        assert_eq!((said(&rt, "book-ready"), marks(&rt)), (vec![t("book.status_paused")], vec![]));
        assert_eq!(order(&rt.state).unwrap().parts(), [26_000], "the rest can be sent again");
    }

    #[test]
    fn resume_in_the_row_of_a_book_reads_here_though_the_cloud_is_chosen() {
        let mut s = begun_book();
        turn::heard(&mut s, "moby");
        s.queue.book_paused(s.queue.items[0].id, false);
        s.book.project.as_mut().unwrap().status = "paused".into();
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        choose(&mut s, 0);
        let local = s.queue.items[0].clone();
        turn::resume(&mut s, &local);
        assert_eq!((made(&s).0, turn::starting(&s)), (0, true), "{:?}", toasts(&s));
    }

    #[test]
    fn a_paused_row_does_not_go_on_with_a_book_that_the_cloud_reads() {
        for is_open in [true, false] {
            let mut s = begun_book();
            turn::heard(&mut s, "moby");
            s.queue.book_paused(s.queue.items[0].id, false);
            s.book.project.as_mut().unwrap().status = "paused".into();
            let local = s.queue.items[0].clone();
            assert_eq!((local.book.is_some(), turn::cannot_resume(&s, &local)), (true, None));
            s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
            choose(&mut s, 0);
            read_book(&mut s);
            assert_eq!(made(&s), (1, false));
            if !is_open {
                s.book.draft = None;
            }
            assert_eq!(turn::cannot_resume(&s, &local), Some(t("cloud.book_reads")));
            let cloud = s.queue.items.iter().find(|i| i.away.is_some()).unwrap().id;
            s.queue.stopped(cloud);
            assert_eq!(turn::cannot_resume(&s, &local), None);
        }
    }

    #[test]
    fn a_chapter_left_out_of_a_begun_book_does_not_hold_its_m4b_up() {
        let _heavy = heavy();
        let mut s = begun_book();
        s.book.m4b = true;
        s.book.draft.as_mut().unwrap().chapters[0].include = true;
        assert_eq!(says(&s), Some(t("cloud.m4b_here")));
        s.book.draft.as_mut().unwrap().chapters[0].include = false;
        assert_eq!(says(&s), Some(t("cloud.m4b_here")));
        s.shell.asked = Some(Vec::new());
        send_begun(&mut s);
        assert_eq!(s.queue.items[0].begun().unwrap().left_out, 0);
        let told: Vec<_> = s.shell.asked.iter().flatten().filter(|(method, _)| method == "book.settings").collect();
        assert_eq!((told.len(), &told[0].1["skip"]), (1, &json!([0])), "the engine reads the others only");
        let bar = |rt: &Runtime<AppState>| said(rt, "book-bar").join(" ");
        let mut rt = window(s);
        assert!(bar(&rt).contains(&t("cloud.m4b_here")), "{}", bar(&rt));
        rt.update(|s, _| {
            s.speak.in_cloud = false;
            s.queue.stopped(s.queue.items[0].id);
            took(s, &taken_book(&["waiting", "done", "done"]));
            s.book.draft.as_mut().unwrap().chapters.truncate(3);
        });
        draw(&mut rt);
        assert_eq!(draft_status(&rt.state).0, t("book.status_paused"));
        assert!(bar(&rt).contains("Only the M4B is missing."), "{}", bar(&rt));
        rt.update(|s, _| s.book.draft.as_mut().unwrap().chapters[0].include = true);
        assert_eq!(read_blocker(&rt.state), None);
        assert_eq!(unread(&rt.state).len(), 1);
    }

    #[test]
    fn a_book_that_cannot_be_opened_is_asked_for_again_and_says_why() {
        let mut s = begun_book();
        s.book.settings = None;
        s.shell.asked = Some(Vec::new());
        let gets = |s: &AppState| s.shell.asked.iter().flatten().filter(|(method, _)| method == "book.get").count();
        let answers = |s: &mut AppState, result: Result<Value, protocol::EngineError>| {
            let id = s.book.link_req.expect("the book is asked for");
            on_engine(s, &EngineMsg::Response { id, result });
        };
        let why = |s: &AppState| request(s).err();
        let opening = Some(t("modules.busy_opening").into());
        let broken = protocol::EngineError::new("internal", "The disk cannot be read.");
        link_book(&mut s);
        for time in 1..=3 {
            assert_eq!((gets(&s), why(&s)), (time, opening.clone()));
            answers(&mut s, Err(broken.clone()));
            settle(&mut s);
            assert_eq!(gets(&s), time, "not at once");
            s.shell.now = due(&s).expect("the app wakes for it");
            settle(&mut s);
        }
        assert_eq!((gets(&s), why(&s)), (4, Some(friendly(&broken).into())));
        on_engine(&mut s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
        assert!(s.book.relink, "the next engine is asked");
        link_book(&mut s);
        let mut book = taken_book(&["waiting", "done", "partial"]);
        book["settings"] = settings_told(false);
        answers(&mut s, Ok(book));
        assert!(why(&s) != opening && due(&s).is_none(), "{:?}", why(&s));
    }

    #[test]
    fn a_book_that_wants_its_m4b_names_the_chapters_it_lacks() {
        let _heavy = heavy();
        let mut s = begun_book();
        s.book.m4b = true;
        s.book.settings = Some(("moby".into(), settings_told(true)));
        send_begun(&mut s);
        s.queue.stopped(s.queue.items[0].id);
        took(&mut s, &taken_book(&["done", "done", "done"]));
        s.book.settings = Some(("moby".into(), settings_told(true)));
        choose_here(&mut s);
        let mut rt = window(s);
        let bar = |rt: &Runtime<AppState>| said(rt, "book-bar").join(" ");
        let lacks = "Chapter 4 is not read yet. The M4B is made when the selected chapters are read.";
        assert!(bar(&rt).contains(lacks), "{}", bar(&rt));
        rt.update(|s, _| choose(s, 0));
        draw(&mut rt);
        assert!(
            bar(&rt).contains("Chapter 4 is not read yet. This computer makes the M4B at the end."),
            "{}",
            bar(&rt)
        );
        rt.update(|s, _| {
            choose_here(s);
            toggle_include(s, 3);
        });
        draw(&mut rt);
        assert!(bar(&rt).contains("Only the M4B is missing."), "{}", bar(&rt));
    }

    #[test]
    fn without_aac_no_m4b_is_promised_before_the_book_is_sent() {
        let mut s = begun_book();
        s.book.m4b = true;
        s.formats.export.retain(|format| format != "m4a");
        let why = "The M4B needs ffmpeg with AAC. This computer does not have it.";
        s.book.draft.as_mut().unwrap().chapters[0].include = true;
        assert_eq!(says(&s).as_deref(), Some(why));
        s.book.draft.as_mut().unwrap().chapters[0].include = false;
        assert_eq!(says(&s).as_deref(), Some(why));
    }

    /// The engine's book with chapters of these states.
    fn taken_book(states: &[&str]) -> Value {
        let is_done = states.iter().all(|state| *state == "done");
        let rows: Vec<Value> = (0..).zip(states).map(|(index, state)| json!(row(index, state))).collect();
        json!({
            "id": "moby", "title": "Moby-Dick", "status": if is_done { "done" } else { "paused" }, "licence": LICENSE,
            "chapters": rows.len(), "chapters_done": states.iter().filter(|state| **state == "done").count(),
            "chapter_list": rows,
        })
    }

    #[test]
    fn a_book_whose_last_chapter_came_from_the_cloud_is_finished() {
        let _heavy = heavy();
        let mut s = begun_book();
        took(&mut s, &taken_book(&["done", "done", "done"]));
        let texts = s.book.draft.as_ref().unwrap().chapters[..3].iter();
        s.book.draft.as_mut().unwrap().chapters = texts.cloned().collect();
        assert_eq!(draft_status(&s).0, t("book.status_finished"));
        assert_eq!(read_blocker(&s), Some(t("book.all_selected_read")));
    }

    #[test]
    fn a_book_started_in_this_run_is_asked_for_its_settings_when_it_pauses() {
        let asked = |s: &AppState| {
            let all = s.shell.asked.iter().flatten();
            all.filter(|(method, params)| method == "book.get" && params.get("text").is_none()).count()
        };
        for is_open in [true, false] {
            let mut s = begun_book();
            s.book.settings = None;
            if !is_open {
                cloud::demo_closed(&mut s);
            }
            s.book.project.as_mut().unwrap().status = "running".into();
            settle(&mut s);
            assert_eq!(asked(&s), 0);
            s.book.project.as_mut().unwrap().status = "paused".into();
            settle(&mut s);
            settle(&mut s);
            assert_eq!((asked(&s), read_blocker(&s)), (is_open.into(), None), "it can go on here meanwhile");
            if let Some((req, _)) = s.book.settings_req.clone() {
                assert!(order(&s).is_none());
                on_response(&mut s, req, &Ok(json!({ "id": "moby", "settings": settings_told(false) })));
                assert!(order(&s).is_some());
            }
        }
    }

    #[test]
    fn what_this_computer_reads_does_not_stop_a_send() {
        let _heavy = heavy();
        let mut s = chosen();
        s.book.project = Some(BookSummary { id: "other".into(), status: "running".into(), ..Default::default() });
        let mut rt = window(s);
        let bar = said(&rt, "book-bar");
        assert!(bar.iter().any(|said| said.starts_with("Read by")), "{bar:?}");
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (1, false));
    }

    #[test]
    fn the_menu_has_the_time_here_and_an_offer_for_each_speed_and_asks_only_when_opened() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        s.book.draft.as_mut().unwrap().chapters.iter_mut().for_each(|c| c.est_s = 1_200.0);
        let preset = preset(&s, Job::Book);
        s.book.rates.insert(preset, 0.5);
        let mut rt = window(s);
        assert_eq!(rt.state.cloud.asked, 0);
        click(&mut rt, "where");
        assert_eq!(rt.state.cloud.asked, 1);
        assert_eq!(said(&rt, "book-where-here"), ["This computer", "free", "about 30\u{a0}min"]);
        assert_eq!(
            said(&rt, "book-where-cloud-0"),
            ["Cloud", "1,120 credits", "about 5\u{a0}min", "start 2\u{a0}min", "work 3\u{a0}min"]
        );
        assert_eq!(said(&rt, "book-where-cloud-1")[1], "2,240 credits");
        assert!(!has(&rt, "book-where-cloud-2"), "three chapters keep three machines busy at most");
        assert!(!has(&rt, "book-where-note") && under(&rt).is_empty());
    }

    #[test]
    fn a_book_in_one_file_has_one_speed_and_the_menu_says_why() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        s.book.m4b = true;
        let mut rt = window(s);
        click(&mut rt, "where");
        assert!(has(&rt, "book-where-cloud-0") && !has(&rt, "book-where-cloud-1"));
        assert_eq!(said(&rt, "book-where-under"), [ONE_MACHINE]);
    }

    #[test]
    fn the_bar_names_the_m4b_only_when_one_is_to_be_made() {
        let _heavy = heavy();
        let mut rt = window(chosen());
        for m4b in [false, true] {
            rt.update(|s, _| s.book.m4b = m4b);
            draw(&mut rt);
            let bar = said(&rt, "book-bar").join(" ");
            assert_eq!((bar.contains("one per chapter"), bar.contains("one M4B audiobook")), (true, m4b), "{bar}");
        }
    }

    #[test]
    fn the_bar_names_the_language_of_the_book_and_not_of_the_voice() {
        let _heavy = heavy();
        let mut s = chosen();
        let voice = shell::active_voice(&s).unwrap().id.clone();
        s.speak.languages.insert(voice, "uk".into());
        s.book.draft.as_mut().unwrap().file.language = "en".into();
        assert_eq!(super::super::speak::language(&s), "uk");
        let bar = said(&window(s), "book-bar").join(" ");
        assert!(bar.contains("in English") && !bar.contains("Ukrainian"), "{bar}");
    }

    const AGAIN: &str = "This book is already in the Queue.";

    /// The line under the offers, without the one of a book of three chapters.
    fn under(rt: &Runtime<AppState>) -> Vec<String> {
        let few = tn("cloud.few_chapters", 3, &[]);
        let said = said(rt, "book-where-under").into_iter().map(|said| said.replace(&few, "").trim().to_owned());
        said.filter(|said| !said.is_empty()).collect()
    }

    /// Sends the draft, and gives [`under`] of the next menu.
    fn sent_and_opened(rt: &mut Runtime<AppState>, then: impl FnOnce(&mut AppState)) -> Vec<String> {
        click(rt, "book-start");
        assert_eq!(made(&rt.state), (1, false));
        rt.update(|s, _| then(s));
        click(rt, "where");
        under(rt)
    }

    #[test]
    fn a_draft_that_is_sent_twice_says_that_it_is_in_the_queue_and_is_still_sent() {
        let _heavy = heavy();
        let mut rt = window(ready(SIZES));
        rt.update(|s, _| {
            s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        });
        click(&mut rt, "where");
        assert!(under(&rt).is_empty(), "the first time");
        click(&mut rt, "book-where-cloud-0");
        assert_eq!(sent_and_opened(&mut rt, |_| ()), [AGAIN]);
        click(&mut rt, "book-where-cloud-0");
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (2, false), "a second copy may be wanted");
        let first = rt.state.queue.items[0].id;
        rt.update(|s, _| {
            s.queue.failed(first, "This took too long in the cloud.".into());
            queue::demo_came(s, first, 2, 3);
        });
        click(&mut rt, "where");
        assert_eq!(under(&rt), [AGAIN], "the newest one is being made");
    }

    #[test]
    fn a_second_press_does_not_pay_for_the_same_book_again() {
        let _heavy = heavy();
        let word = |s: &AppState| {
            let entry = book_entries(s).into_iter().find(|e| e.current).unwrap();
            assert_eq!(entry.word, draft_status(s).0);
            entry.word
        };
        let mut s = chosen();
        s.speak.in_cloud = true;
        let mut rt = window(s);
        assert_eq!(word(&rt.state), t("book.status_draft"));
        click(&mut rt, "book-start");
        assert_eq!((made(&rt.state), word(&rt.state)), ((1, false), t("book.in_queue")));
        assert_eq!(said(&rt, "book-start"), ["Send to the cloud · 1,120 credits"], "the cloud stays chosen");
        for _ in 0..2 {
            click(&mut rt, "book-start");
            assert_eq!((made(&rt.state), toasts(&rt.state)), ((1, false), vec![AGAIN]));
            assert_eq!((rt.state.book.chooser.choosing, under(&rt)), (true, vec![AGAIN.to_owned()]));
            rt.update(|s, _| s.book.chooser.choosing = false);
            draw(&mut rt);
        }
        let id = rt.state.queue.items[0].id;
        rt.update(|s, _| s.queue.away_book_done(id));
        assert_eq!(word(&rt.state), t("book.status_finished"));
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (1, false));
        click(&mut rt, "book-where-cloud-0");
        assert_eq!(made(&rt.state), (1, false), "a place is only chosen");
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (2, false));

        let mut rt = window(chosen());
        click(&mut rt, "book-start");
        for (came, said) in [(2, "book.status_in_progress"), (0, "book.status_draft")] {
            rt.update(|s, _| {
                let id = s.queue.items[0].id;
                s.queue.failed(id, "This took too long in the cloud.".into());
                queue::demo_came(s, id, came, 3);
            });
            assert_eq!(word(&rt.state), t(said));
        }
        choose(&mut rt.state, 0);
        draw(&mut rt);
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (2, false), "nothing came of the first");
    }

    #[test]
    fn a_book_that_ended_part_way_says_how_many_chapters_arrived() {
        let _heavy = heavy();
        let came = |came| {
            move |s: &mut AppState| {
                let id = s.queue.items[0].id;
                s.queue.failed(id, "This took too long in the cloud.".into());
                queue::demo_came(s, id, came, 3);
            }
        };
        let said = format!("{AGAIN} 2 of 3 chapters arrived.");
        assert_eq!(sent_and_opened(&mut window(chosen()), came(2)), [said.as_str()]);
        assert!(sent_and_opened(&mut window(chosen()), came(0)).is_empty(), "nothing came of it");
        let done = |s: &mut AppState| s.queue.away_book_done(s.queue.items[0].id);
        assert_eq!(sent_and_opened(&mut window(chosen()), done), [AGAIN]);
        let mut rt = window(chosen());
        assert_eq!(sent_and_opened(&mut rt, came(2)).len(), 1);
        rt.update(|s, _| s.book.m4b = true);
        draw(&mut rt);
        assert_eq!(self::said(&rt, "book-where-under"), [format!("{said} {ONE_MACHINE}")]);
        rt.update(|s, _| (s.book.m4b, s.book.draft.as_mut().unwrap().chapters[1].include) = (false, false));
        draw(&mut rt);
        assert!(!under(&rt).concat().contains(AGAIN), "other chapters are another book");
    }

    #[test]
    fn a_book_that_the_cloud_cannot_make_has_only_this_computer_and_the_reason() {
        let _heavy = heavy();
        type Change = (fn(&mut AppState), &'static str);
        let changes: [Change; 5] = [
            (|s| s.book.voices = 2, NO_CHARACTERS),
            (|s| s.book.draft.as_mut().unwrap().chapters[1].est_s = 17_044.0, TOO_LONG),
            (|s| s.cloud.prices.as_mut().unwrap().rows[1].max_units = 55_999, TOO_LARGE),
            (
                |s| {
                    let draft = s.book.draft.as_mut().unwrap();
                    draft.chapters[1].text = "word ".repeat(400);
                    draft.chapters = vec![draft.chapters[1].clone(); cloud::MOST_CHAPTERS + 1];
                    s.cloud.prices.as_mut().unwrap().rows[1].max_units = u64::MAX;
                },
                TOO_LARGE,
            ),
            (
                |s| {
                    s.book.m4b = true;
                    lengthen(s);
                },
                TOO_LARGE,
            ),
        ];
        for (at, (change, why)) in changes.into_iter().enumerate() {
            let mut s = ready(SIZES);
            change(&mut s);
            let mut rt = window(s);
            click(&mut rt, "where");
            assert!(has(&rt, "book-where-here"), "{at}");
            assert_eq!(said(&rt, "book-where-cloud-0"), ["Cloud"], "{at}");
            assert_eq!((said(&rt, "book-where-note"), rt.state.cloud.asked), (vec![why.to_owned()], 0), "{at}");
        }
    }

    #[test]
    fn a_book_that_grew_past_the_limit_is_not_sent() {
        let mut s = chosen();
        s.book.voices = 2;
        read_book(&mut s);
        assert_eq!((made(&s), toasts(&s)), ((0, false), vec![NO_CHARACTERS]));
        assert!(s.book.chooser.choosing);
    }

    #[test]
    fn a_book_past_a_limit_is_refused_without_a_new_frame_and_again_as_it_is_added() {
        let changes: [fn(&mut AppState); 2] =
            [lengthen, |s| s.cloud.prices.as_mut().unwrap().rows[1].max_units = 55_999];
        for (at, change) in changes.into_iter().enumerate() {
            for is_pressed_before in [false, true] {
                let mut s = ready(SIZES);
                s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
                s.book.m4b = true;
                choose(&mut s, 0);
                if is_pressed_before {
                    let order = order(&s);
                    let pressed = chooser::pressed(&mut s, chooser, false).unwrap();
                    let Press::Cloud(go) = pressed.go(&mut s, order.as_ref()) else { panic!("{at}") };
                    let (new, draft) = cloud_job(&s).unwrap();
                    change(&mut s);
                    chooser::send(&mut s, go, new, draft);
                } else {
                    change(&mut s);
                    read_book(&mut s);
                }
                assert_eq!((made(&s), toasts(&s)), ((0, false), vec![TOO_LARGE]), "{at} {is_pressed_before}");
            }
        }
    }

    #[test]
    fn a_chapter_too_long_for_one_file_is_named_with_what_to_do() {
        const SPLIT: &str = "The chapter \"Part\" is too long for the cloud. Split it.";
        for (format, est_s, speed, why) in [
            ("wav", 17_044.0, 1.0, Some(TOO_LONG)),
            ("flac", 17_044.0, 1.0, Some(TOO_LONG)),
            ("aiff", 17_044.0, 1.0, Some(TOO_LONG)),
            ("aiff", 17_043.0, 1.0, None),
            ("wav", 20_000.0, 1.25, None),
            ("wav", 14_000.0, 0.8, Some(TOO_LONG)),
            ("wav", 37_600.0, 1.0, Some(SPLIT)),
            ("mp3", 37_580.0, 1.0, None),
            ("mp3", 37_600.0, 1.0, Some(SPLIT)),
            ("m4a", 37_600.0, 1.0, Some(SPLIT)),
        ] {
            let mut s = ready(SIZES);
            (s.formats.output, s.speak.speed) = (format.into(), speed);
            s.book.draft.as_mut().unwrap().chapters[2].est_s = est_s;
            assert_eq!(refuses(&s, &order(&s).unwrap()).as_deref(), why, "{format} {est_s} {speed}");
        }
    }

    #[test]
    fn a_long_novels_chapter_is_judged_by_its_length_and_not_by_its_letters() {
        let long = |format: &str, chars: usize, est_s: f32| {
            let mut s = ready(SIZES);
            s.formats.output = format.into();
            let chapter = &mut s.book.draft.as_mut().unwrap().chapters[1];
            (chapter.text, chapter.est_s) = ("a".repeat(chars - 4), est_s);
            refuses(&s, &order(&s).unwrap())
        };
        assert_eq!(long("wav", 200_000, 13_000.0), None);
        // Without an estimate the letters are all there is.
        assert_eq!(long("wav", 58_434, 0.0), None);
        assert_eq!(long("wav", 58_435, 0.0).as_deref(), Some(TOO_LONG));
        assert_eq!(long("mp3", 128_849, 0.0), None);
        assert!(long("mp3", 128_850, 0.0).is_some());
    }

    #[test]
    fn a_refused_book_keeps_no_price_on_its_chip_and_button() {
        let mut s = chosen();
        s.book.voices = 2;
        let bar = s.book.chooser.bar(&s, Palette::new(), order(&s).as_ref(), false);
        assert!(bar.chip.is_some() && bar.send.is_none());
        let _heavy = heavy();
        let mut rt = window(chosen());
        rt.update(|s, _| s.book.voices = 2);
        rt.poll = None;
        rt.frame(0.02);
        assert_eq!((said(&rt, "where"), said(&rt, "book-start")), (vec!["Cloud".into()], vec![t("book.read")]));
    }

    #[test]
    fn a_book_is_not_sent_while_the_data_folder_is_being_moved() {
        let mut s = chosen();
        crate::ui::relocate::demo_picking(&mut s);
        read_book(&mut s);
        assert_eq!((made(&s), toasts(&s)), ((0, false), vec!["Moving your data…"]));
        assert_eq!(s.book.chooser.place(), Where::Cloud { tier: 0 }, "the choice stays");
    }

    #[test]
    fn a_choice_does_not_hold_for_a_book_that_the_cloud_cannot_make() {
        let mut s = chosen();
        s.book.voices = 2;
        settle(&mut s);
        assert_eq!(s.book.chooser.place(), Where::Here);
    }

    #[test]
    fn a_press_on_start_as_a_reading_begins_does_nothing() {
        let _heavy = heavy();
        let mut rt = window(ready(SIZES));
        rt.update(|s, _| {
            reads_here(s, true);
            s.shell.asked = Some(Vec::new());
            read_book(s);
        });
        assert_eq!((&rt.state.shell.asked, toasts(&rt.state)), (&Some(vec![]), vec![]));
    }

    #[test]
    fn start_with_the_cloud_chosen_adds_a_book_item_without_its_text_in_the_queue_file() {
        let _heavy = heavy();
        let mut rt = window(chosen());
        assert_eq!(said(&rt, "where"), ["Cloud · 1,120 credits"]);
        assert_eq!(said(&rt, "book-start"), ["Send to the cloud · 1,120 credits"]);
        click(&mut rt, "book-start");
        let s = &rt.state;
        assert_eq!(made(s), (1, false));
        let item = &s.queue.items[0];
        assert_eq!((item.kind, item.text.as_str(), &item.params), (queue::Kind::Book, "Moby-Dick", &Value::Null));
        let away = item.away.as_ref().unwrap();
        assert_eq!((away.credits, away.tier, away.parts, away.model.as_str()), (1_120, 0, 3, "zonos"));
        assert_eq!(Some(item.voice_id.as_str()), role_voice(s, Role::Narrator).map(|v| v.id.as_str()));
        assert!(!serde_json::to_string(&s.queue.file()).unwrap().contains("aaaa"));
        assert!(toasts(s).is_empty(), "the server has not answered");
        assert!(s.book.draft.is_some() && s.book.project.is_none());
    }

    #[test]
    fn a_row_of_the_queue_asks_for_what_the_screen_would_have_sent() {
        let mut s = chosen();
        let (_, by_screen) = cloud_job(&s).unwrap();
        s.queue.set_paused(true);
        start(&mut s);
        let item = s.queue.items.last().unwrap();
        let by_row = queue::to_cloud::draft(&s, item, &by_screen.model).unwrap();
        assert_eq!((by_row.recipe, by_row.parts), (by_screen.recipe, by_screen.parts));
    }

    #[test]
    fn a_chapter_title_that_is_being_typed_is_kept_and_the_cloud_is_chosen_again() {
        let mut s = chosen();
        s.book.renaming = Some((1, TextEdit::new("Port")));
        read_book(&mut s);
        assert_eq!((made(&s), toasts(&s), s.book.renaming.is_none()), ((0, false), vec![ORDER_CHANGED], true));
        assert_eq!(s.book.draft.as_ref().unwrap().chapters[1].title, "Port");
        assert_eq!((s.book.chooser.place(), s.book.chooser.choosing), (Where::Here, true));
        s.book.chooser.choosing = false;
        choose(&mut s, 0);
        read_book(&mut s);
        assert_eq!(made(&s), (1, false));

        let mut s = chosen();
        s.book.renaming = Some((1, TextEdit::new("Part")));
        read_book(&mut s);
        assert_eq!(made(&s), (1, false), "the same title");
    }

    #[test]
    fn what_changed_before_the_click_at_the_same_price_is_not_sent() {
        let _heavy = heavy();
        type Change = fn(&mut AppState);
        let changes: [(&str, Change); 6] = [
            ("selection", |s| {
                let chapters = &mut s.book.draft.as_mut().unwrap().chapters;
                (chapters[0].title, chapters[0].text) = (chapters[1].title.clone(), "b".repeat(9_996));
                (chapters[0].include, chapters[1].include) = (true, false);
            }),
            ("voice", |s| crate::ui::voices::select(s, "pro")),
            ("model", |s| s.speak.cloud_model = "chatterbox".into()),
            ("language", |s| s.book.draft.as_mut().unwrap().file.language = "de".into()),
            ("setting", |s| s.speak.speed = 1.1),
            ("text", |s| s.book.draft.as_mut().unwrap().chapters[1].title = "Port".into()),
        ];
        for (what, change) in changes {
            for drawn in [false, true] {
                let mut s = chosen();
                let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
                rows.push(rows[1].clone());
                rows.last_mut().unwrap().model = "chatterbox".into();
                let mut rt = window(s);
                let before = order(&rt.state).unwrap();
                rt.update(|s, _| {
                    change(s);
                    shell::settle(s, &mut Tx::default());
                });
                let after = order(&rt.state).unwrap();
                assert_eq!((before != after, before.parts()), (true, after.parts()), "{what}");
                if drawn {
                    rt.frame(0.02);
                }
                rt.update(|s, _| read_book(s));
                let was = (made(&rt.state), toasts(&rt.state));
                let said = if drawn { vec![] } else { vec![ORDER_CHANGED] };
                assert_eq!(was, ((0, false), said), "{what} {drawn}");
            }
        }
    }

    #[test]
    fn a_yes_in_the_consent_sends_this_book_for_the_credits_it_named() {
        let _heavy = heavy();
        let mut s = chosen();
        s.settings.cloud_consent.clear();
        choose(&mut s, 1);
        let mut rt = window(s);
        click(&mut rt, "book-start");
        assert_eq!(made(&rt.state), (0, false));
        let consent = said(&rt, "cloud-consent");
        assert!(consent[1].starts_with("The book's text") && consent.contains(&"2,240 credits".into()), "{consent:?}");
        click(&mut rt, "cloud-consent-no");
        assert_eq!(made(&rt.state), (0, false));
        click(&mut rt, "book-start");
        click(&mut rt, "cloud-consent-yes");
        assert_eq!(made(&rt.state), (1, false));
        let item = &rt.state.queue.items[0];
        assert_eq!((item.kind, item.away.as_ref().unwrap().credits), (queue::Kind::Book, 2_240));
    }

    #[test]
    fn a_press_after_the_price_changed_sends_nothing() {
        let _heavy = heavy();
        let mut rt = window(chosen());
        rt.update(|s, _| {
            s.cloud.prices.as_mut().unwrap().rows[1].per_million[0] = 30_000;
            read_book(s);
        });
        assert_eq!((made(&rt.state), toasts(&rt.state)), ((0, false), vec![PRICE_CHANGED]));
        assert!(rt.state.book.chooser.choosing);
    }

    #[test]
    fn a_double_press_sends_once_and_starts_nothing_here() {
        let _heavy = heavy();
        let mut rt = window(chosen());
        rt.update(|s, _| {
            read_book(s);
            read_book(s);
        });
        assert_eq!(made(&rt.state), (1, false));
        rt.frame(0.02);
        rt.update(|s, _| read_book(s));
        assert_eq!(made(&rt.state), (1, false), "the button is another one now");
    }

    fn center(rt: &Runtime<AppState>, key: &str) -> [f32; 2] {
        let all = rt.elements();
        let found = all.iter().find(|e| e.path.rsplit('/').next() == Some(key)).unwrap_or_else(|| panic!("no {key}"));
        let [x, y, w, h] = found.rect;
        [x + w / 2.0, y + h / 2.0]
    }

    fn click_at(rt: &mut Runtime<AppState>, [x, y]: [f32; 2]) {
        rt.pointer_move(x, y);
        rt.pointer_down(x, y);
        rt.pointer_up(x, y);
    }

    /// The draft's own book is being read here; it ends, and the draft is one to read again.
    #[test]
    fn a_press_on_pause_as_the_book_ends_sends_and_starts_nothing() {
        let _heavy = heavy();
        for drawn in [false, true] {
            let mut s = chosen();
            reads_here(&mut s, true);
            let mut rt = window(s);
            assert_eq!(said(&rt, "where"), ["Cloud"]);
            let pause = center(&rt, "book-pause");
            rt.update(|s, _| {
                reads_here(s, false);
                shell::settle(s, &mut Tx::default());
            });
            if drawn {
                rt.frame(0.02);
            }
            click_at(&mut rt, pause);
            rt.frame(0.02);
            rt.update(|s, _| read_book(s));
            assert_eq!(made(&rt.state), (0, false), "{drawn}");
            // Where Pause was is the chip now: its menu asks for nothing to be made.
            rt.update(|s, _| s.book.chooser.choosing = false);
            draw(&mut rt);
            click(&mut rt, "book-start");
            assert_eq!(made(&rt.state), (1, false), "the button is there");
        }
    }

    fn reads_here(s: &mut AppState, on: bool) {
        let license = Some(LICENSE.into());
        let book = BookSummary { id: "moby".into(), status: "running".into(), license, ..Default::default() };
        s.book.draft.as_mut().unwrap().book_id = on.then(|| "moby".into());
        s.book.project = on.then_some(book);
        s.book.recent.clear();
    }

    #[test]
    fn a_book_that_waits_for_this_computer_is_not_sent() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        s.queue.set_paused(true);
        s.speak.in_cloud = false;
        read_book(&mut s);
        s.speak.in_cloud = true;
        assert!(turn::waits(&s) && order(&s).is_none());
        let mut rt = window(s);
        assert!(has(&rt, "book-unqueue") && !has(&rt, "where") && !has(&rt, "book-start"));
        rt.update(|s, _| read_book(s));
        assert_eq!((made(&rt.state), rt.state.queue.items.len()), ((0, false), 1));
        click(&mut rt, "book-unqueue");
        assert!(has(&rt, "where") && has(&rt, "book-start"));
    }

    #[test]
    fn the_choice_and_the_menu_go_when_the_bar_is_not_on_the_screen() {
        let leaves: [fn(&mut AppState); 3] =
            [|s| s.screen = Screen::Queue, |s| s.book.shown = false, |s| s.book.draft = None];
        for (at, leave) in leaves.into_iter().enumerate() {
            let mut s = chosen();
            s.book.chooser.choosing = true;
            assert!(where_overlay(&s, Palette::new()).is_some());
            leave(&mut s);
            assert!(where_overlay(&s, Palette::new()).is_none(), "{at}");
            settle(&mut s);
            assert_eq!((s.book.chooser.place(), s.book.chooser.choosing), (Where::Here, false), "{at}");
        }
    }

    #[test]
    fn a_book_for_the_cloud_says_beside_its_button_that_no_card_is_free() {
        let _heavy = heavy();
        let why = t("cloud.no_card");
        for is_begun in [false, true] {
            let mut s = ready(SIZES);
            if is_begun {
                begin(&mut s);
            }
            let mut rt = window(s);
            assert!(!said(&rt, "book-bar").contains(&why), "{is_begun}");
            rt.update(|s, _| cloud::demo_supply(s, Some(Supply { workers: 0, usual_s: None })));
            draw(&mut rt);
            assert!(!rt.state.book.chooser.choosing && said(&rt, "book-bar").contains(&why), "{is_begun}");
        }
    }

    #[test]
    fn a_sent_book_says_where_it_is() {
        let _heavy = heavy();
        let mut s = ready(SIZES);
        scene_sent(&mut s, queue::Phase::Starting);
        let rt = window(s);
        let waits = "Waiting for a free graphics card · 1,240 credits are held until it starts";
        assert_eq!(said(&rt, "sent-state"), [waits]);
    }

    #[test]
    fn speaks_choice_and_the_books_are_two() {
        let mut s = chosen();
        s.book.shown = false;
        crate::ui::speak::scene_where_menu(&mut s);
        assert_ne!(s.speak.chooser.place(), Where::Here);
        s.speak.chooser.choosing = false;
        (s.book.shown, s.screen) = (true, Screen::Speak);
        settle(&mut s);
        assert_eq!(s.book.chooser.place(), Where::Cloud { tier: 0 });
    }

    #[test]
    fn scene_separators_count_and_send_with_book_start() {
        let mut s = AppState::default();
        scene_imported(&mut s);
        if let Some(d) = s.book.draft.as_mut() {
            d.chapters[0].include = true;
            d.chapters[0].text = "Scene one.\n\n[pause]\n\nScene two.\n\noOo\n\nScene three.".into();
            d.chapters[0].breaks = OnceLock::new();
        }
        let d = s.book.draft.as_ref().unwrap();
        assert_eq!(count_scene_breaks(&d.chapters, d.scene_pauses, &d.scene_separators), (1, 1));
        s.book.scene_sep_input = Some(TextEdit::new("oOo"));
        commit_scene_sep(&mut s);
        let d = s.book.draft.as_ref().unwrap();
        assert_eq!(d.scene_separators, vec!["oOo"]);
        assert_eq!(count_scene_breaks(&d.chapters, d.scene_pauses, &d.scene_separators), (2, 1));
        let (_, params) = start_request(&s, "auto").expect("start request");
        assert_eq!(params["scene_separators"], json!(["oOo"]));

        toggle_scene_pauses(&mut s);
        let d = s.book.draft.as_ref().unwrap();
        assert!(!d.scene_pauses);
        assert_eq!(count_scene_breaks(&d.chapters, d.scene_pauses, &d.scene_separators), (1, 1));
        let (_, params) = start_request(&s, "auto").expect("start request");
        assert_eq!(params["scene_pauses"], json!(false));

        remove_scene_sep(&mut s, 0);
        assert!(s.book.draft.as_ref().unwrap().scene_separators.is_empty());
        let mut out = json!({});
        output_now(&s, &mut out);
        assert_eq!(out["scene_separators"], json!([]));
        assert_eq!(out["scene_pauses"], json!(false));
    }

    #[test]
    fn text_key_ignores_pause_only_and_wordless_paragraphs() {
        let plain = "Scene one.\n\nScene two.";
        let with_pause = "Scene one.\n\n[pause]\n\nScene two.";
        let with_timed = "Scene one.\n\n[pause 4,5s]\n\nScene two.";
        let with_symbol = "Scene one.\n\n•\n\nScene two.";
        assert_eq!(text_key(plain), text_key(with_pause));
        assert_eq!(text_key(plain), text_key(with_timed));
        assert_eq!(text_key(plain), text_key(with_symbol));
    }
}
