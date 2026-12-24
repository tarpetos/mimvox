"""Rules of one language that its tables cannot hold. They are code in languages/<code>/rules.py."""

import importlib.util
import re
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from types import ModuleType

    from .language import Key, Language

LETTER = r"[^\W\d_]"
SPACE = "[  ]"


class Found(NamedTuple):
    """A place to say: `key` for the model, or `said` when there is nothing to choose."""

    start: int
    end: int
    key: Key | None
    said: str = ""
    minutes: bool = False
    # A full stop that may belong to the sentence, and a space that the short form ate.
    stop: bool = False
    space: bool = False
    # The word and the number after it that agree: "ч. 5" is "частину п'яту", with the number in the case of the word.
    agrees: tuple = ()


class Other(NamedTuple):
    """The whole text with one sign written as its other meaning, and what the words there must have now."""

    text: str
    only: str = ""


def ahead(text: str, at: int) -> str:
    """The last letters ahead of a place. All of them would make the time for a long text grow with its square."""
    return text[max(0, at - 80) : at]


def either(texts: list[str]) -> str:
    longest_first = sorted(set(texts), key=len, reverse=True)
    return "|".join(re.escape(text).replace(r"\ ", SPACE + "?") for text in longest_first) or "(?!)"


class Shorts:
    """Short forms that mean one thing wherever they stand, each with its word: "inkl.", "pls", "nn".

    They may begin with a capital, except those in `small`, which are a name or another short form then.
    """

    def __init__(self, words: dict[str, str], small: dict[str, str] | None = None) -> None:
        self.words = {k[0].upper() + k[1:]: w[0].upper() + w[1:] for k, w in words.items() if k.islower()}
        self.words |= words | (small or {})
        forms = "|".join(re.escape(short) for short in sorted(self.words, key=len, reverse=True))
        # Not in a link, a name or a longer word: "pls.com", "@nn", "x-pls".
        self.found = re.compile(rf"(?<![\w.@#/&'’_-])(?:{forms})(?!(?<!\.)\w|[@_]|[-./]\w|['’]\w)")

    def open(self, text: str) -> str:
        return self.found.sub(self._word, text)

    def _word(self, found: re.Match[str]) -> str:
        """The full stop of "inkl." stays only where the line ends too."""
        word, rest = self.words[found[0]], found.string[found.end() :]
        if not found[0].endswith("."):
            return word
        return word + ("." if re.match(r"[ \t]*(?:\n|$)", rest) else " " if rest[0].isalnum() else "")


class Rules:
    """Nothing to add. A language with rules of its own has a subclass with this name in its rules.py."""

    # Whether `prepare` and `fixed` read everything, without the way of the other languages.
    alone = False

    def __init__(self, language: Language) -> None:
        self.language = language

    def prepare(self, text: str) -> str:
        """The text with its numbers written in one way."""
        return text

    def fixed(self, _text: str) -> list[Found]:
        """Places that have one reading by the words around them."""
        return []

    def said(self, _found: re.Match[str], _number: int, _decimals: str, _unit: str, _ending: str, _end: int) -> str:
        """The words for a number, which may have a unit and goes up to `_end`, when the place leaves no choice."""
        return ""

    def money_case(self, _text: str, _start: int, _end: int) -> str:
        """The case of the money in "$2 million"."""
        return ""

    def roman(self, _found: re.Match[str], _noun: str, _dot: int) -> list[Found] | None:
        """What to say for a Roman number, None for the way of the other languages."""
        return None

    def second(
        self, _text: str, _places: list[tuple[int, int, Key]], picked: list[list[tuple[str, float]]]
    ) -> list[list[tuple[str, float]]]:
        """The model's options for each place after a second opinion, where the language has one."""
        return picked

    def others(self, _text: str) -> list[Other]:
        """The text as it would be if a sign with two meanings means the other thing, once for each such sign."""
        return []

    def finish(self, _text: str, place: Found) -> Found:
        """A place together with what belongs to it in the text after it."""
        return place


def quoted(line: str) -> bool:
    """Whether a straight quote is open at the end of the line. One after a number closes a quote or is an inch."""
    is_open = False
    for sign in re.finditer(r'(\d ?)?"', line):
        is_open = not is_open and not sign[1]
    return is_open


