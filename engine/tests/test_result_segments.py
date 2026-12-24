import json
import os
import types

import numpy as np
import pytest
import soundfile as sf
from mimvox_engine import audio_util as au
from mimvox_engine import config, media, results, tts
from mimvox_engine.redub import handlers


def test_speak_timeline_leaves_out_the_pause_after_each_segment(tmp_path):
    sizes = [(1.0, False, 200), (0.5, False, 480), (0.25, True, 480)]
    chunks, spoken = [], []
    for i, (seconds, last, pause) in enumerate(sizes):
        src = tmp_path / f"s{i}_tts.wav"
        au.write_wav(src, np.full(int(seconds * au.OUT_SR), 0.1, np.float32), au.OUT_SR)
        x, _, _, n = tts._chunk_from(src, i, last, pause, tmp_path)
        chunks.append(x)
        spoken.append(n)
    lines = tts._timeline(["One.", "Two.", "Three."], chunks, spoken)
    assert results.segments(lines) == [
        {"start": 0.0, "end": 1.0, "text": "One."},
        {"start": 1.2, "end": 1.7, "text": "Two."},
        {"start": 2.18, "end": 2.43, "text": "Three."},
    ]
    assert lines[-1][1] == pytest.approx(au.duration_s(np.concatenate(chunks)))


def test_segments_are_kept_in_the_sidecar_and_left_out_of_the_list(tmp_path):
    data = types.SimpleNamespace(outputs=tmp_path / "outputs", tmp=tmp_path / "tmp")
    data.outputs.mkdir()
    path = data.outputs / "20260101_120000.wav"
    au.write_wav(path, np.zeros(au.OUT_SR, np.float32), au.OUT_SR)
    segs = results.segments([(0.12345, 0.98765, "Hello there.")])
    results.record({"path": path, "format": "wav"}, {"kind": "speak", "text": "Hello there.", "segments": segs})
    # The cloud worker uploads the sidecar by this name.
    assert results.sidecar_path(path) == path.parent / "20260101_120000.result.json"
    side = json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))
    assert side["segments"] == [{"start": 0.123, "end": 0.988, "text": "Hello there."}]
    (entry,) = results.list_results(data)["results"]
    assert entry["text"] == "Hello there."
    assert "segments" not in entry


def _redub_sidecar(tmp_path, mode, lines):
    path = tmp_path / "redub_20260101_120000.wav"
    au.write_wav(path, np.zeros(au.OUT_SR, np.float32), 44100)
    voice = types.SimpleNamespace(voice_id="v1", name="Voice")
    handlers._record(
        {"path": path, "format": "wav"}, voice, tmp_path / "talk.mp4", mode, 1.0, 2.0, {}, "en", "en", None, lines
    )
    return json.loads(results.sidecar_path(path).read_text(encoding="utf-8"))


def test_redub_sidecar_records_the_placed_lines(tmp_path):
    side = _redub_sidecar(tmp_path, "respeak", [(0.5, 2.50004, "First one."), (2.55, 3.05, "Second.")])
    assert side["mode"] == "respeak"
    assert side["segments"] == [
        {"start": 0.5, "end": 2.5, "text": "First one."},
        {"start": 2.55, "end": 3.05, "text": "Second."},
    ]


def test_convert_sidecar_has_no_segments(tmp_path):
    assert "segments" not in _redub_sidecar(tmp_path, "convert", None)


def test_files_of_one_name_in_two_folders_are_each_played(tmp_path):
    data = types.SimpleNamespace(outputs=tmp_path / "outputs", tmp=tmp_path / "tmp")
    files = [data.outputs / folder / "01 Chapter 1.flac" for folder in ("", "books/A", "books/B")]
    for seconds, path in enumerate(files, 1):
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, np.zeros(seconds * 8000, np.float32), 8000)
    played = [results.playable(data, str(path))["path_play"] for path in files]
    assert [round(sf.info(path).duration) for path in played] == [1, 2, 3]
    assert played[0] == tmp_path / "tmp" / "play" / "01 Chapter 1.wav"


def test_a_result_changed_on_disk_is_decoded_again_and_only_then(tmp_path, monkeypatch):
    data = config.DataDir(tmp_path / "data")
    saved = media.save_result(data, np.zeros(8000, np.float32), 8000, "", "flac")
    path, play = saved["path"], saved["path_play"]
    decoded = []
    play_wav = media.play_wav
    monkeypatch.setattr(media, "play_wav", lambda *args: decoded.append(args[0]) or play_wav(*args))

    def listed():
        return results.list_results(data)["results"][0]["path_play"]

    assert listed() == results.playable(data, str(path))["path_play"] == play
    assert decoded == []

    sf.write(path, np.zeros(3 * 8000, np.float32), 8000)
    ahead = play.stat().st_mtime + 3600  # as from a computer whose clock is wrong
    os.utime(path, (ahead, ahead))
    assert listed() is None
    assert round(sf.info(results.playable(data, str(path))["path_play"]).duration) == 3
    assert listed() == results.playable(data, str(path))["path_play"] == play
    assert decoded == [path]
