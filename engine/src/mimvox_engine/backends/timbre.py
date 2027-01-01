"""One brightness for the pieces a voice speaks. The workers load this file by path, so it needs NumPy alone."""

from collections import deque
from itertools import pairwise

import numpy as np

Floats = Steps = np.ndarray

EDGES = (2000, 3000, 4500, 6500, 9000, 12000)  # Hz
BODY = (300, 2000)
MOST = 4.0  # dB
NOTHING, LITTLE = -52.0, -42.0  # dB against the body: a band the model left out has only noise to lift
SIZE, HOP = 2048, 512
STEP_S = 0.01  # of the steps that say where the voice is
SLOW_S = 1.0
ENOUGH_S = 1.0  # of voice, for a piece to count
PIECES = 200


class Timbre:
    """Remembers how bright each voice was, and brings its next piece slowly towards the median."""

    def __init__(self) -> None:
        self._heard: dict[object, deque[Floats]] = {}

    def even(self, x: Floats, sr: int, voice: Steps, key: object) -> Floats:
        """The mono ``x`` with its voiced sounds from 2 to 12 kHz towards the earlier pieces of ``key``. ``voice``: the
        steps of 10 ms that hold voice. Consonants without voice, breaths and pauses stay as they are."""
        if len(x) < SIZE or not voice.any():
            return x
        padded = np.pad(np.asarray(x, np.float32), (SIZE, SIZE + HOP))
        starts = np.arange(0, len(padded) - SIZE, HOP)
        window = np.sqrt(np.hanning(SIZE + 1)[:-1]).astype(np.float32)
        spectra = np.fft.rfft(padded[starts[:, None] + np.arange(SIZE)] * window, axis=1)
        middle = (starts - SIZE / 2) / sr
        inside = (middle >= 0) & (middle < len(voice) * STEP_S)
        voiced = inside & voice[np.clip((middle / STEP_S).astype(int), 0, len(voice) - 1)]
        if not voiced.any():
            return x
        levels = _levels(spectra, sr)
        heard = self._heard.get(key, ())
        own = levels[voiced].mean(0)
        if voiced.sum() * HOP >= ENOUGH_S * sr:
            heard = self._heard.setdefault(key, deque(maxlen=PIECES))
            heard.append(own)
        target = np.median(heard, 0) if heard else own
        gain = _gain(levels, voiced, target, HOP / sr)
        pieces = np.fft.irfft(spectra * 10 ** (_over_all(gain, sr) / 20), SIZE, axis=1) * window
        out, weight = np.zeros(len(padded)), np.zeros(len(padded))
        for start, piece in zip(starts, pieces, strict=True):
            out[start : start + SIZE] += piece
            weight[start : start + SIZE] += window**2
        return (out / np.maximum(weight, 1e-6))[SIZE : SIZE + len(x)].astype(np.float32)


def _levels(spectra: Floats, sr: int) -> Floats:
    """The bands between ``EDGES`` in dB against the body of the voice, for every frame."""
    power, hz = np.abs(spectra) ** 2, np.fft.rfftfreq(SIZE, 1 / sr)

    def band(low: float, high: float) -> Floats:
        return 10 * np.log10(power[:, (hz >= low) & (hz < high)].sum(1) + 1e-9)

    return np.stack([band(*edges) for edges in pairwise(EDGES)], 1) - band(*BODY)[:, None]


def _gain(levels: Floats, voiced: Steps, target: Floats, step_s: float) -> Floats:
    reach = round(3 * SLOW_S / step_s)
    near = np.exp(-0.5 * (np.arange(-reach, reach + 1) * step_s / SLOW_S) ** 2)

    def around(values: Floats, weights: Floats) -> Floats:
        side = len(weights) // 2
        return np.convolve(np.pad(values, side), weights, "valid")

    count = np.maximum(around(voiced.astype(np.float64), near), 1e-3)
    now = np.stack([around(np.where(voiced, band, 0.0), near) for band in levels.T], 1) / count[:, None]
    gain = np.clip(target - now, -MOST, MOST)
    gain = np.where(gain > 0, gain * np.clip((now - NOTHING) / (LITTLE - NOTHING), 0, 1), gain)
    soft = 2 * round(0.05 / step_s) + 1
    return gain * around(voiced.astype(np.float64), np.ones(soft) / soft)[:, None]


def _over_all(gain: Floats, sr: int) -> Floats:
    """The gain of every frequency, smooth between the middles of the bands and none below and above them."""
    hz = np.log(np.maximum(np.fft.rfftfreq(SIZE, 1 / sr), 1.0))
    middles = np.log([1500.0, *(np.sqrt(a * b) for a, b in pairwise(EDGES)), 14000.0])
    at = np.clip(np.searchsorted(middles, hz), 1, len(middles) - 1)
    share = np.clip((hz - middles[at - 1]) / (middles[at] - middles[at - 1]), 0, 1)
    ends = np.pad(gain, ((0, 0), (1, 1)))
    return ends[:, at - 1] * (1 - share) + ends[:, at] * share
