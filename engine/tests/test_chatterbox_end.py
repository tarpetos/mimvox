import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from mimvox_engine import backends
from mimvox_engine.backends import chatterbox_end as ending

SR = 24000
HELLO = ["[START]", "[en]", "hel", "lo", "[SPACE]", "there", ".", "[STOP]"]


def _sound(*parts):
    """Seconds and level in dBFS, one after another."""
    rng = np.random.default_rng(0)
    return np.concatenate([rng.standard_normal(int(s * SR)) * 10 ** (db / 20) for s, db in parts]).astype(np.float32)


def _follow(end, places):
    for i, place in enumerate(places):
        if end.over(place):
            return i
    return None


@pytest.mark.parametrize(
    ("tokens", "last"),
    [
        (HELLO, 5),
        (["[START]", "[en]", "one", ".", "[STOP]"], 2),
        (["[START]", "[en]", "that", "?", '"', ".", "[STOP]"], 2),
        (["[START]", "[zh]", "[cj_a]", "[cj_b]", "[cj_.]", "。", "[STOP]"], 4),
        (["[START]", "[hi]", "ह", "ै", "।", "[STOP]"], 3),
        (["[START]", "[en]", ".", ".", "[STOP]"], 2),
    ],
)
def test_the_last_spoken_token_is_found(tokens, last):
    assert ending.last_letter(tokens) == last


def test_speech_stops_a_second_after_the_last_word():
    end = ending.End(HELLO)
    assert _follow(end, [2, 3, 5, 5, 6] + [2] * 100) == 4 + ending.ROOM
    assert (end.reached, end.said, end.stopped) == (2, 4, True)


def test_speech_stops_when_attention_stays_on_the_last_word():
    end = ending.End(HELLO)
    assert _follow(end, [2, 3] + [5] * 100) == 2 + ending.WAIT + ending.ROOM


def test_speech_that_has_not_reached_the_last_word_goes_on():
    end = ending.End(HELLO)
    assert _follow(end, [2, 3, 4] * 100) is None
    assert end.reached is None


def test_what_follows_the_pause_after_the_last_word_goes():
    x = _sound((1.0, -20), (0.3, -70), (0.8, -25))
    out = ending.cut(x, SR, 22, 35)
    assert 1.0 < len(out) / SR < 1.2
    np.testing.assert_array_equal(out[:SR], x[:SR])
    assert out[-1] == 0


def test_a_pause_before_the_last_word_is_no_end():
    x = _sound((1.0, -20), (0.4, -70), (0.4, -20), (0.3, -70), (0.5, -25))
    assert 1.8 < len(ending.cut(x, SR, 35, 35)) / SR < 2.0


def test_a_short_stop_inside_the_last_word_is_no_end():
    x = _sound((1.0, -20), (0.12, -70), (0.2, -20), (0.3, -70))
    assert len(ending.cut(x, SR, 24, 35)) / SR > 1.32


def _end(**now):
    return SimpleNamespace(**{"reached": 20, "said": 22, "stopped": True, "count": 48} | now)


@pytest.mark.parametrize(
    ("after", "now", "good"),
    [
        ([(0.3, -70), (0.6, -25)], {}, True),
        ([(0.3, -52), (0.6, -25)], {}, True),
        ([(0.9, -25)], {}, False),
        ([(0.3, -25)], {"stopped": False, "count": 33}, True),
        ([(0.9, -25)], {"stopped": False, "count": 60}, False),
        ([(0.3, -70)], {"reached": None, "said": None, "stopped": False}, False),
    ],
)
def test_a_take_without_a_clean_end_is_not_good(after, now, good):
    assert ending.finish(_sound((1.0, -20), *after), SR, _end(**now), 60)[1] is good


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", MagicMock())
    monkeypatch.setattr(sys, "path", [*sys.path])
    path = Path(backends.__file__).with_name("chatterbox_worker.py")
    source = path.read_text(encoding="utf-8")
    source = source.replace("common.kit.open_channels()", "(None, None)").split("\ncommon.run(")[0]
    monkeypatch.setattr(sys, "argv", ["worker", "--model-dir", "model"])
    spec = importlib.util.spec_from_loader("mimvox_chatterbox_test", loader=None)
    worker = importlib.util.module_from_spec(spec)
    worker.__file__ = str(path)
    exec(compile(source, str(path), "exec"), worker.__dict__)
    return worker


@pytest.mark.parametrize(("goods", "made"), [([True], 1), ([False, True], 2), ([False] * 9, 4)])
def test_an_unfinished_take_is_made_again_three_times_at_most(worker, monkeypatch, tmp_path, goods, made):
    clip = tmp_path / "clip.wav"
    clip.write_bytes(b"clip")
    model = MagicMock(sr=SR)
    results = iter(goods)
    monkeypatch.setattr(worker.ending, "finish", lambda *_: (np.zeros(3), next(results)))
    worker.speak(model, "Hello there.", "en", {"wav": clip}, {"ref": str(clip)})
    assert model.generate.call_count == made
