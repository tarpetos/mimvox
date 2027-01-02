"""What the engine keeps for a result in `takes/`."""

import asyncio
import contextlib
import errno
import inspect
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_parts
import test_result_settings as speaking
from factories import disk_fills
from mimvox_engine import licensing, media, parts, results
from mimvox_engine.i18n import t
from mimvox_engine.registry import EngineError
from test_modelfiles import SERVE
from test_parts import rerecord, set_to
from test_path_faults import talk
from test_result_settings import speak

posix = pytest.mark.skipif(os.name == "nt", reason="a link takes rights on Windows, and it has no pipes in folders")
data, installed, opened = speaking.data, speaking.installed, test_parts.opened


three_parts = speaking.once(lambda data, *_: speak(data, text="One.\nTwo.\nThree.")[1])


@pytest.fixture
def done(data, three_parts):
    """The `tts.done` of a result of three parts."""
    return speaking.copied(data, three_parts)


def answer(method, data, done, **params):
    """As the app asks about the result that `tts.done` told of."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], **params}
    said = method(speaking.Ctx(data.root), asked)
    return asyncio.run(said) if inspect.iscoroutine(said) else said


def uncounted(said):
    """An answer or an event without the number of its count, which no other one has."""
    said = dict(said)
    del said["counted"]
    return said


def ask(method, data, done, **params):
    return uncounted(answer(method, data, done, **params))


def note(data, done, part, edit):
    return ask(parts.parts_note, data, done, part=part, edit=edit)


def kept(data, done):
    """What `parts.open` says of each part."""
    return ask(parts.parts_open, data, done)["state"]


def test_an_unmade_edit_is_there_when_the_result_opens_again(data, done):
    note(data, done, 2, {"text": "Замо́к."})
    assert kept(data, done) == [{"part": 2, "edit": {"text": "Замо́к."}}]


def test_an_edit_that_the_user_took_back_is_gone(data, done):
    note(data, done, 1, {"text": "Uno."})
    note(data, done, 2, {"text": "Dos."})
    note(data, done, 1, None)
    assert kept(data, done) == [{"part": 2, "edit": {"text": "Dos."}}]


@pytest.mark.parametrize("before", [[None], [{"text": "Uno."}, None]], ids=["never edited", "taken back"])
def test_a_result_with_nothing_to_keep_has_no_folder(data, done, before):
    for edit in before:
        note(data, done, 1, edit)
    assert list(data.takes.glob("*")) == []


def test_an_edit_that_was_taken_back_is_gone_when_its_folder_cannot_be_removed(data, done, monkeypatch):
    """As while a file manager on Windows shows the folder."""
    note(data, done, 1, {"text": "Uno."})

    def held(_path, *_args, **_kwargs):
        raise DENIED

    monkeypatch.setattr(os, "rmdir", held)
    note(data, done, 1, None)
    assert kept(data, done) == []


def test_the_state_names_the_result_and_what_is_kept_for_each_part(data, done):
    """The file that later versions read, too."""
    edit = {
        "text": "До реки 5 км.",
        "pieces": [{"text": "До реки "}, {"text": "пять км", "was": "5 км"}, {"text": "."}],
    }
    note(data, done, 3, edit)
    state = json.loads((data.takes / done["path"].stem / "state.json").read_text(encoding="utf-8"))
    assert state == {"sha256": done["sha256"], "parts": {"3": {"edit": edit}}}


def refusal(method, data, done, **params):
    with pytest.raises(EngineError) as refused:
        ask(method, data, done, **params)
    return refused.value.code, refused.value.reason


GONE, CHANGED = ("not_found", "result_gone"), ("bad_request", "result_changed")
NO_RECORD = ("bad_request", "no_record")


@pytest.mark.parametrize(
    ("lost", "says"),
    [(["file"], GONE), (["file", "record"], GONE), (["record"], NO_RECORD)],
    ids=["file", "both", "record"],
)
def test_no_edit_is_kept_for_a_result_that_lost_a_file(data, done, lost, says):
    speak(data, text="Four.")  # or the results folder would hold no file, as when its drive is away
    for what in lost:
        (done["path"] if what == "file" else results.sidecar_path(done["path"])).unlink()
    assert refusal(parts.parts_note, data, done, part=1, edit={"text": "Uno."}) == says
    assert not data.takes.exists()


@pytest.mark.parametrize("method", [parts.parts_note, parts.parts_delete_take])
def test_a_lost_record_is_refused_in_the_words_of_opening(data, done, method):
    results.sidecar_path(done["path"]).unlink()
    says = []
    for asked in (parts.parts_open, method):
        with pytest.raises(EngineError) as refused:
            ask(asked, data, done, part=1, take=2, edit=None)
        says.append(refused.value.message)
    assert says[0] == says[1]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(set_to("a1" * 32, "sha256"), id="another result"),
        pytest.param(set_to(KeyError, "sha256"), id="no sha256"),
        pytest.param(set_to("album", "kind"), id="no record of Mimvox"),
    ],
)
def test_no_edit_is_kept_when_another_result_has_the_name(data, done, change):
    rerecord(data, change)
    assert refusal(parts.parts_note, data, done, part=1, edit={"text": "Uno."}) == CHANGED
    assert not data.takes.exists()


@pytest.mark.parametrize("damage", [b"{", b"[" * 200_000], ids=["cut off", "too deep"])
def test_no_edit_is_kept_when_the_record_is_damaged(data, done, damage):
    results.sidecar_path(done["path"]).write_bytes(damage)
    assert refusal(parts.parts_note, data, done, part=1, edit={"text": "Uno."}) == CHANGED


BAD = ("bad_request", None)


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"path": None}, id="no path"),
        pytest.param({"path": "outputs/20261113_141500.wav"}, id="relative path"),
        pytest.param({"sha256": None}, id="no sha256"),
        pytest.param({"part": None}, id="no part"),
        pytest.param({"part": "1"}, id="part as text"),
        pytest.param({"part": True}, id="part as a truth value"),
        pytest.param({"part": 0}, id="part before the first"),
        pytest.param({"part": 4}, id="part after the last"),
        pytest.param({"edit": "Uno."}, id="edit as text"),
        pytest.param({"edit": {}}, id="no text"),
        pytest.param({"edit": {"text": 5}}, id="text as a number"),
        pytest.param({"edit": {"text": ""}}, id="empty text"),
        pytest.param({"edit": {"text": " Uno."}}, id="white space before the text"),
        pytest.param({"edit": {"text": "Uno.\n"}}, id="white space after the text"),
        pytest.param({"edit": {"text": "Uno.", "pieces": "Uno."}}, id="pieces as text"),
        pytest.param({"edit": {"text": "Uno.", "pieces": [{"was": "Uno."}]}}, id="a piece without text"),
        pytest.param({"edit": {"text": "Uno.", "pieces": [{"text": "Uno.", "was": None}]}}, id="nothing written"),
        pytest.param({"edit": {"text": "Uno.", "pieces": [{"text": "Dos."}]}}, id="pieces of another text"),
        pytest.param({"edit": {"text": "Uno\ud800."}}, id="half a character"),
        pytest.param({"edit": {"text": "1", "pieces": [{"text": "\ud800", "was": "1"}]}}, id="half a character said"),
    ],
)
def test_a_note_that_does_not_fit_is_refused(data, done, params):
    asked = {"part": 1, "edit": {"text": "Uno."}, **params}
    assert refusal(parts.parts_note, data, done, **asked) == BAD


def test_a_note_that_says_nothing_of_the_edit_is_refused(data, done):
    assert refusal(parts.parts_note, data, done, part=1) == BAD


def state_of(data, done):
    return data.takes / done["path"].stem / "state.json"


def test_an_edit_is_kept_for_a_result_that_commercial_mode_does_not_open(data, done):
    licensing.load(427193)
    note(data, done, 1, {"text": "Uno."})
    licensing.load(None)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


@pytest.mark.parametrize("change", [set_to(None, "settings"), set_to(5, "segments")], ids=["settings", "segments"])
def test_an_edit_is_kept_for_a_result_whose_record_does_not_let_it_open(data, done, change):
    rerecord(data, change)
    note(data, done, 1, {"text": "Uno."})
    assert state_of(data, done).is_file()


@pytest.mark.parametrize("number", [None, 427193], ids=["personal", "commercial"])
def test_a_note_answers_with_what_the_list_says_of_the_result(data, done, number):
    licensing.load(number)
    answer = note(data, done, 1, {"text": "Uno."})
    listed = test_parts.listed(data)
    assert answer == {"path": str(done["path"]), "sha256": listed["sha256"], "parts": listed["parts"], "takes": 0}


def test_a_note_opens_only_the_record_and_the_state(data, done, opened):
    note(data, done, 1, {"text": "Uno."})
    opened.clear()
    note(data, done, 2, {"text": "Dos."})
    read = {path for path in opened if not str(path).endswith(".tmp")}
    assert read == {results.sidecar_path(done["path"]), state_of(data, done)}


def test_a_note_about_a_file_that_was_changed_waits_for_the_file_to_come_back(data, done):
    """A note does not read the sound; what opens the result does."""
    sound = done["path"].read_bytes()
    done["path"].write_bytes(b"another sound")
    note(data, done, 1, {"text": "Uno."})
    assert refusal(parts.parts_open, data, done) == CHANGED
    done["path"].write_bytes(sound)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


DENIED = PermissionError(errno.EACCES, "Permission denied", "state.json")
BROKEN = OSError(errno.EIO, "Input/output error")


def deny_reading(monkeypatch, denied, error, meanwhile=lambda: None):
    read = Path.read_text

    def refused(path, *args, **kwargs):
        if path == denied:
            meanwhile()
            raise error
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refused)


def test_a_record_that_cannot_be_read_for_a_moment_is_not_said_to_be_gone(data, done, monkeypatch):
    """The app drops a note about a result that is gone, is another one or lost its record, and sends it again after
    another refusal."""
    deny_reading(monkeypatch, results.sidecar_path(done["path"]), DENIED)
    with pytest.raises(PermissionError):
        note(data, done, 1, {"text": "Uno."})


@pytest.mark.parametrize("method", ["parts.note", "parts.delete_take", "parts.open", "parts.save"])
@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (lambda data, _done: data.outputs.rename(data.root / "drive"), ("not_ready", "path.missing")),
        (lambda _data, done: done["path"].unlink(), GONE),
    ],
    ids=["the drive", "the file"],
)
def test_a_result_that_goes_away_before_its_record_is_read_has_not_lost_only_that(
    data, done, monkeypatch, happens, says, method
):
    """After `no_record` the app drops what the user changed and keeps the card."""
    speak(data, text="Four.")  # or the results folder would hold no file, as when its drive is away
    lost = FileNotFoundError(errno.ENOENT, "No such file or directory")
    deny_reading(monkeypatch, results.sidecar_path(done["path"]), lost, lambda: happens(data, done))
    assert told(data, done, None, method) == says


def deny_looking(monkeypatch, denied, error):
    look = os.stat

    def refused(path, *args, **kwargs):
        if path == denied or path == str(denied):
            raise error
        return look(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", refused)


def test_a_result_to_play_whose_folder_is_away_is_not_said_to_be_outside_of_it(data, done):
    data.outputs.rename(data.root / "outputs of before")
    assert told(data, done, None, "outputs.play") == ("not_ready", "path.missing")


@pytest.mark.parametrize("method", ["parts.note", "parts.open", "parts.save"])
@pytest.mark.parametrize(
    ("error", "says"), [(DENIED, ("bad_request", "path.denied")), (BROKEN, ("internal", None))], ids=["held", "broken"]
)
@pytest.mark.parametrize("which", ["folder", "file", "record"])
def test_a_result_that_cannot_be_looked_at_is_not_said_to_be_gone(data, done, monkeypatch, which, error, says, method):
    """The app drops an edit only when its result is gone, is another one now or lost its record, or when the edit does
    not fit."""
    path = {"folder": data.outputs, "file": done["path"], "record": results.sidecar_path(done["path"])}[which]
    deny_looking(monkeypatch, path, error)
    assert told(data, done, {"text": "Uno."}, method) == says


@pytest.mark.parametrize("looks", range(4))
@pytest.mark.parametrize(
    ("error", "says"),
    [
        (DENIED, ("bad_request", "path.denied")),
        (BROKEN, ("internal", None)),
        (FileNotFoundError(errno.ENOENT, "No such file or directory", "outputs"), ("not_ready", "path.missing")),
    ],
    ids=["held", "broken", "away"],
)
def test_a_note_is_not_refused_for_good_when_the_results_folder_goes_away_meanwhile(
    data, done, monkeypatch, looks, error, says
):
    """``looks``: how many times the engine still finds the folder."""
    look, left = os.stat, [None] * looks

    def refused(path, *args, **kwargs):
        if os.fspath(path) == str(data.outputs):
            if not left:
                raise error
            left.pop()
        return look(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", refused)
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "part": 1, "edit": {"text": "Uno."}}
    told_of = talk(data.root, "parts.note", asked)[0].get("error")
    assert told_of is None or (told_of["code"], told_of.get("reason")) == says


@pytest.mark.parametrize("method", ["parts.note", "parts.open", "parts.save"])
@pytest.mark.parametrize("in_its_place", ["nothing", "an empty folder"])
def test_a_result_whose_drive_is_away_is_not_said_to_be_gone(data, done, in_its_place, method):
    data.outputs.rename(data.root / "outputs of before")
    if in_its_place == "an empty folder":
        data.outputs.mkdir()
    assert told(data, done, {"text": "Uno."}, method) == ("not_ready", "path.missing")


@pytest.mark.parametrize("error", [DENIED, BROKEN], ids=["held", "a damaged disk"])
def test_a_state_that_cannot_be_read_for_a_moment_does_not_stop_the_result_from_opening(data, done, monkeypatch, error):
    note(data, done, 1, {"text": "Uno."})
    with monkeypatch.context() as held:
        deny_reading(held, state_of(data, done), error)
        assert kept(data, done) == []
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_a_note_does_not_write_over_a_state_that_cannot_be_read_for_a_moment(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    with monkeypatch.context() as held:
        deny_reading(held, state_of(data, done), DENIED)
        with pytest.raises(PermissionError):
            note(data, done, 2, {"text": "Dos."})
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def told(data, done, edit, method="parts.note"):
    """What the app gets for a request that is refused, by which it sends a note again or drops it."""
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "part": 1, "edit": edit}
    error = talk(data.root, method, asked)[0]["error"]
    return error["code"], error.get("reason")


def test_a_note_that_does_not_fit_on_the_disk_is_told_and_leaves_the_state_as_it_was(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "part": 1, "edit": {"text": "Dos."}}
    with monkeypatch.context() as full:
        disk_fills(full, "state.json")
        answer, _ = talk(data.root, "parts.note", asked)
    assert (answer["error"]["code"], answer["error"]["message"]) == ("internal", t("path.disk_full"))
    assert [file.name for file in state_of(data, done).parent.iterdir()] == ["state.json"]
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


@pytest.fixture
def temporary(data, done, monkeypatch):
    """The temporary file of every note about `done` from now on, with no chance in its name. One note was stored."""
    monkeypatch.setattr(secrets, "token_hex", lambda _bytes: "0")
    moved, move = [], os.replace
    with monkeypatch.context() as watched:
        watched.setattr(os, "replace", lambda old, new, **asked: moved.append(old) or move(old, new, **asked))
        note(data, done, 1, {"text": "Uno."})
    return Path(moved[0])


@pytest.mark.parametrize(
    "put", [pytest.param(Path.symlink_to, marks=posix), Path.hardlink_to], ids=["link", "hard link"]
)
def test_a_note_writes_into_no_file_that_is_there_already(data, done, tmp_path, temporary, put):
    theirs = tmp_path / "theirs.txt"
    theirs.write_text("theirs", encoding="utf-8")
    put(temporary, theirs)
    with pytest.raises(FileExistsError):
        note(data, done, 1, {"text": "Dos."})
    assert (theirs.read_text(encoding="utf-8"), temporary.exists()) == ("theirs", True)


def test_a_state_is_on_the_disk_before_it_takes_the_place_of_the_old_one(data, done, monkeypatch):
    synced, replaced, fsync, move = [], [], os.fsync, os.replace

    def sync(fd):
        fsync(fd)
        synced.append(os.fstat(fd).st_size)

    def replace(old, new, **asked):
        replaced.append((list(synced), Path(old).stat().st_size))
        move(old, new, **asked)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "replace", replace)
    note(data, done, 1, {"text": "Dos."})
    ((before, size),) = replaced
    assert before == [size]


def cut_off(*_args, **_kwargs):
    """The run ends here, with no time to tidy up."""
    raise SystemExit


def cut_off_note(data, done, monkeypatch):
    """Leaves the temporary file of its state."""
    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", cut_off)
        with pytest.raises(SystemExit):
            note(data, done, 1, {"text": "Dos."})


def test_a_record_is_written_beside_the_temporary_file_of_a_run_that_was_cut_off(data, monkeypatch):
    path, fields = data.outputs / "20261113_141500.wav", {"kind": "speak", "text": "Hello."}
    speaking.sound(path, 0.1)
    with monkeypatch.context() as patched:
        patched.setattr(os, "rename", cut_off)
        with pytest.raises(SystemExit):
            results.record({"path": path}, fields)
    results.record({"path": path}, fields)
    assert results.read_sidecar(results.sidecar_path(path))["text"] == "Hello."


def linked(path, target):
    """What was at `path` is at `target` now, behind a link; a folder on Windows behind a junction."""
    path.rename(target)
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target)


def pipe(path, aside=None):
    if aside:
        path.rename(aside)
    os.mkfifo(path)


@pytest.fixture
def pipes():
    """Those that a test puts somewhere. A reader that waits for one gets its end after 10 s, and the test fails."""
    made, waited = [], threading.Event()

    def end():
        for path in made:
            with contextlib.suppress(OSError):  # no reader waits for this one
                os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
                waited.set()

    timer = threading.Timer(10, end)
    timer.start()
    yield made
    timer.cancel()
    assert not waited.is_set()


@pytest.fixture(
    params=[
        pytest.param((".", linked), id="folder: a link"),
        pytest.param(("state.json", linked), id="state: a link", marks=posix),
        pytest.param((".", pipe), id="folder: a pipe", marks=posix),
        pytest.param(("state.json", pipe), id="state: a pipe", marks=posix),
    ]
)
def replaced(data, done, tmp_path, pipes, request):
    """Something else has the place of what is kept for `done`; the state itself is at the path that this gives."""
    name, put = request.param
    note(data, done, 1, {"text": "Uno."})
    put(state_of(data, done).parent / name, tmp_path / "aside")
    pipes.append(state_of(data, done).parent / name)
    if name == ".":
        return tmp_path / "aside" / "state.json"
    return tmp_path / "aside"


@pytest.mark.parametrize("edit", [{"text": "Dos."}, None], ids=["an edit", "an edit taken back"])
def test_a_note_changes_nothing_that_has_the_place_of_what_is_kept(data, done, replaced, edit):
    before = replaced.read_bytes()
    assert told(data, done, edit) == ("bad_request", "path.denied")
    assert replaced.read_bytes() == before


@posix
def test_a_note_does_not_wait_for_a_pipe_that_has_the_place_of_the_record(data, done, tmp_path, pipes):
    side = results.sidecar_path(done["path"])
    pipe(side, tmp_path / "aside")
    pipes.append(side)
    assert told(data, done, {"text": "Uno."}) == ("bad_request", "path.denied")


def test_a_note_writes_nothing_into_a_folder_behind_a_link(data, done, tmp_path):
    folder, elsewhere = state_of(data, done).parent, tmp_path / "elsewhere"
    folder.mkdir(parents=True)
    linked(folder, elsewhere)
    assert told(data, done, {"text": "Uno."}) == ("bad_request", "path.denied")
    assert list(elsewhere.iterdir()) == []


def test_edits_are_kept_when_the_folder_of_all_results_is_a_link_to_another_drive(data, done, tmp_path):
    data.takes.mkdir()
    linked(data.takes, tmp_path / "drive")
    note(data, done, 1, {"text": "Uno."})
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


@pytest.mark.parametrize("edit", [{"text": "Dos."}, None], ids=["an edit", "an edit taken back"])
def test_a_note_is_not_said_to_be_stored_while_that_drive_is_away(data, done, tmp_path, edit):
    note(data, done, 1, {"text": "Uno."})
    linked(data.takes, tmp_path / "drive")
    (tmp_path / "drive").rename(tmp_path / "drive of before")
    assert told(data, done, edit) == ("internal", None)


@pytest.mark.usefixtures("replaced")
def test_a_result_opens_without_edits_when_another_thing_has_the_place_of_what_is_kept(data, done):
    assert kept(data, done) == []


@pytest.fixture
def alias(data, done):
    """The `tts.done` of a file that is a link to that of `done`, with a record of its own."""
    path = data.outputs / "Another name.wav"
    path.symlink_to(done["path"])
    shutil.copy2(results.sidecar_path(done["path"]), results.sidecar_path(path))
    return {**done, "path": path}


@posix
def test_the_list_says_that_a_file_that_is_a_link_does_not_open(data, done, alias):
    entries = {entry["path"]: entry["parts"] for entry in results.list_results(data)["results"]}
    assert entries == {done["path"]: "ok", alias["path"]: "no_record"}


@posix
@pytest.mark.parametrize("method", ["parts.open", "parts.note", "parts.make", "parts.delete_take", "parts.save"])
def test_every_request_refuses_a_file_that_is_a_link(data, alias, method):
    assert told(data, alias, {"text": "Dos."}, method) == ("bad_request", "no_record")


@posix
@pytest.mark.parametrize("method", ["parts.open", "parts.note", "parts.make", "parts.delete_take", "parts.save"])
def test_no_request_waits_for_a_pipe_that_has_the_place_of_the_file(data, done, tmp_path, pipes, method):
    pipe(done["path"], tmp_path / "aside")
    pipes.append(done["path"])
    assert told(data, done, {"text": "Dos."}, method) == ("bad_request", "no_record")


def state_with(sha256, **parts):
    return json.dumps({"sha256": sha256, "parts": parts}).encode()


WHOLE = {"edit": {"text": "Uno."}}
DAMAGED = [
    pytest.param(lambda _: b"", id="empty"),
    pytest.param(lambda sha256: state_with(sha256, **{"1": WHOLE})[:-5], id="cut off"),
    pytest.param(lambda _: b"\xff\xfe", id="not UTF-8"),
    pytest.param(lambda _: b"[" * 200_000, id="too deep"),
    pytest.param(lambda _: b"[]", id="a list"),
    pytest.param(lambda _: json.dumps({"parts": {"1": WHOLE}}).encode(), id="no sha256"),
    pytest.param(lambda sha256: state_with(sha256[:20], **{"1": WHOLE}), id="sha256: cut off"),
    pytest.param(lambda sha256: json.dumps({"sha256": sha256}).encode(), id="no parts"),
    pytest.param(lambda sha256: json.dumps({"sha256": sha256, "parts": [WHOLE]}).encode(), id="parts: a list"),
]


@pytest.fixture
def damaged(data, done, request):
    state = state_of(data, done)
    state.parent.mkdir(parents=True)
    state.write_bytes(request.param(done["sha256"]))


@pytest.mark.parametrize("damaged", DAMAGED, indirect=True)
@pytest.mark.usefixtures("damaged")
def test_a_result_whose_state_is_damaged_opens_without_edits(data, done):
    assert kept(data, done) == []


@pytest.mark.parametrize("damaged", DAMAGED, indirect=True)
@pytest.mark.usefixtures("damaged")
def test_a_damaged_state_is_not_taken_for_that_of_an_older_result(data, done):
    """Whose it is cannot be told, so it is not deleted."""
    kept(data, done)
    assert state_of(data, done).exists()


@pytest.mark.parametrize("damaged", DAMAGED, indirect=True)
@pytest.mark.usefixtures("damaged")
def test_a_note_takes_the_place_of_a_damaged_state(data, done):
    note(data, done, 2, {"text": "Dos."})
    assert kept(data, done) == [{"part": 2, "edit": {"text": "Dos."}}]


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param(5, id="a part as a number"),
        pytest.param({}, id="no edit"),
        pytest.param({"edit": "Dos."}, id="edit as text"),
        pytest.param({"edit": {"text": 5}}, id="text as a number"),
        pytest.param({"edit": {"text": "Dos.", "pieces": [{"text": 5}]}}, id="a piece that is no text"),
    ],
)
def test_the_edits_beside_a_damaged_one_stay(data, done, broken):
    note(data, done, 1, {"text": "Uno."})
    state_of(data, done).write_bytes(state_with(done["sha256"], **{"1": WHOLE, "2": broken, "9": WHOLE}))
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param({"2": {"edit": {"text": "Dos\ud800."}}}, id="text"),
        pytest.param({"2": {"edit": {"text": "2", "pieces": [{"text": "\ud800", "was": "2"}]}}}, id="a piece"),
        pytest.param({"\ud800": WHOLE}, id="number of the part"),
    ],
)
def test_half_a_character_in_the_state_keeps_no_other_edit_from_being_stored(data, done, broken):
    note(data, done, 1, {"text": "Uno."})
    state_of(data, done).write_bytes(state_with(done["sha256"], **{"1": WHOLE}, **broken))
    note(data, done, 3, {"text": "Tres."})
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}, {"part": 3, "edit": {"text": "Tres."}}]


def another_of_its_name(data, done):
    """A result that has the name of `done` once that one is gone, and its `tts.done`."""
    record, other = speak(data, text="Four.\nFive.\nSix.\nSeven.")
    for path, name in ((other["path"], done["path"]), *[map(results.sidecar_path, (other["path"], done["path"]))]):
        path.replace(name)
    rerecord(data, set_to(str(done["path"]), "path"))
    return {"path": done["path"], "sha256": record["sha256"]}


def test_a_result_does_not_get_the_edits_of_an_older_one_of_its_name(data, done):
    note(data, done, 1, {"text": "Uno."})
    other = another_of_its_name(data, done)
    assert kept(data, other) == []


def test_what_was_kept_for_an_older_result_of_the_name_is_deleted_when_the_newer_one_opens(data, done):
    note(data, done, 1, {"text": "Uno."})
    ask(parts.parts_open, data, another_of_its_name(data, done))
    assert list(data.takes.iterdir()) == []


def test_a_note_about_a_newer_result_of_the_name_leaves_nothing_of_the_older_one(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    cut_off_note(data, done, monkeypatch)
    other = another_of_its_name(data, done)
    note(data, other, 2, {"text": "Cinco."})
    assert (kept(data, other), [file.name for file in state_of(data, other).parent.iterdir()]) == (
        [{"part": 2, "edit": {"text": "Cinco."}}],
        ["state.json"],
    )


def test_what_is_kept_stays_when_an_older_result_of_the_name_is_asked_for(data, done):
    """Results whose names differ only in the format share one record, so it says whose the edits are."""
    other = another_of_its_name(data, done)
    note(data, other, 1, {"text": "Cuatro."})
    assert refusal(parts.parts_open, data, done) == CHANGED
    assert kept(data, other) == [{"part": 1, "edit": {"text": "Cuatro."}}]


def renamed(done, stem):
    """The user gave the file and the record of a result another name."""
    path = done["path"].with_name(f"{stem}.wav")
    for old, new in ((done["path"], path), *[map(results.sidecar_path, (done["path"], path))]):
        old.rename(new)
    return {**done, "path": path}


@pytest.mark.parametrize("stem", ["Voice.", "Voice ", "20261113_150102.", "Chapter 1"])
def test_a_result_that_the_user_renamed_has_a_folder_that_windows_does_not_take_for_another_one(data, done, stem):
    """It drops a last dot and a last space, and knows no folder `aux`."""
    done = renamed(done, stem)
    note(data, done, 1, {"text": "Uno."})
    assert [folder.name for folder in data.takes.iterdir()] == [f"{stem}.takes"]
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


class Lock:
    """As `threading.Lock`; calls `waits` before a thread has to wait for it."""

    def __init__(self, waits):
        self.lock, self.waits = threading.Lock(), waits

    def __enter__(self):
        if not self.lock.acquire(blocking=False):
            self.waits()
            self.lock.acquire()

    def __exit__(self, *_):
        self.lock.release()


class Second:
    """A request that comes in the middle of another one, in a thread of its own."""

    def __init__(self):
        self.stopped, self.answer = threading.Event(), None

    def comes(self, ask):
        """Returns once `ask` has ended or has to wait for a lock, so that no clock decides what it gets done."""

        def run():
            try:
                self.answer = ask()
            except EngineError as refused:
                self.answer = refused.reason
            finally:
                self.stopped.set()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        assert self.stopped.wait(60)

    def end(self):
        self.thread.join(60)
        return self.answer


@pytest.fixture
def second(monkeypatch):
    second = Second()
    monkeypatch.setattr(parts, "threading", SimpleNamespace(Lock=lambda: Lock(second.stopped.set)))
    return second


@pytest.fixture
def alone(done, tmp_path):
    """`done` by a name that no other test has, as the locks of the engine stay."""
    return renamed(done, tmp_path.name)


def before(monkeypatch, call, path, act):
    """`act` happens before the next `os.replace`, `os.rename` or `os.unlink` that changes `path`."""
    real = getattr(os, call)

    def held(*args, **kwargs):
        if Path(args[-1]) == path:
            monkeypatch.setattr(os, call, real)
            act()
        return real(*args, **kwargs)

    monkeypatch.setattr(os, call, held)


def test_two_notes_at_once_are_both_kept(data, alone, monkeypatch, second):
    state = data.takes / f"{alone['path'].stem}.takes" / "state.json"
    before(monkeypatch, "replace", state, lambda: second.comes(lambda: note(data, alone, 2, {"text": "Dos."})))
    assert note(data, alone, 1, {"text": "Uno."}) == second.end()
    assert [part["part"] for part in kept(data, alone)] == [1, 2]


def test_a_result_that_takes_the_name_while_the_older_one_opens_keeps_its_edits(data, alone, monkeypatch, second):
    newer = []

    def takes_the_name():
        newer.append(another_of_its_name(data, alone))
        second.comes(lambda: note(data, newer[0], 1, {"text": "Cuatro."}))

    with monkeypatch.context() as patched:
        test_parts.when_hashed(patched, alone["path"], takes_the_name)
        older = ask(parts.parts_open, data, alone)
    assert (older["sha256"], second.end()["sha256"]) == (alone["sha256"], newer[0]["sha256"])
    assert kept(data, newer[0]) == [{"part": 1, "edit": {"text": "Cuatro."}}]


def delete(data, path):
    return media.outputs_delete(speaking.Ctx(data.root), {"path": str(path)})


@pytest.mark.parametrize("name", [None, "Voice."], ids=["as it was made", "renamed"])
def test_what_is_kept_for_a_result_is_deleted_with_it(data, done, name):
    if name:
        done = renamed(done, name)
    note(data, done, 1, {"text": "Uno."})
    delete(data, done["path"])
    assert list(data.takes.iterdir()) == []


def files(folder):
    return sorted(path.name for path in folder.iterdir())


@pytest.fixture
def stories(data, done):
    """A result `Story` and one that has the name of its record, with one more ending."""
    return [renamed(done, "Story"), renamed(speak(data, text="Four.")[1], "Story.result")]


@pytest.mark.parametrize(
    ("deleted", "left"),
    [
        pytest.param("Story.wav", ["Story.result.result.json", "Story.result.wav"], id="the first"),
        pytest.param("Story.result.wav", ["Story.result.json", "Story.wav"], id="the second"),
        pytest.param("Story.result.json", ["Story.result.result.json", "Story.result.wav"], id="the first by record"),
        pytest.param("Story.result.JSON", ["Story.result.result.json", "Story.result.wav"], id="in another case"),
    ],
)
@pytest.mark.usefixtures("stories")
def test_a_result_is_deleted_without_the_files_of_another_one_whose_name_begins_as_its_own(data, deleted, left):
    delete(data, data.outputs / deleted)
    assert files(data.outputs) == left


def ignores_case(folder):
    return (folder.parent / folder.name.swapcase()).exists()


@pytest.fixture
def any_case(data, monkeypatch):
    """`outputs/` finds a file in any case of its name, as on Windows and macOS. A system that does so is taken as it
    is, elsewhere `takes/` does not, as when a link leads to another drive."""
    if ignores_case(data.root):
        return

    def patch(call):
        real = getattr(os, call)

        def found(path, *args, **kwargs):
            if not isinstance(path, int) and Path(path).parent == data.outputs:
                names = {name.casefold(): name for name in files(data.outputs)}
                path = data.outputs / names.get(Path(path).name.casefold(), Path(path).name)
            return real(path, *args, **kwargs)

        monkeypatch.setattr(os, call, found)

    for call in ("stat", "lstat", "unlink"):
        patch(call)


@pytest.fixture
def voice(done):
    """A result `Voice.wav` with an export of it beside it."""
    result = renamed(done, "Voice")
    result["path"].with_suffix(".mp3").touch()
    return result


in_another_case = pytest.mark.parametrize(
    "asked", ["voice.wav", "Voice.WAV", "VOICE.MP3", "voice.result.json", "Voice.Result.JSON"]
)


@in_another_case
@pytest.mark.usefixtures("voice", "any_case")
def test_every_file_of_a_result_is_deleted_by_another_case_of_its_name(data, asked):
    delete(data, data.outputs / asked)
    assert files(data.outputs) == []


@in_another_case
@pytest.mark.usefixtures("any_case")
def test_what_is_kept_for_a_result_is_deleted_by_another_case_of_its_name(data, voice, asked):
    note(data, voice, 1, {"text": "Uno."})
    delete(data, data.outputs / asked)
    assert files(data.takes) == []


@pytest.mark.parametrize("linked", [False, True], ids=["two files", "one file by two names"])
def test_a_result_stays_when_another_case_of_its_name_is_deleted_where_that_is_another_result(data, done, linked):
    if ignores_case(data.root):
        pytest.skip("this system takes both names for one")
    voice = renamed(done, "Voice")["path"]
    other = voice.with_name("voice.wav")
    if linked:
        other.hardlink_to(voice)
    else:
        other.touch()
    delete(data, other)
    assert files(data.outputs) == ["Voice.result.json", "Voice.wav"]


def test_what_is_kept_for_a_result_stays_when_one_with_the_name_of_its_record_is_deleted(data, stories):
    first, second = stories
    note(data, first, 1, {"text": "Uno."})
    delete(data, second["path"])
    start(data)
    assert kept(data, first) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_only_what_is_kept_for_the_result_itself_goes_when_it_is_deleted_by_its_record(data, stories):
    first, second = stories
    note(data, first, 1, {"text": "Uno."})
    note(data, second, 1, {"text": "Dos."})
    delete(data, results.sidecar_path(first["path"]))
    assert files(data.takes) == ["Story.result.takes"]


@posix
def test_the_file_that_a_link_beside_a_result_leads_to_stays(data, done):
    other = speak(data, text="Four.")[1]["path"]
    done["path"].with_suffix(".mp3").symlink_to(other)
    delete(data, done["path"])
    assert files(data.outputs) == sorted([other.name, results.sidecar_path(other).name])


def test_what_is_kept_for_a_result_stays_when_a_file_of_its_name_in_a_folder_is_deleted(data, done):
    """As a chapter of a book."""
    note(data, done, 1, {"text": "Uno."})
    chapter = data.outputs / "books" / "A Book" / done["path"].name
    chapter.parent.mkdir(parents=True)
    chapter.touch()
    delete(data, chapter)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_what_is_kept_for_a_result_stays_when_its_file_cannot_be_deleted(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})

    def held(_path, **_kwargs):
        raise DENIED

    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", held)
        assert refusal(media.outputs_delete, data, done) == ("internal", None)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def deny_deleting(monkeypatch, *denied, error=DENIED, meanwhile=lambda: None):
    delete = Path.unlink

    def held(path, **kwargs):
        if path in denied:
            meanwhile()
            raise error
        delete(path, **kwargs)

    monkeypatch.setattr(Path, "unlink", held)


def test_what_is_kept_for_a_result_goes_with_its_file_when_its_record_cannot_be_deleted(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    deny_deleting(monkeypatch, results.sidecar_path(done["path"]))
    assert refusal(media.outputs_delete, data, done) == ("internal", None)
    assert files(data.takes) == []


def test_what_is_kept_for_the_only_result_goes_with_it_when_its_playback_wav_cannot_be_deleted(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    assert refusal(media.outputs_delete, data, done, path_play=held_playback(data, monkeypatch)) == ("internal", None)
    assert (files(data.outputs), files(data.takes)) == ([], [])


@pytest.mark.usefixtures("any_case")
def test_what_is_kept_for_a_result_goes_when_an_error_stops_its_deletion_by_another_case_of_its_name(
    data, voice, monkeypatch
):
    note(data, voice, 1, {"text": "Uno."})
    asked = {"path": str(data.outputs / "voice.wav"), "path_play": held_playback(data, monkeypatch)}
    with pytest.raises(EngineError):
        media.outputs_delete(speaking.Ctx(data.root), asked)
    assert files(data.takes) == []


def test_what_is_kept_for_a_result_whose_files_were_removed_elsewhere_goes_when_it_is_deleted(data, done):
    note(data, done, 1, {"text": "Uno."})
    speak(data, text="Four.")
    for path in both(done):
        path.unlink()
    delete(data, done["path"])
    assert files(data.takes) == []


def held_playback(data, monkeypatch):
    play = data.tmp / media.PLAY_DIR / "20261230_101010.wav"
    play.parent.mkdir()
    play.touch()
    deny_deleting(monkeypatch, play)
    return str(play)


@pytest.mark.parametrize("held", [False, True], ids=["answered", "refused"])
def test_what_is_kept_for_a_result_stays_when_it_is_deleted_while_its_drive_is_away(data, done, monkeypatch, held):
    note(data, done, 1, {"text": "Uno."})
    drive = data.outputs.rename(data.root / "drive")
    data.outputs.mkdir()
    also = {"path_play": held_playback(data, monkeypatch)} if held else {}
    with contextlib.suppress(EngineError):
        media.outputs_delete(speaking.Ctx(data.root), {"path": str(done["path"]), **also})
    data.outputs.rmdir()
    drive.rename(data.outputs)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_what_is_kept_for_a_result_stays_when_only_an_export_beside_it_could_be_deleted(data, voice, monkeypatch):
    note(data, voice, 1, {"text": "Uno."})
    with monkeypatch.context() as patched:
        deny_deleting(patched, *both(voice))
        delete_in_vain(data, voice["path"].with_suffix(".mp3"))
    assert files(data.outputs) == ["Voice.result.json", "Voice.wav"]
    assert kept(data, voice) == [{"part": 1, "edit": {"text": "Uno."}}]


def both(done):
    """The sound and the record of a result, of which either can be deleted first after a file beside them."""
    return done["path"], results.sidecar_path(done["path"])


def delete_in_vain(data, path):
    with pytest.raises(EngineError):
        delete(data, path)


away = pytest.mark.parametrize("in_its_place", ["nothing", "an empty folder"])


@pytest.fixture
def drive_goes_away(data, monkeypatch, in_its_place):
    """At the deletion of the first of some files, and it comes back after the test has deleted."""

    @contextlib.contextmanager
    def at(*paths):
        drive = data.root / "drive"

        def goes():
            data.outputs.rename(drive)
            if in_its_place == "an empty folder":
                data.outputs.mkdir()

        with monkeypatch.context() as patched:
            deny_deleting(patched, *paths, error=BROKEN, meanwhile=goes)
            yield
        if data.outputs.exists():
            data.outputs.rmdir()
        drive.rename(data.outputs)

    return at


@away
@pytest.mark.parametrize("asked", ["Voice.wav", "Voice.mp3"], ids=["at once", "after an export"])
def test_what_is_kept_for_a_result_stays_when_its_drive_goes_away_before_its_sound_is_deleted(
    data, voice, drive_goes_away, asked
):
    note(data, voice, 1, {"text": "Uno."})
    with drive_goes_away(*both(voice)):
        delete_in_vain(data, data.outputs / asked)
    assert kept(data, voice) == [{"part": 1, "edit": {"text": "Uno."}}]


@away
def test_what_is_kept_for_a_result_goes_when_its_drive_goes_away_after_its_sound_was_deleted(
    data, done, drive_goes_away
):
    note(data, done, 1, {"text": "Uno."})
    with drive_goes_away(results.sidecar_path(done["path"])):
        delete_in_vain(data, done["path"])
    assert files(data.takes) == []


def told_of_deleting(data, **asked):
    """The paths in each event of a deletion, also of one that is refused."""
    ctx = speaking.Ctx(data.root)
    with contextlib.suppress(EngineError):
        media.outputs_delete(ctx, {what: str(path) for what, path in asked.items()})
    assert {event for event, _ in ctx.events} <= {"outputs.deleted"}
    return [said["paths"] for _, said in ctx.events]


def test_a_deletion_tells_the_path_that_the_list_gives(data, done):
    (listed,) = results.list_results(data)["results"]
    assert told_of_deleting(data, path=done["path"]) == [[listed["path"]]]


def test_a_deletion_by_the_record_tells_the_path_of_the_result(data, done):
    assert told_of_deleting(data, path=results.sidecar_path(done["path"])) == [[done["path"]]]


@in_another_case
@pytest.mark.usefixtures("voice", "any_case")
def test_a_deletion_by_another_case_of_the_name_tells_the_names_that_the_folder_has(data, asked):
    (told,) = told_of_deleting(data, path=data.outputs / asked)
    assert sorted(path.name for path in told) == ["Voice.mp3", "Voice.wav"]


def test_a_deletion_tells_nothing_of_the_playback_wav(data, done):
    play = data.tmp / media.PLAY_DIR / f"{done['path'].stem}.wav"
    play.parent.mkdir()
    play.touch()
    assert (told_of_deleting(data, path=done["path"], path_play=play), play.exists()) == ([[done["path"]]], False)


def test_a_deletion_tells_the_sound_and_the_video_of_one_result(data):
    sound, video = (data.outputs / f"edit_20261230_101010.{ending}" for ending in ("wav", "mp4"))
    for path in (sound, video):
        path.touch()
    results.record({"path": sound}, {"kind": "redub", "video_path": str(video)})
    assert told_of_deleting(data, path=video) == [[video, sound]]


@pytest.mark.parametrize("name", ["20261230_101010.wav", "books/A Book/01 Chapter 1.wav"], ids=["gone", "a chapter"])
def test_a_deletion_that_takes_no_result_with_it_tells_nothing(data, name):
    path = data.outputs / name
    if "books" in name:
        path.parent.mkdir(parents=True)
        path.touch()
    assert told_of_deleting(data, path=path) == []


def test_a_deletion_that_an_error_stops_tells_what_went_before(data, done, monkeypatch):
    deny_deleting(monkeypatch, results.sidecar_path(done["path"]))
    assert told_of_deleting(data, path=done["path"]) == [[done["path"]]]


def test_a_deletion_that_an_error_stops_at_once_tells_nothing(data, done, monkeypatch):
    deny_deleting(monkeypatch, done["path"])
    assert told_of_deleting(data, path=done["path"]) == []


def test_a_deletion_that_comes_with_a_note_leaves_nothing(data, alone, monkeypatch, second):
    state = data.takes / f"{alone['path'].stem}.takes" / "state.json"
    before(monkeypatch, "replace", state, lambda: second.comes(lambda: delete(data, alone["path"])))
    assert note(data, alone, 1, {"text": "Uno."})["sha256"] == alone["sha256"]
    assert second.end() == {"deleted": [alone["path"], results.sidecar_path(alone["path"])]}
    assert (files(data.outputs), files(data.takes)) == ([], [])


def test_a_note_that_comes_with_the_deletion_of_its_result_is_told_that_it_is_gone(data, alone, monkeypatch, second):
    speak(data, text="Four.")
    before(monkeypatch, "unlink", alone["path"], lambda: second.comes(lambda: note(data, alone, 1, {"text": "Uno."})))
    delete(data, alone["path"])
    assert (second.end(), data.takes.exists()) == ("result_gone", False)


def test_a_file_that_a_result_gets_while_its_deletion_waits_goes_with_it(data, alone, monkeypatch, second):
    state = data.takes / f"{alone['path'].stem}.takes" / "state.json"

    def deleted_meanwhile():
        second.comes(lambda: delete(data, alone["path"]))
        alone["path"].with_suffix(".mp3").touch()

    before(monkeypatch, "replace", state, deleted_meanwhile)
    note(data, alone, 1, {"text": "Uno."})
    second.end()
    assert files(data.outputs) == []


def test_a_result_is_deleted_when_what_is_kept_for_it_cannot_be(data, done, monkeypatch):
    """The next start of the engine tries again."""
    note(data, done, 1, {"text": "Uno."})

    def held(_path, *_args, **_kwargs):
        raise DENIED

    monkeypatch.setattr(os, "rmdir", held)
    assert delete(data, done["path"])["deleted"] == [done["path"], results.sidecar_path(done["path"])]


def start(data):
    """What the engine does with `takes/` when it starts."""
    parts.sweep(data)


@pytest.mark.parametrize("name", [None, "Voice."], ids=["as it was made", "renamed"])
@pytest.mark.parametrize("lost", [["file", "record"], ["file"], ["record"]], ids="+".join)
def test_what_is_kept_for_a_result_that_was_deleted_elsewhere_goes_at_the_next_start(data, done, lost, name):
    if name:
        done = renamed(done, name)
    note(data, done, 1, {"text": "Uno."})
    speak(data, text="Four.")
    for what in lost:
        (done["path"] if what == "file" else results.sidecar_path(done["path"])).unlink()
    start(data)
    assert list(data.takes.iterdir()) == []


@pytest.mark.parametrize("name", [None, "Voice."], ids=["as it was made", "renamed"])
def test_what_is_kept_for_a_result_stays_at_the_next_start(data, done, name):
    if name:
        done = renamed(done, name)
    note(data, done, 1, {"text": "Uno."})
    start(data)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_nothing_is_deleted_at_the_start_when_the_results_folder_cannot_be_listed(data, done, monkeypatch):
    note(data, done, 1, {"text": "Uno."})
    listed = Path.iterdir

    def denied(path):
        if path == data.outputs:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return listed(path)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "iterdir", denied)
        start(data)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def own_temporary(ending):
    return lambda path: path.with_name(f"20261231_101010{ending}").touch()


@pytest.mark.parametrize(
    "put",
    [
        pytest.param(lambda _path: None, id="nothing"),
        pytest.param(Path.mkdir, id="a folder"),
        pytest.param(lambda path: path.symlink_to("gone.wav"), id="a link to nothing", marks=posix),
        pytest.param(lambda path: path.symlink_to(__file__), id="a link to a file", marks=posix),
        pytest.param(pipe, id="a pipe", marks=posix),
        pytest.param(own_temporary(".wav.part-0123456789abcdef.wav"), id="a sound without its name"),
        pytest.param(own_temporary(".result.json.01234567.tmp"), id="a record without its name"),
    ],
)
def test_nothing_is_deleted_at_the_start_while_the_results_folder_holds_no_file(data, done, put):
    """The drive of the folder can be away, and an earlier start has then made an empty one in its place."""
    note(data, done, 1, {"text": "Uno."})
    away = data.outputs.rename(data.root / "outputs of before")
    data.outputs.mkdir()
    put(data.outputs / "Chapter 1")
    start(data)
    data.outputs.rename(data.root / "outputs of meanwhile")
    away.rename(data.outputs)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


@pytest.mark.parametrize("unreadable", ["file", "record"])
def test_a_result_that_cannot_be_read_for_a_moment_keeps_its_edits_at_the_start(data, done, monkeypatch, unreadable):
    note(data, done, 1, {"text": "Uno."})
    held = done["path"] if unreadable == "file" else results.sidecar_path(done["path"])
    with monkeypatch.context() as patched:
        deny_looking(patched, held, DENIED)
        deny_reading(patched, held, DENIED)
        start(data)
    assert kept(data, done) == [{"part": 1, "edit": {"text": "Uno."}}]


def test_a_start_deletes_nothing_that_the_engine_did_not_put_into_the_folder(data, done):
    note(data, done, 1, {"text": "Uno."})
    speak(data, text="Four.")
    theirs = [
        data.takes / name
        for name in ("20260102_030405/song.wav", "My recordings/state.json", "Studio.takes/song.wav", "readme.txt")
    ]
    for path in theirs:
        path.parent.mkdir(exist_ok=True)
        path.touch()
    deleted_elsewhere(data, done)
    assert sorted(path for path in data.takes.rglob("*") if path.is_file()) == sorted(theirs)


def stale(data, done):
    ask(parts.parts_open, data, another_of_its_name(data, done))


def deleted_elsewhere(data, done):
    done["path"].unlink()
    start(data)


def deleted_here(data, done):
    delete(data, done["path"])


def taken_back(data, done):
    note(data, done, 1, None)


ENDS = [stale, deleted_elsewhere, deleted_here, taken_back]


@pytest.mark.parametrize("end", ENDS)
def test_what_someone_else_put_into_the_folder_of_a_result_stays(data, done, end):
    note(data, done, 1, {"text": "Uno."})
    folder = state_of(data, done).parent
    theirs = [folder / "Studio" / "state.json", folder / "song.wav", folder / "state.json.bak"]
    for path in theirs:
        path.parent.mkdir(exist_ok=True)
        path.touch()
    end(data, done)
    assert sorted(path for path in data.takes.rglob("*") if path.is_file()) == sorted(theirs)


@pytest.mark.parametrize("end", ENDS)
def test_the_temporary_file_of_a_run_that_was_cut_off_goes_with_what_is_kept(data, done, monkeypatch, end):
    note(data, done, 1, {"text": "Uno."})
    cut_off_note(data, done, monkeypatch)
    end(data, done)
    assert list(data.takes.iterdir()) == []


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("", id="the folder"),
        pytest.param("state.json", id="the state", marks=posix),
        pytest.param("song.wav", id="another file", marks=posix),
    ],
)
@pytest.mark.parametrize("act", [stale, deleted_elsewhere, deleted_here])
def test_nothing_is_deleted_through_a_link(data, done, tmp_path, act, name):
    note(data, done, 1, {"text": "Uno."})
    folder, elsewhere = state_of(data, done).parent, tmp_path / "elsewhere"
    (folder / "song.wav").touch()
    linked(folder / name, elsewhere)
    before = sorted(elsewhere.glob("*"))
    act(data, done)
    assert (folder / name).readlink()
    assert (sorted(elsewhere.glob("*")), elsewhere.exists()) == (before, True)


def test_a_new_case_of_the_name_alone_does_not_make_a_result_gone(data, done):
    """Windows and macOS take both names for one."""
    note(data, renamed(done, "Voice"), 1, {"text": "Uno."})
    (data.outputs / "Voice.wav").rename(data.outputs / "voice.WAV")
    results.sidecar_path(data.outputs / "Voice.wav").rename(results.sidecar_path(data.outputs / "voice.wav"))
    start(data)
    assert [folder.name for folder in data.takes.iterdir()] == ["Voice.takes"]


def run_engine(data):
    """A whole start and end of the engine."""
    toml = data.root / "runtime.toml"
    toml.write_text("[device]\nbackend = 'cpu'\n", encoding="utf-8")
    engine = subprocess.run(
        [sys.executable, "-c", SERVE, str(toml), str(data.root)],
        input=b'{"id": 1, "method": "shutdown", "params": {}}\n',
        env=dict(os.environ, PYTHONPATH=str(Path(parts.__file__).parents[1])),
        capture_output=True,
        check=False,
        timeout=120,
    )
    assert b'"ready"' in engine.stdout, engine.stderr.decode(errors="replace")


def test_the_engine_looks_for_results_that_are_gone_when_it_starts(data, done):
    note(data, done, 1, {"text": "Uno."})
    done["path"].unlink()
    run_engine(data)
    assert list(data.takes.iterdir()) == []


def test_an_engine_that_starts_without_a_results_folder_deletes_nothing(data, done):
    """It makes an empty one, which does not say that every result was deleted."""
    note(data, done, 1, {"text": "Uno."})
    data.outputs.rename(data.root / "outputs of before")
    run_engine(data)
    assert state_of(data, done).is_file()
