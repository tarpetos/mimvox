"""Punjabi in Gurmukhi script: numbers up to 99 are single words and few of them bend, so this file reads everything."""

import json
import re
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import ahead, quoted
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
NUKTA = "\u0a3c"
# The same letters with a dot below typed as one character.
DOTTED = dict(zip("ਲਸਖਗਜਫ", "\u0a33\u0a36\u0a59\u0a5a\u0a5b\u0a5e", strict=True))


def bare(word: str) -> str:
    """A word without the dots below its letters, which many people leave out."""
    return unicodedata.normalize("NFC", word).replace(NUKTA, "")


def rx(pattern: str) -> re.Pattern[str]:
    """A pattern that finds letters with a dot below in each way of typing them, and without it."""
    pattern = unicodedata.normalize("NFC", pattern)
    return re.compile(re.sub(f"(.){NUKTA}", lambda m: f"(?:{m[1]}{NUKTA}?|{DOTTED[m[1]]})", pattern))


def any_of(words: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


def table(name: str) -> dict[str, str]:
    return {bare(short): said for short, said in DATA[name].items()}


UNITS, SCALES, SHORTS, LATIN_SHORTS = (table(name) for name in ("units", "scales", "shorts", "latin_shorts"))
MONEY_SCALES = SCALES | DATA["money_scales"]
# With these words "2.5" is "ਢਾਈ" and "3.5" is "ਸਾਢੇ ਤਿੰਨ".
HALVED = set(DATA["halved"])
# The words of an amount of one and of many.
MONEY = {sign: tuple(words) for sign, words in DATA["money"].items()}
MONTHS = ["ਜਨਵਰੀ", "ਫ਼ਰਵਰੀ", "ਮਾਰਚ", "ਅਪ੍ਰੈਲ", "ਮਈ", "ਜੂਨ", "ਜੁਲਾਈ", "ਅਗਸਤ", "ਸਤੰਬਰ", "ਅਕਤੂਬਰ", "ਨਵੰਬਰ", "ਦਸੰਬਰ"]
LATIN_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
# How numbers are said in "4G", "2 BHK" and "+2".
ENGLISH = ["ਜ਼ੀਰੋ", "ਵਨ", "ਟੂ", "ਥ੍ਰੀ", "ਫ਼ੋਰ", "ਫ਼ਾਈਵ", "ਸਿਕਸ", "ਸੈਵਨ", "ਏਟ"]
ROMAN = {"I": 1, "V": 5, "X": 10}
FRACTIONS = {(1, 4): "ਇੱਕ ਚੌਥਾਈ", (3, 4): "ਤਿੰਨ ਚੌਥਾਈ", (1, 3): "ਇੱਕ ਤਿਹਾਈ", (2, 3): "ਦੋ ਤਿਹਾਈ"}
ORDINALS = {
    "ਾ": "masculine",
    "ਾਂ": "masculine",
    "ੀ": "feminine",
    "ੀਂ": "feminine",
    "ੇ": "masculine-oblique",
    "ੇਂ": "masculine-oblique",
    "ੀਆਂ": "feminine-plural",
    "ਿਆਂ": "masculine-oblique-plural",
}

G = r"\w\u0A00-\u0A7F"  # vowel signs are no letters for Python
A = rf"(?<![{G}.,])"
Z = rf"(?![{G}])"
N = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
# "4.000" is four thousand in texts translated from languages that write it so.
THOUSANDS = re.compile(r"^([1-9]\d{0,2})\.000$")
D = r"[-–—−]"
Q = "['’‘`]"
UNIT = any_of(DATA["units"])
SCALE = any_of(DATA["scales"])
MONEY_SCALE = any_of(DATA["scales"] | DATA["money_scales"])
FOREIGN = r"(?:US ?\$|C\$|A\$|\$|€|£|(?:CAD|AUD|USD|AED)(?!\w))"
SIGN = rf"(?:₹|(?:Rs|RS|rs|INR|ਰੁ)(?![{G}])[.:]?|{FOREIGN})"
BACK = rf"(?:₹|(?:ਰੁ[.:]|ਰੁ|ਰੁਪਏ|ਰੁਪਿਆ|ਰੁਪਈਏ|ਰੂਪੈ|Rs|rs|INR)(?![{G}])\.?|{FOREIGN})"
EACH = rf"(?:month|day|night|{UNIT}|ਮਹੀਨਾ|ਮਹੀਨੇ|ਦਿਨ|ਕਿਲੋ|ਲੀਟਰ|ਕੁਇੰਟਲ|ਪੀਸ|ਏਕੜ|ਘੰਟਾ|ਘੰਟੇ|ਸਾਲ|ਬੰਦਾ|ਗਜ਼|ਫੁੱਟ|ਵਿਅਕਤੀ)"
PER = rf"(?: ?/ ?(?:(?P<each>\d+) ?)?(?P<per>{EACH}){Z})?"
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)(?![a-z])"
)
HALF_DAY = r"(?:[AaPp]\.?[Mm]\b\.?)(?!\w)"
# "ਤੇ" without its mark is "and" too, so no number may follow it.
AT = rf"(?: ?{Q}ਤੇ| ਉੱਤੇ|(?<!ਵਜੇ) ਤੇ(?! ?\d)){Z}"
OBLIQUE = rx(rf"^ ?(?:ਵਿੱਚ|ਵਿਚ|{Q}ਚ|ਤੋਂ|ਦੇ|ਦਾ|ਦੀ|ਲਈ|ਬਾਅਦ|ਨਾਲ|ਤੱਕ|ਪਹਿਲਾਂ|ਦੌਰਾਨ){Z}")
DAY_PART = rx(r"ਸਵੇਰ|ਸ਼ਾਮ|ਦੁਪਹਿਰ|ਰਾਤ|ਤੜਕੇ|ਅੰਮ੍ਰਿਤ ਵੇਲੇ")
DAY_PART_BEFORE = rx(rf"(?:{DAY_PART.pattern})[\u0A00-\u0A7F]{{0,3}}(?: (?:ਦੇ|ਨੂੰ|ਕਰੀਬ|ਲਗਭਗ|ਠੀਕ))* ?$")
# What follows a time that is no place in time itself: "ਸੱਤ ਵੱਜ ਕੇ ਵੀਹ ਮਿੰਟ ਤੋਂ".
TIME_ENDS = rx(rf"^ ?(?:[,।.!?)\n\-–—]|$|(?:ਤੋਂ|ਤੱਕ|ਤਕ|ਦਾ|ਦੀ|ਦੇ|ਦੀਆਂ|ਅਤੇ|ਤੇ|ਜਾਂ|ਹੈ|ਸੀ|ਹਨ|ਨੂੰ|ਲਈ|ਉੱਤੇ){Z}|ਹੋ|ਵਾਲ|{Q}ਤੇ)")
# What has a time, which may be written with a dot: "ਬੱਸ 8.45 'ਤੇ".
TIMED = rx(rf"{DAY_PART.pattern}|ਟਾਈਮ|ਸਮਾਂ|ਬੱਸ|ਟ੍ਰੇਨ|ਰੇਲ|ਗੱਡੀ|ਫਲਾਈਟ|ਉਡਾਣ|ਮੀਟਿੰਗ|ਕਲਾਸ|ਪੇਪਰ")
RATE = rx(rf"ਰੇਟ|ਭਾਅ|ਅੰਕ|ਸ਼ੇਅਰ|(?<![{G}])ਦਰ")
UNTIL = rx(r"^ ?(?:ਤੱਕ|ਤਕ|ਦੇ ਵਿਚਕਾਰ|ਦੇ ਦਰਮਿਆਨ)")
DATE_BEFORE = rx(
    r"(?:ਮਿਤੀ|ਤਾਰੀਖ਼|ਤਰੀਕ|ਅੱਜ|ਕੱਲ੍ਹ|ਪੇਪਰ|ਛੁੱਟੀ|ਵਿਆਹ|ਡੇਟ|date|Date|(?:ਸੋਮ|ਮੰਗਲ|ਬੁੱਧ|ਵੀਰ|ਸ਼ੁੱਕਰ|ਸ਼ਨੀ|ਐਤ)(?:ਵਾਰ)?)[^\d]{0,12}$"
)
DATE_AFTER = rx(rf"^ ?(?:ਨੂੰ|ਤੋਂ|ਤੱਕ|ਤਕ|ਤਰੀਕ|ਵਾਲੇ ਦਿਨ){Z}")
VERSION = rx(r"(?:[A-Za-z]|ਵਰਜ਼ਨ|ਵਰਜਨ|ਸੰਸਕਰਣ) ?$")
ADDRESS = rx(r"(?:ਮਕਾਨ|ਨੰਬਰ|ਨੰ|ਪਲਾਟ|ਗਲੀ|ਖਸਰਾ|ਕੇਸ|ਧਾਰਾ|#|ਦੁਕਾਨ|ਕੋਠੀ|H\.?No)[^\d]{0,4}$")
MARKS = rx(r"ਅੰਕ|ਨੰਬਰ|ਰੇਟਿੰਗ|ਸਕੋਰ|marks|Marks|ਸਟਾਰ|ਪੇਪਰ|ਟੈਸਟ|ਲਏ")
CRICKET = rx(r"ਓਵਰ|ਦੌੜਾਂ|ਵਿਕਟ|ਪਾਰੀ|ਸਕੋਰ|ਬਣਾ|ਰਨ|ਟੀਮ|ਮੈਚ")
SCORE = rx(rf"ਮੈਚ|ਗੋਲ|ਹਰਾ|ਜਿੱਤ|ਸਕੋਰ|ਬਰਾਬਰ|ਸੀਰੀਜ਼|ਲੜੀ|ਫਾਈਨਲ|ਸੈੱਟ|ਟੈਨਿਸ|ਬੈਡਮਿੰਟਨ|(?<![{G}])ਹਾਰ")
NO_SCORE = rx(r"^ ?(?:ਦਿਨ|ਮਿੰਟ|ਘੰਟ|ਲੋਕ|ਸਾਲ|ਮੈਚ|ਗੋਲ|ਵਜੇ)")
TIME_UNIT = rx(rf"^ ?(?:ਸਾਲ|ਸਾਲਾਂ|ਦਿਨ|ਦਿਨਾਂ|ਮਹੀਨੇ|ਮਹੀਨਿਆਂ|ਘੰਟੇ|ਘੰਟਿਆਂ|ਮਿੰਟ|ਮਿੰਟਾਂ){Z}")
CODE_WORD = (
    r"(?:OTP|otp|ਓਟੀਪੀ|ਪਿੰਨ|ਪਿਨ|ਕੋਡ|(?<![A-Za-z])(?:PIN|Pin|pin|code|Code|ID|PNR)|ਆਈਡੀ|ਪਾਸਵਰਡ|ਖਾਤਾ|ਖ਼ਾਤਾ|ਅਕਾਊਂਟ"
    r"|ਪੀਐੱ?ਨਆਰ|ਆਧਾਰ(?: ਕਾਰਡ)?(?: ਨੰਬਰ| ਨੰ)|a/c|A/C|ਆਰਡਰ)"
)
CODE = rx(rf"{CODE_WORD}[^\d।\n]{{0,14}}$")
CODE_NEXT = rx(rf"{CODE_WORD}[ :#-]*$")
PASSWORD = rx(r"(?:ਪਾਸਵਰਡ|[Pp]assword)[^।\n]*[A-Za-z@_]$")
NUMBERED = rx(r"(?:ਨੰਬਰ|ਨੰ|No|no)[.: ]*$")
HELPLINE = rx(r"(?:ਹੈਲਪਲਾਈਨ|helpline)(?: ਨੰਬਰ| ਨੰ\.?)?[ :]*$")
HELP = rx(r"ਕਾਲ|ਫ਼ੋਨ|ਹੈਲਪਲਾਈਨ|ਡਾਇਲ|ਐਂਬੂਲੈਂਸ|ਪੁਲਿਸ|ਪੁਲੀਸ|ਐਮਰਜੈਂਸੀ|helpline")
HELP_AFTER = rx(rf"^ ?(?:{Q}ਤੇ|ਨੰਬਰ|ਉੱਤੇ|ਡਾਇਲ|ਤੇ ਕਾਲ)")
HELP_BEFORE = rx(r"(?:ਹੈਲਪਲਾਈਨ|ਨੰਬਰ|ਡਾਇਲ)[ :]*$")
HELP_NUMBERS = {"100", "101", "102", "104", "108", "112", "139", "181", "1033", "1076", "1091", "1098", "1912", "1930"}
BLOOD = rx(r"ਖ਼ੂਨ|ਬਲੱਡ|[Bb]lood")
COLD = rx(r"ਤਾਪਮਾਨ|ਪਾਰਾ|ਠੰਢ|ਠੰਡ|ਮਨਫ਼ੀ|ਸਿਫ਼ਰ")
FEMININE = rx(r"ਕਲਾਸ|ਜਮਾਤ|class|Class|ਪਾਸ|ਸਦੀ|ਮੰਜ਼ਿਲ")
SCRIPTURE = rx(
    r"(?:ਮੱਤੀ|ਮਰਕੁਸ|ਲੂਕਾ|ਯੂਹੰਨਾ|ਰਸੂਲਾਂ ਦੇ ਕਰਤੱਬ|ਕਰਤੱਬ|ਰੋਮੀਆਂ|ਰੋਮੀਆਂ ਨੂੰ|ਕੁਰਿੰਥੀਆਂ(?: ਨੂੰ)?|ਗਲਾਤੀਆਂ(?: ਨੂੰ)?|ਅਫ਼ਸੀਆਂ(?: ਨੂੰ)?"
    r"|ਫ਼ਿਲਿੱਪੀਆਂ(?: ਨੂੰ)?|ਕੁਲੁੱਸੀਆਂ(?: ਨੂੰ)?|ਥੱਸਲੁਨੀਕੀਆਂ(?: ਨੂੰ)?|ਤਿਮੋਥਿਉਸ(?: ਨੂੰ)?|ਤੀਤੁਸ|ਇਬਰਾਨੀਆਂ(?: ਨੂੰ)?|ਯਾਕੂਬ|ਪਤਰਸ|ਪਰਕਾਸ਼ ਦੀ ਪੋਥੀ"
    r"|ਉਤਪਤ|ਕੂਚ|ਲੇਵੀਆਂ|ਗਿਣਤੀ|ਬਿਵਸਥਾ ਸਾਰ|ਜ਼ਬੂਰ|ਕਹਾਉਤਾਂ|ਯਸਾਯਾਹ|ਯਿਰਮਿਯਾਹ|ਦਾਨੀਏਲ|ਕੁਰਾਨ|ਕੁਰਆਨ)[ ,(]{0,2}$"
)
# The names of the English letters, as in "ਬੀ. ਆਰ. ਅੰਬੇਡਕਰ" and "ਐਮ.ਏ".
LETTER_NAME = r"(?:ਡਬਲਯੂ|ਡਬਲਿਊ|ਕਿਊ|ਐਕਸ|ਵਾਈ|ਜ਼ੈੱਡ|ਜ਼ੈਡ|ਏ|ਬੀ|ਸੀ|ਡੀ|ਈ|ਐੱ?ਫ਼|ਜੀ|ਐੱ?ਚ|ਆਈ|ਜੇ|ਕੇ|ਐੱ?ਲ|ਐੱ?ਮ|ਐੱ?ਨ|ਓ|ਪੀ|ਆਰ|ਐੱ?ਸ|ਟੀ|ਯੂ|ਵੀ)"
# One or two letters with their vowel signs, before a dot.
INITIAL = r"[\u0A05-\u0A39][\u0A3C-\u0A71]{0,3}(?:[\u0A05-\u0A39][\u0A3C-\u0A71]{0,2})?"
NOT_A_NAME = rf"(?!(?:ਅਤੇ|ਤੇ|ਪਰ|ਜਾਂ|ਫਿਰ|ਮੈਂ|ਉਹ|ਇਹ){Z})"


