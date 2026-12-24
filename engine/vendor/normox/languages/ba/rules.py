"""Bashkir of Bashkortostan: a number stays as it is before a noun, but takes the endings that are written after it."""

import json
import re
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.language import Language
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, PER, MONEY, BIG, WORDS = DATA["units"], DATA["per"], DATA["money"], DATA["big"], DATA["words"]
LANGUAGES, MONTHS, SHORT_MONTHS, DAYS = DATA["languages"], DATA["months"], DATA["short_months"], DATA["days"]
MEASURES = UNITS | MONEY
ORDINAL = "%spellout-ordinal"
OWN = "ғҙҡңҫүһәөӊ"


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# A number: "1 250", "1.000.000", "10,000", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d)(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}(?!\d)|[1-9]\d{0,2}, ?000(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP = r"(?:(?<!һум)\.(?=\s[а-яәөүғҡңҙҫһ(]|[,;)])|(?:(?<=сәғ)|(?<=мин)|(?<=сек))\.(?=\s\d+\s?(?:мин|сек)))?"
MEASURE = rf"(?:{longest_first(MEASURES)})(?:(?<=[^\w.])|(?![^\W_]|[²³])){STOP}"
WHOLE_UNIT = re.compile(rf"\s(?:{longest_first(set(MEASURES.values()))})(?!\w)")
BIGS = rf"(?:{longest_first(BIG)})(?![^\W_])"
# The endings that people write after digits: cases, "his" forms, "about so many", "so many each".
CASES = r"[дтҙзнл][аәэ]н?|[дтҙзн][ыеөо]ң?|[гғҡкқ][аәэ](?:с[аәэ])?"
NTH = r"(?:[ыеөо]?н)?с[ыеөо](?:һ[ыеө]|л[аә]р)?[^\W\d_]{0,5}"
OTHER = (
    r"(?:[ыеө]?һ)?[ыеө](?:н|н[аә]|нд[аә]|н[аә]н|н[ыеө]ң?)?|л[аә](?:п|ғ[аә]н|ған|гән)|л[ыеөо][^\W\d_]{0,6}"
    r"|[шс]?[аә]р|[лдтҙ][аә]р[^\W\d_]{0,5}|[аәеө]ү[^\W\d_]{0,4}"
)
HYPHEN = "[-‐‑–−]"
# Also "4- тә", "2000 - дән", "8 –се" and "60 сы". "Тә" with a space on both sides is a word of its own.
ENDING = (
    rf"(?:[-‐‑](?:{NTH}|{CASES}|{OTHER})(?!\w|-\w)|(?:\s?{HYPHEN}\s?|\s)(?:[ыеө]?н)?с[ыеө](?!\w)"
    rf"|[-‐‑]\s(?:{CASES})(?!\w)|\s?{HYPHEN}\s?(?:[дтҙн](?:[аә]н|[ыеө]ң)|[гғҡк][аә])(?!\w))"
)
GLUED = rf"(?!га|ка|на|да[^\W\d_])(?:{NTH}|{CASES})(?!\w|-\w)"
MONTH_ENDING = (
    r"(?:ь|ь?м[ыеө]|(?:[дтҙ]|[ыеө]нд)[аә](?:ғы|ге)[^\W\d_]{0,5}|[дтҙғгҡ][аә]н?|[дтҙ][ыеө]ң?|[ыеө](?:н|н[аә]|нд[аә]|н[аә]н|н[ыеө]ң)?|(?:[ғгҡ][аә]с[аә])"
    r"|ь?ҙ?[аә]?ғы|л[аә]р\w*)"
)
MONTH = (
    r"(?i:ғинуар|феврал|март|апрел|май|июн|июл|авгус(?:т(?!а))?|сентябр|октябр|ноябр|декабр)"
    rf"{MONTH_ENDING}?(?!\w)"
)
SHORT_MONTH = rf"(?:{longest_first(SHORT_MONTHS)})\.?(?!\w)"
# Before "һәм", "йәки" and commas stand numbers that share the noun after the last of them.
AND = rf"(?:{DASH}|\s?,\s?|\s(?:һәм|йәки|йә)\s)"
YEARS = r"\s?(?:(?:уҡыу|хужалыҡ|финанс|бюджет)\s)?йыл(?!лыҡ|лығ|ы?[ҡк]ы|лап|\w*лы(?!\w))\w*"
COUNTED_YEARS = re.compile(
    r"\s?йыл(?:дан)?(?:ға)?\s(?:элек|ашыу|артыҡ|буйы|тул|самаһы|тирәһе|эсендә|дауам|һуң|үт|йәшә)\w*|\s?йылдан\s(?:ашыу|артыҡ)"
)
NOUNS = rf"\s(?:{'|'.join(DATA['ordinal_nouns'])})"
NTH_NOUN = re.compile(
    rf"(?i){NOUNS}|\s(?:урын(?:ды|ға|да)?)(?=\s(?:ал|яула|биләне|биләгән|бир|сыҡ))"
    r"|\s(?:биттәрҙә|биттәрендә|урындар(?:ҙы|ға|ҙа)?)(?!\w)"
)
COUNTED_NOUN = re.compile(rf"(?i){NOUNS}\w*\s(?:элек|буйы|самаһы|дауам|бар(?!\w))")
NUMBERED = re.compile(rf"\s(?:{'|'.join(DATA['numbered_nouns'])})")
CLASS = r"(?=(?:\s?[«\"“”„]?\s?[А-ЯӘ]\s?[»\"“”]?|[а-г])\s(?:класс?|синыф))"
# People leave out the ending that such a word asks for when the unit is a sign: "100% тиклем".
TO = re.compile(
    r"\s(?:тиклем|хәтлем|саҡлы|яҡын|етә|етте|еткән|артты|артҡан|артасаҡ|үҫте|үҫкән|үҫәсәк|кәмене|кәмегән|төштө"
    r"|арзан\w*|ҡиммәт\w*|күтәрел\w*)(?!\w)"
)
FROM = re.compile(r"\s(?:ашыу|артыҡ|артығыраҡ|күберәк|кәмерәк|юғарыраҡ|түбәнерәк|һуң)(?!\w)")
# What happens on a date: "12.05.1987 тыуған".
HAPPENS = re.compile(r"\s(?:тыу|вафат|үтте|үтә|үткән|булды|була|булған|башлан|асыл)")
CLOCK = r"([01]?\d|2[0-4])[:.]([0-5]\d)"
UNTIL = re.compile(r"\s(?:тиклем|хәтлем)")
HOUR = re.compile(r"(?i)(?<!\w)сәғ(?:әт|\.)(?:\s(?:иртәнге|киске|төнгө|көндөҙгө))?[ :–-]{1,3}$")
HOURS_NEAR = re.compile(r"(?i)(?<!\w)(?:сәғ|иртән|киске|кисен|төнгө|көндөҙгө|башлан|ваҡыт)[^.!?\n]{0,25}$")
RESULT = re.compile(
    r"(?i)(?<!\w)(?:иҫәп|иҫәб|отто|ота|еңде|еңеп|еңел|уйнан|матч\w* һуң|гол|нисбәт|күләмендә|масштаб|бул[аһ])\w*"
)
VERSE = re.compile(r"(?i)(?:сүрә|ҡөрьән|инжил|матфей|иоанн|марк|лука|псал)[^.!?\n]{0,25}$")
VERSE_WORD = re.compile(r"(?i)(?<!\w)(?:матфей|иоанн|марк|лука|псалом)\w{0,3} $")
COLD = re.compile(r"(?i)(?:температура|һауа|һалҡын|һыуы|йылы|көндөҙ|төндә|градусник)[^.!?\n]{0,40}$")
GLASSES = re.compile(r"(?i)(?:күҙлек|линза|диоптри|sph|cyl)[^.!?\n]{0,30}$")
PRESSURE = re.compile(r"(?i)баҫым[^.!?\n]{0,25}$")
STREET = re.compile(r"(?i)(?:урам|ур\.|бульвар|просп|проезд|тыҡрығ|шоссе|йорт|адрес)[^.!?\n\d]{0,20}$")
VERSION = re.compile(r"(?i)(?:верси\w*|v|android|ios|windows|пункт\w*|п\.|статья\w*|[A-Z][a-z]+) ?$")
RINGING = re.compile(
    r"(?i)(?:тел\.?|телефон(?:ы|дары|дар|ым)?|факс|моб\.?|шылтыратығыҙ|whatsapp|ватсап|номер(?:ы|ым)?)[^.!?\n\d]{0,20}$"
)
CODE = re.compile(
    r"(?i)(?<!\w)(?:инн|огрн(?:ип)?|кпп|бик|снилс|окпо|р/с|к/с|индекс(?:ы)?|(?:пин-?|промо-?)?код(?:ы|ығыҙ)?|пин|pin|id|isbn|issn|счет\w*|иҫәп)"
    r"[^\w\n]{0,4}$"
)
AFTER_MONTH = re.compile(rf"(?:{MONTH}|(?:{SHORT_MONTH})),? $")
# "1958 й. июнендә" is "йылдың июнендә".
IN_YEAR = re.compile(
    r"\s(?:\d{1,2}\s)?(?:ғинуар|феврал|март|апрел|май|июн|июл|авгус|\w+бр|яҙ|йәй|көҙ|ҡыш|аҙағ|уртаһ|баш)[ыеө]?н"
)
LINKS = r"(?:ru|рф|com|net|org|info|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
ROMAN = str.maketrans("ХІҮ", "XIV")
RULER = re.compile(
    r"(?:Николай|П[её]тр|Екатерина|Александр|Павел|Иван|Людовик|Карл|Генрих|Фридрих|Елизавета|Василий|Рамзес"
    r"|Наполеон|Вильгельм|Филипп|Георг|Мөхәмәт|Мурад|Сәлим|Сөләйман) $"
)
FRACTIONS = {"½": "ярты", "¼": "дүрттән бер", "¾": "дүрттән өс", "⅓": "өстән бер", "⅔": "өстән ике"}
SUMS = {"+": "плюс", "=": "тигеҙ", "≈": "яҡынса"} | dict.fromkeys("-−–", "минус") | dict.fromkeys("×xхХ*", "тапҡыр")
SIZE = rf"\s?[xхХ×*]\s?({N})"
CAN_END = {"һ.б.", "һ.б.ш.", "ш.и.", "б.э.т.", "ур.", "обл.", "өлк.", "просп.", "бульв."}
# "В." is an initial, "К-700" a tractor, and "5 с" are seconds.
RUSSIAN_WORD = re.compile(
    rf"(?i)(?<![\w/-])(?:(?:{longest_first(word for word in DATA['russian'] if len(word) > 2)})(?!\w)"
    rf"|(?<!\d )(?:{longest_first(word for word in DATA['russian'] if len(word) < 3)})(?![\w.-]))"
)
RUSSIAN_END = re.compile(
    r"(?i)(?<!\w)\w{2,}(?:ого|его|ому|ыми|ими|ый|ая|ое|ые|ых|ами|ями|ение|ения|ению|ость|ости|ться|тся|ешь|ете|ать|ить"
    r"|ной|ских|ским|ала|ило|или|али)(?!\w)"
)
RUSSIAN_MONTH = r"(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)"
WEEKDAY = re.compile(r"(?i)(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье),? $")
RUSSIAN_NTH = {
    "й": "masculine",
    "ый": "masculine",
    "ой": "masculine",
    "я": "feminine",
    "ая": "feminine",
    "е": "neuter",
    "го": "masculine-genitive",
    "м": "masculine-prepositional",
}
GENITIVE = re.compile(r"(?i)(?<!\w)(?:в течени[еи]|более|менее|около|свыше|от|до|из|после|без|для|старше|младше) $")
RUSSIAN_SIGNS = {"%": "процентов", "₽": "рублей", "руб.": "рублей", "р.": "рублей", "№": "номер"}


