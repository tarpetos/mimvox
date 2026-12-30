use super::super::{Pricing, Refused, demo, demo_asked, demo_supply, overlay};
use super::*;
use crate::engine::path::FullPath;
use crate::i18n::{Lang, set_for_thread};
use crate::ui::components::{Button, has_icon};
use mimvox_licence::cloud::{Balance, Recipe, Supply};
use rune::Cx;
use rune::runtime::{Env, Runtime};
use serde_json::{Value, json};

const PRICE_CHANGED: &str = "The price changed. Choose again.";
pub const ORDER_CHANGED: &str = "What is to be made has changed, so nothing was sent. Choose again.";

/// A screen that offers the cloud: only what such a screen supplies itself.
pub struct Screen {
    chooser: Chooser,
    /// The chooser of another screen, with an order of its own.
    other: Chooser,
    order: Option<Order>,
    is_making: bool,
    is_shown: bool,
    /// Why the screen itself takes no press.
    block: bool,
    text: String,
    /// What each press that counted came to.
    presses: Vec<&'static str>,
}

impl Default for Screen {
    fn default() -> Self {
        let text = "a".repeat(50_000);
        Screen {
            chooser: Chooser::new("stand-in", chooser, press),
            other: Chooser::new("other", other, press_other),
            order: Some(ordered(&text)),
            is_making: false,
            is_shown: true,
            block: false,
            text,
            presses: Vec::new(),
        }
    }
}

impl Screen {
    pub fn is_watched(&self) -> bool {
        self.is_shown && self.chooser.is_watched()
    }
}

fn chooser(s: &mut AppState) -> &mut Chooser {
    &mut s.cloud.screen.chooser
}

fn drafted(text: &str) -> pack::Draft {
    pack::speak(json!({ "voice_id": "anna", "text": text, "model": "auto" }), "zonos")
}

fn ordered(text: &str) -> Order {
    Order::speak(&drafted(text)).unwrap()
}

fn order(s: &AppState) -> Option<Order> {
    s.cloud.screen.order.clone()
}

fn other(s: &mut AppState) -> &mut Chooser {
    &mut s.cloud.screen.other
}

/// The other screen's 10,000 characters.
fn press_other(s: &mut AppState) {
    let text = "b".repeat(10_000);
    let Some(pressed) = pressed(s, other, false) else { return };
    let came_to = match pressed.go(s, Some(&ordered(&text))) {
        Press::Cloud(go) => {
            send(s, go, new(&text), drafted(&text));
            "other"
        }
        Press::Asked => "other asked",
        Press::Here | Press::Refused | Press::Covered => "other did nothing",
    };
    s.cloud.screen.presses.push(came_to);
}

fn choose_other(s: &mut AppState) {
    let order = ordered(&"b".repeat(10_000));
    pick(s, other, Some(&order), CLOUD);
    let _ = s.cloud.screen.other.bar(s, Palette::new(), Some(&order), false).send.unwrap().text();
    s.shell.now += 1.0;
}

fn new(text: &str) -> queue::New {
    queue::New {
        kind: queue::Kind::Speak,
        text: text.into(),
        voice_id: "anna".into(),
        voice: "Anna".into(),
        lang: "en".into(),
        preset: String::new(),
        params: json!({}),
        accent: None,
        away: None,
    }
}

fn press(s: &mut AppState) {
    let is_making = s.cloud.screen.is_making;
    let Some(pressed) = pressed(s, chooser, is_making) else { return };
    if s.cloud.screen.block {
        return s.cloud.screen.presses.push("blocked");
    }
    let order = order(s);
    let came_to = match pressed.go(s, order.as_ref()) {
        Press::Here => "here",
        Press::Cloud(go) => {
            let text = s.cloud.screen.text.clone();
            send(s, go, new(&text), drafted(&text));
            "cloud"
        }
        Press::Asked => "asked",
        Press::Refused => "refused",
        Press::Covered => "covered",
    };
    s.cloud.screen.presses.push(came_to);
}

fn settle(s: &mut AppState) {
    let (order, is_shown) = (order(s), s.cloud.screen.is_shown);
    follow(s, chooser, order.as_ref(), is_shown);
    super::super::settle(s);
}

fn view(s: &AppState, _: &mut Cx<AppState>) -> El {
    let (p, order) = (Palette::new(), order(s));
    next_frame(s);
    let is_making = s.cloud.screen.is_making;
    let bar = s.cloud.screen.chooser.bar(s, p, order.as_ref(), is_making);
    let go = Button::new(bar.send.map_or_else(|| "Make".into(), Label::text)).key("go").on_press(press).build(p);
    let menu = s.cloud.screen.chooser.menu(s, p, order.as_ref(), Some("5 min".into()));
    let bar = col().key("bar").pt(500.0).children(bar.chip).child(go);
    col().w_full().h_full().child(bar).children(menu).children(overlay(s, p))
}

/// Read by the user: the cloud is chosen, and its consent given.
fn chosen() -> AppState {
    let mut s = unchosen();
    s.settings.cloud_consent.insert(Kind::Speak, 1);
    choose(&mut s, 0);
    s
}

fn unchosen() -> AppState {
    set_for_thread(Lang::En);
    let mut s = AppState::default();
    demo(&mut s);
    s.shell.asked = Some(Vec::new());
    s
}

fn choose(s: &mut AppState, tier: u8) {
    let order = order(s);
    pick(s, chooser, order.as_ref(), Where::Cloud { tier });
    draw(s);
    s.shell.now += 1.0;
}

/// Draws a frame's bar and returns the text of the send button.
fn draw(s: &AppState) -> Option<String> {
    next_frame(s);
    let bar = s.cloud.screen.chooser.bar(s, Palette::new(), order(s).as_ref(), s.cloud.screen.is_making);
    bar.send.map(Label::text)
}

fn later(s: &mut AppState) {
    draw(s);
    s.shell.now += 0.5;
}

fn window(s: AppState) -> Runtime<AppState> {
    let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
    let mut rt = Runtime::with_text(s, view, (1040.0, 700.0), Env::new(true, 1.0), text);
    rt.poll = Some(|s, _, tx| {
        s.shell.now = tx.clock().max(s.shell.now);
        settle(s);
        false
    });
    wait(&mut rt);
    rt
}

fn wait(rt: &mut Runtime<AppState>) {
    for _ in 0..4 {
        rt.frame(0.3);
    }
}

fn click(rt: &mut Runtime<AppState>, key: &str) {
    rt.click(key);
    wait(rt);
}

fn said(rt: &Runtime<AppState>, key: &str) -> Vec<String> {
    let inside = |path: &str| path.split('/').any(|part| part == key);
    rt.elements().into_iter().filter(|e| inside(&e.path)).filter_map(|e| e.text).collect()
}

