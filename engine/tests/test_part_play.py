"""The sound of parts of a Speak result: one take, or a run of them."""

import errno
import json
import os
import threading
import zlib
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import test_result_settings as speaking
import test_retakes
import test_takes
from mimvox_engine import audio_util as au
from mimvox_engine import licensing, media, parts, results
from mimvox_engine.backends.even import LEVEL
from mimvox_engine.registry import EngineError
from test_parts import LICENSED, NUMBER, PERSONAL, rerecord, set_to, silence, wanted, when_hashed
from test_path_faults import talk
from test_result_settings import speak
from test_takes import posix

data, installed, pipes = speaking.data, speaking.installed, test_takes.pipes


TEXT = "One.\nTwo. [slow] Three.\nFour."
NEAR = 500  # 16-bit steps: libsndfile's Ogg, encoded twice, comes to 313; the tone of another text to 3700


def tone(text):
    """The sound of a text: each has a pitch and a length of its own, up to its ends the loudness that Speak gives."""
    of = zlib.crc32(text.encode())
    at = np.arange(6000 + of % 5000) / au.OUT_SR
    return 2**0.5 * 10 ** (LEVEL / 20) * np.cos(2 * np.pi * (300 + of % 700) * at).astype(np.float32)


def speak_in_tones(monkeypatch, models):
    async def synthesize(text, _lang, _ref, params):
        au.write_wav(params.out_path, tone(text), au.OUT_SR)
        return params.out_path

    monkeypatch.setattr(models["omnivoice"], "synthesize", synthesize)


@pytest.fixture(autouse=True)
def tones(monkeypatch, installed):
    speak_in_tones(monkeypatch, installed)


@speaking.once
def four_parts(data, models, monkeypatch):
    speak_in_tones(monkeypatch, models)
    return speak(data, text=TEXT)[1]


@pytest.fixture
def done(data, four_parts):
    """The `tts.done` of a result of four parts; the pause after the second one is shorter than the others."""
    return speaking.copied(data, four_parts)


def pcm(path):
    samples, rate = sf.read(path, dtype="int16")
    assert (rate, samples.ndim) == (au.OUT_SR, 1)
    return samples


def place(done, part):
    """Where a part is in the sound of its result."""
    record = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
    return record["segments"][part - 1]["samples"]


def play(data, done, *run):
    """The answer for these parts, each with the number of its take."""
    asked = [{"part": part, "take": take} for part, take in run]
    return test_takes.answer(parts.parts_play, data, done, parts=asked)


def test_the_original_take_of_a_part_plays_as_the_result_has_it(data, done):
    (start, end), whole = place(done, 3), pcm(done["path"])
    assert np.array_equal(pcm(play(data, done, (3, 1))["play"]), whole[start:end])


@pytest.mark.parametrize("run", [(2, 3), (1, 2, 3, 4)], ids=str)
def test_the_parts_of_a_run_play_with_the_pauses_of_the_result(data, done, run):
    start, end, whole = place(done, run[0])[0], place(done, run[-1])[1], pcm(done["path"])
    assert np.array_equal(pcm(play(data, done, *((part, 1) for part in run))["play"]), whole[start:end])


ALL = ((1, 1), (2, 1), (3, 1), (4, 1))


def test_all_original_takes_play_from_the_file_of_a_wav_result(data, done):
    answer = play(data, done, *ALL)
    assert (answer["play"], tracks(data)) == (str(done["path"]), [])
    places = [[round(at / au.OUT_SR, 3) for at in place(done, part)] for part, _ in ALL]
    assert [[said["start"], said["end"]] for said in answer["times"]] == places


def test_all_original_takes_of_a_result_in_another_format_play_from_a_wav(data):
    answer = play(data, made_as(data, "flac"), *ALL)
    assert answer["play"] in tracks(data)


