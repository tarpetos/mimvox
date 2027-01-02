import asyncio

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import accent, backends, config, licensing, loudmark, narration, tts, watermark
from mimvox_engine import audio_util as au
from mimvox_engine.backends.even import CEILING, EXCLAIMED, LEVEL, LOST_S, STYLES, even, lost, quieter_breaths, steady
from test_loudmark import NUMBER, voice
from test_watermark import MARK, Backend, Ctx

SR = 24000


def said(seconds, start_db=-20.0, end_db=None, seed=1):
    """A buzz in syllables of 0.2 s with short gaps, from one level to the other."""
    at = np.arange(int(seconds * SR)) / SR
    sound = (at * (130 + 20 * np.sin(2 * np.pi * 0.5 * at)) % 1 - 0.5) * (at % 0.25 < 0.2)
    sound += np.random.default_rng(seed).normal(0, 0.003, len(at))
    db = np.linspace(start_db, start_db if end_db is None else end_db, len(at))
    return (sound / np.sqrt((sound**2).mean() / 0.8) * 10 ** (db / 20)).astype(np.float32)


def pause(seconds, db=-70.0):
    return np.random.default_rng(2).normal(0, 10 ** (db / 20), int(seconds * SR)).astype(np.float32)


def db(x, share=0.8):
    return 10 * np.log10((np.asarray(x, np.float64) ** 2).mean() / share)


