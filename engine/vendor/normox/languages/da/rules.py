"""Danish of Denmark: "en" or "et" goes with the noun after the number, and a point makes an ordinal of it."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, GLUED, PER = DATA["units"], DATA["money"], DATA["big"], DATA["glued_money"], DATA["per"]
WORDS, MONTHS, DAYS, NEAR, HELP = DATA["words"], DATA["months"], DATA["days"], DATA["near"], DATA["helplines"]
ENGLISH, AFTER_NTH = DATA["english"], DATA["after_nth"]
NEUTER, COMMON, STOP = set(DATA["neuter"]), set(DATA["common"]), set(NEAR["stop"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kinds: str, rest: str) -> re.Pattern[str]:
    words = [word for kind in kinds.split() for word in NEAR[kind]]
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(words)}){rest}")


# A number: "1.200.000", "1 200 000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
# A number may follow the stop of a short form: "kl.15", "d.22", "nr.5".
START, END = r"(?<![\w/-])(?<!\d[.,:])(?<!/:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:til|og)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°″])|(?![^\W_]|[²³]|\.[a-zæøå]))"
SIGNS = "(?:" + longest_first(money for money in MONEY if not money[0].isalpha() or money.isupper()) + "|kr|Kr)"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_]|-\w)"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PER_NAMES = longest_first(PER)
PERS = rf"(?:\.?\s?(?:/|\bpr\.?(?= )|\bper(?= ))\s?({PER_NAMES})(?!\w))?"
# The stop of a short form that ends no sentence.
SHORT_STOP = r"(?:\.(?=\s+[a-zæøå\d(]|\s?[-–/,;:)+|?!=]))?"
UNIT_STOP = r"(?:(?<!time)(?<!timer)(?<!år)(?<!kroner)(?<!krone)(?<!euro)(?<!dollar)(?<!-)(?<![%°])" + SHORT_STOP[3:]
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
# "Min" without a stop is "my".
NTH_SHORT = rf"({longest_first(AFTER_NTH)})(?<!min(?!\.))(?!\w|[. ]*\d)"
FULL_DAY = r"(?:(?:man|tirs|ons|tors|fre|lør|søn)dag(?:en|e)?)"
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
ANY_DAY = rf"(?:{DAY}|{FULL_DAY}(?!\w))"
LOWER = "[a-zæøå]"
MONTH_STOP = r"(?:\.(?=\s*[a-zæøå\d(]|[,;)]))?"
CLOCK = r"([01]?\d|2[0-4])(?:[.:]([0-5]\d))?"
YEAR = r"(?:,? ?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
BY_CLOCK = after_word("clock", r"(?:[^\w\n]|\s(?:den|på|fra|til|og|kl|mellem|ca)\b){0,4}$")
HOURS_NEAR = after_word("clock", r"[^!?\n]{0,45}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,30}$")
SCORED = after_word("score", r"(?!\w)")
CODE = re.compile(
    rf"(?i)(?:(?<![\w-])(?:{longest_first(NEAR['code'])})|{rules.LETTER}{{2,}}[.-]?(?:nr|nummer)"
    rf"|{rules.LETTER}*kode[nr]?)(?!\w)(?:[^\w\n]|\s(?:er|på|nr|nummer|til|med)\b){{0,4}}$"
)
# "Kode på nøgleboks 3906".
DOOR = re.compile(r"(?i)(?<!\w)\w*kode(?:n)? (?:på|til|for) [a-zæøå ]{2,25}(?:\ber|:)? ?$")
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
SIDE = {"L": "længde", "B": "bredde", "H": "højde", "D": "dybde"}
SHORT_DAYS = {
    "ma": "mandag", "ti": "tirsdag", "on": "onsdag", "to": "torsdag", "fr": "fredag", "lø": "lørdag", "sø": "søndag"
}  # fmt: skip
NAMED = after_word("label", r"[.:]? ?$")
LABEL = after_word("label about", r"[.:]? ?$")
ROOM = after_word("room", r"[.:]? ?$")
PRICE = after_word("price", r"[ :]{0,2}$")
STREET = re.compile(
    r"[A-ZÆØÅ]\w*(?:gade|vej|all[eé]|vænge|stræde|plads|torv|parken|bakken|toften|boulevard|kaj)(?: nr\.?)? $"
)
AFTER_DATE = re.compile(rf"(?:(?<!\d)(?:19|20)\d\d|(?<!\w){MONTH}|\d[/.-]\d\d?),? $")
# English, German or Swedish around a short form.
DANISH = re.compile("[æøå]|.{3}(?:er|erne|ede|else|hed)$")
FOREIGN = after_word("foreign", r"(?!\w)")
SCREEN = re.compile(rf"(?i)(?<![\w-])(?:{longest_first(NEAR['tv'])}|\w+(?:cykel|cykler|skærm|hjul|fælge?))(?!\w)")
ROMAN_NEAR = after_word("roman", " $")
MEASURED = re.compile(r"(?i)(?:(?<!\w)(?:i|per|pr\.?|antal|mål|\d) ?|[(\[/])$")
RATED = re.compile(r"(?i)(?:karakter|vurder\w*|anmeld\w*|giver|gav|får|fik|bedømm\w*|rigtige|skala\w*)[^.!?\n]{0,25}$")
RATIO = re.compile(r"(?i)(?:skala\w*|forhold\w*|ratio|bland\w*|gearing|målestok\w*|format\w*)[^.!?\n]{0,30}$")
RACE = re.compile(
    r"(?i)(?<!\w)(?:i mål|tiden|tid|løb|løbet|løbetid|vindertid|rekord|rekorden|pers|sekunder|\w*maraton)(?!\w)"
    r"[^.!?\n\d]{0,20}$"
)
DATED = re.compile(r"(?i)(?:dato|dateret|født|den|d\.|opdateret|ændret|udgivet|af)[ :(]*$")
VERSION = re.compile(
    r"(?i)(?:version\w*|ver|v|ios|android|windows|bluetooth|usb|firmware|build|kap\w*|afsnit|punkt|pkt|sound|surround|headset|højttaler\w*"
    r"|\w+OS|formel|bilag|figur|tabel|fig|wifi|dolby|php|python|usb-c)\.? ?$"
)
MODEL = re.compile(r"(?i)(?<!\w)(?:boeing|airbus|model|type|varenummer|faktura nr\.|sag|sagen) $")
RINGING = re.compile(r"(?i)(?:ring\w*|alarm\w*|nummer|nummeret|nr\.?|sms\w*|telefon\w*|opkald\w*|tlf)[^!?\n\d]{0,20}$")
SMS = re.compile(r"(?i)(?:sms\w*|send\w* [^.!?\n]{1,30}) til $")
PRESSURE = re.compile(r"(?i)(?:blodtryk\w*|bt)[^.!?\n]{0,25}$")
ON_DAY = re.compile(
    rf"(?i)(?<!\w)(?:den|d\.?|senest|til|fra|fra og med|til og med|efter|før|inden|siden|dato|født|deadline"
    rf"|{ANY_DAY})[ .:,(]*$"
)
BETWEEN = re.compile(r"(?i)(?<!\w)(?:mellem|ml\.?) (?:(?:årene|kl|kl\.|klokken|den|d\.) ?)?$")
BIBLE = re.compile(
    r"(?i)(?<!\w)(?:joh|johannes|matt|matthæus|mark|markus|luk|lukas|rom|kor|korintherbrev|mos|mosebog|salme"
    r"|salmernes bog|pet|apg|es|esajas|ordsp|åb|gal|ef|fil|hebr)\.? $"
)
ADJECTIVE = re.compile(
    rf"(?:{longest_first(DATA['adjectives'])})|\w{{2,}}(?:ig|isk|som|bar|iv|el|øs|et|ret|ere)e?|\w{{3,}}ende"
)
NEUTER_ADJECTIVE = re.compile(rf"(?:{longest_first(DATA['neuter_adjectives'])})|\w{{2,}}(?:ig|isk|somm?|bar|iv|el|øs)t")
NEUTER_TAILS = longest_first({*DATA["tails"], *(word for word in NEUTER if len(word) > 4)})
NEUTER_END = re.compile(
    rf"\w+(?:{NEUTER_TAILS}|eri|um|ment|gram|skop|tek|ørelse(?<!elsørelse)|dømme|tilfælde)(?:e|er|r)?"
)
COMMON_END = re.compile(r"\w+(?:else|hed|ing|ning|tion|sion|tet|er|ist|dom|ance|ence|skab|mand|kvinde|e)(?:er|r)?")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*·", "gange")
    | dict.fromkeys("÷/:", "divideret med")
    | {"+": "plus", "=": "er lig med", "≈": "er cirka", ">": "er større end", "<": "er mindre end"}
    | {"≥": "er større end eller lig med", "≤": "er mindre end eller lig med"}
)
LINKS = r"(?:dk|com|nu|org|net|eu|se|no|de|io|info|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
SIDES = {"tv": "til venstre", "th": "til højre", "mf": "midtfor"}
QUOTE = "['’´`‘]"
TENS = r"(?:tyve|tredive|fyrre|halvtreds|tres|halvfjerds|firs|halvfems)"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def starts_line(m: re.Match[str]) -> bool:
    return not before(m).rpartition("\n")[2].strip(" -–•*|")


def is_foreign(m: re.Match[str]) -> bool:
    ahead, follows = before(m)[-26:], after(m)[:26]
    # Without the words cut in two.
    whole = ahead[ahead.find(" ") :] if len(ahead) == 26 else ahead
    return bool(FOREIGN.search(f"{whole} {follows[: follows.rfind(' ')] if len(follows) == 26 else follows}"))


def is_english(m: re.Match[str]) -> bool:
    """Whether the sentence around a place is English: Danish pages have many such sentences."""
    ahead = re.split(r"[.!?|]\s|[\"“”»«\n]", before(m))[-1][-80:]
    noun = re.match(r" ([^\W\d_]+)", after(m))
    if (
        noun
        and noun[1] not in NEAR["english"] + NEAR["both"]
        and (noun[1] in NEUTER | COMMON or DANISH.search(noun[1]))
    ):
        return False
    return has_english_words(ahead, re.split(r"[.!?|]\s|[\"“”»«\n]", m.string[m.end() : m.end() + 80])[0])


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    words = [word.lower() for word in re.findall(r"(?<![\w.@/'’])[^\W\d_]+(?![\w@]*[@.]\w)", f"{ahead} | {rest}")]
    known = sum(word in NEAR["english"] for word in words)
    danish = sum(
        word not in NEAR["english"] and (word in STOP.difference(NEAR["both"]) or bool(DANISH.search(word)))
        for word in words
    )
    return known > (1 if danish or len(words) > 4 else 0) and known > danish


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


def english_number(written: str) -> str:
    whole, _, decimals = re.sub(r"[., ](?=\d{3}(?!\d))", "", written).replace(",", ".").partition(".")
    if len(whole) > 9 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    """The year "2016" is "twenty sixteen", and "2005" is "two thousand five"."""
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    return (
        f"{english(int(year[:2]))} {'hundred' if not tail else f'oh {english(tail)}' if tail < 10 else english(tail)}"
    )


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def noun_is_neuter(text: str) -> bool | None:
    """Whether the noun at the start of a text goes with "et", or None when nothing tells it."""
    found = None
    for word in re.findall(r" ?([^\W\d_]+(?:-[^\W\d_]+)*)", re.split(r"[^\w -]|\d", text)[0])[:4]:
        low = word.lower()
        if low not in NEUTER and low[-1] == "s" and low[:-1] in NEUTER | COMMON:
            low = low[:-1]
        if low in COMMON:
            return False
        if low in NEUTER or NEUTER_ADJECTIVE.fullmatch(low):
            return True
        if low in STOP:
            break
        if NEUTER_END.fullmatch(low):
            return True
        if ADJECTIVE.fullmatch(low):
            found = False
            continue
        return False if COMMON_END.fullmatch(low) else found
    return found


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))


def is_followed(text: str) -> bool:
    """Whether a noun or its adjective stands right after a number."""
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._dates()
        yield from self._ordinals()
        yield from self._laws()
        yield from self._times()
        yield from self._shares()
        yield from self._money_steps()
        yield from self._joined_words()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "nr. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        """Links, files and names with digits in them."""
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?![\w])(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "fireogtyve syv"
        yield r"<3+(?!\d)|(?<=\s)8-?\)(?=\s|$)|(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "5.2. Indledning" at the start of a line is a section, and "Wilson, WY 83014" a place in America.
        yield (
            r"(?:(?<![^\n])|(?<=^[-*•] )|(?<=\n[-*•] ))((?:1[0-2]|\d)(?:\.[1-9]\d?)+)\.(?= +[A-ZÆØÅ])",
            lambda m: f"{self._points(m[1])}.",
        )
        yield rf"(?<=, )({STATE}) (\d{{5}})(?![\w-]|[.,]\d)", lambda m: f"{m[1]} {self._spell(m[2])}"
        # "SKATM-2010-21-14".
        yield (
            r"(?<![\w.,/-])([A-ZÆØÅ]{2,})((?:-\d{1,4}){2,})(?![\w-]|[.,/]\d)",
            lambda m: f"{m[1]} {', '.join(self._number(part) for part in m[2][1:].split('-'))}",
        )
        # The colour "S 1002-Y".
        yield (
            r"(?<!\w)S (\d\d)(\d\d)-([YRBGN]\d{0,2}[YRBG]?)(?!\w)",
            lambda m: f"S {self._two(m[1])} {self._two(m[2])}-{m[3]}",
        )
        yield (
            r"(?<!\w)[LBHD](?: ?[x×] ?[LBHD]){1,2}(?!\w)",
            lambda m: " gange ".join(SIDE[side] for side in re.findall("[LBHD]", m[0])),
        )
        yield r"(?<!\w)(?:A/S|I/S|K/S|P/S|a/s|og/eller|km/t\.?dk)(?!\w)", lambda m: m[0]
        # "Christian 4." and "Margrethe II" are "den fjerde" and "den anden".
        yield (
            rf"(?<![\w-])((?:{longest_first(DATA['kings'])})(?: [A-ZÆØÅ][a-zæøå]+)?) (?:([IVX]+)(?![\w-])|(\d\d?)\.)",
            self._king,
        )

    def _phones(self) -> Iterable[Step]:
        # "*100#" of telephone companies.
        yield r"(?<![\w*#])\*\d+#(?!\w)", lambda m: f"stjerne {self._spell(m[0])} firkant"
        yield (
            rf"{START}(?:{longest_first(HELP)}){END}(?! \d)",
            lambda m: (
                None
                if is_unit(after(m)) or (not RINGING.search(before(m)) and (is_followed(after(m)) or len(m[0]) < 4))
                else HELP[m[0]]
            ),
        )
        # The help lines of other countries are said so only where somebody calls them.
        yield (
            r"(?i)(?<!\w)(ringe? (?:til )?)(110|911|999)(?=[.!?,]|$| (?:hvis|nu|med)\b)",
            lambda m: m[1] + self._spell(m[2]),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?<!\d )\(?(?:\+|00(?=[1-9]))\s?(\d{1,3})\)?[ -]?"
                r"((?:\(0\))?[ -]?\d(?:[ -]?\d){5,13})(?!\w)"
            ),
            lambda m: (
                f"plus {self._number(m[1])}, {self._groups(m[2].replace('(0)', ''))}"
                if m[1] == "45" or " " in m[0] or "-" in m[0] or m[1][0] != "4"
                else f"plus {self._number(m[1][:2])}, {self._groups(m[1][2:] + m[2])}"
            ),
        )
        # The eight digits of a Danish telephone go in pairs, and a person has six and four.
        yield (
            START + r"(?:\d\d([ .-]?)\d\d\1\d\d\1\d\d|\d{4}[ .-]\d{4})" + END + "(?! \\d)",
            lambda m: (
                None
                if is_unit(after(m))
                or (m[0].isdigit() and self._is_day(m[0]))
                or re.search(r"\d\d[.-]\d\d[.-]\d{4}|^(?:1\d|20)\d\d[ -](?:1\d|20)\d\d$|\d{4}[.-]\d\d[.-]\d\d", m[0])
                else self._groups(m[0])
            ),
        )
        yield START + r"[2-9]\d\d \d\d \d\d\d" + END, lambda m: self._groups(m[0])
        yield START + r"\d{6}[- ]?(?:\d{4}|[xX]{4})(?!\w)", lambda m: self._groups(m[0].rstrip("xX"))
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._groups(m[0])
                if (near := CODE.search(before(m)))
                and (len(m[0]) > 4 or re.match(r"(?i)pin|\w*kode|adgang|reg", near[0]))
                and not re.match(rf" ?(?:{UNIT}|{MONEYS}|{MONTH})", after(m))
                else None
            ),
        )
        yield (
            START + r"(?!(?:19|20)\d\d)\d{4}" + END,
            lambda m: self._groups(m[0]) if DOOR.search(before(m)) and not re.match(" [a-zæøå]", after(m)) else None,
        )
        yield (
            START + r"(\d\d)(\d\d)" + END,
            lambda m: (
                self._groups(m[0])
                if SMS.search(before(m))
                else self._post(m)
                if re.search(r"(?i)(?<!\w)postn(?:umme)?r\.?:? $", before(m))
                else None
            ),
        )
        # "2100 København Ø" is "enogtyve hundrede".
        yield (
            rf"{START}(?:(?<=DK-)|(?<=D[Kk] )|)([1-9]\d)(\d\d)(?=  ?(?:{longest_first(NEAR['city'])})(?!\w))",
            self._post,
        )
        yield (
            r"(?<=[\w.], )([3-9]\d)(\d\d)(?= [A-ZÆØÅ][a-zæøå]+)|(?<!\w)(?<=DK-)(\d\d)(\d\d)(?!\d)",
            self._post,
        )

    def _english(self) -> Iterable[Step]:
        def date(day: str, month: str, year: str | None) -> str | None:
            name = ENGLISH["months"][MONTHS[month.lower()] - 1]
            said = f"{name} {english(int(day), nth=True)}" + (f", {english_year(year)}" if year else "")
            return said if is_date(day) else None

        def clock(m: re.Match[str]) -> str:
            minutes = "" if m[2] in {None, "00"} else f" {'oh ' if m[2][0] == '0' else ''}{english(int(m[2]))}"
            return english(int(m[1])) + minutes + (f" {m[3].upper()}" if m[3] else "")

        year = r"(?:,? ?(1[5-9]\d\d|20\d\d)(?!\d|[.,:]\d))?"
        yield rf"(?<!\w)({MONTH})\.? (\d\d?)(?:st|nd|rd|th)?(?!\d){year}", lambda m: date(m[2], m[1], m[3])
        yield START + rf"(\d\d?)(?:st|nd|rd|th)? (?:of )?({MONTH})\.?{year}", lambda m: date(m[1], m[2], m[3])
        yield START + r"(\d\d?)(?::([0-5]\d))?(?: ?([AaPp][Mm])(?!\w)|(?<=:\d\d)" + END + ")", clock
        amount = rf"(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|{N})"
        yield r"(?<!\w)#(?=\d)", lambda _: "number "
        yield r"(?<![\w.,/])([A-Za-z]+)-?(\d{1,3})(?!\w|[.,]\d)", lambda m: f"{m[1]} {english(int(m[2]))}"
        yield START + r"(\d{1,4})(?i:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield START + r"((?:1[5-9]|20)\d\d)" + END, lambda m: english_year(m[1])
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?{amount}(?: (million|billion|thousand))?" + END,
            lambda m: " ".join(filter(None, [english_number(m[2]), m[3], ENGLISH["money"][m[1]]])),
        )
        unit = longest_first(ENGLISH["units"])
        yield (
            rf"{START}{amount}(?:{DASH}{amount})?(?:\s?({unit})(?!\w))?(?!\w|[/.,:]\d| ?kr|\.? ?{MONTH})",
            lambda m: (
                english_number(m[1])
                + (f" to {english_number(m[2])}" if m[2] else "")
                + (f" {ENGLISH['units'][m[3]]}" if m[3] else "")
            ),
        )

    def _dates(self) -> Iterable[Step]:
        nth = r"(?:\.|'?(?:te|de|nde|ste))?"
        # Short names of days that are words too: "ma 8. mars", "på lø".
        short = f"(?i:{longest_first(SHORT_DAYS)})"
        yield (
            rf"(?<![\w-])({short})\.?(?=,? (?:den )?\d\d?(?:\.? ?{MONTH}|/\d\d?(?![\d/])))",
            lambda m: None if is_foreign(m) and m[1] != "on" else self._like(m[1], SHORT_DAYS[m[1].lower()]),
        )
        yield (
            (
                rf"(?<=\b[Pp]å )(ma|on|fr|lø|sø)(?:( og |, | eller )({short}))?"
                r"(?=\s*(?:$|[?!,.)\n])| (?:kl|og|men|så|da)(?!\w))"
            ),
            lambda m: SHORT_DAYS[m[1]] + (m[2] + SHORT_DAYS[m[3].lower()] if m[2] else ""),
        )
        yield (
            r"(?<![\w.-])([Ll]ø|[Ss]ø)\.?(?= (?:kl(?!\w)|\d\d?(?:[.:]\d\d)?\s?[-–]))",
            lambda m: self._like(m[1], SHORT_DAYS[m[1].lower()]),
        )
        yield (
            rf"(?<![\w-])({short})[-–]({short})(?![\w-])\.?(?=:? ?\d)",
            lambda m: f"{self._like(m[1], SHORT_DAYS[m[1].lower()])} til {SHORT_DAYS[m[2].lower()]}",
        )
        yield (
            rf"(?i)(?<![\w-])({ANY_DAY})\.?({DASH}|/)({ANY_DAY})(?:\.(?=\s+[a-zæøå\d(]|\s?[,;:)/]))?",
            lambda m: f"{self._day(m[1])}{' og ' if m[2] == '/' else ' til '}{self._day(m[3])}",
        )
        yield (
            rf"(?i)(?<![\w-])({DAY})\.?(?=(?:,| og| eller| til) (?:{ANY_DAY})\W)",
            lambda m: (
                self._day(m[1])
                if not re.match(r"(?i)(?:man|søn)$", m[1])
                or m[0][-1] == "."
                or re.match(r"(?i)(?:,| og| eller) (?:tirs?|ons|tors?|fre|lør)(?!\w)", after(m))
                else None
            ),
        )
        near = rf"\s(?:kl|d\.? ?\d|den \d|lukket|åbent?|\d\d?(?:[./] ?\d|\s?[-–]\s?\d|\.? ?{MONTH}|\.(?:\s|$)))"
        yield (
            rf"(?<![\w-])((?i:{DAY}))(?:\.(?=\s+[a-zæøå\d(]|\s?[,;:)/])|(?={near}))",
            self._short_day,
        )
        yield (
            r"(?<![\w-])(tirs|tir|ons|tors|fre|lør)(?![\w-])",
            lambda m: self._day(m[1]) if not is_foreign(m) else None,
        )
        yield (
            rf"(?i)(?<![\w-])({MONTH})\.?{DASH}({MONTH})(?:\.(?= [a-zæøå\d]|[,;)]))?",
            lambda m: f"{self._month(m[1])} til {self._month(m[2])}",
        )
        # "Ons 14." is "onsdag den fjortende".
        no_day = rf"{MONTH}|(?:{longest_first([*NEAR['ordinal'], *AFTER_NTH])})(?![\w.] ?\d)(?!\w)"
        yield (
            rf"(?<=[a-zæøå.] )(?<!\d\. )(\d\d?)\.(?=\s*$|\s+(?!{no_day})[^\W\d_]|[,;)])",
            lambda m: (
                f"den {self._nth(m[1])}{'.' if re.match(r'\s*$|\s+[A-ZÆØÅ]', after(m)) else ''}"
                if is_date(m[1]) and re.search(rf"(?i)(?<!\w){ANY_DAY}\.? $", before(m))
                else None
            ),
        )
        # "2024-05-31", "20240531", "31.5.2024", "31/5-24".
        yield (
            START + r"((?:19|20)\d\d)(?:([-/.])(\d\d?)\2(\d\d?)|(\d\d)(\d\d))(?=T\d|" + END + ")",
            lambda m: self._date(m[4] or m[6], m[3] or m[5], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)\.?(?:[/.](\d\d?)\.?)?(?:[/.-]\d{{2,4}})?{DASH}"
            + r"(\d\d?)([/.]) ?(\d\d?)\.?(?:(?:\4|-| )(\d{4}|\d\d))?"
            + END,
            self._date_range,
        )
        # "Seneste17-07-2017" of a page that lost its space.
        yield (
            rf"(?:{START}|(?<=[a-zæøå]{{3}}))" + r"(\d\d?)([/.-])(\d\d?)(?:\2 ?| )((?:19|20)\d\d)(?!\w|[.,-]\d)",
            self._full_date,
        )
        yield START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END, self._short_date
        yield (
            START + r"(\d\d?)/(\d\d?)(?: ?- ?|, )((?:19|20)\d\d|(?<=-)\d\d)" + END,
            lambda m: self._date(m[1], m[2], m[3]),
        )
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield (
            START + r"(\d\d?)\. ?(\d\d?)(?:\.(?= [a-zæøå]|[,;)]))?" + END,
            lambda m: (
                self._date(m[1], m[2])
                if re.search(rf"(?i)(?<!\w)(?:den|d\.?|forfalder|frist|pr\.?|{ANY_DAY}):? ?$", before(m))
                and m[2] != "00"
                else None
            ),
        )
        yield (
            START + r"(0[1-9]|1[0-2])/(20\d\d)" + END,
            lambda m: (
                f"{self.language.months[int(m[1]) - 1]} {self._year(m[2])}"
                if re.search(
                    r"(?i)(?<!\w)(?:til|fra|siden|synet|t\.?o\.?m\.?|gyldig|best før:?|utløper|udløber|exp:?) $",
                    before(m),
                )
                else None
            ),
        )
        # "Fra 1.7. gælder", "31.12: lukket".
        yield (
            (
                r"(?:(?<![^\n])|(?<=\b[Ff]ra )|(?<=\b[Tt]il )|(?<=\b[Ss]iden ))"
                r"(\d\d?)\.(\d\d?)(?:(\.)(?= [a-zæøå])|(?=:(?: |$)))"
            ),
            lambda m: self._date(m[1], m[2]) if (m[3] and before(m).strip()) or int(m[1]) > 24 else None,
        )
        yield (
            START + rf"(\d\d?){nth}(?:{DASH}|( og | eller |, | til |/))(\d\d?){nth} ?({MONTH}){MONTH_STOP}{YEAR}(?!\w)",
            lambda m: (
                f"{self._nth(m[1])}{self._link(m[2] or '-')}{self._nth(m[3])} {self._month(m[4])}{self._of(m[5])}"
                if is_date(m[1]) and is_date(m[3])
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<=[a-zæøå]{{2}}))(\d\d?){nth}[ -]?({MONTH}){MONTH_STOP}(?:-(?=\d{{4}}))?{YEAR}(?!\w)",
            lambda m: f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3])}" if is_date(m[1]) else None,
        )
        # "November 12" in the order of English.
        yield (
            rf"(?<![\w-])(?<!\d )(?<!\d\. )({MONTH})\.? (\d\d?)(?!\d)(st|nd|rd|th)?(?:, ?((?:19|20)\d\d))?(?!\w|,\d)",
            lambda m: (
                f"{self._nth(m[2])} {self._month(m[1])}{self._of(m[4])}"
                if is_date(m[2]) and (m[3] or m[4] or (m[1][0].isupper() and re.match(r"\s*$|,", after(m))))
                else None
            ),
        )
        yield (
            (
                r"(?<![\w-])((?i:jan|febr?|mar|apr|jun|jul|aug|sept?|okt|nov|dec))\.?(?=/| (?:19|20)?\d\d(?!\d))"
                r"|(?:(?<=\bi )|(?<=fra )|(?<=til )|(?<=siden )|(?<=imo )|(?<=medio ))"
                r"(jan|febr?|apr|aug|sept?|okt|nov|dec)(?!\w)(?:\.(?= [a-zæøå]))?"
            ),
            lambda m: self._month(m[1] or m[2]),
        )
        # "Sommeren '98", "årgang '05".
        yield rf"(?<!\w){QUOTE}(\d\d)(?![\w'’´])", lambda m: self._number(m[1])
        yield r"(?<![\w-])([Qq])([1-4])(?!\w)", lambda m: f"{self._nth(m[2])} kvartal"
        yield START + r"((?:1[1-9]|20)\d\d)([-–/])(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years
        yield r"(?<![\w.])[dD]\.? ?(?=\d\d?(?:\.|/|\s*$|[ ?!,;)](?! ?\d)| ?(?:" + MONTH + r")|\s?[-–]\s?\d))", self._the

    def _ordinals(self) -> Iterable[Step]:
        """Ordinals: "2. sal", "den 3. og 4.", "1.-3. klasse". A point that ends the sentence makes no ordinal."""
        yield (
            START + r"(\d\d?)(?:\. ?(?:sal ?)?|,? (?:sal ?)?),? ?(t\.?v|t\.?h|mf)(?!\w)" + SHORT_STOP,
            lambda m: (
                f"{self._nth(m[1])}{' sal' if ' sal' in m[0] or '.sal' in m[0] else ''} {SIDES[m[2].replace('.', '')]}"
                if int(m[1]) < 30 and not is_foreign(m) and not re.match("[A-Za-z]*TV", m[2])
                else None
            ),
        )
        yield (
            r"(?<![\w.])([Ss])t(?:\.|uen)?,? ?(t\.?v|t\.?h|mf)(?!\w)" + SHORT_STOP,
            lambda m: f"{m[1]}tuen {SIDES[m[2].replace('.', '')]}",
        )
        yield (
            START + rf"(\d{{1,3}})\.?({DASH}| og | eller |/| til |, )(\d{{1,3}})\. ?(?={LOWER}|[,;)])",
            self._two_nth,
        )
        # "9. kl." is a class.
        yield rf"(?<=\d\. ){NTH_SHORT}\.?", lambda m: AFTER_NTH[m[1]]
        yield START + r"(\d{1,4})\. ?(?=([^\W\d_]+))", self._point
        yield (
            r"(?:(?<=\b[Dd]en )|(?<=\b[Dd]\. )|(?<=\b[Dd]\.)|(?<=\b[Dd] ))(\d\d?)(\.?)(?=\s*$|[ .!?,;:)](?! ?[\d%]))",
            lambda m: (
                f"{self._nth(m[1])}" + ("." if m[2] and re.match(r"\s*$|\s+[A-ZÆØÅ]", after(m)) else "")
                if is_date(m[1]) and (m[2] or not is_followed(after(m)))
                else None
            ),
        )
        yield START + rf"(\d{{1,3}})(?:{QUOTE}|-)?(?:nde|ende|te|de|ste)(?!\w)", lambda m: self._nth(m[1], after(m))
        yield START + r"([1-9])\. ?([a-eA-E]|g|G)(?=\s|[,.;:!?)]|$)", self._school

    def _laws(self) -> Iterable[Step]:
        yield (
            r"§§? ?(\d+)(?: ?([a-zA-Z])(?!\w))?(?:( ?[-–] ?| og )§? ?(\d+)(?: ?([a-z])(?!\w))?)?",
            lambda m: (
                f"paragraf {self._say(m[1])}{f' {m[2]}' if m[2] else ''}"
                + (f"{self._link(m[3])}{self._say(m[4])}{f' {m[5]}' if m[5] else ''}" if m[4] else "")
            ),
        )
        yield (
            r"(?i)(?<!\w)stk\.? ?(?=\d+(?![\w.]?\d| ?(?:kr|stk)(?!\w)))",
            lambda m: (
                self._like(m[0], "stykke ")
                if (re.search(r"(?i)(?:§|artikel|art\.) ?\d+[^.!?\n]{0,12}$|\bstk\. ?\d+ (?:og|eller) $", before(m)))
                else None
            ),
        )
        yield (
            r"(\d{1,3})[:,] ?(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{self._say(m[1])} vers {self._say(m[2])}" + (f" til {self._say(m[3])}" if m[3] else "")
                if BIBLE.search(before(m))
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            (
                rf"(?<!\w)([Kk])(?:l|lokken)[.:]{{0,2}} ?{CLOCK}(?:\.?{TO}(?:kl\.? ?)?{CLOCK})?"
                r"(?![\w%]|[.,:]\d| ?(?:kr|procent)\b)"
            ),
            lambda m: (
                f"{m[1]}lokken {self._clock(m[2], m[3])}"
                + (f"{self._joint(m, 4)}{self._clock(m[4], m[5])}" if m[4] else "")
            ),
        )
        yield (
            r"(?<!\w)([Kk])l\.? ?([01]\d|2[0-4])([0-5]\d)(?!\w|[.,:]\d)",
            lambda m: f"{m[1]}lokken {self._clock(m[2], m[3])}",
        )
        yield r"(?<!\w)([Kk])l\.? ?(?=(?:halv|kvart|ca|\d)(?!\w))", lambda m: f"{m[1]}lokken "
        yield (
            START + r"(\d\d?)\.(\d\d?)" + END,
            lambda m: f"{self._say(m[1])} {self._two(m[2])}" if ROOM.search(before(m)) else None,
        )
        # The time of a race.
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._clock(m[1], m[2])} komma {self._number(m[3])}",
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d)(?!\w|[.,:/-]\d| ?(?:km|m|kr|procent)\b)",
            lambda m: (
                f"{self._say(m[1])} {self._two(m[2])}"
                if (RACE.search(before(m)) and ":" in m[0]) or re.search(r"(?:km|meter|maraton) på $", before(m))
                else None
            ),
        )
        yield (
            r"(?:" + START + r"|(?<=\dT))([01]?\d|2[0-3])([:.])([0-5]\d)\2([0-5]\d)(?!\d)(?:Z|[+]\d\d:?\d\d)?(?!\w)",
            lambda m: (
                (None if m[2] == "." and not RACE.search(before(m)) else self._duration(m))
                if len(m[1]) == 1 or m[2] == "."
                else self._clock(m[1], m[3]) + (f" og {self._lasting(m[4], 'sek')}" if m[4] != "00" else "")
            ),
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)|(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?" + TO + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?"
            rf"(?![\w%]|[.,:/]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            rf"(?:{START}|(?<=\dT))([01]?\d|2[0-4]):([0-5]\d)" + END,
            lambda m: None if RATIO.search(before(m)) else self._clock(m[1], m[2]),
        )
        yield (
            START + r"([01]?\d|2[0-4])\.([0-5]\d)" + rf"(?![\w%]|[.,:/-]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock(m[1], m[2])
                if (m[1][0] == "0" and len(m[1]) == 2)
                or (len(m[1]) == 2 and m[2] in {"00", "15", "30", "45"} and not VERSION.search(before(m)))
                or BY_CLOCK.search(before(m))
                or AFTER_DATE.search(before(m))
                or (HOURS_NEAR.search(before(m)) and not VERSION.search(before(m)) and not is_followed(after(m)))
                or re.match(r" (?:om|i) (?:morgenen|aftenen|natten|eftermiddagen|formiddagen|morgen|aften)", after(m))
                else None
            ),
        )
        yield r"(?<=\d) ?t\.?(?= ?\d\d? ?m)|(?<=\d)h(?=\d)", lambda _: " timer"

    def _money_steps(self) -> Iterable[Step]:
        glued = longest_first(GLUED)
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            rf"{START}({N})(?:{DASH}({N}))?\s?({glued})(?!\w){SHORT_STOP}",
            lambda m: (
                (f"{self._number(m[1])} til " if m[2] else "") + self._scaled(m[2] or m[1], GLUED[m[3]]) + " kroner"
            ),
        )
        yield rf"(?<!\w)({glued})(?!\w){SHORT_STOP}", lambda m: f"{GLUED[m[1]]} kroner"
        yield rf"(?<![^\s(])[–−](?=(?:{N}) ?(?:{MONEYS}|{BIGS}|%))", lambda _: "minus "
        # "Nu kun 39,95".
        yield (
            START + r"(\d+)[.,](\d[05]|99)" + END,
            lambda m: (
                self._say(m[1]) + (f" {self._two(m[2])}" if m[2] != "00" else "")
                if m[1] != "0" and PRICE.search(before(m)) and not is_unit(after(m)) and not is_followed(after(m))
                else None
            ),
        )
        yield (
            (
                rf"(?<![^\W_])(-)?(?<!\d )(?<!\d)({SIGNS})\.?:?\s?({N})(?:{DASH}(?:{SIGNS})?\.?\s?({N}))?(?:,--?)?"
                rf"{big}{PERS}(?!\d|[^\W\d_]){SHORT_STOP}"
            ),
            self._sign_first,
        )
        yield (
            rf"{START}(?:({N})(?:\s?{MONEYS})?\.?{TO})?({N}){big}\s?({MONEYS})(?:\.? ?({MONEYS}))?{PERS}{UNIT_STOP}",
            self._money_last,
        )
        yield (
            r"(?<![\w./-])[Kk]r(?=[/.,;:!?) ]|$)(?:\.(?= ?[a-zæøå\d(/]|[,;)]))?",
            lambda m: None if is_foreign(m) else "kroner",
        )

    def _joined_words(self) -> Iterable[Step]:
        """Numbers that make one word with what follows: "90'erne", "36-årig", "8'er", "1800-tallet"."""
        yield (
            START + rf"(\d+)(?:{QUOTE}|-)?(er|ere|eren|erne|ernes|ers|erens)(?!\w)",
            lambda m: self._numeral(m[1], m[2]),
        )
        # "50- og 60-året", "1-, 2- og 3-årige".
        yield START + r"(\d+)-(?=,| (?:og|eller|til|hhv))", lambda m: f"{self._stem(m[1], '')}-"
        yield START + rf"(\d+)[-–](\d+)(?:-|{QUOTE})?({LOWER}{{3,}})", self._range_word
        yield START + r"\d(?:-\d){2,}" + END, lambda m: self._spell(m[0])
        yield (
            START + r"(\d+)[- ]?vær\.?(?= ?(?:lejl|hus|bolig|villa|rækkehus))",
            lambda m: f"{self._stem(m[1], '')}værelses",
        )
        yield START + r"(\d+(?:,\d+)?) ?%-?(s|ig|ige|igt)(?!\w)", lambda m: f"{self._glue(m[1])}procent{m[2]}"
        yield START + rf"(\d+(?:[.,]\d+)?)[-–—]({LOWER}{{2,}})", self._compound
        yield (
            START
            + r"(\d{1,4}) ?(års?(?:dag|dagen|alderen|fødselsdag|jubilæum|garanti)|årige?|årigt|tallet|tallets)(?!\w)",
            lambda m: self._stem(m[1], m[2]) + m[2],
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        big = rf"(?:\s?({BIGS})|\s?({UNIT}))?"
        yield r"½ (?=pris)", lambda _: "halv "
        yield (
            START + r"1/(2|4|8|16)[- ]?(finale\w*)",
            lambda m: {"2": "semi", "4": "kvart", "8": "ottendedels"}.get(m[1], "sekstendedels") + m[2],
        )
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?!\d){big}{UNIT_STOP}" + r"(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3])) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/])(-)?(\d+)? ?([½¼¾⅓⅔])(?=[-–]\d+[½¼¾]?)|(?<![\w.,/])(?:(\d+) ?)?([½¼¾⅓⅔]){big}{UNIT_STOP}",
            lambda m: self._fraction(m, m[2], *FRACTIONS[m[3]]) if m[3] else self._fraction(m, m[4], *FRACTIONS[m[5]]),
        )
        yield r"(?<=[½¼¾])[-–](?=\d)", lambda _: " til "
        # "1,5 time" is "halvanden".
        yield (
            START + r"1[.,]5 (?=(time|måned|uge|dag|år|million|milliard|mio|mia)(?:s|er)?(?!\w))",
            lambda m: "halvandet " if m[1] == "år" else "halvanden ",
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: f"{self._say(m[1])} over {self._say(m[2])}" if PRESSURE.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?) ?/ ?(5|6|10|12|13|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} ud af {self._say(m[2])}"
                if RATED.search(before(m)) or re.match(" (?:stjerner|point|rigtige|hjerter)", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+) ?: ?(\d+(?:[ .]\d{3})*)" + r"(?!\d|[.,:/-]\d|[^\W_]| ?=)",
            self._ratio,
        )
        yield START + r"\d{1,4}(?:/\d{1,4})+" + END, self._slashed

    def _ratio(self, m: re.Match[str]) -> str | None:
        first, last = self._say(m[1]), self._number(m[2])
        if RATIO.search(before(m)) or m[1] == "1" or " :" in m[0]:
            return f"{first} til {last}"
        if SCORE.search(before(m)) or re.fullmatch(r"[2-5]\d:[0-5]\d", m[0]):
            return f"{first} {last}"
        return None if re.match(r"\d\d?:[0-5]\d$", m[0]) and int(m[1]) < 25 else f"{first}, {last}"

    def _slashed(self, m: re.Match[str]) -> str | None:
        parts = m[0].split("/")
        if len(parts) == 2 and is_date(*parts):
            return None
        joint = " skråstreg " if len(parts) == 2 and len(parts[-1]) > 2 else " "
        return joint.join(self._number(part) for part in parts)

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "cirka "
        yield (
            (
                r"(?<=[\w)%]) ?([=×÷≥≤≈])(?<![a-zæøå]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\s)= ?(?=\d)", lambda _: "er lig med "
        yield r"(?<=\w) / (?=\w)", lambda m: " divideret med " if re.search(r"=[^=\n]*$", before(m)) else None
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d){SHORT_STOP}"
            ),
            self._size,
        )
        yield (
            START + r"(\d+) ?[xX×](?= ?[^\W\d_]{2}|[^\w\s]|\s?$)",
            lambda m: (
                f"{self._say(m[1])} X"
                if m[0][-1] == "X" and len(m[1]) > 2
                else f"{self._say(m[1], common=True)} {'gang' if m[1] == '1' else 'gange'}"
            ),
        )
        yield r"(?:(?<=[^\W\d_][. ])|(?<=[^\W\d_]\. )|^)[xX×] ?(?=\d)", lambda _: "gange "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and the word "nummer"."""
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "nummer "
        yield (
            r"(?<![\w'’])([Ss])(?:\. ?|(?<=s) )(?=\d+(?:[-–.,;)]|\s|$))",
            lambda m: f"{m[1]}ide " if not re.search(r"\d ?$", before(m)) else None,
        )
        yield r"(?<!\w)([Ss])tr\.? ?(?=(?:X*[SML]|\d+)(?!\w))", lambda m: f"{m[1]}tørrelse "
        yield r"(?<!\w)([Mm])ax\.? ?(?=\d)", lambda m: self._like(m[1], "maksimalt ")
        yield r"(?<!\w)([Nn])[Oo]\.? ?(?=\d)", lambda m: self._like(m[1], "nummer ")
        yield r"(?<![\w.])([Vv])[.] ?(?=\d(?!\d*[.]\d))", lambda m: f"{m[1]}ed "
        yield r"(?<![\w.])([Uu])\. ?(?=\d)", lambda m: f"{m[1]}nder "
        yield r"(?<![\w.])([Ff])\. ?(?=(?:1[89]|20)\d\d|\d\d?[./])", lambda m: f"{m[1]}ødt "
        yield r"(?<!\w)([Cc])a(?=\d)", lambda m: f"{m[1]}irka "
        yield r"Ø ?(?=\d)", lambda _: "diameter "
        # "Nørreg. 12", "Strandv. 5".
        yield (
            r"(?<!\w)([A-ZÆØÅ][a-zæøå]{2,}(?:er|es|e|s|ø|n|l|bro))(g|v)\. ?(?=\d)",
            lambda m: m[1] + ("gade " if m[2] == "g" else "vej "),
        )
        yield START + r"([248])K(?!\w)", lambda m: f"{self._say(m[1])} K"
        yield START + r"([12]\d0) ?C(?![\w-])", lambda m: f"{self._say(m[1])} grader"
        yield r"(?<=[^\W\d_])\+(?![\w+])", lambda _: " plus"
        # "SK 1421", "ALBA30", "D3-vitamin", "S20", "covid-19".
        yield (
            (
                r"(?<![\w.,/])([A-Za-zÆØÅæøå]+)(?:[-–]|(?<=\b[A-Z])\.(?=\d{3}))?(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Z]{1,3}|[a-z])?"
                r"(?:-(?=[a-zæøå]{2})|(?!\w))(?!,\d|[. ]\d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d{2,3}0)s(?!\w)", lambda m: self._decade(m[1], "erne")
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            START + r"(\d+\.\d\d?)" + END,
            lambda m: (
                self._points(m[1])
                if (VERSION.search(before(m)) or re.fullmatch(r"\d\.0", m[1])) and not is_unit(after(m))
                else None
            ),
        )
        yield START + r"(\d{1,3}) ?([A-Z])(?![\w²³'’&]|[.-]\w)", self._class
        yield (
            rf"(?<![\w.'’&-])([IVX]{{1,5}})\. (?=(?i:{longest_first(NEAR['ordinal'])})(?!\w))",
            lambda m: f"{self._nth(from_roman(m[1]), after(m))} ",
        )
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&-]|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)(?: ?(?:[\"”″]|'')|-?tommers?\b)(?=[ -]?(\w+)?)",
            lambda m: (
                f"{self._number(m[1], common=True)} {'tommer' + ('s' if m[0][-1] == 's' else '')}"
                if m[0][-1] in "rs"
                or (
                    (SCREEN.match(m[2] or "") or SCREEN.search(before(m)))
                    and not re.search(r"(?:^|[\s(])[\"”“][^\"”]*$", before(m))
                )
                else None
            ),
        )
        yield (
            (
                rf"{START}({N})(?:\s?{UNIT})?\.?(?:{DASH}| til )({N})(?:\s?({BIGS})\.?)?"
                rf"(?:\s?({UNIT}){PERS}{UNIT_STOP})?(?!\d|[.,:/]\d)"
            ),
            self._range,
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{2,3} ?[GT]B)",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            (
                rf"(?:(?<![\w/:-])(?<!\d[.,])|(?<=[A-Za-z][/:])|(?<=Ø))([-−–+](?=\d))?({N})(?:\s?({BIGS})\.?)?"
                rf"[\s-]?({UNIT}){PERS}{UNIT_STOP}"
            ),
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: f"{'plus' if m[1] == '+' else 'minus'} {self._number(m[2])}",
        )
        yield rf"(?<![\w.,])({N})\s?({BIGS}){SHORT_STOP}", lambda m: self._scaled(m[1], m[2])
        yield rf"(?:(?<![\w,/])(?<!\d\.)|(?<=[a-zæøå]{{2}}))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])\.?\s?[-–—]\s?(?=\d|{MONTH})", self._up_to
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punkt "
        yield r"(?<=[A-Za-z%]) ?/ ?(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])

    def _signs(self) -> Iterable[Step]:
        long_units = [unit for unit in UNITS if unit.isalpha() and len(unit) > 1]
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-]){SHORT_STOP}",
            lambda m: (
                None
                if (m[0] not in {"°", "%", "°C", "‰"} and is_foreign(m))
                or (m[0].rstrip(".") in {"mm", "ml"} and not MEASURED.search(before(m)))
                else UNITS[m[0].rstrip(".")][not re.search(r"(?i)(?<!\w)(?:per|pr\.?) $", before(m))]
            ),
        )
        yield (
            r"(?i)(?<=\ben )(pk|ds|fl|spsk|tsk|md)(?!\w)\.?|(?<=\bet )(stk)(?!\w)\.?",
            lambda m: UNITS[(m[1] or m[2]).lower()][0],
        )
        yield r"(?:(?<=\bhver )|(?<=\bsidste )|(?<=\bnæste ))md(?!\w)\.?", lambda _: "måned"
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "mere end "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "mindre end "
        yield r"[≥≤]\s?(?=\d)", lambda m: "mindst " if "≥" in m[0] else "højst "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield rf"(?<=[a-zæøå])\.?/({longest_first(w for w in PER if len(w) > 1)})(?!\w){SHORT_STOP}", self._slash_per
        yield (
            rf"(?<!\w)([Pp])(?:r\. ?|r |er )({PER_NAMES}|{longest_first(long_units)})(?!\w){SHORT_STOP}",
            lambda m: f"{m[1]}er {PER.get(m[2]) or UNITS[m[2]][0]}",
        )
        yield r"(?<![\w/.])([Pp])r(?:\.(?=\s?[\w(])|(?= [\w(]))", lambda m: f"{m[1]}er"

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])(S|s)t\. ?(?=([A-ZÆØÅ][\w]+))",
            lambda m: "Store " if m[2] in NEAR["store"] else "Sankt " if m[1] == "S" else None,
        )
        yield (
            rf"(?<![\w.])N[rR]\. ?(?=(?i:{longest_first(NEAR['place'])})(?!\w))",
            lambda _: "Nørre ",
        )
        yield r"(?<!\w)([Mm]|[Uu]|[Vv])/ ?(?=[^\W\d_])", self._slash_word
        yield rf"(?<![\w.@/-])({rules.LETTER}{{2,}})[-.]?nr(?![\w/])\.?(?!\w)", self._joined_nr
        # "M. fl." is taken before "m. altan".
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?![\w@&'’]|[-.]\w|/\w\w?(?!\w))", self._word
        yield rf"(?i)(?<![\w.@/-])(?:{words})(?<=\.)(?={LOWER}{{2}}|\d)", self._word
        yield r"(?:(?<=[a-zæøå)²\d][ ,])|(?<=[a-zæøå]\. ))([mv])\.? (?=[^\W_]{2})", self._letter_word
        yield (
            r"(?<=[\w.,)] )el\.(?= (?:[a-zæøå\d]|[A-ZÆØÅ](?!\w)))|(?<=\w )el(?= \d)",
            lambda _: "eller",
        )
        yield r"(?<=[a-zæøå\d,.!] )o(?= [a-zæøå\d]{2})", lambda m: None if is_foreign(m) else "og"

    # ---- numbers in words ----

    def _say(self, digits: str | int, *, common: bool = False) -> str:
        """The table has no "et" in "2.100" and "1.500"; only the last "et" goes with the noun."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        said = self.count(number, "%spellout-cardinal-neuter").replace("tusind hundrede", "tusind et hundrede")
        if 1100 <= number < 2000:
            said = f"et {said}"
        return re.sub(r"(?<!\w)et$", "en", said) if common else said

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _pairs(self, digits: str) -> str:
        """Four or more digits two by two, as people say a telephone: "tyve, nul fem"."""
        pairs = (digits[at : at + 2] for at in range(0, len(digits), 2))
        return ", ".join(self._spell(pair) if pair[0] == "0" or len(pair) == 1 else self._say(pair) for pair in pairs)

    def _groups(self, written: str) -> str:
        """Pairs where the writer's groups are even, else his groups digit by digit."""
        parts = re.findall(r"\d+", written)
        if all(len(part) % 2 == 0 for part in parts):
            return ", ".join(self._pairs(part) for part in parts)
        if len(parts) == 1 and len(digits := parts[0]) > 4:
            parts = [digits[at : at + 3] for at in range(0, len(digits), 3)]
        return ", ".join(self._spell(part) for part in parts) + (" X" if written.endswith("X") else "")

    @staticmethod
    def _split(written: str) -> tuple[str, str]:
        """The whole part and the decimals of a number as people write it."""
        digits = written.replace(" ", "")
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
            digits = digits.replace(".", "")
        elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", digits):
            digits = digits.replace(",", "")
        # "200,000" has the comma of English.
        digits = re.sub(r"^([1-9]\d{0,2}),000$", r"\g<1>000", digits)
        whole, _, decimals = digits.replace(".", ",").partition(",")
        return whole, decimals

    def _number(self, written: str, *, common: bool = False) -> str:
        whole, decimals = self._split(written)
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        if not decimals and re.fullmatch(r"1[1-9]\d\d", written):
            return self._year(whole)
        if not decimals:
            return self._say(whole, common=common)
        if decimals == "00" and len(whole) > 2:
            return self._say(whole, common=common)
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        return f"{self._say(whole, common=common)} komma {self._say(decimals) if short else self._spell(decimals)}"

    def _year(self, year: str) -> str:
        """The year 1954 is "nittenhundrede og fireoghalvtreds", and 2015 "to tusind og femten"."""
        number = int(year)
        return self.count(number, "%spellout-numbering-year") if 1100 <= number < 2000 else self._say(number)

    def _nth(self, digits: str | int, follows: str = "") -> str:
        """An ordinal. Only "anden" and "andet" go with the noun."""
        number = int(digits)
        if number in {100, 1000}:
            return "hundrede" if number == 100 else "tusinde"
        table = (
            "%spellout-ordinal-neuter"
            if follows and noun_is_neuter(f" {follows.strip()}")
            else "%spellout-ordinal-common"
        )
        # The table says "etogtredivte", and people "enogtredivte".
        return self.count(number, table).replace("etog", "enog")

    def _points(self, version: str) -> str:
        return " punkt ".join(self._say(part) for part in version.split("."))

    def _glue(self, digits: str) -> str:
        return self._number(digits).replace(" ", "")

    def _stem(self, digits: str, word: str) -> str:
        """A number in front of a word it grows together with: "enmands", but "etårig", "attenhundredetallet"."""
        return "en" if digits == "1" and word.startswith(tuple(DATA["one_en"])) else self._glue(digits)

    def _compound(self, m: re.Match[str]) -> str:
        number, word = m[1], m[2]
        if (
            len(re.sub(r"\D", "", number)) > 3
            and not number.endswith("00")
            and not word.startswith(("tal", "år", "kr"))
        ):
            return f"{self._number(number)}-{word}"
        if word in UNITS or word in WORDS:
            return f"{self._number(number)} {UNITS[word][1] if word in UNITS else WORDS[word]}"
        if "," in number or "." in number:
            return f"{self._number(number)} {word}"
        return self._stem(number, word) + word

    def _decade(self, digits: str, ending: str) -> str:
        """The nineties are "halvfemserne"."""
        century, tens = digits[:-2], digits[-2:]
        said = f"{self._year(century + '00')} og " if century and tens != "00" else ""
        if tens == "00" and century:
            return f"{self._glue(digits)}{ending}"
        return said + DATA["stems"][str(int(tens))] + ending

    def _numeral(self, digits: str, ending: str) -> str | None:
        """The names of numbers: "etter", "femmer", "tier", "90'erne"."""
        if ending.startswith("erne") and len(digits) in {2, 4} and digits[-1] == "0":
            return self._decade(digits, ending)
        number = int(digits)
        if str(number) in DATA["stems"]:
            return DATA["stems"][str(number)] + ending
        if number < 20 or number % 100 == 0:
            return self._glue(digits).removesuffix("e") + ending
        tens = DATA["stems"].get(str(number % 100 // 10 * 10))
        return re.sub(rf"{TENS}$", tens, self._glue(digits)) + ending if tens else None

    def _scaled(self, written: str, big: str) -> str:
        """A number with its thousands or millions: "50k", "2,5 mio"."""
        one, many = BIG.get(big, (big, big))
        if many == "tusind" and written.isdigit():
            return self._say(int(written) * 1000)
        return f"{self._number(written, common=True)} {one if written == '1' else many}"

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower().rstrip(".")] - 1]

    @staticmethod
    def _day(name: str) -> str:
        said = DAYS.get(name.lower().rstrip("."), name)
        return said.capitalize() if name[0].isupper() else said

    def _short_day(self, m: re.Match[str]) -> str | None:
        """The days. "Man" and "søn" are words too: "Det gør man. så ..." and "min søn, der ..."."""
        doubtful = m[1].lower() in {"man", "søn"} and not (
            (m[0][-1] == "." and re.match(r" ?(?:\d|kl|d\.|den )", after(m)))
            or re.search(r"(?:^|[\n,;:|(]) ?$", before(m))
        )
        return None if doubtful or (is_foreign(m) and not re.match(r"\s\d", after(m))) else self._day(m[1])

    def _of(self, year: str | None) -> str:
        if not year:
            return ""
        return f" {self._year(year if len(year) == 4 else ('19' if int(year) > 40 else '20') + year)}"

    @staticmethod
    def _is_day(digits: str) -> bool:
        return digits[:2] in {"19", "20"} and is_date(digits[6:], digits[4:6])

    def _the(self, m: re.Match[str]) -> str:
        return "Den " if m[0][0] == "D" else "den "

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        return f"{self._nth(day)} {self.language.months[int(month) - 1]}{self._of(year)}"

    def _full_date(self, m: re.Match[str]) -> str | None:
        if " " in m[0] and m[2] != "/" and not DATED.search(before(m)):
            return None
        return self._date(m[1], m[3], m[4])

    def _short_date(self, m: re.Match[str]) -> str | None:
        return None if m[2] == "." and VERSION.search(before(m)) else self._date(m[1], m[3], m[4])

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if sign == "." and not (year or ON_DAY.search(before(m))):
            return None
        if not month and self._is_fraction(m, 3):
            return None
        first = self._date(day, month) if month else self._nth(day)
        return f"{first} til {self._date(last, last_month, year)}"

    def _slash_date(self, m: re.Match[str]) -> str | None:
        if (
            not is_date(m[1], m[2])
            or re.match(r"[- ]?(?:finale|stjerner|point|rigtige|hjerter)", after(m))
            or is_unit(after(m))
            or (not ON_DAY.search(before(m)) and self._is_fraction(m, 1))
            or (RATED.search(before(m)) and m[2] in {"5", "6", "10", "12"})
            or PRESSURE.search(before(m))
            or (re.match(" (?:af |del)", after(m)) and self._is_fraction(m, 1))
        ):
            return None
        return self._date(m[1], m[2])

    @staticmethod
    def _is_fraction(m: re.Match[str], first: int = 2) -> bool:
        top, bottom = int(m[first]), int(m[first + 1 if first != 3 else 5])
        if top >= bottom or bottom not in {2, 3, 4, 5, 6, 8, 10, 12, 16}:
            return False
        if first == 2 and ON_DAY.search(before(m)) and not (m[4] or m[5]) and not re.match(" (?:af|del)", after(m)):
            return False
        return (top, bottom) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)} or bool(re.match(r" ?(?:af |del)", after(m)))

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if len(last) == 2 and sign != "/" and int(last) <= int(first[2:]):
            return None
        if len(last) == 4 and not re.match(r"1[1-9]|20", last):
            return None
        joint = " " if sign == "/" else " og " if BETWEEN.search(before(m)) else " til "
        return self._year(first) + joint + (self._year(last) if len(last) == 4 else self._number(last))

    def _clock(self, hour: str, minutes: str | None) -> str:
        said = self._say(hour)
        if not minutes or minutes == "00":
            return "nul nul nul" if minutes and int(hour) == 0 else said
        return f"{said} {self._two(minutes)}"

    def _two(self, digits: str) -> str:
        return self._spell(digits) if digits[0] == "0" else self._say(digits)

    def _duration(self, m: re.Match[str]) -> str:
        return f"{self._lasting(m[1], 'h')}, {self._lasting(m[3], 'min')} og {self._lasting(m[4], 'sek')}"

    def _lasting(self, digits: str, unit: str) -> str:
        return f"{self._say(digits, common=not UNITS[unit][2])} {self._unit_name(unit, str(int(digits)))}"

    @staticmethod
    def _link(written: str) -> str:
        return written if written.strip() in {"og", "eller", "til", ","} else " og " if written == "/" else " til "

    @staticmethod
    def _joint(m: re.Match[str], last: int) -> str:
        """The word between two ends: what stands there, or "og" after "mellem"."""
        written = re.search(r"\s(og|til)\s(?:kl\.? ?)?$", m.string[: m.start(last)][-12:])
        return f" {written[1]} " if written else " og " if BETWEEN.search(before(m)) else " til "

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, last, last_sign, last_minutes = m.groups()
        colon = ":" in {sign, last_sign}
        near = BY_CLOCK.search(before(m)) or HOURS_NEAR.search(before(m))
        if not minutes and not last_minutes:
            days = re.search(rf"(?i){ANY_DAY}\.?[ :]*$", before(m))
            return f"{self._say(hour)}{self._joint(m, 4)}{self._say(last)}" if days and "-" in m[0] else None
        if not colon and not near and not (minutes and last_minutes and re.search("[-–]", m[0])):
            return None
        return self._clock(hour, minutes) + self._joint(m, 4) + self._clock(last, last_minutes)

    # ---- ordinals ----

    def _king(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[2]) if m[2] else int(m[3])
        if m[2] and roman(number) != m[2]:
            return None
        ends = m[3] and not re.match(r"\s*[a-zæøå,;:)]", after(m))
        return f"{m[1].replace('Chr.', 'Christian')} den {self._nth(number)}{'.' if ends else ''}"

    def _two_nth(self, m: re.Match[str]) -> str | None:
        follows = after(m)
        ahead = before(m)
        named = NAMED.search(ahead)
        if named and not is_followed(f" {follows}"):
            return None
        # "Vestergade 19, 3. sal" has the number of a house.
        if m[2] == ", " and "., " not in m[0] and (named or re.search(r"(?<!\w)[A-ZÆØÅ][\w.]* $", ahead)):
            return None
        if follows[:1] in ",;)" and not re.search(r"(?i)\b(?:den|d\.) ?$", before(m)):
            return None
        end = "" if follows[:1] in ",;)" else " "
        return f"{self._nth(m[1], follows)}{self._link(m[2])}{self._nth(m[3], follows)}{end}"

    def _point(self, m: re.Match[str]) -> str | None:
        """Whether the point after a number makes an ordinal of it, told by the word behind it."""
        word, ahead = m[2], before(m)
        low = word.lower()
        named = low in NEAR["ordinal"] or re.match(NTH_SHORT, m.string[m.end() :])
        the = re.search(
            r"(?i)(?<!\w)(?:den|det|d\.|de|hver|hvert|sin|sit|deres|hendes|hans|vores|min|mit|som) ?$", ahead
        )
        follows = re.match(r" ?(?:og|eller|til) \d{1,3}\. ?[a-zæøå]", m.string[m.end() - 1 : m.end() + 20])
        if not named and (
            word[0].isupper() or starts_line(m) or len(m[1]) > 3 or (low in STOP and not (the or follows))
        ):
            return None
        if (NAMED.search(ahead) or STREET.search(ahead)) and not named and not the:
            return None
        if not named and ((len(low) < 3 and low not in STOP) or low in UNITS or low in WORDS or f"{low}." in WORDS):
            return None
        if len(m[1]) > 1 and m[1][0] == "0":
            return None
        return f"{self._nth(m[1], after(m))} "

    def _school(self, m: re.Match[str]) -> str | None:
        if (starts_line(m) and " " in m[0]) or NAMED.search(before(m)):
            return None
        return f"{self._nth(m[1])} {m[2] if m[2] in 'gG' else m[2].upper()}"

    def _post(self, m: re.Match[str]) -> str | None:
        """A postal number: "8000" is "otte tusind", "2100" "enogtyve hundrede", "5230" "tooghalvtreds tredive"."""
        first, last = [part for part in m.groups() if part]
        # "Copyright 2023 Nykøbing Avis" has a year.
        if first in {"19", "20"} and not (starts_line(m) or re.search(r"(?:,|DK-?) ?$", before(m))):
            return None
        if first + last in {"1000", "2000"} or (last == "00" and first[1] == "0"):
            return self._say(first + last)
        return f"{self._say(first)} {'hundrede' if last == '00' else self._two(last)}"

    # ---- money, units and shares ----

    def _amount(self, written: str, money: str, big: str | None = None) -> str:
        one, many, coin, neuter = MONEY[money]
        whole, decimals = self._split(written)
        if big:
            return f"{self._scaled(written, big)} {many}"
        if len(decimals) != 2:
            return f"{self._number(written, common=not neuter)} {one if whole == '1' and not decimals else many}"
        said = []
        if int(whole) or decimals == "00":
            said.append(f"{self._number(whole, common=not neuter)} {one if whole == '1' else many}")
        if decimals != "00":
            said.append(f"{self._say(int(decimals), common=True)} {coin}")
        return " og ".join(said)

    @staticmethod
    def _per(what: str | None) -> str:
        return f" per {PER[what]}" if what else ""

    def _slash_per(self, m: re.Match[str]) -> str | None:
        ahead = re.search(r"(?i)(\w+)\.?$", before(m) + m[0].partition("/")[0])
        known = ahead and (ahead[1].lower() in {"kr", "kroner", "øre"} or ahead[1] in UNITS)
        known = known or re.search(r"\d ?\w+\.?$", before(m) + m[0].partition("/")[0])
        return self._per(m[1]) if known else None

    def _sign_first(self, m: re.Match[str]) -> str:
        minus, money, one, two, big, per = m.groups()
        # "$19,662" has thousands.
        one = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1 \2", one)
        first = f"{self._number(one)} til " if two else ""
        return ("minus " if minus else "") + first + self._amount(two or one, money, big) + self._per(per)

    def _money_last(self, m: re.Match[str]) -> str:
        one, two, big, money, real, per = m.groups()
        whole = one and (self._amount(one, real or money) if len(self._split(one)[1]) == 2 else self._number(one))
        first = f"{whole}{self._joint(m, 2)}" if one else ""
        # "38,- €".
        return first + self._amount(two, real or money, big) + self._per(per)

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int) -> str:
        """The 1½ of "1½ time" is "halvanden time", "2½ kilo" "to et halvt kilo", "3/4 liter" "trekvart liter"."""
        *_, big, unit = m.groups()
        noun = [*BIG[big], 0] if big in BIG else UNITS.get(unit)
        neuter = bool(noun[2]) if noun else bool(noun_is_neuter(after(m)))
        one = "et" if neuter else "en"
        name = f" {noun[1] if whole and whole != '0' else noun[0]}" if noun else ""
        if bottom == 2:
            if whole == "1":
                return ("halvandet" if neuter else "halvanden") + (f" {noun[0]}" if noun else "")
            half = f"{one} {'halvt' if neuter else 'halv'}"
            if not whole and re.search(r"(?i)(?<!\w)(?:en|et) $", before(m)):
                half = half[3:]
            return (f"{self._say(whole)} {half}" if whole else half) + name
        if bottom == 4 and (whole or noun):
            quarter = "en kvart" if top == 1 else "trekvart"
            return (f"{self._say(whole)} {quarter}" if whole else quarter) + name
        part = {3: "tredjedel", 4: "fjerdedel"}.get(bottom) or f"{self._nth(bottom)}del"
        parts = f"{self._say(top, common=True)} {part}{'e' if top > 1 else ''}"
        return (f"{self._say(whole)} og {parts}" if whole else parts) + name

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        for number, own in ((one, unit_one), (two, unit_two if three else unit_two or unit), (three, unit)):
            if number:
                neuter = bool(UNITS[own or unit][2]) if own or unit else True
                said.append(
                    self._number(number, common=not neuter) + (f" {self._unit_name(own, number)}" if own else "")
                )
        return " gange ".join(said)

    @staticmethod
    def _unit_name(unit: str, *numbers: str | None) -> str:
        one, many, _ = UNITS[unit]
        return one if [n for n in numbers if n] == ["1"] else many

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        # "iPhone 5s" and "3 v" have a letter.
        if len(unit) == 1 and unit.isalpha() and DEVICE.search(before(m)):
            return None
        if unit == "s" and " " not in m[0] and re.fullmatch(r"(?:19|20)\d\d", number):
            return f"{self._year(number)}s"
        if unit == "s" and re.fullmatch(r"\d{3,4}", number):
            return f"{self._number(number)} sider"
        if unit == "t" and (per in {"uge", "md", "mdr", "måned", "dag"} or re.match(r"\.? \d\d? ?m", after(m))):
            unit = "h"
        if unit in {"v", "s", "m", "K"} and " " in m[0]:
            follows = after(m)
            if unit in {"v", "K"} or (
                unit == "m" and re.match(r" ?[^\W\d_]{3,}", follows) and before(m)[-3:].isupper()
            ):
                return None
        neuter = bool(UNITS[unit][2]) and not big
        said = self._scaled(number, big) if big else self._number(number, common=not neuter)
        lead = {"+": "plus ", None: ""}.get(sign, "minus ")
        return f"{lead}{said} {self._unit_name(unit, number if not big else '2')}{self._per(per)}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        if MODEL.search(ahead) and one.isdigit() and two.isdigit() and not unit:
            return f"{self._say(one)} {self._say(two)}"
        if DEVICE.search(ahead) or (" til " in m[0] and not (big or unit)):
            return None
        if re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two) and not (big or unit):
            noun = is_followed(follows)
            falls = int(one) >= int(two)
            nil = (one == "0" and len(two) == 1) or re.search(r"\d[-–]\d\d?[,;] ?$", ahead)
            shown = re.match(r" ?\(\d[-–]\d\D", follows) or SCORED.match(follows[1:12])
            if falls or ((nil or SCORE.search(ahead) or shown) and not noun):
                return f"{self._say(one)} {self._say(two)}"
        if re.fullmatch(r"(?:1[1-9]|20)\d\d", one) and re.fullmatch(r"(?:1[1-9]|20)\d\d", two) and not (big or unit):
            return self._year(one) + self._joint(m, 2) + self._year(two)
        if not (big or unit) and one.isdigit() and int(one) > max(99, int(self._split(two)[0])):
            return f"{self._number(one)} {self._number(two)}"
        neuter = (
            bool(UNITS[unit][2]) if unit else noun_is_neuter(follows) is not False and not (big or is_followed(follows))
        )
        if not unit and noun_is_neuter(follows):
            neuter = True
        return (
            self._number(one, common=not neuter)
            + self._joint(m, 2)
            + self._number(two, common=not neuter)
            + (f" {BIG[big][1]}" if big else "")
            + (f" {self._unit_name(unit, one, two)}" if unit else "")
            + self._per(per)
        )

    def _range_word(self, m: re.Match[str]) -> str | None:
        """A range in front of a word: "5-6-årige", "10-12-tiden", "10-20'ere"."""
        if m[3] in {"ere", "erne"}:
            return f"{self._say(m[1])} til {self._numeral(m[2], m[3])}"
        return f"{self._glue(m[1])} til {self._stem(m[2], m[3])}{m[3]}" if f"-{m[3]}" in m[0] else None

    def _plain(self, m: re.Match[str]) -> str | None:
        number, follows, ahead = m[1], after(m), before(m)
        if number.isdigit() and (len(number) > 6 or (number[0] == "0" and len(number) > 1)):
            return self._groups(number)
        whole, decimals = self._split(number)
        if whole != "1" and not (len(whole) > 2 and whole.endswith("01")):
            return self._number(number)
        if decimals:
            return self._number(number, common=not noun_is_neuter(follows))
        if (
            ahead.endswith("#")
            or NAMED.search(ahead)
            or (LABEL.search(ahead) and not is_followed(follows))
            or not (is_followed(follows) or re.match(" (?:af|ud af|i|på|til) ", follows))
        ):
            return self._number(number)
        # "TV 2" and "Uplift 1" are names, and so is what has a capital after it.
        if re.search(r"[^\s.!?] [A-ZÆØÅ][\w-]+ $", ahead):
            return self._number(number)
        return self._number(number, common=not noun_is_neuter(follows))

    @staticmethod
    def _up_to(m: re.Match[str]) -> str | None:
        ahead = before(m)
        # "22. februar - 15.00 - 17.00".
        if (
            " " in m[0]
            and re.search(rf"(?:{MONTH})(?: \d{{4}})?$", ahead)
            and re.match(r"\d\d?[.:]\d\d(?!\d)", after(m))
        ):
            return ", "
        if " " in m[0] and not re.match(rf"\d\d?(?:[.:/]\d|\.? {MONTH})|{MONTH}", after(m)):
            return None
        if re.search(rf"(?i)(?:\d|\d ?(?:{UNIT})|(?<!\w)(?:{MONTH}))$", ahead):
            return " til "
        return None if " " in m[0] else " "

    # ---- letters and words ----

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters + digits in UNITS and letters != "M":
            return UNITS[letters + digits][1]
        if letters in {"x", "X"}:
            return f"gange {self._say(digits)}"
        if (
            letters.lower() in {"kl", "nr", "ca", "kr", "max", "min", "d", "den", "stk", "og", "til"}
            or letters in MONEY
        ):
            return None
        is_count = digits[0] != "0" and (len(digits) < 4 or (len(digits) < 6 and digits.endswith("00")))
        said = self._say(digits) if is_count else self._groups(digits)
        if re.fullmatch(r"(?:19|20)\d\d", digits) and len(letters) > 2:
            said = self._year(digits)
        if points:
            said += f" punkt {self._points(points)}"
        end = "-" if m[0].endswith("-") else ""
        return f"{letters} {said}{f' {last.upper()}' if last else ''}{end}"

    def _class(self, m: re.Match[str]) -> str | None:
        """The letter of "6B", "5G" and "Nygade 21 A". A unit stays one, if no street is before it."""
        street = re.search(r"[A-ZÆØÅ][\w.]*[a-zæøå.] $", before(m))
        if (street and m[2] < "I") or (" " not in m[0] and m[2] not in UNITS):
            unit = {"A": "ampere"}.get(m[2]) if not street and int(m[1]) > 5 else None
            return f"{self._say(m[1])} {unit or m[2]}"
        return None

    def _roman(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[1])
        if roman(number) != m[1] or m[1] in {"XX", "XXX"}:
            return None
        if ROMAN_NEAR.search(before(m)):
            return self._say(number)
        # "I" is a word, and "X" may be anything.
        sure = len(m[1]) > 1 and re.search(r"[^\W\d_][a-zæøå]+ $", before(m))
        return self._say(number) if sure else None

    def _like(self, written: str, said: str) -> str:
        return self.language.capital(said) if written[0].isupper() else said

    @staticmethod
    def _joined_nr(m: re.Match[str]) -> str | None:
        """The number of a thing: "batchnr", "tel.nr.", "KVHX-nr."."""
        low = m[1].lower()
        thing = re.sub("hed$", "heds", WORDS.get(low) or WORDS.get(f"{low}.") or m[1])
        return None if m[0].lower() in WORDS else f"{thing}{'-' if m[1].isupper() else ''}nummer"

    def _slash_word(self, m: re.Match[str]) -> str:
        return self._like(m[1], {"m": "med ", "u": "uden ", "v": "ved "}[m[1].lower()])

    @staticmethod
    def _letter_word(m: re.Match[str]) -> str | None:
        """The "m." of "m. altan" and "bil m aircondition"; a "v" without its stop is mostly a letter."""
        if (
            is_foreign(m)
            or LABEL.search(before(m))
            or re.search(r"\d $", before(m))
            or (m[1] == "v" and "." not in m[0])
        ):
            return None
        return "med " if m[1] == "m" else "ved "

    def _word(self, m: re.Match[str]) -> str | None:
        written, follows = m[0], after(m)
        low = written.lower()
        name = next((w for w in (written, low, *(s for s in WORDS if s.lower() == low)) if w in WORDS), low)
        if is_foreign(m) and (low.isalpha() or not re.search("[æøåÆØÅ]", before(m)[-40:] + follows[:40])):
            return None
        # "Han er min. 3 cykler": a word at the end of a sentence, and no short form.
        if low.rstrip(".") in DATA["also_words"] and not (
            low[-1] == "." and re.match(r",? ?[a-zæøå\d]|[,;)]| [IVX]+(?!\w)", follows)
        ):
            return None
        if low in {"reg.", "np", "np.", "mp", "mp."} and not re.match(r" ?\d", follows):
            return None
        # "En ny bil. 3 cykler" has a car, and "jf. bil. 3" an appendix.
        if low == "bil." and not re.search(r"(?i)(?:^|[(:;\n] ?|\b(?:se|jfr?\.?|i|og|iflg\.?) )$", before(m)):
            return None
        if low == "min." and re.search(r"(?i)(?<!\w)(?:er|var|bliver|blev|og|som) $", before(m)):
            return None
        if low in {"min.", "mm", "mm.", "mp", "mp.", "ml", "ml.", "th.", "tv.", "th", "s."} and re.search(
            r"\d ?$", before(m)
        ):
            return None
        # "Fr. Matta" is a father.
        if written == "Fr." and not before(m).endswith("og "):
            return None
        # Short forms in capitals are mostly names: "MV", "ANG", "DEP".
        if written.isupper() and len(written) > 1 and written.isalpha() and written not in WORDS:
            return None
        said = WORDS[name] if low not in {"evt", "evt."} else self._maybe(follows)
        if said == "maksimalt" and re.search(r"(?i)(?<!\w)(?:en|den|din|vores|af) $", before(m)):
            said = "maksimal"
        said = self._like(written, said) if said[:1].islower() else said
        ends = written.endswith(".") and re.match(r"\s*$|\s+[A-ZÆØÅ]|\n", follows)
        return f"{said}." if ends and (low in DATA["can_end"] or not follows.strip()) else said

    @staticmethod
    def _maybe(follows: str) -> str:
        noun = re.match(r" [a-zæøå]{2,}?(?:(er|inger)|ing|tion|hed)(?!\w)", follows)
        return "eventuelt" if not noun else "eventuelle" if noun[1] else "eventuel"
