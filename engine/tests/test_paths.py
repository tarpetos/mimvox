import ast
import importlib.util
import itertools
import json
import ntpath
import os
import posixpath
import re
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
        assert paths.exact(path, windows=windows) == path
        assert (ntpath if windows else posixpath).normpath(path) == path
        assert paths.uri(path, windows=windows) == case["uri"]
        if windows == WINDOWS:
            assert Path(path).as_uri() == case["uri"]


@pytest.mark.parametrize("case", CASES["normal"], ids=ids("normal"))
def test_normal(case):
    assert outcome(paths.normal, case["input"], windows=case["windows"]) == expected(case, "path")


@pytest.mark.parametrize("case", CASES["exact"], ids=ids("exact"))
def test_exact(case):
    windows = case["windows"]
    assert outcome(paths.exact, case["input"], windows=windows, home=home(windows)) == expected(case, "path")


@pytest.mark.parametrize("case", CASES["exact_from"], ids=ids("exact_from"))
def test_exact_takes_a_relative_path_from_the_base(case):
    windows = case["windows"]
    got = outcome(paths.exact, case["input"], windows=windows, home=home(windows), base=case["base"])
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


@pytest.mark.parametrize("case", CASES["check_separator"], ids=ids("check_separator"))
def test_check_separator(case):
    assert outcome(paths.check_separator, case["input"], windows=case["windows"]) == expected(case, "value")


@pytest.mark.parametrize("entry", CASES["names"], ids=[repr(entry["name"]) for entry in CASES["names"]])
def test_a_folder_name_by_the_rules_of_each_system(entry):
    for windows, root, key in ((True, "D:\\data\\", entry["windows"]), (False, "/data/", entry["posix"])):
        typed = root + entry["name"] + root[-1] + "runtime"
        wanted = {"problem": key} if key else {"value": typed}
        assert outcome(paths.clean, typed, windows=windows) == wanted
        assert outcome(paths.exact, typed, windows=windows) == wanted


def test_every_key_has_a_case():
    assert set(CASES["keys"]) == paths.KEYS
    apart = {"keys", "home", "names", "corpus"}
    seen = {case.get("problem") for key in CASES if key not in apart for case in CASES[key]}
    seen |= {entry[system] for entry in CASES["names"] for system in ("windows", "posix")}
    assert seen - {None} == paths.KEYS


def test_a_path_that_is_not_unicode_is_refused_by_every_function():
    for broken in ("/data/\udc80", b"/data/\xff"):
        calls = (
            (paths.plain, broken),
            (paths.normal, broken),
            (paths.clean, broken),
            (paths.exact, broken),
            (paths.given, broken),
            (paths.real, broken),
            (paths.resolved, broken),
            (paths.uri, broken),
            (paths.long, broken),
            (paths.env_list, [broken]),
            (paths.check_length, broken, 80),
            (paths.check_separator, broken),
        )
        for call, *args in calls:
            assert outcome(call, *args) == {"problem": "path.not_unicode"}


def test_a_list_keeps_what_is_already_there_as_it_is():
    foreign = b"/opt/\xff/bin".decode("utf-8", "surrogateescape")
    kept = f"rel{os.pathsep}{os.pathsep}{foreign}{os.pathsep} "
    root = "D:\\src" if WINDOWS else "/src"
    assert paths.env_list([root], existing=kept) == f"{root}{os.pathsep}{kept}"
    assert paths.env_list([], existing=kept) == kept
    assert paths.env_entries(kept) == ["rel", foreign, " "]
    assert paths.env_entries(kept.encode("utf-8", "surrogateescape")) == ["rel", foreign, " "]
    assert paths.env_list([root], existing=kept.encode("utf-8", "surrogateescape")) == f"{root}{os.pathsep}{kept}"


