"""ZONOS3-Small: Zyphra's server as the worker's child, stood in for by a small one of the same interface."""

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from mimvox_engine import backends, licensing, server, tts, workerproc
from mimvox_engine.backends import SynthParams, clone, needs
from mimvox_engine.dataset import media_ref, reference
from mimvox_engine.redub import handlers
from mimvox_engine.registry import EngineError
from mimvox_engine.timing import TIMING, Timing
from mimvox_engine.workerproc import WorkerClient, WorkerError
from test_speech_models import install

SMALL = clone.ZONOS_SMALL
H100 = needs.Card("NVIDIA H100 PCIe", 79.6, "9.0")
WORKER = Path(clone.__file__).with_name("zonos_small_worker.py")
posix = pytest.mark.skipif(sys.platform == "win32", reason="the model runs on Linux only")

SERVE = """
import argparse, base64, io, json, os, sys, threading, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ap = argparse.ArgumentParser()
for name in ("artifact", "precision", "host", "port", "max-streams", "voices-dir", "kv-pages"):
    ap.add_argument(f"--{name}", required=True)
args = ap.parse_args()
root = Path(args.artifact)
(root / "started.json").write_text(json.dumps({**vars(args), "pid": os.getpid()}))
if (root / "fails").exists():
    sys.exit((root / "fails").read_text())
moves = root / "port_is_taken"
if moves.exists():
    moves.unlink()
    sys.exit("[Errno 98] error while attempting to bind on address: address already in use")
KEY, lock = "Bearer " + os.environ["ZONOS3_API_KEYS"], threading.Condition()
at_work = most = 0
stuck = False
given = json.loads((root / "takes.json").read_text()) if (root / "takes.json").exists() else {}


def sound(said):
    # the seconds takes.json has for this text, one number a take, or as long as its letters need
    letters = sum(map(str.isalnum, said))
    with lock:
        seconds = given[said].pop(0) if given.get(said) else 0.1 if letters < 20 else 0.075 * letters
    if said == "quiet" or letters >= 20:
        return b"\\0\\4\\0\\xfc" * round(seconds * (44100 if said == "quiet" else 22050))
    return b"\\1\\0" * round(seconds * 44100)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body, kind="application/json", ended="stop"):
        self.send_response(status)
        self.send_header("x-finish-reason", ended)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        ok = {"status": "ok", "build": os.environ["ZONOS3_BUILD"]}
        self.answer(503 if stuck else 200, json.dumps({"status": "failed"} if stuck else ok).encode())

    def do_POST(self):
        global at_work, most, stuck
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        said = body["input"]
        with lock, (root / "asked.jsonl").open("a") as f:
            f.write(json.dumps({**body, "ref_audio": len(base64.b64decode(body["ref_audio"])),
                                "allowed": self.headers["Authorization"] == KEY}) + "\\n")
        if said == "crash":
            os._exit(3)
        if said == "refuse":
            return self.answer(400, json.dumps({"error": {"message": "the reference is too short"}}).encode())
        if said == "full":
            return self.answer(500, json.dumps({"error": {"message": "CUDA out of memory. Tried"}}).encode())
        if said.startswith("stall") and not (root / "stalled").exists():
            (root / "stalled").touch()
            stuck = True
        if stuck:
            time.sleep(60)
        with lock:
            at_work += 1
            most = max(most, at_work)
            lock.notify_all()
            if said.startswith("together"):
                lock.wait_for(lambda: most == int(args.max_streams), 30)
        time.sleep(30 if said == "long" else 0.4)
        with lock:
            at_work -= 1
            (root / "most").write_text(str(most))
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 2, 44100, 0, "NONE", ""))
            wav.writeframes(sound(said))
        self.answer(200, out.getvalue(), "audio/wav", "length" if said == "on and on" else "stop")


ThreadingHTTPServer((args.host, int(args.port)), Handler).serve_forever()
"""


