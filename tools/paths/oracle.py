"""What this computer does with file names and paths, asked of the system itself.

    python oracle.py --out result.json

Needs Python 3.10 or newer and nothing else, and asks nothing. Its files are made in a new folder under the temporary
folder (``--dir`` names another place) and removed again; everything it saw goes into the one file. Exit code 0: every
claim held; 1: one did not, or something was left behind; 2: the run itself failed, and the file says why.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import platform
import stat
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
SEP = "\\" if WINDOWS else "/"
EVERYWHERE, ON_WINDOWS, ON_POSIX = "", "windows", "posix"
MARK_SIZE = 200

NAMES: tuple[tuple[str, str, str], ...] = (
    ("plain", "voice.wav", EVERYWHERE),
    ("word", "Voice", EVERYWHERE),
    ("space-inside", "My Voice.wav", EVERYWHERE),
    ("space-first", " voice", EVERYWHERE),
    ("space-last", "Voice ", EVERYWHERE),
    ("dot-last", "Voice.", EVERYWHERE),
    ("dots-last", "Voice..", EVERYWHERE),
    ("dot-space-last", "Voice. ", EVERYWHERE),
    ("space-dot-last", "Voice .", EVERYWHERE),
    ("dot-first", ".voice", EVERYWHERE),
    ("only-space", " ", EVERYWHERE),
    ("only-dots", "...", EVERYWHERE),
    ("con", "CON", EVERYWHERE),
    ("prn", "PRN", EVERYWHERE),
    ("aux", "aux", EVERYWHERE),
    ("nul", "nul", EVERYWHERE),
    ("com1", "COM1", EVERYWHERE),
    ("com0", "COM0", EVERYWHERE),
    ("lpt1", "LPT1", EVERYWHERE),
    ("com-superscript", "COM\u00b9", EVERYWHERE),
    ("conin", "conin$", EVERYWHERE),
    ("conout", "CONOUT$", EVERYWHERE),
    ("aux-wav", "aux.wav", EVERYWHERE),
    ("nul-txt", "nul.txt", EVERYWHERE),
    ("com1-txt", "COM1.txt", EVERYWHERE),
    ("con-air", "Con.Air.1997.mkv", EVERYWHERE),
    ("aux-space", "aux .notes", EVERYWHERE),
    ("prn-two", "prn.tar.gz", EVERYWHERE),
    ("con-dot", "CON.", EVERYWHERE),
    ("con-wide", "\uff23\uff2f\uff2e", EVERYWHERE),
    ("less", "a<b", EVERYWHERE),
    ("greater", "a>b", EVERYWHERE),
    ("colon", "a:b", EVERYWHERE),
    ("quote", 'a"b', EVERYWHERE),
    ("bar", "a|b", EVERYWHERE),
    ("question", "a?b", EVERYWHERE),
    ("star", "a*b", EVERYWHERE),
    ("backslash", "a\\b", ON_POSIX),
    ("control", "a\x01b", EVERYWHERE),
    ("tab", "a\tb", EVERYWHERE),
    ("line", "a\nb", EVERYWHERE),
    ("delete", "a\x7fb", EVERYWHERE),
    ("next-line", "a\u0085b", EVERYWHERE),
    ("right-to-left", "a\u202eb", EVERYWHERE),
    ("isolate", "a\u2066b", EVERYWHERE),
    ("zero-width", "a\u200bb", EVERYWHERE),
    ("zero", "a\x00b", EVERYWHERE),
    ("semicolon", "a;b", EVERYWHERE),
    ("share", "smb-share:server=nas,share=voices", EVERYWHERE),
    ("percent", "%PATH%", EVERYWHERE),
    ("caret", "a^b&c", EVERYWHERE),
    ("dollar", "$HOME", EVERYWHERE),
    ("backtick", "`x`", EVERYWHERE),
    ("apostrophe", "it's", EVERYWHERE),
    ("tilde", "~", EVERYWHERE),
    ("tilde-user", "~user", EVERYWHERE),
    ("dash", "-rf", EVERYWHERE),
    ("hash", "#a", EVERYWHERE),
    ("brackets", "[x]{y}(z)", EVERYWHERE),
    ("bang", "a!b=c,d+e@f", EVERYWHERE),
    ("composed", "\u00e9.txt", EVERYWHERE),
    ("decomposed", "e\u0301.txt", EVERYWHERE),
    ("lower", "case.txt", EVERYWHERE),
    ("upper", "CASE.TXT", EVERYWHERE),
    ("cyrillic", "\u0410\u043d\u0434\u0440\u0456\u0439.wav", EVERYWHERE),
    ("cjk", "\u58f0\u97f3.wav", EVERYWHERE),
    ("emoji", "\U0001f399\ufe0f voice.wav", EVERYWHERE),
    ("half-pair", "a\ud800b", ON_WINDOWS),
    ("not-utf8", "a\udcffb", ON_POSIX),
)

LENGTHS: tuple[tuple[str, str], ...] = (
    ("ascii-255", "a" * 255),
    ("ascii-256", "a" * 256),
    ("cyrillic-127", "\u044f" * 127),
    ("cyrillic-128", "\u044f" * 128),
    ("cyrillic-255", "\u044f" * 255),
    ("emoji-63", "\U0001f399" * 63),
    ("emoji-64", "\U0001f399" * 64),
    ("emoji-127", "\U0001f399" * 127),
)

FOLDERS = ("sub", "elsewhere/deep", "\u00e9")
FILES = ("present", "file", "sub/inner", "elsewhere/sibling", "\u00e9/inner")
PATHS: tuple[tuple[str, str, str], ...] = (
    ("through-folder", "sub/../present", EVERYWHERE),
    ("through-file", "file/../present", EVERYWHERE),
    ("through-missing", "missing/../present", EVERYWHERE),
    ("through-link-up", "link/../sibling", EVERYWHERE),
    ("through-link-flat", "link/../present", EVERYWHERE),
    ("through-dangling", "dangling/../present", ON_POSIX),
    ("through-loop", "loop/../present", ON_POSIX),
    ("dot", "sub/./inner", EVERYWHERE),
    ("doubled", "sub//inner", EVERYWHERE),
    ("file-slash", "present/", EVERYWHERE),
    ("file-dot", "present/.", EVERYWHERE),
    ("folder-slash", "sub/", EVERYWHERE),
    ("folder-dot", "sub/.", EVERYWHERE),
    ("up-and-back", "sub/../sub/inner", EVERYWHERE),
    ("link", "link", EVERYWHERE),
    ("hard-link", "hard", EVERYWHERE),
    ("other-case", "SUB/INNER", EVERYWHERE),
    ("other-form", "e\u0301/inner", EVERYWHERE),
    ("folder-dot-last", "sub./inner", ON_WINDOWS),
    ("folder-space-last", "sub /inner", ON_WINDOWS),
    ("file-dot-last", "sub/inner.", ON_WINDOWS),
)
# Written with `/` on Windows too, where the others are written with `\`.
OTHER_SEPARATOR = ("other-separator", "sub/inner")


def here(where: str) -> bool:
    return where == EVERYWHERE or (where == ON_WINDOWS) == WINDOWS


def code(error: BaseException) -> str:
    if isinstance(error, OSError):
        if WINDOWS and getattr(error, "winerror", None):
            return f"E{error.winerror}"
        if error.errno is not None:
            return errno.errorcode.get(error.errno, f"E{error.errno}")
    return f"X:{type(error).__name__}"


class Windows:
    READ, WRITE, SHARE_ALL = 0x80000000, 0x40000000, 7
    CREATE_NEW, OPEN_EXISTING = 1, 3
    NORMAL, FOLDER, REPARSE = 0x80, 0x10, 0x400
    # FILE_FLAG_BACKUP_SEMANTICS: without it a folder cannot be opened.
    ANY_KIND = 0x02000000
    ON_DISK = 1

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes as w

        self.ctypes, self.types = ctypes, w
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = w.HANDLE
        k.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
        k.GetFileType.restype = w.DWORD
        k.GetFileType.argtypes = (w.HANDLE,)
        k.GetFileInformationByHandle.argtypes = (w.HANDLE, w.LPVOID)
        k.GetFinalPathNameByHandleW.restype = w.DWORD
        k.GetFinalPathNameByHandleW.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
        k.CloseHandle.argtypes = (w.HANDLE,)
        k.ReadFile.argtypes = (w.HANDLE, w.LPVOID, w.DWORD, w.LPDWORD, w.LPVOID)
        k.WriteFile.argtypes = (w.HANDLE, w.LPCVOID, w.DWORD, w.LPDWORD, w.LPVOID)
        k.GetFullPathNameW.restype = w.DWORD
        k.GetFullPathNameW.argtypes = (w.LPCWSTR, w.DWORD, w.LPWSTR, w.LPVOID)
        k.FindFirstFileW.restype = w.HANDLE
        k.FindFirstFileW.argtypes = (w.LPCWSTR, ctypes.POINTER(w.WIN32_FIND_DATAW))
        k.FindNextFileW.argtypes = (w.HANDLE, ctypes.POINTER(w.WIN32_FIND_DATAW))
        k.FindClose.argtypes = (w.HANDLE,)
        k.CreateDirectoryW.argtypes = (w.LPCWSTR, w.LPVOID)
        k.DeleteFileW.argtypes = (w.LPCWSTR,)
        k.RemoveDirectoryW.argtypes = (w.LPCWSTR,)
        k.GetVolumePathNameW.argtypes = (w.LPCWSTR, w.LPWSTR, w.DWORD)
        k.GetVolumeInformationW.argtypes = (
            w.LPCWSTR,
            w.LPWSTR,
            w.DWORD,
            w.LPVOID,
            w.LPVOID,
            w.LPVOID,
            w.LPWSTR,
            w.DWORD,
        )
        self.no_handle = ctypes.c_void_p(-1).value

    def failure(self) -> OSError:
        return self.ctypes.WinError(self.ctypes.get_last_error())

    @staticmethod
    def whole(text: str) -> str:
        # A zero character ends the text for Windows, which would then be asked about another path.
        if "\0" in text:
            raise ValueError("a zero character")
        return text

    @staticmethod
    def exact(path: str) -> str:
        r"""``path`` in the form Windows takes as it is written (``\\?\``): nothing dropped, no device read into it."""
        return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path

    def _open(self, path: str, access: int, how: int, flags: int = 0) -> int:
        handle = self.k.CreateFileW(self.whole(path), access, self.SHARE_ALL, None, how, flags, None)
        if handle == self.no_handle or handle is None:
            raise self.failure()
        return handle

    def _write(self, path: str, mark: str, how: int) -> None:
        handle = self._open(path, self.WRITE, how, self.NORMAL)
        try:
            data, written = mark.encode("ascii"), self.types.DWORD()
            if not self.k.WriteFile(handle, data, len(data), self.ctypes.byref(written), None):
                raise self.failure()
        finally:
            self.k.CloseHandle(handle)

    def _read(self, path: str) -> str:
        handle = self._open(path, self.READ, self.OPEN_EXISTING)
        try:
            data, got = self.ctypes.create_string_buffer(MARK_SIZE), self.types.DWORD()
            if not self.k.ReadFile(handle, data, MARK_SIZE, self.ctypes.byref(got), None):
                raise self.failure()
            return data.raw[: got.value].decode("ascii", "replace")
        finally:
            self.k.CloseHandle(handle)

    def _named(self, handle: int) -> str | None:
        r"""``GetFinalPathNameByHandleW``: the path Windows itself gives for what is open, in the ``\\?\`` form."""
        size = 1024
        while True:
            found = self.ctypes.create_unicode_buffer(size)
            length = self.k.GetFinalPathNameByHandleW(handle, found, size, 0)
            if not length:
                return None
            if length < size:
                return found[:length]
            size = length + 1

    def full(self, text: str) -> str:
        """``GetFullPathNameW``: the path Windows makes of ``text`` before it opens anything."""
        size = 512
        while True:
            found = self.ctypes.create_unicode_buffer(size)
            length = self.k.GetFullPathNameW(self.whole(text), size, found, None)
            if not length:
                raise self.failure()
            if length < size:
                return found[:length]
            size = length + 1

    def raw_folder(self, path: str) -> None:
        if not self.k.CreateDirectoryW(self.exact(path), None):
            raise self.failure()

    def raw_create(self, folder: str, name: str, mark: str) -> None:
        self._write(self.exact(folder + SEP + name), mark, self.CREATE_NEW)

    def raw_read(self, folder: str, name: str) -> str:
        return self._read(self.exact(folder + SEP + name))

    def _entries(self, folder: str) -> list[tuple[str, int]]:
        found = self.types.WIN32_FIND_DATAW()
        handle = self.k.FindFirstFileW(self.exact(folder) + "\\*", self.ctypes.byref(found))
        if handle == self.no_handle or handle is None:
            raise self.failure()
        entries = []
        try:
            while True:
                if found.cFileName not in (".", ".."):
                    entries.append((found.cFileName, found.dwFileAttributes))
                if not self.k.FindNextFileW(handle, self.ctypes.byref(found)):
                    return entries
        finally:
            self.k.FindClose(handle)

    def raw_listing(self, folder: str) -> list[str]:
        return [name for name, _ in self._entries(folder)]

    def look(self, text: str) -> dict[str, Any]:
        """What an ordinary program reaches under ``text``. A device is never read: it is only asked what it is."""
        try:
            handle = self._open(text, 0, self.OPEN_EXISTING, self.ANY_KIND)
        except Exception as error:
            return {"kind": code(error)}
        try:
            facts = (self.types.DWORD * 13)()
            on_disk = self.k.GetFileType(handle) == self.ON_DISK
            if not on_disk or not self.k.GetFileInformationByHandle(handle, facts):
                return {"kind": "device"}
            named = self._named(handle)
            if facts[0] & self.FOLDER:
                return {"kind": "dir", "named": named}
        finally:
            self.k.CloseHandle(handle)
        try:
            return {"kind": "file", "mark": self._read(text), "named": named}
        except Exception as error:
            return {"kind": "file", "read": code(error), "named": named}

    def make(self, text: str, mark: str) -> str:
        """An ordinary program creating ``text``. Nothing is written until the system says it is a file on a disk."""
        try:
            handle = self._open(text, 0, self.CREATE_NEW, self.NORMAL)
        except Exception as error:
            return code(error)
        on_disk = self.k.GetFileType(handle) == self.ON_DISK
        self.k.CloseHandle(handle)
        if not on_disk:
            return "device"
        try:
            self._write(text, mark, self.OPEN_EXISTING)
        except Exception as error:
            return "unwritten:" + code(error)
        return "file"

    def link(self, link: str, folder: str) -> None:
        import _winapi

        _winapi.CreateJunction(folder, link)

    def wipe(self, folder: str) -> None:
        for name, kind in self._entries(folder):
            path = folder + SEP + name
            if kind & self.FOLDER and not kind & self.REPARSE:
                self.wipe(path)
            elif kind & self.FOLDER:
                self.k.RemoveDirectoryW(self.exact(path))
            else:
                self.k.DeleteFileW(self.exact(path))
        self.k.RemoveDirectoryW(self.exact(folder))

    def facts(self, folder: str) -> dict[str, Any]:
        import winreg

        version = sys.getwindowsversion()
        facts: dict[str, Any] = {"key": f"windows-{version.build}", "build": version.build}
        for place, names in (
            (
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
                ("ProductName", "DisplayVersion", "EditionID", "InstallationType", "UBR"),
            ),
            (r"SYSTEM\CurrentControlSet\Control\FileSystem", ("LongPathsEnabled",)),
        ):
            with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, place) as key:
                for name in names:
                    with contextlib.suppress(OSError):
                        facts[name] = winreg.QueryValueEx(key, name)[0]
        volume, kind = self.ctypes.create_unicode_buffer(512), self.ctypes.create_unicode_buffer(64)
        if self.k.GetVolumePathNameW(folder, volume, 512) and self.k.GetVolumeInformationW(
            volume.value, None, 0, None, None, None, kind, 64
        ):
            facts["file_system"] = kind.value
        return facts


class Posix:
    def raw_folder(self, path: str) -> None:
        os.mkdir(os.fsencode(path))

    def raw_create(self, folder: str, name: str, mark: str) -> None:
        file = os.open(os.fsencode(folder + SEP + name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(file, mark.encode("ascii"))
        finally:
            os.close(file)

    def raw_read(self, folder: str, name: str) -> str:
        return self.look(folder + SEP + name).get("mark", "")

    def raw_listing(self, folder: str) -> list[str]:
        return [os.fsdecode(name) for name in os.listdir(os.fsencode(folder))]

    @staticmethod
    def _named(file: int) -> str | None:
        """The path the system itself gives for what is open: ``F_GETPATH`` on macOS, ``/proc/self/fd`` on Linux."""
        try:
            if MAC:
                import fcntl

                return os.fsdecode(fcntl.fcntl(file, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))
            return os.fsdecode(os.readlink(f"/proc/self/fd/{file}".encode()))
        except OSError:
            return None

    def look(self, text: str) -> dict[str, Any]:
        """What a program reaches under ``text``. Only a file is read."""
        try:
            # O_NONBLOCK: a pipe or a device is never waited for.
            file = os.open(os.fsencode(text), os.O_RDONLY | os.O_NONBLOCK)
        except Exception as error:
            return {"kind": code(error)}
        try:
            kind = os.fstat(file).st_mode
            if stat.S_ISDIR(kind):
                return {"kind": "dir", "named": self._named(file)}
            if not stat.S_ISREG(kind):
                return {"kind": "device"}
            mark = os.read(file, MARK_SIZE).decode("ascii", "replace")
            return {"kind": "file", "mark": mark, "named": self._named(file)}
        finally:
            os.close(file)

    def link(self, link: str, folder: str) -> None:
        os.symlink(os.fsencode(folder), os.fsencode(link))

    def wipe(self, folder: str) -> None:
        with os.scandir(os.fsencode(folder)) as entries:
            for entry in list(entries):
                if entry.is_dir(follow_symlinks=False):
                    self.wipe(os.fsdecode(entry.path))
                else:
                    os.unlink(entry.path)
        os.rmdir(os.fsencode(folder))

    def facts(self, folder: str) -> dict[str, Any]:
        facts: dict[str, Any] = {"key": "darwin" if MAC else "linux"}
        with contextlib.suppress(OSError, subprocess.SubprocessError, IndexError):
            asked = ["mount"] if MAC else ["df", "-P", "-T", folder]
            lines = subprocess.run(asked, capture_output=True, text=True, timeout=30, check=False).stdout.splitlines()
            if not MAC:
                facts["file_system"] = lines[1].split()[1]
                return facts
            device = os.stat(folder).st_dev
            for line in lines:
                place, _, kind = line.partition(" on ")[2].rpartition(" (")
                with contextlib.suppress(OSError):
                    if place and os.stat(place).st_dev == device:
                        facts["file_system"] = kind.split(",")[0].rstrip(")")
        return facts


def python_full(text: str) -> str:
    """Windows: what ``os.path.abspath`` asks. Elsewhere: Python's own walk through the links."""
    try:
        if WINDOWS:
            import nt

            return nt._getfullpathname(text)
        return os.path.realpath(text, strict=True)
    except Exception as error:
        return code(error)


