use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::i18n::{Lang, set_for_thread, t, tf};
use crate::state::{AppState, Screen};
use crate::ui::away::{Where, pack};
use crate::ui::queue::jobs::NewJob;
use crate::ui::queue::store::Folder;
use crate::ui::queue::{self, Item, Kind, Status};
use crate::ui::{CPU_HEAVY, cloud, license, shell};
use rune::runtime::{Env, Runtime};
use serde_json::{Value, json};

const DUB: u64 = 1;
const TRAINING: u64 = 2;

fn film(folder: &Folder) -> FullPath {
    folder.dir().join("film.mp4")
}

fn recording(folder: &Folder, n: u32) -> FullPath {
    folder.dir().join("voices/sage/dataset").child(format!("part{n}.wav")).unwrap()
}

/// A paused queue with a dub of 49 minutes and a training of 6.4 minutes at 300 epochs.
fn rows() -> (AppState, Folder) {
    set_for_thread(Lang::En);
    let (mut s, folder) = (AppState::default(), Folder::new(&format!("measure-{}", uuid::Uuid::new_v4())));
    cloud::demo_training(&mut s);
    s.screen = Screen::Queue;
    s.shell.set_engine(shell::EngineStatus::Ready { device: None, tts: None, rvc: None });
    s.shell.voices = vec![shell::VoiceInfo { id: "sage".into(), name: "Sage".into(), ..Default::default() }];
    s.shell.data_dir = folder.dir();
    s.away.root = Some(folder.dir());
    s.shell.asked = Some(Vec::new());
    for kind in [cloud::Kind::Dub, cloud::Kind::Train] {
        s.settings.cloud_consent.insert(kind, 1);
    }
    film(&folder).write("a film").unwrap();
    recording(&folder, 1).parent().unwrap().create_dir_all().unwrap();
    for n in [1, 2] {
        recording(&folder, n).write(pack::tests::wav(192.0)).unwrap();
    }
    s.queue.set_paused(true);
    let job = |kind, title: &str, method, params, about| NewJob {
        kind,
        title: title.into(),
        voice_id: "sage".into(),
        voice: "Sage".into(),
        lang: "en".into(),
        preset: String::new(),
        method,
        params,
        source: (kind == Kind::Dub).then(|| film(&folder).to_path_buf()),
        about,
        chapters: None,
    };
    let params = json!({
        "path": film(&folder), "voice_id": "sage", "target_language": "en", "model": "zonos", "review": false,
        "output": "video", "keep_background": false, "output_format": "mp3",
    });
    let about = json!({ "mode": "dub", "audio_s": 2_940.0 });
    s.queue.add_job(job(Kind::Dub, "film.mp4", "redub.dub", params, about), 0.0);
    let params = json!({ "voice_id": "sage", "epochs": 300 });
    s.queue.add_job(job(Kind::Train, "Sage", "train.start", params, json!({ "epochs": 300 })), 0.0);
    (s, folder)
}

/// Another file of the same length and size.
fn saved_again(file: &FullPath) {
    let file = std::fs::File::options().write(true).open(file).unwrap();
    file.set_modified(std::time::SystemTime::now() + std::time::Duration::from_secs(60)).unwrap();
}

fn window(s: AppState) -> Runtime<AppState> {
    let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
    let mut rt = Runtime::with_text(s, crate::ui::view, (1320.0, 820.0), Env::new(true, 1.0), text);
    rt.poll = Some(|s, _, tx| {
        shell::settle(s, tx);
        false
    });
    draw(&mut rt);
    rt
}

fn draw(rt: &mut Runtime<AppState>) {
    rt.frame(0.0);
    rt.frame(0.6);
    for _ in 0..40 {
        if !rt.frame(0.1) {
            break;
        }
    }
}

fn click(rt: &mut Runtime<AppState>, key: &str) {
    rt.click(key);
    draw(rt);
}

fn has(rt: &Runtime<AppState>, key: &str) -> bool {
    rt.elements().iter().any(|e| e.key.as_deref() == Some(key))
}

fn said(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
    let inside = |path: &str| path.split('/').any(|part| part == key);
    rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text).collect()
}

fn asked(s: &AppState, method: &str) -> usize {
    s.shell.asked.as_ref().unwrap().iter().filter(|(of, _)| of == method).count()
}

