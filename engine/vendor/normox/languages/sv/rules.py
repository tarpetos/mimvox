"""Swedish of Sweden: "en" or "ett" goes with the noun after the number, all else is told by the words around it."""

import json
import re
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
NEUTER, COMMON, STOP = set(DATA["neuter"]), set(DATA["common"]), set(NEAR["stop"])
COUNTED = set(NEAR["counted"])
NUMBERS = "%spellout-cardinal-neuter"


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1 200 000", "1.200.000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:till|och|t\.?o\.?m\.?)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°])|(?![^\W_]|[²³]|\.[a-zA-Z]))"
SIGNS = "(?:" + longest_first(money for money in MONEY if not money[0].isalpha() or money.isupper()) + ")"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_]|-\w)"
MEASURES = rf"(?:gånger|{longest_first({unit[1] for unit in UNITS.values()})})(?!\w)"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?!\w))?"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:(?<!natt)(?<!dag)(?<!nad)(?<!cka)(?<!år)(?<!:-)\.(?= [a-zåäö(](?!\S*@)|[,;)]))?"
# The stop of a day or month, which often has a number behind it.
DAY_STOP = r"(?:\.(?=\s+[a-zåäö\d(]|[,;)/]))?"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
FULL_DAY = r"(?:(?:mån|tis|ons|tors|fre|lör|sön)dag(?:en|ar)?)"
CLOCK = r"([01]?\d|2[0-4])(?:[.:]([0-5]\d))?"
BY_CLOCK = after_word("clock", r"(?:[^\w\n]|\s(?:den|på|från|till|och|kl|mellan)\b){0,4}$")
HOURS_NEAR = after_word("clock", r"[^.!?\n]{0,45}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,30}$")
SCORED = after_word("score", r"(?!\w)")
CODE = re.compile(
    rf"(?i)(?:(?<![\w-])(?:{longest_first(NEAR['code'])})|[^\W\d_]{{2,}}[.-]?(?:nr|nummer)|[^\W\d_]*kod(?:en)?)(?!\w)"
    r"(?:[^\w\n]|\s(?:är|nr|nummer|med)\b){0,4}$"
)
LABEL = after_word("label", r"[.:]? $")
# English, Dutch, Danish or German around a short form.
FOREIGN = after_word("foreign", r"(?!\w)")
# "Kod på nyckelskåpet 3906", "koden till dörren är 4471".
DOOR = re.compile(r"(?i)(?<!\w)\w*kod(?:en)? (?:på|till|för|i) [a-zåäö ]{2,25}(?:\bär|:)? ?$")
PRICE = re.compile(r"(?i)(?:pris\w*:?|(?<!\w)(?:nu|förut|endast)) (?:nu |förut |endast )?$|pris:$")
SECTION = re.compile(r"(?i)(?<!\w)(?:avsnitt|kapitel|kap\.|punkt|paragraf|figur|fig\.|tabell|version) $")
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
SIDE = {"L": "längd", "B": "bredd", "H": "höjd", "D": "djup"}
POWER, IS, LONE = (after_word(kind, r" $") for kind in ("power", "is", "lone"))
PART = after_word("part", "$")
ARRIVED = re.compile(r"(?i)(?<!\w)(?:kom|kommer|gick|går|till|från|efter) $")
FINE = re.compile(rf" (?:{longest_first(NEAR['fine'])})(?!\w)")
ADDRESS = re.compile(rf"(?i)\w*(?:{longest_first(NEAR['address'])}) $")
SCREEN = after_word("tv", r"(?!\w)")
NET = re.compile(rf"(?i)(?:{longest_first(NEAR['data'])})(?!\w)")
ROMAN_NEAR = after_word("roman", r" $")
RATED = re.compile(r"(?i)(?:betyg|poäng|ger|gav|får|fick|rätt|skala|omdöme)[^.!?\n]{0,25}$")
RATIO = re.compile(r"(?i)(?:skala|förhållande|förhållandet|ratio|blanda|utväxling|proportion\w*)[^.!?\n]{0,30}$")
RACE = re.compile(
    r"(?i)(?<!\w)(?:i mål|tiden|tid|sprang|sprungit|löptid|segertid|milen|loppet|pers|personbästa|\w*maran?"
    r"|\w*maraton)(?!\w)[^.!?\n\d]{0,20}$"
)
MONTHS_NEAR = re.compile(
    r"(?i)(?<!\w)(?:(två|tre|fyra|fem|sex|sju|åtta|nio|tio|elva|tolv|några|flera|många)|per|förra|en|hela|denna|var) $"
)
DATED = re.compile(r"(?i)(?:datum|daterad|dat\.|född|den|ändrad|uppdaterad|uppdat\.|uppd\.|publicerad)[ :(]*$")
VERSION = re.compile(r"(?i)(?:version\w*|ver|v|ios|android|firmware|build|kap\w*|avsnitt|punkt|\w+OS)\.? ?$")
ODDS = re.compile(r"(?i)odds\w*[ :]+(?:på |är |var )?$")
RINGING = re.compile(r"(?i)(?:ring\w*|larma\w*|nummer|numret|nr|sms|sos|via|samtal\w*|telefon)[^.!?\n\d]{0,20}$")
PRESSURE = re.compile(r"(?i)(?:blodtryck\w*|bltr\.?|övertryck)[^.!?\n]{0,25}$")
ON_DAY = re.compile(
    r"(?i)(?<!\w)(?:den|senast|till|från|från och med|t\.?o\.?m\.?|fr\.?o\.?m\.?|efter|före|innan|sedan|datum|född"
    rf"|deadline|(?:{longest_first(DAYS)})\.?|{FULL_DAY})[ :,(]*$"
)
BETWEEN = re.compile(r"(?i)(?<!\w)mellan (?:(?:åren|kl|kl\.|klockan) )?$")
BIBLE = re.compile(r"(?i)(?:joh|matt|mark|luk|rom|kor|mos|psalm|ps|apg|jes|ordspr|upp|gal|ef|fil|hebr|petr)\w*\.? $")
DECADE = re.compile(r"tal(?:et|ets|en|s)?(?![a-zåäö])|tals\w+")
ADJECTIVE = re.compile(
    rf"(?:{longest_first(DATA['adjectives'])})|\w{{2,}}(?:ig|lig|isk|sam|bar|ad|iv|ell|är|ös)(?:a|e)?|\w{{3,}}(?:nde|dda)"
)
NEUTER_ADJECTIVE = re.compile(
    rf"(?:{longest_first(DATA['neuter_adjectives'])})|\w{{2,}}(?:ig|isk|sam|bar|iv|ell|ös|a)t"
)
# Endings of nouns with "ett" and with "en", one or many.
NEUTER_END = re.compile(
    rf"\w+(?:{longest_first(DATA['tails'])}|(?:{longest_first(word for word in NEUTER if len(word) > 3)})n?"
    r"|(?<!l)(?:eri|erier|eer|ium|ier|um|ment|skop|gram|tek)|[aeio]nde|[aeio]nden)s?"
)
COMMON_END = re.compile(r"\w+(?:or|ar|er|ing|het|tion|sion|are|ist|else|dom|nad|lek|tet|ion|a|man|män|kund)s?")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*", "gånger")
    | dict.fromkeys("÷/:", "delat med")
    | {"+": "plus", "=": "är lika med", "≈": "är ungefär", ">": "är större än", "<": "är mindre än"}
    | {"≥": "är större än eller lika med", "≤": "är mindre än eller lika med"}
)
LINKS = r"(?:se|com|nu|org|net|eu|fi|no|dk|io|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
# How an adjective ends after "det", "ett" and "en": "det s k krysset", "ett så kallat".
SIDES = {"S": "Södra", "N": "Norra", "Ö": "Östra", "V": "Västra", "L": "Lilla", "St": "Stora"}
CALLED = {"en": "så kallad", "ett": "så kallat"}


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_foreign(m: re.Match[str]) -> bool:
    ahead, follows = before(m)[-26:], after(m)[:26]
    # Without the words cut in two.
    whole = ahead[ahead.find(" ") :] if len(ahead) == 26 else ahead
    return bool(FOREIGN.search(f"{whole} {follows[: follows.rfind(' ')] if len(follows) == 26 else follows}"))


def is_letter(m: re.Match[str]) -> bool:
    """Whether "d" or "m" is the letter of "vitamin d" or "storlek m"."""
    return bool(LABEL.search(before(m)) or LONE.search(before(m))) or is_foreign(m)


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def noun_is_neuter(text: str) -> bool | None:
    """Whether the noun at the start of a text goes with "ett", or None when nothing tells it."""
    found = None
    for word in re.findall(r" ?([^\W\d_]+(?:-[^\W\d_]+)*)", re.split(r"[^\w -]|\d", text)[0])[:4]:
        low = word.lower()
        if low in STOP:
            break
        if low in COMMON:
            return False
        if low in NEUTER or (low.endswith("n") and low[:-1] in NEUTER):
            return True
        if NEUTER_ADJECTIVE.fullmatch(low):
            return True
        if ADJECTIVE.fullmatch(low) and not NEUTER_END.fullmatch(low):
            found = False
            continue
        if NEUTER_END.fullmatch(low):
            return True
        return False if COMMON_END.fullmatch(low) else found
    return found


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))


