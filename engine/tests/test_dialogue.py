import asyncio
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import audio_util as au
from mimvox_engine import config, dialogue, licensing, media, normox, results, rvc, speech, tts, watermark
from mimvox_engine.registry import EngineError


class _FakeCtx:
    def __init__(self, tmp_path: Path):
        self.data_dir = str(tmp_path / "data")
        self.runtime: dict[str, object] = {}
        self.device = {"vram_gb": 8.0}
        self.events: list[tuple[str, str | None, dict[str, object]]] = []
        self.jobs: dict[str, object] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def emit(self, event: str, data: dict[str, object], job: str | None = None) -> None:
        self.events.append((event, job, data))

    def start_job(self, fn):
        job = f"job-{len(self.jobs) + 1}"
        self.jobs[job] = fn
        return job

    def cancel(self, job: str) -> None:
        task = self._tasks.get(job)
        if task is not None:
            task.cancel()


class _FakeBackend:
    name = "fake"
    label = "Fake"
    languages = frozenset({"en", "de"})
    marks = frozenset({"laugh", "whisper"})
    copies_accent = False
    at_once = 1

    def __init__(self):
        self.calls: list[tuple[str, str, Path]] = []

    def status(self) -> str:
        return "ready"

    def blocked(self) -> bool:
        return False

    def count_tokens(self, text: str) -> int:
        return len(text.split())


def _make_voice(data: config.DataDir, vid: str, name: str, lang: str = "en", personal: bool = False) -> None:
    ref = data.reference(vid)
    folder = ref.parent
    folder.mkdir(parents=True, exist_ok=True)
    meta: dict[str, object] = {"id": vid, "name": name, "language": lang}
    if personal:
        meta["commercial"] = False
    (folder / "voice.json").write_text(json.dumps(meta), encoding="utf-8")
    au.write_wav(ref, np.full(au.OUT_SR // 4, 0.2, np.float32), au.OUT_SR)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ctx = _FakeCtx(tmp_path)
    data = config.data_dir(ctx)
    data.ensure()
    _make_voice(data, "alice", "Alice", "en")
    _make_voice(data, "bob", "Bob", "en")
    backend = _FakeBackend()

    monkeypatch.setattr(tts, "speech_language", lambda params: (str(params.get("language") or "en"), backend))
    monkeypatch.setattr(tts, "check_backend_ready", lambda _b: None)
    monkeypatch.setattr(tts, "check_card_free", lambda _b=None: None)
    monkeypatch.setattr(tts, "one_loudness", _noop_async)
    monkeypatch.setattr(watermark, "mark", _noop_async)
    monkeypatch.setattr(speech, "yield_gpu", _noop_async)
    monkeypatch.setattr(rvc, "get", lambda _rt: None)

    async def fake_synth(b, text, lang, ref, synth_params, turn=None, conversion=None):
        b.calls.append((text, lang, Path(ref)))
        # Distinct amplitude per speaker so tests can verify exact speaker channel placement.
        amp = 0.25 if Path(ref).parent.name == "alice" else 0.6
        t = np.arange(au.OUT_SR // 4, dtype=np.float32) / au.OUT_SR
        wav = amp * np.sin(2 * np.pi * (220.0 if amp < 0.4 else 440.0) * t)
        au.write_wav(synth_params.out_path, wav.astype(np.float32), au.OUT_SR)
        return str(synth_params.out_path)

    monkeypatch.setattr(tts.LANES, "synthesize", fake_synth)
    monkeypatch.setattr(tts.LANES, "count", lambda *_a: None)
    monkeypatch.setattr(tts.LANES, "begin", lambda: None)
    yield ctx, data, backend
    tts._ACTIVE[0] = None
    tts._HOLDER[0] = None


async def _noop_async(*_args, **_kwargs) -> None:
    return None


def _run(ctx: _FakeCtx, params: dict[str, object]) -> tuple[dict[str, object], dict[str, object]]:
    started = asyncio.run(dialogue.tts_dialogue(ctx, params))
    asyncio.run(ctx.jobs[started["job"]](started["job"]))
    event, _job, done = ctx.events[-1]
    assert event == "tts.done", done
    return started, done


def test_dialogue_combined_produces_single_recording_and_sidecar(env):
    ctx, _data, backend = env
    started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "Hello Bob."},
                {"voice_id": "bob", "text": "Hi Alice.", "pause_ms": 500},
                {"voice_id": "alice", "text": "Ready?"},
            ],
            "gap_ms": 200,
        },
    )
    assert started["lines"] == 3
    assert started["segments"] == 3
    assert started["tracks_mode"] == "combined"
    assert [s["voice_id"] for s in started["speakers"]] == ["alice", "bob"]

    path = Path(done["path"])
    assert path.is_file()
    assert done["tracks_mode"] == "combined"
    assert media.is_ai_generated(path)

    # 3 lines * 0.25s + 0.2s gap + 0.5s custom pause = 1.45s
    y, sr = sf.read(path, dtype="float32")
    assert sr == au.OUT_SR
    assert len(y) == pytest.approx(int(1.45 * au.OUT_SR), abs=5)

    chunks = [ev[2] for ev in ctx.events if ev[0] == "tts.chunk"]
    assert [(c["index"], c["line"], c["voice_id"]) for c in chunks] == [(0, 0, "alice"), (1, 1, "bob"), (2, 2, "alice")]
    # Chunk WAVs stay in tmp/<job> for clients until _gc_tmp cleans them up later.
    assert all(Path(c["path"]).is_file() for c in chunks)

    side = json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))
    assert side["kind"] == "speak"
    assert side["mode"] == "dialogue"
    assert side["text"] == "Hello Bob.\nHi Alice.\nReady?"
    assert [s["voice_id"] for s in side["segments"]] == ["alice", "bob", "alice"]
    assert side["segments"][0]["start"] == 0.0
    assert side["segments"][1]["start"] == pytest.approx(0.45, abs=0.005)
    assert side["segments"][2]["start"] == pytest.approx(1.2, abs=0.005)
    assert len(backend.calls) == 3


