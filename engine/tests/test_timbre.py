import numpy as np
import pytest
from mimvox_engine.backends import timbre

SR = 44100
RNG = np.random.default_rng(1)


def piece(treble_db, seconds=3.0, top=None):
    """A voice of 150 Hz whose harmonics over 2 kHz are ``treble_db`` louder than usual, between two silences."""
    at = np.arange(int(SR * seconds)) / SR
    sound = np.zeros(len(at))
    for hz in range(150, 12000, 150):
        if top is None or hz < top:
            sound += np.sin(2 * np.pi * hz * at + RNG.uniform(0, 6.3)) * 200 / hz * 10 ** (treble_db * (hz > 2000) / 20)
    quiet = np.zeros(SR // 2)
    return np.concatenate([quiet, sound * 0.1, quiet]).astype(np.float32)


def voice(x):
    return np.abs(x[: len(x) // 441 * 441].reshape(-1, 441)).max(1) > 1e-3


def treble(x, low=3000, high=10000):
    power, hz = np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1 / SR)
    return 10 * np.log10(power[(hz >= low) & (hz < high)].sum() / power[(hz >= 300) & (hz < 1500)].sum())


def even(levels, x, key="a voice"):
    return levels.even(x, SR, voice(x), key)


@pytest.mark.parametrize(("off", "left"), [(-3.0, 0.0), (3.0, 0.0), (-9.0, -5.0)])
def test_a_piece_comes_to_the_ones_before_it_by_4_db_at_most(off, left):
    levels, usual = timbre.Timbre(), piece(0.0)
    for _ in range(3):
        even(levels, usual)
    made = even(levels, piece(off))
    assert treble(made) - treble(usual) == pytest.approx(left, abs=0.4)


def test_the_first_piece_keeps_its_brightness_and_each_voice_its_own():
    levels = timbre.Timbre()
    dark, bright = piece(-3.0), piece(3.0)
    assert treble(even(levels, dark, "one")) == pytest.approx(treble(dark), abs=0.1)
    assert treble(even(levels, bright, "other")) == pytest.approx(treble(bright), abs=0.1)


def test_a_piece_that_changes_inside_is_evened():
    levels = timbre.Timbre()
    x = np.concatenate([piece(2.0, 6.0), piece(-2.0, 6.0)])
    half = len(x) // 2
    made = even(levels, x)
    assert treble(x[:half]) - treble(x[half:]) == pytest.approx(4.0, abs=0.2)
    assert treble(made[:half]) - treble(made[half:]) < 1.0


def test_only_the_voice_is_changed():
    levels = timbre.Timbre()
    for _ in range(3):
        even(levels, piece(4.0))
    x = piece(0.0)
    breath = RNG.normal(0, 1e-3, SR // 4).astype(np.float32)
    x[1000 : 1000 + len(breath)] = breath
    steps = voice(x)
    steps[: SR // 2 // 441] = False
    made = levels.even(x, SR, steps, "a voice")
    assert len(made) == len(x)
    assert np.abs(made[1000 : 1000 + len(breath)] - breath).max() < 2e-5
    assert treble(made) > treble(x) + 2


def test_what_the_model_left_out_is_not_lifted():
    levels = timbre.Timbre()
    for _ in range(3):
        even(levels, piece(0.0))
    x = piece(0.0, top=8000)
    x += RNG.normal(0, 2e-6, len(x)).astype(np.float32)
    assert treble(even(levels, x), 9200, 12000) == pytest.approx(treble(x, 9200, 12000), abs=0.5)


@pytest.mark.parametrize("x", [np.zeros(0), np.zeros(100), np.zeros(SR)])
def test_silence_stays(x):
    assert (timbre.Timbre().even(x.astype(np.float32), SR, np.zeros(len(x) // 441, bool), 1) == x).all()
