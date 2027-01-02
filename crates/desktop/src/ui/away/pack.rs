use super::recordings::{Recording, dataset, length_ms, list_in};
use super::shelf;
use crate::engine::EngineMsg;
use crate::engine::path::FullPath;
use crate::i18n::{self, t};
use crate::state::AppState;
use crate::ui::errors;
use crate::ui::queue::store::inside;
use crate::ui::shell::{self, EngineStatus};
use mimvox_license::cloud::{Kind, Recipe, VoiceIn, media_units, text_units, train_units};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::HashSet;
use std::path::PathBuf;
use std::time::UNIX_EPOCH;
use std::{io, iter};

pub const MIN_PART: usize = 2_000;
pub const MAX_PARTS: usize = 24;
/// The price of a training names this and no speech model.
pub const TRAINER: &str = "rvc";
const RECIPE: &str = "recipe.json";
const RECORDINGS: &str = "recordings.json";
/// Not sent.
const MEDIA: &str = "media.json";

#[derive(Clone)]
pub struct Draft {
    pub recipe: Recipe,
    /// Characters in each part; the seconds of a media file.
    pub parts: Vec<u64>,
    pub model: String,
    /// The app's own language: the engine that makes the job writes its sentences in it.
    pub language: String,
    /// A training's recordings, in the order of `recipe.dataset`. They are sent from where they are.
    pub recordings: Vec<Recording>,
    /// The user's own file, which is sent from where it is.
    pub media: Option<FullPath>,
    /// Made by [`rest`]: the folder has what came before.
    pub is_rest: bool,
}

/// The recordings of a packed training: their names in the voice's folder with their stamps, and the units that are
/// paid for.
#[derive(Serialize, Deserialize)]
struct Recorded {
    units: u64,
    files: Vec<(String, Stamp)>,
}

/// Tells a file from another one that was saved at its path.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Stamp {
    pub bytes: u64,
    /// Milliseconds.
    pub modified: u64,
}

impl Stamp {
    pub fn of(file: &FullPath) -> io::Result<Stamp> {
        let about = file.metadata()?;
        if !about.is_file() {
            return Err(io::ErrorKind::NotFound.into());
        }
        let since = about.modified()?.duration_since(UNIX_EPOCH).unwrap_or_default();
        Ok(Stamp { bytes: about.len(), modified: since.as_millis() as u64 })
    }
}

/// The media file as it was packed: its size is in what the server was asked for.
#[derive(Serialize, Deserialize)]
struct Media {
    path: PathBuf,
    stamp: Stamp,
    units: u64,
}

pub struct File {
    pub name: String,
    pub path: FullPath,
    pub bytes: u64,
}

pub struct Pack {
    pub draft: Draft,
    pub files: Vec<File>,
}

/// A draft whose voices are in its folder.
pub struct Exported {
    draft: Draft,
    folder: FullPath,
}

impl Exported {
    /// Blocking. A training can have hundreds of recordings.
    pub fn pack(self) -> Result<Pack, String> {
        check(&self.draft).map_err(|e| errors::logged(&t("cloud.recordings_changed"), e))?;
        finish(self.draft, &self.folder).map_err(|e| errors::logged(&t("voices.save_file_failed"), e))
    }
}

pub(super) struct Packing {
    id: u64,
    draft: Draft,
    folder: FullPath,
    /// The exports the engine has not answered yet.
    waits: Vec<u64>,
}

/// The text in parts that end at a line end; joined, they are the text again. The engine refuses a part of only white
/// space, so there is none unless the whole text is.
pub fn split_text(text: &str) -> Vec<String> {
    let all = text.chars().count();
    if all < 2 * MIN_PART {
        return vec![text.to_owned()];
    }
    let target = MIN_PART.max(all.div_ceil(MAX_PARTS));
    let mut parts = Vec::new();
    let (mut part, mut size, mut blank) = (String::new(), 0, true);
    for line in text.split_inclusive('\n') {
        part.push_str(line);
        size += line.chars().count();
        blank &= line.trim().is_empty();
        if size >= target && !blank {
            parts.push(std::mem::take(&mut part));
            (size, blank) = (0, true);
        }
    }
    match parts.last_mut() {
        Some(last) if size < MIN_PART || blank => last.push_str(&part),
        _ => parts.push(part),
    }
    parts
}

impl Draft {
    pub fn has_normox(&self) -> bool {
        self.recipe.params["normox"] == true
    }

    pub fn set_normox(&mut self, on: bool) {
        self.recipe.params["normox"] = on.into();
    }

    /// Normox was to read the text here, and its words are not there.
    pub fn lacks_words(&self) -> bool {
        self.recipe.kind == Kind::Speak && self.has_normox()
    }
}

/// A Speak request as a recipe. `params` is what `tts.generate` would get; `model` is never "auto".
pub fn speak(params: Value, model: &str) -> Draft {
    let mut params = crate::ui::normox::unmarked(params);
    params["model"] = model.into();
    if let Some(all) = params.as_object_mut() {
        // Normox has read the text here: the cloud speaks each part as it is written. Without its words `normox`
        // stays, and nothing is sent.
        if let Some(spoken) = all.remove("spoken") {
            all.insert("text".into(), spoken);
            all.remove("normox");
        }
        // They are pieces of the whole text, which the engine refuses beside one part of it.
        all.remove("spoken_pieces");
    }
    let text = |key: &str| params[key].as_str().unwrap_or_default();
    let texts = split_text(text("text"));
    let parts = texts.iter().map(|text| text.chars().count() as u64).collect();
    let voices = vec![VoiceIn { id: text("voice_id").to_owned(), file: "voice-0.mimvoice".into() }];
    let recipe = Recipe { kind: Kind::Speak, params, voices, texts, chapters: vec![], media: None, dataset: vec![] };
    let language = i18n::lang().code().to_owned();
    Draft { recipe, parts, model: model.to_owned(), language, recordings: vec![], media: None, is_rest: false }
}

/// A training of `voice` on these recordings of it, for the `units` that are paid for. The files are not read here:
/// [`check`] does that before anything is sent.
pub fn train(voice: &str, recordings: Vec<Recording>, epochs: u32, units: u64) -> Draft {
    let recipe = Recipe {
        kind: Kind::Train,
        params: json!({ "epochs": epochs }),
        voices: vec![VoiceIn { id: voice.to_owned(), file: "voice-0.mimvoice".into() }],
        texts: vec![],
        chapters: vec![],
        media: None,
        dataset: (0..recordings.len()).map(|at| format!("data-{at:02}.wav")).collect(),
    };
    let language = i18n::lang().code().to_owned();
    Draft { recipe, parts: vec![units], model: TRAINER.into(), language, recordings, media: None, is_rest: false }
}

