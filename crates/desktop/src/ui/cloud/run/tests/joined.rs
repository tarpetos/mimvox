use super::*;
use crate::engine::protocol::EngineError;
use crate::ui::away::fetch::test_wav;

const TAG: &str = "AI-generated with Mimvox, licence MVX-0427193";
const FAILED: &str = "The parts could not be put together. They are kept in the app's data folder.";
/// 480 ms at 100 Hz.
const PAUSE: usize = 48;

fn text() -> String {
    format!("{}\n", "a".repeat(99)).repeat(60)
}

fn samples(at: usize) -> Vec<i16> {
    vec![at as i16 + 1; 100 * (at + 1)]
}

fn result(t: &Stage, name: String, content: Vec<u8>) -> Made {
    let sha256 = format!("sha256 of {name}");
    let made = Made { bytes: content.len() as u64, ..file(&name, &sha256) };
    t.fake.contents.borrow_mut().insert(sha256, content);
    made
}

/// The finished job with a sound and a sidecar for each of three parts.
fn all_made(t: &Stage, seq: u64) -> View {
    let results = (0..3).flat_map(|at| {
        let about = json!({
            "kind": "speak", "voice_id": "imported", "text": format!("Part {at}."), "format": "wav",
            "created": 500 + at,
            "licence": "MVX-0427193", "duration_s": at + 1, "elapsed_s": 2.0, "ai_generated": true,
            "segments": [{ "start": 0.0, "end": at + 1, "text": format!("Part {at}.") }],
        });
        [
            result(t, format!("out-{at:04}.wav"), test_wav(100, 1, Some(TAG), &samples(at))),
            result(t, format!("out-{at:04}.result.json"), about.to_string().into()),
        ]
    });
    View { results: results.collect(), next: 6, pct: 1.0, ..view(State::Done, seq) }
}

pub(super) fn whole() -> Vec<u8> {
    let pause = vec![0; PAUSE];
    test_wav(100, 1, Some(TAG), &[samples(0), pause.clone(), samples(1), pause, samples(2)].concat())
}

/// A text of three parts whose job is started.
fn split(name: &str, format: &str) -> (Stage, u64) {
    let mut t = Stage::new(name);
    let offer = Offer { tier: 1, workers: 2, cards: 1, credits: 90, about_s: 1.0 };
    let params = json!({ "voice_id": "anna", "text": text(), "model": "auto", "output_format": format });
    let new = queue::New { params: params.clone(), ..new(&text()) };
    let id = add(&mut t.s, new, pack::speak(params, "zonos"), &offer).expect("a text of several parts is taken");
    t.settle();
    t.pack(id);
    assert_eq!(t.away(id).parts, 3);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.steps();
    t.s.shell.toasts.clear();
    (t, id)
}

/// The same with all parts here, and the join due.
fn joining(name: &str, format: &str) -> (Stage, u64) {
    let (mut t, id) = split(name, format);
    let made = all_made(&t, 2);
    t.hears(Ok(vec![made]));
    for _ in 0..6 {
        t.run(At::Step(id));
    }
    assert_eq!((t.away(id).phase, t.due()), (Phase::Joining, vec![At::Step(id)]));
    (t, id)
}

fn exports(t: &Stage) -> Vec<(u64, serde_json::Value)> {
    let asked = t.s.shell.asked.as_ref().unwrap().iter().zip(1..);
    asked.filter(|((method, _), _)| method == "audio.export").map(|((_, params), id)| (id, params.clone())).collect()
}

fn answers(t: &mut Stage, request: u64, result: Result<serde_json::Value, EngineError>) {
    on_engine(&mut t.s, &EngineMsg::Response { id: request, result });
    t.settle();
}

fn ready() -> EngineStatus {
    EngineStatus::Ready { device: None, tts: None, rvc: None }
}

fn about(t: &Stage, id: u64) -> serde_json::Value {
    let path = t.item(id).path.clone().unwrap();
    serde_json::from_slice(&std::fs::read(path.with_extension("result.json")).unwrap()).unwrap()
}

fn sound(t: &Stage, id: u64) -> Vec<u8> {
    std::fs::read(t.item(id).path.as_ref().unwrap()).unwrap()
}

fn has_parts(t: &Stage, id: u64) -> bool {
    (0..3).all(|at| t.away_folder(id).child(format!("out-{at:04}.wav")).unwrap().is_file())
}

