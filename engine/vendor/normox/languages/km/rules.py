"""Khmer: nothing bends and words stand without spaces, so a short form ends where no dependent sign follows it."""

import json
import re
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, KHMER_UNITS, AFTER_NUMBER, LONE = (DATA[k] for k in ("units", "khmer_units", "after_number", "lone"))
MONEY, BIG, SHORTS, PER = (DATA[k] for k in ("money", "big", "shorts", "per"))
MONTHS, ENGLISH_MONTHS, BOOKS = DATA["months"], DATA["english_months"], DATA["books"]
SAID_UNIT = UNITS | KHMER_UNITS | AFTER_NUMBER | LONE

LETTERS = "\u1780-\u17d3\u17dc\u17dd"
CONSONANTS = "\u1780-\u17b3"
# Signs that belong to the letter before them.
DEPENDENT = "\u17b4-\u17d3\u17dd"
S = "[ \u200b]?"
SS = "[ \u200b]{0,3}"


def either(table: Iterable[str]) -> str:
    return "|".join(re.escape(k) for k in sorted(table, key=len, reverse=True))


def latin(table: Iterable[str]) -> list[str]:
    return [k for k in table if k.isascii()]


def khmer(table: Iterable[str]) -> list[str]:
    return [k for k in table if not k.isascii()]


NUM = (
    r"(?:\d{1,3}(?:\.\d{3})+(?!\d)(?:,\d+)?|\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?"
    "|[1-9]\\d{0,2}(?:[ \u200b]\\d{3})+(?!\\d| ?(?:[GT]B|[Gg]b))"
    r"|\d+(?:[.,]\d+)?)"
)
FREE = r"(?<![\dA-Za-z])(?<!\d[.,:/])"
MONTH = f"(?:{either([*MONTHS, 'កុម្ភះ', 'មិនា'])})"
UNIT = (
    f"(?:-?inch(?:es)?(?![A-Za-z])|(?:{either(UNITS)})(?![A-Za-z\\d])|(?:{either(KHMER_UNITS)})\\.?(?![{DEPENDENT}\\d])"
    f"|(?:{either(AFTER_NUMBER)})(?![{DEPENDENT}\\dន])|(?:{either(LONE)})\\.?(?![{LETTERS}\\d.]))"
)
CURRENCY = f"(?:(?:{either(MONEY)})(?![A-Za-z]))"
LATIN_BIG = either(k for k in latin(BIG) if len(k) > 1)
BIGS = f"(?:(?:[kKMB]|{LATIN_BIG})(?![A-Za-z\\d])|(?:{either(khmer(BIG))})(?![{DEPENDENT}]))"
AMOUNT = (
    rf"(?:(?<![\w។)\d$៛%])(?P<minus>[-−–])|(?<![\d.,A-Za-z]))"
    rf"(?:(?P<money_before>(?:US)?\$|[€£¥฿៛]|USD|KHR){S})?(?P<first>{NUM})"
    rf"(?:{S}(?P<first_unit>{UNIT}|{CURRENCY})?{S}[-–~]{S}[$៛€]?(?P<second>{NUM}))?(?:{SS}(?P<big>{BIGS}))?"
    rf"(?P<plus>\+)?(?:{SS}(?P<money_after>{CURRENCY})|{SS}(?P<unit>{UNIT}))?"
)
# File names, sites without "www" and names of accounts.
NAME = (
    r"(?<![A-Za-z\d])(?:[A-Za-z0-9-]{1,40}\.){1,5}(?:com|org|net|kh|io|info|me|edu|gov|co|pdf|docx?|xlsx?|jpe?g|png"
    r"|mp[34]|zip|exe|apk)(?![A-Za-z])(?:/[^\s\u1780-\u17ff]*)?|(?<![A-Za-z\d])@\w+|#[A-Za-z_]\w*"
)
YEAR = r"(\d{4}|\d{2})(?!\d)"
HALF_DAY = r"(?:[ap]m|[AP]M|[AP]m|[ap]\.m\.)(?![A-Za-z])"
TIME = rf"(\d{{1,2}})(?:{S}[:hH]{S}([0-5]\d)(?::([0-5]\d))?(?:{S}នាទី|mn|min)?|[hH](?![A-Za-z\d]))(?:{S}({HALF_DAY}))?"
PER_WORD = (
    f"((?:{either(khmer(PER))})(?![{DEPENDENT}])"
    f"|(?:{either([*latin(PER), *(u for u in UNITS if u[0].isalpha())])})(?![A-Za-z])"
    f"|(?:{either(KHMER_UNITS)})(?![{DEPENDENT}])|(?:ម2|ម²|ម|ល)(?![{LETTERS}]))"
)

