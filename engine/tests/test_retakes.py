"""Parts of a Speak result made again."""

import asyncio
import contextlib
import contextvars
import errno
import functools
import itertools
import json
import os
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import test_even
import test_result_settings as speaking
import test_takes
from factories import SOME_READINGS, disk_fills, refuse_readings
from mimvox_engine import (
    accent,
    backends,
    components,
    i18n,
    licensing,
    marks,
    parts,
    results,
    rvc,
    tts,
    voices,
    zsvc,
)
from mimvox_engine import audio_util as au
from mimvox_engine.backends import clone, holos
from mimvox_engine.backends.clone import CHATTERBOX
from mimvox_engine.backends.even import EXCLAIMED, LEVEL, STYLES
from mimvox_engine.backends.holos import HOLOS
from mimvox_engine.backends.omnivoice import OMNIVOICE
from mimvox_engine.dataset import store
from mimvox_engine.i18n import t
from mimvox_engine.registry import EngineError, system_error
from test_jobs import TABLE, Engine
from test_parts import LICENSED, NUMBER, listed, made, open_parts, rerecord, set_to, silence, voice_made_by, wanted
from test_result_settings import speak
from test_takes import kept, note, posix, state_of, uncounted

data, installed, native_dir = speaking.data, speaking.installed, speaking.native_dir
RVC_AVAILABLE, ZERO_SHOT_AVAILABLE = rvc.available, zsvc.available
done, opened, alone, second = test_takes.done, test_takes.opened, test_takes.alone, test_takes.second
three_parts = test_takes.three_parts


def asked(done, *again):
    return {"path": str(done["path"]), "sha256": done["sha256"], "parts": list(again) or [wanted()]}


def refusal(data, done, *again):
    with pytest.raises(EngineError) as refused:
        asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done, *again)))
    return refused.value.code, refused.value.message, refused.value.reason


@pytest.fixture
def lose(data, installed, monkeypatch):
    """Takes away one thing that the result was made with."""
    model = installed["omnivoice"]

    def training_starts():
        monkeypatch.setattr(model, "status", lambda: "paused", raising=False)

    def training_starts_meanwhile():
        """While the converter is prepared, the last thing before the request takes the generation slot."""
        bind = tts.bind_zero_shot
        monkeypatch.setattr(tts, "bind_zero_shot", lambda *args: training_starts() or bind(*args))

    def commercial(designed_by):
        voice_made_by(data, designed_by)
        licensing.load(NUMBER)

    def without(what):
        {
            "model": lambda: monkeypatch.setattr(model, "status", lambda: "missing", raising=False),
            "model that starts": lambda: monkeypatch.setattr(model, "failed", lambda: True, raising=False),
            "loaded model": lambda: monkeypatch.setattr(model, "status", lambda: "loading", raising=False),
            "graphics card": training_starts,
            "graphics card meanwhile": training_starts_meanwhile,
            "voice": lambda: shutil.rmtree(data.voice("v")),
            "sample": lambda: data.reference("v").unlink(),
            "voice training": lambda: monkeypatch.setattr(tts.rvc, "get", lambda _runtime: None),
            "trained model": data.rvc_model("v")[0].unlink,
            "loaded converter": lambda: monkeypatch.setattr(tts, "_RVC_STATUS", ["loading"]),
            "native accent": lambda: monkeypatch.setattr(tts.zsvc, "get", lambda *_: None),
            "native clip": lambda: accent.native_refs().pop("female"),
            "file of the native clip": accent.native_refs()["female"].path.unlink,
            "generation slot": lambda: monkeypatch.setattr(tts, "_ACTIVE", ["job-7"]),
            "commercial use of the voice": lambda: commercial("omnivoice"),
            "commercial use of the model": lambda: commercial(licensing.RECORDED),
            "origin of the voice": lambda: commercial(None),
        }[what]()

    return without


SAYS = {
    "voice": "The voice V is not there anymore, so no new takes can be made.",
    "sample": "The voice V has no recording anymore, so no new takes can be made.",
    "model": "omnivoice is not installed. Install it in Settings > Modules.",
    "model that starts": "omnivoice is installed, but it did not start. Restart Mimvox to try again.",
    "voice training": "Voice training is not installed. Install it in Settings > Modules.",
    "trained model": "The voice V has no trained model anymore. Train it again.",
    "native accent": "Native accent is not installed. Install it in Settings > Modules.",
    "native clip": "The native reference clips are missing. Reinstall Mimvox to add them.",
    "file of the native clip": "The native reference clips are missing. Reinstall Mimvox to add them.",
    "commercial use of the voice": "The voice V was made from speech that is for non-commercial use only, "
    "so no new takes can be made in Commercial mode.",
    "commercial use of the model": "omnivoice is for non-commercial use only, "
    "so no new takes can be made in Commercial mode.",
    "loaded model": "The speech model is still loading. Try again in a moment.",
    "graphics card": "Speech is paused while a voice trains.",
    "graphics card meanwhile": "Speech is paused while a voice trains.",
    "loaded converter": "The trained voice is still loading. Try again in a moment.",
}
# What the result was made with, what of it is lost, and the code and the reason of the refusal.
GONE = [
    ("own", "voice", "not_found", None),
    ("own", "sample", "not_found", None),
    ("own", "model", "not_ready", None),
    ("own", "model that starts", "not_ready", None),
    ("own-rvc", "voice training", "not_ready", None),
    ("own-rvc", "trained model", "not_ready", None),
    ("native-zero-shot", "native accent", "not_ready", None),
    ("native-zero-shot", "native clip", "not_ready", None),
    ("native-zero-shot", "file of the native clip", "not_ready", None),
]
NOT_ALLOWED = [
    ("own", "commercial use of the voice", "bad_request", "personal_voice"),
    ("own", "commercial use of the model", "bad_request", "commercial"),
]
PASSES = [
    ("own", "loaded model", "not_ready", "loading"),
    ("own", "graphics card", "not_ready", "paused"),
    ("native-zero-shot", "graphics card meanwhile", "not_ready", "paused"),
    ("own-rvc", "loaded converter", "not_ready", "loading"),
]


LATER = pytest.mark.parametrize("setting", ["model", "converter", "native_voice"])
OF_A_LATER_VERSION = "zonos-9 is missing from this version of Mimvox, so no new takes can be made."


def losing(*cases):
    ids = [f"{setup}: {lost}" for setup, lost, *_ in cases]
    return pytest.mark.parametrize(("setup", "lost", "code", "reason"), cases, ids=ids)


def licensed(data, monkeypatch, setup):
    """A result that both modes open."""
    return made(data, LICENSED, licensing.label(NUMBER), **speaking.set_up(data, monkeypatch, setup))


@losing(*GONE, *NOT_ALLOWED, *PASSES)
def test_nothing_speaks_in_the_place_of_what_is_missing(data, monkeypatch, native_dir, lose, setup, lost, code, reason):
    done = licensed(data, monkeypatch, setup)
    lose(lost)
    assert refusal(data, done) == (code, SAYS[lost], reason)


def cannot_make(data, done):
    """What an opened result says of why no new takes of it can be made; None when it says nothing."""
    return open_parts(data, done).get("cannot_make")


@losing(*GONE, *NOT_ALLOWED)
def test_a_result_opens_with_the_reason_why_nothing_can_speak_it_again(
    data, monkeypatch, native_dir, lose, setup, lost, code, reason
):
    done = licensed(data, monkeypatch, setup)
    lose(lost)
    assert cannot_make(data, done) == {
        "code": code,
        "message": SAYS[lost],
        **({"reason": reason} if reason else {}),
    }


@LATER
def test_a_result_opens_with_what_only_another_version_has(data, setting):
    _, done = speak(data)
    rerecord(data, set_to("zonos-9", "settings", setting))
    assert cannot_make(data, done) == {"code": "not_ready", "message": OF_A_LATER_VERSION}


@pytest.mark.parametrize("setup", speaking.SETUPS)
def test_a_result_opens_without_a_reason_when_new_takes_can_be_made(data, monkeypatch, setup):
    assert cannot_make(data, licensed(data, monkeypatch, setup)) is None


def test_personal_mode_makes_new_takes_with_a_voice_that_commercial_mode_does_not_allow(data, done):
    voice_made_by(data, "omnivoice")
    assert cannot_make(data, done) is None


@losing(*PASSES, ("own", "generation slot", "busy", "generation"))
def test_a_result_opens_without_a_reason_that_passes_by_itself(data, monkeypatch, lose, setup, lost, code, reason):
    done = licensed(data, monkeypatch, setup)
    lose(lost)
    assert cannot_make(data, done) is None


FILES = ("omnivoice", zsvc.MODEL, zsvc.STAMP)  # of the zero-shot converter


@pytest.fixture
def installation(tmp_path, monkeypatch):
    """What setup installs for both converters, looked for as the engine does: the runtime, and the files."""
    monkeypatch.setattr(rvc, "available", RVC_AVAILABLE)
    monkeypatch.setattr(zsvc, "available", ZERO_SHOT_AVAILABLE)
    files = {name: tmp_path / "runtime" / name for name in ("rvc", *FILES)}
    (tmp_path / "runtime" / "applio").mkdir(parents=True)
    for file in files.values():
        file.touch()
    paths = {"applio": tmp_path / "runtime" / "applio", "converter_model": tmp_path / "runtime"}
    return {"python": {"rvc": files["rvc"], "omnivoice": files["omnivoice"]}, "paths": paths}, files


def opened_with(runtime, data, done):
    ctx = speaking.Ctx(data.root)
    ctx.runtime = runtime
    return parts.parts_open(ctx, {"path": str(done["path"]), "sha256": done["sha256"]}).get("cannot_make")


@pytest.mark.parametrize("setup", ["own-rvc", "native-zero-shot"])
def test_a_result_opens_without_preparing_its_converter(data, monkeypatch, installation, setup):
    done, prepared = licensed(data, monkeypatch, setup), []
    for converter in (rvc, zsvc):
        monkeypatch.setattr(converter, "get", lambda *_at: prepared.append(setup))
    assert (opened_with(installation[0], data, done), prepared) == (None, [])


@pytest.mark.parametrize(
    ("setup", "file", "lost"),
    [
        ("own-rvc", "rvc", "voice training"),
        *(("native-zero-shot", file, "native accent") for file in FILES),
    ],
)
def test_a_result_opens_with_the_module_that_is_not_installed(data, monkeypatch, installation, setup, file, lost):
    done, (runtime, files) = licensed(data, monkeypatch, setup), installation
    files[file].unlink()
    assert opened_with(runtime, data, done) == {"code": "not_ready", "message": SAYS[lost]}


@pytest.fixture
def turn_off(monkeypatch):
    return lambda module: monkeypatch.setattr(components, "_off", {module})


def is_off(name):
    return ("not_ready", f"{name} is turned off. Turn it on in Settings > Modules.", None)


OFF = pytest.mark.parametrize(
    ("setup", "module", "file", "name"),
    [
        ("own-rvc", "training", "rvc", "Voice training"),
        ("native-zero-shot", "native_accent", zsvc.STAMP, "Native accent"),
    ],
    ids=["voice training", "native accent"],
)


@OFF
def test_a_converter_that_is_turned_off_is_not_said_to_be_missing(
    data, monkeypatch, installation, turn_off, setup, module, file, name
):
    done = licensed(data, monkeypatch, setup)
    turn_off(module)
    code, message, _ = is_off(name)
    assert opened_with(installation[0], data, done) == {"code": code, "message": message}


@OFF
def test_a_converter_that_is_turned_off_and_not_installed_is_said_to_be_missing(
    data, monkeypatch, installation, turn_off, setup, module, file, name
):
    done, (runtime, files) = licensed(data, monkeypatch, setup), installation
    turn_off(module)
    files[file].unlink()
    message = f"{name} is not installed. Install it in Settings > Modules."
    assert opened_with(runtime, data, done) == {"code": "not_ready", "message": message}


@pytest.fixture
def real_models(tmp_path, monkeypatch):
    """The runtime of an engine that has these models, and its start with one of them turned off."""
    files = {OMNIVOICE: ("model.safetensors",), HOLOS: (*holos.REQUIRED, holos.STAMP)}
    files[CHATTERBOX] = (*CHATTERBOX.required, clone.STAMP)
    runtime = {"python": {}, "paths": {}}
    for model, names in files.items():
        folder = tmp_path / "models" / model.name
        folder.mkdir(parents=True)
        for name in ("python", *names):
            (folder / name).touch()
        runtime["python"][model.name], runtime["paths"][f"{model.name}_model"] = folder / "python", folder
        for state in ("_status", "_runtime"):  # what `probe` changes
            monkeypatch.setattr(model, state, getattr(model, state))
    monkeypatch.setattr(OMNIVOICE, "_absent", False)
    monkeypatch.setattr(HOLOS, "_loaded_once", False)
    monkeypatch.setattr(backends, "all_backends", lambda: list(files))

    def start(off):
        monkeypatch.setattr(components, "_off", {off})
        for model in files:
            model._status = "loading" if model is OMNIVOICE else "missing"
            model.probe(runtime)

    return runtime, start


MODELS = pytest.mark.parametrize("model", [OMNIVOICE, HOLOS, CHATTERBOX], ids=lambda model: model.name)


