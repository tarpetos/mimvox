import asyncio
import contextlib
import inspect
import io
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import (
    aio,
    backends,
    book,
    config,
    design,
    i18n,
    licensing,
    media,
    parts,
    reflang,
    results,
    server,
    speech,
    tts,
    videoexport,
    voices,
    watermark,
    workerproc,
)
from mimvox_engine import cast as casting
from mimvox_engine.backends import clone, holos, omnivoice
from mimvox_engine.dataset import media_ref, reference, store
from mimvox_engine.redub import handlers as redub
from mimvox_engine.redub import tracks, video
from mimvox_engine.registry import EngineError
from mimvox_engine.training import handlers as training
from mimvox_engine.workerproc import WorkerClient
from test_book import Backend, make, voice
from test_dataset_clean import bursts

TABLE = json.loads((Path(__file__).parents[2] / "crates/api/openapi/methods.json").read_text(encoding="utf-8"))
ON_THE_WAY = {"tts.chunk", "parts.made", "parts.skipped", "book.chapter", "voice.warm"}


class Engine(server.Server):
    def __init__(self, root):
        self.lines = io.BytesIO()
        super().__init__(self.lines, {}, root)
        self.at_work = asyncio.Event()

    async def block(self, *_args, **_kwargs):
        self.at_work.set()
        await asyncio.Event().wait()

    async def end(self):
        if self._jobs:
            await asyncio.wait(list(self._jobs.values()), timeout=10)
        return [(e["event"], e["data"]) for e in await self.said() if e.get("job") and ends(e["event"])]

    async def said(self):
        await self.flush()
        self._writer = aio.spawn(self._write_lines(), name="stdout-writer")
        said = [json.loads(line) for line in self.lines.getvalue().decode().splitlines()]
        json.dumps(said, ensure_ascii=False).encode()  # the app's parser refuses half of a surrogate pair, escaped too
        return said


def ends(event):
    return event not in ON_THE_WAY and not event.endswith("progress")


def codes(ended):
    return [(event, data.get("code")) for event, data in ended]


@pytest.fixture
def root(tmp_path):
    config.DataDir(tmp_path / "data").ensure()
    return tmp_path / "data"


@pytest.fixture(autouse=True)
def idle(monkeypatch):
    monkeypatch.setattr(tts, "_ACTIVE", [None])
    monkeypatch.setattr(tts, "_HOLDER", [None])
    monkeypatch.setattr(book, "_CASTING", [None])
    monkeypatch.setattr(training, "_active", None)
    for module, name in ((book, "_RUNNING"), (book, "_STOP"), (videoexport, "_running"), (watermark, "_running")):
        monkeypatch.setattr(module, name, type(getattr(module, name))())


async def nothing(*_args, **_kwargs):
    return None


def tts_generate(srv, monkeypatch):
    backend = Backend()
    backend.synthesize = srv.block
    segs = [types.SimpleNamespace(text="Hello.", speed=None, style=None, pause=0)]
    data = config.data_dir(srv)

    def body(job):
        return tts._generate(srv, job, data, backend, "en", "", segs, 0.8, "fast", "", "", 0.0, None, 1.0, "wav")

    return tts.start_exclusive(srv, body)


def parts_make(srv, monkeypatch):
    backend = Backend()
    backend.synthesize = srv.block
    data = config.data_dir(srv)
    path = data.outputs / "20261113_141500.wav"
    sf.write(path, np.zeros(4410, np.float32), 44_100)
    made = {"text": "Hello.", "original": "Hello.", "style": None, "speed": None}
    settings = {"speed": 1.0, "expressiveness": 0.8, "quality": "fast", "native_voice": None, "converter": None}
    fields = {"voice_id": voices.voices_create(srv, {"name": "V"})["voice"]["id"], "language": "en"}
    fields |= {"kind": "speak", "segments": [made], "settings": {"model": backend.name, **settings}}
    record = results.record({"path": path}, fields)
    voice, again = tts.Voice(data, None, "en", settings, backend, ""), [parts.Wanted("a1", 1, {"text": "Hello."})]
    return tts.start_exclusive(srv, lambda j: parts._make(srv, j, path, record, voice, again, {}, {}))


def book_start(srv, monkeypatch):
    backend = Backend()
    backend.synthesize = srv.block
    data = config.data_dir(srv)
    return book._start(srv, data, make(data), {"narrator": voice(backend)})


def book_cast(srv, monkeypatch):
    monkeypatch.setattr(book, "_search", srv.block)
    data = config.data_dir(srv)
    return tts.start_exclusive(srv, lambda j: book._cast_job(srv, j, data, [], [], {}, "key", False))


def redub_job(srv, monkeypatch):
    return redub._reg_job(srv, srv.block)


def redub_beside_others(srv, monkeypatch):
    return redub._reg_job(srv, srv.block, speech_job=True, exclusive=False)


async def redub_tracks(srv, monkeypatch):
    monkeypatch.setattr(tracks, "installed", lambda _data: True)
    monkeypatch.setattr(tracks, "_decode", lambda _path, folder: (folder / "mix.npy", 48_000))
    monkeypatch.setattr(speech, "get", lambda *_: types.SimpleNamespace(separate_tracks=srv.block))
    path = Path(srv.data_dir) / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)
    return (await tracks.redub_tracks(srv, {"path": str(path)}))["job"]


def train_start(srv, monkeypatch):
    monkeypatch.setattr(training, "_train", srv.block)
    monkeypatch.setattr(training, "_active", "v")

    async def body(job):
        gpu = contextlib.AsyncExitStack()
        await training._job(srv, job, training._Run(), "v", Path(srv.data_dir), 1, 1.0, gpu, None)

    return srv.start_job(body)


def video_export(srv, monkeypatch):
    monkeypatch.setattr(videoexport, "make", srv.block)
    req = types.SimpleNamespace(dest=Path(srv.data_dir) / "a.mp4", fmt="mp4", position=None)
    job = srv.start_job(_async(lambda j: videoexport._run(srv, j, req)))
    videoexport._running.add(job)
    return job


async def watermark_read(srv, monkeypatch):
    def find(_sound, _seconds, tick):
        aio.call_soon(srv.at_work.set)
        for _ in range(10_000):
            tick("read", 0.5)
            time.sleep(0.001)

    monkeypatch.setattr(watermark.loudmark, "find", find)
    path = Path(srv.data_dir) / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)
    return (await watermark.watermark_read(srv, {"path": str(path)}))["job"]


def reference_from_media(srv, monkeypatch):
    monkeypatch.setattr(media_ref, "_clean", srv.block)
    vdir = Path(srv.data_dir) / "voices" / "v"
    vdir.mkdir(parents=True)
    return srv.start_job(_async(lambda j: media_ref._job(srv, j, "v", vdir, [Path("a.wav")], None, False)))


def make_reference(srv, monkeypatch):
    monkeypatch.setattr(design, "_native_take", srv.block)
    data = config.data_dir(srv)
    return tts.start_exclusive(srv, lambda j: design._make_clip(srv, j, data, "v", "ru", None))


def _async(fn):
    async def body(job):
        await fn(job)

    return body


JOBS = {
    "tts.generate": (tts_generate, "tts.error"),
    "parts.make": (parts_make, "parts.error"),
    "book.start": (book_start, "book.paused"),
    "book.resume": (book_start, "book.paused"),
    "book.cast": (book_cast, "book.cast_error"),
    "redub.transcribe": (redub_job, "redub.error"),
    "redub.dub": (redub_job, "redub.error"),
    "redub.render": (redub_beside_others, "redub.error"),
    "redub.tracks": (redub_tracks, "redub.error"),
    "redub.tracks_voice": (redub_job, "redub.error"),
    "redub.tracks_export": (redub_beside_others, "redub.error"),
    "train.start": (train_start, "train.error"),
    "train.resume": (train_start, "train.error"),
    "video.export": (video_export, "video.error"),
    "watermark.read": (watermark_read, "watermark.error"),
    "voices.reference_from_media": (reference_from_media, "voices.media.error"),
    "voices.make_reference": (make_reference, "voices.make_reference.error"),
}


def test_every_kind_of_job_is_tested_here():
    starts = {m["name"] for m in TABLE["methods"] if m.get("job")}
    assert starts - {"train.pause"} == set(JOBS)  # train.pause names a job that runs


@pytest.mark.parametrize("cancels", ["at once", "at work", "twice"])
@pytest.mark.parametrize("method", JOBS)
def test_a_canceled_job_says_so_once(root, monkeypatch, method, cancels):
    start, event = JOBS[method]
    monkeypatch.setattr(speech, "yield_gpu", nothing)

    async def run():
        srv = Engine(root)
        job = start(srv, monkeypatch)
        if inspect.isawaitable(job):
            job = await job
        if cancels != "at once":
            await asyncio.wait_for(srv.at_work.wait(), 10)
        srv.cancel(job)  # what tts.cancel, redub.cancel, train.cancel and voices.media_cancel do with any job id
        if cancels == "twice":
            await asyncio.sleep(0)
            srv.cancel(job)
        return await srv.end()

    ended = asyncio.run(run())
    assert [e for e, _ in ended] == [event]
    assert event == "book.paused" or ended[0][1]["code"] == "cancelled"
    assert not tts.is_busy() and training._active is None
    assert not (book._RUNNING or book._STOP or videoexport._running or watermark._running)


@pytest.mark.parametrize("at_work", [False, True], ids=["at once", "at work"])
@pytest.mark.parametrize(
    ("ask", "event", "status"),
    [
        (None, "book.paused", "paused"),
        (book.book_pause, "book.paused", "paused"),
        (book.book_cancel, "book.error", "cancelled"),
    ],
    ids=["by job id", "pause", "cancel"],
)
def test_a_stopped_book_can_be_continued(root, monkeypatch, at_work, ask, event, status):
    data = config.DataDir(root)
    monkeypatch.setattr(book, "QUALITY_CHECKS", False)

    async def stop():
        srv = Engine(root)
        job = book_start(srv, monkeypatch)
        (bid,) = book._RUNNING
        if at_work:
            await srv.at_work.wait()
        await (ask(srv, {"id": bid}) if ask else tts.tts_cancel(srv, {"job": job}))
        return bid, await srv.end()

    async def go_on(bid):
        srv = Engine(root)
        book._start(srv, data, bid, {"narrator": voice()})
        return await srv.end()

    bid, ended = asyncio.run(stop())
    assert [e for e, _ in ended] == [event] and ended[0][1]["id"] == bid
    assert json.loads((book.book_dir(data, bid) / "state.json").read_text(encoding="utf-8"))["status"] == status
    assert [e for e, _ in asyncio.run(go_on(bid))] == ["book.done"]


