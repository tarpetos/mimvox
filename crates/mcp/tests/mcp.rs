//! Runs mimvox-mcp over stdio and streamable HTTP against the API hosted in-process on
//! crates/desktop/examples/fake_engine.py.

use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::body::Body;
use axum::http::StatusCode;
use axum::routing::{get, post};
use axum::{Json, Router};
use base64::Engine;
use base64::engine::general_purpose::STANDARD as BASE64;
use mimvox_api::{ApiConfig, Hub, LineMode};
use mimvox_engine_client::path::FullPath;
use mimvox_engine_client::{EngineClient, EngineConfig};
use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStdin, Command};
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

const WAIT: Duration = Duration::from_secs(30);
const TOOLS: [&str; 42] = [
    "engine_call",
    "list_voices",
    "list_models",
    "speak",
    "dialogue",
    "design_voice",
    "list_design_takes",
    "keep_design_take",
    "delete_design_take",
    "import_text",
    "start_book",
    "find_speakers",
    "find_unsure_numbers",
    "normox_text",
    "book_status",
    "pause_book",
    "resume_book",
    "manage_book",
    "job_status",
    "wait_job",
    "cancel_job",
    "export_video",
    "subtitle_video",
    "export_subtitles",
    "dub_video",
    "create_voice",
    "manage_voice",
    "voice_recordings",
    "voice_sample",
    "train_voice",
    "transcribe",
    "respeak",
    "convert_voice",
    "split_tracks",
    "add_track_audio",
    "change_track_voice",
    "export_tracks",
    "export_audio",
    "list_results",
    "delete_result",
    "upload_file",
    "download_file",
];

fn python() -> PathBuf {
    let path = std::env::var_os("PATH").unwrap_or_default();
    std::env::split_paths(&path)
        .flat_map(|d| ["python3", "python", "python.exe"].map(|n| d.join(n)))
        // The first one that starts, as the tests write it: on Windows PATH can list a Store alias that does not.
        .filter(|p| p.is_file())
        .find(|p| {
            let p = p.display().to_string().replace('\\', "/");
            std::process::Command::new(p).arg("--version").output().is_ok_and(|o| o.status.success())
        })
        .expect("python3 on PATH")
}

/// The HTTP API with the fake engine, as mimvox-server serves it.
struct Api {
    url: String,
    data: PathBuf,
    stop: CancellationToken,
    server: tokio::task::JoinHandle<std::io::Result<()>>,
    hub: Hub,
    cfg: EngineConfig,
    engine: Option<Arc<EngineClient>>,
    // Last: the engine ends before its folder goes.
    dir: Arc<tempfile::TempDir>,
}

impl Drop for Api {
    fn drop(&mut self) {
        self.stop.cancel();
    }
}

impl Api {
    async fn start_engine(&mut self) {
        let mut events = self.hub.subscribe();
        self.engine = None;
        let engine = Arc::new(EngineClient::spawn(&self.cfg, self.hub.sink()).unwrap());
        self.hub.attach_shared(engine.clone());
        self.engine = Some(engine);
        tokio::time::timeout(WAIT, async { while events.recv().await.unwrap().event != "ready" {} })
            .await
            .expect("the fake engine did not get ready");
    }

    /// Ends the server and its engine, and starts both again on the same address and data folder.
    async fn restart(mut self) -> Self {
        let address = self.url.trim_start_matches("http://").to_string();
        self.stop.cancel();
        let _ = tokio::time::timeout(WAIT, &mut self.server).await.expect("the server did not stop");
        self.hub.save_line_now();
        self.engine = None;
        let engine = Arc::try_unwrap(self.hub.take_engine().unwrap()).ok().expect("the engine is in use");
        tokio::task::spawn_blocking(move || engine.shutdown()).await.unwrap();
        api_at(None, &address, self.dir.clone()).await
    }
}

async fn api(token: Option<&str>) -> Api {
    api_at(token, "127.0.0.1:0", Arc::new(tempfile::tempdir().unwrap())).await
}

async fn api_at(token: Option<&str>, address: &str, dir: Arc<tempfile::TempDir>) -> Api {
    let data = dir.path().join("data");
    std::fs::create_dir_all(&data).unwrap();
    let python = python().display().to_string().replace('\\', "/");
    std::fs::write(dir.path().join("runtime.toml"), format!("[python]\nengine = \"{python}\"\n")).unwrap();
    let full = |p: &Path| FullPath::full(p).unwrap();
    let cfg = EngineConfig {
        runtime_toml: full(&dir.path().join("runtime.toml")),
        engine_src: full(Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap())
            .join("desktop/examples/fake_engine_src"),
        data_dir: full(&data),
    };
    let (hub, _exits) = Hub::new();
    let stop = CancellationToken::new();
    let config = ApiConfig { data_dir: full(&data), token: token.map(str::to_string), max_upload_bytes: 1 << 20 };
    let app = mimvox_api::router(hub.clone(), config, stop.clone());
    let listener = tokio::net::TcpListener::bind(address).await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let served = axum::serve(listener, app).with_graceful_shutdown(stop.clone().cancelled_owned());
    let server = tokio::spawn(served.into_future());
    let mut api = Api { url, data, stop, server, hub, cfg, engine: None, dir };
    api.start_engine().await;
    api.hub.keep_line_in(&api.cfg.data_dir);
    api
}

/// mimvox-mcp with a clean environment: no token unless given, `data` as its MIMVOX_DATA.
fn command(url: &str, data: &Path, args: &[&str], env: &[(&str, &str)]) -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_mimvox-mcp"));
    cmd.arg("--url")
        .arg(url)
        .args(args)
        .env_remove("MIMVOX_API_TOKEN")
        .env_remove("MIMVOX_URL")
        .env("MIMVOX_DATA", data)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true);
    for (k, v) in env {
        cmd.env(k, v);
    }
    cmd
}

/// The icons are inline PNGs: a client never fetches anything to show them.
fn assert_server_info(info: &Value) {
    assert_eq!(info["name"], "mimvox-mcp", "{info}");
    assert_eq!(info["title"], "Mimvox", "{info}");
    let icons = info["icons"].as_array().expect("icons");
    assert!(!icons.is_empty(), "{info}");
    for icon in icons {
        let src = icon["src"].as_str().unwrap();
        let data =
            src.strip_prefix("data:image/png;base64,").unwrap_or_else(|| panic!("not a PNG data URI: {src:.60}"));
        assert!(BASE64.decode(data).unwrap().starts_with(b"\x89PNG\r\n\x1a\n"));
        assert_eq!(icon["mimeType"], "image/png");
        let size = icon["sizes"][0].as_str().unwrap();
        assert!(size.split_once('x').is_some_and(|(w, h)| w == h && w.parse::<u32>().is_ok()), "{size}");
    }
}

/// An MCP client over the child's stdio, one JSON-RPC message per line.
struct Mcp {
    _child: Child,
    stdin: ChildStdin,
    rx: mpsc::UnboundedReceiver<Value>,
    next_id: u64,
    notes: Vec<Value>,
}

impl Mcp {
    async fn start(url: &str, data: &Path, args: &[&str], env: &[(&str, &str)]) -> Self {
        let mut child = command(url, data, args, env).spawn().unwrap();
        let stdin = child.stdin.take().unwrap();
        let mut stdout = BufReader::new(child.stdout.take().unwrap()).lines();
        let mut stderr = BufReader::new(child.stderr.take().unwrap()).lines();
        let (tx, rx) = mpsc::unbounded_channel();
        tokio::spawn(async move {
            while let Ok(Some(line)) = stdout.next_line().await {
                let msg: Value = serde_json::from_str(&line).unwrap_or_else(|e| panic!("not JSON-RPC ({e}): {line}"));
                if tx.send(msg).is_err() {
                    break;
                }
            }
        });
        tokio::spawn(async move {
            while let Ok(Some(line)) = stderr.next_line().await {
                eprintln!("[mcp] {line}");
            }
        });
        let mut mcp = Self { _child: child, stdin, rx, next_id: 1, notes: Vec::new() };
        let init = mcp
            .request(
                "initialize",
                json!({
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": { "name": "mimvox-test", "version": "0" },
                }),
            )
            .await;
        assert_server_info(&init["result"]["serverInfo"]);
        assert!(init["result"]["capabilities"]["tools"].is_object(), "{init}");
        assert!(init["result"]["capabilities"]["resources"].is_object(), "{init}");
        mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/initialized" })).await;
        mcp
    }

    async fn send(&mut self, msg: Value) {
        let mut line = msg.to_string();
        line.push('\n');
        self.stdin.write_all(line.as_bytes()).await.unwrap();
        self.stdin.flush().await.unwrap();
    }

    /// The whole response message; notifications that come first are kept in `notes`.
    async fn request(&mut self, method: &str, params: Value) -> Value {
        let id = self.next_id;
        self.next_id += 1;
        self.send(json!({ "jsonrpc": "2.0", "id": id, "method": method, "params": params })).await;
        tokio::time::timeout(WAIT, async {
            loop {
                let msg = self.rx.recv().await.expect("mimvox-mcp closed its output");
                if msg["id"] == id && msg.get("method").is_none() {
                    return msg;
                }
                if msg.get("id").is_some() && msg.get("method").is_some() {
                    let reply = json!({ "jsonrpc": "2.0", "id": msg["id"], "result": {} });
                    self.send(reply).await;
                } else {
                    self.notes.push(msg);
                }
            }
        })
        .await
        .unwrap_or_else(|_| panic!("no answer to {method}"))
    }

    async fn call(&mut self, name: &str, args: Value) -> Value {
        let res = self.request("tools/call", json!({ "name": name, "arguments": args })).await;
        res.get("result").cloned().unwrap_or_else(|| panic!("{name}: {res}"))
    }

    async fn ok(&mut self, name: &str, args: Value) -> Value {
        let res = self.call(name, args).await;
        assert_ne!(res["isError"], true, "{name}: {res}");
        res["structuredContent"].clone()
    }

    async fn err(&mut self, name: &str, args: Value) -> Value {
        let res = self.call(name, args).await;
        assert_eq!(res["isError"], true, "{name}: {res}");
        res
    }

