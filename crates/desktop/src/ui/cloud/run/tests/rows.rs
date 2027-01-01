//! A row of this computer that is sent to the cloud.

use super::super::super::add_row;
use super::books::params;
use super::*;
use crate::ui::away::pack::tests::wav;
use crate::ui::queue::books::{NewBook, Step};
use crate::ui::queue::jobs::{self, NewJob};
use crate::ui::queue::{measure, to_cloud};
use crate::ui::{redub, train};

const OFFER: Offer = Offer { tier: 1, workers: 2, cards: 1, credits: 90, about_s: 1.0 };

type Make = fn(&mut Stage) -> u64;
type Refusal = (fn() -> Refused, &'static str);

fn text(t: &mut Stage) -> u64 {
    let said = "A long text. ".repeat(200);
    queue::add(&mut t.s, new(said.trim()))
}

/// Long enough for the cloud.
fn long() -> serde_json::Value {
    let mut params = params(2);
    for at in [0, 2] {
        params["chapters"][at]["text"] = json!(format!("Text {at}. ").repeat(200).trim());
    }
    params
}

fn book(t: &mut Stage) -> u64 {
    let mut params = long();
    let chapters = params["chapters"].take();
    params.as_object_mut().unwrap().remove("chapters");
    let new = NewBook {
        step: Step::Start,
        id: None,
        source: Some("/books/one.epub".into()),
        title: "The Book".into(),
        voice_id: "anna".into(),
        voice: "Anna".into(),
        lang: "en".into(),
        preset: String::new(),
        params,
        chapters: Some(chapters),
        audio_s: 60.0,
        awaits: Default::default(),
        numbers: Vec::new(),
    };
    t.s.queue.put_book(new, 0.0)
}

fn job(t: &mut Stage, new: NewJob) -> u64 {
    let id = t.s.queue.add_job(new, 0.0);
    let row = t.item(id).clone();
    demo_measured(&mut t.s, &row);
    id
}

/// A film of 734 seconds.
fn dub(t: &mut Stage) -> u64 {
    let film = t.folder.dir().join("films/Our Film.mp4");
    film.parent().unwrap().create_dir_all().unwrap();
    film.write("a film").unwrap();
    let params = json!({
        "path": film, "voice_id": "anna", "target_language": "cs", "output": "video", "output_format": "mp3",
        "review": false,
    });
    job(
        t,
        NewJob { kind: Kind::Dub, method: "redub.dub", source: Some(film.to_path_buf()), params, ..job_of("Our Film") },
    )
}

/// Two recordings of a minute, 300 epochs: 600 units.
fn training(t: &mut Stage) -> u64 {
    let recordings = t.folder.dir().join("voices/anna/dataset");
    recordings.create_dir_all().unwrap();
    for name in ["part1.wav", "part2.wav"] {
        recordings.child(name).unwrap().write(wav(60.0)).unwrap();
    }
    let params = json!({ "voice_id": "anna", "epochs": 300 });
    job(t, NewJob { kind: Kind::Train, method: "train.start", params, ..job_of("Anna") })
}

fn job_of(title: &str) -> NewJob {
    NewJob { title: title.into(), voice_id: "anna".into(), voice: "Anna".into(), ..jobs::tests::job(title) }
}

/// As when the menu of the row had been opened.
fn demo_measured(s: &mut AppState, row: &Item) {
    let found = match row.kind {
        Kind::Dub => redub::to_cloud::demo_found(row, 734.0),
        Kind::Train => train::to_cloud::demo_found(s, row),
        _ => return,
    };
    measure::demo(s, row, found);
}

const KINDS: [Make; 4] = [text, book, dub, training];

/// With a link for each file of the row that is in the cloud.
fn created(t: &Stage) -> Created {
    let kind = t.s.queue.items.iter().find(|item| item.away.is_some()).unwrap().kind;
    let more: &[&str] = match kind {
        Kind::Dub => &["media.mp4"],
        Kind::Train => &["data-00.wav", "data-01.wav"],
        _ => &[],
    };
    let base = super::created();
    Created { uploads: base.uploads.iter().cloned().chain(more.iter().map(|name| link(name))).collect(), ..base }
}

fn start(t: &mut Stage, id: u64) {
    t.pack(id);
    let files = created(t);
    t.fake.takes.borrow_mut().push_back(Ok(files));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.steps();
    t.fake.log.borrow_mut().clear();
}

/// Rows of this computer on both sides of the one of `make`.
fn three(name: &str, make: Make) -> (Stage, u64, Item) {
    let mut t = Stage::new(&format!("row-{name}"));
    t.has_file = true;
    text(&mut t);
    let id = make(&mut t);
    text(&mut t);
    t.s.shell.toasts.clear();
    t.settle();
    let was = t.item(id).clone();
    (t, id, was)
}

fn press(t: &mut Stage, id: u64) {
    let item = t.item(id).clone();
    demo_measured(&mut t.s, &item);
    let draft = to_cloud::draft(&t.s, &item, "zonos").unwrap();
    assert_eq!(add_row(&mut t.s, id, draft, &OFFER), Some(id));
}

fn sent(name: &str, make: Make) -> (Stage, u64, Item) {
    let (mut t, id, was) = three(name, make);
    press(&mut t, id);
    t.settle();
    (t, id, was)
}

fn ids(t: &Stage) -> Vec<u64> {
    t.s.queue.items.iter().map(|item| item.id).collect()
}

fn local(t: &Stage) -> Vec<u64> {
    t.s.queue.items.iter().filter(|item| item.away.is_none()).map(|item| item.id).collect()
}

/// The row is as it was, but it does not wait, and says why.
fn is_back(t: &Stage, was: &Item, why: Option<&str>) {
    let now = t.item(was.id);
    assert_eq!(now.unsent.as_deref(), why);
    let plain = |item: &Item| format!("{:?}", Item { unsent: None, ended: None, ..item.clone() });
    let status = if why.is_some() { Status::Failed } else { Status::Stopped };
    assert_eq!(plain(now), plain(&Item { status, ..was.clone() }));
    assert_eq!(ids(t), [1, 2, 3]);
    let said = |t: &Stage| t.s.shell.toasts.iter().map(|toast| toast.text.clone()).collect::<Vec<_>>();
    let whole = why.map(|why| format!("Not sent to the cloud, and it cost nothing. {why}"));
    assert_eq!(said(t), whole.into_iter().collect::<Vec<_>>());
    assert!(!t.away_folder(was.id).exists(), "nothing is left of the pack");
}

/// The app starts again with the queue's file as it is.
fn starts_again(t: Stage) -> Stage {
    let root = t.folder.dir();
    let mut again = Stage::new(&uuid::Uuid::new_v4().to_string());
    again.s.queue = queue::demo_read(t.folder.path());
    (again.s.away.root, again.s.shell.data_dir) = (Some(root.clone()), root);
    (again.folder, again.has_file) = (t.folder, true);
    again.settle();
    again
}

#[test]
fn a_row_is_the_cloud_item_in_its_place_and_the_others_stay() {
    for (at, make) in KINDS.into_iter().enumerate() {
        for is_paused in [false, true] {
            let (mut t, id, was) = three(&format!("place-{at}-{is_paused}"), make);
            t.s.queue.set_paused(is_paused);
            press(&mut t, id);
            t.settle();
            assert_eq!((ids(&t), local(&t)), (vec![1, 2, 3], vec![1, 3]));
            assert_eq!((t.s.queue.paused, t.s.queue.first_waiting()), (is_paused, Some(1)));
            let item = t.item(id);
            assert_eq!((item.status, item.kind, item.text.as_str()), (Status::Running, was.kind, was.text.as_str()));
            assert_eq!((item.voice_id.as_str(), item.book.is_none()), ("anna", true));
            assert_eq!((t.away(id).credits, t.away(id).tier), (90, 1));
        }
    }
}

#[test]
fn a_row_is_sent_once_with_its_own_content_and_nothing_of_it_waits_here_then() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, was) = sent(&format!("once-{at}"), make);
        start(&mut t, id);
        assert_eq!((t.away(id).phase, t.away(id).was.is_none()), (Phase::Starting, true));
        assert_eq!((local(&t), t.fake.jobs.borrow().len()), (vec![1, 3], 1));
        let job = t.fake.jobs.borrow()[0].clone();
        let recipe = t.away_folder(id).join("recipe.json").read_to_string().unwrap();
        let recipe: Recipe = serde_json::from_str(&recipe).unwrap();
        assert_eq!(job.credits, 90);
        match was.kind {
            Kind::Speak => assert_eq!(recipe.texts.concat(), was.text),
            Kind::Dub => assert_eq!((job.parts, recipe.media.as_deref()), (vec![734], Some("media.mp4"))),
            Kind::Train => assert_eq!((job.parts, &recipe.params), (vec![600], &json!({ "epochs": 300 }))),
            _ => assert_eq!(recipe.params["chapters"], long()["chapters"]),
        }
    }
}

