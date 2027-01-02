use super::api::{self, Status};
use super::awake;
use super::cloud::Kind;
use super::components::{Button, Tone, icon_button, icon_el, icons, segmented, status_dot, switch};
use super::shell::{self, EngineStatus};
use super::theme::{Palette, radius, ty};
use super::voices::kit;
use crate::engine::protocol::RedubMode;
use crate::i18n::{self, t, tf};
use crate::state::{AppState, Screen};
use mimvox_api::token::TokenSource;
use rune::{Color, El, ScrollSpec, Span, Tx, col, el, row, text};
use serde_json::{Value, json};
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Section {
    General,
    Modules,
    Receivers,
    /// With "Check a file", which is all of it in a build that takes no license.
    License,
    Api,
}

const ALL: [Section; 5] = [Section::General, Section::Modules, Section::Receivers, Section::License, Section::Api];

/// settings.json key of the section left open.
const SAVED_KEY: &str = "settings_section";
const KEEP_AWAKE: &str = "keep_awake";
const AUTOPLAY: &str = "autoplay";
const SIDE: &str = "side_panel";
const CHECK_KEY: &str = "settings-check";

impl Section {
    pub(super) fn key(self) -> &'static str {
        match self {
            Section::General => "settings-general",
            Section::Modules => "settings-modules",
            Section::Receivers => "settings-receivers",
            Section::License => "settings-license",
            Section::Api => "settings-api",
        }
    }

    fn name(self) -> &'static str {
        match self {
            Section::General => "general",
            Section::Modules => "modules",
            Section::Receivers => "receivers",
            Section::License => "licence",
            Section::Api => "api",
        }
    }
}

/// `None` is all folded; never saved (or unknown) is API.
fn from_saved(v: Option<&Value>) -> Option<Section> {
    match v.and_then(Value::as_str) {
        Some("none") => None,
        // Saved by 0.13.3 and older, where these were sections.
        Some("check") => Some(Section::License),
        Some("data") => Some(Section::General),
        Some(name) => ALL.into_iter().find(|s| s.name() == name).or(Some(Section::Api)),
        None => Some(Section::Api),
    }
}

fn to_saved(fold: Option<Section>) -> Value {
    json!(fold.map_or("none", Section::name))
}

pub struct SettingsState {
    keep_awake: bool,
    pub(super) autoplay: bool,
    /// The panels at the right of Speak and Edit are shown.
    pub(super) side: bool,
    pub open: bool,
    pub fold: Option<Section>,
    /// The section the person left open; Settings opens on it.
    pub last: Option<Section>,
    last_read: bool,
    /// The version of each of the cloud's consent texts that the user agreed to.
    pub(super) cloud_consent: HashMap<Kind, u32>,
    pub(super) last_dirty: bool,
}

impl SettingsState {
    pub(super) fn agreed_to(&self, kind: Kind) -> Option<u32> {
        self.cloud_consent.get(&kind).copied()
    }
}

impl Default for SettingsState {
    fn default() -> Self {
        SettingsState {
            keep_awake: true,
            autoplay: true,
            side: true,
            open: false,
            fold: None,
            last: Some(Section::Api),
            last_read: false,
            cloud_consent: HashMap::new(),
            last_dirty: false,
        }
    }
}

fn screen_module(s: &AppState) -> Option<&'static str> {
    match s.screen {
        Screen::Train => Some("training"),
        Screen::Redub => match s.redub.mode {
            RedubMode::Dub => Some("translation"),
            RedubMode::Convert => Some("training"),
            RedubMode::Tracks => Some("tracks"),
            _ => None,
        },
        _ => None,
    }
}

/// The list of modules, or a card that offers one.
pub fn shows_sizes(s: &AppState) -> bool {
    s.settings.open && s.settings.fold == Some(Section::Modules)
        || screen_module(s).is_some_and(|id| super::modules::status(s, id) == super::modules::Status::Missing)
            && s.shell.components.is_some()
}

fn needs_attention(s: &AppState) -> bool {
    (shell::models_missing(s) && !shell::speech_failed(s))
        || super::nomodel::is_on(s) && !super::cloud::usable(s)
        || screen_module(s).is_some_and(|id| super::modules::status(s, id) == super::modules::Status::Off)
}

/// On Modules when something needs attention (without forgetting the remembered section), else on the remembered one.
pub fn open(s: &mut AppState) {
    let which = if needs_attention(s) { Some(Section::Modules) } else { s.settings.last };
    show(s, which);
}

pub fn open_from_bar(s: &mut AppState, tx: &mut Tx) {
    open(s);
    show_check(s, tx);
}

/// A check that runs or has ended is what the section is opened for.
fn show_check(s: &AppState, tx: &mut Tx) {
    if s.settings.fold == Some(Section::License) && super::check::news(s).is_some() {
        tx.scroll_key_to(CHECK_KEY, 0.0);
    }
}

/// Opens the section for a file given to check.
pub(super) fn unfold_check(s: &mut AppState, tx: &mut Tx) {
    unfold(s, Some(Section::License));
    tx.scroll_key_to(CHECK_KEY, 0.0);
}

