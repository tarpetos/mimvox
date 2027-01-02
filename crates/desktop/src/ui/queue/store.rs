use super::{Item, Kind, QueueState, Status, books, jobs, sent};
use crate::engine::path::FullPath;
use crate::i18n::t;
use crate::ui::history;
use serde::{Deserialize, Serialize, Serializer};
use serde_json::Value;
use serde_json::value::RawValue;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::UNIX_EPOCH;

pub const VERSION: u32 = 1;
/// Only builds that were never released wrote it: an item in the cloud was one of its own kind with `away`.
const TRIAL: u32 = 2;
const UNREADABLE: &str = "queue.unreadable.json";

#[derive(Deserialize)]
#[serde(from = "Saved<Box<RawValue>>")]
pub struct File {
    pub version: u32,
    /// Which save of this run of the app it is; not in the file.
    pub save: u64,
    pub paused: bool,
    pub paused_why: Option<String>,
    pub next_id: u64,
    pub items: Vec<Item>,
    /// Items this version cannot read, as they are in the file.
    pub kept: Vec<Box<RawValue>>,
}

#[derive(Serialize, Deserialize)]
struct Saved<I> {
    version: u32,
    paused: bool,
    #[serde(default)]
    paused_why: Option<String>,
    next_id: u64,
    items: Vec<I>,
}

impl From<Saved<Box<RawValue>>> for File {
    fn from(saved: Saved<Box<RawValue>>) -> File {
        File::read(saved, |_| true)
    }
}

impl File {
    fn read(saved: Saved<Box<RawValue>>, knows: impl Fn(&RawValue) -> bool) -> File {
        #[derive(Deserialize)]
        struct Id {
            id: u64,
        }
        let ids = saved.items.iter().filter_map(|i| serde_json::from_str::<Id>(i.get()).ok());
        let mut next_id = ids.map(|i| i.id.saturating_add(1)).fold(saved.next_id, u64::max);
        let (mut texts, mut others, mut kept) = (Vec::new(), Vec::new(), Vec::new());
        for raw in saved.items {
            if !knows(&raw) {
                kept.push(raw);
                continue;
            }
            if let Ok(line) = serde_json::from_str::<books::Line>(raw.get()) {
                others.push(line.item());
                continue;
            }
            if let Some(job) = serde_json::from_str::<jobs::Line>(raw.get()).ok().and_then(jobs::Line::item) {
                others.push(job);
                continue;
            }
            if let Some(line) = sent::read(raw.get()) {
                others.push(line);
                continue;
            }
            let is_text = |i: &Item| match i.away {
                Some(_) => saved.version == TRIAL,
                None => i.kind == Kind::Speak,
            };
            match serde_json::from_str::<Item>(raw.get()) {
                Ok(item) if is_text(&item) && item.status != Status::Paused => texts.push(item),
                _ => kept.push(raw),
            }
        }
        let items = books::in_order(texts, others, &mut next_id);
        File {
            version: saved.version,
            save: 0,
            paused: saved.paused,
            paused_why: saved.paused_why,
            next_id,
            items,
            kept,
        }
    }
}

impl Serialize for File {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        #[derive(Serialize)]
        #[serde(untagged)]
        enum Line<'a> {
            Known(&'a Item),
            Book(Box<books::Line>),
            Job(Box<jobs::Line>),
            Cloud(serde_json::Value),
            Kept(&'a RawValue),
        }
        let known = self.items.iter().filter(|i| i.kind == Kind::Speak && i.away.is_none()).map(Line::Known);
        let before = std::iter::once(None).chain(self.items.iter().map(|i| Some(i.id)));
        let others = self.items.iter().zip(before).filter_map(|(item, after)| {
            if item.away.is_some() {
                return sent::line(item, after).map(Line::Cloud);
            }
            let book = books::Line::of(item, after).map(|line| Line::Book(Box::new(line)));
            book.or_else(|| jobs::Line::of(item, after).map(|line| Line::Job(Box::new(line))))
        });
        Saved {
            version: self.version,
            paused: self.paused,
            paused_why: self.paused_why.clone(),
            next_id: self.next_id,
            items: known.chain(others).chain(self.kept.iter().map(|raw| Line::Kept(raw))).collect(),
        }
        .serialize(serializer)
    }
}

/// What the server may be asked or told only once the queue's file has it, with the reference of the job.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub enum Fact {
    /// The item has ended, and the server must still hear of it.
    Ended(String),
    /// The packed files are the agreed ones, and the item has no job yet.
    Checked(String),
    /// The server is asked to start the job.
    Starting(String),
}

impl File {
    pub fn facts(&self) -> Vec<Fact> {
        let fact = |item: &Item| {
            let away = item.away.as_ref()?;
            if item.status.finished() {
                return away.unreported.then(|| Fact::Ended(away.reference.clone()));
            }
            match away.job {
                None => away.checked.then(|| Fact::Checked(away.reference.clone())),
                Some(_) => away.starting.then(|| Fact::Starting(away.reference.clone())),
            }
        };
        self.items.iter().filter_map(fact).collect()
    }

    /// Only this file names a job that is paid for, or something waits for what it says.
    fn must_last(&self) -> bool {
        let has_job = |i: &Item| !i.status.finished() && i.away.as_ref().is_some_and(|away| away.job.is_some());
        self.items.iter().any(has_job) || !self.facts().is_empty()
    }
}

