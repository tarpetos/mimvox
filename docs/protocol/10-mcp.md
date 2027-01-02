# MCP server

`mimvox-mcp` (`crates/mcp`, a console binary next to `mimvox-server` in every installer) is a
[Model Context Protocol](https://modelcontextprotocol.io) server built on the official Rust SDK (`rmcp`). It is only a
client of the [HTTP API](09-http-api.md): it never starts or touches an engine, so it works against the app's API or
`mimvox-server`, on this computer or another one on the network.

```
mimvox-mcp [--url http://127.0.0.1:8765] [--token-file FILE] [--http ADDR [--http-allow-remote]]
mimvox mcp [the same arguments]
```

- **Transports.** stdio by default (one JSON-RPC message per line; logs go to stderr). `--http ADDR` serves streamable
  HTTP on `http://ADDR/mcp` instead (`ADDR` is `host:port`, or a port alone for `127.0.0.1:port`); an address other than
  loopback is refused without `--http-allow-remote`, since that endpoint has no authentication of its own and uses the
  API's token. Without `--http-allow-remote` only loopback `Host` headers are served. With `--http` it stops on the
  same signals as `mimvox-server`.
- **`mimvox mcp`** runs the `mimvox-mcp` next to the app binary as `mimvox serve` runs the server (on Unix in its
  place): `./Mimvox.AppImage mcp`. Windows: run `mimvox-mcp.exe` from the install folder.
- **API address**: `--url`, else `MIMVOX_URL`, else `http://127.0.0.1:8765` (plain HTTP; a path prefix is kept).
- **Token**: `MIMVOX_API_TOKEN`, else the file named by `--token-file`, else, only when the URL is loopback, the
  server's own `<data>/api/token` when it exists (the data folder found as the app finds it: `MIMVOX_DATA`,
  `location.toml`, the default). Sent as `Authorization: Bearer` with every request; none is needed on loopback
  unless the API requires one.
- **Events.** It keeps one `GET /events` stream open for its whole run (reconnecting 1-10 s after it drops) and records
  every job's latest progress event and its end event (`*.done`, `redub.transcript`, `*.paused`, `*.error`), so a
  wait can start after the job did. A job that a tool waits for is known from its start, as `running` or `waiting`.
  `engine.exited` ends the running jobs that are not in the queue with `internal`; `ready` forgets them (job ids start
  again with a new engine). A `queue-N` job goes on with the new engine, so only its own end event or `queue.error` ends
  it.
- **A job that changes its id.** A job that had not waited has the engine's id, `job-5`, and gets a `queue-N` when its
  engine ends (`"was":"job-5"`). A tool that waits for it goes on and answers with the new id; `job_status`, `wait_job`,
  `cancel_job` and the `job` of `engine_call` take the old one for it, until an answer names a new job `job-5`.
- **After a reconnect** `GET /queue` tells which of the queue's jobs still exist, also under a new id, after Mimvox
  restarted too: one that is gone ended unseen and gets the error `missed`, as does `wait_job` of a `queue-N` that is
  neither known nor in the queue.

## Tools

