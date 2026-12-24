"""Norwegian Bokmål: "én" or "ett" goes with the noun after the number, all else is told by the words around it."""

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
ENGLISH, ENGLISH_WORDS, OWN_WORDS = DATA["english"], set(NEAR["english"]), set(NEAR["own"])
SHARED = {"for", "per", "at", "over", "under", "in", "to", "best", "her", "man"}
NEUTER, COMMON, STOP, COUNTED = set(DATA["neuter"]), set(DATA["common"]), set(NEAR["stop"]), set(NEAR["counted"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1 200 000", "1.200.000", "1,299.00", "20, 000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|[1-9]\d{0,2}(?:,\d{3})+(?:\.\d\d)?(?![\d,])"
    r"|[1-9]\d{0,2}, 000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:til|og|t\.?o\.?m\.?)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°])|(?![^\W_]|[²³]|\.[a-z]|-[a-zæøå]))"
SIGNS = "(?:" + longest_first(money for money in MONEY if not money[0].isalpha() or money.isupper()) + ")"
MONEYS = "(?!:-[)(DP])(?:" + longest_first(MONEY) + r")(?![^\W_]|-\w)"
MEASURES = rf"(?:ganger|{longest_first({unit[1] for unit in UNITS.values()})})(?!\w)"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PERS = rf"(?:\s?(?:/\s?|pr\.? |per |(?=stk))({longest_first(PER)})(?!\w))?"
# The stop of a short form that ends no sentence.
STOP_SIGN = (
    r"(?:(?<!kroner)(?<!krone)(?<!øre)(?<!dollar)(?<!euro)(?<!pund)(?<!lion)(?<!ioner)\.(?= [a-zæøå(](?!\S*@)|[,;)]))?"
)
# The stop of a day or month, which often has a number behind it.
DAY_STOP = r"(?:\.(?=\s+[a-zæøå\d(]|[,;:)/]|-))?"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
# The stop of "aug.", but not of "mai".
MONTH_STOP = (
    "".join(f"(?<!{name})" for name in MONTHS if len(name) > 4 or name in {"mars", "mai", "juni", "juli"}) + r"\."
)
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
FULL_DAY = r"(?:(?:man|tirs|ons|tors|fre|lør|søn)dag(?:en|er)?)"
CLOCK = r"([01]?\d|2[0-4])(?:[.:]([0-5]\d))?"
BY_CLOCK = after_word("clock", r"(?:[^\w\n]|\s(?:den|på|fra|til|og|kl|klokka|klokken|mellom)\b){0,4}$")
HOURS_NEAR = after_word("clock", r"[^.!?\n]{0,45}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,30}$")
SCORED = after_word("score", r"(?!\w)")
CODE = re.compile(
    rf"(?i)(?:(?<![\w-])(?:{longest_first(NEAR['code'])})|[^\W\d_]{{2,}}[.-]?(?:nr|nummer)"
    r"|(?:org|konto|kunde|faktura|ordre|tlf|person)\.? (?:nr|nummer)|[^\W\d_]*kode(?:n)?|-id)(?!\w)"
    r"(?:[^\w\n]|\s(?:er|nr|nummer|med|på|til|oss)\b){0,4}$"
)
# "Koden til døra er 4471".
CODED = re.compile(r"(?i)(?<!\w)(?:\w*kode(?:n|r)?|pin|postnummeret|passordet?)(?!\w)[^.!?\n\d]{0,40}(?: er|:) $")
VIPPS = re.compile(r"(?i)vipps[^.!?\n]{0,50}(?: til|:) $")
LABEL = after_word("label", r"[.:]? $")
# "Kode på nøkkelboks 3906".
DOOR = re.compile(r"(?i)(?<!\w)\w*kode(?:n)? (?:på|til|for) [a-zæøå ]{2,25}(?:\ber|:)? ?$")
PRICED = re.compile(r"(?i)(?:pris\w*:?|(?<!\w)(?:nå|før|nu|kun)) (?:nå |før |kun |nu )?$|pris:$")
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
SIDE = {"L": "lengde", "B": "bredde", "H": "høyde", "D": "dybde"}
# English, German or Swedish around a short form.
FOREIGN = after_word("foreign", r"(?!\w)")
IS, LONE = (after_word(kind, r" $") for kind in ("is", "lone"))
FINE = re.compile(rf" (?:{longest_first(NEAR['fine'])})(?!\w)")
ADDRESS = re.compile(rf"(?i)\w*(?:{longest_first(NEAR['address'])}) $")
HOUSE = re.compile(rf"(?i)(?<!\w)(?!{MONTH})[^\W\d_]{{3,}} \d{{1,4}} ?[a-z]?, $")
SCREEN = after_word("tv", r"(?!\w)")
NET = re.compile(rf"(?i)(?:{longest_first(NEAR['data'])})(?!\w)")
ROMAN_NEAR = after_word("roman", r" $")
CURRENT = re.compile(r"(?i)sikring|strøm|lader|ampere|kurs|batteri|\d ?V\b")
RATED = re.compile(r"(?i)(?:karakter|poeng|terningkast|gir|ga|får|fikk|rett|skala|grad|vurdering)[^.!?\n]{0,25}$")
GRADED = re.compile(r"(?i)(?:karakter|terningkast|vurdering|grad)[^.!?\n]{0,12}$")
RATIO = re.compile(r"(?i)(?:skala|målestokk|forhold|forholdet|ratio|bland|utveksling)\w*[^.!?\n]{0,30}$")
RACE = re.compile(
    r"(?i)(?<!\w)(?:i mål|tiden|løp|løpt|løpstid|sluttid|vinnertid|mila|løpet|pers|\w*maraton)(?!\w)[^.!?\n\d]{0,20}$"
)
LENGTH = re.compile(r"(?i)(?:tid|varighet|lengde|varer?|varte|på|i mål)[ :]*$")
VERSION = re.compile(
    r"(?i)(?<!\w)(?:versjon\w*|ver|v|ios|android|firmware|build|kap\w*|avsnitt|punkt|pkt|seksjon|\w*OS(?: X)?)\.? ?$"
)
RINGING = re.compile(r"(?i)(?:ring\w*|nummer|nummeret|nr|sms|via|telefon|tlf\.?|legevakt\w*)[^.!?\n]{0,25}$")
PRESSURE = re.compile(r"(?i)(?:blodtrykk\w*|\bBT|overtrykk)[^.!?\n]{0,25}$")
ON_DAY = re.compile(
    r"(?i)(?<!\w)(?:den|senest|til|fra|t\.?o\.?m\.?|f\.?o\.?m\.?|etter|før|innen|siden|dato|født"
    rf"|frist|(?:{longest_first(DAYS)})\.?|{FULL_DAY})[ :,(]*$"
)
ARRIVED = re.compile(
    r"(?i)(?<!\w)(?:ankomst|avgang|ankommer|avgår|går|gikk|kom|kommer|starter|startet|begynner|slutter|innen|før|etter|fra|til)"
    r"(?: [^\W\d]+){0,2} $"
)
# Words before a date like "15.4".
DAY_NEAR = re.compile(
    r"(?i)(?<!\w)(?:den|[a-zæøå]+(?:dag|aften|frist)|(?:\w*frist(?:en)?|dato)(?: er)?|fom|tom|[ft]\.o\.m\.):? $"
)
GLUED_SHORT = re.compile(
    r"(?<!\w)((?i:ca\.?|(?:min|maks|max|nr|tlf|str|inkl|ekskl|kap|avd|pkt|evt|jf)\.)(?=\d)|(?i:pr)\.(?=[a-zæøå]{2}))"
)
SEASON = re.compile(r"(?i)(?:sesong|vinter|skoleår|vår|høst)(?:en|et)? $")
BETWEEN = re.compile(r"(?i)(?<!\w)mellom (?:(?:årene|kl|kl\.|klokka|klokken) )?$")
# Whole names of the evangelists are first names too, so they need a colon.
VERSE = (
    r"(?<!\w)((?:Joh|Matt|Mark|Luk|Rom|Romerne|Kor|Mos|Mosebok|Salme|Salmene|Sal|Apg|Jes|Jesaja|Ordsp|Åp|Gal|Ef|Efeserne"
    r"|Fil|Hebr|Pet)(?=\.? \d+ ?[:,])|(?:Johannes|Matteus|Markus|Lukas)(?= \d+:))\.? "
)
DECADE = re.compile(r"tall(?:et|ets|s)?(?![a-zæøå])|talls\w+")
ENTRY = re.compile(r"(?:^|\n)[^\w\n]*$")
ORDINAL_NOUN = re.compile(rf"(?i) ?(?:{longest_first(NEAR['ordinal'])})(?!\w)")
ADJECTIVE = re.compile(
    rf"(?:{longest_first(DATA['adjectives'])})|\w{{2,}}(?:ig|sk|som|bar|iv|ell|al|øs|løs)(?:e)?|\w{{3,}}(?:ende|ede|ert|erte|dde)"
)
NEUTER_ADJECTIVE = re.compile(rf"(?:{longest_first(DATA['neuter_adjectives'])})|\w{{2,}}(?:somt|bart|ivt|elt|øst|alt)")
# Endings of nouns with "et" and with "en", one or many.
NEUTER_END = re.compile(
    rf"\w+(?:{longest_first(DATA['tails'])}|(?:{longest_first(word for word in NEUTER if len(word) > 4)})"
    r"|eri|eum|ium|sjement|ement|skop|gram|tek|asium)(?:e?r|s)?"
)
COMMON_END = re.compile(
    r"\w+(?:(?:spill|tak|arbeid|skap|løp|skriv|sett)er|tråd|fjord|enskap|kunnskap|ere|ing|het|sjon|else|dom|nad|mann|kvinne|asje|itet|inger|heter|sjoner|elser)s?"
)
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*", "ganger")
    | dict.fromkeys("÷/:", "delt på")
    | {"+": "pluss", "=": "er lik", "≈": "er omtrent", ">": "er større enn", "<": "er mindre enn"}
    | {"≥": "er større enn eller lik", "≤": "er mindre enn eller lik"}
)
LINKS = r"(?:no|com|nu|org|net|eu|fi|se|dk|io|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
PAIRS, DEFINITE = DATA["day_pairs"], DATA["definite"]
ROADS = {"r": "riksvei", "f": "fylkesvei", "e": "europavei"}
SLASHED = {"v": "ved", "m": "med", "u": "uten"}


# What makes "ons" or "lør" a day: a stop, a number, a part of the day or another day.
DAY_AFTER = re.compile(
    rf"(?i)\.(?!\s*$)|:|,? ?(?:\d|kl(?!\w))|,? (?:og |eller |el\.? |o |til )?(?:{DAY}|{FULL_DAY}(?!\w))"
    r"|,? (?:stengt|åpent)(?!\w)| (?:kveld|morgen|natt|formiddag|ettermiddag|fm|em)(?!\w)"
)
DAY_AHEAD = re.compile(
    rf"(?i)(?<!\w)(?:(?:{DAY}|{FULL_DAY})\.?(?:,| og| eller| el\.?| o| til)?|på|hver|annenhver|neste"
    r"|til|fra|førstk\.) $"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_english(m: re.Match[str]) -> bool:
    """Whether the words around a place are English: "Please enter between 25 and 8000 characters"."""
    ahead = re.split(r"[.!?|;:“”«»]\s|[\n|“”«»\"]", before(m))[-1]
    rest = re.split(r"[.!?|;“”«»]\s|[\n|“”«»\"]", m.string[m.end() : m.end() + 80])[0]
    return has_english_words(f"{ahead} {m[0] if m[0][0].isalpha() else ''} {rest}")


@lru_cache(maxsize=512)
def has_english_words(clause: str) -> bool:
    words = re.findall(r"(?<![\w.@/'’])[^\W\d_]+(?![\w@]*[@.]\w)", clause.lower())
    english = sum(word in ENGLISH_WORDS for word in words)
    norwegian = sum(word in STOP - SHARED or word in OWN_WORDS or bool(re.search("[æøå]", word)) for word in words)
    return english > 2 * norwegian and (english > 1 or len(words) < 6)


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
    """English for "8,000", "2.5" and the year "2016"; a number with a nought in front goes digit by digit."""
    whole, _, decimals = re.sub("[, ]", "", written).partition(".")
    tail = int(whole[-2:])
    if re.fullmatch(r"1[5-9]\d\d|20[1-9]\d", written):
        rest = "hundred" if not tail else f"oh {english(tail)}" if tail < 10 else english(tail)
        return f"{english(int(whole[:2]))} {rest}"
    if len(whole) > 12 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def is_foreign(m: re.Match[str]) -> bool:
    ahead, follows = before(m)[-26:], after(m)[:26]
    # Without the words cut in two.
    whole = ahead[ahead.find(" ") :] if len(ahead) == 26 else ahead
    return is_english(m) or bool(
        FOREIGN.search(f"{whole} {follows[: follows.rfind(' ')] if len(follows) == 26 else follows}")
    )


def is_letter(m: re.Match[str]) -> bool:
    """Whether "d" or "m" is the letter of "vitamin d" or "størrelse m"."""
    return bool(LABEL.search(before(m)) or LONE.search(before(m))) or is_foreign(m)


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def noun_is_neuter(text: str) -> bool:
    """Whether the noun at the start of a text goes with "ett". Most unknown nouns go with "én"."""
    for word in re.findall(r" ?([^\W\d_]+(?:-[^\W\d_]+)*)", re.split(r"[^\w -]|\d", text)[0])[:4]:
        low = word.lower()
        one = low.removesuffix("er"), low.removesuffix("r")
        if low in STOP or low in COMMON:
            return False
        if low in NEUTER or NEUTER.intersection(one) or NEUTER_ADJECTIVE.fullmatch(low):
            return True
        if NEUTER_END.fullmatch(low):
            return not COMMON_END.fullmatch(low)
        if not ADJECTIVE.fullmatch(low):
            return False
    return False


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))


