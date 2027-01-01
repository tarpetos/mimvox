use super::*;
use crate::ui::queue::Made as Landed;

const TOLD: &str = r#"{"duration_s":734.5,"elapsed_s":91.0,"format":"mp3","segments":40}"#;
const ABOUT: &str = r#"{"kind":"redub","mode":"dub","voice_id":"imported","voice_name":"voice-0","source_name":"media.mp4",
    "to":"cs","path":"/worker/redub_1.mp3","video_path":"/worker/redub_1.mp4","duration_s":734.5,"elapsed_s":91.0}"#;
const CHANGED: &str = "The file has changed or is not where it was. Choose it again in Edit.";

impl Stage {
    fn film(&self) -> FullPath {
        self.folder.dir().join("films/Our Film.mp4")
    }

    /// A dub of a film of 12 minutes, being packed.
    pub(super) fn dubs(name: &str) -> (Stage, u64) {
        let mut t = Stage::new(name);
        t.folder.dir().join("films").create_dir_all().unwrap();
        t.film().write("a film").unwrap();
        let params = json!({ "path": t.film(), "voice_id": "anna", "target_language": "cs", "output": "video" });
        let draft = pack::dub(params.clone(), &t.film(), 734.0, "zonos");
        let new = queue::New {
            kind: Kind::Dub,
            text: "Our Film.mp4".into(),
            lang: "cs".into(),
            params: super::super::super::with_media(params, 734, pack::Stamp::of(&t.film()).unwrap()),
            ..new("")
        };
        let offer = Offer { tier: 0, workers: 1, cards: 1, credits: 294, about_s: 1.0 };
        let id = add(&mut t.s, new, draft, &offer).unwrap();
        t.settle();
        (t, id)
    }

    pub(super) fn sent_dub(name: &str) -> (Stage, u64) {
        let (mut t, id) = Stage::dubs(name);
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        (t, id)
    }

    fn sidecar(&self) -> serde_json::Value {
        let name = self.outputs().into_iter().find(|name| name.ends_with(".result.json")).unwrap();
        serde_json::from_slice(&self.folder.dir().join("outputs").child(name).unwrap().read().unwrap()).unwrap()
    }
}

fn dub_created() -> Created {
    Created { uploads: ["recipe.json", "voice-0.mimvoice", "media.mp4"].map(link).to_vec(), ..created() }
}

pub(super) fn dubbed() -> View {
    let results = vec![
        file("out-0000.mp3", SOUND),
        file("out-0000.mp4", "a picture"),
        file("out-0000.result.json", ABOUT),
        file("out-0000.done.json", TOLD),
    ];
    View { results, next: 4, pct: 1.0, ..view(State::Done, 2) }
}

fn without(name: &str) -> View {
    let mut view = dubbed();
    view.results.retain(|made| made.name != name);
    view
}

#[test]
fn the_job_has_the_items_seconds_and_the_users_file() {
    let (t, id) = Stage::sent_dub("dub-life");
    let job = t.fake.jobs.borrow()[0].clone();
    assert_eq!((job.kind, job.model.as_str(), job.parts, job.credits), (JobKind::Dub, "zonos", vec![734], 294));
    let files: Vec<_> = job.files.iter().map(|file| (file.name.as_str(), file.bytes)).collect();
    assert_eq!((&files[1..], files[0].0), ([("voice-0.mimvoice", 8), ("media.mp4", 6)].as_slice(), "recipe.json"));
    assert_eq!((t.count("put"), t.count("put https://store/media.mp4")), (3, 1));
    assert_eq!((t.away(id).phase, t.away(id).parts), (Phase::Starting, 1));
}

