"""Export a book or an audio file with speaker timings as one time-aligned track per speaker."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import re
import shutil
import threading
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from . import aio, book, config, licensing, media, pathcheck, results, voices
from . import audio_util as au
from .i18n import t
from .registry import Context, EngineError, failure, method

log = logging.getLogger("mimvox.speaker_tracks")

LAYOUTS = ("folder", "multichannel")
EDGE_FADE_MS = 3.0
BLOCK_FRAMES = 262_144
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


class _Canceled(Exception):
    pass


def safe_track_name(name: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", _BAD_NAME.sub(" ", name or "")).strip(" .")
    s = s[:limit].rstrip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):
        s = f"_{s}"
    return s or "speaker"


def track_stems(labels: list[str]) -> list[str]:
    stems: list[str] = []
    used: set[str] = set()
    for i, label in enumerate(labels):
        base = f"{i + 1:02d} {safe_track_name(label)}"
        stem, n = base, 2
        while stem.lower() in used:
            stem = f"{base} {n}"
            n += 1
        used.add(stem.lower())
        stems.append(stem)
    return stems


def wav_format(total_frames: int, channels: int) -> str:
    return "RF64" if total_frames * channels * 2 > book.WAV_LIMIT else "WAV"


def open_wav(path: Path, sr: int, channels: int, total_frames: int, ai_generated: bool | str = False) -> sf.SoundFile:
    """Open a PCM_16 WAV (RF64 above ``book.WAV_LIMIT``) with optional AI comment tag."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.open("wb").close()
    out = sf.SoundFile(path, "w", sr, channels, "PCM_16", format=wav_format(total_frames, channels))
    if tag := au.tag_text(ai_generated):
        out.comment = tag
    return out


def encode_track_wav(
    wav_path: Path,
    out_dir: Path,
    stem: str,
    fmt: str,
    quality: str,
    ai_generated: bool | str = False,
) -> tuple[Path, str]:
    """Place ``wav_path`` into ``out_dir`` as ``fmt``, falling back to WAV if the encoder fails."""
    if fmt == "wav":
        out_path = out_dir / f"{stem}.wav"
        wav_path.replace(out_path)
        return out_path, "wav"
    ext = media._EXPORT[fmt]["ext"]
    out_path = out_dir / f"{stem}.{ext}"
    try:
        media.export(wav_path, fmt, out_path, quality, ai_generated=ai_generated)
        wav_path.unlink(missing_ok=True)
        return out_path, fmt
    except EngineError as exc:
        log.warning("track %s as %s failed (%s); keeping WAV", stem, fmt, exc.message)
        fallback = out_dir / f"{stem}.wav"
        wav_path.replace(fallback)
        return fallback, "wav"
    finally:
        with contextlib.suppress(OSError):
            wav_path.unlink(missing_ok=True)


def _speaker_key(seg: dict[str, Any]) -> str | None:
    for key in ("speaker", "voice_name", "voice_id", "role"):
        v = seg.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _plan_speakers(
    total_frames: int,
    sr: int,
    segments: list[dict[str, Any]],
    normalize_key: Callable[[str], str] | None = None,
    label_for: Callable[[str], str] | None = None,
) -> list[tuple[str, list[tuple[int, int]]]]:
    """Validate ``segments`` and group their sample intervals ``(start, end)`` per speaker."""
    if total_frames <= 0:
        raise EngineError("bad_request", "source audio is empty")

    timed: list[tuple[int, int, str | None]] = []
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise EngineError("bad_request", f"segments[{idx}] must be an object")
        start_s, end_s = seg.get("start"), seg.get("end")
        if (
            isinstance(start_s, bool)
            or isinstance(end_s, bool)
            or not isinstance(start_s, (int, float))
            or not isinstance(end_s, (int, float))
            or not math.isfinite(start_s)
            or not math.isfinite(end_s)
            or start_s < 0
            or end_s < start_s
        ):
            raise EngineError("bad_request", f"segments[{idx}] needs numeric 0 <= start <= end")
        a = max(0, min(total_frames, round(float(start_s) * sr)))
        b = max(a, min(total_frames, round(float(end_s) * sr)))
        if b <= a:
            continue
        timed.append((a, b, _speaker_key(seg)))

    if not timed:
        raise EngineError("bad_request", "no timed speaker segments found to export")
    if not any(key is not None for _, _, key in timed):
        raise EngineError("bad_request", "no segment names a speaker; pass 'segments' with speaker labels")

    keys: list[str] = []
    spans: dict[str, list[tuple[int, int]]] = {}
    for a, b, raw in timed:
        key = normalize_key(raw or "speaker") if normalize_key else (raw or "speaker")
        if key not in spans:
            keys.append(key)
            spans[key] = []
        spans[key].append((a, b))

    return [(label_for(k) if label_for else k, spans[k]) for k in keys]