def levels(x):
    return [db(part) for part in np.array_split(x, len(x) // SR)]


@pytest.mark.parametrize(
    ("start_db", "end_db"), [(-17, -29), (-36, -36), (-20, -20), (-18, -33), (-24, -54), (-46, -22)]
)
def test_every_second_of_a_take_has_one_level(start_db, end_db):
    out = even(said(12, start_db, end_db), SR)
    assert levels(out) == pytest.approx([LEVEL] * 12, abs=1.5)


def test_a_quiet_phrase_between_loud_ones_is_lifted_and_the_pauses_are_not():
    parts = [said(3, -18), pause(0.6), said(1, -33), pause(0.6), said(3, -18)]
    out = np.split(even(np.concatenate(parts), SR), np.cumsum([len(p) for p in parts])[:-1])
    assert [db(out[i]) for i in (0, 2, 4)] == pytest.approx([LEVEL] * 3, abs=1.0)
    for i in (1, 3):
        assert db(out[i][SR // 5 : -SR // 5], 1) < -69


@pytest.mark.parametrize("noise_db", [-55, -45])
def test_a_breath_in_a_long_pause_stays_as_quiet_as_it_was(noise_db):
    breath = pause(0.3, noise_db)
    x = np.concatenate([said(2, -34), pause(0.5), breath, pause(0.5), said(2, -34)])
    at = int(2.5 * SR)
    assert db(even(x, SR)[at : at + len(breath)], 1) == pytest.approx(db(breath, 1), abs=0.5)


def test_a_breath_right_after_a_soft_word_is_not_raised():
    soft, breath = said(0.25, -37), pause(0.4, -52)
    x = np.concatenate([said(3, -27), soft, pause(0.05), breath, pause(0.1), said(3, -27)])
    at = int(3.45 * SR)
    assert db(even(x, SR)[at : at + SR // 5], 1) < db(breath, 1) + 1


@pytest.mark.parametrize(("breath_db", "left"), [(-44, -56), (-62, -67)])
def test_a_breath_is_lowered_and_no_pause_falls_silent(breath_db, left):
    parts = [said(2), pause(0.5), pause(0.4, breath_db), pause(0.5), said(2), pause(0.8), said(2)]
    cuts = np.cumsum([len(p) for p in parts])[:-1]
    before, after = np.split(np.concatenate(parts), cuts), np.split(quieter_breaths(np.concatenate(parts), SR), cuts)
    assert db(after[2][SR // 20 : -SR // 20], 1) == pytest.approx(left, abs=1.5)
    for i in (1, 3, 5):
        assert db(after[i], 1) == pytest.approx(db(before[i], 1), abs=1.0)
    for i in (0, 4, 6):
        assert np.abs(after[i] - before[i]).max() < 0.01


def test_a_breath_that_fills_its_pause_is_lowered_too():
    breath = pause(0.5, -44)
    x = np.concatenate([said(2), breath, said(2), pause(0.8), said(2), pause(0.8), said(2)])
    middle = slice(2 * SR + SR // 8, 2 * SR + len(breath) - SR // 8)
    assert db(quieter_breaths(x, SR)[middle], 1) < -53


@pytest.mark.parametrize("x", [np.zeros(0), np.zeros(SR), pause(1.0), said(2)])
def test_a_take_without_a_pause_keeps_its_sound(x):
    assert np.abs(quieter_breaths(x, SR) - x).max(initial=0) < 0.01


def test_an_even_take_stays_as_it_is():
    x = said(8, LEVEL)
    change = np.array(levels(even(x, SR))) - levels(x)
    assert np.abs(change).max() < 0.5


def test_a_stressed_word_stays_louder_than_the_one_before():
    x, word = said(4, -30), SR // 5
    x[SR : SR + word] *= 1.6
    out = even(x, SR)
    before = SR - SR // 4
    assert db(out[SR : SR + word], 1) - db(out[before : before + word], 1) > 3


def test_only_the_sentence_with_an_exclamation_mark_is_louder():
    parts = [said(3, -25), pause(0.5), said(2, -25), pause(0.5), said(3, -25)]
    text = "It was a quiet morning on the hill. Look at the sea! And then nobody said a word."
    out = np.split(even(np.concatenate(parts), SR, text), np.cumsum([len(p) for p in parts])[:-1])
    assert [db(out[i]) - LEVEL for i in (0, 2, 4)] == pytest.approx([0, EXCLAIMED, 0], abs=0.7)
    assert db(even(said(3, -25), SR, "Look!")) == pytest.approx(LEVEL + EXCLAIMED, abs=0.5)


@pytest.mark.parametrize("style", STYLES)
def test_a_shout_is_louder_and_a_whisper_quieter(style):
    for start_db in (-15, -32):
        assert db(even(said(3, start_db), SR, "Go away.", style)) == pytest.approx(LEVEL + STYLES[style], abs=0.7)


def test_a_whisper_has_no_pitch_and_is_leveled_all_the_same():
    whisper = np.random.default_rng(3).normal(0, 0.01, 3 * SR).astype(np.float32)
    assert db(even(whisper, SR, "", "whisper"), 1) == pytest.approx(LEVEL + STYLES["whisper"], abs=0.7)


def test_no_peak_is_over_the_ceiling_also_between_the_samples():
    x = said(3, -25)
    x[:: SR // 4] = 0.9
    at = np.arange(SR // 20)
    x[SR : SR + len(at)] = 0.6 * np.sin(np.pi / 2 * at + np.pi / 4)
    out = even(x, SR)
    assert np.abs(np.fft.irfft(np.fft.rfft(out), 8 * len(out)) * 8).max() <= CEILING * 1.01
    assert levels(out)[2] == pytest.approx(LEVEL, abs=1.5)


@pytest.mark.parametrize("n", [0, 10, 1000, 3 * SR])
def test_silence_stays_silence(n):
    assert not even(np.zeros(n, np.float32), SR).any()


def test_a_faint_hum_is_not_made_a_voice():
    hum = (0.001 * np.sin(2 * np.pi * 100 * np.arange(3 * SR) / SR)).astype(np.float32)
    assert db(even(hum, SR), 1) < -42


def test_the_same_take_gives_the_same_sound_and_a_second_pass_changes_little():
    x = said(8, -22, -40)
    once = even(x, SR)
    assert np.array_equal(once, even(x, SR))
    assert np.abs(20 * np.log10(np.abs(even(once, SR)).max() / np.abs(once).max())) < 0.5


GOOD, FADED = said(10, -20, -34), np.concatenate([said(4, -20), said(6, -45, -55)])
WORSE = np.concatenate([said(2, -20), said(8, -45, -55)])


def test_a_take_whose_voice_goes_away_is_told():
    assert lost(GOOD, SR) == 0
    assert LOST_S < lost(FADED, SR) < lost(WORSE, SR)
    assert lost(pause(4), SR) == 4


@pytest.mark.parametrize(
    ("takes", "kept", "made"),
    [((GOOD, FADED), 0, 1), ((FADED, GOOD, WORSE), 1, 2), ((WORSE, FADED, WORSE, GOOD), 1, 3), ((pause(4),) * 3, 0, 3)],
)
def test_a_faded_take_is_made_again_and_the_best_is_kept(takes, kept, made):
    left = iter(takes)
    assert steady(lambda: next(left), SR) is takes[kept]
    assert len(list(left)) == len(takes) - made


class Uneven(Backend):
    TAKES = (said(6, -20), said(6, -35), said(8, -22, -50))

    async def synthesize(self, text, lang, ref, params):
        sf.write(params.out_path, self.TAKES[int(text[-2])], SR)
        return params.out_path


@pytest.mark.parametrize("name", [b.name for b in backends.all_backends()])
def test_speak_gives_every_models_segments_one_level_before_the_mark(tmp_path, monkeypatch, name):
    at_mark = []

    async def mark(path):
        at_mark.append(levels(au.read_mono(path)[0]))

    monkeypatch.setattr(watermark, "mark", mark)
    ctx, segs = Ctx(), [tts.Segment(f"This is sentence {i}.", 200) for i in range(3)]
    args = (ctx, "job", config.DataDir(tmp_path), Uneven(name), "en", tmp_path / "ref.wav", segs, 0.8, "best")
    asyncio.run(tts._generate(*args, "", "", 0.0, None, 1.0, "wav", accent.Choice("own")))
    assert [event for event, _ in ctx.events][-1] == "tts.done"
    assert len(at_mark) == 3
    assert np.concatenate(at_mark) == pytest.approx(LEVEL, abs=1.5)


def test_the_mark_is_read_from_speech_brought_to_one_level(tmp_path, monkeypatch):
    monkeypatch.setattr(licensing, "number", lambda: NUMBER)
    path = tmp_path / "s.wav"
    au.write_wav(path, voice(12, SR) * np.linspace(0.3, 0.01, 12 * SR, dtype=np.float32), SR)

    async def run():
        await tts.one_loudness(path, "A long sentence.")
        await MARK(path)

    asyncio.run(run())
    x, _ = au.read_mono(path)
    found = loudmark.read(au.resample(x, SR, loudmark.SR))
    assert found.sure() and found.number == NUMBER


def test_a_book_reaches_its_loudness_without_a_peak_in_the_way():
    meter = narration.ChapterMeter(SR)
    meter.feed(even(said(20, -30), SR))
    gain = 20 * np.log10(meter.gain())
    assert meter.loudness() + gain == pytest.approx(narration.TARGET_LUFS, abs=0.5)