def test_a_book_canceled_while_it_pauses_is_canceled(root, monkeypatch):
    data = config.DataDir(root)
    saving, go = threading.Event(), threading.Event()
    real = book._save_state

    def save(d, bid, state):
        if state["status"] == "paused":
            saving.set()
            go.wait(10)
        real(d, bid, state)

    monkeypatch.setattr(book, "_save_state", save)

    async def run():
        srv = Engine(root)
        book_start(srv, monkeypatch)
        (bid,) = book._RUNNING
        await srv.at_work.wait()
        await book.book_pause(srv, {"id": bid})
        await aio.run_io(saving.wait, 10)
        await book.book_cancel(srv, {"id": bid})
        go.set()
        return bid, await srv.end()

    bid, ended = asyncio.run(run())
    assert codes(ended) == [("book.error", "cancelled")]
    assert book._load(data, bid)[1]["status"] == "cancelled"


def test_a_job_the_closing_engine_ends_says_so(root):
    async def run():
        out = io.BytesIO()
        srv = server.Server(out, {}, root)
        at_work = asyncio.Event()

        async def work(job):
            at_work.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                srv.emit("tts.error", {"code": "cancelled", "message": "No."}, job=job)

        for _ in range(2):
            job = srv.start_job(work)
            await at_work.wait()
            at_work.clear()
            srv.cancel(job)
            await asyncio.gather(*srv._jobs.values())
            srv._closing = True
        await srv.flush()
        return [json.loads(line)["data"].get("reason") for line in out.getvalue().splitlines()]

    assert asyncio.run(run()) == [None, "shutdown"]


def encoder_that_hangs(srv, monkeypatch):
    def encode(_src, dst, *_args):
        dst.write_bytes(b"half")
        aio.call_soon(srv.at_work.set)
        media._run([sys.executable, "-c", "import time; time.sleep(30)"])

    monkeypatch.setattr(media, "ffmpeg_path", lambda: "ffmpeg")
    monkeypatch.setattr(media, "_encode_ffmpeg", encode)


def files(root):
    return sorted(p.name for folder in ("outputs", "tmp/play") for p in (root / folder).glob("*"))


@pytest.mark.parametrize("cancels", [1, 2])
@pytest.mark.parametrize("at", ["encoder", "wav", "record"])
def test_a_speech_stopped_while_it_is_saved_is_whole_or_not_there(root, monkeypatch, at, cancels):
    monkeypatch.setattr(speech, "yield_gpu", nothing)
    monkeypatch.setattr(watermark, "mark", nothing)
    monkeypatch.setattr(reflang, "fields", lambda *_: {})

    async def run():
        srv = Engine(root)

        def slowly(do):
            def slow(*args):
                aio.call_soon(srv.at_work.set)
                time.sleep(0.2)
                return do(*args)

            return slow

        if at == "encoder":
            encoder_that_hangs(srv, monkeypatch)
        elif at == "wav":
            monkeypatch.setattr(media, "save_result", slowly(media.save_result))
        else:
            monkeypatch.setattr(results, "record", slowly(results.record))
        segs = [types.SimpleNamespace(text="Hello.", speed=None, style=None, pause=0)]
        data, fmt = config.data_dir(srv), "mp3" if at == "encoder" else "wav"

        def body(job):
            return tts._generate(srv, job, data, Backend(), "en", "", segs, 0.8, "fast", "", "", 0.0, None, 1.0, fmt)

        aio.bind_loop(asyncio.get_running_loop())
        tts.start_exclusive(srv, body)
        await asyncio.wait_for(srv.at_work.wait(), 10)
        for _ in range(cancels):
            for task in srv._jobs.values():
                task.cancel()
            await asyncio.sleep(0.01)
        return await srv.end()

    since = time.monotonic()
    ((event, data),) = asyncio.run(run())
    assert time.monotonic() - since < 8
    if at == "encoder":
        assert (event, data["code"], files(root)) == ("tts.error", "cancelled", [])
    else:
        path = Path(data["path"])
        assert (event, files(root)) == ("tts.done", sorted([path.name, results.sidecar_path(path).name]))


@pytest.mark.parametrize("at", ["save", "mux"])
def test_a_dub_stopped_while_it_is_saved_leaves_nothing(root, monkeypatch, at):
    monkeypatch.setattr(video, "write_mix_wav", lambda path, _mix: path)
    monkeypatch.setattr(redub, "_mix", lambda track, *_: (track, {}))

    async def run():
        srv = Engine(root)
        aio.bind_loop(asyncio.get_running_loop())
        encoder_that_hangs(srv, monkeypatch)
        if at == "mux":
            monkeypatch.setattr(video, "mux", lambda _src, _wav, dest, *_, **__: media._encode_ffmpeg(None, dest))
        out = video.Output("video", False, True, "mp4")
        emit = types.SimpleNamespace(stage=lambda *_: None)
        fmt = "mp3" if at == "save" else "wav"
        track = np.zeros(4800, np.float32)
        work = redub._finish(config.data_dir(srv), root / "a.mp4", track, None, out, fmt, emit, root, None, None, None)
        task = asyncio.create_task(aio.finish_or_stop(work))
        await asyncio.wait_for(srv.at_work.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 8)

    asyncio.run(run())
    assert [name for name in files(root) if not name.endswith(".mp4")] == []


def test_a_book_the_closing_engine_stops_stays_recorded_as_running(root, monkeypatch):
    async def run():
        srv = Engine(root)
        job = book_start(srv, monkeypatch)
        (bid,) = book._RUNNING
        await srv.at_work.wait()
        srv._closing = True
        monkeypatch.setattr(aio, "_closing", [True])
        srv.cancel(job)
        return bid, await srv.end()

    bid, ended = asyncio.run(run())
    assert ended == []
    assert book._load(config.DataDir(root), bid)[1]["status"] == "running"


class Speech(omnivoice.OmniVoiceBackend):
    """Loaded; ``release`` ends once ``hold`` does, and ``load`` once ``slow`` does."""

    def __init__(self, hold=nothing):
        super().__init__()
        self._status, self.last_load = "ready", {"device": "cpu"}
        self.hold, self.loads, self.slow = hold, 0, nothing

    async def load(self, runtime):
        self.loads += 1
        await self.slow()
        self._status = "ready"

    async def release(self):
        self._status = "paused"
        await self.hold()


@pytest.fixture
def models(monkeypatch):
    def use(model):
        monkeypatch.setattr(tts, "OMNIVOICE", model)
        monkeypatch.setattr(tts.backends, "all_backends", lambda: [model])
        return model

    monkeypatch.setattr(tts, "_RVC_STATUS", ["missing"])
    monkeypatch.setattr(tts, "_SETTLED", None)
    monkeypatch.setattr(tts, "_prewarm_redub", lambda: None)
    for part in (tts.rvc, tts.speech, tts.zsvc):
        monkeypatch.setattr(part, "shutdown", nothing)
    return use


async def reloaded():
    for task in [t for t in aio._tasks if t.get_name() == "model-reload"]:
        await task


async def model_events(srv):
    return [e["data"]["tts"] for e in await srv.said() if e["event"] == "models"]


SPOKEN = "“Hi there,” she said."


def book_with_characters(srv):
    data = config.data_dir(srv)
    settings = {"voice_id": "v", "language": "en", "cast": "fast", "read_titles": False, "m4b": False}
    chapters = [{"title": "One", "text": SPOKEN, "words": 4}]
    bid = book._create(data, "Book", None, None, chapters, settings)["id"]
    return book._start(srv, data, bid, {"narrator": voice()})


def characters_alone(srv):
    data, bk = config.data_dir(srv), {"settings": {"language": "en", "cast": "fast"}}
    return tts.start_exclusive(srv, lambda j: book._cast_job(srv, j, data, [SPOKEN], [SPOKEN], bk, "key", False))


async def pause_book(srv, _job):
    await book.book_pause(srv, {"id": next(iter(book._RUNNING))})


async def cancel_book(srv, _job):
    await book.book_cancel(srv, {"id": next(iter(book._RUNNING))})


async def cancel_job(srv, job):
    srv.cancel(job)


@pytest.mark.parametrize(
    ("start", "stop", "event"),
    [
        (book_with_characters, pause_book, "book.paused"),
        (book_with_characters, cancel_book, "book.error"),
        (characters_alone, cancel_job, "book.cast_error"),
    ],
    ids=["book paused", "book canceled", "search canceled"],
)
def test_a_search_stopped_while_the_models_are_freed_loads_them_again(root, models, start, stop, event):
    async def run():
        srv = Engine(root)
        model = models(Speech(srv.block))
        job = start(srv)
        await asyncio.wait_for(srv.at_work.wait(), 10)
        assert tts.models_status()["tts"] == "paused"
        await stop(srv, job)
        ended = [e for e, _ in await srv.end() if e != "models"]
        await reloaded()
        return model, ended, await model_events(srv)

    model, ended, events = asyncio.run(run())
    assert ended == [event]
    assert model.loads == 1 and events == ["paused", "loading", "ready"]
    assert tts.models_status()["tts"] == "ready"


async def train_with(srv):
    async with tts.gpu_released(srv):
        return tts.models_status()["tts"]


async def search_with(srv):
    bk = {"settings": {"language": "en", "cast": "fast"}}
    return await book._analyze(srv, config.data_dir(srv), [SPOKEN], bk, lambda _pct: None, "mine")


