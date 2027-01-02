import asyncio
import errno
import hashlib
import itertools
import json
import sys
import types
import zipfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from factories import SOME_READINGS, SUBSETS, refuse_readings
from mimvox_engine import (
    audio_util,
    backends,
    components,
    config,
    design,
    i18n,
    licensing,
    pathcheck,
    reflang,
    server,
    textimport,
    textlang,
    tts,
    voices,
    workerproc,
)
from mimvox_engine.backends import SynthParams, clone, holos, native
from mimvox_engine.backends.holos import HOLOS
from mimvox_engine.backends.omnivoice import OMNIVOICE
from mimvox_engine.dataset import quality, reference, store
from mimvox_engine.redub import handlers
from mimvox_engine.registry import EngineError, system_error
from test_media_language import speech_like
from test_speech_models import install

NUMBER = 427193
BLOCKED = {"omnivoice", "holos"}


@pytest.fixture
def all_installed(tmp_path, monkeypatch):
    """Every voice model's files on disk, and each model as after the engine's start in Personal mode."""
    runtime = install(tmp_path, *(b.name for b in clone._ALL))
    for name, files in (("omnivoice", ("model.safetensors",)), ("holos", (*holos.REQUIRED, holos.STAMP))):
        folder = tmp_path / "models" / name
        folder.mkdir(parents=True)
        for f in files:
            (folder / f).write_bytes(b"x")
        py = tmp_path / name / "python"
        py.parent.mkdir()
        py.write_bytes(b"")
        runtime["python"][name], runtime["paths"][f"{name}_model"] = str(py), str(folder)
    for b in clone._ALL:
        monkeypatch.setattr(b, "_status", "idle")
        monkeypatch.setattr(b, "_runtime", runtime)
        monkeypatch.setattr(b, "ran_short", False)
    for b, status in ((OMNIVOICE, "ready"), (HOLOS, "idle")):
        monkeypatch.setattr(b, "_status", status)
        monkeypatch.setattr(b, "_runtime", runtime)
        monkeypatch.setattr(b, "_client", None)
    for attr, value in (("_absent", False), ("_paused", False), ("ran_short", False)):
        monkeypatch.setattr(OMNIVOICE, attr, value)
    monkeypatch.setattr(HOLOS, "_loaded_once", True)
    monkeypatch.setattr(components, "_off", set())
    return runtime


@pytest.fixture
def ctx(tmp_path, all_installed):
    data = config.DataDir(tmp_path / "data")
    data.ensure()
    return types.SimpleNamespace(
        data_dir=data.root,
        runtime=all_installed,
        device={"backend": "cpu", "name": "CPU", "vram_gb": 0.0},
        emit=lambda *a, **k: None,
    )


def only(monkeypatch, *names):
    for b in clone._ALL:
        monkeypatch.setattr(b, "_status", "idle" if b.name in names else "missing")


def refusal(fn, *args):
    async def call():
        out = fn(*args)
        return await out if asyncio.iscoroutine(out) else out

    with pytest.raises(EngineError) as e:
        asyncio.run(call())
    return e.value


def is_about(error, label):
    return (error.reason, error.message) == ("commercial", i18n.t("license.model", model=label))


def test_commercial_never_picks_a_blocked_model(all_installed):
    spoken = backends.languages()
    licensing.load(NUMBER)
    for lang in spoken:
        picked = backends.for_language(lang)
        assert picked is None or picked.name not in BLOCKED
        assert tts.speech_language({"language": lang})[1].name not in BLOCKED
    assert "omnivoice" not in [b.name for b in backends.selectable()]


def test_a_language_is_recognized_that_no_model_here_may_read(ctx, monkeypatch, tmp_path):
    only(monkeypatch)
    licensing.load(NUMBER)
    assert not backends.languages()
    monkeypatch.setattr(textlang, "detect", lambda text, among, sure=0.5: "da" if "da" in among else None)
    danish = "Tågen letter langsomt over de stille bakker, og solen står op."
    assert asyncio.run(server.text_language(ctx, {"text": danish})) == {"language": "da"}
    book = tmp_path / "book.txt"
    book.write_text(danish, encoding="utf-8")
    assert textimport.text_import(ctx, {"path": str(book)})["language"] == "da"


def test_personal_mode_picks_as_before(all_installed):
    assert backends.for_language("uk") is HOLOS
    assert backends.for_language("en") is OMNIVOICE
    assert tts.speech_language({"language": "uk", "model": "omnivoice"})[1] is HOLOS


def test_asking_for_omnivoice_by_name_says_why(all_installed, ctx):
    licensing.load(NUMBER)
    for error in (
        refusal(tts.speech_language, {"language": "en", "model": "omnivoice"}),
        refusal(tts.speech_language, {"language": "uk", "model": "omnivoice"}),
        refusal(handlers._model, {"model": "omnivoice"}),
        refusal(design.voices_design, ctx, {"model": "omnivoice", "language": "en", "text": "Hi"}),
    ):
        assert error.code == "bad_request" and is_about(error, "OmniVoice")
        assert "not installed" not in error.message


def test_omnivoice_refuses_to_speak_even_when_called_directly(all_installed, tmp_path, monkeypatch):
    class Client:
        async def call(self, *a, **k):
            raise AssertionError("the worker was asked")

    for b in (OMNIVOICE, HOLOS):
        monkeypatch.setattr(b, "_client", Client())
    licensing.load(NUMBER)
    params = SynthParams(out_path=tmp_path / "a.wav")
    assert is_about(refusal(OMNIVOICE.synthesize, "Hi", "en", "ref.wav", params), "OmniVoice")
    assert is_about(refusal(OMNIVOICE.design, "Hi", "en", "male", tmp_path / "a.wav"), "OmniVoice")
    asyncio.run(OMNIVOICE.warm("ref.wav"))
    assert is_about(refusal(HOLOS.synthesize, "Привіт", "uk", "ref.wav", params), "HolosTTS")
    assert is_about(refusal(HOLOS.stress, "Привіт"), "HolosTTS")
    asyncio.run(HOLOS.warm("ref.wav"))


def test_a_blocked_model_is_not_loaded_at_start(all_installed, monkeypatch):
    async def loaded(*a, **k):
        raise AssertionError("the model was loaded")

    monkeypatch.setattr(OMNIVOICE, "_call", loaded)
    licensing.load(NUMBER)
    asyncio.run(OMNIVOICE.load(all_installed))
    asyncio.run(HOLOS.load(all_installed))
    assert (OMNIVOICE.status(), HOLOS.status()) == ("missing", "missing")


def test_a_blocked_model_is_not_warmed_up(ctx, monkeypatch):
    async def warmed(*a, **k):
        raise AssertionError("the model was warmed up")

    for b in (OMNIVOICE, HOLOS):
        for op in ("_call", "warm", "synthesize"):
            monkeypatch.setattr(b, op, warmed)
    monkeypatch.setattr(tts, "_warm_up", warmed)
    monkeypatch.setattr(tts, "_prewarm_redub", lambda: None)
    heard = []

    async def inspect(ref, detect=True):
        heard.append(Path(ref).name)
        return "uk"

    monkeypatch.setattr(OMNIVOICE, "inspect", inspect)
    data = config.data_dir(ctx)
    data.voice("anna").mkdir(parents=True)
    (data.voice("anna") / "voice.json").write_text('{"id": "anna", "name": "Anna", "language": "uk"}')
    sf.write(data.reference("anna"), np.zeros(24000, np.float32), 24000)
    licensing.load(NUMBER)

    async def run():
        monkeypatch.setattr(tts, "_SETTLED", None)
        await tts.load_models(ctx)
        assert tts.models_status()["tts"] == "ready"
        assert (await tts.voices_warm(ctx, {"id": "anna"}))["warming"] is True
        while tts._WARMING:
            await asyncio.sleep(0)

    asyncio.run(run())
    assert heard == ["reference.wav"]


def test_a_blocked_model_is_no_fallback_when_the_others_run_short(all_installed, monkeypatch):
    for b in clone._ALL:
        monkeypatch.setattr(b, "ran_short", True)
    assert backends.for_language("en") is OMNIVOICE
    licensing.load(NUMBER)
    assert backends.for_language("en") in clone._ALL


def test_turned_off_parts_are_remembered_across_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(components, "_off", set())
    file = tmp_path / components.FILE
    file.write_text('{"off": ["training"]}')
    before = file.read_bytes()
    licensing.load(NUMBER)
    components.load(tmp_path)
    assert components.off("training") and components.off("omnivoice") and components.off("ukrainian")
    assert components.turned_off() == ["training"]
    assert components.blocked("omnivoice") and not components.blocked("training")
    licensing.load(None)
    components.load(tmp_path)
    assert components.off("training") and not components.off("omnivoice") and not components.blocked("omnivoice")
    assert file.read_bytes() == before


def test_components_set_still_keeps_one_usable_model(ctx, monkeypatch):
    only(monkeypatch, "voxcpm")
    licensing.load(NUMBER)
    error = refusal(components.components_set, ctx, {"id": "voxcpm", "on": False})
    assert error.message == i18n.t("components.one_model_stays")
    assert not (ctx.data_dir / components.FILE).exists()
    asyncio.run(components.components_set(ctx, {"id": "training", "on": False}))
    assert json.loads((ctx.data_dir / components.FILE).read_text()) == {"off": ["training"]}
    licensing.load(None)
    assert asyncio.run(components.components_set(ctx, {"id": "voxcpm", "on": False}))["off"] == ["training", "voxcpm"]


def test_whisper_still_hears_a_clip(all_installed, monkeypatch):
    asked = []

    class Client:
        async def call(self, op, params, **kw):
            asked.append(op)
            return {"language": "en"}

    monkeypatch.setattr(OMNIVOICE, "_ensure_client", lambda runtime: Client())
    licensing.load(NUMBER)
    asyncio.run(OMNIVOICE.load(all_installed))
    assert asyncio.run(OMNIVOICE.inspect("clip.wav")) == "en"
    assert asked == ["inspect"]


