"""Every path in the form its consumer takes, or a :class:`PathProblem` with a stable key; never anything in between.
Standard library only, Python 3.12: setup.py loads this file by path. ``crates/paths`` holds the same rules in Rust,
and both are tested with ``engine/tests/path_cases.json``."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import quote

KEYS = frozenset(
    {
        "path.empty",
        "path.not_absolute",
        "path.not_unicode",
        "path.device",
        "path.forbidden_char",
        "path.reserved_name",
        "path.trailing_dot",
        "path.trailing_space",
        "path.too_long",
        "path.list_separator",
    }
)

_TRIMMED = " \t\r\n"
_QUOTES = "\"'"
_FORBIDDEN = '<>:"|?*'
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))]
)

type AnyPath = str | bytes | os.PathLike[str] | os.PathLike[bytes]


class PathProblem(ValueError):
    """Why a path cannot be used: ``key`` is one of :data:`KEYS`, ``path`` the text it was found in."""

    def __init__(self, key: str, path: str) -> None:
        super().__init__(f"{key}: {path!r}")
        self.key = key
        self.path = path


def _host(windows: bool | None) -> bool:
    return os.name == "nt" if windows is None else windows


def _text(path: AnyPath) -> str:
    try:
        text = os.fsdecode(path)
    except UnicodeDecodeError:
        raise PathProblem("path.not_unicode", repr(path)) from None
    try:
        text.encode()
    except UnicodeEncodeError:
        raise PathProblem("path.not_unicode", text) from None
    if "\0" in text:
        raise PathProblem("path.forbidden_char", text)
    return text


def _is_separator(char: str, windows: bool) -> bool:
    return char == "/" or (windows and char == "\\")


def _has_drive(text: str) -> bool:
    return len(text) >= 2 and text[0].isascii() and text[0].isalpha() and text[1] == ":"


def _is_device(text: str) -> bool:
    return (
        len(text) >= 4
        and _is_separator(text[0], True)
        and _is_separator(text[1], True)
        and text[2] in "?."
        and _is_separator(text[3], True)
    )


def _plain(text: str, windows: bool) -> str:
    if not windows or not _is_device(text):
        return text
    rest = text[4:]
    if text[2] == "?":
        if rest[:3].isascii() and rest[:3].upper() == "UNC" and rest[3:4] and _is_separator(rest[3], True):
            found = "\\\\" + rest[4:]
            if not _is_device(found):
                return found
        elif _has_drive(rest) and (len(rest) == 2 or _is_separator(rest[2], True)):
            return rest
    raise PathProblem("path.device", text)


def plain(path: AnyPath, *, windows: bool | None = None) -> str:
    r"""The path without Windows' ``\\?\`` or ``\\?\UNC\`` prefix, which uv, git and file URIs cannot take."""
    return _plain(_text(path), _host(windows))


def _split(text: str, windows: bool) -> tuple[str, list[str]]:
    r"""The root (``/``, ``C:\`` or ``\\server\share\``) and the segments after it, as written."""
    if not text:
        raise PathProblem("path.empty", text)
    if not windows:
        if not text.startswith("/"):
            raise PathProblem("path.not_absolute", text)
        return "/", text[1:].split("/")
    parts = text.replace("/", "\\").split("\\")
    if len(parts) >= 3 and not parts[0] and not parts[1]:
        server, share = parts[2], parts[3] if len(parts) > 3 else ""
        if server in {"?", "."}:
            raise PathProblem("path.device", text)
        if not server or not share:
            raise PathProblem("path.not_absolute", text)
        return f"\\\\{server}\\{share}\\", parts[4:]
    if len(parts) > 1 and len(parts[0]) == 2 and _has_drive(parts[0]):
        return parts[0] + "\\", parts[1:]
    raise PathProblem("path.not_absolute", text)


def _normal(text: str, windows: bool) -> tuple[str, list[str]]:
    root, segments = _split(_plain(text, windows), windows)
    names: list[str] = []
    for segment in segments:
        if segment == "..":
            if names:
                names.pop()
        elif segment not in {"", "."}:
            names.append(segment)
    return root, names


def normal(path: AnyPath, *, windows: bool | None = None) -> str:
    """A full path as it is written once ``.``, ``..`` and doubled separators are gone; nothing on disk is read."""
    windows = _host(windows)
    root, names = _normal(_text(path), windows)
    return root + ("\\" if windows else "/").join(names)


def _forbidden(name: str, windows: bool) -> bool:
    return any(ord(char) < 32 or (windows and char in _FORBIDDEN) for char in name)


def _name_problem(name: str, windows: bool) -> str | None:
    if _forbidden(name, windows):
        return "path.forbidden_char"
    if not windows:
        return None
    stem = name.split(".", 1)[0].rstrip(" ")
    if stem.isascii() and stem.upper() in _RESERVED:
        return "path.reserved_name"
    if name.endswith("."):
        return "path.trailing_dot"
    if name.endswith(" "):
        return "path.trailing_space"
    return None


def _from(base: str, text: str, windows: bool) -> str:
    """``text`` taken from the folder ``base`` when it is not a full path itself."""
    if not text:
        return text
    rooted = _is_separator(text[0], windows)
    if windows:
        if _has_drive(text) or (rooted and _is_separator(text[1:2], True)):
            return text
    elif rooted:
        return text
    if not base:
        raise PathProblem("path.not_absolute", text)
    base = _plain(base, windows)
    root, _ = _split(base, windows)
    if rooted:
        return root[:-1] + text
    return base + ("\\" if windows else "/") + text