@pytest.mark.parametrize(
    ("part", "later", "shorter"), [(1, 2000, 0), (4, 0, 2000)], ids=["before the first part", "after the last"]
)
def test_what_is_beside_the_parts_in_the_file_of_a_result_does_not_play(data, done, part, later, shorter):
    start, end = place(done, part)
    rerecord(data, set_to([start + later, end - shorter], "segments", part - 1, "samples"))
    heard, whole = pcm(play(data, done, *ALL)["play"]), pcm(done["path"])
    assert np.array_equal(heard, whole[place(done, 1)[0] : place(done, 4)[1]])


def test_the_file_of_a_result_that_played_stays(data, taken):
    """Only what `parts.play` made goes."""
    play(data, taken, *ALL)
    before = [play(data, taken, (2, take))["play"] for take in (2, 3)]
    play(data, taken, *ALL)
    assert tracks(data) == sorted(before)
    for _ in range(3):
        play(data, taken, (2, 2))
    assert taken["path"].is_file()


@speaking.once
def four_parts_and_takes(data, models, monkeypatch):
    speak_in_tones(monkeypatch, models)
    done = speak(data, text=TEXT)[1]
    asked = (("a1", 2, "Dos, dos."), ("a2", 2, "Due."), ("a3", 3, "Tres."))
    test_retakes.make(data, done, *(wanted(id=i, part=part, text=text) for i, part, text in asked))
    return done


@pytest.fixture
def taken(data, four_parts_and_takes):
    """`done`, whose part 2 has the takes 2 and 3 and whose part 3 has take 2, all longer or shorter than the first."""
    return speaking.copied(data, four_parts_and_takes)


def file_of(data, done, part, take):
    """The WAV in which the engine keeps a new take."""
    kept = test_retakes.state(data, done)["parts"][str(part)]["takes"]
    return test_retakes.folder_of(data, done) / next(one["file"] for one in kept if one["take"] == take)


@pytest.mark.parametrize("take", [2, 3])
def test_a_new_take_plays_by_itself_also_when_another_one_is_chosen(data, taken, take):
    assert np.array_equal(pcm(play(data, taken, (2, take))["play"]), pcm(file_of(data, taken, 2, take)))


def pause_after(done, part):
    return np.zeros(place(done, part + 1)[0] - place(done, part)[1], np.int16)


@pytest.mark.parametrize(
    "takes",
    [
        pytest.param((1, 2, 1, 1), id="one between original ones"),
        pytest.param((1, 3, 2, 1), id="two beside each other"),
        pytest.param((1, 1, 2), id="the last one"),
    ],
)
def test_a_new_take_plays_in_its_place_between_the_pauses_of_the_result(data, taken, takes):
    run, whole, heard = list(enumerate(takes, 1)), pcm(taken["path"]), []
    for part, take in run:
        original = whole[slice(*place(taken, part))]
        heard += [original if take == 1 else pcm(file_of(data, taken, part, take))]
        heard += [pause_after(taken, part)] if part < len(run) else []
    assert np.array_equal(pcm(play(data, taken, *run)["play"]), np.concatenate(heard))


def sounds_in(answer, sounds):
    """What is in the WAV at each of the times, which are rounded to a thousandth of a second: of what lies so near, the
    stretch that is most like the one of ``sounds``."""
    track = pcm(answer["play"])
    for said, sound in zip(answer["times"], sounds, strict=True):
        start, end = (round(said[key] * au.OUT_SR) for key in ("start", "end"))
        assert abs(end - start - len(sound)) <= 45, said
        near = [track[at : at + len(sound)] for at in range(max(0, start - 45), start + 45)]
        yield min(
            near,
            key=lambda heard: np.abs(heard - sound.astype(np.float32)).mean() if len(heard) == len(sound) else np.inf,
        )


def test_the_answer_says_where_each_take_is_in_the_sound(data, taken):
    answer = play(data, taken, (2, 3), (3, 1), (4, 1))
    whole = pcm(taken["path"])
    sounds = [pcm(file_of(data, taken, 2, 3)), *(whole[slice(*place(taken, part))] for part in (3, 4))]
    assert [(said["part"], said["take"]) for said in answer["times"]] == [(2, 3), (3, 1), (4, 1)]
    for heard, sound in zip(sounds_in(answer, sounds), sounds, strict=True):
        assert np.array_equal(heard, sound)


