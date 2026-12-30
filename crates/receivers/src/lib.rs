//! Speech made on other computers and cards for one Mimvox: docs/protocol/11-receivers.md.

pub mod address;
pub mod bridge;
pub mod channel;
pub mod code;
pub mod files;
pub mod firewall;
pub mod link;
mod reach;
pub mod receiver;
pub mod through;
pub mod wire;

use std::sync::atomic::{AtomicBool, Ordering};

pub const PORT: u16 = 7862;
/// How long both sides keep the blocks of a connection that broke, and a receiver the clips and trained voices.
pub const KEEP: std::time::Duration = std::time::Duration::from_secs(120);
pub const PROTOCOL: u32 = 1;

static ON_LOOPBACK: AtomicBool = AtomicBool::new(false);

/// For tests: Windows opens a firewall prompt for each newly built program that listens outside loopback.
#[doc(hidden)]
pub fn stay_on_loopback() {
    ON_LOOPBACK.store(true, Ordering::Relaxed);
}

/// `MIMVOX_LOOPBACK` is [`stay_on_loopback`] for a program that a test starts.
fn stays_on_loopback() -> bool {
    cfg!(all(test, windows)) || ON_LOOPBACK.load(Ordering::Relaxed) || std::env::var_os("MIMVOX_LOOPBACK").is_some()
}