class Model:
    def __init__(self, root):
        self.root = root
        self.weights = root / "model" / "zonos3"
        self.weights.mkdir(parents=True)
        for precision in ("q8", "nvfp4"):
            (self.weights / f"lm_experts_{precision}.safetensors").write_bytes(b"x")
        code = root / "code" / "zonos3"
        code.mkdir(parents=True)
        (code / "__init__.py").write_text("")
        (code / "serve.py").write_text(SERVE)
        with wave.open(str(root / "ref.wav"), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(b"\1\0" * 24000)

    def argv(self, card_gb=79.6):
        dirs = ["--model-dir", str(self.root / "model"), "--code-dir", str(self.root / "code")]
        return [sys.executable, "-I", str(WORKER), *dirs, "--card-gb", str(card_gb), "--health-s", "0.3"]

    def client(self, card_gb=79.6):
        return WorkerClient("zonos_small", self.argv(card_gb), dict(os.environ), start_timeout=60.0, at_once=16)

    def block(self, text, **more):
        out = str(self.root / f"{text[:20]}.wav")
        return {"text": text, "lang": "en", "ref": str(self.root / "ref.wav"), "out": out, **more}

    def started(self):
        return json.loads((self.weights / "started.json").read_text())

    def asked(self):
        return [json.loads(line) for line in (self.weights / "asked.jsonl").read_text().splitlines()]

    def serves(self):
        with contextlib.suppress(ProcessLookupError):
            os.kill(self.started()["pid"], 0)
            return True
        return False

    def ended(self):
        until = time.monotonic() + 10
        while self.serves() and time.monotonic() < until:
            time.sleep(0.05)
        return not self.serves()


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(workerproc, "_CLIENTS", [])
    return Model(tmp_path)


def run(model, body, **kwargs):
    async def main():
        client = model.client(**kwargs)
        try:
            return await asyncio.wait_for(body(client), 60)
        finally:
            await client.close()

    return asyncio.run(main())


@posix
def test_blocks_are_made_together_by_a_server_that_ends_with_the_worker(model):
    async def body(client):
        await client.call("load")
        return await asyncio.gather(*(client.call("synth", model.block(f"together {i}")) for i in range(16)))

    made = run(model, body)
    assert [m["out"] for m in made] == [str(model.root / f"together {i}.wav") for i in range(16)]
    assert all((m["sr"], m["duration_s"]) == (44100, 0.1) and Path(m["out"]).is_file() for m in made)
    assert int((model.weights / "most").read_text()) == 16
    started = model.started()
    assert (started["precision"], started["host"], started["max_streams"]) == ("q8", "127.0.0.1", "16")
    assert started["kv_pages"] == "512"
    assert started["voices_dir"].startswith(str(model.root / "model"))
    assert model.ended()


STORY = [
    "Martha read it three times.",
    "Then she folded the paper, put it in her coat and looked at the great lamp.",
    "The glass was dusty, but nothing seemed to be broken.",
]


@posix
def test_of_sixteen_blocks_only_the_one_that_lost_a_sentence_is_made_again(model):
    lost = " ".join(["together", *STORY])
    (model.weights / "takes.json").write_text(json.dumps({lost: [5.94, 9.2]}))
    texts = [f"together {i}" for i in range(15)] + [lost]

    async def body(client):
        await client.call("load")
        return await asyncio.gather(*(client.call("synth", model.block(text)) for text in texts))

    *others, made = run(model, body)
    asked = [a["input"] for a in model.asked()]
    assert (len(asked), len(set(asked)), asked.count(lost)) == (17, 16, 2)
    assert made["duration_s"] == 9.2 and "unsaid" not in made and "again_s" not in made
    with wave.open(made["out"]) as wav:
        assert wav.getnframes() == round(9.2 * 44100)
    assert int((model.weights / "most").read_text()) == 16 and not any("unsaid" in m for m in others)


@posix
@pytest.mark.parametrize("helps", [True, False])
def test_after_a_second_short_take_every_sentence_is_read_by_itself(model, helps):
    text = " ".join(STORY)
    short = {} if helps else {sentence: [1.0] for sentence in STORY}
    (model.weights / "takes.json").write_text(json.dumps({text: [5.9, 5.8], **short}))
    made = run(model, lambda client: client.call("synth", model.block(text)))
    assert [a["input"] for a in model.asked()] == [text, text, *STORY]
    letters = sum(map(str.isalnum, text))
    assert made["duration_s"] == (pytest.approx(0.075 * letters + 0.4, abs=0.05) if helps else 5.9)
    assert made.get("unsaid") is (None if helps else True)


@posix
@pytest.mark.parametrize("end", [None, 3.0])
def test_the_recording_says_how_fast_the_voice_is(model, end):
    text, seconds = STORY[1], 2.9
    (model.weights / "takes.json").write_text(json.dumps({text: [seconds]}))
    with wave.open(str(model.root / "ref.wav"), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(b"\1\0" * 24000 * (3 if end is None else 9))
    clip = {"ref_text": text, **({} if end is None else {"start": 0.0, "end": end})}
    made = run(model, lambda client: client.call("synth", model.block(text, **clip)))
    assert len(model.asked()) == 1 and "unsaid" not in made


@posix
def test_a_quiet_take_comes_out_as_loud_as_the_others(model):
    made = run(model, lambda client: client.call("synth", model.block("quiet")))
    with wave.open(made["out"]) as wav:
        params, said = wav.getparams(), np.frombuffer(wav.readframes(wav.getnframes()), "<i2") / 32768
    assert (params.nchannels, params.sampwidth, params.framerate, params.nframes) == (1, 2, 44100, 8820)
    assert abs(np.sqrt((said**2).mean()) - 0.1) < 0.01


@posix
def test_what_the_server_is_asked(model):
    async def body(client):
        await client.call("synth", model.block("Say [pause:9] <laugh> ［笑］ 【笑】 5 words.", expressiveness=0.8))

    run(model, body)
    (asked,) = model.asked()
    assert asked.pop("ref_audio") == (model.root / "ref.wav").stat().st_size
    assert asked == {
        "input": "Say (pause:nine) (laugh) (笑) (笑) five words.",
        "response_format": "wav",
        "stream": False,
        "temperature": 0.75,
        "allowed": True,
    }


@posix
@pytest.mark.parametrize(("card_gb", "there", "taken"), [(47.5, "both", "nvfp4"), (79.6, "nvfp4", "nvfp4")])
def test_the_weights_that_fit_the_card(model, card_gb, there, taken):
    if there == "nvfp4":
        (model.weights / "lm_experts_q8.safetensors").unlink()
    run(model, lambda client: client.call("load"), card_gb=card_gb)
    assert model.started()["precision"] == taken


@posix
def test_weights_too_large_for_the_card_are_not_loaded(model):
    (model.weights / "lm_experts_nvfp4.safetensors").unlink()
    with pytest.raises(WorkerError) as e:
        run(model, lambda client: client.call("load"), card_gb=47.5)
    assert e.value.code == "not_ready" and not (model.weights / "started.json").exists()


@posix
@pytest.mark.parametrize(
    ("said", "code", "reason"),
    [
        ("EngineError: not enough device memory for this configuration:", "no_vram", "no_vram"),
        ("RuntimeError: No CUDA GPUs are available", "not_ready", "gpu_unavailable"),
        ("ValueError: something else", "internal", None),
    ],
)
def test_why_the_server_did_not_start(model, said, code, reason):
    (model.weights / "fails").write_text(said)
    with pytest.raises(WorkerError) as e:
        run(model, lambda client: client.call("load", retry=False))
    assert (e.value.code, e.value.reason) == (code, reason)
    assert code != "internal" or said in e.value.english


@posix
@pytest.mark.parametrize("before", ["nothing", "a crash"])
def test_every_block_that_waited_says_why_the_server_did_not_start(model, before):
    async def body(client):
        if before == "a crash":
            await client.call("load")
        (model.weights / "fails").write_text("RuntimeError: No CUDA GPUs are available")
        texts = [*(["crash"] if before == "a crash" else []), *(f"Line {i}." for i in range(15))]
        blocks = (client.call("synth", model.block(text)) for text in texts)
        return await asyncio.gather(*blocks, return_exceptions=True)

    failed = run(model, body)
    assert len(failed) >= 15
    assert {(type(e), e.code, e.reason) for e in failed} == {(WorkerError, "not_ready", "gpu_unavailable")}


@posix
def test_a_refused_block_leaves_the_others_alone(model):
    async def body(client):
        blocks = (client.call("synth", model.block(text)) for text in ("refuse", "Fine."))
        return await asyncio.gather(*blocks, return_exceptions=True)

    refused, made = run(model, body)
    assert (refused.code, refused.english) == ("bad_request", "the reference is too short")
    assert made["sr"] == 44100


@posix
def test_a_canceled_block_ends_at_once_and_the_others_go_on(model):
    async def body(client):
        await client.call("load")
        long = asyncio.ensure_future(client.call("synth", model.block("long")))
        fine = asyncio.ensure_future(client.call("synth", model.block("Fine.")))
        await asyncio.sleep(0.2)
        long.cancel()
        began = time.monotonic()
        assert client.busy() and await client.settled(10)
        return time.monotonic() - began, (await fine)["sr"], client.busy(), client.alive()

    took, sr, busy, alive = run(model, body)
    assert took < 5 and (sr, busy, alive) == (44100, False, True)


@posix
def test_a_server_that_dies_is_started_again_for_the_blocks_it_was_at(model):
    async def body(client):
        await client.call("load")
        first = client.pid
        crash = client.call("synth", model.block("crash"), retry=False)
        made = await asyncio.gather(crash, client.call("synth", model.block("Fine.")), return_exceptions=True)
        return first != client.pid, made

    again, (crashed, made) = run(model, body)
    assert again and isinstance(crashed, workerproc.WorkerDied) and made["sr"] == 44100
    assert [a["input"] for a in model.asked()].count("Fine.") >= 1


@posix
def test_blocks_at_a_server_that_stalls_are_made_by_a_new_one(model):
    async def body(client):
        await client.call("load")
        first, began = client.pid, time.monotonic()
        texts = ["stall", *(f"Line {i}." for i in range(5))]
        made = await asyncio.gather(*(client.call("synth", model.block(text)) for text in texts))
        return first != client.pid, made, time.monotonic() - began

    again, made, took = run(model, body)
    assert again and len(made) == 6 and all(m["sr"] == 44100 for m in made) and took < 30


@posix
def test_a_block_longer_than_the_checks_is_left_alone(model):
    async def body(client):
        await client.call("load")
        long = asyncio.ensure_future(client.call("synth", model.block("long")))
        await asyncio.sleep(2)
        still = not long.done() and client.alive() and model.serves()
        long.cancel()
        return still

    assert run(model, body)


@posix
def test_a_port_taken_during_the_load_is_changed_once(model):
    (model.weights / "port_is_taken").touch()
    assert run(model, lambda client: client.call("load"))["device"] == "cuda"


@posix
def test_speech_that_ran_to_its_longest_length_is_made_once_more(model):
    made = run(model, lambda client: client.call("synth", model.block("on and on")))
    assert made["sr"] == 44100 and [a["input"] for a in model.asked()] == ["on and on"] * 2
    assert 0.4 <= made["again_s"] <= made["gen_s"] - 0.4


def test_the_blocks_at_the_model_are_counted(small, computer, tmp_path, monkeypatch):
    computer(H100)

    async def call(op, params, **limits):
        await asyncio.sleep(0.12)
        long = {"again_s": 2.0} if op == "synth" and params["out"].name == "3.wav" else {}
        return {"out": params.get("out"), "gen_s": 5.0, **long}

    async def prompt(*_):
        return {"ref": "r.wav"}

    monkeypatch.setattr(SMALL, "_call", call)
    monkeypatch.setattr(SMALL, "_prompt", prompt)

    async def body():
        TIMING.set(timing := Timing())
        blocks = (SMALL.synthesize("Hi.", "en", "r.wav", SynthParams(tmp_path / f"{i}.wav")) for i in range(17))
        await asyncio.gather(*blocks)
        return timing.told()

    told = asyncio.run(body())
    model = told["model"]
    assert (model["requests"], model["at_once"], model["request_s"]) == (18, 16, 85.0) and model["ready_s"] >= 0.1
    assert told["again"]["too_long"] == {"times": 1, "needed": 1, "seconds": 2.0}


@posix
def test_a_card_that_fills_up_while_speaking_is_said_to_be_full(model):
    with pytest.raises(WorkerError) as e:
        run(model, lambda client: client.call("synth", model.block("full"), retry=False))
    assert (e.value.code, e.value.reason) == ("no_vram", "no_vram")


@posix
@pytest.mark.parametrize("sign", [signal.SIGKILL if sys.platform != "win32" else 9, signal.SIGTERM])
def test_the_server_ends_when_the_worker_is_killed(model, sign):
    worker = subprocess.Popen(model.argv(), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        worker.stdin.write(b'{"id": 1, "op": "load"}\n')
        worker.stdin.flush()
        assert b'"ready"' in worker.stdout.readline() and b'"ok": true' in worker.stdout.readline()
        assert model.serves()
    finally:
        worker.send_signal(sign)
        worker.wait()
    assert model.ended()


@posix
def test_any_other_request_waits_for_the_blocks_and_works_alone(model):
    async def body(client):
        await client.call("load")
        fine = asyncio.ensure_future(client.call("synth", model.block("Fine.")))
        await asyncio.sleep(0)
        await client.call("release")
        return fine.done(), model.serves()

    assert run(model, body) == (True, False)


# The rule for the computer.


@pytest.fixture
def computer(monkeypatch):
    def is_(card, system="linux", machine="x86_64"):
        monkeypatch.setattr(needs.sys, "platform", system)
        monkeypatch.setattr(needs.platform, "machine", lambda: machine)
        monkeypatch.setattr(needs, "_first_card", lambda: card)
        monkeypatch.setattr(needs, "_FOUND", [None])
        needs.look()

    return is_


@pytest.mark.parametrize(
    ("card", "system", "machine", "met"),
    [
        (H100, "linux", "x86_64", True),
        (H100._replace(gb=40.0), "linux", "x86_64", True),
        (H100._replace(gb=24.0), "linux", "x86_64", False),
        (needs.Card("NVIDIA RTX PRO 6000", 95.6, "12.0"), "linux", "x86_64", False),
        (needs.Card("NVIDIA A100", 80.0, "8.0"), "linux", "x86_64", False),
        (H100, "win32", "AMD64", False),
        (H100, "linux", "aarch64", False),
        (None, "linux", "x86_64", False),
        (None, "darwin", "arm64", False),
    ],
)
def test_the_computers_it_runs_on(computer, card, system, machine, met):
    computer(card, system, machine)
    assert SMALL.needs.met() is met


def test_the_card_as_nvidia_smi_says_it(monkeypatch):
    said = "NVIDIA H100, 80GB HBM3, 81559, 9.0\nNVIDIA T4, 15360, 7.5\n"
    monkeypatch.setattr(needs.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, said))
    name, gb, capability = needs.look()
    assert (name, round(gb, 1), capability) == ("NVIDIA H100, 80GB HBM3", 79.6, "9.0")
    monkeypatch.setattr(needs, "_FOUND", [None])


@pytest.fixture
def small(tmp_path, monkeypatch):
    """Installed on a computer whose worker always says that the card is full."""
    asked = []

    class Client:
        async def call(self, op, params, **limits):
            asked.append((op, limits))
            raise WorkerError("no_vram", "no room")

        def alive(self):
            return True

        def busy(self):
            return False

    for name in ("_client", "_loaded", "_status", "_runtime", "_cpu"):
        monkeypatch.setattr(SMALL, name, getattr(SMALL, name))
    monkeypatch.setattr(SMALL, "_ensure_client", Client)
    monkeypatch.setattr(SMALL, "_loading", asyncio.Lock())  # a lock waited for stays with that test's loop
    runtime = install(tmp_path, "zonos_small")
    asyncio.run(SMALL.load(runtime))
    return asked


def speak(tmp_path):
    return asyncio.run(SMALL.synthesize("Hi.", "en", str(tmp_path / "r.wav"), SynthParams(tmp_path / "o.wav")))


@pytest.mark.parametrize(("gpu_only", "reason"), [("", None), ("1", "gpu_unavailable")])
def test_a_computer_that_cannot_run_it_is_told_what_it_needs(small, computer, tmp_path, monkeypatch, gpu_only, reason):
    monkeypatch.setenv("MIMVOX_GPU_ONLY", gpu_only)
    computer(needs.Card("NVIDIA GeForce RTX 4070", 12.0, "8.9"))
    with pytest.raises(EngineError) as e:
        speak(tmp_path)
    assert (e.value.code, e.value.reason, small) == ("not_ready", reason, [])
    assert "H100" in e.value.message and "40 GB" in e.value.message and "Linux" in e.value.message


def test_it_never_moves_to_the_processor(small, computer, tmp_path, monkeypatch):
    computer(H100)
    monkeypatch.setattr(SMALL, "_runtime", {**SMALL._runtime, "device": {"backend": "cpu"}})
    with pytest.raises(EngineError) as e:
        speak(tmp_path)
    assert e.value.code == "no_memory" and [op for op, _ in small] == ["load"]
    assert small[0][1]["timeout"] == 1800.0 and SMALL._limits()["timeout"] == 1800.0
    assert SMALL._device() == "cuda" and not SMALL.on_cpu()


def test_blocks_asked_for_together_load_it_once(small, computer, tmp_path, monkeypatch):
    computer(H100)
    calls = []

    async def call(op, params, **limits):
        calls.append(op)
        await asyncio.sleep(0)
        return {"out": params.get("out")}

    async def prompt(*_):
        return {"ref": "r.wav"}

    monkeypatch.setattr(SMALL, "_call", call)
    monkeypatch.setattr(SMALL, "_prompt", prompt)

    async def body():
        blocks = (SMALL.synthesize("Hi.", "en", "r.wav", SynthParams(tmp_path / f"{i}.wav")) for i in range(4))
        await asyncio.gather(*blocks)

    asyncio.run(body())
    assert calls == ["load"] + ["synth"] * 4


# What the app is told.


def test_auto_never_takes_a_model_mimvox_has_not_measured(monkeypatch):
    monkeypatch.setattr(backends, "_BACKENDS", [clone.ZONOS, SMALL])
    monkeypatch.setattr(clone.WorkerBackend, "available", lambda self: True)
    monkeypatch.setattr(clone.ZONOS, "ran_short", True)
    assert backends.for_language("en") is clone.ZONOS
    assert backends.for_language("sw") is None
    (mini, small) = server._describe_models([clone.ZONOS, SMALL])
    assert mini["auto"] == sorted(clone.ZONOS.languages) and small["auto"] == []
    assert (small["quality"], small["speed"], small["marks"]) == ({}, 0.0, ["slow", "fast"])


@pytest.mark.parametrize(("there", "lang"), [(("zonos_small",), "en"), (("zonos", "zonos_small"), "sw")])
def test_a_language_only_this_model_speaks_is_spoken_when_it_is_named(tmp_path, monkeypatch, computer, there, lang):
    computer(H100)
    models, runtime = [backends.by_name(name) for name in there], install(tmp_path, *there)
    monkeypatch.setattr(backends, "_BACKENDS", models)
    for model in models:
        monkeypatch.setattr(model, "_status", "missing")
        monkeypatch.setattr(model, "_runtime", {})
        model.probe(runtime)

    def voice(model):
        made = object.__new__(handlers._Voice)
        made.model = model
        return made

    assert handlers.target_language(lang, "target_language") == lang
    assert handlers._speak_language({"language": lang}, []) == lang
    assert reference._speech_language(lang) == lang and media_ref._speakable(lang)
    assert voice("zonos_small").backend(lang) is SMALL
    assert tts.speech_language({"language": lang, "model": "zonos_small"}) == (lang, SMALL)
    for auto in (lambda: voice("auto").backend(lang), lambda: tts.speech_language({"language": lang})):
        with pytest.raises(EngineError) as e:
            auto()
        assert e.value.code == "bad_request" and "Auto does not choose ZONOS3-Small" in e.value.message
    with pytest.raises(EngineError):
        handlers.target_language("xx", "target_language")


def test_hello_lists_the_models_that_are_not_installed(tmp_path, computer):
    computer(H100)
    missing = {m["id"]: m for m in server._missing_models(["voxcpm", "omnivoice"])}
    assert list(missing) == ["chatterbox", "zonos", "dots", "qwen", "zonos_small"]
    small = missing["zonos_small"]
    assert len(small.pop("languages")) == 70
    assert small == {
        "id": "zonos_small",
        "name": "ZONOS3-Small",
        "styles": [],
        "copies_accent": True,
        "quality": {},
        "needs": {"os": "linux", "card_gb": 40, "disk_gb": 72},
        "fits": True,
    }
    mini = missing["zonos"]
    assert (mini["needs"], mini["fits"], mini["copies_accent"]) == (None, True, False)
    assert mini["styles"] == ["whisper", "shout", "sad", "happy", "angry"]
    assert mini["quality"]["uk"] == "good"
    computer(None)
    assert [m["id"] for m in server._missing_models([]) if not m["fits"]] == ["zonos_small"]


def test_its_license_allows_commercial_use():
    assert "zonos_small" not in licensing.BLOCKED
