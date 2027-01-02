"""The check by words of the cloud (``words.py``)."""

import asyncio
import contextlib
import json
import os
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import test_book
from mimvox_engine import accent, book, config, results, speech, tts, watermark, words, workerproc, zsvc
from mimvox_engine import audio_util as au
from mimvox_engine.backends import TtsBackend, may_lack_words
from mimvox_engine.redub import render
from mimvox_engine.workerproc import WorkerClient, WorkerDied, WorkerError
from test_gpu_only import _said

SR = words.RATE
WORD_S = 0.1
TEXT = "The keeper climbed the stairs again and lit the great lamp. Nobody asked about the girl who waited below."
N = len(TEXT.split())


def write(path, n):
    sf.write(path, np.full(round(n * WORD_S * SR), 0.1, np.float32), SR)


class Model(TtsBackend):
    """Says the given numbers of words of its texts, one a take, and then all of them. ``short``: a take of which its
    worker finds that it is too short."""

    name = "omnivoice"

    def __init__(self, *says, short=(), error=None):
        self.says, self.short, self.error, self.asked = list(says), short, error, []

    def count_tokens(self, text):
        return max(1, len(text) // 4)

    async def synthesize(self, text, lang, ref, params):
        self.asked.append(text)
        if self.error is not None and len(self.asked) > 1:
            raise self.error
        said = self.says.pop(0) if self.says else len(text.split())
        write(params.out_path, said)
        if len(self.asked) - 1 in self.short:
            may_lack_words(text)
        return str(params.out_path)


class Whisper:
    """Hears how many words a take has. ``agrees`` False: written down without the text, it finds them all there."""

    def __init__(self, agrees=True, error=None, fails_at=1):
        self.agrees, self.error, self.fails_at = agrees, error, fails_at
        self.on_release, self.asked, self.words = [], [], []

    async def call(self, op, params, **limits):
        self.asked.append(op)
        assert limits["makes_room"] is False and limits["retry"] is False
        await asyncio.sleep(0)
        if self.error is not None and len(self.asked) >= self.fails_at:
            raise self.error
        said = round(np.count_nonzero(np.load(params["audio"])) / SR / WORD_S)
        if op == "check_words":
            self.words = params["words"]
            return {"scores": [-9.0 if i < said else 3.0 for i in range(len(self.words))]}
        return {"segments": [{"text": " ".join(self.words[:said] if self.agrees else self.words)}]}


class Worker:
    allow_cuda = True

    def __init__(self, client):
        self.client, self.released = client, 0

    async def release_gpu(self, keep_asr=False):
        self.released += 1


@pytest.fixture
def cloud(monkeypatch, tmp_path):
    """Starts a job in the cloud, whose Whisper is ``whisper``."""
    monkeypatch.setenv("MIMVOX_GPU_ONLY", "1")
    data = config.DataDir(tmp_path / "data")
    weights = data.root / "runtime" / "models" / speech.ASR_FILE
    weights.parent.mkdir(parents=True)
    weights.touch()

    def begin(client):
        worker = client if hasattr(client, "client") else Worker(client)
        monkeypatch.setattr(speech, "get", lambda *_: worker)
        words.CHECK.begin(SimpleNamespace(runtime={}, data_dir=data.root))
        return worker

    yield begin
    words.CHECK.end()


@pytest.fixture
def unmarked(monkeypatch):
    async def mark(_path):
        pass

    async def one_loudness(*_args):
        pass

    monkeypatch.setattr(watermark, "mark", mark)
    monkeypatch.setattr(tts, "one_loudness", one_loudness)


def speak(tmp_path, model, *texts, lang="en", client=None):
    """The end of the job, what stands beside its file, and the words that are heard in it."""
    ctx, segs = test_book.Ctx(), [tts.Segment(text, 0) for text in texts or [TEXT]]
    (tmp_path / "data" / "tmp").mkdir(parents=True, exist_ok=True)
    args = (ctx, "job", config.DataDir(tmp_path / "data"), model, lang, tmp_path / "ref.wav", segs, 0.8, "best")

    async def main():
        await tts._generate(*args, "", "", 0.0, None, 1.0, "wav", accent.Choice("own"))
        if client is not None:
            await client.close()

    asyncio.run(main())
    event, done = ctx.events[-1]
    assert event == "tts.done", done
    beside = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
    assert beside.get("unsaid") == done.get("unsaid")
    x, sr = sf.read(done["path"])
    assert not [*tmp_path.rglob("*_again*"), *tmp_path.rglob("*.npy")]
    return done, round(np.count_nonzero(np.abs(x) > 1e-3) / sr / WORD_S)


@pytest.mark.parametrize(
    ("says", "takes", "said", "named"),
    [
        ([], 1, N, False),
        ([N - 4], 2, N, False),
        ([N - 4, N - 6], 3, N, False),
        ([N - 4, N - 6, N - 2], 5, N, False),  # sentence by sentence, nothing is left out
        ([N - 4, N - 6, N - 2, 5, 3], 5, N - 2, True),  # the best of them all
    ],
)
def test_a_piece_that_lacks_words_is_made_again(cloud, unmarked, tmp_path, says, takes, said, named):
    cloud(Whisper())
    model = Model(*says)
    done, heard = speak(tmp_path, model)
    assert (len(model.asked), heard, done.get("unsaid")) == (takes, said, [TEXT] if named else None)
    assert " ".join(model.asked[3:]) in ("", TEXT)
    told = words.CHECK.told()
    assert (told["lacking"], told["named"], told["left_out"]) == (int(takes > 1), int(named), None)


def test_words_are_named_only_when_whisper_does_not_write_them_down_either(cloud, unmarked, tmp_path):
    client = Whisper(agrees=False)
    cloud(client)
    done, _ = speak(tmp_path, Model(*[2] * 5))
    assert "unsaid" not in done and client.asked.count("transcribe") == 1


@pytest.mark.parametrize(("short", "named"), [({0}, False), ({1}, True)])
def test_the_take_that_is_kept_tells_whether_it_is_too_short(cloud, unmarked, tmp_path, short, named):
    cloud(Whisper())
    done, _ = speak(tmp_path, Model(N - 4, short=short))
    assert ("unsaid" in done) is named


def test_a_users_computer_has_no_check(cloud, unmarked, monkeypatch, tmp_path):
    monkeypatch.delenv("MIMVOX_GPU_ONLY")
    client, model = Whisper(), Model(2)
    cloud(client)
    done, _ = speak(tmp_path, model)
    assert (len(model.asked), client.asked, "unsaid" in done, words.CHECK.told()) == (1, [], False, None)


FAULTS = [
    WorkerError("no_vram", "CUDA out of memory", reason="no_vram"),
    WorkerError("internal", "the speech worker timed out in check_words"),
    WorkerDied("the speech worker exited (code 1)"),
    WorkerDied("the speech worker exited (code -9)", memory=True),
    OSError("no space left on device"),
]


@pytest.mark.parametrize("fails_at", [1, 2, 5])
@pytest.mark.parametrize("error", FAULTS, ids=str)
def test_a_check_that_fails_never_fails_the_job(cloud, unmarked, caplog, tmp_path, error, fails_at):
    """At the first piece, at the take that is made again, and at the second look."""
    client = Whisper(error=error, fails_at=fails_at)
    worker, model = cloud(client), Model(*[3] * 5)
    done, heard = speak(tmp_path, model, TEXT, TEXT)
    assert (heard, "unsaid" in done) == (6 + N if fails_at == 5 else 6, False)  # of two sentences, 3 words each
    assert len(client.asked) == fails_at and worker.released == 1, "it was asked again"
    assert words.CHECK.told()["left_out"] == getattr(error, "code", type(error).__name__)
    assert caplog.text.count("left out for the rest of this job") == 1


def test_a_take_that_cannot_be_made_again_leaves_the_first(cloud, unmarked, tmp_path):
    cloud(Whisper())
    done, heard = speak(tmp_path, Model(N - 4, error=WorkerError("no_vram", "full")))
    assert (heard, done["unsaid"]) == (N - 4, [TEXT])


def test_a_take_that_cannot_be_read_leaves_the_job_alone(cloud, monkeypatch, tmp_path):
    cloud(Whisper())
    first = words.Take(tmp_path / "gone.wav", False)
    assert asyncio.run(words.CHECK.best(None, first, TEXT, "en")) is first
    assert words.CHECK.told()["left_out"]


def test_without_its_model_the_check_is_left_out(cloud, unmarked, tmp_path):
    (tmp_path / "data" / "runtime" / "models" / speech.ASR_FILE).unlink()
    client, model = Whisper(), Model(2)
    cloud(client)
    speak(tmp_path, model)
    assert (len(model.asked), client.asked, words.CHECK.told()["left_out"]) == (1, [], "no_model")


@pytest.mark.parametrize(
    ("lang", "text"), [("ja", "彼は町が目を覚ます前の時間が好きだった。"), ("en", "So do I, 2026.")]
)
def test_what_cannot_be_judged_is_not_asked(cloud, unmarked, tmp_path, lang, text):
    client = Whisper()
    cloud(client)
    speak(tmp_path, Model(0.5), text, lang=lang)
    assert client.asked == [] and words.CHECK.told()["left_out"] is None


def test_a_piece_too_long_for_whisper_passes(cloud, unmarked, tmp_path):
    client = Whisper()
    cloud(client)
    speak(tmp_path, Model(301), TEXT, TEXT)
    assert client.asked == ["check_words"] and words.CHECK.told()["left_out"] is None


def test_the_new_takes_of_a_job_are_bounded(cloud, unmarked, tmp_path):
    cloud(Whisper())
    model = Model(*[2] * 1000)
    speak(tmp_path, model, *[f"{TEXT} {i}." for i in range(60)])
    assert 60 + words.SPARE <= len(model.asked) <= 60 + 2 * (words.SPARE + words.MORE * 60) + 8


@pytest.mark.parametrize("stop", [workerproc.make_room, workerproc.stop_idle])
def test_whisper_leaves_the_card_to_the_speech_model_and_stays_away(cloud, monkeypatch, stop):
    """As the speech model's own request does when it is short of memory (``WorkerClient._make_room_and_retry``)."""
    client = Whisper()
    client.alive, client.busy, client.name = lambda: True, lambda: False, "speech"

    async def nothing(*_args):
        pass

    client.retire = client._call_once = nothing
    monkeypatch.setattr(workerproc, "_CLIENTS", [client])
    cloud(client)
    assert asyncio.run(stop(None)) == ["speech"]
    assert words.CHECK.told()["left_out"] == "no_room"
    cloud(client)
    assert words.CHECK.told()["left_out"] is None and len(client.on_release) == 1


def test_whisper_leaves_when_a_conversion_does_not_fit(cloud, monkeypatch):
    worker, tries = cloud(Whisper()), []

    async def convert(self, *args, makes_room=True):
        tries.append((makes_room, worker.released))
        if not makes_room:
            full = zsvc.ZsvcError("full")
            full.memory = True
            raise full
        return 1.0

    monkeypatch.setattr(zsvc.ZsvcWorker, "convert", convert)
    team = zsvc.ZsvcTeam.__new__(zsvc.ZsvcTeam)
    team.turns = SimpleNamespace(alone=contextlib.nullcontext)
    assert asyncio.run(team.convert("a.wav", "b.wav")) == 1.0
    assert tries == [(False, 0), (True, 1)] and words.CHECK.told()["left_out"] == "no_room"


WORKER = """
import json, sys, time
print(json.dumps({"event": "ready"}), flush=True)
for line in iter(sys.stdin.readline, ""):
    req = json.loads(line)
    op, how = req.get("op"), sys.argv[1]
    if op == "quit":
        break
    if op == "check_words" and how == "dies":
        sys.exit(3)
    if op == "check_words" and how == "hangs":
        time.sleep(60)
    full = op == "check_words"
    answer = {"ok": False, "code": "no_vram", "error": "CUDA out of memory"} if full else {"ok": True, "result": {}}
    print(json.dumps({"id": req["id"], **answer}), flush=True)
"""


@pytest.mark.parametrize("how", ["dies", "hangs", "has no memory"])
def test_a_real_process_that_fails_never_fails_the_job(cloud, unmarked, monkeypatch, tmp_path, how):
    script = tmp_path / "worker.py"
    script.write_text(WORKER, encoding="utf-8")
    monkeypatch.setattr(workerproc, "_CLIENTS", [])
    monkeypatch.setattr(words, "ANSWER_S", 2.0)
    worker = speech.SpeechWorker([tmp_path], True)
    worker.client = WorkerClient("speech", [sys.executable, "-I", str(script), how], dict(os.environ))
    cloud(worker)
    done, heard = speak(tmp_path, Model(3), TEXT, TEXT, client=worker.client)
    assert (heard, "unsaid" in done) == (3 + N, False)
    why = {"dies": "WorkerDied", "hangs": "internal", "has no memory": "no_vram"}[how]
    assert words.CHECK.told()["left_out"] == why


def test_a_book_makes_the_piece_again_and_names_it(cloud, unmarked, monkeypatch, tmp_path):
    monkeypatch.setattr(book, "QUALITY_CHECKS", False)
    data = config.DataDir(tmp_path / "data")
    data.tmp.mkdir()
    chapters = [{"title": "", "text": TEXT, "words": N}] * 2
    settings = {"voice_id": "v", "language": "en", "read_titles": False, "output_format": "wav", "m4b": False}
    bid = book._create(data, "Book", None, None, chapters, settings)["id"]
    cloud(Whisper())
    model = Model(N - 4, N, *[4] * 5)
    events = dict(test_book.run(data, bid, backend=model).events)
    assert len(model.asked) == 7
    assert events["book.chapter"]["unsaid"] == [TEXT]
    told = events["book.done"]["timing"]["words"]
    assert (told["lacking"], told["takes"], told["named"], told["left_out"]) == (2, 4, 1, None)
    first, second = book._load(data, bid)[1]["chapters"]
    assert (first["unsaid"], second["unsaid"]) == ([], [TEXT])


@pytest.mark.parametrize("says", [[N - 4], [4] * 5])
def test_a_dub_makes_the_line_again_and_names_it(cloud, monkeypatch, tmp_path, says):
    async def mark_clip(y, sr):
        return y

    monkeypatch.setattr(watermark, "mark_clip", mark_clip)
    monkeypatch.setattr(render, "_load_trimmed", au.read_mono)
    cloud(Whisper())
    model = Model(*says)
    line = {"start": 0.0, "end": 6.0, "text": TEXT}
    args = ("ref.wav", 0.8, "best", None, "", "", 0.0, tmp_path, lambda *a, **k: None)
    _, stats = asyncio.run(render.respeak([line], 7.0, *args, backend=model))
    assert (len(model.asked), stats["unsaid"]) == ((2, []) if len(says) == 1 else (5, [TEXT]))


def test_pieces_that_are_made_together_are_checked_before_they_are_converted(cloud, monkeypatch, tmp_path):
    order = []

    class Conversion:
        done = False

        async def finish(self, path, dst):
            order.append(round(len(sf.read(path)[0]) / SR / WORD_S))
            dst.write_bytes(path.read_bytes())
            return dst

    monkeypatch.setattr(Model, "at_once", 16)
    cloud(Whisper())
    model = Model(N - 4)

    async def main():
        params = [tts.SynthParams(tmp_path / f"{i}.wav") for i in range(3)]
        made = [tts.LANES.synthesize(model, TEXT, "en", "ref.wav", p, conversion=Conversion()) for p in params]
        return await asyncio.gather(*made)

    assert asyncio.run(main()) == [str(tmp_path / f"{i}.wav") for i in range(3)]
    assert order == [N] * 3


def test_only_words_of_four_letters_are_judged():
    said = ["The", "keeper", "left", "at", "1995,", "«later»."]
    assert words.left_out(said, [5.0, -1.0, -0.9, 5.0, 5.0, 2.0]) == ["left", "«later»."]


@pytest.mark.parametrize(
    ("heard", "lacks"),
    [
        ("I saw a great stone in this bay.", True),
        ("i saw a great stone in this bay made by the sea", False),
        ("I saw a great stone in this bay, maid bye the see.", False),
        ("", True),
    ],
)
def test_what_whisper_did_not_write_down(heard, lacks):
    assert words.unheard("I saw a great stone in this bay made by the sea.", heard) is lacks


def test_whisper_gets_the_text_without_marks_and_stress():
    assert words.plain("[whisper] За\u0301мок [laugh] стоїть, cafe\u0301.") == "Замок стоїть, café."


SCORES = """
import numpy as np
import torch
g["WORKER"] = types.SimpleNamespace(check_cancel=lambda: None, progress=lambda data: None)
first, n = [7, 8, 7, 9, 5, 6], 6
table = np.full((n, n + 1), -20.0)
table[range(n), range(n)] = [-1, -9, -1, -2, -8, -1]
table[1, 3] = -2
table[2, 0], table[0, 2] = 0, 0
table[4, 6] = -1
table[1, 6] = 0
outcome("scores", lambda: g["_skipped"](table, first))
g["free_vram_gb"] = lambda: 3.0
outcome("no room", lambda: g["op_check_words"]({"audio": "a.npy", "words": ["One"], "language": "en"}))
g["free_vram_gb"] = lambda: 5.0
g["ensure_asr"] = lambda name, allow: g["Slot"](name, None, "cuda")
g["_word_scores"] = lambda slot, audio, words, language: [len(audio), *words, language]
np.save(sys.argv[-1] + "/a.npy", np.zeros(5))
request = {"audio": sys.argv[-1] + "/a.npy", "words": ["One"], "language": "en"}
outcome("room", lambda: g["op_check_words"](request))
g["ASR"][0], g["SEP"][0] = g["Slot"]("turbo", None, "cuda"), g["Slot"]("sep", None, "cuda")
outcome("kept", lambda: [g["op_release"]({"keep_asr": True}) and g["ASR"][0].key, g["SEP"][0]])
outcome("gone", lambda: g["op_release"]({}) and g["ASR"][0])
pathlib.Path(os.environ["SAID"]).write_text(json.dumps(said))
"""


def test_the_worker_tells_which_word_was_left_out(tmp_path):
    said = _said(tmp_path, SCORES, speech.WORKER, "--models-root", tmp_path)
    assert said == {
        "scores": [-19.0, 7.0, -19.0, -18.0, 7.0, -19.0],
        "no room": ["no_vram", "no_vram"],
        "room": {"scores": [5, "One", "en"]},
        "kept": ["turbo", None],
        "gone": None,
    }


@pytest.mark.parametrize("only", [True, False])
@pytest.mark.parametrize("speaks", [True, False])
def test_whisper_stays_beside_a_loaded_speech_model_only_in_the_cloud(monkeypatch, only, speaks):
    monkeypatch.setenv("MIMVOX_GPU_ONLY", "1" if only else "0")
    asked = []
    worker = speech.SpeechWorker.__new__(speech.SpeechWorker)
    worker.allow_cuda, worker.background_tags = True, set()

    async def call(op, params, *_args, **_limits):
        asked.append((op, params["keep_asr"]))
        return {}

    worker.client = types.SimpleNamespace(alive=lambda: True, cancel_current=lambda *_: None, call=call)
    monkeypatch.setattr(speech, "_WORKER", worker)
    asyncio.run(speech.yield_gpu(speaks))
    assert asked == [("release_gpu", only and speaks)]
