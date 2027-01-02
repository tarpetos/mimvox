"""`parts.save`: a new result from a result and the chosen takes of its parts."""

import asyncio
import errno
import hashlib
import itertools
import json
import os
import shutil
import threading
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import test_part_play
import test_parts
import test_path_faults
import test_result_settings as speaking
import test_retakes
import test_takes
from factories import disk_fills
from mimvox_engine import aio, joined, licensing, marks, media, naming, parts, results, server, tts, voices
from mimvox_engine import audio_util as au
from mimvox_engine.i18n import t
from mimvox_engine.registry import EngineError
from test_jobs import TABLE, encoder_that_hangs
from test_part_play import ALL, TEXT, pause_after, pcm, place
from test_parts import NUMBER, PERSONAL, rerecord, set_to, silence, wanted
from test_path_faults import talk
from test_result_settings import speak

data, installed, tones = speaking.data, speaking.installed, test_part_play.tones
second = test_takes.second
done, taken, opened = test_part_play.done, test_part_play.taken, test_parts.opened
four_parts, four_parts_and_takes = test_part_play.four_parts, test_part_play.four_parts_and_takes
speechless, unreadable = test_part_play.speechless, test_part_play.unreadable


def save(data, done, fmt="wav", **params):
    return test_takes.answer(parts.parts_save, data, done, format=fmt, **params)


def refusal(data, done, fmt="wav", **params):
    with pytest.raises(EngineError) as refused:
        save(data, done, fmt, **params)
    return refused.value.code, refused.value.reason


def record_of(path):
    return json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))


def saved(data, done, fmt="wav"):
    """The path of the new result and its record."""
    path = save(data, done, fmt)["result"]["path"]
    return path, record_of(path)


REQUESTED = itertools.count(1)


def retake(data, done, texts):
    """Makes new takes that say `texts`, by the numbers of their parts."""
    test_retakes.make(
        data, done, *(wanted(id=f"r{next(REQUESTED)}", part=part, text=text) for part, text in texts.items())
    )


def listed(data, path):
    return next(entry for entry in results.list_results(data)["results"] if entry["path"] == path)


def choose(data, done, **takes):
    """Chooses, as `part2=3`, the take 3 of part 2, and the original one of every other part."""
    for part, _ in ALL:
        test_retakes.choose(data, done, part, takes.get(f"part{part}", 1))


def sound_of(data, done, part, take):
    return (
        pcm(done["path"])[slice(*place(done, part))]
        if take == 1
        else pcm(test_part_play.file_of(data, done, part, take))
    )


CHOICES = [
    pytest.param({"part2": 2}, id="one between original ones"),
    pytest.param({"part2": 3, "part3": 2}, id="two beside each other"),
    pytest.param({"part3": 2}, id="the one before the last"),
]


@pytest.mark.parametrize("chosen", CHOICES)
def test_the_new_result_is_the_chosen_takes_with_the_pauses_of_the_first_one(data, taken, chosen):
    choose(data, taken, **chosen)
    sounds, places, at = [], [], 0
    for part, _ in ALL:
        sound = sound_of(data, taken, part, chosen.get(f"part{part}", 1))
        pause = pause_after(taken, part) if part < len(ALL) else sound[:0]
        sounds += [sound, pause]
        places.append([at, at + len(sound)])
        at += len(sound) + len(pause)
    path, record = saved(data, taken)
    assert np.array_equal(pcm(path), np.concatenate(sounds))
    assert [part["samples"] for part in record["segments"]] == places
    seconds = [[round(sample / au.OUT_SR, 3) for sample in samples] for samples in places]
    assert [[part["start"], part["end"]] for part in record["segments"]] == seconds
    assert record["duration_s"] == round(at / au.OUT_SR, 3)


def test_the_new_result_records_what_generate_records(data, taken):
    first = record_of(taken["path"])
    path, record = saved(data, taken)
    assert set(first) - set(record) == set()
    kept = ("kind", "voice_id", "voice_name", "language", "settings", "accent", "ai_generated", "video_path", "version")
    assert {key: record[key] for key in kept} == {key: first[key] for key in kept}
    assert (record["path"], record["format"], record["sha256"]) == (str(path), "wav", results.sha256(path))
    assert record["created"] > first["created"]


def test_the_new_result_knows_when_its_voice_was_made(data, monkeypatch):
    """Or it could be taken for one of another voice that got the id since."""
    voices.update_meta(data, "v", lambda meta: meta.update(created="2026-11-12T10:00:00"))
    done = speak(data, text=TEXT)[1]
    test_retakes.make(data, done, wanted(part=2, text="Dos."))
    assert saved(data, done)[1]["voice_created"] == "2026-11-12T10:00:00"


def test_nobody_waited_for_the_speech_of_the_new_result(data, taken):
    assert saved(data, taken)[1]["elapsed_s"] is None


def test_the_new_result_opens_with_the_chosen_takes_as_its_original_ones(data, taken):
    path, record = saved(data, taken)
    new = {"path": path, "sha256": record["sha256"]}
    opened = test_takes.ask(parts.parts_open, data, new)
    assert (opened["parts"], opened["takes"], opened["state"]) == ("ok", 0, [])
    texts = [part["original"].strip() for part in opened["record"]["segments"]]
    assert texts == ["One.", "Due.", "Tres.", "Four."]


def test_every_part_keeps_the_voice_that_spoke_it(data, taken):
    first = record_of(taken["path"])
    rerecord(data, set_to("another", "segments", 0, "voice"))
    _, record = saved(data, taken)
    assert [part["voice"] for part in record["segments"]] == ["another"] + 3 * [first["segments"][1]["voice"]]


def test_the_text_of_the_new_result_is_that_of_the_chosen_takes_with_the_white_space_of_the_first_one(data):
    done = speak(data, text=" One.\nTwo.\n\n\tThree.\n  Four.\n")[1]
    retake(data, done, {1: "Uno.", 3: "Tres.", 4: "Quatro."})
    path, record = saved(data, done)
    assert record["text"] == " Uno.\nTwo.\n\n\tTres.\n  Quatro.\n"
    assert [part["original"] for part in record["segments"]] == [" Uno.", "\nTwo.", "\n\n\tTres.", "\n  Quatro.\n"]
    assert listed(data, path)["text"] == record["text"]


def test_the_new_result_has_the_paragraphs_of_the_first_one(data, done):
    retake(data, done, {1: "Uno.", 2: "Dos."})
    assert [part["paragraph"] for part in saved(data, done)[1]["segments"]] == [True, False, True, True]


def test_a_paragraph_inside_a_take_stays(data, done):
    retake(data, done, {2: "Dos.\n\nOtro."})
    _, record = saved(data, done)
    assert record["text"] == "One.\nDos.\n\nOtro. [slow] Three.\nFour."
    assert [part["paragraph"] for part in record["segments"]] == [True, True, False, True, True]


def test_a_place_that_is_said_in_another_way_stays_in_the_text_and_in_the_part(data, done):
    pieces = [{"text": "five", "was": "5"}, {"text": " km."}]
    test_retakes.make(data, done, wanted(part=4, text="5 km.", pieces=pieces))
    _, record = saved(data, done)
    assert (record["text"], record["segments"][3]["original"]) == ("One.\nTwo. [slow] Three.\n5 km.", "\n5 km.")
    assert record["segments"][3]["pieces"] == [{"text": "\n"}, *pieces]


LONG = " ".join(f"This is sentence number {n} of a take that is far too long for one piece." for n in range(1, 8))


def lacking(record):
    return [part.get("unsaid") for part in record["segments"]], record.get("unsaid")


def test_an_original_take_that_stays_may_still_lack_words(data, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "One.", "Two.")
    done = speak(data, text=TEXT)[1]
    retake(data, done, {1: "Uno."})
    assert lacking(saved(data, done)[1]) == ([None, True, None, None], ["Two."])