def test_workers_get_no_ukrainian_stress_dictionary(monkeypatch):
    monkeypatch.setenv("MIMVOX_STRESS_AUTO", "all")
    assert workerproc.child_env()["MIMVOX_STRESS_AUTO"] == "all"
    licensing.load(NUMBER)
    assert workerproc.child_env()["MIMVOX_STRESS_AUTO"] == ""


def test_stress_marks_are_refused_with_the_reason(ctx):
    licensing.load(NUMBER)
    assert is_about(refusal(tts.text_stress, ctx, {"text": "Привіт"}), "HolosTTS")


def test_a_design_take_is_not_read_again_by_a_blocked_model(ctx, tmp_path):
    licensing.load(NUMBER)
    stressed = design._exact_stress(ctx, config.data_dir(ctx), "Привіт", tmp_path / "a.wav", tmp_path / "b.wav")
    assert asyncio.run(stressed) is False


def test_a_missing_model_is_answered_with_one_that_can_be_used(ctx, monkeypatch):
    only(monkeypatch)
    licensing.load(NUMBER)
    errors = {
        lang: refusal(tts.speech_language, {"language": lang, "model": "auto"}).message for lang in ("uk", "he", "be")
    }
    assert "dots.tts" in errors["be"] and "Belarusian" in errors["be"]
    assert any(b.label in errors["uk"] for b in (clone.ZONOS, clone.DOTS))
    assert "VoxCPM2" in errors["he"]
    voice = handlers._Voice.__new__(handlers._Voice)
    voice.model = "auto"
    errors["redub"] = refusal(voice.backend, "be").message
    errors["respeak"] = refusal(handlers._speak_language, {"language": "be"}, []).message
    errors["target"] = refusal(handlers.target_language, "uk", "translate_to").message
    errors["reference"] = refusal(reference._speech_language, "be").message
    errors["design"] = refusal(design._designer, "auto", "en").message
    assert all("Settings > Modules" in m and "OmniVoice" not in m for m in errors.values())
    assert "VoxCPM2" in errors["design"]


def test_the_answer_is_in_the_language_of_the_client(ctx, monkeypatch):
    only(monkeypatch)
    licensing.load(NUMBER)

    async def ask():
        i18n.set_language("uk")
        tts.speech_language({"language": "be"})

    message = refusal(ask).message
    assert "dots.tts" in message and "Налаштування > Модулі" in message


def test_no_model_is_advised_where_none_may_be_used(ctx, monkeypatch):
    monkeypatch.setattr(native, "clips", dict)
    licensing.load(NUMBER)
    error = refusal(design._designer, "auto", "uk")
    assert "Ukrainian" in error.message and "Modules" not in error.message and "OmniVoice" not in error.message


def test_a_model_that_cannot_design_is_answered_without_blocked_ones(ctx):
    licensing.load(NUMBER)
    message = refusal(design._designer, "chatterbox", "en").message
    assert "VoxCPM2" in message and "OmniVoice" not in message


def test_warming_a_voice_without_a_usable_model_names_one(ctx, monkeypatch):
    only(monkeypatch)
    data = config.data_dir(ctx)
    data.voice("anna").mkdir(parents=True)
    (data.voice("anna") / "voice.json").write_text('{"id": "anna", "name": "Anna", "language": "be"}')
    sf.write(data.reference("anna"), np.zeros(24000, np.float32), 24000)
    licensing.load(NUMBER)
    error = refusal(tts.voices_warm, ctx, {"id": "anna"})
    assert error.code == "not_ready" and "dots.tts" in error.message


def test_hello_says_the_mode_and_what_it_leaves_out(ctx, monkeypatch):
    monkeypatch.setattr(components, "_off", {"ukrainian", "zonos"})
    personal = server.hello_info(ctx)
    assert (personal["commercial"], personal["licence"]) == (False, None)
    assert personal["components_blocked"] == [] and personal["speech_models_blocked"] == []
    assert personal["components_off"] == ["ukrainian", "zonos"]
    was = next(m for m in personal["speech_models"] if m["id"] == "omnivoice")

    licensing.load(NUMBER)
    hello = server.hello_info(ctx)
    assert (hello["commercial"], hello["licence"]) == (True, "MVX-0427193")
    assert hello["components_blocked"] == ["omnivoice", "ukrainian"]
    assert hello["components_off"] == ["zonos"]
    assert not {"omnivoice", "ukrainian", "zonos"} & set(hello["components"])
    assert hello["speech_models_blocked"] == [{**was, "auto": []}]
    assert "omnivoice" not in [m["id"] for m in hello["speech_models"]]
    assert {lang for m in hello["speech_models"] for lang in m["auto"]} == {x["code"] for x in hello["languages"]}


def test_a_blocked_model_the_user_turned_off_is_not_offered(ctx, monkeypatch):
    monkeypatch.setattr(components, "_off", {"omnivoice"})
    licensing.load(NUMBER)
    hello = server.hello_info(ctx)
    assert hello["components_blocked"] == ["omnivoice", "ukrainian"] and hello["components_off"] == []
    assert hello["speech_models_blocked"] == []


SERVE = ["serve", "--runtime", "r.toml", "--data-dir", "d"]


@pytest.mark.parametrize("number", ["0", "-5", "1048576", "abc", "", "1_000", "4.2", "４２"])
def test_an_invalid_license_number_ends_serve(number, capsys, monkeypatch):
    monkeypatch.setattr(server.memguard, "enter_scope", lambda: pytest.fail("the engine started"))
    with pytest.raises(SystemExit) as e:
        server.main([*SERVE, f"--commercial={number}"])
    assert e.value.code == 2 and "1048575" in capsys.readouterr().err
    assert not licensing.commercial()


@pytest.mark.parametrize(
    ("args", "number"), [([], 0), (["--commercial", "1"], 1), (["--commercial", "1048575"], 1048575)]
)
def test_serve_takes_the_license_number(args, number, monkeypatch):
    class Started(Exception):
        pass

    def started():
        raise Started

    monkeypatch.setattr(server.memguard, "enter_scope", started)
    with pytest.raises(Started):
        server.main([*SERVE, *args])
    assert licensing.number() == number


# Where a voice comes from


def clip(path, seconds=8.0, **tag):
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = quality.MIN_SAMPLE_RATE  # each recording is measured several times, sample by sample
    speech_like(path, seconds, rate)
    if tag:
        audio_util.write_wav(path, sf.read(path, dtype="float32")[0], rate, **tag)
    return path


LONG_S = 20.0  # a recording under 10 s gives the voice its sample only when no other is longer


def personal_result(path, seconds=8.0):
    return clip(path, seconds, ai_generated=audio_util.ai_tag(0))


def take(ctx, model, name="20261216-101010-000000001"):
    folder = design.folder(config.data_dir(ctx)) / name
    clip(folder / "voice.wav", ai_generated=audio_util.ai_tag(0))
    meta = {"path": "voice.wav", "reference": "voice.wav", "model": model, "exact_stress": False}
    (folder / "take.json").write_text(json.dumps(meta))
    return folder / "voice.wav"


def voice_from(ctx, path, **params):
    params = {"name": "Anna", "reference_path": str(path), **params}
    return voices.voices_import(ctx, params)["voice"]


def check(ctx, voice):
    asyncio.run(voices.check_commercial(config.data_dir(ctx), voice["id"]))


def is_refused(ctx, voice):
    error = refusal(voices.check_commercial, config.data_dir(ctx), voice["id"])
    return (error.code, error.reason, error.message) == ("bad_request", "personal_voice", i18n.t("license.voice"))


def described(ctx, voice):
    return voices.describe(config.data_dir(ctx), voice["id"])


def meta_of(ctx, voice):
    return voices.read_meta(config.data_dir(ctx), voice["id"])


def test_a_voice_designed_with_omnivoice_is_refused(ctx):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    assert voice["not_commercial"] is True and voice["origin_unknown"] is False
    assert meta_of(ctx, voice)["designed_by"] == "omnivoice"
    check(ctx, voice)
    licensing.load(NUMBER)
    assert is_refused(ctx, voice)


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("a" * 80, "a" * 80),
        ("a" * 81, "a" * 80 + "…"),
        ("a" * 79 + " \n" + "b" * 80, "a" * 79 + "…"),
        ("  " + "a" * 80 + "\t", "a" * 80),
    ],
    ids=["80", "81", "white space at the cut", "white space around"],
)
def test_a_name_has_80_characters_at_most_in_a_sentence(name, said):
    assert voices.in_a_line(name) == said


def test_a_voice_designed_with_voxcpm_is_allowed(ctx):
    voice = voice_from(ctx, take(ctx, "voxcpm"))
    assert voice["not_commercial"] is False and voice["origin_unknown"] is False
    assert meta_of(ctx, voice)["designed_by"] == "voxcpm"
    licensing.load(NUMBER)
    check(ctx, voice)


def test_a_recorded_voice_is_allowed(ctx, tmp_path):
    by_clip = voice_from(ctx, clip(tmp_path / "me.wav"))
    recorded = voices.voices_create(ctx, {"name": "Me"})["voice"]
    assert recorded["origin_unknown"] is False
    add(ctx, recorded, 1, clip(tmp_path / "part.wav"))
    licensing.load(NUMBER)
    for voice in (by_clip, recorded):
        assert described(ctx, voice)["not_commercial"] is False and described(ctx, voice)["origin_unknown"] is False
        check(ctx, voice)


def test_a_personal_result_used_as_a_sample_is_refused(ctx, tmp_path):
    voice = voice_from(ctx, personal_result(tmp_path / "result.wav"))
    assert voice["not_commercial"] is True and meta_of(ctx, voice)["designed_by"] == "unknown"
    licensing.load(NUMBER)
    assert is_refused(ctx, voice)


def test_a_result_made_under_a_license_is_allowed_as_a_sample(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "result.wav", ai_generated=audio_util.ai_tag(NUMBER)))
    licensing.load(NUMBER)
    check(ctx, voice)