def python_view(text: str, on_disk: bool) -> dict[str, Any]:
    """What ``os.stat`` and ``open`` give. Read only when the system said ``text`` is a file on a disk."""
    try:
        found = os.stat(text)
    except Exception as error:
        return {"kind": code(error)}
    kind = "dir" if stat.S_ISDIR(found.st_mode) else "file" if stat.S_ISREG(found.st_mode) else "device"
    seen: dict[str, Any] = {"kind": kind, "identity": [found.st_dev, found.st_ino]}
    if kind == "file" and on_disk:
        try:
            with open(text, "rb") as file:
                seen["mark"] = file.read(MARK_SIZE).decode("ascii", "replace")
        except Exception as error:
            seen["read"] = code(error)
    return seen


def tried(call: Any, *args: Any) -> str:
    try:
        call(*args)
    except Exception as error:
        return code(error)
    return "ok"


def reached(seen: dict[str, Any] | None) -> str | None:
    """The file that was reached (by what is written in it), ``dir`` for a folder, None for anything else."""
    if not seen:
        return None
    return seen.get("mark") if seen["kind"] == "file" else "dir" if seen["kind"] == "dir" else None


def alike(one: dict[str, Any], other: dict[str, Any]) -> bool:
    return reached(one) == reached(other) and (one["kind"] == "file") == (other["kind"] == "file")


