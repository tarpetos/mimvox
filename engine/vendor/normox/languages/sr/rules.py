"""Serbian, in Cyrillic and in Latin letters.

All tables and words here are Cyrillic. Patterns match both alphabets, and what is said goes into
the one around the place.
"""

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

# ---- the two alphabets ----

LETTERS = dict(zip("абвгдђежзијклмнопрстћуфхцчш", "abvgdđežzijklmnoprstćufhcčš", strict=True)) | {
    "љ": "lj",
    "њ": "nj",
    "џ": "dž",
}
TO_LATIN = str.maketrans(LETTERS | {letter.upper(): latin.capitalize() for letter, latin in LETTERS.items()})
PLAIN = str.maketrans({"č": "c", "ć": "c", "š": "s", "ž": "z", "đ": "dj"})
CYRILLIC = re.compile("[Ѐ-ӿ]")


def latin(text: str) -> str:
    return text.translate(TO_LATIN)


def fold(word: str) -> str:
    """A word as the lists have it: small Latin letters without the marks that people leave out."""
    return latin(word.lower()).translate(PLAIN)


def wide(pattern: str) -> str:
    """A pattern with Cyrillic letters that also finds Latin ones, with and without their marks. Not inside "[]"."""

    def either(found: re.Match[str]) -> str:
        sign = found[0]
        if len(sign) > 1:
            return sign
        ways = [sign, latin(sign), latin(sign).translate(PLAIN)]
        return (
            f"[{''.join(dict.fromkeys(ways))}]" if max(map(len, ways)) == 1 else f"(?:{'|'.join(dict.fromkeys(ways))})"
        )

    return re.sub(r"\(\?#k\).*?\(\?#e\)|\[[^\]]*\]|[Ѐ-ӿ]", either, pattern)


def longest_first(words: Iterable[str]) -> str:
    """One of these words and nothing alike: `wide` leaves what is between the two marks as it is."""
    return f"(?#k){'|'.join(re.escape(word) for word in sorted(words, key=len, reverse=True))}(?#e)"


def by_first_letter(words: Iterable[str]) -> str:
    """The same for a long list: a search that looks at the first letter alone is several times faster."""
    groups: dict[str, list[str]] = {}
    for word in words:
        groups.setdefault(word[0].lower(), []).append(word)
    ways = (
        f"(?=[{re.escape(''.join(sorted({word[0] for word in group})))}])(?:{longest_first(group)})"
        for group in groups.values()
    )
    return f"(?:{'|'.join(ways)})"


def both(words: Iterable[str]) -> str:
    """The words of a list in each way of writing them."""
    return longest_first({way for word in words for way in (word, latin(word), latin(word).translate(PLAIN))})


def spread(table: dict[str, str]) -> dict[str, str]:
    """A table that finds its words in each way of writing them."""
    return {way: said for word, said in table.items() for way in (latin(word).translate(PLAIN), latin(word), word)}


# ---- forms of nouns, adjectives and numbers ----

# Cases: n, g, d, a, l, i. "p" is the form after 2, 3 and 4, "G" the one after 5.
SOFT = tuple("јљњћђчџшжц")
ADJECTIVE = {
    "m": dict(zip("ngdali", ("и", "ог", "ом", "и", "ом", "им"), strict=True)),
    "ma": dict(zip("ngdali", ("и", "ог", "ом", "ог", "ом", "им"), strict=True)),
    "f": dict(zip("ngdali", ("а", "е", "ој", "у", "ој", "ом"), strict=True)),
    "n": dict(zip("ngdali", ("о", "ог", "ом", "о", "ом", "им"), strict=True)),
    # Many: "1. и 2. разреди", "90. година".
    "p": dict(zip("ngdali", ("и", "их", "им", "е", "им", "им"), strict=True)),
}
ONE = {
    "m": dict(zip("ngdali", ("један", "једног", "једном", "један", "једном", "једним"), strict=True)),
    "ma": dict(zip("ngdali", ("један", "једног", "једном", "једног", "једном", "једним"), strict=True)),
    "f": dict(zip("ngdali", ("једна", "једне", "једној", "једну", "једној", "једном"), strict=True)),
    "n": dict(zip("ngdali", ("једно", "једног", "једном", "једно", "једном", "једним"), strict=True)),
}


def noun_forms(spec: str, kind: str) -> dict[str, str]:
    """All the forms of a noun: "километар/километр/километара" is the word, its stem and the form after 5."""
    word, stem, many = [*spec.split("/"), "", ""][:3]
    if kind == "i":
        ends = {"n": "", "g": "и", "d": "и", "a": "", "l": "и", "i": "и", "p": "и", "G": "и"}
        return {case: (stem or word) + end if end else word for case, end in ends.items()}
    if kind == "f":
        stem = stem or word[:-1]
        ends = {"n": "а", "g": "е", "d": "и", "a": "у", "l": "и", "i": "ом", "p": "е"}
        return {case: stem + end for case, end in ends.items()} | {"G": many or stem + "а"}
    if kind == "n":
        stem = stem or word[:-1]
    stem = stem or word
    forms = {case: stem + end for case, end in {"g": "а", "d": "у", "l": "у", "p": "а"}.items()}
    forms |= {"n": word, "a": stem + "а" if kind == "ma" else word, "G": many or stem + "а"}
    return forms | {"i": stem + ("ем" if stem.endswith(SOFT) else "ом")}


MONTHS = [
    *("јануар", "фебруар", "март", "април", "мај", "јун"),
    *("јул", "август", "септембар/септембр", "октобар/октобр", "новембар/новембр", "децембар/децембр"),
]
KINDS = {"m": "m", "ma": "ma", "f": "f", "i": "f", "n": "n"}
# "разреда" -> [("m", "g")]. The words after a number and what gender and case each form has.
INDEX: dict[str, list[tuple[str, str]]] = {}
# The forms after 5 of feminine nouns: "2-5 година" is "две до пет година".
FEMININE_MANY: set[str] = set()
# "2-6 месеци" is "два до шест месеци", though most forms in "-и" after a number are feminine.
MASCULINE_MANY = {"ljudi"}
# Forms of one thing that are not also the form after 5, and forms after 2, 3 and 4.
SINGLE: set[str] = set()
FEW: set[str] = set()
# All the forms a noun has after a number.
COUNTED: set[str] = set()
for _kind, _words in DATA["nouns"].items():
    for _spec in _words.split():
        _forms = noun_forms(_spec, _kind)
        for _case in "ngdali":
            _row = INDEX.setdefault(fold(_forms[_case]), [])
            if (KINDS[_kind], _case) not in _row:
                _row.append((KINDS[_kind], _case))
        if KINDS[_kind] == "f":
            FEMININE_MANY.add(fold(_forms["G"]))
        else:
            MASCULINE_MANY.add(fold(_forms["G"]))
        SINGLE |= {fold(_forms[_case]) for _case in "ngdali"} - {fold(_forms["G"])}
        COUNTED |= {fold(_form) for _form in _forms.values()}
        FEW |= {fold(_forms["p"]), fold(_forms["G"])}
for _number, _spec in enumerate(MONTHS, 1):
    for _case, _form in noun_forms(_spec, "m").items():
        if _case in "ngdali":
            INDEX.setdefault(fold(_form), []).append(("m", _case))
# Short forms after an ordinal: "у 5. раз.", "2. пол. 18. века".
for _short, _gender in {
    "raz": "m",
    "razr": "m",
    "spr": "m",
    "odelj": "n",
    "pol": "f",
    "god": "f",
    "ned": "f",
    "mes": "m",
    "br": "m",
    "parc": "f",
}.items():
    INDEX[_short] = [(_gender, _case) for _case in "ngaldi"]
FEMININE_MANY |= {"minuta", "sekundi", "reci", "pesama", "tacaka", "devojaka", "sestara", "osoba", "karata", "utakmica"}
FEMININE_MANY -= {"minuta", "dela"}
SINGLE.discard("rata")
KINGS: dict[str, list[tuple[str, str]]] = {}
for _kind, _words in DATA["kings"].items():
    for _spec in _words.split():
        for _case, _form in noun_forms(_spec, "f" if _spec.endswith("а") else _kind).items():
            if _case in "ngdali":
                KINGS.setdefault(fold(_form), []).append((_kind, _case))

# What units and money are called: gender, stem and the form after 5 where they are not plain.
UNIT_NOUNS = DATA["unit_nouns"]


def phrase(lemma: str) -> tuple[str, dict[str, str]]:
    """Gender and forms of a unit: "квадратни метар", "коњска снага", "литар у минуту"."""
    if lemma == "одсто":
        return "m", dict.fromkeys("ngdalipG", lemma)
    first, _, rest = lemma.partition(" ")
    adjective = ""
    if re.search("(?:ни|ки|ски|ска|на)$", first) and rest and UNIT_NOUNS.get(first) in {None, ""}:
        adjective, (first, _, rest) = first[:-1], rest.partition(" ")
    gender, _, spec = UNIT_NOUNS.get(first, "м").partition("/")
    kind = {"м": "m", "ж": "f", "с": "n"}[gender]
    forms = noun_forms(f"{first}/{spec}", kind)
    if adjective:
        ends = ADJECTIVE[kind] | {"p": "е" if kind == "f" else "а", "G": "их"}
        forms = {case: f"{adjective}{ends[case]} {form}" for case, form in forms.items()}
    return kind, {case: form + (f" {rest}" if rest else "") for case, form in forms.items()}


UNITS, MONEY, PER, BIG = (DATA[name] for name in ("units", "money", "per", "big"))
UNITS |= {f"{sign} {letter}": "степен Целзијуса" for sign in "°º˚" for letter in "CСЦ"}
WORDS, NUMBERED, TITLES, BENT, ORDERED, DESCRIBED, OF_NUMBER, NUMBERED_BOOKS, BIBLE_BOOKS = (
    spread(DATA[name])
    for name in (
        *("words", "numbered", "titles", "bent", "ordered", "described", "of_number", "numbered_books", "bible_books"),
    )
)
PHRASES = {lemma: phrase(lemma) for table in (UNITS, MONEY, BIG, NUMBERED, BENT, ORDERED) for lemma in table.values()}
TITLE_FORMS = {lemma: phrase(lemma.partition("/")[0])[1] for lemma in TITLES.values()}
PREPOSITIONS = {fold(word): cases for cases, words in DATA["preps"].items() for word in words.split()}
OBJECTS = {fold(word) for word in DATA["objects"].split()}
LAWS = tuple(fold(word) for word in DATA["laws"].split())
STOP = {fold(word) for word in DATA["stop"].split()} | {word for word in PREPOSITIONS if word != "kraj"}
ENDERS = {way for word in re.findall(r"\S+\.", DATA["enders"]) for way in (word, latin(word))}
ENGLISH = DATA["english"]
ENGLISH_WORDS = set(DATA["near"]["english"].split())
MONTH_FORMS = [noun_forms(spec, "m") for spec in MONTHS]
# A form of a month and its number and case: "маја" -> (5, "g").
MONTH_WORDS = {
    way: (number, case)
    for number, forms in enumerate(MONTH_FORMS, 1)
    for case in "ialdgn"
    for way in (forms[case], latin(forms[case]))
} | {"јуни": (6, "n"), "juni": (6, "n"), "јули": (7, "n"), "juli": (7, "n")}
# "6. октобара" is a common slip.
MONTH_WORDS |= {way: (n, "g") for n, form in enumerate(("септембара", "октобара", "новембара", "децембара"), 9)
                for way in (form, latin(form))}  # fmt: skip
SHORT_MONTHS = {way: number for word, number in DATA["months"].items() for way in (word, latin(word))}
# The date of a forum: "Avg 16, 2009".
STAMP_MONTHS = {fold(way): number for way, number in SHORT_MONTHS.items()} | {
    "maj": 5,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "oct": 10,
    "dec": 12,
}
DAYS = {way: noun_forms(lemma, "f" if lemma.endswith("а") else "m") for lemma, ways in DATA["days"].items()
        for short in ways.split() for way in (short, latin(short), fold(short))}  # fmt: skip
WHOLE_DAYS = {way(forms["n"]): forms for forms in DAYS.values() for way in (str, latin, fold)}

