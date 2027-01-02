# Results and export

## Saved results (`output_format`)

`tts.generate`, `redub.dub` and `redub.render` save each finished result as **one file** in `<data>/outputs`:
`<YYYYMMDD_HHMMSS>.<ext>` (Speak) or `edit_<YYYYMMDD_HHMMSS>.<ext>` (Redub; `redub_` until 0.13), `<ext>` being the request's
`output_format` (`wav` default, `mp3`, `flac`, `ogg`, `opus`, `m4a`, `aiff`; `aif`/`oga`/`wave` aliases as in
`audio.export`). A name that something has gets `_2`, `_3`, ...: a file in `outputs` with any extension, a sidecar, a
playback WAV or a folder in `takes/`, in any case of the letters. While the engine runs it gives no name twice, so two
results that are saved at once in two formats have two, and so has one that is saved after another one was deleted.
- The file, and the video beside a Redub, is made in `outputs` under a temporary name,
  `<name>.<ext>.part-<16 hex>.<ext>`, which `outputs.list` skips. A rename gives it its name when it is whole. A file
  that another program has given that name meanwhile stays, whatever its extension, and the result gets the next name;
  the engine looks before each try of the rename, which on Windows replaces nothing. A video has the name of its sound,
  and ends its job with an error when a file with that very name is there. What an engine leaves that was killed at
  this, such a file or the temporary one of a sidecar, is deleted at the next start, by a name that only the engine
  gives: a file that the user put into `outputs` stays.
- `wav` is written directly (16-bit PCM, 44.1 kHz mono). Every other format is encoded from a 16-bit 44.1 kHz playback WAV
  written first to `<data>/tmp/play/<same name>.wav`, with the `audio.export` encoders at quality `high` (MP3 320 kbps,
  Ogg Vorbis q7, Opus 128 kbps at 48 kHz, AAC 256 kbps; FLAC/AIFF lossless); without ffmpeg libsndfile writes wav, mp3,
  flac, ogg and aiff. MP3 cannot store RVC's 40 kHz: the track is always 44.1 kHz by then.
- The playback WAV in `tmp/play` is deleted at the next engine start. Should the encoder fail after the audio was made,
  the result is kept as `<name>.wav` in outputs (`"format":"wav"`, logged) rather than lost. The format is checked when
  the job starts.
- **App side:** the Results headers of Speak and Redub have a "Save as WAV" chip (one setting for both, `output_format`
  in `settings.json`, default `wav`); it lists the formats of `formats.list` `export`. The app plays `path_play`, and
  "Show in folder", "Open file" and "Export as..." use `path` (an export encodes from `path_play` while it exists).
  Fields `path_wav` / `path_mp3` of earlier versions are gone.
