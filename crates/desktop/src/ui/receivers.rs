use super::components::{Button, Tone, badge, glass_card, icon_button, icon_el, icons, switch};
use super::licence;
use super::shell::{self, EngineStatus};
use super::theme::{Palette, motion, radius, ty};
use super::voices::kit;
use crate::engine::EngineMsg;
use crate::engine::protocol::{self, EngineEvent, OtherCard, Receiver, ReceiverModel, Receivers, Work};
use crate::i18n::{Said, t, tf, tn};
use crate::state::AppState;
use rune::{Align, Color, El, TextEdit, TextStyle, col, el, row, text};
use std::collections::{BTreeSet, HashMap};
use std::time::{Duration, Instant};

const CARD: &str = "mimvox-card://";

#[derive(Default)]
pub struct ReceiversState {
    list: Receivers,
    list_req: Option<u64>,
    /// The request and the line it adds.
    add_req: Option<(u64, String)>,
    change_req: Option<u64>,
    address: TextEdit,
    /// Said until the line it is about changes.
    error: Option<(String, Said)>,
    pub(super) window_h: std::cell::Cell<f32>,
    /// The computers in the order they are shown, this one with them.
    crew: Vec<Member>,
    /// All of them are shown.
    crew_open: bool,
    /// The other computers as they were first seen: the place of each is its colour.
    colours: Vec<String>,
    confirm_remove: Option<String>,
    /// The other computers that have worked on what is being made now.
    helping: BTreeSet<String>,
    /// The other computers and cards that have made a part of what is being made now.
    helped_by: BTreeSet<String>,
    /// The speed reached with help, by `book::preset`, and with whose.
    rates: HashMap<String, (BTreeSet<String>, f32)>,
}

const HERE: &str = "here";
const CREW: usize = 4;
const TOP_LINE: [f32; 4] = [1.0, 0.0, 0.0, 0.0];
const TITLE: TextStyle = TextStyle::new(13.5, 600.0).lh(18.0);
const SPEED: TextStyle = TextStyle::new(15.0, 700.0).lh(20.0).features("'tnum' 1");
const TOTAL: TextStyle = TextStyle::new(18.0, 700.0).lh(24.0).features("'tnum' 1");
const SETTLE: Duration = Duration::from_secs(4);

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
enum Standing {
    Works,
    Waits,
    Broken,
}

/// A computer waits for a moment between two parts: only what lasts moves it in the list.
struct Member {
    id: String,
    standing: Standing,
    next: Option<(Standing, Instant)>,
}

/// The window is too low for everything.
pub fn low(s: &AppState) -> bool {
    (1.0..720.0).contains(&s.receivers.window_h.get())
}

fn is_card(r: &Receiver) -> bool {
    r.address.starts_with(CARD)
}

fn others(s: &AppState) -> impl Iterator<Item = &Receiver> {
    s.receivers.list.receivers.iter().filter(|r| !is_card(r))
}

/// The engine refuses other computers without it, see `receivers.py`. A second card needs none.
fn licensed(s: &AppState) -> bool {
    !licence::makes_personal(s)
}

pub fn offered(s: &AppState) -> bool {
    cfg!(feature = "receivers") && !super::receiver::on(s)
}

/// What is wrong with a pasted line.
#[cfg(feature = "receivers")]
fn wrong(line: &str, code_is_enough: bool) -> Option<Said> {
    use mimvox_receivers::address::{self, Address, AddressError};
    let alone = !line.contains("://");
    match address::parse(line) {
        Ok(Address::Net { .. }) => None,
        Ok(Address::Code(_)) if code_is_enough => None,
        Err(AddressError::BadCode) if alone && code_is_enough => Some(Said::key("receivers.bad_code_alone")),
        Err(AddressError::NotAnAddress) if code_is_enough => Some(Said::key("receivers.not_code_or_address")),
        Ok(_) | Err(AddressError::NotAnAddress) => Some(Said::key("receivers.not_address")),
        Err(AddressError::BadCode) if alone => Some(Said::key("receivers.not_address")),
        Err(AddressError::NoCode) => Some(Said::key("receivers.no_code")),
        Err(AddressError::BadCode) => Some(Said::key("receivers.bad_code")),
    }
}

#[cfg(not(feature = "receivers"))]
fn wrong(_: &str, _: bool) -> Option<Said> {
    None
}

fn making(s: &AppState) -> bool {
    s.speak.is_generating() || s.book.running() || s.redub.busy()
}

/// "3 computers", while others work on what is being made too.
pub fn computers(s: &AppState) -> Option<String> {
    let n = s.receivers.helping.len() as u64;
    (n > 0).then(|| tn("receivers.computers", n + 1, &[]))
}

/// `time`, with the number of computers before it.
pub fn beside(s: &AppState, time: String) -> String {
    computers(s).into_iter().chain([time]).collect::<Vec<_>>().join(" · ")
}

/// Whether others helped, so that `rtf` is not the speed of this computer alone.
pub fn note_speed(s: &mut AppState, preset: &str, rtf: f32) -> bool {
    let by = &s.receivers.helped_by;
    if by.is_empty() {
        return false;
    }
    s.receivers.rates.insert(preset.to_owned(), (by.clone(), rtf));
    true
}

/// The speed with help, while those that helped are there.
pub fn rate(s: &AppState, preset: &str) -> Option<f32> {
    let (by, rtf) = s.receivers.rates.get(preset)?;
    let there = |id: &String| s.receivers.list.receivers.iter().any(|r| r.id == *id && r.on && r.connected);
    by.iter().all(there).then_some(*rtf)
}

/// Something new is being made: nobody has helped with it yet.
pub fn begin(s: &mut AppState) {
    s.receivers.helping.clear();
    s.receivers.helped_by.clear();
    s.receivers.crew.clear();
}

fn ask(s: &mut AppState, (method, params): protocol::Request) -> Option<u64> {
    shell::request(s, method, params)
}

fn take(s: &mut AppState, list: Receivers) {
    let before = |id: &str| s.receivers.list.receivers.iter().find(|b| b.id == id).map_or(0, |b| b.blocks);
    let made: Vec<_> = list.receivers.iter().filter(|r| r.blocks > before(&r.id)).collect();
    s.receivers.helped_by.extend(made.iter().map(|r| r.id.clone()));
    s.receivers.helping.extend(made.into_iter().filter(|r| !is_card(r)).map(|r| r.id.clone()));
    s.receivers.list = list;
    if making(s) {
        settle(s, Instant::now());
    }
    let asked = s.receivers.confirm_remove.take();
    s.receivers.confirm_remove = asked.filter(|id| others(s).any(|r| r.id == *id));
}

pub fn on_engine(s: &mut AppState, msg: &EngineMsg) {
    hear(s, msg);
    if making(s) {
        let there: BTreeSet<_> = others(s).filter(|r| r.on && r.connected).map(|r| r.id.clone()).collect();
        s.receivers.helping.retain(|id| there.contains(id));
    } else {
        begin(s);
    }
}

fn hear(s: &mut AppState, msg: &EngineMsg) {
    match msg {
        EngineMsg::Ready(_) if offered(s) => {
            s.receivers.list_req = ask(s, protocol::receivers_list());
        }
        EngineMsg::Event(e) if e.event == "receivers" => {
            if let EngineEvent::Receivers(list) = e.parse() {
                take(s, list);
            }
        }
        EngineMsg::Response { id, result } => {
            let r = &mut s.receivers;
            let listed = r.list_req.take_if(|req| req == id).is_some();
            let added = r.add_req.take_if(|(req, _)| req == id);
            let changed = r.change_req.take_if(|req| req == id).is_some();
            if !listed && added.is_none() && !changed {
                return;
            }
            match result.clone().and_then(protocol::parse_result::<Receivers>) {
                Ok(list) => {
                    if added.is_some_and(|(_, line)| line == s.receivers.address.text) {
                        let focused = std::mem::take(&mut s.receivers.address).focused;
                        s.receivers.address.focused = focused;
                    }
                    take(s, list);
                }
                Err(e) => {
                    eprintln!("mimvox: the list of other computers: {}", e.code);
                    if let Some((_, line)) = added {
                        let said = if e.reason_is("address") {
                            Said::key("receivers.not_address")
                        } else {
                            Said::key("receivers.add_failed")
                        };
                        s.receivers.error = Some((line, said));
                    } else if changed {
                        shell::toast(s, Tone::Danger, t("receivers.change_failed"));
                        s.receivers.list_req = ask(s, protocol::receivers_list());
                    }
                }
            }
        }
        EngineMsg::Exited { .. } => gone(s),
        _ => {}
    }
}

