"""Swahili of Kenya and Tanzania: one to five and eight take the prefix of the noun, which stands before the number."""

import json
import re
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
# Short forms that are one only with a full stop, which ends no sentence; and one thing of what a unit counts.
STOPS, SINGLE = DATA["stops"], DATA["single"]
ENGLISH = DATA["english"]
# Words that tell what a number near them is.
NEAR = {kind: set(words) for kind, words in DATA["near"].items()}
# The class of each noun that its first letters do not tell: the prefix of its numbers.
NOUNS = {noun: kind for kind, nouns in DATA["nouns"].items() for noun in nouns}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1,200,000", "1.200.000", "126 000", "12", "7.5".
N = (
    r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d{1,3}(?:\.\d{3}){2,}(?![.\d])|[1-9]\d{0,2}(?: \d{3})+(?![\d-]| \d)"
    r"|\d+(?:\.\d+)?)"
)
DATE_END = r"(?![^\W_]|[.,:/]\d|-\d{1,2}(?!\d))"
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
# A date may stand after a dash: "leo--01/04/2011".
DATE_START = r"(?<![\w.,/])(?<![\d/]:)(?<!\d[-–])"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:hadi|mpaka|to)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³])"
MONEYS = "(?:" + longest_first(MONEY) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
BIG_WORDS = "(?:" + longest_first(word for word in BIG if len(word) > 2) + r")(?![^\W_])"
PER = r"(?:\s?/\s?([^\W\d_]+[23²³]?)(?!\w))?"
# "2,500/=" and "2,500/-".
SLASH = r"\s?/\s?(?:=|-(?!\d))=?"
MONTH = (
    rf"(?:(?i:{longest_first(name for name in MONTHS if len(name) > 3)}|mei|may)"
    rf"|{longest_first(form for name in MONTHS if len(name) == 3 for form in (name.capitalize(), name.upper()))})(?!\w)"
)
YEAR = r"(1\d{3}|20\d\d)(?![\w%]|[.,/-]\d)"
PART = r"(?i:asubuhi|alfajiri|mchana|alasiri|jioni|usiku|adhuhuri|[ap]\.m\.?|[ap]m)(?![^\W_])"
WESTERN = re.compile(r"(?i)[ap]\.?m\.?")
RACE = re.compile(r"(?i)(?<!\w)dakika (?:za )?$")
CLOCK = re.compile(r"(?i)(?<!\w)(?:saa|masaa|majira ya|at)[ :]*$")
WEEKDAY = re.compile(
    rf"(?<!\w)(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|Mon|Tue|Wed|Thu|Fri|Sat|Sun),? (?:the )?"
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)? {MONTH},? (?:\d{{4}},? )?(?:at )?)?$"
)
AT_END = re.compile(r"\s*(?:$|\n|[,.](?!\d))")
SEATS = re.compile(r"(?i)(?<!\w)(?:kiti|viti|siti|namba|nambari|chumba|ukurasa)(?!\w).{0,50}$")
AGED = re.compile(r"(?i)(?<!\w)(?:umri|miaka \d+)(?!\w)[^.!?\n]*(?<!\w)(?:zaidi|chini) ya $")
DAY_AHEAD = re.compile(r"(?i)(?<!\w)(?:leo|kesho|jana|kuanzia|tangu|hadi|mpaka|mnamo|juma\w+|ijumaa|alhamisi) $")
HOURS_AHEAD = re.compile(r"(?i)(?<!\w)masaa[ :]*$")
CODE = after_word(
    "code", r"(?:[^\w\n]|\s(?:ya|za|yangu|yako|yake|yetu|yenu|hii|ni|hizi|simu|kwa|kupitia|swali|siri)\b){0,5}$"
)
WRITE_TO = re.compile(r"(?i)(?<!\w)(?:tuma|neno|sms|andika|ujumbe)(?!\w)[^.!?\n]{0,40}(?<!\w)(?:kwenda|kwa) $")
DIAL = after_word("dial", r"(?:[^\w\n]|\s(?:ya|namba|nambari|simu|kwa|bure|dharura|au)\b|\s?\d{3,4}(?!\d)){0,5}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,50}$")
GOALS = re.compile(r"(?i)(?<!\w)(?:ma)?(?:bao|goli) $")
RATED = after_word("rated", r"(?!\w)[^.!?\n]{0,25}$")
PRESSURE = re.compile(r"(?i)(?:presha|shinikizo la damu|bp)[^.!?\n]{0,25}$")
ADDRESS = re.compile(
    r"(?i)(?<!\w)(?:kitalu|plot|nyumba|mtaa|block|kiwanja|shamba|jalada|kesi|barua|namba|nambari|na\.|no)\.? ?$"
)
HEAT = re.compile(r"(?i)(?<!\w)(?:joto|homa|baridi|nyuzi)(?!\w)[^.!?\n]{0,25}$")
PRICED = re.compile(
    r"(?i)(?<!\w)(?:bei|\w{1,3}nauzwa|nauza|mshahara|kodi|deni|mkopo|bajeti|gharama)(?!\w)[^.!?\n]{0,20}$"
)
DATED = re.compile(r"(?i)(?<!\w)(?:tarehe|tar|trh)[.:]? ?$")
ORDINAL = re.compile(r"(?i)(?:(?<!\w)([^\W\d_]+) )?(?<!\w)(?:wa|ya|la|cha|vya|za|pa|mwa) $")
SURA = r"(?:(?<![\w.:])([1-3]) ?)?"
BOOK = "(?:" + longest_first({*BOOKS, *BOOKS.values()}) + ")"
KINGS = after_word("kings", " $")
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})"
ROMAN_NEAR = after_word("roman", " (?:(?:kuu )?(?:ya|vya|la|cha|wa) )?(?:dunia )?$")
FRACTIONS = {(1, 2): "nusu", (1, 4): "robo", (3, 4): "robo tatu", (1, 3): "theluthi moja", (2, 3): "theluthi mbili"}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "toa")
    | dict.fromkeys("xX×*", "mara")
    | dict.fromkeys("÷/:", "gawanya kwa")
    | {"+": "jumlisha", "=": "ni sawa na", ">": "ni kubwa kuliko", "<": "ni ndogo kuliko"}
    | {"≥": "ni kubwa au sawa na", "≤": "ni ndogo au sawa na"}
)
# The numbers that change with the noun.
STEMS = {2: "wili", 3: "tatu", 4: "nne", 5: "tano", 8: "nane"}
ONES = {"wa": "mmoja", "mi": "mmoja", "vi": "kimoja", "u": "mmoja", "pa": "pamoja"}
# "Vyumba vya kulala 3": the word that joins two nouns shows the class of the first one.
JOINTS = {"vya": "vi", "za": ""}
# Verbs before a number: "wamefariki 3" counts who died, and "walifunga 3" counts something else.
VERB = re.compile(
    rf"(?!(?:{longest_first(NEAR['not_verbs'])})$)(?:h?a|ni|u|tu|m|wa)(?:me|li|na|ta|ka|ki|si|ku|ja)(?:[a-z]{{2,}}a|baki)|[ai]ka[a-z]{{3,}}"
)
SUBJECT = re.compile(
    rf"(?:wa|tu|m)(?:(?:me|li|na|ta|ki|ka)(?:sha|o|ku)?(?:{longest_first(NEAR['subjects'])}|[a-z]+(?:[^aeiou]|[iueo])wa)"
    r"|(?:li|na)o[a-z]{3,}|taka[a-z]*o[a-z]{2,}|lio|sio(?:[a-z]{3,})?)"
)
# The verb after a number has the prefix of what is counted: "5 havina maji", "3 yamefungwa".
CONCORD = re.compile(r"(?:ha)?(wa|vi|ya|zi|i|a|ki|u)(?:me|li|na|ta|ki|ka|ku|ja|si)(?=$|[a-z]{2})(?!wake|ume)")
COUNTED = re.compile(r"((?:ng['’])?[^\W\d_]+)(?: ((?:ng['’])?[^\W\d_]+))?:? \d[\d,]*(?![\d./:%])")
# "2naenda" is "tunaenda", and "wa2" is "watu".
WE = r"(?:(?:na|me|ta|li|ka|ki|ko|po|si|ja|wa|ku|m|sha|end|fany|ong|on|pig|pat|som|chek|kut|pend)\w*)"
PERIODS = {"month": "mwezi", "day": "siku", "night": "usiku", "person": "mtu", "year": "mwaka", "week": "wiki"}
# Short forms of days, in ranges and lists.
DAYS = {"Jtt": "Jumatatu", "Jtatu": "Jumatatu", "Jnn": "Jumanne", "Jnne": "Jumanne", "Jtn": "Jumatano"}
DAYS |= {"Jtano": "Jumatano", "Alh": "Alhamisi", "Ijm": "Ijumaa", "Iju": "Ijumaa", "Jms": "Jumamosi"}
DAYS |= {"Jmosi": "Jumamosi", "Jpl": "Jumapili", "Jpili": "Jumapili"}
TOWNS = "Dar es Salaam|Dodoma|Arusha|Mwanza|Morogoro|Zanzibar|Nairobi|Mombasa|Kisumu|Nakuru|Kampala"
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"
SITES = r"com|org|net|co|go|ac|or|info|tz|ke|ug|me|ly|tv|blog|blogspot"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 40]


