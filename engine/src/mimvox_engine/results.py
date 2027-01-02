"""Saved Speak and Redub results: their ``.result.json`` sidecars, ``outputs.list`` and ``outputs.play``.

``outputs.play`` always returns a WAV: the app plays WAV only.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from . import config, licensing, media, pathcheck, paths
from .i18n import t
from .registry import EngineError, method

log = logging.getLogger("mimvox.results")

SIDECAR = ".result.json"
KINDS = ("speak", "redub")
LIMIT_DEFAULT, LIMIT_MAX = 50, 500
PLAY_SR = 44100
_AUDIO = {"wav", "mp3", "flac", "ogg", "opus", "m4a", "aiff"}
# Saved before sidecars: "<stamp>" or "redub_<stamp>", "_<n>" when the second was taken.
_LEGACY = re.compile(r"^(redub_)?\d{8}_\d{6}(_\d+)?$")
_FIELDS = ("voice_id", "voice_name", "text", "language", "accent", "mode", "source_name", "to")

_durations: dict[tuple[Path, int, int], float] = {}
_dur_lock = threading.Lock()


def sidecar_path(result_path: str | Path) -> Path:
    p = Path(result_path)
    return p.with_name(p.stem + SIDECAR)


def _sidecar_for(result_path: str | Path) -> Path:
    """Sidecar beside ``result_path``, or beside its parent folder for a track of a folder dialogue."""
    p = Path(result_path)
    side = sidecar_path(p)
    if side.is_file():
        return side
    parent_side = sidecar_path(p.parent)
    if parent_side.is_file() and (_read_sidecar(parent_side) or {}).get("folder"):
        return parent_side
    return side


def segments(lines: Iterable[tuple[float, float, str]]) -> list[dict[str, Any]]:
    return [{"start": round(start, 3), "end": round(end, 3), "text": text} for start, end, text in lines]


def record(saved: dict[str, Any], fields: dict[str, Any]) -> None:
    """IO thread. Never raises: the result itself is already saved."""
    if not saved.get("path"):
        return
    path = Path(saved["path"])
    folder = Path(saved["folder"]) if saved.get("folder") else None
    out: dict[str, Any] = {
        "version": 1,
        "created": round(time.time(), 3),
        "licence": licensing.label(licensing.number())
        if fields.get("ai_generated") and licensing.commercial()
        else None,
        **fields,
        "format": saved.get("format") or path.suffix.lstrip(".").lower(),
        "path": path,
    }
    if folder is not None:
        out["folder"] = folder
    if fields.get("video_path") in (None, ""):
        out["video_path"] = None
    dest = sidecar_path(folder or path)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, default=paths.json_default)
        for attempt in range(5):  # Windows: a reader (an antivirus) may hold the target for a moment
            try:
                tmp.replace(dest)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
    except OSError as exc:
        log.warning("could not write %s: %s", dest, exc)
        with contextlib.suppress(OSError):
            tmp.unlink()


def ai_generated(result_path: str | Path) -> bool:
    """Blocking. Whether the sidecar of ``result_path`` (or of the video with its name) says it is generated speech."""
    side = _sidecar_for(result_path)
    return side.is_file() and bool((_read_sidecar(side) or {}).get("ai_generated"))


def made_under(result_path: str | Path) -> tuple[int, ...]:
    """Blocking. The licenses its sidecar names: none for Personal, also for a sidecar without the field."""
    side = _sidecar_for(result_path)
    return licensing.numbers((_read_sidecar(side) or {}).get("licence")) if side.is_file() else ()


def _ai_generated(sidecar: dict[str, Any]) -> bool:
    """Also of a sidecar from before ``ai_generated``."""
    return bool(sidecar.get("ai_generated", sidecar.get("mode") != "subtitles"))


def book_in(folder: Path) -> tuple[set[str], bool] | None:
    """Blocking, reads every book. The names of the files Mimvox made for the book in ``folder``, and whether it was
    started under a license."""
    from . import book

    if folder.parent.name != "books" or folder.parent.parent.name != "outputs":
        return None
    data = config.DataDir(folder.parents[2])
    for d in book.books_dir(data).glob("*/"):
        made = book._read_json(d / "book.json") or {}
        if pathcheck.same(str(book._found(data, made.get("folder"), d.name)), folder):
            names = {str(c.get("file")) for c in made.get("chapters") or []}
            names.add(book.safe_name(str(made.get("title") or "")) or "Book")
            return names, bool(licensing.numbers(made.get("licence")))
    return None


BookIn = Callable[[Path], tuple[set[str], bool] | None]


def made_personal(result_path: str | Path, book_in: BookIn = book_in) -> bool | None:
    """Blocking. Its sidecar says Mimvox made its speech without a license, or it is a result from before there were
    tags and sidecars. None for a sidecar that cannot be read."""
    side = _sidecar_for(result_path)
    if not side.is_file():
        return before_sidecars(result_path, book_in)
    found = _read_sidecar(side)
    if found is None:
        return None
    if not _ai_generated(found):
        return False
    return not licensing.numbers(found.get("licence"))


def before_sidecars(path: str | Path, book_in: BookIn = book_in) -> bool:
    """Blocking. Mimvox's Personal speech from before there were tags and sidecars."""
    path = Path(path).resolve()
    if _sidecar_for(path).is_file():
        return False
    if _old_result(path):
        return True
    names, licensed = book_in(path.parent) or ((), False)
    return _stem(path) in names and not licensed