fn answers(rt: &mut Runtime<AppState>, answer: Value) {
    let id = rt.state.shell.asked.as_ref().unwrap().len() as u64;
    rt.update(|s, _| queue::on_engine(s, &EngineMsg::Response { id, result: Ok(answer) }));
    draw(rt);
}

fn probe() -> Value {
    // The preview lasts as long as the header says.
    json!({ "duration_s": 2_940.0, "has_audio": true, "has_video": true, "format": "mp4" })
}

fn answer(id: u64, folder: &Folder) -> Value {
    if id == TRAINING {
        return json!({ "level": "trainable", "recommended_epochs": 300 });
    }
    let preview = folder.dir().join("preview.wav");
    preview.write(crate::ui::away::fetch::test_wav(100, 1, None, &vec![0; 2_940 * 100])).unwrap();
    let mut probe = probe();
    probe["preview_path"] = json!(preview);
    probe
}

fn opens(rt: &mut Runtime<AppState>, id: u64, folder: &Folder) {
    click(rt, &format!("queue-send-{id}"));
    answers(rt, answer(id, folder));
}

fn chooses(rt: &mut Runtime<AppState>, id: u64, folder: &Folder) {
    opens(rt, id, folder);
    click(rt, "queue-where-cloud-0");
    assert!(has(rt, "queue-rest-send"), "{:?}", said(rt, "queue-where-list"));
}

fn item(rt: &Runtime<AppState>, id: u64) -> &Item {
    rt.state.queue.get(id).unwrap()
}

fn toasts(rt: &Runtime<AppState>) -> Vec<String> {
    rt.state.shell.toasts.iter().map(|toast| toast.text.clone()).collect()
}

fn heavy() -> std::sync::RwLockReadGuard<'static, ()> {
    CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner())
}

const ROWS: [(u64, &str, &str, &str); 2] = [
    (DUB, "redub.probe", "Reading the file…", "1,176 credits"),
    (TRAINING, "dataset.summary", "The recordings are being measured…", "288 credits"),
];

#[test]
fn a_row_is_measured_when_its_menu_opens_and_sent_for_the_price_that_it_showed() {
    let _heavy = heavy();
    for (id, method, measuring, cost) in ROWS {
        let (s, folder) = rows();
        let was = s.queue.get(id).unwrap().clone();
        let mut rt = window(s);
        assert_eq!((asked(&rt.state, method), rt.state.cloud.asked), (0, 0));
        assert_eq!(said(&rt, &format!("queue-send-{id}")), ["Send to the cloud"]);
        click(&mut rt, &format!("queue-send-{id}"));
        assert_eq!((said(&rt, "queue-where-note"), asked(&rt.state, method)), (vec![measuring.into()], 1));
        assert!(!has(&rt, "queue-where-cloud-0"));
        answers(&mut rt, answer(id, &folder));
        assert!(said(&rt, "queue-where-cloud-0").contains(&cost.into()), "{:?}", said(&rt, "queue-where-list"));
        let new_voice = tf("cloud.comes_as_new", &[("name", &"Sage")]);
        assert_eq!(said(&rt, "queue-where-list").contains(&new_voice), id == TRAINING);
        click(&mut rt, "queue-where-cloud-0");
        assert!(item(&rt, id).away.is_none(), "a choice alone sends nothing");
        assert_eq!(said(&rt, "queue-rest-send"), [format!("Send to the cloud · {cost}")]);
        click(&mut rt, "queue-rest-send");
        let sent = item(&rt, id);
        let away = sent.away.as_ref().unwrap();
        assert_eq!((sent.status, &sent.kind, away.was.as_deref()), (Status::Running, &was.kind, Some(&was)));
        assert_eq!(crate::i18n::grouped(away.credits.into()) + " credits", cost);
        assert_eq!((rt.state.queue.items.len(), asked(&rt.state, method)), (2, 1));
    }
}

