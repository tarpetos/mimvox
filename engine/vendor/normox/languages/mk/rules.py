"""Macedonian: the number takes the gender of the noun after it, and a single thing after it makes it an ordinal."""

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
UNITS, MONEY, BIG, PER, DAYS = DATA["units"], DATA["money"], DATA["big"], DATA["per"], DATA["days"]
WORDS, ENDERS, ENGLISH, NEAR = DATA["words"], set(DATA["enders"]), DATA["english"], DATA["near"]
NOUNS = {word: gender for gender, words in DATA["nouns"].items() for word in words}
PERSONS, HURT, STOP = set(DATA["persons"]), set(DATA["hurt"]), set(DATA["stop"])
ALWAYS, ONES, ROMAN_NOUNS = (
    {word: gender for gender, words in kinds.items() for word in words}
    for kinds in (DATA["ordinal"]["always"], DATA["ordinal"]["ones"], DATA["roman"])
)
ROMAN_NOUNS |= dict.fromkeys(["олимписки", "летни", "зимски", "медитерански"], "games")
MONTHS = DATA["months"]
FULL_MONTHS = [
    *("јануари", "февруари", "март", "април", "мај", "јуни"),
    *("јули", "август", "септември", "октомври", "ноември", "декември"),
]


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])})(?!\w){rest}$")


# A number: "1.200.000", "1 200 000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[а-џa-z\d(,;:/)+]))?"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º˚²³])|(?![\w²³]|-\w|\.\w))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or name.isupper())})"
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[€$£])(?=[Ѐ-Я](?:[а-џ]|\s))|(?!\w|-[^\W\d_]))"
BIGS = rf"(?:{longest_first(BIG)})(?!\w|\.\s?лаж)"
PERS = rf"(?:\.?\s?/\s?({longest_first(PER)})(?!\w))?"
MONTH = (
    rf"(?:(?i:{longest_first(FULL_MONTHS)})|(?i:{longest_first(name for name in MONTHS if name != 'мај')})\.?)(?!\w)"
)
YEAR = r"(?:1\d|20)\d\d"
YEAR_WORD = r"(?:\s?(?:(година(?:та)?)(?!\w)|(?:год|god|г)(?!\w)\.?))"
DAY = rf"(?:{longest_first(DAYS)})"
FULL_DAY = r"(?:понеделник|вторник|среда|четврток|петок|сабота|недела)"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = r"(?:\s?(?:(часот|часа|час)|ч|h)(?!\w)" + STOP_SIGN + ")"
SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:е|за|на|број|бр|ми|нарачка|сметка)\b[^\w\n]{0,3}){0,3}")
CALL = near("call", r" (?:на |бројот |број )?")
RATED = near("rated", r"[^.!?\n]{0,20}")
SHOTS = re.compile(
    r"(?i)(?<!\w)(?:слободни|кат:?|спрат|погоди|погодил\w?|шут\w*|шутираше|точни|точно|положи|положија|реши)(?!\w)[^.!?\n]{0,20}$"
)
SHOTS_AFTER = re.compile(r" (?:од далечина|за три|за два|за тројка|тројки|слободни|пенали|точни|шутеви|поени)(?!\w)")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
RESULT = re.compile(
    r"(?i)(?<!\w)(?:резулт?ат\w*|разлика\w*|победа\w*|победија|победи|поразија|порази|поразен\w*|пораз\w*|изгуби\w*|загуби\w*"
    r"|водеа|водеше|водство|полувреме\w*|четвртина\w*|сет|сетот)(?!\w)[^.!?\n]{0,25}?(?<!во)(?<!околу)(?<!почеток)[ (]$"
)
RACE = near("race", r"[^.!?\n]{0,30}")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"\W{{0,3}}(?:{longest_first(NEAR['screen'])})(?!\w)")
ON_DAY = re.compile(rf"(?i)(?<!\w)(?:на|ден|датум|дата|{FULL_DAY}|роден\w?|до|од)[ :,(]*$")
SINCE = re.compile(r"(?i)(?<!\w)(?:од|до)[ :]*$")
IN_YEAR = re.compile(
    r"(?i)(?<!\w)(?:во|од|до|на|кон|пред|по|околу|есен|пролет|лето|зима|крајот на|почетокот на|и|р\.|(?:19|20)\d\d,) $"
)
BETWEEN = re.compile(r"(?i)(?<!\w)(?:по)?меѓу $")
AT = re.compile(r"(?i)(?<!\w)(?:во|од|до|околу|по|после|пред|во околу|почеток во|покажува|часот е) $")
BIBLE = re.compile(
    r"(?:Псал\w*|Пс\.|Матеј|Мат\.|Марко|Лука|Јован|Дела|Римјаните|Рим\.|Кор(?:интјаните|\.)|Тим(?:отеј|\.)|Петар|Битие"
    r"|Исаија|Изреки|Откровение|Евреите|Галатјаните|Ефешаните) (?:[\d:,;\s–-]*[;,] ?)?$"
)
AGED = re.compile(r"(?i)(?<!\w)(?:возраст|јас|бебето|детето|син ми|ќерка ми|стар|стара|имам)(?!\w)[^.!?\n]{0,8}$")
# "Епизода 5 сезона 2" counts from the noun before.
COUNTED_BEFORE = re.compile(rf"(?i)(?<!\w)(?:{longest_first([*ALWAYS, 'книга', 'том', 'член', 'став'])}) $")
KINGS = re.compile(rf"(?<!\w)(?:({longest_first(DATA['queens'])})|(?:{longest_first(DATA['kings'])})) $")
BARE_ENGLISH = {word for word in NEAR["english"] if word != "a"}

