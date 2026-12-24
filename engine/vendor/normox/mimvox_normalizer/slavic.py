"""What Ukrainian, Russian, Polish and Czech write alike, brought to words that the common code reads.

Days such as "27.12" where decimals have a comma, lists of weekdays ("Пн - басейн, ср - англійська"), "x4", "50% rabat",
"до 15." and the long numbers of contracts. The words of each language are in its rules.py.
"""

import re
from functools import partial
from typing import TYPE_CHECKING

from .everyday import FORM
from .rules import LETTER, SPACE, ahead, either
from .written import from_roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from types import ModuleType

    from .language import Language

# A letter that is not a capital one in any of the four languages.
SMALL = r"[^\W\d_A-ZА-ЯЁІЇЄҐÁČĎÉĚÍŇÓŘŠŤÚŮÝŽŁŚŹŻ]"
DAY, MONTH = r"(0?[1-9]|[12]\d|3[01])", r"(0[1-9]|1[0-2])"
METERS = r"stan\w*|licznik\w*|odczyt\w*|stav\w*|elektroměr\w*|стан\w*|лічильник\w*|показ\w*|сч[её]тчик\w*"
CLOCK = r"\d{1,2}[:.][0-5]\d(?!\d)"
# From this day on "27.12 або 28.12" are no versions: "Python 3.10 або 3.12".
NO_VERSION = 13
LAST_DAY = 31
TIMES_BEFORE = re.compile(
    rf"(\w+|[%.)])( [xх×]|(?<=%) [xх×] |(?<=ks|Kč|шт|zł) [xх×] )(1\d|2[0-4]|[1-9])(?!\d)"
    rf"(?=\s*$|[;)!?]|,(?!\d)|\.(?:\s|$)|{SPACE}{SMALL}{{4}})"
)
# "bmw x5": a car or a telephone, not five of them.
NAMED_X = {"bmw", "бмв", "mi", "xiaomi", "redmi", "poco", "honor", "galaxy", "nokia", "iphone", "vivo", "jaguar"}
TIMES_AFTER = re.compile(r"(?<![\w.,/-])(\d{1,3},\d{1,2}) ?[xXхХ×](?![\w,.]*\w| ?\d)")
GLUED_SIZE = re.compile(rf"(?<={LETTER}{{3}})[-–](?=\d{{1,4}} ?[xхXХ×] ?\d)")
# The number of a verse and of a chapter at the start of a line: "1 5 Nikt się nie ostoi".
VERSE = re.compile(rf"(?m)^([1-9]\d?) ([1-9]\d?) (?=[^\W\d_a-z]{LETTER}+ {LETTER}+)")
# "61 1090 1014 0000 0712 1981 2874"
ACCOUNT = re.compile(r"(?<![\w.,/-])\d{2}(?: \d{4}){6}(?![\w/-]| ?\d)")


BARE_HOUR = re.compile(
    rf"(?<={LETTER}{{5}} )(?<!перед )(?<!після )(?<!близько )(?<!około )(?<!przed )(1?[1-9]|10|2[0-3]):(00|"
    rf"[1-5]\d)(?=\s*$|[,;])"
)
TILL_MIDNIGHT = re.compile(r"(?<![\w:.])(\d{1,2}:[0-5]\d) ?[-–—] ?00:00(?![\d:])")