# A number of degrees, and not the start of a telephone number.
SMALL = r"\d\d?(?![\w(-]| ?[\d(])"


OTHER_DATE = re.compile(r"(?<![\d.,])\d\d?\.(?:0[1-9]|1[0-2])(?![\d%])")


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def bare(ending: str | None) -> str:
    return re.sub(r"^\W+", "", ending or "")


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_soft(word: str) -> bool:
    """Whether the vowels of the endings after a word are "ә" and "е"."""
    if re.search(r"(?:процент|метр|литр|центнер|герц)$", word):
        return False
    vowels = re.findall(r"[аыоуяюәеэөүиё]", word.lower())
    return word.endswith("ь") or (bool(vowels) and vowels[-1] in "әеэөүи")


def harmonised(ending: str, word: str) -> str:
    """An ending with "а" and "ы" in the vowels that go after a word."""
    soft = is_soft(word)
    if soft:
        ending = ending.replace("а", "ә").replace("ғ", "г").replace("ҡ", "к")
        vowels = re.findall(r"[аыоуәеэөүи]", word)
        ending = ending.replace("ы", "ө" if vowels[-1] == "ө" else "е", 1).replace("ы", "е")
    return ending


def with_case(words: str, case: str) -> str:
    """Words with "да", "дан", "дың", "ды" or "ға", whose consonant goes with the sound before it."""
    # "Август" loses its last letter, and "ь" gives way.
    word = re.sub(r"(?<=авгус)т$|ь$", "", words)
    last = word[-1]
    if case.startswith("ғ"):
        case = ("ҡ" if last in "птксшҡфхцчщдбг" else "ғ") + case[1:]
    elif last in "аәыеөоуүиэёюя" and not word.endswith("ау"):
        case = ("л" if case == "да" else "н") + case[1:]
    elif last in "ҙрйуүз":
        case = "ҙ" + case[1:]
    elif last in "птксшҡфхцчщдбг":
        case = "т" + case[1:]
    return word + harmonised(case, words.rsplit(" ", 1)[-1])


def with_ending(words: str, ending: str) -> str:
    """Words with an ending as people write it after digits, in the form that these words ask for."""
    ending = ending.lower().replace("э", "ә").replace("з", "ҙ")
    vowel = words[-1] in "аәыеөоуүиэ"
    if re.fullmatch(r"[дтҙл][аә]|[дтҙ][аә]н|н[аә]н", ending):
        return with_case(words, "дан" if ending[-1] == "н" else "да")
    if re.fullmatch(r"[дтҙн][ыеөо]ң", ending):
        return with_case(words, "дың")
    if re.fullmatch(r"[дтҙ][ыеөо]", ending) or (vowel and re.fullmatch("н[ыеөо]", ending)):
        return with_case(words, "ды")
    if re.fullmatch(r"[гғҡкқ][аә](?:с[аә])?", ending):
        return with_case(words, "ғаса" if len(ending) > 2 else "ға")
    # "28-е", "92-һе", "27-нә" and "280-не" are "eight of them" and so on.
    if found := re.fullmatch(r"(?:(?:[ыеө]?һ)?[ыеө]|(?=н[аә]$)|н[ыеө]$)(н[аә]?|нд[аә]|н[аә]н|н[ыеө]ң?)?", ending):
        rest = (found[1] or "").translate(str.maketrans("әеө", "аыы"))
        return words + harmonised(("һы" if vowel else "ы") + rest, words.rsplit(" ", 1)[-1])
    return words + ending