def is_followed(text: str) -> bool:
    """Whether a noun or its adjective stands right after a number."""
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


SHORT_DAYS = {
    "må": "måndag", "ti": "tisdag", "on": "onsdag", "to": "torsdag", "fr": "fredag", "lö": "lördag", "sö": "söndag"
}  # fmt: skip


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._laws()
        yield from self._times()
        yield from self._money_steps()
        yield from self._joined_words()
        yield from self._shares()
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
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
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
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
            ),
            lambda m: m[0],
        )
        yield r"(?<!\w)7[- ]?(?:[Ee]leven|ELEVEN)(?!\w)", lambda _: "Seven Eleven"
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "tjugofyra sju"
        yield r"<3+(?!\d)", lambda m: m[0]
        yield r"(?<=[^\W\d][.!?] )8-?\)(?=\s|$)|(?<=[^\W\d] )8-?\)(?=\s*$)", lambda m: m[0]
        yield r"(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "5.2. Inledning" at the start of a line is a section, and "Wilson, WY 83014" a place in America.
        yield (
            r"(?:(?<![^\n])|(?<=^[-*•] )|(?<=\n[-*•] ))((?:1[0-2]|\d)(?:\.[1-9]\d?)+)\.(?= +[A-ZÅÄÖ])",
            lambda m: f"{self._points(m[1])}.",
        )
        yield (
            r"(?<![\w.,/-])(\d\d?\.\d\d?)(?!\w|[.,]\d)",
            lambda m: self._points(m[1]) if SECTION.search(before(m)) else None,
        )
        yield rf"(?<=, )({STATE}) (\d{{5}})(?![\w-]|[.,]\d)", lambda m: f"{m[1]} {self._spell(m[2])}"
        # "SKATM-2010-21-14".
        yield (
            r"(?<![\w.,/-])([A-ZÅÄÖ]{2,})((?:-\d{1,4}){2,})(?![\w-]|[.,/]\d)",
            lambda m: f"{m[1]} {', '.join(self._number(part) for part in m[2][1:].split('-'))}",
        )
        # The colour "S 1002-Y".
        yield (
            r"(?<!\w)S (\d\d)(\d\d)-([YRBGN]\d{0,2}[YRBG]?)(?!\w)",
            lambda m: f"S {self._two(m[1])} {self._two(m[2])}-{m[3]}",
        )
        yield (
            r"(?<!\w)[LBHD](?: ?[x×] ?[LBHD]){1,2}(?!\w)",
            lambda m: " gånger ".join(SIDE[side] for side in re.findall("[LBHD]", m[0])),
        )
        yield r"\[[^\]\s]{1,20} [^\]\n]{0,80}=[^\]\n]{0,80}\]", lambda m: m[0]
        yield (
            rf"(?<![\w-])((?:{longest_first(DATA['kings'] + DATA['queens'])})) ([IVX]+)(?![\w-])",
            self._king,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<=ISO )(\d{4,5})[-:]((?:19|20)\d\d)" + END,
            lambda m: f"{self._say(m[1])}, {self._year(m[2])}",
        )
        # "*131#" of telephone companies.
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "stjärna", "#": "fyrkant"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            rf"{START}(?:{longest_first(HELP)})(?!\w| \d|[-.,/:]\d)",
            lambda m: (
                None
                if re.match(rf"\s?(?:{UNIT}|{MONEYS}|(?:{longest_first(COUNTED)})(?!\w))", after(m))
                or (re.match(" [a-zåäö]", after(m)) and is_followed(after(m)) and not RINGING.search(before(m)))
                else HELP[m[0]]
            ),
        )
        # The help lines of other countries are said so only where somebody calls them.
        yield (
            (
                r"(?i)(?<!\w)(ring (?:(?:genast|bara|nu|då|till|på) )?)(110|911|999)"
                r"(?=[.!?,]|$| (?:om|nu|genast|direkt)\b)"
            ),
            lambda m: m[1] + self._spell(m[2]),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(\d{1,3})[ -]?((?:\(0\))?[ -]?\d[\d -]{5,13}\d)(?!\w)",
            lambda m: (
                None if CODE.search(before(m)) else f"plus {self._spell(m[1])}, {self._groups(m[2].replace('(0)', ''))}"
            ),
        )
        yield (
            r"(?<![\w.,/:-])(\(?0(?!00)\d{1,3}\)?(?: ?[-–/] ?| )[1-9]\d(?:[ -]?\d){3,7}|0[1-9]\d{7,8})(?!\w|[.,-]\d)",
            lambda m: self._groups(m[1]),
        )
        yield START + r"123[ -]?\d{3}[ -]?\d\d[ -]?\d\d" + END, lambda m: self._groups(m[0], (3, 3, 2, 2))
        # A person's or a company's number.
        yield START + r"(?:19|20)?\d{6}[-+]\d{4}" + END, lambda m: self._groups(m[0])
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._groups(m[0])
                if (near := CODE.search(before(m)))
                and (
                    len(m[0]) > (3 if re.search("(?i)nr|nummer", near[0]) else 4)
                    or re.match("(?i)pin|lösen|ocr|\\w*kod", near[0])
                )
                and not re.match(rf" ?(?:{UNIT}|{MONEYS}|{MONTH})", after(m))
                else None
            ),
        )
        yield START + r"(?!(?:19|20)\d\d)\d{4}" + END, lambda m: self._groups(m[0]) if DOOR.search(before(m)) else None
        # "211 42 Malmö".
        yield (
            START + r"([1-9]\d\d) (\d\d)(?= [A-ZÅÄÖ][a-zåäö]+|  [A-ZÅÄÖ])",
            lambda m: self._groups(m[0]) if not re.match(rf" (?:{MONTH})", after(m)) else None,
        )
        yield (
            START + r"\d{3,4}-\d{4}" + END,
            lambda m: None if re.fullmatch(r"(?:1\d|20)\d\d-(?:1\d|20)\d\d", m[0]) else self._groups(m[0]),
        )
        yield START + r"0[1-9]\d{1,2}-\d{2,}" + END, lambda m: self._groups(m[0])
        yield START + r"(46) ?\(0\)([\d -]*\d)(?!\w)", lambda m: f"{self._spell(m[1])}, {self._groups(m[2])}"
        yield START + r"\d{4}-\d{6,}" + END, lambda m: self._groups(m[0])

    def _dates(self) -> Iterable[Step]:
        year = r"(?:,? ?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
        nth = r"(?:[:.]?[ea]|\.)?"
        dayname = rf"(?:{DAY}|{FULL_DAY}(?!\w))"
        yield (
            rf"(?i)(?<![\w-])({dayname})\.?{DASH}({dayname}){DAY_STOP}",
            lambda m: f"{self._day(m[1])} till {self._day(m[2])}",
        )
        # Short names of days that are words too: "må 8 mars", "på lö", "må-fr 10-18".
        short = f"(?i:{longest_first(SHORT_DAYS)})"
        yield (
            rf"(?<![\w-])({short})\.?{DASH}({short})(?![\w-])(?:\.(?= [a-z\d]))?",
            lambda m: (
                f"{self._like(m[1], SHORT_DAYS[m[1].lower()])} till {SHORT_DAYS[m[2].lower()]}"
                if m[0].lower() != "on-to"
                else None
            ),
        )
        yield (
            rf"(?<![\w-])({short})\.?(?=,? (?:den )?\d\d?(?:(?:[:.]?[ea]|\.)? ?{MONTH}|/\d\d?(?![\d/])))",
            lambda m: None if is_foreign(m) else self._like(m[1], SHORT_DAYS[m[1].lower()]),
        )
        yield (
            (
                rf"(?<=\b[Pp]å )({short})(?:( och |, | eller )({short}))?"
                r"(?=\s*(?:$|[?!,.)\n])| (?:kl|och|men|så|då)(?!\w))"
            ),
            lambda m: SHORT_DAYS[m[1].lower()] + (m[2] + SHORT_DAYS[m[3].lower()] if m[2] else ""),
        )
        yield (
            r"(?<![\w.-])([LlSs]ö)\.?(?= (?:kl(?!\w)|\d\d?(?:[.:]\d\d)?\s?[-–]))",
            lambda m: self._like(m[1], SHORT_DAYS[m[1].lower()]),
        )
        yield rf"(?<!\w)({DAY})-(?=,| och )", lambda m: f"{self._day(m[1])}s-"
        yield rf"(?i)(?<![\w-])({DAY})/({DAY}){DAY_STOP}", lambda m: f"{self._day(m[1])} och {self._day(m[2])}"
        yield rf"(?<!\w)({DAY})-([a-zåäö]{{3,}})", lambda m: f"{self._day(m[1])}s{m[2]}"
        # "Sju mån", "per mån", and no Monday.
        yield (
            r"(?<=\w )mån(?!\w)(?:\.(?= [a-zåäö\d(]|[,;)]))?",
            lambda m: (
                near and ("månader" if near[1] else "månaden" if near[0].lower() == "förra " else "månad")
                if (near := MONTHS_NEAR.search(before(m)))
                else None
            ),
        )
        # "I mån av plats" has no Monday, and "Tor" is a name.
        yield (
            rf"(?<![\w-])(?<!i )({DAY})(?:\.(?=\s+[a-zåäö\d(]|[,;:)/])|(?=\.?\s*$|[,.;:!?)]|\s+(?![A-ZÅÄÖ])))",
            lambda m: (
                None
                if (re.search(r"\d ?$|/$|(?<!\w)\w+ste $", before(m)) and m[1] == "mån") or is_foreign(m)
                else self._day(m[1])
            ),
        )
        yield (
            rf"(?i)(?<![\w-])({DAY}){DAY_STOP}(?=,? (?:\d|kl|den|em|fm|kväll|morgon|och|o|eller|el|{DAY})(?![a-zåäö]))",
            lambda m: self._day(m[1]) if m[1][0].isupper() and not m[1].isupper() else None,
        )
        yield (
            rf"(?i)(?<![\w-])({MONTH})\.?{DASH}({MONTH})\.?",
            lambda m: f"{self._month(m[1])} till {self._month(m[2])}",
        )
        # "2024-05-31", "31.5.2024", "31/5-24".
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?![^\W_]|[.,:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)(?:[/.](\d\d?))?(?:[/.-]\d{{2,4}})?{DASH}(\d\d?)([/.])(\d\d?)(?:(?:\4|-| )(\d{{4}}|\d\d))?"
            + END,
            self._date_range,
        )
        yield START + r"(\d\d)-(\d\d)-(\d\d)" + END, lambda m: self._date(m[3], m[2], m[1])
        yield (
            START + r"(\d\d)(\d\d)(\d\d)" + END,
            lambda m: self._date(m[3], m[2], m[1]) if DATED.search(before(m)) and int(m[3]) else None,
        )
        yield (
            START + r"(20\d\d)-(0[1-9]|1[0-2])" + END,
            lambda m: (
                f"{self.language.months[int(m[2]) - 1]}{self._of(m[1])}"
                if m[2] < "10" or DATED.search(before(m))
                else None
            ),
        )
        yield r"(?<![\d.,/-])(\d\d?)([/.-])(\d\d?)\2(\d{4})(?!\w|[.,-]\d)", lambda m: self._date(m[1], m[3], m[4])
        yield START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END, self._short_date
        yield (
            START + r"(\d\d?)/(\d\d?)(?: ?- ?| |(?<=\d)-)((?:19|20)\d\d|(?<=-)\d\d|\d\d(?=\W*$))" + END,
            lambda m: self._date(m[1], m[2], m[3]),
        )
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield (
            START + r"(0[1-9]|1[0-2])/(20\d\d)" + END,
            lambda m: (
                f"{self.language.months[int(m[1]) - 1]} {self._year(m[2])}"
                if re.search(
                    r"(?i)(?<!\w)(?:till|från|sedan|besiktad|besiktigad|t\.?o\.?m\.?|giltig|bäst före:?|exp:?) $",
                    before(m),
                )
                else None
            ),
        )
        # "Från 1.7. gäller", "31.12: stängt".
        yield (
            (
                r"(?:(?<![^\n])|(?<=\b[Ff]rån )|(?<=\b[Tt]ill )|(?<=\b[Ss]edan ))"
                r"(\d\d?)\.(\d\d?)(?:(\.)(?= [a-zåäö])|(?=:(?: |$)))"
            ),
            lambda m: self._date(m[1], m[2]) if (m[3] and before(m).strip()) or int(m[1]) > 24 else None,
        )
        yield (
            START + r"(\d\d?)\.(\d\d?)" + END,
            lambda m: (
                self._date(m[1], m[2])
                if re.search(r"(?i)(?<!\w)(?:den|HBL|dag|[a-zåäö]+dagen) $", before(m))
                and m[2] != "00"
                and not RATED.search(before(m))
                else None
            ),
        )
        yield (
            START + r"((?:19|20)\d\d)(\d\d)(\d\d)" + END,
            lambda m: self._date(m[3], m[2], m[1]) if int(m[3]) else None,
        )
        yield (
            START + rf"(\d\d?){nth}(?:{DASH}|( och | eller ))(\d\d?){nth} ?({MONTH})\.?{year}(?!\w)",
            lambda m: (
                f"{self._nth(m[1])}{m[2] or ' till '}{self._nth(m[3])} {self._month(m[4])}{self._of(m[5])}"
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            (
                rf"(?:{START}|(?<=[a-zåäö]{{2}}))(\d\d?){nth}[ -]?({MONTH})"
                rf"(?:\.(?= ?\d| [a-zåäö]|[,;)]))?(?:-(?=\d{{4}}))?{year}(?!\w)"
            ),
            lambda m: f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3])}" if is_date(m[1], "1") else None,
        )
        yield (
            r"(?<=\b[Dd]en )(\d\d?)(?: ?[:.]?[ea](?![\w-])|\.(?= [a-zåäö]))",
            lambda m: self._nth(m[1]) if is_date(m[1], "1") else None,
        )
        # "November 12" in the order of English.
        yield (
            (
                rf"(?<![\w-])(?<!\d )(?<!\d\. )({MONTH})\.? (\d\d?)(?:st|nd|rd|th)?(?:, ?((?:19|20)\d\d))?"
                r"(?![\w%]|[.,:/-]\d| ?[a-zåäö])"
            ),
            lambda m: (
                f"{self._nth(m[2])} {self._month(m[1])}{self._of(m[3])}"
                if (m[3] or (m[1][0].isupper() and "." not in m[0])) and is_date(m[2], "1")
                else None
            ),
        )
        yield (
            r"(?<![\w-])((?i:jan|febr?|apr|aug|sept?|okt|nov|dec))\.?(?= (?:19|20)?\d\d(?!\d))",
            lambda m: self._month(m[1]),
        )
        yield (
            (
                r"(?:(?<=\bi )|(?<=o\.m\. )|(?<=from )|(?<=tom )|(?<=till )|(?<=från )|(?<=sedan )|(?<=under ))"
                r"(jan|feb|febr|apr|aug|sept?|okt|nov|dec)(?!\w)(?:\.(?= [a-zåäö]))?"
            ),
            lambda m: self._month(m[1]),
        )
        # "Hösten -94", "sommaren '98", "V70 -08".
        yield (
            r"(?:(?<=[\w.] )['’´-](?=0|[4-9])|(?<=[A-Z]\d\d )-|(?<=[A-Z]\d )-)(\d\d)(?!\w|[.,:/-]\d| ?[%°]| grader)",
            lambda m: self._number(m[1]),
        )
        yield r"(?<!\w)['’´](\d\d)(?![\w'’´])", lambda m: self._number(m[1])
        # "Fredagen den 13" without a month.
        yield (
            rf"(?i)(?<!\w)({FULL_DAY},? den )(\d{{1,2}})(?![\w%]|[.,:/]\d| ?[-–] ?\d)",
            lambda m: m[1] + self._nth(m[2]) if is_date(m[2], "1") else None,
        )
        yield START + r"([1-4]):?a (?=advent|maj)", lambda m: f"{self._nth(m[1])} "
        yield START + r"([1-4]) (?=advent)", lambda m: f"{self._nth(m[1])} "
        yield r"(?i)(?<![\w-])q([1-4])(?!\w)", lambda m: f"{m[0][0]} {self._say(m[1])}"
        yield START + r"((?:1[1-9]|20)\d\d)([-–/])(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years

    def _laws(self) -> Iterable[Step]:
        yield (
            START + r"(\d+) ?kap(?!\w)\.? ?(?:(\d+) ?([a-z] )?§(?: (\d) ?st(?!\w)\.?)?)?",
            lambda m: (
                f"{self._nth(m[1])} kapitlet"
                + (f" {self._nth(m[2])} {(m[3] or '').upper()}paragrafen" if m[2] else "")
                + (f" {self._nth(m[4])} stycket" if m[4] else "")
            ),
        )
        yield (
            START + rf"(\d+)(?:{DASH}(\d+))? ?([a-z] )?§§?",
            lambda m: (
                self._nth(m[1]) + (f" till {self._nth(m[2])}" if m[2] else "") + f" {(m[3] or '').upper()}paragrafen"
            ),
        )
        yield r"§§? ?(?=\d)", lambda _: "paragraf "
        yield (
            START + r"((?:19|20)\d\d)/(\d\d):(\d+)" + END,
            lambda m: f"{self._year(m[1])} {self._say(m[2])}, {self._say(m[3])}",
        )
        yield (
            START + r"((?:1[5-9]|20)\d\d):(\d{1,4})" + END,
            lambda m: f"{self._year(m[1])}, {self._say(m[2])}",
        )
        yield START + r"(\d{1,4})/((?:19|20)\d\d)" + END, lambda m: f"{self._say(m[1])}, {self._year(m[2])}"
        yield (
            r"(\d{1,3}):(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{self._say(m[1])} vers {self._say(m[2])}" + (f" till {self._say(m[3])}" if m[3] else "")
                if BIBLE.search(before(m))
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        # "Fram klockan 1 timme" is no time of day.
        yield (
            r"(?<=[Kk]lockan )(\d\d?) (?=(timm|minut)\w+)",
            lambda m: f"{self._say(m[1], neuter=False)} ",
        )
        yield (
            r"(?i)(?<!\w)(från|före|efter|till|innan) ([01]?\d|2[0-4]) ?h(?!\w)",
            lambda m: f"{m[1]} klockan {self._say(m[2])}" if m[1].lower() != "efter" or int(m[2]) > 9 else None,
        )
        yield (
            rf"(?<!\w)([Kk])(?:l|locka?n)[.:]? ?{CLOCK}(?:{TO}(?:kl\.? )?{CLOCK})?(?![\w%]|[.,:]\d| ?(?:kr|procent)\b)",
            lambda m: (
                f"{m[1]}lockan {self._clock(m[2], m[3])}"
                + (f"{self._joint(m, 4)}{self._clock(m[4], m[5])}" if m[4] else "")
            ),
        )
        yield (
            r"(?<!\w)([Kk])(?:l|lockan)\.? ?([01]\d|2[0-4])([0-5]\d)(?!\w|[.,:]\d)",
            lambda m: f"{m[1]}lockan {self._clock(m[2], m[3])}",
        )
        yield (
            (
                r"(?<!\w)([Kk]lockan (?:(?:är|var|blev|blir) )?(?:nu |bara |redan |ungefär |cirka )?)"
                r"([01]?\d|2[0-4])[.:]([0-5]\d)(?![\w%]|[.,:]\d| ?(?:kr|procent)\b)"
            ),
            lambda m: f"{m[1]}{self._clock(m[2], m[3])}",
        )
        # The time of a race.
        yield (
            START + r"(\d\d?)\.([0-5]\d)\.([0-5]\d)" + END,
            lambda m: self._duration(m) if not VERSION.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d)(?!\w|[.,:/-]\d| ?(?:km|m|kr|procent)\b)",
            lambda m: f"{self._say(m[1])} {self._two(m[2])}" if RACE.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d),(\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._clock(m[1], m[2])} komma {self._number(m[3])}",
        )
        # "8.30-tiden".
        yield START + r"([01]?\d|2[0-4])[.:]([0-5]\d)-(?=[a-zåäö]{3})", lambda m: f"{self._clock(m[1], m[2])}-"
        yield (
            START + r"([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                self._duration(m)
                if len(m[1]) == 1
                else self._clock(m[1], m[2])
                + (f" och {self._lasting(m[3], 'sekund', 'sekunder')}" if m[3] != "00" else "")
            ),
        )
        # "2020-01-17 20:57" would sound like one number.
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?" + TO + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?"
            rf"(?![\w%]|[.,:/]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + r"(\d+)[:.,](\d\d)" + END,
            lambda m: f"{self._say(m[1])} komma {self._two(m[2])}" if ODDS.search(before(m)) else None,
        )
        yield START + r"([01]?\d|2[0-4]):([0-5]\d)(?! ?(?:kr(?!\w)|:-)|/)" + END, self._time
        yield (
            START + r"([01]?\d|2[0-4])\.([0-5]\d)" + rf"(?![\w%]|[.,:/-]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}|{MEASURES}))",
            lambda m: (
                self._clock(m[1], m[2])
                if (
                    m[1][0] == "0"
                    or (len(m[1]) == 2 and (m[2] in {"00", "15", "30", "45"} or ARRIVED.search(before(m))))
                )
                or BY_CLOCK.search(before(m))
                or re.match(r" på (?:morgon|kväll|natt|eftermiddag|förmiddag)", after(m))
                else None
            ),
        )
        yield (
            r"(?i)(?<=\d) ?(fm|em)(?!\w)\.?(?! i )",
            lambda m: " förmiddagen" if m[1].lower() == "fm" else " eftermiddagen",
        )
        yield (
            (
                r"(?:(?<=(på) )|(?<=(?:mån|tis|ons|tor|fre|lör|sön) )|(?<=tors )|(?<=dag )|(?<=morgon ))(fm|em)(?!\w)"
                r"(?:\.(?= [a-zåäö]))?"
            ),
            lambda m: ("förmiddag" if m[2] == "fm" else "eftermiddag") + ("en" if m[1] else ""),
        )
        # "2h15min".
        yield r"(?<=\d)h(?=\d)", lambda _: " timmar "

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        glued = longest_first(GLUED)
        yield (
            rf"{START}({N})(?:{DASH}({N}))?\s?({glued})(?!\w)",
            lambda m: (
                (f"{self._number(m[1])} till " if m[2] else "") + self._scaled(m[2] or m[1], GLUED[m[3]]) + " kronor"
            ),
        )
        # "16:50 kr" and "99:90" are prices.
        yield (
            START + rf"(\d+):(\d\d)(?: ?(?:kr(?!\w)|:-){PERS}|\s?/\s?({longest_first(PER)})(?!\w))",
            lambda m: self._amount(f"{m[1]},{m[2]}", "kr") + self._per(m[3] or m[4]),
        )
        yield (
            START + r"(\d+)[:,](\d\d) ?st(?!\w)\.?",
            lambda m: f"{self._say(m[1])} och {self._two(m[2])} styck" if m[2] != "00" else f"{self._say(m[1])} styck",
        )
        yield r"(?:(?<=\dkr )|(?<=\d kr )|(?<=:- ))st(?!\w)\.?", lambda _: "styck"
        yield (
            START + r"(\d+):(\d0|\d5)" + END,
            lambda m: (
                f"{self._say(m[1])} och {self._say(m[2])}" if int(m[1]) > 24 and not RATIO.search(before(m)) else None
            ),
        )
        yield rf"(?<!\w)({glued})(?!\w)", lambda m: f"{GLUED[m[1]]} kronor"
        yield (
            rf"(?<![^\W_])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}{PERS}",
            self._sign_first,
        )
        yield (
            rf"{START}(?:({N})(?:\s?{MONEYS})?{DASH})?({N}){big}\.?\s?({MONEYS})(?:\s({MONEYS}))?{PERS}{STOP_SIGN}",
            self._money_last,
        )
        yield r"(?<![\w./-])(?<!\b[fe] )[Kk]r(?=[/.,;:!?) ]|$)(?:\.(?= [a-zåäö]))?", lambda _: "kronor"
        yield rf"(?<!\w)(?<!\d )[Kk]r\.? ?({N})(?!\w|[.,]\d)", lambda m: self._amount(m[1], "kr")
        yield r"(?<=kr)/(?=\d)|(?<=:-)/(?=\d)", lambda _: " för "
        yield r"(?<=\d) ?[€$](?!\w)", lambda m: f" {MONEY[m[0].strip()][1]}"

    def _joined_words(self) -> Iterable[Step]:
        """Numbers that make one word with what follows: "50-talet", "36-årig", "8:an", "3:e"."""
        yield START + r"(\d+)[:.]?(an|ans|or|orna|ornas)(?!\w)", lambda m: self._numeral(m[1], m[2])
        yield (
            START + rf"(\d+):[ea]{DASH}(\d+):[ea](?!\w)",
            lambda m: f"{self._nth(m[1])} till {self._nth(m[2])}",
        )
        yield START + r"(\d+)\.([b-h])(?!\w|\.\w)", lambda m: f"{self._say(m[1])} {m[2]}"
        yield r"(?<=\d:e )min(?!\w)\.?", lambda _: "minuten"
        yield START + r"(\d+)-p(?!\w)", lambda m: f"{self._stem(m[1], 'pack')}pack"
        yield START + r"(\d+)[:.](e|a|sta|dra|dje|de|te|nde|es|as)(?!\w)", self._ending
        yield (
            START
            + r"(\d+)([ea])(?= (?:plats|pris|klass|gång|maj|advent|våning|omgång|hjul|person|halv|varv|dan|dag)\w*)",
            lambda m: self._nth(m[1], "e" if m[1] == "1" and m[2] == "e" else "a"),
        )
        yield (
            START + r"(\d+)(?:st|nd|rd|th)(?= (?!st)[a-z]{3})",
            lambda m: self._nth(m[1]) if m[0][-2:] != "st" else None,
        )
        # "50- och 60-talet", "1-, 2- och 3-åringar".
        yield START + r"(\d+)-(?=,| (?:och|eller|till|resp))", lambda m: f"{self._stem(m[1], '')}-"
        yield START + rf"(\d+){DASH}(\d+)-?([a-zåäö]{{3,}})", self._range_word
        yield (
            r"(?:(?<=typ )|(?<=Typ )|(?<=[a-z][A-Z][A-Z] )|(?<=Windows ))(\d+)-(?=[a-zåäö])",
            lambda m: f"{self._say(m[1])}-",
        )
        yield START + r"\d(?:-\d){2,}" + END, lambda m: self._spell(m[0])
        yield START + r"(\d+(?:,\d+)?) ?%-?(ig|iga|igt)(?!\w)", lambda m: f"{self._glue(m[1])}procent{m[2]}"
        yield (
            START + r"(\d+(?:,\d+)?)[-–]([a-zåäö]{2,})",
            lambda m: (
                self._stem(m[1], m[2]) + m[2]
                if len(m[1]) < 4 or m[1].endswith("00") or DECADE.match(m[2])
                else f"{(self._year if re.fullmatch(r'20\d\d', m[1]) else self._number)(m[1])}-{m[2]}"
            ),
        )
        yield START + r"(\d*\d0)(?: |- )?(tal(?:et|ets|s))(?!\w)", lambda m: self._stem(m[1], m[2]) + m[2]
        yield (
            START
            + r"(\d{1,3}) ?(års?(?:åldern|dag|dagen|jubileum|kalas|kontroll)|årig|åriga|årigt|åring|åringar)(?!\w)",
            lambda m: self._stem(m[1], m[2]) + m[2],
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        yield (
            START + r"1/(2|4|8|16)[- ]?(final\w*)",
            lambda m: {"2": "semi", "4": "kvarts"}.get(m[1], f"{self._part(int(m[1]))}s") + m[2],
        )
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?:\s?({UNIT}))?(?:-(?=[a-zåäö]))?" + END,
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/-])(\d+)? ?([½¼¾⅓⅔])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: f"{self._say(m[1])} genom {self._say(m[2])}" if PRESSURE.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?) ?/ ?(5|6|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} av {self._say(m[2])}"
                if RATED.search(before(m)) or re.match(" (?:stjärnor|poäng|rätt)", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+) ?: ?(\d+(?: \d{3})*)((?::\d+)*)" + END,
            lambda m: (" till " if re.search(r" :|:\d", m[0]) else ", ").join(
                self._say(part.replace(" ", "")) for part in re.split(r" ?: ?", m[0])
            ),
        )
        yield START + r"\d{1,4}(?:/\d{1,4})+" + END, self._slashed
        yield START + r"1 (?=av )", lambda m: None if LABEL.search(before(m)) else "en "

    def _slashed(self, m: re.Match[str]) -> str:
        parts = m[0].split("/")
        joint = " snedstreck " if len(parts) == 2 and len(parts[-1]) > 2 else " "
        return joint.join((self._year if re.fullmatch(r"20\d\d", part) else self._number)(part) for part in parts)

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "ungefär "
        yield (
            (
                r"(?<=[\w)%]) ?([=×÷≥≤≈])(?<![a-zåäö]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "Linsgryta x 3".
        yield r"(?:(?<=[^\W\d_)] )|(?<=[a-z]\. ))[x×] (?=\d)", lambda _: "gånger "
        yield r"(?<=\s)= ?(?=\d)", lambda _: "är lika med "
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d)"
            ),
            self._size,
        )
        yield (
            START + r"(\d+) ?([xX×])(?= [a-zåäö]|[^\w\s]|\s?$)|(?<![^\s(])(\d) x(?= [A-ZÅÄÖ])",
            lambda m: (
                f"{self._say(m[1])} X"
                if m[2] == "X" and len(m[1]) > 2
                else f"{self._say(m[1] or m[3])} gånger"
                if (m[1] or m[3]) != "1"
                else "en gång"
            ),
        )

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and the word "nummer"."""
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "nummer "
        yield r"(?<!\w)([Ss])(?:id|\.)\.? ?(?=\d)", lambda m: f"{m[1]}idan "
        yield r"(?<![\w.'’-])(?<!\d )s (?=\d)", lambda _: "sidan "
        yield r"(?<!\w)([Nn])[Oo]\.? ?(?=\d)", lambda m: "Nummer " if m[1] == "N" else "nummer "
        yield r"(?<!\w)(?:(v)\.? ?|(V)(?:\. ?| ))(?=\d\d?(?!\d|[.,:]\d))", lambda m: f"{m[1] or m[2]}ecka "
        yield (
            r"(?<![\w-])([^\W\d_]{2,}?)[.-]?[Nn][Rr](?:\.(?= ?[\da-zåäö:])|(?!\w))",
            lambda m: f"{self._like(m[1], DATA['stems'].get(m[1].lower(), m[1]))}nummer",
        )
        # "HT-23", "vt 2024".
        yield (
            r"(?<!\w)([HhVv])[Tt][- ]?'?((?:20)?\d\d)(?!\w)",
            lambda m: (
                ("höst" if m[1] in "hH" else "vår")
                + f"terminen {(self._year if len(m[2]) == 4 else self._number)(m[2])}"
            ),
        )
        yield r"(?<!\w)([Cc])a(?=\d)", lambda m: f"{m[1]}irka "
        yield r"(?<!\w)([Kk])l\.? ?(\d)([A-Fa-f])(?!\w)", lambda m: f"{m[1]}lass {self._say(m[2])} {m[3].upper()}"
        yield r"(?<!\w)F[-–]([3-9])(?!\w)", lambda m: f"F till {self._say(m[1])}"
        yield r"(?<!\w)([Åå])k\.? ?(?=\d|F[-–])", lambda m: f"{m[1]}rskurs "
        yield r"(?<![\w-])R[Vv]\.? ?(?=\d)", lambda _: "riksväg "
        yield r"Ø ?(?=\d)", lambda _: "diameter "
        yield (
            (
                r"(?<!\w)([A-ZÅÄÖ][a-zåäö]+[a-zåäö])(?:g(?<!borg)(?<!berg)(?<![aio]ng)|(?<=[aegnrs])(v)(?<!Gustav)(?<!Olav))"
                r"\. ?(?=\d)"
            ),
            lambda m: m[1] + ("vägen " if m[2] else "gatan "),
        )
        yield START + r"([345])g(?!\w)", self._net
        # "Core i9-12900K", "IEC 60364-8-1", "G+".
        yield (
            r"(?<![\w.,/-])([A-Za-z]{1,3})(\d\d?)-(\d{3,5})([A-Z]{0,2})(?!\w|[.,-]\d)",
            lambda m: f"{m[1]} {self._say(m[2])} {self._say(m[3])}" + (f" {m[4]}" if m[4] else ""),
        )
        yield START + r"[1-9]\d{3,5}(?:-\d\d?){2}" + END, lambda m: ", ".join(map(self._say, m[0].split("-")))
        yield r"(?<=[^\W\d_])\+(?![\w+])", lambda _: " plus"
        # "SK 1421", "ALBA30", "D3-vitamin", "S20", "covid-19".
        yield (
            (
                r"(?<![\w.,/])([A-Za-zÅÄÖåäö]+)-?(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Z]{1,3}|[a-z])?"
                r"(?:-(?=[a-zåäö]{2})|(?!\w))(?!,\d| \d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d\.0)(?!\w|[.,]\d)", lambda m: self._points(m[1]) if not is_unit(after(m)) else None
        yield (
            START + r"(\d{2,3}0)(?:['’]|(?<=[12]\d\d0))s(?!\w)|(?<=(?<!\w)the )(\d{1,3}0)s",
            lambda m: f"{self._stem(m[1] or m[2], 'talet')}talet",
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            r"(?i)(?<!\w)(bluetooth|version|android|windows|usb|ios|macos|ver\.|firmware) (\d+\.\d+)(?!\w)",
            lambda m: f"{m[1]} {self._points(m[2])}",
        )
        yield START + r"(\d{1,3}) ?([A-Z])(?![\w²³'’&]|[.-]\w)", self._class
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&-]|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?(?:[\"”″]|'')(?=[ -]?(\w+)?)",
            lambda m: (
                f"{self._number(m[1])} tum"
                if (SCREEN.match(m[2] or "") or SCREEN.search(before(m)))
                and not re.search(r"(?:^|[\s(])[\"”“][^\"”]*$", before(m))
                else None
            ),
        )
        # "iPhone 13 128 GB" has two numbers.
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT]B)",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N}){DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS})?"
                r"(?!\d|[.,:/]\d)"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            (
                rf"(?:(?<![\w.,/:])|(?<=[A-Za-z][/:])|(?<=Ø)|(?<=\dh)|(?<=\b[Cc]a))([-−–+](?=\d))?({N})(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: f"{'plus' if m[1] == '+' else 'minus'} {self._number(m[2])}",
        )
        yield rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}", self._big
        yield rf"(?:(?<![\w.,])|(?<=[a-zåäö]{{2}}))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])\s?[-–—]\s?(?=\d|{MONTH})", self._up_to
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punkt "
        yield r"(?<=[A-Za-z]) / (?=\d)", lambda _: ", "
        yield r"(?<=[A-Za-z%])/(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])

    def _signs(self) -> Iterable[Step]:
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "mer än "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "mindre än "
        yield r"(?<=\w)\s?[≥≤]\s?(?=\d)|[≥≤]\s?(?=\d)", lambda m: "minst " if "≥" in m[0] else "högst "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield (
            rf"(?<=[a-zåäö])/({longest_first(word for word in PER if len(word) > 1)})(?!\w)",
            lambda m: None if PART.search(before(m)) else self._per(m[1]),
        )
        yield (
            (
                rf"(?<=\b[Pp]er )(?:({longest_first(word for word in PER if len(word) > 1)})"
                rf"|({longest_first(word for word in UNITS if word.isalpha() and (word in 'hlm' or len(word) > 1))}))"
                r"(?!\w)"
                r"(?:\.(?= [a-zåäö]))?"
            ),
            lambda m: PER[m[1]] if m[1] else UNITS[m[2]][0],
        )
        yield rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])", lambda m: UNITS[m[0]][1]

    def _words(self) -> Iterable[Step]:
        yield r"(?<!\w)([Ss])\.? ?k\.?(?!\w)(?= ?[\w\"”'])", self._called
        yield (
            r"(?<![\w.])[Dd]r\.? ?(?=[A-ZÅÄÖ][a-zåäö])",
            lambda m: "Doktor " if m[0][0] == "D" and re.search(r"(?:^|[.!?] )$", before(m)) else "doktor ",
        )
        yield r"(?<![\w.])[Pp]rof\. ?(?=[A-ZÅÄÖ])", lambda _: "professor "
        # A short form with its stop at the end of a sentence leaves the stop.
        yield rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w|/\w\w?(?!\w))", self._word
        # "Arbetat bl.a.med".
        yield (
            r"(?<![\w.@/-])((?:[a-zåäö]{1,2}\.){2,3})(?=[a-zåäö]{2,}(?![\w.@]))",
            lambda m: f"{WORDS[m[1]]} " if m[1] in WORDS else None,
        )
        # "Arb.tid", "hyreslgh", "bokn.": pieces of long words.
        stems = longest_first(DATA["stems"])
        yield (
            rf"(?i)(?<![\w.@/-])({stems})\.([a-zåäö]{{3,}})(?![\w.@]\w)",
            lambda m: self._like(m[1], DATA["stems"][m[1].lower()]) + m[2],
        )
        yield (
            rf"(?<![\w.@/])([^\W\d_-]{{3,}})({longest_first(DATA['ends'])})(?!\w)(?!\s*$|\s+[A-ZÅÄÖ])",
            lambda m: m[1] + DATA["ends"][m[2]],
        )
        yield (
            r"(?<![\w.@/])([^\W\d_]{2,}(?:[tdljskv]|[nrlg]g)n(?<!oln)(?<!öln)(?<!ijn))\.(?=\s+[a-zåäö\d]|[,;:)]|\s*$)",
            self._ing,
        )
        # "Lör el sön", "5 el 6": before most other words it is electricity.
        yield (
            (
                rf"(?<=[\w.,] )el(?= (?:{DAY}|{longest_first(NEAR['or'])})(?!\w))|(?<=\d )el\.?(?= \d)"
                r"|(?<=[\w.,] )el\.(?= [a-zåäö\d])"
            ),
            lambda m: None if POWER.search(before(m)) else "eller",
        )
        yield r"(?<=[a-zåäö\d,.!] )o\.?(?= [a-zåäö\d])", lambda m: None if is_letter(m) else "och"
        yield (
            r"(?<=[a-zåäö] )[eä](?= [a-zåäö]{2})",
            lambda m: "är" if IS.search(before(m)) or (FINE.match(after(m)) and not is_letter(m)) else None,
        )
        yield rf"(?<!\w)([Dd])(?= (?:{longest_first(NEAR['it'])})(?!\w))", self._it
        yield (
            r"(?<=[a-zåäö][a-zåäö.] )m\.?(?= [A-ZÅÄÖa-zåäö][a-zåäö])",
            lambda m: None if is_letter(m) else "med",
        )
        yield (
            (
                r"(?i)(?<![\w.])(?:(fr)|(tom)|from)\.?"
                rf"(?= ?(?:\d\d?(?:[/.:]\d|:?e| ?{MONTH})|\d{{4}}|kl(?!\w)|{DAY}|(?!may|ma)(?:{MONTH})))"
            ),
            self._from_to,
        )
        yield r"(?<!\w)([Ee])\.? ?(?=[Kk]l\.? ?\d)", lambda m: self._like(m[1], "efter ")
        yield r"(?i)(?<![\w.])fr\.? ?(?=\d)", lambda m: self._like(m[0], "från ")
        yield (
            r"(?:(?<=förra )|(?<=nästa )|(?<=denna )|(?<=varje ))v(?!\w)\.?(?! [A-ZÅÄÖ])",
            lambda _: "vecka",
        )
        # "S. Vägen" is no person.
        yield (
            r"(?<!\w)(St|[SNÖVL])\. ?(?=[A-ZÅÄÖ][a-zåäö]*(?:gatan|vägen|hamnen|stationen|torget|kajen|g\.|v\.))",
            lambda m: f"{SIDES[m[1]]} ",
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, *, neuter: bool = True) -> str:
        """The table says "etthundra", and people "hundra". Only the last "ett" goes with the noun."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        said = "tusen" if number == 1000 else re.sub(r"^etthundra", "hundra", self.count(number, NUMBERS))
        return said if neuter else re.sub(r"ett$", "en", said)

    def _spell(self, digits: str) -> str:
        return " ".join(self.count(int(digit), NUMBERS) for digit in digits if digit.isdigit())

    def _groups(self, written: str, sizes: tuple[int, ...] = ()) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            sizes = sizes or ((3, 3, 2, 2) if re.fullmatch(r"07\d{8}", digits) else (3,) * (len(digits) // 3))
            parts, at = [], 0
            for size in sizes:
                parts.append(digits[at : at + size])
                at += size
            if rest := digits[at:]:
                parts = [*parts[:-1], parts[-1] + rest] if len(rest) == 1 else [*parts, rest]
        return ", ".join(self._spell(part) for part in parts) + (" X" if written.endswith("X") else "")

    @staticmethod
    def _split(written: str) -> tuple[str, str]:
        """The whole part and the decimals of a number as people write it."""
        digits = written.replace(" ", "")
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
            digits = digits.replace(".", "")
        elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", digits):
            digits = digits.replace(",", "")
        whole, _, decimals = digits.replace(".", ",").partition(",")
        return whole, decimals

    def _number(self, written: str, *, neuter: bool = True) -> str:
        whole, decimals = self._split(written)
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        if not decimals and re.fullmatch(r"1[1-9]\d\d", written):
            return self._year(whole)
        said = self._say(whole, neuter=neuter)
        if not decimals:
            return said
        if decimals == "00" and len(whole) > 2:
            return said
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        return f"{said} komma {self._say(decimals) if short else self._spell(decimals)}"

    def _year(self, year: str) -> str:
        """The year 2005 is "tvåtusen fem", and 2015 "tjugohundrafemton"."""
        number = int(year)
        return self.count(number, "%spellout-numbering-year") if number // 10 != 200 else self._say(number)

    def _nth(self, digits: str | int, ending: str = "a") -> str:
        table = "%spellout-ordinal-masculine" if ending == "e" else "%spellout-ordinal-neuter"
        said = self.count(int(digits), table).replace("hundra ", "hundra")
        return re.sub(r"^etthundra", "hundra", said)

    def _points(self, version: str) -> str:
        return " punkt ".join(self._say(part) for part in version.split("."))

    def _glue(self, digits: str) -> str:
        return self._number(digits).replace(" ", "")

    def _stem(self, digits: str, word: str) -> str:
        """A number in front of a word it grows together with: "enrummare", but "ettåring", "tretalet", "fyrdörrars"."""
        if DECADE.match(word) and re.fullmatch(r"(?:1[1-9]|2[01])\d\d", digits) and digits != "2000":
            return self._year(digits)
        if digits == "1" and not word.startswith(("å", "tal", "p")):
            return "en"
        if digits == "4" and word.startswith(tuple(DATA["fyr"])):
            return "fyr"
        return self._glue(digits)

    def _numeral(self, digits: str, ending: str) -> str | None:
        """The names of numbers: "ettan", "femman", "tian"."""
        number = int(digits)
        if number > 100:
            return None
        said = self._say(number)
        special = {"ett": "etta", "fem": "femma", "sex": "sexa", "sju": "sjua", "tolv": "tolva", "tjugo": "tjuga"}
        last = next((last for last in special if said.endswith(last)), "")
        if last:
            said = said.removesuffix(last) + special[last]
        elif said.endswith("io"):
            said = said[:-1] + "a"
        elif said[-1] != "a" or number == 2:
            said += "a"
        return said[:-1] + ending if ending.startswith("or") else said + ending[1:]

    def _ending(self, m: re.Match[str]) -> str | None:
        number, ending = int(m[1]), m[2]
        # "3.a Beskriv" and "paragraf 7.a" are parts of a text.
        if "." in m[0] and (not before(m).strip() or LABEL.search(before(m)) or re.match(r":? [A-ZÅÄÖ]", after(m))):
            return f"{self._say(number)} {ending}" if ending == "a" else None
        first = number % 10 in {1, 2} and number % 100 not in {11, 12}
        # "Den 1:a", "3:a plats", but "en 3:a", "2:a på Söder", "kom 1:a i loppet".
        noun = not re.match(r" (?:plats|pris|gång|omgång|våning|klass)", after(m))
        named = re.search(r"(?i)(?<!\w)(?:en|liten|fin|ljus|hyra|modern) $", before(m)) or (
            re.match(r" (?:på|i|om|med) ", after(m)) and not ON_DAY.search(before(m))
        )
        if ending in {"a", "as"} and noun and (not first or (number < 3 and named)):
            return self._numeral(m[1], "an").removesuffix("n") + ending[1:] if number <= 100 else None
        return self._nth(number, "e" if first and ending[0] == "e" else "a") + ("s" if ending in {"es", "as"} else "")

    def _scaled(self, written: str, big: str) -> str:
        """A number with its thousands or millions: "50k", "2,5 milj"."""
        name = BIG[big][1]
        if name == "tusen" and written.isdigit():
            return self._say(int(written) * 1000)
        return f"{self._number(written, neuter=name == 'tusen')} {self._scale(name, written)}"

    @staticmethod
    def _scale(name: str, *numbers: str | None) -> str:
        return name.removesuffix("er") if [n for n in numbers if n] == ["1"] and name != "tusen" else name

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        said = self.language.months[MONTHS[name.lower().rstrip(".")] - 1]
        return said.capitalize() if name[0].isupper() and said == name.lower() else said

    @staticmethod
    def _day(name: str) -> str:
        said = DAYS.get(name.lower().rstrip("."), name)
        return said.capitalize() if name[0].isupper() else said

    def _of(self, year: str | None) -> str:
        if not year:
            return ""
        return f" {self._year(year if len(year) == 4 else ('19' if int(year) > 40 else '20') + year)}"

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        return f"{self._nth(day)} {self.language.months[int(month) - 1]}{self._of(year)}"

    def _short_date(self, m: re.Match[str]) -> str | None:
        return None if m[2] == "." and VERSION.search(before(m)) else self._date(m[1], m[3], m[4])

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if sign == "." and not (year or ON_DAY.search(before(m))):
            return None
        first = self._date(day, month) if month else self._nth(day)
        return f"{first} till {self._date(last, last_month, year)}"

    def _slash_date(self, m: re.Match[str]) -> str | None:
        if (
            not is_date(m[1], m[2])
            or re.match(r"[- ]?(?:final|stjärnor|poäng|rätt)", after(m))
            or (not ON_DAY.search(before(m)) and self._is_fraction(m, 1))
        ):
            return None
        if (RATED.search(before(m)) and m[2] in {"5", "6", "10"}) or PRESSURE.search(before(m)):
            return None
        return self._date(m[1], m[2])

    @staticmethod
    def _is_fraction(m: re.Match[str], first: int = 2) -> bool:
        top, bottom = int(m[first]), int(m[first + 1])
        if top >= bottom or bottom not in {2, 3, 4, 5, 6, 8, 10, 16}:
            return False
        return (top, bottom) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)} or bool(
            re.match(r" ?(?:av |del|tum|[\"”])", after(m))
        )

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if len(last) == 2 and sign != "/" and int(last) <= int(first[2:]):
            return None
        if len(last) == 4 and not re.match(r"1[1-9]|20", last):
            return None
        joint = " " if sign == "/" else " och " if BETWEEN.search(before(m)) else " till "
        return self._year(first) + joint + (self._year(last) if len(last) == 4 else self._say(last))

    def _clock(self, hour: str, minutes: str | None) -> str:
        said = self._say(hour)
        if not minutes or minutes == "00":
            return "noll noll noll" if minutes and int(hour) == 0 else said
        return f"{said} {self._number(minutes)}" if minutes[0] != "0" else f"{said} {self._spell(minutes)}"

    def _two(self, digits: str) -> str:
        return self._spell(digits) if digits[0] == "0" else self._say(digits)

    def _duration(self, m: re.Match[str]) -> str:
        hours, minutes = self._lasting(m[1], "timme", "timmar"), self._lasting(m[2], "minut", "minuter")
        return f"{hours}, {minutes} och {self._lasting(m[3], 'sekund', 'sekunder')}"

    def _lasting(self, digits: str, one: str, many: str) -> str:
        return f"{self._say(digits, neuter=False)} {one if int(digits) == 1 else many}"

    @staticmethod
    def _joint(m: re.Match[str], last: int) -> str:
        """The word between two ends: what stands there, or "och" after "mellan"."""
        between = m.string[: m.start(last)]
        written = re.search(r"\s(och|till)\s(?:kl\.? )?$", between[-12:])
        return f" {written[1]} " if written else " och " if BETWEEN.search(before(m)) else " till "

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, last, last_sign, last_minutes = m.groups()
        if not minutes and not last_minutes:
            return None
        if ":" not in {sign, last_sign} and not (
            (minutes and last_minutes) or BY_CLOCK.search(before(m)) or HOURS_NEAR.search(before(m))
        ):
            return None
        if re.search(r"\s(?:och|till)\s", m[0]) and ":" not in {sign, last_sign} and not HOURS_NEAR.search(before(m)):
            return None
        return self._clock(hour, minutes) + self._joint(m, 4) + self._clock(last, last_minutes)

    def _time(self, m: re.Match[str]) -> str | None:
        if RATIO.search(before(m)):
            return None
        return self._clock(m[1], m[2])

    # ---- money, units and shares ----

    def _amount(self, written: str, money: str, big: str | None = None) -> str:
        one, many, coin, neuter = MONEY[money]
        whole, decimals = self._split(written)
        if big:
            return f"{self._scaled(written, big)} {many}"
        if len(decimals) != 2:
            single = whole == "1" and not decimals
            return f"{self._number(written, neuter=bool(neuter))} {one if single else many}"
        said = []
        if int(whole) or decimals == "00":
            said.append(f"{self._number(whole, neuter=bool(neuter))} {one if whole == '1' else many}")
        if decimals != "00":
            said.append(f"{self._say(int(decimals))} {coin}")
        return " och ".join(said)

    @staticmethod
    def _per(what: str | None) -> str:
        if not what:
            return ""
        return " styck" if PER[what] == "styck" else f" per {PER[what]}"

    def _sign_first(self, m: re.Match[str]) -> str:
        minus, money, one, two, big, per = m.groups()
        # "$19,662" has thousands.
        one = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1 \2", one)
        first = f"{self._number(one)} till " if two else ""
        return ("minus " if minus else "") + first + self._amount(two or one, money, big) + self._per(per)

    def _money_last(self, m: re.Match[str]) -> str:
        one, two, big, money, real, per = m.groups()
        first = f"{self._number(one)}{self._joint(m, 2)}" if one else ""
        # "38,- €".
        return first + self._amount(two, real or money, big) + self._per(per)

    def _part(self, bottom: int) -> str:
        """The name of a part: "tredjedel", "åttondel"."""
        said = self._nth(bottom)
        return said.removesuffix("de") + "del" if said.endswith("nde") else f"{said}del"

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int, unit: str | None) -> str:
        noun = UNITS[unit] if unit else None
        neuter = bool(noun[2]) if noun else bool(noun_is_neuter(after(m)))
        one = "ett" if neuter else "en"
        if bottom == 2:
            half = f"{one} {'halvt' if neuter else 'halv'}"
            said = f"{self._say(whole, neuter=neuter)} och {half}" if whole else half
            return said + (f" {noun[0 if not whole or whole == '1' else 1]}" if noun else "")
        parts = f"{self._say(top, neuter=False)} {self._part(bottom)}" + (
            "ar" if top > 1 and (whole or not noun) else ""
        )
        said = f"{self._say(whole, neuter=neuter)} och {parts}" if whole else parts
        return said + (f"s {noun[0]}" if noun and not whole else f" {noun[1]}" if noun else "")

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        for number, own in ((one, unit_one), (two, unit_two if three else unit_two or unit), (three, unit)):
            if number:
                said.append(self._number(number) + (f" {self._unit_name(own, number)}" if own else ""))
        return " gånger ".join(said)

    @staticmethod
    def _unit_name(unit: str, *numbers: str | None) -> str:
        one, many, _ = UNITS[unit]
        return one if [n for n in numbers if n] == ["1"] else many

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        # "5 v" are weeks, but "14 V" and "20 i" are not said here; "iPhone 5s" has a letter.
        if len(unit) == 1 and unit.isalpha() and (DEVICE.search(before(m)) or before(m).lower().endswith("one+ ")):
            return None
        if unit == "hp" and re.search(r"(?i)motor|bil|diesel|turbo|bensin|volvo|båt", before(m)[-25:] + after(m)[:12]):
            unit = "hk"
        if unit == "s" and re.fullmatch(r"\d{3,4}", number):
            unit = "sidor"
        neuter = bool(UNITS[unit][2]) and not big
        said = self._scaled(number, big) if big else self._number(number, neuter=neuter)
        lead = {"+": "plus ", None: ""}.get(sign, "minus ")
        return f"{lead}{said} {self._unit_name(unit, number if not big else '2')}{self._per(per)}"

    def _big(self, m: re.Match[str]) -> str | None:
        if m[2] in {"k", "K"} and (m[2] == "K" and m[1] in {"2", "4", "5", "8"}):
            return None
        return self._scaled(m[1], m[2])

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, big, unit, per = m.groups()
        if DEVICE.search(before(m)):
            return None
        follows = after(m)
        if re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two) and not (big or unit):
            falls = int(one) >= int(two)
            noun = is_followed(follows)
            if falls and (re.match(r"0\d", two) or BY_CLOCK.search(before(m))):
                return f"{self._clock(one, None)} till {self._clock(two, None)}"
            nil = (one == "0" and len(two) == 1) or re.search(r"\d[-–]\d\d?[,;] ?$", before(m))
            if (
                falls
                or (nil and not noun)
                or (SCORE.search(before(m)) and not noun)
                or re.match(r" ?\(\d[-–]\d\D", follows)
            ):
                return f"{self._say(one)} {self._say(two)}"
            if not noun and SCORED.search(follows[:12]):
                return f"{self._say(one)} {self._say(two)}"
        if re.fullmatch(r"(?:1[1-9]|20)\d\d", one) and re.fullmatch(r"(?:1[1-9]|20)\d\d", two) and not (big or unit):
            return self._year(one) + self._joint(m, 2) + self._year(two)
        if not (big or unit) and one.isdigit() and int(one) > max(99, int(self._split(two)[0])):
            return f"{self._say(one)} {self._number(two)}"
        neuter = bool(UNITS[unit][2]) if unit else noun_is_neuter(follows) is not False
        said = self._number(one, neuter=neuter) + self._joint(m, 2) + self._number(two, neuter=neuter)
        return (
            said
            + (f" {BIG[big][1]}" if big else "")
            + (f" {self._unit_name(unit, one, two)}" if unit else "")
            + self._per(per)
        )

    def _range_word(self, m: re.Match[str]) -> str | None:
        """A range in front of a word: "5-6-åringar", "10-12-tiden"."""
        if f"-{m[3]}" not in m[0]:
            return None
        if int(m[2]) < int(m[1]) < 100 and not m[3].startswith("tal"):
            return f"{self._say(m[1])} {self._say(m[2])}-{m[3]}"
        return f"{self._glue(m[1])} till {self._stem(m[2], m[3])}{m[3]}"

    def _plain(self, m: re.Match[str]) -> str | None:
        number, follows = m[1], after(m)
        ahead = before(m)
        if number.isdigit() and (len(number) > 6 or (number[0] == "0" and len(number) > 1)):
            return self._groups(number)
        if re.fullmatch(r"20\d\d", number):
            word = re.match(r" ([^\W\d_]+)", follows)
            counted = word and word[1].lower() in COUNTED
            return self._say(number) if counted else self._year(number)
        whole, decimals = self._split(number)
        if (
            whole != "0"
            and len(decimals) == 2
            and PRICE.search(ahead)
            and not re.match(r" ?(?:[%°]|procent|poäng|mil)", follows)
        ):
            return self._say(whole) + (f" och {self._two(decimals)}" if decimals != "00" else "")
        if whole[-1] != "1" or whole.endswith("11"):
            return self._number(number)
        if (
            decimals
            or LABEL.search(ahead)
            or re.match(r" [A-ZÅÄÖ]", follows)
            or re.search(r"[^\s.!?] (?!Ca )[A-ZÅÄÖ][\w-]+ $", ahead)
        ):
            return self._number(number)
        # "3 i köket, 1 i trappan" of "lampor".
        if (
            whole == "1"
            and re.match(r" (?:i|på|till|under) ", follows)
            and re.search(r"(?i)\w[aeo]r\b.*\d[^.!?]*, $", ahead)
        ):
            return "en"
        neuter = noun_is_neuter(follows)
        if neuter is None:
            neuter = whole != "1" or not is_followed(follows)
        return self._number(number, neuter=neuter)

    @staticmethod
    def _up_to(m: re.Match[str]) -> str | None:
        ahead = before(m)
        # "22 februari - 15.00 - 17.00".
        if (
            " " in m[0]
            and re.search(rf"(?:{MONTH})(?: \d{{4}})?$", ahead)
            and re.match(r"\d\d?[.:]\d\d(?!\d)", after(m))
        ):
            return ", "
        if " " in m[0] and not re.match(rf"\d\d?(?:[.:/]\d| {MONTH})|{MONTH} \d", after(m)):
            return None
        if re.search(rf"(?i)(?:\d|\d ?(?:{UNIT})|(?<!\w)(?:{MONTH})|(?:19|20)\d\d)$", ahead):
            return " till "
        return None if " " in m[0] else " "

    # ---- letters and words ----

    def _net(self, m: re.Match[str]) -> str | None:
        """The "5g" of a telephone, not of salt."""
        word = re.match(r"[ -]?([^\W\d_]+)", after(m))
        is_net = not word or word[1].lower() in STOP or NET.match(word[1]) or NET.search(before(m)[-30:])
        return f"{self._say(m[1])} G" if is_net else None

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters + digits in UNITS:
            return UNITS[letters + digits][1] if not re.search(r"\d ?$", before(m)) else None
        if letters == "x":
            return f"gånger {self._say(digits)}"
        if letters.lower() in {"kl", "nr", "ca", "kr", "max", "min"} or letters in MONEY:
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
        """The letter of "6B", "5G" and "20C". A letter that is a unit stays with it, if no street is before it."""
        glued = " " not in m[0]
        if glued and ADDRESS.search(before(m)):
            return f"{self._say(m[1])} {m[2]}"
        if m[2] == "A" and (not glued or int(m[1]) > 9):
            return f"{self._say(m[1])} ampere"
        if m[2] == "C" and int(m[1]) > 9:
            return f"{self._say(m[1])} grader"
        return (
            f"{self._say(m[1])} {m[2]}"
            if (glued and m[2] not in UNITS and m[2] != "K") or m[0] in {"4K", "8K"}
            else None
        )

    def _king(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[2])
        if roman(number) != m[2]:
            return None
        return f"{m[1]} den {self._nth(number, 'a' if m[1] in DATA['queens'] else 'e')}"

    def _roman(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[1])
        if roman(number) != m[1] or m[1] in {"XX", "XXX"}:
            return None
        if ROMAN_NEAR.search(before(m)):
            return self._say(number)
        # "VI" is "we" in capitals, "I" is "in", and "X" may be anything.
        sure = len(m[1]) > 1 and m[1] != "VI" and re.search(r"[^\W\d_][a-zåäö]+ $", before(m))
        return self._say(number) if sure else None

    @staticmethod
    def _called(m: re.Match[str]) -> str | None:
        if m[0] in {"sk", "Sk"} and not re.search(r"(?i)(?<!\w)(?:en|ett|den|det|de|dom) $", before(m)):
            return None
        ahead = re.search(r"(?i)(?<!\w)(en|ett) $", before(m))
        said = CALLED[ahead[1].lower()] if ahead else "så kallade"
        return said.capitalize() if m[1] == "S" else said

    def _like(self, written: str, said: str) -> str:
        return self.language.capital(said) if written[0].isupper() else said

    @staticmethod
    def _it(m: re.Match[str]) -> str | None:
        """The "d" of a chat, but not of "a, b, c och d"."""
        letter = is_letter(m) or re.search(r"(?<!\w)[a-zåäö](?:,| och| o)? $", before(m))
        return None if letter else f"{m[1]}et"

    def _from_to(self, m: re.Match[str]) -> str:
        return self._like(m[0], "från" if m[1] else "till och med" if m[2] else "från och med")

    @staticmethod
    def _ing(m: re.Match[str]) -> str:
        return f"{m[1]}ing" + ("" if after(m).strip() else ".")

    def _word(self, m: re.Match[str]) -> str | None:
        written, follows = m[0], after(m)
        low = written.lower()
        name = next((w for w in (written, low, *(s for s in WORDS if s.lower() == low)) if w in WORDS), low)
        if low.isalpha() and is_foreign(m):
            return None
        if low in {"ev", "ev."} and (
            noun := re.match(r" \w{3,}?(?:(or|ingar|ioner|heter|gier|elser|nader)|ing|tion|het|nad)(?!\w)", follows)
        ):
            return self._like(written, "eventuella" if noun[1] else "eventuell")
        if low == "uppg." and re.match(" [A-Z](?!\\w)", follows):
            return self._like(written, "uppgång")
        # "En ny bil. 3 cyklar": no short form, but "enl. bil. 3" is one.
        if (
            low.rstrip(".") in DATA["also_words"]
            and not (low[-1] == "." and re.match(r",? [a-zåäö]", follows))
            and not re.search(r"(?i)(?:^|[(:,;\n] ?|(?<!\w)(?:se|enl\.?|enligt|och|i|exkl\.?|inkl\.?) )$", before(m))
            and not (written[0].isupper() and re.search(r"[.!?] $", before(m)))
            and not (low[:3] in {"avg", "ank", "bes"} and re.match(r" (?:till|t\.?o\.?m|u\.a|kl|från|\d)", follows))
        ):
            return None
        if low in DATA["before_number"] and not re.match(r"[ .:/]*(?:\d|på |i |sms|t\.?o\.?m|till |pris|kl)", follows):
            return None
        if low == "mm" and before(m)[-1:] == "(" and follows[:1] == ")":
            return "millimeter"
        if low in {"mm", "min.", "max."} and re.search(r"\d ?$", before(m)):
            return None
        if low in {"avg", "avg.", "ank", "ank."} and re.match(r" (?:kl|från|\d\d?[.:]\d\d(?! ?kr))", follows):
            return self._like(written, "avgår" if low[1] == "v" else "ankommer")
        # Short forms in capitals are mostly names: "FD", "MM", "ANG".
        if (
            written.isupper()
            and len(written) > 1
            and (low not in DATA["shouted"] or (len(low) < 4 and low.isalpha() and not re.match(r" ?:? ?\d", follows)))
        ):
            return None
        said = WORDS[name]
        if low.startswith(("div", "omg")) and re.match(r" ?\d", follows):
            said = {"d": "division", "o": "omgång"}[low[0]]
        elif low == "omg." and re.search(r"\d $", before(m)):
            said = "omgångar"
        said = self._like(written, said)
        ends = written.endswith(".") and re.match(r"\s*$|\s+[A-ZÅÄÖ]|\n", follows)
        return f"{said}." if ends and (low not in DATA["no_stop"] or not follows.strip()) else said