def test_a_saved_take_may_lack_words_where_it_did(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Tres.")
    retake(data, done, {2: "Dos. [fast] Tres."})
    assert lacking(saved(data, done)[1]) == ([None, None, True, None, None], ["Tres."])


def test_only_the_piece_that_may_lack_words_says_so_among_pieces_of_the_same_text(data, done, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "Dos.", only=2)
    retake(data, done, {2: "Dos. [fast] Dos. [slow] Dos."})
    assert lacking(saved(data, done)[1]) == ([None, None, True, None, None, None], ["Dos."])


def test_a_new_result_of_whole_takes_lacks_no_words(data, monkeypatch, installed):
    speaking.leave_words_out(monkeypatch, installed, "One.")
    done = speak(data, text=TEXT)[1]
    retake(data, done, {1: "Uno."})
    assert "unsaid" not in saved(data, done)[1]


def test_a_damaged_warning_is_not_saved(data, taken):
    rerecord(data, set_to("true", "segments", 0, "unsaid"))
    assert lacking(saved(data, taken)[1]) == (4 * [None], None)


def test_the_pieces_of_a_long_take_are_parts(data, done):
    test_retakes.make(data, done, wanted(part=2, text=LONG))
    kept = test_retakes.state(data, done)["parts"]["2"]["takes"][0]
    count, sound = len(kept["segments"]), sound_of(data, done, 2, 2)
    assert count > 1
    path, record = saved(data, done)
    pieces = record["segments"][1 : 1 + count]
    assert [piece["text"] for piece in pieces] == [piece["text"] for piece in kept["segments"]]
    assert "".join(piece["original"] for piece in pieces) == f"\n{LONG}"
    whole, begin = pcm(path), place(done, 2)[0]
    for piece, was in zip(pieces, kept["segments"], strict=True):
        assert np.array_equal(whole[slice(*piece["samples"])], sound[slice(*was["samples"])])
        assert piece["samples"] == [begin + sample for sample in was["samples"]]
    assert (len(record["segments"]), record["segments"][-1]["text"]) == (3 + count, "Four.")


def test_a_take_that_was_not_found_in_its_text_has_it_in_the_text_of_a_result_that_does_not_open(data, done):
    """As a new text of which Speak loses the place: nothing says which words each part has."""
    retake(data, done, {2: LONG})
    kept = test_retakes.state(data, done)["parts"]
    for piece in kept["2"]["takes"][0]["segments"]:
        del piece["original"]
    test_retakes.change(data, done, parts=kept)
    path, record = saved(data, done)
    assert (record["text"], listed(data, path)["parts"]) == (f"One.\n{LONG} [slow] Three.\nFour.", "no_record")


@pytest.fixture
def cut(data, installed, request):
    """The `tts.done` of a result whose parts 1 and 2 are one sentence that was cut, with these marks at its start."""
    installed["omnivoice"].marks = frozenset(marks.ALL)
    done = speak(data, text=f"{request.param} {'The children are asleep, ' * 6}so be quiet.\nOne more.")[1]
    added = request.param[1:-1].split("] [")
    assert [part.get("mark_added") for part in record_of(done["path"])["segments"]] == [None, added, None]
    return done


MARKS = pytest.mark.parametrize("cut", ["[whisper]", "[slow]", "[whisper] [slow]"], indirect=True)


def texts_of(done):
    return [part["original"] for part in record_of(done["path"])["segments"]]


@MARKS
def test_a_repeated_mark_stays_behind_another_take(data, cut):
    """Nothing before it gives the style and the speed anymore."""
    retake(data, cut, {1: "Everyone sleeps."})
    _, record = saved(data, cut)
    _, second, third = texts_of(cut)
    assert record["text"] == f"Everyone sleeps.{second}{third}"
    assert record["segments"][1]["original"] == second
    assert "mark_added" not in record["segments"][1]


@MARKS
def test_a_repeated_mark_goes_where_nothing_before_it_changed(data, cut):
    first = record_of(cut["path"])
    retake(data, cut, {3: "Another one."})
    _, record = saved(data, cut)
    assert record["text"] == first["text"].replace("One more.", "Another one.")
    marked = first["segments"][1]
    assert {key: record["segments"][1][key] for key in ("original", "mark_added")} == {
        "original": marked["original"],
        "mark_added": marked["mark_added"],
    }


@MARKS
def test_a_repeated_mark_goes_from_a_take_of_the_same_text_behind_the_part_it_was_cut_from(data, cut):
    retake(data, cut, {2: texts_of(cut)[1].strip()})
    _, record = saved(data, cut)
    assert (record["text"], record["segments"][1]["original"]) == (record_of(cut["path"])["text"], texts_of(cut)[1])


@MARKS
def test_a_mark_that_stayed_stays_when_the_new_result_is_saved_again(data, cut):
    retake(data, cut, {1: "Everyone sleeps."})
    path, record = saved(data, cut)
    new = {"path": path, "sha256": record["sha256"]}
    retake(data, new, {3: "Another one."})
    assert saved(data, new)[1]["text"] == record["text"].replace("One more.", "Another one.")


def test_each_repeated_mark_goes_by_the_part_before_it(data, installed):
    """The style was cut from part 1, but the speed from part 2, which stays."""
    installed["omnivoice"].marks = frozenset(marks.ALL)
    long = "The children are asleep, " * 6
    done = speak(data, text=f"[whisper] It is late, [slow] {long}so be quiet.")[1]
    second, *later = [part.get("mark_added") for part in record_of(done["path"])["segments"]][1:]
    assert (second, later[0]) == (["whisper"], ["whisper", "slow"])
    retake(data, done, {1: "It is noon,"})
    assert saved(data, done)[1]["text"] == f"It is noon, [whisper] [slow] {long}so be quiet."


def test_a_mark_that_was_repeated_inside_a_take_is_not_in_the_text(data, done):
    said = f"[slow] {'The children are asleep, ' * 20}so be quiet."
    retake(data, done, {2: said})
    _, record = saved(data, done)
    assert record["text"] == f"One.\n{said} [slow] Three.\nFour."
    assert ["slow"] in [part.get("mark_added") for part in record["segments"]]


def test_a_result_that_is_gone_is_not_saved(data, taken):
    taken["path"].unlink()
    assert refusal(data, taken) == test_takes.GONE


def test_a_result_that_lost_its_record_is_not_saved(data, taken):
    results.sidecar_path(taken["path"]).unlink()
    assert refusal(data, taken) == ("bad_request", "no_record")


def test_a_result_that_was_replaced_is_not_saved(data, taken):
    assert refusal(data, taken, sha256="0" * 64) == test_takes.CHANGED


@pytest.mark.parametrize("number", [None, NUMBER], ids=["personal", "commercial"])
def test_a_result_whose_takes_cannot_be_read_is_not_saved(data, monkeypatch, number):
    """It would be saved without the takes that the user chose."""
    done = test_part_play.made_as(data, "wav")
    test_part_play.retag(data, done, au.ai_tag(NUMBER), licensing.label(NUMBER))
    test_retakes.make(data, done, wanted(part=2, text="Dos."))
    licensing.load(number)
    test_takes.deny_reading(monkeypatch, test_takes.state_of(data, done), test_takes.DENIED)
    assert test_takes.told(data, done, None, "parts.save") == ("bad_request", "path.denied")


def files(data):
    """All that is on the disk, but for the voices."""
    return {path: path.read_bytes() for name in ("outputs", "takes", "tmp") for path in (data.root / name).rglob("*.*")}


@pytest.fixture
def unchanged(data):
    """Gives a function after which the disk has to be as it was."""
    before = []
    yield lambda: before.append(files(data))
    assert files(data) == before[0]


def only_an_edit(data, done):
    test_takes.note(data, done, 1, {"text": "Uno."})


def the_original_takes_chosen(data, done):
    retake(data, done, {2: "Dos."})
    choose(data, done)


@pytest.mark.parametrize("state", [lambda *_: None, only_an_edit, the_original_takes_chosen], ids=lambda f: f.__name__)
def test_a_result_without_a_changed_part_is_not_saved(data, done, unchanged, state):
    state(data, done)
    unchanged()
    with pytest.raises(EngineError) as refused:
        save(data, done)
    said = refused.value
    assert (said.code, said.reason, said.message) == ("bad_request", "nothing_new", t("parts.nothing_new"))


LOST = pytest.mark.parametrize(
    ("happens", "says"),
    [
        pytest.param(Path.unlink, test_part_play.GONE, id="gone"),
        pytest.param(test_part_play.cut_short, test_part_play.CHANGED, id="cut short"),
        pytest.param(silence, test_part_play.CHANGED, id="another sound of the same length"),
    ],
)


@LOST
def test_a_take_whose_sound_is_lost_is_named_and_nothing_is_saved(data, taken, unchanged, happens, says):
    happens(test_part_play.file_of(data, taken, 3, 2))
    unchanged()
    with pytest.raises(EngineError) as refused:
        save(data, taken)
    assert (refused.value.code, refused.value.reason) == says
    assert refused.value.message == t("parts.take_lost", part=3, take=2)


@LOST
def test_a_lost_take_that_is_not_chosen_does_not_stop_the_others(data, taken, happens, says):
    happens(test_part_play.file_of(data, taken, 2, 2))
    assert saved(data, taken)[1]["segments"][1]["text"] == "Due."


@LOST
def test_a_take_that_is_lost_after_it_was_checked_is_named_too(data, taken, monkeypatch, happens, says):
    before, take = files(data), test_part_play.file_of(data, taken, 3, 2)
    making = media.make_result
    monkeypatch.setattr(media, "make_result", lambda *args: happens(take) or making(*args))
    assert refusal(data, taken) == says
    assert {path: was for path, was in files(data).items() if path != take} == {
        path: was for path, was in before.items() if path != take
    }


NOT_ITS_PIECES = pytest.mark.parametrize(
    "places",
    [
        pytest.param(lambda length: [[6, length]], id="not from its start"),
        pytest.param(lambda length: [[0, length + 1]], id="beyond its end"),
        pytest.param(lambda length: [[0, length - 1]], id="not up to its end"),
        pytest.param(lambda length: [[0, 9], [8, length]], id="into each other"),
        pytest.param(lambda length: [[-1, length]], id="before its start"),
        pytest.param(lambda length: [[0, float(length)]], id="no whole number"),
        pytest.param(lambda _length: [None], id="nowhere"),
    ],
)


def retake_with_pieces_at(data, done, places):
    """Part 2 has a take whose pieces are where `places(length)` says."""
    retake(data, done, {2: "Dos."})
    kept = test_retakes.state(data, done)["parts"]
    (take,) = kept["2"]["takes"]
    (piece,), length = take["segments"], len(pcm(test_part_play.file_of(data, done, 2, 2)))
    take["segments"] = [{**piece, "samples": at} for at in places(length)]
    test_retakes.change(data, done, parts=kept)


@NOT_ITS_PIECES
def test_a_take_whose_pieces_do_not_lie_in_its_sound_does_not_play(data, done, places):
    retake_with_pieces_at(data, done, places)
    assert test_part_play.refusal(data, done, (2, 2)) == test_part_play.CHANGED


@NOT_ITS_PIECES
def test_a_take_whose_pieces_do_not_lie_in_its_sound_is_not_saved(data, done, unchanged, places):
    """The next save would cut off its words or give them to its neighbor, or the new result would not open as
    parts."""
    retake_with_pieces_at(data, done, places)
    unchanged()
    with pytest.raises(EngineError) as refused:
        save(data, done)
    assert (refused.value.reason, refused.value.message) == ("take_changed", t("parts.take_lost", part=2, take=2))


def test_a_take_with_a_piece_that_has_no_sound_is_saved(data, done):
    retake(data, done, {2: "Dos."})
    kept = test_retakes.state(data, done)["parts"]
    (take,) = kept["2"]["takes"]
    (piece,) = take["segments"]
    take["segments"] = [{**piece, "samples": [0, 0]}, piece]
    test_retakes.change(data, done, parts=kept)
    path, record = saved(data, done)
    assert (len(record["segments"]), listed(data, path)["parts"]) == (5, "ok")


def test_a_format_that_mimvox_does_not_have_is_refused(data, taken, unchanged):
    unchanged()
    assert refusal(data, taken, "wma") == ("bad_request", None)


def test_a_format_that_this_computer_cannot_make_is_refused(data, taken, unchanged, monkeypatch):
    monkeypatch.setattr(media, "ffmpeg_path", lambda: None)
    monkeypatch.setattr(media, "_ffmpeg_lists", lambda: (set(), set(), set(), ""))
    unchanged()
    with pytest.raises(EngineError) as refused:
        save(data, taken, "m4a")
    assert (refused.value.code, refused.value.message) == ("not_ready", t("media.no_encoder", format="M4A"))


def while_it_is_made(monkeypatch, act):
    """`act` happens once the sound of the new result is made, before it has its name."""
    making = media.make_result

    def made(*args, **kwargs):
        result = making(*args, **kwargs)
        if "or_wav" not in kwargs:  # as Speak calls it
            act()
        return result

    monkeypatch.setattr(media, "make_result", made)


def delete_take(data, done, part, take):
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "part": part, "take": take}
    parts.parts_delete_take(speaking.Ctx(data.root), asked)


def the_chosen_take_deleted(data, done):
    delete_take(data, done, 2, 3)


def saved_and_made_again(data, done):
    """The numbers of the takes begin again after a save."""

    def numbers():
        there = test_takes.kept(data, done)
        return [(part["part"], part["chosen"], [take["take"] for take in part["takes"]]) for part in there]

    before = numbers()
    save(data, done)
    retake(data, done, {2: "Tres.", 3: "Drei."})
    retake(data, done, {2: "Dos."})
    assert numbers() == before


@pytest.mark.parametrize(
    "change",
    [
        lambda data, done: test_retakes.choose(data, done, 2, 2),
        lambda data, done: retake(data, done, {1: "Uno."}),
        the_chosen_take_deleted,
        lambda data, done: delete_take(data, done, 2, 2),
        saved_and_made_again,
        lambda data, done: test_takes.note(data, done, 1, {"text": "Uno."}),
        lambda data, done: test_takes.note(data, done, 2, {"text": "Uno."}),
    ],
    ids=[
        "another one chosen",
        "a new one made",
        "the chosen one deleted",
        "another one deleted",
        "others by the same numbers",
        "an edit",
        "an edit of the part",
    ],
)
def test_takes_that_change_while_they_are_saved_stay(data, taken, monkeypatch, change):
    """The user has not heard them in the new result."""
    then, waits = [], [True]

    def changes():
        if waits:
            waits.clear()
            change(data, taken)
            then.append(there())

    def there():
        found = files(data).items()
        return {path: what for path, what in found if not (path.is_relative_to(data.tmp) or naming.is_temporary(path))}

    while_it_is_made(monkeypatch, changes)
    with pytest.raises(EngineError) as refused:
        save(data, taken)
    said = refused.value
    assert (said.code, said.reason, said.message) == ("bad_request", "takes_changed", t("parts.takes_changed"))
    assert [there()] == then


