"""Signs that mean two things in Ukrainian, and what the text would be if the other thing is meant.

The code reads "20.09" as a fraction or as a date and is never in doubt. Here is the other kind for each such sign, so
that a person can pick it: the text is read again with the sign rewritten, and where the words differ both are offered.
"""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import Other
from mimvox_normalizer.written import from_roman, roman

MONTHS = (
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
)
MONTH = "|".join(MONTHS)
# What measures or multiplies the number before it, so that it is no date, no version and no ratio.
UNIT = (
    r"(?! ?(?:[%°‰$€£₴]|(?:млн|млрд|тис|трлн|грн|долар|євро|гривень|відсот|бал|раз|градус|мільйон"
    r"|мільярд|тисяч|тонн|метр|літр|кілограм)"
    r"|(?:[кмсдгМ]?м|[кмц]?г|[км]?л|га|т|[ГМкТ]?(?:Б|Гц|Вт|В|б)|А|[GMTk]?(?:B|Hz|W)|год|хв|сек|с)(?:[²³23./]|(?!\w))))"
)
SCORE = re.compile(
    r"(?i)рахун|перемог|перемож|матч|\bгол|програ|сет[иіу]?\b|тайм|клуб|гравц|ракетк|нічи|поступ"
    r"|кубк|фінал|\bФК|турнір|футбол|хоке|чемпіон|\bліг|раунд|суперн"
)
TEAMS = re.compile(r"[»”\"] ?[-–—] ?[«“\"]")
BOOK = re.compile(r"[А-ЯІЇЄҐ][а-яіїєґ']+\.? ?$|[,;] ?$")
MONEY = re.compile(r"(?i)цін|варт|кошту|зарпл|оплат|купи|прода|знижк")
COLD = re.compile(r"(?i)°|градус|температур|мороз|тепла|холод|погод|діоптр")
if TYPE_CHECKING:
    from collections.abc import Iterator

LATIN = str.maketrans("ІХ", "IX")

DATE = re.compile(rf"(?<![\w.,/:–—-])(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])(?![\w.]|,\d){UNIT}")
CLOCK = re.compile(r"(?<![\w.,/:-])((?:[ОоЗз]|[Дд]о|[Пп]ісля|[Вв]ід) )([01]?\d|2[0-3])\.([0-5]\d)(?![\w.]|,\d)" + UNIT)
VERSION = re.compile(rf"(?<=[A-Za-z] )(\d{{1,3}})\.(\d{{1,2}})(?![\w.]|,\d){UNIT}")
SECTION = re.compile(r"(?<!\w)((?i:пп?|табл|рис|розділ\w*|глав\w*|пункт\w*|мал)\.? ?)(\d{1,2})\.(\d{1,2})(?![\w.]|,\d)")
LISTED = re.compile(
    rf"(?<![\w.,])(\d{{1,2}}),(\d{{1,2}})(?![\w.,])(?= (?:{MONTH}|клас|груп|курс|розділ|поверх|ст\.|частин))"
    r"|(?<=[СсПпЧч]т\. )(\d{1,3}),(\d{1,3})(?![\w.,])|(?<=[пч]\. )(\d{1,3}),(\d{1,3})(?![\w.,])"
)
PAIR = re.compile(rf"(?<![\w:.,/=–—-])(\d{{1,3}}) ?: ?(\d{{1,4}})(?![\w:]|[.,/-]\d){UNIT}")
VOLUMES = re.compile(r"(?<![\w.,])((?:[УуВв]|[Нн]а) )?(\d{1,2}) т\.")
VOLUME = re.compile(r"(?<!\w)[Тт]\. ?(?=\d{1,3}(?![\d-]))")
TOWN = re.compile(r"(?<=(?<!\d)\d\d) ?м\. ?(?=[А-ЯІЇЄҐ][а-яіїєґ'])")
EARLY_YEAR = re.compile(r"(?<![\w.,–—-])([1-9]\d\d) ?р\.")
OLD_YEAR = re.compile(r"(?<![\w.,–—-])((?:1[5-9]|20)\d\d) ?г\.?(?!\w)")
TIMES = re.compile(r"(?<![\w.,–—-])([1-6]) ?р\.?+(?= ?(?:[/,;.)]|$|на |в |щод|за |по ))")
GRAMS = re.compile(r"(?<=\d) ?гр\.?(?![\w/])")
LONE = re.compile(r"(?<=[а-яіїєґ,»)] )([IVXІХ]{1,6})(?=[ .,;:)]|$)")
DASH = re.compile(r"(?:^|(?<=[\s(]))[-−–](?=\d)")
CODE = re.compile(r"(?<=[A-ZА-ЯІЇЄҐa-z]-)(\d{1,3}) (\d{3})(?!\d)")
ITEM = re.compile(r"^(\d{1,2}) (?=[А-ЯІЇЄҐ][а-яіїєґ])")
WHOLE = r"ціл"