def test_the_app_gets_the_path_of_the_sound(data, done):
    asked = {"path": str(done["path"]), "sha256": done["sha256"], "parts": [{"part": 1, "take": 1}]}
    answer, _ = talk(data.root, "parts.play", asked)
    assert [answer["result"]["play"]] == [str(track) for track in tracks(data)]


def test_there_is_no_pause_around_a_run(data, taken):
    answer = play(data, taken, (2, 3), (3, 2))
    length = round(len(pcm(answer["play"])) / au.OUT_SR, 3)
    assert (answer["times"][0]["start"], answer["times"][-1]["end"]) == (0, length)


def test_the_answer_says_of_the_result_what_every_one_says(data, taken):
    """Only the sound and the times are its own."""
    said = test_takes.uncounted(play(data, taken, (2, 2)))
    del said["play"], said["times"]
    assert said == test_retakes.mark_played(data, taken, 2)


def refusal(data, done, *run):
    with pytest.raises(EngineError) as refused:
        play(data, done, *run)
    return refused.value.code, refused.value.reason


def one(**changed):
    return {"part": 2, "take": 1, **changed}


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param(None, id="no list"),
        pytest.param([], id="no part"),
        pytest.param({"part": 2, "take": 1}, id="no list, a part"),
        pytest.param([2], id="a number"),
        pytest.param([{"take": 1}], id="no part named"),
        pytest.param([{"part": 2}], id="no take named"),
        pytest.param([one(part="2")], id="part as text"),
        pytest.param([one(part=True)], id="part as a truth value"),
        pytest.param([one(part=0)], id="part before the first"),
        pytest.param([one(part=5)], id="part after the last"),
        pytest.param([one(take="1")], id="take as text"),
        pytest.param([one(take=True)], id="take as a truth value"),
        pytest.param([one(take=0)], id="take before the original one"),
        pytest.param([one(), one(part=4)], id="a gap"),
        pytest.param([one(part=3), one()], id="backwards"),
        pytest.param([one(), one(take=2)], id="one part twice"),
        pytest.param([one(part=4), one(part=5)], id="a run past the last"),
    ],
)
def test_a_request_whose_parts_are_no_run_of_the_result_is_refused(data, taken, asked):
    assert test_takes.refusal(parts.parts_play, data, taken, parts=asked) == test_takes.BAD


def cut_short(path):
    path.write_bytes(path.read_bytes()[:-2])


def folder_in_its_place(path):
    path.unlink()
    path.mkdir()


GONE, CHANGED = ("not_found", "take_gone"), ("bad_request", "take_changed")


@pytest.mark.parametrize("run", [((2, 2),), ((1, 1), (2, 2), (3, 2))], ids=["alone", "in a run"])
@pytest.mark.parametrize(
    ("happens", "says"),
    [
        pytest.param(Path.unlink, GONE, id="gone"),
        pytest.param(cut_short, CHANGED, id="cut short"),
        pytest.param(silence, CHANGED, id="another sound of the same length"),
        pytest.param(lambda path: path.write_bytes(b""), CHANGED, id="empty"),
        pytest.param(folder_in_its_place, CHANGED, id="a folder"),
    ],
)
def test_nothing_plays_in_the_place_of_a_take_whose_sound_is_lost(data, taken, run, happens, says):
    happens(file_of(data, taken, 2, 2))
    assert refusal(data, taken, *run) == says


@pytest.mark.parametrize("asked", [(2, 4), (1, 2), (2, 2**70)], ids=["not made yet", "of another part", "too large"])
def test_nothing_plays_in_the_place_of_a_take_that_the_part_does_not_have(data, taken, asked):
    assert refusal(data, taken, asked) == GONE


def test_a_refusal_for_a_lost_sound_names_the_part_with_its_take(data, taken):
    file_of(data, taken, 3, 2).unlink()
    with pytest.raises(EngineError, match="take 2 of part 3"):
        play(data, taken, (2, 3), (3, 2))


