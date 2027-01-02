"""Speech marks: ``[laugh]`` is a sound at its place, ``[whisper]`` or ``[slow]`` acts to the end of its sentence."""

from __future__ import annotations

import logging
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import accumulate, pairwise
from typing import Any, NamedTuple, Protocol

log = logging.getLogger("mimvox.marks")

SOUNDS = ("laugh", "sigh", "oh", "ah", "hmm")
STYLES = ("whisper", "shout", "sad", "happy", "angry")
SPEEDS = ("slow", "fast")
ALL = SOUNDS + STYLES + SPEEDS

SPEED = {"slow": 0.75, "fast": 1.3}

_MARK = re.compile(r"\[(" + "|".join(ALL) + r")\]", re.IGNORECASE)
_WORD = re.compile(r"\w")
# A mark, or one character that is not white space.
_TOKEN = re.compile(rf"{_MARK.pattern}|\S", re.IGNORECASE)
# The walk gives up past two states for each token and this many more, which take about 0.1 s and 10 MB.
_SEARCH = 100_000
# At a sign: the sentence ends with it.
_ENDS = re.compile(r"""[.!?…]["'”’»)\]]*(?!\S)""")


def found(text: str) -> list[str]:
    """The marks in ``text``, each once, in the order of the list."""
    seen = {m.group(1).lower() for m in _MARK.finditer(text)}
    return [m for m in ALL if m in seen]


def dropped(text: str, supported: frozenset[str]) -> list[str]:
    return [m for m in found(text) if m not in supported]


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.;:!?…])", r"\1", text)
    return re.sub(r"^[ \t]+|[ \t]+$", "", text, flags=re.MULTILINE)


def keep(text: str, supported: frozenset[str]) -> str:
    """``text`` without the marks a model does not use; the others written in lower case."""

    def one(m: re.Match[str]) -> str:
        name = m.group(1).lower()
        return f"[{name}]" if name in supported else " "

    return _tidy(_MARK.sub(one, text)) if _MARK.search(text) else text


def sounds(text: str, tags: dict[str, str]) -> str:
    """Sound marks as a model's own tags, or gone when ``tags`` has none for them; style and speed marks gone too."""

    def one(m: re.Match[str]) -> str:
        tag = tags.get(m.group(1).lower())
        return f"[{tag}]" if tag else " "

    return _tidy(_MARK.sub(one, text)).strip() if _MARK.search(text) else text


@dataclass(frozen=True)
class Run:
    text: str
    style: str | None = None
    speed: str | None = None


def runs(sentence: str) -> list[Run]:
    """``sentence`` cut at its style and speed marks; each run carries the last style and speed before it. A run with
    nothing to say (only punctuation) joins the run before it."""
    if not _MARK.search(sentence):
        return [Run(sentence.strip())] if sentence.strip() else []
    out: list[Run] = []
    style = speed = None
    at = 0

    def add(text: str) -> None:
        text = text.strip()
        if not text:
            return
        if not _WORD.search(text):
            if out:
                out[-1] = Run(f"{out[-1].text}{text}", out[-1].style, out[-1].speed)
            return
        if out and (out[-1].style, out[-1].speed) == (style, speed):
            out[-1] = Run(f"{out[-1].text} {text}", style, speed)
        else:
            out.append(Run(text, style, speed))

    for m in _MARK.finditer(sentence):
        name = m.group(1).lower()
        if name in SOUNDS:
            continue
        add(sentence[at : m.start()])
        at = m.end()
        if name in STYLES:
            style = name
        else:
            speed = name
    add(sentence[at:])
    return [Run(_tidy(r.text), r.style, r.speed) for r in out]


def speed_factor(speed: str | None) -> float:
    """Multiplies the speech's duration factor (1 / speed)."""
    return 1.0 / SPEED[speed] if speed else 1.0


class _Spoken(Protocol):
    text: str
    style: str | None
    speed: str | None


def _token(m: re.Match[str]) -> str:
    """A mark in lower case, as ``keep`` writes it; another character as it stands."""
    return m[0].lower() if m[1] else m[0]


