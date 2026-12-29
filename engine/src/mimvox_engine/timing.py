"""Where the time of a book went, in numbers only: the cloud's worker writes them to a log others can read."""

import contextlib
import time
from collections.abc import Iterator
from contextvars import ContextVar
from typing import Any


class Timing:
    def __init__(self) -> None:
        self._began = time.monotonic()
        self._first_asked: float | None = None
        self._last_used: float | None = None
        self._model_ready: float | None = None
        self._text_s = 0.0
        self._blocks = 0
        self._again = {why: [0, 0.0] for why in ("quality", "empty", "too_long")}
        self._waiting = self._at_once = self._requests = 0
        self._request_s = self._longest_s = 0.0
        self._conversions = self._converted_at_once = 0
        self._convert_s = 0.0

    @contextlib.contextmanager
    def text(self) -> Iterator[None]:
        t0 = time.monotonic()
        try:
            yield
        finally:
            self._text_s += time.monotonic() - t0

    def asks(self) -> None:
        if self._first_asked is None:
            self._first_asked = time.monotonic()

    def used(self) -> None:
        self._blocks += 1
        self._last_used = time.monotonic()

    @contextlib.contextmanager
    def again(self, why: str) -> Iterator[None]:
        t0 = time.monotonic()
        try:
            yield
        finally:
            self._made_again(why, time.monotonic() - t0)

    def _made_again(self, why: str, seconds: float) -> None:
        self._again[why][0] += 1
        self._again[why][1] += seconds

    def model_ready(self) -> None:
        if self._model_ready is None:
            self._model_ready = time.monotonic()

    @contextlib.contextmanager
    def request(self, at_once: int) -> Iterator[dict[str, Any]]:
        """The caller puts the worker's answer into what this yields. A model never has more than ``at_once``."""
        answer: dict[str, Any] = {}
        t0 = time.monotonic()
        self._waiting += 1
        self._at_once = max(self._at_once, min(self._waiting, at_once))
        try:
            yield answer
        finally:
            self._waiting -= 1
            waited = time.monotonic() - t0
            self._requests += 1
            self._request_s += float(answer.get("gen_s", waited))
            self._longest_s = max(self._longest_s, waited)
            if "again_s" in answer:
                self._requests += 1
                self._made_again("too_long", float(answer["again_s"]))

    def converted(self, seconds: float, at_once: int) -> None:
        self._conversions += 1
        self._convert_s += seconds
        self._converted_at_once = max(self._converted_at_once, at_once)

    def told(self) -> dict[str, Any]:
        now = time.monotonic()
        asked = now if self._first_asked is None else self._first_asked
        used = asked if self._last_used is None else self._last_used
        model = None
        if self._model_ready is not None:
            model = {
                "ready_s": round(self._model_ready - self._began, 1),
                "requests": self._requests,
                "at_once": self._at_once,
                "request_s": round(self._request_s, 1),
                "longest_s": round(self._longest_s, 1),
            }
        return {
            "text_s": round(self._text_s, 1),
            "first_asked_s": round(asked - self._began, 1),
            "making_s": round(used - asked, 1),
            "after_s": round(now - used, 1),
            "blocks": self._blocks,
            "again": {why: {"times": n, "seconds": round(s, 1)} for why, (n, s) in self._again.items()},
            "model": model,
            "conversions": {
                "times": self._conversions,
                "seconds": round(self._convert_s, 1),
                "at_once": self._converted_at_once,
            },
        }


TIMING: ContextVar[Timing] = ContextVar("mimvox_timing", default=Timing())  # noqa: B039