#[test]
fn a_finished_dub_is_the_users_video_with_its_sound() {
    let (mut t, id) = Stage::sent_dub("dub-done");
    t.hears(Ok(vec![dubbed()]));
    t.steps();
    let names = t.outputs();
    let stem = names[0].strip_suffix(".mp3").unwrap();
    assert!(stem.starts_with("edit_") && stem.ends_with("-1"), "{names:?}");
    assert_eq!(names[1..], [format!("{stem}.mp4"), format!("{stem}.result.json")]);
    let (outputs, item) = (t.folder.dir().join("outputs"), t.item(id));
    let (sound, video) = (outputs.child(&names[0]).unwrap(), outputs.child(&names[1]).unwrap());
    assert_eq!((item.status, item.path.as_deref(), item.play.as_deref()), (Status::Done, Some(&*video), Some(&*sound)));
    assert_eq!((item.duration_s, item.elapsed_s, item.personal), (734.5, Some(91.0), false));
    let about = t.sidecar();
    let said = ["voice_id", "voice_name", "source_name", "to", "format"].map(|key| about[key].as_str().unwrap());
    assert_eq!(said, ["anna", "Anna", "Our Film.mp4", "cs", "mp3"]);
    assert!(about["elapsed_s"].is_null(), "the tab estimates this computer's time from its results");
    let list = |kind| bring::list_of(kind) == crate::ui::trash::Kind::Redub;
    assert_eq!([Kind::Dub, Kind::Speak].map(list), [true, false], "the list that is asked for again");
    assert!(!t.away_folder(id).exists() && t.film().is_file(), "the user's file stays");
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    assert_eq!((t.count("received"), t.away(id).unreported), (1, false));
}

#[test]
fn a_dub_says_where_words_may_be_missing_also_after_a_restart() {
    const TOLD_MORE: &str = r#"{"duration_s":734.5,"unsaid":["Then the girl left."],"of_a_newer_worker":1}"#;
    let (mut t, id) = Stage::sent_dub("dub-unsaid");
    let mut view = dubbed();
    view.results[3] = file("out-0000.done.json", TOLD_MORE);
    t.s.shell.toasts.clear();
    t.hears(Ok(vec![view]));
    t.steps();
    let says = tf("queue.unsaid", &[("places", &"Then the girl left.")]);
    assert!(t.s.shell.toasts.iter().any(|toast| toast.tone == Tone::Warning && toast.text == says));
    assert_eq!(t.error(id), (Status::Done, Some(says.as_str())));
    let t = t.restarted();
    assert_eq!(t.error(id), (Status::Done, Some(says.as_str())));
}

#[test]
fn a_dub_of_a_sound_or_without_a_sidecar_lands_too() {
    let (mut t, id) = Stage::sent_dub("dub-sound");
    t.hears(Ok(vec![without("out-0000.mp4")]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len(), t.item(id).path == t.item(id).play), (Status::Done, 2, true));
    assert!(t.sidecar()["video_path"].is_null());

    let (mut t, id) = Stage::sent_dub("dub-bare");
    t.hears(Ok(vec![without("out-0000.result.json")]));
    t.steps();
    assert_eq!((t.item(id).status, t.item(id).duration_s, t.outputs().len()), (Status::Done, 734.5, 3));
    let about = t.sidecar();
    let said = ["kind", "mode", "voice_name", "source_name"].map(|key| about[key].as_str().unwrap());
    assert_eq!(said, ["redub", "dub", "Anna", "Our Film.mp4"]);
    assert_eq!(about["licence"], json!(licence::label(&t.s)), "else it would be for personal use only");
}

#[test]
fn a_dub_is_packed_again_after_a_restart_with_the_seconds_that_were_agreed() {
    let (t, id) = Stage::dubs("dub-packing-exit");
    let mut t = t.restarted();
    assert_eq!(t.exports(), 1);
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
    t.run(At::Step(id));
    let _ = t.work(At::Step(id));
    let job = t.fake.jobs.borrow()[0].clone();
    assert_eq!((job.kind, job.parts, job.files.last().unwrap().name.as_str()), (JobKind::Dub, vec![734], "media.mp4"));
}

#[test]
fn a_dub_whose_file_went_or_changed_fails_before_anything_is_paid() {
    for change in [(|film| film.remove_file().unwrap()) as fn(FullPath), |film| film.write("another film").unwrap()] {
        for restarts in [true, false] {
            let (mut t, id) = Stage::dubs("dub-gone");
            change(t.film());
            if restarts {
                t = t.restarted();
            }
            if t.item(id).status == Status::Running {
                t.pack(id);
            }
            assert_eq!((t.error(id), t.log()), ((Status::Failed, Some(CHANGED)), vec![]));
        }
    }
}

#[test]
fn a_dub_that_was_taken_and_lost_its_file_is_cancelled() {
    let (mut t, id) = Stage::dubs("dub-lost");
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.film().write("another film").unwrap();
    t.run(At::Step(id));
    assert!(t.away(id).cancelling);
    let returned = View { returned: 294, ..view(State::Cancelled, 3) };
    t.fake.views.borrow_mut().push_back(Ok(returned));
    t.run(At::Word(id));
    assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(CHANGED)), 294));
    assert_eq!((t.count("put"), t.count("cancel")), (0, 1));
}

