"""One loudness for all generated speech. The standalone workers load this file by path, so it needs NumPy alone."""

import re
from collections.abc import Callable

import numpy as np

Floats = Steps = np.ndarray

LEVEL = -20.0  # dBFS, RMS of the voice
STYLES = {"whisper": -6.0, "shout": 3.0}
EXCLAIMED = 2.0
CEILING = 10 ** (-3 / 20)  # room for the mark (0.5 dB) and for a book's chapters, which are made 2 dB louder
# ZONOS3-Mini faded by 36 dB within a take and still spoke clearly. What has no pitch, or is faint from end to end, may
# be hiss or hum.
MOST, MOST_UNSURE = 40.0, 18.0
FAINT = -50.0

STEP_S = 0.01
RATE, FRAME, SIZE = 8000, 320, 1024  # of the search for a pitch
VOICED = 0.6
BELOW_NEAR, BELOW_ALL, FLOOR = 20.0, 45.0, -72.0  # dB; a voice is not further below what is around it
SHORT, NOISE_DB = 25, 12.0  # steps; in 23 of 120 clips of real people a breath or a click had a pitch
AROUND = 150  # steps
PAUSE = 25
EDGE = 30  # a consonant without a voice before or after a phrase
SLOW = 80  # steps: the gain follows the voice over about 2 s, longer than a word
LEAK = 0.05  # what other phrases count, for one of a word or two
FADE = 10
BREATH, BREATH_FADE = 12.0, 5  # dB a breath is lowered by at most, and the steps from a word on until it is
LOST_DB, LOST_S = 20.0, 2.0

_SENTENCE = re.compile(r"[^.!?\u2026\u3002\uff01\uff1f]*(?:[.!?\u2026\u3002\uff01\uff1f]+|$)")


def even(x: Floats, sr: int, text: str = "", style: str | None = None) -> Floats:
    """The mono ``x`` with every phrase at one level, slow fades lifted, its pauses no louder and no peak over
    ``CEILING``. ``text`` and ``style`` say what is to be louder or quieter than the rest."""
    x = np.asarray(x, np.float32)
    if len(x) < sr * STEP_S:
        return x
    level, pitched = _frames(x, sr)
    voice = _voice(level, pitched)
    most = MOST if level.max() > FAINT else MOST_UNSURE
    if style == "whisper" or voice.sum() < 5:
        voice, most = _loud(level), MOST_UNSURE
    if not voice.any():
        return x
    phrases = _phrases(voice)
    target = LEVEL + STYLES.get(style, 0.0) + _exclaimed(text, voice)
    gain = _gain(level, voice, phrases, target, most)
    gain -= np.maximum(gain, 0.0) * np.minimum(_into_pause(_spoken(level, voice, phrases)) / FADE, 1.0)
    at = (np.arange(len(level)) + 0.5) * sr * STEP_S
    return _limited(x * 10 ** (np.interp(np.arange(len(x)), at, gain) / 20), sr).astype(np.float32)


def quieter_breaths(x: Floats, sr: int) -> Floats:
    """The mono ``x`` with what is heard in its pauses lowered, down to the noise of the pause and no further."""
    x = np.asarray(x, np.float32)
    if len(x) < sr * STEP_S:
        return x
    level, pitched = _frames(x, sr)
    voice = _voice(level, pitched)
    if not voice.any():
        return x
    away = _into_pause(_spoken(level, voice, _phrases(voice)))
    pauses = np.split(np.arange(len(away)), np.flatnonzero(np.diff(away > 0)) + 1)
    pauses = [steps for steps in pauses if away[steps[0]] > 0]
    if not pauses:
        return x
    floors = [np.percentile(level[steps], 10) for steps in pauses]
    usual, gain = np.median(floors), np.zeros(len(level))
    for steps, floor in zip(pauses, floors, strict=True):  # a breath may fill its pause
        gain[steps] = -np.clip(level[steps] - max(min(floor, usual), FLOOR) - 3.0, 0.0, BREATH)
    gain = _around(gain, 3, np.mean) * np.minimum(away / BREATH_FADE, 1.0)
    at = (np.arange(len(level)) + 0.5) * sr * STEP_S
    return (x * 10 ** (np.interp(np.arange(len(x)), at, gain) / 20)).astype(np.float32)