/// The menu `key` says `why`, and no speed in it can be chosen; once `mended`, the same menu has a price.
pub fn says_why(rt: &mut Runtime<AppState>, key: &str, why: &str, mended: fn(&mut AppState)) {
    let row = |rt: &Runtime<AppState>, tier: u8| said(rt, &format!("{key}-cloud-{tier}"));
    let note = |rt: &Runtime<AppState>| said(rt, &format!("{key}-note"));
    let place = said(rt, "where");
    assert!(place == ["This computer"] || place == ["Where to make it"], "{why}: {place:?}");
    click(rt, "where");
    assert_eq!((note(rt), rt.state.cloud.asked), (vec![why.to_owned()], 0));
    let rows = [row(rt, 0), row(rt, 1), row(rt, 2)];
    let has_here = place == ["This computer"];
    assert!(
        if has_here { rows == [["Cloud"], ["Cloud, faster"], ["Cloud, fastest"]] } else { rows.concat().is_empty() },
        "{why}"
    );
    let _ = rt.try_click(&format!("{key}-cloud-0"));
    wait(rt);
    assert_eq!((said(rt, "where"), note(rt)), (place, vec![why.to_owned()]));
    rt.update(|s, _| mended(s));
    wait(rt);
    assert!(note(rt).is_empty(), "{why}: {:?}", note(rt));
    assert!(row(rt, 0).get(1).is_some_and(|cost| cost.ends_with("credits")), "{why}: {:?}", row(rt, 0));
    assert_eq!(rt.state.cloud.asked, 1, "{why}");
}

/// The open menu `key` has the question about the voice, and after its answer the same menu has a price.
pub fn asks_in_the_menu(rt: &mut Runtime<AppState>, key: &str) {
    click(rt, "where");
    assert_eq!(
        said(rt, &format!("{key}-note")),
        ["Mimvox does not know whether a model made this voice. Answer the question, then choose the cloud."]
    );
    click(rt, &format!("{key}-origin"));
    assert!(!said(rt, "licence-origin-no").is_empty() && said(rt, &format!("{key}-here")).is_empty());
    click(rt, "licence-origin-no");
    assert!(said(rt, &format!("{key}-note")).is_empty() && said(rt, &format!("{key}-origin")).is_empty());
    let row = said(rt, &format!("{key}-cloud-0"));
    assert!(row.get(1).is_some_and(|cost| cost.ends_with("credits")), "{row:?}");
}

fn toasts(s: &AppState) -> Vec<&str> {
    s.shell.toasts.iter().map(|toast| toast.text.as_str()).collect()
}

fn at(s: &AppState) -> (Where, bool) {
    (s.cloud.screen.chooser.place(), s.cloud.screen.chooser.choosing)
}

fn sent(s: &AppState) -> usize {
    s.queue.items.iter().filter(|item| item.away.is_some()).count()
}

const CLOUD: Where = Where::Cloud { tier: 0 };

fn price(s: &mut AppState) -> &mut mimvox_licence::cloud::Price {
    &mut s.cloud.prices.as_mut().unwrap().rows[0]
}

#[test]
fn a_screen_shows_its_chip_menu_and_button_and_sends_with_a_click() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = unchosen();
    s.settings.cloud_consent.insert(Kind::Speak, 1);
    let mut rt = window(s);
    assert_eq!((said(&rt, "where"), said(&rt, "go")), (vec!["This computer".to_owned()], vec!["Make".to_owned()]));
    click(&mut rt, "where");
    assert_eq!((at(&rt.state), rt.state.cloud.asked), ((Where::Here, true), 1));
    assert_eq!(said(&rt, "stand-in-here"), ["This computer", "free", "about 5 min"]);
    assert_eq!(said(&rt, "stand-in-cloud-0")[1], "1,000 credits");
    click(&mut rt, "stand-in-cloud-0");
    assert_eq!(at(&rt.state), (CLOUD, false));
    assert_eq!(said(&rt, "where"), ["Cloud · 1,000 credits"]);
    assert_eq!(said(&rt, "go"), ["Send to the cloud · 1,000 credits"]);
    click(&mut rt, "go");
    let away = rt.state.queue.items[0].away.as_ref().unwrap();
    assert_eq!((away.tier, away.credits), (0, 1_000));
    assert_eq!((at(&rt.state), toasts(&rt.state)), ((Where::Here, false), vec![]));
    click(&mut rt, "go");
    assert_eq!(rt.state.cloud.screen.presses, ["cloud", "here"]);
}

#[test]
fn an_offer_the_balance_does_not_cover_has_its_time_and_the_reason_and_cannot_be_chosen() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = unchosen();
    s.cloud.balance = Some(999);
    let mut rt = window(s);
    click(&mut rt, "where");
    let short = "Not enough credits: you have 999.";
    let row = ["Cloud", "1,000 credits", "about 5\u{a0}min", "start 2\u{a0}min", "work 3\u{a0}min", short];
    assert_eq!(said(&rt, "stand-in-cloud-0"), row);
    let row = ["Cloud", "1,000 credits", "about 5\u{a0}min", "start 2\u{a0}min · work 3\u{a0}min", short];
    let label = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("stand-in-cloud-0")).unwrap().label;
    assert_eq!(label, Some(row.join(", ")));
    let _ = rt.try_click("stand-in-cloud-0");
    wait(&mut rt);
    assert_eq!(at(&rt.state), (Where::Here, true));
}

#[test]
fn a_wait_is_in_the_time_and_its_split_and_the_offer_can_still_be_chosen() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let split = ["in line 20\u{a0}min", "start 2\u{a0}min", "work 3\u{a0}min"];
    let short = "Not enough credits: you have 999.";
    for (balance, lines, place) in [(5_300, vec![], CLOUD), (999, vec![short], Where::Here)] {
        let mut s = unchosen();
        s.cloud.balance = Some(balance);
        super::super::demo_line(&mut s, &[1_200]);
        let mut rt = window(s);
        click(&mut rt, "where");
        let row =
            |split: &[&str]| [&["Cloud", "1,000 credits", "about 25\u{a0}min"][..], split, &lines].concat().join(", ");
        assert_eq!(said(&rt, "stand-in-cloud-0").join(", "), row(&split));
        let label = rt.elements().into_iter().find(|e| e.key.as_deref() == Some("stand-in-cloud-0")).unwrap().label;
        assert_eq!(label, Some(row(&[&split.join(" · ")])));
        assert!(split.iter().chain(&["about 25\u{a0}min"]).all(|said| has_icon(&rt, said)));
        let ink = |said: &str| rt.elements().into_iter().find(|e| e.text.as_deref() == Some(said)).unwrap().text_color;
        assert_eq!(split.map(ink), [Some(Palette::new().text_dim); 3]);
        assert_eq!(ink("about 25\u{a0}min"), Some(Palette::new().text));
        let _ = rt.try_click("stand-in-cloud-0");
        self::wait(&mut rt);
        assert_eq!(at(&rt.state).0, place);
    }
}

