use super::super::components::{Button, Tone, icons};
use super::super::theme::{Palette, ty};
use super::super::{away, license, queue, shell, voicemodels::NotHere};
use super::{
    Kind, Lack, Pricing, add, add_rest, add_row, agreed, balance_line, best_offer, cannot_pay, credits, grayed_rows,
    has_no_card, here_row, is_asking, is_shown, is_too_long, longer_is_cheaper, may_make, note, offer_rows, offers,
    row_of, run, shortage, shown_offers, too_short, usable,
};
use crate::i18n::{t, tf};
use crate::state::AppState;
use away::{Where, choose, pack};
use mimvox_license::cloud::{Offer, media_units, text_units, train_units};
use rune::{El, Side, col, text};
use std::cell::{Cell, RefCell};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io;
use std::rc::Rc;

/// What a screen would have the cloud make, as the screen is now. A constructor is `None` when there is nothing to
/// price: no length, or a recipe of another kind.
#[derive(Clone, Debug, PartialEq)]
pub struct Order {
    kind: Kind,
    model: String,
    /// The length of each part in the unit of the kind's price.
    parts: Vec<u64>,
    /// Stands for all that the worker gets: the voices, the words and every setting.
    asks: u64,
}

/// What is hashed is written as it is made: a book is asked for in each frame that shows its price.
struct Hashed(DefaultHasher);

impl io::Write for Hashed {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.0.write(bytes);
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn asks(draft: &pack::Draft) -> Option<u64> {
    let mut hashed = Hashed(DefaultHasher::new());
    serde_json::to_writer(&mut hashed, &draft.recipe).ok()?;
    draft.language.hash(&mut hashed.0);
    draft.media.iter().for_each(|file| file.as_os_str().hash(&mut hashed.0));
    draft.recordings.iter().for_each(|file| (file.path.as_os_str(), file.stamp).hash(&mut hashed.0));
    Some(hashed.0.finish())
}

impl Order {
    /// Characters of each of the recipe's texts.
    pub fn speak(draft: &pack::Draft) -> Option<Order> {
        (!draft.lacks_words()).then(|| Order::of_text(Kind::Speak, draft))?
    }

    /// Characters of each part's chapters.
    pub fn book(draft: &pack::Draft) -> Option<Order> {
        Order::of_text(Kind::Book, draft)
    }

    /// `seconds` of the media file.
    pub fn dub(draft: &pack::Draft, seconds: f64) -> Option<Order> {
        let is_long = seconds.is_finite() && seconds > 0.0;
        is_long.then(|| Order::new(Kind::Dub, draft, vec![media_units(seconds)]))?
    }

    /// `ms` of recordings, `epochs` times.
    pub fn train(draft: &pack::Draft, ms: u64, epochs: u32) -> Option<Order> {
        (ms > 0 && epochs > 0).then(|| Order::new(Kind::Train, draft, vec![train_units(ms, epochs)]))?
    }

    fn new(kind: Kind, draft: &pack::Draft, parts: Vec<u64>) -> Option<Order> {
        let is_kind = draft.recipe.kind == kind;
        is_kind.then(|| Some(Order { kind, model: draft.model.clone(), parts, asks: asks(draft)? }))?
    }

    pub fn parts(&self) -> &[u64] {
        &self.parts
    }

    /// Beyond what one job of the price table may have.
    pub fn is_over_the_most(&self, s: &AppState) -> bool {
        let row = row_of(s, self.kind, &self.model);
        let all = self.parts.iter().fold(0, |sum: u64, part| sum.saturating_add(*part));
        row.is_some_and(|row| all > row.max_units)
    }

