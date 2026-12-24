//! The folder of a book that is made elsewhere: its chapters come one by one, and stand as in a book made here.

use super::fetch::{PLACING, put_new};
use crate::engine::path::FullPath;
use mimvox_licence::cloud::Recipe;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, HashSet};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::PoisonError;

pub(in crate::ui) const WHOLE: &str = "book.m4b";
pub(super) const NOTE: &str = "placed.json";

/// The engine's `safe_name`: a local book of this title is named so too.
fn safe_name(name: &str, limit: usize) -> String {
    let is_bad = |c: char| c < ' ' || r#"<>:"/\|?*"#.contains(c);
    let plain: String = name.chars().map(|c| if is_bad(c) { ' ' } else { c }).collect();
    let words = plain.split_whitespace().collect::<Vec<_>>().join(" ");
    let short: String = words.trim_matches([' ', '.']).chars().take(limit).collect();
    let short = short.trim_end_matches([' ', '.']);
    if is_device(short) { format!("_{short}") } else { short.to_owned() }
}

fn is_device(name: &str) -> bool {
    let name = name.split('.').next().unwrap_or_default().to_lowercase();
    let is_numbered =
        |of: &str| name.strip_prefix(of).is_some_and(|n| n.len() == 1 && n.bytes().all(|b| b.is_ascii_digit()));
    matches!(name.as_str(), "con" | "prn" | "aux" | "nul") || is_numbered("com") || is_numbered("lpt")
}

fn or(name: String, other: &str) -> String {
    if name.is_empty() { other.to_owned() } else { name }
}

/// "07 - The Storm": the chapter's number in two digits (three from 100 chapters), then its safe title.
fn chapter_name(number: usize, of: usize, title: &str) -> String {
    let digits = of.to_string().len().max(2);
    format!("{number:0digits$} - {}", or(safe_name(title, 60), "Chapter"))
}

fn books(data: &FullPath) -> FullPath {
    data.join("outputs").join("books")
}

/// The engine makes a book's folder with its first chapter: until then only the book says that the name is taken.
fn promised(data: &FullPath) -> HashSet<String> {
    let folder = |book: FullPath| {
        let book: Value = serde_json::from_slice(&book.join("book.json").read().ok()?).ok()?;
        let name = Path::new(book["folder"].as_str()?).file_name()?.to_str()?;
        Some(name.to_lowercase())
    };
    data.join("books").read_dir().into_iter().flatten().filter_map(|(book, _)| folder(book)).collect()
}

/// `<data>/outputs/books/<title>` or `<title> (2)`…, made new.
fn book_folder(data: &FullPath, title: &str) -> io::Result<FullPath> {
    let (books, name, promised) = (books(data), or(safe_name(title, 80), "Book"), promised(data));
    books.create_dir_all()?;
    let mut n = 1;
    loop {
        let own = if n == 1 { name.clone() } else { format!("{name} ({n})") };
        n += 1;
        if promised.contains(&own.to_lowercase()) {
            continue;
        }
        let folder = books.child(own)?;
        match folder.create_dir_with(&std::fs::DirBuilder::new()) {
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
            made => return made.map(|()| folder),
        }
    }
}

#[derive(Serialize, Deserialize)]
struct Placed {
    file: String,
    sha256: String,
    bytes: u64,
}

