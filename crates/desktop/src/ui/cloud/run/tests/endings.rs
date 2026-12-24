//! Whatever ends an item, a result that is here is never lost.

use super::*;

const UNWRITABLE: &str = "The result cannot be saved. Check the free disk space.";
const KINDS: [&str; 5] = ["text", "split", "dub", "book", "training"];

type End = fn(&mut Stage, u64, &View);

fn is_cancelled_with(t: &mut Stage, id: u64, answer: Result<View, Refused>) {
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(answer);
    t.run(At::Word(id));
}

/// Every way an item ends without having put its result in place. The view lists all that was made.
const ENDS: [(&str, End); 13] = [
    ("cancelled", |t, id, _| is_cancelled_with(t, id, Ok(View { returned: 10, ..view(State::Cancelled, 9) }))),
    ("cancelled after all", |t, id, all| {
        is_cancelled_with(t, id, Ok(View { state: State::Cancelled, seq: 9, ..all.clone() }));
    }),
    ("not found", |t, id, _| is_cancelled_with(t, id, Err(Refused::NotFound))),
    ("revoked", |t, id, _| is_cancelled_with(t, id, Err(Refused::Revoked))),
    ("another licence", |t, id, _| {
        another_licence(t);
        cancel(&mut t.s, id);
    }),
    ("unknown", |t, _, _| t.hears(Ok(vec![]))),
    ("nothing listed", |t, _, _| {
        for _ in 0..2 {
            if t.due().contains(&At::Wait) {
                t.hears(Ok(vec![view(State::Done, 9)]));
                t.steps();
            }
        }
    }),
    ("failed", |t, _, _| {
        let error = Some(Fault { code: "timeout".into(), message: String::new() });
        t.hears(Ok(vec![View { error, ..view(State::Failed, 9) }]));
    }),
    ("a bad name", |t, _, all| {
        let mut all = View { state: State::Done, seq: 9, ..all.clone() };
        all.results.push(file("../a.wav", SOUND));
        t.hears(Ok(vec![all]));
    }),
    ("not allowed", |t, id, all| {
        let mut all = View { state: State::Done, seq: 9, ..all.clone() };
        all.results.push(file("out-9999.zip", "a file of a newer worker"));
        t.hears(Ok(vec![all]));
        t.fake.troubles.borrow_mut().push_back(Trouble::NotAllowed);
        while t.count("get") == 0 && t.due() == [At::Step(id)] {
            t.run(At::Step(id));
        }
    }),
    ("given up", |t, id, _| {
        give_up(&mut t.s, id, "No.".into());
        t.settle();
        t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 9)));
        t.run(At::Word(id));
    }),
    ("fails", |t, id, _| {
        fails(&mut t.s, id, "No.".into());
        t.settle();
    }),
    ("ends", |t, id, _| {
        ends(&mut t.s, id, Over { reports: true, ..Over::default() });
        t.settle();
    }),
];

fn made_of(kind: &str, name: &str) -> (Stage, u64, View) {
    let ((t, id), all) = match kind {
        "text" => (Stage::started(name), made(2)),
        "dub" => (Stage::sent_dub(name), dub::dubbed()),
        "book" => books::two_chapters(name),
        "training" => (Stage::training(name), training::trained()),
        _ => joined::three_parts(name),
    };
    (t, id, View { state: State::Making, seq: 2, ..all })
}

/// How a file's name ends, and what is in it.
type Content = (String, Vec<u8>);

/// The sounds, videos, chapters and trained voices below this folder.
fn contents(folder: &FullPath) -> Vec<Content> {
    let mut all = Vec::new();
    for (path, entry) in folder.read_dir().into_iter().flatten() {
        let name = entry.file_name().into_string().unwrap();
        let end = name.rsplit('.').next().unwrap().to_owned();
        if path.is_dir() {
            all.extend(contents(&path));
        } else if !["json", "part", "zip"].contains(&end.as_str())
            && !name.starts_with("joined")
            && name != "voice-0.mimvoice"
        {
            all.push((end, path.read().unwrap()));
        }
    }
    all.sort();
    all
}