class Days:
    """Days and months written with a full stop between them, after words that ask for a day."""

    def __init__(self, language: Language, before: str, names: str, follow: str, joins: str, amounts: str) -> None:
        """`before` are prepositions, `names` other words before a day, `follow` the words that go on after it.

        `joins` stand between two days, and after `amounts` a number is no day: "виріс на 5.12".
        """
        self.language, self.amounts = language, re.compile(rf"(?i)(?<!\w)(?:{amounts})[^.!?\n]{{0,40}}$")
        # In Czech the full stop after a month belongs to the day.
        stop = r"\.$" if language.date.startswith("d.") else r"\.(?:\s|$)"
        ends = (
            rf"(?:\.(?={SPACE}{SMALL})|(?=\s*$|[;:!?)]|,(?!\d)|{stop}"
            rf"|{SPACE}?[-–—]{SPACE}(?!\d)|{SPACE}(?:{follow})(?!\w)))"
        )
        self.after = re.compile(rf"(?<!\w)(?<!\d\.\d\d )((?i:(?:{before})|(?:{names}),?) ){DAY}\.{MONTH}{ends}")
        self.names = re.compile(rf"(?i:{names}|{METERS}),? $")
        # The reading of a meter: "Стан лічильника 30.11"
        self.label = re.compile(rf"(?<![\w.])((?i:{METERS}) ){DAY}\.{MONTH}(?=:(?:\s|$))")
        self.pair = re.compile(
            rf"(?<![\w.,/:-]){DAY}\.{MONTH}((?: (?:{joins})|,) ){DAY}\.{MONTH}(?![\w%°]|[.,:]\d|{SPACE}?[%°$€₴₽])"
        )

    def read(self, text: str) -> str:
        if "." not in text:
            return text
        text = self.pair.sub(self._pair, text)
        text = self.after.sub(self._day, text)
        return self.label.sub(self._day, text)

    def _day(self, found: re.Match[str]) -> str:
        if self.amounts.search(ahead(found.string, found.start(2))):
            return found[0]
        if self.names.match(found[1]):
            # "Концерт 16.09" is on that day, whatever its case: "шістнадцятого вересня".
            day = self.language.ordinal(int(found[2]), "masculine", "genitive")
            return f"{found[1]}{day} {self.language.months[int(found[3]) - 1]}"
        return f"{found[1]}{self._said(found[2], found[3])}"

    def _pair(self, found: re.Match[str]) -> str:
        if max(int(found[1]), int(found[4])) < NO_VERSION or self.amounts.search(ahead(found.string, found.start())):
            return found[0]
        return f"{self._said(found[1], found[2])}{found[3]}{self._said(found[4], found[5])}"

    def _said(self, day: str, month: str) -> str:
        stop = "." if self.language.date.startswith("d.") else ""
        return f"{int(day)}{stop} {self.language.months[int(month) - 1]}"


class Weekdays:
    """Short names of days that begin the parts of a list; one alone may be another word: "ср." and Czech "ne"."""

    def __init__(
        self, language: Language, weak: Iterable[str] = (), goes_on: str = "", *, by_hour: bool = False
    ) -> None:
        """`weak` are the shorts that are words too, `goes_on` what follows one of them only as a day.

        `by_hour`: the clock is said with ordinals, which stand in the nominative in such a list.
        """
        week = language.everyday["week"]
        self.language, self.goes_on, self.by_hour = language, re.compile(goes_on), by_hour
        self.weak = frozenset(weak)
        self.asks_more = {*self.weak, "ср"}
        self.names = {
            short: name
            for shorts, name in zip(week["short"], week["names"], strict=True)
            for short in shorts.split("|")
        }
        token = rf"(?i:{either([*self.names])})"
        joined = rf"(?:[-–—]|{week.get('to', '(?!)')})"
        self.day = re.compile(
            rf"(?:(?m:^)|(?<=[,;/|•(])|(?<=[,;|•.!?]{SPACE})|(?<=[-–•*]{SPACE}))(?P<day>{token})(?![\w'’])(?P<stop>\.?)"
            rf"(?={SPACE}?(?P<next>{CLOCK}|[-–—:]{SPACE})|[\s,;/|:)]|$)(?!{SPACE}?{joined}{SPACE}?{token}(?!\w))"
        )
        self.span = re.compile(rf"(?<!\w){token}\.?{SPACE}?{joined}{SPACE}?{token}(?!\w)")
        self.asked = [
            (
                re.compile(
                    rf"(?<!\w)((?:{week[words]}) )"
                    rf"(?P<day>{token})(?![\w'’-]|\?\w)(?:\.(?=[,;)]|{SPACE}(?:\d|{SMALL})))?"
                    rf"(?: (?P<and>{week['and']}) (?P<other>{token})(?![\w'’-]))?"
                ),
                week[names],
            )
            for words, names in (("in", "in_names"), ("of", "of_names"))
        ]
        # Two days of one job: "вт. і чт." has no hour of its own.
        self.pair = re.compile(
            rf"(?<!\w)(?P<day>{token})\.? (?P<and>{week['and']}) (?P<other>{token})(?![\w'’-])"
            rf"(?:\.(?=[,;)]|{SPACE}(?:\d|{SMALL})))?"
        )
        self.order = {short: n for n, shorts in enumerate(week["short"]) for short in shorts.split("|")}
        self.from_to = re.compile(rf"(?<!\w)((?i:з|із|с|со|od) )({token}) ((?:по|до|do) )({token})(?![\w'’-])")
        self.hour = re.compile(rf"(?m)^(?P<day>{token})(?={SPACE}{CLOCK})")
        self.first = re.compile(rf"(?m)^(?P<day>{token})\.(?!{SPACE}?{joined})(?={SPACE}[^\n]*?(?<!\d){CLOCK})")

    def read(self, text: str) -> str:
        text = self.from_to.sub(self._from_to, text)
        for asked, names in self.asked:
            text = asked.sub(lambda m, names=names: self._asked(m, names), text)
        text = self.pair.sub(self._two, text)
        return "\n".join(map(self._line, text.split("\n")))

    def _from_to(self, found: re.Match[str]) -> str:
        week = self.language.everyday["week"]
        first, last = (self.order[found[n].lower()] for n in (2, 4))
        names = week["in_names" if found[3] == "по " else "of_names"]
        return f"{found[1]}{week['of_names'][first]} {found[3]}{names[last]}"

    def _two(self, found: re.Match[str]) -> str:
        day, other = found["day"], found["other"]
        if self.weak & {day.lower(), other.lower()} or self.order[day.lower()] >= self.order[other.lower()]:
            return found[0]
        return f"{self._name(day)} {found['and']} {self._name(other)}"

    def _asked(self, found: re.Match[str], names: list[str]) -> str:
        """The day in "v so v 9": a weak one only with an hour, a part of the day or a stop after it."""
        day, rest = found["day"].lower(), found.string[found.end("day") :]
        # "z SB w Sosnowcu" is a name, and "мощность в Вт" are watts.
        if (
            found["day"].isupper()
            or (found["day"] == "Вт" and not re.match(r" \w+ \d", rest))
            or (day in self.asks_more and not self.goes_on.match(rest))
        ):
            return found[0]
        said = f"{found[1]}{names[self.order[day]]}"
        return f"{said} {found['and']} {names[self.order[found['other'].lower()]]}" if found["other"] else said

    def _sure(self, found: re.Match[str]) -> bool:
        return found["day"].lower() not in self.weak or bool(found["next"])

    def _line(self, line: str) -> str:
        spans = [m.span() for m in self.span.finditer(line)]
        days = [m for m in self.day.finditer(line) if not any(a <= m.start() < b for a, b in spans)]
        sure = {m["day"].lower() for m in days if self._sure(m)}
        if len(sure) + bool(spans) > 1 or len({m["day"].lower() for m in days}) > 2:
            # "Ne" without a time or a dash is a day only where it has a capital: "So a Ne", not "ne".
            days = [m for m in days if self._sure(m) or m["day"][0].isupper()]
            for m in reversed(days):
                line = line[: m.start()] + self._name(m["day"]) + line[m.end() :]
            return self._hours(line)
        line = self.hour.sub(lambda m: m[0] if m["day"].lower() in self.weak else self._name(m["day"]), line)
        named = self.first.sub(lambda m: self._name(m["day"]), line)
        return self._hours(named) if named != line else line

    def _hours(self, line: str) -> str:
        """The bare hour in "Вт. басейн 18:00"."""
        return BARE_HOUR.sub(self._hour, line) if self.by_hour else line

    def _hour(self, found: re.Match[str]) -> str:
        minutes = f" {self.language.unbent(int(found[2]))}" if int(found[2]) else ""
        return self.language.ordinal(int(found[1]), "feminine", "") + minutes

    def _name(self, short: str) -> str:
        name = self.names[short.lower()]
        return f"{name[0].upper()}{name[1:]}" if short[0].isupper() else name