def _passable(text: str, tokens: list[re.Match[str]], supported: frozenset[str]) -> list[bool]:
    """Which tokens of ``text`` may be in no segment: the marks, and the signs that ``runs`` drops, which stand before
    a style or speed mark in its sentence, or after one up to the end of the sentence."""
    out = [bool(m[1]) for m in tokens]
    # A mark that the model does not read is gone before ``runs``, a sound that it reads is said like a word.
    kept = [i for i, m in enumerate(tokens) if not m[1] or m[1].lower() in supported]
    cuts = [bool(tokens[i][1]) and tokens[i][1].lower() not in SOUNDS for i in kept]

    def sign(at: int) -> bool:
        return at < len(kept) and not tokens[kept[at]][1] and not _WORD.match(tokens[kept[at]][0])

    def paragraph_ends(at: int) -> bool:
        after = tokens[kept[at + 1]].start() if at + 1 < len(kept) else len(text)
        return "\n" in text[tokens[kept[at]].end() : after]

    i = 0
    while i < len(kept):
        j, ended = i, False
        while sign(j) and not ended:
            if stop := _ENDS.match(text, tokens[kept[j]].start()):
                while sign(j + 1) and tokens[kept[j + 1]].start() < stop.end():
                    j += 1
            ended = bool(stop) or paragraph_ends(j)
            j += 1
        mark = i - 1 if ended or j == len(kept) else j
        if j > i and 0 <= mark < len(kept) and cuts[mark] and not (mark < i and paragraph_ends(mark)):
            for k in kept[i:j]:
                out[k] = True
        i = max(j, i + 1)
    return out


def _walk(have: list[str], passable: list[bool], wanted: list[str], alone: list[bool]) -> tuple[list[int] | None, int]:
    """Where in ``have`` each of ``wanted`` is, leaving out ``passable`` ones only, or None; and how many were found at
    most. A passable token is taken first, but left out first for a segment ``alone``, without a letter: ``runs`` may
    have dropped the same sign before the one that is said. None too for a search that grows with the square of the
    text, as between two long runs of the same sign."""
    found: list[int] = []
    back: list[tuple[int, int, bool]] = []  # how many were found, the other token to choose at, whether to take it
    seen: set[int] = set()  # ``count`` and ``at`` as one number
    limit = 2 * len(have) + _SEARCH
    at = far = 0
    needed = max((i + 1 for i, may in enumerate(passable) if not may), default=0)
    while len(found) < len(wanted) or at < needed:
        count = len(found)
        far = max(far, count)
        state = count * (len(have) + 1) + at
        if at < len(have) and state not in seen:
            if len(seen) == limit:
                return None, far
            seen.add(state)
            take = count < len(wanted) and have[at] == wanted[count]
            if take and passable[at]:
                back.append((count, at, alone[count]))
                take = not alone[count]
            if take or passable[at]:
                if take:
                    found.append(at)
                at += 1
                continue
        if not back:
            return None, max(far, len(found))
        count, at, take = back.pop()
        del found[count:]
        if take:
            found.append(at)
        at += 1
    return found, max(far, len(found))


class Original(NamedTuple):
    text: str
    added: tuple[str, ...] = ()  # the marks in ``text`` that the user did not write there
    pieces: list[dict[str, str]] | None = None  # as ``text.normox`` answers, when a place is read differently
    paragraph: bool = False  # one ends after the part


def _missing(said: str, segment: _Spoken, supported: frozenset[str]) -> tuple[str, ...]:
    """The style and speed of ``segment`` that no mark before the first spoken word of ``said`` gives it."""
    missing = [name for name in (segment.style, segment.speed) if name]
    if not missing:
        return ()
    for m in _TOKEN.finditer(said):
        name = (m[1] or "").lower()
        if name in missing:
            missing.remove(name)
        if (name in SOUNDS and name in supported) or _WORD.match(m[0]):
            return tuple(missing)
    return ()  # a mark would make a part of signs alone say nothing when it is cut again