    /// Sends a tool call without waiting for its answer, which [`Mcp::answer`] gives.
    async fn begin(&mut self, name: &str, args: Value) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        let call = json!({ "name": name, "arguments": args, "_meta": { "progressToken": format!("call-{id}") } });
        self.send(json!({ "jsonrpc": "2.0", "id": id, "method": "tools/call", "params": call })).await;
        id
    }

    async fn answer(&mut self, id: u64) -> Value {
        let came = self.notes.iter().position(|m| m["id"] == id).map(|at| self.notes.remove(at));
        let msg = match came {
            Some(msg) => msg,
            None => tokio::time::timeout(WAIT, async {
                loop {
                    let msg = self.rx.recv().await.expect("mimvox-mcp closed its output");
                    if msg["id"] == id {
                        return msg;
                    }
                    self.notes.push(msg);
                }
            })
            .await
            .expect("no answer to the call"),
        };
        msg["result"].clone()
    }

    /// The jobs of the queue as `method state`, once there are as many.
    async fn queue_of(&mut self, count: usize) -> Vec<String> {
        for _ in 0..200 {
            let queue = self.ok("job_status", json!({})).await;
            let items = queue["items"].as_array().unwrap();
            if items.len() == count {
                let said = |i: &Value| format!("{} {}", i["method"].as_str().unwrap(), i["state"].as_str().unwrap());
                return items.iter().map(said).collect();
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        panic!("the queue never held {count} jobs");
    }

    /// Cancels a call as soon as the engine has `method`, and returns the error the job ended with.
    async fn canceled(&mut self, data: &Path, name: &str, args: Value, method: &str, job: &str) -> Value {
        let marker = data.join(format!("{method}.json"));
        let _ = std::fs::remove_file(&marker);
        let id = self.next_id;
        self.next_id += 1;
        let call = json!({ "name": name, "arguments": args });
        self.send(json!({ "jsonrpc": "2.0", "id": id, "method": "tools/call", "params": call })).await;
        tokio::time::timeout(WAIT, async {
            while !marker.is_file() {
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        })
        .await
        .unwrap_or_else(|_| panic!("{name} did not call {method}"));
        let cancel = json!({ "requestId": id, "reason": "test" });
        self.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
        let res = self.err("wait_job", json!({ "job": job, "timeout_s": 20 })).await;
        res["structuredContent"]["error"]["code"].clone()
    }

    fn progress(&mut self, token: &str) -> Vec<Value> {
        let all = std::mem::take(&mut self.notes);
        let (mine, rest) = all
            .into_iter()
            .partition(|n| n["method"] == "notifications/progress" && n["params"]["progressToken"] == token);
        self.notes = rest;
        mine
    }
}

/// A silent mono 16-bit WAV.
fn write_wav(path: &Path, seconds: f64) {
    let rate = 8000u32;
    let bytes = (seconds * f64::from(rate)) as u32 * 2;
    let mut wav = b"RIFF".to_vec();
    wav.extend((36 + bytes).to_le_bytes());
    wav.extend(b"WAVEfmt ");
    for field in [16u32.to_le_bytes(), [1, 0, 1, 0], rate.to_le_bytes(), (rate * 2).to_le_bytes(), [2, 0, 16, 0]] {
        wav.extend(field);
    }
    wav.extend(b"data");
    wav.extend(bytes.to_le_bytes());
    wav.resize(wav.len() + bytes as usize, 0);
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(path, wav).unwrap();
}

/// The params the fake engine got with its latest call of `method`.
fn sent(data: &Path, method: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(data.join(format!("{method}.json"))).unwrap()).unwrap()
}

/// [`sent`] for a call that nobody waited for.
async fn sent_soon(data: &Path, method: &str) -> Value {
    for _ in 0..200 {
        let text = std::fs::read_to_string(data.join(format!("{method}.json"))).unwrap_or_default();
        if let Ok(params) = serde_json::from_str(&text) {
            return params;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    panic!("the engine never got {method}");
}

fn free_port() -> u16 {
    std::net::TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port()
}

#[tokio::test]
async fn tools_files_and_resources() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let list = mcp.request("tools/list", json!({})).await;
    let tools = list["result"]["tools"].as_array().unwrap();
    let names: Vec<&str> = tools.iter().map(|t| t["name"].as_str().unwrap()).collect();
    for name in TOOLS {
        assert!(names.contains(&name), "{name} missing from {names:?}");
    }
    assert_eq!(names.len(), TOOLS.len(), "{names:?}");
    for tool in tools {
        assert_eq!(tool["inputSchema"]["type"], "object", "{tool}");
        assert!(tool["description"].as_str().unwrap().len() > 40, "{tool}");
    }
    let schema = |name: &str| tools.iter().find(|t| t["name"] == name).unwrap()["inputSchema"].clone();
    assert_eq!(schema("speak")["required"], json!(["text"]));
    assert!(schema("speak")["$defs"]["AudioFormat"]["enum"].as_array().unwrap().contains(&json!("mp3")));
    assert_eq!(schema("engine_call")["required"], json!(["method"]));
    assert_eq!(schema("wait_job")["required"], json!(["job"]));
    assert_eq!(schema("upload_file")["required"], json!(["local_path"]));
    assert!(schema("export_video")["$defs"]["VideoFormat"]["enum"].as_array().unwrap().contains(&json!("webm")));
    assert_eq!(schema("subtitle_video")["required"], json!(["path"]));
    assert_eq!(schema("dub_video")["required"], json!(["path"]));
    assert_eq!(schema("manage_voice")["required"], json!(["voice", "action"]));
    assert_eq!(schema("manage_voice")["$defs"]["VoiceOrigin"]["enum"], json!(["none", "unknown"]));
    assert_eq!(schema("train_voice")["required"], json!(["voice"]));
    assert_eq!(schema("export_audio")["required"], json!(["path", "format"]));
    assert_eq!(schema("respeak")["required"], json!(["path"]));
    assert!(schema("create_voice").get("required").is_none());
    let annotated =
        |name: &str, hint: &str| tools.iter().find(|t| t["name"] == name).unwrap()["annotations"][hint] == true;
    assert!(annotated("delete_result", "destructiveHint") && annotated("list_results", "readOnlyHint"));

    let hello = mcp.ok("engine_call", json!({ "method": "hello" })).await;
    assert_eq!(hello["version"], "0.1.0-fake");
    let analyzed = mcp.ok("engine_call", json!({ "method": "text.analyze", "params": { "text": "one two" } })).await;
    assert_eq!(analyzed["words"], 2);
    let res = mcp.err("engine_call", json!({ "method": "no.such.method" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");
    assert_eq!(res["structuredContent"]["error"]["http_status"], 404);
    assert!(res["content"][0]["text"].as_str().unwrap().contains("no.such.method"), "{res}");

    let address = "mimvox://192.0.2.1:7862/AAAAA-AAAAA-AAAAA-AAAAA-AAAAA-A";
    for (method, params) in [
        ("receivers.add", json!({ "address": address })),
        (" receivers.add ", json!({ "address": address })),
        ("receivers.set", json!({ "id": "x", "on": true })),
    ] {
        let res = mcp.err("engine_call", json!({ "method": method, "params": params })).await;
        assert_eq!(res["structuredContent"]["error"]["code"], "forbidden", "{method}");
    }
    let receivers = mcp.ok("engine_call", json!({ "method": "receivers.list" })).await;
    assert_eq!(receivers["receivers"], json!([]));

    let voices = mcp.ok("list_voices", json!({})).await;
    assert_eq!(voices["voices"][0]["id"], "fake-voice");

    let models = mcp.ok("list_models", json!({})).await;
    assert_eq!(models["models"][0]["id"], "omnivoice");
    assert_eq!(models["models"][0]["marks"], json!(["laugh", "slow"]));

    let spoken = mcp.call("speak", json!({ "text": "Hello there.", "voice": "FAKE VOICE" })).await;
    assert_ne!(spoken["isError"], true, "{spoken}");
    let summary = &spoken["structuredContent"];
    assert_eq!(summary["state"], "done");
    assert_eq!(summary["voice_id"], "fake-voice");
    let path = summary["path"].as_str().unwrap().to_string();
    assert_eq!(Path::new(&path).parent().unwrap().file_name().unwrap(), "outputs");
    let content = spoken["content"].as_array().unwrap();
    let audio = content.iter().find(|c| c["type"] == "audio").expect("audio content");
    assert_eq!(audio["mimeType"], "audio/wav");
    let wav = BASE64.decode(audio["data"].as_str().unwrap()).unwrap();
    assert_eq!(&wav[..4], b"RIFF");
    assert_eq!(wav, std::fs::read(&path).unwrap());
    let link = content.iter().find(|c| c["type"] == "resource_link").expect("resource link");
    let uri = link["uri"].as_str().unwrap().to_string();
    assert!(uri.starts_with("mimvox://file/"), "{uri}");
    assert_eq!(summary["uri"], uri.as_str());

    let res = mcp.err("speak", json!({ "text": "Hi.", "voice": "nobody" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");
    assert!(res["content"][0]["text"].as_str().unwrap().contains("Fake voice"), "{res}");

    let resources = mcp.request("resources/list", json!({})).await;
    let listed = resources["result"]["resources"].as_array().unwrap();
    assert!(listed.iter().any(|r| r["uri"] == uri.as_str() && r["mimeType"] == "audio/wav"), "{resources}");
    let templates = mcp.request("resources/templates/list", json!({})).await;
    assert_eq!(templates["result"]["resourceTemplates"][0]["uriTemplate"], "mimvox://file/{path}");
    let read = mcp.request("resources/read", json!({ "uri": uri })).await;
    let blob = BASE64.decode(read["result"]["contents"][0]["blob"].as_str().unwrap()).unwrap();
    assert_eq!(blob, wav);
    let outside = format!("mimvox://file/{}", api.data.join("secret.txt").display().to_string().replace('/', "%2F"));
    std::fs::write(api.data.join("secret.txt"), "no").unwrap();
    let read = mcp.request("resources/read", json!({ "uri": outside })).await;
    assert!(read["error"].is_object(), "{read}");

    let local = home.path().join("my take.wav");
    std::fs::write(&local, &wav).unwrap();
    let up = mcp.ok("upload_file", json!({ "local_path": local })).await;
    let remote = up["path"].as_str().unwrap().to_string();
    assert_eq!(up["size_bytes"], wav.len());
    assert!(remote.ends_with("-my_take.wav"), "{remote}");
    let res = mcp.err("upload_file", json!({ "local_path": home.path().join("missing.wav") })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");

    let down = home.path().join("down");
    std::fs::create_dir_all(&down).unwrap();
    let got = mcp.ok("download_file", json!({ "path": remote, "dest": down })).await;
    let saved = PathBuf::from(got["path"].as_str().unwrap());
    assert_eq!(saved.parent().unwrap(), down);
    assert_eq!(std::fs::read(&saved).unwrap(), wav);
    let res = mcp.err("download_file", json!({ "path": remote, "dest": down })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "exists");
    mcp.ok("download_file", json!({ "path": remote, "dest": saved, "overwrite": true })).await;
    let res = mcp.err("download_file", json!({ "path": api.data.join("secret.txt"), "dest": down })).await;
    assert_eq!(res["structuredContent"]["error"]["http_status"], 403);
}

#[tokio::test]
async fn speaking_options_samples_and_books() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let args = json!({ "text": "Hi.", "quality": "fast", "accent": "native-us", "native_voice": "female",
                       "voice_match": 0.4, "expressiveness": 1.1, "exact_stress": false, "include_audio": false });
    mcp.ok("speak", args).await;
    let sent_tts = sent(&api.data, "tts.generate");
    assert_eq!((&sent_tts["quality"], &sent_tts["accent"]), (&json!("fast"), &json!("native-us")));
    assert_eq!((&sent_tts["native_voice"], &sent_tts["voice_match"]), (&json!("female"), &json!(0.4)));
    assert_eq!((&sent_tts["expressiveness"], &sent_tts["exact_stress"]), (&json!(1.1), &json!(false)));

    let talk = api.data.join("outputs").join("talk.wav");
    write_wav(&talk, 2.0);
    let args = json!({ "path": talk, "target_language": "de", "translator": "hy-mt3-1.8b", "model": "zonos",
                       "keep_background": true, "timing": "natural", "quality": "fast", "format": "mp3" });
    mcp.ok("dub_video", args).await;
    let dub = sent(&api.data, "redub.dub");
    assert_eq!(
        (&dub["output"], &dub["translator"], &dub["model"]),
        (&json!("audio"), &json!("hy-mt3-1.8b"), &json!("zonos"))
    );
    assert_eq!((&dub["keep_background"], &dub["timing"]), (&json!(true), &json!("natural")));
    assert_eq!((&dub["quality"], &dub["output_format"]), (&json!("fast"), &json!("mp3")));

    let args = json!({ "path": talk, "translate_to": "uk", "translator": "hy-mt3-7b", "accent": "own" });
    mcp.ok("respeak", args).await;
    assert_eq!(sent(&api.data, "redub.transcribe")["translator"], "hy-mt3-7b");
    assert_eq!(sent(&api.data, "redub.render")["accent"], "own");

    let added = mcp
        .ok("voice_sample", json!({ "voice": "fake voice", "action": "add", "paths": [talk], "language": "de" }))
        .await;
    assert_eq!(added["voice_id"], "fake-voice", "{added}");
    assert_eq!(sent(&api.data, "voices.reference_from_media")["language"], "de");
    let listed = mcp.ok("voice_sample", json!({ "voice": "fake voice" })).await;
    assert_eq!(listed["references"], json!(["de"]));
    let removed = mcp.ok("voice_sample", json!({ "voice": "fake voice", "action": "remove", "language": "de" })).await;
    assert_eq!(removed["references"], json!([]));
    let res = mcp.err("voice_sample", json!({ "voice": "fake voice", "action": "remove" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "bad_request");

    mcp.ok("voice_recordings", json!({ "voice": "fake voice", "action": "clean", "part": 2 })).await;
    let clean = sent(&api.data, "dataset.clean");
    assert_eq!((&clean["part_index"], &clean["clean"]), (&json!(2), &json!(true)));

    let chapters = json!([{ "title": "One", "text": "First." }]);
    let started =
        mcp.ok("start_book", json!({ "chapters": chapters, "accent": "native-us", "exact_stress": false })).await;
    let book = started["id"].as_str().unwrap().to_string();
    let start = sent(&api.data, "book.start");
    assert_eq!((&start["accent"], &start["exact_stress"]), (&json!("native-us"), &json!(false)));
    let more = json!([{ "title": "Two", "text": "Second." }]);
    mcp.ok("manage_book", json!({ "id": book, "action": "add_chapters", "chapters": more, "m4b": true })).await;
    let add = sent(&api.data, "book.add");
    assert_eq!((&add["chapters"][0]["title"], &add["m4b"]), (&json!("Two"), &json!(true)));
    mcp.ok("manage_book", json!({ "id": book, "action": "reread", "chapter_indexes": [0], "women_voice": "" })).await;
    let reread = sent(&api.data, "book.reread");
    assert_eq!((&reread["chapters"], &reread["voices"]), (&json!([0]), &json!({ "women": null })));
    let deleted = mcp.ok("manage_book", json!({ "id": book, "action": "delete" })).await;
    assert_eq!(deleted["done"], "book.delete");
}

#[tokio::test]
async fn speech_is_known_before_its_first_event() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let job = mcp.ok("speak", json!({ "text": "Loading.", "timeout_s": 1 })).await["job"].clone();
    let status = mcp.ok("job_status", json!({ "job": job })).await;
    assert_eq!((&status["state"], &status["event"]), (&json!("running"), &json!("tts.generate")), "{status}");
    mcp.ok("engine_call", json!({ "method": "tts.cancel", "params": { "job": job } })).await;
    let res = mcp.err("wait_job", json!({ "job": job, "timeout_s": 20 })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "cancelled");
}

#[tokio::test]
async fn samples_made_for_a_voice() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let args = json!({ "voice": "fake voice", "action": "make", "language": "de" });
    let made = mcp.ok("voice_sample", args.clone()).await;
    assert_eq!((&made["voice_id"], &made["references"]), (&json!("fake-voice"), &json!(["de"])), "{made}");
    assert_eq!(sent(&api.data, "voices.make_reference"), json!({ "id": "fake-voice", "language": "de" }));
    assert_eq!(mcp.ok("job_status", json!({ "job": "job1" })).await["event"], "voices.make_reference.done");
    let res = mcp.err("voice_sample", json!({ "voice": "fake voice", "action": "make" })).await;
    assert_eq!(code(&res), "bad_request");

    let ended = mcp.canceled(&api.data, "voice_sample", args, "voices.make_reference", "job2").await;
    assert_eq!(ended, "cancelled");
    assert_eq!(sent(&api.data, "tts.cancel"), json!({ "job": "job2" }));
}

#[tokio::test]
async fn numbers_as_words_and_unsure_ones() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let read = mcp.ok("normox_text", json!({ "text": "I ran 5 km today.", "language": "en" })).await;
    let change = json!({ "was": "5 km", "said": "five kilometers", "sure": false, "others": ["fifth kilometer"] });
    assert_eq!(read, json!({ "text": "I ran five kilometers today.", "changes": [change] }));
    assert_eq!(sent(&api.data, "text.normox"), json!({ "text": "I ran 5 km today.", "language": "en" }));

    let doc = api.data.join("book.txt");
    std::fs::write(&doc, "A Year\nChapter 1\nNothing here.\nChapter 2\nIt was 1984 then.\n").unwrap();
    let found = mcp.ok("find_unsure_numbers", json!({ "path": doc })).await;
    assert_eq!((&found["language"], &found["searched"]), (&json!("en"), &json!(2)));
    let chapters = found["chapters"].as_array().unwrap();
    assert_eq!((chapters.len(), &chapters[0]["index"]), (1, &json!(1)), "{found}");
    let asked = json!({ "text": "It was 1984 then.", "title": "Chapter 2", "language": "en" });
    assert_eq!(sent(&api.data, "book.unsure"), asked);
    let picked = mcp.ok("find_unsure_numbers", json!({ "path": doc, "chapter_indexes": [1] })).await;
    assert_eq!((&picked["chapters"], &picked["searched"]), (&found["chapters"], &json!(1)));
    let given = json!([{ "title": "One", "text": "In 1984." }]);
    let res = mcp.err("find_unsure_numbers", json!({ "chapters": given })).await;
    assert_eq!(code(&res), "bad_request", "no language is known");

    let mut place = chapters[0]["places"][0].clone();
    place["said"] = place["others"][0].clone();
    let readings = json!([{ "before": "It was ", "was": "1984", "after": " then.",
                            "said": "one thousand nine hundred eighty-four" }]);
    let started = mcp.ok("start_book", json!({ "path": doc, "normox": true, "readings": [place] })).await;
    let start = sent(&api.data, "book.start");
    assert_eq!((&start["normox"], &start["readings"]), (&json!(true), &readings));
    mcp.ok("wait_job", json!({ "job": started["job"] })).await;
    let more = json!([{ "title": "Three", "text": "Also 1984." }]);
    for (args, method) in [
        (json!({ "action": "settings", "readings": [place] }), "book.settings"),
        (json!({ "action": "reread", "readings": [place] }), "book.reread"),
        (json!({ "action": "add_chapters", "chapters": more, "readings": [place] }), "book.add"),
    ] {
        let mut args = args;
        args["id"] = started["id"].clone();
        mcp.ok("manage_book", args).await;
        assert_eq!(sent(&api.data, method)["readings"], readings, "{method}");
    }
    mcp.ok("manage_book", json!({ "id": started["id"], "action": "settings", "m4b": true })).await;
    assert!(sent(&api.data, "book.settings").get("readings").is_none());
}

#[tokio::test]
async fn books_and_jobs_with_progress() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let doc = api.data.join("book.txt");
    let chapters: String = (1..=4).map(|i| format!("Chapter {i}\nText of chapter {i}, a few words.\n")).collect();
    std::fs::write(&doc, format!("A Test Book\n{chapters}")).unwrap();

    let imported = mcp.ok("import_text", json!({ "path": doc })).await;
    assert_eq!(imported["chapters"].as_array().unwrap().len(), 4);
    assert_eq!(imported["chapters"][1], json!({ "title": "Chapter 2", "words": 7, "index": 1 }));
    let full = mcp.ok("import_text", json!({ "path": doc, "include_text": true })).await;
    assert!(full["chapters"][0]["text"].as_str().unwrap().starts_with("Text of chapter 1"));

    let started = mcp.ok("start_book", json!({ "path": doc, "format": "mp3", "m4b": true })).await;
    let (book, job) = (started["id"].as_str().unwrap().to_string(), started["job"].as_str().unwrap().to_string());
    let status = mcp.ok("book_status", json!({ "id": book })).await;
    assert_eq!(status["settings"]["title"], "A Test Book");
    assert_eq!(status["settings"]["output_format"], "mp3");
    assert_eq!(status["settings"]["m4b"], true);
    assert_eq!(status["settings"]["voice_id"], "fake-voice");
    assert_eq!(status["settings"]["source"], doc.display().to_string());

    let start = sent(&api.data, "book.start");
    assert_eq!((&start["chapters"][3]["number"], &start["total"]), (&json!(4), &json!(4)));

    let req = json!({ "name": "wait_job", "arguments": { "job": job }, "_meta": { "progressToken": "p-book" } });
    let res = mcp.request("tools/call", req).await;
    let ended = &res["result"]["structuredContent"];
    assert_eq!(ended["state"], "done", "{res}");
    assert_eq!(ended["event"], "book.done");
    assert_eq!(ended["result"]["chapters"], 4);
    let progress = mcp.progress("p-book");
    assert!(!progress.is_empty(), "no progress notifications");
    let values: Vec<f64> = progress.iter().map(|n| n["params"]["progress"].as_f64().unwrap()).collect();
    assert!(values.windows(2).all(|w| w[0] < w[1]), "{values:?}");
    assert_eq!(progress[0]["params"]["total"], 100.0);
    assert!(progress[0]["params"]["message"].as_str().unwrap().starts_with("book.progress"));
    assert_eq!(mcp.ok("job_status", json!({ "job": job })).await["state"], "done");
    assert_eq!(mcp.ok("book_status", json!({})).await["books"][0]["status"], "done");

    let picked = mcp.ok("start_book", json!({ "path": doc, "chapter_indexes": [1, 3] })).await;
    let start = sent(&api.data, "book.start");
    let places = |params: &Value| json!([params["chapters"][0]["number"], params["chapters"][1]["number"]]);
    assert_eq!((places(&start), &start["total"]), (json!([2, 4]), &json!(4)));
    mcp.ok("wait_job", json!({ "job": picked["job"] })).await;
    let more = json!({ "id": picked["id"], "action": "add_chapters", "path": doc, "chapter_indexes": [0, 2] });
    mcp.ok("manage_book", more).await;
    assert_eq!(places(&sent(&api.data, "book.add")), json!([1, 3]));

    let chapters: Vec<Value> = (1..=6).map(|i| json!({ "title": format!("Part {i}"), "text": "Some text." })).collect();
    let started = mcp.ok("start_book", json!({ "title": "Short", "chapters": chapters })).await;
    let start = sent(&api.data, "book.start");
    assert!(start["chapters"][0].get("number").is_none() && start.get("total").is_none(), "nothing tells the places");
    let book = started["id"].as_str().unwrap().to_string();
    mcp.ok("pause_book", json!({ "id": book })).await;
    let paused = mcp.ok("wait_job", json!({ "job": started["job"] })).await;
    assert_eq!(paused["state"], "paused", "{paused}");
    let resumed = mcp.ok("resume_book", json!({ "id": book })).await;
    assert_ne!(resumed["job"], started["job"]);
    let done = mcp.ok("wait_job", json!({ "job": resumed["job"] })).await;
    assert_eq!(done["state"], "done");

    let req = json!({ "name": "speak", "arguments": { "text": "One. Two. Three." }, "_meta": { "progressToken": 7 } });
    let res = mcp.request("tools/call", req).await;
    assert_eq!(res["result"]["structuredContent"]["state"], "done", "{res}");
    let progress: Vec<Value> =
        std::mem::take(&mut mcp.notes).into_iter().filter(|n| n["params"]["progressToken"] == 7).collect();
    assert_eq!(progress.len(), 3, "{progress:?}");

    let res = mcp.call("wait_job", json!({ "job": "job-unknown", "timeout_s": 1 })).await;
    assert_eq!(res["structuredContent"]["timed_out"], true, "{res}");
    assert_eq!(mcp.ok("job_status", json!({ "job": "job-unknown" })).await["state"], "unknown");
    let res = mcp.err("start_book", json!({ "title": "Nothing" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "bad_request");
}

#[tokio::test]
async fn books_in_character_voices() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let doc = api.data.join("book.txt");
    std::fs::write(&doc, "A Talk\nChapter 1\n\"Hi,\" said Anna.\nChapter 2\n\"Hello,\" said Tom.\n").unwrap();

    let args = json!({ "path": doc, "chapter_indexes": [1], "cast": "careful" });
    let req = json!({ "name": "find_speakers", "arguments": args, "_meta": { "progressToken": "p-cast" } });
    let res = mcp.request("tools/call", req).await;
    let found = &res["result"]["structuredContent"];
    assert_eq!(found["state"], "done", "{res}");
    assert!(found["job"].is_string(), "{found}");
    assert_eq!(found["characters"][0]["name"], "Anna");
    assert_eq!(found["voices"]["women"], "female, young adult");
    let sent_cast = sent(&api.data, "book.cast");
    assert_eq!(sent_cast["chapters"], json!([{ "title": "Chapter 2", "text": "\"Hello,\" said Tom." }]));
    assert_eq!((&sent_cast["language"], &sent_cast["cast"]), (&json!("en"), &json!("careful")));
    let progress = mcp.progress("p-cast");
    assert!(progress[0]["params"]["message"].as_str().unwrap().starts_with("book.cast_progress"), "{progress:?}");

    let again = mcp.ok("find_speakers", args.clone()).await;
    assert_eq!((&again["job"], &again["state"]), (&Value::Null, &json!("done")));

    let started = mcp
        .ok(
            "start_book",
            json!({ "path": doc, "men_voice": "fake voice", "women_voice": "fake-voice", "cast": "careful" }),
        )
        .await;
    let status = mcp.ok("book_status", json!({ "id": started["id"] })).await;
    assert_eq!(status["settings"]["voices"], json!({ "men": "fake-voice", "women": "fake-voice" }));
    assert_eq!(status["settings"]["cast"], "careful");
    mcp.ok("wait_job", json!({ "job": started["job"] })).await;

    let one = mcp.ok("start_book", json!({ "path": doc })).await;
    let status = mcp.ok("book_status", json!({ "id": one["id"] })).await;
    assert!(status["settings"].get("voices").is_none() && status["settings"].get("cast").is_none(), "{status}");
    mcp.ok("wait_job", json!({ "job": one["job"] })).await;

    let res = mcp.err("start_book", json!({ "path": doc, "women_voice": "Nobody" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");
    let res = mcp.err("find_speakers", json!({ "title": "Nothing" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "bad_request");
}

#[tokio::test]
async fn videos() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let book = api.data.join("outputs").join("books").join("A Book");
    let (one, two) = (book.join("01 - One.wav"), book.join("02 - Two.wav"));
    write_wav(&one, 1.5);
    write_wav(&two, 2.25);
    let segments = api.data.join("books").join("book1").join("segments").join("001.json");
    std::fs::create_dir_all(segments.parent().unwrap()).unwrap();
    let lines = json!([
        { "text": "One", "start": 1.6, "end": 1.9, "kind": "title" },
        { "text": "Hi.", "start": 2.0, "end": 2.5 },
    ]);
    let file = json!({ "chapter": 0, "title": "One", "path": one, "duration_s": 1.5, "segments": lines });
    std::fs::write(&segments, file.to_string()).unwrap();
    let cover = api.data.join("cover.png");
    std::fs::write(&cover, b"png").unwrap();

    let parts = json!([
        { "path": one, "segments_path": segments, "image": cover },
        { "path": two, "segments": [{ "start": 0.5, "end": 1.0, "text": "Bye." }] },
    ]);
    let req =
        json!({ "name": "export_video", "arguments": { "parts": parts }, "_meta": { "progressToken": "p-video" } });
    let res = mcp.request("tools/call", req).await;
    let done = &res["result"]["structuredContent"];
    let dest = api.data.join("outputs").join("videos").join("A Book.mp4");
    assert_eq!(Path::new(done["dest"].as_str().unwrap()), dest, "{res}");
    assert!(dest.is_file());
    assert_eq!(done["duration_s"], 3.75);
    assert_eq!(done["parts"][1]["start"], 1.5);
    assert_eq!(done["subtitles"]["lines"], 3);
    let link = res["result"]["content"].as_array().unwrap().iter().find(|c| c["type"] == "resource_link").cloned();
    assert_eq!(link.expect("a link")["mimeType"], "video/mp4");
    assert!(!mcp.progress("p-video").is_empty());
    let params = sent(&api.data, "video.export");
    assert_eq!(params["parts"], parts);
    assert_eq!(params["format"], "mp4");
    assert_eq!(params["subtitles"], json!({ "position": "bottom" }));
    let again = mcp.ok("export_video", json!({ "parts": parts, "subtitles": false })).await;
    assert_eq!(Path::new(again["dest"].as_str().unwrap()), dest.with_file_name("A Book_2.mp4"));
    assert_eq!(sent(&api.data, "video.export")["subtitles"], Value::Null);

    let images = json!([{ "path": cover }]);
    let args = json!({
        "path": one, "format": "webm", "subtitles": true, "subtitle_position": "top", "images": images,
        "transitions": true,
    });
    let single = mcp.ok("export_video", args).await;
    assert_eq!(Path::new(single["dest"].as_str().unwrap()), book.join("01 - One.webm"));
    let params = sent(&api.data, "video.export");
    assert_eq!((&params["path"], &params["images"]), (&json!(one), &images));
    assert_eq!(params["transitions"], true);
    assert_eq!(params["subtitles"], json!({ "position": "top" }));
    let res = mcp.err("export_video", json!({})).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "bad_request");
    let outside = home.path().join("clip.wav");
    write_wav(&outside, 1.0);
    let res = mcp.err("export_video", json!({ "path": outside })).await;
    assert!(res["content"][0]["text"].as_str().unwrap().contains("give dest"), "{res}");

    let clip = api.data.join("outputs").join("clip.mp4");
    std::fs::write(&clip, b"video").unwrap();
    let req =
        json!({ "name": "subtitle_video", "arguments": { "path": clip }, "_meta": { "progressToken": "p-subs" } });
    let res = mcp.request("tools/call", req).await;
    let done = &res["result"]["structuredContent"];
    assert_eq!(done["transcribed"], true, "{res}");
    let line = json!({ "start": 1.2, "end": 2.0, "text": "Goodbye.", "words": [[1.2, 2.0, "Goodbye."]] });
    assert_eq!(done["segments"][1], line);
    assert!(Path::new(done["video_path"].as_str().unwrap()).is_file());
    assert_eq!(sent(&api.data, "redub.transcribe")["language"], "auto");
    let render = sent(&api.data, "redub.render");
    assert_eq!((&render["mode"], &render["language"]), (&json!("subtitles"), &json!("en")));
    assert_eq!(render["segments"], done["segments"]);
    let values: Vec<f64> = mcp.progress("p-subs").iter().map(|n| n["params"]["progress"].as_f64().unwrap()).collect();
    assert_eq!(values, [25.0, 75.0]);

    std::fs::remove_file(api.data.join("redub.transcribe.json")).unwrap();
    let given = json!([{ "start": 0.0, "end": 1.0, "text": "Mine." }]);
    let args = json!({ "path": clip, "segments": given, "language": "uk", "subtitle_position": "top" });
    let done = mcp.ok("subtitle_video", args).await;
    assert_eq!(done["transcribed"], false);
    assert!(!api.data.join("redub.transcribe.json").exists());
    let render = sent(&api.data, "redub.render");
    assert_eq!((&render["segments"], &render["language"]), (&given, &json!("uk")));
    assert_eq!(render["subtitle_position"], "top");
    assert!(render.get("images").is_none() && render.get("picture").is_none() && render.get("transitions").is_none());
    mcp.ok("subtitle_video", json!({ "path": clip, "segments": given, "picture": "black" })).await;
    assert_eq!(sent(&api.data, "redub.render")["picture"], "black");
    let talk = api.data.join("outputs").join("talk.wav");
    write_wav(&talk, 2.0);
    let images = json!([{ "path": cover, "start": 0.0 }, { "path": cover, "start": 1.5 }]);
    mcp.ok("subtitle_video", json!({ "path": talk, "segments": given, "images": images, "transitions": true })).await;
    let render = sent(&api.data, "redub.render");
    assert_eq!((&render["images"], &render["transitions"]), (&images, &json!(true)));

    let args = json!({ "path": clip, "voice": "fake voice", "target_language": "uk", "subtitles": true });
    let dubbed = mcp.call("dub_video", args).await;
    let done = &dubbed["structuredContent"];
    assert_eq!(done["voice_id"], "fake-voice", "{dubbed}");
    assert!(Path::new(done["video_path"].as_str().unwrap()).is_file());
    assert_eq!(done["subtitles_burned"], true);
    let links = dubbed["content"].as_array().unwrap().iter().filter(|c| c["type"] == "resource_link").count();
    assert_eq!(links, 2);
    let params = sent(&api.data, "redub.dub");
    assert_eq!((&params["output"], &params["target_language"]), (&json!("video"), &json!("uk")));
    assert_eq!((&params["subtitles"], &params["subtitle_position"]), (&json!(true), &json!("bottom")));
    let res = mcp.err("dub_video", json!({ "path": clip, "voice": "nobody" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");
}

#[tokio::test]
async fn subtitle_files() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let clip = api.data.join("outputs").join("clip.wav");
    write_wav(&clip, 2.0);

    let args = json!({ "path": clip, "format": "vtt" });
    let req = json!({ "name": "export_subtitles", "arguments": args, "_meta": { "progressToken": "p-file" } });
    let res = mcp.request("tools/call", req).await;
    let done = &res["result"]["structuredContent"];
    let dest = clip.with_extension("vtt");
    assert_eq!(Path::new(done["path"].as_str().unwrap()), dest, "{res}");
    assert!(dest.is_file());
    assert_eq!((&done["transcribed"], &done["language"], &done["cues"]), (&json!(true), &json!("en"), &json!(2)));
    let link = res["result"]["content"].as_array().unwrap().iter().find(|c| c["type"] == "resource_link").cloned();
    assert_eq!(link.expect("a link")["mimeType"], "text/plain");
    assert!(!mcp.progress("p-file").is_empty());
    let params = sent(&api.data, "subtitles.export");
    assert_eq!((&params["format"], &params["dest"]), (&json!("vtt"), &json!(dest)));
    assert_eq!(params["segments"], done["segments"]);
    assert!(done["segments"][0]["words"].is_array());
    let again = mcp.ok("export_subtitles", json!({ "path": clip, "format": "vtt" })).await;
    assert_eq!(Path::new(again["path"].as_str().unwrap()), dest.with_file_name("clip_2.vtt"));

    let given = json!([{ "start": 3700.0, "end": 3702.5, "text": "Over an hour." }]);
    let mine = home.path().join("mine.srt");
    let done = mcp.ok("export_subtitles", json!({ "segments": given, "dest": mine })).await;
    assert_eq!((&done["transcribed"], done.get("segments")), (&json!(false), None));
    let params = sent(&api.data, "subtitles.export");
    assert_eq!((&params["format"], &params["segments"]), (&json!("srt"), &given));
    assert!(std::fs::read_to_string(&mine).unwrap().contains("01:01:40,000 --> 01:01:42,500"));
    assert_eq!(code(&mcp.err("export_subtitles", json!({ "segments": given })).await), "bad_request");
}

fn code(res: &Value) -> &Value {
    &res["structuredContent"]["error"]["code"]
}

fn voice_names(listed: &Value) -> Vec<String> {
    listed["voices"].as_array().unwrap().iter().map(|v| v["name"].as_str().unwrap().to_string()).collect()
}

#[tokio::test]
async fn voices_from_files_recordings_and_bundles() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let uploads = api.data.join("api").join("uploads");
    let (one, two, missing) = (uploads.join("my_talk-1.wav"), uploads.join("b.wav"), uploads.join("gone.wav"));
    write_wav(&one, 2.0);
    write_wav(&two, 1.0);

    let made = mcp.ok("create_voice", json!({ "paths": [one, missing] })).await;
    assert_eq!(made["voice"]["name"], "my talk 1", "{made}");
    assert_eq!((&made["voice"]["language"], &made["language_heard"]), (&json!("uk"), &json!("uk")));
    assert_eq!(made["part"]["index"], 1000);
    assert_eq!(made["recordings"]["parts"].as_array().unwrap().len(), 1);
    assert_eq!(made["skipped"][0]["name"], "gone.wav");
    let voice = made["voice"]["id"].as_str().unwrap().to_string();
    let combine = sent(&api.data, "media.combine");
    assert_eq!((&combine["language"], &combine["voice_id"]), (&json!("auto"), &json!(voice)));

    let args = json!({ "voice": "MY TALK 1", "action": "add", "paths": [two], "remove_music": false });
    let added = mcp.ok("voice_recordings", args).await;
    assert_eq!(added["part"]["index"], 1001);
    assert_eq!(added["voice_id"], voice.as_str());
    assert_eq!(sent(&api.data, "media.combine")["remove_music"], false);
    let listed = mcp.ok("voice_recordings", json!({ "voice": voice })).await;
    let parts: Vec<u64> = listed["parts"].as_array().unwrap().iter().map(|p| p["index"].as_u64().unwrap()).collect();
    assert_eq!(parts, [1000, 1001]);
    let left = mcp.ok("voice_recordings", json!({ "voice": voice, "action": "remove", "part": 1000 })).await;
    assert_eq!(left["summary"]["parts"].as_array().unwrap().len(), 1);
    assert_eq!(code(&mcp.err("voice_recordings", json!({ "voice": voice, "action": "add" })).await), "bad_request");

    let named = mcp.ok("create_voice", json!({ "name": "Talk DE", "paths": [two], "language": "de" })).await;
    assert_eq!(named["voice"]["language"], "de");
    assert!(sent(&api.data, "media.combine").get("language").is_none());
    let before = voice_names(&mcp.ok("list_voices", json!({})).await);
    let res = mcp.err("create_voice", json!({ "name": "Nothing", "paths": [missing] })).await;
    assert_eq!(code(&res), "bad_request");
    assert_eq!(voice_names(&mcp.ok("list_voices", json!({})).await), before, "the half-made voice stayed");
    assert_eq!(code(&mcp.err("create_voice", json!({})).await), "bad_request");

    let args = json!({ "voice": voice, "action": "rename", "name": "Talk", "language": "en" });
    let renamed = mcp.ok("manage_voice", args).await;
    assert_eq!((&renamed["voice"]["name"], &renamed["voice"]["language"]), (&json!("Talk"), &json!("en")));
    assert_eq!(code(&mcp.err("manage_voice", json!({ "voice": voice, "action": "rename" })).await), "bad_request");
    for origin in ["none", "unknown"] {
        let told = mcp.ok("manage_voice", json!({ "voice": voice, "action": "rename", "designed_by": origin })).await;
        assert_eq!(sent(&api.data, "voices.rename"), json!({ "id": told["voice"]["id"], "designed_by": origin }));
    }
    let exported = mcp.call("manage_voice", json!({ "voice": "talk", "action": "export" })).await;
    let bundle = exported["structuredContent"]["path"].as_str().expect("a bundle path").to_string();
    assert!(Path::new(&bundle).is_file());
    let link = exported["content"].as_array().unwrap().iter().find(|c| c["type"] == "resource_link").cloned();
    assert_eq!(link.expect("a link")["mimeType"], "application/zip");
    let copy = mcp.ok("create_voice", json!({ "bundle": bundle, "name": "Copy" })).await;
    assert_eq!((&copy["voice"]["name"], &copy["from"]), (&json!("Copy"), &json!("bundle")));
    let gone = mcp.ok("manage_voice", json!({ "voice": "copy", "action": "delete" })).await;
    assert_eq!(gone["name"], "Copy");
    assert!(!voice_names(&mcp.ok("list_voices", json!({})).await).contains(&"Copy".to_string()));
    assert_eq!(code(&mcp.err("manage_voice", json!({ "voice": " ", "action": "delete" })).await), "bad_request");
}

#[tokio::test]
async fn training_with_progress_pause_and_cancel() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let started = mcp.ok("train_voice", json!({ "voice": "fake voice", "epochs": 3 })).await;
    assert_eq!(sent(&api.data, "train.start"), json!({ "voice_id": "fake-voice", "epochs": 3 }));
    let req =
        json!({ "name": "wait_job", "arguments": { "job": started["job"] }, "_meta": { "progressToken": "p-tr" } });
    let res = mcp.request("tools/call", req).await;
    assert_eq!(res["result"]["structuredContent"]["event"], "train.done", "{res}");
    let progress = mcp.progress("p-tr");
    let values: Vec<f64> = progress.iter().map(|n| n["params"]["progress"].as_f64().unwrap()).collect();
    assert!(!values.is_empty() && values.windows(2).all(|w| w[0] < w[1]), "{values:?}");
    assert!(progress.last().unwrap()["params"]["message"].as_str().unwrap().contains("epoch 3/3"), "{progress:?}");
    let status = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "status" })).await;
    assert_eq!(
        (&status["trained"], &status["trained_epochs"], &status["running"]),
        (&json!(true), &json!(3), &Value::Null)
    );

    let started = mcp.ok("train_voice", json!({ "voice": "fake-voice", "epochs": 20 })).await;
    let pausing = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "pause" })).await;
    assert_eq!(pausing["job"], started["job"]);
    assert_eq!(mcp.ok("wait_job", json!({ "job": started["job"] })).await["state"], "paused");
    let status = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "status" })).await;
    assert!(status["training_paused"].is_object(), "{status}");
    assert_eq!(code(&mcp.err("train_voice", json!({ "voice": "fake-voice" })).await), "paused");
    let resumed = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "resume" })).await;
    assert_ne!(resumed["job"], started["job"]);
    let canceled = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "cancel" })).await;
    assert_eq!(canceled["job"], resumed["job"]);
    let res = mcp.call("wait_job", json!({ "job": resumed["job"] })).await;
    assert_eq!(code(&res), "cancelled", "{res}");

    let started = mcp.ok("train_voice", json!({ "voice": "fake-voice", "epochs": 20, "restart": true })).await;
    assert_eq!(sent(&api.data, "train.start")["restart"], true);
    mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "pause", "job": started["job"] })).await;
    assert_eq!(mcp.ok("wait_job", json!({ "job": started["job"] })).await["state"], "paused");
    let discarded = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "cancel" })).await;
    assert_eq!(discarded["discarded"], true, "{discarded}");
    let status = mcp.ok("train_voice", json!({ "voice": "fake-voice", "action": "status" })).await;
    assert_eq!(status["training_paused"], Value::Null);
    assert_eq!(code(&mcp.err("train_voice", json!({ "voice": "fake-voice", "action": "cancel" })).await), "not_found");
}