def times(language: Language, text: str, before: str, after: str) -> str:
    """Say "x4" as `before` and four, and "5,75x" as the number and `after`."""
    text = GLUED_SIZE.sub(" - ", text)
    text = TIMES_BEFORE.sub(
        lambda m: (
            m[0] if m[1].lower() in NAMED_X or m[1][:1].isdigit() else f"{m[1]} {before} {language.unbent(int(m[3]))}"
        ),
        text,
    )
    return TIMES_AFTER.sub(rf"\1 {after}", text)


def digits(language: Language, number: str) -> str:
    return " ".join(language.unbent(int(digit)) for digit in re.findall(r"\d", number))


def numbers(language: Language, text: str, named: str) -> str:
    """The long number of a contract or an account digit by digit, and a chapter with its verse as two counts."""
    text = ACCOUNT.sub(lambda m: ", ".join(digits(language, group) for group in m[0].split()), text)
    # "UA213223130000026007233566001"
    text = re.sub(r"(?<!\w)([A-Z]{2})(\d{2}(?: ?\d){10,28})(?!\w)", lambda m: f"{m[1]} {digits(language, m[2])}", text)
    named = rf"(?<!\w)((?:{named})(?::|\.)? ?)(\d{{7,}})(?=\s*$|[,;)]|[.:](?:\s|$)|{SPACE}{LETTER}{{1,3}}{SPACE})"
    text = re.sub(named, lambda m: f"{m[1].rstrip()} {digits(language, m[2])}", text)
    return VERSE.sub(
        lambda m: f"{language.capital(language.unbent(int(m[1])))} {language.unbent(int(m[2]))} ",
        text,
    )