def before(found: re.Match[str], size: int = 30) -> str:
    """The text ahead of a place in its own sentence."""
    return re.split(r"[।\n!?]", ahead(found.string, found.start())[-size:])[-1]


def after(found: re.Match[str], size: int = 30) -> str:
    return re.split(r"[।\n!?]", found.string[found.end() : found.end() + size])[0]


def full_year(digits: str) -> int:
    return int(digits) if len(digits) == 4 else int(digits) + (2000 if int(digits) < 50 else 1900)


def day_part(hour: int, half: str) -> str:
    hour = hour % 12 + 12 * (half[0] in "pP")
    parts = ((4, "ਰਾਤ"), (12, "ਸਵੇਰੇ"), (16, "ਦੁਪਹਿਰ"), (20, "ਸ਼ਾਮ"), (24, "ਰਾਤ"))
    return next(name for end, name in parts if hour < end)


def per_unit(unit: str) -> str:
    said = UNITS.get(bare(unit), unit)
    return {"ਘੰਟੇ": "ਘੰਟਾ", "ਮਹੀਨੇ": "ਮਹੀਨਾ", "month": "ਮਹੀਨਾ", "day": "ਦਿਨ", "night": "ਰਾਤ"}.get(said, said)


def half_before(rest: str) -> str:
    """The half as the word after it bends: "ਅੱਧਾ ਕੱਪ", "ਅੱਧੇ ਘੰਟੇ", "ਅੱਧੀ ਰੋਟੀ"."""
    word = re.match(r" ?([\u0A00-\u0A7F]+)", rest)
    if not word or word[1] in {"ਪਾਣੀ", "ਘੀ", "ਦੇ", "ਤੇ"}:
        return "ਅੱਧਾ"
    return {"ੇ": "ਅੱਧੇ", "ੀ": "ਅੱਧੀ"}.get(word[1][-1], "ਅੱਧਾ")


