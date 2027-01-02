# HTTP API

The engine protocol over HTTP, for scripts and other programs. Rust: `crates/api` (a library: the routes, the token,
and `host`, which the app serves it with) and `crates/server` (`mimvox-server`, a console binary next to `mimvox`
in the installers). Off by default: nothing listens unless `mimvox-server` runs or the app's API setting is on.

```
mimvox-server [--bind 127.0.0.1:8765] [--data-dir DIR] [--require-token] [--max-upload-mb 2048]
mimvox-server --show-token | token show | token new
mimvox-server license load FILE [--move] | status | use commercial|personal [--move] | remove
mimvox serve [the same arguments]
```

- **`mimvox serve`.** The app binary runs the `mimvox-server` next to it with the rest of its arguments (on Unix in
  its place, so signals and the exit code are the server's), for the Linux AppImage, which starts only its main binary:
  `./Mimvox.AppImage serve`. No window, no single-instance check. A missing server is an error (exit 2). Windows:
  `mimvox.exe` is a window program without a console, so run `mimvox-server.exe` from the same folder instead.

- **In the app.** Settings, **API** (saved as `"api": {"on","lan","port","require_token","notice_seen"}` in
  `settings.json`): off by default; the first turn-on shows a notice (own or permitted voices only, CC BY-NC weights,
  whoever reaches the address can use the voices and files) to confirm. The app serves the API in-process with its
  own engine, never a second one: every engine message goes to the API's hub first (answers to the API's requests,
  events to `/events`), then to the UI as before; requests from both share the engine's ids (the API's carry `"client":"api"`, so the engine
  keeps their language apart from the app's: see [`engine.language`](01-messages.md#enginelanguage)), and each side takes only
  the answers to its own. The hub follows the app's engine (restarts included); `engine.exited` reaches `/events`,
  but the app does not start the engine again by itself (`shutdown` through `/rpc` stops it until **Retry**).
  Address: `127.0.0.1` or the local network (`0.0.0.0`), port 8765 by default. **Require token** asks for it on
  loopback; the local network always does. The token is the server's (`<data>/api/token`, created when first needed;
  `MIMVOX_API_TOKEN` wins and is shown as such; **New token** writes a new file). A change of address, port, token
  or token requirement restarts the listener (the old one closes before the new one binds; open `/events` streams
  end), never the engine. A port in use or a failed bind is shown; the API stops with the app. When the engine cannot
  start because another engine holds the data dir (`mimvox-server`), the API does not start either and says why.
- **Engine.** The data dir and runtime are found as the app finds them (`MIMVOX_DATA`, `location.toml`, default;
  `MIMVOX_RUNTIME`, `MIMVOX_ENGINE_SRC`, `MIMVOX_RESOURCES`), `--data-dir` overrides the first. One of these
  variables, `MIMVOX_FFMPEG` or `MIMVOX_UV` naming a path that is not what it has to be stops the server at start, as
  it stops the app. The server starts
  the engine at once and starts it again 1 s after it exits (an exit right after `shutdown` included); three crashes
  in a row, each within 30 s of its start, stop the server. Ctrl+C, SIGTERM, SIGHUP (Windows: Ctrl+C, Ctrl+Break,
  closing the console, the system shutting down) send `shutdown` and exit. On Unix the engine runs in its own process
  group and on Windows without the server's console, so a terminal's Ctrl+C reaches only the server.
