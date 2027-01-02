"""The check by words, in the cloud only: Whisper gets a piece of speech with its text and tells which words are not in
it. Such a piece is made again. A check that cannot run is left out for the rest of the job and never fails it."""

from __future__ import annotations

import contextlib
import difflib
import logging
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from . import aio, config, marks, speech, worker_kit
from . import audio_util as au
from .backends.whole import joined, sentences
from .registry import Context

log = logging.getLogger("mimvox.words")

# Of 525 good pieces in Ukrainian and English 2 had a word above the limit; the 4 known to lack words all had one.
LIMIT = -1.0
FEWEST = 4  # letters of a word that is judged
WHOLE_TAKES = 2  # then it is read sentence by sentence
SPARE, MORE = 4.0, 0.1  # new takes at first, and for every piece: a job must not take much longer than usual
LONGEST_S = 30.0  # of sound that Whisper hears at once
RATE = 16000
ANSWER_S = 120.0  # with the loading of the model
NO_SPACES = frozenset({"ja", "km", "lo", "my", "th", "yue", "zh"})

_WORD = re.compile(r"[^\W_]+(?:['’ʼ][^\W_]+)*")


class Take(NamedTuple):
    path: Path
    short: bool  # too short for its text, as the model's worker measured it


Say = Callable[[str, Path], Awaitable[Take]]


def plain(text: str) -> str:
    """As Whisper would write it: without marks and word stress."""
    return unicodedata.normalize("NFC", marks.sounds(text, {})).replace("\u0301", "")


def _letters(word: str) -> int:
    return 0 if any(map(str.isdigit, word)) else sum(map(str.isalpha, word))


def left_out(words: list[str], scores: list[float]) -> list[str]:
    return [w for w, score in zip(words, scores, strict=True) if score > LIMIT and _letters(w) >= FEWEST]


def unheard(text: str, heard: str) -> bool:
    """Whether words of ``text`` have nothing like them at their place in ``heard``."""
    said, wrote = ([w.lower().replace("’", "'").replace("ʼ", "'") for w in _WORD.findall(t)] for t in (text, heard))
    for op, a, b, c, d in difflib.SequenceMatcher(None, said, wrote, autojunk=False).get_opcodes():
        lost, there = "".join(said[a:b]), "".join(wrote[c:d])
        if op in {"insert", "equal"} or len(lost) < FEWEST or len(there) >= 0.6 * len(lost):
            continue
        if not there or difflib.SequenceMatcher(None, lost, there, autojunk=False).ratio() <= 0.75:
            return True
    return False


def _for_whisper(path: Path, npy: Path) -> float:
    x, sr = au.read_mono(path)
    x = au.resample(x, sr, RATE)
    np.save(npy, x * np.float32(0.7 / max(float(np.abs(x).max(initial=0.0)), 1e-9)))
    return len(x) / RATE


