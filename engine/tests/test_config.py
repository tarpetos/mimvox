import argparse
import json
import os
import sys

import pytest
from mimvox_engine import cast, config, media, pathrules, server, worker_kit
from mimvox_engine.dataset import presets
from mimvox_engine.i18n import t

AMD = {"device": {"backend": "cuda", "vendor": "amd"}}
NVIDIA = {"device": {"backend": "cuda", "vendor": "nvidia"}}
AMD_ON_CPU = {"device": {"backend": "cpu", "vendor": "amd"}}


def test_an_amd_gpu_skips_miopen_timing():
    environ = {}
    config.skip_miopen_timing(AMD, environ)
    assert environ == {"MIOPEN_FIND_MODE": "FAST"}


def test_a_find_mode_already_set_is_kept():
    environ = {"MIOPEN_FIND_MODE": "NORMAL"}
    config.skip_miopen_timing(AMD, environ)
    assert environ == {"MIOPEN_FIND_MODE": "NORMAL"}


def test_other_devices_leave_the_environment_alone():
    for runtime in (NVIDIA, AMD_ON_CPU, {}):
        environ = {}
        config.skip_miopen_timing(runtime, environ)
        assert environ == {}


SEPARATOR = pathrules.LIST_SEPARATOR
ENDS_IN_SPACE = "path.trailing_space" if os.name == "nt" else None


def refused(call, *args):
    with pytest.raises(config.EngineError) as error:
        call(*args)
    return error.value.code, error.value.message, error.value.detail