/// A Dub request as a recipe. `params` is what `redub.dub` would get; `model` is never "auto".
pub fn dub(mut params: Value, media: &FullPath, seconds: f32, model: &str) -> Draft {
    params["model"] = model.into();
    if let Some(params) = params.as_object_mut() {
        params.remove("path");
    }
    let voice = params["voice_id"].as_str().unwrap_or_default().to_owned();
    // The server takes no other names; the worker reads the kind of file from its content.
    let is_plain = |ext: &&str| (1..=8).contains(&ext.len()) && ext.bytes().all(|b| b.is_ascii_alphanumeric());
    let ext = media.extension().and_then(|ext| ext.to_str()).filter(is_plain);
    let name = format!("media.{}", ext.unwrap_or("bin").to_ascii_lowercase());
    let recipe = Recipe {
        kind: Kind::Dub,
        params,
        voices: vec![VoiceIn { id: voice, file: "voice-0.mimvoice".into() }],
        texts: vec![],
        chapters: vec![],
        media: Some(name),
        dataset: vec![],
    };
    Draft {
        recipe,
        parts: vec![media_units(seconds.into())],
        model: model.to_owned(),
        language: i18n::lang().code().to_owned(),
        recordings: vec![],
        media: Some(media.clone()),
        is_rest: false,
    }
}

/// A `book.start` request as a recipe. Every chapter that is not empty is a part of its own, unless the book wants one
/// M4B file or character voices: then the whole book is one part.
pub fn book(mut params: Value, model: &str) -> Draft {
    params["model"] = model.into();
    // The path of the book on this computer is nobody else's business.
    if let Some(params) = params.as_object_mut() {
        params.remove("source");
    }
    let is_read = |chapter: &Value| chapter["text"].as_str().is_some_and(has_words);
    let chapters = (0..).zip(params["chapters"].as_array().into_iter().flatten());
    let read: Vec<u32> = chapters.filter(|(_, chapter)| is_read(chapter)).map(|(at, _)| at).collect();
    // [`read_chapters`] takes a number for a chapter that is read.
    for chapter in params["chapters"].as_array_mut().into_iter().flatten().filter(|chapter| !is_read(chapter)) {
        chapter.as_object_mut().map(|chapter| chapter.remove("number"));
    }
    let is_whole = params["m4b"] == true || has_character_voices(&params);
    let chapters = match read {
        read if read.is_empty() => vec![],
        read if is_whole => vec![read],
        read => read.into_iter().map(|at| vec![at]).collect(),
    };
    let mut voices: Vec<VoiceIn> = Vec::new();
    for id in ["/voice_id", "/voices/men", "/voices/women"].iter().filter_map(|at| params.pointer(at)?.as_str()) {
        if !voices.iter().any(|voice| voice.id == id) {
            voices.push(VoiceIn { id: id.to_owned(), file: format!("voice-{}.mimvoice", voices.len()) });
        }
    }
    let recipe = Recipe { kind: Kind::Book, params, voices, texts: vec![], chapters, media: None, dataset: vec![] };
    let parts = text_units(&recipe).unwrap_or_default();
    let language = i18n::lang().code().to_owned();
    Draft { recipe, parts, model: model.to_owned(), language, recordings: vec![], media: None, is_rest: false }
}

/// The places of the chapters that are read, each with whether it came before a request for the rest: [`rest`] gives
/// every chapter of the book its number, and asks for some.
pub(super) fn read_chapters(recipe: &Recipe) -> Vec<(u32, bool)> {
    let asked: HashSet<u32> = recipe.chapters.iter().flatten().copied().collect();
    let all = (0..).zip(recipe.params["chapters"].as_array().into_iter().flatten());
    let is_read = |(at, chapter): (u32, &Value)| {
        let is_asked = asked.contains(&at);
        (is_asked || is_numbered(chapter)).then_some((at, !is_asked))
    };
    all.filter_map(is_read).collect()
}

fn is_numbered(chapter: &Value) -> bool {
    chapter["number"].is_u64()
}

/// The chapters at the places `left` of the book that was sent from this folder, each a part under the number it has
/// in the whole book. The texts of the others stay here.
pub fn rest(folder: &FullPath, left: &[u32]) -> io::Result<Draft> {
    let mut recipe: Recipe = serde_json::from_slice(&folder.join(RECIPE).read()?)?;
    for (place, (at, _)) in (1..).zip(read_chapters(&recipe)) {
        let chapter = &mut recipe.params["chapters"][at as usize];
        if !is_numbered(chapter) {
            chapter["number"] = json!(place);
        }
        if !left.contains(&at) {
            chapter["text"] = json!("");
        }
    }
    recipe.chapters = left.iter().map(|at| vec![*at]).collect();
    Ok(Draft { is_rest: true, ..drafted(recipe)? })
}

fn drafted(recipe: Recipe) -> io::Result<Draft> {
    let parts = text_units(&recipe).ok_or(io::ErrorKind::InvalidData)?;
    let model = recipe.params["model"].as_str().unwrap_or_default().to_owned();
    Ok(Draft {
        recipe,
        parts,
        model,
        language: i18n::lang().code().to_owned(),
        recordings: vec![],
        media: None,
        is_rest: false,
    })
}

/// Leaves only what [`rest`] and the book's folder need, and results. True when those are in another folder now.
pub fn keep_rest(folder: &FullPath, is_for_new_job: bool) -> io::Result<bool> {
    super::thin(folder, &[RECIPE, shelf::NOTE], is_for_new_job)
}

/// The engine passes over a chapter without words: its `count_words` begins one with a letter or a digit.
pub fn has_words(text: &str) -> bool {
    text.chars().any(char::is_alphanumeric)
}

pub fn has_character_voices(params: &Value) -> bool {
    ["men", "women"].iter().any(|role| params["voices"][role].as_str().is_some_and(|voice| !voice.is_empty()))
}

/// Asks the engine to export the draft's voices into the item's folder; [`on_engine`] gives the pack. An item that is
/// being packed starts over. False when it cannot start now: the engine is not ready, or there is no empty folder.
pub fn start(s: &mut AppState, id: u64, draft: Draft) -> bool {
    start_in(s, id, draft, |s| super::folder(s, id))
}

