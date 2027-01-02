import asyncio
import builtins
import errno
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import test_result_settings as speaking
from factories import disk_fills
from mimvox_engine import audio_util as au
from mimvox_engine import backends, licensing, marks, media, parts, results, server, tts, voices
from mimvox_engine.registry import EngineError
from test_result_settings import speak

data, installed = speaking.data, speaking.installed
every_model = backends.all_backends


def listed(data):
    (entry,) = results.list_results(data)["results"]
    return entry


def rerecord(data, change, name="*"):
    """Another program or an older Mimvox left the record like this."""
    (side,) = data.outputs.glob(f"{name}.result.json")
    record = json.loads(side.read_text(encoding="utf-8"))
    change(record)
    side.write_text(json.dumps(record), encoding="utf-8")


NOT_TRUE = pytest.mark.parametrize("unsaid", [False, None, 1, "true", ["Hello."]], ids=str)


def older(record):
    """A record as Mimvox wrote it before it said how each part was made."""
    del record["settings"], record["sha256"]
    record["segments"] = [{key: part[key] for key in ("start", "end", "text")} for part in record["segments"]]


def test_the_list_says_that_a_result_of_this_version_opens(data):
    speak(data)
    assert listed(data)["parts"] == "ok"


@pytest.mark.parametrize("name", ["interview.wav", "20261112_193613.wav"], ids=["copied", "made before sidecars"])
def test_the_list_says_that_a_file_without_a_record_does_not_open(data, name):
    speaking.sound(data.outputs / name, 0.1)
    assert (listed(data)["parts"], listed(data)["takes"]) == ("no_record", 0)


@pytest.mark.parametrize("name", ["edit_20261113_101010.wav", "redub_20261112_193613.wav"], ids=["sidecar", "legacy"])
def test_the_list_says_nothing_of_parts_for_a_redub_result(data, name):
    speaking.sound(data.outputs / name, 0.1)
    if name.startswith("edit_"):
        results.record({"path": data.outputs / name}, {"kind": "redub", "mode": "dub", "ai_generated": True})
    entry = listed(data)
    assert (entry["kind"], "parts" in entry, "takes" in entry) == ("redub", False, False)


def test_the_list_takes_the_sha256_of_a_result_from_its_record(data):
    record, done = speak(data)
    speaking.sound(done["path"], 0.5)
    assert listed(data)["sha256"] == record["sha256"]


def lose_the_place(record):
    """As the engine leaves a record when it does not find a part in the text."""
    for part in record["segments"]:
        del part["original"]


def not_hashed(record):
    """As the engine leaves a record when it cannot read the file that it has just written."""
    del record["sha256"]


@pytest.mark.parametrize("change", [lose_the_place, not_hashed])
def test_the_list_treats_a_record_with_a_gap_as_no_record(data, change):
    speak(data)
    rerecord(data, change)
    assert listed(data)["parts"] == "no_record"


def set_to(value, *keys):
    """A change of a record: ``value`` at ``keys``, or nothing there for ``KeyError``."""

    def change(record):
        *outer, last = keys
        for key in outer:
            record = record[key]
        if value is KeyError:
            del record[last]
        else:
            record[last] = value

    return change


def with_rvc(change):
    def changed(record):
        record["settings"].update(converter="rvc", index_rate=0.5)
        change(record)

    return changed


