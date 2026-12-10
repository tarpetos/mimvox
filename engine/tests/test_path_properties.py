import contextlib
import importlib.util
import itertools
import json
import ntpath
import os
import posixpath
import re
import sys
import zlib
from pathlib import Path
from urllib.parse import unquote
from urllib.request import url2pathname

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

HERE = Path(__file__).absolute().parent
CASES = json.loads((HERE / "path_cases.json").read_text(encoding="utf-8"))
CORPUS = CASES["corpus"]
WINDOWS = os.name == "nt"


def _load():
    if "mimvox_paths" in sys.modules:
        return sys.modules["mimvox_paths"]
    spec = importlib.util.spec_from_file_location(
        "mimvox_paths", HERE.parent / "src" / "mimvox_engine" / "pathrules.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["mimvox_paths"] = module
    spec.loader.exec_module(module)
    return module


paths = _load()

DEVICE = re.compile(r"[\\/]{2}[?.][\\/]")
VERBATIM = "\\\\?\\"
FULL = re.compile(r"[A-Za-z]:\\|\\\\[^\\/]+\\[^\\/]+\\")
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]")
NAME_KEYS = {"path.forbidden_char", "path.reserved_name", "path.trailing_dot", "path.trailing_space"}
URI_CHARS = re.compile(r"[A-Za-z0-9_.~/%:-]*")
MODES = (True, False)
# Python 3.13 and later: the outside judge of what Windows keeps for itself.
is_reserved = getattr(ntpath, "isreserved", None)


def kept_by_windows(name):
    return is_reserved("D:\\data\\" + name)


def mode(windows):
    return "windows" if windows else "posix"


def home(windows):
    return CASES["home"][mode(windows)]


def base(windows):
    return CORPUS["base"][mode(windows)]


def answer(call, *args, **kwargs):
    """``(True, value)``, or ``(False, key)`` for a refusal; any other exception is the failure looked for."""
    try:
        return True, call(*args, **kwargs)
    except paths.PathProblem as problem:
        refusal = problem
    assert refusal.key in paths.KEYS
    assert isinstance(refusal.path, str)
    return False, refusal.key


def units(text):
    return len(text) + sum(ord(char) > 0xFFFF for char in text)


def names_of(path, windows):
    """The names after the root of a full normalized path; fails when the path is not one."""
    assert "\0" not in path
    if windows:
        root = FULL.match(path)
        assert root, path
        assert not DEVICE.match(path), path
        assert "/" not in path, path
        assert ntpath.isabs(path)
        assert ntpath.normpath(path) == path
        tail = path[root.end() :]
    else:
        assert path.startswith("/"), path
        assert not path.startswith("//"), path
        assert posixpath.isabs(path)
        assert posixpath.normpath(path) == path
        tail = path[1:]
    names = tail.split("\\" if windows else "/") if tail else []
    assert not {"", ".", ".."} & set(names), path
    return names


def written(text):
    """The full POSIX path ``text`` with nothing but its separators and dots tidied."""
    return "/" + "/".join(name for name in text.split("/") if name not in {"", ".", ".."})


def held(path, windows):
    """Fails unless every name of the full normalized ``path`` is one the system can hold."""
    names = names_of(path, windows)
    if path.startswith("\\\\"):
        names = [*path.split("\\")[2:4], *names]
    for name in names:
        assert not CONTROL.search(name), path
        if windows:
            assert not set('<>:"|?*') & set(name), path
            assert not name.endswith((".", " ")), path
            assert not (is_reserved and kept_by_windows(name)), path


def decoded(uri, windows):
    assert uri.startswith("file:")
    assert URI_CHARS.fullmatch(uri), uri
    if not windows:
        assert uri.startswith("file:///")
        return unquote(uri[len("file://") :], errors="strict")
    cut = len("file:///") if uri.startswith("file:///") else len("file:")
    return unquote(uri[cut:], errors="strict").replace("/", "\\")