#[test]
fn a_row_that_is_refused_has_failed_with_its_content_and_says_why() {
    let refusals: [Refusal; 10] = [
        (offline, "The cloud cannot be reached. Try again later."),
        (|| Refused::Busy, "cloud.balance_busy"),
        (|| Refused::NoMachine, "cloud.balance_busy"),
        (|| Refused::NoCredits { balance: 3 }, ""),
        (|| Refused::PriceChanged, "The price changed. Choose again."),
        (|| Refused::TooMany, ""),
        (|| Refused::Closed, ""),
        (|| Refused::NotActive, ""),
        (|| Refused::NotALicence, ""),
        (|| Refused::Revoked, ""),
    ];
    let ends: [fn(&mut Stage, u64); 3] = [
        |_, _| (),
        |t, id| {
            t.s.queue.started(id);
            t.s.queue.failed(id, "It failed here.".into());
        },
        |t, id| {
            t.s.queue.started(id);
            t.s.queue.stopped(id);
        },
    ];
    for (at, (refusal, why)) in refusals.into_iter().enumerate() {
        for (kind, make) in KINDS.into_iter().enumerate() {
            for (end, before) in ends.into_iter().enumerate() {
                let (mut t, id, _) = three(&format!("refused-{at}-{kind}-{end}"), make);
                before(&mut t, id);
                t.settle();
                let was = t.item(id).clone();
                press(&mut t, id);
                t.settle();
                t.pack(id);
                t.fake.takes.borrow_mut().push_back(Err(refusal()));
                t.steps();
                let why = match why {
                    "" => texts::refused(&refusal()),
                    key if key.starts_with("cloud.") => crate::i18n::t(key),
                    said => said.to_owned(),
                };
                is_back(&t, &was, Some(&why));
                t.later();
                t.steps();
                assert_eq!((t.count("take"), t.log().len()), (1, 1), "nothing is asked again");
                assert_eq!(t.saved[id as usize - 1]["away"], json!(null));
                let (voices, data) = (t.s.shell.voices.clone(), t.s.shell.data_dir.clone());
                scene_balance(&mut t.s);
                (t.s.shell.voices, t.s.shell.data_dir) = (voices, data);
                t.s.cloud.prices = Some(prices());
                press(&mut t, id);
                assert!(t.item(id).unsent.is_none() && t.item(id).away.is_some(), "it can be sent again");
            }
        }
    }
}

