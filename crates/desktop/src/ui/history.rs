//! Speak's and Redub's Results across restarts.

use super::components::Button;
use super::components::Tone;
use super::playbar;
use super::redub::Redub;
use super::shell;
use super::speak::Take;
use super::theme::Palette;
use super::trash::Kind;
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::engine::protocol::{self, OutputEntry, OutputsPage};
use crate::i18n::{t, tf};
use crate::state::AppState;
use rune::El;
use serde::Deserialize;
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::ffi::{OsStr, OsString};
use std::fs::DirEntry;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

const PAGE: usize = 50;
/// The most that one answer of the engine has.
const MOST: usize = 500;

/// What every answer and event of `parts.*` says of its result, and no other answer.
#[derive(Deserialize)]
struct Told {
    path: PathBuf,
    sha256: String,
    parts: String,
    takes: u32,
    /// Of two counts of the takes of a result, the one with the higher number is the newer. They start again with the
    /// engine.
    counted: u64,
}

impl Told {
    fn is_of(&self, path: &Path, sha256: Option<&String>) -> bool {
        same_file(&self.path, path) && sha256 == Some(&self.sha256)
    }
}

/// The newest count of the takes of a result.
struct Heard {
    told: Told,
    /// The newest request by then. A page that answers it or one before it can be older than the count.
    request: u64,
}

/// Results that ended while an answer was on its way, which can be from before that. Each by its file, or only the one
/// with this `sha256`.
#[derive(Default)]
pub(super) struct Ended(Vec<(PathBuf, Option<String>)>);

impl Ended {
    pub(super) fn add(&mut self, file: &Path, sha256: Option<&str>) {
        self.0.push((file.to_path_buf(), sha256.map(str::to_owned)));
    }

    pub(super) fn has(&self, entry: &OutputEntry) -> bool {
        self.0.iter().any(|(file, only)| same_file(file, &entry.path) && (only.is_none() || *only == entry.sha256))
    }
}

#[derive(Default)]
struct Listing {
    /// The `outputs.list` request waiting for its answer, and the time that it asks for results from before.
    req: Option<(u64, Option<f64>)>,
    /// The cards of results made since `req` was asked: its page can be from before their records.
    made: Vec<u64>,
    ended: Ended,
    listed: bool,
    /// The engine was not asked yet for every card that is loaded: in another mode it opens other results as parts.
    stale: bool,
    /// The engine has older results than the ones loaded.
    more: bool,
}

#[derive(Default)]
pub struct HistoryState {
    speak: Listing,
    redub: Listing,
    /// `outputs.play` requests waiting for their answer: (request id, list, result id).
    play: Vec<(u64, Kind, u64)>,
    /// One for each result.
    heard: Vec<Heard>,
    /// Opening Speak or Redub asks its list again, so files deleted on disk leave it.
    seen_screen: Option<crate::state::Screen>,
}

impl HistoryState {
    /// What was heard of a result that the page of this request can be older than.
    fn heard_since(&self, request: u64, path: &Path, sha256: Option<&String>) -> Option<&Told> {
        let heard = self.heard.iter().find(|heard| request <= heard.request && heard.told.is_of(path, sha256));
        heard.map(|heard| &heard.told)
    }

    fn listing(&mut self, kind: Kind) -> &mut Listing {
        match kind {
            Kind::Speak => &mut self.speak,
            Kind::Redub => &mut self.redub,
        }
    }

    fn get(&self, kind: Kind) -> &Listing {
        match kind {
            Kind::Speak => &self.speak,
            Kind::Redub => &self.redub,
        }
    }
}

fn kind_str(kind: Kind) -> &'static str {
    match kind {
        Kind::Speak => "speak",
        Kind::Redub => "redub",
    }
}

pub fn now_unix() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64())
}

pub fn has_older(s: &AppState, kind: Kind) -> bool {
    s.history.get(kind).more
}

/// When the results on the cards were made, but for those of which it is not known.
fn times(s: &AppState, kind: Kind) -> Vec<f64> {
    let mut times: Vec<_> = match kind {
        Kind::Speak => s.speak.takes.iter().map(|take| take.created).collect(),
        Kind::Redub => s.redub.history.iter().map(|result| result.created).collect(),
    };
    times.retain(|created| *created > 0.0);
    times
}

