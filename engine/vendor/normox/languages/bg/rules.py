"""Bulgarian: "един", "една", "едно" and "два", "две", "двама" go with the noun after the number; years are ordinals."""

import json
import re
from functools import lru_cache
from itertools import pairwise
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
UNITS, PER, MONEY, BIG, WORDS = DATA["units"], DATA["per"], DATA["money"], DATA["big"], DATA["words"]
MONTHS, DAYS, NEAR, HELP, ENGLISH = DATA["months"], DATA["days"], DATA["near"], DATA["helplines"], DATA["english"]
SINGULAR, STOP, SAINTS = DATA["singular"], set(DATA["stop"]), set(NEAR["saints"])
KINDS = {kind: set(DATA[kind]) for kind in ("f", "m", "n", "p", "f_one", "m_one", "m_ia", "m_eta", "adj")}
KNOWN = KINDS["f"] | KINDS["m"] | KINDS["n"] | KINDS["p"]
TABLES = {"m": "masculine", "f": "feminine", "n": "neuter", "p": "masculine-personal"}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1 200 000", "1.200.000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)"
    r"|[1-9]\d{0,2},\d{3}\.\d\d?(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/-])(?<!\d[.,:])", r"(?![^\W_]|[.,:/-]\d)"
LOWER = "[а-яѝ]"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:до|и|или)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°″.‰])|(?![^\W_]|[²³]))"
MONEYS = "(?:" + longest_first(MONEY) + r")(?:(?<=[.€$£₽¥₺₴])|(?![^\W_]))"
SIGNS = "(?:" + longest_first(m for m in MONEY if not m[0].isalpha() or (m.isascii() and m.isupper())) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?:(?<=\.)|(?![^\W_]))"
# What is counted after a number. "В 9.15 с Иван" has no seconds.
COUNTS = rf"(?!\s[сsАAВV](?!\w))\s?(?:{UNIT}|{MONEYS}|{BIGS})"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?![\w²³]))?"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
DAY = "(?i:" + longest_first(DAYS) + r")(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
# "г.", "год." and "година" after a year.
YEARLY = r"(?:\s?(?:(?:г|год)(?:\.|(?!\w))|година(?:та)?(?!\w)))"
HOURS = r"(?:\s?(?:ч(?!\. ?[лч]\.)(?:\.|(?!\w))|час(?:а|ът)?(?!\w)|h(?!\w)))"
CLOCK = r"([01]?\d|2[0-4])(?:[:.,]([0-5]\d))?"
R = "[IVXLІХ]"
CYRILLIC_ROMAN = str.maketrans("ІХ", "IX")
ENDS = (
    r"(?:вият|вия|ви|вата|ва|вото|во|вите|рият|рия|ри|рата|ра|рото|ро|рите|тият|тия|ти|тата|та|тото|то|тите|мият|мия|ми"
    r"|мата|ма|мото|мо|мите|ният|ния|ни|на|но|те|ият|ия|ят|я|ина|тина|ото|ата|ите|и|а|о)"
)
FULL = re.compile(
    r"(?:лева|часа|час|евро|долара?|цента?|процента|години|година|броя|дни|стотинки|точки|кубика|милиона?|хиляди|милиарда?"
    r"|градуса|пъти|минута|минути|паунда|франка|метра|година та)\.$"
)
PHONE = after_word("phone", r"(?!\w)(?:[^\w\n]|\d|\s(?:на|за|по|и|или|е)\b){0,40}$")
CODE = after_word("code", r"(?!\w)(?: е| за [а-я]+(?: е)?)?[^\w\n]{0,4}$")
SECRET = re.compile(r"(?i)(?:код|кода|кодът|пин|pin|парола)(?!\w)[^.\d]{0,20}$")
LABEL = after_word("label", r"(?!\w)[.:]? ?[„“\"]?$")
CLOCK_NEAR = re.compile(rf"(?i)(?:(?<![\w-])(?:{longest_first(NEAR['clock'])})(?!\w)(?: е)?[ :,(–-]*|\d\s?[-–]\s?)$")
CURRENT = after_word("current", r"\w*(?!\w)")
SCORE = after_word("score", r"(?!\w)[^!?\n]{0,40}$")
SCORED = after_word("score", r"(?!\w)")
SCRIPTURE = after_word("scripture", r"(?!\w)\.? ?$")
ENGLISH_WORDS = set(NEAR["english"])
ON_DAY = re.compile(rf"(?i)(?<!\w)(?:на|от|до|за|след|преди|дата|към|срок|считано|неделя|{DAY})[ .:,(]*$")
YEAR_AHEAD = re.compile(
    rf"(?i)(?<!\w)(?:през|от|до|в|във|към|след|преди|около|между|и|или|за|на|{MONTH}|есен|есента|лято|лятото|пролет|пролетта"
    r"|зима|зимата|сезон|сезона|края|началото|средата|©) ?[(„]?$"
)
YEARS_NEAR = re.compile(
    r"(?i)(?:(?<!\w)(?:на|от|за|преди|след|до|над|под|около|навърши\w*|възраст\w*|от поне|минимум|\w+(?:дните|щите"
    r"|вите|ните))|\d ?[-–]) ?$"
)
YEARS_AFTER = re.compile(
    r"\.? ?(?:гаранц|опит|стаж|затвор|лишаване|по-късно|по-рано|насам|възраст|давност|мандат|брак|на пазара|деца|дете)"
)
VERSION = re.compile(
    r"(?i)(?<!\w)(?:верси\w+|version|ver|v|ios|android|windows|bluetooth|usb|firmware|php|python|wifi|hdmi|directx|т|точка|чл"
    r"|глава|раздел|фиг|формула|office|web|dolby|приложение)\.? ?$"
)
NUMBERED = re.compile(r"(?i)(?:№|номер|дело|наредба|решение|закон|регламент|директива|брой|бр\.) ?$")
RATIO = re.compile(r"(?i)(?:мащаб\w*|съотношени\w*|отношение\w*|пропорци\w*|шанс\w*|курс\w*|фиксинг\w*)[^.!?\n]{0,30}$")
COUNTED = r"(?:месечни|дневни|седмични|часови|минутни)(?!\w)"
COMPOUND = f"(?:{'|'.join(DATA['compound'])})"
# Endings of people: "двама туристи", but "два диаманта".
P_END = re.compile(
    r"\w{2,}(?:исти|анти(?<!варианти)(?<!гаранти)|енти|(?<!дом)(?<!рез)ати|[ктлбн]ари(?<!цигари)(?<!китари)|[ажд]ани|"
    r"(?<!пол)яни|тели|ьори|[ктс]ьори|нери|дери|[тд]ори|олози|афи(?<!графи)|нци|йци|рци|ими)"
)
ADJECTIVE = re.compile(
    r"\w{2,}(?:ски|шки|чки(?<!точки)(?<!сачки)|[еоя]ви|[лчвтсд]ни|[аеия]ни(?<!цени)(?<!страни)|нни|[аяе]щи|[иа]ли|[нтв]и"
    r"|ими|еми|[аеи]ти)"
)
NEUTER_END = re.compile(r"\w+(?:ета|[нтвлсджкрбпмш]ия|ища|ства|ца|енца|мена)")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
FINALS = {"2": "полуфинал", "4": "четвъртфинал", "8": "осминафинал", "16": "шестнайсетинафинал"}
SUMS = (
    dict.fromkeys("-−–", "минус")
    | dict.fromkeys("xXхХ×*·", "по")
    | dict.fromkeys("÷/:", "делено на")
    | {"+": "плюс", "=": "е равно на", "≈": "е приблизително", ">": "е по-голямо от", "<": "е по-малко от"}
    | {"≥": "е по-голямо или равно на", "≤": "е по-малко или равно на"}
)
LARGE = {10**12: ("трилион", "трилиона"), 10**9: ("милиард", "милиарда"), 10**6: ("милион", "милиона")}
LARGE[1000] = ("хиляда", "хиляди")
# Things after a number that no word for "which one" fits.
THINGS = "завода|отбора|града|клуба|члена|километра|мача|гола|блока|апартамента|участника|модела|проекта"
MILLIONS = re.compile(r"\s?(?:хил|мил|млн|млрд|трил|трлн)")
COUNTED_BEFORE = re.compile(
    r"(?i)(?<![\w.,:/-])(\d{1,3}(?: \d{3})*|един|една|едно|два|две|двама|три|трима|четири|пет|шест|седем|десет)"
    r" ((?!г\W)[а-я]+(?: [а-я]+)?)"
)
ELLIPSIS = (
    r"\s*$|[.!?;)]|,(?! \d)|,? (?:[„\"“(]?(?:за|против|въздържал)|от (?:тях|нас|вас|които)|са|бяха|в|на|от|без|с)(?!\w)"
)
GOODS = set(NEAR["goods"]) - {"на", "от"}
ECHOED = after_word("echoed", r"\w* $")
WEIGHT = after_word("weight", r"[^.!?]{0,20}$")
PEOPLE = after_word("people", r"[ ,:-]{1,3}$")
NO_CLOCK = after_word("no_clock", r"[^.!?\n]{0,28}$")
TIMED = r"(час(?:а|ове)?|ч\.?|година|години|г\.|месец[аи]?|мес\.?|седмиц[аи]|минут[аи]|мин\.?)(?!\w)"
HALVES = (("ч", "ч"), ("г", "год"), ("мес", "мес"), ("с", "седм"), ("мин", "мин"))
ENGINE = "(?i:" + after_word("engine", r"(?!\w)").pattern.removeprefix("(?i)") + ")"
SPAN = after_word("span", r" $")
AGED = after_word("aged", r"\w*(?: вече)? на $")
MONTHS_NEAR = re.compile(
    r"(?i)(?:(?:годност|гаранция|срок\w*|възраст|бебе\w*)[: ]+(?:на |от |до |за )?|кг\.? за |\w килограма за )$"
    r"|(?:адаптиран|биберон|пелени|памперс)[^!?]{0,45}$"
)
OVEN = re.compile(r"(?i)(?:пече|фурна)[^!?]{0,40} на $|загрята до $")
PAID = re.compile(r"(?i)(?<!\w)(?:купи|прода|струва|плат|взе|дава|дад)\w*(?: го| я| ги)?(?: за| по)? $")
NTH_SHORT = {"ет": "етаж", "кл": "клас", "кат": "категория", "зад": "задача", "отд": "отделение", "каб": "кабинет"}
PIECES = {"бр", "бр.", "пак", "пак."}
STEMS = {1: "едно", 2: "дву", 3: "три", 4: "четири"}
LINKS = r"(?:bg|com|net|org|eu|info|de|ru|uk|io|tv|biz|gov|edu|pdf|docx?|xlsx?|jpg|png|mp[34]|zip|html?|php)"

