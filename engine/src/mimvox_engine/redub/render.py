"""Redub rendering: ``convert`` (RVC over the original audio) and ``respeak`` (TTS per transcript segment).

Runs on the engine loop with the numpy and ffmpeg work on the IO pool; cancel by canceling the awaiting task."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from .. import aio, backends, marks, media, normox, pathcheck, rvc, tts, watermark, zsvc
from .. import audio_util as au
from ..backends import SynthParams, even, names
from ..i18n import t
from ..lanes import LANES
from ..registry import EngineError
from . import pauses

log = logging.getLogger("mimvox.redub.render")

SR = au.OUT_SR
CHUNK_MIN_S, CHUNK_MAX_S = 15.0, 30.0
MIN_TAIL_S = 2.0
SILENT_PEAK = 1e-4
SKIP_S, SKIP_PAD_S = 2.0, 0.25
GAP_S = 0.12
MIN_AVAIL_S = 0.25
CLIP_GAP_S = 0.05
FIT_TOL_S = 0.02
FIT_FLOOR = 0.85  # measured: faster than this OmniVoice drops weak consonants and short words
FACTOR_MAX = 1.25
FACTOR_LO, FACTOR_HI = 0.65, 1.4
NATURAL_PAUSE_S = 0.5
TIMINGS = ("keep", "natural")
MAX_STRETCH = 1.15
EARLY_S = 1.0  # a line that ends less before its place does is not slowed
INITIAL_SEC_PER_CHAR = 0.068
LINE_TOKENS = 1_000_000  # a line is cut only at its style and speed marks
PRIOR_CHARS = 40
LATE_S = 0.25  # a line made ahead that would run this much too long is made again


Progress = Callable[..., None]


def _fade(x: np.ndarray, ms: float = 5.0) -> np.ndarray:
    n = min(int(SR * ms / 1000.0), len(x) // 2)
    if n > 1:
        x = x.copy()
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        x[:n] *= ramp
        x[-n:] *= ramp[::-1]
    return x


def _fit_length(x: np.ndarray, n: int) -> np.ndarray:
    if len(x) >= n:
        return x[:n]
    return np.concatenate([x, np.zeros(n - len(x), dtype=np.float32)])


def split_chunks(x: np.ndarray, sr: int) -> list[tuple[int, int]]:
    n = len(x)
    if n <= int(CHUNK_MAX_S * sr):
        return [(0, n)]
    frame = int(0.02 * sr)
    energy = np.convolve(np.add.reduceat(x.astype(np.float64) ** 2, np.arange(0, n, frame)), np.ones(3) / 3, "same")
    cuts = [0]
    while n - cuts[-1] > int(CHUNK_MAX_S * sr):
        lo = (cuts[-1] + int(CHUNK_MIN_S * sr)) // frame
        hi = (cuts[-1] + int(CHUNK_MAX_S * sr)) // frame
        cuts.append(int((lo + int(np.argmin(energy[lo:hi]))) * frame + frame // 2))
    if len(cuts) > 1 and n - cuts[-1] < int(MIN_TAIL_S * sr):
        cuts.pop()
    cuts.append(n)
    return list(itertools.pairwise(cuts))


def sound_chunks(x: np.ndarray, sr: int) -> list[tuple[int, int]]:
    """:func:`split_chunks` of the sound between silences of ``SKIP_S`` and longer; empty when all of it is silent."""
    frame, pad = int(0.02 * sr), int(SKIP_PAD_S * sr)
    loud = np.flatnonzero(np.maximum.reduceat(np.abs(x), np.arange(0, len(x), frame)) >= SILENT_PEAK)
    out = []
    for run in np.split(loud, np.flatnonzero(np.diff(loud) * frame > SKIP_S * sr) + 1) if len(loud) else []:
        a, b = max(0, int(run[0]) * frame - pad), min(len(x), (int(run[-1]) + 1) * frame + pad)
        out += [(a + c, a + d) for c, d in split_chunks(x[a:b], sr)]
    return out


def _write_clip(path: Path, x: np.ndarray, sr: int) -> Path:
    au.write_wav(path, x, sr)
    return path


def _read_converted(src: Path, dst: Path, n_in: int, sr_in: int) -> np.ndarray:
    try:
        y, ysr = au.read_mono(dst)
    finally:
        for p in (src, dst):
            with contextlib.suppress(OSError):
                p.unlink()
    y = au.resample(y, ysr, SR)
    return _fit_length(y, round(n_in * SR / sr_in))


async def _rvc_clip(
    worker: rvc.RvcWorker,
    x: np.ndarray,
    sr: int,
    workdir: Path,
    tag: str,
    pth: str | Path,
    idx: str | Path,
    index_rate: float,
    timeout: float = 180.0,
    pitch: int = 0,
    text: str | None = None,
) -> np.ndarray:
    return await _converted(
        lambda src, dst: worker.convert(src, dst, pth, idx, index_rate, timeout=timeout, pitch=pitch),
        x,
        sr,
        workdir,
        tag,
        text,
    )


async def _zs_clip(
    zs: zsvc.Bound, x: np.ndarray, sr: int, workdir: Path, tag: str, text: str | None = None
) -> np.ndarray:
    return await _converted(zs.convert, x, sr, workdir, tag, text)


async def _converted(
    convert: Callable[[Path, Path], Awaitable[Any]],
    x: np.ndarray,
    sr: int,
    workdir: Path,
    tag: str,
    text: str | None = None,
) -> np.ndarray:
    """With the ``text`` it says, the clip gets the loudness all speech has."""
    src = await aio.run_io(_write_clip, workdir / f"{tag}_in.wav", x, sr)
    dst = workdir / f"{tag}_out.wav"
    try:
        await convert(src, dst)
        if text is not None:
            await tts.one_loudness(dst, text)
        await watermark.mark(dst)
    except BaseException:
        for p in (src, dst):
            with contextlib.suppress(OSError):
                p.unlink()
        raise
    return await aio.run_io(_read_converted, src, dst, len(x), sr)


ClipConverter = Callable[[np.ndarray, Path, str, float], Awaitable[np.ndarray]]


def trained_converter(worker: rvc.RvcWorker, pth: str | Path, idx: str | Path, index_rate: float) -> ClipConverter:
    return lambda x, workdir, tag, timeout: _rvc_clip(worker, x, SR, workdir, tag, pth, idx, index_rate, timeout)


def zero_shot_converter(zs: zsvc.Bound) -> ClipConverter:
    async def run(x: np.ndarray, workdir: Path, tag: str, timeout: float) -> np.ndarray:
        y = await _converted(lambda src, dst: zs.convert(src, dst, timeout), x, SR, workdir, tag)
        return _as_loud_as(x, y)

    return run


def _as_loud_as(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """The converter gives a clip the loudness of the voice's sample."""
    rms, peak = float(np.sqrt(np.mean(y**2))), float(np.max(np.abs(y)))
    if rms < 1e-6:
        return y
    return y * min(float(np.sqrt(np.mean(x**2))) / rms, 0.99 / peak)


