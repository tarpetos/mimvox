import asyncio
import contextlib
import importlib.util
import json
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import accent, backends, config, results, tts, watermark
from mimvox_engine.backends import SynthParams, clone
from mimvox_engine.backends.whole import MORE, SPARE, Clip, Whole
from test_watermark import Backend, Ctx

SR = 8000
# As long as the piece of a dub of which dots.tts left out the end.
FIVE = (
    "He liked the hour before the town woke up and the street was still. The ovens hummed, the windows were dark, and "
    "nobody asked him any questions. This morning, however, somebody was already waiting at the door. It was a girl of "
    "about ten, in a yellow coat that was much too large for her. She held a sheet of paper with both hands, as if the "
    "wind might take it."
)
LINE = "Every evening the keeper climbed the stairs and lit the lamp."
LETTERS = sum(map(str.isalnum, LINE))


def buzz(seconds):
    return (0.1 * np.sin(2 * np.pi * 150 * np.arange(round(seconds * SR)) / SR)).astype(np.float32)


class Model:
    """Speaks for the given seconds, one number a take and then the last one again, or as long as a text needs."""

    def __init__(self, *seconds, a_letter=0.07):
        self.seconds, self.a_letter, self.asked, self.made = list(seconds), a_letter, [], []

    def __call__(self, text):
        self.asked.append(text)
        given = self.seconds.pop(0) if self.seconds else None
        self.made.append(buzz(self.a_letter * sum(map(str.isalnum, text)) if given is None else given))
        return self.made[-1], SR


