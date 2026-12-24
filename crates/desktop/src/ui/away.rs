pub mod choose;
pub mod fetch;
pub mod pack;
pub mod recordings;
pub mod shelf;

use super::queue::{Item, QueueState, store};
use crate::engine::path::FullPath;
use crate::state::AppState;
use std::io;

/// The worker's name for the voice that a training made.
pub(super) const TRAINED: &str = "out-0000.mimvoice";
/// Between the id and a number in the name of a folder whose result was in the way of an item with that id.
const KEPT: &str = "-kept-";

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Where {
    #[default]
    Here,
    Cloud {
        tier: u8,
    },
}

#[derive(Default)]
pub struct AwayState {
    packing: Vec<pack::Packing>,
    /// A test's data folder: a scripted run has none.
    #[cfg(test)]
    pub(super) root: Option<FullPath>,
}

/// The data folder of the queue; none while it is away, and in a scripted run.
pub fn data(s: &AppState) -> Option<FullPath> {
    #[cfg(test)]
    if s.away.root.is_some() {
        return s.away.root.clone();
    }
    if s.shell.scripted() { None } else { s.queue.data_dir(store::path) }
}

/// `<data>/away/<item id>/`, made on first use. `None` in a scripted run.
pub fn folder(s: &AppState, id: u64) -> Option<FullPath> {
    made_in(&data(s)?, id)
}

/// An id that no folder has: a queue that starts anew must not take the folder of an item it does not know.
pub(super) fn free_id(data: &FullPath) -> u64 {
    let ids = folders(data).filter_map(|(name, _)| name.parse().ok());
    ids.max().map_or(1, |id: u64| id.saturating_add(1))
}

fn folders(data: &FullPath) -> impl Iterator<Item = (String, FullPath)> {
    let folders = data.join("away").read_dir().into_iter().flatten();
    folders.filter_map(|(folder, entry)| Some((entry.file_name().into_string().ok()?, folder)))
}

/// A result that no item of the queue has, a trained voice before others. `is_own` says whether the item with this id
/// can have made a file of this name.
pub(super) fn left_result(data: &FullPath, is_own: impl Fn(u64, &str) -> bool) -> Option<FullPath> {
    let left = |(name, folder): (String, FullPath)| {
        let (number, is_kept) = name.split_once(KEPT).map_or((name.as_str(), false), |(number, _)| (number, true));
        let id: u64 = number.parse().ok()?;
        let files = folder.read_dir().ok()?.filter_map(|(_, entry)| entry.file_name().into_string().ok());
        let left = files.filter(|file| is_result(file) && (is_kept || !is_own(id, file)));
        let (is_other, file) = left.map(|file| (file != TRAINED, file)).min()?;
        Some(((is_other, id, name), folder.child(file).ok()?))
    };
    folders(data).filter_map(left).min_by(|(a, _), (b, _)| a.cmp(b)).map(|(_, file)| file)
}

/// Why a work folder goes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Why {
    /// Its result is in the results folder.
    Placed,
    /// The user said yes to losing what it holds.
    Agreed,
    /// Nothing needs it. It stays when it holds a result all the same.
    Unused,
}

/// The one way a work folder goes: what it holds may be paid for, and be nowhere else. A trained voice goes only with
/// its own item, which `has_voice`.
fn remove(folder: &FullPath, why: Why, has_voice: bool) {
    if why == Why::Unused && holds_result(folder) || !has_voice && folder.join(TRAINED).is_file() {
        eprintln!("mimvox: {folder} holds a result and stays");
        return;
    }
    said(folder.remove_dir_all(), folder);
}

/// A result has its name once it was checked and is on the disk; its details alone are of no use.
fn is_result(name: &str) -> bool {
    let is_named = name.starts_with("out-") || name == shelf::WHOLE;
    is_named && !name.ends_with(".json") && !name.ends_with(".part")
}

/// A folder that cannot be read may hold one.
fn holds_result(folder: &FullPath) -> bool {
    match folder.read_dir() {
        Ok(mut entries) => entries.any(|(_, entry)| is_result(&entry.file_name().to_string_lossy())),
        Err(e) => !matches!(e.kind(), io::ErrorKind::NotFound | io::ErrorKind::NotADirectory),
    }
}