@pytest.mark.parametrize("use", [train_with, search_with])
@pytest.mark.parametrize("how", ["cancelled", "failed"])
def test_a_release_that_does_not_finish_loads_the_models_again(root, models, monkeypatch, how, use):
    async def fail():
        raise RuntimeError("stuck")

    async def run():
        srv = Engine(root)
        model = models(Speech(srv.block if how == "cancelled" else nothing))
        if how == "failed":
            monkeypatch.setattr(tts.rvc, "shutdown", fail)
        task = asyncio.ensure_future(use(srv))
        if how == "cancelled":
            await asyncio.wait_for(srv.at_work.wait(), 10)
            task.cancel()
        with pytest.raises(asyncio.CancelledError if how == "cancelled" else RuntimeError):
            await task
        await reloaded()
        return model, await model_events(srv)

    model, events = asyncio.run(run())
    assert model.loads == 1 and events == ["paused", "loading", "ready"]
    assert tts.models_status()["tts"] == "ready"


@pytest.mark.parametrize("use", [train_with, search_with])
def test_the_closing_engine_loads_nothing_again(root, models, monkeypatch, use):
    async def run():
        srv = Engine(root)
        model = models(Speech(srv.block))
        task = asyncio.ensure_future(use(srv))
        await asyncio.wait_for(srv.at_work.wait(), 10)
        monkeypatch.setattr(aio, "_closing", [True])
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await reloaded()
        return model, await model_events(srv)

    model, events = asyncio.run(run())
    assert model.loads == 0 and events == ["paused"]


@pytest.mark.parametrize("use", [train_with, search_with])
def test_a_busy_card_is_left_as_it_is(root, models, monkeypatch, use):
    monkeypatch.setattr(tts, "_ACTIVE", ["another"])

    async def run():
        srv = Engine(root)
        model = models(Speech())
        with pytest.raises(EngineError) as refused:
            await use(srv)
        await reloaded()
        return model, refused.value.code, await model_events(srv)

    model, code, events = asyncio.run(run())
    assert code == "busy" and model.loads == 0 and events == []
    assert tts.models_status() == {"tts": "ready", "rvc": "missing"}


def ask_for_the_cast(srv):
    return book.book_cast(srv, {"chapters": [{"title": "One", "text": SPOKEN}], "language": "en", "cast": "fast"})


@pytest.fixture
def searchable(monkeypatch):
    async def analyze(*_args):
        return {"language": "en", "mode": "fast", "characters": [], "chapters": [{"roles": {"0": "f"}}]}

    monkeypatch.setattr(casting, "installed", lambda _root: True)
    monkeypatch.setattr(casting, "analyze", analyze)
    monkeypatch.setattr(tts, "speech_language", lambda _params: ("en", None))


def test_no_speaker_search_starts_while_a_voice_trains(root, models, searchable):
    async def run():
        srv = Engine(root)
        model = models(Speech())
        async with tts.gpu_released(srv):
            with pytest.raises(EngineError) as refused:
                await ask_for_the_cast(srv)
            await srv.end()
            during = model.loads, tts.models_status(), tts.is_busy(), await model_events(srv)
        await reloaded()
        return refused.value, during

    refused, during = asyncio.run(run())
    assert (refused.code, refused.reason, refused.message) == ("not_ready", "paused", i18n.t("tts.paused"))
    assert during == (0, {"tts": "paused", "rvc": "paused"}, False, ["paused"])


def test_no_speaker_search_starts_while_the_models_load(root, models, searchable):
    async def run():
        srv = Engine(root)
        model = models(Speech())
        tts._set_status(None, tts="loading", rvc="loading")
        with pytest.raises(EngineError) as refused:
            await ask_for_the_cast(srv)
        await srv.end()
        return refused.value, model.loads, tts.models_status()["tts"]

    refused, loads, status = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "loading")
    assert loads == 0 and status == "loading"


def test_a_second_speaker_search_is_told_about_the_first(root, models, searchable, monkeypatch):
    async def run():
        srv = Engine(root)
        models(Speech())
        monkeypatch.setattr(casting, "analyze", srv.block)
        job = (await ask_for_the_cast(srv))["job"]
        await asyncio.wait_for(srv.at_work.wait(), 10)
        with pytest.raises(EngineError) as refused:
            await ask_for_the_cast(srv)
        srv.cancel(job)
        await srv.end()
        return refused.value

    refused = asyncio.run(run())
    assert (refused.code, refused.reason) == ("busy", "cast")


def test_a_speaker_search_with_the_models_ready_runs_and_is_kept(root, models, searchable):
    async def run():
        srv = Engine(root)
        model = models(Speech())
        assert (await ask_for_the_cast(srv))["job"]
        ended = [e for e, _ in await srv.end() if e != "models"]
        tts._set_status(None, tts="paused", rvc="paused")
        kept = await ask_for_the_cast(srv)
        return model.loads, ended, await model_events(srv), kept["job"]

    loads, ended, events, again = asyncio.run(run())
    assert ended == ["book.cast_done"] and again is None
    assert loads == 1 and events == ["paused", "loading", "ready"]


@pytest.fixture
def trainable(root, monkeypatch):
    monkeypatch.setattr(training, "_check_runtime", lambda _ctx: None)
    monkeypatch.setattr(training, "_dataset_seconds", lambda _folder: (1, 600.0))

    def ask(srv):
        return training._launch(srv, "v", root / "voices" / "v", None, None, discard_first=False)

    return ask


def test_no_training_starts_while_the_speech_model_warms_up(root, models, trainable):
    async def run():
        srv = Engine(root)
        models(Speech())
        tts._set_status(None, tts="ready", rvc="loading")
        with pytest.raises(EngineError) as refused:
            await trainable(srv)
        return refused.value, tts.models_status(), training._active

    refused, status, active = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "loading")
    assert refused.message == i18n.t("training.models_loading")
    assert status == {"tts": "ready", "rvc": "loading"} and active is None


@pytest.mark.parametrize("holder", [None, "book"])
def test_a_training_is_told_what_holds_the_engine(root, models, trainable, monkeypatch, holder):
    monkeypatch.setattr(tts, "_ACTIVE", ["another"])
    monkeypatch.setattr(tts, "_HOLDER", [holder])

    async def run():
        models(Speech())
        with pytest.raises(EngineError) as refused:
            await trainable(Engine(root))
        return refused.value

    refused = asyncio.run(run())
    said = (refused.code, refused.message, refused.reason)
    assert said == ("busy", i18n.t("training.speech_running"), holder or "generation")


def test_a_second_training_is_told_about_the_first(root, models, trainable, monkeypatch):
    monkeypatch.setattr(training, "_active", "other")

    async def run():
        models(Speech())
        tts._set_status(None, tts="missing", rvc="paused")
        with pytest.raises(EngineError) as refused:
            await trainable(Engine(root))
        return refused.value

    refused = asyncio.run(run())
    said = (refused.code, refused.message, refused.reason)
    assert said == ("busy", i18n.t("training.already_running"), "training")


async def start_book(srv, settings):
    asked = {"title": "Book", "voice_id": "v", "language": "en", "chapters": [{"title": "One", "text": SPOKEN}]}
    return await book.book_start(srv, {**asked, **settings})


async def resume_book(srv, settings):
    chapters = [{"title": "One", "text": SPOKEN, "words": 4}]
    st = book._settings({"voice_id": "v", "language": "en", **settings})
    bid = book._create(config.data_dir(srv), "Book", None, None, chapters, st)["id"]
    return await book.book_resume(srv, {"id": bid})


@pytest.mark.parametrize("ask", [start_book, resume_book])
@pytest.mark.parametrize(
    ("characters", "searched", "state", "refused"),
    [
        (True, False, "loading", ("not_ready", "loading")),
        (True, True, "loading", None),
        (False, False, "loading", None),
        (True, False, "ready", None),
    ],
)
def test_a_book_waits_for_the_models_only_to_find_its_speakers(
    root, models, searchable, monkeypatch, ask, characters, searched, state, refused
):
    """Read by a model that is ready while OmniVoice still loads."""

    async def ready_voice(*_args):
        return voice()

    async def run():
        srv = Engine(root)
        models(Speech())
        monkeypatch.setattr(book, "_voice", ready_voice)
        monkeypatch.setattr(book, "_run", nothing)
        data = config.data_dir(srv)
        if searched:
            found = {"language": "en", "mode": "fast", "characters": [], "chapters": [{"roles": {"0": "f"}}]}
            book._save_cast(data, casting.key([SPOKEN], "en", "fast"), found, [SPOKEN])
        tts._set_status(None, tts=state, rvc=state)
        try:
            assert (await ask(srv, {"voices": {"men": "m"}} if characters else {}))["job"]
            answer = None
        except EngineError as exc:
            answer = exc.code, exc.reason
        await srv.end()
        return answer, len(list(book.books_dir(data).iterdir())) if book.books_dir(data).exists() else 0

    answer, projects = asyncio.run(run())
    assert answer == refused
    assert projects == (0 if refused and ask is start_book else 1)


@pytest.mark.parametrize(("state", "reason"), [("loading", "loading"), ("paused", "paused")])
def test_a_resume_refused_right_before_the_slot_leaves_the_book_as_it_was(root, models, monkeypatch, state, reason):
    """The models begin to load, or a training takes the card, while the book is looked at for its search."""
    data = config.DataDir(root)
    settings = book._settings({"voice_id": "v", "language": "en", "voices": {"men": "m"}})
    chapters = [{"title": "One", "text": SPOKEN, "words": 4}]
    bid = book._create(data, "Book", None, None, chapters, settings)["id"]
    book._save_state(data, bid, book._load(data, bid)[1])
    files = [book.book_dir(data, bid) / name for name in ("book.json", "state.json")]
    saved = [file.read_bytes() for file in files]
    look = book._check_search

    async def ready_voice(*_args):
        return voice()

    async def changed_meanwhile(*args):
        searches = await look(*args)
        tts._set_status(None, tts=state, rvc=state)
        return searches

    async def run():
        models(Speech())
        tts._set_status(None, tts="ready", rvc="ready")
        with pytest.raises(EngineError) as refused:
            await book.book_resume(Engine(root), {"id": bid, "m4b": True, "read_titles": True})
        return refused.value

    monkeypatch.setattr(book, "_voice", ready_voice)
    monkeypatch.setattr(book, "_check_search", changed_meanwhile)
    monkeypatch.setattr(book.cast, "installed", lambda _root: True)
    refused = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", reason)
    assert [file.read_bytes() for file in files] == saved