fn request(s: &mut AppState, kind: Kind, before: Option<f64>) {
    let loaded = || times(s, kind).into_iter().filter(|created| before.is_none_or(|before| *created < before)).count();
    let count = match before {
        _ if s.history.get(kind).stale => loaded().max(PAGE),
        // Those of the time where the last page ended come once more.
        Some(_) => loaded() + PAGE,
        None => PAGE,
    };
    let (m, p) = protocol::outputs_list(kind_str(kind), count.min(MOST) as u32, before);
    let req = shell::request(s, m, p);
    let l = s.history.listing(kind);
    l.req = req.map(|r| (r, before));
    l.made.clear();
    l.ended = Ended::default();
    l.listed = true;
}

/// Asks for the loaded results that the page did not tell of, which was asked for those from `before` and is not the
/// last one. It ended at the time `last`, which `told` of its results have.
fn go_on(s: &mut AppState, kind: Kind, before: Option<f64>, (last, told): (f64, usize)) {
    let next = Some(last.next_up()).filter(|next| Some(*next) != before);
    let times = times(s, kind);
    let left = times.iter().any(|created| *created < last)
        || next.is_some() && times.iter().filter(|created| **created == last).count() > told;
    s.history.listing(kind).stale = left;
    if left {
        request(s, kind, next.or(Some(last)));
    }
}

/// Does nothing while a page of this list is on its way.
pub fn refresh(s: &mut AppState, kind: Kind) {
    if s.history.get(kind).req.is_none() && shell::engine_ready(s) {
        request(s, kind, None);
    }
}

pub fn loading(s: &AppState, kind: Kind) -> bool {
    s.history.get(kind).req.is_some()
}

pub fn refresh_button(s: &AppState, p: Palette, kind: Kind) -> El {
    let b = super::components::icon_button(
        p,
        &format!("{}-refresh", kind_str(kind)),
        &super::components::icons::REFRESH,
        &t("history.reload"),
        move |s| refresh(s, kind),
    );
    if loading(s, kind) { b.opacity(0.5) } else { b }
}

pub fn show_older(s: &mut AppState, kind: Kind) {
    if s.history.get(kind).req.is_some() {
        return;
    }
    let times = times(s, kind);
    let oldest = times.iter().copied().reduce(f64::min);
    // Not every result of that time has to be loaded, but one answer has to have a new one.
    let gets_on = times.iter().filter(|created| Some(**created) == oldest).count() < MOST;
    request(s, kind, oldest.map(|oldest| if gets_on { oldest.next_up() } else { oldest }));
}

pub fn older_button(s: &AppState, p: Palette, kind: Kind) -> El {
    let loading = s.history.get(kind).req.is_some_and(|(_, before)| before.is_some());
    Button::new(if loading { t("history.loading") } else { t("history.show_older") })
        .ghost()
        .small()
        .key(format!("{}-older", kind_str(kind)))
        .disabled(loading)
        .on_press(move |s| show_older(s, kind))
        .build(p)
}

pub fn settle(s: &mut AppState) -> bool {
    if s.shell.scripted() || !shell::engine_ready(s) {
        return false;
    }
    if s.history.seen_screen != Some(s.screen) {
        s.history.seen_screen = Some(s.screen);
        let kind = match s.screen {
            crate::state::Screen::Speak => Some(Kind::Speak),
            crate::state::Screen::Redub => Some(Kind::Redub),
            _ => None,
        };
        if let Some(k) = kind {
            let l = s.history.listing(k);
            if l.req.is_none() {
                l.listed = false;
            }
        }
    }
    ask_lists(s);
    false
}

/// Asks for the lists that this engine was not asked for yet, or that the user came back to.
pub(super) fn ask_lists(s: &mut AppState) {
    for kind in [Kind::Speak, Kind::Redub] {
        if !s.history.get(kind).listed {
            request(s, kind, None);
        }
    }
}

pub(super) fn playable_now(play: &Path) -> bool {
    play.extension().is_some_and(|e| e.eq_ignore_ascii_case("wav")) && FullPath::full(play).is_ok_and(|p| p.is_file())
}