DAMAGED = [
    pytest.param(set_to(5, "segments"), id="segments: a number"),
    pytest.param(set_to([5], "segments"), id="segments: a list of numbers"),
    pytest.param(set_to([], "segments"), id="segments: empty"),
    pytest.param(set_to(None, "segments", 0, "original"), id="original: null"),
    pytest.param(set_to(["Hello."], "segments", 0, "original"), id="original: a list"),
    pytest.param(set_to({}, "settings"), id="settings: empty"),
    pytest.param(set_to(True, "settings"), id="settings: true"),
    pytest.param(set_to(["omnivoice"], "settings"), id="settings: a list"),
    pytest.param(set_to(KeyError, "settings", "model"), id="no model"),
    pytest.param(set_to(None, "settings", "model"), id="model: null"),
    pytest.param(set_to(KeyError, "settings", "native_voice"), id="no native voice"),
    pytest.param(set_to(["male"], "settings", "native_voice"), id="native voice: a list"),
    pytest.param(set_to(KeyError, "settings", "converter"), id="no converter"),
    pytest.param(set_to(["rvc"], "settings", "converter"), id="converter: a list"),
    pytest.param(set_to(KeyError, "settings", "speed"), id="no speed"),
    pytest.param(set_to("1.0", "settings", "speed"), id="speed: a text"),
    pytest.param(set_to(True, "settings", "speed"), id="speed: true"),
    pytest.param(set_to(KeyError, "settings", "expressiveness"), id="no expressiveness"),
    pytest.param(set_to(None, "settings", "expressiveness"), id="expressiveness: null"),
    pytest.param(set_to(KeyError, "settings", "quality"), id="no quality"),
    pytest.param(set_to(2, "settings", "quality"), id="quality: a number"),
    pytest.param(with_rvc(set_to(KeyError, "settings", "index_rate")), id="rvc, no index rate"),
    pytest.param(with_rvc(set_to(None, "settings", "index_rate")), id="rvc, index rate: null"),
    pytest.param(with_rvc(set_to("0.5", "settings", "index_rate")), id="rvc, index rate: a text"),
    pytest.param(with_rvc(set_to(True, "settings", "index_rate")), id="rvc, index rate: true"),
    pytest.param(set_to(False, "settings", "index_rate"), id="index rate: false"),
    pytest.param(set_to(True, "segments", 0, "voice"), id="voice fingerprint: true"),
    pytest.param(set_to(None, "segments", 0, "voice"), id="voice fingerprint: null"),
    pytest.param(set_to(KeyError, "segments", 0, "text"), id="no spoken words"),
    pytest.param(set_to(["Hello."], "segments", 0, "text"), id="spoken words: a list"),
    pytest.param(set_to(KeyError, "segments", 0, "style"), id="no style"),
    pytest.param(set_to("loud", "segments", 0, "style"), id="a style that is none"),
    pytest.param(set_to(["slow"], "segments", 0, "speed"), id="speed of a part: a list"),
    pytest.param(set_to([{"text": 5}], "segments", 0, "pieces"), id="pieces: numbers"),
    pytest.param(set_to([{"text": "Bye."}], "segments", 0, "pieces"), id="pieces of another text"),
    pytest.param(set_to(KeyError, "segments", 0, "samples"), id="no samples"),
    pytest.param(set_to(4410, "segments", 0, "samples"), id="samples: a number"),
    pytest.param(set_to([4410], "segments", 0, "samples"), id="samples: only one"),
    pytest.param(set_to([0, "4410"], "segments", 0, "samples"), id="samples: a text"),
    pytest.param(set_to([False, 4410], "segments", 0, "samples"), id="samples: false"),
    pytest.param(set_to([-1, 4410], "segments", 0, "samples"), id="samples: before the start"),
    pytest.param(set_to([4410, 0], "segments", 0, "samples"), id="samples: the end first"),
    pytest.param(set_to(KeyError, "voice_id"), id="no voice"),
    pytest.param(set_to(5, "voice_id"), id="voice: a number"),
    pytest.param(set_to(KeyError, "language"), id="no language"),
    pytest.param(set_to(["en"], "language"), id="language: a list"),
]


@pytest.mark.parametrize("change", [older, set_to(None, "settings")], ids=["older", "settings: null"])
def test_the_list_says_that_a_result_of_an_older_mimvox_does_not_open(data, change):
    speak(data)
    rerecord(data, change)
    assert listed(data)["parts"] == "old_record"


@pytest.mark.parametrize("change", DAMAGED)
def test_the_list_treats_a_damaged_record_as_no_record(data, change):
    speak(data)
    rerecord(data, change)
    assert listed(data)["parts"] == "no_record"


def test_the_list_treats_a_record_whose_parts_overlap_as_no_record(data):
    speak(data, text="Hello.\nBye.")
    rerecord(data, lambda record: record["segments"][1].update(samples=[4409, 8820]))
    assert listed(data)["parts"] == "no_record"


