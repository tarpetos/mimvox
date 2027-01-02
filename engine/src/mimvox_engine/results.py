"""Saved Speak and Redub results: their ``.result.json`` sidecars, ``outputs.list`` and ``outputs.play``.

``outputs.play`` always returns a WAV: the app plays WAV only.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import stat
import sys
import threading
import time
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from . import accent, config, licensing, marks, media, naming, pathcheck, paths
from .backends.omnivoice import reference_for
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
_SHA256 = re.compile(r"[0-9a-f]{64}")
# What `voice_files` and `parts.make` read of the settings.
_SETTINGS = {
    "model": str,
    "speed": int | float,
    "expressiveness": int | float,
    "quality": str,
    "native_voice": str | None,
    "converter": str | None,
    "index_rate": int | float | None,
}
TMP = r"\.[0-9a-f]{8}\.tmp"  # what `write_json` adds to the name of a file for its temporary one
_FIELDS = ("voice_id", "voice_name", "text", "language", "accent", "mode", "source_name", "to", "format")

_durations: dict[tuple[Path, int, int], float] = {}
_dur_lock = threading.Lock()


def sidecar_path(result_path: str | Path) -> Path:
    p = Path(result_path)
    return p.with_name(p.stem + SIDECAR)


def stem_of(path: Path) -> str:
    """The name of the result that the file at ``path`` belongs to: ``A.result.json`` is of ``A.wav``."""
    return path.name[: -len(SIDECAR)] if path.name.lower().endswith(SIDECAR) else path.stem


def as_listed(data: config.DataDir, files: Iterable[Path]) -> list[Path]:
    """The sounds and videos of ``files`` that are in ``outputs/`` itself, by the paths that ``outputs.list`` gives."""
    return [
        data.outputs / path.name
        for path in files
        if (path.suffix.lower().lstrip(".") in _AUDIO or media.is_video(path.name))
        and pathcheck.same(path.parent, data.outputs)
    ]


def segments(lines: Iterable[tuple[float, float, str]]) -> list[dict[str, Any]]:
    return [{"start": round(start, 3), "end": round(end, 3), "text": text} for start, end, text in lines]


def sha256(path: str | Path) -> str:
    """Blocking."""
    with Path(path).open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def voice_files(
    data: config.DataDir, voice_id: str, lang: str, settings: dict[str, Any], sure: bool = False
) -> list[Path | None]:
    """Blocking. What the voice goes in by, with ``lang`` and ``settings`` as a record holds them. ``sure``: as of
    ``reference_for``."""
    sample = data.reference(voice_id)
    if settings["native_voice"]:
        # The native clip speaks; reference.wav gives a converter the timbre or the pitch.
        clip = accent.native_refs().get(settings["native_voice"])
        used = [sample, clip.path if clip else None]
    else:
        used = [reference_for(sample, lang, sure)]
    if settings["converter"] == "rvc":
        model, index = data.rvc_model(voice_id)
        used.append(model)
        if settings["index_rate"] > 0:  # else RVC does not read the index
            used.append(index)
    return used


def fingerprint(data: config.DataDir, voice_id: str, lang: str, settings: dict[str, Any], sure: bool = True) -> str:
    """Blocking. Of what is in ``voice_files``; raises when one cannot be read."""
    used = voice_files(data, voice_id, lang, settings, sure)
    return hashlib.sha256(" ".join(map(_file_hash, used)).encode()).hexdigest()[:16]


def voice_fingerprint(data: config.DataDir, voice_id: str, lang: str, settings: dict[str, Any]) -> str | None:
    """Blocking. Of the files that Speak would take now; None when one cannot be read."""
    try:
        return fingerprint(data, voice_id, lang, settings, sure=False)
    except OSError as exc:
        log.warning("no voice fingerprint: %s", exc)
        return None


def stamps(files: Iterable[Path | None]) -> tuple[Any, ...]:
    """Blocking. They differ once one of ``files`` was replaced, even if it was put back. Only for comparing within a
    job: unlike the voice fingerprint they change with the folder."""
    return tuple((path, path and _stamp(path)) for path in files)


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns, st.st_ctime_ns  # a file that is put back may have its old mtime


def _file_hash(path: Path | None) -> str:
    """Empty for a file that is not there; as for the converter, a folder is none."""
    if path is None:
        return ""
    try:
        st = path.stat()
        return _hash_once(path, st.st_size, st.st_mtime_ns) if stat.S_ISREG(st.st_mode) else ""
    except FileNotFoundError:
        return ""


@functools.cache
def _hash_once(path: Path, _size: int, _mtime_ns: int) -> str:
    return sha256(path)


def _sidecar(path: Path, fmt: str, fields: dict[str, Any]) -> dict[str, Any]:
    """What the sidecar of the result at ``path`` holds, with what every one says beside ``fields``."""
    return {
        "version": 1,
        "created": round(time.time(), 3),
        "licence": licensing.label(licensing.number())
        if fields.get("ai_generated") and licensing.commercial()
        else None,
        **fields,
        "format": fmt,
        "path": path,
        "video_path": fields.get("video_path") or None,
    }


def speak_record(path: Path, fmt: str, digest: str, fields: dict[str, Any]) -> dict[str, Any]:
    """The sidecar of a Speak result whose file, with this ``sha256``, gets the name ``path``."""
    return {**_sidecar(path, fmt, fields), "sha256": digest}


def record(saved: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any] | None:
    """IO thread, not while ``naming.LOCK`` is held. The sidecar it wrote; None, never raising, when it could not: the
    result itself is already saved. None too for a result that was deleted since."""
    if not saved.get("path"):
        return None
    path = Path(saved["path"])
    out = _sidecar(path, saved.get("format") or path.suffix.lstrip(".").lower(), fields)
    dest = sidecar_path(path)
    if out.get("kind") == "speak":
        try:
            out["sha256"] = sha256(path)
        except OSError as exc:
            log.warning("could not hash %s: %s", path, exc)
    with naming.LOCK:
        if naming.deleted(Path(file) for file in (path, out["video_path"]) if file):
            log.info("no record for %s: it was deleted", path)
            return None
        try:
            write_new(dest, as_json(out))
        except OSError as exc:
            log.warning("could not write %s: %s", dest, exc)
            return None
    return out


def as_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=1, default=paths.json_default).encode()


def write_json(dest: Path, value: Any) -> None:
    """Blocking. ``dest`` holds all of ``value``, or what it held before when this raises or the power fails."""
    _write(dest, as_json(value), naming.replace)


def write_new(dest: Path, text: bytes) -> None:
    """Blocking, while ``naming.LOCK`` is held. As ``write_json``, for a file that is not there yet: one that another
    program has put there stays, and this raises ``FileExistsError``."""
    _write(dest, text, naming.give)


def _write(dest: Path, text: bytes, finish: Callable[[Path, Path], None]) -> None:
    tmp = dest.with_name(f"{dest.name}.{secrets.token_hex(4)}.tmp")
    file = tmp.open("xb")  # what is there already is left alone, also when this raises
    try:
        with file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        finish(tmp, dest)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def ai_generated(result_path: str | Path) -> bool:
    """Blocking. Whether the sidecar of ``result_path`` (or of the video with its name) says it is generated speech."""
    side = sidecar_path(result_path)
    found = _read_sidecar(side) if side.is_file() else None
    return found is not None and _ai_generated(found)


def made_under(result_path: str | Path) -> tuple[int, ...]:
    """Blocking. The licenses its sidecar names: none for Personal, also for a sidecar without the field."""
    side = sidecar_path(result_path)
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
    side = sidecar_path(result_path)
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
    if sidecar_path(path).is_file():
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


def _number(kind: type[int | float], text: str) -> float | None:
    """None for what no float holds: Python reads it, but the app's parser refuses the whole answer with it."""
    found = kind(text)
    return found if abs(found) <= sys.float_info.max else None