def test_a_take_that_is_played_while_it_is_saved_does_not_stop_it(data, taken, monkeypatch):
    """What plays goes on meanwhile, and the note about it does not wait until the sound is made."""
    while_it_is_made(monkeypatch, lambda: test_retakes.mark_played(data, taken, 3))
    saved(data, taken)
    assert test_takes.kept(data, taken) == []


def test_another_result_gets_its_name_while_the_sound_is_made(data, taken, monkeypatch):
    others = []
    while_it_is_made(monkeypatch, lambda: others.append(speak(data)[1]["path"]))
    path, _ = saved(data, taken)
    assert len({path, *others}) == 2


def test_a_result_that_is_deleted_while_its_takes_are_saved_leaves_no_new_one(data, taken, monkeypatch):
    other = speak(data)[1]["path"]
    while_it_is_made(monkeypatch, lambda: test_takes.delete(data, taken["path"]))
    assert refusal(data, taken) == test_takes.GONE
    assert test_takes.files(data.outputs) == sorted([other.name, results.sidecar_path(other).name])
    assert list(data.takes.iterdir()) == []


def test_a_result_is_not_gone_while_only_the_file_of_its_save_lies_in_the_place_of_its_drive(data, taken, monkeypatch):
    kept, away = kept_files(data, taken), data.root / "drive"

    def goes_away():
        (own,) = data.outputs.glob("*.part-*")
        data.outputs.rename(away)
        data.outputs.mkdir()
        (away / own.name).rename(own)

    while_it_is_made(monkeypatch, goes_away)
    assert refusal(data, taken) == ("not_ready", "path.missing")
    assert (test_takes.files(data.outputs), kept_files(data, taken)) == ([], kept)


def disk_full_for(name):
    return lambda patch: disk_fills(patch, name)


def disk_full_for_the_copy(patch):
    def copy(_src, dst, **_how):
        Path(dst).write_bytes(b"half")
        raise OSError(errno.ENOSPC, "No space left on device", str(dst))

    patch.setattr(shutil, "copyfile", copy)


def record_refused(patch):
    refuse(patch, "rename", is_record)


def name_refused(patch):
    refuse(patch, "rename", names_a_result)


DISK_FULL, REFUSED = ("internal", t("path.disk_full")), ("bad_request", t("path.denied"))


@pytest.mark.parametrize(
    ("fmt", "fault", "says"),
    [
        pytest.param("wav", disk_full_for_the_copy, DISK_FULL, id="the disk is full for the copy"),
        pytest.param("wav", disk_full_for("state.json"), DISK_FULL, id="the disk is full for the note"),
        pytest.param("wav", disk_full_for(results.SIDECAR), DISK_FULL, id="the disk is full for the record"),
        pytest.param("wav", record_refused, REFUSED, id="the record is refused"),
        pytest.param("wav", name_refused, REFUSED, id="the name is refused"),
    ],
)
def test_a_save_that_fails_says_why_and_leaves_everything_as_it_was(data, taken, unchanged, fmt, fault, says):
    unchanged()
    asked = {"path": str(taken["path"]), "sha256": taken["sha256"], "format": fmt}
    with pytest.MonkeyPatch.context() as patch:
        fault(patch)
        error = talk(data.root, "parts.save", asked)[0]["error"]
    assert (error["code"], error["message"]) == says


def test_a_save_whose_encoder_fails_says_so_and_leaves_everything_as_it_was(data, taken, unchanged, monkeypatch):
    unchanged()
    test_path_faults.no_mp3(monkeypatch, data.tmp)
    asked = {"path": str(taken["path"]), "sha256": taken["sha256"], "format": "mp3"}
    error = talk(data.root, "parts.save", asked)[0]["error"]
    assert (error["code"], error["message"]) == ("bad_request", t("media.save_failed", format="MP3"))


@pytest.mark.skipif(os.name == "nt", reason="needs a limit on the size of a file")
def test_a_sound_that_does_not_fit_on_the_disk_leaves_everything_as_it_was(data, done, unchanged, monkeypatch):
    retake(data, done, {2: LONG})
    unchanged()
    test_path_faults.no_room(monkeypatch, data.root)
    with test_path_faults.file_limit(done["path"].stat().st_size + 1000), pytest.raises(OSError, match="No space"):
        save(data, done)


def of_another_program(data, ending):
    """`act()` puts a file by the name of the new result there, once."""
    theirs = []

    def act():
        if not theirs:
            (temporary,) = data.outputs.glob("*.part-*")
            theirs.append(temporary.with_name(temporary.name.partition(".")[0] + ending))
            theirs[0].write_bytes(b"theirs")

    return theirs, act


@pytest.mark.parametrize("ending", [".wav", ".result.json", ".mp3", ".txt"])
def test_a_file_that_another_program_gives_the_name_meanwhile_stays(data, taken, monkeypatch, ending):
    theirs, put = of_another_program(data, ending)
    while_it_is_made(monkeypatch, put)
    path, _ = saved(data, taken)
    assert theirs[0].read_bytes() == b"theirs"
    assert path.stem != theirs[0].name.partition(".")[0]


@pytest.mark.parametrize("ending", [".wav", ".mp3"])
def test_a_file_that_comes_while_an_antivirus_holds_the_new_result_stays(data, taken, monkeypatch, ending):
    """The record is written by then, and goes again with the name."""
    real, (theirs, put) = os.rename, of_another_program(data, ending)

    def rename(src, dst):
        if not theirs and names_a_result(Path(dst)):
            put()
            raise PermissionError(errno.EACCES, "Permission denied", str(dst))
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    path, _ = saved(data, taken)
    stem = theirs[0].name.partition(".")[0]
    assert (theirs[0].read_bytes(), path.stem != stem) == (b"theirs", True)
    assert [file.name for file in data.outputs.iterdir() if file.name.partition(".")[0] == stem] == [theirs[0].name]


def test_a_record_of_another_program_that_comes_after_the_look_at_the_name_stays(data, taken, monkeypatch):
    """While the note is written, which can take a moment."""
    theirs, put = of_another_program(data, results.SIDECAR)
    at(monkeypatch, "before the note", put)
    path, _ = saved(data, taken)
    assert (theirs[0].read_bytes(), results.sidecar_path(path) != theirs[0]) == (b"theirs", True)


def test_the_sound_is_on_the_disk_before_it_has_its_name(data, taken, monkeypatch):
    """Or a power failure could take it after the takes went."""
    synced, named, fsync, rename = set(), [], os.fsync, os.rename

    def sync(fd):
        fsync(fd)
        synced.add(os.fstat(fd).st_ino)

    def give(src, dst, **how):
        named.append((Path(dst), Path(src).stat().st_ino in synced))
        rename(src, dst, **how)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "rename", give)
    path, _ = saved(data, taken)
    assert (path, True) in named


class Killed(BaseException):
    pass


def names_a_result(path):
    return path.name.count(".") == 1 and path.suffix == ".wav" and path.parent.name == "outputs"


def is_record(path):
    return path.name.endswith(results.SIDECAR)


def is_state(path):
    return path.name == "state.json"


def is_take(path):
    return path.name.startswith("take-")


MOMENTS = {
    "while the sound is made": ("replace", lambda path: ".part-" in path.name, "before"),
    "before the note": ("replace", is_state, "before"),
    "after the note": ("replace", is_state, "after"),
    "before the record": ("rename", is_record, "before"),
    "after the record": ("rename", is_record, "after"),
    "before the name": ("rename", names_a_result, "before"),
    "after the name": ("rename", names_a_result, "after"),
    "before the first take goes": ("unlink", is_take, "before"),
    "after the first take went": ("unlink", is_take, "after"),
    "before the state goes": ("unlink", is_state, "before"),
    "after the state went": ("unlink", is_state, "after"),
}
NAMED = [*MOMENTS][[*MOMENTS].index("after the name") :]


def at(patch, moment, act):
    """`act` happens at one of `MOMENTS`, once."""
    call, fits, when = MOMENTS[moment]
    real, waits = getattr(os, call), [True]

    def called(*args, **how):
        now = bool(waits) and fits(Path(args[-1]))
        if now:
            waits.clear()
        if now and when == "before":
            act()
        real(*args, **how)
        if now and when == "after":
            act()

    patch.setattr(os, call, called)


def kill(data, done, moment):
    """The engine ends at this moment of a save, with no time to tidy up."""
    with pytest.MonkeyPatch.context() as patch:

        def end():
            for call in ("replace", "rename", "unlink", "rmdir", "remove"):
                patch.setattr(os, call, lambda *_args, **_how: None)
            raise Killed

        at(patch, moment, end)
        with pytest.raises(Killed):
            parts._save(data, {"path": str(done["path"]), "sha256": done["sha256"], "format": "wav"})


def hold(patch, fits, times=slice(None), error=test_takes.DENIED):
    """Another program does not let the files that `fits` names be read at these `times`, counted from 0."""
    real, asked = Path.open, itertools.count()

    def opened(path, mode="r", *args, **how):
        if "r" in mode and fits(path) and next(asked) in range(10**6)[times]:
            raise error
        return real(path, mode, *args, **how)

    patch.setattr(time, "sleep", lambda _s: None)
    patch.setattr(Path, "open", opened)


def once_read(patch, path, act):
    """`act` happens once, as soon as the sound at `path` is read and closed: until then Windows does not delete it."""
    real, waits = parts._sound, [True]

    def sound(file, *how):
        found = real(file, *how)
        if file == path and waits:
            waits.clear()
            act()
        return found

    patch.setattr(parts, "_sound", sound)


def new_files(data, before):
    """The file and the record of the result that is not in `before`; None for what is not there."""
    new = {path.suffix: path for path in set(data.outputs.iterdir()) - before if ".part-" not in path.name}
    return new.get(".wav"), new.get(".json")


def is_new_record(data):
    """`fits(path)`: it is the record of a result that is not there yet."""
    there = set(data.outputs.iterdir())
    return lambda path: is_record(path) and path not in there


def another_file(path):
    path.unlink()
    path.write_bytes(b"theirs")


def another_record(path):
    path.write_text(json.dumps({"version": 1, "sha256": "0" * 64}), encoding="utf-8")


def record_with_a_license(path):
    """As a program that keeps folders alike puts an older copy there: it still names the sound."""
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["licence"] is None
    results.write_json(path, {**record, "licence": label(OTHER)})


@pytest.mark.parametrize(
    ("moment", "ending", "act"),
    [
        pytest.param("after the name", ".wav", Path.unlink, id="the file is deleted"),
        pytest.param("after the name", ".wav", another_file, id="another file"),
        pytest.param("before the name", results.SIDECAR, Path.unlink, id="the record is deleted before"),
        pytest.param("after the name", results.SIDECAR, Path.unlink, id="the record is deleted"),
        pytest.param("before the name", results.SIDECAR, another_record, id="another record before"),
        pytest.param("after the name", results.SIDECAR, another_record, id="another record"),
        pytest.param("before the name", results.SIDECAR, record_with_a_license, id="a license before"),
        pytest.param("after the name", results.SIDECAR, record_with_a_license, id="a license"),
    ],
)
def test_the_takes_stay_when_another_program_takes_the_new_result_away_at_once(data, taken, moment, ending, act):
    before, kept, there = test_takes.kept(data, taken), kept_files(data, taken)[1], set(data.outputs.iterdir())

    def taken_away():
        (path,) = (path for path in set(data.outputs.iterdir()) - there if path.name.endswith(ending))
        act(path)

    with pytest.MonkeyPatch.context() as patch:
        at(patch, moment, taken_away)
        with pytest.raises(EngineError) as refused:
            save(data, taken)
    said = refused.value
    assert (said.code, said.reason, said.message) == UNSURE
    assert kept_files(data, taken)[1] == kept
    theirs = {path: path.read_bytes() for path in set(data.outputs.iterdir()) - there if path.name.endswith(ending)}
    assert test_takes.kept(data, taken) == before
    assert {path: path.read_bytes() for path in theirs} == theirs
    assert saved(data, taken)[0].is_file()