- **Mode.** The server runs its engine in the mode chosen in the data folder, Personal or
  [Commercial](01-messages.md#commercial-mode) with the number of the license, for its whole run, engine restarts
  included; it logs the mode at start, and `/health` has it (`engine.commercial`, `engine.licence`).
  - Commercial needs a receipt, signed by the license server, that the license is active on this computer. With one the
    server starts at once and asks the license server once, beside the start; offline the mode stays. "Used on another
    computer" and "no longer valid" are logged and count from the next start.
  - When Commercial is chosen and there is no such receipt (lost, damaged, the license moved or was revoked), the server
    asks the license server before it starts, without taking the license from another computer. Unless the answer is a
    new receipt, or when the license file itself is missing or damaged, it does not start: exit code 1, with the reason
    and the two ways on, a command that brings the license back or `license use personal`. It never goes on in Personal
    mode by itself, and only a command changes the choice. (The app goes on in Personal mode and says so in a banner.)
  - Personal is stored as no file. A stored choice that is damaged or cannot be read, for example because the command ran
    as another user, is not Personal: the server does not start either.
  - Requests reach a Commercial engine only after its `ready` named this license (`not_ready` 503 before). An engine that
    says another mode, or ends before its `ready` in Commercial mode, ends the server with exit code 1.
  - A Commercial engine whose `ready` has no `speech_models` still runs (voice conversion, training, transcription
    and translation need none), with a warning on stderr: the models Commercial mode can use, and how to install one
    or turn it on. `license load` and `license use commercial` give the same warning from runtime.toml's `[setup]`
    `components`.
- **License commands.** They change the files in `<data>/licence` (written with mode 0600 on Unix) and say so in plain
  English; exit code 0, 1 with the reason on stderr, or 2 for a wrong command line. A server or app that is running
  applies the change at its next start. Run them as the user the server runs as, with its `--data-dir` or `MIMVOX_DATA`:
  the files belong to that user and the device id is in that user's settings folder. A command that the server advises
  names the folder when one of the two was given.
  - In the Docker image the settings folder is in the volume too (`XDG_CONFIG_HOME=/data/config`), so a new container
    with the same volume is the same computer for the license. A copy of the volume carries the license and the device
    id too: do not share one, and run `license remove` in a copy that is meant for another computer.
  - After a refusal the container is not running, so `docker exec` does not work. In the image the advised commands are,
    in the folder of `compose.yaml`:

    ```
    docker compose run --rm mimvox mimvox-server license use commercial --move
    docker compose run --rm mimvox mimvox-server license use personal
    docker compose run --rm -v "<full path of the file>:/tmp/license.json:ro" mimvox mimvox-server license load /tmp/license.json
    ```

    Without compose, with the volume or folder the server has in place of `mimvox:/data`:

    ```
    docker run --rm -v mimvox:/data ghcr.io/tarpetos/mimvox mimvox-server license use commercial --move
    docker run --rm -v mimvox:/data ghcr.io/tarpetos/mimvox mimvox-server license use personal
    docker run --rm -it -v mimvox:/data -v "<full path of the file>:/tmp/license.json:ro" ghcr.io/tarpetos/mimvox mimvox-server license load /tmp/license.json
    ```

    The image's user has the id 1000 and must be able to read the file: the mount keeps the file's own
    rights, so on Linux give them with `chmod a+r <file>` if it belongs to another user.
  - `load` checks the file, then asks the license server to make the license active on this computer; what was stored
    stays until the server agrees. A license works on one computer at a time, so the other one goes back to Personal
    mode: `load` asks first, and without a terminal it needs `--move`. It does not change the mode.
  - `status` prints the chosen mode on the first line, `personal` or `commercial`, then the state of the license if there
    is one. For a Commercial mode without a valid receipt it says why, and that the server asks the license server first
    or, without a license file, does not start. A choice that cannot be read is an error. It asks no server.
  - `use commercial` needs a loaded license and asks the server; offline the stored receipt is enough. When another
    computer uses the license it asks as `load` does, or takes `--move`. `use personal` keeps the license.
  - `remove` deletes the license and its receipt from this computer and goes to Personal mode. Jobs of the queue that were
    sent in Commercial mode wait for a license then, see [The queue](#the-queue); `use personal` lets them go on.
  - One program at a time asks the license server or runs `use` or `remove` (a lock beside the device id), so an older
    answer never replaces a newer one and no license comes back after `remove`. A question waits up to 10 s, then counts
    as offline; `use` and `remove` wait up to 12 s, then fail. `use personal` and `remove` do without the lock when its
    file cannot be opened.
  - A build without a license key has no commercial mode: `status` prints `personal`, the other commands fail, and the
    server runs in Personal mode.
- **Stopping it from another program.** Send what a terminal would, so the engine gets `shutdown` and `engine.lock`
  is freed before the server exits with code 0 (within about 8 s): on Unix SIGTERM to its pid; on Windows start it
  with `CREATE_NEW_PROCESS_GROUP` and send `GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, <its pid>)` (Ctrl+C cannot
  be sent to another process group). That event reaches only processes on the sender's console, so the server must
  inherit it (not `CREATE_NEW_CONSOLE`, `CREATE_NO_WINDOW` or `DETACHED_PROCESS`); a sender without a console
  calls `AllocConsole` first. Never `shutdown` through `/rpc`: the server starts a fresh engine. Killing it
  (SIGKILL, `TerminateProcess`) ends the engine too, but without its shutdown.
- **One engine per data dir.** Whoever starts an engine (the app or the server) holds an OS lock on
  `<data>/engine.lock` while it runs; a second one fails with "another Mimvox engine ... is already running". The app
  shows that as the engine's stop reason. A client that dies first (killed) does not free it early: on Unix the engine
  inherits the lock (`flock`) and holds it until it exits; on Windows the engine runs in a job object that ends it with
  its client.
- **Updates (Windows).** The server holds the app's named mutex (`Local\Mimvox-running`) for its whole run, so the
  installer and the uninstaller ask to close it (a silent update waits 30 s, then stops) instead of failing on files
  in use.
- **Token.** 32 random bytes, URL-safe base64 without padding, in `<data>/api/token` (mode 0600 on Unix; on
  Windows the per-user data folder's ACL). `MIMVOX_API_TOKEN` overrides the file. `token new` writes a new
  one, `token show` / `--show-token` print it (creating it when missing). Clients send
  `Authorization: Bearer <token>`, compared in constant time; missing or wrong is 401.
- **Bind.** Default `127.0.0.1:8765`, no token needed. `--require-token` asks for it on loopback too (creating the
  file when missing). Any other address needs an existing token (file or env) and refuses to start without one.
  Without a token only requests whose `Host` is a loopback name, whose `Origin` (when sent) is a loopback page and
  whose `Sec-Fetch-Site` (when sent) is `same-origin` or `none` get in (403 otherwise), so web pages cannot reach
  the API through the browser. Whoever can reach it can do what the app can, including `/rpc` methods that read
  and write files as the user.

| Endpoint | |
| --- | --- |
| `GET /health` | `{"status":"ok","api_version","engine":<hello result>}`; 503 while the engine is down or does not answer within 10 s |
| `POST /rpc` | `{"method","params"?}` -> the engine's `result` as is. Any method, `shutdown` included (the server then starts a fresh engine: use it after `components.set`), except those marked `internal` in the table (`block.*`, for a [receiver's](11-receivers.md) own listener, and `parts.*`, such as [`parts.open`](06-results.md#partsopen-a-saved-speak-result-as-parts), for the app): `not_found`. `receivers.add` and `receivers.set` work here, for a host run with `mimvox-server`, but not through the [MCP server](10-mcp.md). With `"queue": true` a job waits for its turn, see [The queue](#the-queue). Body up to 16 MiB, and a request line to the engine (whose stdin lines end at 64 MiB) up to 32 MiB: larger is `too_large` 413 |
| `GET /events` | Server-Sent Events: every engine event as one `data:` line, the same JSON as the engine's stdout (`{"event","job","data"}`, default SSE event type). Added by the server: `engine.exited {"code"}` (a new `ready` follows the restart) and `api.lagged {"missed"}` when a slow client fell 4096 events behind, and the events of [the queue](#the-queue) |
| `GET /queue`, `DELETE /queue/{job}` | [the queue](#the-queue) and the way out of it |
| `POST /files?name=<file name>` | the raw body (streamed, not multipart) saved to `<data>/api/uploads/<uuid>-<safe name>` -> `{"path","size_bytes"}`; pass `path` to methods that take files. Over `--max-upload-mb` is 413 and nothing is kept. Uploads older than 24 h are deleted at start and after each upload |
| `GET /files?path=<absolute path>` | the file, streamed, if it lies inside `<data>/outputs`, `<data>/tmp`, `<data>/api/uploads` or `<data>/design` (Design takes), or is a book's `<data>/books/<book_id>/segments/<NNN>.json` (a `segments_path`; nothing else under `<data>/books`): first checked on the path alone (`..` resolved, Windows `\\?\` and `\\.\` paths refused, a UNC path only inside a data folder on that share), so nothing outside is ever opened, then again after resolving symlinks. 403 outside, 400 relative or a folder, 404 missing. Voices, models and the token are never served |
| `POST /v1/audio/speech` | OpenAI-compatible: `{"model","input","voice","response_format"?,"speed"?}` (+ `"language"`, default the voice's, and `"quality"`, `"expressiveness"`, `"voice_match"`, `"accent"`, `"native_voice"`, `"exact_stress"`, `"normox"`, passed to `tts.generate` as they are) -> audio bytes. `model` names an installed speech model (`GET /v1/models`); any other value (`mimvox`, `tts-1`) lets the engine choose; `voice` is a voice id or name (case-insensitive). `response_format`: `mp3` (default), `wav`, `flac`, `opus` (Ogg), `aac` (raw ADTS, `audio/aac`: the engine's `m4a` remuxed without re-encoding by the ffmpeg the engine would use, found the same way; `not_ready` 503 without one), `pcm` (raw 16-bit signed little-endian mono at 24 kHz, as OpenAI's, resampled from the engine's WAV); the engine's `output_format` rules apply (`not_ready` without the encoder). `speed` is clamped to 0.8-1.3 by the engine; `input` is at most 4096 characters (400). Runs `tts.generate`, waits for its `tts.done` event, returns the file and deletes it with `outputs.delete`. A request takes its turn in [the queue](#the-queue), also without `"queue"`: a client that disconnects while it waits takes it out; one that disconnects later, a job past 30 minutes (`timeout` 504) or missed events cancel the job (waiting up to 30 s for its end) and delete its result |
| `POST /v1/audio/transcriptions` | OpenAI-compatible, multipart: `file` (audio or video), `language`?, `response_format`? (`json` default, `text`, `srt`, `vtt`, `verbose_json`); `model`, `prompt` and `temperature` are accepted and ignored. The file is saved as an upload (the same limit, 413 over it), `redub.transcribe` runs on it (Whisper turbo, or Omnilingual ASR for its languages when installed and `language` names one) and the upload is deleted. `json`: `{"text"}`; `verbose_json`: `{"task","language","duration","text","segments":[{"id","start","end","text"}]}`. It takes its turn as `/v1/audio/speech` does, and a client that disconnects takes the job out or cancels it; errors as there |
| `GET /v1/models` | `{"object":"list","data":[{"id":"mimvox",...},{"id":"omnivoice",...}]}`: `mimvox` and the speech models in `hello`'s `speech_models`, so only installed ones, and in Commercial mode only those it allows |
| `GET /v1/audio/voices` | the `voices.list` result |
| `GET /openapi.json` | OpenAPI 3.1 description of every endpoint above, each `/rpc` method and each `/events` event, built from `crates/api/openapi/methods.json` (a unit test keeps it equal to the engine's methods); `info.version` is the API crate's version |
| `GET /docs` | interactive reference with try-it (Scalar API Reference, bundled, offline; its assets `/docs/scalar.js`, `/docs/init.js` and the icons `/docs/icon.png`, `/docs/icon-32.png`, `/docs/icon-64.png`: `tools/release/icons/api_{256,32,64}`), served with a CSP that allows only this origin. The bearer token is pasted on the page; try-it requests go through the usual checks. `/docs`, its assets and `/openapi.json` need no token (no data in them) but, without a token configured, keep the `Host`/`Origin`/`Sec-Fetch-Site` rules |

Errors keep the engine's body `{"code","message","reason"?,"detail"?}` (`/v1/*`: OpenAI's `{"error":{"message","type","code"}}`) with the
status: `bad_request` 400, `not_found` 404, `busy` 409, `not_ready` 503, `no_memory` 503, every other engine code 500; the server's own
`unauthorized` 401, `forbidden` 403, `too_large` 413, `timeout` 504. A request whose engine exits before it answers is `internal` 500.

The same rules as the app apply. Only your own voice or one whose owner gave explicit permission may be cloned
([README](../../README.md), [DISCLAIMER.md](../../DISCLAIMER.md)). What is made in Personal mode is for non-commercial use
only, whichever model speaks; the OmniVoice weights are CC BY-NC 4.0 in any case. What is made in
[Commercial mode](01-messages.md#commercial-mode) may be used commercially under its license, and the engine then
refuses OmniVoice and everything else that is for non-commercial use only.

## The queue

`POST /rpc` with `"queue": true` lets a job wait for its turn instead of being refused as `busy`. It works for every
method that starts a job (`tts.generate`, `book.start`, `train.start`, ...) and for `voices.design`, and is ignored for
the others. The queue starts one job at a time, in the order they came.

- **The answer.** When nothing waits and the engine takes the job, it is the engine's own, with the engine's job id.
  Else it is `{"job":"queue-3","queued":true,"ahead":2}`: `ahead` counts the jobs of this queue before it, the one that
  runs included. `queue-3` stays the job's id to its end. Every event of the engine's job comes on `/events` under it,
  and a `*.cancel` (or `train.pause`) with `"job":"queue-3"` reaches the job, or takes it out while it waits. No id is
  given twice in one data folder. (`book.cancel` takes it as `id` as well as the book's own id.) When the turn of
  `book.start` finds its book being read already, the events of that job come under both ids. A `voices.design` that the
  engine takes at once is listed under a `queue-N` too, while its caller waits for the take.
- **What waits.** A job waits when the engine answers `busy` with a `reason` that names another job
  ([Message shapes](01-messages.md#message-shapes)), or `not_ready` with `loading` or `paused` (at most 30 minutes, then
  that error ends it; for as long as it takes while the engine's `models` show the pause for a training). Any other error is answered at once, or ends the job at its turn, a `busy` without a `reason`
  too (this very book is being read). At most 100 jobs wait; one more is `busy` with the reason `queue`. While no engine
  runs, a job still joins the others, unless the saved queue has not been read since the program started: `not_ready`.
- **Without the commercial license.** A job sent in [Commercial mode](01-messages.md#commercial-mode) is not made as
  personal because the license is gone. When the app fell back to Personal mode (the license moved, was revoked or removed,
  is not confirmed, or the engine refused the mode), or mimvox-server runs after such a fall or after `license remove`,
  the job waits, also after a restart, and is made once Commercial mode is on again. The jobs behind it go on, and it does
  not count in their `ahead`. It holds only what makes speech: not `redub.transcribe`, `redub.tracks`, `redub.tracks_export`,
  `redub.dub` with `review`, `redub.render` with `subtitles`, `book.cast`, `train.*`, `video.export`, `watermark.read` and
  `voices.reference_from_media`. When the user chose Personal mode, in the app or with `license use personal`, it is made
  in that mode. A request of `/v1/audio` does not wait for the license: the change of the mode ends the engine, and the
  request with it.
- **A book that the cloud reads for the app.** While that lasts its chapters are not read here: a `book.resume` of it, or a
  `book.start` with its `ref`, waits in the queue without holding others up, as a job without the license does, with the
  reason `cloud`. Without `queue`, and for `book.reread`, the answer is `busy` with that reason.
- **When it is tried.** After an event that may have freed the engine, else every 10 s.
- **`GET /queue`** -> `{"paused","items":[{"job","method","added","state":"waiting"|"running","title"}]}`, oldest first;
  `added` is in Unix seconds, `title` the start of the text (300 characters) or the file's name. A job the engine took
  at once is listed under the engine's id while it runs; `"was":"job-5"` is that id after the engine ended and the job
  got its `queue-N`. The next engine gives `job-5` to another job. An item that waits for the license has
  `"reason":"licence"`, one whose book the cloud reads `"reason":"cloud"`, and a `message` that says it.
- **`DELETE /queue/{job}`** -> `{"cancelled":true}`: takes a waiting job out; one that runs is canceled by its method's
  `*.cancel` and ends with its own event. 404 when it is not in the queue.
- **Events**, all with the job's `queue-N`:

  | Event | |
  | --- | --- |
  | `queue.waiting` | `{"ahead"}`, when it joins, and again when the engine ended during the job. Then with `"was":"job-5"` for a job that had not waited: from now on `queue-N` is its id. Again with `"reason":"licence"` or `"cloud"` and a `message` when the job begins to wait for the license or the cloud, and without them when it no longer does |
  | `queue.started` | the engine's answer without `job`, before the first event of the job |
  | `queue.done` | the engine's answer without `job`, for a method that made nothing (`job` null: `book.cast` of speakers found before, `book.start` of a finished book) or whose answer is its result (`voices.design`). It ends the job, with no `queue.started` before it |
  | `queue.error` | `{"code","message","reason"?,"detail"?}`: it could not start, was taken out (`cancelled`), or does not go on after the end of its engine (`internal`). It ends the job |

- **When the engine ends** (it crashed, was restarted, or its program closed), the job that ran goes back to its place
  and starts from the beginning with the next engine: `engine.exited`, `queue.waiting`, later `queue.started`. The third
  crash of the engine or the program during the job ends it with `queue.error`; an engine or a program that was told to
  end does not count. A job whose result is being saved at that moment is either done or leaves no file, and is then
  made again. A book or a training that began is not sent again, as the engine keeps it: it ends with `queue.error`, and
  `book.resume` or `train.resume` goes on with it. A `book.start` that waited gets a `ref` when it has none, so one
  whose answer was lost with its engine or program is sent again and goes on with the same book. A request of
  `/v1/audio` ends with the engine, also one that waits, and is `not_ready` 503 at once while none runs.
- **It is kept on disk**, in `api-queue.json` of the data folder ([Data dir](02-data.md)), and comes back with the same
  ids and order. When the app changes to a data folder without that file, the queue goes along; with one, the queue
  there goes on. No events tell of what ended meanwhile: after a new connection read `GET /queue`. Only the
  `queue.error` of jobs that ended when the queue was read goes to the first client of `/events`. When another Mimvox
  program (the app, mimvox-server) took over the folder for a while, the jobs it finished end here with `queue.error`
  (`cancelled`).
- **With the app.** The app's own queue and this one follow one order: what was added first goes first. Pausing the app's
  queue holds this one too (`paused`).
