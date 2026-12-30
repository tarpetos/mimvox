use super::super::super::{add_rest, grouped, has_rest, rest, tn};
use super::*;
use crate::ui::queue::Phase::*;

pub(super) const PRICE: Offer = Offer { tier: 1, workers: 2, cards: 1, credits: 90, about_s: 1.0 };

pub(super) fn params(chapters: usize) -> serde_json::Value {
    let mut all: Vec<_> =
        (1..=chapters).map(|n| json!({ "title": format!("Part {n}"), "text": format!("Text {n}.") })).collect();
    all.insert(1, json!({ "title": "Blank", "text": "* * *" }));
    json!({ "title": "The Book", "voice_id": "anna", "model": "auto", "output_format": "mp3", "chapters": all })
}

fn title() -> queue::New {
    queue::New { kind: Kind::Book, params: json!(null), ..new("The Book") }
}

/// A book that is being packed. Its second chapter in the request has no words.
pub(super) fn added_as(name: &str, params: serde_json::Value) -> (Stage, u64) {
    let mut t = Stage::new(&format!("book-{name}"));
    let id = add(&mut t.s, title(), pack::book(params, "zonos"), &PRICE).expect("a book is taken");
    t.settle();
    (t, id)
}

pub(super) fn added(name: &str, chapters: usize) -> (Stage, u64) {
    added_as(name, params(chapters))
}

/// The same with its job started.
fn started_as(name: &str, params: serde_json::Value) -> (Stage, u64) {
    let (mut t, id) = added_as(name, params);
    start(&mut t, id);
    (t, id)
}

pub(super) fn start(t: &mut Stage, id: u64) {
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
    t.steps();
    t.fake.log.borrow_mut().clear();
}

fn started(name: &str, chapters: usize) -> (Stage, u64) {
    started_as(name, params(chapters))
}

/// The chapter at this place in the request.
fn chapter(at: usize) -> Made {
    file(&format!("out-{at:04}.mp3"), &format!("sound {at}"))
}

pub(super) fn with(state: State, seq: u64, places: &[usize]) -> View {
    View { results: places.iter().map(|at| chapter(*at)).collect(), next: seq, ..view(state, seq) }
}

pub(super) fn ended(state: State, seq: u64, places: &[usize]) -> View {
    let error = (state == State::Failed).then(|| Fault { code: "timeout".into(), message: String::new() });
    View { returned: 60, error, ..with(state, seq, places) }
}

pub(super) fn folder(t: &Stage, name: &str) -> Vec<(String, String)> {
    let folder = t.folder.dir().join("outputs").join("books").child(name).unwrap();
    let mut files: Vec<_> = folder
        .read_dir()
        .into_iter()
        .flatten()
        .map(|(path, entry)| (entry.file_name().into_string().unwrap(), path.read_to_string().unwrap()))
        .collect();
    files.sort();
    files
}

fn chapters(t: &Stage) -> Vec<String> {
    folder(t, "The Book").into_iter().map(|(name, _)| name).collect()
}

fn hears(t: &mut Stage, view: View) {
    t.hears(Ok(vec![view]));
    t.steps();
}

/// The request that was held before the results were to be listed again.
fn ends_old_wait(t: &mut Stage) {
    t.hears(Ok(vec![]));
}

/// What the row says under the title.
fn says(t: &Stage, id: u64) -> String {
    queue::view::meta(&t.s, t.item(id))
}

#[test]
fn a_book_is_sent_with_a_part_for_each_chapter() {
    let mut t = Stage::new("book-sent");
    let id = add(&mut t.s, title(), pack::book(params(2), "zonos"), &PRICE).unwrap();
    t.settle();
    t.pack(id);
    t.run(At::Step(id));
    t.fake.takes.borrow_mut().push_back(Ok(created()));
    let _ = t.work(At::Step(id));
    let job = t.fake.jobs.borrow().first().unwrap().clone();
    assert_eq!((job.kind, job.parts, job.credits), (JobKind::Book, vec![6 + 7, 6 + 7], 90));
    assert_eq!((t.away(id).parts, &t.item(id).params), (2, &json!(null)));
    assert!(!t.saved.to_string().contains("Text 1"), "the queue's file has no text of a book");
}

#[test]
fn chapters_land_in_the_folder_as_they_arrive() {
    let (mut t, id) = started("arrive", 3);
    hears(&mut t, with(State::Making, 2, &[2]));
    assert_eq!(folder(&t, "The Book"), [("02 - Part 2.mp3".to_owned(), "sound 2".to_owned())]);
    let place = t.folder.dir().join("outputs").join("books").join("The Book");
    assert_eq!(t.item(id).path.as_deref(), Some(place.as_path()));
    assert_eq!((t.away(id).phase, t.item(id).status), (Making, Status::Running));
    hears(&mut t, with(State::Making, 3, &[0]));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
    assert_eq!(t.away(id).have, ["out-0002.mp3", "out-0000.mp3"]);
    assert_eq!(t.count("get"), 2);
}