CLOCK = re.compile(f"(?<!មួយ)ម៉ោង(?:ប្រហែល|ប្រមាណ|ជិត)?{SS}[៖:]?{SS}$")
DAY = re.compile(f"ថ្ងៃ(?P<ordinal>ទី)?{SS}[:៖]?{SS}$")
DATE_WORD = re.compile(
    f"(?:ថ្ងៃ(?:ទី|ច័ន្ទ|ចន្ទ|អង្គារ|ពុធ|ព្រហស្បតិ៍|សុក្រ|សៅរ៍|អាទិត្យ)?|កាលពី|ល្ងាច|ព្រឹក|យប់|ចាប់ពី|រហូតដល់|ផុតកំណត់){SS}[:៖(,]?{SS}$"
)
SCORE = re.compile(
    r"(?:ឈ្នះ|ចាញ់|ស្មើ|លទ្ធផល|តទល់|នាំមុខ|បាល់|ប្រកួត|យកជ័យ|បរាជ័យ|ផ្ដួល|ផ្តួល|តេនីស|វាយសី"
    r"|(?<![A-Za-z])[Ss]et(?![A-Za-z])(?: ?ទី ?\d)?)[^\d។\n]{0,35}$"
)
# The later sets of a match, "3-1 (25-20, 23-25)" after "ឈ្នះ".
SETS = re.compile(r"(?:ឈ្នះ|ចាញ់|លទ្ធផល)[^។\n]{0,60}\d[-–]\d\d?[,;]? ?\(?$")
# "6-4, 3-6": next to a pair that falls, one that rises is a score too.
NEXT_SET = re.compile(r"(?<![\d-])(\d\d?)[-–](\d\d?)(?![\d-])")
LENGTH = re.compile(r"(?:រយ[ៈះ៖]?ពេល|វីដេអូ|video|clip|ឃ្លីប|នាទីទី|ចម្រៀង)[^\d។\n]{0,14}$")
LASTS = re.compile(rf"(?:រយ[ៈះ៖]?ពេល|អស់|ប្រើពេល|គេង|ធ្វើការ|ចំណាយ|ជាង|តែ|ប្រហែល){SS}$")
RATED = re.compile(
    r"(?i)(?:ពិន្ទុ|វាយតម្លៃ|សម្ពាធ|ឈាម|review|rate|score|លេខ|ផ្ទះ|អគារ|ផ្លូវ|បន្ទប់|ប្រកាស|អនុក្រឹត្យ|ច្បាប់)[^\d។\n]{0,12}$"
)
CODE = re.compile(
    r"(?i)(?:កូដ|code|OTP|(?<![A-Za-z])PIN|សម្ងាត់|pass(?:word)?|wifi|គណនី|account|អត្តសញ្ញាណ(?:ប័ណ្ណ)?|លិខិតឆ្លងដែន"
    r"|វិក្កយបត្រ|(?<![A-Za-z])(?:ID|ABA|ACLEDA|Wing|Zoom|meeting|ticket|booking|order|invoice|tracking)(?![A-Za-z])|ផ្លាកលេខ|សំណុំរឿង|លេខសម្គាល់|លេខឆ្នោត|លេខសំបុត្រ|លេខប្រតិបត្តិការ|លេខកញ្ចប់|បញ្ជាទិញ)[^\d។\n]{0,18}$"
)
COUNTED_AFTER = re.compile(
    f"{SS}(?:{UNIT}|{CURRENCY}|{BIGS}|ដុល|រៀល|នាក់|ដង|ឆ្នាំ|ខែ|នាទី|ថ្ងៃ|គ្រឿង|ម៉ោង|ភាគរយ|សន្លឹក|គណនី|លើក|គ្រាប់|ក្រុម|ប្រកួត|សប្តាហ៍)"
)
CALL = re.compile(
    r"(?i)(?:(?P<sure>ហៅ|ខល|call|ទូរស័ព្ទ|ទូរសព្ទ|hotline|អាសន្ន|ទាន់ហេតុការណ៍|ទាក់ទង|តេ)|លេខ)[^\d។\n]{0,12}(?:1\d\d\d?[^\d។\n]{1,6}){0,3}$"
)
PLACE = re.compile(r"(?:ផ្ទះ|ផ្លូវ|បន្ទប់|ច្បាប់)[^\d]{0,12}$")
ROMAN_WORD = re.compile(
    f"(?:(?P<ordinal>ទី)|(?P<plain>ប្រភេទ|ក្រុម|កម្រិត|តំបន់)|ជំពូក|ភាគ|ផ្នែក|វគ្គ|មាត្រា|ជ័យវរ្ម័ន|សូរ្យវរ្ម័ន|នរោត្តម|ឆមាស|ត្រីមាស|មេរៀន|សម័យ){SS}$"
)
COUNTED = re.compile(
    f"(?:[\\d$៛€%]|{UNIT}|{CURRENCY}|[kKM]|ដុល្លារ|ដុល្លា|ដុល|រៀល|បាត|នាក់|ដង|លើក|គីឡូ|គីឡូម៉ែត្រ|ម៉ែត្រ|លីត្រ|តោន|ពាន់|ម៉ឺន|សែន|លាន|ម៉ោង|នាទី"
    f"|ក្រាម|គ្រាប់|គ្រឿង|ចាន|កែវ|ភាគរយ|តម្លៃ){SS}$"
)
DAYTIME = re.compile(f"{SS}(?:ព្រឹក|ល្ងាច|រសៀល|យប់|ថ្ងៃ|ភ្លឺ)")
DAY_PART = re.compile(f"{SS}(?:ព្រឹក|ល្ងាច|រសៀល|យប់|ថ្ងៃត្រង់|ភ្លឺ)")
AT_TIME = re.compile(f"(?<!រយៈ)វេលា{SS}$")
LABEL = re.compile(f"(?:ទី|លេខ|ថ្នាក់|អគារ|បន្ទប់|ជាន់|ផ្ទះ|តុ|ប្លុក){SS}$")
# Nobody has two and a half of these: "2,3 នាក់" is two or three people.
COUNTED_THINGS = "នាក់|សន្លឹក|ដង|ថ្ងៃ|ខែ|ឆ្នាំ|លើក|គ្រឿង|កន្លែង|ក្បាល|ខ្នង"
LOAD = re.compile(r"(?:ទម្ងន់|ទំងន់|ផ្ទុក|ដឹក|ចំណុះ|ស្រូវ|អង្ករ|ទំនិញ|ស៊ីម៉ង់ត៍|ដែក|នាំចេញ|នាំចូល)[^។\n]{0,40}$")
FRACTIONS = {"½": "កន្លះ", "⅓": "មួយភាគបី", "⅔": "ពីរភាគបី", "¼": "មួយភាគបួន", "¾": "បីភាគបួន"}
# What people take a part of: "1/2គ្រាប់" is half a pill, "1/2 ម៉ោង 8" a date.
PART_OF = re.compile(
    f"{SS}(?:គ្រាប់|ស្លាបព្រា|កែវ|ពែង|គីឡូ|ចាន|ដុំ|ផ្លែ|កញ្ចប់|ដប|កំប៉ុង|ក្រាម|លីត្រ|ម៉ែត្រ|ហិកតា|ចំណែក|នំ|ម៉ោង(?!{SS}[\\d៖:]))"
)
CHEAPER = re.compile(f"(?:បញ្ចុះ|ចុះ)(?:តម្លៃ|ថ្លៃ)?{SS}$")

SHORT_START = f"(?<![{CONSONANTS}]\\.)(?<![{CONSONANTS}{DEPENDENT}]\\.)"
SHORT_END = (
    f"(?![{DEPENDENT}])(?:\\.(?![{CONSONANTS}](?:\\.|[^{LETTERS}]|$)))?(?!\\.[{CONSONANTS}](?:\\.|[^{LETTERS}]|$))"
)
SIGNS = {
    "+": "បូក", "-": "ដក", "−": "ដក", "–": "ដក", "x": "គុណ", "X": "គុណ", "×": "គុណ", "*": "គុណ", "÷": "ចែក", ":": "ចែក",
    "/": "ចែក", "=": "ស្មើ",
}  # fmt: skip
SUM_SIGN = rf"{SS}[-+−–xX×*÷:/]{SS}"


def unit_word(text: str) -> str:
    return SAID_UNIT.get(text) or SAID_UNIT[text.strip("-.")]


def before(m: re.Match[str]) -> str:
    return ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 30]


