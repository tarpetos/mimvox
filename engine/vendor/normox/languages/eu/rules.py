"""Basque: counting goes by twenties, written endings join the number word, and "bat" stands after what it counts."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, PER, FOREIGN = DATA["units"], DATA["money"], DATA["per"], DATA["foreign"]
MONTHS, SHORT_MONTHS, DAYS, FRACTIONS = DATA["months"], DATA["short_months"], DATA["days"], DATA["fractions"]
KINGS, EVENTS = set(DATA["kings"]), tuple(DATA["events"])
HEADS = tuple(DATA["heads"])
TO_TWENTY = [
    "zero",
    "bat",
    "bi",
    "hiru",
    "lau",
    "bost",
    "sei",
    "zazpi",
    "zortzi",
    "bederatzi",
    "hamar",
    "hamaika",
    "hamabi",
    "hamahiru",
    "hamalau",
    "hamabost",
    "hamasei",
    "hamazazpi",
    "hemezortzi",
    "hemeretzi",
]
TWENTIES = ("", "hogei", "berrogei", "hirurogei", "laurogei")
HUNDREDS = [
    "",
    "ehun",
    "berrehun",
    "hirurehun",
    "laurehun",
    "bostehun",
    "seiehun",
    "zazpiehun",
    "zortziehun",
    "bederatziehun",
]
ROMAN_SIGNS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = {"+": "gehi", "-": "ken", "−": "ken", "–": "ken", "=": "berdin", ":": "zati", "/": "zati", "÷": "zati"}
SUMS |= dict.fromkeys("*×xX", "bider") | {"?": "zenbat"}
SITES = "com|org|net|eus|es|fr|eu|info|tv|cat|edu|gov|biz|io|me|online|shop|blog"
FILES = "pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind])}){rest}")


LOW, HIGH = "a-zñçáéíóúü", "A-ZÑÇÁÉÍÓÚÜ"
# A number: "12 500", "1.200.000", "3,200", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3})+(?![\d.]\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)|[1-9]\d{0,2}[,.] 000(?!\d)|\d+(?:[.,]\d+)?)"
)
# A comma or a colon after a word may have lost its space: "luzera:19,8".
CHAINED = r"(?<![\w/])(?<!\d[.,:])(?<!(?<!\w)[.,])"
LOOSE = CHAINED + r"(?<!\d[-–—])"
END = r"(?![\w/]|[.,:]\d)"
DASH = r"\s?[-–—‑−]\s?"
YEAR = r"(?:1\d{3}|20\d\d)"
DAY = r"(?:0?[1-9]|[12]\d|3[01])(?!\d)"
MONTH_NUMBER = r"(?:0?[1-9]|1[0-2])(?!\d)"
# What people write right after digits: "2014an", "5eko", "16koa", "3ren", "10etarako".
MORE = (
    "(?:a|ak|ek|ei|en|ena|enak|ari|aren|arena|arekin|arentzat|arengatik|ekin|entzat|engatik|an|ean|etan|etako|etakoa"
    "|etatik|etara|az|ez|ik|rik|z|k|n|ra|tik|tzat|tan|etaz|xe)"
)
ENDING = (
    rf"(?:(?:e?ko|e?tako|etako|e?rako|e?tarako){MORE}?|(?:arentzako|entzako|rentzako){MORE}?|(?:aren|ren|en){MORE}?"
    "|a|ak|ek|ei|ari|arekin|ekin|rekin|arentzat|entzat|rentzat|arengatik|engatik|rengatik|gatik|an|ean|n|e?tan|e?tik"
    "|e?tatik|e?ra|e?tara|e?raino|e?taraino|e?rantz|e?tarantz|az|ez|z|k|ri|rik|ik|e?tariko|e?tarikoa|e?ro|dik)"
)
# Right after the digits, after a hyphen, and a few that cannot be a word of their own also after a space.
SPACED = "ean|an|etan|etatik|etara|etako|etarako|eko|ko|etik|tik"
TAIL = re.compile(rf"(?i)[-‑–'’]?({ENDING})(?![\w'’]|-[^\W\d])|\s?-\s?({SPACED})(?!\w)| ({SPACED})(?!\w)")
PLURAL = re.compile(r"et[a](?:n|t|r|k|z)|(?:ek|ei|ekin|entzat|engatik|entzako\w*|en(?!g).*)$")
UNIT = rf"(?:{longest_first(UNITS)})(?![^\W_]|[²³])"
GLUED = rf"(?:{longest_first(DATA['glue'])})(?={ENDING}(?!\w))"
MONEYS = rf"(?:(?:{longest_first(word for word in MONEY if word[0].isalpha())})(?!\w)|[€$£¥])"
PER_UNIT = rf" ?/ ?(?:\d{{1,3}} ?)?(?:{longest_first(PER)})(?!\w)"
BIGS = "mila|milioi|M|k|K|mill?\\.?|mio\\.?"
ROMAN = "[IVXLCDM]"
MONTH_AHEAD = re.compile(rf"(?i)(?<!\w)(?:{'|'.join(MONTHS)}|hil)a?(?:k|ren)?,? $")
MONTH_CHAIN = re.compile(rf"(?i)(?<!\w)(?:{'|'.join(MONTHS)}|hil)a?(?:k|ren)? [\d,. ]*(?:eta )?$")
TIME_AHEAD = after_word("time_words", r"(?!\w)(?:[^.!?\n]|(?<=\d)\.(?=\d)){0,25}$")
SCORE_NEAR = after_word("score_words", r"(?!\w)")
PHONE = after_word("phone_words", r"\.?(?:[^\w\n]|\d|\s(?:eta|edo|zenbakira|zenbakia|hau)\b){0,40}$")
PHONE_AFTER = re.compile(r" (?:telefono|zenbakira|deitu|telefonora)")
CODE = after_word("code_words", r"[^\w\n]{0,4}$")
ADDRESS = after_word("address", r",? (?:\d+,? )?$")
COLD = after_word("cold", r"(?!\w)")
VERSE = re.compile(rf"(?<!\w)(?:{longest_first(DATA['bible'])})\.? (?:\d+[,:]\d+(?:-\d+)?[;,] ?)?$")
BETWEEN = re.compile(r"(?: ?[^\s,.;\d]+)?(?: [^\s,.;\d]+)? (?:bitarte|arte(?:an|ko|ra)|tarte)")
NOUNS = longest_first(DATA["nouns"])


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def low(number: int) -> str:
    """A number under a hundred: "hogeita hamabost", "laurogeita hemeretzi"."""
    twenties, rest = divmod(number, 20)
    if not twenties:
        return TO_TWENTY[rest]
    return TWENTIES[twenties] + (f"ta {TO_TWENTY[rest]}" if rest else "")


def cardinal(number: int) -> str:
    """A number in words. "eta" stands ahead of its last part: "mila eta ehun", "mila ehun eta hamar"."""
    if number < 100:
        return low(number)
    if number < 1000:
        return HUNDREDS[number // 100] + (f" eta {low(number % 100)}" if number % 100 else "")
    names = {10**12: "bilioi", 10**6: "milioi", 1000: "mila"}
    size = next(size for size in names if number >= size)
    name = names[size]
    times, rest = divmod(number, size)
    head = f"{cardinal(times)} {name}" if times > 1 else "mila" if size == 1000 else f"{name} bat"
    if not rest:
        return head
    last = rest <= 100 or (rest < 1000 and rest % 100 == 0) or (size > 1000 and rest % 1000 == 0)
    return f"{head}{' eta ' if last else ' '}{cardinal(rest)}"


def ordinal(number: int) -> str:
    if number == 1:
        return "lehen"
    said = cardinal(number)
    return (said[:-1] if said.endswith("bost") else said) + "garren"


def join(words: str, ending: str) -> str:
    """The words with the ending that somebody wrote after them: "bost" with "an" is "bostean", "hiru" with "etan" is
    "hiruretan" and "hamaika" with "ean" is "hamaikan".
    """
    ending = ending.lower()
    if ending in ("e", ""):
        return words
    if words[-1] not in "aeiou":
        if words.endswith("bat") and re.match("e?ta[ntrk]", ending):
            # One has no plural: "1etan" is "batean".
            ending = re.sub("^e?ta", "e", ending).replace("en", "ean", 1)
        if ending == "dik":
            return words + ending if words[-1] == "n" else f"{words}etik"
        if ending[0] == "r" and ending[1] not in "ao":
            ending = ending[1:]
        elif ending in ("n", "an"):
            ending = "ean"
        elif ending[0] not in "aei":
            ending = f"e{ending}"
        return words + ("r" if words[-1] == "r" else "") + ending
    if ending[0] == "e" and not PLURAL.match(ending):
        ending = "an" + ending[3:] if ending.startswith("ean") else ending[1:]
    ending = {"ik": "rik", "dik": "tik"}.get(ending, ending)
    if words[-1] == "a":
        return words + ending[1:] if ending[0] == "a" else words[:-1] + ending if ending[0] == "e" else words + ending
    if ending == "n":
        ending = "an"
    if words.endswith(("hiru", "lau")) and (ending[0] == "e" or ending == "ak"):
        ending = f"r{ending}"
    return words + ending


def tail(text: str, end: int) -> tuple[str, int]:
    """The ending that is written after a number or a unit, and where it stops."""
    if m := TAIL.match(text, end):
        written = m[m.lastindex]
        # "3A" and "5 K" are names, "10ETAN" is not.
        if not (written.isupper() and len(written) < 2 and text[m.start()] not in "-‑"):
            return written.lower(), m.end()
    return "", end


def ended(m: re.Match[str], words: str, end: int | None = None) -> tuple[str, int]:
    ending, end = tail(m.string, m.end() if end is None else end)
    return join(words, ending), end


def counted(number: str, name: str, ending: str = "") -> str:
    """So many of something: "bost metroko", and "metro bateko" for one."""
    return f"{name} {join('bat', ending)}" if number == "bat" else f"{number} {join(name, ending)}"


def from_roman(digits: str) -> int:
    """The value of a Roman number, 0 when it is written in a wrong way."""
    values = [ROMAN_SIGNS[sign] for sign in digits]
    number = sum(-v if v < max(values[i:]) else v for i, v in enumerate(values))
    left, right = number, ""
    for value, sign in (
        *((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL")),
        *((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")),
    ):
        right += sign * (left // value)
        left %= value
    return number if right == digits else 0


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:(?:\.\d{3})+|(?:,\d{3}){2,}|,\d00)", written):
        return int(re.sub("[.,]", "", written)), ""
    if grouped := re.fullmatch(r"(\d{1,3}(?:\.\d{3})+),(\d+)", written):
        return int(grouped[1].replace(".", "")), grouped[2]
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), decimals


def digits(written: str) -> str:
    return " ".join(TO_TWENTY[int(digit)] for digit in written if digit.isdigit())


def groups(written: str) -> str:
    """The digits of a telephone number or a code, group by group."""
    parts: list[str] = []
    for group in re.findall(r"\d+", written):
        parts += re.findall(r"\d{3}(?!\d(?!\d))|\d{1,2}", group) if len(group) > 4 else [group]
    return ", ".join(digits(part) for part in parts)


def pair(written: str) -> str:
    return digits(written) if written[0] == "0" and len(written) > 1 else cardinal(int(written))


def say(written: str) -> str:
    """A number as written: "2,5" is "bi koma bost"."""
    if written[0] == "0" and written.isdigit() and len(written) > 1:
        return digits(written)
    whole, decimals = value(written)
    if not decimals.strip("0"):
        return cardinal(whole)
    one_by_one = decimals[0] == "0" or len(decimals) > 3
    return f"{cardinal(whole)} koma {digits(decimals) if one_by_one else cardinal(int(decimals))}"


def share(part: int, whole: int) -> str:
    if (part, whole) == (1, 2):
        return "erdi"
    name = FRACTIONS[str(whole)]
    return f"{name} bat" if part == 1 else f"{cardinal(part)} {name}"


def pairs(first: str, last: str) -> str:
    """Two numbers next to each other, as people say "hamar-hamabost"."""
    return f"{first}{'–' if ' ' in first + last else '-'}{last}"


def day_of(year: str, month: int, day: str) -> str:
    head = f"{join(cardinal(int(year)), 'ko')} " if year else ""
    return f"{head}{MONTHS[month - 1]}aren {cardinal(int(day))}"


def clock(hours: int, minutes: int, ending: str) -> str:
    """A time with its ending: "hamarretan", "bederatzi eta erdietan", "hamarrak eta laurdenean", "ordu bata"."""
    hours = hours or 12
    name = {1: "ordu bat", 2: "ordu bi"}.get(hours) or cardinal(hours)
    if ending == "k":
        ending = "ak"
    if minutes not in (0, 30):
        # "3:20ak dira" is "hirurak eta hogei dira".
        ending = "" if ending == "ak" else ending
        past = "laurden" if minutes == 15 else low(minutes)
        return f"{join(name, 'a' if hours == 1 else 'ak')} eta {join(past, ending)}"
    if minutes:
        name = f"{name} eta erdi"
    one = hours == 1 and not minutes
    if ending in ("", "a", "ak"):
        return join(name, "a" if one else "ak")
    # People write "18:30ean", "18:00an" and "18:30tan" for the same.
    place = {"ean": "n", "an": "n", "n": "n"}.get(ending) or re.sub("^e?(?:ta)?(?=[tkr])", "", ending)
    place = place.removeprefix("eta").removeprefix("ta") if place.startswith(("eta", "ta")) else place
    if place[0] not in "ntkr" or place in ("k", "rekin", "ri", "ren"):
        return join(name, ending)
    if one:
        return join(name, "ean" if place == "n" else f"e{place}")
    return join(name, f"eta{place}")


def language_of(m: re.Match[str]) -> str:
    """Give "en" or "es" for a number inside an English or a Spanish sentence, and nothing for the others."""
    ahead = re.split(r"[.!?|;]\s|\n", before(m))[-1]
    near = ahead + " " + re.split(r"[.!?|;]\s|\n", after(m))[0]
    words = re.findall(r"[^\W\d_]+", near.lower())
    known = set(words)
    if known & set(FOREIGN["basque"]) or re.search(
        rf"(?<!\w)(?:{'|'.join(MONTHS)})(?:a|ak|aren)?(?!\w)", " ".join(words)
    ):
        return ""
    # Names such as "García" stand in Basque texts too: only words in one size count.
    if re.search(r"(?<!\w)(?:[a-zñáéíóú]+(?:ción|sión|ías?|ciones)|[A-ZÑÁÉÍÓÚ]+(?:CIÓN|SIÓN|ÍAS?|CIONES))(?!\w)", near):
        return "es"
    strong = len(known & set(FOREIGN["strong"]))
    points = {tongue: len(known & set(FOREIGN[tongue])) for tongue in ("en", "es")}
    best = max(points, key=lambda tongue: points[tongue])
    return best if points[best] + strong * bool(points[best]) > 1 and points[best] * 6 >= len(words) else ""


def english(number: int) -> str:
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if number >= size:
            return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if number < 20:
        return FOREIGN["en_ones"][number]
    return FOREIGN["en_tens"][number // 10 - 2] + (f"-{FOREIGN['en_ones'][number % 10]}" if number % 10 else "")


def english_nth(number: int) -> str:
    head, last = re.fullmatch(r"(.*?)(\w+)", english(number)).groups()
    return head + (FOREIGN["en_nth"].get(last) or re.sub("y$", "ie", last) + "th")


def english_year(number: int) -> str:
    """A number of four digits as a year: "twenty fifteen", "nineteen oh five"."""
    century, rest = divmod(number, 100)
    if not 1100 <= number < 2100 or (century == 20 and rest < 10):
        return english(number)
    return f"{english(century)} {'hundred' if not rest else f'oh {english(rest)}' if rest < 10 else english(rest)}"


def spanish(number: int) -> str:
    if number >= 10**6:
        times, rest = divmod(number, 10**6)
        head = "un millón" if times == 1 else f"{short_uno(spanish(times))} millones"
    elif number >= 1000:
        times, rest = divmod(number, 1000)
        head = "mil" if times == 1 else f"{short_uno(spanish(times))} mil"
    elif number > 100:
        head, rest = FOREIGN["es_hundreds"][number // 100 - 1], number % 100
    elif number == 100:
        return "cien"
    elif number < 30:
        return FOREIGN["es_ones"][number]
    else:
        ones = f" y {FOREIGN['es_ones'][number % 10]}" if number % 10 else ""
        return FOREIGN["es_tens"][number // 10 - 3] + ones
    return f"{head} {spanish(rest)}" if rest else head


def short_uno(said: str) -> str:
    return said.removesuffix("uno") + "un" if said.endswith(" uno") else said.replace("veintiuno", "veintiún")


def same_size(written: str, said: str) -> str:
    return said[0].upper() + said[1:] if written[0].isupper() else said


class Rules(Steps):
    def prepare(self, text: str) -> str:
        text = super().prepare(text)
        # "09: 00etatik" and "10:0etan" are times with a slip.
        text = re.sub(r"(?<![\w:.,])(\d\d?): ([0-5]\d)(?=e?ta|ea?n|ak)", r"\1:\2", text)
        text = re.sub(r"(?<![\w:.,])(\d\d?:0)(?=e?ta[nrtk])", r"\g<1>0", text)
        text = re.sub(rf"(?<=[{LOW}]{{3}})(?=\d\d?:\d\d(?!\d))", " ", text)
        # "Gorka2022.03.21", and "2017zko" of the eastern dialects.
        text = re.sub(rf"(?<=[{LOW}]{{3}})(?={YEAR}([./-])[01]\d\1[0-3]\d(?!\d))", " ", text)
        text = re.sub(rf"(?<![\w.,])({YEAR})-?z(?=ko(?!\w))", r"\1", text)
        # "9,30ean" is a time: decimals take no such ending.
        text = re.sub(
            r"(?<![\w:.,/])([01]?\d|2[0-4]),([0-5]\d)(?=-?(?:ean|etan|etatik|etara|etako)(?!\w))", r"\1:\2", text
        )
        text = re.sub(r"(?<=[zdu]eko )([01]?\d|2[0-4]),([0-5]\d)(?![\w.,])(?! \w)", r"\1:\2", text)
        # "21:00-(e)tan" leaves it to the reader.
        text = re.sub(r"(?<=\d)-?\(e\)(?=[a-z])", "e", text)
        return re.sub(rf"(?<![\w.@#/=&-])([{LOW}]{{4,}})(?=\d+(?![\w@]|\.[a-z]|-[a-z\d]*\.))", r"\1 ", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._foreign()
        yield from self._phones()
        yield from self._dates()
        yield from self._short_forms()
        yield from self._times()
        yield from self._sums()
        yield from self._romans()
        yield from self._amounts()
        yield from self._ordinals()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "2. esk. 5" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            if last and gap in ("", " ") and text[last.end - 1] == "." and last.said[-1:] != ".":
                out[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                out.append(place)
        return out

    # Steps.

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"https?://[^\s\"<>|]+|(?<![\w-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{13,}(?!\w)"
                r"|(?<!\w)(?=\w*\d)(?=[^\W_]*_)\w+(?:-\w+)*|#[^\W\d]\w*|(?<![\w@])@[a-z_][\w.]*\w"
            ),
            lambda m: m[0],
        )
        yield (
            (
                rf"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})"
                rf"(?:-(?={ENDING}))?(?![^\W_])"
            ),
            lambda m: m[0] if re.search("[^\\W\\d]", m[0].rpartition(".")[0]) else None,
        )
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)"
                r"(?::[0-5]\d)?(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{join(day_of(m[1], int(m[2]), m[3]), 'a')}, {clock(int(m[4]), int(m[5]), '')}"
                if int(m[2]) and int(m[3])
                else None
            ),
        )
        yield (
            r"(?<!\w)0x([0-9a-fA-F]{2,})(?!\w)",
            lambda m: "zero x " + " ".join(TO_TWENTY[int(sign)] if sign.isdigit() else sign.upper() for sign in m[1]),
        )
        yield rf"(?<![\w.])[Kk][Mm][ .]?0(?=-?{ENDING}(?!\w)|(?!\w|[.,]\d))", lambda m: ended(m, "kilometro zero")
        yield r"(?<![\w/])(?:24/7|7/24)(?![\w/])", lambda _: "hogeita lau orduz, astean zazpi egunez"

    def _foreign(self) -> Iterable[Step]:
        """Numbers of Spanish and English sentences in their own language."""
        # From one day to another: "2003/12/05-12".
        yield (
            rf"(?<![\w.,/:-])({YEAR})([./])({MONTH_NUMBER})\2({DAY})-({DAY})(?![\w/]|[.,:-]\d)",
            self._days,
        )
        months = FOREIGN["es_months"]
        yield (
            rf"{CHAINED}({DAY})[./-]({MONTH_NUMBER})[./-]({YEAR})(?![\w/])",
            lambda m: (
                f"{spanish(int(m[1]))} de {months[int(m[2]) - 1]} de {spanish(int(m[3]))}"
                if language_of(m) == "es"
                else None
            ),
        )
        yield (
            rf"{CHAINED}(\d\d?)[:.]([0-5]\d)(?: ?h\.?)?(?![\w:]|[.,]\d)",
            lambda m: (
                None
                if (tongue := language_of(m)) == "" or int(m[1]) > 24
                else spanish(int(m[1])) + (f" {spanish(int(m[2]))}" if int(m[2]) else "")
                if tongue == "es"
                else english(int(m[1])) + (f" {english(int(m[2]))}" if int(m[2]) else " o'clock")
            ),
        )
        yield (
            rf"{LOOSE}({YEAR})[-–]({YEAR})(?![\w/]|[.,:-]\d)",
            lambda m: (
                f"{spanish(int(m[1]))} a {spanish(int(m[2]))}"
                if (tongue := language_of(m)) == "es"
                else f"{english_year(int(m[1]))} to {english_year(int(m[2]))}"
                if tongue
                else None
            ),
        )
        yield rf"{CHAINED}(\d{{1,3}})(st|nd|rd|th)(?!\w)", lambda m: english_nth(int(m[1]))
        # "Decreto 218/2005", "artículo 7.2", "grupo B1-B2", "XVI muestra".
        yield (
            rf"{LOOSE}(\d{{1,4}})([/.])(\d{{1,4}})(?![\w/]|[.,]\d)",
            lambda m: (
                f"{spanish(int(m[1]))} {'barra' if m[2] == '/' else 'punto'} {spanish(int(m[3]))}"
                if language_of(m) == "es"
                and (m[2] == "/" or re.search(r"(?i)(?:art\.|artículos?|apartado|punto) $", before(m)))
                else None
            ),
        )
        yield (
            r"(?<=[^\W\d_])-?([1-9]\d{0,3})(?![\d_/]|[.,:]\d|[^\W_])",
            lambda m: f" {(spanish if tongue == 'es' else english)(int(m[1]))}" if (tongue := language_of(m)) else None,
        )
        yield (
            r"(?<![\w'’&/.])([IVX]{2,})(?![\w'’&/])",
            lambda m: (
                (spanish if tongue == "es" else english)(from_roman(m[1]))
                if (tongue := language_of(m)) and from_roman(m[1])
                else None
            ),
        )
        yield (
            r"(?<![\w.])km (\d{1,4})(?!\w|[.,]\d)",
            lambda m: f"kilómetro {spanish(int(m[1]))}" if language_of(m) == "es" else None,
        )
        yield (
            rf"{CHAINED}({N})(?: ?(%|€|(?:km|kg|cm|ft|min|m|g|l|h)(?!\w)))?(?!\w|[.,:/-]\d|-\w)",
            self._other_tongue,
        )

    def _other_tongue(self, m: re.Match[str]) -> Said:
        number, decimals = value(m[1])
        tongue = language_of(m)
        if not tongue or number >= 10**9 or (m[1][0] == "0" and len(m[1]) > 1 and not decimals):
            return None
        tell, point = (spanish, "coma") if tongue == "es" else (english, "point")
        said = english_year(number) if tongue == "en" and re.fullmatch(YEAR, m[1]) and not m[2] else tell(number)
        if tongue == "es" and not decimals and (m[2] or re.match(r" [^\W\d]+s(?!\w)", after(m))):
            said = short_uno(said)
        if decimals.strip("0"):
            said += f" {point} " + " ".join(tell(int(digit)) for digit in decimals)
        return said + (f" {FOREIGN[f'{tongue}_units'][m[2]]}" if m[2] else "")

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w-])[A-Z]{2}\d\d(?: ?[\dA-Z]{4}){2,}(?: ?[\dA-Z]{1,3})?(?!\w)",
            lambda m: ", ".join(part if part.isalpha() else groups(part) for part in re.findall("[A-Z]+|\\d+", m[0])),
        )
        # Accounts and numbers of meetings: "3035.0188.9218. 8101.4603", "875 6896 4141".
        yield (
            (
                r"(?<![\w.,/:-])(?:\d{4}(?:[ -]|\. ?)\d{4}(?:(?:[ -]|\. ?)\d{2,4}){1,4}|\d{3}[ -]\d{3,4}[ -]\d{4})"
                r"(?![\w-]|[.,/]\d)"
            ),
            lambda m: None if re.fullmatch(rf"{YEAR}(?:[ -]{YEAR})+", m[0]) else groups(m[0]),
        )
        yield (
            r"(?<![\w.,/:-])\d{2,4}(?:\.\d{2,3}){2,3}(?![\w-]|[.,/]\d)",
            lambda m: (
                ended(m, groups(m[0]))
                if (
                    not re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3}){2}", m[0])
                    and (PHONE.search(before(m)) or re.match("[ -]telefono", after(m)))
                )
                or re.fullmatch(r"[6-9]\d\d(?:\.\d\d){3}", m[0])
                or (re.fullmatch(r"[6-9]\d\d(?:\.\d{3}){2}", m[0]) and re.search("(?i)telefono|tel", before(m)))
                else None
            ),
        )
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "izartxoa " + " izartxoa ".join(digits(part) for part in m[1].split("*")) + " traola",
        )
        # The code of a product, a number of a car, an order, and two telephones side by side.
        yield (
            r"(?<![\w-])([A-Z]{1,3})-(\d{5,}(?:-\d{1,4})?)(?![\w-])",
            lambda m: f"{m[1]} {', '.join(groups(part) for part in m[2].split('-'))}",
        )
        yield r"(?<![\w.,/:-])\d{5,}-\d{1,3}(?![\w-]|[.,/:]\d)", lambda m: groups(m[0])
        yield (
            r"(?<=[Mm]atrikula )\d{4}(?= ?[B-DF-HJ-NP-TV-Z]{3}(?!\w))|(?<=[Ee]skaera )\d{5,}(?![\w/-]|[.,:]\d)",
            lambda m: groups(m[0]),
        )
        yield r"(?<=\d{3} \d{3} \d{3}) (?=[679]\d\d \d{3} \d{3}(?![\w-]| \d))", lambda _: ", "
        gap, free = r"[\s()./–-]{0,3}", r"(?<![\w,/-])(?<!\d\.)"
        yield (
            rf"{free}\(?(\+\s?)(\d(?:{gap}\d){{8,13}})(?!\d)",
            lambda m: ended(m, f"plus {groups(m[2])}"),
        )
        yield (
            (
                rf"{free}(?:[6-9]\d\d[ .-]\d\d(?P<a>[ .-])\d\d(?P=a)\d\d|[6-9]\d\d(?P<b>[ -])\d{{3}}(?P=b)\d{{3}}"
                r"|[6-9]\d\d[ -]\d{6}|0\d(?P<c>[ .])\d\d(?P=c)\d\d(?P=c)\d\d(?P=c)\d\d)(?!\d|[.,-]\d)"
            ),
            lambda m: None if re.match(rf" ?(?:{MONEYS}|{UNIT})", after(m)) else ended(m, groups(m[0])),
        )
        yield (
            r"(?<![\w.,/:-])\d{3,}(?:[ /-]\d{2,})*(?!\d|[-/:.,]\d)",
            lambda m: (
                ended(m, groups(m[0]))
                if not re.match(rf" ?(?:{MONEYS}|{UNIT}|%)", after(m))
                and not (len(m[0]) == 4 and re.match(YEAR, m[0]))
                and (
                    PHONE.search(before(m))
                    or (len(m[0]) < 6 and PHONE_AFTER.match(m.string, tail(m.string, m.end())[1]))
                )
                else None
            ),
        )
        yield r"(?<=ISBN)(?:[- ]1[03])? ?:? ?[\d-]{10,17}(?!\w)", lambda m: f" {groups(m[0])}"
        yield (
            r"(?<![\w.,/-])\d{4,}(?:[ -]\d{3,})*(?=[A-Z](?!\w)|(?!\w|-\d|[.,]\d))",
            lambda m: (
                groups(m[0])
                if CODE.search(before(m)) or (m[0].isdigit() and len(m[0]) > 8 and m[0][-3:] != "000")
                else None
            ),
        )

    def _short_forms(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.])({longest_first(DATA['phrases'])})(?!\w)",
            lambda m: self._stop(m, DATA["phrases"][m[1]]),
        )
        yield (
            rf"(?i)(?<![\w./@-])({longest_first([*DATA['openers'], *DATA['closers']])})\.(?![^\W\d_]\.)",
            self._short,
        )
        yield (
            rf"(?i)(?<![\w./@-])(?<!\d )({longest_first(DATA['bare'])})(?![\w/.-])",
            lambda m: None if m[1].isupper() else same_size(m[1], DATA["bare"][m[1].lower()]),
        )
        yield r"(?<![\w./@-])(?:P|p)\.? ?(?=\d{1,3}\. orr)", lambda _: ""
        yield r"(?<!\w)(?:[Oo]r|[Oo]rr)\.(?= ?\d(?!\d?[:.]\d\d))|(?<=\d\. )orr?\.|(?<=\d )orr?\.", self._page
        yield (
            r"(?<!\w)(Mt|Mk|Lk|Jn)\.?(?= \d+[,:.] ?\d)",
            lambda m: {"Mt": "Mateo", "Mk": "Markos", "Lk": "Lukas", "Jn": "Joan"}[m[1]],
        )
        # "3. zk.", "zk. 12" and "12 zk.an".
        number = r"(?:zk|zkia|znb)"
        yield (
            rf"{LOOSE}(\d{{1,4}})(\.?) {number}(?!\w)(\.?)",
            lambda m: self._stop_tail(m, f"{ordinal(int(m[1])) if m[2] else cardinal(int(m[1]))} zenbakia"),
        )
        yield rf"(?i)(?<!\w){number}(?:(?:\.:?|(?= \d))(?=\s?\d)|(?=:))", lambda _: "zenbakia"
        yield rf"(?<!\w){number}\.(?!\w)", lambda m: self._stop(m, "zenbakia")
        yield (
            r"№ ?(\d+)|(?<!\w)[Nn][or]?[º°] ?(\d+)(?![\w/])|(?<![\w&])#(\d{1,4})(?!\w)",
            lambda m: f"{ordinal(int(m[1] or m[2] or m[3]))} zenbakia",
        )
        yield r"(?<!\w)([Jj])n\. ?/ ?[Aa]nd\.", lambda m: f"{m[1]}aun-andreok"
        # Days of the week in opening hours: "al.-or. 9:00-14:00".
        names = longest_first(DAYS)
        yield (
            rf"(?i)(?<![\w.-])({names})\.?{DASH}({names})(?![\w-])\.?(?=\s?:?\s?\d)",
            lambda m: f"{join(DAYS[m[1].lower()][:-1], 'tik')} {join(DAYS[m[2].lower()][:-1], 'ra')}",
        )
        yield (
            rf"(?i)(?<![\w.-])(?<!\d )({names})\.(?=:? ?\d\d?[:.]\d\d)",
            lambda m: DAYS[m[1].lower()],
        )
        # "Astel. 5", "og. 8", and any of them before a month: "or., urriak 9".
        yield (
            (
                rf"(?i)(?<![\w.-])(?<!\d )(?:(astel|astear|asteaz|osteg|ostir|larunb|og|lr|ig)\.(?= ?\d\d?(?![\d.:/-]))"
                rf"|(astel|astear|asteaz|osteg|ostir|larunb)\.(?=\s?[,;)]|\s[{LOW}])"
                rf"|({names})\.(?=,? (?:{'|'.join(MONTHS)})a?(?:k|ren) \d))"
            ),
            lambda m: DAYS[(m[1] or m[2] or m[3]).lower()],
        )
        yield r"(?<!\w)([Tt])el(?=:? ?\+?\d{3})", lambda m: f"{m[1]}elefonoa"
        # "Nagusia k. 25" is a street.
        yield rf"(?<=[{LOW}] )k\.(?= \d)", lambda _: "kalea"
        yield (
            (
                rf"(?<!\w)([Aa]stelehen|[Aa]stearte|[Aa]steazken|[Oo]stegun|[Oo]stiral|[Ll]arunbat|[Ii]gande)a?{DASH}"
                r"(astearte|asteazken|ostegun|ostiral|larunbat|igande)a?(?!\w)(?=:? ?\d)"
            ),
            lambda m: f"{join(m[1], 'tik')} {join(m[2], 'ra')}",
        )
        yield r"(?<![\w/])§ ?(\d+)(?!\w)", lambda m: f"{ordinal(int(m[1]))} paragrafoa"

    def _page(self, m: re.Match[str]) -> Said:
        """Say "25. or." and "or. 5" as "orrialdea", and "56-73 or." and "or. 12-15" as "orrialdeak"."""
        many = re.match(r" ?\d+ ?[-–] ?\d", after(m)) or re.search(r"\d ?[-–] ?\d+\.? $", before(m))
        many = many or (re.search(r"\d $", before(m)) and not re.search(r"(?<!\d)1 $", before(m)))
        return self._stop_tail(m, "orrialdeak" if many else "orrialdea")

    def _short(self, m: re.Match[str]) -> Said:
        short = m[1].lower()
        opener = short in DATA["openers"]
        # "Dr." and "Jn." open a name, "min" and "inf" may be other things.
        if m[1].isupper() and len(m[1]) > 1 and short not in ("ik", "adib", "tel", "etab"):
            return None
        said = same_size(m[1], DATA["openers" if opener else "closers"][short])
        if short == "pl" and re.match(r" ?\d", after(m)):
            return said + " "
        if opener and after(m).strip():
            return said + " " * after(m)[:1].isalnum()
        return self._stop_tail(m, said)

    def _stop_tail(self, m: re.Match[str], said: str) -> Said:
        """A short form whose ending may follow its stop: "zk.an", "orr.-ko"."""
        if ending := re.compile(rf"-?({ENDING})(?!\w)").match(m.string, m.end()):
            return join(said, ending[1]), ending.end()
        return self._stop(m, said) if m[0][-1] == "." else said

    def _stop(self, m: re.Match[str], said: str) -> str:
        """The full stop of a short form stays only where a sentence ends."""
        rest = after(m)
        if m[0][-1] == "." and re.match(rf"\s*$|\s+[«\"“¿¡]?[{HIGH}]", rest) and not re.match(r"\s+[IVX]+\.", rest):
            return f"{said}."
        if rest[:1] == ".":
            return f"{said}."
        return said + " " * rest[:1].isalnum()

    def _dates(self) -> Iterable[Step]:
        right = r"(?![\d/]|[.,:]\d|[-·]\d(?!\d*[/.]))"
        yield (
            (
                rf"(?<![\w/])(?<!\d[.,:])(?P<year>{YEAR})(?P<sign>[-/.·]) ?(?P<month>{MONTH_NUMBER})(?P=sign) ?"
                rf"(?P<day>{DAY}){right}"
            ),
            self._day,
        )
        yield (
            rf"(?<![\w.,/:-])(?P<day>{DAY})(?P<sign>[./-])(?P<month>{MONTH_NUMBER})(?P=sign)(?P<year>(?:19|20)?\d\d){right}",
            self._day,
        )
        yield (
            r"(?<![\w.,/:-])(?P<month>\d\d?)[-/](?P<day>\d\d?)(?P<year>)(?=-?(?:e?an|ean|e?ko|e?tik|e?ra|ra|rako|ko|tik|a|n)(?!\w))",
            self._short_day,
        )
        # "27.12an" and "31.12: itxita" cannot be hours.
        yield (
            rf"{LOOSE}(2[5-9]|3[01])\.(0[1-9]|1[0-2])(?=e?an(?!\w)|: )",
            lambda m: ended(m, day_of("", int(m[2]), m[1])),
        )
        yield (
            rf"(?<![\w.,/:-])0([1-9])(?= (?i:{'|'.join(MONTHS)})(?i:ak?)?(?!\w))",
            lambda m: cardinal(int(m[1])),
        )
        # "21/22 ikasturtea".
        yield (
            rf"{LOOSE}(\d\d)/(\d\d)(?= (?:ikastur|denboraldi))",
            lambda m: pairs(cardinal(int(m[1])), cardinal(int(m[2]))) if int(m[2]) == (int(m[1]) + 1) % 100 else None,
        )
        names = longest_first(SHORT_MONTHS)
        yield (
            rf"(?i)(?<![\w.])({names})(?:\. ?| )({DAY})(?![\d:]|[.,:/-]\d)",
            self._short_month,
        )
        yield (
            rf"(?<![\w.,/:-])({DAY})[- ]((?i:{names}))(\.|(?!\w))",
            lambda m: (
                f"{MONTHS[SHORT_MONTHS[m[2].lower()] - 1]}ak {cardinal(int(m[1]))}"
                if m[2][0].isupper() or m[3]
                else None
            ),
        )
        yield (
            rf"{LOOSE}({YEAR})[/–-](\d\d|{YEAR})(?![\d/]|[.,:-]\d)(\.(?= [{LOW}]))?",
            self._years,
        )
        yield rf"{LOOSE}({YEAR}){DASH}({YEAR})(?![\d/]|[.,:-]\d)(\.(?= [{LOW}]))?", self._years

    def _day(self, m: re.Match[str]) -> Said:
        year = m["year"]
        if len(year) == 2:
            if m["sign"] == "." and not re.search(r"\.\d\d$", m[0]):
                return None
            year = f"20{year}" if int(year) < 50 else f"19{year}"
        said = day_of(year, int(m["month"]), m["day"])
        ending, end = tail(m.string, m.end())
        plain = not ending and re.match(" egun", after(m))
        return said if plain else (join(said, ending or "a"), end)

    def _days(self, m: re.Match[str]) -> Said:
        year, month, first, last = int(m[1]), int(m[3]), int(m[4]), int(m[5])
        if first >= last:
            return None
        if language_of(m) == "es":
            name = FOREIGN["es_months"][month - 1]
            return f"del {spanish(first)} al {spanish(last)} de {name} de {spanish(year)}"
        return f"{join(day_of(m[1], month, m[4]), 'tik')} {join(cardinal(last), 'ra')}"

    def _short_day(self, m: re.Match[str]) -> Said:
        """Say "12/25ean" as a day. The month comes first in Basque, unless it cannot be one."""
        month, number = int(m["month"]), int(m["day"])
        if month > 12:
            month, number = number, month
        ending, end = tail(m.string, m.end())
        if not (0 < month < 13 and 0 < number < 32) or "-" in m[0]:
            return None
        dated = ending in ("tik", "ra", "ko", "rako") and "0" in (m["month"][0], m["day"][0])
        if ending not in ("an", "ean", "n") and not dated and not re.search(r"(?i)(?:egun|data)\w*:? $", before(m)):
            return None
        return join(day_of("", month, str(number)), ending), end

    def _short_month(self, m: re.Match[str]) -> Said:
        name = same_size(m[1], MONTHS[SHORT_MONTHS[m[1].lower()] - 1])
        ending, end = tail(m.string, m.end())
        return f"{name}{'aren' if ending else 'ak'} {join(cardinal(int(m[2])), ending)}", end

    def _years(self, m: re.Match[str]) -> Said:
        first, last = int(m[1]), int(m[2])
        full = last if last > 99 else first // 100 * 100 + last
        if first >= full or (last < 13 and full != first + 1):
            return None
        head, said = cardinal(first), cardinal(last)
        if m[3]:
            return pairs(head, ordinal(last))
        ending, end = tail(m.string, m.end())
        if ending:
            return pairs(head, join(said, ending)), end
        if m.string[end : end + 1].isalpha():
            return None
        if BETWEEN.match(after(m)):
            return f"{head} eta {said}"
        if full == first + 1 or not re.match(r"\s*(?:[),;:.\n]|$)", after(m)):
            return pairs(head, said)
        return f"{join(head, 'tik')} {join(cardinal(full), 'ra')}"

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        yield (
            rf"{LOOSE}(\d{{1,3}})[,:.] ?(\d{{1,3}})(?:[-–](\d{{1,3}}))?(?![\w:]|[.,-]\d)",
            lambda m: (
                f"{cardinal(int(m[1]))}, {'-'.join(cardinal(int(part)) for part in m.groups()[1:] if part)}"
                if VERSE.search(before(m))
                else None
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\d:]|[.,]\d)",
            self._long_time,
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}):([0-5]\d[.,]\d{{1,3}})(?![\w:])",
            lambda m: f"{counted(cardinal(int(m[1])), 'minutu')} eta {say(re.sub('^0', '', m[2]))} segundo",
        )
        yield (
            rf"{LOOSE}{hour}[:.]{minute}{DASH}{hour}[:.]{minute}(?!\d|[:%/]|[.,]\d)(?: ?h(?!\w))?",
            self._hours,
        )
        yield rf"{LOOSE}{hour}{DASH}{hour}(?: ?h)(?!\w)", self._hours_just
        # The scale of a map.
        yield (
            rf"{LOOSE}1:(\d{{1,6}})(?!\w|[.,:]\d)",
            lambda m: (
                f"bat {cardinal(int(m[1]))}"
                if re.search(r"(?i)(?<!\w)eskalan? $", before(m)) or re.match(" eskala", after(m))
                else None
            ),
        )
        # "10 km 49:50ean".
        yield (
            rf"{CHAINED}(2[5-9]|[3-5]\d):([0-5]\d)(?!\d|[.,:]\d)",
            lambda m: (
                (f"{counted(cardinal(int(m[1])), 'minutu')} eta {counted(low(int(m[2])), 'segundo', end[0])}", end[1])
                if re.search(r"\d ?(?:km|kilometro)(?:ak|a)? $", before(m)) and (end := tail(m.string, m.end()))
                else None
            ),
        )
        yield (
            rf"{CHAINED}(\d\d?):([0-5]\d)(e?ko)?(?= (?:denbora(?!ldi)|marka(?!gailu)))",
            lambda m: (
                f"{counted(cardinal(int(m[1])), 'minutu')} eta {counted(low(int(m[2])), 'segundo', 'ko')}"
                if int(m[1]) > (2 if m[3] else 24)
                else None
            ),
        )
        yield rf"{CHAINED}{hour}([:.]){minute}(?!\d|[:/]\d|[.,]\d|%)(?:\s?(?:h|ord)(?!\w)\.?(?! ?\w*tik))?", self._time
        yield rf"{LOOSE}{hour} ?h ?{minute}( ?min)?(?!\w)(?! ?min)", self._hours_and_minutes
        # Bare hours: "goizeko 1etan", "arratsaldeko 2ak".
        yield (
            rf"(?i)(?<=eko )({hour})-?(etan|etatik|etara|etarako|ak)(?!\w)",
            lambda m: clock(int(m[1]), 0, m[3].lower()) if TIME_AHEAD.search(before(m)) else None,
        )
        yield (
            rf"{CHAINED}(\d{{1,3}})(?: : |:)(\d{{1,3}})(?!\d|[:]|[.,]\d)(?!\s?=)",
            lambda m: ended(m, f"{cardinal(int(m[1]))} eta {pair(m[2])}"),
        )
        yield rf"{CHAINED}(\d{{1,6}}):(\d{{1,6}})(?!\d|[:]|[.,]\d)", lambda m: ended(m, f"{pair(m[1])}, {pair(m[2])}")

    def _long_time(self, m: re.Match[str]) -> Said:
        ending, end = tail(m.string, m.end())
        hours = f"{counted(cardinal(int(m[1])), 'ordu')}, " if int(m[1]) else ""
        if re.match(" denbora", after(m)):
            ending = "ko"
        return (
            f"{hours}{counted(low(int(m[2])), 'minutu')} eta {counted(low(int(m[3])), 'segundo', ending)}",
            end,
        )

    def _time(self, m: re.Match[str]) -> Said:
        ending, end = tail(m.string, m.end())
        rest = after(m)
        hours, minutes = int(m[1]), int(m[3])
        if m[2] == ".":
            unit = re.match(rf" ?(?:{UNIT}|{MONEYS}|%|(?:{BIGS})(?!\w))", rest)
            sure = (
                re.match("e?ta(?:n|tik|ra|ko)|(?:ak|e?an)$", ending)
                or re.search(r"(?:h|ord)\.?$", m[0])
                or re.match(" (?:aldera|arte)(?!\\w)", rest)
            )
            likely = TIME_AHEAD.search(before(m)) and (not ending or m[3][1] in "05") and len(m[3]) == 2
            if unit or not (sure or likely) or (hours == 0 and not sure):
                return None
        elif re.match(" denbora| marka", rest) and hours > 2:
            return f"{counted(cardinal(hours), 'minutu')} eta {counted(low(minutes), 'segundo', 'ko')}", end
        elif not ending and minutes and (SCORE_NEAR.search(before(m)) and hours < 13 and minutes < 13):
            return None
        return clock(hours, minutes, ending), end

    def _hours_and_minutes(self, m: re.Match[str]) -> Said:
        """Say "2h30" as how long something takes and "17h30" as a time."""
        hours, minutes = int(m[1]), int(m[2])
        if hours > 7 and not m[3]:
            return clock(hours, minutes, "")
        return f"{counted(cardinal(hours), 'ordu')} eta " + (
            "erdi" if minutes == 30 else counted(low(minutes), "minutu")
        )

    def _hours(self, m: re.Match[str]) -> Said:
        """Say opening hours: "8:00-16:30" is "zortzietatik hamasei eta erdietara"."""
        if ":" not in m[0] and not (TIME_AHEAD.search(before(m)) and m[2][1] in "05" and m[4][1] in "05"):
            return None
        ending, end = tail(m.string, m.end())
        if ending and "ra" not in ending and "n" not in ending:
            return f"{clock(int(m[1]), int(m[2]), '')} - {clock(int(m[3]), int(m[4]), ending)}", end
        return f"{self._edge(m[1], m[2], 'tik')} {self._edge(m[3], m[4], 'ra')}", end

    def _edge(self, hours: str, minutes: str, case: str) -> str:
        return clock(int(hours), int(minutes), f"eta{case}" if int(minutes) in (0, 30) else case)

    def _hours_just(self, m: re.Match[str]) -> Said:
        if int(m[1]) >= int(m[2]) or int(m[2]) < 12:
            return None
        return f"{self._edge(m[1], '0', 'tik')} {self._edge(m[2], '0', 'ra')}"

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"{LOOSE}{N}(?:(?:\s?[-−–+*×xX÷/]\s?|:| : ){N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: self._sum(m[0]),
        )
        yield rf"{LOOSE}{N}(?: ?\+ ?{N})+{END}", lambda m: self._sum(m[0])
        size = rf"({N})(?: ?({UNIT}))?"
        yield rf"{LOOSE}{size} ?[xX×*] ?{size}(?: ?[xX×*] ?{size})?(?!\d)", self._sizes
        yield rf"{LOOSE}(\d+) ?[x×](?!\w)", lambda m: "behin" if m[1] == "1" else f"{say(m[1])} aldiz"
        yield r"(?<!\w)[x×](\d{1,2})(?!\w)", lambda m: f"{say(m[1])} aldiz"
        yield r"(?<=[\w)€$%]) ?= ?(?=[\w(€$-])", lambda _: " berdin "
        yield r"(?<=[\w)€%] )\+(?= [^\W\d_])", lambda _: "gehi"
        # "x³ + 2x² − x − 2 = 0".
        yield (
            r"(?<![\w²³])(\d*)([abcnxyz])([²³])(?![\w²³])",
            lambda m: (f"{cardinal(int(m[1]))} " if m[1] else "") + f"{m[2]} ber {'bi' if m[3] == '²' else 'hiru'}",
        )
        yield (
            r"(?<=[\w²³)] )[+−](?= \d*[abcnxyz]?[²³]?(?: [+−=]|[.,)]?(?:\s|$)))",
            lambda m: (
                SUMS[m[0]] if re.search(r"(?<!\w)\d*[abcnxyz](?:[²³]| [+−=])", f"{before(m)} {after(m)}") else None
            ),
        )
        yield r"(?<=[\d€%])\+(?=[^\W\d_]{2})", lambda _: " gehi "

    def _sizes(self, m: re.Match[str]) -> Said:
        said = " bider ".join(say(part) for part in m.group(1, 3, 5) if part)
        units = [part for part in m.group(2, 4, 6) if part]
        if not units:
            return ended(m, said)
        if len({UNITS[unit] for unit in units}) > 1 or m[0][-1].isdigit():
            return None
        return ended(m, f"{said} {UNITS[units[0]]}")

    def _sum(self, written: str) -> str:
        return " ".join(SUMS.get(part) or say(part) for part in re.findall(rf"{N}|[^\s\d]", written))

    def _romans(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.])({ROMAN}+)\.?({DASH}| eta |, )({ROMAN}+)\.(?= ?[^\W\d_])",
            lambda m: (
                f"{ordinal(first)}{m[2] if m[2] in (' eta ', ', ') else '-'}{ordinal(last)}"
                if (first := from_roman(m[1])) and (last := from_roman(m[3]))
                else None
            ),
        )
        yield (
            rf"(?<![\w'’&/])({ROMAN}+)(\.?)(?:(?![\w'’&/])|(?<=\.)(?={ENDING}(?!\w)|[{HIGH}][{LOW}]{{3}}))",
            self._roman,
        )

    def _roman(self, m: re.Match[str]) -> Said:
        """Say "XX. mendean" as "hogeigarren mendean", "Felipe VI.a" as "seigarrena" and "II" alone as "bi"."""
        written, stop, rest, ahead = m[1], m[2], after(m), before(m)
        number = from_roman(written)
        if not number:
            return None
        large = bool(set(written) & set("LCDM"))
        name = re.search(r"([^\W\d_]+) $", ahead)
        king = bool(name and name[1] in KINGS)
        ending, end = tail(m.string, m.end())
        if re.match(" (?i:mende)", rest):
            return ordinal(number)
        if large or written == "XXX":
            return None
        if ending and end - m.end() - len(ending) < 2 and m.string[m.end() : m.end() + 1] != " ":
            return (
                (join(ordinal(number) if king else self._first(number), ending), end)
                if stop or king
                else (join(cardinal(number), ending), end)
            )
        noun = re.match(rf" ?([{LOW}{HIGH}]+)", rest)
        if stop and noun:
            # "I. Urkullu" and "V. L. Perez" have the first letters of names.
            initial = len(written) == 1 and noun[1][0].isupper() and not noun[1].startswith(EVENTS)
            if initial or re.match(rf" ?[{HIGH}]\.", rest):
                return None
            return ordinal(number) + " " * rest[:1].isalpha()
        if king:
            return f"{ordinal(number)}a{stop}"
        if len(written) == 1 or re.match(r"-[A-Za-z]|\.\d", rest):
            return None
        return cardinal(number) + stop

    def _first(self, number: int) -> str:
        """An ordinal that can take an ending: "lehenengo"."""
        return "lehenengo" if number == 1 else ordinal(number)

    def _amounts(self) -> Iterable[Step]:
        """Numbers with money, thousands, units, percent and degrees."""
        minus = r"(?:(?<![^\s(«\"„.…:])([-−–+±~≈<>≤≥]\s?))?"
        zero = r"(?:,\s?[-–]+)?"
        more = rf"(?:({N})\s?[-–—]\s?)?({N})"
        yield (
            rf"{minus}(?<![\w.,/:])([€$£]|(?:EUR|USD|GBP|CHF) ) ?({N})(?:[-–]({N}))?(?: ?({BIGS})(?!\w))?",
            lambda m: self._amount(m, m[1], m[3] if m[4] else None, m[4] or m[3], m[5], MONEY[m[2].strip()]),
        )
        yield (
            rf"{minus}{LOOSE}{more}{zero} ?(?:({BIGS}) ?)?({MONEYS})(?P<per>{PER_UNIT})?",
            lambda m: self._amount(m, m[1], m[2], m[3], m[4], MONEY[m[5]]),
        )
        yield (
            rf"{minus}(?<![\d.,]){more} ?(%|‰)(?! ?\d)",
            lambda m: self._percent(m, m[1], m[2], m[3], m[4]),
        )
        yield (
            rf"{minus}(%|‰) ?([-−](?=\d))?{more}(?![.,]?\d)",
            lambda m: self._percent(m, m[3] or m[1], m[4], m[5], m[2]),
        )
        yield (
            (
                rf"{minus}{LOOSE}{more}(\+)?(?: ?[°º˚] ?-?([CF])(?!\w)| ?([°º˚])(?!\w)"
                rf"| ?(km ?/ ?h|Km/h|kmh|KM/H|m/s)(?!\w)|[ -]?({UNIT}|{GLUED})(?P<per>{PER_UNIT})?)"
            ),
            self._measured,
        )
        yield (
            rf"{LOOSE}{more} ?[lL] ?/ ?100 ?km(?!\w)",
            lambda m: self._amount(m, None, m[1], m[2], None, "litro", "ehun kilometroko"),
        )
        yield (
            rf"{LOOSE}({N}) ?(?:bira|r|U)/min(?!\w)",
            lambda m: self._amount(m, None, None, m[1], None, "bira", "minutuko"),
        )
        yield rf"{LOOSE}(\d+)e(?!\w)", lambda m: counted(cardinal(int(m[1])), "euro")
        yield r"(?<!\w)(?<!\d )[Mm]in\.(?= ?-?\d)", lambda m: same_size(m[0], "gutxienez")
        yield rf"{LOOSE}1 (milioi|bilioi)", lambda m: ended(m, f"{m[1]} bat")
        # The size of a file: "jaitsi (943,2k)".
        yield (
            rf"{LOOSE}(\d+[.,]\d+) ?k(?!\w)",
            lambda m: f"{say(m[1])} kilobyte" if re.search("(?i)pdf|dokumentu|jaitsi", before(m)) else None,
        )
        yield (
            rf"{LOOSE}{more}(k|K|M)(?!\w)",
            lambda m: (
                None
                if DEVICE.search(before(m) + m[2])
                or (m[3] == "K" and re.fullmatch("[2-8]", m[2]))
                # "2016k" and "3k" have an ending: after a consonant it would be "ek".
                or (
                    m[3] == "k"
                    and not value(m[2])[1]
                    and cardinal(value(m[2])[0])[-1] in "aeiou"
                    and int(value(m[2])[0]) not in (20, 40)
                )
                else self._amount(m, None, m[1], m[2], m[3], "")
            ),
        )
        # One of something: "1 urteko" is "urte bateko".
        yield (
            rf"(?<![\w.,/:-])(?<![{HIGH}\d] )1 ({NOUNS})({ENDING})?(?!\w)",
            lambda m: None if MONTH_AHEAD.search(before(m)) else f"{m[1]} {join('bat', m[2] or '')}",
        )

    def _percent(self, m: re.Match[str], sign: str | None, first: str | None, last: str, mark: str) -> Said:
        said = say(last)
        if first:
            said = pairs(say(first), said)
        ending, end = tail(m.string, m.end())
        if sign and sign[0] in "-–" and re.match(r"\s?[-–](?!\s?\d)", m.string[end : end + 3]):
            # A pair of dashes: "gehiago -%24,1-".
            return f"{sign}{'ehuneko' if mark == '%' else 'milako'} {join(said, ending)}", end
        return self._signed(m, sign, f"{'ehuneko' if mark == '%' else 'milako'} {join(said, ending)}"), end

    def _measured(self, m: re.Match[str]) -> Said:
        sign, first, written, plus, scale, _, speed, unit = m.groups()[:8]
        ahead, rest = before(m), after(m)
        if speed:
            name = "metro" if speed == "m/s" else "kilometro"
            per = "segundoko" if speed == "m/s" else "orduko"
            return self._amount(m, sign, first, written, None, name, per)
        if unit:
            glued = m.string[m.end(3) : m.start(8)]
            if glued == "-" or (len(unit) == 1 and (DEVICE.search(ahead + written) or ADDRESS.search(ahead))):
                return None
            if len(unit) == 1 and (re.match(r"['’]|\.\w|-?\d", rest) or (unit in "VWL" and rest[:1] == "-")):
                return None
            if unit in ("ord.", "min.", "seg."):
                said, end = self._amount(m, sign, first, written, None, UNITS[unit])
                return said + "." * bool(re.match(rf"\s*$|\s+[{HIGH}]", rest)), end
        name = UNITS.get(unit or "") or {"C": "Celsius gradu", "F": "Fahrenheit gradu"}.get(scale or "", "gradu")
        said, end = self._amount(m, sign, first, written, None, name)
        return (f"{said} baino gehiago" if plus else said), end

    def _amount(
        self,
        m: re.Match[str],
        sign: str | None,
        first: str | None,
        last: str,
        big: str | None,
        name: str,
        per: str = "",
    ) -> tuple[str, int]:
        """The words of a number with its thousands and its unit: "5 M€-ko" is "bost milioi euroko"."""
        ending, end = tail(m.string, m.end())
        whole, decimals = value(last)
        cents = name in ("euro", "dolar", "libera") and len(decimals) == 2 and int(decimals) and not big and not first
        if big:
            size = 1000 if big in ("mila", "k", "K") else 10**6
            said = cardinal(whole * size) if not decimals else f"{say(last)} {'mila' if size == 1000 else 'milioi'}"
        else:
            said = cardinal(whole) if cents else say(last)
        if first:
            between = BETWEEN.match(after(m))
            said = f"{say(first)} eta {said}" if between else pairs(say(first), said)
        if cents:
            head = f"{counted(said, name)} eta " if whole else ""
            said = head + counted(cardinal(int(decimals)), "zentimo", ending)
        else:
            said = counted(said, name, ending) if name else join(said, ending)
        if written := m.groupdict().get("per"):
            times, unit = re.fullmatch(r" ?/ ?(\d*) ?(.+)", written).groups()
            per = (f"{cardinal(int(times))} " if times else "") + PER[unit]
        return self._signed(m, sign, f"{per} {said}" if per else said), end

    def _signed(self, m: re.Match[str], sign: str | None, said: str) -> str:
        """The words with a minus only where one is meant: a dash in front of a number is mostly a dash."""
        if not sign:
            return said
        mark, gap = sign[0], sign[1:]
        if mark in "-−–":
            glued = not gap and not re.search(r"[\d%.]\s*$", before(m))
            meant = (
                mark == "−"
                or re.search("gradu|ehuneko| koma |euro", said)
                or COLD.search(before(m)[-40:])
                or COLD.search(after(m))
                or re.match(r" eta [-−+]?\d+ (?:arte|bitarte)", after(m))
            )
            return f"minus {said}" if glued and (meant or re.search(r"(?:\(|, )$", before(m))) else sign + said
        if mark in "<>":
            return f"{said} baino {'gutxiago' if mark == '<' else 'gehiago'}"
        words = {"+": "plus", "±": "gehi edo ken", "~": "gutxi gorabehera", "≈": "gutxi gorabehera"}
        return f"{(words | {'≤': 'gehienez', '≥': 'gutxienez'})[mark]} {said}"

    def _ordinals(self) -> Iterable[Step]:
        yield rf"{LOOSE}(\d{{1,3}})\. ?go(?!\w)|{LOOSE}(1)go(?!\w)", lambda m: self._first(int(m[1] or m[2]))
        yield (
            rf"{LOOSE}(\d{{1,4}})\.? ?garren(go)?({ENDING})?(?!\w)",
            lambda m: join(self._first(int(m[1])) if m[1] == "1" else ordinal(int(m[1])), m[3] or ""),
        )
        # "10.a", "2.ean", "3.ek" and the years "1936.ean".
        yield (
            rf"{LOOSE}(\d{{1,4}})\.-?({ENDING})(?!\w)",
            lambda m: join(cardinal(int(m[1])) if int(m[1]) > 999 else self._first(int(m[1])), m[2]),
        )
        yield rf"{LOOSE}(\d{{1,2}})[.º](?=[A-H](?!\w))", lambda m: f"{ordinal(int(m[1]))} "
        yield rf"{CHAINED}(\d{{1,3}})\.(?=[{LOW}]{{3}})", lambda m: f"{ordinal(int(m[1]))} "
        yield (
            rf"{CHAINED}(\d{{1,4}})(\.?)({DASH})(\d{{1,4}})\.(?= [^\W\d_])",
            lambda m: (
                None
                if m[1][0] == "0" or m[4][0] == "0"
                else f"{ordinal(int(m[1]))} eta {ordinal(int(m[4]))}"
                if BETWEEN.match(after(m))
                else pairs(ordinal(int(m[1])), ordinal(int(m[4])))
                if after(m)[1:2].islower()
                else None
            ),
        )
        yield rf"{CHAINED}(\d{{1,4}})\.(?![\w.]| 000|[-–]\w)", self._stopped
        yield rf"{CHAINED}(\d{{1,3}})\.?[ºª](?!\w)", lambda m: self._first(int(m[1]))

    def _stopped(self, m: re.Match[str]) -> Said:
        """Say a number with a full stop, which makes an ordinal of it or ends the sentence."""
        ahead, rest = before(m), after(m)
        number = int(m[1])
        if m[1][0] == "0":
            return None
        plain = f"{cardinal(number)}."
        # "1, 2. eta 3. mailak", "7., 8. eta 9. bertsioa".
        if re.match(r",? (?:(?:eta|edo) )?\d{1,3}\. [^\W\d_]|(?:, \d{1,3}\.)+", rest):
            return ordinal(number)
        if re.match(" urte|(?: (?:eta|edo) \\d{4}\\.)? (?:urte|hamarkada)", rest):
            return ordinal(number)
        if number > 999:
            return cardinal(number) if re.match(rf" [{LOW}]", rest) else plain
        # A noun with an ending of a month, "Uztailak 12.", ends a sentence, and so does a house.
        if MONTH_CHAIN.search(ahead):
            return cardinal(number) if re.match(rf" [{LOW}]", rest) else plain
        if re.match(rf" [{LOW}]", rest) or re.match(rf" ?[{HIGH}](?![\w.])", rest):
            return ordinal(number)
        noun = re.match(rf" [«\"“]?([{HIGH}][\w-]*)", rest)
        if not noun:
            return plain
        starts = re.search(r"(?:^|\n|[|•*-] ?)$", ahead)
        named = noun[1].title().startswith(HEADS if starts else EVENTS) or noun[1] in ("DBH", "LH", "HH", "BATX", "HE")
        named = named or bool(re.match(r" (?i:mundu gerra)", rest))
        # "Explorer 11." has a name ahead, "Durangoko 55." an event after it.
        name = re.search(r"(?<!\w)[A-Z]\w*(?<!ko)(?<!go)(?<!en)[”\"»)]? $", ahead)
        if name and not named:
            return plain
        likely = number < 200 and re.search(r"[^\W\d_][”\"»)]? $", ahead) and not ADDRESS.search(ahead)
        return ordinal(number) if named or (likely and not starts) else plain

    def _numbers(self) -> Iterable[Step]:
        yield (
            rf"{LOOSE}(0\d|1[0-2])/([0-3]\d)(?![\w/-]|[.,]\d)",
            lambda m: (
                join(day_of("", int(m[1]), m[2]), "" if re.match(" egun", after(m)) else "a")
                if "0" in (m[1][0], m[2][0]) and int(m[1]) and 0 < int(m[2]) < 32 and "raungi" not in before(m)
                else None
            ),
        )
        yield (
            rf"{LOOSE}1/(2|4|8|16) final(?:ak|a|et|e|)(?={ENDING}(?!\w)|(?!\w))",
            lambda m: ended(
                m,
                {"2": "finalerdi", "4": "final-laurden", "8": "final-zortziren", "16": "final-hamaseiren"}[m[1]],
                m.start() + len(m[1]) + 8,
            ),
        )
        yield rf"{CHAINED}(\d{{1,6}})/(\d{{1,5}})(?![\d_/]|[.,]\d)", self._slash
        yield (
            r"(\d*) ?([½¼¾⅓⅔])",
            lambda m: self._with_unit(
                m, (f"{cardinal(int(m[1]))} eta " if m[1] else "") + share(*FRACTION_SIGNS[m[2]])
            ),
        )
        # A heading: "2.1. Helburuak".
        yield (
            rf"(?<![^\n])(\d{{1,2}})\.(\d{{1,2}})(\.?)(?= [{HIGH}])",
            lambda m: f"{cardinal(int(m[1]))} puntu {cardinal(int(m[2]))}{m[3]}",
        )
        # Laws of the Union: "92/43/EEE".
        yield (
            rf"{CHAINED}(\d{{1,4}})/(\d{{1,4}})/(?=[{HIGH}]{{2}})",
            lambda m: f"{pair(m[1])} barra {pair(m[2])} barra ",
        )
        yield (
            r"(?<![\d.,/:])(?<!\w[\d.])\d{1,4}(?:\.\d{1,4}){2,}(?![\d]|[.,]\d)",
            lambda m: (
                None
                if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", m[0])
                else ended(m, " puntu ".join(pair(part) for part in m[0].split(".")))
            ),
        )
        yield (
            (
                rf"{CHAINED}(\d{{1,2}})\.(\d{{1,2}})(\.?)"
                r"(?= (?:atal|artikulu|irudi|taula|puntu|kapitulu|bertsio|industria|areto|gela(?!\w|k)|gelan))"
            ),
            lambda m: f"{cardinal(int(m[1]))} puntu {pair(m[2])}",
        )
        yield (
            rf"(?<=[^\W\d_] )(\d{{1,2}})\.(\d\d?)(?=(?:[\s,)]|$))(?! ?(?:{UNIT}|(?:{BIGS})(?!\w)))",
            lambda m: (
                f"{cardinal(int(m[1]))} puntu {pair(m[2])}"
                if re.search(r"(?<!\w)(?:[a-z]?[A-Z][A-Za-z]+|bertsioa|v\.) $", before(m))
                else None
            ),
        )
        yield (
            r"(?<=[^\W\d_])(\d{1,2})\.(\d{1,2})(?!\w|\.?\d)",
            lambda m: f" {cardinal(int(m[1]))} puntu {pair(m[2])}",
        )
        # "COVID-19", "A-1", "DBH4", "R155" and "CO2aren".
        yield r"(?<=[^\W\d_])[-–]?(\d+)(?!\d|[.,:/]\d|-\d)", self._named
        yield r"(?<=[^\W\d_])-?(\d+)", lambda m: f" {digits(m[1]) if len(m[1]) > 4 else pair(m[1])}"
        yield (
            rf"{CHAINED}({N})[-–]({N})(?![\d/]|[.,:]\d|-\d)",
            lambda m: (
                ended(m, pairs(say(m[1]), say(m[2]))) if value(m[1])[1] or value(m[2])[1] or "." in m[0] else None
            ),
        )
        yield rf"{CHAINED}(\d{{1,4}}){DASH}(\d{{1,4}})(?:{DASH}(\d{{1,4}}))?(?![\d/]|[.,:]\d|[-–]\d)", self._range
        yield (
            rf"(?:(?<![^\s(«\"„.…'’])([-−–+±~≈<>≤≥]\s?))?{CHAINED}({N})(\+)?(?!\d)",
            self._plain,
        )
        yield r"\d+", lambda m: ended(m, digits(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else cardinal(int(m[0])))

    def _named(self, m: re.Match[str]) -> Said:
        said, end = ended(m, groups(m[1]) if len(m[1]) > 5 else pair(m[1]))
        return f" {said}", end

    def _slash(self, m: re.Match[str]) -> Said:
        """What a slash means: "2/3" is a share, "10/2020" a law and "5/12" something else."""
        first, last = int(m[1]), int(m[2])
        apart = f"{pair(m[1])} barra {pair(m[2])}"
        odd = first >= last or str(last) not in FRACTIONS or m[1][0] == "0" or first > 9 or (first % 2 == last % 2 == 0)
        # "Lehen partea (1/2)" is one of two.
        if odd or ADDRESS.search(before(m)) or re.search(r"\($", before(m)):
            return ended(m, apart)
        if (last in (2, 4)) and (hour := re.compile(rf" ordu({ENDING})?(?!\w)").match(m.string, m.end())):
            part = {(1, 2): "ordu erdi", (1, 4): "ordu laurden"}.get((first, last), "hiru ordu laurden")
            return join(part, hour[1] or ""), hour.end()
        return self._with_unit(m, share(first, last))

    def _with_unit(self, m: re.Match[str], said: str) -> tuple[str, int]:
        if unit := re.compile(rf" ?({UNIT})").match(m.string, m.end()):
            name = UNITS[unit[1]]
            if said == "erdi":
                return ended(m, f"{name} erdi", unit.end())
            head, eta, part = said.rpartition(" eta ")
            if eta:
                ending, end = tail(m.string, unit.end())
                return f"{counted(head, name)} eta {join(part, ending)}", end
            return ended(m, f"{said} {name}", unit.end())
        return ended(m, said)

    def _range(self, m: re.Match[str]) -> Said:
        """Say "10-15 minutu" as "hamar-hamabost", and "2-1" of a match as "bi eta bat"."""
        numbers = [part for part in m.groups() if part]
        if re.search(r"\s", m[0]) and (len(m[1]) > 2 * len(m[2]) or int(m[1]) >= int(m[2])):
            return None
        if any(part[0] == "0" and len(part) > 1 for part in numbers):
            return ended(m, "-".join(pair(part) for part in numbers))
        said, end = ended(m, cardinal(int(numbers[-1])))
        first = cardinal(int(m[1]))
        if each := re.compile(r"-?na(ka)?(?!\w)").match(m.string, m.end()):
            return pairs(first, re.sub("t$", "", said) + each[0].lstrip("-")), each.end()
        if len(numbers) == 3:
            return ", ".join((first, cardinal(int(m[2])), said)), end
        # A set among others: "6-2, 3-6 eta 7-6".
        near = re.findall(r"(?<!\d)(\d\d?)-(\d\d?)(?!\d)", f"{before(m)[-9:]} {after(m)[:9]}")
        if any(int(a) > int(b) for a, b in near) and len(m[0]) < 6:
            return f"{first} eta {said}", end
        if end == m.end() and re.match(" neurri", after(m)):
            return f"{join(first, 'tik')} {join(said, 'ra')}"
        score = max(int(m[1]), int(m[2])) < 200 and (SCORE_NEAR.search(before(m)) or SCORE_NEAR.search(after(m)))
        if int(m[1]) >= int(m[2]) or score or (m.string[m.start() - 1 : m.start()] == "(" and m[1] in "012"):
            return f"{first} eta {said}", end
        if end == m.end() and BETWEEN.match(after(m)):
            return f"{first} eta {said}"
        return pairs(first, said), end

    def _plain(self, m: re.Match[str]) -> Said:
        sign, written, plus = m.groups()
        said, end = say(written), m.end()
        if re.fullmatch(r"\d\.0", written):
            return f"{said} puntu zero"
        # "30+ urte" and "<18 urte" are "hogeita hamar urte baino gehiago" and "hemezortzi urte baino gutxiago".
        if plus and written == "0":
            return "zero plus"
        if plus or (sign and sign[0] in "<>"):
            if noun := re.compile(rf" ({NOUNS})(?!\w)").match(m.string, end):
                said, end = f"{said} {noun[1]}", noun.end()
            return self._signed(m, ">" if plus else sign, said), end
        ending, end = tail(m.string, end)
        if ending and written[0] == "0" and written.isdigit():
            said = cardinal(int(written))
        # "5naka" and "2na" share things out.
        if each := re.compile(r"-?na(ka|n)?(?!\w)").match(m.string, m.end()):
            return re.sub("t$", "", said) + "na" + (each[1] or ""), each.end()
        return self._signed(m, sign, join(said, ending)), end

    def _words(self) -> Iterable[Step]:
        yield (
            (
                r"(?<=\d)[\"”″](?=-| (?:TV|LED|monitore|pantaila|telebista|gurpil|ordenagailu|tableta))"
                r"|(?<=\d )(?:pulg\.?)(?!\w)"
            ),
            lambda _: " hazbete",
        )
        yield (
            r"(?<=\d)['′’](?![\w'’′])",
            lambda m: None if re.search(r"(?<!\w)['‘’]\w", before(m)) else " minutu",
        )
        # Units and signs without a number: "zenbat km-ra".
        yield (
            rf"(?<![\w./-])(?<!\d )({longest_first(DATA['free_units'])})(?![\w/²³])",
            self._free_unit,
        )
        yield r"(?<![\w%])%(?!\w)", lambda _: "ehuneko"
        yield r"(?<!\w)([€£])(?:-?(?=(\w+)))?", lambda m: ended(m, MONEY[m[1]], m.start() + 1)

    def _free_unit(self, m: re.Match[str]) -> Said:
        whole, _, per = m[1].partition("/")
        name = UNITS.get(whole) or MONEY[whole]
        said, end = ended(m, name)
        return f"{PER[per]} {said}" if per else said, end
