"""Mongolian in Cyrillic letters: the last number word takes "н" ahead of a noun, and endings join it."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
NUMERALS, UNITS, BIG, MONEY, PER = DATA["numerals"], DATA["units"], DATA["big"], DATA["money"], DATA["per"]
DAYS, DISTRICTS, ENGLISH, NEAR = DATA["days"], DATA["districts"], DATA["english"], DATA["near"]
# Words after a number that belong to the sentence and not to the number: "20 гаруй" is "хорь гаруй".
# The letters of number plates: a town or a province, and the series.
PLATE = r"(?:У[БНАКЕ][А-Я]|(?:АР|БӨ|БУ|БХ|ГА|ГС|ДА|ДГ|ДО|ДУ|ЗА|ОР|ӨВ|ӨМ|СҮ|СЭ|ТӨ|УВ|ХО|ХӨ|ХЭ)[АБ])"
ALONE = {forms[0]: word for word, forms in NUMERALS.items()}
PLAIN, NO_VERB = set(DATA["plain"]), set(DATA["no_verb"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])})(?!\w){rest}$")


# A number: "12 500", "1'200'000", "200,000", "1.200.000", "20, 000", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:[.,]\d+)?|[1-9]\d{0,2}(?:['’`]\d{3})+(?!\d)"
    r"|[1-9]\d{0,2}(?:,\d{3})+(?!\d)(?:\.\d+)?"
    r"|[1-9]\d{0,2}(?:\.\d{3})+,\d\d?(?!\d)|[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\d)|[1-9]\d{0,2}, 000(?!\d)|\d+(?:[.,]\d+)?)"
)
START = r"(?<!\w)(?<!\d[.,/:–—-])"
LOOSE = r"(?<!\w)(?<!\d[.,/:])"
END = r"(?![\w/]|[.,:]\d)"
DASH = r"\s?[-–—‑−~]\s?"
# "50 тнийн", "5кгаас": the ending without a hyphen, after units that have no vowel.
GLUED = r"(?=(?:ы?ы?н|ийн|ы?г|ийг|аас|ээс|оос|өөс|аар|ээр|оор|өөр|т[аэо]й|д|т)(?!\w))"
UNIT = rf"(?:(?:{longest_first(UNITS)})(?![^\W_]|[²³])|(?:кг|км|см|мм|тн|мл|мг|гр){GLUED})"
SIGNS = longest_first(name for name in MONEY if not name[-1].isalpha())
MONEYS = rf"(?:(?:{SIGNS})|төг{GLUED}|(?:{longest_first(name for name in MONEY if name[-1].isalpha())})(?![^\W_]))"
# "мянга" and "мянган" stay as they are written, but with a sign of money the word has to agree with it.
BIGS = rf"(?:(?:мян|мянг|к|К|k|K|тэрб|млн|млрд|mln)(?![^\W_])|(?i:сая|тэрбум|мянган?)(?=\s?{MONEYS}))"
PER_WHAT = rf"\s?/\s?({longest_first(PER)})(?![^\W_]|[²³])"
YEAR = r"(?:1\d{3}|20\d\d)"
MONTH = r"(?:-?\s?(?:р|дугаар|дүгээр|дугээр))?\s?сар(?:ын|ийн)"
# What stands after digits, joined, after a hyphen or after a space.
CASES = re.compile(
    r"(?:(?P<nth>(?:дугаар|дүгээр|дугээр|дүгаар)(?![тл]ай)|р(?=(?:т|ын|ыг|аас)?(?!\w)))(?P<rest>т|ын|ийн|ыг|ийг|аас|ээс|аар|ээр)?"
    r"|(?P<days>н[ыи]й?)х?|(?P<object_n>н(?:ыг|ийг))|(?P<from_n>н(?:аас|ээс|оос|өөс))|(?P<by_n>н(?:аар|ээр|оор|өөр))|(?P<at_n>нд)"
    r"|(?P<of>г?(?:ын|ийн))х?|(?P<object>г?(?:ыг|ийг)|г)|(?P<from>[гиь]?(?:аас|ээс|оос|өөс|ас|эс|ос|өс)|с)"
    r"|(?P<by>[гиь]?(?:аар|ээр|оор|өөр|ар|эр|ор|өр))"
    r"|(?P<many>[гиь]?(?:аад|ээд|оод|өөд|ад|эд|од|өд)(?:ын|ийн|ыг|ийг)?)"
    r"|(?P<with>т[аэо]й(?:г(?:[аэоө]{2}с?|ийн)?|[дг][аэоө]{2})?)|(?P<at>[дт])|(?P<noun>н)|(?P<only>х[аэоө]н)|(?P<all>(?:уу|үү|у|ү)?л(?:аа|ээ|оо|өө|ан[гд]|эн[гд]))"
    r")(?P<own>аа|ээ|оо|өө)?(?![\w])",
    re.IGNORECASE,
)
JOINT = re.compile(r"[-–—‑]\s?|\s[-–—‑](?=[^\W\d_])|(?<=[\d%°])(?=[^\W\d_])")
# Endings that stand after a space too: "16 нд", "5 р анги".
APART = re.compile(
    r" (?=(?:р|дугаар[а-я]{0,3}|дүгээр[а-я]{0,3}|дугээр|нд|ны|ний|ныг|нийг|наас|нээс|ноос|нөөс|аас|ээс|оос|өөс"
    r"|ыг|ийг|ын|ийн|т[аэо]й)(?!\w))",
    re.IGNORECASE,
)
# "99112233 дугаарын утас" is a number to call and no ordinal.
TO_CALL = re.compile(r" дугаар[а-я]* (?:утас|утс|залга|холбо|лавла|руу)")
VERB = re.compile(
    r"\w{2,}(?:с[аэоө]н|ж?жээ|чээ|л(?:аа|ээ|оо|өө)|д[аэоө]г|н[аэоө]|[лрвс]ж|[дт][аэоө]ж|\w[а-яөү](?:аад|ээд|оод|өөд))"
)
NEXT = re.compile(r"[ ]+[\"«“„'(]?(\w+)")
COUNTED = re.compile(rf" ?(?:он(?:ы|д|оос|ыг|той)?(?!\w)|(?:{longest_first(DATA['counted'])}))", re.IGNORECASE)
WE = re.compile(r"(?i)(?<!\w)(?:бид|тэд|эд|та) $")
LATIN_NAME = re.compile(r"(?<![A-Za-z\d/])[A-Za-z][\w.&'’-]* $")
IN_MONTH = re.compile(r"(?i)сар(?:ын|ийн) (?:\d{1,2}(?:-?н[ыи]й?)?(?:, ?| ба | болон |\s?[-–]\s?))*$")
LINE_START = re.compile(r"(?:^|\n)[\s•–-]*$")
CLOCK, CODE, PHONE = (
    near("clock", r"[ :]*"),
    near("code", r"(?: [а-яөү]+)?[^\w\n]{0,4}"),
    near("phone", r"[^.!?\n]{0,40}"),
)
CLOCK_AFTER = re.compile(r"\s?-?цаг", re.IGNORECASE)
WON = rf"(?:(?:{longest_first(NEAR['score'])})(?!\w)|(?:{longest_first(NEAR['won'])})\w*)"
SCORE = re.compile(rf"(?i)(?<!\w){WON}[^.!?\n]{{0,40}}$")
SCORE_AFTER = re.compile(rf"(?i)(?:-[а-яөү]+)?\s*{WON}")
COLD, VERSE, KINGS = near("cold", r"[^.!?\n]{0,30}"), near("verse", " "), near("kings", " ")
ADDRESS, PRESSURE = near("address", r"[^.!?\n]{0,12}"), near("pressure", r"[^.!?\n]{0,20}")
PAIRS = re.compile(rf" (?:{longest_first(NEAR['pairs'])})(?!\w)")
DATED = re.compile(r"(?:\s?-?\s?(?:н[ыи]й?|нд|н(?:аас|ээс|оос|өөс))(?!\w)|\s(?:өдөр|өдр|хүртэл(?!х)|гараг|\d\d?:\d\d))")
DAY_WRITTEN = re.compile(r"\s?-?\s?(?:н[ыи]й?|нд|н(?:аас|ээс|оос|өөс))(?!\w)|\sөд[өр]")
LAW = re.compile(r"(?i)(?:хуул|зүйл|журм|дүрм|тогтоол|гэрээн|стандарт)[а-яөү]* $")
CLAUSE = re.compile(r"-?\s?(?:дахь|дэх|дугаар|дүгээр|р)?-?\s?(?:зүйл|заалт|хэсэг|хэсг|дахь|дэх|дугаар|дүгээр)")
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
LOOKS = str.maketrans("aceopxyuABCEHKMOPTX", "асеорхуиАВСЕНКМОРТХ")
OLD_FONT = str.maketrans("єЄїЇ", "өӨүҮ")
SUMS = (
    dict.fromkeys("-−–", "хасах")
    | dict.fromkeys("xXхХ×*", "үржих")
    | dict.fromkeys("÷/:", "хуваах")
    | {"+": "нэмэх", "=": "тэнцүү"}
)
R = "[IVXХ]"
ROMAN = rf"(?<![\w.-])(?={R})[XХ]{{0,3}}(?:I[XХ]|IV|V?I{{0,3}})(?!\w)"
ROMAN_NOUN = re.compile(rf"(?i:(?:-?(?:р|дугаар|дүгээр))?[ -](?:{longest_first(NEAR['roman'])})(?!\w))")
FILES, SITES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip|apk", r"com|org|net|mn|ru|info|tv|edu|gov|biz|io|me|cn|kr|jp|uk"


# A number of degrees, and not the start of a telephone number.
SMALL = r"\d\d?(?![\w(-]| ?[\d(])"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


# The words of numbers and their endings.


def cardinal(number: int) -> str:
    """A number as it stands alone. All words but the last one are in the form that stands ahead of a noun."""
    if number < 10:
        return DATA["ones"][number]
    if number < 100:
        size, name = 10, DATA["tens"][number // 10 - 1]
    else:
        sizes = ((10**12, "их наяд"), (10**9, "тэрбум"), (10**6, "сая"), (1000, "мянга"), (100, "зуу"))
        size, name = next(pair for pair in sizes if number >= pair[0])
        if number >= 2 * size or size > 1000:
            name = f"{ahead_of_noun(cardinal(number // size))} {name}"
    if not number % size:
        return name
    # "Мянга" keeps its form inside a number: "хоёр мянга арван".
    return f"{name if name.endswith('мянга') else ahead_of_noun(name)} {cardinal(number % size)}"


def ahead_of_noun(words: str) -> str:
    head, last = split(words)
    return head + NUMERALS[last][0] if last in NUMERALS else words


def split(words: str) -> tuple[str, str]:
    """The words ahead of the last one, and the last one as it stands alone."""
    head, gap, last = words.rpartition(" ")
    return head + gap, ALONE.get(last, last)


def ordinal(number: int | str) -> str:
    head, last = split(cardinal(int(number)))
    return head + NUMERALS[last][4]


def sound(word: str) -> str:
    """The vowel of the endings of a word: "а", "о", "э" or "ө"."""
    if word in NUMERALS:
        return NUMERALS[word][3]
    last = next((sign for sign in reversed(word.lower()) if sign in "аоуэөүеёияюы"), "а")
    return {"о": "о", "ё": "о", "ө": "ө", "э": "э", "ү": "э", "е": "э", "и": "э"}.get(last, "а")


def with_case(words: str, case: str, letter: str = "") -> str:
    """The words with an ending: `of` is "таван" and "тавын", `days` "тавны", `from` "таваас", `at` "тавд"."""
    head, last = split(words)
    vowel = sound(last)
    is_number = last in NUMERALS
    attributive, n_stem, stem = NUMERALS[last][:3] if is_number else (last, "", re.sub("ь$", "и", last))
    if not is_number and stem[-1] in "аоэөүу":
        stem = last if case == "at" else f"{last}г"
    y, yn = ("ы", "ын") if vowel in "ао" else ("ий", "ийн")
    if stem[-1] in "гжчшия" and not (last == "мянга" or stem == "ная"):
        yn = "ийн"
    double = vowel if stem[-1] in "ия" else vowel * 2
    if not n_stem:
        case = {"days": "of", "object_n": "object", "from_n": "from", "by_n": "by"}.get(case, case)
        if case == "of" and stem[-1] == "н":
            yn = y
    if case == "days":
        said = n_stem + y
    elif case == "object_n":
        said = f"{n_stem}{y if vowel in 'ао' else 'ий'}г"
    elif case == "from_n":
        said = n_stem + vowel * 2 + "с"
    elif case == "by_n":
        said = n_stem + vowel * 2 + "р"
    elif case == "at_n":
        said = f"{ {'нэг': 'нэгэн', 'хоёр': 'хоёрон'}.get(last, attributive) }{'д' if is_number else 'т'}"
    elif case == "of":
        said = f"{n_stem}ы" if stem == "ная" else stem.removesuffix("и") + yn
    elif case == "object":
        long = stem[-2:] in ("аг", "ог", "уг") and is_number
        said = stem if long else f"{stem}г" if stem[-1] == "я" else stem.removesuffix("и") + yn[:-1] + "г"
    elif case == "from":
        said = f"{stem}{double}с"
    elif case == "by":
        said = f"{stem}{double}р"
    elif case == "many":
        said = f"{stem}{double}д"
    elif case == "with":
        said = f"{last}т{'э' if vowel == 'ө' else vowel}й"
    elif is_number:
        said = f"{last}{'и' if last[-1] == 'ч' else ''}{letter or ('т' if last[-1] in 'гврс' else 'д')}"
    elif last[-1] in "тд":
        said = f"{last}{vowel}д"
    else:
        said = f"{last}{'т' if last[-1] in 'гврс' else 'д'}"
    return head + said


COLLECTIVE = {"хоёр": "хоёул", "гурав": "гурвуул", "дөрөв": "дөрвүүл", "тав": "тавуул", "зургаа": "зургуул"} | {
    "долоо": "долуул",
    "найм": "наймуул",
    "ес": "есүүл",
    "арав": "арвуул",
}


def bent(words: str, m: re.Match[str]) -> str | None:
    """The words with the ending that somebody wrote after the digits."""
    written = m[0].lower()
    case = next(name for name in CASES.groupindex if name not in {"rest", "own"} and m[name])
    head, last = split(words)
    if case == "nth":
        if last not in NUMERALS:
            return None
        said = head + NUMERALS[last][4]
        if rest := m["rest"]:
            kind = {"т": "at", "н": "of", "г": "object", "с": "from", "р": "by"}[rest[-1].lower()]
            said = with_case(said, kind)
    elif case == "noun":
        said = ahead_of_noun(words)
    elif case == "only":
        said = f"{words}х{sound(last)}н"
    elif case == "all":
        if last not in COLLECTIVE:
            return None
        said = (
            head
            + COLLECTIVE[last]
            + (written[-3:] if written[-1] in "гд" else "ээ" if last in ("дөрөв", "ес") else "аа")
        )
    else:
        said = with_case(words, case, written if case == "at" and written in "дт" else "")
        if case == "with" and (more := m["with"][3:].lower()):
            said += re.sub("[аэоө]", sound(last), more)
        if case == "many" and (more := m["many"][-1].lower()) in "нг":
            said += ("ын" if sound(last) in "ао" else "ийн") if more == "н" else "ыг"
        if written.endswith("х") and case in {"days", "of"}:
            said += "х"
    return said + (sound(last) * 2 if m["own"] else "")


def day(words: str) -> str:
    """A day of the month that stands alone: "арван хоёрон", "нэгэн"."""
    return re.sub("нэг$", "нэгэн", re.sub("хоёр$", "хоёрон", ahead_of_noun(words)))


def spelled(digits: str) -> str:
    """Digits of a telephone number or a code in twos, as people say them. A lone group of three is a number."""
    if len(digits) == 3 and digits[0] != "0":
        return cardinal(int(digits))
    start = len(digits) % 2
    pairs = [digits[:start]] * start + [digits[n : n + 2] for n in range(start, len(digits), 2)]
    return ", ".join(
        " ".join(cardinal(int(digit)) for digit in pair) if pair[0] == "0" else cardinal(int(pair)) for pair in pairs
    )


def grouped(written: str) -> str:
    return ", ".join(spelled(group) for group in re.findall(r"\d+", written))


def parse(written: str, *, measured: bool = False) -> tuple[int, str]:
    """The whole number and the decimals. "5.000" is a decimal only with a percent or a unit."""
    written = re.sub(r"[ '’`]", "", written)
    if re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3})+(?:\.\d+)?|(?:\.\d{3}){2,}|(?:\.\d{3})+,\d+)", written) or (
        re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", written) and (not measured or written.endswith("00"))
    ):
        written = re.sub(r"[.,](?=\d{3}(?!\d))", "", written)
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), decimals


def value(written: str, *, measured: bool = False) -> str:
    """The words for a number as written. Decimals are parts of ten and of a hundred: "хоёр аравны тав"."""
    if written.isdigit() and ((len(written) > 2 and written[0] == "0") or len(written) > 15):
        return " ".join(cardinal(int(digit)) for digit in written)
    whole, decimals = parse(written, measured=measured)
    if not decimals.strip("0"):
        return cardinal(whole)
    if len(decimals) > 3:
        return f"{cardinal(whole)} цэг {' '.join(cardinal(int(digit)) for digit in decimals)}"
    return f"{cardinal(whole)} {('аравны', 'зууны', 'мянганы')[len(decimals) - 1]} {cardinal(int(decimals))}"


def arabic(digits: str) -> int:
    return from_roman(digits.replace("Х", "X"))


def is_date(month: str, day_of: str) -> bool:
    return 1 <= int(day_of) <= 31 and 1 <= int(month) <= 12


def date(year: str, month: str, day_of: str) -> str:
    """A date without the ending of its day."""
    if len(year) == 2:
        year = ("20" if int(year) < 50 else "19") + year
    years = f"{ahead_of_noun(cardinal(int(year)))} оны " if year else ""
    return f"{years}{ordinal(month)} сарын {cardinal(int(day_of))}"


def english(number: int, *, nth: bool = False) -> str:
    if 1100 <= number < 2000 or 2010 <= number < 2100:
        rest = number % 100
        said = f"{english(number // 100)} {'hundred' if not rest else ('oh ' if rest < 10 else '') + english(rest)}"
    elif number < 20:
        said = ENGLISH["ones"][number]
    elif number < 100:
        said = ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    else:
        size, name = next(p for p in ((10**6, "million"), (1000, "thousand"), (100, "hundred")) if number >= p[0])
        said = f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if not nth:
        return said
    last = re.split("[ -]", said)[-1]
    return said.removesuffix(last) + (ENGLISH["nth"].get(last) or re.sub("y$", "ie", last) + "th")


def is_english(m: re.Match[str]) -> bool:
    around = before(m)[-45:] + " " + after(m)[:45]
    return not re.search("[Ѐ-ӿ]", around) and len(re.findall(r"(?<!\w)[A-Za-z]{2,}(?!\w)", around)) >= 3


def is_plain(text: str, end: int, *, named: bool = False) -> bool:
    """Whether the number before a place stands without a noun, so that its last word has no "н"."""
    word = NEXT.match(text, end)
    if not word or word[1][0].isdigit():
        return True
    if named and not COUNTED.match(text, end):
        return True
    said = word[1].lower()
    return said in PLAIN or (bool(VERB.fullmatch(said)) and said not in NO_VERB)


def closed(text: str, end: int, words: str, *, named: bool = False, is_day: bool = False) -> tuple[str, int]:
    """The words of a number and the end of its place, with a written ending or in the form for the next word."""
    if (quote := re.compile('(["”»])[-–]').match(text, end)) and (written := CASES.match(text, quote.end())):
        said = bent(words, written)
        if said:
            return said + quote[1], written.end()
    joint = JOINT.match(text, end) or APART.match(text, end)
    if joint:
        written = CASES.match(text, joint.end())
        # "11Р САРД" is an ordinal, but other single capitals are letters of a name.
        if written and len(written[0]) == 1 and written[0].isupper():
            is_nth = written[0] == "Р" and re.compile(r"\s?[А-ЯӨҮЁ]{2}").match(text, written.end())
            written = written if is_nth else None
        if TO_CALL.match(text, end):
            return words, end
        if is_day and written and written["noun"]:
            return day(words), written.end()
        if written and (said := bent(words, written)):
            return said, written.end()
        # "2010-онд", "5-анги", but not "COVID-19-Монгол".
        if joint[0] and re.compile(r"[а-яөүё]{2}").match(text, joint.end()):
            plain = is_plain(f" {text[joint.end() : joint.end() + 40]}", 0)
            return (words if plain else ahead_of_noun(words)) + " ", joint.end()
    if is_day:
        if re.compile(r" ?өд[өр]").match(text, end):
            return with_case(words, "days"), end
        if re.compile(r" (?:буюу|хүртэл)(?!\w)").match(text, end):
            return words, end
        if not NEXT.match(text, end) or is_plain(text, end):
            return day(words), end
    if re.compile(r"[а-яөүё]{2}").match(text, end):
        return ahead_of_noun(words), end
    if re.compile(r" хооронд").match(text, end):
        return with_case(words, "days"), end
    return (words if is_plain(text, end, named=named) else ahead_of_noun(words)), end


def closed_noun(text: str, end: int, words: str) -> tuple[str, int]:
    """The same after a unit: "240 кг-ыг", "50%-иас", "20₮ -ийн"."""
    joint = re.compile(r"\s?[-–‑]\s?|(?<=[%₮°])|(?<=[кмтг][гмнлр])(?=[а-яөү])|(?<=төг)(?=[а-яөү])").match(text, end)
    if joint and (written := CASES.match(text, joint.end())) and not written["nth"] and not written["noun"]:
        said = bent(words, written)
        if said:
            return said, written.end()
    return words, end


def clock(hour: str, minutes: str) -> str:
    said = f"{ahead_of_noun(cardinal(int(hour)))} цаг"
    return f"{said} {ahead_of_noun(cardinal(int(minutes)))} минут" if int(minutes) else said


def span(first: str, last: str, *, is_day: bool = False) -> str:
    """Where a range starts. Two numbers in a row are said one after the other: "гурав дөрвөн хоног"."""
    low, high = parse(first), parse(last)
    if not low[1] and not high[1] and high[0] == low[0] + 1 and (low[0] < 10 or low[0] > 1000 or is_day):
        return cardinal(low[0]) + ("," if low[0] >= 10 else "")
    return with_case(value(first), "from_n" if is_day else "from")


class Rules(Steps):
    def prepare(self, text: str) -> str:
        # Letters of old fonts, and "компанид1800" that has lost a space.
        text = super().prepare(text)
        text = re.sub(
            r"(?<=[а-яөүё])v+(?![a-z])|(?<![A-Za-z])v+(?=[а-яөүё])", lambda m: "ү" * len(m[0]), text.translate(OLD_FONT)
        )
        # Words with Latin letters that look like those of the alphabet: "гaзpaap".
        text = re.sub(
            r"[^\W\d_]+",
            lambda m: (
                m[0].translate(LOOKS)
                if re.search("[а-яөүё]", m[0]) and re.fullmatch("(?=.*[aceopxyu])[Ѐ-ӿaceopxyuABCEHKMOPTX]+", m[0])
                else m[0]
            ),
            text,
        )
        return re.sub(r"(?<=[а-яөүё]{4})(?=\d)", " ", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._english()
        yield from self._phones()
        yield from self._short_forms()
        yield from self._dates()
        yield from self._times()
        yield from self._scores()
        yield from self._sums()
        yield (
            rf"({ROMAN})\s?[-–—]\s?({ROMAN.replace('.-', '.')})(?={ROMAN_NOUN.pattern})",
            lambda m: f"{cardinal(arabic(m[1]))}, {ordinal(arabic(m[2]))}" if m[1] and m[2] else None,
        )
        yield ROMAN, self._roman
        yield from self._amounts()
        yield from self._numbers()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """A number after a short form's stop is one place with it: "х. 25" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            if last and gap in ("", " ") and text[last.end - 1] == "." and last.said[-1:] != ".":
                out[-1] = last._replace(end=place.end, said=f"{last.said.rstrip()} {place.said.lstrip()}")
            else:
                out.append(place)
        return out

    def is_ending(self, text: str, at: int, said: str) -> bool:
        return said.endswith(("дүүрэг", "Улаанбаатар")) and text[at - 1 : at] == "-"

    def _names(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w@])@[a-z_][\w.]*\w|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?![^\W_])",
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "хорин дөрөв долоо"
        # "7 (долоо)" says the number twice.
        yield (
            rf"{START}({N}) ?(?:\(|/)([а-яөүё ]+)(?:\)|/)",
            lambda m: (
                closed(m.string, m.end(), value(m[1]))
                if m[2].strip()
                in {said := value(m[1]), ahead_of_noun(said), f"нэг {said}", f"нэг {ahead_of_noun(said)}"}
                else None
            ),
        )

    def _english(self) -> Iterable[Step]:
        months = longest_first(name.capitalize() for name in ENGLISH["months"])
        yield (
            rf"(?<!\w)((?:{months})[a-z]*)\.? (\d{{1,2}})(?:st|nd|rd|th)?(?:,? ?({YEAR}))?(?![\w:])",
            lambda m: (
                f"{ENGLISH['months'][m[1][:3].lower()]} {english(int(m[2]), nth=True)}"
                + (f", {english(int(m[3]))}" if m[3] else "")
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,4}})(?:st|nd|rd|th)(?!\w)",
            lambda m: english(int(m[1]), nth=True) if re.match(" [A-Za-z]", after(m)) else ordinal(m[1]),
        )
        yield (
            rf"{START}(\d{{1,3}}(?:,\d{{3}})+|\d{{1,7}})(?![\w/-]|[.,:]\d)",
            lambda m: english(int(m[1].replace(",", ""))) if is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "од " + " од ".join(spelled(part) for part in m[1].split("*")) + " тор",
        )
        gap, free = r"[\s().–-]{0,3}", r"(?<!\w)(?<!\d[ ,/.:-])"
        yield rf"{free}\+\s?(\d{{1,3}}(?:{gap}\d){{6,12}})(?!\d)", lambda m: f"нэмэх {self._line(m[1])}"
        no_count = rf"(?![\w/]|[.,:]\d|-\d| ?(?:{MONEYS}|сая|мянга|төгрөг|хүн|он[ыд]))"
        yield (
            rf"{free}[5-9](?:\d{{3}}[- ]?\d{{4}}|\d(?:[- ]\d\d){{3}}|\d{{3}}[- ]\d\d[- ]\d\d|\d[- ]\d{{6}}){no_count}",
            lambda m: closed_noun(m.string, m.end(), self._line(m[0])),
        )
        yield (
            rf"{free}\d{{6}}(?=(?:,\s?| ба | болон | эсвэл )[5-9]\d{{7}}(?!\d)|{TO_CALL.pattern})",
            lambda m: spelled(m[0]),
        )
        # The post code of an address: "14200, Улаанбаатар".
        yield r"(?<![^\n])1\d{4}(?=, [А-ЯӨҮЁ])", lambda m: spelled(m[0])
        # "8294 ӨМА" is the plate of a car.
        yield (
            rf"{START}(\d{{4}})[ -]?({PLATE})(?!\w)(?! [А-ЯӨҮЁ]{{2}})",
            lambda m: f"{spelled(m[1])} {m[2]}" if not re.search("[А-ЯӨҮЁ]{2} $", before(m)) else None,
        )
        yield r"(?<![\w])\(\d{2,5}\)[ -]?\d{2,3}[- ]?\d{2,4}(?!\d)", lambda m: grouped(m[0])
        yield rf"{free}1[89]00[- ]?\d{{4}}{no_count}", lambda m: self._line(m[0])
        yield (
            rf"{free}(?:\d\d-\d{{6}}|\d\d[- ]\d\d[- ]\d\d|\d{{3}}[- ]\d{{3}}|\d{{6}}|\d{{4}}){no_count}",
            lambda m: (
                grouped(m[0])
                if re.search(r"(?i)(?<!\w)(?:утас|утс|утасны дугаар|факс|tel)[^\w\n]*$", before(m))
                and not re.match(YEAR, m[0])
                else None
            ),
        )
        # The register number of a person: "УБ99112233".
        yield (
            r"(?<!\w)([А-ЯӨҮЁ]{2})(\d{8})(?!\w)",
            lambda m: f"{m[1]} {spelled(m[2])}",
        )
        yield (
            rf"{START}\d{{4,}}(?:[ -]\d{{3,4}})*{no_count}",
            lambda m: (
                grouped(m[0])
                if CODE.search(before(m)) or (len(re.sub(r"\D", "", m[0])) > 9 and m[0][-3:] != "000")
                else None
            ),
        )

    def _line(self, written: str) -> str:
        """A telephone number of eight digits in twos, however it is written."""
        digits = re.sub(r"\D", "", written)
        if len(digits) == 11 and digits.startswith("976"):
            return f"{spelled('976')}, {spelled(digits[3:])}"
        return spelled(digits) if len(digits) == 8 else grouped(written)

    # Short forms.

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the sentence too."""
        rest = after(m)
        if said.lower() in DATA["titles"] and rest.strip():
            return said + " " * rest[:1].isalnum()
        ends = m[0].endswith(".") and re.match(r"[\"»”)]*\s*(?:$|\n|\s[«\"“]?[А-ЯӨҮЁA-Z])", rest)
        return said + ("." if ends else " " * (m[0].endswith(".") and rest[:1].isalnum()))

    def _short_forms(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w./-])({longest_first(DATA['phrases'])})(?:\.|(?![\w/]))(?!\w\.)",
            lambda m: self._stop(m, DATA["phrases"][m[1]]),
        )
        yield (
            rf"(?i)(?<![\w./-])({longest_first(DATA['stops'])})\.(?!\.)",
            # "Тамхи бол хор." is a word at the end of a sentence.
            lambda m: (
                self._stop(m, self._same_size(m[0], DATA["stops"][m[1].lower()]))
                if m[1].lower() not in DATA["words_too"]
                or re.search(r"\d(?:-?р)? ?$", before(m))
                or re.match(r" ?\d", after(m))
                else None
            ),
        )
        yield (
            rf"(?i)(?<![\w./@-])({longest_first(DATA['chat'])})(?![\w/-]|\.\w)",
            lambda m: self._same_size(m[0], DATA["chat"][m[1].lower()]),
        )
        yield rf"(?<![\w-])({longest_first(DISTRICTS)})(?:-([а-яөүё]+))?(?![\w-])", self._district
        yield r"(?<![\w-])УБ(?:-([а-яөүё]+))?(?![\w-]|\s?\d)", lambda m: self._with_ending("Улаанбаатар", m[1])
        names = "|".join(f"{name.capitalize()}|{name}" for name in DAYS)
        yield (
            rf"(?<![\w.-])({names})\.?\s?[-–—]\s?({names})\.?(?=\s?:|,? \d|\s*$| гараг)",
            lambda m: f"{with_case(DAYS[m[1].lower()], 'from')} {DAYS[m[2].lower()]}",
        )
        # "Мя, Пү, Ба гарагт", "Да/Лх/Ба 18:00".
        day_name = "|".join(name.capitalize() for name in DAYS)
        yield (
            (
                rf"(?<![\w.-])(?:{day_name})\.?(?:(?:\s?[,/]\s?| ба | болон )(?:{day_name})\.?)*"
                rf"(?= гараг|\s?:|,? \d\d?[:.]\d\d)"
            ),
            lambda m: re.sub(rf"({day_name})\.?", lambda name: DAYS[name[1].lower()].capitalize(), m[0]),
        )
        yield r"(?<!\w)[Аа]м\.? ?(?=доллар)", lambda _: "америк "
        yield r"(?<!\w)ам\. ?долл?\.?(?!\w)", lambda _: "америк доллар"
        yield r"№\s?(\d{1,4})(?= [а-яөүё])", lambda m: ordinal(m[1])
        yield r"[№#]\s?(?=\d)", lambda _: "дугаар "
        yield r"№", lambda _: "дугаар"
        yield r"(?<![\w.])хх?\.(?= ?\d)", lambda _: "хуудас"
        yield (
            rf"{LOOSE}(\d{{1,2}})(?: ?-? ?)[\"“«]?([а-дА-Е])[\"”»]?(?= ?-?анги)",
            lambda m: f"{cardinal(int(m[1]))} {m[2]}",
        )

    def _same_size(self, written: str, said: str) -> str:
        return said.capitalize() if written[0].isupper() else said

    def _with_ending(self, words: str, ending: str | None) -> str | None:
        if not ending:
            return words
        written = CASES.fullmatch(ending)
        return bent(words, written) if written and not written["nth"] else None

    def _district(self, m: re.Match[str]) -> str | None:
        """Say "Баянзүрх дүүргийн" for "БЗД" ahead of the number of a quarter."""
        name = DISTRICTS[m[1]]
        in_place = re.match(r",? ?-? ?\d+(?:-?р|-?\s?дугаар|-?\s?дүгээр)?\s?-?(?:хор|х(?!\w)|байр)", after(m))
        if in_place and not m[2]:
            return f"{name} дүүргийн"
        if not in_place and m[1] in ("ЧД", "НД") and not m[2]:
            return None
        if m[2] and re.fullmatch("[иы]й?н", m[2]):
            return f"{name} дүүргийн"
        return self._with_ending(f"{name} дүүрэг", m[2] and {"ээс": "ээс", "т": "т", "д": "т"}.get(m[2], m[2]))

    # Dates and times.

    def _dated(self, m: re.Match[str], words: str) -> Said:
        """The words of a date with the ending of its day, or with "өдөр" where nothing is written."""
        text, end = m.string, m.end()
        if joint := re.compile(r"\s?[-–]\s?(?=[^\W\d_])|\s(?=н)").match(text, end):
            written = CASES.match(text, joint.end())
            if written and (said := bent(words, written)):
                return said, written.end()
        said = with_case(words, "days")
        if re.match(r"\s?өд[өр]", after(m)):
            return said
        if (to := re.compile(r"\s?[-–—]\s?(?=\d{1,4}[./-]\d)").match(text, end)) and "оны" in words:
            return f"{said} өдрөөс ", to.end()
        return f"{said} өдөр"

    def _dates(self) -> Iterable[Step]:
        yield (
            (
                rf"(?<!\d)({YEAR})[-./](\d\d)[-./](\d\d)[T ]([012]?\d):([0-5]\d):([0-5]\d)"
                r"(?:\.\d+)?(?:Z|\+\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{with_case(date(m[1], m[2], m[3]), 'days')} өдөр, {clock(m[4], m[5])}"
                + (f" {ahead_of_noun(cardinal(int(m[6])))} секунд" if int(m[6]) else "")
                if is_date(m[2], m[3])
                else None
            ),
        )
        # "/2020.01.08/15.00 цагаас"
        yield (
            rf"(?<=[/(])({YEAR})[./-](\d\d)[./-](\d\d)/\s?([012]?\d)[.:]([0-5]\d)(?=\s?-?цаг)",
            self._date_and_time,
        )
        yield (
            r"(?<!\w)(?<!\d[.,:/-])(\d{4})\s?([./-])\s?(\d{1,2})\s?\2\s?(\d{1,2})(?!\d|[./]\d)\.?(?=\W|$|[нө])",
            lambda m: self._dated(m, date(m[1], m[3], m[4])) if is_date(m[3], m[4]) and m[1][0] in "12" else None,
        )
        # "2020.06" is a month.
        yield (
            rf"{START}({YEAR})([./])(0[1-9]|1[0-2])(?![\w/-]|[.,]\d)(?: ?-?р? сар(?=\W|$))?",
            lambda m: f"{ahead_of_noun(cardinal(int(m[1])))} оны {ordinal(m[3])} сар",
        )
        yield (
            r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日",
            lambda m: self._dated(m, date(m[1], m[2], m[3])) if is_date(m[2], m[3]) else None,
        )
        yield (
            rf"{START}(\d{{1,2}})([./-])(\d{{1,2}})\2(\d{{4}}|(?<!-)\d\d)(?!\d|[./]\d)(?=\W|$|[нө])",
            # "1.5.27." is a section.
            lambda m: (
                None
                if len(m[4]) == 2 and len(m[1] + m[3]) < 4 and m[2] != "/" and not DATED.match(after(m))
                # "24.05.16": the year comes first in Mongolia.
                else self._dated(m, date(m[1], m[3], m[4]))
                if len(m[4]) == 2 and "15" <= m[1] <= "39" and len(m[1]) == 2 and is_date(m[3], m[4])
                else self._dated(m, date(m[4], m[3], m[1]))
                if is_date(m[3], m[1])
                else self._dated(m, date(m[4], m[1], m[3]))
                if is_date(m[1], m[3])
                else None
            ),
        )
        yield (
            rf"{START}({YEAR})/({YEAR})(?![\w/-]|[.,]\d)",
            lambda m: closed(m.string, m.end(), f"{cardinal(int(m[1]))}, {cardinal(int(m[2]))}"),
        )
        # "12.25-12.31 хооронд", and "12.31: баяр" at the start of a line.
        yield (
            (
                rf"{START}(0[1-9]|1[0-2])\.(\d\d)\s?[-–—]\s?(0[1-9]|1[0-2])\.(\d\d)"
                r"(?=\s?-?(?:ны |ний )?(?:өдрийн )?хооронд)"
            ),
            lambda m: (
                f"{with_case(date('', m[1], m[2]), 'from_n')} {with_case(date('', m[3], m[4]), 'days')}"
                if is_date(m[1], m[2])
                and is_date(m[3], m[4])
                and (m[1], m[2]) < (m[3], m[4])
                and not CLOCK.search(before(m))
                else None
            ),
        )
        yield (
            rf"{START}(0[1-9]|1[0-2])\.(\d\d)(?=\s?: ?[^\W\d])",
            lambda m: (
                f"{with_case(date('', m[1], m[2]), 'days')} өдөр"
                if is_date(m[1], m[2]) and LINE_START.search(before(m))
                else None
            ),
        )
        # "5/12-нд", "3.15-ны өдөр" and "12/25": the month comes first.
        yield (
            rf"{START}(\d{{1,2}})([/.])(\d{{1,2}})(?![\w/]|[.,:]\d)",
            self._month_first,
        )
        yield (
            r"(?i)(сар(?:ын|ийн) )(\d\d?) ?\((да|мя|лха?|пү|ба|бя|ня)\) ?-?(?:ны|ний)( өдөр)?",
            lambda m: f"{m[1]}{with_case(cardinal(int(m[2])), 'days')}, {DAYS[m[3].lower()]} гарагийн өдөр",
        )
        # "2021-22 оны" and "2023/24".
        yield (
            rf"{START}({YEAR})[-/–](\d\d|{YEAR})(?=\s?-?\s?(?:он|хичээл)|[)\s.,;]|$)",
            lambda m: (
                closed(m.string, m.end(), f"{cardinal(int(m[1]))}, {cardinal(int(m[2]))}")
                if int(m[2]) % 100 == (int(m[1]) + 1) % 100 and (len(m[2]) == 4 or m[2] > "12" or "/" in m[0])
                else None
            ),
        )

    def _date_and_time(self, m: re.Match[str]) -> Said:
        if not is_date(m[2], m[3]):
            return None
        said = self._at(m, clock(m[4], m[5]))
        said, end = said if isinstance(said, tuple) else (said, m.end())
        return f"{with_case(date(m[1], m[2], m[3]), 'days')} өдөр, {said}", end

    def _month_first(self, m: re.Match[str]) -> Said:
        month, sign, day_of = m.groups()
        rest = after(m)
        if not is_date(month, day_of):
            return None
        is_written = re.match(r"\s?-?\s?(?:н[ыи]й?|нд)(?!\w)", rest) or (sign == "/" and DATED.match(rest))
        # "05.16 МАХН их чуулганаа хуралдуулж".
        is_led = month[0] == "0" and len(day_of) == 2 and sign == "."
        is_time = CLOCK.search(before(m)) or CLOCK_AFTER.match(rest) or re.match(r"\s?[-–]\s?\d", rest)
        if is_led and not is_time and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|%|хувь)", rest):
            return self._dated(m, date("", month, day_of))
        if (
            sign == "."
            and len(month) == len(day_of) == 2
            and int(day_of) > 12
            and re.match(" хүртэл(?!х)", rest)
            and not is_time
        ):
            return date("", month, day_of)
        is_no_share = sign == "/" and int(day_of) > 12 and month != "1"
        if is_written or (
            is_no_share
            and not re.match(rf" ?(?:{UNIT}|%|хувь)", rest)
            and not PAIRS.match(rest)
            and not ADDRESS.search(before(m))
        ):
            return self._dated(m, date("", month, day_of))
        return None

    def _at(self, m: re.Match[str], words: str) -> Said:
        """A time with the ending of "цагт" or of "-д" on its last word."""
        text = m.string
        if half := re.compile(r" ?([ap])\.?m\b\.?", re.IGNORECASE).match(text, m.end()):
            return f"{'өглөөний' if half[1] in 'aA' else 'үдээс хойш'} {words}", half.end()
        if hour := re.compile(r"\s?-?цаг([а-яөүё]*)", re.IGNORECASE).match(text, m.end()):
            if not hour[1]:
                return words, hour.end()
            written = CASES.fullmatch(hour[1])
            said = bent(words, written) if written and not written["nth"] else None
            return (said, hour.end()) if said else (f"{words}ын цаг{hour[1]}", hour.end())
        return closed_noun(text, m.end(), words)

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        yield (
            rf"{START}(\d{{1,3}}):(\d{{1,3}})[-–](\d{{1,3}})(?![\w:]|[.,-]\d)",
            self._verses,
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: (
                f"{clock(m[1], '0')} {ahead_of_noun(cardinal(int(m[2])))} минут "
                f"{ahead_of_noun(cardinal(int(m[3])))} секунд"
            ),
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d[.,]\d{{1,3}})(?![\w:])",
            lambda m: (
                f"{ahead_of_noun(cardinal(int(m[1])))} минут {ahead_of_noun(value(str(m[2]).lstrip('0')))} секунд"
            ),
        )
        yield (
            rf"{START}{hour}([:.]){minute}(?:{DASH}|\s?цаг(?:аас)?{DASH}|\s?цагаас\s){hour}\2{minute}(?!\d|[:/]\d|[.,]\d)",
            lambda m: (
                self._hours(m)
                if m[2] == ":" or CLOCK_AFTER.match(after(m)) or CLOCK.search(before(m)) or self._is_open(m)
                else None
            ),
        )
        yield (
            rf"{LOOSE}{hour}:{minute}(?!\d|[:/]\d|[.,]\d| 000)",
            lambda m: (
                None
                if VERSE.search(before(m))
                or (
                    not CLOCK_AFTER.match(after(m))
                    and not CLOCK.search(before(m))
                    and (SCORE.search(before(m)) or SCORE_AFTER.match(after(m)))
                )
                else self._at(m, clock(m[1], m[2]))
            ),
        )
        yield (
            rf"{LOOSE}{hour}[.]{minute}(?!\d|[:/]\d|[.,]\d)",
            lambda m: (
                self._at(m, clock(m[1], m[2]))
                if CLOCK_AFTER.match(after(m))
                or re.search(r"(?i)(?<!\w)цаг[ :]*$", before(m))
                or (CLOCK.search(before(m)) and re.match(r"-[а-яөү]| хүртэл|\s*(?:$|[,;])", after(m)))
                else None
            ),
        )

    def _verses(self, m: re.Match[str]) -> Said:
        if not VERSE.search(before(m)) or int(m[2]) >= int(m[3]):
            return None
        last, end = closed(m.string, m.end(), cardinal(int(m[3])))
        return f"{cardinal(int(m[1]))} {with_case(cardinal(int(m[2])), 'from')} {last}", end

    def _is_open(self, m: re.Match[str]) -> bool:
        """Whether "08.30-17.30" has no word about time near it, but the look of opening hours."""
        is_round = {m[3], m[5]} <= {"00", "15", "30", "45"} and len(m[1] + m[4]) == 4 and int(m[1]) < int(m[4])
        return is_round and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|%|хувь|сая|тэрбум|хэм)", after(m))

    def _hours(self, m: re.Match[str]) -> Said:
        first, last = with_case(clock(m[1], m[3]), "from"), clock(m[4], m[5])
        said, end = self._at(m, last)
        rest = m.string[end : end + 20]
        if said == last and not re.match(r"\s?-?(?:хүртэл|хооронд)", rest):
            return f"{first} {said} хүртэл", end
        if said == last and re.match(r"\s?хооронд", rest):
            said = with_case(said, "of")
        return f"{first} {said}", end

    def _scores(self) -> Iterable[Step]:
        def say(m: re.Match[str]) -> Said:
            ahead, rest = before(m), after(m)
            is_rising = m[2] != ":" and int(m[1]) < int(m[3])
            if (m[2] != ":" and CLOCK_AFTER.match(rest)) or (is_rising and re.match(" оноо", rest)):
                return None
            first, last = cardinal(int(m[1])), cardinal(int(m[3]))
            is_score = SCORE.search(ahead) or SCORE_AFTER.match(rest)
            if m[2] == ":" or VERSE.search(ahead) or is_score or int(m[1]) > int(m[3]):
                if is_rising and re.match(r" [а-яөүё]", rest) and not is_score:
                    return None
                last, end = closed(m.string, m.end(), last)
                return f"{first} {last}", end
            return None

        yield (
            (
                rf"{START}(\d{{1,3}}) ?([:–-]) ?(\d{{1,3}})(?![\w:%₮°]|[.,/]\d|[-–]\d| 000)"
                rf"(?!\s?=| ?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            say,
        )

    def _sums(self) -> Iterable[Step]:
        signs = r"(?:\s?[-−–+*×xXхХ÷/]\s?|:| : )"
        yield (
            rf"{START}{N}(?:{signs}{N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: " ".join(
                SUMS.get(part) or ("хэд" if part == "?" else value(part)) for part in re.findall(rf"{N}|[^\s\d]", m[0])
            ),
        )
        # What a sum comes from: "баланс 500 = 700-200".
        yield (
            rf"(?<=\d)\s?=\s?({N})\s?[-−–]\s?({N})(?![\w/-]|[.,:]\d)",
            lambda m: f" тэнцүү {value(m[1])} хасах {value(m[2])}" if parse(m[1])[0] > parse(m[2])[0] else None,
        )
        # "3.2м х 2.6м"
        yield (
            rf"{LOOSE}({N})\s?([мсдк]?м|[cmk]?m)\s?[xXхХ×*]\s?(?={N}\s?\2(?!\w))",
            lambda m: f"{ahead_of_noun(value(m[1]))} {UNITS[m[2]]} үржих ",
        )
        # "x4" and "2x", but not "x64" of a program.
        yield (
            r"(?<!\S)[xх×](?!64|86|32)(\d{1,3})(?![\w%/-]|[.,]\d)",
            lambda m: f"үржих {cardinal(int(m[1]))}",
        )
        yield (
            rf"{LOOSE}(\d{{1,3}}(?:[.,]\d)?)(?:[xх]| ?×)(?![\w/.-]| ?\d)",
            lambda m: f"{ahead_of_noun(value(m[1]))} дахин",
        )
        yield (
            rf"(?:(?<!\w)\+)?{START}{N}(?: ?[+÷] ?{N})+{END}",
            lambda m: " ".join(SUMS.get(part) or value(part) for part in re.findall(rf"{N}|[+÷]", m[0])),
        )
        yield (
            rf"{START}({N}) ?[xXхХ×*] ?({N})(?: ?[xXхХ×*] ?({N}))?(?!\d)",
            lambda m: self._amount(m, " үржих ".join(value(part) for part in m.groups() if part)),
        )
        yield r"(?<=[\w)₮$€%]) ?= ?(?=[\w(₮$€-])", lambda _: " тэнцүү "

    def _roman(self, m: re.Match[str]) -> Said:
        rest, ahead = after(m), before(m)
        number = arabic(m[0])
        if not number or roman(number) != m[0].replace("Х", "X"):
            return None
        is_long = len(m[0]) > 1 and not re.search(r"[A-Za-z][\w.]* $", ahead) and not re.match(" ?[A-Za-z]", rest)
        in_row = re.match(rf"(?:, ?| ба | болон ){R}+(?!\w)", rest)
        if not (is_long or in_row or ROMAN_NOUN.match(rest) or KINGS.search(ahead)):
            return None
        if rest[:1] == "." and LINE_START.search(ahead):
            return cardinal(number)
        if ending := re.compile(r"-?\s?(?:р|дугаар|дүгээр)(?!\w)").match(m.string, m.end()):
            return ordinal(number), ending.end()
        if mark := re.compile(r" ?-? ?(дахь|дэх)").match(m.string, m.end()):
            return f"{cardinal(number)} {mark[1]}", mark.end()
        return ordinal(number)

    # Amounts and plain numbers.

    def _signed(self, m: re.Match[str], sign: str | None, said: str) -> str:
        """The words with a minus only where one is meant: a dash in front of a number is mostly a dash."""
        if not sign:
            return said
        mark = sign[0]
        if mark in "-−–":
            is_minus = len(sign) == 1 and (
                mark == "−"
                or "хэм" in said
                or COLD.search(before(m))
                or before(m)[-1:] == "("
                # "-3, өдөртөө +6"
                or re.match(rf"[^.!?\n]{{0,20}}\s\+{SMALL}", after(m))
                or re.search(rf"(?<!\w)\+{SMALL}[^.!?\n]{{0,20}}$", before(m))
                or (re.search("аравны|зууны|хувь", said) and before(m).strip())
                or re.match(r"(?:-?[аэоө]{2}с -?\d+)? ?(?:хэм|хувь|градус)", after(m).lstrip())
            )
            return f"хасах {said}" if is_minus else f"{sign}{said}"
        if mark in "<>≤≥":
            words = {"<": "бага", ">": "их", "≤": "ихгүй", "≥": "багагүй"}
            return f"{with_case(said, 'from')} {words[mark]}"
        return {"+": "нэмэх ", "±": "нэмэх хасах ", "~": "ойролцоогоор ", "≈": "ойролцоогоор "}[mark] + said

    def _amounts(self) -> Iterable[Step]:
        minus = r"(?:(?<![^\s(«\"“.…])([-−–+±~≈<>≤≥]\s?))?"
        money_ahead = rf"(?:{longest_first({*'₮$€¥₽£₩₿', 'US$', 'USD', 'MNT', 'EUR'})})"
        # "4K видео".
        yield (
            rf"{LOOSE}([248])([KК])(?!\w)(?! ?(?:{MONEYS}|төг))",
            lambda m: f"{ahead_of_noun(cardinal(int(m[1])))} {m[2]}",
        )
        yield (
            rf"{minus}(?<![\w.,/:])({money_ahead}) ?({N})(?:\s?[-–]\s?({N}))?(?:\s?(сая|тэрбум|мянган?|{BIGS}))?",
            self._priced,
        )
        yield (
            (
                rf"{minus}{LOOSE}(?<![^\W\d_]-)(?:({N})(?:\s?{UNIT}|\s?%|\s?₮)?{DASH})?({N})(?:\s?({BIGS})\.?)?(\+)?"
                rf"(?:\s?(?:({MONEYS})|(%)|(?:°|º)\s?([CСFФ])?(?!\w)|(?<!-)({UNIT})(?:\.(?=\s?[а-яөүё\d,]))?))?"
                rf"(?:{PER_WHAT})?"
            ),
            self._measured,
        )

    def _priced(self, m: re.Match[str]) -> Said:
        sign, money, first, last, big = m.groups()
        said = value(last or first)
        if big:
            said = f"{ahead_of_noun(said)} {BIG[big.lower()]}"
        said = f"{ahead_of_noun(said)} {MONEY[money]}"
        if last:
            said = f"{span(first, last)} {said}"
        said, end = closed_noun(m.string, m.end(), said)
        return self._signed(m, sign, said), end

    def _measured(self, m: re.Match[str]) -> Said:
        sign, first, written, big, plus, money, percent, scale, unit, per = m.groups()
        text, end = m.string, m.end()
        has_degree = re.search("[°º]", m[0]) is not None
        if not (big or money or percent or has_degree or unit):
            return None
        if unit:
            rest = after(m)
            if (unit in ("г", "т", "м", "ш", "В") and re.match(r" ?-?анги|\.[А-ЯӨҮЁ]", rest)) or (
                unit in ("В", "V", "М", "L", "т", "ө") and ADDRESS.search(before(m))
            ):
                return None
            # "100 м 2" has lost the small figure.
            if unit in ("м", "км") and (small := re.compile(r" ([23])(?=[.,;)]|$| талбай)").match(text, end)):
                unit, end = unit + small[1], small.end()
        if first and "." not in first and len(first) < 4 and parse(first)[0] > parse(written)[0] and not big:
            return None
        name = MONEY.get(money or "") or (percent and "хувь") or (has_degree and "хэм") or UNITS.get(unit or "", "")
        if has_degree and scale in ("F", "Ф"):
            name = "Фаренгейтын хэм"
        # The length of a marathon.
        is_marathon = unit == "км" and written in ("42.195", "42,195")
        said = value("42.195", measured=True) if is_marathon else value(written, measured=bool(percent))
        if big:
            said = f"{ahead_of_noun(said)} {BIG[big.lower()]}"
            # "50к зээлүүлээч" is about money.
            if (
                not name
                and big in "кКkK"
                and re.match(r" ?\w+(?:[аэоө]{2}[чр]|[аэоө]{2}[рр][аэ]й|ч|ъя|ье|уу|үү)(?!\w)", after(m))
            ):
                return self._signed(m, sign, said), end
        if plus:
            said += " нэмэх"
        if name:
            said = f"{ahead_of_noun(said)} {name}"
            said, end = closed_noun(text, end, said)
        else:
            said, end = closed(text, end, said)
        if first:
            said = f"{span(first, written)} {said}"
        if per:
            said = f"{PER[per]} {said}"
        if m[0].endswith(".") and end == m.end() and not after(m).strip():
            end -= 1
        return self._signed(m, sign, said), end

    def _amount(self, m: re.Match[str], said: str) -> Said:
        """The words with a unit after them, if one is there."""
        if unit := re.compile(rf"\s?({UNIT})").match(m.string, m.end()):
            return closed_noun(m.string, unit.end(), f"{ahead_of_noun(said)} {UNITS[unit[1]]}")
        return closed(m.string, m.end(), said, named=True)

    def _numbers(self) -> Iterable[Step]:
        yield rf"{LOOSE}(\d{{1,3}})/(\d{{1,3}})(?![\w/]|[.,]\d)", self._slash
        yield (
            r"(?:(\d+) ?)?([½¼¾⅓⅔])",
            lambda m: self._amount(
                m,
                (f"{cardinal(int(m[1]))} " if m[1] else "") + self._share(*FRACTION_SIGNS[m[2]]),
            ),
        )
        # "2-, 3-, 4-р ангиуд": only the last one has the ending.
        yield rf"{START}(\d{{1,3}})-(?=(?:, ?| ба | болон )\d{{1,3}}-)", lambda m: cardinal(int(m[1]))
        yield (
            rf"{START}(\d{{1,3}}),(\d{{1,3}})(?!\w|[.,:]\d)",
            lambda m: f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}" if VERSE.search(before(m)) else None,
        )
        # "3-р хороо, 45 б, 12т"
        yield (
            rf"{START}(\d{{1,3}})([а-я]?)(?:-?р)? ?б(?:\.|(?!\w))(?=,? )",
            lambda m: (
                f"{ordinal(m[1])}{f' {m[2]}' if m[2] else ''} байр"
                if re.search(r"(?:хороо|хор\.|\d-?р х\.?|хороолол),? $", before(m))
                else None
            ),
        )
        yield (
            rf"{START}(\d{{1,3}}) ?т(?:\.|(?!\w))",
            lambda m: (
                f"{ahead_of_noun(cardinal(int(m[1])))} тоот"
                if re.search(r"(?:байр|\d[а-я]? ?б\.?),? $", before(m))
                else None
            ),
        )
        # "27.10 дугаар зүйлийн", "4.2 дахь заалт": "дөрвийн хоёр дахь".
        yield (
            rf"{START}(\d{{1,4}}(?:\.\d{{1,3}})+)(?={CLAUSE.pattern}|-[дт](?!\w))",
            lambda m: closed(m.string, m.end(), self._clause(m[1])),
        )
        yield (
            rf"{START}(\d{{1,3}}(?:\.\d{{1,2}})+)(?![\w%]|[.,/]\d| ?(?:{UNIT}|%|хувь|{MONEYS}|сая|тэрбум))",
            lambda m: self._in_law(m) if LAW.search(before(m)) else None,
        )
        yield (
            rf"{START}(?![1-9]\d{{0,2}}(?:\.\d{{3}})+(?<=000){END})\d{{1,4}}(?:\.\d{{1,4}}){{2,}}(?!\w|[.,]\d)",
            lambda m: self._with_stop(
                m, " цэг ".join("тэг тэг" if part == "00" else cardinal(int(part)) for part in m[0].split("."))
            ),
        )
        # "3.1 Зорилго" at the start of a line, "Windows 8.1".
        yield (
            rf"{LOOSE}(\d{{1,2}})\.(\d{{1,2}})(?![\w%]|[.,:/]\d)",
            lambda m: (
                self._with_stop(m, f"{cardinal(int(m[1]))} цэг {cardinal(int(m[2]))}")
                if (LINE_START.search(before(m)) and re.match(r"\.? ?[А-ЯӨҮЁA-Z]", after(m)))
                or (re.search(r"(?:[,;]|[.;:!?] )$", before(m)) and re.match(r"\. ?[А-ЯӨҮЁA-Z]", after(m)))
                or re.match(r"\.[А-ЯӨҮЁ][а-яөүё]", after(m))
                or (LATIN_NAME.search(before(m)) and not COUNTED.match(after(m)))
                or re.search(r"(?i)(?:хүснэгт|зураг|бүлэг|хувилбар|v)\.? $", before(m))
                else None
            ),
        )
        yield (
            rf"{START}(?![1-9]\d{{0,2}}(?:,\d{{3}})+{END})\d{{1,4}}(?:,\d{{1,4}}){{2,}}(?!\w|[.,]\d)",
            self._listed,
        )
        yield rf"{START}\d{{1,2}},\d{{1,2}}(?=-?\s?(?:р(?!\w)|дугаар|дүгээр|сар(?!\w*нэ)))", self._listed
        yield rf"(?:(?<![^\s(])([-−–]))?{START}({N}){DASH}({N})(?![-–]?\d|[/:]\d)", self._range
        yield (
            rf"{START}(\d{{1,5}}):([1-9]\d{{0,2}}(?: \d{{3}})+|\d{{1,5}})(?![\w:]|[.,]\d)",
            lambda m: f"{value(m[1])} {value(m[2].replace(' ', ''))}",
        )
        # "1сая200мянга".
        yield r"(?<=\dсая)(\d{1,3})(?=\s?мянга)", lambda m: f" {ahead_of_noun(cardinal(int(m[1])))} "
        yield (
            r"(?<=[^\W\d_])-?(\d{2,5})[xXхХ×](\d{2,5})(?!\w|[.,]\d)",
            lambda m: f" {value(m[1])} үржих {value(m[2])}",
        )
        # "COVID-19", "Өргөө-4", "A4", "SO2".
        yield (
            r"(?<=[^\W\d_])[-–]?(\d+)(?!\w|[.,:/]\d|-\d)",
            lambda m: self._named(m, value(m[1]) if len(m[1]) < 6 else spelled(m[1])),
        )
        yield (
            r"(?<=[^\W\d_])[-–]?(\d{1,3})\.(\d{1,3})(?!\w|[.,]\d)",
            lambda m: f" {cardinal(int(m[1]))} цэг {spelled(m[2])}",
        )
        yield r"(?<=[^\W\d_])-?(\d+)(?=[^\W\d_])", lambda m: f" {value(m[1]) if len(m[1]) < 5 else spelled(m[1])} "
        yield rf"(?:(?<![^\s(«\"“.…])([-−–+±~≈<>≤≥]))?{LOOSE}({N})(\+)?(?!\d)", self._plain
        yield r"\d+", lambda m: spelled(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else cardinal(int(m[0]))
        yield rf"(?<=[^\W\d_] )({longest_first(DATA['free_units'])})(?![\w²³]|-?\d)", self._free
        # "85 мкв, мкв нь 45,000₮"
        yield rf"(?<=[,;] )({longest_first(DATA['free_units'])})(?= нь(?!\w))", self._free
        yield r"(?<=[^\W\d_]{2} )[%₮]|(?<=[^\W\d_]{2})[%₮]", self._free

    def _clause(self, written: str) -> str:
        *others, last = (cardinal(int(part)) for part in written.split("."))
        return " ".join([*(with_case(part, "of") for part in others), last])

    def _in_law(self, m: re.Match[str]) -> Said:
        said, end = closed(m.string, m.end(), self._clause(m[1]))
        return self._with_stop(m, said) if end == m.end() else (said, end)

    def _with_stop(self, m: re.Match[str], said: str) -> Said:
        """A number with its full stop where the next sentence touches it: "2022.Бүх эрх"."""
        if re.match(r"\.(?=[А-ЯӨҮЁ][а-яөүё]|[а-яөүё]{3})", after(m)):
            return f"{said}. ", m.end() + 1
        return said

    def _named(self, m: re.Match[str], said: str) -> Said:
        said, end = closed(m.string, m.end(), said, named=True)
        return f" {said}", end

    def _free(self, m: re.Match[str]) -> Said:
        return closed_noun(m.string, m.end(), {"%": "хувь", "₮": "төгрөг"}.get(m[0]) or UNITS[m[0]])

    def _listed(self, m: re.Match[str]) -> Said:
        *others, last = (cardinal(int(part)) for part in m[0].split(","))
        last, end = closed(m.string, m.end(), last)
        return ", ".join([*others, last]), end

    def _range(self, m: re.Match[str]) -> Said:
        sign = m[1]
        first, last = parse(m[2])[0], parse(m[3])[0]
        if first > last and max(first, last) < 25 and CLOCK_AFTER.match(after(m)):
            # "21-06 цагийн хооронд" goes over midnight.
            return f"{sign or ''}{with_case(cardinal(first), 'from')} {ahead_of_noun(cardinal(last))}", m.end()
        # "ВВН 1-12" is a model, "2021 01-27" a date in a list.
        is_model = re.search(r"(?<!\w)[А-ЯӨҮЁA-Z]{2,} $", before(m)) or (m[2][0] == "0" and len(m[2]) == 2)
        if (
            (m[2][0] == "0" and len(m[2]) > 2)
            or first > last
            or re.match(" ?тоот", after(m))
            or (is_model and is_plain(m.string, m.end()))
        ):
            if len(m[2]) > 2 or len(m[3]) > 2:
                return None
            said, end = closed(m.string, m.end(), value(m[3]))
            return f"{sign or ''}{value(m[2])} {said}", end
        is_day = bool(IN_MONTH.search(before(m))) or bool(DAY_WRITTEN.match(after(m)) and last < 32)
        said, end = closed(m.string, m.end(), value(m[3]), is_day=is_day)
        return self._signed(m, sign, f"{span(m[2], m[3], is_day=is_day)} {said}"), end

    def _share(self, part: int, whole: int) -> str:
        return "хагас" if (part, whole) == (1, 2) else f"{with_case(cardinal(whole), 'days')} {cardinal(part)}"

    def _slash(self, m: re.Match[str]) -> Said:
        """What a slash means: "1/3" is a share, "120/80" a pressure and "45/2" a house."""
        first, last = int(m[1]), int(m[2])
        is_share = 0 < first < last <= 100 and (last <= 10 or first == 1) and m[1][0] != "0"
        if is_share and not (PRESSURE.search(before(m)) or ADDRESS.search(before(m)) or PAIRS.match(after(m))):
            return self._amount(m, self._share(first, last))
        with_unit = re.compile(rf"\s?{UNIT}").match(m.string, m.end())
        said, end = self._amount(m, cardinal(last)) if with_unit else closed(m.string, m.end(), cardinal(last))
        return f"{cardinal(first)} {said}", end

    def _plain(self, m: re.Match[str]) -> Said:
        sign, written, plus = m.groups()
        text, end, ahead = m.string, m.end(), before(m)
        said = value(written, measured=bool(re.match(r" ?(?:хувь|хувиар|сая|тэрбум|хэм)", after(m))))
        if plus:
            is_more = not sign and parse(written)[0] >= 100 and re.match(" [а-яөү]{3}", after(m))
            return self._signed(m, sign, f"{said} {'гаруй' if is_more else 'нэмэх'}")
        if len(written) == 6 and written.isdigit() and re.search(r"(?i)(?<!\w)код[^\n]{0,60}$", ahead):
            return spelled(written)
        if written == "7" and re.match(" ?хоног", after(m)):
            # A week is "долоо хоног", also when it is written with a digit.
            return self._signed(m, sign, said)
        # "4 Багцыг суулгах" is a heading.
        is_heading = LINE_START.search(ahead) and re.match(r" [А-ЯӨҮЁ][а-яөүё]", after(m))
        if is_heading and written.isdigit() and len(written) < 3:
            return self._signed(m, sign, said)
        if len(written) > 6 and written.isdigit() and written[-3:] != "000":
            return spelled(written)
        is_day = bool(IN_MONTH.search(ahead)) and written.isdigit() and 0 < int(written) < 32
        said, end = closed(text, end, said, named=bool(LATIN_NAME.search(ahead) or WE.search(ahead)), is_day=is_day)
        if end == m.end() and re.compile(r"\.(?:[А-ЯӨҮЁ][а-яөүё]|[а-яөүё]{3})").match(text, end):
            return self._signed(m, sign, f"{said}. "), end + 1
        return self._signed(m, sign, said), end
