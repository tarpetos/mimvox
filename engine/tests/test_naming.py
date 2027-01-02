"""The names of results in `outputs/`: each result has one of its own, and its file gets it when it is whole."""

import errno
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
import test_path_faults
import test_result_settings as speaking
import test_takes
from mimvox_engine import audio_util as au
from mimvox_engine import media, naming, results
from mimvox_engine.registry import EngineError
from test_takes import DENIED, Lock, delete

data, installed = speaking.data, speaking.installed
done, alone, second = test_takes.done, test_takes.alone, test_takes.second
three_parts = test_takes.three_parts

SECOND = "20261231_101010"
TONE = np.full(4410, 0.1, np.float32)


@pytest.fixture(autouse=True)
def one_second(monkeypatch):
    """Everything here happens in one second."""
    real = time.strftime
    monkeypatch.setattr(time, "strftime", lambda form, *at: real(form, *at) if at else SECOND)


def save(data, fmt="wav", prefix="", **how):
    return media.save_result(data, TONE, au.OUT_SR, prefix, fmt, **how)


def names(*saved):
    return [one["path"].name for one in saved]


@pytest.mark.parametrize("formats", [("wav", "mp3"), ("mp3", "wav")], ids=" then ".join)
def test_two_results_of_one_second_in_two_formats_get_two_names(data, formats):
    first, second = formats
    assert names(save(data, first), save(data, second)) == [f"{SECOND}.{first}", f"{SECOND}_2.{second}"]


@pytest.mark.parametrize(
    "there",
    [
        f"outputs/{SECOND}.wav",
        f"outputs/{SECOND}.WAV",
        f"outputs/{SECOND}.mp4",
        f"outputs/{SECOND}.result.json",
        f"outputs/{SECOND}.Result.JSON",
        f"outputs/{SECOND}.mp3.part-1.mp3",
        f"tmp/play/{SECOND}.wav",
        f"takes/{SECOND}/state.json",
    ],
)
def test_a_result_does_not_get_a_name_that_something_has(data, there):
    path = data.root / there
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    assert names(save(data, "flac")) == [f"{SECOND}_2.flac"]


def test_a_result_of_edit_does_not_get_a_name_that_another_one_has_in_another_case(data):
    (data.outputs / f"Edit_{SECOND}.wav").touch()
    assert names(save(data, "mp3", media.EDIT_PREFIX)) == [f"edit_{SECOND}_2.mp3"]


def test_a_result_does_not_get_a_name_next_to_the_takes_of_a_renamed_one(data):
    (data.takes / f"edit_{SECOND}.takes").mkdir(parents=True)
    assert names(save(data, "wav", media.EDIT_PREFIX)) == [f"edit_{SECOND}_2.wav"]


def deny_listing(monkeypatch, folder):
    listed = Path.iterdir

    def denied(path):
        if path == folder:
            raise DENIED
        return listed(path)

    monkeypatch.setattr(Path, "iterdir", denied)


def test_a_result_is_saved_while_the_system_does_not_let_the_takes_be_looked_at(data, monkeypatch):
    deny_listing(monkeypatch, data.takes)
    assert names(save(data)) == [f"{SECOND}.wav"]


def at_the_first(monkeypatch, call, fits, act):
    """`act` happens before the next call of this method of `Path` that `fits`."""
    real = getattr(Path, call)

    def held(path, *args, **kwargs):
        if fits(path, *args):
            monkeypatch.setattr(Path, call, real)
            act()
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, call, held)


@pytest.mark.parametrize("formats", [("wav", "mp3"), ("mp3", "wav"), ("wav", "wav")], ids=" during ".join)
def test_a_result_that_is_saved_before_another_one_has_any_file_gets_a_name_of_its_own(data, monkeypatch, formats):
    second, first = formats
    saved = []
    at_the_first(monkeypatch, "open", lambda _path, mode: "w" in mode, lambda: saved.append(save(data, second)))
    saved.append(save(data, first))
    assert sorted(names(*saved)) == sorted([f"{SECOND}.{first}", f"{SECOND}_2.{second}"])


def test_two_results_that_look_for_a_name_at_once_get_two(data, monkeypatch, second):
    monkeypatch.setattr(naming, "LOCK", Lock(second.stopped.set))
    at_the_first(
        monkeypatch, "iterdir", lambda path: path == data.outputs, lambda: second.comes(lambda: naming.take(data))
    )
    assert [naming.take(data), second.end()] == [SECOND, f"{SECOND}_2"]