def _marked(names: Iterable[str]) -> str:
    return "".join(f"[{name}] " for name in names)


def _repeat(share: list[dict[str, str]], segment: _Spoken, supported: frozenset[str]) -> Original:
    """The text of ``segment`` from its ``share`` of the pieces, with the missing marks in front."""
    added = _missing("".join(p["text"] for p in share), segment, supported)
    if added:
        # Before the signs of the word too: its sentence began in an earlier part, so none of them ends it.
        plain = "was" not in share[0]
        head = share[0]["text"] if plain else ""
        at = len(head) - len(head.lstrip())
        share = [{"text": head[:at] + _marked(added) + head[at:]}, *share[plain:]]
    text = as_written(share)
    return Original(text, added, share if any("was" in p for p in share) else None)


def without_added(original: str, added: Iterable[str]) -> str:
    """The text of a part without the marks that ``_repeat`` put in front of it."""
    at = len(original) - len(original.lstrip())
    return original[:at] + original[at:].removeprefix(_marked(added))


def as_pieces(given: Any) -> list[dict[str, str]] | None:
    """``given``, when it has the form in which ``text.normox`` answers."""
    if not isinstance(given, list) or not all(
        isinstance(p, dict) and isinstance(p.get("text"), str) and isinstance(p.get("was", ""), str) for p in given
    ):
        return None
    return [{k: p[k] for k in ("text", "was") if k in p} for p in given]


def as_written(pieces: Sequence[dict[str, str]]) -> str:
    return "".join(p.get("was", p["text"]) for p in pieces)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _no_cuts(text: str) -> set[int]:
    """Where a cut would change the NFC of ``text``: within a letter and its marks that NFC writes in another way."""
    if unicodedata.is_normalized("NFC", text):
        return set()
    # By the first character that each is made of: three Tibetan signs of two marks do not count as marks themselves.
    signs = [unicodedata.combining(unicodedata.normalize("NFD", c)[0]) for c in text]
    starts = [i for i in range(1, len(text)) if not signs[i] or text[i - 1].isspace()]
    out: set[int] = set()
    start = 0
    for at, end in pairwise([0, *starts, len(text)]):
        if _nfc(text[start:end]) == _nfc(text[start:at]) + _nfc(text[at:end]):  # else both are one letter, as in Korean
            start = at
        if not unicodedata.is_normalized("NFC", text[start:end]):
            out.update(range(start + 1, end))
    return out


