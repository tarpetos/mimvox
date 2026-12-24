"""Romanian: 1 and 2 and what ends in them go with the noun, and from 20 up a "de" stands before it."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG = ({key: said.split("|") for key, said in DATA[kind].items()} for kind in ("units", "money", "big"))
PER, MONTHS, DAYS, WORDS, ENGLISH = DATA["per"], DATA["months"], DATA["days"], DATA["words"], DATA["english"]
BEFORE_NUMBER, BEFORE_NAME = DATA["before_number"], DATA["before_name"]
STOP, ADJECTIVES = set(DATA["stop"]), set(DATA["adjectives"])
FEMININE, NEUTER, MASCULINE = set(DATA["feminine"]), set(DATA["neuter"]), set(DATA["masculine"])
PLAIN = str.maketrans("ăâîșşțţĂÂÎȘŞȚŢ", "aaissttAAISSTT")


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kinds: str, rest: str) -> re.Pattern[str]:
    words = [word for kind in kinds.split() for word in DATA[kind]]
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(words)}){rest}")


# A number: "1.200.000", "1 200 000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:(?: \d{3}){1,6}(?!\d| \d|\.\d)|(?:\.\d{3}){1,6}(?!\d))(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/-])(?<!\d[.,:])", r"(?![^\W_]|[.,:/-]\d)"
LOWER, UPPER = "[a-zăâîșțşţ]", "[A-ZĂÂÎȘȚŞŢ]"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:până la|pana la|și|si|şi)\s)"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_]|-[^\W\d_])"
SIGNS = "(?:" + longest_first(m for m in MONEY if not m[0].isalpha() or m.isupper()) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PER_NAME = f"(?:{longest_first(PER)})" + r"(?!\w)"
UNIT = f"(?:{longest_first(UNITS)})" + rf"(?:(?<=[%°º˚‰)])|(?![^\W_]|[²³]|\.\w|/(?!{PER_NAME})\w|-{LOWER}))"
PERS = rf"(?:\s?/\s?({PER_NAME}|{LOWER}{{3,}}))?"
# The stop of a short form that ends no sentence.
SHORT_STOP = r"(?:\.(?=\s+[a-zăâîșțşţ\d(]|\s?[-–/,;:)|?!]))?"
UNIT_STOP = r"(?:(?<!ore)(?<!lei)(?<!leu)(?<!euro)(?<!dolari)(?<!metri)(?<!mii)(?<![%°])" + SHORT_STOP[3:]
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
YEAR = r"(?:,? ?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
FULL_DAY = "(?i:" + longest_first(d for d in DAYS if len(d) > 2 and d not in {"mar", "mie", "lun", "vin", "dum"}) + ")"
CLOCK = r"([01]?\d|2[0-4])(?:[:.]([0-5]\d))?"
ROMAN = r"(?=[IVXLCDM])(M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))"
QUOTE = "['’´`‘]"

NEAR_LABEL = after_word("label", r"[.:]? ?$")
LABEL = after_word("label year_near", r"[.:]? ?$")
IN_YEAR = after_word("year_near", r" ?$")
PHONE = after_word("phone_near", r"(?!\w)[^\n]{0,30}$")
CODE = after_word("code_near", r"(?!\w)(?:[^\w\n]|\s(?:de|este|e|nr|numărul|client|cu)\b){0,5}$")
BY_CLOCK = after_word(
    "clock_near", r"(?!\w)(?:[^\w\n]|\s(?:de|la|la ora|până|pana|între|intre|și|din|ora|orele)\b){0,4}$"
)
CLOCK_NEAR = after_word("clock_near", r"(?!\w)[^.!?\n]{0,40}$")
SCORE = after_word("score_near", r"(?!\w)[^.!?\n]{0,40}$")
LAW = after_word("law_near", r"(?!\w)[^!?\n]{0,25}$")
VERSE = after_word("bible", r"\.? $")
ROMAN_NEAR = after_word("roman_after", r" $")
FEMALE_LABEL = after_word("nth_feminine", r" $")
BY_MASCULINE = after_word("before_masculine", " $")
BY_FEMININE = after_word("before_feminine", " $")
OPENER = after_word("openers", " $")
FLOOR = re.compile(r"(?i)(?<!\w)(?:et\.?|etaj|etajul|etajele) ?$")
SECTION = re.compile(
    r"(?i)(?<!\w)(?:versiune\w*|ver\.?|v\.?|android|ios|windows|bluetooth|usb|firmware|erou|web|punctul|pct\.?|fig\.?|figura"
    r"|tab\.|tabelul|cap\.|capitolul|sala|camera|cabinetul|biroul|subcap\w*\.?|(?-i:[A-Z]{3,})(?= \Z)) ?$"
)
RATED = re.compile(r"(?i)(?:not[aeă]\w*|scor\w*|rating|punctaj\w*|evalua\w*|recenzi\w*|medi[ae])[^.!?\n]{0,25}$")
CALLED = re.compile(
    r"(?i)(?:sun\w*|apel\w*|număr\w*|numar\w*|urgenț\w*|urgent\w*|telefon\w*|formeaz\w*|snuau|snau)[^!?\n\d]{0,25}$"
)
ON_DAY = re.compile(
    rf"(?i)(?<!\w)(?:pe|din|de|data|date de|dată|la|până|pana|în|in|între|intre|perioada|născut\w*|{FULL_DAY})[ .:,(]*$"
)
BETWEEN = re.compile(r"(?i)(?<!\w)(?:între|intre|dintre) (?:(?:anii|orele|ora|data de) )?$")
RACE = re.compile(r"(?i)(?<!\w)(?:km (?:în|in)|timp\w*|record\w*|cronometr\w*|cursa|maraton\w*)(?!\w)[^.!?\n\d]{0,25}$")
RATIO = re.compile(r"(?i)(?:scar[aă]|raport\w*|propor\w*|format\w*|dilu\w*|amestec\w*)[^.!?\n]{0,25}$")
STREET = re.compile(
    r"(?i)(?<!\w)(?:str|strada|bd|bulevardul|b-dul|calea|aleea|șos|șoseaua|nr|numărul)(?!\w)[^,;!?\n\d]{0,40}$"
)
LINEAR = re.compile(
    r"(?i).{0,20}\b(?:gard\w*|front\w*|deschidere\w*|fa[tțţ]ad[aă]|stradal\w*|plint\w*"
    r"|[tțţ]eav[aă])\b[^.\d]{0,12}"
)
REPEATED = r"(?i) (?:genuflex|flot[aă]ri|abdomen|repet[aă]ri|rep\b|trac[tț]iuni|fand[aă]ri)"
FLAT = re.compile(r"(?i)(?<!\w)(?:gars|ap|apart|cam|camere|mp|bloc|conf|s\.u|et|etaj\w*)(?!\w)[^!?\n]{0,25}$")
ONE_OF = re.compile(
    r"(?i)(?<!\w)(?:un|alt|acest|vreun|niciun|orice|ce|meu|t[aă]u|s[aă]u|nostru|vostru|noul|vechiul|acela[sș]i|primul"
    r"|ultimul) $"
)
SEASON = re.compile(r"(?i)(?<!\w)(?:sezon\w*|campionat\w*|an\w* (?:școlar|scolar|universitar)\w*)(?: \w+)? $")
CAMERA = re.compile(
    r"(?i)[^,.;]{0,25}\b(?:camer[aă] (?!cu)|camere foto|foto\w*|telefon\w* cu|senzor\w*|selfie|obiectiv\w*|rezolu\w*"
    r"|webcam|frontal\w*|blitz)"
)
# What asks for the genitive or the dative of the word after it: "prevederile articolului 5".
OBLIQUE = re.compile(
    r"(?i)(?<!\w)(?:conf\.|conform|potrivit|contrar|asupra|[iî]mpotriva|datorit[aă]|prevederi\w*|dispozi[tțţ]ii\w*|temeiul|baza"
    r"|sensul|condi[tțţ]iile|textul|aplicarea|[iî]nc[aă]lcarea|modificarea|abrogarea|al|a|ale|ai|teritoriul|locuitorii"
    r"|primarul|prim[aă]ria|raza|nordul|sudul|estul|vestul|centrul|s[fâa]*r[sșş]itul|[iî]nceputul|mijlocul|cursul"
    r"|s[aă]rb[aă]toarea|hramul|ziua|moa[sșş]tele|icoana|via[tțţ]a)"
    r"(?: art\.? ?\d+[^.;\n]{0,20}(?: lit\. ?\w\)?)?(?:,| [sșş]i))? $"
)
AFTER_HOUR = re.compile(
    r"(?i)(?:(?<!\w)(?:la|de|din|până|pana|între|intre|și|si|după|dupa|start|program|ora)|^|[,:;(\n–-]|\d) ?$"
)
MINUS = re.compile(r"(?i)(?:(?<!\w)(?:la|de|fi|sub|peste|între|intre|și|si|până|este|sunt)|…|\.\.\.)\s?$")
INCHES = re.compile(
    r"(?i)(?:tv|televizor\w*|monitor\w*|ecran\w*|display\w*|laptop\w*|diagonal\w*|jan[tț]\w*|roți|roti|led|biciclet\w*)"
)
FEMININE_END = re.compile(
    r"\w*(?:[ts]iuni|[^o]iuni|[ti]tati|[ts]ii|[bcdfghlmnprv]ii|[ai]ri|toare|esti|uni)|\w+(?:ie|ice|iste|ute|ate|ente|ante|ane|ine|ele|ose)"
)
NEUTER_END = re.compile(r"[\w-]+(?:uri|mente|isme|foane|cicluri|grame|drome|scoape|oare(?<!toare)|aje|orii)")
MASCULINE_END = re.compile(r"\w+(?:tori|eri|ari|ati|eni|enti|anti|isti|eti|ani|ori)")
VERB_END = re.compile(r"\w+(?:easca|este|eaza|ste|ele|ilor|elor|ului|ndu|and|ind|use|ase|ise|ente de)")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*·", "ori")
    | dict.fromkeys("÷/:", "împărțit la")
    | {"+": "plus", "=": "egal", "≈": "aproximativ", ">": "mai mare decât", "<": "mai mic decât"}
    | {"≥": "mai mare sau egal cu", "≤": "mai mic sau egal cu"}
)
SITES = r"(?:ro|md|com|org|net|eu|info|gov|pdf|docx?|xlsx?|jpg|png|exe|mp[34]|zip|html?|php)"
ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def starts_line(m: re.Match[str]) -> bool:
    return not before(m).rpartition("\n")[2].strip(' -–•*|„"')


def from_roman(digits: str) -> int:
    values = [ROMAN_VALUES[digit] for digit in digits]
    return sum(-v if v < max(values[at:]) else v for at, v in enumerate(values))


def like(written: str, said: str) -> str:
    """The words with a capital where the writer had one."""
    return said[0].upper() + said[1:] if written[0].isupper() else said


def cased(m: re.Match[str], said: str) -> str:
    """The word in front of a number or a name in the case that the words before it ask for."""
    first, _, rest = said.partition(" ")
    other = DATA["oblique"].get(first.lower())
    if not other or not OBLIQUE.search(before(m)):
        return said
    return like(said, other) + (f" {rest}" if rest else "")


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))


def is_english(m: re.Match[str]) -> bool:
    ahead = re.split(r"[.!?|]\s|[\"“”„»«\n]", before(m))[-1]
    rest = re.split(r"[.!?|]\s|[\"“”„»«\n]", m.string[m.end() : m.end() + 80])[0]
    return has_english_words(ahead, rest)


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    words = [word.lower() for word in re.findall(r"(?<![\w.@/'’-])[^\W\d_]+(?![\w@-]*[@.]\w)", f"{ahead} | {rest}")]
    known = [word for word in words if word in ENGLISH["words"]]
    own = sum(
        bool(re.search("[ăâîșțşţ]", word))
        or word in {"si", "de", "cu", "din", "la", "pe", "sunt", "este", "un", "o", "pentru", "in", "ani", "lei"}
        for word in words
    )
    return (
        len(known) > own
        and len(known) >= (1 if len(words) < 3 else 2)
        and any(w not in ENGLISH["shared"] for w in known)
    )


def english(number: int, *, nth: bool = False) -> str:
    if number < 20:
        said = ENGLISH["ones"][number]
    elif number < 100:
        said = ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    else:
        name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
        said = f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if not nth:
        return said
    last = re.split("[ -]", said)[-1]
    return said.removesuffix(last) + (ENGLISH["ordinals"].get(last) or re.sub("y$", "ie", last) + "th")


def english_number(written: str) -> str:
    whole, _, decimals = re.sub(r"[., ](?=\d{3}(?!\d))", "", written).replace(",", ".").partition(".")
    if len(whole) > 9 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    return (
        f"{english(int(year[:2]))} {'hundred' if not tail else f'oh {english(tail)}' if tail < 10 else english(tail)}"
    )


def takes_de(number: int) -> bool:
    """Whether "de" stands between a number and its noun: from 20 up, but not in 101 to 119."""
    return number >= 20 and not 1 <= number % 100 <= 19


def gender(written: str) -> str | None:
    """The gender of a plural by its ending, "f" and "n" with "două", "m" with "doi"."""
    word = written.lower().translate(PLAIN)
    if word in MASCULINE:
        return "m"
    if word in FEMININE or re.search("(?i)[ăâî](?:ri|ni|ți|ţi)$", written):
        return "f"
    if word in NEUTER or NEUTER_END.fullmatch(word):
        return "n"
    if FEMININE_END.fullmatch(word) and not MASCULINE_END.fullmatch(word):
        return "f"
    if word[-1] == "e" and len(word) > 3:
        return "f"
    return "m" if word[-1] == "i" and len(word) > 3 else None


def noun_after(text: str) -> tuple[str | None, bool, bool]:
    """The gender of the plural at the start of a text, whether the writer has "de", and whether the noun is known."""
    lead = re.match(r" de (?:astfel de )?(?=\w)", text)
    rest = text[lead.end() - 1 :] if lead else text
    found = None
    for word in re.findall(r" ?([^\W\d_]+(?:-[^\W\d_]+)*)", re.match(r"(?: [^\W\d_]+(?:-[^\W\d_]+)*)*", rest)[0])[:3]:
        low = word.lower().translate(PLAIN)
        known = low in FEMININE or low in NEUTER or low in MASCULINE
        if low in ADJECTIVES and low != "mari":
            found = found or ("f" if low[-1] == "e" else "m" if low[-2:] == "ti" else None)
            continue
        if low in STOP or (word[0].isupper() and not known) or (VERB_END.fullmatch(low) and not known):
            break
        if low == "mari":
            continue
        return gender(word) or found, bool(lead), known
    return found, bool(lead), False


def one_before(text: str) -> str | None:
    """The gender of the singular after "1", or None when no noun follows."""
    for word in re.findall(r"[^\W\d_]+", re.match(r"(?: [^\W\d_]+(?:-[^\W\d_]+)*)*", text)[0])[:3]:
        low = word.lower().translate(PLAIN)
        if low in {"mare", "mic", "nou", "singur", "simplu", "bun", "tanar", "fost", "intreg"}:
            return "m"
        if low in STOP or word[0].isupper() or len(low) < 2:
            return None
        if low in DATA["masculine_one"]:
            return "m"
        if low in DATA["feminine_one"] or low[-1] in "ae":
            return "f"
        return "m"
    return None


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._ordinals()
        yield from self._dates()
        yield from self._laws()
        yield from self._times()
        yield from self._shares()
        yield from self._money_steps()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "nr. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        yield r"(?<=\d) ?([ap])\.?m(?:\.|(?!\w))|(?<=\d) ?([AP])\.?M(?:\.|(?!\w))", self._half_day
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{SITES}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?![\w])(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        # "Prof. univ. dr." is taken before "dr. Ionescu".
        several = longest_first(word for word in WORDS if re.search(r"[ .].", word))
        yield rf"(?i)(?<![\w.@/&'’-])(?:{several})(?![\w@&'’])", self._word
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "douăzeci și patru din șapte"
        yield r"</?[A-Za-z][^<>\n]{0,80}>|(?<!\w)\d+to\d+[A-Z]\w+", lambda m: m[0]
        yield r"\\u0026(?!\w)", lambda _: "și"
        yield r"(?<![\w.])R\.? ?(?=Moldova(?!\w))", lambda _: "Republica "
        # "Ps. 22,1", "(Lc 18,25)".
        yield (
            rf"(?<![\w.])({longest_first(DATA['gospel'])})\.? ?(?=\d+ ?[,:] ?\d)",
            lambda m: f"{DATA['gospel'][m[1]]} ",
        )
        # The thousands of an English line: "711,372 views".
        yield (
            START + r"(\d{1,3}),(\d{3})(?= (?:views|subscribers|followers|likes|members|users|people)(?!\w))",
            lambda m: self._count(int(m[1] + m[2]), "c"),
        )
        yield r"<3+(?!\d)|(?<=\s)8-?[>)](?=\s|$)", lambda m: m[0]

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<!\w)(?:RO|MD)\d\d(?: ?[A-Z0-9]{4}){5}(?!\w)",
            lambda m: ", ".join(
                " ".join(
                    self._count(int(sign), "c") if sign.isdigit() else sign
                    for sign in m[0].replace(" ", "")[at : at + 4]
                )
                for at in range(0, 24, 4)
            ),
        )
        yield r"(?<![\w*#])\*[\d*#]+#(?!\w)", lambda m: self._dial(m[0])
        yield r"(?<![\w*#.,])\*\d{3,5}(?![\w*#])", lambda m: self._dial(m[0])
        yield (
            rf"{START}(?:{longest_first(DATA['helplines'])}){END}(?! \d)",
            lambda m: (
                self._groups(m[0])
                if CALLED.search(before(m)) and not is_unit(after(m)) and not re.match(r" (?:de )?ori\b", after(m))
                else None
            ),
        )
        yield (
            (
                r"(?:(?<![\w.,/+-])(?<!\d )|(?<=[^\W\d_]{2})(?=\+))\(?(?:\+|00(?=[1-9]))\s?"
                r"(40|373|[17]|\d{2,3})\)?[ .-]?((?:\(0\))?[ .-]?\d(?:[ .()/-]?\d){5,12})(?!\w)"
            ),
            lambda m: f"plus {self._count(int(m[1]), 'c')}, {self._groups(m[2].replace('(0)', ''))}",
        )
        # "0722 123 456", "021/312.34.56", "(022) 23-45-67", "0265 -414.921".
        yield (
            r"(?<![\d.,+-])(?<!\d/)\(?0[2-9]\d{1,2}\)?(?:\s?[-./ ]\s?|)\d(?:[ .-]?\d){4,6}(?!\d|[.,-]\d)",
            lambda m: self._groups(m[0]) if len(re.sub(r"\D", "", m[0])) in {9, 10} and not is_unit(after(m)) else None,
        )
        # Two telephones side by side.
        yield r"(?<=\d[ .-]\d{3}) (?=0\d{3}(?:[ .-]\d{3}[ .-]\d{3}|\d{6})(?!\d))", lambda _: ", "
        # The code of a product: "S-031710-4".
        yield (
            r"(?<![\w-])([A-Z]{1,4})-(\d{4,}(?:-\d+)+)(?![\d-])",
            lambda m: f"{m[1]} " + ", ".join(self._groups(part) for part in m[2].split("-")),
        )
        yield r"(?<!\w)CP:? (\d{6})(?!\w)", lambda m: f"cod poștal {self._groups(m[1])}"
        yield (
            START + r"\d+(?:[ .-]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._groups(m[0])
                if ((CODE.search(before(m)) and len(m[0]) > 3) or (PHONE.search(before(m)) and len(m[0]) > 5))
                and not re.match(rf" ?(?:de |{UNIT}|{MONEYS}|{BIGS}|{MONTH}|{LOWER}+i(?!\w))", after(m))
                and not re.fullmatch(r"\d{1,3}(?:\.\d{3})+|\d\d?[.-]\d\d?[.-]\d{4}|\d{4}-\d\d-\d\d", m[0])
                else None
            ),
        )

    def _english(self) -> Iterable[Step]:
        names = ENGLISH["months"]

        def date(day: str, month: str, year: str | None) -> str | None:
            said = f"{names[MONTHS[month.lower()] - 1]} {english(int(day), nth=True)}"
            return said + (f", {english_year(year)}" if year else "") if is_date(day) else None

        year = r"(?:,? ?(1[5-9]\d\d|20\d\d)(?!\d|[.,:]\d))?"
        yield rf"(?<!\w)({MONTH})\.? (\d\d?)(?:st|nd|rd|th)?(?!\d){year}", lambda m: date(m[2], m[1], m[3])
        yield START + rf"(\d\d?)(?:st|nd|rd|th)? (?:of )?({MONTH})\.?{year}", lambda m: date(m[1], m[2], m[3])
        amount = rf"(\d{{1,3}}(?:, ?\d{{3}})+(?:\.\d+)?|{N})"
        yield START + r"((?:1[5-9]|20)\d\d)" + END, lambda m: english_year(m[1])
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?{amount}" + END,
            lambda m: f"{english_number(m[2].replace(', ', ''))} {ENGLISH['money'][m[1]]}",
        )
        yield (
            rf"{START}{amount}(?:\s?({longest_first(ENGLISH['units'])})(?!\w))?(?!\w|[/.,:]\d)",
            lambda m: english_number(m[1].replace(", ", "")) + (f" {ENGLISH['units'][m[2]]}" if m[2] else ""),
        )

    def _ordinals(self) -> Iterable[Step]:
        """Ordinals: "al 2-lea", "a XII-a", "clasa a 5 a", and the numbers of kings and classes."""
        yield START + r"(\d{1,4})(?:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield START + r"(\d{1,4}|(?-i:[IVXLC]+))(?:\s?[-–]\s?|)lea(?!\w)", lambda m: self._nth(m[1], "m")
        yield (
            START + r"(\d{1,4}|(?-i:[IVXLC]+))(?:\s?[-–]\s?|(?<=\b[aA] \d)\s?|(?<=\b[aA] \d\d)\s?|(?<=\b[aA] [IVX])\s"
            r"|(?<=\b[aA] [IVX]{2})\s|(?<=\b[aA] [IVX]{3})\s)a(?![\w-])",
            lambda m: self._nth(m[1], "f"),
        )
        for kind in "mf":
            names = longest_first(DATA["kings"][kind])
            yield (
                rf"(?<=\w )(?<=[^\W\d_] )({ROMAN})(?![\w'’&-]|\.\w)",
                lambda m, names=names, kind=kind: (
                    self._king(m, kind) if m[1] and re.search(rf"(?<!\w)(?:{names}) $", before(m)) else None
                ),
            )
        yield (
            r"(?:(?<=[^\W\d_] )|(?<=[^\W\d_]\. )(?=[IVX]))(\d|(?-i:[IVX]+))(?![\w'’&-]|[.,/]\d)",
            lambda m: self._stage(m) if FEMALE_LABEL.search(before(m)) else None,
        )
        yield (
            r"(?<=[^\W\d_] )I(?![\w'’&-]|\.\w)",
            lambda m: (
                "întâi"
                if re.search(
                    r"(?i)(?<!\w)(?:etaj|loc|grad|premi|volum|articol|tom|act|titl|trimestr|semestr|an)ul(?:ui)? $",
                    before(m),
                )
                else None
            ),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.-])((?i:{DAY}))\.?({DASH})((?i:{DAY}))(?![-.]\w)(?:\.(?=\s*[a-zăâîșț\d(]|[,;:)]))?",
            lambda m: (
                f"{like(m[1], self._day(m[1]))} până {self._day(m[3])}"
                if (len(m[1]) > 2 and len(m[3]) > 2)
                or (m[1].isupper() and m[3].isupper() and m[1] != m[3])
                or (m[1] in {"lu", "Lu"} and "-" in m[2])
                or re.match(r"[: ,]*(?:\d|ora|orele|între|intre)", after(m))
                else None
            ),
        )
        yield (
            r"(?i)(?<![\w.-])(lu|jo|vi|sb|du)(?=:? (?:[iî]nchis|\d\d?(?:[:.]\d\d)?\s?[-–]\s?\d))",
            lambda m: like(m[1], self._day(m[1])),
        )
        # "Jo 8", "vin. 3 oct.", "sâm. dimineața". "Vin" alone is wine and "mi" is to me.
        yield (
            (
                r"(?<![\w.-])(?i:(lu|jo|vi|sb)\.?|(lun|ma|mar|mi|mie|vin|sa|s[âa]m|du|dum)\.) "
                rf"(?=\d\d?(?:[,;)]|\.?\s*$| (?:{MONTH}|la|ora|și|si)(?!\w)))"
            ),
            lambda m: f"{like(m[1] or m[2], self._day(m[1] or m[2]))} ",
        )
        yield r"(?<![\w.-])(?i:(sâm|sb|dum))\.(?= [a-zăâîșț(])", lambda m: like(m[1], self._day(m[1]))
        yield (
            r"(?<![\w.-])([SDVJ])(?=[ :]{1,2}\d\d?(?:[:.]\d\d)?\s?[-–]\s?\d)",
            lambda m: like(m[1], self._day(m[1])),
        )
        # "Nr. 1234/12.03.2024".
        yield (
            r"(?<=\d)\s?/\s?(\d\d?)\.(\d\d?)\.((?:19|20)\d\d)" + END,
            lambda m: f" din {said}" if (said := self._date(m[1], m[2], m[3])) else None,
        )
        # "2024-05-31", "15.03.2024", "15.IV.2020".
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?=T\d|" + END + ")",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)(?:[/.](\d\d?)\.?)?(?:[/.-]\d{{2,4}})?{DASH}(\d\d?)([/.])(\d\d?)(?:\4(\d{{4}}|\d\d))?"
            + END,
            self._date_range,
        )
        yield (
            rf"(?:{START}|(?<=[a-zăâîșț:]))(\d\d?)\s?([/.-])\s?(\d\d?)\s?\2\s?((?:1[5-9]|20)\d\d)(?!\d|[.,-]\d)",
            lambda m: self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END,
            lambda m: None if SECTION.search(before(m)) else self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)[ .]([IVX]+)[ .]((?:19|20)\d\d)(?!\w)",
            lambda m: self._date(m[1], str(from_roman(m[2])), m[3]),
        )
        # "Sezonul 22/23".
        yield (
            START + r"(\d\d)/(\d\d)" + END,
            lambda m: (
                f"{self._count(int(m[1]), 'c')} {self._count(int(m[2]), 'c')}"
                if SEASON.search(before(m)) and int(m[2]) == (int(m[1]) + 1) % 100
                else None
            ),
        )
        yield (
            START + r"(\d\d?)([./])(\d\d?)(?:\.(?=\s*$|\s))?" + END,
            self._day_month,
        )
        yield (
            START + r"(0?[1-9]|1[0-2])[./]((?:19|20)\d\d)" + END,
            lambda m: (
                f"{self.language.months[int(m[1]) - 1]} {self._count(int(m[2]), 'c')}"
                if not LAW.search(before(m)) and (len(m[1]) == 2 or ON_DAY.search(before(m)))
                else None
            ),
        )
        yield (
            START
            + rf"(\d\d?)(?:{DASH}|( și | si | şi | sau |, | până la | pana la |/))(\d\d?)[ .-]?({MONTH})\.?{YEAR}",
            self._two_days,
        )
        yield START + rf"(\d\d?)[ .-]{{0,2}}({MONTH})(?:\.(?=\s*[a-zăâîșț\d(]|\s?[-–,;)]))?-?{YEAR}", self._named_day
        yield (
            rf"(?<![\w-])(?<!\d )({MONTH})\.? (\d\d?)(?!\d)(?:, ?| )((?:19|20)\d\d)(?!\w|,\d)",
            lambda m: (
                f"{self._day_of(m[2])} {self._month(m[1])} {self._count(int(m[3]), 'c')}" if is_date(m[2]) else None
            ),
        )
        yield (
            (
                r"(?<![\w-])(Ian|Feb|Apr|Iun|Iul|Aug|Sept?|Oct|Nov|Dec)\.? ([1-9]|[12]\d|3[01])"
                r"(?=[,;)]|\.?\s*$|\. [A-ZĂÂÎȘȚ])"
            ),
            lambda m: f"{self._day_of(m[2])} {self._month(m[1])}",
        )
        yield (
            r"(?<![\w-])((?i:ian|febr?|mart?|apr|iun|iul|aug|sept?|oct|nov?i?|dec))\.?[ -]?(?=(?:19|20)\d\d(?!\d))",
            lambda m: f"{self._month(m[1])} ",
        )
        yield (
            r"(?<![\w-])((?i:ian|feb|apr|iun|iul|aug|sept|oct|nov|dec))\.?(?=\s?[-–]\s?(?:ian|feb|mar|apr|mai|iun|iul|aug|sept|oct|n|dec))",
            lambda m: self._month(m[1]),
        )
        # "Anii '90", "anii 80-90", "iarna lui '54".
        yield rf"(?<!\w){QUOTE}(\d\d)(?![\w'’´])", lambda m: self._count(int(m[1]), "c")
        yield START + r"((?:1[1-9]|20)\d\d)\s?([-–/])\s?(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years

    def _laws(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,5})\s?/\s?((?:1[89]|20)\d\d)(?![a-z\d_]|[.,]\d)",
            lambda m: f"{self._count(int(m[1]), 'c')} din {self._count(int(m[2]), 'c')}",
        )
        yield (
            r"(?i)(?<!\w)(art|alin|pct|lit|par)\.? ?\(?(\d+|[a-z])(?:\^(\d))?\)?(?![\w(])(?:\)|(?=[\s.,;:/-]|$))",
            lambda m: (
                None
                if m[0][len(m[1])] not in ". (" or (m[2].isalpha() and m[1].lower() != "lit")
                else cased(m, like(m[1], {**BEFORE_NUMBER, "lit": "litera"}[m[1].lower()]))
                + f" {self._count(int(m[2]), 'c') if m[2].isdigit() else m[2]}"
                + (f" indice {self._count(int(m[3]), 'c')}" if m[3] else "")
            ),
        )
        yield (
            START + r"(\d{1,3})[:,.] ?(\d{1,3})(?:[-–](\d{1,3}))?" + END,
            lambda m: (
                f"{self._count(int(m[1]), 'c')}, verset{'ele' if m[3] else 'ul'} {self._count(int(m[2]), 'c')}"
                + (f" până la {self._count(int(m[3]), 'c')}" if m[3] else "")
                if VERSE.search(before(m))
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._lasting(m[1], 'min')} și {self._number(f'{int(m[2])},{m[3]}', 'f')} secunde",
        )
        yield (
            r"(?:" + START + r"|(?<=\dT))([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)(?!\d)(?:Z|[+]\d\d:?\d\d)?(?!\w)",
            lambda m: (
                f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} și {self._lasting(m[3], 's')}"
                if len(m[1]) == 1
                else self._clock(m[1], m[2]) + ("" if m[3] == "00" else f" și {self._lasting(m[3], 's')}")
            ),
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)|(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + CLOCK + TO + CLOCK + rf"(?![\w%]|[.,:/]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}|de |{MONTH}))",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d)" + END,
            lambda m: f"{self._lasting(m[1], 'min')} și {self._lasting(m[2], 's')}" if RACE.search(before(m)) else None,
        )
        yield (
            START + r"([01]?\d|2[0-4]):([0-5]\d)" + END,
            lambda m: (
                f"{self._count(int(m[1]), 'c')} la {self._count(int(m[2]), 'c')}"
                if RATIO.search(before(m)) and not re.search(r"(?i)(?<!\w)(?:la|ora|de la|până la) $", before(m))
                else self._clock(m[1], m[2])
            ),
        )
        yield (
            START
            + r"([01]?\d|2[0-4])[.,]([0-5]\d)"
            + rf"(?![\w%]|[.,:/-]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}|grade|ori\b))",
            lambda m: (
                self._clock(m[1], m[2])
                if (BY_CLOCK.search(before(m)) and "," not in m[0])
                or (len(m[1]) == 2 and starts_line(m) and re.match(r"\s?[-–]", after(m)))
                or re.search(r"(?i)(?<!\w)(?:ora|orele|orei|ora local[ăa])[ :]{1,2}$", before(m))
                or (
                    len(m[1]) == 2
                    and m[2] in {"00", "15", "30", "45"}
                    and CLOCK_NEAR.search(before(m))
                    and not SECTION.search(before(m))
                )
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\s?h\s?([0-5]\d)(?:\s?(min)\.?)?(?!\w)",
            lambda m: (
                f"{self._lasting(m[1], 'h')} și {self._lasting(m[2], 'min')}" if m[3] else self._clock(m[1], m[2])
            ),
        )
        # "1 ora 31 min", and "la min. 1 ora 31 min" of a film.
        yield (
            (
                r"(?<=\bla )min\.? (?=1 or[aă] (?:(?:și|si) )?\d\d? ?min|\d+ (?:la|până|pana) )"
                r"|(?<=\bla )min\.? (?=\d+ ore \d\d? ?min)"
            ),
            lambda m: "minutul" + (" " if re.match(r"\d+ [lp]", after(m)) else ", "),
        )
        yield START + r"1 or[aă](?= (?:(?:și|si) )?\d\d? ?min)", lambda _: "o oră"
        # Hours are feminine, and one is "ora unu".
        yield (
            START + r"([01]?\d|2[0-4])" + rf"(?![\w%]|[.,:/-]\d| (?:de |{MONTH})|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._count(int(m[1]), "h")
                if re.search(r"(?i)(?<!\w)(?:ora|orele|orei|h)[ :]{1,2}$", before(m))
                or re.match(
                    r" (?:fix|trecut|(?:și|si|şi) (?:jumătate|jumatate|jumate|un sfert)|jumate|f[ăa]r[ăa] un sfert"
                    r"|dimineața|dimineata|seara|noaptea|diseară)(?!\w)",
                    after(m),
                )
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, floors, marks, scores and what else has a slash or a colon."""
        big = rf"(?:\s?({BIGS})|\s?({UNIT}))?"
        yield (
            START + r"(\d\d?)/(\d\d?)" + END,
            lambda m: (
                f"{self._count(int(m[1]), 'c')} din {self._count(int(m[2]), 'c')}" if FLOOR.search(before(m)) else None
            ),
        )
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?!\d){big}{UNIT_STOP}" + r"(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3])),
        )
        yield (
            rf"(?<![\w.,/])(?:(\d+) ?)?([½¼¾⅓⅔]){big}{UNIT_STOP}",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]]),
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d\d?)?) ?/ ?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1], 'c')} din {self._count(int(m[2]), 'c')}"
                if " " in m[0]
                or "." in m[0]
                or RATED.search(before(m))
                or (m[2] == "10" and 4 <= float(m[1].replace(",", ".")) <= 10)
                else None
            ),
        )
        yield (
            START + r"(\d+) ?: ?(\d+(?:[ .]\d{3})*)(?!\d|[.,:/-]\d|[^\W_]| ?=)",
            lambda m: (
                f"{self._number(m[1], 'c')} împărțit la {self._number(m[2], 'c')}"
                if re.search(r"[=+]", before(m)[-12:])
                else f"{self._number(m[1], 'c')}{', ' if int(m[1]) > 999 else ' la '}{self._number(m[2], 'c')}"
            ),
        )
        yield (
            START + rf"{N}(?:/{N})+\s?({UNIT})?(?!\w|[.,:/]\d)",
            self._slashed,
        )

    def _slashed(self, m: re.Match[str]) -> str:
        *firsts, last = re.findall(N, m[0].removesuffix(m[1] or ""))
        said = [self._number(part, "c") for part in firsts]
        return " pe ".join([*said, self._counted(last, *UNITS[m[1]]) if m[1] else self._number(last, "c")])

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        # "2 x 149 lei".
        yield (
            rf"{START}(\d\d?) ?[xX×] ?({N})\s?(?:de )?({MONEYS}){PERS}{UNIT_STOP}",
            lambda m: f"{self._count(int(m[1]), 'f')} ori {self._amount(m[2], m[3])}{self._per(m[4])}",
        )
        yield (
            (
                rf"(?<![^\W_])(-)?(?<!\d )(?<!\d)({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?"
                rf"{big}{PERS}(?!\d|[^\W\d_])"
            ),
            lambda m: (
                ("minus " if m[1] else "")
                + (f"{self._number(m[3], MONEY[m[2]][2])} până la " if m[4] else "")
                + self._amount(m[4] or m[3], m[2], m[5])
                + self._per(m[6])
            ),
        )
        yield (
            rf"{START}(?:({N})(?:\s?{MONEYS})?{TO})?({N}){big}(?:\s(?:de\s)?|\s?)({MONEYS}){PERS}{UNIT_STOP}",
            self._money_last,
        )
        # "65.000 E neg." of adverts.
        yield (
            rf"{START}({N})\s?E(?=\s*(?:$|[,.;\n]|neg))",
            lambda m: self._amount(m[1], "€") if int(self._split(m[1])[0]) >= 50 else None,
        )
        yield r"(?<=[a-z] )(?:RON|ron)(?!\w)|(?<=\bde )(?:RON|EUR|USD|MDL)(?!\w)", lambda m: MONEY[m[0]][1]

    def _sums(self) -> Iterable[Step]:
        # "P+4+M" of a building.
        yield r"(?<=\b[PDSEM])\+(?=[\dEM])|(?<=\b[PDSEM]\+\d)\+(?=[EM]\b)", lambda _: " plus "
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "aproximativ "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈]) ?(?=[\w(-])|(?<=[^\W\d_]) ?(×) ?(?=[^\W\d_])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ?([+*xX×:−-]) ?(?=\d+(?:[.,]\d+)? ?=)"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=[\d%]) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d| ?/ ?zi){SHORT_STOP}"
            ),
            self._size,
        )
        yield (
            START + r"(\d+) ?[xX×](?= ?[^\W\d_]{2}|[^\w\s]|\s?$)",
            lambda m: (
                "o dată"
                if m[1] == "1"
                else ("" if before(m).endswith("de ") else "de ") + self._counted(m[1], "oară", "ori", "f")
            ),
        )
        yield (
            r"(?<=\w) ?[xX×] ?(\d\d?) ?(?:/|pe |ori pe |ori/) ?zi(?!\w)",
            lambda m: f" {'o dată' if m[1] == '1' else 'de ' + self._counted(m[1], 'oară', 'ori', 'f')} pe zi",
        )
        yield (
            r"(?:(?<=[^\W\d_] )|^)[xX×] ?(?=\d)",
            lambda m: (
                # "4 serii x 12 repetări".
                "a câte "
                if re.search(r"\d (?:de )?[^\W\d_]+ $", before(m))
                # "Fibră carbon X45" is a name.
                else None
                if m[0] == "X"
                else "ori "
            ),
        )

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and short forms in front of a number."""
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "numărul "
        yield r"(?<!\w)([Nn])\.? ?(?=(?:1[89]|20)\d\d(?:\)|,|\s?[-–]))", lambda m: like(m[1], "născut în ")
        yield (
            rf"(?<![\w.'’-])((?i:{longest_first(BEFORE_NUMBER)}))(\.?)(:?)\s?(?=\d|[A-Z]?\d|(?<=[.\s])(?:[A-Z]|[IVXLC]+)(?![\w.'’]))",
            self._before_number,
        )
        yield (
            r"(?<![\w.'’&-])(?=[IVXLCDM]{1,9}(?!\w))"
            + ROMAN
            + r"(?:\s?[-–]\s?(?=[IVXLCDM])"
            + ROMAN
            + r")?(?![\w'’&]|[.-]\w)",
            self._roman,
        )
        yield START + r"([2348])[KD](?!\w)", lambda m: f"{self._count(int(m[1]), 'c')} {m[0][-1]}"
        yield (
            (
                r"(?<![\w.,/])([A-Za-zĂÂÎȘȚăâîșț]+)(?:[-–](?!0\d{3})|)(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Za-z]{1,3})?"
                r"(?!\w)(?!,\d|[. ]\d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            START + r"(\d+\.\d\d?)" + END,
            lambda m: (
                " punct ".join(self._number(part, "c") for part in m[1].split("."))
                if SECTION.search(before(m)) and not is_unit(after(m))
                else None
            ),
        )
        yield (
            START + r"802\.(\d\d?)(?=([a-z]{0,2})(?!\w))",
            lambda m: f"opt sute doi punct {self._count(int(m[1]), 'c')}{' ' if m[2] else ''}",
        )
        yield START + r"(\d{1,4})([A-Z])(?![\w²³'’&]|[.-]\w)", self._class

    def _numbers(self) -> Iterable[Step]:
        # "1m60", "40cm30 cm".
        yield (
            START + r"([12]) ?m ?(\d\d)(?:\s?cm)?(?!\w|[.,]\d)",
            lambda m: f"{self._counted(m[1], 'metru', 'metri', 'm')} {self._count(int(m[2]), 'c')}",
        )
        yield (
            START + rf"({N})(cm|mm|kg|ml|km|lei)(?=\d)",
            lambda m: self._counted(m[1], *(UNITS.get(m[2]) or MONEY[m[2]][:3])),
        )
        # "4 pentru nepoți, 1 pentru nași".
        yield (
            START + r"1(?= (?:pentru|dintre)(?!\w))",
            lambda m: "unul" if re.search(r"\d[^\d.]{3,40}[,;] $", before(m)) else None,
        )
        # Copies are feminine, children are not.
        yield (
            START + r"(\d{1,3})(?= copii (?:xerox|legalizate|simple|color|conforme|certificate|alb)(?!\w))",
            lambda m: self._number(m[1], "f") + (" de" if takes_de(int(m[1])) else "") if int(m[1]) > 1 else None,
        )
        # "90-60-90".
        yield (
            START + r"\d{1,3}(?:-\d{1,3}){2,}" + END,
            lambda m: ", ".join(self._count(int(part), "c") for part in m[0].split("-")),
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?(?:[\"”″]|'')(?=[ -]?(\w+)?)",
            lambda m: (
                self._counted(m[1], "inci", "inci", "m")
                if (INCHES.match(m[2] or "") or INCHES.search(before(m)))
                and not re.search(r"(?:^|[\s(])[\"”“„][^\"”]*$", before(m))
                else None
            ),
        )
        yield (
            (
                rf"{START}([-–−](?=\d))?({N})(?:\s?({UNIT}))?(?:{DASH}| până la | pana la | și | si | şi )"
                rf"({N})(?:\s?({BIGS}))?"
                rf"(?:\s?(?:de\s)?({UNIT}){PERS}{UNIT_STOP})?(?!\d|[.,:/]\d|[^\W\d_])"
            ),
            self._range,
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{2,3} ?[GT]B)",
            lambda m: f"{self._count(int(m[1]), 'c')}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"(?:(?<![\w/:-])(?<!\d[.,])|(?<=[A-Za-z][/:])|(?<=\dcm))([-−–+](?=\d)|[-–−] (?=\d+ ?(?:°|grade|%)))?"
                rf"({N})(?:\s?({BIGS}))?"
                rf"(?:[\s-]?(?:de\s)?)({UNIT}){PERS}{UNIT_STOP}"
            ),
            self._unit,
        )
        yield (
            (
                rf"(?:(?<![\w.,/:)-])|(?<=\.\.))([-−–+]) ?(?=\d)({N})(?!\w)(?= ?(?:de )?grade)"
                rf"|(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)"
            ),
            lambda m: (
                f"{'plus' if (m[1] or m[3]) == '+' else 'minus'} {self._agreed(m, m[2] or m[4])}"
                if m[3] or " " not in m[0] or MINUS.search(before(m))
                else None
            ),
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS}){SHORT_STOP}(?=( de )?)",
            lambda m: (
                None
                if m[2] in {"K", "M", "k"} and " " in m[0]
                else self._scaled(m[1], m[2])
                + (
                    ""
                    if m[3] or not noun_after(after(m))[0] or (IN_YEAR.search(before(m)) and "," not in m[1])
                    else " de"
                )
            ),
        )
        yield (
            START + r"(\d\d?) ?['’′](?=\s|[,.;)]|$)",
            lambda m: None if re.search(r"['’‘]", before(m)) else self._lasting(m[1], "min"),
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1], 'c')} plus"
        yield rf"(?:(?<![\w,/])(?<!\d\.)|(?<=[^\W\d_]{{2}}))({N})(?!\d)", lambda m: self._agreed(m, m[1])
        yield rf"(?<=[\d%°])\s?[-–—]\s?(?=\d)|(?<=\d {LOWER}{{3}})[-–](?=\d)", lambda _: " până la "
        yield (
            rf"(?<=[a-zăâîșț\d.])\s?[-–—]\s?(?=\d\d? {MONTH}|{MONTH})",
            lambda m: " până la " if re.search(rf"(?:{MONTH}|\d{{4}})\.?$", before(m)) else None,
        )
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punct "
        yield r"(?<=[A-Za-z%]) ?/ ?(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"(?<=\d)/(?=[a-zăâîșț]{2})", lambda _: " pe "
        yield r"(?<=\d)/(?=[A-Z]{2,4}\b)", lambda _: " "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._count(int(m[0]), "c")

    def _words(self) -> Iterable[Step]:
        # "Kg la 3 lei".
        yield (
            r"(?<![\w./-])(kg|mp|m²|m2)(?= (?:la|cost[aă]|este|e|=) \d)",
            lambda m: (
                None
                if re.search(r"(?i)(?:\d|(?<!\w)(?:pe|per|un|de|câte|cate|la|fiecare)) ?$", before(m))
                else "kilogramul"
                if m[1] == "kg"
                else "metrul pătrat"
            ),
        )
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-]){SHORT_STOP}",
            lambda m: UNITS[m[0].rstrip(".")][0 if re.search(r"(?<!\w)(?:pe|per|un|fiecare) $", before(m)) else 1],
        )
        yield (
            rf"(?<=[a-zăâîșț])/({longest_first(w for w in PER if len(w) > 1 and w[0].isalpha())})(?!\w)",
            lambda m: (
                f" pe {PER[m[1]]}"
                if re.search(rf"(?:\d[^\W\d_]*|\d ?(?:de )?[^\W\d_]+|{MONEYS}|incubație|sute|mii)$", before(m) + "")
                or re.search(r"(?i)(?:lei|euro|ron|ore|km|kg|mg|ml|net|brut)$", before(m))
                else None
            ),
        )
        yield (
            (
                r"(?:(?<![\w.'’])f\.?|(?:^|(?<=\n))F\.) (?=(?:frig|cald\w*|bun[aăei]?|bine|mult[aăeiț]?|mul[tțţ]i"
                r"|frumo\w+|mare|mari|mic[aăi]?|tare|greu|rar|des|pu[tțţ]in\w*|important\w*|rapid\w*|simplu|curat\w*|ieftin\w*"
                r"|scump\w*|aproape)(?!\w))"
            ),
            lambda m: like(m[0], "foarte "),
        )
        yield r"(?<=\d)%", lambda _: " la sută"
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "peste "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "sub "
        yield r"(?:[≥≤]|[<>]=)\s?(?=\d)", lambda m: "cel puțin " if m[0][0] in "≥>" else "cel mult "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield rf"(?<![\w.])([Ss])f\.? ?(?=({UPPER}[\w]+(?: (?:și|si|şi))?))", self._saint
        yield (
            (
                rf"(?<![\w.@/-])((?i:{longest_first(BEFORE_NAME)}))(\.?) ?"
                rf"(?={UPPER}[^\W\d_]|{UPPER}\. ?{UPPER}|[„\"]{UPPER}|\d\d? {MONTH})"
            ),
            self._name_word,
        )
        yield (
            r"(?<![\w.])([Nn])r\.?(?= (?:de|crt)(?!\w))",
            lambda m: like(m[1], "număr" if ONE_OF.search(before(m)) else "numărul"),
        )
        yield (
            r"(?<![\w.])Nr\.? (?=[^\W\d_]{3})",
            lambda m: "Număr " if starts_line(m) else None,
        )
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?<=\.)(?=[^\W_]|\s|[^\w@&'’.]|$)", self._word
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?![\w@&'’]|[-.]\w|/\w\w?(?!\w))", self._word

    # ---- numbers in words ----

    def _count(self, number: int, kind: str) -> str:
        """The words for a number. The noun is masculine, feminine or neuter; "c" is counting, "h" an hour.

        The table says "șasezeci" and "o sută cinci de mii" where people say "șaizeci" and "o sută cinci mii".
        """
        if number == 1:
            return {"m": "un", "n": "un", "f": "o"}.get(kind, "unu")
        if number >= 10**12:
            return self._spell(str(number))
        for size, one, many, own in (
            (10**9, "un miliard", "miliarde", "n"),
            (10**6, "un milion", "milioane", "n"),
            (1000, "o mie", "mii", "f"),
        ):
            if number >= size:
                top, rest = divmod(number, size)
                said = one if top == 1 else f"{self._count(top, own)} {'de ' if takes_de(top) else ''}{many}"
                return said + (f" {self._tail(rest, kind)}" if rest else "")
        return self._tail(number, kind)

    def _tail(self, number: int, kind: str) -> str:
        if number > 999:
            return self._count(number, kind)
        said = self.count(number, f"%spellout-cardinal-{'masculine' if kind in 'mc' else 'feminine'}")
        said = said.replace("șasezeci", "șaizeci")
        return re.sub(r"\buna$", "unu", said) if kind in "nh" else said

    def _spell(self, digits: str) -> str:
        return " ".join(self._count(int(digit), "c") for digit in digits if digit.isdigit())

    def _dial(self, written: str) -> str:
        """The signs of "*100#", which telephone companies use."""
        names = {"*": "steluță", "#": "diez"}
        return " ".join(names.get(sign) or self._spell(sign) for sign in written)

    def _groups(self, written: str) -> str:
        """The writer's groups digit by digit, or groups of three."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            first = 4 if len(digits) == 10 else 3
            parts = [digits[:first], *(digits[at : at + 3] for at in range(first, len(digits), 3))]
            if len(parts[-1]) == 1:
                parts[-2:] = [parts[-2] + parts[-1]]
        return ", ".join(self._spell(part) for part in parts)

    @staticmethod
    def _split(written: str, unit: str = "") -> tuple[str, str]:
        """The whole part and the decimals of a number as people write it."""
        digits = written.replace(" ", "")
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
            digits = digits.replace(".", "")
        elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", digits) or (
            re.fullmatch(r"[1-9]\d{0,2},(?:\d\d0)", digits)
            and (digits.endswith("000") or (len(digits) > 5 and not unit))
        ):
            digits = digits.replace(",", "")
        whole, _, decimals = digits.replace(".", ",").partition(",")
        return whole, decimals

    def _number(self, written: str, kind: str, unit: str = "") -> str:
        whole, decimals = self._split(written, unit)
        if whole[0] == "0" and len(whole) > 1:
            return self._spell(whole + decimals)
        if not decimals:
            return self._count(int(whole), kind)
        first = "unu" if whole == "1" else self._count(int(whole), kind)
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        return f"{first} virgulă {self._count(int(decimals), 'c') if short else self._spell(decimals)}"

    def _counted(self, written: str, one: str, many: str, kind: str) -> str:
        """A number with its noun: "un metru", "doi metri", "douăzeci de metri"."""
        whole, decimals = self._split(written, one)
        if kind == "c":
            return f"{self._number(written, 'c')} {many}"
        # "3,00 m" is three metres.
        if len(decimals) > 1 and not decimals.strip("0"):
            written, decimals = whole, ""
        said = self._number(written, kind, one)
        if decimals:
            return f"{said} {many}"
        return f"{said} {one}" if int(whole) == 1 else f"{said} {'de ' if takes_de(int(whole)) else ''}{many}"

    def _scaled(self, written: str, big: str) -> str:
        one, many, kind = BIG[big]
        return self._counted(written, one, many, kind)

    def _agreed(self, m: re.Match[str], written: str) -> str:
        """A number with the gender of the noun after it, and "de" where the writer left it out."""
        ahead, follows = rules.ahead(m.string, m.start()), after(m)
        whole, decimals = self._split(written, "x" if is_unit(follows) else "")
        if written.isdigit() and (len(written) > 6 or (written[0] == "0" and len(written) > 1)):
            return self._groups(written)
        number = int(whole)
        if number == 1 and not decimals:
            named = NEAR_LABEL.search(ahead) or re.search(r"[^\s.!?] [A-ZĂÂÎȘȚ][\w-]+ $", ahead)
            return self._count(1, (not named and one_before(follows)) or "c")
        kind, has_de, known = noun_after(self._plain_noun(m, follows) if number < 20 else follows)
        is_year = written.isdigit() and 1500 <= number <= 2099 and (IN_YEAR.search(ahead) or not known)
        if is_year:
            return self._count(number, "c")
        labelled = NEAR_LABEL.search(ahead) and not has_de
        # "Ne vedem la 12" has an hour.
        if not kind and number <= 24 and re.search(r"(?i)(?<!\d )(?<!\w)la $", ahead) and written.isdigit():
            return self._count(number, "h")
        if not kind or (labelled and not known):
            kind = "m" if BY_MASCULINE.search(ahead) else "f" if BY_FEMININE.search(ahead) else "c"
            return self._number(written, kind)
        said = self._number(written, kind)
        if has_de or decimals or labelled or not takes_de(number):
            return said
        # After a name the number belongs to it: "BMW 320 negre".
        last = re.search(r"(\S+) $", ahead)
        named = last and re.match(r"[A-ZĂÂÎȘȚŞŢ]", last[1]) and re.search(r"[^\s.!?:|\"„”•–-] \S+ $", ahead)
        shared = known or not re.match(r" \w+(?:[aiu]te|[aiu][tțţ]i|bil[ei]|ând|ind)(?!\w)", follows)
        if not shared:
            return said
        if (named or DEVICE.search(ahead)) and not OPENER.search(ahead) and not known:
            return said
        return f"{said} de"

    @staticmethod
    def _plain_noun(m: re.Match[str], follows: str) -> str:
        """The noun of a list, "- 2 Soiuri de monarda", has a capital and is no name."""
        return (
            follows[:2].lower() + follows[2:]
            if starts_line(m) and re.match(rf" {UPPER}{LOWER}{{2}}", follows)
            else follows
        )

    def _nth(self, digits: str, kind: str) -> str | None:
        """What stands after "al" and "a": "doilea", "doua"."""
        if not digits.isdigit() and not re.fullmatch(ROMAN, digits):
            return None
        number = int(digits) if digits.isdigit() else from_roman(digits)
        if number == 0:
            return None
        if number == 1:
            return "întâilea" if kind == "m" else "întâia"
        said = self.count(number, f"%spellout-ordinal-{'masculine' if kind == 'm' else 'feminine'}")
        return re.sub(r"^al? ", "", said).replace("șasezec", "șaizec")

    def _king(self, m: re.Match[str], kind: str) -> str | None:
        """The number of "Carol I" is "întâi", and that of "Carol II" "al doilea"."""
        digits = m[1]
        # "Andrei V." has the first letter of a name.
        if (digits in "VXLCDM" and after(m)[:1] == ".") or re.match(r"\.(?:,|\s*[a-zăâîșț])", after(m)):
            return None
        return "întâi" if digits == "I" else f"{'al' if kind == 'm' else 'a'} {self._nth(digits, kind)}"

    def _stage(self, m: re.Match[str]) -> str | None:
        """The number of "clasa I", "etapa II", "clasa 9"."""
        if m[1].isdigit():
            if not re.search(r"(?i)clasa $", before(m)) or m[1] == "0":
                return None
            return "întâi" if m[1] == "1" else f"a {self._nth(m[1], 'f')}"
        if not re.fullmatch(ROMAN, m[1]) or re.match(r"\s?[-–]\s?[IVX]", after(m)):
            return None
        return "întâi" if m[1] == "I" else f"a {self._nth(m[1], 'f')}"

    def _points(self, version: str) -> str:
        return " punct ".join(self._count(int(part), "c") for part in version.split("."))

    # ---- days and hours ----

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower()] - 1]

    @staticmethod
    def _day(name: str) -> str:
        return DAYS[name.lower()]

    def _day_of(self, day: str) -> str:
        """The first of a month is "întâi"."""
        return "întâi" if int(day) == 1 else self._count(int(day), "c")

    def _of(self, year: str | None) -> str:
        if not year:
            return ""
        return f" {self._count(int(year if len(year) == 4 else ('19' if int(year) > 40 else '20') + year), 'c')}"

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        return f"{self._day_of(day)} {self.language.months[int(month) - 1]}{self._of(year)}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, _sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if not year and (len(last_month) < 2 or not ON_DAY.search(before(m)) or CLOCK_NEAR.search(before(m))):
            return None
        first = self._date(day, month) if month else self._day_of(day)
        return f"{first}{self._joint(m, 3)}{self._date(last, last_month, year)}"

    def _day_month(self, m: re.Match[str]) -> str | None:
        on_weekday = re.search(rf"{FULL_DAY},? $", before(m))
        if not is_date(m[1], m[3]):
            return None
        # "Pe 1.7" is a day: decimals have a comma.
        if len(m[3]) < 2 and (
            m[2] == "/" or not re.search(rf"(?i)(?<!\w)(?:pe|data(?: de)?|{FULL_DAY},?) $", before(m))
        ):
            return None
        if m[2] == "." and BY_CLOCK.search(before(m)) and not on_weekday:
            return None
        dated = re.search(
            rf"(?i)(?:(?<!\w)(?:data|data de|pe|din|până pe|termen|{FULL_DAY})[ :,]{{1,2}})$", before(m)
        ) or (m[3][0] == "0" and re.search(r"(?i)(?<!\w)(?:până|pana|de) la $", before(m)))
        dated = dated or (
            m[2] == "."
            and (
                (int(m[1]) > 12 and re.search(r"(?i)(?<!\w)[îi]n $", before(m)))
                or (int(m[1]) > 24 and re.match(r": ", after(m)))
            )
        )
        if (
            not dated
            or is_unit(after(m))
            or noun_after(after(m))[0]
            or (m[2] == "/" and int(m[1]) < 10 and m[1][0] != "0" and int(m[3]) in {10, 12} and RATED.search(before(m)))
        ):
            return None
        end = "." if m[0].endswith(".") and re.match(r"\s*$|\s+[A-ZĂÂÎȘȚ]", after(m)) else ""
        return f"{self._date(m[1], m[3])}{end}"

    def _two_days(self, m: re.Match[str]) -> str | None:
        first, joint, last, month, year = m.groups()
        if not is_date(first) or not is_date(last) or not self._is_month(m, month, year):
            return None
        joint = " spre " if joint == "/" else joint or self._joint(m, 3)
        return f"{self._day_of(first)}{joint}{self._day_of(last)} {self._month(month)}{self._of(year)}"

    def _named_day(self, m: re.Match[str]) -> str | None:
        if not is_date(m[1]) or not self._is_month(m, m[2], m[3]):
            return None
        return f"{self._day_of(m[1])} {self._month(m[2])}{self._of(m[3])}"

    @staticmethod
    def _is_month(m: re.Match[str], month: str, year: str | None) -> bool:
        """Whether a month is meant: "cei 3 mai mari", "1 mar rosu" and "2 noi reguli" have none."""
        low, follows = month.lower(), after(m)
        if year or low not in {"mai", "mar", "noi"}:
            return True
        if low == "mai":
            word = re.match(r" ([^\W\d_]+)", follows)
            return (
                month != "mai"
                or not word
                or word[1][0].isupper()
                or len(word[1]) < 3
                or word[1].lower() in STOP - {"mult", "multe", "multi", "putin", "putine", "bine", "devreme", "tarziu"}
            )
        return m[0].endswith(".") or re.match(r"\.? ?\d{4}", follows) is not None

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if (len(last) == 2 and (int(last) <= int(first[2:]) or " " in m[0])) or (
            len(last) == 4 and not re.match(r"1[1-9]|20", last)
        ):
            return None
        if sign == "/" and LAW.search(before(m)):
            return None
        joint = " " if sign == "/" else self._joint(m, 3)
        return self._count(int(first), "c") + joint + self._count(int(last), "c")

    def _clock(self, hour: str, minutes: str | None) -> str:
        said = self._count(int(hour), "h")
        if not minutes or minutes == "00":
            return said
        return f"{said} și {self._lasting(minutes, 'min') if int(minutes) < 10 else self._count(int(minutes), 'n')}"

    @staticmethod
    def _half_day(m: re.Match[str]) -> str | None:
        """The words of "9:39 am". "La 5 am sedinta" has the verb."""
        hour = re.search(r"(?<![\d.,:])(\d\d?)([:.]\d\d)?$", before(m))
        if (
            not hour
            or int(hour[1]) > 12
            or (m[0].strip() == "am" and (not hour[2] or re.match(r" [a-zăâîșț]", after(m))))
        ):
            return None
        end = "." if m[0][-1] == "." and re.match(r"\s*$|\s+[A-ZĂÂÎȘȚ]", after(m)) else ""
        if (m[1] or m[2]).lower() == "a":
            return f" dimineața{end}"
        return f" {'seara' if 6 <= int(hour[1]) < 12 else 'după-amiaza'}{end}"

    def _lasting(self, digits: str, unit: str) -> str:
        return self._counted(str(int(digits)), *UNITS[unit])

    @staticmethod
    def _joint(m: re.Match[str], last: int) -> str:
        """The word between two ends: what stands there, or "și" after "între"."""
        written = re.search(r"\s(și|si|şi)\s$", m.string[: m.start(last)][-12:])
        return f" {written[1]} " if written else " și " if BETWEEN.search(before(m)) else " până la "

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, last, last_minutes = m.groups()
        near = BY_CLOCK.search(before(m))
        colon = ":" in m[0]
        if re.search(r"\s(?:și|si|şi)\s", m[0]) and not (
            minutes or last_minutes or re.search(r"(?i)orele $", before(m))
        ):
            return None
        if not minutes and not last_minutes:
            hours = re.search(
                rf"(?i)(?<!\w)(?:ora|orele|orelor|program\w*|orar|{FULL_DAY}|[lsdvj])[ :,]{{1,2}}$", before(m)
            )
            return self._count(int(hour), "h") + self._joint(m, 3) + self._count(int(last), "h") if hours else None
        quarters = {minutes, last_minutes} <= {"00", "15", "30", "45"} and "," not in m[0]
        if not colon and not near and not (minutes and last_minutes and (quarters or CLOCK_NEAR.search(before(m)))):
            return None
        return self._clock(hour, minutes) + self._joint(m, 3) + self._clock(last, last_minutes)

    # ---- money, units and shares ----

    def _amount(self, written: str, money: str, big: str | None = None) -> str:
        one, many, kind, coin, coins, coin_kind = MONEY[money]
        if big:
            return f"{self._scaled(written, big)} de {many}"
        whole, decimals = self._split(written)
        if len(decimals) != 2:
            return self._counted(written, one, many, kind)
        said = [self._counted(whole, one, many, kind)] if int(whole) or decimals == "00" else []
        if decimals != "00":
            said.append(self._counted(str(int(decimals)), coin, coins, coin_kind))
        return " și ".join(said)

    @staticmethod
    def _per(what: str | None) -> str:
        return f" pe {PER.get(what, what)}" if what else ""

    def _money_last(self, m: re.Match[str]) -> str | None:
        one, two, big, money, per = m.groups()
        kind = MONEY[money][2]
        if one and re.search(r"\s(?:și|si|şi)\s", m[0]) and not BETWEEN.search(before(m)):
            return None
        first = f"{self._number(one, kind if not big else BIG[big][2])}{self._joint(m, 2)}" if one else ""
        return first + self._amount(two, money, big) + self._per("ml." if per == "ml" else per)

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int) -> Said:
        """The words of "1/2 kg" are "o jumătate de kilogram", "2 1/2 kg" "două kilograme și jumătate"."""
        big, unit = m.groups()[-2:]
        noun = BIG[big] if big else UNITS.get(unit)
        parts = {
            2: ("o jumătate", ""),
            3: ("o treime", "treimi"),
            4: ("un sfert", "sferturi"),
            5: ("o cincime", "cincimi"),
            8: ("o optime", "optimi"),
            10: ("o zecime", "zecimi"),
        }
        if top >= bottom or bottom not in parts:
            return None
        if bottom > 4 and top > 1 and not (noun or whole or re.match(r" din?\b", after(m))):
            return None
        said = parts[bottom][0] if top == 1 else f"{self._count(top, 'f')} {parts[bottom][1]}"
        if whole:
            if noun:
                return f"{self._counted(whole, *noun)} și {said.removeprefix('o ') if bottom == 2 else said}"
            half = said.removeprefix("o ") if bottom == 2 else said
            follows = re.match(rf" {LOWER}{{3,}}", after(m))
            if follows and noun_after(after(m))[0]:
                return f"{self._agreed(m, whole)}{follows[0]} și {half}", m.end() + follows.end()
            return f"{self._agreed(m, whole)} și {half}"
        if re.search(r"(?i)(?<!\w)(?:o|un|\d (?:și|si|şi)) $", before(m)):
            return said.partition(" ")[2]
        if noun:
            return f"{said} de {noun[0]}"
        return said + (" de" if re.match(rf" (?!(?:de|din)\b){LOWER}{{4,}}", after(m)) and one_before(after(m)) else "")

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        # "6 x 1,5 l".
        if (
            one.isdigit()
            and 1 < int(one) < 25
            and not (unit_one or three)
            and unit in {"l", "L", "ml", "kg", "g", "gr"}
        ):
            return f"{self._count(int(one), 'f')} ori {self._counted(two, *UNITS[unit])}"
        # "1 cp x 3/zi", "3x12 genuflexiuni".
        if unit_one == "cp" and one.isdigit() and int(one) < 10:
            unit_one = "cpr"
        if not (unit_one or unit_two or three or unit) and re.match(
            r" (?:genuflex|flot[aă]ri|abdomen|repet[aă]ri|rep\b|trac[tț]iuni|fand[aă]ri)", after(m)
        ):
            return f"{self._number(one, 'c')} a câte {self._number(two, noun_after(after(m))[0] or 'f')}"
        for number, own in ((one, unit_one), (two, unit_two or (None if three else unit)), (three, unit)):
            if number:
                said.append(self._counted(number, *UNITS[own]) if own else self._number(number, "c", "x"))
        mixed = unit_one and unit and unit_one != unit and not three
        mixed = mixed or (
            unit and not three and re.search(r"(?i)(?:tablete|comprimate|capsule|plicuri|pliculețe) $", before(m))
        )
        return (" ori " if mixed else " pe ").join(said)

    def _unit(self, m: re.Match[str]) -> Said:
        sign, number, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        spaced = " " in m[0].strip("+-–− ")[len(number) :]
        if (
            len(unit) == 1
            and unit.isalpha()
            and (
                DEVICE.search(ahead)
                or (spaced and unit in "AVvNJHtw" and (STREET.search(ahead) or NEAR_LABEL.search(ahead)))
            )
        ):
            return None
        if unit == "A" and (STREET.search(ahead) or NEAR_LABEL.search(ahead) or re.search(r"[A-ZĂÂÎȘȚ]\w* $", ahead)):
            return None
        # The house number stands once more in the text, there with its street.
        if unit == "A" and any(
            re.search(
                r"(?i)(?<!\w)(?:str|strada|bd|bulevardul|calea|aleea|nr)(?!\w)[^,;!?\n\d]{0,40}$",
                m.string[: at.start()],
            )
            for at in re.finditer(re.escape(m[0]), m.string)
        ):
            return f"{self._count(int(number), 'c')} A" if number.isdigit() else None
        if (
            unit in {"loc", "set", "ex", "to", "cam", "exp", "cut"}
            and not re.match(r"\s*(?:$|[.,;)\n]|\d)", follows)
            and number != "1"
            and m[0][-1] != "."
        ):
            return None
        if unit == "cp" and number.isdigit() and int(number) < 10:
            unit = "cpr"
        if unit in {"gr", "Gr", "gr."} and re.match(r" ?C(?!\w)", follows):
            return f"{self._counted(number, *UNITS['°'])} Celsius", m.end() + follows.index("C") + 1
        if unit in {"gr", "Gr", "gr."} and re.search(r"(?i)(?:spal\w*|temperatur\w*|cuptor\w*)[^.!?\n]{0,20}$", ahead):
            unit = "°"
        if unit == "ml" and (LINEAR.match(follows) or LINEAR.search(ahead)):
            return self._counted(number, "metru liniar", "metri liniari", "m")
        if unit == "MP" and not CAMERA.search(ahead) and not CAMERA.match(follows):
            unit = "mp"
        if unit in {"J", "N"} and not spaced:
            return None
        lead = {"+": "plus ", None: ""}.get(sign and sign.strip(), "minus ")
        if sign and " " in m[0][: len(sign)] and not MINUS.search(ahead):
            return None
        noun = UNITS[unit]
        said = (
            f"{self._scaled(number, big)} {'' if noun[2] == 'c' else 'de '}{noun[1]}"
            if big
            else self._counted(number, *noun)
        )
        return f"{lead}{said}{self._per(per)}"

    def _range(self, m: re.Match[str]) -> Said:
        sign, one, own, two, big, unit, per = m.groups()
        if own and own != unit:
            return None
        ahead, follows = before(m), after(m)
        # "40% – 28%" is a result.
        if own == "%" and not BETWEEN.search(ahead) and int(self._split(one)[0]) > int(self._split(two)[0]):
            return f"{self._counted(one, *UNITS[own])} – ", m.start(4)
        dashed = re.fullmatch(rf"{re.escape(one)}{DASH}{re.escape(two)}", m[0].removeprefix(sign or ""))
        joined = re.search(r"\s(?:și|si|şi)\s", m[0])
        if joined and not BETWEEN.search(ahead) and not (unit and UNITS[unit][2] != "c"):
            return None
        if DEVICE.search(ahead):
            return None
        first, last = self._split(one)[0], self._split(two)[0]
        # "2019 – 15 cazuri, 2020 – 14".
        if re.fullmatch(r"(?:19|20)\d\d", one) and dashed and " " in m[0] and int(last) < 100 and not unit:
            return f"{self._count(int(one), 'c')} – ", m.start(4)
        noun, has_de, _ = noun_after(follows)
        if dashed and not (big or unit) and one.isdigit() and two.isdigit() and len(two) < 3:
            falls = int(one) >= int(two)
            if (falls and len(one) < 3) or ((one == "0" or SCORE.search(ahead)) and not noun and " " not in m[0]):
                return f"{self._count(int(one), 'c')} la {self._count(int(two), 'c')}"
        kind = UNITS[unit][2] if unit else BIG[big][2] if big else noun or "c"
        start = {"f": "una"}.get(kind, "unu") if first == "1" and not self._split(one)[1] else self._number(one, kind)
        end = self._scaled(two, big) if big else ""
        if not big:
            end = self._counted(two, *UNITS[unit]) if unit else self._number(two, kind)
        elif unit:
            end += f" {'' if kind == 'c' else 'de '}{UNITS[unit][1]}"
        if (
            noun
            and not (unit or has_de)
            and (big or (takes_de(int(last)) and "," not in two))
            and not LABEL.search(ahead)
        ):
            end += " de"
        # "2-3 zile" is "două-trei zile".
        hyphen = own is None and m.string[m.end(2) : m.start(4)].strip() in {*"-–—−"}
        near = (
            hyphen
            and one.isdigit()
            and two.isdigit()
            and int(two) - int(one) == 1
            and int(two) < 11
            and (noun or unit or big)
        )
        near = near or (hyphen and re.search(r"(?i)(?:până|pana) la $", ahead))
        joint = "-" if near and not BETWEEN.search(ahead) else self._joint(m, 4)
        return f"{'minus ' if sign else ''}{start}{joint}{end}{self._per(per)}"

    # ---- letters and words ----

    def _before_number(self, m: re.Match[str]) -> str | None:
        short, stop, colon = m[1].lower(), m[2], m[3]
        follows = after(m)
        digit = follows[:1].isdigit()
        if short in DATA["dot_needed"] and not stop:
            return None
        if short in {"p", "h", "gr", "al", "ca", "no", "km", "cam", "max", "min"} and not digit:
            return None
        if short in {"km", "h", "et", "bl", "sc", "min", "gr", "pct", "cl", "cam", "buc"} and re.search(
            r"(?<![^\W_])\d+\s?$", before(m)
        ):
            return None
        if short == "bl" and not stop and not digit and len(follows) > 1 and follows[1:2].isalpha():
            return None
        if short in {"cod", "bloc", "sector"} and m[1] != m[1].lower() and not digit:
            return None
        if short == "h" and m[0] == m[1] and not AFTER_HOUR.search(before(m)):
            return None
        if m[1] == "H" or (short == "h" and re.match(r"\d{3}", follows)) or (short == "art" and not digit):
            return None
        said = BEFORE_NUMBER[short]
        if short == "ap" and re.match(r"\d (?:de )?cam", follows):
            said = "apartament"
        if said == "numărul" and ONE_OF.search(before(m)):
            said = "număr"
        if short == "min" and (
            re.search(r"(?i)(?<!\w)(?:în|in|din|după|dupa) $", before(m))
            or re.match(r"\d\d?(?:\+\d)?(?:$|[,:)\n]| a )", follows)
        ):
            said = "minutul"
        if short == "st" and not digit:
            said = "stadiul"
        if short == "str" and re.match(r"\d", follows) is None:
            return None
        if short == "diam" and not colon:
            said = "diametrul de"
        # "pag. 64-67", "ex. 3 și 5".
        many = {"pagina": "paginile", "exercițiul": "exercițiile"}.get(said)
        if many and re.match(r"\d+(?:\s?[-–]\s?\d|(?:, ?\d+)* (?:și|si|şi) \d+(?![\w,.]\w))", follows):
            said = many
        return f"{cased(m, like(m[1], said))}{colon} "

    def _roman(self, m: re.Match[str]) -> str | None:
        first, last = m[1], m[2]
        if not first or (m[0][-1] in "-–"):
            return None
        near = ROMAN_NEAR.search(before(m)) or FEMALE_LABEL.search(before(m))
        if last:
            rising = set(first + last) <= set("IVX") and len(first + last) > 2 and from_roman(first) < from_roman(last)
            if not near and not rising:
                return None
            return f"{self._count(from_roman(first), 'c')}{self._joint(m, 2)}{self._count(from_roman(last), 'c')}"
        if not near and (
            len(first) < 2 or not set(first) <= set("IVX") or (first in {"XX", "XXX", "XI", "IX"} and is_english(m))
        ):
            return None
        if not near and re.search(r"(?:mărimea|marimea|măsura|size) $", before(m)):
            return None
        return self._count(from_roman(first), "c")

    def _code(self, m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters.islower() and letters + digits in UNITS and re.match(r"\s|$|[,.;)]", after(m)):
            return UNITS[letters + digits][1]
        low = letters.lower()
        if letters in UNITS and re.search(r"\d ?$", before(m)):
            return None
        if letters == "X" and re.search(r"[^\W\d_] $", before(m)):
            return f"X {self._count(int(digits), 'c')}"
        if low == "x":
            return f"ori {self._count(int(digits), 'c')}"
        if (low in BEFORE_NUMBER and low not in {"p", "h", "s", "î"}) or letters in MONEY:
            return None
        if len(letters) > 2 and letters[1:].islower() and (last or after(m)[:1] in "/:-"):
            return None
        said = self._count(int(digits), "c") if digits[0] != "0" and len(digits) < 5 else self._groups(digits)
        if points:
            said += f" punct {self._points(points)}"
        return f"{letters} {said}{f' {last}' if last else ''}"

    def _class(self, m: re.Match[str]) -> str | None:
        """The letter of "6B", "4G" and "nr. 21A". A unit stays one, if no street is before it."""
        if m[2] in {*UNITS, *BIG} and not STREET.search(before(m)) and m[2] != "G":
            return None
        return f"{self._count(int(m[1]), 'c')} {m[2]}"

    @staticmethod
    def _saint(m: re.Match[str]) -> str | None:
        for said, names in DATA["saint"].items():
            if re.match(rf"(?:{longest_first(names)})(?!\w)", re.sub("si|şi", "și", m[2])):
                return cased(m, like(m[1], f"{said} "))
        return cased(m, like(m[1], "sfântul "))

    @staticmethod
    def _name_word(m: re.Match[str]) -> str | None:
        short, stop = m[1].lower(), m[2]
        if not stop and (short not in DATA["no_dot_name"] or (m[1].isupper() and len(m[1]) > 1)):
            return None
        if short in {"s", "min", "sc", "ep", "st"} and (m[1][0].isupper() or re.search(r"\d ?$", before(m))):
            return None
        said = BEFORE_NAME[short]
        if short in {"dr", "prof"} and re.search(r"(?i)(?<!\w)(?:cu|la|pe|de|prin) $", before(m)):
            said += "ul"
        return cased(m, like(m[1], f"{said} "))

    @staticmethod
    def _word(m: re.Match[str]) -> str | None:
        written = m[0]
        low = written.lower()
        if low in DATA["lower_only"] and written != low:
            return None
        if low in {"k", "dc", "vb", "nb", "tb"} and re.search(r"\d ?$", before(m)):
            return None
        follows = after(m)
        if low == "et." and re.match(" al", follows):
            return None
        # "Sapa bate, prețurile scad." has the verb, and the noun before a stop is no short form.
        if low in DATA["inside_only"] and re.match(rf"\s*(?:$|\n|[„\"(]?{UPPER})", follows):
            return None
        said = cased(m, WORDS[low])
        if low in {"dec.", "mob."} and FLAT.search(before(m)):
            said = {"dec.": "decomandat", "mob.": "mobilat"}[low]
        elif low == "mob." and re.match(r" [a-zăâîșț]", follows):
            said = "mobilă"
        # The DNA is an office.
        if low == "dna" and not re.match(
            r" (?:prof|dir|dr\b|doct|[îi]nv|ing|avoc|primar|ministr|asist|președ|presed)", follows
        ):
            return None
        if said.startswith("numărul") and ONE_OF.search(before(m)):
            said = f"număr{said.removeprefix('numărul')}"
        if written.isupper() and low[-1] != "." and len(low) > 1 and low not in {"etc", "nr"}:
            return None
        # The stop that also ends the sentence stays.
        ends = low[-1] == "." and re.match(r"\s*$|\s*\n", follows)
        ends = ends or (low in DATA["can_end"] and re.match(rf"\s+[„\"(]?{UPPER}", follows))
        return like(written, said) + ("." if ends else "")