/// The item's work folder holds a result, or its drive is not there to tell.
pub(super) fn holds(s: &AppState, id: u64) -> bool {
    let may_hold = |data: FullPath| !data.is_dir() || of(&data, id).is_some_and(|folder| holds_result(&folder));
    data(s).is_some_and(may_hold)
}

pub(super) fn results(names: Vec<String>) -> Vec<String> {
    names.into_iter().filter(|name| is_result(name)).collect()
}

/// Frees the folder's name for another item. A result in it gets another name: no item in the queue knows of it.
/// True when it did.
fn vacate(folder: &FullPath) -> io::Result<bool> {
    if !holds_result(folder) {
        return match folder.remove_dir_all() {
            Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e),
            _ => Ok(false),
        };
    }
    folder.rename(&kept_name(folder)?)?;
    Ok(true)
}

fn kept_name(folder: &FullPath) -> io::Result<FullPath> {
    let name = folder.file_name().unwrap_or_default().to_string_lossy().into_owned();
    let mut names = (1..=999).filter_map(|n| folder.with_file_name(format!("{name}{KEPT}{n}")).ok());
    names.find(|to| !to.exists()).ok_or_else(|| io::ErrorKind::AlreadyExists.into())
}

/// Removes what is in the folder but for `stay`. For a new job the results in it get a folder of their own first: the
/// new ones have the same names. True when there were any.
fn thin(folder: &FullPath, stay: &[&str], is_for_new_job: bool) -> io::Result<bool> {
    let entries = folder.read_dir()?.filter_map(|(path, entry)| Some((path, entry.file_name().into_string().ok()?)));
    let (results, others): (Vec<_>, Vec<_>) = entries.partition(|(_, name)| is_result(name));
    let is_moved = is_for_new_job && !results.is_empty();
    if is_moved {
        let kept = kept_name(folder)?;
        kept.create_dir_all()?;
        results.iter().try_for_each(|(path, name)| path.rename(&kept.child(name)?))?;
    }
    for (path, _) in others.iter().filter(|(_, name)| !stay.contains(&name.as_str())) {
        path.remove_file()?;
    }
    Ok(is_moved)
}

pub fn forget(s: &AppState, id: u64, why: Why) {
    if let Some(folder) = data(s).and_then(|data| of(&data, id)) {
        remove(&folder, why, s.queue.get(id).is_some_and(Item::may_have_a_voice));
    }
}

pub(super) fn removed(
    queue: &QueueState,
    id: u64,
    (why, has_voice): (Why, bool),
    path: impl FnOnce() -> Option<FullPath>,
) {
    if let Some(folder) = queue.data_dir(path).and_then(|data| of(&data, id)) {
        remove(&folder, why, has_voice);
    }
}

#[cfg(test)]
pub(super) fn made(queue: &QueueState, id: u64, path: impl FnOnce() -> Option<FullPath>) -> Option<FullPath> {
    made_in(&queue.data_dir(path)?, id)
}

fn made_in(data: &FullPath, id: u64) -> Option<FullPath> {
    let folder = of(data, id)?;
    match folder.create_dir_all() {
        Ok(()) => Some(folder),
        Err(e) => {
            eprintln!("mimvox: {folder} could not be made: {e}");
            None
        }
    }
}

/// The items `ids` of the queue in `data` get ids higher by `by`, which is above every id in use.
pub(super) fn renumber(data: &FullPath, mut ids: Vec<u64>, by: u64) {
    // From the highest: a new id can be the old one of an item that comes later.
    ids.sort_unstable_by(|a, b| b.cmp(a));
    for id in ids {
        clear(data, vec![id + by]);
        if let (Some(from), Some(to)) = (of(data, id), of(data, id + by)) {
            said(from.rename(&to), &from);
        }
    }
}

/// The names of the ids are free for the queue's own items.
pub(super) fn clear(data: &FullPath, ids: Vec<u64>) {
    for folder in ids.into_iter().filter_map(|id| of(data, id)) {
        said(vacate(&folder).map(drop), &folder);
    }
}

fn of(data: &FullPath, id: u64) -> Option<FullPath> {
    data.join("away").child(id.to_string()).ok()
}