ORDINALS = {
    "нула": "нулт",
    "еден": "прв",
    "два": "втор",
    "три": "трет",
    "четири": "четврт",
    "шест": "шест",
    "седум": "седм",
    "осум": "осм",
    "двесте": "двестот",
    "триста": "тристот",
    "илјада": "илјадит",
    "илјади": "илјадит",
}
HUNDREDS = [
    *("", "сто", "двесте", "триста", "четиристотини", "петстотини"),
    *("шестотини", "седумстотини", "осумстотини", "деветстотини"),
]
ROMAN_LETTERS = str.maketrans("ІХ", "IX")
SIZES = [
    (10**12, "билион", "билиони", "m"),
    (10**9, "милијарда", "милијарди", "f"),
    (10**6, "милион", "милиони", "m"),
    (1000, "илјада", "илјади", "f"),
]
TABLES = {"m": "%spellout-cardinal-masculine", "f": "%spellout-cardinal-feminine", "n": "%spellout-cardinal-neuter"}
PEOPLE = {"два": "двајца", "три": "тројца", "четири": "четворица"}
PARTS = {2: "половин", 3: "третин", 4: "четвртин"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
SUMS = (
    dict.fromkeys("-−–", "минус")
    | dict.fromkeys("xXхХ×*", "по")
    | dict.fromkeys("÷/:", "поделено со")
    | {"+": "плус", "=": "е еднакво на", "≈": "приближно", ">": "поголемо од", "<": "помало од"}
    | {"≥": "поголемо или еднакво на", "≤": "помало или еднакво на"}
)
SITES = r"mk|com|net|org|info|eu|rs|bg|io|edu|gov|мкд|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
# What an ordinal or a counted word has after its hyphen, and how the whole word ends.
ENDINGS = {
    **dict.fromkeys(("ви", "ри", "ти", "ми"), "и"),
    **dict.fromkeys(("ва", "ра", "та", "ма"), "а"),
    **dict.fromkeys(("во", "ро", "то", "мо"), "о"),
    **dict.fromkeys(("виот", "риот", "тиот", "миот", "от", "иот"), "иот"),
    **dict.fromkeys(("вата", "рата", "тата", "мата", "ата"), "ата"),
    **dict.fromkeys(("вото", "рото", "тото", "мото", "ото"), "ото"),
    **dict.fromkeys(("вите", "рите", "тите", "мите", "ите"), "ите"),
}
FEMININE = re.compile(r"\w*(?:ии|ки|ости|ини|ави|жби|дби|вки)")
FEMININE_ITSI = re.compile(rf"\w*(?:{longest_first(DATA['fem_nitsi'])})ници|\w*(?:лици|рици|вици)")
ADJECTIVE = re.compile(
    rf"(?:{longest_first(DATA['adjectives'])})|\w{{2,}}(?:ск|чк|шк|[а-ж]?н|ен|ан|ат|ет|ит|ив|ав|ест|ов|ев|ш)(?:и|а|о)"
    r"|\w{3,}(?:ски|чки|шки|ен|ен)"
)


# Not "-ачи": many machines end like this.
PERSON_ENDS = re.compile(r"\w{3,}(?:(?<!л)исти|џии|(?<!каза)(?<!вига)(?<!чини)(?<!числи)(?<!множи)тели)")


TO_CYRILLIC = dict(zip("abvgdezijklmnoprstufhcxq", "абвгдезијклмнопрстуфхцхќ", strict=True)) | {
    "ch": "ч",
    "sh": "ш",
    "zh": "ж",
    "nj": "њ",
    "lj": "љ",
    "dz": "ѕ",
    "dj": "џ",
    "gj": "ѓ",
    "kj": "ќ",
    "w": "в",
    "y": "ј",
}
LATIN = re.compile("|".join(sorted(TO_CYRILLIC, key=len, reverse=True)))

# What long numbers belong to, and where a day, a time or a result stands: "да платите до 25.", "пораз (0-2)".
NUMBERED_LONG = re.compile(
    r"(?i)(?<!\w)(?:договор|фактур|нарачк|картичк|полис|пратк|предмет)\w*:? (?:(?:бр\.?|број|№):? ?)?$"
)
OTHER_DAY = re.compile(r"(?i)(?<!\w)(?:пон|вто?|сре|чет|саб|нед)(?!\w)")
AFTER_DAY = re.compile(rf"(?i)(?<!\w)(?:{FULL_DAY}|{DAY}\.?):? $")
DEADLINE = re.compile(
    r"(?i)(?<!\w)(?:рок(?:от)?(?!\w)|плат|плаќ|пријав|предад|врат|најдоцна|испрат|јавете)"
    r"[^.!?\n]{0,40}(?<!\w)(?<!\d )до $"
)
MATCH = re.compile(
    r"(?i)(?<!\w)(?:пораз|побед|натпревар|лиг[аи]|фудбал|кошарк|ракомет|гол(?!ем)|реми|гостув|домашн|првенств)"
)
AGED_ROW = re.compile(r"(?i)(?<!\w)(?:дец|бебе|возраст|годин|месец)\w*[^.!?\n]{0,15}$")
TEAMS = re.compile(r"(?:^|[\n:,;(] ?)[Ѐ-Я][\w.]+(?: [Ѐ-Я]\w+)? ?[-–] ?[Ѐ-Я][\w.]+(?: [Ѐ-Я]\w+)? $")
EVENT = r" (?:финале|натпревар|концерт|средба|состанок|претстава|проекција|старт|почеток|ќе|почнува|игра)"
LIMITED = (
    "ширина|висина|должина|дебелина|длабочина|температура|цена|брзина|тежина|возраст|растојание|број|вредност|моќност"
    "|притисок|сума|количина|нарачка|плата|волумен|време|капацитет|дијаметар|површина|рок|потрошувачка|напон|носивост"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def cyrillic(word: str) -> str:
    """A Macedonian word that somebody typed in Latin letters, as it stands in the lists."""
    if not word.isascii():
        return word
    return LATIN.sub(lambda m: TO_CYRILLIC[m[0]], word)


def guess(word: str) -> str:
    """The gender of a noun by its ending, one or many."""
    if word.endswith(("ови", "еви")):
        return "m"
    if word.endswith("ници"):
        return "f" if FEMININE_ITSI.fullmatch(word) else "m"
    if word.endswith("и"):
        return "f" if FEMININE.fullmatch(word) else "m"
    if word.endswith(("о", "е", "ња", "шта")):
        return "n"
    return "f" if word.endswith(("а", "ост")) else "m"


def noun(text: str) -> tuple[str, bool] | None:
    """The gender of the noun after a number, past its adjectives, and whether it is a man or a mixed group."""
    words = [
        cyrillic(word.lower())
        for word in re.findall(r"\s([^\W\d_]+(?:-[^\W\d_]+)*)", re.split(r"[^\w\s-]|\d", text)[0])
    ]
    last = None
    for n, word in enumerate(words[:4]):
        if word in STOP:
            break
        if (word in PERSONS and word not in HURT) or PERSON_ENDS.fullmatch(word):
            return "m", True
        if word in NOUNS:
            return NOUNS[word], False
        # The form after a number: "два молива".
        many = re.sub("ки$", "ци", word[:-1] + "и") if word.endswith("а") else ""
        if many and (NOUNS.get(word[:-1]) == "m" or NOUNS.get(many) == "m" or many in PERSONS):
            return "m", False
        more = n + 1 < len(words) and words[n + 1] not in STOP
        last = "m" if word in HURT else guess(word), word in HURT
        if not (more and (word in HURT or ADJECTIVE.fullmatch(word))):
            return last
    return last


def is_one(number: int) -> bool:
    return number % 10 == 1 and number % 100 != 11


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,\d00)(?:\.\d+)?", digits):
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
    words = re.findall(r"[a-z']+", around.lower())
    return not re.search("[Ѐ-ӿ]", around) and sum(word in BARE_ENGLISH for word in words) > 1


def is_moved(m: re.Match[str]) -> bool:
    """Whether "from 13h to 14.30" is of the clock: "from 5.24 to 5.16" can be a price."""
    return bool(re.search(r"\d\s?[:ч]", m[0])) or (min(int(m[2]), int(m[4])) > 6 and m[0][-1] in "05")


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
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "бр. 5" ends no sentence."""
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
            START + r"(\d\d?(?:,\d\d?){2,})-(?=[а-џ]{4})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20 април".
        yield rf"(?m)^[-–—](?=\d\d?\s?{MONTH})", lambda m: m[0]
        # "Земете 11 - тоа ќе биде".
        yield (
            START + r"(\d{1,3}) ([-–]) (?=(?:тоа|ова)(?!\w))",
            lambda m: f"{self._say(m[1])} {m[2]} ",
        )
        yield (
            START + r"([1-9])00-?т?ини(?!\w)",
            lambda m: {"1": "стотини", "2": "двестотини", "3": "тристотини"}.get(m[1], HUNDREDS[int(m[1])]),
        )
        # "41 x 40 x 20in".
        yield (
            rf"(?<=[xх×*] )({N})\s?in(?!\w)|(?<=\d[xх×*])({N})\s?in(?!\w)",
            lambda m: f"{self._number(m[1] or m[2])} инчи",
        )
        # "HP" is also a brand: "над 100 HP ProLiant сервери".
        yield START + r"(\d+)(?= HP [A-Z][a-z])", lambda m: self._say(m[1])
        yield (
            START + rf"({N})\s(жит|бр)\.(?!\w|\s?\d)",
            lambda m: (
                f"{self._number(m[1])} "
                + ("жители" if m[2] == "жит" else "број" if m[1] == "1" else "броја")
                + ("." if re.match(r"\s*$|\s+[Ѐ-Я]", after(m)) else "")
            ),
        )
        yield (
            START + r"1(?= сезона(?!\w))",
            lambda m: "една" if re.search(r"(?i)(?<!\w)(?:возен|носен|корист|играно)\w* $", before(m)) else None,
        )
        yield (
            rf"(?<![\w.])(?<!\d )(?<!\d)([Мм]ин|[Мм]акс)\.\s?(?=({LIMITED})(?!\w))",
            lambda m: (
                f"{m[1][0]}{'иним' if m[1][-1] == 'н' else 'аксим'}ал"
                + {"f": "на", "n": "но"}.get((noun(f" {m[2]}") or "m")[0], "ен")
                + " "
            ),
        )
        yield (
            r"(?<![\w.])([IVXІХ]{1,4})\.?\s?([а-ѓ])(?= (?:одделение|клас))",
            lambda m: (
                f"{self._nth(number, 'о' if after(m)[1] == 'о' else 'и')} {m[2]}"
                if (number := from_roman(digits := m[1].translate(ROMAN_LETTERS))) < 10 and roman(number) == digits
                else None
            ),
        )
        # "Пет" is also five.
        yield (
            r"(?i)(?<![\w.-])(?<!\w [-–—−] )пет(?=:?\s\d\d?(?:[:.]\d\d|\s?ч)(?!\w))",
            lambda m: (
                self._day(m[0])
                if OTHER_DAY.search(before(m) + "|" + after(m)) or re.search(r"(?:^|[,;(\n]\s?)$", before(m))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\s?ч(?!\w)(?!\s?[-–])" + STOP_SIGN,
            lambda m: f"{self._say(m[1])} часот" if AFTER_DAY.search(before(m)) else None,
        )
        # "Од 13ч на 14.30", "од 11.30 финале".
        yield (
            (
                rf"(?<!\w)([Оо]д) {HOUR}(?:[.:]{MINUTES}|\s?ч\.?) на {HOUR}(?:[.:]{MINUTES}|\s?ч\.?)"
                rf"(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            lambda m: (
                f"{m[1]} {self._clock(m[2], m[3])} на {self._clock(m[4], m[5])}"
                + (" часот" if (m[5] or "00") == "00" else "")
                if is_moved(m)
                else None
            ),
        )
        yield (
            rf"(?<=(?<!\w)[Оо]д ){HOUR}\.(15|30|45)(?={EVENT}(?!\w))",
            lambda m: self._clock(m[1], m[2]) if int(m[1]) > 6 else None,
        )
        # "Акција до 30.11: стек", "од 27.12 до 5.1".
        yield (
            START + r"(\d\d?)\.(1[0-2]|0?[1-9]) до (\d\d?)\.(1[0-2]|0?[1-9])(\.)?(?![\w%]|[.,:/-]?\d)"
            rf"(?!\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK}))",
            lambda m: (
                f"{first} до {last}" + ("." if m[5] and re.match(r"\s*$|\s+[Ѐ-Я]", after(m)) else "")
                if max(int(m[1]), int(m[3])) > 24
                and re.search(r"(?i)(?<!\w)од $", before(m))
                and (first := self._date(m[1], m[2]))
                and (last := self._date(m[3], m[4]))
                else None
            ),
        )
        yield (
            START + r"([12]?\d|3[01])\.(1[0-2])(?=(:)\s|,?\s*$|,\s|\s[а-џ])",
            lambda m: (
                self._date(m[1], m[2])
                if (m[3] and not before(m).strip())
                or (
                    re.search(r"(?i)(?<!\w)до $", before(m))
                    and (m[3] or int(m[1]) > 24)
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                    and not noun(after(m))
                )
                else None
            ),
        )
        # "Да платите до 25.", "пријави до 15. Благодарам".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH})[Ѐ-Я])",
            lambda m: f"{self._nth(m[1])}." if DEADLINE.search(before(m)) and is_date(m[1], "1") else None,
        )
        # Results: "пораз од Брајтон (0-2)", "Вардар - Пелистер 0-2".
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
        yield (
            r"(?<![\w/:.,-])0?0(?::00)?\s?[-–]\s?24(?::00)?(?![\w/:]|[.,]\d)",
            lambda _: "нула до дваесет и четири часот",
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "дваесет и четири седум"
        # The months of a contract, "3 м. + 6м.", and the days between two doses.
        yield (
            START + r"(\d\d?)\s?м\.(?=\s?[+)]|\s(?:со|и)\s)",
            lambda m: (
                f"{self._say(m[1])} {'месец' if is_one(int(m[1])) else 'месеци'}"
                if re.search(
                    r"(?i)(?<!\w)(?:договор\w*|определено|стаж|пробн\w+)(?!\w)[^.!?\n]{0,20}(?:\d\s?м\.\s?\+\s?)*$",
                    before(m),
                )
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\sден(\.)?(?!\w)",
            lambda m: (
                f"{self._say(m[1])} {'ден' if is_one(int(m[1])) else 'дена'}"
                + ("." if m[2] and re.match(r"\s*$|\s+[Ѐ-Я]", after(m)) else "")
                if re.search(r"(?i)(?<!\w)(?:доза|дози|терапија|вакцина)(?!\w)[^.!?\n\d]{0,20}$", before(m))
                else None
            ),
        )
        # "VIII-б" is a class.
        yield (
            r"(?<![\w-])([IVXІХ]{1,4})-([а-ѓ])(?![\w-])",
            lambda m: (
                f"{self._nth(number, 'о')} {m[2]}"
                if (number := from_roman(digits := m[1].translate(ROMAN_LETTERS))) < 10 and roman(number) == digits
                else None
            ),
        )
        yield (
            r"(?<![\w.,-])(\d{2,3})\s?Ф(?!\w)",
            lambda m: (
                f"{self._say(m[1])} степени Фаренхајтови"
                if re.search(r"(?i)\d\s?[°º]?[СC]\s?/\s?$|(?:температур|степени)[^.!?\n]{0,30}$", before(m))
                else None
            ),
        )
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "ѕвезда", "#": "тараба"}.get(part) or self._spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(389|[1-9]\d{0,2})[ /-]*((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)",
            lambda m: (
                f"плус {self._spell(m[1])}, "
                + self._groups(re.sub(r"^(7\d)(\d{6})$", r"\1 \2", m[2]) if m[1] == "389" else m[2])
            ),
        )
        yield (
            (
                r"(?<![\w.,/:-])\(?0(?:2|[347]\d)\)?[ /-]{0,3}(?:\d{3,4}|\d \d{3})[ /-]?\d{3}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])389[ /-]?(?:7\d|2)[ /-]?\d{3,4}[ /-]?\d{3}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])0[37]\d[ /-]{1,3}\d\d(?:[ -]\d\d){2}(?!\w|[.,/-]\d)"
            ),
            lambda m: self._groups(m[0]),
        )
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH}|{YEAR_WORD})", after(m))
                and not re.fullmatch(rf"{YEAR}[-/]\d{{2,4}}", m[0])
                else None
            ),
        )
        # The help lines of other countries, where somebody calls them.
        yield r"(?<!\w)(?:911|999)(?!\w|[.,]\d)", lambda m: self._spell(m[0]) if CALL.search(before(m)) else None
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield START + r"\d{3}[- ]\d{3}[- ]\d{3,4}" + END, self._long_phone

    def _dates(self) -> Iterable[Step]:
        nth = r"(?:\.|\s?-?\s?(?:ви|ри|ти|ми)(?!\w))?"
        year = rf"(?:,?\s?({YEAR})(?:-?(?:та|ма|ва|ра|тата)(?!\w))?(?![\w%]|[.,/:-]\d){YEAR_WORD}?)?"
        yield (
            rf"(?i)(?<![\w-])({DAY}|{FULL_DAY})\.?{DASH}({DAY}|{FULL_DAY})(?!\w)" + STOP_SIGN,
            lambda m: f"{self._day(m[1])} до {self._day(m[2])}",
        )
        # "Пон/сре/пет".
        yield (
            rf"(?i)(?<![\w/-])(?:{DAY}|{FULL_DAY})(?:/(?:{DAY}|{FULL_DAY}))+(?![\w/])",
            lambda m: ", ".join(self._day(name) for name in m[0].split("/")),
        )
        # "До 29 овој месец".
        yield (
            START + r"(\d\d?)(?= (?:овој|истиот|следниот|тековниот|минатиот) месец(?!\w))",
            lambda m: self._nth(m[1]) if is_date(m[1], "1") else None,
        )
        # "Пет" is also five.
        yield (
            rf"(?i)(?<![\w-])(?!пет(?!\.))({DAY})(?!\w)(?:\.(?=\s*[а-џ\d(,;:/])|(?=[,;:]?\s?\d|\s(?:и|во|од)\s|,|\s*$))",
            lambda m: self._day(m[1]),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)(?:[/.]\s?(\d\d?))?\.?(?:({YEAR})\.?)?({DASH}|/|\sдо\s|\sи\s)(\d\d?)\.\s?(\d\d?)\.\s?({YEAR})"
            + rf"(?!\w|[.,/:-]\d){YEAR_WORD}?",
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)\.\s?(\d\d?)\.?{DASH}(\d\d?)\.\s?(\d\d?)\.(?!\d)",
            lambda m: (
                f"{first} до {last}" if (first := self._date(m[1], m[2])) and (last := self._date(m[3], m[4])) else None
            ),
        )
        yield (
            START
            + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)(?!(?!г(?:од(?:ина)?)?(?!\w))[^\W_]|[.,:/-]\d){YEAR_WORD}?",
            lambda m: (
                None if len(m[4]) == 2 and VERSION.search(before(m)) else self._date(m[1], m[3], m[4], m[5] or "година")
            ),
        )
        yield (
            START + rf"(\d\d?)[./]\s?(I{{1,3}}|I?V|VI{{1,3}}|I?X|XI{{1,2}})[./]\s?({YEAR})(?!\w){YEAR_WORD}?",
            lambda m: self._date(m[1], str(from_roman(m[2])), m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)\.\s?(\d\d?)(\.)?(?![^\W_]|[.,:/-]\d|\.\s?\d)",
            lambda m: self._short_date(m) if ON_DAY.search(before(m)) else None,
        )
        # "(28.04.)" needs no word before it.
        yield (
            START + r"(\d\d)\.(0[1-9]|1[0-2])\.(?=\)|\s?[-–,]|\s[а-џ])",
            lambda m: self._date(m[1], m[2]) if not VERSION.search(before(m)) else None,
        )
        yield (
            START + r"(\d\d?)(?:\.(0[1-9]|1[0-2]))?\.?\s?[-–]\s?(\d\d?)\.(0[1-9]|1[0-2])(?!\w|\.?\d|\s?%)" + STOP_SIGN,
            self._date_range_of_days,
        )
        yield (
            START + rf"(0[1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{FULL_MONTHS[int(m[1]) - 1]}{self._of(m[2])}"
                if m[1][0] == "0"
                and not re.search(r"(?i)(?:бр(?:ој)?|№|весник\w*|закон\w*|одлука\w*)[^а-џ]*$", before(m))
                else None
            ),
        )
        # "May 07, 2021" on a Macedonian page.
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['months'])}) (\d\d?),? ({YEAR})(?![\w])",
            lambda m: self._date(m[2], str(ENGLISH["months"].index(m[1]) + 1), m[3]),
        )
        yield (
            START + r"(\d\d?)/(\d\d?)" + END,
            lambda m: (
                self._date(m[1], m[2])
                if ON_DAY.search(before(m)) and int(m[2]) > 2 and m[0] not in {"1/3", "2/3", "1/4", "3/4"}
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth}\s?({MONTH}){year}{DASH}(\d\d?){nth}\s?({MONTH}){year}",
            lambda m: (
                f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3], m[4])} до "
                f"{self._nth(m[5])} {self._month(m[6])}{self._of(m[7], m[8])}"
                if is_date(m[1], "1") and is_date(m[5], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth}(?:({DASH}|/)|(,\s|\s(?:и|или|до|и до)\s))(\d\d?){nth}\s?({MONTH}){year}",
            lambda m: (
                f"{self._nth(m[1])}{m[3] or (' и ' if BETWEEN.search(before(m)) else ' до ')}{self._nth(m[4])}"
                f" {self._month(m[5])}{self._of(m[6], m[7])}"
                if is_date(m[1], "1") and is_date(m[4], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){nth}(?:\s?|-)({MONTH}){year}",
            lambda m: f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3], m[4])}" if is_date(m[1], "1") else None,
        )
        yield (
            rf"(?<![\w-])({MONTH}){DASH}({MONTH})(?:\s({YEAR})(?![\w%]|[.,/:-]\d){YEAR_WORD}?)?",
            lambda m: f"{self._month(m[1])} до {self._month(m[2])}{self._of(m[3], m[4])}",
        )
        yield (
            rf"(?<![\w-])({MONTH})\s({YEAR})(?:-?(?:та|ма|ва|ра|тата)(?!\w))?(?![\w%]|[.,/:-]\d){YEAR_WORD}?",
            lambda m: f"{self._month(m[1])}{self._of(m[2], m[3])}",
        )
        yield (
            START + rf"({YEAR})(?:{YEAR_WORD})?({DASH}|\s(?:и|до|или)\s)({YEAR}|\d\d)(?!\w|[.,/:-]\d){YEAR_WORD}?",
            self._years,
        )
        yield (
            START + rf"({YEAR})/({YEAR}|\d\d)(?![^\W_]|[.,:/-]\d){YEAR_WORD}?",
            lambda m: (
                self._season(m[1], m[2], m[3] or ("година" if re.search(r"\d\s?г", m[0]) else None))
                if (int(m[1]) + 1) % 100 == int(m[2]) % 100 and not re.search(r"(?i)бр(?:ој)?\.? $", before(m))
                else None
            ),
        )
        # "2014 година", "146 година п.н.е.", but "21 година" is an age.
        yield (
            START + rf"(\d{{1,4}})(?:-?(?:та|ма|ва|ра|тата)(?!\w))?{YEAR_WORD}",
            lambda m: (
                f"{self._nth(m[1], 'а')} {m[2] or 'година'}"
                if re.fullmatch(YEAR, m[1])
                or (m[2] and not is_one(int(m[1])))
                or re.match(r"\s(?:п|пр)\.\s?н\.\s?е", after(m))
                else None
            ),
        )
        yield (
            START + rf"({YEAR})(?![\w%]|[.,/:]\d|\s?[-–—]\s?\d|[-–—]\w)",
            lambda m: (
                self._nth(m[1], "а")
                if (
                    (
                        IN_YEAR.search(before(m))
                        and self._ends_year(after(m), sure=before(m)[-3:].lower() == "во " or "1900" < m[1] < "2036")
                    )
                    or (
                        "1700" < m[1] < "2036"
                        and (
                            # "Шведска 2006", "Хилсборо 1989:", "беше 1998".
                            (
                                re.search(r"(?:^|\s)[Ѐ-Я][а-џ]{3,} $", before(m))
                                and self._ends_year(after(m), sure=True)
                                # The name of a building project: "Скопје 2014".
                                and not (m[1] == "2014" and before(m).endswith("Скопје "))
                                and not re.match(r"\s?[+*x×]|\s[а-џ]", after(m))
                            )
                            or (
                                re.search(r"(?<!\w)(?:беше|за|[а-џ]{2,}\.) $", before(m))
                                and re.match(r"\s*$|,|\)| [-–] ", after(m))
                            )
                        )
                    )
                    or (re.match(r"\s(?:ќе|беше)\s", after(m)) and re.search(r"(?:дека|но|а|зашто) $", before(m)))
                )
                and m[1][-2:] != "00"
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        time = rf"{HOUR}\s?[:.]\s?{MINUTES}"
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: self._verses(m[1], m[2]) if BIBLE.search(before(m)) else None,
        )
        yield (
            START + rf"{HOUR}(?:([:.,]){MINUTES}(?!\d))?{O_CLOCK}?(?:{DASH}|\s(?:до|и)\s){HOUR}(?:([:.,]){MINUTES})?"
            rf"(?![\d%]|[.,:/]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})(?<![чh])(?<!часа)|\s?мин){O_CLOCK}?(?!\w)",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (
                    f"{self._say(m[1])} часот, "
                    if len(m[1]) == 2 and m[1] != "00"
                    else f"{self._some(m[1], 'ч')}, "
                    if m[1].strip("0")
                    else ""
                )
                + f"{self._some(m[2], 'мин')} и {self._some(m[3], 'сек')}"
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._some(m[1], 'мин')} и {self._decimal(int(m[2]), m[3])} секунди"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._some(m[1], 'мин')} и {self._some(m[2], 'сек')}"
                if int(m[1]) > 24 and re.search(r"(?i)(?<!\w)(?:за|време|времето|трае) $", before(m))
                else None
            ),
        )
        # "11.4.2023 20:26" would sound like one number.
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield START + rf"{HOUR},\s?{MINUTES}(?=\sчас(?:от)?(?!\w))", lambda m: self._clock(m[1], m[2])
        yield START + rf"{HOUR},(00|15|30|45)\s?ч(?!\w)" + STOP_SIGN, lambda m: f"{self._clock(m[1], m[2])} часот"
        yield START + time + O_CLOCK, lambda m: f"{self._clock(m[1], m[2])} часот"
        yield (
            rf"(?:{START}|(?<=[а-џ]/)){HOUR}:{MINUTES}" + END,
            lambda m: (
                self._clock(m[1], m[2]) + (" часот" if m[2] == "00" else "")
                if not RATIO.search(before(m)) and not RESULT.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\.{MINUTES}(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})|\s(?:до|и)\s\d)",
            lambda m: (
                self._clock(m[1], m[2]) + (" часот" if m[2] == "00" else "")
                if (AT.search(before(m)) or re.search(r"\d:\d\d(?:,| и) $", before(m)))
                and (m[2][1] in "05" or before(m)[-3:].lower() == "во ")
                and not noun(after(m))
                and not VERSION.search(before(m))
                else None
            ),
        )
        # "Во 20 ч", but "за 24 ч".
        yield (
            START + rf"{HOUR}\s?(?:ч|h)(?!\w)" + STOP_SIGN,
            lambda m: (
                f"{self._say(m[1])} часот"
                if (AT.search(before(m)) and m[1] != "24") or re.search(r"(?i)почеток:? $", before(m))
                else None
            ),
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5-ти", "90-тите", "16-те", "40-ина", "25-годишна", "81-ен"."""
        yield (
            START + rf"(\d+)(?:\s?[-–]\s?|(?<=\d))({longest_first(ENDINGS)})(?!\w)",
            self._ending,
        )
        yield (
            START + r"(\d+)\s(тата|тите|тиот|та|виот|вата|риот|рата)(?!\w)",
            lambda m: self._nth(m[1], ENDINGS[m[2]]),
        )
        yield START + r"(\d+)\s?-?\s?те(?!\w)", lambda m: self._definite(m[1], (noun(after(m)) or "m")[0])
        yield START + r"(\d+)-(ен|на|но)(?!\w)", lambda m: self._say(m[1], {"ен": "m", "на": "f", "но": "n"}[m[2]])
        yield START + r"(\d+)\s?-?\s?(?:ј?ца|рица|мина)(та)?(?!\w)", self._group
        yield (
            START + r"(\d*0|[1-9]\d?)\s?-?\s?(т?ина)(?!\w)",
            lambda m: "стотина" if m[1] == "100" else f"{self._say(m[1])}ина" if int(m[1]) > 4 else None,
        )
        yield (
            START + r"([1-9]|10|[125]00)-?к(а|и|ата|ите)(?!\w)",
            lambda m: (
                HUNDREDS[int(m[1]) // 100].removesuffix("стотини").removesuffix("сто").removesuffix("сте")
                + "стотк"
                + m[2]
                if len(m[1]) == 3
                else ["единиц", "двојк", "тројк", "четворк", "петк", "шестк", "седумк", "осумк", "деветк", "десетк"][
                    int(m[1]) - 1
                ]
                + m[2]
            ),
        )
        yield (
            START + r"(\d+)\s?[-–]\s?(\d+)(?:\s?-\s?|\s)(годиш\w+)",
            lambda m: f"{self._say(m[1])} до {self._stem(m[2], m[3])}{m[3]}",
        )
        yield START + r"([1-9])\s?-?\s?соб(?:\.|(?!\w))", lambda m: f"{self._stem(m[1], 'соб')}собен"
        yield (
            START + r"(\d+)(?:\s?[-–]\s?|\s(?=годиш|процент(?:ен|н)|степен(?:ен|н)))([а-џ]{3,})(?!\w)",
            self._compound,
        )
        yield (
            START + r"(\d{1,3})\.\s?(?=по ред)|(?<=\bе )(\d{1,2})\.\s(?=(?:во|на)\s)",
            lambda m: f"{self._nth(m[1] or m[2])} ",
        )
        # "80. минута", "54. години", "76.минута".
        yield START + r"(\d{1,3})\.(?=(минута|место|коло|век|одделение|сезона|недела)(?!\w))", self._dotted
        yield START + r"(\d{1,3})\.\s(?=([а-џ]{3,}))", self._dotted

    def _money(self) -> Iterable[Step]:
        yield START + r"(\d+) ?%-?т?(ен|на|но|ни)(?!\w)", lambda m: f"{self._say(m[1])}процент{m[2]}"
        yield (
            START + r"(\d+)[eе](?=/)|(?<![\w.,/-])(\d+)e(?!\w)|(?<![\w.,/-])(\d{2,}0)е(?!\w)",
            lambda m: self._some(m[1] or m[2] or m[3], "€", MONEY),
        )
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            rf"(?<![\w.,])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: self._amount(m[3], m[4], m[5], MONEY[m[2]], m, m[6]) if self._is_sign_first(m) else None,
        )
        yield (
            rf"{START}({N})(?:\s?{MONEYS})?(?:{DASH}({N}))?{big}\s?({MONEYS}){STOP_SIGN}{PERS}{STOP_SIGN}",
            lambda m: self._amount(m[1], m[2], m[3], MONEY[m[4]], m, m[5]),
        )
        yield r"(?<!\w)€(?!\w)", lambda _: "евро"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "долари"
        yield (
            rf"(?<=[а-џ\de])/({longest_first(PER)})(?!\w)",
            lambda m: f" {PER[m[1]]}" if re.search(r"(?:денари|евра|долари|ден|[Цц]ена|\d[eе])$", before(m)) else None,
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        yield (
            START + r"1/(2|4|8|16)[ -]?(финал\w*)",
            lambda m: {"2": "полу", "4": "четврт", "8": "осмина", "16": "шеснаесетина"}[m[1]] + m[2],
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
            START + r"(\d\d?)/(\d\d?)" + END,
            lambda m: (
                f"{self._say(m[1])} од {self._say(m[2])}"
                if (m[1] == m[2] and int(m[1]) < 21)
                or (int(m[1]) <= int(m[2]) and (SHOTS.search(before(m)) or SHOTS_AFTER.match(after(m))))
                else None
            ),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} од {self._say(m[2])}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} со {self._say(m[2])}"
                if re.search(r"(?i)притисок\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{self._say(m[1])} спрема {self._number(m[2])}" if RATIO.search(before(m)) else None,
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[A-Za-z] )(\d+)-(\d+)(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?<!\w)[A-Z][a-z]+ $", before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS})", after(m))
                and not re.fullmatch(YEAR, m[1])
                else None
            ),
        )
        yield (
            START + r"(\d\d?)/(\d{2,4}) ?(GB|ГБ|TB)(?!\w)",
            lambda m: f"{self._say(m[1])}, {self._some(m[2], m[3])}",
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (int(m[1]) < 200 or SCORE.search(before(m)))
                and not (int(m[1]) < int(m[2]) and noun(after(m)))
                else None
            ),
        )
        yield (
            START + r"\d+(?:/\d+)+" + END,
            lambda m: (" низ " if m[0].count("/") == 1 else ", ").join(map(self._number, m[0].split("/"))),
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "плус минус "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "околу "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈])(?<![a-zа-џ]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            r"(?<=\d) ?([-−–xXхХ*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)",
            lambda m: f" {'пати' if m[1] in 'xXхХ*×' else SUMS[m[1]]} ",
        )
        # "60x65", "3 x 4 м".
        yield rf"(?<=[\d″])(?:\s?({UNIT}))?\s?[xXхХ×*]\s?(?=\d)", lambda m: f" {UNITS[m[1]][1]} на " if m[1] else " на "
        yield (
            START + r"(\d+) ?[xXхХ×](?=\s[а-џa-z(]|[^\w\s]|\s?$)",
            lambda m: "еднаш" if m[1] == "1" else f"{self._say(m[1])} пати",
        )
        yield r"(?<=[^\W\d_] )[xх×] ?(?=\d)", lambda _: "по "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "повеќе од "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "помалку од "
        yield r"(?<=\s)\+(?=\s\w)|(?<=[²³\d])\+(?=[а-џ]{3})", lambda _: "плус"
        yield r"(?<=(?<![^\W_])[A-FАБВГД])\+(?!\w)", lambda _: " плус"
        yield r"[≥≤]\s?(?=\d)", lambda m: "најмалку " if m[0][0] == "≥" else "најмногу "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals."""
        numbered = longest_first(DATA["number_only"])
        yield (
            r"(?<!\w)ст\.\s?(?=\d)",
            lambda m: (
                "стан " if re.search(r"(?i)(?<!\w)(?:вл|влез|зг|зграда|бр|кат)\.?\s?\d+\w?,? ?$", before(m)) else None
            ),
        )
        # "т. 5" is a point, "Т7" a name.
        yield (
            rf"(?<![\w.])(?:((?i:{numbered}))\.\s?|((?i:бр|чл|стр|nr|no|№)) ?)(?=\d)",
            lambda m: self._like(m[1] or m[2], DATA["number_only"][(m[1] or m[2]).lower()]) + " ",
        )
        yield r"(?<!\w)(б?ул)\s(?=[Ѐ-Я][а-џ])", lambda m: WORDS[f"{m[1]}."] + " "
        yield (
            r"(?<![\w.,-])([1-3])\.?\s?(?=(?:Кор|Сол|Тим|Коринтјаните|Солунјаните|Тимотеј|Петар|Јован)(?:\.|\s\d))",
            lambda m: self._nth(m[1], "а") + " ",
        )
        yield (
            r"(?i)(?<=run )(\d+)\s?k(?!\w)|(?<![\w.,])(\d+)\s?k(?=\s(?:трка|run))",
            lambda m: f"{self._say(m[1] or m[2])} километри",
        )
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "број "
        yield START + r"([345])[gG](?!\w)", lambda m: f"{self._say(m[1])} џи"
        yield r"(?<!\w)([КкCc][ОоOo][ВвVv][ИиIi][ДдDd])\s?[-–]\s?19(?!\d)", lambda m: f"{m[1]}-деветнаесет"
        # "9to5Google".
        yield r"(?<!\w)(\d\d?)(?=to\d)|(?<=\dto)(\d\d?)(?=[A-Z]|(?!\w))", lambda m: f"{english(int(m[1] or m[2]))} "
        # A heading: "1.1 Преговорите".
        yield r"(?m)^(\d\d?)\.(\d\d?)\.?(?=\s[Ѐ-Я])", lambda m: f"{self._say(m[1])} точка {self._say(m[2])}"
        yield START + r"(\d{0,3}\d0)['’]?s(?!\w)", lambda m: self._nth(m[1], "ите")
        yield START + r"([48])[KК](?!\w)", lambda m: f"{self._say(m[1])} ка"
        yield (
            START + r"(\d+)\s?[AА](?=\s(?:струја|осигурувач|полнач|адаптер))",
            lambda m: f"{self._say(m[1])} ампери",
        )
        yield (
            START
            + rf"(\d+)(?:{DASH}(\d+))?\s?г(?!\w)"
            + STOP_SIGN
            + r"(?=(\s(?:гаранци|искуств|стаж|старост|и \d+ мес))?)",
            lambda m: (
                (f"{self._say(m[1], 'f')} до " if m[2] else "") + self._some(m[2] or m[1], "год")
                if m[3] or AGED.search(before(m))
                else None
            ),
        )
        yield START + r"([23])[DДd](?!\w)", lambda m: f"{self._say(m[1])} де"
        yield (
            START + r"(\d{2,3})\s?[CС](?!\w)" + STOP_SIGN,
            lambda m: f"{self._say(m[1])} степени Целзиусови",
        )
        yield (
            r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-ZЀ-Я]{1,3}|[a-zа-џ])?(?!\w|-[а-џ])(?!,\d)",
            self._code,
        )
        # "3.5.1".
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d)(?!\w|[.,]\d)",
            lambda m: self._points(m[1]) if m[1].endswith(".0") or VERSION.search(before(m)) else None,
        )
        roman_ = r"[IVXІХ]+"
        yield (
            (
                rf"(?<![\w.'’-])({roman_})(?:{DASH}({roman_}))?(?:[-.]?(?:ти|ви|та|то|от|тиот))?"
                rf"(?=(?:(?:,|\s(?:и|или|до))\s{roman_}(?!\w)){{0,6}}\s([^\W\d_]+))"
            ),
            self._roman_noun,
        )
        yield r"(?<![\w.'’&-])([IVXІХ]+)(?:-?(?:ти|ви|та|от))?(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|'')(?=\s?-?(\w*))",
            lambda m: (
                f"{self._number(m[1])} инчи"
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
                rf"{START}({N})(?:\s?({UNIT}))?{DASH}({N})(?:\s?({BIGS}){STOP_SIGN})?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} плус"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zа-џ][/:])|(?<=(?<!\w)[-−–+])|(?<=\d[xXхХ×]))({N})(?:\s?({BIGS}){STOP_SIGN})?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "плус " if m[1] == "+" else "минус ",
        )
        yield rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}", self._big
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[а-џ][.,]))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])(?:[-–—]|\s[-–—]\s)(?=\d+\s?(?:{UNIT}|{MONEYS}))", lambda _: " до "
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " точка "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])",
            lambda m: (
                UNITS[m[0]][near[1] is None]
                if (near := re.search(r"(?i)(?<!\w)(?:(по|за|на)|колку|неколку|во|многу) $", before(m)))
                else None
            ),
        )
        yield r"(?<=\s)%(?!\w)", lambda _: "проценти"

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])([Сс])в\.\s?(?=([Ѐ-Я]\w+))",
            lambda m: ("С" if m[1] == "С" else "с") + ("вета " if m[2] in DATA["fem_saints"] else "вети "),
        )
        yield r"(?<!\w)Р\.\s?(?=(?:С\.|Северна)?\s?Македонија|Србија|Хрватска|Бугарија)", lambda _: "Република "
        yield r"(?<!\w)С\.\s?(?=Македонија)", lambda _: "Северна "
        yield r"(?<!\w)В\.\s?(?=Британија)", lambda _: "Велика "
        yield r"(?<!\w)(т\.\s?н\.)(?=\s?[„“\"]?([а-џЀ-Я]+))", self._called
        yield (
            rf"(?<![\w.])({longest_first(DATA['before_names'])})\.\s?(?=[Ѐ-Я][а-џ]{{2}})",
            lambda m: f"{DATA['before_names'][m[1]]} ",
        )
        yield r"(?<=\()р\.\s?(?=\d{4})", lambda _: "роден "
        yield (
            rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w)",
            self._word,
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "m", *, people: bool = False) -> str:
        """Before the last word stands "и": "сто дваесет и три", "илјада и пет"."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        parts: list[tuple[str, bool]] = []
        rest = number
        for size, one, more, kind in SIZES:
            many, rest = divmod(rest, size)
            if many:
                name = one if is_one(many) else more
                words = self._say(many, kind)
                parts.append((name if many == 1 and size == 1000 else f"{words} {name}", " " not in words))
        if rest or not parts:
            words = self._small(rest, gender)
            if people and rest % 100 not in {12, 13, 14} and (rest < 5 or rest % 10 == 2):
                first, _, last = words.rpartition(" ")
                words = f"{first} {PEOPLE.get(last, last)}".strip()
            parts.append((words, " " not in words))
        joint = " и " if len(parts) > 1 and parts[-1][1] else " "
        said = " ".join(words for words, _ in parts[:-1])
        return f"{said}{joint}{parts[-1][0]}" if said else parts[-1][0]

    def _small(self, number: int, gender: str) -> str:
        """Below a thousand. Unicode's table has the masculine "два" for neuter, no "и" after hundreds and "двесто"."""
        hundreds, rest = divmod(number, 100)
        if not rest and hundreds:
            return HUNDREDS[hundreds]
        said = self.count(rest, TABLES["f" if gender == "n" and rest % 10 == 2 and rest != 12 else gender])
        return f"{HUNDREDS[hundreds]} {'' if ' ' in said else 'и '}{said}" if hundreds else said

    def _nth(self, digits: str | int, ending: str = "и") -> str:
        """An ordinal with an ending: "" and "и" for masculine, "а", "о", "иот", "ата", "ото", "ите"."""
        number = int(digits)
        if number % 1000 == 0 and 1000 < number < 10000:
            return f"{self._stem(str(number // 1000), 'илјадит')}илјадит{ending or 'и'}"
        first, space, last = self._say(number).rpartition(" ")
        stem = ORDINALS.get(last) or re.sub("стотини$|сто$", "сто", last) + "т"
        return first + space + stem + (ending or ("" if last in {"еден", "два", "три", "четири"} else "и"))

    def _definite(self, digits: str, gender: str) -> str:
        said = self._say(digits, gender)
        if said.endswith("еден"):
            return said.removesuffix("еден") + "едниот"
        return said + ("та" if said[-1] == "а" else "то" if said.endswith("едно") else "те")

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

    def _long_phone(self, m: re.Match[str]) -> str | None:
        return None if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) or " " in m[0] else self._groups(m[0])

    def _decimal(self, whole: int, decimals: str, gender: str = "m", *, people: bool = False) -> str:
        if not decimals.strip("0"):
            return self._say(whole, gender, people=people)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        parts = self._spell(decimals) if len(decimals) > 3 else " ".join(["нула"] * zeros + [self._say(decimals)])
        return f"{self._say(whole)} запирка {parts}"

    def _number(self, written: str, gender: str = "m", *, people: bool = False) -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        return self._decimal(*parse(written), gender, people=people)

    def _points(self, version: str) -> str:
        return " точка ".join(self._say(part) for part in version.split("."))

    @staticmethod
    def _named(name: list[str], *numbers: str | None) -> str:
        whole, decimals = parse([number for number in numbers if number][-1])
        return name[0] if is_one(whole) and not decimals.strip("0") else name[1]

    def _some(self, digits: str, unit: str, units: dict[str, list[str]] = UNITS) -> str:
        return f"{self._say(digits, units[unit][2])} {self._named(units[unit], digits)}"

    def _scaled(self, written: str, big: str) -> str:
        """A number with its thousands or millions: "50к", "2,5 мил."."""
        name = BIG[big]
        size, one, more, gender = next(row for row in SIZES if row[1] == name)
        whole, decimals = parse(written)
        if not decimals and size == 1000 and whole < 1000:
            return self._say(whole * 1000)
        return f"{self._decimal(whole, decimals, gender)} {self._named([one, more], written)}"

    # ---- dates and times ----

    @staticmethod
    def _month(name: str) -> str:
        low = name.lower().rstrip(".")
        if low in FULL_MONTHS:
            return name
        said = FULL_MONTHS[MONTHS[low] - 1]
        return said.capitalize() if name[0].isupper() else said

    @staticmethod
    def _day(name: str) -> str:
        said = DAYS.get(name.lower(), name)
        return said.capitalize() if name[0].isupper() else said

    def _of(self, year: str | None, word: str | None = None) -> str:
        """The year after a date. A short "г." is said as "година"."""
        return f" {self._nth(year, 'а')} {word or 'година'}" if year else ""

    def _date(self, day: str, month: str, year: str | None = None, word: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        return f"{self._nth(day)} {FULL_MONTHS[int(month) - 1]}{self._of(year, word)}"

    def _short_date(self, m: re.Match[str]) -> Said:
        if not is_date(m[1], m[2]) or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK}|до \d[\d,.]*\s?%)", after(m)):
            return None
        if SINCE.search(before(m)) and not m[3] and m[2][0] != "0":
            return None
        if " " in m[0].strip() and not m[3]:
            return None
        said = self._date(m[1], m[2])
        # The stop of the month at the end of a sentence is also that of the sentence.
        ends = m[3] and re.match(r"\s*(?:$|\n|\s[Ѐ-ЯA-Z])", after(m))
        return said and (f"{said}." if ends else said)

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, joint, last, last_month, last_year, word = m.groups()
        first = self._date(day, month, year) if month else self._nth(day) if is_date(day, "1") else None
        end = self._date(last, last_month, last_year, word)
        joint = joint if joint.strip() == "и" else ", " if joint == "/" else " до "
        return f"{first}{joint}{end}" if first and end else None

    def _date_range_of_days(self, m: re.Match[str]) -> str | None:
        """Days of one month or two: "05-07.04." and "28.04-02.05"."""
        first = self._date(m[1], m[2]) if m[2] else self._nth(m[1]) if is_date(m[1], "1") else None
        last = self._date(m[3], m[4])
        return f"{first} до {last}" if first and last and not VERSION.search(before(m)) else None

    def _years(self, m: re.Match[str]) -> str | None:
        first, joint, last, word = m.groups()[0], m[3], m[4], m[5]
        if len(last) == 2 and (int(last) <= int(first[2:]) or joint[0] == " "):
            return None
        if joint.strip() in {"и", "до", "или"} and not (IN_YEAR.search(before(m)) or BETWEEN.search(before(m))):
            return None
        written = re.search(r"\d\s?г", m[0])
        if not written and not self._ends_year(after(m)):
            return None
        joint = joint if joint.strip() in {"и", "до", "или"} else " и " if BETWEEN.search(before(m)) else " до "
        ends = re.search(r"г\w*\.?$", m[0])
        return f"{self._nth(first, 'а')}{joint}{self._nth(last, 'а')}" + (f" {word or 'година'}" if ends else "")

    @staticmethod
    def _ends_year(text: str, *, sure: bool = False) -> bool:
        """Whether what follows a number is no noun, so that it can be a year."""
        word = re.match(r"\s([^\W\d_]+)", text)
        if not word:
            return not re.match(r"\s?[+*x×]\s?\d", text)
        low = word[1].lower()
        if re.match(rf"\s(?:{UNIT}|{MONEYS}|{BIGS})", text) or low.endswith(("ни", "ски", "ови")):
            return False
        # A noun with its article is not counted: "на крајот на 2021 владата".
        if low in STOP or (low not in NOUNS and re.search(r"(?:та|то|от|те)$", low)):
            return True
        return not (low in NOUNS or low in PERSONS or (low[-1] in "иа" and not sure))

    def _season(self, first: str, last: str, word: str | None) -> str:
        """A season: "2023/2024" is said with the last two digits of the second year."""
        last = last[-2:] if last[-2:] > "00" else last
        if word:
            return f"{self._nth(first, 'а')} {self._nth(last, 'а')} {word}"
        return f"{self._say(first)} {self._say(last)}"

    def _verses(self, chapter: str, verses: str) -> str:
        """Verses of the Bible: "12:4,5" and "12:12-23"."""
        rows = [
            " до ".join(self._say(verse) for verse in re.findall(r"\d+", row)) for row in re.split(r"\s?,\s?", verses)
        ]
        return f"{self._say(chapter)}, " + " и ".join(filter(None, [", ".join(rows[:-1]), rows[-1]]))

    def _clock(self, hour: str, minutes: str | None) -> str:
        said = self._say(hour)
        return said if not minutes or minutes == "00" else f"{said} и {self._say(minutes)}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, word, last, last_sign, last_minutes, last_word = m.groups()
        text = re.sub(r"\s", "", m[0])
        marked = word or last_word or re.search(r"(?:ч\.?|h)$", text)
        # "10,30-12,30 часот", but "2,50 до 3,20" are decimals.
        if "," in {sign, last_sign} and "часот" not in {word, last_word}:
            return None
        colon = ":" in {sign, last_sign}
        if not marked and not (minutes and last_minutes) and not (colon and (minutes or last_minutes)):
            return None
        # "2 часа и 15 минути", "трае 2-3 часа".
        if "часа" in {word, last_word} or (marked and not minutes and not last_minutes and int(last) < 6):
            return None
        if not marked and not colon and not AT.search(before(m)) and (minutes or "")[-1:] not in {"0", "5"}:
            return None
        joint = " и " if re.search(r"\sи\s", m[0]) or BETWEEN.search(before(m)) else " до "
        if joint == " и " and not marked and not BETWEEN.search(before(m)):
            joint = " и во " if re.search(r"(?<!\w)во $", before(m)) else " и "
        bare = not last_minutes or last_minutes == "00"
        return f"{self._clock(first, minutes)}{joint}{self._clock(last, last_minutes)}" + (
            " часот" if marked or bare else ""
        )

    # ---- what the steps say ----

    def _ending(self, m: re.Match[str]) -> str | None:
        ending = ENDINGS[m[2]]
        if m[2] in {"та", "от"} and m[1] in {"1", "2"} and (found := noun(after(m))) and found[0] == "m":
            return "двата" if m[1] == "2" else "првиот"
        return self._nth(m[1], "иот" if m[2] == "от" else ending)

    def _group(self, m: re.Match[str]) -> str | None:
        """Groups of men: "2-ца", "5-мина"."""
        number = int(m[1])
        if not 1 < number < 100:
            return None
        said = self._say(number, people=True)
        return said + ("" if number % 10 in {2, 3, 4} and not 10 < number < 20 else "мина") + (m[2] or "")

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[:1].upper() + said[1:] if written[:1].isupper() else said

    def _stem(self, digits: str, word: str) -> str:
        """A number in front of a word it grows together with: "едногодишна", "двегодишна", "двособен"."""
        number = int(digits)
        if word.startswith(("ранг", "плас")):
            return self._nth(number, "о")
        first, space, last = self._say(number).rpartition(" ")
        if last == "еден":
            last = "едно"
        elif last == "два":
            last = "две" if word.startswith(("годиш", "илјад", "стот")) else "дво"
        elif last == "три" and word.startswith(("соб", "сед")):
            last = "тро"
        elif last == "четири" and word.startswith("соб"):
            last = "четворо"
        return first + space + last

    def _compound(self, m: re.Match[str]) -> str:
        word = m[2]
        low = word.lower()
        if low in NOUNS or low in PERSONS or low in UNITS or len(m[1]) > 4:
            found = noun(f" {word}")
            gender, people = found or ("m", False)
            return f"{self._say(m[1], gender, people=people)} {word}"
        return f"{self._stem(m[1], word)}{word}"

    def _dotted(self, m: re.Match[str]) -> str | None:
        """An ordinal with a stop, when a single thing follows: "80. минута"."""
        low = m[2].lower()
        if low in STOP or not before(m).strip():
            return None
        if low.endswith("ски") and re.match(r"[а-џ]+\s[а-џ]+[^\W\d_иа](?!\w)", m.string[m.end() :][:60]):
            return f"{self._nth(m[1], '')} "
        if low.endswith("и"):
            found = noun(f" {m[2]}") or ("m", False)
            return f"{self._say(m[1], found[0])} "
        gender = ALWAYS.get(low) or NOUNS.get(low) or guess(low)
        return f"{self._nth(m[1], {'m': '', 'f': 'а', 'n': 'о'}[gender])} "

    @staticmethod
    def _is_sign_first(m: re.Match[str]) -> bool:
        # "20 € 30 €": the sign belongs to the number before it.
        return not (re.search(r"\d\s?$", before(m)) and m[2] in "€$£") and not re.search(r"\d $", before(m))

    def _amount(
        self, first: str, last: str | None, big: str | None, name: list[str], m: re.Match[str], per: str | None
    ) -> str:
        minus = "минус " if m[0][0] == "-" else ""
        per = f" {PER[per]}" if per else ""
        numbers = [first, *([last] if last else [])]
        joint = " и " if BETWEEN.search(before(m)) else " до "
        if big:
            said = [*(self._number(number) for number in numbers[:-1]), self._scaled(numbers[-1], big)]
            return f"{minus}{joint.join(said)} {name[1]}{per}"
        said = [self._number(number, name[2]) for number in numbers]
        return f"{minus}{joint.join(said)} {self._named(name, *numbers)}{per}"

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        if "/" in m[0] and (first >= last or re.search(r"(?i)(?:број|бр\.?|ул\.?|стан) $|\d ?$", before(m))):
            return None
        if (word := re.match(r"\s([^\W\d_]+)", after(m))) and word[1].lower() in ALWAYS:
            return None
        if (RATED.search(before(m)) and last in {5, 10}) or SHOTS.search(before(m)):
            return None
        follows = f" {UNITS[unit][0]}" if unit else ""
        gender = UNITS[unit][2] if unit else (noun(after(m)) or "n")[0]
        if whole and first == 1 and last == 2:
            return f"{self._say(whole, gender)} и пол{f' {self._named(UNITS[unit], whole)}' if unit else ''}"
        part = PARTS.get(last) or f"{self._nth(last)[:-1]}ин"
        if last in {8, 7}:
            part = {8: "осмин", 7: "седмин"}[last]
        said = f"{part}а" if first == 1 else f"{self._say(first, 'f')} {part}и"
        return f"{self._say(whole, gender)} и {said}{follows}" if whole else said + follows

    def _score(self, m: re.Match[str]) -> str:
        parts = [part for part in m.groups() if part]
        big = max(map(int, parts)) > 10 or (":" in m[0] and RATIO.search(before(m)))
        return (" спрема " if big else " ").join(map(self._say, parts))

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "COVID-19", "А4", "Т41098", "Ил-96-300", "О2"."""
        name, hyphen, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        # "VIII-3" is a class.
        if hyphen and re.fullmatch("[IVX]+", name) and roman(number := from_roman(name)) == name and number < 10:
            return f"{self._nth(number, 'о')} {self._say(digits)}"
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" точка {self._number(decimals)}"
        return f"{name}{hyphen if name.lower() in {'covid', 'ковид'} else ' '}{number}" + (
            f" {letter}" if letter else ""
        )

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        first, last = (part and part.translate(ROMAN_LETTERS) for part in (m[1], m[2]))
        gender = ROMAN_NOUNS.get(m[3].lower())
        if (
            not gender
            and len(first) > 1
            and m[3].islower()
            and not m[3].endswith("и")
            and not COUNTED_BEFORE.search(before(m))
        ):
            gender = NOUNS.get(m[3])
        if not gender or roman(from_roman(first)) != first or (last and roman(from_roman(last)) != last):
            return None
        ending = {"m": "", "f": "а", "n": "о", "games": "и"}[gender]
        said = self._nth(from_roman(first), ending)
        if last:
            said += (" и " if BETWEEN.search(before(m)) else " до ") + self._nth(from_roman(last), ending)
        return self._like("А" if m[3].lower() in {"светска", "балканска"} else "а", said)

    def _roman(self, m: re.Match[str]) -> str | None:
        digits = m[1].translate(ROMAN_LETTERS)
        number = from_roman(digits)
        if roman(number) != digits or (
            digits != m[1] and not re.search("(?i)(?:година|век|глава|том|дел) $", before(m))
        ):
            return None
        ahead = before(m)
        if turn := re.search(r"(?i)(?<!\w)(година|век|одделение) $", ahead):
            return self._nth(number, {"г": "а", "в": "и", "о": "о"}[turn[1][0].lower()])
        if king := KINGS.search(ahead):
            return self._nth(number, "а" if king[1] else "и").capitalize()
        if number in {1, 5, 10} or not re.search("[Ѐ-ӿ]", ahead[-20:] + after(m)[:20]):
            word = re.search(r"(?i)(?<!\w)(?:дел|том|глава|член|фаза|група|книга|категорија|поглавје) $", ahead)
            return self._say(number) if word else None
        return self._say(number)

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, last, big, unit, per = m.groups()
        if first_unit and not unit:
            return None
        joint = " и " if BETWEEN.search(before(m)) else " до "
        if big and not unit:
            name = BIG[big]
            gender = next(row[3] for row in SIZES if row[1] == name)
            if re.match(r"\s?(?:" + MONEYS + ")", after(m)):
                return None
            return f"{self._number(first, gender)}{joint}{self._scaled(last, big)}"
        if unit:
            name = UNITS[unit]
            end = f"{self._scaled(last, big)} {name[1]}" if big else None
            said = f"{self._number(first, name[2])}{joint}"
            return (
                said
                + (end or f"{self._number(last, name[2])} {self._named(name, last)}")
                + (f" {PER[per]}" if per else "")
            )
        gender, people = noun(after(m)) or ("m", False)
        return f"{self._number(first, gender, people=people)}{joint}{self._number(last, gender, people=people)}"

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        name = UNITS[unit]
        if unit in {"год", "god"} and re.fullmatch(YEAR, written):
            return None
        said = f"{self._scaled(written, big)} {name[1]}" if big else None
        said = said or f"{self._number(written, name[2])} {self._named(name, written)}"
        return said + (f" {PER[per]}" if per else "")

    def _big(self, m: re.Match[str]) -> str:
        return self._scaled(m[1], m[2])

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it: "2 жени", "21 ден", "80 минута", "19 век"."""
        whole, decimals = parse(m[1])
        follows = after(m)
        if re.fullmatch(r"0\d+", m[1]):
            return self._groups(m[1])
        # "6, 7 и 8 одделение".
        word = re.match(r"([абвгдѓ])?(?:(?:,|\s(?:и|или|до)|\s?[-–])\s?\d{1,3}(?![\d.,])){0,4}\s([^\W\d_]+)", follows)
        if word and not decimals and whole < 1000:
            low = word[2].lower()
            is_row = bool(re.match(r"\S?[\s,–-]+(?:и|или|до)?\s?\d", follows))
            gender = (ALWAYS if is_row else ONES if is_one(whole) else ALWAYS).get(low)
            if (
                gender
                and not COUNTED_BEFORE.search(before(m))
                and not re.search(
                    r"(?i)(?<!\w)(?:за|само|уште|цел\w?|секој|по|број|бр|околу|отприлика|речиси|барем|најмалку) $",
                    before(m),
                )
            ):
                return self._nth(whole, {"m": "", "f": "а", "n": "о"}[gender])
        gender, people = noun(follows) or ("m", False)
        return self._number(m[1], gender, people=people)

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if re.search("[.-]", written) else None)
        if said is None:
            return None
        # "Мед. сестра", but "лажица мед.".
        if written.endswith(".") and said.endswith("ски") and not re.match(r"\s?[а-џ]", after(m)):
            return None
        ends = written.lower() in ENDERS and re.match(r"\s*(?:$|\n|[“\")]*\s+[Ѐ-ЯA-Z„])", after(m))
        return self._like(written, said) + ("." if ends else "")

    @staticmethod
    def _called(m: re.Match[str]) -> str:
        """The word "таканаречен" goes with the noun after it."""
        word = m[2].lower()
        ending = "и" if word.endswith("и") else "а" if word.endswith("а") else "о" if word.endswith(("о", "е")) else ""
        return f"таканаречен{ending}"