@pytest.fixture
def broken_encoder(data, monkeypatch):
    test_path_faults.no_mp3(monkeypatch, data.tmp)


def files(data):
    return sorted(path.name for folder in (data.outputs, data.tmp / "play") for path in folder.glob("*"))


def make(data, fmt):
    return media.make_result(data, naming.take(data), TONE, au.OUT_SR, fmt)


@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_a_result_is_not_listed_before_its_file_has_its_name(data, fmt):
    make(data, fmt)
    assert results.list_results(data)["results"] == []


@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_a_result_is_listed_with_its_playback_wav_once_its_file_has_its_name(data, fmt):
    made = make(data, fmt)
    with naming.LOCK:
        naming.give(made.file, made.path)
    (listed,) = results.list_results(data)["results"]
    assert (listed["path"], listed["path_play"], listed["format"]) == (made.path, made.path_play, fmt)


@pytest.mark.usefixtures("broken_encoder")
def test_a_result_that_must_have_its_format_leaves_nothing_when_the_encoder_fails(data):
    with pytest.raises(EngineError):
        make(data, "mp3")
    assert files(data) == []


@pytest.mark.usefixtures("broken_encoder")
def test_speech_is_kept_as_wav_when_the_encoder_fails(data):
    assert save(data, "mp3")["format"] == "wav"
    assert files(data) == [f"{SECOND}.wav"] * 2


@pytest.mark.usefixtures("broken_encoder")
def test_a_wav_that_is_kept_instead_and_cut_short_is_not_listed(data, monkeypatch):
    def cut_short(_src, dst):
        Path(dst).write_bytes(b"half")
        assert results.list_results(data)["results"] == []
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(shutil, "copyfile", cut_short)
    with pytest.raises(OSError, match="No space"):
        save(data, "mp3")
    assert files(data) == []


@pytest.mark.parametrize("ending", [".wav", ".mp3", ".result.json", ".txt", ".MP3", ""])
@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_a_file_that_another_program_gives_the_name_meanwhile_stays(data, monkeypatch, fmt, ending):
    """Under any ending: `outputs.delete` takes all files of a name for one result."""
    theirs = data.outputs / f"{SECOND}{ending}"
    at_the_first(monkeypatch, "open", lambda _path, mode: "w" in mode, lambda: theirs.write_bytes(b"theirs"))
    assert names(save(data, fmt)) == [f"{SECOND}_2.{fmt}"]
    assert theirs.read_bytes() == b"theirs"


def antivirus(monkeypatch, path, *meanwhile):
    """Another program holds the file that shall become `path` at the first tries, and does `meanwhile`."""
    real, does = os.rename, list(meanwhile)

    def rename(src, dst):
        if Path(dst) == path and does:
            does.pop(0)()
            raise DENIED
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)


def test_a_result_gets_its_name_when_an_antivirus_holds_its_file_for_a_moment(data, monkeypatch):
    held = []
    antivirus(monkeypatch, data.outputs / f"{SECOND}.wav", *[lambda: held.append(True)] * 2)
    assert names(save(data)) == files(data) == [f"{SECOND}.wav"]
    assert len(held) == 2


@pytest.mark.parametrize("ending", [".wav", ".mp3"])
def test_a_file_that_comes_while_an_antivirus_holds_the_result_stays(data, monkeypatch, ending):
    theirs = data.outputs / f"{SECOND}{ending}"
    antivirus(monkeypatch, data.outputs / f"{SECOND}.wav", lambda: theirs.write_bytes(b"theirs"))
    assert names(save(data)) == [f"{SECOND}_2.wav"]
    assert theirs.read_bytes() == b"theirs"


@pytest.mark.skipif(os.name != "nt", reason="only Windows has a rename that replaces nothing")
def test_a_file_that_comes_at_the_last_moment_stays(data, monkeypatch):
    real, theirs = os.rename, data.outputs / f"{SECOND}.wav"

    def rename(src, dst):
        if Path(dst) == theirs:
            theirs.write_bytes(b"theirs")
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    assert names(save(data)) == [f"{SECOND}_2.wav"]
    assert theirs.read_bytes() == b"theirs"


def test_a_video_gets_the_name_of_its_sound(data):
    made, sound = data.tmp / "video.mp4", save(data, prefix=media.EDIT_PREFIX)["path"]
    made.write_bytes(b"video")
    naming.bring(made, sound.with_suffix(".mp4"))
    assert files(data) == [f"edit_{SECOND}.mp4", f"edit_{SECOND}.wav"]


def record(saved, kind="speak", **fields):
    return results.record(saved, {"kind": kind, **fields})