#[test]
fn a_text_from_speak_that_is_refused_can_be_sent_again_from_its_row() {
    let mut t = Stage::new("speak-refused");
    let said = "A long text. ".repeat(200).trim().to_owned();
    let id = super::super::super::add(&mut t.s, new(&said), draft_of(&said), &OFFER).unwrap();
    t.settle();
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Err(Refused::TooMany));
    t.steps();
    let why = "Three cloud jobs are running already. Wait until one ends, then send this again.";
    let item = t.item(id);
    assert_eq!((item.status, item.unsent.as_deref(), item.away.is_none()), (Status::Failed, Some(why), true));
    assert_eq!((&item.text, &item.params["text"]), (&said, &json!(said)));
    assert_eq!(toasts(&t), [format!("Not sent to the cloud, and it cost nothing. {why}")]);
    assert!(!queue::pump(&mut t.s), "it does not start here by itself");
    let keys = row_of(&mut t, id).0;
    for key in ["queue-send", "queue-retry", "queue-remove"] {
        assert!(keys.contains(&format!("{key}-{id}")), "{key}: {keys:?}");
    }
    press(&mut t, id);
    start(&mut t, id);
    assert_eq!((t.item(id).status, t.away(id).phase), (Status::Running, Phase::Starting));
    assert_eq!(t.s.queue.items.len(), 1);
}