#[test]
fn each_amount_of_credits_has_a_coin() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = window(unchosen());
    click(&mut rt, "where");
    assert!(has_icon(&rt, "1,000 credits") && has_icon(&rt, "5,300 credits"));
    assert!(!has_icon(&rt, "free"));
    click(&mut rt, "stand-in-cloud-0");
    click(&mut rt, "go");
    assert!(said(&rt, "cloud-consent").contains(&"1,000 credits".to_owned()));
    assert!(has_icon(&rt, "1,000 credits"), "in the consent");
}

#[test]
fn a_debt_has_no_coin() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = unchosen();
    s.cloud.balance = Some(-2);
    let mut rt = window(s);
    click(&mut rt, "where");
    assert_eq!(said(&rt, "cloud-balance")[0], "2 credits are owed after a refund.");
    let balance = |path: &str| path.contains("cloud-balance");
    assert_eq!(rt.elements().iter().filter(|e| e.role == "icon" && balance(&e.path)).count(), 2, "of the buttons");
}

#[test]
fn a_click_beside_the_menu_closes_it() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = window(chosen());
    click(&mut rt, "where");
    assert_eq!(at(&rt.state), (CLOUD, true));
    click(&mut rt, "stand-in-scrim");
    assert_eq!(at(&rt.state), (CLOUD, false));
}

#[test]
fn an_open_question_about_a_voice_that_is_gone_does_not_keep_the_menu_shut() {
    let mut s = unchosen();
    s.shell.voices.push(shell::VoiceInfo { id: "old".into(), origin_unknown: true, ..Default::default() });
    chooser(&mut s).choosing = true;
    let is_open = |s: &AppState| s.cloud.screen.chooser.menu(s, Palette::new(), order(s).as_ref(), None).is_some();
    assert!(licence::asks_origin(&mut s, "old", licence::Pick::Nothing) && !is_open(&s));
    s.shell.voices.retain(|voice| voice.id != "old");
    assert!(is_open(&s));
}

#[test]
fn a_press_within_half_a_second_of_a_change_does_nothing() {
    for wait in [0.0, 0.49, 0.5] {
        let mut s = chosen();
        let order = order(&s);
        pick(&mut s, chooser, order.as_ref(), Where::Here);
        draw(&s);
        s.shell.now += wait;
        press(&mut s);
        let presses: &[&str] = if wait < 0.5 { &[] } else { &["here"] };
        assert_eq!((s.cloud.screen.presses.as_slice(), sent(&s)), (presses, 0), "back here, {wait}");

        let mut s = unchosen();
        s.settings.cloud_consent.insert(Kind::Speak, 1);
        pick(&mut s, chooser, order.as_ref(), CLOUD);
        draw(&s);
        s.shell.now += wait;
        press(&mut s);
        assert_eq!(sent(&s), usize::from(wait >= 0.5), "to the cloud, {wait}");
    }
}

#[test]
fn what_no_frame_showed_yet_is_a_changed_price() {
    for wait in [0.0, 1.0] {
        let mut s = chosen();
        s.cloud.screen.text = format!("{}\n", "a".repeat(6_999)).repeat(8);
        s.cloud.screen.order = Some(ordered(&s.cloud.screen.text));
        price(&mut s).per_million = vec![20_000; 3];
        choose(&mut s, 0);
        let order = order(&s);
        pick(&mut s, chooser, order.as_ref(), Where::Cloud { tier: 1 });
        s.shell.now += wait;
        press(&mut s);
        assert_eq!((sent(&s), toasts(&s), at(&s)), (0, vec![PRICE_CHANGED], (Where::Here, true)));
    }
    let mut s = chosen();
    s.cloud.screen.chooser.demo_undrawn();
    press(&mut s);
    assert_eq!((sent(&s), toasts(&s)), (0, vec![PRICE_CHANGED]), "no frame at all");
}

#[test]
fn a_price_that_changed_under_the_same_order_is_refused_even_when_a_frame_showed_it() {
    let mut s = chosen();
    price(&mut s).per_million = vec![30_000; 3];
    settle(&mut s);
    later(&mut s);
    press(&mut s);
    assert_eq!((sent(&s), toasts(&s), at(&s)), (0, vec![PRICE_CHANGED], (Where::Here, true)));
}

/// A text of eight parts with the second speed chosen, which then has to wait for longer than it saves.
fn outwaited() -> AppState {
    let mut s = chosen();
    s.cloud.screen.text = format!("{}\n", "a".repeat(6_999)).repeat(8);
    s.cloud.screen.order = Some(ordered(&s.cloud.screen.text));
    choose(&mut s, 1);
    assert_eq!(draw(&s).as_deref(), Some("Send to the cloud · 2,240 credits"));
    super::super::demo_line(&mut s, &[0, 1_200, 0]);
    s
}

#[test]
fn a_chosen_speed_that_the_menu_no_longer_shows_becomes_the_slower_one_and_that_is_sent() {
    let mut s = outwaited();
    settle(&mut s);
    assert_eq!((at(&s).0, draw(&s).as_deref()), (CLOUD, Some("Send to the cloud · 1,120 credits")));
    press(&mut s);
    assert_eq!(sent(&s), 0, "a click that was meant for the other price");
    later(&mut s);
    press(&mut s);
    let away = s.queue.items[0].away.as_ref().unwrap();
    assert_eq!((away.tier, away.credits), (0, 1_120));
}

#[test]
fn a_speed_that_the_menu_does_not_show_is_neither_picked_nor_sent() {
    let mut s = outwaited();
    press(&mut s);
    assert_eq!((sent(&s), toasts(&s), at(&s)), (0, vec![PRICE_CHANGED], (Where::Here, true)));
    choose(&mut s, 1);
    assert_eq!((at(&s).0, draw(&s).as_deref()), (CLOUD, Some("Send to the cloud · 1,120 credits")));
    choose(&mut s, 2);
    assert_eq!(at(&s).0, Where::Cloud { tier: 2 });
}

#[test]
fn a_speed_that_the_menu_no_longer_shows_is_not_sent_by_the_yes_of_its_consent() {
    let mut s = outwaited();
    s.cloud.waits = None;
    s.settings.cloud_consent.clear();
    press(&mut s);
    assert_eq!(s.cloud.screen.presses, ["asked"]);
    super::super::demo_line(&mut s, &[0, 1_200, 0]);
    settle(&mut s);
    super::super::demo_yes(&mut s);
    assert_eq!((sent(&s), toasts(&s), at(&s)), (0, vec![PRICE_CHANGED], (Where::Here, true)));
}

