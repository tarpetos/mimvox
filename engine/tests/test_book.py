import asyncio
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
from functools import partial
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import accent, book, config, licensing, loudmark, media, narration, watermark
from mimvox_engine import audio_util as au
from mimvox_engine.backends import TtsBackend
from mimvox_engine.registry import EngineError
from mimvox_engine.workerproc import WorkerError

TEXT = ("The quick brown fox jumps over the lazy dog. " * 3 + "\n\n") * 3


class Crash(BaseException):
    pass


class Backend(TtsBackend):
    def count_tokens(self, s):
        return max(1, len(s) // 4)

    async def synthesize(self, seg, lang, ref, p):
        sr = 24000
        t = np.arange(int(sr * 0.4)) / sr
        x = 0.3 * np.sin(2 * np.pi * 180 * t) * (1 + 0.3 * np.sin(2 * np.pi * 3 * t))
        await asyncio.sleep(0)
        sf.write(p.out_path, x.astype(np.float32), sr)
        return p.out_path


class Ctx:
    def __init__(self, data_dir=""):
        self.data_dir = data_dir
        self.events = []

    def emit(self, event, data, job=None):
        self.events.append((event, data))

    def names(self, *wanted):
        return [e for e, _ in self.events if e in wanted]

    def chapters(self):
        return [d["index"] for e, d in self.events if e == "book.chapter"]


@pytest.fixture(autouse=True)
def no_quality_checks(monkeypatch):
    monkeypatch.setattr(book, "QUALITY_CHECKS", False)


@pytest.fixture
def data(tmp_path):
    (tmp_path / "tmp").mkdir(parents=True)
    return config.DataDir(tmp_path)


@pytest.fixture
def readable(monkeypatch):
    """No voice or model is installed here: a book is refused for neither."""

    async def readers(*_args):
        return {"narrator": voice()}, False

    monkeypatch.setattr(book, "_readers", readers)


def make(data, read_titles=False):
    settings = {"voice_id": "v", "language": "en", "read_titles": read_titles, "output_format": "wav", "m4b": False}
    chapters = [{"title": f"Chapter {i + 1}", "text": TEXT, "words": 30} for i in range(2)]
    return book._create(data, "Test Book", None, None, chapters, settings)["id"]


def voice(backend=None):
    return book._Voice(
        backend or Backend(),
        "en",
        "",
        "",
        "",
        0.0,
        None,
        accent.Choice("own", "auto", None),
        None,
        0.0,
        0.8,
        "fast",
        1.0,
        "wav",
        {},
    )


def run(data, bid, on_start=None, backend=None):
    """Runs the book job to its end; a ``Crash`` raised inside it is caught and recorded."""
    ctx = Ctx()

    async def main():
        job = f"job{time.time_ns()}"
        book._RUNNING[bid] = job
        task = asyncio.ensure_future(book._run(ctx, job, data, bid, {"narrator": voice(backend)}))
        if on_start:
            on_start(asyncio.get_running_loop(), task)
        try:
            await task
        except Crash:
            ctx.events.append(("crash", {}))

    asyncio.run(main())
    return ctx


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def chapters_on_disk(data, bid):
    b, st = book._load(data, bid)
    out = []
    for c, cs in zip(b["chapters"], st["chapters"]):
        f = Path(b["folder"]) / (c["file"] + ".wav")
        out.append((cs["status"], cs.get("segment"), cs.get("segments"), f.is_file()))
    return st["status"], out


def pause(task, bid, done=None):
    book._STOP[bid] = "pause"
    task.cancel()
    if done is not None:
        done.set()


def assert_finished(data, bid):
    status, chs = chapters_on_disk(data, bid)
    assert status == "done"
    assert all(s == "done" and file for s, _, _, file in chs)
    _, st = book._load(data, bid)
    assert all(Path(cs["segments_path"]).is_file() for cs in st["chapters"])


def test_reads_a_book(data):
    bid = make(data, read_titles=True)
    ctx = run(data, bid)
    assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
    assert ctx.chapters() == [0, 1]
    assert_finished(data, bid)
    b, st = book._load(data, bid)
    cs = st["chapters"][0]
    doc = read_json(cs["segments_path"])
    assert doc["path"] == cs["path"] and doc["chapter"] == 0 and doc["title"] == "Chapter 1"
    rows = doc["segments"]
    assert len(rows) == cs["segments"]
    assert rows[0] == {**rows[0], "kind": "title", "text": "Chapter 1", "start": narration.LEAD_MS / 1000}
    assert all("kind" not in r for r in rows[1:])
    assert all(a["end"] <= b["start"] for a, b in itertools.pairwise(rows))
    assert all(r["start"] < r["end"] <= doc["duration_s"] for r in rows)
    w, sr = sf.read(cs["path"])
    assert abs(len(w) / sr - doc["duration_s"]) < 1e-3
    assert book._chapter_rows(b, st)[1]["segments_path"] == st["chapters"][1]["segments_path"]


@pytest.mark.parametrize("name", ["omnivoice", "chatterbox"])
def test_every_segment_is_watermarked_and_every_chapter_tagged(data, marked, monkeypatch, name):
    monkeypatch.setattr(Backend, "name", name)
    bid = make(data)
    run(data, bid)
    _, st = book._load(data, bid)
    assert len(marked) == sum(cs["segments"] for cs in st["chapters"])
    for cs in st["chapters"]:
        with sf.SoundFile(cs["path"]) as f:
            assert f.comment == au.AI_TAG


class ShortOfRam(Backend):
    """Refuses the first ``fails`` segments the way the OmniVoice backend passes on the CPU worker's RAM check."""

    def __init__(self, permanent, fails):
        self.permanent, self.fails, self.calls = permanent, fails, 0

    async def synthesize(self, seg, lang, ref, p):
        self.calls += 1
        if self.calls <= self.fails:
            msg = "not enough memory (RAM) for speech on the processor" if self.permanent else "not enough free memory"
            try:
                raise WorkerError("no_memory", msg, permanent=self.permanent)
            except WorkerError as exc:
                raise EngineError("no_memory", f"OmniVoice: {msg}") from exc
        return await super().synthesize(seg, lang, ref, p)


def test_too_little_ram_in_all_ends_the_book_at_once(data, monkeypatch):
    monkeypatch.setattr(book, "MEMORY_RETRY_WAIT_S", (0.0,) * 4)
    bid = make(data)
    backend = ShortOfRam(permanent=True, fails=10**6)
    ctx = run(data, bid, backend=backend)
    assert ctx.names("book.done", "book.paused", "book.error") == ["book.error"]
    err = next(d for e, d in ctx.events if e == "book.error")
    assert err["code"] == "no_memory" and "for speech on the processor" in err["message"]
    assert not [d for e, d in ctx.events if e == "book.progress" and d.get("stage") == "memory"]
    assert backend.calls == 1
    assert book._load(data, bid)[1]["error"]["code"] == "no_memory"


def test_a_full_ram_still_waits_in_the_memory_stage(data, monkeypatch):
    monkeypatch.setattr(book, "MEMORY_RETRY_WAIT_S", (0.0,) * 4)
    bid = make(data)
    ctx = run(data, bid, backend=ShortOfRam(permanent=False, fails=1))
    assert [d for e, d in ctx.events if e == "book.progress" and d.get("stage") == "memory"]
    assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
    assert_finished(data, bid)


def test_crash_after_the_last_commit_then_resume_finishes_the_chapter(data, monkeypatch):
    bid = make(data)
    real = book._finish_chapter

    def crash(*args):
        raise Crash

    monkeypatch.setattr(book, "_finish_chapter", crash)
    first = run(data, bid)
    assert first.names("crash") == ["crash"]
    status, chs = chapters_on_disk(data, bid)
    assert status == "running" and chs[0][0] == "partial" and chs[0][1] == chs[0][2] and not chs[0][3]
    assert book.summary(data, *book._load(data, bid))["interrupted"] is True

    monkeypatch.setattr(book, "_finish_chapter", real)
    second = run(data, bid)
    assert second.names("book.done", "book.paused", "book.error") == ["book.done"]
    assert second.chapters() == [0, 1]
    assert_finished(data, bid)


def test_pause_after_the_last_commit_then_resume(data, monkeypatch):
    bid = make(data)
    real = book._commit
    holder = {}

    def commit_then_pause(d, b, st, k, i, *rest):
        out = real(d, b, st, k, i, *rest)
        if k == 0 and i == st["chapters"][0]["segments"] - 1:
            holder["loop"].call_soon_threadsafe(pause, holder["task"], b)
        return out

    monkeypatch.setattr(book, "_commit", commit_then_pause)
    first = run(data, bid, lambda loop, task: holder.update(loop=loop, task=task))
    assert first.names("book.done", "book.paused", "book.error") == ["book.paused"]
    assert first.chapters() == []
    status, chs = chapters_on_disk(data, bid)
    assert status == "paused" and chs[0][0] == "partial" and chs[0][1] == chs[0][2] and not chs[0][3]

    monkeypatch.setattr(book, "_commit", real)
    second = run(data, bid)
    assert second.chapters() == [0, 1]
    assert_finished(data, bid)


def test_pause_while_the_chapter_file_is_written(data, monkeypatch):
    bid = make(data)
    real = book._finish_chapter
    holder, order = {}, []
    canceled = threading.Event()

    def finish_with_pause(d, b, bk, st, k, fmt):
        if k == 0:
            holder["loop"].call_soon_threadsafe(pause, holder["task"], b, canceled)
            assert canceled.wait(10)
        out = real(d, b, bk, st, k, fmt)
        order.append("finished")
        return out

    monkeypatch.setattr(book, "_finish_chapter", finish_with_pause)
    first = run(data, bid, lambda loop, task: holder.update(loop=loop, task=task))
    order += first.names("book.chapter", "book.paused")
    assert order == ["finished", "book.chapter", "book.paused"]
    status, chs = chapters_on_disk(data, bid)
    assert status == "paused" and chs[0][0] == "done" and chs[0][3] and chs[1][0] != "done"

    monkeypatch.setattr(book, "_finish_chapter", real)
    second = run(data, bid)
    assert second.chapters() == [1]
    assert_finished(data, bid)


def test_pause_while_a_segment_is_committed(data, monkeypatch):
    bid = make(data)
    real = book._commit
    holder, order = {}, []
    canceled = threading.Event()

    def commit_with_pause(d, b, st, k, i, *rest):
        if k == 0 and i == 1:
            holder["loop"].call_soon_threadsafe(pause, holder["task"], b, canceled)
            assert canceled.wait(10)
        out = real(d, b, st, k, i, *rest)
        if k == 0 and i == 1:
            order.append("committed")
        return out

    monkeypatch.setattr(book, "_commit", commit_with_pause)
    first = run(data, bid, lambda loop, task: holder.update(loop=loop, task=task))
    order += first.names("book.paused")
    assert order == ["committed", "book.paused"]
    _, chs = chapters_on_disk(data, bid)
    assert chs[0][:2] == ("partial", 2)

    monkeypatch.setattr(book, "_commit", real)
    run(data, bid)
    assert_finished(data, bid)


def test_a_finished_chapter_tells_how_many_are_left(data, readable):
    bid = make(data)

    def left(ctx):
        return [d["chapters_left"] for e, d in ctx.events if e == "book.chapter"]

    assert left(run(data, bid)) == [1, 0]
    asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": [0]}))
    assert left(run(data, bid)) == [0]


def test_reread_and_cancel_remove_the_timing_file(data, readable):
    bid = make(data)
    run(data, bid)
    _, st = book._load(data, bid)
    first, second = (cs["segments_path"] for cs in st["chapters"])
    ctx = Ctx(data.root)
    out = asyncio.run(book.book_reread(ctx, {"id": bid, "chapters": [0]}))
    assert out["chapter_list"][0]["segments_path"] is None
    assert not Path(first).exists() and not Path(st["chapters"][0]["path"]).exists()
    assert Path(second).is_file()

    book._write_json(first, {})
    asyncio.run(book.book_cancel(ctx, {"id": bid}))
    assert not Path(first).exists() and Path(second).is_file()
    _, st = book._load(data, bid)
    assert st["status"] == "cancelled" and st["chapters"][1]["status"] == "done"


def test_audio_of_a_canceled_read_does_not_count_in_the_next(data, monkeypatch, readable):
    bid = make(data)
    paused_after(data, monkeypatch, bid, 0, segment=2)
    b, st = book._load(data, bid)
    first = book.summary(data, b, st)
    assert first["audio_s"] > 0

    asyncio.run(book.book_cancel(Ctx(data.root), {"id": bid}))
    told = book.summary(data, *book._load(data, bid))
    assert (told["percent"], told["audio_s"], told["elapsed_s"], told["est_audio_s"]) == (0.0, 0.0, 0.0, None)

    paused_after(data, monkeypatch, bid, 0, segment=2)
    again = book.summary(data, *book._load(data, bid))
    assert (again["audio_s"], again["est_audio_s"]) == pytest.approx((first["audio_s"], first["est_audio_s"]), abs=0.1)


def commit_chapter(data, bid, state, k, segs, lengths, rng):
    book._write_json(book._segs_path(data, bid, k), {"segments": [list(s) for s in segs]})
    state["chapters"][k].update(status="partial", segments=len(segs))
    for i, (text, pause_ms, kind) in enumerate(segs):
        x = (np.sign(rng.standard_normal(lengths[i])) * 0.3).astype(np.float32)
        stat = {"i": i, "kind": kind, "pause_ms": pause_ms, "chars": len(text), "dur": round(len(x) / book.SR, 3)}
        book._commit(data, bid, state, k, i, x, pause_ms, len(text), 0.1, stat)


def test_segment_timing_matches_the_audio(tmp_path):
    data = types.SimpleNamespace(root=tmp_path, outputs=tmp_path / "outputs")
    bid = "b1"
    bk = {
        "id": bid,
        "title": "T",
        "folder": str(tmp_path / "out"),
        "settings": {"read_titles": True},
        "chapters": [
            {"title": "Chapter One", "text": "x", "file": "01 - One"},
            {"title": "Two", "text": "y", "file": "02 - Two"},
        ],
    }
    (tmp_path / "books" / bid / "work").mkdir(parents=True)
    state = book._new_state(bk)
    rng = np.random.default_rng(1)
    segs = [
        ("Chapter One.", 1200, "title"),
        ("First sentence here.", 440, "sentence"),
        ("A clause,", 220, "clause"),
        ("Last one.", 700, "end"),
    ]
    commit_chapter(data, bid, state, 0, segs, [30001, 51234, 17777, 40000], rng)
    path = book._finish_chapter(data, bid, bk, state, 0, "wav")

    cs = state["chapters"][0]
    assert Path(cs["segments_path"]) == book._timing_path(data, bid, 0)
    assert not book._segs_path(data, bid, 0).exists()
    doc = read_json(cs["segments_path"])
    assert doc["path"] == str(path) and doc["chapter"] == 0
    assert [r.get("kind") for r in doc["segments"]] == ["title", None, None, None]
    assert [r["text"] for r in doc["segments"]] == ["Chapter One", "First sentence here.", "A clause,", "Last one."]
    assert doc["segments"][0]["start"] == narration.LEAD_MS / 1000

    w, sr = sf.read(path)
    assert sr == book.SR and abs(len(w) / sr - doc["duration_s"]) < 1e-3
    ms = sr // 1000 + 1
    edges = [0] + [x for r in doc["segments"] for x in (round(r["start"] * sr), round(r["end"] * sr))] + [len(w)]
    for j in range(0, len(edges), 2):
        a, b = edges[j], edges[j + 1]
        assert not np.any(w[a + (ms if j else 0) : max(a, b - ms)]), ("silence expected", j)
    for j in range(1, len(edges) - 1, 2):
        a, b = edges[j], edges[j + 1]
        assert np.all(w[a + ms : b - ms] != 0), ("speech expected", j)
        assert w[a - ms] == 0 and w[a + ms] != 0 and w[b + ms] == 0 and w[b - ms] != 0

    commit_chapter(
        data,
        bid,
        state,
        1,
        [("A very long", 220, "clause"), ("title.", 1200, "title"), ("Body.", 700, "end")],
        [9000, 9000, 9000],
        rng,
    )
    book._finish_chapter(data, bid, bk, state, 1, "wav")
    doc = read_json(state["chapters"][1]["segments_path"])
    assert [r.get("kind") for r in doc["segments"]] == ["title", "title", None]
    assert doc["segments"][0]["text"] == "A very long"


def test_timeline_needs_every_stat():
    assert book.timeline([["a", 440, "end"]], [], 3.0) is None
    assert book.timeline([["a", 440, "end"]], [{"i": 0, "at": 1.6, "dur": 1.0}], 3.0) == [
        {"text": "a", "start": 1.6, "end": 2.6}
    ]
    assert book.timeline([["a", 440, "end"]], [{"i": 0, "at": 1.6, "dur": 9.0}], 3.0)[0]["end"] == 3.0


@pytest.fixture
def starts(monkeypatch):
    calls = []

    async def fake_voice(ctx, data, st):
        await asyncio.sleep(0)
        return voice()

    def fake_start(ctx, data, bid, *_args):
        job = f"job{len(calls) + 1}"
        calls.append(bid)
        book._RUNNING[bid] = job
        return job

    monkeypatch.setattr(book.tts, "speech_language", lambda params, key="language": ("en", Backend()))
    monkeypatch.setattr(book, "_voice", fake_voice)
    monkeypatch.setattr(book, "_start", fake_start)
    yield calls
    book._RUNNING.clear()


def start(data, ref=None, n=2, **params):
    chapters = [{"title": f"Chapter {i + 1}", "text": TEXT} for i in range(n)]
    p = {"title": "Test Book", "voice_id": "v", "language": "en", "chapters": chapters, **params}
    if ref is not None:
        p["ref"] = ref
    return asyncio.run(book.book_start(Ctx(data.root), p))


def books(data):
    return asyncio.run(book.book_list(Ctx(data.root), {}))["books"]


def test_a_book_tells_the_model_it_keeps(data):
    book._create(data, "Test", None, None, [], {"voice_id": "v", "language": "en", "model": "voxcpm"})
    assert [b["model"] for b in books(data)] == ["voxcpm"]


def set_status(data, bid, status):
    _, st = book._load(data, bid)
    st["status"] = status
    book._save_state(data, bid, st)


def test_start_with_a_ref_stores_it(data, starts):
    out = start(data, "pub-1")
    assert out["ref"] == "pub-1" and out["existing"] is False and out["status"] == "running"
    assert starts == [out["id"]]
    assert read_json(book.book_dir(data, out["id"]) / "book.json")["ref"] == "pub-1"
    assert [b["ref"] for b in books(data)] == ["pub-1"]
    assert asyncio.run(book.book_get(Ctx(data.root), {"id": out["id"]}))["ref"] == "pub-1"


def test_start_without_a_ref_always_creates(data, starts):
    first, second = start(data), start(data)
    assert first["id"] != second["id"] and first["ref"] is None
    assert len(books(data)) == 2 and all(b["ref"] is None for b in books(data))


def test_start_with_the_ref_of_a_running_book_returns_its_job(data, starts):
    first = start(data, "pub-1")
    again = start(data, "pub-1")
    assert again["id"] == first["id"] and again["job"] == first["job"]
    assert again["existing"] is True and again["status"] == "running" and "accent" not in again
    assert starts == [first["id"]] and len(books(data)) == 1


@pytest.mark.parametrize("status", ["paused", "new", "running", "error", "cancelled"])
def test_start_with_the_ref_of_a_stopped_book_resumes_it(data, starts, status):
    first = start(data, "pub-1")
    book._RUNNING.clear()
    set_status(data, first["id"], status)  # "running" without a job: interrupted
    again = start(data, "pub-1", n=1)
    assert again["id"] == first["id"] and again["existing"] is True and again["status"] == "running"
    assert again["job"] == "job2" and starts == [first["id"], first["id"]]
    assert again["chapters"] == 2 and again["accent"] == "own"
    assert len(books(data)) == 1


def test_start_with_the_ref_of_a_finished_book_starts_nothing(data, starts):
    first = start(data, "pub-1")
    book._RUNNING.clear()
    set_status(data, first["id"], "done")
    again = start(data, "pub-1")
    assert again == {
        "id": first["id"],
        "folder": first["folder"],
        "chapters": 2,
        "words": first["words"],
        "ref": "pub-1",
        "licence": None,
        "existing": True,
        "job": None,
        "status": "done",
    }
    assert starts == [first["id"]] and len(books(data)) == 1


def test_start_with_the_ref_of_a_book_that_finishes_during_the_read(data, starts, monkeypatch):
    first = start(data, "pub-1")
    set_status(data, first["id"], "running")
    load, finished = book._load, []

    def load_while_it_finishes(data, bid):
        out = load(data, bid)
        if not finished:
            finished.append(bid)
            _, st = load(data, bid)
            st["status"] = "done"
            book._save_state(data, bid, st)
            book._RUNNING.pop(bid)
        return out

    monkeypatch.setattr(book, "_load", load_while_it_finishes)
    again = start(data, "pub-1")
    assert again["status"] == "done" and again["job"] is None
    assert starts == [first["id"]]


def test_no_start_while_a_book_is_reread(data, monkeypatch):
    bid = make(data)
    entered, go = threading.Event(), threading.Event()
    reread = book._reread

    def slow_reread(*args):
        entered.set()
        go.wait(5)
        reread(*args)

    async def fake_voice(ctx, data, st):
        return voice()

    monkeypatch.setattr(book, "_reread", slow_reread)
    monkeypatch.setattr(book, "_voice", fake_voice)
    monkeypatch.setattr(book.tts, "start_exclusive", lambda ctx, fn, msg, holder: "job1")
    ctx = Ctx(data.root)

    async def main():
        rereading = asyncio.ensure_future(book.book_reread(ctx, {"id": bid, "chapters": [0]}))
        await asyncio.to_thread(entered.wait, 5)
        try:
            for method in (book.book_resume, book.book_reread):
                with pytest.raises(book.EngineError) as e:
                    await method(ctx, {"id": bid})
                assert e.value.code == "busy"
        finally:
            go.set()
            await rereading
        return await book.book_resume(ctx, {"id": bid})

    try:
        assert asyncio.run(main())["job"] == "job1"
    finally:
        book._RUNNING.clear()


def test_another_ref_with_other_chapters_is_another_book(data, starts):
    first = start(data, "pc-a", n=3)
    book._RUNNING.clear()
    set_status(data, first["id"], "paused")
    taken = start(data, "pc-b", n=1)
    assert taken["id"] != first["id"] and taken["existing"] is False and taken["chapters"] == 1
    assert sorted((b["ref"], b["chapters"]) for b in books(data)) == [("pc-a", 3), ("pc-b", 1)]
    book._RUNNING.clear()
    again = start(data, "pc-a", n=1)
    assert again["id"] == first["id"] and again["chapters"] == 3


def test_the_same_ref_twice_at_once_starts_one_book(data, starts):
    chapters = [{"title": "One", "text": TEXT}]
    p = {"title": "T", "voice_id": "v", "language": "en", "chapters": chapters, "ref": "pub-1"}

    async def both():
        return await asyncio.gather(
            *(book.book_start(Ctx(data.root), dict(p)) for _ in range(2)), return_exceptions=True
        )

    a, b = asyncio.run(both())
    assert isinstance(a, dict) and isinstance(b, book.EngineError) and b.code == "busy"
    assert len(books(data)) == 1 and start(data, "pub-1")["id"] == a["id"]


@pytest.mark.parametrize("ref", ["", "  ", 5, ["x"]])
def test_a_bad_ref_is_refused(data, starts, ref):
    with pytest.raises(book.EngineError) as e:
        start(data, ref)
    assert e.value.code == "bad_request" and books(data) == []


class JobCtx(Ctx):
    runtime: dict = {}  # noqa: RUF012

    def __init__(self, data_dir):
        super().__init__(data_dir)
        self.jobs = []

    def start_job(self, body):
        job = f"job{len(self.jobs) + 1}"
        self.jobs.append(asyncio.ensure_future(body(job)))
        return job


def move_runtime():
    spec = importlib.util.spec_from_file_location(
        "book_move_runtime", Path(__file__).parents[2] / "tools" / "setup" / "move_runtime.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("same_volume", [True, False], ids=["rename", "copy"])
def test_a_book_of_0_10_5_is_read_again_after_the_data_folder_moved(tmp_path, monkeypatch, same_volume):
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "tmp").mkdir(parents=True)
    data = config.DataDir(old)
    bid = make(data)
    run(data, bid)
    b, st = book._load(data, bid)
    (Path(b["folder"]) / "Test Book.m4b").write_bytes(b"m4b")
    st["m4b"] = str(Path(b["folder"]) / "Test Book.m4b")
    for name, doc in (("book.json", b), ("state.json", st)):  # every path in full, as 0.10.5 wrote them
        book._write_json(book.book_dir(data, bid) / name, doc)

    mv = move_runtime()
    mv.move_files(old, new, resume=False, same_volume=same_volume, force=True)
    (new / mv.MARKER).unlink()
    if old.exists():
        mv.remove_tree(old)

    async def fake_voice(ctx, data, st, voice_id=None):
        return voice()

    monkeypatch.setattr(book, "_voice", fake_voice)
    ctx = JobCtx(str(new))

    async def main():
        again = await book.book_reread(ctx, {"id": bid, "chapters": [0]})
        resumed = await book.book_resume(ctx, {"id": bid})
        await asyncio.gather(*ctx.jobs)
        return again, resumed

    try:
        again, resumed = asyncio.run(main())
    finally:
        book._RUNNING.clear()
    moved = config.DataDir(new)
    b, st = book._load(moved, bid)
    assert again["chapter_list"][0]["path"] is None and again["m4b"] is None
    assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
    assert resumed["folder"] == b["folder"] and Path(b["folder"]).parent == new / "outputs" / "books"
    assert st["status"] == "done" and st["m4b"] is None
    assert all(Path(cs[key]).is_file() for cs in st["chapters"] for key in ("path", "segments_path"))
    assert all(Path(cs[key]).is_relative_to(new) for cs in st["chapters"] for key in ("path", "segments_path"))
    assert not (Path(b["folder"]) / "Test Book.m4b").exists()
    assert not old.exists()
    assert str(tmp_path) not in (book.book_dir(moved, bid) / "state.json").read_text(encoding="utf-8")


def chapter_tags(data, bid):
    b, st = book._load(data, bid)
    with sf.SoundFile(Path(b["folder"]) / (b["chapters"][0]["file"] + ".wav")) as f:
        return f.comment, st["chapters"][0]["licence"]


@pytest.mark.parametrize(
    ("before", "after"), [(None, 427193), (427193, None), (427193, 11), (427193, 427193), (None, None)]
)
def test_a_resumed_chapter_keeps_the_license_its_speech_was_made_under(data, monkeypatch, before, after):
    bid = make(data)
    real = book._finish_chapter

    def crash(*args):
        raise Crash

    licensing.load(before)
    monkeypatch.setattr(book, "_finish_chapter", crash)
    assert run(data, bid).names("crash") == ["crash"]
    monkeypatch.setattr(book, "_finish_chapter", real)
    licensing.load(after)
    run(data, bid)
    assert chapter_tags(data, bid) == (au.ai_tag(before or 0), licensing.read_label(before))


PAIR = "MVX-0000011, MVX-0427193"


@pytest.mark.parametrize(
    ("first", "second", "label"), [(None, 427193, None), (427193, None, None), (427193, 11, PAIR), (11, 427193, PAIR)]
)
def test_a_chapter_made_under_two_licenses_names_both_and_is_personal_with_a_personal_part(
    data, monkeypatch, first, second, label
):
    bid = make(data)
    real = book._commit

    def switch(d, b, st, k, i, *rest):
        out = real(d, b, st, k, i, *rest)
        licensing.load(second)
        return out

    licensing.load(first)
    monkeypatch.setattr(book, "_commit", switch)
    run(data, bid)
    tag = f"AI-generated with Mimvox, licences {label}" if label else au.AI_TAG
    assert chapter_tags(data, bid) == (tag, label)


def test_a_book_finished_under_another_license_is_licensed_and_exported(data, tmp_path, monkeypatch):
    if not (media.ffmpeg_path() and media.ffprobe_path()):
        pytest.skip("needs ffmpeg")
    monkeypatch.setattr(loudmark, "_TEMPOS", [])
    bid = make(data)
    real = book._commit

    def switch(d, b, st, k, i, *rest):
        out = real(d, b, st, k, i, *rest)
        licensing.load(12)
        return out

    licensing.load(11)
    monkeypatch.setattr(book, "_commit", switch)
    run(data, bid)
    b, st = book._load(data, bid)
    assert {cs["licence"] for cs in st["chapters"]} == {"MVX-0000011, MVX-0000012", "MVX-0000012"}
    m4b = book._make_m4b(data, bid, b, st)
    tag = "AI-generated with Mimvox, licences MVX-0000011, MVX-0000012"
    for source in (st["chapters"][0]["path"], m4b):
        assert media.own_tag(source) == tag
        out = media.audio_export(
            JobCtx(str(data.root)), {"path": str(source), "format": "flac", "dest": str(tmp_path / "a.flac")}
        )
        assert media.own_tag(out["path"]) == tag
        found = watermark._check(Path(source), threading.Event(), lambda *_: None)
        assert (found["found"], found["readable"], found["licence"]) == (True, False, None)
        assert found["tag"] == "MVX-0000011, MVX-0000012"
    assert media.joined_tag(cs["path"] for cs in st["chapters"]) == tag


def test_a_book_from_before_the_license_reads_as_personal(data):
    bid = make(data)
    run(data, bid)
    st = book._load(data, bid)[1]
    for cs in st["chapters"]:
        cs.pop("licence")
    assert book._chapters_licenses(st) == ()


def test_the_picked_readings_are_spoken_and_the_text_keeps_its_digits(data, monkeypatch):
    def pieces(text, _):
        parts = [p for p in re.split("(3)", text) if p]
        return [book.normox.Piece("THREE", p) if p == "3" else book.normox.Piece(p) for p in parts]

    monkeypatch.setattr(book.normox, "pieces", pieces)
    monkeypatch.setattr(book.normox, "languages", lambda: ["en"])
    text = "From 3 to 7 it was open.\n\nOn day 3 it rained."
    pick = {"before": "From ", "was": "3", "after": " to 7 it was open.", "said": "third"}
    title = {"before": "Part ", "was": "3", "after": "", "said": "the third"}
    settings = {"language": "en", "read_titles": True, "readings": [pick, title]}
    chapters = [{"title": "Part 3", "text": text, "words": 11}]
    bid = book._create(data, "Test", None, None, chapters, {**settings, "voice_id": "v", "output_format": "wav"})["id"]
    b, st = book._load(data, bid)
    segs = book._prepare_chapter(data, bid, 0, b, st, len, read=partial(book.normox.read, lang="en"))
    assert [s[0] for s in segs] == ["Part the third.", "From third to 7 it was open.", "On day THREE it rained."]
    assert book._load(data, bid)[0]["chapters"][0]["text"] == text
    st["chapters"][0].clear()
    off = book._prepare_chapter(data, bid, 0, b, st, len)
    assert [s[0] for s in off] == ["Part 3.", "From 3 to 7 it was open.", "On day 3 it rained."]


def spoken_numbers(monkeypatch):
    def pieces(text, _):
        parts = [p for p in re.split(r"(\d+)", text) if p]
        return [book.normox.Piece(f"<{p}>", p) if p.isdigit() else book.normox.Piece(p) for p in parts]

    monkeypatch.setattr(book.normox, "pieces", pieces)
    monkeypatch.setattr(book.normox, "languages", lambda: ["uk"])


def picks_of(text, *said):
    """A pick for each number of a text, in order; None leaves it to Normox."""
    around, picks = book.normox._AROUND, []
    for par in text.split("\n\n"):
        for m in re.finditer(r"\d+", par):
            before, after = par[max(0, m.start() - around) : m.start()], par[m.end() : m.end() + around]
            picks.append({"before": before, "was": m.group(), "after": after})
    return [{**p, "said": s} for p, s in zip(picks, said, strict=True) if s]


def numbers_book(data, text, picks=()):
    settings = {
        "language": "uk",
        "read_titles": False,
        "readings": list(picks),
        "voice_id": "v",
        "output_format": "wav",
    }
    chapters = [{"title": "Один", "text": text, "words": 9}]
    return book._create(data, "Test", None, None, chapters, settings)["id"]


def prepared(data, bid, roles=None):
    b, st = book._load(data, bid)
    segs = book._prepare_chapter(data, bid, 0, b, st, len, roles, read=partial(book.normox.read, lang="uk"))
    return [s[0] for s in segs]


@pytest.mark.parametrize(
    ("line", "remark", "said", "want"),
    [
        (
            "— Прийду до 7, — тихо сказав він. — А потім поїду до 12.",
            "тихо сказав він",
            (None, "дванадцятої"),
            ["Прийду до <7>,", "тихо сказав він", "А потім поїду до дванадцятої."],
        ),
        ("— О 5-й? — перепитав він. — О 5-й?", "перепитав він", ("А", "Б"), ["О А-й?", "перепитав він", "О Б-й?"]),
        (
            "— До 7? — спитав він. — Ні, до 8. — До 7?",
            "спитав він",
            ("А", None, None),
            ["До А?", "спитав він", "Ні, до <8>. До <7>?"],
        ),
    ],
)
def test_a_pick_reaches_its_place_in_a_line_cut_for_two_voices(data, monkeypatch, line, remark, said, want):
    spoken_numbers(monkeypatch)
    bid = numbers_book(data, line, picks_of(line, *said))
    assert " ".join(prepared(data, bid, {"roles": {"0": "m"}, "remarks": {"0": [remark]}})) == " ".join(want)


def test_a_pick_made_in_a_pause_reaches_what_is_not_spoken_yet(data, monkeypatch):
    spoken_numbers(monkeypatch)
    text = "Було 1. Стало 2.\n\nПотім 3.\n\nІ 4."
    bid = numbers_book(data, text)
    assert prepared(data, bid) == ["Було <1>. Стало <2>.", "Потім <3>.", "І <4>."]

    def pick(*said):
        asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "readings": picks_of(text, *said)}))
        return prepared(data, bid)

    assert pick("А", None, None, None)[0] == "Було А. Стало <2>.", "nothing is spoken yet"
    st = book._load(data, bid)[1]
    book._commit(data, bid, st, 0, 0, np.zeros(2400, dtype=np.float32), 0, 5, 0.1, {"i": 0})
    before = book._load(data, bid)[1]["chapters"][0]
    assert pick("Я", None, "В", "Г") == ["Було А. Стало <2>.", "Потім В.", "І Г."]
    after = book._load(data, bid)[1]["chapters"][0]
    assert {k: after[k] for k in ("segment", "bytes", "stats")} == {k: before[k] for k in ("segment", "bytes", "stats")}
    assert pick("Я", None, None, "Г") == ["Було А. Стало <2>.", "Потім <3>.", "І Г."]