fn start_in(s: &mut AppState, id: u64, draft: Draft, folder: impl FnOnce(&AppState) -> Option<FullPath>) -> bool {
    s.away.packing.retain(|p| p.id != id);
    if !matches!(s.shell.engine, EngineStatus::Ready { .. }) {
        return false;
    }
    let Some(folder) = folder(s) else { return false };
    // Ids repeat when `queue.json` was lost: another job's files can be there.
    match if draft.is_rest { keep_rest(&folder, true) } else { emptied(&folder) } {
        Ok(false) => {}
        Ok(true) => s.queue.look_for_left_result(),
        Err(e) => {
            eprintln!("mimvox: {folder} could not be emptied: {e}");
            return false;
        }
    }
    let mut waits = Vec::new();
    for voice in &draft.recipe.voices {
        let Ok(dest) = folder.child(&voice.file) else { return false };
        let params = json!({ "id": voice.id, "dest": dest });
        let Some(request) = shell::request(s, "voices.export", params) else { return false };
        waits.push(request);
    }
    s.away.packing.push(Packing { id, draft, folder, waits });
    true
}

/// True when what was in it got another name.
fn emptied(folder: &FullPath) -> io::Result<bool> {
    let is_moved = super::vacate(folder)?;
    folder.create_dir_all()?;
    Ok(is_moved)
}

/// The engine still writes files of this item.
pub fn is_running(s: &AppState, id: u64) -> bool {
    s.away.packing.iter().any(|p| p.id == id)
}

pub fn running(s: &AppState) -> Vec<u64> {
    s.away.packing.iter().map(|p| p.id).collect()
}

/// The items whose exports this message ended, each with what is to be packed or with why there is nothing.
pub fn on_engine(s: &mut AppState, msg: &EngineMsg) -> Vec<(u64, Result<Exported, String>)> {
    let packing = &mut s.away.packing;
    match msg {
        EngineMsg::Exited { .. } => packing.clear(),
        EngineMsg::Response { id, result } => {
            let Some(at) = packing.iter().position(|p| p.waits.contains(id)) else { return vec![] };
            if let Err(e) = result {
                let why = errors::say_or(e, &t("voices.save_file_failed"));
                return vec![(packing.swap_remove(at).id, Err(why))];
            }
            packing[at].waits.retain(|request| request != id);
            if packing[at].waits.is_empty() {
                let Packing { id, draft, folder, .. } = packing.swap_remove(at);
                return vec![(id, Ok(Exported { draft, folder }))];
            }
        }
        _ => {}
    }
    vec![]
}

fn finish(draft: Draft, folder: &FullPath) -> io::Result<Pack> {
    folder.join(RECIPE).write_whole(serde_json::to_vec(&draft.recipe)?)?;
    if let Some(path) = &draft.media {
        let in_data = data_of(folder).and_then(|data| inside(path.as_path(), &data));
        let media = Media {
            path: in_data.unwrap_or_else(|| path.to_path_buf()),
            stamp: Stamp::of(path)?,
            units: draft.parts.iter().sum::<u64>(),
        };
        folder.join(MEDIA).write_whole(serde_json::to_vec(&media)?)?;
    }
    let files = files(&draft.recipe, folder, &draft.recordings, draft.media.as_ref())?;
    if let (Kind::Train, &[units]) = (draft.recipe.kind, &draft.parts[..]) {
        let name = |file: &FullPath| Some(file.as_path().file_name()?.to_str()?.to_owned());
        let named = draft.recordings.iter().map(|file| Some((name(&file.path)?, file.stamp)));
        let recorded = Recorded { units, files: named.collect::<Option<_>>().ok_or(io::ErrorKind::InvalidData)? };
        folder.join(RECORDINGS).write_whole(serde_json::to_vec(&recorded)?)?;
    }
    Ok(Pack { draft, files })
}

/// Whether a training's recordings are the ones that were priced, and as many units as are paid for.
fn check(draft: &Draft) -> io::Result<()> {
    if draft.recipe.kind != Kind::Train {
        return Ok(());
    }
    for file in &draft.recordings {
        if Stamp::of(&file.path)? != file.stamp {
            return Err(io::Error::new(io::ErrorKind::InvalidData, format!("{} changed", file.path)));
        }
    }
    let epochs = draft.recipe.params["epochs"].as_u64().and_then(|epochs| u32::try_from(epochs).ok());
    let units = train_units(length_ms(&draft.recordings)?, epochs.ok_or(io::ErrorKind::InvalidData)?);
    if draft.parts == [units] { Ok(()) } else { Err(io::ErrorKind::InvalidData.into()) }
}

impl Pack {
    /// Whether a training is of all recordings that the voice has now.
    pub fn has_all(&self) -> io::Result<()> {
        let recordings = &self.draft.recordings;
        let Some(dataset) = recordings.first().and_then(|file| file.path.parent()) else { return Ok(()) };
        if list_in(&dataset)?.iter().eq(recordings.iter().map(|file| &file.path)) {
            Ok(())
        } else {
            Err(io::ErrorKind::InvalidData.into())
        }
    }
}

/// The training packed in this folder, with the stamps that its recordings had then.
fn agreed_training(recipe: &Recipe, folder: &FullPath) -> io::Result<Pack> {
    let recorded: Recorded = serde_json::from_slice(&folder.join(RECORDINGS).read()?)?;
    let data = folder.parent().and_then(|away| away.parent()).ok_or(io::ErrorKind::NotFound)?;
    let voice = &recipe.voices.first().ok_or(io::ErrorKind::InvalidData)?.id;
    let dataset = dataset(&data, voice)?;
    let recording = |(name, stamp): &(String, Stamp)| Ok(Recording { path: dataset.child(name)?, stamp: *stamp });
    let recordings = recorded.files.iter().map(recording).collect::<io::Result<Vec<_>>>()?;
    let epochs = recipe.params["epochs"].as_u64().and_then(|epochs| u32::try_from(epochs).ok());
    let draft = train(voice, recordings, epochs.ok_or(io::ErrorKind::InvalidData)?, recorded.units);
    let mut files = files(&draft.recipe, folder, &[], None)?;
    let sent = draft.recipe.dataset.iter().zip(&draft.recordings);
    files.extend(sent.map(|(name, Recording { path, stamp })| File {
        name: name.clone(),
        path: path.clone(),
        bytes: stamp.bytes,
    }));
    Ok(Pack { draft, files })
}

fn media(folder: &FullPath) -> io::Result<Media> {
    Ok(serde_json::from_slice(&folder.join(MEDIA).read()?)?)
}

/// `<data>` of `<data>/away/<id>`, which can be moved while a job waits: a film in it is noted relative to it.
fn data_of(folder: &FullPath) -> Option<FullPath> {
    folder.parent()?.parent()
}

