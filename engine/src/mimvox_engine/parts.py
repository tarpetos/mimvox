"""The parts of a Speak result, for the app only: the HTTP API and MCP refuse the ``parts.*`` methods."""

from __future__ import annotations

import asyncio
import collections
import contextlib
import dataclasses
import errno
import functools
import hashlib
import io
import itertools
import json
import logging
import os
import re
import secrets
import shutil
import stat
import threading
import time
from collections.abc import Callable, Collection, Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import soundfile as sf

from . import (
    accent,
    aio,
    audio_util,
    backends,
    components,
    config,
    joined,
    licensing,
    marks,
    media,
    naming,
    pathcheck,
    results,
    rvc,
    tts,
    voices,
    zsvc,
)
from .dataset import store
from .i18n import t
from .registry import EngineError, failure, method, system_error

log = logging.getLogger("mimvox.parts")

STATE = "state.json"
_TAKE = re.compile(r"take-[0-9a-f]{16}\.wav")
# Every name that the engine gives to a file in the folder of a result, `audio_util.write_wav` with `.part-` too: it
# deletes no other one.
_WRITTEN = re.compile(rf"{re.escape(STATE)}({results.TMP})?|{_TAKE.pattern}(\.part-\d+)?")
# The name that `naming.take` gives. A result that the user renamed can have one that Windows lets no folder have,
# as `Voice.` or `aux`.
_GIVEN = re.compile(r"\d{8}_\d{6}(_\d+)?")
_NEW = re.compile(rf"{_GIVEN.pattern}\.[a-z0-9]+")  # the file of a result by such a name
_RENAMED = ".takes"
_LAST_TAKE = 2**32 - 1  # the app reads the number of a take as 32 bits
_NOTHING_TO_SAY = "nothing_to_say"  # in the state and in `parts.skipped`
_LOCKS: dict[str, threading.Lock] = {}
_COUNTS = itertools.count(1)
_TRACK = re.compile(r"parts-[0-9a-f]{16}\.wav")  # of `parts.play`
_TRACKS = threading.Lock()  # held while one is written and others are deleted
_LAST_TRACKS: collections.deque[str] = collections.deque(maxlen=2)  # of two requests at once either can end first


def _voice_changed(data: config.DataDir, record: dict[str, Any]) -> bool:
    now = results.voice_fingerprint(data, record["voice_id"], record["language"], record["settings"])
    return now is None or any(part.get("voice") != now for part in record["segments"])


def _is_another(data: config.DataDir, meta: dict[str, Any], record: dict[str, Any]) -> bool:
    """Blocking. The voice with ``meta`` was created at another time than the one that spoke, and is not the same one
    imported again: an id is given again once its voice is deleted. Raises when it cannot tell."""
    now, then = meta.get("created"), record.get("voice_created")
    if not isinstance(now, str) or not isinstance(then, str) or now == then:
        return False
    files = results.fingerprint(data, record["voice_id"], record["language"], record["settings"])
    return files not in [part.get("voice") for part in record["segments"]]


def _holds_a_file(folder: Iterable[Path]) -> bool:
    """An ``outputs/`` that holds none may only stand in for a drive that is away. A save makes its own file there."""
    return any(path.is_file(follow_symlinks=False) and not naming.is_temporary(path) for path in folder)


def _gone(data: config.DataDir) -> EngineError:
    """For a file that is not there. The app forgets the result after ``result_gone``, so that needs to be sure."""
    try:
        there = _holds_a_file(data.outputs.iterdir())
    except FileNotFoundError:
        there = False
    return EngineError("not_found", t("results.gone"), reason="result_gone") if there else results.away(data)


def _changed() -> EngineError:
    return EngineError("bad_request", t("parts.changed"), reason="result_changed")


@contextlib.contextmanager
def _reading(data: config.DataDir) -> Iterator[None]:
    """Around what reads the file of a result."""
    try:
        yield
    except FileNotFoundError:
        raise _gone(data) from None
    except OSError as exc:
        detail = f"{type(exc).__name__}: {exc}"
        raise system_error(exc) or EngineError("bad_request", t("media.unreadable_audio"), detail) from exc


def _sha256(data: config.DataDir, path: Path) -> str:
    with _reading(data):
        return results.sha256(path)


def _named(data: config.DataDir, params: dict[str, Any]) -> tuple[Path, str]:
    """The ``path`` and the ``sha256`` by which a request names a result."""
    path, sha256 = results.in_outputs(data, params.get("path")), params.get("sha256")
    if not pathcheck.same(path.parent, data.outputs):
        raise EngineError("bad_request", "'path' must be a result in the outputs folder, not in a folder of it")
    if not isinstance(sha256, str) or not sha256:
        raise EngineError("bad_request", "'sha256' must be that of the result")
    if Path(params["path"]).is_symlink():  # `path` is that of the file it leads to, which has parts of its own
        raise _without_parts("no_record")
    return path, sha256


def _without_parts(why: str) -> EngineError:
    """``why``: as ``parts`` of ``outputs.list`` says it."""
    said = {
        "no_record": t("parts.no_record"),
        "old_record": t("parts.old_record"),
        "personal_takes": t("parts.personal_takes"),
    }
    return EngineError("bad_request", said[why], reason=why)


def _check_file(data: config.DataDir, path: Path) -> None:
    try:
        found = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        raise _gone(data) from None
    if not stat.S_ISREG(found.st_mode):
        raise _without_parts("no_record")


def _record(data: config.DataDir, path: Path) -> dict[str, Any] | None:
    """The record of the result at ``path``, None when it is damaged. Refused when the result is gone, and when only its
    record is."""
    _check_file(data, path)
    try:
        return results.read_sidecar(results.sidecar_path(path))
    except FileNotFoundError:
        _check_file(data, path)  # it can have gone since, with its drive or by itself
        raise _without_parts("no_record") from None


def _tag(path: Path, record: dict[str, Any]) -> str:
    """The tag of the file of a result, or the one that its record tells when it has none that can be read."""
    return media.own_tag(path) or audio_util.ai_tag(joined.claimed(record))


def _whole_record(data: config.DataDir, path: Path) -> dict[str, Any]:
    """The record of the result at ``path``; refused when it does not open as parts."""
    record = _record(data, path)
    why = results.opens(record)
    if why != "ok":
        raise _without_parts(why)
    assert record is not None
    return {**record, "segments": _with_whole_warnings(record["segments"])}