@pytest.mark.parametrize("first", [True, False])
def test_a_pick_reaches_a_chapter_begun_before_the_titles_were_switched(data, monkeypatch, first):
    spoken_numbers(monkeypatch)
    text = "Було 1.\n\nПотім 3.\n\nІ 4."
    bid = numbers_book(data, text)
    ctx = Ctx(data.root)
    asyncio.run(book.book_settings(ctx, {"id": bid, "read_titles": first}))
    begun = prepared(data, bid)
    assert len(begun) == 3 + first
    st = book._load(data, bid)[1]
    for i in range(1 + first):
        book._commit(data, bid, st, 0, i, np.zeros(2400, dtype=np.float32), 0, 5, 0.1, {"i": i})
    picks = picks_of(text, "А", "В", None)
    asyncio.run(book.book_settings(ctx, {"id": bid, "read_titles": not first, "readings": picks}))
    assert prepared(data, bid) == [*begun[: 1 + first], "Потім В.", "І <4>."]


def test_a_chapter_begun_by_an_older_version_goes_on_with_its_words(data, monkeypatch):
    spoken_numbers(monkeypatch)
    text = "Було 1.\n\nПотім 3."
    bid = numbers_book(data, text)
    prepared(data, bid)
    st = book._load(data, bid)[1]
    book._commit(data, bid, st, 0, 0, np.zeros(2400, dtype=np.float32), 0, 5, 0.1, {"i": 0})
    path = book._segs_path(data, bid, 0)
    path.write_text(
        json.dumps({"segments": json.loads(path.read_text(encoding="utf-8"))["segments"]}), encoding="utf-8"
    )
    asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "readings": picks_of(text, None, "В")}))
    assert prepared(data, bid) == ["Було <1>.", "Потім <3>."]


