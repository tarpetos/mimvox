use std::path::{Path, PathBuf};

pub fn app_id() -> &'static str {
    if std::env::var_os("APPIMAGE").is_some() { APPIMAGE_ID } else { "mimvox" }
}

const APPIMAGE_ID: &str = "mimvox-appimage";

pub fn integrate() {
    let (Some(image), Some(data)) = (std::env::var_os("APPIMAGE"), dirs::data_dir()) else {
        return;
    };
    let folders = mimvox_paths::exact(&image).and_then(|image| Ok((image, mimvox_paths::exact(&data)?)));
    let added = match &folders {
        Ok((image, data)) => add_entry(image, data).and_then(|()| show_icon(image, data)),
        Err(problem) => Err(std::io::Error::other(problem.key())),
    };
    if let Err(e) = added {
        eprintln!("mimvox: the AppImage was not added to the list of apps: {e}");
    }
}

fn icon_path(data: &Path) -> PathBuf {
    data.join("icons/hicolor/512x512/apps").join(format!("{APPIMAGE_ID}.png"))
}

fn link_path(data: &Path) -> PathBuf {
    data.join(APPIMAGE_ID).join("mimvox")
}

/// An update renamed the AppImage: the menu entry starts it under its new name at once, not after the next start.
pub fn follow(image: &Path) {
    let Some(data) = dirs::data_dir() else { return };
    let followed = match mimvox_paths::exact(&data) {
        Ok(data) => follow_in(image, &data),
        Err(problem) => Err(std::io::Error::other(problem.key())),
    };
    if let Err(e) = followed {
        eprintln!("mimvox: the menu entry still points at the old AppImage: {e}");
    }
}

fn follow_in(image: &Path, data: &Path) -> std::io::Result<()> {
    let link = link_path(data);
    if std::fs::symlink_metadata(&link).is_err() {
        return Ok(());
    }
    relink(image, &link)
}

fn add_entry(image: &Path, data: &Path) -> std::io::Result<()> {
    write_if_changed(&icon_path(data), crate::ICON_PNG)?;
    let link = link_path(data);
    relink(image, &link)?;
    let entry = data.join("applications").join(format!("{APPIMAGE_ID}.desktop"));
    write_if_changed(&entry, desktop_entry(&link).as_bytes())
}

// Only what the link says is compared with what it should say; nothing is reached through it.
#[allow(clippy::disallowed_methods)]
fn relink(image: &Path, link: &Path) -> std::io::Result<()> {
    if std::fs::read_link(link).ok().as_deref() == Some(image) {
        return Ok(());
    }
    if let Some(folder) = link.parent() {
        std::fs::create_dir_all(folder)?;
    }
    let fresh = link.with_extension("new");
    let _ = std::fs::remove_file(&fresh);
    std::os::unix::fs::symlink(image, &fresh)?;
    std::fs::rename(&fresh, link)
}

fn show_icon(image: &Path, data: &Path) -> std::io::Result<()> {
    let uri = mimvox_paths::uri(&icon_path(data)).map_err(|problem| std::io::Error::other(problem.key()))?;
    let shown = std::process::Command::new("gio").args(["info", "-a", "metadata::custom-icon"]).arg(image).output();
    if shown.is_ok_and(|shown| !String::from_utf8_lossy(&shown.stdout).contains(&uri)) {
        let _ = std::process::Command::new("gio")
            .args(["set", "-t", "string"])
            .arg(image)
            .args(["metadata::custom-icon", &uri])
            .status();
    }
    Ok(())
}

fn write_if_changed(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    if std::fs::read(path).is_ok_and(|old| old == bytes) {
        return Ok(());
    }
    if let Some(folder) = path.parent() {
        std::fs::create_dir_all(folder)?;
    }
    let fresh = path.with_extension("new");
    std::fs::write(&fresh, bytes)?;
    std::fs::rename(&fresh, path)
}