/// What is written before a file is placed: after a crash it tells our files from others.
#[derive(Default, Serialize, Deserialize)]
struct Note {
    folder: Option<String>,
    /// By the name in the cloud.
    files: BTreeMap<String, Placed>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Count {
    /// The chapters that arrived, wherever the user put them since.
    pub came: usize,
    pub all: usize,
    /// The places in the request of those that did not come and can be sent alone.
    pub left: Vec<u32>,
    /// A chapter that arrived is not in the folder any more: the cloud may still give it again.
    pub has_moved: bool,
    /// The one file of the whole book is there, or was not asked for.
    pub has_m4b: bool,
    pub folder: Option<PathBuf>,
}

/// A chapter that is read.
struct Chapter {
    /// The place in the request.
    at: u32,
    /// The place in the source, else the place among those read.
    number: usize,
    title: String,
    /// The request is for the rest of a book, and this chapter came before: it counts wherever the user put it.
    came_before: bool,
}

pub struct Shelf {
    data: FullPath,
    /// The item's work folder.
    work: FullPath,
    title: String,
    chapters: Vec<Chapter>,
    /// How many chapters the source has, when the request says it.
    total: usize,
    wants_m4b: bool,
    note: Note,
}

pub fn place_in_request(name: &str) -> Option<(u32, &str)> {
    let (at, ext) = name.strip_prefix("out-")?.split_once('.')?;
    (!ext.contains('.')).then_some((at.parse().ok()?, ext))
}

impl Shelf {
    pub fn open(data: &FullPath, work: &FullPath, title: &str) -> io::Result<Shelf> {
        let note = match work.join(NOTE).read() {
            Ok(note) => serde_json::from_slice(&note).unwrap_or_default(),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Note::default(),
            Err(e) => return Err(e),
        };
        // Without it the chapters are still placed, by their numbers.
        let recipe: Option<Recipe> =
            work.join("recipe.json").read().ok().and_then(|recipe| serde_json::from_slice(&recipe).ok());
        let (mut chapters, mut total, mut wants_m4b) = (Vec::new(), 0, false);
        if let Some(recipe) = recipe {
            for (place, (at, came_before)) in (1..).zip(super::pack::read_chapters(&recipe)) {
                let chapter = &recipe.params["chapters"][at as usize];
                let title = chapter["title"].as_str().unwrap_or_default().trim();
                let title = or(title.to_owned(), &format!("Chapter {}", at + 1));
                let number = chapter["number"].as_u64().map_or(place, |number| number as usize);
                chapters.push(Chapter { at, number, title, came_before });
            }
            total = recipe.params["total"].as_u64().unwrap_or_default() as usize;
            wants_m4b = recipe.params["m4b"] == true;
        }
        Ok(Shelf { data: data.clone(), work: work.clone(), title: title.to_owned(), chapters, total, wants_m4b, note })
    }

    pub fn folder(&self) -> Option<FullPath> {
        let folder = books(&self.data).child(self.note.folder.as_ref()?).ok()?;
        folder.is_dir().then_some(folder)
    }

    fn made_folder(&mut self) -> io::Result<FullPath> {
        if let Some(name) = &self.note.folder {
            let folder = books(&self.data).child(name)?;
            if folder.is_dir() || !promised(&self.data).contains(&name.to_lowercase()) {
                folder.create_dir_all()?;
                return Ok(folder);
            }
        }
        let folder = book_folder(&self.data, &self.title)?;
        self.note.folder = folder.file_name().map(|name| name.to_string_lossy().into_owned());
        self.save()?;
        Ok(folder)
    }

    fn save(&self) -> io::Result<()> {
        self.work.join(NOTE).write_synced(serde_json::to_vec(&self.note)?)
    }

    /// The file's name without the end, and the end.
    fn name_of<'a>(&self, name: &'a str) -> (String, &'a str) {
        if name == WHOLE {
            return (or(safe_name(&self.title, 80), "Book"), "m4b");
        }
        let Some((at, ext)) = place_in_request(name) else {
            let (stem, ext) = name.rsplit_once('.').unwrap_or((name, "bin"));
            return (safe_name(stem, 80), ext);
        };
        let found = self.chapters.iter().find(|chapter| chapter.at == at);
        let (number, title) = found.map_or((at as usize + 1, ""), |chapter| (chapter.number, chapter.title.as_str()));
        let last = self.chapters.iter().map(|chapter| chapter.number).max().unwrap_or_default();
        (chapter_name(number, last.max(self.total), title), ext)
    }

    fn is_there(&self, name: &str) -> bool {
        let Some((folder, placed)) = self.folder().zip(self.note.files.get(name)) else { return false };
        folder.child(&placed.file).is_ok_and(|file| file.metadata().is_ok_and(|about| about.len() == placed.bytes))
    }

    /// The result `name` of the cloud is in the folder.
    pub fn holds(&self, name: &str, sha256: &str, bytes: u64) -> bool {
        let is_same = |placed: &Placed| placed.sha256 == sha256 && placed.bytes == bytes;
        self.note.files.get(name).is_some_and(is_same) && self.is_there(name)
    }