def value(written: str) -> float:
    digits = re.sub("[, ]", "", written)
    return float(digits.replace(".", "") if digits.count(".") > 1 else digits)


def is_english(m: re.Match[str]) -> bool:
    """Whether the words around a place are English: "Posted by Juma at 18:38", "killing 19 passengers"."""
    ahead = before(m)
    if WEEKDAY.search(ahead):
        return True
    ahead = "" if AT_END.sub("", ahead) == "" else re.split(r"[.!?|;“”]\s|[\n“”\"]", ahead)[-1]
    rest = re.sub(r"^[.)] ", " ", m.string[m.end() : m.end() + 80])
    return has_english_words(
        ahead[-80:] + (m[0] if m[0][0].isupper() else ""), re.split(r"[.!?|;“”]\s|[\n“”\"]", rest)[0]
    )


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    words = [word for part in (ahead, rest) for word in re.findall(r"(?<![\w.@/'’])[^\W\d_]+(?![\w@]*[@.]\w)", part)]
    english = [word for word in words if word.lower() in NEAR["english"]]
    # Swahili words end in a vowel, and most have only open syllables.
    foreign = [word for word in words if word not in english and re.fullmatch(r"[a-z]{3,}[b-df-hj-np-tv-z]", word)]
    swahili = [
        word
        for word in words
        if word.lower() in NEAR["swahili"]
        or (word not in english and re.fullmatch(r"(?=[a-z]{3})(?:[b-df-hj-np-tv-z]{0,3}[aeiou]){2,}(?<!e)", word))
    ]
    if not swahili and len(words) < 9:
        return bool(english)
    return len(english) > 1 and len(english) + len(foreign) > 2 * len(swahili)


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def class_of(word: str) -> tuple[str, bool] | None:
    """The class of a noun or of a word that agrees with it, and whether it is one thing: ("vi", False) for "vitabu"."""
    if word in NOUNS:
        return NOUNS[word], False
    # "Kifuani" and "mjini" are places.
    if word.endswith("ni") and not word.startswith("wa"):
        return None
    for prefix, kind, one in (
        (r"w[aeo]\w{2}", "wa", False),
        (r"v[iy]\w{2}", "vi", False),
        (r"mi\w{2}", "mi", False),
        (r"ma\w{2}", "ma", False),
        (r"ya(?:me|na|li|si)\w{3}", "ma", False),
        (r"ki\w{2}|ch[aeou]\w", "vi", True),
        (r"m(?:w|u|[^aeiou])\w", "mi", True),
        (r"u\w{2}", "u", True),
    ):
        if re.match(prefix, word):
            return kind, one
    return None


def english(number: int, *, nth: bool = False) -> str:
    """A number in English."""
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