@posix
@pytest.mark.parametrize("put", [test_takes.linked, test_takes.pipe], ids=["link", "pipe"])
def test_what_has_the_place_of_the_sound_of_a_take_is_not_read(data, taken, tmp_path, pipes, put):
    file = file_of(data, taken, 2, 2)
    put(file, tmp_path / "aside.wav")
    pipes.append(file)
    assert refusal(data, taken, (2, 2)) == CHANGED


def tracks(data):
    return sorted((data.tmp / "play").glob("*"))


def test_a_refused_request_leaves_no_sound_where_other_programs_get_it(data, taken):
    file_of(data, taken, 3, 2).unlink()
    refusal(data, taken, (2, 2), (3, 2))
    assert tracks(data) == []


def test_the_original_takes_play_while_what_is_kept_cannot_be_read(data, taken, monkeypatch):
    """The result opens then too, without its new takes."""
    test_takes.deny_reading(monkeypatch, test_takes.state_of(data, taken), test_takes.DENIED)
    answer = play(data, taken, (2, 1))
    assert (answer["takes"], len(pcm(answer["play"])) > 0) == (0, True)


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        pytest.param(Path.unlink, ("not_found", "result_gone"), id="gone"),
        pytest.param(silence, ("bad_request", "result_changed"), id="another sound of the same length"),
        pytest.param(lambda path: path.write_bytes(b""), ("bad_request", "result_changed"), id="empty"),
    ],
)
@pytest.mark.parametrize("run", [ALL[:1], ALL], ids=["alone", "all parts"])
def test_no_other_sound_plays_when_the_file_of_the_result_is_replaced_meanwhile(
    data, done, monkeypatch, run, happens, says
):
    speak(data)  # or the results folder would hold no file, as when its drive is away
    when_hashed(monkeypatch, done["path"], lambda: happens(done["path"]))
    assert refusal(data, done, *run) == says


def test_what_is_kept_for_a_newer_result_of_the_name_stays_when_the_older_one_is_played(data, done, monkeypatch):
    newer = []

    def takes_the_name():
        newer.append(test_takes.another_of_its_name(data, done))
        test_takes.note(data, newer[0], 1, {"text": "Cuatro."})

    with monkeypatch.context() as patched:
        when_hashed(patched, done["path"], takes_the_name)
        assert refusal(data, done, (1, 1)) == ("bad_request", "result_changed")
    assert test_takes.kept(data, newer[0]) == [{"part": 1, "edit": {"text": "Cuatro."}}]


def made_as(data, fmt):
    """A result in a file of this format, as this computer makes it."""
    if fmt not in media.formats()["export"]:
        pytest.skip(f"needs ffmpeg for {fmt}")
    done = speak(data, text=TEXT, output_format=fmt)[1]
    assert done["path"].suffix == f".{fmt}"
    return done


@pytest.mark.parametrize("fmt", ["wav", "flac", "aiff", "mp3", "ogg", "opus", "m4a"])
def test_every_part_of_a_file_of_any_format_plays_from_its_first_sample_to_its_last(data, fmt):
    done = made_as(data, fmt)
    sounds = [32768 * tone(text) for text in ("Two.", "Three.", "Four.")]
    answer = play(data, done, *((part, 1) for part in (2, 3, 4)))
    for heard, sound in zip(sounds_in(answer, sounds), sounds, strict=True):
        for stretch in (slice(None), slice(0, 441), slice(-441, None)):
            assert np.abs(heard[stretch] - sound[stretch]).mean() < NEAR, stretch


def test_what_a_codec_spreads_beyond_the_end_of_an_original_take_is_not_cut_off(data):
    done = made_as(data, "ogg")
    test_retakes.make(data, done, wanted(part=2, text="Dos."))
    alone, answer = pcm(play(data, done, (1, 1))["play"]), play(data, done, (1, 1), (2, 2))
    assert np.any(pcm(answer["play"])[len(alone) :][:20])