def _stem(path: Path) -> str:
    return path.stem.removesuffix("_export")


def _old_result(path: Path) -> bool:
    """By its name, and only in the results folder of a data folder: cameras and recorders name files alike."""
    stem, root = _stem(path), path.parent.parent
    if path.parent.name != "outputs" or not all((root / name).is_dir() for name in ("voices", "tmp")):
        return False
    return bool(_LEGACY.match(stem)) and (stem.startswith("redub_") or path.suffix.lower().lstrip(".") in _AUDIO)


def _read_sidecar(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("ignoring %s: %s", path, exc)
        return None
    return obj if isinstance(obj, dict) and obj.get("kind") in KINDS else None


class _Group:
    def __init__(self) -> None:
        self.audio: list[tuple[Path, os.stat_result]] = []
        self.video: list[tuple[Path, os.stat_result]] = []
        self.folder: tuple[Path, os.stat_result] | None = None
        self.sidecar: Path | None = None


def _scan(outputs: Path) -> dict[str, _Group]:
    groups: dict[str, _Group] = {}
    try:
        entries = list(outputs.iterdir())
    except FileNotFoundError:
        return groups
    for e in entries:
        name = e.name
        if name.startswith(".") or name.endswith(".tmp") or ".part" in name:
            continue
        try:
            st = e.stat()
            if e.is_dir():
                groups.setdefault(name, _Group()).folder = (e, st)
                continue
            if not e.is_file():
                continue
        except OSError:
            continue
        if name.endswith(SIDECAR):
            groups.setdefault(name[: -len(SIDECAR)], _Group()).sidecar = e
            continue
        ext = e.suffix.lower().lstrip(".")
        if ext in _AUDIO:
            groups.setdefault(e.stem, _Group()).audio.append((e, st))
        elif media.is_video(name):
            groups.setdefault(e.stem, _Group()).video.append((e, st))
    return groups


def _folder_tracks(folder: Path, side: dict[str, Any] | None) -> list[tuple[Path, os.stat_result]]:
    """Track files inside a folder result, resolved by name inside ``folder`` so a moved data dir still works."""
    found: list[tuple[Path, os.stat_result]] = []
    seen: set[Path] = set()
    for tr in (side or {}).get("tracks") or []:
        if isinstance(tr, dict) and tr.get("path"):
            cand = folder / Path(str(tr["path"])).name
            with contextlib.suppress(OSError):
                if cand.is_file() and cand not in seen:
                    found.append((cand, cand.stat()))
                    seen.add(cand)
    if found:
        return found
    with contextlib.suppress(OSError):
        found.extend(
            (p, p.stat()) for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower().lstrip(".") in _AUDIO
        )
    return found


def _pick(files: list[tuple[Path, os.stat_result]], name: str | None = None) -> tuple[Path, os.stat_result] | None:
    """``name`` when present, else the oldest: an export saved next to a result is newer."""
    if not files:
        return None
    if name:
        for f in files:
            if pathcheck.same(f[0], Path(f[0].parent, name)):
                return f
    return min(files, key=lambda f: (f[1].st_mtime, f[0]))


def _entry(stem: str, g: _Group) -> dict[str, Any] | None:
    side = _read_sidecar(g.sidecar) if g.sidecar else None
    if side is not None:
        audio = _pick(g.audio, Path(str(side.get("path") or "")).name)
        video = _pick(g.video, Path(str(side.get("video_path") or "")).name)
        main = audio or video
        folder: Path | None = None
        if main is None and g.folder is not None:
            tracks = _folder_tracks(g.folder[0], side)
            if not tracks:
                return None
            main = tracks[0]
            folder = g.folder[0]
        if main is None:
            return None
        e: dict[str, Any] = {
            "id": stem,
            "kind": side["kind"],
            "legacy": False,
            "name": folder.name if folder is not None else main[0].name,
            "created": _num(side.get("created")) or main[1].st_mtime,
            "path": main[0],
            "video_path": video[0] if video else None,
            "duration_s": _num(side.get("duration_s")),
            "elapsed_s": _num(side.get("elapsed_s")),
            "format": side.get("format") or main[0].suffix.lstrip(".").lower(),
            "licence": licensing.read_label(side.get("licence")),
            "ai_generated": _ai_generated(side),
            "_stat": main[1],
            "_side": side,
        }
        if folder is not None:
            e["folder"] = folder
        for k in _FIELDS:
            if side.get(k) not in (None, ""):
                e[k] = side[k]
        return e
    legacy = bool(_LEGACY.match(stem))
    audio, video = _pick(g.audio), _pick(g.video)
    main = audio or video
    if main is None:
        return None
    kind = ("redub" if stem.startswith("redub_") else "speak") if legacy else ("redub" if audio is None else "speak")
    return {
        "id": stem,
        "kind": kind,
        "legacy": True,
        "external": not legacy,
        "name": main[0].name,
        "created": main[1].st_mtime,
        "path": main[0],
        "video_path": video[0] if video else None,
        "duration_s": None,
        "elapsed_s": None,
        "format": main[0].suffix.lstrip(".").lower(),
        "licence": None,
        "ai_generated": before_sidecars(main[0]) or None,
        "_stat": main[1],
    }


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _duration(path: Path, st: os.stat_result) -> float | None:
    key = (path, st.st_mtime_ns, st.st_size)
    with _dur_lock:
        if key in _durations:
            return _durations[key]
    d: float | None = None
    try:
        import soundfile as sf

        d = float(sf.info(path).duration)
    except Exception:
        try:
            d = float(media.probe(path)["duration_s"])
        except EngineError as exc:
            log.warning("could not read the length of %s: %s", path, exc.message)
    if d is not None:
        d = round(d, 3)
        with _dur_lock:
            _durations[key] = d
    return d


def _is_dialogue_mix(side: dict[str, Any] | None) -> bool:
    """Multi-speaker dialogue (multichannel or folder) needs a mono sum mix rather than playing channels averaged."""
    return bool(side and side.get("mode") == "dialogue" and len(side.get("tracks") or []) > 1)


def _is_folder_dialogue(side: dict[str, Any] | None) -> bool:
    return bool(side and (side.get("tracks_mode") == "folder" or side.get("folder")))


def _dialogue_play_dst(data: config.DataDir, path: Path, side: dict[str, Any]) -> Path:
    if _is_folder_dialogue(side):
        return data.tmp / media.PLAY_DIR / f"{path.parent.name}.wav"
    return _play_dst(data, path)


def _dialogue_mtime(path: Path, side: dict[str, Any]) -> float:
    if _is_folder_dialogue(side):
        tracks = _folder_tracks(path.parent, side)
        if tracks:
            return max(st.st_mtime for _p, st in tracks)
    return path.stat().st_mtime


def _play_cached(data: config.DataDir, path: Path, side: dict[str, Any] | None = None) -> Path | None:
    """Without decoding: the WAV itself, or its copy in tmp (emptied at every engine start) unless ``path`` was written
    again since. Multi-speaker dialogues never play raw multichannel WAVs directly."""
    if _is_dialogue_mix(side):
        assert side is not None
        dst = _dialogue_play_dst(data, path, side)
        with contextlib.suppress(OSError):
            if dst.stat().st_mtime >= _dialogue_mtime(path, side):
                return dst
        return None
    if path.name.lower().endswith(".wav"):
        return path
    dst = _play_dst(data, path)
    with contextlib.suppress(OSError):
        if dst.stat().st_mtime >= path.stat().st_mtime:
            return dst
    return None


def _mix_multichannel_wav(src: Path, dst: Path) -> Path:
    """Sum all channels of a multichannel dialogue WAV in blocks into a full-loudness mono WAV."""
    import numpy as np
    import soundfile as sf

    dated = src.stat()
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(f"{dst.name}.part-{os.getpid()}-{threading.get_ident()}.wav")
    try:
        with sf.SoundFile(src, "r") as inp, sf.SoundFile(part, "w", inp.samplerate, 1, "PCM_16", format="WAV") as out:
            if inp.comment:
                out.comment = inp.comment
            for block in inp.blocks(blocksize=65536, dtype="float32", always_2d=True):
                out.write(np.clip(block.sum(axis=1), -1.0, 1.0))
        with contextlib.suppress(OSError):
            os.utime(part, ns=(dated.st_atime_ns, dated.st_mtime_ns))
        part.replace(dst)
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
    return dst


def _mix_folder_tracks(folder: Path, side: dict[str, Any], dst: Path) -> Path:
    """Sum all speaker track files in a dialogue folder in blocks into a full-loudness mono WAV."""
    import numpy as np
    import soundfile as sf

    tracks = _folder_tracks(folder, side)
    if not tracks:
        raise EngineError("not_found", t("results.gone"))
    newest_ns = max(st.st_mtime_ns for _p, st in tracks)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(f"{dst.name}.part-{os.getpid()}-{threading.get_ident()}.wav")
    decoded_tmps: list[Path] = []
    sources: list[Path] = []
    try:
        for i, (p, _st) in enumerate(tracks):
            try:
                info = sf.info(p)
                if info.samplerate == PLAY_SR:
                    sources.append(p)
                    continue
            except Exception:
                pass
            tmp_wav = dst.with_name(f"{dst.name}.trk{i}-{os.getpid()}-{threading.get_ident()}.wav")
            media.play_wav(p, tmp_wav, PLAY_SR, channels=1)
            decoded_tmps.append(tmp_wav)
            sources.append(tmp_wav)

        with contextlib.ExitStack() as stack:
            readers = [stack.enter_context(sf.SoundFile(src, "r")) for src in sources]
            out = stack.enter_context(sf.SoundFile(part, "w", PLAY_SR, 1, "PCM_16", format="WAV"))
            comment = next((r.comment for r in readers if r.comment), "")
            if comment:
                out.comment = comment
            while True:
                blocks = [r.read(65536, dtype="float32", always_2d=True) for r in readers]
                n = max((b.shape[0] for b in blocks), default=0)
                if n == 0:
                    break
                mix = np.zeros(n, dtype=np.float32)
                for b in blocks:
                    if b.shape[0]:
                        mono = b[:, 0] if b.shape[1] == 1 else b.sum(axis=1)
                        mix[: b.shape[0]] += mono
                out.write(np.clip(mix, -1.0, 1.0))
        with contextlib.suppress(OSError):
            os.utime(part, ns=(newest_ns, newest_ns))
        part.replace(dst)
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        for tmp_wav in decoded_tmps:
            with contextlib.suppress(OSError):
                tmp_wav.unlink(missing_ok=True)
    return dst


def _play_dst(data: config.DataDir, path: Path) -> Path:
    """A file in a subfolder gets a folder of its own: every book has a ``01 Chapter 1``."""
    folder = data.tmp / media.PLAY_DIR
    if path.parent != data.outputs:
        folder /= f"{zlib.crc32(str(path.parent).encode()):08x}"
    return folder / (path.stem + ".wav")


def list_results(
    data: config.DataDir, kind: str | None = None, limit: int = LIMIT_DEFAULT, before: float | None = None
) -> dict[str, Any]:
    entries = []
    groups = _scan(data.outputs)
    for stem, g in groups.items():
        if stem.endswith("_export") and stem[: -len("_export")] in groups and not g.sidecar:
            continue  # media.export's default name for an export of that result
        e = _entry(stem, g)
        if e is None or (kind and e["kind"] != kind) or (before is not None and e["created"] >= before):
            continue
        entries.append(e)
    entries.sort(key=lambda e: (e["created"], e["id"]), reverse=True)
    page, more = entries[:limit], len(entries) > limit
    for e in page:
        st = e.pop("_stat", None)
        side = e.pop("_side", None)
        if e["duration_s"] is None and st is not None:
            e["duration_s"] = _duration(e["path"], st)
        e["path_play"] = _play_cached(data, e["path"], side)
    return {"results": page, "more": more}


@method("outputs.list")
def outputs_list(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    kind = params.get("kind")
    if kind not in (None, "", *KINDS):
        raise EngineError("bad_request", '\'kind\' must be "speak" or "redub"')
    limit = params.get("limit", LIMIT_DEFAULT)
    if limit is None:
        limit = LIMIT_DEFAULT
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise EngineError("bad_request", "'limit' must be a positive integer")
    before = params.get("before")
    if before is not None and (isinstance(before, bool) or not isinstance(before, (int, float))):
        raise EngineError("bad_request", "'before' must be a time in seconds (the 'created' of an entry)")
    return list_results(
        config.data_dir(ctx), kind or None, min(limit, LIMIT_MAX), float(before) if before is not None else None
    )


def playable(data: config.DataDir, path: Any) -> dict[str, str]:
    if not isinstance(path, str) or not path or not Path(path).is_absolute():
        raise EngineError("bad_request", "'path' must be an absolute file path")
    real = pathcheck.full(path)
    if not media._inside(real, data.outputs):
        raise EngineError("bad_request", "only results in the outputs folder can be played this way")
    side: dict[str, Any] | None = None
    target = real
    if real.is_dir():
        side_file = sidecar_path(real)
        side = _read_sidecar(side_file) if side_file.is_file() else None
        if not _is_folder_dialogue(side):
            raise EngineError("not_found", t("results.gone"))
        tracks = _folder_tracks(real, side)
        if not tracks:
            raise EngineError("not_found", t("results.gone"))
        target = tracks[0][0]
    elif real.is_file():
        side_file = _sidecar_for(real)
        if side_file.is_file():
            side = _read_sidecar(side_file)
    else:
        raise EngineError("not_found", t("results.gone"))

    if _is_dialogue_mix(side):
        assert side is not None
        cached = _play_cached(data, target, side)
        if cached:
            return {"path": path, "path_play": cached}
        dst = _dialogue_play_dst(data, target, side)
        if _is_folder_dialogue(side):
            _mix_folder_tracks(target.parent, side, dst)
        else:
            _mix_multichannel_wav(target, dst)
        return {"path": path, "path_play": dst}

    cached = _play_cached(data, target)
    if cached:
        return {"path": path, "path_play": cached if cached != real else path}
    dst = _play_dst(data, target)
    media.play_wav(target, dst, PLAY_SR)
    return {"path": path, "path_play": dst}


@method("outputs.play")
def outputs_play(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    return playable(config.data_dir(ctx), params.get("path"))
