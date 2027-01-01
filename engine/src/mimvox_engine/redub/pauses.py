"""The pauses between the sentences of a dubbed line, made as long as the line's place needs them."""

from __future__ import annotations

import itertools
from typing import NamedTuple

import numpy as np

from . import subtitles

SPARE_S = 0.5  # a line that ends this little before its place does is left alone
MOST_S = 1.2  # a pause is made no longer, unless the original has a longer one there
LEAST_S = 0.15  # a closed consonant is shorter
HUSH_S = 0.1  # from here on a quiet stretch does not count as speech
QUIET_DB = 30.0  # below the loud speech
BREATH_DB = 20.0  # the same: what stays below is no speech (breaths: 25 to 30), and the pause goes on
STEP_S = 0.01
FADE_S = 0.02
# Of 325 ends of sentences half were within 6 % of where the letters put them. Two pauses as near as each other: unsure.
NEAR_S, NEAR = 0.4, 0.15
APART_S = 0.5
Starts = list[tuple[float, float]]


class _Pause(NamedTuple):
    start: float
    end: float
    places: list[tuple[float, float]]  # its quiet places, a breath between each two

    @property
    def longest(self) -> tuple[float, float]:
        return max(self.places, key=lambda p: p[1] - p[0])


def _sentences(text: str) -> list[str]:
    return [s for s in subtitles.sentences(text) if any(map(str.isalnum, s))]


def heard(words: subtitles.Words) -> Starts:
    """When the sentences of a line start, from its second one on, each with the pause before it."""
    try:
        words = [(float(a), float(b), str(w).strip()) for a, b, w in words if str(w).strip()]
    except (TypeError, ValueError):
        return []
    counts = [len(s.split()) for s in _sentences(" ".join(w for _, _, w in words))]
    firsts = [i for i in itertools.accumulate(counts[:-1]) if i < len(words)]
    return [(words[i][0], max(0.0, words[i][0] - words[i - 1][1])) for i in firsts]


def spread(x: np.ndarray, sr: int, text: str, place_s: float, starts: Starts) -> np.ndarray:
    """``x`` with longer pauses between its sentences: each starts at its time in ``starts`` (from the start of ``x``)
    as far as the line stays within ``place_s``. When ``starts`` are not those of the same number of sentences, all
    pauses grow alike. ``x`` itself when it has little time left or its pauses are not found for sure."""
    spare = place_s - len(x) / sr
    said = _sentences(text)
    if spare <= SPARE_S or len(said) < 2 or len(x) < sr * STEP_S:
        return x
    found = _between(x, sr, [sum(map(str.isalnum, s)) for s in said])
    if found is None:
        return x
    known = len(starts) == len(found)
    out, at, added = [], 0, 0.0
    for k, gap in enumerate(found):
        want = starts[k][0] - gap.end - added if known else (spare - added) / (len(found) - k)
        most = max(MOST_S, starts[k][1] if known else 0.0) - (gap.end - gap.start)
        more = min(want, most, spare - added)
        if more < STEP_S:
            continue
        first, pause, after = _pause(x, sr, *gap.longest, round(more * sr))
        out += [x[at:first], pause]
        at, added = after, added + more
    return np.concatenate([*out, x[at:]]).astype(np.float32) if out else x


def _between(x: np.ndarray, sr: int, letters: list[int]) -> list[_Pause] | None:
    """The pause after every sentence but the last."""
    hushed, ends = 0.0, []
    for p in _quiet(x, sr):
        before = p.start - hushed
        hushed += sum(b - a for a, b in p.places)
        if p.longest[1] - p.longest[0] >= LEAST_S:
            ends.append((before, p.end - hushed, p))  # the speech up to its start and up to its end
    whole = len(x) / sr - hushed
    out: list[_Pause] = []
    at = 0.0
    for k, n in enumerate(letters[:-1]):
        length = (whole - at) * n / sum(letters[k:])
        near = sorted((abs(before - at - length), i) for i, (before, _, _) in enumerate(ends) if before > at)
        if not near or near[0][0] > max(NEAR_S, NEAR * length):
            return None
        if len(near) > 1 and near[1][0] < near[0][0] + APART_S:
            return None
        _, at, pause = ends[near[0][1]]
        out.append(pause)
    return out


def _quiet(x: np.ndarray, sr: int) -> list[_Pause]:
    step = int(sr * STEP_S)
    whole = x[: len(x) // step * step].reshape(-1, step)
    level = 10 * np.log10(np.mean(whole.astype(np.float64) ** 2, axis=1) + 1e-12)
    level -= np.percentile(level, 90)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], level < -QUIET_DB, [0]])))
    out: list[_Pause] = []
    last = 0
    for a, b in edges.reshape(-1, 2).tolist():
        if (b - a) * STEP_S < HUSH_S:
            continue
        place = (a * step / sr, b * step / sr)
        if out and level[last:a].max() < -BREATH_DB:
            out[-1] = _Pause(out[-1].start, place[1], [*out[-1].places, place])
        else:
            out.append(_Pause(*place, [place]))
        last = b
    return out


def _pause(x: np.ndarray, sr: int, a: float, b: float, n: int) -> tuple[int, np.ndarray, int]:
    """(first, sound, after): ``x[first:after]`` is the quietest place of the pause, ``sound`` the same with ``n``
    samples of its own hiss in the middle. A repeated piece would be heard as a tone, digital silence as a hole."""
    fade = int(sr * FADE_S)
    lo, hi = round(a * sr) + 2 * fade, round(b * sr) - 2 * fade
    power = np.cumsum(np.append(0.0, x[lo - fade : hi + fade].astype(np.float64) ** 2))
    cut = lo + int(np.argmin(power[2 * fade :] - power[: -2 * fade]))
    own = x[cut - fade : cut + fade].astype(np.float64)
    size = n + 2 * fade
    shape = np.abs(np.fft.rfft(own * np.hanning(len(own))))
    shape = np.interp(np.linspace(0, 1, size // 2 + 1), np.linspace(0, 1, len(shape)), shape)
    turns = np.exp(2j * np.pi * np.random.default_rng(0).random(len(shape)))
    hiss = np.fft.irfft(shape * turns, size)
    hiss *= np.sqrt(np.mean(own**2) / max(np.mean(hiss**2), 1e-20))
    rise = np.sin(np.linspace(0, np.pi / 2, fade))
    hiss[:fade] = own[:fade] * rise[::-1] + hiss[:fade] * rise
    hiss[-fade:] = own[fade:] * rise + hiss[-fade:] * rise[::-1]
    return cut - fade, hiss, cut + fade
