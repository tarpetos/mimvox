//! The button of a row that sends it to the cloud: a row of this computer, or a cloud book that ended with chapters
//! missing, of which they alone are sent, for the same folder.

use super::measure::{self, Found};
use super::{Item, to_cloud};
use crate::i18n::{lang, t, tf};
use crate::state::{AppState, Screen};
use crate::ui::away::{Where, pack};
use crate::ui::cloud::chooser::{self, Bar, Chooser, Go, Order, Press, Rules};
use crate::ui::cloud::{self, Lack};
use crate::ui::components::{Button, Tone, icons};
use crate::ui::normox;
use crate::ui::shell;
use crate::ui::theme::Palette;
use rune::{El, el, row};

/// What the open menu, or the send button, is for.
pub enum Chosen {
    Rest {
        id: u64,
        draft: pack::Draft,
        /// Whether Normox was to read the job before.
        had_normox: bool,
    },
    Row {
        /// The row when the menu opened.
        item: Box<Item>,
        /// `None` until the cloud may take the row.
        made: Option<Result<Made, Lack>>,
    },
}

pub struct Made {
    draft: pack::Draft,
    order: Order,
    says: Option<String>,
    /// What the price was made from.
    found: Option<Found>,
}

impl Chosen {
    fn id(&self) -> u64 {
        match self {
            Chosen::Rest { id, .. } => *id,
            Chosen::Row { item, .. } => item.id,
        }
    }

    fn row(s: &AppState, item: Item) -> Chosen {
        let made = to_cloud::model(s, &item).ok().map(|model| {
            let draft = to_cloud::draft(s, &item, &model)?;
            let order = to_cloud::order(s, &item, &draft).ok_or_else(|| t("cloud.no_offer"))?;
            let says = to_cloud::says(s, &item, &draft);
            Ok(Made { draft, order, says, found: found(s, &item).cloned() })
        });
        Chosen::Row { item: Box::new(item), made }
    }
}

fn found<'a>(s: &'a AppState, item: &Item) -> Option<&'a Found> {
    measure::of(s, item)?.as_ref().ok()
}

/// What became of the chosen row since its menu opened.
#[derive(PartialEq)]
enum Since {
    Same,
    /// Another request, or another model reads it.
    Changed,
    Gone,
}

/// The worker writes its sentences in the app's language, so what is to be sent is another order now.
pub(in crate::ui) fn said_again(s: &mut AppState) {
    s.queue.measured.take_if(|measured| measured.is_refused());
    s.queue.chosen = s.queue.chosen.take().map(|chosen| match chosen {
        Chosen::Row { item, .. } => Chosen::row(s, *item),
        Chosen::Rest { id, draft, had_normox } => {
            Chosen::Rest { id, draft: pack::Draft { language: lang().code().to_owned(), ..draft }, had_normox }
        }
    });
}

fn of(s: &mut AppState) -> &mut Chooser {
    &mut s.queue.chooser
}

pub(super) fn chooser() -> Chooser {
    Chooser::new("queue-where", of, send)
        .with_rules(Rules { refuses, lacks, says, not_here: |_| None, kept: None })
        .elsewhere()
}

fn refuses(s: &AppState, order: &Order) -> Option<String> {
    match s.queue.chosen.as_ref()? {
        Chosen::Rest { id, .. } => cloud::no_rest(s, *id),
        Chosen::Row { item, made: Some(Ok(made)) } => to_cloud::refuses(s, item, &made.draft, order),
        Chosen::Row { .. } => None,
    }
}

fn lacks(s: &AppState) -> Option<Lack> {
    match s.queue.chosen.as_ref().filter(|_| s.screen == Screen::Queue)? {
        Chosen::Rest { .. } => None,
        Chosen::Row { item, made } => to_cloud::model(s, item).err().or_else(|| made.as_ref()?.as_ref().err().cloned()),
    }
}

fn says(s: &AppState) -> Option<String> {
    match s.queue.chosen.as_ref()? {
        Chosen::Row { made: Some(Ok(made)), .. } => {
            let said: Vec<_> = made.says.clone().into_iter().chain(cloud::few_chapters(s, &made.draft)).collect();
            (!said.is_empty()).then(|| said.join(" "))
        }
        Chosen::Rest { draft, had_normox, .. } => match draft.has_normox() {
            now if now == *had_normox => None,
            true => Some(t("cloud.rest_normox_on")),
            false => Some(t("cloud.rest_normox_off")),
        },
        _ => None,
    }
}

fn order(s: &AppState) -> Option<Order> {
    match s.queue.chosen.as_ref().filter(|_| s.screen == Screen::Queue)? {
        Chosen::Rest { id, draft, .. } => {
            s.queue.get(*id).filter(|item| cloud::has_rest(s, item))?;
            Order::book(draft)
        }
        Chosen::Row { item, made } => {
            let made = made.as_ref()?.as_ref().ok()?;
            let model = to_cloud::model(s, item).ok()?;
            (since(s, item) != Since::Gone && model == made.draft.model).then(|| made.order.clone())
        }
    }
}

fn since(s: &AppState, item: &Item) -> Since {
    match s.queue.get(item.id).filter(|now| to_cloud::has_button(now)) {
        None => Since::Gone,
        Some(now) if !to_cloud::is_same(now, item) => Since::Changed,
        Some(_) => Since::Same,
    }
}