#[test]
fn another_order_takes_the_choice_back_and_says_so() {
    let kind: fn(&mut AppState) = |s| {
        let mut row = price(s).clone();
        row.kind = Kind::Book;
        s.cloud.prices.as_mut().unwrap().rows.push(row);
        s.cloud.screen.order.as_mut().unwrap().kind = Kind::Book;
    };
    let model: fn(&mut AppState) = |s| {
        let mut row = price(s).clone();
        row.model = "dots".into();
        s.cloud.prices.as_mut().unwrap().rows.push(row);
        s.cloud.screen.order.as_mut().unwrap().model = "dots".into();
    };
    let length: fn(&mut AppState) = |s| s.cloud.screen.order = Some(ordered(&"a".repeat(49_000)));
    let words: fn(&mut AppState) = |s| s.cloud.screen.order = Some(ordered(&"b".repeat(50_000)));
    let unpriced: fn(&mut AppState) = |s| s.cloud.screen.order.as_mut().unwrap().parts = vec![1];
    for (what, change) in
        [("kind", kind), ("model", model), ("length", length), ("words", words), ("no offer", unpriced)]
    {
        for is_open in [false, true] {
            let mut s = chosen();
            s.cloud.screen.chooser.choosing = is_open;
            change(&mut s);
            settle(&mut s);
            settle(&mut s);
            assert_eq!((toasts(&s), at(&s)), (vec![ORDER_CHANGED], (Where::Here, is_open)), "{what}");
            press(&mut s);
            assert_eq!(
                (sent(&s), s.cloud.screen.presses.len()),
                (0, 0),
                "{what}: a click that was meant for the cloud"
            );
        }
        let mut s = chosen();
        s.cloud.screen.is_shown = false;
        change(&mut s);
        settle(&mut s);
        assert_eq!((toasts(&s), at(&s).0), (vec![], Where::Here), "{what}: another screen");
    }
}

#[test]
fn a_refused_send_says_why_and_opens_the_menu_again() {
    let prices: fn(&mut AppState) = |s| s.cloud.prices = None;
    let offer: fn(&mut AppState) = |s| price(s).model = "dots".into();
    let balance: fn(&mut AppState) = |s| s.cloud.balance = Some(999);
    let long: fn(&mut AppState) = |s| s.cloud.screen.order.as_mut().unwrap().parts = vec![150_001];
    for (change, why, asked) in [
        (prices, PRICE_CHANGED, 1),
        (offer, PRICE_CHANGED, 1),
        (balance, "Not enough credits: you have 999.", 1),
        (long, "This is too large for the cloud.", 0),
    ] {
        let mut s = chosen();
        change(&mut s);
        press(&mut s);
        assert_eq!((toasts(&s), sent(&s), s.cloud.asked), (vec![why], 0, asked));
        assert_eq!((at(&s), s.cloud.screen.presses.as_slice()), ((Where::Here, true), ["refused"].as_slice()));
        s.cloud.screen.chooser.choosing = false;
        press(&mut s);
        assert_eq!(s.cloud.screen.presses, ["refused"], "the second press of a double click makes nothing here");
    }
}

#[test]
fn a_refused_send_opens_no_menu_where_there_is_no_choice() {
    let gone: fn(&mut AppState) = |s| s.cloud.screen.order = None;
    let model: fn(&mut AppState) = |s| s.cloud.screen.order.as_mut().unwrap().model = "auto".into();
    let mode: fn(&mut AppState) = |s| crate::ui::licence::demo(s, true, false);
    for change in [gone, model, mode] {
        let mut s = chosen();
        change(&mut s);
        press(&mut s);
        assert_eq!((sent(&s), toasts(&s), at(&s)), (0, vec![ORDER_CHANGED], (Where::Here, false)));
    }
}

#[test]
fn the_menu_says_why_the_cloud_makes_no_offer() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let long: fn(&mut AppState) = |s| s.cloud.screen.order.as_mut().unwrap().parts = vec![150_001];
    let offer: fn(&mut AppState) = |s| price(s).model = "dots".into();
    let asked: fn(&mut AppState) = |s| {
        s.cloud.prices = None;
        demo_asked(s);
    };
    let unreachable: fn(&mut AppState) = |s| {
        s.cloud.prices = None;
        s.cloud.pricing = Pricing::Failed(crate::i18n::Said::key("cloud.balance_held"));
    };
    for (change, why, times) in [
        (long, "This is too large for the cloud.", 0),
        (offer, "The cloud does not offer this.", 1),
        (asked, "Asking the cloud…", 1),
        (unreachable, "The cloud cannot be reached. Try again later.", 1),
    ] {
        let mut s = unchosen();
        change(&mut s);
        let mut rt = window(s);
        click(&mut rt, "where");
        assert_eq!((said(&rt, "stand-in-note"), rt.state.cloud.asked), (vec![why.to_owned()], times));
        assert_eq!((said(&rt, "stand-in-cloud-0"), said(&rt, "stand-in-here").len()), (vec!["Cloud".to_owned()], 3));
    }
}

#[test]
fn without_an_order_or_the_cloud_there_is_no_chip_and_no_press_is_ignored() {
    let gone: fn(&mut AppState) = |s| s.cloud.screen.order = None;
    let model: fn(&mut AppState) = |s| s.cloud.screen.order.as_mut().unwrap().model = "auto".into();
    let mode: fn(&mut AppState) = |s| crate::ui::licence::demo(s, true, false);
    let closed: fn(&mut AppState) = super::super::demo_closed;
    for change in [gone, model, mode, closed] {
        let mut s = unchosen();
        change(&mut s);
        for is_making in [false, true] {
            s.cloud.screen.is_making = is_making;
            settle(&mut s);
            let bar = s.cloud.screen.chooser.bar(&s, Palette::new(), order(&s).as_ref(), is_making);
            assert!(bar.chip.is_none() && bar.send.is_none());
            press(&mut s);
            press(&mut s);
        }
        s.cloud.screen.chooser.choosing = true;
        assert!(s.cloud.screen.chooser.menu(&s, Palette::new(), order(&s).as_ref(), None).is_none());
        assert_eq!((s.cloud.screen.presses.as_slice(), s.cloud.asked), (["here"; 4].as_slice(), 0));
    }
}

#[test]
fn the_consent_takes_no_answer_in_its_first_half_second_and_its_yes_presses_again() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = chosen();
    s.settings.cloud_consent.clear();
    let mut rt = window(s);
    rt.update(|s, _| press(s));
    rt.frame(0.02);
    assert_eq!(said(&rt, "cloud-consent")[2], "1,000 credits");
    rt.click("cloud-consent-yes");
    rt.frame(0.02);
    rt.frame(0.02);
    assert!(is_asking(&rt.state) && rt.state.settings.agreed_to(Kind::Speak).is_none());
    rt.update(|s, _| press(s));
    wait(&mut rt);
    click(&mut rt, "cloud-consent-yes");
    assert_eq!(rt.state.cloud.screen.presses, ["asked", "covered", "cloud"]);
    assert_eq!((sent(&rt.state), toasts(&rt.state)), (1, vec![]));
}