pub fn open_modules(s: &mut AppState, tx: &mut Tx) {
    show(s, Some(Section::Modules));
    tx.scroll_key_to(Section::Modules.key(), 0.0);
}

/// The section that has the credits with "Buy more".
pub fn open_credits(s: &mut AppState, tx: &mut Tx) {
    show(s, Some(Section::License));
    tx.scroll_key_to(Section::License.key(), 0.0);
}

fn show(s: &mut AppState, which: Option<Section>) {
    s.settings.open = true;
    s.settings.fold = which;
    super::modules::reset(s);
    super::receivers::reset(s);
    super::license::reset(s);
    super::relocate::measure_free(s);
    ask_credits(s);
}

fn ask_credits(s: &mut AppState) {
    if s.settings.open && s.settings.fold == Some(Section::License) {
        super::cloud::refresh(s);
    }
}

fn toggle(s: &mut AppState, which: Section) {
    unfold(s, (s.settings.fold != Some(which)).then_some(which));
}

pub(super) fn unfold(s: &mut AppState, fold: Option<Section>) {
    s.settings.fold = fold;
    s.settings.last = fold;
    s.settings.last_dirty = true;
    ask_credits(s);
}

fn switched_on(saved: &Value, key: &str) -> bool {
    saved.get(key).and_then(Value::as_bool).unwrap_or(true)
}

pub fn settle(s: &mut AppState) -> bool {
    if s.shell.scripted() {
        return false;
    }
    if !s.settings.last_read {
        s.settings.last_read = true;
        let saved = super::onboarding::read_settings();
        s.settings.keep_awake = switched_on(&saved, KEEP_AWAKE);
        s.settings.autoplay = switched_on(&saved, AUTOPLAY);
        s.settings.side = switched_on(&saved, SIDE);
        s.settings.last = from_saved(saved.get(SAVED_KEY));
        s.settings.cloud_consent = [Kind::Speak, Kind::Book, Kind::Dub, Kind::Train]
            .into_iter()
            .filter_map(|kind| Some((kind, saved.get(consent_key(kind))?.as_u64()?.try_into().ok()?)))
            .collect();
    }
    s.shell.work.update(s.settings.keep_awake, awake::acquire);
    if s.settings.last_dirty {
        s.settings.last_dirty = false;
        super::onboarding::save_setting(SAVED_KEY, to_saved(s.settings.last));
    }
    false
}

pub(super) fn close(s: &mut AppState) {
    s.settings.open = false;
    super::modules::reset(s);
    super::receivers::reset(s);
    super::license::reset(s);
    super::check::closed(s);
    s.api.confirm_new_token = false;
    s.api.token_shown = false;
}

pub fn overlay(s: &AppState, p: &Palette) -> Option<El> {
    if !s.settings.open {
        return None;
    }
    let p = *p;
    let head = row()
        .w_full()
        .gap(12.0)
        .center_y()
        .child(
            col()
                .grow(1.0)
                .min_w(0.0)
                .gap(2.0)
                .child(text(t("settings.title")).font(ty::TITLE).color(p.text))
                .child(text(t("settings.subtitle")).font(ty::CAPTION).color(p.text_dim).wrap()),
        )
        .child(icon_button(p, "settings-close", &icons::CLOSE, &t("settings.close"), close));
    let fold = |which: Section, title: &str, summary: String, content: fn(&AppState, Palette) -> El| {
        let open = s.settings.fold == Some(which);
        col()
            .key(which.key())
            .w_full()
            .gap(14.0)
            .padding(12.0)
            .radius(radius::CONTROL)
            .fill(p.well)
            .border(1.0, p.well_rim)
            .child(fold_row(p, title, &summary, open, which))
            .children(open.then(|| content(s, p)))
    };
    let license = if super::license::available(s) {
        let summary = [Some(super::license::summary(s)), super::check::news(s)];
        let summary = summary.into_iter().flatten().collect::<Vec<_>>().join(" · ");
        fold(Section::License, &t("license.section"), summary, license_section)
    } else {
        fold(Section::License, &t("check.title"), super::check::summary(s), super::check::section)
    };
    let everything = !super::receiver::on(s);
    let receivers = super::receivers::offered(s).then(|| {
        fold(Section::Receivers, &t("receivers.title"), super::receivers::summary(s), super::receivers::section)
    });
    let body = col()
        .key("settings-list")
        .w_full()
        .shrink()
        .min_h(0.0)
        .gap(12.0)
        .scroll(ScrollSpec { stick_bottom: false })
        .scroll_edge_fade(12.0)
        .child(fold(Section::General, &t("settings.general"), general_summary(s), general_section))
        .child(fold(Section::Modules, &t("settings.modules"), super::modules::summary(s), super::modules::section))
        .children(receivers)
        .children(everything.then(|| super::check::drops(s, p, license)))
        .children(everything.then(|| fold(Section::Api, "API", api_summary(s), api_section)));
    #[cfg(feature = "appstore")]
    let body = body.child(super::legal::card(p));
    let card = col()
        .key("settings-dialog")
        .w(720.0)
        .shrink()
        .min_h(0.0)
        .padding(22.0)
        .gap(12.0)
        .radius(radius::PANEL)
        .fill(rune::oklcha(0.2, 0.03, 255.0, 1.0))
        .border_gradient(1.0, p.rim_top, p.rim_bottom)
        .shadow(18.0, 50.0, p.shadow)
        .on_press(|_: &mut AppState| {})
        .child(head)
        .child(engine_line(s, p))
        .child(body);
    let scrim = el().key("settings-scrim").pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0)).on_press(close);
    let mut layer = col()
        .key("settings-layer")
        .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
        .padding(24.0)
        .center()
        .fill(Color::BLACK.alpha(0.55))
        .child(scrim)
        .child(card);
    if s.api.notice_open {
        layer = layer.child(notice(p, s));
    }
    Some(layer)
}