def split(text: str, *, percent: bool = False) -> tuple[int, str, str]:
    """The whole part, the decimals and the word for the decimal sign."""
    text = re.sub("[ \u200b]", "", text)
    if not (percent or text[0] == "0"):
        if found := re.fullmatch(r"(\d{1,3}(?:\.\d{3})+)(?:,(\d+))?", text):
            return int(found[1].replace(".", "")), found[2] or "", "ក្បៀស"
        if found := re.fullmatch(r"(\d{1,3}(?:,\d{3})+)(?:\.(\d+))?", text):
            return int(found[1].replace(",", "")), found[2] or "", "ចុច"
    text = re.sub(r"[.,](?=.*[.,])", "", text)
    whole, decimals = re.fullmatch(r"(\d+)(?:[.,](\d*))?", text).groups()
    return int(whole), decimals or "", "ក្បៀស" if "," in text else "ចុច"


def part_of_day(mark: str | None, hour: int) -> str:
    if not mark:
        return ""
    if mark[0] in "aA":
        return " ព្រឹក"
    return " " + ("ថ្ងៃត្រង់" if hour == 12 else "រសៀល" if hour < 5 else "ល្ងាច" if hour < 7 else "យប់")


def const(word: str) -> Callable[[re.Match[str]], Said]:
    return lambda _m: word