/// Not there for sure. While the results folder holds no file, its drive may only be away: the engine tells it by the
/// same rule.
fn is_gone(s: &AppState, file: &Path) -> bool {
    let missing = |file: FullPath| file.metadata().is_err_and(|e| e.kind() == ErrorKind::NotFound);
    let is_file = |(_, entry): (_, DirEntry)| entry.file_type().is_ok_and(|kind| kind.is_file());
    FullPath::full(file).is_ok_and(missing)
        && s.shell.data_dir.join("outputs").read_dir().is_ok_and(|mut files| files.any(is_file))
}

/// [`is_gone`], but a scene and most tests have no files.
pub(super) fn is_missing(s: &AppState, file: &Path) -> bool {
    !s.shell.scripted() && is_gone(s, file)
}

pub(super) fn written(path: &Path) -> Option<SystemTime> {
    FullPath::full(path).ok()?.metadata().ok()?.modified().ok()
}

/// `file` was written again since `play` was made of it, as by another program. The engine gives a copy the time of its
/// file, which FAT keeps to 2 s.
pub(super) fn older(play: &Path, file: &Path) -> bool {
    matches!((written(play), written(file)), (Some(play), Some(file)) if play + Duration::from_secs(2) < file)
}

/// When the result has no WAV to play (playback WAVs are emptied at every engine start) or it is of an earlier file, asks
/// the engine for one and returns true; the answer plays it. False when it can play at once.
pub fn fetch_play(s: &mut AppState, kind: Kind, id: u64, file: &Path, play: &Path) -> bool {
    if playbar::playing(s, play) || (playable_now(play) && !older(play, file)) {
        return false;
    }
    if is_missing(s, file) {
        drop_deleted(s, kind, id, file.to_path_buf());
        return true;
    }
    if s.history.play.iter().any(|(_, k, i)| *k == kind && *i == id) {
        return true;
    }
    let Some(file) = shell::checked(s, file) else { return true };
    super::parts::drop_play(s);
    let (m, p) = protocol::outputs_play(&file);
    match shell::request(s, m, p) {
        Some(req) => s.history.play.push((req, kind, id)),
        None => shell::toast(s, Tone::Danger, shell::engine_down(s, t("history.play_no_engine"))),
    }
    true
}

/// The engine's answer plays the result the user pressed.
pub(super) fn fetching_play(s: &AppState) -> bool {
    !s.history.play.is_empty()
}

/// Another sound was pressed since.
pub(super) fn forget_play(s: &mut AppState) {
    s.history.play.clear();
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Ready(_) => {
            for kind in [Kind::Speak, Kind::Redub] {
                let l = s.history.listing(kind);
                l.listed = false;
                l.req = None;
            }
            s.history.speak.stale = true;
            s.history.play.clear();
        }
        EngineMsg::Exited { .. } => {
            s.history.speak.req = None;
            s.history.redub.req = None;
            s.history.play.clear();
            s.history.heard.clear();
        }
        EngineMsg::Response { id, result } => {
            if let Some(told) = result.as_ref().ok().and_then(|answer| Told::deserialize(answer).ok()) {
                hear(s, told);
            }
            for kind in [Kind::Speak, Kind::Redub] {
                if let Some((_, before)) = s.history.get(kind).req.filter(|(r, _)| r == id) {
                    s.history.listing(kind).req = None;
                    match result.clone().and_then(protocol::parse_result::<OutputsPage>) {
                        Ok(page) => {
                            let last = page.results.last().map(|entry| entry.created).filter(|_| page.more);
                            let told = page.results.iter().filter(|entry| Some(entry.created) == last).count();
                            apply(s, kind, *id, page, before.is_some());
                            match last.filter(|_| s.history.get(kind).stale) {
                                Some(last) => go_on(s, kind, before, (last, told)),
                                None => s.history.listing(kind).stale = false,
                            }
                        }
                        Err(e) if before.is_some() => {
                            let why = super::errors::say_or(&e, &t("history.try_again"));
                            shell::toast(s, Tone::Danger, tf("history.older_failed", &[("why", &why)]))
                        }
                        Err(_) => {}
                    }
                    return;
                }
            }
            if let Some(i) = s.history.play.iter().position(|(r, ..)| r == id) {
                let (_, kind, item) = s.history.play.remove(i);
                let Some(file) = file_of(s, kind, item).map(Path::to_path_buf) else { return };
                match result {
                    Ok(v) => {
                        let Some(path) =
                            v.get("path_play").and_then(Value::as_str).filter(|p| !p.is_empty()).map(PathBuf::from)
                        else {
                            return;
                        };
                        if !playable_now(&path) {
                            shell::toast(s, Tone::Danger, t("history.play_failed_retry"));
                            return;
                        }
                        set_play(s, kind, item, path);
                        match kind {
                            Kind::Speak => super::speak::toggle_take(s, item),
                            Kind::Redub => super::redub::play_result(s, item),
                        }
                    }
                    Err(e) if e.code == "not_found" && is_gone(s, &file) => drop_deleted(s, kind, item, file),
                    Err(e) => {
                        let why = super::errors::say_or(e, &t("history.try_again"));
                        shell::toast(s, Tone::Danger, tf("history.play_failed", &[("why", &why)]));
                    }
                }
            }
        }
        EngineMsg::Event(ev) if ev.event.starts_with("parts.") => {
            let Ok(told) = Told::deserialize(&ev.data) else { return };
            hear(s, told);
        }
        EngineMsg::Event(_) => {}
    }
}