@MODELS
def test_a_model_that_is_turned_off_is_not_said_to_be_missing(data, done, real_models, model):
    runtime, start = real_models
    rerecord(data, set_to(model.name, "settings", "model"))
    start(model.component or model.name)
    code, message, _ = is_off(model.label)
    assert opened_with(runtime, data, done) == {"code": code, "message": message}


@MODELS
def test_a_model_that_is_turned_off_and_not_installed_is_said_to_be_missing(data, done, real_models, model):
    runtime, start = real_models
    rerecord(data, set_to(model.name, "settings", "model"))
    Path(runtime["python"][model.name]).unlink()
    start(model.component or model.name)
    message = f"{model.label} is not installed. Install it in Settings > Modules."
    assert opened_with(runtime, data, done) == {"code": "not_ready", "message": message}


LOOKED_AT = [("own-rvc", "rvc"), ("own-rvc", "applio"), *(("native-zero-shot", file) for file in FILES)]


@pytest.fixture(params=LOOKED_AT, ids="-".join)
def denied_converter(data, monkeypatch, installation, request):
    """A result, and the runtime with its converter, of which the system does not let the engine look at one file."""
    setup, name = request.param
    done, (runtime, files) = licensed(data, monkeypatch, setup), installation
    denied, look = files.get(name, runtime["paths"]["applio"]), os.stat

    def refused(path, *args, **kwargs):
        if path == denied or path == str(denied):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return look(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", refused)
    for name in ("is_file", "is_dir"):  # Windows does not ask `os.stat` for them
        there = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda path, there=there: path != denied and there(path))
    return runtime, done


def test_a_result_opens_without_a_reason_while_the_system_refuses_its_converter(data, denied_converter):
    assert opened_with(denied_converter[0], data, denied_converter[1]) is None


def test_a_converter_that_the_system_refuses_counts_as_missing_everywhere_else(data, denied_converter):
    runtime, _ = denied_converter
    assert not (rvc.available(runtime) and zsvc.available(runtime, data.root))


def test_a_converter_that_the_system_refuses_is_not_said_to_be_gone(data, denied_converter):
    ctx = speaking.Ctx(data.root)
    ctx.runtime, done = denied_converter
    with pytest.raises(PermissionError) as refused:
        asyncio.run(parts.parts_make(ctx, asked(done)))
    assert system_error(refused.value).reason == "path.denied"


def rename(data, name):
    voices.update_meta(data, "v", lambda meta: meta.update(name=name))


def test_the_reason_names_the_voice_as_it_is_called_by_now(data, done, lose):
    rename(data, "Anna")
    lose("sample")
    assert cannot_make(data, done)["message"] == SAYS["sample"].replace("V has", "Anna has")


def test_the_reason_names_a_voice_that_is_gone_as_the_result_does(data, done, lose):
    rename(data, "Anna")
    lose("voice")
    assert cannot_make(data, done)["message"] == SAYS["voice"]


@pytest.mark.parametrize("name", [KeyError, None, ["V"], " \n"], ids=["none", "null", "a list", "white space"])
def test_the_reason_has_the_id_of_a_voice_whose_name_nobody_knows(data, done, lose, name):
    rerecord(data, set_to(name, "voice_name"))
    lose("voice")
    assert cannot_make(data, done)["message"] == SAYS["voice"].replace("voice V", "voice v")


IN_LINES = "\n Anna \r\n\t \u2028Maria\u00a0 V \n"


@pytest.mark.parametrize("lost", ["sample", "voice", "trained model", "commercial use of the voice"])
def test_the_reason_has_the_name_of_the_voice_in_one_line(data, monkeypatch, lose, lost):
    done = licensed(data, monkeypatch, "own-rvc")
    rename(data, IN_LINES)
    rerecord(data, set_to(IN_LINES, "voice_name"), done["path"].stem)
    lose(lost)
    assert cannot_make(data, done)["message"] == SAYS[lost].replace("voice V", "voice Anna Maria V")


@pytest.mark.parametrize("lost", ["sample", "voice"])
def test_the_reason_has_a_long_name_of_the_voice_cut_to_80_characters(data, done, lose, lost):
    rename(data, "V" * 5000)
    rerecord(data, set_to("V" * 5000, "voice_name"))
    lose(lost)
    assert cannot_make(data, done)["message"] == SAYS[lost].replace("voice V", f"voice {'V' * 80}…")


@LATER
def test_the_reason_has_the_name_of_what_only_another_version_has_in_one_line(data, setting):
    _, done = speak(data)
    rerecord(data, set_to("\nzonos \n 9\t", "settings", setting))
    assert cannot_make(data, done)["message"] == OF_A_LATER_VERSION.replace("zonos-9", "zonos 9")


def test_a_voice_of_unknown_origin_is_named_in_one_line(data, monkeypatch, installed, lose):
    done = licensed(data, monkeypatch, "own")
    rename(data, IN_LINES)
    of_unknown_origin(data, installed, lose)
    assert refusal(data, done)[1] == t("voices.origin_unknown", voice="Anna Maria V")


FIRST, SECOND = "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"  # when the voice was created, and when another one


def another_sample(data):
    au.write_wav(data.reference("v"), np.full(au.OUT_SR, 0.2, np.float32), au.OUT_SR)


def give_the_id_again(data, done, created=SECOND, **meta):
    """The voice is deleted, and another one with its id was ``created`` from another clip."""
    rerecord(data, set_to(FIRST, "voice_created"), done["path"].stem)
    shutil.rmtree(data.voice("v"))
    data.voice("v").mkdir()
    fields = {"id": "v", "name": "Vera", "language": "en", **meta}
    if created is not KeyError:
        fields["created"] = created
    (data.voice("v") / "voice.json").write_text(json.dumps(fields), encoding="utf-8")
    another_sample(data)


VOICE_GONE = ("not_found", SAYS["voice"], None)


def test_the_voice_of_a_result_is_gone_when_another_one_has_its_id(data, done):
    give_the_id_again(data, done)
    assert cannot_make(data, done) == {"code": "not_found", "message": SAYS["voice"]}


def test_a_voice_with_the_id_of_a_deleted_one_does_not_speak_in_its_place(data, done):
    give_the_id_again(data, done)
    assert refusal(data, done) == VOICE_GONE


@pytest.mark.parametrize("designed_by", [None, "omnivoice"], ids=["unknown", "not commercial"])
def test_nothing_is_said_of_the_license_of_a_voice_with_the_id_of_a_deleted_one(
    data, monkeypatch, installed, designed_by
):
    done = licensed(data, monkeypatch, "own")
    installed["omnivoice"].component = "voxcpm"  # allowed
    give_the_id_again(data, done, designed_by=designed_by)
    licensing.load(NUMBER)
    assert refusal(data, done) == VOICE_GONE


def test_a_voice_imported_again_from_the_same_clip_is_the_voice_of_the_result(data, done):
    sample = data.reference("v").read_bytes()
    give_the_id_again(data, done)
    data.reference("v").write_bytes(sample)
    assert cannot_make(data, done) is None


def test_a_voice_that_spoke_one_part_is_the_voice_of_the_result(data, done):
    """It was changed while the result was made, and imported again since."""
    rerecord(data, set_to("0123456789abcdef", "segments", 1, "voice"))
    sample = data.reference("v").read_bytes()
    give_the_id_again(data, done)
    data.reference("v").write_bytes(sample)
    assert cannot_make(data, done) is None


def test_a_voice_that_was_created_before_the_deleted_one_is_another_one_too(data, done):
    """It came from a bundle, which keeps what its own voice says."""
    give_the_id_again(data, done, "2025-01-01T00:00:00Z")
    assert refusal(data, done) == VOICE_GONE


@pytest.mark.parametrize("created", ["2026-01-01T00:00:00Z", "2100-01-01T00:00:00Z"], ids=["before", "clock ahead"])
def test_a_voice_with_another_sample_is_the_same_one_whenever_it_was_created(data, created):
    speaking.created(data, created)
    _, done = speak(data)
    another_sample(data)
    opened = open_parts(data, done)
    assert (names(make(data, done)), opened["voice_changed"]) == (["parts.made", "parts.done"], True)


@pytest.mark.parametrize("created", [None, 1_800_000_000, KeyError], ids=["null", "a number", "none"])
def test_a_voice_that_does_not_say_when_it_was_created_is_only_said_to_have_changed(data, done, created):
    give_the_id_again(data, done, created)
    opened = open_parts(data, done)
    assert (names(make(data, done)), opened["voice_changed"]) == (["parts.made", "parts.done"], True)


@pytest.mark.parametrize("recorded", [None, 1_767_225_600, KeyError], ids=["null", "a number", "none"])
def test_a_result_that_does_not_say_when_its_voice_was_created_keeps_the_voice(data, done, recorded):
    give_the_id_again(data, done)
    rerecord(data, set_to(recorded, "voice_created"))
    assert cannot_make(data, done) is None


def test_a_voice_whose_clip_the_system_refuses_is_not_said_to_be_another_one(data, done, monkeypatch):
    give_the_id_again(data, done)
    refuse(monkeypatch, "reference.wav", "stat")
    assert cannot_make(data, done) is None


@pytest.fixture
def denied_clip(data, monkeypatch):
    """A result that a clip in its language spoke. The voice was deleted and imported again from the same files, and the
    system does not let the engine look at that clip now."""
    clip = data.reference("v").with_name("reference_en.wav")
    au.write_wav(clip, np.full(au.OUT_SR, 0.3, np.float32), au.OUT_SR)
    done, spoke = speak(data)[1], clip.read_bytes()
    give_the_id_again(data, done)
    clip.write_bytes(spoke)
    assert cannot_make(data, done) is None
    refuse(monkeypatch, clip.name, "stat")
    return done


def test_a_voice_whose_clip_in_the_language_the_system_refuses_is_not_said_to_be_another_one(data, denied_clip):
    assert cannot_make(data, denied_clip) is None


def test_no_take_is_made_while_the_system_refuses_the_clip_in_the_language(data, denied_clip):
    with pytest.raises(PermissionError) as refused:
        asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(denied_clip)))
    assert system_error(refused.value).reason == "path.denied"


def refuse(monkeypatch, name, call):
    """The system lets no program ``call`` the file of the voice with this ``name``."""
    real, there = getattr(Path, call), Path.is_file

    def refused(path, *args, **kwargs):
        if path.name == name and path.parent.name == "v":
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    def is_file(path):  # which says so of what the system refuses
        return not (path.name == name and path.parent.name == "v") and there(path)

    monkeypatch.setattr(Path, call, refused)
    if call == "stat":
        monkeypatch.setattr(Path, "is_file", is_file)


@pytest.mark.parametrize(("name", "call"), [("voice.json", "open"), ("reference.wav", "stat")])
def test_a_result_opens_without_a_reason_while_the_system_refuses_a_file_of_its_voice(
    data, done, monkeypatch, caplog, name, call
):
    refuse(monkeypatch, name, call)
    assert cannot_make(data, done) is None
    assert "cannot tell whether new takes can be made" in caplog.text


def test_a_recording_that_the_system_refuses_is_not_said_to_be_gone(data, done, monkeypatch):
    refuse(monkeypatch, "reference.wav", "stat")
    with pytest.raises(PermissionError) as refused:
        asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done)))
    assert system_error(refused.value).reason == "path.denied"


@pytest.mark.parametrize("written", ["{", "[]"], ids=["cut off", "a list"])
def test_a_result_opens_without_a_reason_when_what_is_known_of_its_voice_is_damaged(data, done, written):
    (data.voice("v") / "voice.json").write_text(written, encoding="utf-8")
    assert cannot_make(data, done) is None


def of_unknown_origin(data, installed, lose):
    """The voice, in Commercial mode, which allows the model."""
    installed["omnivoice"].component = "voxcpm"
    lose("origin of the voice")


def test_commercial_mode_makes_no_part_with_a_voice_of_unknown_origin(data, monkeypatch, installed, lose):
    done = licensed(data, monkeypatch, "own")
    of_unknown_origin(data, installed, lose)
    assert refusal(data, done) == ("bad_request", t("voices.origin_unknown", voice="V"), "voice_origin_unknown")


def test_a_result_with_a_voice_of_unknown_origin_opens_without_a_reason(data, monkeypatch, installed, lose):
    """The app asks the user about the voice."""
    done = licensed(data, monkeypatch, "own")
    of_unknown_origin(data, installed, lose)
    assert cannot_make(data, done) is None


@losing(*GONE)
def test_what_is_missing_is_told_before_nobody_can_say_where_the_voice_comes_from(
    data, monkeypatch, installed, native_dir, lose, setup, lost, code, reason
):
    done = licensed(data, monkeypatch, setup)
    of_unknown_origin(data, installed, lose)
    lose(lost)
    assert (cannot_make(data, done)["message"], refusal(data, done)) == (SAYS[lost], (code, SAYS[lost], reason))


def test_a_part_waits_for_the_generation_slot(data, done, lose):
    lose("generation slot")
    assert refusal(data, done) == ("busy", t("busy.generation_or_redub"), "generation")


@LATER
def test_what_only_another_version_has_does_not_speak_here(data, setting):
    _, done = speak(data)
    rerecord(data, set_to("zonos-9", "settings", setting))
    assert refusal(data, done) == ("not_ready", OF_A_LATER_VERSION, None)