def test_a_path_from_the_environment_is_taken_as_it_is_written_or_stops_the_caller(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MIMVOX_FFMPEG", raising=False)
    assert config.env_path("MIMVOX_FFMPEG") is None
    monkeypatch.setenv("MIMVOX_FFMPEG", "")
    assert config.env_path("MIMVOX_FFMPEG") is None
    here = pathrules.given(".")
    for written, read in (("tools", f"{here}{os.sep}tools"), (f"{here}{os.sep}my tools", f"{here}{os.sep}my tools")):
        monkeypatch.setenv("MIMVOX_FFMPEG", written)
        assert str(config.env_path("MIMVOX_FFMPEG")) == read
    for written, key in (
        ("  ", "path.not_absolute"),
        (' "tools dir" ', "path.not_absolute"),
        ("a\tb", "path.forbidden_char"),
        (f"{here}{os.sep}my tools ", ENDS_IN_SPACE),
    ):
        monkeypatch.setenv("MIMVOX_FFMPEG", written)
        if key is None:
            assert str(config.env_path("MIMVOX_FFMPEG")) == written
            continue
        code, message, detail = refused(config.env_path, "MIMVOX_FFMPEG")
        assert (code, message) == ("not_ready", t("path.bad_setting"))
        assert detail.startswith(f"MIMVOX_FFMPEG: {key}")
        assert refused(media._find, "ffmpeg") == (code, message, detail)
    monkeypatch.setenv("MIMVOX_PRESETS", "a\tb")
    assert refused(presets.presets_dir)[:2] == ("not_ready", t("path.bad_setting"))


def test_a_folder_on_the_command_line_of_the_engine_is_taken_as_it_is_written_or_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    here = pathrules.given(".")
    assert server._given("voice data") == f"{here}{os.sep}voice data"
    for written, key in (('"voice data"', "path.not_absolute"), ("a\tb", "path.forbidden_char"), ("", "path.empty")):
        with pytest.raises(argparse.ArgumentTypeError) as error:
            server._given(written)
        assert str(error.value) == f"{t('path.refused')} ({key})"


@pytest.mark.skipif(sys.platform == "win32", reason="a working folder that is gone")
def test_a_working_folder_that_is_gone_matters_only_to_a_path_that_is_not_full(tmp_path, monkeypatch):
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    full = str(tmp_path / "data")
    assert server._given(full) == full
    assert str(config.full_path(full)) == full
    monkeypatch.setenv("MIMVOX_FFMPEG", full)
    assert str(config.env_path("MIMVOX_FFMPEG")) == full
    monkeypatch.delenv("MIMVOX_FFMPEG")
    assert config.env_path("MIMVOX_FFMPEG") is None
    with pytest.raises(argparse.ArgumentTypeError, match=r"path\.not_absolute"):
        server._given("data")
    assert refused(config.full_path, "data")[:2] == ("bad_request", t("path.refused"))
    monkeypatch.setenv("MIMVOX_FFMPEG", "tools")
    assert refused(config.env_path, "MIMVOX_FFMPEG")[:2] == ("not_ready", t("path.bad_setting"))


def test_a_request_path_that_cannot_be_one_is_a_bad_request_in_plain_words(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert media.resolved(tmp_path / "b") == media.resolved(tmp_path) / "b"
    for call, name in ((media.resolved, "dest"), (config.full_path, "dest")):
        for written, key in (
            ("a\0b", "path.forbidden_char"),
            ('"a"', "path.not_absolute"),
            ("~someone/a", "path.not_absolute"),
        ):
            code, message, detail = refused(call, written, name)
            assert (code, message) == ("bad_request", t("path.refused"))
            assert detail.startswith(f"dest: {key}")
    assert refused(media._check_file, "a\0b")[:2] == ("bad_request", t("path.refused"))
    for sentence in (t("path.refused"), t("path.bad_setting"), t("path.separator", char=SEPARATOR)):
        assert sentence.endswith(".")
        assert not any(mark in sentence for mark in ("path.", "MIMVOX", "'", "_", "{"))


def test_a_folder_that_a_list_cannot_hold_stops_the_engine_and_is_not_left_out(tmp_path, monkeypatch):
    folder = tmp_path / f"a{SEPARATOR}b"
    wanted = ("not_ready", t("path.separator", char=SEPARATOR))
    monkeypatch.setattr(cast, "_library_dirs", lambda: [str(folder)])
    assert refused(cast._env)[:2] == wanted
    before = os.environ.get("PATH")
    monkeypatch.setattr(media, "ffmpeg_path", lambda: folder / "ffmpeg")
    with pytest.raises(config.EngineError) as error:
        media.add_to_path()
    assert (error.value.code, error.value.message) == wanted
    assert os.environ.get("PATH") == before
    said = json.loads(server._failed(error.value))
    assert said == {"event": "failed", "job": None, "data": {"reason": "path.list_separator", "message": wanted[1]}}
    plain = json.loads(server._failed(config.EngineError("not_ready", "No model.")))
    assert plain["data"] == {"reason": "not_ready", "message": "No model."}


@pytest.mark.skipif(sys.platform == "win32", reason="a list entry that is not Unicode")
def test_the_tool_folder_goes_in_front_of_a_list_that_is_kept_byte_for_byte(tmp_path, monkeypatch):
    foreign = os.fsdecode(b"/opt/\xff/bin") + ":rel::/usr/bin"
    monkeypatch.setenv("PATH", foreign)
    monkeypatch.setattr(media, "ffmpeg_path", lambda: tmp_path / "tools" / "ffmpeg")
    media.add_to_path()
    assert os.environb[b"PATH"] == os.fsencode(tmp_path / "tools") + b":/opt/\xff/bin:rel::/usr/bin"
    media.add_to_path()
    assert os.environb[b"PATH"] == os.fsencode(tmp_path / "tools") + b":/opt/\xff/bin:rel::/usr/bin"


def test_a_folder_on_the_command_line_of_a_worker_is_held_to_the_same_rules(tmp_path):
    full = pathrules.given(tmp_path / "models")
    assert worker_kit.given_path(full) == full
    for written, key in (("a\tb", "path.forbidden_char"), ("", "path.empty"), ('"models"', "path.not_absolute")):
        with pytest.raises(argparse.ArgumentTypeError, match=key.replace(".", r"\.")):
            worker_kit.given_path(written)