/// What is typed stays.
fn gone(s: &mut AppState) {
    let r = &mut s.receivers;
    *r = ReceiversState { address: std::mem::take(&mut r.address), error: r.error.take(), ..Default::default() };
}

pub fn reset(s: &mut AppState) {
    s.receivers.confirm_remove = None;
}

fn ready(s: &AppState) -> bool {
    matches!(s.shell.engine, EngineStatus::Ready { .. })
}

fn waits(s: &AppState) -> Option<String> {
    if super::setuprun::running(s) {
        return Some(t("modules.busy_setup"));
    }
    (!ready(s)).then(|| t("modules.busy_engine"))
}

fn add(s: &mut AppState) {
    let line = s.receivers.address.text.clone();
    if line.trim().is_empty() || !ready(s) || s.receivers.add_req.is_some() {
        return;
    }
    if let Some(said) = wrong(&line, super::receiver::code_is_enough(s)) {
        s.receivers.error = Some((line, said));
        return;
    }
    s.receivers.error = None;
    s.receivers.add_req = ask(s, protocol::receivers_add(line.trim())).map(|id| (id, line));
}

fn set_on(s: &mut AppState, id: &str, on: bool) {
    let Some(req) = ask(s, protocol::receivers_set(id, on)) else { return };
    s.receivers.change_req = Some(req);
    if let Some(r) = s.receivers.list.receivers.iter_mut().find(|r| r.id == id) {
        r.on = on;
    }
}

fn set_trained_voices(s: &mut AppState, id: &str, on: bool) {
    let Some(req) = ask(s, protocol::receivers_trained_voices(id, on)) else { return };
    s.receivers.change_req = Some(req);
    if let Some(r) = s.receivers.list.receivers.iter_mut().find(|r| r.id == id) {
        r.trained_voices = on;
    }
}

fn set_card_on(s: &mut AppState, address: &str, on: bool) {
    match s.receivers.list.receivers.iter().find(|r| r.address == address).map(|r| r.id.clone()) {
        Some(id) => set_on(s, &id, on),
        None => s.receivers.change_req = ask(s, protocol::receivers_add(address)),
    }
}

fn remove(s: &mut AppState, id: &str) {
    s.receivers.confirm_remove = None;
    s.receivers.change_req = ask(s, protocol::receivers_remove(id));
}

struct Look {
    tone: Tone,
    said: String,
    /// What to do about it.
    what: Option<String>,
}

fn look_of(s: &AppState, r: &Receiver) -> Look {
    let look =
        |tone, said: &str, what: Option<&str>| Look { tone, said: said.to_owned(), what: what.map(str::to_owned) };
    if !r.on {
        return look(Tone::Neutral, &t("receivers.off"), None);
    }
    if !licensed(s) && !is_card(r) {
        return look(Tone::Neutral, &t("receivers.not_used"), None);
    }
    if r.connected {
        return if r.busy {
            look(Tone::Accent, &does(&r.work).unwrap_or_else(|| t("receivers.working")), None)
        } else if shares_a_model(s, r) {
            look(Tone::Success, &t("receivers.connected"), None)
        } else {
            let models: Vec<&str> = s.shell.speech_models.iter().map(|m| m.name.as_str()).collect();
            let what = tf("receivers.no_model", &[("models", &models.join(", "))]);
            look(Tone::Warning, &t("receivers.connected"), Some(&what))
        };
    }
    match r.reason.as_deref() {
        None => look(Tone::Neutral, &t("receivers.connecting"), None),
        Some("closed") => {
            let what =
                tf("receivers.closed_what", &[("section", &t("receivers.title")), ("button", &t("receiver.switch"))]);
            look(Tone::Warning, &t("receivers.closed"), Some(&what))
        }
        Some("firewall") => {
            let what = tf("receivers.firewall_what", &[("port", &port(r))]);
            look(Tone::Warning, &t("receivers.firewall"), Some(&what))
        }
        Some("silent") => {
            let what = tf("receivers.silent_what", &[("port", &port(r))]);
            look(Tone::Warning, &t("receivers.unreachable"), Some(&what))
        }
        Some("no_way") => {
            let what = tf("receivers.no_way_what", &[("port", &port(r))]);
            look(Tone::Warning, &t("receivers.no_way"), Some(&what))
        }
        Some("no_server") => look(Tone::Warning, &t("receivers.no_server"), Some(&t("receivers.no_server_what"))),
        Some("unreachable") if r.address.is_empty() => {
            look(Tone::Warning, &t("receivers.unreachable"), Some(&t("receivers.unreachable_code")))
        }
        Some("not_allowed") => {
            let mac = cfg!(target_os = "macos");
            let what = if mac { t("receivers.not_allowed_mac") } else { t("receivers.not_allowed_what") };
            look(Tone::Danger, &t("receivers.not_allowed"), Some(&what))
        }
        Some("refused") => look(Tone::Danger, &t("receivers.refused"), Some(&t("receivers.refused_what"))),
        Some("protocol") => look(Tone::Warning, &t("receivers.version"), Some(&t("receivers.version_what"))),
        Some("busy") => {
            let said = match r.by.as_deref().filter(|by| !by.is_empty()) {
                Some(by) => tf("receivers.in_use", &[("name", &by)]),
                None => t("receivers.in_use_other"),
            };
            look(Tone::Warning, &said, Some(&t("receivers.in_use_what")))
        }
        Some(_) => look(Tone::Warning, &t("receivers.unreachable"), Some(&t("receivers.unreachable_what"))),
    }
}

/// One known by its code has no address; its port is then the usual one.
fn port(r: &Receiver) -> &str {
    r.address.rsplit_once(':').map_or("7862", |(_, port)| port)
}

fn called(r: &Receiver) -> String {
    if r.name.is_empty() { t("receiver.other_computer") } else { r.name.clone() }
}

fn shares_a_model(s: &AppState, r: &Receiver) -> bool {
    let own = &s.shell.speech_models;
    own.is_empty() || r.models.iter().any(|m| m.status != "missing" && own.iter().any(|o| o.id == m.id))
}

fn device(r: &Receiver) -> Option<String> {
    match r.device.as_deref()? {
        "" => None,
        "cpu" => Some(t("receivers.no_card")),
        name => Some(name.to_owned()),
    }
}

pub fn speech_made(seconds: f32) -> Option<String> {
    (seconds >= 1.0).then(|| tf("receivers.made", &[("len", &super::book::fmt_len(seconds))]))
}

fn made(work: &Work) -> Option<String> {
    speech_made(work.made_s)
}

fn speed(work: &Work) -> Option<String> {
    work.speed.filter(|x| *x > 0.0).map(|x| tf("receivers.speed", &[("x", &super::book::fmt_times(x))]))
}

fn does(work: &Work) -> Option<String> {
    Some(match work.doing.as_deref()? {
        "speech" => t("receivers.does_speech"),
        "voice" => t("receivers.does_voice"),
        "loading" => t("receivers.does_loading"),
        "own" => t("receivers.does_own"),
        "memory" => t("receivers.does_memory"),
        _ => return None,
    })
}

/// The other computers and cards that are to help.
fn crew(s: &AppState) -> impl Iterator<Item = &Receiver> {
    s.receivers.list.receivers.iter().filter(|r| r.on && (is_card(r) || licensed(s) && offered(s)))
}

fn standing(s: &AppState, r: &Receiver) -> Standing {
    if look_of(s, r).what.is_some() { Standing::Broken } else { standing_of(&r.work) }
}

fn standing_of(work: &Work) -> Standing {
    match work.doing.as_deref() {
        Some("speech" | "voice" | "loading") => Standing::Works,
        _ => Standing::Waits,
    }
}