def is_followed(text: str) -> bool:
    """Whether a noun or its adjective stands right after a number."""
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


def ends_sentence(text: str) -> bool:
    return bool(re.match(r"\s*$|\s+[A-ZÆØÅ]|\n", text))


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._english()
        yield from self._dates()
        yield from self._laws()
        yield from self._times()
        yield from self._money_steps()
        yield from self._ordinals()
        yield from self._joined_words()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        yield from self._words()

    def prepare(self, text: str) -> str:
        """The text with a space in "ca.30 grader" and "nr.5"."""
        return GLUED_SHORT.sub(r"\1 ", super().prepare(text))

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
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "tjuefire sju"
        yield r"<3+(?!\d)|(?<=\s)8-?\)(?=\s*$)|(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "5.2. Innledning" at the start of a line is a section, and "Wilson, WY 83014" a place in America.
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
            lambda m: " ganger ".join(SIDE[side] for side in re.findall("[LBHD]", m[0])),
        )
        yield rf"(?<![\w-])((?:{longest_first(DATA['kings'] + DATA['queens'])})) ([IVX]+)(?![\w-])", self._king

    def _phones(self) -> Iterable[Step]:
        # "*131#" of telephone companies.
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "stjerne", "#": "firkant"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            rf"{START}(?:{longest_first(HELP)})(?!\w| \d|[-.,/:]\d)",
            lambda m: (
                None
                if is_unit(after(m))
                or (is_followed(after(m)) and not RINGING.search(before(m)))
                or LABEL.search(before(m))
                or (m[0] == "1881" and not RINGING.search(before(m)))
                else HELP[m[0]]
            ),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(4[4-9]|\d{1,3})[ -]?((?:\(0\))?[ -]?\d[\d -]{5,13}\d)(?!\w)",
            lambda m: (
                None
                if CODE.search(before(m)) and m[0][0] == "0"
                else f"pluss {self._spell(m[1])}, {self._groups(m[2].replace('(0)', ''))}"
            ),
        )
        # "906 65 450", "22 33 44 55", "915 04800", "90665450".
        yield (
            (
                rf"{START}(?<!\d )(?:[2-9]\d\d \d\d \d{{3}}|[2-9]\d(?: \d\d){{3}}|[489]\d\d \d{{5}}"
                rf"|[2-9]\d{{3}} \d{{4}})"
                rf"{END}(?! \d)"
            ),
            lambda m: self._groups(m[0]),
        )
        yield rf"{START}[2-9]\d{{7}}{END}", lambda m: None if is_unit(after(m)) else self._groups(m[0])
        yield (
            START + r"(\d{3} ?\d{3} ?\d{3})(?= ?(?:MVA|mva))|(?<=\bNO)(\d\d(?: ?\d{4}){2} ?\d{3})(?!\w)",
            lambda m: self._groups(m[0]),
        )
        # A car, and what "Meeting ID" has.
        yield r"(?<=\b[A-Z]{2} )\d{5}(?![\w-]|[.,:/]\d)", lambda m: self._spell(m[0])
        yield START + r"\d{3,4}(?: \d{4}){2,}" + END, lambda m: self._groups(m[0])
        yield START + r"\d{4}([ .])\d\d\1\d{5}" + END, lambda m: self._groups(m[0])
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._groups(m[0])
                if (VIPPS.search(before(m)) and re.fullmatch(r"\d{5,6}", m[0]))
                or (CODED.search(before(m)) and re.fullmatch(r"\d{3,8}", m[0]) and not re.match(" [a-zæøå]", after(m)))
                or (
                    (near := CODE.search(before(m)))
                    and (
                        len(m[0]) > (3 if re.search("(?i)nr|nummer", near[0]) else 4)
                        or re.match("(?i)pin|passord|kid|\\w*kode", near[0])
                    )
                    and not is_unit(after(m))
                    and not re.match(rf"\.? ?{MONTH}|\.\d| (?:tegn|sif|tall|bokstav|ganger)", after(m))
                )
                else None
            ),
        )
        yield (
            START + r"(?!(?:19|20)\d\d)\d{4}" + END,
            lambda m: self._groups(m[0]) if DOOR.search(before(m)) and not re.match(" [a-zæøå]", after(m)) else None,
        )
        yield (
            r"(?<![^\n])\d{4}(?= [A-ZÆØÅ][a-zæøå]+\s*(?:$|[\n,]))",
            lambda m: self._spell(m[0]) if m[0] > "2100" else None,
        )
        # "Storgata 5B, 4614 Kristiansand".
        yield (
            r"(?:(?<=, )|(?<=\bN-)|(?<=\bNO-))\d{4}(?= [A-ZÆØÅ][a-zæøå]+)",
            lambda m: self._spell(m[0]) if m[0] > "2100" or HOUSE.search(before(m)) else None,
        )

    def _english(self) -> Iterable[Step]:
        """Numbers of English sentences, which stand on many Norwegian pages."""

        def date(day: str, month: str, year: str | None) -> str | None:
            name = ENGLISH["months"][month[:3].lower()]
            return f"{name} {english(int(day), nth=True)}" + (f", {english_number(year)}" if year else "")

        yield (
            rf"(?<=[Tt]he )(\d\d?)(?:st|nd|rd|th) of ({MONTH})",
            lambda m: f"{english(int(m[1]), nth=True)} of {m[2]}" if is_date(m[1], "1") else None,
        )

        # Months that only English spells so need no other English word.
        year = r"(?:,? ?(1[5-9]\d\d|20\d\d))?(?![\w:/]|[.,]\d)"
        for months, sure in ((ENGLISH["own_months"], True), (ENGLISH["shared_months"], False)):
            names = f"({longest_first(months)})"
            yield (
                rf"(?<!\w)(?<!\d )(?<!\d\. ){names}\.? (\d\d?)(?:st|nd|rd|th)?{year}",
                lambda m, sure=sure: (
                    date(m[2], m[1], m[3]) if is_date(m[2], "1") and ((sure and m[3]) or is_english(m)) else None
                ),
            )
            yield (
                START + rf"(\d\d?)(?:st|nd|rd|th)?(?: of)? {names}\.?{year}",
                lambda m: date(m[1], m[2], m[3]) if is_date(m[1], "1") and is_english(m) else None,
            )
        yield (
            START + r"(\d\d?):([0-5]\d)(?: ?([AaPp][Mm]))?" + END,
            lambda m: (
                english(int(m[1]))
                + ("" if m[2] == "00" else f" {'oh ' if m[2][0] == '0' else ''}{english(int(m[2]))}")
                + (f" {m[3].upper()}" if m[3] else "")
                if is_english(m)
                else None
            ),
        )
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?({N})(?: (million|billion|thousand))?(?![\w/-]|[.,]\d)",
            lambda m: (
                " ".join(filter(None, [english_number(m[2]), m[3], ENGLISH["money"][m[1]]])) if is_english(m) else None
            ),
        )
        nth = START + r"(\d{1,4})(?i:st|nd|rd|th)(?!\w)"
        yield nth, lambda m: english(int(m[1]), nth=True) if is_english(m) else None
        yield (
            (
                rf"{START}({N})(?:{DASH}({N}))?(?:\s?({longest_first(ENGLISH['units'])})(?!\w))?"
                rf"(?![\w/]|[.,:]\d|-\d|\. ?{MONTH})"
            ),
            lambda m: (
                english_number(m[1])
                + (f" to {english_number(m[2])}" if m[2] else "")
                + (f" {ENGLISH['units'][m[3]]}" if m[3] else "")
                if is_english(m)
                else None
            ),
        )

    def _dates(self) -> Iterable[Step]:
        year = r"(?:,? ?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
        dayname = rf"(?:{DAY}|{FULL_DAY}(?!\w))"
        yield (
            rf"(?i)(?<![\w-])({dayname})\.?(?:{DASH}| til )({dayname}){DAY_STOP}",
            lambda m: f"{self._day(m[1])} til {self._day(m[2])}",
        )
        yield (
            rf"(?i)(?<![\w-])({longest_first(PAIRS)})[-–]({longest_first(PAIRS)}){DAY_STOP}(?=:? ?\d)",
            lambda m: f"{self._like(m[1], PAIRS[m[1].lower()])} til {PAIRS[m[2].lower()]}",
        )
        # Short names of days that are words too: "ma 8. mars", "på lø".
        short = f"(?i:{longest_first(PAIRS)})"
        yield (
            rf"(?<![\w-])({short})\.?(?=,? (?:den )?\d\d?(?:\.? ?{MONTH}|/\d\d?(?![\d/])))",
            lambda m: None if is_foreign(m) and m[1] != "on" else self._like(m[1], PAIRS[m[1].lower()]),
        )
        yield (
            (
                rf"(?<=\b[Pp]å )(ma|on|fr|lø|sø)(?:( og |, | eller )({short}))?"
                r"(?=\s*(?:$|[?!,.)\n])| (?:kl|og|men|så|da)(?!\w))"
            ),
            lambda m: PAIRS[m[1]] + (m[2] + PAIRS[m[3].lower()] if m[2] else ""),
        )
        yield (
            r"(?<![\w.-])([Ll]ø|[Ss]ø)\.?(?= (?:kl(?!\w)|\d\d?(?:[.:]\d\d)?\s?[-–]))",
            lambda m: self._like(m[1], PAIRS[m[1].lower()]),
        )
        yield rf"(?i)(?<![\w-])({DAY})\.?/({DAY}){DAY_STOP}", lambda m: f"{self._day(m[1])} og {self._day(m[2])}"
        yield rf"(?<!\w)({DAY})-(?=,| og )", lambda m: f"{self._day(m[1])}s-"
        # "Man" is mostly "one", "fred" is peace, and "Tor" is a name.
        dated = rf"(?:kl(?!\w)|\d\d?(?:[./:]\d|\.? {MONTH}|[-–]\d))"
        yield (
            rf"(?i)(?<![\w-])(man|mand|tor|fred)(?:\.(?=,? ?(?:\d|kl|den \d))|(?=:?,? {dated}))",
            lambda m: self._day(m[1]),
        )
        yield (
            rf"(?<![\w-])(?!(?i:man|mand|tor|fred)(?!\w))((?i:{DAY}))(?:\.(?=\s+[a-zæøå\d(]|[,;:)/]|\s*$))?(?!-)",
            lambda m: (
                self._day(m[1]) + ("." if m[0][-1] == "." and not after(m).strip() else "")
                if DAY_AHEAD.search(before(m)) or DAY_AFTER.match(m[0][len(m[1]) :] + after(m))
                else None
            ),
        )
        yield (
            rf"(?i)(?<![\w-])({MONTH})\.?{DASH}({MONTH})(?:\.(?= [a-zæøå\d]))?",
            lambda m: f"{self._month(m[1])} til {self._month(m[2])}",
        )
        # "2024-05-31", "31.5.2024", "31/5-24".
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?![^\W_]|[.,:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)(?:([/.])(\d\d?))?\.?(?:[/.-]\d{{2,4}})?{DASH}(\d\d?)([/.])(\d\d?)(?:(?:\5|-| )(\d{{4}}|\d\d))?"
            + END,
            self._date_range,
        )
        yield (
            r"(?<![\d,/-])(?<!\d\.)(\d\d?)([/.-])(\d\d?)\2(\d{4})(?!\w|[.,-]\d)",
            lambda m: self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END,
            lambda m: None if m[2] == "." and VERSION.search(before(m)) else self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)[/.](\d\d?)(?: ?- ?| |(?<=\d)-)((?:19|20)\d\d|(?<=-)\d\d)" + END,
            lambda m: self._date(m[1], m[2], m[3]),
        )
        yield START + r"(\d\d?)/(\d\d?)\.?(?= kl)|" + START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield (
            START + r"(\d\d?)\.(\d\d?)\.?" + END,
            lambda m: (
                self._date(m[1], m[2]) + ("." if m[0][-1] == "." and ends_sentence(after(m)) else "")
                if is_date(m[1], m[2])
                and not VERSION.search(before(m))
                and (
                    DAY_NEAR.search(before(m))
                    or re.match(r",? kl(?!\w)", after(m))
                    or (int(m[1]) > 23 and len(m[2]) == 2 and not is_unit(after(m)))
                    or (m[0][-1] == "." and after(m)[:1] in {",", ")"})
                    or (m[0][-1] == "." and (m[2][0] == "0" or ON_DAY.search(before(m))))
                )
                and not RATED.search(before(m))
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
        # "9. til 12. februar", "8. og 17. mai", "12.-14. mars", "1.-3.5".
        yield (
            START
            + rf"(\d\d?)\.?(?:{DASH}|( og | eller | til |, ))(\d\d?)\.? ?({MONTH})"
            + rf"(?:{MONTH_STOP}(?= [a-zæøå\d]|[,;)]))?{year}(?!\w)",
            lambda m: (
                f"{self._nth(m[1])}{m[2] or ' til '}{self._nth(m[3])} {self._month(m[4])}{self._of(m[5])}"
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            (
                rf"(?:{START}|(?<=[a-zæøå]{{2}}))"
                rf"(\d\d?)\.?[ -]?({MONTH})"
                rf"(?:{MONTH_STOP}(?= ?\d| [a-zæøå]|[,;)]))?(?:[- ](?=\d{{4}}))?{year}(?![^\W_])"
            ),
            lambda m: (
                f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3])}"
                if is_date(m[1], "1") and not (m[2] == "des" and is_foreign(m))
                else None
            ),
        )
        # "November 12" in the order of English.
        yield (
            (
                rf"(?<![\w-])(?<!\d )(?<!\d\. )({MONTH})\.? (\d\d?)(?:st|nd|rd|th)?"
                r"(?:, ?((?:19|20)\d\d)|(?! ?[a-zæøå]))(?![\w%]|[.,:/-]\d)"
            ),
            lambda m: (
                f"{self._nth(m[2])} {self._month(m[1])}{self._of(m[3])}"
                if (m[3] or (m[1][0].isupper() and m[1] != "Jan" and "." not in m[0])) and is_date(m[2], "1")
                else None
            ),
        )
        yield (
            r"(?<![\w-])((?i:jan|feb|apr|aug|sept?|okt|nov|des))\.?(?= (?:(?:19|20)\d\d|\d\d)(?!\d))",
            lambda m: self._month(m[1]) if m[1] != "Jan" or m[0][-1] == "." else None,
        )
        yield (
            (
                r"(?:(?<=\bi )|(?<=o\.m\. )|(?<=til )|(?<=fra )|(?<=siden )|(?<=innen ))"
                r"(jan|feb|apr|aug|sept?|okt|nov|des)(?!\w)(?:\.(?= [a-zæøå]))?"
            ),
            lambda m: self._month(m[1]),
        )
        # "Høsten -94", "sommeren '98".
        yield (
            r"(?:(?<=en )|(?<=[a-z]\. )|(?<=år )|(?<=\bi ))['’´-](?=0|[4-9])(\d\d)(?!\w|[.,:/-]\d| ?[%°]| grader)",
            lambda m: self._number(m[1]),
        )
        yield r"(?<!\w)['’´](\d\d)(?![\w'’´])", lambda m: self._number(m[1])
        yield START + r"((?:1[1-9]|20)\d\d)([-–—/])(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d)(?!-\w+ene)", self._years
        # "1814,1905 og 1945".
        yield START + r"((?:1[5-9]|20)\d\d),(?=(?:1[5-9]|20)\d\d(?!\d))", lambda m: f"{self._year(m[1])}, "

    def _laws(self) -> Iterable[Step]:
        yield (
            r"§§? ?(\d+)(?:-(\d+))?(?: ?([a-z])(?!\w))?(?!\d)",
            lambda m: (
                f"paragraf {self._say(m[1])}" + (f" {self._say(m[2])}" if m[2] else "") + (f" {m[3]}" if m[3] else "")
            ),
        )
        # "Magma nr. 3-2018".
        yield (
            r"(?:(?<=[Nn]r )|(?<=[Nn]r\. )|(?<=[Uu]tgave ))(\d{1,3})[-–]((?:19|20)\d\d)" + END,
            lambda m: f"{self._say(m[1])}, {self._year(m[2])}",
        )
        # "NS 8405:2008".
        yield START + r"(\d{4,5}):((?:19|20)\d\d)" + END, lambda m: f"{self._say(m[1])}, {self._year(m[2])}"
        yield START + r"(\d{1,4})/((?:19|20)\d\d)" + END, lambda m: f"{self._say(m[1])}, {self._year(m[2])}"
        yield (
            VERSE + r"(\d{1,3})(?:,| ?: ?)(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{m[1]} {self._say(m[2])} vers {self._say(m[3])}" + (f" til {self._say(m[4])}" if m[4] else "")
                if int(m[2]) < 151 and not is_unit(after(m))
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            (
                rf"(?<!\w)([Kk])(l|L|lokk(?:a|en))[.:]?(?: ?|( ca\.? )){CLOCK}(?:{TO}(?:(?i:kl)\.? ?)?{CLOCK})?"
                r"(?![\w%]|[.,:]\d| ?(?:kr|prosent|time|timer)\b)"
            ),
            lambda m: (
                self._at(m[1], m[2])
                + (" cirka " if m[3] else " ")
                + self._clock(m[4], m[5])
                + (f"{self._joint(m, 6)}{self._again(m, 6)}{self._clock(m[6], m[7])}" if m[6] else "")
            ),
        )
        yield (
            (
                rf"(?<!\w)([Kk])(l|L|lokk(?:a|en))[.:]? ?([01]\d|2[0-4])([0-5]\d)"
                rf"(?:{TO}([01]\d|2[0-4])([0-5]\d))?(?!\w|[.,:]\d)"
            ),
            lambda m: (
                f"{self._at(m[1], m[2])} {self._clock(m[3], m[4])}"
                + (f"{self._joint(m, 5)}{self._clock(m[5], m[6])}" if m[5] else "")
            ),
        )
        # "0800-1600".
        yield (
            START + rf"(0\d|1\d|2[0-4])([0-5]\d){DASH}(0\d|1\d|2[0-4])([0-5]\d)" + END,
            lambda m: (
                f"{self._clock(m[1], m[2])} til {self._clock(m[3], m[4])}"
                if m[1][0] == "0" or HOURS_NEAR.search(before(m))
                else None
            ),
        )
        # The time of a race.
        yield (
            START + r"(\d\d?)\.([0-5]\d)\.([0-5]\d(?:,\d\d?)?)" + END,
            lambda m: self._duration(m) if not VERSION.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d)(?!\w|[.,:/-]\d| ?(?:km|m|kr|prosent)\b)",
            lambda m: f"{self._say(m[1])} {self._two(m[2])}" if RACE.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d)[,.](\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._clock(m[1], m[2])} komma {self._number(m[3])}" if ":" in m[0] or "," in m[0] else None,
        )
        # "8.30-tiden".
        yield START + r"([01]?\d|2[0-4])[.:]([0-5]\d)-(?=[a-zæøå]{3})", lambda m: f"{self._clock(m[1], m[2])}-"
        # "Spilletid 01:20:33", "00:08:40", "10:57 t".
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: self._duration(m) if len(m[1]) == 1 or m[1] == "00" or LENGTH.search(before(m)) else None,
        )
        yield START + r"(\d\d?):([0-5]\d) ?(?:t|h|timer)(?!\w)", self._duration
        yield (
            START + r"([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                ("klokka " if re.match(" CES?T", after(m)) else "")
                + self._clock(m[1], m[2])
                + (f" og {self._lasting(m[3], 'sekund', 'sekunder', neuter=True)}" if m[3] != "00" else "")
            ),
        )
        # "2020-01-17 20:57" would sound like one number.
        yield r"(?:(?<=\d[./-]\d\d)|(?<=[ ./-](?:19|20)\d\d)) (?=\d\d?:\d\d(?!\d))", lambda _: ", klokka "
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?" + TO + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?"
            rf"(?![\w%]|[.,:/]\d|\. ?[a-zæøå]|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + r"([01]?\d|2[0-4]):([0-5]\d)(?! ?(?:kr(?!\w)|:-)|/)" + END,
            lambda m: None if RATIO.search(before(m)) else self._clock(m[1], m[2]),
        )
        yield (
            START + rf"([01]?\d|2[0-4])\.([0-5]\d)(?![\w%]|[.,:/-]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}|{MEASURES}))",
            lambda m: (
                self._clock(m[1], m[2])
                if (m[1][0] == "0" and len(m[1]) == 2)
                or (len(m[1]) == 2 and m[2] in {"00", "15", "30", "45"} and not RATED.search(before(m)))
                or (len(m[1]) == 2 and ARRIVED.search(before(m)))
                or BY_CLOCK.search(before(m))
                or re.match(r" (?:på|om|i) (?:morgenen|kvelden|kveld|natta|natten|ettermiddag|formiddag|dag)", after(m))
                else None
            ),
        )
        # "2t15min".
        yield r"(?<=\d)[th](?=\d)", lambda _: " timer "

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        glued = longest_first(GLUED)
        yield (
            rf"{START}({N})(?:{DASH}({N}))?\s?({glued})(?!\w)",
            lambda m: (
                (f"{self._number(m[1])} til " if m[2] else "") + self._scaled(m[2] or m[1], GLUED[m[3]]) + " kroner"
            ),
        )
        yield rf"(?<!\w)({glued})(?!\w)", lambda m: f"{BIG[GLUED[m[1]]][1]} kroner"
        # "kr 199,-", "Kr. 45,- pr. stk", "kr 100-200".
        yield (
            (
                rf"(?<!\w)(?<!\d )(-)?(?:[Kk]r|KR|NOK)[.:]? ?({N})(?:(?:[,.]-)?{DASH}(?:[Kk]r\.? )?({N}))?"
                rf"(?:\s?[,.:;][-–—])?{big}(?: (?:kr|kroner)(?!\w))?{PERS}{STOP_SIGN}(?!\w|[.,]\d)"
            ),
            lambda m: (
                ("minus " if m[1] else "")
                + (f"{self._number(m[2])} til " if m[3] else "")
                + self._amount(m[3] or m[2], "kr", m[4])
                + self._per(m[5])
            ),
        )
        yield (
            rf"(?<![^\W_])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}{PERS}",
            self._sign_first,
        )
        yield (
            (
                rf"{START}(?:({N})(?:\s?{MONEYS})?(?:{DASH}| til ))?({N}){big}\.?\s?({MONEYS})"
                rf"(?:\s({MONEYS}))?{PERS}{STOP_SIGN}"
            ),
            self._money_last,
        )
        yield r"(?<![\w./-])(?<!\b[fe] )[Kk]r(?=[/.,;:!?) ]|$)(?:\.(?= [a-zæøå]))?", lambda _: "kroner"

    def _ordinals(self) -> Iterable[Step]:
        """The stop of "2. etasje" makes an ordinal, the one of "Jeg fikk 5. Bra." ends a sentence."""
        yield START + r"(\d{1,3})\.(?=, \d{1,3}\.[ ,])", lambda m: self._nth(m[1])
        yield (
            START + rf"(\d{{1,3}})\.?({DASH}| og | eller | til |, )(\d{{1,3}})\.(?= ?[^\W\d_]{{2,}}|,)",
            lambda m: (
                f"{self._nth(m[1])}{m[2] if m[2][-1:] == ' ' and m[2].strip(' -–—−') else ' til '}{self._nth(m[3])}"
                if self._is_nth(m) and (m[0].count(".") == 2 or (m[2] != ", " and ORDINAL_NOUN.match(after(m))))
                else None
            ),
        )
        # "2 etasje" and "det 16 århundre" have lost their stop.
        yield (
            START + r"([2-9]|[1-9]\d) (?=(?:etasje|etg|divisjon|omgang|århundre|kvartal|juledag)(?!\w))",
            lambda m: None if LABEL.search(before(m)) else f"{self._nth(m[1])} ",
        )
        yield r"(?<=\d\. )min(?!\w)(?:\.(?= [a-zæøå]))?", lambda _: "minutt"
        yield (
            START + r"(\d{1,3})\.(?= [a-zæøå]{1,3} )",
            lambda m: self._say(m[1]) if re.search(r"(?i)(?<!\w)(?:nr\.?|nummer) $", before(m)) else None,
        )
        yield (
            START + r"(\d{1,3})\.(?= ?[^\W\d_]{2,})",
            lambda m: self._nth(m[1]) if self._is_nth(m) else None,
        )
        yield (
            r"(?:(?<=\b[Dd]en )|(?<=dag )|(?<=\bden siste )|(?<=dag den ))(\d\d?)\.(?=\s|$|[,;:)?!])",
            lambda m: self._nth(m[1]) + ("." if ends_sentence(after(m)) else "") if is_date(m[1], "1") else None,
        )
        yield r"(?<=\b[Dd]en )(\d\d?)(?= (?:i |hver ))", lambda m: self._nth(m[1]) if is_date(m[1], "1") else None

    @staticmethod
    def _is_nth(m: re.Match[str]) -> bool:
        ahead, follows = before(m), after(m)
        if re.match(" ?klassing", follows):
            return False
        if ORDINAL_NOUN.match(follows):
            return True
        word = re.match(r" ?([^\W\d_]+)", follows)
        if not word or not word[1][0].islower() or LABEL.search(ahead):
            return False
        # A list has "3. smør" in it, and seldom a number as high as in "75. minutt".
        if ENTRY.search(ahead) and int(m[1]) < 21:
            return False
        return word[1] not in STOP - {"hver"} or bool(re.search(r"(?i)(?<!\w)den $", ahead))

    def _joined_words(self) -> Iterable[Step]:
        """Numbers that make one word with what follows: "50-tallet", "36-årig", "3-roms"."""
        yield (
            START + r"(\d+)(?:-?(?:ende|ene|de|te|dje|ste)|:e|st|nd|rd|th)(?!\w)",
            lambda m: self._nth(m[1]) if len(m[1]) < 4 else None,
        )
        yield START + r"(\d+)\.? ?-?(klassing\w*)", lambda m: self._nth(m[1]) + m[2]
        yield START + r"(\d+)'(?:ern|er|eren)(?!\w)", lambda m: f"{self._glue(m[1])}er"
        # "50- og 60-tallet", "1-, 2- og 3-åringer".
        yield START + r"(\d+)-(?=,| (?:og|eller|til))", lambda m: f"{self._stem(m[1], 'å')}-"
        yield START + rf"(\d+){DASH}(\d+)-?([a-zæøå]{{3,}})", self._range_word
        yield START + r"(\d+)\.([a-h])(?!\w|\.\w)", lambda m: f"{self._say(m[1])} {m[2]}"
        yield START + r"\d(?:-\d){2,}" + END, lambda m: self._spell(m[0])
        yield (
            START + r"\d+(?:-\d+){2,}" + END,
            lambda m: " ".join(self._spell(part) if part[0] == "0" else self._say(part) for part in m[0].split("-")),
        )
        yield START + r"\d(?:,\d){2,}" + END, lambda m: ", ".join(self._say(digit) for digit in m[0].split(","))
        yield (
            START + r"(\d+(?:[,.]\d+)?)[-–]([a-zæøå]{2,})(?:(?<=mod)\.(?=,| [a-zæøå\d]))?",
            lambda m: (
                f"{self._year(m[1])}-modell"
                if m[2] == "mod" and len(m[1]) == 4
                else f"{self._say(m[1], neuter=False).replace('en', 'én')}-{m[2]}"
                if m[1] == "1" and LABEL.search(before(m))
                else self._stem(m[1], m[2]) + m[2]
                if m[1].isdigit() and (len(m[1]) < 4 or m[1].endswith("00") or DECADE.match(m[2]))
                else f"{self._number(m[1])}-{m[2]}"
            ),
        )
        yield START + r"(\d*\d0)(?: |- )(tall(?:et|ets|s))(?!\w)", lambda m: self._stem(m[1], m[2]) + m[2]
        yield (
            START + r"(\d{1,3}) ?(års(?:dag|dagen|jubileum|alder|alderen)|årig|årige|åring|åringer|åringen|roms)(?!\w)",
            lambda m: self._stem(m[1], m[2]) + m[2],
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        yield START + r"2/3-(?=[a-zæøå])", lambda _: "to tredjedels "
        # "Karakteren 5-".
        yield (
            START + r"([2-6])[-−](?=\s|$|[.,;)])",
            lambda m: f"{self._say(m[1])} minus" if re.search(r"(?i)(?:karakter\w*|fikk|får) $", before(m)) else None,
        )
        yield (
            START + r"1/(2|4|8|16)[- ]?(finale\w*)",
            lambda m: {"2": "semi", "4": "kvart", "8": "åttedels", "16": "sekstendels"}[m[1]] + m[2],
        )
        yield START + r"1/2 (?=pris(?!\w))", lambda _: "halv "
        yield START + rf"1/2{DASH}(?=\d+ [^\W\d_])", lambda _: "en halv til "
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?:\s?({UNIT}))?(?:-(?=[a-zæøå]))?" + END,
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/-])(\d+)? ?([½¼¾⅓⅔])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: f"{self._say(m[1])} over {self._say(m[2])}" if PRESSURE.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?) ?/ ?(4|5|6|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} av {self._say(m[2])}"
                if RATED.search(before(m)) or re.match(" (?:stjerner|poeng|rett)", after(m))
                else None
            ),
        )
        yield (
            START + r"([3-9]\d):([0-5]\d)" + END,
            lambda m: None if RATIO.search(before(m)) else f"{self._say(m[1])} {self._two(m[2])}",
        )
        yield (
            START + r"(\d+) ?: ?(\d+(?: \d{3})*)((?::\d+)*)(?! ?=)" + END,
            lambda m: (" til " if re.search(r" :|:\d", m[0]) else ", ").join(
                self._say(part.replace(" ", "")) for part in re.split(r" ?: ?", m[0])
            ),
        )
        yield START + r"\d{1,4}(?:/\d{1,4})+" + END, self._slashed

    def _slashed(self, m: re.Match[str]) -> str:
        parts = m[0].split("/")
        joint = " skråstrek " if len(parts) == 2 and len(parts[-1]) > 2 else " "
        return joint.join((self._year if re.fullmatch(r"20\d\d", part) else self._number)(part) for part in parts)

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "pluss minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "omtrent "
        yield (
            (
                r"(?<=[\w)%]) ?([=×÷≥≤≈])(?<![a-zæøå]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        yield r"(?<=[^\W\d_)] )[x×] (?=\d)", lambda _: "ganger "
        yield r"(?<=\s)= ?(?=\d)", lambda _: "er lik "
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d)"
            ),
            self._size,
        )
        yield (
            START + r"(\d+) ?[x×](?= [^\W\d_]|[^\w\s]|\s?$)",
            lambda m: f"{self._say(m[1])} {'gang' if m[1] == '1' else 'ganger'}",
        )

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and the word "nummer"."""
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "nummer "
        yield r"(?<![\w.'’-])(?<!\d )([Ss])\. ?(?=\d)", lambda m: "Side " if m[1] == "S" else "side "
        yield r"(?<=[a-zæøå\d][,(] )s (?=\d)|(?<=\()s (?=\d)", lambda _: "side "
        yield r"(?<!\w)(?:([Nn])o\. ?|(N)o )(?=\d)", lambda m: "Nummer " if m[1] == "N" else "nummer "
        yield (
            r"(?<![\w-])([^\W\d_]{1,}?)[.-]?[Nn][Rr](?:\.(?= ?(?:[\da-zæøå:]|[A-ZÆØÅ]{2}))|(?!\w))",
            lambda m: (
                None
                if m[1].lower() in {"g", "b", "s"}
                else f"{self._like(m[1], DATA['stems'].get(m[1].lower(), m[1]))}nummer"
            ),
        )
        yield r"(?<![\w-])([RrFfEe])[Vv]\.? ?(?=\d)", lambda m: ROADS[m[1].lower()] + " "
        yield r"Ø ?(?=\d)", lambda _: "diameter "
        yield (
            r"(?<!\w)([A-ZÆØÅ][a-zæøå]+(?: [a-zæøå]+)?)(gt|vn|vg)\. ?(?=\d)",
            lambda m: m[1] + {"gt": "gate ", "vn": "veien ", "vg": "veg "}[m[2]],
        )
        # "Sparebank1s nettverk", "TV 2s sending".
        yield (
            r"(?<![\w.])((?:TV|NRK|P|Kanal|Radio) ?|[A-ZÆØÅ][a-zæøå]{3,}|[A-ZÆØÅ]{3,})(\d\d?)['’´]?s(?!\w)",
            lambda m: None if DEVICE.search(m[0][:-1]) else f"{m[1].strip()} {self._say(m[2])}s",
        )
        yield START + r"([2345])[gG](?!\w)", self._net
        yield START + r"([23])[dD]([- ]?)(?=[a-zæøå]|\W|$)", lambda m: f"{self._say(m[1])} D{m[2]}"
        yield (
            r"(?<![\w.,/-])([A-Za-z]{1,3})(\d\d?)-(\d{3,5})([A-Z]{0,2})(?!\w|[.,-]\d)",
            lambda m: f"{m[1]} {self._say(m[2])} {self._say(m[3])}" + (f" {m[4]}" if m[4] else ""),
        )
        # "ALBA30", "B12-vitamin", "S20", "covid-19".
        yield (
            (
                r"(?<![\w.,/])([A-Za-zÆØÅæøå]+)-?(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Z]{1,3}|[a-z])?"
                r"(?:-(?=[a-zæøå]{2})|(?!\w))(?!,\d| \d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d+\.\d+)" + END, lambda m: self._points(m[1]) if VERSION.search(before(m)) else None
        yield START + r"(\d\.0)(?!\w|[.,]\d)", lambda m: self._points(m[1]) if not is_unit(after(m)) else None
        yield (
            START + r"(\d{0,2}[1-9]0)['’]?s(?!\w)",
            lambda m: (
                self._say(m[1]) if re.search("(?:over|under) $", before(m)) else f"{self._stem(m[1], 'tallet')}talls"
            ),
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            r"(?i)(?<!\w)(bluetooth|hdmi|usb-c|versjon|android|windows|usb|ios|macos|firmware) (\d+\.\d+)(?!\w)",
            lambda m: f"{m[1]} {self._points(m[2])}",
        )
        yield START + r"(\d{1,3}) ?([A-ZÆØÅ])(?![\w²³'’&]|[.-]\w)", self._class
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&-]|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?(?:[\"”″]|'')(?=[ -]?(\w+)?)",
            lambda m: (
                f"{self._number(m[1])} tommer"
                if (SCREEN.match(m[2] or "") or SCREEN.search(before(m)))
                and not re.search(r"(?:^|[\s(])[\"”“«][^\"”»]*$", before(m))
                else None
            ),
        )
        yield (
            rf"{START}({N}){DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS})?" + r"(?!\d|[.,:/]\d)",
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} pluss"
        yield (
            (
                rf"(?:(?<![\w.,/:])|(?<=[A-Za-z][/:])|(?<=Ø)|(?<=\dh)|(?<=\dt))([-−–+](?=\d))?({N})(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: f"{'pluss' if m[1] == '+' else 'minus'} {self._number(m[2])}",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}",
            lambda m: None if m[2] == "K" and m[1] in {"2", "4", "5", "8"} else self._scaled(m[1], m[2]),
        )
        yield rf"(?:(?<![\w.,])|(?<=[a-zæøå]{{2}}))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])\s?[-–—]\s?(?=\d|{MONTH})", self._up_to
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punkt "
        yield r"(?<=[A-Za-z]) / (?=\d)", lambda _: ", "
        yield r"(?<=[A-Za-z%])/(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._number(m[0])

    def _signs(self) -> Iterable[Step]:
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "mer enn "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "mindre enn "
        yield r"(?<=\w)\s?[≥≤]\s?(?=\d)|[≥≤]\s?(?=\d)", lambda m: "minst " if "≥" in m[0] else "høyst "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "pluss"
        long = longest_first(word for word in PER if len(word) > 1)
        yield rf"(?<=[a-zæøå])/({long})(?!\w)", lambda m: self._per(m[1]) if is_unit(f" {m[1]}") else None
        yield rf"(?<=\d)/({long})(?!\w)", lambda m: self._per(m[1])
        yield (
            (
                rf"(?<!\w)([Pp])(?:r\.?|er) ({longest_first(word for word in PER if word.isalpha())})(?!\w)"
                r"(?:\.(?= [a-zæøå]))?"
            ),
            lambda m: f"{m[1]}er {PER[m[2]]}",
        )
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])(?:(?<=mnd|stk)\.(?= [a-zæøå]))?",
            lambda m: (
                "måneden"
                if m[0][:3] == "mnd" and re.search(r"(?<!\w)(?:i|siste?) $", before(m))
                else UNITS[m[0].rstrip(".")][
                    not re.search(r"(?i)(?<!\w)(?:hver|per|en|én|et|neste|forrige|denne|annenhver) $", before(m))
                ]
            ),
        )
        yield (
            r"(?i)(?<=\ben )(pk|ds|fl|msk|ss|ts)(?!\w)\.?|(?<=\bet )(stk)(?!\w)\.?",
            lambda m: UNITS[(m[1] or m[2]).lower()][0] if (m[1] or m[2]).lower() in UNITS else None,
        )

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])([DdPp])(r|rof)\.? ?(?=[A-ZÆØÅ][a-zæøå])",
            lambda m: (
                None
                if (m[0][-1] != " " and "." not in m[0]) or m[1] + m[2] in {"pr", "Pr"}
                else self._like(m[1] if ENTRY.search(before(m)) else "d", "professor" if m[2] == "rof" else "doktor")
                + " "
            ),
        )
        yield r"(?<!\w)St\. ?(?=[A-ZÆØÅ][a-zæøå])(?!Meld)", lambda _: "Sankt "
        # "v/ Per Hansen", "m/bad", "u/ møbler".
        yield (
            r"(?<![\w/])([VvMmUu])/ ?(?=[^\W\d_]{2}|[a-z]?\d)(?!min(?!\w)|sek(?!\w))",
            lambda m: self._like(m[1], SLASHED[m[1].lower()]) + " ",
        )
        # "f. 1990", "d. 2001".
        yield r"(?<![\w.])([fd])\. ?(?=(?:1[4-9]|20)\d\d|\d\d?\.)", lambda m: "født " if m[1] == "f" else "død "
        yield r"(?<=[\w,] )oppg\.? (?=[A-H](?!\w))", lambda _: "oppgang "
        # A short form with its stop at the end of a sentence leaves the stop.
        yield (
            rf"(?i)(?:(?<![\w.@/&'’-])|(?<=\d\.))(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w|/\w\w?(?!\w))",
            self._word,
        )
        # "Jobbet bl.a.med".
        yield (
            r"(?<![\w.@/-])((?:[a-zæøå]{1,3}\.){2,3})(?=[a-zæøå]{2,}(?![\w.@]))",
            lambda m: f"{WORDS[m[1]]} " if m[1] in WORDS else None,
        )
        # "Tlf.samtale", "avd.leder": pieces of long words.
        yield (
            rf"(?i)(?<![\w.@/-])({longest_first(DATA['stems'])})\.([a-zæøå]{{3,}})(?![\w.@]\w)",
            lambda m: self._like(m[1], DATA["stems"][m[1].lower()]) + m[2],
        )
        yield (
            (
                rf"(?<![\w-])el\.?(?= (?:{DAY}|{FULL_DAY}|{longest_first(NEAR['or'])})(?!\w))|(?<=\d )el\.?(?= \d)"
                r"|(?<=[\w.,] )el\.(?= [a-zæøå\d])"
            ),
            lambda _: "eller",
        )
        yield r"(?<=[a-zæøå\d,.!] )o\.?(?= [a-zæøå\d])", lambda m: None if is_letter(m) else "og"
        yield (
            r"(?<=[a-zæøå] )e(?= [a-zæøå]{2})",
            lambda m: "er" if IS.search(before(m)) or (FINE.match(after(m)) and not is_letter(m)) else None,
        )
        yield (
            rf"(?<!\w)([Dd])(?= (?:{longest_first(NEAR['it'])})(?!\w))",
            lambda m: None if is_letter(m) or re.search(r"(?<!\w)[a-zæøå](?:,| og| o)? $", before(m)) else f"{m[1]}et",
        )
        yield (
            r"(?<=[a-zæøå][a-zæøå.] )m\.?(?= [A-ZÆØÅa-zæøå][a-zæøå])",
            lambda m: None if is_letter(m) else "med",
        )
        # "Tom" is "empty" or a man in most places.
        yield (
            (
                r"(?i)(?<![\w.])(tom|fom)\.?"
                rf"(?= ?(?:\d\d?(?:[/.:]|:?e| ?{MONTH})|\d{{4}}|kl(?!\w)|uke|{DAY}|{FULL_DAY}|{MONTH}))"
            ),
            lambda m: self._like(m[1], "til og med" if m[1].lower() == "tom" else "fra og med"),
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, *, neuter: bool = False) -> str:
        """The words of the table with "ett hundre" after thousands, "og" after millions, and the "én" of the noun."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        rest = number % 10**6
        if number > 10**6 and 0 < rest < 100:
            return f"{self._say(number - rest)} og {self._say(rest, neuter=neuter)}"
        said = self.count(number, "%spellout-cardinal-masculine").replace("tusen hundre", "tusen ett hundre")
        return re.sub(r"én$", "ett", said) if neuter else said

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or the usual ones."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            sizes = {8: (3, 2, 3) if digits[0] in "489" else (2, 2, 2, 2), 11: (4, 2, 5)}.get(
                len(digits), (3,) * (len(digits) // 3)
            )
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
        # "1,299.00", "200,000" and "222,828", but "1,234" may have decimals.
        elif re.fullmatch(
            r"\d{1,3}(?:,\d{3}){2,}|[1-9]\d{0,2}(?:,\d{3})+\.\d\d|[1-9]\d{0,2},000|[1-9]\d{1,2},\d{3}", digits
        ):
            digits = digits.replace(",", "")
        whole, _, decimals = digits.replace(".", ",").partition(",")
        return whole, decimals

    def _number(self, written: str, *, neuter: bool = False) -> str:
        whole, decimals = self._split(written)
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        if not decimals and re.fullmatch(r"1[1-9]\d\d", written):
            return self._year(whole)
        if not decimals:
            return self._say(whole, neuter=neuter)
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        if decimals == "00" and len(whole) > 2:
            return self._say(whole)
        return f"{self._say(whole)} komma {self._say(decimals) if short else self._spell(decimals)}"

    def _year(self, year: str) -> str:
        """1905 is "nittenhundre og fem", and 2015 "to tusen og femten"."""
        return self.count(int(year), "%spellout-numbering-year") if re.match("1[1-9]", year) else self._say(year)

    def _nth(self, digits: str | int) -> str:
        """The table is right up to a hundred, but for 20."""
        number = int(digits)
        rest = number % 100
        if number > 100 and rest:
            return f"{self._say(number - rest)} og {self._nth(rest)}"
        if number >= 100:
            return f"{self._say(number)}de"
        return "tjuende" if number == 20 else self.count(number, "%spellout-ordinal-masculine")

    def _points(self, version: str) -> str:
        return " punkt ".join(self._say(part) for part in version.split("."))

    def _glue(self, digits: str) -> str:
        return self._number(digits).replace(" ", "")

    def _stem(self, digits: str, word: str) -> str:
        """A number in front of a word it grows together with: "enmanns", but "ettåring" and "nittennittitallet"."""
        if DECADE.match(word) and re.fullmatch(r"(?:1[1-9]|20)[1-9]\d", digits):
            return self._say(digits[:2]) + self._say(digits[2:])
        if digits == "1":
            return "ett" if word.startswith(("å", "tall", "roms")) else "en"
        said = self._glue(digits)
        return re.sub("én$", "ett" if word.startswith("å") else "en", said)

    def _scaled(self, written: str, big: str) -> str:
        """A number with its thousands or millions: "50k", "2,5 mill"."""
        one, many = BIG[big]
        if many == "tusen" and written.isdigit():
            return self._say(int(written) * 1000)
        return f"{self._number(written, neuter=many == 'tusen')} {one if written == '1' else many}"

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        said = self.language.months[MONTHS[name.lower().rstrip(".")] - 1]
        return said.capitalize() if name.istitle() and said == name.lower() else said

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

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, _, month, last, sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if sign == "." and not (year or ON_DAY.search(before(m)) or after(m)[:1] == "."):
            return None
        first = self._date(day, month) if month else self._nth(day)
        return f"{first} til {self._date(last, last_month, year)}"

    def _slash_date(self, m: re.Match[str]) -> str | None:
        day, month = m[1] or m[3], m[2] or m[4]
        if SEASON.search(before(m)):
            return f"{self._two(day)} {self._two(month)}"
        if (
            not is_date(day, month)
            or re.match(rf"[- ]?(?:finale|stjerner|poeng|rett|(?:{longest_first(COUNTED)})(?!\w))", after(m))
            or LABEL.search(before(m))
            or re.search(r"(?i)(?<!\w)(?:str\.?|størrelse) $", before(m))
            or (not ON_DAY.search(before(m)) and self._is_share(day, month, after(m)))
        ):
            return None
        if (RATED.search(before(m)) and month in {"4", "5", "6", "10"}) or PRESSURE.search(before(m)):
            return None
        # "10/10 anbefales".
        if day == month == "10" and not ON_DAY.search(before(m)) and not re.match(" kl", after(m)):
            return f"{self._say(day)} av {self._say(month)}"
        return self._date(day, month)

    def _is_fraction(self, m: re.Match[str]) -> bool:
        if m[4] or m[1]:
            return True
        return self._is_share(m[2], m[3], after(m)) and not GRADED.search(before(m)) and not LABEL.search(before(m))

    @staticmethod
    def _is_share(top: str, bottom: str, follows: str) -> bool:
        pair = int(top), int(bottom)
        if pair[0] >= pair[1] or pair[1] not in {2, 3, 4, 5, 6, 8, 10, 16}:
            return False
        return pair in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)} or bool(re.match(r" ?(?:av |del|tomme|[\"”])", follows))

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if len(last) == 2 and sign != "/" and int(last) <= int(first[2:]):
            return None
        if (len(last) == 4 and not re.match(r"1[1-9]|20", last)) or re.search(r"(?i)\bkl[. ]*$", before(m)):
            return None
        if sign == "/" and len(last) == 4 and int(last) - int(first) != 1:
            return f"{self._year(first)} skråstrek {self._year(last)}"
        joint = " " if sign == "/" else " og " if BETWEEN.search(before(m)) else " til "
        return self._year(first) + joint + (self._year(last) if len(last) == 4 else self._two(last))

    @staticmethod
    def _at(letter: str, written: str) -> str:
        return letter + ("lokken" if written == "lokken" else "lokka")

    @staticmethod
    def _again(m: re.Match[str], last: int) -> str:
        """The second "klokka" of "kl. 9 og kl. 15"."""
        return "klokka " if re.search(r"(?i)og kl\.? ?$", m.string[: m.start(last)][-8:]) else ""

    def _clock(self, hour: str, minutes: str | None) -> str:
        """One o'clock is "ett", and 21 mostly "tjueén"."""
        said = self._say(hour, neuter=int(hour) == 1)
        if not minutes or minutes == "00":
            return "null null null" if minutes and int(hour) == 0 else said
        return f"{said} {self._two(minutes)}"

    def _two(self, digits: str) -> str:
        return self._spell(digits) if digits[0] == "0" else self._say(digits)

    def _duration(self, m: re.Match[str]) -> str:
        """Hours, minutes and seconds, without the ones that are nought."""
        said = [
            f"{self._number(part)} {many}" if "," in part else self._lasting(part, one, many, neuter=one != "time")
            for part, one, many in zip(
                m.groups(), ("time", "minutt", "sekund"), ("timer", "minutter", "sekunder"), strict=False
            )
            if part.strip("0,")
        ]
        return " og ".join(filter(None, [", ".join(said[:-1]), *said[-1:]]))

    def _lasting(self, digits: str, one: str, many: str, *, neuter: bool = False) -> str:
        return f"{self._say(digits, neuter=neuter)} {one if int(digits) == 1 else many}"

    @staticmethod
    def _joint(m: re.Match[str], last: int) -> str:
        """The word between two ends: what stands there, or "og" after "mellom"."""
        between = m.string[: m.start(last)][-12:]
        written = re.search(r"\s(og|til)\s(?:kl\.? )?$", between)
        return f" {written[1]} " if written else " og " if BETWEEN.search(before(m)) else " til "

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, last, last_sign, last_minutes = m.groups()
        near = BY_CLOCK.search(before(m)) or HOURS_NEAR.search(before(m))
        if not minutes and not last_minutes:
            return None
        sure = (minutes and last_minutes) or (minutes or last_minutes) in {"15", "30", "45"}
        if ":" not in {sign, last_sign} and not (sure or near):
            return None
        if re.search(r"\s(?:og|til)\s", m[0]) and ":" not in {sign, last_sign} and not near:
            return None
        return self._clock(hour, minutes) + self._joint(m, 4) + self._clock(last, last_minutes)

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
            said.append(f"{self._say(int(decimals), neuter=coin == 'øre')} {coin}")
        return " og ".join(said)

    @staticmethod
    def _per(what: str | None) -> str:
        return f" per {PER[what]}" if what else ""

    def _sign_first(self, m: re.Match[str]) -> str:
        minus, money, one, two, big, per = m.groups()
        # "$1,662" has thousands.
        one = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1 \2", one)
        first = f"{self._number(one)} til " if two else ""
        return ("minus " if minus else "") + first + self._amount(two or one, money, big) + self._per(per)

    def _money_last(self, m: re.Match[str]) -> str:
        one, two, big, money, real, per = m.groups()
        first = f"{self._number(one)}{self._joint(m, 2)}" if one else ""
        # "38,- €".
        return first + self._amount(two, real or money, big) + self._per(per)

    def _part(self, bottom: int) -> str:
        """The name of a part: "tredjedel", "åttedel"."""
        return f"{self._nth(bottom) if bottom < 7 else self._glue(str(bottom))}del"

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int, unit: str | None) -> str:
        noun = UNITS[unit] if unit else None
        neuter = bool(noun[2]) if noun else noun_is_neuter(after(m))
        if bottom == 2:
            half = "et halvt" if neuter else "en halv"
            said = f"{self._say(whole, neuter=neuter)} og {half}" if whole else half
            return said + (f" {noun[0 if whole in {None, '1'} else 1]}" if noun else "")
        if bottom == 4 and top in {1, 3} and (noun or whole or is_followed(after(m))):
            part = "trekvart" if top == 3 else "et kvart" if neuter else "en kvart"
            said = f"{self._say(whole, neuter=neuter)} og {part}" if whole else part
            return said + (f" {noun[0 if whole in {None, '1'} else 1]}" if noun else "")
        parts = f"{'en' if top == 1 else self._say(top)} {self._part(bottom)}{'er' if top > 1 else ''}"
        said = f"{self._say(whole, neuter=neuter)} og {parts}" if whole else parts
        return said + (f" {noun[0 if whole in {None, '1'} else 1]}" if noun else "")

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        for number, own in ((one, unit_one), (two, unit_two if three else unit_two or unit), (three, unit)):
            if number:
                said.append(self._number(number) + (f" {self._unit_name(own, number)}" if own else ""))
        return " ganger ".join(said)

    @staticmethod
    def _unit_name(unit: str, *numbers: str | None) -> str:
        one, many, _ = UNITS[unit]
        return one if [n for n in numbers if n] == ["1"] else many

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        # "iPhone 5s" has a letter, and so has the house of "Storgata 5 L".
        if len(unit) == 1 and unit.isalpha() and (DEVICE.search(before(m)) or ADDRESS.search(before(m))):
            return None
        if unit == "d" and len(number) > 2:
            return None
        if unit in {"stk", "Stk", "STK"} and not per and is_followed(after(m)):
            return f"{self._number(number, neuter=True)} stykk"
        if unit == "s" and " " in m[0] and is_followed(m.string[m.end() - 2 :]):
            return None
        neuter = bool(UNITS[unit][2]) and not big
        said = self._scaled(number, big) if big else self._number(number, neuter=neuter)
        lead = {"+": "pluss ", None: ""}.get(sign, "minus ")
        return f"{lead}{said} {self._unit_name(unit, number if not big else '2')}{self._per(per)}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, big, unit, per = m.groups()
        if DEVICE.search(before(m)):
            return None
        follows = after(m)
        if re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two) and not (big or unit):
            falls = int(one) >= int(two)
            if re.match(r"0\d", one) and int(two) <= 24:
                return f"{self._clock(one, None)} til {self._clock(two, None)}"
            noun = is_followed(follows)
            if falls and (re.match(r"0\d", two) or BY_CLOCK.search(before(m))):
                return f"{self._clock(one, None)} til {self._clock(two, None)}"
            nil = (one == "0" and len(two) == 1) or re.search(r"\d[-–]\d\d?[,;] ?$", before(m))
            if (
                falls
                or (nil and not noun)
                or (SCORE.search(before(m)) and not noun)
                or (not noun and SCORED.search(follows[:12]))
                or re.match(r" ?\(\d[-–]\d\D", follows)
            ):
                return f"{self._say(one)} {self._say(two)}"
        if re.fullmatch(r"(?:1[1-9]|20)\d\d", one) and re.fullmatch(r"(?:1[1-9]|20)\d\d", two) and not (big or unit):
            return self._year(one) + self._joint(m, 2) + self._year(two)
        if not (big or unit) and one.isdigit() and int(one) > max(99, int(self._split(two)[0])):
            return f"{self._say(one)} {self._number(two)}"
        if re.fullmatch(r"0\d+", two):
            return f"{self._number(one)} {self._spell(two)}"
        neuter = bool(UNITS[unit][2]) if unit else noun_is_neuter(follows)
        return (
            self._number(one, neuter=neuter)
            + self._joint(m, 2)
            + self._number(two, neuter=neuter)
            + (f" {BIG[big][1]}" if big else "")
            + (f" {self._unit_name(unit, one, two)}" if unit else "")
            + self._per(per)
        )

    def _range_word(self, m: re.Match[str]) -> str | None:
        """A range in front of a word: "5-6-åringer", "10-12-tiden"."""
        if f"-{m[3]}" not in m[0]:
            return None
        if int(m[2]) < int(m[1]) < 100 and not m[3].startswith("tall"):
            return f"{self._say(m[1])} {self._say(m[2])}-{m[3]}"
        return f"{self._glue(m[1])} til {self._stem(m[2], m[3])}{m[3]}"

    def _plain(self, m: re.Match[str]) -> str | None:
        number, follows, ahead = m[1], after(m), before(m)
        if number.isdigit() and (len(number) > 6 or (number[0] == "0" and len(number) > 1)):
            return self._groups(number)
        if re.fullmatch(r"20\d\d", number):
            word = re.match(r" ([^\W\d_]+)", follows)
            return self._say(number) if word and word[1].lower() in COUNTED else self._year(number)
        whole, decimals = self._split(number)
        if (
            whole != "0"
            and len(decimals) == 2
            and PRICED.search(ahead)
            and not re.match(r" ?(?:[%°]|prosent|poeng|mil)", follows)
        ):
            return self._say(whole) + (f" {self._two(decimals)}" if decimals != "00" else "")
        # "Kapittel 1 handler om" has no noun of the number.
        return self._number(number, neuter=not LABEL.search(ahead) and noun_is_neuter(follows))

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
        if " " in m[0] and not re.match(rf"{N} ?{UNIT}|\d\d?(?:[.:/]\d|\.? {MONTH})|{MONTH} \d", after(m)):
            return None
        if re.search(rf"(?i)(?:\d|\d ?(?:{UNIT})|(?<!\w)(?:{MONTH})|(?:19|20)\d\d)$", ahead):
            return " til "
        return None if " " in m[0] else " "

    # ---- letters and words ----

    def _net(self, m: re.Match[str]) -> str | None:
        """The "5g" of a telephone, not of salt."""
        word = re.match(r"[ -]?([^\W\d_]+)", after(m))
        is_net = m[0][-1] == "G" or not word or word[1].lower() in STOP or NET.match(word[1])
        return f"{self._say(m[1])} G" if is_net or NET.search(before(m)[-30:]) else None

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters + digits in UNITS:
            return UNITS[letters + digits][1] if not re.search(r"\d ?$", before(m)) else None
        if letters == "x":
            return f"ganger {self._say(digits)}"
        if letters.lower() in {"kl", "nr", "ca", "kr", "max", "min", "maks"} or letters in MONEY:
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
        """The letter of "6B", "5G" and "20 C". A letter that is a unit stays with it, if no street is before it."""
        letter = f"{self._say(m[1])} {m[2]}"
        if ADDRESS.search(before(m)):
            return letter
        if m[2] == "A":
            return f"{self._say(m[1])} ampere" if CURRENT.search(before(m)[-25:] + after(m)[:15]) else letter
        if m[2] == "C" and int(m[1]) > 9:
            return f"{self._say(m[1])} grader"
        glued = " " not in m[0]
        return letter if (glued and m[2] not in UNITS and m[2] != "K") or m[0] in {"4K", "8K"} else None

    def _king(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[2])
        return f"{m[1]} den {self._nth(number)}" if roman(number) == m[2] else None

    def _roman(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[1])
        if roman(number) != m[1] or m[1] in {"XX", "XXX"}:
            return None
        if ROMAN_NEAR.search(before(m)):
            return self._say(number)
        # "VI" is "we" in capitals, "I" is "in", and "X" may be anything.
        sure = len(m[1]) > 1 and m[1] != "VI" and re.search(r"[^\W\d_][a-zæøå]+ $", before(m))
        return self._say(number) if sure else None

    def _like(self, written: str, said: str) -> str:
        return self.language.capital(said) if written[0].isupper() else said

    def _word(self, m: re.Match[str]) -> str | None:
        written, follows = m[0], after(m)
        low = written.lower()
        name = next((w for w in (written, low, *(s for s in WORDS if s.lower() == low)) if w in WORDS), low)
        if is_foreign(m) if low.isalpha() else is_english(m):
            return None
        noun = re.match(r" \w{3,}?(?:(inger|sjoner|heter|gier|elser|nader)|ing|sjon|het|nad)(?!\w)", follows)
        if WORDS[name] == "eventuelt" and noun:
            return self._like(written, "eventuelle" if noun[1] else "eventuell")
        # "Han er best. Det" is no short form, but "best. antall" is one.
        if (
            low.rstrip(".") in DATA["also_words"]
            and low not in DATA["before_number"]
            and not (low[-1] == "." and re.match(r",? ?[a-zæøå\d]", follows))
        ):
            return None
        if low in DATA["before_number"] and not re.match(r"[ .:/]*(?:[+−-]?\d|[IVX]+(?!\w))", follows):
            return None
        if low.rstrip(".") in {"mm", "min", "mv"} and re.search(r"\d ?$", before(m)):
            return None
        if name == "max" and written != low:
            return None
        # Short forms in capitals are mostly names: "MM", "ANG".
        if written.isupper() and len(written) > 1 and low not in DATA["shouted"]:
            return None
        shouted = written.isupper() and len(written) > 1 and re.search(r"[^.!?\s] $", before(m))
        # "3. div.", "10. kl.".
        if re.search(r"\d\. ?$", before(m)) and low.rstrip(".") in {"div", "kl"}:
            return ("divisjon" if low[0] == "d" else "klasse") + (
                "." if written[-1] == "." and ends_sentence(follows) else ""
            )
        if low.rstrip(".") in DEFINITE and re.search(r"(?i)(?<!\w)(?:i|fra|til|på|ved) $", before(m)):
            return DEFINITE[low.rstrip(".")] + ("." if written[-1] == "." and ends_sentence(follows) else "")
        # "Det nye nr mitt".
        if WORDS[name].endswith("nummer") and (
            re.match(r" (?:mitt|ditt|sitt|hans|hennes|vårt|deres)(?!\w)", follows)
            or re.search(r"(?i)(?<!\w)det (?:nye|gamle|andre|rette) $", before(m))
        ):
            return self._like(written, f"{WORDS[name]}et")
        said = WORDS[name] if shouted else self._like(written, WORDS[name])
        ends = written.endswith(".") and ends_sentence(follows)
        return f"{said}." if ends and (low not in DATA["no_stop"] or not follows.strip()) else said