@pytest.mark.parametrize(
    ("side", "refused"),
    [
        ({"kind": "speak"}, True),
        ({"kind": "speak", "ai_generated": True, "licence": None}, True),
        ({"kind": "speak", "ai_generated": True, "licence": "MVX-0427193"}, False),
        ({"kind": "redub", "ai_generated": False}, False),
        ({"kind": "redub", "mode": "subtitles"}, False),
    ],
)
def test_the_sidecar_of_an_untagged_result_counts(ctx, tmp_path, side, refused):
    (tmp_path / "out.result.json").write_text(json.dumps(side))
    assert voice_from(ctx, clip(tmp_path / "out.wav"))["not_commercial"] is refused


def test_a_designed_sample_put_into_a_voice_is_refused(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"), book="Novel", book_role="men")
    assert voice_from(ctx, take(ctx, "omnivoice"), into=voice["id"])["not_commercial"] is True
    assert voice_from(ctx, clip(tmp_path / "me2.wav"), into=voice["id"])["not_commercial"] is False


def add(ctx, voice, n, path):
    return store.dataset_add(ctx, {"voice_id": voice["id"], "part_index": n, "path": str(path)})


def test_one_recording_that_is_not_commercial_refuses_the_voice_until_it_is_removed(ctx, tmp_path):
    voice = voices.voices_create(ctx, {"name": "Me"})["voice"]
    add(ctx, voice, 1, clip(tmp_path / "me.wav"))
    add(ctx, voice, 2, personal_result(tmp_path / "result.wav"))
    assert described(ctx, voice)["not_commercial"] is True
    licensing.load(NUMBER)
    assert is_refused(ctx, voice)
    store.dataset_remove(ctx, {"voice_id": voice["id"], "part_index": 2})
    assert described(ctx, voice)["not_commercial"] is False


def test_an_import_of_mixed_recordings_is_refused(ctx, tmp_path):
    folder = tmp_path / "parts"
    clip(folder / "part1.wav", LONG_S)
    personal_result(folder / "part2.wav")
    voice = voices.voices_import(ctx, {"name": "Mixed", "dataset_dir": str(folder)})["voice"]
    assert voice["not_commercial"] is True


def test_own_recordings_replace_a_designed_sample(ctx, tmp_path):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    add(ctx, voice, 1, clip(tmp_path / "me.wav", LONG_S))
    assert config.data_dir(ctx).reference(voice["id"]).is_file()
    assert meta_of(ctx, voice)["designed_by"] == "none" and described(ctx, voice)["not_commercial"] is False


def test_recording_over_a_voice_forgets_where_it_came_from(ctx, tmp_path):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    params = {"voice_id": voice["id"], "part_index": 1, "path": str(clip(tmp_path / "me.wav")), "start_over": True}
    store.dataset_add(ctx, params)
    assert described(ctx, voice)["not_commercial"] is False


def test_a_language_clip_that_is_not_commercial_refuses_the_voice_until_it_is_removed(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    path = str(personal_result(tmp_path / "result.wav"))
    reference.add_reference(ctx, {"id": voice["id"], "language": "pl", "path": path})
    assert described(ctx, voice)["not_commercial"] is True
    reference.remove_reference(ctx, {"id": voice["id"], "language": "pl"})
    assert described(ctx, voice)["not_commercial"] is False


def test_a_reference_from_media_takes_the_origin_of_its_files(ctx, tmp_path):
    from mimvox_engine.dataset import media_ref

    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = config.data_dir(ctx).voice(voice["id"])
    jobs = []
    job_ctx = types.SimpleNamespace(
        **{**vars(ctx), "emit": lambda event, data, job=None: jobs.append((event, data))},
    )

    def combine(*paths):
        jobs.clear()
        asyncio.run(media_ref._job(job_ctx, "job-1", voice["id"], vdir, list(paths), None, False))
        assert [d["applied"] for event, d in jobs if event == "voices.media.done"] == [True], jobs
        return described(ctx, voice)["not_commercial"]

    own, made = clip(tmp_path / "long.wav", 12.0), personal_result(tmp_path / "made.wav")
    assert combine(own, made) is True
    assert combine(own) is False


def test_combined_files_say_when_one_is_not_commercial(ctx, tmp_path):
    from mimvox_engine.dataset import media_ref

    own, made = clip(tmp_path / "me.wav"), personal_result(tmp_path / "made.wav")
    data = config.data_dir(ctx)
    for paths, origin in (([own, made], "unknown"), ([own], "none")):
        params = {"paths": [str(p) for p in paths], "remove_music": False}
        out = asyncio.run(media_ref.combine(ctx, params))
        assert voices.origin(data, out["path"]) == origin


def test_training_notes_what_the_model_learned_from(ctx, tmp_path):
    voice = voices.voices_create(ctx, {"name": "Me"})["voice"]
    vdir = config.data_dir(ctx).voice(voice["id"])
    add(ctx, voice, 1, clip(tmp_path / "me.wav"))
    assert voices.shared_origin(voices.part_origins(vdir)) == "none"
    add(ctx, voice, 2, personal_result(tmp_path / "result.wav"))
    assert voices.shared_origin(voices.part_origins(vdir)) == "unknown"


def test_a_model_trained_on_a_result_stays_refused(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    data = config.data_dir(ctx)
    voices.update_meta(data, voice["id"], lambda m: m.update(trained_on="unknown"))
    assert described(ctx, voice)["not_commercial"] is True


def old_voice(ctx, vid="old", **meta):
    """As a version before ``designed_by`` left it."""
    data = config.data_dir(ctx)
    data.voice(vid).mkdir(parents=True)
    (data.voice(vid) / "voice.json").write_text(json.dumps({"id": vid, "name": "Old", "language": "en", **meta}))
    clip(data.reference(vid))
    return {"id": vid}


def test_an_older_voice_is_refused_in_commercial_mode_until_its_origin_is_told(ctx):
    voice = old_voice(ctx)
    assert described(ctx, voice)["origin_unknown"] is True and described(ctx, voice)["not_commercial"] is False
    assert "designed_by" not in meta_of(ctx, voice)
    check(ctx, voice)
    licensing.load(NUMBER)
    error = refusal(voices.check_commercial, config.data_dir(ctx), "old")
    assert (error.code, error.reason, error.detail) == ("bad_request", "voice_origin_unknown", "old")
    assert error.message == i18n.t("voices.origin_unknown", voice="Old")
    voices.voices_rename(ctx, {"id": "old", "designed_by": "none"})
    check(ctx, voice)
    voices.voices_rename(ctx, {"id": "old", "designed_by": "unknown"})
    assert is_refused(ctx, voice)


def test_the_refusal_says_in_every_language_how_to_answer():
    for code in i18n.LANGUAGES:
        said = i18n._table(code)["voices.origin_unknown"]
        assert all(word in said for word in ("{voice}", "voices.rename", "designed_by", '"none"', '"unknown"')), code


def test_a_voice_known_to_be_personal_is_not_asked_about(ctx, tmp_path, unreadable_tags):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    unreadable_tags(True)
    reference.add_reference(ctx, {"id": voice["id"], "language": "pl", "path": str(clip(tmp_path / "pl.wav"))})
    unreadable_tags(False)
    assert described(ctx, voice)["origin_unknown"] is True
    licensing.load(NUMBER)
    assert is_refused(ctx, voice)


@pytest.mark.parametrize(("make", "reason"), [("old", "voice_origin_unknown"), ("designed", "personal_voice")])
def test_every_use_of_a_voice_is_refused_in_commercial_mode(ctx, tmp_path, make, reason):
    from mimvox_engine import book
    from mimvox_engine.training import handlers as training

    vid = old_voice(ctx)["id"] if make == "old" else voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    data = config.data_dir(ctx)
    paused = {"epoch": 1, "total_epochs": 9}
    voices.update_meta(data, vid, lambda m: m.update(training_paused=paused))
    media = str(clip(tmp_path / "talk.wav"))
    licensing.load(NUMBER)

    def a_book(**voices_of_it):
        settings = book._settings({"voice_id": own, "language": "en", **voices_of_it})
        return book._create(data, "Novel", None, None, [{"title": "One", "text": "Hi.", "words": 1}], settings)["id"]

    chapters = [{"title": "Two", "text": "Hello there."}]
    by_narrator, by_role, by_own = a_book(voice_id=vid), a_book(voices={"men": vid}), a_book()
    speech = {"voice_id": vid, "path": media, "target_language": "pl"}
    lines = [{"start": 0.0, "end": 1.0, "text": "Hi."}]
    for name, fn, params in (
        ("speak", tts.tts_generate, {"text": "Hi", "voice_id": vid, "language": "en"}),
        ("book", book.book_start, {"title": "New", "chapters": chapters, "voice_id": vid, "language": "en"}),
        ("resume", book.book_resume, {"id": by_narrator}),
        ("resume, role", book.book_resume, {"id": by_role}),
        ("resume with", book.book_resume, {"id": by_own, "voice_id": vid}),
        ("add", book.book_add, {"id": by_own, "chapters": chapters, "voice_id": vid}),
        ("reread", book.book_reread, {"id": by_own, "voices": {"women": vid}}),
        ("settings", book.book_settings, {"id": by_own, "voice_id": vid}),
        ("dub", handlers.redub_dub, speech),
        ("convert", handlers.redub_render, {"voice_id": vid, "path": media, "mode": "convert"}),
        ("respeak", handlers.redub_render, {"voice_id": vid, "path": media, "mode": "respeak", "segments": lines}),
        ("train", training.train_start, {"voice_id": vid, "restart": True}),
        ("train on", training.train_resume, {"voice_id": vid}),
    ):
        assert refusal(fn, ctx, params).reason == reason, name


@pytest.mark.parametrize(("make", "reason"), [("old", "voice_origin_unknown"), ("designed", "personal_voice")])
@pytest.mark.parametrize("role", ["narrator", "men", "women"])
@pytest.mark.parametrize("status", ["paused", "error", "cancelled", "done"])
def test_a_read_book_makes_no_m4b_with_a_voice_that_commercial_mode_refuses(
    ctx, tmp_path, monkeypatch, make, reason, role, status
):
    from mimvox_engine import book

    vid = old_voice(ctx)["id"] if make == "old" else voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    data = config.data_dir(ctx)
    licensing.load(NUMBER)
    started = []
    monkeypatch.setattr(book, "_start", lambda ctx, data, bid, vs, *_: started.append(vs) or "job1")

    def read_by(ref, **voices_of_it):
        settings = book._settings({"voice_id": own, "language": "en", "m4b": True, **voices_of_it})
        chapters = [{"title": "One", "text": "Hi.", "words": 1}]
        bid = book._create(data, "Novel", None, None, chapters, settings, ref)["id"]
        state = book._load(data, bid)[1]
        state["status"] = status
        state["chapters"][0]["status"] = "done"
        book._save_state(data, bid, state)
        return bid

    asked = read_by("asked", **({"voice_id": vid} if role == "narrator" else {"voices": {role: vid}}))
    calls = [(book.book_resume, {"id": asked})]
    if status != "done":  # a finished book is only reported by its ref
        calls.append((book.book_start, {"ref": "asked"}))
    for fn, params in calls:
        refused = refusal(fn, ctx, params)
        assert (refused.code, refused.reason) == ("bad_request", reason)
    assert started == []
    asyncio.run(book.book_resume(ctx, {"id": read_by("own", voices={"men": own})}))
    assert started == [None]


@pytest.mark.parametrize("status", ["paused", "error", "cancelled", "done"])
@pytest.mark.parametrize("edited", [{"model": "omnivoice"}, {"model": "auto", "language": "xx"}])
def test_a_read_book_makes_no_m4b_with_a_model_that_commercial_mode_refuses(ctx, tmp_path, monkeypatch, status, edited):
    from mimvox_engine import book

    refused_voice = voice_from(ctx, take(ctx, "omnivoice"))["id"]
    data = config.data_dir(ctx)
    licensing.load(NUMBER)
    monkeypatch.setattr(book, "_start", lambda *args: pytest.fail("a job was started"))
    settings = book._settings({"voice_id": refused_voice, "language": "en", "m4b": True})
    chapters = [{"title": "One", "text": "Hi.", "words": 1}]
    bid = book._create(data, "Novel", None, None, chapters, settings, "asked")["id"]
    made, state = book._load(data, bid)
    made["settings"].update(edited)
    book._write_book(data, bid, made)
    state["status"] = "paused"
    book._save_state(data, bid, state)
    as_read = refusal(book.book_resume, ctx, {"id": bid})  # refused for the model, before the voice
    state["status"] = status
    state["chapters"][0]["status"] = "done"
    book._save_state(data, bid, state)
    calls = [(book.book_resume, {"id": bid})]
    if status != "done":  # a finished book is only reported by its ref
        calls.append((book.book_start, {"ref": "asked"}))
    for fn, params in calls:
        refused = refusal(fn, ctx, params)
        assert (refused.code, refused.message, refused.reason) == (as_read.code, as_read.message, as_read.reason)
    if edited["model"] == "omnivoice":
        assert is_about(as_read, "OmniVoice")
    else:
        assert as_read.message == i18n.t("license.no_model", language="XX")


@pytest.mark.parametrize("role", ["narrator", "men", "model"])
@pytest.mark.parametrize("status", ["done", "paused", "error", "cancelled"])
def test_a_voice_named_in_the_request_stands_in_for_a_refused_one_only_in_a_stopped_book(
    ctx, tmp_path, monkeypatch, status, role
):
    from mimvox_engine import book

    refused_voice = voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    data = config.data_dir(ctx)
    licensing.load(NUMBER)
    started = []
    monkeypatch.setattr(book, "_start", lambda ctx, data, bid, vs, *_: started.append(vs) or "job1")
    of_book = {"men": {"voices": {"men": refused_voice}}, "model": {"model": "omnivoice"}}
    of_book = {"voice_id": own, **of_book.get(role, {"voice_id": refused_voice})}
    settings = book._settings({"language": "en", "m4b": True, "voice_id": own})
    chapters = [{"title": "One", "text": "Hi.", "words": 1}]
    bid = book._create(data, "Novel", None, None, chapters, {**settings, **of_book}, "asked")["id"]
    stored, state = book._load(data, bid)
    state["status"] = status
    state["chapters"][0]["status"] = "done"
    book._save_state(data, bid, state)

    named = {"voice_id": own, "voices": {"men": own, "women": own}, "model": "auto"}
    alone = refusal(book.book_resume, ctx, {"id": bid})
    assert alone.reason == ("commercial" if role == "model" else "personal_voice")
    if status == "done":
        told = asyncio.run(book.book_start(ctx, {"ref": "asked", **named}))
        assert (told["status"], told["job"]) == ("done", None)
    else:
        by_ref = refusal(book.book_start, ctx, {"ref": "asked", **named})
        assert (by_ref.message, by_ref.reason) == (alone.message, alone.reason)
    if status == "done" or role == "model":
        refused = refusal(book.book_resume, ctx, {"id": bid, **named})
        assert (refused.code, refused.message, refused.reason) == (alone.code, alone.message, alone.reason)
        assert started == []
    else:
        asyncio.run(book.book_resume(ctx, {"id": bid, **named}))
        assert started == [None]
    is_kept = book._load(data, bid)[0]["settings"] == stored["settings"]
    assert is_kept is (status == "done" or role == "model")


@pytest.mark.parametrize("status", ["paused", "error", "cancelled", "done"])
@pytest.mark.parametrize("model", ["auto", "omnivoice"])
def test_a_read_book_goes_on_after_a_reread_with_an_allowed_voice_but_not_with_a_refused_model(
    ctx, tmp_path, monkeypatch, status, model
):
    from mimvox_engine import book

    refused_voice = voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    data = config.data_dir(ctx)
    licensing.load(NUMBER)
    started = []
    monkeypatch.setattr(book, "_start", lambda ctx, data, bid, vs, *_: started.append(vs) or "job1")
    settings = book._settings({"language": "en", "m4b": True, "voice_id": refused_voice}) | {"model": model}
    chapters = [{"title": f"{i}", "text": "Hi.", "words": 1} for i in range(2)]
    bid = book._create(data, "Novel", None, None, chapters, settings, None)["id"]
    state = book._load(data, bid)[1]
    state["status"] = status
    for chapter in state["chapters"]:
        chapter["status"] = "done"
    book._save_state(data, bid, state)

    again = {"id": bid, "voice_id": own, "chapters": [0, 1]}
    if model == "omnivoice":
        assert refusal(book.book_reread, ctx, again).reason == "commercial"
        stored, state = book._load(data, bid)
        assert stored["settings"]["voice_id"] == refused_voice
        assert [chapter["status"] for chapter in state["chapters"]] == ["done", "done"]
        return
    asyncio.run(book.book_reread(ctx, again))
    assert book._load(data, bid)[0]["settings"]["voice_id"] == own
    real, checked = book._check_commercial, []

    async def voices_of(ctx, data, st):  # the model itself is not installed here
        await real(data, st)
        checked.append(st["voice_id"])
        return {"narrator": types.SimpleNamespace(backend=None, choice=NoFields(), ref_fields={})}

    monkeypatch.setattr(book, "_voices", voices_of)
    monkeypatch.setattr(book.tts, "check_card_free", lambda _backend: None)
    asyncio.run(book.book_resume(ctx, {"id": bid}))
    assert checked == [own] and len(started) == 1


def read_book(data, folder, **settings):
    """A finished book of two chapters with their files, and what is on disk of it."""
    from mimvox_engine import book

    chapters = [{"title": f"{i}", "text": '"Hi," he said.', "words": 3} for i in range(2)]
    settings = book._settings({"language": "en", "m4b": True, **settings})
    bid = book._create(data, "Novel", None, None, chapters, settings, None)["id"]
    state = book._load(data, bid)[1]
    state.update(status="done", m4b=str(folder / "novel.m4b"))
    files = [folder / "novel.m4b", *(folder / f"{i}.mp3" for i in range(2))]
    for path in files:
        path.write_bytes(b"sound")
    for chapter, path in zip(state["chapters"], files[1:]):
        chapter.update(status="done", path=str(path))
    book._save_state(data, bid, state)
    files += [book.book_dir(data, bid) / name for name in ("book.json", "state.json")]
    return bid, lambda: {path: path.is_file() and path.read_bytes() for path in files}


@pytest.mark.parametrize("only", [{}, {"chapters": [0]}])
@pytest.mark.parametrize(("make", "reason"), [("old", "voice_origin_unknown"), ("designed", "personal_voice")])
@pytest.mark.parametrize("role", ["narrator", "men", "women"])
@pytest.mark.parametrize("chosen", ["named", "kept"])
def test_a_reread_refused_for_a_voice_leaves_every_file(ctx, tmp_path, make, reason, role, chosen, only):
    from mimvox_engine import book

    vid = old_voice(ctx)["id"] if make == "old" else voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    licensing.load(NUMBER)
    refused = {"voice_id": vid} if role == "narrator" else {"voices": {role: vid}}
    kept = refused if chosen == "kept" else {}
    bid, on_disk = read_book(config.data_dir(ctx), tmp_path, **{"voice_id": own, **kept})
    before = on_disk()
    other = {"voices": {"women": own}} if role == "narrator" else {"voice_id": own}
    asked = {"id": bid, **(refused if chosen == "named" else other), **only}
    assert refusal(book.book_reread, ctx, asked).reason == reason
    assert on_disk() == before


@pytest.mark.parametrize("only", [{}, {"chapters": [0]}])
@pytest.mark.parametrize("why", ["voice gone", "no recording", "model missing", "model not allowed", "no search"])
def test_a_reread_that_could_not_be_read_leaves_every_file(ctx, tmp_path, monkeypatch, why, only):
    from mimvox_engine import book

    own, men = (voice_from(ctx, clip(tmp_path / f"{name}.wav"))["id"] for name in ("me", "him"))
    data = config.data_dir(ctx)
    settings = {"voice_id": own}
    if why in ("voice gone", "no recording"):
        settings["voices"] = {"men": men}
    if why == "model missing":
        settings["model"] = "voxcpm"
    if why == "model not allowed":
        licensing.load(NUMBER)
    bid, on_disk = read_book(data, tmp_path, **settings)
    made = book._load(data, bid)[0]
    if why == "model not allowed":
        made["settings"]["model"] = "omnivoice"
    made["settings"]["cast"] = "fast" if why == "no search" else None
    book._write_book(data, bid, made)
    for b in clone._ALL:
        monkeypatch.setattr(b, "_status", "missing" if why == "model missing" and b.name == "voxcpm" else "ready")
    if why == "voice gone":
        voices.voices_delete(ctx, {"id": men})
    if why == "no recording":
        data.reference(men).unlink()
    before = on_disk()

    refused = refusal(book.book_reread, ctx, {"id": bid, "voice_id": own, **only})
    expected = {
        "voice gone": ("not_found", i18n.t("voices.gone")),
        "no recording": ("not_found", i18n.t("book.no_recording")),
        "model missing": ("not_ready", i18n.t("tts.model_not_installed", model="VoxCPM2")),
        "model not allowed": ("bad_request", i18n.t("license.model", model="OmniVoice")),
        "no search": ("not_ready", i18n.t("cast.not_installed")),
    }
    assert (refused.code, refused.message) == expected[why]
    assert on_disk() == before
    alone = refusal(book.book_resume, ctx, {"id": read_again(data, bid)})
    assert (alone.code, alone.message) == expected[why], "resume refuses the same"


def read_again(data, bid):
    from mimvox_engine import book

    made, state = book._load(data, bid)
    book._reread(data, bid, made, state, {}, [0])
    return bid


class NoFields:
    def fields(self):
        return {}


@pytest.mark.parametrize(
    ("status", "is_read"), [*itertools.product(["paused", "error", "cancelled"], [False, True]), ("done", True)]
)
@pytest.mark.parametrize("why", ["voice", "model", "generation"])
def test_a_refused_resume_changes_nothing_in_the_book(ctx, tmp_path, monkeypatch, status, is_read, why):
    from mimvox_engine import book

    refused_voice = voice_from(ctx, take(ctx, "omnivoice"))["id"]
    own = voice_from(ctx, clip(tmp_path / "me.wav"))["id"]
    data = config.data_dir(ctx)
    licensing.load(NUMBER)
    settings = book._settings({"language": "en", "m4b": False, "voice_id": refused_voice if why == "voice" else own})
    settings |= {"model": "omnivoice"} if why == "model" else {}
    chapters = [{"title": f"{i}", "text": "Hi.", "words": 1, "number": None} for i in range(2)]
    bid = book._create(data, "Novel", None, None, chapters, settings, None)["id"]
    state = book._load(data, bid)[1]
    state["status"] = status
    for chapter in state["chapters"][: 2 if is_read else 1]:
        chapter["status"] = "done"
    book._save_state(data, bid, state)
    if why == "generation":

        async def voices_of(*_args):
            return {"narrator": None}

        monkeypatch.setattr(book, "_voices", voices_of)
        monkeypatch.setattr(book.tts, "check_card_free", lambda _backend: None)
        monkeypatch.setattr(book.tts, "_ACTIVE", ["job1"])
    saved = {name: (book.book_dir(data, bid) / name).read_bytes() for name in ("book.json", "state.json")}

    given = {"m4b": True, "read_titles": True, "exact_stress": True, "normox": True}
    refused = refusal(book.book_resume, ctx, {"id": bid, **given, "numbers": [1, 2], "total": 3})
    reasons = {"voice": "personal_voice", "model": "commercial", "generation": "generation"}
    assert refused.reason == reasons[why]
    assert {name: (book.book_dir(data, bid) / name).read_bytes() for name in saved} == saved


def test_an_older_voice_with_recordings_is_the_users_own(ctx):
    voice = old_voice(ctx)
    clip(config.data_dir(ctx).voice("old") / "dataset" / "part1.wav")
    assert described(ctx, voice)["origin_unknown"] is False
    trained = old_voice(ctx, "trained", trained=True, trained_at="2026-01-03T10:00:00")
    preset = old_voice(ctx, "read", preset="quick")
    imported = old_voice(ctx, "imported", trained=True, imported=True)
    assert [described(ctx, v)["origin_unknown"] for v in (trained, preset, imported)] == [False, False, True]


def test_an_export_keeps_that_the_voice_was_recorded(ctx):
    voice = old_voice(ctx)
    part = clip(config.data_dir(ctx).voice("old") / "dataset" / "part1.wav")
    for known in (True, False):
        bundle = voices.voices_export(ctx, {"id": voice["id"]})["path"]
        assert voices.voices_import(ctx, {"bundle": str(bundle)})["voice"]["origin_unknown"] is not known
        part.unlink(missing_ok=True)


def test_a_bundle_carries_the_origin(ctx):
    bundle = voices.voices_export(ctx, {"id": voice_from(ctx, take(ctx, "omnivoice"))["id"]})["path"]
    assert voices.voices_import(ctx, {"bundle": str(bundle)})["voice"]["not_commercial"] is True


@pytest.mark.parametrize("strange", [5, ["omnivoice"], {"a": 1}, None])
def test_a_strange_origin_in_voice_json_breaks_nothing(ctx, strange):
    voice = old_voice(ctx, designed_by=strange, clips_designed_by=strange, trained_on=strange)
    assert described(ctx, voice)["not_commercial"] is False


def test_the_user_can_answer_where_an_older_voice_came_from(ctx):
    voice = old_voice(ctx)

    def answer(value):
        return voices.voices_rename(ctx, {"id": voice["id"], "designed_by": value})["voice"]

    yes = answer("unknown")
    assert yes["name"] == "Old" and yes["not_commercial"] is True and yes["origin_unknown"] is False
    no = answer("none")
    assert no["not_commercial"] is False and no["origin_unknown"] is False
    assert refusal(answer, "omnivoice").code == "bad_request"


def test_an_answer_does_not_replace_what_the_engine_knows(ctx):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    error = refusal(voices.voices_rename, ctx, {"id": voice["id"], "designed_by": "none"})
    assert error.code == "bad_request"
    assert described(ctx, voice)["not_commercial"] is True


def test_takes_say_whether_they_can_be_used(ctx):
    take(ctx, "voxcpm", "20261216-101010-000000001")
    take(ctx, "omnivoice", "20261216-101011-000000001")
    takes = design.voices_design_takes(ctx, {})["takes"]
    assert [(t["model"], t["not_commercial"]) for t in takes] == [("omnivoice", True), ("voxcpm", False)]


@pytest.mark.parametrize(
    ("stored", "said"), [({}, None), ({"licence": None}, None), ({"licence": "MVX-0427193"}, "MVX-0427193")]
)
def test_takes_say_under_which_license_they_were_made(ctx, stored, said):
    file = take(ctx, "voxcpm").with_name("take.json")
    file.write_text(json.dumps(json.loads(file.read_text()) | stored))
    assert [t["licence"] for t in design.voices_design_takes(ctx, {})["takes"]] == [said]


def test_the_transcript_sidecar_name_is_no_origin(ctx, tmp_path):
    path = clip(tmp_path / "me.wav")
    path.with_suffix(reflang.SIDECAR_SUFFIX).write_text("{}")
    assert voices.origin(config.data_dir(ctx), path) == "none"


# Copies of a voice's speech


def uploaded(tmp_path, path, name="copy.wav"):
    """The file as a client downloads and uploads it: nothing but its bytes."""
    out = tmp_path / "uploads" / name
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(Path(path).read_bytes())
    return out


def origin(ctx, path):
    return voices.origin(config.data_dir(ctx), path)


def untagged(path):
    """As a version that wrote no tag left it."""
    y, sr = sf.read(path, dtype="float32")
    sf.write(path, y, sr, subtype="PCM_16")
    return path


def mixed_voice(ctx, tmp_path):
    """Part 1 is the user's own, part 2 a Personal result."""
    voice = voices.voices_create(ctx, {"name": "Mixed"})["voice"]
    add(ctx, voice, 1, clip(tmp_path / "me.wav", LONG_S))
    add(ctx, voice, 2, personal_result(tmp_path / "result.wav", LONG_S))
    return voice, config.data_dir(ctx).voice(voice["id"])


def test_a_copy_of_a_designed_sample_is_refused_on_disk_and_uploaded(ctx, tmp_path):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    ref = config.data_dir(ctx).reference(voice["id"])
    assert voice_from(ctx, uploaded(tmp_path, ref))["not_commercial"] is True
    assert origin(ctx, untagged(ref)) == "omnivoice"
    assert voice_from(ctx, ref)["not_commercial"] is True
    other = voice_from(ctx, clip(tmp_path / "me.wav"))
    voice_from(ctx, ref, into=other["id"])
    assert origin(ctx, uploaded(tmp_path, config.data_dir(ctx).reference(other["id"]))) == "unknown"


def test_a_copy_of_the_users_own_sample_carries_no_tag(ctx, tmp_path):
    for path in (clip(tmp_path / "me.wav"), take(ctx, "voxcpm")):
        ref = config.data_dir(ctx).reference(voice_from(ctx, path)["id"])
        assert voices.media.own_tag(ref) is None
        assert voice_from(ctx, ref)["not_commercial"] is False


def test_copies_of_recordings_keep_their_own_origin(ctx, tmp_path):
    _voice, vdir = mixed_voice(ctx, tmp_path)
    for n, made_by, refused in ((1, "none", False), (2, "unknown", True)):
        part = vdir / "dataset" / f"part{n}.wav"
        assert origin(ctx, uploaded(tmp_path, part)) == made_by
        assert origin(ctx, untagged(part)) == made_by
        assert voice_from(ctx, part)["not_commercial"] is refused


def test_a_recording_without_its_noise_keeps_its_origin(ctx, tmp_path):
    _voice, vdir = mixed_voice(ctx, tmp_path)
    store._swap_clean(vdir, 2, clip(tmp_path / "denoised.wav", LONG_S))
    for folder in ("dataset", "original"):
        part = vdir / folder / "part2.wav"
        assert origin(ctx, uploaded(tmp_path, part)) == "unknown"
        assert origin(ctx, untagged(part)) == "unknown"


def test_a_sample_cut_from_a_recording_keeps_its_origin(ctx, tmp_path):
    voice, vdir = mixed_voice(ctx, tmp_path)
    for n, made_by in ((2, "unknown"), (1, "none")):
        reference.set_reference(ctx, {"id": voice["id"], "part": n, "start_s": 1.0, "end_s": 17.0})
        assert meta_of(ctx, voice)["designed_by"] == made_by
        assert origin(ctx, uploaded(tmp_path, vdir / "reference.wav")) == made_by


def test_a_preview_of_a_sample_keeps_its_origin(ctx, tmp_path):
    voice, _vdir = mixed_voice(ctx, tmp_path)
    found = reference.reference_candidates(ctx, {"id": voice["id"]})["candidates"]
    by_part = {c["part"]: c["preview_path"] for c in found}
    assert origin(ctx, by_part[1]) == "none"
    assert origin(ctx, by_part[2]) == "unknown"
    assert origin(ctx, uploaded(tmp_path, by_part[2])) == "unknown"


def test_a_language_clip_keeps_its_origin(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    result = personal_result(tmp_path / "result.wav")
    for code, path in (("pl", result), ("de", tmp_path / "me.wav")):
        reference.add_reference(ctx, {"id": voice["id"], "language": code, "path": str(path)})
    vdir = config.data_dir(ctx).voice(voice["id"])
    for code, made_by in (("pl", "unknown"), ("de", "none")):
        ref = vdir / f"reference_{code}.wav"
        assert origin(ctx, uploaded(tmp_path, ref)) == made_by
        assert origin(ctx, untagged(ref)) == made_by


def from_media(ctx, voice, *paths, language=None):
    from mimvox_engine.dataset import media_ref

    said = []
    job_ctx = types.SimpleNamespace(**{**vars(ctx), "emit": lambda event, data, job=None: said.append((event, data))})
    vdir = config.data_dir(ctx).voice(voice["id"])
    asyncio.run(media_ref._job(job_ctx, "job-1", voice["id"], vdir, list(paths), language, False))
    assert [d["applied"] for event, d in said if event == "voices.media.done"] == [True], said
    return vdir


def test_the_media_pool_and_what_is_cut_from_it_keep_their_origin(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = from_media(ctx, voice, personal_result(tmp_path / "made.wav", 12.0))
    found = reference.reference_candidates(ctx, {"id": voice["id"]})["candidates"]
    previews = [c["preview_path"] for c in found if c["source"] == "media"]
    assert previews
    for path in (vdir / "reference_media.wav", vdir / "reference.wav", previews[0]):
        assert origin(ctx, uploaded(tmp_path, path)) == "unknown"
    assert origin(ctx, untagged(vdir / "reference_media.wav")) == "unknown"


def test_an_older_media_pool_is_not_called_a_recording(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = from_media(ctx, voice, clip(tmp_path / "long.wav", 12.0))
    assert meta_of(ctx, voice)["designed_by"] == "none"
    meta = store._load_meta(vdir)
    del meta["media"]["designed_by"]
    store._save_meta(vdir, meta)
    cut = {"id": voice["id"], "source": "media", "start_s": 1.0, "end_s": 9.0}
    reference.set_reference(ctx, cut)
    assert "designed_by" not in meta_of(ctx, voice)
    assert origin(ctx, vdir / "reference_media.wav") is None
    assert origin(ctx, vdir / "reference.wav") is None


def test_a_model_taken_from_a_voice_keeps_what_it_learned_from(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    data = config.data_dir(ctx)
    pth = data.rvc_model(voice["id"])[0]
    pth.parent.mkdir(parents=True, exist_ok=True)
    pth.write_bytes(b"x")
    voices.update_meta(data, voice["id"], lambda m: m.update(trained=True, trained_on="unknown"))
    assert origin(ctx, pth) == "unknown"


def stressed_take(ctx, model="voxcpm"):
    ref = take(ctx, model)
    speech = clip(ref.parent / "speech.wav", ai_generated=audio_util.ai_tag(0))
    meta = json.loads((ref.parent / "take.json").read_text())
    (ref.parent / "take.json").write_text(json.dumps({**meta, "path": "speech.wav", "exact_stress": True}))
    return ref, speech


def test_what_holostts_read_in_a_take_is_not_the_designers(ctx):
    ref, speech = stressed_take(ctx)
    assert origin(ctx, ref) == "voxcpm"
    for tagged in (True, False):
        path = speech if tagged else untagged(speech)
        assert licensing.not_commercial(origin(ctx, path))
        assert voice_from(ctx, path)["not_commercial"] is True


def test_another_file_in_a_take_keeps_its_own_tag(ctx):
    ref = take(ctx, "voxcpm")
    assert origin(ctx, personal_result(ref.parent / "other.wav")) == "unknown"
    assert origin(ctx, clip(ref.parent / "mine.wav")) == "none"


def test_a_tag_is_not_overridden_by_the_voice_it_lies_in(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    ref = config.data_dir(ctx).reference(voice["id"])
    personal_result(ref)
    assert origin(ctx, ref) == "unknown"


# Bundles


def through_a_bundle(ctx, voice):
    bundle = voices.voices_export(ctx, {"id": voice["id"]})["path"]
    return voices.voices_import(ctx, {"bundle": str(bundle)})["voice"]


def test_a_bundle_keeps_that_a_recording_was_not_commercial(ctx, tmp_path):
    voice, _vdir = mixed_voice(ctx, tmp_path)
    reference.set_reference(ctx, {"id": voice["id"], "part": 1, "start_s": 1.0, "end_s": 17.0})
    assert meta_of(ctx, voice)["designed_by"] == "none" and described(ctx, voice)["not_commercial"] is True
    again = through_a_bundle(ctx, through_a_bundle(ctx, voice))
    assert again["not_commercial"] is True
    licensing.load(NUMBER)
    assert is_refused(ctx, again)
    assert voice_from(ctx, clip(tmp_path / "new.wav"), into=again["id"])["not_commercial"] is False


def older_bundle(ctx, vid, **meta):
    """The bundle of a version before ``designed_by``: the same archive with voice.json as it is on disk."""
    from mimvox_engine import voicebundle

    voice = old_voice(ctx, vid, **meta)
    vdir = config.data_dir(ctx).voice(vid)
    clip(vdir / "dataset" / "part1.wav")
    members = {
        "reference.wav": (vdir / "reference.wav").read_bytes(),
        "voice.json": voicebundle._canonical(json.loads((vdir / "voice.json").read_text())),
    }
    files = [{"path": n, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in members.items()]
    manifest = {"format": "mimvox-voice", "version": 1, "id": vid, "name": "Old", "files": files}
    path = ctx.data_dir / f"{vid}.mimvoice"
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in {**members, "manifest.json": voicebundle._canonical(manifest)}.items():
            zf.writestr(voicebundle._zipinfo(name, len(data)), data)
    return voice, {"path": path, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.mark.parametrize("meta", [{"trained": True, "trained_at": "2026-01-03T10:00:00"}, {"preset": "quick"}])
def test_an_older_voice_gives_the_bundle_it_gave_before(ctx, meta):
    voice, before = older_bundle(ctx, "older", **meta)
    assert voices.voices_export(ctx, {"id": "older"})["sha256"] == before["sha256"]
    pathcheck.remove_tree(config.data_dir(ctx).voice("older"))
    imported = voices.voices_import(ctx, {"bundle": str(before["path"])})["voice"]
    assert imported["id"] == voice["id"] and imported["origin_unknown"] is False
    assert voices.voices_export(ctx, {"id": "older"})["sha256"] == before["sha256"]


def test_only_recordings_change_the_bundle_of_an_older_voice(ctx):
    _voice, before = older_bundle(ctx, "older")
    now = voices.voices_export(ctx, {"id": "older"})
    assert now["sha256"] != before["sha256"]
    pathcheck.remove_tree(config.data_dir(ctx).voice("older"))
    voices.voices_import(ctx, {"bundle": str(now["path"])})
    assert voices.voices_export(ctx, {"id": "older"})["sha256"] == now["sha256"]


def test_the_recordings_do_not_tell_for_a_sample_from_older_media(ctx):
    from mimvox_engine import voicebundle

    old_voice(ctx)
    vdir = config.data_dir(ctx).voice("old")
    clip(vdir / "dataset" / "part1.wav")
    store._save_meta(vdir, {"version": 1, "parts": {}, "reference": {"source": "media", "manual": True}})
    voices.voices_export(ctx, {"id": "old", "dest": str(ctx.data_dir / "old.mimvoice")})
    with zipfile.ZipFile(ctx.data_dir / "old.mimvoice") as zf:
        assert zf.read("voice.json") == voicebundle._canonical(json.loads((vdir / "voice.json").read_text()))


# Files whose tags could not be read


@pytest.fixture
def unreadable_tags(monkeypatch):
    def broken(*a, **k):
        raise EngineError("internal", "timed out", "ffmpeg timed out")

    def switch(on):
        monkeypatch.setattr(voices.media, "ffprobe_path", lambda: Path("ffprobe"))
        monkeypatch.setattr(voices.media, "_run", broken if on else RUN)

    return switch


RUN = voices.media._run


def test_a_failed_read_of_the_tags_is_logged_and_no_evidence(ctx, tmp_path, unreadable_tags, caplog):
    path = clip(tmp_path / "me.wav")
    unreadable_tags(True)
    assert origin(ctx, path) is None
    assert "me.wav" in caplog.text
    voice = voice_from(ctx, path)
    assert "designed_by" not in meta_of(ctx, voice)
    assert voice["origin_unknown"] is True and voice["not_commercial"] is False


def test_ffprobe_that_fails_is_no_evidence(ctx, tmp_path, monkeypatch):
    failed = types.SimpleNamespace(returncode=1, stdout=b"{}", stderr=b"broken")
    path = clip(tmp_path / "me.wav")
    monkeypatch.setattr(voices.media, "ffprobe_path", lambda: Path("ffprobe"))
    monkeypatch.setattr(voices.media, "_run", lambda *a, **k: failed)
    assert origin(ctx, path) is None


def test_a_broken_sidecar_is_no_evidence(ctx, tmp_path):
    (tmp_path / "out.result.json").write_text("{")
    assert origin(ctx, clip(tmp_path / "out.wav")) is None


def test_unread_tags_of_every_source_are_asked_about_and_answered(ctx, tmp_path, unreadable_tags):
    own = clip(tmp_path / "me.wav", LONG_S)
    recorded = voices.voices_create(ctx, {"name": "Recorded"})["voice"]
    with_clip, media = voice_from(ctx, own), voice_from(ctx, own)
    unreadable_tags(True)
    add(ctx, recorded, 1, own)
    reference.add_reference(ctx, {"id": with_clip["id"], "language": "pl", "path": str(clip(tmp_path / "pl.wav"))})
    from_media(ctx, media, clip(tmp_path / "media.wav", 12.0))
    unreadable_tags(False)
    for voice in (recorded, with_clip, media):
        assert described(ctx, voice)["origin_unknown"] is True, voice["name"]
        assert through_a_bundle(ctx, voice)["origin_unknown"] is True
        for value, refused in (("unknown", True), ("none", False), ("unknown", True)):
            told = voices.voices_rename(ctx, {"id": voice["id"], "designed_by": value})["voice"]
            assert told["origin_unknown"] is False and told["not_commercial"] is refused


def test_a_copy_of_a_file_whose_tags_were_not_read_is_asked_about_too(ctx, tmp_path, unreadable_tags):
    from mimvox_engine.dataset import media_ref

    own = clip(tmp_path / "me.wav")
    unreadable_tags(True)
    voice = voice_from(ctx, own)
    out = asyncio.run(media_ref.combine(ctx, {"paths": [str(own)], "remove_music": False}))
    unreadable_tags(False)
    for path in (config.data_dir(ctx).reference(voice["id"]), out["path"]):
        assert origin(ctx, uploaded(tmp_path, path)) is None


def test_an_answer_about_one_clip_changes_nothing_the_engine_knows(ctx, tmp_path, unreadable_tags):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    unreadable_tags(True)
    reference.add_reference(ctx, {"id": voice["id"], "language": "pl", "path": str(clip(tmp_path / "pl.wav"))})
    unreadable_tags(False)
    told = voices.voices_rename(ctx, {"id": voice["id"], "designed_by": "none"})["voice"]
    assert told["not_commercial"] is True and meta_of(ctx, voice)["designed_by"] == "omnivoice"


@pytest.mark.parametrize(("value", "refused"), [("unknown", True), ("none", False)])
def test_one_answer_settles_an_older_voice_with_an_unread_clip(ctx, tmp_path, unreadable_tags, value, refused):
    voice = old_voice(ctx)
    unreadable_tags(True)
    reference.add_reference(ctx, {"id": "old", "language": "pl", "path": str(clip(tmp_path / "pl.wav"))})
    unreadable_tags(False)
    assert described(ctx, voice)["origin_unknown"] is True
    for answer, not_commercial in ((value, refused), ("none" if refused else "unknown", not refused)):
        told = voices.voices_rename(ctx, {"id": "old", "designed_by": answer})["voice"]
        assert told["origin_unknown"] is False and told["not_commercial"] is not_commercial
        for name in ("reference.wav", "reference_pl.wav"):
            assert origin(ctx, config.data_dir(ctx).voice("old") / name) == answer


def test_an_answer_covers_older_clips_and_the_media_pool(ctx, tmp_path, unreadable_tags):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = config.data_dir(ctx).voice(voice["id"])
    clip(vdir / "reference_de.wav")
    unreadable_tags(True)
    from_media(ctx, voice, clip(tmp_path / "media.wav", 12.0))
    unreadable_tags(False)
    voices.voices_rename(ctx, {"id": voice["id"], "designed_by": "unknown"})
    for name in ("reference_de.wav", "reference_media.wav"):
        assert origin(ctx, vdir / name) == "unknown"
    voices.voices_rename(ctx, {"id": voice["id"], "designed_by": "none"})
    cut = {"id": voice["id"], "source": "media", "start_s": 1.0, "end_s": 9.0}
    reference.set_reference(ctx, cut)
    assert described(ctx, voice)["origin_unknown"] is False and described(ctx, voice)["not_commercial"] is False


def test_an_older_language_clip_is_not_called_a_recording_and_not_asked_about(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = config.data_dir(ctx).voice(voice["id"])
    older = clip(vdir / "reference_pl.wav")
    assert origin(ctx, older) is None
    assert described(ctx, voice)["origin_unknown"] is False
    path = str(clip(tmp_path / "pl.wav"))
    reference.add_reference(ctx, {"id": voice["id"], "language": "pl", "path": path})
    assert origin(ctx, older) == "none"


def test_a_language_clip_from_an_older_media_pool_is_not_called_a_recording(ctx, tmp_path):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    vdir = from_media(ctx, voice, clip(tmp_path / "long.wav", 12.0), language="pl")
    assert origin(ctx, vdir / "reference_pl.wav") == "none"
    meta = store._load_meta(vdir)
    del meta["media"]["designed_by"]
    store._save_meta(vdir, meta)
    reference.set_reference(ctx, {"id": voice["id"], "source": "media", "start_s": 1.0, "end_s": 9.0})
    assert origin(ctx, vdir / "reference_pl.wav") is None
    assert described(ctx, voice)["origin_unknown"] is False


# Recordings of which nobody can read what is kept


@pytest.fixture
def deny(monkeypatch):
    """The system refuses to open a file or to list a folder."""

    def refuse(name, denied):
        call = getattr(Path, name)

        def refused(path, *args, **kwargs):
            if path == denied:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return call(path, *args, **kwargs)

        monkeypatch.setattr(Path, name, refused)

    return refuse


def own_sample(ctx, tmp_path):
    """The voice of ``mixed_voice`` with a sample that is the user's own, and what is kept of its recordings."""
    voice, vdir = mixed_voice(ctx, tmp_path)
    reference.set_reference(ctx, {"id": voice["id"], "part": 1, "start_s": 1.0, "end_s": 17.0})
    return voice, vdir / "dataset" / "meta.json"


DAMAGED = {
    "empty": b"",
    "cut off": b'{"version": 1, "parts": {"1": {',
    "no text": b"\xff\xfe\x00",
    "too deep": b"[" * 200_000,
    "a list": b"[]",
    "no recordings": b'{"version": 1}',
    "a recording that is none": b'{"version": 1, "parts": {"1": {}, "2": 5}}',
}
UNREAD = {
    **{why: lambda _deny, kept, bytes_=bytes_: kept.write_bytes(bytes_) for why, bytes_ in DAMAGED.items()},
    "denied": lambda deny, kept: deny("open", kept),
    "a folder that is denied": lambda deny, kept: deny("iterdir", kept.parent),
}


@pytest.mark.parametrize("why", UNREAD)
def test_recordings_of_which_nothing_can_be_read_are_not_called_the_users_own(ctx, tmp_path, deny, why):
    voice, kept = own_sample(ctx, tmp_path)
    UNREAD[why](deny, kept)
    licensing.load(NUMBER)
    assert refusal(voices.check_commercial, config.data_dir(ctx), voice["id"]).reason == "voice_origin_unknown"


@pytest.mark.parametrize("why", ["cut off", "a recording that is none", "denied", "a folder that is denied"])
def test_a_voice_is_listed_when_nothing_can_be_read_of_its_recordings(ctx, tmp_path, deny, why):
    _voice, kept = own_sample(ctx, tmp_path)
    UNREAD[why](deny, kept)
    assert [v["origin_unknown"] for v in voices.voices_list(ctx, {})["voices"]] == [True]


@pytest.mark.parametrize("why", ["cut off", "denied", "a folder that is denied"])
def test_a_bundle_keeps_that_nothing_could_be_read_of_the_recordings(ctx, tmp_path, deny, why):
    voice, kept = own_sample(ctx, tmp_path)
    UNREAD[why](deny, kept)
    assert through_a_bundle(ctx, voice)["origin_unknown"] is True


@pytest.mark.parametrize("why", ["cut off", "denied"])
def test_a_copy_of_a_recording_of_which_nothing_can_be_read_is_not_called_the_users_own(ctx, tmp_path, deny, why):
    _voice, kept = own_sample(ctx, tmp_path)
    UNREAD[why](deny, kept)
    assert origin(ctx, kept.with_name("part1.wav")) is None


def old_sample_from_media(ctx):
    """What is kept of its recordings tells it."""
    voice = old_voice(ctx)
    kept = config.data_dir(ctx).voice("old") / "dataset" / "meta.json"
    kept.parent.mkdir()
    kept.write_text(json.dumps({"version": 1, "parts": {}, "reference": {"source": "media", "manual": True}}))
    return voice, kept


@pytest.mark.parametrize("why", ["cut off", "denied"])
def test_an_older_sample_is_asked_about_when_nothing_tells_that_it_is_from_media(ctx, deny, why):
    voice, kept = old_sample_from_media(ctx)
    assert described(ctx, voice)["origin_unknown"] is False
    UNREAD[why](deny, kept)
    assert described(ctx, voice)["origin_unknown"] is True


@pytest.mark.parametrize("why", DAMAGED)
@pytest.mark.parametrize(("value", "refused"), [("unknown", True), ("none", False)])
def test_one_answer_settles_recordings_whose_list_is_damaged(ctx, tmp_path, deny, why, value, refused):
    voice, kept = own_sample(ctx, tmp_path)
    UNREAD[why](deny, kept)
    voices.voices_rename(ctx, {"id": voice["id"], "designed_by": value})
    store.dataset_summary(ctx, {"voice_id": voice["id"]})
    told = described(ctx, voice)
    assert (told["origin_unknown"], told["not_commercial"]) == (False, refused)


def from_files(ctx, voice, new):
    from mimvox_engine.dataset import media_ref

    said = []
    job_ctx = types.SimpleNamespace(**{**vars(ctx), "emit": lambda event, data, job=None: said.append(data)})
    vdir = config.data_dir(ctx).voice(voice)
    asyncio.run(media_ref._job(job_ctx, "job-1", voice, vdir, [new], None, False))
    return said[-1]


ASKS = {
    "dataset.add": lambda ctx, v, new: store.dataset_add(ctx, {"voice_id": v, "part_index": 3, "path": str(new)}),
    "dataset.remove": lambda ctx, v, _new: store.dataset_remove(ctx, {"voice_id": v, "part_index": 2}),
    "dataset.clean": lambda ctx, v, new: store._swap_clean(config.data_dir(ctx).voice(v), 1, new),
    "dataset.summary": lambda ctx, v, _new: store.dataset_summary(ctx, {"voice_id": v}),
    "voices.reference_candidates": lambda ctx, v, _new: reference.reference_candidates(ctx, {"id": v}),
    "voices.set_reference": lambda ctx, v, _new: reference.set_reference(
        ctx, {"id": v, "part": 1, "start_s": 1.0, "end_s": 9.0}
    ),
    "voices.reference_from_media": from_files,
}


@pytest.mark.parametrize("ask", ASKS)
def test_recordings_whose_list_was_damaged_stay_of_unknown_origin_when_it_is_written_anew(ctx, tmp_path, ask):
    voice, kept = own_sample(ctx, tmp_path)
    kept.write_bytes(DAMAGED["cut off"])
    ASKS[ask](ctx, voice["id"], clip(tmp_path / "new.wav", LONG_S))
    assert json.loads(kept.read_bytes())["parts"]
    assert described(ctx, voice)["origin_unknown"] is True


@pytest.mark.parametrize("ask", ["dataset.summary", "voices.reference_candidates"])
def test_recordings_whose_list_was_damaged_are_measured_again(ctx, tmp_path, ask):
    voice, kept = own_sample(ctx, tmp_path)
    kept.write_bytes(DAMAGED["cut off"])
    ASKS[ask](ctx, voice["id"], None)
    parts = json.loads(kept.read_bytes())["parts"].values()
    assert [(part["verdict"], part["issues"], len(part["cands"])) for part in parts] == [("ok", [], 1)] * 2


@pytest.mark.parametrize("why", ["denied", "a folder that is denied"])
@pytest.mark.parametrize("ask", ["an answer", *ASKS])
def test_nothing_is_written_over_what_the_system_does_not_let_be_read(ctx, tmp_path, monkeypatch, deny, why, ask):
    voice, kept = own_sample(ctx, tmp_path)
    folder, new = config.data_dir(ctx).voice(voice["id"]), clip(tmp_path / "new.wav", LONG_S)
    before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    UNREAD[why](deny, kept)
    asked = ASKS.get(ask, lambda ctx, v, _new: voices.voices_rename(ctx, {"id": v, "designed_by": "none"}))
    try:
        reason = asked(ctx, voice["id"], new).get("reason")
    except PermissionError as refused:
        reason = system_error(refused).reason
    monkeypatch.undo()
    assert reason == "path.denied"
    assert {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()} == before


@SOME_READINGS
def test_a_voice_is_judged_on_one_reading_of_its_recordings(ctx, tmp_path, monkeypatch, refused):
    voice, kept = own_sample(ctx, tmp_path)
    licensing.load(NUMBER)
    refuse_readings(monkeypatch, kept, refused)
    said = refusal(voices.check_commercial, config.data_dir(ctx), voice["id"]).reason
    assert said == ("voice_origin_unknown" if refused[0] else "personal_voice")


@SOME_READINGS
def test_a_voice_is_listed_as_one_reading_of_its_recordings_says(ctx, tmp_path, monkeypatch, refused):
    _voice, kept = own_sample(ctx, tmp_path)
    refuse_readings(monkeypatch, kept, refused)
    (listed,) = voices.voices_list(ctx, {})["voices"]
    assert (listed["not_commercial"], listed["origin_unknown"]) == (not refused[0], refused[0])


@SOME_READINGS
def test_an_older_sample_is_judged_on_one_reading_of_its_recordings(ctx, monkeypatch, refused):
    voice, kept = old_sample_from_media(ctx)
    refuse_readings(monkeypatch, kept, refused)
    assert described(ctx, voice)["origin_unknown"] is refused[0]


@SOME_READINGS
def test_a_copy_of_an_older_sample_from_media_is_never_called_the_users_own(ctx, monkeypatch, refused):
    voice, kept = old_sample_from_media(ctx)
    refuse_readings(monkeypatch, kept, refused)
    assert origin(ctx, config.data_dir(ctx).reference(voice["id"])) is None


@SOME_READINGS
def test_a_bundle_tells_what_one_reading_of_the_recordings_says(ctx, monkeypatch, refused):
    voice = old_voice(ctx)
    kept = clip(config.data_dir(ctx).voice("old") / "dataset" / "part1.wav").with_name("meta.json")
    kept.write_text(json.dumps({"version": 1, "parts": {"1": {}}}))
    refuse_readings(monkeypatch, kept, refused)
    assert through_a_bundle(ctx, voice)["origin_unknown"] is refused[0]


@pytest.mark.parametrize("times", [1, 2, 3])
def test_a_list_of_recordings_that_is_denied_for_a_moment_is_read_nevertheless(ctx, tmp_path, monkeypatch, times):
    """As on Windows while another program replaces it."""
    voice, kept = own_sample(ctx, tmp_path)
    refuse_readings(monkeypatch, kept, [True] * times, errno.EACCES)
    told = described(ctx, voice)
    assert (told["not_commercial"], told["origin_unknown"]) == (True, False)


def test_a_list_of_recordings_that_stays_denied_holds_nobody_up_for_long(ctx, tmp_path, monkeypatch, deny):
    voice, kept = own_sample(ctx, tmp_path)
    deny("open", kept)
    waits = []
    monkeypatch.setattr(store.time, "sleep", waits.append)
    assert described(ctx, voice)["origin_unknown"] is True
    assert sum(waits) < 0.1


def test_a_voice_without_recordings_is_not_asked_about_when_their_list_is_denied(ctx, tmp_path, deny):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    kept = config.data_dir(ctx).voice(voice["id"]) / "dataset" / "meta.json"
    kept.write_text('{"version": 1, "parts": {}}')
    deny("open", kept)
    assert described(ctx, voice)["origin_unknown"] is False


def test_an_older_voice_is_refused_while_the_system_does_not_let_its_sample_be_looked_at(ctx, monkeypatch, deny):
    voice, there = old_voice(ctx), Path.is_file
    sample = config.data_dir(ctx).reference("old")
    deny("stat", sample)
    monkeypatch.setattr(Path, "is_file", lambda path: path != sample and there(path))  # it says so of what is denied
    licensing.load(NUMBER)
    assert refusal(voices.check_commercial, config.data_dir(ctx), voice["id"]).reason == "voice_origin_unknown"


LATER_READINGS = pytest.mark.parametrize("refused", [which for which in SUBSETS if not which[0]], ids=str)


@LATER_READINGS
def test_an_answer_is_taken_only_for_what_one_reading_of_the_recordings_leaves_open(
    ctx, tmp_path, monkeypatch, refused
):
    voice = voice_from(ctx, clip(tmp_path / "me.wav"))
    add(ctx, voice, 1, clip(tmp_path / "part.wav", LONG_S))
    refuse_readings(monkeypatch, config.data_dir(ctx).voice(voice["id"]) / "dataset" / "meta.json", refused)
    error = refusal(voices.voices_rename, ctx, {"id": voice["id"], "designed_by": "unknown"})
    assert error.message == "'designed_by' is only for a voice with origin_unknown"


@LATER_READINGS
def test_another_answer_leaves_a_sample_that_the_recordings_show_to_be_the_users_own(ctx, monkeypatch, refused):
    voice = old_voice(ctx, designed_by_user=["reference_pl.wav"], clips_designed_by={"pl": "none"})
    kept = clip(config.data_dir(ctx).voice("old") / "dataset" / "part1.wav").with_name("meta.json")
    kept.write_text(json.dumps({"version": 1, "parts": {"1": {}}}))
    refuse_readings(monkeypatch, kept, refused)
    voices.voices_rename(ctx, {"id": "old", "designed_by": "unknown"})
    known = meta_of(ctx, voice)
    assert (known["clips_designed_by"], known.get("designed_by")) == ({"pl": "unknown"}, None)


def test_a_path_in_another_case_finds_the_voice(ctx):
    voice = voice_from(ctx, take(ctx, "omnivoice"))
    ref = untagged(config.data_dir(ctx).reference(voice["id"]))
    other = ref.parent.with_name(ref.parent.name.upper()) / "Reference.wav"
    if not other.is_file():
        pytest.skip("a disk that tells upper from lower case")
    assert origin(ctx, other) == "omnivoice"


APPLIO = """import os, pathlib, sys
args = sys.argv[1:]
logs = pathlib.Path(os.environ["APPLIO_LOGS_DIR"]) / args[args.index("--model-name") + 1]
logs.mkdir(parents=True, exist_ok=True)
if args[0] == "train":
    (logs / f"{logs.name}_3e_9s.pth").write_bytes(b"x")
    (logs / f"{logs.name}.index").write_bytes(b"x")
"""


def test_a_training_stores_what_the_model_learned_from(ctx, tmp_path):
    from mimvox_engine.training import handlers as training

    voice, vdir = mixed_voice(ctx, tmp_path)
    applio = tmp_path / "applio"
    applio.mkdir()
    (applio / "core.py").write_text(APPLIO)
    ctx.runtime["paths"]["applio"], ctx.runtime["python"]["rvc"] = str(applio), sys.executable
    ctx.canceled = lambda job: False
    said = []
    ctx.emit = lambda event, data, job=None: said.append((event, data.get("voice_id")))

    def train():
        asyncio.run(training._train(ctx, "job-1", training._Run(), voice["id"], vdir, 3, 40.0, 0.0, None))
        return meta_of(ctx, voice)

    meta = train()
    assert set(said) == {("train.progress", voice["id"]), ("train.done", voice["id"])}
    assert meta["trained"] is True and meta["trained_on"] == "unknown"
    store.dataset_remove(ctx, {"voice_id": voice["id"], "part_index": 2})
    assert described(ctx, voice)["not_commercial"] is True
    assert "trained_on" not in train()
    assert described(ctx, voice)["not_commercial"] is False
