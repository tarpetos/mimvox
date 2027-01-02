//! What a queue item says about the cloud. The server's own sentences are English and for the log.

use super::desk::Unheard;
use super::wire;
use crate::i18n::{grouped, t, tn};
use crate::ui::license;
use crate::ui::queue::Kind;
use mimvox_license::cloud::Fault;
use mimvox_license::cloud::client::Refused;

/// Why a job cannot be asked about now; it goes on in the cloud.
pub(super) fn held(why: &Refused) -> String {
    match why {
        Refused::NotActive => t("cloud.not_active"),
        Refused::NotALicense => t("cloud.no_license"),
        Refused::Revoked => t("license.revoked"),
        Refused::Closed => t("cloud.closed_now"),
        Refused::Busy => t("cloud.busy"),
        Refused::NoMachine => t("cloud.balance_busy"),
        why if wire::is_malformed(why) => t("cloud.failed_internal"),
        _ => t("cloud.held"),
    }
}

pub(super) fn unheard(why: &Unheard) -> String {
    match why {
        Unheard::AnotherLicense => t("cloud.no_license"),
        Unheard::Refused(why) => held(why),
    }
}

/// Why a job was not taken.
pub(super) fn refused(why: &Refused) -> String {
    match why {
        Refused::NoCredits { balance } => {
            let n = balance.unsigned_abs();
            let args: [(&str, &dyn std::fmt::Display); 1] = [("n", &grouped(n))];
            if *balance < 0 { tn("cloud.debt", n, &args) } else { tn("cloud.short", n, &args) }
        }
        Refused::PriceChanged => t("cloud.price_changed"),
        Refused::TooMany => t("cloud.too_many"),
        Refused::NotFound => t("cloud.failed"),
        why => held(why),
    }
}

/// Why an item has nothing to send.
pub(super) fn no_files(kind: Kind) -> String {
    if kind == Kind::Train { t("cloud.recordings_changed") } else { failed("missing_input") }
}

/// [`fault`] in the words of the kind.
pub(super) fn failed_as(kind: Kind, said: &Fault) -> String {
    let is_about_voice = matches!(word(said), Some("personal_voice" | license::ORIGIN_UNKNOWN));
    match (kind, said.code.as_str()) {
        (Kind::Train, "bad_request") if !is_about_voice => t("cloud.failed_recordings"),
        (Kind::Train, "not_ready" | "busy" | "no_memory") => t("cloud.failed_card"),
        (Kind::Train, "timeout" | "late") => t("cloud.failed_long"),
        _ => fault(said),
    }
}

/// The worker's sentence can end with a word that says more than its code: `The sentence. (the_word)`.
fn word(fault: &Fault) -> Option<&str> {
    fault.message.strip_suffix(')')?.rsplit_once(" (").map(|(_, word)| word)
}

/// Why a job failed.
pub(super) fn fault(fault: &Fault) -> String {
    match word(fault) {
        Some("personal_voice") => t("cloud.failed_personal_voice"),
        Some(license::ORIGIN_UNKNOWN) => t("license.origin_refused"),
        Some("music_removal_failed" | "music_removal_missing") => t("cloud.failed_music"),
        Some("subtitles_not_burned" | "fonts_missing") => t("cloud.failed_subtitles"),
        Some("native_accent_lost" | "native_accent_missing") => t("cloud.failed_accent"),
        Some("translation_missing") => t("cloud.failed_translation"),
        Some("normox_missing") => t("cloud.failed_normox"),
        Some("personal_file") => t("cloud.failed_personal_file"),
        _ => failed(&fault.code),
    }
}

/// `code` is the machine reason of a failed job, the worker's or the server's.
pub(super) fn failed(code: &str) -> String {
    match code {
        "bad_request" => t("cloud.failed_bad_request"),
        "mismatch" => t("cloud.failed_mismatch"),
        "missing_input" => t("cloud.failed_missing_input"),
        "timeout" | "late" => t("cloud.failed_timeout"),
        "not_ready" | "busy" => t("cloud.failed_not_ready"),
        "upload" => t("cloud.failed_upload"),
        "report" => t("cloud.failed_report"),
        "internal" => t("cloud.failed_internal"),
        "too_large" => t("cloud.failed_too_large"),
        "no_worker" => t("cloud.failed_no_worker"),
        "no_card" => t("cloud.failed_no_card"),
        "not_started" => t("cloud.failed_not_started"),
        _ => t("cloud.failed"),
    }
}