/// In the work folder, and in the outputs.
fn paid(t: &Stage, id: u64) -> (Vec<Content>, Vec<Content>) {
    let work = t.folder.dir().join("away").child(id.to_string()).unwrap();
    (contents(&work), contents(&t.folder.dir().join("outputs")))
}

/// What was fetched, and what the outputs hold in the end.
fn expected(t: &Stage, kind: &str, all: &View) -> (Vec<Content>, Vec<Content>) {
    let sounds = all.results.iter().filter(|made| !made.name.ends_with(".json"));
    let mut made: Vec<_> =
        sounds.map(|made| (made.name.rsplit('.').next().unwrap().to_owned(), t.fake.content(&made.sha256))).collect();
    made.sort();
    let placed = match kind {
        "split" => vec![("wav".to_owned(), joined::whole())],
        // It stays in the work folder until it is imported.
        "training" => vec![],
        _ => made.clone(),
    };
    (made, placed)
}

/// Runs all that is due, and what the server is asked then.
fn goes_on(t: &mut Stage, id: u64) {
    for _ in 0..3 {
        t.steps();
        if t.due().contains(&At::Word(id)) {
            t.fake.received.borrow_mut().push_back(Ok(()));
            t.run(At::Word(id));
        }
    }
}

/// The server is asked again once the licence is here again.
fn waits_for_its_licence(t: &mut Stage, id: u64) {
    let away = t.away(id);
    assert_eq!((t.item(id).status, away.held.as_deref()), (Status::Running, Some(HERE_NO_MORE)));
    books::licence_is(t, "demo");
    t.hears(Ok(vec![view(State::Cancelled, 9)]));
    goes_on(t, id);
}

#[cfg(unix)]
#[test]
fn no_ending_loses_a_result_that_is_here() {
    let mut lost = Vec::new();
    for kind in KINDS {
        for (name, end) in ENDS {
            for (is_full, is_saved) in [(true, true), (true, false), (false, true), (false, false)] {
                let (mut t, id, all) = made_of(kind, "ends");
                t.may_place(false);
                t.hears(Ok(vec![all.clone()]));
                goes_on(&mut t, id);
                let (made, result) = expected(&t, kind, &all);
                let is_here = |(here, placed): (Vec<Content>, Vec<Content>)| {
                    let mut both = [here, placed.clone()].concat();
                    both.sort();
                    both == made || !result.is_empty() && placed == result
                };
                assert!(is_here(paid(&t, id)) && !paid(&t, id).0.is_empty(), "{kind}");
                let mut t = t.restarted();
                if !is_saved {
                    // The disk was full: the queue's file does not know of the files.
                    t.s.queue.away_mut(id, |away| away.have.clear());
                }
                t.may_place(!is_full);
                let said = format!("{kind}, {name}, full {is_full}, saved {is_saved}");
                end(&mut t, id, &all);
                goes_on(&mut t, id);
                if kind == "book" && name == "another licence" {
                    assert!(is_here(paid(&t, id)), "{said}");
                    waits_for_its_licence(&mut t, id);
                }
                if !is_here(paid(&t, id)) {
                    lost.push(format!("{said}: {:?}, not all of it is here", t.item(id).status));
                    continue;
                }
                if is_full && !["split", "training"].contains(&kind) && t.away(id).held.as_deref() != Some(UNWRITABLE) {
                    lost.push(format!("{said}: {:?}, held {:?}", t.item(id).status, t.away(id).held));
                }
                t.may_place(true);
                t.later();
                goes_on(&mut t, id);
                let is_part = name == "a bad name" || name == "not allowed";
                if is_part && ["text", "dub", "training"].contains(&kind) && t.count("received") > 0 {
                    lost.push(format!("{said}: the server was told to delete what is not here"));
                }
                if paid(&t, id).1 != result || kind != "book" && t.item(id).status != Status::Done {
                    lost.push(format!("{said}: ends {:?}, not all of it is placed", t.item(id).status));
                }
                if kind == "training" && (!t.item(id).holds_a_voice() || paid(&t, id).0 != made) {
                    lost.push(format!("{said}: ends {:?}, and its voice cannot be added", t.item(id).status));
                }
                if t.item(id).error.as_ref().is_some_and(|error| error.contains(CUT_OFF)) {
                    lost.push(format!("{said}: a whole file is said to be damaged"));
                }
            }
        }
    }
    assert!(lost.is_empty(), "{} roads:\n{}", lost.len(), lost.join("\n"));
}