pub(super) fn button(s: &AppState, p: Palette, item: &Item) -> Option<El> {
    let id = item.id;
    let (said, key) = if cloud::has_rest(s, item) {
        (t("cloud.send_rest"), format!("queue-rest-{id}"))
    } else if cloud::is_shown(s) && to_cloud::has_button(item) {
        (t("cloud.send"), format!("queue-send-{id}"))
    } else {
        return None;
    };
    let first = Button::new(said).small().key(key).on_press(move |s| open(s, id));
    if s.queue.chosen.as_ref().is_none_or(|chosen| chosen.id() != id) {
        return Some(first.build(p));
    }
    let Bar { chip, send: label } = s.queue.chooser.bar(s, p, order(s).as_ref(), false);
    Some(match (label, chip) {
        (Some(label), Some(chip)) => {
            let button =
                Button::new(label.text()).small().primary().icon(&icons::COIN).key("queue-rest-send").on_press(send);
            row().flex_wrap().justify_end().gap(6.0).center_y().child(chip).child(button.build(p))
        }
        // The chip would name this computer. The menu opens at `where`.
        _ => el().key("where").child(first.build(p)),
    })
}

pub fn overlay(s: &AppState, p: Palette) -> Option<El> {
    s.queue.chooser.choosing.then(|| s.queue.chooser.menu(s, p, order(s).as_ref(), None))?
}

pub(super) fn open(s: &mut AppState, id: u64) {
    s.queue.asks = None;
    if s.queue.chosen.as_ref().is_none_or(|chosen| chosen.id() != id) {
        let Some(item) = s.queue.get(id).cloned() else { return };
        let chosen = if to_cloud::has_button(&item) {
            s.queue.measured = None;
            measure::follow(s, &item);
            Chosen::row(s, item)
        } else {
            let Some(draft) = cloud::rest(s, id) else {
                return shell::toast(s, Tone::Danger, t("cloud.failed_missing_input"));
            };
            Chosen::Rest { id, had_normox: draft.has_normox(), draft }
        };
        chooser::pick(s, of, None, Where::Here);
        s.queue.chosen = Some(chosen);
        follow_normox(s);
    }
    let order = order(s);
    chooser::open(s, of, order.as_ref());
}

/// The rest of a book is read with Normox as that is set now. True when that changed what is to be sent. An engine that
/// is not ready has not said which languages Normox reads.
fn follow_normox(s: &mut AppState) -> bool {
    let Some(Chosen::Rest { draft, .. }) = &s.queue.chosen else { return false };
    let now = normox::wanted(s, draft.recipe.params["language"].as_str().unwrap_or_default());
    if !cloud::is_ready(s) || draft.has_normox() == now {
        return false;
    }
    if let Some(Chosen::Rest { draft, .. }) = &mut s.queue.chosen {
        draft.set_normox(now);
    }
    true
}

/// Without a menu and a choice nothing is to be sent.
pub(super) fn follow(s: &mut AppState) -> bool {
    if let Some(Chosen::Row { item, .. }) = &s.queue.chosen {
        let item = item.clone();
        measure::follow(s, &item);
    }
    // The consent's Yes is a press, which looks at the row itself.
    let turned = !cloud::is_asking(s) && (has_turned(s, false) || follow_normox(s));
    let order = s.queue.chooser.needs_order(s).then(|| order(s)).flatten();
    let turned = chooser::follow(s, of, order.as_ref(), true) || turned;
    if !s.queue.chooser.needs_order(s) {
        s.queue.chosen = None;
    }
    turned
}

/// Another request than the one that was priced is not sent: the user chooses again. True when the row is such a one.
fn has_turned(s: &mut AppState, is_press: bool) -> bool {
    let Some(Chosen::Row { item, made }) = &s.queue.chosen else { return false };
    let (id, model) = (item.id, to_cloud::model(s, item).ok());
    let is_other_model = matches!(made, Some(Ok(made)) if model.as_ref().is_some_and(|m| *m != made.draft.model));
    let found = found(s, item);
    let is_other_file = matches!(made, Some(Ok(made)) if found.is_some() && found != made.found.as_ref());
    let since = match since(s, item) {
        Since::Same if is_other_model || is_other_file => Since::Changed,
        since => since,
    };
    let is_new = made.is_none() && model.is_some();
    if since == Since::Same && !is_new {
        return false;
    }
    let now = s.queue.get(id).filter(|_| since != Since::Gone).cloned();
    s.queue.chosen = now.map(|item| Chosen::row(s, item));
    match since {
        Since::Same => {}
        Since::Changed => {
            let order = order(s);
            let why = if is_other_file { t("cloud.order_changed") } else { t("cloud.row_changed") };
            chooser::again(s, of, order.as_ref(), why);
        }
        Since::Gone => {
            chooser::pick(s, of, None, Where::Here);
            if is_press {
                shell::toast(s, Tone::Warning, t("cloud.row_gone"));
            }
        }
    }
    true
}

fn send(s: &mut AppState) {
    let Some(pressed) = chooser::pressed(s, of, false) else { return };
    if has_turned(s, true) || is_stale(s) {
        return;
    }
    follow_normox(s);
    let order = order(s);
    if let Press::Cloud(go) = pressed.go(s, order.as_ref()) {
        hand_over(s, go);
    }
}

/// The price was for other files than there are now: the row says so, and nothing is sent.
fn is_stale(s: &mut AppState) -> bool {
    let Some(Chosen::Row { item, .. }) = &s.queue.chosen else { return false };
    let (id, Some(why)) = (item.id, to_cloud::is_stale(s, item)) else { return false };
    chooser::pick(s, of, None, Where::Here);
    (s.queue.chosen, s.queue.measured) = (None, None);
    s.queue.change(id, |i| i.unsent = Some(why.clone()));
    shell::toast(s, Tone::Warning, tf("cloud.unsent", &[("why", &why)]));
    true
}

