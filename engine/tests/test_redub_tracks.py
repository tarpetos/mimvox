import asyncio
import json
import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import audio_util as au
from mimvox_engine import config, licensing, media, results, rvc, speakers, speech, tts, zsvc
from mimvox_engine.redub import handlers, render, tracks, video
from mimvox_engine.registry import EngineError

SR = 48000
needs_ffmpeg = pytest.mark.skipif(
    media.ffmpeg_path() is None or media.ffprobe_path() is None, reason="needs ffmpeg and ffprobe"
)


class Ctx:
    def __init__(self, tmp_path):
        self.data_dir = str(tmp_path / "data")
        self.runtime = {}
        self.events = []
        self.jobs = {}

    def emit(self, event, data, job=None):
        self.events.append((event, data))

    def start_job(self, fn):
        job = f"job-{len(self.jobs) + 1}"
        self.jobs[job] = fn
        return job

    def finish(self, started):
        asyncio.run(self.jobs[started["job"]](started["job"]))
        event, done = self.events[-1]
        assert event == "redub.done", done
        return done


class FakeWorker:
    """Half of the mix is speech, a quarter music and a quarter effects; the first second of the speech is one person's
    and the rest another's."""

    async def separate_tracks(self, audio_npy, outs, seconds, progress):
        mix = np.load(audio_npy)
        for name, share in (("speech", 0.5), ("music", 0.25), ("effects", 0.25)):
            np.save(outs[name], mix * share)
        progress("split", 100)
        return {"device": "cpu"}

    async def separate_speakers(self, speech_npy, folder, seconds, progress):
        speech_ = np.load(speech_npy)
        files = []
        for k, part in enumerate((slice(0, SR), slice(SR, None))):
            y = np.zeros_like(speech_)
            y[:, part] = speech_[:, part]
            files.append(str(Path(folder) / f"speaker-{k + 1}.npy"))
            np.save(files[-1], y)
        progress("speakers", 100)
        return {"device": "cpu", "files": files}


def sine(path, seconds, hz=220, comment=None):
    t = np.arange(int(seconds * SR)) / SR
    y = np.stack([0.3 * np.sin(2 * np.pi * hz * t), 0.2 * np.sin(2 * np.pi * 1.5 * hz * t)]).astype(np.float32)
    with sf.SoundFile(path, "w", SR, 2, "PCM_16") as out:
        if comment:
            out.comment = comment
        out.write(y.T)
    return y


@pytest.fixture
def split(tmp_path, monkeypatch):
    """(ctx, the project, the source's samples) of a recording of 3 s."""
    ctx = Ctx(tmp_path)
    monkeypatch.setattr(speech, "tracks_ready", lambda _root: True)
    monkeypatch.setattr(speech, "get", lambda runtime, root: FakeWorker())
    source = tmp_path / "scene.wav"
    y = sine(source, 3.0)
    done = ctx.finish(asyncio.run(tracks.redub_tracks(ctx, {"path": str(source)})))
    assert not any((tmp_path / "data" / "tmp").glob("job-*"))
    return ctx, done["project"], y


def whole(project):
    """The edit that changes nothing."""
    seconds = project["duration_s"]
    return [
        {"clips": [{"file": x["file"], "start_s": 0.0, "offset_s": 0.0, "length_s": seconds}]}
        for x in project["tracks"]
    ]


def preview(ctx, project, edit):
    got = asyncio.run(tracks.redub_tracks_preview(ctx, {"project": project["id"], "tracks": edit}))
    y, sr = sf.read(got["path"], dtype="float32", always_2d=True)
    assert sr == SR and len(y) == round(got["duration_s"] * SR)
    return y.T


def test_without_the_models_it_says_what_to_install(tmp_path):
    sine(tmp_path / "a.wav", 1.0)
    with pytest.raises(EngineError) as err:
        asyncio.run(tracks.redub_tracks(Ctx(tmp_path), {"path": str(tmp_path / "a.wav")}))
    assert (err.value.code, err.value.reason) == ("not_ready", "tracks_missing")
    assert "Settings > Modules" in err.value.message


@pytest.fixture
def commercial():
    yield lambda: licensing.load(427193)
    licensing.load(None)