fn general_summary(s: &AppState) -> String {
    let awake = if s.settings.keep_awake { t("settings.summary_awake") } else { t("settings.summary_sleep") };
    let play = if s.settings.autoplay { t("settings.summary_autoplay") } else { t("settings.summary_silent") };
    format!("{} · {awake} · {play}", i18n::lang().name())
}

fn save_switch(s: &AppState, key: &str, on: bool) {
    if !s.shell.scripted() {
        super::onboarding::save_setting(key, json!(on));
    }
}

pub(super) fn set_side(s: &mut AppState, on: bool) {
    s.settings.side = on;
    save_switch(s, SIDE, on);
}

fn consent_key(kind: Kind) -> &'static str {
    match kind {
        Kind::Speak => "cloud_consent",
        Kind::Book => "cloud_consent_book",
        Kind::Dub => "cloud_consent_dub",
        Kind::Train => "cloud_consent_train",
    }
}

pub(super) fn agree_to_cloud(s: &mut AppState, kind: Kind, version: u32) {
    s.settings.cloud_consent.insert(kind, version);
    if !s.shell.scripted() {
        super::onboarding::save_setting(consent_key(kind), json!(version));
    }
}

pub(super) fn set_autoplay(s: &mut AppState, on: bool) {
    s.settings.autoplay = on;
    save_switch(s, AUTOPLAY, on);
    super::queue::listen::on_autoplay(s);
}

/// A part of a section under its own heading.
fn part(p: Palette, key: &'static str, title: &str, content: El) -> El {
    col()
        .key(key)
        .w_full()
        .gap(10.0)
        .child(el().w_full().h(1.0).fill(p.well_rim))
        .child(el().px(6.0).pt(4.0).child(text(title.to_owned()).font(ty::LABEL).color(p.text)))
        .child(content)
}

fn license_section(s: &AppState, p: Palette) -> El {
    let check = part(p, CHECK_KEY, &t("check.title"), super::check::section(s, p));
    col().w_full().gap(14.0).child(super::license::section(s, p)).child(check)
}

fn general_section(s: &AppState, p: Palette) -> El {
    let awake = switch(p, "keep-awake", &t("settings.awake"), s.settings.keep_awake, true, |s: &mut AppState| {
        s.settings.keep_awake = !s.settings.keep_awake;
        save_switch(s, KEEP_AWAKE, s.settings.keep_awake);
    });
    let autoplay = switch(p, "autoplay", &t("settings.autoplay"), s.settings.autoplay, true, |s: &mut AppState| {
        set_autoplay(s, !s.settings.autoplay);
    });
    let switches = col()
        .w_full()
        .gap(16.0)
        .px(6.0)
        .pb(6.0)
        // As high as its title: the chip is taller and would widen the gap below.
        .child(setting_row(p, &t("language.choose"), "", shell::language_chip(s, p)).h(17.0))
        .child(setting_row(p, &t("settings.awake"), &t("settings.awake_detail"), awake))
        .child(setting_row(p, &t("settings.autoplay"), &t("settings.autoplay_detail"), autoplay));
    let data = part(p, "settings-data", &t("settings.data"), super::relocate::section(s, &p));
    col().key("general-section").w_full().gap(14.0).child(switches).child(data)
}

fn fold_row(p: Palette, title: &str, summary: &str, open: bool, which: Section) -> El {
    row()
        .key(format!("{}-fold", which.key()))
        .role("button")
        .label(title.to_owned())
        .w_full()
        .gap(10.0)
        .center_y()
        .px(6.0)
        .py(6.0)
        .radius(radius::CONTROL)
        .hover(p.glass_hover)
        .focusable(true)
        .on_press_tx(move |s: &mut AppState, tx| {
            toggle(s, which);
            show_check(s, tx);
        })
        .child(text(title.to_owned()).font(ty::LABEL).color(p.text).a11y_hidden())
        .child(text(summary.to_owned()).font(ty::CAPTION).color(p.text_dim).grow(1.0).min_w(0.0).wrap().a11y_hidden())
        .child(icon_el(&icons::CHEVRON_DOWN, 12.0, p.text_dim).rotate(if open { std::f32::consts::PI } else { 0.0 }))
}