def units(text: str) -> str:
    return (text.encode("utf-16-le", "surrogatepass") if WINDOWS else os.fsencode(text)).hex()


def text_of(written: str) -> str:
    data = bytes.fromhex(written)
    return data.decode("utf-16-le", "surrogatepass") if WINDOWS else os.fsdecode(data)


def rust_views(program: str, root: str, asked: list[tuple[str, bool]], folders: list[str]) -> dict[str, Any]:
    """What the program of ``crates/path-view`` answers: Rust's standard library asked about the same paths."""
    questions, answers = Path(root, "asked.txt"), Path(root, "answered.txt")
    lines = [f"{'P' if on_disk else 'S'} {units(text)}\n" for text, on_disk in asked]
    lines += [f"L {units(folder)}\n" for folder in folders]
    questions.write_text("".join(lines), encoding="ascii", newline="\n")
    done = subprocess.run([program, questions, answers], capture_output=True, text=True, timeout=300, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{program} ended with {done.returncode}: {done.stderr.strip()}")
    lines = answers.read_text(encoding="ascii").splitlines()
    questions.unlink()
    answers.unlink()
    if len(lines) != len(asked) + len(folders):
        raise RuntimeError(f"{program} gave {len(lines)} answers to {len(asked) + len(folders)} questions")
    views: dict[str, Any] = {}
    for (text, _), line in zip(asked, lines):
        full, kind, mark = line.split(" ")
        seen: dict[str, Any] = {"kind": kind, "full": text_of(full[1:]) if full != "-" else None}
        if mark != "-":
            seen["mark"] = bytes.fromhex(mark[1:]).decode("ascii", "replace")
        views[text] = seen
    for folder, line in zip(folders, lines[len(asked) :]):
        views[folder] = None if line == "!" else sorted(text_of(name) for name in line[1:].split(",") if name)
    return views


class Run:
    def __init__(self, root: str, view: str | None) -> None:
        self.system: Any = Windows() if WINDOWS else Posix()
        self.root, self.view = root, view
        self.roots = [root]
        self.names: dict[str, dict[str, Any]] = {}
        self.paths: dict[str, dict[str, Any]] = {}
        self.lengths: dict[str, dict[str, Any]] = {}
        self.listings: dict[str, dict[str, Any]] = {}
        self.notes: dict[str, str] = {}
        self.claims: list[dict[str, Any]] = []

    def short(self, text: str | None) -> str | None:
        if isinstance(text, str):
            for root in self.roots:
                text = text.replace(root, "{dir}")
        return text

    def seen(self, text: str) -> dict[str, Any]:
        """Every way ``text`` is asked about: the system, what the system makes of the text, and Python."""
        system = self.system
        look = system.look(text)
        record: dict[str, Any] = {"text": text, "look": look, "python": python_view(text, look["kind"] == "file")}
        record["python_full"] = python_full(text)
        if WINDOWS:
            try:
                record["full"] = system.full(text)
            except Exception as error:
                record["full"] = None
                record["full_error"] = code(error)
            if record["full"] and record["full"] != text and not record["full"].startswith("\\\\.\\"):
                record["look_full"] = system.look(record["full"])
        return record

    def listing(self, folder: str) -> list[str]:
        raw = sorted(self.system.raw_listing(folder))
        try:
            python: Any = sorted(os.listdir(folder))
        except Exception as error:
            python = code(error)
        self.listings[folder] = {"raw": raw, "python": python}
        return raw

    def make_names(self) -> None:
        system, folder = self.system, self.root + SEP + "n"
        system.raw_folder(folder)
        cases = [(key, name) for key, name, where in NAMES if here(where)]
        for key, name in cases:
            self.names[key] = {"name": name, "raw": tried(system.raw_create, folder, name, key)}
        held = {}
        for entry in self.listing(folder):
            with contextlib.suppress(Exception):
                held[system.raw_read(folder, entry)] = entry
        for key, name in cases:
            record = self.names[key]
            record["listed"] = "exact" if held.get(key) == name else "as:" + held[key] if key in held else "absent"
            record.update(self.seen(folder + SEP + name))
        if not WINDOWS:
            return
        made = self.root + SEP + "c"
        system.raw_folder(made)
        for at, (key, name) in enumerate(cases):
            alone = made + SEP + str(at)
            system.raw_folder(alone)
            record = self.names[key]
            try:
                record["bare"] = system.full(name)
            except Exception as error:
                record["bare"] = code(error)
            record["made"] = system.make(alone + SEP + name, key)
            record["made_listed"] = system.raw_listing(alone)

    def make_paths(self) -> None:
        system, folder = self.system, self.root + SEP + "p"
        system.raw_folder(folder)
        for name in FOLDERS:
            parts = name.split("/")
            for upto in range(1, len(parts) + 1):
                system.raw_folder(folder + SEP + SEP.join(parts[:upto]))
        for name in FILES:
            parent, _, last = name.rpartition("/")
            system.raw_create(folder + SEP + parent if parent else folder, last, ascii(name)[1:-1])
        deep = folder + SEP + "elsewhere" + SEP + "deep"
        self.notes["link"] = tried(system.link, folder + SEP + "link", deep)
        self.notes["hard"] = tried(os.link, folder + SEP + "present", folder + SEP + "hard")
        if not WINDOWS:
            self.notes["dangling"] = tried(os.symlink, folder + SEP + "missing", folder + SEP + "dangling")
            self.notes["loop"] = tried(os.symlink, folder + SEP + "loop", folder + SEP + "loop")
        cases = [(key, written.replace("/", SEP)) for key, written, where in PATHS if here(where)]
        if WINDOWS:
            cases.append(OTHER_SEPARATOR)
        for key, written in cases:
            self.paths[key] = {"written": written, **self.seen(folder + SEP + written)}
        self.listing(folder)

    def make_lengths(self) -> None:
        system, folder = self.system, self.root + SEP + "l"
        system.raw_folder(folder)
        for key, name in LENGTHS:
            record = self.lengths[key] = {"units": len(name.encode("utf-16-le")) // 2, "bytes": len(name.encode())}
            record["raw"] = tried(system.raw_create, folder, name, key)
        listed = system.raw_listing(folder)
        for key, name in LENGTHS:
            record = self.lengths[key]
            record["listed"] = "exact" if name in listed else "absent"
            record.update(self.seen(folder + SEP + name))
            del record["text"]

    def records(self) -> dict[str, dict[str, Any]]:
        return {**self.names, **{f"path:{key}": record for key, record in self.paths.items()}}

    def ask_rust(self) -> None:
        if not self.view:
            self.notes["rust"] = "not asked: no program was given (--view)"
            return
        records = list(self.records().values())
        folders = list(self.listings)
        try:
            asked = [(record["text"], record["look"]["kind"] == "file") for record in records]
            views = rust_views(self.view, self.root, asked, folders)
        except Exception as error:
            self.notes["rust"] = f"failed: {error}"
            return
        self.notes["rust"] = "asked"
        for record in records:
            record["rust"] = views[record["text"]]
        for folder in folders:
            self.listings[folder]["rust"] = views[folder]

    def claim(self, name: str, says: str, broken: list[str], checked: int) -> None:
        self.claims.append({"claim": name, "says": says, "holds": not broken, "checked": checked, "broken": broken})

    def check_windows(self) -> None:
        broken, checked = [], 0
        for key, record in self.records().items():
            full = record["full"]
            if full is None or full == record["text"]:
                continue
            checked += 1
            through = None if full.startswith("\\\\.\\") else reached(record.get("look_full"))
            if reached(record["look"]) != through:
                broken.append(f"{key}: the text reaches {reached(record['look'])!r}, its full path {through!r}")
        self.claim(
            "open-follows-full-path",
            "A program that opens a path reaches what GetFullPathNameW makes of that path, and nothing on a disk "
            "when that is a device path.",
            broken,
            checked,
        )
        broken, checked = [], 0
        for key, record in self.names.items():
            name = record["name"]
            if record["full"] != record["text"] or ":" in name:
                continue
            if record["listed"] == "exact":
                checked += 1
                if reached(record["look"]) != key:
                    broken.append(f"{key}: the file is there under this name, and opening it gives {record['look']}")
            if record["made"] == "file":
                checked += 1
                if record["made_listed"] != [name]:
                    broken.append(f"{key}: created under this name, the folder holds {record['made_listed']!r}")
        self.claim(
            "unchanged-text-is-the-name",
            "A name GetFullPathNameW leaves as it is, without a colon, is the name of the file that is opened or "
            "created: no other file, no device.",
            broken,
            checked,
        )
        broken, checked = [], 0
        for key, record in self.names.items():
            if record["full"] == record["text"] or record["listed"] != "exact":
                continue
            checked += 1
            if reached(record["look"]) == key:
                broken.append(f"{key}: GetFullPathNameW changes the text, and the file of this name is still reached")
        self.claim(
            "changed-text-is-another-name",
            "A file whose name GetFullPathNameW changes is not reached by that name: refusing the name loses nothing.",
            broken,
            checked,
        )

    def check_posix(self) -> None:
        broken, checked = [], 0
        for key, record in self.names.items():
            if record["raw"] != "ok":
                continue
            checked += 1
            if reached(record["look"]) != key:
                broken.append(f"{key}: created, and opening it gives {record['look']}")
            if not MAC and record["listed"] != "exact":
                broken.append(f"{key}: created, and the folder lists it as {record['listed']}")
        self.claim(
            "a-name-is-kept",
            "A file the system creates is opened by the name it was created with; on Linux the folder lists that "
            "name byte for byte.",
            broken,
            checked,
        )

    def check_named(self) -> None:
        broken, checked = [], 0
        for key, record in self.records().items():
            named = record["look"].get("named")
            if named is None:
                continue
            checked += 1
            parts = named.split("/")
            if not WINDOWS and (not named.startswith("/") or "" in parts[1:] or "." in parts or ".." in parts):
                broken.append(f"{key}: the system names what is open {self.short(named)!r}")
            elif not alike(self.system.look(named), record["look"]):
                broken.append(f"{key}: {self.short(named)!r} does not open what {record['text']!r} opens")
        self.claim(
            "the-system-names-what-is-open",
            "The path the system gives for an open file or folder opens that same file or folder"
            + ("." if WINDOWS else ", and is a full path without `.`, `..` or an empty name."),
            broken,
            checked,
        )

    def check_views(self) -> None:
        records = self.records()
        for view, title in (("python", "Python"), ("rust", "Rust's standard library")):
            if view == "rust" and self.notes.get("rust") != "asked":
                continue
            broken, checked = [], 0
            for key, record in records.items():
                checked += 1
                if not alike(record[view], record["look"]):
                    broken.append(f"{key}: the system gives {record['look']}, {view} {record[view]}")
                full = record["python_full"] if view == "python" else record["rust"]["full"]
                if WINDOWS and full != record["full"] and record["full"] is not None:
                    broken.append(f"{key}: the system makes {record['full']!r} of the text, {view} {full!r}")
            for folder, listed in self.listings.items():
                checked += 1
                if listed[view] != listed["raw"]:
                    broken.append(f"{self.short(folder)}: the system lists {listed['raw']!r}, {view} {listed[view]!r}")
            self.claim(
                f"{view}-sees-what-the-system-does",
                f"{title} reaches the file or folder the system reaches, lists the names the system lists"
                + (", and makes the same full path of a text." if WINDOWS else "."),
                broken,
                checked,
            )
        places: dict[str, set[tuple[int, int]]] = {}
        files: dict[tuple[int, int], set[str]] = {}
        for record in records.values():
            mark, place = reached(record["look"]), record["python"].get("identity")
            if mark and mark != "dir" and place and reached(record["python"]) == mark:
                places.setdefault(mark, set()).add(tuple(place))
                files.setdefault(tuple(place), set()).add(mark)
        broken = [f"the file {mark!r} is in {len(found)} places" for mark, found in places.items() if len(found) > 1]
        broken += [f"one place holds the files {sorted(found)!r}" for found in files.values() if len(found) > 1]
        self.claim(
            "one-file-one-identity",
            "Two paths open the same file exactly when os.stat gives them the same device and file number.",
            broken,
            len(places),
        )

    def summary(self) -> dict[str, Any]:
        """What this system did, without what differs from one computer to the next.

        That is the folder, the error numbers of devices, and whether a console is there.
        """

        def opened(record: dict[str, Any], own: str | None) -> str:
            found = reached(record["look"])
            return "none" if found is None else "this" if found == own else found

        def full(record: dict[str, Any]) -> str:
            if record["full"] is None:
                return "none"
            return "same" if record["full"] == record["text"] else self.short(record["full"]) or ""

        here = os.getcwd().rstrip(SEP)
        names: dict[str, Any] = {}
        for key, record in self.names.items():
            line = {"raw": record["raw"], "listed": record["listed"], "open": opened(record, key)}
            if WINDOWS:
                line["full"] = full(record)
                line["bare"] = "same" if record["bare"] == here + SEP + record["name"] else record["bare"]
                line["bare"] = line["bare"].replace(here, "{cwd}")
                found = record["made_listed"]
                made = "exact" if found == [record["name"]] else "as:" + "|".join(found)
                line["create"] = made if record["made"] == "file" else "none"
            names[key] = line
        paths: dict[str, Any] = {}
        for key, record in self.paths.items():
            line = {"open": opened(record, None), "named": self.short(record["look"].get("named")) or "none"}
            if WINDOWS:
                line["full"] = full(record)
            paths[key] = line
        lengths = {key: {"raw": record["raw"], "listed": record["listed"]} for key, record in self.lengths.items()}
        links = {key: note for key, note in self.notes.items() if key != "rust"}
        return {"names": names, "paths": paths, "lengths": lengths, "links": links}

    def go(self) -> dict[str, Any]:
        named = self.system.look(self.root).get("named")
        if named and named != self.root:
            self.roots.insert(0, named)
        self.make_names()
        self.make_paths()
        self.make_lengths()
        self.ask_rust()
        if WINDOWS:
            self.check_windows()
        else:
            self.check_posix()
        self.check_named()
        self.check_views()
        real = {} if WINDOWS else {key: self.short(record["python_full"]) for key, record in self.paths.items()}
        return {
            "names": self.names,
            "paths": self.paths,
            "lengths": self.lengths,
            "listings": {self.short(folder): listed for folder, listed in self.listings.items()},
            "notes": self.notes,
            "summary": self.summary(),
            "python_real": real,
        }


def differences(known: Any, found: Any, where: str = "") -> list[str]:
    if isinstance(known, dict) and isinstance(found, dict):
        lines = []
        for key in sorted({*known, *found}):
            lines += differences(known.get(key), found.get(key), f"{where}{key}.")
        return lines
    return [] if known == found else [f"{where.rstrip('.')}: recorded {known!r}, now {found!r}"]


def as_recorded(run: Run, folder: str, system: str, summary: dict[str, Any]) -> None:
    try:
        known = json.loads(Path(folder, system + ".json").read_text(encoding="utf-8"))
        broken = differences(known["summary"], summary)
    except FileNotFoundError:
        broken = [f"nothing is recorded for {system} in {folder}"]
    run.claim("as-recorded", f"This system does what is recorded for {system}.", broken, 1)


def plain(text: str) -> str:
    return "".join(letter if " " <= letter <= "~" else ascii(letter)[1:-1] for letter in text)


def table(result: dict[str, Any]) -> list[str]:
    """The summary as lines of plain ASCII, for a log."""
    summary = result["summary"]
    system = ", ".join(f"{key} {value}" for key, value in result["system"].items())
    lines = [f"system: {system}", "python: " + result["python"].split()[0]]
    lines += [
        "",
        "names (raw: created as written; open, full, create: a program asking by the full path; bare: by the name)",
    ]
    for key, line in summary["names"].items():
        name = ascii(result["names"][key]["name"])
        rest = "  ".join(f"{column} {plain(value)}" for column, value in line.items())
        lines.append(f"  {name:<24} {rest}")
    real = result["python_real"]
    lines += ["", "paths" + (" (python_real: os.path.realpath of this Python; no part of a record)" if real else "")]
    for key, line in summary["paths"].items():
        written = "'" + plain(result["paths"][key]["written"]) + "'"
        shown = dict(line, python_real=real[key]) if key in real else line
        rest = "  ".join(f"{column} {plain(value)}" for column, value in shown.items())
        lines.append(f"  {written:<24} {rest}")
    lines += ["", "the longest names (open: by its full path in this folder; no part of a record)"]
    for key, line in summary["lengths"].items():
        found = result["lengths"][key]["look"]["kind"]
        lines.append(f"  {key:<24} raw {line['raw']}  listed {line['listed']}  open {found}")
    lines += ["", "links: " + ", ".join(f"{key} {note}" for key, note in summary["links"].items()), ""]
    return lines


def run(args: argparse.Namespace, result: dict[str, Any]) -> None:
    root, made = None, None
    try:
        root = tempfile.mkdtemp(prefix="mimvox-path-oracle-", dir=args.dir)
        root = root if WINDOWS else os.path.realpath(root)
        made = Run(root, str(Path(args.view).absolute()) if args.view else None)
        result["folder"] = root
        result["system"] = made.system.facts(root)
        result.update(made.go())
        system = result["system"]["key"]
        if args.recorded:
            as_recorded(made, args.recorded, system, result["summary"])
        if args.record:
            Path(args.record).mkdir(parents=True, exist_ok=True)
            record = json.dumps({"system": system, "summary": result["summary"]}, indent=1, sort_keys=True)
            Path(args.record, system + ".json").write_text(record + "\n", encoding="utf-8", newline="\n")
        result["claims"] = made.claims
        held = all(claim["holds"] for claim in made.claims)
        result["verdict"] = "every claim held" if held else "a claim is broken"
    except BaseException as error:
        result["verdict"] = "the run failed"
        result["error"] = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    finally:
        left = []
        if root is not None:
            try:
                (made.system if made else Windows() if WINDOWS else Posix()).wipe(root)
            except BaseException as error:
                left.append(f"{code(error)}: {error}")
            if os.path.lexists(root):
                left.append(root)
        result["left_behind"] = left


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="mimvox-path-oracle.json", help="the one file the results are written to")
    parser.add_argument("--dir", help="make the files in a new folder here, not under the temporary folder")
    parser.add_argument("--view", help="the built program of crates/path-view, to ask Rust's standard library too")
    parser.add_argument("--recorded", help="a folder of what each system did before: this one must do the same")
    parser.add_argument("--record", help="write what this system did into this folder, for --recorded")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
        result: dict[str, Any] = {"oracle": 1, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        result["python"] = sys.version
        result["platform"] = platform.platform()
        run(args, result)
        Path(args.out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
        if "summary" in result:
            print("\n".join(table(result)))
        for claim in result.get("claims", []):
            print(("held    " if claim["holds"] else "BROKEN  ") + f"{claim['claim']} ({claim['checked']} checked)")
            for line in claim["broken"]:
                print("          " + line)
        left = result["left_behind"]
        print(f"{result['verdict']}; left behind: {left or 'nothing'}; written to {args.out}")
        if "error" in result:
            print(result["error"], file=sys.stderr)
            return 2
        return 0 if result["verdict"] == "every claim held" and not left else 1
    except BaseException:
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