_NUMBERS = {
    "parse_int": functools.partial(_number, int),
    "parse_float": functools.partial(_number, float),
    "parse_constant": functools.partial(_number, float),  # NaN and Infinity
}


def read_json(path: Path) -> Any:
    """Blocking. None when it is damaged; raises when the system does not let it be read, and for what is no file, as a
    pipe can keep its reader waiting forever."""
    if not stat.S_ISREG(path.stat().st_mode):
        raise PermissionError(errno.EACCES, "not a file", str(path))
    try:
        return json.loads(path.read_text(encoding="utf-8"), **_NUMBERS)
    except (ValueError, RecursionError) as exc:
        log.warning("ignoring %s: %s", path, exc)
        return None


def read_sidecar(path: Path) -> dict[str, Any] | None:
    """Blocking, as ``read_json``."""
    obj = read_json(path)
    return obj if isinstance(obj, dict) and obj.get("kind") in KINDS else None


def _read_sidecar(path: Path) -> dict[str, Any] | None:
    try:
        return read_sidecar(path)
    except OSError as exc:
        log.warning("ignoring %s: %s", path, exc)
        return None


def digest(side: dict[str, Any]) -> str | None:
    """Its ``sha256``; None when it is not one."""
    found = side.get("sha256")
    return found if isinstance(found, str) and _SHA256.fullmatch(found) else None