UNSURE = "bad_request", "save_unsure", t("parts.save_unsure")


@pytest.mark.parametrize("times", [1, 4])
def test_a_record_that_is_held_for_a_moment_does_not_make_a_save_fail(data, taken, monkeypatch, times):
    hold(monkeypatch, is_new_record(data), slice(times))
    assert saved(data, taken)[1]["segments"][1]["text"] == "Due."
    assert test_takes.kept(data, taken) == []


def record_held(data, patch):
    hold(patch, is_new_record(data))


def look_refused(data, patch):
    """As a drive that has a fault."""
    real = Path.lstat

    def lstat(path):
        if names_a_result(path) and path not in there and path.exists():
            raise OSError(errno.EIO, "Input/output error", str(path))
        return real(path)

    there = set(data.outputs.iterdir())
    patch.setattr(Path, "lstat", lstat)


def touched(data, patch):
    """As a backup program does it."""
    there = set(data.outputs.iterdir())
    at(patch, "after the name", lambda: os.utime(new_files(data, there)[0], ns=(1, 1)))


@pytest.mark.parametrize("fault", [record_held, look_refused, touched])
def test_a_save_that_cannot_be_sure_of_the_new_result_is_ended_when_the_parts_open_again(data, taken, fault):
    kept = kept_files(data, taken)[1]
    with pytest.MonkeyPatch.context() as patch:
        fault(data, patch)
        with pytest.raises(EngineError) as refused:
            save(data, taken)
    said = refused.value
    assert ((said.code, said.reason, said.message), kept_files(data, taken)[1]) == (UNSURE, kept)
    assert test_takes.kept(data, taken) == []
    new, first = results.list_results(data)["results"]
    assert (new["parts"], new["made_again"], first["takes"]) == ("ok", {"parts": 2, "of": 4}, 0)


def test_the_answer_about_the_new_result_does_not_need_its_record_again(data, taken, monkeypatch):
    """Without it the card would be that of an old result, and its length read from the sound."""
    fits, measured = is_new_record(data), []
    monkeypatch.setattr(sf, "info", lambda path, real=sf.info: measured.append(Path(path)) or real(path))
    hold(monkeypatch, fits, slice(1, None))
    result = save(data, taken)["result"]
    assert (result["legacy"], result["parts"], result["made_again"]) == (False, "ok", {"parts": 2, "of": 4})
    assert result["path"] not in measured


def changed_sound(path):
    """As long as before, but later. In the same file: Windows lets nobody replace one that is open."""
    silence(path)
    later = path.stat().st_mtime_ns + 10**9
    os.utime(path, ns=(later, later))


@pytest.mark.parametrize("moment", ["before the note", "after the note", "before the record", "after the record"])
def test_a_sound_that_changes_before_it_gets_its_name_is_not_saved(data, taken, unchanged, moment):
    def changes():
        (own,) = data.outputs.glob("*.part-*")
        changed_sound(own)

    unchanged()
    with pytest.MonkeyPatch.context() as patch:
        at(patch, moment, changes)
        with pytest.raises(EngineError) as refused:
            save(data, taken)
    assert (refused.value.reason, refused.value.message) == (None, t("media.save_failed", format="WAV"))


def test_a_sound_that_changes_while_it_is_read_is_not_saved(data, taken, unchanged, monkeypatch):
    real = hashlib.file_digest

    def digest(sound, *how):
        found = real(sound, *how)
        if naming.is_temporary(Path(sound.name)):
            changed_sound(Path(sound.name))
        return found

    monkeypatch.setattr(hashlib, "file_digest", digest)
    unchanged()
    with pytest.raises(EngineError) as refused:
        save(data, taken)
    assert (refused.value.reason, refused.value.message) == (None, t("media.save_failed", format="WAV"))


@pytest.mark.parametrize(
    ("ending", "act"),
    [(".wav", another_file), (".wav", changed_sound), (results.SIDECAR, record_with_a_license)],
    ids=["another file", "another sound", "another record"],
)
def test_the_list_counts_the_takes_when_another_program_changed_the_new_result(data, taken, ending, act):
    there = set(data.outputs.iterdir())
    with pytest.MonkeyPatch.context() as patch:
        at(patch, "after the name", lambda: act(new_files(data, there)[ending != ".wav"]))
        with pytest.raises(EngineError):
            save(data, taken)
    assert listed(data, taken["path"])["takes"] == 2


def test_a_record_that_only_names_the_sound_of_a_save_does_not_end_it(data, taken):
    before = kept_files(data, taken)
    kill(data, taken, "after the name")
    side = results.sidecar_path(new_name(data, taken))
    record_with_a_license(side)
    theirs = side.read_bytes()
    start(data)
    assert (kept_files(data, taken), side.read_bytes()) == (before, theirs)


def test_a_record_that_comes_while_the_new_sound_is_read_stays(data, taken, monkeypatch):
    """Another program puts its own result by that name there, the sound before the record."""
    before = kept_files(data, taken)
    kill(data, taken, "after the name")
    path = new_name(data, taken)
    path.write_bytes(b"theirs")
    once_read(monkeypatch, path, lambda: another_record(results.sidecar_path(path)))
    start(data)
    assert record_of(path)["sha256"] == "0" * 64
    assert (kept_files(data, taken), path.read_bytes()) == (before, b"theirs")


def test_a_record_of_another_program_stays_when_the_new_result_gets_no_name(data, taken):
    before, there = kept_files(data, taken), set(data.outputs.iterdir())

    def refused():
        (side,) = (path for path in set(data.outputs.iterdir()) - there if is_record(path))
        another_record(side)
        name_refused(patch)
        raise test_takes.DENIED

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(time, "sleep", lambda _s: None)
        at(patch, "before the name", refused)
        with pytest.raises(PermissionError):
            save(data, taken)
    (left,) = set(data.outputs.iterdir()) - there
    assert (json.loads(left.read_text(encoding="utf-8"))["sha256"], kept_files(data, taken)) == ("0" * 64, before)


def start(data):
    parts.sweep(data)
    server._prepare_data_dir(data)


def kept_files(data, done):
    """The state and the names of the takes; None when nothing is kept."""
    names = sorted(path.name for path in test_retakes.folder_of(data, done).glob("*.*") if path.suffix != ".tmp")
    return (test_retakes.state(data, done), names) if names else None


@pytest.mark.parametrize("moment", MOMENTS)
def test_after_a_kill_the_next_start_finds_all_of_the_new_result_or_nothing_of_it(data, taken, moment):
    outputs, before = test_takes.files(data.outputs), kept_files(data, taken)
    kill(data, taken, moment)
    start(data)
    if moment not in NAMED:
        assert (test_takes.files(data.outputs), kept_files(data, taken)) == (outputs, before)
        return
    assert (kept_files(data, taken), len(test_takes.files(data.outputs))) == (None, len(outputs) + 2)
    new = results.list_results(data)["results"][0]
    assert new["path"] != taken["path"]
    opened = test_takes.ask(parts.parts_open, data, new)
    assert [part["text"] for part in opened["record"]["segments"]] == ["One.", "Due.", "Tres.", "Four."]


def test_after_a_kill_the_takes_can_be_saved(data, taken):
    kill(data, taken, "before the name")
    start(data)
    assert saved(data, taken)[1]["segments"][1]["text"] == "Due."


def test_the_next_start_makes_nothing_after_a_save(data, taken):
    saved(data, taken)
    before = files(data)
    parts.sweep(data)
    assert files(data) == before


def new_name(data, taken):
    """The name that the killed save had for its result."""
    return data.outputs / test_retakes.state(data, taken)["saving"]["file"]


@pytest.mark.parametrize("moment", ["after the record", "after the name"])
def test_a_file_of_that_name_that_does_not_fit_is_left_alone(data, taken, moment):
    before = kept_files(data, taken)
    kill(data, taken, moment)
    theirs = new_name(data, taken)
    theirs.write_bytes(b"theirs")
    start(data)
    assert theirs.read_bytes() == b"theirs"
    assert not results.sidecar_path(theirs).exists()
    assert kept_files(data, taken) == before


def test_a_result_that_has_that_name_by_then_stays_with_its_record(data, taken):
    before = kept_files(data, taken)
    kill(data, taken, "after the record")
    theirs, other = new_name(data, taken), speak(data)[1]["path"]
    results.sidecar_path(other).replace(results.sidecar_path(theirs))
    other.replace(theirs)
    stays = [theirs.read_bytes(), results.sidecar_path(theirs).read_bytes()]
    start(data)
    assert [theirs.read_bytes(), results.sidecar_path(theirs).read_bytes()] == stays
    assert kept_files(data, taken) == before


@pytest.mark.parametrize("held", ["file", "record"])
def test_a_start_that_cannot_read_the_new_result_leaves_it_to_the_next_one(data, taken, held):
    kill(data, taken, "after the name")
    path = new_name(data, taken)
    with pytest.MonkeyPatch.context() as patch:
        hold(patch, lambda file: file == (path if held == "file" else results.sidecar_path(path)))
        parts.sweep(data)
    assert (path.is_file(), results.sidecar_path(path).is_file()) == (True, True)
    assert "saving" in test_retakes.state(data, taken)
    start(data)
    assert kept_files(data, taken) is None


def test_a_start_changes_nothing_while_the_drive_of_the_results_is_away(data, taken):
    kill(data, taken, "after the name")
    drive, before = data.root / "drive", kept_files(data, taken)
    data.outputs.rename(drive)
    parts.sweep(data)
    assert kept_files(data, taken) == before
    drive.rename(data.outputs)
    parts.sweep(data)
    assert kept_files(data, taken) is None


def refuse(patch, call, fits):
    """The system refuses `call` for the files that `fits` names, as while another program holds them."""
    real = getattr(os, call)

    def called(*args, **how):
        if fits(Path(args[-1])):
            raise test_takes.DENIED
        return real(*args, **how)

    patch.setattr(time, "sleep", lambda _s: None)
    patch.setattr(os, call, called)


def hold_state(patch):
    for call in ("unlink", "replace"):
        refuse(patch, call, is_state)


def left_by_a_save(data, done, held=is_state):
    """The path of a new result; the state of the first one stayed, with its note, as nothing could delete it."""
    with pytest.MonkeyPatch.context() as patch:
        refuse(patch, "unlink", held)
        return saved(data, done)[0]


def left_by_a_failed_save(data, done):
    """As the drive refuses everything from the moment on in which the new result would get its name."""
    with pytest.MonkeyPatch.context() as patch:

        def refused():
            for call in ("replace", "rename", "unlink"):
                refuse(patch, call, lambda _path: True)
            raise test_takes.DENIED

        at(patch, "before the name", refused)
        with pytest.raises(PermissionError):
            save(data, done)
    assert "saving" in test_retakes.state(data, done)


LEFT = pytest.mark.parametrize(
    ("left", "stay"), [(left_by_a_save, []), (left_by_a_failed_save, [2, 3])], ids=["saved", "failed"]
)


@LEFT
def test_a_take_that_is_made_after_a_save_that_left_its_note_survives_the_next_start(data, taken, left, stay):
    left(data, taken)
    retake(data, taken, {1: "Uno."})
    before = kept_files(data, taken)
    start(data)
    assert kept_files(data, taken) == before
    assert [part["part"] for part in test_takes.kept(data, taken)] == [1, *stay]