#[test]
fn a_yes_passes_the_screens_own_refusals_and_the_price_again() {
    for (change, came_to) in [
        ((|s| s.cloud.screen.block = true) as fn(&mut AppState), "blocked"),
        (|s| price(s).per_million = vec![30_000; 3], "refused"),
    ] {
        let mut s = chosen();
        s.settings.cloud_consent.clear();
        press(&mut s);
        change(&mut s);
        s.shell.now += 1.0;
        super::super::answer(&mut s, true);
        assert_eq!((s.cloud.screen.presses.as_slice(), sent(&s)), (["asked", came_to].as_slice(), 0));
    }
}

#[test]
fn under_a_dialog_nothing_is_sent_or_said() {
    let mut s = chosen();
    s.settings.open = true;
    press(&mut s);
    assert_eq!((s.cloud.screen.presses.as_slice(), sent(&s)), (["covered"].as_slice(), 0));
    assert_eq!((toasts(&s), at(&s)), (vec![], (CLOUD, false)));
}

#[test]
fn the_other_bar_takes_the_choice_back_and_guards_its_button() {
    let mut s = chosen();
    s.cloud.screen.is_making = true;
    press(&mut s);
    assert!(s.cloud.screen.presses.is_empty(), "before a frame drew it");
    assert_eq!((draw(&s), at(&s)), (None, (Where::Here, false)));
    press(&mut s);
    assert!(s.cloud.screen.presses.is_empty());
    later(&mut s);
    choose(&mut s, 0);
    draw(&s);
    assert_eq!(at(&s).0, CLOUD, "the bar stayed");
    s.cloud.screen.is_making = false;
    draw(&s);
    assert_eq!(at(&s).0, Where::Here);

    let mut s = unchosen();
    draw(&s);
    s.shell.now += 1.0;
    s.cloud.screen.is_making = true;
    press(&mut s);
    draw(&s);
    press(&mut s);
    assert!(s.cloud.screen.presses.is_empty(), "also when it was not chosen: Stop stood there");
}

#[test]
fn nothing_moves_under_the_consent() {
    let mut s = chosen();
    s.settings.cloud_consent.clear();
    press(&mut s);
    s.cloud.screen.is_making = true;
    price(&mut s).per_million = vec![30_000; 3];
    settle(&mut s);
    draw(&s);
    assert_eq!(at(&s).0, CLOUD);
    s.cloud.screen.order = None;
    settle(&mut s);
    assert_eq!(at(&s).0, CLOUD);
}

#[test]
fn the_place_and_the_menu_follow_the_screen() {
    let mut s = chosen();
    s.cloud.screen.chooser.choosing = true;
    s.cloud.screen.is_shown = false;
    settle(&mut s);
    assert_eq!(at(&s), (CLOUD, false), "another screen");
    s.cloud.screen.chooser.choosing = true;
    s.cloud.screen.is_shown = true;
    s.cloud.prices = None;
    settle(&mut s);
    assert_eq!(at(&s), (Where::Here, true), "the menu waits for the prices");
    s.cloud.screen.order = None;
    settle(&mut s);
    assert_eq!(at(&s), (Where::Here, false));
}

#[test]
fn an_order_is_read_only_while_something_is_chosen_or_open() {
    let needs = |change: fn(&mut Chooser)| {
        let mut chooser = Chooser::new("stand-in", chooser, press);
        change(&mut chooser);
        chooser.needs_order(&AppState::default())
    };
    assert!(!needs(|_| {}));
    assert!(needs(|chooser| chooser.choosing = true));
    assert!(needs(|chooser| chooser.place.set(CLOUD)));
}

#[test]
fn an_item_of_something_else_than_the_order_is_not_sent() {
    let mut s = chosen();
    s.cloud.screen.text = "a".repeat(60_000);
    press(&mut s);
    assert_eq!((s.queue.items.len(), at(&s).0), (0, Where::Here));
    assert_eq!(toasts(&s), [crate::i18n::t("cloud.failed")]);
}

#[test]
fn each_kind_asks_with_its_own_text_and_a_yes_holds_for_that_kind_and_version() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let kinds = [
        (Kind::Speak, "The text and the voice's name, reference clips with their transcripts"),
        (Kind::Book, "The book's text and the voice's name,"),
        (Kind::Dub, "The media file, the texts made from it,"),
        (Kind::Train, "The recordings and the voice's name, reference clips"),
    ];
    let of_kind = |s: &mut AppState, kind| {
        price(s).kind = kind;
        s.cloud.screen.order.as_mut().unwrap().kind = kind;
        choose(s, 0);
    };
    for (kind, text) in kinds {
        let mut s = unchosen();
        for (other, _) in kinds.into_iter().filter(|(other, _)| *other != kind) {
            s.settings.cloud_consent.insert(other, 1);
        }
        of_kind(&mut s, kind);
        let mut rt = window(s);
        click(&mut rt, "go");
        let consent = said(&rt, "cloud-consent");
        assert!(consent[1].starts_with(text) && consent[1].contains("or after 7 days."), "{consent:?}");
        assert_eq!(rt.state.cloud.screen.presses, ["asked"]);
        click(&mut rt, "cloud-consent-yes");
        // The stand-in's item is Speak's, so only that one is sent.
        assert_eq!(
            (rt.state.cloud.screen.presses.as_slice(), sent(&rt.state)),
            (["asked", "cloud"].as_slice(), usize::from(kind == Kind::Speak))
        );
    }
    for (kind, _) in kinds {
        let mut s = unchosen();
        of_kind(&mut s, kind);
        press(&mut s);
        s.shell.now += 1.0;
        super::super::answer(&mut s, true);
        assert_eq!(s.settings.cloud_consent, std::collections::HashMap::from([(kind, 1)]));
        s.cloud.prices.as_mut().unwrap().consent = 2;
        of_kind(&mut s, kind);
        press(&mut s);
        assert_eq!(s.cloud.screen.presses, ["asked", "cloud", "asked"], "a new version");
    }
}

#[test]
fn stop_that_became_send_sends_nothing_with_only_the_calls_of_each_frame() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = unchosen();
    s.settings.cloud_consent.insert(Kind::Speak, 1);
    s.cloud.screen.is_making = true;
    let mut rt = window(s);
    click(&mut rt, "where");
    click(&mut rt, "stand-in-cloud-0");
    assert_eq!(said(&rt, "go"), ["Send to the cloud · 1,000 credits"]);
    rt.update(|s, _| s.cloud.screen.is_making = false);
    rt.frame(0.02);
    assert_eq!(said(&rt, "go"), ["Make"]);
    rt.click("go");
    rt.frame(0.02);
    rt.frame(0.02);
    assert!(rt.state.cloud.screen.presses.is_empty());
    wait(&mut rt);
    click(&mut rt, "go");
    assert_eq!(rt.state.cloud.screen.presses, ["here"]);
}