def as_spoken(part: Any) -> bool:
    """One of ``segments`` that holds how it was spoken. Its ``voice`` can be missing."""
    return (
        isinstance(part, dict)
        and isinstance(part.get("text"), str)
        and part.get("style", "") in (None, *marks.STYLES)
        and part.get("speed", "") in (None, *marks.SPEEDS)
        and isinstance(part.get("voice", ""), str)
    )


def _as_written(part: dict[str, Any]) -> bool:
    original = part.get("original")
    in_pieces = "pieces" not in part or marks.as_written(marks.as_pieces(part["pieces"]) or []) == original
    return isinstance(original, str) and in_pieces


def in_order(made: list[dict[str, Any]]) -> bool:
    """Every one of ``segments`` says where it is in the sound: after the one before it."""
    places = [0]
    for part in made:
        samples = part.get("samples")
        if not isinstance(samples, list) or [type(at) for at in samples] != [int, int]:
            return False
        places += samples
    return places == sorted(places)


def _whole(side: dict[str, Any]) -> bool:
    """It holds what the ``parts.*`` methods read."""
    settings, made = side["settings"], side.get("segments")
    return (
        digest(side) is not None
        and all(isinstance(side.get(key), str) for key in ("voice_id", "language"))
        and isinstance(settings, dict)
        and all(key in settings and isinstance(settings[key], kind) for key, kind in _SETTINGS.items())
        and not any(isinstance(settings[key], bool) for key in _SETTINGS)
        and (settings["converter"] != "rvc" or settings["index_rate"] is not None)
        and isinstance(made, list)
        and bool(made)
        and all(as_spoken(part) and _as_written(part) for part in made)
        and in_order(made)
    )


def opens(side: dict[str, Any] | None) -> str:
    """``ok``, or why the Speak result with this sidecar does not open as parts."""
    if side is None or side["kind"] != "speak":
        return "no_record"
    if side.get("settings") is None:
        return "old_record"
    return "ok" if _whole(side) else "no_record"


def as_parts(side: dict[str, Any] | None) -> dict[str, str]:
    """What ``outputs.list`` and ``tts.done`` say of the parts of a Speak result."""
    found = {"parts": opens(side)}
    if side and (named := digest(side)):
        found["sha256"] = named
    return found


def count_parts(side: dict[str, Any]) -> int:
    return len(side["segments"]) if isinstance(side.get("segments"), list) else 0


def made_again(side: dict[str, Any]) -> dict[str, int] | None:
    """How many ``parts`` of another result were new takes when this one was saved from them, and ``of`` how many. The
    app reads both as 32 bits."""
    found = side.get("made_again")
    if not isinstance(found, dict):
        return None
    parts, of = found.get("parts"), found.get("of")
    return {"parts": parts, "of": of} if type(parts) is type(of) is int and 1 <= parts <= of < 2**32 else None


def on_card(side: dict[str, Any]) -> dict[str, str]:
    """``as_parts`` in the mode of the engine, by the license in the sidecar alone."""
    found = as_parts(side)
    if found["parts"] == "ok" and licensing.commercial() and not licensing.read_label(side.get("licence")):
        found["parts"] = "personal_file"
    return found


class _Group:
    def __init__(self) -> None:
        self.audio: list[tuple[Path, os.stat_result]] = []
        self.video: list[tuple[Path, os.stat_result]] = []
        self.sidecar: Path | None = None


def _scan(outputs: Path) -> dict[str, _Group]:
    try:
        return _grouped(outputs.iterdir())
    except FileNotFoundError:
        return {}


def _grouped(files: Iterable[Path]) -> dict[str, _Group]:
    groups: dict[str, _Group] = {}
    for e in files:
        name = e.name
        if name.startswith(".") or name.endswith(".tmp") or ".part" in name:
            continue
        try:
            if not e.is_file():
                continue
            st = e.stat()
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