fn engine_line(s: &AppState, p: Palette) -> El {
    let look = shell::engine_look(s);
    let (summary, facts) = shell::engine_details(s);
    let info = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(2.0)
        .child(text(look.label.clone()).font(ty::LABEL).color(p.text))
        .child(text(summary).font(ty::CAPTION).color(p.text_dim).wrap())
        .children((!facts.is_empty()).then(|| text(facts.join(" · ")).font(ty::CAPTION).color(p.text_faint).wrap()));
    row()
        .key("settings-engine")
        .role("status")
        .label(tf("settings.engine", &[("state", &look.label)]))
        .w_full()
        .gap(12.0)
        .padding(12.0)
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
        .child(el().pt(5.0).child(status_dot(p, look.tone, look.pulse)))
        .child(info)
        .children(look.retry.then(|| {
            Button::new(t("settings.retry"))
                .small()
                .icon(&icons::REFRESH)
                .key("settings-engine-retry")
                .on_press(shell::restart_engine)
                .build(p)
        }))
}

fn api_summary(s: &AppState) -> String {
    if !s.api.prefs.on {
        return t("api.summary_off");
    }
    match &s.api.status {
        _ if api::blocked(s).is_some() => t("api.summary_blocked"),
        Status::Listening(addr) => tf("api.summary_on", &[("url", &api::url(s, *addr))]),
        Status::Failed(_) => t("api.summary_failed"),
        Status::Starting | Status::Off => t("api.summary_starting"),
    }
}

pub(super) fn setting_row(p: Palette, title: &str, detail: &str, control: El) -> El {
    row()
        .w_full()
        .gap(16.0)
        .center_y()
        .child(
            col().grow(1.0).min_w(0.0).gap(2.0).child(text(title.to_owned()).font(ty::LABEL).color(p.text)).children(
                (!detail.is_empty()).then(|| text(detail.to_owned()).font(ty::CAPTION).color(p.text_dim).wrap()),
            ),
        )
        .child(control)
}

fn status_line(s: &AppState, p: Palette) -> Option<El> {
    let prefs = s.api.prefs;
    if !prefs.on {
        return None;
    }
    let (tone, msg) = if let Some(why) = api::blocked(s) {
        (Tone::Warning, why)
    } else if let Some(e) = s.api.token_error.as_ref().filter(|_| prefs.needs_token()) {
        (Tone::Danger, e.clone())
    } else {
        match &s.api.status {
            Status::Listening(addr) => (Tone::Success, tf("api.listening", &[("url", &api::url(s, *addr))])),
            Status::Failed(e) => (Tone::Danger, e.get()),
            Status::Starting | Status::Off => (Tone::Neutral, t("api.starting")),
        }
    };
    Some(kit::notice(&p, tone, &msg).key("api-status"))
}

fn api_section(s: &AppState, p: Palette) -> El {
    let prefs = s.api.prefs;
    let mut c = col().key("api-section").w_full().gap(16.0).px(6.0).pb(6.0);
    c = c.child(setting_row(
        p,
        &t("api.turn_on"),
        &t("api.turn_on_detail"),
        switch(p, "api-on", &t("api.turn_on"), prefs.on, true, move |s: &mut AppState| api::set_on(s, !prefs.on)),
    ));
    c = c.child(docs_row(s, p));
    c = c.children(status_line(s, p));

    let address = segmented(
        p,
        "api-address",
        &[&t("api.this_computer"), &t("api.local_network")],
        usize::from(prefs.lan),
        |s: &mut AppState, i| api::set_lan(s, i == 1),
    );
    c =
        c.child(
            col().w_full().gap(8.0).child(text(t("api.address")).font(ty::LABEL).color(p.text)).child(
                row().w_full().gap(10.0).center_y().child(address).child(el().grow(1.0)).child(port_field(s, p)),
            ),
        );
    if let Some(e) = &s.api.port_error {
        c = c.child(text(e.get()).key("api-port-error").font(ty::CAPTION).color(p.bad));
    }
    c = c.child(token_block(s, p));

    let (require_detail, require_on) = if prefs.lan {
        (t("api.require_lan"), true)
    } else {
        if prefs.require_token { (t("api.require_on"), true) } else { (t("api.require_off"), false) }
    };
    c = c.child(setting_row(
        p,
        &t("api.require"),
        &require_detail,
        switch(p, "api-require-token", &t("api.require"), require_on, !prefs.lan, move |s: &mut AppState| {
            api::set_require_token(s, !require_on)
        }),
    ));
    c.child(text(tf("api.hint", &[("url", &hint_url(s))])).key("api-hint").font(ty::CAPTION).color(p.text_faint).wrap())
}

fn docs_row(s: &AppState, p: Palette) -> El {
    let prefs = s.api.prefs;
    let listening = match &s.api.status {
        Status::Listening(addr) if prefs.on => Some(*addr),
        _ => None,
    };
    let url = api::docs_url(s, listening.unwrap_or(prefs.addr()));
    let detail = match listening {
        Some(_) => t("api.docs_on"),
        None if !prefs.on => t("api.docs_off"),
        None => t("api.docs_wait"),
    };
    let ink = if listening.is_some() { p.accent } else { p.text_faint };
    let link = row()
        .key("api-docs-link")
        .gap(6.0)
        .center_y()
        .child(
            text(url.clone())
                .font(ty::LABEL)
                .color(ink)
                .spans(vec![Span::new(0, url.len()).underline(ink.alpha(0.7))])
                .a11y_hidden(),
        )
        .child(icon_el(&icons::OPEN, 14.0, ink));
    let link = match listening {
        Some(_) => link
            .href(url.clone())
            .label(tf("api.docs_open", &[("url", &url)]))
            .help(t("api.docs_browser"))
            .focusable(true)
            .cursor(rune::Cursor::Pointer),
        None => link.role("link").label(tf("api.docs_link", &[("url", &url)])).disabled(true),
    };
    setting_row(p, &t("api.docs"), &detail, link)
}