async def convert(
    source: np.ndarray,
    workdir: Path,
    clip: ClipConverter,
    progress: Progress,
    chunks: list[tuple[int, int]] | None = None,
) -> np.ndarray:
    """What none of ``chunks`` covers is silent in the result; without them the whole ``source`` is converted."""
    if chunks is None:
        chunks = await aio.run_io(split_chunks, source, SR)
    total = sum(b - a for a, b in chunks)
    out = np.zeros(len(source), dtype=np.float32)
    done = 0
    for i, (a, b) in enumerate(chunks):
        piece = source[a:b]
        if float(np.max(np.abs(piece))) >= SILENT_PEAK:
            t0 = time.time()
            conv = await clip(piece, workdir, f"c{i}", max(180.0, 12.0 * (b - a) / SR))
            log.info("chunk %d/%d: %.1fs of audio in %.1fs", i + 1, len(chunks), (b - a) / SR, time.time() - t0)
            out[a:b] = _fade(conv) if len(chunks) > 1 else conv
        else:
            out[a:b] = piece
        done += b - a
        progress("convert", 5 + 90.0 * done / total, segment=i, segments=len(chunks))
    return out


def _trim_clip(y: np.ndarray, sr: int) -> np.ndarray:
    import librosa

    if len(y) == 0 or float(np.max(np.abs(y))) < 1e-4:
        return y
    _, (a, b) = librosa.effects.trim(y, top_db=40, frame_length=512, hop_length=128)
    return y[max(a - int(0.02 * sr), 0) : min(b + int(0.06 * sr), len(y))]


def _load_trimmed(path: str | Path) -> tuple[np.ndarray, int]:
    y, sr = au.read_mono(path)
    with contextlib.suppress(OSError):
        Path(path).unlink()
    return _trim_clip(y.astype(np.float32, copy=False), sr), sr