pub fn path() -> Option<FullPath> {
    crate::ui::onboarding::data_dir_in_use().map(|dir| dir.join("queue.json"))
}

fn read(text: &str) -> Option<File> {
    serde_json::from_str::<File>(text).ok().filter(|f| [VERSION, TRIAL].contains(&f.version))
}

#[derive(Clone)]
pub struct Place {
    pub path: FullPath,
    /// The file there could not be read: a damaged one, one from a newer version, or a read error.
    unreadable: Arc<AtomicBool>,
}

impl Place {
    pub fn new(path: FullPath, unreadable: bool) -> Place {
        Place { path, unreadable: Arc::new(AtomicBool::new(unreadable)) }
    }
}

/// The queue in the file, and whether there is a file that could not be read.
pub fn open(path: &FullPath, engine_stopped: &str) -> (Option<File>, bool) {
    match path.read_to_string() {
        Ok(text) => {
            let mut file = read(&text).map(|file| wait_again(file, engine_stopped));
            if let (Some(file), Some(folder)) = (&mut file, path.parent()) {
                each_result(&mut file.items, |path| {
                    let path = if path.is_relative() { slashes(path)? } else { path.to_path_buf() };
                    from_file(&path, &folder)
                });
                date_by_results(&mut file.items);
            }
            let unreadable = file.is_none();
            (file, unreadable)
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => (None, false),
        Err(e) => {
            eprintln!("mimvox: the queue could not be read: {e}");
            (None, true)
        }
    }
}

/// Versions before 0.15 did not keep when an item ended.
fn date_by_results(items: &mut [Item]) {
    let written = |path: &Path| history::written(path)?.duration_since(UNIX_EPOCH).ok().map(|since| since.as_secs());
    for item in items.iter_mut().filter(|i| i.status.finished() && i.ended.is_none()) {
        let files = item.path.iter().chain(&item.play).cloned();
        let notes = item.path.iter().map(|path| path.with_extension("json"));
        item.ended = files.chain(notes).find_map(|file| written(&file)).and_then(|at| at.try_into().ok());
    }
}

/// Changes the paths of the items; one that `change` gives nothing for stays.
fn each_result(items: &mut [Item], change: impl Fn(&Path) -> Option<PathBuf>) {
    let sent = items.iter_mut().filter_map(|i| i.away.as_mut()?.was.as_deref_mut());
    sent.for_each(|was| change_paths(std::slice::from_mut(was), &change));
    change_paths(items, &change);
}

fn change_paths(items: &mut [Item], change: &dyn Fn(&Path) -> Option<PathBuf>) {
    let paths = items.iter_mut().flat_map(|i| {
        let (source, text) = i.book.as_mut().map(|b| (&mut b.source, &mut b.text)).unzip();
        let [file, video, chapters] =
            i.job.as_mut().map_or([None, None, None], |j| [&mut j.source, &mut j.video, &mut j.text].map(Some));
        [Some(&mut i.path), Some(&mut i.play), source, text, file, video, chapters]
    });
    for path in paths.flatten().flatten() {
        if let Some(new) = change(path) {
            *path = new;
        }
    }
    for params in items.iter_mut().filter(|i| i.kind != Kind::Speak).map(|i| &mut i.params) {
        for name in ["source", "path"] {
            change_text(params.get_mut(name), change);
        }
        for image in params.get_mut("images").and_then(Value::as_array_mut).into_iter().flatten() {
            change_text(image.get_mut("path"), change);
        }
    }
}

fn change_text(path: Option<&mut Value>, change: impl Fn(&Path) -> Option<PathBuf>) {
    if let Some(path) = path
        && let Some(new) = path.as_str().and_then(|path| change(Path::new(path)))
    {
        *path = new.to_string_lossy().into();
    }
}

pub(in crate::ui) fn inside(path: &Path, folder: &FullPath) -> Option<PathBuf> {
    // The engine gets the plain form of the folder and names its results by that.
    let plain = folder.plain().ok();
    let names = path.strip_prefix(folder).ok().or_else(|| path.strip_prefix(plain?).ok())?;
    Some(names.to_path_buf())
}

/// Windows separates names with `\`, which the other systems read as part of a name; `/` works on all.
fn slashes(relative: &Path) -> Option<PathBuf> {
    relative.to_str().map(|path| path.replace('\\', "/").into())
}

/// How a file in the data folder names a path in it, so that it fits after the folder moved; None for any other path.
pub fn for_file(path: &Path, folder: &FullPath) -> Option<PathBuf> {
    let path = inside(path, folder)?;
    if cfg!(windows) { slashes(&path) } else { Some(path) }
}

/// The path that a file in the data folder names by [`for_file`].
pub fn from_file(path: &Path, folder: &FullPath) -> Option<PathBuf> {
    folder.resolve(path).ok().map(named)
}

/// The results in the folder `from` are in `to` now.
pub fn moved(items: &mut [Item], from: &FullPath, to: &FullPath) {
    each_result(items, |path| to.resolve(inside(path, from)?).ok().map(named));
}

/// As the engine names it, by which the rest of the app finds it: Windows' `\\?\` is not in it, unless only that works.
fn named(full: FullPath) -> PathBuf {
    full.plain().unwrap_or_else(|_| full.to_path_buf())
}

fn wait_again(file: File, engine_stopped: &str) -> File {
    let mut queue = QueueState::default();
    queue.load(file);
    let begun = |i: &&Item| {
        i.away.is_none()
            && (i.status == Status::Running || i.job.is_some() && i.status == Status::Waiting && i.starts > 0)
    };
    let begun: Vec<(u64, bool)> = queue.items.iter().filter(begun).map(|i| (i.id, i.job.is_some())).collect();
    for (id, job) in begun {
        if job {
            queue.app_closed(id);
        } else {
            queue.cut_off(id, engine_stopped.to_owned());
        }
    }
    let nowhere = |i: &&Item| i.status == Status::Waiting && i.away.is_some();
    let lost: Vec<u64> = queue.items.iter().filter(nowhere).map(|i| i.id).collect();
    for id in lost {
        queue.failed(id, t("speak.generation_failed"));
    }
    queue.file()
}

/// What became of a save.
pub struct Written {
    pub path: FullPath,
    pub save: u64,
    /// The item that was being made here, as the file has it.
    pub running: Option<Item>,
    /// What the file says now, or why it was not saved.
    pub saved: io::Result<Vec<Fact>>,
}

pub fn write(place: &Place, file: File) -> Written {
    let running = file.items.iter().find(|i| i.status == Status::Running && i.away.is_none()).cloned();
    let (number, facts) = (file.save, file.facts());
    let saved = save(place, file).map(|()| facts);
    if let Err(e) = &saved {
        eprintln!("mimvox: the queue could not be saved: {e}");
    }
    Written { path: place.path.clone(), save: number, running, saved }
}

static NEWEST: Mutex<Option<(Place, File)>> = Mutex::new(None);
/// Held during a write; whether the last one failed.
static WRITING: Mutex<bool> = Mutex::new(false);

/// It takes the place of a save that waits.
pub fn save_next(place: Place, file: File) {
    *NEWEST.lock().unwrap_or_else(|e| e.into_inner()) = Some((place, file));
}

fn write_newest(failed: &mut bool) -> Option<Written> {
    let (place, file) = NEWEST.lock().unwrap_or_else(|e| e.into_inner()).take()?;
    let written = write(&place, file);
    *failed = written.saved.is_err();
    Some(written)
}

/// Nothing that was to be saved is still on its way when this returns. False when the last write failed.
pub fn finish() -> bool {
    let mut failed = WRITING.lock().unwrap_or_else(|e| e.into_inner());
    write_newest(&mut failed);
    !*failed
}

/// Two writes at once would share one `.part` file, and an older queue could land last. Of two saves close together only
/// the newer one is written, and `then` hears of it once.
pub fn save_in_background(place: Place, file: File, then: impl FnOnce(Written) + Send + 'static) {
    save_next(place, file);
    std::thread::spawn(move || {
        let mut failed = WRITING.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(written) = write_newest(&mut failed) {
            then(written);
        }
    });
}

/// The results in the queue's folder are saved relative to it, so they are found after the folder moves.
pub(super) fn save(place: &Place, mut file: File) -> io::Result<()> {
    let folder = place.path.parent();
    if let Some(folder) = &folder {
        write_texts(folder, &file.items)?;
        each_result(&mut file.items, |path| for_file(path, folder));
    }
    let must_last = file.must_last();
    let text = serde_json::to_string(&file)?;
    if place.unreadable.load(Ordering::Relaxed) {
        match place.path.rename(&place.path.with_file_name(UNREADABLE)?) {
            Ok(()) => eprintln!("mimvox: queue.json could not be read and was kept as queue.unreadable.json"),
            Err(e) if e.kind() == io::ErrorKind::NotFound => {}
            Err(e) => return Err(e),
        }
        place.unreadable.store(false, Ordering::Relaxed);
    }
    // Once this file is written, the server is told to delete its copy of a result, or asked for a training.
    if must_last { place.path.write_synced(text) } else { place.path.write_whole(text) }?;
    if let Some(folder) = folder.filter(|_| file.kept.is_empty()) {
        delete_texts(&folder, &file.items);
    }
    Ok(())
}

/// Before the queue that names them, so it never names a text that is not there.
fn write_texts(folder: &FullPath, items: &[Item]) -> io::Result<()> {
    for texts in items.iter().filter_map(Item::texts) {
        let (Some(chapters), Some(text)) = texts else { continue };
        let text = folder.resolve(text)?;
        if !text.is_file() {
            folder.join(books::TEXTS).create_dir_all()?;
            text.write_whole(serde_json::to_vec(&**chapters)?)?;
        }
    }
    Ok(())
}

/// The texts no item needs anymore; those of a queue that was set aside stay with it.
fn delete_texts(folder: &FullPath, items: &[Item]) {
    if folder.join(UNREADABLE).exists() {
        return;
    }
    let Ok(files) = folder.join(books::TEXTS).read_dir() else { return };
    let texts = items.iter().filter_map(|i| i.texts()?.1);
    let wanted: Vec<FullPath> = texts.filter_map(|text| folder.resolve(text).ok()).collect();
    for (file, _) in files.filter(|(file, _)| !wanted.contains(file)) {
        let _ = file.remove_file();
    }
}

/// For the tests that save in the background or quit: all share the newest queue to write.
#[cfg(test)]
pub(in crate::ui) static SAVES: Mutex<()> = Mutex::new(());

/// For the name of a file: tests that share a helper have the same name at the same time.
#[cfg(test)]
pub(in crate::ui) fn one_more() -> String {
    static COUNT: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
    format!("{}-{}", std::process::id(), COUNT.fetch_add(1, Ordering::Relaxed))
}

#[cfg(test)]
pub(in crate::ui) struct Folder(FullPath);

#[cfg(test)]
impl Folder {
    pub fn new(name: &str) -> Folder {
        let dir = std::env::temp_dir().join(format!("mimvox-queue-{name}-{}", one_more()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        Folder(FullPath::full(dir).unwrap())
    }

    pub fn dir(&self) -> FullPath {
        self.0.clone()
    }

    pub fn path(&self) -> FullPath {
        self.0.join("queue.json")
    }

    pub fn write(&self, text: &str) {
        self.path().write(text).unwrap();
    }
}

/// An app that knows only texts and books has the file for a while. Gives the queue as it was there.
#[cfg(test)]
pub(in crate::ui) fn by_the_released_version(folder: &Folder, change: impl Fn(&mut QueueState)) -> QueueState {
    #[derive(Deserialize)]
    struct Named {
        #[serde(default)]
        kind: Option<String>,
    }
    let knows = |raw: &RawValue| {
        let kind = serde_json::from_str::<Named>(raw.get()).ok().and_then(|n| n.kind);
        kind.is_none_or(|kind| ["speak", "book"].contains(&kind.as_str()))
    };
    let saved = serde_json::from_str(&folder.path().read_to_string().unwrap()).unwrap();
    let mut q = QueueState::default();
    q.load(wait_again(File::read(saved, knows), "stopped"));
    change(&mut q);
    folder.write(&serde_json::to_string(&q.file()).unwrap());
    q
}

#[cfg(test)]
impl Drop for Folder {
    fn drop(&mut self) {
        let _ = self.0.remove_dir_all();
    }
}

#[cfg(test)]
mod tests {
    use super::super::tests::{away, new};
    use super::super::{self as queue, Kind, MAX_STARTS, Made, listen};
    use super::*;

    #[test]
    fn a_saved_queue_comes_back_and_a_running_item_waits_again() {
        let mut q = QueueState::default();
        let a = q.add(new("a"), 1.0);
        q.started(a);
        let text = serde_json::to_string(&q.file()).unwrap();
        let f = wait_again(read(&text).unwrap(), "stopped");
        assert_eq!((f.items[0].status, f.items[0].starts, f.next_id), (Status::Waiting, 1, 2));
    }

    #[test]
    fn after_a_restart_a_cloud_item_is_still_in_the_cloud() {
        let folder = Folder::new("cloud");
        let mut q = QueueState::default();
        let (cloud, local) = (q.add(away(Kind::Speak, "a"), 1.0), q.add(new("b"), 2.0));
        q.started(local);
        folder.write(&serde_json::to_string(&q.file()).unwrap());
        let items = open(&folder.path(), "stopped").0.unwrap().items;
        assert_eq!(Some(&items[0]), q.get(cloud));
        assert_eq!((items[0].status, items[1].status), (Status::Running, Status::Waiting));
        assert_eq!(items[0].away.as_ref().unwrap().job.as_deref(), Some("job-a"));
    }

    #[test]
    fn a_waiting_item_that_says_it_is_made_elsewhere_fails() {
        let folder = Folder::new("damaged-cloud");
        let mut q = QueueState::default();
        q.add(away(Kind::Speak, "a"), 1.0);
        q.add(new("b"), 2.0);
        q.items[0].status = Status::Waiting;
        folder.write(&serde_json::to_string(&q.file()).unwrap());
        let file = open(&folder.path(), "stopped").0.unwrap();
        let why = t("speak.generation_failed");
        assert_eq!((file.items[0].status, &file.items[0].error), (Status::Failed, &Some(why)));
        assert_eq!(file.items[1].status, Status::Waiting);
        assert_eq!(listen::next_after(&file.items, None, false), listen::Next::Wait);
        q.load(file);
        assert_eq!(q.first_waiting(), Some(2));
    }

    #[test]
    fn a_book_item_keeps_no_text_in_the_file() {
        let folder = Folder::new("book");
        let mut q = QueueState::default();
        let chapter = "It was a cold morning.";
        q.add(super::super::New { params: serde_json::json!({ "text": chapter }), ..away(Kind::Book, "Title") }, 1.0);
        save(&Place::new(folder.path(), false), q.file()).unwrap();
        let text = folder.path().read_to_string().unwrap();
        assert!(!text.contains(chapter), "{text}");
        let saved: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!((&saved["items"][0]["makes"], &saved["items"][0]["params"]), (&"book".into(), &().into()));
        assert_eq!(open(&folder.path(), "").0.unwrap().items, q.items);
    }

    #[test]
    fn the_third_stop_of_the_app_in_a_row_fails_the_item() {
        let mut q = QueueState::default();
        let a = q.add(new("a"), 1.0);
        for _ in 0..MAX_STARTS {
            q.started(a);
            let text = serde_json::to_string(&q.file()).unwrap();
            q.load(wait_again(read(&text).unwrap(), "stopped"));
        }
        let item = q.get(a).unwrap();
        assert_eq!((item.status, item.error.as_deref()), (Status::Failed, Some("stopped")));
    }

    #[test]
    fn only_a_file_that_is_there_and_not_ours_to_read_is_set_aside() {
        let folder = Folder::new("which");
        let ours = serde_json::to_string(&QueueState::default().file()).unwrap();
        let newer = ours.replace(r#""version":1"#, r#""version":3"#);
        assert_ne!(ours, newer);
        assert!(matches!(open(&folder.path(), ""), (None, false)));
        for (text, readable) in [(ours.as_str(), true), (newer.as_str(), false), ("{", false), ("", false)] {
            folder.write(text);
            let (file, unreadable) = open(&folder.path(), "");
            assert_eq!((file.is_some(), unreadable), (readable, !readable), "{text}");
        }
        folder.path().write([0xff, 0xfe]).unwrap();
        assert!(matches!(open(&folder.path(), ""), (None, true)));
    }

    const CLOUD: &str = r#"{ "id": 40, "kind": "cloud", "added": 1797978186.5440001, "job": {"z":1, "a":[2]},
        "path":"outputs\\cloud.wav" }"#;
    const DAMAGED: [&str; 3] = [r#"{"id":41,"text":7}"#, r#"{"id":"x"}"#, "null"];

    /// A file with the known `items` among those no version up to this one knows.
    fn mixed(items: &[String]) -> String {
        let mut lines = vec![CLOUD.to_owned()];
        lines.extend_from_slice(items);
        lines.extend(DAMAGED.map(str::to_owned));
        format!(r#"{{"version":1,"paused":false,"next_id":3,"items":[{}]}}"#, lines.join(","))
    }

    fn raw(kept: &[Box<RawValue>]) -> Vec<&str> {
        kept.iter().map(|raw| raw.get()).collect()
    }

    fn kept() -> Vec<&'static str> {
        [CLOUD].into_iter().chain(DAMAGED).collect()
    }

    #[test]
    fn items_this_version_cannot_read_are_written_back_as_they_were() {
        let folder = Folder::new("kinds");
        let mut old = QueueState::default();
        old.add(new("a"), 1.0);
        old.add(new("b"), 2.0);
        let known: Vec<String> = old.items.iter().map(|i| serde_json::to_string(i).unwrap()).collect();
        folder.write(&mixed(&known));

        let mut q = QueueState::default();
        q.read(folder.path());
        assert_eq!((&q.items, raw(&q.kept), q.open()), (&old.items, kept(), 2));
        q.stopped(1);
        q.clear_finished();
        let c = q.add(new("c"), 3.0);
        assert_eq!(c, 42, "above the ids of the kept items");
        let (place, file) = q.take_save(|| Some(folder.path())).unwrap();
        save(&place, file).unwrap();
        assert!(!folder.path().with_file_name("queue.unreadable.json").unwrap().exists());

        let text = folder.path().read_to_string().unwrap();
        let saved: Saved<Box<RawValue>> = serde_json::from_str(&text).unwrap();
        assert_eq!(raw(&saved.items)[2..], kept(), "after the known ones");
        let (file, unreadable) = open(&folder.path(), "");
        let file = file.unwrap();
        assert_eq!((file.items.iter().map(|i| i.id).collect::<Vec<_>>(), raw(&file.kept)), (vec![2, c], kept()));
        assert_eq!((file.next_id, unreadable), (43, false));
    }

    #[test]
    fn the_released_version_writes_back_every_kind_it_does_not_know() {
        let folder = Folder::new("every-kind");
        let mut q = QueueState::default();
        q.add(new("a"), 1.0);
        let step = |step, name: &str| books::NewBook { step, id: Some("b-1".into()), ..books::tests::book(name) };
        q.put_book(step(books::Step::Resume, "B"), 2.0);
        q.put_book(step(books::Step::Reread, "B"), 3.0);
        let awaits = [("women".to_owned(), books::Awaited::default())].into();
        q.put_book(books::NewBook { awaits, ..books::tests::book("C") }, 4.0);
        let jobs = [
            (Kind::Dub, "redub.dub"),
            (Kind::Train, "train.start"),
            (Kind::Design, "voices.design"),
            (Kind::Cast, "book.cast"),
            (Kind::Role, "voices.design"),
            (Kind::Takes, "parts.make"),
        ];
        for (kind, method) in jobs {
            q.add_job(jobs::NewJob { kind, method, ..jobs::tests::job("J") }, 5.0);
        }
        folder.write(&serde_json::to_string(&q.file()).unwrap());
        let lines = || -> Vec<String> {
            let text = folder.path().read_to_string().unwrap();
            let saved: Saved<Box<RawValue>> = serde_json::from_str(&text).unwrap();
            saved.items.iter().map(|raw| raw.get().to_owned()).collect()
        };
        let kind = |line: &String| serde_json::from_str::<Value>(line).unwrap()["kind"].as_str().unwrap().to_owned();
        let before = lines();
        let kinds: Vec<String> = before.iter().map(kind).collect();
        let others = ["book_more", "book_voices", "dub", "train", "design", "cast", "role", "takes"];
        assert_eq!(
            (&kinds[..2], &kinds[2..]),
            (&["speak".to_owned(), "book".to_owned()][..], &others.map(str::to_owned)[..])
        );

        let there = by_the_released_version(&folder, |q| _ = q.add(new("f"), 6.0));
        assert_eq!(there.items.iter().map(|i| i.id).collect::<Vec<_>>(), [1, 2, 11], "above the ids it keeps");
        let after = lines();
        assert_eq!(after.iter().take(3).map(kind).collect::<Vec<_>>(), ["speak", "speak", "book"]);
        assert_eq!(after[3..], before[2..]);
        let back = open(&folder.path(), "").0.unwrap();
        assert_eq!(back.items.iter().map(|i| i.id).collect::<Vec<_>>(), (1..=11).collect::<Vec<_>>());
        assert_eq!((back.kept.len(), back.next_id), (0, 12));
    }

    #[test]
    fn another_kind_with_all_the_fields_of_speech_is_not_run() {
        let mut old = QueueState::default();
        old.add(new("a"), 1.0);
        let speech = serde_json::to_string(&old.items[0]).unwrap();
        for (kind, runs) in [("", true), (r#""kind":"speak","#, true), (r#""kind":"cloud","#, false)] {
            let item = speech.replace(r#""kind":"speak","#, kind);
            let mut q = QueueState::default();
            q.load(read(&format!(r#"{{"version":1,"paused":false,"next_id":1,"items":[{item}]}}"#)).unwrap());
            assert_eq!(
                (q.first_waiting().is_some(), q.open(), q.kept.len()),
                (runs, runs.into(), (!runs).into()),
                "{item}"
            );
            assert_eq!(q.next_id, 2);
        }
    }

    #[test]
    fn kept_items_go_with_their_folder_and_into_one_without_a_queue() {
        let (from, to, empty) = (Folder::new("kept-from"), Folder::new("kept-to"), Folder::new("kept-empty"));
        from.write(&mixed(&[]));
        from.path().copy(&to.path()).unwrap();
        let mut q = QueueState::default();
        for folder in [&from, &to] {
            q.read(folder.path());
            assert_eq!((raw(&q.kept), q.dirty), (kept(), false));
        }
        q.read(empty.path());
        assert_eq!((raw(&q.kept), q.dirty), (kept(), true));
    }

    #[test]
    fn the_first_save_keeps_a_queue_that_could_not_be_read() {
        let folder = Folder::new("aside");
        let aside = folder.path().with_file_name("queue.unreadable.json").unwrap();
        aside.write("older").unwrap();
        // Readable by the time of the save, as after a read error that passed.
        let ours = serde_json::to_string(&QueueState::default().file()).unwrap();
        folder.write(&ours);
        let place = Place::new(folder.path(), true);
        for _ in 0..2 {
            save(&place, QueueState::default().file()).unwrap();
            assert!(read(&folder.path().read_to_string().unwrap()).is_some());
            assert_eq!(aside.read_to_string().unwrap(), ours);
            folder.write(&ours.replace("false", "true"));
        }
    }

    #[test]
    fn an_unreadable_queue_that_is_gone_does_not_stop_the_save() {
        let folder = Folder::new("gone");
        save(&Place::new(folder.path(), true), QueueState::default().file()).unwrap();
        assert!(folder.path().is_file());
    }

    #[test]
    fn nothing_is_written_while_the_unreadable_queue_cannot_be_set_aside() {
        let folder = Folder::new("kept");
        folder.write("damaged");
        let aside = folder.path().with_file_name("queue.unreadable.json").unwrap();
        aside.create_dir_all().unwrap();
        aside.join("full").write("").unwrap();
        let place = Place::new(folder.path(), true);
        for _ in 0..2 {
            assert!(save(&place, QueueState::default().file()).is_err());
            assert_eq!(folder.path().read_to_string().unwrap(), "damaged");
        }
    }

    #[test]
    fn a_save_that_failed_is_made_again() {
        let _one = SAVES.lock().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("full");
        let mut q = QueueState::default();
        q.follow(&folder.dir(), || Some(folder.path()));
        q.add(new("a"), 1.0);
        // A folder in the file's place fails the write, as a full disk does.
        folder.path().create_dir_all().unwrap();
        let (place, file) = q.take_save(|| Some(folder.path())).unwrap();
        let (failed, heard) = std::sync::mpsc::channel();
        save_in_background(place, file, move |written| failed.send(written.saved).unwrap());
        assert!(heard.recv().unwrap().is_err() && q.take_save(|| Some(folder.path())).is_none());
        q.not_saved(&io::ErrorKind::StorageFull.into());
        assert!(q.take_save(|| Some(folder.path())).is_some());
    }

    #[test]
    fn a_file_with_a_paid_job_that_is_open_must_reach_the_disk() {
        let mut q = QueueState::default();
        q.add(new("here"), 1.0);
        assert!(!q.file().must_last());
        let id = q.add(away(Kind::Speak, "paid"), 1.0);
        assert!(q.file().facts().is_empty() && q.file().must_last());
        q.away_mut(id, |away| away.job = None);
        assert!(!q.file().must_last(), "nothing is paid yet");
    }

    #[test]
    fn what_the_server_waits_for_is_known_when_the_file_is_read() {
        let folder = Folder::new("ended");
        let mut q = QueueState::default();
        q.follow(&folder.dir(), || Some(folder.path()));
        for text in ["ended", "running", "reported", "checked", "starting"] {
            let id = q.add(away(Kind::Train, text), 1.0);
            q.away_mut(id, |away| {
                away.unreported = text != "reported";
                away.checked = true;
                away.job = away.job.take().filter(|_| text != "checked");
                away.starting = text == "starting";
            });
            if ["ended", "reported"].contains(&text) {
                q.stopped(id);
            }
        }
        let (place, file) = q.take_save(|| Some(folder.path())).unwrap();
        let facts = [
            Fact::Ended("ref-ended".into()),
            Fact::Checked("ref-checked".into()),
            Fact::Starting("ref-starting".into()),
        ];
        assert_eq!(file.facts(), facts);
        save(&place, file).unwrap();
        let mut again = QueueState::default();
        again.follow(&folder.dir(), || Some(folder.path()));
        assert!(again.is_end_saved("ref-ended") && !again.is_end_saved("ref-running"));
        assert!(again.is_check_saved("ref-checked") && !again.is_check_saved("ref-ended"));
        assert!(!again.is_end_saved("ref-checked"));
        assert!(again.is_start_saved("ref-starting") && !again.is_start_saved("ref-running"));
    }

    #[test]
    fn of_two_saves_close_together_the_newer_one_is_told_once_with_what_was_being_made() {
        let _one = SAVES.lock().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("two-saves");
        let mut q = QueueState::default();
        let id = q.add(new("a"), 1.0);
        let older = q.file();
        q.started(id);
        let (told, heard) = std::sync::mpsc::channel();
        let writing = WRITING.lock().unwrap_or_else(|e| e.into_inner());
        for file in [older, q.file()] {
            let told = told.clone();
            save_in_background(Place::new(folder.path(), false), file, move |written| told.send(written).unwrap());
        }
        drop((writing, told));
        let written: Vec<Written> = heard.iter().collect();
        assert_eq!((written.len(), written[0].saved.is_ok(), &written[0].path), (1, true, &folder.path()));
        assert_eq!(written[0].running.as_ref(), q.get(id));
    }

    #[test]
    fn a_quit_waits_for_the_write_of_the_last_change() {
        let _one = SAVES.lock().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("quit");
        let mut s = crate::state::AppState::default();
        s.queue.follow(&folder.dir(), || Some(folder.path()));
        s.queue.add(new("a"), 1.0);
        let (place, file) = s.queue.take_save(|| Some(folder.path())).unwrap();
        let (held, is_held) = std::sync::mpsc::channel();
        let slow_disk = std::thread::spawn(move || {
            let _writing = WRITING.lock().unwrap_or_else(|e| e.into_inner());
            held.send(()).unwrap();
            std::thread::sleep(std::time::Duration::from_millis(200));
        });
        is_held.recv().unwrap();
        let (told, ended) = std::sync::mpsc::channel();
        save_in_background(place, file, move |_| told.send(()).unwrap());
        queue::save_now(&mut s);
        assert_eq!(open(&folder.path(), "").0.map(|file| file.items.len()), Some(1));
        slow_disk.join().unwrap();
        // Its thread would take the save of the next test.
        let _ = ended.recv();
    }

    /// An app with one text in its queue, which was not saved yet.
    fn with_a_text(folder: &Folder) -> crate::state::AppState {
        let mut s = crate::state::AppState::default();
        s.queue.follow(&folder.dir(), || Some(folder.path()));
        s.queue.add(new("a"), 1.0);
        s
    }

    fn texts_in(folder: &Folder) -> Option<usize> {
        open(&folder.path(), "").0.map(|file| file.items.len())
    }

    #[test]
    fn a_write_that_failed_before_the_app_heard_of_it_is_made_again_as_it_quits() {
        let _one = SAVES.lock().unwrap_or_else(|e| e.into_inner());
        let folder = Folder::new("quit-failed");
        let mut s = with_a_text(&folder);
        let (place, file) = s.queue.take_save(|| Some(folder.path())).unwrap();
        folder.path().create_dir_all().unwrap();
        let (told, failed) = std::sync::mpsc::channel();
        let in_the_way = folder.path();
        save_in_background(place, file, move |written| {
            in_the_way.remove_dir().unwrap();
            told.send(written.saved.is_err()).unwrap();
        });
        assert!(failed.recv().unwrap());
        queue::save_now(&mut s);
        assert_eq!(texts_in(&folder), Some(1));
    }

    /// A link that leads nowhere fails a write, which removes it.
    #[cfg(unix)]
    #[test]
    fn a_write_that_fails_while_the_app_quits_is_made_again() {
        let _one = SAVES.lock().unwrap_or_else(|e| e.into_inner());
        for waits_to_be_written in [true, false] {
            let folder = Folder::new("quit-fails");
            let mut s = with_a_text(&folder);
            if waits_to_be_written {
                *NEWEST.lock().unwrap_or_else(|e| e.into_inner()) = s.queue.take_save(|| Some(folder.path()));
            }
            std::os::unix::fs::symlink(folder.dir().join("gone/x"), folder.dir().join("queue.json.part")).unwrap();
            queue::save_now(&mut s);
            assert_eq!(texts_in(&folder), Some(1), "{waits_to_be_written}");
        }
    }

    /// A queue with one finished item whose result is `path`.
    fn with_result(path: PathBuf) -> QueueState {
        let mut q = QueueState::default();
        let id = q.add(new("a"), 1.0);
        q.started(id);
        q.done(
            id,
            Made { path: path.clone(), play: path, duration_s: 1.0, elapsed_s: None, personal: false, made_by: None },
        );
        q
    }

    fn result(folder: &Folder) -> PathBuf {
        folder.dir().join("outputs").create_dir_all().unwrap();
        let path = folder.dir().join("outputs/a.wav");
        path.write("").unwrap();
        path.to_path_buf()
    }

    #[test]
    fn when_an_item_ended_is_kept_and_an_old_file_takes_it_from_the_result() {
        let folder = Folder::new("ended-at");
        let path = result(&folder);
        let mut q = with_result(path.clone());
        let lost = q.add(new("b"), 2.0);
        q.stopped(lost);
        q.put_book(super::super::books::tests::book("waits"), 3.0);
        assert!(q.items[..2].iter().all(|i| i.ended.is_some()) && q.items[2].ended.is_none());
        q.items[0].ended = Some(1_000);
        let ended = |text: &str| -> Vec<Option<i64>> {
            folder.write(text);
            open(&folder.path(), "").0.unwrap().items.iter().map(|i| i.ended).collect()
        };
        let text = serde_json::to_string(&q.file()).unwrap();
        assert_eq!(ended(&text), [Some(1_000), q.items[1].ended, None]);

        let mut old: Value = serde_json::from_str(&text).unwrap();
        for item in old["items"].as_array_mut().unwrap() {
            item.as_object_mut().unwrap().remove("ended");
        }
        let written = history::written(&path).unwrap().duration_since(UNIX_EPOCH).unwrap().as_secs();
        assert_eq!(ended(&old.to_string()), [Some(written as i64), None, None]);
    }

    #[test]
    fn a_result_is_found_again_in_a_copy_of_the_folder() {
        let (from, to) = (Folder::new("made-in"), Folder::new("copied-to"));
        save(&Place::new(from.path(), false), with_result(result(&from)).file()).unwrap();
        let there = result(&to);
        from.path().copy(&to.path()).unwrap();
        from.dir().remove_dir_all().unwrap();

        let mut s = crate::state::AppState::default();
        s.playbar.opened = Some(Vec::new());
        s.queue.read(to.path());
        listen::pick(&mut s, 1);
        assert_eq!((s.playbar.opened, s.queue.items.len()), (Some(vec![there]), 1));
    }

    #[test]
    fn only_a_path_inside_the_folder_is_saved_relative_to_it() {
        let folder = Folder::new("relative");
        let outside = std::env::temp_dir().join("mimvox-elsewhere.wav");
        for (path, relative) in [(result(&folder), true), (outside, false)] {
            save(&Place::new(folder.path(), false), with_result(path.clone()).file()).unwrap();
            let saved = read(&folder.path().read_to_string().unwrap()).unwrap();
            assert_eq!(saved.items[0].path.as_ref().unwrap().is_relative(), relative);
            assert_eq!(saved.items[0].path, saved.items[0].play);
            let item = &open(&folder.path(), "").0.unwrap().items[0];
            assert_eq!((item.path.as_ref(), item.play.as_ref()), (Some(&path), Some(&path)));
        }
    }

    #[test]
    fn a_relative_path_is_saved_with_slashes_and_read_with_either_separator() {
        let folder = Folder::new("separators");
        let path = result(&folder);
        save(&Place::new(folder.path(), false), with_result(path.clone()).file()).unwrap();
        let slashes = folder.path().read_to_string().unwrap();
        assert!(slashes.contains(r#""path":"outputs/a.wav""#), "{slashes}");
        let backslashes = slashes.replace("outputs/a.wav", r"outputs\\a.wav");
        for text in [slashes, backslashes] {
            folder.write(&text);
            let item = &open(&folder.path(), "").0.unwrap().items[0];
            assert_eq!((item.path.as_ref(), item.play.as_ref()), (Some(&path), Some(&path)), "{text}");
        }
    }

    /// On Windows the folder can be given with `\\?\` at its start.
    #[test]
    fn a_result_is_named_as_the_engine_names_it_however_its_folder_is_given() {
        let [old, folder] = ["given-old", "given"].map(Folder::new);
        let start = if cfg!(windows) { r"\\?\" } else { "" };
        let given = FullPath::full(format!("{start}{}", folder.dir().display())).unwrap();
        let path = result(&folder);
        save(&Place::new(folder.path(), false), with_result(path.clone()).file()).unwrap();
        assert_eq!(open(&given.join("queue.json"), "").0.unwrap().items[0].path, Some(path.clone()));
        let mut items = with_result(result(&old)).items;
        moved(&mut items, &old.dir(), &given);
        assert_eq!(items[0].path, Some(path));
    }

    #[test]
    fn a_queue_saved_with_full_paths_reads() {
        let folder = Folder::new("full-paths");
        let path = result(&folder);
        folder.write(&serde_json::to_string(&with_result(path.clone()).file()).unwrap());
        assert_eq!(open(&folder.path(), "").0.unwrap().items[0].path, Some(path));
    }

    #[test]
    fn the_queue_in_memory_follows_its_folder() {
        let (from, to) = (Folder::new("memory-from"), Folder::new("memory-to"));
        let outside = std::env::temp_dir().join("mimvox-elsewhere.wav");
        for (path, after) in [(result(&from), result(&to)), (outside.clone(), outside)] {
            let mut q = with_result(path);
            q.place = Some(Place::new(from.path(), false));
            save(&Place::new(to.path(), false), q.file()).unwrap();
            q.read(to.path());
            assert_eq!((q.items[0].path.as_ref(), q.items[0].play.as_ref()), (Some(&after), Some(&after)));
        }
    }

    #[test]
    fn a_folder_without_the_queue_does_not_take_its_results() {
        let (from, to) = (Folder::new("stays"), Folder::new("empty"));
        let path = result(&from);
        let mut q = with_result(path.clone());
        q.place = Some(Place::new(from.path(), false));
        q.read(to.path());
        assert_eq!(q.items[0].path, Some(path));
    }
}
