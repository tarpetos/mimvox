import contextlib
import importlib.util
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
FULL = re.compile(r"[A-Za-z]:\\|\\\\[^\\/]+\\[^\\/]+\\")
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
URI_CHARS = re.compile(r"[A-Za-z0-9_.~/%:-]*")
MODES = (True, False)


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
        assert out in {"path.device", "path.not_unicode", "path.forbidden_char"}
        assert windows or out != "path.device"
        return
    assert not (windows and DEVICE.match(out)), out
    assert paths.plain(out, windows=windows) == out
    if not windows or not DEVICE.match(text):
        assert out == text


def check_normal(text, windows):
    ok, out = answer(paths.normal, text, windows=windows)
    if not ok:
        return
    names_of(out, windows)
    assert paths.normal(out, windows=windows) == out
    assert paths.plain(out, windows=windows) == out


def check_clean(text, windows, **given):
    ok, out = answer(paths.clean, text, windows=windows, home=home(windows), **given)
    if not ok:
        return
    for name in names_of(out, windows):
        assert not any(ord(char) < 32 for char in name), out
        if windows:
            assert not set('<>:"|?*') & set(name), out
            assert name.split(".")[0].rstrip(" ").upper() not in RESERVED, out
            assert not name.endswith((".", " ")), out
    assert paths.clean(out, windows=windows, home=home(windows), **given) == out
    assert paths.normal(out, windows=windows) == out
    uri = paths.uri(out, windows=windows)
    assert decoded(uri, windows) == out
    assert paths.long(out, windows=windows).endswith(out.removeprefix("\\\\"))
    if windows == WINDOWS:
        assert Path(out).as_uri() == uri
        if not out.startswith("\\\\"):
            assert os.path.normcase(url2pathname(uri[len("file://") :])) == os.path.normcase(out)


def check_clean_from(text, windows):
    check_clean(text, windows, base=base(windows))
    ok, out = answer(paths.clean, text, windows=windows, home=home(windows))
    if ok:
        assert paths.clean(text, windows=windows, home=home(windows), base=base(windows)) == out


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
    assert ok == full
    if not ok:
        assert out == normal
        return
    assert paths.plain(out, windows=windows) == normal
    assert paths.long(out, windows=windows) == out
    assert out.startswith("\\\\?\\") if windows else out == normal


def check_env(first, second, windows):
    separator = ";" if windows else ":"
    ok, out = answer(paths.env_list, [first, second], windows=windows)
    if ok:
        entries = [paths.plain(first, windows=windows), paths.plain(second, windows=windows)]
        assert out.split(separator) == entries
        assert paths.env_entries(out, windows=windows) == entries
        assert all(entries)
        assert not (windows and '"' in out)
        assert paths.env_list([first], existing="a b", windows=windows) == f"{entries[0]}{separator}a b"
    else:
        refused = separator in first + second or not first or not second or (windows and '"' in first + second)
        assert refused or out in {"path.device", "path.not_unicode", "path.forbidden_char"}
    ok, entries = answer(paths.env_entries, first, windows=windows)
    if ok:
        named = [entry.replace('"', "") if windows else entry for entry in first.split(separator)]
        assert entries == [entry for entry in named if entry]
        assert paths.env_entries(separator.join(entries), windows=windows) == entries


def check_length(text, limit):
    ok, out = answer(paths.check_length, text, limit)
    if ok:
        assert units(text) <= limit
    elif out == "path.too_long":
        assert units(text) > limit


def check_all(first, second, limit):
    for windows in MODES:
        check_plain(first, windows)
        check_normal(first, windows)
        check_clean(first, windows)
        check_clean_from(first, windows)
        check_uri(first, windows)
        check_long(first, windows)
        check_env(first, second, windows)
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
                "clean_from": answer(paths.clean, first, base=base(windows), **typed),
                "uri": answer(paths.uri, first, **given),
                "long": answer(paths.long, first, **given),
                "env_list": answer(paths.env_list, [first, second], **given),
                "env_list_existing": answer(paths.env_list, [first], existing=second, **given),
                "env_entries": answer(paths.env_entries, first, **given),
                "check_length": answer(paths.check_length, first, limit),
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
        answer(paths.clean, first, home=second, base=other, **given)
        answer(paths.clean, first, home=second, **given)
        answer(paths.uri, first, **given)
        answer(paths.long, first, **given)
        answer(paths.env_list, [first, second], existing=other, **given)
        answer(paths.env_entries, first, **given)
    answer(paths.check_length, first, limit)


@thorough
@given(texts, st.sampled_from(LONE), texts)
def test_text_that_is_not_unicode_is_always_refused(before, lone, after):
    text = before.replace("\0", "") + lone + after.replace("\0", "")
    calls = (
        (paths.plain, text),
        (paths.normal, text),
        (paths.clean, text),
        (paths.real, text),
        (paths.resolved, text),
        (paths.uri, text),
        (paths.long, text),
        (paths.env_list, [text]),
        (paths.env_entries, text),
        (paths.check_length, text, 300),
    )
    for call, *args in calls:
        assert answer(call, *args) == (False, "path.not_unicode")


@thorough
@given(texts, texts)
def test_a_nul_is_always_refused(before, after):
    text = before + "\0" + after
    for windows in MODES:
        for call in (paths.plain, paths.normal, paths.clean, paths.uri, paths.long, paths.env_entries):
            assert answer(call, text, windows=windows) == (False, "path.forbidden_char")
        assert answer(paths.env_list, [text], windows=windows) == (False, "path.forbidden_char")
    assert answer(paths.check_length, text, 300) == (False, "path.forbidden_char")


# Windows asks the network for a path that starts with two separators.
local = texts.filter(lambda text: not re.match(r"[\\/]{2}", text.lstrip(" \t\r\n\"'")))


@settings(max_examples=500, deadline=None, derandomize=True, database=None, suppress_health_check=list(HealthCheck))
@given(local)
def test_a_path_on_this_computer_is_full_and_plain_or_refused(tmp_path_factory, text):
    with contextlib.chdir(tmp_path_factory.getbasetemp()):
        for call in (paths.real, paths.resolved):
            ok, out = answer(call, text)
            if ok:
                assert out.is_absolute()
                assert not (WINDOWS and DEVICE.match(str(out)))
                assert paths.normal(out) == str(out)
