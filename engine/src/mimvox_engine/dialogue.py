"""Multi-speaker dialogue synthesis for the API and MCP (``tts.dialogue``)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from . import (
    accent,
    aio,
    backends,
    config,
    marks,
    media,
    normox,
    pathcheck,
    results,
    rvc,
    speech,
    tts,
    voices,
    zsvc,
)
from . import audio_util as au
from .i18n import t
from .registry import Context, EngineError, failure, method

log = logging.getLogger("mimvox.dialogue")

MAX_LINES = 500
GAP_DEFAULT_MS = 350.0
GAP_MAX_MS = 10_000.0
PAUSE_MAX_MS = 30_000.0
TRACK_MODES = ("combined", "folder", "multichannel")
_BLOCK = 65536
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def _safe_name(name: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", _BAD_NAME.sub(" ", name or "")).strip(" .")
    s = s[:limit].rstrip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):
        s = f"_{s}"
    return s or "speaker"


def _num_range(params: dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    raw = params.get(key)
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise EngineError("bad_request", f"'{key}' must be a number")
    return max(lo, min(hi, float(raw)))


@dataclass
class _LineSpec:
    index: int
    voice_id: str
    voice_name: str
    text: str
    lang: str
    backend: backends.TtsBackend
    ref: Path
    pth: Path
    idx: Path
    worker: rvc.RvcWorker | None
    rvc_rate: float
    voice_match: float
    temperature: float
    quality: str
    duration_factor: float
    choice: accent.Choice
    zs: zsvc.Bound | None
    pause_ms: int | None
    with_normox: bool
    segs: list[tts.Segment]


def _merge_line(params: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    return {
        **{k: v for k, v in params.items() if k != "lines" and v is not None},
        **{k: v for k, v in item.items() if v is not None},
    }


def _line_choice(
    spec: _LineSpec, choice: accent.Choice | None = None, native: accent.Native | None = None
) -> dict[str, Any]:
    ch = choice or spec.choice
    return {
        "line": spec.index,
        "voice_id": spec.voice_id,
        "model": spec.backend.name,
        **ch.fields(),
        **(native.fields() if native else {}),
    }


def _unique_stem(data: config.DataDir, ext: str | None = None) -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    play_dir = data.tmp / media.PLAY_DIR
    name, n = f"dialogue_{stamp}", 1

    def taken(nm: str) -> bool:
        if ext is None:
            return (data.outputs / nm).exists() or (data.outputs / f"{nm}{results.SIDECAR}").exists()
        return (data.outputs / f"{nm}.{ext}").exists() or (play_dir / f"{nm}.wav").exists()

    while taken(name):
        n += 1
        name = f"dialogue_{stamp}_{n}"
    return name


def _write_zeros(out: sf.SoundFile, count: int, zeros: np.ndarray) -> None:
    while count > 0:
        n = min(len(zeros), count)
        out.write(zeros[:n])
        count -= n


def _write_mono_mix(path: Path, chunks: list[np.ndarray], total_samples: int, ref_path: Path | None = None) -> None:
    """Write all sequential chunks as one mono WAV in blocks (full loudness, no channel averaging)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part-{os.getpid()}")
    part.open("wb").close()
    try:
        with sf.SoundFile(part, "w", au.OUT_SR, 1, "PCM_16", format="WAV") as out:
            if tag := au.tag_text(True):
                out.comment = tag
            for x in chunks:
                for offset in range(0, len(x), _BLOCK):
                    out.write(np.clip(x[offset : offset + _BLOCK], -1.0, 1.0))
        if ref_path is not None:
            with contextlib.suppress(OSError):
                st = ref_path.stat()
                os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))
        part.replace(path)
    except sf.LibsndfileError as exc:
        au.no_room(path, total_samples * 2, exc)
        raise
    finally:
        part.unlink(missing_ok=True)