UNDER_TWENTY = [
    *("нула", "један", "два", "три", "четири", "пет", "шест", "седам", "осам", "девет", "десет", "једанаест"),
    *("дванаест", "тринаест", "четрнаест", "петнаест", "шеснаест", "седамнаест", "осамнаест", "деветнаест"),
]
TENS = ["", "", "двадесет", "тридесет", "четрдесет", "педесет", "шездесет", "седамдесет", "осамдесет", "деведесет"]
HUNDREDS = [
    *("", "сто", "двеста", "триста", "четиристо", "петсто", "шестсто", "седамсто", "осамсто", "деветсто"),
]
SIZES = [(10**12, "билион"), (10**9, "милијарда"), (10**6, "милион"), (1000, "хиљада")]
ORDINALS = {
    "нула": "нулт", "један": "прв", "два": "друг", "три": "трећ", "четири": "четврт", "седам": "седм", "осам": "осм",
    "двеста": "двестот", "триста": "тристот", "шестсто": "шестот",
}  # fmt: skip
# "двоје деце", and the stem in "двогодишњи".
CHILDREN = {2: "двоје", 3: "троје", 4: "четворо", 5: "петоро", 6: "шесторо", 7: "седморо", 8: "осморо", 9: "деветоро"}
STEMS = {"један": "једно", "два": "дво", "три": "тро", "четири": "четворо", "седам": "седмо", "осам": "осмо"}
PARTS = {2: "половина", 3: "трећина", 4: "четвртина", 7: "седмина", 8: "осмина"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
SUMS = (
    dict.fromkeys("-−–", "минус")
    | dict.fromkeys("xXхХ×*", "пута")
    | dict.fromkeys("÷/:", "подељено са")
    | {"+": "плус", "=": "једнако", "≈": "приближно", ">": "веће од", "<": "мање од"}
    | {"≥": "веће или једнако", "≤": "мање или једнако"}
)


# ---- patterns ----

# A number: "1.200.000", "1 200 000", "1,200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:,\d{3})+\.\d\d(?!\d)"
    r"|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
LOW = "a-zčćđšžа-шђјљњћџ"
UP = "A-ZČĆĐŠŽА-ШЂЈЉЊЋЏ"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP_SIGN = rf"(?:\.(?=\s*[{LOW}\d(,;:/)+]))?"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º˚²³℃Ω])|(?![\w²³]|-\w|\.\w))"
SIGNS = rf"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or (name.isupper() and len(name) == 3))})"
MONEYS = rf"(?:{longest_first(MONEY)}|КМ)(?:(?<=[€$£])(?=[{UP}][{LOW}\s])|(?!\w|-[^\W\d_]))"
# "1 к. соли" is no thousand.
BIGS = rf"(?:{longest_first(BIG)})(?!\w|(?<=\s[кkКK])\.)"
PERS = rf"(?:\.?\s?/\s?({longest_first(PER)})(?!\w))?"
MONTH = rf"(?:(?i:{by_first_letter(MONTH_WORDS)})|(?i:{by_first_letter(SHORT_MONTHS)})\.?)(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
YEAR_WORD = r"(?:,?\s?(?:(" + wide("годин[аеиуaeiu]") + r")(?!\w)|(?:" + wide("год|г") + r")(?!\w)(\.)?))"
DAY = rf"(?:{longest_first(DAYS)})"
FULL_DAY = wide(
    "(?:понедељ[а-я]+|понедељ[a-z]+|утор[а-я]+|утор[a-z]+|сред[ауеaue]|четврт[а-я]+|четврт[a-z]+|пет(?:ак|ка|ком|ку)|субот[ауеaue]|недељ[ауеaue])"
)
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = r"(?:\s?(?:(" + wide("час(?:ова|а|)|сат(?:и|а|)") + r")|h|H|ч|č|х)(?!\w)" + STOP_SIGN + ")"


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{both(DATA['near'][kind].split())})(?!\w){rest}$")


def ends(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{wide(pattern)})$")


SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near(
    "code", r"[^\w\n]{0,3}(?:(?:je|је|za|за|na|на|broj|број|br|бр|glasi|гласи|poziv|позив|i|и)\b[^\w\n]{0,3}){0,3}"
)
CALL = near("call", r" (?:na |на |broj |број )?")
RATED = near("rated", r"[^.!?\n]{0,20}")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
RACE = near("race", r"[^.!?\n]{0,30}")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"(?i)\W{{0,3}}(?:{both(DATA['near']['screen'].split())})(?!\w)")
MARKS = near("money", r"[^.!?\n]{0,60}")
ON_DAY = ends(
    rf"(?:на дан|дана|датум\w*|од|до|{FULL_DAY}|рођен\w?|за|почев|долаз\w+|стиж\w+"
    r"|почињ\w+|полаз\w+|рок|пон|уто|сре|чет|пет|суб|нед)\.?[ :,(]*"
)
YEAR_VERB = re.compile(wide(r"\s(?:(је|ће)|сам|смо|су)\s"))
TIME_AHEAD = ends("у ")
SHE = ends(r"(?:\w+ла(?: (?:је|сам|си))?|она је) ")
TODAY = ends(r"(?:данас|сутра|датум|слава|рок|рођендан)(?: \w+){0,2} је ")
IN_YEAR = ends(
    r"(?:у|од|до|за|из|на|пре|прије|после|послије|након|око|крајем|почетком|средином|половином|током|лета|љета|лето|љето"
    r"|р\.|рођ\.|зима|зиме|јесен|јесени|пролеће|прољеће|пролећа|прољећа|односу на|према|и|или"
    r"|рођен\w?|сезон\w|годин\w|још|ка|с|са) "
)
BETWEEN = ends("између|измедју")
AT = ends(
    "(?:у|од|до|око|после|послије|пре|прије|након|почетак|почетак у|почетком у|тачно у|и у|сутра|данас|вечерас|је) ?"
)
HOUSE = re.compile(rf"(?i)(?<!\w)(?:{both(DATA['house'].split())})(?!\w)")
SEASON = ends(r"(?:сезон\w|првенств\w+|школск\w+)(?: \w+)? ")
RESULT = ends(r"(?:резултатом|победом|поразом)(?: од| са)? ")
EVENTS = tuple(fold(word) for word in DATA["events"].split())
PLOT = re.compile(wide(r"(?:парц|општ)"))
WORK = re.compile(wide(r"(?:време|дан|мест|недељ|сат|искуст|књиж)"))
CARE = re.compile(wide(r"(?:сестр|техн|факулт|установ|школ|цент|помо|радни|нег|опрем)"))
RULER = re.compile(
    wide(
        r"(?<!\w)((?i:краљ|краљиц|цар|цариц|пап|султан|кнез|принц|патријарх|император|емир|шах|деспот|фараон)[аеиоуaeiou]?(?:м|в)?)"
    )
    + rf" [{UP}][{LOW}]+ $"
)
GOES_ON = {"tako", "tada", "vec", "to", "onda", "ovo", "bas"}
BIBLE = re.compile(
    rf"(?<!\w)(?:{both(DATA['bible'].split())}|(?:[1-5]|[IV]+)\.?\s?(?:{both(NUMBERED_BOOKS)}))"
    r"\.? (?:[\d:,;\s–-]*[;,] ?)?$"
)
COUNT_BEFORE = re.compile(rf"(?i)(?<!\w)(?:{both(DATA['count_before'].split())})\.? ?(?:\d+\.?,? (?:i|и|do|до) )?$")
LISTED = re.compile(r"(?:\d+\.?[аaбb]?(?:\s?[,/–-]\s?|\s(?:и|i|или|ili|до|do)\s(?:(?:у|u|од|od)\s)?))+$")
ORDINAL_CAPITAL = re.compile(
    rf"[{UP}]\w*(?:(?:ск|čk|чк|шк|šk|sk|дн|dn|родн|rodn)(?:и|ог|ом|ој|а|у|о|их|им|i|og|om|oj|a|u|o|ih|im)|ог|og|их|ih)(?!\w)"
)
PRONOUN = re.compile(
    r"(?:ov|on|t|sv|svoj|njegov|njihov|nas|vas|moj|prv|posledn?j|proslo?|sled?ec|svak|jedn|cel)(ogа?|og|om|oj|im|ih|u|e)"
)
SITES = r"rs|com|net|org|info|eu|hr|ba|me|io|edu|gov|срб|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
ROMAN = r"[IVXХ]+"
# What an ordinal has after its hyphen: "5-ог", "90-тих", "3-ћи".
ENDING = wide("(?:[vgctdmćвгтдмћ]?(?:ог|ег|ом|ем|ој|их|им)|[vgctdmćвгтдмћ][аеиоуaeiou])")
COMPOUND = wide(
    "(?:годиш|месеч|мјесеч|днев|недељ|седмич|сат|часов|минут|секунд|метарск|километарск|литарск|степен|спрат|собн|собан|процент"
    "|постот|килограмск|члан|дел|дјел|ред|цифр|струк|инч|вековн|делн|кратн|цилиндар|местн|мјестн|страни)[a-zčćđšžа-шђјљњћџ]*"
)
GLUED = {
    fold(way): row
    for ways, row in {
        "ак так": "ак", "оро еро": "children", "оје је": "children", "орица ица ца орицa": "men", "ка": "ka",
    }.items() for way in ways.split()
}  # fmt: skip
MARK_NAMES = DATA["mark_names"].split(" ")


# What long numbers belong to, and where a time or a day stands: "уто 8.15", "са 13h на 14.30", "рок је до 15.".
NUMBERED_LONG = ends(r"(?:уговор|рачун|наруџб|картиц|полис|предмет|фактур|пошиљк)\w*:? (?:(?:бр\.?|број):? ?)?")
OTHER_DAY = re.compile(wide(r"(?i)(?<!\w)(?:пон|уто?|сре|чет|суб|нед)(?!\w)"))
AFTER_DAY = ends(rf"(?:{FULL_DAY}|{DAY}\.?):? ")
MOVED = ends(r"(?:са?|од) (?:(?:[7-9]|1\d|2[0-4])\.\d\d|\d\d?:\d\d|\d\d?(?:[:.]\d\d)?\s?[hч]) (?:на|до) ")
DEADLINE = ends(
    r"(?:рок(?:а|у|ови)?(?!\w)|плати|уплат|"
    r"пријав|преда|врати|достав|најкасније|јави|поша?љ|посла)[^.!?\n]{0,40}(?<!\w)(?<!\d )до "
)
MATCH = re.compile(
    wide(
        r"(?i)(?<!\w)(?:пораз|поб?ј?ед|утакмиц|лиг[аеиоу]|фудбал|кошарк|рукомет|гол(?:а|ов)|реми|гост(?:и|уј)|првенств)"
    )
)
AGED_ROW = ends(r"(?:дј?е[цт]|беб|доб|узраст|годин)\w*[^.!?\n]{0,15}")
TEAMS = re.compile(rf"(?:^|[\n:,;(] ?)[{UP}][\w.]+(?: [{UP}]\w+)? ?[-–] ?[{UP}][\w.]+(?: [{UP}]\w+)? $")
COMING = ends(
    r"(?:сре(?:ћ|т)н|нов|прошл|протекл|цел|цијел|надолазећ|предстојећ"
    r"|наредн|следећ|сљедећ|идућ|минул)(а|е|у|ој) "
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def letters(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text)


def is_one(number: int) -> bool:
    return number % 10 == 1 and number % 100 != 11


def is_few(number: int) -> bool:
    return number % 10 in {2, 3, 4} and number % 100 not in {12, 13, 14}


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def full_year(year: str) -> str:
    return year if len(year) == 4 else ("19" if int(year) > 40 else "20") + year


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,\d00|,\d{3}(?=\.))(?:\.\d+)?", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands among English words: Latin names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead} {follows}"
    words = {word for word in re.findall(r"[a-zčćđšž']+", around) if len(word) > 1 or word == "u"}
    return (
        not re.search("[Ѐ-ӿčćđšžČĆĐŠŽ]", around)
        and len(words & ENGLISH_WORDS) > 1
        and not words & {"je", "u", "na", "se", "da", "za", "od", "sa", "su", "koji", "koja", "kao", "ne", "sam", "ili"}
    )


# ---- what governs a number, and what follows it ----


def governs(ahead: str) -> str:
    """The cases that the word before a place asks for, the likely one first."""
    ahead = LISTED.sub("", ahead)
    if not re.search(r"\w[ („“\"]{1,2}$", ahead):
        return ""
    words = [fold(word) for word in letters(re.split(r"[.!?;:]\s|\d|,", ahead)[-1])]
    for back, word in enumerate(reversed(words[-3:])):
        if word in PREPOSITIONS:
            return PREPOSITIONS[word]
        if word in OBJECTS:
            return "a"
        if found := PRONOUN.fullmatch(word):
            if back == 0 and len(words) > 1 and words[-2] in PREPOSITIONS:
                return PREPOSITIONS[words[-2]]
            return {"og": "g", "om": "l", "oj": "l", "im": "i", "ih": "g", "u": "a", "e": "g"}.get(found[1], "")
        if not re.fullmatch(r"\w+(?:nj|sk|n|v|t|c)(?:og|om|oj|im|ih|u|eg|em)", word):
            break
    return ""


def pick(found: list[tuple[str, str]], cases: str) -> tuple[str, str]:
    return next(row for case in cases + "ngaldi" for row in found if row[1] == case)


def guess(word: str) -> list[tuple[str, str]]:
    """Gender and case by the ending of a word that is in no list, an adjective or a noun."""
    if word.endswith(("og", "eg")):
        return [("m", "g")]
    if word.endswith(("om", "em")):
        return [("f", "i")] if word.endswith(("ijom", "icom", "inom", "njom")) else [("m", "l"), ("m", "d"), ("m", "i")]
    if word.endswith("oj"):
        return [("f", "l"), ("f", "d")]
    if word.endswith(("ima", "ama")):
        return [("p", "i"), ("p", "d"), ("p", "l")]
    if word.endswith("ih"):
        return [("p", "g")]
    if word.endswith("im"):
        return [("m", "i"), ("p", "d")]
    if word.endswith("u"):
        feminine = word.endswith(("iju", "icu", "inu", "ku", "nu", "tu", "vu"))
        return [("f", "a")] if feminine else [("m", "l"), ("m", "d"), ("f", "a")]
    if word.endswith("a"):
        return [("f", "n"), ("m", "g")]
    if word.endswith("e"):
        neuter = word.endswith(("nje", "lje", "ste", "stvo"))
        return [("n", "n"), ("n", "a"), ("f", "g")] if neuter else [("f", "g")]
    if word.endswith("i"):
        adjective = word.endswith(("ski", "cki", "ni", "vi", "ti", "nji", "ci"))
        return [("m", "n"), ("m", "a")] if adjective else [("f", "l"), ("f", "d")]
    return [("n", "n"), ("n", "a")] if word.endswith("o") else [("m", "n"), ("m", "a")]


def follows(text: str) -> list[str]:
    """The words right after a number, past other numbers of a list, up to one that cannot belong to it."""
    text = re.sub(
        r"^\.?(?:(?:\s?[/–-]\s?|\s?,\s?(?!(?:1\d|20)\d\d)|\s(?:и|i|или|ili|до|do|од|od|у|u)\s(?:(?:од|od|до|do|у|u)\s)?)\d+\.?)+",
        "",
        text,
    )
    out: list[str] = []
    for word in re.findall(r"\s([^\W\d_]+)", re.split(r"[^\w\s-]|\d", text)[0])[:4]:
        if fold(word) in {"vise", "manje"}:
            continue
        if fold(word) in STOP:
            break
        out.append(fold(word))
    return out if re.match(r"\s?[^\W\d_]", text) else []