fn hint_url(s: &AppState) -> String {
    match &s.api.status {
        Status::Listening(addr) => api::url(s, *addr),
        _ => api::url(s, s.api.prefs.addr()),
    }
}

fn port_field(s: &AppState, p: Palette) -> El {
    let edit = &s.api.port;
    let invalid = s.api.port_error.is_some();
    let well = row()
        .key("api-port-well")
        .w(96.0)
        .h(34.0)
        .px(12.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(
            1.0,
            if invalid {
                p.bad.alpha(0.8)
            } else if edit.focused {
                p.accent.alpha(0.8)
            } else {
                p.well_rim
            },
        )
        .child(
            rune::text_input(edit, ty::BODY)
                .key("api-port")
                .label(t("api.port"))
                .single_line()
                .w_full()
                .color(p.text)
                .placeholder(api::DEFAULT_PORT.to_string(), p.text_faint)
                .caret(p.accent, p.accent.alpha(0.35))
                .on_edit(|s: &mut AppState| &mut s.api.port)
                .on_submit(|s: &mut AppState, _| api::apply_port(s)),
        );
    let mut r = row().gap(8.0).center_y().child(text(t("api.port")).font(ty::LABEL).color(p.text_dim)).child(well);
    if api::port_dirty(s) {
        r = r.child(Button::new(t("api.port_apply")).small().key("api-port-apply").on_press(api::apply_port).build(p));
    }
    r
}

fn token_block(s: &AppState, p: Palette) -> El {
    let from_env = api::token_from_env(s);
    let token = s.api.token.as_ref().map(|(t, _)| t.as_str());
    let shown = match token {
        Some(t) if s.api.token_shown => t.to_owned(),
        Some(t) => "•".repeat(t.chars().count().min(32)),
        None => s.api.token_error.clone().unwrap_or_else(|| t("api.no_token")),
    };
    let value = row()
        .key("api-token-value")
        .grow(1.0)
        .min_w(0.0)
        .h(34.0)
        .px(12.0)
        .center_y()
        .radius(radius::CONTROL)
        .fill(p.well)
        .border(1.0, p.well_rim)
        .child(text(shown).font(ty::NUM).color(if token.is_some() { p.text } else { p.text_faint }).truncate());
    let has = token.is_some();
    let buttons = row()
        .gap(6.0)
        .center_y()
        .child(
            Button::new(if s.api.token_shown { t("api.hide") } else { t("api.show") })
                .small()
                .key("api-token-show")
                .disabled(!has)
                .on_press(|s| s.api.token_shown = !s.api.token_shown)
                .build(p),
        )
        .child(
            Button::new(t("api.copy"))
                .small()
                .key("api-token-copy")
                .disabled(!has)
                .on_press_tx(api::copy_token)
                .build(p),
        )
        .child(
            Button::new(t("api.new_token"))
                .small()
                .icon(&icons::REFRESH)
                .key("api-token-new")
                .disabled(from_env)
                .on_press(|s| s.api.confirm_new_token = true)
                .build(p),
        );
    let source = match &s.api.token {
        Some((_, TokenSource::Env)) => tf("api.token_env", &[("var", &mimvox_api::token::TOKEN_ENV)]),
        Some((_, TokenSource::File(path))) => tf("api.token_file", &[("path", &path.display())]),
        None => String::new(),
    };
    let mut c = col()
        .key("api-token")
        .w_full()
        .gap(8.0)
        .child(text(t("api.token")).font(ty::LABEL).color(p.text))
        .child(row().w_full().gap(10.0).center_y().child(value).child(buttons));
    if s.api.confirm_new_token {
        c = c.child(
            row()
                .key("api-token-confirm")
                .w_full()
                .gap(8.0)
                .center_y()
                .padding(10.0)
                .radius(radius::CONTROL)
                .fill(p.warn.alpha(0.1))
                .border(1.0, p.warn.alpha(0.35))
                .child(text(t("api.new_token_ask")).font(ty::BODY).color(p.text).wrap().grow(1.0).min_w(0.0))
                .child(
                    Button::new(t("api.keep"))
                        .small()
                        .key("api-token-keep")
                        .on_press(|s| s.api.confirm_new_token = false)
                        .build(p),
                )
                .child(
                    Button::new(t("api.new_token"))
                        .small()
                        .danger()
                        .key("api-token-new-yes")
                        .on_press(api::new_token)
                        .build(p),
                ),
        );
    }
    if !source.is_empty() {
        c = c.child(text(source).key("api-token-source").font(ty::CAPTION).color(p.text_faint).wrap());
    }
    c
}

pub(super) fn point(p: Palette, said: &str) -> El {
    row()
        .w_full()
        .gap(10.0)
        .items_start()
        .child(el().size(5.0, 5.0).radius(2.5).fill(p.text_dim).mt(7.0))
        .child(text(said.to_owned()).font(ty::BODY).color(p.text).wrap().grow(1.0).min_w(0.0))
}

fn notice(p: Palette, s: &AppState) -> El {
    let card = col()
        .key("api-notice")
        .role("dialog")
        .label(t("api.notice_title"))
        .w(520.0)
        .padding(22.0)
        .gap(12.0)
        .radius(radius::PANEL)
        .fill(rune::oklcha(0.21, 0.03, 255.0, 1.0))
        .border_gradient(1.0, p.rim_top, p.rim_bottom)
        .shadow(18.0, 50.0, p.shadow)
        .on_press(|_: &mut AppState| {})
        .child(text(t("api.notice_title")).font(ty::TITLE).color(p.text))
        .child(point(p, &t("api.notice_own")))
        .children(super::license::makes_personal(s).then(|| point(p, &t("api.notice_license"))))
        .child(point(p, &t("api.notice_reach")))
        .child(
            row()
                .w_full()
                .gap(8.0)
                .justify_end()
                .child(Button::new(t("api.cancel")).key("api-notice-cancel").on_press(api::decline_notice).build(p))
                .child(
                    Button::new(t("api.notice_ok"))
                        .primary()
                        .icon(&icons::POWER)
                        .key("api-notice-ok")
                        .on_press(api::accept_notice)
                        .build(p),
                ),
        );
    let scrim =
        el().key("api-notice-scrim").pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0)).on_press(api::decline_notice);
    el().key("api-notice-layer")
        .pin(Some(0.0), Some(0.0), Some(0.0), Some(0.0))
        .center()
        .fill(Color::BLACK.alpha(0.4))
        .child(scrim)
        .child(card)
}