@needs_ffmpeg
def test_commercial_mode_takes_no_personal_speech(split, tmp_path, commercial):
    ctx, project, _ = split
    personal = tmp_path / "personal.wav"
    sine(personal, 1.0, comment=au.AI_TAG)
    params = {"project": project["id"], "path": str(personal)}
    added = asyncio.run(tracks.redub_tracks_add(ctx, params))
    own = {"clips": [{"file": added["file"], "start_s": 0.0, "offset_s": 0.0, "length_s": 1.0}]}
    export = {"project": project["id"], "output_format": "flac"}

    commercial()
    edit = [*whole(project), own]
    preview(ctx, project, edit)
    for handler, asked in (
        (tracks.redub_tracks, params),
        (tracks.redub_tracks_add, params),
        (tracks.redub_tracks_export, {**export, "tracks": edit}),
    ):
        with pytest.raises(EngineError) as err:
            asyncio.run(handler(ctx, asked))
        assert err.value.reason == "personal_file"

    edit = [*whole(project), {**own, "muted": True}]
    done = ctx.finish(asyncio.run(tracks.redub_tracks_export(ctx, {**export, "tracks": edit})))
    assert Path(done["path"]).is_file()
    again = ctx.finish(asyncio.run(tracks.redub_tracks(ctx, {"path": str(tmp_path / "scene.wav")})))
    assert again["project"]["id"] != project["id"]


@needs_ffmpeg
def test_a_split_gives_a_track_for_each_speaker_music_and_effects(split):
    _, project, y = split
    assert [(x["track"], x.get("number")) for x in project["tracks"]] == [
        ("speaker", 1),
        ("speaker", 2),
        ("music", None),
        ("effects", None),
    ]
    assert (project["duration_s"], project["has_video"]) == (3.0, False)
    total = sum(sf.read(x["path"], dtype="float32")[0].T for x in project["tracks"])
    assert np.abs(total - y).max() < 1e-3
    peaks = np.frombuffer(Path(project["tracks"][0]["peaks"]).read_bytes(), dtype=np.uint8)
    assert len(peaks) == 150 and peaks[:50].min() > 90 and peaks[50:].max() == 0


@needs_ffmpeg
def test_the_mix_of_an_untouched_split_is_the_recording(split):
    ctx, project, y = split
    fade = int(tracks.FADE_S * SR)
    assert np.abs(preview(ctx, project, whole(project)) - y)[:, fade:-fade].max() < 1e-3


