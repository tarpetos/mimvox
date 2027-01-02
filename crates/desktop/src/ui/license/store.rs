//! Commercial mode of the App Store build: Apple's purchase opens it, alone and without our server, which only gives
//! the purchase a license number. A license from elsewhere works here too, after signing in with a mailed code.

use super::*;
use crate::engine::path::FullPath;
use mimvox_license::{APP_STORE_NUMBER, NoNumber, SignIn};
use mimvox_storekit::{AppStore, Bought, Entitlement, Restored, Shop};
use rune::TextEdit;
use std::sync::Arc;
use std::time::Duration;

/// How long the start waits for Apple's answer before the engine starts in Personal mode.
const FIRST_ANSWER: Duration = Duration::from_secs(5);
const FILE: &str = "purchase.json";

/// The license that the server made for one purchase.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct Kept {
    original_id: String,
    license: License,
    text: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Held {
    original_id: String,
    transaction: String,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
enum Price {
    #[default]
    Unknown,
    Asked,
    Is(String),
    NoProduct,
}

#[derive(Default)]
pub(super) struct Purchase {
    shop: Option<Arc<dyn Shop>>,
    watched: bool,
    /// Apple answered, or took too long.
    known: bool,
    /// What the receipt of a website license said, while the start waits for Apple.
    waiting: Option<Option<State>>,
    held: Option<Held>,
    /// The purchase is gone; it counts until what runs has ended.
    ending: bool,
    own: Option<Kept>,
    /// Its number waits for the end of what runs.
    next: Option<Kept>,
    /// The website license that was in use when Apple answered late goes on until `next` is there.
    beside: bool,
    /// Apple was late, and Commercial mode ended for want of a license: a purchase brings it back.
    hoped: bool,
    test: bool,
    asking: bool,
    shopping: bool,
    price: Price,
    email: TextEdit,
    code: TextEdit,
    code_sent: bool,
}

impl Purchase {
    pub(super) fn new(scripted: bool) -> Self {
        let shop = (!scripted).then(|| Arc::new(AppStore) as Arc<dyn Shop>);
        Purchase { shop, ..Default::default() }
    }

    /// The numbers are kept in the data folder, the purchase is not.
    pub(super) fn in_another_folder(self) -> Self {
        Purchase { own: None, next: None, waiting: None, asking: false, ..self }
    }
}

fn path(link: &Link) -> std::io::Result<FullPath> {
    Ok(FullPath::full(&link.data).map_err(std::io::Error::other)?.join("licence").join(FILE))
}

/// The stored number, if our key signed it.
pub(super) fn kept(link: &Link) -> Option<Kept> {
    let stored: serde_json::Value = serde_json::from_str(&path(link).ok()?.read_to_string().ok()?).ok()?;
    let text = stored["licence"].as_str()?.to_owned();
    let license = mimvox_license::open::<License>(&text, &link.keys).ok()?;
    Some(Kept { original_id: stored["original_id"].as_str()?.to_owned(), license, text })
}

fn keep(link: &Link, kept: &Kept) -> std::io::Result<()> {
    let path = path(link)?;
    if let Some(parent) = path.parent() {
        parent.create_dir_all()?;
    }
    path.write_whole(serde_json::json!({ "original_id": kept.original_id, "licence": kept.text }).to_string())
}

pub(super) fn read(s: &mut AppState, kept: Option<Kept>) {
    let p = &mut s.license.purchase;
    p.own = kept.filter(|k| p.held.as_ref().is_none_or(|held| held.original_id == k.original_id));
}

pub(super) fn watch(s: &mut AppState) {
    let p = &mut s.license.purchase;
    let Some(shop) = p.shop.clone().filter(|_| !p.watched && s.license.available) else { return };
    p.watched = true;
    shop.watch(Box::new(|owns| events::post(move |s| changed(s, owns))));
    std::thread::spawn(|| {
        std::thread::sleep(FIRST_ANSWER);
        events::post_if(answers_late);
    });
}

fn answers_late(s: &mut AppState) -> bool {
    let late = !s.license.purchase.known;
    if late {
        eprintln!("mimvox: the App Store has not said what was bought");
        let wanted = awaited(s);
        go_on(s);
        s.license.purchase.hoped = wanted && !commercial(s);
    }
    late
}

fn go_on(s: &mut AppState) {
    s.license.purchase.known = true;
    if let Some(state) = s.license.purchase.waiting.take() {
        restore(s, state);
    }
}

/// True when the start has to wait for Apple's answer first.
pub(super) fn delays(s: &mut AppState, state: Option<State>) -> bool {
    let p = &mut s.license.purchase;
    let waits = p.shop.is_some() && !p.known;
    p.waiting = waits.then_some(state);
    waits
}

pub(super) fn awaited(s: &AppState) -> bool {
    s.license.purchase.waiting.is_some()
}

/// The number that works with the purchase now: its own, or the one all purchases share.
pub(super) fn held(s: &AppState) -> Option<u32> {
    s.license.purchase.held.as_ref().map(|_| own_number(s).unwrap_or(APP_STORE_NUMBER))
}

/// [`held`], unless a website license is still in use beside it.
pub(super) fn in_use(s: &AppState) -> Option<u32> {
    held(s).filter(|_| !s.license.purchase.beside)
}

/// The purchase alone counts from now on.
pub(super) fn stands_alone(s: &mut AppState) {
    s.license.purchase.beside = false;
}

/// The user chose Personal mode.
pub(super) fn unhoped(s: &mut AppState) {
    s.license.purchase.hoped = false;
}

pub(super) fn own_number(s: &AppState) -> Option<u32> {
    let p = &s.license.purchase;
    p.own.as_ref().filter(|_| p.held.is_some()).map(|own| own.license.number)
}

fn changed(s: &mut AppState, owns: Entitlement) {
    let first = !s.license.purchase.known;
    match owns {
        Entitlement::Owned { original_id, transaction } => own(s, Held { original_id, transaction }),
        Entitlement::Revoked if s.license.purchase.held.is_some() => {
            s.license.purchase.ending = true;
            if commercial(s) {
                s.license.lost = Some(Notice::Revoked);
            } else {
                ends(s);
            }
        }
        Entitlement::Revoked if first && !s.license.active && awaited(s) => {
            s.license.purchase.waiting = Some(Some(State::Revoked));
        }
        // Apple names a refund; a purchase that is only not listed may be too new for the list.
        Entitlement::NotOwned | Entitlement::Revoked => {}
    }
    go_on(s);
}

fn own(s: &mut AppState, held: Held) {
    let p = &mut s.license.purchase;
    let same = |kept: &Kept| kept.original_id == held.original_id;
    let (own, next) = (p.own.take().filter(same), p.next.take().filter(same));
    let gained = p.held.is_none();
    if std::mem::take(&mut p.ending) {
        s.license.lost = None;
    }
    let p = &mut s.license.purchase;
    (p.own, p.next, p.held) = (own, next, Some(held));
    if !gained || awaited(s) {
        return;
    }
    s.license.said = None;
    if commercial(s) {
        // The engine runs, or starts, under the website license: the purchase's number replaces it in `arrive`.
        let p = &mut s.license.purchase;
        (p.next, p.beside) = (p.own.take(), true);
        ask(s);
    } else if s.license.wished || s.license.purchase.hoped {
        (s.license.wished, s.license.purchase.hoped) = (true, false);
        s.license.notice = None;
        enter(s);
    } else if matches!(s.license.dialog, Some(Dialog::Buy | Dialog::SignIn)) {
        ask(s);
        enter(s);
    }
}

/// Lets go of a purchase that is gone. True when it was the one in use.
pub(super) fn ends(s: &mut AppState) -> bool {
    let p = &mut s.license.purchase;
    let ended = std::mem::take(&mut p.ending);
    if ended {
        (p.held, p.own, p.next, p.test, p.beside) = (None, None, None, false, false);
    }
    ended
}

/// Asks our server for the purchase's own number, beside everything else: no answer changes what may be used.
pub(super) fn ask(s: &mut AppState) -> bool {
    let Some(Held { original_id, transaction }) = s.license.purchase.held.clone() else { return false };
    let Some(link) = link(s).filter(|_| !s.license.purchase.asking) else { return true };
    let p = &mut s.license.purchase;
    p.asking = true;
    let known = p.next.as_ref().or(p.own.as_ref()).cloned();
    std::thread::spawn(move || {
        let got = fetch(&link, &original_id, &transaction, known.as_ref());
        link.post(move |s| numbered(s, &original_id, got));
    });
    true
}

fn fetch(link: &Link, original_id: &str, transaction: &str, known: Option<&Kept>) -> Result<Kept, NoNumber> {
    let text = known.map(|k| k.text.as_str());
    let (license, text) = mimvox_license::apple_number(&link.keys, &link.server, transaction, text)?;
    let got = Kept { original_id: original_id.to_owned(), license, text };
    if known != Some(&got)
        && let Err(e) = keep(link, &got)
    {
        eprintln!("mimvox: the license number was not saved: {e}");
    }
    Ok(got)
}

fn numbered(s: &mut AppState, original_id: &str, got: Result<Kept, NoNumber>) {
    let p = &mut s.license.purchase;
    p.asking = false;
    if p.held.as_ref().is_none_or(|held| held.original_id != original_id) {
        return;
    }
    p.test = got == Err(NoNumber::TestPurchase);
    match got {
        Ok(got) => p.next = Some(got).filter(|got| p.own.as_ref() != Some(got)),
        Err(why) => eprintln!("mimvox: the purchase has no number of its own yet: {why:?}"),
    }
}

pub(super) fn has_next(s: &AppState) -> bool {
    s.license.purchase.next.is_some()
}

/// Commercial mode goes on under the purchase's own number; the engine is started again for it.
pub(super) fn arrive(s: &mut AppState) {
    let Some(next) = s.license.purchase.next.take() else { return };
    s.license.purchase.own = Some(next);
    stands_alone(s);
    if commercial(s) {
        shell::engine_follows_mode(s);
    }
}

/// The dialog that sells the license is open: only now is Apple asked for the price.
pub(super) fn offered(s: &mut AppState) {
    let p = &mut s.license.purchase;
    if matches!(p.price, Price::Asked | Price::Is(_)) {
        return;
    }
    let Some(shop) = p.shop.clone() else { return };
    p.price = Price::Asked;
    shop.price(Box::new(|price| events::post(move |s| priced(s, price))));
}

fn priced(s: &mut AppState, price: Result<String, String>) {
    s.license.purchase.price = price.map_or_else(
        |why| {
            eprintln!("mimvox: no price from the App Store: {why}");
            Price::NoProduct
        },
        Price::Is,
    );
}

pub(super) fn shopping(s: &AppState) -> bool {
    s.license.purchase.shopping
}

fn busy(s: &AppState) -> bool {
    s.license.checking || shopping(s)
}

fn buy(s: &mut AppState) {
    let Some(shop) = s.license.purchase.shop.clone().filter(|_| !busy(s)) else { return };
    (s.license.purchase.shopping, s.license.said) = (true, None);
    shop.buy(Box::new(|bought| events::post(move |s| answered_buy(s, bought))));
}

fn answered_buy(s: &mut AppState, bought: Bought) {
    s.license.purchase.shopping = false;
    match bought {
        Bought::Done => {
            if !ask(s) {
                s.license.said = Some(Said::key("license.pending"));
            }
        }
        Bought::Canceled => {}
        Bought::Pending => s.license.said = Some(Said::key("license.pending")),
        Bought::Failed(why) => {
            eprintln!("mimvox: the purchase failed: {why}");
            s.license.said = Some(Said::key("license.buy_failed"));
        }
    }
}

fn restore_purchase(s: &mut AppState) {
    let Some(shop) = s.license.purchase.shop.clone().filter(|_| !busy(s)) else { return };
    (s.license.purchase.shopping, s.license.said) = (true, None);
    shop.restore(Box::new(|restored| events::post(move |s| answered_restore(s, restored))));
}

fn answered_restore(s: &mut AppState, restored: Restored) {
    s.license.purchase.shopping = false;
    match restored {
        Restored::Done if s.license.purchase.held.is_some() => {
            ask(s);
        }
        Restored::Done => s.license.said = Some(Said::key("license.nothing_restored")),
        Restored::Canceled => {}
        Restored::Failed(why) => {
            eprintln!("mimvox: the purchases were not restored: {why}");
            s.license.said = Some(Said::key("license.buy_failed"));
        }
    }
}

fn open_sign_in(s: &mut AppState) {
    closed(s);
    s.license.said = None;
    s.license.purchase.email.focused = true;
    s.license.dialog = Some(Dialog::SignIn);
}

/// The address is not kept.
pub(super) fn closed(s: &mut AppState) {
    let p = &mut s.license.purchase;
    (p.email, p.code, p.code_sent) = (TextEdit::default(), TextEdit::default(), false);
}

fn email(s: &AppState) -> Option<String> {
    let email = s.license.purchase.email.text.trim();
    email.split_once('@').filter(|(name, host)| !name.is_empty() && host.contains('.')).map(|_| email.to_owned())
}

fn code(s: &AppState) -> Option<String> {
    let code: String = s.license.purchase.code.text.chars().filter(|c| !c.is_whitespace()).collect();
    (code.len() == 6 && code.bytes().all(|b| b.is_ascii_digit())).then_some(code)
}

fn send_code(s: &mut AppState) {
    let (false, Some(link), Some(email)) = (busy(s), link(s), email(s)) else { return };
    (s.license.checking, s.license.said) = (true, None);
    std::thread::spawn(move || {
        let sent = mimvox_license::request_code(&link.server, &email);
        link.post(move |s| code_sent(s, sent));
    });
}

fn code_sent(s: &mut AppState, sent: Result<(), String>) {
    s.license.checking = false;
    match sent {
        Ok(()) => {
            let p = &mut s.license.purchase;
            (p.code_sent, p.email.focused, p.code.focused) = (true, false, true);
        }
        Err(why) => {
            eprintln!("mimvox: no code was asked for: {why}");
            s.license.said = Some(Said::key("license.no_server"));
        }
    }
}

fn sign_in(s: &mut AppState) {
    let (false, Some(link), Some(email), Some(code)) = (busy(s), link(s), email(s), code(s)) else { return };
    (s.license.checking, s.license.said) = (true, None);
    std::thread::spawn(move || {
        let result = signed_in_as(&link, &email, &code);
        link.post(move |s| signed_in(s, result));
    });
}

/// `Err` when the code is wrong.
fn signed_in_as(link: &Link, email: &str, code: &str) -> Result<(Option<License>, Outcome), ()> {
    let texts = match mimvox_license::enter_code(&link.server, email, code) {
        SignIn::Licenses(texts) => texts,
        SignIn::WrongCode => return Err(()),
        SignIn::Unreachable(why) => return Ok((None, Outcome::Unreachable(why))),
    };
    let _one = WORK.lock().unwrap_or_else(|e| e.into_inner());
    let outcome = mimvox_license::take_free(&link.store(), &link.keys, &link.server, &texts);
    Ok((link.store().license(&link.keys), outcome))
}

fn signed_in(s: &mut AppState, result: Result<(Option<License>, Outcome), ()>) {
    s.license.checking = false;
    let Ok((license, outcome)) = result else {
        s.license.said = Some(Said::key("license.wrong_code"));
        return;
    };
    s.license.said = match outcome {
        Outcome::Active | Outcome::Moved => {
            s.license.license = license;
            s.license.active = outcome == Outcome::Active;
            s.license.notice = None;
            let open = s.license.dialog == Some(Dialog::SignIn);
            closed(s);
            if open && usable(s) {
                enter(s);
            } else if open {
                s.license.dialog = Some(Dialog::Move);
            }
            None
        }
        Outcome::Revoked => Some(Said::key("license.revoked")),
        Outcome::NotAccepted => Some(Said::key("license.not_accepted")),
        Outcome::Unreachable(why) => {
            eprintln!("mimvox: the license was not checked: {why}");
            Some(Said::key("license.no_server"))
        }
    };
}

fn save_file(s: &mut AppState) {
    let Some(own) = s.license.purchase.own.clone().filter(|_| !s.shell.scripted()) else { return };
    std::thread::spawn(move || {
        let chosen = rfd::FileDialog::new()
            .set_title(t("license.save_file"))
            .set_file_name(mimvox_license::file_name(own.license.number))
            .add_filter(t("license.file_kind"), &[mimvox_license::EXTENSION])
            .save_file();
        let Some(chosen) = chosen else { return };
        if let Err(said) = write_file(chosen, &own.text) {
            events::post(move |s| shell::toast(s, Tone::Danger, said));
        }
    });
}

/// Straight into the file that the user named: the sandbox allows no other beside it.
fn write_file(chosen: PathBuf, text: &str) -> Result<(), String> {
    let file = FullPath::save_file(chosen).map_err(|e| errors::logged(&errors::cannot_save(&e), e))?;
    file.write(text).map_err(|e| errors::logged(&t("formats.not_saved"), e))
}

fn restore_button(s: &AppState, p: Palette, key: &str) -> El {
    Button::new(t("license.restore")).key(key).disabled(busy(s)).on_press(restore_purchase).build(p)
}

/// Only Apple names the price.
pub(super) fn buy_button(s: &AppState, p: Palette) -> Option<El> {
    let button = match &s.license.purchase.price {
        Price::Is(price) => Button::new(tf("license.buy_for", &[("price", price)])).disabled(busy(s)).on_press(buy),
        Price::NoProduct => Button::new(t("setup.try_again")).disabled(busy(s)).on_press(offered),
        Price::Unknown | Price::Asked => Button::new(t("license.buy")).disabled(true),
    };
    Some(button.primary().key("license-buy").build(p))
}

pub(super) fn other_ways(s: &AppState, p: Palette) -> Option<El> {
    let have = Button::new(t("license.have_one")).key("license-have-one").disabled(busy(s)).on_press(open_sign_in);
    Some(row().w_full().gap(8.0).child(have.build(p)).child(restore_button(s, p, "license-restore")))
}

/// Why the dialog has no price to show.
pub(super) fn no_product(s: &AppState) -> Option<String> {
    (s.license.purchase.price == Price::NoProduct).then(|| t("license.no_product"))
}

/// Settings sells nothing by itself: the way to the dialog, and what was bought before.
pub(super) fn section_buttons(s: &AppState, p: Palette) -> Vec<El> {
    let on = Button::new(t("license.turn_on")).key("license-section-on").disabled(busy(s) || waits(s).is_some());
    let on = on.on_press(|s| {
        s.settings.open = false;
        choose(s, true);
    });
    vec![on.build(p), restore_button(s, p, "license-section-restore")]
}

pub(super) fn sign_in_form(s: &AppState, p: Palette) -> El {
    let q = &s.license.purchase;
    let field = |name: String, key: &str, input: El| {
        col()
            .key(key)
            .w_full()
            .gap(6.0)
            .child(text(name.clone()).font(ty::LABEL).color(p.text_dim))
            .child(row().w_full().role("group").label(name).child(input))
    };
    let email = kit::submit_field(&p, &q.email, "", |s| &mut s.license.purchase.email, send_code);
    let code = kit::submit_field(&p, &q.code, "", |s| &mut s.license.purchase.code, sign_in);
    col()
        .w_full()
        .gap(12.0)
        .child(text(t("license.sign_in_text")).font(ty::BODY).color(p.text_dim).wrap())
        .child(field(t("license.email"), "license-email", email))
        .children(q.code_sent.then(|| field(t("license.code"), "license-code", code)))
}

pub(super) fn sign_in_button(s: &AppState, p: Palette) -> El {
    let button = if s.license.purchase.code_sent {
        Button::new(t("license.sign_in")).disabled(busy(s) || code(s).is_none()).on_press(sign_in)
    } else {
        Button::new(t("license.send_code")).disabled(busy(s) || email(s).is_none()).on_press(send_code)
    };
    button.primary().key("license-sign-in").build(p)
}

pub(super) fn summary(s: &AppState) -> Option<String> {
    held(s).map(|_| match own_number(s) {
        Some(number) => format!("{} · {}", mimvox_license::label(number), t("license.app_store")),
        None => t("license.app_store"),
    })
}

/// What Settings says about a purchase.
pub(super) fn section(s: &AppState, p: Palette) -> Option<El> {
    held(s)?;
    let own = own_number(s);
    let caption = |said: String| text(said).font(ty::CAPTION).color(p.text_dim).wrap();
    let number = match own {
        Some(number) => mimvox_license::label(number),
        None if s.license.purchase.test => t("license.test_purchase"),
        None => t("license.number_later"),
    };
    let save = Button::new(t("license.save_file")).icon(&icons::FILE).key("license-save-file");
    let save = save.disabled(own.is_none()).on_press(save_file).build(p);
    let save = if own.is_none() { save.help(t("license.save_file_wait")) } else { save };
    let sign_out = s.license.license.is_some().then(|| {
        let busy = busy(s) || waits(s).is_some();
        Button::new(t("license.remove")).key("license-remove").disabled(busy).on_press(remove).build(p)
    });
    Some(
        col()
            .key("license-purchase")
            .w_full()
            .gap(12.0)
            .child(text(t("license.app_store")).font(ty::LABEL).color(p.text))
            .child(text(number).key("license-own-number").font(ty::LABEL).color(p.text).wrap())
            .children(own.is_some().then(|| caption(t("license.mark_note"))))
            .child(row().gap(8.0).child(save).children(sign_out))
            .child(caption(t("license.save_file_text")))
            .children(own.is_none().then(|| caption(t("license.save_file_wait"))))
            .children(progress(s, p)),
    )
}

fn scene_buy(s: &mut AppState) {
    scene_dialog_buy(s);
    s.license.purchase.price = Price::Is("$29.99".into());
}

fn scene_no_product(s: &mut AppState) {
    scene_dialog_buy(s);
    s.license.purchase.price = Price::NoProduct;
}

fn scene_sign_in(s: &mut AppState) {
    scene_dialog_buy(s);
    open_sign_in(s);
}

fn scene_code(s: &mut AppState) {
    scene_sign_in(s);
    s.license.purchase.email = TextEdit::new("ada@example.com");
    s.license.purchase.code_sent = true;
    s.license.said = Some(Said::key("license.wrong_code"));
}

fn scene_bought(s: &mut AppState) {
    settings::scene_license(s);
    demo(s, true, true);
    s.license.license = None;
    s.license.purchase.held = Some(Held { original_id: String::new(), transaction: String::new() });
}

fn scene_bought_number(s: &mut AppState) {
    scene_bought(s);
    let license = License {
        v: 1,
        id: "demo".into(),
        number: 427193,
        name: "App Store buyer".into(),
        issued: "2026-12-19".into(),
    };
    s.license.purchase.own = Some(Kept { original_id: String::new(), license, text: String::new() });
}

pub const SCENES: &[super::super::Scene] = &[
    ("store-license-buy", scene_buy),
    ("store-license-no-product", scene_no_product),
    ("store-license-sign-in", scene_sign_in),
    ("store-license-code", scene_code),
    ("store-license-bought", scene_bought),
    ("store-license-bought-number", scene_bought_number),
];

#[cfg(test)]
mod tests {
    use super::super::super::speak;
    use super::*;
    use mimvox_license::{Receipt, SigningKey, seal};
    use mimvox_storekit::{Changed, Then};
    use std::io::{Read, Write};

    const SHARED: Mode = Mode::Commercial { number: APP_STORE_NUMBER };
    const ID: &str = "2000000123456789";

    /// Counts what it is asked; the tests answer themselves.
    #[derive(Default)]
    struct Fake(Mutex<Vec<&'static str>>);

    impl Fake {
        fn asked(&self) -> Vec<&'static str> {
            std::mem::take(&mut self.0.lock().unwrap())
        }
    }

    impl Shop for Fake {
        fn watch(&self, _: Changed) {
            self.0.lock().unwrap().push("watch");
        }
        fn price(&self, _: Then<Result<String, String>>) {
            self.0.lock().unwrap().push("price");
        }
        fn buy(&self, _: Then<Bought>) {
            self.0.lock().unwrap().push("buy");
        }
        fn restore(&self, _: Then<Restored>) {
            self.0.lock().unwrap().push("restore");
        }
    }

    struct Disk {
        dir: PathBuf,
        key: SigningKey,
        link: Link,
        shop: Arc<Fake>,
    }

    impl Drop for Disk {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    fn license(id: &str, number: u32) -> License {
        License { v: 1, id: id.into(), number, name: "App Store buyer".into(), issued: "2026-12-19".into() }
    }

    impl Disk {
        fn new(name: &str) -> Disk {
            let dir = std::env::temp_dir().join(format!("mimvox-purchase-{name}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(&dir).unwrap();
            let key = SigningKey::from_bytes(&[7; 32]);
            let link = Link {
                data: dir.join("data"),
                config: dir.join("config"),
                keys: vec![key.verifying_key()],
                server: "http://127.0.0.1:9".into(),
            };
            Disk { dir, key, link, shop: Arc::default() }
        }

        fn app(&self) -> AppState {
            let mut s = AppState::default();
            speak::scene_models(&mut s);
            s.shell.components = Some(setuprun::COMPONENTS.iter().map(|c| c.id.to_owned()).collect());
            let l = &mut s.license;
            (l.available, l.config, l.keys) = (true, Some(self.link.config.clone()), self.link.keys.clone());
            (l.server, l.read) = (self.link.server.clone(), Some(self.link.data.clone()));
            l.purchase.shop = Some(self.shop.clone());
            s.shell.data_dir = FullPath::full(&self.link.data).unwrap();
            s
        }

        /// The folder is read, Apple has not answered yet.
        fn started(&self) -> AppState {
            let mut s = self.app();
            s.license.rules_seen = true;
            started(&mut s, stored(&self.link));
            s
        }

        fn sealed(&self, id: &str, number: u32) -> String {
            seal(&license(id, number), &self.key)
        }

        fn number(&self, number: u32) -> Kept {
            let id = format!("apple-{number}");
            Kept { original_id: ID.into(), license: license(&id, number), text: self.sealed(&id, number) }
        }

        fn wished(self) -> Disk {
            self.link.store().set_commercial(true).unwrap();
            self
        }

        /// A website license, active here.
        fn website(self, state: State) -> Disk {
            let store = self.link.store();
            let device = store.device().unwrap();
            let receipt = Receipt { v: 1, license: "web".into(), device, state, at: "now".into() };
            store.replace(&self.sealed("web", 427193), &seal(&receipt, &self.key)).unwrap();
            self
        }
    }

    fn owned(id: &str) -> Entitlement {
        Entitlement::Owned { original_id: id.into(), transaction: format!("jws of {id}") }
    }

    #[test]
    fn a_purchase_goes_through_the_rules_to_commercial_mode() {
        let disk = Disk::new("buy");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::Buy), Mode::Personal));
        priced(&mut s, Ok("$29.99".into()));
        buy(&mut s);
        buy(&mut s);
        assert_eq!(disk.shop.asked(), ["price", "buy"], "once");
        changed(&mut s, owned(ID));
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::First), Mode::Personal));
        answered_buy(&mut s, Bought::Done);
        accept_rules(&mut s);
        assert_eq!((s.license.dialog, mode(&s)), (None, SHARED));
        assert!(s.license.said.is_none() && s.shell.toasts.is_empty());
    }

    #[test]
    fn a_canceled_purchase_changes_nothing_and_says_nothing() {
        let disk = Disk::new("cancel");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        buy(&mut s);
        answered_buy(&mut s, Bought::Canceled);
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::Buy), Mode::Personal));
        assert!(s.license.said.is_none() && !shopping(&s));
    }

    #[test]
    fn a_purchase_that_waits_for_approval_says_so_and_arrives_later() {
        let disk = Disk::new("pending");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        buy(&mut s);
        answered_buy(&mut s, Bought::Pending);
        assert_eq!(s.license.said, Some(Said::key("license.pending")));
        close(&mut s);
        changed(&mut s, owned(ID));
        assert_eq!((s.license.dialog, mode(&s)), (None, Mode::Personal), "nobody is switched unasked");
        choose(&mut s, true);
        accept_rules(&mut s);
        assert_eq!(mode(&s), SHARED);
    }

    #[test]
    fn commercial_mode_is_there_after_a_start_without_the_internet() {
        let disk = Disk::new("offline").wished();
        let mut s = disk.started();
        assert!(reading(&s), "the engine waits for Apple's answer, or it would start twice");
        changed(&mut s, owned(ID));
        assert!(!reading(&s));
        assert_eq!((mode(&s), &s.license.notice), (SHARED, &None));

        let mut s = disk.app();
        changed(&mut s, owned(ID));
        started(&mut s, stored(&disk.link));
        assert_eq!((mode(&s), reading(&s)), (SHARED, false), "in the other order too");
    }

    #[test]
    fn the_start_goes_on_when_apple_does_not_answer() {
        let disk = Disk::new("late").wished();
        let mut s = disk.started();
        assert!(answers_late(&mut s));
        assert_eq!((mode(&s), reading(&s)), (Mode::Personal, false));
        assert_eq!(s.license.notice, Some(Notice::NoLicense));
        changed(&mut s, owned(ID));
        assert_eq!((mode(&s), &s.license.notice), (SHARED, &None), "the late answer still counts");
        assert!(!answers_late(&mut s));
    }

    #[test]
    fn personal_mode_waits_for_nobody_and_asks_nobody() {
        let disk = Disk::new("personal");
        let mut s = disk.started();
        assert!(!reading(&s));
        changed(&mut s, owned(ID));
        assert!(!s.license.purchase.asking && disk.shop.asked().is_empty());
        assert_eq!((mode(&s), s.license.dialog), (Mode::Personal, None));
    }

    #[test]
    fn a_refund_lets_the_running_book_finish() {
        let disk = Disk::new("refund").wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        s.book.start_req = Some(1);
        changed(&mut s, Entitlement::Revoked);
        settle(&mut s);
        assert_eq!(mode(&s), SHARED);
        s.book.start_req = None;
        assert!(settle(&mut s));
        assert_eq!((mode(&s), s.license.notice), (Mode::Personal, Some(Notice::Revoked)));
        assert!(section(&s, Palette::new()).is_none());
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::Buy));
    }

    #[test]
    fn an_answer_that_does_not_list_the_purchase_yet_is_no_refund() {
        let disk = Disk::new("not-listed").wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        changed(&mut s, Entitlement::NotOwned);
        settle(&mut s);
        assert_eq!((mode(&s), &s.license.notice), (SHARED, &None));
    }

    #[test]
    fn a_purchase_that_has_not_arrived_yet_is_not_silent() {
        let disk = Disk::new("paid");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        buy(&mut s);
        answered_buy(&mut s, Bought::Done);
        assert_eq!(s.license.said, Some(Said::key("license.pending")));
        changed(&mut s, owned(ID));
        assert_eq!((s.license.dialog, s.license.said.clone()), (Some(Dialog::First), None));
    }

    fn hello(license: u32) -> Hello {
        Hello { commercial: true, license: Some(mimvox_license::label(license)), ..Default::default() }
    }

    #[test]
    fn a_late_purchase_leaves_the_engine_of_a_website_license_alone() {
        let disk = Disk::new("late-both").website(State::Active).wished();
        let mut s = disk.started();
        answers_late(&mut s);
        let web = Mode::Commercial { number: 427193 };
        assert_eq!(mode(&s), web);
        changed(&mut s, owned(ID));
        assert!(engine_runs_as(&mut s, &hello(427193)), "it was started before Apple answered");
        assert_eq!((mode(&s), &s.license.notice), (web, &None));
        numbered(&mut s, ID, Ok(disk.number(7)));
        settle(&mut s);
        assert_eq!(mode(&s), Mode::Commercial { number: 7 });
        assert!(engine_runs_as(&mut s, &hello(7)));
    }

    #[test]
    fn a_late_purchase_takes_over_from_a_website_license_that_is_gone() {
        for state in [State::Moved, State::Revoked] {
            let disk = Disk::new("late-gone").website(state).wished();
            let mut s = disk.started();
            answers_late(&mut s);
            assert_eq!(mode(&s), Mode::Personal);
            changed(&mut s, owned(ID));
            assert_eq!((mode(&s), &s.license.notice), (SHARED, &None));
        }
        for outcome in [Outcome::Moved, Outcome::Revoked] {
            let disk = Disk::new("late-lost").website(State::Active).wished();
            let mut s = disk.started();
            answers_late(&mut s);
            s.book.start_req = Some(1);
            answered(&mut s, "web", false, outcome.clone());
            changed(&mut s, owned(ID));
            s.book.start_req = None;
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (SHARED, &None), "lost before the purchase came");

            let mut s = disk.started();
            answers_late(&mut s);
            changed(&mut s, owned(ID));
            answered(&mut s, "web", false, outcome);
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (SHARED, &None), "lost after it");
        }
    }

    #[test]
    fn personal_mode_chosen_while_an_item_is_made_stays_when_the_website_license_is_gone() {
        let disk = Disk::new("chosen-lost").website(State::Active).wished();
        let mut s = disk.started();
        answers_late(&mut s);
        changed(&mut s, owned(ID));
        crate::ui::speak::making(&mut s, 1, &[]);
        answered(&mut s, "web", false, Outcome::Moved);
        choose(&mut s, false);
        assert_ne!(mode(&s), Mode::Personal, "after the item");
        s.speak = Default::default();
        settle(&mut s);
        assert_eq!((mode(&s), &s.license.notice), (Mode::Personal, &None));
    }

    #[test]
    fn a_late_purchase_does_not_undo_the_choice_of_personal_mode() {
        let disk = Disk::new("late-chosen").website(State::Moved).wished();
        let mut s = disk.started();
        answers_late(&mut s);
        choose(&mut s, false);
        changed(&mut s, owned(ID));
        assert_eq!(mode(&s), Mode::Personal);
    }

    #[test]
    fn a_refund_seen_at_the_start_is_explained() {
        let disk = Disk::new("refund-start").wished();
        let mut s = disk.started();
        changed(&mut s, Entitlement::Revoked);
        assert_eq!((mode(&s), s.license.notice), (Mode::Personal, Some(Notice::Revoked)));
    }

    #[test]
    fn without_a_product_the_dialog_says_so_and_asks_again() {
        let disk = Disk::new("product");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        priced(&mut s, Err("no internet".into()));
        assert_eq!(no_product(&s), Some(t("license.no_product")));
        offered(&mut s);
        assert_eq!(disk.shop.asked(), ["price", "price"]);
        priced(&mut s, Ok("$29.99".into()));
        assert_eq!(no_product(&s), None);
        offered(&mut s);
        assert!(disk.shop.asked().is_empty());
    }

    /// A server that answers every request with `reply`; with none it hangs.
    fn server(reply: Option<(u16, String)>) -> String {
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        std::thread::spawn(move || {
            let mut held = Vec::new();
            for mut conn in listener.incoming().flatten() {
                let Some((status, body)) = &reply else {
                    held.push(conn);
                    continue;
                };
                let _ = conn.read(&mut [0; 16 * 1024]);
                let head = format!("HTTP/1.1 {status} X\r\nConnection: close\r\nContent-Length: {}", body.len());
                let _ = write!(conn, "{head}\r\n\r\n{body}");
            }
        });
        url
    }

    #[test]
    fn commercial_works_whatever_the_server_does() {
        let forged = seal(&license("a", 7), &SigningKey::from_bytes(&[8; 32]));
        let forged = serde_json::json!({ "licence": forged }).to_string();
        let error = |code: &str| format!(r#"{{"error":"{code}"}}"#);
        let servers = [
            ("unreachable", "http://127.0.0.1:9".to_owned()),
            ("hangs", server(None)),
            ("broken", server(Some((500, String::new())))),
            ("log in", server(Some((200, "<html>log in</html>".into())))),
            ("not accepted", server(Some((400, error("not_accepted"))))),
            ("a test purchase", server(Some((409, error("test_purchase"))))),
            ("refunded", server(Some((410, error("refunded"))))),
            ("another key", server(Some((200, forged)))),
        ];
        for (what, server) in servers {
            let mut disk = Disk::new("server");
            disk.link.server = server;
            let began = std::time::Instant::now();
            let mut s = disk.app();
            s.license.rules_seen = true;
            changed(&mut s, Entitlement::NotOwned);
            choose(&mut s, true);
            changed(&mut s, owned(ID));
            answered_buy(&mut s, Bought::Done);
            assert_eq!(mode(&s), SHARED, "{what}");
            assert!(began.elapsed() < Duration::from_secs(2), "{what} holds the switch");
            if what != "hangs" {
                let got = fetch(&disk.link, ID, "jws", None);
                assert!(got.is_err(), "{what}");
                numbered(&mut s, ID, got);
            }
            settle(&mut s);
            assert_eq!((mode(&s), s.license.dialog, &s.license.notice), (SHARED, None, &None), "{what}");
            assert!(s.license.said.is_none() && s.shell.toasts.is_empty(), "{what}");
            let mut s = disk.started();
            changed(&mut s, owned(ID));
            assert_eq!(mode(&s), SHARED, "{what}: the next start");
            choose(&mut s, false);
            choose(&mut s, true);
            assert_eq!(mode(&s), SHARED, "{what}: switched on again");
        }
    }

    #[test]
    fn the_number_waits_for_the_book_and_then_the_engine_gets_it() {
        let disk = Disk::new("number").wished();
        let mut s = disk.started();
        s.shell.engine_mode = Some(SHARED);
        changed(&mut s, owned(ID));
        s.book.start_req = Some(1);
        numbered(&mut s, ID, Ok(disk.number(7)));
        assert!(!settle(&mut s));
        assert_eq!((mode(&s), s.shell.engine_starts.len()), (SHARED, 0), "the book goes on");
        s.book.start_req = None;
        assert!(settle(&mut s));
        let own = Mode::Commercial { number: 7 };
        assert_eq!((mode(&s), s.shell.engine_starts.clone()), (own, vec![own]));
        assert!(!settle(&mut s), "applied once");
        numbered(&mut s, ID, Ok(disk.number(7)));
        assert!(!has_next(&s), "the same number again restarts nothing");
    }

    #[test]
    fn the_number_is_kept_for_its_own_purchase_only() {
        let sealed = Disk::new("kept-key").sealed("apple-7", 7);
        let mut disk = Disk::new("kept").wished();
        disk.link.server = server(Some((200, serde_json::json!({ "licence": sealed }).to_string())));
        assert_eq!(fetch(&disk.link, ID, "jws", None).unwrap().license.number, 7);
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        assert_eq!(mode(&s), Mode::Commercial { number: 7 }, "without asking the server");
        assert_eq!(number(&s), Some(7));

        let mut s = disk.started();
        changed(&mut s, owned("2000000999999999"));
        assert_eq!((mode(&s), number(&s)), (SHARED, None), "bought again after a refund");
        std::fs::remove_file(disk.link.data.join("licence").join(FILE)).unwrap();
        assert!(kept(&disk.link).is_none());
    }

    #[test]
    fn a_forged_number_on_the_disk_is_not_used() {
        let disk = Disk::new("forged").wished();
        let text = seal(&license("a", 7), &SigningKey::from_bytes(&[8; 32]));
        keep(&disk.link, &Kept { original_id: ID.into(), license: license("a", 7), text }).unwrap();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        assert_eq!(mode(&s), SHARED);
    }

    #[test]
    fn a_test_purchase_says_that_it_has_no_number() {
        let disk = Disk::new("test").wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        numbered(&mut s, ID, Err(NoNumber::TestPurchase));
        assert!(s.license.purchase.test && mode(&s) == SHARED);
    }

    #[test]
    fn the_saved_file_is_a_license_for_the_normal_version() {
        let disk = Disk::new("file");
        let file = disk.dir.join(mimvox_license::file_name(7));
        write_file(file.clone(), &disk.number(7).text).unwrap();
        let text = std::fs::read_to_string(file).unwrap();
        assert_eq!(mimvox_license::open::<License>(&text, &disk.link.keys).unwrap().number, 7);
        assert!(write_file(disk.dir.join("missing/a.mvxlic"), "x").is_err());
    }

    #[test]
    fn nothing_is_sold_before_commercial_mode_is_asked_for() {
        let mut s = AppState::default();
        scene_settings_none(&mut s);
        s.license.purchase.price = Price::Is("$29.99".into());
        let rt = window(s);
        assert!(shown(&rt, "license-section-on") && shown(&rt, "license-section-restore"));
        assert!(!shown(&rt, "license-buy"));
        assert!(!rt.elements().iter().any(|e| e.text.as_ref().is_some_and(|said| said.contains('$'))));
    }

    #[test]
    fn every_dialog_fits_the_smallest_window_in_every_language() {
        let _heavy = super::super::super::CPU_HEAVY.read().unwrap_or_else(|e| e.into_inner());
        let mut wrong = Vec::new();
        for lang in crate::i18n::Lang::ALL {
            crate::i18n::set_for_thread(lang);
            for &(scene, apply) in &SCENES[..4] {
                let mut s = AppState::default();
                apply(&mut s);
                s.license.said = Some(Said::key("license.no_product"));
                let rt = window(s);
                let all = rt.elements();
                let card = all.iter().find(|e| e.key.as_deref() == Some("license-dialog")).unwrap().rect;
                if card[1] < 0.0 || card[1] + card[3] > 620.0 {
                    wrong.push(format!("{} {scene}: {card:?}", lang.code()));
                }
                let inside = |e: &&rune::runtime::ElementInfo| e.path.contains("license-dialog");
                for e in all.iter().filter(inside) {
                    if e.rect[0] + e.rect[2] > card[0] + card[2] + 0.5 || e.text_cut {
                        wrong.push(format!("{} {scene}: {} {:?} is cut", lang.code(), e.path, e.text));
                    }
                }
            }
        }
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        assert!(wrong.is_empty(), "{}", wrong.join("\n"));
    }

    fn shown(rt: &rune::runtime::Runtime<AppState>, key: &str) -> bool {
        rt.elements().iter().any(|e| e.key.as_deref() == Some(key))
    }

    fn window(s: AppState) -> rune::runtime::Runtime<AppState> {
        let text = rune::text::TextSystem::new(&[crate::NOTO_REGULAR, crate::NOTO_BOLD], ("Noto Sans", "Noto Sans"));
        let env = rune::runtime::Env::new(true, 1.0);
        let mut rt = rune::runtime::Runtime::with_text(s, super::super::super::view, (1040.0, 620.0), env, text);
        for _ in 0..40 {
            if !rt.frame(0.1) {
                break;
            }
        }
        rt
    }

    #[test]
    fn a_restore_that_finds_nothing_says_so() {
        let disk = Disk::new("restore");
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        restore_purchase(&mut s);
        answered_restore(&mut s, Restored::Done);
        assert_eq!(s.license.said, Some(Said::key("license.nothing_restored")));
        restore_purchase(&mut s);
        changed(&mut s, owned(ID));
        answered_restore(&mut s, Restored::Done);
        assert_eq!((s.license.dialog, s.license.said.clone()), (Some(Dialog::First), None));
    }

    fn at_sign_in(disk: &Disk) -> AppState {
        let mut s = disk.app();
        changed(&mut s, Entitlement::NotOwned);
        choose(&mut s, true);
        open_sign_in(&mut s);
        s.license.purchase.email = TextEdit::new(" ada@example.com ");
        assert_eq!(email(&s).as_deref(), Some("ada@example.com"));
        code_sent(&mut s, Ok(()));
        s
    }

    #[test]
    fn a_website_license_goes_through_the_rules_to_commercial_mode() {
        let disk = Disk::new("sign-in").website(State::Active);
        let mut s = at_sign_in(&disk);
        signed_in(&mut s, Ok((Some(license("web", 427193)), Outcome::Active)));
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::First), Mode::Personal));
        assert!(s.license.purchase.email.text.is_empty(), "the address is not kept");
        accept_rules(&mut s);
        let web = Mode::Commercial { number: 427193 };
        assert_eq!(mode(&s), web);
        let mut s = disk.started();
        changed(&mut s, Entitlement::NotOwned);
        assert_eq!(mode(&s), web, "the next start needs no internet");
        assert!(section(&s, Palette::new()).is_none(), "its buyer has the file");
    }

    #[test]
    fn a_license_used_elsewhere_is_moved_only_on_request() {
        let disk = Disk::new("sign-in-moved").website(State::Moved);
        let mut s = at_sign_in(&disk);
        signed_in(&mut s, Ok((Some(license("web", 427193)), Outcome::Moved)));
        assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::Move), Mode::Personal));
    }

    #[test]
    fn what_went_wrong_at_the_sign_in_is_said() {
        let disk = Disk::new("sign-in-wrong");
        for (result, said) in [
            (Err(()), "license.wrong_code"),
            (Ok((None, Outcome::NotAccepted)), "license.not_accepted"),
            (Ok((None, Outcome::Unreachable("x".into()))), "license.no_server"),
        ] {
            let mut s = at_sign_in(&disk);
            signed_in(&mut s, result);
            assert_eq!((s.license.dialog, mode(&s)), (Some(Dialog::SignIn), Mode::Personal));
            assert_eq!(s.license.said.as_ref().unwrap().get(), t(said));
        }
        let mut s = at_sign_in(&disk);
        close(&mut s);
        choose(&mut s, true);
        assert_eq!(s.license.dialog, Some(Dialog::Buy), "buying still works");
    }

    #[test]
    fn the_purchase_decides_over_a_website_license() {
        let disk = Disk::new("both").website(State::Active).wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        numbered(&mut s, ID, Ok(disk.number(7)));
        settle(&mut s);
        let own = Mode::Commercial { number: 7 };
        assert_eq!(mode(&s), own);
        for outcome in [Outcome::Moved, Outcome::Revoked] {
            answered(&mut s, "web", false, outcome);
            settle(&mut s);
            assert_eq!((mode(&s), &s.license.notice), (own, &None));
        }
    }

    #[test]
    fn a_website_license_goes_on_after_a_refund() {
        let disk = Disk::new("both-refund").website(State::Active).wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        changed(&mut s, Entitlement::Revoked);
        settle(&mut s);
        assert_eq!((mode(&s), &s.license.notice), (Mode::Commercial { number: 427193 }, &None));
    }

    #[test]
    fn signing_out_leaves_the_purchase() {
        let disk = Disk::new("sign-out").website(State::Active).wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        remove(&mut s);
        assert_eq!((mode(&s), s.license.license.is_none()), (SHARED, true));
        assert!(disk.link.store().wants_commercial());
        let disk = Disk::new("sign-out-only").website(State::Active).wished();
        let mut s = disk.started();
        changed(&mut s, Entitlement::NotOwned);
        remove(&mut s);
        assert_eq!((mode(&s), disk.link.store().wants_commercial()), (Mode::Personal, false));
    }

    /// The mode after these presses with a purchase beside the website license. `typed`: they came right after typing
    /// in a part, and the engine stored it later.
    fn after_presses(commercial: bool, presses: &[fn(&mut AppState)], typed: bool) -> (Mode, bool, bool) {
        let disk = Disk::new("sign-out-later").website(State::Active).wished();
        let mut s = disk.started();
        changed(&mut s, owned(ID));
        if !commercial {
            choose(&mut s, false);
        }
        if typed {
            parts::typed(&mut s);
        }
        presses.iter().for_each(|press| press(&mut s));
        if typed {
            assert!(s.license.license.is_some(), "it waits");
            parts::answer_note(&mut s, Ok(serde_json::json!({})));
            settle(&mut s);
        }
        assert!(s.license.license.is_none() && !waits_for_the_engine(&s));
        (mode(&s), is_lost(&s), disk.link.store().wants_commercial())
    }

    #[test]
    fn signing_out_while_the_edit_of_a_part_waits_leaves_the_purchase_too() {
        type Press = fn(&mut AppState);
        let [to_commercial, to_personal, removal]: [Press; 3] = [|s| choose(s, true), |s| choose(s, false), remove];
        let cases: [(&str, bool, &[Press], Mode); 6] = [
            ("in Commercial mode", true, &[removal], SHARED),
            ("in Personal mode", false, &[removal], Mode::Personal),
            ("after the switch to Personal", true, &[to_personal, removal], Mode::Personal),
            ("before the switch to Personal", true, &[removal, to_personal], Mode::Personal),
            ("after the switch to Commercial", false, &[to_commercial, removal], SHARED),
            ("before the switch to Commercial", false, &[removal, to_commercial], SHARED),
        ];
        for (what, commercial, presses, mode) in cases {
            for typed in [false, true] {
                let ends = after_presses(commercial, presses, typed);
                assert_eq!(ends, (mode, false, mode == SHARED), "{what}, typed: {typed}");
            }
        }
    }
}