#[test]
fn a_finished_book_is_its_folder_and_is_reported_once_the_queue_is_saved() {
    let (mut t, id) = started("done", 2);
    t.hears(Ok(vec![with(State::Done, 2, &[0, 2])]));
    t.is_disk_full = true;
    t.steps();
    assert_eq!((t.error(id), t.item(id).duration_s, &t.item(id).play), ((Status::Done, None), 0.0, &None));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
    assert!(t.item(id).path.as_ref().unwrap().is_dir());
    assert!(t.away(id).unreported && t.due().is_empty() && t.away_folder(id).exists());

    t.is_disk_full = false;
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.settle();
    t.run(At::Word(id));
    assert_eq!((t.count("received job-1"), t.away(id).unreported), (1, false));
    assert!(!t.away_folder(id).exists() && t.outputs() == ["books"]);
}

#[test]
fn a_book_that_was_placed_and_not_saved_is_not_placed_twice_after_a_crash() {
    let (mut t, id) = started("crash", 2);
    t.settle();
    t.is_disk_full = true;
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    assert_eq!(t.item(id).status, Status::Done);
    let mut t = t.crashed();
    assert_eq!(t.item(id).status, Status::Running);
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 0));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
    assert!(folder(&t, "The Book (2)").is_empty());
}

#[test]
fn after_a_restart_only_what_is_missing_is_fetched() {
    let (mut t, id) = started("restart", 3);
    hears(&mut t, with(State::Making, 2, &[0, 2]));
    let mut t = t.restarted();
    t.folder.dir().join("outputs/books/The Book/01 - Part 1.mp3").remove_file().unwrap();
    hears(&mut t, with(State::Done, 3, &[0, 2, 3]));
    assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 2));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3", "03 - Part 3.mp3"]);
}

#[test]
fn a_chapter_that_was_cut_off_is_fetched_again() {
    let (mut t, id) = started("cut", 2);
    t.away_folder(id).join("out-0000.mp3").write("sou").unwrap();
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    assert_eq!(t.item(id).status, Status::Done);
    assert_eq!(folder(&t, "The Book")[0].1, "sound 0");
}

#[test]
fn a_book_that_fails_part_way_keeps_its_chapters_and_says_how_many() {
    let (mut t, id) = started("fails", 5);
    hears(&mut t, with(State::Making, 2, &[0]));
    t.hears(Ok(vec![ended(State::Failed, 3, &[3])]));
    assert_eq!((t.item(id).status, cancellable(&t.s, id)), (Status::Running, false), "a chapter is still to come");
    t.steps();
    assert_eq!(t.item(id).status, Status::Failed);
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "03 - Part 3.mp3"]);
    assert!(t.item(id).path.as_ref().unwrap().is_dir());
    is_told(&mut t, id);
    let said = "Anna · zonos · This took too long in the cloud. 2 of 5 chapters arrived. · 60 credits came back";
    assert_eq!(says(&t, id).replace(&crate::ui::speak::model_label(&t.s, "zonos"), "zonos"), said);
    assert_eq!((t.count("received"), t.count("cancel")), (1, 0));
    assert_eq!(kept(&t, id), ["placed.json", "recipe.json"], "what the rest is made from");
    queue::remove(&mut t.s, id);
}

#[test]
fn every_page_of_a_failed_book_is_fetched() {
    let (mut t, id) = started("pages", 4);
    hears(&mut t, View { more: true, ..ended(State::Failed, 2, &[0]) });
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Wait]));
    hears(&mut t, ended(State::Failed, 2, &[2, 3]));
    assert_eq!((t.item(id).status, chapters(&t).len()), (Status::Failed, 3));
}

#[test]
fn a_cancelled_book_keeps_what_was_made() {
    let (mut t, id) = started("cancel", 5);
    hears(&mut t, with(State::Making, 2, &[0]));
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(ended(State::Cancelled, 3, &[2])));
    t.run(At::Word(id));
    t.steps();
    assert_eq!(t.error(id), (Status::Stopped, None));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
    assert_eq!((t.count("cancel"), t.away(id).returned, t.away(id).unreported), (1, 60, true));
    is_told(&mut t, id);
    assert!(says(&t, id).ends_with("Stopped · 2 of 5 chapters arrived. · 60 credits came back"), "{}", says(&t, id));
    assert_eq!(rest(&t.s, id).unwrap().parts.len(), 3);
    assert!(has_rest(&t.s, t.item(id)));
}

#[test]
fn a_book_that_ends_without_a_chapter_counts_none() {
    let (mut t, id) = started("none", 5);
    hears(&mut t, ended(State::Failed, 2, &[]));
    assert_eq!(t.error(id), (Status::Failed, Some("This took too long in the cloud.")));
    assert_eq!((&t.item(id).path, t.outputs()), (&None, vec![]));
}

#[test]
fn the_chapters_of_one_part_are_counted_too() {
    let mut one = params(4);
    one["m4b"] = json!(true);
    let (mut t, id) = started_as("whole", one);
    assert_eq!(t.away(id).parts, 1);
    hears(&mut t, with(State::Making, 2, &[0, 2]));
    hears(&mut t, ended(State::Failed, 3, &[]));
    assert!(says(&t, id).contains("This took too long in the cloud. 2 of 4 chapters arrived."));
    is_told(&mut t, id);
    assert!(!has_rest(&t.s, t.item(id)), "one part is made and paid as a whole");
}

