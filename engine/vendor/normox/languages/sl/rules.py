"""Slovenian: the case and gender of a number come from the noun after it and the preposition before it."""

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
UNITS, MONEY, BIG, PER, WORDS = DATA["units"], DATA["money"], DATA["big"], DATA["per"], DATA["words"]
DAYS, MONTHS, TITLES, PLACES = DATA["days"], DATA["months"], DATA["titles"], DATA["places"]
PREPOSITIONS, SKIPPED, STOP = DATA["prepositions"], set(DATA["skipped"]), set(DATA["stop"])
ENGLISH, NEAR, BOOKS = DATA["english"], DATA["near"], DATA["books"]

# A tag of a noun: gender (m, f, n), number (s, d, p) and case (n, g, d, a, l, i). In the patterns "$" is the stem of a
# noun and "0" its bare form; "i" are the feminine nouns with no ending: "stvar".
PATTERNS, ADJECTIVES = DATA["patterns"], DATA["adjectives"]
SOFT = ("c", "č", "š", "ž", "j")


def forms(written: str, kind: str) -> dict[str, dict[str, str]]:
    """All the forms of a noun of the lists: "teden/tedn" is the bare form and the stem, "tekma/tekem" the other way."""
    first, _, second = written.partition("/")
    if kind in "fn":
        stem, bare = first[:-1], second or first[:-1]
        if first.endswith("je") and not second and stem[-2] not in "aeiou":
            bare = stem[:-1] + "ij"
    else:
        stem, bare = second or first, first
    soft = kind in "mn" and stem.endswith(SOFT)

    def form(pattern: str) -> str:
        if soft and pattern[1:2] == "o":
            pattern = pattern[0] + "e" + pattern[2:]
        return pattern.replace("$", stem).replace("0", bare)

    return {number: {case: form(what) for case, what in cases.items()} for number, cases in PATTERNS[kind].items()}


NOUNS: dict[str, tuple[str, dict[str, dict[str, str]]]] = {}
TAGS: dict[str, list[str]] = {}
for _kind, _words in DATA["nouns"].items():
    for _written in _words:
        _gender, _forms = {"i": "f", "ma": "m"}.get(_kind, _kind), forms(_written, _kind[0])
        NOUNS[_written.partition("/")[0]] = _gender, _forms
        for _number, _cases in _forms.items():
            for _case, _word in _cases.items():
                _said = _cases["g"] if _kind == "ma" and _number + _case == "sa" else _word
                TAGS.setdefault(_said.lower(), []).append(_gender + _number + _case)
TAGS = {word: sorted(tags, key=lambda tag: tag[2] != "n") for word, tags in TAGS.items()} | DATA["special"]


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])})(?!\w){rest}$")


# A number: "1.200.000", "1 200 000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}, ?000(?!\d)|[1-9]\d{0,2},\d{3}\.\d\d(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
LOW = "[a-zčšžćđ]"
UP = "[A-ZČŠŽĆĐ]"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[a-zčšž\d(,;:/)+]))?"
# "5 s popustom" and "5 h koncu" have a preposition.
UNIT = (
    rf"(?:(?!s\s(?:\d|(?!(?:pri|po|do|so|ali|ni)\b)\w+[mio]\b))(?!h\s[kg]\w)(?!t\.\s?[lm]\.)(?:{longest_first(UNITS)}))"
    rf"(?:(?<=[%°‰º˚²³″′])|(?![\w²³]|['’]\w|-\w|\.(?:[a-z]|\d)|/(?!(?:cm|m)[23](?!\d))[^\W\d_]+\d))"
)
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[€$£])(?={UP}(?:{LOW}|\s))|(?!\w|-[^\W\d_]))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or name.isupper())})"
BIGS = rf"(?:{longest_first(name for name in BIG if len(name) > 1)}|(?<=\d)[kKM])(?!\w)"
PERS = rf"(?:\.?\s?/\s?({longest_first(PER)})(?!\w)(?:\.(?=\s*[a-zčšž+(,;]))?)?"
FULL_MONTHS = [
    *("januar", "februar", "marec", "april", "maj", "junij"),
    *("julij", "avgust", "september", "oktober", "november", "december"),
]
MONTH_FORMS = {word for name in FULL_MONTHS for word in NOUNS[name][1]["s"].values()}
MONTH = rf"(?i:{longest_first(MONTH_FORMS)})(?!\w)"
SHORT_MONTH = rf"(?i:{longest_first(name for name in MONTHS if name != 'maj')})(?!\w)\.?"
YEAR = r"(?:1\d|20)\d\d"
WHOLE_DAYS = {forms[0]: forms for forms in DAYS.values()}
FULL_DAY = r"(?:ponedelj\w+|tor(?:ek|k\w+)|sred[aeo]|četrt(?:ek|k\w+)|pet(?:ek|k\w+)|sobot[aeo]|nedelj[aeo])"
DAY = rf"(?:{longest_first(DAYS)})"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = r"(?:\s?(?:h|H|ur[aeiou]|ur\.)(?!\w))"
JOIN = r"(?:[Ii]n|ali|do|oziroma|oz\.|pa)"
SCORE, CODE = (
    near("score", r"[^.!?\n]{0,40}"),
    near("code", r"\.?[^\w\n]{0,3}(?:(?:je|za|na|št|številka|številko|za \w+)\b\W{0,3}){0,3}"),
)
CALL, RACE = (
    near("call", r"(?: na| št\.| številko| številki)? (?:11[23] (?:ali|in) )?"),
    near("race", r"[^.!?\n]{0,30}"),
)
RATIO, VERSION = near("ratio", r"[^.!?\n]{0,20}"), near("version", r"[ :]{0,2}")
SCREEN, RATED = near("screen", r"[^.!?\n]{0,40}"), near("rated", r"[^.!?\n]{0,20}")
SCREEN_AFTER = re.compile(rf"\W{{0,3}}(?:{longest_first(NEAR['screen'])})(?!\w)")
LABEL = re.compile(rf"(?i)(?<!\w)(?:{longest_first([*NEAR['label'], *MONTH_FORMS])}|št\.|l\.) (?:(?:in|ali) )?$")
ON_DAY = re.compile(
    rf"(?i)(?<!\w)(?:na|dne|dan|datum|do|od|v|{FULL_DAY}|{DAY}\.?|rojen\w?|objavljeno|s|z|po|pred|za)[ :,(]*$"
)
TIME_BEFORE = re.compile(
    r"(?i)(?<!\w)(?:ob|od|do|okoli|okrog|po|pred|med|na|za|čez|približno ob|cca|ura je|je ura|začetek|"
    rf"zjutraj|zvečer|{FULL_DAY}|{DAY}\.?)[ :,]*$"
)
CLOCK_WORD = re.compile(r"(?i)(?<!\w)(?:ura(?: je)?|prihod|odhod|začetek|pričetek|start|odprto)[ :]+$")
ARRANGED = re.compile(r"(?i)(?<!\w)(?:zmenjen|dogovor|naročen|rezerv|zmeni|vabljen)\w*(?: \w+)? za $")
QUARTERS = {"00", "15", "30", "45"}
OPENING = re.compile(r"(?:^|[\n|:=(•])\W*$")
# "pri nakupu 5 kozarcev", "v obsegu 6 ur", "skupina 5 ljudi": the number is in the genitive.
OF_WHAT = re.compile(
    rf"(?i)(?<!\w)(?:(?:v|pri|na|ob|po|za|z|s|zaradi|do|od|o)\s(?:{LOW}+(?:m|ni|no|i)\s)?(?:{longest_first(NEAR['of'])})"
    rf"|(?:skupin|ekip|družin|množic)[aeo])\s$"
)
HIGH = re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR['high'])})\w*[^.!?\n]{{0,40}}\sna\s$")
NUMBER_OF = re.compile(rf" (?:{longest_first(NEAR['number_of'])})(?!\w)")
EVENT = longest_first(NEAR["event"])
KING = re.compile(rf"(?<!\w)(?:{longest_first(NEAR['kings'])})(?:a|u|om|em|)\s$")
AGO = re.compile(rf"(\d[\d.,:]*\.?(?:\s?(?:{UNIT}|{MONEYS}))?)\s?(?:(?:\s{LOW}{{2,}})?\s{JOIN}\s|[-–—/,]\s?)$")
ADJECTIVE = re.compile(
    r"\w+(?:n|sk|šk|čk|v|šk|t|j|š|č|r|l|d|k|g|z|p|m|b)(?:ih|imi|im|ega|emu|em|ima)|\w+(?:n|sk|šk|čk|ov|ev|iv|av|ji|jš|šj|lj|čj|žj|at|it"
    r"|et|uj|oč|eč|el|ol|al)(?:i|a|e|o)|(?:nov|star|mal|velik|mlad|dober|dobr|slab|drag|dolg|kratk|cel|poln|let|bel|črn|"
    r"rdeč|zadnj|prv|tak|dodaten|cel|star|nov|velik|hud)(?:i|a|e|o)?"
)
HOW = re.compile(r"(?:[^\W\d_]{3,}(?:n|sk|šk|t|ov)|dobr|nov)(?:[aeio]|ih|imi?|ega|emu|em)")
SAINTS = (
    "Ana",
    "Marija",
    "Lucija",
    "Barbara",
    "Katarina",
    "Marjeta",
    "Uršula",
    "Helena",
    "Trojica",
    "Magdalena",
    "Neža",
)
MEN_IN_A = ("Miha", "Luka", "Jaka", "Žiga", "Matija", "Andrija", "Sava", "Aljoša", "Grega", "Nejca", "Jurca")

ONES = ["", "ena", "dva", "tri", "štiri", "pet", "šest", "sedem", "osem", "devet"]
TEENS = ["deset", "enajst", "dvanajst", *(f"{ONES[n]}najst" for n in range(3, 10))]
TENS = ["", "", "dvajset", *(f"{ONES[n]}deset" for n in range(3, 10))]
HUNDREDS = ["", "sto", "dvesto", "tristo", *(f"{ONES[n]}sto" for n in range(4, 10))]
# One to four by gender, in the order of the cases n g d a l i.
SMALL = {
    (1, "m"): "en enega enemu en enem enim",
    (1, "n"): "eno enega enemu eno enem enim",
    (1, "f"): "ena ene eni eno eni eno",
    (2, "m"): "dva dveh dvema dva dveh dvema",
    (2, "f"): "dve dveh dvema dve dveh dvema",
    (3, "m"): "trije treh trem tri treh tremi",
    (3, "f"): "tri treh trem tri treh tremi",
    (4, "m"): "štirje štirih štirim štiri štirih štirimi",
    (4, "f"): "štiri štirih štirim štiri štirih štirimi",
}
ORDINALS = ["ničt", "prv", "drug", "tretj", "četrt", "pet", "šest", "sedm", "osm", "devet"]
SIZES = [(10**12, "bilijon"), (10**9, "milijarda"), (10**6, "milijon")]
PARTS = {2: "polovica", 3: "tretjina", 4: "četrtina"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*", "krat")
    | dict.fromkeys("÷/:", "deljeno s")
    | {"+": "plus", "=": "je", "≈": "je približno", ">": "večje od", "<": "manjše od"}
    | {"≥": "večje ali enako", "≤": "manjše ali enako"}
)
NUMBERED = {name[:1].upper() + name[1:]: said for name, said in DATA["numbered"].items()} | DATA["numbered"]
SHORT = {name[:1].upper() + name[1:]: said for name, said in DATA["short"].items()} | DATA["short"]
SHORTENED = re.compile(rf"^\s(?:{longest_first(SHORT)})\.(?=\s{LOW}{{3}})")
SITES = r"si|com|net|org|info|eu|hr|rs|it|at|de|io|edu|gov|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
ORDINAL_ENDING = r"(?:tj|[vgtmd])?(ega|emu|em|im|i|a|e|o)"
TIME_UNITS = {"ura", "minuta", "sekunda", "dan", "teden", "mesec", "leto"}

