"""Makes speech again that ends long before its text does. The standalone workers load this file by path, so it needs
NumPy alone."""

import re
import statistics
import threading
from collections import deque
from collections.abc import Callable, Hashable
from typing import Any, NamedTuple

import numpy as np

# Shares of the voice's usual time a letter. Of 398 good pieces by five models the quickest took 0.74; one that lost a
# sentence of three took 0.64, one that lost 23 of its 54 words 0.48.
AGAIN = 0.75  # below, a piece is made once more
LACKS = 0.68  # below, words are missing: it is read sentence by sentence, and named when that does not help
USUAL_S = 0.075  # a letter, until the voice has spoken KNOWN pieces
KNOWN, KEPT = 3, 20
FEWEST = 20  # letters: below, the pause after a word or a slow start counts too much
SPARE, MORE = 4.0, 0.1  # new takes at first, and for every piece made: a job must not take much longer than usual
GAP_S = 0.2

_SENTENCE = re.compile(r"(?<=[.!?\u2026])[\"'»”’)\]]*\s+|(?<=[\u3002\uff01\uff1f])")
_CLAUSE = re.compile(r"(?<=[,;:])[\"'»”’)\]]*\s+|(?<=\s[\u2013\u2014])\s+|(?<=[\u060c\u061b\uff0c\uff1b\u3001])")

Say = Callable[[str], tuple[Any, int]]


class Clip(NamedTuple):
    """The recording of the voice: what is said in it, and for how long."""

    text: str
    seconds: float


class Whole:
    def __init__(self) -> None:
        self._known: dict[Hashable, deque[float]] = {}
        self._spare = SPARE
        self._lock = threading.Lock()  # a server speaks several pieces at once

    def speak(
        self, say: Say, text: str, lang: str, voice: Hashable, clip: Clip | None = None, styled: bool = False
    ) -> tuple[Any, int, bool]:
        """What ``say`` makes of ``text``, its sample rate, and whether words may still be missing. ``styled``: read
        faster or slower on purpose."""
        x, sr = say(text)
        letters = _letters(text)
        with self._lock:
            self._spare = min(self._spare + MORE, SPARE)
            if letters < FEWEST:
                return x, sr, False
            known = self._known.setdefault((voice, lang), deque(maxlen=KEPT))
            pace = statistics.median(known) if len(known) >= KNOWN and not styled else _usual(clip)
        usual, took = pace * letters, _length(x, sr)
        for pieces, share in (([text], AGAIN), (_sentences(text), LACKS)):
            if took >= share * usual or not self._may_make_another():
                break
            other = joined([say(piece)[0] for piece in pieces], sr) if len(pieces) > 1 else say(text)[0]
            if (longer := _length(other, sr)) > took:
                x, took = other, longer
        if not styled:  # a short one too: a voice may be that fast
            with self._lock:
                known.append(took / letters)
        return x, sr, took < LACKS * usual

    def _may_make_another(self) -> bool:
        with self._lock:
            if self._spare < 1:
                return False
            self._spare -= 1
            return True


def _letters(text: str) -> int:
    """A Chinese sign or a Korean syllable counts as two: it takes as long to say."""
    return sum(1 + ("\u3400" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7a3") for c in text if c.isalnum())


def _usual(clip: Clip | None) -> float:
    letters = _letters(clip.text) if clip else 0
    return min(USUAL_S, clip.seconds / letters) if clip and letters >= FEWEST else USUAL_S


def _spoken(x: Any, sr: int) -> slice:
    """``x`` from its first sound to its last."""
    x, step = np.asarray(x, np.float32).reshape(-1), max(sr // 100, 1)
    level = np.sqrt((x[: len(x) // step * step].reshape(-1, step) ** 2).mean(1))
    at = np.flatnonzero(level > max(0.01 * level.max(initial=0.0), 1e-4))
    return slice(int(at[0]) * step, (int(at[-1]) + 1) * step) if len(at) else slice(0, 0)


def _length(x: Any, sr: int) -> float:
    part = _spoken(x, sr)
    return (part.stop - part.start) / sr


def _sentences(text: str) -> list[str]:
    out, at = [], 0
    for end in [*(m.end() for m in _SENTENCE.finditer(text)), len(text)]:
        if _letters(text[at:end]) >= FEWEST and _letters(text[end:]) not in range(1, FEWEST):
            out.append(text[at:end].strip())
            at = end
    return out or [text]


def parts_within(text: str, seconds: float, clip: Clip) -> list[str]:
    """``text`` cut after sentences, else after clauses, so that the voice of ``clip`` needs at most ``seconds`` for
    each part. A longer clause stays whole."""
    pace, total = max(USUAL_S, clip.seconds / max(_letters(clip.text), FEWEST)), _letters(text)
    if total * pace <= seconds:
        return [text]
    for cuts in (_SENTENCE, _CLAUSE):
        before = {m.end(): _letters(text[: m.end()]) for m in cuts.finditer(text)}
        if fit := [end for end, letters in before.items() if FEWEST <= letters <= total - FEWEST]:
            at = min(fit, key=lambda end: abs(before[end] - total / 2))
            return [part for half in (text[:at], text[at:]) for part in parts_within(half.strip(), seconds, clip)]
    return [text]


def joined(takes: list[Any], sr: int, gap_s: float = GAP_S) -> np.ndarray:
    gap = np.zeros(int(gap_s * sr), np.float32)
    sounds = [np.asarray(x, np.float32).reshape(-1)[_spoken(x, sr)] for x in takes]
    return np.concatenate([part for x in sounds for part in (gap, x)][1:])