def deadlines(text: str, asks: str, ordinal: Callable[[int], str]) -> str:
    """The day in "Сплатити до 15.", which nothing but the verb before it tells from a count."""
    day = (
        rf"(?i)(?<!\w)((?:{asks})[^\d.!?\n]{{0,40}}(?<!\w)(?:до|do) )([1-9]|[12]\d|3[01])"
        rf"(?:\.(?=[,;)])|"
        rf"(?=\.?(?:[,;!?)]|\s*$)|\.{SPACE}[^\W\d_a-z]))"
    )
    return re.sub(day, lambda m: m[1] + ordinal(int(m[2])), text)


def midnight(text: str, start: str, till: str) -> str:
    """Say "12:00-00:00" as from noon `till` midnight."""
    return TILL_MIDNIGHT.sub(rf"{start} \1 {till}", text)


def between(text: str, word: str, calls: str, say: Callable[[int], str]) -> str:
    """The two hours in "подзвони між 7 та 8", which only the verb tells from two counts."""
    hours = (
        rf"((?i:{calls})[^\d.!?\n]{{0,40}}(?<!\w){word} )([1-9]|1\d|2[0-4])"
        r" (та|і|и|a) ([1-9]|1\d|"
        rf"2[0-4])(?=\s*$|[.,!?;)](?!\d))"
    )
    return re.sub(hours, lambda m: f"{m[1]}{say(int(m[2]))} {m[3]} {say(int(m[4]))}", text)


def per_cents(text: str, nouns: Iterable[tuple[str, str]], stem: Callable[[int], str]) -> str:
    """Say "z 50% rabatem" as one adjective; "50% rabatu" is a part of it and stays."""
    for noun, ending in nouns:
        found = re.compile(rf"(?<![\w.,/–-])(?<!\d )(\d{{1,3}}) ?%\*? (?=(?:{noun})(?!\w))")
        text = found.sub(lambda m, ending=ending: f"{said}{ending} " if (said := stem(int(m[1]))) else m[0], text)
    return text


def taken(
    text: str, start: int, end: int, options: list[tuple[str, float]], verbs: re.Pattern[str], people: re.Pattern[str]
) -> list[tuple[str, float]]:
    """Say "Скинь 1500 грн" with "одну тисячу": one of the feminine words after a verb that takes it."""
    if not options or not options[0][0].startswith("одна "):
        return options
    if not verbs.search(ahead(text, start)) or people.match(text, end):
        return options
    said = re.sub(r"^одна (\w+?)(?:ая|а)(?!\w)", lambda m: f"одну {m[1]}{'ую' if 'ая' in m[0] else 'у'}", options[0][0])
    best = next((option for option in options if option[0] == said), None)
    return [best, *(option for option in options if option is not best)] if best else options


def short_months(language: Language, text: str, shorts: dict[str, int]) -> str:
    """Say "12 січ. о 15:00" with the whole month: its full stop ends no sentence."""
    stop = "." if language.date.startswith("d.") else ""
    # Without a full stop "5 лип" may be lime trees; "19 січ 2022" has its own way, which adds the word for the year.
    ends = rf"(?:\.(?=[,;)]| (?:\d|{SMALL}))|(?= (?:19|20)\d\d ?[рrг]\.))"
    day = rf"(?<![\w.,/:-]){DAY}{re.escape(stop)} ({either(shorts)})(?!\w){ends}"
    return re.sub(day, lambda m: f"{m[1]}{stop} {language.months[shorts[m[2]] - 1]}", text)


def below_zero(language: Language, text: str, start: str) -> str:
    """The genitive in "від -4 до -6 градусів": one minus alone does not tell the common code the case."""
    genitive = next((n for n, about in language.tables.items() if not about[0] and about[2] == "genitive"), "")
    minus = language.minus
    part = r"[-–−](\d{1,3})(?=%s)"

    def said(number: str) -> str:
        return f"{minus} {language.say(genitive, int(number))}"

    first = re.compile(rf"(?<!\w)((?i:{start}) ){part % ' (?:до|do) [-–−]?[0-9]'}")
    last = re.compile(
        rf"(?<!\w)((?i:{start}) {minus} [^\W\d_]+(?: [^\W\d_]+)? (?:до|do) ){part % '[,;.!?](?![0-9])|$| [^0-9°%]'}"
    )
    if not genitive or not first.search(text):
        return text
    text = first.sub(lambda m: m[1] + said(m[2]), text)
    return last.sub(lambda m: m[1] + said(m[2]), text)


