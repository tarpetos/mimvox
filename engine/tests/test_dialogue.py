import asyncio
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import audio_util as au
from mimvox_engine import config, dialogue, licensing, media, results, rvc, speech, tts, watermark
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

    monkeypatch.setattr(dialogue.LANES, "synthesize", fake_synth)
    monkeypatch.setattr(dialogue.LANES, "count", lambda *_a: None)
    monkeypatch.setattr(dialogue.LANES, "begin", lambda: None)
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

    side = json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))
    assert side["kind"] == "speak"
    assert side["mode"] == "dialogue"
    assert [s["voice_id"] for s in side["segments"]] == ["alice", "bob", "alice"]
    assert side["segments"][0]["start"] == 0.0
    assert side["segments"][1]["start"] == pytest.approx(0.45, abs=0.005)
    assert side["segments"][2]["start"] == pytest.approx(1.2, abs=0.005)
    assert len(backend.calls) == 3


def test_dialogue_folder_exports_time_aligned_track_per_speaker(env):
    ctx, _data, _backend = env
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


def test_dialogue_multichannel_writes_one_channel_per_speaker(env):
    ctx, _data, _backend = env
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