    fn of_text(kind: Kind, draft: &pack::Draft) -> Option<Order> {
        Order::new(kind, draft, text_units(&draft.recipe).filter(|parts| !parts.is_empty())?)
    }
}

/// Where a screen's chooser is in the state.
pub type Of = fn(&mut AppState) -> &mut Chooser;

/// What a screen knows of its order beside the prices.
#[derive(Clone, Copy)]
pub struct Rules {
    /// Why the cloud cannot make it at any price.
    pub refuses: fn(&AppState, &Order) -> Option<String>,
    /// Why there is no order. `None` where the screen has no place to choose.
    pub lacks: fn(&AppState) -> Option<Lack>,
    /// The line under the offers.
    pub says: fn(&AppState) -> Option<String>,
    /// Why this computer cannot make it.
    pub not_here: fn(&AppState) -> Option<NotHere>,
    /// `None` where a place is chosen for one order alone.
    pub kept: Option<Kept>,
}

/// The place that is chosen for all that a screen makes: [`follow`] keeps to it.
#[derive(Clone, Copy)]
pub struct Kept {
    /// It is the cloud, or only the cloud can make this.
    pub is_cloud: fn(&AppState) -> bool,
    /// The user chose the cloud, or this computer.
    pub picked: fn(&mut AppState, bool),
}

/// Where the next item of one screen is made, and the rules for a press on its send button.
pub struct Chooser {
    key: &'static str,
    of: Of,
    rules: Option<Rules>,
    /// This computer is not among the places.
    is_elsewhere: bool,
    /// What the send button does.
    press: fn(&mut AppState),
    place: Cell<Where>,
    /// What the credits on the button are for.
    quote: RefCell<Option<Quote>>,
    /// The menu is open.
    pub choosing: bool,
    /// The open menu has asked for the prices.
    has_asked: bool,
    /// When the button got another action, by the app's clock.
    action_at: Cell<f64>,
    /// The offer on the send button, and the frame that drew it.
    drawn: Rc<RefCell<Option<(u64, Drawn)>>>,
    /// Whether the bar drawn last was that of an item being made, and whether it, or the bar before that item, had
    /// the chip.
    was_making: Cell<bool>,
    had_chip: Cell<bool>,
}

#[derive(Clone)]
struct Quote {
    order: Order,
    credits: u32,
    /// The table of prices that the credits are from.
    rev: u32,
    has_no_card: bool,
}

impl Quote {
    fn is_same_price(&self, other: &Quote) -> bool {
        self.order == other.order && (self.credits, self.rev) == (other.credits, other.rev)
    }

    /// The last graphics card was taken since the user was told.
    fn has_lost_card(&self, s: &AppState) -> bool {
        !self.has_no_card && has_no_card(s, &self.order.model)
    }
}

#[derive(PartialEq)]
struct Drawn {
    place: Where,
    order: Order,
    credits: u32,
}

/// The offer that a consent named: its Yes sends this or nothing.
#[derive(Clone)]
pub(super) struct Seen {
    key: &'static str,
    of: Of,
    place: Where,
    quote: Quote,
}

/// What a bar draws of its chooser.
#[must_use]
pub struct Bar {
    pub chip: Option<El>,
    /// The send button while the cloud is chosen.
    pub send: Option<Label>,
}

/// The label of a send button, with its credits. Only a label that is taken counts as shown.
#[must_use]
pub struct Label {
    text: String,
    cost: String,
    offer: (u64, Drawn),
    drawn: Rc<RefCell<Option<(u64, Drawn)>>>,
}

impl Label {
    /// The cloud makes the same already.
    pub fn again(self, is_again: bool) -> Label {
        if !is_again {
            return self;
        }
        Label { text: format!("{} · {}", t("cloud.send_again"), self.cost), ..self }
    }

    #[must_use]
    pub fn text(self) -> String {
        self.drawn.replace(Some(self.offer));
        self.text
    }
}

/// What a press on the send button comes to.
#[must_use]
pub enum Press {
    Here,
    /// Hand it to [`send`] with the item, in this handler.
    Cloud(Go),
    /// The consent is open; its Yes presses again.
    Asked,
    /// The user was told why, and the menu is open again if there is a choice.
    Refused,
    /// Something covers the button.
    Covered,
}

/// The user saw this offer, pressed, and agreed to the consent. Only [`Pressed::go`] makes one, for this handler.
#[must_use]
pub struct Go {
    of: Of,
    place: Where,
    quote: Quote,
    offer: Offer,
    /// The version of the consent that the user agreed to.
    consent: u32,
    /// The app's clock stands still in a handler.
    at: f64,
}

/// A press that did not come too soon after the button changed, with what the button showed then. Only [`pressed`]
/// makes one, for this handler; one that had to wait goes on with [`Pressed::after_wait`].
#[must_use]
pub struct Pressed {
    of: Of,
    at: f64,
    place: Where,
    /// The cloud was chosen, also where it had no speed to offer.
    is_for_cloud: bool,
    /// `None` when no frame had shown it.
    shown: Option<Quote>,
    /// What the button showed last was for.
    drawn: Option<Order>,
    /// The version of the consent that the user had agreed to.
    consent: Option<u32>,
    has_waited: bool,
    /// Normox changed the text while the press waited.
    is_reworded: bool,
}

impl Chooser {
    /// `key` starts the keys of the menu, and no two choosers share one. `press` is what the send button does; the
    /// consent's Yes runs it too.
    pub fn new(key: &'static str, of: Of, press: fn(&mut AppState)) -> Chooser {
        Chooser {
            key,
            of,
            rules: None,
            is_elsewhere: false,
            press,
            place: Cell::new(Where::Here),
            quote: RefCell::new(None),
            choosing: false,
            has_asked: false,
            action_at: Cell::new(f64::NEG_INFINITY),
            drawn: Rc::new(RefCell::new(None)),
            was_making: Cell::new(false),
            had_chip: Cell::new(false),
        }
    }