fn hand_over(s: &mut AppState, go: Go) {
    match &s.queue.chosen {
        Some(Chosen::Rest { id, draft, .. }) => {
            let (id, draft) = (*id, draft.clone());
            chooser::send_rest(s, go, id, draft);
        }
        Some(Chosen::Row { item, made: Some(Ok(made)) }) => {
            let (id, draft) = (item.id, made.draft.clone());
            chooser::send_row(s, go, id, draft);
        }
        _ => return,
    }
    // A refusal opens the menu again, for the same.
    if !s.queue.chooser.needs_order(s) {
        s.queue.chosen = None;
    }
}

pub(super) fn demo(s: &mut AppState, id: u64, draft: pack::Draft, is_open: bool) {
    s.queue.chosen = Some(Chosen::Rest { id, had_normox: draft.has_normox(), draft });
    let order = order(s);
    chooser::pick(s, of, order.as_ref(), Where::Cloud { tier: 1 });
    s.queue.chooser.choosing = is_open;
}

#[cfg(all(test, not(feature = "appstore")))]
pub(super) fn demo_press(s: &mut AppState) {
    send(s);
}

pub(super) fn demo_row(s: &mut AppState, id: u64, is_open: bool) {
    let measured = s.queue.measured.take();
    open(s, id);
    if let Some(measured) = measured {
        s.queue.measured = Some(measured);
        has_turned(s, false);
        let order = order(s);
        chooser::open(s, of, order.as_ref());
    }
    if !is_open {
        // A dub is made by one machine.
        let tier = u8::from(s.queue.get(id).is_some_and(|item| item.kind != super::Kind::Dub));
        let order = order(s);
        chooser::pick(s, of, order.as_ref(), Where::Cloud { tier });
    }
}

#[cfg(all(test, not(feature = "appstore")))]
mod tests {
    use super::*;
    use crate::i18n::{Lang, grouped, set_for_thread, tn};
    use crate::ui::queue::store::Folder;
    use crate::ui::queue::{self, Kind, Status};
    use crate::ui::{CPU_HEAVY, license};
    use rune::runtime::{Env, Runtime};

    /// A queue with an ended book that has three of its five chapters, of 10,000 characters each.
    fn ended() -> (AppState, Folder, u64) {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        let folder = Folder::new(&format!("rest-{}", uuid::Uuid::new_v4()));
        queue::view::scene_book_rest(&mut s);
        (s.queue.chosen, s.away.root) = (None, Some(folder.dir()));
        let item = s.queue.items.last().unwrap();
        assert_eq!((item.kind, item.status), (Kind::Book, Status::Failed));
        let id = item.id;
        let work = folder.dir().join("away").child(id.to_string()).unwrap();
        work.create_dir_all().unwrap();
        let recipe = serde_json::to_vec(&pack::book(queue::view::demo_book_params(5, 10_000), "zonos").recipe).unwrap();
        work.join("recipe.json").write(recipe).unwrap();
        s.settings.cloud_consent.insert(cloud::Kind::Book, 1);
        s.shell.asked = Some(Vec::new());
        (s, folder, id)
    }

    fn window(s: AppState) -> Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let mut rt = Runtime::with_text(s, crate::ui::view, (1040.0, 700.0), Env::new(true, 1.0), text);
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

