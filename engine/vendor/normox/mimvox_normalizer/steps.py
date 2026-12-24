"""Rules of a language that needs no model and reads everything itself, as a list of steps."""

import re
import unicodedata
from typing import TYPE_CHECKING, ClassVar

from . import rules
from .rules import Found
from .text import GIANT, LINK

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    # What a step says for a place: words, words and where the place ends, or None to leave it to the later steps.
    Said = str | tuple[str, int] | None
    Step = tuple[str | re.Pattern[str], Callable[[re.Match[str]], Said]]


def is_letter(sign: str) -> bool:
    """Whether a sign belongs to a word. Vowel signs of the scripts of India and South-East Asia do too."""
    return bool(sign) and (unicodedata.category(sign)[0] in "LMN" or sign in "\u200c\u200d")


def is_latin(sign: str) -> bool:
    return bool(sign) and sign.isalpha() and unicodedata.name(sign, "").startswith("LATIN")


class Steps(rules.Rules):
    """The first step that finds a place takes it, and no later one looks inside it.

    A subclass gives `steps()`. All steps see the same text, so what is before and after a place is as it was written.
    """

    alone = True
    # Whether people put spaces between words. Thai, Lao, Khmer, Burmese and Chinese texts have none.
    spaced = True
    # Digits of the language's own script and other signs by the usual ones, sign for sign.
    signs: ClassVar[dict[int, str]] = {}

    def __init__(self, language: rules.Language) -> None:
        super().__init__(language)
        self._steps = [(re.compile(what), by) for what, by in self.steps()]
        self._and = next((word for _, word in language.ampersand if word), "").strip()
        ands = "|".join(sorted({re.escape(word.strip()) for _, word in language.ampersand if word.strip()}))
        self._ands = re.compile(rf"(?<! ) +({ands}) +") if ands else None

    def steps(self) -> Iterable[Step]:
        raise NotImplementedError

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """The words of Unicode's table for a number. Some tables have marks in them where a line may break."""
        return re.sub("[\u200b\u00ad]", "", self.language.say(table, number))

    def prepare(self, text: str) -> str:
        """The text as the steps see it. "&" is a word with a space on both sides by now."""
        text = text.replace("\u00a0", " ").replace("\u202f", " ")
        if self._ands:
            text = self._ands.sub(r" \1 ", text)
        return text.translate(self.signs) if self.signs else text

    def fixed(self, text: str) -> list[Found]:
        """The places that change. A step goes on right after a taken part: in "K6 102" the "102" is left."""
        taken = bytearray(len(text) + 1)
        for kept in (GIANT, LINK):
            for found in kept.finditer(text):
                taken[found.start() : found.end()] = b"\1" * len(found[0])
        out: list[Found] = []
        for what, by in self._steps:
            at = 0
            while found := what.search(text, at):
                start, end = found.span()
                at = max(end, start + 1)
                if (kept := taken.find(1, start, end)) >= 0:
                    at = taken.find(0, kept)
                    continue
                said = by(found) if end > start else None
                if said is None:
                    continue
                said, end = said if isinstance(said, tuple) else (said, end)
                if any(taken[found.end() : end]):
                    continue
                taken[start:end] = b"\1" * (end - start)
                out.append(Found(start, end, None, said))
        out.sort()
        return [place for place in self.joined(text, out) if place.said != text[place.start : place.end]]

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """The places with a space where two words would touch."""
        out: list[Found] = []
        for n, place in enumerate(places):
            start, end, said = place.start, place.end, place.said
            touching = out and out[-1].end == start
            before = out[-1].said[-1:] if touching else text[start - 1 : start] if start else ""
            after = text[end : end + 1]
            if self._touch(before, said[:1]):
                said = f" {said}"
            next_is_said = n + 1 < len(places) and places[n + 1].start == end
            if not next_is_said and self._touch(said[-1:], after) and not self.is_ending(text, end, said):
                said = f"{said} "
            out.append(place._replace(said=said))
        return out

    def _touch(self, first: str, second: str) -> bool:
        if not (is_letter(first) and is_letter(second)):
            return False
        return self.spaced or is_latin(first) != is_latin(second)

    def is_ending(self, _text: str, _at: int, _said: str) -> bool:
        """Whether the letters at a place are an ending that grows together with the words before them."""
        return False