def _join(clips: list[tuple[np.ndarray, int]], pauses_s: Sequence[float | None] = ()) -> tuple[np.ndarray, int]:
    """The pieces of one line (cut at its marks) as one clip, with a short gap or explicit pause between them."""
    sr = clips[0][1]
    out: list[np.ndarray] = []
    for i, (x, r) in enumerate(clips):
        out.append(au.resample(x, r, sr))
        pause = pauses_s[i] if i < len(pauses_s) else None
        if pause is not None:
            out.append(np.zeros(int(pause * sr), np.float32))
        elif i + 1 < len(clips):
            out.append(np.zeros(int(GAP_S * sr), np.float32))
    return np.concatenate(out), sr


def segment_factor(est: float, own: float, room: float, user_factor: float) -> float:
    """``est``: the clip's estimated natural length; ``own``: the original segment's length; ``room``: the time the
    clip may take (its slot and the silence after it); ``user_factor``: ``1 / speed``."""
    if est <= 0:
        return natural_factor(user_factor)
    at_pace = est * user_factor
    aim = min(own, room)
    if at_pace <= aim:
        factor = user_factor * min(FACTOR_MAX, aim / at_pace)
    elif at_pace <= room:
        factor = user_factor
    else:
        factor = max(room / est, min(FIT_FLOOR, user_factor))
    factor = min(FACTOR_HI, max(FACTOR_LO, factor))
    return 1.0 if abs(factor - 1.0) < 0.04 else factor


def natural_factor(user_factor: float) -> float:
    factor = min(FACTOR_HI, max(FACTOR_LO, user_factor))
    return 1.0 if abs(factor - 1.0) < 0.04 else factor


def stretch_rate(dur: float, room: float) -> float:
    if dur <= room + FIT_TOL_S:
        return 1.0
    return min(dur / room, MAX_STRETCH)


def slow_rate(dur: float, factor: float, place: float, user_factor: float) -> float:
    """For a clip that still ends long before its place does. Its ``factor`` may have been FACTOR_MAX already: that was
    for a guessed length, and a voice model does not always keep to it."""
    if place - dur <= EARLY_S:
        return 1.0
    most = min(MAX_STRETCH, FACTOR_HI * min(1.0, user_factor) / factor)
    return min(1.0, max(dur / place, 1 / most))


class _Rate:
    def __init__(self) -> None:
        self.seconds = INITIAL_SEC_PER_CHAR * PRIOR_CHARS
        self.chars = float(PRIOR_CHARS)

    def update(self, natural_s: float, chars: int) -> None:
        if chars >= 8 and natural_s > 0:
            self.seconds += natural_s
            self.chars += chars

    @property
    def per_char(self) -> float:
        return self.seconds / self.chars


class _Spot(NamedTuple):
    pos: float
    own: float  # the original segment's length
    room: float
    factor: float


class _Line(NamedTuple):
    clip: np.ndarray
    sr: int
    took: float
    unsaid: bool  # words may be missing
    marked: bool  # a mark says how it is spoken


class _Asked(NamedTuple):
    task: asyncio.Task[_Line | None]
    factor: float
    early: bool  # before the end of the previous line was known


class _Track:
    """Only the consumer task mixes into it, one clip at a time."""

    def __init__(self, total_s: float) -> None:
        self.data = np.zeros(int(total_s * SR) + 1, dtype=np.float32)
        self.end = 0

    def mix(self, pos: int, y: np.ndarray) -> None:
        end = pos + len(y)
        self.end = max(self.end, end)
        if end > len(self.data):
            self.data = np.concatenate([self.data, np.zeros(end - len(self.data) + SR, dtype=np.float32)])
        self.data[pos:end] += y