async def ask_for_a_text(srv):
    return await tts.tts_generate(srv, {"text": "Hello.", "voice_id": "v", "accent": "own"})


async def book_to_search(srv):
    return book_with_characters(srv)


async def search_alone(srv):
    return (await ask_for_the_cast(srv))["job"]


async def cancel_search(srv, _job):
    await book.book_cast_cancel(srv, {})


STOPS = pytest.mark.parametrize(
    ("start", "stop", "event"),
    [
        (book_to_search, pause_book, "book.paused"),
        (book_to_search, cancel_book, "book.error"),
        (search_alone, cancel_search, "book.cast_error"),
    ],
    ids=["book.pause", "book.cancel", "book.cast_cancel"],
)


@pytest.fixture
def reloading(root, models, searchable, trainable, monkeypatch):
    """An engine whose speech model loads until ``go`` is set."""

    async def trained(ctx, job, *_args):
        ctx.emit("train.done", {}, job=job)

    async def spoken(ctx, job, *_args):
        ctx.emit("tts.done", {}, job=job)

    monkeypatch.setattr(training, "_train", trained)
    monkeypatch.setattr(tts, "_generate", spoken)
    folder = root / "voices" / "v"
    folder.mkdir(parents=True)
    (folder / "voice.json").write_text('{"id": "v", "name": "V", "language": "en"}', encoding="utf-8")
    sf.write(folder / "reference.wav", np.zeros(48_000, np.float32), 24_000)

    def make_engine():
        srv, model = Engine(root), models(Speech())
        srv.loading, srv.go = asyncio.Event(), asyncio.Event()

        async def slow():
            srv.loading.set()
            await srv.go.wait()

        model.slow = slow
        monkeypatch.setattr(model, "count_tokens", len)
        monkeypatch.setattr(tts, "speech_language", lambda _params: ("en", model))
        return srv, model

    return make_engine


async def refusals(srv, trainable):
    said = []
    for ask in (ask_for_a_text, trainable, ask_for_the_cast, lambda e: start_book(e, {"voices": {"men": "v"}})):
        with pytest.raises(EngineError) as refused:
            await ask(srv)
        said.append((refused.value.code, refused.value.reason))
    return said


async def takes_work(srv, trainable):
    """A text, then a training, each to its end."""
    for ask in (ask_for_a_text, trainable):
        assert (await ask(srv))["job"]
        await srv.end()
        await reloaded()


def fails(*_args):
    raise RuntimeError("no answer")


@STOPS
def test_a_job_stopped_while_the_models_load_after_its_search_leaves_them_loading(
    root, reloading, trainable, start, stop, event
):
    async def run():
        srv, model = reloading()
        job = await start(srv)
        await asyncio.wait_for(srv.loading.wait(), 10)
        await stop(srv, job)
        ended = [e for e, _ in await srv.end() if e != "models"]
        during = await model_events(srv), await refusals(srv, trainable), model.loads
        srv.go.set()
        await reloaded()
        order = [e["data"]["tts"] if e["event"] == "models" else e["event"] for e in await srv.said()]
        after = [e for e in order if not e.endswith("progress")], tts.models_status()["tts"], model.loads
        await takes_work(srv, trainable)
        return ended, during, after

    ended, (before, refused, loads), after = asyncio.run(run())
    assert ended == [event]
    assert before == ["paused", "loading"] and loads == 1
    assert refused == [("not_ready", "loading")] * 4
    assert after == (["paused", "loading", event, "ready"], "ready", 1)


@STOPS
@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_stop_while_the_models_load_after_a_broken_search_leaves_them_loading(
    root, reloading, trainable, monkeypatch, how, start, stop, event
):
    async def run():
        srv, model = reloading()
        monkeypatch.setattr(casting, "analyze", fails if how == "failed" else srv.block)
        job = await start(srv)
        if how == "cancelled":
            await asyncio.wait_for(srv.at_work.wait(), 10)
            await stop(srv, job)
        await asyncio.wait_for(srv.loading.wait(), 10)
        if job in srv._jobs:
            await asyncio.wait([srv._jobs[job]], timeout=5)
        if job in srv._jobs:
            await stop(srv, job)
        ended = [e for e, _ in await srv.end() if e != "models"]
        loading = await model_events(srv)
        srv.go.set()
        await reloaded()
        await takes_work(srv, trainable)
        return ended, loading, model.loads

    ended, loading, loads = asyncio.run(run())
    assert ended == [event if how == "cancelled" else event.replace("paused", "error")]
    assert loading == ["paused", "loading"]
    assert loads == 2  # the search's, and the one after the training


def test_a_load_that_fails_after_a_stopped_job_is_reported(root, reloading, monkeypatch):
    async def run():
        srv, model = reloading()
        slow = model.slow

        async def broken():
            await slow()
            raise RuntimeError("no such file")

        model.slow = broken
        await search_alone(srv)
        await asyncio.wait_for(srv.loading.wait(), 10)
        await cancel_search(srv, None)
        await srv.end()
        srv.go.set()
        await reloaded()
        return await model_events(srv)

    assert asyncio.run(run()) == ["paused", "loading", "missing"]


@pytest.mark.parametrize("start", [book_to_search, search_alone])
def test_an_engine_that_closes_while_the_models_load_after_a_search_ends_its_job(root, reloading, monkeypatch, start):
    async def run():
        srv, model = reloading()
        job = await start(srv)
        await asyncio.wait_for(srv.loading.wait(), 10)
        monkeypatch.setattr(aio, "_closing", [True])
        task = srv._jobs[job]
        task.cancel()
        await asyncio.wait([task], timeout=10)
        srv.go.set()
        await reloaded()
        return task.done(), model.loads, await model_events(srv)

    assert asyncio.run(run()) == (True, 1, ["paused", "loading"])


@pytest.mark.parametrize("ask", [start_book, resume_book])
def test_a_training_taken_while_a_book_is_checked_refuses_the_book(root, reloading, trainable, monkeypatch, ask):
    """The voice was checked before the training took the card, the generation slot after."""
    checked = book._voices

    async def run():
        srv, _model = reloading()

        async def then_a_training(*args):
            found = await checked(*args)
            assert (await trainable(srv))["job"]
            return found

        monkeypatch.setattr(book, "_voices", then_a_training)
        monkeypatch.setattr(training, "_train", srv.block)
        srv.go.set()
        try:
            with pytest.raises(EngineError) as refused:
                await ask(srv, {"voices": {"men": "v"}})
        finally:
            for job in list(srv._jobs):
                srv.cancel(job)
            await srv.end()
            await reloaded()
        return refused.value, len(list(book.books_dir(config.data_dir(srv)).iterdir()))

    refused, projects = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")
    assert projects == (0 if ask is start_book else 1)


async def resume_book_with_places(srv, settings):
    chapters = [{"title": "One", "text": SPOKEN, "words": 4}]
    st = book._settings({"voice_id": "v", "language": "en", **settings})
    bid = book._create(config.data_dir(srv), "Book", None, None, chapters, st)["id"]
    return await book.book_resume(srv, {"id": bid, "numbers": [1], "total": 1})


@pytest.mark.parametrize(
    ("ask", "step", "left"),
    [(start_book, "_create", 0), (resume_book_with_places, "_set_settings", 1)],
    ids=["start", "resume"],
)
def test_no_search_starts_when_the_models_begin_to_load_as_the_book_is_written(
    root, reloading, monkeypatch, ask, step, left
):
    write = getattr(book, step)

    async def run():
        srv, model = reloading()

        def then_a_reload(*args):
            model._status = "loading"
            return write(*args)

        monkeypatch.setattr(book, step, then_a_reload)
        monkeypatch.setattr(book, "_run", nothing)
        try:
            with pytest.raises(EngineError) as refused:
                await ask(srv, {"voices": {"men": "v"}})
        finally:
            await srv.end()
        return refused.value, len(list(book.books_dir(config.data_dir(srv)).iterdir()))

    refused, projects = asyncio.run(run())
    assert (refused.code, refused.reason, projects) == ("not_ready", "loading", left)


class Second:
    """A model that loads on its first use, beside OmniVoice."""

    def __init__(self):
        super().__init__()
        self._status, self.loads = "idle", 0

    async def _ensure_loaded(self):
        self.loads += 1
        self._status = "ready"


class Clone(Second, clone.WorkerBackend):
    def __init__(self):
        clone.WorkerBackend.__init__(self, "zonos", "ZONOS3-Mini", frozenset({"en"}), (), False)
        self._status, self.loads = "idle", 0

    def installed(self, runtime, honor_off=True):
        return True


class Holos(Second, holos.HolosBackend):
    languages = frozenset({"en"})


@pytest.fixture(params=[Clone, Holos])
def beside(request, reloading, monkeypatch):
    """An engine with a second speech model, which reads; OmniVoice leaves the card once ``left`` is set."""
    monkeypatch.setattr(holos, "installed", lambda _runtime: True)

    def make_engine():
        srv, omni = reloading()
        second = request.param()
        srv.leaving, srv.left = asyncio.Event(), asyncio.Event()

        async def leave():
            srv.leaving.set()
            await srv.left.wait()

        omni.hold = leave
        srv.go.set()
        monkeypatch.setattr(tts.backends, "all_backends", lambda: [omni, second])
        monkeypatch.setattr(tts, "speech_language", lambda _params: ("en", second))
        return srv, omni, second

    return make_engine


def book_in_one_voice(srv):
    return start_book(srv, {})


def book_with_a_man(srv):
    return start_book(srv, {"voices": {"men": "v"}})


@pytest.mark.parametrize("ask", [book_with_a_man, ask_for_a_text], ids=["book", "text"])
@pytest.mark.parametrize("sent", ["with the training", "once paused"])
def test_a_training_keeps_every_speech_model_away(root, beside, trainable, monkeypatch, sent, ask):
    async def run():
        srv, _omni, second = beside()
        allowed = book.voices.check_commercial
        train = []

        async def training_starts():
            if not train:
                train.append(asyncio.ensure_future(trainable(srv)))
                await asyncio.wait_for(srv.leaving.wait(), 10)

        async def then_the_training(*args):  # after the check of the model, before the generation slot is taken
            await allowed(*args)
            await training_starts()

        if sent == "once paused":
            await training_starts()
        else:
            monkeypatch.setattr(book.voices, "check_commercial", then_the_training)
        try:
            with pytest.raises(EngineError) as refused:
                await ask(srv)
            during = second.status(), tts.is_busy(), await model_events(srv)
        finally:
            srv.left.set()
            await train[0]
            await srv.end()
            await reloaded()
        after = second.status(), tts.models_status()["tts"]
        assert (await ask(srv))["job"]
        await srv.end()
        return refused.value, during, after

    refused, during, after = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")
    assert during == ("paused", False, ["paused"])
    assert after == ("idle", "ready")