@LEFT
def test_an_edit_that_is_noted_after_a_save_that_left_its_note_survives_the_next_start(data, taken, left, stay):
    left(data, taken)
    test_takes.note(data, taken, 1, {"text": "Uno."})
    start(data)
    edited, *others = test_takes.kept(data, taken)
    assert (edited, [part["part"] for part in others]) == ({"part": 1, "edit": {"text": "Uno."}}, stay)


REQUESTS = {
    "parts.open": lambda *of: test_takes.answer(parts.parts_open, *of),
    "parts.note": lambda *of: test_takes.answer(parts.parts_note, *of, part=2, played=3),
    "parts.delete_take": lambda *of: test_takes.answer(parts.parts_delete_take, *of, part=2, take=3),
    "parts.play": lambda *of: test_takes.answer(parts.parts_play, *of, parts=[{"part": 1, "take": 1}]),
    "parts.make": lambda data, done: asyncio.run(parts.parts_make(speaking.Ctx(data.root), test_retakes.asked(done))),
}


@pytest.mark.parametrize("held", [False, True], ids=["free", "still held"])
@pytest.mark.parametrize("request_", REQUESTS.values(), ids=REQUESTS)
def test_a_request_finds_no_takes_after_a_save_that_left_its_note(data, taken, monkeypatch, request_, held):
    left_by_a_save(data, taken)
    if held:
        hold_state(monkeypatch)
    assert request_(data, taken)["takes"] == 0


@pytest.mark.parametrize("request_", REQUESTS.values(), ids=REQUESTS)
def test_a_request_finds_the_takes_after_a_failed_save_that_left_its_note(data, taken, request_):
    outputs = test_takes.files(data.outputs)
    left_by_a_failed_save(data, taken)
    assert request_(data, taken)["takes"] == 2
    assert "saving" not in test_retakes.state(data, taken)
    assert [name for name in test_takes.files(data.outputs) if ".part-" not in name] == outputs


def test_takes_that_were_saved_are_not_saved_again(data, taken):
    left_by_a_save(data, taken)
    assert refusal(data, taken) == ("bad_request", "nothing_new")


def cannot_delete_the_state(data, path, patch):
    hold_state(patch)


def cannot_read_the_new_record(data, path, patch):
    hold(patch, lambda file: file == results.sidecar_path(path))


@pytest.mark.parametrize("fault", [cannot_delete_the_state, cannot_read_the_new_record])
def test_nothing_is_noted_beside_what_the_next_start_deletes(data, taken, unchanged, fault):
    path = left_by_a_save(data, taken)
    unchanged()
    with pytest.MonkeyPatch.context() as patch:
        fault(data, path, patch)
        with pytest.raises(PermissionError):
            test_takes.note(data, taken, 1, {"text": "Uno."})


def new_sound_held(path, patch):
    hold(patch, lambda file: file == path)


def new_record_damaged(path, patch):
    hold(patch, lambda file: file == results.sidecar_path(path), error=test_takes.BROKEN)


def undo_refused(path, patch):
    refuse(patch, "replace", is_state)


DENIED = "bad_request", "path.denied", t("path.denied")


@pytest.mark.parametrize("mode", [None, NUMBER], ids=["personal", "commercial"])
@pytest.mark.parametrize(
    ("method", "asked"), [("parts.open", {}), ("parts.play", {"parts": [{"part": 1, "take": 1}]})], ids=["open", "play"]
)
@pytest.mark.parametrize(
    ("moment", "fault", "says"),
    [
        ("after the name", new_sound_held, DENIED),
        ("after the name", new_record_damaged, ("internal", None, t("errors.internal"))),
        ("after the record", undo_refused, DENIED),
    ],
    ids=["sound held", "record on a damaged disk", "undo refused"],
)
def test_a_result_neither_opens_nor_plays_while_a_save_can_be_neither_ended_nor_undone(
    data, changed, moment, fault, says, method, asked, mode
):
    """It would open without its takes, and with them the next time."""
    made_under(data, changed, (NUMBER,), (NUMBER,))
    licensing.load(mode)
    before = kept_files(data, changed)
    kill(data, changed, moment)
    with pytest.MonkeyPatch.context() as patch:
        fault(new_name(data, changed), patch)
        named = {"path": str(changed["path"]), "sha256": changed["sha256"]}
        error = talk(data.root, method, {**named, **asked})[0].get("error", {})
    assert (error.get("code"), error.get("reason"), error.get("message")) == says
    assert kept_files(data, changed)[1] == before[1]
    test_takes.kept(data, changed)
    assert kept_files(data, changed) == (before if fault is undo_refused else None)


def test_nothing_is_noted_while_the_record_of_a_failed_save_cannot_be_deleted(data, taken, monkeypatch, unchanged):
    left_by_a_failed_save(data, taken)
    refuse(monkeypatch, "unlink", is_record)
    unchanged()
    with pytest.raises(PermissionError):
        test_takes.note(data, taken, 1, {"text": "Uno."})


def test_a_save_does_not_go_on_after_another_one_that_left_its_note(data, taken, monkeypatch):
    at(monkeypatch, "while the sound is made", lambda: left_by_a_save(data, taken))
    assert refusal(data, taken) == ("bad_request", "takes_changed")
    assert len(results.list_results(data)["results"]) == 2


@pytest.mark.parametrize("times", [1, 4])
def test_a_state_that_is_held_for_a_moment_goes_after_a_save(data, taken, monkeypatch, times):
    held = [True] * times
    refuse(monkeypatch, "unlink", lambda path: is_state(path) and bool(held) and held.pop())
    saved(data, taken)
    assert list(data.takes.iterdir()) == []


def test_takes_without_their_sounds_go_when_the_new_result_was_deleted_too(data, taken):
    first = test_part_play.file_of(data, taken, 2, 2)
    path = left_by_a_save(data, taken, lambda path: is_state(path) or path == first)
    test_takes.delete(data, path)
    (part,) = test_takes.kept(data, taken)
    assert (part["part"], part["chosen"], [take["take"] for take in part["takes"]]) == (2, 2, [2])
    assert test_part_play.play(data, taken, (1, 1), (2, 2))["takes"] == 1


def test_a_new_result_that_is_deleted_while_its_save_is_ended_does_not_stop_the_request(data, taken, monkeypatch):
    path = left_by_a_save(data, taken)
    once_read(monkeypatch, path, lambda: test_takes.delete(data, path))
    assert test_takes.note(data, taken, 1, {"text": "Uno."})["takes"] == 0


@pytest.mark.parametrize("moment", MOMENTS)
def test_the_list_counts_the_takes_until_the_new_result_has_its_name(data, taken, monkeypatch, moment):
    counts = []
    at(monkeypatch, moment, lambda: counts.append(listed(data, taken["path"])["takes"]))
    assert saved(data, taken)[0].is_file()
    assert counts == [0 if moment in NAMED else 2]


@LEFT
def test_the_list_ends_no_save(data, taken, unchanged, left, stay):
    left(data, taken)
    unchanged()
    assert listed(data, taken["path"])["takes"] == len(stay)


@pytest.mark.parametrize(
    "saving",
    [
        5,
        {},
        {"file": "20261231_101010.wav"},
        {"file": 5, "sha256": "a1" * 32},
        {"file": "../voices/v/voice.json", "sha256": "a1" * 32},
        {"file": "Story.wav", "sha256": "a1" * 32},
        {"file": "20261231_101010.wav", "sha256": "a1" * 32},
        {"file": "20261231_101010.wav", "sha256": "a1" * 32, "record": 5, "size": 1, "time": 1},
        {"file": "20261231_101010.wav", "sha256": "a1" * 32, "record": "a1" * 32, "size": True, "time": 1.5},
    ],
    ids=str,
)
def test_a_damaged_note_changes_nothing(data, taken, saving):
    test_retakes.change(data, taken, saving=saving)
    before = {path: was for path, was in files(data).items() if path.name != "state.json"}
    parts.sweep(data)
    assert {path: was for path, was in files(data).items() if path.name != "state.json"} == before
    assert test_takes.kept(data, taken) != []


def test_what_is_half_made_goes_also_when_the_first_result_is_gone(data, taken):
    kill(data, taken, "after the record")
    other = speak(data)[1]["path"]
    for path in (taken["path"], results.sidecar_path(taken["path"])):
        path.unlink()
    start(data)
    assert test_takes.files(data.outputs) == sorted([other.name, results.sidecar_path(other).name])
    assert list(data.takes.iterdir()) == []


def test_after_saving_nothing_is_kept_for_the_first_result(data, taken):
    test_takes.note(data, taken, 1, {"text": "Uno."})
    saved(data, taken)
    assert (list(data.takes.iterdir()), test_takes.kept(data, taken)) == ([], [])
    assert listed(data, taken["path"])["takes"] == 0


def test_the_first_result_stays_as_it_is(data, taken):
    before = {path: path.read_bytes() for path in data.outputs.iterdir()}
    path, _ = saved(data, taken)
    now = {path: path.read_bytes() for path in data.outputs.iterdir()}
    assert {key: now[key] for key in before} == before
    assert set(now) - set(before) == {path, results.sidecar_path(path)}


OTHER = 11


def label(*numbers):
    return licensing.label(*numbers) or None


def made_under(data, done, first, take, part=2):
    """Marks a result and a new take of one of its parts as made under these licenses, none for Personal."""
    test_part_play.retag(data, done, au.ai_tag(first), label(*first))
    number = test_retakes.state(data, done)["parts"][str(part)]["chosen"]
    test_part_play.retag_take(data, done, part, number, au.ai_tag(take), label(*take))


def says(data, path):
    """The licenses by the tag of the file, by its record and by the list, which have to agree."""
    found = [au.tag_licenses(media.own_tag(path)), *map(licensing.numbers, (record_of(path)["licence"],))]
    found.append(licensing.numbers(listed(data, path)["licence"]))
    assert media.own_tag(path) == au.ai_tag(found[0])
    assert found == found[:1] * 3
    return found[0]


@pytest.fixture
def changed(data, done):
    """`done`, whose part 2 has take 2, which is chosen."""
    retake(data, done, {2: "Dos."})
    return done


@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac"])
@pytest.mark.parametrize(
    ("first", "take", "mode", "new"),
    [
        pytest.param((), (), None, (), id="Personal and Personal"),
        pytest.param((NUMBER,), (NUMBER,), NUMBER, (NUMBER,), id="one license, Commercial"),
        pytest.param((NUMBER,), (NUMBER,), None, (NUMBER,), id="one license, Personal"),
        pytest.param((NUMBER,), (), None, (), id="a Personal take"),
        pytest.param((), (NUMBER,), None, (), id="a Personal result"),
        pytest.param((OTHER,), (NUMBER,), NUMBER, (OTHER, NUMBER), id="two licenses, Commercial"),
        pytest.param((OTHER,), (OTHER,), NUMBER, (OTHER,), id="not the one in use"),
    ],
)
def test_the_licenses_of_the_chosen_takes_are_those_of_the_new_result(data, changed, first, take, mode, new, fmt):
    made_under(data, changed, first, take)
    licensing.load(mode)
    path, _ = saved(data, changed, fmt)
    assert says(data, path) == new


def licenses(record):
    return [part.get("licence", "that of the result") for part in record["segments"]]


def test_each_part_keeps_its_license_when_they_differ(data, changed):
    made_under(data, changed, (OTHER,), (NUMBER,))
    assert licenses(saved(data, changed)[1]) == [label(OTHER), label(NUMBER), label(OTHER), label(OTHER)]


