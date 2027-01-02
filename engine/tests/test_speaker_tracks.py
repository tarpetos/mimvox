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
        self._tasks: dict[str, asyncio.Task[object]] = {}

    def emit(self, event: str, data: dict[str, object], job: str | None = None) -> None:
        self.events.append((event, data))

    def start_job(self, fn):
        job = f"job-{len(self.jobs) + 1}"
        self.jobs[job] = fn
        return job

    def cancel(self, job: str) -> None:
        task = self._tasks.get(job)
        if task is not None:
            task.cancel()

    def run_export(self, params: dict[str, object]) -> dict[str, object]:
        started = asyncio.run(speaker_tracks.tracks_export_speakers(self, params))
        job = started["job"]
        asyncio.run(self.jobs[job](job))
        ev, data = self.events[-1]
        assert ev == "tracks.done", (ev, data)
        return data


def _tone(seconds: float, hz: float, amp: float = 0.4, sr: int = au.OUT_SR) -> np.ndarray:
    t = np.arange(int(seconds * sr), dtype=np.float32) / sr
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def test_real_result_without_speakers_is_refused_and_explicit_segments_stream(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(speaker_tracks, "BLOCK_FRAMES", 4096)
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
    # Build sidecar segments with results.segments, as tts.py and redub/handlers.py do.
    results.record(
        {"path": src, "format": "wav"},
        {
            "kind": "speak",
            "ai_generated": True,
            "segments": results.segments([(0.0, 1.0, "Hi Bob."), (1.5, 2.5, "Hello Alice."), (2.5, 3.0, "Ready.")]),
        },
    )

    with pytest.raises(EngineError) as err:
        asyncio.run(speaker_tracks.tracks_export_speakers(ctx, {"path": str(src), "layout": "folder"}))
    assert err.value.code == "bad_request"
    assert "speaker" in err.value.message.lower()

    segs = [
        {"start": 0.0, "end": 1.0, "speaker": "Alice"},
        {"start": 1.5, "end": 2.5, "speaker": "Bob"},
        {"start": 2.5, "end": 3.0, "speaker": "Alice"},
    ]
    folder_res = ctx.run_export({"path": str(src), "layout": "folder", "segments": segs})
    assert any(ev == "tracks.progress" for ev, _ in ctx.events)
    assert folder_res["layout"] == "folder"
    assert [t["name"] for t in folder_res["tracks"]] == ["Alice", "Bob"]
    a, sr_a = sf.read(folder_res["tracks"][0]["path"], dtype="float32")
    b, sr_b = sf.read(folder_res["tracks"][1]["path"], dtype="float32")
    assert sr_a == sr_b == au.OUT_SR
    assert len(a) == len(b) == len(full)
    assert np.abs(a[1000 : au.OUT_SR - 1000]).max() > 0.2
    assert np.abs(a[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR)]).max() == 0.0
    assert np.abs(a[int(2.6 * au.OUT_SR) : int(2.9 * au.OUT_SR)]).max() > 0.2
    assert np.abs(b[: int(1.4 * au.OUT_SR)]).max() == 0.0
    assert np.abs(b[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR)]).max() > 0.5
    assert all(media.is_ai_generated(t["path"]) for t in folder_res["tracks"])

    mc_res = ctx.run_export({"path": str(src), "layout": "multichannel", "segments": segs})
    assert mc_res["layout"] == "multichannel"
    assert mc_res["channels"] == 2
    mc, sr_mc = sf.read(mc_res["path"], dtype="float32", always_2d=True)
    assert sr_mc == au.OUT_SR and mc.shape == (len(full), 2)
    assert np.abs(mc[1000 : au.OUT_SR - 1000, 0]).max() > 0.2
    assert np.abs(mc[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR), 0]).max() == 0.0
    assert np.abs(mc[int(1.6 * au.OUT_SR) : int(2.4 * au.OUT_SR), 1]).max() > 0.5
    assert media.is_ai_generated(mc_res["path"])