def make(data, done, *again, during=None):
    """As ``counting``, without the numbers of the counts."""
    return [(event, uncounted(said)) for event, said in counting(data, done, *again, during=during)]


def counting(data, done, *again, during=None):
    """What the engine tells while it makes parts again. ``during``: gets the task of the job before it begins."""
    ctx = speaking.Ctx(data.root)

    async def run():
        answer = await parts.parts_make(ctx, asked(done, *again))
        job = asyncio.ensure_future(ctx.jobs[0](answer["job"]))
        if during:
            during(job)
        await job

    asyncio.run(run())
    return ctx.events


def names(events):
    return [event for event, _ in events]


def error(events):
    """How a job that did not make everything ended."""
    event, said = events[-1]
    assert event == "parts.error"
    return said["code"], said.get("reason")


def before_part(monkeypatch, model, text, act):
    """``act`` happens when the model is asked to speak ``text``."""
    synthesize = model.synthesize

    async def speaks(said, *args):
        if said == text:
            await asyncio.wait_for(asyncio.to_thread(act), 10)
        return await synthesize(said, *args)

    monkeypatch.setattr(model, "synthesize", speaks)


def folder_of(data, done):
    return state_of(data, done).parent


def state(data, done):
    return json.loads(state_of(data, done).read_text(encoding="utf-8"))


def wavs(data, done):
    return {path.name for path in folder_of(data, done).glob("*.wav")}


def named(data, done):
    """The WAVs that the state names."""
    return {take["file"] for part in state(data, done)["parts"].values() for take in part.get("takes", [])}


TAKE = {"take": 2, "text": "Dos.", "licence": None, "played": False, "duration_s": 0.1}


def test_a_part_made_again_has_a_new_take_which_is_chosen_and_not_played(data, done):
    card = {"path": str(done["path"]), "sha256": done["sha256"], "parts": "ok", "takes": 1}
    assert make(data, done, wanted(id="a1", part=2, text="Dos.")) == [
        ("parts.made", {**card, "id": "a1", "part": 2, "take": 2, "duration_s": 0.1}),
        ("parts.done", card),
    ]
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]


def test_a_take_may_lack_words_when_one_of_its_pieces_does(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Tres.")
    texts = {"a1": "Dos. [slow] Tres. [fast] Quattro.", "a2": "Dos. [slow] Quattro."}
    make(data, done, *(wanted(id=i, part=2, text=text) for i, text in texts.items()))
    (part,) = kept(data, done)
    assert [take.get("unsaid") for take in part["takes"]] == [True, None]


@pytest.mark.parametrize("again", [False, True], ids=["made", "asked again"])
def test_the_event_of_a_new_take_says_that_it_may_lack_words(data, done, monkeypatch, installed, again):
    speaking.leave_words_out(monkeypatch, installed, "Dos.")
    both = [wanted(id="a1", part=2, text="Dos."), wanted(id="a2", part=3, text="Tres.")]
    if again:
        make(data, done, *both)
    events = make(data, done, *both)
    assert [(said["take"], said.get("unsaid")) for event, said in events if event == "parts.made"] == [
        (2, True),
        (2, None),
    ]


@pytest.mark.parametrize("again", [False, True], ids=["made", "asked again"])
def test_the_event_of_a_new_take_says_how_long_it_is(data, done, again):
    for _ in range(1 + again):
        events = make(data, done, wanted(id="a1", part=2, text="Dos."))
    assert dict(events)["parts.made"].get("duration_s") == 0.1


def test_a_result_opens_with_the_answer_how_long_a_take_is(data, done):
    make(data, done, wanted(id="a1", part=2, text="Dos."))
    (answer,) = open_parts(data, done)["answers"]
    assert answer.get("duration_s") == 0.1


def test_the_answer_about_a_deleted_take_says_nothing_of_its_speech(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Dos.")
    make(data, done, wanted(id="a1", part=2, text="Dos."))
    delete_take(data, done, 2)
    assert open_parts(data, done)["answers"] == [{"id": "a1", "part": 2, "take": 2}]


def test_a_result_opens_with_the_answer_that_a_take_may_lack_words(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Dos.")
    make(data, done, wanted(id="a1", part=2, text="Dos."))
    (answer,) = open_parts(data, done)["answers"]
    assert answer.get("unsaid") is True


def test_the_answer_names_the_job_and_the_result(data, done):
    answer = asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done)))
    card = {"path": str(done["path"]), "sha256": done["sha256"], "parts": "ok", "takes": 0}
    assert uncounted(answer) == {"job": tts._ACTIVE[0], **card}


def test_the_next_job_can_start_once_this_one_says_that_it_ended(data, done, monkeypatch):
    busy = []
    monkeypatch.setattr(speaking.Ctx, "emit", lambda _ctx, event, _said, job=None: busy.append((event, tts.is_busy())))
    make(data, done)
    assert busy == [("parts.made", True), ("parts.done", False)]


def test_the_state_holds_what_saving_a_take_needs(data, done, installed):
    """The file that later versions read, too."""
    said = [{"text": "Dos. "}, {"text": "[slow] пять", "was": "[slow] 5"}, {"text": "."}]
    make(data, done, wanted(id="a1", part=2, text="Dos. [slow] 5.", pieces=said))
    (name,) = wavs(data, done)
    voice = results.voice_fingerprint(data, "v", "en", speak(data)[0]["settings"])
    first = {"start": 0.0, "end": 0.1, "text": "Dos.", "style": None, "speed": None, "paragraph": False}
    then = {"start": 0.3, "end": 0.4, "text": "пять.", "style": None, "speed": "slow", "paragraph": True}
    take = {
        "take": 2,
        "file": name,
        "sha256": results.sha256(folder_of(data, done) / name),
        "text": "Dos. [slow] 5.",
        "pieces": said,
        "segments": [
            {**first, "samples": [0, 4410], "voice": voice, "original": "Dos."},
            {
                **then,
                "samples": [13230, 17640],
                "voice": voice,
                "original": " [slow] 5.",
                "pieces": [{"text": " "}, {"text": "[slow] пять", "was": "[slow] 5"}, {"text": "."}],
            },
        ],
        "licence": None,
        "played": False,
    }
    assert state(data, done) == {
        "sha256": done["sha256"],
        "parts": {"2": {"takes": [take], "chosen": 2}},
        "answers": {"a1": {"part": 2, "take": 2}},
    }


@pytest.fixture
def asks(monkeypatch, installed):
    """Fills up with what the model and the converters are asked for, without the files of the job."""
    model, call, found = installed["omnivoice"], speaking.Process.call, {"model": [], "converter": []}
    synthesize = model.synthesize

    async def speaks(text, lang, ref, params):
        how = {key: value for key, value in vars(params).items() if key != "out_path"}
        found["model"].append((text, lang, str(ref), how))
        return await synthesize(text, lang, ref, params)

    async def converts(process, op, params, **kwargs):
        found["converter"].append((op, {key: value for key, value in params.items() if key not in ("in", "out")}))
        return await call(process, op, params, **kwargs)

    monkeypatch.setattr(model, "synthesize", speaks)
    monkeypatch.setattr(speaking.Process, "call", converts)
    return found


def spoken(asks):
    return [(text, how["style"], how["duration_factor"]) for text, _, _, how in asks["model"]]


@pytest.mark.parametrize("setup", speaking.SETUPS)
def test_a_part_is_made_with_the_settings_of_the_result(data, monkeypatch, asks, setup):
    params = speaking.set_up(data, monkeypatch, setup)
    settings = {"speed": 0.9, "expressiveness": 0.6, "quality": "fast", "voice_match": 0.7}
    # Speak makes the first of its parts in fewer steps, which is not for a take.
    _, done = speak(data, text="[slow] One.\nTwo.", **settings, **params)
    before = {who: found[-1:] for who, found in asks.items()}
    for found in asks.values():
        found.clear()
    make(data, done, wanted(part=2, text="Two."))
    assert asks == before


def test_a_part_is_converted_beside_a_model_that_works_on_several_as_speak_does(data, monkeypatch, installed):
    """The converter of the other models runs in OmniVoice's process, which would stop this model to make room."""
    process = speaking.Process(speaking.ZERO_SHOT_HZ)
    beside = zsvc.ZsvcWorker("model", lambda: process)
    monkeypatch.setattr(installed["omnivoice"], "at_once", 16)
    monkeypatch.setattr(zsvc, "get", lambda _runtime, _root, together=False: beside if together else None)
    _, done = speak(data, accent="native-us")
    make(data, done)
    assert [op for op, _ in process.asked] == ["zs_convert"] * 2


def test_a_take_has_no_voice_fingerprint_when_the_sample_was_replaced_while_its_pitch_was_measured(
    data, monkeypatch, tmp_path
):
    _, done = speak(data, **speaking.set_up(data, monkeypatch, "native-rvc"))
    make(data, done, wanted(id="a1"))
    speaking.measure_pitch(monkeypatch, meanwhile=lambda: speaking.replace_sample(data, tmp_path))
    accent._F0_CACHE.clear()
    make(data, done, wanted(id="a2"))
    takes = state(data, done)["parts"]["1"]["takes"]
    assert ["voice" in take["segments"][0] for take in takes] == [True, False]


def test_a_result_of_auto_is_made_with_the_model_that_spoke_it(data, installed):
    """Auto would take HolosTTS for Ukrainian now."""
    installed["holos"].there = False
    _, done = speak(data, language="uk", text="Раз.")
    installed["holos"].there = True
    make(data, done)
    assert (len(installed["omnivoice"].heard), installed["holos"].heard) == (2, [])


LONG_SENTENCE = "На дверях старого дома висел тяжёлый замок, и ключа от него давно ни у кого не было. "