#[cfg(unix)]
#[test]
fn a_held_ending_is_removed_only_after_a_yes() {
    for kind in ["text", "dub", "split"] {
        let (mut t, id, all) = made_of(kind, "ends-held");
        t.may_place(false);
        t.hears(Ok(vec![all]));
        t.steps();
        another_licence(&mut t);
        cancel(&mut t.s, id);
        goes_on(&mut t, id);
        let whole = paid(&t, id).0;
        assert!(!whole.is_empty() && !cancellable(&t.s, id), "{kind}");
        let remove = format!("queue-remove-{id}");
        row_after(&mut t, id, &[&remove, "queue-clear-no"]);
        t.settle();
        assert_eq!((t.item(id).status, paid(&t, id).0), (Status::Running, whole.clone()), "{kind}");
        row_after(&mut t, id, &[&remove, "queue-clear-yes"]);
        t.settle();
        assert!(t.s.queue.get(id).is_none() && !t.away_folder(id).exists(), "{kind}");
    }
}

#[test]
fn a_cancelled_item_with_nothing_here_ends_with_its_note() {
    let (mut t, id) = Stage::started("ends-empty");
    another_licence(&mut t);
    cancel(&mut t.s, id);
    let note = "This job belongs to another licence. It goes on in the cloud.";
    assert_eq!((t.error(id), t.away_folder(id).exists()), ((Status::Stopped, Some(note)), false));
}

#[test]
fn a_cut_off_file_says_so_also_when_the_job_ended() {
    let (mut t, id) = Stage::started("ends-cut");
    t.hears(Ok(vec![View { state: State::Making, ..made(2) }]));
    t.steps();
    t.away_folder(id).join("out-0000.wav").write("short").unwrap();
    t.hears(Ok(vec![view(State::Cancelled, 9)]));
    t.steps();
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Done, Some(CUT_OFF)), false));
}

#[test]
fn a_cut_off_file_that_the_server_has_no_more_says_so() {
    let (mut t, id) = Stage::started("gone-cut");
    t.hears(Ok(vec![made(2)]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.away_folder(id).join("out-0000.wav").write("short").unwrap();
    t.run(At::Step(id));
    let mut t = t.restarted();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!(t.error(id), (Status::Done, Some(CUT_OFF)));
}

#[cfg(unix)]
/// The sound is cut off while the app is closed, and the server then lists nothing.
#[test]
fn a_file_that_was_cut_off_before_a_restart_says_so_though_nothing_is_listed() {
    let ends: [(&str, End); 3] = [ENDS[0], ENDS[4], ENDS[5]];
    for kind in ["text", "dub", "book", "training"] {
        for (name, end) in ends {
            let (mut t, id, all) = made_of(kind, "ends-cut-before");
            t.hears(Ok(vec![View { state: State::Making, seq: 2, ..all.clone() }]));
            if kind == "book" {
                t.may_place(false);
            }
            while t.due().contains(&At::Step(id)) {
                t.run(At::Step(id));
            }
            let is_sound = |made: &&Made| [".mp3", ".wav", ".mimvoice"].iter().any(|end| made.name.ends_with(end));
            let sound = all.results.iter().rfind(is_sound);
            t.away_folder(id).child(&sound.unwrap().name).unwrap().write("cut").unwrap();
            let mut t = t.restarted();
            t.may_place(true);
            end(&mut t, id, &all);
            goes_on(&mut t, id);
            if kind == "book" && name == "another licence" {
                waits_for_its_licence(&mut t, id);
            }
            let error = t.item(id).error.clone().unwrap_or_default();
            assert!(error.contains(CUT_OFF), "{kind}, {name}: {:?} {error}", t.item(id).status);
            let goes_on = name == "another licence" && kind != "book";
            assert_eq!(error.contains(GOES_ON), goes_on, "{kind}, {name}: {error}");
            assert!(!t.away(id).unreported && t.count("received") == 0, "{kind}, {name}");
        }
    }
}