@pytest.mark.parametrize("before", ["idle", "ready", "missing"])
@pytest.mark.parametrize("how", ["finished", "cancelled", "closing"])
@pytest.mark.parametrize("use", [train_with, search_with])
def test_every_speech_model_is_taken_away_and_given_back(root, beside, monkeypatch, use, how, before):
    async def run():
        srv, omni, second = beside()
        second._status = before
        if before == "missing":
            monkeypatch.setattr(second, "installed", lambda *_args: False, raising=False)
            monkeypatch.setattr(holos, "installed", lambda _runtime: False)
        task = asyncio.ensure_future(use(srv))
        await asyncio.wait_for(srv.leaving.wait(), 10)
        during = second.status()
        if how == "closing":
            monkeypatch.setattr(aio, "_closing", [True])
        if how == "finished":
            srv.left.set()
        else:
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await reloaded()
        return during, second.status(), second.loads, omni.status()

    monkeypatch.setattr(tts, "_ACTIVE", ["mine" if use is search_with else None])
    during, after, loads, omni = asyncio.run(run())
    away = "missing" if before == "missing" else "paused"
    assert during == away and loads == 0
    if how == "closing":
        assert (after, omni) == (away, "paused")
    else:
        assert (after, omni) == ("missing" if before == "missing" else "idle", "ready")


@pytest.mark.parametrize("ask", [book_in_one_voice, ask_for_a_text], ids=["book", "text"])
def test_a_model_that_starts_to_load_during_the_checks_is_waited_for(root, beside, monkeypatch, ask):
    async def run():
        srv, _omni, second = beside()
        allowed = book.voices.check_commercial

        async def then_a_load(*args):
            await allowed(*args)
            second._status = "loading"

        monkeypatch.setattr(book.voices, "check_commercial", then_a_load)
        monkeypatch.setattr(book, "_run", nothing)
        job = (await ask(srv))["job"]
        await srv.end()
        return job

    assert asyncio.run(run())


class RealHolos(holos.HolosBackend):
    """Its worker answers a load once ``go`` is set."""

    def __init__(self):
        super().__init__()
        self._status = "idle"
        self.asked, self.go, self.fails = asyncio.Event(), asyncio.Event(), False

    async def _call(self, _op, _params, timeout=None):
        self.asked.set()
        await self.go.wait()
        if self.fails:
            raise EngineError("internal", "It stopped.")
        return {}


class RealClone(clone.WorkerBackend):
    _call = RealHolos._call

    def __init__(self):
        super().__init__("zonos", "ZONOS3-Mini", frozenset({"en"}), (), False)
        self._status = "idle"
        self.asked, self.go, self.fails = asyncio.Event(), asyncio.Event(), False


@pytest.mark.parametrize("make_model", [RealHolos, RealClone])
@pytest.mark.parametrize("paused", [False, True])
@pytest.mark.parametrize("how", ["finished", "failed", "cancelled"])
def test_a_load_that_ends_leaves_the_state_true(monkeypatch, make_model, paused, how):
    monkeypatch.setattr(holos, "installed", lambda _runtime: True)

    async def run():
        model = make_model()
        load = asyncio.ensure_future(model.prepare())
        await asyncio.wait_for(model.asked.wait(), 10)
        if paused:
            model.pause()
        model.fails = how == "failed"
        if how == "cancelled":
            load.cancel()
        model.go.set()
        await asyncio.wait({load})
        return model.status()

    assert asyncio.run(run()) == ("paused" if paused else "ready" if how == "finished" else "idle")


def test_word_stress_says_that_a_voice_trains(monkeypatch):
    model = holos.HolosBackend()
    model._status = "paused"
    monkeypatch.setattr(tts, "HOLOS", model)
    with pytest.raises(EngineError) as refused:
        asyncio.run(tts.text_stress(None, {"text": "Замок"}))
    assert (refused.value.code, refused.value.reason) == ("not_ready", "paused")


@pytest.mark.parametrize("beside", [Clone], indirect=True)
def test_the_speech_state_is_paused_without_omnivoice_too(root, beside):
    async def run():
        srv, omni, _second = beside()
        omni._absent, omni._status = True, "missing"
        omni.load = omni.release = nothing
        assert tts.models_status()["tts"] == "ready"
        async with tts.gpu_released(srv):
            during = tts.models_status()["tts"]
        await reloaded()
        return during, tts.models_status()["tts"], await model_events(srv)

    during, after, events = asyncio.run(run())
    assert (during, after) == ("paused", "ready")
    assert events[0] == "paused" and events[-1] == "ready"


HANGS = """
import json, sys, time
with open(sys.argv[1], "a") as f:
    f.write("started\\n")
time.sleep(float(sys.argv[2]))
print(json.dumps({"event": "ready"}), flush=True)
for line in iter(sys.stdin.readline, ""):
    req = json.loads(line)
    if req.get("op") == "quit":
        break
    if req.get("op") == "load":
        print(json.dumps({"id": req["id"], "ok": True, "result": {}}), flush=True)
"""


@pytest.fixture
def hanging(tmp_path):
    """A worker that never ends its work, and how often it was started."""
    log, script = tmp_path / "starts", tmp_path / "hangs.py"
    script.write_text(HANGS, encoding="utf-8")
    log.touch()

    def make_client(name, slow_start=0.0):
        return WorkerClient(name, [sys.executable, "-I", str(script), str(log), str(slow_start)], dict(os.environ))

    return make_client, lambda: log.read_text(encoding="utf-8").count("started")


async def until(true):
    for _ in range(1000):
        if true():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not come")


async def warm_up(srv):
    assert (await tts.voices_warm(srv, {"id": "v"}))["warming"]
    await until(lambda: "v" not in tts._WARMING)
    return next(e["data"] for e in await srv.said() if e["event"] == "voice.warm")


async def stress_text(srv):
    try:
        return await tts.text_stress(srv, {"text": "Замок"})
    except EngineError as exc:
        return exc.payload()


@pytest.mark.parametrize("at", ["at work", "starting"])
@pytest.mark.parametrize("ask", [warm_up, stress_text])
def test_work_beside_the_slot_is_not_started_again_beside_a_training(
    root, reloading, hanging, trainable, monkeypatch, ask, at
):
    make_client, starts = hanging

    async def run():
        srv, _model = reloading()
        srv.go.set()
        if ask is warm_up:
            model = omnivoice.OmniVoiceBackend()
            model._status, model._runtime = "ready", {}
            monkeypatch.setattr(tts, "OMNIVOICE", model)
        else:
            model = holos.HolosBackend()
            model._status = "idle"
            monkeypatch.setattr(holos, "installed", lambda _runtime: True)
            monkeypatch.setattr(tts, "HOLOS", model)
        model._client = client = make_client(model.name, 1.0 if at == "starting" else 0.0)
        monkeypatch.setattr(tts.backends, "all_backends", lambda: [model])
        monkeypatch.setattr(training, "_train", srv.block)
        asked = asyncio.ensure_future(ask(srv))
        busy = lambda: client.current is not None and client.current.msg["op"] != "load"  # noqa: E731
        await until(starts if at == "starting" else busy)
        try:
            job = (await trainable(srv))["job"]
            answer = await asyncio.wait_for(asked, 10)
            during = starts(), client.alive(), model.status()
            srv.cancel(job)
            await srv.end()
        finally:
            asked.cancel()
            await client.close()
        return answer, during

    answer, during = asyncio.run(run())
    assert (answer["code"], answer["reason"]) == ("not_ready", "paused")
    assert during == (1, False, "paused")


@pytest.mark.parametrize("first", ["voices.warm", "train.start"])
@pytest.mark.parametrize("meets", ["a warm-up on its way", "a warm-up at the worker"])
def test_a_warm_up_and_a_training_sent_together_start_no_second_worker(
    root, reloading, hanging, trainable, monkeypatch, first, meets
):
    make_client, starts = hanging
    at_worker = threading.Event()

    def recordings(_folder):
        if meets == "a warm-up at the worker":
            assert at_worker.wait(10)
        return 1, 600.0

    async def run():
        srv, _model = reloading()
        srv.go.set()
        model = omnivoice.OmniVoiceBackend()
        model._status, model._runtime = "ready", {}
        model._client = client = make_client("omnivoice")
        monkeypatch.setattr(tts, "OMNIVOICE", model)
        monkeypatch.setattr(tts.backends, "all_backends", lambda: [model])
        monkeypatch.setattr(training, "_dataset_seconds", recordings)
        monkeypatch.setattr(training, "_train", srv.block)
        write = client._write

        def told(msg):
            write(msg)
            if msg.get("op") == "synth":
                at_worker.set()

        monkeypatch.setattr(client, "_write", told)
        await client.call("load")
        params = {"voices.warm": {"id": "v"}, "train.start": {"voice_id": "v"}}
        sent = sorted(params, key=lambda method: method != first)
        lines = [json.dumps({"id": method, "method": method, "params": params[method]}) for method in sent]
        try:
            await asyncio.gather(*map(srv._handle, lines))
            await until(lambda: "v" not in tts._WARMING)
            during = starts(), client.alive(), model.status()
            said = await srv.said()
        finally:
            for job in list(srv._jobs):
                srv.cancel(job)
            await srv.end()
            await client.close()
        return said, during

    said, during = asyncio.run(run())
    answers = {e["id"]: e for e in said if e.get("id")}
    warmed = [e["data"] for e in said if e.get("event") == "voice.warm"]
    refused = warmed[0] if warmed else answers["voices.warm"]["error"]
    assert answers["train.start"]["result"]["job"]
    assert (refused["code"], refused["reason"]) == ("not_ready", "paused")
    assert during == (1, False, "paused")