    pub fn with_rules(self, rules: Rules) -> Chooser {
        Chooser { rules: Some(rules), ..self }
    }

    /// This computer does not make it: the menu has only the offers.
    pub fn elsewhere(self) -> Chooser {
        Chooser { is_elsewhere: true, ..self }
    }

    pub fn place(&self) -> Where {
        self.place.get()
    }

    /// The user looks at its prices and waits, or is about to send by them.
    pub fn is_watched(&self) -> bool {
        self.place() != Where::Here || self.choosing && self.has_asked
    }

    /// Whether [`follow`] will read the order; else a screen need not make it.
    pub fn needs_order(&self, s: &AppState) -> bool {
        self.place() != Where::Here || self.choosing || self.has_two_places() && is_for_cloud(s, self.rules)
    }

    fn has_two_places(&self) -> bool {
        !self.is_elsewhere
    }

    /// Call it only for a bar that this frame draws: what it returns counts as seen by the user. `is_making` says that
    /// it is the bar of an item being made, with Stop: its first frame takes the place back to this computer.
    pub fn bar(&self, s: &AppState, p: Palette, order: Option<&Order>, is_making: bool) -> Bar {
        let order = allowed(s, order);
        let has_place = has_place(s, self.rules, order);
        let had_chip = self.had_chip.get();
        self.turn(s, has_place || had_chip, is_making);
        self.had_chip.set(has_place || is_making && had_chip);
        let quote = order.and_then(|order| quote(s, self.rules, order, self.place()));
        let cost = quote.as_ref().map(|quote| credits(quote.credits.into()));
        self.drawn.replace(None);
        let offer = offered(self.place(), &quote);
        let nowhere = || match self.lacks_here(s) {
            _ if is_for_cloud(s, self.rules) => t("cloud.tier_0"),
            Some(_) => t("away.where"),
            None => t("away.here"),
        };
        let place = cost.as_ref().map_or_else(nowhere, |cost| tf("cloud.chip", &[("credits", cost)]));
        let glyph = if cost.is_some() { &icons::COIN } else { &icons::CHIP };
        let chip = has_place.then(|| {
            let (of, order) = (self.of, order.cloned());
            choose::chip(p, "where", glyph, place, move |s| open(s, of, order.as_ref()))
        });
        let send = cost.zip(offer).map(|(cost, offer)| Label {
            text: format!("{} · {cost}", t("cloud.send")),
            cost,
            offer: (s.cloud.frame.get(), offer),
            drawn: self.drawn.clone(),
        });
        Bar { chip, send }
    }

    /// Stop is drawn where the other bar has its button, so a place chosen in one bar does not hold in the other.
    /// Between two items of the queue no frame is drawn, so the bar stays.
    fn turn(&self, s: &AppState, has_chip: bool, is_making: bool) {
        if is_making == self.was_making.get() || is_asking(s) {
            return;
        }
        self.was_making.set(is_making);
        if self.place() != Where::Here || has_chip {
            self.place.set(Where::Here);
            self.quote.replace(None);
            self.action_at.set(shell::clock_now(s));
        }
    }

    fn lacks_here(&self, s: &AppState) -> Option<NotHere> {
        (self.rules?.not_here)(s)
    }

    /// The chosen speed costs much for so short a text.
    pub fn warns(&self, s: &AppState, speech_s: f32) -> Option<String> {
        let Where::Cloud { tier } = self.place() else { return None };
        let quote = self.quote.borrow();
        let order = &quote.as_ref()?.order;
        too_short(s, order.kind, &order.model, tier, &order.parts, speech_s)
    }

