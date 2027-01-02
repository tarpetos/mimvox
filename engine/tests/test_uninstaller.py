"""What the Windows uninstaller (scripts/build/inno.py) removes from the data folder."""

import importlib
import re
from pathlib import Path

import pytest
from mimvox_engine import config

REPO = Path(__file__).resolve().parents[2]
UNSENT = REPO / "crates" / "desktop" / "src" / "ui" / "parts" / "outbox" / "unsent.rs"


@pytest.fixture
def removed(monkeypatch):
    """The names that go with the engine and its models, and those that go only with everything."""
    monkeypatch.syspath_prepend(str(REPO / "scripts" / "build"))
    code = importlib.import_module("inno").uninstall_code("Mimvox")
    both, everything = code.split("if RemoveChoice = 2 then")
    return [set(re.findall(r"RemoveEntry\(Data, '(.+)'\)", part)) for part in (both, everything)]


def test_what_is_kept_for_the_parts_of_results_goes_only_with_everything(removed, tmp_path):
    names = r'^const (?:FILE|UNREADABLE): &str = "(.+)";$'
    unsent, unreadable = re.findall(names, UNSENT.read_text(encoding="utf-8"), re.MULTILINE)
    of_parts = {config.DataDir(tmp_path).takes.name, unsent, f"{unsent}.part", unreadable}
    with_the_engine, with_everything = removed
    assert (of_parts - with_everything, of_parts & with_the_engine) == (set(), set())
