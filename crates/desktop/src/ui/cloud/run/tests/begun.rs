use super::books::{PRICE, added_as, ended, folder, params, start, with};
use super::*;
use crate::engine::protocol::EngineError;
use crate::i18n::Said;
use crate::ui::queue::{Begun, Sent};

const PATH: &str = "/books/Begun";

fn begun() -> Begun {
    let sent = |at: u32| Sent { number: at + 3, key: at.into() };
    Begun { id: "book-1".into(), sent: (0..9).map(sent).collect(), ..Begun::default() }
}

/// A started job for `chapters` chapters of a book of this computer. Its second one in the request has no words.
fn started(name: &str, chapters: usize) -> (Stage, u64) {
    let (mut t, id) = added_as(&format!("begun-{name}"), params(chapters));
    t.s.queue.begins(id, begun(), Some(PATH.into()));
    start(&mut t, id);
    (t, id)
}

/// The requests of this kind, each with its id.
fn asked(t: &Stage, method: &str) -> Vec<(u64, serde_json::Value)> {
    let asked = t.s.shell.asked.as_ref().unwrap();
    (1..).zip(asked).filter(|(_, (of, _))| of == method).map(|(id, (_, params))| (id, params.clone())).collect()
}

fn says(t: &mut Stage, result: Result<serde_json::Value, EngineError>, method: &str) {
    let id = asked(t, method).last().expect(method).0;
    on_engine(&mut t.s, &EngineMsg::Response { id, result });
    t.settle();
    t.steps();
}

/// The engine's answer: the book with `read` of its chapters read.
fn book(read: usize, all: usize, m4b: bool) -> serde_json::Value {
    let status = if read < all || m4b { "paused" } else { "done" };
    let chapter =
        |at: usize| json!({ "index": at, "title": "T", "status": if at < read { "done" } else { "waiting" } });
    json!({
        "id": "book-1", "title": "The Book", "status": status, "folder": PATH, "settings": { "m4b": m4b },
        "chapters": all, "chapter_list": (0..all).map(chapter).collect::<Vec<_>>(),
    })
}

fn takes(t: &mut Stage, read: usize, all: usize) {
    says(t, Ok(book(read, all, false)), "book.take");
}

fn refuses(t: &mut Stage, code: &str) {
    says(t, Err(EngineError::new(code, "no")), "book.take");
}

fn hears(t: &mut Stage, view: View) {
    t.hears(Ok(vec![view]));
    t.steps();
}

fn has(t: &Stage, id: u64) -> &Begun {
    t.item(id).begun().unwrap()
}

/// The files of the chapters that were asked to go into the book.
fn taken(t: &Stage) -> Vec<String> {
    let name = |path: &serde_json::Value| path.as_str().unwrap().rsplit(['/', '\\']).next().unwrap().to_owned();
    asked(t, "book.take").iter().map(|(_, params)| name(&params["path"])).collect()
}

fn engine(t: &mut Stage, is_ready: bool) {
    let status = if is_ready {
        EngineStatus::Ready { device: None, tts: None, rvc: None }
    } else {
        EngineStatus::Stopped { code: None, detail: Said::key("engine.connection_broke") }
    };
    t.s.shell.set_engine(status);
    if !is_ready {
        on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: Default::default() });
    }
    t.settle();
    t.steps();
}

#[test]
fn a_chapter_that_arrives_goes_into_the_book_once() {
    let (mut t, id) = started("once", 2);
    hears(&mut t, with(State::Making, 2, &[2]));
    let [(_, params)] = &asked(&t, "book.take")[..] else { panic!("asked once") };
    assert_eq!((&params["id"], &params["chapter"]["text"]), (&json!("book-1"), &json!("Text 2.")));
    assert_eq!((&params["chapter"]["title"], &params["chapter"]["number"]), (&json!("Part 2"), &json!(5)));
    takes(&mut t, 1, 2);
    assert_eq!((has(&t, id).taken.as_slice(), t.outputs().len()), (["out-0002.mp3".to_owned()].as_slice(), 0));
    hears(&mut t, with(State::Done, 3, &[0, 2]));
    assert_eq!((taken(&t), t.item(id).status), (vec!["out-0002.mp3".into(), "out-0000.mp3".into()], Status::Running));
    takes(&mut t, 2, 2);
    assert_eq!((t.error(id), t.count("get"), taken(&t).len()), ((Status::Done, None), 2, 2));
    assert_eq!((t.item(id).path.as_deref(), t.outputs().len()), (Some(Path::new(PATH)), 0));
    t.fake.received.borrow_mut().push_back(Ok(()));
    t.settle();
    t.run(At::Word(id));
    assert!(!t.away_folder(id).exists() && asked(&t, "book.resume").is_empty());
}