def test_readings_are_a_setting_of_the_book(data):
    bid = make(data)
    picks = [{"before": "", "was": "5", "after": "", "said": "five"}]
    asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "readings": picks}))
    assert book._load(data, bid)[0]["settings"]["readings"] == picks
    asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "m4b": True}))
    assert book._load(data, bid)[0]["settings"]["readings"] == picks


def test_unsure_places_of_a_chapter_and_its_title(monkeypatch):
    piece = book.normox.Piece

    def pieces(line, _):
        head, digit, tail = line.partition("7")
        return [piece(head), piece("seventh", digit, False, ("seven",)), piece(tail)] if digit else [piece(line)]

    monkeypatch.setattr(book.normox, "pieces", pieces)
    monkeypatch.setattr(book.normox, "languages", lambda: ["en"])
    monkeypatch.setattr(book.normox, "MODELS", {})
    ask = {"text": "It is  7 now.", "language": "en", "title": "Part 7"}
    found = asyncio.run(book.book_unsure(Ctx(), ask))["places"]
    said = {"said": "seventh", "others": ["seven"]}
    assert found == [
        {"before": "Part ", "was": "7", "after": "", **said, "title": True},
        {"before": "It is ", "was": "7", "after": " now.", **said},
    ]
    assert len(asyncio.run(book.book_unsure(Ctx(), {**ask, "text": "Part 7\n\nHello."}))["places"]) == 1


def test_a_title_is_read_as_it_stands_before_its_full_stop_is_added():
    seen = []
    segs = narration.voiced_segments(
        "Part 3", "It rained.", len, read=lambda s: seen.append(s) or s.replace("3", "three")
    )
    assert seen == ["Part 3", "It rained."]
    assert segs[0][0] == "Part three."


def test_the_percentage_of_a_chapter_is_the_part_already_spoken():
    book_ = {"chapters": [{"chars": 100}, {"chars": 100}]}
    half = {"status": "partial", "chars_done": 150, "chars_spoken": 300}
    assert book._totals(book_, {"chapters": [half, {}]})["percent"] == 25.0
    assert book._totals(book_, {"chapters": [{**half, "chars_done": 310}, {}]})["percent"] == 50.0
    # A chapter begun by a version that did not record it.
    assert book._totals(book_, {"chapters": [{"status": "partial", "chars_done": 50}, {}]})["percent"] == 25.0


def of(n, title=None, number=True):
    return {"title": title or f"Part {n}", "text": f"The words of chapter {n}."} | ({"number": n} if number else {})


def begin(data, chapters, **params):
    settings = {"voice_id": "v", "language": "en", "read_titles": False, "output_format": "wav", "m4b": False}
    rows = book._clean_chapters(chapters)
    return book._create(data, "Test Book", None, None, rows, settings, **params)["id"]


def add(data, bid, chapters, **params):
    return asyncio.run(book.book_add(Ctx(data.root), {"id": bid, "chapters": chapters, **params}))


def names(data, bid):
    return [Path(cs["path"]).name for cs in book._load(data, bid)[1]["chapters"]]


@pytest.fixture
def joined(monkeypatch):
    """The chapters of the M4B, by the number in their texts."""

    def order(data, bid):
        b, st = book._load(data, bid)
        text_of = {
            cs["path"]: re.search(r"chapter (\w+)", c["text"])[1] for c, cs in zip(b["chapters"], st["chapters"])
        }
        found = []

        def join(cmd, *_):
            lines = Path(cmd[cmd.index("-i") + 1]).read_text(encoding="utf-8").splitlines()
            names = [text_of[line[6:-1]] for line in lines]
            found.extend(int(name) if name.isdigit() else name for name in names)
            return 1, b""

        monkeypatch.setattr(book, "_ffmpeg_with_progress", join)
        monkeypatch.setattr(book.media, "ffmpeg_path", lambda: "ffmpeg")
        monkeypatch.setattr(book.media, "_ffmpeg_lists", lambda: (None, None, {"aac"}, None))
        book._make_m4b(data, bid, b, st)
        return found

    return order


def test_a_book_begun_in_the_middle_plays_in_the_files_order(data, joined):
    bid = begin(data, [of(3), of(5)])
    run(data, bid)
    add(data, bid, [of(1), of(2), of(4), of(6)])
    run(data, bid)
    assert joined(data, bid) == [1, 2, 3, 4, 5, 6]
    assert sorted(names(data, bid)) == [f"{n:02d} - Part {n}.wav" for n in range(1, 7)]


@pytest.mark.parametrize("title", [("Intro", "Intro"), ("Intro", "INTRO"), ("Caf\u00e9", "Cafe\u0301")])
def test_a_chapter_added_to_an_old_book_leaves_the_other_files_alone(data, joined, title):
    bid = begin(data, [of(3, title[0], number=False), of(5, number=False)])
    run(data, bid)
    before = {name: (Path(book._load(data, bid)[0]["folder"]) / name).stat() for name in names(data, bid)}
    add(data, bid, [of(1, title[1]), of(2), of(4), of(6)])
    run(data, bid)
    after = names(data, bid)
    assert len({book._same_name(name) for name in after}) == 6, after
    folder = Path(book._load(data, bid)[0]["folder"])
    assert all((folder / name).stat().st_mtime_ns == was.st_mtime_ns for name, was in before.items())
    assert after[:2] == list(before), "no file is renamed"
    assert sorted(joined(data, bid)) == [1, 2, 3, 4, 5, 6]


