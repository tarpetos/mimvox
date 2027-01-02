"""Books, dubs and Speak with several blocks of speech made at once."""

import asyncio
import contextlib
import dataclasses
import itertools
import json
import random
import re
import selectors
import time
import types
import zlib
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import accent, ahead, aio, book, config, lanes, normox, rvc, tts, watermark, zsvc
from mimvox_engine.redub import render
from mimvox_engine.registry import EngineError
from mimvox_engine.speeds import Speeds
from mimvox_engine.timing import TIMING
from mimvox_engine.workerproc import WorkerError
from test_book import Backend, Ctx, make, pause, picks_of, run, spoken_numbers, voice


@pytest.fixture(autouse=True)
def no_quality_checks(monkeypatch):
    monkeypatch.setattr(book, "QUALITY_CHECKS", False)


@pytest.fixture
def data(tmp_path):
    (tmp_path / "tmp").mkdir()
    return config.DataDir(tmp_path)


def block_of(path):
    """``c0_s1`` of ``c0_s1_tts.wav``."""
    return Path(path).name.rpartition("_")[0]


class Traced(Backend):
    def __init__(self, trace):
        self.trace = trace

    async def synthesize(self, seg, lang, ref, p):
        self.trace.append(f"make {block_of(p.out_path)}")
        out = await super().synthesize(seg, lang, ref, p)
        self.trace.append(f"made {block_of(p.out_path)}")
        return out


def speak(data, backend, texts, on_start=None, zs=None):
    segs = [tts.Segment(text, 100) for text in texts]
    ctx = Ctx()

    async def main():
        args = (ctx, "job", data, backend, "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav")
        task = asyncio.ensure_future(tts._generate(*args, accent.Choice("own"), zs=zs))
        if on_start:
            on_start(asyncio.get_running_loop(), task)
        await task

    asyncio.run(main())
    return ctx


def slow_use(monkeypatch, trace, blocks, ahead):
    """Every block is used only when as many are made as may wait, and a moment for one too many."""

    async def mark(path):
        used = sum(line.startswith("use") for line in trace)
        async with asyncio.timeout(10):
            while sum(line.startswith("made") for line in trace) < min(blocks, used + 1 + ahead):
                await asyncio.sleep(0)
        for _ in range(20):
            await asyncio.sleep(0)
        trace.append(f"use {block_of(path)}")

    monkeypatch.setattr("mimvox_engine.watermark.mark", mark)


def one_lane(names, ahead=3):
    """One block at a time, ``ahead`` of them waiting while one is used."""
    out = []
    for i, name in enumerate(names):
        out += [f"use {names[i - ahead - 1]}"] * (i > ahead) + [f"make {name}", f"made {name}"]
    return out + [f"use {name}" for name in names[-ahead - 1 :]]


def test_one_lane_speaks_as_before(data, monkeypatch):
    trace = []
    slow_use(monkeypatch, trace, 6, ahead=3)
    ctx = speak(data, Traced(trace), ["One.", "Two.", "Three.", "Four.", "Five.", "Six."])
    assert trace == one_lane([f"s{i}" for i in range(6)])
    assert [d["index"] for e, d in ctx.events if e == "tts.chunk"] == list(range(6))


def test_one_lane_reads_a_book_as_before(data, monkeypatch):
    trace = []
    slow_use(monkeypatch, trace, 6, ahead=3)
    ctx = run(data, make(data), backend=Traced(trace))
    assert trace == one_lane([f"c{k}_s{i}" for k in range(2) for i in range(3)])
    starts = [(d["chapter"], d["segment"]) for e, d in ctx.events if e == "book.progress"]
    assert starts == [(0, 0), (1, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 2), (1, 3)]


class Clock:
    now = 0.0


class Timers(selectors.DefaultSelector):
    """The time of a loop that has nothing to do goes straight to its next timer."""

    def __init__(self, clock):
        super().__init__()
        self.clock = clock

    def select(self, timeout=None):
        assert timeout is not None, "every task waits and nothing will wake one"
        self.clock.now += max(timeout, 0)
        return super().select(0)


class Say(Backend):
    """Each text sounds its own way; with ``odd``, the first take of one block in ten is far too long or empty."""

    def __init__(self, odd=False, chars_a_second=400):
        self.odd = odd
        self.chars_a_second = chars_a_second

    async def synthesize(self, seg, lang, ref, p):
        key = zlib.crc32(f"{block_of(p.out_path)} {seg}".encode())
        first = Path(p.out_path).stem.endswith("_tts")
        seconds = max(0.2, len(seg) / self.chars_a_second)
        if self.odd and first and key % 10 == 0:
            seconds = 0.0 if key % 20 else seconds * 4
        t = np.arange(int(seconds * 24000)) / 24000
        x = 0.3 * np.sin(2 * np.pi * (170 + key % 20) * t) * (1 + 0.3 * np.sin(2 * np.pi * 3 * t))
        sf.write(p.out_path, x.astype(np.float32), 24000)
        return p.out_path


class FakeLanes:
    """``n`` lanes, first come first served; a block takes ``seconds()``."""

    def __init__(self, monkeypatch, n=1, seconds=lambda: 1.0):
        self.seconds = seconds
        self.free = list(range(n))
        self.n = n
        self.gone = set()
        self.waiting = []
        self.running = {}
        self.asked, self.most, self.turns = [], 0, []
        self.fail = lambda name: None
        monkeypatch.setattr(lanes.LANES, "width", lambda _backend, _lang: self.n + (self.n > 1))
        monkeypatch.setattr(lanes.LANES, "synthesize", self.synthesize)

    def _next(self):
        self.waiting = [w for w in self.waiting if not w.done()]
        while self.free and self.waiting:
            self.waiting.pop(0).set_result(self.free.pop(0))

    async def _lane(self, front=False):
        turn = asyncio.get_running_loop().create_future()
        self.waiting.insert(0 if front else len(self.waiting), turn)
        self._next()
        try:
            return await turn
        except asyncio.CancelledError:
            if turn in self.waiting:
                self.waiting.remove(turn)
            elif not turn.cancelled():
                self.give_back(turn.result())
            raise

    def give_back(self, lane):
        if lane not in self.gone:
            self.free.append(lane)
            self._next()

    def connect(self, lane):
        self.n += 1
        self.give_back(lane)
        for tell in list(lanes.LANES.listeners):
            tell()

    def disconnect(self, lane):
        self.gone.add(lane)
        self.n -= 1
        if lane in self.free:
            self.free.remove(lane)
        if lane in self.running:
            self.running[lane].set()
        for tell in list(lanes.LANES.listeners):
            tell()

    async def synthesize(self, backend, text, lang, reference, params, turn=None, urgent=False, conversion=None):
        name = block_of(params.out_path)
        self.asked.append(name)
        self.turns.append((turn, turn is not None and turn.locked()))
        front = False
        while True:
            lane = await self._lane(front)
            lost = self.running[lane] = asyncio.Event()
            self.most = max(self.most, len(self.running))
            try:
                async with asyncio.timeout(self.seconds()):
                    await lost.wait()
                front = True
            except TimeoutError:
                if (error := self.fail(name)) is not None:
                    raise error from None
                return await backend.synthesize(text, lang, reference, params)
            finally:
                del self.running[lane]
                self.give_back(lane)