@needs_ffmpeg
def test_muted_and_removed_parts_are_not_heard(split):
    ctx, project, y = split
    edit = whole(project)
    edit[2]["muted"] = True
    file = project["tracks"][0]["file"]
    edit[0]["clips"] = [
        {"file": file, "start_s": 0.0, "offset_s": 0.0, "length_s": 0.25},
        {"file": file, "start_s": 0.75, "offset_s": 0.75, "length_s": 2.25},
    ]
    got = preview(ctx, project, edit)
    assert np.abs(got[:, SR // 2 - 4800 : SR // 2] - y[:, SR // 2 - 4800 : SR // 2] * 0.25).max() < 1e-3
    assert np.abs(got[:, 2 * SR : 2 * SR + 4800] - y[:, 2 * SR : 2 * SR + 4800] * 0.75).max() < 1e-3


@needs_ffmpeg
def test_own_audio_is_heard_where_it_was_put_and_makes_a_recording_longer(split, tmp_path):
    ctx, project, _ = split
    own = sine(tmp_path / "own.wav", 1.0, hz=500)
    added = asyncio.run(tracks.redub_tracks_add(ctx, {"project": project["id"], "path": str(tmp_path / "own.wav")}))
    assert (added["duration_s"], added["name"]) == (1.0, "own.wav") and Path(added["peaks"]).stat().st_size == 50
    edit = [{"clips": [{"file": added["file"], "start_s": 2.5, "offset_s": 0.0, "length_s": 1.0}]}]
    got = preview(ctx, project, edit)
    assert got.shape[1] == round(3.5 * SR) and not got[:, : int(2.5 * SR)].any()
    fade = int(tracks.FADE_S * SR)
    assert np.abs(got[:, int(2.5 * SR) :] - own)[:, fade:-fade].max() < 1e-3


@needs_ffmpeg
def test_only_the_last_preview_is_kept(split):
    ctx, project, _ = split
    edit = whole(project)
    preview(ctx, project, edit)
    edit[0]["muted"] = True
    preview(ctx, project, edit)
    assert len(list(Path(project["folder"]).glob("preview-*"))) == 1


@needs_ffmpeg
def test_an_export_is_a_result_with_the_license_of_what_is_heard(split, tmp_path):
    ctx, project, _ = split
    sine(tmp_path / "made.wav", 1.0, comment=au.ai_tag((427193,)))
    added = asyncio.run(tracks.redub_tracks_add(ctx, {"project": project["id"], "path": str(tmp_path / "made.wav")}))
    own = {"clips": [{"file": added["file"], "start_s": 0.0, "offset_s": 0.0, "length_s": 1.0}]}
    for edit, made in (([*whole(project), {**own, "muted": True}], False), ([*whole(project), own], True)):
        params = {"project": project["id"], "tracks": edit, "output_format": "flac"}
        done = ctx.finish(asyncio.run(tracks.redub_tracks_export(ctx, params)))
        assert (done["mode"], done["video_path"], Path(done["path"]).suffix) == ("tracks", None, ".flac")
        side = json.loads(results.sidecar_path(done["path"]).read_text(encoding="utf-8"))
        assert (side["mode"], side["source_name"], side["ai_generated"]) == ("tracks", "scene.wav", made)
        assert side["licence"] == ("MVX-0427193" if made else None)
        assert media.is_ai_generated(done["path"]) is made


@needs_ffmpeg
def test_a_canceled_video_export_leaves_no_result(split, monkeypatch):
    ctx, project, _ = split
    outputs = Path(ctx.data_dir) / "outputs"

    def stopped(*_args):
        raise asyncio.CancelledError

    monkeypatch.setattr(video, "options", lambda *_args: SimpleNamespace(video=True, container="mp4"))
    monkeypatch.setattr(video, "mux", stopped)
    params = {"project": project["id"], "tracks": whole(project), "output": "video"}
    started = asyncio.run(tracks.redub_tracks_export(ctx, params))
    asyncio.run(ctx.jobs[started["job"]](started["job"]))
    event, data = ctx.events[-1]
    assert (event, data["code"]) == ("redub.error", "cancelled")
    assert not list(outputs.glob("*"))

    monkeypatch.setattr(video, "mux", lambda _source, _wav, dest, *_args: dest.write_bytes(b"video"))
    done = ctx.finish(asyncio.run(tracks.redub_tracks_export(ctx, params)))
    assert Path(done["video_path"]) == Path(done["path"]).with_suffix(".mp4")
    assert Path(done["video_path"]).read_bytes() == b"video"
    assert not any((Path(ctx.data_dir) / "tmp").glob("job-*"))


@needs_ffmpeg
@pytest.mark.parametrize(
    ("edit", "words"),
    [
        ([], "no sound left"),
        ([{"muted": True, "clips": []}], "no sound left"),
        ([{"clips": [{"file": "../project.json", "length_s": 1}]}], "file of this project"),
        ([{"clips": [{"file": "music.flac", "length_s": -1}]}], "number of seconds"),
        ([{"clips": 5}], "must be a list"),
        (None, "must be a list"),
    ],
)
def test_a_wrong_edit_is_refused(split, edit, words):
    ctx, project, _ = split
    with pytest.raises(EngineError, match=words):
        preview(ctx, project, edit)


@pytest.mark.parametrize("pid", ["../../voices", "0123456789ab", None])
def test_a_project_that_is_not_there(tmp_path, pid):
    with pytest.raises(EngineError):
        asyncio.run(tracks.redub_tracks_preview(Ctx(tmp_path), {"project": pid, "tracks": []}))


def test_the_projects_used_last_are_kept(tmp_path):
    data = config.DataDir(tmp_path)
    for i in range(tracks.KEEP + 2):
        folder = data.tracks / f"{i:012x}"
        folder.mkdir(parents=True)
        info = folder / "project.json"
        info.write_text("{}", encoding="utf-8")
        os.utime(info, (1000 + i, 1000 + i))
    tracks._forget_old(data)
    assert sorted(int(p.name, 16) for p in data.tracks.iterdir()) == list(range(2, tracks.KEEP + 2))


def test_the_projects_still_needed_are_kept_beside_the_last_ones(tmp_path):
    data = config.DataDir(tmp_path)
    for i in range(tracks.KEEP + 3):
        folder = data.tracks / f"{i:012x}"
        folder.mkdir(parents=True)
        info = folder / "project.json"
        info.write_text("{}", encoding="utf-8")
        os.utime(info, (1000 + i, 1000 + i))
    tracks._forget_old(data, [f"{0:012x}", f"{2:012x}"])
    left = sorted(int(p.name, 16) for p in data.tracks.iterdir())
    assert left == [0, 2, *range(3, tracks.KEEP + 3)]


@pytest.mark.parametrize("keep", ["0123456789ab", [1]])
def test_the_projects_to_keep_are_a_list_of_ids(tmp_path, keep):
    source = tmp_path / "a.wav"
    source.write_bytes(b"RIFF")
    with pytest.raises(EngineError, match="keep"):
        asyncio.run(tracks.redub_tracks(Ctx(tmp_path), {"path": str(source), "keep": keep}))


class Converter:
    """Both converters: a loud tone as long as the clip, over its silence too."""

    turns = None

    def __init__(self):
        self.seconds = []

    async def convert(self, src, dst, *_args, **_kwargs):
        info = sf.info(src)
        self.seconds.append(info.duration)
        t = np.arange(info.frames) / info.samplerate
        au.write_wav(dst, 0.9 * np.sin(2 * np.pi * 330 * t), info.samplerate)
        return 0.1


@pytest.fixture
def converter(monkeypatch):
    made = Converter()
    monkeypatch.setattr(rvc, "get", lambda _runtime: made)
    monkeypatch.setattr(zsvc, "get", lambda _runtime, _root: made)
    monkeypatch.setattr(tts, "_RVC_STATUS", ["ready"])
    return made


def saved_voice(ctx, trained=True, designed_by="none"):
    data = config.data_dir(ctx)
    folder = data.voice("anna")
    folder.mkdir(parents=True)
    meta = {"id": "anna", "name": "Anna", "language": "en", "trained": trained, "designed_by": designed_by}
    (folder / "voice.json").write_text(json.dumps(meta), encoding="utf-8")
    sine(data.reference("anna"), 1.0)
    if trained:
        data.rvc_model("anna")[0].parent.mkdir()
        data.rvc_model("anna")[0].write_bytes(b"x")


def piece(file, start, offset, length):
    return {"file": file, "start_s": start, "offset_s": offset, "length_s": length}


def ask_voice(ctx, project, *clips):
    params = {"project": project["id"], "clips": list(clips), "voice_id": "anna"}
    return asyncio.run(tracks.redub_tracks_voice(ctx, params))


def tags_of(project):
    return json.loads((Path(project["folder"]) / "project.json").read_text(encoding="utf-8"))["tags"]


def loudness(y):
    return float(np.sqrt(np.mean(y**2)))


@needs_ffmpeg
@pytest.mark.parametrize("trained", [True, False])
def test_a_whole_track_gets_another_voice_where_it_speaks(split, converter, trained):
    ctx, project, y = split
    saved_voice(ctx, trained)
    file = project["tracks"][0]["file"]
    done = ctx.finish(ask_voice(ctx, project, piece(file, 0.0, 0.0, 3.0)))
    added = done["added"]
    assert (done["mode"], done["project"], done["voice_id"]) == ("tracks_voice", project["id"], "anna")
    assert (done["path"], done["start_s"], done["duration_s"]) == (added["path"], 0.0, 3.0)
    assert (added["name"], added["duration_s"], Path(added["peaks"]).stat().st_size) == ("Anna", 3.0, 150)
    assert {data["stage"] for event, data in ctx.events if event == "redub.progress"} >= {"decode", "convert", "save"}

    got, _ = sf.read(added["path"], dtype="float32")
    assert got.shape == (3 * SR,) and not got[int(1.3 * SR) :].any()
    assert loudness(got[4800:43200]) == pytest.approx(loudness(y.mean(axis=0)[4800:43200] / 2), rel=0.05)
    assert sum(converter.seconds) < 1.5

    assert tags_of(project)[added["file"]] == au.AI_TAG
    assert not list((Path(ctx.data_dir) / "outputs").glob("*")) and not any((Path(ctx.data_dir) / "tmp").iterdir())
    heard = preview(ctx, project, [{"clips": [piece(added["file"], 0.0, 0.0, 3.0)]}])
    assert np.abs(heard[0] - got)[400:-400].max() < 1e-3


@needs_ffmpeg
def test_a_part_of_a_track_gets_another_voice(split, converter):
    ctx, project, _ = split
    saved_voice(ctx)
    file = project["tracks"][1]["file"]
    done = ctx.finish(ask_voice(ctx, project, piece(file, 0.5, 0.5, 1.25)))
    got, _ = sf.read(done["path"], dtype="float32")
    assert (done["start_s"], len(got)) == (0.5, round(1.25 * SR))
    assert not got[: SR // 5].any() and loudness(got[-SR // 2 :]) > 0.05


@needs_ffmpeg
def test_a_part_in_the_middle_of_a_word_keeps_its_ends(split, converter, monkeypatch):
    ctx, project, _ = split
    saved_voice(ctx)
    convert = converter.convert

    async def cut(src, dst, *_args, **_kwargs):
        await convert(src, dst)
        y, sr = sf.read(dst)
        y[: sr // 25] = y[-sr // 50 :] = 0
        au.write_wav(dst, y, sr)

    monkeypatch.setattr(converter, "convert", cut)
    done = ctx.finish(ask_voice(ctx, project, piece(project["tracks"][0]["file"], 0.3, 0.3, 0.4)))
    got, _ = sf.read(done["path"], dtype="float32")
    assert (done["start_s"], len(got)) == (0.3, round(0.4 * SR))
    assert min(loudness(got[480:960]), loudness(got[-960:-480])) > 0.9 * loudness(got[4800:-4800])


@needs_ffmpeg
def test_a_quiet_part_stays_quiet_beside_a_loud_one(split, converter, tmp_path):
    ctx, project, _ = split
    saved_voice(ctx)
    y = sine(tmp_path / "own.wav", 2.0)
    y[:, SR:] /= 10
    sf.write(tmp_path / "own.wav", y.T, SR)
    params = {"project": project["id"], "path": str(tmp_path / "own.wav")}
    own = asyncio.run(tracks.redub_tracks_add(ctx, params))
    done = ctx.finish(ask_voice(ctx, project, piece(own["file"], 0.0, 1.0, 1.0)))
    got, _ = sf.read(done["path"], dtype="float32")
    assert loudness(got) == pytest.approx(loudness(y.mean(axis=0)[SR:]), rel=0.1)


@needs_ffmpeg
def test_between_two_clips_the_new_voice_is_silent(split, converter):
    ctx, project, _ = split
    saved_voice(ctx)
    file = project["tracks"][0]["file"]
    done = ctx.finish(ask_voice(ctx, project, piece(file, 2.0, 0.6, 0.4), piece(file, 1.0, 0.0, 0.5)))
    got, _ = sf.read(done["path"], dtype="float32")
    assert (done["start_s"], len(got)) == (1.0, round(1.4 * SR))
    assert not got[SR // 2 : SR].any()
    assert loudness(got[: SR // 2]) > 0.05 and loudness(got[SR:]) > 0.05


@needs_ffmpeg
def test_a_new_voice_in_commercial_mode_carries_the_license(split, converter, commercial):
    ctx, project, _ = split
    saved_voice(ctx)
    commercial()
    done = ctx.finish(ask_voice(ctx, project, piece(project["tracks"][0]["file"], 0.0, 0.0, 1.0)))
    assert tags_of(project)[done["added"]["file"]] == au.ai_tag((427193,))
    edit = [{"clips": [piece(done["added"]["file"], 0.0, 0.0, 1.0)]}]
    params = {"project": project["id"], "tracks": edit, "output_format": "flac"}
    saved = ctx.finish(asyncio.run(tracks.redub_tracks_export(ctx, params)))
    side = json.loads(results.sidecar_path(saved["path"]).read_text(encoding="utf-8"))
    assert (side["ai_generated"], side["licence"]) == (True, "MVX-0427193")


@needs_ffmpeg
def test_commercial_mode_refuses_a_personal_voice_and_a_personal_source(split, converter, commercial, tmp_path):
    ctx, project, _ = split
    saved_voice(ctx, designed_by="omnivoice")
    sine(tmp_path / "personal.wav", 1.0, comment=au.AI_TAG)
    params = {"project": project["id"], "path": str(tmp_path / "personal.wav")}
    added = asyncio.run(tracks.redub_tracks_add(ctx, params))
    commercial()
    for file, reason in ((project["tracks"][0]["file"], "personal_voice"), (added["file"], "personal_file")):
        with pytest.raises(EngineError) as err:
            ask_voice(ctx, project, piece(file, 0.0, 0.0, 1.0))
        assert err.value.reason == reason


@needs_ffmpeg
@pytest.mark.parametrize(
    ("trained", "status", "answer"),
    [
        (True, "missing", ("not_ready", "loading")),
        (True, "paused", ("not_ready", "paused")),
        (False, "ready", ("bad_request", "not_trained")),
    ],
)
def test_a_new_voice_without_its_converter_is_refused(split, converter, monkeypatch, trained, status, answer):
    ctx, project, _ = split
    saved_voice(ctx, trained)
    monkeypatch.setattr(tts, "_RVC_STATUS", [status])
    monkeypatch.setattr(zsvc, "get", lambda _runtime, _root: None)
    with pytest.raises(EngineError) as err:
        ask_voice(ctx, project, piece(project["tracks"][0]["file"], 0.0, 0.0, 1.0))
    assert (err.value.code, err.value.reason) == answer


def ended(ctx, started):
    asyncio.run(ctx.jobs[started["job"]](started["job"]))
    event, data = ctx.events[-1]
    assert event == "redub.error"
    return data


@needs_ffmpeg
@pytest.mark.parametrize("at", ["asked", "at work"])
def test_a_new_voice_for_a_removed_project(split, converter, monkeypatch, at):
    ctx, project, _ = split
    saved_voice(ctx)
    clip = piece(project["tracks"][0]["file"], 0.0, 0.0, 1.0)
    if at == "asked":
        shutil.rmtree(project["folder"])
        with pytest.raises(EngineError) as err:
            ask_voice(ctx, project, clip)
        assert (err.value.code, err.value.reason) == ("not_found", "tracks_gone")
        return
    convert = render.convert

    async def removed(*args):
        shutil.rmtree(project["folder"])
        return await convert(*args)

    monkeypatch.setattr(render, "convert", removed)
    data = ended(ctx, ask_voice(ctx, project, clip))
    assert (data["code"], data["reason"]) == ("not_found", "tracks_gone")
    assert not Path(project["folder"]).exists()


@needs_ffmpeg
def test_a_new_voice_canceled_when_it_is_in_the_project_is_done(split, converter, monkeypatch):
    ctx, project, _ = split
    saved_voice(ctx)
    started = ask_voice(ctx, project, piece(project["tracks"][0]["file"], 0.0, 0.0, 1.0))
    add = tracks._add

    async def run():
        loop = asyncio.get_running_loop()
        task = asyncio.create_task(ctx.jobs[started["job"]](started["job"]))

        def added(*args):
            made = add(*args)
            loop.call_soon_threadsafe(task.cancel)
            time.sleep(0.2)
            return made

        monkeypatch.setattr(tracks, "_add", added)
        await task

    asyncio.run(run())
    event, data = ctx.events[-1]
    assert event == "redub.done" and data["added"]["file"] in tags_of(project)


@needs_ffmpeg
@pytest.mark.parametrize("at", ["convert", "save"])
def test_a_canceled_new_voice_leaves_nothing(split, converter, monkeypatch, at):
    ctx, project, _ = split
    saved_voice(ctx)
    before = {p.name for p in Path(project["folder"]).iterdir()}
    tags = tags_of(project)
    started = ask_voice(ctx, project, piece(project["tracks"][0]["file"], 0.0, 0.0, 1.0))
    store = tracks._store

    async def run():
        loop = asyncio.get_running_loop()
        task = asyncio.create_task(ctx.jobs[started["job"]](started["job"]))

        def saved(*args):
            made = store(*args)
            loop.call_soon_threadsafe(task.cancel)
            time.sleep(0.2)
            return made

        async def converts(*_args, **_kwargs):
            task.cancel()
            await asyncio.sleep(5)

        monkeypatch.setattr(*((tracks, "_store", saved) if at == "save" else (converter, "convert", converts)))
        await task

    asyncio.run(run())
    assert (ctx.events[-1][0], ctx.events[-1][1]["code"]) == ("redub.error", "cancelled")
    assert {p.name for p in Path(project["folder"]).iterdir()} == before and tags_of(project) == tags
    assert not any((Path(ctx.data_dir) / "tmp").iterdir()) and not tts.is_busy()


@needs_ffmpeg
def test_a_part_where_nobody_speaks_is_not_converted(split, converter):
    ctx, project, _ = split
    saved_voice(ctx)
    data = ended(ctx, ask_voice(ctx, project, piece(project["tracks"][0]["file"], 1.5, 1.5, 1.0)))
    assert data["code"] == "bad_request" and "no sound to convert" in data["message"]
    assert not converter.seconds


@needs_ffmpeg
def test_a_converted_recording_is_converted_whole(split, converter, tmp_path):
    ctx, *_ = split
    saved_voice(ctx)
    params = {"path": str(tmp_path / "scene.wav"), "mode": "convert", "voice_id": "anna"}
    done = ctx.finish(asyncio.run(handlers.redub_render(ctx, params)))
    assert (done["mode"], done["duration_s"], converter.seconds) == ("convert", 3.0, [3.0])


def test_only_long_silences_are_left_out_of_a_conversion():
    x = np.zeros(100 * 100, np.float32)
    for a, b in ((10, 12), (13, 15), (40, 80)):
        x[a * 100 : b * 100] = 0.1
    chunks = render.sound_chunks(x, 100)
    assert chunks[0] == (975, 1525) and (chunks[1][0], chunks[-1][1]) == (3975, 8025)
    assert all(b - a <= render.CHUNK_MAX_S * 100 for a, b in chunks)
    assert render.sound_chunks(np.zeros(1000, np.float32), 100) == []


def said(*spans, people=3, seconds=10):
    """Probabilities with ``(person, start, end)`` spoken."""
    probs = np.full((seconds * 100, people), 0.01)
    for who, a, b in spans:
        probs[int(a * 100) : int(b * 100), who] = 0.9
    return probs


def test_people_are_numbered_as_they_first_speak():
    count, owner, overlaps = speakers.plan(said((2, 1, 4), (0, 5, 9), (1, 9.2, 9.5)))
    assert (count, overlaps) == (2, [])
    # half a second of a third person is not a track, and each pause goes to the nearest voice
    assert owner[0] == owner[420] == 0 and owner[480] == owner[930] == owner[-1] == 1


def test_one_voice_or_none_is_one_track():
    for probs in (said(), said((1, 2, 5))):
        count, owner, overlaps = speakers.plan(probs)
        assert (count, overlaps) == (1, []) and not owner.any()


def test_a_long_overlap_is_separated_in_pieces_and_a_short_one_not_at_all():
    count, owner, overlaps = speakers.plan(
        said((0, 0, 50), (1, 5, 45), (1, 48, 49.9), (0, 52, 55), (1, 54.9, 60), seconds=60)
    )
    assert count == 2
    assert [o[:2] for o in overlaps] == [(500, 2500), (2500, 4500), (4800, 4990)]
    assert (owner[500:4500] == -1).all() and (owner[5490:5500] >= 0).all()


def test_the_speakers_add_up_to_the_speech_and_get_their_own_voice():
    rng = np.random.default_rng(1)
    n = 6 * SR
    t = np.arange(n) / SR
    first = np.where(t < 4, np.sin(2 * np.pi * 300 * t), 0) * 0.3
    second = np.where(t > 3, np.sin(2 * np.pi * 1900 * t), 0) * 0.2
    both = (np.stack([first + second, 0.5 * first + second]) + rng.normal(0, 1e-3, (2, n))).astype(np.float32)
    count, owner, overlaps = speakers.plan(said((0, 0, 4), (1, 3, 6), people=2, seconds=6))
    outs = [np.zeros_like(both) for _ in range(count)]

    def separate(piece):  # the voices come out in no order, at any loudness
        at = np.arange(len(piece)) / 16000 + 1.5
        return np.stack([np.sin(2 * np.pi * 1900 * at) * (at > 3), 0.1 * np.sin(2 * np.pi * 300 * at) * (at < 4)])

    speakers.split(both, count, owner, overlaps, outs, separate, lambda: None, lambda _pct: None)
    assert np.abs(sum(outs) - both).max() < 1e-4
    a, b = int(3.2 * SR), int(3.8 * SR)
    assert np.abs(outs[0][:, a:b] - np.stack([first, 0.5 * first])[:, a:b]).max() < 0.02
    assert np.abs(outs[1][:, a:b] - np.stack([second, second])[:, a:b]).max() < 0.02
