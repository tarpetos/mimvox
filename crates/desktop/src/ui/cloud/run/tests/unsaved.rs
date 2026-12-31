//! The server took the job, and the queue's file does not have its id: the app ended first, or the disk was full.

use super::*;

const TEXTS: [Kind; 3] = [Kind::Speak, Kind::Book, Kind::Dub];

type Loss = fn(&mut AppState);

/// What the item may no longer be made with, and what its row says then.
const LOSSES: [(Loss, &str); 3] = [
    (|s| s.shell.voices[0].id = "ben".into(), "speak.voice_not_found"),
    (|s| s.shell.voices[0].not_commercial = true, "licence.choose_voice"),
    (|s| licence::demo(s, true, false), "cloud.commercial_only"),
];

fn packed_of(kind: Kind) -> (Stage, u64) {
    let name = uuid::Uuid::new_v4().to_string();
    let with = |add: fn(&mut Stage) -> u64| {
        let mut t = Stage::new(&name);
        let id = add(&mut t);
        (t, id)
    };
    let (mut t, id) = match kind {
        Kind::Speak => with(Stage::add),
        Kind::Book => books::added(&name, 2),
        Kind::Dub => Stage::dubs(&name),
        Kind::Train => with(Stage::add_training),
        kind => panic!("{kind:?} has no job in the cloud"),
    };
    t.pack(id);
    (t, id)
}

fn all_of(kind: Kind) -> View {
    match kind {
        Kind::Speak => made(2),
        Kind::Book => books::with(State::Done, 2, &[0, 2]),
        Kind::Dub => dub::dubbed(),
        Kind::Train => training::trained(),
        kind => panic!("{kind:?} has no job in the cloud"),
    }
}

/// The next run of the app, which finds the item without its job, and that it may no longer be made.
fn forgotten(kind: Kind, loses: Loss) -> (Stage, u64) {
    let (mut t, id) = packed_of(kind);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    while t.away(id).job.is_none() {
        t.run(At::Step(id));
    }
    t.saved[0]["away"]["job"] = json!(null);
    let first = t.fake.jobs.borrow()[0].clone();
    let mut t = t.crashed();
    assert_eq!((&t.away(id).job, t.away(id).reference.as_str()), (&None, first.r#ref.as_str()));
    // Lost before anything is asked in this run.
    t.s.cloud.desk.forget(id);
    t.s.cloud.desk.due = Some(Vec::new());
    loses(&mut t.s);
    (t, id)
}

/// The next run of the app, with nothing lost.
fn restarted_without_its_job(kind: Kind) -> (Stage, u64) {
    forgotten(kind, |_| {})
}

fn refuses(t: &mut Stage, id: u64, refused: Refused) {
    let reference = t.away(id).reference.clone();
    let asked = t.count("take");
    for again in 1..=2 {
        t.fake.takes.borrow_mut().push_back(Err(refused.clone()));
        t.settle();
        t.steps();
        let said = texts::held(&refused);
        assert_eq!((t.item(id).status, t.away(id).held.as_deref()), (Status::Running, Some(said.as_str())));
        assert_eq!((t.count("take"), t.due(), t.away_folder(id).exists()), (asked + again, vec![], true));
        assert_eq!(t.away(id).reference, reference);
        t.later();
    }
}

fn is_followed(t: &mut Stage, id: u64, kind: Kind) {
    t.fake.takes.borrow_mut().push_back(Ok(Created { uploads: vec![], ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 1)));
    t.steps();
    t.hears(Ok(vec![all_of(kind)]));
    t.steps();
    assert_eq!((t.error(id), t.count("cancel"), t.count("put")), ((Status::Done, None), 0, 0), "{kind:?}");
    let jobs = t.fake.jobs.borrow();
    assert!(jobs.iter().all(|job| job.r#ref == jobs[0].r#ref), "one job, paid once");
}

/// All of them can end: the cloud opens, the licence comes back to this computer or is given back.
const REVERSIBLE: [Refused; 4] = [Refused::Closed, Refused::NotActive, Refused::NotALicence, Refused::Revoked];

#[test]
fn a_job_that_may_exist_is_waited_for_while_the_server_does_not_say() {
    for kind in [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train] {
        for refused in REVERSIBLE {
            let (mut t, id) = restarted_without_its_job(kind);
            refuses(&mut t, id, refused);
            is_followed(&mut t, id, kind);
        }
    }
}

#[test]
fn a_take_without_an_answer_may_have_made_a_job() {
    for kind in [Kind::Speak, Kind::Train] {
        for refused in REVERSIBLE {
            let (mut t, id) = packed_of(kind);
            t.fake.takes.borrow_mut().push_back(Err(offline()));
            t.steps();
            t.later();
            refuses(&mut t, id, refused);
            is_followed(&mut t, id, kind);
        }
    }
}

#[test]
fn a_first_take_that_is_refused_made_no_job() {
    for kind in [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train] {
        for refused in REVERSIBLE {
            let (mut t, id) = packed_of(kind);
            t.fake.takes.borrow_mut().push_back(Err(refused.clone()));
            t.steps();
            assert_eq!(t.error(id), (Status::Failed, Some(texts::refused(&refused).as_str())), "{kind:?}");
            assert_eq!((t.due(), t.away_folder(id).exists()), (vec![], false));
        }
    }
}

#[test]
fn a_cancel_waits_for_the_job_unless_the_licence_is_revoked() {
    for refused in REVERSIBLE {
        let (mut t, id) = restarted_without_its_job(Kind::Speak);
        cancel(&mut t.s, id);
        t.fake.takes.borrow_mut().push_back(Err(refused.clone()));
        t.steps();
        if refused == Refused::Revoked {
            assert_eq!((t.error(id), t.due()), ((Status::Stopped, None), vec![]));
            continue;
        }
        assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]), "{refused:?}");
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        t.later();
        t.steps();
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.run(At::Word(id));
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Stopped, None), 10));
    }
}