def prices(language: Language, text: str, money: str, many: str) -> str:
    """Say "2 тис. грн/міс." as money for a month, and drop the full stop of the unit inside a sentence."""
    per = language.per_money
    units = either(per)
    text = re.sub(rf"((?:{money})/(?:{units}))\.(?=[,;)]| {SMALL})", r"\1", text)
    return re.sub(
        rf"((?:тис|тыс|млн|tys|mln|tis|mil)\.?) (?:{money})/({units})(?!\w)",
        lambda m: f"{m[1]} {many} {per[m[2]]}",
        text,
    )


def priced(
    text: str, start: int, options: list[tuple[str, float]], nouns: re.Pattern[str], plain: str
) -> list[tuple[str, float]]:
    """The price right after what it is for: "доставка 1800 ₽" has the number as it is counted, `plain`."""
    if not nouns.search(ahead(text, start)):
        return options
    best = next((option for option in options if option[0].startswith(plain)), None)
    return [best, *(option for option in options if option is not best)] if best else options


def count(language: Language, number: int, gender: str, case: str) -> str:
    """A number as it is counted in one gender and case: "dwiema"."""
    tables = (name for name, about in language.tables.items() if about == (False, gender, case, False))
    return next((said for table in tables if (said := language.say(table, number))), "")


def _fill(language: Language, found: re.Match[str], by: str) -> str:
    """`by` with its places filled in: "{1}", "{1:count feminine }" and "{2:ordinal neuter genitive}"."""
    missing = False

    def say(place: re.Match[str]) -> str:
        nonlocal missing
        written = found[int(place[1])] or ""
        if not place[2] or not written:
            return written
        number = int(written) if written.isdigit() else from_roman(written)
        way = language.ordinal if place[2] == "ordinal" else partial(count, language)
        said = way(number, place[3] or "masculine", place[4] or "")
        missing = missing or not said
        return said

    out = FORM.sub(say, by)
    return found[0] if missing else begun(found, out)


def begun(found: re.Match[str], said: str) -> str:
    """Words that begin a sentence, or stand for a word with a capital, begin with a capital."""
    first = found[0][:1]
    if first.isdigit() or re.match(r"[IVX]+(?!\w)", found[0]):
        capital = re.search(r"(?:^|\n|[.!?]\s)\s*$", ahead(found.string, found.start()))
    else:
        capital = first.isupper()
    return f"{said[:1].upper()}{said[1:]}" if capital else said


def spoken(
    language: Language, table: Iterable[tuple[str, str | Callable[[re.Match[str]], str]]]
) -> Callable[[str], str]:
    """A function that writes everything in the table in words, from the first line to the last."""
    lines = [(re.compile(what), partial(_fill, language, by=by) if isinstance(by, str) else by) for what, by in table]

    def write(text: str) -> str:
        for what, by in lines:
            text = what.sub(by, text)
        return text

    return write


class Counted:
    """Short nouns after a number, both in the case that the word before them asks for: "po 2 kr.", "pro 4 os."."""

    CASES = ("", "genitive", "dative", "accusative", "instrumental", "locative")

    def __init__(
        self,
        language: Language,
        nouns: Iterable[tuple[str, str, str]],
        cases: dict[str, str],
        halves: dict[str, str],
        ranged: str,
    ) -> None:
        """`nouns` have their shorts, their gender and six forms for one, then six for many.

        `cases` are the words that ask for a case, `halves` what 1,5 is called in each gender, and `ranged` is the case
        of a noun after a range, where the number does not tell it.
        """
        self.language, self.cases, self.halves, self.ranged = language, cases, halves, ranged
        self.nouns = {
            short: (gender, forms.split("|")) for shorts, gender, forms in nouns for short in shorts.split("|")
        }
        self.half = {"1/2": halves["half"], "½": halves["half"]}
        self.found = re.compile(
            rf"(?<![\w.,/:-])(?:(?P<word>{LETTER}+\.?){SPACE})?(?P<minus>[-−–](?=\d))?"
            rf"(?P<number>\d{{1,3}}(?:,\d)?(?:{SPACE}?[-–]{SPACE}?\d{{1,3}})?|[1-3]/[2-4]|½){SPACE}?"
            rf"(?P<short>{either([*self.nouns])})(?!\w|\.\w|/)(?P<stop>\.?)"
        )

    def read(self, text: str) -> str:
        return self.found.sub(self._said, text)

    def _said(self, found: re.Match[str]) -> str:
        gender, forms = self.nouns[found["short"]]
        word, number = found["word"] or "", found["number"]
        case = self.cases.get(word.lower().rstrip("."), "")
        rest = found.string[found.end() :]
        stop = "." if found["stop"] and re.match(rf"\s*$|\s+[^\W\d_](?<!{SMALL})", rest) else ""
        said = ""
        if number in self.half:
            said, noun = self.half[number], forms[1]
        elif number == "1,5":
            said, noun = self.halves[gender], forms[1]
        elif "," in number or "/" in number:
            noun = forms[1]
        elif last := re.search(r"[-–]\s?(\d+)$", number):
            noun = self._noun(forms, int(last[1]), case or self.ranged)
        else:
            if number == "1" and case == "accusative" and word.lower() == "po":
                case = "locative"
            said, noun = count(self.language, int(number), gender, case), self._noun(forms, int(number), case)
        if found["minus"]:
            said = f"{self.language.minus} {said or number}"
        if not word and number[0].isdigit() and not found.string[: found.start()].strip():
            said = self.language.capital(said)
        return f"{word}{' ' if word else ''}{said or number} {noun}{stop}"

    def _noun(self, forms: list[str], number: int, case: str) -> str:
        if number == 1:
            return forms[self.CASES.index(case)]
        few = 1 < number % 10 < 5 and number % 100 not in {12, 13, 14}
        if self.language.code == "cs":
            few = 1 < number < 5
        if case in {"", "accusative"}:
            return forms[6 + self.CASES.index(case)] if few else forms[7]
        return forms[6 + self.CASES.index(case)]