#[tokio::test]
async fn transcripts_respeak_and_convert() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let clip = api.data.join("outputs").join("talk.wav");
    write_wav(&clip, 2.0);

    let req = json!({ "name": "transcribe", "arguments": { "path": clip }, "_meta": { "progressToken": "p-t" } });
    let res = mcp.request("tools/call", req).await;
    let t = &res["result"]["structuredContent"];
    assert_eq!((&t["state"], &t["language"]), (&json!("done"), &json!("en")), "{res}");
    assert_eq!(t["segments"].as_array().unwrap().len(), 2);
    assert!(t["segments"][0].get("words").is_none(), "{t}");
    assert!(!mcp.progress("p-t").is_empty());
    let t = mcp.ok("transcribe", json!({ "path": clip, "include_words": true, "translate_to": "uk" })).await;
    assert_eq!((&t["translated"], &t["segments"][0]["source_text"]), (&json!(true), &json!("Hello there.")));
    assert!(t["segments"][0]["words"].is_array());
    assert_eq!(sent(&api.data, "redub.transcribe")["translate_to"], "uk");

    let args = json!({ "path": clip, "voice": "fake voice", "translate_to": "uk", "speed": 1.1 });
    let spoken = mcp.call("respeak", args).await;
    let done = &spoken["structuredContent"];
    assert_eq!(done["transcribed"], true, "{spoken}");
    assert_eq!(done["segments"][0], json!({ "start": 0.0, "end": 1.0, "text": "[uk] Hello there." }));
    assert_eq!(done["video_path"], Value::Null);
    assert!(Path::new(done["path"].as_str().unwrap()).is_file());
    let links = spoken["content"].as_array().unwrap().iter().filter(|c| c["type"] == "resource_link").count();
    assert_eq!(links, 1);
    let render = sent(&api.data, "redub.render");
    assert_eq!(
        (&render["mode"], &render["output"], &render["speed"]),
        (&json!("respeak"), &json!("audio"), &json!(1.1))
    );
    assert_eq!((&render["language"], &render["translated"]), (&json!("uk"), &json!(true)));
    assert_eq!(render["segments"], done["segments"]);

    let video = api.data.join("outputs").join("clip.mp4");
    std::fs::write(&video, b"video").unwrap();
    let lines = json!([{ "start": 0.0, "end": 1.0, "text": "Mine." }]);
    let args = json!({ "path": video, "segments": lines, "language": "de", "subtitles": true, "timing": "natural" });
    let done = mcp.ok("respeak", args).await;
    assert_eq!(done["transcribed"], false);
    assert!(Path::new(done["video_path"].as_str().unwrap()).is_file());
    assert!(done["uri"].as_str().unwrap().ends_with(".mp4"), "{done}");
    let render = sent(&api.data, "redub.render");
    assert_eq!((&render["output"], &render["segments"], &render["language"]), (&json!("video"), &lines, &json!("de")));
    assert_eq!((&render["subtitles"], &render["timing"]), (&json!(true), &json!("natural")));
    assert!(render.get("translated").is_none());

    let args = json!({ "path": video, "voice_match": 0.5, "keep_background": false, "format": "mp3" });
    let converted = mcp.ok("convert_voice", args).await;
    assert_eq!(converted["voice_id"], "fake-voice", "{converted}");
    let render = sent(&api.data, "redub.render");
    assert_eq!(
        (&render["mode"], &render["voice_match"], &render["output"]),
        (&json!("convert"), &json!(0.5), &json!("video"))
    );
    assert_eq!((&render["keep_background"], &render["output_format"]), (&json!(false), &json!("mp3")));
    mcp.ok("engine_call", json!({ "method": "voices.create", "params": { "name": "Untrained" } })).await;
    assert_eq!(code(&mcp.err("convert_voice", json!({ "path": clip, "voice": "untrained" })).await), "bad_request");

    let split = mcp.ok("split_tracks", json!({ "path": video })).await;
    let tracks = split["tracks"].as_array().unwrap();
    let names: Vec<&str> = tracks.iter().map(|t| t["track"].as_str().unwrap()).collect();
    assert_eq!(names, ["speaker", "speaker", "music", "effects"], "{split}");
    assert!(tracks.iter().all(|t| Path::new(t["path"].as_str().unwrap()).is_file() && t["uri"].is_string()));
    assert_eq!(sent(&api.data, "redub.tracks"), json!({ "path": video }));
    let added = mcp.ok("add_track_audio", json!({ "project": split["project"], "path": video })).await;
    assert_eq!(added["name"], "clip.mp4", "{added}");
    let clip = |file: &Value, at: f64| json!({ "file": file, "start_s": at, "offset_s": 0.0, "length_s": 0.5 });
    let project = &split["project"];
    let part = json!([clip(&tracks[0]["file"], 0.25)]);
    let args = json!({ "project": project, "clips": part, "voice": "fake voice", "voice_match": 0.5 });
    let req =
        json!({ "name": "change_track_voice", "arguments": args.clone(), "_meta": { "progressToken": "p-voice" } });
    let res = mcp.request("tools/call", req).await;
    let changed = &res["result"]["structuredContent"];
    assert_eq!((&changed["start_s"], &changed["duration_s"]), (&json!(0.25), &json!(0.5)), "{res}");
    assert_eq!((&changed["project"], &changed["voice_id"]), (project, &json!("fake-voice")));
    assert!(Path::new(changed["path"].as_str().unwrap()).is_file() && changed["file"].is_string());
    assert!(!mcp.progress("p-voice").is_empty());
    let asked = json!({ "project": project, "clips": part, "voice_id": "fake-voice", "voice_match": 0.5 });
    assert_eq!(sent(&api.data, "redub.tracks_voice"), asked);
    let job = changed["job"].as_str().unwrap();
    let next = format!("job{}", job.trim_start_matches("job").parse::<u32>().unwrap() + 1);
    assert_eq!(mcp.canceled(&api.data, "change_track_voice", args, "redub.tracks_voice", &next).await, "cancelled");
    assert_eq!(sent(&api.data, "redub.cancel"), json!({ "job": next }));
    let mixed = json!([
        { "muted": false, "clips": [clip(&tracks[0]["file"], 0.0), clip(&added["file"], 0.5)] },
        { "muted": true, "clips": [] },
    ]);
    let args = json!({ "project": split["project"], "tracks": mixed, "output": "audio", "format": "flac" });
    let saved = mcp.ok("export_tracks", args.clone()).await;
    assert!(Path::new(saved["path"].as_str().unwrap()).is_file(), "{saved}");
    let mut wanted = args;
    wanted["output_format"] = wanted.as_object_mut().unwrap().remove("format").unwrap();
    assert_eq!(sent(&api.data, "redub.tracks_export"), wanted);
}