#[test]
fn the_whole_book_in_one_file_stands_beside_its_chapters() {
    let mut one = params(1);
    one["m4b"] = json!(true);
    let (mut t, id) = started_as("m4b", one);
    let mut view = with(State::Done, 2, &[0]);
    view.results.push(file("book.m4b", "all of it"));
    hears(&mut t, view);
    assert_eq!(
        (t.item(id).status, chapters(&t)),
        (Status::Done, vec!["01 - Part 1.mp3".into(), "The Book.m4b".into()])
    );
}

#[test]
fn one_damaged_chapter_neither_cancels_the_book_nor_holds_up_the_others() {
    let (mut t, id) = started("damaged", 3);
    t.hears(Ok(vec![with(State::Making, 2, &[0, 2])]));
    t.fake.troubles.borrow_mut().push_back(Trouble::NotTheFile);
    t.run(At::Step(id));
    t.run(At::Step(id));
    assert_eq!(chapters(&t), ["02 - Part 2.mp3"], "the other one goes first");
    t.fake.troubles.borrow_mut().push_back(Trouble::NotTheFile);
    t.run(At::Step(id));
    assert_eq!(t.away(id).held.as_deref(), Some("The result arrived damaged."));
    assert_eq!((t.count("cancel"), t.away(id).cancelling, &t.away(id).fault), (0, false, &None));
    t.later();
    ends_old_wait(&mut t);
    hears(&mut t, with(State::Making, 2, &[0, 2]));
    hears(&mut t, with(State::Done, 3, &[3]));
    assert_eq!((t.item(id).status, chapters(&t).len()), (Status::Done, 3));
}

#[test]
fn a_chapter_that_the_store_does_not_give_never_cancels_the_book() {
    type Case = (fn() -> Trouble, usize, &'static str);
    let troubles: [Case; 4] = [
        (|| Trouble::Answered(404), 2, "The cloud no longer has the result."),
        (|| Trouble::LinkRefused, 2, "The cloud cannot be reached. It will be asked again."),
        (|| Trouble::NotAllowed, 1, "Something went wrong with the cloud job."),
        (|| Trouble::Offline("no"), 1, "The cloud cannot be reached. It will be asked again."),
    ];
    for (trouble, times, said) in troubles {
        let (mut t, id) = started("gone", 2);
        for _ in 0..times {
            t.hears(Ok(vec![with(State::Making, 2, &[0])]));
            t.fake.troubles.borrow_mut().push_back(trouble());
            t.run(At::Step(id));
            if times > 1 {
                ends_old_wait(&mut t);
            }
        }
        assert_eq!((t.away(id).held.as_deref(), t.away(id).cancelling), (Some(said), false));
        t.later();
        if times > 1 {
            t.hears(Ok(vec![with(State::Making, 2, &[0])]));
        }
        t.steps();
        assert_eq!((chapters(&t).len(), t.count("cancel")), (1, 0), "{said}");
    }
}

#[test]
fn a_folder_that_cannot_be_written_holds_the_book_and_it_goes_on_later() {
    let (mut t, id) = started("full", 2);
    let outputs = t.folder.dir().join("outputs");
    outputs.write("a file in the folder's place").unwrap();
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    assert_eq!(t.away(id).held.as_deref(), Some("The result cannot be saved. Check the free disk space."));
    assert_eq!((t.item(id).status, t.count("get"), t.count("received")), (Status::Running, 1, 0));
    assert!(super::super::super::can_discard(&t.s, id) && !cancellable(&t.s, id));
    outputs.remove_file().unwrap();
    t.later();
    t.steps();
    assert_eq!((t.item(id).status, t.count("get")), (Status::Done, 2), "the first chapter is not fetched again");
}

#[test]
fn a_held_book_that_is_removed_leaves_with_its_work_folder_and_keeps_its_chapters() {
    let (mut t, id) = started("discard", 2);
    hears(&mut t, with(State::Making, 2, &[0]));
    assert!(!super::super::super::can_discard(&t.s, id));
    t.fake.troubles.borrow_mut().push_back(Trouble::Unwritable);
    hears(&mut t, with(State::Done, 3, &[2]));
    queue::remove(&mut t.s, id);
    assert!(t.s.queue.get(id).is_none() && !t.away_folder(id).exists());
    assert_eq!((chapters(&t), t.count("received")), (vec!["01 - Part 1.mp3".to_owned()], 0));
}

#[test]
fn a_finished_job_with_too_few_chapters_is_listed_once_more_and_then_fails() {
    let (mut t, id) = started("short", 3);
    hears(&mut t, with(State::Done, 2, &[0]));
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Wait]));
    hears(&mut t, with(State::Done, 2, &[0]));
    assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")));
    assert!(says(&t, id).ends_with("The cloud no longer has the result. 1 of 3 chapters arrived."));
    assert!(!t.away(id).unreported, "the server keeps what it has");
}

#[test]
fn a_finished_book_whose_results_expired_says_so_and_keeps_what_is_here() {
    let gone = "The cloud no longer has the result.";
    for (here, said, files) in [
        (vec![], gone.to_owned(), vec![]),
        (vec![0, 2], format!("{gone} 2 of 3 chapters arrived."), vec!["01 - Part 1.mp3", "02 - Part 2.mp3"]),
    ] {
        let (mut t, id) = started("expired", 3);
        hears(&mut t, with(State::Making, 2, &here));
        let mut t = t.restarted();
        for _ in 0..2 {
            hears(&mut t, with(State::Done, 3, &[]));
        }
        assert_eq!(t.item(id).status, Status::Failed);
        assert!(says(&t, id).ends_with(&said), "{}", says(&t, id));
        assert_eq!((chapters(&t), t.away(id).unreported), (files.iter().map(|f| f.to_string()).collect(), false));
    }
}