/// The dub packed in this folder, with the size that the user's file had then.
fn agreed_dub(recipe: Recipe, folder: &FullPath) -> io::Result<Pack> {
    let Media { path, stamp, units } = media(folder)?;
    let path = data_of(folder).ok_or(io::ErrorKind::NotFound)?.resolve(path)?;
    let mut files = files(&recipe, folder, &[], None)?;
    files.extend(recipe.media.iter().map(|name| File { name: name.clone(), path: path.clone(), bytes: stamp.bytes }));
    let model = recipe.params["model"].as_str().unwrap_or_default().to_owned();
    let language = i18n::lang().code().to_owned();
    Ok(Pack {
        draft: Draft {
            recipe,
            parts: vec![units],
            model,
            language,
            recordings: vec![],
            media: Some(path),
            is_rest: false,
        },
        files,
    })
}

/// The pack that was finished in this folder. An error when a training's recordings or a dub's file are not as they
/// were: they are not what is paid for, and the links are for files of these sizes.
pub fn read(folder: &FullPath) -> io::Result<Pack> {
    let pack = agreed(folder)?;
    if pack.draft.recipe.kind == Kind::Train {
        for file in &pack.files {
            if file.path.metadata()?.len() != file.bytes {
                return Err(io::ErrorKind::InvalidData.into());
            }
        }
        check(&pack.draft)?;
    }
    if let Some(path) = &pack.draft.media
        && Stamp::of(path)? != media(folder)?.stamp
    {
        return Err(io::Error::new(io::ErrorKind::InvalidData, format!("{path} changed")));
    }
    Ok(pack)
}

/// The same without a look at the user's files: it asks again for a job that may be paid for, or cancels it.
pub fn agreed(folder: &FullPath) -> io::Result<Pack> {
    let recipe: Recipe = serde_json::from_slice(&folder.join(RECIPE).read()?)?;
    if recipe.kind == Kind::Train {
        return agreed_training(&recipe, folder);
    }
    if recipe.media.is_some() {
        return agreed_dub(recipe, folder);
    }
    let files = files(&recipe, folder, &[], None)?;
    Ok(Pack { draft: drafted(recipe)?, files })
}

fn files(
    recipe: &Recipe,
    folder: &FullPath,
    recordings: &[Recording],
    media: Option<&FullPath>,
) -> io::Result<Vec<File>> {
    let names = iter::once(RECIPE).chain(recipe.voices.iter().map(|voice| voice.file.as_str()));
    let file = |name: &str, path: FullPath| Ok(File { name: name.to_owned(), bytes: path.metadata()?.len(), path });
    let own = names.map(|name| file(name, folder.child(name)?));
    let sent =
        recipe.dataset.iter().zip(recordings.iter().map(|file| &file.path)).chain(recipe.media.iter().zip(media));
    own.chain(sent.map(|(name, path)| file(name, path.clone()))).collect()
}

#[cfg(test)]
pub(in crate::ui) const ASKED: &[shell::Asked] = &[shell::Asked {
    what: "a voice for a job made elsewhere",
    ask: |s| {
        let (draft, folder) = (speak(json!({ "text": "a" }), "zonos"), s.shell.data_dir.clone());
        s.away.packing.push(Packing { id: 1, draft, folder, waits: vec![7] });
    },
    asks: |s| !s.away.packing.is_empty(),
    waits: Some("modules.busy_export"),
}];

#[cfg(test)]
pub(in crate::ui) mod tests {
    use super::*;
    use crate::engine::protocol::EngineError;
    use crate::ui::away::recordings;
    use crate::ui::queue::store::Folder;

    fn chars(text: &str) -> usize {
        text.chars().count()
    }

    /// `lines` lines of `each` characters, the line end among them.
    fn lines(lines: usize, each: usize) -> String {
        format!("{}\n", "ж".repeat(each - 1)).repeat(lines)
    }

    #[test]
    fn the_parts_of_a_text_join_to_the_text() {
        for text in [lines(40, 300), lines(40, 300).replace('\n', "\r\n"), format!("{}the end", lines(40, 300))] {
            let parts = split_text(&text);
            assert!(parts.len() > 1);
            assert_eq!(parts.concat(), text);
            assert!(parts[..parts.len() - 1].iter().all(|part| part.ends_with('\n')));
        }
    }

    #[test]
    fn a_short_text_or_one_without_line_ends_is_one_part() {
        let short = &lines(40, 100)[2..];
        assert_eq!(chars(short), 3_999);
        for text in [short, &"ж".repeat(50_000)] {
            assert_eq!(split_text(text), [text]);
        }
        assert_eq!(split_text(&lines(40, 100)).len(), 2);
    }

    #[test]
    fn the_parts_are_what_normox_wrote_in_words() {
        let words = lines(40, 100) + "ж";
        let pieces = json!([{ "text": words, "was": "5" }]);
        let params = json!({ "text": "5", "spoken": words, "spoken_pieces": pieces, "voice_id": "v", "normox": true });
        let draft = speak(params, "omnivoice");
        assert_eq!((draft.recipe.texts.concat(), &draft.parts), (words.clone(), &vec![2_000, 2_001]));
        assert_eq!(
            draft.recipe.params,
            json!({ "text": words, "voice_id": "v", "model": "omnivoice" }),
            "no part is spoken as the whole text, and Normox does not read its own words again"
        );
    }

    #[test]
    fn a_text_that_normox_did_not_read_has_no_price() {
        let params = json!({ "text": lines(40, 100), "voice_id": "v", "normox": true });
        let draft = speak(params.clone(), "omnivoice");
        assert_eq!(crate::ui::cloud::chooser::Order::speak(&draft), None);
        let mut off = params;
        off["normox"] = json!(false);
        assert!(crate::ui::cloud::chooser::Order::speak(&speak(off, "omnivoice")).is_some());
    }

    #[test]
    fn no_part_is_shorter_than_two_thousand_characters() {
        let sizes: Vec<usize> = split_text(&lines(90, 100)).iter().map(|part| chars(part)).collect();
        assert_eq!(sizes, [2_000, 2_000, 2_000, 3_000]);
    }

    #[test]
    fn a_long_text_has_at_most_twenty_four_parts() {
        let sizes: Vec<usize> = split_text(&lines(5_000, 100)).iter().map(|part| chars(part)).collect();
        assert!((2..=MAX_PARTS).contains(&sizes.len()), "{sizes:?}");
        assert!(sizes.iter().max().unwrap() <= &(2 * sizes.iter().min().unwrap()), "{sizes:?}");
    }