class Check:
    """Everything runs on the engine's loop, and one job at a time has it."""

    def __init__(self) -> None:
        self._worker: speech.SpeechWorker | None = None
        self._why: str | None = None  # it is left out for the rest of the job
        self._spare = 0.0
        self._asking = 0
        self._told: dict[str, Any] = {}

    def begin(self, ctx: Context) -> None:
        self._worker, self._why, self._spare = None, None, SPARE
        self._told = {"checked": 0, "lacking": 0, "takes": 0, "named": 0, "seconds": 0.0}
        if not worker_kit.gpu_only():
            return
        root = config.data_dir(ctx).root
        self._worker = speech.get(ctx.runtime, root)
        if self._gives_way not in self._worker.client.on_release:
            self._worker.client.on_release.append(self._gives_way)
        if not speech.asr_path(root).is_file():
            self._leave_out("no_model")

    def end(self) -> None:
        if self._worker is not None:
            log.info("check by words: %s", self.told())
        self._worker = None

    def told(self) -> dict[str, Any] | None:
        """In numbers, for the cloud's log; ``left_out``: why pieces of the job were not checked."""
        if self._worker is None:
            return None
        return {**self._told, "seconds": round(self._told["seconds"], 1), "left_out": self._why}

    async def give_way(self) -> None:
        """Other work of the job needs the card's memory."""
        if self._worker is not None and self._why is None:
            self._leave_out("no_room")
            await self._worker.release_gpu()

    async def best(self, say: Say, first: Take, text: str, lang: str) -> Take:
        """``first`` or, in its file, a take with fewer words missing. ``short``: words may be missing all the same."""
        lost = await self._lost(first.path, text, lang)
        if not lost:
            return first
        kept = first
        self._told["lacking"] += 1
        for n, pieces in enumerate([*[[text]] * WHOLE_TAKES, sentences(text)]):
            if (n == WHOLE_TAKES and len(pieces) < 2) or self._spare < 1:
                break
            self._spare -= 1
            self._told["takes"] += 1
            path = first.path.with_name(f"{first.path.stem}_again{n}{first.path.suffix}")
            try:
                other = await _made(say, pieces, path)
                still = await self._lost(other.path, text, lang)
                if still is None:
                    break
                if len(still) < len(lost):
                    await aio.run_io(other.path.replace, first.path)
                    lost, kept = still, Take(first.path, other.short)
            except Exception as exc:
                log.warning("a piece that lacks words could not be made again: %s: %s", type(exc).__name__, exc)
                break
            finally:
                await aio.run_io(_remove, path)
            if not lost:
                return kept
        if await self._heard_without(kept.path, text, lang):
            self._told["named"] += 1
            return Take(kept.path, True)
        return kept

    async def _lost(self, path: Path, text: str, lang: str) -> list[str] | None:
        """The words that were left out; None when that is not known."""
        words = plain(text).split()
        if lang in NO_SPACES or not any(_letters(w) >= FEWEST for w in words):
            return None
        answer = await self._ask("check_words", path, {"words": words, "language": lang})
        if answer is None or answer.get("scores") is None:
            return None
        self._told["checked"] += 1
        self._spare = min(self._spare + MORE, SPARE)
        return left_out(words, answer["scores"])

    async def _heard_without(self, path: Path, text: str, lang: str) -> bool:
        """A second look, by what Whisper writes down without the text: words are named only when both agree."""
        answer = await self._ask("transcribe", path, {"language": lang})
        if answer is None:
            return False
        return unheard(plain(text), " ".join(str(s["text"]) for s in answer.get("segments") or []))

    async def _ask(self, op: str, path: Path, params: dict[str, Any]) -> dict[str, Any] | None:
        worker = self._worker
        if worker is None or self._why is not None:
            return None
        npy, began = path.with_name(f"{path.name}.{op}.npy"), time.monotonic()
        self._asking += 1
        try:
            if await aio.run_io(_for_whisper, path, npy) > LONGEST_S:
                return None
            params = {**params, "audio": npy, "model": speech.ASR_MODEL, "allow_cuda": worker.allow_cuda}
            # Making room would stop the speech model that the job needs.
            return await worker.client.call(op, params, timeout=ANSWER_S, retry=False, makes_room=False)
        except Exception as exc:
            if self._why is None:
                self._leave_out(getattr(exc, "code", None) or type(exc).__name__, exc)
                with contextlib.suppress(Exception):
                    await worker.release_gpu()
            return None
        finally:
            self._asking -= 1
            self._told["seconds"] += time.monotonic() - began
            await aio.run_io(_remove, npy)

    def _gives_way(self) -> None:
        """Whisper's worker was stopped or emptied. While it is asked something, the answer tells why."""
        if self._worker is not None and self._why is None and not self._asking:
            self._leave_out("no_room")

    def _leave_out(self, why: str, exc: Exception | None = None) -> None:
        self._why = why
        log.warning("check by words: left out for the rest of this job: %s%s", why, f" ({exc})" if exc else "")


async def _made(say: Say, pieces: list[str], path: Path) -> Take:
    if len(pieces) == 1:
        return await say(pieces[0], path)
    parts = [path.with_name(f"{path.stem}_{i}{path.suffix}") for i in range(len(pieces))]
    try:
        takes = [await say(piece, part) for piece, part in zip(pieces, parts, strict=True)]
        await aio.run_io(_join, [take.path for take in takes], path)
        return Take(path, any(take.short for take in takes))
    finally:
        for part in parts:
            await aio.run_io(_remove, part)


def _join(parts: list[Path], path: Path) -> None:
    sounds = [au.read_mono(part) for part in parts]
    sr = sounds[0][1]
    au.write_wav(path, joined([x for x, _ in sounds], sr), sr)


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


CHECK = Check()
