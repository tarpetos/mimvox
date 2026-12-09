import asyncio

import numpy as np
from mimvox_engine import audio_util as au
from mimvox_engine import tts


def test_the_speed_is_the_work_time_for_a_second_of_speech(tmp_path, monkeypatch):
    clock = iter([100.0, 103.0])
    monkeypatch.setattr(tts.time, "time", lambda: next(clock))

    async def synthesize(text, lang, ref, params):
        au.write_wav(params.out_path, np.zeros(au.OUT_SR * 12, dtype=np.float32))
        return str(params.out_path)

    monkeypatch.setattr(tts.OMNIVOICE, "synthesize", synthesize)
    assert asyncio.run(tts._speed_test("ref.wav", "en", tmp_path / "speed.wav")) == 0.25


def test_nothing_spoken_gives_no_speed(tmp_path, monkeypatch):
    async def synthesize(text, lang, ref, params):
        au.write_wav(params.out_path, np.zeros(au.OUT_SR // 2, dtype=np.float32))
        return str(params.out_path)

    monkeypatch.setattr(tts.OMNIVOICE, "synthesize", synthesize)
    assert asyncio.run(tts._speed_test("ref.wav", "en", tmp_path / "speed.wav")) is None