def test_real_is_full_normalized_and_plain(tmp_path, monkeypatch):
    root = paths.real(tmp_path)
    assert root.is_absolute()
    assert paths.real(tmp_path / "a" / ".." / "b c") == root / "b c"
    monkeypatch.chdir(tmp_path)
    assert paths.real("relative") == root / "relative"
    assert paths.given("relative") == str(root / "relative")
    assert outcome(paths.real, "") == {"problem": "path.empty"}
    if WINDOWS:
        assert str(paths.real("\\\\?\\" + str(root / "Program Files"))) == str(root / "Program Files")
        assert outcome(paths.real, "\\\\?\\" + str(root / "dot." / "x")) == {"problem": "path.trailing_dot"}
        assert paths.same(str(root).upper(), root)
    else:
        (tmp_path / "link").symlink_to(tmp_path / "target")
        assert paths.real(tmp_path / "link" / "x") == root / "target" / "x"
    assert paths.same(root / "new", root / "." / "new")
    assert not paths.same(root / "new", root)


def test_the_own_folder_is_the_one_the_system_names():
    own = os.environ["USERPROFILE" if WINDOWS else "HOME"]
    assert paths.clean("~") == paths.exact(own)
    assert paths.given(f"~{os.sep}Mimvox data") == paths.exact(own + os.sep + "Mimvox data")
    assert outcome(paths.given, "~other/x") == {"problem": "path.not_absolute"}


posix_only = pytest.mark.skipif(WINDOWS, reason="links, a working folder that is gone and names that are not Unicode")


@pytest.fixture
def tree(tmp_path):
    """The folders and links the rows of ``host`` in path_cases.json are written for."""
    root = Path(os.path.realpath(tmp_path)) / "root"
    for folder in ("deep/sub", "deep/data", "data", "My Voices ", "Case", "\u00e9"):
        (root / folder).mkdir(parents=True)
    (root / "link").symlink_to(root / "deep" / "sub")
    (root / "loop").symlink_to("loop")
    (root / "spaced link").symlink_to(root / "My Voices ")
    (root / "control link").symlink_to(root / "a\nb")
    return root


def _foreign(root):
    return os.fsencode(root) + b"/\xff"


def _made(make, *args):
    try:
        make(*args)
    except OSError:
        return False
    return True


@posix_only
def test_the_functions_of_this_computer_on_a_real_disk(tree, monkeypatch):
    foreign_folder = _made(os.mkdir, _foreign(tree))
    foreign_link = _made(os.symlink, _foreign(tree), tree / "foreign link")
    run = 0
    for row in CASES["host"]:
        text = row["input"]
        if (row.get("cwd") == "not_unicode" and not foreign_folder) or (
            text and "foreign link" in text and not foreign_link
        ):
            continue
        with monkeypatch.context() as patch:
            if row.get("cwd") == "deleted":
                (tree / "gone").mkdir()
                patch.chdir(tree / "gone")
                (tree / "gone").rmdir()
            else:
                patch.chdir(_foreign(tree) if row.get("cwd") == "not_unicode" else tree)
            if row.get("home") == "not_unicode":
                patch.setitem(os.environb, b"HOME", _foreign(tree))
            elif "home" in row:
                patch.setenv("HOME", row["home"].replace("{root}", str(tree)))
            if text is not None:
                text = text.replace("{root}", str(tree))
            if row["call"] != "from_env":
                got = outcome(getattr(paths, row["call"]), text)
            else:
                patch.delenv("MIMVOX_PATHS_PROBE", raising=False)
                if text is not None:
                    patch.setenv("MIMVOX_PATHS_PROBE", text)
                got = outcome(paths.from_env, "MIMVOX_PATHS_PROBE")
            if "value" in got and got["value"] is not None:
                got = {"value": str(got["value"])}
            path = row.get("path")
            wanted = {"value": path and path.replace("{root}", str(tree))}
            if "problem" in row:
                wanted = {"problem": row["problem"]}
            assert got == wanted, row
            run += 1
    assert run > 30


@posix_only
def test_two_dots_after_a_link_lead_where_the_system_says(tree):
    names = ("link", "..", "deep", "data", "sub", "missing", ".")
    tried = {"/".join(parts) for count in range(5) for parts in itertools.product(names, repeat=count)}
    assert len(tried) > 2000
    for tail in sorted(tried):
        path = f"{tree}/{tail}"
        wanted = os.path.realpath(path)
        assert str(paths.resolved(path)) == wanted, path
        assert str(paths.real(path)) == wanted, path
        given = paths.given(path)
        assert paths.normal(given) == given, path
        assert os.path.realpath(given) == wanted, path
    lexical = posixpath.normpath(f"{tree}/link/../data")
    assert paths.given(f"{tree}/link/../data") == f"{tree}/deep/data" != lexical