def test_dialogue_folder_exports_time_aligned_track_per_speaker(env):
    ctx, data, _backend = env
    _started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "First line."},
                {"voice_id": "bob", "text": "Second line."},
            ],
            "gap_ms": 250,
            "tracks": "folder",
        },
    )
    assert done["tracks_mode"] == "folder"
    folder = Path(done["folder"])
    assert folder.is_dir()
    assert len(done["tracks"]) == 2

    a_wav, sr_a = sf.read(done["tracks"][0]["path"], dtype="float32")
    b_wav, sr_b = sf.read(done["tracks"][1]["path"], dtype="float32")
    assert sr_a == sr_b == au.OUT_SR
    assert len(a_wav) == len(b_wav) == pytest.approx(int(0.75 * au.OUT_SR), abs=5)
    # Alice speaks in [0, 0.25s] and is silent during Bob's turn [0.5s, 0.75s].
    q = au.OUT_SR // 4
    assert np.abs(a_wav[:q]).max() > 0.2
    assert np.abs(a_wav[q:]).max() == 0.0
    assert np.abs(b_wav[: 2 * q]).max() == 0.0
    assert np.abs(b_wav[2 * q :]).max() > 0.5
    assert all(media.is_ai_generated(t["path"]) for t in done["tracks"])

    # Folder dialogue writes a sidecar beside the folder with full timeline and shows up in outputs.list.
    side_path = results.sidecar_path(folder)
    assert side_path.is_file()
    side = json.loads(side_path.read_text(encoding="utf-8"))
    assert side["kind"] == "speak"
    assert side["mode"] == "dialogue"
    assert side["tracks_mode"] == "folder"
    assert [s["voice_id"] for s in side["segments"]] == ["alice", "bob"]

    listed = results.list_results(data, "speak")["results"]
    assert len(listed) == 1
    entry = listed[0]
    assert entry["mode"] == "dialogue"
    assert entry["folder"] == folder
    assert entry["path"] == Path(done["tracks"][0]["path"])
    assert entry["path_play"] == Path(done["path_play"])

    # Mono playback mix has both speakers at full loudness (not averaged).
    mix, sr_mix = sf.read(done["path_play"], dtype="float32")
    assert sr_mix == au.OUT_SR and mix.ndim == 1
    assert np.abs(mix[:q]).max() == pytest.approx(0.25, abs=0.02)
    assert np.abs(mix[2 * q :]).max() == pytest.approx(0.6, abs=0.02)

    # After tmp/play is cleared (engine restart), outputs.list returns path_play=None and outputs.play rebuilds the mix.
    Path(done["path_play"]).unlink()
    assert results.list_results(data, "speak")["results"][0]["path_play"] is None
    rebuilt = Path(results.playable(data, str(entry["path"]))["path_play"])
    assert rebuilt.is_file()
    mix2, _ = sf.read(rebuilt, dtype="float32")
    assert np.abs(mix2[:q]).max() == pytest.approx(0.25, abs=0.02)
    assert np.abs(mix2[2 * q :]).max() == pytest.approx(0.6, abs=0.02)

    # Deleting a non-result folder is still refused.
    other_dir = data.outputs / "books"
    other_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(EngineError) as err:
        media.delete_outputs(data, [str(other_dir)])
    assert err.value.code == "bad_request"

    # Deleting by track path removes the folder, sidecar and playback WAV together.
    media.delete_outputs(data, [str(entry["path"]), str(rebuilt)])
    assert not folder.exists()
    assert not side_path.exists()
    assert not rebuilt.exists()
    assert results.list_results(data, "speak")["results"] == []


