import json

import numpy as np
from mimvox_engine import voices
from mimvox_engine.audio_util import write_wav
from mimvox_engine.dataset import store
from mimvox_engine.dataset._audio import read_audio
from mimvox_engine.training.plan import dataset_parts

SR = 48000


class Ctx:
    def __init__(self, path):
        self.data_dir = str(path)


def bursts(path, noise: float, seconds=12.0):
    """Tone bursts with pauses, over steady noise of the given level."""
    t = np.arange(int(SR * seconds)) / SR
    on = (t % 0.8) < 0.5
    rng = np.random.default_rng(1)
    y = 0.2 * np.sin(2 * np.pi * 220 * t) * on + noise * rng.standard_normal(len(t))
    write_wav(path, y.astype(np.float32), SR)
    return path


def voice(tmp_path):
    ctx = Ctx(tmp_path / "data")
    vid = voices.voices_create(ctx, {"name": "Test", "language": "en"})["voice"]["id"]
    return ctx, vid, store._voice_dir(ctx, {"voice_id": vid})


def test_the_copy_without_noise_takes_the_part_and_the_recording_comes_back(tmp_path):
    ctx, vid, vdir = voice(tmp_path)
    added = store.dataset_add(ctx, {"voice_id": vid, "part_index": 1, "path": str(bursts(tmp_path / "t.wav", 0.01))})
    assert added["part"]["clean"] is False
    recorded = store._part_path(vdir, 1).read_bytes()

    cleaned = store.dataset_clean(
        ctx, {"voice_id": vid, "part_index": 1, "path": str(bursts(tmp_path / "c.wav", 0.0001))}
    )
    assert cleaned["part"]["clean"] is True
    assert cleaned["summary"]["parts"][0]["clean"] is True
    assert store._original_path(vdir, 1).read_bytes() == recorded
    assert dataset_parts(vdir / "dataset") == [store._part_path(vdir, 1)]
    meta = store._load_meta(vdir)["parts"]["1"]
    assert meta["snr_db"] > meta["original"]["snr_db"]
    assert "some_noise" in meta["original"]["issues"] or "noisy" in meta["original"]["issues"]
    assert not {"some_noise", "noisy"} & set(meta["issues"])

    back = store.dataset_clean(ctx, {"voice_id": vid, "part_index": 1})
    assert back["part"]["clean"] is False
    assert store._part_path(vdir, 1).read_bytes() == recorded
    assert not store._original_path(vdir, 1).exists()
    assert "original" not in store._load_meta(vdir)["parts"]["1"]


def test_a_new_take_or_removing_the_part_drops_the_kept_recording(tmp_path):
    ctx, vid, vdir = voice(tmp_path)
    take = str(bursts(tmp_path / "t.wav", 0.01))
    clean = str(bursts(tmp_path / "c.wav", 0.0001))
    for n in (1, 2):
        store.dataset_add(ctx, {"voice_id": vid, "part_index": n, "path": take})
        store.dataset_clean(ctx, {"voice_id": vid, "part_index": n, "path": clean})

    again = store.dataset_add(ctx, {"voice_id": vid, "part_index": 1, "path": take})
    assert again["part"]["clean"] is False
    assert not store._original_path(vdir, 1).exists()
    store.dataset_remove(ctx, {"voice_id": vid, "part_index": 2})
    assert not store._original_path(vdir, 2).exists()


def test_a_manual_reference_keeps_its_window_and_takes_the_copy(tmp_path):
    ctx, vid, vdir = voice(tmp_path)
    store.dataset_add(ctx, {"voice_id": vid, "part_index": 1, "path": str(bursts(tmp_path / "t.wav", 0.01))})
    meta = store._load_meta(vdir)
    store.write_reference(vdir, meta, 1, 1.0, 9.0, manual=True)
    store._save_meta(vdir, meta)
    noisy_ref, _ = read_audio(vdir / "reference.wav")

    store.dataset_clean(ctx, {"voice_id": vid, "part_index": 1, "path": str(bursts(tmp_path / "c.wav", 0.0001))})
    ref = json.loads(store._meta_path(vdir).read_text(encoding="utf-8"))["reference"]
    assert (ref["part"], ref["start_s"], ref["end_s"], ref["manual"]) == (1, 1.0, 9.0, True)
    clean_ref, _ = read_audio(vdir / "reference.wav")
    assert len(clean_ref) == len(noisy_ref)
    assert not np.allclose(clean_ref, noisy_ref)