/// Orders the computers anew once one works, waits or fails for some seconds, not with every part they make.
fn settle(s: &mut AppState, now: Instant) {
    let mut found = vec![(HERE.to_owned(), standing_of(&s.receivers.list.here), s.receivers.list.here.made_s)];
    found.extend(crew(s).map(|r| (r.id.clone(), standing(s, r), r.work.made_s)));
    for r in &s.receivers.list.receivers {
        if !s.receivers.colours.contains(&r.id) {
            s.receivers.colours.push(r.id.clone());
        }
    }
    let before = s.receivers.crew.len();
    let mut crew = std::mem::take(&mut s.receivers.crew);
    crew.retain(|m| found.iter().any(|(id, ..)| *id == m.id));
    let mut moved = crew.len() != before;
    for (id, standing, _) in &found {
        let Some(m) = crew.iter_mut().find(|m| m.id == *id) else {
            crew.push(Member { id: id.clone(), standing: *standing, next: None });
            moved = true;
            continue;
        };
        m.next = m.next.filter(|(next, _)| next == standing).or(Some((*standing, now)));
        if m.standing == *standing {
            m.next = None;
        } else if m.next.is_some_and(|(_, since)| now.duration_since(since) >= SETTLE) {
            (m.standing, m.next) = (*standing, None);
            moved = true;
        }
    }
    if moved {
        let made = |id: &str| found.iter().find(|(f, ..)| f == id).map_or(0.0, |f| f.2);
        crew.sort_by(|a, b| {
            let here = |m: &Member| m.id != HERE;
            let order = here(a).cmp(&here(b)).then(a.standing.cmp(&b.standing));
            order.then(made(&b.id).total_cmp(&made(&a.id)))
        });
    }
    s.receivers.crew = crew;
}

pub fn has_crew(s: &AppState) -> bool {
    crew(s).next().is_some()
}

fn colour(s: &AppState, p: Palette, id: &str) -> Color {
    match s.receivers.colours.iter().position(|seen| seen == id) {
        Some(at) => p.helpers[at % p.helpers.len()],
        None => p.accent,
    }
}

fn crew_name(r: &Receiver) -> String {
    if is_card(r) { device(r).unwrap_or_else(|| t("receivers.other_card")) } else { called(r) }
}

fn place(s: &AppState, id: &str) -> usize {
    s.receivers.crew.iter().position(|m| m.id == id).unwrap_or(usize::MAX)
}

/// The read part of a book by who made it, in the order of the panel. What none of them made comes last.
pub fn pieces(s: &AppState, p: Palette, audio_s: f32) -> Option<Vec<(Color, f32, String)>> {
    let here = &s.receivers.list.here;
    let mut made: Vec<(&str, String, f32)> = vec![(HERE, t("receiver.this_computer"), here.made_s)];
    made.extend(crew(s).map(|r| (r.id.as_str(), crew_name(r), r.work.made_s)));
    made.sort_by_key(|(id, ..)| place(s, id));
    let earlier = audio_s - made.iter().map(|m| m.2).sum::<f32>();
    let whole = audio_s.max(audio_s - earlier);
    if whole <= 0.0 {
        return None;
    }
    let piece = |color, name: String, len: f32| {
        (len >= 1.0).then(|| (color, len / whole, format!("{name} · {}", super::book::fmt_len(len))))
    };
    let mut pieces: Vec<_> =
        made.into_iter().filter_map(|(id, name, len)| piece(colour(s, p, id), name, len)).collect();
    pieces.extend(piece(p.past, t("receivers.made_earlier"), earlier));
    (!pieces.is_empty()).then_some(pieces)
}

fn row_h(s: &AppState) -> f32 {
    const ROW: f32 = 42.0;
    let all = (crew(s).count() + 1) as f32;
    match low(s) {
        true => 24.0,
        false if s.receivers.crew_open && all * ROW > s.receivers.window_h.get() - 561.0 => 36.0,
        false => ROW,
    }
}

/// How many of `all` computers stand in the closed list: whole rows that fit beside two chapters.
fn crew_rows(s: &AppState, all: usize) -> usize {
    let beside = if low(s) { 572.0 } else { 636.0 };
    let room = ((s.receivers.window_h.get() - beside).max(0.0) / row_h(s)) as usize;
    let room = if s.receivers.crew_open && !low(s) { CREW } else { room };
    match all {
        _ if all <= (room + 1).min(CREW + 1) => all,
        _ => room.clamp(1, CREW),
    }
}

/// The height of the list, with its button.
pub fn crew_height(s: &AppState) -> f32 {
    let all = crew(s).count() + 1;
    let closed = crew_rows(s, all);
    let fold = if closed < all { 1 } else { 0 };
    row_h(s) * (fold + if s.receivers.crew_open { all } else { closed }) as f32
}

/// What every computer does for the book that is read, how much of it and how fast.
pub fn crew_panel(s: &AppState, p: Palette) -> Option<El> {
    if !has_crew(s) {
        return None;
    }
    struct Row<'a> {
        id: &'a str,
        name: String,
        glyph: &'static rune::Icon,
        ink: Color,
        said: String,
        what: Option<String>,
        standing: Standing,
        work: &'a Work,
    }
    let row_of = |id, name, work, broken: Option<Look>| {
        let was = s.receivers.crew.get(place(s, id)).map(|m| m.standing);
        let standing = match (&broken, standing_of(work)) {
            (Some(_), _) => Standing::Broken,
            (None, Standing::Waits) if was == Some(Standing::Works) => Standing::Works,
            (None, now) => now,
        };
        let (ink, said, what) = match broken {
            Some(look) => (look.tone.color(p), look.said, look.what),
            None if standing == Standing::Works => {
                (p.text_dim, does(work).unwrap_or_else(|| t("receivers.does_speech")), None)
            }
            None => {
                let short = work.doing.as_deref() == Some("memory");
                let ink = if short { p.warn } else { p.text_dim };
                (ink, does(work).unwrap_or_else(|| t("receivers.does_waiting")), None)
            }
        };
        Row { id, name, glyph: &icons::COMPUTER, ink, said, what, standing, work }
    };
    let mut rows = vec![row_of(HERE, t("receiver.this_computer"), &s.receivers.list.here, None)];
    rows.extend(crew(s).map(|r| {
        let look = look_of(s, r);
        row_of(&r.id, crew_name(r), &r.work, (!r.connected || look.what.is_some()).then_some(look))
    }));
    rows.sort_by_key(|r| place(s, r.id));
    let times = |r: &Row| r.work.speed.filter(|x| *x > 0.0 && r.standing != Standing::Broken);
    let working = rows.iter().filter(|r| r.standing == Standing::Works).count();
    let total: f32 = rows.iter().filter_map(times).sum();
    let most = rows.iter().map(|r| r.work.made_s).fold(1.0, f32::max);
    let (low, row_h) = (low(s), row_h(s));
    let (head_h, fold_h) = if low { (28.0, 24.0) } else { (42.0, 34.0) };
    let head = row()
        .key("crew-head")
        .w_full()
        .h(head_h)
        .px(14.0)
        .gap(10.0)
        .center_y()
        .child(text(t("receivers.crew")).font(TITLE).color(p.text))
        .child(badge(
            p,
            &tf("receivers.crew_working", &[("n", &working), ("total", &rows.len())]),
            if working > 0 { Tone::Accent } else { Tone::Neutral },
        ))
        .child(el().grow(1.0))
        .children((total > 0.0).then(|| {
            let x = format!("{}×", super::book::fmt_times(total));
            row()
                .key("crew-speed")
                .gap(7.0)
                .center_y()
                .child(text(x).font(if low { SPEED } else { TOTAL }).color(p.text))
                .child(text(t("receivers.real_time")).font(ty::CAPTION).color(p.text_dim))
        }));
    let closed = crew_rows(s, rows.len());
    let folds = closed < rows.len();
    let open = s.receivers.crew_open || !folds;
    let shown = if open { rows.len() } else { closed };
    let hidden: Vec<&Row> = rows[shown..].iter().filter(|r| r.standing == Standing::Broken).collect();
    let computer = |r: &Row| {
        let color = colour(s, p, r.id);
        let dim = if r.standing == Standing::Works { 1.0 } else { 0.55 };
        let ink = p.text.alpha(if r.standing == Standing::Waits { 0.65 } else { 1.0 });
        let said = text(r.said.clone()).font(ty::CAPTION).color(r.ink).truncate();
        let said = match &r.what {
            Some(what) => said.help(what.clone()),
            None => said,
        };
        let name = text(r.name.clone()).font(TITLE).color(ink).truncate();
        let len = (r.work.made_s >= 1.0).then(|| super::book::fmt_len(r.work.made_s));
        let len = text(len.unwrap_or_else(|| "–".into())).font(ty::NUM).color(p.text_dim);
        let speed = match times(r) {
            Some(x) => text(format!("{}×", super::book::fmt_times(x))).font(SPEED).color(ink),
            None => text("–").font(ty::NUM).color(p.text_dim),
        };
        let numbers = [len.w(76.0).align(Align::End), speed.w(52.0).align(Align::End)];
        let line = row().key(format!("crew-{}", r.id)).w_full().h(row_h).px(14.0).gap(12.0).center_y();
        let line = line.border_sides(TOP_LINE, p.well_rim);
        if low {
            let glyph = icon_el(r.glyph, 14.0, color.alpha(dim));
            return line.child(glyph).child(name.max_w(220.0)).child(said.grow(1.0).min_w(0.0)).children(numbers);
        }
        let tile = el()
            .size(30.0, 30.0)
            .radius(radius::CONTROL)
            .center()
            .fill(color.alpha(0.09 * dim))
            .border(1.0, color.alpha(0.28 * dim))
            .child(icon_el(r.glyph, 17.0, color.alpha(dim)));
        let bar = el().grow(1.0).min_w(0.0).h(5.0).radius(2.5).fill(p.well_rim).clip_rounded(2.5).child(
            el().key("made")
                .h(5.0)
                .radius(2.5)
                .w_frac(r.work.made_s / most)
                .fill(color.alpha(dim))
                .motion(motion::SOFT),
        );
        line.child(tile).child(col().w(205.0).child(name).child(said)).child(bar).children(numbers)
    };
    let least = row_h * shown.min(2) as f32;
    let list = col()
        .key("crew-scroll")
        .w_full()
        .shrink()
        .min_h(least)
        .scroll(rune::ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(10.0)
        .child(col().w_full().children(rows[..shown].iter().map(computer)));
    let fold = folds.then(|| {
        let said = match open {
            true => t("receivers.show_less"),
            false => tf("receivers.show_more", &[("n", &(rows.len() - shown))]),
        };
        let n = hidden.len() as u64;
        let unreachable = hidden.iter().all(|r| r.said == t("receivers.unreachable"));
        let trouble = (n > 0).then(|| match unreachable {
            true => tn("receivers.crew_unreachable", n, &[]),
            false => tn("receivers.crew_broken", n, &[]),
        });
        let trouble = trouble.map(|said| format!("· {said}"));
        row()
            .key("crew-fold")
            .role("button")
            .label(format!("{said} {}", trouble.as_deref().unwrap_or_default()).trim_end().to_owned())
            .w_full()
            .h(fold_h)
            .gap(6.0)
            .center()
            .fill(p.glass_top)
            .border_sides(TOP_LINE, p.well_rim)
            .hover(p.glass_hover)
            .focusable(true)
            .on_press(|s: &mut AppState| s.receivers.crew_open = !s.receivers.crew_open)
            .child(text(said).font(ty::LABEL).color(p.text_dim).a11y_hidden())
            .children(trouble.map(|said| text(said).font(ty::LABEL).color(p.warn).a11y_hidden()))
            .child(icon_el(&icons::CHEVRON_DOWN, 13.0, p.text_dim).rotate(if open {
                std::f32::consts::PI
            } else {
                0.0
            }))
    });
    let least = head_h + least + if folds { fold_h } else { 0.0 };
    let body = col().w_full().shrink().min_h(least).child(head).child(list).children(fold);
    let r = radius::CARD;
    Some(
        super::components::well(p)
            .key("crew")
            .w_full()
            .shrink_by(100.0)
            .min_h(least)
            .radius(r)
            .clip_rounded(r)
            .child(body),
    )
}