# What long numbers belong to, and where a day, a time or a result stands: "да платите до 25.", "загуба (0-2)".
NUMBERED_LONG = re.compile(
    r"(?i)(?<!\w)(?:договор|фактур|поръчк|карт|полиц|пратк|преписк)\w*:? (?:(?:№|номер|No)\.?:? ?)?$"
)
DEADLINE = re.compile(
    r"(?i)(?<!\w)(?:срок|плат|плащ|заяв|пода|върн|най-късно|изпрат|запис)[^.!?\n]{0,40}(?<!\w)(?<!\d )до $"
)
MATCH = re.compile(
    r"(?i)(?<!\w)(?:загуб|побед|мач|лиг[аи]|футбол|баскетбол|гол(?!ям|ем)|равен|гостув|домакин|първенств)"
)
AGED_ROW = re.compile(r"(?i)(?<!\w)(?:дец|бебе|възраст|годин|месец)\w*[^.!?\n]{0,15}$")
TEAMS = re.compile(r"(?:^|[\n:,;(] ?)[А-Я][\w.]+(?: [А-Я]\w+)? ?[-–] ?[А-Я][\w.]+(?: [А-Я]\w+)? $")
TOWNS = {"В": ("Велико ", "Търново"), "Г": ("Горна ", "Оряховица"), "Д": ("Долна ", "Оряховица")}
TOWNS |= {"Ст": ("Стара ", "Загора"), "Н": ("Нова ", "Загора")}
EVENT = r" (?:финал|мач|концерт|среща|събрание|представление|прожекция|служба|парад|старт|начало|ще|започва|играе)"
LIMITED = (
    "ширина|височина|дължина|дебелина|дълбочина|температура|цена|скорост|тегло|възраст|разстояние"
    "|брой|размер|стойност|мощност|налягане|такса|сума|количество|поръчка|заплата|обем|време"
    "|капацитет|товар|диаметър|площ|срок|консумация|напрежение|вместимост|доза"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_english(m: re.Match[str]) -> bool:
    """Whether the words around a place are English."""
    ahead = re.split(r"[.!?|]\s|[\"“”»«\n]", before(m))[-1]
    rest = re.split(r"[.!?|]\s|[\"“”»«\n]", m.string[m.end() : m.end() + 80])[0]
    return has_english(f"{ahead} | {rest}")


@lru_cache(maxsize=512)
def has_english(text: str) -> bool:
    if re.search("[а-яА-Я]", text):
        return False
    words = re.findall(r"[a-z']+", text.lower())
    known = sum(word in ENGLISH_WORDS for word in words)
    return known > (len(words) > 5)


def english(number: int) -> str:
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if number >= size:
            return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if number < 20:
        return ENGLISH["ones"][number]
    return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")


def english_nth(number: int) -> str:
    head, last = re.fullmatch(r"(.*?)(\w+)", english(number)).groups()
    return head + (ENGLISH["nth"].get(last) or re.sub("y$", "ie", last) + "th")


def english_number(written: str) -> str:
    whole, _, decimals = re.sub(r"[, ](?=\d{3}(?!\d))", "", written).replace(",", ".").partition(".")
    if len(whole) > 12 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    if re.fullmatch(r"(?:1[1-9]|20[1-9])\d\d?", written) and len(whole) == 4:
        tail = int(whole[2:])
        middle = "hundred" if not tail else f"oh {english(tail)}" if tail < 10 else english(tail)
        return f"{english(int(whole[:2]))} {middle}"
    return english(int(whole)) + (f" point {' '.join(english(int(d)) for d in decimals)}" if decimals else "")


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def of_one(word: str) -> str | None:
    """The gender of a noun or an adjective in the singular."""
    if word in KINDS["f_one"] or word.endswith("ост"):
        return "f"
    if word in KINDS["m_one"]:
        return "m"
    if word[-1] in "ая":
        return "f"
    if word.endswith(("ки", "чи")) and word not in KINDS["n"]:
        return None
    return "n" if word[-1] in "оеиую" else "m"


def of_many(word: str) -> str | None:
    """The gender of a counted noun: "два лева", "две книги", "две села", "двама ученици". None: an adjective."""
    for kind in "pfmn":
        if word in KINDS[kind]:
            return kind
    if word in KINDS["adj"]:
        return None
    if P_END.fullmatch(word):
        return "p"
    if word.endswith(("ове", "еве")):
        return "m"
    if word[-1] in "ая":
        is_neuter = NEUTER_END.fullmatch(word) and word not in KINDS["m_eta"] | KINDS["m_ia"]
        return "n" if is_neuter else "m"
    if word[-1] == "и":
        return None if ADJECTIVE.fullmatch(word) else "f"
    return "n" if word[-1] in "оеу" else "m"


def gender(text: str, number: int) -> str | None:
    """What the noun at the start of a text wants from the number before it, or None when nothing tells it."""
    last = None
    # "2 „Оскара“", and "2 (два) броя".
    text = re.sub(
        r"^ (?:\([^)\d]{2,30}\) )?[„\"“«](?=[а-яА-Я]+[аи][“”\"»])", " ", re.sub(r"^ \([а-я ]{2,30}\) ", " ", text)
    )
    if part := re.match(r" от (?:най-|\w+(?:ите|ния|ните) )?(\w+)(?:те|та)(?!\w)", text):
        known = of_many(part[1].lower()) if part[1].lower() in KNOWN or part[1][-1] == "а" else None
        return "m" if number == 1 and known == "p" else known
    for word in re.findall(r"[ -]([^\W\d_]+)", re.split(r"[^\w -]|\d", text)[0])[:4]:
        low = word.lower()
        if low in STOP or (last and re.search("(?:ха|ше|ат|ят|ме|те)$", low)):
            break
        kind = of_one(low) if number == 1 else of_many(low)
        if kind:
            return kind
        # An adjective without its noun: most such words are plurals with "и".
        last = "m" if number == 1 else "f"
    return last


def echo(ahead: str, number: int) -> str | None:
    """The gender of the noun counted just before: "534 гласа за и 122 против", "купих един пуловер, вече имам 21"."""
    ahead = re.split(r"[;|\n]", ahead)[-1]
    # "А учителките са само 2".
    for word in reversed(re.findall(r"[а-я]+", re.split("[,.!?:]", ahead)[-1].lower())):
        noun = word.removesuffix("те")
        women = re.fullmatch(r"\w{2,}(?:телки|ачки|ентки|истки|инки|нички)", noun)
        if (noun in KNOWN or women) and noun not in DATA["no_echo"]:
            return of_one(noun) if number == 1 else of_many(noun)
    for found in reversed(list(COUNTED_BEFORE.finditer(ahead))):
        word = re.match(r"[^\W\d_]+", found[2])
        if not word or word[0].lower() in STOP | set(DATA["no_echo"]):
            continue
        single = found[1] in {"1", "един", "една", "едно"}
        kind = gender(f" {found[2]}", 1 if single else 5)
        return "m" if kind == "p" and number == 1 else kind
    return None


def is_followed(text: str) -> bool:
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


def between(ahead: str) -> str:
    """The word for the dash of a range: "между 2 и 3", "от 2 до 3", "до две-три"."""
    word = re.search(r"(?i)(?<!\w)(между|до) $", ahead)
    return " до " if not word else " и " if word[1].lower() == "между" else "-"


def is_weight(m: re.Match[str]) -> bool:
    """Whether a "г." means grams: something to eat stands near it, or the word "тегло"."""
    words = re.findall(r"[^\W\d_]+", after(m)[:30].lower())[:2]
    # The noun before belongs to the number: "масло 50 г., захар 80 г.".
    ahead = re.split(r"[.;\n]", before(m))[-1][-30:].lower()
    is_next = after(m)[:1] == " " and bool(words) and any(word in GOODS for word in words)
    return is_next or bool(WEIGHT.search(ahead)) or any(word in GOODS for word in re.findall(r"[^\W\d_]+", ahead)[-2:])


def named_next(text: str) -> bool:
    return bool(re.match(r" ?[„\"“]?[А-Я]", text))


def is_unit(text: str) -> bool:
    return bool(re.match(COUNTS, text))


def ends_sentence(m: re.Match[str]) -> bool:
    return bool(re.match(r"[\"“”»)]*(?:\s*$|\s*\n|\s+[„\"«]?[А-ЯA-Z])", after(m)))


def stopped(m: re.Match[str], said: str) -> str:
    """The words with the full stop of the sentence, when that of a short form is one."""
    return f"{said}." if m[0].endswith(".") and (FULL.search(m[0]) or ends_sentence(m)) else said


def nth_of(words: str, end: str) -> str:
    """An ordinal of a cardinal: "двайсет и пет" with "а" is "двайсет и пета", with "ите" "двайсет и петите"."""
    head, _, last = words.rpartition(" ")
    if last in {"хиляда", "хиляди", "милион", "милиона", "милиард", "милиарда"}:
        stem = re.sub("[аи]$", "", last)
        joined = head if last[0] == "х" and " " not in head else f"{head} "
        head, stem, thin = "", f"{joined.lstrip()}{stem}", True
    else:
        thin = last.endswith(("сто", "ста", "стотин"))
        stem = DATA["nth"].get(last) or re.sub("стотин$", "стот", last)
    if thin:
        stem += "ен" if end == "и" else "н"
        end = "" if end == "и" else end
    return f"{head} {stem}{end}".strip()


def definite(words: str, *, masculine: bool = False) -> str:
    """The number with its article: "петте", "двете", "двата", "трийсетте"."""
    if re.search(r"(?:^| )две$", words) and masculine:
        return words[:-1] + "ата"
    if words.endswith("два"):
        return words + "та"
    if words.endswith(("хиляда", "двама", "трима", "рима", "петима", "шестима")):
        return words + "та"
    return words + "те"


def is_moved(m: re.Match[str]) -> bool:
    """Whether "from 13h to 14.30" is of the clock: "from 5.24 to 5.16" can be a price."""
    return bool(re.search(r"\d\s?[:ч]", m[0])) or (min(int(m[2]), int(m[4])) > 6 and m[0][-1] in "05")


class Rules(Steps):
    def prepare(self, text: str) -> str:
        text = super().prepare(text)
        # "5, 290, 000" and "64, 4%".
        text = re.sub(
            r"(?<![\d,])[1-9]\d{0,2}(?:, \d{3}){2,}(?!\d)|(?<![\d,])[1-9]\d{0,2}, 000(?!\d)", self._closed, text
        )
        return re.sub(r"(?<![\d,.])\d{1,3}, \d{1,2} ?%", self._closed, text)

    @staticmethod
    def _closed(m: re.Match[str]) -> str:
        return m[0].replace(", ", ",")

    def steps(self) -> Iterable[Step]:
        yield from self._notes()
        yield from self._names()
        yield from self._phones()
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._dates()
        yield from self._years()
        yield from self._times()
        yield from self._romans()
        yield from self._shares()
        yield from self._amounts()
        yield from self._endings()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "гр. 5" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            if not gap or (gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."):
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    # ---- the steps ----

    def _notes(self) -> Iterable[Step]:
        """Signs and short forms of notes, tables and adverts that later steps would take for something else."""
        yield r"(?<!\w)([xX])(86|64)(?![\w%]|[.,]\d)", lambda m: f"{m[1]} {self._say(m[2])}"
        yield (
            START + r"\d{6,}" + END,
            lambda m: self._groups(m[0]) if NUMBERED_LONG.search(before(m)) and not is_unit(after(m)) else None,
        )
        # "2,2,6,6-тетраметил".
        yield (
            START + rf"(\d\d?(?:,\d\d?){{2,}})-(?={LOWER}{{4}})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20 април".
        yield rf"(?m)^[-–—](?=\d\d?\s?{MONTH})", lambda m: m[0]
        # An app, not an apartment.
        yield r"(?<=[A-Za-z] )ап\.?(?=\s*$|\s*\n|\s[а-я]|[,;)])", lambda m: m[0]
        yield r"(?<!\w)([Кк])ат\.\s?(?:номер|№)", lambda m: f"{m[1]}аталожен номер"
        yield (
            r"(?<![\w.])(?:(В)\. ?(?=Търново)|(Г|Д)\. ?(?=Оряховица)|(Ст|Н)\. ?(?=Загора))",
            lambda m: TOWNS[m[m.lastindex or 0]][0],
        )
        # "HP" is also a brand: "над 100 HP ProLiant сървъра".
        yield START + r"(\d+)(?= HP [A-Z][a-z])", lambda m: self._say(m[1])
        yield r"(?<=\d )жит\.(?!\w)", lambda m: stopped(m, "жители")
        yield r"(?<=\d-(?:ия|ят) )км(?!\w)\.?|(?<=\d-(?:ви|ти|ри|ми) )км(?!\w)\.?", lambda _: "километър"
        yield r"(?<=\bот )[-−](?=\d+(?:[.,]\d+)?\s?°(?!\s?[CFСcс](?!\w)))", lambda _: "минус "
        yield (
            rf"(?<![\w.])(?<!\d )(?<!\d)([Мм]ин|[Мм]акс)\.?\s(?=({LIMITED})(?!\w))",
            lambda m: (
                f"{m[1][0]}{'иним' if m[1][-1] == 'н' else 'аксим'}ал"
                + {"f": "на", "n": "но"}.get(of_one(m[2]) or "", "ен")
                + " "
            ),
        )
        # "62-та завода": two of many things, but "62-та година" is the 62nd.
        yield (
            START + r"(\d+2)-?та(?!\w)",
            lambda m: (
                f"{self._say(m[1], 'm')}та"
                if m[1][-2:] != "12"
                and re.match(rf" (?:(?:[а-я]{{4,}}и ){{1,2}}[а-я]+[ая]|(?:{THINGS}))(?!\w)", after(m))
                else None
            ),
        )
        # "VII – мия клас", "VII б клас".
        yield (
            rf"(?<![\w.])({R}+)\s?[-–]\s?((?:м|т|р|в)(?:ия|ият))(?!\w)",
            lambda m: self._ended(str(from_roman(digits)), m[2], after(m)) if (digits := self._roman(m[1])) else None,
        )
        yield (
            rf"(?<![\w.])({R}+)\.?\s?[„\"“]?([а-зА-З])[“”\"]?(?= (?:клас|паралелк))",
            lambda m: f"{self._nth(from_roman(digits))} {m[2].upper()}" if (digits := self._roman(m[1])) else None,
        )
        # "Чт 17ч", "сб 10:00".
        yield (
            (
                r"(?<![\w.-])(?<!\w [-–—−] )([Пп]н|[Вв]т|[Чч]т|[Пп]т|[Сс]б|[Нн]д)"
                r"(?=:?\s\d\d?(?:[:.]\d\d|\s?ч|\s?[-–]\s?\d\d?(?:[:.]\d\d|\s?ч))(?!\w))"
            ),
            lambda m: self._day(m[1]),
        )
        # "От 13ч на 14.30", "от 11.30 финал".
        yield (
            (
                r"(?<!\w)([Оо]т) ([01]?\d|2[0-4])(?:[.:]([0-5]\d)|\s?ч\.?)"
                r" на ([01]?\d|2[0-4])(?:[.:]([0-5]\d)|\s?ч\.?)"
                rf"(?!\w|[.,:/-]\d|{COUNTS})"
            ),
            lambda m: f"{m[1]} {self._clock(m[2], m[3])} на {self._clock(m[4], m[5])}" if is_moved(m) else None,
        )
        yield (
            rf"(?<=(?<!\w)[Оо]т )([01]?\d|2[0-4])\.(00|15|30|45)(?= [а-я])(?! (?:до|на|и|или) |{COUNTS})",
            lambda m: self._clock(m[1], m[2]) if int(m[1]) > 6 and re.match(EVENT, after(m)) else None,
        )
        # "27.12. е петък".
        yield START + r"([12]?\d|3[01])\.(0[1-9]|1[0-2])\.?(?= (?:е|беше|ще) )", lambda m: self._date(m[1], m[2])
        # "Да платите до 25.", "заявки до 15. Благодаря".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH})[А-Я])",
            lambda m: f"{self._nth(m[1])}." if DEADLINE.search(before(m)) and is_date(m[1]) else None,
        )
        # Results: "загуба от Брайтън (0-2)", "Левски - ЦСКА 0-2".
        yield (
            r"(?:(?<=\()|(?<=[^\W\d_] ))(\d\d?)[-–](\d\d?)(?=(\))|\s*$|\s*\n|[,;.!](?!\d))",
            lambda m: (
                f"{self._say(m[1])} на {self._say(m[2])}"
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
            r"(?<![\w.:])([1-4]) ?(?=(?:Кор|Тим|Сол|Петр|Йоан|Царе)\.? ?\d)",
            lambda m: f"{self._nth(m[1], 'о')} ",
        )
        yield r"(?<![\w.])(?<![\dIVXХІ] )в\.(?= ?[„\"]\w)", lambda _: "вестник"
        yield r"(?<!\w)([Сс])в\. ?св\.(?= )", lambda m: f"{m[1]}ветите"
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[A-Za-z0-9][\w-]*(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        # "С" before a number that starts with "с": "със 78".
        yield (
            r"(?<!\w)[Сс](?= (?:17|7\d?|[17]\d\d)(?:[ .]\d{3})*(?!\d))",
            lambda m: f"{m[0]}ъс",
        )
        yield START + r"(\d\d?)(?= [Лл]унен ден)", lambda m: self._nth(m[1])
        yield r"(?<=[\d)])\^([2-9]|10)(?!\d)", lambda m: f" на {self._nth(m[1], 'а')} степен"
        yield (
            START + r"(\d\d?) ?(?:mm|мм) (?=(?:гаечен|звездогаечен|ключ|болт|свредло|шперплат)(?!\w))",
            lambda m: f"{self._stem(m[1], 'милиметров')} ",
        )
        yield r"<3+(?!\d)|(?<=\s)8-?\)(?=\s|$)", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "двайсет и четири на седем"
        # Latin letters for Bulgarian ones have digits for "ч" and "ш": "ka4estvo", "ni6to".
        yield (
            r"(?<![\w-])(?=[a-z]*[46][a-z])[a-z]*[aeiouy][a-z]*(?:[46][a-z]+)+(?!\w)|(?<![\w-])[46](?:[aeiou][a-z]+|t[eo][a-z]*)(?!\w)",
            lambda m: m[0].replace("4", "ch").replace("6", "sh"),
        )

    def _phones(self) -> Iterable[Step]:
        yield r"(?<![\w*#])\*\d[\d*]*#(?!\w)", self._star
        yield r"(?<![\w*])\*(\d{2,5})(?!\w)", lambda m: f"звезда {self._spell(m[1])}"
        yield (
            rf"{START}(?:{longest_first(HELP)}){END}(?! \d)",
            lambda m: (
                HELP[m[0]]
                if re.search(r"(?i)(?:обад|звън|тел|номер|сигнал|спешн|подай|на |към )[^.!?\n\d]{0,20}$", before(m))
                and not is_unit(after(m))
                and not is_followed(after(m))
                else None
            ),
        )
        yield (
            r"(?<![\w.,/+-])\(?(?:\+|00(?=[1-9]))\s?(\d{1,3})\)?((?:[ ./-]?\(?\d\)?){6,13})(?!\w|[.,/]\d)",
            self._foreign_phone,
        )
        yield (
            r"(?<![\w.,/+-])(?<!\d )\(?(0\d{1,4})\)?(\s?[/ .-]?\s?\d(?:\s?[ ./-]?\s?\d){4,8})(?!\w|[.,/:-]\d)",
            lambda m: (
                self._groups(f"{m[1]}{m[2]}")
                if 8 <= len(re.sub(r"\D", "", m[0])) <= 10
                and not re.fullmatch(r"\d\d ?[./-] ?\d\d ?[./-] ?\d{4}|\d\d\.\d\d ?- ?\d\d\.\d\d", m[0])
                else None
            ),
        )
        yield (
            START + r"\d{1,4}(?:[ /-]?\d{1,4}){1,5}" + END,
            lambda m: (
                self._groups(m[0])
                if PHONE.search(before(m))
                and len(re.sub(r"\D", "", m[0])) > 4
                and not re.search(r"[.,:]", m[0])
                and not re.fullmatch(r"\d{1,2}/\d{4}", m[0])
                and not is_unit(after(m))
                and not is_followed(after(m))
                else None
            ),
        )
        yield START + r"(\d{3,8})#(?!\w)", lambda m: f"{self._groups(m[1])} диез"
        yield r"(?<=СИК )\d{9}(?!\d)", lambda m: self._groups(m[0])
        yield (
            START + r"\d+(?:[ -]\d+){0,8}" + END,
            lambda m: (
                self._groups(m[0])
                if CODE.search(before(m))
                and len(re.sub(r"\D", "", m[0])) > (2 if SECRET.search(before(m)) else 4)
                and not is_unit(after(m))
                else None
            ),
        )

    def _english(self) -> Iterable[Step]:
        yield r"(?<!\w)#(?=\d)", lambda _: "number "
        month = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
        yield START + rf"(\d\d?)(?= {month})", lambda m: english_nth(int(m[1]))
        yield rf"(?<!\w)({month}) (\d\d?)(?!\w)", lambda m: f"{m[1]} {english_nth(int(m[2]))}"
        yield START + r"(\d{1,4})(?i:st|nd|rd|th)(?!\w)", lambda m: english_nth(int(m[1]))
        yield (
            rf"(?<!\w)([$€£])\s?({N})(?: (million|billion))?" + END,
            lambda m: " ".join(
                filter(None, [english_number(m[2]), m[3], {"$": "dollars", "€": "euros", "£": "pounds"}[m[1]]])
            ),
        )
        yield START + rf"({N}) ?%", lambda m: f"{english_number(m[1])} percent"
        yield (
            START + r"([01]?\d|2[0-3]):([0-5]\d)" + END,
            lambda m: english(int(m[1])) + ("" if m[2] == "00" else f" {english(int(m[2]))}"),
        )
        yield (
            rf"{START}(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|{N})(?:{DASH}({N}))?(?!\w|[/.,:]\d)",
            lambda m: english_number(m[1]) + (f" to {english_number(m[2])}" if m[2] else ""),
        )

    def _dates(self) -> Iterable[Step]:
        # "Иван – 7а, Мила – 7г": classes at school.
        yield (
            r"(?<=[–,-] )(\d{1,2})([а-ж]|м)(?=[,.;\n]|$| )",
            lambda m: (
                f"{self._nth(m[1])} {m[2].upper()}"
                if 0 < int(m[1]) < 13 and re.search(r"\d[абвде](?!\w)", before(m) + after(m))
                else None
            ),
        )
        yield (
            rf"(?<![\w-])({DAY})\.?({DASH}|/)({DAY})\.?(?=\W|$)",
            lambda m: f"{self._day(m[1])}{' и ' if m[2] == '/' else ' до '}{self._day(m[3])}",
        )
        short = longest_first(day for day in DAYS if len(day) < 5)
        yield (
            rf"(?<![\w-])((?i:{short}))(?:\.(?=\s?[,;:)/\d]|\s+{LOWER})|(?=: ?\w|:? \d\d?[:.]\d\d))",
            lambda m: self._day(m[1]) if m[1].lower() not in {"ср", "пет"} or re.match(r":? \d", after(m)) else None,
        )
        year = rf"(?:[ ,]{{0,2}}({YEAR})(?:-?т?а(?!\w))?({YEARLY})?)?"
        # "№ 123/12.05.2020 г.".
        yield r"(?<=\d)/(?=\d\d?\.\d\d?\.\d{4})", lambda _: " от "
        # "2023-04-11".
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d)\2(\d\d)(?=T\d|" + END + ")",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        # "10-12.05.2014 г.", "10.05 - 12.06.2014 г.".
        yield (
            START
            + rf"(\d\d?)(?:\.(\d\d?)\.?(?:({YEAR}|\d\d)({YEARLY})?)?)?{TO}(\d\d?)\.(\d\d?)"
            + rf"(?:\.({YEAR}|\d\d)?)?({YEARLY})?"
            + r"(?!\w|[.:]?\d)",
            self._date_range,
        )
        yield (
            rf"(?:{START}|(?<=[а-я]{{3}})|(?<=\d/)(?=\d+\.\d+\.))(\d\d?)\s?([./-])\s?(\d\d?|[IVXІХ]+)\s?\2\s?({YEAR}|\d\d)({YEARLY})?(?![a-zа-я]|[.:-]?\d)",
            self._full_date,
        )
        yield (
            START + r"(\d\d?)([./])(\d\d)(\.?)" + rf"(?!\w|[.,:/-]?\d|{HOURS}|{COUNTS})",
            self._short_date,
        )
        yield (
            START
            + rf"(\d\d?)(?:-?(?:{ENDS}))?(?:{DASH}|( и | или |, | до |/))(\d\d?)(?:-?(?:{ENDS}))?\s?({MONTH})\.?{year}",
            lambda m: (
                stopped(
                    m,
                    f"{self._nth(m[1])}{self._link(m[2])}{self._nth(m[3])} {self._month(m[4])}{self._of(m[5], m[6])}",
                )
                if is_date(m[1]) and is_date(m[3])
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<=[а-я]{{4}})|(?<=[А-Я]{{3}}))(\d\d?)(?:[\s-]?(?:ви|ри|ти|ми)|-?и)?\.?[\s-]?({MONTH})(?:\.(?=\s*[а-я\d,]))?{year}",
            lambda m: (
                self._year_stop(m, f"{self._nth(m[1])} {self._month(m[2])}{self._of(m[3], m[4])}")
                if is_date(m[1]) and m[2] != "мар"
                else None
            ),
        )
        yield (
            START + r"(\d\d?),(?= \d\d?(?:, \d\d?)* и \d\d? " + MONTH + ")",
            lambda m: f"{self._nth(m[1])}," if is_date(m[1]) else None,
        )
        yield (
            rf"(?<![\w-])(?!мар(?!\w))({MONTH})\.? ({YEAR})(?:-?т?а(?!\w))?({YEARLY})?" + END,
            lambda m: stopped(m, self._like(m[1], self._month(m[1])) + self._of(m[2], m[3])),
        )
        yield (
            rf"{START}(0[1-9]|1[0-2])[./]({YEAR})({YEARLY})?" + END,
            lambda m: (
                None
                if NUMBERED.search(before(m))
                else stopped(m, self.language.months[int(m[1]) - 1] + self._of(m[2], m[3]))
            ),
        )

    def _years(self) -> Iterable[Step]:
        yield (
            rf"{START}({YEAR})(?:-?а|-?та)?({DASH}|/)({YEAR}|\d\d)(?:-?а|-?та)?({YEARLY})?(?![^\W_]|[.,:/-]\d|-\w)",
            self._year_range,
        )
        # "2015, 2016 и 2017 г.": all have the ending of the last one.
        yield (
            START + rf"({YEAR})(?=(?:, {YEAR}){{0,6}}(?: и| или|,| до) {YEAR}(?:{YEARLY}))",
            lambda m: self._year(m[1]),
        )
        yield (
            rf"(?:{START}|(?<=[а-я]))({YEAR}|\d{{3}}(?= г\. ?(?:пр|сл)))({YEARLY})",
            lambda m: (
                None
                if m[1][-1] == "0" and "г" in m[2] and "д" not in m[2] and is_weight(m)
                else self._year_stop(m, self._of(m[1], m[2]).strip())
            ),
        )
        yield (
            rf"(?<![\w.])([Рр])\. ?(?={YEAR}|\d\d?\.\d\d?\.|\d\d? {MONTH})",
            lambda m: "Роден " if m[1] == "Р" else "роден ",
        )
        yield rf"(?<![\w’'])[’'‘](\d\d)({YEARLY})", lambda m: self._year_stop(m, self._of(m[1], m[2]).strip())
        yield rf"(?<=/)({YEAR})(?=/)", lambda m: self._year(m[1])
        yield (
            START + rf"({YEAR})(?:-?т?а)({YEARLY})",
            lambda m: self._year_stop(m, self._of(m[1], m[2]).strip()),
        )
        yield START + rf"({YEAR})(?:-?т?а)(?!\w)", lambda m: self._year(m[1])
        yield r"(?<=\dг\. и )(\d\d?) ?м\.|(?<=\d г\. и )(\d\d?) ?м\.", lambda m: self._counted(m[1] or m[2], "мес")
        yield START + r"(\d{1,3}(?:[.,]\d)?)\s?г(\.|(?!\w))" + r"(?!/)", self._short_g
        yield START + rf"({YEAR})(?!\w|[.,:/-]\d|-\w|\s?[%°])", self._year_alone

    def _times(self) -> Iterable[Step]:
        # "Пробягах 10 км за 54:20".
        yield (
            START + r"(\d\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._counted(m[1], 'мин')} и {self._counted(m[2], 'сек')}"
                if re.search(r"(?i)(?<!\w)(?:пробяг|бяга|финишира|преплува)\w*[^.!?\n]{0,30} (?:за|с|от) $", before(m))
                else None
            ),
        )
        # The sets of a match: "3:2 (23:25, 21:25, 25:23)".
        yield (
            r"(?<=\d:\d \()\d\d?:\d\d?(?:, ?\d\d?:\d\d?)+(?=\))",
            lambda m: ", ".join(" на ".join(map(self._say, part.split(":"))) for part in re.split(", ?", m[0])),
        )
        # "7-30 часа" is a time.
        yield (
            START + r"([01]?\d|2[0-4])-(30|45)(?= ?(?:ч\.|часа))",
            lambda m: f"{self._say(m[1], 'm')} и {self._say(m[2], 'f')}",
        )
        yield (
            rf"{START}{CLOCK}{HOURS}?{TO}{CLOCK}({HOURS})?" + rf"(?!\w|[.,:/]\d|{COUNTS})",
            self._time_range,
        )
        yield (
            r"(?:" + START + r"|(?<=\dT)|(?<=\d ))(\d\d?):([0-5]\d):([0-5]\d)(?:Z|[+]\d\d:?\d\d| ч(?=\.))?" + END,
            lambda m: f"{self._counted(m[1], 'ч')}, {self._counted(m[2], 'мин')} и {self._counted(m[3], 'сек')}",
        )
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._counted(m[1], 'мин')} и {self._number(f'{int(m[2])},{m[3]}')} секунди",
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)", lambda _: " "
        yield (
            rf"(?:{START}|(?<=\dT)|(?<=[а-я]))([01]?\d|2[0-4])[:.,]([0-5]\d)({HOURS})",
            lambda m: stopped(m, f"{self._clock(m[1], m[2])}{'' if m[2] == '00' else ' часа'}"),
        )
        yield (
            rf"(?:{START}|(?<=[а-я]))(\d\d?)({HOURS})",
            lambda m: (
                stopped(m, f"{self._say(m[1], 'm')} час{'ът' if m[2].endswith('ът') else 'а'}")
                if int(m[1]) != 1 or re.search(r"(?i)(?<!\w)(?:в|във|към|до|от|около) $", before(m))
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<=\dT))([01]?\d|2[0-4]):([0-5]\d)" + END,
            lambda m: (
                None
                if SCRIPTURE.search(before(m))
                or RATIO.search(before(m))
                or (SCORE.search(before(m)) and len(m[1]) == 1 and int(m[2]) < 24 and m[2][0] != "0")
                else self._clock(m[1], m[2])
            ),
        )
        yield (
            START + r"([01]?\d|2[0-4])\.([0-5]\d)" + rf"(?!\w|[.,:/-]\d|{COUNTS})",
            lambda m: (
                self._clock(m[1], m[2])
                if CLOCK_NEAR.search(before(m))
                and not (len(m[1]) == 1 and NO_CLOCK.search(before(m)))
                and not is_followed(after(m))
                and (m[2][1] in "05" or re.search(r"(?i)час\w* $|(?<!\w)в $", before(m)))
                else None
            ),
        )
        # "В 2 следобед", "от 1 до 2".
        yield (
            (
                r"(?<=[вВ] )(1|2|21|22)(?=[!?;)]|[.,](?!\d| клас)|\s?$"
                r"| (?:следобед|сутринта|през нощта|на обяд|вечерта|и \d\d))"
            ),
            lambda m: self._say(m[1], "m"),
        )

    def _romans(self) -> Iterable[Step]:
        ordered = rf"(?:(?:-ти|-и)? ?(?:в\.|век)|(?:-?{ENDS})? (?:{longest_first(SINGULAR)})(?!\w))"
        yield (
            rf"(?<![\w-])({R}+)(?:{DASH}|( и | до | или ))({R}+)(?={ordered})",
            lambda m: (
                f"{self._nth(from_roman(a), self._end(m))}{self._link(m[2])}{self._nth(from_roman(b), self._end(m))}"
                if (a := self._roman(m[1]))
                and (b := self._roman(m[3]))
                and not (m[2] and re.search("[А-Я][а-я]+ $", before(m)))
                else None
            ),
        )
        yield (
            rf"{START}(\d{{1,2}})(?:{DASH}|( и | до | или ))(\d{{1,2}})(?= (?:{longest_first(SINGULAR)})(?!\w))",
            lambda m: f"{self._nth(m[1], self._end(m))}{self._link(m[2])}{self._nth(m[3], self._end(m))}",
        )
        yield r"(?<=[IVXІХ])(-ти|-и)? ?в\.(?! ?[А-Я][а-я])(?:(?= ?[\w,;)–-]))?", lambda _: " век"
        yield (
            START + rf"(\d\d?)({DASH}| и )(\d\d?) ?в\.(?= [а-я]|,|$)",
            lambda m: f"{self._nth(m[1])}{self._link(m[2])}{self._nth(m[3])} век",
        )
        yield START + r"(\d\d?)(?:-?ти)? ?в\.(?= |,|$)", lambda m: f"{self._nth(m[1])} век"
        yield rf"(?<![\w.'’&-])({R}+)(?:-({ENDS}))?(?![\w'’&]|-\w|\.\w)", self._roman_place

    def _shares(self) -> Iterable[Step]:
        yield START + r"\d{1,2}(?:,\d{1,2}){2,}" + END, lambda m: ", ".join(self._say(d) for d in m[0].split(","))
        yield START + r"1/(2|4|8|16)[- ]?(?:финал)(?=(\w*))", lambda m: FINALS[m[1]]
        yield (
            START + r"(\d\d?)\s?(ет|кл|кат|зад|отд|каб)(?:\.|(?!\w))",
            lambda m: self._place(m[1], NTH_SHORT[m[2]]),
        )
        yield (
            rf"(?<![\w.,/])(?:(\d+)(?: и |[ -]))?(\d)/([2-9]|10)(?!\d)(?![,:/-]\d|\.\d)(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3])),
        )
        yield (
            rf"(?<![\w.,/])(?:(\d+)(?: и | ?))?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]]),
        )
        yield (
            r"(\d{1,3})[:,] ?(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{self._say(m[1])}, стих {self._say(m[2])}" + (f" до {self._say(m[3])}" if m[3] else "")
                if SCRIPTURE.search(before(m))
                else None
            ),
        )
        yield (
            rf"(?<![\w.,/:])({N})(?::| : )({N})" + r"(?!\w|[.,:]\d| ?=)",
            lambda m: (
                f"{self._digits(m[1])}, {self._year(m[2])}"
                if re.fullmatch(YEAR, m[2]) and len(m[1]) > 3
                else self._ratio(m)
            ),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d\d?)?)/(5|6|10|100)" + END,
            lambda m: (
                f"{self._number(m[1])} от {self._say(m[2])}"
                if re.search(r"[.,]", m[1])
                or (m[2] == "10" and int(m[1]) <= 10 and not ON_DAY.search(before(m)))
                or re.search(r"(?i)(?:рейтинг|оценк|оцен|точки|резултат)\w*[^.!?\n]{0,20}$", before(m))
                or re.match(" (?:точки|звезди)", after(m))
                else None
            ),
        )
        yield START + rf"(\d{{1,4}})\s?/\s?(\d{{1,4}})(?:/(\d{{1,4}}))?({YEARLY})?" + END, self._slashed

    def _amounts(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?%-?\s?-?(ен|но|на|ни|ния|ният|ната|ното|ните|ов\w*)(?!\w)",
            lambda m: self._stem(m[1], f"процент{m[2]}") if "-" in m[0] else None,
        )
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "плюс минус "
        yield (
            r"(?<=[^\W\d_] )(\d\d?) (?=\d{2,4} ?[GTгГтТ][BбБ])",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield r"(?<=между )[–−-]\s?(?=\d)", lambda _: "минус "
        yield r"(?<=[Вв] )(\d{1,3}) ?['’′](?!\d)", lambda m: f"{self._year(m[1])}та минута"
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "около "
        yield r"(?<![\w.])@\s?(?=\d)", lambda _: "на "
        yield (
            rf"{START}(?:({N}){DASH})?(\d+)[.,]5\s?{TIMED}(?:({DASH}|\sдо\s)?(?!\d))",
            lambda m: None if m[4] else self._and_half(m, m[1], m[2], m[3]),
        )
        yield (
            rf"{START}(\d+)[.,]5(?:\s?(?:ч\.?|час|часа))?({DASH}| до )(?=\d+\s?{TIMED})",
            lambda m: f"{self._and_half(m, None, m[1], m[3])}{self._link(m[2])}",
        )
        yield START + rf"(\d)[.,](\d)(?=(?: |-)?{ENGINE})", lambda m: f"{self._say(m[1])} и {self._say(m[2])}"
        yield (
            (
                r"(?<=[\w)%.€$]) ?([=×÷≥≤≈])(?<![a-zа-я]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ?([+*−:/–xхXХ-]) ?(?=\d+(?:[.,]\d+)? ?[=+*×−])|(?<=\d) ([<>]) (?=\d)"
                r"|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        size = r"\s?[xXхХ×*]\s?"
        yield (
            rf"{START}({N})\s?(бр\.?|броя)?{size}(?={N}\s?(?:{MONEYS}))",
            lambda m: f"{self._number(m[1], 'm' if m[2] else 'n')}{' броя' if m[2] else ''} по ",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({UNIT})?{size}({N})(?:\s?(?:{UNIT})?{size}({N}))?(?:\s?({UNIT}))?(?!\w|[.,]\d)",
            self._size,
        )
        yield START + r"(\d+) ?[xXхХ×](?= [^\W\d_]{2}|\s?[^\w\s]|\s?$)", lambda m: f"{self._say(m[1], 'm')} пъти"
        yield r"(?<!\w)[xх×] ?(?=\d+(?!\w))", lambda _: "по "
        big = rf"(?:\s?({BIGS}))?"
        yield (
            rf"(?<![^\W_])(-)?({SIGNS})\s?({N})(?:{DASH}{SIGNS}?\s?({N}))?{big}{PERS}(?!\d|[^\W\d_])",
            lambda m: stopped(m, self._money(m, m[3], m[4], m[5], m[2], m[6], minus=bool(m[1]))),
        )
        yield (
            rf"(?:{START}|(?<=[а-я]))({N})(?:\s?(?:({MONEYS})|({BIGS})))?{TO}({N}){big}\s?({MONEYS})(?:\s?{MONEYS})?{PERS}",
            lambda m: (
                None
                if (m[2] and MONEY[m[2]][0] != MONEY[m[6]][0]) or (m[3] and BIG[m[3]] != BIG.get(m[5]))
                else stopped(m, self._money(m, m[1], m[4], m[5], m[6], m[7]))
            ),
        )
        yield (
            rf"(?:{START}|(?<=[а-я(])|(?<=[^\W\d_]{{4}}))([-−+](?=\d))?({N})(?:[.,]?[-–—]{{1,2}})?{big}\s?({MONEYS})(?:\s?{MONEYS})?{PERS}",
            lambda m: stopped(m, self._money(m, m[2], None, m[3], m[4], m[5], minus=m[1] in {"-", "−"})),
        )
        yield (
            rf"(?<![\w.,/:])({N})(?:\s?({UNIT}))?{TO}({N})(?:\s?({BIGS}))?\s?-?({UNIT}){PERS}(?!\w|\.\w)",
            self._unit_range,
        )
        yield (
            rf"(?:{START}|(?<=[а-я(])|(?<=[A-Za-zа-я]/))([-−–+](?=\d))?({N}){big}[\s-]?({UNIT}){PERS}(?![²³]|\.[а-я])",
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:])({N}){DASH}({N})\s?({BIGS})",
            lambda m: stopped(m, f"{self._number(m[1])} до {self._scaled(m[2], m[3])}"),
        )
        yield rf"(?<![\w.,/])({N})\s?({BIGS})", self._big

    def _endings(self) -> Iterable[Step]:
        """Numbers that people write an ending or a part of a word after: "5-ти", "90-те", "15-годишен"."""
        yield START + r"(\d0)-?(те|тте) ?г\.", lambda m: stopped(m, f"{self._ended(m[1], m[2], ' години')} години")
        yield (
            START + rf"(\d{{1,3}})({DASH}| и | или )(\d{{1,3}})-?({ENDS})(?![\w-])",
            lambda m: (
                f"{self._ended(m[1], m[4], after(m))}{self._link(m[2])}{self._ended(m[3], m[4], after(m))}"
                if m[4] not in {"а", "и", "о"} and ("-" in m[0][-5:])
                else None
            ),
        )
        yield (
            START + r"(\d{1,2})(?:[-.]? ?[„\"“]?([а-зА-З])[“”\"]?)(?= (?:клас|паралелк))",
            lambda m: f"{self._nth(m[1])} {m[2].upper()}",
        )
        yield (
            START
            + rf"(\d+(?:[\s.]\d{{3}})*)(?:[-–]\s?|\.(?=[тврм]и))({ENDS})(?![\w-])"
            + rf"|{START}(\d+)((?![аия](?!\w)){ENDS})(?!\w)",
            lambda m: self._ended(m[1] or m[3], m[2] or m[4], after(m)),
        )
        yield (
            START + rf"(\d+)(?:{DASH}|( и | или ))(\d+)[- ]?({COMPOUND}{LOWER}*)(?!\w)",
            lambda m: f"{self._stem(m[1], '')}{self._link(m[2])}{self._stem(m[3], m[4])}",
        )
        yield START + r"(\d+)-(?=,| (?:и|или|до) \d)", lambda m: self._say(m[1])
        yield (
            START + rf"(\d+(?:[.,]\d+)?)(?: (?!{COUNTED})|- ?)?({COMPOUND}{LOWER}*)(?!\w)",
            lambda m: self._stem(m[1], m[2]),
        )
        yield START + rf"(\d+(?:[.,]\d+)?)[-–]({LOWER}{{3,}})", self._compound
        yield START + r"(\d\d?)\. ?(клас|място|етаж|век|курс|кръг)(?!\w)", lambda m: self._place(m[1], m[2])

    def _codes(self) -> Iterable[Step]:
        yield r"(?i)(?<![\w.])((?:ал\.?|чл\.|т\.) ?)З(?!\w)", lambda m: f"{self._law(m[1])} три"
        yield (
            r"(?i)(?<![\w.])ал\.? ?(\d\d?)(?!\w|[.,]\d|\s?[-–]\s?\d)",
            lambda m: self._like(m[0], f"алинея {self._nth(m[1], 'а')}"),
        )
        yield r"(?<=\d, )пр\. ?(\d)(?!\w)", lambda m: f"предложение {self._nth(m[1], 'о')}"
        yield r"(?<!\w)(?:№{1,2}|[Nn]o\.?|N[°º]|#)\s?(?=\d)", lambda _: "номер "
        yield r"(?<!\w)№ ?(?=[^\W\d_])", lambda _: "номер "
        yield r"§§? ?(?=\d)", lambda _: "параграф "
        yield START + r"([1-5]) ?\*(?= хотел)", lambda m: self._stem(m[1], "звезден")
        yield (
            START + r"([1-5]) ?\*(?![\w*])",
            lambda m: (
                f"{self._say(m[1], 'f')} звезд{'а' if m[1] == '1' else 'и'}" if "хотел" in before(m).lower() else None
            ),
        )
        yield (
            START + r"([248])[KК](?!\w)",
            lambda m: f"{self._say(m[1])} K",
        )
        yield (
            (
                r"(?<![\w.,/])([A-Za-zА-Яа-я]+)(?:[-–]|(?<=[A-ZА-Я])[. ](?=\d{3}(?!\d)))?(\d+)"
                r"(?:\.(\d+))?([A-Za-zА-Я]{0,3})(?!\w|,\d)"
            ),
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: " точка ".join(self._number(p) for p in m[1].split(".")) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d+)\.(\d+)" + END,
            lambda m: f"{self._say(m[1])} точка {self._digits(m[2])}" if VERSION.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,4}) ?([„\"“])?([А-ЯA-Z])(?(2)[“”\"])(?![\w'’&]|[.-]\w)",
            lambda m: (
                f"{self._say(m[1])} {m[3]}"
                if " " not in m[0] or LABEL.search(before(m)) or re.search(r"[“\"] $", before(m))
                else None
            ),
        )

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)[\"”](?=\s\w|\)|,)",
            lambda m: (
                f"{self._number(m[1], 'm')} инча"
                if re.search(
                    r"(?i)(?:процесор|tv|телевизор\w*|екран\w*|монитор\w*|лаптоп\w*|дисплей\w*|джант\w*|led)", before(m)
                )
                and before(m).count('"') % 2 == 0
                else None
            ),
        )
        yield (
            rf"{START}({N}){DASH}({N})(?!\w|[.,:/]\d)",
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} плюс"
        yield (
            rf"(?<![\w.,/:)-])([-−–+])({N})(?!\w)",
            lambda m: (
                None
                if m[1] in "-–" and re.search(r"(?:^|\n)\s*$", before(m)) and is_followed(after(m))
                else f"{'плюс' if m[1] == '+' else 'минус'} {self._number(m[2])}"
            ),
        )
        yield rf"(?<![\w,/])(?<!\d\.)({N})(?!\d)", self._plain
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)\.(?=\d)", lambda _: " точка "
        yield r"(?<=[A-Za-z])/(?=\d)", lambda _: " "
        yield r"(?<=\w)/\s?(?=\d)|(?<=\w)\s/\s(?=\d)", lambda _: ", "
        yield rf"(?<=[\w%°])\s?[-–—]\s?(?=\d+(?:\.\d|\s{MONTH}))", lambda m: None if " " in m[0] else " "
        yield r"\d+", lambda m: self._digits(m[0])

    def _words(self) -> Iterable[Step]:
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "над "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "под "
        yield (
            r"(?<![\w.])([Сс])в\. ?(?=([А-Я]\w+))",
            lambda m: f"{m[1]}вет{'а' if m[2] in SAINTS or m[2].endswith('рина') else 'и'} ",
        )
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?:(?<=[.%°№§€$‰])|(?![\w@&'’]|[-.]\w|/\w))", self._word
        yield (
            rf"(?<=[а-я.])/({longest_first(p for p in PER if len(p) > 1 or p in 'чл')})(?!\w)",
            lambda m: (
                f" {self._per(m[1], money=True)}"
                if re.search(r"(?:лв|лева|евро|€|\d ?\w+|цена)\.?$", before(m), re.IGNORECASE)
                else None
            ),
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, kind: str | None = "n") -> str:
        """With "и" before a last part of one word: "хиляда и сто", "два милиона и триста хиляди"."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        kind = kind or "n"
        if kind == "p" and not (2 <= number <= 6 or (number % 10 in {2, 3, 4} and not 11 < number % 100 < 15)):
            kind = "m"
        # The table is wrong between 100 and 1000 for whole tens ("деветстотин деветдесет и нула"), and forgets "и".
        parts, size = [], 10**12
        while size:
            if group := number // size % 1000:
                own = kind if size == 1 else "f" if size == 1000 else "m"
                name, many = LARGE.get(size, ("", ""))
                if group > 99 and group % 100 and not name:
                    parts.append((self._hundreds(group - group % 100, "m"), group))
                    group %= 100
                said = self._hundreds(group, own)
                parts.append(
                    (name if size == 1000 and group == 1 else f"{said} {many if group > 1 else name}".strip(), group)
                )
            size //= 1000
        if len(parts) < 2:
            return parts[0][0] if parts else self._hundreds(0, "m")
        last, group = parts[-1]
        head = " ".join(said for said, _ in parts[:-1])
        return f"{head}{' ' if ' ' in self._hundreds(group, 'm') else ' и '}{last}"

    def _hundreds(self, number: int, kind: str) -> str:
        table = f"%spellout-cardinal-{TABLES[kind]}"
        if number < 100 or not (rest := number % 100):
            return self.count(number, table)
        tail = self.count(rest, table)
        return f"{self._hundreds(number - rest, 'm')}{' ' if ' ' in tail else ' и '}{tail}"

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _digits(self, digits: str) -> str:
        return self._spell(digits) if (digits[0] == "0" and len(digits) > 1) or len(digits) > 6 else self._say(digits)

    def _groups(self, written: str) -> str:
        """Digit by digit in the writer's groups, or in groups of three or four."""
        parts = re.findall(r"\d+", written)
        if sum(len(part) == 1 for part in parts) > 2:
            parts = ["".join(parts)]
        out = []
        for part in parts:
            first = len(part) % 3 + 3 if len(part) % 3 == 1 and len(part) > 4 else len(part) % 3 or 3
            cuts = [0, *range(first, len(part), 3), len(part)] if len(part) > 4 else [0, len(part)]
            out += [part[a:b] for a, b in pairwise(cuts) if a < b]
        return ", ".join(self._spell(part) for part in out)

    @staticmethod
    def _split(written: str) -> tuple[str, str]:
        """The whole part and the decimals of a number as people write it."""
        digits = written.replace(" ", "")
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
            digits = digits.replace(".", "")
        elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,\d{3}\.\d+|,\d00)", digits):
            digits = digits.replace(",", "")
        whole, _, decimals = digits.replace(",", ".").partition(".")
        return whole, decimals

    def _number(self, written: str, kind: str | None = "n") -> str:
        whole, decimals = self._split(written)
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        if not decimals:
            return self._say(whole, kind)
        # "Коефициент 2.00" and "оценка 6.00".
        if decimals == "00":
            return self._say(whole, kind)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        tail = decimals[zeros:] or "0"
        zeros -= not decimals.strip("0")
        said = self._spell(tail) if len(tail) > 3 else self._say(tail)
        return f"{self._say(whole)} цяло и {'нула ' * zeros}{said}"

    def _nth(self, digits: str | int, end: str = "и") -> str:
        return nth_of(self._say(digits, "m"), end)

    def _year(self, year: str | int) -> str:
        return self._nth(year, "а")

    def _stem(self, digits: str, word: str) -> str:
        """A number in front of the word it makes: "тригодишен", "двайсетгодишен", "двайсет и пет годишен"."""
        if re.search("[.,]", digits):
            return f"{self._number(digits)} {word}".strip()
        number = int(digits)
        said = self._say(number)
        if number in STEMS and word:
            said = "две" if number == 2 and word.startswith(("хиляд", "милион")) else STEMS[number]
            return said + word
        if number > 20 and number % 10 == 1 and number % 100 != 11:
            return said + word
        return f"{said}{' ' if ' ' in said and word else ''}{word}"

    def _ended(self, digits: str, end: str, follows: str) -> str:
        """A number with the ending that somebody wrote after its digits."""
        number = int(re.sub(r"\D", "", digits))
        last = number % 10
        if end in {"ма", "мата"} and last not in {7, 8, 0}:
            said = self._say(number, "p")
            said = said if said.endswith("ма") or number > 9 else f"{said}ма"
            return said + ("та" if end == "мата" else "")
        if end == "те":
            if number >= 1000 and number % 1000 == 0:
                return nth_of(self._say(number), "ите")
            kind = gender(follows, number)
            return definite(self._say(number, "p" if kind == "p" and number < 5 else "n"), masculine=kind == "m")
        if number == 2 and end == "та":
            return "двата"
        if end == "на" and number % 100 == 0 and number < 1000:
            end = "ина"
        if end in {"ина", "тина"} and number % 10 == 0:
            said = self._say(number)
            return re.sub("о$", "от", said) + "ина" if said != "хиляда" else "хилядина"
        tail = re.search(r"(?:ият|ия|ата|ото|ите|[иао])$", end)
        if end in {"ят", "я"}:
            return nth_of(self._say(number, "m"), f"и{end}")
        ends = {"тата": "ата", "тото": "ото"}
        return nth_of(self._say(number, "m"), ends.get(end) or (tail[0] if tail else "и"))

    def _compound(self, m: re.Match[str]) -> str | None:
        """What else stands after a hyphen: "10-бален", "5-те", "20-литрова", "3-месец"."""
        number, word = m[1], m[2]
        if word in SINGULAR:
            return self._place(number, word) if number.isdigit() else None
        if word in STOP or word in KINDS["f"] | KINDS["m"] | KINDS["n"] | KINDS["p"] or word in {"град", "ката"}:
            return f"{self._number(number, gender(f' {word}', 5))} {word}"
        return self._stem(number, word)

    @staticmethod
    def _end(m: re.Match[str]) -> str:
        """The ending of an ordinal before the noun that comes next."""
        noun = re.match(r"\S* ([^\W\d_]+)", after(m))
        kind = SINGULAR.get(noun[1], ["m"])[0] if noun else "m"
        return {"m": "и", "f": "а", "n": "о"}[kind]

    @staticmethod
    def _law(short: str) -> str:
        said = {"а": "алинея", "ч": "член", "т": "точка"}[short[0].lower()]
        return said.capitalize() if short[0].isupper() else said

    def _place(self, number: str, word: str) -> str:
        return f"{self._nth(number, {'m': 'и', 'f': 'а', 'n': 'о'}[SINGULAR[word][0]])} {word}"

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower().rstrip(".")] - 1]

    @staticmethod
    def _day(name: str) -> str:
        said = DAYS[name.lower().rstrip(".")]
        return said.capitalize() if name[0].isupper() else said

    def _of(self, year: str | None, noun: str | None = "") -> str:
        if not year:
            return ""
        if len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        # Before Christ also has years below a thousand.
        name = "" if not noun else " годината" if noun.strip() == "годината" else " година"
        return f" {self._year(year)}{name}"

    @staticmethod
    def _link(written: str | None) -> str:
        return (
            written if written and written.strip() in {"и", "или", "до", ","} else " и " if written == "/" else " до "
        )

    @staticmethod
    def _opens(m: re.Match[str]) -> bool:
        """Whether "През 2014 г. България ..." goes on after the stop: the year is in the first words of a sentence."""
        return bool(
            re.search(
                r"(?:^|[.!?\n]\s*|[,(] ?)(?:През|В|Във|До|От|На|След|Към|Около|Преди|Само през|И през|през|от|до|на|в)"
                r"(?: [^\s.!?]+){0,3} $",
                before(m),
            )
            and re.match(r"\s[„А-ЯA-Z]", after(m))
        )

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said.capitalize() if written[0].isupper() else said

    def _year_stop(self, m: re.Match[str], said: str) -> str:
        return said if self._opens(m) else stopped(m, said)

    def _date(self, day: str, month: str, year: str | None = None, noun: str | None = "") -> str | None:
        number = from_roman(month.translate(CYRILLIC_ROMAN)) if not month.isdigit() else int(month)
        if not is_date(day, str(number)):
            return None
        return f"{self._nth(day)} {self.language.months[number - 1]}{self._of(year, noun)}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, noun, last, last_month, last_year, last_noun = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month) or len(last_month) < 2:
            return None
        # No clock has 24 hours and more: "21.07-24.07" are days.
        days = month and re.fullmatch("0[1-9]|1[0-2]", month) and max(int(day), int(last)) > 23
        if (
            not last_year
            and not days
            and (not ON_DAY.search(before(m)) or is_unit(after(m)) or re.match(HOURS, after(m)))
        ):
            return None
        first = self._date(day, month, year, noun) if month else self._nth(day)
        written = re.search(r"\s(до|и|или)\s", m[0])
        return stopped(
            m, f"{first} {written[1] if written else 'до'} {self._date(last, last_month, last_year, last_noun)}"
        )

    def _full_date(self, m: re.Match[str]) -> str | None:
        if (m[2] == "." and len(m[4]) == 2 and VERSION.search(before(m))) or (
            len(m[4]) == 2 and re.match(rf"\s?{MONEYS}", after(m))
        ):
            return None
        said = self._date(m[1], m[3], m[4], m[5])
        # "05/31/2014" has the month first.
        if not said and m[2] == "/" and m[3].isdigit():
            said = self._date(m[3], m[1], m[4], m[5])
        return said and self._year_stop(m, said)

    def _short_date(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if not is_date(m[1], m[3]) or VERSION.search(ahead) or RATIO.search(ahead):
            return None
        if m[2] == "/" and (m[1] == "1" or is_followed(after(m))):
            return None
        zeros = m[4] and m[1][0] == "0" and m[3][0] == "0"
        if zeros:
            return self._date(m[1], m[3])
        near = ON_DAY.search(ahead) and not re.search(r"(?i)(?:час\w*|курс\w*|оценка|с) $", ahead)
        if not near or (m[4] and ends_sentence(m) and m[1][0] != "0" and m[3][0] != "0"):
            return self._date(m[1], m[3]) if near and m[4] else None
        return stopped(m, self._date(m[1], m[3]) or "")

    def _year_range(self, m: re.Match[str]) -> str | None:
        first, sign, last, noun = m.groups()
        if sign == "/" and len(last) == 4 and re.search(r"(?i)(?:№|номер|N|дело) ?$", before(m)):
            return self._year_stop(m, f"{self._say(first)} от {self._of(last, noun).strip()}")
        if (len(last) == 2 and int(last) <= int(first[2:]) and not noun) or (int(first) < 1300 and not noun):
            return None
        if re.match(rf"{TO}{N}\s?{COUNTS}", after(m)):
            return None
        if len(last) == 4 and not noun and (int(last) < int(first) or is_followed(after(m))) and is_unit(after(m)):
            return None
        said = self._of(last, noun).strip() if len(last) == 4 else self._year(last) + (" година" if noun else "")
        joint = ", " if sign == "/" else " и " if re.search(r"(?i)между $", before(m)) else " до "
        said = f"{self._year(first)}{joint}{said}"
        return self._year_stop(m, said)

    def _short_g(self, m: re.Match[str]) -> str:
        """The "г." of a small number: years of age or of time, or grams."""
        number, ahead, follows = m[1], before(m), after(m)
        size, weighs = float(number.replace(",", ".")), is_weight(m)
        if number.isdigit() and size > 100 and m[2] and size % 10 and not weighs:
            return self._year_stop(m, self._of(number, " година").strip())
        near = YEARS_NEAR.search(ahead) or (m[2] and number.isdigit() and re.search(r"[-–,(] ?$", ahead))
        # "Преди 100 г.", "200 г. от рождението", "учи 5 г. право".
        whole = m[2] and number.isdigit() and not weighs
        spans = whole and (size < 31 or SPAN.search(ahead) or re.match(r" от [а-яА-Я]+(?:ото|ето)(?!\w)", follows))
        ages = m[2] and number.isdigit() and re.match(r"\s*$|[,;)]| и ", follows)
        years = (
            YEARS_AFTER.match(follows)
            or spans
            or (size < 100 and not weighs and (ages or (near and (m[2] or number.isdigit())) or PEOPLE.search(ahead)))
        )
        if years and number[-2:] in {",5", ".5"}:
            return self._and_half(m, None, number[:-2], "г")
        if years:
            return stopped(m, f"{self._number(number, 'f')} {'година' if number == '1' else 'години'}")
        return stopped(m, f"{self._number(number, 'm')} {'грам' if number == '1' else 'грама'}")

    def _year_alone(self, m: re.Match[str]) -> str | None:
        """A number of four digits that is a year by the words beside it, or by its size when nothing is counted."""
        ahead, follows = before(m), after(m)
        # "Между 1000 и 2000 лева".
        range_of = re.match(rf"(?:{TO}| на ){N}(?:\s?{COUNTS}| [а-я]+[аи](?!\w))", follows)
        if range_of or int(m[1]) < 1300 or PAID.search(ahead):
            return None
        if is_unit(follows) or re.search(r"(?i)(?<!\w)(?:№|номер|тел|код|ISO|EN|цена|над|под|бл|бл\.) ?$", ahead):
            return None
        noun = re.match(r" ([^\W\d_]+)", follows)
        counts = (
            noun and noun[1].lower() not in STOP and noun[1][0].islower() and of_many(noun[1]) and noun[1][-1] in "аяие"
        )
        if counts or int(m[1]) > 2099:
            return None
        # "Hotel House Vesna 1479" is a name.
        if (
            not YEAR_AHEAD.search(ahead)
            and re.search(r"[A-Za-z]+[ -]$", ahead)
            and (int(m[1]) < 1700 or re.match(r" [а-яА-Я]", follows))
        ):
            return None
        return self._year(m[1])

    def _clock(self, hour: str, minutes: str | None) -> str:
        said = self._say(hour, "m")
        if not minutes or minutes == "00":
            return f"{said} часа"
        return f"{said} и {self._say(minutes, 'f')}"

    def _counted(self, digits: str, unit: str) -> str:
        one, many, kind = UNITS[unit]
        return f"{self._say(digits, kind)} {one if int(digits) == 1 else many}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, last, last_minutes, noun = m.groups()
        ahead = before(m)
        colon = re.search(r"\d:\d", m[0])
        first_noun = re.match(rf"[\d:.,]+{HOURS}", m[0])
        round_times = minutes in {"00", "15", "30", "45"} and last_minutes in {"00", "15", "30", "45"}
        if not (noun or first_noun or colon) and NO_CLOCK.search(ahead):
            return None
        if not (noun or first_noun) and not (
            colon
            or round_times
            or (CLOCK_NEAR.search(ahead) and minutes and last_minutes and re.search("[05]$", minutes))
        ):
            return None
        if not (noun or first_noun) and (SCORE.search(ahead) or not (minutes and last_minutes)):
            return None
        # "2 часа и 10 минути" is one time.
        if first_noun and re.match(r"\s?мин", after(m)):
            return None
        joint = re.search(r"\s(?:до|и|или)\s", m[0])
        joint = joint[0] if joint else " и " if re.search("(?i)между $", ahead) else " до "
        if joint == " до " and "до" not in m[0] and re.search(r"(?i)(?<!\w)(?:към|около) $", ahead):
            joint = "-"
        whole = minutes in {None, "00"}
        first = self._say(hour, "m") if whole and last_minutes in {None, "00"} else self._clock(hour, minutes)
        said = self._clock(last, last_minutes)
        if noun and not said.endswith("часа"):
            said += " часа"
        return stopped(m, f"{first}{joint}{said}")

    # ---- Roman numbers ----

    @staticmethod
    def _roman(written: str) -> str | None:
        """A Roman number in Latin letters, also from the Cyrillic ones that look alike."""
        digits = written.translate(CYRILLIC_ROMAN)
        return digits if roman(from_roman(digits)) == digits else None

    def _roman_place(self, m: re.Match[str]) -> str | None:
        digits = self._roman(m[1])
        if not digits:
            return None
        number, ahead, follows = from_roman(digits), before(m), after(m)
        if m[2]:
            return self._ended(str(number), m[2], follows)
        if re.match(r" ?в\.", follows):
            return self._nth(number)
        noun = re.match(r" ([^\W\d_]+)", follows)
        low = noun[1].lower() if noun else ""
        ends = {"m": "и", "f": "а", "n": "о"}
        if low in SINGULAR:
            return self._nth(number, ends[SINGULAR[low][0]])
        name = re.search(r"(?<!\w)([^\W\d_]+)\.? $", ahead)
        if name and name[1].lower() in SINGULAR:
            return self._nth(number, ends[SINGULAR[name[1].lower()][0]])
        if name and re.fullmatch("[А-Я][а-я]{2,}", name[1]) and (len(digits) > 1 or digits in "IV"):
            is_queen = name[1][-1] in "ая" and name[1] not in NEAR["kings_not"]
            return self._nth(number, "а" if is_queen else "и").capitalize()
        if low and noun and len(low) > 3 and re.search("[а-я]", low) and low not in STOP and digits != "X":
            return self._nth(number, ends[of_one(low) or "m"])
        if len(digits) > 1 and (digits[0] != "L") and digits != "XXL":
            return self._say(number)
        return None

    # ---- shares, money and units ----

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int) -> str | None:
        unit = m[m.lastindex] if m.lastindex and m[m.lastindex] in UNITS else None
        ahead, follows = before(m), after(m)
        # "4 5/6" is a number with its part.
        common = (
            bottom in {2, 3, 4} or (whole and re.match(r"\d+(?: и | )\d", m[0])) or re.match(r" (?:от|част)", follows)
        )
        if top >= bottom or not common or (not whole and LABEL.search(ahead)):
            return None
        kind = UNITS[unit][2] if unit else gender(follows, 1)
        name = (" " + UNITS[unit][1 if whole and whole != "1" else 0]) if unit else ""
        if bottom == 2:
            said = (
                f"{self._say(whole, kind)} и половина"
                if whole
                else "половин"
                if name or is_followed(follows)
                else "една втора"
            )
        else:
            part = {3: "трет", 4: "четвърт"}.get(bottom) or self._nth(bottom)[:-1]
            said = f"{self._say(top, 'f')} {part}{'а' if top == 1 and bottom != 4 else '' if top == 1 else 'и'}"
            said = f"{self._say(whole, kind)} и {said}" if whole else said
        return stopped(m, said + name)

    def _ratio(self, m: re.Match[str]) -> str:
        is_scale = RATIO.search(before(m)) or (m[1] == "1" and len(m[2]) > 1)
        return f"{self._number(m[1])} {'към' if is_scale else 'на'} {self._number(m[2])}"

    def _slashed(self, m: re.Match[str]) -> str:
        first, last, third, noun = m.groups()
        numbered = NUMBERED.search(before(m))
        if re.fullmatch(YEAR, last) and not third:
            return f"{self._digits(first)}{' от ' if numbered else ', '}{self._of(last, noun).strip()}"
        joint = ", " if numbered or third or re.fullmatch(YEAR, first) else " на "
        return joint.join(self._digits(part) for part in (first, last, third) if part)

    def _size(self, m: re.Match[str]) -> str:
        one, own, two, three, unit = m.groups()
        # "1 табл. х 3 дневно".
        if own and own.rstrip(".") in {"табл", "капс", "мл", "таблетка", "таблетки"} and not unit and not three:
            return stopped(m, f"{self._counted(one, own)} по {self._say(two)}")
        kind = UNITS[unit][2] if unit else "n"
        # "2 х 500 мл", "3 х 15 повторения" and "4х4" have "по", and a picture of "60х90" has "на".
        few = not unit and not own and float(self._split(one)[0]) < 30
        goods = own in PIECES or (not own and unit and unit.rstrip(".") in DATA["portions"])
        by = not three and (few or goods)
        first = self._number(one, "m" if own else "n" if by else kind)
        said = [f"{first} {UNITS[own][1]}" if own and own != unit else first]
        said += [self._number(number, kind) for number in (two, three) if number]
        return stopped(m, (" по " if by else " на ").join(said) + (f" {UNITS[unit][1]}" if unit else ""))

    @staticmethod
    def _per(what: str | None, *, money: bool = False) -> str:
        said = PER[what] if what else ""
        return said.replace("в ", "на ", 1) if money and said.startswith("в ") else said

    def _scaled(self, written: str, big: str) -> str:
        one, many, size = BIG[big]
        whole, decimals = self._split(written)
        if size and not decimals:
            return self._say(int(whole) * size)
        return f"{self._number(written, 'f' if size else 'm')} {one if whole == '1' and not decimals else many}"

    def _money(
        self,
        m: re.Match[str],
        one: str,
        two: str | None,
        big: str | None,
        money: str,
        per: str | None,
        *,
        minus: bool = False,
    ) -> str:
        single, many, kind, coin, coins, coin_kind = MONEY[money]
        amount = two or one
        whole, decimals = self._split(amount)
        # "4,9 лв." has ninety stotinki.
        if len(decimals) == 1 and decimals != "0" and coin and not two and not big and not MILLIONS.match(after(m)):
            decimals += "0"
        if big:
            said = f"{self._scaled(amount, big)} {many}"
        elif len(decimals) == 2 and coin:
            said = (
                f"{self._say(whole, kind)} {single if whole == '1' else many}" if int(whole) or decimals == "00" else ""
            )
            if decimals != "00":
                cents = f"{self._say(int(decimals), coin_kind)} {coin if decimals == '01' else coins}"
                said = f"{said} и {cents}" if said else cents
        else:
            said = f"{self._number(amount, kind)} {single if whole == '1' and not decimals else many}"
        if two:
            joint = re.search(r"\s(?:до|и|или)\s", m[0])
            joint = joint[0] if joint else " и " if re.search("(?i)между $", before(m)) else " до "
            first_whole, first_decimals = self._split(one)
            cents = len(first_decimals) == 2 and coin and not big
            first = (
                f"{self._say(first_whole, kind)} {many} и {self._say(int(first_decimals), coin_kind)}"
                if cents and first_decimals != "00"
                else self._number(first_whole if cents else one, "m" if big else kind)
            )
            said = f"{first}{joint}{said}"
        return ("минус " if minus else "") + said + (f" {self._per(per, money=True)}" if per else "")

    def _unit_range(self, m: re.Match[str]) -> str | None:
        one, own, two, big, unit, per = m.groups()
        if own and UNITS[own][0] != UNITS[unit][0]:
            return None
        if self._wrong_unit(m, unit, one) or DEVICE.search(before(m)):
            return None
        # "0-6м" is the age of a baby.
        if unit in {"м", "м."} and ((one == "0" and re.search(r"\d ?м", m[0])) or MONTHS_NEAR.search(before(m))):
            unit = "мес"
        unit = "°" if unit in {"гр", "гр."} and OVEN.search(before(m)) else unit
        years = (
            unit in {"г", "г."}
            and not is_weight(m)
            and (YEARS_AFTER.match(after(m)) or PEOPLE.search(before(m)) or not is_followed(after(m)))
            and int(self._split(two)[0]) < 100
        )
        unit = "год" if years else unit
        kind = UNITS[unit][2]
        joint = re.search(r"\s(?:до|и|или)\s", m[0])
        joint = joint[0] if joint else between(before(m))
        amount = f"{self._scaled(two, big)}" if big else self._number(two, kind)
        said = f"{self._number(one, 'm' if big else kind)}{joint}{amount} {UNITS[unit][1]}"
        return stopped(m, said + (f" {self._per(per)}" if per else ""))

    @staticmethod
    def _wrong_unit(m: re.Match[str], unit: str, number: str) -> bool:
        """Whether what looks like a unit is a word or a letter: "5 с половина", "21 А", "от 2 т. 3"."""
        follows, ahead = after(m), before(m)
        if unit == "вр.":
            return not re.match(
                r" (?:пресен |зелен |свеж )?(?:лук|магданоз|копър|репички|мента|босилек|джоджен|спанак)", follows
            )
        if unit == "кв":
            return " " in m[0]
        if unit in {"с", "s"}:
            return bool(re.match(r"\s?[\w„\"(]", follows)) or "." in m[0][-1:]
        if unit in {"A", "А", "V", "В", "W", "J"} and (
            LABEL.search(ahead) or (" " in m[0] and re.match(r" ?[„\"\w]", follows)) or re.search(r"[“\"] $", ahead)
        ):
            return True
        if unit in {"А", "В", "A", "V"} and not re.search("[.,]", number) and not CURRENT.search(ahead + " " + follows):
            usual = {"110", "120", "220", "230", "240", "380", "400"} | ({"12", "24", "48"} if unit == "V" else set())
            return number not in usual or unit in "АA"
        if unit in {"т.", "т"}:
            return bool(re.match(r" ?\d", follows)) or (unit == "т." and bool(LABEL.search(ahead)))
        if unit in {"in", "PS", "стр.", "бр.", "сл."} and re.match(r" \d", follows):
            return True
        return len(unit) == 1 and unit.isalpha() and bool(DEVICE.search(ahead)) and " " not in m[0] and number.isdigit()

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        if self._wrong_unit(m, unit, number):
            return None
        if unit in {"м", "м."} and MONTHS_NEAR.search(before(m)):
            unit = "мес"
        unit = "°" if unit in {"гр", "гр."} and OVEN.search(before(m)) else unit
        one, many, kind = UNITS[unit]
        whole, decimals = self._split(number)
        said = self._scaled(number, big) if big else self._number(number, kind)
        # "Правила-75см" has a dash, not a minus.
        lead = " " if sign and before(m)[-1:].isalpha() else {"+": "плюс ", None: ""}.get(sign, "минус ")
        name = one if whole == "1" and not decimals and not big else many
        return stopped(m, f"{lead}{said} {name}" + (f" {self._per(per)}" if per else ""))

    def _and_half(self, m: re.Match[str], first: str | None, whole: str, noun: str) -> str:
        """Hours, years and so on with a half: "час и половина", "две и половина години"."""
        one, many, kind = next(UNITS[unit] for start, unit in HALVES if noun.startswith(start))
        said = f"{one} и половина" if whole == "1" else f"{self._say(whole, kind)} и половина {many}"
        if whole == "0":
            said = f"половин {one}"
        return stopped(m, (f"{self._number(first, kind)} до " if first else "") + said)

    def _big(self, m: re.Match[str]) -> str | None:
        if m[2] in {"K", "К"} and re.search(r"(?i)(?:зла|верижк|пръстен|обеци|гривн|синджир)[^.!?]*$", before(m)):
            return f"{self._say(m[1], 'm')} карата"
        if m[2] in {"K", "К"} and m[1] in {"2", "4", "8"}:
            return None
        if m[2] in {"k", "к", "K", "К"} and DEVICE.search(before(m)):
            return None
        return stopped(m, self._scaled(m[1], m[2]))

    # ---- plain numbers and words ----

    def _star(self, m: re.Match[str]) -> str:
        return " ".join({"*": "звезда", "#": "диез"}.get(sign) or self._say(sign) for sign in m[0])

    def _foreign_phone(self, m: re.Match[str]) -> str:
        code, rest = m[1], m[2]
        if code.startswith("359"):
            code, rest = "359", code[3:] + rest
        return f"плюс {self._say(code)}, {self._groups(rest)}"

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, part, last = m.groups()
        if letters.lower() in STOP or (len(letters) > 2 and letters[0].islower() and re.search("[а-я]", letters)):
            return f"{letters} {self._number(digits)}" if not part and not last else None
        if letters in MONEY or f"{letters}." in WORDS:
            return None
        said = self._digits(digits) if len(digits) < 5 else self._groups(digits)
        said += f" точка {self._digits(part)}" if part else ""
        return f"{letters} {said}" + (f" {last}" if last else "")

    def _range(self, m: re.Match[str]) -> str | None:
        """A range, a score such as "3-1", or numbers side by side."""
        one, two = m[1], m[2]
        ahead, follows = before(m), after(m)
        if re.search(r"[A-Za-z]{2,} $", ahead) and re.fullmatch(r"\d{3}-\d{3}", m[0]):
            return f"{self._say(one)}, {self._say(two)}"
        small = re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two)
        sets = re.match(r", ?\d[:-]\d(?!\d)", follows) or re.search(r"\d[:-]\d(?:\(\d+\))?, ?$", ahead)
        if (
            small
            and (sets or SCORE.search(ahead) or SCORED.match(follows[1:15]) or int(one) >= int(two))
            and (not is_followed(follows) or int(one) >= int(two))
        ):
            return f"{self._say(one)} на {self._say(two)}"
        if DEVICE.search(ahead) or (one.isdigit() and two.isdigit() and int(one) >= int(two) and " " not in m[0]):
            return f"{self._digits(one)}, {self._digits(two)}"
        kind = gender(follows, 5)
        joint = between(ahead)
        return self._number(one, kind) + joint + self._number(two, kind)

    def _plain(self, m: re.Match[str]) -> str:
        written, follows, ahead = m[1], after(m), before(m)
        whole, decimals = self._split(written)
        if decimals or (whole[0] == "0" and len(whole) > 1):
            return self._number(written)
        if len(whole) > 9 or (len(whole) > 6 and written.isdigit() and not whole.endswith("000")):
            return self._groups(written)
        number = int(whole)
        noun = re.match(r" ([^\W\d_]+)", follows)
        low = noun[1].lower() if noun else ""
        key = noun[1] if noun and noun[1] in SINGULAR else low
        labelled = LABEL.search(ahead)
        # "5 клас" and "3 място" are ordinals, "1 сезон" is a count.
        counts = (
            (number == 1 and not SINGULAR[key][1]) or number > 999 or (labelled and number > 99)
            if key in SINGULAR
            else 1
        )
        if number and not counts:
            return self._nth(number, {"m": "и", "f": "а", "n": "о"}[SINGULAR[key][0]])
        if labelled and not (is_followed(follows) and not noun[1][0].isupper()):
            return self._say(number)
        kind = gender(follows, number)
        # Votes are "гласа": "121 „за“", "„за“ – 22".
        voted = r"(?:за|против|въздържал\w*(?: се)?)(?!\w)[“\"]?"
        if re.match(rf" [„\"]{voted}", follows) or (
            re.search(rf"(?i)(?<!\w){voted} ?[–:-] $", ahead) and not is_followed(follows)
        ):
            return self._say(number, "m")
        # "2 от тях", "21!", "122 „против“", but no numbers of a list or a phone.
        if (
            not kind
            and number % 100 not in {11, 12}
            and (ECHOED.search(ahead) or AGED.search(ahead))
            and re.match(ELLIPSIS, follows)
        ):
            kind = "f" if AGED.search(ahead) else echo(ahead, number)
        return self._say(number, kind)

    def _word(self, m: re.Match[str]) -> str | None:
        written, ahead, follows = m[0], before(m), after(m)
        low = written.lower()
        name = written if written in WORDS else low if low in WORDS else None
        if name is None or is_english(m) or (written.isupper() and len(written) > 1 and written not in WORDS):
            return None
        said = self._meant(name, ahead, follows)
        if said is None:
            return None
        if written[0].isupper() and said[0].islower():
            said = said[0].upper() + said[1:]
        titled = said.split(" ")[0].lower() in DATA["before_names"]
        ends = written.endswith(".") and (ends_sentence(m) if not titled else not follows.strip())
        return f"{said}." if ends else said

    @staticmethod
    def _meant(name: str, ahead: str, follows: str) -> str | None:
        """What a short form with more than one meaning stands for here, or None for a plain word."""
        if WORDS[name] == "така наречен":
            noun = re.match(r"[ „\"“]*([^\W\d_]+)", follows)
            kind = noun and of_one(noun[1].lower())
            # After a preposition it has the article: "в така наречения".
            if noun and re.search(r"(?i)(?<!\w)(?:в|във|на|от|с|със|до|за|към|при|по|чрез|през|след|без) $", ahead):
                return "така наречен" + ("ите" if noun[1][-1] == "и" else {"f": "ата", "n": "ото"}.get(kind, "ия"))
            return "така наречен" + ("и" if noun and noun[1][-1] == "и" else {"f": "а", "n": "о"}.get(kind, ""))
        # "В 89-ата мин.", "на 23-ти км".
        if name in UNITS and re.search(r"\d-?(?:[аяи]?т[аияо]|[врм][аи]|[аи]) $", ahead):
            return UNITS[name][0]
        if name == "вр." and named_next(follows):
            return "връх"
        if name == "вр.":
            return "врати" if re.search(r"\d $", ahead) else "време"
        if name == "мл." and not re.search(r"\d ?$", ahead):
            noun = re.match(r" ([а-я]+)", follows)
            kind = noun and noun[1] not in NEAR["ranks"] and of_one(noun[1])
            return {"f": "млада", "n": "младо", "m": "млад", "p": "млад"}.get(kind or "", "младши")
        if name == "о.":
            return (
                "остров"
                if re.search(r"(?i)(?<!\w)(?:на|до|от|край|в|към|и) $", ahead) and named_next(follows)
                else ("отец" if named_next(follows) else None)
            )
        if name == "АМ":
            return (
                WORDS[name]
                if re.match(r" ?[„\"“]?(?:Тракия|Хемус|Струма|Марица|Европа|Люлин|Черно море|Калотина)", follows)
                else None
            )
        if name == "преп.":
            return "преподобни" if named_next(follows) and not re.search(r"ст\. $", ahead) else "преподавател"
        if name == "м.":
            return "месец" if re.match(rf" ?{MONTH}", follows) else None
        if name == "гл." and re.search(r"\d ?$", ahead):
            return "глава"
        if name in {"стр.", "стр"} and re.match(r" ?\d+ ?[-–] ?\d", follows):
            return "страници"
        if name in DATA["by_next"]:
            named, numbered, alone = DATA["by_next"][name]
            letter = r"| ?[„\"]?[а-яА-Я][“\"]?(?!\w)" if not named else ""
            if re.match(r" ?(?:№ ?)?\d" + letter, follows):
                return numbered
            return named if named_next(follows) else alone
        if name in UNITS and re.search(r"(?i)(?<!\w)(?:за|на|един|всеки|цена) $", ahead) and name != "%":
            return UNITS[name][0]
        if name in {"%", "°", "$", "€", "‰"} and re.search(r"[\w]$", ahead):
            return None
        return WORDS[name]