# Cases in the order of the forms in a table of words.
NOMINATIVE, GENITIVE, DATIVE, ACCUSATIVE, INSTRUMENTAL, LOCATIVE = range(6)
HOUR, MINUTE = r"(?:[01]?\d|2[0-4])", r"[0-5]\d"


class Notes:
    """Chats, adverts, timetables, school and doctor's notes in Ukrainian and Russian, brought to whole words.

    A short word takes the case that the word before it asks for: "до конца мес." is "до конца месяца". The tables are
    in notes.py of the language.
    """

    def __init__(self, language: Language, about: ModuleType) -> None:
        self.language, self.about = language, about
        self.opens = {**about.OPENS, **about.CLOSES}
        self.closing = frozenset(about.CLOSES)
        capital = {k[0].upper() + k[1:]: w[0].upper() + w[1:] for k, w in self.opens.items() if k.islower()}
        self.opens = capital | self.opens
        self.plain = re.compile(rf"(?<![\w.@#/&'’-])(?:{either([*self.opens])})(?!\w|[@_/]|[-.]\w|['’]\w)")
        self.nouns = [
            (re.compile(rf"(?<![\w./-])(?P<short>(?i:{short}))(?P<stop>\.?)(?![\w-]){after}"), forms.split(), timed)
            for short, after, forms, timed in about.NOUNS
        ]
        self.numbered = [
            (
                re.compile(rf"(?<![\w./-])(?P<short>(?i:{short}))\. ?(?P<sign>№ ?)?(?=\d)(?!{HOUR}[:.]{MINUTE})"),
                forms.split(),
            )
            for short, forms in about.NUMBERED
        ]
        month = {short: forms.split() for short, forms in about.MONTHS.items()}
        self.months = month
        self.month = re.compile(
            rf"(?<!\w)(?P<before>(?i:{either([*about.TIMED])}) )(?P<short>{either([*month])})\.?(?!\w)"
        )
        self.of_year = re.compile(
            r"(?<![\w.,/№-])(?<!№ )(?<!\d\. )(0[1-9]|1[0-2])\.(20[0-4]\d|19\d\d)(?![\d%]|[.,/-]\d)"
        )
        self.year = re.compile(rf"^ ?(?:{about.YEAR})(?!\w)\.?")
        at, start = about.AT, about.SINCE
        units = rf"(?! ?(?:{about.MEASURES})(?!\w)| ?[%°$€₴₽])"
        ends = rf"(?![\w:]|[.,/]\d| ?[-–—] ?\d){units}"
        self.ranges = re.compile(
            rf"(?<![\w.,:/№–—-])(?:(?P<at>{at}|{start}) )?(?P<a>{HOUR})(?P<mark>[:.])(?P<am>{MINUTE}) ?[-–—] ?"
            rf"(?P<b>{HOUR})[:.](?P<bm>{MINUTE}){ends}"
        )
        self.half_range = re.compile(
            rf"(?<![\w.,:/№–—-])(?:(?P<at>{at}|{start}) )?(?P<a>{HOUR}) ?[-–—] ?(?P<b>{HOUR})[:.](?P<bm>[0-5]0){ends}"
        )
        self.labelled = re.compile(
            rf"((?<!\w)(?i:{about.CLOCK_LABELS})\W{{1,3}}(?:{at} |{start} )?)({HOUR})\.({MINUTE}){ends}"
        )
        self.listed = re.compile(
            rf"((?:(?<!\w)(?:{at}|{start}) {HOUR}[:.]{MINUTE}|(?<![\w.,:/-]){HOUR}:{MINUTE})"
            rf"(?:,| (?:{about.AND})|;) (?:{at} |{start} )?)({HOUR})\.({MINUTE}){ends}"
        )
        self.days = re.compile(
            r"(?<![\w.,:/№–—-])(?:(?P<at>(?i:с|з|із|від|от)) )?(?P<a>0[1-9]|[12]\d|3[01])(?:\.(?P<am>0[1-9]|1[0-2]))?"
            rf" ?[-–—] ?(?P<b>0[1-9]|[12]\d|3[01])\.(?P<bm>0[1-9]|1[0-2]){ends}"
        )
        self.since = re.compile(
            rf"(?m)(?:^|(?<=[.!?,;:–—-] ))((?i:с|з|із) )(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])(?= {SMALL}{{4}}){units}"
        )
        self.ordinal = re.compile(rf"(?<![\w.,/-])(\d{{1,3}})-({either([*about.ENDINGS])})(?= \d)")
        week = language.everyday["week"]
        token = rf"(?i:{either([s for short in week['short'] for s in short.split('|')])})"
        self.order = {s: n for n, short in enumerate(week["short"]) for s in short.split("|")}
        days = rf"(?P<days>{token}\.?(?:(?:,| (?:{about.AND})) {token}\.?)*)(?![\w'’-])"
        self.each = re.compile(rf"(?<!\w)(?P<word>(?i:{about.EACH})) {days}")
        self.on_days = re.compile(rf"(?<!\w)(?<!{token} )(?<!{token}\. )(?P<word>[Пп]о) {days}(?! {SMALL}{{4}}\w* \d)")
        self.token = re.compile(token)
        self.fixed = spoken(language, about.READ)

    def read(self, text: str) -> str:
        text = self.fixed(text)
        text = self.each.sub(lambda m: self._days(m, self.language.everyday["week"]["in_names"]), text)
        text = self.on_days.sub(lambda m: self._days(m, self.about.ON_DAYS), text)
        text = self._clocks(text)
        text = self.of_year.sub(self._of_year, text)
        text = self.month.sub(self._month, text)
        for what, forms in self.numbered:
            text = what.sub(lambda m, forms=forms: self._numbered(m, forms), text)
        for what, forms, timed in self.nouns:
            text = what.sub(lambda m, forms=forms, timed=timed: self._noun(m, forms, timed=timed), text)
        text = self.plain.sub(self._plain, text)
        return self.ordinal.sub(self._ordinal, text)

    def _clocks(self, text: str) -> str:
        """Hours with a full stop: "10.00-14.30", "Начало 9.40" and "в 7.42, 8.15 и 9.03"."""
        text = self.days.sub(self._day_range, text)
        text = self.since.sub(lambda m: f"{m[1]}{int(m[2])} {self._month_of(int(m[3]), GENITIVE)}", text)
        text = self.ranges.sub(self._range, text)
        text = self.half_range.sub(self._range, text)
        # "Начало 15.07" may be a day.
        text = self.labelled.sub(lambda m: m[0] if 0 < int(m[3]) < NO_VERSION else f"{m[1]}{m[2]}:{m[3]}", text)
        while (listed := self.listed.sub(self._listed, text)) != text:
            text = listed
        return text

    @staticmethod
    def _listed(found: re.Match[str]) -> str:
        return re.sub(rf"({HOUR})\.({MINUTE})", r"\1:\2", found[1]) + f"{found[2]}:{found[3]}"

    def _range(self, found: re.Match[str]) -> str:
        about, whole = found.groupdict(), "am" in found.re.groupindex
        first = (int(found["a"]), int(found["am"]) if whole else 0)
        last = (int(found["b"]), int(found["bm"]))
        dotted = "." in found[0]
        # "01.07-15.07" are days and "10.50-20.55" may be prices.
        sure = not dotted or (last[1] % 5 == 0 and first[1] % 5 == 0 and not (0 < first[1] < 13 and 0 < last[1] < 13))
        if not sure or (first >= last and (first[1] or last[1] or first[0] < 12)):
            return found[0]
        at = about["at"] or ""
        word = at if re.fullmatch(self.about.SINCE, at) else self.about.FROM
        word = word[0].upper() + word[1:] if at[:1].isupper() or not (found.start() or at) else word
        end = self.about.MIDNIGHT if last in {(0, 0), (24, 0)} else f"{last[0]}:{found['bm']}"
        return f"{word} {first[0]}:{first[1]:02} {self.about.TILL} {end}"

    def _day_range(self, found: re.Match[str]) -> str:
        first, last = (int(found["am"] or found["bm"]), int(found["a"])), (int(found["bm"]), int(found["b"]))
        # "10.05-12.05" may be a clock without its zeros, but nobody opens at five past ten.
        if not found["at"] or (first >= last and first[0] != 12):
            return found[0]
        start = self.language.ordinal(first[1], "masculine", "genitive")
        end = self.language.ordinal(last[1], "neuter", "") or self.language.ordinal(last[1], "masculine", "accusative")
        month = f" {self._month_of(first[0], GENITIVE)}" if first[0] != last[0] else ""
        return f"{found['at']} {start}{month} по {end} {self._month_of(last[0], GENITIVE)}"

    def _month_of(self, number: int, case: int) -> str:
        return self.about.MONTH_FORMS[number - 1].split()[case]

    def _of_year(self, found: re.Match[str]) -> str:
        """The month and the year in "до 03.2026"."""
        case = self.case(ahead(found.string, found.start()), timed=True, within=LOCATIVE)
        rest = self.year.match(found.string[found.end() :])
        return f"{self._month_of(int(found[1]), case)} {found[2]}" + ("" if rest else f" {self.about.OF_YEAR}")

    def _month(self, found: re.Match[str]) -> str:
        case = self.case(found["before"], timed=True, within=LOCATIVE)
        stop = "." * (found[0][-1] == "." and self._ends(found))
        return f"{found['before']}{self.months[found['short']][case]}{stop}"

    @staticmethod
    def _ends(found: re.Match[str]) -> bool:
        """Whether the full stop of a short form is the end of a sentence too."""
        return bool(re.match(r"[ \t]*(?:\n|$)|\s+[A-ZА-ЯЁІЇЄҐ][^\W\d_A-ZА-ЯЁІЇЄҐ]", found.string[found.end() :]))

    def case(self, before: str, *, timed: bool, within: int = ACCUSATIVE) -> int:
        """The case after the last words of `before`: `within` is what "в" asks for."""
        words = re.findall(r"[\w'’-]+|[^\w\s]", before)[-2:]
        if not words or not before[-1:].isspace():
            return NOMINATIVE
        last, first = words[-1].lower(), words[0].lower() if len(words) > 1 else ""
        table = self.about.TIMED if timed else self.about.PLACED
        for ending, case in self.about.ADJECTIVES:
            if re.search(ending, last):
                if case >= 0:
                    return case
                asked = table.get(first, GENITIVE if case == -1 else NOMINATIVE)
                return within if asked < 0 else asked
        asked = table.get(last, GENITIVE if last in self.about.OF else NOMINATIVE)
        return within if asked < 0 else asked

    def _noun(self, found: re.Match[str], forms: list[str], *, timed: bool) -> str:
        # "МІС" is the name of a house, but "ДР" is a birthday.
        if found["short"].isupper() and "_" not in forms[0]:
            return found[0]
        case = self.case(ahead(found.string, found.start()), timed=timed, within=ACCUSATIVE if timed else LOCATIVE)
        said = forms[case].replace("_", " ")
        stop = "." * (bool(found["stop"]) and self._ends(found))
        return (self.language.capital(said) if found["short"][0].isupper() else said) + stop

    def _numbered(self, found: re.Match[str], forms: list[str]) -> str:
        """The noun before a number, and for many before "1-4"."""
        case = self.case(ahead(found.string, found.start()), timed=False, within=LOCATIVE)
        several = re.match(r"\d+ ?[-–—] ?\d", found.string[found.end() :])
        if several and re.search(r"(?i)(?<!\w)на $", ahead(found.string, found.start())):
            case = ACCUSATIVE
        said = forms[case + 6 * bool(several)]
        return f"{self.language.capital(said) if found['short'][0].isupper() else said} {found['sign'] or ''}"

    def _plain(self, found: re.Match[str]) -> str:
        word, rest = self.opens[found[0]], found.string[found.end() :]
        if not found[0].endswith("."):
            return word
        short = found[0].lower()
        ended = self._ends(found) if short in self.closing else re.match(r"[ \t]*(?:\n|$)", rest)
        return word + ("." if ended else " " if rest[:1].isalnum() else "")

    def _ordinal(self, found: re.Match[str]) -> str:
        """The number in "2-й 2:1", whose ending the common code reads only before a word."""
        gender, case = self.about.ENDINGS[found[2]]
        return self.language.ordinal(int(found[1]), gender, case) or found[0]

    def _days(self, found: re.Match[str], names: list[str]) -> str:
        stop = "." * (found[0][-1] == "." and self._ends(found))
        said = self.token.sub(lambda m: names[self.order[m[0].lower()]], found["days"])
        return f"{found['word']} {said.replace('.', '')}{stop}"