def of_month(month: str, ending: str = "") -> str:
    """The month of a year, "октябре", with the ending that is written after the date: "октябрендә"."""
    soft = month.endswith("ь")
    said = re.sub("ь$|(?<=авгус)т$", "", month) + ("е" if soft else "ы")
    if re.fullmatch(r"[дтҙнз][аәэ]н", ending):
        said += "нан"
    elif re.fullmatch(r"[гғкҡ][аәэ]", ending):
        said += "на"
    elif re.fullmatch(r"[дтҙлз][аәэ]", ending):
        said += "нда"
    else:
        return with_ending(said, ending) if ending else said
    return said[:-3] + said[-3:].replace("а", "ә") if soft else said


class Rules(Steps):
    def _other(self, code: str) -> Language | None:
        """Another language for its number words, when its folder is there."""
        folder = self.language.folder.parent
        return Language(code, folder) if (folder / code / "cldr.json").exists() else None

    @cached_property
    def russian(self) -> Language | None:
        return self._other("ru")

    @cached_property
    def english(self) -> Language | None:
        return self._other("en")

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "ш.и. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    def fixed(self, text: str) -> list[Found]:
        self._spans = [
            (line.start() + part.start(), line.start() + part.end())
            for line in re.finditer(r"[^\n]*\d[^\n]*", text if self.russian else "")
            for part in re.finditer(r"(?:[^.!?|]|[.!?](?!\s))+[.!?]*", line[0])
            if self._is_russian(part[0], line[0])
        ]
        return super().fixed(text)

    @staticmethod
    def _is_russian(sentence: str, line: str) -> bool:
        """Whether Russian words outnumber the words with letters of Bashkir. A bare "С. 124." is as its line is."""
        own = len(re.findall(rf"(?i)\w*[{OWN}]\w*|\bйыл\w*|\b(?:буйынса|тип|ул|бер|ике)\b", sentence))
        words = len(RUSSIAN_WORD.findall(sentence))
        if own:
            return words > own and words + len(RUSSIAN_END.findall(sentence)) > 1
        return bool(words) or (not re.search(rf"(?i)[{OWN}]", line) and bool(RUSSIAN_WORD.search(line)))

    @staticmethod
    def _is_english(m: re.Match[str]) -> bool:
        """Whether plain English words, and nothing in Cyrillic, stand on both sides of a number."""
        near = before(m)[-50:] + " | " + after(m)[:50]
        return len(re.findall(r"(?<!\w)(?:the|at|on|in|of|and|to|is|was|for|with|by|from)(?!\w)", near)) > 1 and not (
            re.search("[а-яА-Я]", near)
        )

    def _in_english(self, digits: str) -> str | None:
        if len(digits) > 9 or not self.english:
            return None
        year = len(digits) == 4 and "1100" < digits < "2100"
        return self.english.say("%spellout-numbering-year" if year else "%spellout-cardinal", int(digits))

    def steps(self) -> Iterable[Step]:
        yield (
            r"\d+",
            lambda m: self._in_english(m[0]) if self._is_english(m) else None,
        )
        yield (
            rf"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*)?(?!\w)",
            lambda m: m[0],
        )
        # "2-й" is Russian in a line of any language.
        yield (
            START + r"(\d{1,3})-й(?!\w)",
            lambda m: self.russian.say("%spellout-ordinal-masculine", int(m[1])) if self.russian else self._nth(m[1]),
        )
        for what, by in self._russian_steps():
            yield what, self._where(by, russian=True)
        for part in (self._codes, self._dates, self._times, self._pairs, self._romans, self._numbers, self._words):
            for what, by in part():
                yield what, self._where(by, russian=False)

    def _where(self, by: Callable[[re.Match[str]], Said], *, russian: bool) -> Callable[[re.Match[str]], Said]:
        def said(m: re.Match[str]) -> Said:
            inside = any(start <= m.start() < end for start, end in self._spans)
            return by(m) if inside == russian else None

        return said

    def _cardinal(self, number: int) -> str:
        words = self.count(number)
        return f"бер {words}" if re.match("м(?!ең)", words) else words

    def _nth(self, number: int | str) -> str:
        words = self.count(int(number), ORDINAL)
        return f"бер {words}" if re.match("м(?!ең)", words) else words

    def _digits(self, digits: str) -> str:
        return " ".join(self.count(int(digit)) for digit in digits)

    def _groups(self, text: str, sizes: tuple[int, ...] = ()) -> str:
        """Digit by digit, with a comma between the groups as they are written, or of these sizes."""
        groups = re.findall(r"\d+", text)
        if sizes and len(groups) == 1:
            groups = [text[sum(sizes[:n]) : sum(sizes[: n + 1])] for n in range(len(sizes))]
        elif len(groups) == 1 and len(text) > 4:
            groups = re.findall(r"\d{1,3}(?=(?:\d{3})*$)", text) if len(text) % 3 else re.findall(r"\d{3}", text)
        return ", ".join(self._digits(group) for group in groups if group)

    def _say(self, number: str) -> str:
        """The words of a number as it is written."""
        if re.fullmatch(r"\d{1,3}(?:[ .]\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}|\d{1,3}, ?000", number):
            whole, _, part = re.sub(r"[ .]|,(?= ?\d{3}(?:,|$))", "", number).partition(",")
        else:
            whole, _, part = number.replace(",", ".").partition(".")
        if len(whole) > 15 or (len(whole) > 1 and whole[0] == "0"):
            said = self._digits(whole)
        else:
            said = self._cardinal(int(whole))
        if not part:
            return said
        if not int(part):
            part = "0"
        if part == "5" and whole in ("1", "2", "3"):
            return f"{said} ярым"
        if len(part) > 4 or part == "0":
            return f"{said} бөтөн {self._digits(part)}"
        of = with_case({1: "ун", 2: "йөҙ", 3: "мең", 4: "ун мең"}[len(part)], "дан")
        return f"{said} бөтөн {of} {self._cardinal(int(part))}"

    def _range(self, first: str, second: str) -> str:
        """A range as "ике-өс", which is how people write it, and with a dash when a part has many words."""
        return f"{first}-{second}" if len(first.split()) == 1 and len(second.split()) < 3 else f"{first} – {second}"

    def _full_date(self, day: str, month: str, year: str, ending: str = "", noun: str | None = None) -> str | None:
        """A date in digits alone begins with the year. The order stays when "йыл" is written at its end."""
        if not is_date(day, month):
            return None
        year = self._nth(year if len(year) == 4 else f"{20 if int(year) < 50 else 19}{year}")
        name = MONTHS[int(month) - 1]
        if noun is None:
            return f"{year} йылдың {self._nth(day)} {of_month(name, ending)}"
        return f"{self._nth(day)} {name} {year}{noun}"

    # Russian

    def _russian_steps(self) -> Iterable[Step]:
        """Russian sentences keep their words and have their numbers in Russian."""
        if not self.russian:
            return
        say = self.russian.say
        nth = "%spellout-ordinal-"

        def number(digits: str, *, count: bool = False, ahead: str = "") -> str:
            by_digit = not count and (len(digits) > 6 or (digits[0] == "0" and len(digits) > 1))
            # "более 100 человек" is "более ста человек". After "до 21" the gender counts too.
            if not by_digit and GENITIVE.search(ahead) and not re.search("(?<!1)1$", digits):
                return say("%spellout-cardinal-masculine-genitive", int(digits))
            return " ".join(
                say("%spellout-cardinal-masculine", int(part)) for part in (digits if by_digit else [digits])
            )

        months = RUSSIAN_MONTH[3:-1].split("|")
        yield (
            START + r"(\d\d?)\.(\d\d)\.(\d{4})(?:\s?г\.)?" + END,
            lambda m: (
                f"{say(f'{nth}neuter', int(m[1]))} {months[int(m[2]) - 1]} "
                f"{say(f'{nth}masculine-genitive', int(m[3]))} года"
                if is_date(m[1], m[2])
                else None
            ),
        )
        yield (
            rf"{START}(\d\d?)(?=\s{RUSSIAN_MONTH}(?!\w))",
            lambda m: say(f"{nth}neuter{self._day_case(before(m))}", int(m[1])) if int(m[1]) < 32 else None,
        )
        yield (
            r"(?<=[а-яА-Я] )(\d{4})(?:\s?г\.|(?=\sгод(?:а|у)?(?!\w)))",
            lambda m: self._russian_year(m[0], m[1], after(m), before(m)),
        )
        yield (
            rf"{START}(\d{{1,4}})-({longest_first(RUSSIAN_NTH)})(?!\w)",
            lambda m: say(nth + RUSSIAN_NTH[m[2]], int(m[1])),
        )
        yield (
            (
                r"(?<!\d)((?:1[1-9]|20)\d\d)(?=\s?[–—-]\s?(?:1[1-9]|20)\d\d(?!\d)|\s?[),;.]?\s*$|\s?[),]|[;.]\s)"
                r"|(?<=© )(\d{4})|(?<=\d{4}[–—-])(\d{4})(?!\d)"
            ),
            lambda m: say(f"{nth}masculine", int(m[0])),
        )
        yield START + r"(\d\d?)(?::|\.(?=00|30))(\d\d)" + END, lambda m: f"{number(str(int(m[1])))} {number(m[2])}"
        yield r"(?<!\w)[СCс]\.\s?(?=\d)", lambda _: "страница "
        yield (
            START + r"[1-9]\d{0,2}(?: \d{3})+(?!\d)",
            lambda m: number(m[0].replace(" ", ""), count=True, ahead=before(m)),
        )
        yield (
            r"\d+",
            lambda m: (
                self._joint(m)
                + number(m[0], ahead=before(m) if re.match(r" (?!\w+(?:ь|рт|ст|май) )[а-я]{2}|%| ?₽", after(m)) else "")
            ),
        )
        yield r"(?<=\d)[.:](?=\d)", lambda m: " точка" if m[0] == "." else ""
        yield r"(?<=\d),(?=\d)", lambda _: " запятая"
        yield r"(?<=\d)\s?(?:%|₽|руб\.|р\.(?!\w))|№\s?", lambda m: self._spaced(m[0], RUSSIAN_SIGNS[m[0].strip()])

    @staticmethod
    def _day_case(ahead: str) -> str:
        return "-genitive" if re.search(r"[^\W\d_],? $", ahead) and not WEEKDAY.search(ahead) else ""

    @staticmethod
    def _joint(m: re.Match[str]) -> str:
        return " " if re.search(r"\d[.,:]$", before(m)) else ""

    @staticmethod
    def _spaced(short: str, word: str) -> str:
        return f"{word} " if short[0] == "№" else f" {word}"

    def _russian_year(self, short: str, year: str, follows: str, ahead: str) -> str:
        case = {"года": "-genitive", "году": "-prepositional"}.get(follows.strip().split(" ")[0].strip(".,;)"), "")
        noun = ""
        if short.endswith("г."):
            place = re.search(r"(?i)(?<!\w)в $", ahead)
            case, noun = ("-prepositional", " году") if place else ("-genitive", " года")
        return self.russian.say(f"%spellout-ordinal-masculine{case}", int(year)) + noun

    # Telephones, codes

    def _codes(self) -> Iterable[Step]:
        # A long number of a contract is no amount.
        yield r"№\s?(\d{7,})(?![\w/.-])", lambda m: f"номер {self._groups(m[1])}"
        # The numbers of notes in an encyclopedia.
        yield r"(?<=[^\s\[])(?:\[\d{1,3}\])+", lambda _: ""
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "йондоҙ", "#": "рәшәткә"}.get(part) or self._digits(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            r"(?<![\w.,/-])(\+?)(\d[ -]{0,2}\(?\d{3,5}\)?[ -]{0,3}\d{1,3}(?:[ -]?\d{2,3}){1,3})(?!\w|[-/:]\d)",
            self._phone,
        )
        yield (
            r"(?<![\w.,/-])\+\d{1,3}(?:[ -]?\(?\d{2,5}\)?){2,5}(?!\w)",
            lambda m: f"плюс {self._groups(m[0])}",
        )
        yield (
            START + r"(?!(?:19|20)\d\d-[01]\d-)\(?\d{3,5}\)?[ -]\d{1,3}(?:-\d\d){1,2}" + END,
            lambda m: self._groups(m[0]),
        )
        yield START + r"\d{1,3}-\d\d-\d\d" + END, lambda m: self._groups(m[0])
        yield (
            START + r"\d[\d -]{1,30}\d" + END,
            lambda m: (
                self._groups(m[0])
                if (CODE.search(before(m)) or (len(m[0]) > 4 and RINGING.search(before(m))))
                and not re.match(rf"\s?(?:{MEASURE}|{BIGS})", after(m))
                else None
            ),
        )
        yield START + r"(?<!\d )\d{4}(?: \d{4}){3}(?! \d)" + END, lambda m: self._groups(m[0])
        yield r"(?<!\w)([248])[KК](?!\w)", lambda m: f"{self._say(m[1])} K"
        yield START + r"4[45]\d{4}(?=,\s[^\W\d_])", lambda m: self._groups(m[0])
        yield START + r"(?!\d*0{3})\d{9,}" + END, lambda m: self._groups(m[0])

    def _phone(self, m: re.Match[str]) -> str | None:
        digits = re.sub(r"\D", "", m[2])
        if len(digits) != 11 or digits[0] not in "78":
            return None
        plus = "плюс " if m[1] else ""
        return plus + (self._groups(digits, (1, 3, 3, 2, 2)) if m[2].isdigit() else self._groups(m[2]))

    # Dates

    def _dates(self) -> Iterable[Step]:
        year = r"(?:\s?(?:й\.|(?=йыл)))?"
        yield (
            START + r"(\d\d?)\.(\d\d)(?:\.(\d{4}))?" + DASH + r"(\d\d?)\.(\d\d)(?:\.(\d{4}))?" + END,
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)([./-])(\d\d?)\2(\d{{4}}|\d\d)({ENDING})?(?:\s?(й\.|г\.)|(?=(\s?йыл)))?(?![^\W_]|[:/]\d)",
            lambda m: self._full_date(
                m[1],
                m[3],
                m[4],
                bare(m[5]) or ("да" if HAPPENS.match(after(m)) else ""),
                "" if m[7] else " йыл" if m[6] else None,
            ),
        )
        yield (
            START + r"(\d{4})([./-])(\d\d)\2(\d\d)" + END,
            lambda m: self._full_date(m[4], m[3], m[1]) if m[1] < "2100" else None,
        )
        yield (
            START + r"([0-3]\d)\.(0[1-9]|1[0-2])(?:\.(?!\d))?" + rf"({ENDING})?" + END,
            lambda m: (
                with_ending(
                    f"{self._nth(m[1])} {MONTHS[int(m[2]) - 1]}", bare(m[3]) or ("ға" if UNTIL.match(after(m)) else "")
                )
                if is_date(m[1], m[2])
                and not HOURS_NEAR.search(before(m))
                and not VERSION.search(before(m))
                and not re.match(rf"\s?(?:{MEASURE}|{BIGS})", after(m))
                else None
            ),
        )
        # "1.03-тән 15.03-кә тиклем", "1.03 көнө".
        yield (
            START + rf"([1-9])\.(0[1-9]|1[0-2])(?:(?=\sкөн)|({ENDING}))" + END,
            lambda m: (
                with_ending(f"{self._nth(m[1])} {MONTHS[int(m[2]) - 1]}", bare(m[3]))
                if not HOURS_NEAR.search(before(m)) and (not m[3] or OTHER_DATE.search(before(m) + "|" + after(m)))
                else None
            ),
        )
        # "1 һәм 2 июлдә", "9-11 май": all of them are days.
        yield (
            START + rf"(?<!№)(?<!№ )(\d+(?:{AND}\d+){{1,5}})\s?{HYPHEN}\s?с[ыеө](?!\w)",
            lambda m: (
                self._list(m[1])
                if "," not in m[1] or "һәм" in m[1] or re.match(r"\s\w+[лдтҙ][аә]р", after(m))
                else None
            ),
        )
        yield (
            START + rf"\d\d?(?:{AND}\d\d?){{0,5}}(?=\s?(?:{MONTH}|{SHORT_MONTH}))",
            lambda m: self._list(m[0]) if all(0 < int(day) < 32 for day in re.findall(r"\d+", m[0])) else None,
        )
        yield (
            rf"(?<=\d )({longest_first(SHORT_MONTHS)})(?!\w)\.?",
            lambda m: self._stopped(m, MONTHS[SHORT_MONTHS[m[1]] - 1]),
        )
        # "2019/2020 уҡыу йылы".
        yield (
            START + rf"((?:19|20)\d\d)/((?:20)?\d\d)(?=\s(?:уҡыу|миҙгел)|{YEARS})",
            lambda m: f"{self._nth(m[1])} – {self._nth(m[2] if len(m[2]) == 4 else m[1][:2] + m[2])}",
        )
        yield (
            # Also "мәктәбенең1979 йылғы" and "Йомағужа-2016 йыл".
            rf"(?<!\d)(?<!\d[.,/:–-])(?:1\d|20)\d\d(?:{AND}(?:1\d|20)\d\d){{0,5}}(?={YEARS})",
            lambda m: None if COUNTED_YEARS.match(after(m)) else self._list(m[0]),
        )
        yield (
            START + rf"((?:1\d|20)\d\d(?:{DASH}(?:1\d|20)\d\d)?)\s?(?:(й\.?\s?й\.|гг\.)|й(?:\.|(?!\w))|г\.(?!\s?б))",
            lambda m: self._stopped(m, f"{self._list(m[1])} {self._year_noun(m)}"),
        )
        yield (
            START + r"([2-9]\d\d)(?=\sйыл(?:да|дың|ында(?:ғы)?)(?!\w))",
            lambda m: self._nth(m[1]) if int(m[1]) % 50 and not COUNTED_YEARS.match(after(m)) else None,
        )
        yield (
            START + r"([1-9]\d\d)\s?й\.",
            lambda m: None if STREET.search(before(m)) else self._stopped(m, f"{self._nth(m[1])} йыл"),
        )
        # "(2005)", "(1934—1935)" and "||1975|" are years.
        yield (
            (
                rf"(?:(?<=\()|(?<=\|)|(?<=, ))((?:1[5-9]|20)\d\d(?:{DASH}(?:1[5-9]|20)\d\d)?)(?=\s?[)|])"
                r"(?!\)\s(?:кеше|һум|дана))"
            ),
            lambda m: f"{self._list(m[1])} {'йылдар' if len(m[1]) > 4 else 'йыл'}",
        )
        yield START + rf"([1-9]0(?:{DASH}[1-9]0)?)(?=\sйылдар)", lambda m: self._list(m[1])
        yield (
            r"(?<=[^\W\d] )((?:1[1-9]|20)\d\d)" + year + r"(?!\s?[-‐‑]\s?\w)" + END,
            lambda m: f"{self._nth(m[1])} йыл" if AFTER_MONTH.search(before(m)) else None,
        )

    def _year_noun(self, m: re.Match[str]) -> str:
        if m[2]:
            return "йылдар"
        return "йылдың" if IN_YEAR.match(after(m)) else "йыл"

    def _stopped(self, m: re.Match[str], said: str) -> str:
        """Words for a short form, with its full stop when the sentence ends there too."""
        ends = m[0].endswith(".") and re.match(r"\s*$|\s*\n|\s+[«\"“]?[A-ZА-ЯЁӘӨҮҒҠҺ]", m.string[m.end() : m.end() + 9])
        return f"{said}." if ends else said

    def _list(self, text: str) -> str:
        """Ordinals for all the numbers of a list or a range."""
        parts = re.split(r"(\d+)", text)
        out = self._nth(parts[1])
        for joint, number in zip(parts[2::2], parts[3::2], strict=False):
            said = self._nth(number)
            out = self._range(out, said) if re.fullmatch(DASH, joint) else out + joint + said
        return out

    def _date_range(self, m: re.Match[str]) -> str | None:
        if not (is_date(m[1], m[2]) and is_date(m[4], m[5])) or HOURS_NEAR.search(before(m)):
            return None
        first, second = (MONTHS[int(month) - 1] for month in (m[2], m[5]))
        if not m[6] and re.match(r"\s(?:араһ|арал)", after(m)):
            return f"{self._nth(m[1])} {first} – {self._nth(m[4])} {second}"
        if not m[6]:
            return self._until(with_case(f"{self._nth(m[1])} {first}", "дан"), f"{self._nth(m[4])} {second}", m)
        until = "" if UNTIL.match(after(m)) else " тиклем"
        year = f"{self._nth(m[6])} йылдың "
        start = f"{self._nth(m[3])} йылдың " if m[3] else year
        end = "" if start == year else year
        return (
            f"{start}{self._nth(m[1])} {of_month(first, 'дан')} {end}{self._nth(m[4])} {of_month(second, 'ға')}{until}"
        )

    def _until(self, first: str, second: str, m: re.Match[str]) -> str:
        until = "" if UNTIL.match(after(m)) else " тиклем"
        return f"{first} {with_case(second, 'ға')}{until}"

    # Hours

    def _times(self) -> Iterable[Step]:
        yield r"(?<!\w)сәғ\.\s?(?=\d)", lambda _: "сәғәт "
        yield (
            rf"{START}([01]?\d|2[0-4])[-.](00|15|30|45)\s?[-–—]\s?([01]?\d|2[0-4])[-.](00|15|30|45)" + END,
            lambda m: (
                None
                if "00" not in m.groups() or int(m[1]) >= int(m[3]) or re.match(rf"\s?(?:{MEASURE}|{BIGS})", after(m))
                else self._until(self._hour(m, with_case(self._clock(m[1], m[2]), "дан")), self._clock(m[3], m[4]), m)
            ),
        )
        yield (
            rf"{START}([01]?\d|2[0-4])-(00|30)({ENDING})?" + END,
            lambda m: with_ending(self._clock(m[1], m[2]), bare(m[3])) if HOUR.search(before(m)) else None,
        )
        yield (
            rf"{START}(\d\d?):([0-5]\d)[.,](\d\d?)" + END,
            lambda m: f"{self._say(m[1])} минут {self._say(f'{int(m[2])},{m[3]}')} секунд",
        )
        yield (
            rf"{START}{CLOCK}{DASH}{CLOCK}" + END,
            lambda m: (
                None
                if "." in m[0] and not HOURS_NEAR.search(before(m))
                else self._until(self._hour(m, with_case(self._clock(m[1], m[2]), "дан")), self._clock(m[3], m[4]), m)
            ),
        )
        yield (
            rf"{START}([01]?\d|2[0-4]):([0-5]\d):([0-5]\d)" + END,
            lambda m: " ".join(self._digits(part) if part[0] == "0" else self._say(part) for part in m.groups()),
        )
        yield (
            rf"{START}{CLOCK}({ENDING}|{GLUED})?(?![^\W_]|[:/]\d|[.,]\d| 000)",
            self._time,
        )

    def _clock(self, hour: str, minute: str) -> str:
        said = self.count(int(hour))
        if minute == "00":
            return said
        return f"{said} {self._digits(minute) if minute[0] == '0' else self._say(minute)}"

    def _hour(self, m: re.Match[str], said: str) -> str:
        """The words with "сәғәт" when a full hour has none near it."""
        near = HOUR.search(before(m)) or re.search(r"\d[.:]\d\d(?:-\w+)? $", before(m)) or after(m).startswith(" сәғ")
        return said if near or m[2] != "00" else f"сәғәт {said}"

    def _time(self, m: re.Match[str]) -> str | None:
        if "." in m[0]:
            by_ending = re.fullmatch(r"-(?:[лҙдтн][аә]н?|[ғгҡк][аә])", m[3] or "")
            if not (
                by_ending or HOUR.search(before(m)) or HOURS_NEAR.search(before(m)) or after(m).startswith(" сәғәт")
            ) or re.match(rf"\s?(?:{MEASURE}|{BIGS})", after(m)):
                return None
        elif VERSE.search(before(m)):
            return f"{self._say(m[1])}, {self._say(str(int(m[2])))}"
        elif RESULT.search(after(m)[:30]) and not HOUR.search(before(m)):
            return f"{with_case(self._say(m[1]), 'ға')} {self._say(str(int(m[2])))}"
        ending = bare(m[3]) or ("ға" if UNTIL.match(after(m)) else "")
        return self._hour(m, with_ending(self._clock(m[1], m[2]), ending))

    # Two numbers with a sign between them

    def _pairs(self) -> Iterable[Step]:
        yield (
            rf"{START}({N})\s?[:÷/]\s?({N})\s?=\s?({N})" + r"(?!\w|[.,]\d)",
            lambda m: (
                f"{with_case(self._say(m[1]), 'ды')} {with_case(self._say(m[2]), 'ға')} бүлгәндә {self._say(m[3])}"
            ),
        )
        yield (
            rf"{START}[-−]?{N}(?:\s?[-+*×xх−–]\s?{N}){{0,6}}\s?[=≈]\s?-?{N}" + r"(?!\w|[.,]\d)",
            self._sum,
        )
        yield (
            rf"{START}({N}){SIZE}(?:{SIZE})?(?:\s?({MEASURE}))?(?![^\W_])",
            lambda m: " ".join(
                [with_case(self._say(part), "ға") for part in (m[1], m[2] if m[3] else "") if part]
                + [self._say(m[3] or m[2]), *([self._measure(m[4])] if m[4] else [])]
            ),
        )
        yield (
            rf"{START}(\d{{1,3}}):([1-9]\d{{0,2}}(?: \d{{3}})+)" + END,
            lambda m: f"{with_case(self._say(m[1]), 'ға')} {self._say(m[2])}",
        )
        yield (
            rf"{START}(\d{{1,3}}),(\d{{1,3}})" + END,
            lambda m: f"{self._say(m[1])}, {self._say(m[2])}" if VERSE_WORD.search(before(m)) else None,
        )
        yield (
            rf"{START}(\d{{1,4}}):(\d{{1,4}})(?::(\d{{1,4}}))?" + END,
            lambda m: (
                f"{self._say(m[1])}, {self._say(m[2])}"
                if VERSE.search(before(m))
                else " ".join([*(with_case(self._say(n), "ға") for n in m.groups()[:-1]), self._say(m[3])])
                if m[3]
                else f"{with_case(self._say(m[1]), 'ға')} {self._say(m[2])}"
            ),
        )
        # "-20...-25°".
        yield (
            rf"(?<![\w.,/])([-−+]?)({N})\.\.\.?([-−+]?)({N})(?:\s?({MEASURE}))?(?![^\W_])",
            lambda m: (
                f"{self._marked(m[1], m[2])} – {self._marked(m[3], m[4])}" + (f" {self._measure(m[5])}" if m[5] else "")
            ),
        )
        yield (
            START + r"(\d{1,4}) ?([ГМТG][БбB]) ?/ ?(\d{1,4}) ?([ГМТG][БбB])(?!\w)",
            lambda m: f"{self._say(m[1])} {self._measure(m[2])}, {self._say(m[3])} {self._measure(m[4])}",
        )
        yield START + r"24/7" + END, lambda _: "егерме дүрт ете"
        yield START + r"(\d{1,4})/(\d{1,4})(?![^\W_]|[.,:/]\d)", self._slash
        yield r"(\d+)?\s?([½¼¾⅓⅔])", lambda m: f"{self._say(m[1])} {self._half(m[2])}" if m[1] else FRACTIONS[m[2]]

    def _marked(self, sign: str, number: str) -> str:
        return " ".join(filter(None, (SUMS.get(sign), self._say(number))))

    @staticmethod
    def _half(sign: str) -> str:
        return "ярым" if sign == "½" else f"бөтөн {FRACTIONS[sign]}"

    def _sum(self, m: re.Match[str]) -> str:
        parts = re.findall(rf"{N}|[-+*×xх−–=≈]", m[0])
        return " ".join(SUMS.get(part) or self._say(part) for part in parts)

    def _slash(self, m: re.Match[str]) -> str:
        a, b = int(m[1]), int(m[2])
        if re.search(r"(?i)график[^\w\n]{1,3}$", before(m)):
            return f"{self._say(m[1])}-{self._say(m[2])}"
        if PRESSURE.search(before(m)):
            return f"{with_case(self._say(m[1]), 'ға')} {self._say(m[2])}"
        if a < b <= 10 and not STREET.search(before(m)) and not after(m).startswith(" ҡат"):
            return "ярты" if (a, b) == (1, 2) else f"{with_case(self._say(m[2]), 'дан')} {self._say(m[1])}"
        return f"{self._say(m[1])} дробь {self._say(m[2])}"

    # Roman numbers

    def _romans(self) -> Iterable[Step]:
        digits = r"([IVXХІҮ]{1,6})"
        yield (
            rf"(?<![\w.-]){digits}(?:({DASH}){digits})?(?:\s?-\s?({NTH}))?(?![\w-]|\.\w|\.\s?[А-ЯӘ])",
            self._roman,
        )

    def _roman(self, m: re.Match[str]) -> str | None:
        numbers = [part.translate(ROMAN) for part in (m[1], m[3]) if part]
        if any(roman(from_roman(part)) != part for part in numbers):
            return None
        single = max(map(len, numbers)) == 1
        noun = NTH_NOUN.match(after(m)) or re.match(r"\s?(?:б\.|быуат)", after(m))
        ruler = RULER.search(before(m))
        known = noun or m[4] or ruler or (m[1] in {"I", "V"} and re.match(r"\s[а-яәөүғҡңҙҫһ]{3}", after(m)))
        if (single and not known) or (not known and re.match(r"\s[A-Za-z]", after(m))):
            return None
        said = [self._nth(from_roman(part)) for part in numbers]
        return self._range(*said) if len(said) > 1 else said[0]

    # Numbers

    def _numbers(self) -> Iterable[Step]:
        yield (
            rf"№\s?(\d+)({ENDING})?(?![\w/])",
            lambda m: (
                self._nth(m[1])
                if m[2] and re.search("с[ыеө]$", m[2])
                else self._nth(m[1])
                if NUMBERED.match(after(m))
                else f"номер {with_ending(self._say(m[1]), bare(m[2]))}"
            ),
        )
        yield r"№\s?", lambda _: "номер "
        # "x4", but not "x64" of a program.
        yield (
            r"(?<!\S)[xх×](?!64|86|32)(\d{1,3})(?![\w%/-]|[.,]\d)",
            lambda m: f"{self._say(m[1])} тапҡыр",
        )
        # Both ends of a range may have their plus.
        yield r"(?<=\d)\+(?=\d)", lambda m: " плюс " if re.search(r"(?<!\w)\+\d+$", before(m)) else None
        # "9 «А» синыфы", "9А класы".
        yield rf"{START}\d\d?{CLASS}", lambda m: self._nth(m[0])
        yield rf"{START}(\d+)-(?=(?:{'|'.join(DATA['ordinal_nouns'])}))", lambda m: f"{self._nth(m[1])} "
        # "2-, 3- һәм 4-се кластар"
        yield (
            (
                rf"{START}(\d{{1,3}})-(?=(?:(?:,|,? (?:һәм|йәки|йә)) ?\d{{1,3}}-)+"
                rf"(?:с[ыеө]|{'|'.join(DATA['ordinal_nouns'])}))"
            ),
            lambda m: self._nth(m[1]),
        )
        # "213.28-се статья" has two numbers, and only the last one is an ordinal.
        yield (
            rf"{START}(\d+)\.(\d+)[-‐‑]с[ыеө](?!\w)",
            lambda m: f"{self._say(m[1])} нөктә {self._nth(m[2])}",
        )
        yield (
            (
                rf"(?<![\w.,/])(?<![\d/]:)(?<!\w-)(?P<sign>[-−–+±]?)(?P<ahead>[$€£₽]\s?)?(?P<a>{N})"
                rf"(?:\s?%?{DASH}(?P<b>{N}))?(?:\s?(?P<big>{BIGS}))?(?:\s?(?P<unit>{MEASURE}))?"
                rf"(?:\s?/\s?(?P<per>{longest_first(PER)})(?!\w))?(?P<ending>{ENDING}|{GLUED})?(?![^\W_]|[.,:/]\d)"
            ),
            self._amount,
        )
        # The rest: versions, and digits that touch letters or each other.
        yield (
            r"\d+(?:\.\d+)+(?![^\W_])",
            lambda m: " нөктә ".join(self._say(part) for part in m[0].split(".")),
        )
        yield r"(?<=[^\W\d_])-(?=\d)|(?<=\d)-(?=йыл|[а-яәөүғҡңҙҫһ]{4})", lambda _: " "
        yield r"(?<=\d)(?:[xхXХ]| ?×)(?!\w)(?!\s?\d)", lambda _: " тапҡыр"
        yield (
            r"\d+",
            lambda m: self._say(m[0]) if len(m[0]) < 7 or m[0].endswith("000") else self._groups(m[0]),
        )

    def _amount(self, m: re.Match[str]) -> Said:
        first, second, big, short, per = m["a"], m["b"], m["big"], m["unit"], m["per"]
        ending = bare(m["ending"])
        follows = after(m)
        if short in ("В", "с", "т", "р", "л", "г", "м", "ц") and re.match(r"-\w|\s?\.\s?[а-яә]\.", follows):
            return None
        if short == "һ." and re.match(r"\s?б\.", follows):
            return None
        if short == "В" and first not in ("12", "24", "36", "48", "110", "127", "220", "230", "380"):
            return f"{self._say(first)} В"
        plain = not (big or short or m["ahead"] or per)
        if plain and "." in first and re.fullmatch(r"\d+\.\d+", first) and not self._is_decimal(m):
            return None
        is_nth = plain and (
            re.fullmatch(NTH, ending) or (not ending and NTH_NOUN.match(follows) and not COUNTED_NOUN.match(follows))
        )
        if is_nth and re.fullmatch(r"\d+", first):
            said = self._nth(first)
            if second:
                said = self._range(said, self._nth(second))
            rest = re.fullmatch(r"(?:[ыеөо]?н)?с[ыеөо](.*)", ending)
            return self._sign(m, said + (rest[1] if rest else ""))
        noun = short or (m["ahead"] or "").strip()
        if noun and self._measure(noun) == "һум" and not (second or big) and re.search(r"[1-9],\d\d$", first):
            whole, tin = first.split(",")
            money = f"{self._say(whole)} һум" + (f" {self._cardinal(int(tin))} тин" if int(tin) else "")
            said = self._sign(m, f"{PER[per]} {money}" if per else with_ending(money, ending) if ending else money)
            return self._stopped(m, said) if m[0].endswith(".") else said
        said = self._say(first)
        if second:
            said = self._range(said, self._say(second))
        nouns = [BIG[big]] if big else []
        if noun:
            nouns.append(self._measure(noun))
        said = " ".join([said, *nouns])
        if ending:
            said = with_ending(said, ending)
        elif (short and short not in ("һум", "мең")) or plain:
            if TO.match(follows) and (short or re.match(r"\s(?:тиклем|хәтлем|яҡын)", follows)):
                said = with_case(said, "ға")
            elif FROM.match(follows) and (short or re.match(r"\s(?:ашыу|артыҡ)(?!\w)", follows)):
                said = with_case(said, "дан")
        said = self._sign(m, f"{PER[per]} {said}" if per else said)
        last = m[0] if m[0].endswith(".") else ""
        return self._stopped(m, said) if last else said

    @staticmethod
    def _measure(short: str) -> str:
        return MEASURES.get(short) or MEASURES[short[:-1]]

    @staticmethod
    def _is_decimal(m: re.Match[str]) -> bool:
        """Whether the point of "7.5" is a comma, and not the point of a version or a part of a book."""
        if m["a"].startswith("0.") or WHOLE_UNIT.match(after(m)):
            return True
        return not VERSION.search(before(m)) and bool(m["b"] or m["ending"] or GLASSES.search(before(m)))

    def _sign(self, m: re.Match[str], said: str) -> str:
        """The words with the sign before them: a dash with no space after it is seldom a minus."""
        sign = m["sign"]
        if not sign:
            return said
        if sign in "+±":
            return f"{'плюс' if sign == '+' else 'плюс-минус'} {said}"
        cold = (m["unit"] and self._measure(m["unit"]) == "градус") or re.match(r"\s?градус", after(m))
        near = COLD.search(before(m)) or GLASSES.search(before(m))
        starts = not before(m).strip() and re.match(r"\s*$", after(m))
        # "-3, көндөҙ +6"
        pair = re.match(rf"[^.!?\n]{{0,20}}\s\+{SMALL}", after(m)) or re.search(
            rf"(?<!\w)\+{SMALL}[^.!?\n]{{0,20}}$", before(m)
        )
        return f"минус {said}" if cold or near or starts or pair else f"{sign} {said}"

    # Words and signs

    def _words(self) -> Iterable[Step]:
        yield r"(?i)(?<![\w.-])тел\b\.?(?=:?\s?[\d+(])", lambda _: "телефон"
        yield (
            r"(?<!\w)[һh]\.\s?б(?:\.|(?!\w))(?!\s?ш)",
            lambda m: (
                "һәм башҡа"
                if re.match(r"\s\w+[лдтҙ][аә]р(?:\w{0,5})(?!\w)", after(m))
                else self._stopped(m, "һәм башҡалар")
            ),
        )
        yield (
            rf"(?<![\w.-])({longest_first(WORDS)})(?!\w)",
            lambda m: self._stopped(m, WORDS[m[1]]) if m[1] in CAN_END else WORDS[m[1]],
        )
        yield (
            rf"(?<![\w.-])({longest_first(LANGUAGES)})(?=\s[^\W\d_])",
            lambda m: LANGUAGES[m[1]] if re.search(r"[(,;–-]\s?$", before(m)) else None,
        )
        yield r"(?<![\w.-])көнб\.(?=\sмай)", lambda _: "көнбағыш"
        yield (
            r"(?<![\w.-])(кв|й)\.\s?(?=\d)",
            lambda m: "фатир " if m[1] == "кв" else "йорт ",
        )
        yield (
            r"(?<=\d )й\.|(?<=\d[А-Яа-я] )й\.",
            lambda m: (
                self._stopped(m, "йорт") if re.search(r"(?:ур\.|урам|бульвар|просп)[^\n]{1,12}$", before(m)) else None
            ),
        )
        yield r"(?<=\d)\+(?!\w)", lambda _: " плюс"
        yield r"(?<![\w.])[Рр]есп\.", lambda m: "республикаһы" if re.search(r"[а-яә] $", before(m)) else "республика"
        yield r"(?<=[-‐‑–]с[ыеө] )(?:йй|й\.\s?й)\.", lambda m: self._stopped(m, "йылдар")
        yield r"(?:(?<=[йб]\. )|(?<=быуат ))аҙ\.", lambda m: self._stopped(m, "аҙағы")
        yield r"(?<=[-‐‑–]с[ыеө] )т\.(?=\s|,|$)", lambda _: "том"
        # "Өфө: Китап, 1998. – 240 б." and "– Б. 45".
        yield r"(?<=[–—-] )Б\.\s?(?=\d)", lambda _: "бит "
        yield r"(?:(?<=[–—-] \d\d )|(?<=[–—-] \d\d\d ))б\.", lambda m: self._stopped(m, "бит")
        yield r"(?<=\d )(аш|сәй)\sҡ\.", lambda m: f"{m[1]} ҡалағы"
        yield r"(?<=\d )([асш])\.\s?ҡ\.", lambda m: "аш ҡалағы" if m[1] == "а" else "сәй ҡалағы"
        yield r"(?<=\d )ст\.(?=\s[а-яәөүғҡңҙҫһ])", lambda _: "стакан"
        yield r"(?<=[-‐‑–]с[ыеө] )й\.", lambda m: self._stopped(m, "йорт")
        yield (
            r"(?<=[IVXХІ] )б(?:\.?\s?б)?\.",
            lambda m: self._stopped(
                m,
                "быуаттар"
                if m[0].count("б") > 1
                else "быуаттың"
                if re.match(r"\s\d0-с[ыеө]\sй", after(m))
                else "быуат",
            ),
        )
        yield (
            r"(?<=[-‐‑–]с[ыеө] )(ст|п|гр)\.",
            lambda m: self._stopped(m, {"ст": "статья", "п": "пункт", "гр": "төркөм"}[m[1]]),
        )
        yield r"(?<![\w.])п\.\s?(?=\d)", lambda _: "пункт "
        # "Темәс а.", "Өфө ҡ.", and no initials.
        yield (
            r"(?<=[а-яәөүғҡңҙҫһ]{2} )(а|ҡ)\.",
            lambda m: (
                self._stopped(m, {"а": "ауылы", "ҡ": "ҡалаһы"}[m[1]])
                if re.search(r"(?<!\w)[А-ЯӘӨҮҒҠҺ][\w-]+ $", before(m))
                else None
            ),
        )
        days = longest_first(DAYS)
        yield (
            rf"(?<![\w.-])({days})\.?{DASH}({days})(?!\w)\.?",
            lambda m: self._stopped(m, f"{DAYS[m[1]]}-{DAYS[m[2]]}"),
        )
        # Short days with no stop, in a row ahead of an hour.
        yield (
            rf"(?<![\w.-])({days})(?=(?:,\s?(?:{days}))*(?:,|\sсәғәт)?\s\d\d?[:.]\d\d)",
            lambda m: DAYS[m[1]],
        )
        yield rf"(?<![\w.-])({days})\.(?=\s|,|$)", lambda m: self._stopped(m, DAYS[m[1]])
        yield (
            rf"(?<![\w/])({longest_first(unit for unit in UNITS if len(unit) > 1)})/({longest_first(PER)})(?!\w)",
            lambda m: f"{PER[m[2]]} {UNITS[m[1]]}",
        )
        yield (
            rf"(?<!\w)({longest_first(MONEY.keys() - {'р', 'р.', 'һ.'})})/({longest_first(PER)})(?!\w)",
            lambda m: f"{PER[m[2]]} {MONEY[m[1]]}",
        )
        yield (
            r"(?<![\w.])(кв\.\s?м|куб\.\s?м|м²|м³|км²|км|кг|см|мм|мл|млн|млрд|тыс)(?!\w)(\.(?=\s[а-яәө]))?",
            lambda m: UNITS.get(m[1]) or BIG.get(m[1]),
        )
        yield r"hум(?=\w{0,4}(?!\w))", lambda _: "һум"
        yield r"\s?%-?([^\W\d_]{1,5})?(?!\w)", lambda m: f" {with_ending('процент', m[1] or '')}"
        yield r"(?<=\s)[=≈~±+](?=\s)", lambda m: {"~": "яҡынса", "±": "плюс-минус"}.get(m[0]) or SUMS[m[0]]
        yield r"[~≈](?=\d)", lambda _: "яҡынса "
        yield r"[₽$€£₴₸]", lambda m: MONEY[m[0]]