def _pick(files: list[tuple[Path, os.stat_result]], name: str | None = None) -> tuple[Path, os.stat_result] | None:
    """``name`` when present, else the oldest: an export saved next to a result is newer."""
    if not files:
        return None
    if name:
        with contextlib.suppress(ValueError):  # a name that no file can have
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
        return _recorded(stem, side, main, video[0] if video else None) if main else None
    legacy = bool(_LEGACY.match(stem))
    audio, video = _pick(g.audio), _pick(g.video)
    main = audio or video
    if main is None:
        return None
    kind = ("redub" if stem.startswith("redub_") else "speak") if legacy else ("redub" if audio is None else "speak")
    e = {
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
    if kind == "speak":
        e.update(as_parts(None))
    return e


def _recorded(stem: str, side: dict[str, Any], main: tuple[Path, os.stat_result], video: Path | None) -> dict[str, Any]:
    """The entry of a result with a sidecar. ``main``: its sound, or its video without one."""
    e: dict[str, Any] = {
        "id": stem,
        "kind": side["kind"],
        "legacy": False,
        "name": main[0].name,
        "created": _num(side.get("created")) or main[1].st_mtime,
        "path": main[0],
        "video_path": video,
        "duration_s": _num(side.get("duration_s")),
        "elapsed_s": _num(side.get("elapsed_s")),
        "format": main[0].suffix.lstrip(".").lower(),
        "licence": licensing.read_label(side.get("licence")),
        "ai_generated": _ai_generated(side),
        "_stat": main[1],
    }
    for k in _FIELDS:
        if isinstance(side.get(k), str) and side[k]:
            e[k] = side[k]
    if e["kind"] == "speak":
        e.update(on_card(side))
        e["_parts"] = count_parts(side)
        if again := made_again(side):
            e["made_again"] = again
        if main[0].is_symlink():  # two names would share what is kept for one file
            e["parts"] = "no_record"
    return e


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


def _play_cached(data: config.DataDir, path: Path) -> Path | None:
    """Without decoding: the WAV itself, or its copy in tmp (emptied at every engine start) unless ``path`` was written
    again since."""
    if path.name.lower().endswith(".wav"):
        return path
    dst = _play_dst(data, path)
    with contextlib.suppress(OSError):
        if dst.stat().st_mtime >= path.stat().st_mtime:
            return dst
    return None


def _play_dst(data: config.DataDir, path: Path) -> Path:
    """A file in a subfolder gets a folder of its own: every book has a ``01 Chapter 1``."""
    folder = data.tmp / media.PLAY_DIR
    if path.parent != data.outputs:
        folder /= f"{zlib.crc32(str(path.parent).encode()):08x}"
    return folder / (path.stem + ".wav")


def _page(data: config.DataDir, page: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The entries of ``page`` with what is looked up only for those that are answered."""
    from . import parts

    for e in page:
        st = e.pop("_stat", None)
        if e["duration_s"] is None and st is not None:
            e["duration_s"] = _duration(e["path"], st)
        e["path_play"] = _play_cached(data, e["path"])
    parts.count_takes(data, [e for e in page if e["kind"] == "speak"])
    return page


def just_saved(data: config.DataDir, path: Path, side: dict[str, Any]) -> dict[str, Any]:
    """The entry of ``outputs.list`` for the Speak result at ``path``, whose sidecar holds ``side``. Opens neither."""
    return _page(data, [_recorded(path.stem, side, (path, path.stat()), None)])[0]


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
    return {"results": _page(data, entries[:limit]), "more": len(entries) > limit}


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


def away(data: config.DataDir) -> EngineError:
    """For a result that is not there because its folder is not, as when that is on a drive that was taken out."""
    return EngineError("not_ready", t("results.gone"), f"no file in {data.outputs}", reason=pathcheck.MISSING)


def in_outputs(data: config.DataDir, path: Any) -> Path:
    """The full path of a request's ``path``; ``bad_request`` for one outside the results folder. Raises when the system
    does not let that folder be looked at."""
    if not isinstance(path, str) or not path or not Path(path).is_absolute():
        raise EngineError("bad_request", "'path' must be an absolute file path")
    real = pathcheck.full(path)
    if not media._inside(real, data.outputs):
        try:
            data.outputs.stat()  # `_inside` also says no to a folder that cannot be looked at
        except FileNotFoundError:
            raise away(data) from None
        raise EngineError("bad_request", "'path' must be a result in the outputs folder")
    return real


def playable(data: config.DataDir, path: Any) -> dict[str, str]:
    real = in_outputs(data, path)
    if not real.is_file():
        raise EngineError("not_found", t("results.gone"))
    cached = _play_cached(data, real)
    if cached:
        return {"path": path, "path_play": cached if cached != real else path}
    dst = _play_dst(data, real)
    media.play_wav(real, dst, PLAY_SR)
    return {"path": path, "path_play": dst}


@method("outputs.play")
def outputs_play(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    return playable(config.data_dir(ctx), params.get("path"))
