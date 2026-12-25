//! The files that were opened in Edit, each with all the work on it.

use super::*;
use std::sync::Mutex;

const KEPT: usize = 50;

/// A file with its lines as edited, its photos and its tracks.
#[derive(Clone, Debug, Default, serde::Serialize, serde::Deserialize)]
#[serde(default)]
pub(in crate::ui) struct Work {
    pub(super) file: PathBuf,
    /// Size and time of change of the file when another one was opened.
    pub(super) stamp: Option<(u64, u64)>,
    pub(super) mode: Option<RedubMode>,
    pub(super) duration_s: f32,
    pub(super) segments: Vec<SavedSeg>,
    pub(super) reviewing: bool,
    pub(super) language: Option<String>,
    pub(super) from: Option<String>,
    pub(super) translated: bool,
    pub(super) lines_item: Option<u64>,
    pub(super) photos_on: bool,
    pub(super) photos_fade: bool,
    pub(super) photos_black: bool,
    pub(super) photos: Vec<(PathBuf, String)>,
    /// The other modes' transcripts, by mode.
    pub(super) others: Vec<(String, SavedText)>,
    pub(in crate::ui) tracks: Option<editor::Project>,
}

/// All but the open one, the last used first.
#[derive(Default)]
pub(in crate::ui) struct Projects {
    list: Vec<Work>,
    changes: u64,
    saved: u64,
    /// The file of the one that is asked about before it is removed.
    removing: Option<PathBuf>,
}

impl Projects {
    pub(in crate::ui) fn tracks(&self) -> impl Iterator<Item = &editor::Project> {
        self.list.iter().filter_map(|work| work.tracks.as_ref())
    }

    /// The tracks with this id, to be changed.
    pub(in crate::ui) fn change_tracks(&mut self, id: &str) -> Option<&mut editor::Project> {
        let found = self.list.iter_mut().filter_map(|work| work.tracks.as_mut()).find(|tracks| tracks.id == id);
        self.changes += u64::from(found.is_some());
        found
    }

    pub(super) fn put(&mut self, work: Work) {
        self.list.retain(|other| other.file != work.file);
        self.list.insert(0, work);
        self.list.truncate(KEPT);
        self.changes += 1;
    }

    /// The work on `file`, unless the file has changed since.
    pub(super) fn take(&mut self, file: &Path) -> Option<Work> {
        let at = self.list.iter().position(|work| work.file == file)?;
        let work = self.list.remove(at);
        self.changes += 1;
        (work.stamp.is_none() || work.stamp == editor::stamp(file)).then_some(work)
    }

    #[cfg(test)]
    pub(in crate::ui) fn put_for_test(&mut self, file: &str, tracks: editor::Project) {
        self.put(Work { file: file.into(), tracks: Some(tracks), ..Default::default() });
    }

    fn mode(&self, file: &Path) -> Option<RedubMode> {
        self.list.iter().find(|work| work.file == file)?.mode
    }

    pub(super) fn read(&mut self) {
        let text = path().and_then(|path| path.read_to_string().ok());
        if let Some(list) = text.and_then(|text| serde_json::from_str(&text).ok()) {
            self.list = list;
        }
    }

    pub(super) fn save(&mut self) {
        static WRITTEN: Mutex<u64> = Mutex::new(0);
        if self.changes == self.saved {
            return;
        }
        self.saved = self.changes;
        let (list, change) = (self.list.clone(), self.changes);
        std::thread::spawn(move || {
            let mut written = WRITTEN.lock().unwrap_or_else(|e| e.into_inner());
            let (Some(path), Ok(text)) = (path(), serde_json::to_string(&list)) else { return };
            let part = path.with_extension("json.tmp");
            if *written < change && part.write(text).is_ok() && part.rename(&path).is_ok() {
                *written = change;
            }
        });
    }
}

fn path() -> Option<FullPath> {
    crate::ui::onboarding::data_dir_in_use().map(|dir| dir.join("edit-projects.json"))
}

/// Opens the file with its work, in the mode it was left in.
fn open(s: &mut AppState, file: &Path) {
    s.redub.projects.removing = None;
    if s.redub.open_file() == Some(file) {
        return;
    }
    let mode = s.redub.projects.mode(file);
    let Some(path) = shell::checked(s, file) else { return };
    set_file(s, path);
    if let Some(mode) = mode.filter(|_| s.redub.open_file() == Some(file)) {
        set_mode(s, mode);
    }
}