pub fn summary(s: &AppState) -> String {
    if !licensed(s) {
        // A computer that is to help needs no licence and finds its button here.
        let none = licence::number(s).is_none();
        return if none { String::new() } else { t("receivers.not_used") };
    }
    match others(s).count() {
        0 => t("receivers.none"),
        total => {
            let n = others(s).filter(|r| r.on && r.connected).count();
            tf("receivers.connected_of", &[("n", &n), ("total", &total)])
        }
    }
}

pub fn section(s: &AppState, p: Palette) -> El {
    let caption = |said: String| text(said).font(ty::CAPTION).color(p.text_dim).wrap();
    let body = col().key("receivers-section").w_full().gap(12.0).px(6.0).pb(6.0);
    let cards = || s.receivers.list.cards.iter().map(|card| card_row(s, p, card));
    if !licensed(s) {
        let rows = others(s).map(|r| computer_row(s, p, r));
        let helps = super::receiver::settings_row(s, p);
        return body.children(helps).child(offer(s, p)).children(rows).children(cards());
    }
    let empty = others(s).next().is_none();
    let error = s.receivers.error.as_ref().filter(|(line, _)| *line == s.receivers.address.text);
    let typed = !s.receivers.address.text.trim().is_empty();
    let address = col()
        .key("receivers-new")
        .w_full()
        .gap(8.0)
        .children(empty.then(|| {
            let (section, button) = (t("receivers.title"), t("receiver.switch"));
            caption(if super::receiver::code_is_enough(s) {
                tf("receivers.where_code", &[("section", &section), ("button", &button)])
            } else {
                tf("receivers.where", &[("section", &section), ("button", &button)])
            })
        }))
        .child(
            row()
                .key("receivers-new-line")
                .w_full()
                .gap(10.0)
                .center_y()
                .child(address_field(s, p, error.is_some()))
                .child(
                    Button::new(t("receivers.add"))
                        .key("receivers-add")
                        .disabled(!ready(s) || s.receivers.add_req.is_some() || !typed)
                        .on_press(add)
                        .build(p),
                ),
        )
        .children(error.map(|(_, said)| {
            text(said.get()).key("receivers-error").role("alert").font(ty::CAPTION).color(p.bad).wrap()
        }));
    body.child(caption(t("receivers.intro")))
        .children(waits(s).map(|why| kit::notice(&p, Tone::Neutral, &why).key("receivers-wait")))
        .child(address)
        .children(others(s).map(|r| computer_row(s, p, r)))
        .children(cards())
        .children(super::receiver::settings_row(s, p))
}

fn buys(s: &AppState) -> bool {
    licence::available(s) && licence::number(s).is_none()
}

/// What the commercial licence adds here, and the way to it. Shorter for somebody who has one.
fn offer(s: &AppState, p: Palette) -> El {
    if !buys(s) {
        let said = text(t("receivers.offer")).font(ty::BODY).color(p.text).wrap();
        return col().key("receivers-offer").w_full().gap(12.0).pb(4.0).child(said).children(licence::way(s, p));
    }
    let short = low(s);
    let (gap, title) = if short { (10.0, SHORT_TITLE) } else { (16.0, ty::DISPLAY) };
    let centred = |said: String, font, color| text(said).font(font).color(color).align(Align::Center).wrap();
    let point = |said: String| {
        row()
            .w_full()
            .gap(10.0)
            .items_start()
            .child(icon_el(&icons::CHECK, 16.0, p.ok).mt(1.5))
            .child(text(said).font(ty::BODY).color(p.text).wrap().grow(1.0).min_w(0.0))
    };
    let points = [t("receivers.offer_sooner"), t("receivers.offer_one"), t("receivers.offer_safe")].map(point);
    col()
        .key("receivers-offer")
        .w_full()
        .gap(gap)
        .pb(gap / 2.0)
        .items_center()
        .child(together(p, short))
        .child(
            col()
                .w_full()
                .gap(4.0)
                .items_center()
                .child(centred(t("receivers.offer_title"), title, p.text))
                .child(centred(t("receivers.offer"), ty::BODY, p.text_dim)),
        )
        .child(col().w_full().max_w(610.0).gap(if short { 4.0 } else { 8.0 }).children(points))
        .child(centred(t("licence.offer_text"), ty::BODY, p.text))
        .children(licence::way(s, p))
}

const SHORT_TITLE: TextStyle = TextStyle::new(17.0, 650.0).lh(22.0);

/// This computer between two that help it.
fn together(p: Palette, short: bool) -> El {
    const BARS: [f32; 9] = [6.0, 14.0, 22.0, 12.0, 28.0, 12.0, 22.0, 14.0, 6.0];
    let scale = if short { 0.65 } else { 1.0 };
    let side = 62.0 * scale;
    let tile = |glyph, name: String, this: bool| {
        let color = if this { p.accent } else { p.text_dim };
        let tile =
            glass_card(p).size(side, side).radius(18.0 * scale).center().child(icon_el(glyph, 28.0 * scale, color));
        let tile = if this { tile.border(1.0, p.accent.alpha(0.6)) } else { tile };
        let name = text(name).font(ty::CAPTION).color(if this { p.text } else { p.text_dim });
        col().w(130.0).gap(8.0 * scale).items_center().child(tile).child(name.align(Align::Center).wrap())
    };
    let wave = || {
        let bar = |h: &f32| el().size(3.0, h * scale).radius(1.5).fill(p.accent.alpha(0.75));
        row().h(side).gap(4.0).center().children(BARS.iter().map(bar))
    };
    let other = || tile(&icons::LAPTOP, t("receiver.other_computer"), false);
    row()
        .key("receivers-together")
        .a11y_hidden()
        .items_start()
        .child(other())
        .child(wave())
        .child(tile(&icons::COMPUTER, t("receiver.this_computer"), true))
        .child(wave())
        .child(other())
}