def check_plain(text, windows):
    ok, out = answer(paths.plain, text, windows=windows)
    if not ok:
        assert (windows and DEVICE.match(text)) or out == "path.forbidden_char"
        return
    assert not (windows and DEVICE.match(out)), out
    assert paths.plain(out, windows=windows) == out
    if not windows or not DEVICE.match(text):
        assert out == text
    elif text.startswith(VERBATIM):
        # Windows reads the plain form through its own normalization, and it has to come out as it went in.
        assert ntpath.normpath(out) in {out, out.removesuffix("\\")}, out
        assert not (is_reserved and is_reserved(out)), out


def check_normal(text, windows):
    ok, out = answer(paths.normal, text, windows=windows)
    if not ok:
        return
    names_of(out, windows)
    assert paths.normal(out, windows=windows) == out
    assert paths.plain(out, windows=windows) == out
    if not windows:
        assert out == written(text)


def check_clean(text, windows):
    ok, out = answer(paths.clean, text, windows=windows, home=home(windows))
    if not ok:
        return
    held(out, windows)
    assert paths.exact(out, windows=windows) == out
    assert paths.normal(out, windows=windows) == out
    uri = paths.uri(out, windows=windows)
    assert decoded(uri, windows) == out
    assert paths.long(out, windows=windows).endswith(out.removeprefix("\\\\"))
    if windows == WINDOWS:
        assert Path(out).as_uri() == uri
        if not out.startswith("\\\\"):
            assert os.path.normcase(url2pathname(uri[len("file://") :])) == os.path.normcase(out)


def check_exact(text, windows):
    asked = []

    def folder(value):
        def ask():
            asked.append(value)
            return value

        return ask

    ok, out = answer(paths.exact, text, windows=windows, home=folder(home(windows)), base=folder(base(windows)))
    alone = answer(paths.exact, text, windows=windows)
    if alone[0]:
        assert not asked, "a full path asks for no folder"
        assert (ok, out) == alone
        # Nothing around a path or inside its names is taken away.
        if not windows:
            assert out == written(text)
        elif not DEVICE.match(text):
            assert ntpath.normpath(text) in {out, out.removesuffix("\\")}
    if not ok:
        return
    held(out, windows)
    assert paths.exact(out, windows=windows) == out


def check_uri(text, windows):
    ok, out = answer(paths.uri, text, windows=windows)
    full, normal = answer(paths.normal, text, windows=windows)
    assert ok == full
    if ok:
        assert decoded(out, windows) == normal
        assert paths.uri(normal, windows=windows) == out
    else:
        assert out == normal


def check_long(text, windows):
    ok, out = answer(paths.long, text, windows=windows)
    full, normal = answer(paths.normal, text, windows=windows)
    if not windows or not full:
        assert (ok, out) == (full, normal)
    elif ok:
        held(normal, windows)
        assert out.startswith(VERBATIM)
        assert paths.plain(out, windows=windows) == normal
        assert paths.long(out, windows=windows) == out
    else:
        assert out in NAME_KEYS


def listable(text, windows):
    """The entry ``text`` makes in a list, or None when it cannot be one."""
    ok, entry = answer(paths.plain, text, windows=windows)
    separator = ";" if windows else ":"
    if ok and entry and separator not in entry and answer(paths.exact, entry, windows=windows) == (ok, entry):
        return entry
    return None


def check_env(first, second, windows):
    separator = ";" if windows else ":"
    entries = [listable(first, windows), listable(second, windows)]
    ok, out = answer(paths.env_list, [first, second], windows=windows)
    assert ok == (None not in entries)
    if ok:
        assert out.split(separator) == entries
        assert paths.env_entries(out, windows=windows) == entries
    if entries[0]:
        kept = paths.env_list([first], existing=second, windows=windows)
        assert kept == (f"{entries[0]}{separator}{second}" if second else entries[0])
    found = paths.env_entries(first, windows=windows)
    assert all(found)
    if not windows or '"' not in first:
        assert found == [entry for entry in first.split(separator) if entry]
    else:
        assert not any('"' in entry for entry in found)
        assert "".join(found).replace(";", "") == first.replace('"', "").replace(";", "")


def check_separator(text, windows):
    ok, _ = answer(paths.check_separator, text, windows=windows)
    assert ok == ("\0" not in text and (";" if windows else ":") not in text)


