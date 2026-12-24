"""Dutch: nouns after a number are written out, so only halves, ordinals and joined words bend. All is read here."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, ONE, PER_WHAT, MONEY, BIG = DATA["units"], DATA["one"], DATA["per"], DATA["money"], DATA["big"]
MONTHS, DAYS, SHORTS, TITLES, NAMES = DATA["months"], DATA["days"], DATA["shorts"], DATA["titles"], DATA["names"]
NUMBERED, BOOKS, NEAR, ENDS, HET = DATA["numbered"], DATA["books"], DATA["near"], set(DATA["ends"]), set(DATA["het"])
# A careless hand leaves out the last stop: "o.a", "i.v.m".
DOTTED = DATA["dotted"] | {
    form.removesuffix("."): said for form, said in DATA["dotted"].items() if re.fullmatch(r"(?:\w\.){2,}", form)
}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def capitals(words: Iterable[str]) -> set[str]:
    """The words, and the same with a capital in front."""
    return {form for word in words for form in (word, word[0].upper() + word[1:])}


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


# "1.250.000,50", "12 500", "1,250.99", "1,250,000", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?![\d-]| \d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3})+(?:\.\d{1,2}(?!\d)|(?<=,\d{3},\d{3})(?!\d))|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/:-])", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—]\s?"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³])"
MONEYS = "(?:" + longest_first(MONEY) + ")"
# "Voorbeeld€15.99": a sign needs no space before it, and "EUR" does.
BEFORE_MONEY = r"(?:(?<![\w/])|(?=[€$£]))"
# "25 euro 2 stuks": the word never stands before its number.
SIGNS = "(?:" + longest_first(name for name in MONEY if not name.isalpha() or not name.islower()) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_]|\.\w)"
PER = r"(?:\s?p?/\s?(100 ?(?:km|g|ml)|[^\W\d_]+[23²³]?)(?!\w))?"
FULL_MONTHS = [name for name in MONTHS if len(name) > 4 or name in {"mei", "juni", "juli"}]
MONTH = rf"(?i:{longest_first(MONTHS)})(?!\w)"
DAY = rf"(?i:{longest_first(DAYS)})"
HOUR = r"(?:uur|u\.(?=\s?(?:[-–—,;:)]|[a-z\d]))|u|h)(?!\w)"
SHORT_DAY = r"(?:[Mm]a|[Dd]i|[Ww]o|[Dd]o|[Vv]r|[Zz]a|[Zz]o)"
QUARTERS = {"00", "15", "30", "45"}
LENGTHS = {"m", "cm", "mm", "dm", "km", "inch", "ft", "px", '"', "”", "″", "Cm", "CM", "MM", "mtr"}
CLOCK = after_word("clock", r"[ :]*$")
DAY_NEAR = after_word("day", r"[ :,(]*$")
WEEKDAY = re.compile(rf"(?<!\w){DAY}\.?,? $")
# "Trein 17.42", "die van 18.12": a point is one of the clock when the words around are about a time.
TIMELY = after_word("timely", r"(?!\w)|\d:[0-5]\d|\d ?u(?:ur)?(?!\w)|\bom \d|[a-z](?:avond|middag|tijd)(?!\w)")
TIME_JOINT = re.compile(
    rf"(?i)(?:(?<!\w)(?:{longest_first(NEAR['time_joint'] + NEAR['timely'])}|\w*(?:dag|avond|middag|tijd))[ :]*"
    r"|[(,;/–-] ?|^\s*|\n)$"
)
# "10 km gelopen in 58:32".
RUN = after_word(
    "run", r"(?!\w)[^.!?\n]{0,40}(?<!\w)(?:(?:in|onder|tijd|pr|record|was|is|naar|van)[ :]*|(?:km|k|m|meter): )$"
)
POINTED = after_word("room", r" $")
# "Voor 12.50 gekocht" is a price.
PRICED = re.compile(rf"(?i){'|'.join(NEAR['priced'])}|[€$£]")
TECH = after_word("tech", r"(?!\w)[^.!?\n]{0,30}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,60}$")
SETS = re.compile(r"\d+-\d+(?:,| en)? $")
CODE = re.compile(
    after_word("code", r"(?:\s(?:is|nr|nummer|van|naar))?[^\w\n]{0,4}$").pattern
    + r"|(?<!huis)(?<!kamer)(?<!volg)(?<!rug)(?<=[a-z]{3})\.?(?:nr|nummer)s?[.: ]*$"
)
# "Pincode van het kastje is 3906".
DOOR = re.compile(r"(?i)(?<!\w)(?:pin|toegangs|deur)?code (?:van|voor|op) [a-z ]{2,25}(?:\bis|:)? ?$")
HELP = re.compile(
    after_word("help", r"[^\w\n]{0,3}$").pattern + r"|(?<!\w)(?:bel|belt|bellen|gebeld|belde)(?!\w)[^.!?\d\n]{0,40}$"
)
SCALE = re.compile(r"(?i)(?:schaal|verhouding|ratio|kans)[^.!?\n]{0,15}$")
RATED = after_word("rated", r"(?!\w)[^.!?\n]{0,25}$")
PRICE = re.compile(
    r"(?i)(?:(?<!\w)(?:nu|nu voor|kost|kosten|slechts|voor maar)|prijs(?: is)?)[: ]{1,2}$"
    r"|(?:nu|prijs:?) \d+[.,]\d\d of $"
)
PRESSURE = after_word("pressure", r"(?!\w)[^.!?\n]{0,25}$")
POSTCODE = after_word("postcode", r"(?:\W+\d{4})*(?:\W+en)?\W+$")
ROMAN_NEAR = re.compile(after_word("roman", r"\.? $").pattern + rf"|(?<!\w)(?:{longest_first(NUMBERED)}) ?$")
KING = after_word("kings", r" $")
ROYAL = after_word("royal", r" (?:[A-Z]\w+ ){1,2}$")
TV = re.compile(rf"\W*(?:{longest_first(NEAR['letter4k'])})", re.IGNORECASE)
NEAR_DAY = after_word("near_day", " $")
YEAR_NEAR = re.compile(
    r"(?i)(?:(?<!\w)(?:jaren|in|van|uit|sinds|tot|vanaf|voor|na|bj\.|bouwjaar|zomer|winter|lente|herfst|voorjaar|najaar|seizoen|anno"
    rf"|eind|begin|of|en|{longest_first(MONTHS)})\.? |\d\s?[-–/]\s?)$"
)
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})"
SPACED = longest_first(set(DATA["glued"]) - {"sterren", "gangen"})
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
DECADES = DATA["decades"]
SUMS = (
    dict.fromkeys("-−–", "min")
    | dict.fromkeys("xX×*", "keer")
    | dict.fromkeys("÷/:", "gedeeld door")
    | {"+": "plus", "=": "is", ">": "is groter dan", "<": "is kleiner dan", "≥": "minstens", "≤": "hoogstens"}
)
# "2/3 dagen" are two or three days, "2/3 deel" is a part.
SOME = re.compile(r" (?:dagen|weken|maanden|jaar|uur|personen|pers|keer|mensen|stuks|minuten|nachten)(?!\w)")
AFTER_SCORE = re.compile(
    r"\s*(?:$|[.,;:!?)\n]|(?:tegen|op|voor|winst|verlies|zege|gewonnen|verloren|achter|en|na)(?!\w))"
)
AFTER_MONEY, STREETS, STEMS, IN_GROUPS = DATA["after_money"], DATA["streets"], DATA["stems"], DATA["in_groups"]
COUNTRY = r"(1|7|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|[2-9]\d\d)"
# Towns whose telephone numbers start with three digits. All others have four.
SHORT_AREA = re.compile(r"06|04[6-9]\d|0(?:1[0135]|2[0346]|3[03568]|4[0356]|5[03589]|7\d|8[4578]|9[01])|0\d{3}")
VERSIONED = r"(?i:versie|v|v\.|ios|android|windows|macos|python|php|bluetooth|usb|wifi|paragraaf|firmware|wordpress)"
NEXT_NAME = rf"(?=[A-Z]|en m(?:evr|w)|(?:van|de|den|der|ter|ten|te|{longest_first(TITLES)})[ .])"
# Nouns with "de": "max. lengte" is "maximale lengte", but "max. gewicht" is "maximaal gewicht".
DE_NOUN = (
    r" ?(?i:\w*(?:lengte|breedte|hoogte|diepte|grootte|dikte|heid|leeftijd|tijd|duur|prijs|slag|waarde|temperatuur|temp"
    r"|score|druk|kracht|belasting|spanning|bezetting|capaciteit|afstand|opbrengst|omvang|diameter|periode|leeftijden|prijzen))(?!\w)"
)
HET_NOUN = r" ?(?i:\w*(?:gewicht|aantal|vermogen|bedrag|verbruik|formaat|toerental|budget|inkomen))(?!\w)"
EXTRA_NOUN = (
    r" (?:[a-z]+e )?(?i:\w*(?:kosten|taxen|heffingen?|schades?|opmerkingen|wijzigingen|problemen|klachten|fouten"
    r"|toeslagen?|aanpassingen|bijwerkingen|vergoeding|afwijkingen|allergie(?:ën)?|wensen|gebreken|reparaties?|korting))(?!\w)"
)
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
IK = "heb|ben|ga|wil|zal|kan|weet|had|was|moet|kom|vind|zie|denk|hoop|hou|zou|snap|mag|voel|doe"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 40]


def like(written: str, said: str) -> str:
    return said[0].upper() + said[1:] if written[0].isupper() else said


def split(written: str) -> tuple[str, str]:
    """The whole part and the decimals of a number, with the signs of the Netherlands or of England."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+\.\d+|[1-9]\d{0,2}(?:,\d{3}){2,}|[1-9]\d{0,2},000", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(".", ",").partition(",")
    return whole, decimals