def test_a_personal_part_says_so_and_the_others_keep_their_license(data, changed):
    made_under(data, changed, (OTHER,), ())
    assert licenses(saved(data, changed)[1]) == [label(OTHER), None, label(OTHER), label(OTHER)]


def test_the_parts_say_nothing_of_a_license_that_all_of_them_have(data, changed):
    made_under(data, changed, (OTHER,), (OTHER,))
    assert licenses(saved(data, changed)[1]) == ["that of the result"] * 4


def test_each_piece_of_a_long_take_has_its_license(data, done):
    retake(data, done, {2: LONG})
    made_under(data, done, (OTHER,), (NUMBER,))
    found = licenses(saved(data, done)[1])
    assert len(found) > 4
    assert found == [label(OTHER), *[label(NUMBER)] * (len(found) - 3), label(OTHER), label(OTHER)]


def as_done(data, path):
    return {"path": path, "sha256": record_of(path)["sha256"]}


def test_a_license_goes_with_the_last_part_that_was_made_under_it(data, changed):
    made_under(data, changed, (OTHER,), (NUMBER,))
    second = as_done(data, saved(data, changed)[0])
    retake(data, second, {2: "Zwei."})
    test_part_play.retag_take(data, second, 2, 2, au.ai_tag(OTHER), label(OTHER))
    path, record = saved(data, second)
    assert (says(data, path), licenses(record)) == ((OTHER,), ["that of the result"] * 4)


def test_a_license_stays_with_its_part_when_another_one_is_made_again(data, changed):
    made_under(data, changed, (OTHER,), (NUMBER,))
    second = as_done(data, saved(data, changed)[0])
    retake(data, second, {3: "Drei."})
    test_part_play.retag_take(data, second, 3, 2, au.ai_tag(OTHER), label(OTHER))
    path, record = saved(data, second)
    assert says(data, path) == (OTHER, NUMBER)
    assert licenses(record) == [label(OTHER), label(NUMBER), label(OTHER), label(OTHER)]


@pytest.mark.parametrize(
    ("tag", "recorded"),
    [
        pytest.param(PERSONAL, label(OTHER), id="a personal file"),
        pytest.param(au.ai_tag(OTHER), None, id="recorded as personal"),
        pytest.param(False, label(OTHER), id="a file without a tag"),
        pytest.param(au.ai_tag(NUMBER), label(OTHER), id="another license"),
        pytest.param(au.ai_tag([OTHER, NUMBER]), label(OTHER), id="one license more"),
        pytest.param(au.ai_tag(OTHER), "MVX-11", id="a damaged license"),
    ],
)
def test_a_take_whose_file_and_state_do_not_agree_about_its_license_is_personal(data, changed, tag, recorded):
    made_under(data, changed, (OTHER,), (OTHER,))
    test_part_play.retag_take(data, changed, 2, 2, tag, recorded)
    path, record = saved(data, changed)
    assert (says(data, path), licenses(record)[1]) == ((), None)


@pytest.mark.parametrize("tag", [PERSONAL, False, au.ai_tag(NUMBER)], ids=["personal", "none", "another license"])
def test_commercial_mode_saves_no_take_whose_file_and_state_do_not_agree(data, changed, unchanged, tag):
    made_under(data, changed, (OTHER,), (OTHER,))
    test_part_play.retag_take(data, changed, 2, 2, tag, label(OTHER))
    licensing.load(OTHER)
    unchanged()
    assert refusal(data, changed) == ("bad_request", "personal_takes")


@pytest.mark.parametrize(
    ("tag", "recorded", "new"),
    [
        pytest.param(PERSONAL, label(OTHER), (), id="a personal file"),
        pytest.param(False, label(OTHER), (OTHER,), id="a file without a tag"),
        pytest.param(False, None, (), id="neither says one"),
        pytest.param(au.ai_tag(OTHER), None, (OTHER,), id="only the file says one"),
    ],
)
def test_the_license_of_the_first_result_is_the_one_by_which_it_opens(data, changed, tag, recorded, new):
    made_under(data, changed, (), (OTHER,))
    test_part_play.retag(data, changed, tag, recorded)
    test_retakes.change(data, changed, sha256=changed["sha256"])
    assert says(data, saved(data, changed)[0]) == new


NAMES_NONE = object()


def name(data, done, *numbers):
    """The record of a result says that its parts were made under these licenses, without what proves it."""

    def renamed(record):
        for part, number in zip(record["segments"], numbers, strict=True):
            part.pop("licence", None)
            if number is not NAMES_NONE:
                part["licence"] = label(number) if number in (OTHER, NUMBER) else number

    rerecord(data, renamed, done["path"].stem)


@pytest.mark.parametrize(
    ("file", "parts"),
    [
        pytest.param((), [OTHER] * 4, id="licenses that the file does not have"),
        pytest.param((), [OTHER, None, OTHER, OTHER], id="only the part that is made again is Personal"),
        pytest.param((OTHER,), [OTHER, OTHER, None, OTHER], id="a personal part that the file does not tell of"),
        pytest.param((OTHER,), [NUMBER] * 4, id="another license than the file"),
        pytest.param((OTHER,), ["MVX-11"] * 4, id="damaged"),
        pytest.param((OTHER, NUMBER), [OTHER] * 4, id="fewer than the file"),
        pytest.param((OTHER, NUMBER), [OTHER, OTHER, NAMES_NONE, NUMBER], id="one names none"),
    ],
)
def test_licenses_of_parts_that_nothing_proves_are_those_of_the_file(data, changed, file, parts):
    made_under(data, changed, file, (OTHER,))
    name(data, changed, *parts)
    assert says(data, saved(data, changed)[0]) == file


def remake(data, done, text="Dos.", **licenses):
    """New takes, as `part2=OTHER`, of a part under a license, or None for a Personal one."""
    parts_ = {int(part.removeprefix("part")): number for part, number in licenses.items()}
    retake(data, done, dict.fromkeys(parts_, text))
    for part, number in parts_.items():
        take = test_retakes.state(data, done)["parts"][str(part)]["chosen"]
        test_part_play.retag_take(data, done, part, take, au.ai_tag(number or ()), label(number) if number else None)


def of_parts(data, done, *licenses, fmt="wav", text="Dos."):
    """A result whose four parts were made under these licenses, as saving makes it."""
    remake(data, done, text, **{f"part{part}": number for part, number in enumerate(licenses, 1)})
    return as_done(data, saved(data, done, fmt)[0])


DAMAGED = pytest.mark.parametrize(
    ("made", "names", "new"),
    [
        pytest.param([OTHER, OTHER, None, None], [OTHER, OTHER, OTHER, None], (), id="Personal as licensed"),
        pytest.param([OTHER, OTHER, NUMBER, NUMBER], [OTHER, OTHER, OTHER, NUMBER], (OTHER, NUMBER), id="moved"),
        pytest.param([OTHER, OTHER, NUMBER, NUMBER], [OTHER, OTHER, NAMES_NONE, NUMBER], (OTHER, NUMBER), id="missing"),
    ],
)


@DAMAGED
def test_a_damaged_record_of_a_saved_result_loses_no_license_of_its_sound(data, done, made, names, new):
    """All the licenses that it names are still those of the file, and the part that brought the last one is remade."""
    second = of_parts(data, done, *made)
    name(data, second, *names)
    remake(data, second, part4=OTHER)
    assert says(data, saved(data, second)[0]) == new


def move_the_places(record):
    before, after = (part["samples"] for part in record["segments"][1:3])
    before[1] = after[0] = (after[0] + after[1]) // 2


def swap_two_licenses(record):
    record["segments"][0]["licence"], record["segments"][1]["licence"] = label(NUMBER), label(OTHER)


@pytest.mark.parametrize(
    ("damage", "again"),
    [
        (move_the_places, "part2"),
        (swap_two_licenses, "part1"),
        (set_to("a1" * 32, "labels"), "part2"),
        (set_to(5, "labels"), "part2"),
        (set_to(KeyError, "labels"), "part2"),
        (set_to(label(OTHER, NUMBER, 12), "licence"), "part2"),
    ],
    ids=["places", "licenses", "proof", "damaged proof", "no proof", "license of the whole"],
)
def test_the_licenses_of_parts_count_only_for_what_they_were_written_for(data, done, damage, again):
    second = of_parts(data, done, OTHER, NUMBER, OTHER, OTHER)
    rerecord(data, damage, second["path"].stem)
    remake(data, second, **{again: OTHER})
    assert says(data, saved(data, second)[0]) == (OTHER, NUMBER)


def test_the_record_of_another_result_proves_nothing(data, done):
    """Its licenses are those of this one, but the parts were made under them the other way around."""
    second = of_parts(data, done, OTHER, NUMBER, None, None)
    third = of_parts(data, done, NUMBER, OTHER, None, None, text="Due.")
    theirs = {key: record_of(third["path"])[key] for key in ("labels", "segments")}
    assert second["sha256"] != third["sha256"]
    rerecord(data, lambda record: record.update(theirs), second["path"].stem)
    remake(data, second, part2=NUMBER, part3=NUMBER, part4=NUMBER)
    assert says(data, saved(data, second)[0]) == ()


@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac", "ogg", "opus", "aiff", "m4a"])
def test_each_part_keeps_its_license_through_many_saves(data, done, fmt):
    if fmt not in media.formats()["export"]:
        pytest.skip("needs ffmpeg")
    result = of_parts(data, done, OTHER, OTHER, OTHER, OTHER, fmt=fmt)
    for change, parts_, whole in (
        ({"part2": NUMBER}, [OTHER, NUMBER, OTHER, OTHER], (OTHER, NUMBER)),
        ({"part3": None}, [OTHER, NUMBER, None, OTHER], ()),
        ({"part3": NUMBER}, [OTHER, NUMBER, NUMBER, OTHER], (OTHER, NUMBER)),
        ({"part2": OTHER}, [OTHER, OTHER, NUMBER, OTHER], (OTHER, NUMBER)),
    ):
        remake(data, result, **change)
        path, record = saved(data, result, fmt)
        assert (says(data, path), licenses(record)) == (whole, [label(one) if one else None for one in parts_])
        result = as_done(data, path)
    remake(data, result, part3=OTHER)
    path, record = saved(data, result, fmt)
    assert (says(data, path), licenses(record), "labels" in record) == ((OTHER,), ["that of the result"] * 4, False)


def test_a_part_keeps_its_license_in_a_file_without_a_tag(data, done, monkeypatch):
    second = of_parts(data, done, OTHER, NUMBER, OTHER, OTHER)
    monkeypatch.setattr(media, "own_tag", lambda _path: None)
    remake(data, second, part2=OTHER)
    assert record_of(saved(data, second)[0])["licence"] == label(OTHER)


def licensed_as_a_whole(record):
    record["licence"] = label(OTHER)


def licensed_without_the_proof(record):
    licensed_as_a_whole(record)
    del record["labels"]


def licensed_without_the_parts(record):
    licensed_as_a_whole(record)
    for part in record["segments"]:
        part.pop("licence")


@pytest.fixture(params=[licensed_as_a_whole, licensed_without_the_proof, licensed_without_the_parts])
def contradictory(data, done, monkeypatch, request):
    """A result with a Personal part, whose record names a license for all of it. Its file has no tag to tell."""
    second = of_parts(data, done, OTHER, None, OTHER, OTHER)
    rerecord(data, request.param, second["path"].stem)
    monkeypatch.setattr(media, "own_tag", lambda _path: None)
    return second