pub(super) fn demo_state(s: &mut AppState) {
    super::speak::scene_idle(s);
    super::relocate::demo(s);
    super::modules::demo(s);
    s.api.prefs_read = true;
    s.api.token = Some((
        "q3Vt0bWm9xR2kLs7YdFh4NcJ8uPzA1eGiOwT6yHrBvE".into(),
        TokenSource::File(s.shell.data_dir.join("api/token")),
    ));
}

fn demo(s: &mut AppState) {
    demo_state(s);
    open(s);
}

fn with_engine(s: &mut AppState, engine: EngineStatus) {
    demo_state(s);
    s.shell.set_engine(engine);
    open(s);
}

fn scene_engine_ready(s: &mut AppState) {
    demo(s);
}

fn scene_engine_starting(s: &mut AppState) {
    with_engine(s, EngineStatus::Starting { since: 0.0 });
}

fn scene_engine_stopped(s: &mut AppState) {
    with_engine(s, EngineStatus::Stopped { code: Some(1), detail: Default::default() });
}

fn scene_engine_models_missing(s: &mut AppState) {
    with_engine(s, super::speak::models_missing());
}

fn scene_remembered_data(s: &mut AppState) {
    demo_state(s);
    s.settings.last = from_saved(Some(&json!("data")));
    open(s);
}

fn listening(s: &mut AppState, lan: bool) {
    demo(s);
    s.api.prefs.on = true;
    s.api.prefs.notice_seen = true;
    s.api.prefs.lan = lan;
    s.api.lan_ip = Some(std::net::IpAddr::V4(std::net::Ipv4Addr::new(192, 168, 1, 23)));
    s.api.status = Status::Listening(s.api.prefs.addr());
}

fn scene_off(s: &mut AppState) {
    demo(s);
}

fn scene_on(s: &mut AppState) {
    listening(s, false);
}

fn scene_lan(s: &mut AppState) {
    listening(s, true);
    s.api.token_shown = true;
}

fn scene_port_error(s: &mut AppState) {
    listening(s, false);
    s.api.status = Status::Failed(api::said(mimvox_api::host::HostError::PortInUse(s.api.prefs.port)));
    s.api.port = rune::TextEdit::new("99999");
    s.api.port_error = api::parse_port("99999").err();
}

fn scene_notice(s: &mut AppState) {
    demo(s);
    s.api.notice_open = true;
}

fn scene_notice_commercial(s: &mut AppState) {
    scene_notice(s);
    super::license::demo(s, true, true);
}

fn scene_new_token(s: &mut AppState) {
    listening(s, false);
    s.api.prefs.require_token = true;
    s.api.confirm_new_token = true;
}

fn scene_other_engine(s: &mut AppState) {
    listening(s, false);
    s.api.status = Status::Off;
    s.shell.set_engine(super::shell::EngineStatus::Stopped {
        code: None,
        detail: crate::i18n::Said::key("engine.other_app"),
    });
}

fn scene_folded(s: &mut AppState) {
    listening(s, false);
    s.settings.fold = None;
}

fn modules_demo(s: &mut AppState) {
    demo(s);
    s.setup.cannot_run = vec!["zonos_small".into()];
    s.settings.fold = Some(Section::Modules);
}