#[test]
fn a_wav_item_needs_no_engine() {
    let (mut t, id) = joining("join-wav", "wav");
    t.s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Default::default() });
    t.steps();
    assert_eq!((t.error(id), t.outputs().len(), exports(&t).len()), ((Status::Done, None), 2, 0));
    assert!(sound(&t, id) == whole());
    let item = t.item(id);
    assert_eq!((item.duration_s, item.elapsed_s, item.personal), (6.96, Some(6.0), false));
    let about = about(&t, id);
    assert_eq!((&about["text"], &about["duration_s"], &about["format"]), (&json!(text()), &json!(6.96), &json!("wav")));
    assert_eq!((&about["voice_id"], &about["licence"]), (&json!("anna"), &json!("MVX-0427193")));
    assert_eq!(about["segments"][2], json!({ "start": 3.96, "end": 6.96, "text": "Part 2." }));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    assert_eq!((t.count("received job-1"), t.away(id).unreported, t.due()), (1, false, vec![]));
    assert!(!t.away_folder(id).exists());
}

#[test]
fn the_places_of_all_parts_where_words_may_be_missing_are_told() {
    let (mut t, id) = split("join-unsaid", "wav");
    let mut view = all_made(&t, 2);
    for (at, unsaid) in [(0, json!(["One."])), (2, json!(["Two.", "Three."]))] {
        let name = format!("out-{at:04}.result.json");
        let mut about: serde_json::Value =
            serde_json::from_slice(&t.fake.contents.borrow()[&format!("sha256 of {name}")]).unwrap();
        about["unsaid"] = unsaid;
        let made = result(&t, name, about.to_string().into());
        view.results[at * 2 + 1] = made;
    }
    t.hears(Ok(vec![view]));
    t.steps();
    let says = tf("queue.unsaid", &[("places", &"One. / Two. / Three.")]);
    assert_eq!(t.error(id), (Status::Done, Some(says.as_str())));
    assert_eq!(about(&t, id)["unsaid"], json!(["One.", "Two.", "Three."]));
    assert!(t.s.shell.toasts.iter().any(|toast| toast.text == says));
}

#[test]
fn another_format_is_converted_by_the_engine_and_waits_for_it() {
    let (mut t, id) = joining("join-mp3", "mp3");
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
    t.steps();
    assert_eq!((t.away(id).phase, t.item(id).status), (Phase::Joining, Status::Running));
    assert_eq!(t.away(id).held.as_deref(), Some("Waiting for the engine to start…"));
    assert!(exports(&t).is_empty() && t.outputs().is_empty() && t.due().is_empty());

    t.s.shell.set_engine(ready());
    t.settle();
    t.settle();
    let wav = t.away_folder(id).join("joined.wav");
    let asked = exports(&t);
    assert_eq!((asked.len(), &t.away(id).held), (1, &None));
    assert_eq!(asked[0].1, json!({ "path": wav, "format": "mp3", "quality": "high" }));
    assert!(wav.read().unwrap() == whole());
    answers(&mut t, asked[0].0 + 40, Ok(json!({})));
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]), "the answer to another request");

    let mp3 = t.away_folder(id).join("joined.mp3");
    mp3.write("the engine's mp3").unwrap();
    answers(&mut t, asked[0].0, Ok(json!({ "path": mp3, "size_bytes": 16 })));
    t.steps();
    let path = t.item(id).path.clone().unwrap();
    assert_eq!((t.error(id), t.outputs().len()), ((Status::Done, None), 2));
    assert_eq!((path.extension().unwrap(), sound(&t, id)), ("mp3".as_ref(), b"the engine's mp3".to_vec()));
    let about = about(&t, id);
    assert_eq!((&about["format"], &about["path"]), (&json!("mp3"), &json!(path)));
    assert_eq!((t.item(id).duration_s, t.count("received"), t.due()), (6.96, 0, vec![At::Word(id)]));
    assert!(t.s.shell.toasts.is_empty());
}

#[test]
fn a_failed_conversion_keeps_the_wav_and_says_so() {
    let refused = Err(EngineError::new("bad_request", "The sound could not be saved as MP3."));
    for (answer, said) in
        [(refused, "The sound could not be saved as MP3."), (Ok(json!({})), "Something went wrong. Try again.")]
    {
        let (mut t, id) = joining("join-refused", "mp3");
        t.steps();
        let request = exports(&t)[0].0;
        answers(&mut t, request, answer);
        t.steps();
        assert_eq!((t.error(id), t.outputs().len(), exports(&t).len()), ((Status::Done, None), 2, 1));
        assert!(sound(&t, id) == whole());
        assert_eq!(about(&t, id)["format"], "wav");
        let toasts: Vec<_> = t.s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
        assert_eq!((toasts, t.due()), (vec![said], vec![At::Word(id)]));
    }
}