@pytest.fixture
def unreadable(data, taken, monkeypatch):
    """`taken` in a format that nothing here reads, as M4A once ffmpeg was removed."""
    monkeypatch.setattr(media, "ffmpeg_path", lambda: None)
    taken["path"].write_bytes(b"no sound")
    sha256 = results.sha256(taken["path"])
    rerecord(data, set_to(sha256, "sha256"))
    test_retakes.change(data, taken, sha256=sha256)
    return {**taken, "sha256": sha256}


def lengths(data, done):
    """How long the new takes are, as opened parts tell it."""
    state = test_takes.answer(parts.parts_open, data, done)["state"]
    return {(part["part"], take["take"]): take.get("duration_s") for part in state for take in part["takes"]}


def test_a_new_take_is_as_long_as_it_plays(data, taken):
    assert lengths(data, taken) == {
        take: play(data, taken, take)["times"][0]["end"] for take in ((2, 2), (2, 3), (3, 2))
    }


def test_the_pauses_between_the_pieces_of_a_take_belong_to_its_length(data, done):
    test_retakes.make(data, done, wanted(part=2, text="Dos.\n\nOtro."))
    assert lengths(data, done) == {(2, 2): round(len(pcm(file_of(data, done, 2, 2))) / au.OUT_SR, 3)}


def test_the_length_of_a_take_is_told_without_its_sound(data, taken):
    before = lengths(data, taken)
    file_of(data, taken, 2, 3).unlink()
    assert lengths(data, taken) == before


def test_an_original_take_in_a_format_that_nothing_here_reads_is_refused(data, unreadable):
    assert refusal(data, unreadable, (1, 1)) == ("not_ready", None)


@pytest.mark.parametrize("run", [[(2, 2)], [(2, 3), (3, 2)]], ids=["alone", "in a run"])
def test_new_takes_play_when_nothing_here_reads_the_format_of_the_result(data, unreadable, run):
    heard = [pcm(file_of(data, unreadable, *take)) for take in run]
    if len(run) > 1:
        heard.insert(1, pause_after(unreadable, 2))
    assert np.array_equal(pcm(play(data, unreadable, *run)["play"]), np.concatenate(heard))


def last_part_at(data, done, start, end):
    """The record says that the last part begins and ends so many samples after the end of the file."""
    whole = place(done, 4)[1]
    rerecord(data, set_to([whole + start, whole + end], "segments", 3, "samples"))


NOT_WHOLE = ("bad_request", "no_record")


@pytest.mark.parametrize("run", [(4,), (1, 2, 3, 4)], ids=["alone", "in a run"])
@pytest.mark.parametrize(
    ("fmt", "start", "end"),
    [
        pytest.param("wav", 0, 100, id="nothing of it"),
        pytest.param("wav", -6000, 1, id="all but a sample"),
        pytest.param("flac", -6000, 1, id="all but a sample, FLAC"),
        pytest.param("aiff", -6000, 1, id="all but a sample, AIFF"),
        pytest.param("wav", -6000, 10**12, id="far less"),
    ],
)
def test_a_part_that_the_file_does_not_have_as_the_record_says_does_not_play(data, fmt, start, end, run):
    done = made_as(data, fmt)
    last_part_at(data, done, start, end)
    assert refusal(data, done, *((part, 1) for part in run)) == NOT_WHOLE


def test_what_a_decoder_loses_at_the_end_of_a_lossy_file_does_not_stop_its_last_part(data):
    """Measured: ffmpeg loses up to 128 samples of an OGG."""
    done = made_as(data, "ogg")
    last_part_at(data, done, -6000, 128)
    assert len(pcm(play(data, done, (4, 1))["play"])) == 6000


@pytest.mark.parametrize("run", [(4,), (3, 4)], ids=["alone", "in a run"])
@pytest.mark.parametrize(("start", "end"), [(0, 100), (-6000, 10**12)], ids=["nothing of it", "far less"])
def test_a_part_that_a_lossy_file_does_not_have_does_not_play(data, start, end, run):
    done = made_as(data, "ogg")
    last_part_at(data, done, start, end)
    assert refusal(data, done, *((part, 1) for part in run)) == NOT_WHOLE


