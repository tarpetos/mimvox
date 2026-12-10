import importlib.util
import json
import ntpath
import os
import posixpath
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

import pytest

HERE = Path(__file__).absolute().parent
REPO = HERE.parents[1]
MODULE = REPO / "engine" / "src" / "mimvox_engine" / "pathrules.py"
CASES = json.loads((HERE / "path_cases.json").read_text(encoding="utf-8"))
WINDOWS = os.name == "nt"
HOST = "windows" if WINDOWS else "posix"


def _load():
    if "mimvox_paths" in sys.modules:
        return sys.modules["mimvox_paths"]
    spec = importlib.util.spec_from_file_location("mimvox_paths", MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules["mimvox_paths"] = module
    spec.loader.exec_module(module)
    return module


paths = _load()


def outcome(call, *args, **kwargs):
    try:
        return {"value": call(*args, **kwargs)}
    except paths.PathProblem as problem:
        return {"problem": problem.key}


def expected(case, field):
    return {"problem": case["problem"]} if "problem" in case else {"value": case[field]}


def home(windows):
    return CASES["home"]["windows" if windows else "posix"]


def ids(section, field="input"):
    return [f"{'windows' if case.get('windows') else 'posix'}:{case[field]!r}" for case in CASES[section]]


@pytest.mark.parametrize("case", CASES["plain"], ids=ids("plain"))
def test_plain(case):
    assert outcome(paths.plain, case["input"], windows=case["windows"]) == expected(case, "path")


@pytest.mark.parametrize("case", CASES["clean"], ids=ids("clean"))
def test_clean(case):
    windows = case["windows"]
    assert outcome(paths.clean, case["input"], windows=windows, home=home(windows)) == expected(case, "path")
    if "path" in case:
        path = case["path"]
        assert paths.clean(path, windows=windows) == path
        assert (ntpath if windows else posixpath).normpath(path) == path
        assert paths.uri(path, windows=windows) == case["uri"]
        if windows == WINDOWS:
            assert Path(path).as_uri() == case["uri"]


@pytest.mark.parametrize("case", CASES["normal"], ids=ids("normal"))
def test_normal(case):
    assert outcome(paths.normal, case["input"], windows=case["windows"]) == expected(case, "path")


@pytest.mark.parametrize("case", CASES["clean_from"], ids=ids("clean_from"))
def test_clean_takes_a_relative_path_from_the_base(case):
    windows = case["windows"]
    got = outcome(paths.clean, case["input"], windows=windows, home=home(windows), base=case["base"])
    assert got == expected(case, "path")


@pytest.mark.parametrize("case", CASES["uri"], ids=ids("uri"))
def test_uri(case):
    assert outcome(paths.uri, case["input"], windows=case["windows"]) == expected(case, "uri")


@pytest.mark.parametrize("case", CASES["long"], ids=ids("long"))
def test_long(case):
    assert outcome(paths.long, case["input"], windows=case["windows"]) == expected(case, "path")


@pytest.mark.parametrize("case", CASES["env_entries"], ids=ids("env_entries"))
def test_env_entries(case):
    assert outcome(paths.env_entries, case["input"], windows=case["windows"]) == expected(case, "value")


@pytest.mark.parametrize("case", CASES["env_list"], ids=ids("env_list", "paths"))
def test_env_list(case):
    got = outcome(paths.env_list, case["paths"], existing=case.get("existing"), windows=case["windows"])
    assert got == expected(case, "value")


@pytest.mark.parametrize("case", CASES["check_length"], ids=[str(n) for n in range(len(CASES["check_length"]))])
def test_check_length(case):
    got = outcome(paths.check_length, case["input"], case["limit"])
    assert got == ({"problem": case["problem"]} if "problem" in case else {"value": None})


@pytest.mark.parametrize("entry", CASES["names"], ids=[repr(entry["name"]) for entry in CASES["names"]])
def test_a_folder_name_by_the_rules_of_each_system(entry):
    for windows, root, key in ((True, "D:\\data\\", entry["windows"]), (False, "/data/", entry["posix"])):
        typed = root + entry["name"] + root[-1] + "runtime"
        assert outcome(paths.clean, typed, windows=windows) == ({"problem": key} if key else {"value": typed})


def test_every_key_has_a_case():
    assert set(CASES["keys"]) == paths.KEYS
    apart = {"keys", "home", "names", "corpus"}
    seen = {case.get("problem") for key in CASES if key not in apart for case in CASES[key]}
    seen |= {entry[system] for entry in CASES["names"] for system in ("windows", "posix")}
    assert seen - {None} == paths.KEYS - {"path.not_unicode"}


def test_a_path_that_is_not_unicode_is_refused_by_every_function():
    broken = "/data/\udc80"
    calls = (
        (paths.plain, broken),
        (paths.clean, broken),
        (paths.real, broken),
        (paths.uri, broken),
        (paths.env_list, [broken]),
        (paths.check_length, broken, 80),
    )
    for call, *args in calls:
        assert outcome(call, *args) == {"problem": "path.not_unicode"}


def test_real_is_full_normalized_and_plain(tmp_path, monkeypatch):
    root = paths.real(tmp_path)
    assert root.is_absolute()
    assert paths.real(tmp_path / "a" / ".." / "b c") == root / "b c"
    monkeypatch.chdir(tmp_path)
    assert paths.real("relative") == paths.real(Path.cwd() / "relative")
    assert outcome(paths.real, "") == {"problem": "path.empty"}
    if WINDOWS:
        assert str(paths.real("\\\\?\\" + str(root / "Program Files"))) == str(root / "Program Files")
    else:
        (tmp_path / "link").symlink_to(tmp_path / "target")
        assert paths.real(tmp_path / "link" / "x") == root / "target" / "x"


def test_a_missing_own_folder_leaves_the_tilde_relative(monkeypatch):
    monkeypatch.setattr(paths, "_own_folder", lambda: "")
    assert outcome(paths.clean, "~/voice", windows=False) == {"problem": "path.not_absolute"}
    monkeypatch.undo()
    assert paths.clean("~") == paths.clean(str(Path.home()))


def run(command, cwd, **env):
    kept = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(command, cwd=cwd, env={**kept, **env}, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("entry", CASES["names"], ids=[repr(entry["name"]) for entry in CASES["names"]])
def test_real_tools_take_a_folder_with_this_name(entry, tmp_path):
    name = entry["name"]
    root = paths.real(tmp_path)
    typed = f'  "{root}{os.sep}{name}{os.sep}runtime"  '
    if entry[HOST]:
        assert outcome(paths.clean, typed) == {"problem": entry[HOST]}
        return
    folder = Path(paths.clean(typed))
    assert folder == root / name / "runtime"
    folder.mkdir(parents=True)
    # The form the installed app hands to setup on Windows.
    given = Path("\\\\?\\" + str(folder)) if WINDOWS else folder

    constraints = given / "constraints file.txt"
    constraints.write_bytes("# Дані\n".encode())
    link = paths.uri(constraints)
    assert link == (folder / "constraints file.txt").as_uri()
    with urlopen(link) as response:
        assert response.read() == constraints.read_bytes()

    src = given / "src"
    (src / "mimvox_probe").mkdir(parents=True)
    (src / "mimvox_probe" / "__init__.py").write_bytes(b"")
    (src / "mimvox_probe" / "__main__.py").write_bytes(b"print('started')\n")
    probe = [sys.executable, "-m", "mimvox_probe"]
    listed = outcome(paths.env_list, [src])
    if os.pathsep in name:
        assert listed == {"problem": "path.list_separator"}
        assert run(probe, tmp_path, PYTHONPATH=str(folder / "src")).returncode != 0
        started = run(probe, paths.plain(src))
    else:
        started = run(probe, tmp_path, PYTHONPATH=listed["value"])
    assert started.stdout.strip() == "started", started.stderr

    if shutil.which("git"):
        (given / "hello.txt").write_bytes(b"old\n")
        patch = given / "change.patch"
        patch.write_bytes(b"--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-old\n+new\n")
        for arguments in (["--check"], []):
            applied = run(
                ["git", "-c", "core.autocrlf=false", "apply", *arguments, paths.plain(patch)],
                paths.plain(given),
                GIT_CEILING_DIRECTORIES=str(root),
            )
            assert applied.returncode == 0, applied.stderr
        assert (given / "hello.txt").read_bytes() == b"new\n"

    if shutil.which("uv"):
        (given / "requirements.in").write_bytes(b"")
        compile_with = ["uv", "pip", "compile", "--offline", "--no-config", "--no-cache", "requirements.in", "-c"]
        compiled = run([*compile_with, link], paths.plain(given))
        assert compiled.returncode == 0, compiled.stderr
        assert run([*compile_with, paths.uri(given / "missing.txt")], paths.plain(given)).returncode != 0


@pytest.mark.skipif(not WINDOWS, reason="only Windows has the long form")
def test_rmdir_takes_a_folder_deeper_than_260_characters_in_the_long_form(tmp_path):
    deep = paths.real(tmp_path) / "Program Files" / ("d" * 120)
    leaf = deep / ("e" * 120) / "f"
    Path(paths.long(leaf)).mkdir(parents=True)
    assert len(str(leaf)) > 260
    removed = run(f'cmd /c rmdir /s /q "{paths.long(deep)}"', tmp_path)
    assert removed.returncode == 0, removed.stderr
    assert not Path(paths.long(deep)).exists()


def test_resolved_follows_links_and_stays_plain(tmp_path):
    root = paths.resolved(tmp_path)
    assert paths.resolved(tmp_path / "a" / ".." / "b c") == root / "b c"
    assert outcome(paths.resolved, "") == {"problem": "path.empty"}
    if WINDOWS:
        assert str(paths.resolved("\\\\?\\" + str(root / "Program Files"))) == str(root / "Program Files")
    else:
        (tmp_path / "link").symlink_to(tmp_path / "target")
        assert paths.resolved(tmp_path / "link" / "x") == root / "target" / "x"


BANNED = (
    ".as_uri(",
    "pathsep",
    "\\\\?\\",
    "file://",
    ".resolve(",
    "realpath(",
    "expanduser(",
    "abspath(",
    "normpath(",
)
# Each place that still handles a path itself, with the reason it is not the module's work.
KEPT = {
    ("engine/src/mimvox_engine/textimport.py", "normpath("): "names inside an EPUB archive, not paths on a disk",
}


def test_python_code_leaves_paths_to_the_module():
    files = [*(REPO / "tools").rglob("*.py"), *(REPO / "engine" / "src").rglob("*.py")]
    assert len(files) > 50
    found = []
    for file in sorted(files):
        if file == MODULE:
            continue
        name = file.relative_to(REPO).as_posix()
        text = file.read_text(encoding="utf-8")
        found += [(name, needle) for needle in BANNED if needle in text and (name, needle) not in KEPT]
    assert not found, f"these handle a path themselves, use pathrules: {found}"
    gone = [spot for spot in KEPT if spot[1] not in (REPO / spot[0]).read_text(encoding="utf-8")]
    assert not gone, f"no longer there, take out of KEPT: {gone}"