fn hear(s: &mut AppState, told: Told) {
    let of_it = |heard: &Heard| heard.told.is_of(&told.path, Some(&told.sha256));
    if s.history.heard.iter().any(|heard| of_it(heard) && heard.told.counted > told.counted) {
        return;
    }
    s.history.heard.retain(|heard| !of_it(heard));
    for take in s.speak.takes.iter_mut().filter(|take| told.is_of(&take.path, take.sha256.as_ref())) {
        (take.parts, take.takes) = (Some(told.parts.clone()), told.takes);
    }
    s.history.heard.push(Heard { told, request: s.shell.newest_request });
}

/// Takes the place of a card that a page gave the file already.
pub fn add_made(s: &mut AppState, take: Take) {
    s.history.speak.made.push(take.id);
    s.speak.takes.retain(|t| !same_file(&t.path, &take.path));
    s.speak.takes.insert(0, take);
}

/// This result of Speak ended, or whatever has its file: a page that is on its way can be from before.
pub(super) fn outdate(s: &mut AppState, file: &Path, sha256: Option<&str>) {
    let list = &mut s.history.speak;
    if list.req.is_some() {
        list.ended.add(file, sha256);
    }
}

/// Speak's list is asked for again at the next frame.
pub(super) fn list_again(s: &mut AppState) {
    s.history.speak.listed = false;
}

/// The cards of results that ended go with their sound. True when the user waits for one to play.
pub(super) fn drop_cards(s: &mut AppState, ended: &dyn Fn(&Path, Option<&str>) -> bool) -> bool {
    let is_it = |take: &mut Take| ended(&take.path, take.sha256.as_deref());
    let cards: Vec<Take> = s.speak.takes.extract_if(.., is_it).collect();
    let stops = s.playbar.now.as_ref().is_some_and(|now| {
        let item = now.item.and_then(|id| s.queue.get(id)?.path.as_deref());
        let mut files = item.into_iter().chain([now.path.as_path()]);
        files.any(|file| ended(file, None)) || cards.iter().any(|take| take.play == now.path)
    });
    if stops {
        playbar::stop_this(s);
    }
    let of_them =
        |(_, kind, id): &mut (u64, Kind, u64)| *kind == Kind::Speak && cards.iter().any(|take| take.id == *id);
    s.history.play.extract_if(.., of_them).count() > 0
}

/// The file of this card is gone.
fn drop_deleted(s: &mut AppState, kind: Kind, id: u64, file: PathBuf) {
    match kind {
        Kind::Speak => super::parts::gone(s, &[file], true),
        Kind::Redub => {
            super::redub::remove_result(s, id);
            if !super::trash::deletes(s, &file) {
                shell::toast(s, Tone::Warning, t("history.file_deleted"));
            }
        }
    }
}

fn file_of(s: &AppState, kind: Kind, id: u64) -> Option<&Path> {
    match kind {
        Kind::Speak => s.speak.takes.iter().find(|t| t.id == id).map(|t| t.path.as_path()),
        Kind::Redub => s.redub.history.iter().find(|r| r.id == id).map(|r| r.path.as_path()),
    }
}

