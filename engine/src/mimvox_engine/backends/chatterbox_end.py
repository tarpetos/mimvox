"""Where Chatterbox's speech ends. After the last word the model seldom stops by itself: in 24% of 550 takes in four
languages it went on with noise or invented words, for up to 3.4 s. The worker loads this file by path."""

import unicodedata

import numpy as np

TOKENS_PER_S = 25
ROOM = TOKENS_PER_S  # tokens made after the last word, to find the pause in
WAIT = TOKENS_PER_S // 2
STEPS_PER_S = 100


class End:
    """Follows the place in the text that the library's alignment check keeps, token by token."""

    def __init__(self, tokens: list[str]) -> None:
        self.last = last_letter(tokens)
        self.count = 0
        self.reached: int | None = None
        self.said: int | None = None
        self.stopped = False

    def over(self, place: int) -> bool:
        """Whether the speech must stop here; ``place`` is the text token the model speaks now."""
        if self.reached is None and place >= self.last:
            self.reached = self.count
        # Reaching the last letter is not enough: a last "for" began 0.18 s after it, behind a short pause.
        waited = self.reached is not None and self.count >= self.reached + WAIT
        if self.said is None and (place > self.last or waited):
            self.said = self.count
        self.count += 1
        self.stopped = self.said is not None and self.count > self.said + ROOM
        return self.stopped


def last_letter(tokens: list[str]) -> int:
    """The index of the last text token that is spoken. Chinese characters come as ``[cj_...]`` tokens."""
    spoken = [i for i, t in enumerate(tokens) if t.startswith("[cj_") or (t[:1] != "[" and any(map(_letter, t)))]
    return spoken[-1] if spoken else max(0, len(tokens) - 3)


def _letter(char: str) -> bool:
    return unicodedata.category(char)[0] in "LMN"


def finish(x: np.ndarray, sr: int, end: End, limit: int) -> tuple[np.ndarray, bool]:
    """``x`` without what follows its last word, and whether the take is good; ``limit`` is the most tokens it had."""
    if end.reached is None:
        return x, False
    if end.said is not None:
        for depth in (35, 28):
            out = cut(x, sr, end.said, depth)
            if out is not None:
                return out, True
    return x, not end.stopped and end.count < limit


def cut(x: np.ndarray, sr: int, said: int, depth: float) -> np.ndarray | None:
    """``x`` up to the first pause after the token ``said``, or None without one; a pause is ``depth`` dB below the
    loudest step."""
    size = sr // STEPS_PER_S
    steps = x[: len(x) // size * size].reshape(-1, size).astype(np.float64)
    level = 10 * np.log10((steps**2).mean(axis=1) + 1e-12)
    quiet = level < max(level.max(initial=-120) - depth, -60)
    run, after = 0, said * STEPS_PER_S // TOKENS_PER_S + 10
    for i, q in enumerate(quiet):
        run = run + 1 if q else 0
        if i >= after and run >= 20:
            out = x[: (i + 1 - run + 14) * size].copy()
            fade = 2 * size
            out[-fade:] *= np.linspace(1, 0, fade, dtype=out.dtype)
            return out
    return None
