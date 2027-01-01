import asyncio

import numpy as np
import pytest
from mimvox_engine import aio, media, tts, watermark
from mimvox_engine.backends import TtsBackend
from mimvox_engine.redub import pauses, render

SR = 16000
TEXT = "He liked this quiet hour very much. Nobody asked him any questions. A girl was waiting at the door."
SENTENCES = (2.8, 2.7, 2.7)  # seconds, as their letters


def voice(seconds, db=-20.0):
    t = np.arange(round(seconds * SR)) / SR
    x = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 6)) * (1 + 0.3 * np.sin(2 * np.pi * 4 * t))
    return (x / np.sqrt(np.mean(x**2)) * 10 ** (db / 20)).astype(np.float32)


def hiss(seconds, db=-62.0):
    return (np.random.default_rng(1).normal(0, 10 ** (db / 20), round(seconds * SR))).astype(np.float32)


def line(gaps=(0.25, 0.3), said=SENTENCES, floor=hiss):
    parts = [voice(said[0])]
    for gap, s in zip(gaps, said[1:], strict=True):
        parts += [floor(gap), voice(s)]
    return np.concatenate(parts)


def found(x):
    gaps = pauses._between(x, SR, [sum(map(str.isalnum, s)) for s in pauses._sentences(TEXT)])
    return [(g.start, g.end) for g in gaps]


def silence(seconds):
    return np.zeros(round(seconds * SR), np.float32)


def test_every_sentence_starts_where_the_original_has_it():
    x = line()
    y = pauses.spread(x, SR, TEXT, 11.0, [(3.8, 0.9), (7.4, 0.8)])
    assert [b for _, b in found(y)] == pytest.approx([3.8, 7.4], abs=0.02)
    assert len(y) / SR == pytest.approx(7.4 + 2.7, abs=0.02)


def test_nothing_that_is_said_is_lost():
    x = line()
    y = pauses.spread(x, SR, TEXT, 11.0, [(3.8, 0.9), (7.4, 0.8)])
    at = 0
    for s in SENTENCES:
        said, n = voice(s), round(s * SR)
        first = at + next(i for i in range(len(y) - at - n + 1) if np.array_equal(y[at + i : at + i + n], said))
        at = first + n
    assert at == len(y)


@pytest.mark.parametrize("starts", [[], [(4.0, 0.5)], [(1.0, 0.1), (2.0, 0.1), (3.0, 0.1)]])
def test_without_the_same_sentences_in_the_original_all_pauses_grow_alike(starts):
    y = pauses.spread(line(), SR, TEXT, 10.0, starts)
    before, after = found(line()), found(y)
    grown = [(b - a) - (d - c) for (a, b), (c, d) in zip(after, before, strict=True)]
    assert grown == pytest.approx([(10.0 - 8.75) / 2] * 2, abs=0.02)


def test_the_line_stays_in_its_place_and_no_pause_grows_too_long():
    y = pauses.spread(line(), SR, TEXT, 9.5, [(5.0, 1.0), (9.0, 1.0)])
    assert len(y) / SR == pytest.approx(9.5, abs=0.02)
    for original, longest in ((0.5, pauses.MOST_S), (2.5, 2.5)):
        y = pauses.spread(line(), SR, TEXT, 30.0, [(9.0, original), (20.0, original)])
        assert [b - a for a, b in found(y)] == pytest.approx([longest] * 2, abs=0.03)


@pytest.mark.parametrize(
    ("x", "text", "place"),
    [
        (line(), TEXT, 8.75 + pauses.SPARE_S - 0.01),
        (line(), TEXT, 5.0),
        (line(), "He liked this quiet hour, nobody asked him any questions, a girl was waiting.", 20.0),
        (voice(8.0), TEXT, 20.0),
        (line(floor=lambda s: hiss(s, -40)), TEXT, 20.0),
        (line(gaps=(0.25, 0.3, 0.3), said=(2.5, 0.3, 2.7, 2.7)), TEXT, 20.0),
        (silence(3.0), TEXT, 20.0),
        (silence(0.0), TEXT, 20.0),
    ],
    ids=["little time", "no time", "one sentence", "no pause", "a breath", "two pauses", "silence", "nothing"],
)
def test_a_line_is_left_alone(x, text, place):
    assert pauses.spread(x, SR, text, place, []) is x