@pytest.mark.parametrize(
    ("text", "says"),
    [
        pytest.param(
            LONG_SENTENCE + LONG_SENTENCE.strip(),
            [(LONG_SENTENCE + LONG_SENTENCE.strip(), None, 1.0)],
            id="two sentences",
        ),
        pytest.param("Uno. [slow] Dos.", [("Uno.", None, 1.0), ("Dos.", None, 1.3333)], id="a speed in the middle"),
        pytest.param("[whisper] Uno.", [("Uno.", "whisper", 1.0)], id="a style"),
        pytest.param("字" * 230, [("字" * 230, None, 1.0)], id="long, without a space"),
    ],
)
def test_a_changed_text_is_cut_where_speak_cuts_without_a_short_first_piece(
    data, done, monkeypatch, installed, asks, text, says
):
    monkeypatch.setattr(installed["omnivoice"], "marks", frozenset(marks.ALL))
    monkeypatch.setattr(installed["omnivoice"], "count_tokens", len if "字" in text else lambda said: len(said) // 3)
    asks["model"].clear()
    make(data, done, wanted(part=2, text=text))
    assert [(said, style, pytest.approx(factor, abs=1e-3)) for said, style, factor in spoken(asks)] == says


def test_a_text_too_long_for_one_piece_becomes_one_take_with_the_pauses_of_speak(data, done, asks):
    asks["model"].clear()
    make(data, done, wanted(part=2, text=(LONG_SENTENCE * 5).strip()))
    pieces = [text for text, *_ in spoken(asks)]
    assert (len(pieces) > 1, " ".join(pieces)) == (True, (LONG_SENTENCE * 5).strip())
    (name,) = wavs(data, done)
    with sf.SoundFile(folder_of(data, done) / name) as file:
        assert (file.samplerate, file.channels, file.subtype) == (44100, 1, "PCM_16")
        said = file.read() != 0
    one, pause = np.ones(au.OUT_SR // 10, bool), np.zeros(au.OUT_SR // 5, bool)
    assert np.array_equal(said, np.concatenate([one, *[pause, one] * (len(pieces) - 1)]))


ORIGINAL = {
    "text": "Hush, said five times.",  # not what a cut of the original text would give
    "style": "whisper",
    "speed": "slow",
    "original": "[whisper] Hush 5 times.\n",
    "pieces": [{"text": "[whisper] Hush "}, {"text": "five", "was": "5"}, {"text": " times.\n"}],
}


@pytest.fixture
def whispered(data, installed, monkeypatch):
    """A result whose second part is ``ORIGINAL``."""
    monkeypatch.setattr(installed["omnivoice"], "marks", frozenset(marks.ALL))
    _, done = speak(data, text="One.\nTwo.")
    rerecord(data, lambda record: record["segments"][1].update(ORIGINAL))
    return done


@pytest.mark.parametrize(
    "pieces",
    [
        pytest.param([{"text": "[whisper] Hush "}, {"text": "five", "was": "5"}, {"text": " times."}], id="as it was"),
        pytest.param([{"text": "[whisper] Hush five times.", "was": "[whisper] Hush 5 times."}], id="in one piece"),
    ],
)
def test_a_text_that_was_not_changed_is_spoken_as_the_result_spoke_it(data, whispered, asks, pieces):
    make(data, whispered, wanted(part=2, text="[whisper] Hush 5 times.", pieces=pieces))
    assert spoken(asks) == [("Hush, said five times.", "whisper", pytest.approx(1.3333, abs=1e-3))]
    ((segment,),) = [take["segments"] for take in state(data, whispered)["parts"]["2"]["takes"]]
    assert {key: segment[key] for key in ORIGINAL} == ORIGINAL


def test_the_same_text_with_other_spoken_words_counts_as_changed(data, whispered, asks):
    make(data, whispered, wanted(part=2, text="[whisper] Hush 5 times."))
    assert spoken(asks) == [("Hush 5 times.", "whisper", 1.0)]


def test_a_repeated_mark_stays_with_the_take_of_an_unchanged_text(data, installed):
    long = "[slow] " + "word " * 100 + "end."
    record, done = speak(data, text=long)
    second = record["segments"][1]
    assert second["mark_added"] == ["slow"]
    make(data, done, wanted(part=2, text=second["original"].strip()))
    ((segment,),) = [take["segments"] for take in state(data, done)["parts"]["2"]["takes"]]
    assert (segment["text"], segment["mark_added"]) == (second["text"], ["slow"])


@pytest.fixture
def uneven(installed, monkeypatch):
    """The model speaks no two times at one level."""
    levels = itertools.cycle([-38, -12, -30, -16, -24])

    async def speaks(_text, _lang, _ref, params):
        au.write_wav(params.out_path, test_even.said(2, next(levels)), test_even.SR)
        return params.out_path

    monkeypatch.setattr(installed["omnivoice"], "marks", frozenset(marks.ALL))
    monkeypatch.setattr(installed["omnivoice"], "synthesize", speaks)


def loudness(path, segments):
    x, _ = au.read_mono(path)
    return [test_even.db(x[slice(*part["samples"])]) for part in segments]


@pytest.mark.parametrize("changed", [False, True], ids=["the same text", "a changed text"])
@pytest.mark.parametrize(
    ("said", "louder"),
    [
        pytest.param([{"text": "It is late."}], [0], id="plain"),
        pytest.param([{"text": "[whisper] It is late."}], [STYLES["whisper"]], id="a whisper"),
        pytest.param([{"text": "[shout] It is late."}], [STYLES["shout"]], id="a shout"),
        pytest.param([{"text": "It is late!"}], [EXCLAIMED], id="an exclamation mark"),
        pytest.param([{"text": "five factorial", "was": "5!"}, {"text": " is 120."}], [0], id="one that is not said"),
        pytest.param(
            [{"text": "[whisper] It is late. [shout] Go home! [slow] Now."}],
            [STYLES["whisper"], STYLES["shout"] + EXCLAIMED, 0],
            id="several pieces",
        ),
    ],
)
def test_a_take_is_as_loud_as_speak_makes_its_text(data, uneven, said, louder, changed):
    text = marks.as_written(said)
    spoken = {"spoken": "".join(piece["text"] for piece in said), "spoken_pieces": said}
    record, done = speak(data, text=text, **spoken)
    expected = [pytest.approx(LEVEL + db, abs=0.5) for db in louder]
    assert loudness(done["path"], record["segments"]) == expected
    if changed:
        _, done = speak(data, text="One.\nTwo.")
        again = [wanted(part=2, text=text, pieces=said)]
    else:
        edits = [{"text": part["original"].strip(), "pieces": part.get("pieces")} for part in record["segments"]]
        again = [wanted(id=str(at), part=at, **edit) for at, edit in enumerate(edits, 1)]
    make(data, done, *again)
    takes = [part["takes"][0] for part in state(data, done)["parts"].values()]
    sounds = [loudness(folder_of(data, done) / take["file"], take["segments"]) for take in takes]
    assert list(itertools.chain(*sounds)) == expected


@pytest.mark.parametrize("number", [None, NUMBER], ids=["personal", "commercial"])
def test_a_take_has_the_license_in_use_in_its_file_and_in_the_state(data, installed, number):
    installed["chatterbox"] = speaking.Model("chatterbox")
    done = made(data, LICENSED, licensing.label(NUMBER), model="chatterbox")
    voice_made_by(data, licensing.RECORDED)
    licensing.load(number)
    make(data, done)
    (name,) = wavs(data, done)
    ((take,),) = [part["takes"] for part in kept(data, done)]
    with sf.SoundFile(folder_of(data, done) / name) as file:
        assert (file.comment, take["licence"]) == (au.ai_tag(), number and licensing.label(number))


def test_the_takes_of_a_part_are_told_apart(data, done):
    make(data, done, wanted(id="a1", part=2, text="Dos."), wanted(id="a2", part=2, text="Due."))
    first, second = TAKE, {**TAKE, "take": 3, "text": "Due."}
    assert kept(data, done) == [{"part": 2, "takes": [first, second], "chosen": 3}]
    assert len(wavs(data, done)) == 2


def takes(said):
    return [what["takes"] for _, what in said]


def test_every_answer_and_event_says_how_many_parts_have_new_takes(data, done):
    assert (listed(data)["takes"], note(data, done, 2, {"text": "Dos."})["takes"]) == (0, 0)
    again = wanted(id="a1", part=1), LAUGH, wanted(id="a3", part=1), wanted(id="a4", part=3)
    assert takes(make(data, done, *again)) == [1, 1, 1, 2, 2]
    assert takes(make(data, done, *again)) == [2] * 5
    answers = [
        listed(data),
        note(data, done, 2, None),
        test_takes.ask(parts.parts_open, data, done),
        asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done))),
    ]
    assert [answer["takes"] for answer in answers] == [2] * 4


def test_a_job_counts_the_takes_when_it_ends(data, done, monkeypatch):
    """The user can delete one while the job goes on."""
    emit = speaking.Ctx.emit

    def deletes(ctx, event, *args, **kwargs):
        emit(ctx, event, *args, **kwargs)
        change(data, done, parts={})

    monkeypatch.setattr(speaking.Ctx, "emit", deletes)
    assert takes(make(data, done)) == [1, 0]


def test_the_end_of_a_job_counts_no_take_that_is_just_being_deleted(data, done, monkeypatch):
    def deleted():
        change(data, done, parts={})
        lock.lock.release()

    lock, close = test_takes.Lock(deleted), parts._close
    monkeypatch.setitem(parts._LOCKS, done["path"].stem.casefold(), lock)
    monkeypatch.setattr(parts, "_close", lambda folder: close(folder) or lock.lock.acquire())
    assert takes(make(data, done)) == [1, 0]


def test_a_count_from_before_a_deletion_has_the_lower_number(data, done, monkeypatch):
    """The user deletes a take after the job counted for its end, which the app is told of last."""
    make(data, done, wanted(id="a1", part=1))
    release, deletions = tts.release_job, []

    def deletes(job):
        if not deletions:
            deletions.append(test_takes.answer(parts.parts_delete_take, data, done, part=1, take=2))
        release(job)

    monkeypatch.setattr(tts, "release_job", deletes)
    (_, one), (_, end) = counting(data, done, wanted(id="b1", part=2))
    (deletion,) = deletions
    assert (one["takes"], end["takes"], deletion["takes"]) == (2, 2, 1)
    assert one["counted"] < end["counted"] < deletion["counted"]


def test_a_count_gets_its_number_while_nothing_can_change_the_takes(data, done, monkeypatch):
    lock = parts._lock(done["path"].stem)
    monkeypatch.setattr(parts, "_COUNTS", iter(lock.locked, None))
    said = [answer for _, answer in counting(data, done, wanted(id="a1", part=2, text="Dos."), LAUGH)]
    said.append(asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done))))
    for method, change in (
        (parts.parts_open, {}),
        (parts.parts_note, {"part": 2, "edit": None}),
        (parts.parts_play, {"parts": [{"part": 2, "take": 2}]}),
        (parts.parts_save, {"format": "wav"}),
        (parts.parts_delete_take, {"part": 2, "take": 2}),
    ):
        said.append(test_takes.answer(method, data, done, **change))
    assert [answer["counted"] for answer in said] == [True] * 9


def in_the_table(data, done):
    """What the engine answers and tells of a result, each with its name and its form in the table of methods."""
    said = [(TABLE["events"], "data", *told) for told in counting(data, done, wanted(id="a1", part=1), LAUGH)]
    answers = {
        "parts.make": asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked(done))),
        "parts.note": test_takes.answer(parts.parts_note, data, done, part=2, edit=None),
        "parts.open": test_takes.answer(parts.parts_open, data, done),
        "parts.play": test_takes.answer(parts.parts_play, data, done, parts=[{"part": 1, "take": 2}]),
        "parts.save": test_takes.answer(parts.parts_save, data, done, format="wav"),
        "parts.delete_take": test_takes.answer(parts.parts_delete_take, data, done, part=1, take=2),
    }
    said += [(TABLE["methods"], "result", *answer) for answer in answers.items()]
    for table, field, name, answer in said:
        (form,) = [entry[field] for entry in table if entry["name"] == name]
        yield name, answer, form


def test_the_table_of_methods_promises_the_number_of_every_count(data, done):
    for name, answer, form in in_the_table(data, done):
        assert {"takes", "counted"} <= set(form["required"]) <= answer.keys(), name


def test_the_table_of_methods_has_every_field_that_the_engine_answers(data, done):
    for name, answer, form in in_the_table(data, done):
        assert answer.keys() <= form["properties"].keys(), name


def test_the_table_of_methods_has_both_kinds_of_answers_that_opened_parts_hold(data, done):
    make(data, done, wanted(id="a1", part=1), LAUGH)
    (form,) = [entry["result"]["properties"] for entry in TABLE["methods"] if entry["name"] == "parts.open"]
    held = form["answers"]["items"]
    for answer in test_takes.answer(parts.parts_open, data, done)["answers"]:
        (kind,) = [one for one in held["oneOf"] if set(one["required"]) <= answer.keys()]
        assert {*held["required"], *kind["required"]} <= answer.keys() <= held["properties"].keys()