def old_book(data):
    """Chapters 3 and 5 without places, then the others with them, as earlier versions made it."""
    bid = begin(data, [of(3, number=False), of(5, number=False)])
    run(data, bid)
    add(data, bid, [of(n, number=False) for n in PLACES[2:]])
    as_in_0_13_3(data, bid, [None, None, *PLACES[2:]])
    return bid


def as_in_0_13_3(data, bid, numbers):
    """The book's file as that version writes it."""
    b, _ = book._load(data, bid)
    b.pop("unread", None)
    for n, c in zip(numbers, b["chapters"]):
        del c["listed"]
        c["number"] = n
    book._write_book(data, bid, b)


PLACES = [3, 5, 1, 2, 4, 6]


@pytest.mark.parametrize("call", ["add", "resume", "reread"])
def test_the_app_can_tell_an_old_book_the_places_of_its_chapters(data, starts, joined, call):
    bid = old_book(data)
    book._RUNNING.clear()
    was = [c["file"] for c in book._load(data, bid)[0]["chapters"]]
    if call == "add":
        add(data, bid, [of(7)], numbers=PLACES)
    else:
        asked = {"id": bid, "numbers": PLACES} | ({"chapters": [0]} if call == "reread" else {})
        asyncio.run(getattr(book, f"book_{call}")(Ctx(data.root), asked))
        book._RUNNING.clear()
    run(data, bid)
    assert joined(data, bid)[:6] == [1, 2, 3, 4, 5, 6]
    assert [c["file"] for c in book._load(data, bid)[0]["chapters"]][:6] == was


def tell(data, bid, numbers, call="reread", read=()):
    """The app presses again-read (or Resume) with the places it knows; nothing is read."""
    asked = {"id": bid, "numbers": numbers} | ({"chapters": list(read)} if call == "reread" else {})
    asyncio.run(getattr(book, f"book_{call}")(Ctx(data.root), asked))
    book._RUNNING.clear()


def split_book(data):
    """Preface, ten parts of one long chapter and the Epilogue, all read."""
    bid = begin(data, [of(n) for n in range(1, 13)])
    run(data, bid)
    return bid


UNDONE = [1, *[None] * 10, 3]


@pytest.mark.parametrize("call", ["resume", "reread"])
def test_a_book_keeps_its_order_after_undo_split(data, starts, joined, call):
    bid = split_book(data)
    if call == "resume":
        add(data, bid, [of(13)])
    tell(data, bid, UNDONE, call, read=[11])
    run(data, bid)
    assert joined(data, bid)[:12] == list(range(1, 13))
    assert [c["number"] for c in book._load(data, bid)[0]["chapters"]][:12] == list(range(1, 13))


def test_a_resume_that_is_refused_stores_no_places(data, starts, monkeypatch):
    async def refuse(*_):
        raise EngineError("not_ready", "The models load.")

    bid = old_book(data)
    book._RUNNING.clear()
    before = (book.book_dir(data, bid) / "book.json").read_bytes()
    monkeypatch.setattr(book, "_check_search", refuse)
    with pytest.raises(EngineError):
        tell(data, bid, PLACES, "resume")
    assert (book.book_dir(data, bid) / "book.json").read_bytes() == before


def test_places_that_a_book_has_are_not_replaced(data):
    for numbers in ([4, 6], [5, 3], [None, 6]):
        bid = begin(data, [of(3), of(5)])
        tell(data, bid, numbers)
        assert [c["number"] for c in book._load(data, bid)[0]["chapters"]] == [3, 5], numbers


def test_places_that_do_not_fit_leave_an_old_books_order(data, joined):
    bid = old_book(data)
    for numbers in ([3, 5, 2, 3, 4, 6], [3, 5, 1, 2, 4, 7], [3, 3, 1, 2, 4, 6], [3, None, 1, 2, 4, 6], PLACES[:5]):
        tell(data, bid, numbers)
        assert [c.get("number") for c in book._load(data, bid)[0]["chapters"]] == [None, None, 1, 2, 4, 6], numbers
    run(data, bid)
    assert joined(data, bid) == [1, 3, 2, 5, 4, 6]


def test_chapters_gone_from_the_list_stay_after_the_one_they_followed(data, joined):
    bid = begin(data, [of(3), of(5)], total=7)
    add(data, bid, [of(1), of(2), of(4)], numbers=[3, 5], total=7)
    add(data, bid, [of(6) | {"number": 3}], numbers=[None, None, None, 1, 2], total=4)
    run(data, bid)
    assert joined(data, bid) == [1, 2, 3, 4, 5, 6]
    add(data, bid, [of(7) | {"number": 5}], numbers=[2, None, None, 1, 3, 4], total=5)
    run(data, bid)
    assert joined(data, bid) == [1, 2, 3, 4, 5, 6, 7]


def test_when_read_and_unread_chapters_left_the_list_the_order_is_that_of_0_13_3(data, joined):
    bid = begin(data, [of(5), of(6)], total=7)
    add(data, bid, [of(1), of(2)], numbers=[5, 6], total=7)
    add(data, bid, [of(7) | {"number": 2}], numbers=[None, None, None, 1], total=2)
    run(data, bid)
    assert joined(data, bid) == [1, 5, 2, 6, 7]
    add(data, bid, [of(8)], numbers=[5, 6, 1, 2, 7], total=8)
    run(data, bid)
    assert joined(data, bid) == [1, 2, 5, 6, 7, 8], "every place is known again"


def test_the_book_tells_the_places_of_its_chapters(data):
    def places(bid):
        rows = asyncio.run(book.book_get(Ctx(data.root), {"id": bid}))["chapter_list"]
        return [row["number"] for row in rows]

    assert places(begin(data, [of(3), of(5)])) == [3, 5]
    assert places(begin(data, [of(3, number=False), of(5, number=False)])) == [None, None]


OLD = {3: None, 5: None, 1: 1, 2: 2, 4: 4, 6: 6}
TWELVE = {n: n for n in range(1, 13)}
REST = {1: 1, 2: 2, 4: 4, 6: 6}
SORTED = [1, 2, 3, 4, 5, 6]
NONE: dict = {}

# What the user did: the book before (chapter: its place), the request, the chapters sent, `numbers`, the M4B after, the
# places stored after (with `after` where it is not 0), and how many chapters the list had before and has now.
CASES = {
    "starts with 3 and 5": (NONE, "start", {3: 3, 5: 5}, None, [3, 5], [3, 5]),
    "starts over the API without numbers": (NONE, "start", {3: None, 5: None}, None, [3, 5], [None, None]),
    "starts with two chapters of one text": (
        NONE,
        "start",
        {1: 1, "X": 2, "X'": 4, 5: 5},
        None,
        [1, "X", "X", 5],
        None,
    ),
    "reads the rest of a book of 3 and 5": ({3: 3, 5: 5}, "add", REST, [3, 5], SORTED, [3, 5, 1, 2, 4, 6]),
    "reads the rest over the API, with places": ({3: 3, 5: 5}, "add", REST, None, SORTED, None),
    "adds over the API without numbers": ({1: 1, 2: 2}, "add", {4: None, 3: None}, None, [1, 2, 4, 3], [1, 2, 3, 4]),
    "adds to an old book over the API without numbers": ({1: None, 2: None}, "add", {3: None}, None, [1, 2, 3], None),
    "adds to an old book over the API, with places": ({3: None, 5: None}, "add", REST, None, [1, 3, 2, 5, 4, 6], None),
    "reads the rest of an old book of 3 and 5": ({3: None, 5: None}, "add", REST, [3, 5], SORTED, [3, 5, 1, 2, 4, 6]),
    "adds to an old book with chapters added before": (OLD, "add", {7: 7}, [3, 5, 1, 2, 4, 6], [*SORTED, 7], None),
    "removes a placed chapter of an old book, adds": (
        OLD,
        "add",
        {7: 6},
        [3, 4, 1, 2, None, 5],
        [1, 3, 2, 5, 4, 6, 7],
        None,
        (7, 6),
    ),
    "removes a chapter without a place, adds": (
        OLD,
        "add",
        {7: 6},
        [3, None, 1, 2, 4, 5],
        [1, 3, 2, 5, 4, 6, 7],
        None,
        (7, 6),
    ),
    "removes a chapter without a place, adds an early one": (
        {3: None, 5: None, 40: 40},
        "add",
        {1: 1},
        [3, None, 39],
        [1, 3, 5, 40],
        [3, None, 39, 1],
        (40, 39),
    ),
    "resumes an old book": (OLD, "resume", NONE, [3, 5, 1, 2, 4, 6], SORTED, [3, 5, 1, 2, 4, 6]),
    "reads a chapter of an old book again": (OLD, "reread", NONE, [3, 5, 1, 2, 4, 6], SORTED, [3, 5, 1, 2, 4, 6]),
    "resumes an old book after a join": (OLD, "resume", NONE, [3, None, 1, 2, 4, 5], [1, 3, 2, 5, 4, 6], None),
    "resumes an old book of a shifted list": (OLD, "resume", NONE, [4, 6, 2, 3, 5, 7], [1, 3, 2, 5, 4, 6], None),
    "reads again a chapter of a book that the MCP server of 0.13.3 added 1 and 3 to": (
        {2: None, 4: None, 1: 3, 3: 4},
        "reread",
        NONE,
        [2, 4, 1, 3],
        [2, 4, 1, 3],
        [None, None, 3, 4],
    ),
    "is refused a resume of an old book": (OLD, "refused", NONE, [3, 5, 1, 2, 4, 6], [1, 3, 2, 5, 4, 6], None),
    "splits 3, reads 2": ({1: 1, 3: 3}, "add", {2: 2}, [1, 3], [1, 2, 3], [1, 3, 2]),
    "splits 3, reads its first half": ({1: 1, 3: 3}, "add", {"3a": 3}, [1, 3], [1, 3, "3a"], [1, 3, 3]),
    "splits 3, reads 4": ({1: 1, 3: 3}, "add", {4: 5}, [1, 3], [1, 3, 4], [1, 3, 5]),
    "splits 1 and 3, reads 2": ({1: 1, 3: 3}, "add", {2: 3}, [1, 4], [1, 2, 3], [1, 4, 3]),
    "splits 3 and 5, reads 4": ({1: 1, 3: 3, 5: 5}, "add", {4: 5}, [1, 3, 6], [1, 3, 4, 5], [1, 3, 6, 5]),
    "splits the first read chapter, reads the cover": ({3: 3, 4: 4}, "add", {1: 1}, [3, 5], [1, 3, 4], [3, 5, 1]),
    "joins 1 and 2, reads the joined one": ({1: 1, 3: 3}, "add", {12: 1}, [1, 2], [1, 12, 3], [1, 2, 1]),
    "joins two read chapters, reads the one before": ({2: 2, 3: 3}, "add", {1: 1}, [2, 2], [1, 2, 3], [[2, -1], 2, 1]),
    "removes 3, reads 2": ({1: 1, 3: 3}, "add", {2: 2}, [1, None], [1, 2, 3], [1, [2, 1], 2], (3, 2)),
    "removes 3, reads 4": ({1: 1, 3: 3}, "add", {4: 3}, [1, None], [1, 3, 4], [1, [2, 1], 3], (4, 3)),
    "removes 3, reads 2 after 4": ({1: 1, 3: [2, 1], 4: 3}, "add", {2: 2}, [1, None, 3], [1, 2, 3, 4], None, (3, 3)),
    "removes 3 and 5, reads 4": ({1: 1, 3: 3, 5: 5}, "add", {4: 3}, [1, None, None], [1, 3, 4, 5], None, (5, 3)),
    "removes the first read chapter, reads the cover": (
        {3: 3, 4: 4},
        "add",
        {1: 1},
        [None, 3],
        [1, 3, 4],
        [[2, 1], 3, 1],
        (4, 3),
    ),
    "removes the very first chapter, reads 3": (
        {1: 1, 2: 2},
        "add",
        {3: 2},
        [None, 1],
        [1, 2, 3],
        [[0, 1], 1, 2],
        (3, 2),
    ),
    "removes all that is read, reads 2": ({1: 1, 3: 3}, "add", {2: 1}, [None, None], [1, 2, 3], None, (3, 1)),
    "removes 1 and 2, all that is read, reads 3": ({1: 1, 2: 2}, "add", {3: 1}, [None, None], [1, 2, 3], None, (3, 1)),
    "removes unread ones at the start and the last read, reads on": (
        {7: 7, 8: 8},
        "add",
        {9: 3},
        [2, None],
        [7, 8, 9],
        [2, None, 3],
        (9, 3),
    ),
    "removes unread chapters, too, reads on": (
        {1: 1, 5: 5, 6: 6},
        "add",
        {7: 3},
        [1, None, 2],
        [1, 5, 6, 7],
        None,
        (7, 3),
    ),
    "undoes a split, reads a chapter again": (TWELVE, "reread", NONE, [1, *[None] * 10, 3], [*TWELVE], [*TWELVE]),
    "undoes a split, resumes": (TWELVE, "resume", NONE, [1, *[None] * 10, 3], [*TWELVE], [*TWELVE]),
    "undoes a split, reads the whole chapter": (
        TWELVE,
        "add",
        {20: 2},
        [1, *[2] * 10, 3],
        [*range(1, 12), 20, 12],
        None,
    ),
    "undoes a split of parts read out of order": (
        {1: 1, 4: 4, 5: 5, 2: 2, 6: 6},
        "add",
        {20: 2},
        [1, 2, 2, 2, 3],
        [1, 2, 4, 5, 20, 6],
        None,
    ),
    "undoes the split of the only chapter": ({1: 1, 2: 2, 3: 3}, "add", {20: 1}, [1, 1, 1], [1, 2, 3, 20], None),
    "reads between two chapters of one text": (
        {1: 1, "X": 2, "X'": 4, 5: 5},
        "add",
        {3: 3},
        [1, 2, 4, 5],
        [1, "X", 3, "X", 5],
        [1, 2, 4, 5, 3],
    ),
    "resumes an old book with two chapters of one text": (
        {1: None, "X": None, "X'": None, 5: None, 3: 3},
        "resume",
        NONE,
        [1, 2, 4, 5, 3],
        [1, "X", 3, "X", 5],
        None,
    ),
    "retitles a chapter, reads on": ({1: 1, 3: 3}, "add", {"2": 2, "3": 3}, [1, 3], [1, 2, 3], [1, 3, 2]),
    "reads 1 to 120 after 5 to 10": (
        {n: n for n in range(5, 11)},
        "add",
        {n: n for n in (*range(11, 121), *range(1, 5))},
        [*range(5, 11)],
        [*range(1, 121)],
        None,
    ),
    "removes Elm and the unread Dawn, reads Tide": (
        {"Elm": 2},
        "add",
        {"Tide": 1},
        [None],
        ["Elm", "Tide"],
        [None, 1],
        (3, 1),
    ),
    "removes Gate and the unread Ash, reads King": (
        {"Gate": 2},
        "add",
        {"King": 1},
        [None],
        ["Gate", "King"],
        [None, 1],
        (3, 1),
    ),
    "removes the unread Gate and Hill, reads Oak": (
        {"Hill": 2},
        "add",
        {"Oak": 1},
        [None],
        ["Hill", "Oak"],
        [None, 1],
        (5, 3),
    ),
    "removes Elm and the unread Dawn of an old book, reads Tide": (
        {"Elm": None},
        "add",
        {"Tide": 1},
        [None],
        ["Elm", "Tide"],
        [None, 1],
        (3, 1),
    ),
    "removes Gate and the unread Ash of an old book, reads King": (
        {"Gate": None},
        "add",
        {"King": 1},
        [None],
        ["Gate", "King"],
        [None, 1],
        (3, 1),
    ),
    "removes the unread Gate and Hill of an old book, reads Oak": (
        {"Hill": None},
        "add",
        {"Oak": 1},
        [None],
        ["Hill", "Oak"],
        [None, 1],
        (5, 3),
    ),
    "removes all that is read of an old book, reads on": (
        {"Elm": None},
        "add",
        {"Tide": 2},
        [None],
        ["Elm", "Tide"],
        [None, 2],
        (3, 2),
    ),
}


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_the_m4b_has_the_order_of_the_list(data, starts, monkeypatch, joined, case):
    before, call, sent, numbers, order, places, (was, total) = case if len(case) == 7 else (*case, (99, 99))

    def rows(chapters):
        return [of(str(name).strip("'"), str(name)) | {"number": n} for name, n in chapters.items()]

    async def refuse(*_):
        raise EngineError("not_ready", "The models load.")

    bid = begin(data, rows(sent if call == "start" else before))
    if call != "start":
        if None in before.values():
            as_in_0_13_3(data, bid, before.values())
        else:
            b, _ = book._load(data, bid)
            for c, n in zip(b["chapters"], before.values()):
                c["number"], c["after"] = n if isinstance(n, list) else (n, 0)
            b["unread"] = was - sum(not c["after"] for c in b["chapters"])
            book._write_book(data, bid, b)
    if call == "add":
        add(data, bid, rows(sent), **({"numbers": numbers, "total": total} if numbers else {}))
    elif call == "refused":
        monkeypatch.setattr(book, "_check_search", refuse)
        with pytest.raises(EngineError):
            tell(data, bid, numbers, "resume")
    elif call != "start":
        tell(data, bid, numbers, call)
    b, st = book._load(data, bid)
    for i, cs in enumerate(st["chapters"]):
        path = data.tmp / f"{i}.wav"
        path.touch()
        cs.update(status="done", path=str(path), duration_s=1.0)
    book._save_state(data, bid, st)
    assert joined(data, bid) == order
    plays = [row["plays"] for row in book._chapter_rows(b, st)]
    assert [i for _, i in sorted(zip(plays, range(len(plays))))] == book._order(b["chapters"])
    if places:
        stored = [[c.get("number"), c["after"]] if c.get("after") else c.get("number") for c in b["chapters"]]
        assert stored == places