# What long numbers belong to, and where a day or a result stands: "tor 16h", "rok je do 15.", "poraz (0-2)".
NUMBERED_LONG = re.compile(
    r"(?i)(?<!\w)(?:pogodb|račun|naročil|kartic|polic|zadev|faktur|pošiljk)\w*:? (?:(?:št\.?|številk\w):? ?)?$"
)
OTHER_DAY = re.compile(r"(?i)(?<!\w)(?:pon|tor|sre|čet|pet|sob|ned)(?:\.|:)?\s(?=\d)")
AFTER_DAY = re.compile(rf"(?i)(?<!\w)(?:{FULL_DAY}|{DAY}\.?):? $")
DEADLINE = re.compile(
    r"(?i)(?<!\w)(?:rok(?:a|u|i)?(?!\w)|plača|prijav|odda|vrni|najkasneje|pošlj|posla|javi)"
    r"[^.!?\n]{0,40}(?<!\w)(?<!\d )do $"
)
MATCH = re.compile(
    r"(?i)(?<!\w)(?:poraz|zmag|premag|tekm|lig[aeio]|nogomet|košark|rokomet|gol(?:a|ov)|remi|gost(?:je|uje)|prvenstv)"
)
AGED_ROW = re.compile(r"(?i)(?<!\w)(?:otro|dojenč|starost|let)\w*[^.!?\n]{0,15}$")
TEAMS = re.compile(rf"(?:^|[\n:,;(] ?){UP}[\w.]+(?: {UP}\w+)? ?[-–] ?{UP}[\w.]+(?: {UP}\w+)? $")
ENGLISH_UNITS = {"km": "kilometer", "m": "meter", "cm": "centimeter", "mm": "millimeter", "kg": "kilogram"}


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 90]


def governor(text: str) -> str:
    """The preposition that a number depends on, past words like "več kot" and the numbers it is joined with."""
    text = re.sub(r"(?<=\s)[-−–+]$", "", text)
    than = text.endswith(" kot ")
    for _ in range(7):
        if joined := AGO.search(text):
            text = re.sub(r"(?<=\s)[-−–+]$", "", text[: joined.start()])
            continue
        word = re.search(r"(?<![\w-])([^\W\d_]+\.?)\s+$", text)
        if not word:
            return ""
        low = word[1].lower()
        if low in PREPOSITIONS:
            # "4 h 12 min" has an hour.
            return "" if len(low) == 1 and re.search(r"\d\s?$", text[: word.start()]) else low
        if OF_WHAT.search(text):
            return "" if than else "brez"
        if low not in SKIPPED and not (low.endswith(("ih", "imi")) and ADJECTIVE.fullmatch(low)):
            return ""
        text = text[: word.start()]
    return ""


def guess(word: str) -> list[str]:
    """What an unknown noun or adjective can be by its ending."""
    for ending, tags in DATA["endings"]:
        if word.endswith(ending) and len(word) > len(ending):
            return tags.split()
    return ["msn", "msa", "fpg", "npg"]


def noun(text: str) -> list[str]:
    """The tags of the noun after a number, past its adjectives and past "in 5" or "-10"."""
    text = re.sub(rf"^(?:\.?(?:\s{JOIN}\s|,\s|{DASH})\d+(?:[.,]\d+)*(?!\w))+\.?", "", text)
    text = SHORTENED.sub("", text)
    words = re.findall(r"\s([^\W\d_]+(?:-[^\W\d_]+)*)", re.split(r"[^\w\s-]|\d|\s[-–]\s|\n", text)[0])
    last: list[str] = []
    for n, word in enumerate(words[:4]):
        low = word.lower()
        if low in STOP:
            break
        if low in TAGS:
            # "Ur" and "let" after "v" mean what they say, but a name is no noun.
            return TAGS[low]
        if word.isupper() and len(word) > 1:
            continue
        if word[0].isupper():
            break
        last = guess(low)
        more = n + 1 < len(words) and words[n + 1].lower() not in STOP and words[n + 1][0].islower()
        if not (more and ADJECTIVE.fullmatch(low)):
            return last
    # An adjective that stands for people: "5 zaposlenih".
    return ["mpg", *last] if "mpl" in last else last


def class_of(number: int) -> str:
    return {1: "s", 2: "d", 3: "p", 4: "p"}.get(number % 100, "g")


def pick(tags: list[str], kind: str, cases: str) -> tuple[str, str]:
    """The gender and the case of a number of a kind (one, two, three or many) with a noun that can have these tags."""
    if kind == "g":
        found = {tag[2]: tag[0] for tag in reversed(tags) if tag[1] == "p"}
        if "l" in cases and "l" in found:
            return found["l"], "l"
        for case in cases:
            if case in "na" and found.keys() & set("nga"):
                return "m", "n"
            if case in found:
                return found[case], case
        if not found and cases[:1] in {"g", "d", "i"}:
            return "m", cases[0]
        only = set(found)
        return ("m", only.pop()) if len(only) == 1 and not only & set("nga") else ("m", "n")
    fitting = [tag for tag in tags if tag[1] == kind]
    for case in cases:
        for tag in fitting:
            if tag[2] == case:
                return tag[0], case
    if fitting:
        # "2-6 mesecev", "(3 komentarjev)".
        return fitting[0][0], "a" if fitting[0][2] == "g" and kind != "s" else fitting[0][2]
    return (tags[0][0] if tags else "m"), cases[:1] or "a"


def adjective(stem: str, tag: str) -> str:
    ending = ADJECTIVES[tag[:2]][tag[2]]
    return stem + ("e" if ending == "o" and tag[:2] == "ns" and stem.endswith(SOFT) else ending)


def phrase(name: str, number: str, case: str) -> str:
    """A unit in a number and case: "kvadratni meter", "kilometer na uro", "stopinja Celzija"."""
    words = name.split()
    at = next(n for n, word in enumerate(words) if word in NOUNS)
    gender, cases = NOUNS[words[at]]
    ahead = [adjective(word[:-1], gender + number + case) for word in words[:at]]
    return " ".join([*ahead, cases[number][case], *words[at + 1 :]])


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}(?:\.\d+)?|,000|,\d{3}\.\d+)", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals


def cardinal(number: int, gender: str = "", case: str = "n") -> str:
    """The words of a number. Without a gender it is said alone: "ena, dva, tri, štiri"."""
    if not number:
        return "nič"
    out: list[str] = []
    rest = number
    for size, name in SIZES:
        many, rest = divmod(rest, size)
        if many:
            own = case if not rest else "n"
            kind = class_of(many)
            form = phrase(name, *(("p", "g" if own in "na" else own) if kind == "g" else (kind, own)))
            out.append(form if many == 1 else f"{cardinal(many, NOUNS[name][0], own)} {form}")
    thousands, rest = divmod(rest, 1000)
    if thousands:
        out.append("tisoč" if thousands == 1 else f"{cardinal(thousands, 'm', 'a')} tisoč")
    hundreds, rest = divmod(rest, 100)
    out += [HUNDREDS[hundreds]] if hundreds else []
    if 0 < rest < 5:
        forms_ = SMALL.get((rest, gender)) or SMALL.get((rest, "f" if gender else ""))
        out.append(forms_.split()["ngdali".index(case)] if forms_ else ONES[rest])
    elif rest:
        tens, ones = divmod(rest, 10)
        said = (
            ONES[rest] if rest < 10 else TEENS[ones] if tens == 1 else (f"{ONES[ones]}in" if ones else "") + TENS[tens]
        )
        ending = {"g": "ih", "l": "ih", "d": "im", "i": "imi"}.get(case, "")
        if ending and rest in {7, 8}:
            said = said.replace("em", "m")
        out.append(said + ending)
    return " ".join(out)


