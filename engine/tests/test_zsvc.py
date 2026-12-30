import asyncio
import concurrent.futures
import importlib.util
import itertools
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from mimvox_engine import audio_util as au
from mimvox_engine import zsvc
from mimvox_engine.redub import handlers, render
from mimvox_engine.workerproc import WorkerClient, WorkerDied, WorkerError, child_env


class FakeClient:
    def __init__(self, exc):
        self.exc = exc
        self.on_release = []

    def alive(self):
        return True

    async def call(self, *args, **kwargs):
        raise self.exc


def release(exc):
    client = FakeClient(exc)
    asyncio.run(zsvc.ZsvcWorker("model", lambda: client).release_gpu())


def test_a_converter_whose_process_ended_has_nothing_to_release(caplog):
    with caplog.at_level(logging.ERROR):
        release(WorkerDied("the omnivoice worker exited (code 0)"))
    assert "could not release" not in caplog.text


def test_a_failed_release_is_logged(caplog):
    with caplog.at_level(logging.ERROR):
        release(WorkerError("internal", "out of memory"))
    assert "could not release" in caplog.text


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", MagicMock(no_grad=lambda: lambda op: op))
    monkeypatch.setitem(sys.modules, "torchaudio", MagicMock())
    monkeypatch.setattr(sys, "path", [*sys.path])
    path = Path(zsvc.__file__).with_name("zsvc_worker.py")
    spec = importlib.util.spec_from_file_location("mimvox_zsvc_test", path)
    worker = importlib.util.module_from_spec(spec)
    worker.__hosted__ = {"kit": None, "worker": None, "argv": ["--model-dir", "model"]}
    spec.loader.exec_module(worker)
    return worker