@pytest.mark.parametrize("numbers", ["3", [0], [True], ["3"], {"0": 3}])
def test_places_that_are_no_numbers_are_refused(data, numbers):
    bid = begin(data, [of(3)])
    with pytest.raises(EngineError) as refused:
        add(data, bid, [of(1)], numbers=numbers)
    assert refused.value.code == "bad_request"


@pytest.mark.parametrize("again", [[0], [1], [0, 1]])
def test_a_chapter_read_again_leaves_the_file_that_another_has_too(data, again, readable):
    bid = begin(data, [of(1, "Intro", number=False), of(2, number=False)])
    run(data, bid)
    _, st = book._load(data, bid)
    shared = Path(st["chapters"][0]["path"])
    st["chapters"][1]["path"] = str(shared)
    book._save_state(data, bid, st)
    asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": again}))
    assert shared.is_file() == (again != [0, 1])
    run(data, bid)
    paths = [Path(cs["path"]) for cs in book._load(data, bid)[1]["chapters"]]
    assert all(path.is_file() for path in paths) and len({book._same_name(p.name) for p in paths}) == 2


def test_no_m4b_is_cut_short_by_a_chapter_whose_file_is_gone(data, joined):
    bid = begin(data, [of(1), of(2), of(3)])
    run(data, bid)
    Path(book._load(data, bid)[1]["chapters"][1]["path"]).unlink()
    with pytest.raises(EngineError) as refused:
        joined(data, bid)
    assert refused.value.code == "not_found" and "“Part 2”" in refused.value.message


@pytest.mark.parametrize(
    ("first", "then", "numbers"),
    [
        ([3, None], [], [3, 4]),
        ([None, 3], [], [4, 3]),
        ([None, None], [None, 5, None], [None, None, 6, 5, 7]),
        ([None, None], [None], [None, None, 3]),
        ([7], [None, 3], [7, 8, 3]),
    ],
)
def test_chapters_without_a_place_come_after_those_that_have_one(data, first, then, numbers):
    def chapters(places, at):
        return [of(at + i) | ({"number": n} if n else {"number": None}) for i, n in enumerate(places)]

    bid = begin(data, chapters(first, 20))
    if then:
        add(data, bid, chapters(then, 40))
    rows = book._load(data, bid)[0]["chapters"]
    assert [c.get("number") for c in rows] == numbers
    assert [int(c["file"][:2]) for c in rows] == [n or i + 1 for i, n in enumerate(numbers)]


def test_two_chapters_that_were_given_one_name_are_both_kept(data, readable):
    bid = begin(data, [of(1, "Intro", number=False), of(2, number=False)])
    run(data, bid)
    add(data, bid, [of(3)])
    b, _ = book._load(data, bid)
    b["chapters"][2]["file"] = b["chapters"][0]["file"]
    book._write_book(data, bid, b)
    run(data, bid)
    assert names(data, bid) == ["01 - Intro.wav", "02 - Part 2.wav", "01 - Intro (2).wav"]
    for k in (2, 0):
        asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": [k]}))
        run(data, bid)
        assert names(data, bid) == ["01 - Intro.wav", "02 - Part 2.wav", "01 - Intro (2).wav"]


def test_file_names_sort_in_the_books_order_when_chapters_come_later(data, joined):
    bid = begin(data, [of(n) for n in range(5, 11)], total=120)
    add(data, bid, [of(n) for n in (*range(11, 121), *range(1, 5))])
    b, st = book._load(data, bid)
    assert sorted(c["file"] for c in b["chapters"]) == [f"{n:03d} - Part {n}" for n in range(1, 121)]
    for c, cs in zip(b["chapters"], st["chapters"]):
        path = data.tmp / f"{c['file']}.wav"
        path.touch()
        cs.update(status="done", path=str(path), duration_s=1.0)
    book._save_state(data, bid, st)
    assert joined(data, bid) == list(range(1, 121))


def test_an_old_book_keeps_the_width_of_its_numbers(data):
    bid = begin(data, [of(n) for n in range(1, 11)])
    add(data, bid, [of(n) for n in range(11, 121)])
    files = [c["file"] for c in book._load(data, bid)[0]["chapters"]]
    assert files == [f"{n:02d} - Part {n}" for n in range(1, 121)]


def test_chapters_without_numbers_are_counted_on(data, joined):
    bid = begin(data, [of(1, "Same", number=False), of(2, number=False)])
    add(data, bid, [of(3, "Same", number=False), of(4, number=False)])
    run(data, bid)
    assert names(data, bid) == ["01 - Same.wav", "02 - Part 2.wav", "03 - Same.wav", "04 - Part 4.wav"]
    assert joined(data, bid) == [1, 2, 3, 4]


def test_start_names_the_files_by_the_places_in_the_whole_file(data, starts):
    chapters = [of(3), of(5)]
    first = start(data, chapters=chapters, total=120)
    assert [c["file"] for c in book._load(data, first["id"])[0]["chapters"]] == ["003 - Part 3", "005 - Part 5"]
    absent = start(data, chapters=[of(3), of(book.MAX_CHAPTERS + 1)], total=None)
    assert [c["file"][:4] for c in book._load(data, absent["id"])[0]["chapters"]] == ["03 -", "04 -"]
    for total in (0, -1, "6", True, 1.5, book.MAX_CHAPTERS + 1):
        with pytest.raises(EngineError) as refused:
            start(data, chapters=chapters, total=total)
        assert refused.value.code == "bad_request", total


def make_texts(data, texts=("The first text.", "The second text.", "The third text."), m4b=False):
    settings = {"voice_id": "v", "language": "en", "read_titles": False, "output_format": "wav", "m4b": m4b}
    chapters = [{"title": f"Chapter {i + 1}", "text": text, "words": 3} for i, text in enumerate(texts)]
    return book._create(data, "Test Book", None, None, chapters, settings)["id"]


def read_all(data, bid):
    """Every chapter is read; an M4B that is wanted is still to be made."""
    b, st = book._load(data, bid)
    for cs in st["chapters"]:
        cs.update(status="done", audio_s=1.0, duration_s=1.0)
    st["status"] = "paused" if b["settings"]["m4b"] else "done"
    book._save_state(data, bid, st)


async def resumed(data, bid, call="book_resume", **params):
    ctx = JobCtx(data.root)
    out = await getattr(book, call)(ctx, params or {"id": bid})
    await asyncio.gather(*ctx.jobs)
    return out, ctx


@pytest.mark.parametrize("status", ["paused", "error", "cancelled"])
def test_a_book_that_lacks_only_its_m4b_goes_on_without_a_voice(data, monkeypatch, status):
    bid = make_texts(data, ("The first text.", "The second text."), m4b=True)
    read_all(data, bid)
    set_status(data, bid, status)
    made = []
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: made.append(a[1]) or "x.m4b")
    out, ctx = asyncio.run(resumed(data, bid))
    assert out["job"] and "accent" not in out and made == [bid]
    assert ctx.names("book.chapter", "book.done", "book.error") == ["book.done"]
    assert ctx.events[-1][1]["m4b"] == "x.m4b" and ctx.events[-1][1]["m4b_requested"] is True
    assert book._load(data, bid)[1]["status"] == "done" and not book._RUNNING


def test_a_book_with_a_chapter_lost_before_its_m4b_is_paused_without_a_job(data):
    bid = make_texts(data, ("The first text.",), m4b=True)
    read_all(data, bid)

    async def resumes():
        ctx = JobCtx(data.root)
        await book.book_resume(ctx, {"id": bid})
        state = book._load(data, bid)[1]
        state["chapters"][0]["status"] = "waiting"
        book._save_state(data, bid, state)
        await asyncio.gather(*ctx.jobs)
        return ctx.events[-1]

    event, told = asyncio.run(resumes())
    assert (event, told["status"], told["job"]) == ("book.paused", "paused", None)


def test_an_m4b_that_fails_leaves_the_book_to_go_on(data, monkeypatch):
    bid = make_texts(data, ("The first text.",), m4b=True)
    read_all(data, bid)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    _, ctx = asyncio.run(resumed(data, bid))
    assert ctx.names("book.done", "book.error") == ["book.error"] and not book._RUNNING
    state = book._load(data, bid)[1]
    assert (state["status"], [cs["status"] for cs in state["chapters"]]) == ("error", ["done"])


@pytest.mark.parametrize(("how", "status"), [("book_pause", "paused"), ("book_cancel", "cancelled")])
def test_making_the_m4b_can_be_stopped(data, monkeypatch, how, status):
    bid = make_texts(data, ("The first text.",), m4b=True)
    read_all(data, bid)

    async def main():
        ctx, begun = JobCtx(data.root), asyncio.Event()
        loop = asyncio.get_running_loop()

        def slow(*args):
            loop.call_soon_threadsafe(begun.set)
            assert args[-1].wait(10)

        ctx.cancel = lambda job: ctx.jobs[0].cancel()
        monkeypatch.setattr(book, "_make_m4b", slow)
        await book.book_resume(ctx, {"id": bid})
        await begun.wait()
        await getattr(book, how)(ctx, {"id": bid})
        await asyncio.gather(*ctx.jobs, return_exceptions=True)

    asyncio.run(main())
    state = book._load(data, bid)[1]
    assert (state["status"], state["chapters"][0]["status"], book._RUNNING) == (status, "done", {})


def test_a_finished_book_goes_on_only_for_an_m4b_that_was_not_made(data, monkeypatch):
    bid = make_texts(data, ("The first text.",))
    read_all(data, bid)
    with pytest.raises(EngineError) as refused:
        asyncio.run(resumed(data, bid))
    assert refused.value.code == "bad_request"
    asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "m4b": True}))
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: None)
    _, ctx = asyncio.run(resumed(data, bid))
    assert (ctx.events[-1][0], ctx.events[-1][1]["m4b"], ctx.events[-1][1]["m4b_requested"]) == (
        "book.done",
        None,
        True,
    )
    assert book._load(data, bid)[1]["status"] == "done"


def test_a_finished_book_of_the_other_mode_says_so(data):
    bid = make_texts(data, ("The first text.",))
    read_all(data, bid)
    licensing.load(11)
    with pytest.raises(EngineError) as refused:
        asyncio.run(resumed(data, bid))
    assert refused.value.reason == "personal_book"