#[test]
fn one_bad_result_name_does_not_end_a_book() {
    for state in [State::Making, State::Done] {
        let (mut t, id) = started("bad-name", 2);
        let mut view = with(state, 2, &[0, 2]);
        view.results.insert(1, file("../out-0001.mp3", "elsewhere"));
        hears(&mut t, view);
        assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
        assert_eq!((t.count("cancel"), t.away(id).cancelling, &t.away(id).fault), (0, false, &None));
        if state == State::Making {
            hears(&mut t, with(State::Done, 3, &[]));
        }
        assert_eq!(t.error(id), (Status::Done, None));
    }
}

#[test]
fn a_book_that_the_server_no_longer_knows_keeps_its_chapters() {
    let (mut t, id) = started("unknown", 3);
    hears(&mut t, with(State::Making, 2, &[0]));
    let mut t = t.restarted();
    // Whole, and never placed.
    t.away_folder(id).join("out-0002.mp3").write("sound 2").unwrap();
    t.hears(Ok(vec![]));
    t.steps();
    assert!(says(&t, id).ends_with("The cloud no longer has the result. 2 of 3 chapters arrived."));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
}

#[test]
fn a_chapter_that_left_the_folder_before_the_end_is_fetched_again() {
    let (mut t, id) = started("left", 2);
    hears(&mut t, with(State::Making, 2, &[0]));
    t.folder.dir().join("outputs/books/The Book/01 - Part 1.mp3").remove_file().unwrap();
    hears(&mut t, with(State::Done, 3, &[2]));
    assert_eq!((t.item(id).status, chapters(&t).len()), (Status::Running, 1));
    hears(&mut t, with(State::Done, 3, &[0, 2]));
    assert_eq!((t.item(id).status, chapters(&t).len()), (Status::Done, 2));
}

