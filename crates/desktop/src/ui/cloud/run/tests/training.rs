use super::super::super::{add_voice, is_adding};
use super::*;
use crate::ui::away::pack::tests::wav;
use crate::ui::away::recordings;

const MODEL: &str = "PK a trained voice";
const TOLD: &str = r#"{"epochs":300,"elapsed_s":3310.5}"#;
const FILES: [&str; 4] = ["recipe.json", "voice-0.mimvoice", "data-00.wav", "data-01.wav"];

fn asked(t: &Stage, method: &str) -> Vec<serde_json::Value> {
    let asked = t.s.shell.asked.as_ref().unwrap();
    asked.iter().filter(|(of, _)| of == method).map(|(_, params)| params.clone()).collect()
}

fn toasts(t: &Stage) -> Vec<&str> {
    t.s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
}

impl Stage {
    fn recording(&self, name: &str) -> FullPath {
        self.folder.dir().join("voices/anna/dataset").child(name).unwrap()
    }

    fn model(&self, id: u64) -> FullPath {
        self.away_folder(id).join("out-0000.mimvoice")
    }

    /// Two recordings of a minute, 300 epochs: 600 units.
    pub(super) fn add_training(&mut self) -> u64 {
        self.folder.dir().join("voices/anna/dataset").create_dir_all().unwrap();
        for name in ["part1.wav", "part2.wav"] {
            self.recording(name).write(wav(60.0)).unwrap();
        }
        let mut row = self.s.cloud.prices.as_ref().unwrap().rows[0].clone();
        row.kind = JobKind::Train;
        row.unit = Unit::TrainSteps;
        self.s.cloud.prices.as_mut().unwrap().rows.push(row);
        let recordings = recordings::list(&self.folder.dir(), "anna").unwrap();
        let draft = pack::train("anna", recordings, 300, 600);
        let params = super::super::super::with_recordings(300, &draft);
        let new = queue::New { kind: Kind::Train, params, ..new("Anna") };
        let offer = super::super::super::offers(&self.s, JobKind::Train, "rvc", &[600]).remove(0);
        let id = add(&mut self.s, new, draft, &offer).unwrap();
        self.settle();
        id
    }

    fn taken(&self) -> Created {
        Created { uploads: FILES.map(link).to_vec(), ..created() }
    }

    pub(super) fn training(name: &str) -> (Stage, u64) {
        let mut t = Stage::new(name);
        let id = t.add_training();
        t.pack(id);
        let taken = t.taken();
        t.fake.takes.borrow_mut().push_back(Ok(taken));
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        (t, id)
    }

    fn trained(name: &str) -> (Stage, u64) {
        let (mut t, id) = Stage::training(name);
        t.fake.received.borrow_mut().push_back(Ok(()));
        t.hears(Ok(vec![trained()]));
        t.steps();
        (t, id)
    }

    fn engine_says(&mut self, result: Result<serde_json::Value, crate::engine::protocol::EngineError>) {
        let request = self.s.shell.asked.as_ref().unwrap().len() as u64;
        on_engine(&mut self.s, &EngineMsg::Response { id: request, result });
        self.settle();
    }
}

pub(super) fn trained() -> View {
    let results = vec![file("out-0000.mimvoice", MODEL), file("out-0000.done.json", TOLD)];
    View { results, next: 2, ..view(State::Done, 5) }
}

#[test]
fn a_training_sends_the_recipe_the_voice_and_its_recordings() {
    let (t, id) = Stage::training("train-life");
    let job = t.fake.jobs.borrow()[0].clone();
    assert_eq!((job.kind, job.model.as_str(), job.parts), (JobKind::Train, "rvc", vec![600]));
    assert_eq!(job.credits, t.away(id).credits);
    let names: Vec<&str> = job.files.iter().map(|file| file.name.as_str()).collect();
    assert_eq!(names, FILES);
    assert_eq!(t.log()[1..5], FILES.map(|name| format!("put https://store/{name}")));
    assert_eq!((t.away(id).phase, t.log().last().unwrap().as_str()), (Phase::Starting, "start job-1"));
}