#[test]
fn a_chapter_that_came_before_a_restart_goes_in_after_it() {
    for is_asked in [false, true] {
        let (mut t, id) = started("restart", 2);
        engine(&mut t, is_asked);
        hears(&mut t, with(State::Making, 2, &[0]));
        assert_eq!((t.away(id).have.len(), taken(&t).len()), (1, usize::from(is_asked)));
        let mut t = t.restarted();
        t.steps();
        assert_eq!(taken(&t), ["out-0000.mp3"]);
        takes(&mut t, 1, 2);
        let mut t = t.restarted();
        hears(&mut t, with(State::Done, 3, &[0, 2]));
        assert_eq!((taken(&t), t.count("get")), (vec!["out-0002.mp3".to_owned()], 1), "the first is in the book");
        takes(&mut t, 2, 2);
        assert_eq!(t.item(id).status, Status::Done);
    }
}

#[test]
fn a_chapter_that_was_fetched_and_not_saved_before_a_crash_goes_in() {
    let (mut t, id) = started("crash", 1);
    t.settle();
    t.is_disk_full = true;
    engine(&mut t, false);
    hears(&mut t, with(State::Making, 2, &[0]));
    let mut t = t.crashed();
    assert!(t.away(id).have.is_empty());
    t.hears(Ok(vec![]));
    t.steps();
    takes(&mut t, 1, 1);
    assert_eq!((t.error(id), t.count("get"), t.outputs().len()), ((Status::Done, None), 0, 0));
}

#[test]
fn chapters_wait_while_the_engine_is_off() {
    let (mut t, id) = started("off", 2);
    engine(&mut t, false);
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    assert_eq!((t.item(id).status, t.count("get"), taken(&t).len()), (Status::Running, 2, 0));
    assert!(t.away(id).held.is_some() && t.files(id) == 2 && !super::super::super::can_discard(&t.s, id));
    engine(&mut t, true);
    takes(&mut t, 1, 2);
    takes(&mut t, 2, 2);
    assert_eq!((t.error(id), &t.away(id).held), ((Status::Done, None), &None));
}