def test_the_table_of_methods_has_what_is_told_of_the_speech_of_a_take(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Dos.")
    events = make(data, done, wanted(id="a1", part=2, text="Dos."))
    opened = open_parts(data, done)
    forms = {entry["name"]: entry for table in TABLE.values() for entry in table}
    held = forms["parts.open"]["result"]["properties"]
    told = [
        (dict(events)["parts.made"], forms["parts.made"]["data"]),
        (opened["state"][0]["takes"][0], held["state"]["items"]["properties"]["takes"]["items"]),
        (opened["answers"][0], held["answers"]["items"]),
    ]
    for answer, form in told:
        assert {"duration_s", "unsaid"} <= answer.keys() <= form["properties"].keys()
        assert not {"duration_s", "unsaid"} & {*form["required"]}, "a damaged or a deleted take has none"


def test_the_table_of_methods_has_every_reason_why_no_new_takes_can_be_made():
    (form,) = [entry["result"] for entry in TABLE["methods"] if entry["name"] == "parts.open"]
    told, cases = form["properties"]["cannot_make"], [*GONE, *NOT_ALLOWED]
    assert ("cannot_make" in form["required"], told["required"]) == (False, ["code", "message"])
    assert set(told["properties"]["code"]["enum"]) == {code for *_, code, _ in cases}
    assert set(told["properties"]["reason"]["enum"]) == {reason for *_, reason in cases if reason}


@pytest.mark.parametrize(
    "noted",
    [{}, {"edit": None}, {"chosen": 1}, {"played": 1}, {"edit": None, "chosen": 1}, {"chosen": 1, "played": 1}],
    ids=str,
)
def test_the_table_of_methods_allows_the_notes_that_the_engine_takes(data, done, noted):
    (form,) = [entry["params"] for entry in TABLE["methods"] if entry["name"] == "parts.note"]
    assert noted.keys() <= form["properties"].keys()
    fits = [one for one in form["oneOf"] if set(one["required"]) <= noted.keys()]
    with contextlib.nullcontext() if len(fits) == 1 else pytest.raises(EngineError):
        test_takes.answer(parts.parts_note, data, done, part=2, **noted)


def of_an_older_result(data, done):
    change(data, done, sha256="a1" * 32)


def of_a_part_that_is_not_there(data, done):
    change(data, done, parts={"4": state(data, done)["parts"]["2"]})


def damaged_take(data, done):
    found = state(data, done)["parts"]
    del found["2"]["takes"][0]["file"]
    change(data, done, parts=found)


def cut_off(data, done):
    state_of(data, done).write_bytes(state_of(data, done).read_bytes()[:-5])


def a_folder(data, done):
    state_of(data, done).unlink()
    state_of(data, done).mkdir()


def no_folder_of_takes(data, _done):
    shutil.rmtree(data.takes, ignore_errors=True)
    data.takes.touch()


@pytest.mark.parametrize(
    "happens", [of_an_older_result, of_a_part_that_is_not_there, damaged_take, cut_off, a_folder, no_folder_of_takes]
)
def test_the_list_counts_no_takes_that_the_result_does_not_open_with(data, done, happens):
    make(data, done, wanted(part=2))
    happens(data, done)
    before = sorted(data.takes.rglob("*"))
    assert (listed(data)["parts"], listed(data)["takes"], sorted(data.takes.rglob("*"))) == ("ok", 0, before)
    assert test_takes.ask(parts.parts_open, data, done)["takes"] == 0


def test_the_log_says_once_that_the_folder_of_all_takes_cannot_be_read(data, done, caplog):
    speak(data)
    no_folder_of_takes(data, done)
    assert [entry["takes"] for entry in results.list_results(data)["results"]] == [0, 0]
    assert [record.levelname for record in caplog.records if str(data.takes) in record.getMessage()] == ["WARNING"]


def test_the_list_counts_no_takes_behind_a_link(data, done, tmp_path):
    make(data, done, wanted(part=2))
    test_takes.linked(folder_of(data, done), tmp_path / "elsewhere")
    assert listed(data)["takes"] == 0


def test_the_list_counts_the_takes_of_a_result_that_the_user_renamed(data, done):
    make(data, test_takes.renamed(done, "Voice."), wanted(part=2))
    assert listed(data)["takes"] == 1


def test_the_list_opens_only_the_states_of_its_page(data, done, opened):
    """Of results that have a folder."""
    speak(data)
    make(data, done, wanted(part=2))
    for limit, states in ((1, []), (2, [state_of(data, done)])):
        opened.clear()
        page = results.list_results(data, limit=limit)["results"]
        assert [path for path in opened if path.name == "state.json"] == states
        assert not [key for entry in page for key in entry if key.startswith("_")]


def replaced(done):
    """By a file of the same size and time."""
    was = done["path"].stat()
    silence(done["path"])
    os.utime(done["path"], ns=(was.st_atime_ns, was.st_mtime_ns))


def lose_record(done):
    results.sidecar_path(done["path"]).unlink()


def another_takes_its_name(data, done):
    """The one other result that is there."""
    (other,) = [path for path in data.outputs.glob("*.wav") if path != done["path"]]
    results.sidecar_path(other).replace(results.sidecar_path(done["path"]))
    other.replace(done["path"])


LAUGH = wanted(id="a2", part=2, text="[laugh]")
SKIPPED = {"id": "a2", "part": 2, "code": "nothing_to_say"}


def test_a_part_with_nothing_to_say_is_skipped_and_the_others_are_made(data, done):
    note(data, done, 2, {"text": "[laugh]"})
    events = make(data, done, wanted(text="Uno."), LAUGH, wanted(id="a3", part=3, text="Tres."))
    assert names(events) == ["parts.made", "parts.skipped", "parts.made", "parts.done"]
    card = {"path": str(done["path"]), "sha256": done["sha256"], "parts": "ok", "takes": 1}
    assert events[1][1] == {**card, **SKIPPED, "message": t("tts.nothing_to_say")}
    first, then = ({"takes": [{**TAKE, "text": text}], "chosen": 2} for text in ("Uno.", "Tres."))
    assert kept(data, done) == [
        {"part": 1, **first},
        {"part": 2, "edit": {"text": "[laugh]"}},
        {"part": 3, **then},
    ]
    assert state(data, done)["answers"]["a2"] == {"part": 2, "code": "nothing_to_say"}


def test_a_part_that_was_skipped_is_skipped_again_in_the_language_of_now(data, done, lose):
    """Also without the voice, as a take that was made is told."""
    first = make(data, done, LAUGH)
    lose("voice")

    def in_russian():
        i18n.set_language("ru")
        return make(data, done, LAUGH), t("tts.nothing_to_say")

    again, says = contextvars.copy_context().run(in_russian)
    assert says != first[0][1]["message"]
    assert again == [("parts.skipped", {**first[0][1], "message": says}), first[1]]


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (lambda done: done["path"].unlink(), test_takes.GONE),
        (lose_record, test_takes.NO_RECORD),
        (replaced, test_takes.CHANGED),
    ],
    ids=["file gone", "record gone", "file replaced"],
)
def test_no_part_is_skipped_of_a_result_that_goes_away_meanwhile(data, done, monkeypatch, happens, says):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    cut = tts.segment_text

    def goes_away(*args, **kwargs):
        happens(done)
        return cut(*args, **kwargs)

    monkeypatch.setattr(tts, "segment_text", goes_away)
    events = make(data, done, LAUGH)
    assert (names(events), error(events)) == (["parts.error"], says)
    assert not list(data.takes.rglob("*"))


def test_a_result_opens_with_what_its_requests_were_answered(data, done):
    """As the events said, which the app can have missed."""
    assert open_parts(data, done)["answers"] == []
    make(data, done, wanted(id="a1", part=3, text="Tres."), LAUGH)
    skipped = {**SKIPPED, "message": t("tts.nothing_to_say")}
    assert open_parts(data, done)["answers"] == [{"id": "a1", "part": 3, "take": 2, "duration_s": 0.1}, skipped]


def test_a_result_opens_without_the_damaged_answers(data, done):
    note(data, done, 1, {"text": "Uno."})
    whole = {"part": 2, "take": 2}
    damaged = {"a1": 5, "a2": {"part": 2}, "a3": {**whole, "take": 1}, "a4": {**whole, "part": 9}}
    change(data, done, answers={**damaged, "a5": whole})
    assert open_parts(data, done)["answers"] == [{"id": "a5", **whole}]


def test_a_skipped_part_does_not_take_the_number_of_a_take(data, done):
    make(data, done, LAUGH, wanted(id="a3", part=2, text="Dos."))
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (lambda _data, done: done["path"].unlink(), ("not_found", "result_gone")),
        (lambda _data, done: lose_record(done), ("bad_request", "no_record")),
        (lambda data, done: test_takes.delete(data, done["path"]), ("not_found", "result_gone")),
        (lambda _data, done: replaced(done), ("bad_request", "result_changed")),
        (
            lambda data, done: rerecord(data, set_to("a1" * 32, "sha256"), done["path"].stem),
            ("bad_request", "result_changed"),
        ),
        (another_takes_its_name, ("bad_request", "result_changed")),
    ],
    ids=["file gone", "record gone", "deleted here", "file replaced", "record replaced", "both replaced"],
)
def test_nothing_is_written_for_a_result_that_goes_away_while_the_voice_speaks(
    data, done, monkeypatch, installed, happens, says
):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: happens(data, done))
    events = make(data, done, wanted(text="Uno."), wanted(id="a2", part=2, text="Dos."))
    assert (names(events), error(events), takes(events)) == (["parts.error"], says, [0])
    assert not list(data.takes.rglob("*"))


@pytest.fixture
def commercial(data, installed):
    """The ``tts.done`` of a result whose voice and model Commercial mode, which is on, allows."""
    installed["omnivoice"].component = "voxcpm"
    voice_made_by(data, licensing.RECORDED)
    done = made(data, LICENSED, licensing.label(NUMBER), text="One.\nTwo.")
    licensing.load(NUMBER)
    return done


def put_in(data, name, tag):
    """Another program gives the voice another sample, from a file with ``tag``."""
    clip = data.tmp / name
    au.write_wav(clip, np.full(au.OUT_SR, 0.2, np.float32), au.OUT_SR, ai_generated=tag)
    voices.voices_import(speaking.Ctx(data.root), {"into": "v", "reference_path": str(clip)})


def say_who_made_it(data, designed_by):
    voices.voices_rename(speaking.Ctx(data.root), {"id": "v", "designed_by": designed_by})


def add_a_recording(data, designed_by):
    """Another program does. Gives the path of the list of the recordings."""
    folder = data.voice("v") / "dataset"
    folder.mkdir()
    au.write_wav(folder / "part1.wav", np.zeros(au.OUT_SR, np.float32), au.OUT_SR)
    kept = {"version": 1, "parts": {"1": {"designed_by": designed_by}}}
    (folder / "meta.json").write_text(json.dumps(kept), encoding="utf-8")
    return folder / "meta.json"


def damage_the_list_of_recordings(data):
    add_a_recording(data, licensing.RECORDED).write_text("{", encoding="utf-8")


LOSES_PERMISSION = {
    "a sample made without a license": (lambda data, _: put_in(data, "a.wav", au.ai_tag(0)), "personal_voice"),
    "a sample of unknown origin": (lambda data, _: put_in(data, "a.wav", au.UNREAD_TAG), "voice_origin_unknown"),
    "recordings of unknown origin": (lambda data, _: damage_the_list_of_recordings(data), "voice_origin_unknown"),
    "a model for other use": (lambda _, found: setattr(found["omnivoice"], "component", "omnivoice"), "commercial"),
    "deleted": (lambda data, _: voices.voices_delete(speaking.Ctx(data.root), {"id": "v"}), None),
}
losing_permission = pytest.mark.parametrize(("happens", "reason"), LOSES_PERMISSION.values(), ids=LOSES_PERMISSION)
TWO = [wanted(id="a1", text="Uno."), wanted(id="a2", part=2, text="Dos.")]


@losing_permission
def test_a_take_is_thrown_away_whose_voice_may_not_be_used_anymore(
    data, commercial, monkeypatch, installed, happens, reason
):
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: happens(data, installed))
    events = make(data, commercial, *TWO)
    assert (names(events), error(events)[1], takes(events)) == (["parts.error"], reason, [0])
    assert not list(data.takes.rglob("*"))


@losing_permission
def test_no_part_is_spoken_once_the_voice_may_not_be_used_anymore(
    data, commercial, monkeypatch, installed, asks, happens, reason
):
    store = parts._store
    monkeypatch.setattr(parts, "_store", lambda *at: (store(*at), happens(data, installed))[0])
    events = make(data, commercial, *TWO)
    assert (names(events), error(events)[1], takes(events)) == (["parts.made", "parts.error"], reason, [1, 1])
    assert [text for text, *_ in spoken(asks)] == ["Uno."]


@SOME_READINGS
def test_a_request_is_judged_on_one_reading_of_the_recordings(data, commercial, monkeypatch, refused):
    refuse_readings(monkeypatch, add_a_recording(data, licensing.UNKNOWN), refused)
    unread = ("bad_request", t("voices.origin_unknown", voice="V"), "voice_origin_unknown")
    known = ("bad_request", SAYS["commercial use of the voice"], "personal_voice")
    assert refusal(data, commercial) == (unread if refused[0] else known)


@SOME_READINGS
def test_a_take_is_judged_on_one_reading_of_the_recordings(data, commercial, monkeypatch, installed, refused):
    def adds():
        refuse_readings(monkeypatch, add_a_recording(data, licensing.UNKNOWN), refused)

    before_part(monkeypatch, installed["omnivoice"], "Uno.", adds)
    events = make(data, commercial, *TWO)
    assert error(events) == ("bad_request", "voice_origin_unknown" if refused[0] else "personal_voice")
    assert not list(data.takes.rglob("*"))


def test_a_take_is_judged_on_one_reading_of_what_is_known_of_the_voice(data, commercial, monkeypatch, installed):
    """Another program tells where the voice comes from between two readings."""
    known, opened, read = data.voice("v") / "voice.json", Path.open, []

    def told_after_one_reading(path, *args, **kwargs):
        if path == known:
            read.append(path)
            designed_by = None if len(read) == 1 else licensing.RECORDED
            with opened(path, "w", encoding="utf-8") as file:
                json.dump({"id": "v", "name": "V", "language": "en", "designed_by": designed_by}, file)
        return opened(path, *args, **kwargs)

    before_part(
        monkeypatch, installed["omnivoice"], "Uno.", lambda: monkeypatch.setattr(Path, "open", told_after_one_reading)
    )
    assert error(make(data, commercial, *TWO)) == ("bad_request", "voice_origin_unknown")


def test_an_answer_about_the_voice_counts_for_the_part_that_is_just_spoken(data, commercial, monkeypatch, installed):
    voices.update_meta(data, "v", lambda meta: meta.update(designed_by_user=["reference.wav"]))
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: say_who_made_it(data, licensing.UNKNOWN))
    assert error(make(data, commercial, *TWO)) == ("bad_request", "personal_voice")


def test_personal_mode_keeps_the_takes_of_a_voice_that_commercial_mode_would_not_allow(
    data, done, monkeypatch, installed
):
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: put_in(data, "a.wav", au.ai_tag(0)))
    assert names(make(data, done, *TWO)) == ["parts.made", "parts.made", "parts.done"]


@pytest.mark.parametrize("lock", [voices._LOCK, store._LOCK], ids=["voices.*", "dataset.*"])
def test_nothing_changes_the_voice_between_its_check_and_the_license_of_the_take(data, commercial, monkeypatch, lock):
    number, held = licensing.number, []

    def another_thread_tries():
        held.append(not lock.acquire(blocking=False))
        if not held[-1]:
            lock.release()

    def looks():
        other = threading.Thread(target=another_thread_tries)
        other.start()
        other.join(10)
        return number()

    monkeypatch.setattr(licensing, "number", looks)
    make(data, commercial, wanted(text="Uno."))
    assert held[-1]


def test_nothing_is_written_for_a_result_that_is_just_being_deleted(data, alone, monkeypatch, installed):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    deletes, waits = threading.Event(), threading.Event()
    monkeypatch.setitem(parts._LOCKS, alone["path"].stem.casefold(), test_takes.Lock(waits.set))
    test_takes.before(monkeypatch, "unlink", alone["path"], lambda: deletes.set() or waits.wait(10))
    deletion = threading.Thread(target=test_takes.delete, args=(data, alone["path"]))
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: deletion.start() or deletes.wait(10))
    events = make(data, alone, wanted(text="Uno."))
    deletion.join(10)
    assert (error(events), waits.is_set()) == (("not_found", "result_gone"), True)
    assert not list(data.takes.rglob("*"))


