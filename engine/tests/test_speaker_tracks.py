import asyncio
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import audio_util as au
from mimvox_engine import book, config, licensing, media, results, speaker_tracks
from mimvox_engine.redub import tracks
from mimvox_engine.registry import EngineError


class _Ctx:
    def __init__(self, tmp_path: Path):
        self.data_dir = str(tmp_path / "data")
        self.runtime: dict[str, object] = {}
        self.events: list[tuple[str, dict[str, object]]] = []
        self.jobs: dict[str, object] = {}

    def emit(self, event: str, data: dict[str, object], job: str | None = None) -> None:
        self.events.append((event, data))

    def start_job(self, fn):
        job = f"job-{len(self.jobs) + 1}"
        self.jobs[job] = fn
        return job


def _tone(seconds: float, hz: float, amp: float = 0.4, sr: int = au.OUT_SR) -> np.ndarray:
    t = np.arange(int(seconds * sr), dtype=np.float32) / sr
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def test_export_dialogue_file_folder_and_multichannel(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    # 3-second recording: [0-1s] Alice (0.25), [1-1.5s] silence, [1.5-2.5s] Bob (0.6), [2.5-3s] Alice (0.25).
    full = np.concatenate(
        [
            _tone(1.0, 220.0, 0.25),
            au.silence(500),
            _tone(1.0, 440.0, 0.6),
            _tone(0.5, 220.0, 0.25),
        ]
    )
    src = data.outputs / "dialogue_test.wav"
    au.write_wav(src, full, au.OUT_SR, ai_generated=True)
    results.record(
        {"path": src, "format": "wav"},
        {
            "kind": "speak",
            "ai_generated": True,
            "segments": [
                {"start": 0.0, "end": 1.0, "text": "Hi Bob.", "voice_name": "Alice"},
                {"start": 1.5, "end": 2.5, "text": "Hello Alice.", "voice_name": "Bob"},
                {"start": 2.5, "end": 3.0, "text": "Ready.", "voice_name": "Alice"},
            ],
        },
    )

    folder_res = asyncio.run(speaker_tracks.tracks_export_speakers(ctx, {"path": str(src), "layout": "folder"}))
    assert folder_res["layout"] == "folder"
    assert [t["name"] for t in folder_res["tracks"]] == ["Alice", "Bob"]
    a, sr_a = sf.read(folder_res["tracks"][0]["path"], dtype="float32")
    b, sr_b = sf.read(folder_res["tracks"][1]["path"], dtype="float32")
    assert sr_a == sr_b == au.OUT_SR
    assert len(a) == len(b) == len(full)
    # Alice heard in [0, 1s] and [2.5s, 3s], silent in [1.5s, 2.5s].
    assert np.abs(a[1000 : au.OUT_SR - 1000]).max() > 0.2
    assert np.abs(a[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR)]).max() == 0.0
    assert np.abs(a[int(2.6 * au.OUT_SR) : int(2.9 * au.OUT_SR)]).max() > 0.2
    # Bob heard only in [1.5s, 2.5s].
    assert np.abs(b[: int(1.4 * au.OUT_SR)]).max() == 0.0
    assert np.abs(b[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR)]).max() > 0.5
    assert all(media.is_ai_generated(t["path"]) for t in folder_res["tracks"])

    mc_res = asyncio.run(speaker_tracks.tracks_export_speakers(ctx, {"path": str(src), "layout": "multichannel"}))
    assert mc_res["layout"] == "multichannel"
    assert mc_res["channels"] == 2
    mc, sr_mc = sf.read(mc_res["path"], dtype="float32", always_2d=True)
    assert sr_mc == au.OUT_SR and mc.shape == (len(full), 2)
    assert np.abs(mc[1000 : au.OUT_SR - 1000, 0]).max() > 0.2
    assert np.abs(mc[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR), 0]).max() == 0.0
    assert np.abs(mc[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR), 1]).max() > 0.5
    assert media.is_ai_generated(mc_res["path"])