#[test]
fn a_conversion_that_the_engine_left_begins_again_with_the_next_one() {
    let (mut t, id) = joining("join-exit", "mp3");
    t.steps();
    let first = exports(&t)[0].0;
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    t.s.shell.set_engine(EngineStatus::Stopped { code: None, detail: Default::default() });
    t.settle();
    assert_eq!((exports(&t).len(), t.away(id).held.is_some()), (1, true));
    t.s.shell.set_engine(ready());
    t.settle();
    assert_eq!((exports(&t).len(), t.due()), (2, vec![]), "the joined sound is still there");
    let mp3 = t.away_folder(id).join("joined.mp3");
    mp3.write("mp3").unwrap();
    answers(&mut t, first, Ok(json!({ "path": mp3 })));
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]), "the old engine's");
    let second = exports(&t)[1].0;
    answers(&mut t, second, Ok(json!({ "path": mp3 })));
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn a_position_that_is_missing_is_asked_for_again_and_never_joined() {
    for missing in ["out-0001.wav", "out-0002.result.json"] {
        let (mut t, id) = split("join-missing", "wav");
        let mut short = all_made(&t, 2);
        short.results.retain(|made| made.name != missing);
        t.hears(Ok(vec![short.clone()]));
        t.steps();
        assert_eq!((t.error(id), t.away(id).phase), ((Status::Running, None), Phase::Fetching));
        assert_eq!((t.outputs().len(), t.due()), (0, vec![At::Wait]));
        let made = all_made(&t, 2);
        t.hears(Ok(vec![made]));
        assert_eq!(t.fake.seen.borrow().last().unwrap()[0], Seen { job: "job-1".into(), seq: 0, after: 0 });
        t.steps();
        assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 6), "each is fetched once");
        assert!(sound(&t, id) == whole());

        let (mut t, id) = split("join-gone", "wav");
        for _ in 0..2 {
            t.hears(Ok(vec![short.clone()]));
            t.fake.contents.borrow_mut().extend(all_contents());
            t.steps();
        }
        assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")), "{missing}");
        assert_eq!((t.outputs().len(), t.away(id).unreported, t.due()), (0, false, vec![]));
        assert!(t.away_folder(id).join("out-0000.wav").is_file(), "what was paid for is kept");
    }
}

fn all_contents() -> HashMap<String, Vec<u8>> {
    let t = Stage::new("join-contents");
    all_made(&t, 1);
    t.fake.contents.into_inner()
}

#[test]
fn received_follows_only_the_save_of_the_joined_result() {
    let (mut t, id) = joining("join-unsaved", "wav");
    t.is_disk_full = true;
    t.steps();
    t.later();
    assert_eq!((t.item(id).status, t.outputs().len(), t.due()), (Status::Done, 2, vec![]));
    assert!(has_parts(&t, id), "the queue's file does not have the result yet");
    t.is_disk_full = false;
    t.settle();
    assert_eq!((t.due(), t.away_folder(id).exists()), (vec![At::Word(id)], false));
}

#[test]
fn a_crash_while_joining_joins_again_from_the_parts() {
    let (mut t, id) = joining("join-crash", "wav");
    t.settle();
    let mut t = t.crashed();
    assert_eq!((t.away(id).phase, t.due()), (Phase::Joining, vec![At::Step(id)]));
    t.is_disk_full = true;
    t.steps();
    assert_eq!((t.item(id).status, t.due()), (Status::Done, vec![]));
    let mut t = t.crashed();
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Step(id)]), "placed, and not saved");
    t.steps();
    assert_eq!((t.item(id).status, t.log()), (Status::Done, vec![]), "no server was asked");
    assert!(sound(&t, id) == whole());

    let (mut t, id) = joining("join-crash-mp3", "mp3");
    t.steps();
    assert_eq!(exports(&t).len(), 1);
    let mut t = t.crashed();
    t.steps();
    assert_eq!((t.away(id).phase, exports(&t).len()), (Phase::Joining, 1));
}