def test_a_take_that_is_just_being_stored_goes_with_its_result(data, alone, monkeypatch, second):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    state = data.takes / f"{alone['path'].stem}.takes" / "state.json"
    delete = functools.partial(test_takes.delete, data, alone["path"])
    test_takes.before(monkeypatch, "replace", state, lambda: second.comes(delete))
    events = make(data, alone, wanted(text="Uno."), wanted(id="a2", part=2, text="Dos."))
    second.end()
    assert (names(events), error(events)) == (["parts.made", "parts.error"], ("not_found", "result_gone"))
    assert not list(data.takes.rglob("*"))


@posix
@pytest.mark.parametrize("there", [True, False], ids=["to the same sound", "to nothing"])
def test_nothing_is_written_for_a_result_that_becomes_a_link_while_the_voice_speaks(
    data, done, monkeypatch, installed, tmp_path, there
):
    """The file that it leads to has parts of its own."""
    elsewhere = tmp_path / "elsewhere.wav"

    def becomes_a_link():
        done["path"].rename(elsewhere)
        done["path"].symlink_to(elsewhere if there else tmp_path / "nothing.wav")

    speak(data)  # or the results folder would hold no file, as when its drive is away
    before_part(monkeypatch, installed["omnivoice"], "Uno.", becomes_a_link)
    events = make(data, done, wanted(text="Uno."), wanted(id="a2", part=2, text="Dos."))
    assert (names(events), error(events)) == (["parts.error"], ("bad_request", "no_record"))
    assert not list(data.takes.rglob("*"))


def test_a_job_makes_nothing_for_a_result_that_lost_its_record_before_it_starts(data, done):
    ctx = speaking.Ctx(data.root)
    job = asyncio.run(parts.parts_make(ctx, asked(done)))["job"]
    lose_record(done)
    asyncio.run(ctx.jobs[0](job))
    assert (names(ctx.events), error(ctx.events)) == (["parts.error"], test_takes.NO_RECORD)
    assert not list(data.takes.rglob("*"))


def test_a_job_for_a_result_whose_name_a_newer_one_took_leaves_what_is_kept_for_that(data, done):
    ctx = speaking.Ctx(data.root)
    job = asyncio.run(parts.parts_make(ctx, asked(done)))["job"]
    tts.release_job(job)  # for the newer result to be made
    newer = test_takes.another_of_its_name(data, done)
    note(data, newer, 1, {"text": "Cuatro."})
    asyncio.run(ctx.jobs[0](job))
    assert error(ctx.events) == ("bad_request", "result_changed")
    assert kept(data, newer) == [{"part": 1, "edit": {"text": "Cuatro."}}]


def test_an_edit_of_another_part_that_comes_while_the_voice_speaks_is_kept(data, done, monkeypatch, installed):
    before_part(monkeypatch, installed["omnivoice"], "Uno.", lambda: note(data, done, 3, {"text": "Tres."}))
    make(data, done, wanted(text="Uno."))
    assert kept(data, done) == [
        {"part": 1, "takes": [{**TAKE, "text": "Uno."}], "chosen": 2},
        {"part": 3, "edit": {"text": "Tres."}},
    ]


@pytest.mark.parametrize("edit", ["Dos.", "Due."], ids=["what was made", "another text"])
def test_a_new_take_takes_the_place_of_the_unmade_edit(data, done, edit):
    """The app locks a part from the press on, so what is noted of it is older."""
    note(data, done, 2, {"text": edit})
    make(data, done, wanted(part=2, text="Dos."))
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]


def test_a_note_leaves_the_takes_as_they_are(data, done):
    make(data, done, wanted(part=2, text="Dos."))
    takes = {"part": 2, "takes": [TAKE], "chosen": 2}
    for edit, found in (({"text": "Due."}, {"edit": {"text": "Due."}, **takes}), (None, takes)):
        note(data, done, 2, edit)
        assert kept(data, done) == [found]
    assert wavs(data, done) == named(data, done)


@pytest.fixture
def three(data, done):
    """`done`, whose part 2 has the takes 2, 3 and 4."""
    make(data, done, *(wanted(id=f"a{number}", part=2, text=f"Take {number}.") for number in (2, 3, 4)))
    return done


def choose(data, done, part, take):
    return test_takes.ask(parts.parts_note, data, done, part=part, chosen=take)


def edit_and_choice(data, done, part=2):
    """What the user sees of a part: its unmade edit and the number of its chosen take."""
    found = next((said for said in kept(data, done) if said["part"] == part), {})
    return found.get("edit", {}).get("text"), found.get("chosen", 1)


@pytest.mark.parametrize("take", [2, 3, 4])
def test_a_take_that_the_user_chose_is_the_chosen_one(data, three, take):
    choose(data, three, 2, take)
    assert state(data, three)["parts"]["2"]["chosen"] == take


def test_the_state_names_no_chosen_take_once_the_user_chose_the_original_one(data, three):
    choose(data, three, 2, 1)
    assert "chosen" not in state(data, three)["parts"]["2"]


@pytest.mark.parametrize("take", [1, 3, 4], ids=["the original one", "another one", "the chosen one"])
def test_a_choice_takes_the_place_of_the_unmade_edit(data, three, take):
    note(data, three, 2, {"text": "Dos."})
    choose(data, three, 2, take)
    assert edit_and_choice(data, three) == (None, take)


def test_an_edit_does_not_touch_the_choice_before_it(data, three):
    choose(data, three, 2, 3)
    for text in ("Dos.", "Due.", None):
        note(data, three, 2, text and {"text": text})
        assert edit_and_choice(data, three) == (text, 3)


def test_the_original_take_can_be_chosen_when_there_is_no_other(data, done):
    note(data, done, 1, {"text": "Uno."})
    choose(data, done, 1, 1)
    assert list(data.takes.iterdir()) == []


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"chosen": 5}, id="a take that is not there"),
        pytest.param({"part": 1, "chosen": 2}, id="a take of another part"),
        pytest.param({"part": 4, "chosen": 1}, id="part after the last"),
        pytest.param({"chosen": 0}, id="before the original one"),
        pytest.param({"chosen": "3"}, id="number as text"),
        pytest.param({"chosen": True}, id="a truth value"),
        pytest.param({"chosen": None}, id="nothing"),
        pytest.param({"chosen": [3]}, id="a list"),
        pytest.param({"chosen": 3, "edit": {"text": "Dos."}}, id="with an edit"),
        pytest.param({"chosen": 3, "edit": None}, id="with an edit that was taken back"),
        pytest.param({}, id="neither"),
        pytest.param({"played": 3, "edit": None}, id="played, with an edit"),
        pytest.param({"played": 3, "chosen": 3}, id="played, with a choice"),
        pytest.param({"played": 0}, id="played before the original one"),
        pytest.param({"played": "3"}, id="played, number as text"),
        pytest.param({"played": True}, id="played, a truth value"),
        pytest.param({"played": None}, id="played, nothing"),
        pytest.param({"part": 4, "played": 3}, id="played, part after the last"),
    ],
)
def test_a_note_about_a_take_that_does_not_fit_is_refused(data, three, params):
    before = state(data, three)
    asked = {"part": 2, **params}
    assert test_takes.refusal(parts.parts_note, data, three, **asked) == test_takes.BAD
    assert state(data, three) == before


def test_a_damaged_take_cannot_be_chosen(data, three):
    damaged_take(data, three)
    assert test_takes.refusal(parts.parts_note, data, three, part=2, chosen=2) == test_takes.BAD


@pytest.mark.parametrize("noted", [{"chosen": 3}, {"played": 3}], ids=["a choice", "a take that was played"])
def test_every_note_answers_as_an_edit_does(data, three, noted):
    assert test_takes.ask(parts.parts_note, data, three, part=2, **noted) == note(data, three, 2, {"text": "Dos."})


@pytest.fixture(
    params=[
        pytest.param(lambda _data: licensing.load(NUMBER), id="commercial"),
        pytest.param(lambda data: rerecord(data, set_to(None, "settings")), id="no settings in the record"),
    ]
)
def not_open(data, three, request):
    """`three`, which does not open as parts until the test ends."""
    request.param(data)
    with pytest.raises(EngineError):
        open_parts(data, three)
    return three


def test_a_take_can_be_chosen_in_a_result_that_does_not_open(data, not_open):
    choose(data, not_open, 2, 3)
    assert state(data, not_open)["parts"]["2"]["chosen"] == 3


def test_a_take_can_be_played_in_a_result_that_does_not_open_anymore(data, not_open):
    """The mode can change while the mark is on its way."""
    mark_played(data, not_open, 3)
    assert [take["take"] for take in state(data, not_open)["parts"]["2"]["takes"] if take["played"]] == [3]


def test_a_running_job_does_not_bring_an_older_choice_back(data, three, monkeypatch, installed):
    before_part(monkeypatch, installed["omnivoice"], "Tres.", lambda: choose(data, three, 2, 3))
    make(data, three, wanted(id="b1", text="Uno."), wanted(id="b3", part=3, text="Tres."))
    assert [edit_and_choice(data, three, part) for part in (1, 2, 3)] == [(None, 2), (None, 3), (None, 2)]


def mark_played(data, done, take, part=2):
    return test_takes.ask(parts.parts_note, data, done, part=part, played=take)


def unplayed(data, done, part=2):
    """The takes of a part that the app marks as new."""
    (found,) = [said for said in kept(data, done) if said["part"] == part]
    return [take["take"] for take in found["takes"] if not take["played"]]


def test_a_take_that_was_played_is_not_new_anymore(data, three):
    mark_played(data, three, 3)
    assert unplayed(data, three) == [2, 4]


def test_a_take_that_was_played_leaves_the_edit_and_the_choice(data, three):
    choose(data, three, 2, 3)
    note(data, three, 2, {"text": "Dos."})
    mark_played(data, three, 4)
    assert edit_and_choice(data, three) == ("Dos.", 3)


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param({"played": 1}, id="the original one"),
        pytest.param({"played": 9}, id="one that is gone"),
        pytest.param({"played": 3}, id="one that was played already"),
        pytest.param({"played": 2, "part": 3}, id="one of a part without takes"),
    ],
)
def test_a_take_that_has_no_new_mark_writes_nothing_when_it_was_played(data, three, monkeypatch, asked):
    mark_played(data, three, 3)
    disk_fills(monkeypatch, "state.json", room=0)
    assert test_takes.ask(parts.parts_note, data, three, **{"part": 2, **asked})["takes"] == 1


def test_a_take_that_was_played_leaves_no_folder_when_nothing_is_kept(data, done):
    mark_played(data, done, 2)
    assert not data.takes.exists()


def delete_take(data, done, take, part=2):
    return test_takes.ask(parts.parts_delete_take, data, done, part=part, take=take)


def left(data, done, part="2"):
    """The takes that the state still has of a part."""
    return [take["take"] for take in state(data, done).get("parts", {}).get(part, {}).get("takes", [])]


def sound_of(data, done, take):
    (file,) = [kept["file"] for kept in state(data, done)["parts"]["2"]["takes"] if kept["take"] == take]
    return folder_of(data, done) / file


@pytest.mark.parametrize("take", [2, 3, 4])
def test_a_deleted_take_goes_with_its_sound(data, three, take):
    sound = sound_of(data, three, take)
    delete_take(data, three, take)
    assert left(data, three) == [number for number in (2, 3, 4) if number != take]
    assert (sound.exists(), wavs(data, three)) == (False, named(data, three))


@pytest.mark.parametrize(
    ("chosen", "deleted", "then"),
    [
        *((1, deleted, 1) for deleted in (2, 3, 4)),
        *((2, 2, 1), (2, 3, 2), (2, 4, 2)),
        *((3, 2, 3), (3, 3, 2), (3, 4, 3)),
        *((4, 2, 4), (4, 3, 4), (4, 4, 3)),
    ],
)
def test_the_take_before_a_deleted_one_is_chosen_only_when_that_was(data, three, chosen, deleted, then):
    choose(data, three, 2, chosen)
    delete_take(data, three, deleted)
    assert edit_and_choice(data, three) == (None, then)


@pytest.mark.parametrize(
    ("deleted", "edit"), [(3, None), (2, "Dos."), (4, "Dos.")], ids=["chosen", "before it", "after it"]
)
def test_the_unmade_edit_goes_only_with_the_chosen_take(data, three, deleted, edit):
    choose(data, three, 2, 3)
    note(data, three, 2, {"text": "Dos."})
    delete_take(data, three, deleted)
    assert edit_and_choice(data, three)[0] == edit


def test_the_original_take_is_chosen_when_every_other_one_is_deleted(data, three):
    for take in (4, 2, 3):
        delete_take(data, three, take)
    assert (kept(data, three), wavs(data, three)) == ([], set())


def test_the_answers_stay_when_nothing_else_is_kept(data, three):
    answers = state(data, three)["answers"]
    for take in (2, 3, 4):
        delete_take(data, three, take)
    assert state(data, three) == {"sha256": three["sha256"], "answers": answers}


def test_no_folder_stays_when_nothing_at_all_is_kept(data, done):
    make(data, done, wanted(part=2))
    change(data, done, answers={})
    delete_take(data, done, 2)
    assert list(data.takes.iterdir()) == []


@pytest.mark.parametrize("take", [3, 9], ids=["deleted before", "never made"])
def test_a_take_that_is_gone_is_deleted_without_a_change(data, three, monkeypatch, take):
    """The app sends a deletion again when it got no answer."""
    note(data, three, 2, {"text": "Dos."})
    answer = delete_take(data, three, 3)
    before = state(data, three)
    disk_fills(monkeypatch, "state.json")
    assert (delete_take(data, three, take), state(data, three)) == (answer, before)