@pytest.fixture
def synth(monkeypatch, tmp_path):
    """The ``synth`` of a worker, whose model is ``say``."""
    torch = types.SimpleNamespace(inference_mode=contextlib.nullcontext)
    monkeypatch.setitem(sys.modules, "torch", torch)
    path = Path(clone.__file__).with_name("clone_worker.py")
    spec = importlib.util.spec_from_file_location("mimvox_clone_worker_whole", path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    clip = tmp_path / "clip.wav"
    sf.write(clip, buzz(3), SR)

    def ask(name, say, *requests):
        ops = {}
        monkeypatch.setattr(worker.kit, "pick_device", lambda *_: "cpu")
        monkeypatch.setattr(
            worker.kit,
            "Worker",
            lambda _name, _inp, _out, given: types.SimpleNamespace(run=lambda: ops.update(given)),
        )
        given = types.SimpleNamespace(model_dir="models", device="cpu")
        worker.run(name, None, None, given, lambda *_: "model", lambda _model, text, *_: say(text))
        out = str(tmp_path / "out.wav")
        return [ops["synth"]({"lang": "en", "ref": str(clip), "out": out, **request}) for request in requests]

    return ask


MODELS = ("dots", "zonos", "qwen", "voxcpm", "chatterbox")


@pytest.mark.parametrize("name", MODELS)
def test_a_piece_that_ends_far_too_early_is_made_again(synth, name):
    say = Model(10.4, 22.7)
    (answer,) = synth(name, say, {"text": FIVE})
    assert len(say.asked) == 2
    assert answer["duration_s"] == pytest.approx(22.7, abs=0.01)
    assert "unsaid" not in answer


@pytest.mark.parametrize("name", MODELS)
def test_a_piece_that_passes_is_as_the_model_made_it(synth, name, tmp_path):
    say = Model()
    (answer,) = synth(name, say, {"text": LINE})
    assert len(say.asked) == 1
    assert set(answer) == {"out", "sr", "duration_s", "gen_s"}
    sf.write(tmp_path / "as_made.wav", say.made[0], SR, subtype="PCM_16")
    assert np.array_equal(sf.read(answer["out"], dtype="int16")[0], sf.read(tmp_path / "as_made.wav", dtype="int16")[0])


def test_a_piece_that_passes_is_the_very_same_sound():
    say = Model()
    x, sr, unsaid = Whole().speak(say, LINE, "en", "voice")
    assert x is say.made[0]
    assert (sr, unsaid) == (SR, False)


def test_after_a_second_short_take_every_sentence_is_read_by_itself():
    say = Model(10.4, 9.0)
    x, sr, unsaid = Whole().speak(say, FIVE, "en", "voice")
    assert say.asked[:2] == [FIVE, FIVE]
    assert " ".join(say.asked[2:]) == FIVE
    assert len(say.asked) == 2 + 5
    assert len(x) / sr == pytest.approx(0.07 * sum(map(str.isalnum, FIVE)) + 4 * 0.2, abs=0.2)
    assert not unsaid


def test_the_longest_take_is_kept_and_told_when_all_are_short(synth):
    say = Model(1.0, 1.5, 1.2, 1.1)
    (answer,) = synth("dots", say, {"text": LINE})
    assert len(say.asked) == 3
    assert answer["duration_s"] == pytest.approx(1.5, abs=0.01)
    assert answer["unsaid"] is True


# ZONOS3-Small left out the last of these four sentences, after eight pieces at 0.077 seconds a letter.
LOST = (
    "Martha read it three times. Then she folded the paper, put it in her coat and looked at the great lamp. The glass "
    "was dusty, but nothing seemed to be broken."
)


def after_eight_pieces():
    whole = Whole()
    for _ in range(8):
        whole.speak(Model(a_letter=0.077), LINE, "en", "voice")
    return whole


def test_a_lost_sentence_of_a_short_piece_is_noticed():
    say = Model(5.94, 9.3)
    x, sr, unsaid = after_eight_pieces().speak(say, LOST, "en", "voice")
    assert (len(say.asked), len(x) / sr, unsaid) == (2, 9.3, False)
    say = Model(5.94, 5.9, 1.5, 2.0, 1.5)
    x, sr, unsaid = after_eight_pieces().speak(say, LOST, "en", "voice")
    assert say.asked[:2] == [LOST, LOST] and " ".join(say.asked[2:]) == LOST
    assert (round(len(x) / sr, 2), unsaid) == (5.94, True)


def test_a_piece_that_is_only_quick_is_made_once_more_and_not_named():
    say = Model(0.055 * LETTERS, 0.054 * LETTERS)
    x, _, unsaid = after_eight_pieces().speak(say, LINE, "en", "voice")
    assert say.asked == [LINE, LINE] and x is say.made[0] and not unsaid


def test_pieces_made_at_once_share_the_new_takes():
    whole, lock, asked = Whole(), threading.Lock(), []
    together = threading.Barrier(16)

    def say(text):
        with lock:
            first = text not in asked
            asked.append(text)
        if first:
            together.wait(30)
        return buzz(0.5), SR

    texts = [f"{LINE} {i}" for i in range(16)]
    with ThreadPoolExecutor(16) as pool:
        made = list(pool.map(lambda text: whole.speak(say, text, "en", text), texts))
    assert all(unsaid for _, _, unsaid in made)
    assert SPARE <= len(asked) - 16 <= SPARE + 16 * MORE


def test_the_new_takes_of_a_job_are_bounded():
    whole, say, pieces = Whole(), Model(a_letter=0.01), 200
    for i in range(pieces):
        whole.speak(say, LINE, "en", f"voice {i}")
    assert len(say.asked) <= pieces + SPARE + MORE * pieces


def test_a_voice_that_is_that_fast_is_soon_left_alone():
    whole, say = Whole(), Model(a_letter=0.04)
    told = [whole.speak(say, LINE, "en", "voice")[2] for _ in range(10)]
    assert not any(told[3:])
    assert len(say.asked) <= 10 + SPARE


def test_the_clip_says_how_fast_the_voice_is():
    say = Model(a_letter=0.04)
    _, _, unsaid = Whole().speak(say, LINE, "en", "voice", Clip(LINE, 0.042 * LETTERS))
    assert (len(say.asked), unsaid) == (1, False)


def test_a_slow_voice_is_measured_by_its_own_pace():
    whole = Whole()
    for _ in range(3):
        whole.speak(Model(a_letter=0.1), LINE, "en", "voice")
    say = Model(0.06 * LETTERS, 0.1 * LETTERS)
    whole.speak(say, LINE, "en", "voice")
    assert len(say.asked) == 2
    say = Model(0.06 * LETTERS)
    assert not whole.speak(say, LINE, "en", "another voice")[2]
    assert len(say.asked) == 1


def test_a_style_is_neither_measured_by_the_voice_nor_a_measure_of_it():
    whole = Whole()
    for _ in range(5):
        whole.speak(Model(a_letter=0.1), LINE, "en", "voice")
    say = Model(a_letter=0.06)
    for _ in range(5):
        whole.speak(say, LINE, "en", "voice", styled=True)
    assert len(say.asked) == 5
    say = Model(0.06 * LETTERS, 0.1 * LETTERS)
    whole.speak(say, LINE, "en", "voice")
    assert len(say.asked) == 2


@pytest.mark.parametrize(
    ("lang", "text", "seconds"),
    [  # fast readings: 6 syllables a second in Chinese and Thai, 7 in Korean, 9 morae in Japanese
        ("zh", "他喜欢小镇醒来之前的那个时辰，炉子嗡嗡作响，窗外一片漆黑，没有人问他任何问题。", 36 / 6),
        ("ja", "彼は町が目を覚ます前の時間が好きだった。窓の外は暗く、誰も彼に質問をしなかった。", 52 / 9),
        ("ja", "コーヒーとチョコレートケーキをテーブルのうえにおいてください。", 29 / 9),
        ("ko", "그는 마을이 깨어나기 전의 시간을 좋아했다. 창밖은 어두웠고 아무도 그에게 묻지 않았다.", 36 / 7),
        ("th", "เขาชอบช่วงเวลาก่อนที่เมืองจะตื่น หน้าต่างยังมืดอยู่และไม่มีใครถามอะไรเขาเลย", 25 / 6),
        ("vi", "Ông thích khoảng thời gian trước khi thị trấn thức giấc và không ai hỏi ông điều gì cả.", 20 / 5.5),
        ("zh", "他用ChatGPT和OpenAI的API写了一个Python程序，然后把它放到GitHub上。", 42 / 6),
    ],
)
def test_other_scripts_raise_no_false_alarm(lang, text, seconds):
    say = Model(seconds, seconds)
    _, _, unsaid = Whole().speak(say, text, lang, "voice")
    assert (len(say.asked), unsaid) == (2 if lang == "vi" else 1, False)


@pytest.mark.parametrize("text", ["Come in.", "He said so.", "...", "So?"])
def test_a_few_words_are_not_judged(text):
    say = Model(0.2)
    assert not Whole().speak(say, text, "en", "voice")[2]
    assert len(say.asked) == 1


def test_silence_is_no_speech_and_breaks_nothing():
    _, _, unsaid = Whole().speak(lambda _text: (np.zeros(SR, np.float32), SR), LINE, "en", "voice")
    assert unsaid
    assert Whole().speak(lambda _text: (np.zeros(0, np.float32), SR), LINE, "en", "voice")[2]


@pytest.mark.parametrize("model", [clone.QWEN, clone.ZONOS_SMALL])
@pytest.mark.parametrize(("answer", "told"), [({"unsaid": True}, [LINE]), ({}, [])])
def test_the_engine_hears_of_it_from_the_worker(monkeypatch, tmp_path, answer, told, model):
    async def call(*_args, **_limits):
        return answer

    async def nothing(*_args):
        return {}

    monkeypatch.setattr(model, "_check_ready", lambda *_: None)
    monkeypatch.setattr(model, "_ensure_loaded", nothing)
    monkeypatch.setattr(model, "_prompt", nothing)
    monkeypatch.setattr(model, "_call", call)

    async def body():
        backends.UNSAID.set(unsaid := [])
        await model.synthesize(LINE, "en", "ref.wav", SynthParams(tmp_path / "out.wav"))
        return unsaid

    assert asyncio.run(body()) == told


class Short(Backend):
    async def synthesize(self, text, lang, ref, params):
        sf.write(params.out_path, np.tile(buzz(0.5), 2), SR)
        if "short" in text:
            backends.may_lack_words(text)
        return params.out_path


@pytest.mark.parametrize("texts", [["A short one.", "A good one.", "Another short one."], ["A good one."]])
def test_speak_names_the_texts_in_its_result(monkeypatch, tmp_path, texts):
    async def mark(_path):
        pass

    monkeypatch.setattr(watermark, "mark", mark)
    ctx, segs = Ctx(), [tts.Segment(text, 200) for text in texts]
    args = (ctx, "job", config.DataDir(tmp_path), Short("qwen"), "en", tmp_path / "ref.wav", segs, 0.8, "best")
    asyncio.run(tts._generate(*args, "", "", 0.0, None, 1.0, "wav", accent.Choice("own")))
    event, done = ctx.events[-1]
    assert event == "tts.done"
    beside = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
    short = [text for text in texts if "short" in text]
    assert (done.get("unsaid", []), beside.get("unsaid", [])) == (short, short)
