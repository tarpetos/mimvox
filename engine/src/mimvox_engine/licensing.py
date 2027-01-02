"""The license this engine runs under: the number its generated speech is marked with."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

from . import marknumber
from .i18n import t
from .registry import EngineError

log = logging.getLogger("mimvox.licensing")

# Setup's names of the components Commercial mode leaves out: their own licenses forbid commercial use.
BLOCKED = ("omnivoice", "ukrainian")
# Values of ``designed_by`` beside a model's name: the user's own recording, and speech Mimvox made without a license.
RECORDED, UNKNOWN = "none", "unknown"

_number: int | None = None


def load(number: int | None) -> None:
    """None: Personal mode."""
    global _number
    if number is not None and not 0 < number < marknumber.COUNT:
        raise ValueError(f"a license number is 1 to {marknumber.COUNT - 1}, not {number}")
    _number = number


def commercial() -> bool:
    return _number is not None


def number() -> int:
    """0 in Personal mode."""
    return _number or 0


def not_commercial(designed_by: object) -> bool:
    return designed_by == UNKNOWN or designed_by in BLOCKED


def label(*numbers: int) -> str:
    return ", ".join(f"MVX-{n:07d}" for n in numbers)


def parse(text: object) -> int | None:
    """The number of one license's :func:`label`, or None."""
    found = re.fullmatch(r"MVX-(\d{7})", text) if isinstance(text, str) else None
    return int(found[1]) if found and 0 < int(found[1]) < marknumber.COUNT else None


def numbers(stored: object) -> tuple[int, ...]:
    """Every license in a saved value: a number, a list of them or a :func:`label`. Empty: Personal, also for any
    other value."""
    parts = stored.split(", ") if isinstance(stored, str) else stored if isinstance(stored, list | tuple) else [stored]
    found = {parse(p) if isinstance(p, str) else p for p in parts}
    return tuple(sorted(found)) if all(type(n) is int and 0 < n < marknumber.COUNT for n in found) else ()


def joined(parts: Iterable[object]) -> tuple[int, ...]:
    """The licenses of speech joined from ``parts`` (as :func:`numbers` takes them): none when one part is Personal."""
    found = [numbers(p) for p in parts]
    return tuple(sorted(set().union(*found))) if all(found) else ()


def read_label(stored: object) -> str | None:
    """The label in a saved file, None when there is none or it is not one."""
    return label(*numbers(stored)) or None


def check_book(made_under: object) -> None:
    """A book goes on only in the mode it was started in; under another license it does."""
    made_commercial = bool(numbers(made_under))
    if made_commercial and not commercial():
        raise EngineError("bad_request", t("license.book_commercial"), reason="commercial_book")
    if commercial() and not made_commercial:
        raise EngineError("bad_request", t("license.book_personal"), reason="personal_book")


def check_file(*paths: str | Path) -> None:
    """Blocking. Commercial mode takes no speech that Mimvox made without a license; any other file passes."""
    from . import audio_util, media, results

    if not commercial():
        return
    with ThreadPoolExecutor(8) as pool:
        tags = list(pool.map(media.own_tag, paths))
    book_in, refused = cache(results.book_in), []
    for path, tag in zip(paths, tags):
        personal = not audio_util.tag_licenses(tag) if tag else results.made_personal(path, book_in)
        if personal is None:
            log.warning("cannot tell whether %s was made in Personal mode: it passes", path)
        if personal:
            refused.append(str(path))
    if refused:
        raise EngineError("bad_request", t("license.file_personal"), ", ".join(refused), reason="personal_file")


def check_tags(tags: Iterable[str | None]) -> None:
    """:func:`check_file` for sound whose files are gone: ``tags`` as :func:`media.ai_comment` gave them."""
    from . import audio_util

    if commercial() and any(tag and not audio_util.tag_licenses(tag) for tag in tags):
        raise EngineError("bad_request", t("license.file_personal"), reason="personal_file")