    #[test]
    fn no_part_is_only_white_space() {
        let (words, blank) = (lines(20, 100), "\n".repeat(5_000));
        for (text, count) in [
            (format!("{words}{blank}{words}"), 2),
            (format!("{words}{blank} \t\n  "), 1),
            (format!("{blank}{words}{words}"), 2),
            (blank.clone(), 1),
        ] {
            let parts = split_text(&text);
            assert_eq!((parts.len(), parts.concat() == text), (count, true));
            assert!(text.trim().is_empty() || parts.iter().all(|part| !part.trim().is_empty()));
            let draft = speak(json!({ "voice_id": "anna", "text": text }), "zonos");
            assert_eq!(draft.parts, text_units(&draft.recipe).unwrap());
        }
    }

    /// Four chapters, the third without a word.
    fn book_params() -> Value {
        let chapter = |title: &str, text: &str| json!({ "title": title, "text": text });
        json!({
            "title": "Moby-Dick", "source": "/Users/me/Books/Moby-Dick.epub", "voice_id": "anna", "model": "auto",
            "language": "en", "m4b": false, "read_titles": true,
            "chapters": [chapter("One", "Call me Ishmael."), chapter("Two", "Ая́ 1"), chapter("Three", " * * *\n_"),
                chapter("Four", "The end.")],
        })
    }

    #[test]
    fn a_book_is_sent_and_priced_as_written_and_normox_reads_it_in_the_cloud() {
        let mut params = book_params();
        params["normox"] = json!(true);
        params["chapters"][0]["text"] = json!("She ran 5 km.");
        let draft = book(params, "zonos");
        let sent = &draft.recipe.params;
        assert_eq!((&sent["normox"], &sent["chapters"][0]["text"]), (&json!(true), &json!("She ran 5 km.")));
        assert_eq!(draft.parts[0], 3 + 13);
    }

    #[test]
    fn each_chapter_with_text_is_a_part() {
        let draft = book(book_params(), "zonos");
        assert_eq!((draft.recipe.kind, &draft.recipe.chapters), (Kind::Book, &vec![vec![0], vec![1], vec![3]]));
        assert_eq!(draft.parts, [3 + 16, 3 + 5, 4 + 8], "with their titles");
        assert_eq!(draft.parts, text_units(&draft.recipe).unwrap());
        assert_eq!((&draft.recipe.params["model"], draft.model.as_str()), (&json!("zonos"), "zonos"));
        assert_eq!(draft.recipe.params["chapters"], book_params()["chapters"]);
        assert!(draft.recipe.texts.is_empty());

        let mut untitled = book_params();
        untitled["read_titles"] = json!(false);
        assert_eq!(book(untitled, "zonos").parts, [16, 5, 8]);
        assert!(book(json!({ "chapters": [{ "title": "One", "text": "..." }] }), "zonos").parts.is_empty());
    }

    #[test]
    fn a_book_with_an_m4b_or_character_voices_is_one_part() {
        for (key, value) in [("m4b", json!(true)), ("voices", json!({ "men": "ben", "women": null }))] {
            let mut params = book_params();
            params[key] = value;
            let draft = book(params, "zonos");
            assert_eq!((draft.recipe.chapters, draft.parts), (vec![vec![0, 1, 3]], vec![19 + 8 + 12]), "{key}");
        }
        let mut none = book_params();
        none["voices"] = json!({ "men": null, "women": null });
        assert_eq!(book(none, "zonos").parts.len(), 3);
    }

    #[test]
    fn the_three_voices_are_three_files_and_a_repeated_voice_is_one() {
        let voices = |men: &str, women: &str| {
            let mut params = book_params();
            params["voices"] = json!({ "men": men, "women": women });
            let voices = book(params, "zonos").recipe.voices;
            voices.into_iter().map(|voice| (voice.id, voice.file)).collect::<Vec<_>>()
        };
        let file = |id: &str, at: usize| (id.to_owned(), format!("voice-{at}.mimvoice"));
        assert_eq!(voices("ben", "eva"), [file("anna", 0), file("ben", 1), file("eva", 2)]);
        assert_eq!(voices("anna", "eva"), [file("anna", 0), file("eva", 1)]);
        assert_eq!(voices("ben", "ben"), [file("anna", 0), file("ben", 1)]);
    }

    #[test]
    fn a_book_does_not_say_where_its_file_is() {
        let draft = book(book_params(), "zonos");
        assert!(!serde_json::to_string(&draft.recipe).unwrap().contains("Books"));
    }

    fn draft() -> Draft {
        let text = lines(50, 100);
        speak(json!({ "voice_id": "anna", "text": text, "model": "auto", "speed": 1.1, "language": "cs" }), "zonos")
    }

    #[test]
    fn a_speak_draft_names_its_voice_file_and_a_real_model() {
        crate::i18n::set_for_thread(crate::i18n::Lang::Uk);
        let draft = draft();
        let recipe = &draft.recipe;
        assert_eq!(
            (recipe.kind, &recipe.params["model"], draft.model.as_str()),
            (Kind::Speak, &json!("zonos"), "zonos")
        );
        assert_eq!((&recipe.params["speed"], &recipe.params["language"]), (&json!(1.1), &json!("cs")));
        assert_eq!(recipe.voices, [VoiceIn { id: "anna".into(), file: "voice-0.mimvoice".into() }]);
        assert_eq!(recipe.texts.concat(), lines(50, 100));
        assert_eq!((&draft.parts, draft.parts.len()), (&text_units(recipe).unwrap(), 2));
        assert_eq!(draft.language, "uk", "the app's, not the text's");
    }

    fn ready() -> AppState {
        crate::i18n::set_for_thread(crate::i18n::Lang::En);
        let mut s = AppState::default();
        s.shell.asked = Some(Vec::new());
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        s
    }

    fn begin(s: &mut AppState, folder: &Folder) -> bool {
        start_in(s, 7, draft(), |_| Some(folder.dir()))
    }

    fn answer(s: &mut AppState, id: u64, result: Result<Value, EngineError>) -> Vec<(u64, Result<Pack, String>)> {
        let ended = on_engine(s, &EngineMsg::Response { id, result });
        ended.into_iter().map(|(id, exported)| (id, exported.and_then(Exported::pack))).collect()
    }