#[tokio::test]
async fn results_listed_exported_and_deleted() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let spoken = mcp.ok("speak", json!({ "text": "Hello.", "include_audio": false })).await;
    let path = spoken["path"].as_str().unwrap().to_string();

    let listed = mcp.ok("list_results", json!({ "kind": "speak", "limit": 5 })).await;
    assert_eq!(
        (&listed["results"][0]["path"], &listed["results"][0]["uri"]),
        (&json!(path), &spoken["uri"]),
        "{listed}"
    );
    let exported = mcp.call("export_audio", json!({ "path": path, "format": "mp3", "quality": "high" })).await;
    let mp3 = exported["structuredContent"]["path"].as_str().expect("the export's path").to_string();
    assert!(mp3.ends_with(".mp3") && Path::new(&mp3).is_file(), "{exported}");
    let link = exported["content"].as_array().unwrap().iter().find(|c| c["type"] == "resource_link").cloned();
    assert_eq!(link.expect("a link")["mimeType"], "audio/mpeg");

    let gone = mcp.ok("delete_result", json!({ "path": path })).await;
    assert_eq!(gone["deleted"].as_array().unwrap().len(), 2, "{gone}");
    assert!(!Path::new(&path).exists() && !Path::new(&mp3).exists());
    assert_eq!(mcp.ok("list_results", json!({})).await["results"], json!([]));
    let res = mcp.err("delete_result", json!({ "path": home.path().join("x.wav") })).await;
    assert_eq!(code(&res), "bad_request");
}