def _with_whole_warnings(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``segments`` without an ``unsaid`` that is not true, which counts as none."""
    return [{key: value for key, value in part.items() if key != "unsaid" or value is True} for part in segments]


def _opened(data: config.DataDir, path: Path, sha256: str) -> dict[str, Any]:
    """Blocking, reads the whole file. The record of the result of ``sha256`` at ``path``; refused when it does not open
    as parts, when its file or its record is another one by now, and in Commercial mode when it was made without a
    license."""
    record = _whole_record(data, path)
    commercial = licensing.commercial()
    before = results.stamps([path]) if commercial else None
    tag = _tag(path, record) if commercial else None
    changed = record["sha256"] != sha256 or _sha256(data, path) != sha256
    # The hash alone does not tell that another file was there for the tag.
    if changed or (commercial and results.stamps([path]) != before):
        raise _changed()
    licensing.check_tags([tag])
    return record


def asked_result(data: config.DataDir, params: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    """Blocking, as ``_opened``. The result that a request names by ``path`` and ``sha256``, and its record."""
    path, sha256 = _named(data, params)
    return path, _opened(data, path, sha256)


def _lock(stem: str) -> threading.Lock:
    """Held by whatever reads or changes what is kept for the result of this name."""
    # Where case does not tell names apart, two of these names are one folder.
    return _LOCKS.setdefault(stem.casefold(), threading.Lock())


def _folder_name(stem: str) -> str:
    return stem if _GIVEN.fullmatch(stem) else stem + _RENAMED


def _folder(data: config.DataDir, stem: str) -> Path:
    """Where the engine keeps what belongs to the result of this name."""
    return data.takes / _folder_name(stem)


class Kept(NamedTuple):
    """What is kept for a result."""

    parts: dict[str, dict[str, Any]]  # by the number of each
    answers: dict[str, dict[str, Any]]  # of ``parts.make``, by the id of each request for a part
    saving: dict[str, Any] | None = None  # as of ``_saving``


def _state(folder: Path) -> tuple[str | None, Kept]:
    """What is kept in ``folder``, without what is damaged, and the ``sha256`` of its result; None when nothing says it.
    Raises when the state cannot be read, and when a link or a special file has its place."""
    path = folder / STATE
    try:
        if not _real(folder) or path.is_symlink():
            raise PermissionError(errno.EACCES, "a link or a special file", str(path))
        state = results.read_json(path)
    except FileNotFoundError:
        takes = folder.parent
        if takes.exists(follow_symlinks=False) and not takes.exists():  # a link to a drive that is away
            raise
        return None, Kept({}, {})
    whose = results.digest(state) if isinstance(state, dict) else None
    if whose is None:
        return None, Kept({}, {})
    parts, answers, saving = (found if isinstance(found := state.get(key), dict) else {} for key in Kept._fields)
    whole = {part: _whole_part(kept) for part, kept in parts.items() if part.isdecimal()}
    return whose, Kept(
        {part: kept for part, kept in whole.items() if kept},
        {request: answer for request, found in answers.items() if _storable(request) and (answer := _answer(found))},
        _saving(saving),
    )


def _saving(noted: dict[str, Any]) -> dict[str, Any] | None:
    """What a save notes of its new result: the name of the ``file``, what ``_sound`` says of it, and the sha256 of the
    ``record`` as it is written. None too when it is damaged."""
    found = {key: noted.get(key) for key in ("file", "sha256", "size", "time", "record")}
    whole = (
        isinstance(found["file"], str)
        and _NEW.fullmatch(found["file"])
        and all(results.digest({"sha256": found[key]}) for key in ("sha256", "record"))
        and type(found["size"]) is type(found["time"]) is int
    )
    return found if whole else None


def _kept(folder: Path, sha256: str) -> Kept:
    """As ``_state``, for the result of ``sha256``. What is kept for an older result of its name is deleted."""
    whose, kept = _state(folder)
    if whose in (None, sha256):
        return kept
    _drop(folder)
    return Kept({}, {})


def _kept_now(data: config.DataDir, stem: str, sha256: str) -> Kept:
    """Blocking, while the lock of the result is held, but not ``naming.LOCK``: it can read a whole new result. As
    ``_kept``, after a save that was cut off is ended. Whoever answers or changes something reads by this."""
    folder = _folder(data, stem)
    return _settle(data, folder, sha256, _kept(folder, sha256))


def _new_takes(kept: Kept, parts: int) -> list[list[dict[str, Any]]]:
    """Of each of the ``parts`` of a result that has some."""
    numbers = map(str, range(1, parts + 1))
    return [kept.parts[number]["takes"] for number in numbers if "takes" in kept.parts.get(number, {})]


def _personal(kept: Kept | None, parts: int) -> bool:
    """Commercial mode takes no result with a new take that was made without a license, chosen or not. When what is kept
    cannot be read (None), nothing says that there is none."""
    if not licensing.commercial():
        return False
    takes = itertools.chain.from_iterable(_new_takes(kept, parts)) if kept else [{}]
    return not all(licensing.numbers(take.get("licence")) for take in takes)


def _check_takes(kept: Kept | None, parts: int) -> None:
    if _personal(kept, parts):
        raise _without_parts("personal_takes")


def _kept_to_open(data: config.DataDir, path: Path, record: dict[str, Any]) -> Kept:
    """As ``_kept_now``, for a result that opens or plays, which a state that cannot be read does not stop in Personal
    mode. A save that can be neither ended nor undone now does: its takes can be back the next time."""
    folder, kept = _folder(data, path.stem), None
    try:
        kept = _kept(folder, record["sha256"])
    except OSError as exc:
        log.warning("could not read what is kept for %s: %s", path, exc)
    if kept:
        kept = _settle(data, folder, record["sha256"], kept)
    _check_takes(kept, len(record["segments"]))
    return kept or Kept({}, {})


def _looked_at(data: config.DataDir, folder: Path, sha256: str | None) -> Kept | None:
    """As ``_kept_now``, but never raises and changes nothing. None when the state cannot be read. Nothing is kept any
    more once a new result has its name: its record is there before, so its sound need not be read."""
    try:
        whose, kept = _state(folder)
        if whose != sha256 or (kept.saving and _is_there(data, kept.saving)):
            return Kept({}, {})
        return kept
    except OSError as exc:
        log.warning("could not read what is kept in %s: %s", folder, exc)
        return None


def _on_card(opens: str, kept: Kept | None, parts: int) -> dict[str, Any]:
    """The ``parts`` and the ``takes`` of a result. ``opens``: what ``results.on_card`` says of it without its takes."""
    closed = opens == "ok" and _personal(kept, parts)
    return {"parts": "personal_takes" if closed else opens, "takes": len(_new_takes(kept, parts)) if kept else 0}


def _counted(record: dict[str, Any], kept: Kept | None) -> dict[str, Any]:
    """What every answer and event says of a result, while its lock is held since the state was read: then the higher
    number is that of the newer state, whichever reaches the app first."""
    said = _on_card(results.on_card(record)["parts"], kept, results.count_parts(record))
    return {**said, "counted": next(_COUNTS)}


def count_takes(data: config.DataDir, entries: Iterable[dict[str, Any]]) -> None:
    """Blocking, never raises. Adds ``takes`` to these Speak entries of ``outputs.list``, and to ``parts`` whether they
    close it. Without the locks: they can be held as long as a whole file is read, and a state is always a whole one."""
    there: set[str] = set()
    without: Kept | None = Kept({}, {})
    try:
        there = {folder.name.casefold() for folder in data.takes.iterdir()}
    except OSError as exc:
        if not isinstance(exc, FileNotFoundError) or data.takes.exists(follow_symlinks=False):
            log.warning("could not look into %s: %s", data.takes, exc)
            without = None
    for entry in entries:
        folder, parts = _folder(data, entry["id"]), entry.pop("_parts", 0)
        kept = _looked_at(data, folder, entry.get("sha256")) if folder.name.casefold() in there else without
        entry.update(_on_card(entry["parts"], kept, parts))


def _whole_part(kept: Any) -> dict[str, Any]:
    """What the state holds of a part, without what is damaged. In the place of a chosen take that is damaged comes the
    one before it, as when it is deleted."""
    if not isinstance(kept, dict):
        return {}
    takes, chosen = kept.get("takes"), kept.get("chosen")
    takes = [take for take in takes if _is_take(take)] if isinstance(takes, list) else []
    takes = [{**take, "segments": _with_whole_warnings(take["segments"])} for take in takes]
    takes = [take for at, take in enumerate(takes) if all(take["take"] != other["take"] for other in takes[:at])]
    before = [take["take"] for take in takes if type(chosen) is int and take["take"] <= chosen]
    found = {"edit": _edit(kept.get("edit")), "takes": takes, "chosen": max(before, default=None)}
    return {key: value for key, value in found.items() if value}


def _is_take(kept: Any) -> bool:
    if _edit(kept) is None or not isinstance(kept.get("file"), str) or not isinstance(kept.get("segments"), list):
        return False
    return (
        _is_number(kept.get("take"))
        and _TAKE.fullmatch(kept["file"]) is not None
        and results.digest(kept) is not None
        and bool(kept["segments"])
        and all(results.as_spoken(piece) for piece in kept["segments"])
        and _storable(kept)
    )


def _is_number(take: Any) -> bool:
    return type(take) is int and 1 < take <= _LAST_TAKE


def _answer(kept: Any) -> dict[str, Any] | None:
    """An answer of ``parts.make``: the take of a part, or the code that says why it got none. None when that is
    damaged, and for part 0 when only the part is."""
    if not isinstance(kept, dict):
        return None
    part = kept["part"] if type(kept.get("part")) is int else 0
    if _is_number(kept.get("take")):
        return {"part": part, "take": kept["take"]}
    if "take" not in kept and kept.get("code") == _NOTHING_TO_SAY:
        return {"part": part, "code": _NOTHING_TO_SAY}
    return None


def _told(request: str, kept: Kept) -> dict[str, Any]:
    """An answer of ``parts.make`` as the app gets it."""
    answer = kept.answers[request]
    if "take" not in answer:
        return {"id": request, **answer, "message": t("tts.nothing_to_say")}
    takes = kept.parts.get(str(answer["part"]), {}).get("takes", ())  # the take can be deleted
    speech = next((_speech(take) for take in takes if take["take"] == answer["take"]), {})
    return {"id": request, **answer, **speech}


def _real(folder: Path) -> bool:
    """Not a link or a junction, by which the engine would write and delete elsewhere."""
    return stat.S_ISDIR(folder.lstat().st_mode) and not folder.is_junction()


def _drop(folder: Path, but: Collection[str] = ()) -> None:
    """Deletes what the engine wrote, except the files named in ``but``, and the folder when it holds nothing else.
    Never raises: the next look at a result of that name, or the next start, tries what stays again."""
    with contextlib.suppress(OSError):
        if not _real(folder):
            return
        for path in folder.iterdir():
            if path.name not in but and _WRITTEN.fullmatch(path.name) and path.is_file(follow_symlinks=False):
                with contextlib.suppress(OSError):
                    path.unlink()
        folder.rmdir()


def _drop_saved(folder: Path) -> None:
    """As ``_drop``, once a new result has its name. The state goes last: by its note ``_settle`` does this again."""
    _drop(folder, {STATE})
    with contextlib.suppress(OSError):
        naming.delete(folder / STATE)
    _drop(folder)


def _drop_lost(folders: Iterable[Path], outputs: Iterable[Path]) -> None:
    """Drops those of ``folders`` whose result has lost its file or its record: they are not both in ``outputs``."""
    # By their names alone: a file that cannot be read for a moment is not gone.
    names = [Path(path.name.casefold()) for path in outputs]
    files = {name.stem for name in names if name.suffix.lstrip(".") in results._AUDIO}
    records = {name.name.removesuffix(results.SIDECAR) for name in names if name.name.endswith(results.SIDECAR)}
    there = {_folder_name(stem) for stem in files & records}
    for folder in folders:
        if folder.name.casefold() not in there:
            _drop(folder)


@contextlib.contextmanager
def deleting(data: config.DataDir, paths: Iterable[Path], deleted: Iterable[Path]) -> Iterator[None]:
    """Nothing is kept for the results at ``paths`` while the caller deletes them. What was is deleted after them, but
    not while their drive may only be away; when the caller fails, only that of those that are gone by then.
    ``deleted``: the files that the caller has deleted so far, by the names that the folder had."""
    own = {path.parent for path in paths if pathcheck.same(path.parent, data.outputs)}

    def stems(files: Iterable[Path]) -> set[str]:
        return {results.stem_of(path) for path in files if path.parent in own}

    with contextlib.ExitStack() as held:
        # In one order, or two requests could wait for each other.
        for stem in sorted({stem.casefold() for stem in stems(paths)}):
            held.enter_context(_lock(stem))
        held.enter_context(naming.LOCK)
        there: list[Path] = []
        with contextlib.suppress(OSError):
            there = _listed(data)
        try:
            yield
        except BaseException:
            if there:
                # Not by a look at the folder now: the caller can have failed as its drive went away.
                gone = {path.name for path in deleted if path.parent in own}
                folders = [_folder(data, stem) for stem in stems([*paths, *deleted])]
                _drop_lost(folders, [path for path in there if path.name not in gone])
            raise
        for stem in stems([*paths, *deleted] if there else deleted):
            _drop(_folder(data, stem))


def _listed(data: config.DataDir) -> list[Path]:
    """What is in ``outputs/``, or nothing while that may only stand in for a drive that is away."""
    outputs = list(data.outputs.iterdir())
    return outputs if _holds_a_file(outputs) else []


def _settle(data: config.DataDir, folder: Path, sha256: str, kept: Kept) -> Kept:
    """Blocking. Ends a ``parts.save`` that was cut off as its new result got its name: that one stays when it is whole,
    and what is in ``folder`` goes, or the other way around. What another program put there by that name stays.
    ``sha256``, ``kept``: as of ``_state``. Gives what is kept from now on, or raises when it cannot tell or cannot undo
    the save: then nothing may be written there, as it would go with the rest."""
    if kept.saving is None:
        return kept
    path = data.outputs / kept.saving["file"]
    sound = _sound(path)
    with naming.LOCK:
        its_own = _is_record(path, kept.saving)
        if its_own and sound and sound["sha256"] == kept.saving["sha256"] and _size_and_time(path) == _stamp(sound):
            _drop_saved(folder)
            return Kept({}, {})  # a state that could not go yet is replaced as a whole by the next one
        if its_own:
            results.sidecar_path(path).unlink(missing_ok=True)
    kept = Kept(_with_sounds(folder, kept.parts), kept.answers)
    _keep(folder, sha256, kept)
    return kept


def _with_sounds(folder: Path, parts: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """``parts`` without the takes that lost their sounds, as when the user deletes a new result whose save could not
    delete the state."""
    there = {path.name for path in folder.iterdir()}
    whole = {
        part: _whole_part({**kept, "takes": [take for take in kept.get("takes", ()) if take["file"] in there]})
        for part, kept in parts.items()
    }
    return {part: kept for part, kept in whole.items() if kept}


def _sound(path: Path, sync: bool = False) -> dict[str, Any] | None:
    """Blocking, reads the whole file. Its ``sha256``, with the ``size`` and the ``time`` that it had meanwhile. None
    when it is no file or changes while it is read; raises when it cannot be read. ``sync``: a power failure does not
    take it anymore."""
    try:
        if _size_and_time(path) is None:
            return None
        with path.open("r+b" if sync else "rb") as file:
            if sync:
                os.fsync(file.fileno())
            before = os.fstat(file.fileno())
            digest = hashlib.file_digest(file, "sha256").hexdigest()
            after = os.fstat(file.fileno())
    except FileNotFoundError:
        return None
    found = {"sha256": digest, "size": after.st_size, "time": after.st_mtime_ns}
    return found if _stamp(found) == (before.st_size, before.st_mtime_ns) else None


def _stamp(sound: dict[str, Any]) -> tuple[int, int]:
    """As ``_size_and_time``, of what ``_sound`` says of a file."""
    return sound["size"], sound["time"]


def _size_and_time(path: Path) -> tuple[int, int] | None:
    """None for what is no file."""
    try:
        found = path.lstat()
    except FileNotFoundError:
        return None
    return (found.st_size, found.st_mtime_ns) if stat.S_ISREG(found.st_mode) else None


def _is_record(path: Path, saving: dict[str, Any]) -> bool:
    """Blocking. Whether the record beside ``path`` is still the one that the save wrote. Raises when it cannot tell."""
    side = results.sidecar_path(path)
    try:
        return _size_and_time(side) is not None and hashlib.sha256(side.read_bytes()).hexdigest() == saving["record"]
    except FileNotFoundError:
        return False


def _is_there(data: config.DataDir, saving: dict[str, Any]) -> bool:
    """Blocking. Whether the new result of a save is there as it was written. Its sound is not read."""
    path = data.outputs / saving["file"]
    return _size_and_time(path) == _stamp(saving) and _is_record(path, saving)


def sweep(data: config.DataDir) -> None:
    """Blocking, never raises, before the first request. Ends what was cut off while it was saved, and deletes what is
    kept for results that are gone."""
    try:
        found = [(folder, folder.name.casefold()) for folder in data.takes.iterdir()]
        folders = [folder for folder, name in found if _GIVEN.fullmatch(name) or name.endswith(_RENAMED)]
        if outputs := _listed(data):
            for folder in folders:
                try:
                    whose, kept = _state(folder)
                    if whose is not None:
                        _settle(data, folder, whose, kept)
                except OSError as exc:  # the next start tries again
                    log.warning("could not end the saving of %s: %s", folder, exc)
            _drop_lost(folders, outputs)
    except FileNotFoundError:
        return
    except OSError as exc:
        log.warning("could not look for results that are gone: %s", exc)


def _keep(folder: Path, sha256: str, kept: Kept) -> None:
    if any(kept):
        folder.mkdir(parents=True, exist_ok=True)
        state = {"sha256": sha256, **{key: value for key, value in kept._asdict().items() if value}}
        results.write_json(folder / STATE, state)
        _drop(folder, {STATE, *(take["file"] for part in kept.parts.values() for take in part.get("takes", ()))})
    else:
        (folder / STATE).unlink(missing_ok=True)
        _drop(folder)


@method("parts.open")
def parts_open(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    path, sha256 = _named(data, params)
    with _lock(path.stem):
        record = _opened(data, path, sha256)
        found = _kept_to_open(data, path, record)
        kept, numbers = found.parts, range(1, len(record["segments"]) + 1)
        said = _counted(record, found)
    model = backends.by_name(record["settings"]["model"])
    return {
        **_card(params, said),
        "parts": "ok",
        "record": {key: value for key, value in record.items() if key != "voice_created"},
        "voice_changed": _voice_changed(data, record),
        **_cannot_make(ctx.runtime, data, record),
        **({"marks": [mark for mark in marks.ALL if mark in model.marks]} if model else {}),
        "state": [{"part": number, **_shown(kept[str(number)])} for number in numbers if str(number) in kept],
        "answers": [_told(request, found) for request, answer in found.answers.items() if answer["part"] in numbers],
    }


def _cannot_make(runtime: dict[str, Any], data: config.DataDir, record: dict[str, Any]) -> dict[str, Any]:
    try:
        missing = _missing(runtime, data, record, _speaker(data, record))
    except Exception as exc:  # the parts open and play nevertheless, and `parts.make` says what is wrong
        log.warning("cannot tell whether new takes can be made: %s", exc)
        return {}
    return {"cannot_make": missing.payload()} if missing else {}


def _shown(kept: dict[str, Any]) -> dict[str, Any]:
    """What is kept of a part, without what only the engine needs of its takes."""
    if "takes" not in kept:
        return kept
    takes = [
        {
            "take": take["take"],
            **(_edit(take) or {}),
            "licence": licensing.read_label(take.get("licence")),
            "played": _is_played(take),
            **_speech(take),
        }
        for take in kept["takes"]
    ]
    return {**kept, "takes": takes}


def _speech(take: dict[str, Any]) -> dict[str, Any]:
    """How long a take is, unless that is damaged, and ``unsaid`` when words may be missing in one of its pieces."""
    length = _length(take)
    return {
        **({} if length is None else {"duration_s": round(length / audio_util.OUT_SR, 3)}),
        **({"unsaid": True} if any("unsaid" in piece for piece in take["segments"]) else {}),
    }


def _length(take: dict[str, Any]) -> int | None:
    """In samples, as its pieces say it; None when they do not lie one after another from its start."""
    pieces = take["segments"]
    whole = results.in_order(pieces) and pieces[0]["samples"][0] == 0
    return pieces[-1]["samples"][1] if whole else None


def _is_played(take: dict[str, Any]) -> bool:
    return take.get("played") is True


def _still_there(data: config.DataDir, path: Path, sha256: str) -> dict[str, Any]:
    """The record of a result, by which file and record are still those of ``sha256``. The sound is not read."""
    record = _record(data, path)
    if record is None or record.get("sha256") != sha256:
        raise _changed()
    return record


def _edit(given: Any) -> dict[str, Any] | None:
    """An unmade edit as the state holds it; None when ``given`` is not one."""
    if not isinstance(given, dict):
        return None
    text, pieces = given.get("text"), given.get("pieces")
    if not isinstance(text, str) or not text or text != text.strip():
        return None
    edit: dict[str, Any] = {"text": text}
    if pieces is not None:
        edit["pieces"] = marks.as_pieces(pieces)
        if not edit["pieces"] or marks.as_written(edit["pieces"]) != text:
            return None
    return edit if _storable(edit) else None


def _storable(value: Any) -> bool:
    """Without half a surrogate pair, which JSON can hold and the state cannot."""
    try:
        json.dumps(value, ensure_ascii=False).encode()
    except UnicodeEncodeError:
        return False
    return True


def _part(params: dict[str, Any], record: dict[str, Any]) -> str:
    """The part that a request is about, as the state names it."""
    part, made = params.get("part"), record.get("segments")
    if type(part) is not int or part < 1 or (isinstance(made, list) and part > len(made)):
        raise EngineError("bad_request", "'part' must be the number of a part of the result, from 1")
    return str(part)


def _noted(params: dict[str, Any]) -> dict[str, Any]:
    """What a note says of a part: its unmade ``edit``, None for none anymore, or the number of its ``chosen`` take or
    of one that was ``played``."""
    noted = {key: params[key] for key in ("edit", "chosen", "played") if key in params}
    if len(noted) != 1:
        raise EngineError("bad_request", "a note must hold exactly one of 'edit', 'chosen' and 'played'")
    if "played" in noted and (type(noted["played"]) is not int or noted["played"] < 1):
        raise EngineError("bad_request", "'played' must be the number of a take, from 1")
    if "edit" not in noted:
        return noted
    edit = _edit(params["edit"])
    if edit is None and params["edit"] is not None:
        raise EngineError(
            "bad_request",
            "'edit' must be null, or hold a 'text' without white space around it and any 'pieces' that it is made of",
        )
    return {"edit": edit}


def _mark_played(before: dict[str, Any], number: int) -> bool:
    """``before``: what is kept of the part. False when that take is not new, or was deleted meanwhile."""
    for take in before.get("takes", ()):
        if take["take"] == number and not _is_played(take):
            take["played"] = True
            return True
    return False


def _change(kept: Kept, part: str, now: dict[str, Any]) -> None:
    """``now``: what is kept of the part from now on. One of which nothing is left goes."""
    kept.parts.pop(part, None)
    if now := _whole_part(now):
        kept.parts[part] = now


def _card(params: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
    """What the answer to a request says of its result. ``said``: as of ``_counted``."""
    return {"path": params["path"], "sha256": params["sha256"], **said}


@method("parts.note")
def parts_note(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    path, sha256 = _named(data, params)
    with _lock(path.stem):
        record = _still_there(data, path, sha256)
        part, noted = _part(params, record), _noted(params)
        folder, kept = _folder(data, path.stem), _kept_now(data, path.stem, sha256)
        before = kept.parts.get(part, {})
        if "played" in noted:
            if _mark_played(before, noted["played"]):
                _keep(folder, sha256, kept)
        else:
            chosen = noted.get("chosen", 1)
            if type(chosen) is not int or chosen not in (1, *(take["take"] for take in before.get("takes", ()))):
                raise EngineError("bad_request", "'chosen' must be 1 or the number of a take that the part has")
            _change(kept, part, {**before, "edit": None, **noted})
            _keep(folder, sha256, kept)
        said = _counted(record, kept)
    return _card(params, said)


@method("parts.delete_take")
def parts_delete_take(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    """In the place of a chosen take comes the one before it (``_whole_part``), and the unmade edit goes as with a
    choice."""
    data = config.data_dir(ctx)
    path, sha256 = _named(data, params)
    with _lock(path.stem):
        record = _still_there(data, path, sha256)
        part, take = _part(params, record), params.get("take")
        if not _is_number(take):
            raise EngineError("bad_request", "'take' must be the number of a take, from 2: the original one stays")
        folder, kept = _folder(data, path.stem), _kept_now(data, path.stem, sha256)
        before = kept.parts.get(part, {})
        takes = before.get("takes", [])
        others = [found for found in takes if found["take"] != take]
        if len(others) < len(takes):
            edit = None if before.get("chosen") == take else before.get("edit")
            _change(kept, part, {**before, "edit": edit, "takes": others})
            _keep(folder, sha256, kept)
        said = _counted(record, kept)
    return _card(params, said)


class Wanted(NamedTuple):
    id: str  # of the request for the part
    part: int
    edit: dict[str, Any]  # its text, as the state holds an unmade edit


def _wanted(given: Any, count: int) -> list[Wanted]:
    """``count``: how many parts the result has."""
    if not isinstance(given, list) or not given or not all(isinstance(part, dict) for part in given):
        raise EngineError("bad_request", "'parts' must be a non-empty list of parts, each with 'id', 'part' and 'text'")
    ids = [part.get("id") for part in given]
    if not all(isinstance(i, str) and i and _storable(i) for i in ids) or len(set(ids)) < len(ids):
        raise EngineError("bad_request", "every 'id' must be a non-empty string that no other part has")
    if not all(type(part.get("part")) is int and 1 <= part["part"] <= count for part in given):
        raise EngineError("bad_request", f"every 'part' must be a number from 1 to {count}")
    edits = [_edit(part) for part in given]
    if not all(edits):
        raise EngineError(
            "bad_request",
            "every part must hold a 'text' without white space around it and any 'pieces' that it is made of",
        )
    return [Wanted(part["id"], part["part"], edit) for part, edit in zip(given, edits, strict=True) if edit]


class Speaker(NamedTuple):
    """What one look at the voice of a result tells."""

    name: str
    refused: EngineError | None  # it is gone, or the mode does not allow it or the model
    question: EngineError | None  # Commercial mode wants to know where it comes from


def _speaker(data: config.DataDir, record: dict[str, Any]) -> Speaker:
    """Blocking. Raises when it cannot tell."""
    voice_id = record["voice_id"]
    try:
        meta = voices.read_meta(data, voice_id)
    except EngineError as exc:
        if exc.code != "not_found":
            raise
        meta = None
    if meta and _is_another(data, meta, record):
        meta = None
    name = voices.in_a_line(meta and meta.get("name"), record.get("voice_name"), voice_id)
    if meta is None:
        return Speaker(name, EngineError("not_found", t("parts.voice_gone", voice=name)), None)
    judgment = voices.judge(data, voice_id, meta) if licensing.commercial() else voices.Judgment(False, False)
    if judgment.not_commercial:
        said = t("parts.voice_not_commercial", voice=name)
        return Speaker(name, EngineError("bad_request", said, reason="personal_voice"), None)
    backend = backends.by_name(record["settings"]["model"])
    if backend is not None and backend.blocked():
        said = t("parts.model_not_commercial", model=backend.label)
        return Speaker(name, EngineError("bad_request", said, reason="commercial"), None)
    return Speaker(name, None, voices.origin_question(voice_id, meta) if judgment.origin_unknown else None)


def _permitted(data: config.DataDir, record: dict[str, Any]) -> int:
    """Blocking. The number of the license for a take that the voice of the result speaks now, 0 for none. Raises when
    it may not speak. Nothing changes the voice before the number is known."""
    with store._LOCK, voices._LOCK:  # in the order of the dataset's methods
        speaker = _speaker(data, record)
        if refusal := speaker.refused or speaker.question:
            raise refusal
        return licensing.number()


def _missing(
    runtime: dict[str, Any], data: config.DataDir, record: dict[str, Any], speaker: Speaker
) -> EngineError | None:
    """Blocking, loads and starts nothing. Why the parts of a result cannot be made again until the user changes
    something: nothing speaks in the place of what is gone or not allowed. Raises when it cannot tell."""
    if speaker.refused:
        return speaker.refused
    not_ready, settings, voice_id = functools.partial(EngineError, "not_ready"), record["settings"], record["voice_id"]
    backend, converter, native = backends.by_name(settings["model"]), settings["converter"], settings["native_voice"]
    if backend is None:
        return not_ready(t("parts.other_version", name=voices.in_a_line(settings["model"])))
    if backend.failed():
        return not_ready(t("parts.model_not_started", model=backend.label))
    if backend.status() == "missing" and backend.turned_off(runtime):
        return not_ready(t("parts.model_off", model=backend.label))
    if backend.status() == "missing":
        return not_ready(t("tts.model_not_installed", model=backend.label))
    if not pathcheck.is_file(data.reference(voice_id)):
        return EngineError("not_found", t("parts.no_recording", voice=speaker.name))
    if converter not in (None, "rvc", "zero-shot"):
        return not_ready(t("parts.other_version", name=voices.in_a_line(converter)))
    if converter == "rvc" and not rvc.available(runtime):
        if not rvc.there(runtime):
            return not_ready(t("training.not_installed"))
        if components.off("training"):
            return not_ready(t("parts.training_off"))
    if converter == "rvc" and not pathcheck.is_file(data.rvc_model(voice_id)[0]):
        return not_ready(t("parts.not_trained", voice=speaker.name))
    if converter == "zero-shot" and not zsvc.available(runtime, data.root, backend.at_once > 1):
        if not zsvc.there(runtime, data.root):
            return not_ready(t("accent.not_installed"))
        if components.off("native_accent"):
            return not_ready(t("parts.accent_off"))
    if native not in (None, *accent.NATIVE_VOICES):
        return not_ready(t("parts.other_version", name=voices.in_a_line(native)))
    clip = accent.native_refs().get(native) if native else None
    if native and not (clip and pathcheck.is_file(clip.path)):
        return not_ready(t("accent.clips_missing"))
    return None


async def _voice(ctx: Any, data: config.DataDir, record: dict[str, Any]) -> tts.Voice:
    """What the parts of a result were spoken with."""

    def check() -> None:
        speaker = _speaker(data, record)
        if refusal := _missing(ctx.runtime, data, record, speaker) or speaker.question:
            raise refusal

    await aio.run_io(check)
    settings, voice_id = record["settings"], record["voice_id"]
    backend, sample = backends.by_name(settings["model"]), data.reference(voice_id)
    assert backend is not None
    tts.check_backend_ready(backend)
    conversion = await _conversion(ctx, data, record, backend)
    if settings["native_voice"] is None:
        return tts.Voice(data, voice_id, record["language"], settings, backend, sample, conversion=conversion)
    clip = accent.native_refs()[settings["native_voice"]]
    return tts.Voice(data, voice_id, record["language"], settings, backend, clip.path, clip.text, conversion)


async def _conversion(
    ctx: Any, data: config.DataDir, record: dict[str, Any], backend: backends.TtsBackend
) -> tts.Conversion | None:
    settings, voice_id = record["settings"], record["voice_id"]
    if settings["converter"] is None:
        return None
    if settings["converter"] == "rvc":
        if tts.models_status()["rvc"] != "ready":
            raise EngineError("not_ready", t("tts.trained_voice_loading"), reason="loading")
        rvc_worker, (model, index) = rvc.get(ctx.runtime), data.rvc_model(voice_id)
        assert rvc_worker is not None
        return rvc.Conversion(rvc_worker, model, index, settings["index_rate"])
    worker = await aio.run_io(zsvc.get, ctx.runtime, data.root, backend.at_once > 1)
    assert worker is not None
    return zsvc.Conversion(tts.bind_zero_shot(ctx, worker, data.reference(voice_id), settings["quality"]))


async def _in_pitch(voice: tts.Voice) -> tts.Voice:
    """RVC moves the speech of a native clip to the pitch of the user's one."""
    if voice.id is None or voice.settings["native_voice"] is None or not isinstance(voice.conversion, rvc.Conversion):
        return voice
    sample = voice.data.reference(voice.id)
    pitched = await aio.run_io(results.stamps, [sample])
    clip = accent.native_refs()[voice.settings["native_voice"]]
    pitch = accent.transpose(await aio.run_io(accent.clip_f0, sample), clip.f0)
    return dataclasses.replace(voice, conversion=dataclasses.replace(voice.conversion, pitch=pitch), pitched=pitched)


def _meant(edit: dict[str, Any]) -> tuple[str, str]:
    """What is written and what is said, however the text is cut into pieces."""
    said = "".join(piece["text"] for piece in edit.get("pieces") or [{"text": edit["text"]}])
    return edit["text"].strip(), said.strip()


async def _speak(
    voice: tts.Voice, edit: dict[str, Any], first: dict[str, Any], jobdir: Path
) -> tuple[np.ndarray, list[dict[str, Any]]] | None:
    """The sound of a take that says ``edit``, and its pieces as the record of a result holds its segments; None when
    there is nothing to say. ``first`` is the part as the result has it: a text that is still the same keeps its cut and
    its style."""
    unchanged = _meant(edit) == _meant({**first, "text": first["original"]})
    pieces = edit.get("pieces") or [{"text": edit["text"]}]
    if unchanged:
        segs = [tts.Segment(first["text"], 0, first["style"], first["speed"])]
    else:
        said, model = "".join(piece["text"] for piece in pieces), voice.backend
        segs = tts.segment_text(said, model.count_tokens, fixed=tts.LATER_TOKENS, supported=model.marks)
    if not segs:
        return None
    chunks, fingerprint = await tts.speak(voice, segs, jobdir)
    sounds = [chunk.sound for chunk in chunks]
    lines = tts._timeline([seg.text for seg in segs], sounds, [chunk.spoken for chunk in chunks])
    originals = None if unchanged else await aio.run_io(marks.originals, pieces, segs, voice.backend.marks)
    segments = tts._recorded(lines, segs, chunks, originals, fingerprint)
    if unchanged:
        segments[0].update({key: first[key] for key in ("original", "pieces", "mark_added") if key in first})
    return np.concatenate(sounds), segments


def _answered(
    data: config.DataDir, path: Path, sha256: str, parts: list[Wanted]
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Blocking. What was made of these requests already, as before the app or the engine ended, by their ids; and what
    ``_counted`` says."""
    with _lock(path.stem):
        record = _still_there(data, path, sha256)
        kept = _kept_now(data, path.stem, sha256)
        _check_takes(kept, results.count_parts(record))
        said = _counted(record, kept)
        asked = [part.id for part in parts if kept.answers.get(part.id, {}).get("part") == part.part]
        return {request: _told(request, kept) for request in asked}, said


def _new_number(kept: Kept, part: int, count: int) -> int:
    """For a take of a part of a result with ``count`` parts. The original take is number 1, and the answers know a take
    that was deleted: its number is not given again."""
    others = [other for other in range(1, count + 1) if other != part]
    known = {1, *(take["take"] for take in kept.parts.get(str(part), {}).get("takes", []))}
    known |= {answer["take"] for answer in kept.answers.values() if "take" in answer and answer["part"] not in others}
    after = range(max(known) + 1, _LAST_TAKE + 1)
    return next(number for number in itertools.chain(after, itertools.count(1)) if number not in known)


def _add_take(
    folder: Path,
    kept: Kept,
    wanted: Wanted,
    number: int,
    made_under: int,
    sound: np.ndarray,
    segments: list[dict[str, Any]],
) -> None:
    """Writes the sound of a new take of a part, which is now the chosen one in ``kept``. ``made_under``: as of
    ``_permitted``."""
    part = kept.parts.get(str(wanted.part), {})
    file = folder / f"take-{secrets.token_hex(8)}.wav"
    audio_util.write_wav(file, sound, audio_util.OUT_SR, ai_generated=audio_util.ai_tag(made_under))
    take = {
        "take": number,
        "file": file.name,
        "sha256": results.sha256(file),
        **wanted.edit,
        "segments": segments,
        "licence": licensing.read_label(made_under),
        "played": False,
    }
    # An edit that is still there is older than the request: the app locks a part from then on.
    kept.parts[str(wanted.part)] = {"takes": [*part.get("takes", []), take], "chosen": number}


def _store(
    data: config.DataDir,
    path: Path,
    record: dict[str, Any],
    wanted: Wanted,
    spoken: tuple[np.ndarray, list[dict[str, Any]]] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Blocking. Keeps what ``_speak`` made of a request, and gives its answer and what ``_counted`` says. Refused when
    the voice may not speak anymore: another program can have changed it meanwhile."""
    sha256, count = record["sha256"], len(record["segments"])
    answer: dict[str, Any] = {"part": wanted.part}
    made_under = _permitted(data, record) if spoken else 0
    with _lock(path.stem):
        _still_there(data, path, sha256)
        if _sha256(data, path) != sha256:
            raise _changed()
        folder, kept = _folder(data, path.stem), _kept_now(data, path.stem, sha256)
        if spoken is None:
            answer["code"] = _NOTHING_TO_SAY
        else:
            answer["take"] = _new_number(kept, wanted.part, count)
            _add_take(folder, kept, wanted, answer["take"], made_under, *spoken)
        kept.answers[wanted.id] = answer
        _keep(folder, sha256, kept)
        return _told(wanted.id, kept), _counted(record, kept)


def _close(folder: Path) -> None:
    """Blocking, never raises. Removes the folder of a job, as ``GET /files`` serves what is in ``tmp/``. A model that
    was stopped still writes its sentence, and makes the folder again for it unless a file has that name."""
    for _ in range(20):
        pathcheck.remove_tree(folder, ignore_errors=True)
        with contextlib.suppress(OSError):
            folder.touch(exist_ok=False)
            return
        time.sleep(0.1)  # Windows removes no file that a model is writing
    log.warning("could not remove %s: another program can load the sound in it", folder)


async def _make(
    ctx: Any,
    job: str,
    path: Path,
    record: dict[str, Any],
    voice: tts.Voice | None,
    parts: list[Wanted],
    answers: dict[str, dict[str, Any]],
    card: dict[str, Any],
) -> None:
    """``voice``: None when ``answers`` has every part. ``card``: what each event says of the result; the job keeps it
    up to date. No event holds a text or the path of a take, as every program that listens to the engine gets them."""
    data, sha256 = config.data_dir(ctx), record["sha256"]
    jobdir = data.tmp / job

    def close() -> dict[str, Any]:
        if voice is not None:
            _close(jobdir)
        with _lock(path.stem):
            return _counted(record, _looked_at(data, _folder(data, path.stem), sha256))

    async def finish(event: str, **payload: Any) -> None:
        card.update(await aio.finish_or_stop(aio.run_io(close)))
        tts.release_job(job)  # before the app can see the end of this job: it may start the next one
        ctx.emit(event, {**card, **payload}, job=job)

    try:
        if voice is not None:
            await aio.run_io(tts._prepare_jobdir, data, jobdir)
            voice = await _in_pitch(voice)
        for wanted in parts:
            if (task := asyncio.current_task()) and task.cancelling():  # `finish_or_stop` went on
                raise asyncio.CancelledError
            if voice is not None:  # another job can have made it since the request
                answers, said = await aio.run_io(_answered, data, path, sha256, [wanted])
                card.update(said)
            answer = answers.get(wanted.id)
            if answer is None:
                assert voice is not None
                await aio.run_io(_permitted, data, record)
                first = record["segments"][wanted.part - 1]
                spoken = await _speak(voice, wanted.edit, first, jobdir)
                storing = aio.run_io(_store, data, path, record, wanted, spoken)
                answer, said = await aio.finish_or_stop(storing)
                card.update(said)
            ctx.emit("parts.made" if "take" in answer else "parts.skipped", {**card, **answer}, job=job)
        await finish("parts.done")
    except asyncio.CancelledError:
        await finish("parts.error", code="cancelled", message=t("tts.canceled"))
    except Exception as exc:
        error = failure(exc, t("tts.failed"))
        log.warning("job %s: %s", job, error)
        error.pop("detail", None)  # can name the file of a take
        await finish("parts.error", **error)


@method("parts.make")
async def parts_make(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    path, record = await aio.run_io(asked_result, data, params)
    wanted = _wanted(params.get("parts"), len(record["segments"]))
    answers, said = await aio.run_io(_answered, data, path, record["sha256"], wanted)
    voice = await _voice(ctx, data, record) if len(answers) < len(wanted) else None
    card = _card(params, said)
    # (no await between these checks and taking the slot: the loop makes it atomic)
    if voice is not None and not tts.is_busy():
        tts.check_card_free(voice.backend)
    job = tts.start_exclusive(ctx, lambda j: _make(ctx, j, path, record, voice, wanted, answers, card))
    return {"job": job, **card}


def _asked_run(given: Any, count: int) -> list[tuple[int, int]]:
    """The parts to play, each with the number of its take. ``count``: how many parts the result has."""
    if not isinstance(given, list) or not given or not all(isinstance(asked, dict) for asked in given):
        raise EngineError("bad_request", "'parts' must be a non-empty list of parts, each with 'part' and 'take'")
    run = [(asked.get("part"), asked.get("take")) for asked in given]
    if not all(type(part) is int and type(take) is int and take >= 1 for part, take in run):
        raise EngineError("bad_request", "every 'part' and every 'take' must be a number from 1")
    first, last = run[0][0], run[-1][0]
    if first < 1 or last > count or [part for part, _ in run] != list(range(first, first + len(run))):
        raise EngineError("bad_request", f"'parts' must follow each other in the result, from 1 to {count}")
    return run


class Sound(NamedTuple):
    samples: np.ndarray  # mono 16 bit at 44.1 kHz
    licenses: tuple[int, ...]  # none: Personal


def _new_take(folder: Path, kept: Kept, part: int, number: int) -> Sound:
    """Blocking. Refused when its file is not the one that was made, or its pieces do not lie in it. Personal when the
    file and the state do not name the same licenses."""
    lost = t("parts.take_lost", part=part, take=number)
    takes = {take["take"]: take for take in kept.parts.get(str(part), {}).get("takes", ())}
    try:
        take = takes[number]
        file = folder / take["file"]
        whole = file.read_bytes() if stat.S_ISREG(file.lstat().st_mode) else b""
    except (KeyError, FileNotFoundError):
        raise EngineError("not_found", lost, reason="take_gone") from None
    if hashlib.sha256(whole).hexdigest() != take["sha256"]:
        raise EngineError("bad_request", lost, reason="take_changed")
    with sf.SoundFile(io.BytesIO(whole)) as wav:
        tagged, recorded = audio_util.tag_licenses(wav.comment), licensing.numbers(take.get("licence"))
        licenses = tagged if tagged == recorded else ()
        if licensing.commercial() and not licenses:
            raise _without_parts("personal_takes")
        if _length(take) != wav.frames:
            raise EngineError("bad_request", lost, reason="take_changed")
        return Sound(wav.read(dtype="int16"), licenses)


def _is_all_of(path: Path, places: list[list[int]]) -> bool:
    """Blocking. The file of a result is a WAV that holds its parts, which are at ``places``, and nothing beside."""
    with contextlib.suppress(sf.LibsndfileError):
        wav = sf.info(path)
        as_made = (wav.format, wav.subtype, wav.channels, wav.samplerate) == ("WAV", "PCM_16", 1, audio_util.OUT_SR)
        return as_made and places[0][0] == 0 < places[-1][1] == wav.frames
    return False


def _may_miss(path: Path) -> int:
    """How many samples a decoder may lose at the end of a file: ffmpeg loses up to 128 of an OGG."""
    return 0 if path.suffix.lower() in (".wav", ".flac", ".aiff") else audio_util.OUT_SR // 100


class Own(NamedTuple):
    """A piece of the sound of a result."""

    samples: np.ndarray  # as of `Sound`
    made_under: list[tuple[int, ...]]  # the licenses of each part of the result, none: Personal


def _own_sound(path: Path, record: dict[str, Any], start: int, end: int) -> Own:
    """Blocking. That of a result from sample ``start`` to ``end``."""
    samples = media.cut(path, audio_util.OUT_SR, start, end)
    if len(samples) < end - start - _may_miss(path):
        raise _without_parts("no_record")
    return Own(samples, joined.made_under(record, audio_util.tag_licenses(_tag(path, record))))


@contextlib.contextmanager
def _same_file(data: config.DataDir, path: Path, before: tuple[Any, ...]) -> Iterator[None]:
    """Around what reads the file of a result: refused when that is not the one of ``before`` anymore."""
    try:
        yield
    finally:
        _check_file(data, path)
        if results.stamps([path]) != before:
            raise _changed()


def _times(run: list[tuple[int, int]], places: list[list[int]], new: dict[int, Sound]) -> list[dict[str, Any]]:
    """Where each take of ``run`` is in its sound. The other arguments: as of ``_joined``."""
    lengths = [
        len(new[part].samples) if part in new else end - start
        for (part, _), (start, end) in zip(run, places, strict=True)
    ]
    pauses = (after[0] - before[1] for before, after in itertools.pairwise(places))
    begins = itertools.accumulate((sum(both) for both in zip(lengths, pauses, strict=False)), initial=0)
    return [
        {
            "part": part,
            "take": take,
            "start": round(begin / audio_util.OUT_SR, 3),
            "end": round((begin + length) / audio_util.OUT_SR, 3),
        }
        for (part, take), begin, length in zip(run, begins, lengths, strict=True)
    ]


def _joined(
    run: list[tuple[int, int]], places: list[list[int]], new: dict[int, Sound], own: Callable[[int, int], Own]
) -> Sound:
    """The sound of ``run``, with the licenses of the takes in it. ``places``: where its parts are in the result.
    ``new``: the new takes by their parts. ``own``: the sound of the result between two of its samples, asked for only
    when an original take is in the run."""
    spans = joined.spans(places)
    originals = [span for (part, _), span in zip(run, spans, strict=True) if part not in new]
    begin = originals[0][0] if originals else 0
    source = own(begin, originals[-1][1]) if originals else Own(np.zeros(0, np.int16), [])
    pieces = []
    for (part, _), (start, end), (first, last) in zip(run, places, spans, strict=True):
        if part in new:
            pieces += [np.zeros(start - first, np.int16), new[part].samples, np.zeros(last - end, np.int16)]
            continue
        pieces.append(source.samples[first - begin : last - begin])
        if start < end and len(pieces[-1]) <= start - first:
            raise _without_parts("no_record")
    licenses = (new[part].licenses if part in new else source.made_under[part - 1] for part, _ in run)
    return Sound(np.concatenate(pieces), licensing.joined(licenses))


def _keep_track(folder: Path, sound: Sound) -> Path:
    """The WAV of ``sound``. All others but the last one go, or later what the app still has open on Windows."""
    track = folder / f"parts-{secrets.token_hex(8)}.wav"
    with _TRACKS:
        audio_util.write_wav(track, sound.samples, ai_generated=audio_util.ai_tag(sound.licenses))
        _LAST_TRACKS.append(track.name)
        with contextlib.suppress(OSError):
            for path in folder.iterdir():
                if _TRACK.fullmatch(path.name) and path.name not in _LAST_TRACKS:
                    with contextlib.suppress(OSError):
                        path.unlink()
    return track


@method("parts.play")
def parts_play(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    path, sha256 = _named(data, params)
    before = results.stamps([path])
    record = _opened(data, path, sha256)
    run = _asked_run(params.get("parts"), len(record["segments"]))
    with _lock(path.stem):
        _still_there(data, path, sha256)
        kept, folder = _kept_to_open(data, path, record), _folder(data, path.stem)
        new = {part: _new_take(folder, kept, part, take) for part, take in run if take != 1}
        said = _counted(record, kept)
    places = [record["segments"][part - 1]["samples"] for part, _ in run]
    answer = {**_card(params, said), "times": _times(run, places, new)}
    with _same_file(data, path, before):
        if not new and len(run) == len(record["segments"]) and _is_all_of(path, places):
            return {**answer, "play": params["path"]}
        sound = _joined(run, places, new, functools.partial(_own_sound, path, record))
    if not len(sound.samples):  # a model can answer a text with no sound at all
        part, take = run[0]
        code, reason = ("bad_request", "no_record") if take == 1 else ("not_found", "take_gone")
        raise EngineError(code, t("parts.take_lost", part=part, take=take), reason=reason)
    return {**answer, "play": _keep_track(data.tmp / media.PLAY_DIR, sound)}


def _copied(data: config.DataDir, path: Path, sha256: str, folder: Path) -> tuple[Path, dict[str, Any], str]:
    """Blocking. As ``_opened``, judged by a copy in ``folder``, which nothing changes while it is read. The copy, the
    record and the tag."""
    record = _whole_record(data, path)
    if record["sha256"] != sha256:
        raise _changed()
    folder.mkdir(parents=True)
    with _reading(data):
        copy = Path(shutil.copyfile(path, folder / f"result{path.suffix}"))
    if results.sha256(copy) != sha256:
        raise _changed()
    tag = _tag(copy, record)
    licensing.check_tags([tag])
    return copy, record, tag


def _to_cut(copy: Path) -> Path:
    """Blocking. A file with the samples of ``copy`` that can be read from any place on: itself when it is lossless."""
    with contextlib.suppress(sf.LibsndfileError):
        found = sf.info(copy)
        if (found.subtype, found.channels, found.samplerate) == ("PCM_16", 1, audio_util.OUT_SR):
            return copy
    return media.decode_unchanged(copy, copy.with_name("decoded.wav"), audio_util.OUT_SR)


def _chosen(kept: Kept, parts: int) -> dict[int, int]:
    """The number of the chosen take of each of the ``parts`` of a result whose original one is not chosen."""
    found = {part: kept.parts.get(str(part), {}) for part in range(1, parts + 1)}
    return {part: what["chosen"] for part, what in found.items() if "chosen" in what}


def _but_for_played(kept: Kept) -> dict[str, Any]:
    """The takes, choices and unmade edits that go when a save ends. A take can be played meanwhile."""
    return {
        part: {**found, "takes": [{**take, "played": None} for take in found.get("takes", ())]}
        for part, found in kept.parts.items()
    }


def _until_stopped(sound: Iterable[np.ndarray]) -> Iterator[np.ndarray]:
    """``sound``, until the engine closes: joining a long one takes longer than it waits."""
    stop = aio.STOP.get()
    for stretch in sound:
        if stop is not None and stop.is_set():
            raise aio.Stopped
        yield stretch


def _failed(made: media.Made) -> EngineError:
    """For a new result that another program has changed."""
    message = t("media.save_failed", format=made.format.upper())
    return EngineError("bad_request", message, f"{made.path.name} is gone or another one")


def _put(
    data: config.DataDir, path: Path, sha256: str, saved: Kept, made: media.Made, fields: dict[str, Any]
) -> dict[str, Any]:
    """Blocking. Makes the new result of a finished sound and the ``fields`` of its record, and deletes what is kept for
    the one at ``path``; or raises and, but for ``save_unsure``, changes nothing. ``saved``: what was kept when the
    sound was made. Gives the new one as ``outputs.list`` has it, with what ``_counted`` says of the first one."""
    folder, side, sound = _folder(data, path.stem), results.sidecar_path(made.path), _sound(made.file, sync=True)
    if sound is None:
        raise _failed(made)
    with _lock(path.stem), naming.LOCK:
        first = _still_there(data, path, sha256)
        kept = _kept(folder, sha256)
        if kept.saving or _but_for_played(kept) != _but_for_played(saved):  # a note: another save ended meanwhile
            raise EngineError("bad_request", t("parts.takes_changed"), reason="takes_changed")
        naming.check_free(made.path)
        record = results.speak_record(made.path, made.format, sound["sha256"], fields)
        if any("licence" in part for part in record["segments"]):
            record["labels"] = joined.labels(record)
        written = results.as_json(record)
        saving = {"file": made.path.name, **sound, "record": hashlib.sha256(written).hexdigest()}
        _keep(folder, sha256, kept._replace(saving=saving))
        try:
            results.write_new(side, written)
            if _size_and_time(made.file) != _stamp(sound):
                raise _failed(made)
            naming.give_first(made.file, made.path, own=[side])
        except Exception:
            with contextlib.suppress(OSError):  # what stays goes at the next start
                if _is_record(made.path, saving):
                    side.unlink(missing_ok=True)
                _keep(folder, sha256, kept)
            raise
        try:
            if not naming.insist(lambda: _is_there(data, saving)):  # another program can have changed it since
                raise FileNotFoundError(errno.ENOENT, "gone or another one", str(made.path))
            entry = results.just_saved(data, made.path, record)
        except Exception as exc:  # by its note the next request ends or undoes this save
            detail = f"{type(exc).__name__}: {exc}"
            raise EngineError("bad_request", t("parts.save_unsure"), detail, reason="save_unsure") from exc
        _drop_saved(folder)
        return {**_counted(first, Kept({}, {})), "result": entry}


def _save(data: config.DataDir, params: dict[str, Any]) -> dict[str, Any]:
    """Blocking. Locks nothing while it reads and writes the sounds, so that a note about the result does not wait."""
    path, sha256 = _named(data, params)
    fmt = media.output_format(params, "format")
    scratch = data.tmp / f"save-{secrets.token_hex(8)}"
    try:
        copy, record, tag = _copied(data, path, sha256, scratch)
        folder = _folder(data, path.stem)
        with _lock(path.stem):
            _still_there(data, path, sha256)
            kept = _kept_now(data, path.stem, sha256)
        _check_takes(kept, len(record["segments"]))
        chosen = _chosen(kept, len(record["segments"]))
        if not chosen:
            raise EngineError("bad_request", t("parts.nothing_new"), reason="nothing_new")
        takes = {part: _taken(folder, kept, part, number) for part, number in chosen.items()}
        if licensing.commercial():
            _check_others(folder, kept, chosen)
        if joined.is_mute(record, takes):
            raise EngineError("bad_request", t("parts.no_sound"), reason="no_sound")
        source = _to_cut(copy)
        frames = sf.info(source).frames
        if not joined.is_whole(record, takes, frames, _may_miss(copy)):
            raise _without_parts("no_record")
        fields = joined.fields(record, takes, frames, audio_util.tag_licenses(tag))
        tag = audio_util.ai_tag(licensing.numbers(fields["licence"]))
        licensing.check_tags([tag])
        while True:
            name = naming.take(data)
            # Windows does not delete ``scratch`` with a file that is open.
            with contextlib.closing(joined.sound(source, record, takes)) as sound:
                made = media.make_result(data, name, _until_stopped(sound), audio_util.OUT_SR, fmt, tag)
            try:
                said = _put(data, path, sha256, kept, made, fields)
                return {**_card(params, said), "made_again": fields["made_again"]}
            except Exception as exc:
                made.discard()
                if not isinstance(exc, FileExistsError):  # another program has put a file of that name there
                    raise
    finally:
        pathcheck.remove_tree(scratch, ignore_errors=True)


def _check_others(folder: Path, kept: Kept, chosen: dict[int, int]) -> None:
    """Blocking. In Commercial mode a save deletes no take that is Personal by its own file, also when the state says
    something else. A take that lost its sound stops nothing."""
    for part, found in kept.parts.items():
        for take in found.get("takes", ()):
            if chosen.get(int(part)) == take["take"]:
                continue
            try:
                _new_take(folder, kept, int(part), take["take"])
            except EngineError as exc:
                if exc.reason not in ("take_gone", "take_changed"):
                    raise


def _taken(folder: Path, kept: Kept, part: int, number: int) -> joined.Take:
    """Blocking. Its sound is read here to check it, and read and checked again when it is joined: thousands of them do
    not fit in the memory."""
    sound = _new_take(folder, kept, part, number)
    (take,) = (take for take in kept.parts[str(part)]["takes"] if take["take"] == number)
    return joined.Take(take, len(sound.samples), sound.licenses, lambda: _new_take(folder, kept, part, number).samples)


@method("parts.save")
async def parts_save(ctx: Any, params: dict[str, Any]) -> dict[str, Any]:
    return await aio.finish_or_stop(aio.run_io(_save, config.data_dir(ctx), params))