def ordinal(number: int) -> str:
    """The stem of an ordinal: "enaindvajset", "sto prv", "dvatisoč"."""
    rest = number % 100
    if not rest:
        size, name = next(((s, n) for s, n in SIZES if number % s == 0 and number), (0, ""))
        if size:
            many = "" if number == size else cardinal(number // size, "m", "a").replace(" ", "")
            return many + ("milijont" if name == "milijon" else name.removesuffix("a") + "t")
        if number % 1000 == 0:
            return "ničt" if not number else cardinal(number, "m", "a").replace(" ", "")
        ahead, _, last = cardinal(number).rpartition(" ")
        return f"{ahead} {last}t".strip()
    if rest < 10:
        return f"{cardinal(number - rest)} {ORDINALS[rest]}" if number > rest else ORDINALS[rest]
    return cardinal(number)


def stem(digits: str) -> str:
    """A number that grows together with the word after it: "dvoletni", "petnajstletni"."""
    number = int(digits)
    small = {1: "eno", 2: "dvo"}.get(number % 100)
    return (cardinal(number - number % 100).replace("nič", "") + small if small else cardinal(number)).replace(" ", "")


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    if 1100 <= number < 2100 and number // 100 != 20 and number % 100 > 9:
        return f"{english(number // 100)} {english(number % 100)}"
    if 2009 < number < 2100:
        return f"twenty {english(number % 100)}"
    name, size = next(pair for pair in (("million", 10**6), ("thousand", 1000), ("hundred", 100)) if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def english_day(number: int) -> str:
    ahead, dash, last = english(number).rpartition("-")
    odd = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth"}
    odd |= {"twelve": "twelfth", "twenty": "twentieth", "thirty": "thirtieth"}
    return ahead + dash + odd.get(last, f"{last}th")


SLOVENE = STOP - {"in", "to", "a", "me", "on", "do", "so", "off", "gor", "plus", "minus"} - set(ENGLISH["words"])


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands among English words: names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead} {follows}"
    known = sum(word in ENGLISH["words"] for word in re.findall(r"[a-z']+", around.lower()))
    return known > 1 and not re.search(r"(?i)[čšž]|\bleta\b", around) and not SLOVENE & set(around.lower().split())


def like(written: str, said: str) -> str:
    return said[:1].upper() + said[1:] if written[:1].isupper() else said


def is_moved(m: re.Match[str]) -> bool:
    """Whether "from 13h to 14.30" is of the clock: "from 5.24 to 5.16" can be a price."""
    return bool(re.search(r"\d\s?[:h]", m[0])) or (min(int(m[2]), int(m[4])) > 6 and m[0][-1] in "05")


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._notes()
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._endings()
        yield from self._money()
        yield from self._shares()
        yield from self._ordinals()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "št. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    # ---- places ----

    def _notes(self) -> Iterable[Step]:
        """Signs and short forms of notes, tables and adverts that later steps would take for something else."""
        yield r"(?<!\w)([xX])(86|64)(?![\w%]|[.,]\d)", lambda m: f"{m[1]} {self._say(m[2])}"
        yield (
            (
                r"(?<![\w.,/-])(?<!\d )(?!(?:\d{4}[ -])?(?:19|20)\d\d[ -](?:19|20)\d\d)"
                r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w/-]|[.,]\d)"
            ),
            lambda m: self._groups(m[0]),
        )
        # "Pogodba št. 20231145".
        yield (
            START + r"\d{6,}" + END,
            lambda m: (
                self._groups(m[0])
                if NUMBERED_LONG.search(before(m)) and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                else None
            ),
        )
        # "2,2,6,6-tetrametil".
        yield (
            START + rf"(\d\d?(?:,\d\d?){{2,}})-(?={LOW}{{4}})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20. aprila".
        yield rf"(?m)^[-–—](?=\d\d?\.?\s?{MONTH})", lambda m: m[0]
        yield (
            r"(?<![\w.:/-])(\d{1,3}(?:,\d{3})+|\d{1,6})(?:\s?(km|m|cm|mm|kg))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: self._english_amount(m[1], m[2]) if (m[2] or "," in m[1]) and is_english(m) else None,
        )
        yield r"(?<!\w)[xX](?=\d{1,2} (?:kos\w*|kom\w*)(?!\w))", lambda _: "krat "
        yield START + r"1/2(?= (?:zvečer|zjutraj|opoldne|dnevno))", lambda _: "pol"
        # "HP" is also a brand: "100 HP ProLiant strežnikih".
        yield START + rf"(\d+)(?= HP {UP}{LOW})", lambda m: self._say(m[1])
        yield r"(?<!\w)(?<!\d )(št)(?=\s(?:mi\s)?je(?!\w))", lambda _: "številka"
        yield (
            START + rf"({N})\s(preb|kos)\.(?!\w)",
            lambda m: (
                (
                    f"{self._number(m[1])} prebivalcev"
                    if m[2] == "preb"
                    else self._measured(m[1], "kos", self._unit_case(before(m), "kos"))
                )
                + ("." if re.match(rf"\s*$|\s*\n|\s+{UP}", after(m)) else "")
            ),
        )
        yield (
            r"(?<![\w.])(I{1,3}|IV|VI{0,3}|IX)(?:\.\s?|\.?-)([a-f])(?=\srazred)",
            lambda m: f"{self._nth(from_roman(m[1]), self._tag(1, noun(after(m)), before(m)))} {m[2]}",
        )
        # "Pet" is also five and "sob" is "of rooms": "tor 16h sestanek, pet 17h trening".
        yield (
            (
                r"(?i)(?<![\w.-])(?<!\w [-–—−] )(?:(pon|tor|sre|čet|ned)|pet|sob)"
                r"(?=:?\s\d\d?(?:[:.]\d\d|\s?h|\s?[-–]\s?\d\d?(?:[:.]\d\d|\s?h))(?!\w))"
            ),
            lambda m: (
                self._day(m[0], governor(before(m)))
                if m[1] or OTHER_DAY.search(before(m) + "|" + after(m)) or re.search(r"(?:^|[,;(\n]\s?)$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=, )(pon|tor|sre|čet)(?=\s[a-zčšž]{3})",
            lambda m: self._day(m[1], "") if OTHER_DAY.search(before(m) + "|" + after(m)) else None,
        )
        # "Pon. 8.15 servis", "tor. 16h".
        yield (
            START + rf"{HOUR}(?:[.:]([0-5][05])|(?=\s?[hH](?!\w)))(?:\s?[hH](?!\w))?"
            rf"(?![\w%]|[.,:/-]\d|\.\s?\d|\s?[-–—−]\s?\d|\s(?:do|in)\s\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: f"ob {self._clock(m[1], m[2], 'ob ')}" if AFTER_DAY.search(before(m)) else None,
        )
        # "Prestavljam s 13h na 14.30".
        yield (
            (
                rf"(?<!\w)([SsZz]) {HOUR}(?:[.:]{MINUTES}|\s?h) na {HOUR}(?:[.:]{MINUTES}|\s?h)"
                rf"(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            lambda m: (
                f"{m[1]} {self._clock(m[2], m[3], 'ob ')} na {self._say(m[4])}{self._minutes(m[5])}"
                if is_moved(m)
                else None
            ),
        )
        yield (
            r"(?<=\b[Vv] )(\d\d?)\s?h\s?([0-5]?\d)\s?min(?!\w)",
            lambda m: f"{self._measured(m[1], 'ura', 'l')} in {self._measured(m[2], 'minuta', 'l')}",
        )
        # "Akcija do 31.12: meso", "do 27.12, potem", "31.12: zaprto".
        yield (
            START + r"([12]?\d|3[01])\.(1[0-2])(?=(:)\s|,?\s*$|,\s|\s[a-zčšž])",
            lambda m: (
                self._date(m[1], m[2])
                if (m[3] and OPENING.search(before(m)))
                or (
                    re.search(r"(?i)(?<!\w)(?:do|dne) $", before(m))
                    and (m[3] or int(m[1]) > 24)
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                    and (not noun(after(m)) or (int(m[1]) > 24 and "pg" not in {tag[1:] for tag in noun(after(m))}))
                )
                else None
            ),
        )
        # "Plačati do 25.", "rok je do 15. Hvala".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH}){UP})",
            lambda m: f"{self._nth(m[1], 'msg')}." if DEADLINE.search(before(m)) and is_date(m[1], "1") else None,
        )
        # Results: "poraz proti Brightonu (0-2)", "Olimpija - Maribor 0-2".
        yield (
            r"(?:(?<=\()|(?<=[^\W\d_] ))(\d\d?)[-–](\d\d?)(?=(\))|\s*$|\s*\n|[,;.!](?!\d))",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if (
                    m[3]
                    and (m[1] == "0" or MATCH.search(before(m) + "|" + after(m)))
                    and not AGED_ROW.search(before(m))
                )
                or (not m[3] and TEAMS.search(before(m)))
                else None
            ),
        )

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|\[[^\]\s]{1,20} [^\]\n]{0,80}=[^\]\n]{0,80}\]|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "štiriindvajset sedem"
        yield (
            rf"(?<![\w.,:/-])(\d{{1,6}})((?:st|nd|rd|th)(?!\w)|\s?%)?(?![\w%]|[.,:/]\d|-\w|\.?\s?{MONTH})",
            lambda m: (
                (english(int(m[1])) + (" percent" if m[2] else "") if (m[2] or "%")[-1] == "%" else m[0])
                if m[0][0] != "0" and is_english(m)
                else None
            ),
        )
        yield (
            r"(?<![\w.,:/-])(\d{1,2})(st|nd|rd|th)(?!\w)",
            lambda m: (
                {1: "first", 2: "second", 3: "third"}.get(int(m[1]))
                or (f"{english(int(m[1]))}th" if int(m[1]) in {4, 6, 7, 10, 11, 13, 14, 15, 16, 17, 18, 19} else None)
            ),
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "zvezdica", "#": "lojtra"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(386|[1-9]\d{0,2})[ /-]*((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)",
            lambda m: f"plus {self._spell(m[1])}, {self._groups(m[2])}",
        )
        yield (
            (
                r"(?<![\w.,:/-])\(?0(?:[1-7]\d?|80|90|[1-9]\d)\)?(?:[ /-]{0,3}\d{2,4}){2,4}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])0[1-9]\d{6,7}(?!\w|[.,/-]\d)"
            ),
            lambda m: (
                ("(" if m[0][0] == "(" and ")" not in m[0] else "") + self._groups(m[0])
                if 7 < len(re.sub(r"\D", "", m[0])) < 10 and not re.fullmatch(rf"\d\d/\d\d/{YEAR}", m[0])
                else None
            ),
        )
        yield START + r"SI ?56(?: ?\d{3,4}){3,5}(?: ?\d{1,3})?(?!\w)", lambda m: f"SI {self._groups(m[0][2:])}"
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and not re.fullmatch(rf"{YEAR}(?:[-/]\d{{2,4}})?", m[0])
                else None
            ),
        )
        yield (
            r"(?<!\w)(?:11[23]|911|999)(?!\w|[.,]\d)",
            lambda m: self._spell(m[0]) if CALL.search(before(m)) and not noun(after(m)) else None,
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])

    def _dates(self) -> Iterable[Step]:
        year = rf"(?:,?\s?({YEAR})(?![\w%]|[.,/:-]\d)(?:\s?(?:leta|l\.))?)?"
        yield (
            rf"(?i)(?<![\w-])({DAY}|{FULL_DAY})\.?{DASH}({DAY}|{FULL_DAY})(?!\w)" + STOP_SIGN,
            self._days,
        )
        yield (
            rf"(?i)(?<![\w-])(?!pet(?!\.|\s\d\d?\.\s?\d\d?\.))({DAY})(?!\w)(?:\.(?=\s*[a-zčšž\d(,;:/])|(?=,?\s\d\d?\.\s?\d))",
            lambda m: self._day(m[1], governor(before(m))),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1], "n"),
        )
        # "12.-15. 5. 2023", "28. 4. - 2. 5.", "med 1. 7. in 31. 8. 2023".
        yield (
            START + rf"(\d\d?)\.(?:\s?(\d\d?)\.)?(?:\s?({YEAR})\.?)?({DASH}|\sdo\s|\sin\s)"
            rf"(\d\d?)\.\s?(\d\d?)(?:\.\s?({YEAR})|\.(?!\s?\d)|(?=[,;)]|\s*$))" + r"(?!\w)(?:\s(?:leta|l\.))?",
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: (
                None
                if len(m[4]) == 2 and (VERSION.search(before(m)) or m[2] != ".")
                else self._date(m[1], m[3], m[4], self._date_case(before(m)))
                or (self._date(m[3], m[1], m[4]) if m[2] == "/" else None)
            ),
        )
        yield (
            rf"(?<={LOW}{{3}})(\d\d?)\.(\d\d?)\.({YEAR})(?!\w|[.,:/-]\d)",
            lambda m: f" {said}" if (said := self._date(m[1], m[2], m[3])) else None,
        )
        yield (
            START + r"(\d\d?)\.\s?(\d\d?)(\.)?(?![^\W_]|[.,:/-]\d|\.?\s?\d|\s?%)",
            self._short_date,
        )
        yield (
            START + rf"(0?[1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{FULL_MONTHS[int(m[1]) - 1]} {self._say(m[2])}"
                if m[1][0] == "0"
                and not re.search(r"(?i)(?:št(?:\.|evilk\w)|list\w*|zakon\w*|RS|EU)[^a-z]*$", before(m))
                else None
            ),
        )
        yield (
            START + rf"([1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{self._month(int(m[1]), 'g')} {self._say(m[2])}"
                if re.search(
                    r"(?i)(?<!\w)(?:kupljen|izdelan|registriran|veljav|reg\.|star)\w*(?: do| od| iz)? $", before(m)
                )
                else None
            ),
        )
        yield (
            rf"(?<!\w)((?:{'|'.join(name[:3] for name in ENGLISH['months'])})[a-z]*)\.? (\d\d?), ({YEAR})(?!\w)",
            lambda m: next(
                (
                    f"{name} {english_day(int(m[2]))}, {english(int(m[3]))}"
                    for name in ENGLISH["months"]
                    if name.startswith(m[1].replace("Sept", "Sep") if len(m[1]) < 5 else m[1]) and is_date(m[2], "1")
                ),
                None,
            ),
        )
        yield (
            START + rf"(\d\d?)\.?\s?({SHORT_MONTH}){year}",
            lambda m: self._date(m[1], str(self._month_number(m[2])), m[3], self._date_case(before(m))),
        )
        # "5.-9. maja", "od 13. maja–9. junija".
        yield (
            START + rf"(\d\d?)\.?(?:\s?({MONTH}))?{DASH}(\d\d?)\.?\s?({MONTH})",
            lambda m: (
                ("" if governor(before(m)) in {"od", "med", "do"} or m[4][-1] != "a" else "od ")
                + f"{self._nth(m[1], tag := 'msg' if m[4][-1] == 'a' else 'msn')} {m[2] + ' ' if m[2] else ''}"
                + f"do {self._nth(m[3], tag)} {m[4]}"
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)(?=\s({MONTH}))",
            lambda m: (
                self._nth(m[1], "msg" if m[2][-1] in "aA" else "msn")
                if is_date(m[1], "1")
                and (m[2][-1] in "aA" or (re.match(rf"\s{m[2]}\s{YEAR}(?!\d)", after(m)) and not is_english(m)))
                else None
            ),
        )
        yield (
            rf"(?<![\w-])({SHORT_MONTH})(?=\s?{YEAR}(?!\d))|(?<![\w-])({SHORT_MONTH})(?<=\.)(?=\s*(?:[-–]|\d))",
            lambda m: (
                like(m[0], self._month(self._month_number(m[0]), "l" if governor(before(m)) == "v" else "n")) + " "
            ),
        )
        yield rf"(?<![\w-])({MONTH}){DASH}({MONTH})", lambda m: f"{m[1]} do {m[2]}"
        yield (
            START + rf"({YEAR})({DASH})({YEAR}|\d\d)(?!\w|[.,/:-]\d)(?!\s?(?:{UNIT}|{MONEYS}))",
            lambda m: (
                f"{self._say(m[1])}{' in ' if governor(before(m)) == 'med' else ' do '}{self._say(m[3])}"
                if len(m[3]) == 4 or int(m[3]) > int(m[1][2:])
                else None
            ),
        )
        yield (
            START + rf"({YEAR})/({YEAR}|\d\d)(?![^\W_]|[.,:/-]\d)",
            lambda m: f"{self._say(m[1])} {self._say(m[2][-2:])}" if (int(m[1]) + 1) % 100 == int(m[2]) % 100 else None,
        )
        yield (
            r"(?<![\w.])l\.\s?(?=\d{4}(?!\d))",
            lambda m: "leto " if governor(before(m)) == "za" else "letu " if governor(before(m)) == "v" else "leta ",
        )

    def _times(self) -> Iterable[Step]:
        yield (
            rf"(?<!\w)((?:[1-3]\. ?|[1-3] )?)({longest_first(BOOKS)})\.? (\d{{1,3}})"
            rf"[,:]\s?(\d{{1,3}}(?:\s?[-–.,]\s?\d{{1,3}}(?![:\d]))*)" + END,
            lambda m: self._verses(m[1], m[2], m[3], m[4]),
        )
        yield (
            START
            + rf"{HOUR}(?:([:.]){MINUTES}(?!\d))?({O_CLOCK})?(?:({DASH})|\s(do|in|ali)\s){HOUR}(?:([:.]){MINUTES})?"
            rf"(?![\d%]|[.,:/]\d|\s?(?!h)(?:{UNIT}|{MONEYS}|{BIGS}))({O_CLOCK})?(?!\w)",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: ", ".join(
                self._measured(part, name, "a" if name != "ura" else "n")
                for part, name in zip(m.groups(), ("ura", "minuta", "sekunda"), strict=True)
                if part.strip("0") or name != "ura"
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._measured(m[1], 'minuta', 'a')} {self._measured(f'{int(m[2])},{m[3]}', 'sekunda', 'a')}"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        yield (
            r"(?<![\w.,:/-])(\d\d?)\s?['’′]\s?([0-5]\d)\s?(?:[\"”″]|''|’’)(?:/(km))?",
            lambda m: (
                f"{self._measured(m[1], 'minuta', 'a')} {self._measured(m[2], 'sekunda', 'a')}"
                + (" na kilometer" if m[3] else "")
            ),
        )
        yield r"(?<=\d) (?=\d\d:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"(\d\d?):([0-5]\d)" + END,
            lambda m: (
                f"{self._measured(m[1], 'minuta', 'a')} {self._measured(m[2], 'sekunda', 'a')}"
                if (int(m[1]) > 24 or m[1] in "123456789")
                and RACE.search(before(m))
                and not TIME_BEFORE.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}([:.]){MINUTES}({O_CLOCK})?(?![a-zčšž\d]|[.,:/-]\d)",
            lambda m: (
                self._measured(m[1], "ura", "n")
                if m[2] == ":" and m[3] == "00" and not m[4] and self._lasts(m)
                else self._clock(m[1], m[3], before(m))
                if m[4]
                or (m[2] == ":" and len(m[3]) == 2 and not RATIO.search(before(m)) and not self._is_score(m))
                or (TIME_BEFORE.search(before(m)) and governor(before(m)) == "ob")
                or CLOCK_WORD.search(before(m))
                or (
                    governor(before(m)) in {"okol", "okoli", "okrog", "od", "do", "po", "pred"}
                    and m[3] in QUARTERS
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                    and not noun(after(m))
                )
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\s?[hH](?!\w)" + STOP_SIGN,
            lambda m: (
                self._clock(m[1], "00", before(m))
                if governor(before(m)) in {"ob", "do", "od", "po"}
                or before(m).endswith(" do ")
                or (governor(before(m)) in {"pred", "okol", "okoli", "okrog"} and int(m[1]) > 5)
                or ARRANGED.search(before(m))
                else None
            ),
        )
        yield r"(?<=pol )(\d\d?)(?=\s?h(?!\w)|[^\w%]|$)(?:\s?h)?", lambda m: self._hour(m[1])
        yield (
            (
                rf"(?<!\w)(ob|do) {HOUR}(?![\w%]|[.,:/-]\d|\s?[-–]\s?\d)"
                rf"(?=[,!?;)]|\.\s?(?:$|{UP}\w)|\s*$|\s(?:zjutraj|zvečer|popoldne|dopoldne|ponoči)(?!\w))"
            ),
            lambda m: f"{m[1]} {self._hour(m[2])}" if m[1] == "ob" or m[2] == "1" else None,
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5-ih", "90-a", "16-letni", "3-krat"."""
        yield (
            START + r"(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[-–]\s?|(?<=\d)|\s(?=krat(?!\s?\d)))(krat\w*)",
            lambda m: f"{'en' if m[1] == '1' else cardinal(int(re.sub('[.,]', '', m[1]))).replace(' ', '')}{m[2]}",
        )
        yield START + r"(\d+)(?:-|(?<=\d))(?:t|m)?(ih|eh|imi|emi|ma|im|je)(?!\w)", self._case_ending
        yield (
            START + rf"(\d+)(?:-{ORDINAL_ENDING}|(?:t|tj|[vgmd])(ega|emu|em|i|a|e|o))(?!\w)",
            lambda m: ordinal(int(m[1])) + ("ega" if m[0].endswith("ga") and m[1][-1] != "2" else m[2] or m[3]),
        )
        yield (
            START + r"([1-9]|10)-?(ic|k)(a|e|i|o|ami|ah)(?!\w)",
            lambda m: (
                ["", "enk", "dvojk", "trojk", "štirk", "petk", "šestk", "sedmic", "osmic", "devetk", "desetk"][
                    int(m[1])
                ]
                + m[3]
            ),
        )
        yield (
            START + r"(\d+)(?:\s?[-–]\s?|\sdo\s)(\d+)\s?-\s?((?:let|dnev|urn|odstot|mesečn|minutn|člansk)\w+)",
            lambda m: f"{stem(m[1])} do {stem(m[2])}{m[3]}",
        )
        yield (
            START + r"(\d+)(?:,(\d+))?(?:-|-?\s(?=letn[aieo]\w*))([a-zčšž]{3,})(?!\w)",
            self._compound,
        )
        yield (
            START
            + r"(\d{1,3})(-?)\s((?:mesečn|dnevn|minutn|urn|sobn|tedensk|člansk|metrsk|izmensk)[aieo]\w*)(?=(\s\w+)?)",
            lambda m: stem(m[1]) + m[3] if m[2] or self._is_joined(int(m[1]), m[4]) else None,
        )
        yield START + r"(\d+) ?%-?(n(?:i|a|o|e|ih|im|ega|em|emu|imi)|en)(?!\w)", self._percent_adjective

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        yield START + r"(\d+),-(?![\w-])", lambda m: self._measured(m[1], "evro", self._unit_case(before(m), "evro"))
        yield r"\$(\d+)\$", lambda m: self._say(m[1])
        yield (
            rf"(?<![\w.,])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: self._amount(m, m[3], m[4], m[5], m[2], m[6]) if self._is_sign_first(m) else None,
        )
        yield (
            rf"(?:{START}|(?<={LOW}{{4}})|(?<=\s)(-))({N})(?:,-|\s?{MONEYS})?(?:(?:{DASH}|\s(?:do)\s)({N}))?{big}\s?({MONEYS}){STOP_SIGN}{PERS}",
            lambda m: self._amount(m, m[2], m[3], m[4], m[5], m[6]),
        )
        yield (
            rf"(?<![\w€$/])(€|EUR|eur|\$|USD|CHF)(?![\w€$]|-\w|/[A-Z]{{3}})(?:/({longest_first(PER)})(?!\w))?",
            lambda m: (
                phrase(MONEY[m[1]], "p", "l" if governor(before(m)) == "v" else "g") + (f" {PER[m[2]]}" if m[2] else "")
            ),
        )
        yield (
            rf"(?<=[a-z\d])\s?/\s?({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if (m[1] in {"min", "dan", "teden", "km"} and re.search(r"\d$", before(m)))
                or re.search(r"(?:ev(?:er|r)\w*|cena|cene|dolar\w*|cent\w*|krat|\bur[aie]?|\dx)$", before(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        yield (
            START + r"(\d\d?)/(\d\d?)\s?(?:nad|nadstr?)\.",
            lambda m: f"{self._nth(m[1], 'nsn')} od {cardinal(int(m[2]), 'n', 'g')} nadstropij",
        )
        yield (
            START + r"1/(2|4|8|16)[ -]?(final\w*)",
            lambda m: {"2": "pol", "4": "četrt", "8": "osmina ", "16": "šestnajstina "}[m[1]] + m[2],
        )
        yield (
            START + rf"(?:(\d+)(?: |-(?=1/2)))?([1-9])/([2-9]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} od {cardinal(int(m[2]), 'm', 'g')}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} na {self._say(m[2])}"
                if re.search(r"(?i)(?:tlak|pritisk)\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield START + rf"(\d+)(?::| : )({N})" + END, lambda m: f"{self._say(m[1])} proti {self._number(m[2])}"
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} proti {self._say(m[2])}"
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)))
                and SCORE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and not noun(after(m))
                else None
            ),
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[A-Za-z] )(\d{3})-(\d{3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}" if re.search(r"(?:Boeing|Airbus|MD|ATR) $", before(m)) else None
            ),
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield (
            START + r"\d+(?:/\d+)+" + END,
            lambda m: (" lomljeno " if m[0].count("/") == 1 and not re.search(rf"/{YEAR}$", m[0]) else ", ").join(
                map(self._number, m[0].split("/"))
            ),
        )

    def _sums(self) -> Iterable[Step]:
        yield START + r"([1-5]) ?\*(?![\w*])", lambda m: self._measured(m[1], "zvezdica", "n")
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield (
            r"(?<=[a-zA-Z²³%])\s?\+\s?(?=\d)",
            lambda m: " plus " if re.search(r"\d\s?[a-zA-Z²³%]{1,3}$", before(m)) else None,
        )
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "približno "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈])(?<![a-z]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "3 x 10 ponovitev", "2-3x na teden".
        yield (
            START + r"(\d\d?) ?[xX×] ?(?=\d+ ([a-zčšž]{4,}))",
            lambda m: (
                f"{cardinal(int(m[1])).replace('ena', 'en')}krat "
                if noun(f" {m[2]}") and not re.match(rf"{m[1]}\s", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+)\s?[-–]\s?(\d+)(?: ?[xX×](?!\s?\d)|-?krat)(?!\w)",
            lambda m: f"{'en' if m[1] == '1' else self._say(m[1])} do {cardinal(int(m[2])).replace(' ', '')}krat",
        )
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}))?(?:\s[xX×*]\s?|[xX×*])(?=\d)",
            lambda m: f" {phrase(UNITS[m[1]], 'p', 'g')} krat " if m[1] else " krat ",
        )
        yield (
            START + r"(\d+) ?[xX×](?=\s[a-zčšž(]|[^\w\s]|\s?$|\s\d+[xX])",
            lambda m: "enkrat" if m[1] == "1" else f"{cardinal(int(m[1])).replace(' ', '')}krat",
        )
        yield START + r"(\d+,\d+) ?[xX×](?=\s[a-zčšž])", lambda m: f"{self._number(m[1])} krat"
        yield r"(?<=[^\W\d_] )[x×] ?(?=\d)", lambda _: "krat "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "več kot "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "manj kot "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield r"[≥≤]\s?(?=\d)", lambda m: "najmanj " if m[0][0] == "≥" else "največ "

    def _ordinals(self) -> Iterable[Step]:
        """A number with a stop is an ordinal, unless the stop ends the sentence or the line begins with it."""
        yield (
            START + r"(\d{1,2})\.?\s?([a-hA-H])(?![\w.'’-])"
            r"(?=(?:\s(?:in|ter|ali)\s\d\.?\s?[a-h])?(\srazred\w*|\soddelk\w*)?)",
            lambda m: (
                f"{self._nth(m[1], self._class_tag(m))} {m[2]}"
                if (m[3] or "." in m[0]) and int(m[1]) < 10 and (m[3] or not OPENING.search(before(m)))
                else None
            ),
        )
        yield (
            START + rf"(\d{{1,3}})\.\s?({DASH}|{JOIN}\s|\sin\s)(\d{{1,3}})\.\s?(?!stol?\.)(?=({LOW}{{2,}}))",
            self._dotted_range,
        )
        yield (
            START + r"(\d\d?)\.(?=\s?t\.\s?m\.)",
            lambda m: f"{self._nth(m[1], 'msg')} " if after(m)[:1] != " " else self._nth(m[1], "msg"),
        )
        yield (
            START + rf"(?:(\d{{1,2}})\.(\s?[-–]\s?|\s{JOIN}\s))?(\d{{1,2}})\.\s?st(?:ol)?\.(?=(\s*$|\s[A-ZČŠŽ])?)",
            lambda m: (
                (tag := "ns" + ("l" if governor(before(m)) == "v" else "g"))
                and (f"{self._nth(m[1], tag)} {'do' if m[2].strip() in '-–' else m[2].strip()} " if m[1] else "")
                + f"{self._nth(m[3], tag)} {NOUNS['stoletje'][1]['s'][tag[2]]}"
                + ("." if m[4] is not None else "")
            ),
        )
        yield (
            START + rf"(\d{{1,3}})\.\s?(?:({longest_first(DATA['parts'])})\.|(min)(?!\w)\.?)(?=(\s*$|\n|\s{UP}{LOW})?)",
            self._law,
        )
        yield START + r"(\d\d?)\.\s?(?=[a-zčšž]{2})", self._listed
        yield (
            START + rf"(\d{{1,4}})\.(?=,?\s?(?:{JOIN}\s|,\s)?(?:\d{{1,3}}\.)?\s?(?:{LOW}|{UP}{LOW}{{2}}|{UP}{{3}}))",
            self._dotted,
        )
        # "iz 16 stoletja", "na 16 mestu" with no stop.
        yield (
            START + r"([5-9]|[1-9]\d)(?=\s(?:(stoletj(?:[aeu]|em))|((?:mest|razred|nadstropj|krog)(?:u|om|em)))(?!\w))",
            lambda m: self._nth(
                m[1], self._tag(int(m[1]), TAGS[m[2] or m[3]], before(m) if governor(before(m)) else "v ")
            ),
        )
        yield (
            START + r"([5-9]|1\d|2[0-4])(?=\sur(i|e)(?!\w))",
            lambda m: (
                self._nth(m[1], "fsl" if m[2] == "i" else "fsg")
                if governor(before(m)) in ({"ob", "po"} if m[2] == "i" else {"do", "od"})
                else None
            ),
        )
        # "od 22. do 26.," and "bil je 30. in 34.".
        yield (
            START + r"(\d{1,3})\.(?=\s?[,;)]|\s*$)",
            lambda m: self._nth(m[1], self._bare_tag(before(m))) if re.search(rf"\d\.\s{JOIN}\s$", before(m)) else None,
        )
        yield (
            START + rf"(\d{{1,3}})\.\s?(?=({UP}{{2,5}}|{UP}{LOW}+)(?!\w))",
            self._dotted_name,
        )
        roman_ = r"[IVX]+"
        yield rf"(?<![\w.'’-])({roman_})\.(?:({DASH}|\s{JOIN}\s)({roman_})\.)?\s(?=({LOW}{{3,}}))", self._roman_noun
        yield rf"(?<![\w.'’&-])({roman_})(\.)?(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers."""
        yield (
            rf"(?<!\w)(?<!n\. )(?<!n\.)(?:({longest_first(NUMBERED)})\.?\s?)?([Šš])t\.(\s?(?=\d|:))?",
            lambda m: like(m[0], self._number_word(m)) + (" " if m[3] is not None and after(m)[:1] != ":" else ""),
        )
        yield (
            r"(?<!\w)(čl|odst|str|pogl|gl|sl|tab)\.\s?(?=\d)",
            lambda m: (
                {
                    "čl": "člen",
                    "odst": "odstavek",
                    "str": "strani" if re.match(r"\d+\s?[-–]", after(m)) else "stran",
                    "pogl": "poglavje",
                    "gl": "glej",
                    "sl": "slika",
                    "tab": "tabela",
                }[m[1]]
                + " "
            ),
        )
        yield r"(?<=\()([IVX]+)(?=, \d+\))", lambda m: self._say(from_roman(m[1]))
        yield r"(?<=[a-z]{3})\d(?=[a-z]-[a-zčšž])", lambda m: f" {self._say(m[0])} "
        yield r"(?<![\w&])(?:#|№|N[º°]\.?)\s?(?=\d)", lambda _: "številka "
        yield (
            r"(?<![\w.])([IVX]+)\.(\d+(?:\.\d+)*)(?!\w|[.,]\d)",
            lambda m: f"{self._say(from_roman(m[1]))} pika {self._points(m[2])}",
        )
        yield (
            START + r"(\d{3})L(?!\w)",
            lambda m: f"{self._say(m[1])} L" if re.search(r"(?i)(?:jekl|inox|aisi)\w* $", before(m)) else None,
        )
        yield START + r"([345])[gG](?!\w)(?!\s(?:soli|sladkor|masl|mok|kvas))", lambda m: f"{self._say(m[1])} g"
        yield (
            r"(?<!\w)((?i:covid)\w{0,3})\s?[-–]\s?19(?!\d)",
            lambda m: f"{m[1]} devetnajst",
        )
        yield START + r"(\d{0,2}\d0)['’]?s(?!\w)", lambda m: f"{ordinal(int(m[1]))}a"
        yield (
            START + r"([48])[Kk](?=\s(?:TV|video|zaslon|ločljiv|televizor|monitor|resol))",
            lambda m: f"{self._say(m[1])} k",
        )
        yield (
            START + r"([48])[Kk](?=\s?[,.;)|]|\s*$)",
            lambda m: f"{self._say(m[1])} k" if SCREEN.search(before(m)) else None,
        )
        yield START + r"([23])[Dd](?!\w)", lambda m: f"{self._say(m[1])} d"
        yield START + r"(\d)v(\d)(?!\w)", lambda m: f"{self._say(m[1])} v {'eno' if m[2] == '1' else self._say(m[2])}"
        yield (
            START + r"(\d{1,3}) ?C(?!\w)" + STOP_SIGN,
            lambda m: (
                self._measured(m[1], "stopinja Celzija", self._unit_case(before(m), "stopinja"))
                if len(m[1]) > 1
                else None
            ),
        )
        yield r"(?<=stopinj )C(?!\w)", lambda _: "Celzija"
        yield (
            r"(?<![\w.,])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-Z]{1,4}|[a-zčšž])?(?!\w|-[a-zčšž])(?!,\d)",
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d{1,2})(?!\w|[.,]\d)",
            lambda m: (
                self._points(m[1])
                if VERSION.search(before(m))
                or re.match(rf"\.\s{UP}", after(m))
                or (re.search(rf"(?:^|\n|{UP}{{4,}} )$", before(m)) and re.match(rf"\s{UP}", after(m)))
                else None
            ),
        )

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|''|in(?=\s?(?:x|\))))",
            lambda m: (
                self._measured(m[1], "palec", self._unit_case(before(m), "palec"))
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0] or "in" in m[0])
                and not re.search(r"(?:^|[\s(])(?:[\"”“„]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT]B)",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?({DASH}|\sdo\s)({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zA-Z][/:])|(?<=(?<!\w)[-−–+])|(?<=\d[xX×]))({N})(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?!\d+\.\s?\d+\.|\d+\.\s)(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "plus " if m[1] == "+" else "minus ",
        )
        yield rf"(?<=\s)[-−–](?=\d+(?:[.,]\d+)?\s?{UNIT})", lambda m: "minus " if governor(before(m)) else None
        yield rf"(?<=\d)\.(?={UP}{LOW})", lambda _: ". "
        yield rf"(?<![\w.,])({N})\s?({BIGS})", self._big
        yield START + r"(\d{1,3})\s?([a-zA-Z])(?![\w'’])(?!\s?[.]\w)", self._house
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=\d[xX×*])|(?<=[a-zčšž][.,]))({N})(?!\d)", self._plain
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " pika "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        yield r"(?<=\d)\((?=\d)", lambda _: " ("
        yield r"(?<=\s)%(?!\w)", lambda _: "odstotkov"
        yield (
            r"(?<=[a-zčšž] )(km/h|m2|m²|kWh|kg|km|cm|mm)(?![\w/])",
            lambda m: (
                phrase(UNITS[m[1]], "p" if near_ == "koliko" else "s", "g" if near_ == "koliko" else "a")
                if (near_ := (re.search(r"(?i)(?<!\w)(koliko|na|za) $", before(m)) or [None, ""])[1])
                else phrase(UNITS[m[1]], "p", "l")
                if governor(before(m)) == "v"
                else None
            ),
        )

    def _words(self) -> Iterable[Step]:
        yield r"(?<!\w)([Ss])v\.\s?(?=([^\W\d_]+))", lambda m: like(m[1], self._saint(m[2]))
        yield (
            r"(?<!\w)(Sp|Zg)\.\s?(?=([^\W\d_]+))",
            lambda m: (
                {"Sp": "Spodnj", "Zg": "Zgornj"}[m[1]]
                + (m[2][-1] if m[2][-1] in "aeio" else "em" if m[2][-1] == "u" else "i")
                + " "
            ),
        )
        yield (
            r"(?<![\w.])(?<!\d )([Mm]in|[Mm]a(?:ks|x))\.\s?(?=\d)",
            lambda m: like(m[1], "najmanj " if m[1][1] == "i" else "največ "),
        )
        yield rf"(?<![\w.])({longest_first(SHORT)})\.\s?(?={LOW}{{3}})", self._short_adjective
        yield r"(?<![\w.])max(?=\s\d)", lambda _: "največ"
        yield r"(?<!\w)([Tt])\.\s?i\.(?=\s?[„“\"»]?([^\W\d_]+))", self._called
        yield (
            rf"(?<![\w.])({longest_first(TITLES)})\s?(?=((?:(?:{longest_first(TITLES)})\s?)*)((?:{UP}\.\s?)?{UP}\w+(?:\s{UP}\w+)?))",
            lambda m: (
                None
                if m[1] == "G." and not re.search(r"(?:^|\n|[a-zčšž][.!?] |Spoštovani )\W*$", before(m))
                else self._title(TITLES[m[1]], m[1], m[3], before(m))
            ),
        )
        yield (
            rf"(?<![\w.])([Gg])a\.\s?(?=(?:(?:{longest_first(TITLES)})\s?)*({UP}\w+))",
            lambda m: (
                like(m[1], "gospo" if m[2].endswith("o") else "gospe" if m[2].endswith(("e", "i")) else "gospa") + " "
            ),
        )
        yield (
            rf"(?<={LOW}{{2}}[aeio] )(c|ul)\.(?=\s?(?:\d|[,.)]|$))",
            lambda m: ("cest" if m[1] == "c" else "ulic") + before(m)[-2],
        )
        yield r"(?<!\w)([Gg])\.\s(?=župan|predsedni|minist|direktor|ravnatel|poslan)", lambda m: like(m[1], "gospod ")
        yield r"(?<=\()r\.\s?(?=\d{4})", lambda _: "rojen "
        yield (
            rf"(?<!\w)(v|iz|do|od|za|na|pri) ({longest_first(PLACES)})(?![\w-])",
            lambda m: f"{m[1]} {PLACES[m[2]][{'v': 2, 'pri': 2, 'za': 3, 'na': 3}.get(m[1], 1)]}",
        )
        yield (
            rf"(?<!\w)((?:[Vv]|[Nn]a|[Pp]ri|[Ii]z|z|[Oo]d|do|[Zz]a) )?([OS])Š(?=\s{UP}|\s{LOW}|[,.]|$)",
            lambda m: (
                (m[1] or "")
                + like(
                    "o" if m[1] or before(m).strip() else "O",
                    adjective(
                        "osnovn" if m[2] == "O" else "srednj", tag := "fs" + self._school_case(m[1] or before(m)[-20:])
                    )
                    + " "
                    + NOUNS["šola"][1]["s"][tag[2]],
                )
            ),
        )
        yield rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w)", self._word

    # ---- numbers in words ----

    @staticmethod
    def _english_amount(written: str, unit: str | None) -> str:
        """A number in an English text, with its unit: "7 km from the airport"."""
        said = english(int(written.replace(",", "")))
        return f"{said} {ENGLISH_UNITS[unit]}{'' if said == 'one' else 's'}" if unit else said

    @staticmethod
    def _say(digits: str | int) -> str:
        return cardinal(int(digits))

    @staticmethod
    def _nth(digits: str | int, tag: str) -> str:
        return adjective(ordinal(int(digits)), tag)

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        out: list[str] = []
        for part in re.findall(r"\d+", written):
            if len(part) < 5:
                out.append(part)
                continue
            groups = [part[at : at + 3] for at in range(0, len(part), 3)]
            if len(groups[-1]) == 1:
                groups[-2:] = [groups[-2] + groups[-1]]
            out += groups
        return ", ".join(map(self._spell, out)) + (" X" if written.endswith("X") else "")

    def _decimal(self, whole: int, decimals: str) -> str:
        """The whole part goes with "cela": "ena cela pet", "dve celi pet", "pet celih pet"."""
        zeros = len(decimals) - len(decimals.lstrip("0"))
        parts = self._spell(decimals) if len(decimals) > 3 else " ".join(["nič"] * zeros + [self._say(decimals)])
        kind = class_of(whole) if whole else "g"
        return f"{cardinal(whole, 'f')} {adjective('cel', 'fpg' if kind == 'g' else f'f{kind}n')} {parts}"

    def _number(self, written: str, gender: str = "", case: str = "n") -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        whole, decimals = parse(written)
        return self._decimal(whole, decimals) if decimals.strip("0") else cardinal(whole, gender, case)

    def _points(self, version: str) -> str:
        return " pika ".join(self._say(part) for part in version.split("."))

    def _measured(self, written: str, name: str, case: str) -> str:
        """A number and its unit in a case: "s petimi evri", "sedem celih pet evra"."""
        whole, decimals = parse(written)
        if decimals.strip("0"):
            return f"{self._decimal(whole, decimals)} {phrase(name, 's', 'g')}"
        gender = NOUNS[next(word for word in name.split() if word in NOUNS)][0]
        kind = class_of(whole) if whole else "g"
        form = ("p", "g" if case in "na" else case) if kind == "g" else (kind, case)
        return f"{cardinal(whole, gender, case)} {phrase(name, *form)}"

    @staticmethod
    def _unit_case(text: str, name: str) -> str:
        """The case of a number whose unit is a sign or a short form, by the preposition alone."""
        ahead = governor(text)
        if not ahead:
            return "n" if OPENING.search(text) else "a"
        if ahead == "na" and name == "meter" and (text[-1] in "-−–" or HIGH.search(text)):
            return "l"
        if name in TIME_UNITS and ahead in {"v", "po"}:
            if ahead == "po" and re.search(r"(?:krat|\dx|tedensko|dnevno|dan|teden) po $", text):
                return "a"
            return "l"
        if ahead in {"med", "pred"}:
            return "i"
        return PREPOSITIONS[ahead][0] if ahead not in {"ob", "po", "nad", "pod"} else "a"

    def _scaled(self, written: str, big: str, case: str) -> tuple[str, str]:
        """A number with its thousands or millions, and the case of the unit after it: "50k", "2,5 mio"."""
        name = BIG[big]
        whole, decimals = parse(written)
        if name == "tisoč":
            if len(decimals) < 4:
                return cardinal(whole * 1000 + int(decimals.ljust(3, "0") or 0), "m", case), case
            return f"{self._decimal(whole, decimals)} tisoč", "g"
        if big in TAGS and not decimals.strip("0"):
            gender, own = pick(TAGS[big], class_of(whole), case)
            return f"{cardinal(whole, gender, own)} {big}", "g"
        return self._measured(written, name, case), "g"

    # ---- dates and times ----

    @staticmethod
    def _month(number: int, case: str) -> str:
        return NOUNS[FULL_MONTHS[number - 1]][1]["s"][case]

    @staticmethod
    def _month_number(name: str) -> int:
        return MONTHS[name.lower().rstrip(". ")]

    @staticmethod
    def _day(name: str, ahead: str) -> str:
        case = 1 if ahead in {"od", "do"} else 2 if ahead in {"med", "pred", "s", "z"} else 0
        said = DAYS.get(name.lower().rstrip(".")) or WHOLE_DAYS.get(name.lower())
        if said and ahead in {"v", "na", "za"}:
            return like(name, said[2] if said[0].endswith("a") else said[0])
        return like(name, said[case]) if said else name

    def _days(self, m: re.Match[str]) -> str:
        ahead = governor(before(m))
        if ahead in {"od", "med"}:
            return f"{self._day(m[1], ahead)} {'do' if ahead == 'od' else 'in'} {self._day(m[2], ahead)}"
        return f"{like(m[1], 'od')} {self._day(m[1].lower(), 'od')} do {self._day(m[2], 'do')}"

    @staticmethod
    def _date_case(text: str) -> str:
        ahead = governor(text) if text.endswith((" ", "\n")) else ""
        return "i" if ahead in {"s", "z", "pred", "med"} else "l" if ahead == "po" else "g"

    def _date(self, day: str, month: str, year: str | None = None, case: str = "g") -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        return f"{self._nth(day, 'ms' + case)} {self._month(int(month), case)}" + (
            f" {self._say(year)}" if year else ""
        )

    def _short_date(self, m: re.Match[str]) -> Said:
        ahead = before(m)
        if (
            not is_date(m[1], m[2])
            or ahead.lower().endswith("ob ")
            or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK})", after(m))
        ):
            return None
        listed = re.search(r"\d\.\s(?:in|do)\s$|\d\.,\s$", ahead)
        spaced = re.search(r"\.\s", m[0])
        listed = listed or re.match(r"\sob\s\d", after(m))
        if not (m[3] or (m[2][0] == "0" and ON_DAY.search(ahead)) or listed or (spaced and ahead.endswith("("))):
            return None
        if VERSION.search(ahead) and not ahead.lower().endswith("v "):
            return None
        if re.search(r"(?:^|\n)\s*$", ahead) and not re.match(r"\s?(?:ob|[-–:])", after(m)):
            return None
        if ahead.endswith(": ") and re.match(rf"\s{UP}", after(m)) and not ON_DAY.search(ahead):
            return None
        said = self._date(m[1], m[2], None, self._date_case(ahead))
        ends = m[3] and re.match(rf"\s*(?:$|\n|\s{UP})", after(m)) and not ahead.endswith("(")
        return said and (f"{said}." if ends else said)

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, joint, last, last_month, last_year = m.groups()
        ahead = governor(before(m))
        case = "i" if ahead in {"med", "pred", "s", "z"} else "l" if ahead == "po" else "g"
        first = (
            self._date(day, month, year, case) if month else self._nth(day, f"ms{case}") if is_date(day, "1") else None
        )
        end = self._date(last, last_month, last_year, case)
        if not first or not end:
            return None
        if joint.strip() == "in":
            return f"{first} in {end}"
        start = "" if ahead in {"od", "med"} else "od "
        return f"{start}{first} {'in' if ahead == 'med' else 'do'} {end}"

    def _verses(self, number: str, book: str, chapter: str, verses: str) -> str:
        """Verses of the Bible: "Mt 5,3-7"."""
        rows = [" do ".join(map(self._say, re.findall(r"\d+", row))) for row in re.split(r"\s?[,.]\s?", verses)]
        first = f"{self._nth(number[0], 'nsn')} " if number else ""
        return f"{first}{BOOKS[book]} {self._say(chapter)}, " + " in ".join(rows)

    @staticmethod
    def _hour(hour: str) -> str:
        """The hour after "ob", "od" and "do": "enih", "devetih"."""
        return "enih" if int(hour) == 1 else "nič" if not int(hour) else cardinal(int(hour), "m", "l")

    def _minutes(self, minutes: str | None) -> str:
        if not minutes or not minutes.strip("0"):
            return ""
        return f" in {self._measured(minutes, 'minuta', 'a')}" if int(minutes) < 10 else f" {self._say(minutes)}"

    def _clock(self, hour: str, minutes: str | None, text: str) -> str:
        """An hour of the day as its preposition asks: "ob devetih trideset", "pred osmo uro", "deveta ura"."""
        ahead = "do" if text.endswith(" do ") else governor(text)
        rest = self._minutes(minutes)
        if ahead == "ob" and not rest and int(hour) in {0, 24}:
            return "polnoči"
        if ahead in {"ob", "od", "do", "okol", "okoli", "okrog", "po", "iz", "že"}:
            return self._hour(hour) + rest
        if ahead in PREPOSITIONS and ahead != "v":
            return f"{self._nth(hour, 'fsa')}{rest or ' uro'}"
        return f"{self._say(hour)}{rest}" if rest else f"{self._nth(hour, 'fsn')} ura"

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, word, dash, joint, last, last_sign, last_minutes, last_word = m.groups()
        ahead = governor(before(m))
        marked = bool(word or last_word) and not re.search(r"ur$|ur\.$", m[0])
        colon = ":" in {sign, last_sign}
        if not (minutes and last_minutes) and not (colon and (minutes or last_minutes)) and not marked:
            return None
        # "3-5 h" lasts, "8-16h" is said of a shop.
        if (
            marked
            and not minutes
            and not last_minutes
            and int(last) - int(first) < 3
            and ahead not in {"od", "med", "ob"}
        ):
            return None
        if marked and not minutes and not last_minutes and joint == "in" and ahead not in {"ob", "med"}:
            return None
        if colon and (SCORE.search(before(m)) and int(first) < 5):
            return None
        later = int(first) < int(last) or (int(first) == int(last) > 6 and (minutes or "") < (last_minutes or ""))
        timetable = {minutes, last_minutes} <= QUARTERS and later and not noun(after(m))
        round_ = (minutes or "x")[-1] in "05" and (last_minutes or "x")[-1] in "05" and TIME_BEFORE.search(before(m))
        if not marked and not colon and not timetable and not round_ and ahead not in {"od", "med", "ob"}:
            return None
        if ahead == "med":
            end = self._minutes(last_minutes) or " uro"
            return f"{self._nth(first, 'fsa')}{self._minutes(minutes)} in {self._nth(last, 'fsa')}{end}"
        start = "" if ahead in {"od", "ob"} or joint in {"in", "ali"} else "od "
        end = self._hour(last) + self._minutes(last_minutes)
        said = f"{self._hour(first)}{self._minutes(minutes)} {joint or 'do'} {end}"
        return (start if dash or ahead != "do" else "") + said

    @staticmethod
    def _lasts(m: re.Match[str]) -> bool:
        """Whether an hour stands in a list of walking times: "0:50, 1:00, 0:40"."""
        around = before(m) + after(m)
        return not governor(before(m)) and len(re.findall(r"(?<![\d:])0:\d\d(?![\d:])", around)) > 1

    @staticmethod
    def _is_score(m: re.Match[str]) -> bool:
        if re.search(r"\d:\d\d? ?\($", before(m)):
            return True
        return bool(SCORE.search(before(m))) and not TIME_BEFORE.search(before(m))

    # ---- what the steps say ----

    @staticmethod
    def _case_ending(m: re.Match[str]) -> str | None:
        """For example "5-ih", "2-eh", "3-mi", "4-je"."""
        number, ending = int(m[1]), m[2]
        if ending == "je":
            return cardinal(number, "m") if class_of(number) == "p" else None
        if ending == "ma" and number % 10 in {7, 8}:
            return f"{ordinal(number)}a"
        case = {"ih": "l", "eh": "l", "imi": "i", "emi": "i", "ma": "i", "im": "d"}[ending]
        return f"{ordinal(number)}ih" if case == "l" and number % 100 == 1 else cardinal(number, "m", case)

    def _compound(self, m: re.Match[str]) -> str | None:
        word = m[3]
        if word in STOP:
            return None
        if m[2]:
            return f"{self._decimal(int(m[1]), m[2])} {word}"
        if word in TAGS and not word.startswith("letni"):
            return f"{cardinal(int(m[1]), *pick(TAGS[word], class_of(int(m[1])), ''))} {word}"
        return stem(m[1]) + word if len(m[1]) < 4 or m[1].endswith("00") else None

    @staticmethod
    def _is_joined(number: int, word: str | None) -> bool:
        """Whether "40 mesečno garancijo" is one word: "3 mesečne obroke" is a count."""
        tags, kind = noun(word or ""), class_of(number)
        return bool(tags) and not any(tag[1] == kind or (kind == "g" and tag[1] == "p") for tag in tags)

    @staticmethod
    def _percent_adjective(m: re.Match[str]) -> str:
        return f"{stem(m[1])}odstot{m[2]}"

    @staticmethod
    def _is_sign_first(m: re.Match[str]) -> bool:
        # "20 € 30 €": the sign belongs to the number before it.
        return not re.search(r"\d\s?$", before(m))

    def _amount(
        self, m: re.Match[str], first: str, last: str | None, big: str | None, sign: str, per: str | None
    ) -> str:
        name, tail = MONEY[sign], f" {PER[per]}" if per else ""
        minus = "minus " if m[1] else ""
        case = self._unit_case(before(m), "evro")
        gender = NOUNS[name.split()[-1]][0]
        start = f"{self._number(first, gender, case)} do " if last else ""
        written = last or first
        if big:
            said, own = self._scaled(written, big, case)
            thousands = own != "g" or BIG[big] == "tisoč"
            return f"{minus}{start}{said} {phrase(name, 'p', case if thousands and case not in 'na' else 'g')}{tail}"
        whole, decimals = parse(written)
        cents = name.split()[-1] in {"evro", "dolar", "funt"}
        if decimals.strip("0") and len(decimals) < 3 and cents and not start:
            small = "cent" if name != "funt" else "peni"
            part = self._measured(decimals.ljust(2, "0"), "cent", case) if small == "cent" else self._say(decimals)
            return f"{minus}{f'{self._measured(str(whole), name, case)} in ' if whole else ''}{part}{tail}"
        return f"{minus}{start}{self._measured(written, name, case)}{tail}"

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        if "/" in m[0] and (
            first >= last or re.search(r"(?i)(?:št\.?|številk\w|ulic\w|cest\w|ul\.) $|\d ?$", before(m))
        ):
            return None
        if RATED.search(before(m)) and last in {5, 10} and not unit:
            return None
        tail = f" {phrase(UNITS[unit], 's', 'g')}" if unit else ""
        if whole and first * 2 == last:
            return f"{self._say(whole)} in pol{tail}"
        follows = bool(unit or noun(after(m)))
        if not whole and first == 1 and last in {2, 4} and follows:
            return ("pol" if last == 2 else "četrt") + tail
        if (first, last) == (3, 4):
            said = "tri četrt" if follows or whole else "tri četrtine"
        else:
            name = PARTS.get(last) or f"{ordinal(last)}ina"
            said = name if first == 1 else f"{cardinal(first, 'f')} "
            if first > 1:
                base = name.removesuffix("a")
                said += base + ({"d": "i", "p": "e"}.get(class_of(first)) or "")
        return f"{self._say(whole)} in {said}{tail}" if whole else said + tail

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "A4", "KR1800", "O2", "Il-96-300"."""
        name, _, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" pika {self._number(decimals)}"
        return f"{name} {number}" + (f" {letter}" if letter else "")

    def _house(self, m: re.Match[str]) -> str | None:
        """The letter after a house number or a class: "Krka 40a"."""
        if m[2].lower() in {"v", "z", "s", "k", "h", "o"} and " " in m[0]:
            return None
        return f"{self._say(m[1])} {m[2]}"

    # ---- ordinals ----

    @staticmethod
    def _bare_tag(text: str) -> str:
        """An ordinal with no noun: a day of the month after "od", "do" and "med", else a place in a race."""
        if re.search(rf"(?i)(?<!\w){FULL_DAY},?\s$", text):
            return "msg"
        ahead = governor(re.sub(r"\d+\.\s(?:in|ali|do)\s$", "", text)) or governor(text)
        return "ms" + {
            "od": "g",
            "do": "g",
            "dne": "g",
            "med": "i",
            "s": "i",
            "z": "i",
            "v": "l",
            "na": "l",
            "po": "l",
        }.get(ahead, "g" if PREPOSITIONS.get(ahead) == "g" else "n")

    @staticmethod
    def _class_tag(m: re.Match[str]) -> str:
        if m[3]:
            tags = noun(m[3])
            for case in PREPOSITIONS.get(governor(before(m)), ""):
                if f"ms{case}" in tags:
                    return f"ms{case}"
            return next((tag for tag in tags if tag[1] == "s"), "msn")
        of = re.search(
            r"(?i)(?<!\w)(?:sestan\w+|učen\w+|razredni\w+|starš\w+|izlet\w*|urnik\w*) (?:\d\.\s?[a-h] in )?$",
            before(m),
        )
        if of:
            return "msg"
        return "ms" + {"iz": "g", "od": "g", "do": "g", "v": "l", "z": "i", "s": "i", "pri": "l"}.get(
            governor(before(m)), "n"
        )

    def _tag(self, number: int, tags: list[str], text: str) -> str:
        """The gender, number and case of an ordinal by the noun after it and the preposition before it."""
        cases = PREPOSITIONS.get(governor(text), "")
        # "90. leta" are the nineties, "12. leta" is the twelfth year.
        order = "psd" if number % 10 == 0 and tags is TAGS["leta"] and not cases.startswith("g") else "spd"
        for kind in order:
            fitting = [tag for tag in tags if tag[1] == kind]
            for case in cases:
                if tag := next((tag for tag in fitting if tag[2] == case), ""):
                    return tag
            if fitting:
                return fitting[0]
        return "msn"

    def _dotted(self, m: re.Match[str]) -> str | None:
        text, follows = before(m), after(m)
        number = int(m[1])
        tags = noun(follows if follows[:1].isspace() or follows[:1] == "," else f" {follows}")
        if number > 999 and not re.match(r"\s?let", follows):
            return None
        if big := re.match(rf"\s?({UP}\w+)", follows):
            own = TAGS.get(big[1].lower())
            if big[1].lower() in MONTH_FORMS:
                if (
                    number > 31
                    or governor(text) == "ob"
                    or re.match(rf"\s?Maja {UP}", follows)
                    or big[1][-1] not in "aA"
                ):
                    return None
            elif (
                not own
                or (not big[1].isupper() and any(tag[2] in "na" for tag in own))
                or (OPENING.search(text) and not re.fullmatch(EVENT, big[1].lower()))
            ):
                return None
        elif tags and all(tag[1:] in {"pg", "dg"} for tag in tags) and class_of(number) == "g":
            return self._agreed(m[1], follows, text) + ("" if follows[:1] in " ,\n" else " ")
        space = "" if follows[:1] in " ,\n" else " "
        if OPENING.search(text):
            word = re.match(r"\s*([^\W\d_]+)", follows)
            if (not word or word[1].lower() not in TAGS) and not re.match(rf"\s?{JOIN}\s\d", follows):
                return None
        if not tags:
            return self._nth(number, self._bare_tag(text)) + space
        return self._nth(number, self._tag(number, tags, text)) + space

    @staticmethod
    def _listed(m: re.Match[str]) -> str | None:
        """A list in a line: "1. dvigniti paket, 2. nesti jakno" is said "prvič ..., drugič ..."."""
        line = m.string[max(0, m.start() - 300) : m.end() + 90]
        at = min(300, m.start())
        line = line[line.rfind("\n", 0, at) + 1 :].partition("\n")[0]
        found = re.findall(r"(?:^|[,;:(–-]|\.\s|\sin)\s*(\d\d?)\.\s?([a-zčšž]{2,})", line)
        numbers, words = [int(number) for number, _ in found], [word for _, word in found]
        if len(found) < 2 or numbers != list(range(1, len(found) + 1)) or int(m[1]) not in numbers:
            return None
        if any(word in STOP or word in MONTH_FORMS for word in words):
            return None
        verbs = all(re.search(r"(?:[aeis]t|č)i$", word) for word in words)
        if not verbs and (all(word in TAGS for word in words) or any(ADJECTIVE.fullmatch(word) for word in words)):
            return None
        return like("X" if OPENING.search(before(m)) else "x", f"{ordinal(int(m[1]))}ič ")

    def _law(self, m: re.Match[str]) -> str:
        """For example "V 2. odst. 5. čl.": a part of another part stands in the genitive."""
        name = DATA["parts"].get(m[2], "minuta")
        object_ = re.search(rf"{LOW}{{3}}(?:mo|jo|uje) $", before(m))
        alone = OPENING.search(before(m)) or before(m).endswith(", ")
        cases = PREPOSITIONS.get(governor(before(m)), "n" if alone else "a" if object_ else "g")
        case = "l" if "l" in cases else cases[0]
        gender, declined = NOUNS[name]
        return f"{self._nth(m[1], f'{gender}s{case}')} {declined['s'][case]}" + (
            "." if m[4] is not None and m[0][-1] == "." else ""
        )

    def _dotted_range(self, m: re.Match[str]) -> str | None:
        """For example "5.-9. razred", "med 20. in 21. uro"."""
        tags = noun(f" {m[4]}{after(m)[len(m[4]) :]}")
        if not tags:
            return None
        ahead = governor(before(m))
        tag = self._tag(int(m[3]), tags, before(m))
        joint = m[2].strip()
        dashed = joint in "-–—−"
        if dashed and tag[1:] == "sg" and ahead not in {"od", "med"}:
            return f"od {self._nth(m[1], tag)} do {self._nth(m[3], tag)} "
        return (
            f"{self._nth(m[1], tag)} {('in' if ahead == 'med' else 'do') if dashed else joint} {self._nth(m[3], tag)} "
        )

    def _dotted_name(self, m: re.Match[str]) -> str | None:
        """For example "2. SNL" and "že 211. Mozartove dneve", but no end of a sentence."""
        text = before(m)
        if m[2].lower() in STOP or m[2].lower() in {*ONES, *TEENS, "dve", "trije", "štirje"}:
            return None
        if re.search(r"\d\.\s?$", text):
            return None
        event = re.match(rf"(?i)((?:[^\W\d_]+(?:i|a|e|o|in|ov|ev|ega)\s){{0,3}})({EVENT})(?!\w)", after(m))
        if event and (OPENING.search(text) or re.search(r"(?i)(?<!\w)(?:na|v|ob|za|po|na naš) $", text)):
            return self._nth(m[1], self._tag(int(m[1]), TAGS[event[2].lower()], text)) + " "
        # Places in a race: "31. Peter Prevc in 41. Bor Pavlovčič".
        person = rf"\d{{1,3}}\. ?{UP}{LOW}+ {UP}{LOW}+"
        line = f"{text[text.rfind(chr(10)) + 1 :]}|{after(m).partition(chr(10))[0]}"
        if re.match(rf"{UP}{LOW}+ {UP}{LOW}+", after(m)) and re.search(rf"(?<![\d.] )(?<!\d){person}", line):
            female = m[2][-1] == "a" and m[2] not in MEN_IN_A
            return self._nth(m[1], "fsn" if female else "msn") + " "
        word = re.search(r"([^\W\d_]+)\s$", text)
        if not word:
            return None
        ahead = governor(text)
        if m[2] == "OP" and m[0][-1] == ".":
            return self._nth(m[1], "ms" + (PREPOSITIONS[ahead][-1] if ahead else "g")) + " "
        # "na 15. Hahnweide 2009".
        if ahead == "na" and m[2].lower() not in TAGS and re.match(rf"\w+ {YEAR}(?!\d)", after(m)):
            return self._nth(m[1], "msl") + " "
        if m[2] in {"SNL", "SKL", "SLN", "SML", "DOL", "HNL", "TV"}:
            return self._nth(m[1], "fs" + (PREPOSITIONS[ahead][-1] if ahead else "g")) + " "
        if (
            ahead
            and word[1].lower() == ahead
            and ahead not in {"na", "ob", "do", "od", "po", "okoli", "okrog", "nad", "pod", "čez"}
        ) or word[1].lower() in {"že", "vsak", "vsaka", "vsako", "vsakega"}:
            return self._nth(m[1], self._tag(int(m[1]), guess(m[2].lower()), text)) + " "
        return None

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        first, joint, last, word = m.groups()
        tags = TAGS.get(word) or (
            TAGS.get(after(m)[len(word) :].split()[0].lower())
            if len(after(m).split()) > 1 and ADJECTIVE.fullmatch(word)
            else None
        )
        if not tags or roman(from_roman(first)) != first or (last and roman(from_roman(last)) != last):
            return None
        tag = self._tag(from_roman(first), tags, before(m))
        said = self._nth(from_roman(first), tag)
        if last:
            said += f" {'do' if joint.strip() in '-–—−' else joint.strip()} {self._nth(from_roman(last), tag)}"
        return said + " "

    def _roman(self, m: re.Match[str]) -> str | None:
        digits, text = m[1], before(m)
        number = from_roman(digits)
        if roman(number) != digits:
            return None
        if re.search(
            r"(?i)(?<!\w)(?:del|poglavje|faza|tip|tipa|razred|stopnja|knjiga|skupina|člen|priloga|zvezek|razreda) $",
            text,
        ):
            return self._say(number)
        name = re.search(rf"(?<!\w)({UP}{LOW}{{2,}}) $", text)
        if name and not m[2] and KING.search(text):
            case = "g" if name[1][-1] == "a" else "l" if name[1][-1] == "u" else "i" if name[1][-1] == "m" else "n"
            return self._nth(number, f"ms{case}")
        if name and name[1].endswith("iki"):
            return self._say(number)
        ends = "." if m[2] and re.match(rf"\s*$|\s+{UP}{LOW}+\s{LOW}", after(m)) else ""
        if name and m[2]:
            word = name[1]
            if word.endswith("ta") or word in {"Marija", "Viktorija", "Katarina", "Kristina"}:
                return self._nth(number, "fsn") + ends
            tag = next(
                (
                    tag
                    for ending, tag in (("te", "fsg"), ("ti", "fsl"), ("to", "fsa"), ("ije", "fsg"))
                    if word.endswith(ending)
                ),
                "",
            )
            tag = tag or (
                "msg"
                if word.endswith("a")
                else "msl"
                if word.endswith("u")
                else "msi"
                if word.endswith(("om", "em"))
                else "msn"
            )
            return self._nth(number, tag) + ends
        if len(digits) > 1 and (name or re.search(rf"{UP}\w* $", text)):
            return self._say(number) + (m[2] or "")
        return None

    # ---- amounts ----

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, joint, last, big, unit, per = m.groups()
        if first_unit and not unit:
            return None
        ahead = governor(before(m))
        joint = " in " if ahead == "med" else " do "
        tail = f" {PER[per]}" if per else ""
        if unit:
            name = UNITS[unit]
            case = self._unit_case(before(m), name)
            case = "g" if case == "n" and m[3].strip() == "do" else case
            gender = NOUNS[next(word for word in name.split() if word in NOUNS)][0]
            case = "a" if case == "n" else case
            if big:
                end = f"{self._scaled(last, big, case)[0]} {phrase(name, 'p', 'g')}"
                return f"{self._number(first, gender, case)}{joint}{end}{tail}"
            return f"{self._number(first, gender, case)}{joint}{self._measured(last, name, case)}{tail}"
        if big:
            case = self._unit_case(before(m), "")
            return f"{self._number(first, 'm', case)}{joint}{self._scaled(last, big, case)[0]}"
        follows = after(m)
        if re.fullmatch(YEAR, first) and re.fullmatch(YEAR, last):
            return f"{self._number(first)}{joint}{self._number(last)}"
        if parse(last)[0] < parse(first)[0]:
            return f"{self._number(first)} {self._number(last)}"
        if LABEL.search(before(m)):
            return f"{self._number(first)}{joint}{self._number(last)}"
        return f"{self._agreed(first, follows, before(m))}{joint}{self._agreed(last, follows, before(m))}"

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        name = UNITS[unit]
        # "21 A, Ljubljana" and "leta 2010 h koncu".
        if len(unit) == 1 and unit in "hsV" and re.fullmatch(YEAR, written):
            return None
        if unit == "KM" and re.search(
            r"(?i)\bkW|motor|moč|konj|hdi|td[ic]|letnik|golf|avto\b", before(m)[-40:] + after(m)[:20]
        ):
            name = "konjska moč"
        case = self._unit_case(before(m), name.split()[0])
        tail = f" {PER[per]}" if per else ""
        if big:
            return f"{self._scaled(written, big, case)[0]} {phrase(name, 'p', 'g')}{tail}"
        if name == "odstotek" and not tail and (said := self._percent_noun(written, before(m), after(m))):
            return said
        return self._measured(written, name, case) + tail

    def _percent_noun(self, written: str, text: str, follows: str) -> str | None:
        """For example "20% popust" is an adjective, "20% popusta" is a count."""
        word = re.match(r"\s(?:merino\s)?([^\W\d_]+)", follows)
        if not word:
            return None
        low = word[1].lower()
        if written == "100" and HOW.fullmatch(low) and low not in TAGS and low not in STOP:
            return "stoodstotno"
        tags = TAGS.get(low, [])
        forms_ = {form for name in DATA["percent"] if name in NOUNS for form in NOUNS[name][1]["s"].values()}
        if low not in forms_:
            return None
        cases = PREPOSITIONS.get(governor(text), "na")
        tag = next(
            (tag for case in cases for tag in tags if tag[1:] == f"s{case}"), next(t for t in tags if t[1] == "s")
        )
        if tag[2] == "g":
            return None
        if written.isdigit():
            return adjective(f"{stem(written)}odstotn", tag)
        return f"{self._number(written)} {adjective('odstotn', tag)}"

    def _big(self, m: re.Match[str]) -> str:
        name = BIG[m[2]]
        if name == "tisoč":
            whole, decimals = parse(m[1])
            if len(decimals) < 4:
                return self._agreed(str(whole * 1000 + int(decimals.ljust(3, "0") or 0)), after(m), before(m))
        return self._scaled(m[1], m[2], self._unit_case(before(m), "milijon"))[0] + (
            "." if m[2].endswith(".") and re.match(rf"\s*$|\s{UP}", after(m)) else ""
        )

    def _agreed(self, written: str, follows: str, text: str) -> str:
        """A number in the form of the noun after it, or in the case of its preposition alone."""
        if re.fullmatch(r"0\d+", written) or len(written) > 15:
            return self._groups(written)
        whole, decimals = parse(written)
        if decimals.strip("0"):
            return self._decimal(whole, decimals)
        ahead = governor(text)
        cases = PREPOSITIONS.get(ahead, "")
        tags = noun(follows)
        if tags:
            kind = class_of(whole) if whole else "g"
            if kind == "p" and re.search(r"(?<!\w)(?!vaš|naš)\w+[aei]š $", text):
                return cardinal(whole, "f")
            return cardinal(whole, *pick(tags, kind, cases))
        if cases[:1] in {"g", "l", "i", "d"} and ahead != "dne":
            return cardinal(whole, "m", "l" if cases == "la" else cases[0])
        return cardinal(whole)

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it: "2 uri", "s 5 evri", "leta 2012", "soba 12"."""
        text, follows = before(m), after(m)
        is_year = re.fullmatch(YEAR, m[1]) and int(m[1]) < 2100
        if LABEL.search(text) or (
            is_year and not any(tag[1:] == "pg" for tag in TAGS.get((follows.split() or [""])[0].lower(), []))
        ):
            return self._number(m[1])
        if text.lower().endswith("vsi ") and m[1] in {"3", "4"}:
            return cardinal(int(m[1]), "m")
        if re.search(r"(?:[=×*]|\d\s?\+)\s?$", text):
            return self._number(m[1])
        if (word := re.match(r"\sod\s\d", follows)) and m[1] == "1":
            return "eden"
        return self._number(m[1]) if word and not governor(text) else self._agreed(m[1], follows, text)

    # ---- words ----

    @staticmethod
    def _number_word(m: re.Match[str]) -> str:
        follows = after(m)
        kind = NUMBERED.get(m[1] or "", "")
        if not m[1] and not re.match(r"\s?[\d:]|\s?[A-Z\d]+[-/\d]", follows) and re.match(r"\s[a-zčšž]", follows):
            return "številka" if NUMBER_OF.match(follows) else "število"
        ahead = governor(before(m))
        around = f"{before(m)[-60:]} {follows[:40]}"
        calls = re.search(r"(?i)(?<!\w)(?:pokli|klič|kliče|klica|zavrt|pošlj|pošil|piši|sporoč|javi)", around)
        case = {"la": "l", "al": "a", "ia": "i", "ai": "a"}.get(cases := PREPOSITIONS.get(ahead, "n"), cases)
        if ahead == "na" and kind == "telefonsk" and not calls:
            case = "l"
        if own := re.search(rf"{LOW}{{2}}(?:n|sk|šk)([aeio]) $", before(m)):
            case = {"a": "n", "e": "g", "i": "l", "o": "a"}[own[1]]
        said = NOUNS["številka"][1]["s"][case]
        return f"{adjective(kind, 'fs' + case)} {said}" if kind else said

    @staticmethod
    def _school_case(ahead: str) -> str:
        """After a noun it is a genitive: "7. razred OŠ"."""
        word = re.search(rf"(?<!\w)({LOW}+)\.? $", ahead.lower())
        if not word or word[1] in STOP - set(PREPOSITIONS):
            return "n"
        return {"v": "l", "na": "l", "pri": "l", "z": "i", "za": "a"}.get(word[1], "g")

    @staticmethod
    def _saint(name: str) -> str:
        if name.startswith(tuple(saint[:-1] for saint in SAINTS)) and name[-1] in "aeio":
            return "svet" + name[-1] + " "
        ending = "ega" if name[-1] == "a" else "em" if name[-1] == "u" else "im" if name.endswith(("om", "em")) else "i"
        return f"svet{ending} "

    @staticmethod
    def _title(said: list[str], written: str, names: str, text: str) -> str:
        """A title goes with the ending of the name after it: "z dr. Novakom"."""
        first = names.split(maxsplit=1)[0]
        last = names.rsplit(maxsplit=1)[-1]
        name = first if first[-1] != "." else last
        ending = "om" if name.endswith(("om", "em")) else "u" if name[-1] == "u" and name != "Janu" else ""
        if (
            name[-1] == "a"
            and name not in MEN_IN_A
            and last[-1] == "a"
            and (first == last or written[0] in "gG" or governor(text) in {"od", "do", "za", "iz", "pri"})
        ):
            ending = "a"
        if ending == "om" and said[1].endswith("j"):
            ending = "em"
        return like(written, said[1] + ending if ending else said[0]) + " "

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if re.search("[.-]", written) else None)
        if written[1:].islower() and re.search(r"(?:^|[\n.!?:(])\W*$", before(m)):
            said = said or WORDS.get(written.lower())
        if said is None or is_english(m):
            return None
        ends = (
            written.endswith(".")
            and re.match(rf"\s*(?:$|\n|[“\")]*\s+{UP}{LOW}+\s)", after(m))
            and said
            in {
                "in tako dalje",
                "in tako naprej",
                "in podobno",
                "in drugo",
                "lep pozdrav",
                "d o o",
                "d d",
                "s p",
                "pred našim štetjem",
                "našega štetja",
            }
        )
        return like(written if written[1:2].islower() or "." in written else "x", said) + ("." if ends else "")

    @staticmethod
    def _short_adjective(m: re.Match[str]) -> str | None:
        """For example "5 del. dni", "v osn. šoli"."""
        text = before(m)
        number = re.search(r"(?<![\d.,])(\d+)\s$", text)
        word = re.match(r"\w+", after(m))
        if (number and m[1].lower() in UNITS) or (
            m[1].lower() in {"del", "tek", "let", "mest"} and word[0] not in TAGS
        ):
            return None
        tags, cases = noun(" " + after(m)), PREPOSITIONS.get(governor(text), "na")
        kind = class_of(int(number[1])) if number else ""
        fitting = [tag for tag in tags if tag[1] == ("p" if kind == "g" else kind)] if number else tags
        ordered = "ngl" if kind == "g" and cases == "na" else cases
        tag = next((tag for case in ordered for tag in fitting if tag[2] == case), (fitting or ["msn"])[0])
        if kind == "g" and any(own[1:] == "pg" for own in tags) and cases[0] in "na":
            tag = tag[0] + "pg"
        return like(m[1], adjective(SHORT[m[1].lower()], tag)) + " "

    def _called(self, m: re.Match[str]) -> str:
        """For example "Tako imenovani" goes with the word after it."""
        tags = TAGS.get(m[2].lower()) or guess(m[2].lower())
        cases = PREPOSITIONS.get(governor(before(m)), "n")
        tag = next((tag for case in cases for tag in tags if tag[2] == case), tags[0])
        return like(m[1], adjective("tako imenovan", tag))