#[test]
fn a_failed_book_that_was_not_saved_is_not_placed_twice_after_a_crash() {
    let (mut t, id) = started("fail-crash", 3);
    t.settle();
    t.is_disk_full = true;
    hears(&mut t, ended(State::Failed, 2, &[0, 2]));
    assert_eq!(t.item(id).status, Status::Failed);
    let mut t = t.crashed();
    hears(&mut t, ended(State::Failed, 2, &[0, 2]));
    assert_eq!((t.item(id).status, t.count("get")), (Status::Failed, 0));
    assert_eq!(chapters(&t), ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
}

#[test]
fn a_lost_book_whose_folder_cannot_be_written_can_be_removed() {
    let (t, id) = started("lost", 2);
    let mut t = t.restarted();
    t.away_folder(id).join("out-0000.mp3").write("sound 0").unwrap();
    t.folder.dir().join("outputs").write("a file in the folder's place").unwrap();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!(t.away(id).held.as_deref(), Some("The result cannot be saved. Check the free disk space."));
    queue::remove(&mut t.s, id);
    assert!(t.s.queue.get(id).is_none());
}

#[test]
fn a_book_that_was_being_packed_at_the_last_exit_says_so_and_costs_nothing() {
    let mut t = Stage::new("book-packing");
    let id = add(&mut t.s, title(), pack::book(params(2), "zonos"), &PRICE).unwrap();
    t.settle();
    let t = t.restarted();
    let said = "The book was not sent, and it cost nothing. Start it again in the Book tab.";
    assert_eq!((t.error(id), t.due()), ((Status::Failed, Some(said)), vec![]));
    assert!(t.log().is_empty() && t.exports() == 0);
}

#[test]
fn a_book_whose_packing_the_engine_did_not_live_to_end_is_packed_again() {
    let (mut t, id) = added("engine-exit", 2);
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    t.settle();
    assert_eq!((t.error(id), t.exports()), ((Status::Running, None), 2));
    start(&mut t, id);
    assert_eq!((t.away(id).phase, t.away(id).parts), (Starting, 2));
    assert!(t.s.cloud.desk.seen(t.item(id)).unwrap().unpacked.is_none(), "the text is not kept for longer");
}

#[test]
fn a_book_that_the_cloud_cannot_make_is_not_added() {
    let mut t = Stage::new("book-unfit");
    let of = |text: String, format: &str| json!({ "voice_id": "anna", "output_format": format, "chapters": [{ "title": "", "text": text }] });
    let mut cast = params(2);
    cast["voices"] = json!({ "men": "anna", "women": null });
    for params in [of("...".into(), "mp3"), cast] {
        assert!(add(&mut t.s, title(), pack::book(params, "zonos"), &PRICE).is_none());
    }
    assert!(t.s.queue.items.is_empty() && t.exports() == 0);
    assert!(add(&mut t.s, title(), pack::book(of("a".repeat(200_000), "wav"), "zonos"), &PRICE).is_some());
}

/// The files of the item's work folder.
fn kept(t: &Stage, id: u64) -> Vec<String> {
    let entries = t.away_folder(id).read_dir().into_iter().flatten();
    let mut names: Vec<_> = entries.map(|(_, entry)| entry.file_name().into_string().unwrap()).collect();
    names.sort();
    names
}

/// The server hears that what it made is here.
fn is_told(t: &mut Stage, id: u64) {
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
}

/// Five chapters, and the job failed after three.
fn three_of_five(name: &str) -> (Stage, u64) {
    let (mut t, id) = started(name, 5);
    hears(&mut t, with(State::Making, 2, &[0, 2, 3]));
    hears(&mut t, ended(State::Failed, 3, &[]));
    assert!(!has_rest(&t.s, t.item(id)), "the server is told first that the three are here");
    is_told(&mut t, id);
    t.fake.log.borrow_mut().clear();
    t.fake.jobs.borrow_mut().clear();
    assert!(has_rest(&t.s, t.item(id)));
    (t, id)
}

fn sends_rest(t: &mut Stage, id: u64) {
    let draft = rest(&t.s, id).expect("there is a rest");
    assert_eq!(add_rest(&mut t.s, id, draft, &PRICE), Some(id));
    t.settle();
}

fn takes_rest(t: &mut Stage, id: u64) {
    t.pack(id);
    t.fake.takes.borrow_mut().push_back(Ok(Created { job: "job-2".into(), ..created() }));
    t.fake.views.borrow_mut().push_back(Ok(View { job: "job-2".into(), ..view(State::Starting, 1) }));
    t.steps();
}

fn of_rest(view: View) -> View {
    View { job: "job-2".into(), ..view }
}

const ALL: [&str; 5] = ["01 - Part 1.mp3", "02 - Part 2.mp3", "03 - Part 3.mp3", "04 - Part 4.mp3", "05 - Part 5.mp3"];

#[test]
fn a_rest_that_was_not_made_does_not_say_that_the_book_cost_nothing() {
    for (at, state) in [State::Failed, State::Cancelled].into_iter().enumerate() {
        let (mut t, id) = three_of_five(&format!("rest-free-{at}"));
        sends_rest(&mut t, id);
        takes_rest(&mut t, id);
        let code = |code: &str| Some(Fault { code: code.into(), message: String::new() });
        let error = code("no_card").filter(|_| state == State::Failed);
        let returned = t.away(id).credits;
        hears(&mut t, of_rest(View { error, charged: 0, returned, ..view(state, 2) }));
        is_told(&mut t, id);
        let came = tn("cloud.came_back", returned.into(), &[("n", &grouped(returned.into()))]);
        let said = says(&t, id);
        assert!(said.ends_with(&format!("3 of 5 chapters arrived. · {came}")), "{said}");
    }
    let (mut t, id) = started("free", 5);
    let returned = t.away(id).credits;
    hears(&mut t, View { returned, ..ended(State::Failed, 2, &[]) });
    is_told(&mut t, id);
    assert!(says(&t, id).ends_with(" · Nothing was charged."), "{}", says(&t, id));
}

#[test]
fn the_rest_of_a_book_is_paid_alone_and_lands_in_the_same_folder_under_its_numbers() {
    let (mut t, id) = three_of_five("rest");
    let first = t.away(id).reference.clone();
    sends_rest(&mut t, id);
    assert_eq!((t.item(id).status, &t.item(id).error, t.s.queue.items.len()), (Status::Running, &None, 1));
    takes_rest(&mut t, id);
    let job = t.fake.jobs.borrow().first().unwrap().clone();
    assert_eq!((job.parts, t.away(id).parts), (vec![6 + 7, 6 + 7], 2), "two chapters are paid");
    assert_ne!(job.r#ref, first);
    let sent = t.away_folder(id).join("recipe.json").read_to_string().unwrap();
    assert!(sent.contains("Text 4.") && sent.contains("Text 5.") && !sent.contains("Text 1."), "{sent}");
    let sent: Recipe = serde_json::from_str(&sent).unwrap();
    assert_eq!(sent.chapters, [[4], [5]]);
    assert_eq!((&sent.params["chapters"][4]["number"], &sent.params["chapters"][5]["number"]), (&json!(4), &json!(5)));

    hears(&mut t, of_rest(with(State::Making, 2, &[5])));
    assert_eq!(chapters(&t), [&ALL[..3], &ALL[4..]].concat());
    hears(&mut t, of_rest(with(State::Done, 3, &[4])));
    assert_eq!((t.error(id), chapters(&t)), ((Status::Done, None), ALL.map(str::to_owned).to_vec()));
    assert!(folder(&t, "The Book (2)").is_empty() && !has_rest(&t.s, t.item(id)));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    assert_eq!((t.count("received job-2"), t.away_folder(id).exists()), (1, false));
}

#[test]
fn what_is_left_of_a_rest_can_be_sent_again() {
    let (mut t, id) = three_of_five("rest-twice");
    sends_rest(&mut t, id);
    takes_rest(&mut t, id);
    hears(&mut t, of_rest(with(State::Making, 2, &[4])));
    hears(&mut t, of_rest(ended(State::Failed, 3, &[])));
    assert!(says(&t, id).contains("This took too long in the cloud. 4 of 5 chapters arrived."), "{}", says(&t, id));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.run(At::Word(id));
    let draft = rest(&t.s, id).unwrap();
    assert_eq!((draft.recipe.chapters, draft.parts), (vec![vec![5]], vec![6 + 7]));
    assert_eq!(draft.recipe.params["chapters"][5]["number"], json!(5));
}

#[test]
fn chapters_that_came_first_count_wherever_the_user_put_them() {
    let (mut t, id) = three_of_five("rest-moved");
    t.folder.dir().join("outputs/books/The Book").remove_dir_all().unwrap();
    assert_eq!(rest(&t.s, id).unwrap().recipe.chapters, [[4], [5]], "a chapter that came is not paid twice");
    sends_rest(&mut t, id);
    takes_rest(&mut t, id);
    hears(&mut t, of_rest(with(State::Done, 3, &[4, 5])));
    assert_eq!((t.error(id), chapters(&t)), ((Status::Done, None), ALL[3..].iter().map(|f| f.to_string()).collect()));
}

#[test]
fn a_rest_that_was_not_paid_can_be_sent_later() {
    type End = fn(&mut Stage, u64);
    let ends: [(&str, End); 4] = [
        ("refused", |t, id| {
            t.pack(id);
            t.fake.takes.borrow_mut().push_back(Err(Refused::NoCredits { balance: 3 }));
            t.steps();
        }),
        ("cancelled", |t, id| cancel(&mut t.s, id)),
        ("cancelled-late", |t, id| {
            cancel(&mut t.s, id);
            t.settle();
            t.pack(id);
        }),
        ("unpacked", |t, id| {
            let request = t.s.shell.asked.as_ref().unwrap().len() as u64;
            let error = crate::engine::protocol::EngineError::new("io", "no");
            on_engine(&mut t.s, &EngineMsg::Response { id: request, result: Err(error) });
            t.settle();
            assert_eq!(t.item(id).status, Status::Failed);
        }),
    ];
    for (name, end) in ends {
        let (mut t, id) = three_of_five(&format!("rest-{name}"));
        sends_rest(&mut t, id);
        end(&mut t, id);
        t.settle();
        assert!(says(&t, id).contains("3 of 5 chapters arrived."), "{name}: {}", says(&t, id));
        assert!(has_rest(&t.s, t.item(id)), "{name}");
        assert_eq!(rest(&t.s, id).unwrap().recipe.chapters, [[4], [5]], "{name}");
        assert_eq!(kept(&t, id), ["placed.json", "recipe.json"], "{name}");
    }
}

#[test]
fn a_rest_that_was_being_packed_at_the_last_exit_is_packed_again() {
    let (mut t, id) = three_of_five("rest-exit");
    sends_rest(&mut t, id);
    let mut t = t.restarted();
    assert_eq!((t.item(id).status, t.exports()), (Status::Running, 1));
    takes_rest(&mut t, id);
    assert_eq!(t.fake.jobs.borrow()[0].parts, [6 + 7, 6 + 7]);
}

#[test]
fn a_rest_that_is_packed_again_after_a_restart_has_the_normox_of_its_press() {
    let (mut t, id) = three_of_five("rest-normox");
    let mut draft = rest(&t.s, id).unwrap();
    assert!(!draft.has_normox());
    draft.set_normox(true);
    assert_eq!(add_rest(&mut t.s, id, draft, &PRICE), Some(id));
    t.settle();
    let mut t = t.restarted();
    takes_rest(&mut t, id);
    let sent: Recipe = serde_json::from_slice(&t.away_folder(id).join("recipe.json").read().unwrap()).unwrap();
    assert_eq!(sent.params["normox"], json!(true));
}

/// The files of the new job have the names of the old one's.
#[test]
fn a_result_of_the_first_job_is_in_another_folder_while_the_rest_is_made() {
    let (mut t, id) = three_of_five("rest-left");
    t.away_folder(id).join("out-0004.mp3").write("the first job's").unwrap();
    sends_rest(&mut t, id);
    assert!(!t.away_folder(id).join("out-0004.mp3").exists());
    let kept = t.away_folder(id).with_file_name(format!("{id}-kept-1")).unwrap().join("out-0004.mp3");
    assert_eq!(kept.read_to_string().unwrap(), "the first job's");
}

#[test]
fn a_book_has_a_rest_only_when_some_came_and_some_did_not() {
    let (mut t, id) = started("rest-none", 3);
    hears(&mut t, ended(State::Failed, 2, &[]));
    is_told(&mut t, id);
    assert!(!has_rest(&t.s, t.item(id)), "nothing came: the Book tab sends it");
    let (mut t, id) = three_of_five("rest-closed");
    licence::demo(&mut t.s, true, false);
    assert!(!has_rest(&t.s, t.item(id)), "not in Personal mode");
}

/// Of a job that made the chapters 1 to 3 of five.
fn moved(t: &Stage, files: &[&str]) {
    let folder = t.folder.dir().join("outputs/books/The Book");
    files.iter().for_each(|file| folder.child(*file).unwrap().remove_file().unwrap());
}

type Lost = fn(&mut Stage);

/// The two ends after which the server lists no chapter again.
const LOST: [(&str, Lost); 2] = [
    ("expired", |t| {
        for _ in 0..2 {
            hears(t, with(State::Done, 3, &[]));
        }
    }),
    ("unknown", |t| {
        t.hears(Ok(vec![]));
        t.steps();
    }),
];

#[test]
fn a_chapter_that_arrived_and_was_moved_is_not_paid_again() {
    for (name, lost) in LOST {
        for (files, places) in [(&ALL[..1], "one"), (&ALL[..3], "all")] {
            let (mut t, id) = started(&format!("moved-{name}-{places}"), 5);
            hears(&mut t, with(State::Making, 2, &[0, 2, 3]));
            moved(&t, files);
            let mut t = t.restarted();
            lost(&mut t);
            let said = "The cloud no longer has the result. 3 of 5 chapters arrived.";
            assert!(says(&t, id).ends_with(said), "{name}, {places}: {}", says(&t, id));
            assert!(has_rest(&t.s, t.item(id)), "{name}, {places}");
            let draft = rest(&t.s, id).unwrap();
            assert_eq!((draft.recipe.chapters, draft.parts.len()), (vec![vec![4], vec![5]], 2), "{name}, {places}");
            let key = t.away(id).chapters.as_ref().unwrap().key;
            let again = queue::book_again(&t.s, key);
            assert_eq!(again.as_deref(), Some("This book is already in the Queue. 3 of 5 chapters arrived."));
        }
    }
}

#[test]
fn a_book_whose_chapters_all_arrived_is_done_wherever_the_user_put_them() {
    let (mut t, id) = started("moved-done", 3);
    hears(&mut t, with(State::Making, 2, &[0, 2, 3]));
    moved(&t, &ALL[..1]);
    let mut t = t.restarted();
    hears(&mut t, with(State::Done, 3, &[]));
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![At::Wait]), "the server may still list it");
    hears(&mut t, with(State::Done, 3, &[]));
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Done, None), true));
}

