"""A new result from a result and new takes of some of its parts: its sound and what its record says of it."""

from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Callable, Generator, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import soundfile as sf

from . import audio_util as au
from . import licensing, marks

_STRETCH = 2**18  # samples that are read at once, 6 s
_SAME = ("voice_id", "voice_name", "voice_created", "language", "settings", "accent")  # for both results


class Take(NamedTuple):
    """A new take that has the place of the original one of its part."""

    kept: dict[str, Any]  # as the state holds it
    length: int  # in samples
    licenses: tuple[int, ...]  # none: Personal
    read: Callable[[], np.ndarray]


class Place(NamedTuple):
    """Where a part is in the sound of its result, in samples: from ``start`` to ``end``, with its halves of the pauses
    around it from ``first`` to ``last``."""

    first: int
    start: int
    end: int
    last: int


def spans(places: Sequence[Sequence[int]], end: int | None = None) -> list[tuple[int, int]]:
    """Where to cut out the parts at ``places``: in the middle of the pauses, as a codec spreads a sound a little beyond
    its ends. ``end``: of the last one, when that is not the end of its speech."""
    middles = ((before[1] + after[0]) // 2 for before, after in itertools.pairwise(places))
    return list(itertools.pairwise([places[0][0], *middles, places[-1][1] if end is None else end]))


def _places(record: dict[str, Any], takes: Mapping[int, Take], frames: int) -> list[Place]:
    """``frames``: how long the sound of the result is. An original take at its end goes on to there, as a decoder can
    move a sound by some milliseconds."""
    speech = [part["samples"] for part in record["segments"]]
    cuts = spans(speech, None if len(speech) in takes else max(frames, speech[-1][0]))
    return [Place(first, start, min(end, last), last) for (start, end), (first, last) in zip(speech, cuts, strict=True)]


def is_whole(record: dict[str, Any], takes: Mapping[int, Take], frames: int, may_miss: int) -> bool:
    """Whether a sound of ``frames`` has the original takes that stay, but for up to ``may_miss`` samples at its end,
    and never without one of them."""
    own = [part["samples"] for number, part in enumerate(record["segments"], 1) if number not in takes]
    return all(end <= frames + may_miss and (start == end or start < frames) for start, end in own)


def is_mute(record: dict[str, Any], takes: Mapping[int, Take]) -> bool:
    """Whether none of the chosen takes has a sound: a model can answer a text without any."""
    own = (part["samples"] for number, part in enumerate(record["segments"], 1) if number not in takes)
    return not any(take.length for take in takes.values()) and all(start == end for start, end in own)


def sound(source: Path, record: dict[str, Any], takes: Mapping[int, Take]) -> Generator[np.ndarray]:
    """Blocking. The sound of the new result a stretch at a time. ``source``: that of the first one, 16 bit mono, which
    is open until the last stretch or ``close()``."""
    with sf.SoundFile(source) as file:
        for number, place in enumerate(_places(record, takes, file.frames), 1):
            if take := takes.get(number):
                yield np.zeros(place.start - place.first, np.int16)
                yield take.read()
                yield np.zeros(place.last - place.end, np.int16)
                continue
            file.seek(min(place.first, file.frames))
            for at in range(place.first, place.last, _STRETCH):
                length = min(_STRETCH, place.last - at)
                yield (found := file.read(length, dtype="int16"))
                yield np.zeros(length - len(found), np.int16)


def _pieces(
    part: dict[str, Any], length: int, take: Take | None, behind_its_own: bool
) -> tuple[list[dict[str, Any]], str]:
    """The chosen take of ``part``, of this ``length``, as parts of the new result, with their places in the take, and
    its text. ``behind_its_own``: the original take of the part before stands before it."""
    if take is None:
        pieces = [{**part, "samples": [0, length]}]
    else:
        pieces = [dict(piece) for piece in take.kept["segments"]]
        pieces[-1]["paragraph"] = part.get("paragraph", False)
        if not all("original" in piece for piece in pieces):  # the cut lost its place in the text
            before, after = _white_space(part["original"])
            return pieces, before + take.kept["text"] + after
        _put_between(pieces, part["original"])
    text = ""
    for at, piece in enumerate(pieces):
        said, added = piece["original"], piece.pop("mark_added", None)
        if added and (at or behind_its_own):
            piece["mark_added"] = added
            said = marks.without_added(said, added)
        text += said
    return pieces, text


def _white_space(text: str) -> tuple[str, str]:
    """That before and after ``text``."""
    said = text.strip()
    before, _, after = text.partition(said) if said else (text, "", "")
    return before, after


def _put_between(pieces: list[dict[str, Any]], original: str) -> None:
    """Gives a take the white space that the text of its part has around it, unless it has that already."""
    if "".join(piece["original"] for piece in pieces) == original:
        return
    before, after = _white_space(original)
    pieces[0]["original"] = before + pieces[0]["original"]
    pieces[-1]["original"] += after
    if before and "pieces" in pieces[0]:
        pieces[0]["pieces"] = [{"text": before}, *pieces[0]["pieces"]]
    if after and "pieces" in pieces[-1]:
        pieces[-1]["pieces"] = [*pieces[-1]["pieces"], {"text": after}]


def labels(record: dict[str, Any]) -> str:
    """What proves that the ``licence`` of every part in the record of a result was written for the sound of it."""
    parts = [[part["samples"], part.get("licence")] for part in record["segments"]]
    return hashlib.sha256(json.dumps([record["sha256"], record.get("licence"), parts]).encode()).hexdigest()


def claimed(record: dict[str, Any]) -> tuple[int, ...]:
    """The licenses of a result whose file has no tag to tell them: those of its record; none, Personal, when that names
    some for single parts and does not prove them, as then it was changed since it was written."""
    named = "labels" in record or any("licence" in part for part in record["segments"])
    return () if named and record.get("labels") != labels(record) else licensing.numbers(record.get("licence"))


def made_under(record: dict[str, Any], file: tuple[int, ...]) -> list[tuple[int, ...]]:
    """The licenses of each part of a result whose file has the licenses ``file``: those of the file, unless the record
    proves its own and they give those of the file. Another program can have changed the record."""
    own = [licensing.numbers(part.get("licence")) for part in record["segments"]]
    proven = record.get("labels") == labels(record) and licensing.joined(own) == file
    return own if proven else [file] * len(own)


def fields(record: dict[str, Any], takes: Mapping[int, Take], frames: int, file: tuple[int, ...]) -> dict[str, Any]:
    """What the record of the new result says of its speech. ``record``: that of the first one; ``frames``: how long its
    sound is; ``file``: the licenses of its file."""
    own = enumerate(made_under(record, file), 1)
    licenses = [takes[number].licenses if number in takes else found for number, found in own]
    differ = len(set(licenses)) > 1
    segments, text, at = [], "", 0
    for number, (part, place) in enumerate(zip(record["segments"], _places(record, takes, frames), strict=True), 1):
        begin, take = at + place.start - place.first, takes.get(number)
        length = take.length if take else place.end - place.start
        pieces, said = _pieces(part, length, take, number > 1 and number - 1 not in takes)
        text += said
        for piece in pieces:
            start, end = (begin + sample for sample in piece["samples"])
            piece.update(start=round(start / au.OUT_SR, 3), end=round(end / au.OUT_SR, 3), samples=[start, end])
            piece.pop("licence", None)
            if differ:
                piece["licence"] = licensing.read_label(licenses[number - 1])
        segments += pieces
        at = begin + length + place.last - place.end
    unsaid = [piece["text"] for piece in segments if "unsaid" in piece]
    return {
        "kind": "speak",
        **{key: record[key] for key in _SAME if key in record},
        "text": text,
        "duration_s": round(at / au.OUT_SR, 3),
        "elapsed_s": None,
        "segments": segments,
        **({"unsaid": unsaid} if unsaid else {}),
        "ai_generated": True,
        "licence": licensing.read_label(licensing.joined(licenses)),
        "made_again": {"parts": len(takes), "of": len(licenses)},
    }