#[test]
fn a_running_training_is_followed_to_its_voice() {
    for (loses, why) in LOSSES {
        let (mut t, id) = forgotten(Kind::Train, loses);
        t.settle();
        is_followed(&mut t, id, Kind::Train);
        assert!(t.item(id).holds_a_voice(), "{why}");
        assert_eq!(t.log()[..2], ["take", "start job-1"]);
    }
}

#[test]
fn an_item_that_a_full_disk_holds_says_so_until_it_is_saved() {
    for kind in [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train] {
        let (mut t, id) = packed_of(kind);
        t.is_disk_full = true;
        t.run(At::Step(id));
        for _ in 0..2 {
            assert_eq!(t.away(id).held.as_deref(), Some("There is not enough free disk space."), "{kind:?}");
            assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]));
            t.later();
        }
        t.is_disk_full = false;
        t.settle();
        assert_eq!((&t.away(id).held, t.due()), (&None, vec![At::Step(id)]));
    }
}

type Change = fn(&mut Stage);

/// Whatever else the row has to say while the disk is full, it says that one thing, and one round of saving is enough.
#[test]
fn a_full_disk_asks_for_no_frame_after_the_row_has_said_why_it_waits() {
    let no_licence = "This computer does not hold the licence now.";
    let changes: [(Change, String); 5] = [
        (|t| licence::demo_replaced(&mut t.s, "new"), no_licence.into()),
        (|t| licence::without_licence(&mut t.s), no_licence.into()),
        (|t| licence::demo_wished(&mut t.s, true), crate::i18n::t("licence.unconfirmed")),
        (
            |t| {
                t.s.shell.voices.clear();
                t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
            },
            crate::i18n::t("speak.wait_engine"),
        ),
        (|t| crate::ui::relocate::scene_confirm(&mut t.s), "There is not enough free disk space.".into()),
    ];
    for kind in [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train] {
        for (change, why) in &changes {
            let (mut t, id) = packed_of(kind);
            t.is_disk_full = true;
            t.run(At::Step(id));
            change(&mut t);
            for _ in 0..2 {
                t.settle();
                assert_eq!((t.away(id).held.as_deref(), t.due()), (Some(why.as_str()), vec![]), "{kind:?}");
                assert_eq!(t.item(id).status, Status::Running);
                assert!(!t.s.queue.not_saved(&std::io::ErrorKind::StorageFull.into()));
                t.later();
            }
        }
    }
}

fn each(test: impl Fn(Kind, Stage, u64, &str)) {
    for kind in TEXTS {
        for (loses, why) in LOSSES {
            let (t, id) = forgotten(kind, loses);
            test(kind, t, id, &crate::i18n::t(why));
        }
    }
}