def test_export_book_chapter_by_role_and_timeline_records_role(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    # Verify book.timeline keeps role when present and stays backward-compatible for 3-tuples.
    assert book.timeline([["a", 440, "end"]], [{"i": 0, "at": 0.5, "dur": 1.0}], 2.0) == [
        {"text": "a", "start": 0.5, "end": 1.5}
    ]
    rows = book.timeline(
        [["He said.", 400, "end", "narrator", None, None], ["Hello!", 400, "end", "men", None, None]],
        [{"i": 0, "at": 0.0, "dur": 1.0}, {"i": 1, "at": 1.4, "dur": 1.0}],
        2.5,
    )
    assert [r["role"] for r in rows] == ["narrator", "men"]

    bid = "book-1"
    book_folder = data.outputs / "books" / "Story"
    book_folder.mkdir(parents=True, exist_ok=True)
    ch_path = book_folder / "01 Chapter 1.wav"
    ch_audio = np.concatenate([_tone(1.0, 220.0, 0.3), au.silence(400), _tone(1.0, 440.0, 0.6), au.silence(100)])
    au.write_wav(ch_path, ch_audio, au.OUT_SR, ai_generated=True)
    timing = book._timing_path(data, bid, 0)
    timing.parent.mkdir(parents=True, exist_ok=True)
    timing.write_text(
        json.dumps({"chapter": 0, "title": "Chapter 1", "path": str(ch_path), "duration_s": 2.5, "segments": rows}),
        encoding="utf-8",
    )
    bk = {
        "id": bid,
        "title": "Story",
        "folder": str(book_folder),
        "settings": {"voice_id": "v1", "voices": {"men": "v2", "women": None}},
        "chapters": [{"title": "Chapter 1", "file": "01 Chapter 1", "text": "He said. Hello!"}],
    }
    state = {
        "status": "done",
        "chapters": [{"status": "done", "path": str(ch_path), "duration_s": 2.5, "segments_path": str(timing)}],
    }
    book._write_book(data, bid, bk)
    book._save_state(data, bid, state)

    res = asyncio.run(
        speaker_tracks.tracks_export_speakers(ctx, {"book_id": bid, "chapter": 0, "layout": "multichannel"})
    )
    assert res["book_id"] == bid and res["channels"] == 2
    assert [t["name"] for t in res["tracks"]] == ["Narrator", "Men"]
    y, sr = sf.read(res["path"], dtype="float32", always_2d=True)
    assert sr == au.OUT_SR and y.shape[1] == 2
    assert np.abs(y[1000 : au.OUT_SR - 1000, 0]).max() > 0.25
    assert np.abs(y[int(1.5 * au.OUT_SR) : int(2.3 * au.OUT_SR), 1]).max() > 0.5


def test_export_dub_with_explicit_segments_and_commercial_guard(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()
    src = tmp_path / "dub.wav"
    au.write_wav(src, np.concatenate([_tone(1.0, 260.0, 0.3), _tone(1.0, 520.0, 0.5)]), au.OUT_SR, ai_generated=True)

    res = asyncio.run(
        speaker_tracks.tracks_export_speakers(
            ctx,
            {
                "path": str(src),
                "layout": "folder",
                "segments": [
                    {"start": 0.0, "end": 1.0, "speaker": "Host"},
                    {"start": 1.0, "end": 2.0, "speaker": "Guest"},
                ],
            },
        )
    )
    assert [t["name"] for t in res["tracks"]] == ["Host", "Guest"]
    assert all(Path(t["path"]).is_file() for t in res["tracks"])

    try:
        licensing.load(427193)
        with pytest.raises(EngineError) as err:
            asyncio.run(
                speaker_tracks.tracks_export_speakers(
                    ctx,
                    {
                        "path": str(src),
                        "layout": "folder",
                        "segments": [{"start": 0.0, "end": 1.0, "speaker": "Host"}],
                    },
                )
            )
        assert err.value.reason == "personal_file"
    finally:
        licensing.load(None)


def test_redub_tracks_export_folder_and_multichannel(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    sr = tracks.SR
    pid = "0123456789ab"
    proj = data.tracks / pid
    proj.mkdir(parents=True, exist_ok=True)
    s1 = np.stack([_tone(2.0, 220.0, 0.3, sr), _tone(2.0, 220.0, 0.3, sr)])
    s2 = np.stack([_tone(2.0, 440.0, 0.5, sr), _tone(2.0, 440.0, 0.5, sr)])
    sf.write(proj / "speaker-1.flac", s1.T, sr, subtype="PCM_16")
    sf.write(proj / "speaker-2.flac", s2.T, sr, subtype="PCM_16")
    info = {
        "source": str(tmp_path / "scene.wav"),
        "duration_s": 2.0,
        "has_video": False,
        "tags": {"speaker-1.flac": au.AI_TAG, "speaker-2.flac": au.AI_TAG},
    }
    (proj / "project.json").write_text(json.dumps(info), encoding="utf-8")

    edit = [
        {"name": "Alice", "clips": [{"file": "speaker-1.flac", "start_s": 0.0, "offset_s": 0.0, "length_s": 1.0}]},
        {"name": "Bob", "clips": [{"file": "speaker-2.flac", "start_s": 1.0, "offset_s": 0.0, "length_s": 1.0}]},
        {
            "name": "Muted",
            "muted": True,
            "clips": [{"file": "speaker-1.flac", "start_s": 0.0, "offset_s": 0.0, "length_s": 2.0}],
        },
    ]

    for layout in ("folder", "multichannel"):
        started = asyncio.run(tracks.redub_tracks_export(ctx, {"project": pid, "tracks": edit, "layout": layout}))
        asyncio.run(ctx.jobs[started["job"]](started["job"]))
        ev, done = ctx.events[-1]
        assert ev == "redub.done", done
        assert done["layout"] == layout
        assert [t["name"] for t in done["tracks"]] == ["Alice", "Bob"]
        if layout == "folder":
            y0, _ = sf.read(done["tracks"][0]["path"], dtype="float32")
            y1, _ = sf.read(done["tracks"][1]["path"], dtype="float32")
            assert len(y0) == len(y1) == round(2.0 * sr)
        else:
            y, got_sr = sf.read(done["path"], dtype="float32", always_2d=True)
            assert got_sr == sr and y.shape == (round(2.0 * sr), 2)
            assert media.is_ai_generated(done["path"])

    with pytest.raises(EngineError) as err:
        asyncio.run(
            tracks.redub_tracks_export(
                ctx, {"project": pid, "tracks": edit, "layout": "multichannel", "output_format": "mp3"}
            )
        )
    assert err.value.code == "bad_request"