def test_word_stress_does_not_go_on_beside_a_training_that_starts_as_the_model_has_loaded(monkeypatch):
    asked = []

    async def run():
        model = holos.HolosBackend()

        async def call(op, *_args, **_kwargs):
            asked.append(op)
            model.pause()
            return {}

        monkeypatch.setattr(holos, "installed", lambda _runtime: True)
        monkeypatch.setattr(model, "_call", call)
        with pytest.raises(EngineError) as refused:
            await model.stress("Замок")
        return refused.value

    refused = asyncio.run(run())
    assert (refused.code, refused.reason, asked) == ("not_ready", "paused", ["load"])


def test_word_stress_that_looks_for_room_on_the_card_as_a_training_starts_leaves_the_model_paused(hanging, monkeypatch):
    make_client, starts = hanging

    async def run():
        model = holos.HolosBackend()
        model._status, model._cpu, model._client = "idle", True, make_client("holos")
        monkeypatch.setattr(holos, "installed", lambda _runtime: True)

        async def then_a_training():
            workerproc.take_card(True)
            await model.release()
            return True

        monkeypatch.setattr(model, "_may_have_room", then_a_training)
        model.new_job()
        with pytest.raises(EngineError) as refused:
            await model.stress("Замок")
        return refused.value, model.status()

    refused, status = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")
    assert (status, starts()) == ("paused", 0)


def test_a_warm_up_does_not_go_on_to_the_next_model_beside_a_training(root, reloading, monkeypatch):
    converted = []

    async def convert(*args):
        converted.append(args)

    async def run():
        srv, model = reloading()
        srv.go.set()

        async def then_a_training(*_args):
            await tts.release_gpu(srv)
            return "in.wav"

        model.synthesize, model.last_load = then_a_training, {"device": "cuda"}
        worker = types.SimpleNamespace(convert=convert)
        await tts._warm(srv, config.data_dir(srv), "v", "reference.wav", "en", worker, "v.pth", "v.index")
        return next(e["data"] for e in await srv.said() if e["event"] == "voice.warm")

    said = asyncio.run(run())
    assert (said["ok"], said["code"], said["reason"]) == (False, "not_ready", "paused")
    assert converted == []


@pytest.mark.parametrize("last", ["the sentence", "the language"])
def test_a_warm_up_a_training_cut_never_says_that_it_is_done(root, reloading, monkeypatch, last):
    """Also when what it cut answers without an error, or was not asked yet."""

    async def run():
        srv, model = reloading()
        srv.go.set()
        monkeypatch.setattr(model, "_client", object())

        async def then_a_training(*_args):
            await tts.release_gpu(srv)

        model.last_load = {"device": "cuda"}
        if last == "the sentence":
            await tts.release_gpu(srv)
        else:
            model.synthesize, model.inspect = nothing, then_a_training
        await tts._warm(srv, config.data_dir(srv), "v", "reference.wav", "en", None, "v.pth", "v.index")
        return next(e["data"] for e in await srv.said() if e["event"] == "voice.warm")

    said = asyncio.run(run())
    assert (said["ok"], said["code"], said["reason"]) == (False, "not_ready", "paused")


@pytest.fixture
def dubs(root, monkeypatch):
    """Redub up to where its job is taken."""
    path = root / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)
    monkeypatch.setattr(redub, "_check_speech_ready", lambda *_args: None)
    monkeypatch.setattr(redub._Voice, "backend", lambda *_args: None)
    monkeypatch.setattr(redub._Voice, "respeak_worker", lambda *_args: None)
    monkeypatch.setattr(redub._Voice, "accent_for", lambda *_args: redub.accent.Choice("own"))
    monkeypatch.setattr(redub.zsvc, "get", lambda *_args: object())
    monkeypatch.setattr(tts, "bind_zero_shot", lambda *_args: object())
    return {"path": str(path), "voice_id": "v"}


SEGMENTS = [{"start": 0.0, "end": 1.0, "text": "Hi."}]


@pytest.mark.parametrize(
    ("ask", "more"),
    [
        (redub.redub_dub, {"target_language": "en"}),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS}),
        (redub.redub_render, {"mode": "convert"}),
    ],
    ids=["dub", "respeak", "convert"],
)
def test_no_redub_starts_beside_a_training(root, reloading, trainable, dubs, monkeypatch, ask, more):
    async def run():
        srv, _model = reloading()
        srv.go.set()
        monkeypatch.setattr(training, "_train", srv.block)
        train = []

        async def then_a_training(*_args):
            train.append((await trainable(srv))["job"])
            return {}

        monkeypatch.setattr(redub._Voice, "ref_fields", then_a_training)
        if more.get("mode") == "convert":
            await then_a_training()
        try:
            with pytest.raises(EngineError) as refused:
                await ask(srv, {**dubs, **more})
            return refused.value, tts.is_busy()
        finally:
            for job in list(srv._jobs):
                srv.cancel(job)
            await srv.end()
            await reloaded()

    refused, busy = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")
    assert not busy


@pytest.fixture
def edits(root, reloading, monkeypatch):
    """Redub with every component there but no model."""
    path = root / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)
    monkeypatch.setattr(redub.zsvc, "get", lambda *_args: object())
    monkeypatch.setattr(tts, "bind_zero_shot", lambda *_args: object())
    monkeypatch.setattr(tracks, "installed", lambda _data: True)
    monkeypatch.setattr(redub.translator, "installed", lambda _root: True)

    async def ask(srv, method, more, trained):
        if trained:
            pth, _index = config.data_dir(srv).rvc_model("v")
            pth.parent.mkdir(parents=True)
            pth.touch()
        return await method(srv, {"path": str(path), "voice_id": "v", **more})

    return ask


async def change_a_track(srv, params):
    project = config.data_dir(srv).tracks / ("0" * 12)
    project.mkdir(parents=True)
    tracks._write_info(project, {"duration_s": 1.0, "has_video": False, "tags": {"speaker-1.flac": None}})
    clips = [{"file": "speaker-1.flac", "start_s": 0.0, "offset_s": 0.0, "length_s": 1.0}]
    return await tracks.redub_tracks_voice(srv, {**params, "project": project.name, "clips": clips})


EDITS = pytest.mark.parametrize(
    ("method", "more", "trained"),
    [
        (redub.redub_transcribe, {}, False),
        (redub.redub_transcribe, {"translate_to": "de"}, False),
        (redub.redub_dub, {"target_language": "en"}, False),
        (redub.redub_dub, {"target_language": "en"}, True),
        (redub.redub_dub, {"target_language": "en", "review": True}, False),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS}, False),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS}, True),
        (redub.redub_render, {"mode": "convert"}, True),
        (redub.redub_render, {"mode": "convert"}, False),
        (tracks.redub_tracks, {}, False),
        (change_a_track, {}, True),
        (change_a_track, {}, False),
    ],
    ids=[
        "transcribe",
        "translate",
        "dub",
        "dub trained",
        "review",
        "respeak",
        "respeak trained",
        "convert",
        "convert untrained",
        "tracks",
        "voice of a track",
        "voice of a track untrained",
    ],
)


@EDITS
def test_every_redub_job_says_that_a_voice_trains(reloading, trainable, edits, monkeypatch, method, more, trained):
    async def run():
        srv, _model = reloading()
        srv.go.set()
        monkeypatch.setattr(training, "_train", srv.block)
        job = (await trainable(srv))["job"]
        try:
            with pytest.raises(EngineError) as refused:
                await edits(srv, method, more, trained)
            return refused.value
        finally:
            srv.cancel(job)
            await srv.end()
            await reloaded()

    refused = asyncio.run(run())
    assert (refused.code, refused.reason, refused.message) == ("not_ready", "paused", i18n.t("tts.paused"))


@pytest.mark.parametrize(
    ("method", "more", "trained"),
    [
        (redub.redub_transcribe, {}, False),
        (redub.redub_dub, {"target_language": "en"}, False),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS}, False),
        (redub.redub_render, {"mode": "convert"}, True),
        (change_a_track, {}, True),
    ],
    ids=["transcribe", "dub", "respeak", "convert", "voice of a track"],
)
def test_redub_says_that_the_models_load(reloading, edits, method, more, trained):
    async def run():
        srv, _model = reloading()
        tts._set_status(None, tts="loading", rvc="loading")
        with pytest.raises(EngineError) as refused:
            await edits(srv, method, more, trained)
        return refused.value

    refused = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "loading")


SPOKEN_EDITS = pytest.mark.parametrize(
    ("method", "more"),
    [
        (redub.redub_transcribe, {"translate_to": "en"}),
        (redub.redub_dub, {"target_language": "en"}),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS, "language": "en"}),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS, "translated": True, "target_language": "en"}),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS, "model": "zonos"}),
    ],
    ids=["transcribe", "dub", "respeak", "respeak translated", "respeak named model"],
)


@SPOKEN_EDITS
@pytest.mark.parametrize("beside", [Clone], indirect=True)
@pytest.mark.parametrize("mode", ["commercial", "personal"])
@pytest.mark.parametrize("use", ["training", "search"])
def test_an_edit_without_omnivoice_is_told_what_has_the_card(
    root, beside, edits, trainable, monkeypatch, method, more, mode, use
):
    """A clone model that is paused must not look as if it was not installed."""

    async def run():
        srv, omni, _clone = beside()
        srv.left.set()
        if mode == "commercial":
            licensing.load(427193)
        else:
            omni._absent, omni._status = True, "missing"
            omni.load = omni.release = nothing
        monkeypatch.setattr(training, "_train", srv.block)
        monkeypatch.setattr(voices, "check_commercial", nothing)
        monkeypatch.setattr(casting, "analyze", srv.block)
        job = (await (trainable if use == "training" else ask_for_the_cast)(srv))["job"]
        await asyncio.wait_for(srv.at_work.wait(), 10)
        try:
            with pytest.raises(EngineError) as refused:
                await edits(srv, method, more, False)
            return refused.value
        finally:
            srv.cancel(job)
            await srv.end()
            await reloaded()

    refused = asyncio.run(run())
    said = ("not_ready", "paused") if use == "training" else ("busy", "cast")
    assert (refused.code, refused.reason) == said