def _apply_spans(
    src_block: np.ndarray,
    block_start: int,
    spans: list[tuple[int, int]],
    sr: int,
    out: np.ndarray,
) -> None:
    """Copy samples from ``src_block`` into ``out`` for each ``(a, b)`` span overlapping this block."""
    block_end = block_start + src_block.shape[0]
    fade_max = int(sr * EDGE_FADE_MS / 1000.0)
    for a, b in spans:
        if b <= block_start or a >= block_end:
            continue
        lo = max(a, block_start)
        hi = min(b, block_end)
        piece = src_block[lo - block_start : hi - block_start]
        seg_len = b - a
        fade = min(fade_max, seg_len // 2)
        if fade > 1 and (lo - a < fade or hi - a > seg_len - fade):
            rel = np.arange(lo - a, hi - a, dtype=np.float32)
            gain = np.minimum(np.minimum(rel, (seg_len - 1) - rel) / float(fade - 1), 1.0)
            piece = piece * (gain[:, None] if piece.ndim == 2 else gain)
        out[lo - block_start : hi - block_start] = piece


def _probe_source(src: Path) -> tuple[int, int, int, bool]:
    if media._reads_natively(src):
        info = sf.info(src)
        return int(info.frames), int(info.samplerate), int(info.channels), True
    info = media.probe(src)
    if not info.get("has_audio") or float(info.get("duration_s") or 0) <= 0:
        raise EngineError("bad_request", "source audio is empty")
    sr = int(info.get("sample_rate") or au.OUT_SR)
    channels = max(1, int(info.get("channels") or 1))
    return max(1, round(float(info["duration_s"]) * sr)), sr, channels, False


def _unique_dest(parent: Path, stem: str, layout: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    ext = ".wav" if layout == "multichannel" else ""
    cand = parent / f"{stem}_tracks{ext}"
    n = 2
    while cand.exists() or results.sidecar_path(cand).exists():
        cand = parent / f"{stem}_tracks_{n}{ext}"
        n += 1
    return cand


def _check_dest(raw: Any, layout: str, sources: Collection[Path] = ()) -> Path:
    if not isinstance(raw, str) or not raw:
        raise EngineError("bad_request", "'dest' must be an absolute path")
    p = Path(raw)
    if not p.is_absolute():
        raise EngineError("bad_request", "'dest' must be an absolute path")
    if layout == "multichannel":
        if p.suffix.lower() != ".wav":
            raise EngineError("bad_request", '\'dest\' must end in ".wav" for layout "multichannel"')
        dest = config.output_file(raw, "dest")
        if any(pathcheck.same(dest, s) for s in sources):
            raise EngineError("bad_request", "'dest' must differ from the source file")
        return dest
    try:
        return pathcheck.usable_folder(p)
    except pathcheck.Refused as refusal:
        raise config.refused(refusal) from None


def _check_no_source_overwrite(dest: Path, layout: str, labels: list[str], fmt: str, sources: Collection[Path]) -> None:
    if layout == "multichannel":
        if any(pathcheck.same(dest, s) for s in sources):
            raise EngineError("bad_request", "'dest' must differ from the source file")
        return
    ext = media._EXPORT[fmt]["ext"]
    for stem in track_stems(labels):
        for cand in (dest / f"{stem}.{ext}", dest / f"{stem}.wav"):
            if any(pathcheck.same(cand, s) for s in sources):
                raise EngineError("bad_request", "'dest' must not overwrite the source file")


def _book_role_helpers(data: config.DataDir, bk: dict[str, Any]) -> tuple[Callable[[str], str], Callable[[str], str]]:
    st = bk.get("settings") or {}
    assigned = {r for r, vid in (st.get("voices") or {}).items() if vid}
    role_ids: dict[str, str | None] = {"narrator": st.get("voice_id"), **(st.get("voices") or {})}
    names: dict[str, str] = {}
    for role, vid in role_ids.items():
        if not vid:
            continue
        with contextlib.suppress(EngineError, OSError):
            meta = voices.read_meta(data, str(vid))
            if meta.get("name"):
                names[role] = str(meta["name"])

    def normalize(role: str) -> str:
        if role == "expressive":
            return "narrator"
        if role in book.ROLES and role not in assigned:
            return "narrator"
        return role

    def label(role: str) -> str:
        title = role.capitalize()
        vname = names.get(role)
        return f"{title} ({vname})" if vname else title

    return normalize, label


@dataclass
class _ExportItem:
    src: Path
    native: bool
    sr: int
    total_frames: int
    channels: int
    plan: list[tuple[str, list[tuple[int, int]]]]
    dest: Path
    tag: bool | str
    chapter: int | None = None
    title: str | None = None


def _stream_item(
    item: _ExportItem,
    layout: str,
    fmt: str,
    quality: str,
    workdir: Path,
    item_idx: int,
    stopped: threading.Event,
    on_progress: Callable[[float], None],
) -> tuple[Path, Path, dict[str, Any]]:
    """Stream one source into ``workdir`` without holding full tracks in RAM.

    Returns ``(staged_path, final_dest, result_dict)``.
    """
    if stopped.is_set():
        raise _Canceled

    read_path = item.src
    plan = item.plan
    if not item.native:
        read_path = workdir / f"decoded_{item_idx}.wav"
        media.play_wav(item.src, read_path, item.sr, channels=None)
        if stopped.is_set():
            raise _Canceled

    with sf.SoundFile(read_path) as src_file:
        total = int(src_file.frames)
        sr = int(src_file.samplerate)
        src_ch = int(src_file.channels)
        if total <= 0:
            raise EngineError("bad_request", "source audio is empty")
        if total != item.total_frames:
            plan = [
                (label, [(min(a, total), min(b, total)) for a, b in spans if min(a, total) < min(b, total)])
                for label, spans in plan
            ]

        if layout == "multichannel":
            n_sp = len(plan)
            staged = workdir / f"mc_{item_idx}.wav"
            data_bytes = total * n_sp * 2
            try:
                with open_wav(staged, sr, n_sp, total, item.tag) as out_file:
                    pos = 0
                    while pos < total:
                        if stopped.is_set():
                            raise _Canceled
                        n = min(BLOCK_FRAMES, total - pos)
                        raw = src_file.read(n, dtype="float32", always_2d=True)
                        got = raw.shape[0]
                        if got <= 0:
                            break
                        mono = raw.mean(axis=1) if src_ch > 1 else raw[:, 0]
                        block = np.zeros((got, n_sp), dtype=np.float32)
                        for ch, (_, spans) in enumerate(plan):
                            _apply_spans(mono, pos, spans, sr, block[:, ch])
                        out_file.write(np.clip(block, -1.0, 1.0))
                        pos += got
                        on_progress(min(100.0, pos * 100.0 / total))
            except sf.LibsndfileError as exc:
                au.no_room(staged, data_bytes, exc)
                raise
            entries = [{"channel": i + 1, "name": label, "path": item.dest} for i, (label, _) in enumerate(plan)]
            res: dict[str, Any] = {
                "layout": "multichannel",
                "path": item.dest,
                "format": "wav",
                "channels": n_sp,
                "duration_s": round(total / float(sr), 3),
                "tracks": entries,
            }
            return staged, item.dest, res

        stage_dir = workdir / f"folder_{item_idx}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        stems = track_stems([label for label, _ in plan])
        n_sp = len(plan)
        data_bytes = total * src_ch * 2
        entries = []
        for idx, ((label, spans), stem) in enumerate(zip(plan, stems)):
            if stopped.is_set():
                raise _Canceled
            tmp_wav = stage_dir / f".{stem}.part.wav"
            try:
                src_file.seek(0)
                with open_wav(tmp_wav, sr, src_ch, total, item.tag) as out_file:
                    pos = 0
                    while pos < total:
                        if stopped.is_set():
                            raise _Canceled
                        n = min(BLOCK_FRAMES, total - pos)
                        raw = src_file.read(n, dtype="float32", always_2d=True)
                        got = raw.shape[0]
                        if got <= 0:
                            break
                        block = np.zeros((got, src_ch), dtype=np.float32)
                        _apply_spans(raw, pos, spans, sr, block)
                        out_file.write(np.clip(block, -1.0, 1.0))
                        pos += got
                        on_progress(min(100.0, ((idx + pos / total) / n_sp) * 100.0))
            except sf.LibsndfileError as exc:
                au.no_room(tmp_wav, data_bytes, exc)
                raise
            if stopped.is_set():
                raise _Canceled
            staged_file, final_fmt = encode_track_wav(tmp_wav, stage_dir, stem, fmt, quality, item.tag)
            entries.append(
                {"channel": idx + 1, "name": label, "path": item.dest / staged_file.name, "format": final_fmt}
            )

        res = {
            "layout": "folder",
            "folder": item.dest,
            "path": entries[0]["path"],
            "format": entries[0]["format"],
            "duration_s": round(total / float(sr), 3),
            "tracks": entries,
        }
        return stage_dir, item.dest, res


def _move_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        src.replace(dst)
    except OSError:
        shutil.copyfile(src, dst)
        src.unlink()


def _commit_staged(staged: Path, dest: Path, layout: str) -> None:
    if layout == "multichannel":
        _move_file(staged, dest)
        return
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staged), str(dest))
        return
    for child in sorted(staged.iterdir()):
        _move_file(child, dest / child.name)


