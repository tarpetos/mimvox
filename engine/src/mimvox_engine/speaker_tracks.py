"""Export a dialogue, book, or dub as one time-aligned track per speaker (``tracks.export_speakers``)."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from . import aio, book, config, licensing, media, pathcheck, results, voices
from . import audio_util as au
from .registry import Context, EngineError, method

log = logging.getLogger("mimvox.speaker_tracks")

LAYOUTS = ("folder", "multichannel")
EDGE_FADE_MS = 3.0
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def safe_track_name(name: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", _BAD_NAME.sub(" ", name or "")).strip(" .")
    s = s[:limit].rstrip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):
        s = f"_{s}"
    return s or "speaker"


def _pad_to(y: np.ndarray, total: int) -> np.ndarray:
    cur = y.shape[-1]
    if cur == total:
        return y
    if cur > total:
        return y[..., :total]
    pad = total - cur
    if y.ndim == 1:
        return np.pad(y, (0, pad))
    return np.pad(y, ((0, 0), (0, pad)))


def _as_mono(y: np.ndarray) -> np.ndarray:
    if y.ndim == 1:
        return y
    return y.mean(axis=0) if y.shape[0] > 1 else y[0]


def write_tracks(
    tracks: list[tuple[str, np.ndarray]],
    sr: int,
    layout: str,
    dest: Path,
    fmt: str = "wav",
    quality: str = "high",
    ai_generated: bool | str = False,
) -> dict[str, Any]:
    """Write time-aligned per-speaker tracks as a multichannel WAV or a folder of files.

    Every track is padded to the exact same sample length so DAWs and video editors keep all speakers in sync.
    """
    if layout not in LAYOUTS:
        raise EngineError("bad_request", f"'layout' must be one of {', '.join(LAYOUTS)}")
    if not tracks:
        raise EngineError("bad_request", "no speaker tracks to export")
    if layout == "multichannel" and fmt != "wav":
        raise EngineError("bad_request", '\'layout\' "multichannel" requires "wav" format')

    total = max((y.shape[-1] for _, y in tracks), default=0)
    if total <= 0:
        raise EngineError("bad_request", "speaker tracks are empty")

    if layout == "multichannel":
        stacked = np.stack([_pad_to(_as_mono(y), total) for _, y in tracks], axis=0).astype(np.float32, copy=False)
        dest.parent.mkdir(parents=True, exist_ok=True)
        au.write_wav(dest, stacked, sr, ai_generated=ai_generated)
        entries = [{"channel": i + 1, "name": label, "path": dest} for i, (label, _) in enumerate(tracks)]
        return {
            "layout": "multichannel",
            "path": dest,
            "format": "wav",
            "channels": len(tracks),
            "duration_s": au.duration_s(stacked, sr),
            "tracks": entries,
        }

    dest.mkdir(parents=True, exist_ok=True)
    ext = media._EXPORT[fmt]["ext"]
    entries = []
    used: set[str] = set()
    for i, (label, y) in enumerate(tracks):
        base = f"{i + 1:02d} {safe_track_name(label)}"
        stem, n = base, 2
        while stem.lower() in used:
            stem = f"{base} {n}"
            n += 1
        used.add(stem.lower())
        padded = _pad_to(y.astype(np.float32, copy=False), total)
        final_fmt = fmt
        if fmt == "wav":
            out_path = dest / f"{stem}.wav"
            au.write_wav(out_path, padded, sr, ai_generated=ai_generated)
        else:
            tmp_wav = dest / f".{stem}.part.wav"
            out_path = dest / f"{stem}.{ext}"
            try:
                au.write_wav(tmp_wav, padded, sr, ai_generated=ai_generated)
                media.export(tmp_wav, fmt, out_path, quality, ai_generated=ai_generated)
                tmp_wav.unlink(missing_ok=True)
            except EngineError as exc:
                log.warning("track %s as %s failed (%s); keeping WAV", stem, fmt, exc.message)
                out_path = dest / f"{stem}.wav"
                tmp_wav.replace(out_path)
                final_fmt = "wav"
            finally:
                with contextlib.suppress(OSError):
                    tmp_wav.unlink(missing_ok=True)
        entries.append({"channel": i + 1, "name": label, "path": out_path, "format": final_fmt})

    return {
        "layout": "folder",
        "folder": dest,
        "path": entries[0]["path"],
        "format": entries[0]["format"],
        "duration_s": round(total / float(sr), 3),
        "tracks": entries,
    }


def _fade_edges(piece: np.ndarray, sr: int) -> np.ndarray:
    n = piece.shape[-1]
    fade = min(int(sr * EDGE_FADE_MS / 1000.0), n // 2)
    if fade <= 1:
        return piece
    out = piece.copy()
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    out[..., :fade] *= ramp
    out[..., -fade:] *= ramp[::-1]
    return out


def _speaker_key(seg: dict[str, Any]) -> str:
    for key in ("speaker", "voice_name", "voice_id", "role"):
        v = seg.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "speaker"


def slice_by_speaker(
    audio: np.ndarray,
    sr: int,
    segments: list[dict[str, Any]],
    label_for: Callable[[str], str] | None = None,
) -> list[tuple[str, np.ndarray]]:
    """Split ``audio`` into one full-length time-aligned track per speaker from timed ``segments``."""
    total = audio.shape[-1]
    if total <= 0:
        raise EngineError("bad_request", "source audio is empty")

    keys: list[str] = []
    buckets: dict[str, np.ndarray] = {}
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise EngineError("bad_request", f"segments[{idx}] must be an object")
        start_s, end_s = seg.get("start"), seg.get("end")
        if (
            isinstance(start_s, bool)
            or isinstance(end_s, bool)
            or not isinstance(start_s, (int, float))
            or not isinstance(end_s, (int, float))
            or start_s < 0
            or end_s < start_s
        ):
            raise EngineError("bad_request", f"segments[{idx}] needs numeric 0 <= start <= end")
        a = max(0, min(total, round(float(start_s) * sr)))
        b = max(a, min(total, round(float(end_s) * sr)))
        if b <= a:
            continue
        key = _speaker_key(seg)
        if key not in buckets:
            keys.append(key)
            buckets[key] = np.zeros_like(audio, dtype=np.float32)
        buckets[key][..., a:b] = _fade_edges(audio[..., a:b], sr)

    if not keys:
        raise EngineError("bad_request", "no timed speaker segments found to export")
    return [(label_for(k) if label_for else k, buckets[k]) for k in keys]


def _read_audio_keep_channels(path: Path) -> tuple[np.ndarray, int]:
    try:
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        arr = data[:, 0] if data.shape[1] == 1 else data.T
        return np.ascontiguousarray(arr, dtype=np.float32), int(sr)
    except Exception:
        return media.read_audio(path)


def _unique_dest(parent: Path, stem: str, layout: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    ext = ".wav" if layout == "multichannel" else ""
    cand = parent / f"{stem}_tracks{ext}"
    n = 2
    while cand.exists():
        cand = parent / f"{stem}_tracks_{n}{ext}"
        n += 1
    return cand


def _check_dest(raw: Any, layout: str) -> Path:
    if not isinstance(raw, str) or not raw:
        raise EngineError("bad_request", "'dest' must be an absolute path")
    if layout == "multichannel":
        dest = config.output_file(raw, "dest")
        if dest.suffix.lower() != ".wav":
            dest = dest.with_suffix(".wav")
        return dest
    p = Path(raw)
    if not p.is_absolute():
        raise EngineError("bad_request", "'dest' must be an absolute path")
    if p.exists() and not p.is_dir():
        raise EngineError("bad_request", "'dest' must be a folder path for layout \"folder\"")
    return pathcheck.writable_folder(p) if p.exists() else config.output_file(raw, "dest")


def _book_role_labels(data: config.DataDir, bk: dict[str, Any]) -> Callable[[str], str]:
    st = bk.get("settings") or {}
    role_ids: dict[str, str | None] = {"narrator": st.get("voice_id"), **(st.get("voices") or {})}
    names: dict[str, str] = {}
    for role, vid in role_ids.items():
        if not vid:
            continue
        with contextlib.suppress(EngineError, OSError):
            meta = voices.read_meta(data, str(vid))
            if meta.get("name"):
                names[role] = str(meta["name"])

    def label(role: str) -> str:
        title = role.capitalize()
        vname = names.get(role)
        return f"{title} ({vname})" if vname else title

    return label


def _export_file(
    data: config.DataDir,
    src: Path,
    layout: str,
    fmt: str,
    quality: str,
    dest_raw: Any,
    override_segs: list[dict[str, Any]] | None,
) -> dict[str, Any]:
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
    audio, sr = _read_audio_keep_channels(src)
    tracks = slice_by_speaker(audio, sr, segs)
    dest = _check_dest(dest_raw, layout) if dest_raw not in (None, "") else _unique_dest(data.outputs, src.stem, layout)
    tag = media.ai_comment(src) or False
    return write_tracks(tracks, sr, layout, dest, fmt, quality, ai_generated=tag)


def _export_book(
    data: config.DataDir,
    book_id: str,
    chapter_idx: int | None,
    layout: str,
    fmt: str,
    quality: str,
    dest_raw: Any,
) -> dict[str, Any]:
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

    label_for = _book_role_labels(data, bk)
    book_folder = Path(bk["folder"])
    base_dest = _check_dest(dest_raw, "folder") if dest_raw not in (None, "") and len(indices) > 1 else None

    exported: list[dict[str, Any]] = []
    for k in indices:
        cs = chapters[k]
        if cs.get("status") != "done" or not cs.get("path"):
            raise EngineError("bad_request", f"chapter {k + 1} is not finished yet")
        src = config.input_file(cs["path"], "path", f"chapter {k + 1} audio file is missing")
        licensing.check_file(src)
        timing_raw = cs.get("segments_path")
        if not timing_raw or not Path(timing_raw).is_file():
            raise EngineError("bad_request", f"chapter {k + 1} has no segment timing file")
        doc = json.loads(Path(timing_raw).read_text(encoding="utf-8"))
        segs = doc.get("segments") or []
        audio, sr = _read_audio_keep_channels(src)
        tracks = slice_by_speaker(audio, sr, segs, label_for)
        if len(indices) == 1 and dest_raw not in (None, ""):
            ch_dest = _check_dest(dest_raw, layout)
        elif base_dest is not None:
            ch_dest = (
                base_dest / f"{src.stem}.wav" if layout == "multichannel" else base_dest / safe_track_name(src.stem)
            )
        else:
            ch_dest = _unique_dest(book_folder, src.stem, layout)
        tag = media.ai_comment(src) or au.ai_tag(licensing.numbers(cs.get("licence")))
        res = write_tracks(tracks, sr, layout, ch_dest, fmt, quality, ai_generated=tag)
        exported.append({"chapter": k, "title": bk["chapters"][k]["title"], **res})

    if len(exported) == 1:
        return {"book_id": book_id, **exported[0]}
    return {
        "book_id": book_id,
        "layout": layout,
        "folder": base_dest or book_folder,
        "path": exported[0]["path"],
        "format": exported[0]["format"],
        "chapters": exported,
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

    t0 = time.time()
    if raw_path:
        src = await aio.run_io(config.input_file, raw_path, "path", "source audio file not found")
        out = await aio.run_io(_export_file, data, src, layout, fmt, quality, params.get("dest"), override_segs)
    else:
        if not isinstance(book_id, str) or not book_id.strip():
            raise EngineError("bad_request", "'book_id' must be a non-empty string")
        out = await aio.run_io(
            _export_book, data, book_id.strip(), params.get("chapter"), layout, fmt, quality, params.get("dest")
        )
    out["elapsed_s"] = round(time.time() - t0, 2)
    return out