    /// No graphics card is free for the chosen speed. The menu says it too, but [`follow`] chooses without it.
    pub fn no_card(&self, s: &AppState) -> Option<String> {
        let quote = self.quote.borrow();
        let order = &quote.as_ref()?.order;
        shortage(s, order.kind, &order.model, &order.parts).filter(|_| has_no_card(s, &order.model))
    }

    /// Why the send button does nothing while this computer is chosen, and what the user can do.
    pub fn why_not_here(&self, s: &AppState, order: fn(&AppState) -> Option<Order>) -> Option<String> {
        let is_stuck = self.place() == Where::Here && (is_for_cloud(s, self.rules) || self.lacks_here(s).is_some());
        is_stuck.then(|| said_here(s, self.rules, is_for_cloud(s, self.rules), order(s).as_ref()))?
    }

    /// The open menu, at the chip; `here` is the time this computer takes.
    pub fn menu(&self, s: &AppState, p: Palette, order: Option<&Order>, here: Option<String>) -> Option<El> {
        let order = allowed(s, order);
        if !self.choosing || !has_place(s, self.rules, order) || license::is_asking_origin(s) {
            return None;
        }
        let refused = refusal(s, self.rules, order);
        let priced = order.filter(|_| refused.is_none());
        let offers = priced.map(|order| offer_rows(s, order.kind, &order.model, &order.parts)).unwrap_or_default();
        let has_offers = !offers.is_empty();
        let rows: Vec<_> = if self.is_elsewhere {
            offers
        } else {
            let there = if has_offers { offers } else { grayed_rows(s) };
            std::iter::once(here_row(here, self.lacks_here(s).map(|lack| lack.why))).chain(there).collect()
        };
        let line = |said: String, key: &str| {
            text(said).key(format!("{}-{key}", self.key)).role("status").font(ty::LABEL).color(p.text_dim).wrap()
        };
        let cards = priced.filter(|_| has_offers);
        let cards = cards.and_then(|order| shortage(s, order.kind, &order.model, &order.parts));
        let (refused, unknown) = refused.map_or((None, None), |lack| (Some(lack.said), lack.unknown));
        let answer = unknown.map(|voice| {
            let ask = move |s: &mut AppState| {
                license::asks_origin(s, &voice, license::Pick::Nothing);
            };
            Button::new(t("cloud.answer_origin")).small().key(format!("{}-origin", self.key)).on_press(ask).build(p)
        });
        let note = refused.or_else(|| order.and_then(|order| note(s, order.kind, &order.model, &order.parts)));
        let advice = priced.filter(|order| longer_is_cheaper(s, order.kind, &order.model, &order.parts));
        let advice = advice.map(|_| {
            let said = text(t("cloud.longer_cheaper")).key(format!("{}-longer", self.key));
            said.role("status").font(ty::CAPTION).color(p.text_faint).wrap()
        });
        let under = self.rules.filter(|_| has_offers).and_then(|rules| (rules.says)(s));
        let footer = col()
            .w_full()
            .gap(8.0)
            .children(advice)
            .children(under.map(|said| line(said, "under")))
            .children(note.map(|said| line(said, "note")))
            .children(answer)
            .children(cards.map(|said| line(said, "cards").color(p.warn)))
            .children(usable(s).then(|| balance_line(s, p)));
        let (of, order) = (self.of, order.cloned().map(Rc::new));
        let picked = move |s: &mut AppState, place| pick(s, of, order.as_deref(), place);
        let close = move |s: &mut AppState| of(s).choosing = false;
        // Below or above a row of the queue there is not always the room for all of it.
        let side = if self.is_elsewhere { Side::Left } else { Side::Bottom };
        let is_here = || self.lacks_here(s).is_none() && !is_for_cloud(s, self.rules);
        let chosen = Some(self.place()).filter(|place| *place != Where::Here || is_here());
        Some(choose::menu(p, self.key, ("where", side), &rows, chosen, picked, close, footer))
    }

    fn set_place(&self, now: f64, place: Where, quote: Option<Quote>) {
        let place = if quote.is_some() { place } else { Where::Here };
        if offered(self.place(), &self.quote.borrow()) != offered(place, &quote) {
            self.action_at.set(now);
        }
        self.place.set(place);
        self.quote.replace(quote);
    }