#[test]
fn only_a_training_the_worker_takes_is_added() {
    let mut t = Stage::new("train-fits");
    let stamp = pack::Stamp { bytes: 1, modified: 0 };
    let recordings = |n| vec![recordings::Recording { path: t.folder.dir().join("part1.wav"), stamp }; n];
    let offer = Offer { tier: 0, workers: 1, cards: 1, credits: 1, about_s: 1.0 };
    let drafts = [0, 1, 398, 399].map(|n| pack::train("anna", recordings(n), 300, 600));
    let added =
        drafts.map(|draft| add(&mut t.s, queue::New { kind: Kind::Train, ..new("Anna") }, draft, &offer).is_some());
    assert_eq!(added, [false, true, true, false]);
}

#[test]
fn the_model_is_kept_until_it_is_in_a_voice() {
    let (mut t, id) = Stage::trained("train-kept");
    assert_eq!((t.error(id), t.item(id).elapsed_s), ((Status::Done, None), Some(3310.5)));
    assert_eq!(toasts(&t), ["Anna is trained. Add the new voice in the Queue."]);
    assert!(t.item(id).holds_a_voice());
    assert_eq!((t.item(id).path.as_ref(), t.item(id).play.as_ref()), (None, None));
    t.run(At::Word(id));
    assert_eq!((t.count("received"), t.away(id).unreported), (1, false));
    queue::save(&mut t.s);
    t.settle();
    let mut t = t.restarted();
    t.later();
    assert_eq!((t.model(id).read_to_string().unwrap().as_str(), t.due()), (MODEL, vec![]));

    add_voice(&mut t.s, id);
    assert_eq!(asked(&t, "voices.import"), [json!({ "bundle": t.model(id), "name": "Anna (trained)" })]);
    assert!(is_adding(&t.s, id) && t.s.cloud.desk.is_at_files());
    add_voice(&mut t.s, id);
    assert_eq!(asked(&t, "voices.import").len(), 1, "a second press");
    t.settle();
    assert!(t.model(id).is_file());
    t.engine_says(Ok(json!({ "voice": { "id": "anna-2", "name": "Anna (trained)", "trained": true } })));
    assert_eq!((t.item(id).status, t.item(id).holds_a_voice(), is_adding(&t.s, id)), (Status::Done, false, false));
    assert_eq!((t.away_folder(id).exists(), asked(&t, "voices.list").len()), (false, 1));
    assert_eq!(toasts(&t), ["Anna (trained) is among your voices now."]);
    add_voice(&mut t.s, id);
    assert_eq!(asked(&t, "voices.import").len(), 1);
}

#[test]
fn a_deleted_voice_offers_a_new_one() {
    let (mut t, id) = Stage::training("train-deleted");
    t.s.shell.voices = vec![VoiceInfo { id: "ben".into(), ..Default::default() }];
    t.folder.dir().join("voices/anna").remove_dir_all().unwrap();
    t.hears(Ok(vec![trained()]));
    t.steps();
    assert!(t.item(id).holds_a_voice());
    add_voice(&mut t.s, id);
    assert_eq!(asked(&t, "voices.import"), [json!({ "bundle": t.model(id), "name": "Anna (trained)" })]);
}