#[test]
fn without_the_chip_a_press_before_the_other_bar_is_drawn_counts() {
    let mut s = unchosen();
    s.cloud.screen.order = None;
    draw(&s);
    s.cloud.screen.is_making = true;
    press(&mut s);
    assert_eq!(s.cloud.screen.presses, ["here"]);
}

#[test]
fn a_yes_sends_the_order_and_credits_that_its_dialog_named() {
    let asked = |change: fn(&mut AppState)| {
        let mut s = chosen();
        choose_other(&mut s);
        draw(&s);
        s.settings.cloud_consent.clear();
        press(&mut s);
        change(&mut s);
        s.shell.now += 1.0;
        super::super::answer(&mut s, true);
        assert!(s.cloud.answering.is_none());
        let sent: Vec<_> = s.queue.items.iter().map(|i| (i.text.len(), i.away.as_ref().unwrap().credits)).collect();
        (s.cloud.screen.presses.clone(), sent)
    };
    let ours = |_: &mut AppState| {};
    assert_eq!(asked(ours), (vec!["asked", "cloud"], vec![(50_000, 1_000)]));
    let other_presses: fn(&mut AppState) = press_other;
    assert_eq!(asked(other_presses), (vec!["asked", "other did nothing", "cloud"], vec![(50_000, 1_000)]));
    let other_chooses: fn(&mut AppState) = |s| {
        choose_other(s);
        draw(s);
    };
    assert_eq!(asked(other_chooses), (vec!["asked", "cloud"], vec![(50_000, 1_000)]));
    let other_bar: fn(&mut AppState) = |s| {
        s.cloud.screen.is_making = true;
        draw(s);
    };
    assert_eq!(asked(other_bar), (vec!["asked", "cloud"], vec![(50_000, 1_000)]));
    let wrong_handler: fn(&mut AppState) = |s| s.cloud.screen.chooser.press = press_other;
    assert_eq!(asked(wrong_handler), (vec!["asked"], vec![]));
    for change in [
        (|s| {
            s.cloud.screen.text = "a".repeat(40_000);
            s.cloud.screen.order = Some(ordered(&s.cloud.screen.text));
        }) as fn(&mut AppState),
        |s| s.cloud.prices.as_mut().unwrap().rev = 2,
        |s| {
            s.cloud.screen.chooser.place.set(Where::Here);
            s.cloud.screen.chooser.quote.replace(None);
        },
    ] {
        assert_eq!(asked(change), (vec!["asked", "refused"], vec![]));
    }
}

#[test]
fn what_a_press_may_send_does_not_outlast_what_it_was_for() {
    let rev: fn(&mut AppState) = |s| s.cloud.prices.as_mut().unwrap().rev = 2;
    let consent: fn(&mut AppState) = |s| s.cloud.prices.as_mut().unwrap().consent = 2;
    let credits: fn(&mut AppState) = |s| price(s).per_million = vec![30_000; 3];
    let gone: fn(&mut AppState) = |s| s.cloud.prices = None;
    let mode: fn(&mut AppState) = |s| crate::ui::licence::demo(s, true, false);
    let place: fn(&mut AppState) = |s| {
        let order = order(s);
        pick(s, chooser, order.as_ref(), Where::Here);
    };
    let frame: fn(&mut AppState) = |s| s.shell.now += 0.02;
    let balance: fn(&mut AppState) = |s| s.cloud.balance = Some(999);
    let unchanged: fn(&mut AppState) = |_| {};
    let kept = |change: fn(&mut AppState)| {
        let mut s = chosen();
        let order = order(&s);
        let Press::Cloud(go) = pressed(&mut s, chooser, false).unwrap().go(&mut s, order.as_ref()) else { panic!() };
        change(&mut s);
        let text = s.cloud.screen.text.clone();
        send(&mut s, go, new(&text), drafted(&text));
        let is_offered = may_make(&s, "zonos");
        assert_eq!(at(&s).1, is_offered && sent(&s) == 0, "the menu opens where there is a choice");
        (sent(&s), toasts(&s).join(" "))
    };
    assert_eq!(kept(unchanged), (1, String::new()));
    for change in [rev, consent, credits, gone, mode, place, frame] {
        assert_eq!(kept(change), (0, PRICE_CHANGED.to_owned()));
    }
    assert_eq!(kept(balance), (0, "Not enough credits: you have 999.".to_owned()));

    let mut s = chosen();
    let (order, pressed) = (order(&s), pressed(&mut s, chooser, false).unwrap());
    s.shell.now += 0.02;
    assert!(matches!(pressed.go(&mut s, order.as_ref()), Press::Refused));
}

#[test]
fn a_send_from_a_screen_is_marked_as_not_said_yet() {
    let mut s = chosen();
    press(&mut s);
    let id = s.queue.items[0].id;
    assert!(run::known(&mut s, id).unwrap().is_silent);
}

#[test]
fn one_press_cannot_send_twice() {
    let mut s = chosen();
    let (order, text) = (order(&s), s.cloud.screen.text.clone());
    let goes = [(); 2].map(|()| pressed(&mut s, chooser, false).unwrap().go(&mut s, order.as_ref()));
    for go in goes {
        let Press::Cloud(go) = go else { panic!() };
        send(&mut s, go, new(&text), drafted(&text));
    }
    assert_eq!((sent(&s), toasts(&s)), (1, vec![PRICE_CHANGED]));
}

#[test]
fn a_send_button_that_was_not_drawn_with_its_label_sends_nothing() {
    let dropped: fn(&mut AppState) = |s| {
        next_frame(s);
        let _ = s.cloud.screen.chooser.bar(s, Palette::new(), order(s).as_ref(), false);
    };
    let no_bar: fn(&mut AppState) = |s| next_frame(s);
    for change in [dropped, no_bar] {
        let mut s = chosen();
        change(&mut s);
        s.shell.now += 1.0;
        press(&mut s);
        assert_eq!((sent(&s), toasts(&s)), (0, vec![PRICE_CHANGED]));
    }
}

#[test]
fn a_bar_counts_as_showing_what_it_draws_and_not_what_was_chosen() {
    let mut s = chosen();
    s.cloud.screen.order = Some(ordered(&"a".repeat(10_000)));
    assert_eq!(draw(&s).as_deref(), Some("Send to the cloud · 200 credits"));
    let drawn = s.cloud.screen.chooser.drawn.borrow();
    assert_eq!(drawn.as_ref().unwrap().1.credits, 200);
}