def test_an_m4b_selected_during_the_reading_was_requested(data, monkeypatch):
    bid = make_texts(data, ("The first text.",))
    finish = book._finish_chapter

    def selects(*args):
        book._set_settings(data, bid, {"m4b": True})
        return finish(*args)

    monkeypatch.setattr(book, "_finish_chapter", selects)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: None)
    told = next(d for e, d in run(data, bid).events if e == "book.done")
    assert (told["m4b"], told["m4b_requested"]) == (None, True)


def test_an_m4b_without_an_added_chapter_is_not_the_books_m4b(data, monkeypatch):
    bid = make_texts(data, ("The first text.",), m4b=True)
    read_all(data, bid)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: a[3].update(m4b="old.m4b") or "old.m4b")
    asyncio.run(resumed(data, bid))
    assert book._load(data, bid)[1]["m4b"]
    asyncio.run(book.book_add(Ctx(data.root), {"id": bid, "chapters": [{"title": "New", "text": "A new text."}]}))
    assert book._load(data, bid)[1]["m4b"] is None


def test_a_chapter_reread_just_before_the_m4b_is_not_passed_over(data, monkeypatch, readable):
    bid = make_texts(data, ("The first text.", "The second text."), m4b=True)
    read_all(data, bid)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: pytest.fail("a chapter is missing"))

    async def main():
        await book.book_reread(Ctx(data.root), {"id": bid, "chapters": [1]})
        ctx = Ctx(data.root)
        await book._finish(ctx, "job1", data, bid)
        return ctx

    assert asyncio.run(main()).names("book.paused", "book.done") == ["book.paused"]
    assert book._load(data, bid)[1]["status"] == "paused"


FFMPEG = """
import sys, time
from pathlib import Path

part, texts = Path(sys.argv[-1]), Path(sys.argv[sys.argv.index("-i") + 1])
with part.open("wb") as f:
    f.write(b"begun")
    f.flush()
    while (texts.parent / "wait").exists():
        time.sleep(0.01)
    f.write(b" and done")
"""


@pytest.fixture
def ffmpeg(tmp_path, monkeypatch):
    """A stand-in for ffmpeg that goes on while the book's work folder has a file ``wait``."""
    script, runs = tmp_path / "ffmpeg.py", []
    script.write_text(FFMPEG, encoding="utf-8")
    popen = subprocess.Popen

    def start(cmd, **kwargs):
        runs.append(popen([sys.executable, str(script), *cmd[1:]], **kwargs))
        runs[-1].part = Path(cmd[-1])
        return runs[-1]

    monkeypatch.setattr(book.media, "ffmpeg_path", lambda: Path("ffmpeg"))
    monkeypatch.setattr(book.media, "_ffmpeg_lists", lambda: (set(), set(), {"aac"}, "8"))
    monkeypatch.setattr(book.subprocess, "Popen", start)
    yield runs
    for proc in runs:
        proc.kill()
        proc.wait()


def lacks_m4b(data):
    """A read book, its folder and the file that holds the stand-in for ffmpeg."""
    bid = make_texts(data, ("The first text.",), m4b=True)
    read_all(data, bid)
    b, st = book._load(data, bid)
    folder = Path(b["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    st["chapters"][0]["path"] = str(folder / "01 - Chapter 1.wav")
    (folder / "01 - Chapter 1.wav").write_bytes(b"")
    book._save_state(data, bid, st)
    return bid, folder, book._work(data, bid) / "wait"


async def until(holds):
    for _ in range(1000):
        if holds():
            return
        await asyncio.sleep(0.01)
    pytest.fail("it did not happen")


def writes(runs, n):
    """Run ``n`` of the stand-in has begun its file."""
    return lambda: len(runs) > n and runs[n].part.is_file() and runs[n].part.read_bytes()


def files(folder):
    return sorted(p.name for p in folder.iterdir())


MADE = ["01 - Chapter 1.wav", "Test Book.m4b"]


@pytest.mark.parametrize("how", ["book_pause", "book_cancel", "exit"])
def test_a_stopped_m4b_has_ended_before_the_job_and_the_next_run_is_whole(data, monkeypatch, ffmpeg, how):
    bid, folder, wait = lacks_m4b(data)
    wait.touch()

    async def main():
        ctx = JobCtx(data.root)
        ctx.cancel = lambda job: ctx.jobs[0].cancel()
        await book.book_resume(ctx, {"id": bid})
        await until(writes(ffmpeg, 0))
        if how == "exit":
            monkeypatch.setattr(book.aio, "_closing", [True])
            ctx.jobs[0].cancel()
        else:
            await getattr(book, how)(ctx, {"id": bid})
        await asyncio.wait(ctx.jobs)
        assert ffmpeg[0].returncode is not None, "the job outlived ffmpeg"
        assert files(folder) == MADE[:1]
        monkeypatch.setattr(book.aio, "_closing", [False])
        wait.unlink(missing_ok=True)
        await book.book_resume(ctx, {"id": bid})
        await ctx.jobs[1]
        return ctx

    ctx = asyncio.run(main())
    assert files(folder) == MADE and (folder / MADE[1]).read_bytes() == b"begun and done"
    assert ctx.events[-1][0] == "book.done" and ctx.events[-1][1]["m4b"] and ffmpeg[0].part != ffmpeg[1].part


@pytest.mark.parametrize("held_for", ["ever", "a while"] if os.name == "nt" else ["", "ever", "a while"])
def test_an_ffmpeg_of_a_killed_engine_writes_a_file_no_later_run_uses(data, monkeypatch, ffmpeg, held_for):
    bid, folder, wait = lacks_m4b(data)
    wait.touch()
    unlink = Path.unlink

    async def main():
        dead = threading.Thread(target=book._make_m4b, args=(data, bid, *book._load(data, bid)), daemon=True)
        monkeypatch.setattr(book, "_ffmpeg_with_progress", lambda cmd, *_: (start(cmd), threading.Event().wait()))
        dead.start()
        await until(writes(ffmpeg, 0))
        stray = ffmpeg[0].part

        def held(path, **kwargs):
            if path == stray and is_held[0]:  # Windows keeps a file that is written
                raise PermissionError(13, "in use", str(path))
            unlink(path, **kwargs)

        monkeypatch.setattr(Path, "unlink", held)
        monkeypatch.setattr(book, "_ffmpeg_with_progress", real)
        ctx = JobCtx(data.root)
        await book.book_resume(ctx, {"id": bid})
        await until(writes(ffmpeg, 1))
        assert ffmpeg[0].poll() is None and ffmpeg[1].part != stray and stray.exists() is is_held[0]
        if held_for == "a while":
            ffmpeg[0].kill()
            is_held[0] = False
        wait.unlink()
        await ctx.jobs[0]
        await asyncio.to_thread(ffmpeg[0].wait, 10)
        assert (folder / MADE[1]).read_bytes() == b"begun and done"
        assert files(folder) == sorted([*MADE, *([stray.name] if is_held[0] else [])])
        monkeypatch.setattr(Path, "unlink", unlink)

    def start(cmd):
        return book.subprocess.Popen([str(c) for c in cmd])

    real, is_held = book._ffmpeg_with_progress, [bool(held_for)]
    asyncio.run(main())
    b, st = book._load(data, bid)
    assert book._make_m4b(data, bid, b, st) and files(folder) == MADE


def test_an_m4b_stopped_before_its_thread_began_touches_nothing(data, ffmpeg):
    bid, folder, _ = lacks_m4b(data)
    other = folder / f"m4b-{'a' * 32}.part"
    other.write_bytes(b"of the next run")
    stop = book._Stop()
    stop.set()
    assert book._make_m4b(data, bid, *book._load(data, bid), None, stop) is None
    assert other.exists() and ffmpeg == []


def test_a_stop_after_the_last_look_puts_no_m4b_in_place(data, monkeypatch, ffmpeg):
    bid, folder, _ = lacks_m4b(data)
    stop, is_file = book._Stop(), Path.is_file

    def stopped_after(path):
        found = is_file(path)
        if path.suffix == ".part":
            stop.set()
        return found

    monkeypatch.setattr(Path, "is_file", stopped_after)
    b, st = book._load(data, bid)
    assert book._make_m4b(data, bid, b, st, None, stop) is None
    assert stop.is_set() and files(folder) == MADE[:1] and st["m4b"] is None


@pytest.mark.parametrize("kind", [threading.Event, book._Stop])
def test_both_kinds_of_stop_end_ffmpeg(kind):
    """The video export and Redub pass a plain event."""
    goes_on = "import time\nwhile True: print('out_time_us=1000000', flush=True); time.sleep(0.01)"
    stop = kind()
    code, _ = book._ffmpeg_with_progress([sys.executable, "-c", goes_on], 2.0, lambda *_: stop.set(), stop)
    assert stop.is_set() and code != 0


def test_a_stop_waits_for_the_rename_that_has_begun(tmp_path, monkeypatch):
    stop, replace, seen = book._Stop(), Path.replace, []
    part, dest = tmp_path / "a.part", tmp_path / "a.m4b"
    part.write_bytes(b"x")
    stopping = threading.Thread(target=stop.set)

    def slow(path, target):
        stopping.start()
        stopping.join(0.2)
        seen.append(stop.is_set())
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", slow)
    assert stop.place(part, dest) and dest.exists()
    stopping.join(5)
    assert seen == [False] and stop.is_set()


@pytest.mark.parametrize("name", ["book.json", "state.json"])
@pytest.mark.parametrize("damaged", ["{", "[]", '{"chapters": 5}', '{"chapters": [1], "folder": 5, "title": []}'])
def test_a_damaged_book_can_be_forgotten(data, name, damaged):
    bid, folder, _ = lacks_m4b(data)
    (book.book_dir(data, bid) / name).write_text(damaged, encoding="utf-8")
    asyncio.run(book.book_delete(Ctx(data.root), {"id": bid}))
    assert not book.book_dir(data, bid).exists() and files(folder) == MADE[:1]


@pytest.mark.parametrize("call", ["book_cancel", "book_delete"])
def test_cancel_and_forget_leave_no_part_of_an_m4b(data, call):
    bid, folder, _ = lacks_m4b(data)
    parts = [f"m4b-{'0' * 32}.part", "Test Book.m4b.part.m4b"]
    for name in [*parts, "m4b-notes.part", "mine.m4b"]:
        (folder / name).write_bytes(b"x")
    asyncio.run(getattr(book, call)(Ctx(data.root), {"id": bid}))
    assert files(folder) == ["01 - Chapter 1.wav", "m4b-notes.part", "mine.m4b"]


@pytest.mark.parametrize("call", ["book_cancel", "book_delete"])
def test_a_change_waits_for_a_chapter_that_is_being_reread(data, monkeypatch, call, readable):
    bid = make_texts(data)
    reread, rereading, go_on = book._reread, threading.Event(), threading.Event()

    def slow(*args):
        rereading.set()
        assert go_on.wait(10)
        return reread(*args)

    monkeypatch.setattr(book, "_reread", slow)

    async def main():
        ctx = Ctx(data.root)
        first = asyncio.ensure_future(book.book_reread(ctx, {"id": bid, "chapters": [0]}))
        await asyncio.to_thread(rereading.wait, 10)
        change = asyncio.ensure_future(getattr(book, call)(ctx, {"id": bid}))
        await asyncio.sleep(0.1)
        assert not change.done()
        go_on.set()
        await first
        await change

    asyncio.run(main())
    assert not book._REREADING
    if call == "book_delete":
        assert not book.book_dir(data, bid).exists()
    else:
        assert book._load(data, bid)[1]["status"] == "cancelled"


def paused_after(data, monkeypatch, bid, done, segment=None, **how):
    """Reads until ``done`` chapters are read, and ``segment`` segments of the next one."""
    holder, real = {}, book._commit

    def commit_then_pause(d, b, st, k, i, *rest):
        out = real(d, b, st, k, i, *rest)
        if (k, i) == (done, (segment or 1) - 1):
            holder["loop"].call_soon_threadsafe(pause, holder["task"], b)
        return out

    with monkeypatch.context() as m:
        m.setattr(book, "_commit", commit_then_pause)
        return run(data, bid, lambda loop, task: holder.update(loop=loop, task=task), **how)


def rows(data, bid):
    return [(cs["status"], cs["segment"]) for cs in book._load(data, bid)[1]["chapters"]]


def test_a_paused_book_of_ten_chapters_reads_on_with_the_three_wanted(data, monkeypatch, readable):
    bid = make_texts(data, (TEXT,) * 10)
    paused_after(data, monkeypatch, bid, 2, segment=2)
    assert rows(data, bid)[:3] == [("done", 3), ("done", 3), ("partial", 2)]

    out, ctx = asyncio.run(resumed(data, bid, id=bid, skip=list(range(3, 10))))
    assert out["chapters"] == 3 and ctx.chapters() == [2]
    seen = [d for e, d in ctx.events if e == "book.progress"]
    assert {(d["place"], d["chapters"]) for d in seen} == {(3, 3)}
    assert seen[-1]["percent"] == 100.0 and seen[-1]["eta_s"] == 0.0
    done = ctx.events[-1][1]
    assert ctx.events[-1][0] == "book.done" and done["chapters"] == 3 and done["percent"] == 100.0
    b, state = book._load(data, bid)
    told = book.summary(data, b, state)
    assert (told["status"], told["chapters"], told["chapters_done"]) == ("done", 3, 3)
    whole = sum(c["audio_s"] for c in state["chapters"])
    assert (told["audio_s"], told["est_audio_s"]) == pytest.approx((whole, whole), abs=0.1)
    assert [r["skipped"] for r in book._chapter_rows(b, state)] == [False] * 3 + [True] * 7

    with pytest.raises(EngineError, match="finished"):
        asyncio.run(resumed(data, bid))
    _, later = asyncio.run(resumed(data, bid, id=bid, skip=[3, *range(5, 10)]))
    assert later.chapters() == [4]
    assert {(d["place"], d["chapters"]) for e, d in later.events if e == "book.progress"} == {(4, 4)}
    assert book._load(data, bid)[1]["status"] == "done"


def test_a_book_keeps_its_left_out_chapters_until_told_otherwise(data, monkeypatch, readable):
    bid = make_texts(data, tuple(f"The words of chapter {k}." for k in range(1, 11)))
    paused_after(data, monkeypatch, bid, 1)
    refused = {"id": bid, "skip": [8, 9], "numbers": "none"}
    with pytest.raises(EngineError):
        asyncio.run(resumed(data, bid, **refused))
    assert "skipped" not in book._load(data, bid)[0]
    book._set_settings(data, bid, {}, skip=[0, 1, 8, 9])
    assert book._load(data, bid)[0]["skipped"] == [1, 8, 9], "what is read stays"
    asyncio.run(resumed(data, bid))
    assert [k for k, (status, _) in enumerate(rows(data, bid)) if status != "done"] == [1, 8, 9]
    add(data, bid, [{"title": "New", "text": "The words of a new one."}])
    assert book.summary(data, *book._load(data, bid))["chapters"] == 8
    _, ctx = asyncio.run(resumed(data, bid))
    assert ctx.chapters() == [10]
    _, ctx = asyncio.run(resumed(data, bid, id=bid, skip=[]))
    assert ctx.chapters() == [1, 8, 9]


def test_a_half_read_chapter_left_out_goes_on_later_where_it_was(data, monkeypatch, readable):
    bid = make_texts(data, (TEXT,) * 3)
    paused_after(data, monkeypatch, bid, 0, segment=2)
    kept = book._pcm_path(data, bid, 0).read_bytes()
    _, ctx = asyncio.run(resumed(data, bid, id=bid, skip=[0, 2]))
    assert ctx.chapters() == [1] and ctx.names("book.done")
    assert rows(data, bid)[0] == ("partial", 2) and book._pcm_path(data, bid, 0).read_bytes() == kept
    assert [p.name for p in book._work(data, bid).glob("*.pcm")] == ["001.pcm"]
    set_status(data, bid, "paused")
    asyncio.run(book.book_cancel(Ctx(data.root), {"id": bid}))
    assert rows(data, bid)[0] == ("partial", 2) and book._pcm_path(data, bid, 0).read_bytes() == kept

    commits, real = [], book._commit
    monkeypatch.setattr(book, "_commit", lambda *a, **k: commits.append(a[3:5]) or real(*a, **k))
    _, ctx = asyncio.run(resumed(data, bid, id=bid, skip=[2]))
    assert ctx.chapters() == [0] and commits == [(0, 2)]


def test_the_chapters_of_the_m4b_and_of_the_search_are_the_wanted_ones(data, monkeypatch):
    bid = make_texts(data, m4b=True)
    b, st = book._load(data, bid)
    b["skipped"] = [1]
    st["chapters"][0].update(status="done", audio_s=1.0)
    searched = []

    async def check(_data, _settings, chapters):
        searched.append([c["text"] for c in chapters])
        return False

    async def voices(*_args):
        return {}

    monkeypatch.setattr(book, "_check_search", check)
    monkeypatch.setattr(book, "_voices", voices)
    asyncio.run(book._readers(Ctx(), data, b, st))
    assert searched == [["The first text.", "The third text."]]
    found = {"chapters": [{"roles": {"0": "m"}}, {"roles": {"0": "f"}}]}
    monkeypatch.setattr(book, "_cached_cast", lambda *_args: found)
    b["settings"]["cast"] = "careful"
    assert asyncio.run(book._cast_stage(Ctx(), "j", data, bid, b, st)) == dict(zip((0, 2), found["chapters"]))
    st["chapters"][2].update(status="done", audio_s=1.0)
    book._write_book(data, bid, b)
    book._save_state(data, bid, st)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: "x.m4b")
    _, ctx = asyncio.run(resumed(data, bid))
    assert ctx.names("book.chapter", "book.done") == ["book.done"] and ctx.events[-1][1]["m4b"] == "x.m4b"


@pytest.mark.parametrize("skip", ["1", [3], [-1], [True], [0.0]])
def test_a_wrong_list_of_left_out_chapters_is_refused(data, readable, skip):
    bid = make_texts(data)
    with pytest.raises(EngineError) as refused:
        asyncio.run(resumed(data, bid, id=bid, skip=skip))
    assert refused.value.code == "bad_request"


def test_a_book_with_every_chapter_left_out_is_refused(data, readable):
    bid = make_texts(data)
    with pytest.raises(EngineError, match="left out"):
        asyncio.run(resumed(data, bid, id=bid, skip=[0, 1, 2]))
    assert "skipped" not in book._load(data, bid)[0]


def test_a_reading_is_told_without_the_chapters_read_before_it(data, monkeypatch, readable):
    bid = make_texts(data, (TEXT,) * 5)
    asyncio.run(resumed(data, bid, id=bid, skip=[2, 3, 4]))
    first = book.summary(data, *book._load(data, bid))
    assert first["reading"]["indexes"] == [0, 1] and first["reading"]["audio_s"] == first["audio_s"]

    skip = [0, 1, 3, 4]
    out, ctx = asyncio.run(resumed(data, bid, id=bid, skip=skip))
    begins = out["reading"]
    assert (begins["indexes"], begins["chapters_done"], begins["percent"], begins["audio_s"]) == ([2], 0, 0.0, 0.0)
    told = [d["reading"] for e, d in ctx.events if e in ("book.progress", "book.chapter", "book.done")]
    assert {(r["place"], r["chapters"], *r["indexes"]) for r in told} == {(1, 1, 2)}
    assert told[0]["percent"] < 50 and told[-1]["percent"] == 100.0
    b, state = book._load(data, bid)
    whole, now = book.summary(data, b, state), book.summary(data, b, state)["reading"]
    assert now["audio_s"] == pytest.approx(state["chapters"][2]["audio_s"], abs=0.01)
    assert whole["chapters"] == 3 and whole["audio_s"] == pytest.approx(3 * now["audio_s"], abs=0.1)


def test_a_reading_keeps_its_chapters_over_a_pause(data, monkeypatch, readable):
    bid = make_texts(data, (TEXT,) * 4)
    asyncio.run(resumed(data, bid, id=bid, skip=[1, 2, 3]))
    b, state = book._load(data, bid)
    book._write_book(data, bid, {**b, "skipped": [3]})
    book._save_state(data, bid, {**state, "status": "paused"})
    paused_after(data, monkeypatch, bid, 2)
    paused = book.summary(data, *book._load(data, bid))
    assert (paused["status"], paused["reading"]["indexes"]) == ("paused", [1, 2])
    assert (paused["reading"]["chapters_done"], paused["reading"]["place"]) == (1, 2)
    out, ctx = asyncio.run(resumed(data, bid, id=bid, skip=[3]))
    assert out["reading"]["indexes"] == [1, 2] and ctx.events[-1][1]["reading"]["indexes"] == [1, 2]
    asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": [0]}))
    assert book.summary(data, *book._load(data, bid))["reading"]["indexes"] == [0]


def test_a_book_whose_settings_leave_out_every_chapter_is_not_done(data, readable):
    bid = make_texts(data)
    b = book._load(data, bid)[0]
    book._write_book(data, bid, {**b, "ref": "script"})
    asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "skip": [0, 1, 2]}))
    with pytest.raises(EngineError, match="left out"):
        start(data, ref="script")
    assert not book._RUNNING and book._load(data, bid)[1]["status"] != "done"