fn address_field(s: &AppState, p: Palette, wrong: bool) -> El {
    let edit = &s.receivers.address;
    let (name, hint) = if super::receiver::code_is_enough(s) {
        (t("receivers.code_or_address"), t("receivers.code_or_address"))
    } else {
        (t("receivers.address"), "mimvox://".into())
    };
    let rim = if wrong {
        p.bad.alpha(0.8)
    } else if edit.focused {
        p.accent.alpha(0.8)
    } else {
        p.well_rim
    };
    row()
        .key("receivers-address-well")
        .grow(1.0)
        .min_w(0.0)
        .h(36.0)
        .px(12.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, rim)
        .child(
            rune::text_input(edit, ty::BODY)
                .key("receivers-address")
                .label(name)
                .single_line()
                .w_full()
                .color(p.text)
                .placeholder(hint, p.text_faint)
                .caret(p.accent, p.accent.alpha(0.35))
                .on_edit(|s: &mut AppState| &mut s.receivers.address)
                .on_submit(|s: &mut AppState, _| add(s)),
        )
}

fn framed(p: Palette, key: String) -> El {
    row()
        .key(key)
        .w_full()
        .gap(14.0)
        .center_y()
        .padding(12.0)
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
}

fn computer_row(s: &AppState, p: Palette, r: &Receiver) -> El {
    let Look { tone, said, what } = look_of(s, r);
    let id = &r.id;
    let facts = [device(r), made(&r.work), speed(&r.work)].into_iter().flatten().collect::<Vec<_>>().join(" · ");
    let line = |said: String| text(said).font(ty::CAPTION).color(p.text_dim).wrap();
    let name = text(called(r)).key(format!("receiver-name-{id}")).font(ty::LABEL).color(p.text);
    let info = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(2.0)
        .child(
            row().w_full().gap(8.0).center_y().child(name.min_w(0.0).shrink().truncate()).child(badge(p, &said, tone)),
        )
        .children((!facts.is_empty()).then(|| line(facts)))
        .children(what.map(line))
        .child(trained_voices(s, p, r))
        .children(converts_here(r).map(line));
    let mut actions = row().key(format!("receiver-actions-{id}")).gap(8.0).center_y().instant_changes();
    if s.receivers.confirm_remove.as_ref() == Some(id) {
        let gone = id.clone();
        actions = actions
            .child(text(t("receivers.remove_ask")).font(ty::CAPTION).color(p.text_dim))
            .child(
                Button::new(t("modules.keep"))
                    .key(format!("receiver-keep-{id}"))
                    .on_press(|s| s.receivers.confirm_remove = None)
                    .build(p),
            )
            .child(
                Button::new(t("modules.remove"))
                    .danger()
                    .icon(&icons::TRASH)
                    .key(format!("receiver-remove-yes-{id}"))
                    .on_press(move |s| remove(s, &gone))
                    .build(p),
            );
    } else {
        let (turned, asked, on) = (id.clone(), id.clone(), r.on);
        let label = tf("receivers.switch", &[("name", &called(r))]);
        let bin = tf("receivers.remove", &[("name", &called(r))]);
        actions = actions
            .child(switch(
                p,
                &format!("receiver-on-{id}"),
                &label,
                on && licensed(s),
                ready(s) && licensed(s),
                move |s| set_on(s, &turned, !on),
            ))
            .child(icon_button(p, &format!("receiver-remove-{id}"), &icons::TRASH, &bin, move |s| {
                s.receivers.confirm_remove = Some(asked.clone())
            }));
    }
    framed(p, format!("receiver-{id}")).child(info).child(actions)
}

/// Why this computer applies the voice to what is made there.
fn converts_here(r: &Receiver) -> Option<String> {
    if !(r.on && r.connected) {
        return None;
    }
    match r.converting.as_deref()? {
        "no_accent" => Some(tf("receivers.accent_here", &[("part", &t("components.native_accent.name"))])),
        "memory" => Some(t("receivers.voice_memory")),
        "failed" => Some(t("receivers.voice_failed")),
        _ if !r.trained_voices => None,
        "sending" => Some(t("receivers.voice_sending")),
        "missing" => Some(tf("receivers.trained_voices_missing", &[("part", &t("components.training.name"))])),
        "old" => Some(t("receivers.trained_voices_old")),
        _ => None,
    }
}

fn trained_voices(s: &AppState, p: Palette, r: &Receiver) -> El {
    let (id, on) = (r.id.clone(), r.trained_voices);
    let label = t("receivers.trained_voices");
    kit::checkbox_if(&p, on, ready(s) && licensed(s), &label, move |s| set_trained_voices(s, &id, !on))
        .key(format!("receiver-trained-{}", r.id))
        .gap(8.0)
        .mt(6.0)
        .items_center()
        .help(tf("receivers.trained_voices_help", &[("part", &t("components.training.name"))]))
}

fn card_row(s: &AppState, p: Palette, card: &OtherCard) -> El {
    let used = s.receivers.list.receivers.iter().find(|r| r.address == card.address);
    let on = used.is_some_and(|r| r.on);
    let state = used.filter(|r| r.on).map(|r| match r.reason {
        Some(_) if !r.connected => t("receivers.card_failed"),
        _ => look_of(s, r).said,
    });
    let facts = [
        Some(card.name.clone()).filter(|n| !n.is_empty()),
        state,
        used.and_then(|r| made(&r.work)),
        used.and_then(|r| speed(&r.work)),
    ];
    let facts = facts.into_iter().flatten().collect::<Vec<_>>().join(" · ");
    let address = card.address.clone();
    let info = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(2.0)
        .child(text(t("receivers.card")).font(ty::LABEL).color(p.text))
        .child(text(facts).font(ty::CAPTION).color(p.text_dim).wrap());
    framed(p, address.clone()).child(info).child(switch(
        p,
        &format!("{address}-on"),
        &t("receivers.card"),
        on,
        ready(s),
        move |s| set_card_on(s, &address, !on),
    ))
}

fn demo(s: &mut AppState) {
    let other = |id: &str, name: &str, device: &str, made_s: f32, speed: f32| Receiver {
        id: id.into(),
        address: format!("mimvox://{id}:7862"),
        name: name.into(),
        on: true,
        trained_voices: true,
        connected: true,
        device: Some(device.into()),
        models: vec![ReceiverModel { id: "omnivoice".into(), status: "ready".into() }],
        busy: true,
        work: Work { doing: Some("speech".into()), made_s, speed: Some(speed) },
        ..Default::default()
    };
    s.receivers.list.receivers = vec![
        other("192.168.1.31", "Study", "NVIDIA GeForce RTX 3060", 1484.0, 2.13),
        other("192.168.1.32", "Workshop", "AMD Radeon RX 9070 XT", 2210.0, 3.06),
    ];
    s.receivers.list.here = Work { doing: Some("voice".into()), made_s: 312.0, speed: Some(0.84) };
}

fn scene_empty_code(s: &mut AppState) {
    scene_empty(s);
    super::receiver::demo_code(s);
}

fn scene_empty(s: &mut AppState) {
    super::settings::scene_receivers(s);
    licence::demo(s, true, true);
}

fn scene_two(s: &mut AppState) {
    scene_empty(s);
    demo(s);
    let idle = &mut s.receivers.list.receivers[1];
    (idle.busy, idle.work.doing, idle.work.speed) = (false, Some("waiting".into()), None);
}

fn scene_trained_voices(s: &mut AppState) {
    scene_two(s);
    s.receivers.list.receivers[0].converting = Some("ready".into());
    s.receivers.list.receivers[1].converting = Some("no_accent".into());
}

fn scene_working(s: &mut AppState) {
    scene_empty(s);
    demo(s);
}

fn broken(s: &mut AppState, reason: &str) {
    scene_two(s);
    let r = &mut s.receivers.list.receivers[1];
    (r.connected, r.device, r.work, r.reason) = (false, None, Work::default(), Some(reason.into()));
}