def _kinds(text: str) -> Iterator[tuple[int, int, str, str]]:
    """(start, end, what to write there, what the present words must have) for each sign with a second meaning."""
    for m in DATE.finditer(text):
        yield *m.span(), f"{int(m[1])} {MONTHS[int(m[2]) - 1]}", "ціл|нуль"
    for m in CLOCK.finditer(text):
        yield *m.span(), f"{m[1]}{m[2]}:{m[3]}", WHOLE
    for m in VERSION.finditer(text):
        yield *m.span(), f"{m[1]} крапка {m[2]}", WHOLE
    for m in SECTION.finditer(text):
        yield *m.span(), f"{m[1]}{m[2]} крапка {m[3]}", WHOLE
    for m in LISTED.finditer(text):
        first, second = (part for part in m.groups() if part)
        yield *m.span(), f"{first}, {second}", WHOLE
    for m in PAIR.finditer(text):
        clock = int(m[1]) < 25 and len(m[2]) == 2 and int(m[2]) < 60
        if not clock and not SCORE.search(text) and not TEAMS.search(text) and not BOOK.search(text[: m.start()]):
            yield *m.span(), f"{m[1]} до {m[2]}", ""
    for m in VOLUMES.finditer(text):
        number, inside = int(m[2]), m[1] and m[1][0] in "УуВв"
        word = "томах" if inside else "том" if number == 1 else "томи" if number in {2, 3, 4} else "томів"
        yield *m.span(), f"{m[1] or ''}{number} {word}", "тонн"
    for m in VOLUME.finditer(text):
        yield *m.span(), "том ", r"^(?!.*(?:том|телефон))"
    for m in TOWN.finditer(text):
        yield *m.span(), " місто ", "метр"
    for m in EARLY_YEAR.finditer(text):
        yield *m.span(), f"{m[1]}-го року", r"рок(?:ів|и|ам|ах)"
    for m in OLD_YEAR.finditer(text):
        yield *m.span(), f"{m[1]} р.", "грам"
    for m in TIMES.finditer(text):
        yield *m.span(), f"{m[1]} {'раз' if m[1] == '1' else 'рази' if m[1] < '5' else 'разів'}", "р[оі]к"
    if MONEY.search(text):
        for m in GRAMS.finditer(text):
            yield *m.span(), " грн", "грам"
    for m in LONE.finditer(text):
        digits = m[1].translate(LATIN)
        after = text[m.end() :]
        if roman(from_roman(digits)) != digits or (m[1] == "І" and not re.match(r" [А-ЯІЇЄҐ]", after)):
            continue
        yield *m.span(), str(from_roman(digits)), r"[IVXІХ]"
    if not COLD.search(text):
        for m in DASH.finditer(text):
            yield *m.span(), "– ", "(?i)мінус"
    for m in CODE.finditer(text):
        yield *m.span(), f"{m[1]}, {m[2]}", ""
    for m in ITEM.finditer(text):
        yield *m.span(), f"{m[1]}. ", ""


def others(text: str) -> list[Other]:
    return [Other(text[:start] + by + text[end:], only) for start, end, by, only in _kinds(text)]