/// The server knows the key: the files are there, and the job goes on to its result.
fn is_followed_without_its_film(mut t: Stage, id: u64, key: &str) {
    t.fake.takes.borrow_mut().push_back(Ok(Created { uploads: vec![], ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 1)));
    t.settle();
    t.steps();
    assert_eq!((t.error(id), t.log()), ((Status::Running, None), vec!["take".into(), "start job-1".into()]));
    let job = t.fake.jobs.borrow()[0].clone();
    assert_eq!((job.r#ref.as_str(), job.files.last().unwrap().bytes), (key, 6), "what was asked for the first time");
    t.hears(Ok(vec![dubbed()]));
    t.steps();
    assert_eq!((t.error(id), t.outputs().len(), t.count("cancel")), ((Status::Done, None), 3, 0));
}

#[test]
fn a_dub_with_a_lost_answer_and_another_film_brings_its_credits_back() {
    for loses in LOSSES {
        let (mut t, id) = Stage::dubs("dub-lost-answer");
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.steps();
        let mut t = t.restarted();
        loses(t.film());
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        t.steps();
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 294, ..view(State::Cancelled, 3) }));
        t.run(At::Word(id));
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(CHANGED)), 294));
        assert_eq!((t.count("take"), t.count("put"), t.count("start")), (1, 0, 0));
    }
}

const LOSSES: [fn(FullPath); 2] = [|film| film.remove_file().unwrap(), |film| film.write("another film").unwrap()];

#[test]
fn a_paid_dub_that_a_full_disk_forgot_is_followed_without_its_film() {
    for loses in LOSSES {
        let (mut t, id) = Stage::dubs("dub-forgotten");
        t.pack(id);
        let key = t.away(id).reference.clone();
        t.run(At::Step(id));
        t.is_disk_full = true;
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        assert_eq!((t.count("put"), t.count("start")), (3, 1));
        let t = t.crashed();
        assert_eq!(t.away(id).job, None);
        loses(t.film());
        is_followed_without_its_film(t, id, &key);
    }
}

#[test]
fn a_dub_is_not_taken_before_the_queues_file_can_tell_of_it() {
    for is_cancelled in [false, true] {
        let (mut t, id) = Stage::dubs("dub-untold");
        t.is_disk_full = true;
        t.pack(id);
        t.steps();
        assert_eq!((t.error(id), t.log()), ((Status::Running, None), vec![]));
        if is_cancelled {
            cancel(&mut t.s, id);
            t.settle();
            assert_eq!((t.error(id), t.due()), ((Status::Stopped, None), vec![]), "the server knows nothing of it");
            continue;
        }
        t.is_disk_full = false;
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.later();
        t.steps();
        assert_eq!((t.count("take"), t.count("start")), (1, 1));
    }
}

#[test]
fn a_dub_whose_start_was_not_answered_is_followed_without_its_film() {
    for loses in LOSSES {
        let (mut t, id) = Stage::dubs("dub-unanswered");
        t.pack(id);
        let key = t.away(id).reference.clone();
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        t.fake.views.borrow_mut().push_back(Err(offline()));
        t.steps();
        assert_eq!((t.count("put"), t.count("start")), (3, 1));
        let t = t.restarted();
        assert_eq!(t.away(id).job.as_deref(), Some("job-1"));
        loses(t.film());
        is_followed_without_its_film(t, id, &key);
    }
}

#[test]
fn a_source_that_the_server_refuses_is_never_taken() {
    let (mut t, id) = Stage::dubs("dub-large");
    let film = t.film();
    let recipe = away::folder(&t.s, id).unwrap().join("recipe.json");
    let recipe = pack::File { name: "recipe.json".into(), path: recipe, bytes: 1 };
    let media = pack::File { name: "media.mp4".into(), path: film.clone(), bytes: MAX_FILE + 1 };
    let draft = pack::dub(json!({}), &film, 734.0, "zonos");
    packed(&mut t.s, id, Ok(pack::Pack { draft, files: vec![recipe, media] }));
    t.settle();
    assert_eq!(
        t.error(id),
        (Status::Failed, Some("This file is too large for the cloud. Choose a smaller or shorter one."))
    );
    assert!(t.due().is_empty());
}

