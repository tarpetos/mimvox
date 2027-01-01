"""Makes speech again that ends long before its text does. The standalone workers load this file by path, so it needs
NumPy alone."""

import re
import statistics
from collections import deque
from collections.abc import Callable, Hashable
from typing import Any, NamedTuple

import numpy as np

# Of 398 good pieces by five models in two languages the quickest took 0.74 of its voice's usual time a letter. One that
# lost 23 of its 54 words took 0.48.
SHARE = 0.6
USUAL_S = 0.075  # a letter, until the voice has spoken KNOWN pieces
KNOWN, KEPT = 3, 20
FEWEST = 20  # letters: below, the pause after a word or a slow start counts too much
SPARE, MORE = 4.0, 0.1  # new takes at first, and for every piece made: a job must not take much longer than usual
GAP_S = 0.2

_SENTENCE = re.compile(r"(?<=[.!?\u2026])[\"'»”’)\]]*\s+|(?<=[\u3002\uff01\uff1f])")

Say = Callable[[str], tuple[Any, int]]


class Clip(NamedTuple):
    """The recording of the voice: what is said in it, and for how long."""

    text: str
    seconds: float


class Whole:
    def __init__(self) -> None:
        self._known: dict[Hashable, deque[float]] = {}
        self._spare = SPARE

    def speak(
        self, say: Say, text: str, lang: str, voice: Hashable, clip: Clip | None = None, styled: bool = False
    ) -> tuple[Any, int, bool]:
        """What ``say`` makes of ``text``, its sample rate, and whether words may still be missing. ``styled``: read
        faster or slower on purpose."""
        x, sr = say(text)
        self._spare = min(self._spare + MORE, SPARE)
        letters = _letters(text)
        if letters < FEWEST:
            return x, sr, False
        known = self._known.setdefault((voice, lang), deque(maxlen=KEPT))
        usual = statistics.median(known) if len(known) >= KNOWN and not styled else _usual(clip)
        least, took = SHARE * usual * letters, _length(x, sr)
        parts = _sentences(text)
        for pieces in ([text], parts):
            if took >= least or self._spare < 1:
                break
            self._spare -= 1
            other = _joined([say(piece)[0] for piece in pieces], sr) if len(pieces) > 1 else say(text)[0]
            if (longer := _length(other, sr)) > took:
                x, took = other, longer
        if not styled:  # a short one too: a voice may be that fast
            known.append(took / letters)
        return x, sr, took < least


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


def _joined(takes: list[Any], sr: int) -> np.ndarray:
    gap = np.zeros(int(GAP_S * sr), np.float32)
    sounds = [np.asarray(x, np.float32).reshape(-1)[_spoken(x, sr)] for x in takes]
    return np.concatenate([part for x in sounds for part in (gap, x)][1:])