@pytest.fixture
def speechless(data, monkeypatch, installed):
    """The `tts.done` of a result of three parts. The model answered the text of the second one without any sound, as
    OmniVoice does when it cuts away the silence of a sentence that is all silence."""

    async def synthesize(text, _lang, _ref, params):
        au.write_wav(params.out_path, tone(text)[: 0 if text == "Hm." else None], au.OUT_SR)
        return params.out_path

    monkeypatch.setattr(installed["omnivoice"], "synthesize", synthesize)
    done = speak(data, text="One.\nHm.\nThree.")[1]
    start, end = place(done, 2)
    assert start == end
    return done


@pytest.mark.parametrize("run", [(1, 2), (2, 3), (1, 2, 3)], ids=str)
def test_the_parts_beside_one_without_a_sound_play(data, speechless, run):
    start, end, whole = place(speechless, run[0])[0], place(speechless, run[-1])[1], pcm(speechless["path"])
    assert np.array_equal(pcm(play(data, speechless, *((part, 1) for part in run))["play"]), whole[start:end])


def test_a_part_without_a_sound_does_not_play_by_itself(data, speechless):
    with pytest.raises(EngineError, match="take 1 of part 2") as refused:
        play(data, speechless, (2, 1))
    assert (refused.value.code, refused.value.reason) == NOT_WHOLE


def test_a_result_without_any_sound_does_not_play(data, speechless):
    mute = speak(data, text="Hm.")[1]
    assert refusal(data, mute, (1, 1)) == NOT_WHOLE


def test_a_new_take_without_a_sound_does_not_play_by_itself(data, speechless):
    test_retakes.make(data, speechless, wanted(part=1, text="Hm."))
    assert refusal(data, speechless, (1, 2)) == GONE


OTHER = 11


@pytest.mark.parametrize(
    ("run", "licenses"),
    [
        pytest.param([(1, 1)], [NUMBER], id="an original one"),
        pytest.param([(2, 2)], [OTHER], id="a new one"),
        pytest.param([(2, 3)], [], id="a personal one"),
        pytest.param([(1, 1), (2, 2)], [OTHER, NUMBER], id="two licenses"),
        pytest.param([(2, 2), (3, 2)], [OTHER], id="only new ones in a run"),
        pytest.param([(1, 1), (2, 3)], [], id="a personal one in a run"),
    ],
)
def test_the_sound_has_the_tag_of_all_its_takes(data, taken, run, licenses):
    """Other programs get it from `GET /files`, and Commercial mode goes by the tag of a file."""
    retag(data, taken, LICENSED, licensing.label(NUMBER))
    for part, take, number in ((2, 2, OTHER), (2, 3, 0), (3, 2, OTHER)):
        retag_take(data, taken, part, take, au.ai_tag(number), licensing.label(number) if number else None)
    assert tag_of(play(data, taken, *run)) == au.ai_tag(licenses)


def tag_of(answer):
    with sf.SoundFile(answer["play"]) as track:
        return track.comment


def retag_take(data, done, part, take, tag, recorded):
    """The WAV of a new take gets this tag, and the state names this license for it."""
    file = file_of(data, done, part, take)
    au.write_wav(file, pcm(file), au.OUT_SR, ai_generated=tag)
    kept = test_retakes.state(data, done)["parts"]
    told = next(one for one in kept[str(part)]["takes"] if one["take"] == take)
    told.update(licence=recorded, sha256=results.sha256(file))
    test_retakes.change(data, done, parts=kept, sha256=done["sha256"])


@pytest.mark.parametrize(
    ("tag", "recorded", "licenses"),
    [
        pytest.param(PERSONAL, licensing.label(OTHER), [], id="a personal file"),
        pytest.param(au.ai_tag(OTHER), None, [], id="recorded as personal"),
        pytest.param(False, licensing.label(OTHER), [], id="a file without a tag"),
        pytest.param(LICENSED, licensing.label(OTHER), [], id="another license in the file"),
    ],
)
def test_the_sound_claims_no_license_that_a_new_take_does_not_have_for_sure(data, taken, tag, recorded, licenses):
    retag_take(data, taken, 2, 2, tag, recorded)
    assert tag_of(play(data, taken, (2, 2))) == au.ai_tag(licenses)