    /// Moves the fetched result `name` into the folder, under a free name.
    pub fn put(&mut self, name: &str, sha256: &str, bytes: u64) -> io::Result<()> {
        let from = self.work.child(name)?;
        if self.holds(name, sha256, bytes) {
            let _ = from.remove_file();
            return Ok(());
        }
        let _one_at_a_time = PLACING.lock().unwrap_or_else(PoisonError::into_inner);
        let folder = self.made_folder()?;
        let (stem, ext) = self.name_of(name);
        let mut n = 1;
        loop {
            let file = if n == 1 { format!("{stem}.{ext}") } else { format!("{stem} ({n}).{ext}") };
            n += 1;
            let to = folder.child(&file)?;
            let is_own = self.note.files.get(name).is_some_and(|placed| placed.file == file);
            if is_own && bytes > 0 && to.metadata().is_ok_and(|about| about.len() == 0) {
                // `put_new` took the name with an empty file, and the app ended.
                to.remove_file()?;
            }
            if to.symlink_metadata().is_ok() {
                continue;
            }
            self.note.files.insert(name.to_owned(), Placed { file, sha256: sha256.to_owned(), bytes });
            self.save()?;
            match put_new(&from, &to) {
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
                put => {
                    // The server deletes its copy once the app has the book.
                    sync(&folder);
                    return put;
                }
            }
        }
    }

    /// Places what was fetched whole and is still in the work folder.
    pub fn place_all(&mut self) -> io::Result<()> {
        let names: Vec<String> =
            self.work.read_dir()?.filter_map(|(_, entry)| entry.file_name().into_string().ok()).collect();
        for name in names.iter().filter(|name| *name == WHOLE || place_in_request(name).is_some()) {
            let bytes = self.work.child(name)?.metadata()?.len();
            let known = self.note.files.get(name).filter(|placed| placed.bytes == bytes);
            let sha256 = known.map(|placed| placed.sha256.clone()).unwrap_or_default();
            self.put(name, &sha256, bytes)?;
        }
        Ok(())
    }

    /// The places in the request of the chapters whose results are not among `names`.
    pub fn others(&self, names: &[String]) -> Vec<u32> {
        let named: HashSet<u32> = names.iter().filter_map(|name| Some(place_in_request(name)?.0)).collect();
        self.chapters.iter().map(|chapter| chapter.at).filter(|at| !named.contains(at)).collect()
    }

    /// `have` names the results that arrived.
    pub fn count(&self, have: &[String]) -> Count {
        let at = |name: &String| Some(place_in_request(name)?.0);
        let there = self.note.files.keys().filter(|name| self.is_there(name));
        let before = self.chapters.iter().filter(|chapter| chapter.came_before).map(|chapter| chapter.at);
        let here: HashSet<u32> = there.filter_map(at).chain(before).collect();
        let came: HashSet<u32> = have.iter().filter_map(at).chain(here.iter().copied()).collect();
        let is_left = |at: &u32| !self.wants_m4b && !came.contains(at);
        Count {
            came: came.len(),
            all: self.chapters.len(),
            left: self.chapters.iter().map(|chapter| chapter.at).filter(is_left).collect(),
            has_moved: came.len() > here.len(),
            has_m4b: !self.wants_m4b || self.is_there(WHOLE),
            folder: self.folder().map(|folder| folder.to_path_buf()),
        }
    }
}

// The names that each synced folder had.
#[cfg(test)]
thread_local!(static SYNCED: std::cell::RefCell<Vec<Vec<String>>> = const { std::cell::RefCell::new(Vec::new()) });