#[test]
fn each_kind_is_said_to_be_sent_only_once_the_server_has_taken_it() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, was) = sent(&format!("said-{at}"), make);
        t.pack(id);
        t.run(At::Step(id));
        assert_eq!(toasts(&t), Vec::<&str>::new());
        let asked = t.s.cloud.asked;
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        t.run(At::Step(id));
        let said = match was.kind {
            Kind::Book => "The book went to the cloud. Follow it in the Queue tab. 90 credits",
            _ => "Sent to the cloud. It is in the Queue. 90 credits",
        };
        assert_eq!((toasts(&t), t.s.cloud.asked), (vec![said], asked + 1));

        let (mut t, id, _) = sent(&format!("said-refused-{at}"), make);
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(Refused::PriceChanged));
        t.steps();
        let why = "Not sent to the cloud, and it cost nothing. The price changed. Choose again.";
        assert_eq!((toasts(&t), t.s.cloud.prices.is_none()), (vec![why], true));
    }
}

#[test]
fn a_row_whose_files_cannot_be_packed_has_failed_with_its_content() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, was) = sent(&format!("unpacked-{at}"), make);
        let error = crate::engine::protocol::EngineError {
            code: "internal".into(),
            message: "No.".into(),
            detail: None,
            reason: None,
        };
        let request = t.s.shell.asked.as_ref().unwrap().len() as u64;
        on_engine(&mut t.s, &EngineMsg::Response { id: request, result: Err(error) });
        t.settle();
        assert!(t.item(id).unsent.is_some());
        let why = t.item(id).unsent.clone();
        is_back(&t, &was, why.as_deref());
        assert!(t.log().is_empty());
    }
}

#[test]
fn a_lost_answer_is_asked_for_again_with_the_same_reference_and_the_row_waits_nowhere_else() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, _) = sent(&format!("lost-{at}"), make);
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(Refused::Unreachable("the request timed out".into())));
        t.steps();
        assert_eq!((local(&t), t.item(id).status), (vec![1, 3], Status::Running));
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.later();
        t.steps();
        assert_eq!(local(&t), [1, 3], "the first request may have made the job");
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.later();
        t.steps();
        let refs: Vec<String> = t.fake.jobs.borrow().iter().map(|job| job.r#ref.clone()).collect();
        assert_eq!((refs.len(), refs.iter().all(|r| *r == refs[0])), (3, true));
        assert_eq!((t.count("start"), t.away(id).job.as_deref()), (1, Some("job-1")));
    }
}

#[test]
fn a_row_cancelled_before_its_job_is_started_is_stopped_here_and_one_after_it_is_not() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, was) = sent(&format!("cancelled-{at}"), make);
        cancel(&mut t.s, id);
        t.settle();
        t.steps();
        is_back(&t, &was, None);
        assert!(t.log().is_empty());

        let (mut t, id, _) = sent(&format!("cancelled-late-{at}"), make);
        start(&mut t, id);
        cancel(&mut t.s, id);
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 90, ..view(State::Cancelled, 2) }));
        t.settle();
        t.run(At::Word(id));
        t.steps();
        assert_eq!((local(&t), t.item(id).away.is_some(), t.count("cancel")), (vec![1, 3], true, 1));
    }
}

#[test]
fn a_job_cancelled_before_it_is_started_gives_the_row_back_only_with_all_its_credits() {
    for (at, make) in KINDS.into_iter().enumerate() {
        for (returned, comes_back) in [(90, true), (89, false)] {
            let (mut t, id, _) = sent(&format!("unstarted-{at}-{returned}"), make);
            t.pack(id);
            t.run(At::Step(id));
            let files = created(&t);
            t.fake.takes.borrow_mut().push_back(Ok(files));
            t.run(At::Step(id));
            assert!(t.away(id).job.is_some() && t.away(id).phase == Phase::Sending);
            cancel(&mut t.s, id);
            t.fake.views.borrow_mut().push_back(Ok(View { returned, ..view(State::Cancelled, 1) }));
            t.settle();
            t.run(At::Word(id));
            t.steps();
            assert_eq!(t.item(id).away.is_none(), comes_back, "{at} {returned}");
            let status = if comes_back { Status::Stopped } else { t.item(id).status };
            assert_eq!(t.item(id).status, status);
            assert!(comes_back || t.item(id).status != Status::Waiting);
        }
    }
}