@pytest.mark.parametrize(
    ("method", "more", "step"),
    [
        (redub.redub_dub, {"target_language": "en"}, "voice"),
        (redub.redub_dub, {"target_language": "en"}, "models"),
        (redub.redub_dub, {"target_language": "en", "review": True}, "voice"),
        (redub.redub_render, {"mode": "respeak", "segments": SEGMENTS, "language": "en"}, "voice"),
    ],
    ids=["dub, the voice", "dub, the models", "review, the voice", "respeak, the voice"],
)
@pytest.mark.parametrize("beside", [Clone], indirect=True)
@pytest.mark.parametrize("mode", ["commercial", "personal"])
def test_an_edit_without_omnivoice_is_told_of_a_training_that_starts_while_it_is_checked(
    beside, edits, trainable, monkeypatch, method, more, step, mode
):
    async def run():
        srv, omni, _clone = beside()
        srv.left.set()
        if mode == "commercial":
            licensing.load(427193)
        else:
            omni._absent, omni._status = True, "missing"
            omni.load = omni.release = nothing
        loop = asyncio.get_running_loop()

        async def voice_checked(*_args):
            if step == "voice":
                await trainable(srv)

        def models_checked(*_args):
            asyncio.run_coroutine_threadsafe(trainable(srv), loop).result(10)

        monkeypatch.setattr(training, "_train", srv.block)
        monkeypatch.setattr(voices, "check_commercial", voice_checked)
        if step == "models":
            monkeypatch.setattr(redub, "_check_speech_ready", models_checked)
        try:
            with pytest.raises(EngineError) as refused:
                await edits(srv, method, more, False)
            return refused.value, len(srv._jobs), tts.is_busy()
        finally:
            for job in list(srv._jobs):
                srv.cancel(job)
            await srv.end()
            await reloaded()

    refused, jobs, busy = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")
    assert (jobs, busy) == (1, False)


@SPOKEN_EDITS
@pytest.mark.parametrize("beside", [Clone], indirect=True)
def test_commercial_mode_refuses_an_edit_in_its_own_words_with_the_card_free(beside, edits, monkeypatch, method, more):
    async def run():
        srv, _omni, second = beside()
        second._status = "missing"
        monkeypatch.setattr(second, "installed", lambda *_args: False)
        monkeypatch.setattr(voices, "check_commercial", nothing)
        licensing.load(427193)
        with pytest.raises(EngineError) as refused:
            await edits(srv, method, more, False)
        return refused.value, backends.advice("en")

    refused, advice = asyncio.run(run())
    if more.get("model"):
        advice, code = i18n.t("tts.model_not_installed", model="ZONOS3-Mini"), "not_ready"
    else:
        code = "bad_request"
    assert (refused.code, refused.reason, refused.message) == (code, None, advice)


def test_the_separation_of_a_canceled_edit_does_not_run_beside_a_training(
    root, reloading, hanging, trainable, monkeypatch
):
    make_client, starts = hanging
    path = root / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)

    def decode(_path, folder):
        folder.mkdir(parents=True)
        np.save(folder / "mix.npy", np.zeros((1, 8), np.float32))
        return folder / "mix.npy", 1, 8

    async def run():
        srv, _model = reloading()
        srv.go.set()
        worker = speech.SpeechWorker([root], True)
        client = worker.client
        client.argv = make_client("speech").argv
        monkeypatch.setattr(speech, "get", lambda *_args: worker)
        monkeypatch.setattr(speech, "shutdown", worker.stop)
        monkeypatch.setattr(video, "installed", lambda _data: True)
        monkeypatch.setattr(video, "_decode", decode)
        monkeypatch.setattr(training, "_train", srv.block)

        async def edit(_job, finish):
            await video.separate(srv, config.data_dir(srv), path)

        edited = redub._reg_job(srv, edit, speech_job=True)
        await until(lambda: client.current is not None)
        separation = next(iter(video._RUNS.values())).task
        srv.cancel(edited)
        await srv.end()
        try:
            job = (await trainable(srv))["job"]
            await asyncio.wait({separation}, timeout=10)
            ended = separation.done() and separation.exception()
            during = starts(), client.alive(), dict(video._RUNS)
            srv.cancel(job)
            await srv.end()
            await reloaded()
        finally:
            await client.close()
        return ended, during

    ended, during = asyncio.run(run())
    assert isinstance(ended, workerproc.CardTaken)
    assert during == (1, False, {})


def test_the_models_can_load_again_after_a_training(root, reloading, hanging, trainable, monkeypatch):
    """With a worker, which the taken card would refuse."""
    make_client, starts = hanging

    async def run():
        srv, _model = reloading()
        model = omnivoice.OmniVoiceBackend()
        model._status, model._runtime, model._client = "ready", {}, make_client("omnivoice")
        monkeypatch.setattr(omnivoice, "installed", lambda _runtime: True)
        monkeypatch.setattr(tts, "OMNIVOICE", model)
        monkeypatch.setattr(tts.backends, "all_backends", lambda: [model])
        monkeypatch.setattr(tts, "_warm_up", nothing)
        await trainable(srv)
        await srv.end()
        await reloaded()
        try:
            return model.status(), starts()
        finally:
            await model._client.close()

    assert asyncio.run(run()) == ("ready", 1)


@pytest.mark.parametrize("at", ["separating", "decoding", "loading Whisper"])
def test_the_preload_of_an_edit_is_not_started_again_beside_a_training(
    root, reloading, hanging, trainable, monkeypatch, at
):
    make_client, starts = hanging
    decoding = threading.Event()
    path = root / "a.wav"
    sf.write(path, np.zeros(48_000, np.float32), 48_000)

    async def run():
        srv, _model = reloading()
        srv.go.set()
        worker = speech.SpeechWorker([root], True)
        client = worker.client
        client.argv = make_client("speech").argv
        resume = threading.Event()

        def decode(_path, folder):
            decoding.set()
            if at == "decoding":
                resume.wait(10)
            folder.mkdir(parents=True)
            np.save(folder / "mix.npy", np.zeros((1, 8), np.float32))
            return folder / "mix.npy", 1, 8

        monkeypatch.setattr(speech, "get", lambda *_args: worker)
        monkeypatch.setattr(speech, "shutdown", worker.stop)
        monkeypatch.setattr(video, "installed", lambda _data: True)
        monkeypatch.setattr(video, "_decode", decode)
        monkeypatch.setattr(redub.importlib.util, "find_spec", lambda _name: object())
        monkeypatch.setattr(training, "_train", srv.block)
        asked = {"path": str(path), "separate": at != "loading Whisper"}
        assert (await redub.redub_prepare(srv, asked))["warming"]
        await until(decoding.is_set if at == "decoding" else lambda: client.current is not None)
        try:
            job = (await trainable(srv))["job"]
            resume.set()
            await until(lambda: not redub._PREPARING[0])
            said = next(e["data"] for e in await srv.said() if e["event"] == "redub.prepared")
            during = starts(), client.alive(), dict(video._RUNS), worker.background_tags
            srv.cancel(job)
            await srv.end()
            await reloaded()
        finally:
            resume.set()
            await client.close()
        return said, during

    said, during = asyncio.run(run())
    assert (said["ok"], said["code"], said["reason"]) == (False, "not_ready", "paused")
    assert during == (0 if at == "decoding" else 1, False, {}, set())


def test_no_clip_is_made_beside_a_training(root, reloading, trainable, monkeypatch):
    monkeypatch.setattr(design, "clip_languages", lambda: ["ru"])
    monkeypatch.setattr(design.DOTS, "_status", "paused")

    async def run():
        srv, _model = reloading()
        tts._set_status(None, tts="paused", rvc="paused")
        with pytest.raises(EngineError) as refused:
            await design.voices_make_reference(srv, {"id": "v", "language": "ru"})
        return refused.value

    refused = asyncio.run(run())
    assert (refused.code, refused.reason) == ("not_ready", "paused")


@pytest.mark.parametrize("use", [train_with, search_with])
def test_the_models_are_away_during_the_work_and_loaded_after(root, models, monkeypatch, use):
    async def analyze(*_args):
        return tts.models_status()["tts"]

    monkeypatch.setattr(casting, "analyze", analyze)
    monkeypatch.setattr(tts, "_ACTIVE", ["mine" if use is search_with else None])

    async def run():
        srv = Engine(root)
        model = models(Speech())
        during = await use(srv)
        await reloaded()
        return model, during, await model_events(srv)

    model, during, events = asyncio.run(run())
    assert during == "paused" and model.loads == 1 and events == ["paused", "loading", "ready"]


def test_media_canceled_while_the_voice_warms_is_done(root, monkeypatch):
    """The reference is in place by then."""
    monkeypatch.setattr(media_ref, "_install", lambda *_args: {"start_s": 0.0})
    monkeypatch.setattr(media_ref, "_write_pool", lambda *_args: None)

    async def clean(*_args):
        flags = {"truncated": False, "music_removed": False}
        return {"y": np.zeros(10), "rate": 0, "windows": [], "clip_pen": 0, **flags}

    async def run():
        srv = Engine(root)
        job = reference_from_media(srv, monkeypatch)
        monkeypatch.setattr(media_ref, "_clean", clean)
        monkeypatch.setattr(tts, "voices_warm", srv.block)
        await asyncio.wait_for(srv.at_work.wait(), 10)
        srv.cancel(job)
        return await srv.end()

    ((event, data),) = asyncio.run(run())
    assert event == "voices.media.done" and data["applied"] is True and data["warming"] is False


def told(root, body, cancel_after=None, closing=False):
    """The end events of one job, canceled after so many turns of the loop."""

    async def run():
        srv = Engine(root)
        srv._closing = closing
        job = srv.start_job(body(srv))
        if cancel_after is not None:
            for _ in range(cancel_after):
                await asyncio.sleep(0)
            srv.cancel(job)
        return await srv.end()

    return codes(asyncio.run(run()))