def test_a_pause_keeps_its_own_hiss():
    y = pauses.spread(line(), SR, TEXT, 11.0, [(3.8, 0.9), (7.4, 0.8)])
    a, b = found(y)[0]
    steps = y[round(a * SR) : round(b * SR)][: round((b - a) * 50) * SR // 50 - SR // 50].reshape(-1, SR // 50)
    level = 20 * np.log10(np.sqrt(np.mean(steps.astype(np.float64) ** 2, axis=1)))
    assert np.abs(level + 62).max() < 2.5
    empty = pauses.spread(line(floor=silence), SR, TEXT, 11.0, [(3.8, 0.9), (7.4, 0.8)])
    a, b = found(empty)[0]
    assert not empty[round(a * SR) + 400 : round(b * SR) - 400].any()


def test_when_the_sentences_of_the_original_start():
    words = [(0.5, 0.8, " Hello"), (0.9, 1.2, " there."), (2.0, 2.3, " Who"), (2.3, 2.6, " is"), (2.6, 3.0, " it?")]
    assert pauses.heard([*words, (3.5, 4.0, " Me.")]) == [(2.0, pytest.approx(0.8)), (3.5, pytest.approx(0.5))]
    assert pauses.heard(words[:2]) == pauses.heard([]) == pauses.heard([(None, None, "One."), ("?", 1, "Two.")]) == []
    assert pauses.heard([(0.0, 1.0, "你好。"), (2.0, 3.0, "你是谁？")]) == [(2.0, 1.0)]


class Voice(TtsBackend):
    marks = frozenset({"whisper", "slow"})

    async def synthesize(self, *_args):
        raise AssertionError("a line went past the lanes")


class Lanes:
    def __init__(self, clips):
        self.clips, self.asked, self.behind = clips, [], set()

    def width(self, *_args):
        return 1

    def deeper(self, *_args):
        return 0

    def count(self, *_args):
        pass

    async def synthesize(self, _backend, text, _lang, _ref, params, turn=None, urgent=False):
        self.asked.append((text, params.duration_factor))
        return self.clips[int(params.out_path.name[1:].split("_")[0])]


@pytest.fixture
def dub(monkeypatch, tmp_path):
    async def run_io(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    async def mark_clip(y, _sr):
        return y

    monkeypatch.setattr(render, "SR", SR)
    monkeypatch.setattr(aio, "run_io", run_io)
    monkeypatch.setattr(watermark, "mark_clip", mark_clip)
    monkeypatch.setattr(render, "_load_trimmed", lambda clip: (clip, SR))
    rates = []

    def stretch(y, _sr, rate):
        rates.append(rate)
        return np.resize(y, round(len(y) / rate)), "fake"

    monkeypatch.setattr(media, "time_stretch", stretch)

    def run(segs, clips, worker=None, **how):
        lanes = Lanes(clips)
        monkeypatch.setattr(render, "LANES", lanes)
        args = ("ref.wav", 0.8, "best", worker, "", "", 0.0, tmp_path, lambda *_a, **_k: None)
        track, stats = asyncio.run(render.respeak(segs, segs[-1]["end"] + 1, *args, backend=Voice(), **how))
        return track, stats, lanes.asked, rates

    return run


WORDS = [(0.0, 2.9, "One."), (3.8, 6.5, "Two."), (7.4, 10.1, "Three.")]


def test_a_line_that_ends_too_early_fills_its_place_without_a_new_take(dub):
    segs = [
        {"start": 1.0, "end": 11.1, "text": TEXT, "words": [(a + 1, b + 1, w) for a, b, w in WORDS]},
        {"start": 11.5, "end": 13.5, "text": "And then the next line."},
    ]
    clips = [line(), voice(2.0)]
    _, stats, asked, rates = dub(segs, clips)
    (a, b, _), (c, _, _) = stats["lines"]
    assert (a, b, c) == (1.0, pytest.approx(11.1, abs=0.03), 11.5)
    assert (len(asked), rates) == (2, [])
    _, stats, _, _ = dub(segs, clips, timing="natural")
    assert stats["lines"][0][1] == pytest.approx(1.0 + 8.75)


@pytest.mark.parametrize(
    ("chars", "made", "want"),
    [
        (147, 9.1, []),
        (147, 8.9, [0.89]),
        (147, 5.0, [1 / render.MAX_STRETCH]),
        (117, 8.95, [0.895]),  # asked for as slow as it may be, and still too short
        (117, 5.0, [render.FACTOR_MAX / render.FACTOR_HI]),
    ],
)
def test_one_sentence_is_slowed_a_little_and_no_more(dub, chars, made, want):
    _, stats, asked, rates = dub([{"start": 0.0, "end": 10.0, "text": "x" * chars}], [voice(made)])
    assert asked[0][1] == (1.0 if chars == 147 else render.FACTOR_MAX)
    assert rates == pytest.approx(want, abs=0.001)
    assert (stats["stretched"], len(asked)) == (len(want), 1)


def test_the_speed_the_user_chose_stays():
    assert render.slow_rate(3.0, 0.8, 4.5, 0.8) == pytest.approx(1 / render.MAX_STRETCH)
    assert render.slow_rate(3.0, 1.0, 4.5, 0.8) == pytest.approx(1 / (0.8 * render.FACTOR_HI))
    assert render.slow_rate(3.0, 1.2, 4.5, 0.8) == 1.0


# The first line of a dub by OmniVoice: the letters of its sentences, and when it speaks; three pauses have a breath.
LETTERS = (32, 45, 34, 49, 38)
SPEAKS = [(0.0, 2.91), (3.5, 7.49), (8.22, 10.59), (11.47, 12.9), (13.9, 15.08), (15.22, 16.21), (16.95, 19.73)]
BREATHS = [(7.94, 7.96), (11.06, 11.24), (16.61, 16.62)]
BREATHED = " ".join("A" + "b" * (n - 1) + "." for n in LETTERS)


def breathed(db=-48.0):
    x = hiss(19.73)
    for parts, loud in ((SPEAKS, -20.0), (BREATHS, db)):
        for a, b in parts:
            x[round(a * SR) : round(b * SR)] = voice(b - a, loud)[: round(b * SR) - round(a * SR)]
    return x


def test_a_breath_does_not_split_a_pause():
    gaps = pauses._between(breathed(), SR, list(LETTERS))
    assert [(g.start, g.end) for g in gaps] == [(2.91, 3.5), (7.49, 8.22), (10.59, 11.47), (16.21, 16.95)]
    assert [g.longest[0] for g in gaps] == [2.91, 7.49, 10.59, 16.21]
    assert pauses._between(breathed(db=-35.0), SR, list(LETTERS)) is None
    y = pauses.spread(breathed(), SR, BREATHED, 22.1, [])
    assert len(y) / SR == pytest.approx(19.73 + (1.2 - 0.59) + (1.2 - 0.73) + (1.2 - 0.88) + (1.2 - 0.74), abs=0.02)


@pytest.mark.parametrize("db", [-48.0, -35.0])
def test_a_line_asked_for_as_slow_as_it_may_be_still_fills_its_place(dub, db):
    text = BREATHED + " " * (246 - len(BREATHED))
    segs = [{"start": 0.0, "end": 22.1, "text": text}, {"start": 22.82, "end": 24.4, "text": "The next line is here."}]
    _, stats, asked, rates = dub(segs, [breathed(db), voice(1.58)])
    assert asked[0][1] == render.FACTOR_MAX
    assert stats["lines"][0][1] == pytest.approx(22.1, abs=0.6)
    assert stats["lines"][1][0] == 22.82
    assert rates == ([] if db == -48.0 else [pytest.approx(19.73 / 22.1, abs=0.001)])


def level(x):
    return 20 * np.log10(np.sqrt(np.mean(x[SR // 2 : -SR // 2].astype(np.float64) ** 2)))


def test_the_lines_are_equally_loud_but_for_a_marked_one(dub):
    texts = ["The first line is here.", "The second line is here.", "[whisper] The third line is here."]
    segs = [{"start": 3.0 * i, "end": 3.0 * i + 2, "text": text} for i, text in enumerate(texts)]
    clips = [voice(2.0, db) for db in (-16, -25, -33)]
    for timing in ("keep", "natural"):
        track, *_ = dub(segs, clips, timing=timing)
        loud = [level(track[3 * i * SR : (3 * i + 2) * SR]) for i in range(3)]
        assert loud == pytest.approx([-20, -20, -33], abs=1)


def test_a_converted_line_is_made_as_loud_before_the_mark(dub, monkeypatch):
    done = []

    class Worker:
        async def convert(self, _src, dst, *_args, **_how):
            done.append("converted")
            dst.write_bytes(b"")

    async def one_loudness(_path, text, _style=None):
        done.append(text)

    async def mark(_path):
        done.append("marked")

    monkeypatch.setattr(tts, "one_loudness", one_loudness)
    monkeypatch.setattr(watermark, "mark", mark)
    monkeypatch.setattr(render, "_read_converted", lambda _src, _dst, n, _sr: np.zeros(n, np.float32))
    segs = [{"start": 0.0, "end": 2.0, "text": "A line."}, {"start": 3.0, "end": 5.0, "text": "[whisper] A secret."}]
    dub(segs, [voice(2.0), voice(2.0)], Worker())
    assert done == ["converted", "A line.", "marked", "converted", "marked"]