def test_dest_existing_folder_suffix_and_source_checks(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    src = tmp_path / "talk.wav"
    au.write_wav(src, np.concatenate([_tone(0.5, 220.0, 0.3), _tone(0.5, 440.0, 0.5)]), au.OUT_SR)
    segs = [{"start": 0.0, "end": 0.5, "speaker": "Host"}, {"start": 0.5, "end": 1.0, "speaker": "Guest"}]

    # Existing destination folder works via pathcheck.usable_folder and keeps pre-existing files.
    existing = tmp_path / "already_here"
    existing.mkdir()
    keep = existing / "notes.txt"
    keep.write_text("keep", encoding="utf-8")
    res = ctx.run_export({"path": str(src), "layout": "folder", "dest": str(existing), "segments": segs})
    assert Path(res["folder"]) == existing
    assert keep.read_text(encoding="utf-8") == "keep"
    assert all(Path(t["path"]).is_file() for t in res["tracks"])

    # Multichannel dest without .wav suffix is refused instead of silently renaming.
    for bad_name in ("talk.flac", "Ep. 3 final"):
        bad = tmp_path / bad_name
        with pytest.raises(EngineError) as err:
            asyncio.run(
                speaker_tracks.tracks_export_speakers(
                    ctx, {"path": str(src), "layout": "multichannel", "dest": str(bad), "segments": segs}
                )
            )
        assert err.value.code == "bad_request"
        assert not bad.with_suffix(".wav").exists() or bad.with_suffix(".wav") == src

    # Multichannel dest pointing to the source itself is refused and source stays intact.
    before = src.read_bytes()
    with pytest.raises(EngineError) as err:
        asyncio.run(
            speaker_tracks.tracks_export_speakers(
                ctx, {"path": str(src), "layout": "multichannel", "dest": str(src), "segments": segs}
            )
        )
    assert err.value.code == "bad_request"
    assert src.read_bytes() == before


def test_rf64_used_above_wav_limit(tmp_path: Path, monkeypatch):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    src = tmp_path / "long.wav"
    au.write_wav(src, np.concatenate([_tone(0.5, 220.0, 0.3), _tone(0.5, 440.0, 0.5)]), au.OUT_SR)
    segs = [{"start": 0.0, "end": 0.5, "speaker": "A"}, {"start": 0.5, "end": 1.0, "speaker": "B"}]

    normal = ctx.run_export({"path": str(src), "layout": "multichannel", "segments": segs})
    assert sf.info(normal["path"]).format == "WAV"

    monkeypatch.setattr(book, "WAV_LIMIT", 10_000)
    rf64_mc = ctx.run_export({"path": str(src), "layout": "multichannel", "segments": segs})
    assert sf.info(rf64_mc["path"]).format == "RF64"
    rf64_folder = ctx.run_export({"path": str(src), "layout": "folder", "segments": segs})
    assert all(sf.info(t["path"]).format == "RF64" for t in rf64_folder["tracks"])


def test_book_roles_group_expressive_and_unassigned_under_narrator(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    # Verify book.timeline keeps backward compatibility for 3-tuples and resolves actual reader roles.
    assert book.timeline([["a", 440, "end"]], [{"i": 0, "at": 0.5, "dur": 1.0}], 2.0) == [
        {"text": "a", "start": 0.5, "end": 1.5}
    ]
    raw_segs = [
        ["He said.", 400, "end", "narrator", None, None],
        ["A thought.", 400, "end", "expressive", None, None],
        ["Hello!", 400, "end", "men", None, None],
        ["Hi there.", 400, "end", "women", None, None],
    ]
    stats = [
        {"i": 0, "at": 0.0, "dur": 0.5, "voice": "narrator"},
        {"i": 1, "at": 0.5, "dur": 0.5, "voice": "expressive"},
        {"i": 2, "at": 1.0, "dur": 0.5, "voice": "men"},
        {"i": 3, "at": 1.5, "dur": 0.5, "voice": "narrator"},
    ]
    rows = book.timeline(raw_segs, stats, 2.0, voices={"men"})
    assert [r["role"] for r in rows] == ["narrator", "narrator", "men", "narrator"]

    # Also verify fallback without stat["voice"] uses voices parameter.
    rows_no_stat_voice = book.timeline(
        raw_segs, [{"i": i, "at": i * 0.5, "dur": 0.5} for i in range(4)], 2.0, voices={"men"}
    )
    assert [r["role"] for r in rows_no_stat_voice] == ["narrator", "narrator", "men", "narrator"]

    bid = "book-1"
    book_folder = data.outputs / "books" / "Story"
    book_folder.mkdir(parents=True, exist_ok=True)
    ch_path = book_folder / "01 Chapter 1.wav"
    ch_audio = np.concatenate(
        [
            _tone(0.5, 220.0, 0.3),
            _tone(0.5, 260.0, 0.35),
            _tone(0.5, 440.0, 0.6),
            _tone(0.5, 300.0, 0.4),
        ]
    )
    au.write_wav(ch_path, ch_audio, au.OUT_SR, ai_generated=True)
    timing = book._timing_path(data, bid, 0)
    timing.parent.mkdir(parents=True, exist_ok=True)
    timing.write_text(
        json.dumps({"chapter": 0, "title": "Chapter 1", "path": str(ch_path), "duration_s": 2.0, "segments": rows}),
        encoding="utf-8",
    )
    bk = {
        "id": bid,
        "title": "Story",
        "folder": str(book_folder),
        "settings": {"voice_id": "v1", "voices": {"men": "v2", "women": None}},
        "chapters": [{"title": "Chapter 1", "file": "01 Chapter 1", "text": "He said. A thought. Hello! Hi there."}],
    }
    state = {
        "status": "done",
        "chapters": [{"status": "done", "path": str(ch_path), "duration_s": 2.0, "segments_path": str(timing)}],
    }
    book._write_book(data, bid, bk)
    book._save_state(data, bid, state)

    res = ctx.run_export({"book_id": bid, "chapter": 0, "layout": "multichannel"})
    assert res["book_id"] == bid and res["channels"] == 2
    assert [t["name"] for t in res["tracks"]] == ["Narrator", "Men"]
    y, sr = sf.read(res["path"], dtype="float32", always_2d=True)
    assert sr == au.OUT_SR and y.shape[1] == 2
    # Narrator carries segments 0, 1 (expressive), and 3 (unassigned women); Men carries segment 2.
    assert np.abs(y[int(0.1 * sr) : int(0.4 * sr), 0]).max() > 0.25
    assert np.abs(y[int(0.6 * sr) : int(0.9 * sr), 0]).max() > 0.3
    assert np.abs(y[int(1.1 * sr) : int(1.4 * sr), 0]).max() == 0.0
    assert np.abs(y[int(1.6 * sr) : int(1.9 * sr), 0]).max() > 0.35
    assert np.abs(y[int(1.1 * sr) : int(1.4 * sr), 1]).max() > 0.5


def test_book_preflight_checks_all_chapters_before_writing(tmp_path: Path):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()

    bid = "book-partial"
    book_folder = data.outputs / "books" / "Partial"
    book_folder.mkdir(parents=True, exist_ok=True)
    ch1 = book_folder / "01 First.wav"
    ch2 = book_folder / "02 Second.wav"
    au.write_wav(ch1, _tone(1.0, 220.0, 0.3), au.OUT_SR, ai_generated=True)
    au.write_wav(ch2, _tone(1.0, 330.0, 0.3), au.OUT_SR, ai_generated=True)

    t1 = book._timing_path(data, bid, 0)
    t1.parent.mkdir(parents=True, exist_ok=True)
    t1.write_text(
        json.dumps(
            {
                "chapter": 0,
                "title": "First",
                "path": str(ch1),
                "duration_s": 1.0,
                "segments": [{"text": "One", "start": 0.0, "end": 1.0, "role": "narrator"}],
            }
        ),
        encoding="utf-8",
    )
    bk = {
        "id": bid,
        "title": "Partial",
        "folder": str(book_folder),
        "settings": {"voice_id": "v1", "voices": {"men": None, "women": None}},
        "chapters": [
            {"title": "First", "file": "01 First", "text": "One"},
            {"title": "Second", "file": "02 Second", "text": "Two"},
        ],
    }
    state = {
        "status": "done",
        "chapters": [
            {"status": "done", "path": str(ch1), "duration_s": 1.0, "segments_path": str(t1)},
            {"status": "done", "path": str(ch2), "duration_s": 1.0, "segments_path": None},
        ],
    }
    book._write_book(data, bid, bk)
    book._save_state(data, bid, state)

    dest = tmp_path / "book_out"
    with pytest.raises(EngineError) as err:
        asyncio.run(speaker_tracks.tracks_export_speakers(ctx, {"book_id": bid, "layout": "folder", "dest": str(dest)}))
    assert err.value.code == "bad_request"
    assert "chapter 2" in err.value.message.lower()
    assert "Second" in err.value.message
    assert not dest.exists()
    assert sorted(p.name for p in book_folder.iterdir()) == ["01 First.wav", "02 Second.wav"]

    # Older chapter timing with no speaker roles is also refused before any chapter is written.
    t2 = book._timing_path(data, bid, 1)
    t2.write_text(
        json.dumps(
            {
                "chapter": 1,
                "title": "Second",
                "path": str(ch2),
                "duration_s": 1.0,
                "segments": [{"text": "Two", "start": 0.0, "end": 1.0}],
            }
        ),
        encoding="utf-8",
    )
    state["chapters"][1]["segments_path"] = str(t2)
    book._save_state(data, bid, state)
    with pytest.raises(EngineError) as err2:
        asyncio.run(speaker_tracks.tracks_export_speakers(ctx, {"book_id": bid, "layout": "folder", "dest": str(dest)}))
    assert err2.value.code == "bad_request"
    assert "chapter 2" in err2.value.message.lower()
    assert not dest.exists()


def test_export_commercial_guard_and_cancel_leaves_nothing(tmp_path: Path, monkeypatch):
    ctx = _Ctx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()
    src = tmp_path / "dub.wav"
    au.write_wav(src, np.concatenate([_tone(1.0, 260.0, 0.3), _tone(1.0, 520.0, 0.5)]), au.OUT_SR, ai_generated=True)
    segs = [{"start": 0.0, "end": 1.0, "speaker": "Host"}, {"start": 1.0, "end": 2.0, "speaker": "Guest"}]

    try:
        licensing.load(427193)
        with pytest.raises(EngineError) as err:
            asyncio.run(
                speaker_tracks.tracks_export_speakers(ctx, {"path": str(src), "layout": "folder", "segments": segs})
            )
        assert err.value.reason == "personal_file"
    finally:
        licensing.load(None)

    # Canceling mid-export leaves nothing at dest and emits tracks.error cancelled.
    dest = tmp_path / "canceled_stems"
    real_encode = speaker_tracks.encode_track_wav
    calls = [0]

    def stop_on_second(*args, **kwargs):
        calls[0] += 1
        if calls[0] == 2:
            raise speaker_tracks._Canceled
        return real_encode(*args, **kwargs)

    monkeypatch.setattr(speaker_tracks, "encode_track_wav", stop_on_second)
    started = asyncio.run(
        speaker_tracks.tracks_export_speakers(
            ctx, {"path": str(src), "layout": "folder", "dest": str(dest), "segments": segs}
        )
    )
    asyncio.run(ctx.jobs[started["job"]](started["job"]))
    ev, payload = ctx.events[-1]
    assert (ev, payload["code"]) == ("tracks.error", "cancelled")
    assert not dest.exists()


def test_redub_tracks_export_folder_multichannel_sidecar_and_cancel(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(tracks, "STEP", 16_384)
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
        "tags": {"speaker-1.flac": au.ai_tag((427193,)), "speaker-2.flac": au.ai_tag((427193,))},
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
            side_path = results.sidecar_path(done["folder"])
        else:
            y, got_sr = sf.read(done["path"], dtype="float32", always_2d=True)
            assert got_sr == sr and y.shape == (round(2.0 * sr), 2)
            assert media.is_ai_generated(done["path"])
            side_path = results.sidecar_path(done["path"])
        side = json.loads(side_path.read_text(encoding="utf-8"))
        assert (side["kind"], side["mode"], side["layout"], side["source_name"]) == (
            "redub",
            "tracks",
            layout,
            "scene.wav",
        )
        assert (side["ai_generated"], side["licence"]) == (True, "MVX-0427193")

    # Both folder and multichannel exports appear in outputs.list as redub/tracks, never as external Speak results.
    listed = results.list_results(data)["results"]
    assert len(listed) == 2
    assert {e["layout"] for e in listed} == {"folder", "multichannel"}
    for entry in listed:
        assert (entry["kind"], entry["mode"], entry["legacy"]) == ("redub", "tracks", False)
        assert "external" not in entry
        assert (entry["ai_generated"], entry["licence"]) == (True, "MVX-0427193")

    # Cancel during folder encoding leaves nothing new in outputs.
    before_outputs = set(data.outputs.iterdir())
    real_encode = speaker_tracks.encode_track_wav
    seen = [0]

    def cancel_second(*args, **kwargs):
        seen[0] += 1
        if seen[0] == 2:
            raise asyncio.CancelledError
        return real_encode(*args, **kwargs)

    monkeypatch.setattr(speaker_tracks, "encode_track_wav", cancel_second)
    started = asyncio.run(tracks.redub_tracks_export(ctx, {"project": pid, "tracks": edit, "layout": "folder"}))
    asyncio.run(ctx.jobs[started["job"]](started["job"]))
    ev, err_data = ctx.events[-1]
    assert (ev, err_data["code"]) == ("redub.error", "cancelled")
    assert set(data.outputs.iterdir()) == before_outputs

    with pytest.raises(EngineError) as err:
        asyncio.run(
            tracks.redub_tracks_export(
                ctx, {"project": pid, "tracks": edit, "layout": "multichannel", "output_format": "mp3"}
            )
        )
    assert err.value.code == "bad_request"