pub(super) fn licence_is(t: &mut Stage, id: &str) {
    licence::demo_replaced(&mut t.s, id);
    t.fake.disk.replace(id.into());
    t.settle();
}

#[test]
fn a_book_of_another_licence_waits_for_it_and_then_fetches_its_chapters() {
    let (mut t, id) = started("foreign", 3);
    hears(&mut t, with(State::Making, 2, &[0]));
    ends_old_wait(&mut t);
    t.fake.waits.borrow_mut().push_back(Err(offline()));
    t.run(At::Wait);
    t.fake.log.borrow_mut().clear();
    licence_is(&mut t, "another");
    cancel(&mut t.s, id);
    t.later();
    assert_eq!((t.item(id).status, t.away(id).held.as_deref()), (Status::Running, Some(HERE_NO_MORE)));
    assert_eq!((t.due(), t.log(), t.away(id).cancelling), (vec![], vec![], false));
    assert!(!cancellable(&t.s, id) && super::super::super::can_discard(&t.s, id));
    assert!(!has_rest(&t.s, t.item(id)), "its job is paid and still makes the others");

    let mut t = t.restarted();
    t.fake.waits.borrow_mut().push_back(Err(offline()));
    t.run(At::Wait);
    t.fake.log.borrow_mut().clear();
    licence_is(&mut t, "another");
    t.later();
    assert_eq!((t.item(id).status, t.due(), t.log()), (Status::Running, vec![], vec![]));
    licence_is(&mut t, "demo");
    assert!(cancellable(&t.s, id) && !super::super::super::can_discard(&t.s, id));
    hears(&mut t, with(State::Done, 3, &[0, 2, 3]));
    assert_eq!((t.error(id), chapters(&t).len()), ((Status::Done, None), 3));
}