# Around a short form that people type in a chat: not in "?q=", "x.vc", "@gw" and "q.e.p.d.".
CHAT_START, CHAT_END = r"(?<![\w./@#&=_'’-])", r"(?![\w@/=&_'’-]|\.\w)"
# "x4", but not "x360", "x570" or "Xperia x8" of a device.
TIMES = (
    r"(?<!\S)(?<!peria )(?<!alaxy )(?<!edmi )(?<!oco )(?<!nor )"
    r"[x×](?=\d{1,3}(?!\w|[.,]\d))(?!(?:32|64|86|26[45]|360|[3-8]70)(?!\d))"
)
# "*123#": what people dial. "ES91 2100 0418 4502 0005 1332": the number of an account.
DIALLED = re.compile(r"(?<![\w*#])[*#][\d*#]*\d[\d*#]*#(?![\w*#])")
IBAN = re.compile(r"(?<!\w)([A-Z]{2})(\d\d(?: ?\d{4}){3,7}(?: ?\d{1,4})?)(?![\w-]| \d)")
# "01-11-14" is a day, "08-10-12" are sizes.
DASHED_DATE = re.compile(
    r"(?:(?<![\w./,-])|(?<=[^\W\d_]{3}(\.)))(0[1-9]|[12]\d|3[01])-(0[1-9]|1[0-2])-(\d\d)(?![\w/-]|[.,]\d)"
)

# "December 6, 2018", as other pages show the day of a message.
ENGLISH_MONTHS = (
    "January February March April May June July August September October November December".split()  # noqa: SIM905
)
ENGLISH_DATE = re.compile(
    rf"(?<![\w-])({either(ENGLISH_MONTHS)}) (0?[1-9]|[12]\d|3[01]), ((?:19|20)\d\d)(?![\w-]|[.,:]\d)"
)


def written(table: Iterable[tuple[str, str | Callable[[re.Match[str]], str]]]) -> Callable[[str], str]:
    """A function that writes everything in the table in its other way, from the first line to the last."""
    lines = [(re.compile(what), by) for what, by in table]

    def write(text: str) -> str:
        for what, by in lines:
            text = what.sub(by, text)
        return text

    return write


def pairs(text: str) -> dict[str, str]:
    """The short forms of a language, from "vc=você, hj=hoje"."""
    return dict(pair.split("=") for pair in text.split(", "))


def chat(words: dict[str, str]) -> tuple[str, Callable[[re.Match[str]], str]]:
    """A line of such a table for short forms of a chat: "vc" is "você" and "Vc" is "Você", but "VC" stays."""
    forms = [*words, *(f"{short[0].upper()}{short[1:]}" for short in words if len(short) > 1)]

    def say(found: re.Match[str]) -> str:
        said = words[found[0].lower()]
        return said[0].upper() + said[1:] if found[0][0].isupper() else said

    return f"{CHAT_START}(?:{either(forms)}){CHAT_END}", say


def spelled(language: Language, text: str) -> str:
    """All digits of a text one by one, with a comma between two groups: "11726-000"."""
    groups = re.findall(r"\d+", text)
    return ", ".join(" ".join(language.say(language.first, int(d)) or d for d in group) for group in groups)


def dialled(language: Language, text: str, star: str, square: str) -> str:
    """Say "*123#" and the number of an account sign by sign."""
    names = {"*": star, "#": square}
    text = DIALLED.sub(lambda m: " ".join(names.get(sign) or spelled(language, sign) for sign in m[0]), text)
    return IBAN.sub(lambda m: f"{m[1]} {spelled(language, m[2])}", text)


def dashed_dates(text: str) -> str:
    """Write "01-11-14" as "01/11/14"."""

    def day(found: re.Match[str]) -> str:
        one, two, three = (int(part) for part in found.groups()[1:])
        return found[0] if two - one == three - two else f"{' ' if found[1] else ''}{found[2]}/{found[3]}/{found[4]}"

    return DASHED_DATE.sub(day, text)


def english_dates(language: Language, text: str, of: str = " ") -> str:
    """Write "December 6, 2018" as "6 Aralık 2018", or as "6 de diciembre de 2018" with " de "."""

    def day(found: re.Match[str]) -> str:
        return f"{int(found[2])}{of}{language.months[ENGLISH_MONTHS.index(found[1])]}{of}{found[3]}"

    return ENGLISH_DATE.sub(day, text)


def module(language: Language, name: str) -> ModuleType:
    """The code of one language, languages/<code>/<name>.py."""
    spec = importlib.util.spec_from_file_location(
        f"mimvox_normalizer_{name}_{language.code}", language.folder / f"{name}.py"
    )
    assert spec
    assert spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def load(language: Language) -> Rules:
    return module(language, "rules").Rules(language) if (language.folder / "rules.py").exists() else Rules(language)
