"""Hebrew: the number takes the gender of the noun after it, and stands in the feminine alone."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, BIG_MONEY, PER = (DATA[name] for name in ("units", "money", "big", "bigmoney", "per"))
WORDS, NAMES, MONTHS, NEAR, ENGLISH = (DATA[name] for name in ("words", "names", "months", "near", "english"))
F_MANY, M_MANY, M_ONE, F_ONE, WITH_HE = (
    set(DATA["nouns"][name]) for name in ("f_many", "m_many", "m_one", "f_one", "with_he")
)
WITH_SHIN, WITH_PREFIX = set(DATA["nouns"]["with_shin"]), set(DATA["nouns"]["with_prefix"])
KEPT = DATA["kept"]
STOP, WOMEN = set(DATA["stop"]), set(DATA["women"])
BARE_ENGLISH = {word for word in NEAR["english"] if word != "a"}

# Stands between a prefix and its number: "ב-5" is one word, and its hyphen is not said.
M = "\u2060"
QUOTE, TICK = r"(?:[\"״”“″]|''|׳׳|’’)", r"['׳’‘´`′]"


def written(word: str, gap: str = "") -> str:
    """A pattern for a short form with any of the signs that people use for its quote mark."""
    signs = {'"': rf"(?:{gap}{QUOTE}{gap}|{TICK})", "'": TICK}
    return "".join(signs.get(sign) or re.escape(sign) for sign in word)


def either(words: Iterable[str], gap: str = "") -> str:
    return "|".join(written(word, gap) for word in sorted(words, key=len, reverse=True))


def plain(word: str) -> str:
    """A short form as it stands in the lists."""
    word = re.sub(TICK, "'", re.sub(rf"\s?{QUOTE}\s?", '"', word))
    # "ע'י" with one stroke is "ע״י".
    return re.sub("(?<=[א-ת])'(?=[א-ת]$)", '"', word)


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list, with any prefix, and what may stand between it and the place."""
    return re.compile(rf"(?<!\w)[ושהכלבמ]{{0,3}}(?:{either(NEAR[kind])})(?!\w){rest}$")


# A number: "1,200,000", "1.200.000", "1 200 000", "20, 000", "12", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?:,\d{3})+(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\d)"
    r"|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:\.\d+)?"
    r"|[1-9]\d{0,2}, 000(?!\d)|\d+(?:\.\d+|,\d{1,2}(?!\d))?)"
)
START, END = (
    # "מחיר10" is written without a space too.
    r"(?:(?<![\w/])|(?<=[א-ת]{2}))(?<!\d[.,:–—−־-])(?<![A-Za-z]-)",
    # "5ילדים" is written without a space, but "21א" is a house.
    rf"(?![A-Za-z\d²³]|[א-ת]{{1,2}}(?!\w|{QUOTE}[א-ת])|[.,:/־-]\d)",
)
DASH = r"\s?[-–—−־]\s?"
UNIT = rf"(?:{either(UNITS, ' ?')})(?:(?<=[%°‰º˚²³℃⁰])|(?![\w²³]|{QUOTE}\w|(?<=עמ{TICK})\s?\d))"
MONEYS = rf"(?:{either(MONEY, ' ?')}|שקלים|שקל|דולרים|דולר|אירו|יורו)(?!\w)"
SIGNS = f"(?:{either(name for name in MONEY if not name[0].isalpha() or name.isascii())})"
BIGS = rf"(?:{either(BIG)})(?!\w)"
PERS = rf"(?:\s?/\s?ל?({either(PER)})(?!\w))?"
FULL_MONTHS = [
    *("ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני"),
    *("יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"),
]
MONTH = rf"(?:{either(MONTHS)})(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
JOINT = rf"(?:{DASH}|\s?,\s?|\s(?:או|עד)\s|\s(?:ו|ל|עד ל|או ל){M})"
# The same for amounts: "קומה 4, 5,200 ש״ח" are two numbers.
JOINT_OF_AMOUNTS = JOINT.replace(r"|\s?,\s?", "")
WEEK = {"א": "ראשון", "ב": "שני", "ג": "שלישי", "ד": "רביעי", "ה": "חמישי", "ו": "שישי", "ש": "שבת"}
LETTERS = dict(
    zip("אבגדהוזחטיכל", "אלף בית גימל דלת הא וו זין חית טית יוד כף למד".split(), strict=True)  # noqa: SIM905
)
DIRECTIONS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
PREFIX = re.compile(
    rf"(?<![\w\"'״׳])(?!שלב|כמה|מלה|שבה|הלב)([ושהבלמכ]{{1,3}})(?:\s?[-–־]\s?|{M}?(?=\d)|(?<=\s[בלמהכ])\s)"
    rf"(?=[+-]?[\d₪$€£½¼¾])"
)
LABEL_WORD = rf"[ושהכלבמ]{{0,3}}(?:{either(DATA['labels'])})"
LABEL = re.compile(rf"(?<!\w){LABEL_WORD}[: ]+(?:ה{M})?(?:\d+{JOINT})*$")
CODE = near(
    "code",
    rf"[^\w\n]{{0,3}}(?:(?:[בל]?ה?(?:כניסה|אימות|גישה|פתיחה|סודי|אבטחה|קופון|דלת|בניין|משלוח|שער|חניה|חנייה|חניון|לובי|מעלית|אזעקה|כספת|ארון)|מספר|מס{TICK}|הוא|היא|שלי|שלך|האישי|של|לקוח|אשראי)(?!\w)[^\w\n]{{0,3}}){{0,3}}",
)
SECRET = re.compile(r"(?<!\w)[ושהכלבמ]{0,2}(?:קוד|קודן|סיסמה|סיסמא|סיסמת|PIN|CVV)(?: [בל]?ה?[א-ת]+){0,2}[ :]{1,3}$")
# "123456" בתור סיסמה.
SECRET_AFTER = re.compile(rf"{QUOTE}?\s(?:בתור|כ{M}?)\s?ה?(?:סיסמה|סיסמא|קוד)(?!\w)")
PHONE = near("phone", r"[^\w\n]{0,3}(?:(?:ל|מספר|למספר|בטלפון|נייד|אלינו)[^\w\n]{0,3}){0,2}")
SCORE = near("score", r"[^.!?\n]{0,40}")
SCORE_AFTER = re.compile(r" (?:במחצית|בסיום|בהארכה|בפנדלים|לטובת|לזכות)(?!\w)")
RATED = near("rated", r"[^.!?\n]{0,20}")
GRADE = re.compile(r"(?:ציון|דירוג)[^.\n]{0,12}$")
CHANGED = near("changed", r"[^.!?\n]{0,25}")
AGED = re.compile(r"(?<!\w)[ושהלבמ]{0,2}(?:בן|בת|גיל) $")
# "עלה לי 49.90".
PAID = re.compile(
    r"(?<!\w)[ושה]{0,2}(?:על(?:ה|תה|ו)|עולה|עולים|עולות) (?:לי|לנו|לך|לכם|לו|לה|להם) $"
    r"|(?<!\w)[ושה]{0,2}שילמ(?:תי|נו|ת) $"
)
RATIO = near("ratio", r"[^.!?\n]{0,20}")
SCREEN = near("screen", r"[^.!?\n]{0,25}")
INCHES = re.compile(
    r"(?<!\w)[ובלהש]{0,2}(?:אורך|קוטר|רוחב|גובה|עובי|גודל|צינור|בורג|ברז|פיצה|גלגל|גלגלים|ברגים|צינורות)\s?[:=]?\s?$"
)
MINUS = near("minus", r"[^.!?\n]{0,25}")
ON_DAY = re.compile(
    rf"(?:(?<!\w)[ושהכלבמ]{{0,3}}(?:{either(NEAR['date'])})[ :,(]*|(?<!\w)[וש]?(?:[בהמל]|מה){M}|\(|(?:^|\n)\s*)$"
)
WEEKDAY = rf"(?<!\w)ב?יום (?:[א-ו]{TICK}?|ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת)"
# What follows a day: "2.8 בשעה 20:30", "2.8 (יום ג')".
DAY_AFTER = re.compile(
    rf"\.?,?\s(?:בשעה|החל מהשעה|משעה|מהשעה|ב?{M}?\d\d?:\d\d|\(?ב?יום \w|\([א-ו]{TICK}\)|אחה{QUOTE}צ|בבוקר|בערב)"
)
EVENT = near("event", r"[^.!?\n\d]{0,20}")
ADDRESS = re.compile(
    rf"(?<!\w)[בלמוש]{{0,2}}(?:רחוב|רח{TICK}?|שד{TICK}|שדרות|דרך|סמטת|שכונת|דירה|בניין|כתובת:?)(?!\w)[^.!?\n\d]{{0,25}}$"
)
# "ק. אתא".
TOWNS = "מוצקין|אתא|ביאליק|ים|גת|שמונה|אונו|מלאכי|טבעון|עקרון|ארבע|חיים|היובל"
AT = re.compile(rf"(?<!\w)[ושהכלבמ]{{0,3}}(?:שעה|שעות)[: ]*(?:{M}|\s|בין|מ|ה|עד|[-–])*$|(?<!\w)בשעה[^.\n]{{0,12}}$")
DAYTIME = rf"(?=\s(?:בבוקר|בערב|בצהריים|בצהרים|בלילה|בערוץ|אחה{QUOTE}צ|לפנות|לפנה{QUOTE}צ))"
# A game won by 24:19 is no hour, "ניצחה ב-20:30" is one.
BEATEN = re.compile(
    r"(?<!\w)[ושה]{0,2}(?:ניצח\w*|נוצח\w*|הביס\w*|הובס\w*|מביס\w*|גבר(?:ה|ו)?|הפסיד\w*|תוצאה|תוצאת|תיקו)(?!\w)[^.!?\n]{0,40}$"
    r"|(?<!\w)בתוצאה[^.!?\n]{0,15}$"
)
# "להזיז את הפגישה מ-11:00 ל-13:30" is no span.
MOVED = re.compile(
    r"(?<!\w)[ושהנ]{0,2}(?:להזיז|הזזנו|הזזתי|הוזז\w*|מוזז\w*|להעביר|העברנו|העברתי|הועבר\w*|מועבר\w*|עבר(?:ה|ו)?|לדחות|דחינו|דחיתי"
    r"|נדח\w+|להקדים|הקדמנו|הקדמתי|הוקדמ\w*|הוקדם|לשנות|שונה|שונתה|שינינו|שיניתי|שינוי|להחליף)(?!\w)[^.!?\n]{0,50}$"
)
# "מצ״ב" is said by the noun after it only where it opens a clause: "הקובץ מצ״ב תודה" is another case.
OPENS = re.compile(r"(?:^|[\n,.:;!?–-])\s*$")
CONTACT = re.compile(r"(?:^|[\n,.|(–-])\s*$")
BETWEEN = re.compile(rf"(?<!\w)ש?בין (?:ה{M})?(?:ה?שעות )?$")
CLASS = rf"[ושהלבמ]{{0,2}}(?:{either(DATA['classes'])})"
TAGGED = rf"[ושהלבמ]{{0,2}}(?:{either(DATA['lettered'])})"
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
PARTS = {2: ("חצי", "חצאים"), 3: ("שליש", "שליש"), 4: ("רבע", "רבעים")}
NTH_PARTS = ["חמישית", "שישית", "שביעית", "שמינית", "תשיעית", "עשירית"]
SITES = r"co\.il|org\.il|com|net|org|info|eu|io|edu|gov|il|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
SUMS = {"+": "פלוס", "-": "פחות", "−": "פחות", "–": "פחות", "×": "כפול", "x": "כפול", "X": "כפול", "*": "כפול"} | {
    **dict.fromkeys("÷/:", "חלקי"),
    "=": "שווה",
    "≥": "גדול או שווה ל",
    "≤": "קטן או שווה ל",
    "≈": "בערך",
    "<": "קטן מ",
    ">": "גדול מ",
}