def test_a_left_out_chapter_read_again_is_wanted(data, readable):
    bid = make_texts(data)
    asyncio.run(resumed(data, bid, id=bid, skip=[0, 2]))
    out = asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": [1, 2]}))
    assert (out["status"], out["chapters"], out["chapters_done"], out["current"]) == ("new", 2, 0, 1)
    assert book._load(data, bid)[0]["skipped"] == [0]


def test_chapters_are_left_out_also_when_others_are_added_or_read_again(data, readable):
    bid = make_texts(data)
    add(data, bid, [{"title": "New", "text": "The words of a new one."}], skip=[0, 1])
    _, ctx = asyncio.run(resumed(data, bid))
    assert ctx.chapters() == [2, 3]
    asyncio.run(book.book_reread(Ctx(data.root), {"id": bid, "chapters": [3], "skip": [1, 3]}))
    _, ctx = asyncio.run(resumed(data, bid))
    assert ctx.chapters() == [0, 3] and book._load(data, bid)[0]["skipped"] == [1]


def test_a_reading_counts_who_made_it_also_after_a_pause(data, monkeypatch, readable):
    bid = make(data)
    monkeypatch.setattr(book.LANES, "maker", lambda path: "far" if "_s1_" in str(path) else "here")
    paused_after(data, monkeypatch, bid, 0, segment=2)
    made = book._load(data, bid)[1]["made_by"]
    assert set(made) == {"here", "far"}
    begun = []
    monkeypatch.setattr(book.LANES, "begin", lambda made=None, speeds=None: begun.append(made and dict(made)))
    asyncio.run(resumed(data, bid))
    assert begun == [None, made] and "made_by" not in book._load(data, bid)[1]


LICENSE = 427193


def cloud_file(folder, name="out-0000.wav", seconds=2.0, made_under=LICENSE, comment=None):
    """A chapter as another engine made it under ``made_under``."""
    path = folder / name
    folder.mkdir(parents=True, exist_ok=True)
    x = 0.2 * np.sin(2 * np.pi * 200 * np.arange(int(book.SR * seconds)) / book.SR)
    with sf.SoundFile(path, "w", book.SR, 1, "PCM_16") as f:
        f.comment = au.ai_tag(made_under) if comment is None else comment
        f.write(x)
    return path


def take(data, bid, path, text, title="Named by the app", **more):
    chapter = {"title": title, "text": text, **more}
    return asyncio.run(book.book_take(Ctx(data.root), {"id": bid, "chapter": chapter, "path": str(path)}))


@pytest.fixture
def licensed(data):
    licensing.load(LICENSE)
    return data


def test_a_taken_chapter_is_done_under_the_engines_own_name(licensed, tmp_path):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    out = take(licensed, bid, src, "The second text.")
    b, st = book._load(licensed, bid)
    cs = st["chapters"][1]
    dest = Path(b["folder"]) / "02 - Chapter 2.wav"
    assert (cs["status"], Path(cs["path"]), cs["duration_s"], cs["licence"]) == ("done", dest, 2.0, "MVX-0427193")
    assert dest.read_bytes() == src.read_bytes()
    assert (out["status"], out["chapters_done"], out["current"], out["audio_s"]) == ("paused", 1, 0, 2.0)
    assert (out["rtf"], out["eta_s"]) == (None, None)
    row = out["chapter_list"][1]
    assert (row["status"], row["segments_path"], row["rtf"]) == ("done", None, None)
    played = asyncio.run(book.book_play(Ctx(licensed.root), {"id": bid, "index": 1}))
    assert Path(played["path_play"]) == dest


def test_the_same_file_twice_changes_nothing(licensed, tmp_path):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    take(licensed, bid, src, "The first text.")
    before = (book.book_dir(licensed, bid) / "state.json").read_bytes()
    assert take(licensed, bid, src, "The first text.")["chapters_done"] == 1
    assert (book.book_dir(licensed, bid) / "state.json").read_bytes() == before


def test_a_chapter_done_by_another_file_stays(licensed, tmp_path):
    bid = make_texts(licensed)
    first = cloud_file(tmp_path / "away")
    take(licensed, bid, first, "The first text.")
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, cloud_file(tmp_path / "away", "other.wav", 3.0), "The first text.")
    assert (refused.value.code, refused.value.reason) == ("bad_request", "chapter_done")
    cs = book._load(licensed, bid)[1]["chapters"][0]
    assert Path(cs["path"]).read_bytes() == first.read_bytes()


def test_two_chapters_with_one_text_take_a_file_each(licensed, tmp_path):
    bid = make_texts(licensed, ("The same.", "The same."))
    files = [cloud_file(tmp_path / "away", f"{n}.wav", n) for n in (1.0, 2.0)]
    for src in (*files, *files):
        take(licensed, bid, src, "The same.")
    _, st = book._load(licensed, bid)
    assert [cs["duration_s"] for cs in st["chapters"]] == [1.0, 2.0] and st["status"] == "done"


def test_a_chapter_read_in_part_is_replaced(licensed, tmp_path, monkeypatch):
    bid = make_texts(licensed, (TEXT.strip(), "The second text."))
    monkeypatch.setattr(book, "_finish_chapter", lambda *a: (_ for _ in ()).throw(Crash))
    run(licensed, bid)
    _, st = book._load(licensed, bid)
    assert st["chapters"][0]["status"] == "partial" and st["chapters"][0]["audio_s"] > 0
    take(licensed, bid, cloud_file(tmp_path / "away"), TEXT.strip())
    _, st = book._load(licensed, bid)
    cs = st["chapters"][0]
    assert (cs["status"], cs["segments"], cs["audio_s"], cs["elapsed_s"]) == ("done", 0, 2.0, 0.0)
    assert not book._pcm_path(licensed, bid, 0).exists() and not book._segs_path(licensed, bid, 0).exists()


def test_a_book_is_done_once_its_wanted_chapters_are_taken(licensed, tmp_path):
    bid = make_texts(licensed)
    asyncio.run(book.book_settings(Ctx(licensed.root), {"id": bid, "skip": [1]}))
    with pytest.raises(EngineError, match="'skip' must be"):
        asyncio.run(book.book_settings(Ctx(licensed.root), {"id": bid, "skip": [3]}))
    take(licensed, bid, cloud_file(tmp_path / "away", "1.wav", 1.0), "The first text.")
    out = take(licensed, bid, cloud_file(tmp_path / "away", "3.wav", 3.0), "The third text.")
    assert (out["status"], out["chapters"], out["chapters_done"]) == ("done", 2, 2)
    out = take(licensed, bid, cloud_file(tmp_path / "away", "2.wav", 2.0), "The second text.")
    assert (out["status"], out["chapters"], out["chapters_done"], out["audio_s"]) == ("done", 3, 3, 6.0)