def _composed(pieces: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    """``pieces`` in NFC, as the cut reads their text. A place takes in the whole of a letter that it shares with what
    stands beside it, and no more."""
    said = "".join(p["text"] for p in pieces)
    written = as_written(pieces)
    in_said, in_written = _no_cuts(said), _no_cuts(written)
    places, at, was_at = [], 0, 0
    for piece in pieces:
        start = at, was_at
        at, was_at = at + len(piece["text"]), was_at + len(piece.get("was", piece["text"]))
        if "was" in piece:
            places.append((*start, at, was_at))
    out: list[dict[str, str]] = []
    done = i = 0
    while i < len(places):
        start, was_start, end, was_end = places[i]
        i += 1
        while start in in_said or was_start in in_written:
            start, was_start = start - 1, was_start - 1
        while end in in_said or was_end in in_written:
            if i < len(places) and places[i][:2] == (end, was_end):
                _, _, end, was_end = places[i]
                i += 1
            else:
                end, was_end = end + 1, was_end + 1
        if start > done:
            out.append({"text": _nfc(said[done:start])})
        out.append({"text": _nfc(said[start:end]), "was": _nfc(written[was_start:was_end])})
        done = end
    if done < len(said):
        out.append({"text": _nfc(said[done:])})
    return out


def _spans(pieces: Sequence[dict[str, str]], near: str) -> list[tuple[int, int, str, bool]]:
    """Where each piece stands in the words under ``near``, its words on the other side, and whether it is a place."""
    out, at = [], 0
    for piece in pieces:
        was = piece.get("was", piece["text"])
        here, there = (piece["text"], was) if near == "text" else (was, piece["text"])
        out.append((at, at + len(here), there, "was" in piece))
        at += len(here)
    return out


def chained(first: Sequence[dict[str, str]], then: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    """What is written for ``first`` in pieces that say what ``then`` says, which reads what ``first`` says. Places that
    overlap become one."""
    sides = (_spans(first, "text"), _spans(then, "was"))
    ends = sorted({0, *(end for spans in sides for _, end, _, _ in spans)})
    inside: set[int] = set()
    for spans in sides:
        for start, end, _, place in spans:
            if place:
                inside.update(ends[bisect_right(ends, start) : bisect_left(ends, end)])
    cuts = [at for at in ends if at not in inside]
    # For each side: at 2i what takes no room at cut i, at 2i + 1 what stands between it and the next cut.
    found: list[tuple[list[str], list[str]]] = [([], []) for _ in range(2 * len(cuts))]
    for side, spans in enumerate(sides):
        for start, end, other, place in spans:
            i = bisect_right(cuts, start) - 1
            if start == end:
                found[2 * i + (cuts[i] != start)][side].append(other)
            elif place:
                found[2 * i + 1][side].append(other)
            else:
                at = start
                while at < end:
                    cut = min(end, cuts[i + 1])
                    found[2 * i + 1][side].append(other[at - start : cut - start])
                    at, i = cut, i + 1
    out = []
    for written, said in (("".join(a), "".join(b)) for a, b in found):
        if written != said:
            out.append({"text": said, "was": written})
        elif said:
            out.append({"text": said})
    return out


def _shares(pieces: list[dict[str, str]], ends: list[int]) -> list[list[dict[str, str]]]:
    """``pieces`` shared out to the parts that end at ``ends`` in what is spoken; a place that is cut before more than
    white space keeps only its spoken words."""
    out: list[list[dict[str, str]]] = [[] for _ in ends]
    at = 0
    for piece in pieces:
        said, end = piece["text"], at + len(piece["text"])
        while True:
            k = min(bisect_right(ends, at), len(ends) - 1)
            cut = min(end, ends[k])
            if "was" in piece and not said[cut - at :].strip():
                cut = end
            head = said[: cut - at]
            out[k].append({**piece, "text": head} if head == piece["text"] else {"text": head})
            said, at = said[cut - at :], cut
            if at == end:
                break
    return out


def originals(
    pieces: Sequence[dict[str, str]], segments: Sequence[_Spoken], supported: frozenset[str] | None = None
) -> list[Original] | None:
    """The text of each segment as ``pieces`` have it, marks included: all that follows the segment before it, and for
    the last one all that is left. A style or speed that its mark no longer gives is written again. None when a segment
    is not found in the text. ``supported`` is that of the cut."""
    pieces = _composed(pieces)
    text = "".join(p["text"] for p in pieces)
    tokens = list(_TOKEN.finditer(text))
    said = [[_token(m) for m in _TOKEN.finditer(s.text)] for s in segments]
    alone = []
    for segment, part in zip(segments, said, strict=True):
        alone += [not _WORD.search(segment.text)] * len(part)
    have, wanted = [_token(m) for m in tokens], [t for part in said for t in part]
    supported = frozenset(ALL) if supported is None else supported
    passable = _passable(text, tokens, supported)
    found, far = _walk(have, passable, wanted, alone)
    counts = list(accumulate(map(len, said)))
    if found is None:
        lost = min(bisect_right(counts, far), len(segments) - 1)
        log.warning("no original texts: lost the place in the text at segment %d, %r", lost, segments[lost].text)
        return None
    ends = [tokens[found[n - 1]].end() for n in counts]
    # Not from the pause: the cut gives a sentence pause when only a dropped mark is left of the paragraph.
    broken = ["\n" in text[end : tokens[found[n]].start()] for end, n in zip(ends, counts[:-1], strict=False)]
    ends[-1] = len(text)
    return [
        _repeat(share, segment, supported)._replace(paragraph=after)
        for share, segment, after in zip(_shares(pieces, ends), segments, [*broken, True], strict=True)
    ]