def value(written: str) -> float:
    whole, decimals = split(written)
    return float(f"{whole}.{decimals or 0}")


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def with_stop(m: re.Match[str], said: str) -> str:
    """A short form at the end of a sentence leaves its stop to the sentence."""
    ends = m[0].endswith(".") and re.match(r"\s*(?:$|\n)|\s+[^\W\d_a-z]", after(m))
    return f"{said}." if ends else said


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._money_steps()
        yield from self._weekdays()
        yield from self._dates()
        yield from self._times()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one, and so do "ca. 14": the stop of a short form ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else ""
            if last and (not gap or (gap == " " and text[last.end - 1] == "." and last.said[-1:] != ".")):
                out[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        yield r"(?<![\w@])[@#][^\W\d][\w.]*\w", lambda m: m[0]
        yield (
            r"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:nl|be|com|net|org|eu|nu|info|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)(?!\w)(?:/\S*[^\s.,;:!?)])?",
            lambda m: m[0],
        )
        yield rf"(?<![\w/.-])({longest_first(NAMES)})(?![\w/]| (?:tot|t/m|en|-) \d)", lambda m: NAMES[m[1]]
        yield r"(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "5.2. Inleiding" at the start of a line is a section, and "Wilson, WY 83014" a place in America.
        yield (
            r"(?:(?<![^\n])|(?<=^[-*•] )|(?<=\n[-*•] ))((?:1[0-2]|\d)(?:\.[1-9]\d?)+)\.(?= +[A-Z])",
            lambda m: f"{self._points(m[1])}.",
        )
        yield rf"(?<=, )({STATE}) (\d{{5}})(?![\w-]|[.,]\d)", lambda m: f"{m[1]} {self._spell(m[2])}"
        yield (
            (
                rf"(?<!\w)((?:[1-3] )?)({longest_first(BOOKS)})\.? (\d{{1,3}}) ?: ?(\d{{1,3}})"
                rf"(?:{DASH}(\d{{1,3}}))?(?![\da-z])"
            ),
            lambda m: (
                (f"{self._say(m[1])} " if m[1] else "")
                + f"{BOOKS[m[2]]} {self._say(m[3])} vers {self._say(m[4])}"
                + (f" tot {self._say(m[5])}" if m[5] else "")
            ),
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "sterretje", "#": "hekje"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            r"(?<!\w)([A-Z]{2})(\d\d) ?((?:[A-Z]{4} ?)?)((?:\d{2,4} ?){2,7}\d{1,4})(?!\w)",
            lambda m: f"{m[1]} {self._spell(m[2])}, {m[3].strip()} {self._groups(m[4])}".replace(",  ", ", "),
        )
        yield (
            rf"(?<![\w.,/+])(?:\+ ?|\(\+|00){COUNTRY}\)?[ .-]?(?:\(0\) ?)?(\d(?:[ ./-]?\d){{6,11}})(?!\w)",
            lambda m: f"plus {self._spell(m[1])}, {self._phone('0' + m[2], abroad=True)}",
        )
        yield r"(?<![\w.,/-])\(?0\d{1,3}\)?(?:\s?[/.-]\s?|\s)?\d(?:[ .-]?\d){4,7}(?!\w|[.,/-]\d)", self._national
        yield r"(?<![\w.,/-])0[89]00[ -]?\d{4}(?!\w)", lambda m: self._groups(f"{m[0][:4]} {m[0][-4:]}")
        yield r"(?<![\w.,/-])14[ -](0\d\d\d?)(?!\w|[.,]\d)", lambda m: f"veertien {self._spell(m[1])}"
        yield (
            START + r"\d{2,4}(?:[ -]\d{2,4}){2,}" + END,
            lambda m: self._groups(m[0]) if CODE.search(before(m)) else None,
        )

    def _money_steps(self) -> Iterable[Step]:
        amount = rf"({N})(?:,[-–—=]{{1,2}})?(?:\s?({BIGS}))?"
        yield (
            (
                rf"{BEFORE_MONEY}({SIGNS})\s?({N})(?:,[-–—=]{{1,2}})?(?:\s?({BIGS}))?(?:({DASH})|\s(à|a|tot|en|of)\s)"
                rf"(?:{SIGNS})\s?{amount}{PER}"
            ),
            self._money_range,
        )
        yield (
            rf"{BEFORE_MONEY}({SIGNS})\s?({N})()(?:({DASH})|\s(à|a|tot)\s)({N})(?:\s?({BIGS}))?{PER}(?!\d|[.,]\d)",
            self._money_range,
        )
        yield (
            rf"{BEFORE_MONEY}(?:(?<!\w)([-−–+]\s?))?({SIGNS})\s?([-−–](?=\d))?{amount}{PER}",
            lambda m: (
                ("plus " if m[1] and m[1][0] == "+" else "min " if m[1] or m[3] else "")
                + self._money(m[4], m[2], m[5])
                + self._per(m[6])
            ),
        )
        yield START + r"(\d+) euro (\d\d)(?!\w|[.,]\d|,-)", lambda m: self._money(f"{m[1]},{m[2]}", "euro")
        yield rf"{START}{amount}\s?({MONEYS})(?!\w){PER}", lambda m: self._money(m[1], m[3], m[2]) + self._per(m[4])
        yield START + r"((?:\d{1,3}\.)?\d{1,3}),(?:-{1,2}|–|—|=)(?!\w)", lambda m: f"{self._number(m[1])} euro"
        yield (
            rf"(?<=[\w-])\s({longest_first(AFTER_MONEY)})(?!\w)",
            lambda m: (
                f" per {AFTER_MONEY[m[1]]}"
                if re.search(rf"{MONEYS}\s?[\d.,-]+(?: bruto| netto| kale huur)?$|\d {MONEYS}$|,-$", before(m))
                else None
            ),
        )
        yield r"(?<![\w€])€(?!\s?[\d€])", lambda _: "euro"

    def _weekdays(self) -> Iterable[Step]:
        """Short names of days. "Ma", "do" and "zo" are words too, so what stands around them decides."""
        between = r"\.?(?: ?[,/&+] ?| (?:en|of|tot|t/m|en/of) |, (?:en|of) )"
        yield (
            rf"(?<![\w.'’/-]){SHORT_DAY}(?:{between}{SHORT_DAY}(?![\w'’]))+(?:\.(?= [a-z\d]))?",
            self._day_list,
        )
        yield (
            rf"(?<![\w.'’-])({SHORT_DAY})\.? ?(ochtend|middag|avond|nacht|morgen)(?!\w)",
            lambda m: None if m[1].lower() == "zo" and m[2] == "morgen" else self._day(m[1]) + m[2],
        )
        yield (
            rf"(?<![\w.'’-])({SHORT_DAY})\.?(?= (?:a\.s|j\.?l\.|aanstaande|(?:om|van|vanaf|tussen|rond|tot|na) \d))",
            lambda m: None if m[1].lower() == "zo" and not re.match(r" [aj]", after(m)) else self._day(m[1]),
        )
        yield (
            rf"(?<![\w.'’-])({SHORT_DAY})\.?:? (?=(?:gesloten|dicht|vrij)(?!\w))",
            lambda m: f"{self._day(m[1])} " if re.search(r"(?:[,;|/(]\s?|^\s*|\n)$", before(m)) else None,
        )
        yield (
            rf"(?<!\w)((?i:{longest_first(NEAR['before_day'])}) )({SHORT_DAY})\.?(?![\w'’-]|\.\w| ['’]?n(?!\w)| een )",
            self._named_day,
        )
        yield (
            r"(?<=[a-z] )(di|wo|vr|za)(?![\w.'’-]*\w| (?:jou|je|mij|me|de|het|een|mn|die|dat|hem|haar|ons)(?!\w))",
            lambda m: DAYS[m[1]] if NEAR_DAY.search(before(m)) else None,
        )
        yield (
            rf"(?:(?<![^\n])|(?<=[.!?,] ))([Dd]i|[Ww]o|[Vv]r|[Zz]a|[Dd]o) (?=(?:{longest_first(NEAR['after_day'])}) )",
            lambda m: f"{self._day(m[1])} ",
        )
        yield r"(?<=[a-z] )(di|wo|vr|za)(?=\s?[?!]| (?:vrij|thuis|niet|wel|weer|werken)(?!\w))", lambda m: DAYS[m[1]]

    def _dates(self) -> Iterable[Step]:
        year = r"(?:\s?-?\s?((?:1\d|20)\d\d(?![\w%]|[.,]\d)|['’]\d\d(?!\w))"
        year += r"|-(\d\d)(?![\w-]|[:.%/,]\d)| (\d\d)(?![\w:.%/,-]| ?[A-Za-z€]))?"
        yield (
            rf"(?<![\w-])({DAY}){DASH}({DAY})(?![\w-])",
            lambda m: self._to_day(m) if m[1].lower() not in {"do", "zo"} or m[2].lower() in DAYS else None,
        )
        yield rf"(?<![\w-])({DAY})\.? ?t/m ?({DAY})(?![\w-])(?:\.(?= [a-z\d]))?", self._to_day
        yield (
            rf"(?<!\w)({MONTH}){DASH}({MONTH})",
            lambda m: f"{self._month(m[1])} tot en met {self._month(m[2])}",
        )
        yield (
            rf"(?<![\w-])({SHORT_DAY})\.?(:?),? ?(?=\d{{1,2}}(?:[-/]\d|[:.]\d\d|e? ?{MONTH}))",
            lambda m: f"{self._day(m[1])}{m[2]} ",
        )
        # Two whole dates with a dash between them.
        yield (
            r"(?:(?<=\d{4})|(?<=[-/.]\d\d))\s?[-–—]\s?(?=\d{1,2}([-/.])\d{1,2}\1(?:\d{4}|\d\d)(?!\d))",
            lambda m: " tot en met " if re.search(r"\d{1,2}([-/.])\d{1,2}\1\d{2,4}$", before(m)) else None,
        )
        yield (
            START
            + r"(\d{1,2})(?:([/-])(\d{1,2}))?\s?(?:t/m|[–—]| - )\s?(\d{1,2})([/-])(\d{1,2})(?:\5(\d{4}|\d\d))?"
            + END,
            self._date_range,
        )
        # Web pages glue a date to the word before it.
        glued = rf"(?:{START}|(?<=[a-z]{{2}}))"
        yield (
            glued + r"(\d{1,2})( ?[/.-] ?)(\d{1,2})\2['’]?(\d{4}|\d\d)" + END,
            lambda m: (
                None if m[2] == "." and len(m[4]) == 2 and RUN.search(before(m)) else self._date(m[1], m[3], m[4])
            ),
        )
        yield glued + r"(\d{4})([/.-])(\d{1,2})\2(\d{1,2})(?!\d|[.,/-]\d)", lambda m: self._date(m[4], m[3], m[1])
        yield (
            (
                rf"(?<![\w.,/:])(?<!\d-)(\d{{1,2}})(?:e|ste|de)?(?:(\s?/\s?|{DASH}|\s?t/m\s?)(\d{{1,2}})(?:e|ste|de)?)?"
                rf"[ -]?({MONTH})(\.)?{year}"
            ),
            self._named_date,
        )
        yield (
            rf"(?<!\w)({longest_first(set(MONTHS) - set(FULL_MONTHS))})\.? (?=(?:19|20)\d\d(?!\w)|['’]\d\d)",
            lambda m: f"{self._month(m[1])} ",
        )
        yield (
            rf"(?<![\w-])({MONTH})-(\d\d)(?![\w-]|[.:,/]\d)",
            lambda m: f"{self._month(m[1])} {self._year(m[2])}",
        )
        yield (
            rf"(?<!\w)({MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?, ((?:19|20)\d\d)(?!\w|[.,]\d)",
            lambda m: self._date(m[2], str(MONTHS[m[1].lower()]), m[3]),
        )
        # "Op 27.12", "vanaf 1.7. open", "31.12: gesloten".
        yield (
            (
                r"(?:(?<![^\n])|(?<=\b[Oo]p )|(?<=\b[Vv]anaf )|(?<=\b[Tt]ot )|(?<=\b[Ss]inds ))"
                r"(\d{1,2})\.(\d{1,2})(?:(\.)(?= [a-z])|(?=:? [a-z(]|:?$))(?! (?:procent|miljoen|miljard|punten|euro))"
            ),
            lambda m: (
                self._date(m[1], m[2]) if (m[3] and before(m).strip()) or (int(m[1]) > 24 and len(m[2]) == 2) else None
            ),
        )
        yield (
            r"(?<!\w)(in|eind|begin|sinds|half|medio|vanaf|tot) (jan|febr?|mrt|apr|jun|jul|aug|sept?|okt|nov|dec)\b\.?",
            lambda m: with_stop(m, f"{m[1]} {self._month(m[2])}"),
        )
        yield (
            START + r"(0[1-9]|1[0-2])[/-]((?:19|20)\d\d)" + END,
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?i)(?:nr\.?|nummer|zaak|besluit) $", before(m))
                else f"{self.language.months[int(m[1]) - 1]} {self._say(m[2])}"
            ),
        )
        yield START + r"((?:1\d|20)\d\d)/((?:19|20)?\d\d)" + END, lambda m: f"{self._say(m[1])} {self._two(m[2])}"
        yield (
            r"(?<!\w)['’‘](\d0)[-\s]?er(?= jaren)|(?<![\w.,])(\d0)[-\s]?er(?= jaren)",
            lambda m: f"{self._say(m[1] or m[2])}er",
        )
        yield (
            r"(?<!\w)['’‘]?(?:(19)|20)?([2-9]0)['’]?s(?!\w)",
            lambda m: f"jaren {self._say(m[2])}" if m[1] else DECADES[m[2]],
        )
        yield (
            r"(?<!\w)(?:['’‘](\d\d)|(\d{4}))(\s?[-–/]\s?)['’‘](\d\d)(?![\w'’%]|[.,]\d)",
            lambda m: f"{self._two(m[1] or m[2])}{' ' if '/' in m[3] else ' tot '}{self._two(m[4])}",
        )
        yield (
            r"(?<!\w)['’‘](\d\d)(?![\w'’%]|[.,]\d)",
            lambda m: self._year(m[1]) if YEAR_NEAR.search(before(m)) else None,
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,2}):([0-5]\d):([0-5]\d)(?:\s?(?:uur|u)(?!\w))?(?![\d:])",
            lambda m: f"{self._say(m[1])} uur, {self._counted(m[2], 'minuten')} en {self._counted(m[3], 'seconden')}",
        )
        # "1.53,28" of a skater, "4:05.3", "5:30/km".
        yield (
            START + r"(\d{1,2})[.:]([0-5]\d)([.,])(\d{1,3})(?!\w|[.,:]\d)",
            lambda m: (
                f"{self._say(m[1])} uur, {self._counted(m[2], 'minuten')} en {self._counted(m[4], 'seconden')}"
                if m[3] == "." and re.search(r"(?i)marathon|triatlon", before(m) + after(m))
                else f"{self._counted(m[1], 'minuten')} {self._two(m[2])} {self._two(m[4])}"
                if ":" in m[0] or (m[3] == "," and len(m[4]) < 3) or RUN.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,2}):([0-5]\d)\s?(?:min\.?)?/km(?!\w)",
            lambda m: f"{self._minutes(m[1], m[2])} per kilometer",
        )
        yield (
            START + r"(\d{1,3}):([0-5]\d)(?![\d:]|[.,]\d|\s?(?:uur|u|h|min\.?|minuten)(?!\w))",
            lambda m: self._minutes(m[1], m[2]) if int(m[1]) > 24 or RUN.search(before(m)) else None,
        )
        yield (
            START + r"([01]\d|2[0-3])([0-5]\d)\s?(?:uur|u|h)(?!\w)",
            lambda m: self._clock(m[1], m[2]) if m[1][0] == "0" or CLOCK.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3})[:.]([0-5]\d)\s?(?:min\.?|minuten|minuut)(?!\w)",
            lambda m: f"{self._counted(m[1], 'minuten')} {self._say(m[2])}",
        )
        time = r"(\d{1,2})(?:([:.,uh])([0-5]\d)(?!\d))?"
        yield (
            (
                rf"{START}{time}(?:\s?{HOUR})?({DASH}|\s?t/m\s?|\s(?:tot(?: en met)?|en|of|à|a)\s){time}"
                rf"(?:\s?({HOUR}))?(?![\d:%]|[.,]\d|[^\W_])"
            ),
            self._time_range,
        )
        yield START + r"([01]?\d|2[0-4])\s?[uh]\s?([0-5]\d)(?!\w)", lambda m: self._clock(m[1], m[2])
        yield START + rf"([01]?\d|2[0-4])([:.,])([0-5]\d)(?:\s?({HOUR}))?(?![\d:%]|[.,]\d|[^\W_])", self._time
        yield (
            r"(?<=\d) ?u(?:(?= (?:p/|p\.w|per ))|/w(?:k|eek)?(?!\w))",
            lambda m: " uur per week" if "/" in m[0] else " uur",
        )
        yield START + r"(\d{1,3})u(?:\.(?=\s?[-–a-z\d,)]))?(?!\w)", lambda m: f"{self._say(m[1])} uur"
        yield (
            START + r"(\d{1,2}) u(?:\.(?=\s?[a-z,)])|(?!\w))",
            lambda m: (
                f"{self._say(m[1])} uur"
                if re.search(r"(?i)(?<!\w)(?:om|tot|vanaf|rond|tegen|tussen|voor|na|\d+(?: u)?) (?:- )?$", before(m))
                or re.match(r" ['’]s ", after(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ordinals and what grows together with a number."""
        yield (
            START + r"1/(\d)e?[ -]?(finales?)(?!\w)",
            lambda m: f"kwart{m[2]}" if m[1] == "4" else f"{self._ordinal(m[1])} {m[2]}",
        )
        yield (
            START + r"(\d+)[/](\d+)\s?(?:de|e|ste)(?!\w)",
            lambda m: f"{self._say(m[1])} {self._ordinal(m[2])}",
        )
        yield (
            START + r"(?:(\d+)[ -])?(\d)/([23458])" + END,
            lambda m: self._mixed(m, m[1], int(m[2]), int(m[3])) if m[1] and m[2] < m[3] else None,
        )
        yield START + r"(\d+)? ?([½¼¾⅓⅔⅛])", lambda m: self._mixed(m, m[1], *FRACTION_SIGNS[m[2]])
        yield START + r"(\d{1,3}) ?/ ?(\d{1,3})" + END, self._slash
        yield START + r"(\d[.,]\d)/(5|10)" + END, lambda m: f"{self._number(m[1])} van de {self._say(m[2])}"
        yield (
            START + r"(\d{1,3})(?::| : )(\d{1,3}(?:\.\d{3})*|\d+)(?![\d:]|[.,-]\d)",
            lambda m: (
                None
                if re.match(r"\s?=", after(m))
                else self._say(m[1])
                + (" " if re.search(r"(?i)art(?:ikel|\.) $", before(m)) or SCORE.search(before(m)) else " op ")
                + self._say(m[2].replace(".", ""))
            ),
        )
        yield (
            rf"(?<![\w.,/:])(\d{{1,4}})(?:-|(?= ?(?:{SPACED})(?!\w)) ?)({longest_first(DATA['glued'])})(?!\w)",
            lambda m: self._grown(m[1], m[2]),
        )
        yield (
            r"(?<![\w.,:])(\d{1,3}(?:\.\d{3})+|\d+)(?:['’]?(?:e|de|ste)| ste)(?!\w|['’]\w)",
            lambda m: self._ordinal(m[1].replace(".", "")),
        )
        yield r"(?<=\de )min\.?(?!\w)", lambda m: with_stop(m, "minuut")
        yield rf"(?<![\w.-])({ROMAN})(?:e|de|ste)(?!\w)", lambda m: self._ordinal(from_roman(m[1])) if m[1] else None
        yield rf"(?<![\w.-])({ROMAN})(?![\w'’&]|\.\w|-\w)", self._roman

        # "Met z'n 6en", "met zijn 4".
        yield (
            rf"(?<!\w)((?i:{longest_first(NEAR['our'])}) )(\d{{1,2}})(?:['’-]?en|ën)(?!\w)",
            lambda m: f"{m[1]}{IN_GROUPS.get(m[2]) or self._say(m[2]) + 'en'}",
        )
        yield (
            (
                r"(?<!\w)([Mm]et (?:z['’]?n|zijn|ons|hun|jullie) )(\d{1,2})"
                r"(?=\s*(?:$|[.,!?;)\n]|(?:naar|in|op|aan|bij|samen|dus|en|of|uit|gaan|komen|eten|door)(?!\w)))"
            ),
            lambda m: f"{m[1]}{IN_GROUPS.get(m[2]) or self._say(m[2]) + 'en'}",
        )
        yield START + r"(1\d*0)['’-]?den(?!\w)", lambda m: f"{self._say(m[1])}en"
        yield START + r"(\d)-(in|op)-(?:1|een|één)(?!\w)", lambda m: f"{self._say(m[1])} {m[2]} één"
        yield (
            rf"(?:(?<=\d/\d)|(?<=[½¼¾⅓⅔⅛])) ?({UNIT})",
            lambda m: f" {UNITS[m[1]] if re.search(r'[2-9]/[0-9]$', before(m)) else ONE.get(UNITS[m[1]], UNITS[m[1]])}",
        )
        yield (
            START + r"(\d)[ -]?pers(?:oons)?\.?[ -]?(bed|tent|kamer|auto)(?!\w)",
            lambda m: self._grown(m[1], f"persoons{m[2]}"),
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/-|±)\s?(?=\d|€)|[~≈]\s?(?=\d|€)|(?<!\w)(?:\+/-|±)(?!\w)", lambda _: "ongeveer "
        yield (
            (
                r"(?<=[\w)%².]) ?([=÷]) ?(?=[\w(€-])"
                r"|(?<=\d) ([:/<>–−-]) (?=\d+(?:[.,]\d+)? ?=)|(?<=(?<!\w)[a-z\d]) ([<>]) (?=\d)|(?<=\d\d) ([<>]) (?=\d)"
                r"|(?<=\d) ?(\+) ?(?=\d)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([−–xX×*/:-]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        yield r"(?<=\d) ?= ?(?=\W|$)", lambda _: " is"
        yield (
            rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?(?:\s?({UNIT}))?(?![\w]|[.,]\d)",
            self._size,
        )
        yield (
            r"(?<=[\w%²-]) ?[xX×*] ?(?=€ ?\d)|(?<=[\w%²-]) [xX×*] (?=\d)",
            lambda m: " keer " if re.search(r"\d(?:,-)? ?(?:€|[^\W\d]{0,10})$", before(m)) else None,
        )
        yield (
            r"(?<=\s)\+(?=\s)|(?<=[^\W\d_])\+(?=\d)",
            lambda m: " plus " if m[0] == "+" and before(m)[-1:] != " " else "plus",
        )
        yield r"(?<![\w<>=-])>\s?(?=[\d€])", lambda _: "meer dan "
        yield r"(?<![\w<>=-])<\s?(?=[\d€])", lambda _: "minder dan "
        yield r"([≥≤])\s?(?=[\d€])", lambda m: f"{SUMS[m[1]]} "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and short forms before a number."""
        yield (
            (
                rf"(?<![\w.@/-])(?<![Tt]el )(?<![Tt]el\. )({longest_first(capitals(NUMBERED))})\s?"
                r"(?=['’]?\d|[IVX]+(?!\w)|X*[SML](?!\w))"
                rf"(?!\d*[.,:]?\d* ?(?:{UNIT}))"
            ),
            lambda m: like(m[1], NUMBERED[m[1] if m[1] in NUMBERED else m[1][0].lower() + m[1][1:]]) + " ",
        )
        yield r"(?<![\w/])([ck]?m)[2²](?!\w)", lambda m: UNITS[f"{m[1]}2"]
        yield (
            r"(?<!\w)(?:([Tt]el)\.? ?|([^\W\d_]{3,}?)\.?)(nrs?)\.?(?!\w)",
            lambda m: with_stop(
                m,
                like(m[1] or m[2], STEMS.get((m[1] or m[2]).lower(), m[2]))
                + ("nummers" if m[3] == "nrs" else "nummer"),
            ),
        )
        # "2Care4kids", "Win2Day", "cute2u".
        yield r"(?<!\w)2(?=[A-Z][a-z]{2}|[a-z]{3,8}[24](?![\d]))", lambda _: "two "
        yield rf"(?<=[a-z])2(?=[A-Z][a-z]|(?:{longest_first(NEAR['english'])})(?!\w))", lambda _: " to "
        yield rf"(?:(?<=[a-z])|(?<!\w))4(?=(?:{longest_first(NEAR['english'])})(?!\w))", lambda _: " four "
        yield r"(?<=[a-z])4(?=[A-Z][a-z])", lambda _: " four "
        yield (
            START + r"(\d)\s?dd(?:\s?(\d)(?! ?[a-z]))?(?!\w)",
            lambda m: f"{self._say(m[1])} keer daags" + (f" {self._say(m[2])}" if m[2] else ""),
        )
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "nummer "
        yield r"(?<!\w)([Tt])el(?:\.(?=:)|(?=:))", lambda m: f"{m[1]}elefoon"
        yield (
            rf"(?<![\w.])({VERSIONED})\s?(\d+(?:\.\d+)+)(?!\w)",
            lambda m: f"{'versie' if m[1] in 'v.V' else m[1]} {self._points(m[2])}",
        )
        yield START + r"\d+(?:\.\d+){2,}(?!\w)", lambda m: self._points(m[0]) if not re.fullmatch(N, m[0]) else None
        # A postcode of the Netherlands.
        yield START + r"([1-9]\d{3}) ?([A-Z]{2})(?!\w)", self._postcode
        yield (
            r"(?:(?<![\w.,/-])|(?<=\s,))([1-9]\d{3}) ?([A-Z]{2})(?=[A-Z][a-z]{2}|\W|$)",
            lambda m: self._postcode(m) and self._postcode(m) + (" " if after(m)[:1].isalpha() else ""),
        )
        # "4 stuks (x2)", but "PCI-Express x16".
        yield (
            r"(?<!\w)x(\d{1,2})(?!\w|[.,]\d)",
            lambda m: f"keer {self._say(m[1])}" if re.search(r"(?:^|[(,;:\n] ?|(?<!\w)[a-z]+ )$", before(m)) else None,
        )
        # A number plate: "12-AB-34", "AB-123-C".
        yield (
            r"(?<![\w-])(?=[A-Z\d-]*\d)(?=[\d-]*[A-Z])[A-Z\d]{1,3}-(?:[A-Z]{1,3}|\d{1,3})-[A-Z\d]{1,3}(?![\w-])",
            lambda m: " ".join(self._two(part) if part.isdigit() else part for part in re.findall(r"\d+|[A-Z]+", m[0])),
        )
        yield r"(?<!\w)([A-Z]{1,4}|mp)(\d{1,3})['’-]?(tjes?|jes?)(?!\w)", lambda m: f"{m[1]} {self._grown(m[2], m[3])}"
        yield rf"(?<![\w.@/'’-])({longest_first(s for s in SHORTS if s[-1].isdigit() or 'w8' in s)})(?!\w)", self._short
        yield (
            r"(?<![\w./])([A-Za-z]{1,12})(-?)(\d{1,14})([A-Za-z]{1,4})?(?!\w|[.,]\d)",
            self._code,
        )
        yield (
            START + r"(\d{1,3})(D|d|G|K|B|C|E|F|R|P)(?![\w²])",
            lambda m: f"{self._say(m[1])} {m[2]}" if m[2] != "K" or TV.match(after(m)) else None,
        )

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d)\s?m\s?(\d\d)(?!\w)",
            lambda m: f"{self._say(m[1])} meter {self._two(m[2])}",
        )
        yield (
            rf"{START}({N})({DASH}|\s?t/m\s?|\s[aà]\s)({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PER})?(?![^\W_]|[.,:/-]\d)",
            self._range,
        )
        yield r"(?<=[%°CFgml€])\s?[-–—]\s?(?=\d)", self._up_to
        yield rf"{START}({N})\+{{1,2}}(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            rf"(?:(?<![\w.,/:)])|(?<=[%A-Za-z]/))(?<!\d )([-−–+](?=\d))?({N})(?:\s?({BIGS}))?(\s?)({UNIT}){PER}",
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)])(?<!\d )([-−–+])({N})(?![\w-]|[.,/]\d)",
            lambda m: (
                f"{'plus' if m[1] == '+' else 'min'} {self._number(m[2])}"
                if split(m[2])[1] or m[1] == "+" or re.search(r"[a-z:(] ?$", before(m)) or after(m).startswith(" tot ")
                else None
            ),
        )
        yield rf"(?<![\w.,])({N})(?:\s?({BIGS}))?", self._plain
        yield r"(?<=\d),(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"(?<=\d)\.(?=\d)", lambda _: " punt "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])
        yield r"(?<!\S)%(?!\w)", lambda _: "procent"
        alone = longest_first(
            u for u in UNITS if re.fullmatch(r"[a-zA-Z]{2,3}", u) and u not in {"min", "bar", "dag", "pag"}
        )
        yield (
            (
                rf"(?<=\()(?:{alone})(?=\))|(?:(?<=\d)|(?<=\d ))(?:{alone})(?!\w)|(?<=(?<!\w)[Pp]er )(?:{alone})(?!\w)"
                rf"|(?<=oeveel )(?:{alone})(?!\w)|(?<!\w)km(?=-[a-z])"
            ),
            lambda m: ONE.get(UNITS[m[0]], UNITS[m[0]]) if before(m).endswith("per ") else UNITS[m[0]],
        )

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.@/'’-])({longest_first(capitals(TITLES))}) ?{NEXT_NAME}",
            lambda m: None if m[1] == "Mr." else like(m[1], TITLES[m[1][0].lower() + m[1][1:]]) + " ",
        )
        yield r"(?<!\w)((?:[A-Z]\. ?)+)v(?:\. ?|/)?d\.? (?=[A-Z])", lambda m: f"{m[1].rstrip()} van de "
        yield r"(?<![\w.])(?<![A-Z] )v\. (?=[A-Z][a-z])", lambda _: "van "
        yield (
            rf"(?<!\w)([^\W\d_]{{3,}}?)({longest_first(STREETS)})(?:\. ?| )(?=\d)",
            lambda m: f"{m[1]}{STREETS[m[2]]} " if m[1][0].isupper() or m[2] == "str" else None,
        )
        yield (
            (
                r"(?<!\w)((?i:deze|dit|volgende?|vorige?|komende?|afgelopen|elke?|iedere|hele|halve|eind|begin|per) )"
                r"(wk|wkn|mnd|jr|dgn)\.?(?!\w)"
            ),
            lambda m: with_stop(m, m[1] + (UNITS[m[2]] if m[2][-1] == "n" else ONE.get(UNITS[m[2]], UNITS[m[2]]))),
        )
        # The end of a mail: "Gr. Jan".
        yield (
            r"(?:(?<![^\n])|(?<=[.!?,] )|(?<= en ))([Gg])r\.?,? (?=[A-Z][a-z]+\W*(?:$|\n))",
            lambda m: f"{m[1]}roeten ",
        )
        forms = longest_first(capitals(DOTTED))
        yield rf"(?<![\w.@/'’&-])({forms})(?![\w@]|[/.-]\w)", self._dotted
        yield (
            r"(?<![\w.@/'’&-])((?:[a-z]\.){2,4})(?=[a-z]{2,}(?![\w.@]))",
            lambda m: f"{DOTTED[m[1]]} " if m[1] in DOTTED else None,
        )
        yield (
            r"(?<!\w)([Mm]ax|[Mm]in|[Cc]a|[Oo]ng|[Gg]em) (?=\d|€)",
            lambda m: like(m[1], DOTTED[m[1].lower() + "."]) + " ",
        )
        yield (
            rf"(?<![\w.@&/'’-])({longest_first(capitals(SHORTS))})(?:\.(?= [a-z\d]))?(?![\w@&'’]|[./-]\w)",
            self._short,
        )
        yield (
            r"(?<=[a-z] )([sj]r)\.?(?!\w)",
            lambda m: (
                with_stop(m, "senior" if m[1] == "sr" else "junior")
                if re.search(r"[A-Z][a-z]+ (?:sr\. en )?$", before(m))
                else None
            ),
        )
        yield r"(?<=[a-z] )t(?= [a-z]{2})|(?<=(?<!\w)is )t(?=\s*(?:[?!.,]|$))", lambda _: "het"
        yield (
            r"(?<=[a-z] )n(?= [a-z]{2})",
            lambda m: "een" if re.search(rf"(?<!\w)(?:{longest_first(NEAR['before_n'])}) $", before(m)) else None,
        )
        yield rf"(?<![\w'’.-])([Kk])(?= (?:{IK})(?!\w))", lambda m: like(m[1], "ik")
        yield r"(?<=\d )a(?= \d)", lambda _: "à"

    # ---- numbers in words ----

    def _say(self, digits: str | int) -> str:
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        if 1100 <= number < 2000:
            return f"{self.count(number // 100)}honderd{self.count(number % 100) if number % 100 else ''}"
        # People write a space after "duizend", and a lone "één" with its accents.
        said = re.sub(r"duizend(?=\w)(?!ste$)", "duizend ", self.count(number))
        return re.sub(r"(?<!\S)een(?!\S)", "één", said)

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits)

    def _two(self, digits: str) -> str:
        return self._spell(digits) if digits[0] == "0" and len(digits) > 1 else self._say(digits)

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every two or three."""
        parts: list[str] = []
        for part in re.findall(r"\d+", written):
            size = len(part) if len(part) < 5 else 3 if len(part) % 3 == 0 else 2
            first = size + len(part) % size
            parts += [part[:first], *(part[at : at + size] for at in range(first, len(part), size))]
        return ", ".join(self._spell(part) for part in parts)

    def _phone(self, written: str, *, abroad: bool = False) -> str:
        """A number that starts with 0. From abroad that 0 is left out."""
        digits = re.sub(r"\D", "", written)
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 or (abroad and max(map(len, parts)) > 4):
            area = SHORT_AREA.match(digits)[0]
            parts = [area, digits[len(area) :]]
        head, *rest = parts
        cut: list[str] = []
        for part in rest:
            first = 3 if len(part) in {5, 7} else 2 if len(part) > 4 else len(part)
            cut += [part[:first], *(part[at : at + 2] for at in range(first, len(part), 2))]
        return ", ".join(filter(None, (self._spell(part) for part in [head[abroad:], *cut])))

    def _national(self, m: re.Match[str]) -> str | None:
        size = len(re.sub(r"\D", "", m[0]))
        return self._phone(m[0]) if size == 10 or (size == 9 and not re.fullmatch(r"\d+", m[0])) else None

    def _number(self, written: str, point: str = "komma") -> str:
        whole, decimals = split(written)
        whole_said = self._spell(whole) if whole[0] == "0" and len(whole) > 1 else self._say(whole)
        if not decimals or (decimals == "00" and len(whole) > 2):
            return whole_said
        zeros = len(decimals) - len(decimals.lstrip("0"))
        digits = self._spell(decimals) if len(decimals) > 3 or zeros == len(decimals) else None
        return f"{whole_said} {point} {digits or ' '.join(['nul'] * zeros + [self._say(decimals[zeros:])])}"

    def _big(self, written: str, big: str | None) -> str:
        """The number with its thousands or millions: "50k" is one word, "vijftigduizend"."""
        if big and BIG[big] == "duizend" and (value(written) * 1000).is_integer():
            return self._say(int(value(written) * 1000))
        return self._number(written) + (f" {BIG[big]}" if big else "")

    def _ordinal(self, number: str | int) -> str:
        said = self.count(int(number), "%spellout-ordinal")
        return re.sub(r"duizend(?=\w)(?!ste$)", "duizend ", said)

    def _grown(self, digits: str, word: str) -> str:
        """The number and the word as one: "vijfjarige", "tweeënhalf"."""
        said = re.sub("één$", "een", self._say(digits))
        return f"{said}-{word}" if said[-1] == "e" and word[0] in "eiu" else said + word

    def _counted(self, digits: str, word: str) -> str:
        return f"{self._say(digits)} {ONE.get(word, word) if int(digits) == 1 else word}"

    def _minutes(self, minutes: str, seconds: str) -> str:
        said = self._counted(minutes, "minuten")
        return f"{said} en {self._counted(seconds, 'seconden')}" if int(seconds) else said

    def _points(self, version: str) -> str:
        return " punt ".join(self._say(part) for part in version.split("."))

    def _money(self, written: str, money: str, big: str | None = None) -> str:
        word = MONEY[money]
        whole, decimals = split(written)
        if whole != "1" or big:
            word = DATA["many_money"].get(word, word)
        if big:
            return f"{self._big(written, big)} {word}"
        if len(decimals) != 2:
            return f"{self._number(written)} {word}"
        cents = int(decimals)
        if not int(whole) and cents:
            return f"{self._say(cents)} cent"
        return f"{self._say(whole)} {word}" + (
            "" if not cents else f" en {self._say(cents)} cent" if cents < 10 else f" {self._say(cents)}"
        )

    def _money_range(self, m: re.Match[str]) -> str:
        money, one, big_one, dash, word, two, big, per = m.groups()
        first = self._money(one, money, big_one or (big if value(one) < value(two) else None))
        if not (len(split(one)[1]) == 2 and int(split(one)[1])) and word != "en":
            first = first.rsplit(" ", 1)[0] if first.endswith(MONEY[money]) else first
        joint = "tot" if dash else {"a": "à"}.get(word, word)
        return f"{first} {joint} {self._money(two, money, big)}{self._per(per)}"

    @staticmethod
    def _per(what: str | None) -> str:
        if not what:
            return ""
        what = PER_WHAT.get(what.replace(" ", "")) or UNITS.get(what, what)
        return f" per {ONE.get(what, what)}"

    # ---- dates and times ----

    @staticmethod
    def _to_day(m: re.Match[str]) -> str:
        return f"{like(m[1], DAYS[m[1].lower()])} tot en met {DAYS[m[2].lower()]}"

    @staticmethod
    def _day(name: str) -> str:
        return like(name, DAYS[name.lower()])

    def _day_list(self, m: re.Match[str]) -> str | None:
        parts = re.split(rf"((?<![^\W\d_]){SHORT_DAY}(?![^\W\d_]))\.?", m[0])
        names = [name.lower() for name in parts[1::2]]
        if len({*names}) < len(names) or ({*names} <= {"zo", "ma", "do"} and parts[-3] == ", "):
            return None
        # "Vr of zo" is Friday or about then.
        vague = names[-1] == "zo" and parts[-3] == " of "
        said = [self._day(name) for name in parts[1::2]]
        # "We doen het zo, do of vr": the first is no day.
        first = parts[1] if names[0] in {"zo", "ma"} and parts[2] == ", " and before(m)[-2:-1].islower() else said[0]
        parts[1::2] = [first, *said[1:-1], parts[-2] if vague else said[-1]]
        return "".join(" tot en met " if part == " t/m " else part for part in parts)

    def _named_day(self, m: re.Match[str]) -> str | None:
        first, name = m[1], m[2].lower()
        alone = re.match(r"\s*(?:$|[.,;:!?)\n]|(?:om|en|of) )", after(m))
        if name == "zo" and (not alone or first.lower() in {"tot ", "pas ", "vanaf "}):
            return None
        return with_stop(m, first.replace("t/m", "tot en met") + DAYS[name])

    def _year(self, digits: str) -> str:
        """The year of "'08" is "tweeduizend acht", and of "'98" only "achtennegentig"."""
        return self._say(f"20{digits}") if len(digits) == 2 and digits[0] == "0" else self._say(digits)

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower()] - 1]

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if year and int(month) > 12:
            day, month = month, day
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = f"{'20' if int(year) < 50 else '19'}{year}"
        return f"{self._say(day)} {self.language.months[int(month) - 1]}" + (f" {self._say(year)}" if year else "")

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, _, month, last_day, _, last_month, year = m.groups()
        first, last = self._date(day, month or last_month), self._date(last_day, last_month, year)
        if not first or not last or not (month or "t/m" in m[0] or year):
            return None
        return f"{first if month else self._say(day)} tot en met {last}"

    def _named_date(self, m: re.Match[str]) -> str | None:
        day, joint, last_day, month, stop, *years = m.groups()
        year = next(filter(None, years), "").strip("'’")
        if not 1 <= int(day) <= 31 or int(last_day or 1) > 31:
            return None
        said = self._ordinal(day) if re.match(r"\d+(?:e|ste|de)", m[0]) and not last_day else self._say(day)
        if last_day:
            said += f" {'en' if '/' in joint and 't' not in joint else 'tot en met'} {self._say(last_day)}"
        said += f" {self._month(month)}"
        if year:
            return f"{said} {self._year(year)}"
        return with_stop(m, said) if stop else said

    def _clock(self, hour: str, minutes: str | None, *, formal: bool = False) -> str:
        """The hour as people say it, "half negen", or as a timetable does: "veertien uur dertig"."""
        now, past = int(hour), int(minutes or 0)
        following = self._say(now % 12 + 1)
        if past and not formal and 0 < now <= 12:
            if past == 30:
                return f"half {following}"
            if past in {15, 45}:
                return f"kwart over {self._say(now)}" if past == 15 else f"kwart voor {following}"
        return f"{self._say(now)} uur" + (f" {self._say(past)}" if past else "")

    def _time(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, word = m.groups()
        ahead = before(m)
        if sign == "," and (minutes not in QUARTERS or not (word or CLOCK.search(ahead))):
            return None
        if sign == "." and not word and not CLOCK.search(ahead) and not WEEKDAY.search(ahead):
            soft = (
                int(hour) > 6 and minutes in QUARTERS and re.search(r"(?i)(?<!\w)(?:vanaf|tot|en|van|tussen) $", ahead)
            )
            near = TIME_JOINT.search(ahead) and TIMELY.search(ahead + "\n" + after(m))
            if not (soft or near) or PRICED.search(ahead + "\n" + after(m)):
                return None
        if re.match(rf"\s?(?:{UNIT}|{BIGS}|{MONEYS}|=)", after(m)) or SCALE.search(ahead):
            return None
        if re.search(r"(?i)(?<!\w)(?:duurt|duurde|speelduur|looptijd|reistijd|duur)[ :]*$", ahead):
            return f"{self._say(hour)} uur" + (f" {self._counted(minutes, 'minuten')}" if int(minutes) else "")
        return self._clock(hour, minutes)

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, joint, last_hour, last_sign, last_minutes, word = m.groups()
        if max(int(hour), int(last_hour)) > 24 or not (minutes or last_minutes or word):
            return None
        ahead = before(m)
        near = re.search(rf"(?i)(?:(?<!\w){DAY}|geopend|open|van|tussen|\d uur|[|:])[ :|]*$", ahead)
        # "14.30-15.45" in the programme of a day.
        near = near or (
            (int(hour) > 6 and {minutes, last_minutes} <= QUARTERS) or TIMELY.search(ahead + "\n" + after(m))
        )
        if "," in (sign, last_sign) and not (word and {minutes or "00", last_minutes or "00"} <= QUARTERS):
            return None
        near = near and "€" not in ahead
        if not {sign, last_sign} & {":", "u", "h"} and not word and not (minutes and last_minutes and near):
            return None
        if re.match(rf"\s?(?:{UNIT}|{BIGS}|{MONEYS})", after(m)):
            return None
        joint = joint.strip()
        joint = "tot" if joint in {"-", "–", "—"} else {"t/m": "tot en met", "a": "à"}.get(joint, joint)
        if not int(minutes or 0) and not int(last_minutes or 0):
            return f"{self._say(hour)} {joint} {self._say(last_hour)} uur"
        formal = any(
            int(past or 0) and not 0 < int(at) <= 12 for at, past in ((hour, minutes), (last_hour, last_minutes))
        )
        return (
            f"{self._clock(hour, minutes, formal=formal)} {joint} {self._clock(last_hour, last_minutes, formal=formal)}"
        )

    # ---- slashes and ranges ----

    @staticmethod
    def _half(rest: str) -> str:
        """The word "half" bends with its noun: "een half uur", but "een halve liter"."""
        words = re.findall(r"[^\W\d_]+", re.match(r"[^.,;:!?()\n]*", rest)[0])[:2]
        if not words:
            return "half"
        # An adjective stands before its noun.
        noun = words[-1] if re.search("[^j]e$", words[0]) else words[0]
        noun = UNITS.get(noun, noun).lower()
        noun = ONE.get(noun, noun)
        neuter = noun in HET or re.search(r"(?:[^aeiou]je|ment|isme|sel|uur|jaar|brood|blik|glas|pond)$", noun)
        return "half" if neuter else "halve"

    def _mixed(self, m: re.Match[str], whole: str | None, part: int, parts: int) -> str:
        if parts == 2:
            half = self._half(after(m))
            if not whole:
                if re.search(r"(?i)(?<!\w)de $", before(m)):
                    return "halve"
                return half if re.search(r"(?i)(?<!\w)(?:een|per) $", before(m)) else f"een {half}"
            if whole == "1":
                return "anderhalf" if half == "half" else "anderhalve"
            return f"{self._say(whole)}ënhal{half[3:]}" if whole in {"2", "3"} else f"{self._say(whole)} en een {half}"
        share = "driekwart" if (part, parts) == (3, 4) else None
        if not share:
            share = f"{'een' if part == 1 else self._say(part)} {'kwart' if parts == 4 else self._ordinal(parts)}"
        return f"{self._say(whole)} en {share}" if whole else share

    def _slash(self, m: re.Match[str]) -> str:
        part, whole = int(m[1]), int(m[2])
        ahead, rest = before(m), after(m)
        if PRESSURE.search(ahead) or (90 <= part <= 220 and 50 <= whole <= 130 and part > whole):
            return f"{self._say(part)} over {self._say(whole)}"
        if RATED.search(ahead) and part <= whole and whole in {5, 6, 10, 20, 50, 100}:
            return f"{self._say(part)} van de {self._say(whole)}"
        if re.search(r"(?i)(?<!\w)(?:groep|groepen|klas|kamer|nummer|huisnummer|nr) $", ahead):
            return f"{self._say(part)} {self._say(whole)}"
        date = self._date(m[1], m[2])
        share = (
            0 < part < whole <= 5
            and not re.match(r" (?:tot|t/m) \d+/", rest)
            and re.search(r"(?i)(?<!\w)(?:voor|van|tot|per|sinds) $", ahead)
        )
        if (
            date
            and not share
            and "0" not in {m[1], m[2]}
            and (
                DAY_NEAR.search(ahead)
                or "0" in {m[1][0], m[2][0]}
                or re.match(r" om \d| (?:tot|t/m|tot en met) \d+/\d", rest)
            )
        ):
            return date
        # "3/4 uur" is a part of an hour, and "24/48 uur" one or two days.
        if 1 < part < whole and SOME.match(rest) and not ((part, whole) == (3, 4) and re.match(" uur| jaar", rest)):
            return f"{self._say(part)} {'à' if whole - part == 1 else 'tot'} {self._say(whole)}"
        if 0 < part < whole and whole in {2, 3, 4, 5, 6, 8}:
            return self._mixed(m, None, part, whole)
        if date and part > 12:
            return date
        joint = " van de " if part < whole == 10 else " op " if part <= whole and whole in {20, 100} else " "
        return f"{self._say(part)}{joint}{self._say(whole)}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, joint, two, big, unit, per = m.groups()
        ahead, rest = before(m), after(m)
        low, high = value(one), value(two)
        first, second = self._number(one), self._number(two)
        if not unit and not big and joint.strip() in {"-", "–"} and max(low, high) < 200:
            if SETS.search(ahead) or (AFTER_SCORE.match(rest) and (SCORE.search(ahead) or not low or low == high)):
                return f"{first} {second}"
            dated = WEEKDAY.search(ahead) or re.search(r"(?i)(?:d\.d\.|datum|deadline|geb\.)[ :]*$", ahead)
            if dated and (one + two).isdigit() and is_date(one, two):
                return self._date(one, two)
            if max(low, high) < 10 and AFTER_SCORE.match(rest) and re.search(r"[-–] ?(?:[A-Z][\w'’]*\s)+$", ahead):
                return f"{first} {second}"
        if low >= high and not unit:
            years = re.fullmatch(r"(?:1\d|20)\d\d", one) and len(two) == 2 and low % 100 < high
            return f"{first}{' tot ' if years else ' '}{second}"
        joint = joint.strip()
        word = {"t/m": "tot en met", "a": "à", "à": "à"}.get(joint, "tot")
        said = f"{first} {word} {self._big(two, big)}" + (f" {UNITS[unit]}" if unit else "")
        said += self._per(per)
        return with_stop(m, said) if unit and unit.endswith(".") else said

    @staticmethod
    def _up_to(m: re.Match[str]) -> str | None:
        """Two whole ends: "5 kg - 10 kg", "8% - 10%"."""
        word = re.search(r"\d ?([%°€]|°?[a-zA-Z]+)$", before(m))
        return " tot " if word and re.match(rf"[\d.,]+ ?{re.escape(word[1])}(?!\w)", after(m)) else None

    def _size(self, m: re.Match[str]) -> str | None:
        one, one_unit, two, two_unit, three, unit = m.groups()
        last = unit or two_unit
        glued_size = not re.search(r"\s[xX×*]\s", m[0])
        noun = re.match(r"\s[a-z]", after(m))
        lengths = last in LENGTHS if last else not one_unit and (three or glued_size or not noun)
        word = " bij " if lengths else " keer "
        sides = [(one, one_unit), (two, two_unit if three else last), *([(three, unit)] if three else [])]
        return word.join(self._number(side) + (f" {self._unit_word(side, its)}" if its else "") for side, its in sides)

    # ---- numbers with something after or before them ----

    @staticmethod
    def _unit_word(written: str, unit: str) -> str:
        word = UNITS[unit]
        return ONE.get(word, word) if written == "1" else word

    def _unit(self, m: re.Match[str]) -> str | tuple[str, int] | None:
        sign, digits, big, space, unit, per = m.groups()
        ahead = before(m)
        if space and unit in {"s", "hz", "mp", '"', "”", "″"}:
            return None
        if unit in {'"', "”"} and (rules.quoted(ahead) or re.search("[“„][^”]*$", ahead)):
            return None
        if not space and len(unit) == 1 and DEVICE.search(ahead):
            return None
        # "20 gr." of the weather are degrees.
        if unit in {"gr", "gr."} and re.search(
            r"(?i)min\.? op |temp|oven|warm|koud|weer|buiten|graden|zonnig", ahead + after(m)
        ):
            unit = "°"
        said = {"-": "min ", "−": "min ", "–": "min ", "+": "plus ", None: ""}[sign] + self._big(digits, big)
        said += f" {self._unit_word(digits if not big else '', unit)}" + self._per(per)
        # A careless hand puts a stop after the unit: "5 km. verder".
        if re.match(r"\. [a-z]", after(m)):
            return said, m.end() + 1
        return with_stop(m, said) if m[5].endswith(".") else said

    def _pairs(self, digits: str) -> str:
        """Four digits as two numbers: "tien twaalf"."""
        if digits[2:] == "00":
            return self._say(digits) if digits[1] == "0" else f"{self._say(digits[:2])}honderd"
        return f"{self._say(digits[:2])} {self._two(digits[2:])}"

    def _postcode(self, m: re.Match[str]) -> str | None:
        if m[2] in {"WK", "EK", "OS", "NA", "AD", "GB", "MB", "TB", "PK", "KM", "KG", "CM", "MM", "MW", "KW", "ML"}:
            return None
        return f"{self._pairs(m[1])} {m[2]}"

    def _plain(self, m: re.Match[str]) -> str | None:
        digits, big, ahead, rest = m[1], m[2], before(m), after(m)
        if big and not (big == "K" and "." in digits):
            return self._big(digits, big) + ("." if m[0][-1] == "." and not rest.strip() else "")
        if big:
            return f"{self._number(digits)} kelvin"
        if not digits.isdigit():
            if "." in digits and POINTED.search(ahead):
                return " punt ".join(self._two(part) for part in digits.split("."))
            named = "." in digits and (
                digits.endswith(".0")
                or TECH.search(ahead)
                or re.search(r"(?:\w,? [A-Z][\w-]*|(?<!\w)[A-Z]{2,}) $", ahead)
            )
            whole, decimals = split(digits)
            if (
                int(whole)
                and len(decimals) == 2
                and PRICE.search(ahead)
                and not re.match(r" (?:procent|mil|punt|graden)", rest)
            ):
                return self._say(whole) + ("" if decimals == "00" else f" {self._two(decimals)}")
            return self._number(digits, "punt" if named else "komma")
        size = len(digits)
        if digits in {"112", "113", "101", "144", "911"} and (HELP.search(ahead) or rest.startswith("-")):
            return self._spell(digits)
        if size == 4 and (POSTCODE.search(ahead) or ahead.endswith("RAL ")):
            return self._pairs(digits)
        year = size == 4 and digits[:2] in {"19", "20"}
        if ((size > 2 and CODE.search(ahead)) or (size > 3 and DOOR.search(ahead))) and not (
            year or re.match(r" [a-z]+en(?!\w)", rest)
        ):
            return self._groups(digits)
        if size > 6 and digits[-3:] != "000":
            return self._groups(digits)
        return self._number(digits)

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, ending = m[1], m[3], m[4] or ""
        if letters in MONEY or letters + digits in UNITS or letters == "x":
            return None
        if ending and (ending in UNITS and len(ending) > 1):
            return None
        size = len(digits)
        if size > 4 or (digits[0] == "0" and size > 1):
            said = self._groups(digits)
        elif size == 4 and letters.isupper() and digits[:2] not in {"19", "20"} and digits[2:] != "00":
            said = self._pairs(digits)
        else:
            said = self._say(digits)
        return f"{letters} {said} {ending}".rstrip()

    def _roman(self, m: re.Match[str]) -> str | None:
        digits, ahead = m[1], before(m)
        if not digits:
            return None
        number = from_roman(digits)
        # The football club is "Willem Twee", and the king "Willem de Tweede".
        if ROYAL.search(ahead) or (KING.search(ahead) and not (ahead.endswith("Willem ") and digits == "II")):
            initial = len(digits) == 1 and after(m).startswith(".")
            return None if initial and not ROYAL.search(ahead) else f"de {self._ordinal(number).capitalize()}"
        if ahead.endswith("Willem "):
            return "Twee"
        named = len(digits) > 1 and digits not in {"XX", "XXX"} and re.search(r"[A-Z][a-z]+ $", ahead)
        return self._say(number) if named or ROMAN_NEAR.search(ahead) else None

    # ---- short forms ----

    @staticmethod
    def _dotted(m: re.Match[str]) -> str | None:
        form = m[1] if m[1] in DOTTED else m[1][0].lower() + m[1][1:]
        if form in {"max.", "min.", "gem."} and re.match(DE_NOUN, after(m)):
            return like(m[1], {"max.": "maximale", "min.": "minimale", "gem.": "gemiddelde"}[form])
        if form in {"max.", "min.", "gem."} and re.match(HET_NOUN, after(m)) and m[1][0].isupper():
            return like(m[1], DOTTED[form])
        if form in {"evt.", "evt"} and (
            re.match(EXTRA_NOUN, after(m)) or re.search(r"(?i)(?<!\w)(?:de|deze|hun|onze|alle) $", before(m))
        ):
            return like(m[1], "eventuele")
        # "Max." and "Cat." end a sentence with a name.
        if m[1][0].isupper() and form in {"max.", "cat.", "nl.", "ed."} and not re.match(r"\s?[\d€]", after(m)):
            return None
        said = like(m[1], DOTTED[form])
        if form == "t.a.v." and re.match(rf" (?:[A-Z]|{longest_first(TITLES)}|de heer)", after(m)):
            said = like(m[1], "ter attentie van")
        if form == "i.o." and re.search(r"(?i)(?:aanv\w*|datum|prijs|tijd|loon|salaris)\.? $", before(m)):
            return with_stop(m, "in overleg")
        if form == "b.v." and re.search(r"[A-Z][\w'’]* $", before(m)):
            return with_stop(m, "BV")
        if form == "gem." and re.match(" [A-Z]", after(m)):
            said = like(m[1], "gemeente")
        elif form in {"gem.", "max.", "min."} and re.search(
            r"(?i)(?<!\w)(?:de|het|hun|zijn|haar|onze|deze)(?: (?:max|min|gem)\. en)? $", before(m)
        ):
            # "De maximale snelheid", but "maximaal tien".
            said = {"max.": "maximale", "min.": "minimale", "gem.": "gemiddelde"}[form]
        return with_stop(m, said) if form in ENDS or not after(m).strip() else said

    @staticmethod
    def _short(m: re.Match[str]) -> str | None:
        said = SHORTS.get(m[1].lower())
        if not said or (m[1][0].isupper() and re.search(r"[^\s.!?…:\"“'‘(*•|-][\s\"“'‘(*-]*$", before(m))):
            return None
        return like(m[1], said)
