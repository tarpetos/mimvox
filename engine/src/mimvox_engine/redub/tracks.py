"""Edit's Studio: a recording as a project of tracks (one for each speaker, music, effects), and the mix of what
is left of them after the user's changes."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import re
import shutil
import threading
import time
import uuid
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import soundfile as sf

from .. import aio, components, config, dubmix, licensing, media, pathcheck, paths, results, speaker_tracks, speech
from .. import audio_util as au
from ..i18n import t
from ..registry import Context, EngineError, method
from . import render, transcribe, video
from .handlers import _check_card, _path, _reg_job, _voice, ranges

log = logging.getLogger("mimvox.redub.tracks")

SR = 48000  # Bandit v2's rate
STEMS = ("speech", "music", "effects")
KEEP = 5
PEAKS_PER_S = 50
FADE_S = 0.005  # a cut in the middle of a sound clicks without it
STEP = 60 * SR
MAX_CLIPS = 5000
CONTEXT_S = 1.0  # the converters lose up to 40 ms at the ends of what they are given

_adding = threading.Lock()


class Clip(NamedTuple):
    file: Path
    start: int
    offset: int
    length: int


def installed(data: config.DataDir) -> bool:
    return not components.off("tracks") and speech.tracks_ready(data.root)


def _decode(path: Path, folder: Path) -> tuple[Path, int]:
    """``<folder>/mix.npy``: float32 ``(channels, n)`` at 48 kHz, at most stereo; returns (path, n)."""
    info = media.probe(path)
    if not info["has_audio"] or float(info["duration_s"] or 0) < 0.2:
        raise EngineError("bad_request", t("redub.no_usable_audio"))
    channels = 1 if int(info.get("channels") or 0) == 1 else 2
    y = media.decode_pcm(path, SR, channels=channels).reshape(channels, -1)
    if y.shape[-1] < SR * 0.2:
        raise EngineError("bad_request", t("redub.no_usable_audio"))
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "mix.npy"
    np.save(out, np.ascontiguousarray(y, dtype=np.float32))
    return out, int(y.shape[-1])


def _store(project: Path, name: str, y: np.ndarray) -> dict[str, Any]:
    """``y`` (channels, n) as ``<name>.flac``, with the loudest sample of every 1/50 s in ``<name>.peaks``, a byte
    each: 255 times its square root, which keeps steps enough for a quiet track."""
    dest, n = project / f"{name}.flac", int(y.shape[-1])
    part = dest.with_name(dest.name + ".part")
    hop = SR // PEAKS_PER_S
    peaks = []
    with sf.SoundFile(part, "w", SR, y.shape[0], subtype="PCM_16", format="FLAC") as out:
        for a in range(0, n, STEP):
            block = np.clip(np.asarray(y[:, a : a + STEP], dtype=np.float32), -1.0, 1.0)
            out.write(block.T)
            loud = np.abs(block).max(axis=0)
            loud = np.pad(loud, (0, -len(loud) % hop))
            peaks.append((np.sqrt(loud.reshape(-1, hop).max(axis=1)) * 255).astype(np.uint8))
    part.replace(dest)
    shown = dest.with_suffix(".peaks")
    shown.write_bytes(np.concatenate(peaks).tobytes())
    return {"file": dest.name, "path": dest, "peaks": shown, "duration_s": round(n / SR, 3)}


def _write_info(project: Path, info: dict[str, Any]) -> None:
    part = project / "project.json.part"
    part.write_text(json.dumps(info, ensure_ascii=False, default=paths.json_default), encoding="utf-8")
    part.replace(project / "project.json")


def _project(data: config.DataDir, params: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    pid = params.get("project")
    if not isinstance(pid, str) or not re.fullmatch(r"[0-9a-f]{12}", pid):
        raise EngineError("bad_request", "'project' must be the id that redub.tracks gave")
    folder = data.tracks / pid
    try:
        info = json.loads((folder / "project.json").read_text(encoding="utf-8"))
        (folder / "project.json").touch()
    except (OSError, ValueError) as exc:
        raise EngineError("not_found", t("redub.tracks_gone"), str(exc), reason="tracks_gone") from exc
    return folder, info


def _forget_old(data: config.DataDir, keep: Collection[str] = ()) -> None:
    """All but those in ``keep`` and the ``KEEP`` others used last."""

    def used(folder: Path) -> float:
        try:
            return (folder / "project.json").stat().st_mtime
        except OSError:
            return 0.0

    others = (p for p in data.tracks.iterdir() if p.is_dir() and p.name not in keep)
    for folder in sorted(others, key=used, reverse=True)[KEEP:]:
        pathcheck.remove_tree(folder, ignore_errors=True)


def _new_project(
    data: config.DataDir,
    source: Path,
    split: dict[str, Path],
    speakers: list[Path],
    seconds: float,
    tag: str | None,
    keep: Collection[str] = (),
) -> dict[str, Any]:
    pid = uuid.uuid4().hex[:12]
    folder = data.tracks / pid
    folder.mkdir(parents=True)
    try:
        tracks = [
            {"track": "speaker", "number": k + 1, **_store(folder, f"speaker-{k + 1}", np.load(npy, mmap_mode="r"))}
            for k, npy in enumerate(speakers)
        ]
        tracks += [{"track": k, **_store(folder, k, np.load(split[k], mmap_mode="r"))} for k in ("music", "effects")]
        info = {
            "source": source,
            "duration_s": round(seconds, 3),
            "has_video": bool(media.probe(source).get("has_video")),
            "tags": {track["file"]: tag for track in tracks},
        }
        _write_info(folder, info)
    except BaseException:
        pathcheck.remove_tree(folder, ignore_errors=True)
        raise
    _forget_old(data, keep)
    return {"id": pid, "folder": folder, "tracks": tracks, **{k: info[k] for k in ("duration_s", "has_video")}}


@method("redub.tracks")
async def redub_tracks(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    path = _path(params)
    keep = params.get("keep") or []
    if not isinstance(keep, list) or not all(isinstance(pid, str) for pid in keep):
        raise EngineError("bad_request", "'keep' must be a list of project ids")
    data = config.data_dir(ctx)
    if not await aio.run_io(installed, data):
        raise EngineError("not_ready", t("redub.tracks_missing"), reason="tracks_missing")
    await aio.run_io(licensing.check_file, path)
    tag = await aio.run_io(media.ai_comment, path)  # the source's own: the tracks are its sound

    async def work(job: str, finish: Any) -> None:
        t0 = time.time()
        workdir = data.tmp / job
        stages = [("decode", 4.0), ("load_model", 4.0), ("split", 62.0), ("speakers", 24.0), ("save", 6.0)]
        emit = transcribe.Emit(ctx, job, ranges(stages))
        try:
            emit.stage("decode", 0)
            mix, frames = await aio.run_io(_decode, path, workdir)
            outs = {name: workdir / f"{name}.npy" for name in STEMS}

            def progress(stage: str, pct: float) -> None:
                if stage in ("load_model", "split", "speakers"):
                    emit.stage(stage, pct)

            sp = speech.get(ctx.runtime, data.root)
            seconds = frames / SR
            res = await sp.separate_tracks(mix, outs, seconds, progress)
            emit.stage("speakers", 0)
            found = await sp.separate_speakers(outs["speech"], workdir, seconds, progress)
            emit.stage("save", 0)
            project = await aio.run_io(
                _new_project, data, path, outs, [Path(p) for p in found["files"]], seconds, tag, keep
            )
            elapsed = round(time.time() - t0, 2)
            log.info(
                "job %s (tracks): %.1fs of %s split into %d tracks in %.1fs on %s",
                job,
                seconds,
                path.name,
                len(project["tracks"]),
                elapsed,
                res["device"],
            )
            finish(
                "redub.done",
                {
                    "path": project["tracks"][0]["path"],
                    "mode": "tracks",
                    "project": project,
                    "duration_s": project["duration_s"],
                    "elapsed_s": elapsed,
                    "device": res["device"],
                    "timings_s": emit.timings(),
                },
            )
        finally:
            await aio.run_io(pathcheck.remove_tree, workdir, ignore_errors=True)

    return {"job": _reg_job(ctx, work, speech_job=True)}


def _add(
    data: config.DataDir,
    params: dict[str, Any],
    folder: Path,
    kind: str,
    y: np.ndarray,
    tag: str | None,
    stopped: threading.Event | None = None,
) -> dict[str, Any]:
    """``y`` as a new file of the project; none is left when that fails or ``stopped`` is set."""
    name = f"{kind}-{uuid.uuid4().hex[:8]}"
    try:
        added = _store(folder, name, y)
        with _adding:
            _, info = _project(data, params)
            if stopped is not None and stopped.is_set():
                raise transcribe.Canceled
            info["tags"][added["file"]] = tag
            _write_info(folder, info)
    except BaseException:
        for left in folder.glob(f"{name}.*"):
            left.unlink(missing_ok=True)
        raise
    return added


@method("redub.tracks_add")
async def redub_tracks_add(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    path = _path(params)
    data = config.data_dir(ctx)
    folder, _ = await aio.run_io(_project, data, params)
    await aio.run_io(licensing.check_file, path)

    def add() -> dict[str, Any]:
        probed = media.probe(path)
        if not probed["has_audio"]:
            raise EngineError("bad_request", t("redub.no_usable_audio"))
        channels = 1 if int(probed.get("channels") or 0) == 1 else 2
        y = media.decode_pcm(path, SR, channels=channels).reshape(channels, -1)
        if not y.shape[-1]:
            raise EngineError("bad_request", t("redub.no_usable_audio"))
        return {**_add(data, params, folder, "own", y, media.ai_comment(path)), "name": path.name}

    return await aio.run_io(add)


def _samples(clip: dict[str, Any], key: str) -> int:
    v = clip.get(key, 0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise EngineError("bad_request", f"'{key}' of a clip must be a number of seconds")
    return round(v * SR)


def _clips(folder: Path, info: dict[str, Any], params: dict[str, Any]) -> list[Clip]:
    """The clips that are heard. Blocking."""
    tracks = params.get("tracks")
    if not isinstance(tracks, list) or not all(isinstance(x, dict) for x in tracks):
        raise EngineError("bad_request", "'tracks' must be a list of tracks with their clips")
    out = []
    for track in tracks:
        clips = track.get("clips")
        if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
            raise EngineError("bad_request", "'clips' must be a list")
        for c in clips if not track.get("muted") else []:
            if not isinstance(c.get("file"), str) or c["file"] not in info["tags"]:
                raise EngineError("bad_request", "'file' of a clip must be a file of this project")
            clip = Clip(folder / c["file"], *(_samples(c, k) for k in ("start_s", "offset_s", "length_s")))
            if clip.length:
                out.append(clip)
    if len(out) > MAX_CLIPS:
        raise EngineError("bad_request", f"at most {MAX_CLIPS} clips")
    if not out:
        raise EngineError("bad_request", t("redub.tracks_silent"))
    return out


def _total(info: dict[str, Any], clips: list[Clip]) -> int:
    """Sound added past the end makes a recording longer, not a video."""
    own = round(info["duration_s"] * SR)
    return own if info["has_video"] else max(own, *(c.start + c.length for c in clips))


def _blocks(clip: Clip) -> Iterator[tuple[int, np.ndarray]]:
    """(position in the mix, (channels, n)) pieces with a short fade at both ends."""
    fade = max(1, min(int(FADE_S * SR), clip.length // 2))
    with sf.SoundFile(clip.file) as f:
        length = min(clip.length, max(0, f.frames - clip.offset))
        f.seek(min(clip.offset, f.frames))
        for a in range(0, length, STEP):
            y = f.read(min(STEP, length - a), dtype="float32", always_2d=True).T
            at = np.arange(a, a + y.shape[1], dtype=np.float32)
            yield clip.start + a, y * np.clip(np.minimum(at + 1, length - at) / fade, 0.0, 1.0)


def _sum(clips: list[Clip], start: int, total: int, channels: int) -> np.ndarray:
    out = np.zeros((channels, total), dtype=np.float32)
    for clip in clips:
        for at, block in _blocks(clip):
            fits = min(block.shape[1], max(0, start + total - at))
            heard = block[:, :fits] if channels > 1 else block[:, :fits].mean(axis=0)
            out[:, at - start : at - start + fits] += heard
    return out


def _mix(info: dict[str, Any], clips: list[Clip]) -> np.ndarray:
    channels = 1
    for file in {c.file for c in clips}:
        channels = max(channels, sf.info(file).channels)
    return dubmix.limit(_sum(clips, 0, _total(info, clips), channels), SR)[0]


@method("redub.tracks_preview")
async def redub_tracks_preview(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)

    def make() -> dict[str, Any]:
        folder, info = _project(data, params)
        clips = _clips(folder, info, params)
        key = hashlib.sha256(repr([(c.file.name, *c[1:]) for c in clips]).encode()).hexdigest()[:16]
        dest = folder / f"preview-{key}.wav"
        if not dest.is_file():
            au.write_wav(dest, _mix(info, clips), SR)
        for old in folder.glob("preview-*.wav"):
            if old != dest:
                with contextlib.suppress(OSError):  # Windows: the app may still be playing it
                    old.unlink()
        return {"path": dest, "duration_s": round(_total(info, clips) / SR, 3)}

    return await aio.run_io(make)


def _track_label(track: dict[str, Any], index: int) -> str:
    raw = track.get("name")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    clips = track.get("clips") or []
    if clips and isinstance(clips[0], dict) and isinstance(clips[0].get("file"), str):
        stem = Path(clips[0]["file"]).stem.replace("-", " ").replace("_", " ").strip()
        if stem:
            return stem.title()
    return f"Track {index + 1}"


def _per_track_clips(folder: Path, info: dict[str, Any], params: dict[str, Any]) -> list[tuple[str, list[Clip]]]:
    """Each unmuted non-empty track as ``(label, clips)``."""
    tracks = params.get("tracks")
    if not isinstance(tracks, list) or not all(isinstance(x, dict) for x in tracks):
        raise EngineError("bad_request", "'tracks' must be a list of tracks with their clips")
    out: list[tuple[str, list[Clip]]] = []
    total_clips = 0
    for idx, track in enumerate(tracks):
        clips = track.get("clips")
        if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
            raise EngineError("bad_request", "'clips' must be a list")
        if track.get("muted"):
            continue
        row: list[Clip] = []
        for c in clips:
            if not isinstance(c.get("file"), str) or c["file"] not in info["tags"]:
                raise EngineError("bad_request", "'file' of a clip must be a file of this project")
            clip = Clip(folder / c["file"], *(_samples(c, k) for k in ("start_s", "offset_s", "length_s")))
            if clip.length:
                row.append(clip)
        if row:
            total_clips += len(row)
            out.append((_track_label(track, idx), row))
    if total_clips > MAX_CLIPS:
        raise EngineError("bad_request", f"at most {MAX_CLIPS} clips")
    if not out:
        raise EngineError("bad_request", t("redub.tracks_silent"))
    return out


def _sum_window(clips: list[Clip], start: int, length: int, channels: int) -> np.ndarray:
    """Mix ``clips`` into ``[start, start + length)`` without holding the whole recording."""
    end = start + length
    out = np.zeros((channels, length), dtype=np.float32)
    for clip in clips:
        if clip.start >= end or clip.start + clip.length <= start:
            continue
        fade = max(1, min(int(FADE_S * SR), clip.length // 2))
        with sf.SoundFile(clip.file) as f:
            clip_len = min(clip.length, max(0, f.frames - clip.offset))
            if clip_len <= 0:
                continue
            lo = max(0, start - clip.start)
            hi = min(clip_len, end - clip.start)
            if hi <= lo:
                continue
            f.seek(clip.offset + lo)
            y = f.read(hi - lo, dtype="float32", always_2d=True).T
            n = y.shape[1]
            if n <= 0:
                continue
            at = np.arange(lo, lo + n, dtype=np.float32)
            y *= np.clip(np.minimum(at + 1, clip_len - at) / fade, 0.0, 1.0)
            heard = y if channels > 1 else y.mean(axis=0)
            pos = clip.start + lo - start
            out[:, pos : pos + n] += heard
    return out


def _stage_stems(
    info: dict[str, Any],
    grouped: list[tuple[str, list[Clip]]],
    layout: str,
    out_fmt: str,
    tag: str | None,
    workdir: Path,
    stopped: threading.Event,
    on_progress: Any,
) -> tuple[Path, int, list[tuple[int, str, str, str]]]:
    """Render and encode stems into ``workdir`` one track (or block) at a time.

    Returns ``(staged_path, total_frames, track_meta)`` where ``track_meta`` has
    ``(channel, label, filename, format)`` entries.
    """
    all_clips = [c for _, cs in grouped for c in cs]
    total = _total(info, all_clips)
    if total <= 0:
        raise EngineError("bad_request", t("redub.tracks_silent"))

    if layout == "multichannel":
        n_ch = len(grouped)
        staged = workdir / "stems.wav"
        data_bytes = total * n_ch * 2
        try:
            with speaker_tracks.open_wav(staged, SR, n_ch, total, tag or False) as out:
                for pos in range(0, total, STEP):
                    if stopped.is_set():
                        raise transcribe.Canceled
                    n = min(STEP, total - pos)
                    buf = np.empty((n, n_ch), dtype=np.float32)
                    for ch, (_, tclips) in enumerate(grouped):
                        buf[:, ch] = _sum_window(tclips, pos, n, 1)[0]
                    out.write(np.clip(buf, -1.0, 1.0))
                    on_progress("mix", min(100.0, (pos + n) * 100.0 / total))
        except sf.LibsndfileError as exc:
            au.no_room(staged, data_bytes, exc)
            raise
        meta = [(i + 1, label, "", "wav") for i, (label, _) in enumerate(grouped)]
        return staged, total, meta

    staging = workdir / "stems"
    staging.mkdir(parents=True, exist_ok=True)
    stems = speaker_tracks.track_stems([label for label, _ in grouped])
    meta: list[tuple[int, str, str, str]] = []
    n_tracks = len(grouped)
    for idx, ((label, tclips), stem) in enumerate(zip(grouped, stems)):
        if stopped.is_set():
            raise transcribe.Canceled
        channels = 1
        for file in {c.file for c in tclips}:
            channels = max(channels, sf.info(file).channels)
        tmp_wav = staging / f".{stem}.part.wav"
        data_bytes = total * channels * 2
        try:
            with speaker_tracks.open_wav(tmp_wav, SR, channels, total, tag or False) as out:
                for pos in range(0, total, STEP):
                    if stopped.is_set():
                        raise transcribe.Canceled
                    n = min(STEP, total - pos)
                    block = _sum_window(tclips, pos, n, channels)
                    out.write(np.clip(block.T, -1.0, 1.0))
                    on_progress("mix", min(100.0, ((idx + (pos + n) / total) / n_tracks) * 100.0))
        except sf.LibsndfileError as exc:
            au.no_room(tmp_wav, data_bytes, exc)
            raise
        if stopped.is_set():
            raise transcribe.Canceled
        encoded, final_fmt = speaker_tracks.encode_track_wav(tmp_wav, staging, stem, out_fmt, "high", tag or False)
        meta.append((idx + 1, label, encoded.name, final_fmt))
        on_progress("save", min(100.0, ((idx + 1) / n_tracks) * 90.0))
    return staging, total, meta


@method("redub.tracks_export")
async def redub_tracks_export(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    folder, info = await aio.run_io(_project, data, params)
    layout = params.get("layout") or "mix"
    if not isinstance(layout, str) or layout not in ("mix", *speaker_tracks.LAYOUTS):
        raise EngineError("bad_request", '\'layout\' must be "mix", "folder", or "multichannel"')
    if layout != "mix" and params.get("output") == "video":
        raise EngineError("bad_request", "per-track export does not support video output")
    grouped = await aio.run_io(_per_track_clips, folder, info, params)
    clips = [c for _, cs in grouped for c in cs]
    tags = [info["tags"][c.file.name] for c in clips]
    licensing.check_tags(tags)
    out_fmt = await aio.run_io(media.output_format, params)
    if layout == "multichannel" and out_fmt != "wav":
        raise EngineError("bad_request", '\'layout\' "multichannel" requires "wav" output_format')
    source = Path(info["source"])
    if params.get("output") == "video":
        source = await aio.run_io(config.input_file, info["source"], "path", t("redub.file_gone"))
    out = await aio.run_io(video.options, {"output": params.get("output"), "keep_background": False}, source)
    tag = media.join_tags(tags)

    if layout != "mix":

        async def work_stems(job: str, finish: Any) -> None:
            t0 = time.time()
            workdir = data.tmp / job
            stopped = threading.Event()
            emit = transcribe.Emit(ctx, job, ranges([("mix", 50.0), ("save", 50.0)]))

            # Move the staged folder or WAV into outputs and write its sidecar in one step at the end.
            def commit(staged: Path, total: int, meta: list[tuple[int, str, str, str]]) -> dict[str, Any]:
                stamp = time.strftime("%Y%m%d_%H%M%S")
                dest = speaker_tracks._unique_dest(data.outputs, f"{media.EDIT_PREFIX}{stamp}", layout)
                shutil.move(str(staged), str(dest))
                duration = round(total / float(SR), 3)
                if layout == "multichannel":
                    entries = [{"channel": ch, "name": label, "path": dest} for ch, label, _, _ in meta]
                    written: dict[str, Any] = {
                        "layout": "multichannel",
                        "path": dest,
                        "format": "wav",
                        "channels": len(entries),
                        "duration_s": duration,
                        "tracks": entries,
                    }
                else:
                    entries = [
                        {"channel": ch, "name": label, "path": dest / fname, "format": ffmt}
                        for ch, label, fname, ffmt in meta
                    ]
                    written = {
                        "layout": "folder",
                        "folder": dest,
                        "path": entries[0]["path"],
                        "format": entries[0]["format"],
                        "duration_s": duration,
                        "tracks": entries,
                    }
                play = written["path"]
                if written["format"] != "wav" or (layout == "multichannel" and written.get("channels", 1) > 2):
                    play = data.tmp / media.PLAY_DIR / f"{dest.stem}.wav"
                    au.write_wav(play, _mix(info, clips), SR, tag or False)
                elapsed = round(time.time() - t0, 2)
                made_under = licensing.read_label(au.tag_licenses(tag))
                fields: dict[str, Any] = {
                    "kind": "redub",
                    "mode": "tracks",
                    "layout": layout,
                    **({"folder": dest} if layout == "folder" else {"channels": len(entries)}),
                    "tracks": entries,
                    "source_name": source.name,
                    "duration_s": duration,
                    "elapsed_s": elapsed,
                    "video_path": None,
                }
                results.record(
                    {"path": written["path"], "format": written["format"]},
                    {**fields, "ai_generated": tag is not None, "licence": made_under},
                )
                return {
                    **written,
                    "path_play": play,
                    "mode": "tracks",
                    "source_name": source.name,
                    "elapsed_s": elapsed,
                    "video_path": None,
                }

            try:
                emit.stage("mix", 0)
                rendering = asyncio.ensure_future(
                    aio.run_io(_stage_stems, info, grouped, layout, out_fmt, tag, workdir, stopped, emit.stage)
                )
                try:
                    await asyncio.wait([rendering])
                except asyncio.CancelledError:
                    stopped.set()
                    await asyncio.gather(rendering, return_exceptions=True)
                    raise
                if stopped.is_set():
                    raise transcribe.Canceled
                staged, total, meta = rendering.result()
                emit.stage("save", 90)
                payload = await aio.finish_or_stop(aio.run_io(commit, staged, total, meta))
                emit.stage("save", 100)
                log.info(
                    "job %s (tracks export %s): %.1fs -> %s",
                    job,
                    layout,
                    payload["duration_s"],
                    payload.get("folder") or payload["path"],
                )
                finish("redub.done", payload)
            finally:
                await aio.run_io(pathcheck.remove_tree, workdir, ignore_errors=True)

        return {"job": _reg_job(ctx, work_stems, speech_job=True, exclusive=False)}

    async def work(job: str, finish: Any) -> None:
        t0 = time.time()
        workdir = data.tmp / job
        emit = transcribe.Emit(ctx, job, ranges([("mix", 40.0), ("mux", 30.0), ("save", 30.0)]))
        made = workdir / f"video.{out.container}"

        # In one step at the end: a canceled export leaves nothing in the results.
        def save(mix: np.ndarray) -> tuple[dict[str, Any], dict[str, Any]]:
            also = (out.container,) if out.video else ()
            saved = media.save_result(data, mix, SR, media.EDIT_PREFIX, out_fmt, also, tag or False)
            video_path = None
            if out.video:
                video_path = Path(saved["path"]).with_suffix("." + out.container)
                shutil.move(made, video_path)
            fields = {
                "kind": "redub",
                "mode": "tracks",
                "source_name": source.name,
                "duration_s": au.duration_s(mix, SR),
                "elapsed_s": round(time.time() - t0, 2),
                "video_path": video_path,
            }
            made_under = licensing.read_label(au.tag_licenses(tag))
            results.record(saved, {**fields, "ai_generated": tag is not None, "licence": made_under})
            return saved, fields

        try:
            emit.stage("mix", 0)
            mix = await aio.run_io(_mix, info, clips)
            if out.video:
                emit.stage("mux", 0)
                wav = await aio.run_io(video.write_mix_wav, workdir / "mix.wav", mix, SR)
                await aio.run_io(video.mux, source, wav, made, out.container, None, None, tag or False)
            emit.stage("save", 0)
            saved, fields = await aio.finish_or_stop(aio.run_io(save, mix))
            emit.stage("save", 100)
            video_path = fields["video_path"]
            log.info("job %s (tracks export): %.1fs -> %s", job, fields["duration_s"], video_path or saved["path"])
            finish("redub.done", {**saved, **{k: v for k, v in fields.items() if k != "kind"}})
        finally:
            await aio.run_io(pathcheck.remove_tree, workdir, ignore_errors=True)

    return {"job": _reg_job(ctx, work, speech_job=True, exclusive=False)}


def _with_context(clips: list[Clip]) -> list[Clip]:
    """Each clip with what its file has around it, up to ``CONTEXT_S`` and half of the way to the next clip."""
    out, end = [], None
    ordered = sorted(clips, key=lambda c: c.start)
    for clip, after in zip(ordered, [*(c.start for c in ordered[1:]), None]):
        stop = clip.start + clip.length
        room = [round(CONTEXT_S * SR)] * 2
        if end is not None:
            room[0] = min(room[0], max(0, clip.start - end) // 2)
        if after is not None:
            room[1] = min(room[1], max(0, after - stop) // 2)
        lead = min(room[0], clip.offset)
        out.append(Clip(clip.file, clip.start - lead, clip.offset - lead, lead + clip.length + room[1]))
        end = stop if end is None else max(end, stop)
    return out


def _voice_source(clips: list[Clip]) -> tuple[np.ndarray, list[tuple[int, int]], int]:
    """The clips with the sound around them, in mono at the converters' rate; what of it to convert; and where in the
    mix it starts."""
    wide = _with_context(clips)
    start = min(c.start for c in wide)
    total = max(c.start + c.length for c in wide) - start
    own_start = min(c.start for c in clips)
    own = _sum(clips, own_start, max(c.start + c.length for c in clips) - own_start, 1)
    if own.shape[1] < SR * 0.2 or np.abs(own).max() < render.SILENT_PEAK:
        raise EngineError("bad_request", t("redub.tracks_no_voice"))
    x = au.resample(_sum(wide, start, total, 1)[0], SR, render.SR)
    return x, render.sound_chunks(x, render.SR), start


def _voice_track(y: np.ndarray, source: np.ndarray, clips: list[Clip], source_start: int) -> np.ndarray:
    """The converted ``y`` as loud as its ``source``, and only where the clips are."""
    start = min(c.start for c in clips)
    out = np.zeros((1, max(c.start + c.length for c in clips) - start), dtype=np.float32)
    own = slice(*(round(s * render.SR / SR) for s in (start - source_start, start - source_start + out.shape[1])))
    y = dubmix.mix(y, render.SR, None, source)[0][0]
    y[own] = dubmix.mix(y[own], render.SR, None, source[own])[0][0]  # changes nothing under 0.4 s: no loudness
    y = au.resample(y, render.SR, SR)
    parts: list[list[int]] = []
    for a, b in sorted((c.start, c.start + c.length) for c in clips):
        if parts and a <= parts[-1][1] + FADE_S * SR:
            parts[-1][1] = max(parts[-1][1], b)
        else:
            parts.append([a, b])
    for a, b in parts:
        piece = render._fade(y[a - source_start : b - source_start])
        out[0, a - start : a - start + len(piece)] = piece
    return out


@method("redub.tracks_voice")
async def redub_tracks_voice(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    folder, info = await aio.run_io(_project, data, params)
    clips = await aio.run_io(_clips, folder, info, {"tracks": [{"clips": params.get("clips")}]})
    tags = [info["tags"][c.file.name] for c in clips]
    licensing.check_tags(tags)
    _check_card()
    voice = await _voice(ctx, data, params)
    clip = await voice.converter(data)
    start = min(c.start for c in clips)
    total = max(c.start + c.length for c in clips) - start

    async def work(job: str, finish: Any) -> None:
        t0 = time.time()
        workdir = data.tmp / job
        await aio.run_io(workdir.mkdir, parents=True, exist_ok=True)
        emit = transcribe.Emit(ctx, job, ranges([("decode", 3.0), ("convert", 92.0), ("save", 5.0)]))
        stopped = threading.Event()

        def progress(stage: str, pct: float, **extra: Any) -> None:
            emit.stage(stage, (pct - 5.0) / 0.9, **extra)  # render reports it as 5-95

        def save(y: np.ndarray, source: np.ndarray, source_start: int) -> dict[str, Any]:
            _project(data, params)
            tag = media.join_tags([*tags, au.ai_tag()])
            return _add(data, params, folder, "voice", _voice_track(y, source, clips, source_start), tag, stopped)

        try:
            emit.stage("decode", 0)
            source, chunks, source_start = await aio.run_io(_voice_source, clips)
            emit.stage("convert", 0)
            y = await render.convert(source, workdir, clip, progress, chunks)
            emit.stage("save", 0)
            saving = asyncio.ensure_future(aio.run_io(save, y, source, source_start))
            try:
                await asyncio.wait([saving])  # unlike awaiting it, leaves the thread alone when this job is canceled
            except asyncio.CancelledError:
                stopped.set()
                await asyncio.gather(saving, return_exceptions=True)
                if saving.exception() is not None:
                    raise
            added = {**saving.result(), "name": voice.name}
            emit.stage("save", 100)
            elapsed = round(time.time() - t0, 2)
            log.info("job %s (tracks voice): %.1fs in %.1fs %s", job, total / SR, elapsed, emit.timings())
            finish(
                "redub.done",
                {
                    "path": added["path"],
                    "mode": "tracks_voice",
                    "project": folder.name,
                    "voice_id": voice.voice_id,
                    "added": added,
                    "start_s": start / SR,
                    "duration_s": added["duration_s"],
                    "elapsed_s": elapsed,
                    "timings_s": emit.timings(),
                },
            )
        finally:
            await aio.run_io(pathcheck.remove_tree, workdir, ignore_errors=True)

    return {"job": _reg_job(ctx, work)}