def agrees(text: str, ahead: str) -> tuple[str, str] | None:
    """Gender and case of the noun that a number goes with, by the noun or by the first word after the number."""
    words, cases = follows(text), governs(ahead)
    if not words:
        return None
    for n, word in enumerate(words):
        if word in INDEX:
            gender, case = pick(INDEX[word], cases)
            # "3. национални дан": the word ahead of the noun shows the case better than "дан" alone.
            return gender, case
        if n == 0 and not re.search(r"(?:og|eg|om|em|oj|ih|im|[aeiou])$", word):
            break
    return pick(guess(words[0]), cases)


def ending_of_two(text: str) -> str:
    """Whether "2" is "два" or "две", by the form after it: "две жене", "две ствари", "два дана"."""
    words = follows(text)
    if not words:
        return "m"
    if any(word in FEMININE_MANY for word in words[:2]) or words[0] in {"trecine", "petine"}:
        return "f"
    return "f" if words[0].endswith(("e", "i")) and words[0] not in MASCULINE_MANY else "m"


def is_counted(text: str) -> bool:
    """Whether a number has things to count after it: "од 7.30 бодова", but not "од 11.30 играти"."""
    if re.match(wide(r"\s(?:посто|одсто|пута|више|мање|до\s\d|на\s\d)"), text):
        return True
    words = follows(text)
    return bool(words) and (words[0] in COUNTED or bool(re.search("(?:a|[^t]i)$", words[0])))


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        """The Cyrillic letters of a pattern stand for both alphabets, see `wide`."""
        for part in (
            *(self._notes, self._names, self._phones, self._dates, self._sums, self._times, self._endings),
            *(self._money, self._shares, self._codes, self._numbers, self._words),
        ):
            for what, by in part():
                yield wide(what), by

    def prepare(self, text: str) -> str:
        return re.sub(r" {2,3}(и|i|and) {2,3}(?=\S)", r" \1 ", super().prepare(text))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """The words in the letters around them. Places that touch are one: the stop of "бр. 5" ends no sentence."""
        places = [
            place._replace(said=latin(place.said)) if self._is_latin(text, place.start, place.end) else place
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

    @staticmethod
    def _is_latin(text: str, start: int, end: int) -> bool:
        """Which letters the words around a place have. Units, names and English words say nothing."""

        def is_serbian(word: str) -> bool:
            return (
                word.islower()
                and not CYRILLIC.match(word)
                and word not in UNITS
                and word not in MONEY
                and word not in ENGLISH_WORDS
            )

        inside = [word for word in letters(text[start:end]) if word not in UNITS and word not in MONEY]
        if any(CYRILLIC.match(word) for word in inside):
            return False
        if any(is_serbian(word) and (len(word) > 2 or word in TITLES or word in NUMBERED) for word in inside):
            return True
        ahead = letters(text[max(0, start - 60) : start].rpartition("\n")[2])[-4:]
        around = ahead + letters(text[end : end + 60].partition("\n")[0])[:4]
        cyrillic = sum(bool(CYRILLIC.match(word)) for word in around)
        other = sum(is_serbian(word) for word in around)
        if cyrillic or other:
            return other > cyrillic
        return not CYRILLIC.search(text) and any(letter.isalpha() for letter in text)

    # ---- places ----

    def _notes(self) -> Iterable[Step]:
        """Signs and short forms of notes, tables and adverts that later steps would take for something else."""
        yield (
            (
                r"(?<![\w.,/-])(?<!\d )(?!(?:\d{4}[ -])?(?:19|20)\d\d[ -](?:19|20)\d\d)"
                r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w/-]|[.,]\d)"
            ),
            lambda m: self._groups(m[0]),
        )
        # "Уговор бр. 20231145".
        yield (
            START + r"\d{6,}" + END,
            lambda m: (
                self._groups(m[0])
                if NUMBERED_LONG.search(before(m)) and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                else None
            ),
        )
        # "2,2,6,6-тетраметил".
        yield (
            START + rf"(\d\d?(?:,\d\d?){{2,}})-(?=[{LOW}]{{4}})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20. априла".
        yield rf"(?m)^[-–—](?=\d\d?\.?\s?{MONTH})", lambda m: m[0]
        # "2 к 1,25 инча".
        yield START + r"(\d+) [кk] (?=\d+[.,]\d)", lambda m: f"{self._say(m[1])} пута "
        yield START + r"(\d+)in(?!\w)", lambda m: self._some(m[1], "инч")
        yield r"(?m)(?:(?<=[,;(] )|(?<=\()|^)[xXхХ×](?=\d)(?!86|64)", lambda _: "пута "
        yield (
            r"(?<!\w)бр(?![\w.])",
            lambda m: "број" if ends("(?:нови|стари|мој|твој|његов|њен|криви) ").search(before(m)) else None,
        )
        # "Град има 15.000 ст.", "250 ст. на квадратни километар".
        yield (
            START + rf"({N})\s?ст\.(?!\w)(?=(\s?(?:на|по|/)\s?(?:квадратн|km|км))?)",
            lambda m: f"{self._number(m[1])} становника{self._stop(m, '.')}" if m[2] or parse(m[1])[0] > 2100 else None,
        )
        yield (
            r"(?<![\w.])(I{1,3}|IV|VI{0,3})(?:\.?-|\.\s?)([a-hабвгдђежз])(?=\s(?:разред|одељењ|одјељењ))",
            lambda m: f"{self._nth(from_roman(m[1]), *(agrees(after(m), before(m)) or ('m', 'n')))} {m[2]}",
        )
        yield (
            (
                r"(?<![\w./])(?i:(мин|макс|max))\.?\s(?=(?:ширин|висин|дужин|дубин|дебљин|тежин|брзин|носивост|снаг"
                r"|температур|цен[аеу]|плат[аеу]|количин|потрошњ|казн|оцен))"
            ),
            lambda m: self._described(m, "минималн" if fold(m[1]) == "min" else "максималн"),
        )
        # "Пет" is also five: "пет 17h тренинг", "пон 8:30 школа, пет до 12 h посао".
        yield (
            r"(?i)(?<![\w.-])(?<!\w [-–—−] )(пет)(?=:?\s(од\s|до\s)?\d\d?(?:[:.]\d\d|\s?[hч])(?!\w))",
            lambda m: (
                self._day(m[1], "n")
                if OTHER_DAY.search(before(m) + "|" + after(m))
                or (not m[2] and re.search(r"(?:^|[,;(\n]\s?)$", before(m)))
                else None
            ),
        )
        # "Уто 8.15 сервис", "са 13h на 14.30".
        yield (
            START + rf"{HOUR}\.([0-5][05])(?![\w%]|[.,:/-]\d|\.\s?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})|{O_CLOCK}"
            r"|\s?[-–—]\s?\d|\s(?:до|и)\s\d)",
            lambda m: (
                self._clock(m[1], m[2])
                if (AFTER_DAY.search(before(m)) and m[2] not in {"05", "10"})
                or MOVED.search(before(m))
                or (
                    ends("(?:од|до|са?) ").search(before(m))
                    and int(m[1]) > 6
                    and m[2] in {"00", "15", "30", "45"}
                    and not is_counted(after(m))
                )
                else None
            ),
        )
        # "Видимо се 27.12 у 18h", "Акција до 31.12:", "31.12: затворено".
        yield (
            START + r"(\d\d?)\.(0?[1-9]|1[0-2])(?=(,?\sу\s\d\d?(?:\s?[hч]|[:.]\d\d|\s(?:сат|час))(?!\w))|:\s)",
            lambda m: (
                self._date(m[1], m[2])
                if m[3]
                or not before(m).rpartition("\n")[2].strip()
                or (ends("(?:до|од|за) ").search(before(m)) and int(m[1]) > 9)
                else None
            ),
        )
        # "До 27.12, важи": an hour with "12" minutes is rare.
        yield (
            START + r"(2[5-9]|3[01])\.(0[1-9]|1[0-2])(?=,?\s*$|,\s)",
            lambda m: self._date(m[1], m[2]) if ends("до ").search(before(m)) else None,
        )
        # "Платити до 25.", "рок је до 15. Хвала".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH})[{UP}])",
            lambda m: f"{self._nth(m[1], 'm', 'g')}." if DEADLINE.search(before(m)) and is_date(m[1], "1") else None,
        )
        # Results: "пораз у 3. колу (0-2)", "Партизан - Звезда 0-2".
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
        # Classes of a school: "ученице 4/2 Лана".
        yield (
            START + r"([1-8])/(\d\d?)(?!\w|[.,/-]\d)",
            lambda m: (
                f"{self._nth(m[1], 'n', 'n')} {self._say(m[2])}"
                if ends(r"(?:учени[цк]|одељењ|одјељењ|разредн)\w* (?:\d/\d\d?(?:, | и ))*").search(before(m))
                else None
            ),
        )
        # "2x2 карте": the noun bends the last number.
        yield (
            rf"(?<=\d[xXхХ×])(\d+)(?=\s[{LOW}]{{4}})",
            lambda m: self._counted(m[1], after(m), "") if follows(after(m)) else None,
        )

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield (
            r"(?<![\w/:.,-])0?0(?::00)?\s?[-–]\s?24(?::00)?\s?(?:ч|h|часа|сата)?(?![\w/:]|[.,]\d)",
            lambda m: f"{'' if governs(before(m)) == 'g' else 'од '}нула до двадесет четири часа",
        )
        # The number of a footnote: "третман.[1]".
        yield r"(?<=[^\W\d_][.,\"“”])\[\d{1,3}\]|(?<=[^\W\d_])\[\d{1,3}\]", lambda _: ""
        yield r"(?<=!!)1+(?!\w|[.,]\d|\s?[^\W\d_])", lambda _: ""
        yield r"(?<![\w.])N[oO](?:\.\s?(?=\d)|(?=1(?!\w)))", lambda _: "број "
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "двадесет четири седам"
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "звездица", "#": "тараба"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(38[0-9]|[1-9]\d{0,2})"
                r"[ /-]*((?:\(\d+\))?[ /-]*\d[\d ./-]{5,13}\d)(?!\w)"
            ),
            lambda m: f"плус {self._spell(m[1])}, {self._groups(re.sub(r'^(6\d)(\d{6,7})$', r'\1 \2', m[2]))}",
        )
        yield (
            r"(?<![\w.,/:-])\(?0(?:[1-3]\d|6\d|[789]00)\)?[ /-]{0,3}\d{2,7}(?:[ /.-]{1,3}\d{2,4}){0,3}(?!\w|[.,/-]\d)",
            lambda m: self._groups(m[0]) if 8 <= len(re.sub(r"\D", "", m[0])) <= 11 else None,
        )
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH}|\.?{YEAR_WORD})", after(m))
                and not re.fullmatch(rf"{YEAR}(?:[-/]\d{{2,4}})?|\d+/{YEAR}", m[0])
                else None
            ),
        )
        # The help lines of other countries, where somebody calls them.
        yield r"(?<!\w)(?:911|999)(?!\w|[.,]\d)", lambda m: self._spell(m[0]) if CALL.search(before(m)) else None
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield (
            START + r"\d{3}-\d{3}-\d{3,4}" + END,
            lambda m: None if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) else self._groups(m[0]),
        )

    def _dates(self) -> Iterable[Step]:
        nth = r"(?:\.|\s?-?\s?(?:т?ог|т?и)(?!\w))?"
        year = rf"(?:(?:\.|,?\s?)({YEAR})(?![\w%]|[.,/:-]\d)(\.)?{YEAR_WORD}?)?"
        no_more = r"(?![^\W_]|[.,:/-]\d)"
        yield (
            rf"(?i)(?<![\w-])({DAY}|{FULL_DAY})\.?{DASH}({DAY}|{FULL_DAY})(?!\w)" + STOP_SIGN,
            lambda m: (
                ("" if ends("(?:од|до) ").search(before(m)) else self._like(m[1], "од "))
                + f"{self._day(m[1], 'g').lower()} до {self._day(m[2], 'g').lower()}"
            ),
        )
        yield (
            rf"(?i)(?<![\w/-])(?:{DAY}|{FULL_DAY})(?:/(?:{DAY}|{FULL_DAY}))+(?![\w/])",
            lambda m: ", ".join(self._day(name, "n") for name in m[0].split("/")),
        )
        # "Пон, сре и пет".
        yield (
            r"(?i)(?<![\w-])(пет)\.?(?!\w)",
            lambda m: (
                self._day("пет", "n") if re.search(rf"(?i)(?<!\w)(?:{DAY})\.?(?:,| (?:и|i)) $", before(m)) else None
            ),
        )
        # "Пет" is also five, "сре" and "чет" are no words.
        yield (
            rf"(?i)(?<![\w-])(?!пет(?!\.\s?\d|\s[^\W\d_]{{3}}\s\d\d?,))({DAY})(?!\w)(?:\.(?=\s*[{LOW}\d(,;:/])|(?=[,;:]?\s?\d|\s(?:и|у|од|до|не)\s|,|\s*$|\s[^\W\d_]{{3}}\s\d\d?,\s(?:19|20)\d\d))",
            lambda m: self._day(m[1], "a" if governs(before(m)) == "la" else governs(before(m))[:1] or "n"),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?" + no_more,
            lambda m: self._date(m[4], m[3], m[1]),
        )
        # "Београда21.05.2020."
        yield (
            rf"(?<=[^\W\d_]{{2}})(\d\d?)\.(\d\d?)\.({YEAR})(?!\w|[.,/:-]\d)(\.)?{YEAR_WORD}?",
            lambda m: self._date(m[1], m[2], m[3], m, 4),
        )
        # "11.12 2020. године".
        yield (
            START + rf"(\d\d?)\.\s?(\d\d?)\s({YEAR})(\.)?{YEAR_WORD}",
            lambda m: self._date(m[1], m[2], m[3], m, 4),
        )
        yield (
            rf"(?i)(?<!\w)({longest_first(STAMP_MONTHS | SHORT_MONTHS)})\s(\d\d?),\s({YEAR})(?!\w)",
            lambda m: (
                f"{self._nth(m[2])} {MONTH_FORMS[STAMP_MONTHS[fold(m[1])] - 1]['n']} {self._nth(m[3], 'f', 'g')}"
                if is_date(m[2], "1") and not is_english(m)
                else None
            ),
        )
        # "Око 60. г. пре н. е."
        yield (
            START + r"(\d{1,4})\.?\s?г\.(?=\s?(?:пре |прије |п\.|пр\.|н\.\s?е))",
            lambda m: (
                f"{self._nth(m[1], 'f', case)} {noun_forms('година', 'f')[case]}"
                if (case := self._year_only(before(m), governs(before(m))))
                else None
            ),
        )
        # "Рег. до 5/2025".
        yield (
            START + rf"([1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{MONTH_FORMS[int(m[1]) - 1]['g']} {self._nth(m[2], 'f', 'g')}"
                if ends(r"(?:рег\w*\.?|важи|рок\w*) до ").search(before(m))
                else None
            ),
        )
        # "14 и 15.10.", "5, 6 и 7.12.", "10-17.8."
        yield (
            START + rf"((?:\d\d?\.?,\s)*\d\d?)\.?(\s(?:и|или|до)\s|{DASH})(\d\d?)\.\s?(\d\d?)\.(?!\s?\d|\w)",
            self._days,
        )
        # "1-3.5.2024.", "28.4.-2.5.2024."
        yield (
            START
            + rf"(\d\d?)\.?\s?(?:(\d\d?)\.?)?\s?(?:({YEAR})\.?)?({DASH}|\sдо\s|\sи\s)(\d\d?)\.\s?(\d\d?)\.\s?({YEAR})"
            + rf"(?!\w|[.,/:-]\d)(\.)?{YEAR_WORD}?",
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)\.\s?(\d\d?)\.?{DASH}(\d\d?)\.\s?(\d\d?)(?!\w|\.?\d|\s?[%:])(\.)?",
            lambda m: (
                f"{first} до {last}{self._stop(m, m[5])}"
                if (m[5] or m[2][0] == "0" or m[4][0] == "0")
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK})", after(m))
                and (first := self._date(m[1], m[2]))
                and (last := self._date(m[3], m[4]))
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)(?!\d|[^\W\d_](?<![гg])|[.,:/-]\d)(\.)?{YEAR_WORD}?",
            lambda m: (
                None
                if len(m[4]) == 2 and (VERSION.search(before(m)) or m[2] != ".")
                else self._date(m[1], m[3], m[4], m, 5)
            ),
        )
        yield (
            START + rf"(\d\d?)[./]\s?([IVX]{{1,4}})[./]?\s?({YEAR})(?!\w|[.,]\d)(\.)?{YEAR_WORD}?",
            lambda m: self._date(m[1], str(from_roman(m[2])), m[3], m, 4),
        )
        yield START + r"(\d\d?)\.\s?(\d\d?)(\.)?(?![^\W_]|[.,:/-]\d|\.\s?\d)", self._short_date
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slashed_date
        yield (
            START + rf"(0[1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{MONTH_FORMS[int(m[1]) - 1][governs(before(m))[:1] or 'n']} {self._nth(m[2], 'f', 'g')}"
                if m[1][0] == "0" and not COUNT_BEFORE.search(before(m))
                else None
            ),
        )
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['months'])}) (\d\d?),? ({YEAR})(?!\w)",
            lambda m: self._date(m[2], str(ENGLISH["months"].index(m[1]) + 1), m[3]),
        )
        yield (
            START + rf"(\d\d?){nth}\s?({MONTH}){year}{DASH}(\d\d?){nth}\s?({MONTH}){year}",
            lambda m: (
                self._named_date(m[1], m[2], m[3], m[5])
                + " до "
                + self._named_date(m[7], m[8], m[9], self._year_word(m, 11))
                + self._stop(m, m[12] or (m[10] if not m[11] else None))
                if is_date(m[1], "1") and is_date(m[7], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth}({DASH}|/|,\s|\s(?:и|или|до|До|ДО)\s)(\d\d?){nth}\s?({MONTH}){year}",
            lambda m: (
                self._nth(m[1], "m", self._month(m[4])[1])
                + (m[2] if m[2].strip().isalpha() or m[2][0] == "," else " до ")
                + self._named_date(m[3], m[4], m[5], self._year_word(m, 7))
                + self._stop(m, m[8] or (m[6] if not m[7] else None))
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth}(?:\s?|-)({MONTH}){year}",
            lambda m: (
                self._named_date(m[1], m[2], m[3], self._year_word(m, 5))
                + self._stop(m, m[6] or (m[4] if not m[5] else None))
                if is_date(m[1], "1") and not (m[2].lower() in SHORT_MONTHS and m[0][len(m[1])] == " " and not m[3])
                else None
            ),
        )
        yield (
            rf"(?<![\w-])({MONTH})(?:({DASH})({MONTH}))?\s({YEAR})(?![\w%]|[.,/:-]\d)(\.)?{YEAR_WORD}?",
            lambda m: (
                self._month(m[1], governs(before(m))[:1] or "g")[0]
                + (f" до {self._month(m[3])[0]}" if m[2] else "")
                + f" {self._nth(m[4], 'f', 'g')}"
                + self._year_word(m, 6)
                + self._stop(m, m[7] or (m[5] if not m[6] else None))
            ),
        )
        yield (
            rf"(?i)(?<![\w-])({longest_first(SHORT_MONTHS)}){DASH}({longest_first(SHORT_MONTHS)})(?!\w)",
            lambda m: f"{self._month(m[1], 'n')[0]} до {self._month(m[2], 'n')[0]}",
        )
        # "Март-02-2021".
        yield (
            rf"(?i)(?<![\w-])(?=[^\W\d_]+-\d)({longest_first(MONTH_WORDS | SHORT_MONTHS)})-(\d\d?)-({YEAR})(?![\w-])",
            lambda m: (
                f"{self._nth(m[2])} {self._month(m[1], 'n')[0]} {self._nth(m[3], 'f', 'g')}".lower()
                if is_date(m[2], "1") and MONTH_WORDS.get(m[1].lower(), (0, "n"))[1] == "n"
                else None
            ),
        )
        yield (
            START + rf"({YEAR})\.?(?:\s?г\.)?({DASH}|\s(?:и|до|или)\s|/)({YEAR}|\d\d)(?!\w|[.,/:-]\d)(\.)?{YEAR_WORD}?",
            self._years,
        )
        yield (
            START + rf"({YEAR})(?=\.?,\s{YEAR}\b[^а-шa-z]*(?:\s(?:и|или)\s{YEAR}\.?)?\s?годин([аеиу])(?!\w))\.?",
            lambda m: self._nth(m[1], "f", self._year_case(m[2])),
        )
        yield (
            START + rf"({YEAR})\.?(?=\sгодишт(а|у|е))",
            lambda m: self._nth(m[1], "n", {"a": "g", "u": "l", "e": "n"}[fold(m[2])]),
        )
        yield START + rf"({YEAR}|\d{{1,4}}(?=\.))(\.)?{YEAR_WORD}", self._year_with_word
        # "У дец. идемо на море".
        yield (
            rf"(?i)(?<=\s)(?!нов)({longest_first(SHORT_MONTHS)})\.(?=\s[{LOW}]|,)",
            lambda m: self._month(m[1], case)[0] if (case := governs(before(m))[:1]) else None,
        )
        # "У XIX и XX в.", "у XIV в.", "5. в.".
        yield (
            rf"(?<![\w.])({ROMAN}|\d\d?(?=\.))\.?(\s(?:и|или|до)\s|{DASH})({ROMAN}|\d\d?(?=\.))\.?\s?в(\.)(?!\w)",
            self._centuries,
        )
        yield (
            rf"(?<![\w.])({ROMAN}|\d\d?(?=\.))\.?\s?в(\.)(?!\w)",
            self._century,
        )
        yield START + rf"({YEAR})\.(?!\d|\w)", self._year_with_dot
        # "Лето '92", "'90-их".
        yield (
            rf"(?<!\w)['’](\d\d)(?:(\.)|-?({ENDING}))?(?![\w'’])",
            lambda m: (
                self._nth_with(m[1], re.sub("^[^aeiou]+", "", fold(m[3])))
                if m[3]
                else self._nth(m[1], "f", "g") + self._stop(m, m[2])
            ),
        )
        yield START + rf"({YEAR})(?![\w%]|[.,/:]\d|\s?[-–—]\s?\d|[-–—]\w)", self._bare_year

    def _times(self) -> Iterable[Step]:
        no_unit = rf"(?!\s?(?:{UNIT}|{MONEYS}|{BIGS})(?<![чčhхH]))"
        yield (
            rf"(?<![\w.])([1-5]|I{{1,3}}|IV|V)\.?\s?({longest_first(NUMBERED_BOOKS)})(?:\.|(?=\s))(?=\s?\d{{1,3}}(?:[:,]|\s*\)))",
            lambda m: (
                self._like(
                    "А", self._nth(m[1] if m[1].isdigit() else from_roman(m[1]), "f", governs(before(m))[:1] or "n")
                )
                + f" {NUMBERED_BOOKS[m[2]]}"
            ),
        )
        yield (
            rf"(?<![\w.])({longest_first(BIBLE_BOOKS)})(?:\.|(?=\s))(?=\s?\d{{1,3}}[:,]\s?\d)",
            lambda m: BIBLE_BOOKS[m[1]] if m[0][-1] == "." or fold(m[1]) != "rim" else None,
        )
        yield (
            START + r"(1[0-2]|0?\d|(?:1[3-9]|2[0-3])(?=[:.]))(?:[:.]([0-5]\d))?\s?([aApP])\.?[mM](?!\w)(?:\.(?!\s*$))?",
            lambda m: (
                None
                if is_english(m)
                else (self._clock(m[1], m[2]) if m[2] else self._say(int(m[1])))
                + ("" if int(m[1]) > 12 else " пре подне" if m[3] in "aA" else " поподне")
            ),
        )
        # The time after a date: "17.02.2017 16 :20".
        yield rf"(?<=20\d\d) {HOUR} ?: ?{MINUTES}(?![\w:])", lambda m: f", {self._clock(m[1], m[2])}"
        yield r"(?<=\d:\d\d)\s?/\s?км(?!\w)", lambda _: " по километру"
        # "Време 42:15".
        yield (
            START + r"(\d\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._some(m[1], 'минут')} и {self._some(str(int(m[2])), 'секунда')}"
                if int(m[1]) > 24 and ends(r"(?:врем\w+|рекорд\w*)(?: од| је)? ").search(before(m))
                else None
            ),
        )
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: self._verses(m[1], m[2]) if BIBLE.search(before(m)) else None,
        )
        yield (
            START + rf"{HOUR}(?:([:.]){MINUTES}(?!\d))?{O_CLOCK}?({DASH}|\sдо\s|\sи\s){HOUR}(?:([:.]){MINUTES})?"
            rf"(?![\d%]|[.,:/]\d|\s?мин){no_unit}{O_CLOCK}?(?!\w)",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (f"{self._some(m[1], 'час')}, " if m[1].strip("0") else "")
                + f"{self._some(str(int(m[2])), 'минут')} и {self._some(str(int(m[3])), 'секунда')}"
            ),
        )
        yield (
            START + r"(\d\d?)([:.])([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._some(m[1], 'минут')} и {self._some(f'{int(m[3])},{m[4]}', 'секунда')}"
                if m[2] == ":" or RACE.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d?):([0-5]\d)\s?мин(?:ута?)?(?!\w)",
            lambda m: f"{self._some(m[1], 'минут')} и {self._some(str(int(m[2])), 'секунда')}",
        )
        # "11.4.2023 20:26" would sound like one number.
        yield r"(?:(?<=\d)|(?<=\d\.)) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + rf"{HOUR}(?:\s?[:.,]\s?{MINUTES}{O_CLOCK}|\s?h\s?{MINUTES}(?:\s?min)?(?!\w))",
            lambda m: self._clock(m[1], m[2] or m[4], self._clock_noun(m[3]), governs(before(m))),
        )
        yield (
            START + rf"{HOUR}:{MINUTES}" + END,
            lambda m: (
                self._clock(m[1], m[2], "", governs(before(m)))
                if not RATIO.search(before(m)) and (not SCORE.search(before(m)) or AT.search(before(m)))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\.{MINUTES}(?![\w%]|[.,:/-]\d|\s\d){no_unit}",
            lambda m: (
                self._clock(m[1], m[2], "", governs(before(m)))
                if (AT.search(before(m)) or re.search(rf"\d\.? $|(?:{FULL_DAY}|{MONTH}),? $", before(m)))
                and m[2][1] in "05"
                and not follows(after(m))
                and not VERSION.search(before(m))
                else None
            ),
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5-ог", "90-их", "20-ак", "25-годишњи", and ordinals with a stop."""
        yield (
            START + rf"(\d+)(?:st|nd|rd|th|ст|нд|рд|тх)(?![{LOW}\d])",
            lambda m: self._nth(m[1], *(agrees(" " + after(m).lstrip(), before(m)) or ("m", "n"))),
        )
        yield (
            START + rf"(\d+)(?:\s?[-–]\s?|(?<=\d))({ENDING})(?!\w)",
            # "Узети 11 - то је доста".
            lambda m: (
                None if len(m[2]) == 2 and re.search(r"\s[-–]\s", m[0]) and fold(m[2])[0] == "t" else self._ending(m)
            ),
        )
        # "2.-8. разреда", "7-8. године", "у 5. раз.".
        yield (
            START + rf"(\d{{1,3}})\.?{DASH}(\d{{1,3}})\.(?=\s?([{LOW}][^\W\d_]+))",
            self._ordinal_range,
        )
        yield rf"(?:(?<=\d\.)|(?<=[IVX](?= )))\s?(?i:({longest_first(ORDERED)}))\.(?!\w)", self._ordered
        yield (
            START + r"(\d+)[-–]([еиуаeiua])(?=\s)",
            lambda m: (
                self._nth_with(m[1], fold(m[2])) if fold(m[2]) != "a" or (follows(after(m)) and int(m[1]) > 9) else None
            ),
        )
        yield (
            START + r"(\d+)(?:\s?-\s?|)(т?ак|(?:о|е)ро|оје|је|(?:(?:о|е)?риц|иц|ц|к)(?:а|е|и|у|ом))(?!\w)",
            self._group,
        )
        yield (
            START + rf"(\d+)\s?[-–]\s?(\d+)\s?-?\s?({COMPOUND})(?!\w)",
            lambda m: f"{self._stem(m[1])} до {self._stem(m[2])}{m[3]}" if fold(m[3]) not in STOP | COUNTED else None,
        )
        yield (
            START + rf"(\d+)(?:\s?[-–]\s?[оo]?(?=\w{{4}})|(?=годиш)|\s(?=годишњ[аиeе]))({COMPOUND})(?!\w)",
            lambda m: f"{self._stem(m[1])}{m[2]}" if fold(m[2]) not in STOP | COUNTED else None,
        )
        yield (
            START + rf"(\d+)-([{LOW}]{{3,}}(?:ск|шњ|чн|вн|тн)(?:и|а|е|о|ог|ег|ом|ем|ој|у|их|им))(?!\w)",
            (lambda m: f"{self._stem(m[1])}{m[2]}"),
        )
        # "На 122. км".
        yield (
            START + r"(\d{1,3})\.\s?(?:km|км)(?!\w)",
            lambda m: (
                f"{self._nth(m[1], 'm', case)} {PHRASES['километар'][1][case]}"
                if (case := {"la": "l", "": "n"}.get(cases := governs(before(m)), cases[:1]))
                else None
            ),
        )
        yield START + r"(\d{1,4})\.(?=(\s?)([^\W\d_]+|\d))", self._dotted
        yield (
            START + r"(\d{1,3})\.(?=[,;)])",
            lambda m: (
                self._nth(
                    m[1],
                    *(agrees(after(m), before(m)) or ("f" if len(m[1]) == 3 else "m", governs(before(m))[:1] or "n")),
                )
                if not COUNT_BEFORE.search(before(m))
                else self._say(m[1])
            ),
        )

    def _money(self) -> Iterable[Step]:
        # "2м евра", "€3,5 милиона", "90 хиљада дин".
        yield (
            START + rf"({N})\s?[mMмМ](?=\s?(?:{MONEYS}|(?:евра|динара|долара)(?!\w)))",
            lambda m: self._scaled(m[1], "mil", governs(before(m))),
        )
        yield (
            rf"(?<![\w.,])({SIGNS})\s?({N})\s((?:милион|милијард|хиљад)(?:а|е|и|у)?)(?!\w)",
            lambda m: f"{self._counted(m[2], f' {m[3]}', '')} {m[3]} {PHRASES[MONEY[m[1]]][1]['G']}",
        )
        yield (
            rf"(?<=[аеиaeiнn] )({MONEYS})(?!\s?\d)",
            lambda m: (
                PHRASES[MONEY.get(m[1], "конвертибилна марка")][1]["G"]
                if re.search(wide(r"(?i)(?<!\w)(?:милион|милијард|хиљад)(?:а|е|и|у)? $"), before(m))
                else None
            ),
        )
        yield START + rf"({N})[eе](?=[/\s.,!?)]|$)", lambda m: self._some(m[1], "евро", governs(before(m)))
        yield (
            r"(?<=\s)(?:мес|мјес)\.",
            lambda m: (
                "месечно" if re.search(rf"\d\s?(?:{MONEYS}|[eе]|евра|динара|evra|dinara)\.? $", before(m)) else None
            ),
        )
        big = rf"(?:\s?({BIGS}))?"
        yield (
            rf"(?<![\w.,])([-−])?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                self._amount(m, m[3], m[4], m[5], MONEY[m[2]], m[6])
                if not (re.search(r"\d\s?$", before(m)) and m[2] in "€$£") and not re.search(r"\d $", before(m))
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<=\d[xXхХ×]))({N})(?:,[-–=]+)?(?:\s?{MONEYS})?(?:{DASH}({N})(?:,[-–=]+)?)?{big}\s?({MONEYS}){STOP_SIGN}{PERS}{STOP_SIGN}",
            self._priced,
        )
        yield r"(?<=\d),[-–=]+(?=\s|$)", lambda _: ""
        yield r"(?<!\w)€(?!\w)", lambda _: "евра"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "долара"
        yield r"(?<=\s)(?:РСД|RSD)(?!\w)", lambda _: "динара"
        yield (
            rf"(?<=[{LOW}])\s?/\s?({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}" if re.search(r"(?:динара?|евра|dinara?|evra|цена|cena|din|дин)$", before(m)) else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        # The number of a document: "05-123/2024".
        yield (
            START + r"\d+(?:[-/]\d+){2,}" + END,
            lambda m: (
                "".join(
                    {"-": ", ", "/": " кроз "}.get(part) or self._number(part) for part in re.findall(r"\d+|[-/]", m[0])
                )
                if "/" in m[0] and "-" in m[0]
                else None
            ),
        )
        yield START + r"1/2[ -]?финал(е|а|у|ом)(?!\w)", lambda m: f"полуфинал{m[1]}"
        yield (
            START + r"1/(4|8|16|32)[ -]?(финал\w*)",
            lambda m: {"4": "четврт", "8": "осмина ", "16": "шеснаестина ", "32": "тридесетдвојина "}[m[1]] + m[2],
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
            START + rf"({N})\s?/\s?(1[ .]?000|10[ .]?000|100[ .]?000|1[ .]000[ .]000)(?!\w|[.,]\d)",
            lambda m: f"{self._number(m[1])} на {self._number(m[2])}",
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d\d?)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} од {self._say(m[2])}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} са {self._say(m[2])}"
                if re.search(wide(r"(?i)(?:притис(?:ак|к)|(?<!\w)та(?!\w))\w*[^.!?\n]{0,25}$"), before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{self._say(m[1])} према {self._number(m[2])}" if RATIO.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)/(\d{2,4}) ?(GB|ГБ|TB)(?!\w)",
            lambda m: f"{self._say(m[1])}, {self._some(m[2], UNITS[m[3]])}",
        )
        # "Боинг 737-800".
        yield (
            r"(?<=(?:инг|bus|бас) )(\d{3})-(\d+)" + END,
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?i)(?:бо|bo|boe)[иi]н?n?[гg] $|(?:air|ер)(?:bus|бас) $", before(m))
                else None
            ),
        )
        # The floor and how many there are: "3/5 спрат".
        yield (
            START + r"(\d\d?)/(\d\d?)(?=\.?\s(?:спрат(?:у|а)?)(?!\w))",
            lambda m: (
                f"{self._nth(m[1], *(agrees(after(m).lstrip('.'), before(m)) or ('m', 'n')))} од {self._say(m[2])}"
            ),
        )
        yield r"(?<=[lLлЛ])\s?/\s?(?=100\s?(?:km|км))", lambda _: " на "
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield START + r"(\d)[.](\d)(?!\d|[.,]\d)", lambda m: self._score(m) if RESULT.search(before(m)) else None
        yield START + r"(\d{1,3})/(?=[IVX]+(?!\w))", lambda m: f"{self._say(m[1])}, "
        yield (
            r"(?<![\w.,:])(1\d),(1\d)(?=\s(?:год|god))",
            lambda m: f"{self._say(m[1])}, {self._say(m[2])}" if int(m[2]) == int(m[1]) + 1 else None,
        )
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%|\.\s?[a-zа-ш])",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or (SCORE.search(before(m)) and not follows(after(m))))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (int(m[1]) < 200 or SCORE.search(before(m)))
                else None
            ),
        )
        # "Број 35/2000", "2/2020-15".
        yield (
            START + rf"(\d+(?:/\d+)+)(?:\s?({UNIT}))?" + END,
            lambda m: (
                " кроз ".join(map(self._number, m[1].split("/"))) + (f" {PHRASES[UNITS[m[2]]][1]['G']}" if m[2] else "")
            ),
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "плус минус "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "око "
        yield (
            (
                rf"(?<=[\w)%€$]) ?([=÷≥≤≈])(?<![{LOW}]{{2}}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xXхХ*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "60x65", "3 x 4 m".
        yield (
            rf"(?<=\d)(?:\s?({UNIT}))?\s?[xXхХ×*]\s?(?=\d)",
            lambda m: f" {PHRASES[UNITS[m[1]]][1]['G']} пута " if m[1] else " пута ",
        )
        yield (
            START + rf"(\d+) ?[xXхХ×](?=\s[{LOW}(]|[^\w\s]|\s?$)",
            lambda m: (
                None  # "Са почетком од 21х".
                if m[0][-1] in "хХ" and 6 < int(m[1]) < 25 and ends("(?:од|у) ").search(before(m))
                else "једном"
                if m[1] == "1"
                else f"{self._say(m[1])} пута"
            ),
        )
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "више од "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "мање од "
        yield rf"(?<=\s)\+(?=\s\w)|(?<=[²³\d])\+(?=[{LOW}]{{3}})", lambda _: "плус"
        yield r"(?<=(?<![^\W_])[A-FАБВГД])\+(?!\w)", lambda _: " плус"
        yield r"[≥≤]\s?(?=\d)", lambda m: "најмање " if m[0][0] == "≥" else "највише "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals."""
        yield (
            rf"(?<![\w.])(?i:({longest_first(NUMBERED)}))\s?(?=\d|[A-ZА-Ш]{{1,4}}[ -]?\d)",
            lambda m: self._like(m[1], self._bent(NUMBERED[m[1].lower()], before(m))) + " ",
        )
        yield r"(?<!\w)#\s?(?=\d)", lambda _: "број "
        yield r"(?<![\w.])р\.\s?(?=(?:1[89]|20)\d\d(?!\d)|\d\d?\.\s?\d\d?\.)", lambda _: "рођен "
        yield (
            r"(?i)(?<=run )(\d+)\s?k(?!\w)|(?<![\w.,])(\d+)\s?[kк](?=\s(?:трк|run))",
            lambda m: self._some(m[1] or m[2], "километар"),
        )
        yield (
            START + r"([2-6])[gG](?!\w)(?=\s(?:мреж|интернет|технол|сигнал|телефон|антен|модем|рутер|репетитор))"
            r"|(?<![\w.,/-])([45])G(?!\w)",
            (lambda m: f"{self._say(m[1] or m[2])} ге"),
        )
        yield r"(?<!\w)([КкCc][ОоOo][ВвVv][ИиIi][ДдDd])\s?[-–]\s?19(?!\d)", lambda m: f"{m[1]} деветнаест"
        yield r"(?<!\w)(\d\d?)(?=to\d)|(?<=\dto)(\d\d?)(?=[A-Z]|(?!\w))", lambda m: f"{english(int(m[1] or m[2]))} "
        # A heading: "1.1 Преговори".
        yield (
            rf"(?m)^(\d\d?)\.(\d\d?)\.?(?=\s[{UP}])",
            lambda m: f"{self._say(m[1])} тачка {self._say(m[2])}",
        )
        yield START + r"(\d{0,3}\d0)['’]?s(?!\w)", lambda m: self._nth(m[1], "f", "g")
        yield (
            r"(?<![\w.])(макс|max|мин)\.?\s?(?=\d)",
            lambda m: (
                None if re.search(r"\d ?$", before(m)) else "минимално " if fold(m[1]) == "min" else "максимално "
            ),
        )
        yield START + r"([48])[KК](?!\w)", lambda m: f"{self._say(m[1])} ка"
        yield (
            START + r"(\d+)\s?[AА](?=\s(?:струј|осигурач|пуњач|адаптер))",
            lambda m: self._some(m[1], "ампер"),
        )
        yield START + r"([23])[DДd](?!\w)", lambda m: f"{self._say(m[1])} де"
        yield START + r"(\d{2,3})\s?[CСЦ](?!\w)" + STOP_SIGN, lambda m: self._some(m[1], "степен Целзијуса")
        # "III-2", "VIII/4", "5-2" are classes of a school.
        yield (
            r"(?<![\w-])([IVX]{1,4})\s?[-/]?\s?(\d\d?)(?![\w/-])",
            lambda m: (
                f"{self._nth(number, 'n', 'n')} {self._say(m[2])}"
                if roman(number := from_roman(m[1])) == m[1] and number < 9 and m[0][len(m[1])] in "-/"
                else None
            ),
        )
        yield (
            rf"(?<![\w.,/])([^\W\d_]{{1,14}})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-ZЀ-Я]{{1,3}}|[{LOW}])?(?!\w|-[{LOW}])(?!,\d)",
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d)(?!\w|[.,]\d)",
            lambda m: self._points(m[1]) if m[1].endswith(".0") or VERSION.search(before(m)) else None,
        )
        yield (
            (
                rf"(?<![\w.'’-])({ROMAN})\.?(?:({DASH}|\s(?:и|или|до)\s|,\s)({ROMAN})\.?)?(?:-?{ENDING})?"
                r"(?=\s([^\W\d_]+))"
            ),
            self._roman_noun,
        )
        yield rf"(?<![\w.'’&-])({ROMAN})(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|'')(?=\s?-?(\w*))",
            lambda m: (
                self._some(m[1], "инч")
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not re.search(r"(?:^|[\s(])(?:[\"”“„]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GTГТ][BБ])",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?({DASH}|\sдо\s)({N})(?:\s?({BIGS}){STOP_SIGN})?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield (
            START + r"(9[4-9]\d|10\d\d)\s?(?:mb|мб)(?!\w)",
            lambda m: (
                self._some(m[1], "милибар") if re.search(wide(r"(?i)притис\w+[^.!?]{0,20}$"), before(m)) else None
            ),
        )
        yield r"(?<=\d[xXхХ×] )(?:дн|дневн?)\.?(?!\w)", lambda _: "дневно"
        yield START + r"([2-5])-(?=\sиз\s|[.,]?\s*$)", lambda m: f"{self._say(m[1])} минус"
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} плус"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[{LOW}][/:])|(?<=[{LOW}]{{4}}-)|(?<=(?<!\w)[-−–+])|(?<=\d[xXхХ×])|(?<=[=/] ))"
                rf"({N})(?:\s?({BIGS}){STOP_SIGN})?\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "плус " if m[1] == "+" else "минус ",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}",
            lambda m: self._scaled(m[1], m[2], governs(before(m))),
        )
        # "5а", "12Б": a house or a class.
        yield (
            START + r"(\d{1,3})\s?-?([a-dA-DčČabvgABVGабвгдђАБВГДЂ])(?![\w.'’-])",
            lambda m: f"{self._say(m[1])} {m[2]}" if m[0][len(m[1])] != " " or COUNT_BEFORE.search(before(m)) else None,
        )
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[{LOW}][.,]))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])(?<![{LOW}]{{4}})(?:[-–—]|\s[-–—]\s)(?=\d+\s?(?:{UNIT}|{MONEYS}))", lambda _: " до "
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " тачка "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        # "Цена по кг", "колико км".
        yield (
            rf"(?<=\s)(?:{longest_first(DATA['alone'].split())})(?![\w/-])",
            lambda m: (
                PHRASES[UNITS[m[0]]][1]["l" if near[1] else "G"]
                if (
                    near := re.search(
                        wide(r"(?i)(?<!\w)(?:(по)|колико|неколико|пар|више|мање|хиљада|милиона|\d+\s?-?\s?т?ак) $"),
                        before(m),
                    )
                )
                else None
            ),
        )
        yield r"(?<=\s)%(?!\w)", lambda _: "процената"

    def _words(self) -> Iterable[Step]:
        yield r"(?<![\w.])(?i:(св))\.\s?(?=([^\W\d_]+))", self._saint
        # "Сл. гласнику", "Сл. листа".
        yield (
            r"(?<!\w)(?i:(с)л)\.\s?(?=(?:гласник|гл\.|лист)(а|у|ом)?(?!\w))",
            lambda m: self._like(m[1], f"службен{ {'a': 'ог', 'u': 'ом', 'om': 'им'}.get(fold(m[2] or ''), 'и') } "),
        )
        yield r"(?<!\w)(т(?:зв|\.\s?зв)\.)(?=\s?[„“\"]?([^\W\d_]+))", self._called
        yield (
            rf"(?<![\w.])(?i:({longest_first(TITLES)}))\s?(?=(?:[{UP}]\.\s?){{0,2}}[{UP}][{LOW}]|(?:{longest_first(TITLES)}|спец|сци|sci)(?!\w)|(?<=(?i:ул\.))\w|(?<=(?i:ул\.\s))\w)",
            lambda m: self._like(m[1], said) + " " if (said := self._title(m)) else None,
        )
        yield (
            rf"(?<![\w.])(?i:({longest_first(DESCRIBED)}))\s?(?=[{LOW}]{{4}}|парц\.)",
            lambda m: (
                # "Живи за рад.", "волим мед." end with a noun.
                None
                if (nouns := {"rad.": WORK, "med.": CARE, "kat.": PLOT}.get(fold(m[1]))) and not nouns.match(after(m))
                else self._described(m, DESCRIBED[m[1].lower()])
            ),
        )
        yield (
            rf"(?<![\w.])(?i:({longest_first(OF_NUMBER)}))\s?(?=бр(?:ој\w*)?(?!\w))",
            lambda m: self._described(m, OF_NUMBER[m[1].lower()]),
        )
        yield (
            rf"(?<![\w.@/&'’-])(?i:({longest_first(BENT)}))(?!\w)",
            lambda m: (
                None
                if fold(m[1]) in {"mat.", "prod."} and not governs(before(m))
                else self._like(m[1], self._bent(BENT[m[1].lower()], before(m)))
                + (
                    "."
                    if re.match(rf"\s*$|\s*\n|\s+[{UP}][{LOW}]", after(m)) and m[1][:2].lower() not in {"оп", "op"}
                    else ""
                )
            ),
        )
        yield (
            r"(?<!\w)[CЦ][GГ](?!\w)",
            lambda m: (
                "централно грејање" if HOUSE.search(before(m)[-60:] + after(m)) and not governs(before(m)) else None
            ),
        )
        yield rf"(?i)(?<![\w.@/&'’-]){by_first_letter(WORDS)}(?:(?<=\.)(?=\d)|(?![\w@&'’]|[-.]\w))", self._word

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "m", case: str = "n") -> str:
        """A count. Only a last "one" changes with the case, and "two" with the gender."""
        rest = int(digits)
        if rest >= 10**15:
            return self._spell(str(rest))
        parts: list[str] = []
        for size, name in SIZES:
            many, rest = divmod(rest, size)
            if many == 1:
                # "Хиљаду петсто" is said in all cases.
                parts.append({"хиљада": "хиљаду", "милијарда": "милијарду"}.get(name, name))
            elif many:
                kind, forms = PHRASES[name] if name in PHRASES else phrase(name)
                parts.append(f"{self._say(many, kind)} {forms['n' if is_one(many) else 'p' if is_few(many) else 'G']}")
        if rest or not parts:
            if rest >= 100:
                parts.append(HUNDREDS[rest // 100])
            small = rest % 100
            if small >= 20:
                parts.append(TENS[small // 10])
                small %= 10
            if small or not rest:
                word = UNDER_TWENTY[small]
                parts.append(ONE[gender][case] if small == 1 else "две" if small == 2 and gender == "f" else word)
        return " ".join(parts)

    def _nth(self, digits: str | int, gender: str = "m", case: str = "n") -> str:
        """An ordinal. Only its last word changes: "две хиљаде двадесет четврте"."""
        number = int(digits)
        if number % 1000 == 0 and number:
            thousands = number // 1000
            start, _, last = self._say(thousands).rpartition(" ")
            first, stem = (
                "" if thousands == 1 else f"{start} {'две' if last == 'два' else STEMS.get(last, last + 'о')}",
                "хиљадит",
            )
            if number % 10**6 == 0:
                first, stem = self._stem(str(number // 10**6)) if number > 10**6 else "", "милионит"
            return first.strip() + stem + ADJECTIVE[gender][case]
        start, space, last = self._say(number).rpartition(" ")
        stem = ORDINALS.get(last) or last + ("т" if last.endswith("сто") else "")
        ending = ADJECTIVE[gender][case]
        if stem == "трећ" and gender != "f" and ending[0] == "о":
            ending = "е" + ending[1:]
        return start + space + stem + ending

    def _nth_with(self, digits: str, ending: str) -> str:
        """An ordinal with the ending that is written: "og", "ih", "e"."""
        table = {
            fold(end): (gender, case) for gender in ("p", "n", "f", "m") for case, end in ADJECTIVE[gender].items()
        }
        table |= {"eg": ("m", "g"), "em": ("m", "l")}
        return self._nth(digits, *table[ending])

    def _stem(self, digits: str) -> str:
        """A number that grows together with the word after it: "двогодишњи", "двадесетпетогодишњи"."""
        start, _, last = self._say(digits).rpartition(" ")
        if last in {"сто", "хиљаду"}:
            return start.replace(" ", "") + {"сто": "сто", "хиљаду": "хиљадо"}[last]
        return start.replace(" ", "") + STEMS.get(last, last if last.endswith("о") else last + "о")

    def _spell(self, digits: str) -> str:
        return " ".join(UNDER_TWENTY[int(digit)] for digit in digits if digit.isdigit())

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

    def _number(self, written: str, gender: str = "m", case: str = "n") -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        whole, decimals = parse(written)
        if not decimals.strip("0"):
            return self._say(whole, gender, case)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        # "Један зарез две милијарде": what is after the comma goes with the noun.
        said = self._spell(decimals) if len(decimals) > 3 else self._say(decimals, gender, case)
        parts = said if len(decimals) > 3 else " ".join(["нула"] * zeros + [said])
        return f"{self._say(whole)} зарез {parts}"

    def _points(self, version: str) -> str:
        return " тачка ".join(self._say(part) for part in version.split("."))

    @staticmethod
    def _one_case(cases: str) -> str:
        """The case of a thing that is counted: "у 1 сат" and "на 1 дан" ask for the accusative."""
        return {"la": "a", "": "n"}.get(cases, cases[:1])

    def _some(self, written: str, lemma: str, cases: str = "") -> str:
        """A number and what it counts, in the right forms: "један километар", "две тоне", "5 евра"."""
        gender, forms = PHRASES.get(lemma) or phrase(lemma)
        whole, decimals = parse(written)
        if lemma == "одсто" and written == "100":
            return "сто посто"
        last = int(decimals) if decimals.strip("0") else whole
        case = "n" if lemma == "одсто" else self._one_case(cases)
        form = case if is_one(last) else "p" if is_few(last) else "G"
        return f"{self._number(written, gender, case)} {forms[form]}"

    def _scaled(self, written: str, big: str, cases: str = "") -> str:
        """A number with its thousands or millions: "50к", "2,5 мил."."""
        whole, decimals = parse(written)
        if BIG[big] == "хиљада" and not decimals and whole < 1000:
            return self._say(whole * 1000)
        if written == "1":
            return PHRASES[BIG[big]][1][self._one_case(cases)]
        return self._some(written, BIG[big], cases)

    # ---- dates and times ----

    def _month(self, name: str, case: str = "g") -> tuple[str, str]:
        """A month as it is said, and its case."""
        low = name.lower().rstrip(".")
        if low in MONTH_WORDS:
            return name, MONTH_WORDS[low][1]
        return self._like(name, MONTH_FORMS[SHORT_MONTHS[low] - 1][case]), case

    @staticmethod
    def _day(name: str, case: str) -> str:
        forms = DAYS.get(name.lower()) or WHOLE_DAYS.get(name.lower())
        return name if forms is None else Rules._like(name, forms[case])

    @staticmethod
    def _stop(m: re.Match[str], dot: str | None) -> str:
        """The full stop, if the one that was read with a place also ends the sentence."""
        if not dot:
            return ""
        if re.match(r"[\"“”»']*[ \t]*(?:$|\n)", m.string[m.end() :][:20]):
            return "."
        if not re.match(rf"[\"“”»']*\s+[\"„“«(–-]*\s?[{UP}]", after(m)):
            return ""
        # "У 2015. Србија је" goes on, and so does "Од 1.5.2020. Београд".
        lead = letters(re.split(r"[.!?:]\s|\n", before(m))[-1])
        starts = fold(lead[0]) if lead else ""
        goes_on = starts in PREPOSITIONS or starts.startswith(("godin", "let", "ljet"))
        goes_on |= starts in GOES_ON
        return "" if not lead or (len(lead) < 3 and goes_on) else "."

    @staticmethod
    def _year_word(m: re.Match[str], at: int) -> str:
        """The word after a year with its space; a short "г." is said in full."""
        return f" {m[at]}" if m[at] else " године" if re.search(r"\d\.?\s?(?:г|g)(?:од|od)?\.?$", m[0]) else ""

    @staticmethod
    def _year_case(ending: str) -> str:
        return {"а": "n", "a": "n", "е": "g", "e": "g", "и": "l", "i": "l", "у": "a", "u": "a"}[ending]

    def _date(
        self, day: str, month: str, year: str | None = None, m: re.Match[str] | None = None, at: int = 0
    ) -> str | None:
        """A date in figures. `at` is the group with the stop after the year; the word and its stop follow it."""
        if not is_date(day, month):
            return None
        # "Данас је 24.12.", but "рођен је 24.12.".
        case = "n" if m and TODAY.search(before(m)) else "g"
        said = f"{self._nth(day, 'm', case)} {MONTH_FORMS[int(month) - 1][case]}"
        if year:
            said += f" {self._nth(full_year(year), 'f', 'g')}"
        if m and at:
            word = self._year_word(m, at + 1)
            said += word + self._stop(m, m[at + 2] or (None if word else m[at]))
        return said

    def _named_date(self, day: str, month: str, year: str | None, word: str | None) -> str:
        name, case = self._month(month)
        said = f"{self._nth(day, 'm', case)} {name}"
        return said + (f" {self._nth(year, 'f', 'g')}" if year else "") + (f" {word.strip()}" if year and word else "")

    def _short_date(self, m: re.Match[str]) -> str | None:
        """A day and a month: "15.5.", "05.08 и", "у среду 3.4."."""
        ahead, text = before(m), after(m)
        zero = m[2][0] == "0"
        if (
            not is_date(m[1], m[2])
            or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK}|%)", text)
            or any(sign.search(ahead) for sign in (VERSION, RATED, COUNT_BEFORE))
            or (not ahead.rpartition("\n")[2].strip() and re.match(rf"\s[{UP}]", text))
        ):
            return None
        if TIME_AHEAD.search(ahead) or (not m[3] and " " in m[0]):
            return None
        if not m[3]:
            if not (zero and len(m[1]) == 2) and not (ON_DAY.search(ahead) and (zero or governs(ahead) != "g")):
                return None
            if not zero and follows(text):
                return None
        said = self._date(m[1], m[2], None, m)
        return said and said + self._stop(m, m[3])

    def _slashed_date(self, m: re.Match[str]) -> str | None:
        sure = int(m[2]) > 2 and m[0] not in {"1/3", "2/3", "1/4", "3/4"} and not COUNT_BEFORE.search(before(m))
        return self._date(m[1], m[2]) if sure and ON_DAY.search(before(m)) else None

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, joint, last, last_month, last_year = m.groups()[:7]
        if not is_date(day, month or "1") or (year and not month):
            return None
        end = self._date(last, last_month, last_year, m, 8)
        first = self._date(day, month, year) if month else self._nth(day, "m", "g")
        return end and f"{first}{joint if joint.strip().isalpha() else ' до '}{end}"

    def _days(self, m: re.Match[str]) -> str | None:
        """Days of one month in figures: "14 и 15.10."."""
        days, joint, last, month = m.groups()
        ahead = before(m)
        first = re.findall(r"\d+", days)
        if (
            not all(is_date(day, month) for day in (*first, last))
            or int(first[-1]) >= int(last)
            or any(sign.search(ahead) for sign in (VERSION, RATED, COUNT_BEFORE, SCORE))
        ):
            return None
        said = ", ".join(self._nth(day, "m", "g") for day in first)
        joint = joint if joint.strip().isalpha() else " до "
        return f"{said}{joint}{self._date(last, month)}{self._stop(m, '.')}"

    def _years(self, m: re.Match[str]) -> str | None:
        """Two years: "2014-2019. године", "2020/2021. годину", "2015. и 2016."."""
        first, joint, last, dot, word, _ = m.groups()
        sign = joint.strip()
        if COUNT_BEFORE.search(before(m)) or (sign == "/" and (int(first) + 1) % 100 != int(last) % 100):
            return None
        if len(last) == 2 and (sign.isalpha() or (sign != "/" and int(last) <= int(first[2:]))):
            return None
        said = self._year_word(m, 5)
        dotted = re.match(r"\d{4}\.", m[0])
        if sign.isalpha() and not (said or dotted or IN_YEAR.search(before(m))):
            return None
        if not said and not dot and not dotted and not self._ends_year(after(m)):
            return None
        cases = governs(before(m))
        season = int(last) % 100 == (int(first) + 1) % 100 and (sign == "/" or SEASON.search(before(m)))
        # "На крају сезоне 2018/2019".
        noun = ends(r"(?:сезон|годин)([аеиоу])м? ").search(before(m))
        case = {"e": "g", "u": "a", "i": "l"}.get(fold(noun[1]), "n") if noun else "n"
        if season and not word and (not dot or SEASON.search(before(m))) and not sign.isalpha():
            last = last[2 * (len(last) == 4) :]
            return f"{self._nth(first, 'f', case)}, {self._nth(last, 'f', case)}{self._stop(m, dot)}"
        case = self._year_case(word[-1]) if word and word[-1] in "аеиуaeiu" else self._year_only(before(m), cases)
        if sign in {"/", "и", "i", "или", "ili"}:
            last = last[2:] if sign == "/" and last[2:] > "00" else last
            joint = ", " if sign == "/" else joint
        else:
            joint = " до "
            case = "g"
        end = self._stop(m, m[6] or (None if said else dot))
        return f"{self._nth(first, 'f', case)}{joint}{self._nth(last, 'f', case)}{said}{end}"

    def _century(self, m: re.Match[str]) -> str:
        case = {"la": "l", "": "n"}.get(cases := governs(before(m)), cases[:1])
        number = m[1] if m[1].isdigit() else from_roman(m[1].replace("Х", "X"))
        return f"{self._nth(number, 'm', case)} {noun_forms('век', 'm')[case]}{self._stop(m, m[2])}"

    def _centuries(self, m: re.Match[str]) -> str:
        case = {"la": "l", "": "n"}.get(cases := governs(before(m)), cases[:1])
        first, last = (
            self._nth(way if way.isdigit() else from_roman(way.replace("Х", "X")), "m", case) for way in (m[1], m[3])
        )
        joint = m[2] if m[2].strip().isalpha() else " до "
        return f"{first}{joint}{last} {noun_forms('век', 'm')[case]}{self._stop(m, m[4])}"

    @staticmethod
    def _year_only(ahead: str, cases: str) -> str:
        """The case of a year that stands without its word."""
        if cases == "la":
            onto = ends("(?:односу|(?:са|с) (?:1\\d|20)\\d\\d\\.?) на ")
            return "a" if onto.search(ahead) else "l"
        if cases == "ig":
            return "g"
        return cases[:1] or ("n" if ahead.endswith("(") else "g")

    def _year_with_word(self, m: re.Match[str]) -> str | None:
        """Places like "2021. године", "у 2020. г.", but "пре 2000 година" is a count."""
        word, cases = m[3], governs(before(m))
        # "2. год. студија" is the second year.
        if not word and int(m[1]) < 13:
            return None
        if not word:
            case = self._year_only(before(m), cases)
            said = {"n": "година", "g": "године", "d": "години", "l": "години", "a": "годину", "i": "годином"}[case]
            return f"{self._nth(m[1], 'f', case)} {said}{self._stop(m, m[4])}"
        case = self._year_case(word[-1])
        if case == "n" and not m[2] and (cases == "g" or m[1][-2:] == "00" or not "1900" < m[1] < "2036"):
            return None
        return f"{self._nth(m[1], 'f', case)} {word}"

    def _year_with_dot(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if COUNT_BEFORE.search(ahead) or not ("1700" < m[1] < "2100" or (IN_YEAR.search(ahead) and m[1][-2:] != "00")):
            return None
        return self._nth(m[1], "f", self._year_only(ahead, governs(ahead))) + self._stop(m, ".")

    def _bare_year(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if not "1000" < m[1] < "2100" or COUNT_BEFORE.search(ahead):
            return None
        # "Срећну 2023, и", "предстојећу 2023, али".
        if m[1] > "1900" and (coming := COMING.search(ahead)) and not re.match(r" \w", after(m)):
            return self._nth(m[1], "f", {"a": "n", "e": "g", "u": "a"}.get(fold(coming[1]), "l"))
        if ahead.endswith("(") and re.match(r"\)|,", after(m)) and m[1] > "1500":
            return self._nth(m[1], "f", "n")
        if "1900" < m[1] < "2036" and (verb := YEAR_VERB.match(after(m))):
            # "2023. је била тешка", "а 2015 сам се оженио".
            if re.search(r"(?:^|[.!?,\n]\s*)$", ahead):
                return self._nth(m[1], "f", "n" if verb[1] else "g")
            if ends("(?:а|али) ").search(ahead):
                return self._nth(m[1], "f", "g")
        # "Избори у Србији 2019" at the end.
        if (
            "1990" < m[1] < "2036"
            and not after(m).strip()
            and re.search(rf"(?<!\w)[уu] [{UP}][{LOW}]{{3,}}[уиuiјj] $", ahead)
        ):
            return self._nth(m[1], "f", "g")
        # "За 1500" and "до 2000" are mostly counts.
        if not TIME_AHEAD.search(ahead) and (m[1][-2:] == "00" or not "1800" < m[1] < "2036"):
            return None
        if not IN_YEAR.search(ahead) or not self._ends_year(after(m)):
            return None
        return self._nth(m[1], "f", self._year_only(ahead, governs(ahead)))

    @staticmethod
    def _ends_year(text: str) -> bool:
        """Whether what follows a number is no noun that it could count."""
        word = re.match(r"\s([^\W\d_]+)", text)
        if not word:
            return not re.match(r"\s?[+*x×%]", text)
        if re.match(rf"\s(?:{UNIT}|{MONEYS}|{BIGS})", text):
            return False
        return fold(word[1]) in STOP or word[1][0].isupper() or fold(word[1])[-1] not in "aih"

    def _verses(self, chapter: str, verses: str) -> str:
        """Verses of the Bible: "12:4,5" and "12:12-23"."""
        rows = [
            " до ".join(self._say(verse) for verse in re.findall(r"\d+", row)) for row in re.split(r"\s?,\s?", verses)
        ]
        return f"{self._say(chapter)}, " + " и ".join(filter(None, [", ".join(rows[:-1]), rows[-1]]))

    @staticmethod
    def _clock_noun(written: str | None) -> str:
        """People write "сати" or "часова", and a short "h" is "часова"."""
        return "сат" if written and fold(written).startswith("sat") else "час"

    def _clock(self, hour: str, minutes: str | None, noun: str = "", cases: str = "") -> str:
        """A time of the day: with the word for the hours if there is one in the text or if the hour is full."""
        hour = str(int(hour))
        if not minutes or minutes == "00":
            return self._some(hour, noun or "час", cases)
        if noun:
            return f"{self._some(hour, noun, cases)} и {self._some(str(int(minutes)), 'минут', cases)}"
        return f"{self._say(hour)} и {self._say(minutes)}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, word, joint, last, last_sign, last_minutes, last_word = m.groups()
        marked = word or last_word or re.search(r"[hHчčх]\.?$", m[0])
        colon = ":" in {sign, last_sign}
        ahead = before(m)
        if not marked and not colon and not (minutes and last_minutes and AT.search(ahead)):
            return None
        if joint.strip() in {"и", "i"} and not (minutes and last_minutes):
            return None
        if colon and not marked and SCORE.search(ahead) and not AT.search(ahead):
            return None
        # "2-3 сата" is how long something takes, and the word there is right as it is.
        if last_word and not minutes and not last_minutes:
            return None
        noun = self._clock_noun(last_word or word) if marked else ""
        cases = governs(ahead)
        start = self._say(int(first)) if minutes in {None, "00"} else self._clock(first, minutes, "", cases)
        joint = joint if joint.strip().isalpha() else " до "
        return start + joint + self._clock(last, last_minutes, noun, "g" if joint == " до " and cases == "g" else "")

    # ---- what the steps say ----

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[:1].upper() + said[1:] if written[:1].isupper() else said

    def _bent(self, lemma: str, ahead: str) -> str:
        """A short form in the case that the word before it asks for: "под бр." is "под бројем"."""
        cases = "a" if ends(r"поз(?:ив\w*|\.)\s?на ").search(ahead) else governs(ahead)
        if lemma == "рачун" and cases == "la":
            cases = "a"
        return PHRASES[lemma][1][cases[:1] or "n"]

    def _title(self, m: re.Match[str]) -> str | None:
        # "И др." is "and others", "Mr" is English.
        if m[1] == "Mr" or (m[1].endswith(".") and fold(m[1]) == "dr." and re.search(r"(?<!\w)[иi] $", before(m))):
            return None
        lemma = TITLES[m[1].lower()]
        # "Г. К. Петровић" may have three names.
        if lemma == "господин" and re.match(rf"[{UP}]\.", after(m)):
            return None
        cases = governs(before(m))
        # "У Улици др Ф. Туђмана", "говор др М. Петровића".
        if lemma in {"доктор", "професор"} and re.match(
            wide(rf"(?:[{UP}]\.\s?)+[{UP}][{LOW}]+(?:ић|ов|ев|ан)а(?!\w)"), after(m)
        ):
            cases = "g"
        return TITLE_FORMS[lemma]["l" if cases == "la" else cases[:1] or "n"]

    def _ending(self, m: re.Match[str]) -> str:
        ending = re.sub("^[^aeiou]+", "", fold(m[2]))
        return self._nth_with(m[1], ending)

    def _group(self, m: re.Match[str]) -> str | None:
        """Places like "20-ак" about twenty, "2-оје" a mixed group, "3-ица" men, "5-ица" a mark at school."""
        number, kind = int(m[1]), fold(m[2])
        if kind.endswith("ak"):
            said = "стотину" if number == 100 else self._say(number)
            return (
                ("стотинак" if number == 100 else f"{said}ак")
                if number in {*range(10, 20), *range(20, 101, 10)}
                else None
            )
        if kind in {"oro", "ero", "oje", "je"}:
            return self._children(number)
        stem, ending = re.fullmatch(r"(\w*?[ck])(\w+)", kind).groups()
        ending = {"a": "а", "e": "е", "i": "и", "u": "у", "om": "ом"}[ending]
        if stem == "k" or (stem == "ic" and number in {1, *range(5, 11)}):
            return MARK_NAMES[number][:-1] + ending if 1 <= number <= 10 else None
        if number in {2, 3, 4}:
            return f"{ {2: 'двојиц', 3: 'тројиц', 4: 'четвориц'}[number] }{ending}"
        return f"{self._children(number)[:-1]}иц{ending}" if 4 < number < 100 else None

    def _children(self, number: int) -> str:
        """The numbers that go with "деца": "двоје", "дванаесторо", "двадесет петоро"."""
        if number % 100 in range(10, 21):
            return f"{self._say(number)}оро"
        if number % 10 < 2:
            return self._say(number)
        start = self._say(number - number % 10) if number > 9 else ""
        return f"{start} {CHILDREN[number % 10]}".strip()

    def _dotted(self, m: re.Match[str]) -> Said:
        """A number with a stop: an ordinal ahead of a noun, or the end of a sentence."""
        ahead, word, low = before(m), m[3], fold(m[3])
        line_start = not re.search(r"\S", ahead.rpartition("\n")[2])
        if COUNT_BEFORE.search(ahead) and word.lower() not in MONTH_WORDS:
            return self._say(m[1]) if word[0].islower() or low.startswith(LAWS) else None
        if word[0].isdigit():
            return None
        if low in {fold(book) for book in DATA["books"].split()}:
            return self._nth(m[1], "f", "n") + ("" if m[2] else " ")
        if (
            word[0].isupper()
            and not (ORDINAL_CAPITAL.match(word) and not line_start)
            and not self._names_event(ahead, word)
            and not (low in INDEX and not m[2])
            # "ПУТИН 5. ПУТ МЕЂУ СРБИМА".
            and not (low in INDEX and re.fullmatch(rf"[{UP}]{{3,}}", word) and re.search(rf"[{UP}]{{3,}} $", ahead))
        ):
            return None
        if line_start and (low not in INDEX or word[0].isupper()):
            return None
        rest = m.string[m.end() :][:60]
        found = agrees(rest if m[2] else f" {rest}", ahead)
        if not found:
            cases = governs(ahead)
            found = (
                ("f", self._year_only(ahead, cases))
                if len(m[1]) == 4
                else ("f" if SHE.search(ahead) else "m", self._one_case(cases))
            )
        if len(m[1]) < 5 and re.match(
            wide(rf"\s?(?:(?:до|и|[-–])\s?{YEAR}(?!\d)|п\.\s?н|пре нов|прије нов|н\.\s?е)"), rest
        ):
            found = "f", self._year_only(ahead, governs(ahead))
        elif re.match(r"\s?[uу] \d", rest):
            # "Из 8. у 9. недељу": the noun has the case of the second number.
            found = found[0], self._one_case(governs(ahead))
        return self._nth(m[1], *found) + ("" if m[2] else " ")

    @staticmethod
    def _names_event(ahead: str, word: str) -> bool:
        """Whether a stop before a capital is of an ordinal: "на 10. Сајму", "овогодишњем 25. Интерферу"."""
        if fold(word).startswith(EVENTS):
            return True
        if len(word) < 4 or fold(word) in STOP or not fold(word).endswith("u"):
            return False
        return bool(ends(r"(?:на|о|\w{3,}(?:ом|ем)) ").search(ahead))

    def _ordinal_range(self, m: re.Match[str]) -> str | None:
        ahead, low = before(m), fold(m[3])
        if not {low, *follows(f" {after(m).lstrip()}")[:2]} & INDEX.keys() or low in STOP:
            return None
        if COUNT_BEFORE.search(ahead) or int(m[1]) >= int(m[2]):
            return None
        row = agrees(f" {after(m).lstrip()}", ahead)
        if not row:
            return None
        start = "од " if row[1] == "g" and not PREPOSITIONS.keys() & set(map(fold, letters(ahead)[-2:])) else ""
        return f"{start}{self._nth(m[1], *row)} до {self._nth(m[2], *row)}"

    def _ordered(self, m: re.Match[str]) -> str:
        """The noun of an ordinal: "у 5. раз." is "у петом разреду"."""
        ahead = re.sub(r"(?:\d+\.?(?:\s?[-–]\s?|\sи\s|\si\s))?(?:\d+\.|[IVX]+)$", "", before(m))
        return f" {self._bent(ORDERED[m[1].lower()], ahead)}" + ("." if re.match(r"\s*(?:$|\n)", after(m)) else "")

    def _described(self, m: re.Match[str], stem: str) -> str:
        """A short adjective agrees with its noun: "рад. данима", "сер. бр."."""
        gender, case = agrees(" " + after(m), before(m)) or ("m", "n")
        many = {"n": "и", "g": "их", "a": "е"}.get(case, "им")
        return self._like(m[1], stem + (many if gender == "p" else ADJECTIVE[gender][case])) + " "

    def _priced(self, m: re.Match[str]) -> str | None:
        name = m[4]
        if name not in MONEY:
            if m[5] in {"h", "ч", "х", "č", "сат", "sat"} or not (
                m[3] or re.search(r"[.,]\d\d$", m[1]) or MARKS.search(before(m)) or m[5]
            ):
                return None
            return self._amount(m, m[1], m[2], m[3], "конвертибилна марка", m[5])
        return self._amount(m, m[1], m[2], m[3], MONEY[name], m[5])

    def _amount(
        self, m: re.Match[str], first: str, last: str | None, big: str | None, lemma: str, per: str | None
    ) -> str:
        minus = "минус " if m[0][0] in "-−" else ""
        per = f" {PER[per]}" if per else ""
        cases = governs(before(m))
        gender, forms = PHRASES[lemma]
        start = f"{self._number(first, gender)} до " if last else ""
        written = last or first
        if big:
            return f"{minus}{start}{self._scaled(written, big, cases)} {forms['G']}{per}"
        return f"{minus}{start}{self._some(written, lemma, cases)}{per}"

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        if "/" in m[0] and (first >= last or COUNT_BEFORE.search(before(m)) or re.search(r"\d ?$", before(m))):
            return None
        if RATED.search(before(m)) and last in {5, 10}:
            return None
        words = follows(after(m))
        if words and not unit and "/" in m[0] and pick(INDEX.get(words[0], [("m", "g")]), "")[1] not in "gn":
            return None
        if words and words[0].startswith("sprat"):
            return None
        gender, forms = PHRASES[UNITS[unit]] if unit else (ending_of_two(after(m)), None)
        thing = f" {forms['g']}" if forms else ""
        if first == 1 and last == 2:
            if whole:
                return f"{self._say(whole, gender)} и по" + (
                    f" {forms['p' if is_few(int(whole)) else 'G']}" if forms else ""
                )
            return f"пола{thing}"
        part = PARTS.get(last) or f"{self._say(last)}ина"
        said = f"једна {part}" if first == 1 else f"{self._say(first, 'f')} {part[:-1]}{'е' if first < 5 else 'а'}"
        return f"{self._say(whole)} и {said}{thing}" if whole else said + thing

    def _score(self, m: re.Match[str]) -> str:
        parts = [part for part in m.groups() if part]
        return (" према " if max(map(int, parts)) > 10 else " ").join(map(self._say, parts))

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "А4", "Е-195", "Ан-26", "Б92", "МП3"."""
        name, _, digits, second, decimals, letter = m.groups()
        if (fold(name) in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        # "Мала-6м".
        if m[2] and letter in UNITS and name.islower() and len(name) > 3:
            return None
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" тачка {self._number(decimals)}"
        return f"{name} {number}" + (f" {letter}" if letter else "")

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        first, joint, last, word = m[1].replace("Х", "X"), m[2], (m[3] or "").replace("Х", "X"), m[4]
        if roman(from_roman(first)) != first or (last and roman(from_roman(last)) != last):
            return None
        if KINGS.get(fold((letters(before(m)) or [""])[-1])):
            return None
        low, text = fold(word), after(m)
        sure = low in INDEX or re.fullmatch(r"\w+(?:sk|ck|n|vn)(?:i|og|om|a|e|u|oj|o|im|ih)", low)
        # "VI ste" is a pronoun, "I" may be the word "и".
        if (
            not sure
            or low in STOP
            or (first == "I" and re.match(r"(?i)(?:дан данас|dan danas)", m[4] + text))
            # "Отворено је. I zimi radimo."
            or (
                first == "I"
                and re.search(r"[\w!?]\.?[.!?] $", before(m))
                and ("m", "n") not in (rows := INDEX.get(low, []))
                and ("f", "n") not in rows
            )
            or (first in {"I", "V", "VI", "X"} and low not in INDEX and not re.search("(?:sk|ck)", low))
        ):
            return None
        row = agrees(text, before(m)) or ("m", "n")
        said = self._nth(from_roman(first), *row)
        if last:
            joint = joint if joint.strip().isalpha() or joint[0] == "," else " до "
            said += joint + self._nth(from_roman(last), *row)
        return self._like("А" if first == "II" and low.startswith("svetsk") else "а", said)

    def _roman(self, m: re.Match[str]) -> str | None:
        digits = m[1].replace("Х", "X")
        number = from_roman(digits)
        if roman(number) != digits:
            return None
        ahead = before(m)
        last = fold((letters(ahead) or [""])[-1]) if ahead.endswith(" ") else ""
        if rows := KINGS.get(last):
            gender, case = pick(rows, governs(ahead[: ahead.rstrip().rfind(" ") + 1]))
            return self._like("А", self._nth(number, gender, case))
        # "Краљ Идрис I", a name that is in no list.
        if titled := RULER.search(ahead):
            row = pick(INDEX.get(fold(titled[1])) or guess(fold(titled[1])), governs(ahead[: titled.start()]))
            return self._like("А", self._nth(number, *row))
        if last in INDEX and last not in STOP and (len(digits) > 1 or last in {"deo", "razred", "faza", "grupa"}):
            if COUNT_BEFORE.search(ahead):
                return self._say(number)
            return self._nth(number, *pick(INDEX[last], ""))
        return None if len(digits) < 2 or digits == "VI" else self._say(number)

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, _, last, big, unit, per = m.groups()
        if first_unit and not unit:
            return None
        cases, text = governs(before(m)), after(m)
        if unit:
            lemma = UNITS[unit]
            gender = PHRASES[lemma][0]
            if lemma == "година" and re.fullmatch(YEAR, last):
                return None
            end = f"{self._scaled(last, big)} {PHRASES[lemma][1]['G']}" if big else self._some(last, lemma, cases)
        elif big:
            gender = PHRASES[BIG[big]][0] if len(first) < 4 else "m"
            end = self._scaled(last, big, cases)
        else:
            gender = ending_of_two(text)
            end = self._counted(last, text, before(m))
        # "1-2 недеље" is mostly an object: "једну до две недеље".
        if first == "1" and gender == "f":
            start = ONE["f"]["g" if cases == "g" else "a"]
        elif re.match(r"\s(?:деце|дјеце|dece|djece)(?!\w)", text) and first.isdigit() and int(first) < 100:
            start = self._children(int(first))
        else:
            start = self._number(first, gender, "g" if cases == "g" and (not unit or UNITS[unit] != "одсто") else "n")
        return f"{start} до {end}" + (f" {PER[per]}" if per else "")

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        lemma, cases = UNITS[unit], governs(before(m))
        if lemma == "година" and re.fullmatch(YEAR, written):
            return None
        if unit in {"с", "s"} and written.isdigit() and re.match(r"\s[^\W\d_]", after(m)):
            return None
        said = (
            f"{self._scaled(written, big, cases)} {PHRASES[lemma][1]['G']}"
            if big
            else self._some(written, lemma, cases)
        )
        return said + (f" {PER[per]}" if per else "")

    def _counted(self, written: str, text: str, ahead: str) -> str:
        """A number in the gender and case of the noun after it: "једну особу", "две жене", "двоје деце"."""
        whole, decimals = parse(written)
        words = follows(text)
        if decimals.strip("0") or re.fullmatch(r"0\d+", written):
            # "1,2 милијарде".
            return self._number(
                written, "f" if decimals[-1:] == "2" and ("f", "g") in INDEX.get("".join(words[:1]), []) else "m"
            )
        if (words and {"dece", "djece"} & set(words[:2]) and whole < 100) or (words[:1] == ["ljudi"] and 1 < whole < 5):
            return self._children(whole)
        if is_one(whole) and not COUNT_BEFORE.search(ahead):
            gender, case = agrees(text, ahead) or ("m", "n")
            # A word in the genitive with nothing that asks for it is no noun that goes with "one".
            if case not in "na" and gender != "ma" and not governs(ahead) and not words[0].endswith(("og", "eg", "im")):
                gender, case = "m", "n"
            return self._number(written, "m" if gender == "p" else gender, case)
        return self._number(written, ending_of_two(text) if whole % 10 == 2 else "m")

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it. "5 разред" has the form of one thing and so an ordinal: "пети разред"."""
        written, text, ahead = m[1], after(m), before(m)
        words = follows(text)
        if (
            written.isdigit()
            and words
            and re.fullmatch("vek(?:a|u|om)?|(?:razred|sprat)(?:u|om)?", words[0])
            and not (is_few(int(written)) and words[0] == "veka")
            and not re.match(r",\s?\d+\.", text)
            and not COUNT_BEFORE.search(ahead)
        ):
            return self._nth(written, *(agrees(text, ahead) or ("m", "n")))
        if (
            written.isdigit()
            and words
            and 1 < int(written) < 1000
            and not is_one(int(written))
            and not re.match(r",\s?\d+\.", text)
            and not COUNT_BEFORE.search(ahead)
        ):
            word = words[0]
            if word not in INDEX and len(words) > 1 and word.endswith(("ski", "nji", "om", "oj", "og")):
                word = words[1]
            # "14 секунди" may be many, and only "у", "на" and the like make it one.
            many = word.endswith("i") and ("f", "d") in INDEX.get(word, []) and not set("ld") & set(governs(ahead))
            if word in SINGLE and not many and (not is_few(int(written)) or word not in FEW):
                return self._nth(written, *(agrees(text, ahead) or ("m", "n")))
        return self._counted(written, text, ahead)

    @staticmethod
    def _saint(m: re.Match[str]) -> str:
        """Places like "Св. Сава", "храм Св. Саве", "црква Св. Петке"."""
        name = fold(m[2])
        women = {fold(word)[:-1] for word in DATA["female_saints"].split()}
        men = {fold(word)[:-1] for word in DATA["male_a"].split()}
        cases = governs(before(m))
        if name[:-1] in women:
            ending = {"a": "а", "e": "е", "i": "ој", "u": "у"}.get(name[-1], "а")
        elif name[:-1] in men:
            ending = {"a": "и", "e": "ог", "i": "ом", "u": "ог"}.get(name[-1], "и")
        else:
            ending = (
                "ог"
                if name.endswith(("a", "og"))
                else "ом"
                if name.endswith("u")
                else "им"
                if name.endswith("om")
                else "и"
            )
        if name.endswith(("ih", "ama", "ima")):
            ending = "их" if name.endswith("ih") else "им"
        if cases == "g" and ending == "а":
            ending = "ог"
        return Rules._like(m[1], f"свет{ending}") + " "

    @staticmethod
    def _called(m: re.Match[str]) -> str:
        """Places like "Тзв." goes with the noun after it."""
        gender, case = agrees(" " + after(m).lstrip(' „“"'), before(m)) or ("m", "n")
        return f"такозван{ADJECTIVE[gender][case]}"

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written)
        if not said and written[1:].islower():
            said = WORDS.get(written.lower())
        if said is None:
            return None
        ends_here = (written[-1] == "." and re.match(r"\s*(?:$|\n)", after(m))) or (
            written in ENDERS and re.match(rf"[“\")]*\s+[{UP}„]", after(m))
        )
        return self._like(written, said) + ("." if ends_here else "")