#[test]
fn a_running_job_is_followed_to_its_files() {
    each(|kind, mut t, id, why| {
        t.fake.takes.borrow_mut().push_back(Ok(Created { uploads: vec![], ..created() }));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Making, 1)));
        t.settle();
        t.steps();
        assert_eq!((t.error(id), t.log()), ((Status::Running, None), vec!["take".into(), "start job-1".into()]));
        t.hears(Ok(vec![all_of(kind)]));
        t.steps();
        assert_eq!((t.error(id), t.count("cancel")), ((Status::Done, None), 0), "{kind:?} {why}");
        assert!(!t.outputs().is_empty());
    });
}

#[test]
fn a_job_that_is_done_is_fetched() {
    each(|kind, mut t, id, why| {
        t.fake.takes.borrow_mut().push_back(Ok(Created { uploads: vec![], ..created() }));
        t.fake.views.borrow_mut().push_back(Ok(all_of(kind)));
        t.settle();
        t.steps();
        assert_eq!((t.error(id), t.count("cancel")), ((Status::Done, None), 0), "{kind:?} {why}");
        assert!(!t.outputs().is_empty());
    });
}

#[test]
fn without_a_job_the_item_fails_after_one_request() {
    for refused in [Refused::NoCredits { balance: 3 }, Refused::PriceChanged, Refused::TooMany] {
        each(|kind, mut t, id, why| {
            t.fake.takes.borrow_mut().push_back(Err(refused.clone()));
            t.settle();
            t.steps();
            t.later();
            assert_eq!(t.error(id), (Status::Failed, Some(why)), "{kind:?}");
            let job = t.item(id).away.as_ref().and_then(|away| away.job.as_ref());
            assert_eq!((t.log(), t.due(), job), (vec!["take".to_owned()], vec![], None));
        });
    }
}

#[test]
fn a_job_that_was_never_started_is_cancelled_and_its_credits_come_back() {
    each(|kind, mut t, id, why| {
        t.fake.takes.borrow_mut().extend([Err(offline()), Ok(created())]);
        t.settle();
        t.steps();
        assert_eq!((t.item(id).status, t.away(id).held.is_some()), (Status::Running, true), "asked again later");
        t.later();
        t.steps();
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, balance: 100, ..view(State::Cancelled, 2) }));
        t.run(At::Word(id));
        t.steps();
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(why)), 10), "{kind:?}");
        assert_eq!(
            (t.log(), t.s.cloud.balance),
            (["take", "take", "cancel job-1"].map(str::to_owned).into(), Some(100))
        );
    });
}

#[test]
fn a_cancel_finds_the_job_too() {
    each(|kind, mut t, id, _| {
        cancel(&mut t.s, id);
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        t.steps();
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.run(At::Word(id));
        t.steps();
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Stopped, None), 10), "{kind:?}");
        assert_eq!((t.count("take"), t.count("cancel")), (1, 1));
    });
}

#[test]
fn a_training_that_was_never_started_is_cancelled_as_before() {
    for (loses, why) in LOSSES {
        let (mut t, id) = forgotten(Kind::Train, loses);
        t.fake.takes.borrow_mut().push_back(Ok(created()));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.settle();
        t.steps();
        t.run(At::Word(id));
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(&*crate::i18n::t(why))), 10));
        assert_eq!(t.log(), ["take", "cancel job-1"]);
    }
}

#[test]
fn the_server_is_asked_only_once_the_queues_file_says_that_it_may_have_the_job() {
    for kind in TEXTS {
        for is_lost in [false, true] {
            let (mut t, id) = packed_of(kind);
            t.is_disk_full = true;
            t.run(At::Step(id));
            t.later();
            assert_eq!((t.away(id).checked, t.due()), (true, vec![]), "{kind:?}");
            if is_lost {
                t.s.shell.voices[0].id = "ben".into();
                t.settle();
                assert_eq!((t.item(id).status, t.log()), (Status::Failed, vec![]));
                continue;
            }
            t.is_disk_full = false;
            t.settle();
            assert_eq!(t.due(), [At::Step(id)]);
        }
    }
}

#[test]
fn a_cancel_before_the_server_is_asked_ends_the_item_here() {
    for kind in TEXTS {
        let (mut t, id) = packed_of(kind);
        cancel(&mut t.s, id);
        assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Step(id)]), "its files are being read");
        t.run(At::Step(id));
        assert_eq!((t.error(id), t.log(), t.due()), ((Status::Stopped, None), vec![], vec![]), "{kind:?}");
    }
}