def english_number(written: str) -> str:
    whole, _, decimals = re.sub("[, ]", "", written).partition(".")
    if (
        len(whole) > 12
        or (len(whole) > 6 and whole[-3:] != "000" and "," not in written)
        or (whole[0] == "0" and len(whole) > 1)
    ):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    """The year "2016" is "twenty sixteen", and "2005" is "two thousand five"."""
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    rest = "hundred" if not tail else f"oh {english(tail)}" if tail < 10 else english(tail)
    return f"{english(int(year[:2]))} {rest}"


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        for what, by in self._all_steps():
            yield what, lambda m, by=by: self._as_written(m, by(m))

    @staticmethod
    def _as_written(m: re.Match[str], said: str | None) -> str | None:
        """The word of the writer in "500 mpaka 700"."""
        return said.replace(" hadi ", " mpaka ") if said and " mpaka " in m[0] else said

    def _all_steps(self) -> Iterable[Step]:
        yield from self._names()
        for what, by in self._short_forms():
            yield what, lambda m, by=by: None if is_english(m) else by(m)
        for what, by in self._phones():
            yield what, lambda m, by=by: self._in_english(by(m)) if is_english(m) else by(m)
        yield (
            START + rf"({N})(?:{DASH}({N}))?(?=[ -](?:[A-Z][a-z]+ )?(?i:{longest_first(NEAR['english_nouns'])})(?!\w))",
            lambda m: english_number(m[1]) + (f" to {english_number(m[2])}" if m[2] else ""),
        )
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._verses()
        yield from self._money_steps()
        yield from self._dates()
        yield from self._times()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        for what, by in self._words():
            yield what, lambda m, by=by: None if is_english(m) else by(m)

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "Na. 278" ends no sentence."""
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
                r"(?<![\w@])@[a-z_][\w.]*\w|"
                rf"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?!\w)"
            ),
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*|(?<!\w)\w+(?:&\w+=[\w%.-]*)+|(?i:face2face)", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "saa ishirini na nne siku saba"
        # "2023-04-11 20:26:35" of computers, which often sticks to the words around it.
        yield (
            (
                r"(?:(?<!\d)|(?<=:\d\d))((?:19|20)\d\d)-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{self._date(m, m[3], m[2], m[1])} saa {self._clock(m[4], m[5])}"
                + (f" na sekunde {self._say(m[6])}" if m[6] and int(m[6]) else "")
            ),
        )
        yield (
            r"(?i)(?<!\w)(covid|uviko|kovid|corona)\s?[-–]?\s?(\d\d)(?![\w%]|[.,/:]\d)",
            lambda m: f"{m[1]} {self._say(m[2])}",
        )
        yield r"(?<!\w)(?:Dr|Dk)\.?(?= (?:Congo|Kongo)(?!\w))", lambda _: "DR"
        yield r"(?<=[A-Za-z])_(\d+)(?!\w)", lambda m: f" {self._groups(m[1])}"
        # "MP3", "Core i5", "4K", "News24" and "Segwit2x" keep their English numbers.
        yield (
            rf"(?<![\w./@#-])({longest_first(NEAR['english_names'])}|i(?=[3579])|V(?=[68]|1[02]))-?(\d{{1,2}})(s?)(?![\w-]|[.,]\d)",
            lambda m: f"{m[1]} {english(int(m[2]))}{m[3]}",
        )
        yield (
            START + r"(\d)\s?(?:bdr?m?|br)/(\d(?:\.5)?)\s?(?:ba|bath|bth)(?!\w)",
            lambda m: f"{english(int(m[1]))} bedroom, {english_number(m[2])} bath",
        )
        yield START + r"(?:[48]K|[23]D)(?!\w)", lambda m: f"{english(int(m[0][0]))} {m[0][1]}"
        yield r"(?<=\w)  and  (?=[A-Z](?!\w))", lambda _: " and "
        yield (
            r"(?<![\w./@#-])([A-Z][a-z]{2,}[b-df-hj-np-tv-z])(\d{1,3})(x)?(?![\w-]|[.,:/]\d)",
            lambda m: (
                None
                if m[1] in MONEY or m[1] in UNITS or m[1] in STOPS or m[1] in SHORTS or m[1].lower() in MONTHS
                else f"{m[1]} {english(int(m[2]))}{' x' if m[3] else ''}"
            ),
        )

    def _short_forms(self) -> Iterable[Step]:
        """Short forms with stops or brackets, and digits for syllables."""
        yield rf"(?<![\w.])({longest_first(SHORTS)})(?![\w/])( (?=\d))?", self._stopped
        yield (
            rf"(?<![\w.@/&'’-])({longest_first(TITLES)})(\.| (?=\S)|(?=[\"“(]))(?=\s?[A-Z\"“(])(?![-/&'’])",
            lambda m: (
                (
                    "Mlima"
                    if m[1] == "Mt" and re.match(r"\s?(?:Kili|Kenya|Meru|Elgon|Everest)", after(m))
                    else TITLES[m[1]]
                )
                + (" " if after(m)[:1].isalpha() else "")
            ),
        )
        yield (
            (
                r"(?<!\w)(?:N[ao]|Nam|NA|NO|no|na)\.\s?(?=[A-Z]{0,3}[-/. ]?\d)|(?<!\w)(?:No|NO|no) ?(?=\d)"
                r"|(?<![\w&])#\s?(?=\d)|№\s?"
            ),
            lambda m: "Namba " if m[0][0] == "N" and not before(m).strip() else "namba ",
        )
        yield (
            rf"(?<![\w.@/&'’-])({longest_first(STOPS)})(?:\.\s?(?=[\w(])|\.(?=\s?[:/])|(?=\s?:)|(?=\s?[+\d]))",
            lambda m: (
                None
                if not m[0].rstrip().endswith(".") and m[1].lower() not in NEAR["stopless"]
                else STOPS[m[1]] + (" " if re.match(r"\w|\(|\+", after(m)) else "")
            ),
        )
        yield r"(?<!\w)([Nn])o\.?(?= (?:yangu|yake|yako|yetu|yao|yenu|ya|mpya|gani|hii)(?!\w))", lambda m: f"{m[1]}amba"
        day = "(?:" + longest_first(DAYS) + r"|Juma\w+|Alhamisi|Ijumaa)(?!\w)"
        yield (
            rf"(?<!\w){day}(?:\s?[-–]\s?{day}|(?:(?:, ?|/| na ){day})+)",
            lambda m: re.sub(
                r"\w+", lambda d: DAYS.get(d[0], d[0]), re.sub(r"\s?[-–]\s?", " hadi ", m[0]).replace("/", ", ")
            ),
        )
        yield (
            rf"(?<!\w)(?:Std|STD|std)\.? ?(\d)(?:{DASH}(\d))?(?!\w)",
            lambda m: f"darasa la {self._nth(m[1])}" + (f" hadi {self._nth(m[2])}" if m[2] else ""),
        )
        # Digits for syllables: "2naenda", "wa2", "J5".
        yield (
            rf"(?<![\w.,/@-])2({WE})(?![\w@])",
            lambda m: f"{'tu' if before(m).strip() else 'Tu'}{m[1]}",
        )
        yield (
            r"(?<![\w@#./-])([A-Za-z]?[a-z]{0,6}[aeiou]|[mM])2([a-z]{2,}|)(?![\w@/])",
            # "Kipimo2" and "siku2" have a number.
            lambda m: (
                f"{m[1]}tu{m[2]}"
                if m[2]
                or (len(m[1]) < 4 and m[1].lower() not in NOUNS and not re.search(r"\d ?(?:sq\.? ?)?$", before(m)))
                else None
            ),
        )
        yield (
            rf"(?i)(?<![\w.@/&'’#-])({longest_first(word for word in CHAT if re.search('[0-9]', word))})(?![\w@&'’/-])",
            self._chat,
        )

    def _phones(self) -> Iterable[Step]:
        # "*150*00#" of telephone companies.
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "nyota", "#": "reli"}.get(part) or self._spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield r"(?<![\w.,])0\d{2,}(?:\.\d{3,})+(?!\w)", lambda m: self._groups(m[0])
        yield r"(ISBN(?:-1[03])?\W{1,2})(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield (
            r"(?<![\w.,/+-])\+\s?(\d{1,3})[ -]?((?:\(0\))?\(?\d[\d ()-]{2,13}\d)(?!\w)",
            lambda m: self._abroad(m[1], m[2].replace("(0)", "")),
        )
        yield (
            (
                r"(?<![\w.,/-])(\+?)\(?(0[1-9]\d{1,2}\)?[- ]?\d{3}[- ]?\d{3}|0[1-9]\d\)?[- ]?\d{3}[- ]?\d{4}"
                r"|0[1-9]\d{2}[- ]\d{2}[- ]?\d{2}[- ]?\d{2}|(?:255|254|256)\d{9})(?!\w|[.,-]\d)"
            ),
            lambda m: ("jumlisha " if m[1] else "") + self._groups(m[2]),
        )
        yield START + r"(?<!\d )\d{4}(?: \d{4}){3}(?! \d)" + END, lambda m: self._groups(m[0])
        yield rf"(?:(?<=^)|(?<=\n)|(?<=, ))\d{{5}}(?= (?:{TOWNS})(?!\w))", lambda m: self._spell(m[0])
        yield START + r"(?:0?[18]|1[38])00[- ]\d{3}[- ]\d{3}" + END, lambda m: self._groups(m[0])
        yield (
            START + r"\d{3,}(?:[- ]\d{3,}){2,}" + END,
            lambda m: self._groups(m[0]) if "-" in m[0] or CODE.search(before(m)) else None,
        )

    def _english(self) -> Iterable[Step]:
        """Numbers of English sentences, which stand on many Swahili pages."""

        def date(day: str, month: str, year: str | None) -> str | None:
            if not is_date(day, "1"):
                return None
            name = ENGLISH["months"][MONTHS[month.lower()] - 1]
            return f"{name} {english(int(day), nth=True)}" + (f", {english_year(year)}" if year else "")

        def clock(m: re.Match[str]) -> str:
            minutes = "" if m[2] == "00" else f" {'oh ' if m[2][0] == '0' else ''}{english(int(m[2]))}"
            return english(int(m[1])) + minutes + (f" {m[3].upper()}" if m[3] else "")

        yield r"(?<!\w)[Nn]o\.? ?(?=\d)", lambda m: f"{m[0][0]}umber "
        year = r"(?:,? ?(1[5-9]\d\d|20\d\d))?(?![\w:/]|[.,]\d)"
        yield rf"(?<!\w)({MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?{year}", lambda m: date(m[2], m[1], m[3])
        yield START + rf"(\d{{1,2}})(?:st|nd|rd|th)? ({MONTH})\.?{year}", lambda m: date(m[1], m[2], m[3])
        yield START + r"(\d{1,2}):([0-5]\d)(?: ?([AaPp][Mm]))?" + END, clock
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?({N})(?: (million|billion|thousand))?(?![\w/-]|[.,]\d)",
            lambda m: " ".join(filter(None, [english_number(m[2]), m[3], ENGLISH["money"][m[1]]])),
        )
        yield START + r"(\d{1,4})(?i:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield (
            START + r"(\d{1,2})/(\d{1,2})/(\d{4})" + END,
            lambda m: date(m[1], ENGLISH["months"][int(m[2]) - 1], m[3]) if is_date(m[1], m[2]) else None,
        )
        yield START + r"(1[5-9]\d\d|20\d\d)(?!\w|[.,]\d)", lambda m: english_year(m[1])
        yield (
            rf"(?:{START}|(?<=\dx))({N})(?:{DASH}({N}))?(?:\s?({longest_first(ENGLISH['units'])})(?!\w))?(?![\d/]|[.,:]\d)",
            lambda m: (
                english_number(m[1])
                + (f" to {english_number(m[2])}" if m[2] else "")
                + (f" {ENGLISH['units'][m[3]]}" if m[3] else "")
            ),
        )
        # "RB21S", "Thanks14Thanked".
        yield r"(?<=[A-Za-z])-?(\d{1,4})(?!\d|[.,:/]\d)", lambda m: f" {english(int(m[1]))}"

    def _verses(self) -> Iterable[Step]:
        """The Bible: "1 Yoh 4:1-21"."""

        def verse(m: re.Match[str]) -> str:
            first, book, chapter, one, last, more = m.groups()
            said = BOOKS.get(book.capitalize(), book)
            if first:
                said = f"{said} {'wa' if said.startswith('Wa') else 'ya'} {self._nth(first)}"
            return (
                f"{said} sura ya {self._nth(chapter)} aya ya {self._nth(one)}"
                + (f" hadi {self._say(last)}" if last else "")
                + "".join(
                    f"{', ' if part[0] in '.,' else ' hadi '}{self._say(part[1:])}"
                    for part in re.findall(r"[.,–-]\d+", more or "")
                )
            )

        yield (
            (
                rf"{SURA}(?<![^\W\d_])((?i:{BOOK}))[.:]? ?(\d{{1,3}}) ?: ?(\d{{1,3}})(?:{DASH}(\d{{1,3}}))?"
                r"((?:[.,–-]\d{1,3})*)(?![\d:])"
            ),
            verse,
        )
        # "(69:12)" where a holy book is quoted, "(Al-Baqara 2:255)".
        yield (
            (
                r"(?i:(?<=[(\[])|(?<=quran )|(?<=qur['’]an )|(?<=[qk]urani )|(?<=biblia )|(?<=\bA\w-\w{4} )"
                r"|(?<=\d, na pia )|(?<=\d; )"
                r"|(?<=\bA\w-\w{5} )|(?<=\bA\w-\w{6} ))(\d{1,3}) ?: ?(\d{1,3})(?:[-–](\d{1,3}))?(?![\w:])"
            ),
            lambda m: (
                f"sura ya {self._nth(m[1])} aya ya {self._nth(m[2])}" + (f" hadi {self._say(m[3])}" if m[3] else "")
                if NEAR["holy"].intersection(
                    re.findall(r"\w+", m.string[max(0, m.start() - 300) : m.end() + 200].lower())
                )
                else None
            ),
        )
        yield (
            rf"(?<![\w.:])([1-3]) ?({BOOK})(?!\w)",
            lambda m: (
                None
                if (said := BOOKS.get(m[2], m[2]))[0:2] not in {"Wa", "Yo", "Pe", "Ti", "Sa", "Ma"}
                else f"{said} {'wa' if said.startswith('Wa') else 'ya'} {self._nth(m[1])}"
            ),
        )

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        slash = rf"(?:{SLASH})?"
        # "$ 3,13" of translated pages.
        yield (
            rf"(?<!\w)({MONEYS})\s?(\d+),(\d\d)(?![\w/]|[.,]\d)",
            lambda m: self._money(f"{m[2]}.{m[3]}", m[1]),
        )
        yield (
            rf"{START}({N}){SLASH}{DASH}({N}){SLASH}",
            lambda m: f"shilingi {self._number(m[1])} hadi {self._number(m[2])}",
        )
        # "Sh milioni 32 - 40", "dola milioni 3.5".
        yield (
            rf"(?<!\w)({MONEYS})\s?(?=(?i:{BIG_WORDS})(?!\w))",
            lambda m: f"{MONEY[m[1]]} ",
        )
        yield (
            rf"(?<!\w)({MONEYS})\s?({N}){big}{slash}(?:{TO})(?:{MONEYS})?\s?({N}){big}{slash}{PER}(?!\d)",
            lambda m: (
                f"{MONEY[m[1]]} {self._amount(m[2], m[3] or (m[5] if value(m[2]) < 1000 else None))}"
                f" hadi {self._amount(m[4], m[5])}{self._per(m[6])}"
            ),
        )
        yield (
            rf"(?<!\w)(-\s?)?({MONEYS})\s?(-)?({N}){big}{slash}((?:\s?/\s?[^\W\d_]+(?!\w))*)",
            lambda m: (
                self._money(m[4], m[2], m[5], minus=bool(m[1] or m[3]))
                + "".join(map(self._per, re.findall(r"\w+", m[6])))
            ),
        )
        yield (
            rf"{START}({N}){big}(?:{slash}\s?({MONEYS})(?!\w)|{SLASH}){slash}{PER}",
            lambda m: (
                (
                    self._amount(m[1], m[2])
                    if re.search(rf"(?:[Ss]hill?ingi|{BIG_WORDS}) $", before(m))
                    else self._money(m[1], m[3] or "Sh", m[2])
                )
                + self._per(m[4])
            ),
        )
        # "Kinauzwa 8m".
        yield (
            rf"{START}({N})\s?(m|M)(?![\w²³/])",
            lambda m: self._amount(m[1], m[2]) if PRICED.search(before(m)) else None,
        )
        yield (
            r"(?<![\w.])(?:[TK][Ss]hs?|K?SHS?|Shs?)(?![\w/]|\.[A-Z])(?:\.(?=\s?[a-z]))?(?=\.?\s?[a-z(:,.]|$)",
            lambda _: "shilingi",
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"(?<!\w)({MONTH}){DASH}({MONTH})",
            lambda m: f"{self._month(m[1])} hadi {self._month(m[2])}",
        )
        yield (
            START
            + rf"(\d{{1,2}})(?:[/.](\d{{1,2}}))?(?:[/.]\d{{4}})?{DASH}(\d{{1,2}})[/.](\d{{1,2}})[/.](\d{{4}})"
            + END,
            self._date_range,
        )
        yield (
            DATE_START + r"(\d{1,2})( ?[/.-] ?)(\d{1,2})\2(\d{4}|\d\d)" + DATE_END,
            lambda m: self._date(m, m[1], m[3], m[4]),
        )
        yield START + r"(\d{4})([/.-])(\d{1,2})\2(\d{1,2})" + END, lambda m: self._date(m, m[4], m[3], m[1])
        yield (
            START + r"(?!(?:19|20)\d\d/)(\d{1,4})/((?:19|20)\d\d)" + END,
            lambda m: (
                f"{self.language.months[int(m[1]) - 1]} {self._say(m[2])}"
                if is_date("1", m[1]) and not ADDRESS.search(before(m))
                else f"{self._say(m[1])} ya mwaka {self._say(m[2])}"
            ),
        )
        # "Tarehe 27.12", "31.12: likizo", "27/12 - 31/12".
        yield (
            START + rf"(\d{{1,2}})([/.])(0?[1-9]|1[0-2]){TO}(\d{{1,2}})\2(0?[1-9]|1[0-2])" + END,
            lambda m: (
                self._date_pair(m)
                if DATED.search(before(m)) or (m[2] == "/" and max(int(m[1]), int(m[4])) > 12)
                else None
            ),
        )
        yield (
            START + r"(\d{1,2})\.(0?[1-9]|1[0-2])(?![^\W_]|[.,:/-]\d|\s?%)\.?(?=(.?))",
            lambda m: (
                (self._date(m, m[1], m[2]) or "")
                + ("." if m[0][-1] == "." and not re.match(" [a-z]", after(m)) else "")
                if is_date(m[1], m[2])
                and (
                    DATED.search(before(m))
                    or (
                        re.search(r"(?:^|\n)\s*$", before(m))
                        and len(m[2]) == 2
                        and re.match(r"\s?: ?[^\W\d]", after(m))
                    )
                )
                else None
            ),
        )
        yield r"(?<=mwaka )['’](?=\d\d(?!\w))", lambda _: ""
        yield r"(?<=\d )(BK|KK)(?!\w)", lambda m: "baada ya Kristo" if m[1] == "BK" else "kabla ya Kristo"
        # "9 Aprili 2018", "14 August,2011", "20 Jan", "3-5 Juni".
        yield (
            START + rf"(\d{{1,2}})(?:(?:{DASH}|\s(?:hadi|mpaka)\s)(\d{{1,2}})|st|nd|rd|th)?[ .-]*({MONTH})"
            rf"(?:\.(?=\s?[\da-z]))?(?:[ ,.-]{{1,2}}{YEAR})?",
            lambda m: (
                f"{self._day(m[1], m[2])} {self._month(m[3])}" + (f" {self._say(m[4])}" if m[4] else "")
                if is_date(m[1], "1")
                else None
            ),
        )
        # "Machi 14,2014", "Novemba 5", "Januari 3-7".
        yield (
            (
                rf"(?<![\w-])({MONTH})\.?,?[ -](\d{{1,2}})(?:st|nd|rd|th)?(?:{TO}(\d{{1,2}})(?![\w:/.]))?"
                rf"(?:(,\s?|[ -]| mwaka ){YEAR})?(?![\w%/:]|[.,-]\d)"
            ),
            self._month_first,
        )
        yield (
            rf"(?<!\w)({longest_first({name.capitalize() for name in MONTHS} - {'May', 'March'})})\.?(?=,? \d)",
            lambda m: self._month(m[1]),
        )
        yield r"(?i)(?<=tarehe )1(?!\w|[.,:/-]\d)", lambda _: "mosi"
        yield (
            START + r"(\d{1,2})/(\d{1,2})" + END,
            lambda m: self._date(m, m[1], m[2]) if DATED.search(before(m)) else None,
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + rf"(\d{{1,2}})(?:[:.](\d\d))?\s?({PART})?{TO}(saa )?(\d{{1,2}})(?:[:.](\d\d))?\s?({PART})?"
            r"(?![\d:%]|[.,]\d|[^\W_])",
            self._time_range,
        )
        # "Dakika 3:48.68" of a race.
        yield (
            START + r"(\d{1,2}):([0-5]\d)(\.\d{1,3})?(?!\w|[.,:]\d)",
            lambda m: (
                f"{'' if RACE.search(before(m)) else 'dakika '}{self._say(m[1])}, sekunde "
                + self._number(m[2].removeprefix("0") + (m[3] or ""))
                if m[3] or RACE.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d{{1,2}}):([0-5]\d):([0-5]\d)(?:\s?({PART})|{END})",
            lambda m: (
                f"{self._hour_word(m)}{self._clock(m[1], m[2], m[4])} na sekunde {self._say(m[3])}"
                if int(m[1]) < 25
                else None
            ),
        )
        yield START + rf"(\d{{1,2}})([:.])([0-5]\d)(?:\s?({PART}))?(?![\d:%]|[.,]\d|[^\W_])", self._time
        yield (
            START + rf"(\d{{1,2}})\s?({PART})",
            # "Vidonge 2 asubuhi" are no hours.
            lambda m: (
                f"{self._hour_word(m)}{self._clock(m[1], None, m[2])}"
                if int(m[1]) <= 24
                and (WESTERN.fullmatch(m[2]) or CLOCK.search(before(m)) or DAY_AHEAD.search(before(m)))
                else None
            ),
        )
        yield (
            START + r"([012]\d)([0-5]\d)\s?(?:hrs|HRS|Hrs)(?!\w)",
            lambda m: f"{self._hour_word(m)}{self._clock(m[1], m[2])}",
        )
        yield (
            START + r"(\d{1,2}) ?(?:hrs?|h) ?(\d{1,2}) ?(?:mins?|m)(?!\w)",
            lambda m: f"saa {self._say(m[1])} na dakika {self._say(m[2])}",
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, marks, seasons, and what else has a slash or a colon."""
        yield (
            rf"(?<![\w.,/-])(?:(\d+)[ -])?(?:(\d)/(\d)|([½¼¾⅓⅔]))\s?({UNIT})",
            lambda m: (
                (f"{UNITS[m[5]]} {self._say(m[1])} na " if m[1] else "")
                + self._fraction(*(FRACTION_SIGNS[m[4]] if m[4] else (int(m[2]), int(m[3]))))
                + ("" if m[1] else f" {UNITS[m[5]]}")
                if m[4] or m[2] < m[3]
                else None
            ),
        )
        yield (
            START + r"(\d+)[ -](\d)/(\d)" + END,
            lambda m: f"{self._counted(m, m[1])} na {self._fraction(int(m[2]), int(m[3]))}" if m[2] < m[3] else None,
        )
        yield (
            START + r"(\d+)?\s?([½¼¾⅓⅔])",
            lambda m: (f"{self._counted(m, m[1])} na " if m[1] else "") + self._fraction(*FRACTION_SIGNS[m[2]]),
        )
        yield (
            START + r"((?:19|20)\d\d)/((?:19|20)?\d\d)" + END,
            lambda m: f"{self._say(m[1])}, {self._spell(m[2]) if m[2][0] == '0' else self._say(m[2])}",
        )
        yield r"(?<!\w)Q([1-4])[ /-]?(?=(?:19|20)\d\d(?!\d))", lambda m: f"robo ya {self._nth(m[1])} ya "
        yield START + r"(\d{1,3})/(\d{1,3})" + END, self._slash
        yield START + r"(\d{1,3}(?:\.\d)?)/(5|10)" + END, lambda m: f"{self._number(m[1])} kati ya {self._say(m[2])}"
        yield START + r"1 ?: ?(\d{1,3}(?:[, ]\d{3})+)" + END, lambda m: f"moja kwa {self._number(m[1])}"
        yield START + r"(\d{1,3})(?::| : )(\d{1,3})((?: ?: ?\d{1,3})*)" + END, self._ratio
        yield (
            START + r"(\d+)-?(?i:st|nd|rd|th)(?!\w)",
            lambda m: english(int(m[1]), nth=True) if len(m[1]) < 5 else None,
        )
        yield (
            START + r"(\d{2}|\d{4})['’]?s(?!\w)",
            lambda m: (
                None
                if m[1][-1] != "0"
                else ("" if re.search(r"(?i)miaka ya $", before(m)) else "miaka ya ") + self._say(m[1])
            ),
        )
        yield rf"(?<![\w.])({ROMAN})(?![\w'’&]|\.\w|-\w)", self._roman

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±|[~≈])\s?(?=\d)", lambda _: "takriban "
        yield r"(?<=\d) ?(=) ?(?=[\w-])|(?<=[\w)]) (=) (?=[\w-])", lambda _: f" {SUMS['=']} "
        yield (
            (
                r"(?<=\d) ?([-−–+xX×*÷/:]) ?(?=\d+(?:\.\d+)?(?: ?[-−–+xX×*÷/] ?\d+(?:\.\d+)?)* ?=)"
                r"|(?<=\d) ?([+×÷]) ?(?=\d)"
            ),
            lambda m: f" {SUMS[m[1] or m[2]]} ",
        )
        # "2x haraka", "2× haraka".
        yield (
            START + r"(\d{1,2})(?:x| ?×)(?![\w/,-]| ?\d| [A-Z])",
            lambda m: None if re.search(r"(?<!\w)[A-Z]\w+ $", before(m)) else f"mara {self._say(m[1])}",
        )
        # "3 x 4 m", "120x160cm".
        yield (
            (
                rf"(?<![\w.,])(\d+(?:\.\d+)?)\s?({UNIT})?\s?[xX×*]\s?(\d+(?:\.\d+)?)"
                rf"(?:\s?({UNIT}))?(?:\s?[xX×*]\s?(\d+(?:\.\d+)?)(?:\s?({UNIT}))?)?(?![\d.]*\d)"
            ),
            self._size,
        )
        yield r"(?<=x\d, )x(?=\d{1,3}(?!\w))|(?<=\d na )x(?=\d{1,3}(?!\w))", lambda _: "mara "
        # "300,000 x 6", "kwa mwezi x 6".
        yield r"(?<=\d,\d{3}) ?[xX×*] ?(?=\d)|(?<=[^\W\d_])(?: ?×| [xX]) ?(?=\d{1,2}(?!\w))", lambda _: " mara "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers."""
        yield r"(?<!\w)[vV]\.? ?(\d+(?:\.\d+)+)(?!\w)", lambda m: f"toleo {self._points(m[1])}"
        yield START + r"\d+(?:\.\d+){2,}(?!\w)", lambda m: self._points(m[0]) if not re.fullmatch(N, m[0]) else None
        # "4-2-3-1" of football.
        yield START + r"\d(?:-\d){2,3}" + END, lambda m: self._spell(re.sub(r"\D", "", m[0]))
        yield (
            rf"(?<!\w)((?i:{longest_first(NEAR['form'])})) (\d{{1,2}})(?:{DASH}(\d{{1,2}}))?(?!\w|[.,:/-]\d)",
            lambda m: (
                f"{m[1]} {english(int(m[2]))}" + (f" to {english(int(m[3]))}" if m[3] else "")
                if m[1][0].isupper() or m[1] == "form"
                else None
            ),
        )
        # A number of a school or a company: "S.1234/0056/2019".
        yield (
            r"(?<![\w.])([A-Z]{1,4})[./-]?(\d+(?:/\d+)+)(?![\w/])",
            lambda m: f"{m[1]} " + ", ".join(self._number(part) for part in m[2].split("/")),
        )
        # The plate of a car: "KCA 123A", "T 456 ABC".
        yield (
            r"(?<!\w)(K[A-Z]{2}|T|U[A-Z]{2}) ?(\d{3}) ?([A-Z]|[A-Z]{3})(?!\w)",
            lambda m: f"{m[1]} {self._spell(m[2])} {m[3]}",
        )
        yield (
            r"(?<![\w./@#])([A-Za-z]{1,12})(-| (?=\d+\b)|)(\d{1,14})([A-Z]{1,2}(?!\w)|)(?![^\W_]|[.,:/]\d)",
            self._code,
        )
        yield START + r"(\d{1,2})([DGPABCEFSHNR]|(?<=[248])K)(?![\w²])", self._lettered

    def _numbers(self) -> Iterable[Step]:
        yield START + r'(\d\d)["”″](?=[A-Z])', lambda m: f"inchi {self._say(m[1])} "
        yield (
            START + r"(\d)['’′] ?(\d{1,2})(?:[\"”″]|'')?(?!\w)",
            lambda m: f"futi {self._say(m[1])} na inchi {self._say(m[2])}",
        )
        yield rf"{START}({N})\s?(?:°|º|˚)?\s?([CcFf])(?!\w)", self._heat
        yield (
            rf"{START}({N})\s?°?{TO}(?={N}\s?(?:°\s?[CF]|℃))(({N})\s?(?:°\s?([CF])|℃))(?!\w)",
            lambda m: (
                f"nyuzi joto {self._number(m[1])} hadi {self._number(m[3])}"
                f" za {'Farenhaiti' if m[4] == 'F' else 'Selsiasi'}"
            ),
        )
        yield rf"(?<![\w.,/])([-−]\s?)?({N})\s?(?:(?:°|º|˚)\s?([CcFf])|℃)(?!\w)", self._degrees
        yield rf"(?<![\w.,/)])(?<!\d )([-−])({N})([CF])(?!\w)", self._degrees
        yield rf"{START}({N})\s?%?{TO}({N})\s?%", self._percent_range
        yield rf"(?:(?<![\w.,/])|(?<=\d-))([-−])?({N})\s?(?:%|‰)", self._percent
        # "50MB/s", "80 km/h", "5kg", "-3 m".
        yield (
            rf"{START}({N})\s?({UNIT})?{TO}({N})\s?({UNIT}){PER}",
            self._unit_range,
        )
        yield rf"(?:(?<![\w.,/:])(?<!\d )|(?<=[A-Za-z]/))([-−](?=\d))?({N})(\s?)({UNIT}){PER}", self._unit
        # "128GB/8GB", "3G/4G".
        yield r"(?<=[A-Z])/(?=\d)", lambda m: ", " if re.search(r"\d ?[A-Z]{1,2}$", before(m)) else None
        yield (
            rf"(?<!\w)({longest_first(unit for unit in UNITS if unit[0].isalpha())})\.? ?(?:(1)(?![\w.,/-])|(?=\d))",
            self._unit_first,
        )
        yield (
            rf"{START}({N}){TO}({N})(?:\s?({BIGS}))?(?![\w%]|[.,:/-]\d)",
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._counted(m, m[1])} na zaidi"
        yield rf"(?<![\w.,/:])(?<!\d )[-−]({N})(?!\w)", lambda m: f"hasi {self._number(m[1])}"
        yield r"(?<!\w)(?:mil|mln|bil|bn)\.? ?(?=\d)", lambda m: "bilioni " if m[0][0] == "b" else "milioni "
        yield rf"(?<![\w.,])({N})(?:\s?({BIG_WORDS})(?!\s?\d)|(k|K|M|mil|mln|m(?= )|bn)(?!\w))?", self._plain
        yield r"(?<=\d)/(?=\d)", lambda _: " kwa "
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)\.(?=\d)", lambda _: " nukta "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])

    def _signs(self) -> Iterable[Step]:
        yield r"(?<=\d)\((?=\w)", lambda _: " ("
        yield r"(?<=\d)-(?=[a-z]{3})", lambda _: " "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "zaidi ya "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "chini ya "
        yield r"[≥≤]\s?(?=\d)", lambda m: "kuanzia " if m[0][0] == "≥" else "hadi "
        yield rf"(?<=\s)@\s?(?=\d|{MONEYS})", lambda _: "kwa "
        yield r"(?<=\s)\+(?=\s\w)", lambda m: "jumlisha" if re.search(r"\d[^\n]{0,25}$", before(m)) else "na"
        yield r"(?<![\w+])\+\s?(?=\d)", lambda _: "jumlisha "
        # "3 kg / 1 sq. m".
        yield r"(?<=[a-z]) / (?=\d)", lambda m: " kwa " if re.search(r"\d ?[a-z]{1,3}$", before(m)) else None
        yield (
            r"(?:(?<=[a-z\d])/|(?<=\d) per )(kg|kilo|siku|mwezi|mtu|saa|mwaka|day|month|night|person|week|year)(?!\w)",
            lambda m: self._per(m[1]),
        )
        # "12k p.m" is per month.
        yield r"(?<=[\dk=-]) ?p\.?m\.?(?!\w)", lambda _: " kwa mwezi"

    def _words(self) -> Iterable[Step]:
        # Only known words: a pattern for "ckuji" and "xana" would hit "exercise" and "backpage".
        yield rf"(?<![\w.@/&'’#-])(?<!\w )c(?= (?:{longest_first(NEAR['si_next'])})(?!\w))", lambda _: "si"
        yield rf"(?<![\w.@/&'’#-])({longest_first(CHAT)})(?![\w@&'’/]|[.-]\w)", self._chat
        yield rf"(?i)(?<![\w.@/&'’#-])({longest_first(CHAT)})(?![\w@&'’/]|[.-]\w)", self._chat

    # ---- numbers in words ----

    def _in_english(self, said: str | None) -> str | None:
        """The digits of a phone number in an English sentence."""
        if not said:
            return said
        words = {self.count(digit): english(digit) for digit in range(10)} | {"jumlisha": "plus"}
        return re.sub(r"[^\W\d_]+", lambda word: words.get(word[0], word[0]), said)

    def _say(self, digits: str | int, kind: str = "") -> str:
        """A number for a noun of a class: "ishirini na mbili", "ishirini na wawili".

        Unicode's table has commas and no "laki", and it leaves out the "na" of "elfu mbili na tano".
        """
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        parts, rest = [], number
        for name, size in (
            ("trilioni", 10**12),
            ("bilioni", 10**9),
            ("milioni", 10**6),
            ("laki", 10**5),
            ("elfu", 1000),
        ):
            if rest >= size:
                parts.append((name, self._say(rest // size)))
                rest %= size
        # "Elfu ishirini na tano" is 25,000, so 20,005 turns the thousands around.
        turned = parts and parts[-1][0] == "elfu" and 0 < rest < 10 and number // 1000 % 100 in range(20, 100, 10)
        said = [f"{many} {name}" if turned and name == "elfu" else f"{name} {many}" for name, many in parts]
        last_is_short = not rest or rest < 100 or rest % 100 == 0
        if rest or not parts:
            said.append(self._hundreds(rest, kind))
        return " ".join(said[:-1]) + ((" na " if last_is_short else " ") if len(said) > 1 else "") + said[-1]

    def _hundreds(self, number: int, kind: str) -> str:
        """A number under a thousand: "mia moja na hamsini", but "mia moja hamsini na mbili"."""
        if number >= 100:
            rest = number % 100
            joint = " na " if rest <= 10 or rest % 10 == 0 else " "
            return f"{self.count(number // 100 * 100)}" + (f"{joint}{self._hundreds(rest, kind)}" if rest else "")
        ones = number % 10
        said = self.count(number)
        if ones == 1 and kind in ONES:
            return said.removesuffix(self.count(1)) + ONES[kind]
        if ones in STEMS and kind in {"wa", "mi", "vi", "ma", "pa"}:
            return said.removesuffix(self.count(ones)) + kind + STEMS[ones]
        return said

    def _spell(self, digits: str) -> str:
        return " ".join(self.count(int(digit)) for digit in digits)

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three or four."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            first = 4 if digits[0] == "0" and len(digits) == 10 else 3
            parts = [digits[:first], digits[first:]]
        # "022-2123456": nobody says seven digits in one breath.
        parts = [group for part in parts for group in self._short_groups(part)]
        return ", ".join(self._spell(part) for part in parts)

    @staticmethod
    def _short_groups(digits: str) -> list[str]:
        if len(digits) < 6:
            return [digits]
        parts = [digits[at : at + 3] for at in range(0, len(digits), 3)]
        return [*parts[:-2], parts[-2] + parts[-1]] if len(parts[-1]) == 1 else parts

    def _abroad(self, country: str, rest: str) -> str:
        """A number of another country. Without a space nobody knows where its code ends, but for East Africa."""
        digits = country + rest
        if re.fullmatch(r"\d+", digits) and digits.startswith(("254", "255", "256", "250", "257")):
            country, rest = digits[:3], digits[3:]
        elif digits.isdigit():
            return f"jumlisha {self._groups(digits)}"
        return f"jumlisha {self._spell(country)}, {self._groups(rest)}"

    def _number(self, written: str, kind: str = "") -> str:
        digits = re.sub("[, ]", "", written)
        if digits.count(".") > 1:
            digits = digits.replace(".", "")
        whole, _, decimals = digits.partition(".")
        if whole[0] == "0" and not decimals and len(whole) > 1:
            return self._spell(whole) if len(whole) > 2 or whole == "00" else self._say(whole)
        if decimals:
            return f"{self._say(whole)} nukta {self._spell(decimals)}"
        return self._say(whole, kind)

    def _points(self, version: str) -> str:
        return " nukta ".join(self._say(part) for part in version.split("."))

    def _nth(self, digits: str) -> str:
        return {"1": "kwanza", "2": "pili"}.get(digits) or self._say(digits)

    def _amount(self, written: str, big: str | None, kind: str = "") -> str:
        """The size before the number: "2.5m" is "milioni mbili nukta tano", and "50k" is "elfu hamsini"."""
        if not big:
            return self._number(written, kind)
        size, number = BIG[big], value(written)
        if size < 6 and float(number * 10**size).is_integer():
            return self._say(int(number * 10**size))
        name = {3: "elfu", 5: "laki", 6: "milioni", 9: "bilioni", 12: "trilioni"}[size]
        return f"{name} {self._number(written)}"

    def _money(self, written: str, money: str, big: str | None = None, *, minus: bool = False) -> str:
        word = MONEY[money]
        digits = re.sub(r"(?<=\d)\.(?=000$)", "", written) if word.startswith("shilingi") else written
        whole, _, decimals = digits.partition(".")
        if not big and len(decimals) == 2 and digits.count(".") == 1:
            cents = int(decimals)
            coin = "peni" if word.startswith("pauni") else "senti"
            said = self._number(whole) + (f" na {coin} {self._say(cents)}" if cents else "")
        else:
            said = self._amount(digits, big)
        return f"{word} {'hasi ' if minus else ''}{said}"

    @staticmethod
    def _per(what: str | None) -> str:
        return f" kwa {UNITS.get(what) or PERIODS.get(what.lower()) or what}" if what else ""

    # ---- the noun of a number ----

    def _kind(self, m: re.Match[str]) -> str:
        """The class of the noun that a number counts. Without a noun it is the class of plain counting."""
        clause = re.sub(r"(?<=[aeioum])2(?!\w)", "tu", re.split(r"[.!?;,\n]\s?(?!\d)", before(m))[-1])
        # "Vitabu vya Std 4: 5".
        clause = re.sub(
            r"(?i)(?: (?:vya|wa|ya|za|la|cha))? (?:std|form|darasa la|kidato cha|kundi) \d+ ?: ?$", "", clause
        )
        words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?|\d[\d.,]*|[^\w\s]", clause)[-8:]
        low = [word.lower() for word in words]
        joined, far = False, True
        for at in range(len(low) - 1, -1, -1):
            word, ahead = low[at], low[at - 1] if at else ""
            if word[0].isdigit():
                # "Mayai 30: 5 yameoza".
                if low[at + 1 : at + 2] == [":"]:
                    break
                if not joined:
                    return ""
                continue
            joined = joined or word in {"na", "au", "ama", "hadi", "mpaka", "kati"}
            if word == "#":
                return ""
            if not word[0].isalpha() or word in NEAR["fill"] or (word == "ya" and ahead in NEAR["fill"]):
                continue
            if words[at] in NEAR["unit_first"] and (found := class_of(UNITS[words[at]].split()[0])):
                return found[0]
            # "12 walitoka Kenya na 3 Uganda".
            if low[-1] == "na" and at == len(low) - 2 and word not in NOUNS and words[at][0].isupper() and at:
                break
            if word in {"kutoka", "toka"} and (found := class_of(ahead if ahead not in NEAR["back"] else low[at - 2])):
                return "" if found[1] else found[0]
            if word in NEAR["labels"]:
                return {"mwaka": "mi", "mwezi": "mi", "chumba": "vi"}.get(word, "") if m[1] == "1" else ""
            # "Mkoa wa Kagera wako 713": they are there.
            if word == "wako" and not class_of(ahead):
                return "wa"
            # "Ana wake 3" has wives, "watoto wake 3" has children.
            if word in NEAR["back"] and not (word == "wake" and (not ahead or ahead in NEAR["nothing"])):
                continue
            # Seats: "mko kiti namba ngapi? sisi tupo 21 na 22".
            if re.fullmatch("(?:tu|m|wa)[kp]o", word) and SEATS.search(before(m)):
                return ""
            if SUBJECT.fullmatch(word):
                return "wa"
            if word in NEAR["nothing"] or VERB.fullmatch(word):
                if word == "kwa" and ahead[:1].isdigit():
                    joined = True
                    continue
                far = (word in NEAR["inherit"] or bool(VERB.fullmatch(word))) and not re.search(r"\d kwa $", clause)
                break
            return self._kind_of(words, low, at, m)
        found = self._kind_after(m)
        return found if found is not None else self._kind_far(m) if far else ""

    @staticmethod
    def _kind_far(m: re.Match[str]) -> str:
        """The class of what was counted before: "wanachama 14 wamelipa, 3 bado"."""
        sentence = re.split(r"[!?\n]|\.\s", m.string[max(0, m.start() - 200) : m.start()])[-1]
        for found in reversed(list(COUNTED.finditer(sentence))):
            for word in (found[2], found[1]):
                low = (word or "").lower()
                if low in NEAR["measures"] or low in NEAR["labels"] or low in MONTHS or low in NEAR["fill"]:
                    break
                if (kind := class_of(low)) and not kind[1] and low not in NEAR["nothing"]:
                    return kind[0]
        return ""

    @staticmethod
    def _kind_of(words: list[str], low: list[str], at: int, m: re.Match[str]) -> str:
        """The class of the word at a place, or of the noun that it belongs to: "vyumba vya kulala 3"."""
        found = class_of(low[at])
        # The club: "Simba 2 Yanga 1", "dhidi ya Simba 1".
        if words[at] == "Simba" and (at or re.match(r" [A-Z]", after(m))):
            return ""
        # "Ana umri wa miaka 19, yule bwana ni zaidi ya 45".
        if AGED.search(before(m)) and not low[at].startswith(("wa", "vijana")) and not CONCORD.match(after(m).strip()):
            return "mi"
        name = words[at][0].isupper() and at and not words[at].isupper() and low[at] not in NOUNS
        if found and not found[1] and not name and (found[0] or low[at] in NOUNS):
            return found[0]
        joint = low[at - 1] if at else ""
        if joint in JOINTS:
            return JOINTS[joint]
        if joint in {"wa", "ya"} and at > 1 and (head := class_of(low[at - 2])) and not head[1]:
            return head[0]
        if found and not name and re.fullmatch("1", re.sub(r"\D.*", "", m[0])):
            return found[0]
        # "Wanne wa kike na 3 wa kiume".
        return "wa" if low[at] not in NOUNS and re.match(r" wa [a-z]", after(m)) else ""

    @staticmethod
    def _kind_after(m: re.Match[str]) -> str | None:
        """The class of a number that stands ahead of its noun or verb: "3 kati yao", "2 watoto", "5 havina"."""
        rest = re.match(r"\s?(?:(?:ni|tu|pia|bado|ndio|hivi|tayari) )*([a-z]+)(?: ([a-z]+))?", after(m))
        if not rest:
            return None
        if rest[1] in {"wa", "ambao"} or (rest[1] == "kati" and rest[2] in {"yao", "yetu", "yenu"}):
            return "wa"
        if verb := CONCORD.match(rest[1]):
            one = re.sub(r"\D", "", m[0]) == "1"
            return {"zi": "", "i": "" if one else "mi", "ya": "ma", "a": "wa", "ki": "vi", "u": "mi"}.get(
                verb[1], verb[1]
            )
        found = class_of(rest[1])
        return found[0] if found and not found[1] else None

    def _counted(self, m: re.Match[str], written: str) -> str:
        return self._number(written, self._kind(m))

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        said = self.language.months[MONTHS[name.lower()] - 1]
        return said.upper() if name.isupper() and len(name) > 3 else said

    def _day(self, one: str, two: str | None = None) -> str:
        return ("mosi" if int(one) == 1 else self._say(one)) + (f" hadi {self._say(two)}" if two else "")

    def _date(self, m: re.Match[str], day: str, month: str, year: str = "") -> str | None:
        if not is_date(day, month):
            day, month = month, day
        if not is_date(day, month):
            return None
        if len(year) == 2:
            if "/" not in m[0] and not DATED.search(before(m)):
                return None
            year = str(int(year) + (2000 if int(year) < 50 else 1900))
        named = DATED.search(before(m))
        said = f"{self._day(day)} {self.language.months[int(month) - 1]}" + (f" {self._say(year)}" if year else "")
        return said if named else f"tarehe {said}"

    def _date_pair(self, m: re.Match[str]) -> str | None:
        day, _, month, last_day, last_month = m.groups()
        if not is_date(day, month) or not is_date(last_day, last_month):
            return None
        first, last = (
            f"{self._day(d)} {self.language.months[int(n) - 1]}" for d, n in ((day, month), (last_day, last_month))
        )
        return ("" if DATED.search(before(m)) else "tarehe ") + f"{first} hadi {last}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last_day, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last_day, last_month):
            return None
        months = self.language.months
        first = self._day(day) + (f" {months[int(month) - 1]}" if month else "")
        last = f"{self._day(last_day)} {months[int(last_month) - 1]} {self._say(year)}"
        return ("" if DATED.search(before(m)) else "tarehe ") + f"{first} hadi {last}"

    def _month_first(self, m: re.Match[str]) -> str | None:
        month, day, last, joint, year = m.groups()
        if not is_date(day, "1"):
            return None
        between = " mwaka " if joint and "mwaka" in joint else ", "
        return f"{self._month(month)} {self._day(day, last)}" + (f"{between}{self._say(year)}" if year else "")

    @staticmethod
    def _hour_word(m: re.Match[str]) -> str:
        return "" if CLOCK.search(before(m)) else "saa "

    def _clock(self, hour: str, minutes: str | None, part: str | None = None) -> str:
        """The hour as it is written. The letters of the western clock stay, for "saa nane usiku" is two o'clock."""
        at, past = int(hour), int(minutes or 0)
        if past == 45 and at <= 12:
            said = f"{self._say(at % 12 + 1)} kasorobo"
        else:
            said = self._say(at)
            if past:
                said += {15: " na robo", 30: " na nusu"}.get(past) or f" na dakika {self._say(past)}"
        if not part:
            return said
        return f"{said} {part.replace('.', '').upper() if WESTERN.fullmatch(part) else part}"

    def _time(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, part = m.groups()
        ahead = before(m)
        if int(hour) > 24 or (sign == "." and not part and not CLOCK.search(ahead)):
            return None
        if HOURS_AHEAD.search(ahead):
            return self._say(hour, "ma") + (f" na dakika {self._say(minutes)}" if int(minutes) else "")
        return f"{self._hour_word(m)}{self._clock(hour, minutes, part)}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, part, word, last_hour, last_minutes, last_part = m.groups()
        near = CLOCK.search(before(m))
        if max(int(hour), int(last_hour)) > 24 or max(int(minutes or 0), int(last_minutes or 0)) > 59:
            return None
        if not (part or last_part or near or (":" in m[0] and minutes and last_minutes)) or HOURS_AHEAD.search(
            before(m)
        ):
            return None
        first = self._clock(hour, minutes, part)
        return f"{self._hour_word(m)}{first} hadi {word or ''}{self._clock(last_hour, last_minutes, last_part)}"

    # ---- slashes, ratios and ranges ----

    def _fraction(self, part: int, whole: int) -> str:
        known = FRACTIONS.get((part, whole))
        return known or f"sehemu {self._say(part)} {'ya' if part == 1 else 'za'} {self._say(whole)}"

    def _slash(self, m: re.Match[str]) -> str:
        part, whole = int(m[1]), int(m[2])
        ahead, rest = before(m), after(m)
        if ADDRESS.search(ahead):
            return f"{self._number(m[1])} kwa {self._number(m[2])}"
        if PRESSURE.search(ahead) or (90 <= part <= 220 and 50 <= whole <= 130):
            return f"{self._say(part)} juu ya {self._say(whole)}"
        if RATED.search(ahead) and part <= whole:
            return f"{self._say(part)} kati ya {self._say(whole)}"
        shared = re.match(rf" (?:{longest_first(NEAR['shares'])})(?!\w)", rest)
        if 0 < part < whole and (shared or (part, whole) in FRACTIONS):
            return self._fraction(part, whole)
        if is_date(m[1], m[2]) and (
            re.search(r"(?i)(?:mnamo|leo|kesho|jana|siku ya \w+|juma\w+),? $", ahead) or part > whole or whole == 12
        ):
            return self._date(m, m[1], m[2]) or ""
        return f"{self._say(part)} {'kati ya' if part <= whole else 'kwa'} {self._say(whole)}"

    def _ratio(self, m: re.Match[str]) -> str:
        numbers = [self._say(number) for number in re.findall(r"\d+", m[0])]
        return " kwa ".join(numbers)

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, big = m.groups()
        ahead, low, high = before(m), value(one), value(two)
        dash = re.search(r"\d\s?[-–—−]\s?\d", m[0])
        whole = (one + two).isdigit()
        if dash and not big and whole and max(low, high) < 100 and (low >= high or not low or SCORE.search(ahead)):
            return f"{self._say(one, 'ma' if GOALS.search(ahead) else '')} kwa {self._say(two)}"
        if dash and low >= high and not (len(two) == 2 and len(one) == 4 and low % 100 < high):
            return f"{self._number(one)}, {self._number(two)}"
        if big:
            return f"{self._amount(one, None if low > 1000 else big)} hadi {self._amount(two, big)}"
        years = re.fullmatch(r"1[5-9]\d\d|20\d\d", one)
        measured = re.search(r"(?i)(?<!\w)[kv]iwango (?:\w+ ){0,3}$", ahead)
        kind = "" if years or measured or ORDINAL.search(ahead) else self._kind(m)
        return f"{self._number(one, kind)} hadi {self._number(two, kind)}"

    def _size(self, m: re.Match[str]) -> str:
        one, one_unit, two, two_unit, three, unit = m.groups()
        last = unit or two_unit or one_unit
        # "Vidonge 2x3 kwa siku": two tablets three times.
        if (
            not last
            and not three
            and (
                re.match(r" (?:kwa|kila) (?:siku|wiki)", after(m)) or re.search(r"(?:[Vv]idonge|[Tt]abs?) $", before(m))
            )
        ):
            return f"{self._counted(m, one)} mara {self._number(two)}"
        said = " kwa ".join(self._number(side) for side in (one, two, three) if side)
        return f"{UNITS[last]} {said}" if last else said

    # ---- numbers with something after or before them ----

    def _measure(self, unit: str, said: str, ahead: str) -> str:
        """The unit before its number, once: "kilo 5kg"."""
        first, _, rest = UNITS[unit].partition(" ")
        if re.search(rf"(?i)(?<!\w){first} $", ahead):
            return said + (f" {rest}" if rest else "")
        return f"{UNITS[unit]} {said}"

    def _unit(self, m: re.Match[str]) -> str | None:
        minus, digits, space, unit, per = m.groups()
        ahead = before(m)
        if unit in {'"', "”"} and (rules.quoted(ahead) or "“" in ahead):
            return None
        if len(unit) == 1 and unit.isalpha() and ((space and unit not in "mgLlVW") or DEVICE.search(ahead)):
            return None
        if unit in {"in", "min"} and space and re.match(r" [a-z]", after(m)) and unit == "in":
            return None
        # "Kipindi 1 dk 40": the unit of the next number.
        if space and unit in NEAR["unit_first"] and re.match(r"\.? ?\d", after(m)):
            return None
        word, _, rest = UNITS[unit].partition(" ")
        if value(digits) == 1 and (word in SINGLE or rest.startswith("za ")):
            return SINGLE.get(word) or f"{word} moja ya {rest[3:]}"
        kind = class_of(word)
        said = ("hasi " if minus else "") + self._number(digits, kind[0] if kind and not kind[1] else "")
        if per in {"h", "hr", "s", "H"}:
            return self._measure(unit, said, ahead) + (" kwa sekunde" if per == "s" else " kwa saa")
        return self._measure(unit, said, ahead) + self._per(per)

    def _unit_range(self, m: re.Match[str]) -> str | None:
        one, first_unit, two, unit, per = m.groups()
        if first_unit and first_unit != unit:
            return None
        if len(unit) == 1 and unit.isalpha() and unit not in "mgLlVW":
            return None
        kind = class_of(UNITS[unit].split()[0])
        its = kind[0] if kind and not kind[1] else ""
        return self._measure(unit, f"{self._number(one, its)} hadi {self._number(two, its)}", before(m)) + self._per(
            per
        )

    @staticmethod
    def _unit_first(m: re.Match[str]) -> str | None:
        """A short unit before its number, as Swahili says it: "sm 7.62", "KM 12"."""
        if m[1] not in NEAR["unit_first"] or re.search(r"\d ?$", before(m)) or (len(m[1]) == 1 and " " not in m[0]):
            return None
        word = UNITS[m[1]]
        return SINGLE.get(word, f"{word} moja") if m[2] else f"{word} "

    def _percent(self, m: re.Match[str]) -> str:
        said = ("hasi " if m[1] else "") + self._number(m[2])
        return said if re.search(r"(?i)asilimia $", before(m)) else f"asilimia {said}"

    def _percent_range(self, m: re.Match[str]) -> str:
        said = f"{self._number(m[1])} hadi {self._number(m[2])}"
        return said if re.search(r"(?i)asilimia $", before(m)) else f"asilimia {said}"

    def _degrees(self, m: re.Match[str]) -> str:
        said = ("hasi " if m[1] else "") + self._number(m[2])
        scale = "Farenhaiti" if m[3] and m[3] in "Ff" else "Selsiasi"
        named = re.search(r"(?i)(?:nyuzi joto|nyuzi|joto la) $", before(m))
        return f"{said if named and 'la' not in named[0] else f'nyuzi joto {said}'} za {scale}"

    def _heat(self, m: re.Match[str]) -> str | None:
        """Degrees without the sign: "joto la 155 C"."""
        return self._degrees(re.match(rf"()({N})\s?(?:°|º|˚)?\s?([CcFf])", m[0])) if HEAT.search(before(m)) else None

    def _lettered(self, m: re.Match[str]) -> str:
        return f"{self._say(m[1])} {m[2]}"

    def _code(self, m: re.Match[str]) -> str | None:
        letters, joint, digits, ending = m.groups()
        low = letters.lower()
        if letters in MONEY or letters in UNITS or letters in BIG or low + digits in CHAT or low == "x":
            return None
        # "wa2", "vi2".
        if digits == "2" and len(letters) < 4 and letters.islower() and low not in NOUNS and letters[-1] in "aeioum":
            return None
        if not joint and not ending and len(letters) > 3 and low != "mmoja" and (kind := class_of(low)):
            # "Kitanda1", but not the note "Jumba La Kifalme1".
            is_noun = letters.islower() or not before(m).strip()
            one = kind[1] and not (digits == "1" and is_noun)
            return f"{letters} {self._number(digits, '' if one else kind[0])}"
        if joint == " " and not (letters.isupper() and len(letters) < 4 and len(digits) > 4):
            return None
        long = len(digits) > 4 or digits[0] == "0"
        said = self._groups(digits) if long and len(digits) > 1 else self._say(digits)
        return f"{letters} {said} {ending}".rstrip()

    def _plain(self, m: re.Match[str]) -> str:
        digits, ahead = m[1], before(m)
        if big := m[2] or m[3]:
            return self._amount(digits, big)
        if not digits.isdigit():
            return self._counted(m, digits)
        size = len(digits)
        if digits in NEAR["helplines"] and DIAL.search(ahead):
            return self._spell(digits)
        if (
            (size > 4 and CODE.search(ahead))
            or (size == 5 and digits[-2:] != "00" and WRITE_TO.search(ahead))
            or size > 7
            or (size == 7 and not digits.endswith("000"))
        ):
            return self._groups(digits)
        # "Schalke 04", and the postcode of "Beijing, China. 100040".
        if digits[0] == "0" and size > 1 and (size > 2 or re.search(r"[A-Z][a-z]+ $", ahead)):
            return self._groups(digits)
        if (
            size in {5, 6}
            and digits[-3:] != "000"
            and re.search(r"[A-Z][a-z]+[.,]? $", ahead)
            and AT_END.match(after(m))
        ):
            return self._groups(digits)
        # "2. Kausha" after "1. Osha mikono" is no count.
        if re.match(r"[.)] [A-Z]", after(m)) and re.search(
            rf"(?<!\w){int(digits) - 1}[.)] [A-Z]", m.string[max(0, m.start() - 300) : m.start()]
        ):
            return self._say(digits)
        # "Siku ya 1, 2 na 3".
        of = ORDINAL.search(re.sub(r"\d+(?:, \d+)*(?:,| na| au) $", "", ahead))
        if of and (of[1] or "").lower() not in NEAR["heads"]:
            return self._nth(digits)
        if re.fullmatch(r"1[5-9]\d\d|20\d\d", digits):
            return self._say(digits)
        # "Kati ya 1348 na 1350" are years.
        if re.fullmatch(r"1\d{3}", digits) and (
            (re.search(r"(?i)(?<!\w)kati ya $", ahead) and re.match(r" na 1\d{3}(?!\d)", after(m)))
            or re.search(r"(?i)(?<!\w)kati ya 1\d{3} na $", ahead)
        ):
            return self._say(digits)
        return self._counted(m, digits)

    def _roman(self, m: re.Match[str]) -> str | None:
        digits, ahead = m[1], before(m)
        if not digits:
            return None
        number = str(from_roman(digits))
        if KINGS.search(ahead):
            return f"wa {self._nth(number)}"
        if re.search(r"(?<!\w)(?:Division|Level|Part|Phase|Chapter|Act|Type|Volume|War) $", ahead):
            return english(int(number))
        # "Yule wa Kipekee IX |" is the number of a chapter.
        if not ROMAN_NEAR.search(ahead):
            alone = len(digits) > 1 and digits not in {"XX", "XXX"} and re.search(r"(?<!\w)[A-Z][a-z]+ $", ahead)
            return self._say(number) if alone and re.match(r"\s*(?:$|[|,.:;)–-])", after(m)) else None
        return self._nth(number) if ORDINAL.search(ahead) else self._say(number)

    # ---- short forms ----

    @staticmethod
    def _stopped(m: re.Match[str]) -> str:
        """Short forms with stops. The last stop may end the sentence too."""
        said = SHORTS[m[1]]
        ahead, rest = before(m), after(m)
        if said[0].isupper() and ahead.strip() and said.startswith("Sanduku"):
            said = said[0].lower() + said[1:]
        ends = m[1].endswith(".") and re.match(r"\s*(?:$|\n|[A-Z])", rest) and "." not in said
        return said + ("." if ends else "") + (m[2] or "")

    @staticmethod
    def _chat(m: re.Match[str]) -> str | None:
        """A short form of chats. In capitals it may be a name: "CM", "SS"."""
        word = m[1]
        said = CHAT.get(word) or CHAT.get(word.lower())
        if not said or (word.isupper() and len(word) < 5 and not re.fullmatch(r"J\W?\d", word)):
            return None
        # "Auto co., Ltd."
        if word.lower() == "co" and re.match(r"\.?,? ?(?:Ltd|LTD|ltd|Inc)", after(m)):
            return None
        # "L * a * b, yy L": no pronoun.
        if len(set(word)) == 1 and re.match(r"\W*[A-Z*]", after(m)):
            return None
        if word[0].isupper() and said[0].islower() and re.search(r"[^\s.!?:\"“'(-][ \"“'(]*$", before(m)):
            return None
        if re.fullmatch(r"[Jj]\d", word) and re.search(r"(?i)(?:samsung|galaxy) $", before(m)):
            return None
        return said[0].upper() + said[1:] if word[0].isupper() else said