def three_quarters(rest: str) -> str:
    """Three quarters of a measure: "3/4 ਕਿਲੋ" is "ਪੌਣਾ ਕਿਲੋ"; other things have three fourths."""
    word = rx(rf"^ ?(?:ਕਿਲੋ|ਲੀਟਰ|ਕੱਪ|ਏਕੜ|ਗਜ਼|ਮੀਟਰ|ਘੰਟ(?:ਾ|(ੇ)))|^ ?(?:kg|KG|Kg){Z}").match(rest)
    return "" if not word else "ਪੌਣੇ" if word[1] else "ਪੌਣਾ"


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:ਸਵੇਰੇ|ਦੁਪਹਿਰ|ਸ਼ਾਮ|ਰਾਤ)[^\\s\\d]*"
TO_WORD, HOURLY = "ਤੋਂ", "ਬੱਸ|ਟ੍ਰੇਨ|ਰੇਲ|ਫਲਾਈਟ|ਫਲਾਇਟ|ਸ਼ੋਅ"
WEEKDAYS = "ਸੋਮ|ਮੰਗਲ|ਬੁੱਧ|ਵੀਰ|ਸ਼ੁੱਕਰ|ਸ਼ਨੀ|ਐਤ"
MONTH_SHORTS = {
    "ਜਨ": "ਜਨਵਰੀ",
    "ਫਰ": "ਫ਼ਰਵਰੀ",
    "ਮਾਰ": "ਮਾਰਚ",
    "ਅਪ੍ਰੈ": "ਅਪ੍ਰੈਲ",
    "ਅਗ": "ਅਗਸਤ",
    "ਸਤੰ": "ਸਤੰਬਰ",
    "ਅਕਤੂ": "ਅਕਤੂਬਰ",
    "ਨਵੰ": "ਨਵੰਬਰ",
    "ਦਸੰ": "ਦਸੰਬਰ",
}