const UNKNOWN: &str = "The cloud does not know this job any more, so nobody can say whether it was made and paid for. \
                       Look at your credits before you make it again.";

/// The files are sent, and the answer to `start` was lost.
fn unanswered(name: &str, make: Make) -> (Stage, u64, Item) {
    let (mut t, id, was) = sent(name, make);
    t.pack(id);
    let files = created(&t);
    t.fake.takes.borrow_mut().push_back(Ok(files));
    t.fake.views.borrow_mut().push_back(Err(Refused::Unreachable("the request timed out".into())));
    t.steps();
    assert_eq!((t.count("start"), t.item(id).status, local(&t)), (1, Status::Running, vec![1, 3]));
    (t, id, was)
}

/// A cloud row that says it is unknown what became of it. Nothing but a press makes it here.
fn is_unknown_until_a_press(t: Stage, id: u64, was: &Item) {
    is_here_after_a_press(t, id, was, (Status::Failed, Some(UNKNOWN)));
}

fn is_here_after_a_press(mut t: Stage, id: u64, was: &Item, ended: (Status, Option<&str>)) {
    for _ in 0..2 {
        assert_eq!((local(&t), t.error(id)), (vec![1, 3], ended));
        let said: Vec<_> = t.s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect();
        assert!(!said.iter().any(|said| said.contains("cost nothing")), "{said:?}");
        queue::retry_failed(&mut t.s);
        t.later();
        assert_eq!((local(&t), t.due()), (vec![1, 3], vec![]));
        t = starts_again(t);
    }
    let here = format!("queue-cloud-here-{id}");
    let keys = row_of(&mut t, id).0;
    assert!(keys.contains(&here) && keys.contains(&format!("queue-remove-{id}")), "{keys:?}");
    row_after(&mut t, id, &[&here]);
    t.settle();
    for _ in 0..2 {
        let item = t.item(id);
        assert_eq!((ids(&t), item.status, item.away.is_none()), (vec![1, 3, id], Status::Waiting, true));
        assert_eq!((&item.text, &item.params, &item.error), (&was.text, &was.params, &None));
        let chapters = |item: &Item| t.s.queue.chapters(item).map(|chapters| (*chapters).clone());
        assert_eq!(chapters(item), was.book.as_ref().map(|_| long()["chapters"].clone()));
        assert!(t.log().is_empty());
        t = starts_again(t);
    }
}

/// The start was not answered, and the server confirms the cancel.
fn cancelled_unanswered(name: &str, make: Make, returned: u32) -> (Stage, u64, Item) {
    let (mut t, id, was) = unanswered(name, make);
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(View { returned, ..view(State::Cancelled, 2) }));
    t.settle();
    t.run(At::Word(id));
    t.steps();
    t.later();
    t.steps();
    if t.due().contains(&At::Word(id)) {
        t.fake.received.borrow_mut().push_back(Ok(()));
        t.run(At::Word(id));
    }
    assert_eq!((t.count("cancel"), t.away(id).returned), (1, returned));
    (t, id, was)
}

#[test]
fn a_row_cancelled_after_an_unanswered_start_is_made_here_by_a_press_when_all_its_credits_are_back() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (t, id, was) = cancelled_unanswered(&format!("cancelled-unanswered-{at}"), make, 90);
        is_here_after_a_press(t, id, &was, (Status::Stopped, None));
    }
    let (mut t, id, _) = cancelled_unanswered("cancelled-unanswered-89", book, 89);
    assert_eq!((t.error(id), t.away(id).was.is_none()), ((Status::Stopped, None), true));
    let keys = row_of(&mut t, id).0;
    assert!(!keys.contains(&format!("queue-cloud-here-{id}")), "{keys:?}");
}