def test_a_take_is_deleted_whose_sound_is_gone_already(data, three):
    sound_of(data, three, 4).unlink()
    delete_take(data, three, 4)
    assert (left(data, three), edit_and_choice(data, three)) == ([2, 3], (None, 3))


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"take": 1}, id="the original one"),
        pytest.param({"take": 0}, id="before the original one"),
        pytest.param({"take": 2**32}, id="a number that the app cannot read"),
        pytest.param({"take": "2"}, id="number as text"),
        pytest.param({"take": True}, id="a truth value"),
        pytest.param({}, id="no take"),
        pytest.param({"take": 2, "part": 4}, id="part after the last"),
        pytest.param({"take": 2, "part": None}, id="no part"),
    ],
)
def test_a_deletion_that_does_not_fit_is_refused(data, three, params):
    before = state(data, three)
    asked = {"part": 2, **params}
    assert test_takes.refusal(parts.parts_delete_take, data, three, **asked) == test_takes.BAD
    assert state(data, three) == before


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (lambda _data, done: done["path"].unlink(), test_takes.GONE),
        (lambda _data, done: lose_record(done), test_takes.NO_RECORD),
        (lambda data, done: rerecord(data, set_to("a1" * 32, "sha256"), done["path"].stem), test_takes.CHANGED),
    ],
    ids=["file gone", "record gone", "another result"],
)
def test_no_take_is_deleted_of_a_result_that_is_not_whole(data, three, happens, says):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    happens(data, three)
    assert test_takes.refusal(parts.parts_delete_take, data, three, part=2, take=2) == says
    assert left(data, three) == [2, 3, 4]


def test_a_deletion_answers_as_a_note_does(data, three):
    make(data, three, wanted(id="b1", text="Uno."))
    assert delete_take(data, three, 4) == note(data, three, 2, None)
    delete_take(data, three, 3)
    assert delete_take(data, three, 2)["takes"] == 1


def test_a_take_can_be_deleted_in_a_result_that_does_not_open(data, not_open):
    delete_take(data, not_open, 4)
    assert left(data, not_open) == [2, 3]


def test_a_running_job_does_not_bring_a_deleted_take_back(data, three, monkeypatch, installed):
    before_part(monkeypatch, installed["omnivoice"], "Tres.", lambda: delete_take(data, three, 4))
    events = make(data, three, wanted(id="b1", text="Uno."), wanted(id="b3", part=3, text="Tres."))
    assert names(events) == ["parts.made", "parts.made", "parts.done"]
    assert (left(data, three), edit_and_choice(data, three)) == ([2, 3], (None, 3))
    assert wavs(data, three) == named(data, three)


def test_a_running_job_makes_a_part_again_whose_take_was_deleted_meanwhile(data, done, monkeypatch, installed):
    before_part(monkeypatch, installed["omnivoice"], "Due.", lambda: delete_take(data, done, 2))
    make(data, done, wanted(id="a1", part=2, text="Dos."), wanted(id="a2", part=2, text="Due."))
    assert kept(data, done) == [{"part": 2, "takes": [{**TAKE, "take": 3, "text": "Due."}], "chosen": 3}]


def test_a_deletion_that_does_not_fit_on_the_disk_leaves_the_state_as_it_was(data, three, monkeypatch):
    before, sounds = state(data, three), wavs(data, three)
    with monkeypatch.context() as full:
        disk_fills(full, "state.json")
        with pytest.raises(OSError, match="No space left"):
            delete_take(data, three, 4)
    assert (state(data, three), wavs(data, three)) == (before, sounds)


def test_the_sound_of_a_deleted_take_that_is_held_open_goes_at_the_next_change(data, three, monkeypatch):
    held, remove = sound_of(data, three, 4), Path.unlink

    def refused(path, *args, **kwargs):
        if path == held:
            raise test_takes.DENIED
        remove(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", refused)
        delete_take(data, three, 4)
    assert (left(data, three), held.exists()) == ([2, 3], True)
    note(data, three, 1, {"text": "Uno."})
    assert wavs(data, three) == named(data, three)


@posix
def test_a_link_in_the_place_of_the_sound_of_a_deleted_take_stays(data, three, tmp_path):
    sound, elsewhere = sound_of(data, three, 4), tmp_path / "elsewhere.wav"
    test_takes.linked(sound, elsewhere)
    delete_take(data, three, 4)
    assert (left(data, three), sound.is_symlink(), elsewhere.exists()) == ([2, 3], True, True)


def test_the_files_of_others_stay_when_every_take_is_deleted(data, three):
    theirs = {"song.wav", "take-1.wav"}
    for name in theirs:
        (folder_of(data, three) / name).touch()
    for take in (2, 3, 4):
        delete_take(data, three, take)
    assert wavs(data, three) == theirs


def test_a_damaged_take_is_not_chosen_when_the_one_after_it_is_deleted(data, three):
    found = state(data, three)["parts"]
    del found["2"]["takes"][1]["file"]
    change(data, three, parts=found)
    delete_take(data, three, 4)
    assert (left(data, three), edit_and_choice(data, three)) == ([2], (None, 2))


def test_a_deletion_leaves_a_state_that_cannot_be_understood(data, three):
    cut_off(data, three)
    before = {path: path.read_bytes() for path in folder_of(data, three).iterdir()}
    delete_take(data, three, 4)
    assert {path: path.read_bytes() for path in folder_of(data, three).iterdir()} == before


def test_an_edit_that_comes_with_a_deletion_is_kept(data, alone, monkeypatch, second):
    make(data, alone, wanted(part=2, text="Dos."))
    comes = functools.partial(second.comes, lambda: note(data, alone, 1, {"text": "Uno."}))
    test_takes.before(monkeypatch, "replace", data.takes / f"{alone['path'].stem}.takes" / "state.json", comes)
    delete_take(data, alone, 2)
    second.end()
    assert kept(data, alone) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_a_sound_that_cannot_be_removed_does_not_keep_the_others(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    for digit in "123":
        (folder_of(data, done) / f"take-{digit * 16}.wav").touch()
    remove, held = Path.unlink, []

    def refused(path, *args, **kwargs):
        if path.suffix == ".wav" and not held:
            held.append(path)
        if path in held:
            raise test_takes.DENIED
        remove(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refused)
    note(data, done, 1, {"text": "Dos."})
    assert len(wavs(data, done)) == 1


def test_a_sound_without_its_state_leaves_the_takes_before_and_goes_at_the_next_change(data, done, monkeypatch):
    """As when the engine is killed between the two."""
    make(data, done, wanted(id="a1", part=2, text="Dos."))
    with monkeypatch.context() as patched:
        disk_fills(patched, "state.json")
        events = make(data, done, wanted(id="a2", part=2, text="Due."))
    assert (names(events), error(events)) == (["parts.error"], ("internal", None))
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]
    assert len(wavs(data, done)) == 2
    note(data, done, 1, {"text": "Uno."})
    assert (wavs(data, done), len(named(data, done))) == (named(data, done), 1)


def test_a_repeated_request_for_a_part_gets_the_same_answer_and_makes_nothing(data, done, asks):
    first = make(data, done, wanted(id="a1", part=2, text="Dos."))
    asks["model"].clear()
    assert make(data, done, wanted(id="a1", part=2, text="Dos.")) == first
    assert (asks["model"], kept(data, done)) == ([], [{"part": 2, "takes": [TAKE], "chosen": 2}])


def change(data, done, **state_of_it):
    """The state gets these fields."""
    state_of(data, done).write_text(json.dumps({**state(data, done), **state_of_it}), encoding="utf-8")


@pytest.mark.parametrize("text", ["Dos.", "[laugh]"], ids=["made", "skipped"])
def test_an_answer_of_the_state_gives_an_event_only_what_it_says_of_the_part(data, done, text):
    first = make(data, done, wanted(id="a1", part=2, text=text))
    more = {"id": "a7", "path": "take-0123456789abcdef.wav", "sha256": "a1" * 32, "text": text, "message": "Dos."}
    change(data, done, answers={"a1": {**state(data, done)["answers"]["a1"], **more}})
    assert make(data, done, wanted(id="a1", part=2, text=text)) == first


@losing(*GONE, *PASSES)
def test_a_repeated_request_is_answered_without_what_the_take_was_made_with(
    data, monkeypatch, native_dir, lose, setup, lost, code, reason
):
    _, done = speak(data, **speaking.set_up(data, monkeypatch, setup))
    first = make(data, done, wanted(id="a1"))
    lose(lost)
    assert make(data, done, wanted(id="a1")) == first


def test_a_part_that_another_job_made_since_the_request_is_not_made_again(data, done):
    ctx = speaking.Ctx(data.root)
    job = asyncio.run(parts.parts_make(ctx, asked(done, wanted(id="a1"))))["job"]
    tts.release_job(job)  # for the other one
    first = make(data, done, wanted(id="a1"))
    asyncio.run(ctx.jobs[0](job))
    assert ([(event, uncounted(said)) for event, said in ctx.events], len(wavs(data, done))) == (first, 1)


def test_a_request_with_a_part_that_was_not_made_yet_needs_the_voice(data, done, lose):
    make(data, done, wanted(id="a1"))
    lose("voice")
    assert refusal(data, done, wanted(id="a1"), wanted(id="a2", part=2)) == ("not_found", SAYS["voice"], None)


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (lambda _done: licensing.load(NUMBER), "personal_file"),
        (replaced, "result_changed"),
        (lambda done: done["path"].unlink(), "result_gone"),
    ],
    ids=["commercial", "file replaced", "file gone"],
)
def test_a_repeated_request_is_refused_for_the_result_as_any_other(data, done, happens, says):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    make(data, done, wanted(id="a1"))
    happens(done)
    assert refusal(data, done, wanted(id="a1"))[2] == says


def test_a_deleted_take_is_not_made_again_and_its_number_is_not_given_again(data, done):
    first = make(data, done, wanted(id="a1", part=2, text="Dos."))
    delete_take(data, done, 2)
    del dict(first)["parts.made"]["duration_s"]
    again = make(data, done, wanted(id="a1", part=2, text="Dos."))
    assert (again, kept(data, done)) == ([(event, {**said, "takes": 0}) for event, said in first], [])
    make(data, done, wanted(id="a2", part=2, text="Due."))
    assert kept(data, done) == [{"part": 2, "takes": [{**TAKE, "take": 3, "text": "Due."}], "chosen": 3}]


def test_a_stopped_job_leaves_the_takes_it_made(data, done, monkeypatch, installed):
    def stops(job):
        loop = job.get_loop()
        before_part(monkeypatch, installed["omnivoice"], "Dos.", lambda: loop.call_soon_threadsafe(job.cancel))

    events = make(data, done, wanted(text="Uno."), wanted(id="a2", part=2, text="Dos."), during=stops)
    assert (names(events), error(events)) == (["parts.made", "parts.error"], ("cancelled", None))
    assert ([part["part"] for part in kept(data, done)], takes(events)) == ([1], [1, 1])
    assert not tts.is_busy()


def test_a_take_that_is_being_stored_when_the_job_is_stopped_is_told(data, done, monkeypatch, asks):
    def stops(job):
        loop, store = job.get_loop(), results.write_json

        async def cancel():
            job.cancel()
            await asyncio.sleep(0)

        def canceled(*args):
            asyncio.run_coroutine_threadsafe(cancel(), loop).result(10)
            store(*args)

        monkeypatch.setattr(results, "write_json", canceled)

    asks["model"].clear()
    events = make(data, done, wanted(text="Uno."), wanted(id="a2", part=2, text="Dos."), during=stops)
    assert (names(events), error(events)) == (["parts.made", "parts.error"], ("cancelled", None))
    assert ([part["part"] for part in kept(data, done)], [text for text, *_ in spoken(asks)]) == ([1], ["Uno."])


def in_tmp(data):
    """The sounds that other programs can load by `GET /files`. Speak leaves its own there."""
    return {path for path in data.tmp.rglob("*") if path.is_file() and path.stat().st_size}


@pytest.mark.parametrize("end", ["done", "failed", "stopped"])
def test_a_job_that_ends_leaves_no_sound_where_other_programs_get_it(data, monkeypatch, installed, end):
    _, done = speak(data, text="One.\nTwo.", **speaking.set_up(data, monkeypatch, "own-rvc"))
    left, emit = [in_tmp(data)], speaking.Ctx.emit

    def told(ctx, event, *args, **kwargs):
        left.append(in_tmp(data) if event != "parts.made" else left[0])
        emit(ctx, event, *args, **kwargs)

    def stops(job):
        loop = job.get_loop()
        before_part(monkeypatch, installed["omnivoice"], "Dos.", lambda: loop.call_soon_threadsafe(job.cancel))

    def fails():
        raise RuntimeError("out of luck")

    monkeypatch.setattr(speaking.Ctx, "emit", told)
    if end == "failed":
        before_part(monkeypatch, installed["omnivoice"], "Dos.", fails)
    second = wanted(id="a2", part=2, text="Dos.")
    events = make(data, done, wanted(text="Uno."), second, during=stops if end == "stopped" else None)
    assert names(events)[-1] == ("parts.done" if end == "done" else "parts.error")
    assert left[-1] == left[0]


