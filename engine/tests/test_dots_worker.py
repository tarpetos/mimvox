import types
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine.backends import clone
from mimvox_engine.backends.whole import Clip, parts_within

WORKER = Path(clone.__file__).with_name("dots_worker.py")
SR = 8000
CLIP = "Уранці крамар відчинив двері, виніс на ґанок два кошики яблук і довго дивився на порожню дорогу. Дощ уже минув."
# Of two such sentences the end was never said, with a clip of nine seconds.
TWO = (
    "Старий човен довго не хотів заводитися, але врешті двигун загурчав, і хлопець вирушив назустріч світлу. Хвилі "
    "підкидали його то вгору, то вниз, проте він добре знав кожен камінь у цій затоці."
)
ONE = (
    "Коли сонце сховалося за лісом, пастух зібрав овець біля старої криниці, перелічив їх, зачинив ворота і пішов до "
    "хати, де на нього чекала гаряча вечеря."
)


@pytest.fixture
def ask(monkeypatch, tmp_path):
    """What the model is asked to say for a text. Without the worker's start: that takes over stdin and stdout."""
    monkeypatch.setattr("sys.argv", ["dots_worker.py", "--model-dir", "models"])
    source = WORKER.read_text(encoding="utf-8").replace("common.kit.open_channels()", "None, None")
    module = types.ModuleType("dots_worker_under_test")
    module.__file__ = str(WORKER)
    exec(compile(source.split("\ncommon.run(")[0], str(WORKER), "exec"), module.__dict__)

    def speak(text, lang="uk", seconds=9.2, **req):
        said, clip = [], tmp_path / "clip.wav"
        sf.write(clip, np.zeros(round(seconds * SR)), SR)
        monkeypatch.setattr(
            module, "_speak", lambda _model, part, *_: (said.append(part) or np.full(SR, 0.1, np.float32), SR)
        )
        x, sr = module.speak(None, text, lang, {"wav": str(clip), "text": CLIP}, {"ref": str(clip), **req})
        assert len(x) / sr == pytest.approx(len(said) + 0.3 * (len(said) - 1))
        return said

    return speak


@pytest.mark.parametrize("known", [{}, {"clip_language": "uk"}])
def test_what_would_pass_twenty_seconds_with_the_clip_is_said_in_parts(ask, known):
    said = ask(TWO, **known)
    assert " ".join(said) == TWO and len(said) == 2 and said[0].endswith("світлу.")


def test_a_short_piece_or_a_short_clip_needs_no_parts(ask):
    assert ask(CLIP) == [CLIP]
    assert ask(TWO, seconds=5.0) == [TWO]


def test_a_language_or_a_clip_that_goes_on_is_left_as_it_is(ask):
    assert ask(TWO, lang="ru") == [TWO]
    assert ask(TWO, clip_language="en") == [TWO]


def test_a_language_nobody_measured_is_said_in_parts(ask):
    assert len(ask(TWO, lang="hr")) == 2


def test_one_long_sentence_is_cut_at_a_comma():
    parts = parts_within(ONE, 9.0, Clip(CLIP, 9.2))
    assert len(parts) == 2 and " ".join(parts) == ONE and parts[0].endswith(",")


@pytest.mark.parametrize("text", ["Слово " * 60, "Ні. " + "слово " * 60, "...", ""])
def test_a_text_without_a_place_to_cut_stays_whole(text):
    assert parts_within(text, 5.0, Clip("", 0.0)) == [text]


def test_the_worker_hears_in_which_language_the_clip_is(monkeypatch, tmp_path):
    import asyncio

    from mimvox_engine import reflang

    side = {"text": "hi", "start": 0.0, "end": 1.0, "language": "uk"}
    monkeypatch.setattr(reflang, "read_sidecar", lambda _ref: side)
    prompt = asyncio.run(clone.DOTS._prompt(str(tmp_path / "ref.wav"), "uk", clone.SynthParams(tmp_path / "out.wav")))
    assert prompt["clip_language"] == "uk"