#[test]
fn a_cancel_of_a_book_waits_for_the_licence_that_pays() {
    let (mut t, id) = started("foreign-cancel", 3);
    hears(&mut t, with(State::Making, 2, &[0]));
    t.fake.disk.replace("another".into());
    cancel(&mut t.s, id);
    t.run(At::Word(id));
    assert_eq!((t.item(id).status, t.away(id).held.as_deref()), (Status::Running, Some(HERE_NO_MORE)));
    assert!(!t.due().contains(&At::Word(id)), "not at once");
    licence_is(&mut t, "another");
    t.later();
    assert_eq!((t.count("cancel"), t.item(id).status, t.away(id).cancelling), (0, Status::Running, true));
    assert!(super::super::super::can_discard(&t.s, id));
    licence_is(&mut t, "demo");
    t.later();
    t.fake.views.borrow_mut().push_back(Ok(ended(State::Cancelled, 3, &[])));
    t.run(At::Word(id));
    t.steps();
    assert_eq!((t.item(id).status, t.away(id).returned), (Status::Stopped, 60));
}

#[test]
fn a_book_of_another_licence_can_be_removed_and_keeps_its_chapters() {
    let (mut t, id) = started("foreign-removed", 3);
    hears(&mut t, with(State::Making, 2, &[0]));
    licence_is(&mut t, "another");
    queue::remove(&mut t.s, id);
    t.settle();
    assert!(t.s.queue.get(id).is_none() && !t.away_folder(id).exists());
    assert_eq!((chapters(&t), t.count("cancel")), (vec![ALL[0].to_owned()], 0));
}