#[tokio::test]
async fn canceling_speak_cancels_its_job() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let long = "One. Two. Three. Four. Five. Six. Seven. Eight.";
    let id = 99;
    let call = json!({ "name": "speak", "arguments": { "text": long } });
    mcp.send(json!({ "jsonrpc": "2.0", "id": id, "method": "tools/call", "params": call })).await;
    tokio::time::sleep(Duration::from_millis(1200)).await;
    let cancel = json!({ "requestId": id, "reason": "test" });
    mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
    let res = mcp.call("wait_job", json!({ "job": "job1", "timeout_s": 20 })).await;
    assert_eq!(res["isError"], true, "{res}");
    assert_eq!(res["structuredContent"]["error"]["code"], "cancelled", "{res}");
}

fn long_book(chapters: usize) -> Value {
    let chapter = |i: usize| json!({ "title": format!("Part {i}"), "text": "Some text." });
    json!({ "title": "Long", "chapters": (1..=chapters).map(chapter).collect::<Vec<_>>() })
}

#[tokio::test]
async fn jobs_wait_their_turn() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    assert_eq!(mcp.ok("job_status", json!({})).await, json!({ "paused": false, "items": [] }));
    let said = json!([{ "title": "One", "text": "\"Hi,\" said Anna." }]);
    mcp.ok("find_speakers", json!({ "chapters": said, "language": "en" })).await;

    let first = mcp.ok("start_book", long_book(20)).await;
    assert!(first["id"].is_string() && first.get("queued").is_none(), "{first}");
    let spoken = mcp.ok("speak", json!({ "text": "One. Two.", "timeout_s": 1 })).await;
    assert_eq!((&spoken["state"], &spoken["ahead"]), (&json!("waiting"), &json!(1)), "{spoken}");
    assert_eq!((&spoken["voice"], &spoken["queue_paused"]), (&json!("Fake voice"), &json!(false)));
    assert!(spoken["message"].as_str().unwrap().contains("behind 1 job: follow it with wait_job"), "{spoken}");
    let speech = spoken["job"].as_str().unwrap().to_string();
    assert!(speech.starts_with("queue-"), "{spoken}");
    let second = mcp.ok("start_book", long_book(1)).await;
    assert_eq!((&second["state"], &second["ahead"]), (&json!("waiting"), &json!(2)), "{second}");
    assert!(second.get("id").is_none() && second["message"].as_str().unwrap().contains("started"), "{second}");
    let last = mcp.ok("speak", json!({ "text": "Never said.", "timeout_s": 1 })).await;
    assert_eq!(
        mcp.queue_of(4).await,
        ["book.start running", "tts.generate waiting", "book.start waiting", "tts.generate waiting"]
    );
    assert_eq!(mcp.ok("job_status", json!({})).await["items"][1]["title"], "One. Two.");

    let gone = mcp.ok("cancel_job", json!({ "job": last["job"] })).await;
    assert_eq!(gone, json!({ "job": last["job"], "cancelled": true }));
    assert_eq!(code(&mcp.err("wait_job", json!({ "job": last["job"] })).await), "cancelled");
    assert_eq!(code(&mcp.err("cancel_job", json!({ "job": last["job"] })).await), "not_found");

    let status = mcp.ok("job_status", json!({ "job": speech })).await;
    assert_eq!((&status["state"], &status["ahead"]), (&json!("waiting"), &json!(1)), "{status}");
    assert_eq!(status["method"], "tts.generate");
    let mut other = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let status = other.ok("job_status", json!({ "job": speech })).await;
    assert_eq!((&status["state"], &status["ahead"]), (&json!("waiting"), &json!(1)), "another client: {status}");
    let waited = mcp.ok("wait_job", json!({ "job": speech, "timeout_s": 1 })).await;
    assert_eq!((&waited["state"], &waited["timed_out"]), (&json!("waiting"), &json!(true)), "{waited}");

    let clip = api.data.join("outputs").join("clip.wav");
    write_wav(&clip, 1.0);
    let video = mcp.ok("export_video", json!({ "path": clip })).await;
    assert!(!video["job"].as_str().unwrap().starts_with("queue-"), "a video is made beside a book: {video}");

    let id = mcp.begin("wait_job", json!({ "job": speech })).await;
    let done = mcp.answer(id).await;
    let st = &done["structuredContent"];
    assert_eq!(
        (&st["job"], &st["state"], &st["event"]),
        (&json!(speech), &json!("done"), &json!("tts.done")),
        "{done}"
    );
    assert!(st["started"].is_object() && st.get("ahead").is_none(), "{st}");
    let progress = mcp.progress(&format!("call-{id}"));
    let told: Vec<&str> = progress.iter().map(|n| n["params"]["message"].as_str().unwrap()).collect();
    assert_eq!(told[0], "it waits in the queue behind 1 job");
    assert!(told.last().unwrap().starts_with("tts.chunk"), "{told:?}");
    let values: Vec<f64> = progress.iter().map(|n| n["params"]["progress"].as_f64().unwrap()).collect();
    assert!(values.windows(2).all(|w| w[0] < w[1]), "{values:?}");

    let done = mcp.ok("wait_job", json!({ "job": second["job"] })).await;
    assert_eq!((&done["event"], &done["job"]), (&json!("book.done"), &second["job"]), "{done}");
    let book = done["started"]["id"].as_str().expect("the book's id, known since its turn");
    assert_eq!(mcp.ok("book_status", json!({ "id": book })).await["status"], "done");
    assert_eq!(mcp.ok("job_status", json!({ "job": first["job"] })).await["state"], "done");

    mcp.ok("speak", json!({ "text": "1. 2. 3. 4. 5. 6. 7. 8.", "timeout_s": 1 })).await;
    let again = mcp.ok("find_speakers", json!({ "chapters": said, "language": "en" })).await;
    assert!(again["job"].as_str().unwrap().starts_with("queue-"), "{again}");
    assert_eq!((&again["state"], &again["characters"][0]["name"]), (&json!("done"), &json!("Anna")), "{again}");
    mcp.ok("start_book", long_book(3)).await;
    let params = json!({ "voice_id": "nobody", "text": "Hi." });
    let args = json!({ "method": "tts.generate", "params": params, "queue": true });
    let queued = mcp.ok("engine_call", args).await;
    assert_eq!((&queued["queued"], &queued["ahead"]), (&json!(true), &json!(1)), "{queued}");
    let failed = mcp.err("wait_job", json!({ "job": queued["job"] })).await;
    assert_eq!(code(&failed), "not_found", "refused at its turn: {failed}");
}