Each tool describes itself and its arguments to the client (`crates/mcp/src/server.rs`), and
[the user guide](../usage.md#use-mimvox-from-claude-and-other-ai-assistants-mcp) lists them. `engine_call` is `POST /rpc`, so every
engine method is in reach, except `receivers.add` and `receivers.set` (`forbidden`): a page that an assistant reads could
talk it into sending texts and voices to a stranger's computer. They are refused in both modes. What the descriptions leave out:

- **The queue.** Every tool that starts a job sends it with `"queue": true` ([The queue](09-http-api.md#the-queue)), so
  it waits instead of answering `busy`. `export_video` asks without it first: the engine makes a video beside speech, and
  only a second video has to wait. A Mimvox without the queue ignores the field.
- **`design_voice`**: `voices.design` answers with the take itself when it need not wait. One that waits has a job, whose
  result is the take; `timeout_s` counts only for it. When Mimvox stops while a take is made without a job, the call
  ends with an error.
- `timeout_s` counts the time in the queue too: a call never lasts longer than it says. A tool that waits past it
  answers with the job, which goes on: `state` `running`, or `waiting` with `ahead` (the jobs before it), `queue_paused`
  (the queue is held in the app) and a `message` with what to do next. With `reason` `licence` it waits for the commercial
  license, with `cloud` until the cloud has read that book for the app ([The queue](09-http-api.md#the-queue)).
- Canceling a tool call cancels its job (`tts.cancel`, `voices.design_cancel`, `voices.media_cancel`, `book.cast_cancel`,
  `redub.cancel` or `video.cancel`), or takes it out of the queue.
- **`job_status`** without `job` is `GET /queue`; with it, `started` is what the job's method answered, for a job that
  waited known from its turn on. **`cancel_job`** is `DELETE /queue/{job}`, so it reaches only jobs sent with `queue`.
- **`start_book`**, **`resume_book`**: a book that waits answers `job`, `queued`, `ahead`, `state` and `message`.
  `start_book` has no `id` then: it comes in `started` of `job_status` and `wait_job`.
- **`speak`**: the result stays in `outputs`.
- **`export_video`**, **`export_subtitles`** without `dest`: next to `path` when it lies in an `outputs` folder, else
  `<data>/outputs/videos/` (the data folder read from the first source's path: `outputs`, `api/uploads` or `design`;
  `bad_request` when it is none of them), named after the source, or for parts sharing a folder after that folder (a
  book's title). A video gets `_2`, `_3`, ... when a file of that name exists (checked through `GET /files`).
- **`subtitle_video`**, **`respeak`** without `segments` run `redub.transcribe` first, then `redub.render` with the
  transcript's `language`. Progress: the transcription 0-50 (`respeak` 0-30), the render the rest; one timeout covers
  both.
- **`create_voice`**, **`voice_recordings`** `add`: `media.combine` of the files, then `dataset.add` of the result as
  part 1000 (or one past the highest part), as Record's "Use recordings you already have" does. A failed step deletes
  the voice `create_voice` made.
- **`voice_sample`** `make` is `voices.make_reference`: it holds the one generation slot and has no progress events.
- **`find_unsure_numbers`** asks `book.unsure` chapter by chapter and leaves out the chapters without such places; `index`
  is the chapter's place in the document (0-based). A place can go back in `readings` as it is, with `said` changed.
- **`normox_text`** joins the `pieces` of `text.normox` into `text` and lists the changed ones in `changes`.
- **`export_tracks`**, **`export_speaker_tracks`**: `export_tracks` saves a Studio mix (`layout: "mix"`) or one
  time-aligned track per unmuted track (`"folder"` or `"multichannel"`). `export_speaker_tracks` splits a book (by
  speaker voice) or an audio file given explicit speaker `segments` into one time-aligned track per speaker (folder of
  files or multichannel WAV).
- **`change_track_voice`** answers `file` and `start_s` for a clip of `export_tracks`; the project's tracks stay as they
  are.
- **`train_voice`** `pause` and `cancel` without `job` take this voice's training, running or in the queue, else the
  training that runs (the latest running job whose last event, or start, is `train.*`); `cancel` discards the voice's
  paused run when there is none. `pause` of one that waits is `bad_request`. `status` has this voice's place in the
  queue as `waiting`. Only what this server started, or saw progress of, is known as a training.
- **`manage_voice`** never falls back to a default voice.
- **Progress.** When a `speak`, `export_video`, `subtitle_video`, `export_subtitles`, `dub_video`, `transcribe`,
  `respeak`, `convert_voice`, `split_tracks`, `change_track_voice`, `export_tracks`, `design_voice` or `wait_job` call
  carries a `progressToken`, each progress event of its job becomes a `notifications/progress`: `pct` / `percent` out of
  100 (`train.progress`, `book.progress`, `redub.progress`, `video.progress`, `voices.media.progress`), or the chunk
  count out of `segments` (`tts.chunk`), with the event name and stage as the message. While the job waits in the queue,
  a notification every 10 s tells its place as the message; its value grows by 0.001. Values only increase.
- **Errors** are tool results with `isError`: the text `<code>: <message>` and `structuredContent`
  `{"error":{"code","message","http_status","reason"?,"detail"?}}`, the code being the engine's (`bad_request`, `not_found`, `busy`, ...),
  the API's (`unauthorized` with how to give the token, `forbidden`, `too_large`, `timeout`) or the client's own:
  `unreachable` ("turn on the API in Mimvox Settings, or run `mimvox serve`"), `timeout`, `exists` (`download_file`
  would replace a file), `missed` (how a queued job ended is not known). A job that ended with an error makes the tool that waited for it answer that error.
- Paths in arguments and answers are on the API's machine. With a remote API, `upload_file` a local file before
  passing it to a method, and `download_file` the results.

## Resources

- `resources/list`: the latest 100 saved results (`outputs.list`), one resource per audio file and per video,
  `mimvox://file/<absolute path, percent-encoded>` with the MIME type and a description (kind, voice, length, text).
- Template `mimvox://file/{path}`: any file `GET /files` serves. `resources/read` returns it (base64 `blob`; text for
  `.txt`, `.srt`, `.vtt`, `.sbv`, `.json`) up to 32 MB; larger files are refused with a hint to use `download_file`.

The consent and license rules of the API apply unchanged.