def test_dialogue_folder_delete_by_folder_path(env):
    ctx, data, _backend = env
    _started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "One."},
                {"voice_id": "bob", "text": "Two."},
            ],
            "tracks": "folder",
        },
    )
    folder = Path(done["folder"])
    side_path = results.sidecar_path(folder)
    media.delete_outputs(data, [str(folder)])
    assert not folder.exists()
    assert not side_path.exists()


def test_dialogue_multichannel_writes_one_channel_per_speaker(env):
    ctx, data, _backend = env
    _started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "Left channel."},
                {"voice_id": "bob", "text": "Right channel."},
            ],
            "gap_ms": 250,
            "tracks": "multichannel",
        },
    )
    assert done["tracks_mode"] == "multichannel"
    path = Path(done["path"])
    assert path.is_file()
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    assert sr == au.OUT_SR
    assert y.shape[1] == 2
    q = au.OUT_SR // 4
    assert np.abs(y[:q, 0]).max() > 0.2 and np.abs(y[q:, 0]).max() == 0.0
    assert np.abs(y[: 2 * q, 1]).max() == 0.0 and np.abs(y[2 * q :, 1]).max() > 0.5
    assert [t["channel"] for t in done["tracks"]] == [1, 2]
    assert media.is_ai_generated(path)

    # Two speakers still get a mono sum mix (full amplitude, not -6 dB averaged), returned by outputs.list and play.
    play = Path(done["path_play"])
    assert play != path and play.is_file()
    mix, sr_m = sf.read(play, dtype="float32")
    assert sr_m == au.OUT_SR and mix.ndim == 1
    assert np.abs(mix[:q]).max() == pytest.approx(0.25, abs=0.02)
    assert np.abs(mix[2 * q :]).max() == pytest.approx(0.6, abs=0.02)

    listed = results.list_results(data, "speak")["results"]
    assert listed[0]["path_play"] == play

    # After tmp/play is cleared (engine restart), outputs.list returns None and outputs.play rebuilds the mono sum mix.
    play.unlink()
    assert results.list_results(data, "speak")["results"][0]["path_play"] is None
    rebuilt = Path(results.playable(data, str(path))["path_play"])
    assert rebuilt == play and rebuilt.is_file()
    mix2, _ = sf.read(rebuilt, dtype="float32")
    assert np.abs(mix2[:q]).max() == pytest.approx(0.25, abs=0.02)
    assert np.abs(mix2[2 * q :]).max() == pytest.approx(0.6, abs=0.02)


def test_dialogue_null_in_line_keeps_top_level_defaults(env, monkeypatch):
    ctx, _data, _backend = env
    seen_factors: list[float] = []
    seen_normox: list[bool] = []
    orig_synth = tts.LANES.synthesize

    async def spy_synth(b, text, lang, ref, synth_params, turn=None, conversion=None):
        seen_factors.append(synth_params.duration_factor)
        return await orig_synth(b, text, lang, ref, synth_params, turn, conversion)

    async def spy_normox(text, lang, enabled):
        seen_normox.append(enabled)
        return text

    monkeypatch.setattr(tts.LANES, "synthesize", spy_synth)
    monkeypatch.setattr(normox, "prepare", _noop_async)
    monkeypatch.setattr(normox, "say", spy_normox)

    _run(
        ctx,
        {
            "speed": 1.2,
            "normox": True,
            "lines": [
                {"voice_id": "alice", "text": "Line one.", "speed": None, "normox": None},
                {"voice_id": "bob", "text": "Line two.", "speed": 0.9, "normox": False},
            ],
        },
    )
    assert seen_factors[0] == pytest.approx(tts.duration_factor_for(1.2))
    assert seen_factors[1] == pytest.approx(tts.duration_factor_for(0.9))
    assert seen_normox == [True, False]


def test_dialogue_saves_full_text_without_truncation(env):
    ctx, _data, _backend = env
    lines = [
        {"voice_id": "alice" if i % 2 == 0 else "bob", "text": f"Sentence number {i} " + ("x" * 90)} for i in range(8)
    ]
    _started, done = _run(ctx, {"lines": lines})
    side = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
    expected = "\n".join(line["text"] for line in lines)
    assert len(expected) > 700
    assert side["text"] == expected