#[test]
fn a_row_whose_start_was_not_answered_never_waits_here_by_itself() {
    for (at, make) in KINDS.into_iter().enumerate() {
        for is_restarted in [false, true] {
            for is_cancelled in [false, true] {
                for refusal in [Refused::NotFound, Refused::Revoked] {
                    let what = format!("unanswered-{at}-{is_restarted}-{is_cancelled}-{refusal:?}");
                    if refusal == Refused::Revoked && !is_cancelled {
                        continue;
                    }
                    let (mut t, id, was) = unanswered(&what, make);
                    if is_restarted {
                        t = starts_again(t);
                        let taken = Created { uploads: vec![], ..created(&t) };
                        t.fake.takes.borrow_mut().push_back(Ok(taken));
                    }
                    if is_cancelled {
                        cancel(&mut t.s, id);
                        t.fake.views.borrow_mut().push_back(Err(refusal));
                        t.settle();
                        t.run(At::Word(id));
                    } else {
                        t.fake.views.borrow_mut().push_back(Err(refusal));
                        t.later();
                    }
                    t.steps();
                    t.later();
                    t.steps();
                    is_unknown_until_a_press(t, id, &was);
                }
            }
        }
    }
}

#[test]
fn a_job_that_the_server_does_not_take_again_after_its_start_is_unknown_too() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (t, id, was) = unanswered(&format!("untaken-{at}"), make);
        let mut t = starts_again(t);
        t.fake.takes.borrow_mut().push_back(Err(Refused::PriceChanged));
        t.steps();
        t.fake.views.borrow_mut().push_back(Err(Refused::NotFound));
        t.run(At::Word(id));
        t.steps();
        assert_eq!(t.count("cancel"), 1);
        t.fake.log.borrow_mut().clear();
        is_unknown_until_a_press(t, id, &was);
    }
}

#[test]
fn a_job_is_started_only_once_the_file_says_so() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, _) = sent(&format!("start-unsaved-{at}"), make);
        t.pack(id);
        t.run(At::Step(id));
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        t.run(At::Step(id));
        t.is_disk_full = true;
        t.steps();
        assert_eq!((t.count("put"), t.count("start")), ([2, 2, 3, 4][at], 0));
        assert_eq!(t.away(id).held.as_deref(), Some(crate::i18n::t("setup.reason_sentence.disk").as_str()));
        t.is_disk_full = false;
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.later();
        t.steps();
        assert_eq!((t.count("start"), t.away(id).phase), (1, Phase::Starting));
    }
}

#[test]
fn a_restart_before_the_first_save_has_the_waiting_row_and_nothing_is_sent() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, was) = three(&format!("unsaved-{at}"), make);
        press(&mut t, id);
        let mut t = starts_again(t);
        t.steps();
        assert_eq!((ids(&t), local(&t), t.item(id).status), (vec![1, 2, 3], vec![1, 2, 3], Status::Waiting));
        assert_eq!((&t.item(id).params, t.log().len()), (&was.params, 0));
        assert_eq!(t.s.queue.chapters(t.item(id)).is_some(), was.book.is_some());
    }
}

#[test]
fn a_restart_while_a_row_is_packed_goes_on_with_the_one_cloud_row() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (t, id, was) = sent(&format!("packing-{at}"), make);
        let file: serde_json::Value = serde_json::from_str(&t.folder.path().read_to_string().unwrap()).unwrap();
        assert_eq!(file["version"], 1);
        let lines: Vec<_> = file["items"].as_array().unwrap().iter().filter(|line| line["id"] == id).collect();
        let makes = serde_json::to_value(was.kind).unwrap();
        assert_eq!((lines.len(), &lines[0]["kind"], &lines[0]["makes"]), (1, &json!("cloud"), &makes));
        let (reference, parts) = (t.away(id).reference.clone(), t.away(id).parts);
        let mut t = starts_again(t);
        assert_eq!((ids(&t), local(&t)), (vec![1, 2, 3], vec![1, 3]));
        t.settle();
        start(&mut t, id);
        let job = t.fake.jobs.borrow()[0].clone();
        assert_eq!((job.r#ref, job.parts.len(), job.credits), (reference, parts as usize, 90));
    }
}

#[test]
fn a_row_that_comes_back_after_a_restart_keeps_its_content_and_its_reason() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (t, id, was) = sent(&format!("back-{at}"), make);
        let mut t = starts_again(t);
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(Refused::NoCredits { balance: 3 }));
        t.steps();
        let item = t.item(id);
        assert_eq!((item.status, &item.params, item.away.is_none()), (Status::Failed, &was.params, true));
        assert_eq!(t.s.queue.chapters(item), was.book.and_then(|book| book.chapters));
        let t = starts_again(t);
        let why = "Not sent to the cloud, and it cost nothing. Not enough credits: you have 3.";
        assert_eq!((local(&t), t.error(id)), (vec![1, 2, 3], (Status::Failed, Some(why))));
        assert_eq!(t.s.queue.chapters(t.item(id)).is_some(), was.kind == Kind::Book);
    }
}