fn sync(folder: &FullPath) {
    folder.sync_names();
    #[cfg(test)]
    SYNCED.with_borrow_mut(|synced| {
        let names =
            folder.read_dir().into_iter().flatten().filter_map(|(_, entry)| entry.file_name().into_string().ok());
        synced.push(names.collect());
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::queue::store::Folder;
    use serde_json::json;

    /// The engine names a local book's folder and chapters: `safe_name`, `_name_files` and `_create` in
    /// `engine/src/mimvox_engine/book.py`.
    const ENGINE: &str = include_str!("../../../../../engine/src/mimvox_engine/book.py");

    #[test]
    fn a_title_becomes_the_file_name_the_engine_gives_it() {
        for (title, name) in [
            ("A/B: C?", "A B C"),
            ("  The   Storm. ", "The Storm"),
            ("", ""),
            ("  ", ""),
            ("...", ""),
            ("con", "_con"),
            ("Lpt1.txt", "_Lpt1.txt"),
            ("Console", "Console"),
            ("com10", "com10"),
            ("a\tb\u{1}c", "a b c"),
        ] {
            assert_eq!(safe_name(title, 80), name, "{title:?}");
        }
        assert_eq!(safe_name(&"ж".repeat(200), 80), "ж".repeat(80));
        assert_eq!(safe_name(&format!("{} b", "a".repeat(79)), 80), "a".repeat(79));
        for line in [
            r#"_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')"#,
            r#"s = re.sub(r"\s+", " ", _BAD_NAME.sub(" ", name or "")).strip(" .")"#,
            r#"s = s[:limit].rstrip(" .")"#,
            r#"if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):"#,
        ] {
            assert!(ENGINE.contains(line), "{line}");
        }
    }

    #[test]
    fn a_chapter_is_named_as_in_a_local_book() {
        assert_eq!(chapter_name(7, 12, "The Storm"), "07 - The Storm");
        assert_eq!(chapter_name(7, 120, "The Storm"), "007 - The Storm");
        assert_eq!(chapter_name(1, 1, "?"), "01 - Chapter");
        assert_eq!(chapter_name(1, 1, &"a".repeat(200)), format!("01 - {}", "a".repeat(60)));
        for line in [
            "_name_files(chapters, settings, max(2, len(str(max(total, _last_number(chapters))))))",
            r#"_free_name(f"{n:0{width}d} - {safe_name(c['title'], 60) or 'Chapter'}""#,
            r#"name = safe_name(title) or "Book""#,
            r#"folder = root / f"{name} ({n})""#,
        ] {
            assert!(ENGINE.contains(line), "{line}");
        }
    }

    fn name(folder: &FullPath) -> String {
        folder.file_name().unwrap().to_str().unwrap().to_owned()
    }

    #[test]
    fn a_second_book_of_one_title_gets_its_own_folder() {
        let data = Folder::new("shelf-second");
        let folders = [(); 3].map(|()| name(&book_folder(&data.dir(), "Title").unwrap()));
        assert_eq!(folders, ["Title", "Title (2)", "Title (3)"]);
        assert_eq!(name(&book_folder(&data.dir(), "?").unwrap()), "Book");
        assert!(data.dir().join("outputs").join("books").join("Title (2)").is_dir());
    }

    #[test]
    fn a_folder_that_a_local_book_will_make_is_not_taken() {
        let data = Folder::new("shelf-promised");
        let book = data.dir().join("books").join("title-1");
        book.create_dir_all().unwrap();
        for (folder, given) in [("outputs/books/title", "Title (2)"), ("/elsewhere/Other", "Other (2)")] {
            book.join("book.json").write(json!({ "folder": folder }).to_string()).unwrap();
            let title = given.strip_suffix(" (2)").unwrap();
            assert_eq!(name(&book_folder(&data.dir(), title).unwrap()), given);
        }
    }

    struct Stage {
        data: Folder,
    }

    impl Stage {
        fn new(name: &str, m4b: bool) -> Stage {
            let data = Folder::new(&format!("shelf-{name}"));
            let chapter = |title: &str, text: &str| json!({ "title": title, "text": text });
            let params = json!({
                "title": "The Book", "voice_id": "anna", "m4b": m4b,
                "chapters": [chapter("One", "a"), chapter("", "b"), chapter("Three", "."), chapter("Four", "d")],
            });
            let stage = Stage { data };
            stage.work().create_dir_all().unwrap();
            let recipe = serde_json::to_vec(&super::super::pack::book(params, "zonos").recipe).unwrap();
            stage.work().join("recipe.json").write(recipe).unwrap();
            stage
        }

        fn work(&self) -> FullPath {
            self.data.dir().join("away").join("7")
        }

        /// As a new run opens it.
        fn shelf(&self) -> Shelf {
            Shelf::open(&self.data.dir(), &self.work(), "The Book").unwrap()
        }

        fn put(&self, name: &str, sound: &str) -> io::Result<()> {
            self.work().child(name).unwrap().write(sound).unwrap();
            self.shelf().put(name, sound, sound.len() as u64)
        }

        fn files(&self) -> Vec<(String, String)> {
            let folder = self.data.dir().join("outputs").join("books").join("The Book");
            let mut files: Vec<_> =
                folder.read_dir().unwrap().map(|(path, _)| (name(&path), path.read_to_string().unwrap())).collect();
            files.sort();
            files
        }
    }

    fn pair(name: &str, sound: &str) -> (String, String) {
        (name.into(), sound.into())
    }

    #[test]
    fn chapters_are_numbered_among_those_with_words() {
        let stage = Stage::new("numbers", false);
        for (name, sound) in [("out-0003.mp3", "four"), ("out-0000.mp3", "one"), ("out-0001.mp3", "two")] {
            stage.put(name, sound).unwrap();
        }
        // The engine's name for a chapter without a title, by its place in the request.
        let files = [pair("01 - One.mp3", "one"), pair("02 - Chapter 2.mp3", "two"), pair("03 - Four.mp3", "four")];
        assert_eq!(stage.files(), files);
        assert_eq!(
            stage.shelf().count(&[]),
            Count {
                came: 3,
                all: 3,
                left: vec![],
                has_moved: false,
                has_m4b: true,
                folder: stage.shelf().folder().map(|f| f.to_path_buf())
            }
        );
    }

    #[test]
    fn a_picked_chapter_has_the_number_it_has_in_the_source_also_among_the_rest() {
        let data = Folder::new("shelf-source");
        let work = data.dir().join("away").join("7");
        work.create_dir_all().unwrap();
        let chapter = |number: u32, text: &str| json!({ "title": "Part", "text": text, "number": number });
        let chapters = [chapter(4, "a"), chapter(5, "."), chapter(9, "c")];
        let params = json!({ "title": "The Book", "voice_id": "anna", "total": 120, "chapters": chapters });
        let first = super::super::pack::book(params, "zonos").recipe;
        work.join("recipe.json").write(serde_json::to_vec(&first).unwrap()).unwrap();
        let put = |name: &str| {
            work.child(name).unwrap().write(name).unwrap();
            Shelf::open(&data.dir(), &work, "The Book").unwrap().put(name, name, name.len() as u64).unwrap();
        };
        put("out-0000.mp3");
        assert_eq!(Shelf::open(&data.dir(), &work, "The Book").unwrap().count(&[]).all, 2, "one has no words");
        let rest = super::super::pack::rest(&work, &[2]).unwrap().recipe;
        work.join("recipe.json").write(serde_json::to_vec(&rest).unwrap()).unwrap();
        put("out-0002.mp3");
        let folder = Shelf::open(&data.dir(), &work, "The Book").unwrap().folder().unwrap();
        let mut files: Vec<String> = folder.read_dir().unwrap().map(|(path, _)| name(&path)).collect();
        files.sort();
        assert_eq!(files, ["004 - Part.mp3", "009 - Part.mp3"]);
    }

    #[test]
    fn the_whole_book_has_the_books_name() {
        let stage = Stage::new("m4b", true);
        stage.put("out-0000.mp3", "one").unwrap();
        assert!(!stage.shelf().count(&[]).has_m4b);
        stage.put("book.m4b", "all").unwrap();
        assert_eq!(stage.files(), [pair("01 - One.mp3", "one"), pair("The Book.m4b", "all")]);
        let count = stage.shelf().count(&[]);
        assert_eq!((count.came, count.all, count.has_m4b), (1, 3, true));
    }

    #[test]
    fn a_chapter_is_placed_once_also_after_a_crash_between_the_file_and_its_note() {
        let stage = Stage::new("crash", false);
        stage.put("out-0000.mp3", "one").unwrap();
        assert!(stage.shelf().holds("out-0000.mp3", "one", 3));
        assert!(!stage.shelf().holds("out-0000.mp3", "other", 3) && !stage.shelf().holds("out-0001.mp3", "one", 3));
        // The hard link was made, and the first name was not removed yet.
        stage.work().join("out-0000.mp3").write("one").unwrap();
        stage.put("out-0000.mp3", "one").unwrap();
        assert_eq!(stage.files(), [pair("01 - One.mp3", "one")]);
        assert!(!stage.work().join("out-0000.mp3").exists());
    }

    #[test]
    fn a_name_that_was_taken_by_an_empty_file_before_a_crash_is_used() {
        let stage = Stage::new("empty", false);
        stage.put("out-0000.mp3", "one").unwrap();
        let placed = stage.shelf().folder().unwrap().join("01 - One.mp3");
        placed.write("").unwrap();
        assert!(!stage.shelf().holds("out-0000.mp3", "one", 3));
        stage.put("out-0000.mp3", "one").unwrap();
        assert_eq!(stage.files(), [pair("01 - One.mp3", "one")]);
    }

    #[test]
    fn a_file_of_the_user_is_never_replaced() {
        let stage = Stage::new("own", false);
        stage.put("out-0000.mp3", "one").unwrap();
        let folder = stage.shelf().folder().unwrap();
        folder.join("02 - Chapter 2.mp3").write("mine").unwrap();
        folder.join("01 - One.mp3").write("cut by me").unwrap();
        stage.put("out-0001.mp3", "two").unwrap();
        stage.put("out-0000.mp3", "one").unwrap();
        let files = [
            pair("01 - One (2).mp3", "one"),
            pair("01 - One.mp3", "cut by me"),
            pair("02 - Chapter 2 (2).mp3", "two"),
            pair("02 - Chapter 2.mp3", "mine"),
        ];
        assert_eq!(stage.files(), files);
    }

    #[test]
    fn a_chapter_that_was_made_twice_does_not_replace_the_first() {
        let stage = Stage::new("twice", false);
        stage.put("out-0000.mp3", "one").unwrap();
        stage.put("out-0000.mp3", "new").unwrap();
        assert_eq!(stage.files(), [pair("01 - One (2).mp3", "new"), pair("01 - One.mp3", "one")]);
        assert_eq!(stage.shelf().count(&[]).came, 1);
    }

    #[test]
    fn what_was_fetched_and_not_placed_is_placed_at_the_end() {
        let stage = Stage::new("left", false);
        for name in ["out-0000.mp3", "out-0001.mp3.part", "voice-0.mimvoice"] {
            stage.work().child(name).unwrap().write(name).unwrap();
        }
        let mut shelf = stage.shelf();
        assert_eq!((shelf.count(&[]).came, shelf.count(&[]).folder), (0, None));
        shelf.place_all().unwrap();
        assert_eq!(stage.files(), [pair("01 - One.mp3", "out-0000.mp3")]);
        assert_eq!(stage.shelf().count(&[]).came, 1);
    }

    #[test]
    fn a_chapter_that_left_the_folder_is_not_counted() {
        let stage = Stage::new("gone", false);
        stage.put("out-0000.mp3", "one").unwrap();
        stage.put("out-0001.mp3", "two").unwrap();
        stage.shelf().folder().unwrap().join("01 - One.mp3").remove_file().unwrap();
        assert_eq!(stage.shelf().count(&[]).came, 1);
        stage.shelf().folder().unwrap().remove_dir_all().unwrap();
        assert_eq!((stage.shelf().count(&[]).came, stage.shelf().count(&[]).folder), (0, None));
        stage.put("out-0000.mp3", "one").unwrap();
        assert_eq!(stage.files(), [pair("01 - One.mp3", "one")]);
    }

    #[test]
    fn a_deleted_folder_that_a_local_book_will_make_is_not_taken_again() {
        let stage = Stage::new("gone-promised", false);
        stage.put("out-0000.mp3", "one").unwrap();
        stage.shelf().folder().unwrap().remove_dir_all().unwrap();
        let book = stage.data.dir().join("books").join("the-book-1");
        book.create_dir_all().unwrap();
        book.join("book.json").write(json!({ "folder": "outputs/books/The Book" }).to_string()).unwrap();
        stage.put("out-0001.mp3", "two").unwrap();
        assert_eq!(stage.shelf().folder().map(|folder| name(&folder)).as_deref(), Some("The Book (2)"));
        assert!(!stage.data.dir().join("outputs/books/The Book").exists());
        assert_eq!(stage.shelf().count(&[]).came, 1);
    }

    #[test]
    fn the_folder_is_synced_with_the_chapter_in_it() {
        let stage = Stage::new("synced", false);
        SYNCED.take();
        stage.put("out-0000.mp3", "one").unwrap();
        assert_eq!(SYNCED.take(), [vec!["01 - One.mp3".to_owned()]]);
    }
}