    #[test]
    fn a_row_given_a_model_that_is_not_installed_is_sent_at_the_price_of_that_model() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        let id = queue::view::TEXT_ROW;
        queue::view::scene_small_row(&mut s, id, true);
        s.shell.speech_models_missing[0].fits = true;
        s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
        s.shell.asked = Some(Vec::new());
        let mut rt = window(s);
        click(&mut rt, "queue-pick-zonos_small");
        let item = rt.state.queue.get(id).unwrap();
        assert_eq!((item.status, &item.params["model"]), (Status::Waiting, &"zonos_small".into()));
        let parts = pack::speak(item.params.clone(), "zonos_small").parts;
        click(&mut rt, &format!("queue-send-{id}"));
        click(&mut rt, "queue-where-cloud-0");
        click(&mut rt, "queue-rest-send");
        let away = rt.state.queue.get(id).unwrap().away.as_ref().unwrap();
        let offer = cloud::offers(&rt.state, cloud::Kind::Speak, "zonos_small", &parts).remove(0);
        assert_eq!((away.model.as_str(), away.credits), ("zonos_small", offer.credits));
    }

    #[test]
    fn a_row_of_this_computer_is_not_given_a_model_that_it_cannot_run() {
        let _heavy = CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        let id = queue::view::TEXT_ROW;
        queue::view::scene_small_row(&mut s, id, true);
        let was = s.queue.get(id).unwrap().params.clone();
        let mut rt = window(s);
        let why = "Needs Linux and a very large graphics card. The cloud can run it.";
        assert_eq!(said(&rt, "queue-pick-zonos_small").last().unwrap(), why);
        let _ = rt.try_click("queue-pick-zonos_small");
        assert_eq!(rt.state.queue.get(id).unwrap().params, was);
    }

    #[test]
    fn a_result_of_the_cloud_is_made_again_by_a_model_of_the_cloud_at_a_price_that_was_shown() {
        let _heavy = heavy();
        for (picked, reads) in [("zonos", "zonos"), ("auto", "zonos"), ("zonos_small", "zonos_small")] {
            set_for_thread(Lang::En);
            let mut s = AppState::default();
            queue::view::scene_again_cloud(&mut s);
            s.settings.cloud_consent.insert(cloud::Kind::Speak, 1);
            s.shell.asked = Some(Vec::new());
            let mut rt = window(s);
            let sold = crate::ui::voicemodels::of_cloud(&rt.state);
            let sold: Vec<_> = sold.iter().map(|model| format!("queue-pick-{}", model.id())).collect();
            let keys = rt.elements().into_iter().filter_map(|e| e.key).filter(|key| key.starts_with("queue-pick-"));
            let listed: Vec<_> = keys.filter(|key| key != "queue-pick-auto").collect();
            assert_eq!(listed, sold);
            for key in ["queue-pick-zonos", "queue-pick-zonos_small", "queue-pick-auto"] {
                assert!(said(&rt, key).iter().any(|said| said.contains("credit")), "{key}: {:?}", said(&rt, key));
            }
            let before = rt.state.queue.items.len();
            click(&mut rt, &format!("queue-pick-{picked}"));
            let item = rt.state.queue.items.last().unwrap();
            let id = item.id;
            assert_eq!((rt.state.queue.items.len(), item.status), (before + 1, Status::Stopped), "{picked}");
            assert!(item.away.is_none() && rt.state.queue.chooser.choosing);
            let price = said(&rt, "queue-where-cloud-0")[1].clone();
            click(&mut rt, "queue-where-cloud-0");
            assert!(rt.state.queue.get(id).unwrap().away.is_none(), "a place is only chosen");
            assert_eq!(said(&rt, "queue-rest-send"), [format!("Send to the cloud · {price}")]);
            click(&mut rt, "queue-rest-send");
            let away = rt.state.queue.get(id).unwrap().away.as_ref().unwrap();
            let paid = tn("cloud.credits", away.credits.into(), &[("n", &grouped(away.credits.into()))]);
            assert_eq!((away.model.as_str(), paid), (reads, price));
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

    fn heavy() -> std::sync::RwLockReadGuard<'static, ()> {
        CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner())
    }

    #[test]
    fn the_rest_of_a_book_is_sent_from_its_row_for_the_price_that_the_button_showed() {
        let _heavy = heavy();
        let (s, _folder, id) = ended();
        let mut rt = window(s);
        let button = format!("queue-rest-{id}");
        assert_eq!((said(&rt, &button), rt.state.cloud.asked), (vec!["Send the rest".into()], 0));
        click(&mut rt, &button);
        assert_eq!(rt.state.cloud.asked, 1, "the click asks for the prices");
        assert!(!has(&rt, "queue-where-here"), "this computer does not make it");
        assert_eq!(said(&rt, "queue-where-cloud-0")[1], "400 credits", "two chapters of five");
        assert_eq!(rt.state.queue.get(id).unwrap().status, Status::Failed, "nothing is sent yet");
        click(&mut rt, "queue-where-cloud-0");
        assert_eq!(said(&rt, "where"), ["Cloud · 400 credits"]);
        assert_eq!(said(&rt, "queue-rest-send"), ["Send to the cloud · 400 credits"]);
        assert!(crate::ui::components::has_icon(&rt, "Send to the cloud · 400 credits"));
        let before = rt.state.queue.get(id).unwrap().clone();
        click(&mut rt, "queue-rest-send");
        let item = rt.state.queue.get(id).unwrap();
        let away = item.away.as_ref().unwrap();
        assert_eq!((item.status, away.credits, away.parts), (Status::Running, 400, 2));
        assert_eq!((rt.state.queue.items.len(), &item.path), (2, &before.path));
        assert!(rt.state.queue.chosen.is_none() && !has(&rt, "queue-rest-send") && !has(&rt, &button));
        assert_eq!(rt.state.queue.chooser.place(), Where::Here);
    }

    /// [`ended`], for a book in English that was sent with Normox or without.
    fn ended_with(normox: bool) -> (AppState, Folder, u64) {
        let (mut s, folder, id) = ended();
        s.shell.normox_languages = vec!["en".into()];
        let mut params = queue::view::demo_book_params(5, 10_000);
        (params["language"], params["normox"]) = ("en".into(), normox.into());
        let work = folder.dir().join("away").child(id.to_string()).unwrap();
        let recipe = serde_json::to_vec(&pack::book(params, "zonos").recipe).unwrap();
        work.join("recipe.json").write(recipe).unwrap();
        (s, folder, id)
    }

    #[test]
    fn the_rest_of_a_book_is_read_with_normox_as_it_is_set_now_and_the_menu_says_so() {
        let _heavy = heavy();
        let cases = [(true, false, "cloud.rest_normox_off"), (false, true, "cloud.rest_normox_on")];
        for (before, now, says) in cases {
            for is_other in [true, false] {
                let (mut s, _folder, id) = ended_with(before);
                s.normox.on = if is_other { now } else { before };
                let mut rt = window(s);
                click(&mut rt, &format!("queue-rest-{id}"));
                let said = said(&rt, "queue-where-under");
                assert_eq!(said, if is_other { vec![t(says)] } else { vec![] }, "{before} {is_other}");
                click(&mut rt, "queue-where-cloud-0");
                let Some(Chosen::Rest { draft, .. }) = &rt.state.queue.chosen else { panic!("a priced rest") };
                let wanted = if is_other { now } else { before };
                assert_eq!(draft.has_normox(), wanted);
                click(&mut rt, "queue-rest-send");
                let item = rt.state.queue.get(id).unwrap();
                assert_eq!((item.status, item.away.as_ref().unwrap().normox), (Status::Running, Some(wanted)));
            }
        }
    }

    #[test]
    fn a_rest_whose_normox_changed_after_the_price_is_not_sent() {
        let _heavy = heavy();
        let (mut s, _folder, id) = ended_with(true);
        s.normox.on = true;
        let mut rt = window(s);
        click(&mut rt, &format!("queue-rest-{id}"));
        click(&mut rt, "queue-where-cloud-0");
        rt.update(|s, _| {
            s.normox.on = false;
            send(s);
        });
        assert_eq!(rt.state.queue.get(id).unwrap().status, Status::Failed);
        draw(&mut rt);
        assert!(!has(&rt, "queue-rest-send"), "the user chooses again");
    }

    #[test]
    fn a_rest_that_is_refused_at_the_last_moment_is_not_sent_and_says_why() {
        let _heavy = heavy();
        let (s, _folder, id) = ended();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-rest-{id}"));
        click(&mut rt, "queue-where-cloud-0");
        rt.update(|s, _| {
            let pressed = chooser::pressed(s, of, false).unwrap();
            let order = order(s);
            let Press::Cloud(go) = pressed.go(s, order.as_ref()) else { panic!("nothing has changed") };
            s.shell.voices.iter_mut().for_each(|voice| voice.not_commercial = true);
            hand_over(s, go);
        });
        draw(&mut rt);
        assert_eq!(rt.state.queue.get(id).unwrap().status, Status::Failed);
        assert_eq!(said(&rt, "queue-where-note"), [t("license.choose_voice")]);
        assert!(!has(&rt, "queue-rest-send"));
    }

    #[test]
    fn a_choice_for_one_book_does_not_hold_for_another() {
        let _heavy = heavy();
        let (mut s, folder, first) = ended();
        let item = s.queue.get(first).unwrap().clone();
        s.queue.items.push(Item { id: 7, ..item });
        let away = folder.dir().join("away");
        away.join("7").create_dir_all().unwrap();
        away.child(first.to_string()).unwrap().join("recipe.json").copy(&away.join("7/recipe.json")).unwrap();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-rest-{first}"));
        click(&mut rt, "queue-where-cloud-0");
        assert!(has(&rt, "queue-rest-send") && has(&rt, "queue-rest-7"));
        click(&mut rt, "queue-rest-7");
        assert!(has(&rt, &format!("queue-rest-{first}")) && !has(&rt, "queue-rest-send"));
        assert_eq!(rt.state.queue.chooser.place(), Where::Here);
        click(&mut rt, "queue-where-cloud-0");
        click(&mut rt, "queue-rest-send");
        let status = |id| rt.state.queue.get(id).unwrap().status;
        assert_eq!((status(first), status(7)), (Status::Failed, Status::Running));
    }

    #[test]
    fn a_double_click_on_an_offer_sends_nothing_and_the_menu_can_be_left() {
        let _heavy = heavy();
        let (s, _folder, id) = ended();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-rest-{id}"));
        rt.click("queue-where-cloud-0");
        rt.frame(0.02);
        rt.update(|s, _| send(s));
        assert_eq!(rt.state.queue.get(id).unwrap().status, Status::Failed);
        rt.update(|s, _| s.screen = Screen::Speak);
        draw(&mut rt);
        assert!(rt.state.queue.chosen.is_none() && rt.state.queue.chooser.place() == Where::Here);
        rt.update(|s, _| s.screen = Screen::Queue);
        draw(&mut rt);
        click(&mut rt, &format!("queue-rest-{id}"));
        rt.update(|s, _| s.queue.chooser.choosing = false);
        draw(&mut rt);
        assert!(rt.state.queue.chosen.is_none() && has(&rt, &format!("queue-rest-{id}")));
    }

    #[test]
    fn a_first_rest_asks_for_the_consent_and_its_yes_sends_it() {
        let _heavy = heavy();
        let (mut s, _folder, id) = ended();
        s.settings.cloud_consent.clear();
        let mut rt = window(s);
        for key in [&format!("queue-rest-{id}"), "queue-where-cloud-0", "queue-rest-send"] {
            click(&mut rt, key);
        }
        assert!(said(&rt, "cloud-consent").contains(&"400 credits".into()));
        click(&mut rt, "cloud-consent-yes");
        assert_eq!(rt.state.queue.get(id).unwrap().status, Status::Running);
    }

    #[test]
    fn a_rest_that_cannot_be_made_says_why_and_offers_nothing() {
        let _heavy = heavy();
        type Case = (fn(&mut AppState), &'static str);
        let cases: [Case; 4] = [
            (shell::demo_no_voices, "speak.voice_not_found"),
            (|s| s.shell.voices.iter_mut().for_each(|v| v.not_commercial = true), "license.choose_voice"),
            (|s| s.shell.set_engine(shell::EngineStatus::Starting { since: 0.0 }), "speak.wait_engine"),
            (crate::ui::relocate::demo_picking, "data.moving"),
        ];
        for (at, (change, why)) in cases.into_iter().enumerate() {
            let (mut s, _folder, id) = ended();
            change(&mut s);
            let mut rt = window(s);
            click(&mut rt, &format!("queue-rest-{id}"));
            assert_eq!(said(&rt, "queue-where-note"), [t(why)], "{at}");
            assert!(!has(&rt, "queue-where-cloud-0") && rt.state.cloud.asked == 0, "{at}");
        }
    }

    #[test]
    fn without_its_kept_text_the_rest_is_not_offered_twice() {
        let _heavy = heavy();
        let (s, folder, id) = ended();
        folder.dir().join("away").remove_dir_all().unwrap();
        let mut rt = window(s);
        click(&mut rt, &format!("queue-rest-{id}"));
        assert!(rt.state.queue.chosen.is_none() && !has(&rt, "queue-where-note"));
        let toasts: Vec<_> = rt.state.shell.toasts.iter().map(|toast| toast.text.clone()).collect();
        assert_eq!(toasts, [t("cloud.failed_missing_input")]);
    }

    #[test]
    fn without_the_cloud_a_row_has_no_such_button() {
        let _heavy = heavy();
        for close in [cloud::demo_closed as fn(&mut AppState), |s| license::demo(s, true, false)] {
            let (mut s, _folder, id) = ended();
            close(&mut s);
            assert!(!has(&window(s), &format!("queue-rest-{id}")));
        }
    }

    use queue::view::{BOOK_ROW, FAILED_ROW, TEXT_ROW};

    const ROWS: [u64; 3] = [FAILED_ROW, TEXT_ROW, BOOK_ROW];
    const CHANGED: &str = "This row has changed, so nothing was sent. Choose again.";

    /// A text and a book wait and a text has failed, below a text that is being made. Speak holds another text.
    fn rows() -> (AppState, Folder) {
        set_for_thread(Lang::En);
        let mut s = AppState::default();
        let folder = Folder::new(&format!("rows-{}", uuid::Uuid::new_v4()));
        queue::view::scene_rows(&mut s);
        s.away.root = Some(folder.dir());
        for kind in [cloud::Kind::Speak, cloud::Kind::Book] {
            s.settings.cloud_consent.insert(kind, 1);
        }
        s.shell.asked = Some(Vec::new());
        s.speak.text.edit = rune::TextEdit::new("Another text. ".repeat(4_000));
        (s, folder)
    }

    fn choose(rt: &mut Runtime<AppState>, id: u64) {
        click(rt, &format!("queue-send-{id}"));
        click(rt, "queue-where-cloud-0");
        assert!(has(rt, "queue-rest-send"));
    }

    fn toasts(s: &AppState) -> Vec<String> {
        s.shell.toasts.iter().map(|toast| toast.text.clone()).collect()
    }

    fn sent(s: &AppState) -> Vec<u64> {
        s.queue.items.iter().filter(|item| item.away.is_some()).map(|item| item.id).collect()
    }

    #[test]
    fn a_row_is_sent_for_the_price_of_its_own_content() {
        let _heavy = heavy();
        for id in ROWS {
            let (mut s, _folder) = rows();
            s.cloud.prices.as_mut().unwrap().rows.iter_mut().for_each(|row| row.secs_per_unit = 0.05);
            let was = s.queue.get(id).unwrap().clone();
            let draft = to_cloud::draft(&s, &was, "zonos").unwrap();
            let kind = draft.recipe.kind;
            let first = cloud::offers(&s, kind, "zonos", &draft.parts).remove(0);
            let mut rt = window(s);
            assert_eq!(rt.state.cloud.asked, 0);
            assert_eq!(said(&rt, &format!("queue-send-{id}")), ["Send to the cloud"]);
            click(&mut rt, &format!("queue-send-{id}"));
            assert_eq!((rt.state.cloud.asked, sent(&rt.state)), (1, vec![]));
            assert!(!has(&rt, "queue-where-here") && has(&rt, "queue-where-cloud-2"));
            click(&mut rt, "queue-where-cloud-0");
            assert_eq!(sent(&rt.state), [0; 0], "a choice alone sends nothing");
            let cost = format!("Send to the cloud · {} credits", crate::i18n::grouped(first.credits.into()));
            assert_eq!(said(&rt, "queue-rest-send"), [cost]);
            click(&mut rt, "queue-rest-send");
            assert_eq!(sent(&rt.state), [id]);
            let away = rt.state.queue.get(id).unwrap().away.as_ref().unwrap();
            assert_eq!((away.credits, away.parts as usize), (first.credits, draft.parts.len()));
            assert_eq!(rt.state.queue.items.iter().map(|item| item.id).collect::<Vec<_>>(), [1, 2, 3, 4]);
            assert!(rt.state.queue.chosen.is_none() && !has(&rt, &format!("queue-send-{id}")));
        }
    }

    #[test]
    fn only_a_row_that_is_not_begun_here_has_the_button() {
        let _heavy = heavy();
        let (mut s, _folder) = rows();
        let shown = |s: &AppState, id| to_cloud::may_go(s.queue.get(id).unwrap());
        s.queue.set_paused(true);
        assert_eq!([1, 2, 3, 4].map(|id| shown(&s, id)), [false, true, true, true]);
        s.queue.book_begun(BOOK_ROW, "the-book");
        s.queue.started(TEXT_ROW);
        assert_eq!([1, 2, 3, 4].map(|id| shown(&s, id)), [false, true, false, false]);
        s.queue.stopped(TEXT_ROW);
        assert!(shown(&s, TEXT_ROW));
        for kind in [Kind::Design, Kind::Cast, Kind::Role, Kind::Takes] {
            s.queue.change(TEXT_ROW, |i| i.kind = kind);
            assert!(!shown(&s, TEXT_ROW));
        }
        s.queue.remove(TEXT_ROW);
        let rt = window(s);
        let keys = rt.elements().into_iter().filter_map(|e| e.key);
        let buttons = keys.filter(|key| key.starts_with("queue-send-"));
        assert_eq!(buttons.collect::<Vec<_>>(), ["queue-send-2"]);
    }

    #[test]
    fn a_closed_cloud_and_no_license_leave_the_tab_as_it_is_without_them() {
        let _heavy = heavy();
        let keys = |change: fn(&mut AppState)| {
            let (mut s, _folder) = rows();
            change(&mut s);
            let rt = window(s);
            assert_eq!(rt.state.cloud.asked, 0);
            rt.elements().into_iter().filter_map(|e| e.key).filter(|key| key.starts_with("queue")).collect::<Vec<_>>()
        };
        let mut open = keys(|_| ());
        assert_eq!(open.iter().filter(|key| key.starts_with("queue-send-")).count(), 3);
        open.retain(|key| !key.starts_with("queue-send-"));
        assert!(open.contains(&format!("queue-remove-{TEXT_ROW}")), "{open:?}");
        assert_eq!((keys(cloud::demo_closed), keys(license::demo_none)), (open.clone(), open));
    }

    #[test]
    fn in_personal_mode_the_menu_says_so_and_asks_the_server_nothing() {
        let _heavy = heavy();
        for id in ROWS {
            let (mut s, _folder) = rows();
            license::demo(&mut s, true, false);
            let mut rt = window(s);
            click(&mut rt, &format!("queue-send-{id}"));
            assert_eq!(said(&rt, "queue-where-note"), ["The cloud works in Commercial mode only."]);
            assert!(!has(&rt, "queue-where-cloud-0") && rt.state.cloud.asked == 0);
        }
    }

    #[test]
    fn a_row_that_waits_for_the_license_is_not_sent_for_a_price_shown_before() {
        let _heavy = heavy();
        for id in ROWS {
            let (mut s, _folder) = rows();
            s.queue.items.iter_mut().for_each(|i| i.commercial = true);
            s.queue.set_paused(true);
            let mut rt = window(s);
            choose(&mut rt, id);
            rt.update(|s, _| {
                license::demo_lost(s);
                send(s);
            });
            draw(&mut rt);
            assert!(sent(&rt.state).is_empty() && !has(&rt, "queue-rest-send"), "{id}");
            rt.update(|s, _| license::demo(s, true, true));
            draw(&mut rt);
            assert!(sent(&rt.state).is_empty(), "only a press sends it");
        }
    }

    #[test]
    fn a_job_of_the_line_has_no_cloud_button() {
        let _heavy = heavy();
        let (mut s, _folder) = rows();
        s.queue.items.clear();
        let state = mimvox_api::LineState::Waiting;
        s.api.line = vec![super::super::view::demo_job("queue-1", "tts.generate", "From a script.", 1.0, state)];
        let rt = window(s);
        let keys: Vec<_> = rt.elements().into_iter().filter_map(|e| e.key).collect();
        assert!(keys.iter().any(|key| key.contains("queue-1")), "{keys:?}");
        assert!(!keys.iter().any(|key| key.starts_with("queue-send-")));
    }

    #[test]
    fn a_row_that_the_cloud_may_not_make_says_why_as_its_screen_does() {
        let _heavy = heavy();
        type Case = (fn(&mut AppState), fn(&AppState) -> String);
        let cases: [Case; 3] = [
            (|s| s.shell.voices.iter_mut().for_each(|v| v.not_commercial = true), |_| t("license.choose_voice")),
            (shell::demo_no_voices, |s| super::super::models::no_voice(s, s.queue.get(TEXT_ROW).unwrap()).unwrap()),
            (
                |s| s.queue.change(TEXT_ROW, |i| i.params["text"] = "Short.".into()),
                |_| crate::i18n::tf("cloud.text_short", &[("n", &"2,000")]),
            ),
        ];
        for (change, why) in cases {
            let (mut s, _folder) = rows();
            change(&mut s);
            let why = why(&s);
            let mut rt = window(s);
            click(&mut rt, &format!("queue-send-{TEXT_ROW}"));
            assert_eq!(said(&rt, "queue-where-note"), [why]);
            assert!(!has(&rt, "queue-where-cloud-0") && rt.state.cloud.asked == 0);
        }
    }

    #[test]
    fn without_enough_credits_the_offers_are_shown_and_none_can_be_taken() {
        let _heavy = heavy();
        for id in ROWS {
            let (mut s, _folder) = rows();
            s.cloud.balance = Some(300);
            let mut rt = window(s);
            click(&mut rt, &format!("queue-send-{id}"));
            let offer = said(&rt, "queue-where-cloud-0");
            assert!(offer.iter().any(|said| said.starts_with("about ")), "{offer:?}");
            assert!(offer.contains(&"Not enough credits: you have 300.".into()), "{offer:?}");
            assert!(has(&rt, "cloud-buy"), "{:?}", said(&rt, "queue-where-list"));
            click(&mut rt, "queue-where-cloud-0");
            assert!(!has(&rt, "queue-rest-send") && sent(&rt.state).is_empty());
        }
    }

    type Change = fn(&mut AppState, u64);
    /// Each makes another request of the row.
    const CHANGES: [Change; 5] = [
        |s, id| s.queue.change(id, |i| i.voice_id = "pro".into()),
        |s, id| s.queue.change(id, |i| i.params["speed"] = 1.25.into()),
        |s, id| s.queue.change(id, |i| i.lang = "de".into()),
        |s, id| s.queue.change(id, |i| i.text = "Another title".into()),
        |s, id| s.queue.change(id, |i| i.params["model"] = "chatterbox".into()),
    ];
    const LEAVES: [Change; 2] = [|s, id| s.queue.started(id), |s, id| s.queue.remove(id)];

    #[test]
    fn a_row_that_changed_after_its_price_was_shown_is_not_sent() {
        let _heavy = heavy();
        for id in ROWS {
            for (at, change) in CHANGES.into_iter().chain(LEAVES).enumerate() {
                let (s, _folder) = rows();
                let mut rt = window(s);
                choose(&mut rt, id);
                rt.update(|s, _| {
                    change(s, id);
                    send(s);
                });
                let is_gone = at >= CHANGES.len();
                let why = if is_gone { "This row is no longer waiting, so nothing was sent." } else { CHANGED };
                assert_eq!((sent(&rt.state), toasts(&rt.state)), (vec![], vec![why.to_owned()]), "{id} {at}");
                draw(&mut rt);
                assert_eq!((rt.state.queue.chooser.choosing, has(&rt, "queue-rest-send")), (!is_gone, false));
            }
        }
    }

    #[test]
    fn a_row_that_changes_under_its_menu_is_priced_again_only_by_another_choice() {
        let _heavy = heavy();
        for change in CHANGES.into_iter().chain(LEAVES) {
            let (s, _folder) = rows();
            let mut rt = window(s);
            choose(&mut rt, TEXT_ROW);
            rt.update(|s, _| change(s, TEXT_ROW));
            draw(&mut rt);
            assert!(!has(&rt, "queue-rest-send") && rt.state.queue.chooser.place() == Where::Here);
            rt.update(|s, _| send(s));
            assert_eq!(sent(&rt.state), [0; 0]);
        }
    }

    #[test]
    fn the_yes_of_the_consent_sends_the_row_that_it_named_or_nothing() {
        let _heavy = heavy();
        for id in ROWS {
            for (at, change) in [(|_, _| ()) as Change].into_iter().chain(CHANGES).chain(LEAVES).enumerate() {
                let (mut s, _folder) = rows();
                s.settings.cloud_consent.clear();
                let mut rt = window(s);
                choose(&mut rt, id);
                click(&mut rt, "queue-rest-send");
                assert!(has(&rt, "cloud-consent") && sent(&rt.state).is_empty());
                rt.update(|s, _| change(s, id));
                draw(&mut rt);
                click(&mut rt, "cloud-consent-yes");
                assert_eq!(sent(&rt.state), if at == 0 { vec![id] } else { vec![] }, "{id} {at}");
            }
        }
    }

    #[test]
    fn a_price_that_changed_sends_no_row() {
        let _heavy = heavy();
        for id in ROWS {
            let (s, _folder) = rows();
            let mut rt = window(s);
            choose(&mut rt, id);
            rt.update(|s, _| {
                let rows = &mut s.cloud.prices.as_mut().unwrap().rows;
                rows.iter_mut().for_each(|row| row.per_million[0] *= 2);
                send(s);
            });
            assert_eq!((sent(&rt.state), toasts(&rt.state)), (vec![], vec![t("cloud.price_changed")]));
        }
    }

    #[test]
    fn a_voice_of_unknown_origin_is_asked_about_before_there_is_a_price() {
        let _heavy = heavy();
        for id in ROWS {
            let (mut s, _folder) = rows();
            s.shell.voices.iter_mut().for_each(|voice| voice.origin_unknown = true);
            let mut rt = window(s);
            click(&mut rt, &format!("queue-send-{id}"));
            assert!(has(&rt, "queue-where-origin") && !has(&rt, "queue-where-cloud-0"));
            click(&mut rt, "queue-where-origin");
            assert!(license::is_asking_origin(&rt.state) && sent(&rt.state).is_empty());
        }
    }

    #[test]
    fn what_normox_read_is_priced_and_sent_and_is_not_read_again() {
        let _heavy = heavy();
        let (mut s, _folder) = rows();
        let spoken = "It is five kilometers from here. ".repeat(900);
        s.queue.change(TEXT_ROW, |i| {
            (i.params["spoken"], i.params["normox"]) = (spoken.trim().into(), true.into());
        });
        let mut rt = window(s);
        choose(&mut rt, TEXT_ROW);
        let Some(Chosen::Row { made: Some(Ok(made)), .. }) = &rt.state.queue.chosen else { panic!("a priced row") };
        let params = &made.draft.recipe.params;
        assert_eq!(
            (params["text"].as_str(), made.draft.recipe.texts.concat()),
            (Some(spoken.trim()), spoken.trim().into())
        );
        assert!(params.get("normox").is_none() && params.get("spoken").is_none());
        assert_eq!(made.draft.parts.iter().sum::<u64>(), spoken.trim().chars().count() as u64);
    }

    #[test]
    fn a_book_whose_text_is_gone_says_so() {
        let _heavy = heavy();
        let (mut s, _folder) = rows();
        s.queue.change(BOOK_ROW, |i| i.book.as_mut().unwrap().chapters = None);
        let mut rt = window(s);
        click(&mut rt, &format!("queue-send-{BOOK_ROW}"));
        assert_eq!(said(&rt, "queue-where-note"), [t("queue.book_text_gone")]);
    }
}