    #[test]
    fn the_voice_is_exported_into_the_items_folder_and_then_the_recipe_is_written() {
        let (mut s, folder) = (ready(), Folder::new("pack"));
        let (voice, recipe) = (folder.dir().join("voice-0.mimvoice"), folder.dir().join("recipe.json"));
        assert!(begin(&mut s, &folder));
        let asked = ("voices.export".to_owned(), json!({ "id": "anna", "dest": voice }));
        assert_eq!(s.shell.asked, Some(vec![asked]));
        voice.write("PK voice").unwrap();
        assert!(answer(&mut s, 99, Ok(json!({}))).is_empty() && !recipe.exists(), "another request's answer");

        let mut packed = answer(&mut s, 1, Ok(json!({ "path": voice, "bytes": 8 })));
        let (id, Ok(pack)) = packed.remove(0) else { panic!() };
        assert_eq!((id, packed.len()), (7, 0));
        let written: Recipe = serde_json::from_str(&recipe.read_to_string().unwrap()).unwrap();
        assert_eq!(written, draft().recipe);
        assert_eq!(written, pack.draft.recipe);
        let files: Vec<_> = pack.files.iter().map(|f| (f.name.as_str(), &f.path, f.bytes)).collect();
        let bytes = recipe.metadata().unwrap().len();
        assert_eq!(files, [("recipe.json", &recipe, bytes), ("voice-0.mimvoice", &voice, 8)]);
        assert!(answer(&mut s, 1, Ok(json!({}))).is_empty(), "it is packed once");
    }

    #[test]
    fn the_recipe_waits_for_every_voice() {
        let (mut s, folder) = (ready(), Folder::new("pack-two"));
        let mut two = draft();
        two.recipe.voices.push(VoiceIn { id: "ben".into(), file: "voice-1.mimvoice".into() });
        assert!(start_in(&mut s, 7, two, |_| Some(folder.dir())));
        for name in ["voice-0.mimvoice", "voice-1.mimvoice"] {
            folder.dir().join(name).write("PK").unwrap();
        }
        assert!(answer(&mut s, 2, Ok(json!({}))).is_empty() && !folder.dir().join("recipe.json").exists());
        let packed = answer(&mut s, 1, Ok(json!({})));
        assert!(matches!(&packed[..], [(7, Ok(pack))] if pack.files.len() == 3));
    }

    #[test]
    fn an_engine_that_refuses_the_export_fails_the_packing_with_its_sentence() {
        let (mut s, folder) = (ready(), Folder::new("pack-refused"));
        begin(&mut s, &folder);
        let why = "This voice was made by a model for personal use.";
        let packed = answer(&mut s, 1, Err(EngineError::new("bad_request", why)));
        assert!(matches!(&packed[..], [(7, Err(said))] if said == why));
        assert!(!folder.dir().join("recipe.json").exists());
        assert!(answer(&mut s, 1, Ok(json!({}))).is_empty());
    }

    #[test]
    fn a_voice_file_that_is_not_there_fails_the_packing() {
        let (mut s, folder) = (ready(), Folder::new("pack-gone"));
        begin(&mut s, &folder);
        let packed = answer(&mut s, 1, Ok(json!({})));
        assert!(matches!(&packed[..], [(7, Err(said))] if *said == t("voices.save_file_failed")));
    }

    #[test]
    fn packing_starts_over_and_only_with_a_ready_engine() {
        let (mut s, folder) = (ready(), Folder::new("pack-again"));
        s.shell.set_engine(EngineStatus::Starting { since: 0.0 });
        assert!(!start_in(&mut s, 7, draft(), |_| panic!("no folder is made")));
        s.shell.set_engine(EngineStatus::Ready { device: None, tts: None, rvc: None });
        assert!(!start(&mut s, 7, draft()), "a scripted run has no folder");
        assert_eq!(s.shell.asked, Some(vec![]));

        assert!(begin(&mut s, &folder) && begin(&mut s, &folder));
        folder.dir().join("voice-0.mimvoice").write("PK").unwrap();
        assert!(answer(&mut s, 1, Err(EngineError::new("internal", "no"))).is_empty(), "the first one is forgotten");
        assert_eq!(answer(&mut s, 2, Ok(json!({}))).len(), 1);
    }

    #[test]
    fn a_finished_pack_is_read_from_its_folder() {
        let (mut s, folder) = (ready(), Folder::new("pack-read"));
        begin(&mut s, &folder);
        assert!(read(&folder.dir()).is_err() && is_running(&s, 7) && !is_running(&s, 8));
        folder.dir().join("voice-0.mimvoice").write("PK voice").unwrap();
        let (_, Ok(pack)) = answer(&mut s, 1, Ok(json!({}))).remove(0) else { panic!() };
        let again = read(&folder.dir()).unwrap();
        assert_eq!((&again.draft.recipe, &again.draft.parts), (&pack.draft.recipe, &pack.draft.parts));
        assert_eq!((again.draft.model, again.draft.language), (pack.draft.model, pack.draft.language));
        let sizes = |files: &[File]| files.iter().map(|f| (f.name.clone(), f.bytes)).collect::<Vec<_>>();
        assert_eq!(sizes(&again.files), sizes(&pack.files));
        assert!(!is_running(&s, 7));
        folder.dir().join("voice-0.mimvoice").remove_file().unwrap();
        assert!(read(&folder.dir()).is_err());
    }

    /// A second is `44_100 * 2` bytes.
    pub(in crate::ui) fn wav(seconds: f64) -> Vec<u8> {
        let samples = vec![0_u8; (seconds * 44_100.0) as usize * 2];
        let mut head = [b"WAVEfmt ".as_slice(), &16_u32.to_le_bytes(), &[1, 0, 1, 0]].concat();
        head.extend(44_100_u32.to_le_bytes());
        head.extend(88_200_u32.to_le_bytes());
        head.extend([2, 0, 16, 0]);
        head.extend(b"data");
        head.extend((samples.len() as u32).to_le_bytes());
        let size = (head.len() + samples.len()) as u32;
        [b"RIFF".as_slice(), &size.to_le_bytes(), &head, &samples].concat()
    }

    /// Recordings of the voice "anna" of 1, 2 and 10.5 seconds, as the engine names them.
    fn recorded(folder: &Folder) -> Vec<Recording> {
        let dataset = dataset(&folder.dir(), "anna").unwrap();
        dataset.create_dir_all().unwrap();
        for (name, seconds) in [("part10.wav", 10.5), ("part2.wav", 2.0), ("part1.wav", 1.0)] {
            dataset.child(name).unwrap().write(wav(seconds)).unwrap();
        }
        for name in ["meta.json", "part3.wav.tmp", "partial.wav", "part.wav"] {
            dataset.child(name).unwrap().write("not a recording").unwrap();
        }
        recordings::list(&folder.dir(), "anna").unwrap()
    }

