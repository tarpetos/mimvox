import asyncio
import hashlib
import itertools
import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from mimvox_engine import accent, ahead, backends, config, lanes, results, rvc, tts, voices, watermark, zsvc
from mimvox_engine import audio_util as au
from mimvox_engine.registry import EngineError


class Model(backends.TtsBackend):
    def __init__(self, name):
        self.name = self.label = name
        self.languages = frozenset({"uk"} if name == "holos" else {"en", "nl", "uk"})
        self.there = True
        self.heard = []

    def available(self):
        return self.there

    async def synthesize(self, text, lang, ref, params):
        self.heard.append((Path(ref), params.reference_text))
        pitched(params.out_path, MODEL_HZ)
        return params.out_path


# Each one's sound has its own pitch, which tells whose sound a result holds: Speak gives all the same loudness.
MODEL_HZ, RVC_HZ, ZERO_SHOT_HZ, HELPER_HZ = 200, 300, 400, 500


def sound(path, level):
    au.write_wav(path, np.full(au.OUT_SR // 10, level, np.float32), au.OUT_SR)


def pitched(path, hz):
    """No sample of it is 0."""
    at = np.arange(au.OUT_SR // 10) / au.OUT_SR
    au.write_wav(path, (0.09 + 0.05 * np.cos(2 * np.pi * hz * at)).astype(np.float32), au.OUT_SR)


def pitch_of(path):
    x, sr = au.read_mono(path)
    return np.abs(np.fft.rfft(x - x.mean())).argmax() * sr / len(x)


class Process:
    """A converter's worker process, where its model is."""

    def __init__(self, hz):
        self.hz, self.asked, self.on_release = hz, [], []

    def alive(self):
        return True

    async def call(self, op, params, **_kwargs):
        self.asked.append((op, params))
        pitched(params["out"], self.hz)
        return {}


class Ctx:
    ids = itertools.count(1)  # no two jobs of an engine have the same

    def __init__(self, root):
        self.data_dir, self.runtime, self.events, self.jobs = str(root), {}, [], []

    def start_job(self, body):
        self.jobs.append(body)
        return f"job-{next(self.ids)}"

    def emit(self, event, data, job=None):
        self.events.append((event, data))


def new_data(root):
    data = config.DataDir(root)
    data.ensure()
    data.reference("v").parent.mkdir(parents=True)
    data.reference("v").with_name("voice.json").write_text('{"id": "v", "name": "V", "language": "en"}', "utf-8")
    au.write_wav(data.reference("v"), np.zeros(au.OUT_SR, np.float32), au.OUT_SR)
    return data


@pytest.fixture
def data(tmp_path):
    return new_data(tmp_path / "data")


def install(monkeypatch):
    found = {name: Model(name) for name in ("holos", "omnivoice")}
    monkeypatch.setattr(backends, "all_backends", lambda: list(found.values()))
    monkeypatch.setattr(tts, "_ACTIVE", [None])
    monkeypatch.setattr(tts, "_RVC_STATUS", ["ready"])
    monkeypatch.setattr(tts.rvc, "get", lambda _runtime: None)
    monkeypatch.setattr(tts.zsvc, "get", lambda *_: None)
    for converter in (rvc, zsvc):
        monkeypatch.setattr(converter, "available", lambda *at, get=converter: get.get(*at) is not None)
    monkeypatch.setattr(accent, "_F0_CACHE", {})
    measure_pitch(monkeypatch)
    return found


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    return install(monkeypatch)


def measure_pitch(monkeypatch, meanwhile=lambda: None):
    """The pitch librosa gives: nearer to the female native clip than to the male one, which an unknown pitch gets."""

    def pyin(_y, **_kwargs):
        meanwhile()
        f0 = np.full(100, 210.0)
        return f0, np.full(100, True), f0

    monkeypatch.setitem(sys.modules, "librosa", SimpleNamespace(pyin=pyin))


def train(data, monkeypatch):
    """A trained voice; returns the process that RVC runs in."""
    pth = data.rvc_model("v")[0]
    pth.parent.mkdir(parents=True, exist_ok=True)
    pth.touch()
    worker, process = rvc.RvcWorker("python", "applio"), Process(RVC_HZ)
    worker.client = process
    monkeypatch.setattr(tts.rvc, "get", lambda _runtime: worker)
    return process


def install_zero_shot(monkeypatch):
    """Returns the process that the zero-shot converter runs in."""
    process = Process(ZERO_SHOT_HZ)
    worker = zsvc.ZsvcWorker("model", lambda: process)
    monkeypatch.setattr(tts.zsvc, "get", lambda *_: worker)
    return process


def speak(data, **params):
    """The record of the result that ``tts.generate`` with ``params`` leaves, and its ``tts.done``."""
    ctx = Ctx(data.root)

    async def run():
        answer = await tts.tts_generate(ctx, {"text": "Hello.", "voice_id": "v", "output_format": "wav", **params})
        await ctx.jobs[0](answer["job"])

    asyncio.run(run())
    event, done = ctx.events[-1]
    assert event == "tts.done", done
    return json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8")), done


def leave_words_out(monkeypatch, models, *texts, only=None):
    """The speech of these texts is too short for them, also after more tries. `only`: the number of the one that
    is, in the order they are spoken in, from 1."""
    synthesize, times = models["omnivoice"].synthesize, itertools.count(1)

    async def short(text, *args):
        if text in texts and only in (None, next(times)):
            backends.may_lack_words(text)
        return await synthesize(text, *args)

    monkeypatch.setattr(models["omnivoice"], "synthesize", short)


def once(make):
    """A fixture for all tests: a data folder and the `tts.done` that `make` returns for it. It is made before the first
    test that uses it patches anything."""

    async def unmarked(_path):
        pass

    @pytest.fixture(scope="session")
    def made(tmp_path_factory):
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(watermark, "mark", unmarked)
            models, data = install(patched), new_data(tmp_path_factory.mktemp("once"))
            return data, make(data, models, patched)

    return made


def copied(data, made):
    """The `tts.done` of a copy in ``data`` of a result that `once` made, with its takes."""
    theirs, done = made
    for folder, own in ((theirs.outputs, data.outputs), (theirs.takes, data.takes)):
        if folder.is_dir():
            shutil.copytree(folder, own, dirs_exist_ok=True)
    path = data.outputs / done["path"].name
    record = json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))
    results.write_json(results.sidecar_path(path), {**record, "path": str(path)})
    return {**done, "path": path, "path_play": path}


def test_the_record_holds_the_settings_of_the_request(data):
    record, _ = speak(data, speed=0.9, expressiveness=0.6, quality="fast", voice_match=0.7)
    assert record["settings"] == {
        "model": "omnivoice",
        "speed": 0.9,
        "expressiveness": 0.6,
        "quality": "fast",
        "voice_match": 0.7,
        "accent": "own",
        "native_voice": None,
        "converter": None,
        "index_rate": None,
    }


def test_auto_is_recorded_as_the_model_that_spoke(data):
    record, _ = speak(data, model="auto")
    assert record["settings"]["model"] == "omnivoice"


def test_ukrainian_that_omnivoice_reads_without_holos_is_recorded_as_omnivoice(data, installed):
    installed["holos"].there = False
    record, _ = speak(data, language="uk")
    assert record["settings"]["model"] == "omnivoice"


def test_holos_reading_in_the_place_of_a_chosen_omnivoice_is_recorded(data):
    record, _ = speak(data, language="uk", model="omnivoice")
    assert record["settings"]["model"] == "holos"


@pytest.mark.parametrize("missing", ["converter", "clips"])
def test_a_missing_accent_is_recorded_as_the_voices_own(data, monkeypatch, installed, native_dir, missing):
    if missing == "clips":
        install_zero_shot(monkeypatch)
        for clip in native_dir.glob("*.wav"):
            clip.unlink()
    record, _ = speak(data, accent="native-us", native_voice="female")
    used = {key: record["settings"][key] for key in ("accent", "native_voice", "converter")}
    assert used == {"accent": "own", "native_voice": None, "converter": None}
    assert installed["omnivoice"].heard == [(data.reference("v"), None)]


def test_the_native_clip_that_auto_chose_is_recorded(data, monkeypatch):
    install_zero_shot(monkeypatch)
    record, _ = speak(data, accent="native-us", native_voice="auto")
    used = {key: record["settings"][key] for key in ("accent", "native_voice", "converter")}
    assert used == {"accent": "native-us", "native_voice": "female", "converter": "zero-shot"}


def test_the_native_clip_that_spoke_for_a_missing_one_is_recorded(data, monkeypatch, installed, native_dir):
    install_zero_shot(monkeypatch)
    (native_dir / "en-us-female.wav").unlink()
    record, _ = speak(data, accent="native-us", native_voice="female")
    assert record["settings"]["native_voice"] == "male"
    assert [clip for clip, _ in installed["omnivoice"].heard] == [native_dir / "en-us-male.wav"]


@pytest.mark.parametrize(
    ("converter", "asked", "gender"),
    [
        pytest.param(install_zero_shot, "auto", "female", id="zero-shot-auto"),
        pytest.param(install_zero_shot, "male", "male", id="zero-shot-male"),
        pytest.param(None, "auto", "female", id="rvc-auto"),
    ],
)
def test_the_speech_model_gets_the_native_clip_with_its_transcript(
    data, monkeypatch, installed, converter, asked, gender
):
    if converter:
        converter(monkeypatch)
    else:
        train(data, monkeypatch)
    speak(data, accent="native-us", native_voice=asked)
    clip = accent.native_refs()[gender]
    assert installed["omnivoice"].heard == [(clip.path, clip.text)]


@pytest.mark.parametrize("trained", [False, True])
def test_the_speech_model_gets_the_users_clip_without_a_native_accent(data, monkeypatch, installed, trained):
    if trained:
        train(data, monkeypatch)
    speak(data)
    assert installed["omnivoice"].heard == [(data.reference("v"), None)]


@pytest.mark.parametrize(("voice_match", "converter", "runs"), [(1.0, "rvc", ["convert"]), (0.0, None, [])])
def test_a_trained_voice_is_recorded_with_the_converter_that_ran(data, monkeypatch, voice_match, converter, runs):
    process = train(data, monkeypatch)
    record, _ = speak(data, voice_match=voice_match)
    assert record["settings"]["converter"] == converter
    assert [op for op, _ in process.asked] == runs


@pytest.mark.parametrize(
    ("asked", "pitch"),
    [
        pytest.param("own", 0, id="the voice's own accent"),
        pytest.param("native-us", 2, id="a native clip, moved to the user's pitch"),
    ],
)
def test_rvc_converts_with_the_trained_model_of_the_voice(data, monkeypatch, asked, pitch):
    process = train(data, monkeypatch)
    speak(data, accent=asked)
    ((op, got),) = process.asked
    assert (op, got["pth"], got["index"], got["pitch"]) == ("convert", *data.rvc_model("v"), pitch)


@pytest.mark.parametrize(("quality", "steps"), [("best", 10), ("fast", 6)])
def test_the_zero_shot_converter_converts_to_the_users_clip(data, monkeypatch, quality, steps):
    process = install_zero_shot(monkeypatch)
    speak(data, accent="native-us", quality=quality)
    ((op, got),) = process.asked
    assert (op, got["ref"], got["steps"]) == ("zs_convert", data.reference("v"), steps)


def test_the_zero_shot_converter_runs_in_the_place_of_rvc_for_a_trained_voice(data, monkeypatch):
    trained, zero_shot = train(data, monkeypatch), install_zero_shot(monkeypatch)
    speak(data, accent="native-us")
    assert ([op for op, _ in zero_shot.asked], trained.asked) == (["zs_convert"], [])


@pytest.mark.parametrize(
    ("asked", "lang", "rate"),
    [
        pytest.param("own", "en", 1.0, id="the voice's language"),
        pytest.param("own", "uk", 0.3, id="a foreign language"),
        pytest.param("native-us", "en", 0.2, id="a native clip"),
    ],
)
def test_the_record_holds_the_index_rate_that_rvc_ran_with(data, monkeypatch, asked, lang, rate):
    process = train(data, monkeypatch)
    record, _ = speak(data, accent=asked, language=lang)
    assert record["settings"]["index_rate"] == rate
    assert [got["idx"] for _, got in process.asked] == [rate]


def test_the_record_holds_no_index_rate_without_rvc(data):
    record, _ = speak(data)
    assert record["settings"]["index_rate"] is None


def created(data, value):
    """The voice was ``created`` then, by its ``voice.json``."""
    voices.update_meta(data, "v", lambda meta: meta.update(created=value))


def test_the_record_holds_when_the_voice_was_created_as_the_voice_does(data):
    created(data, "2026-01-01T00:00:00Z")
    assert speak(data)[0]["voice_created"] == "2026-01-01T00:00:00Z"


@pytest.mark.parametrize("value", [None, 1_767_225_600, ["2026-01-01T00:00:00Z"]], ids=["null", "a number", "a list"])
def test_the_record_does_not_hold_when_the_voice_was_created_when_the_voice_does_not_tell(data, value):
    created(data, value)
    assert "voice_created" not in speak(data)[0]


def test_the_record_holds_the_sha256_of_the_result_file(data):
    record, done = speak(data)
    assert record["sha256"] == hashlib.sha256(Path(done["path"]).read_bytes()).hexdigest()


def test_the_record_holds_the_speed_mark_of_each_part(data):
    record, _ = speak(data, text="[slow] Hello. Bye.")
    assert [part["speed"] for part in record["segments"]] == ["slow", None]


def test_the_record_holds_where_each_part_sits_in_samples(data):
    record, _ = speak(data, text="Hello.\nBye.")
    spoken, pause = au.OUT_SR // 10, len(au.silence(tts.PAUSE_PARAGRAPH_MS))
    assert [part["samples"] for part in record["segments"]] == [[0, spoken], [spoken + pause, 2 * spoken + pause]]


def test_the_record_says_after_which_parts_a_paragraph_ends(data):
    record, _ = speak(data, text="Hello. [slow] Bye.\nDone.")
    assert [part["paragraph"] for part in record["segments"]] == [False, True, True]


@pytest.mark.parametrize(
    ("text", "ends"),
    [
        pytest.param("Hello everyone and welcome. [slow]\nNext one.", [True, True], id="a mark before the break"),
        pytest.param("Hello everyone and welcome. [laugh]\nNext one.", [True, True], id="an unread sound before it"),
        pytest.param("Hello everyone and welcome. [slow]", [True], id="a mark at the end of the text"),
    ],
)
def test_a_paragraph_ends_after_a_part_whose_pause_does_not_show_it(data, text, ends):
    record, _ = speak(data, text=text)
    assert [part["paragraph"] for part in record["segments"]] == ends


def test_a_break_before_the_first_word_of_a_part_does_not_end_its_paragraph(data):
    record, _ = speak(data, text="Hello.\n[slow] Bye. [fast] Done.")
    assert [part["paragraph"] for part in record["segments"]] == [True, False, True]


def test_the_record_says_which_parts_may_lack_words(data, monkeypatch, installed):
    leave_words_out(monkeypatch, installed, "Bye.")
    record, _ = speak(data, text="Hello.\nBye.\nDone.")
    assert [part.get("unsaid") for part in record["segments"]] == [None, True, None]


def test_only_the_part_that_may_lack_words_says_so_among_parts_of_the_same_text(data, monkeypatch, installed):
    leave_words_out(monkeypatch, installed, "Hello.", only=2)
    record, _ = speak(data, text="Hello.\nHello.\nHello.")
    assert [part.get("unsaid") for part in record["segments"]] == [None, True, None]


def test_the_record_holds_which_part_got_a_repeated_mark(data):
    record, _ = speak(data, text=f"[slow] {'The children are asleep, ' * 6}so be quiet.")
    assert [part.get("mark_added") for part in record["segments"]] == [None, ["slow"]]


def test_the_record_maps_a_part_back_to_the_text_by_the_spoken_pieces_of_the_request(data):
    pieces = [{"text": "I ran "}, {"text": "five kilometers", "was": "5 km"}, {"text": "."}]
    record, _ = speak(data, text="I ran 5 km.", spoken="I ran five kilometers.", spoken_pieces=pieces)
    (part,) = record["segments"]
    assert (part["original"], part["text"], part["pieces"]) == ("I ran 5 km.", "I ran five kilometers.", pieces)


def test_a_paragraph_break_near_an_accent_said_in_its_own_piece_keeps_what_was_written(data):
    pieces = [{"text": "First.\nCafe"}, {"text": "\u0301", "was": ""}]
    record, _ = speak(data, text="First.\nCafe", spoken="First.\nCafe\u0301", spoken_pieces=pieces)
    first, later = record["segments"]
    assert (first["original"], first["text"], "pieces" in first) == ("First.", "First.", False)
    assert (later["original"], later["text"]) == ("\nCafe", "Café")
    assert later["pieces"] == [{"text": "\nCaf"}, {"text": "é", "was": "e"}]


def test_spoken_words_sent_without_their_pieces_are_the_original_text_of_the_part(data):
    record, _ = speak(data, text="I ran 5 km.", spoken="I ran five kilometers.")
    (part,) = record["segments"]
    assert part["original"] == "I ran five kilometers."


def test_the_record_maps_a_part_back_to_the_text_that_the_engine_read_with_normox(data):
    record, _ = speak(data, text="Ik liep 5 km.", language="nl", normox=True)
    (part,) = record["segments"]
    assert (part["original"], part["text"]) == ("Ik liep 5 km.", "Ik liep vijf kilometer.")
    assert part["pieces"] == [{"text": "Ik liep "}, {"text": "vijf kilometer", "was": "5 km"}, {"text": "."}]


def test_the_places_that_normox_reads_in_the_spoken_words_of_a_request_keep_what_was_written(data):
    pieces = [{"text": "Amsterdam", "was": "A"}, {"text": ", 3 km."}]
    asked = {"text": "A, 3 km.", "spoken": "Amsterdam, 3 km.", "spoken_pieces": pieces}
    record, _ = speak(data, **asked, language="nl", normox=True)
    (part,) = record["segments"]
    assert (part["original"], part["text"]) == ("A, 3 km.", "Amsterdam, drie kilometer.")
    assert part["pieces"] == [
        {"text": "Amsterdam", "was": "A"},
        {"text": ", "},
        {"text": "drie kilometer", "was": "3 km"},
        {"text": "."},
    ]


def speak_losing_the_place(data):
    """The second paragraph has more shares of its dashes than the walk tries."""
    return speak(data, text=f"Hello there.\n{'—' * 800} [slow] {'—' * 800} Hello.")


def test_a_result_whose_walk_loses_its_place_is_saved_without_original_texts(data):
    record, done = speak_losing_the_place(data)
    assert Path(done["path"]).is_file()
    assert [{"original", "pieces"} & part.keys() for part in record["segments"]] == [set(), set()]


def test_the_log_says_where_the_walk_lost_its_place(data, caplog):
    speak_losing_the_place(data)
    assert "lost the place in the text at segment 1, '———" in caplog.text


@pytest.mark.parametrize(
    "pieces",
    [
        pytest.param("5 km", id="no list"),
        pytest.param([{"was": "5 km"}], id="a piece without words"),
        pytest.param([{"text": "five kilometers", "was": 5}], id="no words for what was written"),
        pytest.param([{"text": "five kilometers", "was": "5 miles"}], id="of another text"),
        pytest.param([{"text": "five miles", "was": "5 km"}], id="of other spoken words"),
    ],
)
def test_spoken_pieces_that_do_not_fit_the_request_are_refused(data, pieces):
    params = {"text": "5 km", "spoken": "five kilometers", "spoken_pieces": pieces, "voice_id": "v"}
    with pytest.raises(EngineError, match="spoken_pieces"):
        asyncio.run(tts.tts_generate(Ctx(data.root), params))


def voice_of(data, **params):
    """The one voice fingerprint of the parts of a new result."""
    record, _ = speak(data, **params)
    (voice,) = {part["voice"] for part in record["segments"]}
    return voice


# name: (trained voice, zero-shot converter installed, accent asked for, converter that runs)
SETUPS = {
    "own": (False, False, "own", None),
    "own-rvc": (True, False, "own", "rvc"),
    "native-zero-shot": (False, True, "native-us", "zero-shot"),
    "native-zero-shot-trained": (True, True, "native-us", "zero-shot"),
    "native-rvc": (True, False, "native-us", "rvc"),
}


def set_up(data, monkeypatch, name):
    """The request of the setup ``name``, on a data folder and converters that make it run."""
    trained, zero_shot, asked, converter = SETUPS[name]
    if trained:
        train(data, monkeypatch)
    if zero_shot:
        install_zero_shot(monkeypatch)
    record, _ = speak(data, accent=asked)
    assert (record["settings"]["accent"], record["settings"]["converter"]) == (asked, converter)
    return {"accent": asked}


@pytest.mark.parametrize("name", SETUPS)
def test_the_result_holds_the_sound_that_the_converter_gave_back(data, monkeypatch, name):
    params = set_up(data, monkeypatch, name)
    _, done = speak(data, **params)
    assert pitch_of(done["path"]) == {None: MODEL_HZ, "rvc": RVC_HZ, "zero-shot": ZERO_SHOT_HZ}[SETUPS[name][3]]


class Helper(lanes.Lane):
    """Another computer with a graphics card, which also gives a part the sound of the voice."""

    label = "helper"

    def __init__(self, meanwhile):
        super().__init__()
        self.meanwhile, self.converted = meanwhile, []

    def usable(self, backend):
        return True

    def on_card(self, backend):
        return True

    async def make(self, attempt):
        self.meanwhile()
        pitched(attempt.out, HELPER_HZ)
        attempt.converted = attempt.block.conversion is not None
        self.converted.append(attempt.converted)
        return attempt.out


def get_help(monkeypatch, installed, meanwhile=lambda: None):
    """The helper that makes every part from now on, as this computer has no graphics card."""
    where, helper = lanes.Lanes(), Helper(meanwhile)
    where.receivers = [helper]
    monkeypatch.setattr(tts, "LANES", where)
    monkeypatch.setattr(ahead, "LANES", where)
    monkeypatch.setattr(installed["omnivoice"], "on_cpu", lambda: True)
    return helper


@pytest.mark.parametrize("name", SETUPS)
def test_the_record_of_a_result_does_not_tell_whether_a_helper_made_it(data, monkeypatch, installed, name):
    params = set_up(data, monkeypatch, name)
    here, _ = speak(data, **params)
    helper = get_help(monkeypatch, installed)
    there, done = speak(data, **params)
    assert helper.converted == [SETUPS[name][3] is not None]
    assert pitch_of(done["path"]) == HELPER_HZ
    assert [there[key] for key in ("settings", "segments")] == [here[key] for key in ("settings", "segments")]


@pytest.mark.parametrize(("there", "here"), [("Hello.", "s1_tts.wav"), ("Bye.", "s0_tts.wav")])
def test_only_a_part_that_the_helper_did_not_convert_is_converted_here(data, monkeypatch, installed, there, here):
    process, helper = train(data, monkeypatch), get_help(monkeypatch, installed)
    make = helper.make

    async def convert_one(attempt):
        made = await make(attempt)
        attempt.converted = attempt.block.text == there
        return made

    monkeypatch.setattr(helper, "make", convert_one)
    speak(data, text="[slow] Hello. Bye.")
    assert [Path(got["in"]).name for _, got in process.asked] == [here]


def quick_parts(monkeypatch, model):
    """Fills up with whether each part is made in fewer steps."""
    synthesize, quick = model.synthesize, []

    async def noted(text, lang, ref, params):
        quick.append(params.first)
        return await synthesize(text, lang, ref, params)

    monkeypatch.setattr(model, "synthesize", noted)
    return quick


def test_speak_makes_its_first_part_in_fewer_steps(data, monkeypatch, installed):
    quick = quick_parts(monkeypatch, installed["omnivoice"])
    speak(data, text="[slow] Hello. Bye.")
    assert quick == [True, False]


def test_a_sound_that_does_not_play_meanwhile_has_no_part_in_fewer_steps(data, monkeypatch, installed):
    quick = quick_parts(monkeypatch, installed["omnivoice"])
    settings = speak(data)[0]["settings"]
    quick.clear()
    voice = tts.Voice(data, "v", "en", settings, installed["omnivoice"], data.reference("v"))
    asyncio.run(tts.speak(voice, [tts.Segment("Hello.", 200), tts.Segment("Bye.", 480)], data.tmp))
    assert quick == [False, False]


@pytest.mark.parametrize("name", SETUPS)
def test_another_clip_of_the_user_changes_the_voice_fingerprint(data, monkeypatch, name):
    params = set_up(data, monkeypatch, name)
    before = voice_of(data, **params)
    au.write_wav(data.reference("v"), np.zeros(au.OUT_SR * 2, np.float32), au.OUT_SR)
    assert voice_of(data, **params) != before


@pytest.fixture
def native_dir(tmp_path, monkeypatch):
    """The shipped native clips, copied where a test may change them."""
    copy = Path(shutil.copytree(accent.NATIVE_DIR, tmp_path / "native"))
    monkeypatch.setattr(accent, "NATIVE_DIR", copy)
    monkeypatch.setattr(accent, "_NATIVE", None)
    return copy


@pytest.mark.parametrize("name", [n for n, setup in SETUPS.items() if setup[2] == "native-us"])
def test_another_native_clip_that_spoke_changes_the_voice_fingerprint(data, monkeypatch, native_dir, name):
    params = {**set_up(data, monkeypatch, name), "native_voice": "female"}
    before = voice_of(data, **params)
    au.write_wav(accent.native_refs()["female"].path, np.zeros(au.OUT_SR, np.float32), au.OUT_SR)
    assert voice_of(data, **params) != before


@pytest.mark.parametrize("name", ["own-rvc", "native-rvc"])
def test_another_trained_model_changes_the_voice_fingerprint_with_rvc(data, monkeypatch, name):
    params = set_up(data, monkeypatch, name)
    before = voice_of(data, **params)
    data.rvc_model("v")[0].write_bytes(b"retrained")
    assert voice_of(data, **params) != before


@pytest.mark.parametrize("name", ["own-rvc", "native-rvc"])
def test_another_index_changes_the_voice_fingerprint_with_rvc(data, monkeypatch, name):
    params = set_up(data, monkeypatch, name)
    data.rvc_model("v")[1].write_bytes(b"index")
    before = voice_of(data, **params)
    data.rvc_model("v")[1].write_bytes(b"another index")
    assert voice_of(data, **params) != before


def test_a_missing_index_changes_the_voice_fingerprint(data, monkeypatch):
    params = set_up(data, monkeypatch, "own-rvc")
    data.rvc_model("v")[1].write_bytes(b"index")
    before = voice_of(data, **params)
    data.rvc_model("v")[1].unlink()
    assert voice_of(data, **params) != before


def test_a_folder_in_the_place_of_the_index_counts_as_no_index(data, monkeypatch):
    params = set_up(data, monkeypatch, "own-rvc")
    before = voice_of(data, **params)
    data.rvc_model("v")[1].mkdir()
    assert voice_of(data, **params) == before


def deny_reading(monkeypatch, path, error=None):
    """As the system does for a file it holds or refuses; chmod does not stop root."""
    read = hashlib.file_digest

    def denied(fh, algorithm):
        if os.fspath(fh.name) == os.fspath(path):
            raise error or PermissionError(13, "Permission denied", os.fspath(path))
        return read(fh, algorithm)

    monkeypatch.setattr(hashlib, "file_digest", denied)


def test_a_voice_file_that_cannot_be_read_leaves_the_parts_without_a_voice_fingerprint(data, monkeypatch):
    params = set_up(data, monkeypatch, "own-rvc")
    index = data.rvc_model("v")[1]
    index.write_bytes(b"index")
    deny_reading(monkeypatch, index)
    record, _ = speak(data, **params)
    assert ["voice" in part for part in record["segments"]] == [False]


@pytest.mark.parametrize("rate", [0.0, -0.25])
@pytest.mark.parametrize(("name", "lang"), [("own-rvc", "uk"), ("native-rvc", "en")])
def test_an_index_with_its_retrieval_off_does_not_change_the_voice_fingerprint(data, monkeypatch, name, lang, rate):
    params = {**set_up(data, monkeypatch, name), "language": lang}
    monkeypatch.setattr(tts.rvc, "FOREIGN_INDEX_RATE", rate)
    monkeypatch.setattr(accent, "NATIVE_INDEX_RATE", rate)
    data.rvc_model("v")[1].write_bytes(b"index")
    before = voice_of(data, **params)
    data.rvc_model("v")[1].write_bytes(b"another index")
    assert voice_of(data, **params) == before


@pytest.mark.parametrize("file", [0, 1], ids=["model", "index"])
@pytest.mark.parametrize(("name", "voice_match"), [("native-zero-shot-trained", 1.0), ("own-rvc", 0.0)])
def test_a_trained_file_that_was_not_used_does_not_change_the_voice_fingerprint(
    data, monkeypatch, name, voice_match, file
):
    params = {**set_up(data, monkeypatch, name), "voice_match": voice_match}
    before = voice_of(data, **params)
    data.rvc_model("v")[file].write_bytes(b"retrained")
    assert voice_of(data, **params) == before


@pytest.mark.parametrize(("name", "clip"), [("own", "female"), ("native-zero-shot", "male"), ("native-rvc", "male")])
def test_a_native_clip_that_did_not_speak_does_not_change_the_voice_fingerprint(
    data, monkeypatch, native_dir, name, clip
):
    params = {**set_up(data, monkeypatch, name), "native_voice": "female"}
    before = voice_of(data, **params)
    au.write_wav(accent.native_refs()[clip].path, np.zeros(au.OUT_SR, np.float32), au.OUT_SR)
    assert voice_of(data, **params) == before


def test_a_moved_data_folder_keeps_the_voice_fingerprint(data, monkeypatch, tmp_path):
    params = set_up(data, monkeypatch, "native-rvc")
    data.rvc_model("v")[1].write_bytes(b"index")
    before = voice_of(data, **params)
    assert voice_of(config.DataDir(data.root.rename(tmp_path / "moved")), **params) == before


@pytest.mark.parametrize(("later_ns", "read_again"), [(0, False), (1_000_000_000, True)])
def test_a_file_is_read_for_the_voice_fingerprint_only_when_its_size_or_time_changes(data, later_ns, read_again):
    clip = data.reference("v")
    before, was = voice_of(data), clip.stat()
    au.write_wav(clip, np.full(au.OUT_SR, 0.5, np.float32), au.OUT_SR)
    assert clip.stat().st_size == was.st_size
    os.utime(clip, ns=(was.st_atime_ns, was.st_mtime_ns + later_ns))
    assert (voice_of(data) != before) == read_again


@pytest.mark.parametrize("name", SETUPS)
def test_the_recorded_settings_give_the_recorded_voice_fingerprint_again(data, monkeypatch, name):
    record, _ = speak(data, **set_up(data, monkeypatch, name))
    assert (
        results.voice_fingerprint(data, "v", record["language"], record["settings"]) == record["segments"][0]["voice"]
    )


def test_a_native_clip_that_is_gone_changes_the_voice_fingerprint(data, monkeypatch, native_dir):
    params = {**set_up(data, monkeypatch, "native-zero-shot"), "native_voice": "female"}
    record, _ = speak(data, **params)
    accent.native_refs()["female"].path.unlink()
    monkeypatch.setattr(accent, "_NATIVE", None)  # as after a restart of the engine
    assert (
        results.voice_fingerprint(data, "v", record["language"], record["settings"]) != record["segments"][0]["voice"]
    )


def add_clip(data, name, seconds=1):
    au.write_wav(data.reference("v").with_name(name), np.zeros(au.OUT_SR * seconds, np.float32), au.OUT_SR)


def replace_sample(data, tmp_path):
    clip = tmp_path / "new.wav"
    au.write_wav(clip, np.full(au.OUT_SR * 2, 0.1, np.float32), au.OUT_SR)
    voices.import_voice(Ctx(data.root), {"reference_path": str(clip), "into": "v"})


def before_part(monkeypatch, model, actions):
    """Runs the action of a part, by its spoken words, before the speech model gets the part."""
    synthesize = model.synthesize

    async def later(text, *args):
        actions.get(text, lambda: None)()
        return await synthesize(text, *args)

    monkeypatch.setattr(model, "synthesize", later)


def test_a_sample_replaced_between_parts_leaves_them_without_a_voice_fingerprint(
    data, monkeypatch, installed, tmp_path
):
    before_part(monkeypatch, installed["omnivoice"], {"Bye.": lambda: replace_sample(data, tmp_path)})
    record, _ = speak(data, text="[slow] Hello. Bye.")
    assert ["voice" in part for part in record["segments"]] == [False, False]


def test_a_sample_replaced_for_one_part_and_put_back_leaves_no_voice_fingerprint(
    data, monkeypatch, installed, tmp_path
):
    clip, kept = data.reference("v"), Path(shutil.copy2(data.reference("v"), tmp_path / "kept.wav"))
    actions = {"Bye.": lambda: replace_sample(data, tmp_path), "Done.": lambda: kept.replace(clip)}
    before_part(monkeypatch, installed["omnivoice"], actions)
    record, _ = speak(data, text="Hello. [slow] Bye.\nDone.")
    assert ["voice" in part for part in record["segments"]] == [False, False, False]


@pytest.mark.skipif(os.name == "nt", reason="Windows tells Python no time of a file's last move")
def test_a_sample_put_back_with_its_old_time_during_the_same_part_leaves_no_voice_fingerprint(
    data, monkeypatch, installed, tmp_path
):
    clip, kept = data.reference("v"), Path(shutil.copy2(data.reference("v"), tmp_path / "kept.wav"))

    def replaced_and_put_back():
        replace_sample(data, tmp_path)
        kept.replace(clip)

    before_part(monkeypatch, installed["omnivoice"], {"Hello.": replaced_and_put_back})
    record, _ = speak(data)
    assert ["voice" in part for part in record["segments"]] == [False]


def test_a_language_clip_there_for_one_part_only_leaves_no_voice_fingerprint(data, monkeypatch, installed):
    clip = data.reference("v").with_name("reference_en.wav")
    actions = {"Bye.": lambda: add_clip(data, clip.name), "Done.": clip.unlink}
    before_part(monkeypatch, installed["omnivoice"], actions)
    record, _ = speak(data, text="Hello. [slow] Bye.\nDone.")
    assert ["voice" in part for part in record["segments"]] == [False, False, False]


def around_conversions(monkeypatch, process, before=lambda: None, after=lambda: None, chunk=lambda: None):
    """Runs ``before`` and ``after`` each conversion in ``process``, and ``chunk`` when the engine sends a part."""
    call, emit = process.call, Ctx.emit

    async def converting(*args, **kwargs):
        before()
        done = await call(*args, **kwargs)
        after()
        return done

    def sending(ctx, event, *args, **kwargs):
        if event == "tts.chunk":
            chunk()
        emit(ctx, event, *args, **kwargs)

    monkeypatch.setattr(process, "call", converting)
    monkeypatch.setattr(Ctx, "emit", sending)


@pytest.mark.parametrize(
    ("converter", "asked", "file"),
    [
        pytest.param(
            lambda _data, monkeypatch: install_zero_shot(monkeypatch), "native-us", "reference.wav", id="zero-shot"
        ),
        pytest.param(train, "own", "rvc/model.pth", id="rvc"),
    ],
)
def test_a_file_replaced_during_the_last_conversion_leaves_no_voice_fingerprint(
    data, monkeypatch, converter, asked, file
):
    process, path = converter(data, monkeypatch), data.voice("v") / file
    around_conversions(monkeypatch, process, before=lambda: path.write_bytes(b"another voice"))
    record, _ = speak(data, accent=asked)
    assert ["voice" in part for part in record["segments"]] == [False]


def test_an_index_there_for_one_conversion_only_leaves_no_voice_fingerprint(data, monkeypatch):
    process, index = train(data, monkeypatch), data.rvc_model("v")[1]
    around_conversions(monkeypatch, process, before=lambda: index.write_bytes(b"index"), chunk=index.unlink)
    record, _ = speak(data)
    assert ["voice" in part for part in record["segments"]] == [False]


def test_an_index_put_there_before_a_conversion_that_ends_without_it_leaves_no_voice_fingerprint(data, monkeypatch):
    process, index = train(data, monkeypatch), data.rvc_model("v")[1]
    around_conversions(
        monkeypatch, process, after=lambda: index.unlink(missing_ok=True), chunk=lambda: index.write_bytes(b"index")
    )
    record, _ = speak(data, text="[slow] Hello. Bye.")
    assert ["voice" in part for part in record["segments"]] == [False, False]


@pytest.mark.parametrize(
    ("name", "file"), [("native-zero-shot", "reference.wav"), ("own-rvc", "rvc/model.pth")], ids=["zero-shot", "rvc"]
)
def test_a_file_replaced_while_a_helper_converts_the_last_part_leaves_no_voice_fingerprint(
    data, monkeypatch, installed, name, file
):
    params, path = set_up(data, monkeypatch, name), data.voice("v") / file
    get_help(monkeypatch, installed, lambda: path.write_bytes(b"another voice"))
    record, _ = speak(data, **params)
    assert ["voice" in part for part in record["segments"]] == [False]


def test_an_index_there_only_while_a_helper_converts_leaves_no_voice_fingerprint(data, monkeypatch, installed):
    params, index = set_up(data, monkeypatch, "own-rvc"), data.rvc_model("v")[1]
    get_help(monkeypatch, installed, lambda: index.write_bytes(b"index"))
    around_conversions(monkeypatch, Process(RVC_HZ), chunk=index.unlink)
    record, _ = speak(data, **params)
    assert ["voice" in part for part in record["segments"]] == [False]


@pytest.mark.parametrize("put_back", [False, True])
def test_a_sample_replaced_while_its_pitch_is_measured_leaves_no_voice_fingerprint(
    data, monkeypatch, tmp_path, put_back
):
    params = set_up(data, monkeypatch, "native-rvc")
    clip, was = data.reference("v"), data.reference("v").read_bytes()

    def replaced():
        replace_sample(data, tmp_path)
        if put_back:
            clip.write_bytes(was)

    measure_pitch(monkeypatch, meanwhile=replaced)
    accent._F0_CACHE.clear()  # set_up measured this clip already
    record, _ = speak(data, **params)
    assert ["voice" in part for part in record["segments"]] == [False]


@pytest.mark.parametrize(("name", "lang"), [("own", "en"), ("own-rvc", "en"), ("own", "uk")])
def test_another_clip_in_the_language_spoken_changes_the_voice_fingerprint(data, monkeypatch, name, lang):
    params = {**set_up(data, monkeypatch, name), "language": lang}
    add_clip(data, f"reference_{lang}.wav")
    before = voice_of(data, **params)
    add_clip(data, f"reference_{lang}.wav", seconds=2)
    assert voice_of(data, **params) != before


def test_the_voice_fingerprint_is_of_the_sample_while_the_system_refuses_the_clip_that_would_speak(data, monkeypatch):
    sample = voice_of(data)
    add_clip(data, "reference_en.wav", seconds=2)
    there = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path.name != "reference_en.wav" and there(path))
    assert voice_of(data) == sample


@pytest.mark.parametrize("name", ["own", "own-rvc"])
def test_a_reference_wav_that_did_not_speak_does_not_change_the_voice_fingerprint(data, monkeypatch, name):
    params = set_up(data, monkeypatch, name)
    add_clip(data, "reference_en.wav")
    before = voice_of(data, **params)
    add_clip(data, "reference.wav", seconds=2)
    assert voice_of(data, **params) == before


@pytest.mark.parametrize(("clip", "counts"), [("reference.wav", True), ("reference_en.wav", False)])
@pytest.mark.parametrize("name", [n for n, setup in SETUPS.items() if setup[2] == "native-us"])
def test_beside_a_native_clip_only_reference_wav_of_the_users_clips_counts(data, monkeypatch, name, clip, counts):
    params = set_up(data, monkeypatch, name)
    add_clip(data, "reference_en.wav")
    before = voice_of(data, **params)
    add_clip(data, clip, seconds=2)
    assert (voice_of(data, **params) != before) == counts