def test_a_record_that_contradicts_itself_gives_no_part_a_license(data, contradictory):
    remake(data, contradictory, part1=OTHER)
    assert record_of(saved(data, contradictory)[0])["licence"] is None


def test_what_plays_of_a_record_that_contradicts_itself_is_personal(data, contradictory):
    played = test_part_play.play(data, contradictory, (2, 1))
    assert test_part_play.tag_of(played) == PERSONAL


def test_commercial_mode_does_not_open_a_record_that_contradicts_itself(data, contradictory):
    licensing.load(OTHER)
    with pytest.raises(EngineError) as refused:
        test_takes.kept(data, contradictory)
    assert refused.value.reason == "personal_file"


PLAYED = pytest.mark.parametrize(
    ("made", "run", "tag"),
    [
        pytest.param([OTHER, NUMBER, OTHER, OTHER], [(1, 1)], (OTHER,), id="one license"),
        pytest.param([OTHER, NUMBER, OTHER, OTHER], [(2, 1)], (NUMBER,), id="the other one"),
        pytest.param([OTHER, NUMBER, OTHER, OTHER], [(1, 1), (2, 1)], (OTHER, NUMBER), id="both"),
        pytest.param([OTHER, None, OTHER, OTHER], [(3, 1), (4, 1)], (OTHER,), id="licensed beside a Personal one"),
        pytest.param([OTHER, None, OTHER, OTHER], [(2, 1), (3, 1)], (), id="a Personal one"),
    ],
)


@PLAYED
def test_what_plays_has_the_licenses_of_the_parts_in_it(data, done, made, run, tag):
    second = of_parts(data, done, *made)
    assert test_part_play.tag_of(test_part_play.play(data, second, *run)) == au.ai_tag(tag)


def test_what_plays_without_the_part_of_a_license_does_not_name_it(data, done):
    second = of_parts(data, done, OTHER, NUMBER, OTHER, OTHER)
    remake(data, second, part2=OTHER)
    played = test_part_play.play(data, second, (1, 1), (2, 2), (3, 1))
    assert test_part_play.tag_of(played) == au.ai_tag(OTHER)


def test_what_plays_of_a_damaged_record_has_the_licenses_of_the_file(data, done):
    second = of_parts(data, done, OTHER, NUMBER, OTHER, OTHER)
    name(data, second, NUMBER, OTHER, OTHER, OTHER)
    assert test_part_play.tag_of(test_part_play.play(data, second, (2, 1))) == au.ai_tag((OTHER, NUMBER))


def test_a_part_that_is_all_of_the_sound_plays_without_the_tag_of_a_mute_one(data, speechless):
    """The file itself has the tag of all parts, also of one that no sample of it is from."""
    done = speak(data, text="One.\nTwo.")[1]

    def without_a_pause(record):
        first, second = record["segments"]
        second["samples"][0] = first["samples"][1]

    rerecord(data, without_a_pause, done["path"].stem)
    retake(data, done, {2: "Hm."})
    made_under(data, done, (OTHER,), ())
    path, record = saved(data, done)
    (_, end), mute = (part["samples"] for part in record["segments"])
    assert (mute, len(pcm(path))) == ([end, end], end)
    played = test_part_play.play(data, as_done(data, path), (1, 1))
    assert test_part_play.tag_of(played) == au.ai_tag(OTHER)


def with_another_take(data, done, tag):
    """Part 2 of a licensed result has a licensed take, which is chosen, and one before it whose file has this `tag`."""
    made_under(data, done, (OTHER,), (OTHER,))
    test_part_play.retag_take(data, done, 2, 2, tag, label(OTHER))
    remake(data, done, part2=OTHER)


@pytest.mark.parametrize("tag", [PERSONAL, False, au.ai_tag(NUMBER)], ids=["personal", "none", "another license"])
def test_commercial_mode_deletes_no_take_whose_file_and_state_do_not_agree(data, changed, unchanged, tag):
    with_another_take(data, changed, tag)
    licensing.load(OTHER)
    unchanged()
    assert refusal(data, changed) == ("bad_request", "personal_takes")


def test_personal_mode_saves_beside_a_take_whose_file_and_state_do_not_agree(data, changed):
    with_another_take(data, changed, PERSONAL)
    assert says(data, saved(data, changed)[0]) == (OTHER,)


@pytest.mark.parametrize("happens", [Path.unlink, lambda file: file.write_bytes(b"another sound")])
def test_commercial_mode_saves_beside_a_take_that_lost_its_sound(data, changed, happens):
    with_another_take(data, changed, au.ai_tag(OTHER))
    happens(test_part_play.file_of(data, changed, 2, 2))
    licensing.load(OTHER)
    assert says(data, saved(data, changed)[0]) == (OTHER,)


def test_a_save_that_commercial_mode_comes_into_makes_no_personal_result(data, changed, monkeypatch, unchanged):
    made_under(data, changed, (OTHER,), ())
    begins = joined.fields
    monkeypatch.setattr(joined, "fields", lambda *args: licensing.load(OTHER) or begins(*args))
    unchanged()
    assert refusal(data, changed) == ("bad_request", "personal_file")


@pytest.mark.parametrize("mode", [None, NUMBER], ids=["personal", "commercial"])
def test_nothing_that_speaks_is_needed_to_save(data, changed, installed, mode):
    made_under(data, changed, (NUMBER,), (NUMBER,))
    shutil.rmtree(data.voice("v"))
    installed.clear()
    licensing.load(mode)
    assert says(data, saved(data, changed)[0]) == (NUMBER,)


def test_the_new_result_says_how_many_parts_were_made_again(data, taken):
    """Of the first result, also when a take has several pieces."""
    retake(data, taken, {4: LONG})
    answer = save(data, taken)
    path = answer["result"]["path"]
    of_four = {"parts": 3, "of": 4}
    assert (answer["made_again"], record_of(path)["made_again"]) == (of_four, of_four)
    assert listed(data, path)["made_again"] == of_four
    assert "made_again" not in listed(data, taken["path"])


def test_the_answer_has_the_new_result_as_the_list_has_it(data, taken):
    answer = save(data, taken)
    assert answer["result"] == listed(data, answer["result"]["path"])
    assert results.list_results(data)["results"][0] == answer["result"]


def test_the_answer_has_the_count_of_the_first_result_once_its_takes_are_gone(data, taken, monkeypatch):
    """The app hears it as every other answer, so that none from before the save comes after it."""
    before = test_takes.answer(parts.parts_note, data, taken, part=1, edit=None)
    lock, counts = parts._lock(taken["path"].stem), parts._COUNTS
    then = []

    def count():
        then.append((lock.locked(), kept_files(data, taken)))
        return next(counts)

    monkeypatch.setattr(parts, "_COUNTS", iter(count, None))
    answer = save(data, taken)
    asked = {"path": str(taken["path"]), "sha256": taken["sha256"]}
    assert {key: answer[key] for key in ("path", "sha256", "parts", "takes")} == {**asked, "parts": "ok", "takes": 0}
    assert (then, answer["counted"] > before["counted"]) == ([(True, None)], True)


def test_the_table_of_methods_has_the_request_and_the_answer(data, taken):
    methods = {method["name"]: method for method in TABLE["methods"]}
    entry = methods["outputs.list"]["result"]["properties"]["results"]["items"]
    asked, told = (methods["parts.save"][side] for side in ("params", "result"))
    answer = save(data, taken)
    assert set(asked["properties"]) == {"path", "sha256", "format"}
    assert set(asked["properties"]["format"]["enum"]) == set(media._EXPORT)
    assert answer.keys() == told["properties"].keys() == set(told["required"])
    assert answer["result"].keys() <= entry["properties"].keys()
    for form in (told, entry):
        assert answer["made_again"].keys() == set(form["properties"]["made_again"]["required"])


@pytest.mark.parametrize(
    "made_again",
    [
        None,
        3,
        [3, 24],
        {"parts": 3},
        {"parts": "3", "of": 24},
        {"parts": True, "of": 24},
        {"parts": 3, "of": 24.5},
        {"parts": 0, "of": 24},
        {"parts": 25, "of": 24},
        {"parts": 3, "of": 2**32},
    ],
    ids=str,
)
def test_the_list_leaves_out_a_damaged_number_of_parts_made_again(data, done, made_again):
    rerecord(data, set_to(made_again, "made_again"))
    assert "made_again" not in listed(data, done["path"])


def test_the_app_gets_the_new_result(data, taken):
    asked = {"path": str(taken["path"]), "sha256": taken["sha256"], "format": "wav"}
    answer, events = talk(data.root, "parts.save", asked)
    assert Path(answer["result"]["result"]["path"]).is_file()
    assert events == []


FORMATS = pytest.mark.parametrize("fmt", ["wav", "flac", "aiff", "mp3", "ogg", "opus", "m4a"])
LOSSLESS = ("wav", "flac", "aiff")


def heard_as(path, record, texts, may_miss=0):
    """Every part of the WAV at `path` is the sound of its text, from the first sample to the last one. A decoder
    `may_miss` some at the end."""
    whole = pcm(path)
    assert whole.any()
    for part, text in zip(record["segments"], texts, strict=True):
        heard, sound = whole[slice(*part["samples"])], 32768 * test_part_play.tone(text)
        assert 0 <= len(sound) - len(heard) <= may_miss, text
        sound = sound[: len(heard)]
        for stretch in (slice(None), slice(0, 441), slice(-441, None)):
            assert np.abs(heard[stretch] - sound[stretch]).mean() < test_part_play.NEAR, (text, stretch)


@pytest.mark.parametrize("part", [1, 2, 4], ids=["the first part", "one between", "the last part"])
@FORMATS
def test_a_file_of_any_format_is_cut_and_joined_at_the_ends_of_its_parts(data, fmt, part):
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {part: "Dos, dos."})
    path, record = saved(data, done)
    heard_as(path, record, [text if at != part else "Dos, dos." for at, text in enumerate(SAID, 1)])


SAID = ("One.", "Two.", "Three.", "Four.")


@FORMATS
def test_the_new_result_is_a_file_of_the_format_that_was_asked_for(data, changed, tmp_path, fmt):
    if fmt not in media.formats()["export"]:
        pytest.skip(f"needs ffmpeg for {fmt}")
    path, record = saved(data, changed, fmt)
    assert (path.suffix, record["format"], record["sha256"]) == (f".{fmt}", fmt, results.sha256(path))
    media.decode_unchanged(path, tmp_path / "decoded.wav", au.OUT_SR)
    heard_as(tmp_path / "decoded.wav", record, ["One.", "Dos.", "Three.", "Four."], 0 if fmt in LOSSLESS else 441)


@FORMATS
def test_a_new_result_of_any_format_can_be_opened_and_saved_again(data, fmt):
    done = test_part_play.made_as(data, fmt)
    for part, text in ((4, "Quatro."), (2, "Dos.")):
        retake(data, done, {part: text})
        done = as_done(data, saved(data, done, fmt)[0])
    retake(data, done, {1: "Uno."})
    path, record = saved(data, done)
    heard_as(path, record, ["Uno.", "Dos.", "Three.", "Quatro."])


@pytest.mark.parametrize("fmt", LOSSLESS)
def test_the_sound_of_a_lossless_file_does_not_change(data, fmt):
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {2: "Dos."})
    path, record = saved(data, done)
    first, new = pcm(done["path"]), pcm(path)
    for part in (1, 3, 4):
        assert np.array_equal(new[slice(*record["segments"][part - 1]["samples"])], first[slice(*place(done, part))])