#[test]
fn a_restart_after_the_server_took_the_job_and_before_a_save_asks_for_the_same_job() {
    for (at, make) in KINDS.into_iter().enumerate() {
        let (mut t, id, _) = sent(&format!("taken-{at}"), make);
        t.pack(id);
        t.run(At::Step(id));
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        let _lost = t.work(At::Step(id));
        let first = t.fake.jobs.borrow()[0].r#ref.clone();
        let mut t = starts_again(t);
        assert_eq!((ids(&t), local(&t), t.item(id).status), (vec![1, 2, 3], vec![1, 3], Status::Running));
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.steps();
        assert_eq!(local(&t), [1, 3], "nobody knows here whether there is a job");
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.later();
        t.steps();
        assert_eq!((t.fake.jobs.borrow()[0].r#ref.as_str(), t.count("start")), (first.as_str(), 1));
        assert_eq!(local(&t), [1, 3]);
    }
}

#[test]
fn the_pause_for_memory_ends_once_the_row_is_gone_or_back() {
    let paused = |name: &str| {
        let (mut t, id, _) = three(name, text);
        t.s.queue.started(id);
        t.s.queue.out_of_memory(id, "It did not fit.".into());
        t.settle();
        assert!(t.s.queue.paused_why().is_some() && t.item(id).error.is_some());
        press(&mut t, id);
        t.settle();
        assert!(t.s.queue.paused_why().is_some());
        (t, id)
    };
    let (mut t, id) = paused("memory-back");
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Err(offline()));
    t.steps();
    assert_eq!((t.item(id).status, &t.item(id).error), (Status::Failed, &None));
    assert_eq!((t.s.queue.paused, t.s.queue.paused_why()), (false, None));
    let (mut t, id) = paused("memory-cancelled");
    cancel(&mut t.s, id);
    t.pack(id);
    assert_eq!((t.item(id).status, t.s.queue.paused), (Status::Stopped, false));
    let (mut t, id) = paused("memory-by-user");
    t.s.queue.set_paused(false);
    t.s.queue.set_paused(true);
    cancel(&mut t.s, id);
    t.pack(id);
    assert_eq!((t.item(id).status, t.s.queue.paused), (Status::Stopped, true), "the user's own pause stays");
    let (mut t, id) = paused("memory-gone");
    start(&mut t, id);
    assert_eq!((t.s.queue.paused, t.s.queue.paused_why()), (false, None));
}

#[test]
fn a_row_whose_job_ran_out_of_time_before_its_start_keeps_what_it_was() {
    let codes = ["not_started", "no_card"];
    let cases = codes.into_iter().flat_map(|code| KINDS.into_iter().map(move |make| (code, make)));
    for (at, (code, make)) in cases.enumerate() {
        let (mut t, id, was) = unanswered(&format!("late-start-{at}"), make);
        let error = Some(Fault { code: code.into(), message: String::new() });
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 90, error, ..view(State::Failed, 2) }));
        t.later();
        t.steps();
        assert_eq!((t.item(id).status, t.away(id).returned), (Status::Failed, 90));
        let is_kept = t.away(id).was.as_ref().is_some_and(|kept| kept.params == was.params);
        assert!(is_kept && t.item(id).may_be_made_here(), "{at}");
    }
}

#[test]
fn a_row_that_got_no_graphics_card_says_so_and_can_be_made_here() {
    let (mut t, id, was) = sent("no-card", text);
    start(&mut t, id);
    t.hears(Ok(vec![View { charged: 0, ..view(State::Starting, 2) }]));
    let error = Some(Fault { code: "no_card".into(), message: String::new() });
    let all = t.away(id).credits;
    t.hears(Ok(vec![View { error, charged: 0, returned: all, balance: 100, ..view(State::Failed, 3) }]));
    let said = queue::view::meta(&t.s, t.item(id));
    let why = "No graphics card became free in time, so the job did not start. · Nothing was charged.";
    assert!(said.ends_with(why), "{said}");
    assert_eq!((t.item(id).status, t.s.cloud.balance), (Status::Failed, Some(100)));
    queue::make_here(&mut t.s, id);
    assert_eq!((t.item(id).status, &t.item(id).params), (Status::Waiting, &was.params));
}

