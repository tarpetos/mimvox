"""How fast each computer makes a book. Together they are as fast as the book gets ready."""

from __future__ import annotations

import statistics
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from typing import Any

HERE = "here"
FIXED_CHARS = 60  # the part of the work that does not grow with the text, in characters
PARTS = 20  # the parts of the book that a speed is of
START_PARTS = 20  # as many parts what a computer can do counts for once the computers change
FIRST_PARTS = 5  # ... or little is known yet
MEAN_PARTS = 40  # of the book, that a usual part is of
OWN_PARTS = 5  # of a computer that tell what it can do
BREAK_S = 5.0  # a computer that is back within this time was never away

Rows = dict[str, tuple[float, float]]


class Speeds:
    """Speech in seconds for a second. What a computer can do is measured at its work and kept while others come and go;
    what it adds is what it made in the time that passed, its waits with it."""

    def __init__(self, kept: Mapping[str, Any] | None, of: str, now: Callable[[], float]) -> None:
        kept = kept if kept and kept.get("of") == of else {}
        self.of, self._now = of, now
        self.needs: dict[str, float] = dict(kept.get("needs") or {})  # seconds of work for a character
        self._own: dict[str, deque[float]] = {}
        # Seconds this computer needs to give a character the sound of the voice, and who does that itself.
        self.converts: float = kept.get("converts") or 0.0
        self.done_there: set[str] = set(kept.get("done_there") or ())
        self._converted: deque[tuple[float, int]] = deque(maxlen=2 * OWN_PARTS)
        self._convert_s = 0.0
        self._parts: deque[tuple[float, int]] = deque(maxlen=MEAN_PARTS)  # seconds and characters
        seconds, chars = kept.get("part") or (10.0, 150.0)
        self._part: tuple[float, float] = seconds, chars
        self.there: frozenset[str] = frozenset()
        self._host_speaks = True
        self._rows: Rows = {}  # the seconds of speech each made lately, and in what time
        self._ready: dict[str, float] = {}  # seconds of speech made that are not in the book yet
        self._before: tuple[frozenset[str], Rows, float] | None = None

    def there_are(self, lanes: Iterable[str], needs: Mapping[str, float], host_speaks: bool = True) -> bool:
        """The computers that can work on the book now, beside this one; whether others than before. ``needs``: of those
        that have nothing in the book yet."""
        there, now = frozenset((*lanes, HERE)), self._now()
        if there == self.there:
            return False
        self.needs = {**needs, **self.needs}
        before = (self.there, self._rows, now)
        back = self._before
        self.there, self._host_speaks = there, host_speaks
        if back is not None and back[0] == there and now - back[2] < BREAK_S:
            self._rows, self._before = back[1], None
        else:
            self._rows, self._before = self._expected(START_PARTS), before
        return True

    def _speech(self, chars: int) -> float:
        """The seconds of a part, by those in the book: its pause counts whatever its length."""
        seconds, sizes = [s for s, _ in self._parts], [c for _, c in self._parts]
        if len(set(sizes)) < 2:
            return self._part[0] * chars / self._part[1]
        line = statistics.linear_regression(sizes, seconds)
        return max(0.0, line.slope * chars + line.intercept)

    def _expected(self, parts: int) -> Rows:
        """What each adds by what it can do: this computer speaks only while it has nothing to convert."""
        speech_s, chars = self._part
        converts = self.converts * chars / speech_s
        rates = {i: speech_s / (self.needs[i] * (chars + FIXED_CHARS)) for i in self.there if i in self.needs}
        here = rates.pop(HERE, None)
        busy = sum(rate * converts for i, rate in rates.items() if i not in self.done_there)
        rates = {i: rate / max(1.0, busy) for i, rate in rates.items()}
        if here is not None:
            alone = 1 / (1 / here + converts)
            rates[HERE] = max(0.0, 1.0 - busy) * alone if self._host_speaks or not rates else 0.0
        total = sum(rates.values())
        if total <= 0:
            return {}
        time = parts * speech_s / total
        return {i: (rate * time, time) for i, rate in rates.items()}

    def used(
        self,
        lane: str,
        speech_s: float,
        chars: int,
        dt: float | None,
        work_s: float | None,
        convert_s: float,
        converted: bool = False,
        waiting: Iterable[tuple[str, int]] = (),
    ) -> None:
        """A part made by ``lane`` in ``work_s`` is in the book, ``dt`` after the one before; None: that time says
        nothing. ``convert_s``: what this computer spent on the sound of the voice since. ``converted``: ``lane`` did
        that. ``waiting``: who made the parts that are ready, and their characters."""
        if speech_s <= 0:
            return
        self._parts.append((speech_s, chars))
        n = len(self._parts)
        self._part = sum(s for s, _ in self._parts) / n, sum(c for _, c in self._parts) / n
        (self.done_there.add if converted else self.done_there.discard)(lane)
        self._convert_s += convert_s
        if not converted:
            self._converted.append((self._convert_s, max(1, chars)))
            self._convert_s = 0.0
            self.converts = sum(c for c, _ in self._converted) / sum(n for _, n in self._converted)
        if work_s:
            own = self._own.setdefault(lane, deque(maxlen=OWN_PARTS))
            own.append(work_s / (chars + FIXED_CHARS))
            self.needs[lane] = sorted(own)[len(own) // 2]
        before, self._ready = self._ready, {}
        for who, size in waiting:
            self._ready[who] = self._ready.get(who, 0.0) + self._speech(size)
        if lane not in self.there:  # what it left behind says nothing about the others
            return
        if dt is not None:
            made = {i: self._ready.get(i, 0.0) - before.get(i, 0.0) for i in self._rows}
            if lane in made:
                made[lane] += self._speech(chars)
            keep = 1 - 1 / PARTS
            self._rows = {i: (speech * keep + made[i], time * keep + dt) for i, (speech, time) in self._rows.items()}
        if lane not in self._rows:
            self._rows[lane] = self._expected(FIRST_PARTS).get(lane, (0.0, 0.0))

    def adds(self, lane: str) -> float | None:
        speech, time = self._rows.get(lane, (0.0, 0.0))
        return speech / time if speech > 0 and time > 0 else None

    def total(self) -> float | None:
        return sum(filter(None, map(self.adds, self.there))) or None

    def kept(self, waiting: Iterable[tuple[str, int]] = ()) -> dict[str, Any]:
        """What the state of the book holds. ``waiting``: as for ``used``."""
        ready = list(waiting)
        return {
            "of": self.of,
            "needs": dict(self.needs),
            "part": list(self._part),
            "converts": self.converts,
            "done_there": sorted(self.done_there),
            "total": self.total(),
            "ready_s": round(sum(self._speech(chars) for _, chars in ready), 2),
            "convert_s": round(sum(n for lane, n in ready if lane not in self.done_there) * self.converts, 2),
        }