def test_a_take_that_ends_the_reading_forgets_who_made_it(licensed, tmp_path):
    bid = make_texts(licensed, ("The first text.", "The second text."))
    state = book._load(licensed, bid)[1]
    book._save_state(licensed, bid, {**state, "made_by": {"here": [2.0, 1.0]}})
    take(licensed, bid, cloud_file(tmp_path / "away", "1.wav", 1.0), "The first text.")
    assert "made_by" in book._load(licensed, bid)[1]
    take(licensed, bid, cloud_file(tmp_path / "away", "2.wav", 2.0), "The second text.")
    assert "made_by" not in book._load(licensed, bid)[1]


def test_a_chapter_the_book_lacks_is_added(licensed, tmp_path):
    bid = make_texts(licensed)
    out = take(licensed, bid, cloud_file(tmp_path / "away"), "A new text.", title="The end", number=12)
    assert [r["title"] for r in out["chapter_list"]][-1] == "The end"
    assert Path(out["chapter_list"][3]["path"]).name == "12 - The end.wav"
    assert (out["chapters"], out["chapters_done"], out["status"]) == (4, 1, "paused")


@pytest.mark.parametrize("m4b", [False, True])
def test_the_last_chapter_finishes_the_book_or_leaves_the_m4b_to_resume(licensed, tmp_path, monkeypatch, m4b):
    bid = make_texts(licensed, ("The first text.", "The second text."), m4b=m4b)
    for n, text in enumerate(("The first text.", "The second text.")):
        out = take(licensed, bid, cloud_file(tmp_path / "away", f"{n}.wav", 1.0 + n), text)
    assert out["status"] == ("paused" if m4b else "done")
    if not m4b:
        return
    made = []
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: made.append(a[1]))
    ctx = run(licensed, bid)
    assert made == [bid] and ctx.names("book.chapter", "book.done", "book.error") == ["book.done"]
    assert book._load(licensed, bid)[1]["status"] == "done"


def test_the_m4b_of_taken_chapters_is_licensed(licensed, tmp_path):
    if not (media.ffmpeg_path() and media.ffprobe_path()):
        pytest.skip("needs ffmpeg")
    bid = make_texts(licensed, ("The first text.", "The second text."))
    for n, text in enumerate(("The first text.", "The second text.")):
        take(licensed, bid, cloud_file(tmp_path / "away", f"{n}.wav", 1.0 + n), text)
    b, st = book._load(licensed, bid)
    made = book._make_m4b(licensed, bid, b, st)
    assert media.own_tag(made) == au.ai_tag(LICENSE)
    assert media.probe(made)["duration_s"] == pytest.approx(3.0, abs=0.1)


@pytest.mark.parametrize("comment", ["A song", au.AI_TAG], ids=["another tag", "personal"])
def test_a_file_without_a_license_is_not_taken(licensed, tmp_path, comment):
    bid = make_texts(licensed)
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, cloud_file(tmp_path / "away", comment=comment), "The first text.")
    assert refused.value.reason == "personal_file"
    assert book._load(licensed, bid)[1]["chapters"][0]["status"] == "waiting"


def test_a_personal_book_takes_no_chapter(data, tmp_path):
    bid = make_texts(data)
    licensing.load(LICENSE)
    with pytest.raises(EngineError) as refused:
        take(data, bid, cloud_file(tmp_path / "away"), "The first text.")
    assert refused.value.reason == "personal_book"


def test_a_commercial_book_takes_a_chapter_in_personal_mode(licensed, tmp_path):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    licensing.load(None)
    assert take(licensed, bid, src, "The first text.")["chapters_done"] == 1
    assert book._load(licensed, bid)[1]["chapters"][0]["licence"] == "MVX-0427193"


def test_no_chapter_is_taken_while_the_book_is_read_or_gone(licensed, tmp_path, monkeypatch):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    for busy in (book._RUNNING, book._REREADING):
        with monkeypatch.context() as m:
            m.setitem(busy, bid, "job") if isinstance(busy, dict) else busy.add(bid)
            with pytest.raises(EngineError) as refused:
                take(licensed, bid, src, "The first text.")
            assert refused.value.code == "busy"
        busy.pop(bid, None) if isinstance(busy, dict) else busy.discard(bid)
    asyncio.run(book.book_delete(Ctx(licensed.root), {"id": bid}))
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, src, "The first text.")
    assert refused.value.code == "not_found"


def test_a_file_that_is_not_there_is_no_missing_book(licensed, tmp_path):
    bid = make_texts(licensed)
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, tmp_path / "gone.wav", "The first text.")
    assert (refused.value.code, refused.value.reason) == ("bad_request", None)


def test_a_folder_is_not_taken_as_a_chapter_and_the_reason_says_why(licensed, tmp_path):
    bid = make_texts(licensed)
    (tmp_path / "folder.wav").mkdir()
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, tmp_path / "folder.wav", "The first text.")
    assert (refused.value.code, refused.value.reason) == ("bad_request", "path.not_a_file")


def test_a_stop_before_the_state_is_written_is_taken_again(licensed, tmp_path, monkeypatch):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    with monkeypatch.context() as m:
        m.setattr(book, "_forget_chapter", lambda *a: (_ for _ in ()).throw(Crash))
        with pytest.raises(Crash):
            take(licensed, bid, src, "The first text.")
    assert book._load(licensed, bid)[1]["chapters"][0]["status"] == "waiting"
    assert take(licensed, bid, src, "The first text.")["chapters_done"] == 1
    assert [p.name for p in Path(book._load(licensed, bid)[0]["folder"]).iterdir()] == ["01 - Chapter 1.wav"]


def test_a_reread_chapter_can_be_taken_again(licensed, readable, tmp_path):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    take(licensed, bid, src, "The first text.")
    out = asyncio.run(book.book_reread(Ctx(licensed.root), {"id": bid, "chapters": [0]}))
    assert (out["chapter_list"][0]["status"], out["audio_s"]) == ("waiting", 0.0)
    assert take(licensed, bid, src, "The first text.")["chapters_done"] == 1


def test_an_m4b_without_a_taken_chapter_is_not_the_books_m4b(licensed, tmp_path, monkeypatch):
    folder = licensed.voice("v")
    folder.mkdir(parents=True)
    (folder / "voice.json").write_text(json.dumps({"id": "v", "name": "V", "preset": "quick"}), encoding="utf-8")
    bid = make_texts(licensed, ("The first text.",), m4b=True)
    read_all(licensed, bid)
    monkeypatch.setattr(book, "_make_m4b", lambda *a, **k: a[3].update(m4b="old.m4b") or "old.m4b")
    asyncio.run(resumed(licensed, bid))
    assert book._load(licensed, bid)[1]["m4b"]
    take(licensed, bid, cloud_file(tmp_path / "away", "new.wav", 1.0), "A new text.")
    assert book._load(licensed, bid)[1]["m4b"] is None


@pytest.mark.parametrize("call", ["book_cancel", "book_delete"])
def test_a_change_waits_for_a_chapter_that_is_being_taken(licensed, tmp_path, monkeypatch, call):
    bid = make_texts(licensed)
    src = cloud_file(tmp_path / "away")
    copy, copying, go_on = shutil.copyfile, threading.Event(), threading.Event()

    def slow(*args):
        copying.set()
        assert go_on.wait(10)
        return copy(*args)

    monkeypatch.setattr(book.shutil, "copyfile", slow)

    async def main():
        ctx, chapter = Ctx(licensed.root), {"title": "T", "text": "The first text."}
        taking = asyncio.ensure_future(book.book_take(ctx, {"id": bid, "chapter": chapter, "path": str(src)}))
        await asyncio.to_thread(copying.wait, 10)
        change = asyncio.ensure_future(getattr(book, call)(ctx, {"id": bid}))
        await asyncio.sleep(0.1)
        assert not change.done()
        go_on.set()
        assert (await taking)["chapters_done"] == 1
        await change

    asyncio.run(main())
    assert not book._REREADING
    if call == "book_delete":
        assert not book.book_dir(licensed, bid).exists()
    else:
        assert [cs["status"] for cs in book._load(licensed, bid)[1]["chapters"]] == ["done", "waiting", "waiting"]


def test_a_book_that_goes_during_the_copy_leaves_no_file(licensed, tmp_path, monkeypatch):
    bid = make_texts(licensed)
    folder = Path(book._load(licensed, bid)[0]["folder"])
    copy = shutil.copyfile

    def deletes(*args):
        shutil.rmtree(book.book_dir(licensed, bid))
        return copy(*args)

    monkeypatch.setattr(book.shutil, "copyfile", deletes)
    with pytest.raises(EngineError) as refused:
        take(licensed, bid, cloud_file(tmp_path / "away"), "The first text.")
    assert refused.value.code == "not_found" and list(folder.iterdir()) == []


def test_chapters_past_99_are_named_as_those_of_the_book_and_keep_its_order_in_the_m4b(licensed, tmp_path, monkeypatch):
    texts = [f"The text of chapter {n}." for n in range(1, 121)]
    bid = make_texts(licensed, texts[:10])
    src = tmp_path / "away"
    for n in range(1, 121):
        path = cloud_file(src, f"{n}.wav", 0.01 + n / 1000)
        chapter = {"title": f"Chapter {n}", "text": texts[n - 1], "number": n}
        asyncio.run(book.book_take(Ctx(licensed.root), {"id": bid, "chapter": chapter, "path": str(path)}))
    b, st = book._load(licensed, bid)
    names = [Path(cs["path"]).name for cs in st["chapters"]]
    assert names == [f"{n:02d} - Chapter {n}.wav" for n in range(1, 121)]
    listed = []

    def joins(cmd, *_):
        lines = Path(cmd[cmd.index("-i") + 1]).read_text(encoding="utf-8").splitlines()
        listed.extend(int(Path(line[6:-1]).name.split(" ")[0]) for line in lines)
        return 1, b""

    monkeypatch.setattr(book, "_ffmpeg_with_progress", joins)
    monkeypatch.setattr(book.media, "ffmpeg_path", lambda: "ffmpeg")
    monkeypatch.setattr(book.media, "_ffmpeg_lists", lambda: (None, None, {"aac"}, None))
    book._make_m4b(licensed, bid, b, st)
    assert listed == list(range(1, 121))


def test_a_file_of_another_format_is_not_taken(licensed, tmp_path):
    bid = make_texts(licensed)
    for name in ("chapter.flac", "chapter.txt", "chapter"):
        src = tmp_path / "away" / name
        cloud_file(tmp_path / "away").replace(src)
        with pytest.raises(EngineError) as refused:
            take(licensed, bid, src, "The first text.")
        assert (refused.value.code, refused.value.reason) == ("bad_request", "other_format")
    assert take(licensed, bid, cloud_file(tmp_path / "away", "chapter.WAV"), "The first text.")["chapters_done"] == 1


def test_book_scene_separators_setting_turns_custom_lines_into_scene_pauses(data):
    chapters = [{"title": "Chapter 1", "text": "Scene one.\n\noOo\n\nScene two.", "words": 5}]
    settings = {
        "voice_id": "v",
        "language": "en",
        "read_titles": False,
        "output_format": "wav",
        "m4b": False,
        "scene_separators": ["oOo"],
    }
    bid = book._create(data, "Scenes", None, None, chapters, settings)["id"]
    b, st = book._load(data, bid)
    segs = book._prepare_chapter_locked(data, bid, 0, b, st, Backend().count_tokens, None)
    assert [(s[0], s[1], s[2]) for s in segs] == [
        ("Scene one.", 2000, "scene"),
        ("Scene two.", narration.PAUSES["end"], "end"),
    ]
    assert book._scene_separators({"scene_separators": ["  oOo  ", "", "oOo"]}) == ["oOo"]
    with pytest.raises(EngineError):
        book._scene_separators({"scene_separators": "oOo"})


def test_changing_scene_separators_mid_chapter_updates_remaining_segments(data):
    text = "Scene one.\n\noOo\n\nScene two.\n\noOo\n\nScene three."
    chapters = [{"title": "Chapter 1", "text": text, "words": 8}]
    settings = {
        "voice_id": "v",
        "language": "en",
        "read_titles": False,
        "output_format": "wav",
        "m4b": False,
        "scene_separators": [],
    }
    bid = book._create(data, "Scenes", None, None, chapters, settings)["id"]
    b, st = book._load(data, bid)
    first = book._prepare_chapter_locked(data, bid, 0, b, st, Backend().count_tokens, None)
    assert [s[0] for s in first] == ["Scene one.", "oOo", "Scene two.", "oOo", "Scene three."]

    # Pause after segment 0 ("Scene one.") and add "oOo" as a scene separator.
    st["chapters"][0]["segment"] = 1
    b["settings"]["scene_separators"] = ["oOo"]
    added = book._prepare_chapter_locked(data, bid, 0, b, st, Backend().count_tokens, None)
    assert [(s[0], s[1], s[2]) for s in added] == [
        ("Scene one.", narration.PAUSES["paragraph"], "paragraph"),
        ("Scene two.", 2000, "scene"),
        ("Scene three.", narration.PAUSES["end"], "end"),
    ]

    # Pause again after segment 1 ("Scene two.") and remove "oOo": remaining separator is spoken again.
    b["settings"]["scene_separators"] = []
    removed = book._prepare_chapter_locked(data, bid, 0, b, st, Backend().count_tokens, None)
    assert [s[0] for s in removed] == ["Scene one.", "Scene two.", "oOo", "Scene three."]


def test_add_chapters_ignores_pause_only_paragraphs_for_existing_books(data):
    old_chapters = [{"title": "Chapter 1", "text": "Scene one.\n\nScene two.", "words": 4}]
    settings = {"voice_id": "v", "language": "en", "read_titles": False, "output_format": "wav", "m4b": False}
    bid = book._create(data, "Compat", None, None, old_chapters, settings)["id"]
    reimported = book._clean_chapters(
        [
            {"title": "Chapter 1", "text": "Scene one.\n\n[pause]\n\nScene two."},
            {"title": "Chapter 2", "text": "Next chapter."},
        ]
    )
    assert book._add_chapters(data, bid, reimported) == 1