fn said(result: io::Result<()>, folder: &FullPath) {
    if let Err(e) = result
        && e.kind() != io::ErrorKind::NotFound
    {
        eprintln!("mimvox: {folder} could not be moved or removed: {e}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_folder_with_a_result_goes_only_once_it_is_placed_or_after_a_yes() {
        let stage = store::Folder::new("guard");
        let folder = || of(&stage.dir(), 1).unwrap();
        let put = |name: &str| {
            folder().create_dir_all().unwrap();
            folder().child(name).unwrap().write("x").unwrap();
        };
        for name in ["out-0000.wav", "out-0001.mp4", "book.m4b"] {
            put(name);
            remove(&folder(), Why::Unused, false);
            assert!(folder().join(name).is_file(), "{name}");
            for why in [Why::Placed, Why::Agreed] {
                put(name);
                remove(&folder(), why, false);
                assert!(!folder().exists(), "{name}, {why:?}");
            }
        }
        put(TRAINED);
        for (why, has_voice, stays) in [
            (Why::Unused, true, true),
            (Why::Placed, false, true),
            (Why::Agreed, false, true),
            (Why::Agreed, true, false),
        ] {
            remove(&folder(), why, has_voice);
            assert_eq!(folder().join(TRAINED).is_file(), stays, "{why:?} {has_voice}");
        }
        let inputs = ["recipe.json", "recordings.json", "media.json", "voice-0.mimvoice"];
        for name in ["out-0000.wav.part", "out-0000.result.json"].into_iter().chain(inputs) {
            put(name);
            remove(&folder(), Why::Unused, false);
            assert!(!folder().exists(), "{name}");
        }
    }

    #[test]
    fn a_result_that_is_in_the_way_gets_another_name() {
        let stage = store::Folder::new("vacate");
        for n in 1..=2 {
            let folder = made_in(&stage.dir(), 1).unwrap();
            folder.join("out-0000.wav").write(n.to_string()).unwrap();
            clear(&stage.dir(), vec![1]);
            assert!(!folder.exists());
            let kept = folder.with_file_name(format!("1-kept-{n}")).unwrap().join("out-0000.wav");
            assert_eq!(kept.read_to_string().unwrap(), n.to_string());
        }
    }

    #[test]
    fn a_result_that_no_item_has_is_found_and_a_trained_voice_first() {
        let stage = store::Folder::new("left-result");
        let put = |path: &str| {
            let (folder, name) = path.split_once('/').unwrap();
            let folder = stage.dir().join("away").child(folder).unwrap();
            folder.create_dir_all().unwrap();
            let file = folder.child(name).unwrap();
            file.write("x").unwrap();
            file
        };
        let left = || left_result(&stage.dir(), |id, file| id == 1 && file != TRAINED);
        assert_eq!(left(), None);
        for path in ["1/out-0000.wav", "2/voice-0.mimvoice", "2-kept-1/out-0000.done.json", "notes/out-0000.wav"] {
            put(path);
        }
        assert_eq!(left(), None);
        for path in ["1-kept-2/out-0001.mp4", "1-kept-1/book.m4b", "9/out-0000.mimvoice", "1-kept-3/out-0000.mimvoice"]
        {
            let file = put(path);
            assert_eq!(left(), Some(file), "{path}");
        }
        let own = put("1/out-0000.mimvoice");
        assert_eq!(left(), Some(own));
    }

    #[test]
    fn a_folder_that_is_thinned_for_a_new_job_keeps_no_result_under_its_name() {
        let stage = store::Folder::new("thin");
        for is_for_new_job in [false, true] {
            let folder = made_in(&stage.dir(), 1).unwrap();
            for name in ["recipe.json", "voice-0.mimvoice", "out-0002.mp3", TRAINED, "out-0002.mp3.part"] {
                folder.join(name).write("x").unwrap();
            }
            assert_eq!(thin(&folder, &["recipe.json"], is_for_new_job).unwrap(), is_for_new_job);
            let names = |folder: &FullPath| {
                let mut names: Vec<_> =
                    folder.read_dir().unwrap().map(|(_, entry)| entry.file_name().into_string().unwrap()).collect();
                names.sort();
                names
            };
            let results = [TRAINED, "out-0002.mp3"];
            if is_for_new_job {
                assert_eq!(names(&folder), ["recipe.json"]);
                assert_eq!(names(&folder.with_file_name("1-kept-1").unwrap()), results);
            } else {
                assert_eq!(names(&folder), [&results[..], &["recipe.json"]].concat());
            }
        }
    }
}
