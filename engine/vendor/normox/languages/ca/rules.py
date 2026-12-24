"""Catalan of the centre: 1, 2 and the hundreds go with the noun after them, and a number that only counts is "u"."""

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
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, GLUED, PER = DATA["units"], DATA["money"], DATA["big"], DATA["glued_money"], DATA["per"]
WORDS, CHAT, MONTHS, DAYS, HELP = DATA["words"], DATA["chat"], DATA["months"], DATA["days"], DATA["helplines"]
NEAR, FEMININE, MASCULINE = DATA["near"], set(DATA["feminine"]), set(DATA["masculine"])
STOP, ADJECTIVES = set(NEAR["stop"]), set(NEAR["adj"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1.200.000", "1 200 000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|[1-9]\d{0,2}(?:['’]\d{3}){1,3}(?!\d)"
    r"|\d{1,3}(?:,\d{3}){2,}(?!\d)|\d+(?:[.,]\d+"
    r"|['’]\d\d?(?= ?(?:%|€|(?:m|km|kg|l|euros|milions|mil|punts|per cent|metres|graus)(?!\w))))?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°º'’′″])|(?![^\W_]|[²³]|[.·][a-z]|['’]))(?<!['’′](?=\d))"
SIGNS = "(?:" + longest_first(money for money in MONEY if not money[0].isalpha() or money.isupper()) + ")"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_]|-\w)"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PERS = rf"(?:\s?/\s?((?:{longest_first(PER)})(?:\s?/\s?(?:mes|any|dia|h|hora))?)(?!\w))?"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
MONTH_NAME = "(?i:" + longest_first(name for name in MONTHS if len(name) > 4 or name in {"març", "maig", "juny"}) + ")"
DAY = "(?i:" + longest_first(DAYS) + r")(?!\w)"
FULL_DAY = r"(?i:dilluns|dimarts|dimecres|dijous|divendres|dissabtes?|diumenges?)"
# The stop of a short form that ends no sentence.
GOES_ON = r"(?=\s*[a-zà-ÿ\d(,;:)/-])"
CLOCK = r"([01]?\d|2[0-4])(?:[.:,'’]([0-5]\d))?"
HOURS = r"(?: ?(?:h|hs|hrs|H)(?:(?![\w/])|(?=https?:))(?:\.(?=\s*[a-zà-ÿ\d(,;:)/-]))?| hores(?!\w))"
BY_CLOCK = re.compile(
    r"(?i)(?<!\w)(?:(?:a|de|des de|cap a|fins a|fins|entre|sobre|passen de|passades|són|eren|i|o|abans de|després de"
    r"|vora|pels volts de|per a|per|quedem a) (?:les|la)|les|h:|hora:|hores:|horari:?) $"
)
YEAR = re.compile(r"(?:1[1-9]|20)\d\d")
IN_YEAR = re.compile(r"(?i)(?<!\w)(?:de|del|al|el|any|anys|des de|desembre|curs|temporada) $|\($")
# "El 2021 ha posat" has no hectares.
WERE = re.compile(
    r" (?:(?:han|van|hi|haver|ser|estar|són|eren|estan|seran|foren|estat|resultat|quedat|quedar) ){1,4}"
    r"\w+(?:ades|ides|udes|ertes|ortes|eses)(?!\w)"
)
DONE = re.compile(r" (?:\w+[aeiu]t|\w+(?:[eo]rt|olt|ost|nt|ès)|de \w+r)(?!\w)")
AT_ONE = re.compile(r"(?i)(?<!\w)(?:a|de|és|era|cap a|fins a|sobre|vora|entre|i) la $")
HOURS_NEAR = after_word("clock", r"(?!\w)[^.!?\n]{0,45}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,40}$")
SET = r"(?:7[/-][56]|6[/-][0-4]|[0-4][/-]6|[56][/-]7)"
TENNIS = re.compile(
    r"(?i)(?<!\w)(?:tennis\w*|pàdel|padel|batuda|parella|sets?|open|semifinals?|final|roland|wimbledon|nadal)(?!\w)"
)
SCORED = after_word("score", r"(?!\w)")
CODE = after_word("code", r"(?!\w)(?:[^\w\n]|\s(?:és|es|el|al|del|de|núm|número|amb|sala|tel|telèfon)\b){0,5}$")
LABEL = after_word("label", r"[.:]? (?:\d+(?:, | i | o | a |-))*$")
SPANISH, ENGLISH = after_word("spanish", r"(?!\w)"), after_word("english", r"(?!\w)")
ROMAN_NEAR = after_word("roman", r" $")
CENTURY = re.compile(r"(?i)(?<!\w)(?:segles?|ss?\.)(?:el |al |els )? (?:[IVX]+(?:, | i | o | al? )(?:el |al )?){0,3}$")
RATED = after_word("rated", r"(?!\w)[^.!?\n]{0,30}$")
RATIO = after_word("ratio", r"(?!\w)[^.!?\n]{0,30}$")
PRESSURE = re.compile(r"(?i)(?<!\w)(?:tensió|pressió)(?: arterial| alta| baixa| de| és| era| a| i|:){0,3} $")
PLATE = re.compile(r"(?i)(?:matr[ií]cul\w*|cotxe|vehicle|moto|furgoneta|turisme|camió)(?!\w)[^.!?\n]{0,40}$")
RACE = after_word("race", r"(?!\w)[^.!?\n]{0,25}$")
RINGING = re.compile(r"(?i)(?:truc\w*|telèfons?|tel\.?|emergènci\w*|número|avis\w*|marc\w+|via)[^.!?\n\d]{0,25}$")
VERSION = re.compile(
    r"(?i)(?<![^\W_])(?:versi\w+|ver\.?|v|i?os|macos|android|firmware|build|windows|bluetooth|usb|php|punt)\.? ?$"
)
SEASON = re.compile(r"(?i)(?<!\w)(?:temporad(?:a|es)|curs(?:os)?|lliga|campany(?:a|es))(?: [a-zà-ÿ]+){0,2} $")
ROOM = re.compile(r"(?i)(?<!\w)(?:sal(?:a|es)|aul(?:a|es)|despatx|habitació|hab\.|porta|mòdul|taller) $")
# After these words "3.5" is a day and a month.
UNTIL = re.compile(
    rf"(?i)(?<!\w)(?:(?:fins|abans|després|a partir|des) (?:al |del |de |el |a )?(?:dia )?(?:l['’])?"
    rf"|dia |{FULL_DAY},? |{DAY}\.? )$"
)
LASTED = re.compile(r"(?i)(?<!\w)(?:km|quilòmetres|marató|cursa|temps|marca)(?!\w)[^.!?\n]{0,15}$|(?<!\w)en $")
BETWEEN = re.compile(r"(?i)(?<!\w)entre (?:el |els |les |els anys |l['’])?$")
ON_DAY = re.compile(
    r"(?i)(?<!\w)(?:el|al|del|dia|dies|els|fins|des|data|data:|nascut|nascuda|divendres|dissabte|diumenge|dilluns|dimarts"
    rf"|dimecres|dijous|(?:{longest_first(DAYS)}))[ :,(]*$"
)
BIBLE = re.compile(
    r"(?i)(?<!\w)(?:jo|jn|joan|mt|mateu|mc|marc|lc|lluc|rm|romans|co|cor|corintis|gn|gènesi|ex|èxode|is|isaïes|sl|salm"
    r"|salms|ac|fets|ap|apocalipsi|ga|ef|fl|he|hebreus|jr|pr|proverbis|dt)\.? $"
)
MEASURED = re.compile(r"(?i)(?:temperatur\w*|graus|màxim\w*|mínim\w*|sensació|fa|forn|fred|calor|angle)[^.!?\n]{0,30}$")
BIG_NOUN = re.compile(r" (?!(?:de|d|i|o|a|en|que|al|als|per|més|menys|és)(?![\w]))[a-zà-ÿ]{3,}")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SINGLE = {"dies": "dia", "mesos": "mes", "litres": "litre", "metres": "metre", "quilòmetres": "quilòmetre"}
# These are read after an article: "la prof. de mates".
OFFICE = {
    "prof.": ("professor", "professora"),
    "dir.": ("director", "directora"),
    "coord.": ("coordinador", "coordinadora"),
    "secr.": ("secretari", "secretària"),
    "pres.": ("president", "presidenta"),
}
ROOMS = set("123456789")
PARTS = {3: "terç", 4: "quart", 10: "dècim", 100: "centèsim", 1000: "mil·lèsim"}
SUMS = (
    dict.fromkeys("-−–", "menys")
    | dict.fromkeys("xX×*", "per")
    | dict.fromkeys("÷/:", "dividit per")
    | {"+": "més", "=": "és igual a", "≈": "és aproximadament", ">": "és més gran que", "<": "és més petit que"}
    | {"≥": "és més gran o igual que", "≤": "és més petit o igual que"}
)
LINKS = r"(?:cat|com|org|net|es|eu|edu|info|gov|fr|tv|io|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
# The written endings of ordinals, one and many: "1r", "2a", "5è", and what people type for them.
MANY_FEMININE, MANY_MASCULINE = r"es|as", r"rs|ns|ts|ens|os"
NTH = rf"(?:{MANY_FEMININE}|{MANY_MASCULINE}|era|er|on|rt|r|n|t|è|é|e|ena|na|ra|a|ª)"
MASCULINE_ENDS = re.compile(
    r"\w*(?:(?<!im)atges|metres|litres|istes|ismes|grames|icles|acles|ercles|[aeiou]ctes|eptes|[^\W\d_]dors|stres(?<!estres)"
    r"|anques\B)"
)
FEMININE_ENDS = re.compile(
    r"\w*(?:(?:[cs]|gest|qüest|un|reg|leg|rel|opin|re[lb]el)i(?:ó|ons)(?<!mocions\B)|(?:[iï]|ci?u|cul|ber|un|e|un)tats?"
    r"|tuds?|essa|triu|trius|itis|nces|imatges?)"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_foreign(m: re.Match[str]) -> bool:
    """Whether the words around a place are Spanish or English ones."""
    ahead, follows = before(m)[-40:], after(m)[:40]
    whole = ahead[ahead.find(" ") :] if len(ahead) == 40 else ahead
    near = f"{whole} | {follows[: follows.rfind(' ')] if len(follows) == 40 else follows}"
    return len(SPANISH.findall(near)) > 1 or len(ENGLISH.findall(near)) > 1


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def gender_of(word: str) -> str:
    """The gender of a noun by lists and by its ending."""
    low = word.lower()
    if low in FEMININE:
        return "f"
    if low in MASCULINE or MASCULINE_ENDS.fullmatch(low):
        return "m"
    if FEMININE_ENDS.fullmatch(low):
        return "f"
    return "f" if low.endswith(("a", "es")) and not low.endswith("ista") else "m"


def noun_gender(text: str, *, many: bool = False) -> str:
    """The gender of the noun at the start of a text, "" when there is none."""
    # "Més de 250 han resultat ferides".
    if re.match(r" (?:de les|d['’]elles)(?!\w)", text) or WERE.match(text):
        return "f"
    # "1 pot de mel" is no verb, and "1 nou missatge" no nine.
    if re.match(r" (?:pot|cap) (?:de |d['’])", text):
        return "m"
    text = re.sub(r"^ nou(?= [a-zà-ÿ]{4})", "", text)
    # "1 o 2 persones", "2 de cada 3 dones".
    text = re.sub(r" -.*", "", text)
    text = re.sub(r"^ (?:o|i|a|ó|de cada|de) \d+(?=[ ]\w)", "", text)
    found = ""
    for word in re.findall(r" ?([^\W\d_]+(?:[-·][^\W\d_]+)*)", re.split(r"[^\w ·-]|\d", text)[0])[:4]:
        low = word.lower()
        if low in STOP or not text.startswith(" "):
            break
        if low in ADJECTIVES or (
            re.fullmatch(r"\w+(?:bles?|ants|ents|als|ars)", low) and low not in MASCULINE | FEMININE
        ):
            found = "m"
            continue
        # "Qingdao 206 Sea" has no noun after its number.
        if many and not low.endswith("s") and low not in MASCULINE | FEMININE:
            break
        return gender_of(low)
    return found


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._laws()
        yield from self._times()
        yield from self._money_steps()
        yield from self._ordinals()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "núm. 5" ends no sentence."""
        places = [
            place._replace(said=f"{place.said}.")
            if text[place.end - 1] == "."
            and place.said[-1:] != "."
            and re.search(r"\d", text[place.start : place.end])
            and re.match(r"\s*(?:\n|$)|\s+[A-ZÀ-Ý¿¡]", text[place.end : place.end + 9])
            else place
            for place in places
        ]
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
        # What is left of codes in broken pages: "detenci\\u00f3", "l%u2019obra".
        yield r"(?:(?<![^\W_])[^\W\d_]+)?(?:(?:\\|%)u[0-9a-fA-F]{4}[^\W\d_]*)+", lambda m: m[0]
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
            ),
            lambda m: None if re.fullmatch(r"\d+\.\w+", m[0]) else m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "vint-i-quatre hores, set dies"
        yield r"(?<![\w/])24 ?h?/365(?![\w/])", lambda _: "vint-i-quatre hores, tres-cents seixanta-cinc dies"
        yield r"<3+(?!\d)", lambda m: m[0]
        yield r"(?<=[^\W\d][.!?] )8-?\)(?=\s|$)|(?<=[^\W\d] )8-?\)(?=\s*$)", lambda m: m[0]
        # "El 11 de setembre" is said "l'onze", and so is "l'u".
        yield (
            (
                r"(?<![\w'’-])(?:([Ee]l|[Dd]el|[Aa]l|[Dd]e) (?=11(?!\w|[.,:/]\d| \d{3}(?!\d)))"
                r"|([Ee]l|[Dd]el|[Aa]l) (?=1(?!\w|[.,:/-]\d| \d{3}(?!\d))))"
            ),
            self._elided,
        )
        yield (
            r"(?<![\w'’-])([Dd])e (?=1 ([a-zà-ÿ]{3,})(?!\w))",
            lambda m: None if m[2] in STOP or is_foreign(m) else f"{m[1]}'",
        )
        # The sizes of a shop: "800MM", "20M2".
        yield (
            START + r"(\d+)(MM|ML|M2)(?!\w)(?! ?(?:€|\$|d['’]|de ))",
            lambda m: self._lasting(m[1], {"MM": "mm", "ML": "ml", "M2": "m2"}[m[2]]),
        )
        yield r"(?i)(?<=l )min\.? (?=\d)", lambda _: "minut "
        yield r"(?i)(?<=ls )min\.? (?=\d)", lambda _: "minuts "
        names = longest_first(DATA["kings"] + DATA["queens"])
        yield rf"(?<![\w-])((?:{names})(?: Pau)?) ([IVX]+)(?![\w-]|\.\w)", self._king

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<=ISO )(\d{4,5})[-:]((?:19|20)\d\d)" + END,
            lambda m: f"{self._say(m[1])}, {self._say(m[2])}",
        )
        # A bank card, and the code of a product: "S-031710-4".
        yield r"(?<![\w-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)", lambda m: self._groups(m[0])
        yield (
            r"(?<![\w-])([A-Z]{1,4})-(\d{4,}(?:-\d+)+)(?![\d-])",
            lambda m: f"{m[1]} " + ", ".join(self._groups(part) for part in m[2].split("-")),
        )
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#?(?!\w)",
            lambda m: (
                " ".join(
                    {"*": "asterisc", "#": "coixinet"}.get(part) or self._spell(part)
                    for part in re.findall(r"\d+|[*#]", m[0])
                )
                if m[0][0] == "*" or m[0][-1] == "#"
                else None
            ),
        )
        yield (
            rf"{START}(?:{longest_first(HELP)})(?!\w| \d|[-.,/:]\d)",
            lambda m: (
                None if m[0] == "112" and (self._is_counted(after(m)) and not RINGING.search(before(m))) else HELP[m[0]]
            ),
        )
        # The help lines of other countries are said so only where somebody calls them.
        yield (
            r"(?i)(?<!\w)((?:truc\w*|telefon\w*|marc\w*|avis\w*) (?:\w+ )?al )(911|999|110|118|155)(?!\w|[.,]?\d| \d)",
            lambda m: m[1] + self._spell(m[2]),
        )
        yield (
            r"(?<![\w.,/+-])\(?(?:\+|00(?=[1-9]))\s?(\d{1,3})\)?[ .-]?((?:\(0?\d*\))?[ .-]?\d[\d .-]{5,13}\d)(?!\w)",
            lambda m: f"més {self._spell(m[1])}, {self._groups(m[2])}",
        )
        # "93 412 34 56", "93.412.34.56", "972 20 30 40", "612 345 678", "900-123-456".
        yield (
            (
                r"(?<![\w/-])(?<!\d[.,:])(?:\(?9\d\)?[ ./-]{1,3}\d{3}[ .-]\d\d[ .-]?\d\d"
                r"|\(?[6-9]\d\d\)?[ .-]{1,3}\d\d[ .-]\d\d[ .-]\d\d"
                r"|[6-9]\d\d[ .-]\d{3}[ .-]\d{3}|\(?9\d\)?[ .-]\d{7}|[6-9]\d\d[ .-]\d{6}|90[0-2] ?\d\d ?\d\d ?\d\d)"
                r"(?!\w|[.,-]\d| ?€)"
            ),
            lambda m: self._groups(m[0]),
        )
        yield r"(?<![\w/-])(?<!\d[.,:])[6-9]\d{8}(?!\w|[.,-]\d| ?€)", lambda m: self._groups(m[0])
        yield r"(?i)(?<!\w)(t)(?:el|lf|el[eè]f)\.?(?=\d{2,3}[ .\d-])", lambda m: self._like(m[1], "telèfon ")
        # Two telephones side by side.
        yield r"(?<=\d[ .-]\d{3}) (?=[6-9]\d\d(?:[ .-]\d{3}[ .-]\d{3}|\d{6})(?!\d))", lambda _: ", "
        # The second number of "93 123 45 67/68".
        yield r"(?<=\d\d \d\d)/(?=\d\d(?!\w))", lambda _: " o "
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield (
            START + r"(\d{4}) ?-?([B-DF-HJ-NP-TV-Z]{3})(?!\w)",
            lambda m: f"{self._spell(m[1])} {m[2]}" if PLATE.search(before(m)) else None,
        )
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._groups(m[0])
                if (near := CODE.search(before(m)))
                and (len(m[0]) > 4 or re.match(r"(?i)codi|pin|contras|clau|c\.?p|ext", near[0]))
                and not re.match(rf" ?(?:{UNIT}|{MONEYS}|de {MONTH})", after(m))
                and not re.fullmatch(r"(?:19|20)\d\d(?:-(?:19|20)?\d\d)?", m[0])
                else None
            ),
        )
        # An account number: "ES12 3456 7890 ...".
        yield (
            r"(?<!\w)([A-Z]{2})(\d\d(?:[ -]?\d{4}){4,6})(?!\w)",
            lambda m: f"{m[1]} {self._groups(re.sub('[ -]', '', m[2]), (2, 4, 4, 4, 4, 4))}",
        )
        # "08025 Barcelona", "28 001 Madrid".
        yield START + r"0\d{4}(?!\w|[.,-]\d)", lambda m: self._groups(m[0], (2, 3))
        yield START + r"([1-5]\d{4})(?= [(]?[A-ZÀ-Ý][a-zà-ÿ])", lambda m: self._spell(m[1])
        # The number and the letter of an identity card.
        yield START + r"(\d{8})-?([A-Z])(?!\w)", lambda m: f"{self._groups(m[1])} {m[2]}"

    def _dates(self) -> Iterable[Step]:
        year = r"(?:,? ((?i:del? |de l['’]any ))?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
        yield (
            rf"(?<![\w'’.-])({DAY})\.?(?:{DASH}| a )({DAY})(?:\.{GOES_ON})?",
            lambda m: f"{self._day(m[1])} a {self._day(m[2])}",
        )
        yield (
            r"(?<![\w'’.<-])(?<!\d )(?<!\da )(?:(div)\.?|([Dd]iv)|([Dd]m)\.) (?=\d\d?(?!\w|[.,/%]\d| ?%))",
            lambda m: f"{'dimarts' if m[3] else self._like(m[1] or m[2], 'divendres')} ",
        )
        yield (
            rf"(?<![\w'’.-])(?<!g/)({DAY})(\.?)(?=[\s,;:!?)/–-]|$)",
            lambda m: (
                None
                if is_foreign(m) or m[1].isupper() or m[1] == "dC" or re.search(r"\d ?$", before(m))
                else self._day(m[1]) + ("." if m[2] and not after(m).strip() else "")
            ),
        )
        # "2024-05-31", "31.5.2024", "31/5-24".
        yield START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)" + END, lambda m: self._date(m[4], m[3], m[1])
        yield (
            START + rf"(\d\d?)(?:/(\d\d?))?(?:/\d{{2,4}})?(?:{DASH}| al? )(\d\d?)/(\d\d?)(?:/(\d{{4}}|\d\d))?" + END,
            self._date_range,
        )
        yield (
            r"(?<![\d.,/-])(\d\d?)([/.-])(\d\d?)\2((?:19|20)\d\d)(?!\d|[a-zà-ÿ]|[.,-]\d)",
            lambda m: self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END,
            lambda m: None if m[2] == "." and VERSION.search(before(m)) else self._date(m[1], m[3], m[4]),
        )
        yield (
            rf"{START}{SET}(?:(?:,? | i |, ){SET})*" + END,
            lambda m: (
                re.sub(r"(\d+)[/-](\d+)", lambda one: f"{self._say(one[1])} a {self._say(one[2])}", m[0])
                if m[0].count("/") + m[0].count("-") > 1 or TENNIS.search(before(m)) or TENNIS.search(after(m))
                else None
            ),
        )
        yield START + r"(0?[1-9]|1[0-2])/((?:19|20)\d\d)" + END, self._month_of_year
        # The years of "la temporada 22/23".
        yield (
            START + r"(\d\d)/(\d\d)" + END,
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if SEASON.search(before(m)) and int(m[2]) == (int(m[1]) + 1) % 100
                else None
            ),
        )
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield START + r"(\d\d?)\.(\d\d?)" + END, self._point_date
        yield (
            START + r"(\d\d?)[.-](\d\d?)" + END,
            lambda m: (
                self._date(m[1], m[2])
                if re.search(rf"(?i)(?<!\w)(?:dia|data|{FULL_DAY}|{DAY})[ :,]+$", before(m)) and m[2] != "00"
                else None
            ),
        )
        # "15 i 16 d'abril", "del 3-5 de maig 2024", "2 set. 2019".
        yield (
            START + rf"(\d\d?)(?:{DASH}|( i | o | al? ))(\d\d?)(?= (?:de |d['’]){MONTH})",
            lambda m: (
                f"{self._say(m[1])}{m[2] or ' a '}{self._say(m[3])}"
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)[-/]({MONTH})[-/](\d\d)" + END,
            lambda m: self._date(m[1], str(MONTHS[m[2].lower()]), m[3]),
        )
        yield (
            START + rf"(\d\d?)(?: |-)?((?i:de )|d['’] ?|/)?({MONTH})(?:\.{GOES_ON})?(?:[-/](?=\d\d))?{year}(?!\w)",
            self._written_date,
        )
        yield (
            (
                r"(?<![\w-])(Gen|Febr?|Abr|Jul|Oct|Nov)\.? ([1-9]|[12]\d|3[01])"
                r"(?:,? ((?:19|20)\d\d)(?!\w)|(?=[,;)]|\.?\s*$|\. [A-ZÀ-Ý]))"
            ),
            lambda m: f"{self._say(m[2])} {self._month(m[1])}" + (f" de {self._say(m[3])}" if m[3] else ""),
        )
        yield r"(?<=\d de )set\.(?=\s*$)", lambda _: "setembre."
        # "Set." of September stands by a day, "set" alone is seven.
        yield (
            r"(?i)(?<![\w-])(gen|febr?|abr|jul|ag|set|sept?|oct|nov|des)\.(?= (?:de |del )?(?:19|20)\d\d)",
            lambda m: self._like(m[1], self._month_name(MONTHS[m[1].lower()])),
        )
        yield (
            rf"(?<!\w)({MONTH_NAME})([-/])({MONTH_NAME})(?!\w)",
            lambda m: f"{m[1]} a {m[3]}" if m[2] == "-" else f"{m[1]}, {m[3]}",
        )
        yield rf"(?<!\w)({MONTH_NAME})-(?=(?:19|20)\d\d(?!\w))", lambda m: f"{m[1]} "
        # "L'estiu del '92", "any 92".
        yield r"(?<!\w)['’´](\d\d)(?![\w'’´%]|[.,]\d)", lambda m: self._say(m[1])
        yield START + r"((?:1\d|20)\d\d)([-–/]| [-–] )(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years
        yield (
            START + r"((?:1\d|20)?\d0)['’]?s(?!\w)",
            lambda m: self._say(m[1]) if re.search(r"(?i)(?:els|anys|dels|als|the|late|early) $", before(m)) else None,
        )

    def _laws(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,4})/((?:19|20)\d\d)" + END,
            lambda m: f"{self._say(m[1])} barra {self._say(m[2])}",
        )
        yield (
            r"(?<!\w)(\d{1,3})[:,] ?(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{self._say(m[1])}, {self._say(m[2])}" + (f" a {self._say(m[3])}" if m[3] else "")
                if BIBLE.search(before(m))
                else None
            ),
        )
        yield START + r"(\d+(?:\.\d+)*)\.([a-z])(?=\))", lambda m: f"{self._points(m[1])} {m[2]}"
        yield r"§§? ?(?=\d)", lambda _: "paràgraf "

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)(?:[.,](\d+))?" + END,
            self._clock_seconds,
        )
        # "2:26:89" has minutes, seconds and hundredths.
        yield (
            START + r"(\d\d?):([0-5]\d):([6-9]\d)" + END,
            lambda m: f"{self._lasting(m[1], 'min')}, {self._say(m[2])} coma {self._say(m[3])} segons",
        )
        # The time of a race: "3:48.68", "1h 12' 30\"".
        yield (
            START + r"(\d\d?)[:'’]([0-5]\d)[.,\"”](\d{1,3})(?!\w|[.,]\d)",
            lambda m: f"{self._lasting(m[1], 'min')}, {self._say(m[2])} coma {self._decimals(m[3])} segons",
        )
        yield (
            START + r"(\d\d?):([0-5]\d)" + END,
            lambda m: (
                f"{self._lasting(m[1], 'min')} i {self._lasting(m[2], 's')}"
                if RACE.search(before(m)) and not HOURS_NEAR.search(before(m))
                else None
            ),
        )
        # No clock has 49 hours.
        yield (
            START + r"(2[5-9]|[3-5]\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._lasting(m[1], 'min')} i {self._lasting(m[2], 's')}" if LASTED.search(before(m)) else None
            ),
        )
        # "1 h 5 min 30 s".
        yield (
            START + r"(\d\d?) ?h ?(\d\d?) ?(?:min\.?|m|['’′]) ?(\d\d?) ?(?:s|seg|''|’’|\"|″)(?!\w)",
            lambda m: f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} i {self._lasting(m[3], 's')}",
        )
        # "2h30", "12 h 30 min", "1h i 20'".
        yield (
            (
                START
                + r"(\d\d?) ?(?:h|hores|hora)\.?(?: i | )?([0-5]?\d)(?: ?(?:minuts?|min\.?|m|['’′])(?!\w)"
                + r"|(?!\w|[.,:/]\d| )|(?<=h\d\d)(?!\w|[.,:/]\d))"
            ),
            lambda m: (
                self._clock(m[1], m[2].zfill(2))
                if BY_CLOCK.search(before(m))
                else f"{self._lasting(m[1], 'h')} i {self._lasting(m[2], 'min')}"
            ),
        )
        yield (
            START + r"(\d\d?) ?(?:min|['’′]) ?([0-5]?\d) ?(?:s|seg|''|’’|\"|″)(?!\w)",
            lambda m: f"{self._lasting(m[1], 'min')} i {self._lasting(m[2], 's')}",
        )
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            (
                START + rf"{CLOCK}({HOURS})?(?:{DASH}|( a les | a la | a | i | fins a les | i les ))"
                rf"{CLOCK}({HOURS})?(?![\w%€]|[.,:/]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            self._time_range,
        )
        yield START + rf"([01]?\d|2[0-4])[.:,'’]([0-5]\d){HOURS}", lambda m: self._clock(m[1], m[2], hours=True)
        yield (
            START + r"([01]?\d|2[0-4]), ([0-5]0|[1-4]5) ?h(?!\w)(?:\.(?=\s+[a-zà-ÿ]))?",
            lambda m: self._clock(m[1], m[2]),
        )
        yield START + r"(\d\d?)[:.]([0-5]\d)(?= ?[ap]\.?m(?!\w))", lambda m: self._clock(m[1], m[2])
        yield START + r"([01]?\d|2[0-4]):([0-5]\d)" + END, self._time
        yield (
            START + r"([01]?\d|2[0-4])[.'’]([0-5]\d)" + rf"(?![\w%€]|[.,:/-]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock(m[1], m[2])
                if BY_CLOCK.search(before(m))
                or re.match(r" (?:del (?:matí|vespre|migdia)|de la (?:tarda|nit|matinada))", after(m))
                or (HOURS_NEAR.search(before(m)) and m[2] in {"00", "15", "30", "45"})
                else None
            ),
        )
        yield (
            (
                r"(?:(?<=(?<!\d)[1-9])|(?<=(?<!\d)0[1-9])|(?<=(?<!\d)1[0-2])"
                r"|(?<=[:.][0-5]\d)) ?([ap])\.? ?m(?!\w)(?:\.(?=\s*[a-zà-ÿ\d(,;:)/-]))?"
            ),
            lambda m: (
                None
                if is_foreign(m)
                else " del matí"
                if m[1] == "a"
                else " de la nit"
                if re.search(r"(?<!\d)(?:9|1[01])(?:[:.]\d\d)?$", before(m))
                else " de la tarda"
            ),
        )
        # "A les 20 h del vespre" has its hours in the article.
        yield (
            START + rf"([01]?\d|2[0-4]){HOURS}(?= del (?:matí|vespre|migdia)| de la (?:tarda|nit|matinada))",
            lambda m: self._say(m[1], "f") if BY_CLOCK.search(before(m)) else None,
        )

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS})(?: de | d['’])?)?"
        glued = longest_first(GLUED)
        yield (
            rf"{START}(?:({N}){DASH})?({N})\s?({glued}){PERS}(?!\w)",
            lambda m: (
                (f"{self._number(m[1], 'm')} a " if m[1] else "")
                + self._amount(m[2], "$" if "$" in m[3] else "€", GLUED[m[3]])
                + self._per(m[4])
            ),
        )
        yield (
            rf"(?<!\w)(?<!euros \()(?:{glued})(?!\w)",
            lambda m: "milers d'euros" if GLUED[m[0]] == "mil" else "milions d'euros",
        )
        yield (
            rf"(?<![^\W_])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}{PERS}",
            self._sign_first,
        )
        # "12€50".
        yield START + r"(\d+) ?€ ?(\d\d)(?!\w|[.,]\d)", lambda m: self._amount(f"{m[1]},{m[2]}", "€")
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[(/])|(?<=\s))([-−–+](?=\d))?"
                rf"(?:({N})(?:\s?({MONEYS}))?(?:{DASH}|( a | o | i )))?({N}){big}"
                rf"\.?\s?({MONEYS})(?:\.{GOES_ON})?{PERS}"
            ),
            self._money_last,
        )
        yield (
            rf"(?<=[\w)%]) ?(?:€|\$)(?:\s?/\s?({longest_first(PER)}))?(?!\w)",
            lambda m: (" dòlars" if "$" in m[0] else " euros") + self._per(m[1]),
        )
        yield r"(?<![\w$])€(?!\w)", lambda _: "euros"

    def _ordinals(self) -> Iterable[Step]:
        yield (
            START + rf"(\d{{1,3}})(?: ?º| ?o\.)?({NTH})(?:-|/| a | i )(\d{{1,3}})({NTH})(?!\w)",
            lambda m: (
                f"{self._nth(m[1], m[2])} {'i' if ' i ' in m[0] else 'a'} {self._nth(m[3], m[4])}"
                if self._is_nth(m[1], m[2]) and self._is_nth(m[3], m[4])
                else None
            ),
        )
        yield (
            START + rf"(\d{{1,4}})[.'’]?({NTH})(?![\w'’]|\.\w)(?:\.(?=\s+[a-zà-ÿ]))?",
            lambda m: self._nth(m[1], m[2]) if self._is_nth(m[1], m[2]) else None,
        )
        # "3º ESO", "2º pis", but "30º".
        yield (
            START + r"(\d{1,2}) ?[º°](?= (?:d['’]|de |[A-Za-zÀ-ÿ]{2}|[AB](?!\w)))(?! ?[CF](?!\w))",
            lambda m: (
                self._nth(m[1], "r")
                if int(m[1]) < 10
                and not MEASURED.search(before(m))
                and not re.match(" (?:de temp|i |al? |sota)", after(m))
                else None
            ),
        )
        # "17.V.2024".
        yield (
            START + r"(\d\d?)([./-])([IVX]+)\2(\d{4})" + END,
            lambda m: self._date(m[1], str(from_roman(m[3])), m[4]) if roman(from_roman(m[3])) == m[3] else None,
        )
        # "Entença 157 3º 08029".
        street = "|".join(rf"(?<=[A-ZÀ-Ýa-zà-ÿ]{{3}} \d{{{size}}} )" for size in (1, 2, 3))
        yield (
            rf"(?:{street})([1-9])[º°](?= ?(?:$|[,.;-]|\d{{5}}(?!\d)))",
            lambda m: self._nth(m[1], "r"),
        )
        # "2º 4ª", "4tC".
        yield START + r"([1-9])[º°] ?(?=\d{1,2} ?[ªa](?!\w))", lambda m: f"{self._nth(m[1], 'r')} "
        yield (
            START + r"([1-6])(r|n|rt|t|è)([A-F])(?!\w)",
            lambda m: f"{self._nth(m[1], m[2])} {m[3]}" if self._is_nth(m[1], m[2]) else None,
        )
        # "2n de batx".
        yield r"(?i)(?<=n de )bat(?!\w)|(?<=r de )bat(?!\w)", lambda _: "batxillerat"

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        yield (
            START + r"1/(4|8|16|32) (?=de final)",
            lambda m: {"4": "quarts", "8": "vuitens", "16": "setzens", "32": "trenta-dosens"}[m[1]] + " ",
        )
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?:\s?({UNIT}))?" + END,
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/-])(\d+)? ?([½¼¾⅓⅔])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?) ?/ ?(5|10|20|100)" + END,
            lambda m: f"{self._number(m[1])} sobre {self._say(m[2])}" if RATED.search(before(m)) else None,
        )
        yield START + r"1:(\d+(?:[. ]\d{3})*)" + END, lambda m: f"u a {self._number(m[1])}"
        yield (
            START + r"(\d+)(?: : |:)(\d+)" + END,
            lambda m: f"{self._say(m[1])} a {self._say(m[2])}",
        )
        # Doses: "1-0-1".
        yield START + r"[0-4](?:-[0-4]){2,3}" + END, lambda m: self._spell(m[0])
        yield (
            START + r"(\d{1,3})/(\d{2,3}|\d)" + END,
            lambda m: f"{self._say(m[1])}, {self._say(m[2])}" if PRESSURE.search(before(m)) else None,
        )
        yield (
            START + r"\d{1,4}(?:/\d{1,4})+" + END,
            lambda m: (" barra " if m[0].count("/") == 1 else " ").join(self._number(n) for n in m[0].split("/")),
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,4})×(?= [a-zà-ÿ]{2})",
            lambda m: f"{self._say(m[1], 'f')} {'vegada' if m[1] == '1' else 'vegades'}",
        )
        yield r"(?m)^(\W{0,3})(\d\d?) = ?(?=[^\W\d_]{3})", lambda m: f"{m[1]}{self._say(m[2])}, "
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "més o menys "
        yield r"(?<=\d) ?[lL] ?/ ?100 ?[kK]m(?!\w)", lambda _: " litres per cent quilòmetres"
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "aproximadament "
        yield (
            (
                r"(?<=[\w)%²³€]) ?([=×÷≥≤≈])(?<![a-zà-ÿ]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "5 en 1", and the list "6 = Bibliografia".
        yield START + r"([2-9]|1\d) en 1(?!\w|[.,]\d)", lambda m: f"{self._say(m[1])} en un"
        yield r"(?<=\s)= ?(?=\d)", lambda _: "és igual a "
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d)(?:(?<=[a-z])\.{GOES_ON})?"
            ),
            self._size,
        )
        yield rf"(?<=\d) ?[xX×] ?(?={N}\s?{MONEYS})", lambda _: " per "
        yield r"(?<![\w-])[x×](?=\d)", lambda _: "per "
        yield START + r"(\d+) ?[x×](?<!\dx)(?= [a-zà-ÿ]|\s?$|[).,])", lambda m: f"{self._say(m[1])} per"

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers."""
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "número "
        yield (
            r"(?<!\w)(?<!tel\.)(?<!Tel\.)(?<!el\. )([Nn])(?:[º°]|\.[º°]|r\.|úm\.?|um\.?|ro\.?|o\.) ?(?=\d)",
            lambda m: self._like(m[1], "número "),
        )
        yield r"(?<![\w.])([Pp])\. ?(?=\d)", lambda m: self._like(m[1], "pàgina ")
        yield r"(?<!\w)([Pp])p\. ?(?=\d)", lambda m: self._like(m[1], "pàgines ")
        yield r"(?<![\w-])C\.? ?P\.?:? ?(?=(\d)(\d))", lambda _: "codi postal "
        yield (
            (
                r"(?<![\w.'’])(?:([Ss])(s?)\.? ?|([Ss]egles?) )([IVX]+)"
                r"(?:( ?[-–/] ?| al? | i | o )([IVX]+))?(?![\w'’-]|\.\w)"
            ),
            self._century,
        )
        yield r"(?<!\w)([Cc])a\. ?(?=\d)", lambda m: self._like(m[1], "circa ")
        yield (
            r"(?i)(?<![\w.])(k)m\.? ?(?=\d)",
            lambda m: None if re.search(r"(?<![\w-])\d[\d.,]* ?$", before(m)) else self._like(m[1], "quilòmetre "),
        )
        yield r"(?i)(?<!\w)(p)\.?k\.? ?(?=\d)", lambda m: self._like(m[1], "punt quilomètric ")
        yield (
            r"(?<![\w-])([IVX]{2,})(a|r|n|t|è)(?!\w)",
            lambda m: self._nth(str(from_roman(m[1])), m[2]) if roman(from_roman(m[1])) == m[1] else None,
        )
        yield (
            r"(?<![\w-])(N)-?([IVX]+)(?![\w-])",
            lambda m: f"N {self._say(from_roman(m[2]))}" if roman(from_roman(m[2])) == m[2] else None,
        )
        # "El XLI Trofeu".
        yield (
            r"(?<=\b[Ee]l )(X?L(?:IX|IV|V?I{1,3}|V))(?= [A-ZÀ-Ý][a-zà-ÿ]{3})",
            lambda m: self._nth(str(from_roman(m[1])), "r"),
        )
        yield r"Ø ?(?=\d)", lambda _: "diàmetre "
        yield (
            START + r"([345])[gG]\+?(?!\w)",
            lambda m: (
                f"{self._say(m[1])} G"
                if m[0][1] == "G" or re.search(r"(?i)xarxa|mòbil|cobertura|dades", before(m))
                else None
            ),
        )
        # The code of a door: "4071#".
        yield START + r"(\d{3,8})#(?!\w)", lambda m: f"{self._spell(m[1])} coixinet"
        # "Fibra de 600 Mb" and "300 Mbps" are megabits.
        yield (
            START + r"(\d{2,4}) ?(Mb|Gb)(?![\w/])",
            lambda m: (
                f"{self._say(m[1], 'm')} {'mega' if m[2] == 'Mb' else 'giga'}bits"
                if re.search(
                    r"(?i)(?<!\w)(?:fibra|adsl|internet|wifi|connexió|velocitat|simètric\w*)[^.!?\n]{0,30}$", before(m)
                )
                else None
            ),
        )
        # "10'80 hectàrees".
        yield (
            START + r"(\d{1,3})['’](\d\d?)"
            r"(?= (?:hectàrees|quilòmetres|metres|quilos|litres|milions|punts|euros|tones)(?!\w))",
            lambda m: self._number(f"{m[1]},{m[2]}"),
        )
        # "e=mc2".
        yield r"(?<=\bmc)[2²](?!\w)", lambda _: " al quadrat"
        # "1-O", "23-F", "8M".
        yield (
            START + r"(\d\d?)-([A-Z])(?![\w-]|\.\w)",
            lambda m: f"{self._say(m[1])} {m[2]}",
        )
        yield (
            r"(?<=\b[Ee]l )([78]|15|9|11|20)([MNSJ])(?!\w)",
            lambda m: f"{self._say(m[1])} {m[2]}",
        )
        yield r"(?<=[^\W\d_])\+(?![\w+])", lambda _: " plus"
        yield (
            (
                r"(?<![\w.,/])([^\W\d_]+)[-‐]?(\d+)(?:[.,](\d+(?:\.\d+)*))?([A-Z]{1,3}|[a-z])?"
                r"(?:-(?=[a-zà-ÿ]{2})|(?!\w))(?!,\d| \d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            START + r"(\d\.0)" + END,
            lambda m: None if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) else self._points(m[1]),
        )
        yield (
            (
                r"(?i)(?<!\w)(art\.|article|apartat|punt|secció|annex|figura|taula|tema|mòdul|bluetooth|versió|android"
                r"|windows|usb|ios|macos|firmware|php|web|wifi) (\d+\.\d+)(?!\w)"
            ),
            lambda m: f"{self._like(m[1], 'article') if m[1].lower() == 'art.' else m[1]} {self._points(m[2])}",
        )
        yield r"(?<=[^\W\d_]{3})['’´](\d\d)(?![\w'’´])", lambda m: f" {self._number(m[1])}"
        yield (
            START + r"(\d{1,4})x(?= [a-zà-ÿ])",
            lambda m: f"{self._say(m[1], 'f')} {'vegada' if m[1] == '1' else 'vegades'}",
        )
        # "La sala 2.04".
        yield (
            START + r"(\d{1,2})\.(\d{1,2})" + END,
            lambda m: (
                f"{self._say(m[1])} punt {self._number(m[2])}"
                if ROOM.search(before(m)) and not self._is_counted(after(m))
                else None
            ),
        )
        # A heading: "3.1 Resultats".
        yield r"(?m)^(\W{0,3})(\d\d?\.\d\d?)(?=\.? [A-ZÀ-Ý])", lambda m: m[1] + self._points(m[2])
        # "2-estrelles", "3-dies".
        yield (
            START + r"(\d+(?:[.,]\d)?)-(?=[a-zà-ÿ]{4})",
            lambda m: self._number(m[1], noun_gender(f" {after(m)}")) + " ",
        )
        yield START + r"(\d{1,4}) ?(bis|ter)(?!\w)", lambda m: f"{self._say(m[1])} {m[2]}"
        yield START + r"(\d{1,3})(-| )?([A-Z])(?![\w²³'’&·]|[.-]\w)", self._class
        yield (
            r"(?<![\w.'’&-])([IVX]+)(?:(?: ?[-–] ?| ?/ ?)([IVX]+))?(?![\w'’&]|\.\w|-\w)",
            self._roman,
        )

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?(?:[\"”″]|'')",
            lambda m: (
                f"{self._number(m[1], 'f')} {'polzada' if m[1] == '1' else 'polzades'}"
                if re.search(
                    r"(?i)(?:bici\w*|pantalla|monitor|tele|televis\w+|tv|rod\w+|tablet|tauleta|portàtil)[^.\n]{0,25}$",
                    before(m),
                )
                and not re.search(r"(?:^|[\s(])[\"”“][^\"”]*$", before(m))
                else None
            ),
        )
        # "20, 000" and "2 .500" of careless typing.
        yield START + r"([1-9]\d{0,2}), (000)(?!\w|[.,]\d)", lambda m: self._counted(m[1] + m[2], m)
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT]B)",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            rf"{START}({N})(?:\s?({UNIT}))?{DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS})?(?!\d|[.,:/]\d|[^\W_])",
            self._range,
        )
        yield (
            (
                rf"(?:(?<![\w.,/:])|(?<=[A-Za-z][/:])|(?<=\dh))([-−–+](?=\d))?({N})(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}(?:(?<!\.)\.(?=\s*[a-zà-ÿ(,;:)/-]))?"
            ),
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)%-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: f"{'més' if m[1] == '+' else 'menys'} {self._counted(m[2], m)}",
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"més de {self._counted(m[1], m)}"
        yield rf"(?<![\w.,])({N})\s?({BIGS})(?:\.{GOES_ON})?", self._big
        yield rf"(?:(?<![\w.,])|(?<=[a-zà-ÿ]{{2}}))({N})(?!\d)", self._plain
        yield r"(?<=\d)[-–—](?=\d)", lambda _: " a "
        yield r"(?<=\d),(?=\d)|(?<=[A-Za-z%\d])(?<!\b[Cc]) ?/ ?(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punt "
        yield r"(?<=[^\W\d_])-(?=\d)", lambda _: " "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])

    def _signs(self) -> Iterable[Step]:
        alone = longest_first(
            unit for unit in UNITS if unit.isalpha() and (unit in "hl" or len(unit) > 1) and unit != "dm"
        )
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "més de "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "menys de "
        yield r"[≥≤]\s?(?=\d)", lambda m: "com a mínim " if m[0][0] == "≥" else "com a màxim "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "més"
        yield rf"(?<=[a-zà-ÿ]{{3}})/({longest_first(w for w in PER if len(w) > 2)})(?!\w)", self._slash_word
        yield (
            (
                rf"(?<=\b[Pp]er )({alone}|m²|m2|m3)"
                r"(?![\w'’])"
            ),
            lambda m: UNITS[m[1]][0] if m[1] not in {"cap", "bar", "has"} else None,
        )
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])",
            lambda m: UNITS[m[0]][0 if re.search(r"(?i)(?<!\w)(?:el|al|del|cada|un|per|una|la) $", before(m)) else 1],
        )

    def _words(self) -> Iterable[Step]:
        # "600 mg c/8h", "850 € + desp.".
        yield r"(?<!\w)c/ ?(?=\d\d? ?h(?!\w))", lambda _: "cada "
        yield rf"(?<=[+i] )desp\.(?:{GOES_ON})?", lambda _: "despeses"
        # "C/ Major", "c/Nou", "C. Balmes, 21".
        yield r"(?<!\w)([Cc])/ ?(?=[^\W\d_]{2}|\d|[A-Z] )", lambda m: self._like(m[1], "carrer ")
        yield (
            r"(?<![\w.])([Cc])\. (?=(?:de |del |de la |d['’])?[A-ZÀ-Ý][\w'’· ]{2,30},? (?:\d|núm|s/n))",
            lambda m: self._like(m[1], "carrer "),
        )
        yield r"(?<=[eaE]l )c\. ?(?=[A-ZÀ-Ý][a-zà-ÿ])", lambda _: "carrer "
        yield (
            r"(?<![\w.])([Ss])(t|ta)\.? ?(?=[A-ZÀ-Ý][a-zà-ÿ])",
            self._saint,
        )
        yield (
            (
                rf"(?i)(?<![\w.@/&'’·-])(?:{longest_first([*WORDS, *OFFICE])})"
                r"(?!(?<!\.)\d|[^\W\d]|[@&'’·]|[-.]\w|/\w\w?(?!\w))"
            ),
            self._word,
        )
        yield (
            rf"(?i)(?<=[ld]['’])(?:{longest_first(w for w in WORDS if w[0] in 'aàehiou')})(?![\w@&'’·]|[-.]\w)",
            self._word,
        )
        yield rf"(?i)(?<![\w.@/&'’·-])(?:{longest_first(CHAT)})(?![\w@&'’·.]\w|\w|/)", self._chat
        yield (
            (
                r"(?<=[a-zà-ÿ] )x(?= (?:[a-zà-ÿ]{2,}(?:ar|er|ir|re)|a|q|que|mi|tu|el|la|els|les|fer|cert|exemple|favor"
                r"|sempre|tot|tothom|aquí|això|no|si)(?!\w))"
            ),
            (lambda m: None if is_foreign(m) else "per"),
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "") -> str:
        """A number: "u" where it only counts, "un" and "una" before a noun."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        table = {"f": "cardinal-feminine", "m": "cardinal-masculine"}.get(gender, "numbering")
        return self.count(number, f"%spellout-{table}")

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _groups(self, written: str, sizes: tuple[int, ...] = ()) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            sizes = sizes or (3,) * (len(digits) // 3)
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
        digits = re.sub("[ '’]", "", re.sub(r"['’](?=\d\d?$)", ",", written))
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
            digits = digits.replace(".", "")
        elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}|[1-9]\d{0,2},\d00", digits):
            digits = digits.replace(",", "")
        whole, _, decimals = digits.replace(".", ",").partition(",")
        return whole, decimals

    def _decimals(self, digits: str) -> str:
        return self._say(digits) if len(digits) < 3 and digits[0] != "0" else self._spell(digits)

    def _number(self, written: str, gender: str = "") -> str:
        whole, decimals = self._split(written)
        # "15,00 treballadors".
        if decimals == "00":
            decimals = ""
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        said = self._say(whole, gender)
        return f"{said} coma {self._decimals(decimals)}" if decimals else said

    def _counted(self, written: str, m: re.Match[str]) -> str:
        """A number with the gender of the noun after it or of the article before it."""
        gender = noun_gender(after(m), many=written != "1")
        ahead = before(m)
        if re.match(r" de cada \d+[.,;)]|(?: de cada \d+)$", after(m)):
            gender = "m"
        if LABEL.search(ahead) and not re.match(r" [a-zà-ÿ]{3,}(?:s|ns)(?!\w)", after(m)):
            gender = ""
        # "3 medalles d'or i 1 de plata".
        if (
            not gender
            and re.match(r" (?:de|d['’]|en|a|amb|per|al) ", after(m))
            and (noun := re.search(r"\d ([a-zà-ÿ·]{3,}s)(?!\w)[^.!?\d]{0,25}(?:,|(?<!\w)i|(?<!\w)o) $", ahead))
            and not LABEL.search(ahead)
        ):
            gender = gender_of(noun[1])
        # "Els 200 alumnes" and "les 200 alumnes".
        if article := re.search(r"(?i)(?<!\w)(?:(les|totes|aquestes|unes|altres)|els|dels|als|aquests|tots) $", ahead):
            gender = "f" if article[1] else gender and "m"
        if YEAR.fullmatch(written) and (IN_YEAR.search(ahead) or not re.match(r" [a-zà-ÿ]{2,}s(?!\w)", after(m))):
            gender = ""
        if written == "1" and AT_ONE.search(ahead):
            gender = "f"
        return self._number(written, gender)

    @staticmethod
    def _is_counted(text: str) -> bool:
        """Whether a noun, a unit or money stands right after a number."""
        word = re.match(r" ([^\W\d_]{2,})", text)
        return bool(word and word[1].lower() not in STOP) or bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))

    @staticmethod
    def _is_nth(digits: str, ending: str) -> bool:
        """Whether the letters are the ending of this number: "3r" but not "5r" or "7n"."""
        last = {
            "r": "13",
            "er": "13",
            "rs": "13",
            "ra": "13",
            "era": "13",
            "n": "2",
            "on": "2",
            "ns": "2",
            "t": "4",
            "ts": "4",
            "rt": "4",
        }
        return (
            digits in last.get(ending, digits)
            if ending in last
            else int(digits) > 0 and (ending != "e" or digits > "4")
        )

    def _nth(self, digits: str, ending: str) -> str:
        feminine = ending in {"a", "ª", "es", "as", "ena", "na", "ra", "era"}
        many = re.fullmatch(rf"{MANY_FEMININE}|{MANY_MASCULINE}", ending)
        table = f"%spellout-ordinal-{'feminine' if feminine else 'masculine'}{'-plural' if many else ''}"
        return self.count(int(digits), table)

    def _points(self, version: str) -> str:
        return " punt ".join(self._say(part) for part in version.split("."))

    # ---- dates and times ----

    def _elided(self, m: re.Match[str]) -> str | None:
        word = m[1] or m[2]
        if is_foreign(m) or len(SPANISH.findall(after(m)[:40])) or re.match(rf"11? ?(?:{UNIT}|h)(?<!%)", after(m)):
            return None
        return self._like(word, {"el": "l'", "del": "de l'", "al": "a l'", "de": "d'"}[word.lower()])

    def _month(self, name: str) -> str:
        """The month with its "de": "d'abril"."""
        return self.language.months[MONTHS[name.lower()] - 1]

    @staticmethod
    def _day(name: str) -> str | None:
        if name == "dC":
            return None
        said = DAYS[name.lower()]
        return said.capitalize() if name[0].isupper() else said

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        return f"{self._say(day)} {self.language.months[int(month) - 1]}" + (f" de {self._say(year)}" if year else "")

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month) or (not month and int(day) >= int(last)):
            return None
        if not month and not ON_DAY.search(before(m)) and not year:
            return None
        joint = " al " if " al " in m[0] else " a "
        return (self._date(day, month) if month else self._say(day)) + joint + str(self._date(last, last_month, year))

    def _month_of_year(self, m: re.Match[str]) -> str | None:
        """The month of "03/2024", but not of "Llei 3/2024"."""
        if m[1][0] != "0" and not re.search(r"(?i)(?:data|des de|fins a?|mes|caducitat|entre)[ :]*$", before(m)):
            return None
        return f"{self._month_name(m[1])} de {self._say(m[2])}"

    def _month_name(self, month: str | int) -> str:
        return re.sub("^d(?:e |')", "", self.language.months[int(month) - 1])

    def _slash_date(self, m: re.Match[str]) -> str | None:
        if (
            VERSION.search(before(m))
            or PRESSURE.search(before(m))
            or not is_date(m[1], m[2])
            or (not ON_DAY.search(before(m)) and self._is_fraction(m, 1))
        ):
            return None
        if RATED.search(before(m)) and m[2] in {"5", "10"}:
            return None
        if m[1] == "1" and re.match(r" (?:de final|part)", after(m)):
            return None
        return self._date(m[1], m[2])

    def _point_date(self, m: re.Match[str]) -> str | None:
        """The day of "fins al 3.5" and "el 27.12". Decimals have a comma, but some people write a point."""
        ahead, follows = before(m), after(m)
        if m[1][0] == "0" or self._is_counted(follows) or re.match(r" (?:de|per|sobre|a \d)(?!\w)|\s?[xX×%]", follows):
            return None
        whole = len(m[1] + m[2]) == 4 and (
            re.search(r"(?i)(?<!\w)(?:el|al|del) $", ahead) or (int(m[1]) > 24 and re.match(r": ", follows))
        )
        return self._date(m[1], m[2]) if whole or UNTIL.search(ahead) else None

    def _written_date(self, m: re.Match[str]) -> str | None:
        day, _, name, of, year = m.groups()
        whole = len(name) > 4 or name.lower() in {"març", "maig", "juny"}
        if not is_date(day, "1") or (
            not whole and not m[2] and name.lower() in {"set", "des", "ag", "mar"} and "." not in m[0]
        ):
            return None
        said = self._month(name)
        return f"{self._say(day)} {said}" + (f" {of or 'de '}{self._say(year)}" if year else "")

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if len(last) == 2 and int(last) <= int(first[2:]) and sign != "/":
            return None
        if len(last) == 4 and (not re.match(r"1\d|20", last) or int(last) < int(first)):
            return None
        joint = " i " if BETWEEN.search(before(m)) else " a " if len(last) == 4 and sign != "/" else " "
        if (
            len(last) == 2
            and sign != "/"
            and not re.search(r"(?i)(?:curs|temporada|lliga|exercici)\w* [^.]{0,20}$", before(m))
        ):
            joint = " a " if joint == " " else joint
        return self._say(first) + joint + self._say(last)

    def _clock(self, hour: str, minutes: str | None, *, hours: bool = False) -> str:
        """The time of "les vint-i-una i trenta": the hour is feminine, the minutes are not."""
        said = self._say(hour, "f")
        if minutes and minutes != "00":
            return f"{said} i {self._say(minutes, 'm')}"
        return f"{said} {'hora' if int(hour) == 1 else 'hores'}" if hours or int(hour) == 0 else said

    def _clock_seconds(self, m: re.Match[str]) -> str | None:
        if int(m[1]) > 23 or len(m[1]) == 1 or m[4] or RACE.search(before(m)):
            seconds = f"{self._say(m[3])} coma {self._decimals(m[4])} segons" if m[4] else self._lasting(m[3], "s")
            return f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} i {seconds}"
        said = self._clock(m[1], m[2])
        return said if m[3] == "00" else f"{said}, {self._lasting(m[3], 's')}"

    def _lasting(self, digits: str, unit: str) -> str:
        one, many, gender = UNITS[unit]
        return f"{self._say(digits, gender)} {one if int(digits) == 1 else many}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, h_one, joint, last, last_minutes, h_two = m.groups()
        ahead = before(m)
        sign = ":" in m[0]
        near = BY_CLOCK.search(ahead) or HOURS_NEAR.search(ahead)
        if not (h_one or h_two or sign or (near and minutes and last_minutes) or (joint and "les" in joint and near)):
            return None
        if joint in {" i ", " a "} and not (h_two or sign or near):
            return None
        if (sign and not ((minutes and last_minutes) or near or h_one or h_two)) or RATIO.search(ahead):
            return None
        between = joint or (" i " if BETWEEN.search(ahead) else " a ")
        # "Les 10 i 30 min" and "10 a 14 h": the word "hores" comes once, at the end.
        first = self._clock(hour, minutes, hours=bool(h_one and joint and not h_two))
        return first + between + self._clock(last, last_minutes, hours=bool(h_two))

    def _time(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if not BY_CLOCK.search(ahead) and (RATIO.search(ahead) or (SCORE.search(ahead) and int(m[2]) < 10)):
            return None
        return self._clock(m[1], m[2], hours=m[2] == "00" and not BY_CLOCK.search(before(m)))

    # ---- money, units and shares ----

    def _amount(self, written: str, money: str, big: str | None = None) -> str:
        one, many, coin, coins, gender = MONEY[money]
        of = "d'" if many[0] in "aeiou" else "de "
        if big:
            return f"{self._scaled(written, big, gender)} {of if big != 'mil' else ''}{many}"
        whole, decimals = self._split(written)
        if len(decimals) != 2 or not coin:
            of = of if not decimals and re.fullmatch(r"[1-9]\d*0{6}", whole) else ""
            return f"{self._number(written, gender)} {of}{one if whole == '1' and not decimals else many}"
        said = []
        if int(whole) or decimals == "00":
            said.append(f"{self._say(whole, gender)} {one if whole == '1' else many}")
        if decimals != "00":
            said.append(f"{self._say(int(decimals), 'm')} {coin if decimals == '01' else coins}")
        return " amb ".join(said)

    @staticmethod
    def _per(what: str | None) -> str:
        return "".join(f" {PER[each.strip()]}" for each in what.split("/")) if what else ""

    def _slash_word(self, m: re.Match[str]) -> str | None:
        """The "euros/hora" and "places/dia", but not "dia/nit"."""
        counted = re.search(
            r"(?i)(?:\d [^\W\d_]+|euros|hores|persones|minuts|grams|litres|quilos|vegades|cops|sessions|dies)$",
            before(m),
        )
        return self._per(m[1]) if counted else None

    def _sign_first(self, m: re.Match[str]) -> str:
        minus, money, one, two, big, per = m.groups()
        # "$19,662" has thousands.
        one = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1 \2", one)
        first = f"{self._number(one, MONEY[money][4])} a " if two else ""
        return (
            ("menys " if minus else "") + first + self._amount(two or one, money, BIG.get(big or "")) + self._per(per)
        )

    def _money_last(self, m: re.Match[str]) -> str | None:
        sign, one, money_one, joint, two, big, money, per = m.groups()
        gender = MONEY[money][4]
        lead = "" if not sign else "més " if sign == "+" else "menys "
        first = f"{self._number(one, gender)}{joint or (' i ' if BETWEEN.search(before(m)) else ' a ')}" if one else ""
        if one and joint and money_one:
            first = self._amount(one, money_one) + joint
        end = "." if m[0].endswith(".") and not after(m).strip() else ""
        return lead + first + self._amount(two, money, BIG.get(big or "")) + self._per(per) + end

    def _scaled(self, written: str, big: str, gender: str = "m") -> str:
        """A number with its thousands or millions: "50k", "2,5 M"."""
        whole, decimals = self._split(written)
        if big == "mil":
            if not decimals:
                return self._say(int(whole) * 1000, gender)
            if len(decimals) < 3:
                return self._say(int(whole) * 1000 + int(decimals.ljust(3, "0")), gender)
            return f"{self._number(written, gender)} mil"
        name = {"milions": "milió", "bilions": "bilió"}.get(big, big) if written == "1" else big
        return name if name == "mil milions" and written == "1" else f"{self._number(written, 'm')} {name}"

    def _big(self, m: re.Match[str]) -> str | None:
        big = BIG[m[2]]
        if (m[2] in {"k", "K"} and m[2] == "K" and m[1] in {"2", "4", "5", "8"}) or (
            m[0] == "3M" and not re.match(r" (?:de [a-zà-ÿ]|d['’])", after(m))
        ):
            return None
        if m[2] == "M" and " " in m[0] and not re.match(r" (?:de |d['’])", after(m)):
            return None
        of = " de" if big != "mil" and BIG_NOUN.match(after(m)) and len(m[2]) < 5 else ""
        return self._scaled(m[1], big, noun_gender(after(m)) or "m") + of

    @staticmethod
    def _is_fraction(m: re.Match[str], first: int = 2) -> bool:
        top, bottom = int(m[first]), int(m[first + 1])
        if top >= bottom or bottom not in {2, 3, 4, 5, 6, 8, 10, 16}:
            return False
        return (top, bottom) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)} or bool(
            re.match(r" (?:de |d['’]|part)", after(m))
        )

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int, unit: str | None) -> Said:
        noun = UNITS[unit] if unit else None
        gender = noun[2] if noun else noun_gender(after(m))
        half = "mitja" if gender == "f" else "mig"
        if bottom == 2:
            if not whole:
                return half + (f" {noun[0]}" if noun else "")
            said = self._say(whole, gender)
            # "Dues hores i mitja".
            word = re.match(r" [^\W\d_]+", after(m)) if not noun and gender else None
            if word:
                noun_said = word[0]
                if whole == "1" and noun_said.endswith("s"):
                    noun_said = SINGLE.get(noun_said.strip()) or re.sub("e$", "a", noun_said[:-1])
                return f"{said} {noun_said.strip()} i {half}", m.end() + len(word[0])
            return said + (f" {noun[0 if whole == '1' else 1]}" if noun else "") + f" i {half}"
        part = PARTS.get(bottom) or self.count(bottom, "%spellout-ordinal-masculine")
        many = {"terç": "terços", "dècim": "dècims", "quart": "quarts"}.get(part, re.sub("è$", "ens", part))
        if not noun and re.match(r" parts?(?!\w)", after(m)):
            return f"{self._say(top, 'f')} {self._nth(str(bottom), 'a' if top == 1 else 'es')}"
        parts = f"{self._say(top, 'm')} {part if top == 1 else many}"
        if whole:
            return (
                f"{self._say(whole, gender)}" + (f" {noun[0 if whole == '1' else 1]}" if noun else "") + f" i {parts}"
            )
        return parts + (f" {self._of(noun[0])}" if noun else "")

    @staticmethod
    def _of(word: str) -> str:
        return f"d'{word}" if word[0] in "aeiouh" else f"de {word}"

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        for number, own in ((one, unit_one), (two, unit_two if three else unit_two or unit), (three, unit)):
            if number:
                gender = UNITS[own][2] if own else ""
                said.append(self._number(number, gender) + (f" {self._unit_name(own, number)}" if own else ""))
        return " per ".join(said)

    def _unit_name(self, unit: str, number: str) -> str:
        whole, decimals = self._split(number)
        return UNITS[unit][0 if whole == "1" and not decimals else 1]

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        if len(unit) == 1 and unit.isalpha() and (DEVICE.search(ahead) or (unit.isupper() and unit not in "LVWT")):
            return None
        # "Carrer Nou 21 L" is a door, and "2 m" a height.
        if (
            unit in {"T", "L"}
            and " " not in m[0]
            and not re.search(r"(?i)ampoll|bateri|llum|tensi|bombet|càrrega|botell", ahead)
        ):
            return None
        if unit in {"º", "°"} and re.match(r"[A-Z]", follows):
            return None
        if unit == "ha" and (YEAR.fullmatch(number) or DONE.match(follows)):
            return None
        # A quote that closes is no minute.
        if unit in {"'", "’", "''"} and re.search(r"(?:^|[\s(])['‘’][^'’]*$", ahead):
            return None
        # Flats have rooms, and villages people.
        if unit.startswith("hab") and "/" not in unit and number in ROOMS:
            unit = "habitació"
        gender = "" if unit in {"%", "‰"} else UNITS[unit][2]
        said = self._scaled(number, BIG[big], gender) if big else self._number(number, gender)
        of = " de" if big and BIG[big] != "mil" else ""
        lead = {"+": "més ", None: ""}.get(sign, "menys ")
        name = self._unit_name(unit, number) if not big else UNITS[unit][1]
        end = "." if m[4].endswith(".") and re.match(r"\s*$|\s+[A-ZÀ-Ý]", follows) else ""
        return f"{lead}{said}{of} {name}{self._per(per)}{end}"

    def _range(self, m: re.Match[str]) -> Said:
        one, unit_one, two, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        if DEVICE.search(ahead) or (one[0] == "0" and one != "0" and one.isdigit()):
            return None
        if re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two) and not (big or unit):
            counted = noun_gender(follows)
            nil = (
                one == "0" or re.search(r"\d[-–]\d\d?[,;/ ] ?$", ahead) or re.match(r"[,;/]? ?\(?\d\d?[-–]\d", follows)
            )
            if not counted and (int(one) >= int(two) or nil or SCORE.search(ahead) or SCORED.search(follows[:14])):
                return f"{self._say(one)} a {self._say(two)}"
        if not (big or unit) and one.isdigit() and int(one) > max(99, int(self._split(two)[0])):
            return f"{self._say(one)} {self._number(two)}"
        gender = ("" if unit in {"%", "‰"} else UNITS[unit][2]) if unit else noun_gender(follows)
        if not gender and re.search(r"(?i)(?<!\w)les $", ahead):
            gender = "f"
        first = self._number(one, gender) + (
            f" {self._unit_name(unit_one, one)}" if unit_one and unit_one != unit else ""
        )
        # "57-47 180 metres" has two numbers after the dash.
        if " " in two and one.isdigit() and len(one) < 3 and int(one) > 9:
            return f"{self._say(one)} a {self._say(two.split()[0])},", m.start(3) + len(two.split()[0])
        near = one.isdigit() and two.isdigit() and int(two) - int(one) in {1, 2}
        loose = near and re.search(r"(?i)(?<!\w)(?:als|uns|unes) $", ahead)
        joint = " i " if BETWEEN.search(ahead) else " o " if loose else " a "
        last = self._scaled(two, BIG[big], gender) if big else self._number(two, gender)
        return first + joint + last + (f" {UNITS[unit][1]}" if unit else "") + self._per(per)

    def _plain(self, m: re.Match[str]) -> str:
        number = m[1]
        if number.isdigit() and (len(number) > 9 or (number[0] == "0" and len(number) > 1)):
            return self._groups(number)
        return self._counted(number, m)

    # ---- letters and words ----

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters + digits in UNITS:
            return UNITS[letters + digits][1] if not re.search(r"\d ?$", before(m)) else None
        if letters in {"x", "X"}:
            return f"per {self._say(digits)}"
        if letters in MONEY or (len(letters) > 3 and letters.islower() and "-" not in m[0] and len(digits) < 2):
            return None
        is_count = digits[0] != "0" and (len(digits) < 4 or len(digits) == 4)
        said = self._say(digits) if is_count else self._groups(digits)
        if points:
            said += f" punt {self._points(points)}"
        end = "-" if m[0].endswith("-") else ""
        return f"{letters} {said}{f' {last.upper()}' if last else ''}{end}"

    def _class(self, m: re.Match[str]) -> str | None:
        """The letter of "21A" and "6 B". A letter that is a unit stays with it, if no street is before it."""
        number, gap, letter = m.groups()
        if letter in {"A", "I", "O", "E"} and gap == " " and re.match(r" [a-zà-ÿ]", after(m)):
            return None
        if letter == "M" and re.match(r" (?:de |d['’]|[a-zà-ÿ]{4})|[.,]? ?$", after(m)):
            return None
        if letter in "WVTLK" and (gap == " " or (letter in "WV" and int(number) > 4)):
            return None
        return f"{self._say(number)} {letter}"

    def _king(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[2])
        if roman(number) != m[2]:
            return None
        first = m[1].split()[0]
        return f"{m[1]} {self._roman_nth(number, 'f' if first in DATA['queens'] else 'm')}"

    def _century(self, m: re.Match[str]) -> str | None:
        short, many, whole, first, joint, last = m.groups()
        numbers = [part for part in (first, last) if part]
        if any(roman(from_roman(part)) != part for part in numbers):
            return None
        said = [self._roman_nth(from_roman(part)) for part in numbers]
        between = joint if joint and joint.strip().isalpha() else " a "
        return (whole or self._like(short, f"segle{many}")) + " " + between.join(said)

    def _roman_nth(self, number: int, gender: str = "m") -> str:
        """Kings and centuries: ordinals up to ten, and plain numbers after."""
        return self._nth(str(number), "a" if gender == "f" else "r") if number <= 10 else self._say(number)

    def _roman(self, m: re.Match[str]) -> str | None:
        numbers = [part for part in m.groups() if part]
        if any(roman(from_roman(part)) != part for part in numbers) or (
            numbers[0] in {"XX", "XXX"} and len(numbers) < 1
        ):
            return None
        ahead, follows = before(m), after(m)
        values = [from_roman(part) for part in numbers]
        if CENTURY.search(ahead):
            return " a ".join(self._roman_nth(value) for value in values)
        if ROMAN_NEAR.search(ahead):
            return " a ".join(map(self._say, values))
        # "La II Guerra", "XXV Jornades", "V Congrés".
        noun = re.match(r" ([A-ZÀ-Ýa-zà-ÿ][a-zà-ÿ·]{3,})", follows)
        # A club: "Marconi XXI Terrassa".
        if len(m[1]) > 1 and noun and re.search(r"\([A-ZÀ-Ý][a-zà-ÿ]+ $", ahead):
            return self._say(values[0])
        if len(numbers) == 1 and noun and noun[1].lower() not in STOP:
            sure = (
                len(m[1]) > 1
                or noun[1] in DATA["events"]
                or re.search(r"(?i)(?:^|\W)(?:el|la|del|al|els|les|dels|als|en) $", ahead)
            )
            if sure and (noun[1][0].isupper() or noun[1] in DATA["events"]):
                gender = gender_of(noun[1])
                many = noun[1].endswith("s") and not noun[1].endswith(("ós", "és", "às", "ís"))
                said = self._nth(str(values[0]), ("es" if many else "a") if gender == "f" else ("ns" if many else "r"))
                return said.capitalize() if noun[1][0].isupper() else said
        sure = len(m[1]) > 1 and re.search(r"[^\W\d_][a-zà-ÿ]+ $|\d \($", ahead) and m[1] not in {"XX", "XXX", "XL"}
        return " a ".join(map(self._say, values)) if sure else None

    def _like(self, written: str, said: str) -> str:
        return self.language.capital(said) if written[0].isupper() else said

    @staticmethod
    def _saint(m: re.Match[str]) -> str:
        return ("S" if m[1] == "S" else "s") + ("ant " if m[2] == "t" else "anta ")

    def _word(self, m: re.Match[str]) -> str | None:
        written, follows = m[0], after(m)
        low = written.lower()
        name = written if written in WORDS else low
        if (name not in WORDS and name not in OFFICE) or is_foreign(m):
            return None
        if low == "cat." and re.search(r"(?i)(?:(?<!\w)(?:de|en|del|i)|[:,]) $", before(m)):
            return self._like(written, "català")
        if low in OFFICE and (article := re.search(r"(?i)(?<!\w)(?:(la|una)|el|un|del|al) $", before(m))):
            return OFFICE[low][1 if article[1] else 0]
        if low == "hab." and re.match(r" (?:doble|individual|triple|amb|privada)", follows):
            return self._like(written, "habitació")
        if low == "ext." and re.match(r" ?\d", follows):
            return self._like(written, "extensió")
        if name not in WORDS:
            return None
        if low in DATA["before_number"] and not re.match(r"[ :]*(?:\d|[IVX]+(?!\w)|[A-Z](?!\w)|núm|\(\+|\+)", follows):
            return None
        if low in DATA["before_name"] and not re.match(
            r"\s*(?:(?:de|del|d['’]|dels) ?)?(?:la |l['’]|les )?[A-ZÀ-Ý]", follows
        ):
            return None
        if low in {"min.", "max."} and re.search(r"\d ?$", before(m)):
            return None
        # Short forms in capitals are mostly names.
        if written.isupper() and len(written) > 1 and low.isalpha() and low not in {"bcn", "tel", "tgn"}:
            return None
        said = self._like(written, WORDS[name]) if name != written or written[0].islower() else WORDS[name]
        said = self.language.capital(said) if written[0].isupper() else said
        ends = written.endswith(".") and re.match(r"\s*$|\s+[A-ZÀ-Ý¿¡]", follows)
        return (
            f"{said}." if ends and (low not in DATA["no_stop"] + DATA["before_number"] or not follows.strip()) else said
        )

    def _chat(self, m: re.Match[str]) -> str | None:
        written, low = m[0], m[0].lower()
        if (written.isupper() and len(written) > 1) or is_foreign(m) or re.search(r"\d ?$", before(m)):
            return None
        said = CHAT.get(low)
        if (
            said is None
            or (low == "pk" and re.match(r"\.? ?\d", after(m)))
            or (low in {"k", "q"} and re.match(r"[).:=]", after(m)))
        ):
            return None
        if low == "ns" and re.match(r" \w+m(?!\w)", after(m)):
            said = "ens"
        # "Pq no vens?" asks, "pq plou" answers.
        if (
            said == "perquè"
            and re.match(r"[^.!\n?]{0,60}\?", after(m))
            and re.search(r"(?:^|[.!?,\n] ?|\bi )$", before(m))
        ):
            said = "per què"
        return self._like(written, said)