pub(super) fn scene_license(s: &mut AppState) {
    demo(s);
    s.settings.fold = Some(Section::License);
}

#[cfg(feature = "receivers")]
pub(super) fn demo_modules(s: &mut AppState) {
    open(s);
    s.settings.fold = Some(Section::Modules);
}

pub(super) fn scene_modules(s: &mut AppState) {
    modules_demo(s);
}

pub(super) fn scene_receivers(s: &mut AppState) {
    demo(s);
    s.settings.fold = Some(Section::Receivers);
}

fn scene_modules_confirm_remove(s: &mut AppState) {
    modules_demo(s);
    super::modules::demo_confirm_remove(s, "ukrainian");
}

fn scene_modules_confirm_repair(s: &mut AppState) {
    modules_demo(s);
    super::modules::demo_confirm_repair(s);
}

fn scene_modules_repair_failed(s: &mut AppState) {
    modules_demo(s);
    super::setuprun::scene_repair_failed(s);
}

fn scene_modules_installing(s: &mut AppState) {
    modules_demo(s);
    super::setuprun::scene_running(s);
    s.setup.adding = Some("ukrainian".into());
}

fn scene_general(s: &mut AppState) {
    demo(s);
    s.settings.fold = Some(Section::General);
    s.settings.autoplay = false;
}

pub fn scene_data(s: &mut AppState) {
    demo(s);
    s.settings.fold = Some(Section::General);
}