def check_length(text, limit):
    ok, _ = answer(paths.check_length, text, limit)
    assert ok == ("\0" not in text and units(text) <= limit)


def check_all(first, second, limit):
    for windows in MODES:
        check_plain(first, windows)
        check_normal(first, windows)
        check_clean(first, windows)
        check_exact(first, windows)
        check_uri(first, windows)
        check_long(first, windows)
        check_env(first, second, windows)
        check_separator(first, windows)
    check_length(first, limit)


def corpus():
    """The inputs of ``corpus`` in path_cases.json; crates/paths/tests/corpus.rs draws the same ones."""
    state = CORPUS["seed"]
    tokens = CORPUS["tokens"]

    def draw():
        nonlocal state
        state = (state * 6364136223846793005 + 1442695040888963407) % 2**64
        return state >> 33

    def text():
        return "".join(tokens[draw() % len(tokens)] for _ in range(draw() % CORPUS["longest"]))

    for _ in range(CORPUS["count"]):
        first, second = text(), text()
        yield first, second, draw() % CORPUS["limit"]


def record(answered):
    ok, out = answered
    if not ok:
        return b"-" + out.encode() + b"\xff"
    if isinstance(out, list):
        return b"+" + b"\xfe".join(entry.encode() for entry in out) + b"\xff"
    return b"+" + (out or "").encode() + b"\xff"


def digests():
    found = {"inputs": 0, "windows": {}, "posix": {}}
    for first, second, limit in corpus():
        drawn = first.encode() + b"\xff" + second.encode() + b"\xff" + str(limit).encode() + b"\xff"
        found["inputs"] = zlib.crc32(drawn, found["inputs"])
        for windows in MODES:
            given = {"windows": windows}
            typed = {"windows": windows, "home": home(windows)}
            answers = {
                "plain": answer(paths.plain, first, **given),
                "normal": answer(paths.normal, first, **given),
                "clean": answer(paths.clean, first, **typed),
                "exact": answer(paths.exact, first, **typed),
                "exact_from": answer(paths.exact, first, base=base(windows), **typed),
                "uri": answer(paths.uri, first, **given),
                "long": answer(paths.long, first, **given),
                "env_list": answer(paths.env_list, [first, second], **given),
                "env_list_existing": answer(paths.env_list, [first], existing=second, **given),
                "env_entries": answer(paths.env_entries, first, **given),
                "check_length": answer(paths.check_length, first, limit),
                "check_separator": answer(paths.check_separator, first, **given),
            }
            seen = found[mode(windows)]
            for name, answered in answers.items():
                seen[name] = zlib.crc32(record(answered), seen.get(name, 0))
    return found


def test_the_corpus_keeps_every_invariant():
    for first, second, limit in corpus():
        check_all(first, second, limit)


def test_the_corpus_gives_what_the_rust_crate_gives():
    found = digests()
    assert found == CORPUS["digests"], f'after a rule change in both languages, "digests" is {json.dumps(found)}'


LONE = ["\ud800", "\udfff", "\udc80"]
words = st.one_of(st.sampled_from(CORPUS["tokens"]), st.text(max_size=4))
texts = st.one_of(st.text(max_size=40), st.lists(words, max_size=12).map("".join))
broken = st.lists(st.one_of(words, st.sampled_from(LONE)), max_size=8).map("".join)
anything = st.one_of(texts, broken, st.binary(max_size=24))
thorough = settings(
    max_examples=5000, deadline=None, derandomize=True, database=None, suppress_health_check=list(HealthCheck)
)


@thorough
@given(texts, texts, st.integers(0, 300))
def test_any_text_keeps_every_invariant(first, second, limit):
    check_all(first, second, limit)


@thorough
@given(anything, anything, anything, st.integers(-5, 300))
def test_every_function_answers_or_refuses_with_a_key(first, second, other, limit):
    for windows in MODES:
        given = {"windows": windows}
        answer(paths.plain, first, **given)
        answer(paths.normal, first, **given)
        answer(paths.clean, first, home=second, **given)
        answer(paths.exact, first, home=second, base=other, **given)
        answer(paths.exact, first, **given)
        answer(paths.uri, first, **given)
        answer(paths.long, first, **given)
        answer(paths.env_list, [first, second], existing=other, **given)
        answer(paths.check_separator, first, **given)
        assert isinstance(paths.env_entries(first, **given), list)
    answer(paths.check_length, first, limit)