    /// The button would send something else than the user can see.
    fn is_unseen(&self, frame: u64) -> bool {
        let offer = offered(self.place(), &self.quote.borrow()).map(|offer| (frame, offer));
        self.place() != Where::Here && offer != *self.drawn.borrow()
    }

    /// As after a frame that the user had time to read.
    #[cfg(all(test, not(feature = "appstore")))]
    pub fn demo_read(&mut self) {
        self.action_at.set(f64::NEG_INFINITY);
    }

    #[cfg(all(test, not(feature = "appstore")))]
    pub fn demo_undrawn(&mut self) {
        self.drawn.replace(None);
    }
}

/// The order, if the cloud may make it at all.
fn allowed<'a>(s: &AppState, order: Option<&'a Order>) -> Option<&'a Order> {
    order.filter(|order| may_make(s, &order.model))
}

fn offer(s: &AppState, order: &Order, place: Where) -> Option<Offer> {
    let offers = shown_offers(s, order.kind, &order.model, &order.parts);
    offers.into_iter().find(|offer| place == Where::Cloud { tier: offer.tier })
}

/// The place, or the nearest slower speed that the menu shows.
fn shown_place(s: &AppState, order: &Order, place: Where) -> Where {
    let Where::Cloud { tier } = place else { return place };
    let offers = shown_offers(s, order.kind, &order.model, &order.parts);
    offers.iter().rfind(|offer| offer.tier <= tier).map_or(place, |offer| Where::Cloud { tier: offer.tier })
}

/// The cloud makes it, or the prices are not known yet.
pub fn may_be_offered(s: &AppState, order: &Order) -> bool {
    s.cloud.prices.is_none() && may_make(s, &order.model)
        || !offers(s, order.kind, &order.model, &order.parts).is_empty()
}

fn refusal(s: &AppState, rules: Option<Rules>, order: Option<&Order>) -> Option<Lack> {
    match order {
        Some(order) => (rules?.refuses)(s, order).map(Lack::from),
        None if is_shown(s) => (rules?.lacks)(s),
        None => None,
    }
}

/// The bar has the chip: there is an order, or a reason why there is none.
fn has_place(s: &AppState, rules: Option<Rules>, order: Option<&Order>) -> bool {
    order.is_some() || refusal(s, rules, None).is_some()
}

/// Prices are of no use to an order that is refused or too large at any price.
fn wants_prices(s: &AppState, rules: Option<Rules>, order: Option<&Order>) -> bool {
    refusal(s, rules, order).is_none() && !order.is_some_and(|order| is_too_long(order.kind, &order.parts))
}

fn quote(s: &AppState, rules: Option<Rules>, order: &Order, place: Where) -> Option<Quote> {
    if refusal(s, rules, Some(order)).is_some() {
        return None;
    }
    let rev = s.cloud.prices.as_ref()?.rev;
    let has_no_card = has_no_card(s, &order.model);
    Some(Quote { order: order.clone(), credits: offer(s, order, place)?.credits, rev, has_no_card })
}

fn offered(place: Where, quote: &Option<Quote>) -> Option<Drawn> {
    let quote = quote.as_ref()?;
    Some(Drawn { place, order: quote.order.clone(), credits: quote.credits })
}

/// The window draws its next frame.
pub fn next_frame(s: &AppState) {
    s.cloud.frame.set(s.cloud.frame.get() + 1);
}

/// What the user chose in the menu.
pub fn pick(s: &mut AppState, of: Of, order: Option<&Order>, place: Where) {
    if let Some(kept) = of(s).rules.and_then(|rules| rules.kept) {
        (kept.picked)(s, place != Where::Here);
    }
    put(s, of, order, place);
}

fn put(s: &mut AppState, of: Of, order: Option<&Order>, place: Where) {
    let rules = of(s).rules;
    let order = allowed(s, order);
    let place = order.map_or(place, |order| shown_place(s, order, place));
    let quote = order.and_then(|order| quote(s, rules, order, place));
    let now = shell::clock_now(s);
    let chooser = of(s);
    chooser.set_place(now, place, quote);
    chooser.choosing = false;
}

/// Opens the menu and asks for the prices and the balance where they are of use.
pub fn open(s: &mut AppState, of: Of, order: Option<&Order>) {
    let rules = of(s).rules;
    let asks = wants_prices(s, rules, allowed(s, order));
    let chooser = of(s);
    (chooser.choosing, chooser.has_asked) = (true, asks);
    if asks {
        super::refresh(s);
    }
}