async def respeak(
    segments: list[dict[str, Any]],
    total_s: float,
    ref: str | Path,
    temperature: float,
    quality: str,
    worker: rvc.RvcWorker | None,
    pth: str | Path,
    idx: str | Path,
    index_rate: float,
    workdir: Path,
    progress: Progress,
    speed: float = 1.0,
    lang: str = "en",
    ref_text: str | None = None,
    pitch: int = 0,
    zs: zsvc.Bound | None = None,
    timing: str = "keep",
    backend: backends.TtsBackend | None = None,
    with_normox: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Speech is never cut and two clips never overlap: a clip that does not fit pushes the following ones later, and
    the track grows past ``total_s`` when it must. ``stats["lines"]``: each clip's (start, end, text) as placed;
    ``stats["unsaid"]``: the texts whose clips may lack words."""
    backend = backend or backends.for_language(lang)
    if backend is None:
        raise EngineError(
            "bad_request",
            backends.advice(lang) or t("redub.no_model_for_language", language=names.name(lang)),
            f"no voice model speaks {lang!r}",
        )
    if timing not in TIMINGS:
        raise EngineError("bad_request", f"'timing' must be one of {', '.join(TIMINGS)}")
    keep = timing == "keep"
    n = len(segments)
    track = _Track(total_s)
    todo: asyncio.Queue[tuple[int, int, np.ndarray, int, str | None] | None] = asyncio.Queue(maxsize=2)
    stats: dict[str, Any] = {"stretched": 0, "overrun": 0, "pushed": 0, "unsaid": []}
    max_push = [0.0]
    placed: list[tuple[float, float, str]] = []
    rate = _Rate()
    user_factor = tts.duration_factor_for(speed)
    no_stretch = [False]
    said: list[str] = []  # the lines as they are spoken

    async def read_to(i: int) -> None:
        while len(said) <= i:
            said.append(await normox.say(segments[len(said)]["text"], lang, with_normox))

    def spot(i: int, last_end: float | None) -> _Spot:
        start, end = float(segments[i]["start"]), float(segments[i]["end"])
        own = max(end - start, 0.4)
        if last_end is None:
            pos_s = start
        elif keep:
            pos_s = max(start, last_end + CLIP_GAP_S)
        else:
            pause = min(max(start - float(segments[i - 1]["end"]), CLIP_GAP_S), NATURAL_PAUSE_S)
            pos_s = max(start, last_end + pause)
        if not keep:
            return _Spot(pos_s, own, float("inf"), natural_factor(user_factor))
        next_start = float(segments[i + 1]["start"]) if i + 1 < n else max(total_s, end)
        room = max(next_start - GAP_S - pos_s, MIN_AVAIL_S)
        return _Spot(pos_s, own, room, segment_factor(rate.per_char * len(said[i]), own, room, user_factor))

    async def speak(i: int, factor: float, early: bool) -> _Line | None:
        t0 = time.time()
        parts = tts.segment_text(said[i], backend.count_tokens, fixed=LINE_TOKENS, supported=backend.marks)
        if not parts:
            log.info("segment %d/%d: nothing to say in %r", i + 1, n, segments[i]["text"])
            return None
        clips = []
        backends.UNSAID.set(unsaid := [])
        for j, part in enumerate(parts):
            path = await LANES.synthesize(
                backend,
                part.text,
                lang,
                ref,
                SynthParams(
                    out_path=workdir / f"s{i}_{j}_tts.wav",
                    temperature=temperature,
                    quality=quality,
                    duration_factor=factor * marks.speed_factor(part.speed),
                    reference_text=ref_text,
                    style=part.style,
                ),
                turn=zs.turn if zs is not None else None,
                urgent=not early,
            )
            clips.append(await aio.run_io(_load_trimmed, path))
            LANES.count(path, len(clips[-1][0]) / float(clips[-1][1]))
        pauses_s = [part.pause / 1000.0 if part.explicit_pause else None for part in parts]
        clip, sr = _join(clips, pauses_s)
        pause_s = sum(p for p in pauses_s if p is not None)
        rate.update(max(0.0, len(clip) / float(sr) - pause_s) / factor, len(said[i]))
        marked = any(part.style or part.speed or part.explicit_pause for part in parts)
        return _Line(clip, sr, time.time() - t0, bool(unsaid), marked)

    asked: dict[int, _Asked] = {}

    def ask(i: int, factor: float, early: bool) -> None:
        asked[i] = _Asked(asyncio.create_task(speak(i, factor, early)), factor, early)

    async def ask_ahead(i: int, last_end: float | None) -> None:
        """Line ``i`` and, with free lanes, the next ones, each where the lines before it should leave it."""
        width = LANES.width(backend, lang)
        most = width + LANES.deeper(backend)
        free = most - sum(not a.task.done() for a in asked.values())
        for j in range(i, min(i + most + width, n) if width > 1 else i + 1):
            if j > i and j not in asked and free <= 0:
                return
            await read_to(j)
            at = spot(j, last_end)
            if j not in asked:
                ask(j, at.factor, early=j > i)
                free -= 1
            dur = rate.per_char * len(said[j]) * asked[j].factor
            last_end = at.pos + dur / stretch_rate(dur, at.room)

    async def line(i: int, last_end: float | None) -> tuple[_Line, float] | None:
        while True:
            await ask_ahead(i, last_end)
            if not asked[i].task.done():
                await asyncio.wait(
                    [a.task for a in asked.values() if not a.task.done()], return_when=asyncio.FIRST_COMPLETED
                )
                continue
            task, factor, early = asked.pop(i)
            made = task.result()
            if made is None:
                return None
            if keep and early:
                at = spot(i, last_end)
                dur = len(made.clip) / float(made.sr)
                better = segment_factor(dur / factor, at.own, at.room, user_factor)
                if min(dur / MAX_STRETCH - at.room, dur * (1 - better / factor)) > LATE_S:
                    log.info("segment %d/%d: %.1fs do not fit %.1fs, made again", i + 1, n, dur, at.room)
                    ask(i, better, early=False)
                    continue
            return made, factor

    async def produce() -> None:
        last_end = None
        for i, seg in enumerate(segments):
            text = seg["text"]
            await read_to(i)
            start = float(seg["start"])
            pos_s, own, room, _ = spot(i, last_end)
            if pos_s > start + 0.01:
                stats["pushed"] += 1
                max_push[0] = max(max_push[0], pos_s - start)
            made = await line(i, last_end)
            if made is None:
                continue
            (clip, sr, took, unsaid, marked), factor = made
            if unsaid:
                stats["unsaid"].append(text)
            dur = len(clip) / float(sr)
            note = ""
            r = stretch_rate(dur, room)
            if keep and not marked and not unsaid:
                starts = [(at - pos_s, pause) for at, pause in pauses.heard(seg.get("words") or [])]
                longer = await aio.run_io(pauses.spread, clip, sr, said[i], min(own, room), starts)
                if longer is not clip:
                    clip, before = longer, dur
                    dur = len(clip) / float(sr)
                    note = f" pauses +{dur - before:.1f}s"
                r = r if r > 1.0 else slow_rate(dur, factor, min(own, room), user_factor)
            if r != 1.0:
                done = None if no_stretch[0] else await aio.run_io(media.time_stretch, clip, sr, r)
                if done is None:
                    if not no_stretch[0]:
                        log.warning("no ffmpeg time-stretch filter (rubberband / atempo): long clips overrun instead")
                    no_stretch[0] = True
                    note += " not stretched"
                else:
                    clip, how = done
                    dur = len(clip) / float(sr)
                    stats["stretched"] += 1
                    note += f" stretched x{r:.2f} ({how})"
            if not keep:
                note += f" (natural pace, at {pos_s:.1f}s)" if pos_s > start + 0.01 else " (natural pace)"
            elif dur > room + FIT_TOL_S:
                stats["overrun"] += 1
                note += f" (overruns by {dur - room:.2f}s, the next segments move later)"
            elif dur > own + 0.05:
                note += f" (runs {min(dur, room) - own:.1f}s into the following silence)"
            log.info(
                "segment %d/%d: factor %.2f, %.1fs (segment %.1fs, room %.1fs) in %.1fs%s",
                i + 1,
                n,
                factor,
                dur,
                own,
                min(room, 999.0),
                took,
                note,
            )
            last_end = pos_s + dur
            placed.append((pos_s, last_end, text))
            await todo.put((i, round(pos_s * SR), clip, sr, None if marked else said[i]))
        await todo.put(None)

    async def consume() -> None:
        async for i, pos, clip, sr, text in aio.queue_items(todo):
            if zs is not None:
                t0 = time.time()
                y = await _zs_clip(zs, clip, sr, workdir, f"s{i}", text)
                log.info(
                    "segment %d/%d: converted (zero-shot, %d steps) in %.1fs", i + 1, n, zs.steps, time.time() - t0
                )
            elif worker is not None:
                y = await _rvc_clip(worker, clip, sr, workdir, f"s{i}", pth, idx, index_rate, pitch=pitch, text=text)
            else:
                y = await aio.run_io(au.resample, clip, sr, SR)
                if text is not None:
                    y = await aio.run_io(even.even, y, SR, text)
                y = await watermark.mark_clip(y, SR)
            await aio.run_io(track.mix, pos, _fade(y))
            progress("speak", 5 + 90.0 * (i + 1) / n, segment=i, segments=n)

    converts = zs is not None or worker is not None
    try:
        if converts:
            LANES.behind.add(todo.full)
        with normox.job():
            await aio.gather_or_cancel(produce(), consume())
    finally:
        LANES.behind.discard(todo.full)
        for a in asked.values():
            a.task.cancel()
        await asyncio.gather(*(a.task for a in asked.values()), return_exceptions=True)
    out = track.data[: max(int(total_s * SR), track.end)]
    stats["drift_s"] = round(max(len(out) / float(SR) - total_s, 0.0), 2)
    stats["timing"] = timing
    stats["max_push_s"] = round(max_push[0], 2)
    stats["lines"] = placed
    return out, stats


def cleanup(workdir: str | Path) -> None:
    pathcheck.remove_tree(workdir, ignore_errors=True)