def test_a_result_that_is_deleted_before_its_record_is_written_gets_none(data):
    saved = save(data)
    delete(data, saved["path"])
    assert (record(saved), files(data)) == (None, [])


def of_another_program(path):
    path.write_bytes(b"theirs")
    return path


@pytest.mark.parametrize(("prefix", "kind"), [("", "speak"), (media.EDIT_PREFIX, "redub")])
def test_a_new_record_does_not_replace_that_of_another_program(data, prefix, kind):
    saved = save(data, prefix=prefix)
    theirs = of_another_program(results.sidecar_path(saved["path"]))
    assert (record(saved, kind), theirs.read_bytes()) == (None, b"theirs")
    assert files(data) == sorted([saved["path"].name, theirs.name])


def test_a_record_that_comes_while_an_antivirus_holds_the_new_one_stays(data, monkeypatch):
    saved = save(data)
    theirs = results.sidecar_path(saved["path"])
    antivirus(monkeypatch, theirs, lambda: of_another_program(theirs))
    assert (record(saved), theirs.read_bytes()) == (None, b"theirs")


def test_a_video_whose_sound_is_deleted_before_their_record_is_written_gets_one(data):
    saved = save(data, prefix=media.EDIT_PREFIX)
    video = saved["path"].with_suffix(".mp4")
    video.touch()
    saved["path"].unlink()
    record(saved, "redub", video_path=video)
    assert [entry["video_path"] for entry in results.list_results(data, "redub")["results"]] == [video]


def test_a_deletion_that_comes_while_the_record_is_written_takes_it_with_the_file(data, monkeypatch, second):
    saved = save(data)
    monkeypatch.setattr(naming, "LOCK", Lock(second.stopped.set))
    side = results.sidecar_path(saved["path"])
    test_takes.before(monkeypatch, "rename", side, lambda: second.comes(lambda: delete(data, saved["path"])))
    record(saved)
    second.end()
    assert files(data) == []


def test_a_result_is_saved_while_the_deletion_of_another_one_waits_for_its_part(data, alone, monkeypatch, second):
    """The lock of a result is held as long as a whole file is read, so it is taken before the one for all."""
    monkeypatch.setattr(naming, "LOCK", Lock(lambda: pytest.fail("the deletion holds up every result")))
    saved = []

    def deleted_and_saved():
        second.comes(lambda: delete(data, alone["path"]))
        saved.append(save(data))

    state = data.takes / f"{alone['path'].stem}.takes" / "state.json"
    test_takes.before(monkeypatch, "replace", state, deleted_and_saved)
    test_takes.note(data, alone, 1, {"text": "Uno."})
    second.end()
    assert files(data) == names(*saved)


def on_another_drive(monkeypatch, folder):
    """The system renames no file out of `folder`, so that a move copies it."""
    real = os.rename

    def rename(src, dst):
        if Path(src).parent == folder:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV))
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)


def test_a_video_from_another_drive_is_not_listed_before_all_of_it_is_there(data, monkeypatch):
    made, copy, listed = data.tmp / "video.mp4", shutil.copyfile, []

    def copied(src, dst, **how):
        copy(src, dst, **how)
        listed.append(results.list_results(data)["results"])

    made.write_bytes(b"video")
    on_another_drive(monkeypatch, data.tmp)
    monkeypatch.setattr(shutil, "copyfile", copied)
    naming.bring(made, data.outputs / f"edit_{SECOND}.mp4")
    assert (listed, files(data), made.exists()) == ([[]], [f"edit_{SECOND}.mp4"], False)


def test_a_video_from_another_drive_that_is_cut_short_leaves_nothing(data, monkeypatch):
    made = data.tmp / "video.mp4"

    def cut_short(_src, dst, **_how):
        Path(dst).write_bytes(b"half")
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    made.write_bytes(b"video")
    on_another_drive(monkeypatch, data.tmp)
    monkeypatch.setattr(shutil, "copyfile", cut_short)
    with pytest.raises(OSError, match="No space"):
        naming.bring(made, data.outputs / f"edit_{SECOND}.mp4")
    assert files(data) == []


def held(monkeypatch, file, times):
    """Another program holds `file` as Windows lets it: so many times it is neither renamed nor deleted."""
    left = [DENIED] * times

    def refusing(real):
        def act(path, *args, **how):
            if Path(path) == file and left:
                raise left.pop()
            return real(path, *args, **how)

        return act

    for name in ("rename", "unlink"):
        monkeypatch.setattr(os, name, refusing(getattr(os, name)))


