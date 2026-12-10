import argparse
import logging
from pathlib import Path

import pytest
from mimvox_engine import config, media, server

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


def test_a_path_from_the_environment_is_cleaned_or_left_out(tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MIMVOX_FFMPEG", raising=False)
    assert config.env_path("MIMVOX_FFMPEG") is None
    for written, read in (
        ("", None),
        ("  ", None),
        (' "tools dir" ', Path.cwd() / "tools dir"),
        (str(tmp_path / "a" / ".." / "b"), tmp_path / "b"),
    ):
        monkeypatch.setenv("MIMVOX_FFMPEG", written)
        assert config.env_path("MIMVOX_FFMPEG") == read
    assert not caplog.records
    monkeypatch.setenv("MIMVOX_FFMPEG", "a\tb")
    with caplog.at_level(logging.WARNING, logger="mimvox.config"):
        assert config.env_path("MIMVOX_FFMPEG") is None
    assert "MIMVOX_FFMPEG is not used: path.forbidden_char" in caplog.text


def test_a_folder_on_the_command_line_of_the_engine_is_cleaned_or_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert server._given('"voice data"') == str(Path.cwd() / "voice data")
    assert server._given(str(tmp_path / "a" / ".." / "b")) == str(tmp_path / "b")
    with pytest.raises(argparse.ArgumentTypeError, match=r"path\.forbidden_char"):
        server._given("a\tb")


def test_a_request_path_that_cannot_be_one_is_a_bad_request(tmp_path):
    assert media.resolved(tmp_path / "a" / ".." / "b") == media.resolved(tmp_path) / "b"
    with pytest.raises(media.EngineError) as refused:
        media.resolved("a\0b", "dest")
    assert (refused.value.code, refused.value.message) == ("bad_request", "'dest' cannot be used as a path")
    assert refused.value.detail.startswith("path.forbidden_char")