#[test]
fn a_part_that_a_restart_finds_missing_or_damaged_is_fetched_again() {
    let [wav, about] = ["out-0001.wav", "out-0001.result.json"];
    for (name, damage) in [
        (wav, None),
        (wav, Some("RIFF and half of a sound")),
        (wav, Some("")),
        (about, None),
        (about, Some("")),
        (about, Some(r#"{"kind": "speak", "te"#)),
        (about, Some("no sidecar")),
    ] {
        let (t, id) = joining("join-lost-part", "wav");
        let part = t.away_folder(id).join(name);
        let mut t = t.crashed();
        match damage {
            None => part.remove_file().unwrap(),
            Some(text) => part.write(text).unwrap(),
        }
        t.run(At::Step(id));
        let case = format!("{name} {damage:?}");
        assert_eq!((t.error(id), t.away(id).phase), ((Status::Running, None), Phase::Fetching), "{case}");
        let made = all_made(&t, 2);
        t.hears(Ok(vec![made]));
        t.steps();
        let log = vec!["wait".to_owned(), format!("get https://store/{name}")];
        assert_eq!((t.item(id).status, t.log()), (Status::Done, log), "{case}");
        assert!(sound(&t, id) == whole());
    }
}

#[test]
fn a_joined_sidecar_that_was_cut_off_is_made_again() {
    let (mut t, id) = joining("join-cut-sidecar", "mp3");
    t.steps();
    t.away_folder(id).join("joined.result.json").write(r#"{"kind""#).unwrap();
    let request = exports(&t)[0].0;
    answers(&mut t, request, Err(EngineError::new("internal", "No.")));
    t.steps();
    assert_eq!((t.item(id).status, t.away(id).held.as_deref()), (Status::Running, Some(UNWRITABLE)));
    t.later();
    t.run(At::Step(id));
    assert!(t.away_folder(id).join("joined.result.json").read_to_string().unwrap().ends_with('}'));
}

const UNWRITABLE: &str = "The result cannot be saved. Check the free disk space.";

#[cfg(unix)]
#[test]
fn a_folder_that_cannot_be_written_to_holds_the_join() {
    use std::os::unix::fs::PermissionsExt;
    let (mut t, id) = joining("join-read-only", "wav");
    let folder = t.away_folder(id);
    let may = |mode| std::fs::set_permissions(&folder, std::fs::Permissions::from_mode(mode)).unwrap();
    may(0o555);
    t.run(At::Step(id));
    may(0o755);
    assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(UNWRITABLE)));
    assert_eq!((t.away(id).phase, t.due(), has_parts(&t, id)), (Phase::Joining, vec![], true));
    t.later();
    t.steps();
    assert_eq!((t.item(id).status, &t.away(id).held), (Status::Done, &None));
    assert!(sound(&t, id) == whole());
}

/// A join that a full disk holds.
fn held(name: &str) -> (Stage, u64) {
    let (mut t, id) = joining(name, "wav");
    forget_step(&mut t, id);
    crate::ui::cloud::join::not_joined(&mut t.s, id, &std::io::ErrorKind::StorageFull.into());
    assert!(t.away(id).held.is_some() && t.due().is_empty());
    (t, id)
}

#[test]
fn a_held_join_that_is_removed_takes_its_parts_along_and_tells_the_server_nothing() {
    let (mut t, id) = held("join-removed");
    let folder = t.away_folder(id);
    queue::remove(&mut t.s, id);
    t.later();
    assert!(t.s.queue.get(id).is_none() && !folder.exists());
    assert_eq!((t.due(), t.count("received"), t.count("cancel"), t.outputs().len()), (vec![], 0, 0, 0));
}

#[test]
fn a_held_join_is_removed_once_its_thread_has_let_go_of_the_files() {
    let (mut t, id) = held("join-removed-busy");
    let folder = t.away_folder(id);
    t.later();
    let ends = t.work(At::Step(id));
    queue::remove(&mut t.s, id);
    t.settle();
    assert!(t.s.queue.get(id).is_some() && has_parts(&t, id));
    ends(&mut t.s);
    t.settle();
    assert!(t.s.queue.get(id).is_none() && !folder.exists());
    assert_eq!((t.due(), t.outputs().len()), (vec![], 0));
}

#[test]
fn a_result_that_was_put_in_place_during_the_removal_stays_as_a_finished_row() {
    let (mut t, id) = joining("join-removed-late", "wav");
    t.run(At::Step(id));
    let outputs = t.folder.dir().join("outputs");
    let _ = outputs.remove_dir_all();
    outputs.write("a file in its place").unwrap();
    t.run(At::Step(id));
    assert_eq!(t.away(id).held.as_deref(), Some(UNWRITABLE));
    outputs.remove_file().unwrap();
    t.later();
    let ends = t.work(At::Step(id));
    queue::remove(&mut t.s, id);
    ends(&mut t.s);
    t.settle();
    assert_eq!((t.error(id), t.outputs().len(), t.due()), ((Status::Done, None), 2, vec![At::Word(id)]));
}

#[test]
fn a_join_that_goes_on_is_not_removed() {
    let (mut t, id) = joining("join-stays", "mp3");
    for _ in 0..2 {
        queue::remove(&mut t.s, id);
        t.steps();
        assert!(t.item(id).status == Status::Running && has_parts(&t, id));
    }
    assert_eq!(exports(&t).len(), 1);
}

#[test]
fn the_parts_of_a_job_that_failed_stay_until_the_row_goes() {
    let (mut t, id) = split("join-job-failed", "wav");
    let mut some = View { state: State::Making, ..all_made(&t, 2) };
    some.results.truncate(2);
    t.hears(Ok(vec![some.clone()]));
    t.steps();
    assert_eq!(t.away(id).have.len(), 2);
    t.hears(Ok(vec![View { state: State::Failed, seq: 3, ..some }]));
    t.steps();
    assert_eq!((t.item(id).status, t.files(id), t.away(id).have.len()), (Status::Failed, 2, 1));
    t.fake.received.borrow_mut().push_back(Ok(()));
    queue::save(&mut t.s);
    t.settle();
    if t.due().contains(&At::Word(id)) {
        t.run(At::Word(id));
    }
    assert_eq!(t.files(id), 2, "also once the server knows");
    row_after(&mut t, id, &[&format!("queue-remove-{id}")]);
    assert!(t.s.queue.get(id).is_some(), "it asks");
    row_after(&mut t, id, &[&format!("queue-remove-{id}"), "queue-clear-yes"]);
    assert!(t.s.queue.get(id).is_none());
}

/// The step that is due was never begun.
fn forget_step(t: &mut Stage, id: u64) {
    t.s.cloud.desk.due = Some(Vec::new());
    known(&mut t.s, id).unwrap().step = Default::default();
}

#[test]
fn only_parts_that_can_never_be_joined_fail_the_item() {
    use std::io::ErrorKind::*;
    for kind in [StorageFull, PermissionDenied, ReadOnlyFilesystem, QuotaExceeded, TimedOut, Other] {
        let (mut t, id) = joining("join-later", "wav");
        forget_step(&mut t, id);
        crate::ui::cloud::join::not_joined(&mut t.s, id, &kind.into());
        assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(UNWRITABLE)), "{kind:?}");
    }
    for kind in [InvalidData, UnexpectedEof, FileTooLarge] {
        let (mut t, id) = joining("join-never", "wav");
        forget_step(&mut t, id);
        crate::ui::cloud::join::not_joined(&mut t.s, id, &kind.into());
        t.steps();
        assert_eq!((t.error(id), has_parts(&t, id)), ((Status::Failed, Some(FAILED)), true), "{kind:?}");
    }
}