@posix_only
def test_one_place_under_two_names(tree):
    def at(name):
        return tree / name

    assert paths.same(at("deep/data"), at("link/../data"))
    assert not paths.same(at("data"), at("link/../data"))
    assert paths.same(at("deep/sub/new"), at("link/new"))
    assert not paths.same(at("new/A"), at("new/B"))
    assert outcome(paths.same, at("loop"), at("data")) == {"problem": "path.not_normal"}
    assert paths.inside(at("data/new/x"), at("data"))
    assert paths.inside(at("data"), at("data"))
    assert not paths.inside(at("database"), at("data"))
    assert paths.inside(at("link/x"), at("deep"))
    assert not paths.inside(at("data/../deep/x"), at("data"))
    assert not paths.inside(at("deep"), at("deep/sub"))
    # The disk says whether letter case and the form of an accented letter make another name here.
    folds = at("case").exists()
    assert paths.same(at("Case"), at("case")) == folds
    assert paths.inside(at("CASE/new/x"), at("Case")) == folds
    composes = at("e\u0301").exists()
    assert paths.same(at("\u00e9"), at("e\u0301")) == composes
    assert paths.inside(at("e\u0301/x"), at("\u00e9")) == composes


def run(command, cwd, **env):
    kept = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(command, cwd=cwd, env={**kept, **env}, capture_output=True, text=True, check=False)


def tool(name):
    """Whether ``name`` is installed. A developer may be without it; the checks on GitHub (``CI``) may not."""
    found = shutil.which(name)
    assert found or not os.environ.get("CI"), f"{name} is not installed, so its part of the proof did not run"
    return found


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
    assert paths.exact(folder) == str(folder)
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
        assert outcome(paths.check_separator, folder) == listed
        assert run(probe, tmp_path, PYTHONPATH=str(folder / "src")).returncode != 0
        started = run(probe, paths.plain(src))
    else:
        started = run(probe, tmp_path, PYTHONPATH=listed["value"])
    assert started.stdout.strip() == "started", started.stderr

    if tool("git"):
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

    if tool("uv"):
        (given / "requirements.in").write_bytes(b"")
        compile_with = ["uv", "pip", "compile", "--offline", "--no-config", "--no-cache", "requirements.in", "-c"]
        compiled = run([*compile_with, link], paths.plain(given))
        assert compiled.returncode == 0, compiled.stderr
        assert run([*compile_with, paths.uri(given / "missing.txt")], paths.plain(given)).returncode != 0


def test_a_program_in_a_folder_with_the_list_separator_is_not_found_through_path(tmp_path):
    folder = paths.real(tmp_path) / f"a{os.pathsep}b"
    folder.mkdir()
    program = folder / ("mimvox-probe.cmd" if WINDOWS else "mimvox-probe")
    program.write_text("@echo found\n" if WINDOWS else "#!/bin/sh\necho found\n", encoding="utf-8")
    program.chmod(0o755)
    refused = {"problem": "path.list_separator"}
    assert outcome(paths.check_separator, folder) == refused
    assert outcome(paths.env_list, [folder], existing=os.environ["PATH"]) == refused
    listed = f"{folder}{os.pathsep}{os.environ['PATH']}"
    shell = [shutil.which("cmd" if WINDOWS else "sh"), "/c" if WINDOWS else "-c"]
    assert shutil.which("mimvox-probe", path=listed) is None
    assert run([*shell, "mimvox-probe"], tmp_path, PATH=listed).stdout.strip() != "found"
    if WINDOWS:
        ran = subprocess.run(f'"{program}"', shell=True, capture_output=True, text=True, check=False)
    else:
        ran = run([str(program)], tmp_path)
    assert ran.stdout.strip() == "found", ran.stderr
    assert run([*shell, "mimvox-probe" if WINDOWS else "./mimvox-probe"], folder).stdout.strip() == "found"