#[test]
fn an_engine_that_ends_while_it_takes_a_chapter_is_asked_again() {
    let (mut t, id) = started("dies", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    engine(&mut t, false);
    engine(&mut t, true);
    assert_eq!((taken(&t).len(), t.item(id).status), (2, Status::Running));
    takes(&mut t, 1, 1);
    assert_eq!(t.item(id).status, Status::Done);
}

#[test]
fn a_book_that_is_busy_gets_its_chapter_later() {
    let (mut t, id) = started("busy", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    refuses(&mut t, "busy");
    let why = "The book is being read here. Its chapters from the cloud wait.";
    assert_eq!((t.away(id).held.as_deref(), taken(&t).len()), (Some(why), 1));
    t.later();
    t.steps();
    takes(&mut t, 1, 1);
    assert_eq!((t.item(id).status, taken(&t).len()), (Status::Done, 2));
}

#[test]
fn a_canceled_job_leaves_the_chapters_that_came_in_the_book() {
    let (mut t, id) = started("cancel", 5);
    hears(&mut t, with(State::Making, 2, &[0]));
    takes(&mut t, 1, 5);
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(ended(State::Canceled, 3, &[2])));
    t.run(At::Word(id));
    t.steps();
    assert_eq!(t.item(id).status, Status::Running, "the second one is not in yet");
    takes(&mut t, 2, 5);
    assert_eq!((t.error(id), t.outputs().len()), ((Status::Stopped, None), 0));
    let chapters = t.away(id).chapters.as_ref().unwrap();
    assert_eq!((chapters.came, chapters.all, chapters.left.len()), (2, 5, 0));
    assert!(!super::super::super::has_rest(&t.s, t.item(id)) && t.away(id).unreported);
}

#[test]
fn the_chapters_of_a_deleted_book_are_kept_in_a_folder() {
    let (mut t, id) = started("deleted", 2);
    hears(&mut t, with(State::Making, 2, &[0]));
    takes(&mut t, 1, 2);
    hears(&mut t, with(State::Done, 3, &[0, 2]));
    refuses(&mut t, "not_found");
    let names: Vec<String> = folder(&t, "The Book").into_iter().map(|(name, _)| name).collect();
    assert_eq!(names, ["01 - Part 1.mp3", "02 - Part 2.mp3"]);
    let said = "This book was deleted here. Its chapters from the cloud are in the folder \"The Book\".";
    assert_eq!(t.error(id), (Status::Done, Some(said)));
    assert!(t.item(id).path.as_ref().unwrap().is_dir());
}

#[test]
fn a_chapter_that_the_book_refuses_is_kept_in_a_folder() {
    let (mut t, id) = started("refused", 2);
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    refuses(&mut t, "bad_request");
    takes(&mut t, 2, 2);
    let names: Vec<String> = folder(&t, "The Book").into_iter().map(|(name, _)| name).collect();
    assert_eq!(names, ["01 - Part 1.mp3"]);
    let said = "Some chapters could not go into the book. They are in the folder \"The Book\".";
    assert_eq!(t.error(id), (Status::Done, Some(said)));
}

#[test]
fn a_chapter_that_the_engine_fails_with_three_times_is_kept_in_a_folder() {
    let (mut t, id) = started("fails", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    for tries in 1..=3 {
        assert_eq!((taken(&t).len(), t.item(id).status), (tries, Status::Running));
        refuses(&mut t, "internal");
        t.later();
        t.steps();
    }
    assert_eq!((t.item(id).status, folder(&t, "The Book").len()), (Status::Done, 1));
}

#[test]
fn a_chapter_that_was_damaged_here_is_fetched_again_before_it_goes_in() {
    let (mut t, id) = started("damaged", 1);
    engine(&mut t, false);
    hears(&mut t, with(State::Done, 2, &[0]));
    t.away_folder(id).join("out-0000.mp3").write("sou").unwrap();
    engine(&mut t, true);
    assert_eq!((taken(&t).len(), t.count("get")), (1, 2));
    takes(&mut t, 1, 1);
    assert_eq!(t.error(id), (Status::Done, None));
}

#[test]
fn chapters_go_into_the_book_under_another_license_too() {
    let (mut t, id) = started("licence", 2);
    engine(&mut t, false);
    hears(&mut t, with(State::Making, 2, &[0]));
    t.s.queue.away_mut(id, |away| away.license = Some("before".into()));
    engine(&mut t, true);
    takes(&mut t, 1, 2);
    assert_eq!(has(&t, id).taken, ["out-0000.mp3"]);
}

#[test]
fn the_one_file_is_made_here_after_the_last_chapter() {
    let (mut t, id) = started("m4b", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    assert_eq!((t.item(id).status, asked(&t, "book.get").len()), (Status::Done, 1));
    let mut t = t.restarted();
    assert_eq!((has(&t, id).wants_m4b, asked(&t, "book.get").len()), (true, 1));
    says(&mut t, Ok(book(1, 1, true)), "book.get");
    assert_eq!(asked(&t, "book.resume").last().unwrap().1, json!({ "id": "book-1" }));
    says(&mut t, Ok(json!({ "id": "book-1", "job": "j", "folder": PATH })), "book.resume");
    assert_eq!(asked(&t, "book.resume").len(), 1);
    assert!(row(&t, id).ends_with("This computer makes the M4B at the end."), "{}", row(&t, id));
    ends(&mut t, "book.done", json!({ "id": "book-1", "m4b": "/books/Begun/The Book.m4b", "m4b_requested": true }));
    t.later();
    assert!(!row(&t, id).contains("M4B") && asked(&t, "book.get").len() == 1, "{}", row(&t, id));
}

#[test]
fn chapters_new_to_the_book_make_its_one_file_once_after_the_last() {
    let (mut t, id) = started("m4b-new", 3);
    for (at, came) in [(1, &[0][..]), (2, &[0, 2]), (3, &[0, 2, 3])] {
        hears(&mut t, with(State::Making, 3, came));
        says(&mut t, Ok(book(10 + at, 10 + at, true)), "book.take");
        t.later();
        assert_eq!((taken(&t).len(), has(&t, id).wants_m4b), (at, true));
        assert!(asked(&t, "book.get").is_empty() && asked(&t, "book.resume").is_empty(), "after chapter {at}");
        assert_eq!(t.item(id).status, Status::Running);
    }
    hears(&mut t, with(State::Done, 3, &[0, 2, 3]));
    t.later();
    assert_eq!((t.item(id).status, asked(&t, "book.get").len()), (Status::Done, 1));
    says(&mut t, Ok(book(13, 13, true)), "book.get");
    assert_eq!(asked(&t, "book.resume").len(), 1);
}

#[test]
fn the_one_file_waits_for_the_next_job_of_the_book() {
    let (mut t, id) = started("m4b-next", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    assert_eq!(asked(&t, "book.get").len(), 1);
    t.s.queue.items.iter_mut().find(|item| item.id == id).unwrap().status = Status::Running;
    says(&mut t, Ok(book(1, 1, true)), "book.get");
    assert!(asked(&t, "book.resume").is_empty() && has(&t, id).wants_m4b);
}

#[test]
fn the_row_counts_the_chapters_left_out_down_and_says_when_the_file_fails() {
    let left = |t: &Stage, id| has(t, id).left_out;
    let read = |t: &mut Stage, book: &str, n: usize| ends(t, "book.chapter", json!({ "id": book, "chapters_left": n }));
    let (mut t, id) = started("m4b-down", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(3, 5, true)), "book.take");
    read(&mut t, "another", 0);
    assert_eq!(left(&t, id), 2);
    read(&mut t, "book-1", 1);
    assert!(row(&t, id).ends_with("The M4B is made when the selected chapters are read."), "{}", row(&t, id));
    ends(&mut t, "book.paused", json!({ "id": "book-1", "chapters": 6, "chapters_done": 4 }));
    assert_eq!(left(&t, id), 2);
    read(&mut t, "book-1", 2);
    assert_eq!(left(&t, id), 2, "a chapter that was read again");
    read(&mut t, "book-1", 0);
    assert!(row(&t, id).ends_with("This computer makes the M4B at the end."), "{}", row(&t, id));
    ends(&mut t, "book.error", json!({ "id": "book-1", "code": "cancelled", "message": "no" }));
    assert!(row(&t, id).ends_with(NOT_MADE), "{}", row(&t, id));
}

#[test]
fn the_row_says_that_the_file_failed_right_after_the_chapters_left_out() {
    let (mut t, id) = started("m4b-down-done", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(3, 5, true)), "book.take");
    ends(&mut t, "book.done", json!({ "id": "book-1", "m4b": null, "m4b_requested": true }));
    assert!(row(&t, id).ends_with(NOT_MADE), "{}", row(&t, id));
    t.s.formats.export.retain(|format| format != "m4a");
    assert!(row(&t, id).ends_with("The M4B needs ffmpeg with AAC. This computer does not have it."), "{}", row(&t, id));
}

fn row(t: &Stage, id: u64) -> String {
    queue::view::meta(&t.s, t.item(id))
}

fn ends(t: &mut Stage, name: &str, data: serde_json::Value) {
    let event = crate::engine::protocol::Event { event: name.into(), job: None, data };
    crate::ui::book::on_engine(&mut t.s, &EngineMsg::Event(event));
    t.settle();
    t.steps();
}

const NOT_MADE: &str = "The M4B was not made. Open the book and press “Read the book”.";

#[test]
fn an_engine_that_is_not_ready_for_the_one_file_is_asked_again() {
    for code in ["busy", "not_ready"] {
        let (mut t, id) = started(&format!("m4b-{code}"), 1);
        hears(&mut t, with(State::Done, 2, &[0]));
        says(&mut t, Ok(book(1, 1, true)), "book.take");
        says(&mut t, Ok(book(1, 1, true)), "book.get");
        says(&mut t, Err(EngineError::new(code, "no")), "book.resume");
        assert_eq!((has(&t, id).wants_m4b, asked(&t, "book.get").len()), (true, 1));
        assert!(super::super::super::due(&t.s).is_some_and(|due| due > t.s.shell.now), "the app wakes for it");
        t.later();
        says(&mut t, Ok(book(1, 1, true)), "book.get");
        assert_eq!(asked(&t, "book.resume").len(), 2);
    }
}

#[test]
fn a_file_that_is_not_made_is_said_in_the_row_until_it_is_made() {
    type Step = fn(&mut Stage);
    let ways: [Step; 4] = [
        |t| says(t, Err(EngineError::new("internal", "no")), "book.get"),
        |t| {
            says(t, Ok(book(1, 1, true)), "book.get");
            says(t, Err(EngineError::new("bad_request", "no")), "book.resume");
        },
        |t| ends(t, "book.error", json!({ "id": "book-1", "code": "cancelled", "message": "no" })),
        |t| ends(t, "book.done", json!({ "id": "book-1", "m4b": null, "m4b_requested": true })),
    ];
    for (at, fails) in ways.into_iter().enumerate() {
        let (mut t, id) = started(&format!("m4b-fails-{at}"), 1);
        hears(&mut t, with(State::Done, 2, &[0]));
        says(&mut t, Ok(book(1, 1, true)), "book.take");
        fails(&mut t);
        assert!(row(&t, id).ends_with(NOT_MADE), "{at}: {}", row(&t, id));
        t.later();
        let mut t = t.restarted();
        assert!(
            row(&t, id).ends_with(NOT_MADE) && asked(&t, "book.resume").is_empty(),
            "{at}: it is not tried forever"
        );
        ends(&mut t, "book.done", json!({ "id": "book-1", "m4b": "/x.m4b", "m4b_requested": true }));
        assert!(!row(&t, id).contains("M4B"), "{at}");
    }
}

fn told(status: &str) -> serde_json::Value {
    let mut book = book(1, 1, true);
    book["status"] = status.into();
    book["m4b"] = serde_json::Value::Null;
    book
}

#[test]
fn a_book_that_is_read_or_lacks_the_file_when_it_is_looked_at_is_not_forgotten() {
    let (mut t, id) = started("m4b-looked", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    says(&mut t, Ok(told("running")), "book.get");
    assert!(has(&t, id).wants_m4b);
    t.later();
    says(&mut t, Ok(told("done")), "book.get");
    assert!(row(&t, id).ends_with(NOT_MADE), "{}", row(&t, id));
}

#[test]
fn a_book_makes_its_one_file_without_the_chapters_it_is_not_to_read() {
    let (mut t, id) = started("m4b-skips", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    let mut read = book(3, 5, true);
    for at in [3, 4] {
        read["chapter_list"][at]["skipped"] = true.into();
    }
    says(&mut t, Ok(read.clone()), "book.take");
    assert!(has(&t, id).wants_m4b && row(&t, id).ends_with("makes the M4B at the end."), "{}", row(&t, id));
    says(&mut t, Ok(read), "book.get");
    assert_eq!(asked(&t, "book.resume").len(), 1);
}

#[test]
fn a_book_with_chapters_still_to_read_promises_its_one_file_for_later() {
    let (mut t, id) = started("m4b-left", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(3, 5, true)), "book.take");
    let later = "The M4B is made when the selected chapters are read.";
    assert!(row(&t, id).ends_with(later), "{}", row(&t, id));
    let mut t = t.restarted();
    assert!(row(&t, id).ends_with(later) && asked(&t, "book.get").is_empty());
    ends(&mut t, "book.paused", json!({ "id": "book-1" }));
    assert!(row(&t, id).ends_with(later), "a pause gives nothing up");
    ends(&mut t, "book.done", json!({ "id": "book-1", "m4b": "/x.m4b", "m4b_requested": true }));
    assert!(!row(&t, id).contains("M4B"), "{}", row(&t, id));
}

#[test]
fn a_book_without_the_one_file_promises_none() {
    let (mut t, id) = started("m4b-none", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(3, 5, false)), "book.take");
    assert!(!row(&t, id).contains("M4B"), "{}", row(&t, id));
}

#[test]
fn a_book_that_is_deleted_before_its_one_file_is_made_lacks_nothing() {
    let (mut t, id) = started("m4b-gone", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    says(&mut t, Err(EngineError::new("not_found", "no")), "book.get");
    t.later();
    assert!(!row(&t, id).contains("M4B") && asked(&t, "book.get").len() == 1);
}

#[test]
fn a_book_that_got_other_chapters_since_is_not_read_on() {
    let (mut t, id) = started("m4b-more", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    says(&mut t, Ok(book(1, 2, true)), "book.get");
    assert!(!has(&t, id).wants_m4b && asked(&t, "book.resume").is_empty());
}

#[test]
fn the_row_names_the_book_and_its_chapters_and_opens_the_books_folder() {
    let (mut t, id) = started("row", 2);
    let said = queue::view::meta(&t.s, t.item(id));
    assert!(said.contains(" · 9 chapters · ") && t.item(id).text == "The Book", "{said}");
    let reveal = format!("queue-reveal-{id}");
    let cancel = format!("queue-cloud-cancel-{id}");
    let keys = row_of(&mut t, id).0;
    assert!(keys.contains(&reveal) && keys.contains(&cancel), "{keys:?}");
    t.s.queue.kept_in(id, None);
    assert!(!row_of(&mut t, id).0.contains(&reveal), "the engine has made no folder yet");
}

#[test]
fn a_removed_row_leaves_the_chapters_that_did_not_get_into_the_book_in_a_folder() {
    let (mut t, id) = started("removed", 2);
    engine(&mut t, false);
    hears(&mut t, with(State::Making, 2, &[0]));
    t.s.queue.away_mut(id, |away| away.license = Some("before".into()));
    t.settle();
    super::super::super::discard(&mut t.s, id);
    t.settle();
    t.steps();
    assert!(t.s.queue.get(id).is_none() && !t.away_folder(id).exists());
    assert_eq!(folder(&t, "The Book").len(), 1);
}

/// 110 chapters new to a book of ten that wants an M4B. All but the last one are in.
fn all_but_one(name: &str) -> (Stage, u64) {
    let (mut t, id) = added_as(&format!("begun-{name}"), params(110));
    let sent = (0..=110).map(|at| Sent { number: at + 3, key: at.into() }).collect();
    t.s.queue.begins(id, Begun { sent, asks_m4b: true, ..begun() }, Some(PATH.into()));
    start(&mut t, id);
    let places: Vec<usize> = (0..110).filter(|at| *at != 1).collect();
    hears(&mut t, with(State::Making, 2, &places));
    for read in 11..=119 {
        says(&mut t, Ok(book(read, read, true)), "book.take");
    }
    assert_eq!((has(&t, id).taken.len(), t.item(id).status), (109, Status::Running));
    (t, id)
}

const ONE_MISSING: &str = "Chapter 113 did not get into the book. The M4B is made when the selected chapters are read, \
                           here or in the cloud. To make it, open the book and press “Read the book”.";

fn makes_nothing(t: &mut Stage) {
    t.later();
    t.steps();
    assert!(asked(t, "book.get").is_empty() && asked(t, "book.resume").is_empty());
}

#[test]
fn a_removed_row_says_which_chapter_the_book_lacks_for_its_one_file() {
    let (mut t, id) = all_but_one("m4b-discard");
    t.fake.troubles.borrow_mut().extend([Trouble::Answered(404), Trouble::Answered(404)]);
    let all: Vec<usize> = (0..=110).filter(|at| *at != 1).collect();
    hears(&mut t, with(State::Done, 3, &all));
    hears(&mut t, with(State::Done, 3, &all));
    assert!(super::super::super::can_discard(&t.s, id), "{:?}", t.away(id).held);
    super::super::super::discard(&mut t.s, id);
    t.settle();
    t.steps();
    assert!(t.s.queue.get(id).is_none(), "at once");
    let said: Vec<_> = t.s.shell.toasts.iter().filter(|toast| toast.text.contains("M4B")).collect();
    assert_eq!(said.iter().map(|toast| toast.text.as_str()).collect::<Vec<_>>(), [ONE_MISSING]);
    makes_nothing(&mut t);
}

#[test]
fn a_canceled_job_says_which_chapter_the_book_lacks_for_its_one_file() {
    let (mut t, id) = all_but_one("m4b-cancel");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(ended(State::Canceled, 3, &[])));
    t.run(At::Word(id));
    t.steps();
    assert_eq!(t.item(id).status, Status::Stopped);
    assert!(row(&t, id).contains(ONE_MISSING), "{}", row(&t, id));
    ends(&mut t, "book.paused", json!({ "id": "book-1", "chapters": 120, "chapters_done": 119 }));
    assert!(row(&t, id).contains(ONE_MISSING), "{}", row(&t, id));
    makes_nothing(&mut t);
    let mut t = t.restarted();
    makes_nothing(&mut t);
    assert!(row(&t, id).contains(ONE_MISSING), "{}", row(&t, id));
    ends(&mut t, "book.done", json!({ "id": "book-1", "m4b": "/x.m4b", "m4b_requested": true }));
    assert!(!row(&t, id).contains("M4B"), "{}", row(&t, id));
}

#[test]
fn a_missing_chapter_that_is_read_here_is_not_named_when_the_file_then_fails() {
    let (mut t, id) = all_but_one("m4b-read-here");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(ended(State::Canceled, 3, &[])));
    t.run(At::Word(id));
    t.steps();
    ends(&mut t, "book.chapter", json!({ "id": "book-1", "chapters_left": 0 }));
    assert!(row(&t, id).contains("This computer makes the M4B at the end."), "{}", row(&t, id));
    ends(&mut t, "book.error", json!({ "id": "book-1", "code": "internal", "message": "no" }));
    assert!(row(&t, id).contains(NOT_MADE) && !row(&t, id).contains("113"), "{}", row(&t, id));
}

#[test]
fn a_failed_job_says_which_chapter_the_book_lacks_for_its_one_file() {
    let (mut t, id) = all_but_one("m4b-failed");
    hears(&mut t, ended(State::Failed, 3, &[]));
    assert_eq!(t.item(id).status, Status::Failed);
    assert!(row(&t, id).contains(ONE_MISSING), "{}", row(&t, id));
    makes_nothing(&mut t);
}

#[test]
fn a_refused_chapter_puts_the_one_file_off() {
    let (mut t, id) = all_but_one("m4b-refused");
    hears(&mut t, with(State::Done, 3, &[110]));
    refuses(&mut t, "bad_request");
    assert_eq!(t.item(id).status, Status::Done);
    assert!(row(&t, id).ends_with(ONE_MISSING), "{}", row(&t, id));
    makes_nothing(&mut t);
}

#[test]
fn a_job_that_ends_short_puts_off_the_one_file_that_an_earlier_row_waits_for() {
    let (mut t, id) = started("m4b-two", 1);
    hears(&mut t, with(State::Done, 2, &[0]));
    says(&mut t, Ok(book(1, 1, true)), "book.take");
    assert!(has(&t, id).wants_m4b);
    let next =
        add(&mut t.s, queue::New { kind: Kind::Book, ..new("The Book") }, pack::book(params(2), "zonos"), &PRICE)
            .expect("a book is taken");
    t.s.queue.begins(next, Begun { asks_m4b: true, ..begun() }, Some(PATH.into()));
    cancel(&mut t.s, next);
    t.settle();
    t.steps();
    assert_eq!(t.item(next).status, Status::Stopped);
    assert!(!has(&t, id).wants_m4b && row(&t, id).ends_with(NOT_MADE), "{}", row(&t, id));
    says(&mut t, Ok(book(1, 1, true)), "book.get");
    assert!(asked(&t, "book.resume").is_empty(), "the answer comes too late");
}

#[test]
fn a_later_job_counts_the_chapters_left_out_down_in_the_rows_before_it() {
    let (mut t, id) = started("m4b-second", 2);
    hears(&mut t, with(State::Done, 2, &[0, 2]));
    says(&mut t, Ok(book(2, 5, true)), "book.take");
    refuses(&mut t, "bad_request");
    assert_eq!((has(&t, id).missing[0].number, has(&t, id).left_out), (5, 3));
    let next =
        add(&mut t.s, queue::New { kind: Kind::Book, ..new("The Book") }, pack::book(params(2), "zonos"), &PRICE)
            .expect("a book is taken");
    t.s.queue.begins(next, Begun { asks_m4b: true, ..begun() }, Some(PATH.into()));
    let taken = |t: &mut Stage, name: &str, read| {
        let book = book(read, 5, true);
        super::super::super::begun::counts_down(&mut t.s, next, name, &book);
    };
    taken(&mut t, "out-0000.mp3", 3);
    assert_eq!((has(&t, id).missing.len(), has(&t, id).left_out), (1, 2));
    taken(&mut t, "out-0002.mp3", 4);
    assert_eq!((has(&t, id).missing.len(), has(&t, id).left_out), (0, 1));
    taken(&mut t, "out-0003.mp3", 5);
    assert!(!row(&t, id).contains("M4B"), "{}", row(&t, id));
}