fn set_play(s: &mut AppState, kind: Kind, id: u64, path: PathBuf) {
    match kind {
        Kind::Speak => {
            if let Some(t) = s.speak.takes.iter_mut().find(|t| t.id == id) {
                t.play = path;
            }
        }
        Kind::Redub => {
            if let Some(r) = s.redub.history.iter_mut().find(|r| r.id == id) {
                r.play = path;
            }
        }
    }
}

pub(super) fn same_file(a: &Path, b: &Path) -> bool {
    a == b || (a.file_name().is_some() && a.file_name() == b.file_name())
}

/// By which a page finds a card, as [`same_file`].
pub(super) fn name_of(file: &Path) -> &OsStr {
    file.file_name().unwrap_or(file.as_os_str())
}

/// The page that answers `request`. A result already shown keeps its card; the list is sorted newest first. A fresh list
/// (not `older`) also drops results whose file is gone.
fn apply(s: &mut AppState, kind: Kind, request: u64, mut page: OutputsPage, older: bool) {
    s.history.listing(kind).more = page.more;
    let list = s.history.listing(kind);
    let (made, ended) = (std::mem::take(&mut list.made), std::mem::take(&mut list.ended));
    match kind {
        Kind::Speak => {
            let made = s.speak.takes.iter().filter(|t| made.contains(&t.id));
            let made: HashSet<&OsStr> = made.map(|t| name_of(&t.path)).collect();
            page.results.retain(|e| !ended.has(e) && !made.contains(name_of(&e.path)));
            let entries = page.results.iter().map(|e| (name_of(&e.path), e)).collect();
            super::parts::listed(s, &entries, older);
            let mut list = std::mem::take(&mut s.speak.takes);
            // With another `sha256` it is another result, or its record is gone. The data folder can have moved.
            list.retain(|t| {
                let entry = entries.get(name_of(&t.path));
                entry.is_none_or(|e| t.sha256 == e.sha256 && (older || t.path == e.path || !is_missing(s, &t.path)))
            });
            let places = list.iter().enumerate().map(|(place, t)| (name_of(&t.path).to_owned(), place));
            let places: HashMap<OsString, usize> = places.collect();
            for mut e in page.results {
                if let Some(told) = s.history.heard_since(request, &e.path, e.sha256.as_ref()) {
                    (e.parts, e.takes) = (Some(told.parts.clone()), told.takes);
                }
                match places.get(name_of(&e.path)) {
                    Some(place) => (list[*place].parts, list[*place].takes) = (e.parts, e.takes),
                    None => {
                        let id = s.speak.new_take_id();
                        list.push(Take::from_entry(id, e));
                    }
                }
            }
            list.sort_by(|a, b| b.created.total_cmp(&a.created));
            s.speak.takes = list;
        }
        Kind::Redub => {
            let mut list = std::mem::take(&mut s.redub.history);
            if !older {
                list.retain(|r| !is_missing(s, &r.path));
            }
            let shown: HashSet<OsString> = list.iter().map(|r| name_of(&r.path).to_owned()).collect();
            for e in page.results {
                if !shown.contains(name_of(&e.path)) {
                    let id = s.redub.new_id();
                    list.push(Redub::from_entry(id, e));
                }
            }
            list.sort_by(|a, b| b.created.total_cmp(&a.created));
            s.redub.history = list;
        }
    }
}

pub fn scene_page(s: &mut AppState, kind: Kind, entries: Vec<OutputEntry>, more: bool) {
    apply(s, kind, u64::MAX, OutputsPage { results: entries, more }, false);
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "the results",
        ask: |s| s.history.speak.req = Some((7, None)),
        asks: |s| s.history.speak.req.is_some(),
        waits: None,
    },
    shell::Asked {
        what: "a result to play",
        ask: |s| s.history.play.push((7, Kind::Speak, 1)),
        asks: |s| !s.history.play.is_empty(),
        waits: None,
    },
];

#[cfg(test)]
pub(super) mod tests {
    use super::*;
    use crate::engine::protocol::EngineError;
    use crate::ui::queue::store;
    use serde_json::json;

