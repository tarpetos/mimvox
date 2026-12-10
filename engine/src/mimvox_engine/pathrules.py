"""Every path in the form its consumer takes, or a :class:`PathProblem` with a stable key; never anything in between.
Standard library only, Python 3.12: setup.py loads this file by path. ``crates/paths`` holds the same rules in Rust,
and both are tested with ``engine/tests/path_cases.json``.

With ``windows`` given, a function only reads its arguments (the rules of that system, on any system). Without it,
it is this computer's: ``~`` and the working folder are asked for when the text needs them and never otherwise, and
``..`` is taken on the disk where the system takes it there."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import quote

KEYS = frozenset(
    {
        "path.empty",
        "path.not_absolute",
        "path.not_unicode",
        "path.not_normal",
        "path.device",
        "path.forbidden_char",
        "path.reserved_name",
        "path.trailing_dot",
        "path.trailing_space",
        "path.too_long",
        "path.list_separator",
    }
)

# Around a pasted path: spaces, line ends and the direction marks Explorer's "Copy as path" adds.
_TRIMMED = " \t\r\n\u202a\u202c"
_QUOTES = "\"'"
# A path that is not full and starts with one of these was meant as another path, not as a folder of that name.
_MISREAD = " \"'\u201c\u201d\u2018\u2019"
_FORBIDDEN = '<>:"|?*'
# The names ntpath.isreserved() knows (Python 3.13), which follow "Naming Files, Paths, and Namespaces".
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{port}{n}" for port in ("COM", "LPT") for n in "123456789\u00b9\u00b2\u00b3"}
)

# What separates the entries of ``PATH`` on this computer.
LIST_SEPARATOR = ";" if os.name == "nt" else ":"

type AnyPath = str | bytes | os.PathLike[str] | os.PathLike[bytes]
type Asked = AnyPath | Callable[[], AnyPath] | None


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


def _is_control(char: str) -> bool:
    """C0, DEL, C1, the line and paragraph separators and the marks that turn the direction of text."""
    code = ord(char)
    return code < 32 or 127 <= code < 160 or 0x2028 <= code <= 0x202E or 0x2066 <= code <= 0x2069


def _name_problem(name: str, windows: bool) -> str | None:
    if any(_is_control(char) or (windows and char in _FORBIDDEN) for char in name):
        return "path.forbidden_char"
    if not windows:
        return None
    if name.partition(".")[0].rstrip(" ").upper() in _RESERVED:
        return "path.reserved_name"
    if name.endswith("."):
        return "path.trailing_dot"
    if name.endswith(" "):
        return "path.trailing_space"
    return None


def _plain(text: str, windows: bool) -> str:
    if not windows or not _is_device(text):
        return text
    rest = text[4:]
    if text[2] == "?" and rest[:3].isascii() and rest[:3].upper() == "UNC" and _is_separator(rest[3:4] or "x", True):
        found = "\\\\" + rest[4:]
        names = rest[4:]
    elif text[2] == "?" and _has_drive(rest) and _is_separator(rest[2:3] or "x", True):
        found = rest
        names = rest[3:]
    else:
        raise PathProblem("path.device", text)
    if _is_device(found):
        raise PathProblem("path.device", text)
    if text.startswith("\\\\?\\"):
        # Windows takes this form as written, and the plain form not: only a path both read alike is converted.
        if "/" in rest:
            raise PathProblem("path.forbidden_char", text)
        written = names.split("\\")
        for name in written[:-1] if written[-1] == "" else written:
            if name in {"", ".", ".."}:
                raise PathProblem("path.not_normal", text)
            key = _name_problem(name, True)
            if key:
                raise PathProblem(key, text)
    return found


def plain(path: AnyPath, *, windows: bool | None = None) -> str:
    r"""The path without Windows' ``\\?\`` or ``\\?\UNC\`` prefix, which uv, git and file URIs cannot take. Windows
    reads a name in the two forms differently (a dot or space at its end, ``NUL``, ``..``): such a path is refused."""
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
            if names and not windows:
                raise PathProblem("path.not_normal", text)
            if names:
                names.pop()
        elif segment not in {"", "."}:
            names.append(segment)
    return root, names


def _joined(root: str, names: list[str], windows: bool) -> str:
    return root + ("\\" if windows else "/").join(names)


def normal(path: AnyPath, *, windows: bool | None = None) -> str:
    """A full path as it is written once ``.`` and doubled separators are gone; nothing on disk is read. ``..`` is
    taken out as Windows takes it out, before any link. Elsewhere only the disk knows where a ``..`` after a name
    leads, so there it is ``path.not_normal``."""
    windows = _host(windows)
    return _joined(*_normal(_text(path), windows), windows)


def _checked(text: str, windows: bool) -> str:
    """The normalized full path, with every name one the system can hold."""
    root, names = _normal(text, windows)
    for name in [*root.split("\\")[2:4], *names]:
        key = _name_problem(name, windows)
        if key:
            raise PathProblem(key, text)
    return _joined(root, names, windows)


def _is_full(text: str, windows: bool) -> bool:
    if not windows:
        return text.startswith("/")
    return (_has_drive(text) and _is_separator(text[2:3] or "x", True)) or (
        _is_separator(text[:1] or "x", True) and _is_separator(text[1:2] or "x", True)
    )


def _asked(value: Asked) -> str:
    return _text(value() if callable(value) else value)


def _written(text: str, *, typed: bool, windows: bool, home: Asked, base: Asked) -> str:
    """``text`` as a full path, not yet normalized. ``home`` and ``base`` are asked for only when it needs them."""
    if typed:
        text = text.strip(_TRIMMED)
        if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTES:
            text = text[1:-1].strip(_TRIMMED)
    if not text:
        raise PathProblem("path.empty", text)
    text = _plain(text, windows)
    if text[0] == "~":
        if home is None or (len(text) > 1 and not _is_separator(text[1], windows)):
            raise PathProblem("path.not_absolute", text)
        folder = _plain(_asked(home), windows)
        if not _is_full(folder, windows):
            raise PathProblem("path.not_absolute", text)
        return folder + text[1:]
    if _is_full(text, windows):
        return text
    if base is None or text[0] in _MISREAD or (windows and _has_drive(text)):
        raise PathProblem("path.not_absolute", text)
    folder = _plain(_asked(base), windows)
    root, _ = _split(folder, windows) if folder else ("", [])
    if not root:
        raise PathProblem("path.not_absolute", text)
    if _is_separator(text[0], windows):
        return root[:-1] + text
    return folder + ("\\" if windows else "/") + text


def _cwd() -> str:
    try:
        return os.getcwd()
    except OSError:
        raise PathProblem("path.not_absolute", "") from None


def _home() -> str:
    if os.name == "nt":
        return os.environ.get("USERPROFILE", "")
    found = os.environ.get("HOME")
    if found is None:
        import pwd

        try:
            found = pwd.getpwuid(os.getuid()).pw_dir
        except KeyError:
            found = ""
    return found


def _walked(text: str, *, every: bool) -> str:
    """``text`` with the links in it followed as the system follows them: all of them, or only those a ``..`` comes
    after. A chain of more than 40 links is refused, as the system refuses to open it."""
    rest = text.split("/")[::-1]
    found = "/"
    links = 0
    while rest:
        part = rest.pop()
        if part in {"", "."}:
            continue
        if part == "..":
            found = found[: found.rindex("/")] or "/"
            continue
        following = found.rstrip("/") + "/" + part
        try:
            target = os.readlink(following) if every or ".." in rest else None
        except (OSError, ValueError):
            target = None
        if target is None:
            found = following
            continue
        links += 1
        if links > 40:
            raise PathProblem("path.not_normal", text)
        if target.startswith("/"):
            found = "/"
        rest.extend(target.split("/")[::-1])
    return found


def _taken(text: AnyPath, *, typed: bool, windows: bool | None, home: Asked, base: Asked) -> str:
    here = windows is None
    windows = _host(windows)
    full = _written(_text(text), typed=typed, windows=windows, home=_home if here and home is None else home, base=base)
    if here and not windows and "/.." in full:
        full = _text(_walked(full, every=False))
    return _checked(full, windows)


def clean(text: AnyPath, *, windows: bool | None = None, home: Asked = None) -> str:
    """A folder a person typed or pasted into a field that shows it back, as a full normalized path: without the
    spaces, direction marks and the one pair of quotes around it, with ``~`` as ``home`` (the user's own folder)."""
    return _taken(text, typed=True, windows=windows, home=home, base=None)


def exact(text: AnyPath, *, windows: bool | None = None, home: Asked = None, base: Asked = None) -> str:
    """A path from a file, a variable or a command line, as a full normalized path: nothing around it is taken
    away. One that is not full is taken from ``base`` when given, and is refused when it starts with a space, a quote
    or ``~name``, which would make a folder of that name there."""
    return _taken(text, typed=False, windows=windows, home=home, base=base)


def given(text: AnyPath) -> str:
    """:func:`exact` for a command line or a variable of this computer: a path that is not full is taken from the
    working folder, which is not looked at for a full one."""
    return exact(text, base=_cwd)


def from_env(name: str) -> str | None:
    """The path in the variable ``name`` (:func:`given`); None when the variable holds nothing."""
    value = os.environ.get(name)
    return given(value) if value else None


def _on_this_computer(path: AnyPath, *, follow: bool) -> Path:
    windows = os.name == "nt"
    text = _written(_text(path), typed=False, windows=windows, home=None, base=_cwd)
    if not windows:
        found = _walked(text, every=True)
    else:
        try:
            found = os.path.realpath(text) if follow else os.path.abspath(text)
        except (OSError, ValueError):
            raise PathProblem("path.not_absolute", text) from None
    # The system's answer is held to the rules too: Windows makes `*:\` of `*:`, and a link can lead to any name.
    return Path(_checked(_text(found), windows))


def real(path: AnyPath) -> Path:
    r"""The full normalized path on this computer, never in the ``\\?\`` form. Links are followed except on Windows,
    where that turns a mapped drive into ``\\server\share``."""
    return _on_this_computer(path, follow=os.name != "nt")


def resolved(path: AnyPath) -> Path:
    r"""The full normalized path on this computer with every link followed, never in the ``\\?\`` form."""
    return _on_this_computer(path, follow=True)


def _anchor(path: str) -> tuple[tuple[int, int] | None, tuple[str, ...]]:
    """What the deepest part of ``path`` that is on disk is there, and the names after it."""
    after: list[str] = []
    while True:
        try:
            found = os.stat(path)
        except (OSError, ValueError):
            parent, name = os.path.split(path)
            if parent == path:
                return None, (path, *reversed(after))
            after.append(name)
            path = parent
        else:
            return (found.st_dev, found.st_ino), tuple(reversed(after))


def same(first: AnyPath, second: AnyPath) -> bool:
    """Whether the two name one place on this computer. The disk is asked, so letter case and the form of accented
    letters count exactly where the system makes them count; names not on disk yet are compared as written."""
    return _anchor(str(resolved(first))) == _anchor(str(resolved(second)))


def inside(path: AnyPath, folder: AnyPath) -> bool:
    """Whether ``path`` is ``folder`` or under it, by :func:`same`."""
    wanted = _anchor(str(resolved(folder)))
    place = resolved(path)
    return any(_anchor(str(part)) == wanted for part in (place, *place.parents))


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
    reads that form as written, so a name it reads otherwise in the plain form is refused; on other systems it is
    the normalized path."""
    windows = _host(windows)
    if not windows:
        return _joined(*_normal(_text(path), windows), windows)
    text = _checked(_text(path), windows)
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def check_separator(path: AnyPath, *, windows: bool | None = None) -> None:
    """Refuses a folder whose path holds the character that separates the entries of ``PATH``: its tools could not
    be put on such a list."""
    text = _text(path)
    if (";" if _host(windows) else ":") in text:
        raise PathProblem("path.list_separator", text)


def _opaque(value: AnyPath) -> str:
    """A list as text, with a byte that is not Unicode kept the way ``os.environ`` keeps it. ``os.fsdecode`` refuses
    such a byte on Windows."""
    value = os.fspath(value)
    return value.decode(sys.getfilesystemencoding(), "surrogateescape") if isinstance(value, bytes) else value


def env_list(paths: Iterable[AnyPath], *, existing: AnyPath | None = None, windows: bool | None = None) -> str:
    """The value of a variable such as ``PYTHONPATH``: the paths, then the list already there, which is kept as it
    is. Each path has to be a full normalized one, and without the separator: the readers of a list split it even
    inside a folder name."""
    windows = _host(windows)
    separator = ";" if windows else ":"
    entries: list[str] = []
    for path in paths:
        text = _text(path)
        if not text:
            raise PathProblem("path.empty", text)
        text = _plain(text, windows)
        if _checked(text, windows) != text:
            raise PathProblem("path.not_normal", text)
        check_separator(text, windows=windows)
        entries.append(text)
    if existing:
        entries.append(_opaque(existing))
    return separator.join(entries)


def env_entries(value: AnyPath, *, windows: bool | None = None) -> list[str]:
    """The entries of a variable such as ``PATH``, each as it is written there, also one that is not Unicode. On
    Windows quotes keep a ``;`` inside an entry and are not part of it, as cmd and Rust's ``split_paths`` read."""
    text = _opaque(value)
    if not _host(windows):
        return [entry for entry in text.split(":") if entry]
    entries = [""]
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
        elif char == ";" and not quoted:
            entries.append("")
        else:
            entries[-1] += char
    return [entry for entry in entries if entry]


def check_length(path: AnyPath, limit: int) -> None:
    """Refuses a path longer than ``limit``, counted as Windows counts it (UTF-16 units)."""
    text = _text(path)
    if len(text.encode("utf-16-le")) // 2 > limit:
        raise PathProblem("path.too_long", text)