def test_the_sound_of_a_result_with_a_personal_tag_is_personal_whatever_its_record_says(data, taken):
    retag(data, taken, PERSONAL, licensing.label(NUMBER))
    assert tag_of(play(data, taken, (1, 1))) == PERSONAL


def retag(data, done, tag, recorded):
    """The file of a result gets this tag, and its record names this license."""
    au.write_wav(done["path"], pcm(done["path"]), au.OUT_SR, ai_generated=tag)
    done["sha256"] = results.sha256(done["path"])
    rerecord(data, lambda record: record.update(licence=recorded, sha256=done["sha256"]), done["path"].stem)


def test_the_sounds_of_the_last_two_requests_stay(data, taken):
    """Of two requests at once either can end first, and the app may not have opened the other sound yet."""
    first, second, third = (play(data, taken, (2, take))["play"] for take in (2, 2, 3))
    assert first not in (second, third)  # the player can still read the old file
    assert tracks(data) == sorted([second, third])


def test_the_sound_of_the_request_before_stays_when_the_next_one_is_refused(data, taken):
    before = play(data, taken, (2, 2))["play"]
    refusal(data, taken, (2, 9))
    assert tracks(data) == [before]


def test_the_playback_wav_of_a_result_stays(data, taken):
    other = data.tmp / "play" / "20261113_141500.wav"
    speaking.sound(other, 0.1)
    track = play(data, taken, (2, 2))["play"]
    assert tracks(data) == sorted([other, track])


def test_a_sound_that_the_app_still_reads_on_windows_goes_with_a_later_request(data, taken, monkeypatch):
    held, unlink = play(data, taken, (2, 2))["play"], os.unlink

    def refused(path, *args, **kwargs):
        if Path(path) == held:
            raise PermissionError(errno.EACCES, "The process cannot access the file", str(path))
        unlink(path, *args, **kwargs)

    with monkeypatch.context() as open_elsewhere:
        open_elsewhere.setattr(os, "unlink", refused)
        then = [play(data, taken, (2, 3))["play"] for _ in range(2)]
    assert tracks(data) == sorted([held, *then])
    last = play(data, taken, (3, 2))["play"]
    assert tracks(data) == sorted([then[1], last])


def test_a_sound_that_an_earlier_engine_could_not_delete_goes(data, taken):
    left = data.tmp / "play" / f"parts-{'0a' * 8}.wav"
    speaking.sound(left, 0.1)
    track = play(data, taken, (2, 2))["play"]
    assert tracks(data) == [track]


def test_which_sounds_are_the_last_two_goes_by_when_each_was_made(data, taken, monkeypatch):
    """The first one to come can take the longest."""
    others = []

    def come():
        if not others:
            others.append(None)
            others[:] = [play(data, taken, (3, 2))["play"] for _ in range(2)]

    when_hashed(monkeypatch, taken["path"], come)
    slow = play(data, taken, (2, 2))["play"]
    assert tracks(data) == sorted([others[1], slow])


def test_no_other_request_deletes_a_sound_that_was_just_written(data, taken, monkeypatch):
    play(data, taken, (2, 2))
    write, answers = au.write_wav, []
    other = threading.Thread(target=lambda: answers.append(play(data, taken, (3, 2))["play"]))

    def written(path, *args, **kwargs):
        write(path, *args, **kwargs)
        if threading.current_thread() is not other:
            other.start()
            other.join(0.5)

    monkeypatch.setattr(au, "write_wav", written)
    mine = play(data, taken, (2, 3))["play"]
    other.join()
    assert tracks(data) == sorted([mine, *answers])


def test_no_part_of_a_sound_that_does_not_fit_on_the_disk_stays(data, taken, monkeypatch):
    before = play(data, taken, (2, 2))["play"]

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(sf.SoundFile, "write", full)
    with pytest.raises(OSError, match="No space left"):
        play(data, taken, (2, 3))
    assert tracks(data) == [before]