#[tokio::test]
async fn a_job_that_waits_for_the_license_says_so() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    api.hub.set_line_mode(LineMode::Commercial);
    let book = mcp.ok("start_book", long_book(20)).await;
    let paid = mcp.ok("speak", json!({ "text": "Paid.", "timeout_s": 1 })).await;
    assert!(paid["state"] == "waiting" && paid.get("reason").is_none(), "{paid}");
    api.hub.set_line_mode(LineMode::Lost);

    let status = mcp.ok("job_status", json!({ "job": paid["job"] })).await;
    assert_eq!((&status["state"], &status["reason"]), (&json!("waiting"), &json!("licence")), "{status}");
    let item = mcp.ok("job_status", json!({})).await["items"][1].clone();
    assert!(item["reason"] == "licence" && item["message"].is_string(), "{item}");
    let waited = mcp.ok("wait_job", json!({ "job": paid["job"], "timeout_s": 1 })).await;
    assert!(waited["message"].as_str().unwrap().contains("commercial license"), "{waited}");
    let own = mcp.ok("speak", json!({ "text": "Own.", "timeout_s": 1 })).await;
    assert_eq!((&own["ahead"], own.get("reason")), (&json!(1), None), "the job that waits is not before it: {own}");

    mcp.ok("cancel_job", json!({ "job": book["job"] })).await;
    let done = mcp.ok("wait_job", json!({ "job": own["job"] })).await;
    assert_eq!(done["state"], "done", "{done}");
    api.hub.set_line_mode(LineMode::Commercial);
    let done = mcp.ok("wait_job", json!({ "job": paid["job"] })).await;
    assert_eq!(done["state"], "done", "{done}");
}

#[tokio::test]
async fn canceling_a_call_takes_its_job_out_of_the_queue() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let book = mcp.ok("start_book", long_book(6)).await;
    let id = mcp.begin("speak", json!({ "text": "Never said." })).await;
    mcp.queue_of(2).await;
    let waiting = mcp.ok("job_status", json!({})).await["items"][1]["job"].clone();
    let cancel = json!({ "requestId": id, "reason": "test" });
    mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
    assert_eq!(code(&mcp.err("wait_job", json!({ "job": waiting })).await), "cancelled");
    assert_eq!(mcp.queue_of(1).await, ["book.start running"]);
    assert!(!api.data.join("tts.generate.json").exists(), "the engine never got it");

    mcp.ok("cancel_job", json!({ "job": book["job"] })).await;
    assert_eq!(sent_soon(&api.data, "book.cancel").await, json!({ "id": book["id"] }));
}

#[tokio::test]
async fn a_training_in_the_queue() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    mcp.ok("engine_call", json!({ "method": "voices.create", "params": { "name": "Other" } })).await;

    let running = mcp.ok("train_voice", json!({ "voice": "fake voice", "epochs": 60 })).await;
    assert_eq!(running["state"], "running", "{running}");
    let waiting = mcp.ok("train_voice", json!({ "voice": "other" })).await;
    assert_eq!((&waiting["state"], &waiting["ahead"]), (&json!("waiting"), &json!(1)), "{waiting}");
    let status = mcp.ok("train_voice", json!({ "voice": "other", "action": "status" })).await;
    assert_eq!((&status["waiting"]["job"], &status["running"]["job"]), (&waiting["job"], &running["job"]), "{status}");
    let status = mcp.ok("train_voice", json!({ "voice": "fake voice", "action": "status" })).await;
    assert_eq!(status["waiting"], Value::Null, "{status}");

    let res = mcp.err("train_voice", json!({ "voice": "other", "action": "pause" })).await;
    assert!(code(&res) == "bad_request" && res.to_string().contains("has not started"), "{res}");
    let out = mcp.ok("train_voice", json!({ "voice": "other", "action": "cancel" })).await;
    assert_eq!(out, json!({ "job": waiting["job"], "cancelled": true }));
    assert_eq!(mcp.queue_of(1).await, ["train.start running"], "the training of the other voice goes on");

    let resumed = mcp.ok("train_voice", json!({ "voice": "fake voice", "action": "resume" })).await;
    assert_eq!(resumed["state"], "waiting");
    let paused = mcp.ok("train_voice", json!({ "voice": "fake voice", "action": "pause" })).await;
    assert_eq!(paused["job"], running["job"], "the one that runs, not the one that waits");
    assert_eq!(mcp.ok("wait_job", json!({ "job": running["job"] })).await["state"], "paused");
    let taken = mcp.ok("train_voice", json!({ "voice": "fake voice", "action": "cancel" })).await;
    assert_eq!(taken["job"], resumed["job"]);
    assert_eq!(code(&mcp.err("wait_job", json!({ "job": resumed["job"] })).await), "cancelled");
}

#[tokio::test]
async fn what_waits_goes_on_with_the_next_engine() {
    let mut api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let lost = mcp.ok("start_book", long_book(20)).await;
    let id = mcp.begin("speak", json!({ "text": "Hi.", "include_audio": false })).await;
    mcp.queue_of(2).await;
    let _ = mcp.call("engine_call", json!({ "method": "shutdown" })).await;
    assert_eq!(code(&mcp.err("wait_job", json!({ "job": lost["job"] })).await), "internal");
    assert_eq!(mcp.queue_of(1).await, ["tts.generate waiting"]);
    api.start_engine().await;
    let done = mcp.answer(id).await;
    assert_eq!(done["structuredContent"]["state"], "done", "{done}");
    assert!(done["structuredContent"]["job"].as_str().unwrap().starts_with("queue-"), "{done}");
}