class Rules(Steps):
    spaced = False
    signs: ClassVar[dict[int, str]] = str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789")

    def steps(self) -> Iterable[Step]:
        return [
            (
                NAME,
                lambda m: m[0],
            ),
            # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
            (
                r"(?<![A-Za-z\d])(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?![A-Za-z\d])",
                lambda m: re.sub(r"\d+", lambda run: f" {self.spell(run[0])} ", m[0]).strip(),
            ),
            (r"។ល\.?។(?:និង។ល។)?|៘|។\.?ល\.?។", const("និងផ្សេងៗទៀត")),
            *self.dates(),
            *self.phones_and_times(),
            *self.amounts(),
            *self.codes(),
            *self.pairs(),
            (NUM + r"(?!\d)", self.plain),
            *self.shorts(),
            *self.lone_signs(),
        ]

    def dates(self) -> Iterable[Step]:
        return [
            (
                rf"{FREE}(\d{{1,2}}){S}[-–]{S}(\d{{1,2}})[/.](\d{{1,2}})(?:[/.](\d{{4}}|\d{{2}}))?(?![/.]?\d)",
                self.day_range,
            ),
            (
                rf"{FREE}(\d{{1,2}})/(\d{{1,2}}){S}(?:[-–]|ដល់){S}(\d{{1,2}})/(\d{{1,2}})(?:/{YEAR})?(?![/\d])",
                self.date_range,
            ),
            (
                rf"{FREE}(\d{{1,2}}){S}([-/.]){S}(\d{{1,2}}){S}\2{S}{YEAR}(?!(?:[/.]|-(?!\d\d?[-/.]\d\d?[-/.]))\d)",
                self.full_date,
            ),
            (rf"(?<=\d){S}[-–]{S}(?=\d\d?/\d\d?/\d)", const(" ដល់")),
            (
                r"(?<=\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?",
                lambda m: f" ម៉ោង {self.clock(m[1], m[2], None, None)}",
            ),
            (
                rf"(?<![A-Za-z])({either(ENGLISH_MONTHS)})\.? (\d{{1,2}})(?:st|nd|rd|th)?,? ((?:19|20)\d\d)(?!\d)",
                lambda m: (
                    f"{self.day(before(m), int(m[2]))} ខែ{ENGLISH_MONTHS[m[1]]} {self.year(m[3])}"
                    if 0 < int(m[2]) < 32
                    else None
                ),
            ),
            # "ថ្ងៃទី 5-7" are three days, "ថ្ងៃទី 27-12" is one.
            (
                rf"(?<=ថ្ងៃទី)({SS})(\d{{1,2}})([.-])(0?[1-9]|1[0-2])(?![\d/%]|[.,-]\d)(?!{SS}{MONTH})",
                lambda m: (
                    f"{m[1]}{self.count(int(m[2]))} ខែ{MONTHS[int(m[4]) - 1]}"
                    if (12 if m[3] == "-" else 0) < int(m[2]) < 32
                    else None
                ),
            ),
            (rf"{FREE}((?:19|20)\d\d)[-/.](\d{{1,2}})[-/.](\d{{1,2}})(?![-/.]?\d)", self.iso_date),
            (
                rf"{FREE}(\d{{1,2}}){S}[-/]{S}(?:ខែ)?({MONTH}){S}[-/]{S}(?:ឆ្នាំ)?{YEAR}",
                lambda m: f"{self.day(before(m), int(m[1]))} ខែ{m[2]} {self.year(m[3])}",
            ),
            (
                rf"{FREE}(\d{{1,2}})[-/ ]({either(ENGLISH_MONTHS)})[-/ ]((?:19|20)\d\d)(?!\d)",
                lambda m: f"{self.day(before(m), int(m[1]))} ខែ{ENGLISH_MONTHS[m[2]]} {self.year(m[3])}",
            ),
            (rf"(?<=ខែ)({SS})(\d{{1,2}}){S}[-/]{S}((?:19|20)\d\d)(?!\d)", self.month_after_word),
            (
                rf"{FREE}(0?[1-9]|1[0-2])/((?:19|20)\d\d)(?![/\d])",
                lambda m: None if LABEL.search(before(m)) else f"ខែ{MONTHS[int(m[1]) - 1]} {self.year(m[2])}",
            ),
        ]

    def phones_and_times(self) -> Iterable[Step]:
        return [
            (r"(?<![\w*#])[*#]\d+(?:[*#]+\d+)*#(?!\w)", self.dialled),
            (r"(?<![\d.,/A-Za-z-])\d{2,6}(?:[ -]\d{2,6}){1,6}(?![.,/-]?\d)", self.code_groups),
            (
                r"\+(\d{1,3})(?:[ .-]?\(?0?\)?[ .-]?)((?:\d[ .-]?){6,10}\d)(?!\d)",
                lambda m: f"បូក {self.spell(m[1])}, {self.groups(m[2])}",
            ),
            (
                r"(?<![\d.,+])\(?855[-) .]{1,2}((?:\d[ .)-]{0,2}){7,9}\d)(?!\d)",
                lambda m: f"{self.spell('855')}, {self.groups(m[1])}",
            ),
            (r"(?<![\d.,A-Za-z+])\(?0(?:\)?[ .\u200b-]?\d\)?){8,9}(?!\d|[.,-]\d)", lambda m: self.groups(m[0])),
            (
                rf"((?:{either(BOOKS)}){SS})(\d+):(\d+)(?:-(\d+))?",
                lambda m: (
                    f"{m[1]}ជំពូក{self.count(int(m[2]))} ខ{self.count(int(m[3]))}"
                    + (f"ដល់{self.count(int(m[4]))}" if m[4] else "")
                ),
            ),
            # A ratio and a scale, no clock: "អត្រា 1:50", "1:1.5".
            (
                rf"{FREE}(\d+){SS}:{SS}(\d+)(?![\d:]|[.,]\d)",
                lambda m: (
                    f"{self.count(int(m[1]))}ធៀបនឹង{self.count(int(m[2]))}"
                    if re.search(f"(?:អត្រា|សមាមាត្រ|មាត្រដ្ឋាន|ផលធៀប){SS}$", before(m))
                    else None
                ),
            ),
            (rf"{FREE}(\d+) ?: ?(\d+\.\d+)(?![\d:])", lambda m: f"{self.value(m[1])}ធៀបនឹង{self.value(m[2])}"),
            (
                rf"{FREE}(\d{{1,2}}) ?(?:h|hr|hrs) ?([0-5]?\d) ?(?:min|mins|mn)(?![A-Za-z])",
                lambda m: (
                    f"{self.count(int(m[1]))}ម៉ោង {self.count(int(m[2]))}នាទី"
                    if not CLOCK.search(before(m)) and not DAYTIME.match(after(m))
                    else None
                ),
            ),
            (
                rf"{FREE}(\d{{1,2}}) ?([ap]m) ?[-–] ?(\d{{1,2}}) ?([ap]m)(?![A-Za-z])",
                lambda m: (
                    f"{'' if CLOCK.search(before(m)) else 'ម៉ោង '}{self.clock(m[1], None, None, m[2])}"
                    f" ដល់ម៉ោង {self.clock(m[3], None, None, m[4])}"
                ),
            ),
            (rf"{FREE}{TIME}{SS}(?:[-–—~]|ដល់(?:ម៉ោង)?){SS}{TIME}", self.time_range),
            (rf"{FREE}(\d{{1,2}})()(){S}({HALF_DAY})?{SS}[-–]{SS}{TIME}", self.open_range),
            (rf"{FREE}{TIME}{SS}[-–]{SS}(\d{{1,2}})()()()(?![\d:.,])", self.time_range),
            (rf"{FREE}{TIME}(?!\d)", self.time),
            (rf"{FREE}(\d{{1,2}})()(){S}({HALF_DAY})", self.time),
            (
                rf"{FREE}(\d{{1,2}})[.,]([0-5]\d)(?:{S}[-–]{S}(\d{{1,2}})[.,]([0-5]\d))?(?![.,]?\d)(?:{S}នាទី)?",
                self.dotted_time,
            ),
        ]

    def amounts(self) -> Iterable[Step]:
        return [
            # The plate of a car, "2AB-1234", and numbers in a row, "125 126 127", which are no thousands.
            (
                r"(?<![A-Za-z\d])(\d)([A-Z]{1,2})[ -]?(\d{4})(?!\d)",
                lambda m: f"{self.count(int(m[1]))} {m[2]} {self.groups(m[3])}",
            ),
            (r"(?<![\d.,])\d{3}(?: \d{3})+(?![.,]?\d)", self.row),
            (
                r"(?<![\d.,])\d{1,2}(?:,\d{1,2}){2,}(?![.,]?\d)",
                lambda m: ", ".join(self.count(int(n)) for n in m[0].split(",")),
            ),
            # The number of a card: "4111 1111 1111 1111".
            (r"(?<![\d.,])(?!(?:19|20)\d\d )\d{4}(?: \d{4}){3}(?![.,]?\d)", lambda m: self.groups(m[0])),
            (
                rf"{FREE}(\d+[.,]\d+|(?<=\dV )\d+|(?<=\dV / )\d+|(?<=\dV/)\d+) ?A(?![A-Za-z\d-])",
                lambda m: f"{self.value(m[1])}អំពែ",
            ),
            (r"(?<=\dV/)(\d+(?:\.\d+)?)A(?![A-Za-z\d-])", lambda m: f" {self.value(m[1])}អំពែ"),
            (rf"{FREE}(\d)['’](\d\d?)(?:[\"”″]|'')", lambda m: f"{self.count(int(m[1]))}ហ្វីត {self.count(int(m[2]))}អ៊ីញ"),
            (rf"{FREE}(?!(?:19|20)\d\d)(\d{{1,3}}(?:\.\d+)?)[\"″](?=[\s,)]|$)", self.inches),
            (rf"{FREE}((?:19|20)?[1-9]0)['’]?s(?![A-Za-z\d])", self.decade),
            (rf"{FREE}(\d+[.,]\d+)/(5|10)(?![/\d]|[.,]\d)", lambda m: f"{self.value(m[1])}លើ{self.count(int(m[2]))}"),
            (r"[½⅓¼¾⅔]", lambda m: FRACTIONS[m[0]]),
            (rf"{FREE}([1-9])[xX](?={S}(?:%|ភាគរយ))", lambda m: f"{self.count(int(m[1]) * 10)}ជាង"),
            (rf"{FREE}([12])m(\d\d)(?![A-Za-z\d])", lambda m: f"{self.count(int(m[1]))}ម៉ែត្រ{self.count(int(m[2]))}"),
            (rf"{FREE}([1-9]),([1-9])(?={S}(?:{COUNTED_THINGS}))", self.two_or_three),
            (rf"(?<![\d.,]){NUM}(?:{SUM_SIGN}{NUM}){{1,9}}{SS}={SS}(?:{NUM}|\?)?", self.sum),
            (rf"{FREE}(\d+)/(\d+)(?![/\d]|[.,]\d)(?:{SS}({UNIT}))?", self.slash),
            (rf"{FREE}(?P<sizes>{NUM}(?:{SS}[xX×*]{SS}{NUM})+)(?:{SS}(?P<unit>{UNIT}))?", self.size),
            (
                AMOUNT,
                self.amount,
            ),
            (rf"{S}/{S}(?:1{S})?{PER_WORD}", self.per),
        ]

    def codes(self) -> Iterable[Step]:
        return [
            (
                r"(?<![A-Za-z\d])Q([1-4])[/ -]((?:19|20)\d\d)(?!\d)",
                lambda m: f"ត្រីមាសទី{self.count(int(m[1]))} {self.year(m[2])}",
            ),
            (r"(?<![A-Za-z\d])Q([1-4])(?![A-Za-z\d])", lambda m: f"ត្រីមាសទី{self.count(int(m[1]))}"),
            (rf"(?i:(?<![A-Za-z])(?:st|street)\.?){S}(?=\d)", const("ផ្លូវ ")),
            (r"(?i:(?<![A-Za-z])(?:no|n°|№)\.?) ?(?=\d)", const("លេខ")),
            (
                r"(?<![A-Za-z\d])([A-Za-z]+)(\d{1,2})-(\d{3,5})([A-Z]{0,2})(?![A-Za-z\d])",
                lambda m: f"{m[1]} {self.count(int(m[2]))} {self.groups(m[3])} {m[4]}".rstrip(),
            ),
            (r"(?<![A-Za-z\d])x(?!86|64)(\d+)(?![A-Za-z\d])", lambda m: f"គុណ{self.count(int(m[1]))}"),
            # Betting sites: "Fun88".
            (
                r"(?<![A-Za-z\d])([A-Za-z]{2,}|W)(88|77|99|66|888|777|999)(?![\d.])",
                lambda m: f"{m[1]} {self.spell(m[2])}",
            ),
            (r"(?<![A-Za-z\d])([A-Za-z]+)-?(\d+)([A-Za-z]*)(?![A-Za-z\d.]\d?)", self.code),
            (r"(?<![A-Za-z\d])(?<!\d[.,])(\d+)([A-Za-z]+)\d*(?![A-Za-z\d])", self.mixed),
            (r"(?<![A-Za-z\d])(\d+\.\d+)([A-Z])(?![A-Za-z\d])", lambda m: f"{self.value(m[1])} {m[2]}"),
            (
                rf"{FREE}(?<![A-Za-z] )(?!0x|1x [A-Z])(\d+(?:[.,]\d+)?)[xX×](?![A-Za-z\d+=^²]|{S}\d)",
                lambda m: f"{self.value(m[1])}ដង",
            ),
            (r"(?:(?<=កូវីដ)|(?<=កូវីត)) ?- ?(?=19(?!\d))", const(" ")),
            (rf"(?<=បន្ទប់)({SS}(?:លេខ{SS})?)(\d{{3,4}})(?![\d/-]|[.,]\d)", self.room),
            (
                (
                    rf"(?i:((?:ភ្នំពេញ|Phnom Penh|កម្ពុជា|Cambodia)(?:[, ]+(?:Cambodia))?,?{SS}))"
                    r"(1[2-9]\d{3,4})(?![\d.,]\d|\d)"
                ),
                lambda m: None if COUNTED_AFTER.match(after(m)) else m[1] + self.groups(m[2]),
            ),
            (r"(?<![A-Za-z])([IVXL]+)(?![A-Za-z\d.&-])", self.roman),
            (
                r"(?<![\d.,])(?!\d{1,3}(?:\.\d{3})+(?![.\d]))\d+(?:\.\d+){2,}(?!\d)",
                lambda m: "ចុច".join(self.count(int(p)) for p in m[0].split(".")),
            ),
        ]

    def pairs(self) -> Iterable[Step]:
        return [
            (
                rf"{FREE}(\d+):(\d+)(?!\d)",
                lambda m: f"{self.count(int(m[1]))}ទល់នឹង{self.count(int(m[2]))}",
            ),
            (rf"{FREE}(?<!-)(\d{{1,4}}){SS}[-–~—]{SS}(\d{{1,4}})(?![-\d]|[.,]\d)", self.score_or_range),
            (rf"{FREE}({NUM}){SS}[-–~—]{SS}({NUM})(?!\d|[-–.,/]\d)", self.big_range),
            (rf"{FREE}\d+(?:[-–]\d+)+(?!\d)", lambda m: self.groups(m[0])),
            (
                rf"{FREE}({NUM})\+(?!{SS}\d)",
                lambda m: (
                    f"{self.value(m[1])}ឆ្នាំឡើង" if re.search(f"អាយុ{SS}$", before(m)) else f"ជាង{self.value(m[1])}"
                ),
            ),
            (
                rf"(ព្រឹក|ល្ងាច|រសៀល|យប់|ភ្លឺ){SS}[-–]{SS}(?=\d)",
                lambda m: f"{m[1]} ដល់" if re.match(r"\d\d?[:.hH]", after(m)) else f"{m[1]}ដល់ម៉ោង ",
            ),
            (rf"(?m)^(\d{{1,2}}){S}[/)-](?={SS}[^\d\s])", lambda m: f"{self.count(int(m[1]))}. "),
            (rf"(?<=[ (])[-−]({NUM})", lambda m: f"ដក{self.value(m[1])}"),
            (r"(?<![\d.,])(\d)\*(?!\d)", lambda m: f"{self.count(int(m[1]))}ផ្កាយ"),
            (r"(?<![A-Za-z])x(?!86|64)(\d+)(?!\d)", lambda m: f"គុណ{self.count(int(m[1]))}"),
        ]

    def shorts(self) -> Iterable[Step]:
        return [
            (rf"{SHORT_START}(?:{either(SHORTS)}){SHORT_END}", lambda m: SHORTS.get(m[0]) or SHORTS[m[0].rstrip(".")]),
            (rf"{SHORT_START}(?:{either(KHMER_UNITS)}){SHORT_END}(?!\d)", lambda m: unit_word(m[0])),
            (rf"{SHORT_START}(?<![{LETTERS}])ឧ\.(?![{CONSONANTS}]\.)", const("ឧទាហរណ៍")),
            (
                r"(?<![A-Za-z])(?:Tel|TEL|tel|Phone|phone)(?=\.?\s?[:៖.])\.?|ទូរ\.?(?=\s?[:៖])|ទូរ\.(?=\s?\d)",
                const("ទូរស័ព្ទ"),
            ),
            (
                r"(?<![A-Za-z.&/-])(?:km/h|km|kg|Kg|KG|cm|mm|[μµ]m|[μµ]in|m2|m²|km2|ml|GB|MB|kWh)(?![A-Za-z\d.&/-])",
                lambda m: UNITS[m[0]],
            ),
            (r"(?<![A-Za-z])(?:USD|KHR|US\$)(?![A-Za-z])|(?<![A-Za-z$])\$(?![A-Za-z$\d])|៛", lambda m: MONEY[m[0]]),
        ]

    def lone_signs(self) -> Iterable[Step]:
        number = rf"{SS}(?=[$]?\d)"
        return [
            (r"(?<!%)%(?!%)", const("ភាគរយ")),
            (rf"(?<=[\dA-Za-z²{LETTERS}$៛%)]){SS}=+{SS}(?=[\d${LETTERS}])", const(" ស្មើ ")),
            (rf"(?<=[\d{LETTERS}$៛%a-zA-Z)]){SS}\+{SS}(?=[\d$({LETTERS}])", const(" បូក ")),
            (rf"(?:(?<=[{LETTERS}²]){SS}|(?<=[A-Za-z]) {{1,3}})[x×]{SS}(?=\d)", const(" គុណ ")),
            (r"(?<![^\s(])\+(?=\d)", const("បូក")),
            (r"(?:(?<=ម៉ោង)|(?<=ពិន្ទុ)|(?<=នាក់))/(?=\d)", const("លើ")),
            (rf"(?<=[{LETTERS}])/(?=\d)", const(" ")),
            (rf"(?<=សៅរ៍){S}[-–]{S}(?=(?:ថ្ងៃ)?អាទិត្យ)", const("និង")),
            (rf"(?<=ច័ន្ទ){S}[-–]{S}(?=(?:ថ្ងៃ)?(?:ពុធ|ព្រហ|សុក្រ|សៅរ៍|អាទិត្យ))", const("ដល់")),
            (r"#(?=\d)", const("លេខ")),
            (rf"#(?=[{LETTERS}])", const("ហាស់ថេក ")),
            (f"[~≈]{number}", const("ប្រហែល ")),
            (f"±{number}", const("បូកដក ")),
            (f">{number}", const("ច្រើនជាង ")),
            (rf"<{number}(?!3(?!\d))", const("តិចជាង ")),
            (f"≥{number}", const("ចាប់ពី ")),
            (f"≤{number}", const("មិនលើស ")),
            (rf"(?<=[A-Za-z%$៛]){S}/{S}(?=\d)", const(" ")),
        ]

    def prepare(self, text: str) -> str:
        """The Khmer colon in a time, "11៖30", is a plain one."""
        return re.sub(r"(?<!\d)(\d{1,2})[៖ៈ](?=[0-5]\d(?!\d))", r"\1:", super().prepare(text))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """The places with a space where "five" and "two" would make "seven"."""
        return [
            p._replace(said=f"{p.said} ")
            if p.said.endswith("ប្រាំ") and re.match("មួយ|ពីរ|បី|បួន", text[p.end : p.end + 4])
            else p
            for p in super().joined(text, places)
        ]

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Unicode has the old "ពាន់កោដិ" for ten thousand millions, and no words from a million millions."""
        for size, word in ((10**12, "ទ្រីលាន"), (10**9, "ពាន់លាន")):
            if number >= size:
                rest = number % size
                return self.count(number // size) + word + (self.count(rest) if rest else "")
        return super().count(number, table)

    def spell(self, digits: str) -> str:
        """Digit by digit, with spaces: "ប្រាំ ពីរ" is five two, "ប្រាំពីរ" is seven."""
        return " ".join(self.count(int(d)) for d in digits)

    def groups(self, text: str) -> str:
        """The digits of a telephone number or a code, three or four at a time."""
        if len(text) in {8, 12, 16} and text.isdigit() and text[0] != "0":
            return ", ".join(self.spell(text[i : i + 4]) for i in range(0, len(text), 4))
        out: list[str] = []
        for part in re.findall(r"\d+", text):
            rest = part
            while len(rest) > 5 or (len(rest) == 5 and out):
                out.append(rest[:3])
                rest = rest[3:]
            out.append(rest)
        return ", ".join(self.spell(p) for p in out)

    def value(self, text: str, *, percent: bool = False) -> str:
        whole, decimals, sign = split(text, percent=percent)
        if whole >= 10**15:
            return self.groups(str(whole))
        said = self.count(whole)
        if not decimals or decimals == "00":
            return said
        if len(decimals) == 2 and decimals[0] == "0":
            return f"{said}{sign}{self.count(0)}{self.count(int(decimals))}"
        return said + sign + (self.count(int(decimals)) if len(decimals) < 3 else self.spell(decimals))

    def money(self, number: str, big: str, currency: str) -> str:
        word = MONEY[currency]
        whole, decimals, _ = split(number)
        cents = len(decimals) == 2 or (not whole and len(decimals) == 1)
        if not big and word.startswith("ដុល្លារ") and decimals.strip("0") and cents:
            said = f"{self.count(int(decimals.ljust(2, '0')))}សេន"
            return f"{self.count(whole)}{word} {said}" if whole else said
        return self.value(number) + BIG.get(big, "") + word

    def year(self, text: str) -> str:
        number = int(text)
        return "ឆ្នាំ" + self.count(number if len(text) > 2 else number + (2000 if number < 50 else 1900))

    def day(self, ctx: str, number: int) -> str:
        """The day with "ថ្ងៃទី" in front, as far as it is not written already."""
        found = DAY.search(ctx)
        return ("ថ្ងៃទី" if not found else "" if found["ordinal"] else "ទី") + self.count(number)

    def full_date(self, m: re.Match[str]) -> Said:
        day, month = int(m[1]), int(m[3])
        if month > 12 >= day:
            day, month = month, day
        if not (0 < day < 32 and 0 < month < 13):
            return None
        return f"{self.day(before(m), day)} ខែ{MONTHS[month - 1]} {self.year(m[4])}"

    def iso_date(self, m: re.Match[str]) -> Said:
        month, day = int(m[2]), int(m[3])
        if not (0 < month < 13 and 0 < day < 32):
            return None
        return f"{self.day(before(m), day)} ខែ{MONTHS[month - 1]} {self.year(m[1])}"

    def month_after_word(self, m: re.Match[str]) -> Said:
        return f"{m[1]}{MONTHS[int(m[2]) - 1]} {self.year(m[3])}" if 0 < int(m[2]) < 13 else None

    def day_range(self, m: re.Match[str]) -> Said:
        first, last, month = int(m[1]), int(m[2]), int(m[3])
        if not (0 < first < last < 32 and 0 < month < 13):
            return None
        said = f"{self.day(before(m), first)}ដល់{self.count(last)} ខែ{MONTHS[month - 1]}"
        return f"{said} {self.year(m[4])}" if m[4] else said

    def date_range(self, m: re.Match[str]) -> Said:
        first, month, last, end = (int(m[i]) for i in range(1, 5))
        if not (0 < first < 32 and 0 < last < 32 and 0 < month < 13 and 0 < end < 13):
            return None
        said = f"{self.day(before(m), first)} ខែ{MONTHS[month - 1]} ដល់ថ្ងៃទី{self.count(last)} ខែ{MONTHS[end - 1]}"
        return f"{said} {self.year(m[5])}" if m[5] else said

    def clock(self, hour: str, minute: str | None, second: str | None, mark: str | None) -> str:
        out = self.count(int(hour))
        if minute and int(minute):
            out += f" {self.count(int(minute))}នាទី"
        if second and int(second):
            out += f" {self.count(int(second))}វិនាទី"
        return out + part_of_day(mark, int(hour))

    def time(self, m: re.Match[str]) -> Said:
        hour, minute, second, mark = m.groups()
        ctx, number = before(m), int(hour)
        said_clock = CLOCK.search(ctx)
        if not (minute or mark) and LABEL.search(ctx):
            return None
        if not (said_clock or mark) and re.search(r"\s:|:\s", m[0]):
            return None
        if number > 24 or (not said_clock and minute and not mark):
            if number > 24 or LENGTH.search(ctx):
                if second:
                    return f"{self.count(number)}ម៉ោង {self.count(int(minute))}នាទី {self.count(int(second))}វិនាទី"
                rest = f" {self.count(int(minute))}វិនាទី" if minute and int(minute) else ""
                return f"{self.count(number)}នាទី{rest}"
            if SCORE.search(ctx) and number < 10 and minute[0] == "0":
                return f"{self.count(number)}ទល់នឹង{self.count(int(minute))}"
        if not (minute or mark or said_clock or DAYTIME.match(after(m))) and (
            re.match(S + "/", after(m)) or (LASTS.search(ctx) and number < 13)
        ):
            return f"{self.count(number)}ម៉ោង"
        return ("" if said_clock else "ម៉ោង ") + self.clock(hour, minute, second, mark)

    def dialled(self, m: re.Match[str]) -> Said:
        parts = re.findall(r"[*#]|\d+", m[0])
        return " ".join({"*": "ផ្កាយ", "#": "ហាស់"}.get(p) or self.spell(p) for p in parts)

    def code_groups(self, m: re.Match[str]) -> Said:
        """The number of a meeting or an account in groups, "845 2210 9067", but not "500 000"."""
        if not CODE.search(before(m)) or COUNTED_AFTER.match(after(m)) or re.search(r"[ -]000$|^\d\d?-\d\d?$", m[0]):
            return None
        return self.groups(m[0])

    def dotted_time(self, m: re.Match[str]) -> Said:
        """The time in "ម៉ោង 7.30" and "7.30 ព្រឹក"."""
        said_clock = CLOCK.search(before(m))
        if not (said_clock or DAY_PART.match(after(m)) or AT_TIME.search(before(m))):
            return None
        if int(m[1]) > 24 or int(m[3] or 0) > 24 or COUNTED_AFTER.match(after(m)):
            return None
        start = ("" if said_clock else "ម៉ោង ") + self.clock(m[1], m[2], None, None)
        return f"{start} ដល់ម៉ោង {self.clock(m[3], m[4], None, None)}" if m[3] else start

    def time_range(self, m: re.Match[str]) -> Said:
        g = m.groups()
        if int(g[0]) > 24 or int(g[4]) > 24:
            return None
        start = "" if CLOCK.search(before(m)) else "ម៉ោង "
        return f"{start}{self.clock(*g[:4])} ដល់ម៉ោង {self.clock(*g[4:])}"

    def open_range(self, m: re.Match[str]) -> Said:
        """A length of time in "2-3h", two hours of the day in "7-11h"."""
        if m[4] or m[6] or m[8] or CLOCK.search(before(m)) or DAYTIME.match(after(m)) or int(m[1]) > 5:
            return self.time_range(m)
        return f"{self.count(int(m[1]))}ដល់{self.count(int(m[5]))}ម៉ោង"

    def slash(self, m: re.Match[str]) -> Said:
        first, second, ctx = int(m[1]), int(m[2]), before(m)
        over = f"{self.count(first)}លើ{self.count(second)}"
        half = (m[1], m[2]) == ("1", "2") and not re.search(f"វគ្គ{SS}$", ctx)
        part = "កន្លះ" if half else f"{self.count(first)}ភាគ{self.count(second)}"
        if m[3]:
            return (part if first < second < 11 else over) + unit_word(m[3])
        if any(n[0] == "0" and len(n) > 2 for n in (m[1], m[2])):
            return self.groups(m[0])
        if 1900 <= first < 2100 and second in {first + 1, (first + 1) % 100}:
            return f"{self.count(first)} ដល់{self.count(first + 1)}"
        if (first, second) == (24, 7):
            return "ម្ភៃបួនម៉ោងលើប្រាំពីរថ្ងៃ"
        if first == second == 50:
            return "ហាសិប ហាសិប"
        if first < second and (re.match(f"{SS}នៃ", after(m)) or (second < 11 and PART_OF.match(after(m)))):
            return part
        if re.search(f"(?:ផ្នែក|ភាគ|ទំព័រ){SS}$", ctx):
            return over
        is_date = 0 < first < 32 and 0 < second < 13
        date = f"{self.day(ctx, first)} ខែ{MONTHS[second - 1]}" if is_date else over
        if is_date and DATE_WORD.search(ctx):
            return date
        if RATED.search(ctx) or (second == 10 and first <= 10):
            return over
        if 0 < first < second and m[1][0] != "0" and (second < 11 or (not is_date and second in {12, 15, 16, 20, 100})):
            return part
        return date

    def score_or_range(self, m: re.Match[str]) -> Said:
        low, high = int(m[1]), int(m[2])
        first, second = self.count(low), self.count(high)
        if len(m[1]) == len(m[2]) == 3 and re.search("[A-Za-z] $", before(m)):
            return f"{first} {second}"
        if m[1][0] == m[2][0] == "0" and len(m[1]) > 1:
            return f"{first}ដល់{second}"
        if (
            low < 30
            and high < 30
            and not COUNTED_AFTER.match(after(m))
            and (low > high or SCORE.search(before(m)) or SETS.search(before(m)) or self.beside_a_score(m))
        ):
            return f"{first}ទល់នឹង{second}"
        if len(m[1]) == len(m[2]) == 4:
            return f"{first} ដល់{second}"
        if len(m[1]) == 4 and len(m[2]) == 2 and 1900 < low < 2100:
            return f"{first} ដល់{self.count(low // 100 * 100 + high)}"
        return f"{first}ដល់{second}" if low < high else None

    def beside_a_score(self, m: re.Match[str]) -> bool:
        ahead_of, behind = re.search(r"[\d–-]{3,5}[,;] ?$", before(m)), re.match(r"[,;] ?[\d–-]{3,5}", after(m))
        pairs = [NEXT_SET.search(near[0]) for near in (ahead_of, behind) if near]
        return any(pair and int(pair[2]) < int(pair[1]) < 30 for pair in pairs)

    def big_range(self, m: re.Match[str]) -> Said:
        """Ranges such as "25,000 - 30,000" and "1.5-2.5"; long numbers without a sign in them are parts of a code."""
        numbers = [split(n) for n in m.groups()]
        if m[0].count(".") + m[0].count(",") == 0 or (numbers[0][0], numbers[0][1]) >= (numbers[1][0], numbers[1][1]):
            return None
        return f"{self.value(m[1])}ដល់{self.value(m[2])}"

    def amount(self, m: re.Match[str]) -> Said:
        """[minus] number [- number] [big] [unit or money], with the sign of money before or after."""
        currency = m["money_before"] or m["money_after"]
        first, second, big, unit = m["first"], m["second"], m["big"] or "", m["unit"]
        if not (currency or big or unit):
            return None
        label = LABEL.search(before(m))
        if unit in {"T", "V", "W", "L", "l", "g", "m", "h", "s", "t"} and label:
            return None
        if unit in {"T", "t", "s", "v", "V", "W", "w", "L", "l", "g", "m"} and re.match("-|/[A-Z]", after(m)):
            return None
        if unit == "h" and split(first)[0] >= 100:
            return None
        if unit in {"T", "t", "s", "m", "v", "V"} and re.search("[A-Za-z]- ?$", before(m)):
            return None
        if unit in {"T", "t"} and not LOAD.search(before(m)):
            return None
        if big in {"k", "K", "M", "B"} and (label or (big == "B" and not currency)):
            return None
        if (
            big == "K"
            and not currency
            and first in {"4", "8"}
            and not re.search("(?:តម្លៃ|ថ្លៃ|លក់)[^។\n]{0,8}$", before(m))
        ):
            return None
        # A marathon is no forty-two thousand kilometres.
        percent = first in {"42.195", "21.097"} or (bool(unit) and unit[0] in "%°º℃℉")
        said = ""
        if second:
            between = m["first_unit"] or ""
            said = f"{self.value(first, percent=percent)}{MONEY.get(between) or (between and unit_word(between))}ដល់"
        if currency:
            said += self.money(second or first, big, currency)
        else:
            said += self.value(second or first, percent=percent) + BIG.get(big, "") + (unit_word(unit) if unit else "")
        if m["plus"]:
            said = f"ជាង{said}"
        return f"ដក{said}" if m["minus"] and not CHEAPER.search(before(m)) else said

    def row(self, m: re.Match[str]) -> Said:
        numbers = [int(n) for n in m[0].split()]
        if all(b - a == 1 for a, b in pairwise(numbers)) or LABEL.search(before(m)):
            return ", ".join(self.count(n) for n in numbers)
        return None

    def two_or_three(self, m: re.Match[str]) -> Said:
        first, second = int(m[1]), int(m[2])
        return f"{self.count(first)} {self.count(second)}" if second == first + 1 else None

    def size(self, m: re.Match[str]) -> Said:
        parts = re.split(f"{SS}[xX×*]{SS}", m["sizes"])
        return "គុណ".join(self.value(p) for p in parts) + (unit_word(m["unit"]) if m["unit"] else "")

    def sum(self, m: re.Match[str]) -> Said:
        def part(p: re.Match[str]) -> str:
            return (self.value(p[1]) if p[1][0].isdigit() else SIGNS.get(p[1], p[1])) + " "

        return re.sub(rf"{SS}({NUM}|[^\d\s]){SS}", part, m[0]).strip()

    def roman(self, m: re.Match[str]) -> Said:
        number = from_roman(m[1])
        if roman(number) != m[1]:
            return None
        if found := ROMAN_WORD.search(before(m)):
            return ("" if found["ordinal"] or found["plain"] else "ទី") + self.count(number)
        return (
            self.count(number) if len(m[1]) > 1 and number < 22 and m[1] not in {"IV", "VI", "IX", "XI", "XX"} else None
        )

    def code(self, m: re.Match[str]) -> Said:
        letters, digits, tail = m.groups()
        spelled = len(digits) > 4 or (digits[0] == "0" and len(digits) > 1)
        spelled = spelled or (len(digits) == 4 and digits[:2] not in {"19", "20"})
        number = self.groups(digits) if spelled else self.count(int(digits))
        return f"{letters} {number} {tail}".rstrip()

    def room(self, m: re.Match[str]) -> Said:
        if COUNTED_AFTER.match(after(m)) or re.search(
            rf"\d{SS}$|(?:មាន|ចំនួន|ជាង){SS}$", ahead(m.string, m.start(1) - 6)
        ):
            return None
        return m[1] + (self.spell(m[2]) if int(m[2]) % 100 else self.count(int(m[2])))

    def inches(self, m: re.Match[str]) -> Said:
        """The sign after "32" stands for inches unless it closes a quotation."""
        return None if re.search('["“”]', before(m)) or LABEL.search(before(m)) else f"{self.value(m[1])}អ៊ីញ"

    def decade(self, m: re.Match[str]) -> Said:
        """The years in "80s" and "1990s"."""
        if re.search(f"(?:ទសវត្សរ៍|ទសវត្ស|ឆ្នាំ)(?:ទី)?{SS}$", before(m)):
            return self.count(int(m[1]))
        if len(m[1]) == 2 and (int(m[1]) < 50 or LASTS.search(before(m))):
            return None
        return ("ទសវត្សរ៍ឆ្នាំ" if len(m[1]) == 4 else "ទសវត្សរ៍ទី") + self.count(int(m[1]))

    def mixed(self, m: re.Match[str]) -> Said:
        if m[2].lower() in {"st", "nd", "rd", "th"}:
            return ("" if before(m).endswith("ទី") else "ទី") + self.count(int(m[1]))
        if m[2] in {"x", "X"} and not re.search("[A-Za-z] $", before(m)):
            return self.count(int(m[1])) + "ដង"
        return " ".join(self.count(int(p)) if p.isdigit() else p for p in re.findall(r"\d+|[A-Za-z]+", m[0]))

    def plain(self, m: re.Match[str]) -> Said:
        text, ctx = m[0], before(m)
        if not text.isdigit() or len(text) < 3:
            return self.value(text)
        counted = COUNTED_AFTER.match(after(m))
        if (len(text) > 8 and len(text.rstrip("0")) > 6 and not counted) or (
            len(text) > 12 and len(text.rstrip("0")) > 4
        ):
            return self.groups(text)
        if text[0] == "0" or (CODE.search(ctx) and not counted):
            return self.groups(text)
        if len(text) < 5 and not counted:
            call = CALL.search(ctx)
            if call and call["sure"] and text[0] == "1" and not PLACE.search(ctx):
                return self.spell(text)
            if re.search(r"\d{6,}[^\d។]{0,6}$", ctx):
                return self.spell(text)
        return self.value(text)

    def per(self, m: re.Match[str]) -> Said:
        if not COUNTED.search(before(m)):
            return None
        if m[1] in {"ខែ", "ឆ្នាំ"} and re.match(f"{SS}(?:\\d|{MONTH})", after(m)):
            return f" {m[1]}"
        return "ក្នុងមួយ" + (PER.get(m[1]) or unit_word(m[1]))
