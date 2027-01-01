import types
from pathlib import Path

import numpy as np
import pytest
from mimvox_engine.backends import clone

WORKER = Path(clone.__file__).with_name("zonos_worker.py")
SR = 44100
LONG, SHORT = "The ovens hummed and nobody asked him any questions.", "Come in, please."


@pytest.fixture
def worker(monkeypatch):
    """Without its start: that takes over stdin and stdout and serves until they close."""
    monkeypatch.setattr("sys.argv", ["zonos_worker.py", "--model-dir", "models"])
    source = WORKER.read_text(encoding="utf-8").replace("common.kit.open_channels()", "None, None")
    module = types.ModuleType("zonos_worker_under_test")
    module.__file__ = str(WORKER)
    exec(compile(source.split("\ncommon.run(")[0], str(WORKER), "exec"), module.__dict__)
    module._state["decoder"] = types.SimpleNamespace(style=types.SimpleNamespace(zero_=lambda: None))
    return module


class Model:
    config = types.SimpleNamespace(sampling_rate=SR)

    def __init__(self):
        self.asked = []

    def embed_speaker(self, _x, _sr):
        return None

    def generate(self, text, condition_values, **_):
        self.asked.append(condition_values)
        at = np.arange(int(SR * 0.08 * len(text))) / SR
        sound = sum(np.sin(2 * np.pi * 150 * k * at) / k for k in range(1, 6)).astype(np.float32) * 0.1
        return types.SimpleNamespace(waveform=types.SimpleNamespace(numpy=lambda: sound))


@pytest.mark.parametrize("text", [LONG, SHORT])
@pytest.mark.parametrize("same", [True, False])
def test_only_a_clip_in_the_language_of_the_text_fixes_the_brightness(worker, tmp_path, text, same):
    import soundfile as sf

    clip = tmp_path / "reference.wav"
    sf.write(clip, np.zeros(SR), SR)
    model = Model()
    request = {"ref": str(clip), **({"same_language": True} if same else {})}
    worker.speak(model, text, "en", {"wav": str(clip)}, request)
    wanted = {"fmax"} if same else set()
    if text == SHORT:
        wanted.add("speaking_rate")
    assert {frozenset(asked or {}) for asked in model.asked} == {frozenset(wanted)}
