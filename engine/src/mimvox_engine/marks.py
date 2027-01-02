"""Speech marks: ``[laugh]`` is a sound at its place, ``[whisper]`` or ``[slow]`` acts to the end of its sentence, and
``[pause]`` / ``[pause 5s]`` inserts silence."""

from __future__ import annotations

import re
from dataclasses import dataclass

SOUNDS = ("laugh", "sigh", "oh", "ah", "hmm")
STYLES = ("whisper", "shout", "sad", "happy", "angry")
SPEEDS = ("slow", "fast")
ALL = SOUNDS + STYLES + SPEEDS

SPEED = {"slow": 0.75, "fast": 1.3}

PAUSE_DEFAULT_S = 2.0
PAUSE_DEFAULT_MS = 2000
PAUSE_MIN_MS = 100
PAUSE_MAX_MS = 30_000

_MARK = re.compile(r"\[(" + "|".join(ALL) + r")\]", re.IGNORECASE)
_PAUSE = re.compile(r"\[pause(?:\s+(\d+(?:[.,]\d+)?)\s*s)?\]", re.IGNORECASE)
_ANY_MARK = re.compile(r"\[(?:(" + "|".join(ALL) + r")|pause(?:\s+(\d+(?:[.,]\d+)?)\s*s)?)\]", re.IGNORECASE)
_WORD = re.compile(r"\w")


def pause_ms(seconds: str | float | None) -> int:
    """Duration in milliseconds for a pause mark, clamped to ``[PAUSE_MIN_MS, PAUSE_MAX_MS]``."""
    if seconds is None:
        val = PAUSE_DEFAULT_S
    elif isinstance(seconds, str):
        val = float(seconds.replace(",", "."))
    else:
        val = float(seconds)
    return max(PAUSE_MIN_MS, min(PAUSE_MAX_MS, round(val * 1000.0)))


def format_pause(seconds: str | None) -> str:
    return "[pause]" if seconds is None else f"[pause {seconds.replace(',', '.')}s]"


def leading_pause(text: str) -> int | None:
    """Summed pause duration in ms of any pause marks before the first spoken word or sound mark, else None."""
    total = 0
    found_any = False
    at = 0
    for m in _ANY_MARK.finditer(text):
        if _WORD.search(text[at : m.start()]):
            break
        at = m.end()
        name = m.group(1)
        if name is None:
            total = min(PAUSE_MAX_MS, total + pause_ms(m.group(2)))
            found_any = True
        elif name.lower() in SOUNDS:
            break
    return total if found_any else None


def is_pause_only(text: str) -> int | None:
    """Summed pause duration in ms if ``text`` holds only pause marks and whitespace, else None."""
    stripped = text.strip()
    if not stripped:
        return None
    pos = 0
    total = 0
    found_any = False
    for m in _PAUSE.finditer(stripped):
        if stripped[pos : m.start()].strip():
            return None
        total += pause_ms(m.group(1))
        pos = m.end()
        found_any = True
    if not found_any or stripped[pos:].strip():
        return None
    return min(PAUSE_MAX_MS, total)


def strip_pauses(text: str) -> str:
    return _tidy(_PAUSE.sub(" ", text)).strip() if _PAUSE.search(text) else text


def found(text: str) -> list[str]:
    """The marks in ``text``, each once, in the order of the list."""
    seen = {m.group(1).lower() for m in _MARK.finditer(text)}
    return [m for m in ALL if m in seen]


def dropped(text: str, supported: frozenset[str]) -> list[str]:
    return [m for m in found(text) if m not in supported]


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.;:!?…])", r"\1", text)
    return re.sub(r"^[ \t]+|[ \t]+$", "", text, flags=re.MULTILINE)


def keep(text: str, supported: frozenset[str]) -> str:
    """``text`` without the marks a model does not use; the others written in lower case. Pause marks always stay."""

    def one(m: re.Match[str]) -> str:
        name = m.group(1)
        if name is None:
            return format_pause(m.group(2))
        low = name.lower()
        return f"[{low}]" if low in supported else " "

    return _tidy(_ANY_MARK.sub(one, text)) if _ANY_MARK.search(text) else text


def sounds(text: str, tags: dict[str, str]) -> str:
    """Sound marks as a model's own tags, or gone when ``tags`` has none for them; style, speed and pause marks gone."""

    def one(m: re.Match[str]) -> str:
        name = m.group(1)
        if name is None:
            return " "
        tag = tags.get(name.lower())
        return f"[{tag}]" if tag else " "

    return _tidy(_ANY_MARK.sub(one, text)).strip() if _ANY_MARK.search(text) else text


@dataclass(frozen=True)
class Run:
    text: str
    style: str | None = None
    speed: str | None = None
    pause_ms: int | None = None


def runs(sentence: str) -> list[Run]:
    """``sentence`` cut at its style, speed and pause marks; each run carries the last style and speed before it and
    any explicit pause right after it. A run with nothing to say (only punctuation) joins the run before it."""
    if not _ANY_MARK.search(sentence):
        return [Run(sentence.strip())] if sentence.strip() else []
    out: list[Run] = []
    style = speed = None
    at = 0

    def add(text: str) -> None:
        text = text.strip()
        if not text:
            return
        if not _WORD.search(text):
            if out and out[-1].text:
                prev = out[-1]
                out[-1] = Run(f"{prev.text}{text}", prev.style, prev.speed, prev.pause_ms)
            return
        if out and out[-1].pause_ms is None and (out[-1].style, out[-1].speed) == (style, speed):
            out[-1] = Run(f"{out[-1].text} {text}", style, speed)
        else:
            out.append(Run(text, style, speed))

    for m in _ANY_MARK.finditer(sentence):
        name = m.group(1)
        if name is None:
            add(sentence[at : m.start()])
            at = m.end()
            ms = pause_ms(m.group(2))
            if out:
                prev = out[-1]
                total = min(PAUSE_MAX_MS, (prev.pause_ms or 0) + ms)
                out[-1] = Run(prev.text, prev.style, prev.speed, total)
            else:
                out.append(Run("", None, None, ms))
            continue
        low = name.lower()
        if low in SOUNDS:
            continue
        add(sentence[at : m.start()])
        at = m.end()
        if low in STYLES:
            style = low
        else:
            speed = low
    add(sentence[at:])
    return [Run(_tidy(r.text), r.style, r.speed, r.pause_ms) for r in out]


def speed_factor(speed: str | None) -> float:
    """Multiplies the speech's duration factor (1 / speed)."""
    return 1.0 / SPEED[speed] if speed else 1.0
