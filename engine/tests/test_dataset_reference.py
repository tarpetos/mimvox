import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import config, voicebundle, voices
from mimvox_engine.audio_util import write_wav
from mimvox_engine.dataset import reference, store

SR = 48000


@pytest.fixture
def vid(ctx):
    return voices.voices_create(ctx, {"name": "Test", "language": "uk"})["voice"]["id"]


def take(path, seconds, noise=0.0001, pause=0.2):
    t = np.arange(int(SR * seconds)) / SR
    on = (t % 0.8) < 0.8 - pause
    y = 0.2 * np.sin(2 * np.pi * 220 * t) * on + noise * np.random.default_rng(1).standard_normal(len(t))
    write_wav(path, y.astype(np.float32), SR)
    return str(path)


def add(ctx, vid, part, path):
    return store.dataset_add(ctx, {"voice_id": vid, "part_index": part, "path": path})["summary"]


@pytest.mark.parametrize("seconds", [3.2, 5.0, 9.2])
def test_a_short_recording_is_the_reference_clip(ctx, vid, tmp_path, seconds):
    assert add(ctx, vid, 1, take(tmp_path / "t.wav", seconds))["has_reference"]
    clip = store._voice_dir(ctx, {"voice_id": vid}) / "reference.wav"
    assert sf.info(clip).duration == pytest.approx(seconds, abs=0.3)
    assert voicebundle.export_voice(config.data_dir(ctx), vid, None)["files"]


def test_a_longer_recording_goes_before_a_better_short_one(ctx, vid, tmp_path):
    add(ctx, vid, 1, take(tmp_path / "short.wav", 9.0))
    summary = add(ctx, vid, 2, take(tmp_path / "long.wav", 16.0, noise=0.005, pause=0.45))
    assert summary["reference"]["part"] == 2
    offered = reference.reference_candidates(ctx, {"id": vid})["candidates"]
    assert [c["part"] for c in offered] == [2, 1]


def test_a_voice_left_without_a_clip_gets_one(ctx, vid, tmp_path):
    add(ctx, vid, 1, take(tmp_path / "t.wav", 9.0))
    vdir = store._voice_dir(ctx, {"voice_id": vid})
    meta = store._load_meta(vdir)
    meta["parts"]["1"]["cands"] = []
    del meta["reference"]
    store._save_meta(vdir, meta)
    (vdir / "reference.wav").unlink()

    answer = reference.reference_candidates(ctx, {"id": vid})
    assert (vdir / "reference.wav").is_file()
    assert answer["current"]["part"] == 1