@pytest.mark.skipif(not WINDOWS, reason="only Windows has the long form")
def test_rmdir_takes_a_folder_deeper_than_260_characters_in_the_long_form(tmp_path):
    deep = paths.real(tmp_path) / "Program Files" / ("d" * 120)
    leaf = deep / ("e" * 120) / "f"
    Path(paths.long(leaf)).mkdir(parents=True)
    assert len(str(leaf)) > 260
    removed = run(f'cmd /c rmdir /s /q "{paths.long(deep)}"', tmp_path)
    assert removed.returncode == 0, removed.stderr
    assert not Path(paths.long(deep)).exists()
    assert outcome(paths.long, str(deep) + ".\\x") == {"problem": "path.trailing_dot"}


def test_resolved_follows_links_and_stays_plain(tmp_path):
    root = paths.resolved(tmp_path)
    assert paths.resolved(tmp_path / "a" / ".." / "b c") == root / "b c"
    assert outcome(paths.resolved, "") == {"problem": "path.empty"}
    if WINDOWS:
        assert str(paths.resolved("\\\\?\\" + str(root / "Program Files"))) == str(root / "Program Files")
    else:
        (tmp_path / "link").symlink_to(tmp_path / "target")
        assert paths.resolved(tmp_path / "link" / "x") == root / "target" / "x"


PATH_METHODS = {"resolve", "absolute", "cwd", "expanduser", "home", "as_uri", "readlink"}
OS_PATH = {"abspath", "realpath", "normpath", "expanduser", "expandvars"}
OS_CALLS = {"getcwd", "getcwdb", "readlink"}
# Each place that still handles a path itself, with the reason it is not the module's work.
KEPT = {
    (
        "engine/src/mimvox_engine/textimport.py",
        "posixpath.normpath",
    ): "names inside an EPUB archive, not paths on a disk",
    ("engine/src/mimvox_engine/whisper_half.py", ".home"): "the cache folder as the whisper library itself finds it",
    ("tools/setup/move_runtime.py", ".readlink"): "the text of a link is read to be written again, not followed",
}


def dotted(node):
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else "?"


def own_file(call):
    """``Path(__file__).absolute()``: where the interpreter loaded this file from, before anything can be imported."""
    inner = call.func.value
    return (
        call.func.attr == "absolute"
        and isinstance(inner, ast.Call)
        and dotted(inner.func) == "Path"
        and [dotted(arg) for arg in inner.args] == ["__file__"]
    )


def a_list_in(node):
    """Whether the expression puts a list of folders together by hand."""
    for part in ast.walk(node):
        if isinstance(part, ast.Attribute) and part.attr == "pathsep":
            return True
        joined = part.func if isinstance(part, ast.Call) and isinstance(part.func, ast.Attribute) else None
        if joined and joined.attr == "join" and getattr(joined.value, "value", None) in (":", ";"):
            return True
        texts = part.values if isinstance(part, ast.JoinedStr) else [part.left, part.right] if is_sum(part) else []
        if any(isinstance(text, ast.Constant) and str(text.value).strip() in (":", ";") for text in texts):
            return True
    return False


def is_sum(node):
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)


def is_environment(node):
    return isinstance(node, ast.Subscript) and dotted(node.value).split(".")[-1] in ("environ", "env")