#[test]
fn an_item_whose_folder_cannot_be_made_says_so() {
    for format in ["wav", "mp3"] {
        let (mut t, id) = joining("join-no-folder", format);
        if format == "mp3" {
            // The join is made, its conversion waits for the engine.
            t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
            t.run(At::Step(id));
            t.s.shell.set_engine(ready());
        } else {
            forget_step(&mut t, id);
        }
        let folder = t.away_folder(id);
        let kept = folder.with_file_name("kept").unwrap();
        folder.rename(&kept).unwrap();
        folder.write("a file in its place").unwrap();
        t.settle();
        assert_eq!((t.error(id), t.away(id).held.as_deref()), ((Status::Running, None), Some(UNWRITABLE)), "{format}");
        assert_eq!((t.away(id).phase, t.due()), (Phase::Joining, vec![]));
        folder.remove_file().unwrap();
        kept.rename(&folder).unwrap();
        t.later();
        t.steps();
        assert_eq!(
            (exports(&t).len(), t.item(id).status == Status::Done),
            if format == "mp3" { (1, false) } else { (0, true) }
        );
    }
}

#[test]
fn a_failed_join_keeps_the_parts_and_is_not_reported() {
    let bad = [
        ("rate", test_wav(200, 1, Some(TAG), &[1])),
        ("no PCM", b"no sound at all".to_vec()),
        ("no mark", test_wav(100, 1, None, &[1])),
    ];
    for (name, wav) in bad {
        let (mut t, id) = split("join-fails", "wav");
        let mut made = all_made(&t, 2);
        made.results[2] = result(&t, "out-0001.wav".into(), wav);
        t.hears(Ok(vec![made]));
        t.steps();
        assert_eq!(t.error(id), (Status::Failed, Some(FAILED)), "{name}");
        assert_eq!((has_parts(&t, id), t.outputs().len(), t.away(id).unreported), (true, 0, false), "{name}");
        assert!(!t.away_folder(id).join("joined.wav").exists());
        t.later();
        assert_eq!((t.count("received"), t.due()), (0, vec![]), "{name}");
        queue::save(&mut t.s);
        let t = t.restarted();
        assert_eq!((t.error(id), has_parts(&t, id), t.due()), ((Status::Failed, Some(FAILED)), true, vec![]));
    }
}

#[test]
fn a_sound_without_a_licence_is_never_joined() {
    for tag in [None, Some("AI-generated with Mimvox"), Some("A comment")] {
        let (mut t, id) = split("join-unmarked", "wav");
        let mut made = all_made(&t, 2);
        for at in 0..3 {
            made.results[at * 2] = result(&t, format!("out-{at:04}.wav"), test_wav(100, 1, tag, &samples(at)));
        }
        t.hears(Ok(vec![made]));
        t.steps();
        assert_eq!((t.error(id), t.outputs().len()), ((Status::Failed, Some(FAILED)), 0), "{tag:?}");
    }
}