fn full(name: &str) -> FullPath {
    FullPath::full(std::env::temp_dir().join(name)).unwrap()
}

#[test]
fn an_order_is_measured_in_the_unit_of_its_price() {
    let speak = drafted("abcd");
    assert_eq!(Order::speak(&speak).unwrap().parts, [4]);
    let chapters = json!([{ "title": "One", "text": "abcd" }, { "title": "Two", "text": "ef" }]);
    let book = pack::book(json!({ "voice_id": "anna", "chapters": chapters }), "zonos");
    let order = Order::book(&book).unwrap();
    assert_eq!((order.kind, order.model.as_str(), order.parts), (Kind::Book, "zonos", vec![7, 5]));
    assert_eq!((Order::book(&speak), Order::speak(&book)), (None, None));
    let recipe = Recipe { texts: vec![], ..speak.recipe.clone() };
    assert_eq!(Order::speak(&pack::Draft { recipe, ..speak }), None);

    let film = full("film.mp4");
    let dubbed = pack::dub(json!({ "voice_id": "anna" }), &film, 61.2, "zonos");
    let dub = |seconds| Order::dub(&dubbed, seconds).map(|order| (order.kind, order.parts));
    assert_eq!(dub(61.2), Some((Kind::Dub, vec![62])));
    assert_eq!([0.0, -1.0, f64::NAN, f64::INFINITY].map(dub), [const { None }; 4]);
    let trained = pack::train("anna", vec![], 100, 150);
    let train = |ms, epochs| Order::train(&trained, ms, epochs).map(|order| (order.kind, order.parts));
    assert_eq!(train(90_000, 100), Some((Kind::Train, vec![150])));
    assert_eq!((train(0, 100), train(90_000, 0)), (None, None));
}

#[test]
fn an_order_is_another_one_with_any_other_voice_word_setting_or_file() {
    let speak = |change: fn(&mut Value)| {
        let mut params = json!({ "voice_id": "anna", "text": "abcd", "language": "en", "speed": 1.0 });
        change(&mut params);
        Order::speak(&pack::speak(params, "zonos")).unwrap()
    };
    let first = speak(|_| ());
    assert_eq!(first, speak(|_| ()));
    for change in [
        (|p| p["voice_id"] = json!("ben")) as fn(&mut Value),
        |p| p["text"] = json!("abce"),
        |p| p["language"] = json!("de"),
        |p| p["speed"] = json!(1.1),
    ] {
        let other = speak(change);
        assert_eq!(other.parts, first.parts);
        assert_ne!(other, first);
    }
    let dub = |name| Order::dub(&pack::dub(json!({ "voice_id": "anna" }), &full(name), 60.0, "zonos"), 60.0);
    assert_ne!(dub("a.mp4"), dub("b.mp4"));
    let train = |name, modified| {
        let recording =
            crate::ui::away::recordings::Recording { path: full(name), stamp: pack::Stamp { bytes: 1, modified } };
        Order::train(&pack::train("anna", vec![recording], 100, 150), 90_000, 100)
    };
    assert_ne!(train("a.wav", 1), train("b.wav", 1));
    assert_ne!(train("a.wav", 1), train("a.wav", 2));
    let in_czech = pack::Draft { language: "cs".into(), ..drafted("abcd") };
    assert_ne!(Order::speak(&in_czech), Order::speak(&drafted("abcd")), "the worker's sentences are in it");
}

fn supplied(workers: u16, usual_s: Option<u32>) -> Option<Supply> {
    Some(Supply { workers, usual_s })
}

/// Eight parts, so that each speed of the price list has another number of workers.
fn eight_parts() -> AppState {
    let mut s = unchosen();
    s.settings.cloud_consent.insert(Kind::Speak, 1);
    s.cloud.screen.text = format!("{}\n", "a".repeat(6_999)).repeat(8);
    s.cloud.screen.order = Some(ordered(&s.cloud.screen.text));
    price(&mut s).secs_per_unit = 0.06;
    s
}

fn opened(mut s: AppState, supply: Option<Supply>) -> Runtime<AppState> {
    demo_supply(&mut s, supply);
    let mut rt = window(s);
    click(&mut rt, "where");
    rt
}

fn speeds(rt: &Runtime<AppState>) -> usize {
    (0..3).filter(|tier| said(rt, &format!("stand-in-cloud-{tier}")).len() > 1).count()
}

#[test]
fn the_menu_has_the_speeds_that_the_cloud_has_the_cards_for_and_says_why_others_are_missing() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let few = |n: &str| vec![format!("The cloud can use only {n} right now, so the faster speeds are missing.")];
    for (supply, shown, says) in [
        (None, 3, vec![]),
        (supplied(8, None), 3, vec![]),
        (supplied(3, None), 2, few("3 graphics cards")),
        (supplied(2, None), 1, few("2 graphics cards")),
        (supplied(1, None), 1, few("1 graphics card")),
    ] {
        let rt = opened(eight_parts(), supply);
        assert_eq!((speeds(&rt), said(&rt, "stand-in-cards")), (shown, says), "{supply:?}");
    }
    let mut s = unchosen();
    s.cloud.screen.order = Some(ordered(&"a".repeat(5_000)));
    let rt = opened(s, supplied(1, None));
    assert_eq!((speeds(&rt), said(&rt, "stand-in-cards")), (1, vec![]), "it has one speed anyway");
}

#[test]
fn a_book_of_two_chapters_keeps_the_speed_of_two_machines() {
    let mut s = unchosen();
    demo_supply(&mut s, supplied(2, None));
    let shown = shown_offers(&s, Kind::Book, "zonos", &[1_000_000; 2]);
    assert_eq!(shown.iter().map(|offer| (offer.tier, offer.workers)).collect::<Vec<_>>(), [(0, 1), (1, 2)]);
}

#[test]
fn without_a_free_card_the_slowest_speed_stays_and_the_menu_says_what_is_known_of_the_wait() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut rt = opened(eight_parts(), supplied(0, None));
    let why = "No graphics card is free right now, and it is not known how long the wait is. You can still send this. \
               Nothing is charged until the work starts.";
    assert_eq!((speeds(&rt), said(&rt, "stand-in-cards")), (1, vec![why.to_owned()]));
    let row = ["Cloud", "1,120 credits", "about 58\u{a0}min once it starts", "start 2\u{a0}min", "work 56\u{a0}min"];
    assert_eq!(said(&rt, "stand-in-cloud-0"), row);
    let ink = rt.elements().into_iter().find(|e| e.text.as_deref() == Some(why)).unwrap().text_color;
    assert_eq!(ink, Some(Palette::new().warn));
    click(&mut rt, "stand-in-cloud-0");
    click(&mut rt, "go");
    assert_eq!(sent(&rt.state), 1);

    let mut s = eight_parts();
    let own = [("zonos_small".to_owned(), Supply { workers: 0, usual_s: None })].into();
    s.cloud.waits = Some(Balance {
        wait_s: vec![3_600; 3],
        supply: supplied(0, Some(740)),
        supply_of: own,
        ..super::super::balance_of(0, &[])
    });
    let mut rt = window(s);
    click(&mut rt, "where");
    let why = "No graphics card is free right now. The wait is usually about 12\u{a0}min. You can still send this. \
               Nothing is charged until the work starts.";
    assert_eq!((speeds(&rt), said(&rt, "stand-in-cards")), (1, vec![why.to_owned()]));
    let row = said(&rt, "stand-in-cloud-0");
    assert_eq!(row[2..4], ["about 1\u{a0}h\u{a0}10\u{a0}min", "in line 12\u{a0}min"]);
}