class Rules(Steps):
    # The digits of Gurmukhi and of Hindi.
    signs: ClassVar = {first + digit: str(digit) for first in (0x0A66, 0x0966) for digit in range(10)}

    def prepare(self, text: str) -> str:
        return self.known_forms(super().prepare(text))

    def known_forms(self, text: str) -> str:
        """Forms that the steps do not know, written as others that they know."""
        forms = [
            # A day that starts with its year, as in "2013.7.11" and in time stamps
            (
                (
                    r"(?<![\w.,/=-])(?<![A-Za-z] )((?:19|20)\d\d)\.(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01])"
                    r"(?![\d/]|[.-]\d)"
                ),
                lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}",
            ),
            (r"(?<=:\d\d\.\d{3})Z(?=\d)", " "),
            (r"(?<=[+-]\d:\d\d)(?=\d{4}-\d\d-\d\dT)", " "),
            (r"(?<=\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d?:?\d\d)?(?![\d:])", r" \1"),
            # "$ 49,99" and "2,85, 416"
            (r"(?<=[$€£])( ?\d{1,3}),(\d\d)(?![\d,]|\.\d)", r"\1.\2"),
            (r"(?<![\d,.])(\d{1,2}(?:,\d\d)+), (\d{3})(?![\d,]|\.\d)", r"\1,\2"),
            (r"(?<![\w#])# (?=\d+(?!\w))", "#"),
            # A quarter to one at night
            (r"(?<![\d:.,/-])00:([0-5]\d)(?![\d:])", r"12:\1"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?"
                    r"[A-Za-z\u0a00-\u0a7f]{2,}\.?(?: [\u0a00-\u0a7f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:ਰੁ|ਰੂ)\.?)? ?\d)"
                ),
                r"\1 ਗੁਣਾ ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹|(?:ਰੁ|ਰੂ)\.? ?\d)|(?<=[\u0a00-\u0a7f]) ?= ?(?=(?:₹|(?:ਰੁ|ਰੂ)\.?)? ?\d)", " ਬਰਾਬਰ "),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 ਮੀਟਰ"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ਇੰਚ"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"ਐਕਸ {ENGLISH[int(m[1])]}"),
            # A postcode at the end of a place
            (
                (
                    r"(?<=[\u0a00-\u0a7f]{3})(,? ?(?:[-–] ?)?)(?<![\u0a00-\u0a7f])(1[4-6]\d) ?(\d{3})(?<!000)"
                    r"(?=\s*(?:[,.;)।|\n]|$))(?![,.]\d)"
                ),
                lambda m: f"{',' * (',' in m[1])} {self.digits(m[2] + m[3])}",
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {ENGLISH[int(m[2])]}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {ENGLISH[int(m[1])]} N {ENGLISH[int(m[2])]}"),
            (r"(?<![\w-])([BGP])2([BCGP])(?!\w)", r"\1 ਟੂ \2"),
            (r"(?<![\w-])A([345])(?![\w-])", lambda m: f"A {ENGLISH[int(m[1])]}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:ਘੰਟ))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (
                rf"(?<![\w.,:/-])([1-9]\d?)\.(25|50?|75)(?= ?(?:{TO_WORD}) [\d.]+ ?(?:ਲੱਖ|ਕਰੋੜ))",
                lambda m: m[1] + {"2": "¼", "5": "½", "7": "¾"}[m[2][0]],
            ),
            # Days without a year
            (r"((?:ਮਿਤੀ|ਤਾਰੀਖ਼?)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)", r"\1/\2"),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?ਨੂੰ)", r"\1/\2"),
            # Hours with a dot
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}})\.([0-5]\d)"
                    rf"(?= ?(?:{TO_WORD}|[-–]) ?\d{{1,2}}[.:][0-5]\d(?![\d%]))"
                ),
                r"\1:\2",
            ),
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:ਵਜੇ))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|ਫ਼?ੀਸਦ|ਪ੍ਰਤੀ|ਕਿ|ਲੱਖ|ਕਰੋੜ|ਰੁ|ਡਿਗਰੀ|ਮੀ))"
                ),
                r"\1:\2",
            ),
            (
                rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:ਵਾਲੀ|ਵਾਲੇ|ਵਾਲਾ|ਦੀ))? (?:{HOURLY}))",
                r"\1:\2",
            ),
            (r"(?<![\u0a00-\u0a7f.])ਸ\.? (?=(?:[\u0a00-\u0a65]+ ){1,2}ਸਿੰਘ)", "ਸਰਦਾਰ "),
            # Short names of months and weekdays
            (
                rf"(?<![\u0a00-\u0a7f.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0a00-\u0a7f])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0a00-\u0a7f])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1ਵਾਰ", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            # Cards and vehicles
            (
                (
                    r"(?<![\w.,/₹$-])(?!(?:(?:19|20)\d\d ?){3})(?:\d{4}(?: \d{4}){2,3}|1800 \d{3} \d{4})"
                    r"(?![\w%]| \d|[.,/:-]\d)"
                ),
                lambda m: ", ".join(self.digits(p) for p in m[0].split(" ")),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Unicode's 77 ends in a sign that cannot stand there, nobody dials "ਸਿਫ਼ਰ", and texts write "ਅਠਾਨਵੇਂ"."""
        said = super().count(number, table).replace("ਸਤੱਤਰ੍ਹ", "ਸਤੱਤਰ").replace("ਸਿਫ਼ਰ", "ਜ਼ੀਰੋ")
        said = said.replace("ਉਣਾਨ੍ਹਵੇ", "ਉਨਾਨਵੇ").replace("ਪੰਚਾਨਵੇ", "ਪਚਾਨਵੇ").replace("ਨੜ੍ਹਿੰਨਵੇ", "ਨੜਿੰਨਵੇ")
        return re.sub(r"ਨਵੇ(?= |$)", "ਨਵੇਂ", said)

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(digit)) for digit in text if digit.isdigit())

    def hundreds(self, number: int) -> str:
        """Years and counts from 1100 to 1999: "ਉੱਨੀ ਸੌ ਚੁਰਾਸੀ"."""
        if number == 100:
            return "ਸੌ"
        if 1100 <= number <= 1999:
            return f"{self.count(number // 100)} ਸੌ" + (f" {self.count(number % 100)}" if number % 100 else "")
        return self.count(number)

    def num(self, text: str, rest: str | None = None) -> str:
        """A number as written. With `rest`, the text after it, a half is said by its own word."""
        text = THOUSANDS.sub(r"\g<1>000", text)
        whole, _, part = text.replace(",", "").partition(".")
        if rest is not None and part.rstrip("0") == "5" and int(whole) < 100:
            return {"0": half_before(rest), "1": "ਡੇਢ", "2": "ਢਾਈ"}.get(whole) or f"ਸਾਢੇ {self.count(int(whole))}"
        if part.strip("0"):
            return f"{self.count(int(whole))} ਦਸ਼ਮਲਵ {self.digits(part)}"
        if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0"):
            return self.digits(whole)
        return self.count(int(whole)) if "," in text else self.hundreds(int(whole))

    def ordinal(self, number: int, ending: str) -> str:
        said = self.count(number, f"%spellout-ordinal-{ORDINALS[ending]}")
        return said.removeprefix("ਇੱਕ ") if number == 100 else said

    def after_from(self, by: Callable[[re.Match[str]], Said]) -> Callable[[re.Match[str]], Said]:
        """The same step without a second "ਤੋਂ": "ਅੱਜ ਤੋਂ 10-15 ਸਾਲ" is "ਅੱਜ ਤੋਂ ਦਸ ਪੰਦਰਾਂ ਸਾਲ"."""

        def said(found: re.Match[str]) -> Said:
            words = by(found)
            if isinstance(words, str) and re.search(r"(?<=ਤੋਂ) ?$", before(found)):
                return words.replace(" ਤੋਂ ", " ")
            return words

        return said

    def pair(self, one: str, two: str, rest: str | None = None) -> str:
        """Two numbers of a range. Neighbours up to ten and equals are said side by side: "ਦੋ ਤਿੰਨ", "ਪੰਜ ਪੰਜ"."""
        first, second = (float(number.replace(",", "")) for number in (one, two))
        if first >= second or (one.isdigit() and two.isdigit() and 0 < first == second - 1 < 10):
            return f"{self.num(one, rest)} {self.num(two, rest)}"
        return f"{self.num(one, rest)} ਤੋਂ {self.num(two, rest)}"

    def times(self, found: re.Match[str]) -> str:
        *sizes, foot = found.groups()
        return " ਗੁਣਾ ".join(self.num(size) for size in sizes if size) + (" ਫੁੱਟ" if foot else "")

    # Times.

    def clock(self, hour: int, minute: int, *, short: bool = False) -> str:
        end = "" if short else " ਵਜੇ"
        if not minute:
            return self.count(hour) + end
        if 0 < hour <= 12:
            if minute == 15:
                return f"ਸਵਾ {self.count(hour)}{end}"
            if minute == 30:
                return ({1: "ਡੇਢ", 2: "ਢਾਈ"}.get(hour) or f"ਸਾਢੇ {self.count(hour)}") + end
            if minute == 45:
                return f"ਪੌਣੇ {self.count(hour % 12 + 1)}{end}"
        return f"{self.count(hour)} ਵੱਜ ਕੇ {self.count(minute)} ਮਿੰਟ"

    def time(self, found: re.Match[str]) -> Said:
        hour, half = int(found["h"]), found["half"]
        if hour > 24 or not (found["m"] or half):
            return None
        if found["sep"] == "." and not (found["o"] or half or DAY_PART_BEFORE.search(before(found))):
            is_time = found["at"] or re.match(rf" ?(?:ਤੋਂ|ਤੱਕ|ਵਾਲ[ੀੇਾ]){Z}", after(found))
            lead = before(found)
            if not (is_time and TIMED.search(lead)) or RATE.search(lead):
                return None
        said = self.clock(hour, int(found["m"] or 0))
        if half and hour <= 12 and not DAY_PART.search(before(found, 12)):
            said = f"{day_part(hour, half)} {said}"
        if said.endswith("ਮਿੰਟ") and (found["at"] or not TIME_ENDS.search(after(found))):
            said += " 'ਤੇ"
        return said

    def time_range(self, found: re.Match[str]) -> Said:
        hours, minutes = (int(found["h1"]), int(found["h2"])), (int(found["m1"] or 0), int(found["m2"] or 0))
        half1, half2 = found["half1"], found["half2"]
        if max(hours) > 24 or not (found["m1"] or found["m2"] or half1 or half2 or found["o1"]):
            return None
        if "." in found[0] and not (half2 or found["o2"]):
            lead = before(found)
            if not TIMED.search(lead) or RATE.search(lead) or not TIME_ENDS.search(after(found)):
                return None
        one, two = self.clock(hours[0], minutes[0], short=not half1), self.clock(hours[1], minutes[1])
        if half1:
            one = f"{day_part(hours[0], half1)} {one}"
        if half2 and (half1 or not DAY_PART.search(before(found, 12))):
            if half1 or hours[0] % 12 > hours[1] % 12:
                two = f"{day_part(hours[1], half2)} {two}"
            else:
                one = f"{day_part(hours[0], half2)} {one}"
        return f"{one} ਤੋਂ {two}" + ("" if UNTIL.search(after(found)) else " ਤੱਕ")

    def ratio(self, found: re.Match[str]) -> str:
        near = before(found) + after(found)
        plain = "ਅਨੁਪਾਤ" in near or found[2][0] == "0" or int(found[2]) > 100
        return f"{self.num(found[1])}{' ' if plain else ' ਅਨੁਪਾਤ '}{self.num(found[2])}"

    def verse(self, found: re.Match[str]) -> Said:
        """A chapter and its verses after the name of a holy book: "ਯੂਹੰਨਾ 3:16"."""
        if not SCRIPTURE.search(before(found)):
            return None
        chapter, one, two = found.groups()
        return f"{self.count(int(chapter))} {self.pair(one, two) if two else self.count(int(one))}"

    # Dates.

    def year(self, digits: str) -> str:
        return self.hundreds(full_year(digits))

    def date(self, found: re.Match[str]) -> Said:
        day, month = int(found["d"]), int(found["mo"])
        if month > 12 >= day:
            day, month = month, day
        if not (1 <= day <= 31 and 1 <= month <= 12):
            return None
        if len(found["y"]) == 2 and VERSION.search(before(found)):
            return None
        return f"{self.count(day)} {MONTHS[month - 1]} {self.year(found['y'])}"

    def latin_date(self, found: re.Match[str]) -> Said:
        if int(found["d"]) > 31:
            return None
        month = MONTHS[LATIN_MONTHS.index(found["mo"][:3].lower())]
        return f"{self.count(int(found['d']))} {month}" + (f" {self.year(found['y'])}" if found["y"] else "")

    def month_first(self, found: re.Match[str]) -> str:
        return f"{self.count(int(found[2]))} {found[1]} {self.year(found[3])}"

    def slash(self, found: re.Match[str]) -> str:
        """A day, a wicket score, marks, a fraction or a house: "12/3"."""
        one, two = found[1], found[2]
        first, second = float(one), int(two)
        if "." in one:
            if first <= second:
                return f"{self.count(second)} ਵਿੱਚੋਂ {self.num(one, '')}"
            return f"{self.num(one)} ਬਟਾ {self.num(two)}"
        if ADDRESS.search(before(found)):
            return f"{self.num(one)} ਬਟਾ {self.num(two)}"
        if 1900 <= first <= 2099 and len(two) in {2, 4}:
            return f"{self.year(one)} {self.count(second) if len(two) == 2 else self.year(two)}"
        is_day = 1 <= first <= 31 and 1 <= second <= 12
        if is_day and (DATE_AFTER.search(after(found)) or DATE_BEFORE.search(before(found)) or "0" in (one[0], two[0])):
            return f"{self.count(int(one))} {MONTHS[second - 1]}"
        if first > 10 >= second and CRICKET.search(before(found, 60) + after(found)):
            return f"{self.count(second)} {'ਵਿਕਟਾਂ' if second > 1 else 'ਵਿਕਟ'} 'ਤੇ {self.num(one)}"
        if (first, second) == (1, 2):
            return half_before(after(found))
        if (first, second) == (3, 4) and (word := three_quarters(after(found))):
            return word
        if (first, second) in FRACTIONS:
            return FRACTIONS[int(first), second]
        if first < second and TIME_UNIT.search(after(found)):
            return f"{self.num(one)} {self.num(two)}"
        if first <= second >= 5 and MARKS.search(before(found) + after(found)):
            return f"{self.count(second)} ਵਿੱਚੋਂ {self.num(one)}"
        return f"{self.num(one)} ਬਟਾ {self.num(two)}"

    def set_scores(self, found: re.Match[str]) -> Said:
        """Scores of the parts of a match: "6-4, 3-6, 7-5"."""
        if not SCORE.search(before(found, 60) + after(found, 60)):
            return None
        return re.sub(r"\d+-?", lambda m: self.count(int(m[0].rstrip("-"))) + " " * m[0].endswith("-"), found[0])

    def span(self, found: re.Match[str]) -> str:
        """A score, a school year or a range: "3-1"."""
        one, two = found[1], found[2]
        if len(one) < 3 > len(two) and SCORE.search(before(found) + after(found)) and not NO_SCORE.search(after(found)):
            return f"{self.count(int(one))} {self.count(int(two))}"
        if re.fullmatch(r"(?:1[5-9]|20)\d\d", one) and len(two) == 2:
            return f"{self.year(one)} {self.count(int(two))}"
        return self.pair(one, two)

    # Money and measures.

    def money(self, found: re.Match[str]) -> Said:
        parts = found.groupdict()
        sign = re.sub(r"[ .:]", "", parts.get("sign") or parts.get("back") or "₹")
        back = parts.get("back") or ""
        if sign == "$" and back in MONEY:
            sign = back
        one, many = MONEY.get(sign, MONEY["₹"])
        if back.startswith("ਰੁਪ"):
            one = many = back
        number, scale = found["n"], MONEY_SCALES[bare(parts["scale"])] if parts.get("scale") else ""
        number = number.rstrip("0").rstrip(".") if scale and "." in number else THOUSANDS.sub(r"\g<1>000", number)
        whole, _, part = number.replace(",", "").partition(".")
        rest = "" if scale in HALVED else None
        if parts.get("n2"):
            if parts.get("scale1"):
                first = f"{self.num(number, '')} {MONEY_SCALES[bare(parts['scale1'])]}"
                said = f"{first} ਤੋਂ {self.num(found['n2'], '')} {scale}"
            else:
                said = f"{self.pair(number, found['n2'], '')} {scale}"
            said = f"{said.strip()} {many}"
        elif scale:
            said = f"{self.num(number, rest)} {scale} {many}"
        elif len(part) == 2 and part != "00":
            cents = f"{self.count(int(part))} {DATA['cents'].get(sign, 'ਪੈਸੇ' if many == back else 'ਸੈਂਟ')}"
            said = f"{self.num(whole)} {many} {cents}" if int(whole) else cents
        elif part.strip("0"):
            said = f"{self.num(number, '')} {many}"
        else:
            word = one if int(whole) == 1 and not OBLIQUE.search(after(found)) else many
            said = f"{self.num(number.split('.')[0])} {word}"
        return said + self.each(found)

    def each(self, found: re.Match[str]) -> str:
        if not found["per"]:
            return ""
        size = f"{self.num(found['each'])} " if found["each"] and found["each"] != "1" else ""
        return f" ਪ੍ਰਤੀ {size}{per_unit(found['per'])}"

    def measure(self, found: re.Match[str]) -> Said:
        form, number, second = found["unit"], found["n"], found["n2"]
        unit = UNITS[bare(form)]
        if form in {'"', "″"} and (
            (number.isdigit() and int(number) > 300) or quoted(ahead(found.string, found.start()).rpartition("\n")[2])
        ):
            return None
        if form == "ਮਿਲੀ" and float(number.replace(",", "")) < 50:
            return None
        if form.isalpha() and form.isascii() and len(form) > 3 and re.match(r" [a-z]", after(found)):
            return None
        if form == "MP" and not (found[0].endswith(f"{number}MP") or "ਕੈਮਰ" in before(found) + after(found)):
            return None
        rest = unit if unit in HALVED else None
        said = self.pair(number, second, rest) if second else self.num(number, rest)
        if found["minus"]:
            said = f"ਮਾਈਨਸ {said}"
        if form.isascii() and unit in {"ਮਿੰਟ", "ਘੰਟੇ"}:
            is_one = number == "1" and not second
            if OBLIQUE.search(after(found)):
                unit = unit if is_one else {"ਮਿੰਟ": "ਮਿੰਟਾਂ", "ਘੰਟੇ": "ਘੰਟਿਆਂ"}[unit]
            elif is_one and unit == "ਘੰਟੇ":
                unit = "ਘੰਟਾ"
        return f"{said} {unit}{self.each(found)}"

    def scaled(self, found: re.Match[str]) -> str:
        """A count in thousands and more, or a range of them: "2.5 ਲੱਖ", "5-6 ਕਰੋੜ"."""
        number, second = found["n"], SCALES[bare(found["scale"])]
        number = number.rstrip("0").rstrip(".") if "." in number else number
        rest = "" if second in HALVED else None
        if not found["scale1"]:
            return f"{self.pair(number, found['n2'], rest) if found['n2'] else self.num(number, rest)} {second}"
        first = f"{self.num(number, '')} {SCALES[bare(found['scale1'])]}"
        # "20 ਹਜ਼ਾਰ ਕਰੋੜ" is one number.
        return f"{first} ਤੋਂ {self.num(found['n2'], '')} {second}" if found["n2"] else f"{first} {second}"

    def feet(self, found: re.Match[str]) -> str:
        inches = found[2] or found[3] or found[4]
        return f"{self.num(found[1])} ਫੁੱਟ" + (f" {self.num(inches)} ਇੰਚ" if inches else "")

    def with_half(self, found: re.Match[str]) -> str:
        """Numbers with a sign of a part: "2½", "½"."""
        whole, part = found[1], {"1/2": "½", "1/4": "¼", "3/4": "¾"}.get(found[2], found[2])
        if part == "½":
            return self.num(f"{whole or 0}.5", after(found))
        if not whole:
            return FRACTIONS[1, 4] if part == "¼" else three_quarters(after(found)) or FRACTIONS[3, 4]
        if (whole, part) == ("1", "¼"):
            return "ਸਵਾ"
        return f"ਸਵਾ {self.count(int(whole))}" if part == "¼" else f"ਪੌਣੇ {self.count(int(whole) + 1)}"

    # Names and codes.

    def phone(self, found: re.Match[str]) -> str:
        plus = "ਪਲੱਸ " if found[0].startswith("+") else ""
        return plus + ", ".join(self.digits(part) for part in re.findall(r"\d+", found[0]))

    def number(self, found: re.Match[str]) -> str:
        text = found[0]
        if text.isdigit() and self.is_code(found, text):
            return self.digits(text)
        return self.num(text)

    @staticmethod
    def is_code(found: re.Match[str], text: str) -> bool:
        lead, rest = before(found), after(found)
        if len(text) >= 8 and not text.endswith("000"):
            return True
        # A year may stand near such a word too.
        is_year = re.fullmatch(r"(?:19|20)\d\d", text)
        in_code = CODE_NEXT.search(lead) and not OBLIQUE.search(rest) if is_year else CODE.search(lead)
        if (len(text) >= 4 and in_code) or (len(text) >= 5 and NUMBERED.search(lead)):
            return True
        if PASSWORD.search(before(found, 60)):
            return True
        if len(text) in {3, 4} and HELPLINE.search(lead):
            return True
        return bool(
            text in HELP_NUMBERS and HELP.search(lead + rest) and (HELP_AFTER.search(rest) or HELP_BEFORE.search(lead))
        )

    def code(self, found: re.Match[str]) -> Said:
        """A code in groups: "ਮੀਟਿੰਗ ID 845 221 903"."""
        return self.phone(found) if CODE.search(before(found)) else None

    def dialled(self, found: re.Match[str]) -> str:
        names = {"*": "ਸਟਾਰ", "#": "ਹੈਸ਼"}
        return " ".join(names.get(sign) or self.digits(sign) for sign in found[0])

    def blood(self, found: re.Match[str]) -> Said:
        if not BLOOD.search(before(found) + after(found)):
            return None
        return f"{found[1]} {'ਪਾਜ਼ੇਟਿਵ' if found[2] == '+' else 'ਨੈਗੇਟਿਵ'}"

    def aircraft(self, found: re.Match[str]) -> str:
        return " ".join(self.count(int(part)) for part in found[0].split("-"))

    def network(self, found: re.Match[str]) -> str:
        return f"{ENGLISH[int(found[1] or found[2] or found[3])]} ਜੀ"

    def roman(self, found: re.Match[str]) -> str:
        total = last = 0
        for letter in reversed(found[2]):
            value = ROMAN[letter]
            total, last = total + (value if value >= last else -value), max(last, value)
        return f"{found[1]} {self.count(total)}"

    def not_out(self, found: re.Match[str]) -> Said:
        return " ਨਾਬਾਦ" if CRICKET.search(before(found) + after(found)) else None

    def below_zero(self, found: re.Match[str]) -> Said:
        return "ਮਾਈਨਸ" if re.search(r"[(=] ?$", before(found)) or COLD.search(before(found)) else None

    def steps(self) -> Iterable[Step]:
        for pattern, said in (*self._names(), *self._dates(), *self._amounts(), *self._signs(), *self._words()):
            yield rx(pattern), said
        yield N, self.number

    def _names(self) -> Iterable[Step]:
        yield (
            r"(?<!\w)@\w+|(?<![\w.-])[A-Za-z][\w-]{0,60}\.(?:com|in|org|net|gov|co|pk)(?:[/.][^\s,]*)?(?!\w)",
            lambda m: m[0],
        )
        yield "ੴ", lambda _: "ਇੱਕ ਓਅੰਕਾਰ"
        yield rf"{A}(?:ਮਃ|ਮਹਲਾ|ਮ:) ?(\d){Z}", lambda m: f"ਮਹਲਾ {self.ordinal(int(m[1]), 'ਾ')}"
        yield rf"(ਪਾਤਸ਼ਾਹੀ) (\d\d?){Z}", lambda m: f"{m[1]} {self.ordinal(int(m[2]), 'ੀ')}"
        yield rf"{A}24 ?[/xX×*] ?7{Z}", lambda _: "ਚੌਵੀ ਘੰਟੇ ਸੱਤੇ ਦਿਨ"
        yield r"(?<![\w*#])[*#]\d+(?:[*#]\d+)*#(?!\w)", self.dialled
        yield r"(?<!\w)(A|B|AB|O)([+-])(?: ?ve)?(?!\w)", self.blood
        # Television channels.
        yield (
            r"(News|ਨਿਊਜ਼)(?:-?18|-?24| 18(?= (?:ਪੰਜਾਬ|ਇੰਡੀਆ|ਨੇ|ਦੇ|ਦੀ|ਨਾਲ)))(?!\w)",
            lambda m: f"{m[1]} {'ਏਟੀਨ' if m[0].endswith('18') else 'ਟਵੰਟੀ ਫ਼ੋਰ'}",
        )
        # Telephones.
        yield (
            (
                r"(?<![\w.,-])(?:\+\d{1,3}[ -]?)?(?:[6-9]\d{4}[ -]?\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}"
                r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3})"
                r"(?!\w|[.,-]\d)"
            ),
            self.phone,
        )
        yield (
            (
                r"(?<![\w.,-])(?:0\d{2,4}[ -]\d{5,8}|0\d{2,4}[ -]\d{3,4}[ -]\d{3,4}|1800(?:[ -]?\d{3,4}){2}"
                r"|\+\d{1,3}(?:[ -]?\(?\d{2,5}\)?){2,5}|\d{3,4} \d{4} \d{4})(?![\w-]|[.,]\d)"
            ),
            self.phone,
        )
        yield r"(?<![\w.,-])\d{3,}(?:[ -]\d{2,}){1,5}(?![\w-]|[.,]\d)", self.code
        # American ones, and the code of a town there: "(559) 555-0156", "CA 93722".
        yield r"(?<![\w.,-])(?:\+?1[ -])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\w|[.,-]\d)", self.phone
        yield r"(?<=(?<![A-Z])[A-Z]{2} )\d{5}(?![\w,.])", lambda m: self.digits(m[0])
        yield r"(?<=[Xx*][Xx*])\d{3,6}(?!\w)", lambda m: self.digits(m[0])
        yield rf"{A}20[/-]20(?= ?(?:ਮੈਚ|ਕ੍ਰਿਕਟ|ਵਿਸ਼ਵ))", lambda _: "ਟਵੰਟੀ ਟਵੰਟੀ"
        yield rf"(?<![{G}])(?:T|ਟੀ)[ -]?20{Z}", lambda _: "ਟੀ ਟਵੰਟੀ"
        # "2ਜੀ ਮੰਜ਼ਿਲ" is the second floor and "2ਜੀ ਨੈੱਟਵਰਕ" is 2G.
        network = r"ਨੈੱ?ਟ|ਇੰਟਰ|ਮੋਬਾ|ਫ਼ੋਨ|ਡਾਟਾ|ਸਪੈਕਟ|ਸੇਵਾ|ਘੁਟਾਲ|ਘਪਲ|ਸਮਾਰਟ"
        yield rf"{A}([2-6]) ?G{Z}|{A}([4-6]) ?ਜੀ{Z}|{A}([23]) ?ਜੀ(?= (?:{network}))", self.network
        yield rf"{A}([1-6]) ?(?:BHK|bhk|ਬੀਐਚਕੇ){Z}", lambda m: f"{ENGLISH[int(m[1])]} ਬੀ ਐੱਚ ਕੇ"
        yield rf"{A}([23])[ -]?(?:D|ਡੀ){Z}", lambda m: f"{ENGLISH[int(m[1])]} ਡੀ"
        yield rf"{A}([48]) ?K(?= ?(?:ਵੀਡੀਓ|ਟੀਵੀ|ਡਿਸਪਲੇ|ਰੈਜ਼|ਰਿਕਾਰਡਿੰਗ|ਕੈਮਰ|TV|UHD|HDR))", lambda m: f"{ENGLISH[int(m[1])]} ਕੇ"
        yield rf"(?<![{G}])(?:G|ਜੀ) ?-? ?(7|20){Z}", lambda m: f"ਜੀ {'ਟਵੰਟੀ' if m[1] == '20' else ENGLISH[7]}"
        yield rf"(?<![{G}.,)=])\+([12]){Z}", lambda m: f"ਪਲੱਸ {ENGLISH[int(m[1])]}"
        yield rf"(?<=Boeing )(\d{{3}})-(\d{{3}}){Z}|(?<=ਬੋਇੰਗ )(\d{{3}})-(\d{{3}}){Z}", self.aircraft
        yield (
            r"(?<!\w)([A-Z]{2})[ -]?(\d\d?)[ -]?([A-Z]{1,3})[ -]?(\d{4})(?!\w)",
            lambda m: f"{m[1]} {self.count(int(m[2]))} {m[3]} {self.digits(m[4])}",
        )

    def _dates(self) -> Iterable[Step]:
        yield rf"(?<=[\s(]){Q}(\d\d)(?![\w'’.])", lambda m: self.count(int(m[1]))
        yield (
            (
                r"(?:(?<![\w./-])|(?<=\d{4}-))(?P<d>\d\d?) ?(?P<s>[/.-]) ?(?P<mo>\d\d?) ?(?P=s) ?(?P<y>[12]\d{3}|\d\d)"
                r"(?![\w/]|\.\d|-(?!\d\d?[/.]\d\d?[/.]\d))"
            ),
            self.date,
        )
        yield r"(?<![\w./-])(?P<y>[12]\d{3})(?P<s>[/.-])(?P<mo>\d\d)(?P=s)(?P<d>\d\d)(?![\w/-]|\.\d)", self.date
        yield rf"(?<=\d{{4}}) ?{D} ?(?=\d\d?([/.-])\d\d?\1[12]\d{{3}}(?!\d))", lambda _: " ਤੋਂ "
        months = any_of(MONTHS)
        yield rf"({months})-(\d\d?)-([12]\d{{3}})(?!\d)", self.month_first
        yield (
            rf"{A}(\d\d?)-({months})-([12]\d{{3}}|\d\d)(?!\d)",
            lambda m: f"{self.count(int(m[1]))} {m[2]} {self.year(m[3])}",
        )
        year = r"(?P<y>[12]\d{3})(?!\d)"
        yield rf"{A}(?P<d>\d\d?)(?:st|nd|rd|th)?[ -]?(?P<mo>{MONTH})(?:[ ,-]{{1,2}}{year})?", self.latin_date
        yield rf"{A}(?P<mo>{MONTH}) (?P<d>\d\d?)(?:st|nd|rd|th)?(?!\w)(?:,? {year})?", self.latin_date
        yield rf"{A}(\d{{3}}0)s(?!\w)", lambda m: f"{self.year(m[1])} ਦੇ ਦਹਾਕੇ"
        yield r"(?<![\w:])\d+(?::\d+){2,}(?![\w:])", lambda m: " ".join(self.count(int(p)) for p in m[0].split(":"))
        yield rf"{A}(\d+) ?: ?(\d+)(?: ?{D} ?(\d+))?(?![\d:])", self.verse
        yield (
            (
                rf"{A}(?P<h1>\d\d?)(?:[:.](?P<m1>[0-5]\d))?(?: ?(?P<half1>{HALF_DAY})| ?(?P<o1>ਵਜੇ))?"
                rf" ?(?:{D}|to) ?(?P<h2>\d\d?)"
                rf"(?:[:.](?P<m2>[0-5]\d))?(?: ?(?P<half2>{HALF_DAY})|(?P<o2> ?ਵਜੇ){Z}|(?<=[:.]\d\d)(?![\d:.]))"
            ),
            self.time_range,
        )
        yield (
            rf"{A}(\d+):([0-5][1-9]|[1-5]0) ?ਮਿੰਟ{Z}",
            lambda m: f"{self.num(m[1])} ਮਿੰਟ {self.count(int(m[2]))} ਸਕਿੰਟ",
        )
        yield (
            (
                rf"{A}(?P<h>\d\d?)(?:(?P<sep>[:.])(?P<m>[0-5]\d)(?!\d|[:.]\d))?(?: ?(?P<half>{HALF_DAY}))?"
                rf"(?P<o> ?ਵਜੇ{Z})?(?P<at>{AT})?"
            ),
            self.time,
        )
        yield rf"{A}(\d+) ?: ?(\d+)(?![\d:])", self.ratio

    def _amounts(self) -> Iterable[Step]:
        # Sections of a law, which look like a big number: "ਧਾਰਾ 379,411".
        yield (
            r"(?:(?<=ਧਾਰਾ )|(?<=ਧਾਰਾਵਾਂ ))\d{3}(?:,\d{3})+(?!\d)",
            lambda m: ", ".join(self.count(int(section)) for section in m[0].split(",")),
        )
        # Scales show three decimals: "5.000 ਕਿਲੋ" is five.
        yield rf"{A}(\d+)\.000(?= ?(?:kg|KG|Kg|ਕਿਲੋ|ਕਿ\.|ਲੀਟਰ|ltr|ਕੁਇੰਟਲ){Z})", lambda m: self.num(m[1])
        yield rf"{A}({N}) ?% ?{D} ?({N}) ?%", lambda m: f"{self.pair(m[1], m[2])} ਫ਼ੀਸਦੀ"
        # A number torn at its decimal point: "72 . 41 ਕਰੋੜ".
        yield rf"{A}(\d+) \. ?(\d+)(?= ?(?:%|(?:{SCALE}|ਫ਼ੀਸਦੀ|ਪ੍ਰਤੀਸ਼ਤ){Z}))", lambda m: self.num(f"{m[1]}.{m[2]}")
        yield (
            (
                rf"(?<![{G}])(?P<sign>{SIGN}) ?(?P<n>{N})(?: ?(?P<scale1>{MONEY_SCALE}){Z})? ?{D} ?{SIGN}? ?(?P<n2>{N})"
                rf"(?: ?(?P<scale>{MONEY_SCALE}){Z})?(?:/-)?(?: ?{BACK})?{PER}"
            ),
            self.money,
        )
        yield (
            (
                rf"(?<![{G}])(?P<sign>{SIGN}) ?(?P<n>{N})(?: ?(?P<scale>{MONEY_SCALE}){Z})?(?:/-|/=)?"
                rf"(?: ?(?P<back>{BACK})| ਡਾਲਰ{Z})?{PER}"
            ),
            self.money,
        )
        yield (
            rf"{A}(?P<n>{N}) ?{D} ?(?P<n2>{N})(?: ?(?P<scale>{SCALE}))?(?: ?(?P<back>{BACK})|/-(?: ?ਰੁਪਏ{Z})?){PER}",
            self.money,
        )
        yield (
            rf"{A}(?P<n>{N})(?: ?(?P<scale>{SCALE}))?(?: ?(?P<back>{BACK})|/[-=](?: ?ਰੁਪਏ{Z})?){PER}",
            self.money,
        )
        # The ending of an ordinal may stand apart, "27 ਵੇਂ", but "27 ਵੀ" is "27 too".
        yield (
            rf"{A}(\d{{1,4}})(?:-?ਵ| ਵ(?!ੀ{Z}|ਾ{Z}|ੇ{Z}))({'|'.join(ORDINALS)}){Z}",
            lambda m: self.ordinal(int(m[1]), m[2]),
        )
        yield rf"{A}([1-4])-?(?:ਲ|ਹਿਲ|ਜ|ਥ|ਰ)(ਾ|ੀਆਂ|ੀ|ੇ){Z}", lambda m: self.ordinal(int(m[1]), m[2])
        yield (
            rf"{A}(\d{{1,3}})(?:st|nd|rd|th)(?!\w)",
            lambda m: self.ordinal(int(m[1]), "ੀ" if FEMININE.search(before(m, 10) + after(m, 10)) else "ਾ"),
        )
        yield (
            r"(?<![\w.,])(\d)(?:['’] ?(\d\d?)(?:[\"″”]|''|’’)|['’](\d\d?)(?!\d)|[′]| ?ft\.? ?(\d\d?) ?in)" + Z,
            self.feet,
        )
        yield rf"{A}({N})[\"′']? ?[xX×*] ?({N})(?:[\"′']? ?[xX×*] ?({N}))?(?!\d)((?<=\d)['′’](?![{G}]))?", self.times
        yield (
            rf"(?P<minus>(?<![{G})])[-−–])?(?<![\d.,])(?P<n>{N})(?: ?{D} ?(?P<n2>{N}))?[ -]?(?P<unit>{UNIT}){Z}{PER}",
            self.after_from(self.measure),
        )
        yield rf"{A}(\d+)? ?([½¼¾])", self.with_half
        yield rf"{A}(\d+(?:\.\d+)?)[xX](?!\w)", lambda m: f"{self.num(m[1], '')} ਗੁਣਾ"
        yield rf"{A}(\d) (1/2|[13]/4)(?![\d/])", self.with_half
        yield (
            (
                rf"{A}(\d+\.50?)(?= ?(?:ਕਿਲੋ|ਲੀਟਰ|ਏਕੜ|ਕੁਇੰਟਲ|ਟਨ|ਮੀਟਰ|ਕਿਲੋਮੀਟਰ|ਫੁੱਟ|ਇੰਚ|ਗਜ਼|ਮੀਲ|ਹਾਰਸ ?ਪਾਵਰ|ਜੀ ?ਬੀ"
                rf"|ਮਿੰਟ|ਘੰਟੇ|ਘੰਟਿਆਂ|ਹਫ਼ਤੇ|ਸਾਲ|ਸਾਲਾਂ|ਮਹੀਨੇ|ਮਹੀਨਿਆਂ|ਕੱਪ|ਚਮਚ|ਚੱਮਚ|ਕਿੱਲੇ|ਗੁਣਾ|ਗੁਣਾਂ|ਦਿਨ){Z})"
            ),
            lambda m: self.num(m[1], after(m)),
        )
        yield rf"{A}\d{D}\d{D}\d(?![\w-])", lambda m: self.digits(m[0]).replace(" ", ", ")
        yield (
            rf"{A}(?P<n>{N})(?: ?(?P<scale1>{SCALE}))?(?: ?{D} ?(?P<n2>{N}))? ?(?P<scale>{SCALE}){Z}",
            self.after_from(self.scaled),
        )

    def _signs(self) -> Iterable[Step]:
        # Numbers in groups of three: "1.000.000", "10 000".
        yield (
            rf"{A}[1-9]\d{{0,2}}(?:(?:\.\d{{3}}){{2,}}|(?: 000)+)(?![{G}]|[.,]\d)",
            lambda m: self.count(int(re.sub(r"\D", "", m[0]))),
        )
        yield (
            rf"(?<=[₹$€£KkLrਏ-])/(?=\d+ ?{UNIT}{Z})|(?<=\d{{3}})/(?=\d+ ?(?:g|gm|kg|ml|ਗ੍ਰਾਮ|ਕਿਲੋ|ਲੀਟਰ){Z})",
            lambda _: " ਪ੍ਰਤੀ ",
        )
        yield (
            rf"{A}\d+(?:\.\d+){{2,}}{Z}",
            lambda m: " ਪੁਆਇੰਟ ".join(self.count(int(part)) for part in m[0].split(".")),
        )
        yield rf"{A}(9|26)/11(?![\d/])", lambda m: f"{self.count(int(m[1]))} ਗਿਆਰਾਂ"
        # The code of a post office behind the town.
        yield rf"(?<=[\u0A00-\u0A7F]) ?{D} ?([1-9]\d{{5}})(?![\d,.]\d|\d)", lambda m: f" {self.digits(m[1])}"
        yield r"(?<=\d)\*(?!\w)", self.not_out
        yield r"(?<=\d )[-−–](?= \d+ ?=)", lambda _: "ਘਟਾਓ"
        yield r"(?<![\w./,-])(\d+(?:\.\d+)?) ?/ ?(\d+)(?![\w/]|[.,-]\d)", self.slash
        yield r"(?<![\w./,-])\d\d?-\d\d?(?:, ?\d\d?-\d\d?)+(?![\w/-]|[.,]\d)", self.set_scores
        yield rf"(?<![{G}./-])({N}) ?{D} ?({N})(?![\w/]|{D}\d)", self.after_from(self.span)
        # "₹850+GST" adds, "50+ ਗੱਡੀਆਂ" are more than fifty.
        yield r"(?<=[\d₹$€£-]) ?\+ ?(?=[A-Z]{2}|ਜੀ\.? ?ਐੱ?ਸ|ਟੈਕਸ|ਸਕਿਓਰਿਟੀ|ਬਿਜਲੀ)", lambda _: " ਪਲੱਸ "
        yield rf"(?<=[\d%])\+(?= ?[{G}]*[\u0A00-\u0A7F])", lambda _: " ਤੋਂ ਵੱਧ"
        yield r"(?<=\d)( ?)\+(?= ?\d)", lambda m: f"{m[1]}ਜਮ੍ਹਾਂ"
        yield r"(?<=\d)\+(?!\w)", lambda _: "ਪਲੱਸ"
        yield r"×|(?<=\d)\*(?=\d)|(?<=\d )\*(?= \d)", lambda _: "ਗੁਣਾ"
        yield "÷", lambda _: "ਭਾਗ"
        yield r"(?<=[\d)\u0A00-\u0A7F])( ?)=(?= ?[\d₹])", lambda m: f"{m[1]}ਬਰਾਬਰ"
        yield r"#(?=\d)", lambda _: "ਨੰਬਰ"
        yield r"(?<!\w)#(?=[^\W\d])", lambda _: "ਹੈਸ਼ਟੈਗ"
        yield rf"(?<![{G})\d-])[-−](?=\d)", self.below_zero
        yield r"(?<=[\d\u0A00-\u0A7F-] )\+(?= \S)", lambda _: "ਪਲੱਸ"

    def _words(self) -> Iterable[Step]:
        # A unit without a number.
        yield r"(?<=ਪ੍ਰਤੀ )(?:ਕੁ|ਲੀ|ਮਿ)\.", lambda m: UNITS[m[0]]
        yield (
            (
                rf"(?<![{G}.])(?:ਕਿ\. ?ਮੀ\.?|ਕਿ\. ?ਗ੍ਰਾ\.?|ਮਿ\.ਲੀ\.?|ਸੈਂ?\.ਮੀ\.?|ਮਿ\.ਮੀ\.?"
                rf"|km/h|km|kg|cm|mm|ml|GB|MB|°C|sqft|%)(?![{G}])"
            ),
            lambda m: UNITS[bare(m[0])],
        )
        yield (
            rf"(?<=[\d\u0A00-\u0A7F]) ?/ ?(?=(?:km|kg|ltr|ਕਿਲੋ|ਲੀਟਰ|ਕੁਇੰਟਲ|ਏਕੜ|ਮਹੀਨਾ|ਦਿਨ|ਘੰਟਾ|ਮਿੰਟ|ਸਕਿੰਟ|ਪੀਸ){Z})",
            lambda _: " ਪ੍ਰਤੀ ",
        )
        yield (
            (
                rf"(?<![{G}.])(?:(?:{INITIAL}[.:]){{2,}}(?:{INITIAL}{Z})?|{LETTER_NAME}\.{LETTER_NAME}{Z}\.?"
                rf"|(?:(?:{LETTER_NAME}|[\u0A05-\u0A39])\. ?){{2,}}(?:{LETTER_NAME}{Z})?)"
            ),
            lambda m: re.sub(r"[.: ]+", " ", m[0]).rstrip() + " " * m[0].endswith(" "),
        )
        shorts = any_of(DATA["shorts"])
        yield (
            rf"(?<![{G}.]){shorts}[.:] ?(?=[{G}#+]){NOT_A_NAME}",
            lambda m: f"{SHORTS[bare(re.sub(r'[.: ]', '', m[0]))]} ",
        )
        # Nothing else is spelled like these two, so the dot may be missing.
        yield rf"(?<![{G}.])ਡਾ (?=[\u0A05-\u0A39A-Z]){NOT_A_NAME}|(?<!\w)Dr (?=[\u0A05-\u0A39A-Z])", lambda _: "ਡਾਕਟਰ "
        yield rf"(?<![{G}.])ਬੀ\. ?(?=[\u0A00-\u0A7F]+ ਕੌਰ{Z})", lambda _: "ਬੀਬੀ "
        yield rf"(?<![{G}])ਨੰ(?:\.|:?(?= ?\d))", lambda _: "ਨੰਬਰ"
        yield (
            rf"(?<!\w){any_of(DATA['latin_shorts'])}\. ?(?=[{G}])",
            lambda m: f"{LATIN_SHORTS[re.sub(r'[. ]', '', m[0])]} ",
        )
        yield r"(?<!\w)(?:No|no|NO)\. ?(?=\d)|№ ?", lambda _: "ਨੰਬਰ "
        yield rf"(?<=\d)( ?)ਈ[.:](?![{G}])", lambda m: f"{m[1]}ਈਸਵੀ"
        yield r"(?<!\w)(?:vs|VS|Vs)\b\.?", lambda _: "ਬਨਾਮ"
        yield (
            r"(ਭਾਗ|ਜੰਗ|ਯੁੱਧ|ਪਾਠ|ਟਾਈਪ|ਗਰੁੱਪ|ਫੇਜ਼|ਪੜਾਅ|Phase|Part|Type) ([IVX]+)(?!\w)",
            self.roman,
        )
        # A letter or a word joined to a number: "ਕੋਵਿਡ-19", "NH-44", "22-B".
        yield r"(?<=ਕੋਵਿਡ) ?- ?(?=\d)|(?<=COVID) ?- ?(?=\d)", lambda _: " "
        yield r"(?<=[A-Za-z\u0A00-\u0A7F])-(?=\d)|(?<=\d)-(?=[A-Za-z](?![A-Za-z]))", lambda _: " "