#[test]
fn cancel_does_nothing_while_the_parts_are_joined() {
    let (mut t, id) = joining("join-cancel", "mp3");
    t.settle();
    let mut t = t.crashed();
    for _ in 0..2 {
        assert!(!cancellable(&t.s, id));
        cancel(&mut t.s, id);
        assert!(!t.away(id).cancelling);
        t.steps();
    }
    let request = exports(&t)[0].0;
    answers(&mut t, request, Err(EngineError::new("internal", "No.")));
    t.steps();
    assert_eq!((t.item(id).status, t.count("cancel")), (Status::Done, 0));
}

#[test]
fn a_late_answer_to_a_cancel_does_not_take_the_item_out_of_the_join() {
    let (mut t, id) = split("join-late-cancel", "wav");
    cancel(&mut t.s, id);
    let made = all_made(&t, 2);
    t.fake.views.borrow_mut().push_back(Ok(made.clone()));
    let late = t.work(At::Word(id));
    t.hears(Ok(vec![made]));
    while t.away(id).phase != Phase::Joining {
        t.run(At::Step(id));
    }
    late(&mut t.s);
    t.settle();
    assert_eq!((t.away(id).phase, t.due()), (Phase::Joining, vec![At::Step(id)]));
    t.steps();
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, 2));
}

#[test]
fn the_join_and_the_move_of_the_data_folder_exclude_each_other() {
    let target = Folder::new("join-move-target");
    let blocked = |t: &Stage| crate::ui::relocate::blocked(&t.s, &target.dir()).is_some();
    let (mut t, id) = joining("join-move", "mp3");
    assert!(blocked(&t));
    t.settle();
    assert_eq!(t.due(), [At::Step(id)], "it runs once");
    t.steps();
    assert!(exports(&t).len() == 1 && blocked(&t), "the engine writes into the data folder");
    let mut t = t.crashed();
    t.s.cloud.desk.due = Some(Vec::new());
    t.s.cloud.desk.forget(id);
    crate::ui::relocate::scene_confirm(&mut t.s);
    t.s.shell.data_dir = t.folder.dir();
    t.later();
    assert_eq!((t.away(id).phase, t.due()), (Phase::Joining, vec![]));
    t.s.relocate = Default::default();
    t.settle();
    assert_eq!(t.due(), [At::Step(id)]);
}

