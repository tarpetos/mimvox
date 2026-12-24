"""Filipino of Manila: Tagalog numbers count Tagalog nouns with a linker, clocks are Spanish, the rest is English."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, BIG, MONEY, MONTHS = DATA["units"], DATA["big"], DATA["money"], DATA["months"]
TITLES, SHORTS, CHAT, BOOKS = DATA["titles"], DATA["shorts"], DATA["chat"], DATA["books"]
STOPS, PER, ENGLISH, SPANISH = DATA["stops"], DATA["per"], DATA["english"], DATA["spanish"]
# Words that tell what a number near them is.
NEAR = {kind: set(words) for kind, words in DATA["near"].items()}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1,200,000", "126 000", "12", "7.5", and "200, 000" with a slip.
N = (
    r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:, 000)+(?!\d)|\d{1,3}(?:\.\d{3}){2,}(?![.\d])"
    r"|[1-9]\d{0,2}(?: \d{3})+(?![\w-]| \d)|\d+(?:\.\d+)?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DATE_END = r"(?![^\W_]|[.,:/]\d|-\d{1,2}(?!\d))"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:to|hanggang)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³])"
MONEYS = "(?:" + longest_first(MONEY) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
BIG_WORDS = "(?:" + longest_first(word for word in BIG if len(word) > 2) + r")(?![^\W_])"
SENT = r"\s(?:sentimos?|centavos?|cents?)(?!\w)"
PER_UNIT = rf"(?:\s?/\s?({longest_first(PER)})(?!\w))?"
THREE_LETTERS = [name for name in MONTHS if len(name) == 3 and name != "set"]
MONTH = (
    rf"(?:(?i:{longest_first(name for name in MONTHS if len(name) > 3)})"
    rf"|{longest_first(form for name in THREE_LETTERS for form in (name.capitalize(), name.upper()))}"
    r"|(?:jan|feb|aug|sep|oct|nov|dec|okt|nob)(?=\.? ?\d)|Set(?=\. ?\d))(?!\w)"
)
SHORT_MONTHS = longest_first(
    name.capitalize() for name in MONTHS if len(name) < 5 and name not in {"may", "mayo", "june", "july"}
)
DATED = re.compile(
    r"(?i)(?<!\w)(?:noong|nung|sa|on|ngayong|petsa|date|sched|bukas|deadline|due|until|till|by|hanggang|mula|last)"
    r"[: ]*$"
)
YEAR = r"(1[4-9]\d\d|20\d\d)(?![\w%]|[.,/-]\d)"
PART = r"(?:[AaPp]\.\s?[Mm]\.?|[AaPp][Mm]|[Nn][Nn]|[Mm][Nn])(?![^\W_])"
DAYTIME = r"(?:madaling[- ]araw|umaga|tanghali|hapon|gabi|hatinggabi|umagang|gabing|hapong)(?!\w)"
DAY_PART = re.compile(rf"(?i)\s?(?:(?:ng|nang|sa) {DAYTIME}|n\.[uhgt]\.)")
CLOCK_AHEAD = after_word("clock_ahead", r" (?:mga )?$")
FOREIGN = re.compile(
    r"(?!ñ)[a-z'’-]*(?:[cfjqvxz]|sh|th|ph|ck|([b-fh-np-tv-z])\1|[b-df-hj-mp-tv-z]e$|[^\Waeioun]s$|ns$|tion|ment|(?!ng)[^\Waeiou][^\Waeious]$)"
)
WORDS_AHEAD = r"(?:[^\w\n]|\s(?:ng|mo|ko|na|sa|po|ang|is|the|lang|to|at|o|or|namin|nyo|ninyo)\b){0,5}$"
CODE = after_word("code", WORDS_AHEAD)
DIAL = re.compile(
    r"(?i)(?<!\w)(?:tawag|tumawag|tawagan|itawag|tinawagan|dial|i-dial|call|hotline|hotlines|emergency|text|txt"
    r"|i-text)(?!\w)(?:[^\w\n]|\s(?:ng|sa|po|ang|the|lang|o|or|at|number|numero|numerong|hotline|\d{3,4})\b){0,8}$"
)
SEND = re.compile(r"(?i)(?<!\w)(?:i-text|text|txt|send|i-send|ipadala)(?!\w)[^.!?\n]{0,40} (?:to|sa) $")
SECRET = after_word("secret", r"(?!\w)(?! of)[^.!?\n\d₱$]{0,30}$")
ORDER = after_word("order", r"(?: (?:no\.?|number|#))? #?$")
FLIGHT = after_word("flight", r"(?!\w)")
SHIFT = after_word("shift", r"(?!\w)[^.!?\d]{0,20}$")
DOSE = re.compile(
    r"(?i)\d ?m?c?g\b|\b(?:gamot|inom|uminom|take)\b"
    r"|\| (?:\d ?x|every|kada|bawat|a day|daily|per|after|before|pag|ng gamot)|\|,? ?$"
)
LAND = after_word("land", r"(?!\w)")
HOLY = after_word("holy", r"(?!\w)")
CLOCKED = re.compile(rf"(?i) ?(?:[ap]\.?m|{DAYTIME}|(?:ng|nang|sa) {DAYTIME})")
# What stands near an hour without a word for it, and what may follow one.
HOUR_NEAR = re.compile(r"(?i)(?:\d ?[ap]\.?m(?!\w)|\d:\d\d|(?<!\w)alas?[- ]|(?<!\w)anong oras)")
HOUR_VERB = re.compile(f"{HOUR_NEAR.pattern}|{after_word('hour_verbs', r'(?!\w)').pattern.removeprefix('(?i)')}")
BARE_END = re.compile(
    r"\s*(?:$|[.,!?)\n](?!\d)| (?:na|pa|daw|raw|po|ha|pag|kasi|kase|sa|bukas|mamaya|kanina|tayo|ako|kami|sila|sya|siya"
    r"|ba|para|lang|tapos|dahil|pero|ang)(?=[\s.,!?]|$)(?! [a-z]*(?:tao|araw|taon|oras|buwan)))"
)
ROOM = after_word("rooms", r"[ #]*$")
PAIRS = after_word("pairs", r"(?: (?:no\.?|blg\.?|number|numero))? ?$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,50}$")
PRESSURE = re.compile(r"(?i)(?<!\w)(?:bp|presyon|blood pressure|high ?blood)(?!\w)[^.!?\n]{0,40}$")
ADDRESS = re.compile(r"(?i)(?<!\w)(?:no|number|blk|block|lot|bldg|building|unit|house|bahay|room)\.?[ –-]*$")
LABEL = after_word("labels", r"\.? (?:\d+(?:, \d+)*(?:,| at| o| hanggang) )?$")
ENGLISH_LABEL = after_word("english_labels", r"(?:[.#]? |[.#]|-)(?:(?i:number|n[o0]\.?) ?)?$|(?<!\w)n0\. ?$|# ?$")
LISTED = re.compile(r"(?:, ?\d{1,3})*,? (?:o|at) \d{1,3}(?: na)? ([^\W\d_]+)")
SPANISH_LABEL = after_word("spanish_labels", r"(?: na)? $")
ONE_LABEL = re.compile(r"(?i)(?<!\w)(?:linggo|araw|grupo|pangkat) $")
PLAIN_YEAR = after_word("plain_years", " $")
KING = after_word("kings", " $")
ROMAN_LABEL = after_word("roman_labels", " $")
MAY_IS_MONTH = re.compile(
    r"(?i)(?<!\w)(?:sa|noong|nung|ng|nang|this|on|since|simula|hanggang|mula|last|next|until|to|from|by|bago"
    r"|darating na|nitong|ngayong|petsang|\w+day,?) $"
)
WEEKDAY = longest_first(DATA["days"])
SURA = r"(?:(?<![\w.:])(1|2|3|I{1,3})\s?)?"
BOOK = "(?:" + longest_first({*BOOKS, *DATA["book_names"]}) + ")"
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})"
FRACTIONS = {
    (1, 2): "kalahati",
    (1, 4): "one-fourth",
    (3, 4): "three-fourths",
    (1, 3): "one-third",
    (2, 3): "two-thirds",
}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*", "times")
    | dict.fromkeys("÷/:", "divided by")
    | {"+": "plus", "=": "equals", ">": "is greater than", "<": "is less than"}
)
OWN_DAYS = {"Lun": "Lunes", "Mar": "Martes", "Miy": "Miyerkules", "Miyer": "Miyerkules", "Huw": "Huwebes"}
OWN_DAYS |= {"Biy": "Biyernes", "Sab": "Sabado", "Lin": "Linggo"}
# Provinces after a postcode and a town.
PROVINCES = (
    "Laguna|Cavite|Bulacan|Batangas|Rizal|Pampanga|Quezon|Cebu|Iloilo|Pangasinan|Tarlac|Metro Manila|Philippines"
)
SITES = r"com|org|net|ph|co|gov|edu|info|me|ly|tv|io"
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|mq4|zip"
ORDINAL_IRREGULAR = {1: "una", 2: "ikalawa", 3: "ikatlo"}


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def value(written: str) -> float:
    digits = re.sub("[, ]", "", written)
    return float(digits.replace(".", "") if digits.count(".") > 1 else digits)


def is_date(month: str, day: str) -> bool:
    return 1 <= int(month) <= 12 and 1 <= int(day) <= 31


# ---- English and Spanish numbers ----


def english(number: int, *, nth: bool = False) -> str:
    if number < 20:
        said = ENGLISH["ones"][number]
    elif number < 100:
        said = ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    else:
        name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
        said = f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if not nth:
        return said
    last = re.split("[ -]", said)[-1]
    return said.removesuffix(last) + (ENGLISH["ordinals"].get(last) or re.sub("y$", "ie", last) + "th")


def spell(digits: str) -> str:
    return " ".join(english(int(digit)) for digit in digits)


def number_of(written: str) -> str:
    """A number in English: "2.5" is "two point five", and "007" is said digit by digit."""
    digits = re.sub("[, ]", "", written)
    if digits.count(".") > 1:
        digits = digits.replace(".", "")
    whole, _, decimals = digits.partition(".")
    if len(whole) > 15 or (whole[0] == "0" and len(whole) > 1 and not decimals):
        return groups(whole)
    return english(int(whole)) + (f" point {spell(decimals)}" if decimals else "")


def pairs(digits: str) -> str:
    """Two and two digits, as years and laws are said: "2016", "9165". The year 2005 is "two thousand five"."""
    if len(digits) == 3:
        return f"{english(int(digits[0]))} {hundred_tail(digits[1:])}"
    if len(digits) != 4 or digits[0] == "0":
        return groups(digits)
    if digits[1:3] == "00":
        return english(int(digits))
    return f"{english(int(digits[:2]))} {hundred_tail(digits[2:])}"


def hundred_tail(two: str) -> str:
    return "hundred" if two == "00" else f"oh {english(int(two))}" if two[0] == "0" else english(int(two))


def groups(written: str) -> str:
    """Digits one by one, with a short stop between the groups of the writer or after every three or four."""
    parts: list[str] = []
    for part in re.findall(r"\d+", written):
        if len(part) == 11 and part[0] == "0":
            parts += [part[:4], part[4:7], part[7:]]
        elif len(part) == 10:
            parts += [part[:3], part[3:6], part[6:]]
        elif len(part) in {7, 8}:
            parts += [part[:-4], part[-4:]]
        elif len(part) > 5:
            cut = [part[at : at + 3] for at in range(0, len(part), 3)]
            parts += [*cut[:-2], cut[-2] + cut[-1]] if len(cut[-1]) == 1 else cut
        else:
            parts.append(part)
    return ", ".join(spell(part) for part in parts)


def spanish(number: int) -> str:
    """A Spanish number under a hundred, as Filipinos write it: "bente singko", "kuwarenta'y otso"."""
    if number < 20:
        return SPANISH["ones"][number]
    ten, one = SPANISH["tens"][number // 10 - 2], number % 10
    if not one:
        return ten
    return f"{ten} {SPANISH['ones'][one]}" if number < 30 else f"{ten}'y {SPANISH['ones'][one]}"


def linked(word: str) -> str:
    """A word with the linker to the noun: "limang", "daang", "apat na"."""
    if word[-1] in "aeiou":
        return f"{word}ng"
    return f"{word}g" if word[-1] == "n" else f"{word} na"


def plural(word: str, number: float) -> str:
    if number == 1 or not word or word in DATA["same"] or " per " in word:
        return word
    return DATA["plural"].get(word) or f"{word}s"


# ---- the language of the words around a number ----


def is_native(low: str) -> bool:
    """Whether a Tagalog noun is one of those that are counted most, with its linker or without."""
    return not NEAR["native"].isdisjoint({low, low.removesuffix("ng"), low.removesuffix("g")})


@lru_cache(maxsize=1024)
def is_foreign(word: str) -> bool:
    """Whether a word is English, so that its number is too: "27 kidnapping cases", but "27 bayan"."""
    low = word.lower().strip("'’-")
    if not low or is_native(low):
        return False
    # "Taga-Cebu".
    if re.match("(?:taga|mag|nag|pag|ka|i|na)-", low):
        return False
    return low in NEAR["foreign"] or low in NEAR["english"] or bool(FOREIGN.match(low))


def is_english(m: re.Match[str]) -> bool:
    """Whether the clause around a place is English."""
    ahead = re.split(r"[.!?|;“”]\s|[\n“”\"]", before(m))[-1]
    rest = re.split(r"[.!?|;“”]\s|[\n“”\"]", re.sub(r"^[.)] ", " ", m.string[m.end() : m.end() + 80]))[0]
    return has_english_words(ahead, rest)


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    words = [word.lower() for part in (ahead, rest) for word in re.findall(r"[^\W\d_]+", part)]
    own = sum(word in NEAR["tagalog"] for word in words)
    foreign = sum(word in NEAR["english"] for word in words)
    return foreign > own


class Rules(Steps):
    def __init__(self, language: rules.Language) -> None:
        super().__init__(language)
        # Unicode writes the stress, which ordinary spelling leaves out: "dalawá".
        self._ones = [
            "".join(sign for sign in unicodedata.normalize("NFD", self.count(n)) if not unicodedata.combining(sign))
            for n in range(11)
        ]

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._short_forms()
        yield from self._phones()
        yield from self._verses()
        yield from self._money_steps()
        yield from self._dates()
        yield from self._times()
        yield from self._ordinals()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "Blk. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            if out and out[-1].end == place.start:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        """Links, files and names with digits in them, and what is said the same in all texts."""
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|"
                rf"(?<![\w.-])[\w-]*[A-Za-z][\w-]*(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?!\w)"
            ),
            lambda m: m[0],
        )
        yield r"#(?=\w*[^\W\d_]{3})\w+|(?<!\w)\w+(?:&\w+=[\w%.-]*)+", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "twenty-four seven"
        # "2023-04-11 20:26:35" of computers, which often sticks to the words around it.
        yield (
            (
                r"(?:(?<!\d)|(?<=:\d\d))((?:19|20)\d\d)-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::[0-5]\d)?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: f"{self._date(m[2], m[3], m[1])}, {self._digital(m[4], m[5])}" if is_date(m[2], m[3]) else None,
        )
        yield (
            r"(?i)(?<!\w)(c[o0]v[i1l]d|corona|ncov)\s?[-–]?\s?([1l]9|\d\d)(?![\w%]|[.,/:]\d)",
            lambda m: (
                f"{re.sub('[1l](?=[dD])', 'I', m[1].replace('0', 'O' if m[1][0].isupper() else 'o'))}"
                f" {english(int(m[2].replace('l', '1')))}"
            ),
        )
        yield r"\s?<3+(?!\d)", lambda _: ""
        yield r"(?<![\w.])(\d+)\.x(?!\w)", lambda m: f"{english(int(m[1]))} point x"
        # "Tablet4.96" of web pages.
        yield r"(?<=[a-z]{3})\d+\.\d+(?!\w|\.\d)", lambda m: number_of(m[0])
        # Flights: "5J 562", "PR 102".
        yield (
            rf"(?<!\w)({longest_first(NEAR['airlines'])}) ?-?(\d{{3,4}})(?!\w|[.,:]\d)",
            lambda m: (
                f"{english(int(m[1][0])) + ' ' + m[1][1] if m[1][0].isdigit() else m[1]} {spell(m[2])}"
                if m[1] in {"5J", "Z2"} or FLIGHT.search(before(m)) or FLIGHT.search(after(m))
                else None
            ),
        )
        yield START + r"(\d\d)[kK](?=[ -](?:\w+ )?(?i:gold|ginto|saudi|real))", lambda m: f"{english(int(m[1]))} karat"
        yield (
            START + r"(\d)([- ])in\2(\d)(?!\w|[.,:/]\d)",
            lambda m: f"{m[2]}in{m[2]}".join(english(int(n)) for n in (m[1], m[3])),
        )
        yield START + r"(1080|1440|2160)(?=p(?!\w))", lambda m: pairs(m[1])
        yield START + r"(\d\d?)-(\d\d?)-(\d\d)" + END, lambda m: " ".join(english(int(n)) for n in m.groups())
        yield START + r"(\d\d?)-K(?!\w)", lambda m: f"{english(int(m[1]))} K"
        yield START + r"(?:[48]K|[23]D|[23]d)(?=-|(?!\w))", lambda m: f"{english(int(m[0][0]))} {m[0][1].upper()}"

    def _short_forms(self) -> Iterable[Step]:
        yield (
            rf"\s?\((?:{MONEYS}\s?)?(\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.00)?(?:\s?%)?\)",
            lambda m: "" if self._is_said_twice(m) else None,
        )
        yield (
            rf"(?<![\w.])({longest_first(SHORTS)})(?![\w/])",
            lambda m: SHORTS[m[1]] + ("." if m[1][-1] == "." and self._ends(m) else ""),
        )
        yield (
            rf"(?<![\w.@/&'’-])({longest_first(TITLES)})\.(?!(?<=G\.)\s?[A-Z]\.)\s?(?=[A-Z\"“(ÑÁ])",
            lambda m: f"{TITLES[m[1]]} ",
        )
        yield (
            rf"(?<![\w.@/&'’-])({longest_first(DATA['open_titles'])})(?= [A-Z][a-zñ])(?! [A-Z]\w*'s)",
            lambda m: TITLES[m[1]],
        )
        yield r"(?<![\w.])(R\.A|P\.D|G\.R|B\.P|E\.O)\. ?(?=\d)", lambda m: m[1].replace(".", "") + " "
        yield r"(?<![\w.])(S[Ee][Cc]\.|Lt\.?) ?(?=\d)", lambda m: "Lot " if m[1][0:2] == "Lt" else "Section "
        # A saint stands before the name, a street after it.
        yield (r"(?<![\w.@/&'’-])(St|ST)(?:\.|(?= )|(?=,))", self._saint_or_street)
        yield r"(?<!\w)(?:Rd|rd)\.? (?=\d+(?!\w))", lambda m: "Round " if m[0][0] == "R" else "round "
        yield (
            (
                r"(?<!\w)(?:N[oO]|no|NUM|Num|Nr)\.\s?(?=[A-Z]{0,3}[-/. ]?\d)|(?<!\w)(?:No|NO|[Nn]0\.) ?(?=\d)"
                r"|(?<![\w&])#\s?(?=\d)|№\s?"
            ),
            lambda m: "Number " if m[0][0] == "N" or not before(m).strip() else "number ",
        )
        yield r"(?<=\w)#(?=\d)|(?<=\w)#(?= \d)", lambda m: " number" + " " * after(m)[:1].isdigit()
        yield r"(?i)(?<=\d(?:st|nd|rd|th) )yr\.?(?!\w)", lambda _: "year"
        yield r"(?<![\w-])5[-/]6(?= (?:na )?(?:lending|pautang|pa-utang))", lambda _: "five six"
        yield r"(?<!\w)(p|pp|P|PP)\. ?(?=\d{1,3}(?![\d,.]\d))", lambda m: "page " if len(m[1]) == 1 else "pages "
        yield (
            (
                rf"(?<![\w.@/&'’-])({longest_first(STOPS)})(?!\. ?\d+:\d)"
                r"(?:\.\s?(?=[\w(])|\.(?=\s?[:/,)])|\.(?=\s*$)|(?=\s?[:\d])|(?= [A-Z])|(?=,)|(?!\S))"
            ),
            self._stopped,
        )
        # "Lun, Miy, Biy 8am", "Lun-Biy", "Mon, Wed, Fri".
        for days in (OWN_DAYS, DATA["days"]):
            day = "(?:" + longest_first(days) + r")(?!\w)\.?"
            yield (
                rf"(?<!\w){day}(?:(?:, ?|/| ?& ?| at | and ){day})+(?: (?=\d))?",
                lambda m, days=days: re.sub(r"[A-Z]\w+\.?", lambda d: days[d[0].rstrip(".")], m[0]).replace("/", ", "),
            )
        yield (
            rf"(?<!\w)({longest_first(OWN_DAYS)})\.?\s?[-–]\s?({longest_first(OWN_DAYS)})(?!\w)",
            lambda m: f"{OWN_DAYS[m[1]]} hanggang {OWN_DAYS[m[2]]}",
        )
        yield (
            rf"(?<!\w)({longest_first(OWN_DAYS)})\.? (?=\d\d?(?::\d\d)? ?(?i:[ap]\.?m))",
            lambda m: f"{OWN_DAYS[m[1]]} ",
        )
        yield (
            rf"(?<!\w)({WEEKDAY})\.?\s?[-–]\s?({WEEKDAY})(?!\w)",
            lambda m: f"{DATA['days'][m[1]]} to {DATA['days'][m[2]]}",
        )
        yield (rf"(?<![\w.])({WEEKDAY})(?:\.(?=,? )|(?=,? ?(?:{MONTH}|\d|[-–])))(?!\w)", lambda m: DATA["days"][m[1]])
        yield (
            rf"(?i)(?<![\w.@/&'’#-])({longest_first(word for word in CHAT if re.search('[0-9]', word))})(?![\w@&'’/-])",
            self._chat,
        )

    def _phones(self) -> Iterable[Step]:
        # "*143#" of telephone companies.
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "star", "#": "pound"}.get(p) or spell(p) for p in re.findall(r"\d+|[*#]", m[0])),
        )
        yield r"(?i)(ISBN(?:-1[03])?\W{1,2})(\d[\d -]{8,}\d)", lambda m: m[1] + groups(m[2])
        yield (
            r"(?<![\w.,/+-])\(?\+\s?(\d{1,3})\)?[ -]?((?:\(0\))?\(?\d[\d ()-]{2,14}\d)(?!\w)",
            lambda m: self._abroad(m[1], m[2].replace("(0)", "")),
        )
        yield (
            (
                r"(?<![\w.,-])(?:\(?0\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}|\(?0\d{3}\)?[-. ]?\d{7}|0\d{3}[- ]\d{4}[- ]?\d{3}"
                r"|0\d{3}[- ]\d{2}[- ]\d{2}[- ]\d{3}"
                r"|\(?0\d{1,2}\)?[- ]?\d{3,4}[- ]?\d{4}|63\d{10}|63[- ]\d{3}[- ]\d{3}[- ]\d{4})(?!\w|[.,-]\d)"
            ),
            lambda m: groups(m[0]),
        )
        yield START + r"1[- ]?800[- ]\d{1,4}(?:[- ]\d{3,4}){1,3}" + END, lambda m: groups(m[0])
        yield START + r"[2-9]\d{2,3}-\d{4}(?:-\d{4})?" + END, self._landline
        yield START + r"(?<!\d )\d{4}(?: \d{4}){3}(?! \d)" + END, lambda m: groups(m[0])
        # "TIN 123-456-789-000", "combination 12-34-56".
        yield (
            START + r"(?!\d\d?-\d\d?-(?:19|20)\d\d(?!\d))\d{2,}(?:[- ]\d+)+" + END,
            lambda m: (
                groups(m[0])
                if SECRET.search(before(m)) or (len(re.findall(r"\d+", m[0])) > 2 and CODE.search(before(m)))
                else None
            ),
        )

    def _verses(self) -> Iterable[Step]:
        """The Bible: "1 Juan 4:1-21"."""

        def verse(m: re.Match[str]) -> str:
            first, book, chapter, one, more = m.groups()
            said = BOOKS.get(book, book)
            if first:
                number = int(first) if first.isdigit() else len(first)
                said = (
                    f"{linked(self._nth(number))} {said}"
                    if not is_english(m)
                    else f"{english(number, nth=True)} {said}"
                )
            return f"{said} kabanata {self._say(int(chapter))}, talata {self._say(int(one))}" + "".join(
                f"{', ' if part[0] in '.,' else ' hanggang '}{self._say(int(part[1:]))}"
                for part in re.findall(r"[.,–-]\d+", (more or "").replace(" ", ""))
            )

        yield (
            (
                rf"{SURA}(?<![^\W\d_])({BOOK})\.? ?(\d{{1,3}}) ?: ?(\d{{1,3}})"
                r"[a-c]?((?: ?[-–] ?\d{1,3}| ?, ?\d{1,3}(?! ?:)|\.\d{1,3}(?! ?:))*)[a-c]?(?![\d:])"
            ),
            verse,
        )
        # "(3:1)" of a sermon, and the next chapter in "Juan 15:26-27; 16:4-15".
        yield (
            r"(?:(?<=\()|(?<=\d; )|(?<=\d;)|(?<=at ))(\d{1,3}):(\d{1,3})[a-c]?(?:[-–](\d{1,3})[a-c]?)?(?![\w:])",
            lambda m: (
                f"kabanata {self._say(int(m[1]))}, talata {self._say(int(m[2]))}"
                + (f" hanggang {self._say(int(m[3]))}" if m[3] else "")
                if HOLY.search(m.string, max(0, m.start() - 300), m.end() + 200)
                else None
            ),
        )
        yield (
            rf"(?<![\w.:])([1-3]) ?({longest_first(DATA['book_names'])})(?!\w)",
            lambda m: (
                f"{linked(self._nth(int(m[1])))} {m[2]}"
                if re.match("Sam|Hari|Cro|Kro|Cor|Taga|Tesa|Tim|Ped|Juan|John|Pet", m[2])
                else None
            ),
        )

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:[\s-]?({BIGS}))?"
        # "P0.60 sentimo".
        yield (rf"(?<!\w){MONEYS}\s?0?\.(\d\d)(?={SENT})", lambda m: english(int(m[1])))
        yield (
            rf"(?<!\w)({MONEYS})\s?({N}){big}{DASH}(?:{MONEYS})?\s?({N}){big}{PER_UNIT}(?![\w/]|[.,]\d)",
            self._money_range,
        )
        yield (
            rf"(?<!\w)(-\s?)?({MONEYS})\s?(-)?({N}|\.\d\d){big}(?:\s?(piso|pisong|pesos?|dolyar|dollars?)(?!\w))?{PER_UNIT}(?!\w)",
            self._money,
        )
        yield (
            rf"(?<!\w)p(\d{{2,3}}(?:,\d{{3}})*|\d{{4,}}){big}{PER_UNIT}(?!\w|[.,]\d)",
            lambda m: self._amount_of_money("P", m[1], m[2], "") + self._per(m[3]),
        )
        yield (
            rf"{START}({N}){big}\s?(Php|PHP|PhP|php|USD|EUR|SGD|HKD|SAR|AED|JPY|KRW|€|\$)(?!\w){PER_UNIT}",
            lambda m: self._amount_of_money(m[3], m[1], m[2], "") + self._per(m[4]),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,2})(/|-|\.)(\d{1,2})\2((?:19|20)\d\d|\d\d)" + DATE_END,
            lambda m: self._numeric(m[1], m[3], m[4]) if m[2] == "/" or len(m[4]) == 4 else None,
        )
        yield (
            START + r"((?:19|20)\d\d)([/.-])(\d{1,2})\2(\d{1,2})" + END,
            lambda m: self._date(m[3], m[4], m[1]) if is_date(m[3], m[4]) else None,
        )
        # "Petsa: 12.27", "31.12: sarado" and "12/31: sarado".
        yield (
            START + r"(\d{1,2})([./])(\d{1,2})(?=\s?: ?[^\W\d]|\s*(?:$|\n|[;)]|[.,](?!\d)))",
            lambda m: (
                self._numeric(m[1], m[3], "")
                if (len(m[3]) == 2 or m[2] == "/")
                and (
                    re.search(r"(?i)(?<!\w)(?:petsa|date|deadline|due)\s?:? ?$", before(m))
                    or (re.search(r"(?:^|\n)\s*$", before(m)) and re.match(r"\s?: ?[^\W\d]", after(m)))
                )
                else None
            ),
        )
        # "July 9 at 10", "Hunyo 5, 6 at 7".
        yield (
            rf"(?<![\w-])({MONTH})\.? (\d{{1,2}}(?:, ?\d{{1,2}})*,? (?:at|and|o|or) [0-3]?\d)(?![\w:%/]|[.,]\d|-\d)",
            self._month_and_days,
        )
        # "Hunyo 12, 1998", "June 5-7".
        yield (
            (
                rf"(?<![\w-])({MONTH})\.?,?[ -]?(\d{{1,2}})(?:st|nd|rd|th)?(?![\w%/:]|[.,]\d)"
                rf"(?:{TO}(\d{{1,2}})(?![\w:/%]|\.\d))?"
                rf"(?:(,? ?|-){YEAR})?"
            ),
            self._month_first,
        )
        yield (
            START + rf"(\d{{1,2}})(?:(?:{TO})(\d{{1,2}}))?(?:st|nd|rd|th)?[ .-]({MONTH})"
            rf"(?:\.(?=\s?[\da-z]))?(?:[ ,.-]{{1,2}}{YEAR})?",
            self._day_first,
        )
        # "ika-8 at 9 ng Agosto", "9 ng Agosto", "a-15 ng Hunyo".
        yield (
            (
                r"(?i)(?<!\w)ika\s?[-–]?\s?(\d{1,2})( at | hanggang |\s?[-–]\s?)"
                r"(?:ika\s?[-–]?\s?)?(\d{1,2})(?= (?:ng|nang) )"
            ),
            lambda m: (
                f"{self._cased(m, self._nth(int(m[1])))}{m[2] if m[2][1:2].isalpha() else ' hanggang '}"
                f"{self._nth(int(m[3]))}"
            ),
        )
        yield (
            r"(?<![\w-])(a)-(\d{1,2})(?!\w|[.,:-]\d)",
            lambda m: f"{m[1]}-{spanish(int(m[2]))}" if int(m[2]) < 32 else None,
        )
        yield (
            r"(?<![Ii]ka )" + START + rf"(\d{{1,2}})(?:(?:{TO})(\d{{1,2}}))?(?= (?:ng|nang) {MONTH})",
            lambda m: (
                f"a-{spanish(int(m[1]))}" + (f" hanggang a-{spanish(int(m[2]))}" if m[2] else "")
                if int(m[1]) < 32
                else None
            ),
        )
        yield (
            rf"(?<!\w)({MONTH})(\.?,? |-)(?:(taong|taon|ng taong) )?{YEAR}",
            lambda m: (
                f"{self._month(m[1])}{m[2] if m[2] != '-' else ' '}{m[3] + ' ' if m[3] else ''}{pairs(m[4])}".replace(
                    ".", ""
                )
            ),
        )
        yield (rf"(?<!\w)({SHORT_MONTHS})\.(?= )", lambda m: self._month(m[1]))

    def _times(self) -> Iterable[Step]:
        # "alas-3:30", "alas 2", "ala-1", and after it the end of a range.
        yield (
            r"(?i)(?<!\w)([mnp]ag-a?)?alas?(?: |\s?[-–]\s?|)(\d{1,2})(?:[:.](\d\d))?(?![\w%]|[.,:]\d)",
            lambda m: (
                self._cased(m, (m[1] or "") + self._clock(int(m[2]), int(m[3] or 0)))
                if int(m[2]) < 25 and int(m[3] or 0) < 60
                else None
            ),
        )
        yield (
            r"(?i)(?<!\w)ika\s?[-–]?\s?(\d{1,2})[:.](\d\d)(?!\w|[.,:]\d)",
            lambda m: self._cased(m, self._nth(int(m[1])) + self._past(int(m[2]))),
        )
        yield (
            START + rf"(\d{{1,2}})(?::([0-5]\d))?\s?({PART})?{TO}"
            rf"(\d{{1,2}})(?::([0-5]\d))?(?:\s?({PART}))?(?![\d:%]|[.,]\d|[^\W_])",
            self._time_range,
        )
        # "3:48.68" of a race.
        yield (
            START + r"(\d{1,2}):([0-5]\d)(\.\d{1,3})(?!\w)",
            lambda m: f"{english(int(m[1]))} {plural('minute', int(m[1]))} {number_of(str(int(m[2])) + m[3])} seconds",
        )
        yield (
            START + rf"(\d{{1,2}}):([0-5]\d):([0-5]\d)(?:\s?({PART})|{END})",
            lambda m: (
                f"{self._digital(m[1], m[2])} {hundred_tail(m[3]) if m[3] != '00' else ''}".rstrip()
                + self._letters(m[4])
            ),
        )
        yield START + rf"(\d{{1,2}})[:.]([0-5]\d)\s?({PART})", self._with_letters
        yield START + r"(\d{1,2}):([0-5]\d)" + END, self._time
        yield START + rf"(\d{{1,2}})()\s?({PART})", self._with_letters
        yield (
            START + r"(?<!(?i:\bmag) )(\d{1,2})(?:\.([0-5]\d))?"
            rf"(?=(?i:(?: lang| na| pa)?\s?(?:(?:ng|nang|sa) {DAYTIME}|n\.[uhgt]\.)))",
            lambda m: self._clock(int(m[1]), int(m[2] or 0)) if 0 < int(m[1]) < 13 else None,
        )
        yield (
            START + r"([012]\d):?([0-5]\d)\s?(?:[Hh](?:rs?)?|HRS)(?!\w)",
            lambda m: f"{self._military(m[1], m[2])} hours",
        )

    def _ordinals(self) -> Iterable[Step]:
        # "ika-5", "Ika 12 ng Hunyo", "ika-100 araw", "pang-40".
        yield (
            (
                r"(?i)(?<!\w)(ika|pang|pan|pam|tig|mag|naka|ka|nag|tag)(?:\s?[-–]\s?|(?<=ika)\s?|(?<=pang)\s?"
                r"|(?<=mag)\s(?=\d\d? (?:na )?(?:ng|nang) [a-z]))"
                r"(\d{1,3}(?:,\d{3})+|\d{1,4})(?!\w|[.,:/]\d|\s?%)(-| na(?= [^\W\d_]))?"
            ),
            self._ordinal,
        )
        yield (
            START + r"(\d+)(-)?(?i:st|nd|rd|th)(?!\w)",
            lambda m: english(int(m[1]), nth=True) if len(m[1]) < 6 else None,
        )
        # Songs of "dekada setenta".
        yield r"(?i)(?<=dekada )['’‘]?([2-9]0)(?:['’]?s)?(?!\w)", lambda m: spanish(int(m[1]))
        yield (
            r"(?<![\w.,/-])['’]?(\d{2}|\d{4})['’]?s(?!\w)",
            lambda m: self._decade(m[1]) if m[1][-1] == "0" else None,
        )
        yield r"(?<!\w)['’](\d\d)(?![\w'’\"”]|[.,:]\d)", lambda m: hundred_tail(m[1])
        yield (
            r"(?<![\w.,/-])(?:(\d\d?)(?: ?[-–] ?| o | hanggang ))?(\d\d?)\s?-?\s?([Aa]nyos|años)(?!\w)",
            lambda m: (
                (f"{spanish(int(m[1]))} {'o' if ' o ' in m[0] else 'hanggang'} " if m[1] else "")
                + f"{spanish(int(m[2])) if int(m[2]) != 1 else 'isang'} {m[3]}"
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, and what else has a slash or a colon."""
        yield START + rf"(?:(\d+)[ -])?(\d)/(\d)\s?({UNIT}){PER_UNIT}", self._share_of_unit
        yield r"(?<=\d{4})/(?=\d{4})", lambda _: " o "
        yield (START + r"(?:(\d+)[ -])?(\d)/(\d)(?![^\W_]|[.,:/-]\d)(?: (?:na )?(?=([^\W\d_]{3,})))?", self._mixed)
        yield (
            START + r"(\d+)?\s?([½¼¾⅓⅔])(?: (?=([^\W\d_]{3,})))?",
            lambda m: self._share(m, m[1], *FRACTION_SIGNS[m[2]], m[3]),
        )
        yield (
            START + r"((?:19|20)\d\d)/((?:19|20)?\d\d)" + END,
            lambda m: f"{pairs(m[1])} {pairs(m[2]) if len(m[2]) == 4 else hundred_tail(m[2])}",
        )
        # The sets "25-14, 19-25", and the numbers of a lottery: "7,18,45,46", "05-12-33-41".
        yield (
            START + r"\d{1,3}-\d{1,3}(?:, ?\d{1,3}-\d{1,3})+" + END,
            lambda m: (
                ", ".join(" ".join(english(int(n)) for n in pair.split("-")) for pair in re.split(", ?", m[0]))
                if any(int(a) > int(b) for a, b in re.findall(r"(\d+)-(\d+)", m[0]))
                else None
            ),
        )
        yield (
            START + r"\d{1,2}(?:(?:, ?|-)\d{1,2}){3,}" + END + r"(?! (?:at|o|and|or) \d)",
            lambda m: (
                ", ".join(english(int(n)) for n in re.findall(r"\d+", m[0])) if re.search(r"\d\d", m[0]) else None
            ),
        )
        yield (
            START + r"\d{1,2}(?:/\d{1,2}){2,}" + END + r"|(?<![\w.,/-])\d(?:,\d){2,}(?![^\W_]|[.,:/-]\d)",
            lambda m: ", ".join(self._say(int(part)) for part in re.findall(r"\d+", m[0])),
        )
        yield START + r"(\d{1,3})/(\d{1,3})" + END, self._slash
        yield START + r"1 ?: ?(\d{1,3}(?:[, ]\d{3})+)" + END, lambda m: f"one is to {number_of(m[1])}"
        yield (
            START + r"(\d{1,2}):(\d{1,2})" + END,
            lambda m: f"{english(int(m[1]))} {english(int(m[2]))}" if SCORE.search(before(m)) else None,
        )
        yield START + r"(\d{1,3}(?:\.\d)?)/(5|10|100)" + END, lambda m: f"{number_of(m[1])} out of {number_of(m[2])}"
        yield (
            START + r"\d{1,3}( ?):\1\d{1,3}(?:\1:\1\d{1,3})*" + END,
            lambda m: " is to ".join(english(int(part)) for part in re.findall(r"\d+", m[0])),
        )
        # The sales of "11.11" and "12.12".
        yield START + r"([6-9]|1[0-2])\.\1" + END, lambda m: f"{english(int(m[1]))} {english(int(m[1]))}"
        # "IV. Katulad" begins a part of a text.
        yield (
            rf"(?:^|(?<=[\n.:;·|\d] ))({ROMAN})(?=\. ?[A-Z])",
            lambda m: english(from_roman(m[1])) if len(m[1]) > 1 else None,
        )
        yield rf"(?<![\w.'’&-])({ROMAN})(?![\w'’&]|\.\w|-[a-z])", self._roman

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus or minus "
        yield r"[~≈]\s?(?=\d)", lambda _: "mga "
        yield r"(?<=\d) ?(=) ?(?=[\w-])|(?<=[\w)]) (=) (?=[\w-])", lambda _: " equals "
        yield (
            (
                r"(?<=\d) ?([-−–+xX×*÷/:]) ?(?=\d+(?:\.\d+)?(?: ?[-−–+xX×*÷/] ?\d+(?:\.\d+)?)* ?=)"
                r"|(?<=\d) ?([+÷]) ?(?=\d)"
            ),
            lambda m: f" {SUMS[m[1] or m[2]]} ",
        )
        # "6x9", "120x160cm", "10 x 12 ft".
        yield (
            (
                rf"(?<![\w.,])(\d+(?:\.\d+)?)\s?({UNIT})?\s?[xX×*]\s?(\d+(?:\.\d+)?)"
                rf"(?:\s?({UNIT}))?(?:\s?[xX×*]\s?(\d+(?:\.\d+)?)(?:\s?({UNIT}))?)?(?![\d.]*\d)"
            ),
            self._size,
        )
        yield r"(?<!\S)[xX×](?!64|86|32)(?=\d{1,3}(?!\w| [A-Z]))", lambda _: "times "
        yield START + r"(\d{1,3})[xX×](?![\w-])", lambda m: f"{english(int(m[1]))} times"

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and numbers of houses."""
        yield START + r"(\d{1,2})/[Ff](?!\w)", lambda m: f"{english(int(m[1]), nth=True)} floor"
        yield (
            START
            + r"(\d{1,4})(?= (?:[A-ZÑ][\w.]* ){1,3}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Drive|Ext)(?!\w))",
            lambda m: pairs(m[1]) if len(m[1]) > 2 else english(int(m[1])),
        )
        yield (
            rf"(?:(?<=^)|(?<=\n)|(?<=, ))(\d{{4}})(?= [A-ZÑ][\w.]*(?: [A-ZÑ][\w.]*)?, (?:{PROVINCES})(?!\w))",
            lambda m: spell(m[1]),
        )
        yield (
            r"(?i)(?<!\w)((?:vitamin|bitamina)s?) ([a-k]) ?-?(\d{1,2})(?!\w|[.,]\d)",
            lambda m: f"{m[1]} {m[2]} {english(int(m[3]))}",
        )
        # "Quezon City 1100" of an address.
        yield (
            (
                r"(?<=City )(?!19|20)\d{4}(?=\s*(?:$|\n|, ?(?:Metro|Philippines)|\.(?:\s|$)))"
                r"|(?<=Manila )(?!19|20)\d{4}(?!\w|[.,]\d)"
            ),
            lambda m: spell(m[0]),
        )
        yield r"(?<!\w)(A|B|AB|O)\+(?!\w)", lambda m: f"{m[1]} positive"
        yield r"(?<!\w)[vV]\.? ?(\d+(?:\.\d+)+)(?!\w)", lambda m: f"version {self._points(m[1])}"
        yield START + r"\d+(?:\.\d+){2,}(?!\w)", lambda m: self._points(m[0]) if not re.fullmatch(N, m[0]) else None
        yield START + r"\d(?:-\d){2,4}" + END, lambda m: spell(re.sub(r"\D", "", m[0]))
        yield (
            r"(?<![\w./@#])([A-Za-z]{1,12})(-|)(\d{1,14})((?:-?[A-Z]{1,2}|[a-z])(?!\w)|)(?![^\W_]|[.,:/]\d)",
            self._code,
        )
        # "BA.5", "B.1.1.7", "BA2.75".
        yield (
            r"(?<![\w.])([A-Z]{1,3})\.?(\d+(?:\.\d+)*)(?!\w)",
            lambda m: f"{m[1]} {self._points(m[2])}" if "." in m[0] and m[1] not in MONEY else None,
        )
        yield (
            START + r"(\d+(?:\.\d)?)-?([DGPABCEFSHNRTX])(?=-|(?![\w²]))",
            lambda m: f"{number_of(m[1])} {m[2]}" if len(m[1]) < 4 or CODE.search(before(m)) else None,
        )

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d)(?:['’′]|(?i: ?ft\.? ?)) ?(\d{1,2})(?:[\"”″]|''|’’| ?in\.?(?!\w))?(?!\w)",
            lambda m: f"{english(int(m[1]))} {english(int(m[2]))}",
        )
        yield (
            rf"{START}({N})\s?°?{TO}({N})\s?(?:(?:°|º|˚)\s?([CcFf])|℃)(?!\w)",
            lambda m: (
                f"{number_of(m[1])} to {number_of(m[2])} degrees {'Fahrenheit' if m[3] and m[3] in 'Ff' else 'Celsius'}"
            ),
        )
        yield rf"(?<![\w.,/])([-−])?({N})\s?(?:(?:°|º|˚)\s?([CcFf])|(℃))(?!\w)", self._degrees
        yield rf"{START}({N})\s?(?:°|º|˚)", lambda m: f"{number_of(m[1])} degrees"
        yield (rf"{START}({N})\s?%?{TO}({N})\s?%", lambda m: f"{number_of(m[1])} to {number_of(m[2])} percent")
        yield (
            rf"(?:(?<![\w.,/])|(?<=\d-))([-−])?({N})\s?%",
            lambda m: f"{'negative ' if m[1] else ''}{number_of(m[2])} percent",
        )
        yield rf"{START}({N})\s?({UNIT})?{TO}({N})\s?({UNIT}){PER_UNIT}", self._unit_range
        yield rf"(?:(?<![\w.,/:])|(?<=[A-Za-z]/))([-−](?=\d))?({N}|\.\d+)(\s?)({UNIT}){PER_UNIT}", self._unit
        yield (
            rf"{START}({N})(?:{BIGS})?{TO}({N})(?:(\s?)({BIGS}))?(?!\d|[^\W\d_]{{1,2}}(?!\w)|[%_]|[.,:/]\d|-\d)",
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{number_of(m[1])} plus"
        yield rf"(?<![\w.,/:])(?<!\d )[-−]({N})(?!\w)", lambda m: f"negative {number_of(m[1])}"
        yield (
            START + r"(\d{1,3}) ?mil(?![\w.])",
            lambda m: f"{spanish(int(m[1]))} mil" if int(m[1]) < 100 else f"{number_of(m[1])} thousand",
        )
        yield (rf"(?<![\w.,/-])({N})[ -]?({BIG_WORDS})", lambda m: self._big(m[1], m[2]))
        yield rf"(?<![\w.,/-])({N})\s?(k|K|M|B|mil|mln|bn|T)(?!\w)", lambda m: self._big(m[1], m[2])
        yield r"(?<![\w.,])\.(\d+)(?=[ -]cal)", lambda m: number_of(m[1])
        yield r"(?<![\w.,])\.(\d+)(?!\w)", lambda m: f"point {spell(m[1])}"
        yield rf"(?<![\w.,])({N})(?:-(?=[^\W\d_]{{2}}))?( na(?= [^\W\d_]))?(?![\d])", self._plain
        yield r"(?<=[GMT]B) ?/ ?(?=\d)", lambda _: " "
        yield r"(?<=\d)/(?=\d)", lambda _: " over "
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)\.(?=\d)", lambda _: " point "
        yield r"\d+", lambda m: groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else english(int(m[0]))

    def _signs(self) -> Iterable[Step]:
        yield r"(?<=\d)\((?=\w)", lambda _: " ("
        yield rf"(?<=\d) ?: ?(?={MONEYS}\s?\d)", lambda _: " to "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "more than "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "less than "
        yield r"[≥≤]\s?(?=\d)", lambda m: "at least " if m[0][0] == "≥" else "at most "
        yield r"(?<=[A-Za-z])@(?=\d{1,2}(?!\w))", lambda _: " at "
        yield rf"(?<=\s)@\s?(?=\d|{MONEYS})", lambda _: "at "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield r"(?<![\w+])\+\s?(?=\d)", lambda _: "plus "
        yield rf"(?<=[a-z\d])/({longest_first(PER)})(?!\w)", self._per_word
        yield (
            rf"(?<=[a-z\d] per )({longest_first(per for per in PER if len(per) > 1 or per in 'kL')})\.?(?!\w)",
            lambda m: PER[m[1]] + ("." if m[0][-1] == "." and self._ends(m) else ""),
        )

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?<=[a-zñ] )({'|'.join(DATA['between_words'])})(?= [a-zñ])",
            lambda m: (
                None if is_english(m) or re.search(r"(?<!\w)[^\Wdnq] $", before(m)) else DATA["between_words"][m[1]]
            ),
        )
        yield r"(?<=[a-zñ] )b(?=\s?\?)", lambda _: "ba"
        yield rf"(?i)(?<![\w.@/&'’#-])({longest_first(CHAT)})(?![\w@&'’/]|[.-]\w)", self._chat

    @staticmethod
    def _landline(m: re.Match[str]) -> str | None:
        """Tell a telephone, "8123-4567", from the ranges "2015-2016" and "500-1000"."""
        first, second = m[0].split("-")[:2]
        is_range = int(first) < int(second) and (second.endswith("00") or re.fullmatch(r"(?:19|20)\d\d", first))
        return None if is_range and not CODE.search(before(m)) else groups(m[0])

    @staticmethod
    def _abroad(country: str, rest: str) -> str:
        """A number with its country. Without a space nobody knows where the code ends, but for the Philippines."""
        digits = country + rest
        if digits.isdigit() and digits.startswith("63"):
            country, rest = "63", digits[2:]
        elif digits.isdigit() and len(country) == 3:
            return f"plus {groups(digits)}"
        return f"plus {spell(country)}, {groups(rest)}"

    def _is_said_twice(self, m: re.Match[str]) -> bool:
        """Whether the number in brackets stands in words before them: "tatlong (3) araw"."""

        def plain(words: str) -> str:
            words = re.sub(r"\s+at\s+|['’]t\s+", "t", words.lower())
            words = re.sub(r"[\s'’-]|\bna$", "", words)
            return re.sub("labi(?:ng|n|m)", "labi", words).replace("isandaan", "isangdaan")

        number = int(m[1].replace(",", ""))
        ahead = re.sub(r"(?i)\s(?:piso(?:ng)?|pesos?|percent|porsiyento|na)$", "", before(m).rstrip())
        words = [self._say(number), self._say(number, noun=True), english(number)]
        if number < 100:
            words.append(spanish(number))
        return re.search(r"[^\W\d_]$", ahead) is not None and any(plain(ahead).endswith(plain(word)) for word in words)

    # ---- Tagalog numbers ----

    def _say(self, number: int, *, noun: bool = False) -> str:
        """A Tagalog number, with the linker when a noun follows: "lima", "limang", "dalawampu't isang"."""
        if not number:
            return "zero"
        parts, rest = [], number
        for name, size in (("trilyon", 10**12), ("bilyon", 10**9), ("milyon", 10**6), ("libo", 1000)):
            if rest >= size:
                parts.append(f"{self._say(rest // size, noun=True)} {name}")
                rest %= size
        if rest >= 100:
            many = linked(self._ones[rest // 100])
            parts.append(f"{many} {'raan' if many.endswith(' na') else 'daan'}")
            rest %= 100
        if rest:
            parts.append(self._under_hundred(rest))
        said = " at ".join(filter(None, [" ".join(parts[:-1]), parts[-1]]))
        return linked(said) if noun else said

    def _under_hundred(self, number: int) -> str:
        if number <= 10:
            return self._ones[number]
        tens = DATA["tens"]
        return tens.get(str(number)) or f"{tens[str(number // 10 * 10)]}'t {self._ones[number % 10]}"

    def _nth(self, number: int) -> str:
        if number in ORDINAL_IRREGULAR:
            return ORDINAL_IRREGULAR[number]
        said = self._say(number)
        return f"ika-{said}" if number >= 100 else f"ika{said}"

    @staticmethod
    def _cased(m: re.Match[str], said: str) -> str:
        return said[0].upper() + said[1:] if m[0][0].isupper() else said

    def _ordinal(self, m: re.Match[str]) -> str | None:
        prefix, digits, joint = m[1].lower(), m[2], m[3] or ""
        # "Wala pang 5 tao": no ordinal.
        if prefix == "pang" and "pang " in m[0].lower() and not re.search(r"(?:\bay|--?|\bna|,)\s*$", before(m)):
            return None
        number = int(digits.replace(",", ""))
        rest = after(m)
        if not number:
            return None
        # "Mag-19 years old".
        if prefix == "mag" and re.match(r"\s?(?:years? old|yrs|y/?o)(?!\w)", rest):
            return f"{m[1]}-{english(number)}"
        word = re.match(r"\s?([^\W\d_]+)", rest)
        noun = bool(word) and word[1].lower() not in NEAR["function"]
        if prefix == "ika":
            said = self._nth(number)
            if number == 1 and not noun:
                said = "ika-una"
        elif (
            prefix == "mag"
            and number < 13
            and (
                re.match(rf"(?: na)? (?:ng|nang|sa) {DAYTIME}", joint + rest)
                or (not noun and re.search("(?i)bago $", before(m)))
            )
        ):
            return self._cased(m, f"mag-{'a' if joint else ''}{self._clock(number, 0)}{joint}")
        elif prefix not in {"pang", "pan", "pam"}:
            said = f"{prefix}-{self._say(number)}"
        else:
            said = self._say(number)
            letter = said[0]
            said = {"p": "pam", "b": "pam", "d": "pan", "l": "pan", "s": "pan", "t": "pan"}.get(letter, "pang-") + said
        said = self._cased(m, said)
        if noun:
            # "ika-6 na araw" and "ika-10 anibersaryo" both have the linker.
            return linked(said) + ("" if rest[:1].isspace() else " ")
        return said + (joint if joint != "-" else " ")

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        """The month in the language of the writer: "Dec" is "December", "Dis" is "Disyembre"."""
        low = name.lower()
        number = MONTHS[low]
        own = self.language.months[number - 1]
        if low == "septyembre":
            return name
        said = own if own.lower().startswith(low) and not self._is_english_month(low) else ENGLISH["months"][number - 1]
        return said.upper() if name.isupper() and len(name) > 3 else said

    @staticmethod
    def _is_english_month(low: str) -> bool:
        return low in {"mar", "may"} or any(low == month.lower() for month in ENGLISH["months"])

    def _date(self, month: str, day: str, year: str = "") -> str:
        said = f"{ENGLISH['months'][int(month) - 1]} {english(int(day))}"
        if len(year) == 2:
            year = str(int(year) + (2000 if int(year) < 50 else 1900))
        return said + (f", {pairs(year)}" if year else "")

    def _numeric(self, one: str, two: str, year: str) -> str | None:
        """The date "12/25/2023" has the month first; the day comes first only where no month fits."""
        if is_date(one, two):
            return self._date(one, two, year)
        return self._date(two, one, year) if is_date(two, one) else None

    def _month_first(self, m: re.Match[str]) -> str | None:
        month, day, last, _, year = m.groups()
        if not 1 <= int(day) <= 31 or (last and not int(day) < int(last) <= 31):
            return None
        rest = after(m)
        if not year and self._is_counted(rest) and month.lower() != "may":
            return None
        if month.lower() == "may":
            # "May 5 tao" is "there are five people".
            noun = re.match(r"(?: na)? ([^\W\d_]+)", rest)
            if (
                month == "may"
                or (
                    noun and not year and noun[1].lower() not in NEAR["function"] and not MAY_IS_MONTH.search(before(m))
                )
                or (rest.startswith("-") and not year)
            ):
                return None
        said = self._month(month)
        own = said in self.language.months or said.capitalize() in self.language.months
        if own:
            days = spanish(int(day)) + (f" hanggang {spanish(int(last))}" if last else "")
        else:
            nth = is_english(m)
            days = english(int(day), nth=nth) + (f" to {english(int(last), nth=nth)}" if last else "")
        return f"{said} {days}" + (f", {pairs(year)}" if year else "")

    def _month_and_days(self, m: re.Match[str]) -> str | None:
        if CLOCKED.match(after(m)) or self._is_counted(after(m)):
            return None
        said = self._month(m[1])
        by = spanish if said.capitalize() in self.language.months else english
        return f"{said} {re.sub(r'[0-9]+', lambda day: by(int(day[0])), m[2])}"

    @staticmethod
    def _is_counted(rest: str) -> bool:
        """Whether a noun that is often counted follows: "9 months", "10 tao"."""
        word = re.match(r"(?: na)? ([^\W\d_]+)", rest)
        low = word[1].lower() if word else ""
        return low in NEAR["counted"] | NEAR["times"] or (bool(low) and is_native(low))

    def _day_first(self, m: re.Match[str]) -> str | None:
        day, last, month, year = m.groups()
        if not 1 <= int(day) <= 31 or month == "may" or (month == "May" and not year):
            return None
        said = self._month(month)
        end = f", {pairs(year)}" if year else ""
        if said.capitalize() in self.language.months:
            return f"a-{spanish(int(day))}{f' hanggang {spanish(int(last))}' if last else ''} ng {said}{end}"
        return f"{english(int(day))}{f' to {english(int(last))}' if last else ''} {said}{end}"

    @staticmethod
    def _decade(digits: str) -> str:
        two = english(int(digits[-2:])) if digits[-2:] != "00" else "hundred"
        two = re.sub("y$", "ies", two) if two[-1] == "y" else f"{two}s"
        if len(digits) == 2:
            return two
        return "two thousands" if digits == "2000" else f"{english(int(digits[:2]))} {two}"

    @staticmethod
    def _clock(hour: int, minutes: int) -> str:
        """The hour of the day in Spanish words: "alas otso y medya"."""
        if hour > 12:
            hour -= 12
        said = "ala una" if hour == 1 else f"alas {spanish(hour or 12)}"
        if minutes == 30:
            return f"{said} y medya"
        return f"{said} {spanish(minutes)}" if minutes else said

    def _past(self, minutes: int) -> str:
        if not minutes:
            return ""
        return " at kalahati" if minutes == 30 else f" at {self._say(minutes, noun=True)} minuto"

    @staticmethod
    def _digital(hour: str, minutes: str) -> str:
        return english(int(hour)) + ("" if minutes == "00" else f" {hundred_tail(minutes)}")

    @staticmethod
    def _military(hour: str, minutes: str) -> str:
        first = f"zero {english(int(hour))}" if hour[0] == "0" else english(int(hour))
        return f"{first} {hundred_tail(minutes)}"

    @staticmethod
    def _letters(part: str | None) -> str:
        if not part:
            return ""
        letters = re.sub(r"[\s.]", "", part).upper()
        return {"NN": " noon", "MN": " midnight"}.get(letters, f" {letters}")

    def _with_letters(self, m: re.Match[str]) -> str | None:
        if int(m[1]) > 24:
            return None
        stop = "." if m[3][-1] == "." and self._ends(m) else ""
        return self._digital(m[1], m[2] or "00") + self._letters(m[3]) + stop

    def _time(self, m: re.Match[str]) -> str | None:
        hour, minutes = int(m[1]), int(m[2])
        if DAY_PART.match(after(m)) and hour < 13:
            return self._clock(hour, minutes)
        if hour < 13 and m[1] != "00" and CLOCK_AHEAD.search(before(m)) and not is_english(m):
            return self._clock(hour, minutes)
        if hour < 24 and minutes == 0 and hour > 12:
            return f"{english(hour)} hundred"
        said = self._digital(m[1], m[2])
        return f"{said} o'clock" if minutes == 0 and hour < 13 else said

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, part, last_hour, last_minutes, last_part = m.groups()
        native = DAY_PART.match(after(m)) and not part and not last_part
        if max(int(hour), int(last_hour)) > 24 or not (part or last_part or native or last_minutes):
            return None
        if native:
            first, last = (self._clock(int(h), int(p or 0)) for h, p in ((hour, minutes), (last_hour, last_minutes)))
            return f"{first} hanggang {last}"
        word = " hanggang " if "hanggang" in m[0] else " to "
        stop = "." if last_part and last_part[-1] == "." and self._ends(m) else ""
        return (
            self._digital(hour, minutes or "00")
            + self._letters(part)
            + word
            + self._digital(last_hour, last_minutes or "00")
            + self._letters(last_part)
            + stop
        )

    # ---- money ----

    def _coins(self, money: str, number: float, *, native: bool = False) -> str:
        word = MONEY[money][0]
        return DATA["native_money"].get(word, word) if native else plural(word, number)

    def _amount_of_money(self, money: str, written: str, big: str | None, named: str) -> str:
        """The money "P5 milyon" is "limang milyong piso", "P5M" and "P5,000" are English."""
        if big:
            said = self._big(written, big, noun=True)
            if BIG.get(big) and re.search("^(?:mil?yon|bil?yon|tril?yon|milyun|bilyun|libo)", big.lower()):
                return f"{said} {named or self._coins(money, 2, native=True)}"
            return f"{said} {named or self._coins(money, 2)}"
        digits = re.sub("[, ]", "", written)
        whole, _, decimals = digits.partition(".")
        coin = MONEY[money][1]
        if digits.count(".") == 1 and len(decimals) == 2:
            cents = f"{english(int(decimals))} {plural(coin, int(decimals))}" if int(decimals) else ""
            if not int(whole or 0) and cents:
                return cents
            said = f"{english(int(whole))} {named or self._coins(money, int(whole))}"
            return f"{said} and {cents}" if cents else said
        return f"{number_of(written)} {named or self._coins(money, value(written))}"

    def _money(self, m: re.Match[str]) -> str | None:
        minus, money, minus_after, written, big, named, per = m.groups()
        # "P3-6" is one of the codes, "P1" the first part.
        if money in {"P", "P."} and re.match(r"[-/]\w", after(m)):
            return None
        rest = after(m)
        said = self._amount_of_money(money, written, big, named or "")
        # "P5 milyong multa": what the money is for has the linker before it.
        if big and big.endswith("g") and not named and re.match(r" [a-z]", rest) and said.endswith(" piso"):
            said += "ng"
        return ("negative " if minus or minus_after else "") + said + self._per(per)

    def _money_range(self, m: re.Match[str]) -> str:
        money, one, one_big, two, two_big, per = m.groups()
        first_big = one_big or (two_big if value(one) < 1000 else None)
        last = self._amount_of_money(money, two, two_big, "")
        first = self._big(one, first_big) if first_big else number_of(re.sub(r"\.00$", "", one))
        return f"{first} to {last}{self._per(per)}"

    @staticmethod
    def _per(what: str | None) -> str:
        return f" per {PER[what]}" if what else ""

    def _per_word(self, m: re.Match[str]) -> str | None:
        return self._per(m[1]) if re.search(r"\d ?[a-zA-Z]*$", before(m)) else None

    def _big(self, written: str, big: str, *, noun: bool = False) -> str:
        """The size as it was written: "5 milyon" is Tagalog, "5 million" English, and decimals are English always."""
        size = BIG[big]
        low = big.lower()
        if len(low) > 3 and low not in {"thousand", "million", "billion", "trillion"}:
            word = low.removesuffix("g") if low != "libong" else "libo"
            word = {"milyun": "milyon", "bilyun": "bilyon"}.get(word, word)
            is_linked = noun or low.endswith("ng")
            whole = value(written).is_integer()
            first = self._say(int(value(written)), noun=True) if whole else number_of(written)
            return f"{first} {linked(word) if is_linked else word}"
        name = {3: "thousand", 6: "million", 9: "billion", 12: "trillion"}[size]
        if size == 3 and "." in written:
            return english(round(value(written) * 1000))
        return f"{number_of(written)} {name}"

    # ---- slashes and ranges ----

    def _share(self, m: re.Match[str], whole: str | None, part: int, of: int, noun: str | None) -> str:
        """The half in "1/2 tasa" is "kalahating tasa", other parts are English."""
        half = (part, of) == (1, 2)
        gap = re.search(r"(?: na)? ?$", m[0])[0] if noun else ""
        noun = noun if noun and noun.lower() not in NEAR["function"] else None
        if half and not is_english(m) and not ENGLISH_LABEL.search(before(m)) and (noun or not whole):
            said = f"{self._say(int(whole))} at kalahati" if whole else "kalahati"
            return f"{linked(said)} " if noun else said + gap
        said = "a half" if half else FRACTIONS.get((part, of)) or f"{english(part)} over {english(of)}"
        if whole:
            return f"{english(int(whole))} and {said}{gap}"
        return ("one-half" if half else said) + gap

    def _mixed(self, m: re.Match[str]) -> str | None:
        whole, part, of, noun = m.groups()
        if not int(part) or int(part) >= int(of) or (ADDRESS.search(before(m)) and not noun):
            return None
        return self._share(m, whole, int(part), int(of), noun)

    def _share_of_unit(self, m: re.Match[str]) -> str | None:
        whole, part, of, unit, per = m.groups()
        if not 0 < int(part) < int(of):
            return None
        word = UNITS[unit]
        if (part, of) == ("1", "2") and word == "kilo":
            return (f"{self._say(int(whole))} at kalahating" if whole else "kalahating") + " kilo" + self._per(per)
        if (part, of) == ("1", "2"):
            said = f"{english(int(whole))} and a half " if whole else "one-half "
        else:
            said = f"{self._share(m, whole, int(part), int(of), None)} "
        return f"{said}{plural(word, 2 if whole else 1)}{self._per(per)}"

    def _slash(self, m: re.Match[str]) -> str:
        part, whole = int(m[1]), int(m[2])
        ahead = before(m)
        if PRESSURE.search(ahead) or (90 <= part <= 220 and 50 <= whole <= 130):
            top = pairs(m[1]) if len(m[1]) == 3 else english(part)
            return f"{top} over {pairs(m[2]) if len(m[2]) == 3 else english(whole)}"
        if ADDRESS.search(ahead):
            return f"{number_of(m[1])} slash {number_of(m[2])}"
        if DATED.search(ahead) and is_date(m[1], m[2]):
            return self._date(m[1], m[2])
        # "50/50", the "20/20" of good eyes.
        if (part == whole and part in {20, 50}) or m[0] == "15/30" or (part == 6 and whole in {42, 45, 49, 55, 58}):
            return f"{english(part)} {english(whole)}"
        # Memory of a telephone: "8/256".
        if whole in {64, 128, 256, 512}:
            return f"{english(part)} {pairs(m[2])}"
        if part + whole == 100:
            return f"{english(part)} {english(whole)}"
        if part <= whole:
            return f"{english(part)} out of {english(whole)}"
        return f"{english(part)} over {english(whole)}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, space, big = m.groups()
        ahead, low, high = before(m), value(one), value(two)
        dash = not re.search("to|hanggang", m[0])
        if big:
            if big == "b" or (len(big) == 1 and space):
                return None
            joint = "to" if self._is_plain_english(big) else "hanggang"
            first = self._big(one, big).rsplit(" ", 1)[0] if low < 1000 else number_of(one)
            return f"{first} {joint} {self._big(two, big)}"
        if dash and two[0] == "0" and len(two) > 2:
            return groups(m[0])
        if dash and low >= high:
            if high < low < 13 and SHIFT.search(ahead):
                return f"{number_of(one)} to {number_of(two)}"
            shorter = re.fullmatch(r"(?:19|20)\d\d", one) and len(two) == 2 and low % 100 < high
            return f"{pairs(one)} to {english(int(two))}" if shorter else f"{number_of(one)} {number_of(two)}"
        if dash and SCORE.search(ahead) and high < 200:
            return f"{english(int(low))} {english(int(high))}" if one.isdigit() and two.isdigit() else None
        if re.fullmatch(r"1[5-9]\d\d|20\d\d", one) and re.fullmatch(r"1[5-9]\d\d|20\d\d", two):
            return f"{pairs(one)} {'to' if dash else re.search('to|hanggang', m[0])[0]} {pairs(two)}"
        rest = after(m)
        kind, joint_end = self._kind(m, rest, high)
        if (
            not (one + two).replace(",", "").isdigit()
            or not kind
            or (" to " in m[0] and (kind == "plain" or low >= high))
        ):
            word = "hanggang" if "hanggang" in m[0] else "to"
            return f"{number_of(one)} {word} {number_of(two)}"
        end = m.end() + joint_end
        return (f"{self._say(int(low))} hanggang {self._say(int(high), noun=kind == 'noun')}", end)

    @staticmethod
    def _is_plain_english(big: str) -> bool:
        return big.lower() in {"thousand", "million", "billion", "trillion"} or len(big) < 4

    def _size(self, m: re.Match[str]) -> str:
        one, one_unit, two, two_unit, three, unit = m.groups()
        last = unit or two_unit or one_unit
        by = pairs if re.fullmatch(r"\d{3,4}", one) and re.fullmatch(r"\d{3,4}", two) and not last else number_of
        said = " by ".join(by(side) for side in (one, two, three) if side)
        return f"{said} {plural(UNITS[last], 2)}" if last else said

    # ---- numbers with something after or before them ----

    def _unit(self, m: re.Match[str]) -> str | None:
        minus, digits, space, unit, per = m.groups()
        ahead = before(m)
        if unit in {'"', "”"} and (rules.quoted(ahead) or "“" in ahead):
            return None
        if len(unit) == 1 and unit.isalpha() and ((space and unit not in "mgLlVW") or DEVICE.search(ahead)):
            return None
        # "Unit 5 A", "21 A": no amps.
        if unit in {"A", "s", "h"} and (len(digits) > 2 or ADDRESS.search(ahead)):
            return None
        if unit == "w" and space:
            return None
        # "350 ha, gcash mo na lang": a particle, and "yung 5 mo": a pronoun.
        if (
            (unit.rstrip(".") in {"ha", "has"} and not LAND.search(ahead[-60:] + " " + after(m)[:30]))
            or (unit in {"tab", "tabs", "cap", "caps"} and not DOSE.search(ahead[-30:] + "|" + after(m)[:25]))
            or (
                unit == "mo"
                and space
                and not re.match(r"[. ]*(?:old|contract|warranty|deposit|advance|pa|na)\b", after(m))
            )
        ):
            return None
        number = value(digits) if digits[0] != "." else 0.5
        rest = re.match(r" ([^\W\d_]+)", after(m))
        if UNITS[unit] in DATA["adjectives"] and rest and (rest[1].isupper() or is_foreign(rest[1])):
            number = 1 if rest[1].lower() not in NEAR["function"] else number
        # "13w na po" of a pregnancy.
        if unit == "w" and re.match(r"(?i) (?:na|pa|po|and|preg\w*|buntis)(?!\w)", after(m)):
            return f"{number_of(digits)} {plural('week', number)}"
        said = number_of(digits) if digits[0] != "." else f"point {spell(digits[1:])}"
        # A radio station: "DWBL 1242 kHz".
        if UNITS[unit] == "kilohertz" and re.fullmatch(r"\d{3,4}", digits):
            said = pairs(digits)
        stop = "." if unit[-1] == "." and self._ends(m) else ""
        return f"{'negative ' if minus else ''}{said} {plural(UNITS[unit], number)}{self._per(per)}{stop}"

    def _unit_range(self, m: re.Match[str]) -> str | None:
        one, first_unit, two, unit, per = m.groups()
        if first_unit and UNITS[first_unit] != UNITS[unit]:
            return None
        if len(unit) == 1 and unit.isalpha() and unit not in "mgLlVWh":
            return None
        word = "hanggang" if "hanggang" in m[0] else "to"
        stop = "." if unit[-1] == "." and self._ends(m) else ""
        return f"{number_of(one)} {word} {number_of(two)} {plural(UNITS[unit], 2)}{self._per(per)}{stop}"

    @staticmethod
    def _degrees(m: re.Match[str]) -> str:
        scale = "Fahrenheit" if m[3] and m[3] in "Ff" else "Celsius"
        said = ("negative " if m[1] else "") + number_of(m[2])
        return f"{said} {plural('degree', value(m[2]))} {scale}"

    @staticmethod
    def _points(version: str) -> str:
        return " point ".join(english(int(part)) if len(part) < 5 else spell(part) for part in version.split("."))

    def _code(self, m: re.Match[str]) -> str | None:
        letters, _, digits, ending = m.groups()
        low = letters.lower()
        if low + digits in CHAT or low in {"x", "ika", "pang", "alas", "ala"}:
            return None
        ahead = f"{letters} "
        long = len(digits) > 4 or digits[0] == "0"
        said = (
            groups(digits) if long and len(digits) > 1 else pairs(digits) if len(digits) > 2 else english(int(digits))
        )
        if letters in {"P", "Php", "PHP"} and digits[-1] == "0" and not ending:
            return None
        if len(digits) == 4 and digits[2:] == "00":
            said = english(int(digits))
        return f"{ahead}{said} {ending.strip('-')}".rstrip()

    def _kind(self, m: re.Match[str], rest: str, number: float) -> tuple[str, int]:
        """How the words after a number take it: "noun" for a Tagalog number with a linker, "plain" for one without,
        "" for an English number. Also how many letters of "na" the linker eats.
        """
        ahead = before(m)
        last = re.search(r"([^\W\d_]+)\W*$", ahead)
        last_low = last[1].lower() if last else ""
        found = re.match(r"(?:-|( na)?[ -]|)((?:[^\W\d_]|['’-](?=[^\W\d_]))+)", rest)
        glued = m[0].endswith("-") or rest[:1].isalpha()
        word = found[2] if found and (glued or rest[:1] in " -") else ""
        low = word.lower()
        # A name ahead: in the middle of a sentence, in capitals or an English one.
        name = re.search(r"(?:([^\s.!?:“\"]) |(?<!\w))([A-Z][\w-]*[a-zA-Z]) $", ahead)
        named = (
            bool(name)
            and name[2].lower() not in NEAR["function"] | NEAR["tagalog"] | {"may"}
            and (bool(name[1]) or name[2].isupper() or is_foreign(name[2]))
        )
        if (
            ENGLISH_LABEL.search(ahead)
            or re.match(r" ?[+=×÷]| [xX*] ?\d| (?:in|to|is to|of|by) \d", rest)
            or re.search(r"[+=×÷\[] ?$", ahead)
        ):
            return "", 0
        # The verse "17 Maghihintay ako".
        verse = r" [A-ZÑ][a-zñ]+ (?:ako|ka|siya|sila|kami|tayo|kayo|si)(?!\w)"
        if not ahead.strip() and low not in NEAR["function"] and re.match(verse, rest):
            return "plain", 0
        # A name with a number: "Star Circle Quest 2 runner up".
        beside = re.search(r"([a-z]+) $", ahead)
        english_beside = bool(beside) and (
            beside[1] in {"of", "the", "to", "for", "by"}
            or (is_foreign(beside[1]) and beside[1] not in NEAR["function"] | NEAR["tagalog"])
        )
        if (
            (named or english_beside)
            and not (found and found[1])
            and not is_native(low)
            and low not in NEAR["function"]
        ):
            return "", 0
        # "12, 6 o 3 buwan": the noun of the last number is the noun of all.
        if (listed := LISTED.match(rest)) and listed[1].lower() not in NEAR["function"]:
            return ("" if is_foreign(listed[1]) else "plain"), 0
        # The age in "Ben, 12, ng Maynila", and the flight "PR 102".
        if (rest[:1] == "," and re.search(r"(?<!\w)[A-Z][a-zñ]+, $", ahead)) or (
            number > 99 and not is_native(low) and re.search(r"(?<!\w)[A-Z]{2,4} $", ahead)
        ):
            return "", 0
        if LABEL.search(ahead) and (not is_native(low) or word[0].isupper() or ONE_LABEL.search(ahead)):
            return "plain", 0
        if found and found[1] and low in NEAR["pronouns"]:
            return ("plain" if number <= 10 and not named else ""), 0
        if not word or (low in NEAR["function"] and low != "mga"):
            partitive = re.match(r" (?:sa (?:kanila|mga|amin|atin|kanilang)|ang)(?!\w)", rest)
            english_ahead = is_foreign(last_low) and last_low not in NEAR["function"] | NEAR["tagalog"]
            if is_english(m) or named or (english_ahead and not partitive):
                return "", 0
            return ("plain" if number <= 10 or partitive else ""), 0
        # "5 patay" of a headline is "lima, patay".
        if low in NEAR["predicates"] and not found[1] and not re.search(r"(?i)(?<!\w)(?:ang|ng|mga) $", ahead):
            return "plain", 0
        if is_foreign(low) and not (found[1] and number <= 10):
            words = [low, *re.findall(r"[^\W\d_]+", rest[found.end() :])[:2]]
            many = any(w.endswith("s") for w in words) or low in NEAR["foreign"] or word[0].isupper()
            # "got 2 believe", but "ng 2 container".
            named = bool(last_low) and last_low not in NEAR["function"] and last_low not in NEAR["tagalog"]
            if many or named or number == 1 or number > 10 or is_english(m):
                return "", 0
        elif is_english(m) or (rest[:1].isalpha() and (word[0].isupper() or len(word) == 1)):
            return "", 0
        return "noun", 3 if found[1] else 0

    def _plain(self, m: re.Match[str]) -> str | tuple[str, int]:
        digits, na = m[1], m[2] or ""
        ahead, hyphen = before(m), "-" if m[0][-1] == "-" else ""
        if hyphen and re.match(r"[a-z]{3,}s(?!\w)", after(m)):
            hyphen = " "
        rest = na + after(m)
        size = len(digits)
        tail = f"{hyphen}{na}"
        if digits.isdigit():
            if hour := self._bare_hour(m, rest):
                return hour + tail
            counted = self._is_counted(rest)
            if digits == "101" and not counted:
                return "one oh one" + tail
            if size > 2 and SECRET.search(ahead) and not counted and not re.match(" (?:percent|[a-z]+s )", rest):
                return groups(digits) + tail
            if (
                (digits == "911" and not re.match(r" (?:na )?(?!tawag)[a-z]{4,}", rest))
                or (size in {3, 4} and (DIAL.search(ahead) or ROOM.search(ahead)))
                or (size in {4, 5} and SEND.search(ahead))
                or (size == 4 and ORDER.search(ahead) and not counted)
            ):
                return spell(digits) + tail
            if PAIRS.search(ahead) and size in {3, 4}:
                return pairs(digits) + tail
            if (
                (size > 4 and (CODE.search(ahead) or PAIRS.search(ahead)))
                or size > 9
                or (digits[0] == "0" and size > 1)
            ):
                if size == 2 and digits != "00":
                    return english(int(digits)) + tail
                return groups(digits) + tail
            if SPANISH_LABEL.search(ahead) and size < 3:
                return spanish(int(digits)) + tail
            word = re.match(r"(?: na)? ?([^\W\d_]+)", rest)
            priced = re.match(r" (?:lang|each|only|nego|po|per|last|isa|kada|bawat)(?!\w)", rest)
            counted = priced or (word and word[1].lower() in NEAR["counted"] and not PLAIN_YEAR.search(ahead))
            if (
                re.fullmatch(r"1[4-9]\d\d|20\d\d", digits)
                and not counted
                and (digits[2:] != "00" or PLAIN_YEAR.search(ahead))
            ):
                return pairs(digits) + tail
        number = value(digits)
        kind, eaten = self._kind(m, rest, number)
        # "Click 125", "Branch 217", "DWBL 1242": numbers of names are said by twos.
        if (
            not kind
            and re.fullmatch(r"\d\d?[1-9]\d|\d?\d0[1-9]", digits)
            and (
                ENGLISH_LABEL.search(ahead) or re.search(r"[^\s.!?:“\"] (?!P )[A-Z][\w-]* $|(?<!\w)[A-Z]{3,5} $", ahead)
            )
            and not re.match(r"(?: na)? [a-z]*(?:s|ng)(?!\w)(?<! ng)", rest)
        ):
            return pairs(digits) + tail
        if not kind or not number.is_integer() or "." in digits:
            return number_of(digits) + tail
        if kind == "noun":
            glue = " " if hyphen or not rest[:1].isspace() else ""
            return self._say(int(number), noun=True) + glue + (na if na and not eaten else "")
        return self._say(int(number)) + tail

    def _bare_hour(self, m: re.Match[str], rest: str) -> str | None:
        """The hour in "6:30 pm ba o 7 na?" and "gising ako ng 6", where no word says that it is one."""
        if not m[1].isdigit() or not 0 < int(m[1]) < 13 or not BARE_END.match(rest):
            return None
        sentence = re.split(r"[.!?;]\s", before(m))[-1]
        ahead = re.search(r"(?i)(?<!\w)(?:ng|nang|o|by|till?|until|hanggang|bago|mga|bandang|at|to) $", sentence)
        near = HOUR_NEAR if ahead and ahead[0].lower() in {"o ", "at ", "to ", "hanggang "} else HOUR_VERB
        known = re.search(r"(?i)(?<!\w)(?:mamayang|bukas ng|kaninang|uwian) $", sentence) or (
            rest.startswith(" na")
            and re.search(r"(?i)(?<!\w)(?:oras na(?: po| ba)?\?|(?:gabi|umaga|hapon|gising) na,?) $", before(m))
        )
        return self._clock(int(m[1]), 0) if known or (ahead and near.search(sentence[: ahead.start()])) else None

    def _roman(self, m: re.Match[str]) -> str | None:
        digits, ahead = m[1], before(m)
        if not digits:
            return None
        number = from_roman(digits)
        label = ROMAN_LABEL.search(ahead)
        if label:
            own = re.search(r"(?i)(?:kabanata|bahagi|artikulo|aklat|aralin|antas|pandaigdig|yunit) $", ahead)
            return self._say(number) if own else english(number)
        if KING.search(ahead) or (
            digits in {"II", "III", "IV"} and re.search(r"(?<!\w)[A-Z][a-zñ]+ [A-ZÑ][\w.ñ]*,? $", ahead)
        ):
            return f"the {english(number, nth=True)}"
        return english(number) if len(digits) > 1 and re.search(r"[A-Z][a-z]+ $", ahead) and digits != "XX" else None

    # ---- short forms ----

    @staticmethod
    def _ends(m: re.Match[str]) -> bool:
        """Whether the full stop at the end of a short form ends the sentence too."""
        return bool(re.match(r"\s*(?:$|\n|[A-Z“\"])", after(m)))

    @staticmethod
    def _saint_or_street(m: re.Match[str]) -> str | tuple[str, int] | None:
        name_ahead = re.search(r"(?:[A-Z][\w.]*|\d(?:st|nd|rd|th)) $", before(m))
        if re.match(r"\s?[A-Z][a-z]", after(m)) and not name_ahead:
            return "Saint" + ("" if after(m)[:1] == " " else " ")
        if not name_ahead:
            return None
        # With its space: what stands after "St." begins no sentence.
        if m[0][-1] == "." and re.match(r" [a-z\d]", after(m)):
            return "Street ", m.end() + 1
        return "Street" + ("." if m[0][-1] == "." and re.match(r"\s*(?:$|\n)", after(m)) else "")

    @staticmethod
    def _stopped(m: re.Match[str]) -> str | None:
        """Short forms of offices and addresses. Without a full stop only those that are no words."""
        word, rest = m[1], after(m)
        low = word.lower()
        stop = "." in m[0][len(word) :]
        number = re.match(r"\s?\d", rest)
        if not stop and low not in DATA["stopless"] and not (number and word in DATA["before_number"]):
            return None
        if low in {"max", "min", "art", "ch", "cor", "ref", "hal", "tal", "fig", "yr", "sched"} and stop and not rest:
            return None
        said = STOPS[word]
        if stop and re.match(r"\s*$", rest):
            return f"{said}."
        return said + (" " if re.match(r"\w|\(", rest) else "")

    @staticmethod
    def _chat(m: re.Match[str]) -> str | None:
        """A short form of chats. In capitals it may be a name: "DB", "TY"."""
        word, ahead = m[1], before(m)
        said = CHAT.get(word) or CHAT[word.lower()]
        if word.isupper() and len(word) < 5 and not re.search(r"\d", word):
            return None
        # "o d u" of a list of letters, and "r" and "u" of formulas.
        if len(word) == 1 and (word.isupper() or re.match(r"\W*(?:[A-Z=*]|[^\Wdkmnpqsu](?!\w))", after(m))):
            return None
        if word[0].isupper() and re.search(r"[^\s.!?:\"“'(-][ \"“'(]*$", ahead):
            return None
        if word == "q" and re.search(r"(?<!\w)(?:mo|nyo|ninyo|nya|niya|pag|kung|kapag|si) $", ahead):
            return "ako"
        return said[0].upper() + said[1:] if word[0].isupper() else said