    fn names<'a>(files: impl IntoIterator<Item = &'a FullPath>) -> Vec<String> {
        files.into_iter().map(|file| file.as_path().file_name().unwrap().to_string_lossy().into_owned()).collect()
    }

    /// The app sends what `epochs` and `paid` in `crates/worker/src/recipe/train.rs` take.
    #[test]
    fn a_training_draft_lists_the_dataset_in_order_and_measures_minutes_times_epochs() {
        const PARAMS_THE_WORKER_TAKES: [&str; 1] = ["epochs"];
        let folder = Folder::new("train");
        let recorded = recorded(&folder);
        assert_eq!(names(recorded.iter().map(|file| &file.path)), ["part1.wav", "part2.wav", "part10.wav"]);
        let units = train_units(length_ms(&recorded).unwrap(), 300);
        let draft = train("anna", recorded.clone(), 300, units);
        let recipe = &draft.recipe;
        assert_eq!((recipe.kind, &recipe.params), (Kind::Train, &json!({ "epochs": 300 })));
        assert!(recipe.params.as_object().unwrap().keys().all(|key| PARAMS_THE_WORKER_TAKES.contains(&key.as_str())));
        assert_eq!(recipe.dataset, ["data-00.wav", "data-01.wav", "data-02.wav"]);
        assert_eq!(recipe.voices, [VoiceIn { id: "anna".into(), file: "voice-0.mimvoice".into() }]);
        assert!(recipe.texts.is_empty() && recipe.chapters.is_empty() && recipe.media.is_none());
        assert_eq!((draft.parts, draft.model.as_str()), (vec![68], "rvc"));
        assert_eq!(draft.recordings, recorded);
        let many: Vec<Recording> = std::iter::repeat_n(recorded[0].clone(), 120).collect();
        let names = train("anna", many, 1, 1).recipe.dataset;
        assert_eq!((names[99].as_str(), names[100].as_str()), ("data-99.wav", "data-100.wav"));
    }

    #[test]
    fn a_recording_that_is_no_sound_cannot_be_measured() {
        let folder = Folder::new("train-bad");
        let recorded = recorded(&folder);
        recorded[1].path.write("no sound").unwrap();
        assert!(length_ms(&recorded).is_err());
        recorded[1].path.remove_file().unwrap();
        assert!(length_ms(&recorded).is_err());
        assert!(recordings::list(&folder.dir(), "ben").unwrap().is_empty());
    }

    /// The item's folder, where [`super::super::folder`] makes it, and the finished pack.
    fn packed_training(folder: &Folder, units: u64) -> (FullPath, Pack) {
        let recorded = recorded(folder);
        let (mut s, own) = (ready(), folder.dir().join("away").child("7").unwrap());
        own.create_dir_all().unwrap();
        assert!(start_in(&mut s, 7, train("anna", recorded, 300, units), |_| Some(own.clone())));
        own.join("voice-0.mimvoice").write("PK voice").unwrap();
        let (_, Ok(pack)) = answer(&mut s, 1, Ok(json!({}))).remove(0) else { panic!() };
        (own, pack)
    }

    #[test]
    fn the_recordings_are_sent_from_where_they_are() {
        let folder = Folder::new("train-pack");
        let (own, pack) = packed_training(&folder, 68);
        let sent: Vec<_> = pack.files.iter().map(|file| (file.name.as_str(), names([&file.path])[0].clone())).collect();
        let expected = [
            ("recipe.json", "recipe.json"),
            ("voice-0.mimvoice", "voice-0.mimvoice"),
            ("data-00.wav", "part1.wav"),
            ("data-01.wav", "part2.wav"),
            ("data-02.wav", "part10.wav"),
        ];
        assert_eq!(sent, expected.map(|(name, file)| (name, file.to_owned())));
        assert_eq!(pack.files[3].bytes, 2 * 88_200 + 44);
        assert!(!own.join("data-00.wav").exists());

        let again = read(&own).unwrap();
        let sizes =
            |files: &[File]| files.iter().map(|f| (f.name.clone(), f.path.clone(), f.bytes)).collect::<Vec<_>>();
        assert_eq!(sizes(&again.files), sizes(&pack.files));
        assert_eq!((again.draft.parts, again.draft.model), (pack.draft.parts, pack.draft.model));
        assert_eq!((again.draft.recipe, again.draft.recordings), (pack.draft.recipe, pack.draft.recordings));
    }

    #[test]
    fn nothing_is_read_or_written_before_the_pack_is_made() {
        let (mut s, folder) = (ready(), Folder::new("pack-later"));
        assert!(begin(&mut s, &folder));
        folder.dir().join("voice-0.mimvoice").write("PK voice").unwrap();
        let mut ended = on_engine(&mut s, &EngineMsg::Response { id: 1, result: Ok(json!({})) });
        assert!(!folder.dir().join(RECIPE).exists());
        assert!(ended.remove(0).1.unwrap().pack().is_ok() && folder.dir().join(RECIPE).is_file());
    }

    #[test]
    fn a_recording_that_changed_since_the_packing_ends_the_pack() {
        for change in [|file: &FullPath| file.write(wav(2.5)).unwrap(), |file: &FullPath| file.remove_file().unwrap()] {
            let folder = Folder::new("train-changed");
            let (own, pack) = packed_training(&folder, 68);
            change(&pack.files[3].path);
            assert!(read(&own).is_err());
        }
    }

    #[test]
    fn a_training_on_other_recordings_than_were_paid_for_is_no_pack() {
        for (units, is_paid) in [(68, true), (67, false), (69, false)] {
            let folder = Folder::new("train-units");
            let draft = train("anna", recorded(&folder), 300, units);
            assert_eq!(check(&draft).is_ok(), is_paid, "{units}");
        }
    }

    #[test]
    fn packing_starts_with_an_empty_folder() {
        let (mut s, folder) = (ready(), Folder::new("pack-left"));
        let old = ["out-0000.wav.part", "voice-0.mimvoice"].map(|name| folder.dir().child(name).unwrap());
        old.iter().for_each(|file| file.write("another job's").unwrap());
        assert!(begin(&mut s, &folder) && folder.dir().is_dir());
        assert!(old.iter().all(|file| !file.exists()));

        old[0].write("a file, not a folder").unwrap();
        s.shell.asked = Some(Vec::new());
        assert!(!start_in(&mut s, 7, draft(), |_| Some(old[0].clone())));
        assert_eq!(s.shell.asked, Some(vec![]), "nothing is asked when it cannot be emptied");
    }

    #[test]
    fn a_trained_voice_in_the_folder_is_moved_aside_or_nothing_starts() {
        let (mut s, folder) = (ready(), Folder::new("pack-trained"));
        let all = folder.dir().join("away");
        let own = all.child("7").unwrap();
        own.create_dir_all().unwrap();
        own.join(super::super::TRAINED).write("PK trained").unwrap();
        assert!(start_in(&mut s, 7, draft(), |_| Some(own.clone())));
        let kept = all.join("7-kept-1");
        assert_eq!(kept.join(super::super::TRAINED).read_to_string().unwrap(), "PK trained");
        assert_eq!(own.read_dir().unwrap().count(), 0);
        keep_rest(&kept, false).unwrap();
        assert!(kept.join(super::super::TRAINED).is_file());

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let may_write = |mode| std::fs::set_permissions(&all, std::fs::Permissions::from_mode(mode)).unwrap();
            let kept = own.join(super::super::TRAINED);
            kept.write("PK another").unwrap();
            may_write(0o555);
            // The system lets root write anywhere.
            let is_root = std::fs::write(all.join("probe"), "").is_ok();
            s.shell.asked = Some(Vec::new());
            let starts = start_in(&mut s, 7, draft(), |_| Some(own.clone()));
            may_write(0o755);
            assert!(is_root || !starts && kept.is_file() && s.shell.asked == Some(vec![]));
        }
    }

    #[test]
    fn the_answers_of_the_next_engine_are_not_taken_for_the_old_ones() {
        let (mut s, folder) = (ready(), Folder::new("pack-exit"));
        begin(&mut s, &folder);
        on_engine(&mut s, &EngineMsg::Exited { code: None, stderr_tail: String::new() });
        assert!(answer(&mut s, 1, Ok(json!({}))).is_empty());
    }

    /// A file of the user's, outside the item's folder.
    fn film(folder: &Folder, name: &str) -> FullPath {
        let film = folder.dir().join("films").child(name).unwrap();
        film.parent().unwrap().create_dir_all().unwrap();
        film.write("a film").unwrap();
        film
    }

    fn dub_of(film: &FullPath) -> Draft {
        let params = json!({ "path": film, "voice_id": "anna", "target_language": "cs", "output": "video" });
        dub(params, film, 734.02, "zonos")
    }

    #[test]
    fn a_dub_draft_names_the_media_by_its_extension_and_measures_whole_seconds() {
        let folder = Folder::new("dub-draft");
        for (name, media) in [
            ("Our Film.MP4", "media.mp4"),
            ("a.matroska", "media.matroska"),
            ("talk", "media.bin"),
            ("a.b c", "media.bin"),
            ("a.recording", "media.bin"),
            ("a.відео", "media.bin"),
        ] {
            let draft = dub_of(&film(&folder, name));
            let recipe = &draft.recipe;
            assert_eq!((recipe.kind, recipe.media.as_deref()), (Kind::Dub, Some(media)));
            assert_eq!((&draft.parts, draft.model.as_str()), (&vec![735], "zonos"));
            assert_eq!(recipe.voices, [VoiceIn { id: "anna".into(), file: "voice-0.mimvoice".into() }]);
            let params = json!({ "voice_id": "anna", "target_language": "cs", "output": "video", "model": "zonos" });
            assert_eq!(recipe.params, params, "the folders of this computer are not sent");
        }
        let film = film(&folder, "a.mp4");
        assert_eq!(dub(json!({}), &film, 735.0, "zonos").parts, [735], "a repeated draft has the same units");
    }

    #[test]
    fn the_users_file_is_sent_from_where_it_is() {
        let (mut s, folder) = (ready(), Folder::new("dub-pack"));
        let film = film(&folder, "Our Film.MP4");
        let own = folder.dir().join("item");
        assert!(start_in(&mut s, 7, dub_of(&film), |_| Some(own.clone())));
        own.join("voice-0.mimvoice").write("PK voice").unwrap();
        let (_, Ok(pack)) = answer(&mut s, 1, Ok(json!({}))).remove(0) else { panic!() };
        for pack in [pack, read(&own).unwrap()] {
            let files: Vec<_> = pack.files.iter().map(|f| (f.name.as_str(), &f.path)).collect();
            let expected = [
                ("recipe.json", &own.join("recipe.json")),
                ("voice-0.mimvoice", &own.join("voice-0.mimvoice")),
                ("media.mp4", &film),
            ];
            assert_eq!((files, pack.files[2].bytes), (expected.to_vec(), 6));
            assert_eq!((pack.draft.parts, pack.draft.media), (vec![735], Some(film.clone())));
        }
        assert!(!own.join("media.mp4").exists(), "it is not copied");
        let sent = own.join("recipe.json").read_to_string().unwrap();
        assert!(!sent.contains("films") && !sent.contains("Our Film"), "{sent}");
    }

    #[test]
    fn a_film_in_the_data_folder_is_found_after_the_folder_is_moved() {
        let (mut s, folder) = (ready(), Folder::new("dub-moved"));
        // On Windows this is the `\\?\` form of the folder, and the film has the plain one.
        let base = FullPath::full(std::fs::canonicalize(folder.dir().as_path()).unwrap()).unwrap();
        let (old, new) = (base.join("old"), base.join("new"));
        let film = FullPath::full(old.join("outputs/film.mp4").plain().unwrap()).unwrap();
        let own = old.join("away/7");
        film.parent().unwrap().create_dir_all().unwrap();
        film.write("a film").unwrap();
        assert!(start_in(&mut s, 7, dub_of(&film), |_| Some(own.clone())));
        own.join("voice-0.mimvoice").write("PK voice").unwrap();
        assert_eq!(answer(&mut s, 1, Ok(json!({}))).len(), 1);
        std::fs::rename(old.as_path(), new.as_path()).unwrap();
        let pack = read(&new.join("away/7")).unwrap();
        assert_eq!(pack.draft.media, Some(new.join("outputs/film.mp4")));
    }

    #[test]
    fn a_media_file_that_changed_or_went_is_not_sent() {
        let (mut s, folder) = (ready(), Folder::new("dub-changed"));
        let film = film(&folder, "a.mp4");
        let own = folder.dir().join("item");
        assert!(start_in(&mut s, 7, dub_of(&film), |_| Some(own.clone())));
        own.join("voice-0.mimvoice").write("PK voice").unwrap();
        assert_eq!(answer(&mut s, 1, Ok(json!({}))).len(), 1);
        film.write("another film").unwrap();
        assert_eq!(read(&own).err().unwrap().kind(), io::ErrorKind::InvalidData);
        film.remove_file().unwrap();
        assert_eq!(read(&own).err().unwrap().kind(), io::ErrorKind::NotFound);
    }
}