def test_a_video_that_an_antivirus_holds_for_a_moment_gets_its_name(data, monkeypatch):
    made = data.tmp / "video.mp4"
    made.write_bytes(b"video")
    held(monkeypatch, made, 2)
    naming.bring(made, data.outputs / f"edit_{SECOND}.mp4")
    assert (files(data), made.exists()) == ([f"edit_{SECOND}.mp4"], False)


def test_a_video_that_was_copied_stays_when_the_one_in_the_temporary_folder_cannot_be_deleted(data, monkeypatch):
    made, video = data.tmp / "video.mp4", data.outputs / f"edit_{SECOND}.mp4"
    made.write_bytes(b"video")
    held(monkeypatch, made, 99)
    naming.bring(made, video)
    assert video.read_bytes() == b"video"


def test_a_result_that_is_held_for_a_moment_is_deleted(data, alone, monkeypatch):
    """Mimvox itself can be reading it: Windows deletes no file that a program has open."""
    held(monkeypatch, alone["path"], 2)
    delete(data, alone["path"])
    assert files(data) == []


def test_a_video_does_not_take_the_place_of_a_file_that_another_program_put_there(data):
    made, theirs = data.tmp / "video.mp4", data.outputs / f"edit_{SECOND}.mp4"
    made.write_bytes(b"video")
    theirs.write_bytes(b"theirs")
    with pytest.raises(FileExistsError):
        naming.bring(made, theirs)
    assert (files(data), theirs.read_bytes()) == ([theirs.name], b"theirs")


def killed(monkeypatch, act):
    """The engine ends when the next file gets its own name, with no time to tidy up."""
    real = os.rename

    def rename(src, dst):
        if not naming.is_temporary(Path(dst)):
            test_takes.cut_off()
        real(src, dst)

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", test_takes.cut_off)
        patched.setattr(os, "rename", rename)
        patched.setattr(Path, "unlink", lambda *_args, **_kwargs: None)
        with pytest.raises(SystemExit):
            act()


def left_of_a_video(data, monkeypatch):
    made = data.tmp / "video.mp4"
    made.touch()
    killed(monkeypatch, lambda: naming.bring(made, data.outputs / f"edit_{SECOND}_2.mp4"))


@pytest.mark.parametrize(
    "left",
    [
        pytest.param(lambda data, _: make(data, "flac"), id="a sound without its name"),
        pytest.param(lambda data, patch: killed(patch, lambda: save(data)), id="a WAV that is being written"),
        pytest.param(
            lambda data, patch: killed(patch, lambda: record({"path": data.outputs / f"{SECOND}.wav"})), id="a record"
        ),
        pytest.param(left_of_a_video, id="a video"),
    ],
)
def test_the_next_start_deletes_what_an_engine_left_that_was_killed_while_it_saved(data, monkeypatch, left):
    left(data, monkeypatch)
    assert test_takes.files(data.outputs) != []
    naming.sweep(data)
    assert test_takes.files(data.outputs) == []


def test_the_engine_deletes_what_is_left_of_a_cut_off_save_when_it_starts(data):
    make(data, "wav")
    test_takes.run_engine(data)
    assert files(data) == []


HEX = "0123456789abcdef"


@pytest.mark.parametrize(
    "name",
    [
        f"{SECOND}.wav",
        f"{SECOND}.result.json",
        f"{SECOND}.mp4.part",
        f"{SECOND}.mp4.part-01",
        f"{SECOND}.mp4.part-{HEX}",
        f"{SECOND}.mp4.part-{HEX}.mp3",
        f"Copy of {SECOND}.mp3.part-{HEX}.mp3",
        f"Story.mp3.part-{HEX}.mp3",
        f"{SECOND}.result.json.tmp",
        "Story.result.json.01234567.tmp",
    ],
)
def test_a_start_leaves_a_file_that_is_not_one_of_these(data, name):
    (data.outputs / name).touch()
    naming.sweep(data)
    assert files(data) == [name]


@test_takes.posix
def test_a_start_leaves_a_link_and_a_folder_that_have_the_name_of_a_temporary_file(data):
    link, folder = (data.outputs / f"{SECOND}.mp3.part-{n * 16}.mp3" for n in "12")
    link.symlink_to(__file__)
    folder.mkdir()
    naming.sweep(data)
    assert files(data) == [link.name, folder.name]


def test_the_engine_starts_when_the_results_folder_cannot_be_listed(data, monkeypatch):
    deny_listing(monkeypatch, data.outputs)
    naming.sweep(data)