#[test]
fn a_disk_that_went_away_during_the_join_does_not_fail_the_item() {
    let (mut t, id) = joining("join-unplugged", "wav");
    let data = t.s.away.root.take();
    let gone = t.away_folder(id).with_file_name("elsewhere").unwrap();
    t.away_folder(id).rename(&gone).unwrap();
    t.run(At::Step(id));
    assert_eq!((t.error(id), t.away(id).phase), ((Status::Running, None), Phase::Joining));
    gone.rename(&t.away_folder(id)).unwrap();
    t.s.away.root = data;
    t.later();
    t.steps();
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn joining_keeps_the_computer_awake() {
    let (mut t, id) = joining("join-awake", "mp3");
    assert!(t.s.shell.work.is_away());
    t.steps();
    assert!(t.s.shell.work.is_away(), "the engine converts it");
    let request = exports(&t)[0].0;
    answers(&mut t, request, Err(EngineError::new("internal", "No.")));
    t.steps();
    assert_eq!((t.item(id).status, t.s.shell.work.is_away()), (Status::Done, false));
}

#[test]
fn the_join_needs_no_licence_and_received_waits_for_its_own() {
    let (t, id) = joining("join-personal", "mp3");
    let mut t = t.crashed();
    t.s.queue.away_mut(id, |away| away.licence = Some("before".into()));
    licence::demo(&mut t.s, true, false);
    t.settle();
    assert!(!cancellable(&t.s, id));
    cancel(&mut t.s, id);
    t.steps();
    let request = exports(&t)[0].0;
    answers(&mut t, request, Err(EngineError::new("internal", "No.")));
    t.steps();
    assert_eq!((t.error(id), t.outputs().len()), ((Status::Done, None), 2));
    assert_eq!((t.log(), t.due(), t.away_folder(id).exists()), (vec![], vec![], false));
    licence::demo(&mut t.s, true, true);
    t.s.queue.away_mut(id, |away| away.licence = Some("demo".into()));
    t.settle();
    assert_eq!(t.due(), [At::Word(id)]);
}

#[test]
fn a_sound_of_another_licence_than_its_sidecar_is_never_joined() {
    for licence in [json!("MVX-0000007"), json!(null), json!("MVX-0427193, MVX-0000007")] {
        let (mut t, id) = split("join-mixed", "wav");
        let mut made = all_made(&t, 2);
        let about = json!({ "kind": "speak", "licence": licence, "ai_generated": true, "duration_s": 1 });
        made.results[1] = result(&t, "out-0000.result.json".into(), about.to_string().into());
        t.hears(Ok(vec![made]));
        t.steps();
        assert_eq!((t.error(id), t.outputs().len()), ((Status::Failed, Some(FAILED)), 0), "{licence}");
        assert!(has_parts(&t, id));
    }
}

/// The bytes of samples in the parts are 200, 400 and 600, and 96 in a pause.
fn too_long_for(most: u64, name: &str, format: &str) -> (Stage, u64) {
    let (mut t, id) = joining(name, format);
    forget_step(&mut t, id);
    t.s.cloud.desk.most_bytes = Some(most);
    t.settle();
    (t, id)
}

fn piece(parts: std::ops::Range<usize>) -> Vec<u8> {
    let all: Vec<Vec<i16>> = parts.map(samples).collect();
    test_wav(100, 1, Some(TAG), &all.join(&[0; PAUSE][..]))
}

#[test]
fn parts_too_long_for_one_file_become_several() {
    for (most, pieces) in [(1392, vec![(0, 3)]), (1391, vec![(0, 2), (2, 3)]), (600, vec![(0, 1), (1, 2), (2, 3)])] {
        let pieces: Vec<_> = pieces.into_iter().map(|(from, to)| from..to).collect();
        let (mut t, id) = too_long_for(most, "join-several", "wav");
        t.steps();
        assert_eq!((t.item(id).status, t.outputs().len()), (Status::Done, pieces.len() * 2), "{most}");
        let sounds: Vec<String> = t.outputs().into_iter().filter(|name| name.ends_with(".wav")).collect();
        let n = pieces.len();
        for (at, (name, parts)) in sounds.iter().zip(&pieces).enumerate() {
            let path = t.folder.dir().join("outputs").child(name).unwrap();
            assert!(path.read().unwrap() == piece(parts.clone()), "{name}");
            assert!(n == 1 || name.ends_with(&format!("-1 {} of {n}.wav", at + 1)), "{name}");
            let about: serde_json::Value =
                serde_json::from_slice(&std::fs::read(path.with_extension("result.json")).unwrap()).unwrap();
            let spoken: String = parts.clone().map(|at| format!("Part {at}.")).collect();
            assert_eq!(about["text"], if n == 1 { json!(text()) } else { json!(spoken) });
            assert_eq!((&about["licence"], &about["voice_id"]), (&json!("MVX-0427193"), &json!("anna")));
            assert_eq!(about["segments"].as_array().unwrap().len(), parts.len());
            assert_eq!(about["created"], json!(500.0 - at as f64 / 1000.0), "the first is on top in Results");
        }
        let item = t.item(id);
        assert_eq!(item.path.as_ref().unwrap().file_name().unwrap().to_str(), Some(sounds[0].as_str()));
        let said = format!("The result is in {n} files: all of them are in Results.");
        assert_eq!((item.error.as_deref(), item.elapsed_s), ((n > 1).then_some(said.as_str()), Some(6.0)));
        t.fake.received.borrow_mut().push_back(Ok(()));
        t.run(At::Word(id));
        assert_eq!((t.count("received"), t.away_folder(id).exists(), t.due()), (1, false, vec![]));
    }
}

#[test]
fn a_part_too_long_for_any_file_fails_the_join() {
    let (mut t, id) = too_long_for(599, "join-too-long", "wav");
    t.steps();
    assert_eq!((t.error(id), t.outputs().len(), has_parts(&t, id)), ((Status::Failed, Some(FAILED)), 0, true));
}

#[test]
fn what_an_earlier_join_left_is_deleted_before_the_next_one() {
    // No part fits: the join ends before it writes a sound.
    let (mut t, id) = too_long_for(599, "join-leftovers", "wav");
    let left = ["joined.wav", "joined.result.json", "joined.mp3", "joined-2.wav", "joined-3.wav.part"];
    let folder = t.away_folder(id);
    for name in left {
        folder.child(name).unwrap().write("from the join before").unwrap();
    }
    t.run(At::Step(id));
    let stayed: Vec<_> = left.into_iter().filter(|name| folder.child(name).unwrap().exists()).collect();
    assert_eq!((stayed, has_parts(&t, id)), (vec![], true));
}

#[test]
fn each_of_several_files_is_converted_and_one_that_cannot_be_stays_a_wav() {
    let (mut t, id) = too_long_for(1391, "join-several-mp3", "mp3");
    t.steps();
    let folder = t.away_folder(id);
    let mp3 = folder.join("joined-1.mp3");
    mp3.write("the engine's mp3").unwrap();
    let first = exports(&t);
    assert_eq!((first.len(), &first[0].1["path"]), (1, &json!(folder.join("joined-1.wav"))));
    answers(&mut t, first[0].0, Ok(json!({ "path": mp3 })));
    assert_eq!((t.item(id).status, t.outputs().len()), (Status::Running, 0), "none before all are ready");
    let second = exports(&t);
    assert_eq!((second.len(), &second[1].1["path"]), (2, &json!(folder.join("joined-2.wav"))));

    // The engine ends: only the second begins again.
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    t.settle();
    let third = exports(&t);
    assert_eq!((third.len(), &third[2].1["path"]), (3, &json!(folder.join("joined-2.wav"))));
    answers(&mut t, third[2].0, Err(EngineError::new("internal", "No MP3 today.")));
    t.steps();
    let names = t.outputs();
    assert!(names[0].ends_with(" 1 of 2.mp3") && names[2].ends_with(" 2 of 2.result.json"), "{names:?}");
    assert!(names[1].ends_with(" 1 of 2.result.json") && names[3].ends_with(" 2 of 2.wav"), "{names:?}");
    assert_eq!((t.item(id).status, sound(&t, id)), (Status::Done, b"the engine's mp3".to_vec()));
    let toasts: Vec<_> = t.s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
    assert_eq!(toasts, ["No MP3 today."]);
}

#[test]
fn a_crash_between_several_files_begins_again_from_the_parts() {
    let (mut t, id) = too_long_for(1391, "join-several-crash", "mp3");
    t.steps();
    let mp3 = t.away_folder(id).join("joined-1.mp3");
    mp3.write("mp3").unwrap();
    let request = exports(&t)[0].0;
    answers(&mut t, request, Ok(json!({ "path": mp3 })));
    let mut t = t.crashed();
    forget_step(&mut t, id);
    t.s.cloud.desk.most_bytes = Some(1391);
    t.settle();
    t.steps();
    assert_eq!((t.outputs().len(), exports(&t).len(), t.away(id).phase), (0, 1, Phase::Joining));
    assert_eq!(exports(&t)[0].1["path"], json!(t.away_folder(id).join("joined-1.wav")));
}

#[test]
fn the_parts_that_came_before_the_server_deleted_them_are_joined() {
    for answer in deleted() {
        for missing in [None, Some("out-0001.wav")] {
            let (mut t, id) = split("join-outlives", "wav");
            let mut made = all_made(&t, 2);
            made.results.retain(|made| Some(made.name.as_str()) != missing);
            t.hears(Ok(vec![View { state: State::Making, ..made }]));
            t.steps();
            let mut t = t.restarted();
            t.hears(Ok(answer.clone()));
            t.steps();
            // A list that is short is asked for once more.
            if t.item(id).status == Status::Running {
                t.hears(Ok(answer.clone()));
                t.steps();
            }
            if missing.is_none() {
                assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 0));
                assert!(sound(&t, id) == whole());
            } else {
                assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")));
                assert!(["out-0000.wav", "out-0002.wav"].iter().all(|name| t.away_folder(id).join(name).is_file()));
            }
        }
    }
}