fn is_for_cloud(s: &AppState, rules: Option<Rules>) -> bool {
    usable(s) && rules.and_then(|rules| rules.kept).is_some_and(|kept| (kept.is_cloud)(s))
}

/// Why nothing is made while no speed of the cloud is chosen. `None` when this computer makes it.
fn said_here(s: &AppState, rules: Option<Rules>, is_for_cloud: bool, order: Option<&Order>) -> Option<String> {
    let has_cloud = order.is_some_and(|order| may_be_offered(s, order));
    if !is_for_cloud {
        return Some((rules?.not_here)(s)?.said(has_cloud));
    }
    let refused = refusal(s, rules, order).map(|lack| lack.said);
    let why = refused.or_else(|| order.and_then(|order| note(s, order.kind, &order.model, &order.parts)));
    why.or_else(|| Some(t(if has_cloud { "speak.model_send_or_choose" } else { "cloud.no_offer" })))
}

/// A place is chosen for one order, `None` where the screen's bar does not show it: with another the user chooses again.
/// A price that changed under the same order is left for [`Pressed::go`] to refuse. The menu stays only while the
/// screen `is_shown`. True when what the window shows changed.
pub fn follow(s: &mut AppState, of: Of, order: Option<&Order>, is_shown: bool) -> bool {
    let was = (of(s).place(), of(s).choosing);
    let is_cloud = was.0 != Where::Here;
    let rules = of(s).rules;
    let is_kept = is_shown && of(s).has_two_places() && is_for_cloud(s, rules);
    let is_left = rules.is_some_and(|rules| rules.kept.is_some()) && !is_for_cloud(s, rules);
    if !is_cloud && !was.1 && !is_kept || is_asking(s) {
        return false;
    }
    let order = allowed(s, order);
    of(s).choosing &= is_shown && has_place(s, rules, order);
    if of(s).choosing && !of(s).has_asked && wants_prices(s, rules, order) {
        of(s).has_asked = true;
        super::refresh(s);
    }
    if is_cloud {
        let place = order.map_or(was.0, |order| shown_place(s, order, was.0));
        let quote = order.and_then(|order| quote(s, rules, order, place));
        let is_out = order.is_some_and(|order| has_no_card(s, &order.model));
        let now = shell::clock_now(s);
        let chooser = of(s);
        let is_same = chooser.quote.borrow().as_ref().is_some_and(|quote| Some(&quote.order) == order);
        if !is_same || quote.is_none() || is_left {
            chooser.set_place(now, Where::Here, None);
        } else if place != was.0 {
            // The button takes the slower speed by itself: that tells the user nothing of the graphics cards.
            let was_told = chooser.quote.borrow().as_ref().is_some_and(|quote| quote.has_no_card);
            chooser.set_place(now, place, quote.map(|quote| Quote { has_no_card: was_told, ..quote }));
        }
        if chooser.choosing
            && is_out
            && let Some(quote) = chooser.quote.get_mut()
        {
            quote.has_no_card = true;
        }
        if !is_same && order.is_some() && is_shown && !is_kept && !is_left {
            says_once(s, Tone::Warning, t("cloud.order_changed"));
        }
    }
    if is_kept && of(s).place() == Where::Here {
        if matches!(s.cloud.pricing, Pricing::NotAsked) && order.is_some() && wants_prices(s, rules, order) {
            super::ask_prices(s);
        }
        let offers = order.map(|order| shown_offers(s, order.kind, &order.model, &order.parts)).unwrap_or_default();
        let place = best_offer(s, &offers).map(|offer| Where::Cloud { tier: offer.tier });
        if let Some((order, place)) = order.zip(place) {
            let (now, quote) = (shell::clock_now(s), quote(s, rules, order, place));
            of(s).set_place(now, place, quote);
        }
    }
    was != (of(s).place(), of(s).choosing)
}

