import numpy as np
import pytest
from mimvox_engine.backends.even import LEVEL, PEAK, even

SR = 44100


def words(seconds, start_db, end_db):
    """Noise in bursts of 0.4 s with pauses of 0.1 s, from one level to the other."""
    at = np.arange(int(seconds * SR)) / SR
    noise = np.random.default_rng(1).standard_normal(len(at))
    return (noise * (at % 0.5 < 0.4) * 10 ** (np.linspace(start_db, end_db, len(at)) / 20)).astype(np.float32)


def levels(x):
    parts = np.array_split(x, len(x) // SR)
    return [20 * np.log10(np.sqrt((part**2).mean() / 0.8)) for part in parts]


@pytest.mark.parametrize(("start_db", "end_db"), [(-17, -29), (-32, -36), (-20, -20)])
def test_a_take_that_fades_comes_out_even(start_db, end_db):
    out = even(words(12, start_db, end_db), SR)
    assert max(levels(out)) - min(levels(out)) < 2.5
    assert abs(np.mean(levels(out)) - 20 * np.log10(LEVEL)) < 1.5
    assert out.dtype == np.float32 and len(out) == 12 * SR


def test_pauses_are_not_raised_and_nothing_clips():
    x = words(6, -20, -30)
    x[2 * SR : 4 * SR] = np.random.default_rng(2).standard_normal(2 * SR) * 1e-4
    x[5 * SR] = 0.99
    out = even(x, SR)
    assert np.sqrt((out[int(2.2 * SR) : int(3.8 * SR)] ** 2).mean()) < 1e-3
    assert np.abs(out).max() <= PEAK + 1e-6


@pytest.mark.parametrize("n", [0, 100, SR])
def test_silence_stays_as_it_is(n):
    assert not even(np.zeros(n, np.float32), SR).any()