- **Sidecar.** Next to every saved result the engine writes `<same stem>.result.json` (atomically: a temporary file,
  then a rename, which replaces no file as above; a failure is logged and the result kept), so the result comes back after a restart (`outputs.list`):
  `{"version":1,"created":<unix s>,"kind":"speak|redub","voice_id","voice_name","language","accent","duration_s",
  "elapsed_s","format","path","video_path","ai_generated","licence"}` (`ai_generated` is `false` for a subtitles result of sound that is not generated speech;
  `licence` is the license the result was made under, `"MVX-0427193"`, or `null` in Personal mode and for a
  sidecar written before the field existed. A subtitles result of the user's own sound is `ai_generated:false`; one
  of generated speech takes `ai_generated:true` and the `licence` of its source)
  plus, for Speak, `"text"` (the whole text), and for Redub `"mode"`
  (`dub` | `convert` | `respeak` | `subtitles` | `tracks`; a `redub.render` with `"result_mode":"dub"` records `dub`),
  `"source_name"` (the source file's name), `"to"` (the language spoken: a dub's target, a respeak's text language)
  and `"language"` (a dub: the detected source language; a respeak or subtitles: the text language; a convert:
  `null`). A subtitles result has no voice: no `voice_id`, `voice_name`, `accent` or `to`. Speak, dub, respeak
  and subtitles results also record `"segments":[{"start","end","text"}, ...]`: where each spoken piece sits in the
  saved file, in seconds rounded to 3 decimals (Speak: each synthesized segment, the pause after it excluded; dub /
  respeak: each clip as placed in the final track, its spoken text; subtitles: the lines given, at their times in the
  source). A convert has no text and no `segments`, nor has a sidecar written
  before the field existed. Speak, dub and respeak record `"unsaid": [text, ...]` when there are pieces that may lack
  words ("Words left out" in [Speech](05-speech.md)). `outputs.list` does not return them. `path` / `video_path` are the
  absolute paths at save time; `outputs.list` uses the files found next to the sidecar, so a moved data folder still
  works. `outputs.delete` deletes the sidecar with its result. A result that is deleted before its sidecar is written
  gets none.
- **How a Speak result was made.** Its sidecar also holds `sha256` (of the file at `path`, in hex) and `settings`, as
  used after every fallback: `model` (the one that spoke, `holos` included), `speed`, `expressiveness`, `quality`,
  `voice_match` (the request's value clamped to 0-1), `accent`, `native_voice` (the native clip that spoke, `male` or
  `female`, else `null`), `converter` (what converted the voice: `zero-shot`, `rvc` or `null`) and `index_rate` (the
  rate RVC ran with, which a foreign language or a native clip can hold below `voice_match`; `null` without RVC). The
  numbers are those of the request after clamping; the app sends 32-bit floats, so its `0.8` reads
  `0.800000011920929`. `voice_created` is `created` of the voice as it stood in `voice.json`, absent when that had
  none: with `voice_id` it tells the voice from a later one with the same id. Each of its `segments` also has:
  - `original`: its share of `text` (NFC), marks included. Together they are the whole `text` plus the added marks,
    with two exceptions: a place that the cut goes through is recorded as its spoken words in both segments, and
    `spoken` without `spoken_pieces` gives the spoken words. When the engine loses its place in the text, or would have
    too much to try to find it (as between two long runs of the same sign), it does not guess: the sound is saved, no
    segment has `original` (nor `pieces`, `mark_added`), and the log says where.
  - `pieces`: only when a place is said differently from how it is written: `original` in pieces as `text.normox`
    answers them, `text` as said and `was` as written. A place that begins or ends within a letter (NFC), such as an
    accent of its own, has the whole letter: `{"text":"é","was":"e"}`.
  - `style` (`whisper`, `shout`, `sad`, `happy`, `angry` or `null`) and `speed` (`slow`, `fast` or `null`): the marks it
    was spoken with. `settings.speed` is apart from these.
  - `paragraph`: `true` when a paragraph ends after it.
  - `samples`: `[from, to]` of its speech in 44.1 kHz samples, the pause after it excluded.
  - `voice`: a fingerprint, 16 hex characters, of the files the voice went in by: the voice's clip that spoke
    (`reference_<language>.wav` when the voice has one for the result's `language`, else `reference.wav`); or, when a
    native clip spoke, that clip and `reference.wav`, which gave the converter the timbre or the pitch. When RVC
    converted, also `rvc/model.pth`, and `rvc/model.index` when `index_rate` is above 0. Absent from every segment when
    one of these files could not be read, or was replaced while the segments were made, even if it was put back.
  - `mark_added`: the style and speed marks that the engine wrote into `original`, before its first spoken word,
    because cut on its own it would not get them (a later piece of a long sentence): `["whisper"]`. Absent otherwise.
  - `unsaid`: `true` when this segment is one of those that may lack words, as the list `unsaid` of the sidecar does not
    tell two with the same text apart. Absent otherwise. `parts.*` take any other value as absent.
  - `licence`: only in a result of [`parts.save`](#partssave-a-new-result-from-the-chosen-takes) whose takes were not
    all made under the same one: that of this segment, or `null` for a Personal one. `labels` beside `segments` proves
    them then: the SHA-256 (hex) of the JSON array of the `sha256`, the `licence` of the result and `[samples, licence]`
    of each segment, as Python's `json.dumps` writes it. Without `labels` that fit, or when the licenses together are
    not those of the file, each segment has the licenses of the file, and is Personal when the file is. A file without a
    tag that can be read has those of the sidecar, but none when that has a `licence` here or `labels` that do not fit:
    it was changed, and `parts.*` take the whole result as Personal. It is no signature: it tells a damaged or mixed up
    sidecar.
- **Pre-buffer rule (client).** Chunk 0 is played as soon as it arrives and later chunks are queued gaplessly behind
  it; the segment growth schedule keeps `rtf` of the later chunks near 1 (measured 1.05-1.4). A client that wants to
  avoid underruns on slower hardware estimates the total speech `S = duration_s(chunk 0) * sum(segment_chars) /
  segment_chars[0]` and holds chunk 0 back for `max(0, rtf * (S - duration_s(chunk 0)) - S)` seconds, taking `rtf`
  from chunk 0 (a first estimate) and refining it with each new chunk. With `rtf <= 1` this is 0: start at once.

## Watermark and AI-generated tag

Generated speech always carries a mark in the sound, very small changes in loudness, and the metadata comment
`AI-generated with Mimvox`; no setting or parameter turns them off.
- **What the mark is.** Narrow bands of the sound (300 Hz to about 7 kHz) get up to 0.5 dB louder or quieter in a pattern
  that repeats about every 2 seconds and carries a number: the license number, or 0 for "Mimvox, no license". It only
  scales what is there, so pauses stay silent.
- **Watermark.** The engine marks each segment's final speech, after RVC or the zero-shot converter, before it is
  joined, mixed or saved: every `tts.generate` segment (so every `tts.chunk` and result, the API's and MCP's too), every
  book segment, every `redub.dub` / `redub.render` respeak clip and converted chunk (not the quiet chunks a convert
  copies from the source, not the source's background or kept sound), and both files of a `voices.design` take. The
  pauses a book or a dub inserts are not marked. The mark comes after every change of speed, which can make
  it unreadable. Chatterbox's speech carries Resemble AI's Perth watermark as well, from the model itself; a converter's
  output does not. Clips under 0.1 s are only tagged. Not marked: recordings, imports, references, previews, warm-ups,
  music-removal stems, subtitles results.
  Marking runs in the engine, on the processor. Speech that cannot be marked is not kept: the generation fails with
  `internal`; a full disk or a file the system refuses to write gives its own error instead, with the app's sentence for
  it.
- **Tag.** The comment is `AI-generated with Mimvox` in Personal mode and `AI-generated with Mimvox, licence
  MVX-0427193` under a license. It is written into the results (`tts.chunk` files, saved Speak and Redub results and
  their playback WAVs, book chapters and the M4B, design takes) and into the videos `redub.dub` / `redub.render` mux.
  `audio.export` and `video.export` keep it when their source is generated speech: a file that carries the comment,
  or a result whose sidecar says `"ai_generated":true` or, from before that field, is not one of `subtitles`.
  A file keeps the license it was made under, whatever mode the
  engine is in when it is exported, converted or muxed: the file's own comment wins, the sidecar's `licence` counts
  when the file has none. Sound joined from several files (`video.export` with parts, the book's M4B) names the licenses
  of its generated parts: `AI-generated with Mimvox, licences MVX-0000011, MVX-0427193` for more than one, and
  `licence` in the sidecar is then `"MVX-0000011, MVX-0427193"`. Such work is licensed. It is tagged as Personal only when
  a generated part was made without a license. Mimvox 0.12 and older reads a tag with several licenses as Personal.
  The tag is always rebuilt from the license numbers, never copied as text. A book chapter takes the licenses its
  segments were made under, and the M4B those of its chapters. `redub.render` with `mode:"subtitles"` keeps the tag and
  license of a generated source, in the audio, the playback WAV and the video.

## `watermark.read` (whose license made a file)
Listens for the mark in any audio or video, in both modes. One file at a time, beside speaking; `watermark.cancel` stops
it at once. What an answer means:

| `found` | `readable` | `licence` | `marks` | Meaning |
| --- | --- | --- | --- | --- |
| `true` | `true` | `"MVX-0427193"` | that license only | the mark at `marks` names this license, which is evidence, not proof; other parts may be unread or made by others |
| `true` | `true` | `null` | `null` only | the mark names no license |
| `true` | `true` | `null` | different ones | a join: each part of `marks` is its own answer, none speaks for the file |
| `true` | `false` | `null` | empty | only the file's tag says Mimvox |
| `false` | `false` | `null` | empty | no sign of Mimvox, which does not prove that it was not used |

- **`tag`** is the license the file's comment names, or several: `"MVX-0000011, MVX-0427193"`. Anybody can write or
  remove a comment, so `found` through the tag alone (`readable` false) proves nothing: it never fills `licence`.
- The file is opened inside the job, so one that cannot be read ends it with `watermark.error`. `seconds` is what was
  decoded: a file's header may give a wrong length or none. With none, `progress` is an estimate.
- The file is read in stretches of about two minutes, so a book of 20 hours needs no more memory than a short file. The
  mark is judged over 17, 29 and 58 seconds. Of marked parts inside 10 minutes of other speech, 14 in 20 were found at
  20 seconds and 56 of 60 at 40. `start` and `end` are mostly right to 6 seconds (the furthest measured was 12), and
  pauses of up to a minute without a mark do not split a part.
- A number is given only when it fits the sound far better than chance and than any other number, and fits all of the
  window alike: speech of several licenses can fit a number that is none of theirs. Speech without a mark gets none, nor
  does music whose beat repeats with the mark.
- A number is evidence, not proof. Several marks laid over each other, or cuts between several licenses that all
  fall on the mark's own grid, can still give a number that is none of theirs.
- Only when nothing is found at the file's own speed, a minute at its start, its middle and its end is tried at 0.9 to
  1.1 of it, with and without a change of pitch. A sped-up part elsewhere in a long file is missed, and so is one in a
  file where another mark was read.

## `outputs.list` (the saved results, after a restart too)
- `books/` and other folders in `<data>/outputs` are skipped.
- One entry per result: the files with one stem are one entry (`edit_<stamp>.mp3` + `edit_<stamp>.mp4` + its
  sidecar).
- A result saved before sidecars (`legacy: true`) is recognized by its name only: `<YYYYMMDD_HHMMSS>[_N]` is Speak,
  `redub_<YYYYMMDD_HHMMSS>[_N]` is Redub. Any other audio or video file without a sidecar was put there from outside
  and is listed the same way with `external: true` (`legacy` true too): audio as `speak`, a video without audio of the
  same stem as `redub`; `<stem>_export.<ext>` next to a result `<stem>` is an export of it (`audio.export`'s default
  name) and is skipped. The app's refresh button asks again, so files added or removed on disk show at once. Such an
  entry gets `name`, `created` (the file's mtime), `duration_s` (read from the file:
  libsndfile, else ffprobe; cached for the session by path, mtime and size) and `format`; `elapsed_s` and the sidecar
  fields are `null` / absent. A sidecar whose files are gone is skipped. A field of a sidecar that is not of its type is
  left out, or `null`, so one damaged sidecar does not take the others from the list. A number of a sidecar that no
  float holds (`NaN`, `1e400`) is read as `null`, also in the `record` of `parts.open`.
- `licence` and `ai_generated` come from the sidecar; no file is opened for them. A row with `ai_generated` true and no
  `licence` is a Personal result, which [Commercial mode](01-messages.md#commercial-mode) does not export; with `false`
  (subtitles on the user's own sound) it does. Without a sidecar `licence` is `null`; `ai_generated` is `true` for a
  result known by its name, else `null`. The export reads the file's own tag first, so a tag can still decide otherwise.
- A Speak entry has `parts`: whether the app can open it as [parts](#partsopen-a-saved-speak-result-as-parts). `ok`
  needs a sidecar with `sha256`, `settings` and an `original` in each of its `segments`; `old_record` is one without
  `settings`, as the cloud or an older Mimvox wrote it; `no_record` is any other: no sidecar, one with a gap, as when the engine lost
  its place in the text, or a damaged one, in which a field that `parts.*` reads is not of its type. A file that is a
  link to another one is `no_record` too, as both names would share what is kept for one file, and `parts.*` refuses it.
  In [Commercial mode](01-messages.md#commercial-mode) an entry that would be `ok` is `personal_file` when its sidecar
  names no license, and else `personal_takes` when one of its new takes was made without a license, chosen or not: the
  user has to save or delete them in Personal mode first. Takes made under a license do not close it. `sha256` is that
  of the sidecar, and absent when the sidecar has none or something else in its place. The list reads neither the file
  nor its tag for them, so a file replaced since is not noticed here, only by `parts.open`. `tts.done` brings both too.
- A Speak entry also has `takes`: how many of its parts have new takes, made with
  [`parts.make`](#partsmake-parts-of-a-saved-speak-result-made-again), 0 without any. It comes from the state in
  `takes/`, which is read only for the entries of the answer that have a folder there, once for both `takes` and
  `personal_takes`. One that is missing or damaged, that cannot be read or that belongs to an older result of the name
  counts as 0, and the list deletes nothing. So does one with the note of a
  [`parts.save`](#partssave-a-new-result-from-the-chosen-takes) whose new result is there as it was written. While it
  cannot be read, nothing says that every take was made under a license, so the entry is `personal_takes` in Commercial
  mode.
- A Speak entry that [`parts.save`](#partssave-a-new-result-from-the-chosen-takes) made has `made_again`, `{"parts":3,"of":24}`:
  how many parts of the first result came from a new take, and how many it had. Its `elapsed_s` is `null`.
- Every answer and event of `parts.*` has `parts` and `takes` too, and with them `counted`, the number of this count.
  The engine raises it while nothing can change the takes of the result, so of two counts of a result the higher number
  is the newer one, in whatever order they come: the last events of a job can come after the answer to a deletion and be
  from before it. The number starts again with the engine. A list has none, and can also come after an event and be from
  before it.
- For a `null` `path_play` ask `outputs.play`.
- **App side:** once the engine is ready Speak and Redub each ask for their kind (`limit` 50) and fill their Results
  panels; results finished this session go on top. "Show older" at the bottom (shown while `more`) asks with `before`. A
  legacy entry shows its file name as the title (and, on Redub, "Redubbed" for its unknown mode). After an engine
  restart the list is asked again and merged by file name: a Speak card that is shown already gets the `parts` and
  `takes` of its entry, and an entry with another `sha256` than the card takes its place. A card also takes both from
  every answer and event of `parts.*`, but for one with a lower `counted` than one before it. A list that was asked for
  before the last of them came does not change what that one said. An entry of a result that was finished after the list
  was asked for is left out, as it can be from before the sidecar was written. The card's Parts button is off, with the
  reason beside it, unless `parts` is `ok`. Beside it the card says how many parts have new takes that are not saved,
  while its parts are closed.

## `outputs.play` (a WAV to play a saved result)
- The decoded copy keeps the file's channels and is made once, in `<data>/tmp/play/<stem>.wav`, for a file in a
  subfolder of `outputs` (a book's chapter) in a folder of its own there (tmp is emptied at every engine start). It is
  made again when the file was written since (edited in another program): a copy older than its file is not used. A
  video path plays its first audio track. `path` is resolved through symlinks before it is checked.
- **App side:** the play button of a take and Redub's "Result" ask for it when their play path is not a WAV on disk
  (a result from an earlier session, or after an engine restart), then play the answer and keep it for the card.
  Here and after a fresh `outputs.list` a card leaves the list only when its file is gone for sure, by the rule of
  [`parts.open`](#partsopen-a-saved-speak-result-as-parts). Otherwise the user hears why it cannot be played.

## `outputs.deleted` (saved results that are gone)
- An `outputs.delete` of any client tells every client by this event which results went, `{"paths":[...]}`: the sounds and
  videos that it deleted, by the absolute paths that `outputs.list` gives them, so both for a result that has both. The
  sidecar and the playback WAV are not named.
- It comes once for each request, before the answer, when everything of these results is gone, also what was kept in
  `takes/`. When an error stops a deletion, the event names what went before that, and the refusal follows it. When
  nothing went there is none, nor for a file in a folder of `<data>/outputs` such as a chapter of a book.
- The engine tells nothing of files that something else deletes, such as a file manager: the next request for such a
  result gets `result_gone`, or `no_record` from `parts.*` when only its sidecar is gone. What is kept for it goes at
  the next start of the engine in both cases.
- A deletion waits until the engine has stored what it is just storing for the result, and that goes with it. A part that
  [`parts.make`](#partsmake-parts-of-a-saved-speak-result-made-again) makes meanwhile is not stored, and its job ends
  with `result_gone`, or with `path.missing` when the folder holds no other file (see
  [`parts.open`](#partsopen-a-saved-speak-result-as-parts)).
- **App side:** the parts of the result close, its `takes` task is stopped or leaves the queue, also while that is paused,
  and notes that wait for it are dropped.

## `parts.open` (a saved Speak result as parts)
- For the app only (`internal` in `methods.json`): `POST /rpc` answers `not_found`, and the API's description and the MCP
  server leave it out.
- `{"path","sha256"}` name the result: `path` lies in `<data>/outputs` itself, not in a folder of it, and `sha256` is the
  one that `outputs.list` or `tts.done` gave with the card that the user pressed. It is never worked out from the file,
  as another result can have the name by then.
- It answers
  `{"path","sha256","parts":"ok","takes","counted","record","voice_changed","cannot_make"?,"marks"?,"state","answers"}`.
  `record` is the sidecar without `voice_created`, which only the engine needs. `voice_changed` is `true` when the files
  the voice goes in by now do not give the `voice` of every segment; a segment without `voice` counts as changed, and so
  does every one while a file of the voice cannot be read.
- `cannot_make` is `{"code","message","reason"?}`, the refusal that
  [`parts.make`](#partsmake-parts-of-a-saved-speak-result-made-again) would give now for something that does not pass by
  itself, with the same sentence, as one check serves both. Here it loads and starts nothing. The first of these that is
  so:

  | What | `code` | `reason` |
  | --- | --- | --- |
  | the voice is gone | `not_found` | |
  | Commercial mode does not allow the voice | `bad_request` | `personal_voice` |
  | this version of Mimvox does not have the model | `not_ready` | |
  | Commercial mode does not allow the model | `bad_request` | `commercial` |
  | the model did not start, is not installed or is turned off | `not_ready` | |
  | the voice has no `reference.wav` anymore | `not_found` | |
  | the converter is not installed, turned off or not known, or the trained model is gone | `not_ready` | |
  | the native clip is gone or not known | `not_ready` | |

  The sentence names the voice or the model, or else the module or the native clips, and advises nothing that does not
  help a result, which keeps its voice and its model. For a module that is installed and turned off it says to turn it on,
  for one that is not there, turned off or not, to install it. A voice is called as it is now, one that is gone as in
  `voice_name` of the sidecar. A name is on one line there, as white space of any kind in it is one space, and
  of one longer than 80 characters come the first 80 and `…`.
- The id of a deleted voice is given again. So a voice whose `created` in `voice.json` is not `voice_created` of the
  sidecar is another one, and the voice of the result counts as gone, unless the files of that voice give the `voice` of
  a segment: then it is the same one, imported again. When one of the two is not there, as in a sidecar that an older
  Mimvox wrote, only `voice_changed` tells.
- `cannot_make` is left out when nothing is in the way. It is also left out for what passes by itself (`loading`,
  `paused`, a busy engine), for a voice of unknown origin, about which the app asks, and when the engine cannot tell, as
  the system refuses a file of the voice or of its converter or its `voice.json` is damaged: the log says so, and
  `parts.make` answers for itself, with `path.denied` for such a file.
- `marks` are the speech marks that the model of the result uses, whether it is installed now or not, as in
  `speech_models` of `hello`. A model that the engine does not know has none, and the app then takes all as used.
- `state` is what [`parts.note`](#partsnote-what-the-user-changed-in-a-part) and
  [`parts.make`](#partsmake-parts-of-a-saved-speak-result-made-again) kept, in the order of the parts:
  `[{"part":2,"edit"?:{"text","pieces"?},"takes"?:[{"take":2,"text","pieces"?,"licence","played","duration_s"?,
  "unsaid"?}],"chosen"?:2}]`. A part with nothing kept is not in it. The original take is number 1 and not among the
  `takes`, and `chosen` is left out while it is the chosen one. `duration_s` is how long `parts.play` plays the take by
  itself. It comes from the `samples` of its segments, so the sound is not opened for it, and a take whose `samples` are
  damaged has none. A take has `"unsaid":true` when words may be missing in one of its segments. Of the original one the
  segment in `record` says both. A state that cannot be read does not stop the result from opening in Personal mode:
  `state` is then empty, and the log says why. In Commercial mode it does, with
  `personal_takes`. In both modes it does, with `path.denied` or `internal`, while the engine can neither end nor undo a
  [`parts.save`](#partssave-a-new-result-from-the-chosen-takes) that was cut off, as nothing tells then whether there
  are takes. A take whose file is gone never does: it is answered as any other.
- `answers` are the `parts.made` and `parts.skipped` of this result so far, by the `id` of each request:
  `{"id","part","take","duration_s"?,"unsaid"?}` or `{"id","part","code","message"}`, also when the take is deleted by
  then, but without `duration_s` and `unsaid`. So an app that did not get an event learns of it here, and
  nothing is made. A damaged one is left out.
- It refuses with a sentence and a `reason`: `result_gone` (`not_found`), else `bad_request` with `no_record` or
  `old_record`, as in `outputs.list`, `result_changed` when the sidecar or the file itself has another `sha256`,
  `personal_takes`, as in `outputs.list`, or before that `personal_file`: here the file's own tag tells the license
  before the sidecar, as for the export, but a sidecar without a `licence` is Personal whatever its `ai_generated` says.
  In Commercial mode a file that is replaced or changed while its tag and its sound are read is `result_changed` too,
  even if it was put back. The file is read whole each time, as its size and time can stay when it is changed. One that
  cannot be read is `bad_request` too.
- `result_gone` says that the file is gone for sure. A result whose file is there and whose sidecar is gone is not gone:
  every request and every job of `parts.*` says `no_record` of it. While `<data>/outputs` is not there or holds no file
  at all but a temporary one of the engine, as when its drive is away, the answer is `not_ready` with `path.missing`,
  also for `outputs.play` without the folder. What the system does not let the engine look at is `path.denied`
  (`bad_request`) or `internal`.
- **App side:** the Parts button of a Speak card sends this, and the answer puts the parts in place of the text box until
  the user goes back, opens a text in Speak or deletes the result. Meanwhile the app sends nothing by itself about the
  hidden text: neither `text.language` nor `text.normox`. A refusal is a toast with the engine's sentence, and with
  `result_gone` the card leaves the list. An answer that comes after one of these, or after another card was pressed,
  opens nothing. A second press on the same card sends nothing while the first has no answer.
- **App side, no new takes:** with `cannot_make` every "Make again" is off and names its `message` to a screen reader, and
  the view shows it once, between its heading and the list; without it, but with `voice_changed`, the view says there that
  new takes can sound different. Playing, choosing, deleting, selecting and editing go on. An open view sends `parts.open`
  again when the engine is ready again, after `voices.changed` and `models`, after a job that gave the voice of the result
  another sample or trained it, and when a task for parts failed. While it shows a `cannot_make`, it does so after
  `engine.language` too, as the sentence is the engine's. It takes over `voice_changed` and `cannot_make` only, never
  `state`, and has one such request under way at a time. A refusal closes the view when the result is gone, another one or
  without its sidecar, or when the mode is another one than at the opening; after any other all stays as it is. An item
  that waits is not touched: `parts.make` decides at its turn.
- **App side, the takes:** the open part lists its takes when it has new ones, the original one first. The chosen one is
  marked, and so is as new each that is not `played`. Their texts show only when these or the words said for them differ.
- **App side, from the queue:** "Open parts" in the row of a `takes` item that ended sends the path and `sha256` that the
  item keeps, as a deleted result has no card. The queue stays on the screen until the answer; then Speak shows the
  parts with the first one of the item open. When these parts are open already, nothing is sent.

## `parts.note` (what the user changed in a part)
- For the app only, as `parts.open`. `{"path","sha256","part"}` with one of `edit`, `chosen` and `played`: `path` and
  `sha256` name the result as in `parts.open`, `part` is the number of a part in it, from 1. `edit` is the whole **unmade
  edit** of the part, a text that no sound was made of yet, and takes the place of the one before; `null` says that there
  is none anymore. It leaves the choice as it is. So the same note twice does no harm.
- `chosen` is the number of the take that is the chosen one from now on, 1 for the original one. A choice takes the place
  of the unmade edit, also when that take was the chosen one already. The `state` of `parts.open` has no `chosen` for the
  original take.
- `played` is the number of a take that started to play, which is not new from then on. The unmade edit and the choice
  stay. A take that is gone, as it can be deleted while its note is on the way, the original one and one that was played
  before are no error, and nothing is written. `takes` in the answer counts the parts with new takes, played or not.
- `edit` holds `text`, as the user sees it, not empty and without white space around it, and `pieces` when a place of it is
  read another way: `text` in the pieces of `text.normox` (`text` as said, `was` as written), which must give it back.
- It answers `{"path","sha256","parts","takes","counted"}`, the last three as under `outputs.list`, and keeps the note
  in `takes/` (see [Data directory
  layout](02-data.md#data-directory-layout-owned-by-the-engine-the-app-only-reads-files-the-engine-names)).
- It holds no sound, so it works in both modes and for a result that does not open. It reads the sidecar only, as the app
  sends it a second after typing. So a file that was changed beside its sidecar is not noticed here: the edit is kept, and
  `parts.open` refuses the result until its file is back.
- It refuses with a `reason`: `result_gone` (`not_found`) when the file is gone, else `bad_request` with `no_record`
  when only the sidecar is, or `result_changed` when that has another `sha256` or is damaged. After each of the three
  the note can be dropped. A `part` that the result does not have, an `edit` that is not whole or holds half a surrogate
  pair (`"\ud800"`), a `chosen` take that the part does not have, a `played` that is no number of a take, and a note
  with none or more than one of the three are `bad_request` without a reason, as is a `path` outside `<data>/outputs`.
- What the engine cannot store now leaves the state as it was, and the note can be sent again: `not_ready` with
  `path.missing` while the folder is not there or holds no file (see `parts.open`), `path.denied` (`bad_request`) or
  `internal` when the system refuses the folder, the file, the sidecar or the state or the disk is full, and `path.denied`
  too when a link, a junction or a pipe has the place of the state or its folder.
- **App side:** an edit goes out a second after the last key, or at once when the user closes its row, goes back or
  opens something else. A text that is empty, or that of the chosen take with the same words said, is `null`. A press on
  a take sends `chosen` at once, also for the chosen one, and drops an edit that the engine does not have yet. Each
  result has one note under way at a time: the next one goes out after the answer, and of those that wait for one part
  only the newest, but an edit leaves the choice before it. A deleted result takes its notes with it. After
  `result_gone` the card leaves the list, after `result_changed` the app says so, after `no_record` the parts close with
  that reason and the card stays, and all three drop what waits for that result; a `bad_request` without a reason drops
  its note. After any other refusal the note goes out again ten seconds later, and a new engine gets every note again
  that had no answer, also after the next start of the app, which keeps them in `parts-unsent.json` (see [Data directory
  layout](02-data.md#data-directory-layout-owned-by-the-engine-the-app-only-reads-files-the-engine-names)).
- **App side, `played`:** the app sends it once for each new take, as soon as the player plays inside it, alone or in a run,
  also when the user is back in the text by then. Dragging the seek bar over a take, or a pause there, does not count. It
  waits its turn among the notes of the result, but takes the place of none, neither an edit nor a choice or a deletion.
  The mark in the list goes at once.
- As `parts.open` can answer with the state from before a note, the app lays the notes that had no answer when it asked
  over `state`, and then those that came since, in that order. When it is told of a take since, the older edit and choice
  of that part are not laid over anymore. The choice of the take itself is only when it goes out as a note too (see
  `parts.make`), as `state` can have a newer one. An answer without a take that `parts.made` told of since the request is
  an older one: the app shows nothing of it and asks once more.
- A change of the mode, a move of the data folder and quitting (two seconds at most) wait until every note has its answer,
  but not for one that was refused, and not without an engine.

## `parts.delete_take` (delete a take of a part)
- For the app only, as `parts.open`. `{"path","sha256","part","take"}`: the first three as in `parts.note`, `take` is the
  number of the take. The original one, 1, cannot be deleted (`bad_request`).
- The take goes with its sound. When it was the chosen one, the one before it in the list is chosen, and the unmade edit
  of the part goes as with a choice. When another one was chosen, choice and edit stay.
- A take that is gone already is no error and nothing changes, so a deletion can be sent twice.
- What `parts.make` answered stays: the request that made the take gets the same `parts.made` again, but for
  `duration_s` and `unsaid`, and makes nothing, and no new take gets its number.
- It answers what `parts.note` answers, and is refused as that is. It works in both modes, for a result that does not
  open and while a `parts.make` job of the result runs, which does not bring the take back.
- The state is written before the sound goes. When it cannot be written, both stay as they were, and the request can be
  sent again. A sound that another program holds open on Windows, or that stays because the engine ended in between,
  goes with the next change of the state.
- **App side:** each take of an open part has a delete button, but for the original one. It asks "Delete this take?" in
  the row of the take, one row at a time; the takes of a locked part are neither deleted nor asked about. The request
  goes out in its turn among the notes of the result, none of which takes its place, and is sent again as they are. When
  the chosen take goes, the choice of the one before it follows, so that the text box, Undo and Redo are as after a press
  on that take. When another one goes, they stay as they are.

## `parts.play` (the sound of parts of a saved Speak result)
- For the app only, as `parts.open`. `{"path","sha256","parts":[{"part","take"}]}`: `path` and `sha256` name the result as
  in `parts.open`, `take` is the number of the take of the `part` that plays, 1 for the original one. The request names the
  takes, so a choice that the engine does not have yet plays too. One entry is a take by itself, more are a run: parts that
  follow each other in the result, in their order. Anything else is `bad_request` without a reason.
- It answers `{"path","sha256","parts","takes","counted","play","times"}`, the second to the fifth as under `outputs.list`.
  `play` is a WAV (44.1 kHz mono, 16 bit) with the takes and nothing else: between two parts is as much silence as in the
  result, before the first and after the last there is none. `times` says where each one is in it, in seconds:
  `[{"part":2,"take":1,"start":0.0,"end":1.52},{"part":3,"take":2,"start":1.72,"end":3.04}]`.
- For all parts with their original takes `play` is the file of the result, as the `path` of the request, when that is a
  WAV with nothing beside its parts. It is checked as for any other request. Every other sound is a new WAV in
  `<data>/tmp/play`, also that of a whole result in another format.
- An original take is cut out of the file of the result, at the `samples` of its segment, whatever format that is in. From
  a WAV, FLAC or AIFF it is the same sample by sample, and the file has to hold all of them. From the end of a file in
  another format up to 10 ms can be missing, as a decoder loses some, but never a whole part. Only M4A needs ffmpeg,
  without it the request is `not_ready`. A new take is its WAV in `takes/`, which has to have the `sha256` that the state
  gives. For new takes alone nothing is cut out of the file, so then an M4A needs no ffmpeg.
- A model can answer a text without any sound. Such a take is empty: in a run it starts and ends at the same time, and by
  itself it is refused, with a sentence that names it: `no_record` for an original one, `take_gone` for a new one.
- The WAV has the tag of all its takes, as other programs get it from `GET /files`: with several licenses all of them,
  and Personal when one take is. An original take has those of its segment when `labels` proves them, else those of the
  file. A new take has its licenses only when its WAV and the state name the same ones, else it is Personal. In
  Commercial mode a take that is Personal is refused with `personal_takes`.
- Each new WAV has a name of its own, and all others but the one that was finished before it are then deleted: of two
  requests at once either can end first, and the app may not have opened the other sound yet. When one is still open in the
  app on Windows, it goes after a later request or at the next engine start. A request that is refused, or answered with
  the file of the result, deletes none.
- The refusals of `parts.open` come first, also when only new takes are asked for. A take that the part does not have,
  or whose sound is gone, is `not_found` with `take_gone`; one whose sound is damaged or another one by now, does not
  hold its pieces from its first sample to its last, or has a link in its place, is `bad_request` with `take_changed`.
  Both have a sentence that names the take and its part, and nothing plays in its place. While the state cannot be read,
  the original takes still play in Personal mode; while a save that was cut off can be neither ended nor undone, none
  do. A file that is replaced while it is read is `result_changed`, and a sidecar whose `samples` do not fit the file is
  `no_record`.
- **App side:** the play button of a part asks for its chosen take, that of a take for this one. "Play all" at the top asks
  for the chosen takes of all parts; with a part open it is "Play from here" and starts one part before that one. The app
  asks each time, also for the original takes only, plays the answer as one track, so that Loop repeats it, and takes
  from its `times` which part the list marks. The buttons of what plays pause it and go on with it without a request.
- **App side, until the answer:** a second press on the button takes the request back. The last press wins, also over a
  chapter or a mix of Studio that is still on its way. The app drops an answer that comes after the user chose another take
  of a part in it, deleted a take in it or the result, left the parts, started another sound or began a recording. A take
  that is made meanwhile drops nothing: what plays is what was on the screen at the press. The queue starts nothing by
  itself until every request has its answer, dropped or not, and then goes on, as does a book with its next chapter. A
  refusal is a toast with the engine's sentence, and with `result_gone` the card leaves the list. What plays already goes
  on after another choice and back in the text; it stops when a take in it is deleted.

## `parts.save` (a new result from the chosen takes)
- For the app only, as `parts.open`. `{"path","sha256","format"}`: `path` and `sha256` name the result as in
  `parts.open`, `format` is that of the new file, one of `export` of [`formats.list`](#formatslist) (`wav` by default).
  A request, not a job: it needs no generation slot, no voice and no model, and nobody can cancel it.
- It answers `{"path","sha256","parts","takes","counted","result","made_again"}`. The first five are about the first
  result, as under `outputs.list`, and are counted once its takes are gone: `takes` is 0. `result` is the entry of the
  new result as `outputs.list` has it, `made_again` is `{"parts":3,"of":24}`: how many parts of the first result come
  from a new take, and how many parts it has. The first result stays as it is. All its takes, chosen or not, its unmade
  edits and its answers go, and it can be saved again only after `parts.make` made another take.
- **Sound.** The takes of all parts, each the chosen one, with the silence between them that the first result has. It
  begins with the first part: what the file has before the first sample of that one is left out. An original last take
  goes on to the end of the file, as a decoder can move a sound by some milliseconds; after a new one comes nothing. An
  original take is cut out of a copy of the file, in a folder of its own in `tmp/`, which has to have the `sha256` of
  the result: a WAV, FLAC or AIFF gives the same samples, any other format is decoded from that copy. A new take is its
  WAV as it was made. No sound that was made for playing is read, and nothing is marked again, as each take has its
  mark.
- **Sidecar.** Like that of a Speak result, with these differences:
  - `voice_id`, `voice_name`, `voice_created`, `language`, `accent` and `settings` are those of the first result.
    `elapsed_s` is `null`, and `made_again` is as in the answer.
  - `segments` has every piece of a new take as a segment of its own, so a part can be several in the new result. Each
    has the `voice` that it was spoken with and its `unsaid`, and its `samples` are exact. The list `unsaid` is made
    from the segments that have it, so it does not name a part whose new take is whole.
  - `text` is joined from the `original` of the segments, with the white space of the first result between the parts. A
    mark with `mark_added` is left out of it only behind the piece that it was repeated from: inside its take, or behind
    the original take of the part before. Behind another take it is a mark of the text by then, for style and speed
    apart, and the segment has no `mark_added` for it.
  - A take that the engine lost its place in, so without `original`, makes a new result that is whole but `no_record`,
    as `tts.generate` does.
- **License.** The new result has the licenses of all its takes, and is Personal when one of them is, whatever mode the
  engine is in; the tag of the file, the sidecar and its entry say the same. An original take has that of its segment
  when `labels` proves it, else that of the file: its tag, or the sidecar when it has none, as in `parts.open`. A new
  take has a license only when the tag of its WAV and the state name the same one. When the takes differ, each segment
  has its own as `licence`, `null` for a Personal one.
- **All or nothing.** The file is made under a temporary name in the folder of the results. There is no fallback to WAV:
  an encoder that fails ends the save. Then, while nothing else can change the result, its takes or a name in
  `<data>/outputs`, the engine notes in the state the name of the file, its `sha256` with the size and the time that it
  had while it was read for that, and the SHA-256 of the sidecar. It writes the sidecar, gives the file its name and
  deletes the takes. An error before the file has its name leaves everything as it was, also when the file has another
  size or time by then. Before the takes go, the engine looks whether the file still has them and the sidecar its bytes,
  without reading the sound again: when another program has taken or changed one of them, or the system does not let the
  engine look for more than half a second, the save is refused with `save_unsure`, the takes stay and so does the note
  (below). `result` is told from the sidecar as the engine wrote it, without reading the new files.
- **A save that was cut off** leaves its note: the engine was killed, or the system refused for more than half a second
  to let the state go. The next start ends it, or before that the next request of `parts.*` for the first result, before
  it looks at the takes. With the file and the sidecar of the note in place, which it reads whole, nothing is kept for
  the first result anymore, and the takes go. Else that sidecar goes and the takes stay, but for those whose sound is
  gone, as when the user has deleted the new result since. A file of that name with another `sha256` is left alone, and
  so is a sidecar with other bytes, whatever it says. Until then `outputs.list` counts the takes, unless the file has
  the size and time of the note and the sidecar its bytes. A change never goes into a state with a note: it replaces the
  state as a whole. While the engine cannot do that, or cannot tell whether the new result is there, every request of
  `parts.*` for the first result is refused with `path.denied` or `internal`, in both modes, `parts.open` and
  `parts.play` too.
- `outputs.delete` of the new result comes before the save gives the name, or takes all of it. After one of the first
  result nothing new is saved. Playing, notes and deletions of takes go on while the sound is made. A take that starts
  to play then stops nothing; after any other change the save ends with `takes_changed`, as it would lose that change.
- The refusals of `parts.open` come first, then those of a note while the state cannot be read (`path.denied`,
  `internal`), in both modes, as nothing tells then which takes are chosen. After that:

  | Code | `reason` | When |
  | --- | --- | --- |
  | `bad_request` | `nothing_new` | every part has its original take |
  | `not_found` | `take_gone` | the sound of a chosen take is gone; the sentence names the take and its part |
  | `bad_request` | `take_changed` | the sound of a chosen take is damaged or another one, or its pieces do not fill it from its first sample to its last; named in the same way |
  | `bad_request` | `no_sound` | no chosen take has any sound, as a model can answer a text without one |
  | `bad_request` | `no_record` | the file does not hold an original take as its sidecar says |
  | `bad_request` | `personal_takes` | Commercial mode, and the tag of a take, chosen or not, does not name the license of the state: all of them would go |
  | `bad_request` | `personal_file` | Commercial mode, and the new result would be Personal |
  | `bad_request` | `takes_changed` | while the sound was made, a take was chosen, made or deleted, or an unmade edit changed |
  | `bad_request` | `save_unsure` | the file has its name, but the engine could not make sure that the new result is whole: it can be there or not |
  | `not_ready` | | no encoder for the `format`, or no ffmpeg to read the file |
  | `bad_request` | | an unknown `format`, or the encoder failed |
  | `internal` | | no room on the disk |
  | `bad_request` | `path.denied` | the system does not let the engine write |
- **Long results.** Sounds are read and written a stretch at a time, so the memory they take does not grow with the
  length, but for a file with another sample rate that is read without ffmpeg. Until the save ends, the disk needs room
  for the copy and the new file, and for the WAV of each of them that is in another format: 3.2 GB for each WAV of ten
  hours.
- **App side:** "Save as a new result", at the end of the line below the parts, is on when a part has a new take that is
  the chosen one and no `takes` item of the result waits or is being made. It is off too while the app asks what an item
  made that was cut off, and while "Make again" waits for `text.normox`. When a changed text was not made again, the app
  asks first whether to save without it; "Go back" leaves everything as it is. `format` is that of "Save as WAV" at the
  press. The request goes out once `queue.json` was written after the press, so that the next start does not make a part
  of the first result again, and every note of the result has its answer. When the file cannot be written or the engine
  cannot store a note, nothing is sent and the app says why.
- **App side, while it saves:** from the press on the button says "Saving…", and nothing in the parts can be changed;
  they still open, play and close. Notes that come now, as `played`, wait for the answer. A save is work of the engine,
  as an export is: the queue sends no item meanwhile, and the mode and the modules cannot be changed, nor the data
  folder moved. Quitting waits two seconds at most, as for a note; the next start then ends the save.
- **App side, the answer:** the parts close, Speak shows its text again, and `result` gets the first card, which says
  how many parts were made again in place of how long it took. A `result` that cannot be read comes with `outputs.list`.
  One that `outputs.deleted` named before the answer gets no card and no message, and the list is asked for. The first
  card has no new takes anymore, and the notes that waited are dropped. What plays goes on, but counts as none of the
  takes, as the next ones get their numbers. After a refusal the parts are as before, with a toast that has the engine's
  sentence; `result_gone`, `result_changed` and `no_record` are handled as in `parts.note`.
- **App side, without an answer:** when the engine ends before the request, nothing is saved and the app says so. When
  it ends after it, the parts stay locked until the next engine is ready. They then open from the beginning with the
  `state` of its `parts.open`, or close with its refusal, and `outputs.list` shows whether there is a new result. When
  the first result is deleted meanwhile, a request that was not sent is dropped. One that was sent still brings its new
  card if the save came first, without the message that the first result is as it was.
- **App side, `save_unsure`:** the toast has the engine's sentence alone, as nobody knows yet that nothing was saved. The
  app then does as when the engine ends while it saves, but asks `parts.open` itself, once, also when the parts are not
  on the screen anymore: this ends or undoes the save. Only after its answer, whatever that is, it asks for
  `outputs.list`. Until then it is a save as before: the parts stay locked, and the mode cannot be changed.

## `parts.make` (parts of a saved Speak result made again)
- For the app only, as `parts.open`. A job in the one generation slot; `tts.cancel` cancels it.
- `{"path","sha256","parts":[{"id","part","text","pieces"?}]}`: `path` and `sha256` name the result as in `parts.open`,
  `part` is the number of a part in it, from 1, and `text` and `pieces` say what to say, in the form of the `edit` of
  `parts.note`. `id` is the app's own for this request of the part, so the same part can come twice with two ids. An empty
  list, an `id` that comes twice, a `part` that the result does not have and a text that is not whole are `bad_request`.
- The refusals of `parts.open` come first. Each part is made with the `settings` of the sidecar, whatever Speak is set to,
  and nothing takes the place of what is missing or what [Commercial mode](01-messages.md#commercial-mode) does not allow:
  the request is then refused with what `cannot_make` of `parts.open` says. Only when there is nothing of that, Commercial
  mode refuses a voice of unknown origin (`voice_origin_unknown`), and the request is `not_ready` while the model or RVC
  loads (`loading`) or a training has the card (`paused`). `busy` as in `tts.generate`.
- Another program can change the voice while the job runs. So before a part is spoken, and again before its take is kept,
  the voice has to be there still, and Commercial mode has to allow it and the model: its samples, its recordings and
  what the user said of their origin (`voices.rename`). Else the job ends with that refusal and its `reason`
  (`personal_voice`, `voice_origin_unknown`, `commercial`, none for a voice that is gone). The take that was just spoken
  is thrown away, those before it stay. Limit: a sample that is replaced and put back while one part is spoken is not
  noticed.
- A `text` that is written and said as the part of the result is spoken as that one was, from the `text`, `style` and
  `speed` of its segment. Any other is cut as `tts.generate` cuts, only without the short first piece, and the pieces
  become one take with the usual pauses between them. A part of whose text nothing is left to say, as `[laugh]` for a
  model without sounds, is skipped: it gets no take, its unmade edit stays, and the job goes on with the next one. Any
  other error ends the job.
- It answers `{"job","path","sha256","parts","takes","counted"}` (the last three as under `outputs.list`), and every
  event has the last five too, with the new take counted in `takes`: `parts.made` for each part, with its `id`, `part`,
  the number of the new `take` and its `duration_s` and `unsaid` as in `state`, or `parts.skipped` with `id`, `part`,
  `code` (`nothing_to_say`) and `message`; then `parts.done`, or `parts.error` with `code`, `message` and `reason`. An
  error or a cancel leaves the takes that were made. No event has a text, the path of a take or a `detail` (that is in
  the log), as the events reach every program that listens to `GET /events`. Nor does the job leave a sound in `tmp/`, which `GET /files` serves: before its last
  event an empty file takes the place of its folder there, so that a model that was stopped cannot write its sentence
  into it later. Limit: on Windows a file that another program keeps open for more than two seconds stays until a job an
  hour later or the next start of the engine removes it, and the log says so.
- A new take is the chosen one of its part and not played yet. The unmade edit of the part goes, whatever it says: the app
  locks a part as soon as it is sent, so the edit is older than the request.
- Before an answer is written, a take or not, the file and the sidecar have to be those of `sha256`, and the file is
  read whole for it. Else nothing is written and the job ends with `result_gone`, `result_changed` or, when the sidecar
  is gone or the file is a link by now, `no_record`.
- An `id` that was answered before gets the same `parts.made` or `parts.skipped` again (its `message` in the language of
  this request) and makes nothing, also when the take is deleted by then. So a request that was cut off can be sent again
  as it was. When all its ids were answered, only `parts.open`'s refusals and `busy` are left: the voice, the model and
  the card can be gone. A request is also refused as a note is (`path.denied`, `internal`) while the state cannot be
  read, as nothing tells then what was made.
- **App side:** "Make again" in an open part, or below the list for all selected ones in the order of the text, puts one
  item into the app's queue and hands in the open part's edit at once. When an item of the same result waits that was
  added in the same mode, Commercial or not, and was not sent before, they go into its `params` instead: it keeps its
  place. An emptied text box sends what the chosen take says. As with Generate, an item with the open part is added only
  after the answer to `text.normox` about what was just typed; a row that closes before it sends its text as it stands.
  Until then the takes of the open part are neither chosen nor deleted, as those of a locked one.
  A part of an item that waits or is being made is locked: its text box shows what was sent and cannot be changed,
  Normox does not read it, and no other item takes it, so it is in one at most.
- **App side, making them:** The item has its turn once no note of this result waits for its answer. It is then saved
  in `queue.json` as being made, with this start counted, and only after that the request goes out; when the file
  cannot be written the item fails and nothing is sent. When the engine ends or the user quits before the request, the
  start does not count. Each `parts.made` and `parts.skipped` takes its part off the `params`, so that Stop, an error
  or a new engine leaves what is missing; with nothing left the item is done, however its job ends. The `answers` of
  `parts.open` do the same for a part whose event the app missed, also in an item that waits. When the engine ended
  while it made an item, the app sends `parts.open` to the next one, whatever is on the screen, and takes only the
  `answers`: open parts stay as the user has them. A part that was made after all and was selected again meanwhile is
  deselected, unless its text was changed since. A take that the user chose since stays the chosen one. Events and
  `answers` count only when the result, the `id` and the `part` are those that were sent. A skipped part is selected
  again, and the item keeps its text and the `message`: the row of the item says it, and so does the row of the part as
  long as its text is that one. A note of a made part that has no answer yet, or got one
  since the job began, is followed by the choice of the new take, as the engine can store it after the take; what the
  user does from then on comes later still. A refusal is handled as that of `tts.generate`: `busy`, `loading` and
  `paused` are waited for, any other fails the item with the engine's sentence. The parts that an ended item did not
  make are selected again with the text that was sent, also those of an item that was removed before it was made. So a
  failed or stopped one has no Try again. One that the end of the app or of the engine cut off goes on by itself with
  what is missing. After the third time in a row without a part the app sends `parts.open` first: the item goes on when
  `answers` has one of its parts, else it fails, with the engine's sentence when that is refused.

## `outputs.delete` (delete a saved result)
- Every path is resolved first (symlinks and `..` included) and checked before anything is removed, so one path outside
  the two folders deletes nothing. A Redub of a video saves `edit_<stamp>.<audio ext>` and `edit_<stamp>.<video ext>`
  side by side: they go together, with the sidecar. A link among them goes, but not the file that it leads to, and
  `A.result.json` goes with `A.wav`, not with a result `A.result.wav`. A file that is still held open on Windows after
  half a second is `internal`.
- Where the system finds a file by any case of its name, as Windows and macOS do, a request in another case deletes all of
  the result too. The answer and `outputs.deleted` have the names of the folder, not those of the request. Where `A.wav`
  and `a.wav` are two files, they are two results.
- What the engine keeps for the parts of the result in `takes/` goes with it, after its files. A note that comes meanwhile
  waits and is refused as one for a result that is not there. When a file cannot be removed after the sound or the
  sidecar was, as a playback WAV that is held open, it goes too. It stays when the request deletes nothing while
  `outputs/` holds no file, as the drive of the folder may only be away.
- **App side:** the trash button on a Speak take card and on a Redub Results row asks "Delete this result?" inline,
  stops the result if it is playing, sends this request and drops the entry from the list when the answer arrives (an
  error leaves it and shows a toast).

## Audio formats (import and export)

One shared layer (`engine/src/mimvox_engine/media.py`) reads every audio input of the engine (`recording.check`,
`dataset.add`, `voices.import`, `redub.*`) and writes every export. WAV, FLAC and AIFF are read natively; everything else
(and anything the native reader refuses) is decoded by **ffmpeg** to mono float samples (the first audio track; video
files give their audio). A file without an audio track is `bad_request` ("This file has no audio track."), an unreadable
file `bad_request`, a missing file `not_found`.

**ffmpeg location**: when the `MIMVOX_FFMPEG` environment variable is set (a folder or the ffmpeg file), ffmpeg and
ffprobe are looked for in that folder only, and the app and `mimvox-server` do not start when it holds no ffmpeg.
Otherwise the first hit wins: the Applio runtime root (`paths.applio` in runtime.toml: on Windows Applio's
prerequisites put `ffmpeg.exe` and `ffprobe.exe` there), the portable build in `<runtime>/ffmpeg`, then `PATH`, then on a Mac
Homebrew's folders, which an app opened from Finder does not have on `PATH`. On **Linux** `setup.sh` installs the system `ffmpeg` package (it is in the package set, which also
provides `ffprobe`); on **macOS** setup takes ffmpeg from Homebrew when Homebrew is there,
else puts a portable build in `<runtime>/ffmpeg`. Setup's quick check verifies both executables and that `whisper` imports. Without ffmpeg only WAV, FLAC,
OGG and AIFF can be read, and `audio.export` falls back to libsndfile (wav, mp3, flac, ogg, aiff, no quality control);
anything needing ffmpeg answers `not_ready`.

### `formats.list`
The lists reflect what the found ffmpeg can demux/decode (`import`) and encode (`export`). The engine ignores the
extension when decoding: it probes the content. `export_video` has the containers this ffmpeg has a picture and a sound
encoder for (H.264 and AAC for mp4 / mkv / mov, VP9 or VP8 and Opus or Vorbis for webm); it is empty without ffmpeg.

### `audio.export`
- `quality` only matters for lossy formats:

  | format | codec | high / standard / small |
  | --- | --- | --- |
  | `wav` | PCM 16-bit, 44.1 kHz | (lossless, no quality) |
  | `flac` | FLAC 16-bit, source rate | (lossless, no quality) |
  | `aiff` | PCM 16-bit big-endian, 44.1 kHz | (lossless, no quality) |
  | `mp3` | LAME, 44.1 kHz | 320 / 192 / 128 kbps |
  | `ogg` | Vorbis, source rate | quality 7 / 5 / 3 (about 224 / 160 / 112 kbps) |
  | `opus` (`.opus`, Ogg container) | Opus, 48 kHz | 128 / 96 / 64 kbps |
  | `m4a` | AAC-LC in MP4, 44.1 kHz | 256 / 192 / 128 kbps |

- An existing `dest` is replaced (written to a temporary file first).
  The file is mono or stereo as the source is; tags/cover art are dropped, except the `AI-generated with Mimvox` comment
  of generated speech (see [Watermark and AI-generated tag](#watermark-and-ai-generated-tag)).

### `video.export`
- An existing `dest` is replaced (written to `<dest>.part-<pid>.<format>` first); a failed or canceled export leaves
  no new file there. One export runs at a time.
- **`parts`**: sound files
  only (a part with a picture is `bad_request`), their sound joined in order into one track: each resampled to 48 kHz
  (stereo when any part is stereo, else mono) and padded or cut to its probed length, so part k starts exactly at the
  sum of the lengths before it; the joined sound is always encoded. A part's `image` is shown from the part's start
  until the next picture starts. `images` may be given too: their pictures (evenly spaced over the whole video, or
  from their `start`s, which then need not begin at 0) are merged with the parts' by time; at the same start the
  part's picture wins, and the video is black before the first picture.
- **Audio `path`**: a 1920x1080 picture over the sound. `images` empty or absent: black. Otherwise each picture fills
  its time: none with `start`: evenly spaced (10 pictures in 60 s: one every 6 s); every one with `start` (seconds,
  the first 0, ascending, each before the end): from its start to the next one's. A picture is drawn once, before
  encoding: itself stretched to fill the frame and blurred as the background, and on top at its own aspect ratio,
  fitted inside the frame and centered. `transitions: true` (with pictures; not a boolean: `bad_request`): the first
  picture fades in from black and each picture into the next over 0.6 s (shorter when a picture shows for less),
  eased, in 25 fps steps drawn as stills. The video has a frame where the picture or a subtitle changes, at each fade
  step, and at least one a second (variable frame rate), so only those frames are encoded: the hardware H.264 encoder (below), else
  libx264 `veryfast` CRF 20 `stillimage` (else libopenh264, else mpeg4) for mp4 / mkv / mov, libvpx-vp9 `realtime`
  `cpu-used` 8 CRF 32 (else libvpx) for webm. When an encoder fails, the video is encoded again with the next one.
  Sound: AAC 192 kbps (mp4 / mkv / mov) or Opus 160 kbps (webm, else Vorbis q6) at 48 kHz, copied when a single
  result is already AAC (Opus for webm). The video lasts as long as the sound. Measured (16 threads): 10 min of speech
  with two pictures and 150 subtitles: 2.9 s to mp4, 3.1 s to webm; 2.4 s to mp4 without subtitles. 60 min in 10 MP3
  parts, each with its 3000x2000 picture and 100 segments (2000 cues): 15.2 s to mp4 with h264_nvenc (RTX 4070),
  18.2 s with libx264, 20.7 s to webm; encoding the hour's AAC alone takes 12 s of it. On 4 cores with a Vega iGPU:
  51 s with h264_vaapi, 77 s with libx264.
- **Hardware H.264**: the first of `h264_nvenc` (`-preset p4 -rc vbr -cq 23 -b:v 0`), `h264_qsv`
  (`-global_quality 23`), `h264_amf` (Windows, CQP 23), `h264_videotoolbox` (macOS, `-q:v 65`), `h264_vaapi` (Linux
  with `/dev/dri/renderD128`, CQP 23, frames uploaded with `hwupload`) that this ffmpeg has and that encodes a
  1-second 256x144 test (ffmpeg lists encoders the machine has no device for). Probed once per engine process and
  logged; none works: libx264. Quality 23 matched libx264 CRF 20 (SSIM 0.963 on noisy 1080p with NVENC). Redub's
  burned subtitles and its Subtitle video mode use the same encoder. A video source that is re-encoded is decoded with
  `-hwaccel auto` (the frames come back to memory, so the filters work; without a usable device ffmpeg decodes in
  software).
- **Video `path`** (`images` are ignored): the same container as `dest` and no subtitles: a plain file copy
  (`copied:true`). Another container: the picture and the first audio track are remuxed (`-c copy`) when the
  container takes their codecs, else re-encoded (H.264 / AAC for mp4 / mkv / mov, VP9 / Opus for webm, as above
  without `stillimage`). With subtitles the picture is always re-encoded with them drawn in.
- **Subtitles** (`subtitles` null: none). Drawn into the picture at the bottom or the top, as Redub draws them
  (cues of at most two lines, ASS through ffmpeg's `subtitles` filter, see
  [Video output](08-redub.md#video-output-output-keep_background) step 5). The text and its timings (seconds of the file or of
  the part) come from, the first that is given:
  1. `segments` (lines outside the file are cut or dropped): `source` `"given"`;
  2. `segments_path`: a book's segment file (`<data>/books/<id>/segments/<NNN>.json`) or any JSON object with
     `"segments":[{"start","end","text"}]`, such as a `.result.json` (`not_found` when missing, `bad_request`
     without a `segments` list): `source` `"recorded"`;
  3. the result's sidecar (`<name>.result.json` next to the file) or the file `sidecar` names (a Design take's
     `take.json`): its `"segments"` when it has them: `source` `"recorded"`;
  4. else its `"text"`, split into sentences (at `. ! ? …` and the CJK stops, and at line ends) and laid over the
     speech found in the sound (frames of 20 ms within 30 dB of the loud part, pauses under 0.3 s bridged): each
     sentence gets its share of the speech by character count, and a break between sentences moves to a pause
     within half a sentence of it: `source` `"estimated"` (instant, no transcription);
  5. no text (a Redub result from before the text was kept): no subtitles, and `subtitle_note` says why.

  Each part's lines are moved by its start; `source` is `estimated` when any part's lines were estimated, else
  `recorded` when any came from a file, else `given`, and `subtitle_note` names the parts without lines. An ffmpeg
  without libass draws none either, with a `subtitle_note`. The font follows the sidecar's `language`, else the
  language guessed from the text's script.
- `video.progress` comes about once a second: `prepare` (text, timings and pictures) 0-10, `encode` 10-100.

### `subtitles.export` (a subtitle file)
- The alternative to burning the lines into a video: SubRip (`srt`), WebVTT (`vtt`) or SubViewer (`sbv`, YouTube's
  own). An existing `dest` is replaced (written to `<dest>.part-<pid>` first). UTF-8 without a BOM.
- The lines come from the same places as the subtitles of [`video.export`](#videoexport); with Whisper's `words` cues
  are timed by the words. An `estimated` result is decoded, so it needs ffmpeg for a file soundfile cannot read.
- Cues as burned subtitles have them ([Video output](08-redub.md#video-output-output-keep_background) step 5): a sentence per
  cue, a long one split at its clauses, at most two lines of 42 characters, never overlapping. Times in
  milliseconds (`00:00:01,500` in SRT, `00:00:01.500` in WebVTT, `0:00:01.500` in SBV), hours past 99 as they are.
  WebVTT text has `&`, `<` and `>` escaped; SRT and SBV have no escapes (an SRT backslash is followed by a zero-width
  space, so players do not read `\N` or `{\...}` as tags). Runs of whitespace become one space.