fn desktop_entry(image: &Path) -> String {
    let mut quoted = String::new();
    for c in image.to_string_lossy().chars() {
        if matches!(c, '"' | '`' | '$' | '\\') {
            quoted.push('\\');
        }
        if c == '%' {
            quoted.push('%');
        }
        quoted.push(c);
    }
    let comments: String = include_str!("../mimvox.desktop")
        .lines()
        .filter(|line| line.starts_with("Comment["))
        .map(|line| format!("{line}\n"))
        .collect();
    format!(
        "[Desktop Entry]\nType=Application\nName=Mimvox\nComment=Clone your own voice and speak any text with it\n\
         {comments}Exec=\"{quoted}\"\nIcon={APPIMAGE_ID}\nTerminal=false\nCategories=Audio;AudioVideo;\n\
         StartupWMClass={APPIMAGE_ID}\n"
    )
}

#[cfg(test)]
// The tests read what a link says to compare it, as `relink` does.
#[allow(clippy::disallowed_methods)]
mod tests {
    use super::*;

    #[test]
    fn an_appimage_adds_its_icon_and_its_entry() {
        let folder = std::env::temp_dir().join(format!("mimvox-desktop-{}", std::process::id()));
        let image = folder.join("my apps").join("Mimvox_0.6.0_x86_64.AppImage");
        std::fs::create_dir_all(image.parent().unwrap()).unwrap();
        std::fs::write(&image, b"").unwrap();
        let data = folder.join("share");
        add_entry(&image, &data).unwrap();
        let entry = std::fs::read_to_string(data.join("applications/mimvox-appimage.desktop")).unwrap();
        let link = data.join("mimvox-appimage/mimvox");
        assert!(entry.contains(&format!("Exec=\"{}\"\n", link.display())));
        assert!(entry.contains("StartupWMClass=mimvox-appimage"));
        assert!(entry.contains("\nComment[uk]=Клонуйте власний голос"));
        assert_eq!(entry.matches("\nComment[").count(), 14);
        assert_eq!(std::fs::read_link(&link).unwrap(), image);
        assert_eq!(
            std::fs::read(data.join("icons/hicolor/512x512/apps/mimvox-appimage.png")).unwrap(),
            crate::ICON_PNG
        );
        let moved = image.with_file_name("Mimvox_0.6.1_x86_64.AppImage");
        std::fs::rename(&image, &moved).unwrap();
        add_entry(&moved, &data).unwrap();
        assert_eq!(std::fs::read_link(&link).unwrap(), moved);
        assert_eq!(std::fs::read_to_string(data.join("applications/mimvox-appimage.desktop")).unwrap(), entry);
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn a_renamed_appimage_moves_the_entry_link_only_when_there_is_one() {
        let folder = std::env::temp_dir().join(format!("mimvox-follow-{}", std::process::id()));
        let data = folder.join("share");
        let old = folder.join("Mimvox_0.10.1_x86_64.AppImage");
        let new = folder.join("Mimvox_0.10.2_x86_64.AppImage");
        follow_in(&new, &data).unwrap();
        assert!(std::fs::symlink_metadata(link_path(&data)).is_err());
        std::fs::create_dir_all(&folder).unwrap();
        std::fs::write(&old, b"").unwrap();
        add_entry(&old, &data).unwrap();
        std::fs::rename(&old, &new).unwrap();
        follow_in(&new, &data).unwrap();
        assert_eq!(std::fs::read_link(link_path(&data)).unwrap(), new);
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn an_exec_path_is_quoted() {
        let entry = desktop_entry(Path::new("/home/a\"b/$x/50%x/Mimvox.AppImage"));
        assert!(entry.contains("Exec=\"/home/a\\\"b/\\$x/50%%x/Mimvox.AppImage\"\n"));
    }

    #[test]
    fn every_language_has_its_menu_line_and_microphone_prompt() {
        use crate::i18n::Lang;
        let dir = Path::new(env!("CARGO_MANIFEST_DIR"));
        let entry = include_str!("../mimvox.desktop");
        let plist = std::fs::read_to_string(dir.join("Info.plist")).unwrap();
        for lang in Lang::ALL {
            let code = lang.code();
            let prompt = std::fs::read_to_string(dir.join(format!("macos/{code}.lproj/InfoPlist.strings"))).unwrap();
            assert!(prompt.starts_with("\"NSMicrophoneUsageDescription\" = \""), "{code}");
            assert!(plist.contains(&format!("<string>{code}</string>")), "{code}");
            if lang != Lang::En {
                let locale = if lang == Lang::ZhHans { "zh_CN".to_owned() } else { code.replace('-', "_") };
                assert!(entry.contains(&format!("\nComment[{locale}]=")), "{code}");
            }
        }
    }
}
