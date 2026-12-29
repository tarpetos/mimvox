//! What the server refuses, or answers as it should not, and when it is asked again.

use super::*;

fn due(t: &Stage) -> Option<f64> {
    super::super::super::due(&t.s)
}

/// The files are sent and `start` is due next.
fn before_start(name: &str) -> (Stage, u64) {
    let mut t = Stage::new(name);
    let id = t.add();
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    for _ in 0..3 {
        t.run(At::Step(id));
    }
    assert_eq!((t.count("put"), t.count("start"), t.due()), (2, 0, vec![At::Step(id)]));
    (t, id)
}

#[test]
fn a_job_is_given_up_only_after_the_second_answer_that_does_not_know_it() {
    let lost = (Status::Failed, Some("The cloud no longer has the result."));
    let (t, id) = Stage::started("twice-unknown");
    let mut t = t.restarted();
    t.hears_once(Ok(vec![]));
    assert_eq!((t.error(id), t.due()), ((Status::Running, None), vec![]));
    t.later();
    t.hears_once(Ok(vec![]));
    t.steps();
    assert_eq!(t.error(id), lost);

    let known: [fn(&mut Stage); 2] =
        [|t| t.hears_once(Ok(vec![view(State::Making, 2)])), |t| t.hears_once(Err(offline()))];
    for hears in known {
        let (t, id) = Stage::started("unknown-between");
        let mut t = t.restarted();
        t.hears_once(Ok(vec![]));
        t.later();
        hears(&mut t);
        t.later();
        let mut t = if t.due().is_empty() { t.restarted() } else { t };
        t.hears_once(Ok(vec![]));
        t.steps();
        assert_eq!(t.error(id), (Status::Running, None), "only answers in a row count");
    }
}

#[test]
fn the_app_wakes_for_each_of_its_own_retries() {
    fn is_woken(t: &mut Stage, at: At) {
        assert_eq!((t.due(), due(t)), (vec![], Some(t.s.shell.now + desk::LATER)), "{at:?}");
        t.s.shell.now = due(t).unwrap();
        t.settle();
        assert_eq!((t.due().contains(&at), due(t)), (true, None), "{at:?}");
    }
    let (mut t, id) = before_start("wakes");
    t.fake.views.borrow_mut().push_back(Err(offline()));
    t.run(At::Step(id));
    is_woken(&mut t, At::Step(id));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.run(At::Step(id));
    assert_eq!((t.due(), due(&t)), (vec![At::Wait], None));
    t.hears(Err(offline()));
    is_woken(&mut t, At::Wait);
    t.hears(Ok(vec![made(2)]));
    t.steps();
    t.fake.received.borrow_mut().push_back(Err(offline()));
    t.run(At::Word(id));
    is_woken(&mut t, At::Word(id));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    assert_eq!(due(&t), None);
}

#[test]
fn a_start_that_is_refused_is_a_failure_with_its_reason() {
    for (refused, said, balance) in [
        (Refused::NoCredits { balance: 3 }, "Not enough credits: you have 3.", 3),
        (Refused::PriceChanged, "The price changed. Choose again.", 90),
        (Refused::TooMany, "Three cloud jobs are running already.", 90),
    ] {
        let (mut t, id) = before_start("start-refused");
        t.fake.views.borrow_mut().push_back(Err(refused));
        t.run(At::Step(id));
        assert_eq!((t.s.cloud.balance, t.away(id).fault.as_deref()), (Some(balance), Some(said)));
        assert_eq!(toasts(&t).last(), Some(&said));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.run(At::Word(id));
        assert_eq!(t.error(id), (Status::Failed, Some(said)));
        assert_eq!((t.count("start"), t.count("cancel")), (1, 1));
    }
    for refused in [Refused::Busy, Refused::Closed, Refused::NotActive, offline()] {
        let (mut t, id) = before_start("start-held");
        t.fake.views.borrow_mut().push_back(Err(refused.clone()));
        t.run(At::Step(id));
        assert_eq!((t.item(id).status, t.away(id).held.clone()), (Status::Running, Some(texts::held(&refused))));
        t.later();
        assert_eq!(t.due(), [At::Step(id)]);
    }
}

#[test]
fn a_refused_job_that_another_licence_cannot_cancel_says_that_it_goes_on() {
    let (mut t, id) = before_start("refused-goes-on");
    t.fake.views.borrow_mut().push_back(Err(Refused::NoCredits { balance: 3 }));
    t.run(At::Step(id));
    t.fake.views.borrow_mut().push_back(Err(offline()));
    t.run(At::Word(id));
    another_licence(&mut t);
    let said = "Not enough credits: you have 3. This job belongs to another licence. It goes on in the cloud.";
    assert_eq!(t.error(id), (Status::Failed, Some(said)));
}

#[test]
fn a_job_that_still_wants_its_files_after_the_start_waits_before_they_are_sent_again() {
    let (mut t, id) = before_start("uploading");
    t.fake.views.borrow_mut().push_back(Ok(view(State::Uploading, 1)));
    t.run(At::Step(id));
    assert_eq!((t.away(id).phase, t.due(), t.count("take")), (Phase::Sending, vec![], 1));
    assert_eq!(due(&t), Some(t.s.shell.now + desk::LATER));
    t.later();
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 2)));
    t.steps();
    assert_eq!((t.count("take"), t.count("put"), t.count("start")), (2, 4, 2));
    assert_eq!(t.away(id).phase, Phase::Starting);
}

#[test]
fn a_job_whose_new_links_are_refused_is_cancelled_for_its_credits() {
    let (t, id) = before_start("no-links");
    let mut t = t.restarted();
    t.fake.takes.borrow_mut().push_back(Err(Refused::PriceChanged));
    t.steps();
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Word(id)]));
    t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
    t.run(At::Word(id));
    assert_eq!(t.error(id), (Status::Failed, Some("The price changed. Choose again.")));
    assert_eq!((t.count("cancel"), t.away(id).returned), (1, 10));
}

#[test]
fn a_result_that_no_job_makes_is_refused() {
    let own = ["recipe.json", "placed.json", "media.json", "voice-0.mimvoice", "out-0000.wav.part"];
    let named = own.map(|name| file(name, SOUND));
    let large = Made { bytes: MAX_FILE + 1, ..file("out-0000.wav", SOUND) };
    for result in named.into_iter().chain([large]) {
        let (mut t, id) = Stage::started("no-result");
        t.hears(Ok(vec![View { results: vec![result.clone()], next: 1, ..view(State::Making, 2) }]));
        assert_eq!((t.count("get"), t.away(id).cancelling), (0, true), "{}", result.name);
        t.fake.views.borrow_mut().push_back(Ok(view(State::Cancelled, 3)));
        t.run(At::Word(id));
        assert_eq!(t.error(id), (Status::Failed, Some("Something went wrong with the cloud job.")));
    }
    let (mut t, id) = Stage::started("largest-result");
    let largest = Made { bytes: MAX_FILE, ..file("out-0000.wav", SOUND) };
    t.hears(Ok(vec![View { results: vec![largest], next: 1, ..view(State::Making, 2) }]));
    assert!(!t.away(id).cancelling);
}