    /// A data folder with `a.wav`, a result, and its record.
    pub struct Data(pub FullPath);

    /// A way in which nobody can tell whether the file of the result is still there, and what the engine says then.
    type Lost = (&'static str, fn(&Data), EngineError);

    impl Data {
        pub fn new(name: &str) -> Data {
            let dir = std::env::temp_dir().join(format!("mimvox-{name}-{}", store::one_more()));
            let _ = std::fs::remove_dir_all(&dir);
            let data = Data(FullPath::full(dir).unwrap());
            data.outputs().create_dir_all().unwrap();
            for file in ["a.wav", "a.result.json"] {
                data.outputs().child(file).unwrap().write("").unwrap();
            }
            data
        }

        pub fn outputs(&self) -> FullPath {
            self.0.join("outputs")
        }

        pub fn result(&self) -> FullPath {
            self.0.join("outputs/a.wav")
        }

        pub fn lost() -> Vec<Lost> {
            let refusal = |code: &str, reason: Option<&str>| EngineError {
                reason: reason.map(str::to_owned),
                ..EngineError::new(code, "Why.")
            };
            let no_folder = |data: &Data| data.outputs().remove_dir_all().unwrap();
            let empty = |data: &Data| {
                data.outputs().remove_dir_all().unwrap();
                data.outputs().create_dir_all().unwrap();
            };
            let unreadable = |data: &Data| {
                data.outputs().remove_dir_all().unwrap();
                data.outputs().write("").unwrap();
            };
            // The system refuses a link to itself, to root too.
            #[cfg(unix)]
            let refused = |data: &Data| {
                data.result().remove_file().unwrap();
                data.result().symlink_to(&data.result()).unwrap();
            };
            Vec::from([
                ("no folder", no_folder as fn(&Data), refusal("not_ready", Some("path.missing"))),
                ("an empty folder", empty, refusal("not_found", None)),
                ("a folder that cannot be read", unreadable, refusal("internal", None)),
                #[cfg(unix)]
                ("a file that the system refuses", refused, refusal("bad_request", Some("path.denied"))),
            ])
        }
    }

    impl Drop for Data {
        fn drop(&mut self) {
            let _ = self.0.remove_dir_all();
        }
    }

    /// How many results Speak and Redub show after a page without any.
    fn left_after(data: &Data, change: fn(&Data)) -> [usize; 2] {
        let mut s = AppState::default();
        s.shell.data_dir = data.0.clone();
        for (kind, name) in [(Kind::Speak, "speak"), (Kind::Redub, "redub")] {
            let entry = json!({ "id": "a", "kind": name, "path": data.result(), "created": 1.0 });
            scene_page(&mut s, kind, vec![serde_json::from_value(entry).unwrap()], false);
        }
        change(data);
        shell::with_files(&mut s, |s| {
            scene_page(s, Kind::Speak, Vec::new(), false);
            scene_page(s, Kind::Redub, Vec::new(), false);
        });
        [s.speak.takes.len(), s.redub.history.len()]
    }

    #[test]
    fn a_refresh_keeps_the_results_whose_files_may_only_be_away() {
        for (what, lose, _) in Data::lost() {
            assert_eq!(left_after(&Data::new("refresh-away"), lose), [1, 1], "{what}");
        }
    }

    #[test]
    fn a_refresh_drops_the_results_whose_files_are_deleted() {
        assert_eq!(left_after(&Data::new("refresh-gone"), |data| data.result().remove_file().unwrap()), [0, 0]);
    }

    fn entry(created: usize, parts: &str) -> Value {
        json!({ "id": "a", "kind": "speak", "path": format!("/o/{created}.wav"), "created": created, "sha256": "a1", "parts": parts })
    }

    /// Speak's results from 1 to `count` are loaded, the newest one first, and the next engine is ready.
    fn loaded(count: usize) -> AppState {
        let mut s = AppState::default();
        s.shell.asked = Some(Vec::new());
        let entries = (1..=count).rev().map(|created| serde_json::from_value(entry(created, "ok")).unwrap());
        scene_page(&mut s, Kind::Speak, entries.collect(), false);
        on_engine(&mut s, &EngineMsg::Ready(Box::default()));
        ask_lists(&mut s);
        s
    }

    /// What the engine was asked of Speak's results: how many, and the time that they have to be from before.
    fn pages(s: &AppState) -> Vec<(u64, Option<f64>)> {
        let asked = s.shell.asked.iter().flatten().filter(|(_, params)| params["kind"] == "speak");
        asked.map(|(_, params)| (params["limit"].as_u64().unwrap(), params["before"].as_f64())).collect()
    }

    /// The engine answers the last request for Speak's results with those from `newest` down to `oldest`.
    fn answers(s: &mut AppState, newest: usize, oldest: usize) {
        let results: Vec<_> = (oldest..=newest).rev().map(|created| entry(created, "personal_takes")).collect();
        let result = Ok(json!({ "results": results, "more": oldest > 1 }));
        let (id, _) = s.history.speak.req.expect("a request for the results");
        on_engine(s, &EngineMsg::Response { id, result });
    }

    #[test]
    fn a_new_engine_is_asked_for_as_many_results_as_are_loaded() {
        for (count, asked) in [(0, 50), (20, 50), (120, 120)] {
            assert_eq!(pages(&loaded(count)), [(asked, None)], "{count} are loaded");
        }
    }

    /// One answer has 500 at most, and there can be new ones since.
    #[test]
    fn a_new_engine_is_asked_on_until_it_told_of_the_oldest_loaded_result() {
        let mut s = loaded(620);
        answers(&mut s, 621, 122);
        answers(&mut s, 121, 2);
        answers(&mut s, 1, 1);
        assert_eq!(pages(&s), [(500, None), (122, Some(122f64.next_up())), (50, Some(2f64.next_up()))]);
        let told = |take: &Take| take.parts.as_deref() == Some("personal_takes");
        assert_eq!((s.speak.takes.len(), s.speak.takes.iter().all(told)), (621, true));
    }

    /// The engine answers every request for Speak's results, of which it has one from each of these times. How often it was
    /// asked.
    fn answers_all(s: &mut AppState, times: &[usize]) -> usize {
        let mut all: Vec<_> = times.iter().enumerate().map(|(name, created)| (*created, name)).collect();
        all.sort_by(|a, b| b.cmp(a));
        for asked in 0.. {
            assert!(asked < 20, "the app does not stop asking");
            let Some((id, ..)) = s.history.speak.req else { return asked };
            let (limit, before) = *pages(s).last().unwrap();
            let older = |(created, _): &&(usize, usize)| before.is_none_or(|before| (*created as f64) < before);
            let left: Vec<_> = all.iter().filter(older).collect();
            let entry = |(created, name): &&(usize, usize)| {
                let mut entry = entry(*created, "personal_takes");
                entry["path"] = json!(format!("/o/{name}.wav"));
                entry
            };
            let page: Vec<_> = left.iter().take(limit as usize).map(entry).collect();
            let result = Ok(json!({ "results": page, "more": left.len() > page.len() }));
            on_engine(s, &EngineMsg::Response { id, result });
        }
        unreachable!()
    }

    /// Speak's results from these times are loaded, as [`answers_all`] tells of them, and the next engine is ready.
    fn loaded_from(times: &[usize]) -> AppState {
        let mut s = AppState::default();
        s.shell.asked = Some(Vec::new());
        let entry = |(name, created): (usize, &usize)| {
            let mut entry = entry(*created, "ok");
            entry["path"] = json!(format!("/o/{name}.wav"));
            serde_json::from_value(entry).unwrap()
        };
        scene_page(&mut s, Kind::Speak, times.iter().enumerate().map(entry).collect(), false);
        on_engine(&mut s, &EngineMsg::Ready(Box::default()));
        ask_lists(&mut s);
        s
    }

    fn is_told(take: &Take) -> bool {
        take.parts.as_deref() == Some("personal_takes")
    }

    /// Two results can have the same time, and a page ends between them.
    #[test]
    fn a_new_engine_tells_of_every_loaded_result_when_two_at_the_end_of_a_page_are_from_the_same_time() {
        for (twice, count) in [(121, 620), (1, 500)] {
            let times: Vec<_> = (1..=count).chain([twice]).collect();
            let mut s = loaded_from(&times);
            answers_all(&mut s, &times);
            let told = s.speak.takes.iter().filter(|take| is_told(take)).count();
            assert_eq!((told, s.speak.takes.len()), (times.len(), times.len()), "{twice} of {count}");
        }
    }

    #[test]
    fn the_app_asks_on_behind_more_results_from_one_time_than_an_answer_has() {
        let times: Vec<_> = (1..=30).chain([100; 1_200]).collect();
        let mut s = loaded_from(&times);
        answers_all(&mut s, &times);
        let older = s.speak.takes.iter().filter(|take| take.created < 100.0);
        assert!(older.clone().count() == 30 && older.clone().all(is_told));
        assert!(!s.history.speak.stale);
    }

    #[test]
    fn show_older_leaves_no_result_out_that_is_from_the_time_where_a_page_ended() {
        for times in [(1..=60).map(|time| if time == 11 { 10 } else { time }).collect(), vec![7; 180]] {
            let mut s = AppState::default();
            s.shell.asked = Some(Vec::new());
            ask_lists(&mut s);
            answers_all(&mut s, &times);
            assert_eq!((s.speak.takes.len(), has_older(&s, Kind::Speak)), (50, true));
            for _ in 0..3 {
                if has_older(&s, Kind::Speak) {
                    show_older(&mut s, Kind::Speak);
                    answers_all(&mut s, &times);
                }
            }
            assert_eq!((s.speak.takes.len(), has_older(&s, Kind::Speak)), (times.len(), false));
        }
    }

    /// The engine takes the time of a file without a record from the system, with all its digits.
    #[test]
    fn show_older_asks_from_just_after_the_very_time_that_the_engine_told() {
        let mut s = loaded(0);
        let mut old = entry(1, "no_record").to_string();
        old = old.replace(r#""created":1,"#, r#""created":1807735677.4022202,"#);
        let result = serde_json::from_str(&format!(r#"{{"results":[{old}],"more":true}}"#)).unwrap();
        on_engine(&mut s, &EngineMsg::Response { id: 1, result: Ok(result) });
        show_older(&mut s, Kind::Speak);
        assert_eq!(pages(&s).last().unwrap().1, Some(1807735677.4022202f64.next_up()));
    }

    #[test]
    fn show_older_gets_on_behind_more_results_from_one_time_than_an_answer_has() {
        let times: Vec<_> = [100; 700].into_iter().chain(1..=30).collect();
        let mut s = loaded_from(&times[..700]);
        answers_all(&mut s, &times);
        show_older(&mut s, Kind::Speak);
        answers_all(&mut s, &times);
        assert_eq!(s.speak.takes.iter().filter(|take| take.created < 100.0).count(), 30);
    }

    #[test]
    fn a_refresh_asks_for_one_page_once_the_new_engine_told_of_every_loaded_result() {
        let mut s = loaded(120);
        answers(&mut s, 120, 1);
        request(&mut s, Kind::Speak, None);
        assert_eq!(pages(&s), [(120, None), (50, None)]);
    }

    /// The engine answers when the files are gone already.
    #[test]
    fn the_user_does_not_hear_of_the_own_deletion_of_a_redub_that_was_to_play() {
        use super::super::trash;
        let data = Data::new("redub-late");
        let file = data.outputs().join("b.mp3");
        file.write("").unwrap();
        let mut s = AppState::default();
        (s.shell.asked, s.shell.data_dir) = (Some(Vec::new()), data.0.clone());
        let entry = json!({ "id": "b", "kind": "redub", "path": file, "created": 1.0 });
        scene_page(&mut s, Kind::Redub, vec![serde_json::from_value(entry).unwrap()], false);
        let id = s.redub.history[0].id;
        super::super::redub::play_result(&mut s, id);
        trash::delete(&mut s, Kind::Redub, id, &file.to_path_buf(), &PathBuf::new());
        file.remove_file().unwrap();
        let not_found = || Err(EngineError::new("not_found", "Why."));
        for msg in
            [EngineMsg::Response { id: 1, result: not_found() }, EngineMsg::Response { id: 2, result: Ok(json!({})) }]
        {
            shell::engine_says(&mut s, &msg);
        }
        assert_eq!((s.redub.history.len(), s.shell.toasts.len()), (0, 0));
    }
}