fn scene_unreachable(s: &mut AppState) {
    broken(s, "unreachable");
}

fn scene_closed(s: &mut AppState) {
    broken(s, "closed");
}

fn scene_firewall(s: &mut AppState) {
    broken(s, "firewall");
}

fn scene_silent(s: &mut AppState) {
    broken(s, "silent");
}

fn scene_no_way(s: &mut AppState) {
    broken(s, "no_way");
}

fn scene_no_server(s: &mut AppState) {
    broken(s, "no_server");
}

/// Added by its code, and never reached yet.
fn scene_code(s: &mut AppState) {
    broken(s, "unreachable");
    super::receiver::demo_code(s);
    let r = &mut s.receivers.list.receivers[1];
    (r.address, r.name) = Default::default();
}

fn scene_not_allowed(s: &mut AppState) {
    broken(s, "not_allowed");
}

fn scene_wrong_code(s: &mut AppState) {
    broken(s, "refused");
}

fn scene_other_version(s: &mut AppState) {
    broken(s, "protocol");
}

fn scene_in_use(s: &mut AppState) {
    broken(s, "busy");
    s.receivers.list.receivers[1].by = Some("Olena's laptop".into());
}

fn scene_bad_address(s: &mut AppState) {
    scene_empty(s);
    s.receivers.address = TextEdit::new("mimvox://192.168.1.31:7862");
    add(s);
}

fn scene_remove(s: &mut AppState) {
    scene_two(s);
    s.receivers.confirm_remove = Some(s.receivers.list.receivers[0].id.clone());
}

fn scene_card(s: &mut AppState) {
    scene_two(s);
    let address = format!("{CARD}1");
    let list = &mut s.receivers.list;
    list.cards = vec![OtherCard { address: address.clone(), name: "NVIDIA GeForce RTX 3060".into() }];
    list.receivers[1].address = address;
}

fn scene_no_model(s: &mut AppState) {
    scene_two(s);
    let own = |id: &str, name: &str| protocol::SpeechModel { id: id.into(), name: name.into(), ..Default::default() };
    s.shell.speech_models = vec![own("voxcpm", "VoxCPM2"), own("zonos", "ZONOS3-Mini")];
    s.receivers.list.receivers[1].models = vec![ReceiverModel { id: "omnivoice".into(), status: "ready".into() }];
}

fn scene_no_licence(s: &mut AppState) {
    super::settings::scene_receivers(s);
    licence::demo_none(s);
}

/// The licence is here, and Commercial mode is off.
fn scene_switched_off(s: &mut AppState) {
    scene_two(s);
    licence::demo(s, true, false);
    for r in &mut s.receivers.list.receivers {
        (r.connected, r.busy, r.reason) = (false, false, Some("needs_licence".into()));
    }
}

fn scene_helped(s: &mut AppState, scene: &str) {
    let (_, apply) = super::all_scenes().iter().find(|(name, _)| *name == scene).unwrap();
    apply(s);
    demo(s);
    s.receivers.helping = others(s).map(|r| r.id.clone()).collect();
}

/// Who made which part of the read audio, and how fast; together as much as the book says.
fn scene_book_with(s: &mut AppState, n: usize) {
    scene_read_by(s, n, super::book::scene_three_of_ten);
}

/// This computer has too little memory, and the one that helped is gone.
fn scene_book_short(s: &mut AppState) {
    scene_read_by(s, 1, super::book::scene_next_of_ten);
    super::book::waits_for_memory(s, 180.0);
    (s.receivers.list.here.doing, s.receivers.list.here.speed) = (Some("memory".into()), None);
    for r in &mut s.receivers.list.receivers {
        (r.connected, r.reason, r.busy) = (false, Some("unreachable".into()), false);
        (r.work.doing, r.work.speed) = (None, None);
    }
    s.receivers.crew.clear();
    settle(s, Instant::now());
}

fn scene_read_by(s: &mut AppState, n: usize, book: fn(&mut AppState)) {
    book(s);
    licence::demo(s, true, true);
    demo(s);
    let book = s.book.licensed_demo();
    let kind = s.receivers.list.receivers[0].clone();
    let list = &mut s.receivers.list.receivers;
    for (i, name) in ["Attic", "Olena's laptop", "Living room", "Office"].into_iter().enumerate() {
        list.push(Receiver { id: format!("192.168.1.{}", 40 + i), name: name.into(), ..kind.clone() });
    }
    list.truncate(n);
    let parts: &[(&str, f32, f32)] = match n {
        1 => &[("speech", 0.3, 1.0), ("speech", 0.7, 2.4)],
        2 => &[("voice", 0.15, 0.3), ("speech", 0.36, 1.2), ("speech", 0.49, 2.0)],
        _ => &[
            ("voice", 0.08, 0.4),
            ("speech", 0.22, 0.9),
            ("speech", 0.32, 1.1),
            ("waiting", 0.12, 0.0),
            ("", 0.06, 0.0),
            ("loading", 0.0, 0.0),
            ("speech", 0.2, 1.0),
        ],
    };
    let (audio, all) = book;
    let sum: f32 = parts.iter().map(|part| part.2).sum();
    let work = |(doing, part, speed): (&str, f32, f32)| Work {
        doing: Some(doing.to_owned()).filter(|doing| !doing.is_empty()),
        made_s: audio * part,
        speed: (speed > 0.0).then_some(speed / sum * all),
    };
    s.receivers.list.here = work(parts[0]);
    for (r, part) in s.receivers.list.receivers.iter_mut().zip(&parts[1..]) {
        (r.work, r.busy) = (work(*part), !["", "waiting"].contains(&part.0));
        if part.0.is_empty() {
            (r.connected, r.reason) = (false, Some("unreachable".into()));
        }
    }
    s.receivers.helping = others(s).filter(|r| r.connected).map(|r| r.id.clone()).collect();
    settle(s, Instant::now());
}

fn scene_book_open(s: &mut AppState) {
    scene_book_with(s, 6);
    s.receivers.crew_open = true;
}

pub(in crate::ui) fn scene_queue(s: &mut AppState) {
    scene_helped(s, "queue_mixed");
}

pub(in crate::ui) fn scene_queue_edits(s: &mut AppState) {
    scene_helped(s, "queue_edits");
}
pub(in crate::ui) fn scene_queue_books(s: &mut AppState) {
    scene_helped(s, "queue_books");
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("receivers_empty", scene_empty),
        ("receivers_empty_code", scene_empty_code),
        ("receivers_two", scene_two),
        ("receivers_trained_voices", scene_trained_voices),
        ("receivers_working", scene_working),
        ("receivers_unreachable", scene_unreachable),
        ("receivers_closed", scene_closed),
        ("receivers_firewall", scene_firewall),
        ("receivers_silent", scene_silent),
        ("receivers_no_way", scene_no_way),
        ("receivers_no_server", scene_no_server),
        ("receivers_code", scene_code),
        ("receivers_not_allowed", scene_not_allowed),
        ("receivers_wrong_code", scene_wrong_code),
        ("receivers_other_version", scene_other_version),
        ("receivers_in_use", scene_in_use),
        ("receivers_bad_address", scene_bad_address),
        ("receivers_remove", scene_remove),
        ("receivers_card", scene_card),
        ("receivers_no_model", scene_no_model),
        ("receivers_no_licence", scene_no_licence),
        ("receivers_switched_off", scene_switched_off),
        ("receivers_speak", |s| scene_helped(s, "speak_generating")),
        ("receivers_book", |s| scene_helped(s, "book_generating")),
        ("receivers_book_one", |s| scene_book_with(s, 1)),
        ("receivers_book_two", |s| scene_book_with(s, 2)),
        ("receivers_book_short", scene_book_short),
        ("receivers_book_next", |s| scene_read_by(s, 1, super::book::scene_next_of_ten)),
        ("receivers_book_six", |s| scene_book_with(s, 6)),
        ("receivers_book_open", scene_book_open),
        ("receivers_queue", scene_queue),
        ("receivers_queue_books", scene_queue_books),
        ("receivers_queue_edits", scene_queue_edits),
        ("receivers_dub", |s| scene_helped(s, "redub_rendering")),
    ]
}