#[test]
fn files_that_changed_after_their_price_are_not_sent_and_the_row_says_why() {
    let _heavy = heavy();
    type Case = (u64, fn(&Folder), &'static str);
    let cases: [Case; 5] = [
        (DUB, |f| film(f).write("another film").unwrap(), "cloud.media_changed"),
        (DUB, |f| film(f).remove_file().unwrap(), "cloud.media_changed"),
        (TRAINING, |f| recording(f, 3).write("more").unwrap(), "cloud.recordings_changed"),
        (TRAINING, |f| saved_again(&recording(f, 1)), "cloud.recordings_changed"),
        (TRAINING, |f| recording(f, 1).remove_file().unwrap(), "cloud.recordings_changed"),
    ];
    for (id, change, why) in cases {
        let (s, folder) = rows();
        let was = s.queue.get(id).unwrap().clone();
        let mut rt = window(s);
        chooses(&mut rt, id, &folder);
        change(&folder);
        click(&mut rt, "queue-rest-send");
        let why = tf("cloud.unsent", &[("why", &t(why))]);
        assert_eq!((toasts(&rt), item(&rt, id).unsent.is_some()), (vec![why.clone()], true));
        assert!(said(&rt, &format!("queue-job-{id}"))[0].contains(&why));
        assert_eq!(*item(&rt, id), Item { unsent: item(&rt, id).unsent.clone(), ..was });
        assert!(rt.state.queue.chooser.place() == Where::Here && !has(&rt, "queue-rest-send"));
        let measured = asked(&rt.state, "redub.probe") + asked(&rt.state, "dataset.summary");
        click(&mut rt, &format!("queue-send-{id}"));
        let again = asked(&rt.state, "redub.probe") + asked(&rt.state, "dataset.summary");
        assert_eq!((measured, again), (1, 2), "the next menu measures the files that are there now");
    }
}

#[test]
fn a_job_that_the_cloud_does_not_take_says_so_in_the_menu() {
    let _heavy = heavy();
    type Case = (u64, fn(&mut Item), &'static str);
    fn method(item: &mut Item, method: &'static str) {
        item.job.as_mut().unwrap().method = method;
    }
    const ONLY_DUB: &str = "The cloud makes only whole dubs from Edit. This computer makes this job.";
    let cases: [Case; 8] = [
        (DUB, |i| method(i, "redub.render"), ONLY_DUB),
        (DUB, |i| method(i, "redub.transcribe"), ONLY_DUB),
        (DUB, |i| method(i, "redub.tracks"), ONLY_DUB),
        (DUB, |i| method(i, "redub.tracks_export"), ONLY_DUB),
        (
            DUB,
            |i| i.params["review"] = true.into(),
            "The cloud dubs without a review. This job stops for one, so this computer makes it.",
        ),
        (
            DUB,
            |i| i.params["images"] = json!([{ "path": "/a.jpg" }]),
            "The cloud cannot add photos yet. This computer makes this job.",
        ),
        (
            TRAINING,
            |i| {
                method(i, "train.resume");
                i.status = Status::Paused;
            },
            "This training has begun on this computer, so it can only go on here.",
        ),
        (
            TRAINING,
            |i| method(i, "train.resume"),
            "This training has begun on this computer, so it can only go on here.",
        ),
    ];
    for (id, change, why) in cases {
        let (mut s, _folder) = rows();
        s.queue.change(id, change);
        if s.queue.get(id).unwrap().goes_on() {
            s.shell.voices[0].paused = Some(Default::default());
        }
        let mut rt = window(s);
        click(&mut rt, &format!("queue-send-{id}"));
        assert_eq!(said(&rt, "queue-where-note"), [why]);
        assert!(!has(&rt, "queue-where-cloud-0") && rt.state.cloud.asked == 0);
        rt.update(|s, _| queue::rest::demo_press(s));
        assert!(item(&rt, id).away.is_none());
    }
}

#[test]
fn a_training_with_a_checkpoint_stays_here_also_when_its_row_does_not_know() {
    let _heavy = heavy();
    let (mut s, _folder) = rows();
    s.shell.voices[0].paused = Some(Default::default());
    let row = s.queue.get(TRAINING).unwrap().clone();
    let why = queue::to_cloud::model(&s, &row).unwrap_err();
    assert_eq!(why, t("cloud.row_training_begun").into());
}

#[test]
fn a_job_that_was_cut_off_before_anything_was_made_can_go() {
    let _heavy = heavy();
    for (id, ..) in ROWS {
        let (mut s, folder) = rows();
        s.queue.app_closed(id);
        assert!(s.queue.get(id).unwrap().is_interrupted());
        let mut rt = window(s);
        chooses(&mut rt, id, &folder);
        click(&mut rt, "queue-rest-send");
        assert_eq!(item(&rt, id).status, Status::Running);
    }
}

#[test]
fn what_the_screens_refuse_the_rows_refuse_in_the_same_words() {
    let _heavy = heavy();
    let summary = |level: &str| json!({ "level": level });
    let length = |seconds: f32| {
        let mut probe = probe();
        probe["duration_s"] = seconds.into();
        probe
    };
    let mut silent = probe();
    silent["has_audio"] = false.into();
    let cases = [
        (TRAINING, summary("too_short"), "train.too_short"),
        (TRAINING, summary("zero_shot"), "train.zero_shot_only"),
        (DUB, silent, "redub.no_audio_track"),
        (DUB, length(2_940.0), "cloud.no_length"),
    ];
    for (id, answer, why) in cases {
        let (s, _folder) = rows();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-send-{id}"));
        answers(&mut rt, answer);
        assert!(said(&rt, "queue-where-list").contains(&t(why)), "{why}: {:?}", said(&rt, "queue-where-list"));
        rt.update(|s, _| queue::rest::demo_press(s));
        assert!(item(&rt, id).away.is_none(), "{why}");
    }
}

#[test]
fn a_row_shares_the_questions_and_the_red_state_of_the_other_rows() {
    let _heavy = heavy();
    for (id, consent) in [(DUB, "cloud.consent_text_dub"), (TRAINING, "cloud.consent_text_train")] {
        let (mut s, folder) = rows();
        s.settings.cloud_consent.clear();
        let mut rt = window(s);
        chooses(&mut rt, id, &folder);
        click(&mut rt, "queue-rest-send");
        let start = t(consent).chars().take(40).collect::<String>();
        assert!(said(&rt, "cloud-consent").iter().any(|said| said.starts_with(&start)));
        click(&mut rt, "cloud-consent-yes");
        assert!(item(&rt, id).away.is_some());

        let (mut s, folder) = rows();
        s.cloud.balance = Some(20);
        let mut rt = window(s);
        opens(&mut rt, id, &folder);
        assert!(said(&rt, "queue-where-cloud-0").contains(&"Not enough credits: you have 20.".into()));
        click(&mut rt, "queue-where-cloud-0");
        assert!(!has(&rt, "queue-rest-send"));

        let (mut s, _folder) = rows();
        license::demo(&mut s, true, false);
        let mut rt = window(s);
        click(&mut rt, &format!("queue-send-{id}"));
        assert_eq!(said(&rt, "queue-where-note"), ["The cloud works in Commercial mode only."]);
        let measured = asked(&rt.state, "redub.probe") + asked(&rt.state, "dataset.summary");
        assert_eq!(measured, 0, "nothing is measured for no price");
    }
}

#[test]
fn a_row_that_changed_or_began_after_its_price_was_shown_is_not_sent() {
    let _heavy = heavy();
    type Change = fn(&mut AppState, u64);
    let changes: [(Change, &str); 4] = [
        (|s, id| s.queue.change(id, |i| i.params["speed"] = 1.25.into()), "cloud.row_changed"),
        (|s, id| s.queue.change(id, |i| i.params["epochs"] = 20.into()), "cloud.row_changed"),
        (|s, id| s.queue.started(id), "cloud.row_gone"),
        (|s, id| s.queue.remove(id), "cloud.row_gone"),
    ];
    for (id, ..) in ROWS {
        for (change, why) in changes {
            let (s, folder) = rows();
            let mut rt = window(s);
            chooses(&mut rt, id, &folder);
            rt.update(|s, _| {
                change(s, id);
                queue::rest::demo_press(s);
            });
            assert_eq!(toasts(&rt), [t(why)]);
            assert!(rt.state.queue.get(id).is_none_or(|item| item.away.is_none()));
        }
    }
}

#[test]
fn a_row_whose_voice_is_gone_says_so_as_its_turn_would() {
    let _heavy = heavy();
    for (id, key) in [(DUB, "redub.voice_gone"), (TRAINING, "train.voice_gone")] {
        let (mut s, _folder) = rows();
        s.queue.change(id, |i| i.voice_id = "deleted".into());
        let row = s.queue.get(id).unwrap().clone();
        assert!(shell::voices_listed(&s));
        assert_eq!(queue::to_cloud::model(&s, &row).unwrap_err(), tf(key, &[("voice", &"Sage")]).into());
    }
}

#[test]
fn a_refusal_in_an_open_menu_is_measured_again_in_the_language_of_now() {
    let _heavy = heavy();
    let (mut s, _folder) = rows();
    let row = s.queue.get(DUB).unwrap().clone();
    super::demo(&mut s, &row, super::redub::to_cloud::demo_film(60.0));
    shell::language_changed(&mut s);
    assert!(super::of(&s, &row).is_some());
    s.queue.measured.as_mut().unwrap().found = Some(Err("old language".into()));
    shell::language_changed(&mut s);
    assert!(super::of(&s, &row).is_none());
}

#[test]
fn another_language_of_the_app_clears_the_choice() {
    let _heavy = heavy();
    for (id, ..) in ROWS {
        let (s, folder) = rows();
        let mut rt = window(s);
        chooses(&mut rt, id, &folder);
        assert!(has(&rt, "queue-rest-send"));
        set_for_thread(Lang::De);
        rt.update(|s, _| shell::language_changed(s));
        draw(&mut rt);
        let (place, said) = (rt.state.queue.chooser.place(), toasts(&rt));
        set_for_thread(Lang::En);
        assert!(place == Where::Here && !has(&rt, "queue-rest-send") && said.len() == 1, "{said:?}");
        assert!(item(&rt, id).away.is_none());
    }
}

#[test]
fn a_film_replaced_while_the_engine_is_away_is_not_sent_for_the_price_of_the_old_one() {
    #[derive(Debug, PartialEq)]
    enum At {
        Menu,
        Chosen,
        Consent,
    }
    let _heavy = heavy();
    for at in [At::Menu, At::Chosen, At::Consent] {
        let (mut s, folder) = rows();
        if at == At::Consent {
            s.settings.cloud_consent.clear();
        }
        let mut rt = window(s);
        opens(&mut rt, DUB, &folder);
        if at != At::Menu {
            click(&mut rt, "queue-where-cloud-0");
        }
        if at == At::Consent {
            click(&mut rt, "queue-rest-send");
            assert!(has(&rt, "cloud-consent-yes"));
        }
        rt.update(|s, _| {
            s.shell.set_engine(shell::EngineStatus::Starting { since: 0.0 });
            queue::on_engine(s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
        });
        draw(&mut rt);
        film(&folder).write("another film").unwrap();
        rt.update(|s, _| s.shell.set_engine(shell::EngineStatus::Ready { device: None, tts: None, rvc: None }));
        draw(&mut rt);
        let mut short = answer(DUB, &folder);
        short["duration_s"] = 120.0.into();
        folder.dir().join("preview.wav").write(crate::ui::away::fetch::test_wav(100, 1, None, &[0; 200])).unwrap();
        answers(&mut rt, short);
        if at == At::Consent {
            click(&mut rt, "cloud-consent-yes");
            assert_eq!(toasts(&rt), [t("cloud.order_changed")]);
        }
        rt.update(|s, _| queue::rest::demo_press(s));
        assert!(item(&rt, DUB).away.is_none(), "{at:?}");
        assert!(rt.state.queue.chooser.place() == Where::Here);
        if has(&rt, "queue-where-cloud-0") {
            assert!(!said(&rt, "queue-where-cloud-0").contains(&"1,176 credits".into()), "{at:?}");
        }
    }
}

#[test]
fn a_film_replaced_while_it_is_read_has_no_price() {
    let _heavy = heavy();
    let changes = [|f: &Folder| film(f).write("another film").unwrap(), |f: &Folder| saved_again(&film(f))];
    for change in changes {
        let (s, folder) = rows();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-send-{DUB}"));
        change(&folder);
        answers(&mut rt, answer(DUB, &folder));
        assert_eq!(said(&rt, "queue-where-note"), [CHANGED_WHILE_READ]);
        assert!(!has(&rt, "queue-where-cloud-0"));
        rt.update(|s, _| queue::rest::demo_press(s));
        assert!(item(&rt, DUB).away.is_none());
    }
}

const CHANGED_WHILE_READ: &str =
    "The file changed while it was being read, so it has no price. Try again when it is saved.";