def handled(tree):
    """Each thing in the code that handles a path without the module: (line, what)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            name, attr = dotted(node.func), node.func.attr
            owner = name.rsplit(".", 1)[0]
            if (owner in ("os.path", "posixpath", "ntpath") and attr in OS_PATH) or (
                owner == "os" and attr in OS_CALLS
            ):
                yield node.lineno, name
            elif attr in PATH_METHODS and not own_file(node):
                yield node.lineno, f".{attr}"
        elif isinstance(node, ast.Attribute) and node.attr == "pathsep":
            yield node.lineno, "pathsep"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value.startswith("file:") or "\\\\?\\" in node.value:
                yield node.lineno, "a file: address or the long form, written by hand"
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(is_environment(target) for target in targets) and a_list_in(node.value):
                yield node.lineno, "a list of folders put together by hand"


def python_files():
    return sorted(file for part in ("tools", "engine/src", "scripts") for file in (REPO / part).rglob("*.py"))


def test_python_code_leaves_paths_to_the_module():
    files = python_files()
    assert len(files) > 60
    found = set()
    for file in files:
        if file == MODULE:
            continue
        name = file.relative_to(REPO).as_posix()
        tree = ast.parse(file.read_text(encoding="utf-8"))
        found |= {(name, what) for _, what in handled(tree)}
    new = sorted(found - set(KEPT))
    assert not new, f"these handle a path themselves, use pathrules: {new}"
    gone = sorted(set(KEPT) - found)
    assert not gone, f"no longer there, take out of KEPT: {gone}"


@pytest.mark.parametrize(
    ("code", "what"),
    [
        ("Path(x).resolve()", ".resolve"),
        ("p.absolute()", ".absolute"),
        ("Path.cwd()", ".cwd"),
        ("Path('~/x').expanduser()", ".expanduser"),
        ("Path.home()", ".home"),
        ("p.as_uri()", ".as_uri"),
        ("p.readlink()", ".readlink"),
        ("os.getcwd()", "os.getcwd"),
        ("os.readlink(p)", "os.readlink"),
        ("os.path.abspath(p)", "os.path.abspath"),
        ("os.path.realpath(p)", "os.path.realpath"),
        ("os.path.normpath(p)", "os.path.normpath"),
        ("os.path.expanduser(p)", "os.path.expanduser"),
        ("os.path.expandvars(p)", "os.path.expandvars"),
        ("ntpath.normpath(p)", "ntpath.normpath"),
        ("x = a + os.pathsep + b", "pathsep"),
        ("os.environ['PATH'] = ':'.join(folders)", "a list of folders put together by hand"),
        ("env['PATH'] = folder + ';' + env['PATH']", "a list of folders put together by hand"),
        ("env['PYTHONPATH'] = f'{src}:{old}'", "a list of folders put together by hand"),
        ("os.environ['PATH'] += ':' + folder", "a list of folders put together by hand"),
        ("x = 'file:///' + p", "a file: address or the long form, written by hand"),
        ("x = f'file://{p}'", "a file: address or the long form, written by hand"),
        ("x = '\\\\\\\\?\\\\' + p", "a file: address or the long form, written by hand"),
    ],
)
def test_the_check_of_the_code_sees_each_way_to_handle_a_path(code, what):
    assert what in {found for _, found in handled(ast.parse(code))}


def test_the_check_of_the_code_lets_the_rules_and_plain_code_through():
    for code in (
        "HERE = Path(__file__).absolute().parent",
        "x = pathrules.resolved(p)",
        "x = s.real(p)",
        "x = posixpath.join(a, b)",
        "self.cwd = cwd",
        "x = ', '.join(names)",
        "env['PATH'] = pathrules.env_list([folder], existing=env.get('PATH'))",
        "label = f'{name}: {value}'",
    ):
        assert not list(handled(ast.parse(code))), code


def test_rust_code_takes_no_path_from_a_variable_by_itself():
    files = [
        file for file in (REPO / "crates").rglob("*.rs") if "vendor" not in file.parts and "target" not in file.parts
    ]
    assert len(files) > 60
    taken = re.compile(r"var_os\([^;{}]*PathBuf::from|PathBuf::from\([^;{}]*var_os|var_os\([^;{}]*Path::new")
    found = []
    for file in sorted(files):
        if file.is_relative_to(REPO / "crates" / "paths"):
            continue
        text = file.read_text(encoding="utf-8")
        found += [f"{file.relative_to(REPO).as_posix()}: {hit.group(0)}" for hit in taken.finditer(text)]
    assert not found, f"these read a path from the environment themselves, use mimvox_paths::from_env: {found}"
    assert taken.search('let image = std::env::var_os("APPIMAGE").map(PathBuf::from);')
    assert taken.search('PathBuf::from(std::env::var_os("X").unwrap())')