@pytest.mark.parametrize(
    "sha256",
    [
        pytest.param(11, id="a number"),
        pytest.param(["a1"], id="a list"),
        pytest.param("", id="empty"),
        pytest.param("a1" * 31, id="too short"),
        pytest.param("a1" * 32 + "\n", id="too long"),
        pytest.param("g1" * 32, id="not hex"),
    ],
)
def test_the_list_treats_a_record_with_a_damaged_sha256_as_no_record(data, sha256):
    speak(data)
    rerecord(data, lambda record: record.update(sha256=sha256))
    entry = listed(data)
    assert (entry["parts"], "sha256" in entry) == ("no_record", False)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("text", 5, id="text: a number"),
        pytest.param("voice_name", ["V"], id="voice name: a list"),
        pytest.param("mode", {}, id="mode: an object"),
        pytest.param("format", 5, id="format: a number"),
        pytest.param("duration_s", math.nan, id="length: not a number"),
        pytest.param("created", 10**400, id="date: too large"),
        pytest.param("path", "\0", id="path: refused by the system"),
    ],
)
def test_the_list_leaves_out_a_damaged_field_of_a_record(data, field, value):
    speak(data)
    kinds = {key: type(said) for key, said in listed(data).items()}
    rerecord(data, set_to(value, field))
    entry = listed(data)
    assert {key: said for key, said in entry.items() if said is not None and type(said) is not kinds.get(key)} == {}
    assert json.dumps(entry, default=str, allow_nan=False)


def test_the_list_treats_a_record_that_is_nested_too_deep_as_no_record(data):
    _, done = speak(data)
    results.sidecar_path(done["path"]).write_bytes(b"[" * 200_000)
    assert listed(data)["parts"] == "no_record"


NUMBER = 427193
PERSONAL, LICENSED = au.ai_tag(0), au.ai_tag(NUMBER)