@pytest.mark.parametrize("fmt", ["mp3", "ogg", "opus", "m4a"])
def test_the_sound_comes_from_the_file_of_the_result_whatever_was_played(data, fmt):
    """Such a playback WAV is dated as the file that it was made from, so its time does not tell."""
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {2: "Dos."})
    speaking.sound(data.tmp / "play" / f"{done['path'].stem}.wav", 0.9)
    path, record = saved(data, done)
    heard_as(path, record, ["One.", "Dos.", "Three.", "Four."])


@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_nothing_is_read_where_the_sounds_to_play_are(data, opened, fmt):
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {2: "Dos."})
    results.playable(data, str(done["path"]))
    opened.clear()
    path, _ = saved(data, done)
    files = [Path(file) for file in opened if isinstance(file, str | Path)]
    assert done["path"] in files
    assert {file.name.partition(".")[0] for file in files if file.parent == data.tmp / "play"} <= {path.stem}


def test_the_copy_of_the_result_goes_after_the_save(data, taken):
    before = set(data.tmp.rglob("*"))
    saved(data, taken)
    assert set(data.tmp.rglob("*")) == before


@pytest.mark.parametrize("meanwhile", [silence, lambda path: path.write_bytes(b"")], ids=["another sound", "empty"])
def test_a_file_that_is_replaced_while_it_is_saved_changes_nothing_in_the_new_one(data, taken, monkeypatch, meanwhile):
    first, copy = pcm(taken["path"]), shutil.copyfile
    start, end = place(taken, 4)

    def copied(src, dst, **how):
        copy(src, dst, **how)
        meanwhile(Path(src))
        return dst

    monkeypatch.setattr(shutil, "copyfile", copied)
    path, record = saved(data, taken)
    assert np.array_equal(pcm(path)[slice(*record["segments"][3]["samples"])], first[start:end])


def test_a_file_that_is_replaced_before_it_is_copied_is_refused(data, taken, monkeypatch):
    before, copy = test_takes.files(data.outputs), shutil.copyfile
    monkeypatch.setattr(shutil, "copyfile", lambda src, dst, **how: silence(Path(src)) or copy(src, dst, **how))
    assert refusal(data, taken) == test_takes.CHANGED
    assert test_takes.files(data.outputs) == before


@pytest.mark.parametrize(("fmt", "start", "end"), [("wav", -6000, 1), ("flac", -6000, 1), ("ogg", -6000, 10**12)])
def test_a_file_that_does_not_have_a_part_as_the_record_says_is_not_saved(data, fmt, start, end):
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {2: "Dos."})
    test_part_play.last_part_at(data, done, start, end)
    assert refusal(data, done) == test_part_play.NOT_WHOLE


def test_what_the_file_does_not_have_does_not_matter_for_a_part_that_was_made_again(data, done):
    retake(data, done, {4: "Quatro."})
    test_part_play.last_part_at(data, done, 100, 9000)
    path, record = saved(data, done)
    assert np.array_equal(
        pcm(path)[slice(*record["segments"][3]["samples"])], sound_of(data, as_done(data, path), 4, 1)
    )
    assert record["segments"][3]["text"] == "Quatro."


def test_what_a_decoder_loses_at_the_end_of_a_lossy_file_is_missing_at_the_end_of_the_new_one(data):
    done = test_part_play.made_as(data, "ogg")
    retake(data, done, {2: "Dos."})
    test_part_play.last_part_at(data, done, -6000, 128)
    path, record = saved(data, done)
    start, end = record["segments"][3]["samples"]
    assert (end - start, end) == (6000, len(pcm(path)))
    assert len(pcm(test_part_play.play(data, as_done(data, path), (4, 1))["play"])) == 6000


def test_what_a_decoder_loses_before_a_part_that_was_made_again_is_silence(data):
    done = test_part_play.made_as(data, "ogg")
    retake(data, done, {4: "Quatro."})
    frames = place(done, 4)[1]
    rerecord(data, set_to([frames - 6000, frames + 100], "segments", 2, "samples"))
    rerecord(data, set_to([frames + 9000, frames + 9500], "segments", 3, "samples"))
    path, record = saved(data, done)
    (start, end), last = (record["segments"][at]["samples"] for at in (2, 3))
    whole = pcm(path)
    assert (end - start, last[0] - end, len(whole)) == (6100, 8900, last[1])
    assert whole[start : end - 100].any()
    assert not whole[end - 100 : last[0]].any()


@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_a_part_without_a_sound_stays_one(data, speechless, fmt):
    retake(data, speechless, {1: "Hm.", 3: "Tres."})
    _, record = saved(data, speechless, fmt)
    lengths = [end - start for start, end in (part["samples"] for part in record["segments"])]
    assert (lengths[:2], lengths[2] > 0) == ([0, 0], True)


@pytest.mark.parametrize("text", ["One.", "One.\nTwo."], ids=["one part", "with a pause"])
@pytest.mark.parametrize("fmt", ["wav", "flac", "aiff", "mp3", "ogg", "opus", "m4a"])
def test_takes_without_any_sound_make_no_result(data, speechless, text, fmt):
    """Some encoders make a file of no bytes of it, which nothing can open."""
    if fmt not in media.formats()["export"]:
        pytest.skip("needs ffmpeg")
    done = speak(data, text=text)[1]
    retake(data, done, dict.fromkeys(range(1, len(text.splitlines()) + 1), "Hm."))
    before = files(data)
    with pytest.raises(EngineError) as refused:
        save(data, done, fmt)
    said = refused.value.code, refused.value.reason, refused.value.message
    assert said == ("bad_request", "no_sound", t("parts.no_sound"))
    assert files(data) == before


def test_what_a_damaged_state_says_of_a_part_that_the_result_does_not_have_is_not_saved(data, done):
    retake(data, done, {2: "Dos."})
    state = test_retakes.state(data, done)
    texts = [part["text"] for part in record_of(done["path"])["segments"]]
    state["parts"] |= dict.fromkeys(["0", "02", str(len(texts) + 1)], state["parts"]["2"])
    results.write_json(test_retakes.folder_of(data, done) / "state.json", state)
    said = save(data, done)
    assert said["made_again"] == {"parts": 1, "of": len(texts)}
    assert [part["text"] for part in record_of(said["result"]["path"])["segments"]] == [texts[0], "Dos.", *texts[2:]]


def test_a_format_that_nothing_here_reads_anymore_is_refused(data, unreadable):
    assert refusal(data, unreadable) == ("not_ready", None)


@pytest.mark.parametrize("fmt", ["mp3", "ogg", "opus", "m4a"])
def test_a_part_of_a_lossy_file_is_saved_as_it_plays(data, fmt):
    done = test_part_play.made_as(data, fmt)
    retake(data, done, {2: "Dos."})
    played = pcm(test_part_play.play(data, done, (3, 1), (4, 1))["play"])
    path, record = saved(data, done)
    start = record["segments"][2]["samples"][0]
    assert np.array_equal(pcm(path)[start : start + len(played)], played)


@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_a_long_result_is_not_in_the_memory_as_a_whole(data, installed, monkeypatch, fmt):
    speaks = installed["omnivoice"].synthesize

    async def synthesize(text, lang, ref, params):
        if text != "Long.":
            return await speaks(text, lang, ref, params)
        au.write_wav(params.out_path, np.tile(test_part_play.tone(text), 800), au.OUT_SR)
        return params.out_path

    async def as_loud(*_):
        """The tone is, and to measure that of minutes takes seconds."""

    monkeypatch.setattr(installed["omnivoice"], "synthesize", synthesize)
    monkeypatch.setattr(tts, "one_loudness", as_loud)
    done = speak(data, text="Long.\nTwo.", output_format=fmt)[1]
    retake(data, done, {2: "Dos."})
    tracemalloc.start()
    try:
        path, _ = saved(data, done, fmt)
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert most < sf.info(path).frames  # bytes, half of what its samples take


def test_a_save_that_the_closing_engine_stops_leaves_nothing(data, taken, unchanged, monkeypatch):
    """The encoder of a long result can take minutes."""
    unchanged()

    async def run():
        srv = SimpleNamespace(at_work=asyncio.Event())
        aio.bind_loop(asyncio.get_running_loop())
        encoder_that_hangs(srv, monkeypatch)
        asked = {"path": str(taken["path"]), "sha256": taken["sha256"], "format": "mp3"}
        task = asyncio.create_task(parts.parts_save(speaking.Ctx(data.root), asked))
        await asyncio.wait_for(srv.at_work.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 8)

    asyncio.run(run())


def test_a_save_that_the_closing_engine_stops_between_two_stretches_leaves_nothing(data, taken, unchanged, monkeypatch):
    unchanged()
    stopped, take = threading.Event(), parts._new_take

    async def run():
        reading, loop = asyncio.Event(), asyncio.get_running_loop()

        def read(*args):
            if threading.current_thread() is not threading.main_thread() and args[2] == 3:
                loop.call_soon_threadsafe(reading.set)
                assert stopped.wait(10)
            return take(*args)

        monkeypatch.setattr(parts, "_new_take", read)
        asked = {"path": str(taken["path"]), "sha256": taken["sha256"], "format": "wav"}
        task = asyncio.create_task(parts.parts_save(speaking.Ctx(data.root), asked))
        await asyncio.wait_for(reading.wait(), 10)
        task.cancel()
        await asyncio.sleep(0.05)
        stopped.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 8)

    asyncio.run(run())


@pytest.fixture
def two_locks(monkeypatch, second):
    """The locks of the engine, by which `second` knows that a request waits."""
    monkeypatch.setattr(naming, "LOCK", test_takes.Lock(second.stopped.set))
    monkeypatch.setattr(parts, "_LOCKS", {})


def is_paired(data):
    """Every sound in the results folder has its record, and every record its sound."""
    names = test_takes.files(data.outputs)
    sounds = {name.removesuffix(".wav") for name in names if name.endswith(".wav")}
    return names == sorted([*(f"{stem}.wav" for stem in sounds), *(f"{stem}{results.SIDECAR}" for stem in sounds)])


@pytest.mark.usefixtures("two_locks")
@pytest.mark.parametrize("which", [".wav", results.SIDECAR])
@pytest.mark.parametrize("moment", MOMENTS)
def test_a_deletion_of_the_new_name_takes_all_of_the_new_result_or_comes_before_it(
    data, taken, monkeypatch, second, moment, which
):
    names, name = [], naming.take
    monkeypatch.setattr(naming, "take", lambda data: names.append(name(data)) or names[-1])
    at(monkeypatch, moment, lambda: second.comes(lambda: test_takes.delete(data, data.outputs / (names[-1] + which))))
    path = save(data, taken)["result"]["path"]
    second.end()
    assert path.stem == names[-1]
    assert is_paired(data)
    assert path.is_file() == (moment == "while the sound is made")


@pytest.mark.usefixtures("two_locks")
@pytest.mark.parametrize("moment", MOMENTS)
def test_a_deletion_of_the_first_result_leaves_all_of_the_new_one_or_nothing(data, taken, monkeypatch, second, moment):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    at(monkeypatch, moment, lambda: second.comes(lambda: test_takes.delete(data, taken["path"])))
    if moment == "while the sound is made":
        assert refusal(data, taken) == test_takes.GONE
    else:
        assert save(data, taken)["result"]["path"].is_file()
    second.end()
    assert (taken["path"].exists(), is_paired(data), list(data.takes.iterdir())) == (False, True, [])
    assert len(results.list_results(data)["results"]) == (1 if moment == "while the sound is made" else 2)
