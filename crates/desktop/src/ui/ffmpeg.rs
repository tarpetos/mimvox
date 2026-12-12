//! ffmpeg found as the engine finds it, for the app's own small jobs: photo previews and video frames.

use std::hash::{Hash, Hasher};
use std::process::{Command, Stdio};
use std::sync::OnceLock;

use crate::engine::FFMPEG as EXE;
use crate::engine::path::{FullPath, PathArgs, Refused};

pub fn path() -> Option<FullPath> {
    static FOUND: OnceLock<Option<FullPath>> = OnceLock::new();
    FOUND.get_or_init(find).clone()
}

fn find() -> Option<FullPath> {
    if let Some(given) = crate::engine::env_path("MIMVOX_FFMPEG") {
        let folder = if given.is_dir() { given } else { given.parent()? };
        return Some(folder.join(EXE)).filter(|exe| exe.is_file());
    }
    let runtime = super::onboarding::data_dir().join("runtime");
    if let Some(exe) =
        [runtime.join("applio"), runtime.join("ffmpeg")].iter().map(|d| d.join(EXE)).find(|e| e.is_file())
    {
        return Some(exe);
    }
    let dirs = std::env::var_os("PATH")?;
    std::env::split_paths(&dirs).filter_map(|d| FullPath::full(d).ok()).map(|d| d.join(EXE)).find(|e| e.is_file())
}

/// Quiet, without a console window on Windows.
pub fn command() -> Option<Command> {
    let mut cmd = path()?.command().map_err(logged).ok()?;
    cmd.stdin(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    Some(cmd)
}

/// A path ffmpeg would read as another file is left out, with why in the log.
pub fn logged(refused: Refused) {
    eprintln!("mimvox: {refused}");
}

/// Blocking: a 192x108 preview of a picture, kept in the cache folder by path, size and time of change.
pub fn thumbnail(src: &FullPath) -> Option<FullPath> {
    let meta = src.metadata().ok()?;
    let mut h = std::collections::hash_map::DefaultHasher::new();
    (src, meta.len(), meta.modified().ok()).hash(&mut h);
    let dir = super::onboarding::data_dir_in_use()?.join("cache/thumbs");
    let dst = dir.child(format!("{:016x}.png", h.finish())).ok()?;
    if dst.is_file() {
        return Some(dst);
    }
    dir.create_dir_all().ok()?;
    let fit = "scale=192:108:force_original_aspect_ratio=increase,crop=192:108";
    let ok = command()?
        .args(["-v", "error", "-y", "-f", "image2", "-pattern_type", "none", "-i"])
        .path_arg(src)
        .map_err(logged)
        .ok()?
        .args(["-frames:v", "1", "-update", "1", "-vf", fit])
        .path_arg(&dst)
        .map_err(logged)
        .ok()?
        .stdout(Stdio::null())
        .status()
        .ok()?
        .success();
    (ok && dst.is_file()).then_some(dst)
}