def test_dialogue_reports_per_line_accent_fallback_and_model(env):
    ctx, _data, backend = env
    backend.copies_accent = True
    started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "English line.", "language": "en", "accent": "native-us"},
                {"voice_id": "bob", "text": "German line.", "language": "de", "accent": "native-us"},
            ]
        },
    )
    for payload in (started, done):
        choices = payload["line_choices"]
        assert len(choices) == 2
        assert choices[0]["model"] == "fake"
        assert choices[0]["accent"] == "own"
        assert choices[0]["accent_fallback"] == "no_converter"
        assert "accent_note" in choices[0]
        assert choices[1]["model"] == "fake"
        assert choices[1]["accent"] == "own"
        assert choices[1]["accent_fallback"] == "not_english"
        assert "accent_note" in choices[1]


def test_dialogue_groups_by_model_and_preserves_order(env, monkeypatch):
    ctx, _data, _backend = env

    class _NamedBackend(_FakeBackend):
        def __init__(self, name: str):
            super().__init__()
            self.name = name

    model_a = _NamedBackend("voxcpm")
    model_b = _NamedBackend("chatterbox")
    synth_order: list[tuple[str, str]] = []
    orig_synth = tts.LANES.synthesize

    def pick_backend(params):
        m = params.get("model")
        return str(params.get("language") or "en"), (model_b if m == "chatterbox" else model_a)

    async def spy_synth(b, text, lang, ref, synth_params, turn=None, conversion=None):
        synth_order.append((b.name, text))
        return await orig_synth(b, text, lang, ref, synth_params, turn, conversion)

    monkeypatch.setattr(tts, "speech_language", pick_backend)
    monkeypatch.setattr(tts.LANES, "synthesize", spy_synth)

    started, done = _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "A0", "model": "voxcpm"},
                {"voice_id": "bob", "text": "B1", "model": "chatterbox"},
                {"voice_id": "alice", "text": "A2", "model": "voxcpm"},
                {"voice_id": "bob", "text": "B3", "model": "chatterbox"},
            ]
        },
    )
    # Synthesized grouped by model so each model loads once (no alternating reloads).
    assert synth_order == [("voxcpm", "A0"), ("voxcpm", "A2"), ("chatterbox", "B1"), ("chatterbox", "B3")]
    # Chunks and timeline are still emitted and saved in original line order.
    chunks = [ev[2] for ev in ctx.events if ev[0] == "tts.chunk"]
    assert [(c["index"], c["line"], c["voice_id"]) for c in chunks] == [
        (0, 0, "alice"),
        (1, 1, "bob"),
        (2, 2, "alice"),
        (3, 3, "bob"),
    ]
    side = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
    assert [s["text"] for s in side["segments"]] == ["A0", "B1", "A2", "B3"]
    assert [c["model"] for c in started["line_choices"]] == ["voxcpm", "chatterbox", "voxcpm", "chatterbox"]


def test_dialogue_uses_ahead_for_batched_models(env, monkeypatch):
    ctx, _data, backend = env
    backend.at_once = 4
    in_flight = 0
    peak = 0
    orig_synth = tts.LANES.synthesize

    async def concurrent_synth(b, text, lang, ref, synth_params, turn=None, conversion=None):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        try:
            return await orig_synth(b, text, lang, ref, synth_params, turn, conversion)
        finally:
            in_flight -= 1

    monkeypatch.setattr(tts.LANES, "synthesize", concurrent_synth)
    _run(
        ctx,
        {
            "lines": [
                {"voice_id": "alice", "text": "One."},
                {"voice_id": "bob", "text": "Two."},
                {"voice_id": "alice", "text": "Three."},
                {"voice_id": "bob", "text": "Four."},
            ]
        },
    )
    assert peak >= 2


def test_dialogue_validation_and_commercial_check(env):
    ctx, data, _backend = env
    with pytest.raises(EngineError) as err:
        asyncio.run(dialogue.tts_dialogue(ctx, {"lines": []}))
    assert err.value.code == "bad_request"

    with pytest.raises(EngineError) as err:
        asyncio.run(
            dialogue.tts_dialogue(
                ctx,
                {"lines": [{"voice_id": "alice", "text": "Hi."}], "tracks": "multichannel", "output_format": "mp3"},
            )
        )
    assert err.value.code == "bad_request"

    with pytest.raises(EngineError) as err:
        asyncio.run(dialogue.tts_dialogue(ctx, {"lines": [{"voice_id": "missing", "text": "Hi."}]}))
    assert err.value.code == "not_found"

    # Commercial mode rejects a personal voice.
    _make_voice(data, "personal", "Personal", "en")
    try:
        licensing.load(427193)
        with pytest.raises(EngineError) as err:
            asyncio.run(dialogue.tts_dialogue(ctx, {"lines": [{"voice_id": "personal", "text": "Hi."}]}))
        assert err.value.code == "bad_request"
        assert err.value.reason in ("personal_voice", "voice_origin_unknown")
    finally:
        licensing.load(None)