def test_a_long_recording_is_cut_at_its_pauses(worker):
    rate = worker.SR
    recording = np.ones(rate * 41, np.float32)
    recording[rate * 17 : rate * 17 + rate // 5] = 0
    windows = worker._windows(recording)
    assert windows[0][0] == 0 and windows[-1][1] == len(recording)
    assert all(end == start for (_, end), (start, _) in itertools.pairwise(windows))
    assert all(rate <= end - start <= worker.WINDOW_S * rate for start, end in windows)
    assert 17 <= windows[0][1] / rate <= 17.2
    assert worker._windows(recording[: rate * 5]) == [(0, rate * 5)]


def test_a_conversion_cancelled_in_its_last_window_ends_there(worker, monkeypatch):
    cancelled = []

    def check_cancel():
        if cancelled:
            raise InterruptedError

    def inference(**_kwargs):
        cancelled.append(True)
        wav = MagicMock()
        wav.squeeze().float().cpu().numpy.return_value = np.ones(worker.SR, np.float32)
        return wav, None

    monkeypatch.setattr(worker, "worker", SimpleNamespace(check_cancel=check_cancel))
    model = SimpleNamespace(device="cpu", tokenizer=lambda _speech: (None, None), inference=inference)
    with pytest.raises(InterruptedError):
        worker._convert(model, np.ones(worker.SR, np.float32), ({}, 0.0), 1)


def test_converted_speech_is_no_louder_than_the_recording(worker, monkeypatch):
    monkeypatch.setattr(worker, "_loudness", lambda x: 20 * np.log10(np.sqrt((x**2).mean())))
    recording = 0.2 * np.sin(np.arange(worker.SR) * 0.1)
    loudness = worker._loudness(recording)
    assert np.allclose(worker._leveled(recording * 6, loudness), recording)
    assert np.allclose(worker._leveled(recording / 2, loudness), recording / 2)
    assert np.abs(worker._leveled(recording * 6, 0)).max() <= 0.99
    assert not worker._leveled(np.zeros(worker.SR), loudness).any()


def test_a_converted_recording_keeps_its_length_and_loudness(tmp_path):
    t = np.arange(render.SR * 2) / render.SR
    quiet = (0.02 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)

    class Loud:
        async def convert(self, src, dst, timeout):
            x, sr = au.read_mono(src)
            au.write_wav(dst, au.resample(x * 20, sr, 24000), 24000)

    clip = render.zero_shot_converter(Loud())
    out = asyncio.run(render.convert(quiet, tmp_path, clip, lambda *a, **k: None))
    assert len(out) == len(quiet)
    assert abs(np.sqrt(np.mean(out**2)) / np.sqrt(np.mean(quiet**2)) - 1) < 0.02


def test_the_converter_counts_as_installed_only_with_setups_stamp(tmp_path):
    folder = tmp_path / "runtime" / zsvc.MODEL_DIR
    folder.mkdir(parents=True)
    (folder / zsvc.MODEL).write_bytes(b"x")
    assert not zsvc.installed({}, tmp_path)
    (folder / zsvc.STAMP).write_text("ok", encoding="utf-8")
    assert zsvc.installed({}, tmp_path)


def test_conversions_at_once_load_the_model_once(worker, monkeypatch, tmp_path):
    together, loads = threading.Barrier(zsvc.AT_ONCE, timeout=10), []
    clip = tmp_path / "clip.wav"
    clip.write_bytes(b"x")

    def load():
        if worker._state["model"] is None:
            loads.append(1)
            worker._state["model"] = "model"

    monkeypatch.setattr(worker, "op_load", load)
    monkeypatch.setattr(worker, "_prompt", lambda *_: ("condition", 0.0))
    monkeypatch.setattr(worker, "_load", lambda _path: None)
    monkeypatch.setattr(worker, "_convert", lambda *_: together.wait() * 0 + np.zeros(worker.SR))
    monkeypatch.setattr(worker, "kit", SimpleNamespace(write_audio=lambda *_, **__: None))
    monkeypatch.setattr(worker, "worker", SimpleNamespace(check_cancel=lambda: None))
    with concurrent.futures.ThreadPoolExecutor(zsvc.AT_ONCE) as threads:
        asked = [{"in": clip, "out": tmp_path / f"{i}.wav", "ref": clip} for i in range(zsvc.AT_ONCE)]
        assert [made["duration_s"] for made in threads.map(worker.op_convert, asked)] == [1.0] * zsvc.AT_ONCE
    assert loads == [1]


KIT_WORKER = """
import importlib.util, sys, threading
spec = importlib.util.spec_from_file_location("kit", sys.argv[1])
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
inp, out = kit.open_channels()
together = threading.Barrier(4, timeout=10)
def convert(_req):
    together.wait()
    return {"elapsed": 1.0}
kit.Worker("zsvc", inp, out, {"convert": convert}, threads=4).run()
"""


def test_a_team_converts_several_blocks_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr("mimvox_engine.workerproc._CLIENTS", [])
    script = tmp_path / "worker.py"
    script.write_text(KIT_WORKER, encoding="utf-8")
    kit = Path(zsvc.__file__).with_name("worker_kit.py")

    async def main():
        team = zsvc.ZsvcTeam("model", sys.executable, "cuda")
        assert team.client.argv[-2:] == ["--threads", str(zsvc.AT_ONCE)]
        client = WorkerClient("zsvc", [sys.executable, "-I", str(script), str(kit)], child_env(), at_once=zsvc.AT_ONCE)
        team._host = lambda: client
        bound = zsvc.Bound(team, "ref.wav", team.turns)
        try:
            return await asyncio.gather(*(bound.convert("in.wav", f"{i}.wav") for i in range(8)))
        finally:
            await team.stop()

    assert asyncio.run(main()) == [1.0] * 8


def test_only_a_model_that_takes_several_blocks_gets_the_team(tmp_path, monkeypatch):
    monkeypatch.setattr(zsvc, "installed", lambda *_: True)
    monkeypatch.setattr("mimvox_engine.workerproc._CLIENTS", [])
    monkeypatch.setattr(zsvc, "_WORKER", None)
    monkeypatch.setattr(zsvc, "_TEAM", None)
    alone, team = zsvc.get({}, tmp_path), zsvc.get({}, tmp_path, together=True)
    assert type(alone) is zsvc.ZsvcWorker and alone.turns is None
    assert isinstance(team, zsvc.ZsvcTeam) and zsvc.get({}, tmp_path, together=True) is team
    assert team.client.env["PYTORCH_ALLOC_CONF"] == "expandable_segments:True"


@pytest.mark.parametrize("at_once", [1, 4])
def test_a_dub_converts_with_the_team_beside_a_model_that_takes_several_blocks(monkeypatch, at_once):
    native = SimpleNamespace(
        ref=SimpleNamespace(path="native.wav", text="Hi."),
        pitch=0,
        index_rate=0.0,
        converter="zero-shot",
        fields=dict,
    )
    monkeypatch.setattr(handlers.accent, "prepare", lambda *_: native)
    monkeypatch.setattr(handlers.zsvc, "get", lambda runtime, root, together=False: "team" if together else "alone")
    monkeypatch.setattr(handlers.tts, "zero_shot", lambda ctx, choice, worker, ref, quality: worker)
    voice = handlers._Voice.__new__(handlers._Voice)
    voice.ctx, voice.data_root = SimpleNamespace(runtime={}), "data"
    voice.ref, voice.index_rate, voice.quality, voice.zs_worker = "ref.wav", 0.0, "best", "alone"
    voice.backend = lambda lang: SimpleNamespace(at_once=at_once)
    choice = handlers.accent.Choice("native-us", converter="zero-shot")
    _, how = asyncio.run(voice.speak_setup(choice, "en"))
    assert how["zs"] == ("team" if at_once > 1 else "alone")


def test_a_converter_that_cannot_start_ahead_leaves_it_to_the_first_conversion(monkeypatch):
    monkeypatch.setattr("mimvox_engine.workerproc._CLIENTS", [])
    team, rooms = zsvc.ZsvcTeam("model", "python", "cuda"), []

    async def once(op, *_args):
        if op == "warm":
            raise WorkerError("no_vram", "CUDA out of memory")
        return {"elapsed": 1.0}

    async def make_room(*_args):
        rooms.append(1)
        return ["zonos_small"]

    async def main():
        bound = zsvc.Bound(team, "ref.wav", team.turns)
        await bound.prepare()
        return await bound.convert("in.wav", "out.wav")

    monkeypatch.setattr(team.client, "_call_once", once)
    monkeypatch.setattr("mimvox_engine.workerproc.make_room", make_room)
    assert asyncio.run(main()) == 1.0 and not rooms


@pytest.mark.parametrize("fits_alone", [True, False])
def test_room_is_made_only_for_a_conversion_that_does_not_fit_alone(monkeypatch, fits_alone):
    monkeypatch.setattr("mimvox_engine.workerproc._CLIENTS", [])
    team, asked, rooms = zsvc.ZsvcTeam("model", "python", "cuda"), [], []

    async def once(*_args):
        asked.append(1)
        if len(asked) == 1 or not (fits_alone or rooms):
            raise WorkerError("no_vram", "CUDA out of memory")
        return {"elapsed": 1.0}

    async def make_room(*_args):
        rooms.append(1)
        return ["zonos_small"]

    monkeypatch.setattr(team.client, "_call_once", once)
    monkeypatch.setattr("mimvox_engine.workerproc.make_room", make_room)
    assert asyncio.run(zsvc.Bound(team, "ref.wav", team.turns).convert("in.wav", "out.wav")) == 1.0
    assert (len(asked), len(rooms)) == ((2, 0) if fits_alone else (3, 1))


def test_those_that_did_not_fit_go_one_after_another_and_then_half_as_many():
    turns, alone, most = zsvc.Turns(4), [], []
    running = 0

    async def work(i):
        nonlocal running
        async with turns:
            running += 1
            most.append((i, running))
            await asyncio.sleep(0.01)
            running -= 1
            if i in (0, 1, 2):
                async with turns.alone():
                    running += 1
                    alone.append((i, running))
                    await asyncio.sleep(0.01)
                    running -= 1

    async def main():
        tasks = [asyncio.ensure_future(work(i)) for i in range(12)]
        await asyncio.sleep(0.015)
        tasks[2].cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(asyncio.wait_for(main(), 10))
    assert [n for _, n in alone] == [1] * len(alone) and {i for i, _ in alone} == {0, 1}
    assert turns.most == 2 and max(n for i, n in most if i > 3) == 2
    assert len(most) == 12