def test_the_engine_speaks_for_a_job_that_says_nothing(root):
    def waits(_srv):
        return _async(lambda _job: asyncio.Event().wait())

    def returns(_srv):
        return _async(nothing)

    def fails(_srv):
        return _async(lambda _job: aio.run_io(int, "x"))

    for after in range(3):
        assert told(root, waits, after) == [("job.error", "cancelled")]
    assert told(root, waits, 2, closing=True) == []
    assert told(root, returns) == [("job.error", "internal")]
    assert told(root, returns, closing=True) == []
    assert told(root, fails) == [("job.error", "internal")]


def test_a_canceled_job_of_any_kind_is_told_in_neutral_words(root):
    async def run():
        srv = Engine(root)
        job = srv.start_job(_async(lambda _job: asyncio.Event().wait()))
        await asyncio.sleep(0)
        srv.cancel(job)
        return await srv.end()

    assert asyncio.run(run()) == [("job.error", {"code": "cancelled", "message": i18n.t("errors.task_canceled")})]
    for code in i18n.LANGUAGES:
        said = i18n._table(code)
        assert said["errors.task_canceled"] not in ("", said["tts.canceled"]), code


STARTS = """
from mimvox_engine import server
from mimvox_engine.registry import EngineError
server._data_folder = lambda text: EngineError("not_ready", "No folder caf\\udce9.", reason="path.missing")
server.memguard.enter_scope = server.memguard.setup = lambda: None
server.main(["serve", "--runtime", "r.toml", "--data-dir", "d"])
"""


def test_a_start_that_fails_is_told_whatever_the_folder_is_called():
    env = {**os.environ, "PYTHONPATH": str(Path(server.__file__).parents[1])}
    command = [sys.executable, "-c", STARTS]
    done = subprocess.run(command, check=False, capture_output=True, stdin=subprocess.DEVNULL, env=env)
    failed = {"reason": "path.missing", "message": "No folder caf?."}
    assert done.returncode == 1
    assert json.loads(done.stdout) == {"event": "failed", "job": None, "data": failed}, done.stderr.decode()


def test_a_job_that_said_it_ended_is_left_to_tidy_up(root):
    tidied = []

    def tidies(srv):
        async def body(job):
            srv.emit("x.done", {}, job=job)
            await asyncio.sleep(0.01)
            tidied.append(job)
            raise EngineError("internal", "late")

        return body

    assert told(root, tidies, 3) == [("x.done", None)] and tidied == ["job-1"]


def test_only_the_first_end_is_sent(root):
    def twice(srv):
        async def body(job):
            await aio.run_io(srv.emit, "train.paused", {}, job)
            srv.emit("train.error", {"code": "cancelled"}, job=job)

        return body

    assert told(root, twice) == [("train.paused", None)]


def raises(exc):
    def start(_srv):
        async def body(_job):
            raise exc

        return body

    return start


@pytest.mark.parametrize(
    "exc",
    [
        FileNotFoundError("/tmp/\udce9"),
        ValueError("bad \udce9 name"),
        EngineError("internal", "bad \udce9 name"),
        EngineError("internal", "Stopped.", {1}),
    ],
    ids=["a file name", "a value", "a sentence", "no text"],
)
def test_a_failure_is_told_whatever_its_text(root, exc):
    assert told(root, raises(exc)) == [("job.error", "internal")]


def test_an_end_event_keeps_what_utf_8_can_hold(root):
    async def run():
        srv = Engine(root)

        async def body(job):
            srv.emit("x.done", {"path": "/tmp/caf\udce9 café"}, job=job)

        srv.start_job(body)
        return await srv.end()

    assert asyncio.run(run()) == [("x.done", {"path": "/tmp/caf? café"})]


def test_a_job_whose_last_event_cannot_be_written_still_ends(root):
    def reports(srv):
        async def body(job):
            try:
                srv.emit("x.done", {"value": {1}}, job=job)
            except TypeError:
                srv.emit("x.error", {"code": "internal"}, job=job)

        return body

    def gives_up(srv):
        async def body(job):
            srv.emit("x.done", {"value": {1}}, job=job)

        return body

    assert told(root, reports) == [("x.error", "internal")]
    assert told(root, gives_up) == [("job.error", "internal")]


@pytest.mark.parametrize("value", ["\udce9", {1}], ids=["a lone surrogate", "a set"])
def test_a_second_end_is_dropped_whatever_it_holds(root, value):
    went_on = []

    def twice(srv):
        async def body(job):
            srv.emit("x.done", {}, job=job)
            srv.emit("x.error", {"value": value}, job=job)
            went_on.append(job)

        return body

    assert told(root, twice) == [("x.done", None)] and went_on == ["job-1"]


def test_a_request_is_answered_whatever_the_text(root, monkeypatch):
    def refuses(_ctx, _params):
        raise EngineError("not_found", "no \udce9", "\udce9")

    def fails(_ctx, _params):
        raise ValueError("\udce9")

    def odd(_ctx, _params):
        raise EngineError("not_found", "Gone.", {1})

    methods = {
        "refuses": refuses,
        "odd": odd,
        "fails": fails,
        "text": lambda _ctx, _params: {"name": "caf\udce9"},
        "no text": lambda _ctx, _params: {"name": {1}},
    }
    monkeypatch.setattr(server, "handlers", lambda: methods)

    async def run():
        srv = Engine(root)
        for name in methods:
            srv.on_line(json.dumps({"id": name, "method": name}).encode())
        await asyncio.wait_for(asyncio.gather(*srv._requests, return_exceptions=True), 10)
        return {m["id"]: m for m in await srv.said()}

    got = asyncio.run(run())
    assert got["text"]["result"] == {"name": "caf?"}
    codes = {name: got[name]["error"]["code"] for name in ("refuses", "odd", "fails", "no text") if name in got}
    assert codes == {"refuses": "not_found", "odd": "internal", "fails": "bad_request", "no text": "internal"}


def test_a_changed_list_of_voices_is_told_after_the_answer(root):
    async def run():
        srv = Engine(root)
        for n, (method, params) in enumerate(
            [
                ("voices.create", {"name": "Anna"}),
                ("voices.rename", {"id": "anna", "name": "Ben"}),
                ("voices.list", {}),
                ("voices.delete", {"id": "anna"}),
                ("voices.delete", {"id": "anna"}),
            ]
        ):
            srv.on_line(json.dumps({"id": n, "method": method, "params": params}).encode())
            await asyncio.wait_for(asyncio.gather(*srv._requests), 10)
        return [m.get("event") or (m["id"], "result" in m) for m in await srv.said()]

    told = "voices.changed"
    assert asyncio.run(run()) == [(0, True), told, (1, True), told, (2, True), (3, True), told, (4, False)]


@pytest.fixture
def recorded(root, monkeypatch):
    """The voice ``anna`` with two recordings, of which its sample is cut, and a clip for Polish."""
    monkeypatch.setattr(clone.CHATTERBOX, "_status", "idle")  # speaks Polish
    sound, ctx = bursts(root / "me.wav", 0.0005), types.SimpleNamespace(data_dir=str(root), runtime={})
    voices.voices_create(ctx, {"name": "Anna"})
    for part in (1, 2):
        store.dataset_add(ctx, {"voice_id": "anna", "part_index": part, "path": str(sound)})
    reference.add_reference(ctx, {"id": "anna", "language": "pl", "path": str(sound)})
    return sound


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("voices.set_reference", {"id": "anna", "part": 2, "start_s": 1.0, "end_s": 9.0}),
        ("voices.add_reference", {"id": "anna", "language": "pl"}),
        ("voices.remove_reference", {"id": "anna", "language": "pl"}),
        ("dataset.remove", {"voice_id": "anna", "part_index": 1}),
        ("dataset.clean", {"voice_id": "anna", "part_index": 1, "clean": False}),
    ],
)
def test_a_changed_sample_or_recording_of_a_voice_is_told_after_the_answer(root, recorded, method, params):
    async def run():
        srv = Engine(root)
        asked = {"id": 1, "client": "api", "method": method, "params": {"path": str(recorded), **params}}
        srv.on_line(json.dumps(asked).encode())
        await asyncio.wait_for(asyncio.gather(*srv._requests), 10)
        return [m.get("event") or "result" in m for m in await srv.said()]

    assert asyncio.run(run()) == [True, "voices.changed"]


def test_the_table_has_the_event_of_a_changed_voice_at_every_request_that_the_engine_tells_of():
    told = {method["name"] for method in TABLE["methods"] if "voices.changed" in method.get("events", ())}
    (form,) = [event for event in TABLE["events"] if event["name"] == "voices.changed"]
    assert told == server.CHANGE_VOICES == {name for name in told if name in form["description"]}


def delete_a_result(root):
    """Its path, and what the engine writes when the API asks for its deletion."""
    path = config.DataDir(root).outputs / "take.wav"
    path.touch()

    async def run():
        srv = Engine(root)
        asked = {"id": 1, "client": "api", "method": "outputs.delete", "params": {"path": str(path)}}
        srv.on_line(json.dumps(asked).encode())
        await asyncio.wait_for(asyncio.gather(*srv._requests), 10)
        return await srv.said()

    return str(path), asyncio.run(run())


def test_a_deleted_result_is_told_before_the_answer(root):
    path, said = delete_a_result(root)
    told = {"event": "outputs.deleted", "job": None, "data": {"paths": [path]}}
    assert said == [told, {"id": 1, "result": {"deleted": [path]}}]


def test_the_table_has_what_is_told_of_a_deleted_result(root):
    told = delete_a_result(root)[1][0]
    (form,) = [event for event in TABLE["events"] if event["name"] == told["event"]]
    assert (form["job"], form["data"]["required"], [*form["data"]["properties"]]) == (False, ["paths"], [*told["data"]])


def test_the_engine_knows_the_events_that_end_a_job():
    for event in TABLE["events"]:
        if event.get("job") and not event["name"].startswith("queue."):  # those are the API server's
            assert server.ends_job(event["name"]) == ends(event["name"]), event["name"]


def test_a_program_that_reads_its_input_may_be_slow_while_a_result_is_saved():
    slow = "import sys, time; data = sys.stdin.buffer.read(); time.sleep(0.3); sys.stdout.buffer.write(data)"
    done = asyncio.run(aio.finish_or_stop(aio.run_io(media._run, [sys.executable, "-c", slow], data=b"sound")))
    assert (done.returncode, done.stdout) == (0, b"sound")