#[test]
fn a_book_that_was_saved_without_its_chapters_count_is_followed_and_has_a_rest() {
    let (mut t, id) = started("older", 3);
    t.settle();
    assert!(t.saved[0]["away"].as_object_mut().unwrap().remove("chapters").is_some());
    let mut t = t.crashed();
    assert_eq!((t.item(id).status, &t.away(id).chapters), (Status::Running, &None));
    hears(&mut t, with(State::Making, 2, &[0]));
    hears(&mut t, ended(State::Failed, 3, &[]));
    assert!(says(&t, id).contains("1 of 3 chapters arrived."), "{}", says(&t, id));
    is_told(&mut t, id);
    assert_eq!(rest(&t.s, id).unwrap().recipe.chapters, [[2], [3]]);
}

#[test]
fn a_rest_that_waits_for_the_server_to_be_told_says_so() {
    const WAITS: &str = "The rest can be sent once the cloud knows what arrived.";
    let (mut t, id) = started("untold", 3);
    hears(&mut t, with(State::Making, 2, &[0]));
    hears(&mut t, ended(State::Failed, 3, &[]));
    t.fake.received.borrow_mut().push_back(Err(offline()));
    t.run(At::Word(id));
    assert!(says(&t, id).contains(&format!("1 of 3 chapters arrived. {WAITS}")), "{}", says(&t, id));
    t.later();
    is_told(&mut t, id);
    assert!(has_rest(&t.s, t.item(id)) && !says(&t, id).contains(WAITS));
    let (mut t, id) = started("untold-none", 3);
    hears(&mut t, ended(State::Failed, 3, &[]));
    assert!(t.away(id).unreported && !says(&t, id).contains(WAITS), "there is no rest");
}

#[cfg(unix)]
#[test]
fn the_chapters_that_came_before_the_server_deleted_them_are_kept() {
    for answer in deleted() {
        for (all, end) in
            [(3, (Status::Failed, Some("The cloud no longer has the result."))), (2, (Status::Done, None))]
        {
            let (mut t, id) = started("outlives", all);
            hears(&mut t, with(State::Making, 2, &[0]));
            let place = t.folder.dir().join("outputs").join("books").join("The Book");
            let may = |mode| {
                use std::os::unix::fs::PermissionsExt;
                std::fs::set_permissions(&place, std::fs::Permissions::from_mode(mode)).unwrap();
            };
            may(0o555);
            hears(&mut t, with(State::Making, 3, &[2]));
            assert_eq!((chapters(&t).len(), t.files(id)), (1, 1));
            let mut t = t.restarted();
            t.hears(Ok(answer.clone()));
            t.steps();
            if t.due() == [At::Wait] {
                t.hears(Ok(answer.clone()));
                t.steps();
            }
            assert_eq!((t.item(id).status, t.files(id), t.due()), (Status::Running, 1, vec![]));
            may(0o755);
            t.later();
            t.steps();
            // The finished job lists too few: asked for once more.
            if t.due() == [At::Wait] {
                t.hears(Ok(answer.clone()));
                t.steps();
            }
            assert_eq!((t.error(id), chapters(&t).len(), t.count("get")), (end, 2, 0));
        }
    }
}

#[cfg(unix)]
#[test]
fn the_last_copy_of_a_chapter_is_never_cancelled_away() {
    for answer in deleted() {
        let (mut t, id) = started("last-copy", 2);
        t.may_place(false);
        hears(&mut t, with(State::Making, 2, &[0]));
        let mut t = t.restarted();
        t.hears(Ok(answer));
        t.steps();
        is_removed_only_after_a_yes(t, id);
    }
}

/// The first of two chapters is in its place, the second one is still to be fetched.
#[cfg(unix)]
pub(super) fn two_chapters(name: &str) -> ((Stage, u64), View) {
    let (mut t, id) = started(name, 2);
    hears(&mut t, with(State::Making, 2, &[0]));
    ((t, id), with(State::Making, 2, &[0, 2]))
}

/// The second chapter was fetched and damaged before it was put in place. The server has it no more.
#[cfg(unix)]
fn with_a_damaged_chapter(name: &str) -> (Stage, u64) {
    let ((mut t, id), all) = two_chapters(name);
    t.may_place(false);
    hears(&mut t, all.clone());
    t.away_folder(id).join("out-0002.mp3").write("damaged").unwrap();
    t.may_place(true);
    t.fake.troubles.borrow_mut().push_back(Trouble::Answered(404));
    t.later();
    t.steps();
    assert_eq!(t.away(id).cut, ["out-0002.mp3"]);
    (t, id)
}

#[cfg(unix)]
#[test]
fn a_whole_book_with_a_damaged_chapter_says_so_and_the_server_keeps_its_copy() {
    let (mut t, id) = with_a_damaged_chapter("damaged-done");
    ends_old_wait(&mut t);
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!((t.error(id), t.away(id).unreported), ((Status::Done, Some(CUT_OFF)), false));
    assert_eq!(folder(&t, "The Book").len(), 2);
    assert!(says(&t, id).contains(CUT_OFF));
}

#[cfg(unix)]
#[test]
fn an_ended_book_with_a_damaged_chapter_says_so() {
    let (mut t, id) = with_a_damaged_chapter("damaged-ended");
    ends_old_wait(&mut t);
    t.hears(Ok(vec![view(State::Cancelled, 9)]));
    t.steps();
    assert_eq!(t.error(id), (Status::Stopped, Some(CUT_OFF)));
    assert!(says(&t, id).contains(&format!("{CUT_OFF} 2 of 2 chapters arrived.")), "{}", says(&t, id));
    assert!(!t.away(id).unreported);
}