/// `None` when the press came too soon after the button changed, or was meant for the bar of the other kind: it does
/// nothing. The screen's own refusals go between this and [`Pressed::go`].
pub fn pressed(s: &mut AppState, of: Of, is_making: bool) -> Option<Pressed> {
    let (at, rules) = (s.shell.now, of(s).rules);
    let is_for_cloud = is_for_cloud(s, rules);
    let pressed = |s: &AppState, place: Where, shown: Option<Quote>, drawn: Option<Order>| {
        let consent = shown.as_ref().and_then(|quote| s.settings.agreed_to(quote.order.kind));
        let drawn = drawn.or_else(|| Some(shown.as_ref()?.order.clone()));
        Pressed { of, at, place, is_for_cloud, shown, drawn, consent, has_waited: false, is_reworded: false }
    };
    let key = of(s).key;
    if let Some(seen) = &s.cloud.answering {
        return (seen.key == key).then(|| pressed(s, seen.place, Some(seen.quote.clone()), None));
    }
    let frame = s.cloud.frame.get();
    let chooser = of(s);
    if chooser.was_making.get() != is_making && (chooser.place() != Where::Here || chooser.had_chip.get()) {
        return None;
    }
    let (is_unseen, action_at) = (chooser.is_unseen(frame), chooser.action_at.get());
    let (place, shown) = (chooser.place(), chooser.quote.borrow().clone().filter(|_| !is_unseen));
    let drawn = chooser.drawn.borrow().as_ref().map(|(_, drawn)| drawn.order.clone());
    (is_unseen || !choose::is_too_soon(s, action_at)).then(|| pressed(s, place, shown, drawn))
}

impl Pressed {
    pub fn is_for_cloud(&self) -> bool {
        self.place != Where::Here
    }

    /// The same press, in the handler that its wait for Normox ended in.
    pub fn after_wait(self, s: &AppState, is_reworded: bool) -> Pressed {
        Pressed { at: s.shell.now, has_waited: true, is_reworded: self.is_reworded || is_reworded, ..self }
    }

    /// Credits are spent only for what the button showed at the press, or what the consent named, and only while
    /// nothing covers it.
    pub fn go(self, s: &mut AppState, order: Option<&Order>) -> Press {
        let (of, place) = (self.of, self.place);
        if refuses_here(s, &self, order) {
            return Press::Refused;
        }
        if place == Where::Here {
            return Press::Here;
        }
        if !shell::overlays(s, Palette::new()).is_empty() {
            if !self.has_waited {
                return Press::Covered;
            }
            shell::toast(s, Tone::Warning, self.changed(order));
            return Press::Refused;
        }
        let order = allowed(s, order);
        if order.is_some_and(|order| is_too_long(order.kind, &order.parts)) {
            return refuse(s, of, order, t("cloud.too_large"));
        }
        let rules = of(s).rules;
        if let Some(why) = refusal(s, rules, order) {
            return refuse(s, of, order, why.said);
        }
        if self.shown.as_ref().is_some_and(|shown| Some(&shown.order) == order && shown.has_lost_card(s)) {
            return refuse(s, of, order, t("cloud.no_card_now"));
        }
        let is_chosen = of(s).place() == place;
        let shown = self.shown.as_ref().filter(|_| is_chosen);
        let quote = order.and_then(|order| quote(s, rules, order, place)).filter(|_| self.at == s.shell.now);
        let quote = shown.filter(|shown| quote.is_some_and(|quote| quote.is_same_price(shown))).cloned();
        let Some((quote, offer)) = quote.and_then(|quote| offer(s, &quote.order, place).map(|offer| (quote, offer)))
        else {
            let why = self.changed(order);
            return refuse(s, of, order, why);
        };
        if let Some(why) = cannot_pay(s, &offer) {
            return refuse(s, of, order, why);
        }
        let seen = Seen { key: of(s).key, of, place, quote: quote.clone() };
        if !agreed(s, quote.order.kind, quote.credits, move |s| confirm(s, seen)) {
            return Press::Asked;
        }
        let Some(consent) = self.consent.filter(|_| s.settings.agreed_to(quote.order.kind) == self.consent) else {
            return refuse(s, of, order, t("cloud.price_changed"));
        };
        Press::Cloud(Go { of, place, quote, offer, consent, at: self.at })
    }

    /// Why what the button showed is not sent.
    fn changed(&self, order: Option<&Order>) -> String {
        let is_other = self.drawn.as_ref().is_some_and(|drawn| Some(drawn) != order);
        match (is_other, self.is_reworded) {
            (true, true) => t("cloud.text_reworded"),
            (true, false) => t("cloud.order_changed"),
            (false, _) => t("cloud.price_changed"),
        }
    }
}