def _save_combined(data: config.DataDir, chunks: list[np.ndarray], out_fmt: str) -> tuple[dict[str, Any], float]:
    full = np.concatenate(chunks)
    return media.save_result(data, full, au.OUT_SR, "dialogue_", out_fmt), au.duration_s(full)


def _save_multichannel(
    data: config.DataDir,
    chunks: list[np.ndarray],
    spoken_samples: list[int],
    seg_speakers: list[int],
    speakers: list[dict[str, str]],
    total_samples: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data.outputs.mkdir(parents=True, exist_ok=True)
    name = _unique_stem(data, "wav")
    path = data.outputs / f"{name}.wav"
    n_ch = len(speakers)
    part = path.with_name(f"{path.name}.part-{os.getpid()}")
    part.open("wb").close()
    buf = np.zeros((_BLOCK, n_ch), dtype=np.float32)
    try:
        with sf.SoundFile(part, "w", au.OUT_SR, n_ch, "PCM_16", format="WAV") as out:
            if tag := au.tag_text(True):
                out.comment = tag
            for x, n_spoken, spk_i in zip(chunks, spoken_samples, seg_speakers, strict=True):
                for offset in range(0, len(x), _BLOCK):
                    n = min(_BLOCK, len(x) - offset)
                    block = buf[:n]
                    block.fill(0.0)
                    if offset < n_spoken:
                        spoken_end = min(n, n_spoken - offset)
                        block[:spoken_end, spk_i] = np.clip(x[offset : offset + spoken_end], -1.0, 1.0)
                    out.write(block)
        part.replace(path)
    except sf.LibsndfileError as exc:
        au.no_room(path, total_samples * n_ch * 2, exc)
        raise
    finally:
        part.unlink(missing_ok=True)

    if n_ch == 1:
        play = path
    else:
        play = data.tmp / media.PLAY_DIR / f"{name}.wav"
        _write_mono_mix(play, chunks, total_samples, path)
    saved = {"path": path, "path_play": play, "format": "wav"}
    tracks = [
        {"channel": i + 1, "voice_id": spk["voice_id"], "voice_name": spk["voice_name"], "path": path}
        for i, spk in enumerate(speakers)
    ]
    return saved, tracks


def _save_folder(
    data: config.DataDir,
    chunks: list[np.ndarray],
    spoken_samples: list[int],
    seg_speakers: list[int],
    speakers: list[dict[str, str]],
    out_fmt: str,
    total_samples: int,
) -> tuple[dict[str, Any], Path, list[dict[str, Any]]]:
    data.outputs.mkdir(parents=True, exist_ok=True)
    folder = data.outputs / _unique_stem(data, None)
    tmp_folder = data.tmp / f"{folder.name}-staging"
    ext = media._EXPORT[out_fmt]["ext"]
    pathcheck.remove_tree(tmp_folder, ignore_errors=True)
    tmp_folder.mkdir(parents=True, exist_ok=True)
    zeros = np.zeros(_BLOCK, dtype=np.float32)
    try:
        entries: list[dict[str, Any]] = []
        used_names: set[str] = set()
        for i, spk in enumerate(speakers):
            base = f"{i + 1:02d} {_safe_name(spk['voice_name'])}"
            stem, k = base, 2
            while stem.lower() in used_names:
                stem = f"{base} {k}"
                k += 1
            used_names.add(stem.lower())
            wav_tmp = tmp_folder / f"{stem}.wav"
            try:
                with sf.SoundFile(wav_tmp, "w", au.OUT_SR, 1, "PCM_16", format="WAV") as out:
                    if tag := au.tag_text(True):
                        out.comment = tag
                    for x, n_spoken, spk_i in zip(chunks, spoken_samples, seg_speakers, strict=True):
                        if spk_i == i:
                            for offset in range(0, n_spoken, _BLOCK):
                                end = min(n_spoken, offset + _BLOCK)
                                out.write(np.clip(x[offset:end], -1.0, 1.0))
                            _write_zeros(out, len(x) - n_spoken, zeros)
                        else:
                            _write_zeros(out, len(x), zeros)
            except sf.LibsndfileError as exc:
                au.no_room(wav_tmp, total_samples * 2, exc)
                raise
            final_fmt = out_fmt
            if out_fmt == "wav":
                final_name = f"{stem}.wav"
            else:
                dest_tmp = tmp_folder / f"{stem}.{ext}"
                try:
                    media.export(wav_tmp, out_fmt, dest_tmp, "high", ai_generated=True)
                    wav_tmp.unlink()
                    final_name = f"{stem}.{ext}"
                except EngineError as exc:
                    log.warning("dialogue track %s as %s failed (%s); keeping WAV", stem, out_fmt, exc.message)
                    final_fmt = "wav"
                    final_name = f"{stem}.wav"
            entries.append(
                {
                    "channel": i + 1,
                    "voice_id": spk["voice_id"],
                    "voice_name": spk["voice_name"],
                    "path": folder / final_name,
                    "format": final_fmt,
                }
            )
        shutil.move(str(tmp_folder), str(folder))
    except BaseException:
        pathcheck.remove_tree(tmp_folder, ignore_errors=True)
        raise
    first = entries[0]["path"]
    if len(speakers) == 1 and entries[0]["format"] == "wav":
        play = first
    else:
        play = data.tmp / media.PLAY_DIR / f"{folder.name}.wav"
        newest = max((e["path"] for e in entries), key=lambda p: p.stat().st_mtime_ns)
        _write_mono_mix(play, chunks, total_samples, newest)
    saved = {"path": first, "path_play": play, "format": entries[0]["format"], "folder": folder}
    return saved, folder, entries


@method("tts.dialogue")
async def tts_dialogue(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    data = config.data_dir(ctx)
    raw_lines = params.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise EngineError("bad_request", "'lines' must be a non-empty list of {voice_id, text}")
    if len(raw_lines) > MAX_LINES:
        raise EngineError("bad_request", f"at most {MAX_LINES} lines per dialogue")

    tracks_mode = params.get("tracks") or "combined"
    if not isinstance(tracks_mode, str) or tracks_mode not in TRACK_MODES:
        raise EngineError("bad_request", f"'tracks' must be one of {', '.join(TRACK_MODES)}")

    gap_ms = round(_num_range(params, "gap_ms", GAP_DEFAULT_MS, 0.0, GAP_MAX_MS))
    out_fmt = await aio.run_io(media.output_format, params)
    if tracks_mode == "multichannel" and out_fmt != "wav":
        raise EngineError("bad_request", '\'tracks\' "multichannel" requires "wav" output_format')

    # Validate lines and cache voice metadata once per unique voice.
    voice_cache: dict[str, tuple[dict[str, Any], Path, Path, Path, bool]] = {}
    speaker_order: list[dict[str, str]] = []
    seen_speakers: set[str] = set()
    rvc_needed = False

    for i, item in enumerate(raw_lines):
        if not isinstance(item, dict):
            raise EngineError("bad_request", f"line {i + 1} must be an object with 'voice_id' and 'text'")
        vid = item.get("voice_id")
        if not isinstance(vid, str) or not vid.strip():
            raise EngineError("bad_request", f"line {i + 1} requires a non-empty 'voice_id'")
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            raise EngineError("bad_request", f"line {i + 1} requires a non-empty 'text'")
        if vid not in voice_cache:
            meta = await aio.run_io(voices.read_meta, data, vid)
            await voices.check_commercial(data, vid)
            ref = data.reference(vid)
            pth, idx = data.rvc_model(vid)
            has_ref, has_pth = await aio.run_io(lambda r=ref, p=pth: (r.is_file(), p.is_file()))
            if not has_ref:
                raise EngineError("not_found", t("tts.no_recording"))
            voice_cache[vid] = (meta, ref, pth, idx, has_pth)
        if vid not in seen_speakers:
            seen_speakers.add(vid)
            meta = voice_cache[vid][0]
            speaker_order.append({"voice_id": vid, "voice_name": str(meta.get("name") or vid)})

    specs: list[_LineSpec] = []
    dropped: list[str] = []
    normox_langs: set[str] = set()
    backends_used: list[backends.TtsBackend] = []
    zs_workers: dict[bool, zsvc.ZsvcWorker | None] = {}

    for i, item in enumerate(raw_lines):
        vid = str(item["voice_id"])
        text = str(item["text"])
        meta, ref, pth, idx, has_pth = voice_cache[vid]
        merged = _merge_line(params, item)
        if not merged.get("language"):
            merged["language"] = str(meta.get("language") or "en")
        temperature = tts._num(merged, "expressiveness", 0.8, 0.1, 1.5)
        index_rate = tts._num(merged, "voice_match", 1.0, 0.0, 1.0)
        speed = tts._num(merged, "speed", 1.0, tts.SPEED_MIN, tts.SPEED_MAX)
        quality = merged.get("quality") or "best"
        if quality not in ("best", "fast"):
            raise EngineError("bad_request", '\'quality\' must be "best" or "fast"')
        pause_raw = item.get("pause_ms")
        pause_ms = round(_num_range(item, "pause_ms", gap_ms, 0.0, PAUSE_MAX_MS)) if pause_raw is not None else None
        lang, backend = tts.speech_language(merged)
        tts.check_backend_ready(backend)
        if backend not in backends_used:
            backends_used.append(backend)
        with_normox = normox.asked(merged)
        if with_normox:
            normox_langs.add(lang)
        requested, native_voice = accent.parse(merged), accent.parse_voice(merged)
        if not backend.copies_accent:
            requested = "own"
        rvc_rate = rvc.index_rate_for(index_rate, lang, meta.get("language"))
        use_rvc = has_pth and index_rate > 0
        if use_rvc:
            rvc_needed = True
        worker = rvc.get(ctx.runtime) if use_rvc else None
        together = backend.at_once > 1
        zs_worker = None
        if requested == "native-us":
            if together not in zs_workers:
                zs_workers[together] = await aio.run_io(zsvc.get, ctx.runtime, data.root, together)
            zs_worker = zs_workers[together]
        choice = accent.choose(requested, native_voice, lang, has_pth, index_rate, zs_worker is not None)
        zs = tts.zero_shot(ctx, choice, zs_worker, str(ref), quality)
        for m in marks.dropped(text, backend.marks):
            if m not in dropped:
                dropped.append(m)
        specs.append(
            _LineSpec(
                index=i,
                voice_id=vid,
                voice_name=str(meta.get("name") or vid),
                text=text,
                lang=lang,
                backend=backend,
                ref=ref,
                pth=pth,
                idx=idx,
                worker=worker,
                rvc_rate=rvc_rate,
                voice_match=index_rate,
                temperature=temperature,
                quality=quality,
                duration_factor=tts.duration_factor_for(speed),
                choice=choice,
                zs=zs,
                pause_ms=pause_ms,
                with_normox=with_normox,
                segs=[],
            )
        )

    if rvc_needed and (rvc.get(ctx.runtime) is None or tts.models_status()["rvc"] != "ready"):
        raise EngineError("not_ready", t("tts.trained_voice_loading"), reason="loading")

    for lang in normox_langs:
        await normox.prepare(ctx, lang)

    total_segs = 0
    for spec in specs:
        said = await normox.say(spec.text, spec.lang, spec.with_normox)
        segs = tts.segment_text(said, spec.backend.count_tokens, supported=spec.backend.marks)
        if not segs:
            raise EngineError("bad_request", t("tts.nothing_to_say"))
        spec.segs = segs
        total_segs += len(segs)

    if not tts.is_busy():
        for backend in backends_used:
            tts.check_card_free(backend)

    job = tts.start_exclusive(
        ctx,
        lambda j: _run_dialogue(ctx, j, data, specs, speaker_order, gap_ms, out_fmt, tracks_mode),
        "another generation is running",
    )
    return {
        "job": job,
        "lines": len(specs),
        "segments": total_segs,
        "speakers": speaker_order,
        "tracks_mode": tracks_mode,
        "dropped_marks": dropped,
        "line_choices": [_line_choice(s) for s in specs],
    }


async def _run_dialogue(
    ctx: Context,
    job: str,
    data: config.DataDir,
    specs: list[_LineSpec],
    speakers: list[dict[str, str]],
    gap_ms: int,
    out_fmt: str,
    tracks_mode: str,
) -> None:
    t_start = time.time()

    def finish(event: str, payload: dict[str, Any]) -> None:
        tts.release_job(job)
        ctx.emit(event, payload, job=job)

    jobdir = data.tmp / job
    try:
        await aio.run_io(tts._prepare_jobdir, data, jobdir)
        await speech.yield_gpu()

        native_cache: dict[tuple[Path, accent.Choice, float], accent.Native | None] = {}
        for spec in specs:
            if spec.choice.accent == "native-us":
                key = (spec.ref, spec.choice, spec.voice_match)
                if key not in native_cache:
                    native_cache[key] = await aio.run_io(accent.prepare, spec.choice, spec.ref, spec.voice_match)

        resolved: list[tuple[accent.Choice, accent.Native | None, zsvc.Bound | None]] = []
        for spec in specs:
            choice = spec.choice
            zs = spec.zs
            native = native_cache.get((spec.ref, choice, spec.voice_match)) if choice.accent == "native-us" else None
            if choice.accent == "native-us" and native is None:
                choice = accent.Choice("own", choice.native_voice, "unavailable")
                if spec.choice.converter == "zero-shot":
                    zs = None
            resolved.append((choice, native, zs))

        line_choices = [
            _line_choice(spec, choice, native) for spec, (choice, native, _zs) in zip(specs, resolved, strict=True)
        ]

        flat: list[tuple[_LineSpec, accent.Native | None, zsvc.Bound | None, tts.Segment, int]] = []
        for line_i, (spec, (_choice, native, zs)) in enumerate(zip(specs, resolved, strict=True)):
            last_line = line_i == len(specs) - 1
            for seg_i, seg in enumerate(spec.segs):
                last_seg = seg_i == len(spec.segs) - 1
                if last_line and last_seg:
                    pause = 0
                elif last_seg:
                    pause = spec.pause_ms if spec.pause_ms is not None else gap_ms
                else:
                    pause = seg.pause
                flat.append((spec, native, zs, seg, pause))

        total_segs = len(flat)
        work_items: list[tts.WorkSegment] = []
        for i, (spec, native, zs, seg, pause) in enumerate(flat):
            synth_ref, ref_text, pitch = (
                (native.ref.path, native.ref.text, native.pitch) if native else (spec.ref, None, 0)
            )
            index_rate = native.index_rate if native is not None else spec.rvc_rate
            work_items.append(
                tts.WorkSegment(
                    index=i,
                    text=seg.text,
                    lang=spec.lang,
                    backend=spec.backend,
                    ref=synth_ref,
                    reference_text=ref_text,
                    temperature=spec.temperature,
                    quality=spec.quality,
                    duration_factor=spec.duration_factor * marks.speed_factor(seg.speed),
                    style=seg.style,
                    pause=pause,
                    last=(i == total_segs - 1),
                    zs=zs,
                    worker=spec.worker,
                    pth=spec.pth,
                    idx=spec.idx,
                    index_rate=index_rate,
                    pitch=pitch,
                    extra_chunk={"line": spec.index, "voice_id": spec.voice_id},
                )
            )

        chunks, spoken_samples, short_indices, _ = await tts.speak_segments(ctx, job, jobdir, work_items, t_start)

        speaker_idx = {s["voice_id"]: i for i, s in enumerate(speakers)}
        timeline_rows: list[dict[str, Any]] = []
        seg_speakers: list[int] = []
        sample_cursor = 0
        for (spec, _native, _zs, seg, _pause), x, n_spoken in zip(flat, chunks, spoken_samples, strict=True):
            seg_speakers.append(speaker_idx[spec.voice_id])
            timeline_rows.append(
                {
                    "start": round(sample_cursor / au.OUT_SR, 3),
                    "end": round((sample_cursor + n_spoken) / au.OUT_SR, 3),
                    "text": seg.text,
                    "line": spec.index,
                    "voice_id": spec.voice_id,
                    "voice_name": spec.voice_name,
                }
            )
            sample_cursor += len(x)

        short = [flat[i][3].text for i in sorted(short_indices)]
        elapsed_s = round(time.time() - t_start, 2)
        unsaid_field = {"unsaid": short} if short else {}
        full_text = "\n".join(s.text for s in specs)
        base_about: dict[str, Any] = {
            "kind": "speak",
            "mode": "dialogue",
            "tracks_mode": tracks_mode,
            "voice_id": speakers[0]["voice_id"],
            "voice_name": ", ".join(s["voice_name"] for s in speakers),
            "speakers": speakers,
            "text": full_text,
            "language": specs[0].lang,
            "elapsed_s": elapsed_s,
            "segments": timeline_rows,
            **unsaid_field,
            "ai_generated": True,
        }

        if tracks_mode == "combined":
            saved, duration_s = await aio.finish_or_stop(aio.run_io(_save_combined, data, chunks, out_fmt))
            await aio.finish_or_stop(aio.run_io(results.record, saved, {**base_about, "duration_s": duration_s}))
            finish(
                "tts.done",
                {
                    **saved,
                    "duration_s": duration_s,
                    "elapsed_s": elapsed_s,
                    "speakers": speakers,
                    "tracks_mode": "combined",
                    "line_choices": line_choices,
                    **unsaid_field,
                },
            )
        elif tracks_mode == "multichannel":
            duration_s = round(sample_cursor / float(au.OUT_SR), 3)
            saved, track_entries = await aio.finish_or_stop(
                aio.run_io(_save_multichannel, data, chunks, spoken_samples, seg_speakers, speakers, sample_cursor)
            )
            about = {**base_about, "tracks": track_entries, "duration_s": duration_s}
            await aio.finish_or_stop(aio.run_io(results.record, saved, about))
            finish(
                "tts.done",
                {
                    **saved,
                    "duration_s": duration_s,
                    "elapsed_s": elapsed_s,
                    "speakers": speakers,
                    "tracks_mode": "multichannel",
                    "tracks": track_entries,
                    "line_choices": line_choices,
                    **unsaid_field,
                },
            )
        else:
            duration_s = round(sample_cursor / float(au.OUT_SR), 3)
            saved, folder, track_entries = await aio.finish_or_stop(
                aio.run_io(_save_folder, data, chunks, spoken_samples, seg_speakers, speakers, out_fmt, sample_cursor)
            )
            about = {**base_about, "folder": folder, "tracks": track_entries, "duration_s": duration_s}
            await aio.finish_or_stop(aio.run_io(results.record, saved, about))
            finish(
                "tts.done",
                {
                    **saved,
                    "duration_s": duration_s,
                    "elapsed_s": elapsed_s,
                    "speakers": speakers,
                    "tracks_mode": "folder",
                    "tracks": track_entries,
                    "line_choices": line_choices,
                    **unsaid_field,
                },
            )
        log.info(
            "dialogue job %s done (%s, %d lines, %d speakers) in %.1fs",
            job,
            tracks_mode,
            len(specs),
            len(speakers),
            elapsed_s,
        )
    except asyncio.CancelledError:
        finish("tts.error", {"code": "cancelled", "message": t("tts.canceled")})
    except Exception as exc:
        finish("tts.error", failure(exc, t("tts.failed")))
    finally:
        tts.release_job(job)