def test_a_model_that_ends_its_sentence_after_a_stop_leaves_no_sound_where_other_programs_get_it(
    data, done, monkeypatch, installed
):
    """Its process makes the folder of the file that it writes."""
    before, late, remove = in_tmp(data), [], parts.pathcheck.remove_tree

    def stops(job):
        async def speaks(_text, _lang, _ref, params):
            late.extend([params.out_path] * 2)
            job.cancel()
            await asyncio.sleep(10)

        monkeypatch.setattr(installed["omnivoice"], "synthesize", speaks)

    def ends_one():
        with contextlib.suppress(OSError):
            speaking.sound(late.pop(), 0.1)

    def removes(folder, **how):
        remove(folder, **how)
        if len(late) == 2:
            ends_one()

    monkeypatch.setattr(parts.pathcheck, "remove_tree", removes)
    assert error(make(data, done, during=stops)) == ("cancelled", None)
    ends_one()
    assert (in_tmp(data), late) == (before, [])


@pytest.mark.parametrize("ends", [("parts.done", None), ("parts.error", "cancelled")], ids=["done", "stopped"])
def test_a_stop_while_the_folder_of_the_job_is_removed_changes_nothing(data, done, monkeypatch, installed, ends):
    remove = parts.pathcheck.remove_tree

    def stops(job):
        def cancel():
            asyncio.run_coroutine_threadsafe(canceled(), job.get_loop()).result(10)

        async def canceled():
            job.cancel()
            await asyncio.sleep(0)

        def removes(folder, **how):
            cancel()
            remove(folder, **how)

        monkeypatch.setattr(parts.pathcheck, "remove_tree", removes)
        if ends[1]:
            before_part(monkeypatch, installed["omnivoice"], "Hello.", cancel)

    events = make(data, done, during=stops)
    assert (events[-1][0], events[-1][1].get("code"), tts.is_busy()) == (*ends, False)


def test_the_log_says_that_the_folder_of_a_job_stays(data, done, monkeypatch, caplog):
    """As on Windows while another program holds a file in it open."""
    before = set(data.tmp.iterdir())
    monkeypatch.setattr(parts.pathcheck, "remove_tree", lambda *_args, **_how: None)
    monkeypatch.setattr(parts, "time", SimpleNamespace(sleep=lambda _seconds: None))
    assert names(make(data, done)) == ["parts.made", "parts.done"]
    (stays,) = set(data.tmp.iterdir()) - before
    assert [record.levelname for record in caplog.records if str(stays) in record.getMessage()] == ["WARNING"]


def written(data, done, *again):
    """The lines of the engine for these jobs, one after another. The API hands them on to those at `GET /events`."""

    async def run():
        engine = Engine(data.root)
        for part in again:
            await parts.parts_make(engine, asked(done, part))
            await engine.end()
        return engine.lines.getvalue().decode()

    return asyncio.run(run())


SECRET = {"text": "Uno secreto.", "pieces": [{"text": "Uno secreto dicho.", "was": "Uno secreto."}]}
HELD = ["secreto", "take-", "state.json", "/takes", "\\takes"]


def held(lines):
    """What no other program may get."""
    return [secret for secret in HELD if secret in lines]


@pytest.mark.parametrize("times", [1, 2], ids=["made", "asked again"])
def test_no_event_of_a_part_that_was_made_holds_its_text_or_file(data, done, times):
    lines = written(data, done, *[wanted(id="a1", **SECRET)] * times)
    said = [json.loads(line)["event"] for line in lines.splitlines()]
    assert (said, held(lines)) == (["parts.made", "parts.done"] * times, [])


@pytest.mark.parametrize(
    ("module", "write", "name"),
    [(au, "write_wav", "take-"), (results, "write_json", "state.json")],
    ids=["wav", "state"],
)
def test_no_event_of_a_take_that_cannot_be_kept_holds_its_text_or_file(
    data, done, monkeypatch, caplog, module, write, name
):
    real = getattr(module, write)

    def denied(path, *args, **kwargs):
        if path.name.startswith(name):
            raise PermissionError(errno.EACCES, "Permission denied: Uno secreto.", str(path))
        real(path, *args, **kwargs)

    monkeypatch.setattr(module, write, denied)
    lines = written(data, done, wanted(**SECRET))
    (event,) = map(json.loads, lines.splitlines())
    assert (event["event"], event["data"]["reason"], held(lines)) == ("parts.error", "path.denied", [])
    assert [secret for secret in ("secreto", name) if secret in caplog.text] == ["secreto", name]


DAMAGES = [
    pytest.param(lambda take: take.pop("file"), id="no file"),
    pytest.param(lambda take: take.update(file="../../outputs/song.wav"), id="a file elsewhere"),
    pytest.param(lambda take: take.update(sha256=5), id="sha256: a number"),
    pytest.param(lambda take: take.update(take="3"), id="number as text"),
    pytest.param(lambda take: take.update(take=1), id="number of the original take"),
    pytest.param(lambda take: take.update(take=2**32), id="number that the app cannot read"),
    pytest.param(lambda take: take.update(take=2), id="number of another take"),
    pytest.param(lambda take: take.update(text=None), id="no text"),
    pytest.param(lambda take: take.update(text="Tres\ud800."), id="half a character"),
    pytest.param(lambda take: take.update(segments=[]), id="no segments"),
    pytest.param(lambda take: take["segments"][0].pop("text"), id="a segment without its words"),
    pytest.param(lambda take: take["segments"][0].update(voice="\ud800"), id="half a character in a segment"),
]


@pytest.mark.parametrize("damage", DAMAGES)
def test_a_damaged_take_takes_neither_the_others_nor_the_edit_with_it(data, done, damage):
    """The one before it is chosen then, as when it is deleted."""
    make(data, done, wanted(id="a1", part=2, text="Dos."), wanted(id="a2", part=2, text="Tres."))
    note(data, done, 2, {"text": "Quattro."})
    found = state(data, done)
    damage(found["parts"]["2"]["takes"][1])
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    left = {"part": 2, "edit": {"text": "Quattro."}, "takes": [TAKE], "chosen": 2}
    assert kept(data, done) == [left]
    note(data, done, 1, {"text": "Uno."})
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}, left]


@pytest.mark.parametrize(
    ("damage", "answers"),
    [
        pytest.param({"licence": "MVX-5"}, {"licence": None}, id="licence"),
        pytest.param({"played": "yes"}, {"played": False}, id="played"),
    ],
)
def test_a_take_stays_when_only_what_is_said_of_it_is_damaged(data, done, damage, answers):
    """Without a license it is a Personal one."""
    make(data, done, wanted(part=2, text="Dos."))
    found = state(data, done)
    found["parts"]["2"]["takes"][0].update(damage)
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    assert kept(data, done) == [{"part": 2, "takes": [{**TAKE, **answers}], "chosen": 2}]


@pytest.mark.parametrize("unsaid", [False, None, 1, "true", ["Dos."]], ids=str)
def test_a_take_stays_without_its_damaged_warning(data, done, unsaid):
    make(data, done, wanted(part=2, text="Dos."))
    found = state(data, done)
    found["parts"]["2"]["takes"][0]["segments"][0]["unsaid"] = unsaid
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]


@pytest.mark.parametrize("samples", [None, [0], [0, 4410.0], [-1, 4410], [6, 4410], [4410, 0], [False, 4410]], ids=str)
def test_a_take_stays_without_its_length_when_the_places_of_its_pieces_are_damaged(data, done, samples):
    make(data, done, wanted(part=2, text="Dos."))
    found = state(data, done)
    found["parts"]["2"]["takes"][0]["segments"][0]["samples"] = samples
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    without = {key: value for key, value in TAKE.items() if key != "duration_s"}
    assert kept(data, done) == [{"part": 2, "takes": [without], "chosen": 2}]


@pytest.mark.parametrize("chosen", [None, 1, "2", 0], ids=str)
def test_the_original_take_is_the_chosen_one_when_the_state_names_no_other(data, done, chosen):
    make(data, done, wanted(part=2, text="Dos."))
    found = state(data, done)
    found["parts"]["2"]["chosen"] = chosen
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    assert kept(data, done) == [{"part": 2, "takes": [TAKE]}]


@pytest.mark.parametrize(
    "answers", [5, {"a1": 5, "a2": {"part": 2}, "\ud800": {"part": 1, "take": 2}}], ids=["all", "some"]
)
def test_damaged_answers_do_not_stop_a_take_from_being_kept(data, done, answers):
    note(data, done, 1, {"text": "Uno."})
    found = {**state(data, done), "answers": answers}
    state_of(data, done).write_text(json.dumps(found), encoding="utf-8")
    make(data, done, wanted(id="a3", part=2, text="Dos."))
    assert [part["part"] for part in kept(data, done)] == [1, 2]
    assert state(data, done)["answers"] == {"a3": {"part": 2, "take": 2}}


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"part": 2, "take": 1}, id="the original take"),
        pytest.param({"part": 2, "take": 2**32}, id="a take that the app cannot read"),
        pytest.param({"part": 3, "take": 2}, id="another part"),
        pytest.param({"part": 0, "take": 2}, id="no part"),
        pytest.param({"part": "2", "take": 2}, id="a part as text"),
        pytest.param({"part": 2, "take": 1, "code": "nothing_to_say"}, id="a take that is damaged, and a reason"),
        pytest.param({"part": 3, "code": "nothing_to_say"}, id="a reason for another part"),
        pytest.param({"part": "2", "code": "nothing_to_say"}, id="a reason for a part as text"),
        pytest.param({"part": 2, "code": "of a later version"}, id="a reason that is not known"),
        pytest.param({"part": 2, "code": ["nothing_to_say"]}, id="a reason in a list"),
    ],
)
def test_a_part_is_made_when_the_answer_to_its_request_is_damaged(data, done, answer):
    note(data, done, 1, {"text": "Uno."})
    change(data, done, answers={"a1": answer})
    assert names(make(data, done, wanted(id="a1", part=2, text="Dos."))) == ["parts.made", "parts.done"]
    assert [take["text"] for take in state(data, done)["parts"]["2"]["takes"]] == ["Dos."]


@pytest.mark.parametrize(
    ("answer", "number"),
    [
        pytest.param({"part": 2, "take": 0}, 2, id="a number before the original take"),
        pytest.param({"part": 2, "take": 2**32}, 2, id="a number that the app cannot read"),
        pytest.param({"part": 2, "take": 2**32 - 1}, 2, id="the last number that the app can read"),
        pytest.param({"part": 3, "take": 5}, 2, id="another part"),
        pytest.param({"part": "2", "take": 5}, 6, id="a part as text"),
        pytest.param({"part": 4, "take": 5}, 6, id="a part that the result does not have"),
    ],
)
def test_a_new_take_gets_a_number_that_the_app_can_read_and_no_take_had(data, done, answer, number):
    """The takes of the saved answers were deleted. One whose part is damaged can have been of any part."""
    note(data, done, 1, {"text": "Uno."})
    change(data, done, answers={"a1": answer})
    note(data, done, 1, {"text": "Uno, dos."})  # writes the state anew
    make(data, done, wanted(id="a2", part=2, text="Dos."))
    assert kept(data, done)[1:] == [{"part": 2, "takes": [{**TAKE, "take": number}], "chosen": number}]


def test_a_take_whose_file_is_gone_does_not_stop_the_result_from_opening(data, done):
    make(data, done, wanted(part=2, text="Dos."))
    for name in wavs(data, done):
        (folder_of(data, done) / name).unlink()
    assert kept(data, done) == [{"part": 2, "takes": [TAKE], "chosen": 2}]


@pytest.mark.parametrize("end", [test_takes.stale, test_takes.deleted_elsewhere, test_takes.deleted_here])
def test_the_takes_of_a_result_go_with_it_and_nothing_else_does(data, done, monkeypatch, end):
    make(data, done, wanted(part=2, text="Dos."))
    folder = folder_of(data, done)
    theirs = [folder / "song.wav", folder / "take-1.wav", folder / "take-0123456789abcdef.mp3"]
    ours = [folder / f"take-0123456789abcdef.wav{ending}" for ending in ("", ".part-4711")]  # cut off meanwhile
    for path in [*theirs, *ours]:
        path.touch()
    end(data, done)
    assert sorted(path for path in data.takes.rglob("*") if path.is_file()) == sorted(theirs)


@posix
def test_no_take_is_written_into_a_folder_that_became_a_link(data, done, monkeypatch, installed, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    note(data, done, 1, {"text": "Uno."})
    become = functools.partial(test_takes.linked, folder_of(data, done), elsewhere)
    before_part(monkeypatch, installed["omnivoice"], "Dos.", become)
    assert error(make(data, done, wanted(text="Dos."))) == ("bad_request", "path.denied")
    assert test_takes.files(elsewhere) == ["state.json"]


@posix
def test_no_part_is_made_while_a_link_has_the_place_of_what_is_kept(data, done, tmp_path):
    """It cannot be told what was made already."""
    note(data, done, 1, {"text": "Uno."})
    test_takes.linked(folder_of(data, done), tmp_path / "elsewhere")
    with pytest.raises(PermissionError):
        make(data, done)