/// Tells the user why this computer does not make what the press is for, and shows the other places.
pub fn refuses_here(s: &mut AppState, pressed: &Pressed, order: Option<&Order>) -> bool {
    if pressed.is_for_cloud() {
        return false;
    }
    let (of, order) = (pressed.of, allowed(s, order));
    let rules = of(s).rules;
    let Some(why) = said_here(s, rules, pressed.is_for_cloud, order) else { return false };
    let _ = refuse(s, of, order, why);
    true
}

/// The consent's Yes: a press on the button of the chooser that asked.
fn confirm(s: &mut AppState, seen: Seen) {
    let press = (seen.of)(s).press;
    s.cloud.answering = Some(seen);
    press(s);
    s.cloud.answering = None;
}

impl Go {
    /// Nothing that the user saw or agreed to has changed since the press.
    fn holds(&self, s: &mut AppState) -> bool {
        let order = &self.quote.order;
        let rules = (self.of)(s).rules;
        let is_shown = quote(s, rules, order, self.place).is_some_and(|quote| quote.is_same_price(&self.quote))
            && (self.of)(s).place() == self.place
            && !self.quote.has_lost_card(s);
        let consent = s.cloud.prices.as_ref().map(|prices| prices.consent);
        is_shown && self.at == s.shell.now && consent == Some(self.consent)
    }
}

/// It may have been said already, while a press waited.
pub fn says_once(s: &mut AppState, tone: Tone, why: String) {
    if s.shell.toasts.last().is_none_or(|last| last.text != why) {
        shell::toast(s, tone, why);
    }
}

fn refuse(s: &mut AppState, of: Of, order: Option<&Order>, why: String) -> Press {
    put(s, of, order, Where::Here);
    says_once(s, Tone::Warning, why);
    open(s, of, order);
    let rules = of(s).rules;
    of(s).choosing = has_place(s, rules, order);
    Press::Refused
}

/// The user has to choose again, and is told why.
pub fn again(s: &mut AppState, of: Of, order: Option<&Order>, why: String) {
    let _ = refuse(s, of, order, why);
}

/// Adds the cloud item. Refuses when anything the user saw has changed since the press. A draft of something else than
/// the order is not sent. The id of the new item.
pub fn send(s: &mut AppState, go: Go, new: queue::New, draft: pack::Draft) -> Option<u64> {
    let id = hand_over(s, go, draft, |s, draft, offer| add(s, new, draft, offer))?;
    if let Some(known) = run::known(s, id) {
        known.is_silent = true;
    }
    Some(id)
}

/// [`send`] for what is left of the ended book `id`: it is the same item again.
pub fn send_rest(s: &mut AppState, go: Go, id: u64, draft: pack::Draft) {
    let _ = hand_over(s, go, draft, |s, draft, offer| add_rest(s, id, draft, offer));
}

/// [`send`] for the row `id` of this computer, which is no other row then.
pub fn send_row(s: &mut AppState, go: Go, id: u64, draft: pack::Draft) {
    let _ = hand_over(s, go, draft, |s, draft, offer| add_row(s, id, draft, offer));
}

fn hand_over(
    s: &mut AppState,
    go: Go,
    draft: pack::Draft,
    add: impl FnOnce(&mut AppState, pack::Draft, &Offer) -> Option<u64>,
) -> Option<u64> {
    let order = &go.quote.order;
    let rules = (go.of)(s).rules;
    if let Some(why) = refusal(s, rules, Some(order)) {
        let _ = refuse(s, go.of, allowed(s, Some(order)), why.said);
        return None;
    }
    if !go.holds(s) {
        let _ = refuse(s, go.of, allowed(s, Some(order)), t("cloud.price_changed"));
        return None;
    }
    if let Some(why) = cannot_pay(s, &go.offer) {
        let _ = refuse(s, go.of, allowed(s, Some(order)), why);
        return None;
    }
    let is_ordered = Order::new(order.kind, &draft, draft.parts.clone()).as_ref() == Some(order);
    let added = if is_ordered { add(s, draft, &go.offer) } else { None };
    put(s, go.of, None, Where::Here);
    if added.is_none() {
        shell::toast(s, Tone::Danger, t("cloud.failed"));
    }
    added
}

#[cfg(all(test, not(feature = "appstore")))]
pub(in crate::ui) mod tests;