#[cfg(unix)]
#[test]
fn a_full_disk_holds_the_item_and_leaves_no_part_file() {
    use std::os::unix::fs::PermissionsExt;
    let (mut t, id) = Stage::sent_dub("dub-full");
    let outputs = t.folder.dir().join("outputs");
    outputs.create_dir_all().unwrap();
    let may = |mode| std::fs::set_permissions(&outputs, std::fs::Permissions::from_mode(mode)).unwrap();
    may(0o555);
    t.hears(Ok(vec![dubbed()]));
    t.steps();
    let unwritable = "The result cannot be saved. Check the free disk space.";
    assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(unwritable)));
    assert_eq!((t.outputs(), t.due(), t.count("received")), (vec![], vec![], 0));
    may(0o755);
    let fetched = t.count("get");
    t.later();
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len(), t.count("get")), (Status::Done, 3, fetched));
}

#[test]
fn a_file_that_was_cut_off_is_fetched_again_and_never_fails_a_paid_dub() {
    for name in ["out-0000.mp3", "out-0000.mp4", "out-0000.result.json", "out-0000.done.json"] {
        for damage in ["{", ""] {
            let (mut t, id) = Stage::sent_dub("dub-cut");
            t.hears(Ok(vec![dubbed()]));
            for _ in 0..4 {
                t.run(At::Step(id));
            }
            t.away_folder(id).child(name).unwrap().write(damage).unwrap();
            t.run(At::Step(id));
            assert_eq!((t.item(id).status, t.outputs()), (Status::Running, vec![]), "{name}");
            t.hears(Ok(vec![dubbed()]));
            t.steps();
            assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 3), "{name}");
        }
    }
}

#[test]
fn a_dub_that_failed_says_what_the_worker_could_not_do() {
    for (code, word, said) in [
        ("internal", "music_removal_failed", "The cloud could not keep the music of the file."),
        ("not_ready", "music_removal_missing", "The cloud could not keep the music of the file."),
        ("internal", "subtitles_not_burned", "The cloud could not draw the subtitles into the video."),
        ("not_ready", "fonts_missing", "The cloud could not draw the subtitles into the video."),
        ("internal", "native_accent_lost", "The cloud could not give the voice a native accent."),
        ("not_ready", "native_accent_missing", "The cloud could not give the voice a native accent."),
        ("not_ready", "translation_missing", "The cloud could not translate the speech."),
        (
            "not_ready",
            "normox_missing",
            "The cloud could not read the text with Normox. Turn Normox off and try again.",
        ),
        ("bad_request", "personal_file", "This file was made in Personal mode, so the licence does not cover it."),
        ("internal", "a_new_word", "Something went wrong with the cloud job."),
        ("mismatch", "", "The files in the cloud did not match the request."),
    ] {
        let (mut t, id) = Stage::sent_dub("dub-failed");
        let message = if word.is_empty() { "A sentence.".into() } else { format!("A sentence. ({word})") };
        let error = Some(Fault { code: code.into(), message });
        t.hears(Ok(vec![View { error, returned: 294, ..view(State::Failed, 2) }]));
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(said)), 294), "{word}");
    }
}

#[test]
fn a_dub_is_never_made_here_as_a_speak_text() {
    let (mut t, id) = Stage::sent_dub("dub-here");
    t.s.queue.failed(id, "no".into());
    t.s.queue.make_here(id);
    t.s.queue.retry(id);
    assert_eq!(t.item(id).status, Status::Failed);
    let made = Landed {
        path: "/a.mp4".into(),
        play: "/a.mp3".into(),
        duration_s: 1.0,
        elapsed_s: None,
        personal: false,
        made_by: None,
    };
    t.s.queue.done(id, made);
    let (keys, _) = row_of(&mut t, id);
    for key in ["queue-speak-", "queue-again-", "queue-cloud-here-"] {
        assert!(!keys.iter().any(|shown| shown.starts_with(key)), "{key} {keys:?}");
    }
    assert!(keys.iter().any(|shown| shown.starts_with("queue-reveal-")), "{keys:?}");
}

#[cfg(unix)]
#[test]
fn a_whole_dub_outlives_the_servers_copy() {
    for answer in deleted() {
        let (t, id) = Stage::sent_dub("dub-outlives");
        let t = t.outlives_the_server(id, dubbed(), answer);
        assert_eq!((t.outputs().len(), t.item(id).duration_s, t.away_folder(id).exists()), (3, 734.5, false));
        assert_eq!(t.item(id).error, None);
    }
}

