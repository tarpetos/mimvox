import os
import types
from pathlib import Path

import pytest
import soundfile
from mimvox_engine import aio, licensing, textimport, watermark, workerproc


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport():
    """pytest-xdist can't send a printed text with broken characters, and some tests print them on purpose."""
    report = yield
    report.sections = [(name, text.encode(errors="backslashreplace").decode()) for name, text in report.sections]
    return report


@pytest.fixture(scope="session", autouse=True)
def unsynced():
    """No test cuts the power, and the whole suite would wait for the disk 80,000 times."""
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "fsync", lambda _fd: None)
        patched.setattr(soundfile.SoundFile, "flush", lambda _sound: None)  # `close` syncs by it
        yield


@pytest.fixture(autouse=True)
def marked(monkeypatch):
    """Most tests only need to know what was marked: these paths."""
    paths = []

    async def mark(path):
        paths.append(Path(path))

    monkeypatch.setattr(watermark, "mark", mark)
    return paths


@pytest.fixture(autouse=True)
def card(monkeypatch):
    monkeypatch.setattr(workerproc, "_CARD_TAKEN", [False])


@pytest.fixture(autouse=True)
def engine_loop(monkeypatch):
    """Each test starts without one, also after a test that bound its own."""
    monkeypatch.setattr(aio, "_loop", None)
    monkeypatch.setattr(aio, "_loop_thread", None)


@pytest.fixture(autouse=True)
def personal():
    yield
    licensing.load(None)


@pytest.fixture
def ctx(tmp_path):
    return types.SimpleNamespace(data_dir=str(tmp_path / "data"), runtime={})


@pytest.fixture
def import_book(ctx):
    def run(path, **params):
        return textimport.text_import(ctx, {"path": str(path), **params})

    return run