def clean(
    text: AnyPath, *, windows: bool | None = None, home: AnyPath | None = None, base: AnyPath | None = None
) -> str:
    """A folder a person typed or pasted, as a full normalized path: without the spaces and the one pair of quotes
    around it, with ``~`` as ``home`` (the user's own folder when not given). A path that is not full is taken from
    ``base`` when given, as a command line takes it from the working folder."""
    windows = _host(windows)
    text = _text(text).strip(_TRIMMED)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTES:
        text = text[1:-1].strip(_TRIMMED)
    text = _plain(text, windows)
    if text[:1] == "~" and (len(text) == 1 or _is_separator(text[1], windows)):
        folder = _own_folder() if home is None else _text(home)
        if not folder:
            raise PathProblem("path.not_absolute", text)
        text = _plain(folder, windows) + text[1:]
    elif base is not None:
        text = _from(_text(base), text, windows)
    root, names = _normal(text, windows)
    if any(_forbidden(part, windows) for part in root.split("\\")[2:4]):
        raise PathProblem("path.forbidden_char", text)
    for name in names:
        key = _name_problem(name, windows)
        if key:
            raise PathProblem(key, text)
    # What is typed is trimmed, so a last name that ends in a space would not be read back as itself.
    if names and names[-1].endswith(" "):
        raise PathProblem("path.trailing_space", text)
    return root + ("\\" if windows else "/").join(names)


def _own_folder() -> str:
    try:
        return str(Path.home())
    except RuntimeError:
        return ""


def real(path: AnyPath) -> Path:
    r"""The full normalized path on this computer, never in the ``\\?\`` form. Links are followed except on Windows,
    where that turns a mapped drive into ``\\server\share``."""
    windows = os.name == "nt"
    text = _plain(_text(path), windows)
    if not text:
        raise PathProblem("path.empty", text)
    try:
        if windows:
            return Path(_plain(os.path.normpath(Path(text).absolute()), windows))
        return Path(os.path.realpath(text))
    except OSError:
        raise PathProblem("path.not_absolute", text) from None


def resolved(path: AnyPath) -> Path:
    r"""The full path on this computer with every link followed, never in the ``\\?\`` form."""
    windows = os.name == "nt"
    text = _plain(_text(path), windows)
    if not text:
        raise PathProblem("path.empty", text)
    try:
        return Path(_plain(os.path.realpath(text), windows))
    except OSError:
        raise PathProblem("path.not_absolute", text) from None


def uri(path: AnyPath, *, windows: bool | None = None) -> str:
    """The ``file:`` URI of a full path, as ``Path.as_uri()`` writes it for the plain form."""
    windows = _host(windows)
    root, names = _normal(_text(path), windows)
    tail = quote("/".join(names), safe="/")
    if not windows:
        return "file:///" + tail
    if root.startswith("\\\\"):
        return "file:" + quote(root.replace("\\", "/"), safe="/") + tail
    return f"file:///{root[:2]}/{tail}"


def long(path: AnyPath, *, windows: bool | None = None) -> str:
    r"""A full path in Windows' ``\\?\`` form, which alone lets some programs take more than 260 characters. Windows
    reads that form as written, so it is normalized here; on other systems it is the normalized path."""
    windows = _host(windows)
    root, names = _normal(_text(path), windows)
    if not windows:
        return root + "/".join(names)
    prefix = "\\\\?\\UNC\\" + root[2:] if root.startswith("\\\\") else "\\\\?\\" + root
    return prefix + "\\".join(names)


def env_list(paths: Iterable[AnyPath], *, existing: AnyPath | None = None, windows: bool | None = None) -> str:
    """The value of a variable such as ``PYTHONPATH``: the paths, then the list already there. Its readers split it
    at the separator even inside a folder name, so a path that holds one is refused."""
    windows = _host(windows)
    separator = ";" if windows else ":"
    entries: list[str] = []
    for path in paths:
        text = _plain(_text(path), windows)
        if not text:
            raise PathProblem("path.empty", text)
        if separator in text:
            raise PathProblem("path.list_separator", text)
        if windows and '"' in text:
            raise PathProblem("path.forbidden_char", text)
        entries.append(text)
    if existing:
        entries.append(_text(existing))
    return separator.join(entries)


def env_entries(value: AnyPath, *, windows: bool | None = None) -> list[str]:
    """The entries of a variable such as ``PATH``, split where its readers split it. Windows has entries in
    quotes and no name there holds one, so the quotes are left out."""
    windows = _host(windows)
    entries = _text(value).split(";" if windows else ":")
    if windows:
        entries = [entry.replace('"', "") for entry in entries]
    return [entry for entry in entries if entry]


def from_env(name: str) -> str | None:
    """The path in the variable ``name``, read as one typed on a command line (:func:`clean`, from the working
    folder); None when the variable holds nothing."""
    try:
        return clean(os.environ.get(name, ""), base=Path.cwd())
    except PathProblem as problem:
        if problem.key == "path.empty":
            return None
        raise


def check_length(path: AnyPath, limit: int) -> None:
    """Refuses a path longer than ``limit``, counted as Windows counts it (UTF-16 units)."""
    text = _text(path)
    if len(text.encode("utf-16-le")) // 2 > limit:
        raise PathProblem("path.too_long", text)