def made(data, tag, recorded, **params):
    """The ``tts.done`` of a result whose file has ``tag`` (False: none) and whose record names the license
    ``recorded``."""
    _, done = speak(data, **params)
    au.write_wav(done["path"], np.full(au.OUT_SR // 10, 0.1, np.float32), au.OUT_SR, ai_generated=tag)
    done["sha256"] = results.sha256(done["path"])
    rerecord(data, lambda record: record.update(licence=recorded, sha256=done["sha256"]), done["path"].stem)
    return done


@pytest.mark.parametrize(
    ("recorded", "number", "says"),
    [
        pytest.param(None, NUMBER, "personal_file", id="without a license, commercial"),
        pytest.param(None, None, "ok", id="without a license, personal"),
        pytest.param(licensing.label(NUMBER), NUMBER, "ok", id="under a license, commercial"),
        pytest.param(licensing.label(NUMBER), None, "ok", id="under a license, personal"),
    ],
)
def test_the_list_goes_by_the_license_in_the_record(data, recorded, number, says):
    speak(data)
    rerecord(data, lambda record: record.update(licence=recorded))
    licensing.load(number)
    assert listed(data)["parts"] == says


def test_the_list_opens_no_speak_record_without_a_license_as_the_users_own_sound(data):
    speak(data)
    rerecord(data, lambda record: record.update(ai_generated=False))
    licensing.load(NUMBER)
    assert listed(data)["parts"] == "personal_file"


@pytest.fixture
def opened(monkeypatch):
    """What Python and libsndfile open, and the programs that are started."""
    found = []

    def noted(real):
        return lambda what, *args, **kwargs: found.append(what) or real(what, *args, **kwargs)

    for module, name in ((io, "open"), (builtins, "open"), (os, "open"), (subprocess, "Popen")):
        monkeypatch.setattr(module, name, noted(getattr(module, name)))
    start = sf.SoundFile.__init__

    def init(self, file, *args, **kwargs):
        found.append(file)
        start(self, file, *args, **kwargs)

    monkeypatch.setattr(sf.SoundFile, "__init__", init)
    return found


@pytest.mark.parametrize("number", [None, NUMBER], ids=["personal", "commercial"])
def test_the_list_opens_only_the_record_of_a_result(data, opened, number):
    done = made(data, LICENSED, licensing.label(NUMBER))
    licensing.load(number)
    opened.clear()
    results.list_results(data)
    assert opened == [results.sidecar_path(done["path"])]


def test_tts_done_says_what_the_list_says_of_the_parts(data):
    _, done = speak(data)
    entry = listed(data)
    assert (done["parts"], done["sha256"]) == ("ok", entry["sha256"])


def test_tts_done_says_that_a_result_whose_record_was_not_written_does_not_open(data, monkeypatch):
    disk_fills(monkeypatch, results.SIDECAR)
    ctx, params = speaking.Ctx(data.root), {"text": "Hello.", "voice_id": "v", "output_format": "wav"}

    async def run():
        answer = await tts.tts_generate(ctx, params)
        await ctx.jobs[0](answer["job"])

    asyncio.run(run())
    event, done = ctx.events[-1]
    assert (event, done["parts"], "sha256" in done) == ("tts.done", "no_record", False)


def open_parts(data, done, **params):
    """Asks as the app does from the card of the result that ``tts.done`` told of."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], **params}
    return parts.parts_open(speaking.Ctx(data.root), asked)


def refused(data, done, **params):
    with pytest.raises(EngineError) as refusal:
        open_parts(data, done, **params)
    return refusal.value.code, refusal.value.reason


def test_a_result_opens_with_its_record(data):
    record, done = speak(data)
    opened = open_parts(data, done)
    assert (opened["path"], opened["parts"], opened["record"]) == (str(done["path"]), "ok", record)


def test_a_result_opens_without_what_only_the_engine_needs_of_its_record(data):
    speaking.created(data, "2026-01-01T00:00:00Z")
    record, done = speak(data)
    assert open_parts(data, done)["record"] == {key: record[key] for key in record if key != "voice_created"}


def test_the_list_does_not_tell_when_the_voice_of_a_result_was_created(data):
    speaking.created(data, "2026-01-01T00:00:00Z")
    speak(data)
    assert "voice_created" not in listed(data)


def marks_of(data, done, model):
    rerecord(data, set_to(model, "settings", "model"))
    return open_parts(data, done).get("marks")


@pytest.mark.parametrize("there", [True, False], ids=["installed", "not installed"])
def test_a_result_opens_with_the_marks_that_its_model_uses(data, monkeypatch, there):
    _, done = speak(data)
    monkeypatch.setattr(backends, "all_backends", every_model)
    models = {b.name: b for b in every_model()}
    for backend in {type(b) for b in models.values()}:
        monkeypatch.setattr(backend, "status", lambda _self: "ready" if there else "missing")
    used = {name: marks_of(data, done, name) for name in models}
    assert used == {name: [m for m in marks.ALL if m in b.marks] for name, b in models.items()}
    assert (used["holos"], "laugh" in used["omnivoice"]) == (["slow", "fast"], True)


def test_a_result_of_a_model_that_the_engine_does_not_know_opens_without_its_marks(data):
    _, done = speak(data)
    rerecord(data, set_to("of a later version", "settings", "model"))
    assert "marks" not in open_parts(data, done)


def write_number(data, number, *places):
    """``number`` as it stands in the record at each of ``places``: Python itself would write some of them otherwise."""
    for keys in places:
        rerecord(data, set_to("<number>", *keys))
    (side,) = data.outputs.glob("*.result.json")
    side.write_text(side.read_text(encoding="utf-8").replace('"<number>"', number), encoding="utf-8")


def answers(data, *requests):
    """What the app reads of the lines that the engine writes: its parser refuses a line with a number past a float."""

    def number(text):
        assert math.isfinite(float(text)), f"{text:.20} in an answer"
        return float(text)

    async def ask():
        out = io.BytesIO()
        engine = server.Server(out, {}, data.root)
        for method, params in requests:
            engine.on_line(json.dumps({"id": 1, "method": method, "params": params}, default=str).encode())
            await asyncio.gather(*list(engine._requests))
        await engine.flush()
        return out.getvalue().splitlines()

    strict = {"parse_float": number, "parse_int": number, "parse_constant": number}
    return [json.loads(line, **strict)["result"] for line in asyncio.run(ask())]


@pytest.mark.parametrize("number", ["NaN", "-Infinity", "1e400", pytest.param("1" + "0" * 400, id="1 and 400 zeros")])
def test_no_answer_holds_a_number_that_the_apps_parser_refuses(data, number):
    _, done = speak(data)
    not_read = [["settings", "voice_match"], ["segments", 0, "start"], ["of a later version"]]
    write_number(data, number, ["created"], *not_read)
    asked = {"path": done["path"], "sha256": done["sha256"]}
    page, opened = answers(data, ("outputs.list", {}), ("parts.open", asked))
    assert ([entry["parts"] for entry in page["results"]], opened["parts"]) == (["ok"], "ok")


@NOT_TRUE
def test_a_result_opens_without_a_damaged_warning(data, unsaid):
    _, done = speak(data)
    rerecord(data, set_to(unsaid, "segments", 0, "unsaid"))
    (part,) = open_parts(data, done)["record"]["segments"]
    assert "unsaid" not in part


@pytest.mark.parametrize("setting", ["index_rate", "speed", "expressiveness"])
def test_a_setting_past_every_number_counts_as_damaged(data, setting):
    speak(data)
    rerecord(data, with_rvc(lambda _record: None))
    write_number(data, "1e400", ["settings", setting])
    assert listed(data)["parts"] == "no_record"


def test_a_result_whose_file_is_gone_does_not_open(data):
    _, done = speak(data)
    done["path"].unlink()
    assert refused(data, done) == ("not_found", "result_gone")


def test_a_file_that_the_user_put_into_the_folder_does_not_open(data):
    path = data.outputs / "interview.wav"
    speaking.sound(path, 0.1)
    assert refused(data, {"path": path, "sha256": results.sha256(path)}) == ("bad_request", "no_record")


def test_a_result_of_an_older_mimvox_does_not_open(data):
    _, done = speak(data)
    rerecord(data, older)
    assert refused(data, done) == ("bad_request", "old_record")


def test_in_commercial_mode_a_result_made_without_a_license_does_not_open(data):
    _, done = speak(data)
    licensing.load(NUMBER)
    assert refused(data, done) == ("bad_request", "personal_file")


@pytest.mark.parametrize(
    ("tag", "recorded", "says"),
    [
        pytest.param(PERSONAL, licensing.label(NUMBER), "personal_file", id="personal tag, licensed record"),
        pytest.param(LICENSED, None, "ok", id="licensed tag, personal record"),
        pytest.param(False, None, "personal_file", id="no tag, personal record"),
        pytest.param(False, licensing.label(NUMBER), "ok", id="no tag, licensed record"),
    ],
)
def test_a_result_opens_by_the_license_in_the_tag_of_its_file_before_the_record(data, tag, recorded, says):
    done = made(data, tag, recorded)
    licensing.load(NUMBER)
    try:
        answer = open_parts(data, done)["parts"]
    except EngineError as refusal:
        answer = refusal.reason
    assert answer == says


def test_a_result_that_the_list_opens_by_its_record_is_refused_when_its_tag_names_no_license(data):
    done = made(data, PERSONAL, licensing.label(NUMBER))
    licensing.load(NUMBER)
    assert (listed(data)["parts"], refused(data, done)) == ("ok", ("bad_request", "personal_file"))


def when_hashed(monkeypatch, path, act):
    """``act`` happens right after the whole file was read and closed: until then Windows lets nobody replace it."""
    read = results.sha256

    def sha256(file):
        found = read(file)
        if file == path:
            act()
        return found

    monkeypatch.setattr(results, "sha256", sha256)


@pytest.mark.parametrize(
    "replace",
    [
        pytest.param(lambda side, _record: side.write_bytes(b""), id="by a damaged one"),
        pytest.param(lambda side, record: side.write_text(json.dumps(record), "utf-8"), id="by a licensed one"),
    ],
)
def test_the_license_is_that_of_the_record_that_was_checked_when_it_is_replaced(data, monkeypatch, replace):
    done = made(data, False, None)
    side = results.sidecar_path(done["path"])
    licensed = {**json.loads(side.read_text(encoding="utf-8")), "licence": licensing.label(NUMBER)}
    when_hashed(monkeypatch, done["path"], lambda: replace(side, licensed))
    licensing.load(NUMBER)
    assert refused(data, done) == ("bad_request", "personal_file")


def test_a_file_that_is_replaced_while_its_license_is_judged_does_not_open(data, monkeypatch):
    done = made(data, PERSONAL, licensing.label(NUMBER))
    sound = np.full(au.OUT_SR // 10, 0.1, np.float32)
    when_hashed(monkeypatch, done["path"], lambda: au.write_wav(done["path"], sound, au.OUT_SR, ai_generated=LICENSED))
    licensing.load(NUMBER)
    assert refused(data, done) == ("bad_request", "result_changed")


def test_a_speak_record_without_a_license_does_not_open_as_the_users_own_sound(data):
    done = made(data, False, None)
    rerecord(data, lambda record: record.update(ai_generated=False))
    licensing.load(NUMBER)
    assert refused(data, done) == ("bad_request", "personal_file")


def test_a_redub_result_does_not_open(data):
    path = data.outputs / "edit_20261113_101010.wav"
    speaking.sound(path, 0.1)
    results.record({"path": path}, {"kind": "redub", "mode": "dub", "ai_generated": True})
    assert refused(data, {"path": path, "sha256": results.sha256(path)}) == ("bad_request", "no_record")


@pytest.mark.parametrize("after_restart", [False, True])
def test_another_result_that_has_the_name_by_now_does_not_open(data, after_restart):
    _, done = speak(data)
    pressed = listed(data) if after_restart else done
    done["path"].unlink()
    results.sidecar_path(done["path"]).unlink()
    _, other = speak(data, text="Hello.\nBye.")
    other["path"].rename(done["path"])
    results.sidecar_path(other["path"]).rename(results.sidecar_path(done["path"]))
    assert refused(data, pressed) == ("bad_request", "result_changed")


def test_a_result_that_lost_its_record_to_another_of_its_name_does_not_open(data):
    """Results whose names differ only in the format share one record."""
    _, pressed = speak(data)
    _, other = speak(data, text="Hello.\nBye.")
    results.sidecar_path(other["path"]).replace(results.sidecar_path(pressed["path"]))
    assert refused(data, pressed) == ("bad_request", "result_changed")


def silence(path):
    """Another sound in the place of the one in ``path``: as long, in a file of the same size."""
    with wave.open(str(path), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
    path.write_bytes(path.read_bytes().replace(frames, bytes(len(frames))))


def test_a_file_of_the_same_length_with_another_sound_does_not_open(data):
    _, done = speak(data)
    silence(done["path"])
    assert refused(data, done) == ("bad_request", "result_changed")


def test_a_file_that_was_changed_after_it_opened_does_not_open_again(data):
    """Its size and time stay, so they do not tell."""
    _, done = speak(data)
    open_parts(data, done)
    made = done["path"].stat()
    silence(done["path"])
    os.utime(done["path"], ns=(made.st_atime_ns, made.st_mtime_ns))
    now = done["path"].stat()
    assert (now.st_size, now.st_mtime_ns) == (made.st_size, made.st_mtime_ns)
    assert refused(data, done) == ("bad_request", "result_changed")


def test_a_file_that_disappears_before_it_is_read_is_gone(data, monkeypatch):
    _, done = speak(data)
    real = Path.open

    def opened(path, *args, **kwargs):
        if path.name == done["path"].name:
            path.unlink()
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    assert refused(data, done) == ("not_found", "result_gone")


def test_a_file_whose_drive_goes_away_before_it_is_read_is_not_said_to_be_gone(data, monkeypatch):
    """An empty folder has its place then."""
    _, done = speak(data)
    real = Path.open

    def opened(path, *args, **kwargs):
        if path.name == done["path"].name:
            data.outputs.rename(data.root / "outputs of before")
            data.outputs.mkdir()
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    assert refused(data, done) == ("not_ready", "path.missing")


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        pytest.param(PermissionError(errno.EACCES, "Permission denied", "a.wav"), "path.denied", id="held or refused"),
        pytest.param(OSError(errno.EIO, "Input/output error"), None, id="a damaged disk"),
    ],
)
def test_a_file_that_cannot_be_read_is_refused(data, monkeypatch, error, reason):
    _, done = speak(data)
    speaking.deny_reading(monkeypatch, done["path"], error)
    assert refused(data, done) == ("bad_request", reason)


@pytest.mark.parametrize("path", [None, "outputs/20261113_141500.wav"], ids=["none", "relative"])
def test_a_request_without_a_full_path_is_refused(data, path):
    _, done = speak(data)
    assert refused(data, done, path=path) == ("bad_request", None)


def test_a_file_outside_the_results_folder_is_refused(data):
    _, done = speak(data)
    elsewhere = data.root / done["path"].name
    done["path"].rename(elsewhere)
    results.sidecar_path(done["path"]).rename(results.sidecar_path(elsewhere))
    assert refused(data, done, path=str(elsewhere)) == ("bad_request", None)


def test_a_result_that_the_user_moved_to_a_folder_of_the_results_folder_is_refused(data):
    """The list does not show it, and another result can have its name."""
    _, done = speak(data)
    aside = data.outputs / "aside" / done["path"].name
    aside.parent.mkdir()
    done["path"].rename(aside)
    results.sidecar_path(done["path"]).rename(results.sidecar_path(aside))
    assert refused(data, done, path=str(aside)) == ("bad_request", None)


def test_a_request_that_does_not_say_which_result_it_means_is_refused(data):
    _, done = speak(data)
    assert refused(data, done, sha256=None) == ("bad_request", None)


def test_a_result_opens_with_the_voice_it_was_made_with(data):
    _, done = speak(data)
    assert open_parts(data, done)["voice_changed"] is False


def test_a_result_opens_with_a_changed_voice_once_its_sample_was_replaced(data, tmp_path):
    _, done = speak(data)
    speaking.replace_sample(data, tmp_path)
    assert open_parts(data, done)["voice_changed"] is True


def test_a_part_without_a_voice_fingerprint_counts_as_changed(data):
    _, done = speak(data, text="Hello.\nBye.")
    rerecord(data, lambda record: record["segments"][1].pop("voice"))
    assert open_parts(data, done)["voice_changed"] is True


def test_a_voice_that_cannot_be_read_counts_as_changed_as_it_did_when_the_result_was_made(data, monkeypatch):
    speaking.deny_reading(monkeypatch, data.reference("v"))
    _, done = speak(data)
    assert open_parts(data, done)["voice_changed"] is True


def test_a_result_opens_with_a_changed_voice_once_the_voice_was_deleted(data):
    _, done = speak(data)
    shutil.rmtree(data.voice("v"))
    assert open_parts(data, done)["voice_changed"] is True


def voice_made_by(data, designed_by):
    """None: nobody has said what made the voice."""
    voices.update_meta(data, "v", lambda meta: meta.update(designed_by=designed_by))


def wanted(**changed):
    return {"id": "press-1", "part": 1, "text": "Hello.", **changed}


def ask_for_a_take(data, done, **params):
    """Asks to make the first part of a result again."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "parts": [wanted()], **params}
    with pytest.raises(EngineError) as refusal:
        asyncio.run(parts.parts_make(speaking.Ctx(data.root), asked))
    return refusal.value.code, refusal.value.reason


def test_a_result_made_without_a_license_is_refused_for_that_before_its_voice_and_its_model(data):
    """Commercial mode allows neither the model of this result nor its voice, whose origin is not known."""
    _, done = speak(data)
    licensing.load(NUMBER)
    assert ask_for_a_take(data, done) == ("bad_request", "personal_file")


@pytest.mark.parametrize("language", ["en", "uk"], ids=["omnivoice", "holos"])
def test_commercial_mode_makes_no_part_with_a_model_that_it_does_not_allow(data, installed, language):
    installed["holos"].component = "ukrainian"
    done = made(data, LICENSED, licensing.label(NUMBER), language=language)
    voice_made_by(data, licensing.RECORDED)
    licensing.load(NUMBER)
    assert ask_for_a_take(data, done) == ("bad_request", "commercial")


def play(data, done, **params):
    """Asks for the sound of the first part of a result."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "parts": [{"part": 1, "take": 1}], **params}
    with pytest.raises(EngineError) as refusal:
        parts.parts_play(speaking.Ctx(data.root), asked)
    return refusal.value.code, refusal.value.reason


def save(data, done, **params):
    """Asks for a new result of a result with its chosen takes."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], **params}
    with pytest.raises(EngineError) as refusal:
        asyncio.run(parts.parts_save(speaking.Ctx(data.root), asked))
    return refusal.value.code, refusal.value.reason


every_request = pytest.mark.parametrize(
    "ask", [refused, ask_for_a_take, play, save], ids=["open", "make", "play", "save"]
)


@every_request
def test_every_request_refuses_a_result_made_without_a_license_in_commercial_mode(data, ask):
    done = made(data, PERSONAL, licensing.label(NUMBER))
    licensing.load(NUMBER)
    assert ask(data, done) == ("bad_request", "personal_file")


@pytest.mark.parametrize("change", DAMAGED)
@every_request
def test_every_request_refuses_a_result_with_a_damaged_record(data, ask, change):
    _, done = speak(data)
    rerecord(data, change)
    assert ask(data, done) == ("bad_request", "no_record")


def there_while_its_tag_is_read(monkeypatch, path, other):
    """``other`` is at ``path`` while libsndfile reads the tag, and what was there comes back after."""
    monkeypatch.setattr(media, "ffprobe_path", lambda: None)
    kept, start, close = path.with_suffix(".kept"), sf.SoundFile.__init__, sf.SoundFile.close

    def opens(self, file, *args, **kwargs):
        path.replace(kept)
        shutil.copy2(other, path)
        start(self, file, *args, **kwargs)

    def closes(self):
        close(self)
        if kept.exists():
            kept.replace(path)

    monkeypatch.setattr(sf.SoundFile, "__init__", opens)
    monkeypatch.setattr(sf.SoundFile, "close", closes)


@pytest.mark.skipif(os.name == "nt", reason="Windows tells Python no time of a file's last move")
@pytest.mark.parametrize(
    ("ask", "says"),
    [
        pytest.param(refused, "result_changed", id="open"),
        pytest.param(ask_for_a_take, "result_changed", id="make"),
        pytest.param(play, "result_changed", id="play"),
        pytest.param(save, "personal_file", id="save, which judges a copy"),
    ],
)
def test_every_request_refuses_a_result_whose_place_another_file_had_while_the_tag_was_read(
    data, monkeypatch, tmp_path, ask, says
):
    done, other = made(data, PERSONAL, licensing.label(NUMBER)), tmp_path / "licensed.wav"
    au.write_wav(other, np.full(au.OUT_SR // 10, 0.1, np.float32), au.OUT_SR, ai_generated=LICENSED)
    time.sleep(0.02)  # the times of files move on in steps of up to 10 ms
    there_while_its_tag_is_read(monkeypatch, done["path"], other)
    licensing.load(NUMBER)
    assert ask(data, done) == ("bad_request", says)


@every_request
def test_every_request_refuses_a_file_that_was_changed(data, ask):
    _, done = speak(data)
    silence(done["path"])
    assert ask(data, done) == ("bad_request", "result_changed")


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param(None, id="no list"),
        pytest.param([], id="no part"),
        pytest.param(["Hello."], id="no object"),
        pytest.param([wanted(id=None)], id="no id"),
        pytest.param([wanted(id="")], id="empty id"),
        pytest.param([wanted(id="\ud800")], id="half a character as id"),
        pytest.param([wanted(), wanted(part=2)], id="one id twice"),
        pytest.param([wanted(part="1")], id="part as text"),
        pytest.param([wanted(part=True)], id="part as a truth value"),
        pytest.param([wanted(part=0)], id="part before the first"),
        pytest.param([wanted(part=3)], id="part after the last"),
        pytest.param([wanted(text=None)], id="no text"),
        pytest.param([wanted(text=" \n")], id="empty text"),
        pytest.param([wanted(text=" Hello.")], id="white space before the text"),
        pytest.param([wanted(pieces=[{"text": "Bye."}])], id="pieces of another text"),
    ],
)
def test_a_request_whose_parts_do_not_fit_the_result_is_refused(data, asked):
    _, done = speak(data, text="Hello.\nBye.")
    assert ask_for_a_take(data, done, parts=asked) == ("bad_request", None)


def test_the_engine_loads_parts_open_with_its_other_methods():
    """In a process of its own: here the import above has registered it."""
    asks = (
        "from mimvox_engine import registry as r, server; server._load_handlers(); print('parts.open' in r.handlers())"
    )
    sources = {**os.environ, "PYTHONPATH": str(Path(parts.__file__).parents[1])}
    ran = subprocess.run([sys.executable, "-c", asks], env=sources, capture_output=True, text=True, check=True)
    assert ran.stdout.strip() == "True"