#[cfg(test)]
pub(super) const ASKED: &[shell::Asked] = &[
    shell::Asked {
        what: "the other computers",
        ask: |s| s.receivers.list_req = Some(7),
        asks: |s| s.receivers.list_req.is_some(),
        waits: None,
    },
    shell::Asked {
        what: "a computer to add",
        ask: |s| s.receivers.add_req = Some((7, String::new())),
        asks: |s| s.receivers.add_req.is_some(),
        waits: None,
    },
    shell::Asked {
        what: "a change of the other computers",
        ask: |s| s.receivers.change_req = Some(7),
        asks: |s| s.receivers.change_req.is_some(),
        waits: None,
    },
];

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::{queue, speak};
    use serde_json::{Value, json};

    fn running() -> AppState {
        let mut s = AppState::default();
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        s.shell.asked = Some(Vec::new());
        licence::demo(&mut s, true, true);
        s
    }

    #[test]
    #[cfg(feature = "receivers")]
    fn what_was_read_before_is_not_in_the_figures_of_a_reading() {
        let texts = |scene: fn(&mut AppState)| {
            let mut s = AppState::default();
            scene(&mut s);
            let b = s.book.project.as_ref().unwrap().now();
            let earlier = pieces(&s, Palette::new(), b.totals.audio_s).unwrap().iter().any(|p| p.2.contains("earlier"));
            (crate::ui::language_tests::texts(s), earlier)
        };
        let (said, earlier) = texts(|s| scene_read_by(s, 1, crate::ui::book::scene_next_of_ten));
        for shown in ["Chapter 1 of 1 · 33%", "1 of 10", "1,900", "~17 min"] {
            assert!(said.iter().any(|text| text.replace('\u{a0}', " ") == shown), "{shown}: {said:?}");
        }
        assert!(!earlier);
        let (said, _) = texts(|s| scene_read_by(s, 1, crate::ui::book::scene_three_of_ten));
        assert!(said.iter().any(|text| text.starts_with("Chapter 3 of 3")), "{said:?}");
    }

    fn list(s: &AppState) -> Value {
        serde_json::to_value(&s.receivers.list).unwrap()
    }

    fn event(s: &mut AppState, data: Value) {
        on_engine(s, &EngineMsg::Event(protocol::Event { event: "receivers".into(), job: None, data }));
    }

    fn refused(id: u64, reason: &str) -> EngineMsg {
        let mut e = protocol::EngineError::new("bad_request", "no");
        e.reason = Some(reason.into());
        EngineMsg::Response { id, result: Err(e) }
    }

    #[test]
    #[cfg(feature = "receivers")]
    fn a_wrong_line_is_told_at_once_and_a_right_one_is_asked_for() {
        let mut s = running();
        for (line, said) in [
            ("http://192.168.1.31", "receivers.not_address"),
            ("mimvox-card://1", "receivers.not_address"),
            ("mimvox://192.168.1.31:7862", "receivers.no_code"),
            ("mimvox://192.168.1.31:7862/01234", "receivers.bad_code"),
        ] {
            s.receivers.address = TextEdit::new(line);
            add(&mut s);
            assert_eq!(s.receivers.error.as_ref().unwrap().1.get(), t(said), "{line}");
        }
        assert!(s.shell.asked.as_ref().unwrap().is_empty());
        let line = "mimvox://192.168.1.31:7862/01234-56789-ABCDE-FGHJK-MNPQRS";
        s.receivers.address = TextEdit::new(format!(" {line} "));
        add(&mut s);
        add(&mut s);
        assert_eq!(s.shell.asked, Some(vec![("receivers.add".into(), json!({ "address": line }))]));
        on_engine(&mut s, &refused(1, "address"));
        assert_eq!(s.receivers.error.as_ref().unwrap().1.get(), t("receivers.not_address"));
        assert!(!s.receivers.address.text.is_empty(), "it can be corrected");
        add(&mut s);
        let answer = json!({ "receivers": [{ "id": "a", "address": "mimvox://192.168.1.31:7862", "on": true }] });
        on_engine(&mut s, &EngineMsg::Response { id: 2, result: Ok(answer) });
        assert_eq!((s.receivers.address.text.as_str(), others(&s).count()), ("", 1));
    }

    #[test]
    #[cfg(feature = "receivers")]
    fn a_code_alone_is_taken_only_when_it_finds_its_computer() {
        let mut s = running();
        let code = "01234-56789-abcde-fghjk-mnpqrs";
        for (enough, line, said) in [
            (false, code, Some("receivers.not_address")),
            (false, &code[3..], Some("receivers.not_address")),
            (true, &code[3..], Some("receivers.bad_code_alone")),
            (true, "my-computer", Some("receivers.not_code_or_address")),
            (true, code, None),
        ] {
            assert_eq!(wrong(line, enough).map(|said| said.get()), said.map(t), "{line}");
        }
        s.receivers.address = TextEdit::new(code);
        add(&mut s);
        assert_eq!(s.receivers.error.as_ref().unwrap().1.get(), t("receivers.not_address"));
        super::super::receiver::demo_code(&mut s);
        add(&mut s);
        assert_eq!(s.shell.asked, Some(vec![("receivers.add".into(), json!({ "address": code }))]));
    }

    #[test]
    fn each_reason_says_what_to_do() {
        let mut s = running();
        let mut seen = BTreeSet::new();
        for (reason, names) in [
            ("unreachable", ""),
            ("closed", ""),
            ("firewall", "7862"),
            ("silent", "7862"),
            ("no_way", "7862"),
            ("no_server", ""),
            ("not_allowed", ""),
        ] {
            broken(&mut s, reason);
            let look = look_of(&s, &s.receivers.list.receivers[1]);
            let what = look.what.unwrap();
            assert!(what.contains(names) && !what.contains('{'), "{reason}: {what}");
            assert!(seen.insert(what), "{reason} says what another does");
        }
        scene_code(&mut s);
        let r = &s.receivers.list.receivers[1];
        assert!(seen.insert(look_of(&s, r).what.unwrap()), "a wrong code is a reason of its own");
        assert_eq!(called(r), t("receiver.other_computer"));
    }

    #[test]
    fn a_change_that_is_refused_goes_back() {
        let mut s = running();
        demo(&mut s);
        let before = list(&s);
        set_on(&mut s, "192.168.1.31", false);
        assert!(!s.receivers.list.receivers[0].on);
        on_engine(&mut s, &refused(1, "disk"));
        assert_eq!(s.shell.toasts.len(), 1);
        on_engine(&mut s, &EngineMsg::Response { id: 2, result: Ok(before) });
        assert!(s.receivers.list.receivers[0].on);
    }

    #[test]
    fn trained_voices_go_to_a_computer_until_it_is_turned_off() {
        let mut s = running();
        let other = json!({ "id": "a", "address": "mimvox://192.168.1.31:7862", "on": true, "trained_voices": true });
        s.receivers.list = serde_json::from_value(json!({ "receivers": [other] })).unwrap();
        assert!(s.receivers.list.receivers[0].trained_voices);
        let r =
            Receiver { connected: true, converting: Some("missing".into()), ..s.receivers.list.receivers[0].clone() };
        assert!(converts_here(&r).is_some());
        for (why, always) in [("no_accent", true), ("memory", true), ("failed", true), ("sending", false)] {
            let r = Receiver { converting: Some(why.into()), ..r.clone() };
            assert!(converts_here(&r).is_some(), "{why}");
            assert_eq!(converts_here(&Receiver { trained_voices: false, ..r }).is_some(), always, "{why}");
        }
        assert_eq!(converts_here(&Receiver { trained_voices: false, ..r }), None);
        set_trained_voices(&mut s, "a", false);
        assert!(!s.receivers.list.receivers[0].trained_voices);
        assert_eq!(s.shell.asked, Some(vec![("receivers.set".into(), json!({ "id": "a", "trained_voices": false }))]));
    }

    #[test]
    fn a_card_is_added_once_and_then_switched() {
        let mut s = running();
        set_card_on(&mut s, "mimvox-card://1", true);
        let card = json!({ "id": "c", "address": "mimvox-card://1", "on": true });
        on_engine(&mut s, &EngineMsg::Response { id: 1, result: Ok(json!({ "receivers": [card] })) });
        assert_eq!(others(&s).count(), 0, "it is not another computer");
        set_card_on(&mut s, "mimvox-card://1", false);
        let asked: Vec<_> = s.shell.asked.unwrap().into_iter().map(|(method, _)| method).collect();
        assert_eq!(asked, ["receivers.add", "receivers.set"]);
    }

    #[test]
    fn the_computers_counted_are_those_that_made_a_part_of_this_job() {
        let mut s = running();
        demo(&mut s);
        let state = list(&s);
        let with = |i: usize, blocks: u32| {
            let mut state = state.clone();
            state["receivers"][i]["blocks"] = blocks.into();
            state
        };
        event(&mut s, with(0, 1));
        assert_eq!(computers(&s), None, "nothing is being made");
        super::super::speak::scene_generating(&mut s);
        event(&mut s, with(0, 1));
        assert_eq!(computers(&s), None, "both are busy, with nothing done");
        event(&mut s, with(0, 2));
        assert_eq!(computers(&s), Some(tn("receivers.computers", 2, &[])));
        let mut lost = with(0, 2);
        lost["receivers"][0]["connected"] = false.into();
        event(&mut s, lost);
        assert_eq!(computers(&s), None);
        let mut card = with(1, 1);
        card["receivers"][1]["address"] = "mimvox-card://1".into();
        event(&mut s, card);
        assert_eq!(computers(&s), None, "a card of this computer");
        event(&mut s, with(1, 2));
        assert!(computers(&s).is_some());
        s.speak = Default::default();
        on_engine(&mut s, &EngineMsg::Response { id: 99, result: Ok(json!({})) });
        assert_eq!(computers(&s), None);
    }

    #[test]
    fn a_speed_reached_with_help_is_not_remembered_as_this_computers() {
        for address in ["mimvox://192.168.1.31:7862", "mimvox-card://1"] {
            let mut s = running();
            demo(&mut s);
            let mut state = list(&s);
            state["receivers"][0]["address"] = address.into();
            super::super::speak::scene_generating(&mut s);
            event(&mut s, state.clone());
            super::super::book::note_speed(&mut s, "alone".into(), 0.5);
            state["receivers"][0]["blocks"] = 1.into();
            event(&mut s, state.clone());
            state["receivers"][0]["connected"] = false.into();
            event(&mut s, state);
            super::super::book::note_speed(&mut s, "alone".into(), 0.1);
            super::super::book::note_speed(&mut s, "new".into(), 0.1);
            assert!((s.book.rates["alone"] - 0.5).abs() < 1e-4 && !s.book.rates.contains_key("new"), "{address}");
            s.speak = Default::default();
            on_engine(&mut s, &EngineMsg::Response { id: 99, result: Ok(json!({})) });
            super::super::book::note_speed(&mut s, "new".into(), 0.4);
            assert!(s.book.rates.contains_key("new"), "{address}");
        }
    }

    const PRESET: &str = "speak omnivoice Best v en 1";

    /// Two texts of 100 s of speech in the queue; `Study` has made a part of the first.
    fn queued() -> (AppState, Value) {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = running();
        demo(&mut s);
        for _ in 0..2 {
            let new = queue::New {
                kind: queue::Kind::Speak,
                text: "word ".repeat(260),
                voice_id: "v".into(),
                voice: "V".into(),
                lang: "en".into(),
                preset: PRESET.into(),
                params: json!({}),
                accent: None,
                away: None,
            };
            queue::add(&mut s, new);
        }
        assert!(queue::pump(&mut s));
        shell::engine_says(&mut s, &EngineMsg::Response { id: 1, result: Ok(json!({ "job": "job-1" })) });
        let mut state = list(&s);
        state["receivers"][0]["blocks"] = 1.into();
        event(&mut s, state.clone());
        assert_eq!(computers(&s).as_deref(), Some("2 computers"));
        (s, state)
    }

    fn done(s: &mut AppState, job: &str, elapsed_s: f32) {
        let data = json!({ "path": "/o/a.wav", "duration_s": 100.0, "elapsed_s": elapsed_s });
        let event = protocol::Event { event: "tts.done".into(), job: Some(job.into()), data };
        shell::engine_says(s, &EngineMsg::Event(event));
    }

    #[test]
    fn what_is_left_of_the_queue_follows_the_speed_with_help_while_the_help_is_there() {
        let (mut s, mut state) = queued();
        s.book.rates.insert(PRESET.into(), 6.0);
        done(&mut s, "job-1", 120.0);
        assert_eq!(computers(&s), None);
        assert_eq!(speak::queue_time(&s).as_deref(), Some("2\u{a0}min"));
        state["receivers"][0]["connected"] = false.into();
        event(&mut s, state.clone());
        assert_eq!(speak::queue_time(&s).as_deref(), Some("10\u{a0}min"));
        state["receivers"][0]["connected"] = true.into();
        event(&mut s, state);
        assert_eq!(speak::queue_time(&s).as_deref(), Some("2\u{a0}min"));
        assert_eq!(s.book.rates[PRESET], 6.0);
    }

    #[test]
    fn a_computer_that_goes_away_neither_fails_nor_pauses_the_queue() {
        let (mut s, mut state) = queued();
        state["receivers"][0]["connected"] = false.into();
        state["receivers"][0]["reason"] = "lost".into();
        event(&mut s, state);
        assert_eq!((s.queue.running(), s.queue.paused, computers(&s)), (Some(1), false, None));
        done(&mut s, "job-1", 120.0);
        assert!(queue::pump(&mut s));
        assert_eq!((s.queue.get(1).unwrap().status, s.queue.running()), (queue::Status::Done, Some(2)));
    }

    #[test]
    fn the_help_with_a_stopped_text_is_not_said_of_the_next_one() {
        let (mut s, _) = queued();
        speak::cancel(&mut s);
        assert!(queue::pump(&mut s));
        assert_eq!((s.queue.running(), computers(&s)), (Some(2), None));
        shell::engine_says(&mut s, &EngineMsg::Response { id: 3, result: Ok(json!({ "job": "job-2" })) });
        done(&mut s, "job-2", 50.0);
        assert_eq!(s.book.rates.get(PRESET), Some(&0.5), "it was made here alone");
    }

    #[test]
    fn the_help_with_a_stopped_text_is_not_said_of_the_book_after_it() {
        let (mut s, _) = queued();
        s.queue.remove(2);
        let book = queue::books::NewBook {
            step: queue::books::Step::Resume,
            id: Some("moby-1".into()),
            source: None,
            title: "Moby".into(),
            voice_id: "v".into(),
            voice: "V".into(),
            lang: "en".into(),
            preset: "book".into(),
            params: json!({ "id": "moby-1" }),
            chapters: None,
            audio_s: 100.0,
            awaits: Default::default(),
            numbers: Vec::new(),
        };
        let book = s.queue.put_book(book, 0.0);
        speak::cancel(&mut s);
        assert!(queue::pump(&mut s));
        assert_eq!((s.queue.running(), computers(&s)), (Some(book), None));
        super::super::book::note_speed(&mut s, "book".into(), 0.5);
        assert_eq!(s.book.rates.get("book"), Some(&0.5), "it was made here alone");
    }

    #[test]
    fn without_the_licence_the_section_shows_the_way_to_it_and_keeps_what_was_added() {
        let shown = |s: AppState| super::super::language_tests::texts(s);
        for (scene, button) in
            [(scene_no_licence as fn(&mut AppState), "licence.offer_see"), (scene_switched_off, "licence.turn_on")]
        {
            let mut s = AppState::default();
            scene(&mut s);
            s.shell.asked = Some(Vec::new());
            on_engine(&mut s, &EngineMsg::Ready(Box::default()));
            assert_eq!(s.shell.asked.as_ref().unwrap().len(), usize::from(offered(&s)));
            assert_eq!(summary(&s).is_empty(), licence::number(&s).is_none());
            let added = others(&s).next().is_some();
            let said = shown(s);
            assert_eq!(said.contains(&t("receivers.offer")) && said.contains(&t(button)), cfg!(feature = "receivers"));
            for sells in ["receivers.offer_title", "licence.offer_text"] {
                assert_eq!(said.contains(&t(sells)), !added && cfg!(feature = "receivers"));
            }
            assert_eq!(said.contains(&"Study".to_owned()), added && cfg!(feature = "receivers"));
            assert!(!said.contains(&t("receivers.add")));
        }
        let mut s = AppState::default();
        scene_empty(&mut s);
        let said = shown(s);
        assert!(!said.contains(&t("receivers.offer")));
        assert_eq!(said.contains(&t("receivers.add")), cfg!(feature = "receivers"));
    }

    #[test]
    fn the_way_to_the_licence_opens_the_dialog_of_the_app() {
        let mut s = AppState::default();
        scene_no_licence(&mut s);
        licence::choose(&mut s, true);
        assert!(licence::overlay(&s, Palette::new()).is_some() && !licensed(&s));
    }
}
