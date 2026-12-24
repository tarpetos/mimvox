"""Belarusian: numbers in six cases and three genders, picked by the word before them and the noun after them."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
# Nominative, genitive, dative, accusative, instrumental, locative.
CASES = "ngdail"
VOWELS = "аеёіоуыэюя"


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def spread(table: dict) -> dict:
    """One entry for each spelling of a short form. "_" stands for a space inside a spelling."""
    return {word.replace("_", " "): value for spellings, value in table.items() for word in spellings.split()}


# ---- the forms of words ----


def adjective(stem: str, *, stressed: bool = False) -> dict[str, str]:
    """The forms by gender and case: "mg" is the genitive of the masculine."""
    soft = stem == "трэц"
    i = "і" if soft or stem[-1] in "гкх" else "ы"
    o, e, a = ("яг", "яе", "яя") if soft else ("ог", "ое", "ая") if stressed else ("аг", "ае", "ая")
    o_ = "ой" if stressed else "яй" if soft else "ай"
    himself, him = f"{stem}{o}а", f"{stem}{o[0]}му"
    many = "ія" if i == "і" else "ыя"
    rows = {
        "m": [stem + i, himself, him, stem + i, f"{stem}{i}м", f"{stem}{i}м"],
        "n": [stem + e, himself, him, stem + e, f"{stem}{i}м", f"{stem}{i}м"],
        "f": [stem + a, stem + o_, stem + o_, stem + ("юю" if soft else "ую"), stem + o_, stem + o_],
        "p": [stem + many, f"{stem}{i}х", f"{stem}{i}м", stem + many, f"{stem}{i}мі", f"{stem}{i}х"],
    }
    return {gender + case: form for gender, row in rows.items() for case, form in zip(CASES, row, strict=True)}


SOFTER = {"к": "ц", "г": "з", "х": "с", "т": "ц", "д": "дз"}


def softened(stem: str) -> str:
    """The dative and the locative: "хвіліне", "капейцы", "секундзе", "меры"."""
    said = stem[:-1] + SOFTER.get(stem[-1], stem[-1])
    return said + ("ы" if stem[-1] in "кржчшц" else "е")


class Word(NamedTuple):
    """The forms of a noun by number and case ("pg" is the genitive of many), the likeliest one first."""

    lemma: str
    gender: str
    forms: dict[str, list[str]]
    person: bool = False

    def form(self, key: str) -> str:
        return self.forms[key][0]


def decline(kind: str, entry: str) -> Word:
    """The forms of a noun. An entry is "word:stem/genitive of many", a star says that the endings are stressed."""
    word, _, zero = entry.partition("/")
    word, _, stem = word.partition(":")
    kind, person = kind.removeprefix("p"), kind[0] == "p"
    kind, word = kind + "*" * word.endswith("*"), word.rstrip("*")
    stem = stem or (word[:-1] if kind in {"f", "fs", "n", "ns"} else word.rstrip("ь"))
    if kind[:2] == "ms" and stem[-1] in "жчшцр":
        kind = "m"
    elif kind == "m" and stem[-1] in VOWELS:
        # "Музей", "пакой".
        kind = "mj"
    forms = {}
    keys = [number + case for number in "sp" for case in CASES]
    for key, endings in zip(keys, DATA["paradigms"][kind].split("|"), strict=True):
        said = []
        for ending in endings.split():
            if ending == "~" and (kind == "f" or stem[-1] != "к"):
                said.append(softened(stem))
            elif ending in {"=", "0"}:
                said.append(word if ending == "=" else zero or stem)
            elif ending != "~":
                said.append(stem + ending)
        if key == "pg" and zero and zero not in said:
            said.insert(0, zero)
        forms[key] = [harder(form) for form in said]
    return Word(word, kind[0], forms, person)


def harder(form: str) -> str:
    """Such as "Кнігі", not "кнігы", and "ночы", not "ночі"."""
    form = re.sub("(?<=[гкх])ы$", "і", form)
    return re.sub("(?<=[жчшр])(?:і$|ю$|я(?=[мх]))", lambda m: {"і": "ы", "ю": "у", "я": "а"}[m[0]], form)


def irregular(lemma: str) -> Word:
    """A noun with the forms that the list gives. The forms of a regular noun stay where the list has none."""
    own = dict(DATA["irregular"][lemma])
    gender = own.pop("g")
    known = WORDS_BY_LEMMA.get(lemma)
    forms = dict(known.forms) if known else {}
    forms |= {key: value.split() for key, value in own.items()}
    if "pn" in own:
        forms["pa"] = forms["pn"]
    return Word(lemma, gender, forms, bool(known and known.person))


WORDS_BY_LEMMA: dict[str, Word] = {}
for kind_, entries_ in DATA["nouns"].items():
    for entry_ in entries_.split():
        word_ = decline(kind_, entry_)
        WORDS_BY_LEMMA[word_.lemma] = word_
for lemma_ in DATA["irregular"]:
    WORDS_BY_LEMMA[lemma_] = irregular(lemma_)
# A form with the nouns and the cases that it can be.
NOUNS: dict[str, list[tuple[Word, set[str]]]] = {}
for word_ in WORDS_BY_LEMMA.values():
    keys_: dict[str, set[str]] = {}
    for key_, forms_ in word_.forms.items():
        for form_ in forms_:
            keys_.setdefault(form_, set()).add(key_)
    for form_, found_ in keys_.items():
        NOUNS.setdefault(form_, []).append((word_, found_))


class Name(NamedTuple):
    """What stands after a number for a short form: "км²", "$"."""

    word: Word
    adjective: dict[str, str] | None = None
    tail: str = ""

    def form(self, key: str) -> str:
        said = self.word.form(key)
        if self.adjective:
            said = f"{self.adjective[('p' if key[0] == 'p' else self.word.gender) + key[1]]} {said}"
        return said + self.tail


def name_of(row: list[str]) -> Name:
    stem, noun, tail = row
    kind, _, entry = noun.partition(" ")
    if kind == "x":
        word = WORDS_BY_LEMMA[entry]
    elif kind == "a":
        forms = adjective(entry)
        cases = {f"s{c}": [forms[f"m{c}"]] for c in CASES} | {f"p{c}": [forms[f"p{c}"]] for c in CASES}
        word = Word(entry, "m", cases)
    else:
        word = decline(kind, entry)
    return Name(word, adjective(stem) if stem else None, tail)


UNITS = {short: name_of(row) for short, row in spread(DATA["units"]).items()}
MONEY = {short: name_of(row) for short, row in spread(DATA["money"]).items()}
CENTS = {
    name: Name(decline("f", "капейка/капеек") if cent == "капейка" else decline("m", cent))
    for name, cent in DATA["cents"].items()
}
BIG = spread(DATA["big"])
PER = spread(DATA["per"])
PER_TIME = set(DATA["per_time"].split())
SIZES = [
    (10**12, decline("m", "трыльён")),
    (10**9, decline("m", "мільярд")),
    (10**6, decline("m", "мільён")),
    (1000, decline("f", "тысяча/тысяч")),
]
YEAR_WORD_FORMS = WORDS_BY_LEMMA["год"]
PART_CASES = {"частка": "n", "часткі": "g", "частцы": "l", "частку": "a", "часткай": "i"}
YEAR_WORD_FORMS.forms["pg"] = ["гадоў", "год"]
SHORT_ORDERED = {
    short: WORDS_BY_LEMMA[lemma]
    for short, lemma in {"кл": "клас", "ст": "стагоддзе", "пад": "пад'езд", "пав": "паверх", "эт": "паверх"}.items()
}

# ---- the forms of numbers ----

CARDINALS = {
    int(number): {gender: forms.split() for gender, forms in rows.items()} for number, rows in DATA["cardinals"].items()
}
ORDINAL_STEMS = {int(number): stem for number, stem in DATA["ordinals"].items()}
# Ahead of a word that the number grows together with: "пяцігадовы".
JOINED = {int(number): stem for number, stem in DATA["joined"].items()}
ORDINALS = {number: adjective(stem, stressed=number in {2, 40}) for number, stem in ORDINAL_STEMS.items()}
WHOLE = adjective("цэл")
PARTS = {1: adjective("дзясят"), 2: adjective("сот"), 3: adjective("тысячн")}


def plural(number: int) -> str:
    """Such as "one", "few" or "many": 21 год, 22 гады, 25 гадоў."""
    if number % 100 in range(11, 15) or number % 10 not in range(1, 5):
        return "many"
    return "one" if number % 10 == 1 else "few"


def counted(number: int, case: str) -> str:
    """The number and the case of a noun after a count."""
    kind = plural(number)
    if number and number % 1000 == 0:
        return "pg"
    if kind == "one":
        return f"s{case}"
    return ("pn" if kind == "few" else "pg") if case in "na" else f"p{case}"


def count(number: int, case: str = "n", gender: str = "m") -> str:
    """A cardinal number. All its parts change: "двухсот пяцідзесяці"."""
    at = CASES.index(case)
    out = []
    rest = number
    for size, name in SIZES:
        many, rest = divmod(rest, size)
        if many == 1 and size == 1000:
            out.append(name.form(f"s{case}"))
        elif many:
            out += [count(many, case, name.gender), name.form(counted(many, case))]
    if rest or not out:
        parts = (
            [rest // 100 * 100, rest % 100]
            if rest % 100 < 20
            else [rest // 100 * 100, rest % 100 // 10 * 10, rest % 10]
        )
        for part in [part for part in parts if part] or [0]:
            table = CARDINALS[part]
            out.append(table.get(gender, table["m"])[at])
    return " ".join(out)


def joined(number: int) -> str:
    """The beginning of a word: "дваццаціпяці" of "дваццаціпяцігадовы"."""
    if number >= 1000:
        many, rest = divmod(number, 1000)
        return ("" if many == 1 else joined(many)) + "тысяча" + joined(rest)
    rest = number % 100
    parts = [number - rest, rest] if rest < 20 else [number - rest, rest // 10 * 10, rest % 10]
    said = "".join(JOINED[part] for part in parts)
    # "Стогадовы", but "стапяцідзесяцігадовы" is "стопяцідзесяцігадовы".
    return re.sub("^ста", "сто", said)


def nth(number: int, case: str = "n", gender: str = "m") -> str:
    """An ordinal: only its last part changes."""
    for size, stem in ((10**9, "мільярдн"), (10**6, "мільённ"), (1000, "тысячн")):
        if number >= size and number % size == 0 and number // size < 1000:
            many = number // size
            return ("" if many == 1 else joined(many)) + adjective(stem)[gender + case]
    rest = number % 100
    last = (number % 1000 or number) if not rest else rest if rest < 20 or rest % 10 == 0 else rest % 10
    if not number:
        return adjective("нуляв", stressed=True)[gender + case]
    said = ORDINALS[last][gender + case]
    return f"{count(number - last)} {said}" if number > last else said


# ---- patterns ----

N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
JOIN = r"(?:\s?[-–—−]\s?|,\s|\s(?:і|й|або|ці|ды|альбо)\s)"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[а-яёіўa-z\d(,;:/)+–—-]))?"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°º‰])|(?![\w²³]|-\w|\.[^\W\d_]|/[^\W\d_]|\.?\s?лыж))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or name.isupper() or name == 'Br')})"
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[€$£])(?=[А-ЯЁІЎA-Z](?:[а-яёіў]|\s))|(?![\w]|-[^\W\d_]))"
BIGS = rf"(?:{longest_first(BIG)})(?!\w)"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?!\w)|\s(?:у|ў|за)\s(гадз|мес|сек|сут|хв)(?!\w))?"
MONTHS = {form: number for number, row in enumerate(DATA["months"], 1) for form in " ".join(row).split()}
MONTHS |= dict(
    zip(DATA["more_months"].split(), [5, 5, 5, *range(1, 5), *range(5, 13), 9, 9, 5, 12, 12, 12], strict=True)
)
OWN_GENITIVE = {"травень": "траўня", "сьнежань": "сьнежня"}
GENITIVE_MONTHS = [row[1] for row in DATA["months"]]
NOMINATIVE_MONTHS = {row[0] for row in DATA["months"]}
LONG_MONTHS = [form for form in MONTHS if len(form) > 5 or form in {"мая", "маі", "май", "люты", "марта"}]
SHORT_MONTHS = [form for row in DATA["months"] for form in row[3].split()]
MONTH = (
    rf"(?:(?i:{longest_first([*LONG_MONTHS, 'июня', 'июля', 'траўня'])})(?!\w)"
    rf"|(?i:{longest_first(SHORT_MONTHS)})(?!\w)\.?)"
)
YEAR = r"(?:1\d|20)\d\d"
YEARS = {"год": "", "года": "g", "году": "g", "годзе": "l", "годам": "i", "гады": "n", "гадоў": "g", "гадах": "l"}
YEARS |= {"гадам": "d", "гадамі": "i", "г": "", "гг": "", "годом": "i", "годы": "n"}
YEAR_WORD = rf"(?:\s?(?:({longest_first(word for word in YEARS if len(word) > 2)})(?!\w)|(гг|г)(?!\w)\.?))"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
DAYS = DATA["days"]
FULL_DAYS = r"панядзел\w+|аўтор\w+|серад[аыу]|чацв\w+|пятніц\w+|субот\w+|нядзел\w+"
GOVERN: dict[str, str] = {}
for cases_, words_ in DATA["govern"].items():
    for item_ in words_.split():
        own_ = item_.partition(":")
        GOVERN[own_[0]] = own_[2] or cases_
SKIPPED = set(DATA["skipped"].replace(":x", "").split()) - set(GOVERN)
LABELS = set(DATA["labels"].split())
LABEL = re.compile(rf"(?:{DATA['label_stems'].replace(' ', '|')})\w{{0,3}}$")
STOP = set(DATA["stop"].split())
ORDERED, MEASURED = set(DATA["ordered"].split()), set(DATA["measured"].split())
WORDS = DATA["words"]
ENDERS = set(DATA["enders"])
COMPOUND = re.compile(rf"(?:{DATA['compounds'].replace(' ', '|')})\w*")


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind].split())})(?!\w){rest}$")


SCORE = near("score", r"[^.!?\n]{0,30}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:на|па|№|нумар|для|наш|мой)\b[^\w\n]{0,3}){0,2}")
CLOCK = near("clock", r"[^.!?\n]{0,25}")
RATIO = near("ratio", r"[^.!?\n]{0,15}")
SHIFT = near("shift", r"[^.!?\n\d]{0,20}")
AGE = near("age", r"[,:]? (?:ад |да |у )?")
TOWN = re.compile(
    r"(?:(?!Варшава)[А-ЯЁІЎ][а-яёіў]*(?:ска|цка|ава|ёва|ева|эста|еля|ыра)|Оршы|Ліды|Рэчыцы|Вілейкі|Масквы)(?!\w)"
)
PAGES = re.compile(r"(?i)(?:\d{4}\.? ?[—–-] ?|(?:аб['’]?ём(?:ам)?|рэферат\w*|кніг\w*|курсав\w+|дыплом\w*) )$")
PRICED = re.compile(r"\d\s?(?:руб|р\.|BYN)[^!?\n]{0,40} (?:па|за|—|–|-) $")
PAY = near("pay", r"[^.!?\n\d]{0,20}")
# "Прадстаўнікі 20 краін", "кіраўнікамі МЗС 47 краін".
OFFICE = re.compile(rf"(?i:(?<!\w)(?:{DATA['office'].replace(' ', '|')})\w*) (?:[А-ЯЁІЎ]{{2,6}} )?$")
# "Рэалізацыю 28 праграм", "прыбыццё 20 000 чалавек".
DOING = re.compile(rf"(?i)(?<!\w)(?:{DATA['doing'].replace(' ', '|')})\w* $")
SPANS = {"год", "гадоў", "дзён", "гадзін", "хвілін", "месяцаў", "тыдняў", "секунд"}
VERSION = near("version", r"[ :.]{0,2}")
CLOCK_AFTER = re.compile(r"\s?(?:раніцы|вечара|ночы|дня|утра|вечера|гадз|уваход|пачат|сустр|збор)")
SITES = r"by|com|net|org|info|eu|ru|ua|io|edu|gov|бел|pl|me|tv|pdf|docx?|xlsx?|jpe?g|png|mp[34]|zip"
ADJECTIVE = re.compile(
    r"\w+(?:ых|іх|ыя|ія|ымі|імі|ага|яга|ога|аму|яму|ому|ая|яя|ую|юю|ае|яе|ое|ым|ім|ай|ой|яй|[нкв]ы|[гкх]і)"
)
ADJECTIVE_CASES = {"х": "gl", "я": "na", "мі": "i", "м": "dil"}
# Latin letters that look like Cyrillic ones, and the other way round, in Roman numbers.
ROMAN_LETTERS = str.maketrans("ІХ", "IX")
ROMAN = r"[IVXІХ]+"
BOOKS = re.compile(
    r"(?:Мц\.|Мац(?:вея|в?\.)|Мк\.|Марка|Лук[аі]|Лк\.|Ян(?:а|\.)|Ін\.|Дз(?:еі|\.)|Рым(?:лянаў|\.)|Кар(?:ынфянаў|\.)|Пс(?:алом|\.)"
    r"|Быц(?:цё|\.)|Іс(?:аі|\.)|Адкр(?:ыццё|\.)|Мф\.|Мтф\.) (?:[\d:,;\s–-]*[;,] ?)?$"
)
SUMS = (
    dict.fromkeys("-−–", "мінус")
    | dict.fromkeys("xXхХ×*", "на")
    | dict.fromkeys("÷/:", "падзяліць на")
    | {"+": "плюс", "=": "роўна", "≈": "прыблізна", ">": "больш за", "<": "менш за"}
    | {"≥": "больш або роўна", "≤": "менш або роўна"}
)
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
# What an ordinal has after its hyphen: the genders and cases, the likeliest first.
ENDINGS = {ending: cases for cases, endings in DATA["endings"].items() for ending in endings.split()}
ENGLISH = {key: words.split() for key, words in DATA["english"].items()}

EVENT = r"\s(?:фінал|матч|канцэрт|сустрэч|сход|спектакл|паказ|пачына|пачн|будзе|гуля|старт|урок|заняткі)"
ENGLISH_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# What long numbers belong to, and where a day of the month stands: "заплаціць да 25.".
NUMBERED_LONG = re.compile(
    r"(?i)(?<!\w)(?:дагавор|дамов|рахун|заказ|замов|карт|поліс|накладн|квітанц)\w*:? (?:(?:№|нумар\w*):? ?)?$"
)
DEADLINE = re.compile(
    r"(?i)(?<!\w)(?:тэрмін|заплац|аплац|плац|заяўк|здаць|здайце|вярнуць|не пазней|даслаць|дасылайце|рэгістрац)"
    r"[^.!?\n]{0,40}(?<!\w)(?<!\d )да $"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 70]


def like(written: str, said: str) -> str:
    return said[:1].upper() + said[1:] if written[:1].isupper() else said


def smooth(said: str) -> str:
    """Such as "Два кіламетры ў гадзіну": "у" after a vowel."""
    return re.sub(rf"(?<=[{VOWELS}]) у (?=\w)", " ў ", said)


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|[.,]000|,\d00)", digits):
        digits = re.sub("[.,]", "", digits)
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals if decimals.strip("0") else ""


# ---- what is around a number ----


def governing(text: str) -> str:
    """The cases that the words before a number ask for, the likeliest first. Empty when nothing tells."""
    clause = re.split(r"[.!?;:(«„\n](?=\s|$)|[(«„\n]", text)[-1]
    # "Ад 5 да 10", "у 5 і 6 класах": the numbers of a row have one case.
    for _ in range(4):
        shorter = re.sub(
            r"(?:^|(?<=\s))[-−+]?\d[\d.,:]*(?:-[а-яёіў]{1,3})?(?:\s?[-–—]\s?|,\s|\s(?:і|й|або|ці|ды|альбо)\s)$",
            "",
            clause,
        )
        if shorter == clause:
            break
        clause = shorter
    words = re.findall(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*|\d+|[,%№#]", clause.lower())
    for word in reversed(words[-4:]):
        # "Цана складзе 20 000", but "у складзе 5 чалавек".
        if word == "складзе" and not re.search(r"(?:^|\W)[уў] складзе ", clause.lower()):
            return "av"
        if word in GOVERN:
            return GOVERN[word]
        if word in SKIPPED:
            continue
        # "Апошнія 5 гадоў", "працягу апошніх 5 гадоў".
        if ADJECTIVE.fullmatch(word) and re.match(r"апошн|наступн|перш|бліжэйш|гэт|астатн|мінул", word):
            cases = (
                next(cases for ending, cases in ADJECTIVE_CASES.items() if word.endswith(ending))
                if word[-1] in "хяім"
                else ""
            )
            if cases and word[-1] in "хі":
                return cases
            continue
        if word in {"сваіх", "маіх", "тваіх", "нашых", "вашых", "тых"}:
            return "gl"
        if word in {"гэтыя", "усе", "ўсе", "гэтых", "усіх", "ўсіх"}:
            return "gl" if word[-1] == "х" else "na"
        return ""
    return ""


def is_labelled(text: str) -> bool:
    """Whether the number is the name of the thing before it: "дом 5", "артыкулам 12"."""
    found = re.search(r"([^\W\d_]+|№|#)[.]?\s?$", text)
    return bool(found) and (found[1].lower() in LABELS or bool(LABEL.fullmatch(found[1].lower())))


class After(NamedTuple):
    """The noun after a number and the number and cases that its form can be."""

    word: str
    gender: str
    keys: set[str]
    known: Word | None = None
    # Whether another number stands before the noun: "5 і 6 класы".
    row: bool = False

    @property
    def is_ordered(self) -> bool:
        return bool(self.known) and self.known.lemma in ORDERED


# The ends of nouns that are in no list: the gender and what the form can be.
ENDS = [(end, *row) for row in DATA["ends"] for end in row.pop(0).split()]
ADJECTIVE_KEYS = {"ых": "pg pl", "іх": "pg pl", "ыя": "pn pa", "ія": "pn pa", "мі": "pi", "ым": "pd", "ім": "pd"}


def noun(text: str) -> After | None:
    """The noun after a number, past its adjectives and the other numbers of a row."""
    row = re.match(
        rf"(?:(?:\s?[«\"“]?[А-ЯЁІЎ][»\"”]?)?(?:{JOIN}|\s(?:і|або|ці|альбо)\s(?:у|ў|на)\s)\d[\d.,]*(?:-[а-яёіў]{{1,3}}|[А-ЯЁІЎ])?)+(?=\s)",
        text,
    )
    rest = text[row.end() :] if row else text
    # "9 «Б» клас".
    rest = re.sub(r"^\s?[«\"“]?[А-ЯЁІЎ][»\"”]?(?=\s)", "", rest)
    words = re.findall(r"\s([^\W\d_]+(?:[-'’][^\W\d_]+)*)", re.split(r"[^\w\s'’-]|\d|\s[-–]\s", rest)[0])
    last = None
    gender = ""
    for word in words[:4]:
        low = word.lower().replace("’", "'")
        # "Беларуска-фінляндскі".
        low = low.rsplit("-", 1)[-1] if ADJECTIVE.fullmatch(low.rsplit("-", 1)[-1]) else low
        if low in STOP or not re.match("[а-яёіў]", low):
            break
        if found := NOUNS.get(low):
            known, keys = max(found, key=lambda pair: len(pair[1] & {"pg", "pn"}))
            return After(low, known.gender, keys, known, bool(row))
        ending = low[-2:]
        # "Міжнародны фестываль": an adjective that looks like a noun of many.
        more = [other.lower() for other in words[words.index(word) + 1 :]]
        while len(more) > 1 and ADJECTIVE.fullmatch(more[0].rsplit("-", 1)[-1]) and more[0][-1] in "ыі":
            more.pop(0)
        after_it = NOUNS.get(more[0]) if more else None
        if low[-1] in "ыі" and ADJECTIVE.fullmatch(low) and after_it and any("sn" in keys for _, keys in after_it):
            continue
        if ADJECTIVE.fullmatch(low) and ending in ADJECTIVE_KEYS:
            if gender:
                break
            last = last or After(low, "m", set(ADJECTIVE_KEYS[ending].split()), None, bool(row))
            continue
        if ADJECTIVE.fullmatch(low) and low[-1] not in "ыі":
            gender = "f" if low[-1] in "яюй" else "n" if low[-1] == "е" else "m"
            continue
        if last and last.known is None and "pg" in last.keys and re.search(rf"[^{VOWELS}аўяўоў]$|[аяо]ў$|ей$", low):
            return After(low, "m", {"pg"}, None, bool(row))
        for end, gender_, options in ENDS:
            if low.endswith(end):
                keys = "pn" if last and "pn" in last.keys and "pn" in options else options
                return After(
                    low,
                    gender_ or ("f" if re.search(r"[кшж]кі$|[вдрлт]кі$", low) else "m"),
                    set(keys.split()),
                    None,
                    bool(row),
                )
        break
    return last or (After("", gender, set()) if gender else None)


def is_moved(m: re.Match[str]) -> bool:
    """Whether "from 13h to 14.30" is of the clock: "from 5.24 to 5.16" can be a price."""
    return bool(re.search(r"\d\s?[:г]", m[0])) or (min(int(m[2]), int(m[4])) > 6 and m[0][-1] in "05")


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._notes()
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._years()
        yield from self._sums()
        yield from self._times()
        yield from self._endings()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "арт. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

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
        yield (
            START + r"\d{6,}" + END,
            lambda m: (
                self._groups(m[0])
                if NUMBERED_LONG.search(before(m)) and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                else None
            ),
        )
        # "2,2,6,6-тэтраметыл".
        yield (
            START + r"(\d\d?(?:,\d\d?){2,})-(?=[а-яёіў]{4})",
            lambda m: ", ".join(count(int(part)) for part in m[1].split(",")) + "-",
        )
        # The dash of a list: "-20 красавіка".
        yield rf"(?m)^[-–—](?=\d\d?\s?{MONTH})", lambda m: m[0]
        # English lines: "June 29, 2015", "output of 18,000 tons".
        yield (
            rf"(?<!\w)({ENGLISH_MONTHS}) (\d\d?), ({YEAR})(?!\w|[.,]\d)",
            lambda m: f"{m[1]} {self._english(int(m[2]))}, {self._english(int(m[3]))}",
        )
        yield (
            r"(?<![\w.,:/-])\d{1,3},\d{3}(?![\w%]|[.,:/]\d|-\w)(?= [A-Za-z])",
            lambda m: (
                self._english(int(m[0].replace(",", "")))
                if not re.search("[Ѐ-ӿ]", around := f"{before(m)[-60:]} {after(m)[:60]}")
                and len(re.findall(r"[A-Za-z]{2,}", around)) > 3
                else None
            ),
        )
        yield r"(?<!\w)[хХxX](?=\d{1,2} (?:шт|штук\w*)(?!\w))", lambda _: "на "
        yield (
            START + rf"({N})\sжых\.",
            lambda m: f"{self._number(m[1])} жыхароў" + ("." if re.match(r"\s*$|\s+[А-ЯЁІЎ]", after(m)) else ""),
        )
        # "Мін. шырыня 3 см", but "мін. 5".
        yield (
            r"(?<![\w.])(?<!\d )([Мм]ін|[Мм]акс)\.\s?(?=([а-яёіўА-ЯЁІЎ][а-яёіў]{2,}))",
            lambda m: self._limit(m[1], m[2].lower()),
        )
        yield START + r"1(?= гадзіна (?:ночы|дня)(?!\w))", lambda _: "першая"
        yield START + r"(\d\d?) г (?=\d\d? хв(?!\w))", lambda m: f"{self._some(m[1], 'гадз', self._case(m, 'a'))} "
        yield r"(?<=\dл)\s?/\s?(?=100\s?км)|(?<=\d л)\s?/\s?(?=100\s?км)", lambda _: " на "
        # "Сезон 2018/2019".
        yield (
            rf"(?i)(?<!\w)((?:сезон|чэмпіянат|турнір|першынств|розыгрыш)\w* )({YEAR})/({YEAR}|\d\d)" + END,
            lambda m: (
                f"{m[1]}{nth(int(m[2]), 'g')} — {nth(int(m[2]) + 1, 'g')} года"
                if (int(m[2]) + 1) % 100 == int(m[3]) % 100
                else None
            ),
        )
        # "Пераносім з 13.00 на 14.30".
        yield (
            (
                rf"(?<!\w)([Зз]) {HOUR}(?:[.:]{MINUTES}|\s?гадз\.?) на {HOUR}(?:[.:]{MINUTES}|\s?гадз\.?)"
                rf"(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            lambda m: f"{m[1]} {self._hour(m[2], m[3], 'g')} на {self._hour(m[4], m[5], 'a')}" if is_moved(m) else None,
        )
        # "З 11.30 фінал".
        yield (
            rf"(?<=(?<!\w)[Зз] ){HOUR}\.(15|30|45)(?={EVENT})",
            lambda m: self._clock(m, m[1], m[2]) if int(m[1]) > 6 else None,
        )
        # "Заплаціць да 25.", "заяўкі да 15. Дзякуй".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH})[А-ЯЁІЎ])",
            lambda m: f"{nth(int(m[1]), 'g', 'n')}." if DEADLINE.search(before(m)) and 0 < int(m[1]) < 32 else None,
        )

    def prepare(self, text: str) -> str:
        """The text with "і" in the place of a Latin "i" that stands among Belarusian letters."""
        text = super().prepare(text)
        text = re.sub(r"(?<=[а-яёў’'])i|i(?=[а-яёў])|(?<=[а-яёіў] )i(?= [«а-яёўА-ЯЁЎ])", "і", text)
        # Hyphens that break no line.
        text = text.replace("\u2010", "-").replace("\u2011", "-")
        # "40'000" is "40 000".
        text = re.sub(r"(?<![\w'’.,])[1-9]\d{0,2}(?:['’]\d{3})+(?![\w'’])", lambda m: re.sub("['’]", " ", m[0]), text)
        return re.sub(r"(?<![A-Za-z])I(?=[а-яёў])", "І", text)

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "дваццаць чатыры на сем"
        # The mark at the end of an agency's report.
        yield r"(?<=[.!?»\"])\s?-0-(?=\s|$)", lambda _: ""
        yield (
            r"(?:(?<=\()|(?<=[,;] ))(н|нар|пам|†)\.?\s?([12]\d{3})(?:\s?г\.?)?(?=[),;])",
            lambda m: f"{'нарадзіўся ў' if m[1][0] == 'н' else 'памёр у'} {nth(int(m[2]), 'l')} годзе",
        )
        yield r"(?<!\w)([Нн])ар\.\s?(?=\d)", lambda m: like(m[1], "нарадзіўся ")
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (
                (self._english(int(m[0])) if m[0].isdigit() else m[0])
                if m[0][0] != "0" and self._is_english(m)
                else None
            ),
        )

        # "7, 5%", "50, 4 мільёна": a space too many.
        yield (
            START + r"(\d{1,3}), (\d)(?:\s?(%)|(?=\s(?:мільёна|мільярда|тысячы|працэнта)(?!\w)))",
            lambda m: (
                self._amount(f"{m[1]},{m[2]}", UNITS["%"], self._case(m)) if m[3] else self._number(f"{m[1]},{m[2]}")
            ),
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#?(?!\w)",
            lambda m: (
                " ".join(
                    {"*": "зорачка", "#": "рашотка"}.get(part) or self._spell(part)
                    for part in re.findall(r"\d+|[*#]", m[0])
                )
                if m[0][0] == "*" or m[0][-1] == "#"
                else None
            ),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+\s?|00(?=[1-9]))([1-9]\d{0,2}?)(?=375|[\s(-]|\d{10})[\s-]*((?:\(\d+\))?[\s-]*\d[\d\s-]{5,13}\d)(?!\w)",
            lambda m: f"плюс {self._spell(m[1])}, {self._groups(m[2])}",
        )
        yield (
            r"(?<![\w.,/+-])\+\s?(375)[\s-]*((?:\(\d+\))?[\s-]*\d[\d\s-]{5,13}\d)(?!\w)",
            lambda m: (
                f"плюс {self._spell(m[1])}, "
                + self._groups(re.sub(r"^(\d\d)(\d{3})(\d\d)(\d\d)$", r"\1 \2 \3 \4", m[2]))
            ),
        )
        yield (
            (
                r"(?<![\w.,/:+-])8?[ -]?\(?0\d{2,3}\)?[ -]{0,2}\d{1,3}(?:[ -]?\d\d){2,3}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:+-])375[ -]?\(?\d\d\)?(?:[ -]?\d){7}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:+-])\d\d\.\d{3} \d\d \d\d(?![\w.,])"
                r"|(?<![\w.,/:+-])\d{3}[ -]\d\d[ -]\d\d(?!\w|[.,/ -]\d)"
                r"|(?<![\w.,/:+-])\(\d{2,3}\)[ ]?\d{3}(?:[ -]?\d\d){2}(?!\w)"
            ),
            self._phone,
        )
        yield (
            START + r"\d+(?:[ -]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH}|{YEAR_WORD})", after(m))
                and not re.fullmatch(rf"{YEAR}(?:[-/]\d{{2,4}})?", m[0])
                else None
            ),
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dXХ])", lambda m: m[1] + self._groups(m[2])
        yield (
            r"(?<!\w)911(?!\w|[.,]\d)",
            lambda m: (
                self._spell(m[0])
                if re.search(r"(?i)(?:зван\w+|звон\w+|нумар\w*|служб\w+|выклік\w*|у|ў|на) $", before(m))
                else None
            ),
        )

    def _dates(self) -> Iterable[Step]:
        nth_ = r"(?:-?(?:га|го|ага|е|ае|му|м|ым|ого|ое)(?!\w))?"
        year = (
            rf"(?:,?\s?({YEAR})(?:-(?:га|го|ага|м|ым)(?!\w))?"
            rf"(?![%\d]|[.,/:-]\d|(?!гг?(?!\w)|год)[^\W\d_]){YEAR_WORD}?)?"
        )
        yield (
            rf"(?i)(?<![\w-])({longest_first(DAYS)}|{FULL_DAYS})\.?{DASH}({longest_first(DAYS)})(?!\w)" + STOP_SIGN,
            lambda m: (
                f"{like(m[1], 'з')} {self._day(m[1].lower(), 'g')} да {self._day(m[2].lower(), 'g')}"
                if m[1].lower() in DAYS and not governing(before(m))
                else f"{self._day(m[1], governing(before(m)))} да {self._day(m[2], 'g')}"
                if m[1].lower() in DAYS and re.search(r"(?i)(?<!\w)(?:з|ад) $", before(m))
                else f"{self._day(m[1], '')} — {self._day(m[2], '')}"
            ),
        )
        yield (
            rf"(?i)(?<![\w-])({longest_first(DAYS)})(?![\w-])(?:\.(?=\s*[а-яёіў\d(,;:/]))?",
            lambda m: (
                self._day(m[1], governing(before(m)))
                if m[1].lower() not in {"вс", "ат", "вт"} or re.search(r"(?i)(?:пн|сб|чт|вт),? $|^$", before(m)[-4:])
                else None
            ),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d)\2(\d\d)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m, m[4], m[3], m[1]),
        )
        # "01.07-15.07.2024", "05-07.04".
        yield (
            START
            + rf"(\d\d?)(?:([./])(\d\d?)(?:\2({YEAR}|\d\d))?)?\.?({DASH}|\s(?:да|па|і)\s)"
            + rf"(\d\d?)([./])(\d\d)(?:\7({YEAR}|\d\d))?(?!\w|[.,/:-]\d|\s?%)"
            + rf"{YEAR_WORD}?",
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)(?!(?!г(?:од\w*)?(?!\w))[^\W_]|[.,:/-]\d){YEAR_WORD}?",
            lambda m: None if len(m[4]) == 2 and VERSION.search(before(m)) else self._date(m, m[1], m[3], m[4], m[5]),
        )
        yield (START + r"(\d\d?)\.(0[1-9]|1[0-2])(\.)?(?![^\W_]|[.,:/-]\d|\s?[%°])", self._short_date)
        yield (
            START + r"(0[1-9]|[12]\d|3[01])/(0[1-9]|1[0-2])" + END,
            lambda m: (
                self._date(m, m[1], m[2])
                if re.search(r"(?i)(?<!\w)(?:да|з|ад|на|за|дата|дзень) $|^$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth_}\s?({MONTH}){year}(\s?[-–—]\s?|\s(?:да|па|і)\s)(\d\d?){nth_}\s?({MONTH}){year}",
            lambda m: (
                f"{nth(int(m[1]), 'g', 'n')} {self._month(m[2])}{self._of(m[3], m[4])}"
                f"{m[6] if m[6].strip().isalpha() else ' — '}"
                f"{nth(int(m[7]), 'a' if 'па' in m[6] else 'g', 'n')} {self._month(m[8])}{self._of(m[9], m[10])}"
                if 0 < int(m[1]) < 32 and 0 < int(m[7]) < 32
                else None
            ),
        )
        # "З 6 на 7 ліпеня", "11 або 12 снежня", "18 - 20 лістапада", "10, 11 і 12 мая".
        yield (
            START
            + rf"(\d\d?){nth_}"
            + rf"(?=(?:(?:\s?[-–—]\s?|,\s|\s(?:на|да|па|і|або|ці|й|ды|альбо)\s)\d\d?{nth_}){{1,4}}\s?{MONTH})",
            lambda m: nth(int(m[1]), self._day_case(m), "n") if 0 < int(m[1]) < 32 else None,
        )
        yield (
            rf"(?<![\w/])(?<!\d[.,:])(\d\d?){nth_}(?:\s?|-)({MONTH}){year}",
            lambda m: (
                self._ended(m, f"{nth(int(m[1]), self._day_case(m), 'n')} {self._month(m[2])}{self._of(m[3], m[4])}")
                if 0 < int(m[1]) < 32 and m[2].lower() not in {"маі", "май"}
                else None
            ),
        )
        # "У чэрвені 2019", "Верасень 2020 г.".
        yield (
            rf"(?<![\w-])((?i:{longest_first(LONG_MONTHS)}))(\s)({YEAR})(?:-(?:га|го|ага))?(?![\w%]|[.,/:-]\d){YEAR_WORD}?",
            lambda m: self._ended(m, f"{m[1]}{self._of(m[3], m[4])}"),
        )
        yield (
            START + rf"(0[1-9]|1[0-2])[./]({YEAR})" + END,
            lambda m: (
                f"{DATA['months'][int(m[1]) - 1][0]}{self._of(m[2])}"
                if not governing(before(m))
                else f"{GENITIVE_MONTHS[int(m[1]) - 1]}{self._of(m[2])}"
            ),
        )

    def _years(self) -> Iterable[Step]:
        ending = r"(?:-?(?:га|го|ага|м|ым|ы|і|х|ых|я|ыя|е|ай|й|ты|ці|ый)(?!\w))?"
        yield (
            START
            + rf"({YEAR}){ending}(\s?[-–—/]\s?|,\s|\s(?:і|й|або|да|па|на|ці)\s)"
            + rf"({YEAR}|\d\d){ending}(?![\w%]|[.,/:-]\d){YEAR_WORD}?",
            self._year_range,
        )
        yield (
            START + r"([12]\d{3})\s?г(?:\.\s?|\s|/)(н|в|нар|вып)(?!\w|\.\s?э)\.?",
            lambda m: self._ended(m, f"{nth(int(m[1]), 'g')} года {'нараджэння' if m[2][0] == 'н' else 'выпуску'}"),
        )
        yield (
            START + rf"(\d{{1,4}})(?:{DASH}(\d{{1,4}}))?\s?гг?\.?(?=\s(?:да\s)?н\.\s?э)",
            self._ancient,
        )
        yield (
            START + rf"(\d{{3,4}})(?:-(?:га|го|ага|м|ым|ы|і|ты|ый))?{YEAR_WORD}",
            lambda m: self._year(m, m[1], m[2]),
        )
        yield START + rf"({YEAR})(?![\w%°]|[.,/:]\d|\s?[-–—+]\s?\d|[-–—][^\W_])", self._bare_year
        yield (
            r"(?<=\()(\d{4}(?:, \d{4})*)(?=\))|(?<=\()(\d{4}) ?[-–—] ?(\d{4})(?=\))",
            lambda m: (
                ", ".join(nth(int(year)) for year in m[1].split(", ")) if m[1] and "1" <= m[1][0] <= "2" else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            r"(?<=[\w.] )(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: f"{count(int(m[1]))}, {self._row(m[2])}" if BOOKS.search(before(m)) else None,
        )
        yield (
            START
            + rf"(?:(з|са|ад)\s)?{HOUR}(?:([:.]|-(?=[03]0)){MINUTES})?(?:\s?(гадз|ч|г|гадзін\w?)(?!\w)\.?)?"
            + rf"({DASH}|\sда\s){HOUR}(?:([:.]|-(?=[03]0)){MINUTES})?"
            rf"(?![\w%]|[.,:/]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})(?<!гадз)(?<!ч))(?:\s?(гадзін\w?|гадз|ч)(?!\w){STOP_SIGN})?",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: ", ".join(
                self._some(part, unit, "n")
                for part, unit in zip(m.groups(), ("гадз", "хв", "сек"), strict=True)
                if int(part) or unit == "сек"
            ),
        )
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?)" + END,
            lambda m: f"{self._some(m[1], 'хв', 'n')} {self._amount(f'{int(m[2])},{m[3]}', UNITS['сек'], 'n')}",
        )
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        word = rf"(?:\s?(гадзін(?:ы|амі|ам|ах)?|гадз|ч|h)(?!\w){STOP_SIGN})?"
        yield (
            rf"{START}{HOUR}:{MINUTES}(?![^\W_]|[.,:/-]\d){word}",
            lambda m: (
                None
                if RATIO.search(before(m)) or (SCORE.search(before(m)) and governing(before(m)) == "")
                else self._clock(m, m[1], m[2])
            ),
        )
        yield (
            rf"{START}{HOUR}\.{MINUTES}(?![\w%°]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})){word}",
            lambda m: (
                self._clock(m, m[1], m[2])
                if not VERSION.search(before(m))
                and (
                    m[3]
                    or re.search(r"(?i)(?<!\w)(?:у|ў|а|пасля|каля|в) $", before(m))
                    or (m[2] == "00" and re.search(r"(?i)(?<!\w)(?:з|са|да|к|ля) $", before(m)))
                    or (
                        m[2][1] in "05"
                        and re.search(r"(?i)(?<!\w)(?:з|са|да|к|ля|на) $", before(m))
                        and CLOCK.search(before(m) + after(m)[:20])
                    )
                    or CLOCK_AFTER.match(after(m))
                    or re.search(r"(?i)(?:пачатак|пачатку|час|пачынаем|збор):? ?$", before(m))
                )
                else None
            ),
        )
        yield (
            rf"{START}{HOUR}-([03]0)(?![^\W_]|[.,:/-]\d)",
            lambda m: (
                self._clock(m, m[1], m[2])
                if re.search(r"(?i)(?<!\w)(?:у|ў|а|в|з|да|пасля|к) $", before(m)) and not noun(after(m))
                else None
            ),
        )
        yield (
            rf"{START}{HOUR}(?:-(?:й|ай|ой))?(?=\s(?:раніцы|вечара|ночы|дня|вечера|утра)(?!\w))",
            lambda m: (
                nth(int(m[1]), "l", "f")
                if re.search(r"(?i)(?<!\w)а $", before(m)) or "-" in m[0]
                else count(int(m[1]), self._case(m, "a"))
                if governing(before(m)) or not after(m).startswith(" ночы")
                else None
            ),
        )
        yield (
            rf"(?i)(?<!\w)(палове|палова|паў|чвэрць на) ({HOUR})(?:-(?:й|ай|ой|га))?(?![\w%]|[.,:/]\d)",
            lambda m: f"{m[1]} {nth(int(m[2]), 'a' if m[1][-1] == 'а' and m[1][0] in 'чЧ' else 'g', 'f')}",
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5-ы", "90-х", "2020-м", "3-х", "25-гадовы"."""
        yield (
            START + r"([1-9])(?:-?х)?[-\s]?(?:пак|к)\.?[-\s]?(кв-ра|кв-ру|кв-ры|кватэр\w*|кв(?!\w))" + STOP_SIGN,
            self._flat,
        )
        yield START + r"0,5\s?(?=стаўк)", lambda _: "паў"
        # "3 р. у дзень".
        yield (
            START + r"(\d)\s?р\.?(?=\s(?:у|ў|на)\s(?:дзень|тыдзень|суткі))",
            lambda m: f"{count(int(m[1]))} {WORDS_BY_LEMMA['раз'].form(counted(int(m[1]), 'n'))}",
        )
        yield (
            START
            + r"(\d+)(?:[.,](\d))?(?:\s?[-–]?\s?(?:ці|ти|мі|х|ох|ух))?(?:\s?[-–]\s?|\s?)("
            + COMPOUND.pattern
            + r")(?!\w)",
            self._compound,
        )
        yield (
            START + r"(\d+)(?:-(?:ці|ти|мі|х|ох|ух))?-([а-яёіў]{5,})(?!\w)",
            lambda m: (
                joined(int(m[1])) + m[2] if ADJECTIVE.fullmatch(m[2]) and int(m[1]) and m[2] not in NOUNS else None
            ),
        )
        yield START + r"(\d+)\s?[-–]\s?(\d+)-([а-яёіў]{4,})(?!\w)", self._two_compounds
        yield (
            START + r"(\d+)%-?([нв][а-яёіў]{1,3})(?!\w)|(?<![\w.,/-])(\d+)-ти\s?%",
            lambda m: f"{joined(int(m[1]))}працэнт{m[2]}" if m[1] else None,
        )
        # "20% зніжка" and "з 20% зніжкай".
        yield (
            START + r"(\d+) ?%(?=\s(?:зніжк|скідк|раствор|р-р|сметанков|перадаплат|гаранты)(\w*))",
            self._percent_word,
        )
        endings = longest_first(ENDINGS)
        yield (
            START + rf"(\d+)(?:-({endings}))?\s?[-–—]\s?(\d+)-({endings})(?!\w)",
            lambda m: self._ordinals([m[1], m[3]], m[4], m, "-" if len(m[1]) < 3 else " — "),
        )
        yield START + rf"(\d+)\s?[-–]\s?({endings})(?!\w)", lambda m: self._ordinals([m[1]], m[2], m, "")
        yield (
            START + r"(\d+)\s?-\s?(ці|ти|мі|ух|ох|юх|рох|вух|ма|мя|ум|ом|ро|е|ера|ёра|цю)(?!\w)",
            self._count_ending,
        )
        yield START + r"(\d+)(ы|ай|ая|га|ае|шы|ці|м|й|я|е|х|ю)(?=\s[а-яёіў]{3})", self._glued_ending

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            rf"(?<![\w.,])({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?(?:\s?({BIGS}){STOP_SIGN})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                self._sum(m, [m[2], m[3]], m[4], MONEY[m[1]], m[5] or m[6])
                if not re.search(r"\d\s?$", before(m))
                else None
            ),
        )
        yield (
            rf"{START}({N})(?:\s?{MONEYS}(?={DASH}{N}\s?{SIGNS}))?(?:{DASH}({N}))?{big}\s?({MONEYS}){STOP_SIGN}{PERS}{STOP_SIGN}(?:\s?(\d\d?)\s?(?:кап|к)(?!\w){STOP_SIGN})?",
            lambda m: self._sum(m, [m[1], m[2]], m[3], MONEY[m[4]], m[5] or m[6], m[7]),
        )
        # "11,90 рублёў".
        yield (
            START + r"(\d+[.,]\d\d)\s(руб(?=[лe])|дол|дал|еўр)[а-яёіў]+",
            lambda m: self._sum(m, [m[1]], None, MONEY[{"руб": "руб", "еўр": "€"}.get(m[2], "$")], None),
        )
        yield (
            rf"(?i)(?<=(?:\d|[€$.рбнпPN]) за )({longest_first(PER)})(?!\w){STOP_SIGN}",
            lambda m: PER.get(m[1]) if re.search(r"(?:\d|руб\.?|р\.?|кап\.?|BYN|[€$]) за $", before(m)) else None,
        )
        yield r"(?<!\w)€(?!\w)", lambda _: "еўра"
        yield r"(?<=\w — )\$(?=\.|,|$)", lambda _: "знак долара"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "долараў"
        yield r"(?i)(?<=\s)руб\.?(?=\s?[/.,;)]|\s|$)", lambda _: "рублёў"

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        yield (
            START + r"1/(2|4|8|16|32)(?:[ -]?(фінал\w*))",
            lambda m: (
                {"2": "паў", "4": "чвэрць"}.get(
                    m[1], f"{count(1, self._case(m), 'f')} {nth(int(m[1]), self._case(m), 'f')} "
                )
                + m[2]
            ),
        )
        yield (
            r"(?<!\w)(гр\.\s?|Гр\.\s?)?(?<![\d./-])(\d\d?)/(\d\d?)" + END,
            lambda m: (
                (like(m[1], "графік ") if m[1] else "") + f"{count(int(m[2]))} праз {count(int(m[3]), 'a')}"
                if m[1] or SHIFT.search(before(m))
                else None
            ),
        )
        # "5/9 эт."
        yield (
            START + r"(\d\d?)/(\d\d?)[\s-]?(?:эт|пав|паверх)(?!\w)" + STOP_SIGN,
            lambda m: f"{self._floor(m)} з {count(int(m[2]), 'g')}" if int(m[1]) else None,
        )
        yield START + r"([1-9]|10)/\1" + END, lambda m: f"{count(int(m[1]))} з {count(int(m[1]), 'g')}"
        yield (
            START + rf"(?:(\d+) )?([1-9])/([2-58]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d|\s?(?:пав|эт))",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{count(int(m[1]))} на {count(int(m[2]))}"
                if re.search(r"(?i)ціск\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|100)" + END,
            lambda m: (
                f"{self._number(m[1])} з {count(int(m[2]), 'g')}"
                if re.search(r"(?i)(?:адзнак|ацэнк|рэйтынг|бал)\w*[^.!?\n]{0,20}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{count(int(m[1]))} да {self._number(m[2], 'g')}" if RATIO.search(before(m)) else None,
        )
        yield START + r"(\d{1,3}):(\d{1,3})" + END, lambda m: f"{count(int(m[1]))} {count(int(m[2]))}"
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{count(int(m[1]))} {count(int(m[2]))}"
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and not (noun(after(m)) and int(m[1]) < int(m[2]))
                else None
            ),
        )
        yield (
            START + r"\d+(?:/\d+)+" + END,
            lambda m: " дроб ".join(count(int(part)) for part in m[0].split("/")) if len(m[0]) < 20 else None,
        )
        yield START + r"(\d+)/(?=\d+[а-яёіўa-z](?!\w))", lambda m: f"{count(int(m[1]))} дроб "

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "плюс-мінус "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "прыкладна "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈]) ?(?=[\w(-])|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            r"(?<=\d) ?([-−–xXхХ*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)",
            lambda m: f" {'памножыць на' if m[1] in 'xXхХ*×' else SUMS[m[1]]} ",
        )
        yield r"(?<=\d)\s?[xXхХ×*]\s?(?=\d)", lambda _: " на "
        yield (
            START + r"(\d+) ?[xXхХ×](?=\s[а-яёіў(]|[^\w\s-]|\s?$)",
            lambda m: f"{count(int(m[1]))} {WORDS_BY_LEMMA['раз'].form(counted(int(m[1]), 'n'))}",
        )
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "больш за "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "менш за "
        yield r"[≥≤]\s?(?=\d)", lambda m: "не менш за " if m[0][0] == "≥" else "не больш за "
        yield r"(?<=\s)\+(?=\s\w)|(?<=[а-яёіў.])\+(?=[а-яёіў]{3})", lambda _: "плюс"
        yield r"(?<=\.\.)[-−–+](?=\d)|(?<=…)[-−–+](?=\d)", lambda m: " плюс " if m[0] == "+" else " мінус "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals, short forms with a number."""
        yield (
            rf"(?<!\w)({ROMAN}|[1-4])\s?кв\.(?=\s?(?:20\d\d|г|$|,))",
            lambda m: (
                f"{nth(number, case := self._case(m))} {WORDS_BY_LEMMA['квартал'].form(f's{case}')}"
                if (number := int(m[1]) if m[1].isdigit() else sum(self._romans(m[1])))
                else None
            ),
        )
        # "Па ч. 1. арт. 340": the first part of the article.
        yield (
            r"(?<!\w)([Чч])\.\s?(\d\d?)\.?(?=\s?(?:арт|ст)\.|\sартыкул)",
            lambda m: like(
                m[1], f"{(part := self._short_form('f частка/частак', m))} {nth(int(m[2]), PART_CASES[part], 'f')}"
            ),
        )
        # "42г-340г".
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(кг|г|мг|мл|л|мм|см|м|км)\s?[-–—]\s?(\d+(?:[.,]\d+)?)\s?\2(?![\w²³])",
            lambda m: " — ".join(self._amount(part, UNITS[m[2]], self._case(m)) for part in (m[1], m[3])),
        )
        # "140 градусаў (60 С)".
        yield (
            START + r"(\d+)\s?[СC](?=\))",
            lambda m: (
                self._amount(m[1], UNITS["°C"], "n") if re.search(r"(?i)градус[^.!?\n]{0,30}\($", before(m)) else None
            ),
        )
        shorts = longest_first(DATA["number_shorts"].split())
        yield rf"(?<![\w.])((?i:{shorts}))\.\s?(?=\d|{ROMAN}(?!\w)|№)", self._short_noun
        yield rf"(?<!\w)((?i:{longest_first(['кв', 'арт', 'каб', 'стар', 'корп'])}))\s(?=\d)", self._short_noun
        yield (
            r"(?i)(?<=(?<!\w)[уў] )№(№)?\s?(?=\d)|(?<=(?<!\w)(?:па) )№(№)?\s?(?=\d)",
            lambda m: "нумарах " if m[1] or m[2] else "нумары ",
        )
        yield r"(?i)(?<=(?<!\w)(?:з|з) )№\s?(?=\d)|(?<=(?<!\w)(?:да|ад|са) )№\s?(?=\d)", lambda _: "нумара "
        yield r"(?i)(?<=(?<!\w)(?:пад) )№\s?(?=\d)|(?<=(?<!\w)(?:за) )№\s?(?=\d)", lambda _: "нумарам "
        yield r"№№\s?(?=\d)", lambda _: "нумары "
        yield r"№\s?(?=[\dA-ZА-Я])|(?<![\w&])#\s?(?=\d)", lambda _: "нумар "
        yield START + r"([2-6])[gG](?!\w)", lambda m: f"{count(int(m[1]))} джы"
        yield START + r"([23])([DДdд])(?![^\W\d_])", lambda m: f"{count(int(m[1]))} дэ"
        yield (
            START + r"([48])[KК](?!\w|\s?[а-яёіў$€])",
            lambda m: f"{count(int(m[1]))} ка" if not re.match(r"\.|-", after(m)) else None,
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[A-Za-z] )(\d+)-(\d+)(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{count(int(m[1]))} {count(int(m[2]))}"
                if re.search(r"(?<!\w)[A-Z][A-Za-z]+ $", before(m)) and not noun(after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+) па (\d+)\s?(кл|пав|эт|пад)(?![\w'’])" + STOP_SIGN,
            lambda m: f"{nth(int(m[1]), 'g')} па {nth(int(m[2]), 'a')} {SHORT_ORDERED[m[3]].form('sa')}",
        )
        # "9 кл.", "3 пав.", "19 ст.".
        yield (
            START
            + rf"(\d{{1,3}})(?:{DASH}(\d{{1,3}}))?(?:-?(?:м|га|ы|х))?\s?(кл|пав|ст|эт|пад)(?![\w'’]|\.?\s?л(?:\.|ыж))"
            + r"(?:\.(?=\s*[а-яёіў\d(,;:)«\"/–—-])|(\.))?",
            self._ordinal_short,
        )
        # "2 ст. лыжкі", "1/2 ч. лыжкі".
        yield (
            START + r"(\d+(?:[.,]\d)?)\s?(ст|ч)\.?\s?лыж\w+",
            lambda m: self._amount(m[1], UNITS[f"{m[2]}.л."], self._case(m)),
        )
        yield (
            r"(?<!\w)(ст|ч)\.\s?(?=лыж(ка|ку|ак|кі|кай)(?!\w))",
            lambda m: (
                {"ст": "сталов", "ч": "чайн"}[m[1]]
                + {"ка": "ая ", "ку": "ую ", "ак": "ых ", "кі": "ай ", "кай": "ай "}[m[2]]
            ),
        )
        # "ДТЗ на 118 км трасы М6", "45-ы км".
        yield (
            START + r"(\d+) ?км(?=\s(?:трасы|дарогі|аўтадарогі|шашы|МКАД))",
            lambda m: f"{nth(int(m[1]), 'l')} кіламетры" if governing(before(m)) == "al" else None,
        )
        yield r"(?<=\d-[ыі]\s)км(?!\w)\.?", lambda _: "кіламетр"
        yield r"(?<=\d-м\s)км(?!\w)\.?", lambda _: "кіламетры"
        yield (
            r"(?<=\d-[хя]\s)гг(?!\w)" + STOP_SIGN,
            lambda m: (
                "гады"
                if before(m)[-2] == "я"
                else "гадах"
                if re.search(r"(?i)(?<!\w)(?:у|ў|аб|пры) [\d–—-]+-х(?: (?:і|й) [\d–—-]+х)? $", before(m))
                else "гадоў"
            ),
        )
        yield START + r"(\d{0,3}\d0)['’]?s(?!\w)", lambda m: nth(int(m[1]), "n", "p")
        yield (
            r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-ZА-ЯЁІЎ]{1,3}|[a-zа-яёіў])?(?!\w|-[а-яёіў])(?!,\d)",
            self._code,
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            START + r"(\d{1,2}\.\d{1,2})(?!\w|[.,]\d|\s?(?:%|°))",
            lambda m: (
                self._points(m[1])
                if VERSION.search(before(m))
                or (m[1].endswith(".0") and not noun(after(m)))
                or (
                    re.search(r"[a-z][A-Za-z]+ $", before(m))
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|[а-яёіў])", after(m))
                )
                else None
            ),
        )
        # A house and a class: "вул. Леніна, 5А", "9 «Б» клас".
        yield (
            r"(?<![\d.,])2[0-4]\d{4}(?![\d.,]\d|\d)",
            lambda m: (
                self._groups(m[0])
                if re.search(r"(?:вул|г|вобл|д)\. |Мінск, $", before(m))
                or re.match(r",? (?:г\. |Мінск|горад)", after(m))
                else None
            ),
        )
        yield START + r"(\d{1,3})([А-ЯЁІЎ](?!\w|\.\w)|[а-яёіў](?![\w.]))", self._house
        yield (
            rf"(?<!\w)({ROMAN})\sтыс\.(?=\s(?:да\s)?н\.)",
            lambda m: (
                f"{nth(numbers[0], case := self._case(m), 'n')} {WORDS_BY_LEMMA['тысячагоддзе'].form(f's{case}')}"
                if (numbers := self._romans(m[1]))
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w.'’-])({ROMAN})(?:{DASH}({ROMAN}))?(?:-?(?:га|м|ы|ым|я|й|е|х))?"
                rf"(?=\s?(ст\.?ст|ст|в)\.(?!\w))(?:\s?(?:ст\.?ст|ст|в)\.)(\s+[А-ЯЁІЎA-Z«]|\s*$)?"
            ),
            self._roman_century,
        )
        yield (
            rf"(?<![\w.'’-])({ROMAN})(?:{DASH}({ROMAN}))?(?:-?(?:га|м|ы|ым|я|й|е|х))?(?=(?:{JOIN}{ROMAN}){{0,3}}\s[^\W\d_])(?!\w)",
            self._roman_noun,
        )
        yield rf"(?<![\w.'’&-])({ROMAN})(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|'')(?!\w)",
            lambda m: (
                self._amount(m[1], Name(WORDS_BY_LEMMA["дзюйм"]), self._case(m, "n"))
                if re.search(
                    r"(?i)(?:экран|дыяганал|манітор|тэлевізар|дыск|труб|ноўтбук|колы|планшэт)\w*[^.!?\n]{0,30}$",
                    before(m),
                )
                and not re.search(r"[\"“„][^\"”]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GTГТ][BБ])",
            lambda m: f"{count(int(m[1]))}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?{DASH}({N})(?:\s?({BIGS}){STOP_SIGN})?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} плюс"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zа-яёіў][/:])|(?<=(?<!\w)[-−–+])|(?<=\d[xXхХ×]))({N})(?:\s?({BIGS}){STOP_SIGN})?"
                rf"\s?({UNIT}){STOP_SIGN}{PERS}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "плюс " if m[1] == "+" else "мінус ",
        )
        yield rf"{START}({N})\s?({BIGS}){STOP_SIGN}", self._big
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[а-яёіў][.,]))({N})(?!\d)", self._plain
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " кропка "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else count(int(m[0]))
        yield r"(?<=[^\W\d_]\s)%(?!\w)", lambda _: "працэнтаў"
        yield (
            r"(?<=[а-яёіў]\s)(км|кг|см|мм)\.?(?=\s|$|[,)])",
            lambda m: UNITS[m[1]].form(
                "sa"
                if re.search(r"(?i)(?<!\w)(?:за|на) $", before(m))
                else "pl"
                if re.search(r"(?i)(?<!\w)[уў] $", before(m))
                else "pg"
            ),
        )

    def _words(self) -> Iterable[Step]:
        names, tails, titles = DATA["name_shorts"], DATA["tail_shorts"], DATA["titles"]
        yield rf"(?<=[а-яёіў]\s)({longest_first(tails)})(?!\w|-\w)(?:\.(?=\s*[а-яёіў\d,;:)(])|(\.))?", self._tail_short
        yield (
            rf"(?<![\w.])((?i:{longest_first(names)}))(?:\.\s?|(?<=-[тркд])\s|(?<=-кт)\s)(?=[«\"“]?(?:[А-ЯЁІЎ]|\d+-))",
            # "В. Быкаў" and "Г. Эмаюэль" are initials.
            lambda m: (
                like(m[1], self._short_form(names[m[1].lower()], m)) + " " if len(m[1]) > 1 or m[1].islower() else None
            ),
        )
        yield (
            rf"(?<![\w.-])((?i:{longest_first(titles)}))(?:\.\s?|\s)(?=([А-ЯЁІЎ][а-яёіў’']*\.?)((?:\s?[А-ЯЁІЎ][а-яёіў’']*\.?)*))",
            self._title,
        )
        # "4,1 млн кв. метраў".
        square = {"": "ы", "ы": "ыя", "аў": "ых", "а": "ага", "у": "аму", "ам": "ым", "ах": "ых", "амі": "ымі"}
        yield (
            r"(?<!\w)(кв|куб)\.\s?(?=(?:санты|кіла)?метр(ы|аў|амі|ам|ах|а|у|)(?!\w))",
            lambda m: f"{'квадратн' if m[1] == 'кв' else 'кубічн'}{square[m[2]]} ",
        )
        offices = DATA["office_shorts"]
        yield (
            rf"(?<!\w)((?i:{longest_first(offices)}))\.\s?(?=[а-яё]{{3}})",
            lambda m: like(m[1], self._short_form(offices[m[1].lower()], m)) + " ",
        )
        yield r"(?<!\w)([Тт])\.\s?зв\.\s?(?=[«\"“]?([а-яёіўА-ЯЁІЎ]+))", self._called
        yield r"(?<!\w)г\.\s?н\.(?!\w)", lambda _: "года нараджэння"
        yield (
            rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-./]\w)",
            self._word,
        )

    # ---- numbers in words ----

    @staticmethod
    def _spell(digits: str) -> str:
        return " ".join(count(int(digit)) for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        out: list[str] = []
        for part in re.findall(r"\d+", written):
            groups = [part] if len(part) < 5 else [part[at : at + 3] for at in range(0, len(part), 3)]
            if len(groups) > 1 and len(groups[-1]) == 1:
                groups[-2:] = [groups[-2] + groups[-1]]
            out += groups
        return ", ".join(map(self._spell, out)) + (" ікс" if written[-1:] in {"X", "Х"} else "")

    def _phone(self, m: re.Match[str]) -> str | None:
        digits = re.sub(r"\D", "", m[0])
        if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) or len(digits) not in {7, 9, 10, 11, 12}:
            return None
        if len(digits) == 7 and digits[0] == "0":
            return None
        return self._groups(m[0] if re.search(r"\d\D+\d", m[0]) else re.sub(r"(\d\d)(\d\d)$", r" \1 \2", m[0]))

    @staticmethod
    def _points(version: str) -> str:
        return " кропка ".join(count(int(part)) for part in version.split("."))

    def _decimal(self, whole: int, decimals: str, case: str) -> str:
        """Such as "Дзве цэлыя пяць дзясятых"."""
        if len(decimals) > 3:
            return f"{count(whole, case)} коска {self._spell(decimals)}"
        parts = int(decimals)
        first = f"{count(whole, case, 'f')} {self._agreed(WHOLE, whole, case)}"
        return f"{first} {count(parts, case, 'f')} {self._agreed(PARTS[len(decimals)], parts, case)}"

    @staticmethod
    def _agreed(forms: dict[str, str], number: int, case: str) -> str:
        key = counted(number, case)
        return forms[f"f{case}" if key[0] == "s" else key]

    def _number(self, written: str, case: str = "n", gender: str = "m") -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 12):
            return self._groups(written)
        whole, decimals = parse(written)
        return self._decimal(whole, decimals, case) if decimals else count(whole, case, gender)

    def _amount(self, written: str, name: Name, case: str) -> str:
        """A number with its unit: "два з паловай кіламетры", "паўтары тоны"."""
        whole, decimals = parse(written)
        gender = name.word.gender
        if not decimals:
            return smooth(
                self._collective(whole, case) + name.form("pg")
                if gender == "p" and self._collective(whole, case)
                else f"{count(whole, case, gender)} {name.form(counted(whole, case))}"
            )
        if decimals.rstrip("0") == "5" and whole == 1 and case in "nag":
            return smooth(f"{'паўтары' if gender == 'f' else 'паўтара'} {name.form('sg')}")
        if decimals.rstrip("0") == "5" and 0 < whole < 100:
            return smooth(f"{count(whole, case, gender)} з паловай {name.form(counted(whole, case))}")
        return smooth(f"{self._decimal(whole, decimals, case)} {name.form('sg')}")

    @staticmethod
    def _collective(number: int, case: str) -> str:
        """Such as "Двое дзяцей", "трое сутак"."""
        return {2: "двое ", 3: "трое ", 4: "чацвёра "}.get(number, "") if case in "na" else ""

    def _some(self, digits: str, unit: str, case: str) -> str:
        return self._amount(str(int(digits)), UNITS[unit], case)

    @staticmethod
    def _size(big: str) -> tuple[int, Name]:
        return next((size, Name(word)) for size, word in SIZES if size == BIG[big])

    def _scaled(self, written: str, big: str, case: str) -> str:
        """A number with its thousands or millions: "50к", "2,5 млн"."""
        size, name = self._size(big)
        whole, decimals = parse(written)
        if not decimals and whole == 1:
            return name.form(f"s{case}") if size == 1000 else f"{count(1, case)} {name.form(f's{case}')}"
        return self._amount(written, name, case)

    # ---- the case ----

    @staticmethod
    def _case(m: re.Match[str], place: str = "l") -> str:
        """The case of a number whose noun says nothing. After "у" and "на" it is `place` or the accusative."""
        cases = governing(before(m)) or "n"
        if cases == "la":
            return place
        # "Па адной таблетцы", but "па дзве".
        if (
            cases == "al"
            and re.match(r"\D*(?:\d*[02-9])?1(?!\d|[.,]\d)", m[0])
            and re.search(r"(?i)(?<!\w)па $", before(m))
        ):
            return "l"
        return cases[0]

    def _pick(self, number: int, ahead: str, follows: str) -> tuple[bool, str, str]:
        """Whether a number is an ordinal, its case and its gender, by the word before it and the noun after it."""
        cases = governing(ahead)
        labelled = is_labelled(ahead)
        found = noun(follows)
        first = (cases or "n")[0]
        if ahead.rstrip()[-1:] == "№":
            return False, "n", "m"
        if labelled and not (found and found.known and found.keys & {"pn", "pg"}):
            return False, "n", "m"
        if found and not cases and "pg" in found.keys and found.word not in SPANS | {"чалавек", "разоў"}:
            cases = "g" if OFFICE.search(ahead) else cases
        if found and not cases and "pg" in found.keys and found.word not in SPANS and DOING.search(ahead):
            cases = "g"
        # "На якім паверсе, на 7 ці на 8?"
        if (
            not found
            and cases in {"al", "la"}
            and 0 < number < 40
            and re.search(
                r"(?i)(?:які|якім|якой)? ?(?:паверсе|класе|курсе)(?!\w)[^.!?\n]{0,40}(?<!\w)(?:на|у|ў) $", ahead
            )
            and re.match(r"[?!.,]|$|\s(?:ці|або|і)\s", follows)
        ):
            return True, "l", "m"
        if not found or not found.keys:
            if cases == "la":
                first = "l" if re.match(r"\s(?:з|са)\s\d", follows) else "a"
            return False, first, found.gender if found else "m"
        keys, gender, kind = found.keys, found.gender, plural(number)
        if every := re.search(r"(?i)(?<!\w)кожн(ы|ая|ае|ага|ай|ую|аму|ым) $", ahead):
            return (
                True,
                {"ы": "n", "ая": "n", "ае": "n", "ага": "g", "ай": "g", "ую": "a", "аму": "d", "ым": "l"}[
                    every[1].lower()
                ],
                gender,
            )
        one = {key[1] for key in keys if key[0] == "s"}
        many = {key[1] for key in keys if key[0] == "p"}
        if number and (ordinal := self._ordinal_case(number, found, one, many, cases, ahead)):
            return True, ordinal, gender
        if kind == "one" and one:
            fits = one
        elif kind == "few" and "g" in many and not many & {"n"}:
            # "2 паліцыянтаў", but "3 чалавек" is a slip for "3 чалавекі".
            if found.known and found.known.person and "a" in cases and "g" not in cases:
                return False, "g", gender
            is_slip = (
                found.word in {"чалавек", "раз"}
                or gender == "p"
                or (number > 20 and not (found.known and found.known.person))
            )
            fits = many | {"n", "a"} if is_slip else many
        elif "g" in many or "n" in many:
            fits = many | {"n", "a"} if kind != "few" or "n" in many else many
        else:
            fits = many or {"n", "a", "g"}
        if (
            kind == "few"
            and re.search(rf"(?i)(?:{DATA['taking'].replace(' ', '|')})(?:лі|ў|ла|ць|л)(?: \w+)? $", ahead)
            and "g" in many
        ):
            return False, "g", gender
        if found.known and found.known.person and cases == "la" and "g" in many:
            return False, "g", gender
        case = next((case for case in cases if case in fits), "")
        # "Тысячу гадоў таму".
        if (
            found.word in SPANS
            and not cases.strip("n")
            and (
                re.match(r"\s\w+ (?:таму|назад)(?!\w)", follows)
                or re.search(r"(?i)(?:прыблізна|прыкладна|амаль|цэлую) $", ahead)
            )
        ):
            return False, "a", gender
        return False, case or next((case for case in "ngidla" if case in fits), "n"), gender

    @staticmethod
    def _ordinal_case(number: int, found: After, one: set[str], many: set[str], cases: str, ahead: str) -> str:
        """The case of an ordinal, or nothing for a count: "5 клас" and "у 5 класе", but "5 класаў"."""
        if re.search(r"(?i)(?<!\w)(?:застал[ао]ся|застаўся|ёсць|маем|толькі|усяго|ўсяго) $", ahead):
            return ""
        if not found.known or (not found.is_ordered and (found.known.lemma in MEASURED or found.known.person)):
            return ""
        kind = plural(number)
        if (
            found.is_ordered
            and many
            and (
                found.row
                or re.search(
                    rf"\d(?:-[а-яёіў]+| ?[«\"“]?[А-ЯЁІЎ][»\"”]?)?(?:{JOIN}|\s(?:і|або|ці|альбо)\s(?:у|ў|на)\s)$", ahead
                )
            )
        ):
            fits = many
        elif (
            not one
            or number > 999
            or (found.word == "год" and (kind != "one" and not re.search(r"(?i)(?:ідзе|ішоў|пайшоў|на) $", ahead)))
        ):
            return ""
        elif kind == "one":
            if not found.is_ordered and not (
                cases in {"al", "la"}
                and "l" in one
                and found.known.lemma in {"хвіліна", "секунда", "старонка", "кватэра"}
            ):
                return ""
            fits = one
        elif kind == "many" and "g" in many:
            return ""
        elif kind == "few" and "n" in many and not ("g" in one and cases[:1] == "g" and found.known.gender == "f"):
            # "Інвалід 2 групы", but "2 групы студэнтаў".
            if not (
                found.is_ordered
                and found.known.gender == "f"
                and re.search(
                    rf"(?i)(?:{DATA['graded'].replace(' ', '|')})\w* $",
                    ahead,
                )
            ):
                return ""
            fits = {"g"}
        elif kind == "few" and "g" in one and cases[:1] == "g" and "n" in many and found.known.gender == "f":
            # "З 2 платформы".
            fits = {"g"}
        elif (
            kind == "few"
            and one <= {"g", "d", "l"}
            and not found.is_ordered
            and found.known.gender in "mn"
            and "g" in one
            and "g" not in cases
            and not {"l", "d"} & set(cases)
        ):
            # "2 года" is a slip for "2 гады".
            return ""
        elif not found.is_ordered and "n" in one and cases and not one & set(cases):
            # "Гадоў праз 20 тэрыторыя зарасце".
            return ""
        else:
            fits = one
        return next((case for case in cases if case in fits), "") or next(case for case in "nglida" if case in fits)

    # ---- dates and times ----

    @staticmethod
    def _hour(hour: str, minutes: str | None, case: str) -> str:
        """An hour of the day as an ordinal: "з адзінаццатай на пятнаццатую"."""
        rest = f" {count(int(minutes))}" if minutes and int(minutes) else ""
        return f"{nth(int(hour), case, 'f')}{rest}"

    @staticmethod
    def _month(name: str) -> str:
        low = name.lower().rstrip(".")
        if low in OWN_GENITIVE:
            return OWN_GENITIVE[low]
        if low in MONTHS and low not in SHORT_MONTHS and low not in NOMINATIVE_MONTHS:
            return name
        return GENITIVE_MONTHS[MONTHS[low] - 1]

    @staticmethod
    def _day(name: str, cases: str) -> str:
        full = DAYS.get(name.lower())
        if not full:
            return name
        forms = DATA["day_forms"][full]
        said = forms[0] if cases[:1] == "g" else forms[1] if cases[:1] in {"l", "a"} else full
        return like(name[:1] if not name.isupper() else "", said)

    @staticmethod
    def _ended(m: re.Match[str], said: str) -> str:
        """The stop of a short form at the end of a sentence is also that of the sentence."""
        return said + "." * bool(m[0].endswith(".") and re.match(r"\s*$|\s+[А-ЯЁІЎ«]", after(m)))

    @staticmethod
    def _of(year: str | None, word: str | None = None) -> str:
        """The year after a date, always in the genitive."""
        return f" {nth(int(year), 'g')} {word if word and len(word) > 2 else 'года'}" if year else ""

    @staticmethod
    def _day_case(m: re.Match[str]) -> str:
        ahead = before(m)
        if re.search(
            r"(?i)(?<!\w)(?:сёння|сягоння|заўтра|учора|ўчора|гэта|цяпер|дата:?|дзень:?)(?: (?:ўжо|ужо|толькі))? $",
            ahead,
        ):
            return "n"
        if re.search(r"(?i)(?:віншу\w*|віншаван\w*|са святам)(?!\w)[^.!?\n]{0,20} (?:з|са) $|усіх з $", ahead):
            return "i"
        cases = governing(ahead)
        if re.search(r"\d[^\W\d]* (?:па|на) $", ahead):
            return "a"
        if "v" in cases:
            return "g"
        return {"l": "g", "": "g", "n": "g"}.get(cases[:1], cases[:1]) if cases != "la" else "g"

    def _date(
        self, m: re.Match[str], day: str, month: str, year: str | None = None, word: str | None = None
    ) -> str | None:
        if not (0 < int(day) < 32 and 0 < int(month) < 13):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        said = f"{nth(int(day), self._day_case(m), 'n')} {GENITIVE_MONTHS[int(month) - 1]}{self._of(year, word)}"
        return self._ended(m, said) if year else said

    def _short_date(self, m: re.Match[str]) -> str | None:
        """Such as "Да 20.02.", "за 08.01", but "у 10.10" is a time and "10.10 руб." money."""
        ahead = before(m)
        if (
            re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
            or VERSION.search(ahead)
            or CLOCK_AFTER.match(after(m))
        ):
            return None
        if not m[3]:
            # "Сход 12.09 а 18.30", "31.12 працуем да 15:00".
            told = re.match(
                r"(?:(?:,| і) \d\d\.(?:0\d|1[0-2]))*(?:,| і) \d\d\.(?:0\d|1[0-2])\."
                r"|,? (?:(?:а|у|ў|з) \d\d?[.:]\d\d|(?:не )?працу|выхадн|адбудз|пройдз|чака|сустр|збір|зачын)",
                after(m),
            )
            if not told and not re.search(
                rf"(?i)(?<!\w)(?:да|з|са|ад|за|на|дзень|дата|нар|нарадз\w+|сёння|заўтра"
                rf"|{FULL_DAYS}|{longest_first(DAYS)})[ :,.(]*$",
                ahead,
            ):
                return None
            if m[2] == "10" and CLOCK.search(ahead):
                return None
        elif re.search(r"(?i)(?<!\w)(?:у|ў|а) $", ahead) or (
            len(m[1]) == 1 and not re.match(r"\s?[а-яёіў,)–-]", after(m))
        ):
            return None
        said = self._date(m, m[1], m[2])
        ends = m[3] and re.match(r"\s*(?:$|\n|\s[А-ЯЁІЎA-Z])", after(m))
        return f"{said}." if said and ends else said

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, _, month, year, joint, last, _, last_month, last_year, word, short = m.groups()
        if not (0 < int(day) < 32 and 0 < int(last) < 32 and 0 < int(last_month) < 13) or VERSION.search(before(m)):
            return None
        if month and not 0 < int(month) < 13:
            return None
        if not last_year and (last_month[0] != "0" or CLOCK.search(before(m))) and not (month and month[0] == "0"):
            return None
        years = [f"20{value}" if value and len(value) == 2 else value for value in (year, last_year)]
        first = nth(int(day), "g", "n") + (f" {GENITIVE_MONTHS[int(month) - 1]}{self._of(years[0])}" if month else "")
        end = f"{nth(int(last), 'a' if joint.strip() == 'па' else 'g', 'n')} {GENITIVE_MONTHS[int(last_month) - 1]}"
        end += self._of(years[1], word or short)
        return f"{first}{joint if joint.strip().isalpha() else ' — '}{end}"

    @staticmethod
    def _year_case(m: re.Match[str], word: str | None) -> str:
        """The case of a year by its word, "годзе", or by what is before it for "г."."""
        cases = governing(before(m))
        if word and YEARS[word] and not (word == "году" and cases[:1] in {"l", "d"}):
            case = YEARS[word]
            return "a" if case == "n" and "a" in cases else case
        if word == "году":
            return cases[0]
        if word == "год":
            return "n"
        if cases:
            return "l" if cases == "la" else cases[0]
        return "g" if word and re.search(r"[а-яёіў»)] $|кв\. $|[А-ЯЁІЎ]{2,} $", before(m)) else "n"

    def _year(self, m: re.Match[str], digits: str, word: str | None) -> str | None:
        number = int(digits)
        ahead = before(m)
        if word in {"гадоў", "гадам", "гадамі"} or (
            word == "год" and (number < 1000 or re.search(r"(?i)(?:прыблізна|прыкладна|амаль|больш за) $", ahead))
        ):
            return None
        if word in {"гады", "гадах"} and not re.search(r"(?:па|і|да|-|–|—) ?$", ahead):
            return None
        # "5000 г", "1500 г мукі" are grams, and "у 862 г." is a year.
        if (
            not word
            and number < 1000
            and not ("." in m[0] and number % 50 and re.search(r"(?i)(?<!\w)(?:у|ў|да|з|каля|пасля) $", ahead))
        ):
            return None
        if not word and (number > 2100 or ("." not in m[0] and number % 50 == 0 and not governing(ahead))):
            return None
        case = self._year_case(m, word or "г")
        said = word or YEAR_WORD_FORMS.form(f"s{case}")
        return self._ended(m, f"{nth(number, case)} {said}")

    def _ancient(self, m: re.Match[str]) -> str:
        """Such as "У 44 г. да н.э."."""
        cases = governing(before(m))
        case = "l" if cases == "la" else (cases or "n")[0]
        years = " — ".join(nth(int(year), case) for year in m.groups() if year)
        return f"{years} {YEAR_WORD_FORMS.form(('p' if m[2] else 's') + case)}"

    def _year_range(self, m: re.Match[str]) -> str | None:
        """Such as "З 2011 па 2017 гады", "у 1968-69 гг.", "2019/2020 навучальны год"."""
        first, joint, last, word, short = m.groups()
        sign = joint.strip()
        if len(last) == 2:
            if sign not in {"-", "–", "—", "/"} or int(last) <= int(first[2:]):
                return None
        elif int(last) <= int(first) and sign not in {"і", "й", ","}:
            return None
        ahead = before(m)
        found = None if word or short else noun(after(m))
        if (found and found.known and found.known.lemma != "год") or re.match(
            rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)
        ):
            return None
        if sign == "," and not (word or short):
            return None
        case = self._year_case(m, word or short)
        ending = case
        if sign in {"па", "на", "да"}:
            if not governing(ahead):
                return None
            case, ending = governing(ahead)[0], "g" if sign == "да" else "a"
            if case == "l":
                return None
        if sign == "/" and not (word or short) and not re.match(r"\s(?:навуч|сезон|г)", after(m)):
            return f"{count(int(first))} {count(int(last))}"
        said = f" {word}" if word else ""
        if short:
            many = {"n": "гады", "a": "гады", "g": "гадоў", "l": "гадах", "i": "гадамі", "d": "гадам"}
            said = f" {many[ending] if short == 'гг' else YEAR_WORD_FORMS.form(f's{ending}')}"
            said = self._ended(m, said)
        middle = joint if sign.isalpha() or sign == "," else " — "
        return f"{nth(int(first), case)}{middle}{nth(int(last), ending)}{said}"

    def _bare_year(self, m: re.Match[str]) -> str | None:
        """A year without its word: "у 2016", "у дзве тысячы шаснаццатым"."""
        ahead, follows = before(m), after(m)
        cases = governing(ahead)
        found = noun(follows)
        if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|[xх×+=])(?!\w)", follows) or is_labelled(ahead):
            return None
        if found and found.keys & {"pg", "pn"} and (found.known or found.keys == {"pg"}):
            return None
        # "Ад 1200 да 1500 м".
        if row := re.match(rf"\s?(?:да|і|або|ці|[-–—])\s?{N}", follows):
            rest = follows[row.end() :]
            other = noun(rest)
            if re.match(rf"\s?(?:{UNIT}(?<!г)|{MONEYS}|{BIGS})", rest) or (
                other and other.known and "pg" in other.keys and other.known.lemma != "год"
            ):
                return None
        if re.match(r"\s(?:навуч|фінанс)\w+ год", follows):
            return nth(int(m[1]), self._year_case(m, re.match(r"\s\w+ (\w+)", follows)[1]))
        if (
            cases
            and "n" not in cases
            and re.search(
                r"(?i)(?<!\w)(?:у|ў|ва|в|з|са|да|ад|за|на|па|к|пасля|перад|каля|з-за|паміж|і|або|чым) $", ahead
            )
        ):
            return nth(int(m[1]), "l" if cases == "la" else cases[0])
        if re.search(
            rf"(?i)(?<!\w)(?:{DATA['of_year'].replace(' ', '|')}) $",
            ahead,
        ):
            return f"{nth(int(m[1]), 'g')}"
        if re.search(r"^$|[(.,—–] ?$", ahead) and re.match(r"[.):,;]|\s?[—–-]\s|$", follows) and int(m[1]) < 2100:
            return nth(int(m[1]))
        return None

    def _clock(self, m: re.Match[str], hour: str, minutes: str, *, pair: bool = False, case: str = "") -> str:
        """Such as "У адзінаццаць гадзін", "з дзевяці трыццаці", "а дзявятнаццатай гадзіне"."""
        number = int(hour)
        ahead = before(m)
        if not case and re.search(r"(?i)(?<!\w)[аА] $", ahead):
            said = nth(number, "l", "f") if number else "нуль"
            return f"{said} {self._minutes(minutes, 'n')}" if int(minutes) else f"{said} гадзіне"
        case = case or self._case(m, "a")
        case = "a" if case in "li" and re.search(r"(?i)(?<!\w)на $", ahead) else case
        if int(minutes):
            return f"{count(number, case)} {self._minutes(minutes, case)}"
        pair = pair or (case == "i" and bool(re.match(r"\s(?:і|й)\s\d", after(m))))
        return count(number, case) if pair else self._some(hour, "гадз", case)

    @staticmethod
    def _minutes(minutes: str, case: str) -> str:
        return ("нуль " if minutes[0] == "0" else "") + count(int(minutes), case)

    def _time_range(self, m: re.Match[str]) -> str | None:
        start, first, sign, minutes, word, joint, last, last_sign, last_minutes, last_word = m.groups()
        colon = ":" in {sign, last_sign}
        ahead = before(m)
        if not (minutes or last_minutes):
            days = re.search(
                rf"(?i)(?<!\w)(?:{longest_first(DAYS)}|{FULL_DAYS}|працуе\w*|працуем|працую)\.?:? $", ahead
            ) and int(first) < int(last)
            if not (
                days
                or (start and re.search(r"(?i)(?:гадз|ч)", (last_word or "") + (word or "")))
                or CLOCK_AFTER.match(after(m))
            ):
                return None
        elif (
            (not (minutes and last_minutes) and not colon and not start)
            or (
                not colon
                and not start
                and not CLOCK.search(ahead)
                and not last_word
                and {minutes, last_minutes} - {"00", "15", "30", "45"}
            )
            or SCORE.search(ahead)
            or RATIO.search(ahead)
        ):
            return None
        if joint.strip() == "да" and not start:
            return None
        ends = ((first, minutes), (last, last_minutes))
        said = " да ".join(self._clock(m, hour, more or "00", pair=True, case="g") for hour, more in ends)
        if not start and (given := re.search(r"(?i)(?<!\w)(?:у|ў|каля|пасля|а) $", ahead)):
            case = "a" if given[0].strip().lower() in {"у", "ў"} else "g"
            hours = [self._clock(m, hour, more or "00", pair=True, case=case) for hour, more in ends]
            return ("-" if not (minutes or last_minutes) else " — ").join(hours)
        given = start or ("" if re.search(r"(?i)(?<!\w)(?:з|са|ад) $", ahead) else "з")
        if last_word and (last_minutes or "00") == "00":
            said += " гадзін"
        return f"{given} {said}".strip()

    # ---- what the steps say ----

    def _ordinals(self, numbers: list[str], ending: str, m: re.Match[str], joint: str) -> str | None:
        """Numbers with an ending. The noun and the word before choose where the ending has several readings."""
        number = int(numbers[-1])
        found = noun(after(m))
        cases = governing(before(m))
        # "3-х месяцаў" counts, and "80-х" and "5-х класаў" do not.
        if (
            ending in {"х", "м"}
            and (number in {2, 3, 4} or (ending == "х" and 20 < number < 100 and found and "pg" in found.keys))
            and number % 10 in {2, 3, 4}
            and not (found and (found.is_ordered or found.word == "гадоў"))
            and (ending == "х" or not (found and any(key[0] == "s" for key in found.keys)))
        ):
            case = "g" if ending == "х" and "l" not in cases[:1] else "l" if ending == "х" else "d"
            if ending == "х" or not cases:
                gender = found.gender if found else "m"
                return joint.join(count(int(digits), case, gender) for digits in numbers)
        if ending == "мі" and number in range(5, 41) and number % 10 in {7, 8}:
            return joint.join(count(int(digits), self._case(m, "l")) for digits in numbers)
        options = ENDINGS[ending].split()
        known = (
            {(found.gender if key[0] == "s" else "p") + key[1] for key in found.keys}
            if found and found.known
            else set()
        )
        if (
            number % 10 == 0
            and number
            and not (found and found.known and found.gender != "p" and any(key[0] == "s" for key in found.keys))
        ):
            options = [option for option in options if option[0] == "p"] or options
        if (ending == "й" and found and (found.gender == "m" and any(key in found.keys for key in ("sn", "sa")))) or (
            ending == "й" and not cases and not known & set(options)
        ):
            # "Прысвечаным 70-й гадавіне", "а 19-й у клубе".
            clock = re.search(r"(?i)(?<!\w)а $", before(m)) and not (found and found.known)
            dative = re.match(r"\s[а-яёіў]{3,}(?:[бвдзклмнпрсц]е|[^а]й)(?!\w)", after(m))
            options = ["fl"] if clock or dative else ["mn"]
        fits = [option for option in options if option[1] in cases] or options
        fits = (
            [option for option in fits if option in known] or [option for option in options if option in known] or fits
        )
        gender, case = fits[0]
        return joint.join(nth(int(digits), case, gender) for digits in numbers)

    def _count_ending(self, m: re.Match[str]) -> str | None:
        """Such as "5-ці", "2-ух", "7-мя": the count in the case of the sentence."""
        number, ending = int(m[1]), m[2]
        if ending in {"ро", "е", "ера", "ёра"}:
            return {2: "двое", 3: "трое", 4: "чацвёра", 5: "пяцёра", 6: "шасцёра", 7: "сямёра"}.get(number)
        if number == 3 and ending == "ці":
            return "трэці"
        found = noun(after(m))
        case = "i" if ending in {"ма", "мя", "цю"} else "d" if ending in {"ум", "ом"} else ""
        if not case:
            _, case, _ = self._pick(number, before(m), after(m))
            case = "g" if case in "na" else case
        return count(number, case, found.gender if found else "m")

    def _glued_ending(self, m: re.Match[str]) -> str | None:
        """Such as "5ы клас", "2га мая"."""
        return (
            self._ordinals([m[1]], m[2], m, "")
            if (found := noun(after(m))) and found.known and m[2] in ENDINGS
            else None
        )

    @staticmethod
    def _compound(m: re.Match[str]) -> str | None:
        word = m[3]
        if (
            (NOUNS.get(word) and not (word == "годзе" and "-" in m[0] and int(m[1]) < 1000))
            or (not re.search(r"[-–]", m[0]) and " " in m[0] and not ADJECTIVE.fullmatch(word))
            or (word.startswith("працэнтн") and after(m).startswith(" пункт"))
        ):
            return None
        if m[2]:
            return f"паўтара{word}" if m[1] == "1" and m[2] == "5" else None
        # "100-годдзе" is one word of its own.
        if m[1] == "100" and word.startswith("год"):
            return f"ста{word}"
        return joined(int(m[1])) + word if int(m[1]) else None

    @staticmethod
    def _two_compounds(m: re.Match[str]) -> str | None:
        return f"{joined(int(m[1]))}-{joined(int(m[2]))}{m[3]}" if COMPOUND.fullmatch(m[3]) else None

    @staticmethod
    def _percent_word(m: re.Match[str]) -> str:
        endings = DATA["percent"]
        return f"{joined(int(m[1]))}працэнтн{endings.get(m[2], 'ы')}"

    def _sum(
        self,
        m: re.Match[str],
        numbers: list[str | None],
        big: str | None,
        name: Name,
        per: str | None,
        cents: str | None = None,
    ) -> str:
        """Money: "дваццаць пяць рублёў пяцьдзясят капеек"."""
        written = [number for number in numbers if number]
        case = self._case(m, "a")
        tail = f" {self._per(per, money=True)}" if per else ""
        # "$300 млн долараў".
        if re.match(rf"\s(?:{name.word.lemma[:4]}|{'даляр' if name.word.lemma == 'долар' else 'руб'})", after(m)):
            last = self._scaled(written[-1], big, case) if big else self._number(written[-1], case)
            return " — ".join([self._number(number, case) for number in written[:-1]] + [last])
        if big:
            first = f"{self._number(written[0], case, self._size(big)[1].word.gender)} — " if len(written) > 1 else ""
            return smooth(f"{first}{self._scaled(written[-1], big, case)} {name.form('pg')}{tail}")
        first = f"{self._number(written[0], case, name.word.gender)}{self._dash(*written)}" if len(written) > 1 else ""
        whole, decimals = parse(written[-1])
        if cents:
            decimals = cents.zfill(2)
        if len(decimals) == 2 and (cent := CENTS.get(name.word.lemma)):
            said = self._amount(str(whole), name, case) if whole else ""
            return f"{first}{said} {self._amount(str(int(decimals)), cent, case)}{tail}".strip()
        return smooth(f"{first}{self._amount(written[-1], name, case)}{tail}")

    @staticmethod
    def _per(short: str, *, money: bool = False) -> str:
        said = PER[short]
        return f"у {said}" if said in PER_TIME else f"{'за' if money else 'на'} {said}"

    @staticmethod
    def _dash(first: str, last: str) -> str:
        """Small neighbours are said as one word: "два-тры"."""
        return "-" if first.isdigit() and last.isdigit() and int(last) <= 10 else " — "

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        ahead = before(m)
        if "/" in m[0] and (
            first >= last or is_labelled(ahead) or re.search(r"\d ?$|(?:вул|пл|пр)\.[^.]{2,30}, $", ahead)
        ):
            return None
        case = self._case(m, "l")
        tail = f" {UNITS[unit].form('sg')}" if unit else ""
        if first == 1 and last == 2:
            if whole:
                return self._amount(f"{whole},5", UNITS[unit], case) if unit else f"{count(int(whole), case)} з паловай"
            return {"n": "палова", "a": "палову", "i": "паловай"}.get(
                case, "паловы" if case == "g" else "палове"
            ) + tail
        names = {3: ("траціна", "траціны", "трацін"), 4: ("чвэрць", "чвэрці", "чвэрцяў")}
        if last in names and case in "na":
            one, few, _ = names[last]
            one = "траціну" if last == 3 and case == "a" else one
            said = one if first == 1 else f"{count(first, case, 'f')} {few}"
        else:
            said = f"{count(first, case, 'f')} {self._agreed(ORDINALS[last], first, case)}"
        return f"{count(int(whole), case)} і {said}{tail}" if whole else said + tail

    def _row(self, verses: str) -> str:
        rows = [
            " — ".join(count(int(verse)) for verse in re.findall(r"\d+", row)) for row in re.split(r"\s?,\s?", verses)
        ]
        return ", ".join(rows)

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "COVID-19", "А4", "СІЗА-1", "О2"."""
        name, hyphen, digits, second, decimals, letter = m.groups()
        if name.lower() in STOP and not name.isupper():
            return None
        if len(name) > 5 and name.islower() and not hyphen and not letter:
            return None
        if hyphen and name.islower() and not name.isascii() and len(name) < 3:
            return None
        number = self._groups(digits) if (len(digits) > 4 and name != "ISO") or digits[0] == "0" else count(int(digits))
        if second:
            number += f" {self._groups(second) if second[0] == '0' else count(int(second))}"
        if decimals:
            number += f" кропка {self._number(decimals)}"
        return f"{name}{hyphen or ' '}{number}" + (f" {letter}" if letter else "")

    def _ordinal_short(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if m[3] == "ст" and "." not in m[0] + after(m)[:1]:
            return None
        cases = governing(ahead)
        case = "l" if cases in {"la", "al"} else cases[0] if cases else "g" if re.search(r"[а-яёіў] $", ahead) else "n"
        # "Халдзеева Вера 7 кл".
        if not cases and re.search(r"(?:[А-ЯЁІЎ][а-яёіў’']+ ){2}$", ahead):
            case = "n"
        word = SHORT_ORDERED[m[3]]
        if m[3] == "ст" and int(m[2] or m[1]) > 21:
            pages = self._amount(m[1], Name(WORDS_BY_LEMMA["старонка"]), "n") + "." * bool(m[4])
            return None if m[2] else pages
        numbers = [nth(int(digits), case, word.gender) for digits in (m[1], m[2]) if digits]
        return f"{'-'.join(numbers)} {word.form(('p' if m[2] else 's') + case)}" + ("." if m[4] else "")

    def _flat(self, m: re.Match[str]) -> str:
        """Such as "2-пак. кв.": "двухпакаёвая кватэра"."""
        written, ahead = m[2], before(m)
        wants = re.search(r"(?i)(?:прада\w+|зда\w+|зні\w+|купл\w+|шука\w+|мяня\w+|абмяня\w+) $", ahead)
        case = self._case(m)
        case = (
            "a"
            if (case == "n" and wants) or written[-1] == "у"
            else "g"
            if written[-1] in "ры" and case == "n"
            else case
        )
        if written in {"кв", "кв-ра"} and case == "g" and not governing(ahead):
            case = "n"
        noun_ = written if written.startswith("кват") else WORDS_BY_LEMMA["кватэра"].form(f"s{case}")
        if noun_ == "кватэра":
            case = "n"
        return f"{joined(int(m[1]))}{adjective('пакаёв')['p' + case if noun_ == 'кватэр' else 'f' + case]} {noun_}"

    def _house(self, m: re.Match[str]) -> str | None:
        low = m[2].lower()
        is_unit = low in {"т", "к"} or (low in {"г", "м", "л", "с", "р", "ч"} and m[2].islower())
        if is_unit and not re.search(r"(?i)(?:вул|д|дом|пр|зав|клас\w*)\.?[^.!?\d]{0,30}[,.]? ?$", before(m)):
            return None
        volts = (
            int(m[1]) in {9, 12, 24, 36, 48, 110, 220, 230}
            or int(m[1]) > 300
            or re.search(r"(?i)(?:напруж|батар|акумул|сетк|разетк|ток)\w*[^.!?\n]{0,20}$", before(m))
        )
        if m[2] in "ВА" and volts:
            return None
        found = noun(after(m))
        if found and found.known and found.known.lemma == "клас":
            _, case, gender = self._pick(int(m[1]), before(m), after(m))
            return f"{nth(int(m[1]), case, gender)} {m[2]}"
        return f"{count(int(m[1]))} {m[2]}"

    def _floor(self, m: re.Match[str]) -> str:
        case = "l" if governing(before(m)) == "al" else self._case(m)
        return f"{nth(int(m[1]), case)} {SHORT_ORDERED['эт'].form(f's{case}')}"

    @staticmethod
    def _romans(*parts: str | None) -> list[int]:
        """The numbers of the Roman digits of a place, or nothing when they are none."""
        out = []
        for part in parts:
            digits = (part or "").translate(ROMAN_LETTERS)
            if part and roman(number := from_roman(digits)) != digits:
                return []
            if part:
                out.append(number)
        return out

    def _roman_century(self, m: re.Match[str]) -> str | None:
        """Such as "У XIX ст.", "XVI–XVII стст."."""
        numbers = self._romans(m[1], m[2])
        if not numbers:
            return None
        cases = governing(before(m))
        case = "l" if cases == "la" else cases[0] if cases else "g" if re.search(r"[а-яёіў»)] $", before(m)) else "n"
        many = len(numbers) > 1 or (
            re.search(r"(?:і|й|,) $", before(m)) and "ст.ст" in m[0].replace(" ", "").replace("стст", "ст.ст")
        )
        word = WORDS_BY_LEMMA["стагоддзе"].form(("p" if many else "s") + case)
        ends = m[4] is not None
        return f"{' — '.join(nth(number, case, 'n') for number in numbers)} {word}" + (f".{m[4]}" if ends else "")

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        numbers = self._romans(m[1], m[2])
        if not numbers or numbers == [0]:
            return None
        found = noun(re.sub(rf"^(?:{JOIN}{ROMAN})+", "", after(m)))
        ahead = before(m)
        if is_labelled(ahead) or not found or (not found.known and len(m[1]) == 1 and not found.keys):
            return None
        if re.search(r"[А-ЯЁІЎ][а-яёіў]+ $", ahead) and not found.is_ordered:
            return None
        if m[1] in {"Х", "V", "X", "І"} and not (
            found.is_ordered or found.word == "вайна" or re.match(r"\sсусветн", after(m))
        ):
            return None
        # "І клас спяваў" is "and the class".
        if m[1] == "І" and not re.search(r"[а-яёіў,] $", ahead):
            return None
        cases = governing(ahead)
        gender = found.gender or "m"
        keys = found.keys
        if not keys:
            word = re.match(r"\s([а-яёіўА-ЯЁІЎ]+)", after(m))
            ends = DATA["roman_ends"]
            keys = {f"s{case}" for end, options in ends.items() if word and word[1].endswith(end) for case in options}
        if not keys:
            return None
        single = [case for case in "ngdail" if f"s{case}" in keys]
        many = [case for case in "ngdail" if f"p{case}" in keys]
        if many and not (single and len(numbers) == 1 and found.known):
            return like(
                "",
                " — ".join(
                    nth(
                        number,
                        next((case for case in cases if case in many), many[0]),
                        "p" if len(numbers) == 1 else gender,
                    )
                    for number in numbers
                ),
            )
        options = single or many
        case = next((case for case in cases if case in options), options[0])
        return " — ".join(nth(number, case, gender) for number in numbers)

    def _roman(self, m: re.Match[str]) -> str | None:
        digits = m[1].translate(ROMAN_LETTERS)
        number = from_roman(digits)
        if roman(number) != digits or m[1] == "І":
            return None
        ahead = before(m)
        if re.match(r"\s[-–—]\s\w+ (?:[IVXІХ]+)\s?(?:ст|стаг)", after(m)):
            return nth(number, "g", "n")
        if (king := re.search(r"([А-ЯЁІЎ][а-яёіў’']{2,}) $", ahead)) and not re.match(r"\.\s?[А-ЯЁІЎ]\.", after(m)):
            if king[1].endswith(("ры", "лі", "лы")) and governing(ahead[: king.start()])[:1] == "l":
                return nth(number, "l")
            return self._king(king[1], number)
        if len(digits) == 1 and after(m)[:1] == ".":
            return None
        if len(digits) == 1:
            return (
                count(number)
                if is_labelled(ahead)
                or re.search(r"(?i)(?:том|частка|раздзел|глава|этап|тып|група|ступень|квартал) $", ahead)
                else None
            )
        return count(number) if re.search("[Ѐ-ӿ]", ahead[-20:] + after(m)[:20]) else None

    @staticmethod
    def _king(name: str, number: int) -> str:
        """Such as "Мікалай II", "Паўла II", "Кацярыны II": the number bends with the name."""
        if name in DATA["female"].split():
            return nth(number, "g" if name[-1] in "ыі" else "n", "f")
        for end, key in DATA["kings"]:
            if name.endswith(end):
                return nth(number, key[1], key[0])
        return nth(number)

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, last, big, unit = m.groups()[:5]
        per = m[6] or m[7]
        if first_unit and not unit:
            return None
        if big and not unit:
            if re.match(rf"\s?(?:{MONEYS})", after(m)):
                return None
            _, name = self._size(big)
            case = self._case(m, "a")
            return (
                f"{self._number(first, case, name.word.gender)}{self._dash(first, last)}{self._scaled(last, big, case)}"
            )
        if unit:
            name = UNITS[unit]
            case = self._case(m)
            said = f"{self._scaled(last, big, case)} {name.form('pg')}" if big else self._amount(last, name, case)
            return smooth(
                f"{self._number(first, case, name.word.gender)}{self._dash(first, last)}{said}"
                + (f" {self._per(per)}" if per else "")
            )
        if not (first + last).isdigit():
            return f"{self._number(first, self._case(m, 'a'))} — {self._number(last, self._case(m, 'a'))}"
        ahead, follows = before(m), after(m)
        ordinal, case, gender = self._pick(
            int(last), ahead, " і 1" + follows if (found := noun(follows)) and found.is_ordered else follows
        )
        if ordinal:
            return f"{nth(int(first), case, gender)}{self._dash(first, last)}{nth(int(last), case, gender)}"
        return f"{self._number(first, case, gender)}{self._dash(first, last)}{self._number(last, case, gender)}"

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit = m.groups()[:3]
        per = m[4] or m[5]
        name = UNITS[unit]
        # "Стаж 3 г.", "дзіцяці 2 г. 3 мес."
        if unit == "г" and (
            AGE.search(before(m)) or re.match(r"\.?,? \d\d? ?мес", m.string[m.end() - 1 :].removeprefix("г"))
        ):
            name = Name(YEAR_WORD_FORMS)
        # "1993. — 398 с.", "рэферат аб'ёмам 12 с."
        pages = unit == "с" and written.isdigit() and m.string[m.end() - m[0].endswith(".") :].startswith(".")
        if pages and (PAGES.search(before(m)) or (int(written) >= 100 and not governing(before(m)))):
            name = Name(WORDS_BY_LEMMA["старонка"])
        # "Збор твораў у 5 т., т. 2".
        if unit == "т" and (
            re.match(r"\.?,? т\.", m.string[m.end() - 1 :]) or re.search(r"(?i)твор\w* (?:у|ў) $", before(m))
        ):
            name = Name(WORDS_BY_LEMMA["том"])
        elif unit in {"ч", "с", "т", "h"} and re.match(r"\.\s?\d", m.string[m.end() :]):
            return None
        # "Школа № 3 г. Слоніма".
        if unit == "г" and is_labelled(before(m)) and re.match(r"\.?\s?[А-ЯЁІЎ]", after(m)):
            return None
        case = self._case(m, "a" if unit == "гадз" else "l")
        # "З доляй галасоў у 80,1%".
        share = unit == "%" and re.search(
            r"(?i)(?:дол[яіюе]|зніжк|стаўк|падат|пераваг)\w*(?: [а-яёіў]+)? [уў] $", before(m)
        )
        case = (
            "a"
            if share or governing(before(m)) == "ia"
            else "g"
            if name.word.lemma == "чалавек" and case == "l"
            else case
        )
        said = f"{self._scaled(written, big, case)} {name.form('pg')}" if big else self._amount(written, name, case)
        return smooth(said + (f" {self._per(per)}" if per else ""))

    def _big(self, m: re.Match[str]) -> str | None:
        found = noun(after(m))
        case = self._case(m, "a")
        if (
            m[2].lower()
            in {"мільёнаў", "мільярдаў", "тысяч", "мільёны", "тысячы", "мільёна", "тысяча", "мільён", "мільярд"}
            and parse(m[1])[1] == ""
        ):
            return None
        if found and found.known and found.known.person and case == "l":
            case = "g"
        return self._scaled(m[1], m[2], case)

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it: "2 жанчыны", "у 5 класе", "дзвюх кніг"."""
        written = m[1]
        whole, decimals = parse(written)
        if re.fullmatch(r"0\d+", written) or len(written.replace(" ", "")) > 12:
            return self._groups(written)
        ahead, follows = before(m), after(m)
        if decimals:
            found = noun(follows)
            instead = re.match(rf"\s?замест\s\d+(?:[.,]\d+)?\s?{MONEYS}", follows)
            if len(decimals) == 2 and (instead or (not found and PRICED.search(ahead))):
                return self._sum(m, [written], None, MONEY["руб"], None)
            if len(decimals) == 2 and not found and PAY.search(ahead):
                return f"{count(whole)} {self._minutes(decimals, 'n')}"
            case = self._case(m, "a" if not found or found.word in {"разу", "раза", "разы"} else "l")
            if decimals == "5" and found and found.known and 0 < whole < 100:
                if whole == 1 and case in "nag":
                    return "паўтары" if found.gender == "f" else "паўтара"
                return f"{count(whole, case, found.gender)} з паловай"
            if decimals == "5" and whole == 1 and (half := re.match(r"\s[а-яёіў]{3,}([аяыі])(?!\w)", follows)):
                return "паўтара" if half[1] in "ая" else "паўтары"
            return self._decimal(whole, decimals, case)
        ordinal, case, gender = self._pick(whole, ahead, follows)
        if ordinal:
            return nth(whole, case, gender)
        found = noun(follows)
        if gender == "p" and found and found.word in {"дзяцей", "сутак"} and (said := self._collective(whole, case)):
            return said.strip()
        return count(whole, case, gender)

    # ---- short forms ----

    @staticmethod
    def _limit(written: str, word: str) -> str | None:
        """Such as "мінімальная шырыня", "максімальны ўзрост": it goes with the noun after it."""
        if word in STOP:
            return None
        ends = (
            ("ая", "fn"),
            ("ую", "fa"),
            ("ае", "nn"),
            ("ыя", "pn"),
            ("а", "fn"),
            ("я", "fn"),
            ("у", "fa"),
            ("ю", "fa"),
        )
        tag = next((tag for end, tag in ends if word.endswith(end)), "mn" if word[-1] not in VOWELS else "")
        found = NOUNS.get(word)
        if found and "sn" in found[0][1]:
            tag = f"{found[0][0].gender}n"
        stem = "мінімальн" if written.lower() == "мін" else "максімальн"
        return like(written, adjective(stem)[tag]) + " " if tag in adjective(stem) else None

    @staticmethod
    def _short_form(row: str, m: re.Match[str]) -> str:
        """A short noun in the case of the word before it, or in the genitive after a noun."""
        many = "p" if row.startswith("P ") else "s"
        kind, entry, *tail = row.removeprefix("P ").split(" ", 2)
        cases = governing(before(m))
        if entry == "набярэжная":
            return "набярэжнай" if cases[:1] in {"g", "l", "i", "d"} else "набярэжная"
        if entry == "метро":
            return entry
        # "На 11:30, каб. 305".
        cases = "" if re.search(r"[\d,] $", before(m)) else cases
        if re.search(r"(?i)(?:прадугледжан\w+|(?:згодна|адпаведнасц[іь]|параўнанні) (?:з|са)) $", before(m)):
            cases = "i"
        # "Драматычны тэатр г. Мінска".
        if entry.startswith("горад") and not cases and TOWN.match(after(m)):
            cases = "g"
        case = cases[0] if cases else "n"
        if cases in {"al", "la", "gi", "ai"} and entry.startswith(
            ("вуліца", "плошча", "праспект", "горад", "бульвар", "вёска", "завулак", "паверх")
        ):
            case = {"al": "l", "la": "l", "gi": "g", "ai": "a"}[cases]
        elif cases == "al":
            case = "l"
        elif (
            not cases
            and re.search(r"(?:^|[^\w])(?:[а-яёіў]{4,}(?:я|а|і|ў|ы|е)|артыкула|арт\.) $|\d\.? $", before(m))
            and entry.startswith(("артыкул", "пункт", "горад"))
        ):
            case = "g"
        return " ".join([decline(kind, entry).form(many + case), *tail])

    def _short_noun(self, m: re.Match[str]) -> str | None:
        short = m[1].lower()
        if short == "табл" and re.search(r"\d $", before(m)):
            return None
        if short == "т" and re.match(r"\d{2,3}[- ]\d\d|80\d{8}", after(m)):
            return like(m[1], "тэлефон ")
        row = DATA["short_nouns"][short]
        # "С. 109-110", "ч. 1, 2 арт. 430".
        if (short in {"с", "стар", "стр"} and re.match(r"\d+\s?[-–—]\s?\d+(?![\w-])", after(m))) or (
            short == "ч" and re.match(r"\d\d?(?:, | і )\d\d?\s?(?:арт|ст)\.", after(m))
        ):
            row = f"P {row}"
        return like(m[1], self._short_form(row, m)) + " "

    def _tail_short(self, m: re.Match[str]) -> str | None:
        """Such as "Мінская вобл.", "у Брэсцкім р-не": the case of the adjective before it."""
        if not (adj := re.search(r"([А-ЯЁІЎа-яёіў]+) $", before(m))) or not ADJECTIVE.fullmatch(low := adj[1].lower()):
            return None
        kind, _, entry = DATA["tail_shorts"][m[1]].partition(" ")
        word = decline(kind, entry)
        ends = {"ая": "n", "ую": "a", "ай": "g", "ой": "g", "ага": "g", "ога": "g", "аму": "d", "ым": "l", "ім": "l"}
        case = next((case for end, case in ends.items() if low.endswith(end)), "n")
        if low.endswith("ай"):
            case = "l" if governing(before(m)[: adj.start()]) in {"la", "al", "l"} else "g"
        return word.form(f"s{case}") + ("." if m[2] else "")

    @staticmethod
    def _name_case(name: str, more: str) -> str:
        """The case of a man's name by its ending: "Тамаша", "Аўгустыну"."""
        word = name if len(name.rstrip(".")) > 1 else (re.findall(r"[А-ЯЁІЎ][а-яёіў’']{2,}", more) or [""])[0]
        ends = DATA["name_cases"]
        return next((case for end, case in ends if word.endswith(end)), "n")

    def _title(self, m: re.Match[str]) -> str | None:
        row = DATA["titles"][m[1].lower()]
        short, name = m[1], m[2]
        if "." not in m[0] and short.lower() != "д-р":
            return None
        women = DATA["female"].split()
        if row == "свят":
            if name in women or name in {"Троіцы", "Троіца", "Тройцы", "Сафіі", "Сафія"}:
                return like(short, adjective("свят", stressed=True)["fg" if name[-1] in "ыі" else "fn"]) + " "
            return like(short, adjective("свят", stressed=True)["m" + self._name_case(name, "")]) + " "
        kind, _, entry = row.partition(" ")
        return like(short, decline(kind, entry).form("s" + self._name_case(name, m[3]))) + " "

    @staticmethod
    def _called(m: re.Match[str]) -> str:
        """Such as "Так званы" goes with the word after it."""
        word = m[2].lower()
        ends = DATA["called"]
        return like(m[1], "так зван") + next((said for end, said in ends if word.endswith(end)), "ы") + " "

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if not written.isupper() or "." in written else None)
        if said is None:
            return None
        ends = (
            written.endswith(".")
            and written.lower() in ENDERS
            and re.match(r"\s*(?:$|\n|[»”\")]*\s+[А-ЯЁІЎA-Z«„])", after(m))
        )
        return like(written, said) + ("." if ends else "")

    # ---- English ----

    def _english(self, number: int) -> str:
        if number < 20:
            return ENGLISH["ones"][number]
        if number < 100:
            return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
        name, size = ("thousand", 1000) if number >= 1000 else ("hundred", 100)
        return f"{self._english(number // size)} {name}" + (f" {self._english(number % size)}" if number % size else "")

    @staticmethod
    def _is_english(m: re.Match[str]) -> bool:
        around = f"{re.split(r'[.!?]\s|\n', before(m))[-1]} {re.split(r'[.!?]\s|\n', after(m))[0]}"
        words = re.findall(r"[a-z']+", around.lower())
        return not re.search("[Ѐ-ӿ]", around) and sum(word in ENGLISH["words"] for word in words) > 1