ONES = {
    "f": "אפס אחת שתיים שלוש ארבע חמש שש שבע שמונה תשע עשר",
    "m": "אפס אחד שניים שלושה ארבעה חמישה שישה שבעה שמונה תשעה עשרה",
    # "שלושת הילדים", "חמשת אלפים".
    "the": "אפס אחד שני שלושת ארבעת חמשת ששת שבעת שמונת תשעת עשרת",
}
ONES = {gender: words.split() for gender, words in ONES.items()}
TENS = "עשרים שלושים ארבעים חמישים שישים שבעים שמונים תשעים".split()  # noqa: SIM905
NTH = {
    "m": "אפס ראשון שני שלישי רביעי חמישי שישי שביעי שמיני תשיעי עשירי".split(),  # noqa: SIM905
    "f": "אפס ראשונה שנייה שלישית רביעית חמישית שישית שביעית שמינית תשיעית עשירית".split(),  # noqa: SIM905
}
SIZES = [(10**12, "טריליון"), (10**9, "מיליארד"), (10**6, "מיליון")]
# Two of these are one word.
DUALS = {
    "שנים": "שנתיים",
    "ימים": "יומיים",
    "שעות": "שעתיים",
    "שבועות": "שבועיים",
    "חודשים": "חודשיים",
    "פעמים": "פעמיים",
    "חדשים": "חודשיים",
}
ONE_OF = {"שנים": "שנה", "ימים": "יום", "שעות": "שעה", "שבועות": "שבוע", "חודשים": "חודש", "פעמים": "פעם"}


# These are counted even after "גיל" and "דירה": "לגילאי 6 חודשים".
COUNTED = {"חדרים", "מטר", "דונם", "שקל", "שקלים", "דולר", "קומות", "מפלסים", "חודש", "שנה", *DUALS} - {"שעות"}


class Noun(NamedTuple):
    word: str
    gender: str
    the: bool
    # Where it ends, and whether it stands right after the number.
    end: int
    direct: bool


NEXT = re.compile(
    rf"((?:{JOINT}(?:ה{M})?{N}(?:\s?{BIGS})?)*(?:\s?{BIGS})?(?:\s(?:וחצי|ורבע))?)\s?([(\"“״]?)([א-ת]+(?:{QUOTE}[א-ת]{{1,5}})?(?:{TICK}[א-ת]+)?)"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def many(word: str) -> str | None:
    """The gender of a noun in the plural, or None for a word that is none."""
    if word in F_MANY:
        return "f"
    if word in M_MANY:
        return "m"
    if len(word) < 4:
        return None
    # "BlackHat 2021 שהתקיים", "גרוב 16 בוסלי".
    if (word[0] == "ש" and word[1] in "הנמילא" and word not in WITH_SHIN) or (
        word.endswith("י") and word[0] in "בלוש" and word not in WITH_PREFIX
    ):
        return None
    if word.endswith("ים"):
        return "m"
    if word.endswith("ות"):
        # "לראות" is a verb.
        return None if word[0] == "ל" and not word.startswith(("לקוח", "לשכ", "להק", "לחמני", "לביב")) else "f"
    if re.search(r"(?:ות)(?:יו|יה|יהם|יהן|ינו|יי|יך)$", word):
        return "f"
    return "m" if word.endswith("י") or re.search(r"(?:יו|יהם|יהן|ינו)$", word) else None


def noun(text: str) -> Noun | None:
    """The noun after a number, past the other numbers of a row."""
    m = NEXT.match(text)
    if not m or (word := plain(m[3])) in STOP:
        return None
    the = word[0] == "ה" and len(word) > 3 and word not in WITH_HE and word not in M_ONE | F_ONE
    bare = word[1:] if the else word
    gender = "m" if bare in M_ONE else "f" if bare in F_ONE else many(bare)
    if the and bare.endswith("י") and gender == "m":
        return None
    # "5 בימים": a prefix, and no noun of its own.
    if not gender or (word[0] in "בל" and word[1:] in F_MANY | M_MANY | M_ONE | F_ONE and word not in M_ONE | F_ONE):
        return None
    return Noun(bare, gender, the, m.end(), not m[1] and not m[2])


def single(word: str) -> str:
    """The gender of a noun in the singular, by the lists and by its ending."""
    for name in (word, re.sub("^[ושכ]?[הבלמ]", "", word)):
        if name in F_ONE:
            return "f"
        if name in M_ONE:
            return "m"
    return "f" if word.endswith(("ה", "ת")) and word not in {"הבית", "הצוות", "הלילה", "השירות"} else "m"


def ordinal_gender(text: str) -> str | None:
    """The gender of the noun ahead of "ה-3": "המקום ה-3", "מלחמת העולם ה-2". None where there is no such noun."""
    m = re.search(rf"(?:([א-ת]+)[ -])?([א-ת]+{TICK}?{QUOTE}?[א-ת]*) [וש]?ה{M}$", text)
    if (
        not m
        or m[2] in STOP - {"היום", "ביום"}
        or re.fullmatch("[ושה]{0,2}ב(?:ן|ת|ני|נות)", m[2])
        or many(re.sub("^[ושכ]?[הבלמ]", "", m[2])) == "f"
    ):
        return None
    first, last = m[1] or "", m[2]
    if re.search(r"(?:הולדת\w*|הולדת)$", last):
        return "m"
    bare = re.sub("^[ושכ]?[הבלמ]", "", first)
    if first and first not in STOP and last not in F_ONE | M_ONE and (first.endswith("ת") or bare in F_ONE | M_ONE):
        return single(first)
    return single(last)


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(number: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = number.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3}){2,}", digits):
        digits = digits.replace(".", "")
    digits = re.sub(r",(?=\d{3}(?!\d))", "", digits)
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
    return not re.search("[א-ת]", around) and sum(word in BARE_ENGLISH for word in words) > 1