#[test]
fn what_another_models_machines_can_give_changes_nothing() {
    let _heavy = crate::ui::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
    let mut s = eight_parts();
    let none = Supply { workers: 0, usual_s: None };
    s.cloud.waits = Some(Balance {
        wait_of: [("zonos".to_owned(), vec![]), ("zonos_small".to_owned(), vec![])].into(),
        supply: Some(none),
        supply_of: [("zonos_small".to_owned(), none)].into(),
        ..super::super::balance_of(0, &[])
    });
    let mut rt = window(s);
    click(&mut rt, "where");
    assert_eq!((speeds(&rt), said(&rt, "stand-in-cards")), (3, vec![]));
}

#[test]
fn what_the_user_looks_at_is_asked_for_again_once_it_is_old() {
    let told = |s: &mut AppState, answer| super::super::told(s, 0, "demo", super::super::News::Balance(answer));
    let after = |s: &mut AppState, seconds: f64| {
        s.shell.now += seconds;
        settle(s);
        settle(s);
        s.cloud.asked
    };
    let mut s = chosen();
    super::super::refresh(&mut s);
    told(&mut s, Ok(Balance { supply: supplied(3, None), ..super::super::balance_of(5_300, &[]) }));
    assert_eq!((after(&mut s, 59.0), super::super::due(&s)), (1, Some(s.shell.now + 1.0)));
    assert_eq!(after(&mut s, 1.0), 2, "a speed is chosen");
    told(&mut s, Err(Refused::Busy));
    assert_eq!((s.cloud.balance, s.cloud.waits.is_none()), (Some(5_300), true));
    assert_eq!((after(&mut s, 29.0), after(&mut s, 1.0)), (2, 3), "sooner after a failure");
    s.cloud.asking = true;
    assert_eq!((after(&mut s, 100.0), super::super::due(&s)), (3, None), "one question at a time");
    s.cloud.asking = false;
    s.cloud.screen.is_shown = false;
    assert_eq!((after(&mut s, 100.0), super::super::due(&s)), (3, None), "another screen");

    let mut s = unchosen();
    let order = order(&s);
    open(&mut s, chooser, order.as_ref());
    assert_eq!((after(&mut s, 59.0), after(&mut s, 1.0)), (1, 2), "the menu is open");
    s.cloud.screen.chooser.choosing = false;
    assert_eq!((after(&mut s, 100.0), super::super::due(&s)), (2, None), "this computer is chosen");
}

#[test]
fn a_press_after_the_last_card_was_taken_is_refused_once() {
    const TAKEN: &str = "No graphics card is free any more, so nothing was sent. Look at the wait and choose again.";
    let (free, none, usual) = (supplied(3, None), supplied(0, None), supplied(0, Some(740)));
    for (told, now, is_refused) in [
        (free, none, true),
        (free, usual, true),
        (None, none, true),
        (none, free, false),
        (none, None, false),
        (none, usual, false),
        (free, supplied(1, None), false),
        (free, None, false),
    ] {
        for has_settled in [false, true] {
            let mut s = unchosen();
            s.settings.cloud_consent.insert(Kind::Speak, 1);
            demo_supply(&mut s, told);
            choose(&mut s, 0);
            demo_supply(&mut s, now);
            if has_settled {
                settle(&mut s);
                later(&mut s);
            }
            press(&mut s);
            let toast: &[&str] = if is_refused { &[TAKEN] } else { &[] };
            assert_eq!((sent(&s), toasts(&s).as_slice()), (usize::from(!is_refused), toast), "{told:?} {now:?}");
            if is_refused {
                assert_eq!(at(&s), (Where::Here, true));
                choose(&mut s, 0);
                press(&mut s);
                assert_eq!(sent(&s), 1, "the menu said it");
            }
        }
    }
}

#[test]
fn a_speed_that_fell_to_the_slowest_when_the_cards_ran_out_is_refused_once_too() {
    for has_settled in [false, true] {
        let mut s = eight_parts();
        demo_supply(&mut s, supplied(8, None));
        choose(&mut s, 2);
        assert_eq!(at(&s).0, Where::Cloud { tier: 2 });
        demo_supply(&mut s, supplied(0, None));
        if has_settled {
            settle(&mut s);
            later(&mut s);
            assert_eq!(at(&s).0, CLOUD);
        }
        press(&mut s);
        assert_eq!((sent(&s), toasts(&s).len(), at(&s)), (0, 1, (Where::Here, true)));
        assert_eq!(toasts(&s), [crate::i18n::t("cloud.no_card_now")]);
    }
}

#[test]
fn a_press_that_waited_while_the_cards_ran_out_says_so() {
    let mut s = eight_parts();
    demo_supply(&mut s, supplied(8, None));
    choose(&mut s, 2);
    let pressed = pressed(&mut s, chooser, false).unwrap();
    demo_supply(&mut s, supplied(0, None));
    settle(&mut s);
    assert_eq!(at(&s).0, CLOUD);
    let (order, pressed) = (order(&s), pressed.after_wait(&s, false));
    assert!(matches!(pressed.go(&mut s, order.as_ref()), Press::Refused));
    assert_eq!(toasts(&s), [crate::i18n::t("cloud.no_card_now")]);
}

#[test]
fn a_menu_that_was_open_when_the_cards_ran_out_has_told_it() {
    let mut s = chosen();
    s.cloud.screen.chooser.choosing = true;
    demo_supply(&mut s, supplied(0, None));
    settle(&mut s);
    s.cloud.screen.chooser.choosing = false;
    press(&mut s);
    assert_eq!((sent(&s), toasts(&s)), (1, vec![]));
}

#[test]
fn the_yes_of_a_consent_sends_nothing_once_the_last_card_was_taken() {
    let mut s = chosen();
    s.settings.cloud_consent.clear();
    press(&mut s);
    demo_supply(&mut s, supplied(0, None));
    super::super::demo_yes(&mut s);
    assert_eq!((sent(&s), toasts(&s)), (0, vec![crate::i18n::t("cloud.no_card_now").as_str()]));
}
