"""ZONOS3-Small worker (weights and code Apache-2.0, Zyphra): starts Zyphra's own server as its child, on this computer
only, and hands it up to 16 blocks of speech at once. Mimvox has not tested the model.

    python -I zonos_small_worker.py --model-dir <data>/runtime/models/zonos_small --card-gb 79.6

Ops (wire format: ``worker_kit.py``): load, synth, release and status as in ``clone_worker.py``.
"""

import argparse
import base64
import collections
import contextlib
import http.client
import importlib.util
import io
import json
import os
import runpy
import secrets
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).absolute().parent
NAME = "zonos_small"
AT_ONCE = 16
# 3 MiB each. With 1024 the server takes 73 GiB by its own plan, and four conversions did not fit beside it on an H100.
# 32 for each block hold 4096 rows: 1800 of the longest reference (240 s), the text, 75 + 4.5 a character of speech.
KV_PAGES = 512
Q8_CARD_GB = 73.0  # Zyphra's figures: the 8-bit weights take 73 GiB of the card, the 4-bit ones 40
LOOK_S = 0.25
AS_WORDS = str.maketrans("[]<>［］【】", "()" * 4)  # the server takes what stands in these for directions


def load_by_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def serve(code_dir, argv):
    """The child: Zyphra's server, which ends with the worker however the worker ends."""
    if sys.platform.startswith("linux"):
        import ctypes

        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    lifeline = os.dup(0)

    def end_with_the_worker():
        while os.read(lifeline, 4096):
            pass
        os.killpg(0, signal.SIGKILL)

    threading.Thread(target=end_with_the_worker, daemon=True).start()
    if code_dir:
        sys.path.insert(0, code_dir)
    sys.argv = ["zonos3.serve", *argv]
    runpy.run_module("zonos3.serve", run_name="__main__", alter_sys=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, kit, args, log):
        self.kit, self.args, self.log = kit, args, log
        self.key = secrets.token_urlsafe(24)
        self.build = secrets.token_hex(8)  # /health says it, so no other program on the port is taken for the server
        self.port = 0
        self.moved = False
        self.failed = None, None  # the last child that did not start, and why: every block that waited for it says so
        self.child = None
        self.ready = False
        self.lock = threading.Lock()
        self.said = collections.deque(maxlen=60)

    def precision(self):
        weights = Path(self.args.model_dir) / "zonos3"
        there = [p for p in ("q8", "nvfp4") if (weights / f"lm_experts_{p}.safetensors").is_file()]
        fits = [p for p in there if p != "q8" or self.args.card_gb >= Q8_CARD_GB]
        if not fits:
            raise self.kit.OpError(
                "not_ready",
                "The installed ZONOS3-Small weights do not fit this graphics card. Install the model again.",
            )
        return fits[0]

    def start(self):
        model = Path(self.args.model_dir)
        precision, self.port = self.precision(), free_port()
        cache = model / "cache"
        env = {"QUACK_CACHE_DIR": str(cache / "kernels"), "XDG_CACHE_HOME": str(cache), **os.environ}
        # nvidia-smi, which chose the card, and CUDA number several cards differently.
        env.update(ZONOS3_API_KEYS=self.key, ZONOS3_BUILD=self.build, CUDA_DEVICE_ORDER="PCI_BUS_ID")
        argv = [sys.executable, "-I", str(Path(__file__).absolute()), "--serve", self.args.code_dir or ""]
        argv += ["--artifact", str(model / "zonos3"), "--precision", precision, "--host", "127.0.0.1"]
        voices = Path(env["XDG_CACHE_HOME"]) / "zonos3" / "voices"  # the server makes it; the model may be read-only
        argv += ["--port", str(self.port), "--max-streams", str(AT_ONCE), "--voices-dir", str(voices)]
        argv += ["--kv-pages", str(KV_PAGES)]
        self.said.clear()
        self.ready = False
        self.child = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
        self.log(f"starting Zyphra's server with the {precision} weights (pid {self.child.pid})")
        threading.Thread(target=self._listen, args=(self.child,), daemon=True).start()

    def _listen(self, child):
        for raw in child.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            self.said.append(line)
            print(line, file=sys.stderr, flush=True)
        code = child.wait()
        if self.child is child and self.ready:
            self.log(f"Zyphra's server ended (code {code})")
            end_like(code)

    def ensure(self, check_cancel):
        with self.lock:
            if self.child is None:
                self.start()
        # Nothing but its address tells when the server is ready; it opens that once the model is loaded.
        while not self.ready:
            check_cancel()
            child = self.child
            if child is None or child.poll() is not None:
                self._moved_or_failed(child)
                continue
            if self.healthy():
                self.ready = True
            else:
                time.sleep(LOOK_S)

    def _moved_or_failed(self, child):
        """The server takes its port only once the model is loaded; another program may have it by then."""
        time.sleep(LOOK_S)  # its last lines may still be on their way
        with self.lock:
            if child is not None and self.child is child:
                self.child = None
                if not self.moved and "address already in use" in "\n".join(self.said).lower():
                    self.moved = True
                    self.start()
                    return
                self.failed = child, self._failure(child)
            elif self.child is not None and (child is None or self.failed[0] is not child):
                return
            raise self.failed[1] or self.kit.OpError("internal", "Zyphra's server was stopped")

    def _failure(self, child):
        if child.returncode == -signal.SIGKILL:
            end_like(child.returncode)
        said = "\n".join(self.said)
        if "not enough device memory" in said or self.kit.is_vram_error(RuntimeError(said)):
            return self.kit.OpError("no_vram", self.kit.NO_VRAM, reason="no_vram")
        if any(m in said for m in ("No CUDA GPUs", "CUDA_ERROR_NO_DEVICE", "CUDA driver initialization failed")):
            return self.kit.OpError(
                "not_ready", "The graphics card is not available for this work.", reason=self.kit.NO_CARD
            )
        if "No space left on device" in said:
            return self.kit.OpError("disk_full", "No space left on device", reason="disk_full")
        last = next((line for line in reversed(self.said) if line.strip()), "no message")
        return self.kit.OpError("internal", f"Zyphra's server did not start (code {child.returncode}): {last}")

    def healthy(self):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            with contextlib.closing(conn):
                conn.request("GET", "/health")
                response = conn.getresponse()
                return response.status == 200 and json.loads(response.read()).get("build") == self.build
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            return False

    def ask(self, body, check_cancel):
        """The answer: status, body and why the speech ended. Closing the connection is how the server learns of a
        cancelled block."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        with contextlib.closing(conn):
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"}
            conn.request("POST", "/v1/audio/speech", json.dumps(body), headers)
            bad, look_at = 0, time.monotonic() + self.args.health_s
            while not select.select([conn.sock], [], [], LOOK_S)[0]:
                check_cancel()
                if time.monotonic() < look_at:
                    continue
                bad = 0 if self.healthy() else bad + 1
                if bad == 2:
                    self.end("it stopped working")
                look_at = time.monotonic() + self.args.health_s
            response = conn.getresponse()
            return response.status, response.read(), response.getheader("x-finish-reason")

    def end(self, why):
        """The engine starts the worker again and gives it the blocks it was at."""
        self.log(f"ending Zyphra's server: {why}")
        self.stop()
        end_like(1)

    def stop(self):
        with self.lock:
            child, self.child, self.ready = self.child, None, False
            self.failed = None, None
        if child is not None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(child.pid, signal.SIGKILL)
            with contextlib.suppress(subprocess.TimeoutExpired):  # one stuck in the card's driver does not end
                child.wait(timeout=10)


def end_like(code):
    """The engine starts a worker that died again, and frees memory first when the system killed it for want of it."""
    if code == -signal.SIGKILL:
        os.kill(os.getpid(), signal.SIGKILL)
    os._exit(1)


def refusal(body):
    try:
        return str(json.loads(body)["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return body[:300].decode("utf-8", "replace")


def main():
    kit = load_by_path("mimvox_worker_kit", HERE.parent / "worker_kit.py")
    inp, out = kit.open_channels()
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--card-gb", type=float, default=0.0)
    ap.add_argument("--health-s", type=float, default=10.0, help="how often to ask whether the server still works")
    ap.add_argument("--code-dir", help="where the zonos3 package is, when it is not installed for this Python")
    ap.add_argument("--device", default="cuda", choices=["cuda"])
    args = ap.parse_args()
    text_norm = load_by_path("mimvox_omnivoice_text", HERE / "omnivoice_text.py")
    level = load_by_path("mimvox_even", HERE / "even.py")
    whole = load_by_path("mimvox_whole", HERE / "whole.py")
    takes = whole.Whole()

    def log(msg):
        print(f"[{NAME}] {msg}", file=sys.stderr, flush=True)

    server = Server(kit, args, log)

    def op_load(_req=None):
        t0 = time.time()
        server.ensure(worker.check_cancel)
        return {"load_s": round(time.time() - t0, 2), "device": "cuda"}

    def speech(body):
        """The WAV file, and the seconds that a second take took because the first ran to its longest length."""
        more_s = 0.0
        for last in (False, True):
            asked = time.time()
            try:
                status, answer, ended = server.ask(body, worker.check_cancel)
            except (OSError, http.client.HTTPException) as exc:
                log(f"the connection to Zyphra's server broke: {exc!r}")
                status, answer, ended = 0, b"", None
            if (status == 0 or status >= 500) and not server.healthy():
                server.end(f"status {status}: {refusal(answer)}")
            if status != 200:
                said = refusal(answer) or f"Zyphra's server answered {status}"
                if status >= 500 and kit.is_vram_error(RuntimeError(said)):
                    raise kit.OpError("no_vram", kit.NO_VRAM, reason="no_vram")
                raise kit.OpError("bad_request" if status in (400, 413) else "internal", said)
            if last:
                more_s = time.time() - asked
            if ended != "length":
                break
            log("the speech ran to its longest length" + ("; keeping it" if last else "; making it again"))
        return answer, more_s

    def known_clip(req):
        """What the recording of the voice says, and for how long: how fast the voice speaks."""
        text, start, end = req.get("ref_text"), req.get("start"), req.get("end")
        if not text:
            return None
        if start is not None and end is not None:
            return whole.Clip(text, float(end) - float(start))
        with contextlib.suppress(OSError, EOFError, wave.Error), wave.open(str(req["ref"])) as wav:
            return whole.Clip(text, wav.getnframes() / wav.getframerate())

    def op_synth(req):
        text, out_path, ref = req.get("text"), req.get("out"), req.get("ref")
        if not isinstance(text, str) or not text.strip() or not out_path or not ref:
            raise kit.OpError("bad_request", "synth needs 'text', 'ref' and 'out'")
        if not Path(ref).is_file():
            log(f"reference clip not found: {ref}")
            raise kit.OpError("not_found", "The recording of this voice is missing. Record or add it again.")
        op_load()
        lang = str(req.get("lang") or "en").lower()
        said = text_norm.normalize(text, lang, backend=NAME, auto_stress=req.get("auto_stress", True))
        t0 = time.time()
        body = {
            "ref_audio": base64.b64encode(Path(ref).read_bytes()).decode("ascii"),
            "response_format": "wav",
            "stream": False,
            "temperature": round(max(0.4, min(1.1, 0.75 * float(req.get("expressiveness") or 0.8) / 0.8)), 3),
        }
        made, again_s = 0, 0.0

        def say(piece):
            nonlocal made, again_s
            made += 1
            if made == 2:
                log("the speech is too short for its text; making it again")
            answer, more_s = speech({**body, "input": piece.translate(AS_WORDS)})
            again_s += more_s
            with wave.open(io.BytesIO(answer)) as wav:
                pcm = wav.readframes(wav.getnframes())
                return np.frombuffer(pcm, "<i2").astype(np.float32) / 32768, wav.getframerate()

        audio, sr, unsaid = takes.speak(say, said, lang, ref, known_clip(req))
        if not len(audio):
            raise kit.OpError("internal", "the model returned no audio")
        if unsaid:
            log("the speech is too short for its text, also after more takes")
        # Its takes start up to 5 dB apart, which is heard where they are joined.
        even = level.even(audio, sr, text)
        target = Path(out_path)
        target.absolute().parent.mkdir(parents=True, exist_ok=True)
        try:
            with wave.open(str(target), "wb") as wav:
                wav.setparams((1, 2, sr, 0, "NONE", ""))
                wav.writeframes((even * 32767).round().astype("<i2").tobytes())
        except OSError:
            with contextlib.suppress(OSError):
                target.unlink(missing_ok=True)
            raise
        return {
            "out": out_path,
            "sr": sr,
            "duration_s": round(len(even) / sr, 3),
            "gen_s": round(time.time() - t0, 3),
            **({"again_s": round(again_s, 3)} if again_s else {}),
            **({"unsaid": True} if unsaid else {}),
        }

    def op_release(_req=None):
        server.stop()
        return {}

    ops = {
        "load": op_load,
        "synth": op_synth,
        "release": op_release,
        "status": lambda _r: {"loaded": server.ready},
        "ping": lambda _r: {},
    }
    worker = kit.Worker(NAME, inp, out, ops, threads=AT_ONCE)
    worker.run()
    server.stop()
    os._exit(0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(sys.argv[2], sys.argv[3:])
    else:
        main()