fn remove(s: &mut AppState, file: &Path) {
    s.redub.projects.removing = None;
    if s.redub.open_file() == Some(file) {
        close_file(s);
    }
    let kept = &mut s.redub.projects;
    kept.list.retain(|work| work.file != file);
    kept.changes += 1;
}

fn mode_name(mode: RedubMode) -> String {
    t(match mode {
        RedubMode::Dub => "redub.mode_dub",
        RedubMode::Convert => "redub.mode_convert",
        RedubMode::Respeak => "redub.mode_respeak",
        RedubMode::Subtitles => "redub.mode_subtitles",
        RedubMode::Tracks => "redub.mode_tracks",
    })
}

fn row_of(s: &AppState, p: Palette, k: usize, file: &Path, mode: Option<RedubMode>, duration_s: f32) -> El {
    let here = s.redub.open_file() == Some(file);
    let name = file.file_name().map_or_else(|| file.display().to_string(), |n| n.to_string_lossy().into_owned());
    let key = if here { "open".to_owned() } else { k.to_string() };
    let base = row()
        .key(format!("project-{key}"))
        .w_full()
        .px(10.0)
        .py(8.0)
        .gap(8.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(if here { p.accent.alpha(0.12) } else { p.glass_hover.alpha(0.0) });
    let path = file.to_path_buf();
    if s.redub.projects.removing.as_deref() == Some(file) {
        let ask = text(t("redub.project_remove_ask")).font(ty::CAPTION).color(p.bad).wrap();
        let yes = Button::new(t("trash.delete")).danger().small().key("project-remove-yes");
        let no = Button::new(t("trash.cancel")).ghost().small().key("project-remove-no");
        let answers = row()
            .gap(8.0)
            .child(yes.on_press(move |s| remove(s, &path)).build(p))
            .child(no.on_press(|s| s.redub.projects.removing = None).build(p));
        return base.child(col().grow(1.0).min_w(0.0).gap(6.0).child(ask).child(answers));
    }
    let works = s.redub.run.as_ref().is_some_and(|run| run.file == file);
    let length = (duration_s > 0.0).then(|| fmt_time(duration_s));
    let about = mode.map(mode_name).into_iter().chain(length).collect::<Vec<_>>().join(" · ");
    let about = row()
        .w_full()
        .gap(6.0)
        .center_y()
        .children(works.then(|| status_dot(p, Tone::Accent, true)))
        .child(text(about).key("project-about").font(ty::CAPTION).color(p.text_faint).truncate());
    let words = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(2.0)
        .child(text(name.clone()).key("project-name").font(ty::LABEL).color(p.text).truncate())
        .child(about);
    let to = path.clone();
    let ask = move |s: &mut AppState| s.redub.projects.removing = Some(path.clone());
    base.hover(p.glass_hover)
        .focusable(true)
        .role("button")
        .label(tf("book.open_entry", &[("title", &name)]))
        .on_press(move |s: &mut AppState| open(s, &to))
        .child(words)
        .child(icon_button_if(
            p,
            &format!("project-remove-{key}"),
            &icons::TRASH,
            &t("redub.project_remove"),
            !works,
            ask,
        ))
}

pub(super) fn panel(s: &AppState, p: Palette, own_scroll: bool) -> El {
    let r = &s.redub;
    let open = r.open_file().map(|file| (file, Some(r.mode), source_duration(s)));
    let others = r.projects.list.iter().map(|work| (work.file.as_path(), work.mode, work.duration_s));
    let others = others.filter(|(file, ..)| r.open_file() != Some(*file));
    let rows = open.into_iter().chain(others).enumerate();
    let rows: Vec<El> = rows.map(|(k, (file, mode, duration_s))| row_of(s, p, k, file, mode, duration_s)).collect();
    let body = if rows.is_empty() {
        text(t("redub.projects_empty")).key("projects-empty").font(ty::CAPTION).color(p.text_faint).wrap()
    } else {
        col().key("projects").w_full().gap(4.0).children(rows)
    };
    let body = if own_scroll {
        col()
            .key("projects-scroll")
            .w_full()
            .grow(1.0)
            .min_h(0.0)
            .scroll(ScrollSpec { stick_bottom: false })
            .scroll_edge_fade(14.0)
            .child(body)
    } else {
        body
    };
    let panel = section_panel(p, &t("redub.projects")).key("projects-panel").w_full().gap(10.0);
    if own_scroll { panel.grow(1.0).min_h(0.0).child(body) } else { panel.child(body) }
}

pub(super) fn scene(s: &mut AppState) {
    let work = |name: &str, mode, duration_s| Work {
        file: Path::new("/home/me/Videos").join(name),
        mode: Some(mode),
        duration_s,
        ..Default::default()
    };
    s.redub.projects.list = vec![
        work("lesson-3-screen-recording.mp4", RedubMode::Dub, 754.0),
        work("podcast-episode-12.wav", RedubMode::Tracks, 1986.0),
        work("trailer-final.mov", RedubMode::Subtitles, 94.0),
    ];
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let folder = std::env::temp_dir().join(format!("mimvox-projects-{name}-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        for file in ["a.mp4", "b.wav", "photo.jpg"] {
            std::fs::write(folder.join(file), file).unwrap();
        }
        folder
    }

    fn said(words: &str) -> SavedText {
        let line = SavedSeg { text: words.into(), end: 1.0, ..Default::default() };
        SavedText { segments: vec![line], ..Default::default() }
    }

    fn words(s: &AppState) -> Vec<&str> {
        s.redub.segments.iter().map(|line| line.edit.text.as_str()).collect()
    }

    fn files(s: &AppState) -> Vec<String> {
        s.redub.projects.list.iter().map(|work| work.file.file_name().unwrap().to_string_lossy().into()).collect()
    }

    #[test]
    fn each_file_keeps_its_work_while_others_are_open() {
        let folder = folder("work");
        let (a, b) = (folder.join("a.mp4"), folder.join("b.wav"));
        let mut s = AppState::default();
        open(&mut s, &a);
        set_mode(&mut s, RedubMode::Subtitles);
        s.redub.put_lines(RedubMode::Subtitles, said("words on the screen"));
        s.redub.put_lines(RedubMode::Respeak, said("words to say"));
        s.redub.photos.restore(true, vec![(folder.join("photo.jpg"), "0:12".into())]);

        open(&mut s, &b);
        assert!(words(&s).is_empty() && s.redub.others.is_empty() && s.redub.photos.list.is_empty());
        set_mode(&mut s, RedubMode::Dub);
        s.redub.put_lines(RedubMode::Dub, said("of the other file"));

        open(&mut s, &a);
        assert_eq!((s.redub.mode, words(&s)), (RedubMode::Subtitles, vec!["words on the screen"]));
        assert_eq!((s.redub.photos.on, s.redub.photos.list[0].start.text.as_str()), (true, "0:12"));
        set_mode(&mut s, RedubMode::Respeak);
        assert_eq!((words(&s), files(&s)), (vec!["words to say"], vec!["b.wav".to_owned()]));

        clear_file(&mut s);
        assert_eq!((s.redub.open_file(), files(&s).len()), (None, 2), "closing the file keeps its work");
        set_file(&mut s, FullPath::full(&b).unwrap());
        assert_eq!(words(&s), Vec::<&str>::new(), "a file that is dropped stays in the mode that is chosen");
        set_mode(&mut s, RedubMode::Dub);
        assert_eq!(words(&s), ["of the other file"]);

        remove(&mut s, &b);
        assert_eq!((s.redub.open_file(), files(&s)), (None, vec!["a.mp4".to_owned()]));
        std::fs::write(&a, "another film").unwrap();
        open(&mut s, &a);
        assert!(words(&s).is_empty() && s.redub.photos.list.is_empty(), "the work was on another film");
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn the_projects_come_back_after_a_restart() {
        let mut s = AppState::default();
        scene(&mut s);
        s.redub.projects.list[0].others = vec![("respeak".into(), said("words"))];
        let text = serde_json::to_string(&s.redub.projects.list).unwrap();
        let back: Vec<Work> = serde_json::from_str(&text).unwrap();
        assert_eq!(serde_json::to_string(&back).unwrap(), text);
        assert_eq!(serde_json::from_str::<Vec<Work>>(r#"[{"file": "/a.wav", "later": 1}]"#).unwrap().len(), 1);
    }

    #[test]
    fn only_the_last_used_stay() {
        let mut projects = Projects::default();
        for k in 0..KEPT + 3 {
            projects.put(Work { file: format!("/{k}.wav").into(), ..Default::default() });
        }
        projects.put(Work { file: "/9.wav".into(), ..Default::default() });
        assert_eq!((projects.list.len(), projects.list[0].file.as_path()), (KEPT, Path::new("/9.wav")));
    }
}