#[test]
fn a_row_that_comes_back_is_started_here_only_by_a_press_on_it() {
    let ends: [fn(&mut Stage, u64); 3] = [
        |t, id| {
            cancel(&mut t.s, id);
            t.pack(id);
        },
        |t, id| {
            t.pack(id);
            t.fake.takes.borrow_mut().push_back(Err(Refused::NoCredits { balance: 3 }));
            t.steps();
        },
        |t, id| {
            t.pack(id);
            t.fake.takes.borrow_mut().push_back(Err(Refused::PriceChanged));
            t.steps();
        },
    ];
    for (at, make) in KINDS.into_iter().enumerate() {
        for (end, ends) in ends.into_iter().enumerate() {
            let (mut t, id, _) = sent(&format!("pumped-{at}-{end}"), make);
            for other in [1, 3] {
                t.s.queue.remove(other);
            }
            ends(&mut t, id);
            t.settle();
            let (was, asked) = (t.item(id).clone(), t.s.shell.asked.as_ref().unwrap().len());
            assert!(was.away.is_none() && was.unsent.is_some() == (end > 0));
            for _ in 0..2 {
                assert!(!queue::pump(&mut t.s), "{at} {end}");
                queue::retry_failed(&mut t.s);
            }
            assert_eq!((t.item(id), t.s.shell.asked.as_ref().unwrap().len()), (&was, asked), "{at} {end}");
            let other = text(&mut t);
            t.s.queue.started(other);
            assert_eq!(t.item(id), &was, "another one that starts takes no reason away");
            queue::retry(&mut t.s, id);
            assert_eq!((t.item(id).status, &t.item(id).unsent), (Status::Waiting, &None));
            t.s.queue.stopped(other);
            assert!(was.kind != Kind::Speak || queue::pump(&mut t.s), "nothing else held it back");
        }
    }
}

#[test]
fn a_training_is_not_made_here_beside_another_one_of_its_voice() {
    let (mut t, id, _) = cancelled_unanswered("second-training", training, 90);
    let row = t.item(id).away.as_ref().and_then(|away| away.was.as_deref()).unwrap().clone();
    let other = t.s.queue.add_job(NewJob { kind: Kind::Train, method: "train.start", ..job_of("Anna") }, 0.0);
    queue::make_here(&mut t.s, id);
    assert!(t.item(id).away.is_some());
    t.s.queue.remove(other);
    queue::make_here(&mut t.s, id);
    assert_eq!((t.item(id).status, &t.item(id).params), (Status::Waiting, &row.params));
}

#[test]
fn a_row_in_the_cloud_is_not_before_one_that_waits_here() {
    let (t, ..) = sent("in-line", text);
    let place = |id| queue::view::where_it_waits(&t.s, id);
    assert!(place(1).starts_with(&crate::i18n::t("book.in_queue")), "{}", place(1));
    assert!(place(3).starts_with(&tf("queue.in_line", &[("n", &1)])), "{}", place(3));
}

#[test]
fn a_row_whose_file_changed_while_it_was_sent_is_here_again_with_all_its_credits() {
    let cases: [(Make, &'static str, &str, &str); 2] = [
        (dub, "media.mp4", "films/Our Film.mp4", "cloud.media_changed"),
        (training, "data-01.wav", "voices/anna/dataset/part1.wav", "cloud.recordings_changed"),
    ];
    for (make, name, path, why) in cases {
        let (mut t, id, was) = sent(&format!("changed-{name}"), make);
        t.pack(id);
        let files = created(&t);
        t.fake.takes.borrow_mut().push_back(Ok(files));
        let file = t.folder.dir().join(path);
        t.fake.meanwhile = RefCell::new(Some((name, Box::new(move || file.write("another one").unwrap()))));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 90, ..view(State::Cancelled, 2) }));
        t.steps();
        assert_eq!((local(&t), t.count("start")), (vec![1, 3], 0), "{name}");
        t.s.shell.toasts.clear();
        t.run(At::Word(id));
        is_back(&t, &was, Some(&crate::i18n::t(why)));
        assert_eq!((t.count("start"), t.count("cancel")), (0, 1), "{name}");
    }
}