pub fn scenes() -> &'static [super::Scene] {
    &[
        ("settings_api_off", scene_off),
        ("settings_api_on", scene_on),
        ("settings_api_lan", scene_lan),
        ("settings_api_port_error", scene_port_error),
        ("settings_api_notice", scene_notice),
        ("settings_api_notice_commercial", scene_notice_commercial),
        ("settings_api_new_token", scene_new_token),
        ("settings_api_other_engine", scene_other_engine),
        ("settings_folded", scene_folded),
        ("settings_modules", scene_modules),
        ("settings_modules_confirm_remove", scene_modules_confirm_remove),
        ("settings_modules_installing", scene_modules_installing),
        ("settings_modules_confirm_repair", scene_modules_confirm_repair),
        ("settings_modules_repair_failed", scene_modules_repair_failed),
        ("settings_data", scene_data),
        ("settings_general", scene_general),
        ("settings_engine_ready", scene_engine_ready),
        ("settings_engine_starting", scene_engine_starting),
        ("settings_engine_stopped", scene_engine_stopped),
        ("settings_engine_models_missing", scene_engine_models_missing),
        ("settings_remembered_data", scene_remembered_data),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_consent_is_kept_in_the_settings_file() {
        const NAME: &str = "ui::settings::tests::the_consent_is_kept_in_the_settings_file";
        const FOLDER: &str = "MIMVOX_TEST_CONSENT";
        let started = || {
            let mut s = AppState::default();
            s.shell.write_files();
            settle(&mut s);
            s
        };
        if let Some(dir) = std::env::var_os(FOLDER) {
            let file = std::path::Path::new(&dir).join("settings.json");
            std::fs::write(&file, r#"{"screen": "speak"}"#).unwrap();
            let mut s = started();
            assert_eq!(s.settings.agreed_to(Kind::Speak), None, "a file from before the cloud");
            agree_to_cloud(&mut s, Kind::Speak, 3);
            let saved: Value = serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
            assert_eq!(saved, json!({ "screen": "speak", "cloud_consent": 3 }));
            assert_eq!(started().settings.agreed_to(Kind::Speak), Some(3));
            for (kind, key) in [
                (Kind::Book, "cloud_consent_book"),
                (Kind::Dub, "cloud_consent_dub"),
                (Kind::Train, "cloud_consent_train"),
            ] {
                std::fs::write(&file, r#"{"cloud_consent": 3}"#).unwrap();
                let mut s = started();
                assert_eq!(s.settings.cloud_consent, HashMap::from([(Kind::Speak, 3)]), "what is saved today");
                agree_to_cloud(&mut s, kind, 2);
                let saved: Value = serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
                assert_eq!(saved, json!({ "cloud_consent": 3, key: 2 }));
                assert_eq!(started().settings.cloud_consent, HashMap::from([(Kind::Speak, 3), (kind, 2)]));
            }
            std::fs::write(&file, r#"{"cloud_consent": "yes"}"#).unwrap();
            assert_eq!(started().settings.agreed_to(Kind::Speak), None);
            return;
        }
        let dir = std::env::temp_dir().join(format!("mimvox-consent-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let out = std::process::Command::new(std::env::current_exe().unwrap())
            .args(["--exact", NAME])
            .env(FOLDER, &dir)
            .env("MIMVOX_DATA", &dir)
            .output()
            .unwrap();
        let said = String::from_utf8_lossy(&out.stdout);
        assert!(out.status.success() && said.contains("1 passed"), "{said}{}", String::from_utf8_lossy(&out.stderr));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn settings_reopen_on_the_section_left_open_unless_something_needs_attention() {
        let mut s = AppState::default();
        super::super::speak::scene_idle(&mut s);
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::Api), "never chosen: API");
        toggle(&mut s, Section::General);
        close(&mut s);
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::General));
        toggle(&mut s, Section::General);
        close(&mut s);
        open(&mut s);
        assert_eq!(s.settings.fold, None, "all folded stays folded");
        toggle(&mut s, Section::General);
        close(&mut s);

        s.shell.set_engine(super::super::speak::models_missing());
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::Modules));
        assert_eq!(s.settings.last, Some(Section::General), "attention does not overwrite the choice");
        close(&mut s);
        super::super::speak::scene_idle(&mut s);
        s.screen = Screen::Train;
        s.shell.components_off = vec!["training".into()];
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::Modules), "Train needs voice training, which is off");
        close(&mut s);
        s.screen = Screen::Speak;
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::General));
    }

    #[test]
    fn a_model_that_did_not_start_is_not_offered_for_installing() {
        let mut s = AppState::default();
        super::super::speak::scene_engine_model_failed(&mut s);
        assert_eq!(shell::engine_look(&s).label, t("engine.model_failed_short"));
        assert_eq!(shell::engine_details(&s).0, t("engine.help_failed"));
        open(&mut s);
        assert_ne!(s.settings.fold, Some(Section::Modules));

        close(&mut s);
        super::super::cloud::demo_closed(&mut s);
        s.shell.components = Some(vec!["training".into()]);
        assert_eq!(shell::engine_look(&s).label, t("engine.models_missing"));
        open(&mut s);
        assert_eq!(s.settings.fold, Some(Section::Modules));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn omnivoice_is_not_called_uninstalled_in_commercial_mode() {
        let mut s = AppState::default();
        super::super::speak::scene_engine_models_missing(&mut s);
        super::super::cloud::demo(&mut s);
        let speech = |s: &AppState, state: &str| {
            let said = tf("engine.speech_model", &[("state", &t(state))]);
            shell::engine_details(s).1.contains(&said)
        };
        s.shell.components = Some(vec!["omnivoice".into()]);
        assert!(speech(&s, "license.personal_only"), "{:?}", shell::engine_details(&s));
        s.shell.components = Some(vec!["training".into()]);
        assert!(speech(&s, "engine.model_missing"));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn no_installed_voice_model_is_no_fault_while_the_cloud_reads() {
        let mut s = AppState::default();
        super::super::speak::scene_engine_models_missing(&mut s);
        super::super::cloud::demo(&mut s);
        s.shell.components = Some(vec!["training".into()]);
        assert_eq!(
            (shell::engine_look(&s).label, shell::engine_details(&s).0),
            (t("engine.ready"), t("no_model.cloud_makes"))
        );
        assert!(!needs_attention(&s));
        super::super::cloud::demo_closed(&mut s);
        assert_eq!(shell::engine_look(&s).label, t("engine.models_missing"));
        assert!(needs_attention(&s));
    }

    #[test]
    #[cfg(not(feature = "appstore"))]
    fn omnivoice_left_out_by_commercial_mode_did_not_fail() {
        let mut s = AppState::default();
        super::super::speak::scene_engine_model_failed(&mut s);
        super::super::cloud::demo(&mut s);
        assert_eq!(shell::engine_look(&s).label, t("engine.ready"));
        super::super::cloud::demo_closed(&mut s);
        assert_eq!(shell::engine_look(&s).label, t("engine.models_missing"));
    }

    #[test]
    fn the_api_notice_forbids_commercial_use_in_personal_mode_only() {
        let said = |scene: fn(&mut AppState)| {
            let mut s = AppState::default();
            scene(&mut s);
            super::super::language_tests::texts(s)
        };
        let (personal, commercial) = (said(scene_notice), said(scene_notice_commercial));
        assert!(personal.contains(&t("api.notice_license")));
        assert!(!commercial.contains(&t("api.notice_license")));
        for key in ["api.notice_own", "api.notice_reach"] {
            assert!(personal.contains(&t(key)) && commercial.contains(&t(key)), "{key}");
        }
    }

    #[test]
    fn sleep_prevention_and_autoplay_default_on_and_respect_the_saved_switch() {
        for key in [KEEP_AWAKE, AUTOPLAY] {
            assert!(switched_on(&json!({}), key));
            assert!(switched_on(&json!({ key: true }), key));
            assert!(!switched_on(&json!({ key: false }), key));
        }
    }

    #[test]
    fn the_remembered_section_survives_a_restart_through_settings_json() {
        for fold in ALL.map(Some).into_iter().chain([None]) {
            let saved = json!({ SAVED_KEY: to_saved(fold) });
            let text = serde_json::to_string(&saved).unwrap();
            let read: Value = serde_json::from_str(&text).unwrap();
            assert_eq!(from_saved(read.get(SAVED_KEY)), fold);
        }
        assert_eq!(from_saved(Some(&json!("check"))), Some(Section::License));
        assert_eq!(from_saved(Some(&json!("data"))), Some(Section::General));
        assert_eq!(from_saved(None), Some(Section::Api));
        assert_eq!(from_saved(Some(&json!("gone"))), Some(Section::Api));
        assert_eq!(from_saved(Some(&json!(3))), Some(Section::Api));
    }
}