@pytest.fixture
def clock(monkeypatch):
    """Books and Speak run on a clock of their own, with every step of a file done at once."""

    async def at_once(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    async def mark(_path):
        await asyncio.sleep(0.01)

    clock = Clock()
    monkeypatch.setattr(aio, "run_io", at_once)
    monkeypatch.setattr(lanes.LANES.host, "alone", {})  # measured by the tests before
    monkeypatch.setattr("mimvox_engine.watermark.mark", mark)
    for module in (book, tts):
        now = types.SimpleNamespace(**{**vars(time), "time": lambda: 1e9 + clock.now})
        monkeypatch.setattr(module, "time", now)
    return clock


def play(clock, body):
    """``body`` on ``clock``; the seconds it took. Nothing it started is left running."""
    begun = clock.now

    async def main():
        await body()
        assert asyncio.all_tasks() == {asyncio.current_task()}
        assert not lanes.LANES.listeners

    def loop():
        out = asyncio.SelectorEventLoop(Timers(clock))
        out.time = lambda: clock.now
        return out

    asyncio.run(main(), loop_factory=loop)
    return clock.now - begun


def read(data, bid, clock, backend, at=(), **how):
    """One session of the book, with ``at``: (seconds, what to do then); its events and its length."""
    ctx = Ctx()
    narrator = dataclasses.replace(voice(backend), **how)

    async def body():
        book._RUNNING[bid] = "job"
        task = asyncio.ensure_future(book._run(ctx, "job", data, bid, {"narrator": narrator}))
        timers = [asyncio.get_running_loop().call_later(s, do, task) for s, do in at]
        await task
        for timer in timers:
            timer.cancel()

    return ctx, play(clock, body)


def long_book(data, chapters=4, paragraphs=5):
    settings = {"voice_id": "v", "language": "en", "read_titles": True, "output_format": "wav", "m4b": False}
    words = "The quick brown fox jumps over the lazy dog and runs away from it. "
    parts = [
        {
            "title": f"Part {k + 1}",
            "text": "\n\n".join(f"{k} {i}. {words * (1 + (k + i) % 4)}" for i in range(paragraphs)),
            "words": 30,
        }
        for k in range(chapters)
    ]
    return book._create(data, "Long", None, None, parts, settings)["id"]


def sound(data, bid):
    _, state = book._load(data, bid)
    assert state["status"] == "done"
    return [sf.read(cs["path"], dtype="int16")[0].tobytes() for cs in state["chapters"]]


def one_lane_sound(monkeypatch, data, clock, backend, **size):
    FakeLanes(monkeypatch, 1)
    bid = long_book(data, **size)
    _, seconds = read(data, bid, clock, backend)
    return sound(data, bid), seconds


@pytest.mark.parametrize("n", [2, 3, 5])
def test_a_book_on_several_lanes_is_the_same_book_sooner(data, monkeypatch, clock, n):
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    rng = random.Random(n)
    delays = [rng.uniform(5, 15) for _ in range(500)]
    spent = iter(delays)
    FakeLanes(monkeypatch, 1, lambda: next(spent))
    alone = long_book(data, chapters=8, paragraphs=12)
    _, single = read(data, alone, clock, Say(True, 40))

    spent = iter(delays)
    several = FakeLanes(monkeypatch, n, lambda: next(spent))
    shared = long_book(data, chapters=8, paragraphs=12)
    ctx, seconds = read(data, shared, clock, Say(True, 40))
    assert sound(data, shared) == sound(data, alone)
    assert several.most == n
    assert len(several.asked) > len(set(several.asked)), "no block was made again"
    assert single / seconds > 0.9 * n
    assert ctx.chapters() == list(range(8))


def test_a_book_on_several_lanes_with_real_threads_and_time(data, monkeypatch):
    rng = random.Random(8)
    sounds = []
    for n in (1, 3):
        fake = FakeLanes(monkeypatch, n, lambda: rng.uniform(0, 0.03))
        bid = long_book(data)
        assert run(data, bid, backend=Say()).chapters() == [0, 1, 2, 3]
        sounds.append(sound(data, bid))
        assert fake.most == n
    assert sounds[0] == sounds[1]


def test_progress_stays_with_the_chapter_that_is_read(data, monkeypatch, clock):
    FakeLanes(monkeypatch, 5)
    ctx, _ = read(data, long_book(data, chapters=6, paragraphs=2), clock, Say())
    seen = [(d["chapter"], d["segment"]) for e, d in ctx.events if e == "book.progress"]
    assert seen == sorted(seen) and [k for k, i in seen if i == 0] == list(range(6))


def test_a_pause_anywhere_keeps_a_whole_beginning_and_resumes_after_it(data, monkeypatch, clock):
    expected, _ = one_lane_sound(monkeypatch, data, clock, Say(), chapters=3, paragraphs=4)
    rng = random.Random(1)
    committed = set()
    for step in itertools.count(1):
        FakeLanes(monkeypatch, 3, lambda: rng.uniform(1, 3))
        bid = long_book(data, chapters=3, paragraphs=4)
        ctx, seconds = read(data, bid, clock, Say(), [(step * 0.37, lambda task, bid=bid: pause(task, bid))])
        if ctx.names("book.done"):
            break
        assert seconds < step * 0.37 + 0.1
        assert ctx.names("book.paused", "book.error") == ["book.paused"]
        assert not (data.tmp / "job").exists()
        _, state = book._load(data, bid)
        read_so_far = [(cs["status"], cs["segment"], cs["segments"]) for cs in state["chapters"]]
        committed.add(sum(i for _, i, _ in read_so_far))
        begun = [k for k, (_, i, _) in enumerate(read_so_far) if i]
        assert all(status == "done" for status, _, _ in read_so_far[: max(0, len(begun) - 1)])
        for k, cs in enumerate(state["chapters"]):
            if cs["status"] == "partial" and cs["segment"]:
                assert [m["i"] for m in cs["stats"]] == list(range(cs["segment"]))
                assert book._pcm_path(data, bid, k).stat().st_size == cs["bytes"]
        FakeLanes(monkeypatch, 1 + step % 3, lambda: rng.uniform(1, 3))
        read(data, bid, clock, Say())
        assert sound(data, bid) == expected
    assert len(committed) > 10


def test_receivers_come_and_go_while_a_book_is_read(data, monkeypatch, clock):
    expected, single = one_lane_sound(monkeypatch, data, clock, Say(), chapters=6)
    rng = random.Random(3)
    fake = FakeLanes(monkeypatch, 1, lambda: rng.uniform(0.5, 1.5))
    bid = long_book(data, chapters=6)
    at = [(2.2, lambda _: fake.connect(1)), (4.4, lambda _: fake.connect(2)), (8.1, lambda _: fake.disconnect(1))]
    at += [(9.3, lambda _: fake.disconnect(2)), (12.0, lambda _: fake.connect(3))]
    _, seconds = read(data, bid, clock, Say(), at)
    assert sound(data, bid) == expected
    assert fake.most == 3 and seconds < single * 0.8


def test_a_receiver_that_connects_during_a_long_block_starts_at_once(data, monkeypatch, clock):
    fake = FakeLanes(monkeypatch, 1, lambda: 300.0)
    bid = long_book(data)
    asked = []

    def look(task):
        asked.append(list(fake.asked))
        if len(asked) == 2:
            pause(task, bid)

    read(data, bid, clock, Say(), [(9.0, look), (10.0, lambda _: fake.connect(1)), (10.1, look)])
    assert asked == [["c0_s0"], ["c0_s0", "c0_s1", "c0_s2"]]


@pytest.mark.parametrize("n", [1, 3])
def test_a_book_waits_for_memory_and_goes_on_from_the_last_segment(data, monkeypatch, clock, n):
    expected, _ = one_lane_sound(monkeypatch, data, clock, Say())
    rng = random.Random(4)
    fake = FakeLanes(monkeypatch, n, lambda: rng.uniform(1, 3))
    short = ["c0_s4", "c1_s1", "c2_s5"]

    def fail(name):
        if name in short:
            short.remove(name)
            return EngineError("no_vram", "the card is full")
        return None

    fake.fail = fail
    bid = long_book(data)
    ctx, _ = read(data, bid, clock, Say())
    assert sound(data, bid) == expected
    assert sum(d.get("stage") == "memory" for e, d in ctx.events if e == "book.progress") == 3


def test_a_book_that_waits_for_memory_goes_on_at_once_with_a_receiver(data, monkeypatch, clock):
    class Other(lanes.Lane):
        def usable(self, _backend):
            return True

        def on_card(self, _backend):
            return True

    def told_and_seconds(at):
        fake, failed = FakeLanes(monkeypatch, 1), []
        monkeypatch.setattr(lanes.LANES, "receivers", [])

        def fail(name):
            if fake.n > 1 or name != "c0_s2":
                return None
            failed.append(name)
            return EngineError("no_memory", "too little")

        def come(_task):
            lanes.LANES.receivers.append(Other())
            fake.connect(1)

        fake.fail = fail
        bid = long_book(data)
        ctx, seconds = read(data, bid, clock, Say(), [(at, come)])
        assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
        return len(failed), [d.get("stage") for e, d in ctx.events if e == "book.progress"], seconds

    failed, stages, soon = told_and_seconds(110.0)  # in the third wait, of 180 s
    assert failed == 3 and stages.count("memory") == 3
    assert soon < 180


def test_waiting_blocks_are_bounded_while_the_first_one_is_slow(data, monkeypatch, clock):
    first = [500.0]
    fake = FakeLanes(monkeypatch, 5, lambda: first.pop() if first else 1.0)
    bid = long_book(data)
    waiting = []

    def look(task):
        waiting.append(len(list((data.tmp / "job").glob("*.wav"))))
        pause(task, bid)

    read(data, bid, clock, Say(), [(400.0, look)])
    assert waiting == [17] and len(fake.asked) == 18


def test_the_time_left_follows_the_receivers(data, monkeypatch, clock):
    fake = FakeLanes(monkeypatch, 4, lambda: 10.0)
    bid = long_book(data, chapters=20, paragraphs=20)
    shown = []

    def leave(_task):
        for lane in (1, 2, 3):
            fake.disconnect(lane)

    def emit(_self, event, d, job=None):
        if event == "book.progress" and "segment_rtf" in d:
            shown.append((clock.now - begun, d["eta_s"]))

    monkeypatch.setattr(Ctx, "emit", emit)
    begun = clock.now
    _, seconds = read(data, bid, clock, Say(), [(500.0, leave)])
    together = [(left, len(fake.asked) * 2.5 - at) for at, left in shown if 100 < at < 500]
    alone = [(left, seconds - at) for at, left in shown if 800 < at < seconds - 100]
    assert len(together) > 50 and len(alone) > 50
    assert all(0.8 < left / really < 1.25 for left, really in together + alone)


def made_audio(data, bid):
    return book.summary(data, *book._load(data, bid))["audio_s"]


def test_the_time_left_counts_the_words_that_are_spoken():
    book_ = {"chapters": [{"chars": 100}, {"chars": 100}]}
    half = {"status": "partial", "chars_done": 150, "chars_spoken": 300, "elapsed_s": 30.0}
    state = {"chapters": [half, {}]}
    assert book._totals(book_, state)["eta_s"] == 90.0
    speeds = {"total": 2.0, "ready_s": 10.0, "convert_s": 3.0}
    reading = {"chapters": [{**half, "audio_s": 30.0}, {}], "status": "running", "speeds": speeds}
    assert book._totals(book_, reading)["eta_s"] == (90 - 10) / 2 + 3
    assert book._totals(book_, {**reading, "status": "paused"})["eta_s"] == 45.0


def test_speak_plays_in_order_and_starts_no_later(data, monkeypatch, clock):
    texts = [f"Sentence number {i} is read aloud." for i in range(12)]
    starts, results = [], []
    for n in (1, 4):
        rng = random.Random(7)
        delays = [2.0] + [rng.uniform(2, 4) for _ in texts]
        FakeLanes(monkeypatch, n, lambda delays=delays: delays.pop(0))
        ctx = Ctx()
        choice = accent.Choice("own")
        segs = [tts.Segment(text, 100) for text in texts]
        args = (ctx, "job", data, Say(), "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav", choice)
        play(clock, lambda args=args: tts._generate(*args))
        chunks = [d for e, d in ctx.events if e == "tts.chunk"]
        assert [d["index"] for d in chunks] == list(range(12))
        assert all(0.5 < d["rtf"] * 0.2 / (3 / n) < 2 for d in chunks[n:])
        starts.append(chunks[0]["ready_s"])
        results.append(sf.read(next(d for e, d in ctx.events if e == "tts.done")["path"])[0].tobytes())
    assert starts[0] == starts[1] and results[0] == results[1]


def test_a_canceled_speak_stops_every_lane(data, monkeypatch, clock):
    fake = FakeLanes(monkeypatch, 3)
    ctx = Ctx()
    segs = [tts.Segment(f"Sentence {i}.", 100) for i in range(12)]
    args = (ctx, "job", data, Say(), "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav")

    async def body():
        task = asyncio.ensure_future(tts._generate(*args))
        asyncio.get_running_loop().call_later(2.5, task.cancel)
        await task

    assert play(clock, body) == pytest.approx(2.5)
    assert ctx.names("tts.done", "tts.error") == ["tts.error"]
    assert not fake.running and not fake.waiting and sorted(fake.free) == [0, 1, 2]


def test_the_converters_turn_is_left_to_the_lanes(data, monkeypatch, clock):
    fake = FakeLanes(monkeypatch, 2)

    class Converter:
        turn = asyncio.Lock()

        async def convert(self, src, dst):
            async with zsvc.gpu_turn(self.turn):
                sf.write(dst, *sf.read(src))

    choice = accent.Choice("own")
    segs = [tts.Segment(f"Sentence {i}.", 100) for i in range(4)]
    args = (Ctx(), "job", data, Say(), "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav", choice)
    play(clock, lambda: tts._generate(*args, zs=Converter()))
    bid = make(data)

    async def body():
        book._RUNNING[bid] = "job"
        read_by = voice(Say())
        read_by.zs = Converter()
        await book._run(Ctx(), "job", data, bid, {"narrator": read_by})

    play(clock, body)
    assert len(fake.turns) == 10 and all(turn is Converter.turn for turn, _ in fake.turns)


def test_the_speed_of_chunks_that_are_ready_together(data):
    second = tts.au.OUT_SR
    ready = [10.0, 10.1, 10.2, 20.0, 20.1, 20.2]
    shown = [tts._rtf(ready[: i + 1], [5 * second] * (i + 1), 3) for i in range(6)]
    assert shown == pytest.approx([2.0, 1.01, 0.68, 0.667, 0.667, 0.667], abs=0.01)
    alone = [tts._rtf(ready[: i + 1], [5 * second] * (i + 1), 1) for i in range(4)]
    assert alone == pytest.approx([2.0, 0.02, 0.02, 1.96])


class Receiver(lanes.Lane):
    """A receiver of the real ``Lanes``; its connection breaks at the seconds in ``dies``."""

    label = "receiver"

    def __init__(self, work, dies=(), card=True):
        super().__init__()
        self.work, self.card = work, card
        self.dies = list(dies)
        self.connected = True

    def usable(self, _backend):
        return self.connected

    def on_card(self, _backend):
        return self.card

    async def make(self, attempt):
        block = attempt.block
        await asyncio.sleep(block.size * self.work)
        if self.dies and asyncio.get_running_loop().time() > self.dies[0]:
            self.dies.pop(0)
            raise EngineError("lost", "the connection broke")
        self.learn(block, attempt.ran())
        return await Say().synthesize(
            block.text, block.lang, "", dataclasses.replace(block.params, out_path=attempt.out)
        )


class Host(Say):
    async def synthesize(self, seg, lang, ref, p):
        await asyncio.sleep((len(seg) + lanes.FIXED_CHARS) * 0.05)
        return await super().synthesize(seg, lang, ref, p)


@pytest.fixture
def real_lanes(monkeypatch):
    def team(*receivers):
        where = lanes.Lanes()
        where.receivers += receivers
        for module in (ahead, book, render, tts):
            monkeypatch.setattr(module, "LANES", where)
        return where

    return team


def test_a_book_through_the_real_lanes(data, clock, real_lanes):
    size = {"chapters": 8, "paragraphs": 12}
    real_lanes()
    alone = long_book(data, **size)
    _, single = read(data, alone, clock, Host())
    expected = sound(data, alone)

    for receivers, faster in (
        ([Receiver(0.05)], 1.9),
        ([Receiver(0.05), Receiver(0.025)], 3.6),
        ([Receiver(0.5)], 1.0),
        ([Receiver(0.05, dies=[60, 200, 210]), Receiver(0.05, dies=[100])], 2.0),
    ):
        for receiver in receivers:
            receiver.dies = [clock.now + s for s in receiver.dies]
        real_lanes(*receivers)
        bid = long_book(data, **size)
        ctx, seconds = read(data, bid, clock, Host())
        assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
        assert sound(data, bid) == expected
        assert single / seconds > faster * 0.97, receivers


def test_a_book_tells_its_speed_of_now_and_who_made_it(data, clock, real_lanes, monkeypatch):
    where, complete = real_lanes(Receiver(0.025), Receiver(0.05)), book._complete
    bid = long_book(data, chapters=8, paragraphs=12)
    made = []
    monkeypatch.setattr(book, "_complete", lambda *args: made.append(dict(where.made)) or complete(*args))
    ctx, seconds = read(data, bid, clock, Host())
    told = [d for e, d in ctx.events if e == "book.progress" and d["speed"]]
    audio = made_audio(data, bid)
    assert told[-1]["speed"] == pytest.approx(audio / seconds, rel=0.25)
    assert "here" in made[0] and len(made[0]) > 1
    assert sum(made[0].values()) == pytest.approx(audio, abs=0.5)


def test_a_pause_with_the_real_lanes_and_one_receiver_less_after_it(data, clock, real_lanes):
    real_lanes()
    alone = long_book(data)
    _, single = read(data, alone, clock, Host())
    for part in range(1, 8):
        real_lanes(Receiver(0.04), Receiver(0.06))
        bid = long_book(data)
        ctx, _ = read(data, bid, clock, Host(), [(single * part / 24, lambda task, bid=bid: pause(task, bid))])
        assert ctx.names("book.done", "book.paused", "book.error") == ["book.paused"]
        assert not (data.tmp / "job").exists()
        real_lanes(Receiver(0.04))
        read(data, bid, clock, Host())
        assert sound(data, bid) == sound(data, alone)


@pytest.mark.parametrize(("work", "card"), [(0.5, False), (0.1, True), (0.05, True), (0.01, True)])
def test_speak_with_a_receiver_starts_no_later_than_alone(data, clock, real_lanes, work, card):
    texts = [f"Sentence number {i} is read aloud, and a few more words." for i in range(12)]
    segs = [tts.Segment(text, 100) for text in texts]
    ready = []
    for receivers in ([], [Receiver(work, card=card)]):
        real_lanes(*receivers)
        ctx = Ctx()
        args = (ctx, "job", data, Host(), "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav")
        play(clock, lambda args=args: tts._generate(*args))
        ready.append([d["ready_s"] for e, d in ctx.events if e == "tts.chunk"])
    alone, helped = ready
    assert all(b <= a + 0.05 for a, b in zip(alone, helped, strict=True))


class HostHeard(Host):
    def __init__(self):
        super().__init__()
        self.heard = {}

    async def synthesize(self, seg, lang, ref, p):
        self.heard[block_of(p.out_path)] = seg
        assert normox._jobs[0] == 1, "its models may change under the job"
        return await super().synthesize(seg, lang, ref, p)


class Helper(Receiver):
    """After ``blocks`` it is gone in the middle of the next one."""

    def __init__(self, work, blocks=10**9):
        super().__init__(work)
        self.heard, self.blocks = {}, blocks

    async def make(self, attempt):
        name = block_of(attempt.block.params.out_path)
        self.heard[name] = attempt.block.text
        if len(self.heard) <= self.blocks:
            return await super().make(attempt)
        await asyncio.sleep(1)
        self.connected = False
        self.last = name
        raise EngineError("lost", "the connection broke")


@pytest.fixture
def no_normox_models(monkeypatch):
    """Indonesian needs none."""
    monkeypatch.setattr(normox, "_models", [None])
    monkeypatch.setattr(normox, "_readers", {})


NUMBERS = "Ia berlari {} km pada 60 km/jam dan membayar Rp 1.500 pada 17 Agustus 1945."


def check_heard(host, helper, alone, stays):
    heard = host.heard | helper.heard
    assert heard == alone
    assert not any(c.isdigit() for text in heard.values() for c in text)
    assert all(alone[name] == text for name, text in [*host.heard.items(), *helper.heard.items()])
    assert len(helper.heard) > 2
    assert helper.connected == stays
    if not stays:
        assert host.heard[helper.last] == helper.heard[helper.last]
    assert normox._jobs[0] == 0


@pytest.mark.parametrize("blocks", [10**9, 3])
def test_a_helper_reads_the_numbers_of_a_book_as_words(data, clock, real_lanes, no_normox_models, blocks):
    settings = {"voice_id": "v", "language": "id", "read_titles": True, "output_format": "wav", "m4b": False}
    parts = [
        {"title": f"Bab {k}", "text": "\n\n".join(NUMBERS.format(10 * k + i) for i in range(5)), "words": 60}
        for k in range(1, 4)
    ]

    def one(backend):
        bid = book._create(data, "Angka", None, None, [dict(p) for p in parts], settings)["id"]
        read(data, bid, clock, backend, lang="id", normox=True)
        assert [c["text"] for c in book._load(data, bid)[0]["chapters"]] == [p["text"] for p in parts]
        return sound(data, bid)

    real_lanes()
    alone = HostHeard()
    expected = one(alone)
    host, helper = HostHeard(), Helper(0.05, blocks)
    real_lanes(helper)
    assert one(host) == expected
    assert "Bab dua." in alone.heard.values()
    check_heard(host, helper, alone.heard, stays=blocks > 3)


def test_a_reading_picked_in_a_pause_goes_to_the_helper_too(data, monkeypatch, clock, real_lanes):
    spoken_numbers(monkeypatch)
    chapters = ["\n\n".join(f"Тут {10 * k + i} слів і ще трохи тексту." for i in range(6)) for k in range(1, 4)]
    plain = [[f"Тут <{10 * k + i}> слів і ще трохи тексту." for i in range(6)] for k in range(1, 4)]
    picked = [[text.replace("<", "обране ").replace(">", "") for text in texts] for texts in plain]
    picks = [p for text in chapters for p in picks_of(text, *(f"обране {n}" for n in re.findall(r"\d+", text)))]
    settings = {"voice_id": "v", "language": "uk", "read_titles": False, "output_format": "wav", "m4b": False}
    monkeypatch.setattr(normox, "MODELS", {})
    how = {"lang": "uk", "normox": True}
    paused_in = set()
    for step in itertools.count(1):
        parts = [{"title": f"Розділ {k}", "text": text, "words": 40} for k, text in enumerate(chapters)]
        bid = book._create(data, "Числа", None, None, parts, settings)["id"]
        host, helper = HostHeard(), Helper(0.05)
        real_lanes(helper)
        ctx, _ = read(data, bid, clock, host, [(2.1 * step, lambda task, bid=bid: pause(task, bid))], **how)
        if ctx.names("book.done"):
            break
        assert ctx.names("book.paused", "book.error") == ["book.paused"]
        assert helper.heard
        spoken = [int(cs.get("segment") or 0) for cs in book._load(data, bid)[1]["chapters"]]
        paused_in |= {(k, 0 < n < 6) for k, n in enumerate(spoken) if n}

        asyncio.run(book.book_settings(Ctx(data.root), {"id": bid, "readings": picks}))
        host, helper = HostHeard(), Helper(0.05)
        real_lanes(helper)
        ctx, _ = read(data, bid, clock, host, **how)
        assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
        left = {f"c{k}_s{i}": picked[k][i] for k, n in enumerate(spoken) for i in range(n, 6)}
        assert host.heard | helper.heard == left
        assert all(left[name] == text for name, text in [*host.heard.items(), *helper.heard.items()])
        assert helper.heard or len(left) < 3
        for k, cs in enumerate(book._load(data, bid)[1]["chapters"]):
            timed = json.loads(Path(cs["segments_path"]).read_text(encoding="utf-8"))["segments"]
            words = plain[k][: spoken[k]] + picked[k][spoken[k] :]
            assert [t["text"] for t in timed] == words
            stats = json.loads((book.book_dir(data, bid) / "stats" / f"{k + 1:03d}.json").read_text(encoding="utf-8"))
            assert [(m["i"], m["chars"]) for m in stats["segments"]] == [(i, len(text)) for i, text in enumerate(words)]
    assert {(0, True), (1, True), (2, True)} <= paused_in


@pytest.mark.parametrize("blocks", [10**9, 3])
def test_a_helper_reads_the_numbers_of_a_dub_as_words(
    tmp_path, monkeypatch, clock, real_lanes, no_normox_models, blocks
):
    async def mark_clip(y, _sr):
        return y

    monkeypatch.setattr(watermark, "mark_clip", mark_clip)
    monkeypatch.setattr(render, "_trim_clip", lambda y, _sr: y)
    segs = [{"start": 7.0 * i, "end": 7.0 * i + 6, "text": NUMBERS.format(i + 2)} for i in range(12)]

    def one(backend):
        out = []

        async def body():
            args = ("ref.wav", 0.8, "best", None, "", "", 0.0, tmp_path, lambda *_, **__: None, 1.0)
            out.append(await render.respeak(segs, 90.0, *args, "id", backend=backend, with_normox=True))

        play(clock, body)
        assert [text for _, _, text in out[0][1]["lines"]] == [s["text"] for s in segs]

    real_lanes()
    alone = HostHeard()
    one(alone)
    host, helper = HostHeard(), Helper(0.05, blocks)
    real_lanes(helper)
    one(host)
    check_heard(host, helper, alone.heard, stays=blocks > 3)


class SharedCard(Host):
    """The voice model of a host, with a converter that is half as fast beside it. ``made``: its own speech, in s."""

    def __init__(self, work, convert):
        super().__init__()
        self.work, self.pace = work, convert
        self.busy, self.made, self.converted = False, 0.0, 0.0
        self.turn = None

    async def synthesize(self, seg, lang, ref, p):
        begun, self.busy = asyncio.get_running_loop().time(), True
        try:
            await asyncio.sleep((len(seg) + lanes.FIXED_CHARS) * self.work)
            return await Say.synthesize(self, seg, lang, ref, p)
        finally:
            self.busy = False
            self.made += asyncio.get_running_loop().time() - begun

    async def convert(self, src, dst, *_args, **_kwargs):
        left = self.pace * sf.info(src).duration
        self.converted += left
        while left > 0:
            await asyncio.sleep(0.1)
            left -= 0.05 if self.busy else 0.1
        sf.write(dst, *sf.read(src))


def speak_with(data, clock, host, texts):
    ctx, choice = Ctx(), accent.Choice("own")
    segs = [tts.Segment(text, 100) for text in texts]
    args = (ctx, "job", data, host, "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, host, 1.0, "wav", choice)
    took = play(clock, lambda: tts._generate(*args))
    return sf.read(next(d for e, d in ctx.events if e == "tts.done")["path"])[0].tobytes(), took


def dub_with(tmp_path, clock, host, texts):
    segs = [{"start": 0.5 * i, "end": 0.5 * i + 0.4, "text": text} for i, text in enumerate(texts)]
    out = []

    async def body():
        args = ("ref.wav", 0.8, "best", host, "", "", 0.0, tmp_path, lambda *_, **__: None, 1.0)
        out.append(await render.respeak(segs, 60.0, *args, "en", timing="natural", backend=host))

    took = play(clock, body)
    return out[0][0].tobytes(), took


@pytest.mark.parametrize("what", ["book", "speak", "dub"])
def test_a_host_that_cannot_keep_up_with_converting_leaves_the_speech_to_the_receiver(
    data, monkeypatch, clock, real_lanes, what
):
    monkeypatch.setattr(render, "_trim_clip", lambda y, _sr: y)
    texts = [f"Sentence number {i} is read aloud. " * (2 + i % 5) for i in range(40)]

    def one(host):
        if what == "speak":
            return speak_with(data, clock, host, texts)
        if what == "dub":
            return dub_with(data.tmp, clock, host, texts)
        bid = long_book(data, chapters=6, paragraphs=10)
        _, took = read(data, bid, clock, host, worker=host)
        return sound(data, bid), took

    real_lanes()
    expected, _ = one(SharedCard(0.02, 20))
    host = SharedCard(0.06, 20)
    real_lanes(Receiver(0.01))
    got, took = one(host)
    assert got == expected
    assert host.made < 0.05 * took
    assert took < 1.08 * host.converted


@pytest.mark.parametrize("convert", [0.5, 2.0])
def test_a_host_that_keeps_up_with_converting_goes_on_speaking(data, clock, real_lanes, convert):
    host = SharedCard(0.05, convert)
    real_lanes(Receiver(0.05))
    bid = long_book(data, chapters=8, paragraphs=12)
    _, took = read(data, bid, clock, host, worker=host)
    assert host.made > 0.8 * took


def test_a_host_speaks_again_once_the_receiver_is_gone(data, clock, real_lanes):
    real_lanes()
    alone = SharedCard(0.02, 20)
    bid = long_book(data)
    read(data, bid, clock, alone, worker=alone)
    host = SharedCard(0.02, 20)
    real_lanes(Helper(0.01, blocks=10))
    helped = long_book(data)
    read(data, helped, clock, host, worker=host)
    assert sound(data, helped) == sound(data, bid)
    assert host.made > 0


def turned(where, receivers, on):
    def turn(_task):
        for receiver in receivers:
            receiver.connected = on
        where.changed()

    return turn


def told(monkeypatch, clock):
    """What the book tells: when, the time left, the speed, and those of the computers."""
    out = []

    def emit(_self, event, d, job=None):
        if event == "book.progress":
            where = book.LANES
            rows = [where.speed(lane) or 0.0 for lane in (where.host, *where.receivers)]
            out.append((clock.now, d["eta_s"], d["speed"], rows))

    monkeypatch.setattr(Ctx, "emit", emit)
    return out


def errors(seen, since, end, parts=(0, 5, 20)):
    """By how much the time left was wrong at ``since`` and so many parts after it."""
    after = [(at, eta) for at, eta, _, _ in seen if at >= since]
    assert after[0][0] - since < 0.2
    return [round(after[n][1] / (end - after[n][0]) - 1, 3) for n in parts]


@pytest.fixture
def three(real_lanes):
    a, b = Receiver(0.05 / 3), Receiver(0.05 / 2)
    a.label, b.label = "a", "b"
    return real_lanes(a, b), a, b


def test_the_book_is_as_fast_as_the_computers_that_work_on_it(data, clock, three, monkeypatch):
    where, a, b = three
    size = {"chapters": 24, "paragraphs": 20}
    seen, begun = told(monkeypatch, clock), clock.now
    bid = long_book(data, **size)
    _, whole = read(data, bid, clock, Host())
    speeds = [(speed, rows) for at, _, speed, rows in seen if at - begun > 0.3 * whole]
    assert all(speed == pytest.approx(sum(rows), abs=0.02) for speed, rows in speeds)
    here, of_a, of_b = (sum(rows[i] for _, rows in speeds) / len(speeds) for i in range(3))
    assert of_a / here == pytest.approx(3, rel=0.15) and of_b / here == pytest.approx(2, rel=0.15)
    assert here + of_a + of_b == pytest.approx(made_audio(data, bid) / whole, rel=0.05)

    seen.clear()
    begun = clock.now
    back = begun + whole
    at = [(whole / 2, turned(where, [a, b], False)), (whole, turned(where, [a], True))]
    _, seconds = read(data, long_book(data, **size), clock, Host(), at)
    off = errors(seen, back, begun + seconds)
    assert abs(off[0]) < 0.2 and abs(off[1]) < 0.1

    seen.clear()
    a.connected = b.connected = True
    begun = clock.now
    _, seconds = read(data, long_book(data, **size), clock, Host(), at[:1])
    off = errors(seen, begun + whole / 2, begun + seconds)
    assert abs(off[0]) < 0.2 and abs(off[1]) < 0.1


class Converts(SharedCard):
    """``shared``: speech and converter slow each other down, else one waits for the other."""

    def __init__(self, work, convert, shared=False):
        super().__init__(work, convert)
        self.shared, self.converting = shared, False
        self.turn = None if shared else asyncio.Lock()

    async def synthesize(self, seg, lang, ref, p):
        self.busy, left = True, (len(seg) + lanes.FIXED_CHARS) * self.work
        try:
            while left > 0:
                await asyncio.sleep(0.1)
                left -= 0.05 if self.converting else 0.1
        finally:
            self.busy = False
        return await Say.synthesize(self, seg, lang, ref, p)

    async def convert(self, *args, **kwargs):
        async with self.turn or contextlib.nullcontext():
            self.converting = True
            try:
                with rvc.CONVERTING:
                    await super().convert(*args, **kwargs)
            finally:
                self.converting = False


def test_the_time_left_where_this_computer_only_converts(data, clock, three, monkeypatch):
    seen, begun = told(monkeypatch, clock), clock.now
    host = Converts(0.05, 12)
    _, seconds = read(data, long_book(data, chapters=20, paragraphs=16), clock, host, zs=host)
    off = [eta / (begun + seconds - at) - 1 for at, eta, _, _ in seen if eta and 0.1 < (at - begun) / seconds < 0.9]
    assert len(off) > 100 and max(map(abs, off)) < 0.2


class ConvertsItself(Receiver):
    async def make(self, attempt):
        made = await super().make(attempt)
        attempt.converted = attempt.block.conversion is not None
        return made


@pytest.mark.parametrize(("helper", "shared"), [(Receiver, True), (Receiver, False), (ConvertsItself, True)])
def test_the_time_left_once_a_slow_host_is_alone(data, clock, real_lanes, monkeypatch, helper, shared):
    far = helper(0.05 / 3)
    where = real_lanes(far)
    seen, begun, host = told(monkeypatch, clock), clock.now, Converts(0.05, 12, shared)
    voices = {"worker": host} if shared else {"zs": host}
    bid = long_book(data, chapters=20, paragraphs=16)
    _, seconds = read(data, bid, clock, host, [(600, turned(where, [far], False))], **voices)
    parts = len([at for at, *_ in seen if at >= begun + 600])
    off = errors(seen, begun + 600, begun + seconds, range(int(0.8 * parts)))
    assert len(off) > 100
    assert max(map(abs, off[:5])) < 0.2 and max(map(abs, off[5:])) < 0.1, off


def test_a_short_break_and_a_pause_keep_the_speeds():
    now = [0.0]
    speeds = Speeds(None, "omnivoice fast", lambda: now[0])
    speeds.there_are(["a"], {})
    assert speeds.total() is None
    for _ in range(30):
        speeds.used("here", 10.0, 100, 5.0, 10.0, 0.0)
        speeds.used("a", 10.0, 100, 0.0, 10 / 3, 0.0)
    before = speeds.adds("a"), speeds.adds("here")
    speeds.there_are([], {})
    assert speeds.total() == speeds.adds("here") == pytest.approx(1.0)
    now[0] = 3.0
    speeds.there_are(["a"], {})
    assert (speeds.adds("a"), speeds.adds("here")) == before

    again = Speeds(json.loads(json.dumps(speeds.kept())), "omnivoice fast", lambda: now[0])
    again.there_are(["a"], {})
    assert (again.adds("a"), again.adds("here")) == pytest.approx((3.0, 1.0))
    other = Speeds(speeds.kept(), "omnivoice best", lambda: now[0])
    other.there_are(["a"], {})
    assert other.total() is None


def test_speech_of_a_computer_that_is_gone_is_nobodys_speed():
    speeds = Speeds(None, "omnivoice fast", lambda: 100.0)
    speeds.there_are([], {})
    for _ in range(10):
        speeds.used("here", 10.0, 100, 10.0, 10.0, 0.0)
    for _ in range(5):
        speeds.used("a", 10.0, 100, 0.0, 10 / 3, 0.0)
    assert speeds.adds("here") == speeds.total() == pytest.approx(1.0)


class Together(Host):
    """A model that works on 16 blocks at once, each of them as long as alone."""

    at_once = 16

    def __init__(self):
        super().__init__()
        self.running, self.most, self.canceled = 0, 0, 0
        self.fails = lambda text: None

    async def synthesize(self, seg, lang, ref, p):
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            if (error := self.fails(seg)) is not None:
                raise error
            return await super().synthesize(seg, lang, ref, p)
        except asyncio.CancelledError:
            self.canceled += 1
            raise
        finally:
            self.running -= 1


def test_a_book_by_a_model_that_works_on_16_blocks_is_the_same_book(data, clock, real_lanes, monkeypatch):
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    size, sounds, times, marked = {"chapters": 8, "paragraphs": 12}, [], [], []

    async def mark(path):
        marked[-1].append(block_of(path))
        await asyncio.sleep(0.01)

    monkeypatch.setattr("mimvox_engine.watermark.mark", mark)
    for host in (Host(True, 40), together := Together()):
        together.odd, together.chars_a_second = True, 40
        where = real_lanes()
        marked.append([])
        bid = long_book(data, **size)
        ctx, seconds = read(data, bid, clock, host)
        assert ctx.names("book.done", "book.paused", "book.error") == ["book.done"]
        assert ctx.chapters() == list(range(8))
        sounds.append(sound(data, bid))
        times.append(seconds)
        assert list(where.made) == ["here"]
    assert sounds[0] == sounds[1] and marked[0] == marked[1]
    assert together.most in (16, 17)  # with the block that is made again
    assert times[0] / times[1] > 5


def test_a_pause_stops_every_block_of_a_model_that_works_on_16(data, clock, real_lanes):
    real_lanes()
    alone = long_book(data)
    read(data, alone, clock, Host())
    host, bid = Together(), long_book(data)
    ctx, _ = read(data, bid, clock, host, [(6, lambda task: pause(task, bid))])
    assert ctx.names("book.done", "book.paused", "book.error") == ["book.paused"]
    assert host.running == 0 and host.canceled > 1
    read(data, bid, clock, host)
    assert sound(data, bid) == sound(data, alone)


def test_speak_and_a_dub_ask_a_model_for_16_blocks_at_once(data, tmp_path, clock, real_lanes, monkeypatch):
    async def mark_clip(y, _sr):
        return y

    monkeypatch.setattr(watermark, "mark_clip", mark_clip)
    monkeypatch.setattr(render, "_trim_clip", lambda y, _sr: y)
    texts = [f"Sentence number {i} is read aloud, and a few more words." for i in range(40)]
    segs = [tts.Segment(text, 100) for text in texts]
    results = []
    for host in (Host(), Together()):
        real_lanes()
        ctx, spoken = Ctx(), []
        args = (ctx, "job", data, host, "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav")
        took = play(clock, lambda args=args: tts._generate(*args))
        assert [d["index"] for e, d in ctx.events if e == "tts.chunk"] == list(range(40))
        most, host.most = getattr(host, "most", 1), 0

        async def dub(host=host, spoken=spoken):
            lines = [{"start": 0.5 * i, "end": 0.5 * i + 0.4, "text": text} for i, text in enumerate(texts)]
            args = ("ref.wav", 0.8, "best", None, "", "", 0.0, tmp_path, lambda *_, **__: None, 1.0)
            spoken.append(await render.respeak(lines, 60.0, *args, "en", timing="natural", backend=host))

        dubbed = play(clock, dub)
        speech = sf.read(next(d for e, d in ctx.events if e == "tts.done")["path"])[0].tobytes()
        results.append((speech, spoken[0][0].tobytes(), took, dubbed, most, host.most))
    one, many = results
    assert one[:2] == many[:2]
    assert one[2] / many[2] > 8 and one[3] / many[3] > 8
    assert many[4:] == (16, 16)


def test_a_block_that_fails_ends_the_others_of_its_job(data, clock, real_lanes):
    real_lanes()
    host, ctx = Together(), Ctx()
    host.fails = lambda text: EngineError("internal", "no") if text.startswith("Number 5") else None
    segs = [tts.Segment(f"Number {i} of the sentences to be read.", 100) for i in range(30)]
    args = (ctx, "job", data, host, "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav")
    play(clock, lambda: tts._generate(*args))
    assert ctx.events[-1][0] == "tts.error"
    assert host.running == 0 and host.canceled > 1


class Converter:
    """Stands for the process of the zero-shot converter."""

    def __init__(self, seconds, at_once=zsvc.AT_ONCE, trace=None):
        self.seconds, self.turns = seconds, zsvc.Turns(at_once)
        self.trace = [] if trace is None else trace
        self.running, self.most, self.canceled = 0, 0, 0
        self.fails = lambda name: None
        self.warmed = []

    def is_warm(self, _ref):
        return False

    async def warm(self, ref, makes_room):
        assert not makes_room
        self.warmed.append(ref)

    async def convert(self, src, dst, ref, timeout, steps):
        name = block_of(src)
        self.running += 1
        self.most = max(self.most, self.running)
        self.trace.append(f"convert {name}")
        try:
            if (error := self.fails(name)) is not None:
                raise error
            await asyncio.sleep(self.seconds)
            sf.write(dst, *sf.read(src))
            return self.seconds
        except asyncio.CancelledError:
            self.canceled += 1
            raise
        finally:
            self.running -= 1

    def bound(self):
        return zsvc.Bound(self, "ref.wav", self.turns)


@pytest.fixture
def native(monkeypatch):
    clip = types.SimpleNamespace(gender="male", path="native.wav", text="Said.")
    found = types.SimpleNamespace(ref=clip, index_rate=0.0, pitch=0, converter="zero-shot", fields=dict)
    monkeypatch.setattr(accent, "prepare", lambda *_: found)
    return accent.Choice("native-us", converter="zero-shot")


def test_blocks_are_converted_beside_a_model_that_works_on_16(data, clock, real_lanes, native, monkeypatch):
    monkeypatch.setattr("mimvox_engine.timing.time", types.SimpleNamespace(monotonic=lambda: clock.now))
    size, sounds, times = {"chapters": 4, "paragraphs": 30}, [], []
    for host, at_once in ((Host(), 1), (together := Together(), zsvc.AT_ONCE)):
        real_lanes()
        converter, bid = Converter(1.0, at_once), long_book(data, **size)
        ctx, seconds = read(data, bid, clock, host, zs=converter.bound(), choice=native)
        assert ctx.chapters() == list(range(4))
        assert converter.most == at_once and converter.running == 0
        assert converter.warmed == (["ref.wav"] if at_once > 1 else [])
        told = next(d["timing"]["conversions"] for e, d in ctx.events if e == "book.done")
        assert (told.pop("waited") > 1) == (at_once > 1)
        assert told == {
            "times": 124,
            "seconds": 124.0,
            "at_once": at_once,
            "short": 0,
            "allowed": at_once,
            "held": 124.0,
        }
        sounds.append(sound(data, bid))
        times.append(seconds)
    assert sounds[0] == sounds[1]
    assert together.most == 16
    _, unconverted = read(data, long_book(data, **size), clock, Together())
    assert times[1] < 1.1 * unconverted < 124


def test_a_block_that_is_converted_leaves_its_place_at_the_model(data, clock, real_lanes, native):
    real_lanes()
    host, converter = Together(), Converter(10.0)
    ctx, bid = Ctx(), long_book(data, chapters=1, paragraphs=80)
    at_model = []

    async def body():
        book._RUNNING[bid] = "job"
        loop = asyncio.get_running_loop()
        loop.call_later(20, lambda: at_model.append((host.running, converter.running)))
        narrator = dataclasses.replace(voice(host), zs=converter.bound(), choice=native)
        await book._run(ctx, "job", data, bid, {"narrator": narrator})

    play(clock, body)
    assert at_model == [(16, zsvc.AT_ONCE)]


def test_speak_converts_beside_a_model_that_works_on_16(data, clock, real_lanes, native):
    segs = [tts.Segment(f"Sentence number {i} is read aloud.", 100) for i in range(40)]
    speech, times = [], []
    for host, at_once in ((Host(), 1), (Together(), zsvc.AT_ONCE)):
        real_lanes()
        ctx, converter = Ctx(), Converter(1.0, at_once)
        args = (ctx, "job", data, host, "en", "ref.wav", segs, 0.8, "best", "", "", 0.0, None, 1.0, "wav", native)
        zs = converter.bound()
        times.append(play(clock, lambda args=args, zs=zs: tts._generate(*args, zs=zs)))
        assert [d["index"] for e, d in ctx.events if e == "tts.chunk"] == list(range(40))
        assert converter.most == at_once
        speech.append(sf.read(next(d for e, d in ctx.events if e == "tts.done")["path"])[0].tobytes())
    assert speech[0] == speech[1]
    assert times[1] < 20 and times[0] > 100


def test_one_lane_converts_a_block_when_it_is_used(data, monkeypatch, native):
    trace = []
    slow_use(monkeypatch, trace, 6, ahead=3)
    blocks = [f"s{i}" for i in range(6)]
    choice = types.SimpleNamespace(**vars(native), fields=native.fields)
    monkeypatch.setattr(accent, "Choice", lambda *_: choice)
    speak(data, Traced(trace), [f"{i}." for i in range(6)], zs=Converter(0, 1, trace).bound())
    assert [line for line in trace if not line.startswith("convert")] == one_lane(blocks)
    for name, before in zip(blocks[1:], blocks, strict=False):
        assert trace.index(f"convert {name}") > trace.index(f"use {before}")


@pytest.mark.parametrize("how", ["fails", "is canceled"])
def test_conversions_under_way_end_with_their_job(data, clock, real_lanes, native, how):
    real_lanes()
    host, converter, bid = Together(), Converter(3.0), long_book(data)
    if how == "fails":
        converter.fails = lambda name: zsvc.ZsvcError("no") if name == "c2_s2" else None
    at = [] if how == "fails" else [(10, lambda task: pause(task, bid))]
    ctx, _ = read(data, bid, clock, host, at, zs=converter.bound(), choice=native)
    ended = "book.error" if how == "fails" else "book.paused"
    assert ctx.names("book.done", "book.paused", "book.error") == [ended]
    assert converter.running == host.running == 0 and converter.canceled >= 1


def test_a_block_made_again_does_not_hold_up_a_model_that_works_on_16(data, clock, real_lanes, monkeypatch):
    """The first takes of one block in five are refused."""
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    tags = []

    class Odd(Together):
        async def synthesize(self, seg, lang, ref, p):
            name, _, tag = Path(p.out_path).stem.rpartition("_")
            tags.append(tag)
            out = await super().synthesize(seg, lang, ref, p)
            if tag == "tts" and int(name.partition("_s")[2]) % 5 == 4:
                sf.write(out, np.full(5 * 24000, 0.1, np.float32), 24000)
            return out

    def deviation(_self, m):
        return (2.0, ["pace"]) if m["dur"] == 5.0 else (0.0, [])

    size, seconds = {"chapters": 1, "paragraphs": 100}, []
    for refuses in (lambda _self, _m: (0.0, []), deviation):
        monkeypatch.setattr(book.narration.Judge, "deviation", refuses)
        real_lanes()
        tags.clear()
        bid = long_book(data, **size)
        ctx, took = read(data, bid, clock, Odd())
        seconds.append(took)
    done = next(d for e, d in ctx.events if e == "book.done")
    quality = done["timing"]["again"]["quality"]
    assert done["retries"] == quality["times"] == quality["needed"] == tags.count("tts2") >= 20
    assert seconds[1] < 1.4 * seconds[0]


def test_a_take_made_again_for_nothing_is_not_used(data, clock, real_lanes, monkeypatch):
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    real_lanes()
    size = {"chapters": 1, "paragraphs": 10}
    alone, bid = long_book(data, **size), long_book(data, **size)
    monkeypatch.setattr(book.narration.Judge, "deviation", lambda *_: (0.0, []))
    read(data, alone, clock, Host())
    asked = itertools.count()

    def only_at_first(_self, _m):
        """The look right after a block is made comes before the one in the order of the book."""
        return (2.0, ["pace"]) if next(asked) == 0 else (0.0, [])

    monkeypatch.setattr(book.narration.Judge, "deviation", only_at_first)
    ctx, _ = read(data, bid, clock, Together())
    done = next(d for e, d in ctx.events if e == "book.done")
    quality = done["timing"]["again"]["quality"]
    assert (done["retries"], quality["times"], quality["needed"]) == (0, 1, 0)
    assert sound(data, bid) == sound(data, alone)
    assert not lanes.LANES._makers


class Refused(Together):
    """The first take of ``c0_s5`` is odd; ``other`` is called when another one of it is asked for."""

    other = staticmethod(lambda: None)

    async def synthesize(self, seg, lang, ref, p):
        name, _, tag = Path(p.out_path).stem.rpartition("_")
        if tag != "tts":
            self.other()
        with TIMING.get().request(self.at_once) as answer:
            out = await super().synthesize(seg, lang, ref, p)
            answer["gen_s"] = 2.0
        if (name, tag) == ("c0_s5", "tts"):
            sf.write(out, np.full(5 * 24000, 0.1, np.float32), 24000)
        return out


def refused(monkeypatch, looks):
    """The judge refuses the odd take at the looks at it that are in ``looks``: 0 is right after it is made."""
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    seen = itertools.count()

    def deviation(_self, m):
        return (2.0, ["pace"]) if m["dur"] == 5.0 and next(seen) in looks else (0.0, [])

    monkeypatch.setattr(book.narration.Judge, "deviation", deviation)
    monkeypatch.setattr(book.narration.Judge, "level_fix_db", lambda *_: 0.0)


@pytest.mark.parametrize("looks", [(0, 1), (1,), (0,)])
def test_takes_made_and_takes_needed_are_told_apart(data, clock, real_lanes, native, monkeypatch, looks):
    """Their seconds are those of the work: 2 at the model and 5 at the converter, where others wait too."""
    refused(monkeypatch, looks)
    real_lanes()
    bid = long_book(data, chapters=1, paragraphs=40)
    ctx, _ = read(data, bid, clock, Refused(), zs=Converter(5.0).bound(), choice=native)
    done = next(d for e, d in ctx.events if e == "book.done")
    needed = int(1 in looks)
    assert done["timing"]["again"]["quality"] == {"times": 1, "needed": needed, "seconds": 7.0}
    assert done["retries"] == needed


@pytest.mark.parametrize("needed", [False, True])
def test_a_take_made_ahead_that_fails_ends_the_book_only_when_it_is_needed(
    data, clock, real_lanes, monkeypatch, needed
):
    refused(monkeypatch, (0, 1) if needed else (0,))
    real_lanes()
    host, tried = Refused(), []

    def other():
        tried.append(1)
        raise EngineError("internal", "no")

    host.other = other
    ctx, _ = read(data, long_book(data, chapters=1, paragraphs=40), clock, host)
    assert ctx.names("book.done", "book.error") == ["book.error" if needed else "book.done"]
    assert len(tried) == 1 + needed


class SmallCard:
    """The client of a converter that has room for ``fits`` conversions at once; making room is counted."""

    def __init__(self, fits):
        self.fits, self.running, self.failed, self.made_room = fits, 0, 0, 0
        self.most_since = 0  # ... the last one that failed
        self.on_release = []

    def alive(self):
        return True

    async def call(self, op, params, timeout, makes_room):
        if op == "warm":
            raise WorkerError("no_vram", "CUDA out of memory")
        self.running += 1
        self.most_since = max(self.most_since, self.running)
        try:
            await asyncio.sleep(0.5)
            if self.running > self.fits:
                self.failed, self.most_since = self.failed + 1, 0
                self.made_room += makes_room
                raise WorkerError("no_vram", "CUDA out of memory")
            await asyncio.sleep(0.5)
            sf.write(params["out"], *sf.read(params["in"]))
            return {"elapsed": 1.0}
        finally:
            self.running -= 1


@pytest.mark.parametrize("fits", [1, 2, 3])
def test_conversions_that_do_not_fit_together_leave_the_speech_model_alone(
    data, clock, real_lanes, native, monkeypatch, fits
):
    monkeypatch.setattr("mimvox_engine.workerproc._CLIENTS", [])
    where = real_lanes()
    card, team = SmallCard(fits), zsvc.ZsvcTeam("model", "python", "cuda")
    team._host = lambda: card
    monkeypatch.setattr("mimvox_engine.timing.time", types.SimpleNamespace(monotonic=lambda: clock.now))
    size = {"chapters": 2, "paragraphs": 30}
    alone, bid = long_book(data, **size), long_book(data, **size)
    read(data, alone, clock, Host())
    ctx, _ = read(data, bid, clock, Together(), zs=zsvc.Bound(team, "ref.wav", team.turns), choice=native)
    assert ctx.names("book.done", "book.error") == ["book.done"]
    assert "memory" not in [d.get("stage") for _, d in ctx.events]
    assert card.failed >= 1 and card.made_room == 0
    assert card.most_since == team.turns.most <= fits
    told = next(d["timing"]["conversions"] for e, d in ctx.events if e == "book.done")
    assert (told["short"], told["allowed"]) == (card.failed, team.turns.most)
    assert told["held"] >= told["seconds"] + 0.5 * card.failed
    assert sound(data, bid) == sound(data, alone)
    assert where.converting == 0


def test_a_book_says_where_its_time_went(data, monkeypatch):
    monkeypatch.setattr(book, "QUALITY_CHECKS", True)
    takes = {}

    class Odd(Backend):
        async def synthesize(self, seg, lang, ref, p):
            name, _, tag = Path(p.out_path).stem.rpartition("_")
            takes.setdefault(tag, []).append(name)
            await asyncio.sleep(0.06)
            seconds = {("c1_s0", "tts"): 0.0, ("c1_s1", "tts"): 3.0}.get((name, tag), 0.4)
            t = np.arange(int(seconds * 24000)) / 24000
            sf.write(p.out_path, (0.3 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), 24000)
            return p.out_path

    monkeypatch.setattr(
        book.narration.Judge, "deviation", lambda _self, m: (2.0, ["pace"]) if m["dur"] > 1 else (0.0, [])
    )
    told = next(d["timing"] for e, d in run(data, make(data), backend=Odd()).events if e == "book.done")
    assert (takes["empty0"], takes["tts2"]) == (["c1_s0"], ["c1_s1"])
    assert told["blocks"] == 6 and told["model"] is None and told["making_s"] >= 0.1
    assert [told["again"][why]["times"] for why in ("quality", "empty", "too_long")] == [1, 1, 0]
    assert [told["again"][why]["needed"] for why in ("quality", "empty", "too_long")] == [1, 1, 0]
    assert told["again"]["quality"]["seconds"] >= 0.1 and told["again"]["empty"]["seconds"] >= 0.1
    assert min(told[at] for at in ("text_s", "first_asked_s", "after_s")) >= 0