@thorough
@given(texts, st.sampled_from(LONE), texts)
def test_text_that_is_not_unicode_is_always_refused(before, lone, after):
    text = before.replace("\0", "") + lone + after.replace("\0", "")
    calls = (
        (paths.plain, text),
        (paths.normal, text),
        (paths.clean, text),
        (paths.exact, text),
        (paths.given, text),
        (paths.real, text),
        (paths.resolved, text),
        (paths.uri, text),
        (paths.long, text),
        (paths.env_list, [text]),
        (paths.check_length, text, 300),
        (paths.check_separator, text),
    )
    for call, *args in calls:
        assert answer(call, *args) == (False, "path.not_unicode")


@thorough
@given(texts, texts)
def test_a_nul_is_always_refused(before, after):
    text = before + "\0" + after
    for windows in MODES:
        for call in (paths.plain, paths.normal, paths.clean, paths.exact, paths.uri, paths.long, paths.check_separator):
            assert answer(call, text, windows=windows) == (False, "path.forbidden_char")
        assert answer(paths.env_list, [text], windows=windows) == (False, "path.forbidden_char")
    assert answer(paths.check_length, text, 300) == (False, "path.forbidden_char")


def judged(name):
    """Whether Windows' rules here take ``name`` as a folder, a server and a share."""
    places = ("D:\\data\\{}\\x", "\\\\{}\\share\\x", "\\\\server\\{}\\x")
    taken = {answer(paths.exact, place.format(name), windows=True)[0] for place in places}
    assert len(taken) == 1, name
    return taken.pop()


needs_the_judge = pytest.mark.skipif(is_reserved is None, reason="ntpath.isreserved came with Python 3.13")
names = texts.filter(lambda text: text not in {"", ".", ".."} and not set("\\/") & set(text))


@needs_the_judge
@thorough
@given(names)
def test_a_windows_name_is_taken_exactly_when_python_does_not_call_it_reserved(name):
    assert judged(name) == (not kept_by_windows(name) and not CONTROL.search(name)), name


@needs_the_judge
def test_the_names_windows_keeps_for_itself_are_those_python_knows():
    stems = ("CON", "PRN", "AUX", "NUL", "COM", "LPT", "CONIN$", "CONOUT$", "CLOCK$", "KEYBD$", "CONFIG$", "NULL")
    counts = ("", *"0123456789", "\u00b9", "\u00b2", "\u00b3", "\u2074", "\u2070", "10", "1\u00b9")
    tails = ("", ".txt", " ", " .txt", ".tar.gz", "x", "  . ", "$")
    seen = set()
    for stem, count, tail in itertools.product(stems, counts, tails):
        for name in {stem + count + tail, (stem + count + tail).lower(), (stem + count).title() + tail}:
            assert judged(name) == (not kept_by_windows(name)), name
            seen.add(judged(name))
    assert seen == {True, False}


# Windows asks the network for a path that starts with two separators.
local = texts.filter(lambda text: not re.match(r"[\\/]{2}", text.lstrip(" \t\r\n\"'\u202a\u202c")))


@settings(max_examples=500, deadline=None, derandomize=True, database=None, suppress_health_check=list(HealthCheck))
@given(local)
def test_a_path_on_this_computer_is_full_and_plain_or_refused(tmp_path_factory, text):
    with contextlib.chdir(tmp_path_factory.getbasetemp()):
        for call in (paths.real, paths.resolved, paths.given, paths.exact, paths.clean):
            ok, out = answer(call, text)
            if not ok:
                continue
            out = str(out)
            held(out, WINDOWS)
            assert paths.normal(out) == out
            if call in (paths.real, paths.resolved) and not WINDOWS:
                # The system's own answer, for a path with no link that turns on itself.
                assert os.path.realpath(text) == out
