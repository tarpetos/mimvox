"""The names of results in ``outputs/``. Each result has one of its own, whatever its format."""

from __future__ import annotations

import contextlib
import errno
import itertools
import logging
import os
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Collection, Iterable, Iterator
from pathlib import Path

from . import config

log = logging.getLogger("mimvox.naming")

PLAY_DIR = "play"  # <data>/tmp/play: playback WAVs of results saved in another format (tmp is emptied at start)
# Held while a name is taken or given, a record is written and a result is deleted, never while a sound is encoded or
# read. Who needs the lock of a result (`parts._lock`) too takes that one first.
LOCK = threading.Lock()
_given: set[Path] = set()
_NAME = r"(edit_)?\d{8}_\d{6}(_\d+)?"
# Of `temporary`, with what `audio_util.write_wav` adds to it.
_TEMPORARY = r"\.(?P<ending>\w+)\.part-[0-9a-f]{16}\.(?P=ending)(\.part-\d+)?"


def take(data: config.DataDir, prefix: str = "") -> str:
    """Blocking. A name that nothing has: no file of any ending, no record, no playback WAV and no takes. No other
    result gets it as long as the engine runs, so nobody has to give it back when saving fails."""
    with LOCK:
        there = _names(data.outputs) | _names(data.tmp / PLAY_DIR)
        try:
            there |= _names(data.takes)
        except OSError as exc:  # what is kept there names its result by the sha256 too
            log.warning("could not look into %s: %s", data.takes, exc)
        stem = prefix + time.strftime("%Y%m%d_%H%M%S")
        names = itertools.chain([stem], (f"{stem}_{n}" for n in itertools.count(2)))
        name = next(name for name in names if name.casefold() not in there and data.outputs / name not in _given)
        _given.add(data.outputs / name)
        return name


def _names(folder: Path) -> set[str]:
    """What is in ``folder``, without endings and as a system that finds a file by another case compares them."""
    try:
        return {_name(path) for path in folder.iterdir()}
    except FileNotFoundError:
        return set()


def _name(path: Path) -> str:
    return path.name.partition(".")[0].casefold()


def temporary(path: Path) -> Path:
    """Where the file that gets the name ``path`` is made: beside it, by a name that no list shows."""
    return path.with_name(f"{path.name}.part-{secrets.token_hex(8)}{path.suffix}")


def is_temporary(path: Path) -> bool:
    """Whether its name is one that only the engine gives, to a file of a result that does not have its own yet."""
    from . import results

    left = rf"{_NAME}({_TEMPORARY}|{re.escape(results.SIDECAR)}{results.TMP})"
    return re.fullmatch(left, path.name) is not None


def replace(file: Path, path: Path) -> None:
    """Blocking. As ``file.replace(path)``, tried again for a moment."""
    insist(lambda: file.replace(path))


def delete(path: Path) -> None:
    """Blocking. As ``path.unlink()``, tried again for a moment."""
    insist(path.unlink)


def insist[Found](act: Callable[[], Found]) -> Found:
    """Blocking. What ``act`` gives. On Windows another program (an antivirus) may hold a file for a moment."""
    for attempt in range(4):
        with contextlib.suppress(PermissionError):
            return act()
        time.sleep(0.05 * (attempt + 1))
    return act()


def give(made: Path, path: Path) -> None:
    """Blocking, while ``LOCK`` is held. The file ``made`` gets the name ``path``. Raises ``FileExistsError`` when
    another program has put a file there meanwhile. ``made`` is deleted when this raises."""
    _give(made, path, lambda: [path] if path.exists(follow_symlinks=False) else [])


def give_first(made: Path, path: Path, own: Collection[Path] = ()) -> None:
    """As ``give``, for the first file of a result, whose name nothing else may have, as ``check_free`` says."""
    _give(made, path, lambda: _others(path, own))


def check_free(path: Path) -> None:
    """Blocking, while ``LOCK`` is held. Raises ``FileExistsError`` when another program has given the name of the new
    result ``path`` to a file meanwhile, whatever its ending: all files of one name are one result."""
    _refuse(_others(path))


def _others(path: Path, own: Collection[Path] = ()) -> list[Path]:
    there = [file for file in path.parent.iterdir() if _name(file) == _name(path)]
    return [file for file in there if file not in own and not is_temporary(file)]


def _refuse(taken: list[Path]) -> None:
    if taken:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(taken[0]))


def _give(made: Path, path: Path, taken: Callable[[], list[Path]]) -> None:
    def rename() -> None:
        _refuse(taken())
        made.rename(path)  # on Windows it replaces no file that comes in between

    with _deleted_on_error(made):
        insist(rename)


def bring(file: Path, path: Path) -> None:
    """Blocking, not while ``LOCK`` is held. As ``give``, for a finished ``file`` in ``tmp/``, which can be on another
    drive."""
    made = temporary(path)
    with _deleted_on_error(made):
        try:
            insist(lambda: file.rename(made))
        except OSError:
            shutil.copyfile(file, made)
            with contextlib.suppress(OSError):  # one that stays goes at the next start
                delete(file)
    with LOCK:
        give(made, path)


@contextlib.contextmanager
def _deleted_on_error(made: Path) -> Iterator[None]:
    try:
        yield
    except OSError:
        with contextlib.suppress(OSError):
            made.unlink()
        raise


def deleted(files: Iterable[Path]) -> bool:
    """Blocking, while ``LOCK`` is held. Whether the ``files`` of a result that got its name here are all gone again."""
    for file in files:
        if file.with_suffix("") not in _given:
            return False
        try:
            file.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            pass
        return False
    return True


def sweep(data: config.DataDir) -> None:
    """Blocking, never raises, before the first request. Deletes the temporary files of results whose saving was cut
    off, by names that nothing else has: users put files of their own into ``outputs/``."""
    try:
        found = [path for path in data.outputs.iterdir() if is_temporary(path)]
    except OSError as exc:
        log.warning("could not look for what is left of results: %s", exc)
        return
    for path in found:
        if path.is_file(follow_symlinks=False):
            with contextlib.suppress(OSError):  # the next start tries again
                path.unlink()