def steady(take: Callable[[], Floats], sr: int, tries: int = 3) -> Floats:
    """The first take whose voice does not all but go away, else the one of ``tries`` that lacks it the shortest."""
    best, least = None, np.inf
    for _ in range(tries):
        x = take()
        away = lost(x, sr)
        if away < least:
            best, least = x, away
        if away < LOST_S:
            break
    return best


def voiced(x: Floats, sr: int) -> Steps:
    """Which steps of 10 ms hold voice."""
    return _voice(*_frames(np.asarray(x, np.float32), sr))


def lost(x: Floats, sr: int) -> float:
    """For how many seconds the voice is far below its loudest; all of ``x`` when there is none."""
    level, pitched = _frames(np.asarray(x, np.float32), sr)
    voice = _voice(level, pitched)
    if not voice.any():
        return max(len(x) / sr, LOST_S)
    near = _smooth(level, voice, np.zeros(len(level)))
    return float((voice & (near < near[voice].max() - LOST_DB)).sum() * STEP_S)


def _frames(x: Floats, sr: int) -> tuple[Floats, Floats]:
    """For every step: the level in dBFS, and how much the sound repeats as a voice does."""
    n = max(1, int(len(x) / sr / STEP_S))
    sums = np.append(0.0, np.cumsum(x.astype(np.float64) ** 2))
    middle = (np.arange(n) + 0.5) * STEP_S
    first, last = (np.clip(((middle + d) * sr).astype(int), 0, len(x)) for d in (-STEP_S, STEP_S))
    power = np.maximum(sums[last] - sums[first], 0.0) / np.maximum(last - first, 1)
    x, halves = _to_half_seconds(x, sr)
    size = halves * RATE // 2
    low = np.fft.irfft(np.fft.rfft(x)[: size // 2 + 1], size) * size / len(x)
    step, window = int(RATE * STEP_S), np.hanning(FRAME)
    low = np.pad(low, (FRAME // 2, FRAME + step))
    frames = low[np.minimum(step * np.arange(n), len(low) - FRAME)[:, None] + np.arange(FRAME)] * window
    same = np.fft.irfft(np.abs(np.fft.rfft(frames, SIZE)) ** 2, SIZE)[:, :FRAME]
    alone = np.fft.irfft(np.abs(np.fft.rfft(window, SIZE)) ** 2, SIZE)[:FRAME]
    lags = slice(RATE // 400, RATE // 60)
    pitched = (same[:, lags] / (alone[lags] / alone[0])).max(1) / (same[:, 0] + 1e-12)
    return 10 * np.log10(power + 1e-12), pitched


def _to_half_seconds(x: Floats, sr: int) -> tuple[Floats, int]:
    """Padded: a Fourier transform is slow where the length has a large prime factor."""
    halves = max(1, -(-len(x) // (sr // 2)))
    return np.pad(x, (0, halves * (sr // 2) - len(x))), halves


def _around(values: Floats, reach: int, of: Callable[..., Floats]) -> Floats:
    return of(np.lib.stride_tricks.sliding_window_view(np.pad(values, reach, mode="edge"), 2 * reach + 1), axis=1)


def _loud(level: Floats) -> Steps:
    return level > np.maximum(_around(level, AROUND, np.max) - BELOW_NEAR, max(FLOOR, level.max() - BELOW_ALL))


def _voice(level: Floats, pitched: Floats) -> Steps:
    voice = _around((_loud(level) & (pitched > VOICED)).astype(np.float64), 2, np.mean) > 0.5
    phrases = _phrases(voice)
    size = np.bincount(phrases, voice)
    loud = 10 * np.log10(np.bincount(phrases, voice * 10 ** (level / 10)) / np.maximum(size, 1) + 1e-12)
    words = np.flatnonzero(size >= SHORT)
    for i in np.flatnonzero(size < SHORT):
        at = np.searchsorted(words, i)
        beside = loud[words[max(at - 1, 0) : at + 1]]
        if len(beside) and loud[i] < beside.min() - NOISE_DB:
            voice &= phrases != i
    return voice


def _phrases(voice: Steps) -> Floats:
    """The number of its phrase for every step; a pause belongs to the phrase before it."""
    at = np.flatnonzero(voice)
    starts = np.concatenate([at[:1], at[1:][np.diff(at) > PAUSE]])
    return np.maximum(np.searchsorted(starts, np.arange(len(voice)), side="right") - 1, 0)


def _spoken(level: Floats, voice: Steps, phrases: Floats) -> Steps:
    """The voice with the consonants beside it. A breath is further below the voice than they are."""
    return voice | (_around(voice, EDGE, np.max) & (level > _smooth(level, voice, phrases) - BELOW_NEAR))


def _into_pause(spoken: Steps) -> Floats:
    """The steps from every step to the nearest speech; 0 between the sounds of a word."""
    at, steps = np.flatnonzero(spoken), np.arange(len(spoken))
    after = np.searchsorted(at, steps)
    ahead = np.append(at, len(spoken) * 2)[after] - steps
    behind = steps - np.append(-len(spoken) * 2, at)[after]
    return np.where(ahead + behind <= PAUSE, 0, np.minimum(ahead, behind))


def _smooth(level: Floats, voice: Steps, phrases: Floats) -> Floats:
    """The level of the voice around every step, mostly of its own phrase."""
    window = np.exp(-0.5 * (np.arange(-4 * SLOW, 4 * SLOW + 1) / SLOW) ** 2)
    power = np.where(voice, 10 ** (level / 10), 0.0)

    def sums(values: Floats) -> Floats:
        return np.convolve(np.pad(values, 4 * SLOW), window, "valid")

    over, count = LEAK * sums(power), LEAK * sums(voice.astype(np.float64))
    for phrase in np.unique(phrases):
        own = phrases == phrase
        over += (1 - LEAK) * own * sums(power * own)
        count += (1 - LEAK) * own * sums((voice & own).astype(np.float64))
    return 10 * np.log10(np.maximum(over, 1e-12) / np.maximum(count, 1e-6))


def _gain(level: Floats, voice: Steps, phrases: Floats, target: Floats | float, most: float) -> Floats:
    gain = np.zeros(len(level))
    for _ in range(3):  # on a slope the window leans to its louder side
        gain = np.clip(gain + target - _smooth(level + gain, voice, phrases), -most, most)
        gain = np.interp(np.arange(len(gain)), np.flatnonzero(voice), gain[voice])
    return gain


def _exclaimed(text: str, voice: Steps) -> Floats | float:
    """How much louder every step is to be. Which phrases a sentence is, is told by its share of the letters."""
    said = [s for s in _SENTENCE.findall(text) if any(map(str.isalnum, s))]
    loud = [("!" in s or "\uff01" in s) for s in said]
    if not any(loud) or all(loud):
        return EXCLAIMED * float(any(loud))
    letters = np.cumsum([sum(map(str.isalnum, s)) for s in said])
    at = np.flatnonzero(voice)
    cuts = np.flatnonzero(np.diff(at) > PAUSE)
    ends, first = [], 0
    for share in letters[:-1] / letters[-1]:
        left = cuts[cuts >= first]
        if not len(left):
            break
        pauses = np.minimum(np.diff(at)[left], 60)
        best = left[np.argmin(np.abs(left + 1 - share * len(at)) - pauses)]
        ends.append(at[best + 1])
        first = best + 1
    sentence = np.searchsorted(ends, np.arange(len(voice)), side="right")
    return EXCLAIMED * np.asarray(loud, np.float64)[sentence]


def _limited(x: Floats, sr: int) -> Floats:
    n, block = len(x), sr // 1000
    blocks = -(-n // block)
    padded, _ = _to_half_seconds(x, sr)
    finer = 4 * np.fft.irfft(np.fft.rfft(padded), 4 * len(padded))[: 4 * n]  # the peaks between the samples
    peaks = np.abs(np.pad(finer, (0, 4 * (block * blocks - n)))).reshape(blocks, -1).max(1)
    if peaks.max() <= CEILING:
        return x
    need = _around(np.minimum(1.0, CEILING / np.maximum(peaks, 1e-9)), 8, np.min)
    need = _around(need, 6, np.mean)
    return x * np.interp(np.arange(n), (np.arange(blocks) + 0.5) * block, need)