#[test]
fn a_damaged_part_that_the_server_no_longer_has_ends_the_join_and_keeps_the_parts() {
    let (t, id) = joining("join-damaged-gone", "wav");
    t.away_folder(id).join("out-0001.wav").write("no sound").unwrap();
    let mut t = t.restarted();
    t.steps();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!((t.error(id), has_parts(&t, id), t.due()), ((Status::Failed, Some(FAILED)), true, vec![]));
}

#[test]
fn a_part_that_was_cut_off_is_fetched_again() {
    let (mut t, id) = split("join-cut", "wav");
    let all = all_made(&t, 2);
    t.hears(Ok(vec![all.clone()]));
    while t.away(id).phase != Phase::Joining {
        t.run(At::Step(id));
    }
    t.away_folder(id).join("out-0001.wav").write("short").unwrap();
    t.run(At::Step(id));
    assert_eq!((t.error(id), t.away(id).cut.len()), ((Status::Running, None), 1));
    t.hears(Ok(vec![all]));
    t.steps();
    assert_eq!((t.error(id), t.count("get"), t.away(id).cut.len()), ((Status::Done, None), 7, 0));
}

#[test]
fn a_joined_file_stays_when_a_part_has_vanished() {
    let (mut t, id) = joining("join-vanished", "wav");
    known(&mut t.s, id).unwrap().gone = Some("gone".into());
    let folder = t.away_folder(id);
    folder.join("joined.wav").write("all of it").unwrap();
    folder.join("out-0001.wav").remove_file().unwrap();
    forget_step(&mut t, id);
    t.settle();
    t.run(At::Step(id));
    assert_eq!(folder.join("joined.wav").read_to_string().unwrap(), "all of it");
}

#[test]
fn a_joined_result_with_a_damaged_part_says_so_and_the_server_keeps_its_copy() {
    let (mut t, id) = joining("join-cut-placed", "wav");
    t.s.queue.away_mut(id, |away| away.cut.push("out-0001.wav".into()));
    t.steps();
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Done, Some(CUT_OFF)), false));
}

#[cfg(unix)]
pub(super) fn three_parts(name: &str) -> ((Stage, u64), View) {
    let (t, id) = split(name, "wav");
    let all = all_made(&t, 2);
    ((t, id), all)
}