#[tokio::test]
async fn a_job_that_had_not_waited_goes_on_with_the_next_engine() {
    let mut api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let long = json!({ "text": "One. Two. Three. Four. Five. Six.", "timeout_s": 1, "include_audio": false });

    let job = mcp.ok("speak", long.clone()).await["job"].clone();
    assert!(!job.as_str().unwrap().starts_with("queue-"), "{job}");
    let id = mcp.begin("wait_job", json!({ "job": job, "timeout_s": 20 })).await;
    let _ = mcp.call("engine_call", json!({ "method": "shutdown" })).await;
    let mut status = Value::Null;
    for _ in 0..200 {
        status = mcp.ok("job_status", json!({ "job": job })).await;
        if status["state"] == "waiting" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let moved = status["job"].clone();
    assert!(moved.as_str().unwrap().starts_with("queue-") && status["state"] == "waiting", "{status}");
    api.start_engine().await;
    let done = mcp.answer(id).await["structuredContent"].clone();
    assert_eq!((&done["job"], &done["state"], &done["event"]), (&moved, &json!("done"), &json!("tts.done")), "{done}");
    assert_eq!(mcp.ok("wait_job", json!({ "job": job })).await["job"], moved);

    let job = mcp.ok("speak", long).await["job"].clone();
    assert!(!job.as_str().unwrap().starts_with("queue-"), "{job}");
    let _ = mcp.call("engine_call", json!({ "method": "shutdown" })).await;
    while mcp.queue_of(1).await != ["tts.generate waiting"] {
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let left = mcp.ok("cancel_job", json!({ "job": job })).await;
    assert!(left["job"].as_str().unwrap().starts_with("queue-"), "{left}");
    mcp.queue_of(0).await;
    assert_eq!(code(&mcp.err("wait_job", json!({ "job": job })).await), "cancelled");
}

#[tokio::test]
async fn jobs_go_on_after_mimvox_restarts() {
    let mut api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let long = "One. Two. Three. Four. Five. Six. Seven. Eight.";
    let runs = mcp.begin("speak", json!({ "text": long, "include_audio": false })).await;
    assert_eq!(mcp.queue_of(1).await, ["tts.generate running"]);
    let speech = mcp.begin("speak", json!({ "text": "Hi.", "include_audio": false })).await;
    mcp.queue_of(2).await;
    let take = mcp.begin("design_voice", json!({ "text": "Hello.", "language": "en", "include_audio": false })).await;
    assert_eq!(mcp.queue_of(3).await, ["tts.generate running", "tts.generate waiting", "voices.design waiting"]);

    api = api.restart().await;
    for (id, what) in [(runs, "the one that ran"), (speech, "the one that waited")] {
        let done = mcp.answer(id).await["structuredContent"].clone();
        assert_eq!(done["state"], "done", "{what}: {done}");
        assert!(done["job"].as_str().unwrap().starts_with("queue-"), "{what}: {done}");
        assert!(Path::new(done["path"].as_str().unwrap()).is_file(), "{what}: {done}");
    }
    let made = mcp.answer(take).await["structuredContent"].clone();
    assert!(made["take"].is_string() && Path::new(made["path"].as_str().unwrap()).is_file(), "{made}");
    mcp.queue_of(0).await;
    assert!(api.data.is_dir());
}

/// An API whose answers and events the test makes itself.
#[derive(Clone, Default)]
struct Script {
    asked: Arc<Mutex<Vec<Value>>>,
    /// What `/rpc` answers to a method that starts a job, with its status.
    job: Arc<Mutex<(u16, Value)>>,
    /// None: this Mimvox has no queue.
    queue: Arc<Mutex<Option<Value>>>,
    events: Arc<Mutex<Option<mpsc::UnboundedSender<String>>>>,
}

impl Script {
    async fn serve(&self) -> String {
        let (rpc, queue, events) = (self.clone(), self.clone(), self.clone());
        let answer = |status: u16, body: Value| (StatusCode::from_u16(status).unwrap(), Json(body));
        let rpc = move |Json(req): Json<Value>| async move {
            rpc.asked.lock().unwrap().push(req.clone());
            if req["method"] == "voices.list" {
                return answer(200, json!({ "voices": [{ "id": "v", "name": "Voice", "language": "en" }] }));
            }
            let (status, body) = rpc.job.lock().unwrap().clone();
            answer(status, body)
        };
        let queue = move || async move {
            match queue.queue.lock().unwrap().clone() {
                Some(items) => answer(200, json!({ "paused": false, "items": items })),
                None => answer(404, Value::Null),
            }
        };
        let events = move || async move {
            let (tx, rx) = mpsc::unbounded_channel::<String>();
            *events.events.lock().unwrap() = Some(tx);
            let next = |mut rx: mpsc::UnboundedReceiver<String>| async move {
                rx.recv().await.map(|text| (Ok::<_, std::io::Error>(text), rx))
            };
            Body::from_stream(futures_util::stream::unfold(rx, next))
        };
        let app = Router::new().route("/rpc", post(rpc)).route("/queue", get(queue)).route("/events", get(events));
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        tokio::spawn(axum::serve(listener, app).into_future());
        url
    }

    fn event(&self, event: &str, job: Option<&str>, data: Value) {
        let line = format!("data: {}\n\n", json!({ "event": event, "job": job, "data": data }));
        self.events.lock().unwrap().as_ref().expect("no client listens").send(line).unwrap();
    }

    /// Ends the event stream and waits until the client has opened it again.
    async fn cut(&self) {
        *self.events.lock().unwrap() = None;
        tokio::time::timeout(WAIT, async {
            while self.events.lock().unwrap().is_none() {
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        })
        .await
        .expect("mimvox-mcp did not connect again");
    }

    fn queued(&self, job: &str) {
        *self.job.lock().unwrap() = (200, json!({ "job": job, "queued": true, "ahead": 0 }));
        *self.queue.lock().unwrap() =
            Some(json!([{ "job": job, "method": "tts.generate", "state": "waiting", "title": "Hi." }]));
    }

    async fn asked_for_job(&self) {
        while !self.asked.lock().unwrap().iter().any(|r| r["method"] == "tts.generate") {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        self.asked.lock().unwrap().clear();
    }
}

#[tokio::test]
async fn queued_jobs_are_followed_through_restarts() {
    let mimvox = Script::default();
    mimvox.queued("queue-1");
    let url = mimvox.serve().await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&url, home.path(), &[], &[]).await;

    let id = mcp.begin("speak", json!({ "text": "Hi.", "include_audio": false })).await;
    mimvox.asked_for_job().await;
    mimvox.event("queue.started", Some("queue-1"), json!({ "segments": 2 }));
    mimvox.event("engine.exited", None, json!({ "code": 1 }));
    mimvox.event("queue.waiting", Some("queue-1"), json!({ "ahead": 0 }));
    mimvox.event("ready", None, json!({}));
    mimvox.event("queue.started", Some("queue-1"), json!({ "segments": 2 }));
    mimvox.event("tts.chunk", Some("queue-1"), json!({ "index": 0 }));
    mimvox.cut().await;
    let mut state = Value::Null;
    for _ in 0..100 {
        state = mcp.ok("job_status", json!({ "job": "queue-1" })).await["state"].clone();
        if state == "waiting" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert_eq!(state, "waiting", "it went back to its place while no events came");
    mimvox.event("queue.started", Some("queue-1"), json!({ "dropped_marks": ["laugh"] }));
    mimvox.event("tts.done", Some("queue-1"), json!({ "path": "/x/outputs/a.wav", "duration_s": 1.0 }));
    let done = mcp.answer(id).await["structuredContent"].clone();
    assert_eq!((&done["state"], &done["job"]), (&json!("done"), &json!("queue-1")), "{done}");
    assert_eq!(done["dropped_marks"], json!(["laugh"]));

    mimvox.queued("queue-2");
    let id = mcp.begin("speak", json!({ "text": "Hi." })).await;
    mimvox.asked_for_job().await;
    *mimvox.queue.lock().unwrap() = Some(json!([]));
    mimvox.cut().await;
    let res = mcp.answer(id).await;
    assert!(code(&res) == "missed" && res.to_string().contains("list_results"), "{res}");
    assert_eq!(mcp.ok("job_status", json!({ "job": "queue-2" })).await["state"], "error");
    for job in ["queue-2", "queue-77"] {
        assert_eq!(code(&mcp.err("wait_job", json!({ "job": job })).await), "missed", "{job}");
    }
}

#[tokio::test]
async fn a_job_is_found_by_the_id_an_earlier_engine_gave_it() {
    let mimvox = Script::default();
    *mimvox.job.lock().unwrap() = (200, json!({ "job": "job-5" }));
    let moved = |job: &str| json!({ "job": job, "was": "job-5", "method": "tts.generate", "state": "waiting" });
    let url = mimvox.serve().await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&url, home.path(), &[], &[]).await;
    let speak = json!({ "text": "Hi.", "include_audio": false });

    let first = mcp.begin("speak", speak.clone()).await;
    mimvox.asked_for_job().await;
    *mimvox.queue.lock().unwrap() = Some(json!([moved("queue-7")]));
    mimvox.cut().await;
    mimvox.event("ready", None, json!({}));
    while mcp.ok("job_status", json!({ "job": "job-5" })).await["job"] != "queue-7" {
        tokio::time::sleep(Duration::from_millis(20)).await;
    }

    // The next engine gives the id again, and ends too, while the first job still names it.
    let second = mcp.begin("speak", speak).await;
    mimvox.asked_for_job().await;
    *mimvox.queue.lock().unwrap() = Some(json!([moved("queue-7"), moved("queue-8")]));
    mimvox.cut().await;
    while mcp.ok("job_status", json!({ "job": "job-5" })).await["job"] != "queue-8" {
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    for (id, job) in [(first, "queue-7"), (second, "queue-8")] {
        mimvox.event("tts.done", Some(job), json!({ "path": format!("/x/outputs/{job}.wav") }));
        let done = mcp.answer(id).await["structuredContent"].clone();
        assert_eq!((&done["job"], &done["state"]), (&json!(job), &json!("done")), "{done}");
    }
}

#[tokio::test]
async fn a_mimvox_without_a_queue_answers_busy() {
    let mimvox = Script::default();
    let busy = json!({ "code": "busy", "message": "A book is being read.", "reason": "book" });
    *mimvox.job.lock().unwrap() = (409, busy);
    let url = mimvox.serve().await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&url, home.path(), &[], &[]).await;
    let res = mcp.err("speak", json!({ "text": "Hi." })).await;
    assert_eq!((code(&res), &res["structuredContent"]["error"]["reason"]), (&json!("busy"), &json!("book")), "{res}");
    assert_eq!(mimvox.asked.lock().unwrap().last().unwrap()["queue"], true);
    *mimvox.job.lock().unwrap() = (200, json!({ "job": "job-1" }));
    let started = mcp.ok("train_voice", json!({ "voice": "voice" })).await;
    assert_eq!((&started["job"], &started["state"]), (&json!("job-1"), &json!("running")));
    assert_eq!(mcp.ok("job_status", json!({ "job": "job-1" })).await["state"], "running");
    let res = mcp.err("job_status", json!({})).await;
    assert!(res["content"][0]["text"].as_str().unwrap().contains("has no queue"), "{res}");
}

#[tokio::test]
async fn design_takes_kept_and_deleted() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;

    let made =
        mcp.call("design_voice", json!({ "text": "Hello there.", "language": "en", "description": "male" })).await;
    assert_ne!(made["isError"], true, "{made}");
    let summary = &made["structuredContent"];
    let take = summary["take"].as_str().unwrap().to_string();
    let path = summary["path"].as_str().unwrap().to_string();
    assert_eq!(Path::new(&path).parent().unwrap().parent().unwrap().file_name().unwrap(), "design");
    let content = made["content"].as_array().unwrap();
    let audio = content.iter().find(|c| c["type"] == "audio").expect("audio content: /files serves design takes");
    assert_eq!(BASE64.decode(audio["data"].as_str().unwrap()).unwrap(), std::fs::read(&path).unwrap());

    let listed = mcp.ok("list_design_takes", json!({})).await;
    assert_eq!(listed["takes"][0]["id"], take.as_str());
    let kept = mcp.ok("keep_design_take", json!({ "take": take, "name": "Designed" })).await;
    assert_eq!(kept["voice"]["name"], "Designed");
    assert_eq!(kept["voice"]["language"], "en");
    let res = mcp.err("keep_design_take", json!({ "take": "nope", "name": "X" })).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "not_found");
    let res = mcp.err("delete_design_take", json!({})).await;
    assert_eq!(res["structuredContent"]["error"]["code"], "bad_request");
    let left = mcp.ok("delete_design_take", json!({ "take": take })).await;
    assert_eq!(left["takes"], json!([]));

    let id = 98;
    let call = json!({ "name": "design_voice", "arguments": { "text": "A slow one.", "language": "en" } });
    mcp.send(json!({ "jsonrpc": "2.0", "id": id, "method": "tools/call", "params": call })).await;
    tokio::time::sleep(Duration::from_millis(800)).await;
    let cancel = json!({ "requestId": id, "reason": "test" });
    mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
    let marker = api.data.join("design-canceled");
    for _ in 0..50 {
        if marker.is_file() {
            break;
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
    assert!(marker.is_file(), "canceling design_voice did not cancel the take");
}

#[tokio::test]
async fn design_takes_wait_in_the_queue() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let design = |text: &str| json!({ "text": text, "language": "en", "include_audio": false });

    let book = mcp.ok("start_book", long_book(40)).await;
    let id = mcp.begin("design_voice", design("Hello there.")).await;
    mcp.queue_of(2).await;
    let mut briefly = design("Later.");
    briefly["timeout_s"] = json!(1);
    let waits = mcp.ok("design_voice", briefly).await;
    assert_eq!((&waits["state"], &waits["ahead"]), (&json!("waiting"), &json!(2)), "{waits}");
    let gone = mcp.begin("design_voice", design("Never.")).await;
    assert_eq!(mcp.queue_of(4).await[1..], ["voices.design waiting"; 3]);
    let cancel = json!({ "requestId": gone, "reason": "test" });
    mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
    mcp.queue_of(3).await;
    mcp.ok("cancel_job", json!({ "job": book["job"] })).await;

    let made = mcp.answer(id).await["structuredContent"].clone();
    assert!(Path::new(made["path"].as_str().unwrap()).is_file(), "{made}");
    let told = format!("call-{id}");
    assert!(mcp.notes.iter().any(|n| n["params"]["progressToken"] == told.as_str()), "its place was not told");
    let later = mcp.ok("wait_job", json!({ "job": waits["job"], "timeout_s": 20 })).await;
    assert_eq!((&later["state"], &later["result"]["text"]), (&json!("done"), &json!("Later.")), "{later}");
    assert_eq!(mcp.ok("list_design_takes", json!({})).await["takes"].as_array().unwrap().len(), 2);

    // Canceled while it is made, after its wait.
    let speech = json!({ "text": "One. Two. Three. Four. Five.", "timeout_s": 1, "include_audio": false });
    assert_eq!(mcp.ok("speak", speech).await["state"], "running");
    let id = mcp.begin("design_voice", design("A slow one.")).await;
    mcp.queue_of(2).await;
    while mcp.queue_of(1).await != ["voices.design running"] {
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let cancel = json!({ "requestId": id, "reason": "test" });
    mcp.send(json!({ "jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel })).await;
    mcp.queue_of(0).await;
    assert!(api.data.join("design-canceled").is_file());
}

#[tokio::test]
async fn api_down_is_a_clear_tool_error() {
    let home = tempfile::tempdir().unwrap();
    let url = format!("http://127.0.0.1:{}", free_port());
    let mut mcp = Mcp::start(&url, home.path(), &[], &[]).await;
    let list = mcp.request("tools/list", json!({})).await;
    assert_eq!(list["result"]["tools"].as_array().unwrap().len(), TOOLS.len());
    for (tool, args) in
        [("list_voices", json!({})), ("speak", json!({ "text": "Hi." })), ("wait_job", json!({ "job": "job1" }))]
    {
        let res = mcp.err(tool, args).await;
        assert_eq!(res["structuredContent"]["error"]["code"], "unreachable", "{tool}: {res}");
        let text = res["content"][0]["text"].as_str().unwrap();
        assert!(text.contains("Mimvox Settings") && text.contains("mimvox serve"), "{text}");
    }
}

#[tokio::test]
async fn token_rules() {
    let api = api(Some("s3cret-token")).await;
    let home = tempfile::tempdir().unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    let res = mcp.err("list_voices", json!({})).await;
    let error = &res["structuredContent"]["error"];
    assert_eq!(error["code"], "unauthorized");
    assert_eq!(error["http_status"], 401);
    assert!(error["message"].as_str().unwrap().contains("MIMVOX_API_TOKEN"), "{error}");

    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[("MIMVOX_API_TOKEN", "s3cret-token")]).await;
    assert_eq!(mcp.ok("list_voices", json!({})).await["voices"][0]["id"], "fake-voice");

    let file = home.path().join("token.txt");
    std::fs::write(&file, "s3cret-token\n").unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &["--token-file", file.to_str().unwrap()], &[]).await;
    assert_eq!(mcp.ok("list_voices", json!({})).await["voices"][0]["id"], "fake-voice");

    // The server's own token file, found through MIMVOX_DATA as the server finds it.
    std::fs::create_dir_all(home.path().join("api")).unwrap();
    std::fs::write(home.path().join("api").join("token"), "s3cret-token\n").unwrap();
    let mut mcp = Mcp::start(&api.url, home.path(), &[], &[]).await;
    assert_eq!(mcp.ok("list_voices", json!({})).await["voices"][0]["id"], "fake-voice");
    // Not sent anywhere but loopback.
    let lan = api.url.replace("127.0.0.1", "localhost.invalid");
    let mut mcp = Mcp::start(&lan, home.path(), &[], &[]).await;
    assert_eq!(mcp.err("list_voices", json!({})).await["structuredContent"]["error"]["code"], "unreachable");
}

/// Reads one JSON-RPC message from a streamable HTTP response (JSON or Server-Sent Events).
async fn http_message(res: reqwest::Response) -> Value {
    let is_sse = res.headers()["content-type"].to_str().unwrap().starts_with("text/event-stream");
    let mut stream = res;
    let mut buf = String::new();
    loop {
        if !is_sse {
            buf.push_str(&stream.text().await.unwrap());
            return serde_json::from_str(&buf).unwrap();
        }
        while let Some(end) = buf.find("\n\n") {
            let block: String = buf.drain(..end + 2).collect();
            let data: Vec<&str> = block.lines().filter_map(|l| l.strip_prefix("data:")).map(str::trim_start).collect();
            if let Ok(msg) = serde_json::from_str::<Value>(&data.join("\n"))
                && msg.get("id").is_some()
            {
                return msg;
            }
        }
        let chunk = tokio::time::timeout(WAIT, stream.chunk()).await.unwrap().unwrap().expect("stream ended");
        buf.push_str(&String::from_utf8_lossy(&chunk));
    }
}

#[tokio::test]
async fn streamable_http() {
    let api = api(None).await;
    let home = tempfile::tempdir().unwrap();
    let mut child = command(&api.url, home.path(), &["--http", "127.0.0.1:0"], &[]).spawn().unwrap();
    let mut stderr = BufReader::new(child.stderr.take().unwrap()).lines();
    let endpoint = tokio::time::timeout(WAIT, async {
        while let Some(line) = stderr.next_line().await.unwrap() {
            eprintln!("[mcp] {line}");
            if let Some(url) = line.split("MCP over HTTP at ").nth(1) {
                return url.trim().to_string();
            }
        }
        panic!("mimvox-mcp ended before it listened");
    })
    .await
    .unwrap();
    assert!(endpoint.starts_with("http://127.0.0.1:") && endpoint.ends_with("/mcp"), "{endpoint}");

    let client = reqwest::Client::new();
    let post = |body: Value, session: Option<&str>| {
        let mut req = client
            .post(&endpoint)
            .header("accept", "application/json, text/event-stream")
            .header("content-type", "application/json")
            .body(body.to_string());
        if let Some(s) = session {
            req = req.header("mcp-session-id", s).header("mcp-protocol-version", "2025-06-18");
        }
        req.send()
    };
    let init = json!({ "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": { "name": "mimvox-test", "version": "0" } } });
    let res = post(init, None).await.unwrap();
    assert_eq!(res.status(), 200);
    let session = res.headers().get("mcp-session-id").map(|v| v.to_str().unwrap().to_string());
    let msg = http_message(res).await;
    assert_server_info(&msg["result"]["serverInfo"]);
    let s = session.as_deref();
    let res = post(json!({ "jsonrpc": "2.0", "method": "notifications/initialized" }), s).await.unwrap();
    assert!(res.status().is_success(), "{}", res.status());

    let msg = http_message(post(json!({ "jsonrpc": "2.0", "id": 2, "method": "tools/list" }), s).await.unwrap()).await;
    assert_eq!(msg["result"]["tools"].as_array().unwrap().len(), TOOLS.len(), "{msg}");
    let call = json!({ "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": { "name": "list_voices", "arguments": {} } });
    let msg = http_message(post(call, s).await.unwrap()).await;
    assert_eq!(msg["result"]["structuredContent"]["voices"][0]["id"], "fake-voice", "{msg}");

    let (ok, _, err) = {
        let out = command(&api.url, home.path(), &["--http", "0.0.0.0:0"], &[]).output().await.unwrap();
        (out.status.success(), out.stdout, String::from_utf8_lossy(&out.stderr).to_string())
    };
    assert!(!ok && err.contains("--http-allow-remote"), "{err}");
}

#[tokio::test]
async fn dialogue_combined_and_per_speaker_tracks() {
    let api = api(None).await;
    let mut mcp = Mcp::start(&api.url, &api.data, &[], &[]).await;

    let tmp = tempfile::tempdir().unwrap();
    let clip = tmp.path().join("second.wav");
    write_wav(&clip, 1.0);
    let created = mcp.ok("create_voice", json!({ "name": "Second voice", "paths": [clip] })).await;
    let second_id = created["voice"]["id"].as_str().unwrap().to_string();

    // Missing `voice` (e.g. an assistant passing `voice_id` instead) must be refused.
    let bad = mcp
        .request(
            "tools/call",
            json!({
                "name": "dialogue",
                "arguments": { "lines": [{ "voice_id": "fake-voice", "text": "Wrong field." }] }
            }),
        )
        .await;
    assert!(bad.get("error").is_some() || bad["result"]["isError"] == true, "{bad}");
    assert_eq!(
        code(&mcp.err("dialogue", json!({ "lines": [{ "voice": " ", "text": "Blank voice." }] })).await),
        "bad_request"
    );

    let combined = mcp
        .call(
            "dialogue",
            json!({
                "lines": [
                    { "voice": "FAKE VOICE", "text": "Hello." },
                    { "voice": second_id, "text": "World.", "pause_ms": 500 }
                ],
                "gap_ms": 200
            }),
        )
        .await;
    assert_eq!(combined["isError"], false, "{combined}");
    assert_eq!(
        sent(&api.data, "tts.dialogue"),
        json!({
            "lines": [
                { "voice_id": "fake-voice", "text": "Hello." },
                { "voice_id": second_id, "text": "World.", "pause_ms": 500.0 }
            ],
            "gap_ms": 200.0
        })
    );
    let sc = &combined["structuredContent"];
    assert_eq!(sc["tracks_mode"], "combined");
    assert_eq!(
        sc["speakers"].as_array().unwrap().iter().map(|s| s["voice_id"].as_str().unwrap()).collect::<Vec<_>>(),
        ["fake-voice", second_id.as_str()]
    );
    assert!(combined["content"].as_array().unwrap().iter().any(|c| c["type"] == "audio"));

    let folder = mcp
        .ok(
            "dialogue",
            json!({
                "lines": [
                    { "voice": "fake-voice", "text": "Line one." },
                    { "voice": "second voice", "text": "Line two." }
                ],
                "tracks": "folder",
                "include_audio": false
            }),
        )
        .await;
    assert_eq!(
        sent(&api.data, "tts.dialogue"),
        json!({
            "lines": [
                { "voice_id": "fake-voice", "text": "Line one." },
                { "voice_id": second_id, "text": "Line two." }
            ],
            "tracks": "folder"
        })
    );
    assert_eq!(folder["tracks_mode"], "folder");
    assert!(folder["folder"].as_str().is_some_and(|p| Path::new(p).is_dir()));
    assert_eq!(folder["tracks"].as_array().unwrap().len(), 2);
    assert!(folder["tracks"][0]["uri"].as_str().unwrap().starts_with("mimvox://file/"));

    let multi = mcp
        .ok(
            "dialogue",
            json!({
                "lines": [
                    { "voice": "fake-voice", "text": "Channel one." },
                    { "voice": second_id, "text": "Channel two." }
                ],
                "tracks": "multichannel",
                "include_audio": false
            }),
        )
        .await;
    assert_eq!(
        sent(&api.data, "tts.dialogue"),
        json!({
            "lines": [
                { "voice_id": "fake-voice", "text": "Channel one." },
                { "voice_id": second_id, "text": "Channel two." }
            ],
            "tracks": "multichannel"
        })
    );
    assert_eq!(multi["tracks_mode"], "multichannel");
    assert_eq!(multi["tracks"][0]["channel"], 1);
    assert_eq!(multi["tracks"][1]["channel"], 2);
}