def tens(number: int, gender: str) -> list[str]:
    """The words below a hundred. The last of them takes "ו"."""
    if number <= 10:
        return [ONES[gender][number]]
    if number < 20:
        ten, last = ("עשר", ONES["m"]) if gender == "m" else ("עשרה", ONES["f"])
        return ["שתים עשרה" if number == 12 and gender == "f" else f"{last[number - 10]} {ten}"]
    return [TENS[number // 10 - 2], *([ONES[gender][number % 10]] if number % 10 else [])]


def with_and(words: list[str]) -> str:
    return " ".join([*words[:-1], f"ו{words[-1]}"] if len(words) > 1 else words)


def hundreds(number: int, gender: str) -> list[str]:
    few, rest = divmod(number, 100)
    said = [["", "מאה", "מאתיים"][few] if few < 3 else f"{ONES['f'][few]} מאות"] if few else []
    return said + (tens(rest, gender) if rest or not few else [])


def say(number: str | int, gender: str = "f", *, bound: bool = False, the: bool = False) -> str:
    """The words of a number. `bound`: a noun follows, "שתי בנות"; `the`: one with its article, "שלושת הבנים"."""
    number = int(number)
    if number == 2 and (bound or the):
        return "שני" if gender == "m" else "שתי"
    if the and gender == "m" and 2 < number <= 10:
        return ONES["the"][number]
    parts: list[str] = []
    for size, name in SIZES:
        some, number = divmod(number, size)
        if some:
            parts.append(name if some == 1 else f"{say(some, 'm', bound=True)} {name}")
    thousands, number = divmod(number, 1000)
    if thousands:
        if thousands < 3:
            parts.append(["אלף", "אלפיים"][thousands - 1])
        else:
            few = ONES["the"][thousands] if thousands <= 10 else ""
            parts.append(f"{few} אלפים" if few else f"{with_and(hundreds(thousands, 'm'))} אלף")
    if number or not parts:
        parts += hundreds(number, gender)
    return " ".join(parts) if len(parts) > 1 and re.search(r"\sו", parts[-1]) else with_and(parts)


def spell(digits: str) -> str:
    return " ".join(ONES["f"][int(digit)] for digit in digits if digit.isdigit())


def groups(number: str) -> str:
    """Digits one by one, with a short stop between the groups of the writer or after every three."""
    out: list[str] = []
    for part in re.findall(r"\d+", number):
        if len(part) < 5:
            out.append(part)
            continue
        cut = [part[at : at + 3] for at in range(0, len(part), 3)]
        if len(cut[-1]) == 1:
            cut[-2:] = [cut[-2] + cut[-1]]
        out += cut
    return ", ".join(map(spell, out))


def decimal(whole: int, decimals: str, gender: str = "f") -> str:
    # "גרסה 2.0".
    if decimals != "0" and not decimals.strip("0"):
        return say(whole, gender)
    zeros = len(decimals) - len(decimals.lstrip("0")) if decimals != "0" else 0
    parts = spell(decimals) if len(decimals) > 2 else " ".join(["אפס"] * zeros + [say(decimals)])
    return f"{say(whole)} נקודה {parts}"


def number_of(digits: str, gender: str = "f") -> str:
    if re.fullmatch(r"0\d+", digits) or (digits.isdigit() and len(digits) > 9):
        return groups(digits)
    return decimal(*parse(digits), gender)


def some(digits: str, name: list[str]) -> str:
    """A number and what is counted: "קילומטר אחד", "שני קילומטרים", "עשרים קילומטר", "שעה וחצי"."""
    whole, decimals = parse(digits)
    one, more, big, gender = name[:4]
    if decimals.rstrip("0") == "5":
        if whole < 2:
            return f"{one} וחצי" if whole else f"חצי {one}"
        return f"{say(whole, gender)} וחצי {more if whole <= 10 else big}"
    if decimals.strip("0"):
        return f"{decimal(whole, decimals)} {more if 1 < whole <= 10 else big}"
    if whole == 1:
        return f"{one} {ONES[gender][1]}"
    if whole == 2 and more in DUALS:
        return DUALS[more]
    return f"{say(whole, gender, bound=True)} {more if whole <= 10 else big}"


def scaled(digits: str, size: int) -> str:
    """A number with its thousands or millions: "5 אלף", "2.5 מיליון"."""
    whole, decimals = parse(digits)
    if size == 3 and len(decimals) < 4 and whole < 1000:
        return say(whole * 1000 + int(decimals.ljust(3, "0")), "m")
    name = {3: "אלף", 6: "מיליון", 9: "מיליארד", 12: "טריליון"}[size]
    if decimals.rstrip("0") == "5":
        return f"חצי {name}" if not whole else f"{name} וחצי" if whole == 1 else f"{say(whole, 'm')} וחצי {name}"
    if decimals.strip("0"):
        return f"{decimal(whole, decimals)} {name}"
    return name if whole == 1 else f"{say(whole, 'm', bound=True)} {name}"


def day_of(day: str, *, the: bool = False) -> str:
    return NTH["m"][int(day)] if the and int(day) <= 10 else say(day, "m")


def clock(hour: str, minutes: str | None) -> str:
    """The hour in words: "8:30" is "שמונה וחצי", and with the hours of the long day "עשרים ושלושים"."""
    whole, few = int(hour), int(minutes or 0)
    said = say(whole) if whole else "חצות" if not few else "אפס אפס"
    if not few:
        return said
    if 0 < whole < 13 and few in {15, 30}:
        return f"{said} {'ורבע' if few == 15 else 'וחצי'}"
    if few <= 10:
        return f"{said} ו{some(str(few), UNITS[chr(1491) + chr(1511) + chr(39)])}"
    return f"{said} {'' if few > 20 and few % 10 else 'ו'}{say(few)}"


def letters(name: str) -> str:
    """The names of the letters of a class or a part: "י״א" is "יוד אלף"."""
    return " ".join(LETTERS[letter] for letter in name if letter in LETTERS)


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._days()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._money()
        yield from self._shares()
        yield from self._units()
        yield from self._codes()
        yield from self._words()
        yield START + rf"({N})" + END, self._plain
        yield M, lambda _: ""

    def prepare(self, text: str) -> str:
        text = DIRECTIONS.sub("", super().prepare(text))
        text = re.sub(rf"\s*(?<!\w)ו{M}\s*", " ו", text)
        return PREFIX.sub(rf"\1{M}", text)

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one."""
        out: list[Found] = []
        for place in super().joined(text, places):
            if out and out[-1].end == place.start:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + place.said)
            else:
                out.append(place)
        return out

    # ---- places ----

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[A-Za-z\d][\w-]*(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|\[[^\]\s]{1,20} [^\]\n]{0,80}=[^\]\n]{0,80}\]|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        flat = re.compile(
            rf"(?:רחוב|רח{TICK}?|שד{TICK}|שדרות|דרך|סמטת|קומה|ק[.'׳]|ד[.'׳]|דירה)(?!\w)[^.!?\n]{{0,40}}[\d,]\s?$"
        )
        yield (
            rf"(?<!\w)([דק])(?:\.|{TICK}) ?(?=\d{{1,3}}(?!\d))",
            lambda m: {"ד": "דירה ", "ק": "קומה "}[m[1]] if flat.search(before(m)) else None,
        )
        yield (
            rf"(?<!\w)([ושכבלמ]{{0,2}})ק(?:\.|{TICK}) ?(?=(?:{TOWNS})(?!\w))",
            lambda m: f"{m[1]}קריית ",
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "עשרים וארבע שבע"
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        # A code of a door: "2580#", "#2580".
        yield r"(?<![\w#.,/-])(\d{3,8})#(?!\w)", lambda m: f"{spell(m[1])} סולמית"
        yield r"(?<![\w&])#(\d{3,8})(?!\w)", lambda m: f"סולמית {spell(m[1])}" if CODE.search(before(m)) else None
        yield (
            START + r"\d{3,8}" + END,
            lambda m: (
                groups(m[0])
                if (SECRET.search(before(m)) and not noun(after(m))) or SECRET_AFTER.match(after(m))
                else None
            ),
        )
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "כוכבית", "#": "סולמית"}.get(part) or spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        # "*2700", and "2700*" in a text that was turned around.
        yield (
            r"(?<![\w*])\*\s?(\d{3,5})(?![\w*])|(?<![\w*,.])(\d{4})\*(?![\w*])",
            lambda m: f"כוכבית {spell(m[1] or m[2])}" if m[1] or not re.fullmatch(YEAR, m[2]) else None,
        )
        yield (
            r"(?<![\w.,/+-])(?:\+\s?|00(?=[1-9]))(972|[1-9]\d{0,2})[ /-]*((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)",
            lambda m: f"פלוס {spell(m[1])}, {groups(re.sub(r'^(5\d)(\d{7})$', r'\1 \2', m[2]))}",
        )
        yield (
            r"(?<![\w.,/:-])\(?0(?:[23489]|[57]\d)\)?[ ./–־-]{0,3}\d{3}[ ./–־-]{0,3}\d{2}[ -]?\d{2}(?!\w|[.,/-]\d)",
            lambda m: self._phone(m[0]),
        )
        # "054-5705021" with the groups turned around.
        yield (
            r"(?<![\w.,/:-])(\d{7}|\d{3}-\d{4})\s?[-–]\s?(0(?:[23489]|[57]\d))(?!\w|[.,/-]\d)",
            lambda m: self._phone(f"{m[2]}-{m[1]}"),
        )
        yield r"(?<![\w.,/:-])1-?[789]00(?:-\d{2,4}){2,3}(?!\w|-\d)", lambda m: groups(m[0])
        yield (
            r"(?<!\w)טל(?=[ :]{1,2}\(?\+?[0-9*])",
            lambda m: "טלפון" if CONTACT.search(before(m)) or after(m)[0] == ":" else None,
        )
        yield r"(?<![\w.,/:-])1-?[789]00-?\d{6}(?!\w|-\d)", lambda m: groups(m[0])
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                groups(m[0])
                if (digits := len(re.sub(r"\D", "", m[0]))) > 3
                and (CODE.search(before(m)) or (PHONE.search(before(m)) and digits > 5))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|ב?{MONTH})", after(m))
                and not noun(after(m))
                else None
            ),
        )
        yield (
            r"(?<![\w.,:/-])(?:911|999)(?!\w|[.,/-]\d)",
            lambda m: (
                spell(m[0])
                if PHONE.search(before(m).replace(M, ""))
                or re.search(r"(?:מוקד|מוקדן|מוקדנית|שיחת)[^.\n]{0,12}$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])",
            lambda m: m[1] + groups(m[2]) + ("X" * (m[2][-1] == "X")),
        )
        yield START + r"\d{3}[- ]\d{3}[- ]\d{3,4}" + END, lambda m: groups(m[0]) if "-" in m[0] else None

    def _days(self) -> Iterable[Step]:
        """Letters for the days of the week, for classes and for parts."""
        day = rf"([א-וש]){TICK}"
        head = r"(?<!\w)([ושכהבלמ]{0,2}(?:יום|ימי|ימים))"
        yield (
            rf"{head} ([א-ו]){TICK}?{DASH}([א-ו])(?:{TICK}|(?!\w))",
            lambda m: f"{m[1]} {WEEK[m[2]]} עד {WEEK[m[3]]}",
        )
        yield (
            rf"{head}(:? ){day}( עד | ועד | עד ל|-ל){day}(?!\w)",
            lambda m: f"{m[1]}{m[2]}{WEEK[m[3]]}{m[4]}{WEEK[m[5]]}",
        )
        # "אמש (ד')".
        yield (
            rf"(?<=[א-ת] )\(([א-ו]){TICK}\)",
            lambda m: (
                f"({WEEK[m[1]]})"
                if re.search(r"(?<!\w)(?:אמש|היום|מחר|אתמול|הערב|הבוקר|הלילה|הקרוב|שעבר|הבא|מחרתיים) $", before(m))
                else None
            ),
        )
        yield (
            rf"{head} {day}((?:(?:,\s?|\sו-?|,?\sו-?|\sאו\s)[א-וש]{TICK})*)(?!\w)",
            lambda m: (
                f"{m[1]} {WEEK[m[2]]}" + re.sub(rf"([א-וש]){TICK}", lambda d: WEEK[d[1]], re.sub("ו-", "ו", m[3]))
            ),
        )
        yield rf"{head} ([א-ו])(?=\s(?:ה|ב|\d|{M})|[,.]|\s*$)", lambda m: f"{m[1]} {WEEK[m[2]]}"
        yield (
            rf"(?<![\w\"״]){day}{DASH}{day}(?=[\s:,]{{0,2}}(?:\d|בין|מ|ב{M}|ב?שעות))",
            lambda m: f"{WEEK[m[1]]} עד {WEEK[m[2]]}",
        )
        yield rf"(?<![\w\"״])([א-ו]){TICK}(?=[\s:,]{{0,2}}(?:בין )?\d\d?:\d\d)", lambda m: WEEK[m[1]]
        name = rf"(?:י{QUOTE}[א-ג]|[א-י](?:{TICK}|(?![\w\"״'׳])))"
        yield (
            (
                rf"(?<!\w)({CLASS})(\s|[- ]\u2060?)({name})"
                rf"((?:{DASH}|,\s?|\sו[-־]?|\sאו\s|\sעד\s|\sל[-־]?)({name}))?(\s?-?\d\d?(?![\w.:]))?"
            ),
            self._class,
        )
        yield (
            rf"(?<!\w)({TAGGED})\s([א-ט]){TICK}(?!\w)(?:{DASH}([א-ט]){TICK}(?!\w))?",
            lambda m: f"{m[1]} {LETTERS[m[2]]}" + (f" עד {LETTERS[m[3]]}" if m[3] else ""),
        )
        yield (
            rf"(?<!\w)(תואר|מעמד|מעגל|יד) ([אב]){TICK}(?!\w)",
            lambda m: f"{m[1]} {({'א': 'ראשון', 'ב': 'שני'} if m[1] != 'יד' else {'א': 'ראשונה', 'ב': 'שנייה'})[m[2]]}",
        )
        yield (
            (
                rf"(?<!\w)([ושכבלמ]{{0,2}})ה{TICK}(?=\s(?:אלוהי|אלוקי|אלהי|י|ב|ה|ש|ל|נתן|אמר|אל|את|עמ|הוא|יתברך|צבאות)|[,.!])"
                rf"|(?<=בעזרת )(?<!\w)()ה{TICK}(?!\w)|(?<=ברוך )()ה{TICK}(?!\w)|(?<=ישועת )()ה{TICK}(?!\w)"
            ),
            lambda m: f"{m[1] or ''}השם" if not re.search(rf"[א-ת]{TICK}[,\s]*ו?$", before(m)) else None,
        )
        yield rf"(?<![\w\"״'׳])([מלבו]?)([אבגדוזחטי]){TICK}(?![\w\"״'׳])", lambda m: m[1] + LETTERS[m[2]]

    def _dates(self) -> Iterable[Step]:
        no_unit = rf"(?!\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m, m[4], m[3], m[1]),
        )
        short = r"(\d\d?)[./](\d\d?)(?:[./](\d{4}|\d\d))?"
        yield (
            START + short + rf"(?:{DASH}|\s(?:ו?עד|ו?עד ל{M}?|ל{M})\s?){short}" + END + no_unit,
            self._date_range,
        )
        yield (
            START + r"(\d\d?)\s?[-–]\s?(\d\d?)[./](\d\d?)(?:[./](\d{4}|\d\d))?" + END + no_unit,
            self._days_of_month,
        )
        yield (
            START + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)" + END,
            lambda m: None if len(m[4]) == 2 and RATED.search(before(m)) else self._date(m, m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)\.(\d\d?)\.?(?![^\W_]|[.,:/-]\d|\s?[-–]\s?\d|[\"״”])" + no_unit,
            self._short_date,
        )
        yield (
            START + r"(\d\d?)/(\d\d?)" + END + no_unit,
            lambda m: (
                self._date(m, m[1], m[2])
                if (self._is_day(m) and m[0] not in {"1/2", "1/3", "2/3", "1/4", "3/4"} and not noun(after(m)))
                or DAY_AFTER.match(after(m))
                or re.search(rf"{WEEKDAY}[ ,]{{1,2}}(?:ה{M})?$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(0?[1-9]|1[0-2])[/.]({YEAR})" + END,
            lambda m: (
                f"{FULL_MONTHS[int(m[1]) - 1]} {say(m[2])}"
                if not re.search(rf"(?:מס{TICK}|מספר|חוק|חוזר|תיק|הודעה|חשבונית|מכרז) $", before(m))
                else None
            ),
        )
        joint = rf"({DASH}|\sעד\s(?:ה{M})?|\sו[הב]?{M}|\s(?:עד )?ל{M}|,\s?|\sאו\s)"
        year = rf"(?:(?:,\s?|\s|\sב?שנת\s)({YEAR})(?![\w%]|[.,/:-]\d))?"
        yield (
            START + rf"(\d\d?)\s?([בל]?)[-־]?({MONTH}){year}{DASH}(\d\d?)\s?([בל]?)[-־]?({MONTH}){year}",
            lambda m: (
                f"{self._month_day(m, m[1], m[2], m[3], m[4])} עד {say(m[5], 'm')} {m[6] or 'ב'}{self._month(m[7])}"
                + (f" {say(m[8])}" if m[8] else "")
            ),
        )
        yield (
            START + rf"(\d\d?){joint}(\d\d?)\s?([בל]?)[-־]?({MONTH}){year}",
            lambda m: (
                f"{day_of(m[1], the=self._the(m))}{self._to(m, m[2])}"
                f"{day_of(m[3], the='ה' in m[2])} {m[4] or 'ב'}{self._month(m[5])}" + (f" {say(m[6])}" if m[6] else "")
                if is_date(m[1], "1") and is_date(m[3], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\s?([בל]?)[-־]?({MONTH}){year}",
            lambda m: (
                self._month_day(m, m[1], m[2], m[3], m[4])
                if is_date(m[1], "1") and not AGED.search(before(m))
                else None
            ),
        )
        # "אוגוסט 10, 2013".
        yield (
            rf"(?<!\w)(ב?)({MONTH}) (\d\d?),? ({YEAR})(?!\w)",
            lambda m: f"{say(m[3], 'm')} ב{self._month(m[2])} {say(m[4])}" if is_date(m[3], "1") else None,
        )
        yield (
            rf"(?<!\w)({either(ENGLISH['months'])}) (\d\d?),? ({YEAR})(?!\w)",
            lambda m: self._date(m, m[2], str(ENGLISH["months"].index(m[1]) + 1), m[3]) if not is_english(m) else None,
        )
        yield (
            START + r"(\d\d?)/([23]\d)" + END,
            lambda m: (
                f"{FULL_MONTHS[int(m[1]) - 1]} {say('20' + m[2])}"
                if is_date("1", m[1]) and re.search(r"(?:טסט|תוקף|תפוגה)[^.\n\d]{0,8}$", before(m))
                else None
            ),
        )
        # Seasons: "2019/20", "עונת 10/11".
        yield (
            START + rf"({YEAR}|\d\d)\s?[/-]\s?({YEAR}|\d\d)" + END,
            lambda m: (
                f"{say(m[1])} {say(m[2])}"
                if (int(m[1]) + 1) % 100 == int(m[2]) % 100
                and ("/" in m[0] or len(m[1]) > len(m[2]))
                and (
                    len(m[1]) == 4 or re.search(r"(?<!\w)[ושבהמל]{0,2}(?:עונ(?:ת|ה|ות)|שנים) (?:ה\u2060)?$", before(m))
                )
                else None
            ),
        )
        yield (
            START + rf"({YEAR})\s?[-–־]\s?(\d\d)" + END + no_unit,
            lambda m: f"{say(m[1])} עד {say(m[2])}" if int(m[2]) > int(m[1][2:]) else None,
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + rf"{HOUR}:{MINUTES}(?:{DASH}|\s(?:עד|ועד|עד ה{M}|ל{M}|עד ל{M}|ועד ל{M})\s?){HOUR}:{MINUTES}" + END,
            lambda m: f"{clock(m[1], m[2])}{self._to(m, ' עד ')}{clock(m[3], m[4])}",
        )
        # "2023-04-11 20:26:35".
        yield (
            r"(?<=\d[ T])(\d\d):([0-5]\d):([0-5]\d)" + END,
            lambda m: f"{clock(m[1], m[2])} ו{some(m[3], UNITS['sec'])}",
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (f"{some(m[1], UNITS['hr'])}, " if m[1].strip("0") else "")
                + f"{some(m[2], UNITS['min'])} ו{some(m[3], UNITS['sec'])}"
            ),
        )
        yield (
            START + rf"(\d\d?):([0-5]\d)\.(\d\d?){END}(?:\s?דק(?:{TICK}|ות)(?!\w))?",
            lambda m: f"{some(m[1], UNITS['min'])} ו{decimal(int(m[2]), m[3])} שניות",
        )
        yield (
            START + rf"(\d\d?):([0-5]\d)\s(?:דקות|דק{TICK})(?!\w)",
            lambda m: f"{some(m[1], UNITS['min'])} ו{some(m[2], UNITS['sec'])}",
        )
        # "11.4.2023 20:26" would sound like one number.
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"(\d{1,3}):(\d{1,3})" + END,
            lambda m: (
                f"{say(m[1])} {say(m[2])}"
                if BEATEN.search(before(m))
                and not re.search(rf"שעה|שעות|(?:ב{M}|היום|אתמול|אמש|הערב|מחר|בין) ?$", before(m))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}:{MINUTES}" + END + r"(?:\s?([AP]M|[ap]m)(?!\w))?",
            lambda m: clock(m[1], m[2]) + self._half_day(m[3]) if not RATIO.search(before(m)) else None,
        )
        yield START + rf"{HOUR}\s?([AP]M|[ap]m)(?!\w)", lambda m: say(m[1]) + self._half_day(m[2])
        yield (
            START + rf"{HOUR}\.{MINUTES}{DASH}{HOUR}\.{MINUTES}" + END,
            lambda m: (
                f"{clock(m[1], m[2])}{self._to(m, ' עד ')}{clock(m[3], m[4])}"
                if AT.search(before(m)) or (m[2][1] + m[4][1] == "00" and int(m[3]) > 12)
                else None
            ),
        )
        yield START + rf"{HOUR}\.{MINUTES}{DAYTIME}", lambda m: clock(m[1], m[2])
        yield (
            START + rf"{HOUR}\.{MINUTES}" + END,
            lambda m: (
                clock(m[1], m[2])
                if AT.search(before(m))
                or (
                    len(m[1]) == 2
                    and m[2][1] in "05"
                    and re.search(rf"(?<!\w)ה?(?:{'|'.join(WEEK.values())}|היום|הערב|מחר)[ ,|(]{{1,4}}$", before(m))
                )
                else None
            ),
        )

    def _money(self) -> Iterable[Step]:
        # "2.3 מ' ש״ח" are millions.
        big = rf"(?:\s?({BIGS}|מ{TICK}(?=\s?{MONEYS})))?"
        yield (
            START + rf"({N})(?:({JOINT_OF_AMOUNTS})({N}))?\s?({either(BIG_MONEY)})(?!\w)",
            lambda m: self._pair(m, m[1], m[2], m[3], lambda digits: scaled(digits, BIG_MONEY[plain(m[4])])) + " שקל",
        )
        yield (
            rf"(?<![\w.,])(-)?({SIGNS})\s?({N})(?:({DASH})(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                None
                if re.search(r"\d\s?$", before(m))
                else self._amount(m, m[3], m[4], m[5], m[6], m[2], m[7], "מינוס " if m[1] else "")
            ),
        )
        yield (
            rf"{START}({N})(?:\s?{SIGNS})?(?:({JOINT_OF_AMOUNTS})({N}))?{big}\s?({MONEYS}){PERS}",
            lambda m: self._amount(m, m[1], m[2], m[3], m[4], m[5], m[6]),
        )
        for sign, name in (("₪", "שקל"), ("€", "אירו"), (r"\$", "דולר")):
            yield rf"(?<![\w$]){sign}(?![\w$])", lambda _, name=name: name
        yield (
            rf"(?<=[א-ת\d%])\s?/\s?({either(PER)})(?!\w)",
            lambda m: (
                f" {PER[plain(m[1])]}"
                if re.search(rf"(?:שקל|שקלים|דולר|אירו|ש{QUOTE}?ח|מחיר|{UNIT}|/\s?ל?(?:{either(PER)}))\s?$", before(m))
                else None
            ),
        )

    def _sums(self) -> Iterable[Step]:
        # "1+1 מתנה".
        yield START + r"([1-5])\+([1-5])(?!\s?=|[\w+]|[.,]\d)", lambda m: f"{say(m[1], 'm')} פלוס {say(m[2], 'm')}"
        # "10-3=7".
        yield (
            rf"(?<![\w.,]){N}(?:\s?[-−–xX*×/:+÷]\s?{N}){{1,5}}\s?=(?:\s?-?{N}(?![\w]|[.,]\d))?",
            lambda m: re.sub(
                rf"({N})|\s?([-−–xX*×/:+÷=])\s?", lambda p: number_of(p[1]) if p[1] else self._sum(p[2]), m[0]
            ).rstrip(),
        )
        yield r"(?<=[\w₪%\"״'׳)]) \+ ?(?=[א-ת\d])|(?<=[א-ת])\+(?=\d)", lambda _: " פלוס "
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "פלוס מינוס "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "בערך "
        yield (
            (
                r"(?<=[\w)%])\s?([=÷≥≤≈×])(?<![A-Za-z]{2}=)\s?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?(?:=|[+*×−-] ?\d))"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)"
            ),
            lambda m: None if m[0].strip() == "×" else self._sum(m[m.lastindex or 0]),
        )
        # "מארז ×4", "2× מסכים" and "2x מהיר".
        yield (
            r"(?<!\w)(?<![\dA-Za-z] )(?<!=)[x×]([1-9]|1\d|2[0-4])(?!\w|[.,:/×x-]\d)",
            lambda m: f"כפול {say(m[1])}" if not re.match(r"\s?[A-Za-z]", after(m)) else None,
        )
        yield (
            START + r"([2-9]|10)\s?[xX×](?=\s(?:יותר|מהיר|מהר|גדול|חזק|טוב|זול|קטן|ארוך|מאשר)\w{0,2}(?!\w))",
            lambda m: f"פי {'שניים' if m[1] == '2' else say(m[1], 'm')}",
        )
        yield START + r"(\d{1,2})(?:[xX]|\s?×)(?= [א-ת]{3})", lambda m: self._plain(m) if noun(after(m)) else None
        # "60x65", "3 x 4 מ'".
        yield (
            rf"(?<![\w/.,-])({N})\s?(?:{UNIT})?\s?[xX×*]\s?({N})(?:\s?(?:{UNIT})?\s?[xX×*]\s?({N}))?(?:\s?({UNIT}))?(?![^\W_]|[.,:/]\d)",
            self._size,
        )
        yield START + rf"({N})\+(?!\w)", lambda m: f"{number_of(m[1])} פלוס"
        # A discount: "-30% הנחה", "עד -30%!".
        yield (
            (
                r"(?<!\S)[-−–](?=\d{1,3} ?% ?(?:הנחה|הנחות))"
                r"|(?:(?<=הנחה )|(?<=הנחה של )|(?<=הנחות ))[-−–](?=\d{1,3} ?%)|(?<=עד )[-−–](?=\d{1,3}%!)"
            ),
            lambda _: "",
        )
        yield (
            r"(?<![\w.,)%°º\"״'׳])([-−–])(?=\d)",
            lambda m: (
                "מינוס "
                if re.match(rf"{N}\s?(?:°|º|מעלות|מע{TICK})", after(m))
                or MINUS.search(before(m))
                or re.match(rf"{N}%", after(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        yield (
            START + rf"(?:(\d+)[ -])?([13])/([248]){QUOTE}(?=\W|$)",
            lambda m: (
                f"{f'{say(m[1])} ו' if m[1] else ''}{self._fraction(m, None, int(m[2]), int(m[3]), None)} אינץ'"
                if INCHES.search(before(m))
                else None
            ),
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
            START + r"(\d{1,3}(?:\.\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{number_of(m[1])} מתוך {say(m[2])}"
                if RATED.search(before(m)) or GRADE.search(before(m)) or "." in m[1] or m[1] == m[2]
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{say(m[1])} על {say(m[2])}"
                if (re.search(r"לחץ דם[^.!?\n]{0,20}$", before(m)) or after(m).startswith(" לחץ דם"))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{say(m[1])} ל{number_of(m[2])}" if RATIO.search(before(m)) else None,
        )
        # "בואינג 737-800", and a law of "5752-1992".
        yield (
            r"(?<=[\wא-ת] )(\d{3})-(\d{3})" + END + rf"|{START}(57\d\d)-((?:19|20)\d\d)" + END,
            lambda m: (
                f"{say(m[1] or m[3])} {say(m[2] or m[4])}"
                if m[3] or re.search(r"(?:בואינג|איירבוס|Boeing|Airbus) $", before(m))
                else None
            ),
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(number_of, m[0].split("-")))
        yield START + "1:1" + END, lambda m: None if SCORE.search(before(m)) else "אחד על אחד"
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})" + END, lambda m: f"{say(m[1])} {say(m[2])}"
        yield (
            START + r"(\d{1,3})(?:\s?[-–־]\s?)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{say(m[1])} {say(m[2])}"
                if (
                    int(m[1]) == int(m[2])
                    or int(m[2]) < int(m[1]) <= 10
                    or m[1] == "0"
                    or SCORE.search(before(m))
                    or SCORE_AFTER.match(after(m))
                )
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and not noun(after(m))
                and not LABEL.search(before(m))
                else None
            ),
        )
        yield START + r"(\d+)/\1" + END, lambda m: f"{say(m[1])} {say(m[1])}"
        yield r"(?<=[A-Za-z]{2} )\d+(?:/\d+)+" + END, lambda m: ", ".join(map(number_of, m[0].split("/")))
        yield START + r"\d+(?:/\d+)+" + END, lambda m: " קו נטוי ".join(map(number_of, m[0].split("/")))

    def _units(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.,%])[%]\s?({N})(?!\s?%|\w|[.,]\d)",
            lambda m: some(m[1], UNITS["%"]),
        )
        yield (
            START + rf"([48])K(?!\w|\s?{MONEYS})",
            lambda m: f"{say(m[1])} קיי",
        )
        yield START + r"([23])D(?!\w)", lambda m: {"2": "דו ממד", "3": "תלת ממד"}[m[1]]
        yield (
            START + rf"({N})\s?({BIGS}){DASH}({N})\s?({BIGS})",
            lambda m: f"{scaled(m[1], BIG[plain(m[2])])}{self._to(m, ' עד ')}{scaled(m[3], BIG[plain(m[4])])}",
        )
        yield (
            START + rf"({N})(?:\s?({UNIT}))?({JOINT_OF_AMOUNTS})(?:ה{M})?({N})(?:\s?({BIGS}))?"
            rf"(?:\s?({UNIT}){PERS})?(?![^\W_]|[.,:/-]\d)",
            self._range,
        )
        yield (
            START + rf"({N})(?:\s?({BIGS}))?\s?-?\s?({UNIT}){PERS}",
            lambda m: self._unit(m, m[1], m[2], m[3], m[4]),
        )
        yield rf"(?<=[CF°]/)({N})\s?({UNIT})", lambda m: some(m[1], UNITS[plain(m[2])])
        yield START + rf"({N})\s?({BIGS})", lambda m: scaled(m[1], BIG[plain(m[2])]) if parse(m[1])[0] < 10000 else None
        yield (
            START + rf"({N})(?:{QUOTE}|\s?inch(?:es)?)(?!\w)",
            lambda m: (
                some(m[1], UNITS["אינץ'"])
                if (SCREEN.search(before(m)) and not re.search(rf"(?:^|[\s(]){QUOTE}[^\"״”]*$", before(m)))
                or INCHES.search(before(m))
                or re.match(r"\s?(?:אינץ|אורך|קוטר|רוחב|גובה|עובי)(?!\w)", after(m))
                else None
            ),
        )

        yield (
            rf"(?<!\w){QUOTE}(\d\d)(?=\s)",
            lambda m: (
                some(m[1], UNITS["אינץ'"]) if SCREEN.search(before(m)) and not re.search(QUOTE, after(m)) else None
            ),
        )

    def _codes(self) -> Iterable[Step]:
        yield (
            START + r"[vV]?(\d{1,3}(?:\.\d{1,3}){2,})" + END,
            lambda m: " נקודה ".join(map(say, m[1].split("."))),
        )
        yield (
            r"(?<!\w)([A-Za-z]{1,12})(-?)(\d+)(?:([./-])(\d+))?([A-Za-z]?)(?![\w])",
            self._code,
        )
        yield r"(?<![\w.,/-])(\d{1,4})(?=[A-Z][A-Za-z]*(?!\w))", lambda m: f"{say(m[1])} "
        yield (
            r"(?<![\w-])([XVI]{2,})(?![\w-])",
            lambda m: (
                ("השנייה" if m[1] == "II" else "הראשונה")
                if re.search(r"מלחמת העולם $", before(m))
                else say(number)
                if roman(number := from_roman(m[1])) == m[1]
                and m[1] not in {"XX", "XXX"}
                and re.search("[א-ת]", before(m)[-15:])
                else None
            ),
        )
        yield r"(?<![\w&])(?:#|№)\s?(?=\d)", lambda _: "מספר "
        # "תושב ארעי (א/5)".
        yield r"(?<![\w\"״'׳/.-])([א-ט])/(\d{1,2})(?![\w/]|[.,:-]\d)", lambda m: f"{LETTERS[m[1]]} {say(m[2])}"
        # "בגיל 21א'": a house or a part with a letter.
        yield rf"{START}(\d{{1,3}})([א-ח])(?:{TICK}|(?![\w\"״'׳]))", lambda m: f"{say(m[1])} {LETTERS[m[2]]}"

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?<!\w)([ושכבלמ]{{0,2}})(ה?)א(?:\.|{TICK}) ?(?=(בוקר|צהריים|צהרים|ערב)(?!\w|;))",
            lambda m: f"{m[1]}ארוחת {'ה' * len(m[2])}",
        )
        yield (
            r"(?<!\w)מ\.ר\.?(?=[\s:]{1,2}\d{4,6}(?!\d))",
            lambda _: "מספר רישיון",
        )
        yield (
            rf"(?<!\w)כ{QUOTE}א(?!\w)",
            lambda m: (
                "כל אחד"
                if (
                    re.search(rf"(?:{MONEYS}|(?<!\w){SIGNS}\s?{N}|{N}\s?₪)\s?$", before(m))
                    and not re.match(
                        rf"\s[בל]?(?:{MONTH}|תשרי|חשוון|חשון|כסלו|טבת|שבט|אדר|ניסן|אייר|סיוון|סיון|תמוז|אב|אלול)",
                        after(m),
                    )
                )
                or re.match(r"\s(?:מהם|מהן|מאיתנו|מאתנו|מכם|מהמשתתפים)(?!\w)", after(m))
                else None
            ),
        )
        # "רח הרצל 5", "עמ 15", "ד. 3 ק. 2".
        yield r"(?<!\w)([בלומ]?)רח(?= [א-ת]{2}[א-ת\s\"״'׳-]{0,20} \d)", lambda m: f"{m[1]}רחוב"
        yield r"(?<!\w)([במ]?)מס(?= \d{1,3}(?![\d%]|[.,]\d| (?:%|אחוז)))", lambda m: f"{m[1]}מספר"
        yield r"(?<!\w)([בו]?)עמ\.?(?= ?\d{1,4}(?!\d))", lambda m: f"{m[1]}עמוד"
        yield (
            rf"(?<!\w)(?!(?:{either(KEPT)})(?!\w))(?P<pre>[ושכבלמ]{{0,3}}?)(?P<he>ה?)(?P<word>{either(WORDS)})(?!\w)",
            self._word,
        )

    # ---- what the steps say ----

    @staticmethod
    def _the(m: re.Match[str]) -> bool:
        return before(m).endswith(f"ה{M}")

    @staticmethod
    def _to(m: re.Match[str], joint: str) -> str:
        """The word between two ends: "3-5" is "שלוש עד חמש", and "בין 3-5" is "בין שלוש לחמש"."""
        if re.fullmatch(DASH, joint) or joint == " עד ":
            moved = f" ל{M}" in m[0] and MOVED.search(before(m))
            return " ל" if BETWEEN.search(before(m)) or moved else " עד "
        return joint.replace(M, "")

    @staticmethod
    def _half_day(sign: str | None) -> str:
        return {"a": " לפנות בוקר", "p": " אחר הצהריים"}[sign[0].lower()] if sign else ""

    @staticmethod
    def _size(m: re.Match[str]) -> str:
        found = None if m[4] else noun(after(m))
        name = UNITS[plain(m[4])] if m[4] else None
        gender = name[3] if name else found.gender if found and found.word in {"מטר", "מטרים"} else "f"
        # A relay: "4X100 מטר".
        if m[1] == "4" and m[2] in {"50", "100", "200", "400"} and not m[3]:
            return f"{say(4)} על {say(m[2])}" + (f" {name[2]}" if name else "")
        said = " על ".join(number_of(part, gender) for part in m.groups()[:3] if part)
        return said + (f" {name[2]}" if name else "")

    @staticmethod
    def _sum(sign: str) -> str:
        said = SUMS[sign]
        return f" {said}" + ("" if said[-2:] in {" ל", " מ"} else " ")

    @staticmethod
    def _phone(number: str) -> str:
        digits = re.sub(r"\D", "", number)
        code = 3 if digits[1] in "57" else 2
        return ", ".join(map(spell, (digits[:code], digits[code : code + 3], digits[code + 3 :])))

    @staticmethod
    def _class(m: re.Match[str]) -> str:
        said = f"{m[1]} {letters(m[3])}"
        if m[5]:
            joint = re.sub("[-־]$", "", m[4][: -len(m[5])])
            said += (" עד " if not joint.strip() or re.fullmatch(DASH, m[4][: -len(m[5])]) else joint) + letters(m[5])
        return said + (f" {say(m[6].strip(' -'))}" if m[6] else "")

    @staticmethod
    def _month(name: str) -> str:
        return FULL_MONTHS[MONTHS[plain(name)] - 1] if name != "מרס" else name

    def _month_day(self, m: re.Match[str], day: str, prefix: str, month: str, year: str | None) -> str:
        return f"{day_of(day, the=self._the(m))} {prefix or 'ב'}{self._month(month)}" + (
            f" {say(year)}" if year else ""
        )

    def _date(self, m: re.Match[str], day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        return f"{day_of(day, the=self._the(m))} ב{FULL_MONTHS[int(month) - 1]}" + (f" {say(year)}" if year else "")

    @staticmethod
    def _is_day(m: re.Match[str]) -> bool:
        """Whether two numbers with a stroke are a day: "קריאת מונה 1/12:", "05/08"."""
        ahead = before(m)
        if ADDRESS.search(ahead) or LABEL.search(ahead) or RATED.search(ahead):
            return False
        return bool(
            ON_DAY.search(ahead)
            or EVENT.search(ahead)
            or re.match(r"\s?:(?!\d)", after(m))
            or "0" in {m[1][0], m[2][0]}
        )

    def _short_date(self, m: re.Match[str]) -> str | None:
        ahead = before(m)
        if not is_date(m[1], m[2]):
            return None
        if DAY_AFTER.match(after(m)) or re.search(rf"{WEEKDAY}[ ,]{{1,2}}(?:ה{M})?$", ahead):
            return self._date(m, m[1], m[2])
        if not ON_DAY.search(ahead) or noun(after(m)):
            return None
        if RATED.search(ahead) or CHANGED.search(ahead):
            return None
        # "1.2 לייצג" is a part of a contract, "19.12 - ..." a day.
        if re.search(r"(?:^|\n|\()\s*$", ahead) and not (len(m[2]) == 2 and re.match(r"\s?[-–,:)]", after(m))):
            return None
        # "מ-1.5 עד 2".
        if re.search(rf"[מל]{M}$", ahead) and re.match(r"\s?(?:עד|ל\u2060)", after(m)) and "0" not in m[2]:
            return None
        said = self._date(m, m[1], m[2])
        return said and said + ("." if m[0].endswith(".") and re.match(r"\s*(?:$|\n)", after(m)) else "")

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, last, last_month, last_year = m.groups()
        sure = (
            year
            or last_year
            or ON_DAY.search(before(m))
            or month[0] == "0"
            or re.search(rf"/\d+ (?:ו?עד|ל{M})", m[0])
            # "בין 1.7 ל-15.7".
            or (BETWEEN.search(before(m)) and int(last) > 12 and not noun(after(m)))
        )
        first, end = self._date(m, day, month, year), self._date(m, last, last_month, last_year)
        return f"{first}{self._to(m, ' עד ')}{end}" if sure and first and end else None

    def _days_of_month(self, m: re.Match[str]) -> str | None:
        if not is_date(m[2], m[3]) or not is_date(m[1], "1") or int(m[1]) >= int(m[2]):
            return None
        if not (m[4] or ON_DAY.search(before(m)) or m[3][0] == "0"):
            return None
        return f"{day_of(m[1], the=self._the(m))}{self._to(m, ' עד ')}{self._date(m, m[2], m[3], m[4])}"

    def _pair(
        self,
        m: re.Match[str],
        first: str,
        joint: str | None,
        last: str | None,
        by: Callable[[str], str | None],
        gender: str = "m",
    ) -> str:
        if not last or not joint:
            return by(first)
        if re.fullmatch(DASH, joint) and parse(first) > parse(last):
            first, last = last, first
        return f"{self._whole(first, gender, half=True)}{self._to(m, joint)}{by(last)}"

    def _amount(
        self,
        m: re.Match[str],
        first: str,
        joint: str | None,
        last: str | None,
        big: str | None,
        sign: str,
        per: str | None,
        minus: str = "",
    ) -> str:
        key = plain(sign)
        name = MONEY.get(key) or MONEY[{"ש": "₪", "ד": "$"}.get(key[0], "€")]
        # "180 שקלים חדשים".
        if key == "שקלים" and re.match(r"\sחדשים(?!\w)", after(m)):
            name = [*name[:2], "שקלים", *name[3:]]
        said = self._pair(
            m,
            first,
            joint,
            last,
            lambda digits: f"{scaled(digits, BIG.get(plain(big), 6))} {name[2]}" if big else self._price(digits, name),
        )
        return f"{minus}{said}" + (f" {PER[plain(per)]}" if per else "")

    @staticmethod
    def _price(digits: str, name: list[str]) -> str:
        if re.fullmatch(r"\d{1,3}\.\d00", digits):
            digits = digits.replace(".", "")
        whole, decimals = parse(digits)
        if not decimals.strip("0") or len(decimals) != 2 or not name[4]:
            return some(digits, name)
        small = int(decimals)
        cents = f"{name[4] if small != 1 else 'אגורה'}"
        coins = f"{say(small, name[5], bound=True)} {cents}" if small > 1 else f"{cents} {ONES[name[5]][1]}"
        whole_said = name[0] if whole == 1 else f"{say(whole, name[3], bound=True)} {name[1]}"
        return f"{whole_said} ו{coins}" if whole else coins

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        if "/" in m[0] and re.search(rf"(?:קומה|(?<!\w)ק{TICK}) $", before(m)):
            return f"{say(first)} מתוך {say(last)}"
        # "Windows 7/8".
        if "/" in m[0] and not whole and re.search(r"[A-Za-z]{2} $", before(m)):
            return f"{say(first)} {say(last)}"
        if "/" in m[0] and (first >= last or LABEL.search(before(m)) or GRADE.search(before(m))):
            return None
        if last in PARTS:
            one, more = PARTS[last]
            said = one if first == 1 else f"{say(first, 'm', bound=True)} {more}"
        else:
            name = NTH_PARTS[last - 5]
            said = name if first == 1 else f"{say(first, 'f', bound=True)} {name[:-1]}ות"
        name = UNITS[plain(unit)] if unit else None
        if not whole:
            return said + (f" {name[0]}" if name else "")
        if whole == "1" and name:
            return f"{name[0]} ו{said}"
        gender = name[3] if name else found.gender if (found := noun(after(m))) else "f"
        return f"{say(whole, gender)} ו{said}" + (f" {name[1]}" if name else "")

    def _range(self, m: re.Match[str]) -> Said:
        first, first_unit, joint, last, big, unit, per = m.groups()
        dashed = bool(re.fullmatch(DASH, joint))
        if first_unit and not unit:
            # "2%-3".
            if not dashed or noun(after(m)):
                return None
            unit = first_unit
        # "3 שע' ו-20 דק'".
        if first_unit and unit and plain(first_unit) != plain(unit):
            return None
        if big and not unit:
            return self._pair(m, first, joint, last, lambda digits: scaled(digits, BIG[plain(big)]))
        if unit:
            name = UNITS[plain(unit)]
            return self._pair(
                m, first, joint, last, lambda digits: self._unit(m, digits, big, unit, per), "m" if big else name[3]
            )
        if not dashed:
            return None
        found = None if LABEL.search(before(m)) else noun(after(m))
        # "ילדים 10-17- 4.5 יורו": the noun belongs to the price.
        if found and not found.direct and re.match(r"-\s", after(m)):
            found = None
        low, high = parse(first), parse(last)
        if (
            found
            and found.direct
            and found.word in DUALS
            and not low[1]
            and not high[1]
            and not found.the
            and low[0] in {1, 2}
        ):
            start = ONE_OF.get(found.word, "חודש") if low[0] == 1 else DUALS[found.word]
            end = DUALS[found.word] if high[0] == 2 else f"{say(high[0], found.gender)} {found.word}"
            return f"{start}{self._to(m, joint)}{end}", m.end() + found.end
        gender = found.gender if found else "f"
        # A text that was turned around: "במהירות 100-90 קמ״ש".
        if low > high and (found or LABEL.search(before(m))):
            first, last = last, first
        end = say(last, gender, bound=True) if found and last == "2" else self._whole(last, gender, half=bool(found))
        return f"{self._whole(first, gender, half=bool(found))}{self._to(m, joint)}{end}"

    @staticmethod
    def _whole(digits: str, gender: str, *, half: bool) -> str:
        whole, decimals = parse(digits)
        if half and decimals.rstrip("0") == "5" and whole:
            return f"{say(whole, gender)} וחצי"
        return number_of(digits, gender)

    @staticmethod
    def _unit(m: re.Match[str], digits: str, big: str | None, unit: str, per: str | None) -> str | None:
        key = plain(unit)
        # "iPhone 5s", "4K", and a house number with a letter.
        if key.isascii() and DEVICE.search(before(m)):
            return None
        if key == "G" and digits in {"2", "3", "4", "5", "6"}:
            return f"{say(digits)} ג'י"
        name = UNITS[key]
        # "גובה 1.80 מ'".
        if name[0] == "מטר" and re.fullmatch(r"1\.[1-9]\d", digits) and digits != "1.50":
            return f"מטר {say(digits[2:])}"
        said = f"{scaled(digits, BIG[plain(big)])} {name[2]}" if big else some(digits, name)
        return said + (f" {PER[plain(per)]}" if per else "")

    @staticmethod
    def _code(m: re.Match[str]) -> str | None:
        """Names with numbers: "COVID-19", "A4", "V6"."""
        name, hyphen, digits, sign, more, letter = m.groups()
        said = groups(digits) if len(digits) > 4 or digits[0] == "0" else say(digits)
        if more:
            said += (" נקודה " if sign == "." else ", ") + (groups(more) if more[0] == "0" else say(more))
        return f"{name}{hyphen if name.lower() == 'covid' else ' '}{said}" + (f" {letter}" if letter else "")

    def _word(self, m: re.Match[str]) -> str | None:
        key = plain(m["word"])
        said = WORDS[key]
        follows = after(m)
        # "שב״כ" is a word of its own.
        if key == 'ב"כ' and "ש" in m["pre"]:
            return None
        # "ות״ת" is the committee that plans the universities.
        if key == 'ת"ת' and m["pre"].endswith("ו"):
            if not re.search(
                rf"(?<!\w)ו?(?:יו{QUOTE}ר|חבר\w*|מל{QUOTE}ג|תקציב\w*|מודל|החלט\w*|המלצ\w*|נציג\w*|של) $", before(m)
            ):
                return None
            return f"{m['pre'][:-1]}הוועדה לתכנון ולתקצוב"
        # "בימ״ש המחוזי": the adjective has the article of its noun.
        if len(said) > 1 and re.match(
            r"\sה(?:מחוזי|עליון|יסודי|תיכון|ממלכתי|כללי|ממשלתי|ציבורי|מקומי|צבאי|ארצי|אזורי|פרטי)(?!\w)", follows
        ):
            said = said[1:]
        if key == 'מצ"ב' and (thing := re.match(r"\s([א-ת]{3,})", follows)) and thing[1] not in STOP:
            bare = re.sub("^ה", "", thing[1])
            gender = many(bare)
            if OPENS.search(before(m)) and thing[1][0] not in "לבכ":
                return (
                    m["pre"]
                    + (
                        {"m": "מצורפים", "f": "מצורפות"}[gender]
                        if gender
                        else {"m": "מצורף", "f": "מצורפת"}[single(bare)]
                    )
                    + " בזאת"
                )
        if key in {"טל.", "עמ.", "ס'"} and not re.match(r"[\s:]*\d", follows):
            return None
        if key == 'ת"א' and re.match(r"\s?\d+[-/]\d", follows):
            return f"{m['pre']}{m['he']}תיק אזרחי"
        if key in {'ח"פ', "ח.פ.", "ח.פ"} and not re.match(r"[\s:]*(?:מס|\d)", follows):
            return None
        if key == 'ת"ד' and not re.match(r"[\s:]*\d", follows):
            return None
        if key == 'מ"מ' and not re.match(r"\s(?:ראש|יו|מנכ|מנהל|שר|נשיא|מפקד|מזכיר|היו|המנכ)", follows):
            return None
        if key in NAMES and (name := re.match(r"\s([א-ת]+)", follows)) and name[1] in WOMEN:
            long = NAMES[key]
            return m["pre"] + (long.replace(" ", " ה") if m["he"] and " הכ" not in long else long)
        if key == 'יו"ר' and not m["he"] and re.match(r"\sה", follows):
            return f"{m['pre']}{said[0]}"
        long = said[-1] if m["he"] and len(said) > 1 else m["he"] + said[0]
        ends = key.endswith(".") and re.match(r"\s*(?:$|\n)", follows)
        return m["pre"] + long + ("." if ends else "")

    def _plain(self, m: re.Match[str]) -> Said:
        """A number and the noun after it: "2 בנות", "21 יום", "המקום ה-3"."""
        whole, decimals = parse(m[1])
        ahead, follows = before(m), after(m)
        # "לילה 1 במתנה".
        if m[1] == "1" and re.search(
            r"(?<!\w)[ושהבלכמ]{0,2}(?:לילה|יום|חודש|שבוע|ליטר|קילו|כרטיס|אדם|ילד|שקל) $", ahead
        ):
            return "אחד"
        if (
            ahead.endswith(f"ה{M}")
            and m[1].isdigit()
            and is_date(m[1], "1")
            and re.search(rf"{WEEKDAY}[ ,]{{1,2}}ה{M}$", ahead)
            and not noun(follows)
        ):
            return day_of(m[1], the=True)
        if re.fullmatch(r"0\d+", m[1]) or (m[1].isdigit() and len(m[1]) > 9):
            return groups(m[1])
        labelled = LABEL.search(ahead)
        found = noun(follows)
        # "1 מכל 10 עונה לי": a verb, for a noun would be in the plural.
        if found and found.word == "עונה" and 1 < whole <= 10:
            found = None
        # "ב-13 בחודש".
        if re.search(rf"(?<!\w)[וש]?[בה]{M}$", ahead) and re.match(r"\s[בל]חודש(?!\w)", follows) and is_date(m[1], "1"):
            return day_of(m[1], the=self._the(m))
        # "דירה 4 חדרים".
        if labelled and found and found.word not in COUNTED:
            found = None
        if not found and not decimals and re.match(rf"{JOINT}(?:ה{M})?\d\d?(?:{JOINT}\d\d?)*\s[בל]{MONTH}", follows):
            return day_of(m[1], the=self._the(m))
        if ahead.endswith(f"ה{M}") and not decimals and (not found or found.the):
            if re.search(rf"שנות ה{M}$", ahead) and not whole % 1000 and whole:
                return "אלפיים" if whole == 2000 else say(whole)
            if (gender := ordinal_gender(ahead)) and not re.match(r"\sוחצי", follows):
                return NTH[gender][whole] if 0 < whole <= 10 else say(whole, gender)
        if not found:
            if re.search(r"(?<!\w)[ולמ]{0,2}מקום $", ahead) and not decimals and 0 < whole <= 10:
                return NTH["m"][whole]
            if decimals == "5" and whole and re.search(r"(?<!\w)[ושהכלבמ]{0,2}(?:גיל|בן|בת) $", ahead):
                return "שנה וחצי" if whole == 1 else f"{say(whole)} וחצי"
            # "ב-7.90" is a price.
            if decimals in {"50", "90", "99"} and (
                PAID.search(ahead) or (ahead.endswith(f"ב{M}") and not CHANGED.search(ahead))
            ):
                return f"{say(whole)} {say(decimals)}"
            people = (
                not labelled
                and not RATED.search(ahead)
                and (
                    re.search(r"(?<!\w)[ושהבכלמ]{0,2}(?:פי|מתוך|מכל|כל) $", ahead)
                    or re.match(r"\s(?:מתוך|מכל|מהם)(?!\w)", follows)
                )
            )
            # "קומה 2 מתוך 4".
            if people and (row := re.search(r"([א-ת]+) (?:\d+ )?(?:מתוך )?$", ahead)):
                people = not (row[1].endswith("ות") or row[1] in F_ONE | {"דעת", "אחת"})
            if people and re.search(rf"(?<!\w){LABEL_WORD} \d+ מתוך $", ahead):
                people = None
            return self._whole(m[1], "m" if people else "f", half=bool(people))
        word, gender, the, end, direct = found
        if direct and not decimals and not the:
            if whole == 1 and word in M_ONE | F_ONE and not ahead.endswith("+"):
                return f"{word} {ONES[gender][1]}", m.end() + end
            if whole == 2 and word in DUALS:
                return DUALS[word], m.end() + end
        if direct and decimals.rstrip("0") == "5" and whole == 1 and (word in ONE_OF or word in M_ONE | F_ONE):
            return f"{ONE_OF.get(word, word)} וחצי", m.end() + end
        if direct and decimals.rstrip("0") == "5":
            return f"{say(whole, gender)} וחצי" if whole else "חצי"
        if decimals.strip("0"):
            return number_of(m[1])
        return say(whole, gender, bound=direct, the=the and direct and not ahead.endswith(f"ה{M}"))