#[test]
fn a_part_of_a_dub_that_came_before_the_server_deleted_it_is_kept() {
    for (missing, files, said) in [
        ("out-0000.mp4", 2, Some("The video did not arrive in time. This is its sound.")),
        ("out-0000.mp3", 2, None),
        ("out-0000.done.json", 3, None),
        ("out-0000.result.json", 3, None),
    ] {
        let (mut t, id) = Stage::sent_dub("dub-part");
        t.hears(Ok(vec![View { state: State::Making, ..without(missing) }]));
        t.steps();
        let mut t = t.restarted();
        t.hears(Ok(vec![]));
        t.steps();
        assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, files), "{missing}");
        assert_eq!(t.item(id).error.as_deref(), said, "{missing}");
        assert!(t.item(id).path.as_ref().unwrap().is_file() && t.item(id).play.as_ref().unwrap().is_file());
    }
}

#[test]
fn details_that_cannot_be_read_twice_are_left_out() {
    for name in ["out-0000.result.json", "out-0000.done.json"] {
        let (mut t, id) = Stage::sent_dub("dub-unread");
        let mut view = dubbed();
        *view.results.iter_mut().find(|made| made.name == name).unwrap() = file(name, "[1, 2");
        t.hears(Ok(vec![view.clone()]));
        t.steps();
        assert_eq!((t.item(id).status, t.outputs()), (Status::Running, vec![]), "{name}: asked for once more");
        t.hears(Ok(vec![view]));
        t.steps();
        assert_eq!((t.item(id).status, t.outputs().len(), t.item(id).duration_s), (Status::Done, 3, 734.5), "{name}");
        assert_eq!(t.sidecar()["voice_name"], "Anna");
    }
}

#[test]
fn a_file_saved_again_at_the_same_size_is_another_file() {
    for when in 0..3 {
        let (mut t, id) = Stage::dubs("dub-same-size");
        if when == 1 {
            t.pack(id);
        }
        let film = std::fs::File::options().write(true).open(t.film()).unwrap();
        film.set_modified(std::time::SystemTime::now() + std::time::Duration::from_secs(60)).unwrap();
        if when == 2 {
            t = t.restarted();
        }
        if when == 0 {
            t.pack(id);
        }
        t.steps();
        assert_eq!((t.error(id), t.log()), ((Status::Failed, Some(CHANGED)), vec![]), "{when}");
    }
}

#[test]
fn a_film_that_changed_while_it_was_sent_is_not_started() {
    for name in ["media.mp4", "voice-0.mimvoice"] {
        let (mut t, id) = Stage::dubs("dub-rewritten");
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Ok(dub_created()));
        let film = t.film();
        t.fake.meanwhile = RefCell::new(Some((name, Box::new(move || film.write("another film").unwrap()))));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 294, ..view(State::Cancelled, 3) }));
        t.steps();
        t.run(At::Word(id));
        assert_eq!((t.count("put"), t.count("start"), t.count("cancel")), (3, 0, 1), "{name}");
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(CHANGED)), 294));
    }
}

#[test]
fn the_row_of_a_dub_names_its_language() {
    let (mut t, id) = Stage::sent_dub("dub-row");
    for status in [Status::Waiting, Status::Running, Status::Done, Status::Failed, Status::Stopped] {
        let item = &mut t.s.queue.items[0];
        (item.status, item.error) = (status, Some("why".into()));
        assert_eq!(queue::view::meta(&t.s, t.item(id)).matches("Czech").count(), 1, "{status:?}");
    }
}

#[cfg(unix)]
#[test]
fn the_last_copy_of_a_dub_is_never_cancelled_away() {
    for answer in deleted() {
        let (t, id) = Stage::sent_dub("dub-last-copy");
        is_removed_only_after_a_yes(t.held_and_gone(dubbed(), answer), id);
    }
}

#[test]
fn a_cut_off_video_is_fetched_again_while_the_server_lists_it() {
    let (mut t, id) = Stage::sent_dub("dub-cut-bare");
    let bare = without("out-0000.mp3");
    t.hears(Ok(vec![bare.clone()]));
    for _ in 0..bare.results.len() {
        t.run(At::Step(id));
    }
    let video = t.away_folder(id).join("out-0000.mp4");
    let whole = video.read_to_string().unwrap();
    video.write("short").unwrap();
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len(), t.away(id).unreported), (Status::Running, 0, false));
    t.hears(Ok(vec![bare]));
    t.steps();
    assert_eq!((t.item(id).status, t.away(id).unreported), (Status::Done, true));
    assert_eq!(std::fs::read_to_string(t.item(id).path.as_ref().unwrap()).unwrap(), whole);
}