def _prepare_file(
    data: config.DataDir,
    src: Path,
    layout: str,
    fmt: str,
    dest_raw: Any,
    override_segs: list[dict[str, Any]] | None,
) -> list[_ExportItem]:
    licensing.check_file(src)
    segs = override_segs
    if segs is None:
        side = results.sidecar_path(src)
        if not side.is_file():
            raise EngineError(
                "bad_request", "no segment timing found for this file; pass 'segments' with speaker timings"
            )
        try:
            doc = json.loads(side.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise EngineError("bad_request", "could not read segment timing for this file") from exc
        segs = doc.get("segments")
        if not isinstance(segs, list) or not segs:
            raise EngineError("bad_request", "this result has no timed segments; pass 'segments' to split by speaker")
    total_frames, sr, channels, native = _probe_source(src)
    plan = _plan_speakers(total_frames, sr, segs)
    dest = (
        _check_dest(dest_raw, layout, sources=(src,))
        if dest_raw not in (None, "")
        else _unique_dest(data.outputs, src.stem, layout)
    )
    _check_no_source_overwrite(dest, layout, [label for label, _ in plan], fmt, (src,))
    tag = media.ai_comment(src) or False
    return [_ExportItem(src, native, sr, total_frames, channels, plan, dest, tag)]


def _prepare_book(
    data: config.DataDir,
    book_id: str,
    chapter_idx: int | None,
    layout: str,
    fmt: str,
    dest_raw: Any,
) -> tuple[list[_ExportItem], Path]:
    bk, state = book._load(data, book_id)
    chapters = state.get("chapters") or []
    if chapter_idx is not None:
        if isinstance(chapter_idx, bool) or not isinstance(chapter_idx, int) or not (0 <= chapter_idx < len(chapters)):
            raise EngineError("bad_request", f"'chapter' must be 0..{max(0, len(chapters) - 1)}")
        indices = [chapter_idx]
    else:
        indices = [k for k, cs in enumerate(chapters) if cs.get("status") == "done" and cs.get("path")]
        if not indices:
            raise EngineError("bad_request", "no finished chapters in this book")

    normalize, label_for = _book_role_helpers(data, bk)
    book_folder = Path(bk["folder"])
    base_dest = _check_dest(dest_raw, "folder") if dest_raw not in (None, "") and len(indices) > 1 else None

    problems: list[str] = []
    loaded: list[tuple[int, str, Path, bool, int, int, int, list[tuple[str, list[tuple[int, int]]]], bool | str]] = []
    all_sources: list[Path] = []
    for k in indices:
        cs = chapters[k]
        title = str(bk["chapters"][k]["title"])
        if cs.get("status") != "done" or not cs.get("path"):
            problems.append(f"chapter {k + 1} ({title}): not finished yet")
            continue
        src = config.input_file(cs["path"], "path", f"chapter {k + 1} audio file is missing")
        licensing.check_file(src)
        all_sources.append(src)
        timing_raw = cs.get("segments_path")
        if not timing_raw or not Path(timing_raw).is_file():
            problems.append(f"chapter {k + 1} ({title}): no segment timing file")
            continue
        try:
            doc = json.loads(Path(timing_raw).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append(f"chapter {k + 1} ({title}): unreadable segment timing file")
            continue
        segs = doc.get("segments")
        if not isinstance(segs, list) or not segs:
            problems.append(f"chapter {k + 1} ({title}): no timed segments")
            continue
        try:
            total_frames, sr, channels, native = _probe_source(src)
            plan = _plan_speakers(total_frames, sr, segs, normalize, label_for)
        except EngineError as exc:
            problems.append(f"chapter {k + 1} ({title}): {exc.message}")
            continue
        tag = media.ai_comment(src) or au.ai_tag(licensing.numbers(cs.get("licence")))
        loaded.append((k, title, src, native, sr, total_frames, channels, plan, tag))

    if problems:
        raise EngineError("bad_request", "cannot split chapters: " + "; ".join(problems))

    items: list[_ExportItem] = []
    for k, title, src, native, sr, total_frames, channels, plan, tag in loaded:
        if len(loaded) == 1 and dest_raw not in (None, ""):
            ch_dest = _check_dest(dest_raw, layout, sources=all_sources)
        elif base_dest is not None:
            ch_dest = (
                base_dest / f"{src.stem}.wav" if layout == "multichannel" else base_dest / safe_track_name(src.stem)
            )
        else:
            ch_dest = _unique_dest(book_folder, src.stem, layout)
        _check_no_source_overwrite(ch_dest, layout, [label for label, _ in plan], fmt, all_sources)
        items.append(_ExportItem(src, native, sr, total_frames, channels, plan, ch_dest, tag, chapter=k, title=title))

    return items, base_dest or book_folder


def _run_export(
    items: list[_ExportItem],
    book_id: str | None,
    book_root: Path | None,
    layout: str,
    fmt: str,
    quality: str,
    workdir: Path,
    stopped: threading.Event,
    emit_progress: Callable[[float, int | None, int | None], None],
) -> dict[str, Any]:
    t0 = time.time()
    n_items = len(items)
    staged_list: list[tuple[Path, Path, dict[str, Any], _ExportItem]] = []
    for idx, item in enumerate(items):
        if stopped.is_set():
            raise _Canceled

        def progress(pct: float, i: int = idx, ch: int | None = item.chapter) -> None:
            overall = round(((i + pct / 100.0) / n_items) * 100.0, 1)
            emit_progress(overall, ch, n_items if book_id else None)

        staged, dest, res = _stream_item(item, layout, fmt, quality, workdir, idx, stopped, progress)
        staged_list.append((staged, dest, res, item))

    if stopped.is_set():
        raise _Canceled

    exported: list[dict[str, Any]] = []
    for staged, dest, res, item in staged_list:
        _commit_staged(staged, dest, layout)
        if item.chapter is not None:
            exported.append({"chapter": item.chapter, "title": item.title, **res})
        else:
            exported.append(res)

    elapsed = round(time.time() - t0, 2)
    if book_id is None:
        return {**exported[0], "elapsed_s": elapsed}
    if len(exported) == 1:
        return {"book_id": book_id, **exported[0], "elapsed_s": elapsed}
    return {
        "book_id": book_id,
        "layout": layout,
        "folder": book_root,
        "path": exported[0]["path"],
        "format": exported[0]["format"],
        "chapters": exported,
        "elapsed_s": elapsed,
    }


@method("tracks.export_speakers")
async def tracks_export_speakers(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    raw_path = params.get("path")
    book_id = params.get("book_id")
    if bool(raw_path) == bool(book_id):
        raise EngineError("bad_request", "give either 'path' or 'book_id'")

    layout = params.get("layout") or "folder"
    if not isinstance(layout, str) or layout not in LAYOUTS:
        raise EngineError("bad_request", f"'layout' must be one of {', '.join(LAYOUTS)}")
    quality = params.get("quality") or "high"
    if quality not in media.QUALITIES:
        raise EngineError("bad_request", f"'quality' must be one of {', '.join(media.QUALITIES)}")
    fmt = await aio.run_io(media.output_format, params, "format")
    if layout == "multichannel" and fmt != "wav":
        raise EngineError("bad_request", '\'layout\' "multichannel" requires "wav" format')

    override_segs = params.get("segments")
    if override_segs is not None and (not isinstance(override_segs, list) or not override_segs):
        raise EngineError("bad_request", "'segments' must be a non-empty list")

    book_id_clean: str | None = None
    book_root: Path | None = None
    if raw_path:
        src = await aio.run_io(config.input_file, raw_path, "path", "source audio file not found")
        items = await aio.run_io(_prepare_file, data, src, layout, fmt, params.get("dest"), override_segs)
    else:
        if not isinstance(book_id, str) or not book_id.strip():
            raise EngineError("bad_request", "'book_id' must be a non-empty string")
        book_id_clean = book_id.strip()
        items, book_root = await aio.run_io(
            _prepare_book, data, book_id_clean, params.get("chapter"), layout, fmt, params.get("dest")
        )

    async def run(job: str) -> None:
        workdir = data.tmp / job
        stopped = threading.Event()
        last_pct = [-1.0]

        def emit_progress(pct: float, chapter: int | None = None, chapters: int | None = None) -> None:
            if pct - last_pct[0] < 1.0 and pct < 100.0:
                return
            last_pct[0] = pct
            payload: dict[str, Any] = {"stage": "export", "pct": pct}
            if chapter is not None:
                payload["chapter"] = chapter
            if chapters is not None:
                payload["chapters"] = chapters
            ctx.emit("tracks.progress", payload, job=job)

        emit_progress(0.0, items[0].chapter, len(items) if book_id_clean else None)
        work = asyncio.ensure_future(
            aio.run_io(
                _run_export, items, book_id_clean, book_root, layout, fmt, quality, workdir, stopped, emit_progress
            )
        )
        try:
            await asyncio.wait([work])
            if stopped.is_set():
                raise _Canceled
            result = work.result()
            emit_progress(100.0, items[-1].chapter, len(items) if book_id_clean else None)
            ctx.emit("tracks.done", result, job=job)
        except (_Canceled, asyncio.CancelledError):
            stopped.set()
            await asyncio.gather(work, return_exceptions=True)
            ctx.emit("tracks.error", {"code": "cancelled", "message": t("errors.task_canceled")}, job=job)
        except Exception as exc:
            ctx.emit("tracks.error", failure(exc, t("errors.task_failed")), job=job)
        finally:
            await aio.run_io(pathcheck.remove_tree, workdir, ignore_errors=True)

    return {"job": ctx.start_job(run)}


@method("tracks.cancel")
async def tracks_cancel(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    job = params.get("job")
    if not isinstance(job, str):
        raise EngineError("bad_request", "'job' is required")
    ctx.cancel(job)
    return {}