#[test]
fn an_import_that_did_not_work_keeps_the_model() {
    let (mut t, id) = Stage::trained("train-import");
    t.s.shell.toasts.clear();
    add_voice(&mut t.s, id);
    t.engine_says(Err(crate::engine::protocol::EngineError::new("internal", "The disk is full.")));
    let kept = |t: &Stage, why: &str| {
        let job = &t.away(id).reference;
        let said = format!(
            "{why} The trained voice is kept here. If this happens again, write to mimvox@hevlich.com and name the \
             job {job}."
        );
        assert_eq!((t.item(id).status, t.item(id).error.as_ref()), (Status::Done, Some(&said)));
        assert!(t.item(id).holds_a_voice() && t.model(id).is_file() && !is_adding(&t.s, id));
    };
    kept(&t, "The disk is full.");
    add_voice(&mut t.s, id);
    assert_eq!(t.item(id).error, None, "it is tried again");
    t.engine_says(Ok(json!({ "voice": { "id": "anna-2", "name": "Anna", "trained": false } })));
    kept(&t, "The voice that was added is not trained.");
    assert_eq!(asked(&t, "voices.list").len(), 1, "the voice is there all the same");
    add_voice(&mut t.s, id);
    on_engine(&mut t.s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
    assert!(t.item(id).holds_a_voice() && t.model(id).is_file() && !is_adding(&t.s, id));
    t.s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
    let before = asked(&t, "voices.import").len();
    add_voice(&mut t.s, id);
    assert_eq!((asked(&t, "voices.import").len(), is_adding(&t.s, id)), (before, false));
}

#[test]
fn a_kept_model_is_saved_as_a_voice_file_and_stays() {
    let (mut t, id) = Stage::trained("train-save");
    t.s.shell.toasts.clear();
    let out = t.folder.dir().child("Anna").unwrap();
    model::save_to(&mut t.s, id, out.to_path_buf());
    assert_eq!(t.folder.dir().child("Anna.mimvoice").unwrap().read_to_string().unwrap(), MODEL);
    assert!(t.item(id).holds_a_voice() && t.model(id).is_file());
    assert!(toasts(&t)[0].starts_with("Exported Anna.mimvoice"), "{:?}", toasts(&t));
}

#[test]
fn a_kept_model_is_copied_beside_the_window_and_its_row_stays_meanwhile() {
    for is_there in [true, false] {
        let (mut t, id) = Stage::trained("train-save-beside");
        t.s.shell.toasts.clear();
        let answers = crate::ui::handoff::answers();
        let dest = t.folder.dir().child("Anna.mimvoice").unwrap();
        if !is_there {
            // A folder in the place of the unfinished file fails the copy.
            t.folder.dir().child("Anna.mimvoice.part").unwrap().create_dir_all().unwrap();
        }
        model::save_to(&mut t.s, id, dest.to_path_buf());
        assert_eq!((t.s.handoff.saving(), t.s.queue.saving, toasts(&t).len()), (true, Some(id), 0));
        model::save_to(&mut t.s, id, dest.to_path_buf());
        assert_eq!(toasts(&t), ["Another file is still being copied. Try again when it is done."]);
        queue::remove(&mut t.s, id);
        t.s.queue.clear_finished();
        assert!(t.item(id).holds_a_voice());
        answers.recv().unwrap()(&mut t.s);
        assert_eq!((dest.is_file(), t.s.queue.saving, toasts(&t).len()), (is_there, None, 2));
        assert!(t.item(id).holds_a_voice() && t.model(id).is_file());
        queue::remove(&mut t.s, id);
        assert!(t.s.queue.get(id).is_none());
    }
}

/// The app was closed during the copy.
#[test]
fn a_part_that_a_cut_off_copy_left_is_replaced_by_the_next_one() {
    let (mut t, id) = Stage::trained("train-save-part");
    let part = t.folder.dir().child("Anna.mimvoice.part").unwrap();
    part.write("PK a trained voice, and what is longer than it").unwrap();
    let dest = t.folder.dir().child("Anna.mimvoice").unwrap();
    model::save_to(&mut t.s, id, dest.to_path_buf());
    assert_eq!((dest.read_to_string().unwrap().as_str(), part.exists()), (MODEL, false));
}

#[test]
fn a_model_cut_off_by_a_restart_is_fetched_again() {
    let (mut t, id) = Stage::training("train-cut");
    t.hears(Ok(vec![trained()]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    assert_eq!(t.away(id).have.len(), 2);
    for name in ["out-0000.mimvoice", "out-0000.done.json"] {
        t.away_folder(id).child(name).unwrap().write("P").unwrap();
    }
    let mut t = t.crashed();
    t.hears(Ok(vec![trained()]));
    t.steps();
    assert_eq!((t.count("get"), t.error(id)), (2, (Status::Done, None)));
    assert_eq!(t.model(id).read_to_string().unwrap(), MODEL);
}

#[test]
fn a_model_that_is_not_whole_is_fetched_again_and_not_kept() {
    let (mut t, id) = Stage::training("train-part");
    t.hears(Ok(vec![trained()]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.model(id).write("PK").unwrap();
    t.run(At::Step(id));
    assert_eq!(t.item(id).status, Status::Running);
    t.hears(Ok(vec![trained()]));
    t.steps();
    assert!(t.item(id).holds_a_voice());
    assert_eq!(t.model(id).read_to_string().unwrap(), MODEL);
}

/// Its number was given again after the queue was lost, and it never asked the server for anything.
#[test]
fn a_training_without_a_job_takes_no_voice_of_another_for_its_own() {
    let mut t = Stage::new("train-foreign-fails");
    let id = t.add_training();
    t.model(id).write("PK another").unwrap();
    fails(&mut t.s, id, "No.".into());
    t.settle();
    assert_eq!((t.error(id), t.item(id).holds_a_voice()), ((Status::Failed, Some("No.")), false));
    assert_eq!(t.model(id).read_to_string().unwrap(), "PK another");
}

#[test]
fn a_kept_model_that_was_deleted_since_is_said_and_the_row_stays() {
    for is_reported in [false, true] {
        let (mut t, id) = Stage::trained("train-deleted-since");
        if is_reported {
            t.run(At::Word(id));
        }
        t.model(id).remove_file().unwrap();
        t.s.shell.toasts.clear();
        add_voice(&mut t.s, id);
        assert!(asked(&t, "voices.import").is_empty() && t.s.queue.get(id).is_some());
        let expected: &[&str] = if is_reported { &["The cloud no longer has the result."] } else { &[] };
        assert_eq!(toasts(&t), expected);
        assert_eq!(t.item(id).status, if is_reported { Status::Done } else { Status::Running });
    }
}

#[test]
fn a_model_that_is_gone_before_the_server_was_told_is_fetched_again() {
    let (t, id) = Stage::trained("train-gone");
    assert!(t.away(id).unreported);
    t.model(id).remove_file().unwrap();
    let mut t = t.crashed();
    assert_eq!((t.item(id).status, t.away(id).phase, t.count("received")), (Status::Running, Phase::Fetching, 0));
    t.hears(Ok(vec![trained()]));
    t.steps();
    assert!(t.item(id).holds_a_voice() && t.model(id).is_file());
    assert_eq!(t.fake.seen.borrow()[0][0].seq, 0);
}

#[test]
fn the_server_is_told_only_once_the_queues_file_has_the_end() {
    let (mut t, id) = Stage::training("train-unsaved");
    t.is_disk_full = true;
    t.hears(Ok(vec![trained()]));
    t.steps();
    assert_eq!((t.item(id).status, t.due()), (Status::Done, vec![]));
    t.is_disk_full = false;
    t.settle();
    assert_eq!(t.due(), [At::Word(id)]);
}

#[test]
fn a_full_disk_holds_the_training_and_the_next_try_ends_it() {
    let (mut t, id) = Stage::training("train-full");
    t.fake.troubles.borrow_mut().push_back(Trouble::Unwritable);
    t.hears(Ok(vec![trained()]));
    t.run(At::Step(id));
    assert_eq!((t.item(id).status, t.due()), (Status::Running, vec![]));
    assert_eq!(t.away(id).held.as_deref(), Some("The result cannot be saved. Check the free disk space."));
    t.later();
    t.steps();
    assert!(t.item(id).holds_a_voice());
}

#[test]
fn a_model_that_is_here_lands_although_the_server_has_forgotten_the_job() {
    let (mut t, id) = Stage::training("train-forgotten");
    t.hears(Ok(vec![trained()]));
    t.run(At::Step(id));
    t.run(At::Step(id));
    let mut t = t.crashed();
    t.hears(Ok(vec![]));
    t.steps();
    assert_eq!((t.error(id), t.item(id).holds_a_voice()), ((Status::Done, None), true));
    assert!(t.model(id).is_file());
}

#[test]
fn a_cancel_after_a_crash_keeps_a_model_that_is_here() {
    let (gone, revoked) = (Some(Refused::NotFound), Some(Refused::Revoked));
    for (answer, was_saved) in [(gone.clone(), true), (None, true), (gone, false), (revoked, false), (None, false)] {
        let has_another_licence = answer.is_none();
        let (mut t, id) = Stage::training("train-cancel-crash");
        t.hears(Ok(vec![trained()]));
        t.run(At::Step(id));
        t.run(At::Step(id));
        if !was_saved {
            t.saved[0]["away"]["have"] = json!([]);
        }
        let mut t = t.crashed();
        if has_another_licence {
            another_licence(&mut t);
        }
        cancel(&mut t.s, id);
        if has_another_licence {
            t.settle();
        } else {
            t.fake.views.borrow_mut().extend(answer.clone().map(Err));
            t.run(At::Word(id));
        }
        t.steps();
        assert_eq!((t.error(id), t.item(id).holds_a_voice()), ((Status::Done, None), true), "{answer:?} {was_saved}");
        assert!(t.model(id).is_file() && !t.away(id).cancelling);
    }
}

#[test]
fn a_file_from_before_the_packing_is_not_taken_for_the_result() {
    let mut t = Stage::new("train-foreign");
    let id = t.add_training();
    t.away_folder(id).create_dir_all().unwrap();
    t.model(id).write("another job's").unwrap();
    cancel(&mut t.s, id);
    t.settle();
    assert_eq!(t.error(id), (Status::Stopped, None));
}

#[test]
fn a_cancel_that_came_too_late_keeps_the_model() {
    let (mut t, id) = Stage::training("train-cancel");
    cancel(&mut t.s, id);
    t.fake.views.borrow_mut().push_back(Ok(trained()));
    t.run(At::Word(id));
    t.steps();
    assert!(t.item(id).holds_a_voice() && t.model(id).is_file());
}

#[test]
fn details_that_cannot_be_read_do_not_cost_the_model() {
    let (mut t, id) = Stage::training("train-told");
    let results = vec![file("out-0000.mimvoice", MODEL), file("out-0000.done.json", "{")];
    t.hears(Ok(vec![View { results, next: 2, ..view(State::Done, 5) }]));
    t.steps();
    assert_eq!((t.item(id).holds_a_voice(), t.item(id).elapsed_s), (true, None));
}

#[test]
fn a_done_job_without_a_model_is_listed_once_more_and_then_fails() {
    let (mut t, id) = Stage::training("train-none");
    t.hears(Ok(vec![view(State::Done, 5)]));
    t.steps();
    assert_eq!(t.item(id).status, Status::Running);
    t.hears(Ok(vec![view(State::Done, 5)]));
    t.steps();
    assert_eq!(t.error(id), (Status::Failed, Some("The cloud no longer has the result.")));
}

const CHANGED: &str = "The recordings of this voice changed. Start the training again.";

#[test]
fn recordings_that_changed_before_the_job_was_taken_fail_the_item_unpaid() {
    for is_packed in [true, false] {
        for change in [
            |t: &Stage| t.recording("part2.wav").write(wav(59.0)).unwrap(),
            |t: &Stage| t.recording("part2.wav").write([wav(60.0), b"LIST\0\0\0\0".to_vec()].concat()).unwrap(),
            |t: &Stage| t.recording("part3.wav").write(wav(5.0)).unwrap(),
            |t: &Stage| t.recording("part1.wav").remove_file().unwrap(),
        ] {
            let mut t = Stage::new("train-changed");
            let id = t.add_training();
            if is_packed {
                t.pack(id);
            }
            change(&t);
            let mut t = t.restarted();
            assert_eq!(t.exports(), 0, "another recording is not packed");
            t.steps();
            assert_eq!((t.error(id), t.log()), ((Status::Failed, Some(CHANGED)), vec![]));
        }
    }
}

/// Of the same length, so the price would be the same.
#[test]
fn a_recording_replaced_by_one_as_long_is_not_what_was_paid_for() {
    fn replaced(t: &Stage) {
        let file = std::fs::File::options().write(true).open(t.recording("part2.wav")).unwrap();
        file.set_modified(std::time::SystemTime::now() + std::time::Duration::from_secs(60)).unwrap();
    }
    for is_packed in [false, true] {
        let mut t = Stage::new("train-as-long");
        let id = t.add_training();
        if is_packed {
            t.pack(id);
        }
        replaced(&t);
        if !is_packed {
            t.pack(id);
        }
        t.steps();
        assert_eq!((t.error(id), t.log()), ((Status::Failed, Some(CHANGED)), vec![]), "{is_packed}");
    }
    let mut t = Stage::new("train-as-long-sent");
    let id = t.add_training();
    t.pack(id);
    let taken = t.taken();
    t.fake.takes.borrow_mut().push_back(Ok(taken));
    let part = t.recording("part1.wav");
    t.fake.meanwhile = RefCell::new(Some(("data-01.wav", Box::new(move || part.write(wav(60.5)).unwrap()))));
    t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
    t.steps();
    t.run(At::Word(id));
    assert_eq!((t.count("start"), t.error(id)), (0, (Status::Failed, Some(CHANGED))));
}

#[test]
fn recordings_that_changed_while_they_were_sent_bring_the_credits_back() {
    let mut t = Stage::new("train-late");
    let id = t.add_training();
    t.pack(id);
    let taken = t.taken();
    t.fake.takes.borrow_mut().push_back(Ok(taken));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.recording("part1.wav").write(wav(10.0)).unwrap();
    t.run(At::Step(id));
    assert_eq!((t.away(id).cancelling, t.count("put")), (true, 0));
    t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
    t.run(At::Word(id));
    assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(CHANGED)), 10));
}

#[test]
fn a_recording_added_while_the_paid_ones_are_sent_changes_nothing() {
    let mut t = Stage::new("train-more");
    let id = t.add_training();
    t.pack(id);
    let taken = t.taken();
    t.fake.takes.borrow_mut().push_back(Ok(taken));
    t.run(At::Step(id));
    t.run(At::Step(id));
    t.recording("part3.wav").write(wav(5.0)).unwrap();
    t.run(At::Step(id));
    assert_eq!((t.away(id).cancelling, t.count("put")), (false, FILES.len()));
}

#[test]
fn a_recording_added_after_the_payment_does_not_cancel_when_new_links_are_needed() {
    for is_restart in [true, false] {
        let mut t = Stage::new("train-links");
        let id = t.add_training();
        t.pack(id);
        let taken = t.taken();
        t.fake.takes.borrow_mut().extend([Ok(taken.clone()), Ok(taken)]);
        while t.away(id).job.is_none() {
            t.run(At::Step(id));
        }
        t.recording("part3.wav").write(wav(5.0)).unwrap();
        if is_restart {
            let takes = t.fake.takes.take();
            t = t.restarted();
            t.fake.takes = takes.into();
        } else {
            t.fake.troubles.borrow_mut().push_back(Trouble::LinkRefused);
        }
        t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
        t.steps();
        let away = t.away(id);
        assert_eq!((away.cancelling, &away.fault, away.phase), (false, &None, Phase::Starting), "{is_restart}");
        let job = t.fake.jobs.borrow().last().unwrap().clone();
        assert_eq!(job.files.len(), FILES.len(), "the files that were paid for");
    }
}

#[test]
fn a_recording_added_after_a_lost_answer_does_not_hide_a_job_that_may_be_paid() {
    for (is_restart, is_cancelled) in [(false, false), (true, false), (false, true), (true, true)] {
        let mut t = Stage::new("train-lost");
        let id = t.add_training();
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.steps();
        assert_eq!((t.count("take"), &t.away(id).job), (1, &None));
        t.recording("part3.wav").write(wav(5.0)).unwrap();
        let first = t.fake.jobs.borrow()[0].clone();
        if is_restart {
            t = t.restarted();
        }
        let taken = t.taken();
        t.fake.takes.borrow_mut().push_back(Ok(taken));
        if is_cancelled {
            t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
            cancel(&mut t.s, id);
            t.later();
            t.steps();
            t.run(At::Word(id));
            assert_eq!((t.error(id), t.count("cancel")), ((Status::Stopped, None), 1));
        } else {
            t.fake.views.borrow_mut().push_back(Ok(view(State::Starting, 1)));
            t.later();
            t.steps();
            assert_eq!((t.away(id).phase, &t.away(id).fault), (Phase::Starting, &None), "{is_restart}");
        }
        let again = t.fake.jobs.borrow().last().unwrap().clone();
        assert_eq!((again.r#ref, again.files), (first.r#ref, first.files));
    }
}

#[test]
fn a_recording_changed_after_a_lost_answer_brings_the_credits_of_a_paid_job_back() {
    for change in [
        |t: &Stage| t.recording("part1.wav").write(wav(10.0)).unwrap(),
        |t: &Stage| t.recording("part1.wav").remove_file().unwrap(),
    ] {
        let mut t = Stage::new("train-lost-change");
        let id = t.add_training();
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.steps();
        change(&t);
        let taken = t.taken();
        t.fake.takes.borrow_mut().push_back(Ok(taken));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.later();
        t.steps();
        assert_eq!((t.count("take"), t.count("put")), (2, 0));
        assert_eq!(t.fake.jobs.borrow()[0].files, t.fake.jobs.borrow()[1].files);
        t.run(At::Word(id));
        assert_eq!((t.error(id), t.away(id).returned), ((Status::Failed, Some(CHANGED)), 10));
    }
}

#[test]
fn the_server_is_asked_for_a_training_only_once_the_queues_file_says_that_it_may_have_it() {
    for is_cancelled in [false, true] {
        let mut t = Stage::new("train-check-unsaved");
        let id = t.add_training();
        t.pack(id);
        t.is_disk_full = true;
        t.run(At::Step(id));
        t.later();
        assert_eq!((t.away(id).checked, t.due()), (true, vec![]));
        if is_cancelled {
            cancel(&mut t.s, id);
            t.settle();
            assert_eq!((t.error(id), t.due()), ((Status::Stopped, None), vec![]), "the server knows nothing of it");
            continue;
        }
        t.is_disk_full = false;
        t.settle();
        assert_eq!((t.due(), &t.saved[0]["away"]["checked"]), (vec![At::Step(id)], &json!(true)));
    }
}

#[test]
fn a_voice_deleted_after_a_lost_answer_brings_the_credits_of_a_paid_job_back() {
    for (is_restart, is_cancelled) in [(false, false), (true, false), (false, true), (true, true)] {
        let mut t = Stage::new("train-lost-voice");
        let id = t.add_training();
        t.pack(id);
        t.fake.takes.borrow_mut().push_back(Err(offline()));
        t.steps();
        let first = t.fake.jobs.borrow()[0].clone();
        t.folder.dir().join("voices/anna").remove_dir_all().unwrap();
        if is_restart {
            t = t.restarted();
            // The voice is gone before anything is asked.
            t.s.cloud.desk.forget(id);
            t.s.cloud.desk.due = Some(Vec::new());
        }
        t.s.shell.voices = vec![VoiceInfo { id: "ben".into(), ..Default::default() }];
        if is_cancelled {
            cancel(&mut t.s, id);
        }
        let taken = t.taken();
        t.fake.takes.borrow_mut().push_back(Ok(taken));
        t.fake.views.borrow_mut().push_back(Ok(View { returned: 10, ..view(State::Cancelled, 2) }));
        t.later();
        t.steps();
        assert_eq!(t.count("put"), 0);
        let again = t.fake.jobs.borrow().last().unwrap().clone();
        assert_eq!((again.r#ref, again.files), (first.r#ref, first.files));
        t.run(At::Word(id));
        let why = crate::i18n::t("speak.voice_not_found");
        let end = if is_cancelled { (Status::Stopped, None) } else { (Status::Failed, Some(why.as_str())) };
        assert_eq!((t.error(id), t.away(id).returned, t.count("cancel")), (end, 10, 1), "{is_restart}");
    }
}

#[test]
fn a_voice_deleted_before_the_server_was_asked_ends_the_item_here() {
    let mut t = Stage::new("train-voice-early");
    let id = t.add_training();
    t.pack(id);
    t.s.shell.voices = vec![VoiceInfo { id: "ben".into(), ..Default::default() }];
    t.run(At::Step(id));
    let why = crate::i18n::t("speak.voice_not_found");
    assert_eq!((t.error(id), t.log()), ((Status::Failed, Some(why.as_str())), vec![]));
}

#[test]
fn a_trained_voice_of_a_lost_queue_survives_an_item_that_gets_its_number() {
    let mut t = Stage::new("train-number");
    let old = t.away_folder(1);
    old.create_dir_all().unwrap();
    old.join("out-0000.mimvoice").write("old").unwrap();
    let id = t.add_training();
    assert_eq!((id, t.exports()), (1, 1));
    assert_eq!(old.with_file_name("1-kept-1").unwrap().join("out-0000.mimvoice").read_to_string().unwrap(), "old");
}

#[cfg(unix)]
#[test]
fn a_trained_voice_that_cannot_be_moved_aside_is_not_deleted() {
    use std::os::unix::fs::PermissionsExt;
    let mut t = Stage::new("train-number-stuck");
    let old = t.away_folder(1);
    old.create_dir_all().unwrap();
    old.join("out-0000.mimvoice").write("old").unwrap();
    let all = old.parent().unwrap();
    let may_write = |mode| std::fs::set_permissions(&all, std::fs::Permissions::from_mode(mode)).unwrap();
    may_write(0o555);
    // The system lets root write anywhere.
    let is_root = std::fs::write(all.join("probe"), "").is_ok();
    let id = t.add_training();
    t.later();
    may_write(0o755);
    if !is_root {
        let why = crate::i18n::t("voices.save_file_failed");
        assert_eq!((t.exports(), t.error(id)), (0, (Status::Failed, Some(why.as_str()))));
        assert!(old.join("out-0000.mimvoice").is_file());
    }
}

#[test]
fn an_answer_for_a_row_that_is_another_job_now_leaves_it_alone() {
    let (mut t, id) = Stage::trained("train-another");
    add_voice(&mut t.s, id);
    t.s.queue.away_mut(id, |away| away.reference = "another".into());
    t.engine_says(Ok(json!({ "voice": { "id": "anna-2", "name": "Anna", "trained": true } })));
    assert!(t.item(id).holds_a_voice() && t.model(id).is_file());
}

#[test]
fn a_voice_is_not_added_while_the_data_folder_moves() {
    let (mut t, id) = Stage::trained("train-moves");
    crate::ui::relocate::scene_confirm(&mut t.s);
    t.s.shell.data_dir = t.folder.dir();
    add_voice(&mut t.s, id);
    assert!(asked(&t, "voices.import").is_empty() && !is_adding(&t.s, id));
    t.s.relocate = Default::default();
    add_voice(&mut t.s, id);
    assert!(is_adding(&t.s, id));
}

const PERSONAL: &str =
    "This voice, or one of its recordings, is for personal use only. The cloud cannot train with it.";
const UNKNOWN: &str =
    "Mimvox does not know whether a model made this voice. Answer the question about it, then try again.";
const TOO_LONG: &str =
    "The training took too long in the cloud. Start it again with fewer epochs or at a faster speed.";

#[test]
fn a_training_that_the_worker_may_not_do_does_not_blame_the_recordings() {
    let not_for_sale = "The voice cannot be used in Commercial mode.";
    for (word, said) in [("personal_voice", PERSONAL), ("voice_origin_unknown", UNKNOWN)] {
        let (mut t, id) = Stage::training("train-origin");
        let error = Some(Fault { code: "bad_request".into(), message: format!("{not_for_sale} ({word})") });
        t.hears(Ok(vec![View { error, returned: 10, ..view(State::Failed, 5) }]));
        assert_eq!(t.error(id), (Status::Failed, Some(said)));
    }
}

#[test]
fn a_failed_training_says_what_the_user_can_do() {
    for (code, said) in [
        ("bad_request", "The cloud could not train with these recordings. Check them in Record, then start again."),
        ("not_ready", "The graphics card in the cloud failed. Start the training again."),
        ("no_memory", "The graphics card in the cloud failed. Start the training again."),
        ("timeout", TOO_LONG),
        ("late", TOO_LONG),
        ("strange", "The cloud could not make this."),
    ] {
        let (mut t, id) = Stage::training("train-failed");
        let error = Some(Fault { code: code.into(), message: "English".into() });
        t.hears(Ok(vec![View { error, returned: 10, ..view(State::Failed, 5) }]));
        assert_eq!(t.error(id), (Status::Failed, Some(said)));
        assert!(!t.away_folder(id).exists());
    }
}
