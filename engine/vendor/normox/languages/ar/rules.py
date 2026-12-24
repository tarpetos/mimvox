"""Modern Standard Arabic: a count takes the other gender of its noun, and tens and pairs show the case."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, NamedTuple

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps, is_letter
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]


class Unit(NamedTuple):
    one: str
    many: str
    gender: str
    adjective: str = ""
    tail: str = ""
    cent: str = ""
    cents: str = ""
    cent_gender: str = ""
    cent_digits: str = "0"


class Noun(NamedTuple):
    one: str
    gender: str
    is_plural: bool
    written: str
    known: bool


UNITS = {name: Unit(*said.split("|")) for name, said in DATA["units"].items()}
MONEY = {name: Unit(*said.split("|")) for name, said in DATA["money"].items()}
WEST, MOON = DATA["months"]["west"], DATA["months"]["moon"]
WORDS = DATA["near"]
WOMEN, MEN = set(DATA["women"]), set(DATA["men"])


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def plain(word: str) -> str:
    """A word as the lists are compared: without vowel marks and with one Alif."""
    return re.sub("[إأآ]", "ا", re.sub("[ً-ْـ]", "", word))


VOWELS = dict.fromkeys(range(0x64B, 0x653), "ـ")

# ---- the words of a number ----

ONES = {
    "m": ["", "واحد", "", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة", "عشرة"],
    "f": ["", "واحدة", "", "ثلاث", "أربع", "خمس", "ست", "سبع", "ثماني", "تسع", "عشر"],
}
TWO = {"mo": "اثنين", "mn": "اثنان", "fo": "اثنتين", "fn": "اثنتان"}
TENS = ["", "", "عشر", "ثلاث", "أربع", "خمس", "ست", "سبع", "ثمان", "تسع"]
HUNDREDS = ["", "مئة", "", "ثلاثمئة", "أربعمئة", "خمسمئة", "ستمئة", "سبعمئة", "ثمانمئة", "تسعمئة"]
SCALES = [
    (10**12, "تريليون", "تريليونات"),
    (10**9, "مليار", "مليارات"),
    (10**6, "مليون", "ملايين"),
    (1000, "ألف", "آلاف"),
]
NTH = {
    "m": ["", "أول", "ثاني", "ثالث", "رابع", "خامس", "سادس", "سابع", "ثامن", "تاسع", "عاشر"],
    "f": ["", "أولى", "ثانية", "ثالثة", "رابعة", "خامسة", "سادسة", "سابعة", "ثامنة", "تاسعة", "عاشرة"],
}


def teen_or_less(number: int, gender: str, case: str, *, bound: bool) -> str:
    if number == 2:
        return TWO[gender + case]
    if number == 8 and gender == "f" and not bound:
        return "ثمان"
    if number <= 10:
        return ONES[gender][number]
    tail = "عشر" if gender == "m" else "عشرة"
    if number == 11:
        return f"{'أحد' if gender == 'm' else 'إحدى'} {tail}"
    if number == 12:
        return f"{TWO[gender + case][:-1]} {tail}"
    return f"{ONES[gender][number - 10]} {tail}"


def below_thousand(number: int, gender: str, case: str, *, bound: bool) -> list[str]:
    """The parts of a number that are joined by "and". A bound one stands right ahead of its noun."""
    hundreds, rest = divmod(number, 100)
    parts = []
    if hundreds == 2:
        parts.append(("مئت" + ("ي" if case == "o" else "ا")) + ("" if bound and not rest else "ن"))
    elif hundreds:
        parts.append(HUNDREDS[hundreds])
    if rest > 19:
        one = rest % 10
        if one:
            is_first = one == 1 and gender == "f"
            parts.append("إحدى" if is_first else teen_or_less(one, gender, case, bound=False))
        parts.append(TENS[rest // 10] + ("ين" if case == "o" else "ون"))
    elif rest:
        parts.append(teen_or_less(rest, gender, case, bound=bound))
    return parts


def count(number: int, gender: str = "m", case: str = "o", *, bound: bool = False) -> str:
    """The words of a number for a noun of this gender. The case is "n" for the subject and "o" for the others."""
    if not number:
        return "صفر"
    if number >= 10**15:
        return spell(str(number))
    parts = []
    for size, one, many in SCALES:
        times, number = divmod(number, size)
        if not times:
            continue
        ending = "ن" if number or not bound else ""
        if times == 1:
            parts.append(one)
        elif times == 2:
            parts.append(one + ("ي" if case == "o" else "ا") + ending)
        else:
            rest = times % 100
            noun = many if 3 <= rest <= 10 else one + "ا" if rest > 10 and ending else one
            parts.append(f"{' و'.join(below_thousand(times, 'm', case, bound=True))} {noun}")
    if number:
        parts += below_thousand(number, gender, case, bound=bound)
    return " و".join(parts)


def definite(words: str) -> str:
    """Reads "خمسة وعشرين" as "الخمسة والعشرين"."""
    return "ال" + words.replace(" و", " وال")


def nth(number: int, gender: str, case: str = "o") -> str:
    """The ordinal with the article: "الخامسة والعشرين"."""
    if not 0 < number < 100:
        return definite(count(number, gender, case))
    if number <= 10:
        return "ال" + NTH[gender][number]
    first = {"m": "حادي", "f": "حادية"}[gender] if number % 10 == 1 else NTH[gender][number % 10]
    if number < 20:
        return f"ال{first} {'عشر' if gender == 'm' else 'عشرة'}"
    tens = "ال" + TENS[number // 10] + ("ين" if case == "o" else "ون")
    return f"ال{first} و{tens}" if number % 10 else tens


def dual(word: str, case: str) -> str:
    stem = word[:-1] + "ت" if word.endswith("ة") else word[:-1] + "ي" if word.endswith("ى") else word
    return stem + ("ين" if case == "o" else "ان")


def object_form(word: str) -> str:
    """The singular after 11 to 99: "كيلومترا"."""
    return word if word.endswith(("ة", "ا", "ى", "و", "ي", "اء")) or word in STIFF else word + "ا"


STIFF = {"غيغابايت", "ميغابايت", "كيلوبايت", "تيرابايت", "غيغابت", "ميغابت", "بيتكوين", "مللي أمبير", "غيغاهرتز"}
STIFF |= {"بار", "كيلو فولت أمبير"}
STIFF |= {"ميغاهرتز", "كيلوهرتز", "هرتز", "واط", "كيلوواط", "ميغاواط", "فولت", "ميغابكسل", "ديسيبل", "تيثر", "ين", "سن"}


def adjective(unit: Unit) -> str:
    return unit.adjective + ("ة" if unit.adjective and unit.gender == "f" else "")


def joined_words(*words: str) -> str:
    return " ".join(word for word in words if word)


def measured(number: int, unit: Unit, case: str = "o", *, half: bool = False) -> str:
    """A whole number with its unit, and "and a half" after it."""
    rest, tail = number % 100, joined_words("ونصف" if half else "", unit.tail)
    single = joined_words(unit.one, adjective(unit))
    if number == 1:
        said = joined_words(single, "" if half or unit.tail else ("واحد" if unit.gender == "m" else "واحدة"))
    elif number == 2 and unit.one not in STIFF and not unit.one.endswith(("و", " ثانية")):
        said = joined_words(dual(unit.one, case), dual(adjective(unit), case) if unit.adjective else "")
    else:
        if 3 <= rest <= 10:
            noun = joined_words(unit.many, unit.adjective + "ة" if unit.adjective else "")
        elif rest > 10:
            ending = "ا" if unit.adjective and unit.gender == "m" else ""
            noun = joined_words(object_form(unit.one), adjective(unit) + ending)
        else:
            noun = single
        said = f"{count(number, unit.gender, case, bound=True)} {noun}"
    return joined_words(said, tail)


def spell(digits: str) -> str:
    return " ".join(count(int(digit)) for digit in digits)


def decimals(part: str) -> str:
    """What stands after the point: "05" keeps its zero, and a long one is read digit by digit."""
    if len(part) > 3 or part[:2] == "00":
        return spell(part)
    return f"صفر {count(int(part[1:]))}" if part[0] == "0" and part != "0" else count(int(part))


def valued(whole: int, part: str, case: str = "o") -> str:
    """A number alone, whole or with decimals."""
    if not part.strip("0"):
        return count(whole, case=case)
    if part.rstrip("0") == "5":
        return f"{count(whole, case=case)} ونصف" if whole else "نصف"
    return f"{count(whole, case=case)} فاصل {decimals(part)}"


# ---- the noun after a number ----

NOUNS: dict[str, Noun] = {}
for kind, entries in DATA["nouns"].items():
    for entry in entries:
        single_form, *plurals = entry.split(":")
        for number_of, form in enumerate([single_form, object_form(single_form), *plurals]):
            NOUNS.setdefault(plain(form), Noun(single_form, kind, number_of > 1, form, known=True))
STOP = {plain(word) for word in DATA["stop"]}
FEMININE = set(DATA["feminine"])
MASDAR = re.compile(r"(?:است\w+|ان\w{2}ا\w|ا\wت\w+|ت\w{2}ي\w)ات")


def guess(word: str) -> Noun:
    """A noun that no list has, by its ending."""
    if word.endswith("ات") and len(word) > 4:
        is_man = MASDAR.fullmatch(word) and not word.endswith("يات")
        return Noun(word, "m" if is_man else "f", is_plural=True, written=word, known=False)
    if word.endswith("ة"):
        # "أجهزة" and "أسئلة" are many things of a masculine kind.
        many = re.fullmatch(r"ا\w{3}ة", word) is not None
        return Noun(word, "m" if many else "f", is_plural=many, written=word, known=False)
    return Noun(word, "f" if word in FEMININE else "m", word.endswith(("ين", "ون")), word, known=False)


CONTAINERS = set(DATA["containers"])


def holds(text: str, at: int) -> bool:
    """Whether the thing measured follows: "2 كوب ماء" loses the end of its pair, "2 كوب كبير" does not."""
    word = re.compile(r"\s([\u0621-\u0652]{3,})").match(text, at)
    if not word:
        return False
    name = plain(word[1])
    return name not in STOP and not re.match(r"ال|لل|و|ب|ل|(?:كبير|صغير|واحد|كامل|اضافي)", name)


# ---- patterns ----

L = "[^\\W\\d_]"
N = (
    r"(?:[1-9]\d{0,2}(?:,\d{3})+(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}, 000(?!\d)|\d+(?:[.,]\d+)?)"
)
# Nothing but "and", "with", "for", "like" may touch a number from the front.
FREE = r"(?:(?<![^\W_])|(?<=(?<![^\W_])[وفبلك])|(?<=(?<![^\W_])[وف][بلك]))(?<![\d/]/)(?<!\d[.,:/-])(?<!\d)"
END = r"(?!\d|[.,:/-]\d)"
WORD_END = r"(?![^\W_]|\.[^\W\d_])"
DASH = r"\s?[-–—~]\s?"
TO = rf"(?:{DASH}|\s(?:إلى|الى|حتى|لغاية)\s?)"
PERIODS = dict(pair.split(":") for pair in DATA["per"]["period"])
UNIT = (
    rf"(?:{either([*UNITS, *MONEY])})(?:(?<=[°º″²³$€£¥₪₺₽₹])(?![\d²³]|م{WORD_END})"
    rf"|(?![\w²³°]|/(?!(?:ال)?(?:{either([*PERIODS, *UNITS])})(?!\w))|\.[^\W\d_]))"
)
SIGN = r"(?:US\$|[$€£¥₪₺]|(?:USD|EUR|SAR|AED|EGP|KWD|QAR|GBP|JOD)(?!\w))"
DOTTED = either(name for name in MONEY if name[0] > "ء" and "." in name)
AHEAD = rf"(?:{DOTTED}|(?:SR|KD|QR|LE|DH|DA|BHD|OMR|TND|MAD)(?!\w))"
BIG = dict.fromkeys(["ألف", "الف", "آلاف", "الاف", "الآف", "ألفا", "ألفـا", "k", "K"], 1000)
BIG |= dict.fromkeys(["مليون", "ملايين", "مليونا", "مليونـا", "M", "mn", "million"], 10**6)
BIG |= dict.fromkeys(["مليار", "مليارات", "مليارا", "مليارـا", "بليون", "B", "bn", "billion"], 10**9)
BIG |= dict.fromkeys(["تريليون", "ترليون", "تريليونات", "تريليونا"], 10**12)
BIGS = rf"(?:{either(BIG)})(?!\w)"
ALL_MONTHS = [*WEST, *DATA["months"]["other"], *MOON, *DATA["months"]["moon_other"]]
MONTH = rf"(?:{either(ALL_MONTHS)})(?!\w)"
DAY = rf"(?:{either(DATA['days'])})"
D, MM, YEAR = r"(0?[1-9]|[12]\d|3[01])", r"(0?[1-9]|1[0-2])", r"(1[2-9]\d\d|20\d\d)"
ERA = r"(?:\s?(هـ|ه|م)(?!\w|\.\w))?"
HOUR, MINUTE = r"([01]?\d|2[0-4])", r"([0-5]\d)"
PART = {"ص": "صباحا", "م": "مساء", "AM": "صباحا", "PM": "مساء", "am": "صباحا", "pm": "مساء", "a.m.": "صباحا"}
PART |= {"p.m.": "مساء", "ظ": "ظهرا", "ق.ظ": "قبل الظهر", "ب.ظ": "بعد الظهر", "ق ظ": "قبل الظهر", "ب ظ": "بعد الظهر"}
PARTS = rf"(?:{either(PART)})(?![\w/]|\.\w)"
PART_WORD = (
    r"(?:بتوقيت|ت\s?\.?\s?غ|GMT|UTC|(?:ال)?(?:صباحا?|مساءـ?ا?|ظهرا?|عصرا?|ليلا?|فجرا?"
    r"|صبح|مسا|مغرب|عشاء?|بعد (?:ال)?ظهر|قبل (?:ال)?ظهر|بالليل))ـ?(?!\w)"
)
# A word that a number is typed onto, and a number in groups of three with spaces.
GLUED = r"(?<=[\u0621-\u064a]{3})(?<!وال)(?<!بال)(?<!فال)(?<!كال)(?<!ولل)(?<!فلل)(?=\d)(?![23](?!\d))"
SPACED = re.compile(r"(?<![\w.,/:+*#-])(?<!\d )[1-9]\d{0,2}(?: \d{3})+(?![\w]| \d|[.,:/-]\d)")
# The police weigh these in grams: "21,600 كيلو" is 21.6.
DRUGS = re.compile(
    r"((?:مخدر|حشيش|هيروين|كوكايين|بانجو|أفيون|هيدرو)[^.\n]{0,30}\s\d{1,2}),(\d{1,2}?)0+(?=\s?(?:كيلو|كج|كغ))"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start()).replace("ـ", "")


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def near(words: str | list[str], rest: str = r"[ :]*") -> re.Pattern[str]:
    """One of the words, with or without "and", "in" and the article, and what may stand between it and the place."""
    either_of = words if isinstance(words, str) else "|".join(words)
    return re.compile(rf"(?<!\w)[وف]?[بلك]?(?:ال|لل)?(?:{either_of})(?!\w){rest}$")


CLOCK = near("ساعة|ساعه", r"[^\n.!؟]{0,30}")
CLOCK_NEXT = near("ساعة|ساعه", r"(?: (?:الآن|الان|تمام|حوالي|نحو|قبل|بعد|حدود|في))?[ :(]*")
HOURS_WORD = near(
    r"دوام|موعد\w*|مواعيد|مفتوح\w*|نفتح|يفتح|يغلق|نغلق|تغلق|يبدأ|تبدأ|ينتهي|تنتهي|عمل|يوميا|غدا|بكرة|بكره|اليوم|ص|صباحا|مساء"
    rf"|موعدنا|{DAY[3:-1]}",
    r"[^\n!؟]{0,25}",
)
FILM = re.compile(r"(?:Duration|(?:مدة|طول) (?:ال)?(?:فيديو|مقطع|أغنية|حلقة|تسجيل|فيلم)|الفيديو|المقطع)[ :(]*$")
OR_HOUR = re.compile(r"ساع[ةه] \d{1,2}(?::\d\d)? ?(?:إلى|الى|حتى|[-–]|أو|او|ولا) ?$")
SECOND_HOUR = re.compile(r"(?:إلى|الى|حتى|لغاية|[-–—~]|و|أو)\s?$")
DAY_WORD = rf"يوم|ليوم|بيوم|بتاريخ|تاريخ|الموافق|{DAY[3:-1]}"
SURE_DAY = re.compile(rf"(?<!\w)(?:{DAY_WORD})[ :،(]*$")
ON_DAY = re.compile(rf"(?<!\w)(?:{DAY_WORD}|موعد\w*|مواليد|ميلاد\w*|في|من|إلى|الى|حتى|منذ|لغاية|قبل|بعد)[ :،(]*$")
YEAR_BEFORE = re.compile(r"(?<!\w)[وف]?[بل]?(?:ال|لل)?(?:(سنة|سنه|سنوات)|عام|عامي|أعوام|موسم)[ :(]*$")
AFTER_MONTH = re.compile(rf"(?<!\w)(?:{either(ALL_MONTHS)})\)?[ ,،/-]*(?:من )?$")
SCORE = near(WORDS["score"], r"[^\n.!؟]{0,60}")
CODE = near(WORDS["code"], r"(?: (?:هو|على|رقم|الرقم|البريدي|الخاص|بي|التحقق|الدخول|التفعيل|الخصم))*[ :#(.]*")
NUMBERED = near("رقم", r"(?: \w+)?[ :#(]*")
CALL = near(WORDS["call"], r"[^\n.!؟\d]{0,25}")
# A number of seven digits or more behind these is a telephone number, also with some words between.
CALL_FAR = near(
    r"رقم (?:التالي|الموحد|المجاني|المختصر)|[أا]رقام التالية|اتصل\w*|اتصال|هاتف\w*|جوال|للاستفسار\w*|للحجز|للتواصل",
    r"[^\n!؟]{0,70}",
)
COUNTED = re.compile(r"(?<!\w)(?:حوالي|حوالى|نحو|قرابة|زهاء|خلال|بعد|قبل|منذ|كل|في|من|إلى|الى) $")
RATIO = near(r"بنسبة|نسبة|مقياس|بمقياس|معدل|تركيز|تخفيف", r"(?: \w+)?[ :(]*")
# "شارع" after a number, a comma, or a word that asks for a place.
STREET = re.compile(
    r"(?:^|\n|[\d،,(] |-\s|(?<!\w)(?:و|[وف]?(?:من|في|مع|على|عند|أمام|امام|خلف|بين|ناصية|تقاطع|امتداد|أول|اول|آخر|اخر"
    r"|(?:ال)?عنوان\w*:?|بجوار|قرب)) )$"
)
# The one who killed is named ahead: "أقدم رجل على مهاجمة حضانة، وقتل 24 طفلا".
KILLER = re.compile(
    r"(?:رجل|مسلح|مهاجم|انتحاري|[أا]طلق|هاجم|بمهاجمة|اقتحم|طعن|دهس)(?!\w)[^.\n!؟]{0,120}(?<!\w)[وف]قتل $"
)
# Verbs that make the noun after them the subject: "تأتي الذكرى الـ47".
COMES = re.compile(
    r"(?:(?:^|[.!؟\n]\s?)(?:هذه|هذا)|(?<!\w)[وف]?(?:[تي]أتي|[تي]حل|حلت|حل|[تي]نطلق|انطلقت?|[تي]قام|[أا]قيمت?|[تي]بد[أا]|بد[أا]ت?|انتهت?|[تي]نتهي|هي|هو))"
    rf" ال{L}+ $"
)
LAW = near(r"رقم|قانون|قرار|مرسوم|قضية|دعوى|لائحة|مناقصة|كتاب|تعميم", r"[ :(]*")
MODIFIER = (
    r"(?: (?:فقط|الآن|الان|حاليا|اليوم|(?:ال)?(?:شهري|سنوي|يومي|كلي|نهائي|حالي|جديد|إجمالي|تقريبي)[ةا]?"
    r"|فيها|فيه|(?:بعد|قبل|مع|شامل) \w+))?"
)
SUBJECT = re.compile(rf"(?:(?:^|[.!؟?:\n•*|])\s*[«\"“(]?|(?<!\w)[وف]?(?:{'|'.join(WORDS['subject'])}){MODIFIER} )$")
# "قيمتها 24", "هو 20", "بينهم 3" open a clause of their own, whatever stands ahead of it.
OWN = re.compile(
    r"(?<!\w)(?<!من )(?<!في )(?<!على )(?<!عن )(?<!مع )(?<!بلوغ )"
    rf"[وف]?(?:{'|'.join(WORDS['own'])})(?:ه|ها|هم|هن|ك|ي|نا)"
    r"(?: (?:فقط|حاليا|الآن|الان|اليوم))? \(?$"
    r"|(?<!\w)(?:[وف]?(?:هو|هي)|(?:من|ضمن|بين)(?:هم|ها|هن)) \(?$"
)
VERB_NEXT = re.compile(
    rf"(?<!\w)[وف]?(?:(?:{'|'.join([*WORDS['verb'], *WORDS['amount']])})"
    r"|(?:كان|كانت|يكون|تكون|ليس|ليست)(?: \w+){0,3}) $"
)
VERB = re.compile(rf"(?<!\w)[وفل]?(?:{'|'.join([*WORDS['verb'], *WORDS['amount']])})(?!\w)[^.\n،,]{{0,30}}$")
AMOUNT = re.compile(rf"(?<!\w)[وفل]?(?:{'|'.join(WORDS['amount'])}) $")
# The items of an advert or of a list, and what stands after a bullet.
ITEM = re.compile(
    rf"(?:(?:^|[.!؟\n:])\s*(?:{'|'.join(WORDS['advert'])})(?!\w)|: [\d½¼¾⅓⅔⅛])[^.!؟\n]*[،,+] $"
    r"|(?:^|\n)\s*(?:[-–—·▪✓●►]|\(?\d{1,2}[).-])\s*$|(?<!رقم )(?<!مادة )\(\d{1,2}\) $"
)
# "كان عمره 20" and "إن سعره 20" ask for the other form.
OBJECT = re.compile(
    r"(?<!\w)[وف]?(?:كان|كانت|يكون|تكون|ليس|أصبح|بلغ|يبلغ|تبلغ|من العمر|في|من|إلى)(?!\w)[^.\n،,]{0,20}$"
)
VERSION = re.compile(
    r"(?i)(?:إصدار|اصدار|نسخة|أندرويد|اندرويد|ويندوز|تحديث|ios|android|windows|version|(?<!\w)v|beta|chrome|bluetooth|usb"
    r"|بلوتوث|برنامج)[ :.]*$"
)
BOOK = near(WORDS["bible"], r" (?:[\d:,،؛;\s–-]*[;؛،,] ?)?")
LINE_START = re.compile(r"(?:^|\n)[ \t]*[(\[]?$")
ORDINALS = {word: gender for gender in "mf" for word in DATA["ordinals"][gender]}
TIME_NOUNS = {*DATA["ordinals"]["time"]}
NTH_BEFORE = re.compile(rf"(?<!\w)[وف]?[بلك]?(?:ال|لل)({either(ORDINALS)}) \(?$")
NTH_PAIR = re.compile(r"(?<!\w)[وفب]?(?:ال|لل)(?:قرن|صف|فصل|طابق|مركز|(?:ماد|دور|مرحل|جول|فقر|سن)(ت))(?:ين|ان) $")
KINGS = re.compile(rf"(?<!\w)(?:{either(DATA['kings'])})(?: (?:{L}+))?? $")
WEEKDAY = re.compile(rf"(?<!\w)[وف]?{DAY} $")
WAR = re.compile(r"(?<!\w)[وبل]?(?:ال|لل)(?:حرب|دورة|مرحلة|درجة|فئة|فقرة|مادة)(?: العالمية)? $")
PLAIN_AFTER_LABEL = re.compile(r"(?<!\w)(?:فيتامين|مبنى|عمارة|بلوك|شقة|فقرة|قسم|شعبة|نموذج|الكبد(?: الوبائي)?|فئة) $")
SUMS = {"+": "زائد", "-": "ناقص", "−": "ناقص", "×": "ضرب", "x": "ضرب", "*": "ضرب", "÷": "على", "/": "على"}
SUMS |= {"=": "يساوي", ">": "أكبر من", "<": "أصغر من", "≥": "أكبر من أو يساوي", "≤": "أصغر من أو يساوي", "≈": "حوالي"}
PRODUCT = re.compile(r"(?:احسب\w*|ناتج|الناتج|حاصل|ضرب|يساوي|مسألة|كم|=)[ :(]*$")
FRACTIONS = {"1/2": "نصف", "1/3": "ثلث", "2/3": "ثلثي", "1/4": "ربع", "3/4": "ثلاثة أرباع", "1/5": "خمس", "1/8": "ثمن"}
VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8"}
LETTER_NOUNS = {"ف": "الفصل", "ج": "الجزء", "ط": "الطابق", "ح": "الحلقة", "س": "السؤال", "د": "الدقيقة"}
COUNTRIES = sorted(DATA["countries"], key=len, reverse=True)
SITES = (
    r"com|net|org|info|gov|edu|io|eg|sa|ae|kw|qa|jo|lb|ma|dz|tn|iq|ps|om|bh|ly|sd|ye|sy|co|tv|me|app"
    r"|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
)
ENGLISH = DATA["english"]
ENGLISH_WORDS = {word for word in DATA["english_words"] if word != "a"}
FILS_THREE = {name for name, unit in MONEY.items() if unit.cent_digits == "3"}
WEIGHTS = ("كغ", "كغم", "كجم", "كج", "kg", "KG", "كم", "كلم", "km", "لتر", "م", "m", "GHz", "طن")
SHORT_UNITS = [
    name for name in UNITS if re.fullmatch("[\u0621-\u064a]{2,4}", name) and name not in {"دق", "وات", "قدم", "متر"}
]
NUMBER_WORD = (
    r"(?:(?:ثلاث|أربع|خمس|ست|سبع|ثمان|تسع)?(?:مئة|مائة|مية)|مئتي|مئتا|ألف|آلاف|مليون|نصف|ربع|عشرين|عشرون"
    r"|(?:ثلاث|أربع|خمس|ست|سبع|ثمان|تسع)[يو]ن|(?:ثلاث|أربع|خمس|ست|سبع|ثماني|تسع|عشر)ة)"
)
BARE = either(name for name in [*UNITS, *MONEY] if re.search(r"\.|[23²³$€£₪₺]$|^(?:[kK][wW][hH]|mAh|GHz|MHz)$", name))


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands in an English sentence: Latin names alone do not count."""
    around = f"{re.split('[.!?] |[\n"“”«»]', before(m))[-1]} {re.split('[.!?] |[\n"“”«»]', after(m))[0]}"
    words = re.findall(r"[a-z']+", around.lower())
    return not re.search("[\u0621-\u064a]", around) and sum(word in ENGLISH_WORDS for word in words) > 1


def groups(written: str) -> str:
    """Digits one by one, in the groups they are written in or in those people make."""
    parts = re.findall(r"\d+", written)
    if len(parts) == 1:
        digits = parts[0]
        sizes = {6: [3, 3], 7: [3, 4], 8: [4, 4], 9: [3, 3, 3], 10: [3, 3, 4], 11: [3, 4, 4], 12: [3, 3, 3, 3]}
        cut = sizes.get(len(digits)) or ([len(digits)] if len(digits) < 6 else [4] * (len(digits) // 4 + 1))
        parts, at = [], 0
        for size in cut:
            parts.append(digits[at : at + size])
            at += size
    return "، ".join(spell(part) for part in parts if part)


def subject(m: re.Match[str]) -> str:
    """The case of a number by what stands ahead of it: "n" where it is the subject, "o" everywhere else."""
    ahead = before(m)
    if own := OWN.search(ahead):
        return "o" if VERB_NEXT.search(ahead[: own.start()]) else "n"
    if KILLER.search(m.string[max(0, m.start() - 160) : m.start()]):
        return "o"
    is_subject = SUBJECT.search(ahead) and not OBJECT.search(ahead) and not VERB.search(ahead)
    return "n" if is_subject or ITEM.search(ahead) else "o"


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


class Rules(Steps):
    signs: ClassVar[dict[int, str]] = {
        **{ord(sign): str(n % 10) for n, sign in enumerate("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")},
        # Marks of the direction of the text.
        **dict.fromkeys(map(ord, "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"), ""),
        ord("٫"): ".",
        ord("٬"): ",",
        ord("٪"): "%",
        ord("−"): "-",
        ord("‑"): "-",
        ord("‐"): "-",
    }

    def prepare(self, text: str) -> str:
        """Digits in one shape, and "بـ 5", "ال 5" as one word."""
        # A zero of these digits also stands for a full stop.
        text = re.sub(r"(?<=[\u0621-\u064a]{2})٠(?=\s|$)", ".", text)
        text = re.sub(r"(?m)^(\s*)٠(?=\s+[\u0621-\u064a])", r"\1•", text)
        text = super().prepare(text)
        text = re.sub(r"(?<=[\u0621-\u064a])ـ+(?=[\u0621-\u064a])", "", text)
        text = re.sub(rf"(?<=\d)،(?=\d{{3}}(?!\d)|\d{{1,2}}\s?(?:%|{UNIT}|{BIGS}))", ",", text)
        text = re.sub(GLUED, " ", text)
        text = SPACED.sub(self._thousands, text)
        text = DRUGS.sub(lambda m: f"{m[1]},{m[2]}", text)
        # News agencies write the decimals first: "5ر0" is 0.5.
        text = re.sub(r"(?<![\w.,])(\d{1,3})ر(\d{1,3})(?![\w.,]\w|\w)", r"\2.\1", text)
        text = re.sub(r"(?<=\d)ـ+|(?<=\d )ـ+(?= \d)", "-", text)
        return re.sub(r"(?<![^\W_])(?<!\.)([وف]?[بلك]|[وف]|[وفبك]{0,2}ال|و?لل)(ـ*)(\s?)(?=\d)", self._glue, text)

    def _thousands(self, m: re.Match[str]) -> str:
        """Reads "250 400" as one number where a thing is counted, and as two after the name of a model."""
        noun, follows = self._noun(after(m)), after(m)
        counted = re.match(rf"\s?(?:%|{UNIT}|{BIGS})", follows) or (noun and noun.known)
        is_model = re.search(r"[A-Za-z]\S* ?$", before(m)) or re.match(r"\s?(?:GB|TB|MB|G|[جغق]ي[جغق]ا)", follows)
        is_code = CODE.search(before(m)) or NUMBERED.search(before(m)) or CALL.search(before(m))
        return m[0].replace(" ", ",") if (counted or m[0].endswith(" 000")) and not (is_model or is_code) else m[0]

    def _glue(self, m: re.Match[str]) -> str:
        label = PLAIN_AFTER_LABEL.search(before(m))
        if label and not m[2]:
            return f"{m[1]} "
        # "ك 5" and "ف 5" with a space are labels, not words.
        return m[0] if m[3] and not m[2] and m[1] in {"ك", "ف"} else m[1]

    def fixed(self, text: str) -> list[Found]:
        """Vowel marks are no letters to a pattern, so each one is a letter that joins there."""
        return super().fixed(text.translate(VOWELS))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """No space after "ب", "ل", "و", and "ل" swallows the Alif of the article."""
        out = []
        for place in super().joined(text, places):
            said = place.said
            ahead = re.search(r"(?<![^\W_])[وف]?[وفبلك]$", text[max(0, place.start - 4) : place.start])
            if AMOUNT.search(text[max(0, place.start - 20) : place.start]):
                said = re.sub(r"^(\s?)(واحد(?= و| بالمئة|$)|(?:ألف|مليون|مليار)(?= و))", r"\1\2ا", said)
            if ahead and said[:1] == " ":
                said = said[1:]
                if ahead[0][-1] == "ل" and said.startswith("ال"):
                    said = said[1:]
            elif is_letter(said[:1]) and re.search(
                r"[\u0621-\u064a][.:،؛]$", text[max(0, place.start - 2) : place.start]
            ):
                said = f" {said}"
            out.append(place._replace(said=said))
        return out

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._ranges()
        yield from self._labels()
        yield from self._money()
        yield from self._articles()
        yield from self._letters()
        yield from self._numbers()
        yield from self._words()

    # ---- places ----

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*|\[[^\]\s]{1,20} [^\]\n]{0,80}=[^\]\n]{0,80}\]"
                rf"|(?<![\w.-])[A-Za-z0-9][\w-]*(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>،]*[^\s<>.,;:!?)،])?(?!\w)|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        names = DATA["letters"]
        yield rf"(?<!\w)({either(names)})(?!\w)", lambda m: names[m[1]]
        yield (
            r"(?<!\w)([A-Z]{2})(\d\d(?:\s?\d{4}){3,6}(?:\s?\d{1,3})?)(?!\w)",
            lambda m: f"{m[1]} {groups(m[2])}" if " " in m[2] or len(m[2]) > 12 else None,
        )
        yield (
            r"(?<![\w/])24\s?/\s?7(?![\w/])|(?<![\w/])7/24(?![\w/])",
            lambda _: "أربعا وعشرين ساعة طوال أيام الأسبوع",
        )
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )
        yield (
            rf"(?<!\w)({either(ENGLISH['months'])}) (\d\d?),? {YEAR}(?!\w)",
            lambda m: f"{m[1]} {english(int(m[2]))}, {english(int(m[3]))}",
        )
        yield (
            r"(?:(?<![\w.,:/-])|(?<=(?<!\w)[vV]))\d{1,5}(?:\.\d{1,5}){2,}(?![\w]|\.\d)",
            lambda m: (
                None
                if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", m[0])
                or (is_date(*m[0].split(".")[:2]) and re.search(r"\.(?:19|20)\d\d$", m[0]))
                else " نقطة ".join(count(int(part)) for part in m[0].split("."))
            ),
        )
        yield (
            r"(?:(?<![\w.,:/-])|(?<=(?<!\w)[vV]))(\d+)\.(\d+)(?![\w%]|[.,:/]\d)",
            lambda m: f"{count(int(m[1]))} نقطة {count(int(m[2]))}" if VERSION.search(before(m)) else None,
        )
        yield r"(?<![\w.,])([1-9]\d?)ª(?!\w)", lambda m: nth(int(m[1]), "f")
        yield (
            r"(?<=PCIe )(\d)(?:\.(\d))? x(\d\d?)(?!\w)",
            lambda m: f"{valued(int(m[1]), m[2] or '')} إكس {count(int(m[3]))}",
        )
        yield r"(?<=أوبك)\s?\+", lambda _: " بلس"
        yield (
            r"(?<![\w.,/:-])([1-9]\d{0,3})\s?:\s?([1-9]\d{0,3})(?![\w%]|[.,:/-]\d)",
            lambda m: f"{count(int(m[1]))} إلى {count(int(m[2]))}" if RATIO.search(before(m)) else None,
        )
        yield r"(?<=دقة )(\d+)(?:\.(\d))?K(?!\w)", lambda m: f"{valued(int(m[1]), m[2] or '')} كي"

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)|(?<![\w*#])\*\d{3,5}(?![\w*]|[.,]\d)",
            lambda m: " ".join(
                {"*": "نجمة", "#": "مربع"}.get(part) or spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(\d[\d \-()]{7,18}\d)(?!\w)", self._foreign_phone
        yield r"(?<![\d.,/:+-])0\d\s?/\s?\d{3}\s?\d{3}(?![\d/])", lambda m: groups(m[0])
        yield (
            r"(?<![\d.,/:+-])(?<![A-Za-z])\(?0\d{1,3}\)?(?:[ -]?\d{2,8}){1,4}(?!\d|[.,/:-]\d)",
            lambda m: (
                groups(m[0])
                if 8 <= len(re.sub(r"\D", "", m[0])) <= 12 and not re.fullmatch(rf"{D}-{MM}-{YEAR}", m[0])
                else None
            ),
        )
        yield (
            r"(?<![\d.,/:+-])(?<![A-Za-z])\d{1,8}(?:[ -]\d{1,8}){0,5}(?![\w%]|[.,:/-]\d)",
            self._code,
        )

    def _dates(self) -> Iterable[Step]:
        sep = r"\s?([-/.\\])\s?"
        yield (
            FREE + rf"{D}{DASH}{D}\s?/\s?{MM}\s?/\s?{YEAR}{END}{ERA}",
            lambda m: f"{nth(int(m[1]), 'm')} إلى {self._date(m[2], m[3], m[4], m[5])}",
        )
        yield (
            rf"(?<!\w)({MONTH}) {D}(?=\s?[,،])(?:(\s?[,،]\s?){YEAR}{END})?",
            lambda m: f"{nth(int(m[2]), 'm')} من {m[1]}" + (f" {self._year_words(m[4], '')}" if m[4] else ""),
        )
        yield (
            FREE + rf"{D} {MM} {YEAR}{END}|{FREE}(0[1-9]|[12]\d|3[01])(0[1-9]|1[0-2])(20[0-3]\d)(?!\d)",
            self._bare_date,
        )
        yield FREE + rf"{YEAR}{sep}(\d\d?)\s?\2\s?(\d\d?){END}(?:T(?=\d))?{ERA}", self._year_first
        yield FREE + rf"(\d\d?){sep}(\d\d?)\s?\2\s?(\d{{4}}|\d\d){END}{ERA}", self._year_last
        yield (
            FREE + rf"{D}\s?[-/]\s?({MONTH})\s?[-/]\s?{YEAR}{END}{ERA}",
            lambda m: f"{nth(int(m[1]), 'm')} من {m[2]} {self._year_words(m[3], m[4])}",
        )
        yield (
            r"(?<=[(\[])ت\s?[.:]?\s?(\d{2,4})\s?(هـ|ه|م)(?!\w)",
            lambda m: f"المتوفى عام {count(int(m[1]))}{self._era(m[2])}",
        )
        yield (
            FREE + rf"{D}(?:{TO}|\s?(و|أو)\s?){D}\s?(?:من\s)?(?={MONTH})",
            lambda m: (
                f"{nth(int(m[1]), 'm')} "
                + ("و" if m[2] == "و" or re.search(r"(?:يومي|بين|يومَي) $", before(m)) else f"{m[2] or 'إلى'} ")
                + f"{nth(int(m[3]), 'm')} من "
            ),
        )
        yield FREE + rf"{D}\s?[/-]?\s?(?:من\s)?(?:شهر\s)?(?={MONTH})", self._day
        yield (
            FREE + rf"{D}\.{MM}(?!\d|\.\d)(?!\s?(?:%|{UNIT}|{BIGS}))",
            lambda m: (
                f"{nth(int(m[1]), 'm')} من {WEST[int(m[2]) - 1]}"
                if SURE_DAY.search(before(m)) and not self._noun(after(m))
                else None
            ),
        )
        yield rf"(?<!\w)({MONTH})\)?\s?/\s?(?={MONTH})", lambda m: f"{m[0].split('/')[0].strip()} "
        yield (
            FREE + rf"{MM}/{YEAR}{END}",
            lambda m: f"{WEST[int(m[1]) - 1]} {self._year_words(m[2], '')}" if not LAW.search(before(m)) else None,
        )
        yield (
            FREE + rf"{YEAR}/{MM}{END}",
            lambda m: f"{WEST[int(m[2]) - 1]} {self._year_words(m[1], None)}" if not LAW.search(before(m)) else None,
        )
        yield (
            FREE + rf"{D}\s?[/-]\s?{MM}{END}(?!\s?(?:%|{UNIT}))",
            self._short_date,
        )
        # "2017/18", "2015-2020", "2009 و2010".
        yield (
            FREE + rf"{YEAR}{DASH}{YEAR}{END}{ERA}",
            lambda m: f"{count(int(m[1]))} {'إلى ' if m[1] < m[2] else 'و'}{count(int(m[2]))}{self._era(m[3])}",
        )
        yield (
            FREE + rf"{YEAR}[/-](\d\d|\d{{4}}){END}",
            lambda m: (
                f"{count(int(m[1]))} {count(int(m[1]) + 1)}" if (int(m[1]) + 1) % 100 == int(m[2]) % 100 else None
            ),
        )
        yield (
            FREE
            + r"(\d{1,4})(?![\d%]|[.,:/]\d)(?:\s?(ق\.\s?م|ق\.هـ|هـ|ه|م)(?!\w|/(?!\s?\d)|\.\w)(?:\.(?=\s?[،,)]))?)?",
            self._year,
        )
        yield (
            r"(?<=\d )(?:هـ|هـ\.|ه)(?!\w)",
            lambda _: "للهجرة",
        )
        yield r"(?<=هـ)\s?/\s?(?=\d{3,4}\s?م)", lambda _: " الموافق "

    def _times(self) -> Iterable[Step]:
        yield FREE + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?[-–]\s?(\d{1,3}))?(?![\d:]|[.,]\d)", self._verse
        yield (
            FREE + r"(\d\d?):([0-5]\d)[.,](\d\d?)(?![\d:])",
            lambda m: joined_words(
                measured(int(m[1]), UNITS["د"]),
                f"و{measured(int(m[2]), UNITS['ث'])}",
                f"و{measured(int(m[3]), Unit('جزء', 'أجزاء', 'm'))} من {'المئة' if len(m[3]) == 2 else 'العشرة'}",
            ),
        )
        yield (
            rf"(?:{FREE}|(?<=:\d\d[-–—])){HOUR}[:h]{MINUTE}(?::{MINUTE})?(?![\d:]|[.,]\d)(?:\s?({PARTS}))?",
            self._clock,
        )
        yield (
            r"(?:(?<=:\d\d)|(?<=\d[صم])|(?<=\d [صم]))\s?[-–—]\s?(?=\d\d?(?::\d\d|\s?(?:ص|م|مساءـ?ا?)(?!\w)))",
            lambda _: " إلى ",
        )
        yield (
            rf"(?<![\w.])س\s?{HOUR}(?::{MINUTE})?\s?({PARTS})",
            lambda m: f"الساعة {self._hour(m, int(m[1]) % 24, int(m[2] or 0), m[3]).removeprefix('الساعة ')}",
        )
        yield (
            FREE + r"([01]\d|2[0-3])([0-5]\d)(?![\w%]|[.,:/-]\d)",
            lambda m: self._hour(m, int(m[1]), int(m[2]), None) if CLOCK_NEXT.search(before(m)) else None,
        )
        yield FREE + rf"{HOUR}[.,]{MINUTE}(?![\d:]|[.,/]\d)(?:\s?({PARTS}))?", self._dotted_clock
        yield FREE + rf"(1[0-2]|0?[1-9]){END}(?:\s?({PARTS}))?(?!\s?(?:%|{BIGS}))", self._whole_hour
        yield (
            FREE + rf"(1[3-9]|2[0-4]){END}",
            lambda m: nth(int(m[1]), "f") if CLOCK_NEXT.search(before(m)) and not self._noun(after(m)) else None,
        )
        yield (
            r"(?<=\d) و ?([0-5]?\d) ?(?:دقيقة|دقائق|د)(?!\w)",
            lambda m: f" و{measured(int(m[1]), UNITS['د'])}" if CLOCK.search(before(m)) and int(m[1]) else None,
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.,/:-])-?{N}(?:\s?[+×x*÷/=<>≥≤-]\s?-?{N}){{1,8}}(?:\s?=(?:\s?[?؟])?)?(?![\w%]|[.,:/]\d)",
            self._sum,
        )
        yield (
            FREE + rf"({N})\s?(?:{UNIT})?\s?[×xX*✕]\s?({N})(?:\s?(?:{UNIT})?\s?[×xX*✕]\s?({N}))?(?!\d)(?:\s?({UNIT}))?",
            self._size,
        )
        yield (
            (
                r"(?<=[^\W\d])(?!\s?\+\s?(?:بها|به|فيها|مع)(?!\w))\s?([+=≈])\s?(?=[\u0621-\u064a\d])"
                r"|(?<=[\d$€£%)])\s?([=≈<>≥≤])\s?(?=[\w$€£-])"
            ),
            lambda m: f" {SUMS[m[1] or m[2]]} ",
        )
        yield r"(?<!\w)([≈~<>≥≤])\s?(?=\d)", lambda m: f"{SUMS.get(m[1], 'حوالي')} "
        # "شاحن ×4", "2× شاشة" and "2x أسرع".
        yield (
            r"(?<!\S)[-–−](?=\d{1,3} ?[%٪] ?(?:خصم|تخفيض|عرض المزيد))|(?:(?<=خصم )|(?<=تخفيض ))[-–−](?=\d{1,3} ?[%٪])",
            lambda _: "",
        )
        yield (
            r"(?<!\w)(?<![\dA-Za-z] )(?<!=)[x×]([1-9]|1\d|2[0-4])(?![\w%]|[.,:/-]\d| ?[A-Za-z])",
            lambda m: f"ضرب {count(int(m[1]))}",
        )
        yield (
            FREE + r"([2-9]|10)\s?[xX×] (?=[أا]\w{3}(?!\w))",
            lambda m: "مرتين " if m[1] == "2" else f"{count(int(m[1]), 'f', bound=True)} مرات ",
        )
        yield (
            FREE + r"(\d{1,2})\s?[xX×](?= [\u0621-\u064a]{3})",
            lambda m: self._number(m) if (noun := self._noun(after(m))) and noun.known else None,
        )

    def _ranges(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])(صـ?|صفحة)\s?[.:]?\s?(\d{1,4})(?:\s?[-–]\s?(\d{1,4}))?(?![\d:/]|[.,]\d)",
            lambda m: f"صفحة {count(int(m[2]), 'f')}" + (f" إلى {count(int(m[3]), 'f')}" if m[3] else ""),
        )
        yield (
            FREE + rf"\(?(\d{{1,3}})\s?[-–:]\s?(\d{{1,3}})\)?(?![\w%]|\s?[-–.,:/]\d|\s?(?:{UNIT}|{BIGS}))",
            self._score,
        )
        yield (
            FREE + rf"({N})\s?(%)?\s?({UNIT})?{TO}[بل]?({N})(?!\d|[.:/-]\d)(?:\s?({BIGS}))?(?:\s?(%|{UNIT}))?",
            self._range,
        )
        yield (
            FREE + rf"{D}\s?:\s?(\d{{1,3}}){END}",
            lambda m: f"{count(int(m[1]))} إلى {count(int(m[2]))}",
        )

    def _money(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.])(?<!\d)(?<!\d\s)({SIGN}|{AHEAD})\.?\s?({N})(?:\s?({BIGS}))?(?!\d)",
            lambda m: self._amount(m, m[2], m[3], MONEY[m[1]]),
        )
        yield (
            rf"(?<![\w.,/:)-])-({N})(?:\s?({UNIT}|%|درجة|درجات))?(?![\d/:-])",
            self._minus,
        )
        yield (
            FREE + rf"({N})\s?({BIGS})(?:\s?({UNIT}))?",
            lambda m: self._amount(m, m[1], m[2], self._unit(m[3])),
        )
        yield rf"(?<![\d%])%\s?({N})(?![\d%])", lambda m: f"{self._value(m, m[1])} بالمئة"
        yield FREE + rf"({N})\s?%", lambda m: f"{self._value(m, m[1])} بالمئة"
        yield (
            FREE + rf"({N})\s?({UNIT})",
            lambda m: self._amount(m, m[1], None, self._unit(m[2])) if self._is_unit(m) else None,
        )
        slashed = either(name for name in UNITS if "/" in name)
        yield rf"(?<![\w/.])(ال)?({slashed})(?![\w/]|\.\w)", self._bare_unit
        each, periods = either(DATA["per"]["each"]), either(PERIODS)
        yield (
            rf"\s?/\s?(?:(?:ال)?({periods})|((?:{each})(?!\w)|{either(UNITS)}))(?!\w)",
            lambda m: (
                None
                if not re.search(rf"(?:{UNIT}|{L}{{3,}}|[)\d])$", before(m))
                else f" في {PERIODS[m[1]]}"
                if m[1]
                else f" لكل {self._one(m[2])}"
            ),
        )

    def _articles(self) -> Iterable[Step]:
        yield (
            rf"(?<![^\W_])([وف]?[بك]?ال|[وف]?لل)({N})(?!\d|[.,:/]\d)(?:\s?(%|{UNIT}|{BIGS}))?",
            self._with_article,
        )
        yield (
            r"(?<![\w.,/:-])([1-6])(?=\s(?:ابتدائي|إعدادي|اعدادي|متوسط|ثانوي)(?!\w| ال))",
            lambda m: nth(int(m[1]), "m") if re.search(r"الصف $", before(m)) else NTH["f"][int(m[1])],
        )
        yield (
            rf"(?<= )\(?(\d{{1,3}})\)?{END}(?!\s?(?:%|{UNIT}|{BIGS})|\+)",
            self._numbered,
        )
        yield (
            r"(?<=(?:ين|ان) )(\d\d?)\s?و\s?(\d\d?)(?![\d%]|[.,:/-]\d)",
            lambda m: (
                f"{nth(int(m[1]), gender)} و{nth(int(m[2]), gender)}"
                if (found := NTH_PAIR.search(before(m))) and (gender := "f" if found[1] else "m")
                else None
            ),
        )

    def _labels(self) -> Iterable[Step]:
        """Short forms that stand ahead of a number, and a plus."""
        yield (
            r"(?<![\w.])([فجطحسد])\s?(\d{1,2})(?![\d:/%]|[.,]\d)(?= |$|[:.،)\-])",
            self._label,
        )
        yield (
            FREE + rf"({N})(?:\s?({BIGS}))?\s?\+(?!\s?\d)|(?<![\w+])\+\s?({N})(?!\d)(?:\s?(%|{UNIT}))?",
            self._plus,
        )

    def _letters(self) -> Iterable[Step]:
        """Letters with numbers."""
        yield (
            r"(?<=كوفيد)\s?-\s?(?=\d)|(?<=[A-Za-z])-(?=\d+(?!\d|-\d))|(?<=[^\W\dA-Za-z_])-(?=\d+[^\W\d_]?(?!\w))",
            lambda _: " ",
        )
        yield (
            r"(?<![\w+-])(AB|[ABO])([+-])(?![\w+-])",
            lambda m: (
                f"{m[1]} {'موجب' if m[2] == '+' else 'سالب'}"
                if re.search(r"(?:دم|فصيلة|زمرة)(?!\w)[^.\n]{0,20}$", before(m))
                else None
            ),
        )
        yield r"(?<=\d)([A-Za-z]{1,3})\+(?!\w)", lambda m: f"{m[1]} بلس"
        yield r"(?<!\w)([IVX]{1,5})(?![\w'.-])", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            (
                r"(?:(?<!\d)(\d{1,3})\s(?:و\s?)?|(?<![\w/])(\d{1,3})?\s?(?=[½⅓⅔¼¾⅛]))?"
                rf"([½⅓⅔¼¾⅛]|{FREE}[1-3]/[2-58])(?![\w/]|[.,]\d)"
            ),
            self._fraction,
        )
        yield (
            FREE + rf"({N})\s?/\s?({N}){END}",
            lambda m: (
                f"{self._value(m, m[1])} لسنة {count(int(m[2]), 'f')}"
                if re.fullmatch(YEAR, m[2]) and LAW.search(before(m))
                else self._value(m, m[1]) + (" من " if self._is_mark(m[1], m[2]) else " على ") + self._best(m[2])
            ),
        )
        yield (
            r"(?<!\w)(?:#|№|No\.|no\.)\s?(?=\d)",
            lambda m: "" if re.search(r"(?<!\w)(?:ال)?رقم(?: \w+)?[ :]*$", before(m)) else "رقم ",
        )
        yield FREE + rf"({N})(?!\d)", self._number
        yield rf"(?<=[A-Za-z])({N})(?!\d)", lambda m: self._value(m, m[1])
        yield r"\d+", lambda m: self._plain_digits(m[0])

    def _words(self) -> Iterable[Step]:
        shorts = DATA["shorts"]
        yield r"(?<=\d )تغ(?!\w)", lambda _: "بتوقيت غرينتش"
        yield (
            r"(?<![\w./])([وفبلك]?)([أا]\s?\.\s?د|د|أ|ا|م)\s?([./])\s?(?=([\u0621-\u064a]{3,}))",
            self._title,
        )
        yield (
            rf"(?<![\w.])([وبل]?)({either(shorts)})(?![\w])",
            lambda m: (f"{m[1]} " if m[1] and not is_letter(shorts[m[2]][0]) else m[1]) + shorts[m[2]],
        )
        yield (
            r"(?<![\w.])ش(?:\s?[./]\s?| )(?=[\u0621-\u064a]{3})",
            lambda m: (
                None
                if re.search(r"شركة(?!\w)[^.\n]{0,50}$", before(m)) or (m[0] == "ش " and not STREET.search(before(m)))
                else "شارع "
            ),
        )
        yield r"(?<![\w.])(?<!\d )ش\.? ?(?=\d{1,3}(?:,? [\u0621-\u064a]{3}| م \d))", lambda _: "شارع "
        yield rf"(?<!\w)([وبل]?(?:{either(DATA['titles'])}))\s?/\s?(?=[\u0621-\u064a]{{3}})", lambda m: f"{m[1]} "
        yield (
            rf"(?<!\w)([وبلف]?)({NUMBER_WORD}) ({either(SHORT_UNITS)})(?![\w/]|\.\w| (?:مرة|مره|من|شخص|واحد|يوم))",
            self._after_word,
        )
        yield (
            r"(?<![\w.])([سج])\s?:\s?",
            lambda m: {"س": "سؤال: ", "ج": "جواب: "}[m[1]] if LINE_START.search(before(m)) or m[1] == "ج" else None,
        )
        yield (
            r"(?<![\w.])(ت|تلفون|هـ)\s?:\s?(?=[\d(+صز])",
            lambda _: "هاتف: ",
        )
        yield (
            rf"(?<![\w/.])(ال)?({BARE})(?![\w/]|\.\w)",
            self._bare_unit,
        )
        yield r"(?<=[\u0621-\u064a)]) ?% ?", lambda _: " بالمئة "

    # ---- numbers ----

    def _one(self, name: str) -> str:
        """The thing after "per"."""
        return joined_words(UNITS[name].one, adjective(UNITS[name])) if name in UNITS else name

    def _is_mark(self, got: str, best: str) -> bool:
        """Whether "9/10" is nine out of ten."""
        whole, part = self._parse(got)
        return best in {"5", "10", "20", "100"} and whole + bool(part) <= int(best)

    def _unit(self, name: str | None) -> Unit | None:
        return (UNITS.get(name) or MONEY[name]) if name else None

    def _parse(self, written: str, unit: str = "") -> tuple[int, str]:
        """The whole part and the decimals of a number as people write it."""
        digits = written.replace(" ", "")
        three = re.fullmatch(r"([1-9]\d{0,2})([.,])\d{3}", digits)
        # "2.500 كجم" is two and a half, "4.250 د.ك" has 250 fils.
        small = three and three[2] == "." and ((unit in WEIGHTS and int(three[1]) < 10) or unit in FILS_THREE)
        if not small:
            if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", digits):
                digits = digits.replace(",", "")
            elif re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
                digits = digits.replace(".", "")
        whole, _, part = digits.replace(",", ".").partition(".")
        return int(whole), part

    def _plain_digits(self, digits: str) -> str:
        if (len(digits) > 1 and digits[0] == "0") or len(digits) > 9:
            return groups(digits)
        return count(int(digits))

    def _value(self, m: re.Match[str], written: str) -> str:
        if re.fullmatch(r"0\d+|\d{10,}", written):
            return groups(written)
        return valued(*self._parse(written), subject(m))

    def _best(self, written: str) -> str:
        """What stands after a slash is never the subject."""
        return groups(written) if re.fullmatch(r"0\d+|\d{10,}", written) else valued(*self._parse(written))

    def _noun(self, text: str) -> Noun | None:
        """The noun after a number, past a second number: "4 أو 5 ساعات"."""
        text = re.sub(rf"^\s?(?:إلى|الى|أو|او|حتى|و|-|–|،)\s?{N}(?=\s)", "", text)
        found = re.match(r"\)?\s?([\u0621-\u0652]{2,})(?!\w)", text)
        if not found or (text[0] == ")" and plain(found[1]) not in NOUNS):
            return None
        word = plain(found[1])
        # "بلوك 3 قطعة 5" are labels, and "قدم" is also "he presented".
        follows = text[found.end() : found.end() + 3]
        if len(word) < 2 or (word == "قدم" and re.match(rf"\s{L}", follows)):
            return None
        if re.match(r"\s\d", follows) and word in NOUNS and not NOUNS[word].is_plural:
            return None
        if word in NOUNS and word != "اما":
            return NOUNS[word]._replace(written=found[1])
        if word in STOP or word.startswith(("ال", "وال", "بال", "لل")) or (word[0] == "و" and len(word) > 4):
            return None
        if word.endswith("ه") and word[:-1] + "ة" in NOUNS:
            return NOUNS[word[:-1] + "ة"]._replace(written=found[1])
        return guess(word)._replace(written=found[1])

    def _number(self, m: re.Match[str]) -> Said:
        """A number with nothing but words around it."""
        if re.fullmatch(r"0\d+", m[1]):
            return (
                count(int(m[1])) if re.search(rf"(?:{either(ENGLISH['months'])})[a-z]* $", before(m)) else groups(m[1])
            )
        ahead, follows, case = before(m), after(m), subject(m)
        whole, part = self._parse(m[1])
        found = self._noun(follows)
        near_noun = found and re.match(rf"\)?\s?{found.written}(?!\w)", follows) and follows[0] != ")"
        if part.strip("0"):
            half = part.rstrip("0") == "5"
            if half and near_noun and found and found.known and found.one != "كيلو":
                word = re.match(r"\s?[\u0621-\u0652]+", follows)
                assert word
                unit = Unit(found.one, self._plural(found), found.gender)
                said = measured(whole, unit, case, half=True) if whole else f"نصف {found.one}"
                return said, m.end() + word.end()
            return valued(whole, part, case)
        # "920001000" is a number of the Saudi companies.
        saudi = re.fullmatch(r"9200\d{5}|800\d{7}", m[1]) or CALL_FAR.search(ahead)
        if not found and len(m[1]) > 6 and m[1].isdigit() and (saudi or not m[1].endswith("000")):
            return groups(m[1])
        if LINE_START.search(ahead) and re.match(r"\s?[-.)]", follows):
            return count(whole, case="n")
        # "إف 14" is a plane.
        if re.search(r"(?:رقم|[A-Za-z]|(?<!\w)(?:ال)?[إأا]ف) \(?$", ahead):
            return count(whole, case=case)
        if found and near_noun and whole in {1, 2}:
            word = re.match(r"\s?[\u0621-\u0652]+", follows)
            assert word
            end = m.end() + word.end()
            filled = found.one in CONTAINERS and holds(m.string, end)
            if whole == 1 and filled:
                return found.one, end
            if whole == 1 and (found.known or found.written.endswith("ة")):
                return f"{found.one if found.known else found.written} {ONES[found.gender][1]}", end
            if whole == 2 and found.one == "كيلو":
                return None if not found else ("اثنين كيلو", end)
            is_pair = re.search("(?:ين|ان)$", found.written) and not found.known
            if whole == 2 and is_pair and {found.written[:-2], f"{found.written[:-3]}ة"} & set(NOUNS):
                return found.written, end
            if whole == 2 and (found.known or found.written.endswith("ة")):
                pair = dual(found.one if found.known else found.written, case)
                return pair[:-1] if filled else pair, end
        if not found:
            return count(whole, case=case)
        # "2 أو 3 أيام"
        if found.known and whole in {1, 2} and re.match(r"\s[أا]و\s", follows):
            return found.one if whole == 1 else dual(found.one, case)
        # "2 بيتزا": a noun that no list has keeps its form.
        if whole == 2 and near_noun and not found.known and not re.search(r"(?:^|[.!؟\n-])\s*$", ahead):
            case = "o"
        return count(whole, found.gender, case, bound=bool(near_noun))

    def _plural(self, noun: Noun) -> str:
        return next((n.written for n in NOUNS.values() if n.one == noun.one and n.is_plural), noun.one)

    def _amount(self, m: re.Match[str], written: str, big: str | None, unit: Unit | None) -> Said:
        """A number with a million or a unit after it."""
        case = subject(m)
        name = next((name for name in (m[m.lastindex or 1],) if name in UNITS or name in MONEY), "")
        whole, part = self._parse(written, name)
        part = part.rstrip("0") if part.strip("0") else ""
        if big:
            return self._big(m, whole, part, BIG[big], unit, case)
        assert unit
        if not part:
            said = measured(whole, unit, case)
            if whole > 2 or unit.adjective or unit.tail or unit.cent or not holds(m.string, m.end()):
                return said
            return unit.one if whole == 1 else said.removesuffix("ن") if " " not in said else said
        if part == "5" and not (unit.cent and len(written.rpartition(".")[2]) > 1):
            half = joined_words("نصف", unit.one, adjective(unit), unit.tail)
            return measured(whole, unit, case, half=True) if whole else half
        digits = int(unit.cent_digits)
        if unit.cent and len(part) <= digits:
            cents = measured(int(part.ljust(digits, "0")), Unit(unit.cent, unit.cents, unit.cent_gender), case)
            return f"{measured(whole, unit, case)} و{cents}" if whole else cents
        shown = object_form(unit.one) if len(part) < 4 and int(part) % 100 > 10 else unit.one
        return joined_words(valued(whole, part, case), shown, adjective(unit), unit.tail)

    def _big(self, m: re.Match[str], whole: int, part: str, size: int, unit: Unit | None, case: str) -> str:
        noun = self._noun(after(m))
        bound = unit is not None or (noun is not None and not m[0].endswith("ا"))
        name = next(one for value, one, _ in SCALES if value == size)
        if not part:
            said = count(whole * size, case=case, bound=bound)
        elif part == "5":
            said = f"{count(whole * size, case=case, bound=False)} ونصف ال{name}" if whole else f"نصف {name}"
        else:
            said = f"{valued(whole, part, case)} {name}"
        return joined_words(said, unit.one, adjective(unit), unit.tail) if unit else said

    def _is_unit(self, m: re.Match[str]) -> bool:
        """Whether a short form after a number is a unit here: "م" is also a year and the afternoon."""
        name, ahead, follows = m[2], before(m), after(m)
        spaced = m[0][len(m[1])] == " "
        if name in {"د", "ق", "س", "ث", "ر", "ج", "ك", "G", "V", "W", "L", "v", "in"}:
            if name == "ق" and re.match(r"\s?\.?\s?[ظمه]", follows):
                return False
            is_title = name in {"د", "ر", "ج"} and re.match(rf"\s?[./]\s?{L}|\s?\d", follows)
            is_other = name in {"س", "ك"} or (name == "ر" and re.match(rf"\s{L}", follows))
            if name == "س" and re.search(r"(?<!\w)(?:كل|لمدة|بعد|قبل|خلال|منذ|مدة) $", ahead):
                return True
            return not (spaced and (is_title or is_other))
        # "قدم" is also "he presented".
        if name == "قدم" and re.match(rf"\s(?!في|من|فوق|تحت|عن|على|و){L}", follows):
            return False
        if name == "م" and re.match(r"\s?/\s?[\u0621-\u064a]{3}|\.\s?[\u0621-\u064a]{3}", follows):
            return False
        # "قطعة 5 شارع 3 منزل 7" of an address in Kuwait.
        if name == "م" and re.search(r"(?<!\w)(?:ش|شارع) ?$", ahead) and re.match(r" \d", follows):
            return False
        # The closing quote of a name: "سو 35″".
        if name == "″" and re.search(r"(?:سو|ميغ|إف|اف|بي)[ -]?$", ahead):
            return False
        return not (name == "م" and re.fullmatch(YEAR, m[1]) and YEAR_BEFORE.search(ahead))

    def _minus(self, m: re.Match[str]) -> Said:
        name = m[2] or ""
        whole, part = self._parse(m[1], name)
        unit = UNITS["°"] if name.startswith("درج") else self._unit(name) if name and name != "%" else None
        if LINE_START.search(before(m)) and not unit and name != "%":
            return None
        if unit and unit.one == "درجة":
            return f"{measured(whole, unit, half=part == '5')} تحت الصفر"
        said = f"{measured(whole, unit)}" if unit and not part else valued(whole, part)
        if unit and part:
            said = f"{said} {unit.one}"
        return f"سالب {said}" + (" بالمئة" if name == "%" else "")

    def _plus(self, m: re.Match[str]) -> Said:
        if m[3]:
            said = self._value(m, m[3])
            if m[4] and m[4] != "%":
                said = measured(self._parse(m[3])[0], self._unit(m[4]) or UNITS["م"])
            return f"زائد {said}" + (" بالمئة" if m[4] == "%" else "")
        whole, part = self._parse(m[1])
        if m[2]:
            return f"أكثر من {self._big(m, whole, part, BIG[m[2]], None, 'o')}"
        if re.search(r"[A-Z]{2} $", before(m)):
            return f"{count(whole)} بلس"
        noun = self._noun(after(m))
        return f"أكثر من {count(whole, noun.gender if noun else 'm', bound=noun is not None)}"

    def _label(self, m: re.Match[str]) -> Said:
        """Reads "ف2" is a term, "ج 3" a part, "ط 5" a floor."""
        noun, number = self._noun(after(m)), int(m[2])
        if PLAIN_AFTER_LABEL.search(before(m)):
            return f"{m[1]} {count(number)}"
        counted = noun and noun.known and (noun.is_plural or number > 10)
        if not number or (m[1] not in "طد" and (counted or re.match(r"\s?من(?:هم|ها)?(?!\w)", after(m)))):
            return None
        return f"{LETTER_NOUNS[m[1]]} {nth(number, 'f' if m[1] in 'حد' else 'm', 'n')}"

    def _fraction(self, m: re.Match[str]) -> Said:
        whole, name = m[1] or m[2], VULGAR.get(m[3], m[3])
        if name not in FRACTIONS:
            return None
        noun = self._noun(after(m))
        said = "ثلثين" if name == "2/3" and not noun else FRACTIONS[name]
        return f"{count(int(whole))} و{said}" if whole else said

    # ---- the article, ordinals ----

    def _with_article(self, m: re.Match[str]) -> Said:
        """Reads "الـ24 ساعة" counts, "الدقيقة الـ88" and "بيانه الـ98" tell which one."""
        prefix, tail = m[1], m[3]
        start = prefix[:-2]
        whole, part = self._parse(m[2])

        def with_prefix(said: str) -> str:
            return f"{start}{'لل' + said[2:] if prefix.endswith('لل') else said}"

        if re.match(r"\s?(?:بالم|في الم)[اأئ]", after(m)):
            return with_prefix("ال" + count(whole))
        if tail == "%" or part:
            return with_prefix("ال" + valued(whole, part)) + (" بالمئة" if tail == "%" else f" {tail}" if tail else "")
        if tail in BIG:
            return with_prefix("ال" + count(whole * BIG[tail], bound=self._noun(after(m)) is not None))
        if tail:
            return with_prefix("ال" + measured(whole, self._unit(tail) or UNITS["م"]))
        noun = self._noun(after(m))
        word = re.search(r"([\u0621-\u0652]{2,}) $", before(m))
        named = word and re.fullmatch(rf"[وف]?(?:[بك]?ال|لل)(?:{either(ORDINALS)})", word[1])
        if re.match(r"\s?من (?:ال)?عمر", after(m)):
            return with_prefix(nth(whole, "f"))
        if noun and noun.known and not named:
            return with_prefix(definite(count(whole, noun.gender, bound=True)))
        if re.match(rf"\s?(?:من\s)?(?:شهر\s)?{MONTH}", after(m)):
            return with_prefix(nth(whole, "m"))
        # "أراضي الـ48" are named by the year.
        is_round = whole in {4, 8, 16, 32, 64} and re.search(r"(?<!\w)[وبل]?دور $", before(m))
        if (
            not word
            or is_round
            or (whole in {48, 67} and re.search(r"(?:أراض|اراض|عرب|فلسطين|داخل|حدود|مناطق)\w* $", before(m)))
        ):
            return with_prefix(definite(count(whole)))
        gender, is_plural = self._ahead_noun(plain(word[1]))
        said = (
            definite(count(whole, gender)) if is_plural else nth(whole, gender, "n" if COMES.search(before(m)) else "o")
        )
        return with_prefix(said)

    def _ahead_noun(self, word: str) -> tuple[str, bool]:
        """The gender of the noun ahead of "الـ5", and whether it is a plural."""
        bare = re.sub(r"^[وف]?(?:[بك]?ال|لل|[بلك](?=\w{3}))", "", word)
        for form in (word, bare, re.sub("ت(?:ه|ها|هم|نا|ي)$", "ة", bare), re.sub("(?:ه|ها|هم|نا)$", "", bare)):
            if form in NOUNS:
                return NOUNS[form].gender, NOUNS[form].is_plural
            if form in ORDINALS:
                return ORDINALS[form], False
        if re.search("ت(?:ه|ها|هم)$", bare):
            return "f", False
        noun = guess(bare)
        return noun.gender, noun.is_plural

    def _numbered(self, m: re.Match[str]) -> Said:
        """Reads "المادة 5", "الدقيقة 88"."""
        found, number = NTH_BEFORE.search(before(m)), int(m[1])
        is_day = (WEEKDAY.search(before(m)) and m[0] == m[1]) or re.search(r"(?<!كل )(?<!\w)[ولب]?يوم $", before(m))
        if is_day and 0 < number < 32 and not self._noun(after(m)):
            return m[0].replace(m[1], nth(number, "m")).strip("()")
        if not found or not 0 < number < 100 or m[1][0] == "0":
            return None
        noun = self._noun(after(m))
        if found[1] in TIME_NOUNS and found[1] != "دقيقة" and noun:
            return None
        # "الحصة 45 دقيقة" counts, "الطابق 12 شقة 45" and "الدقيقة 72 هدف" do not.
        counted = noun and noun.known and ((noun.is_plural and number > 2) or number > 10)
        if (
            counted
            and found[1] not in {"دقيقة", "آية", "اية", "بوابة"}
            and not re.match(r"\s?[\u0621-\u0652]+\s\d", after(m))
        ):
            return None
        said = nth(number, ORDINALS[found[1]])
        return said if m[0][0] == "(" and m[0][-1] == ")" else m[0].replace(m[1], said)

    def _roman(self, m: re.Match[str]) -> Said:
        number, ahead = from_roman(m[1]), before(m)
        if roman(number) != m[1]:
            return None
        if WAR.search(ahead):
            return nth(number, "f")
        return nth(number, "m") if KINGS.search(ahead) or re.search(r"القرن $", ahead) else None

    # ---- dates ----

    def _era(self, era: str | None, *, moon: bool = False) -> str:
        if not era and not moon:
            return ""
        return " للميلاد" if era == "م" else " للهجرة" if era else ""

    def _year_words(self, year: str, era: str | None) -> str:
        number = int(year)
        if len(year) == 2:
            number += 2000 if number < 40 else 1900
        return f"عام {count(number)}{self._era(era)}"

    def _date(self, day: str, month: str, year: str, era: str | None) -> Said:
        if int(month) > 12 >= int(day):
            day, month = month, day
        if not is_date(day, month):
            return None
        months = MOON if len(year) == 4 and 1200 <= int(year) < 1500 else WEST
        return f"{nth(int(day), 'm')} من {months[int(month) - 1]} {self._year_words(year, era)}"

    def _year_first(self, m: re.Match[str]) -> Said:
        return self._date(m[4], m[3], m[1], m[5])

    def _year_last(self, m: re.Match[str]) -> Said:
        if len(m[4]) == 4 and not re.fullmatch(YEAR, m[4]):
            return None
        if len(m[4]) == 2 and not (ON_DAY.search(before(m)) or m[2] == "/"):
            return None
        return self._date(m[1], m[3], m[4], m[5])

    def _day(self, m: re.Match[str]) -> Said:
        # "صفر" is also zero: "3 صفر" is a score.
        if re.match(r"صفر(?!\w)(?!\s?1[34]\d\d)", after(m)) and not SURE_DAY.search(before(m)):
            return None
        said = f"{nth(int(m[1]), 'm')} من "
        moon = re.match(r"ذو ?(القعدة|الحجة)", m.string[m.end() : m.end() + 12])
        return (f"{said}ذي {moon[1]}", m.end() + moon.end()) if moon else said

    def _bare_date(self, m: re.Match[str]) -> Said:
        """Reads "18 12 2009" and "18122009"."""
        ahead = before(m)
        if m[1]:
            return self._date(m[1], m[2], m[3], "") if ON_DAY.search(ahead) else None
        is_code = CODE.search(ahead) or NUMBERED.search(ahead) or CALL.search(ahead)
        noun = self._noun(after(m))
        return (
            None
            if (is_code or (noun and noun.known)) and not SURE_DAY.search(ahead)
            else self._date(m[4], m[5], m[6], "")
        )

    def _short_date(self, m: re.Match[str]) -> Said:
        ahead = before(m)
        if m[0] in FRACTIONS and not SURE_DAY.search(ahead):
            return None
        if "-" in m[0] and not re.search(r"(?:يوم|تاريخ|الموافق)[ :(]*$", ahead):
            return None
        if not ON_DAY.search(ahead):
            return None
        return f"{nth(int(m[1]), 'm')} من {WEST[int(m[2]) - 1]}"

    def _year(self, m: re.Match[str]) -> Said:
        """A year by the word, the month ahead of it or the letter after it."""
        ahead, era, number = before(m), m[2], int(m[1])
        named = YEAR_BEFORE.search(ahead)
        if era and re.match("ق", era):
            tail = " قبل الميلاد" if "م" in era else " قبل الهجرة"
            if NTH_BEFORE.search(ahead) and number < 100:
                return nth(number, "m") + tail
            return count(number, "f" if named and named[1] else "m") + tail
        is_year = re.fullmatch(YEAR, m[1]) is not None
        if named and (is_year or era):
            return count(number, "f" if named[1] else "m") + self._era(era)
        if AFTER_MONTH.search(ahead) and is_year:
            return f"عام {count(number)}{self._era(era)}"
        if is_year and era in {"هـ", "ه"}:
            return count(number) + self._era(era)
        both = re.search(r"\d ?ه ?(?:/|-|الموافق) ?$", ahead) is not None
        if era == "م" and (both or (is_year and number > 1500 and (number % 100 or m[0][-2] != " "))):
            return count(number) + self._era(era)
        if named and named[1] and number > 19 and not self._noun(after(m)):
            return count(number, "f")
        # "2022 انخفاضا": what looks like a year binds no noun that is not known.
        noun = self._noun(after(m).lstrip(")"))
        if is_year and not era and number > 1800 and not (noun and noun.known) and not CODE.search(ahead):
            return count(number)
        if era in {"هـ", "ه"} and len(m[1]) > 1:
            return count(number) + self._era(era)
        return None

    # ---- the clock ----

    def _hour(self, m: re.Match[str], hour: int, minutes: int, part: str | None, *, exact: bool = False) -> str:
        """Reads "الخامسة والنصف", with "الساعة" where the text has none."""
        ahead = before(m)
        if minutes == 45 and hour <= 12 and not exact:
            hour, tail = hour % 12 + 1, " إلا الربع"
        elif minutes in {15, 30}:
            tail = " والربع" if minutes == 15 else " والنصف"
        else:
            tail = f" و{measured(minutes, UNITS['د']).removesuffix(' واحدة')}" if minutes else ""
        night = " ليلا" if hour == 0 and not part else ""
        said = ("الواحدة" if hour == 1 else nth(hour or 12, "f")) + tail + night
        if part:
            said += " ظهرا" if hour == 12 and PART[part] == "مساء" else f" {PART[part]}"
        is_second = SECOND_HOUR.search(ahead) and re.search(r"\d", ahead) and not re.search(r"\d{4} ?[-–—] ?$", ahead)
        if CLOCK.search(ahead) or is_second:
            return said
        return f"الساعة {said}"

    def _verse(self, m: re.Match[str]) -> Said:
        if not BOOK.search(before(m)):
            return None
        last = f" إلى {nth(int(m[3]), 'f')}" if m[3] else ""
        return f"الإصحاح {nth(int(m[1]), 'm')} الآية {nth(int(m[2]), 'f')}{last}"

    def _clock(self, m: re.Match[str]) -> Said:
        if int(m[1]) == 24 and m[2] != "00":
            return None
        ahead = before(m)
        if m[3] and re.search(r"(?:مدة|مدته|مدتها|المدة|زمن|بزمن|وقت قدره|خلال|قدره|قدرها)(?: \w+)?[ :]*$", ahead):
            parts = zip(m.groups()[:3], "سدث", strict=True)
            return " و".join(measured(int(value), UNITS[name]) for value, name in parts if int(value))
        if (hours := re.match(r"\s?(?:ساعة|ساعه|ساعات)(?!\w)", after(m))) and not m[3] and int(m[1]):
            minutes = f" و{measured(int(m[2]), UNITS['د'])}" if int(m[2]) else ""
            return measured(int(m[1]), UNITS["س"], subject(m)) + minutes, m.end() + hours.end()
        if FILM.search(ahead) and not (m[3] or m[4]):
            parts = zip(m.groups()[:2], "دث", strict=True)
            case = subject(m)
            return " و".join(measured(int(value), UNITS[name], case) for value, name in parts if int(value)) or None
        said = self._hour(m, int(m[1]) % 24, int(m[2]), m[4], exact=int(m[3] or 0) > 0)
        if m[3] and int(m[3]):
            seconds = f" و{measured(int(m[3]), UNITS['ث'])}"
            tail = f" {PART[m[4]]}" if m[4] else ""
            said = said.removesuffix(tail) + seconds + tail if tail else said + seconds
        return said

    def _dotted_clock(self, m: re.Match[str]) -> Said:
        if m[3] and (m[3] != "م" or HOURS_WORD.search(before(m))):
            return self._hour(m, int(m[1]) % 24, int(m[2]), m[3])
        if CLOCK_NEXT.search(before(m)) or re.match(rf"\s?{PART_WORD}", after(m)):
            return self._hour(m, int(m[1]) % 24, int(m[2]), None)
        return None

    def _whole_hour(self, m: re.Match[str]) -> Said:
        ahead, follows, part = before(m), after(m), m[2]
        after_morning = re.search(r"\dص ?(?:-|إلى|الى|حتى) ?$", ahead)
        if part in {"م", "ظ"} and not (after_morning or HOURS_WORD.search(ahead) or CLOCK.search(ahead)):
            return None
        # "تمرين 4 ص 20" has a page.
        if part == "ص" and re.match(r"\s?\d", follows):
            return None
        if part:
            return self._hour(m, int(m[1]), 0, part)
        noun = self._noun(follows)
        if CLOCK_NEXT.search(ahead) and not (noun and noun.known and noun.one not in {"يوم", "ليلة"}):
            return self._hour(m, int(m[1]), 0, None)
        if re.match(rf"\s{PART_WORD}", follows) and not re.search(r"(?:رقم|يوم) $", ahead):
            return self._hour(m, int(m[1]), 0, None)
        # "من الساعة 9 إلى 5".
        if not noun and OR_HOUR.search(ahead):
            return self._hour(m, int(m[1]), 0, None)
        return None

    # ---- phones and codes ----

    def _foreign_phone(self, m: re.Match[str]) -> Said:
        digits = re.sub(r"\D", "", m[1])
        if len(digits) < 9:
            return None
        code = next((code for code in COUNTRIES if digits.startswith(code)), digits[:2])
        rest = m[1][len(code) :] if m[1].startswith(code) else digits[len(code) :]
        return f"{'زائد' if m[0][0] == '+' else 'صفر صفر'} {spell(code)}، {groups(rest)}"

    def _code(self, m: re.Match[str]) -> Said:
        digits, ahead = re.sub(r"\D", "", m[0]), before(m)
        if re.match(rf"\s?(?:{UNIT}|{BIGS}|{MONTH})", after(m)) or re.fullmatch(rf"{YEAR}[- ]\d+(?:-\d+)?", m[0]):
            return None
        noun = self._noun(after(m))
        if (
            noun
            and noun.known
            and not (len(digits) > 6 and re.search(r"(?:هاتف|جوال|موبايل|تلفون|تليفون)\w*[ :]*$", ahead))
        ):
            return None
        if CODE.search(ahead) and len(digits) > 2:
            return groups(m[0])
        if (NUMBERED.search(ahead) or re.search(r"رقم[ :(]*\d+-\d+ ?[و،]? ?$", ahead)) and len(digits) > 4:
            return groups(m[0])
        if len(digits) < 5 and COUNTED.search(ahead):
            return None
        if CALL.search(ahead) and 2 < len(digits) < 12 and re.search(r"(?:على|رقم|الرقم|عملاء|ب)[ :]*$|\w $", ahead):
            return groups(m[0])
        return None

    # ---- sums, sizes, ranges ----

    def _sum(self, m: re.Match[str]) -> Said:
        signs = re.findall(r"(?<=\d)\s?([+×x*÷/=<>≥≤-])", m[0])
        is_sum = (
            "=" in signs
            or set(signs) == {"+"}
            or (set(signs) <= set("×x*÷+-") and PRODUCT.search(before(m)) and not re.match(rf"\s?{UNIT}", after(m)))
        )
        if not is_sum:
            return None
        out = []
        for part in re.finditer(rf"(?<=\d)\s?([+×x*÷/=<>≥≤-])|(-)?({N})", m[0]):
            if part[1]:
                out.append(SUMS[part[1]])
            else:
                out.append(("سالب " if part[2] else "") + valued(*self._parse(part[3])))
        return " ".join(out)

    def _size(self, m: re.Match[str]) -> Said:
        numbers = [m[1], m[2], *([m[3]] if m[3] else [])]
        unit = self._unit(m[4])
        *first, last = numbers
        whole, part = self._parse(last)
        if unit and not part and whole > 2:
            end = measured(whole, unit)
        else:
            end = joined_words(valued(whole, part), unit.one if unit else "")
        return " في ".join([*(valued(*self._parse(number)) for number in first), end])

    def _score(self, m: re.Match[str]) -> Said:
        """Reads "2-1" after a word about a match, and a pair in brackets after another one."""
        if self._noun(after(m)) and not re.match(r"\s?(?:في|على|ل|أمام|ضد|ب)", after(m)):
            return None
        # The points of a basketball match need no word.
        points = 160 > int(m[1]) > int(m[2]) > 60 and re.match(r"\s*(?:[.،)]|$)", after(m))
        points = points or m[2] == "0"
        named = SCORE.search(before(m)) or re.match(r"[^\n.]{0,15}(?:مباراة|الشوط)", after(m))
        if not (named or points):
            return None
        if re.search(r"(?:من|بين|مجموعة) \(?$", before(m)):
            return None
        said = f"{count(int(m[1]))} مقابل {count(int(m[2]))}"
        return f"{'(' if '(' in m[0] else ''}{said}{')' if ')' in m[0] else ''}"

    def _range(self, m: re.Match[str]) -> Said:
        first, percent, first_unit, last, big, name = m.groups()
        until = re.search(r"حتى|لغاية", m[0])
        is_pair = re.search(r"بين $", before(m)) and not re.search(r"[إا]لى|حتى|لغاية", m[0])
        to = " و" if is_pair else f" {until[0]} " if until else " إلى "
        if re.match(r"0\d", first) or re.match(r"0\d", last):
            return None
        case = subject(m)
        one, part = self._parse(first, name or "")
        two, part_two = self._parse(last, name or "")
        noun = self._noun(after(m))
        # "3 - شرح", and "1- 2 كوب" is the first of a list.
        if LINE_START.search(before(m)) and (
            re.match(r"\d+[-–]\s", m[0]) or (re.search(r"\d\s[-–—]\s", m[0]) and not (name or big or noun))
        ):
            return None
        if re.search(r"(?<!كل )(?<!\w)[وفل]?(?:ال)?(?:يوم|أيام) $", before(m)) and not (noun or name or big or part):
            return f"{nth(one, 'm')}{to}{nth(two, 'm')}" if 0 < one < two < 32 else None
        unit = self._unit(name) if name and name != "%" else None
        gender = unit.gender if unit else noun.gender if noun else "m"
        if first_unit:
            head = self._with_unit(one, part, self._unit(first_unit) or UNITS["م"])
        elif part:
            head = valued(one, part, case)
        elif noun and noun.known and one < 3 and not (big or unit):
            head = noun.one if one == 1 else dual(noun.one, case)
        else:
            head = count(one, "m" if big else gender, case)
        head += " بالمئة" if percent else ""
        if big:
            end = self._big(m, two, part_two, BIG[big], unit, "o")
        elif unit:
            end = self._with_unit(two, part_two, unit)
        elif name == "%":
            end = f"{valued(two, part_two)} بالمئة"
        elif part_two:
            end = valued(two, part_two)
        elif noun and noun.known and two == 2 and (word := re.match(rf"\s?{noun.written}(?!\w)", after(m))):
            return f"{head}{to}{dual(noun.one, 'o')}", m.end() + word.end()
        else:
            end = count(two, gender, bound=noun is not None)
        return f"{head}{to}{end}"

    def _with_unit(self, whole: int, part: str, unit: Unit) -> str:
        if not part.strip("0"):
            return measured(whole, unit)
        return joined_words(valued(whole, part), unit.one, adjective(unit), unit.tail)

    # ---- words ----

    def _title(self, m: re.Match[str]) -> Said:
        """Reads "د. أحمد", "م/ سامي". "أ. الخيار" is the first of a list."""
        ahead, name = before(m), m[4]
        if name.startswith("ال") or re.search(r"\d\s?$", ahead):
            return None
        # "أ. محمد" at the start of a line is a person, "أ. شروط" is the first of a list.
        is_listed = m[2] in {"أ", "ا"} and LINE_START.search(ahead) and m[3] == "." and not m[1]
        if is_listed and name not in WOMEN | MEN:
            return None
        woman = name in WOMEN or (name.endswith("ة") and name not in MEN)
        ending, article = "ة" if woman else "", "لل" if m[1] == "ل" else f"{m[1]}ال"
        if len(m[2]) > 1:
            return f"{article}أستاذ{ending} الدكتور{ending} "
        return f"{article}{ {'د': 'دكتور', 'م': 'مهندس'}.get(m[2], 'أستاذ') }{ending} "

    def _after_word(self, m: re.Match[str]) -> Said:
        """Reads "مئة كلم", "عشرين كغ" and "خمسة كم"."""
        unit, word = UNITS[m[3]], m[2]
        if re.search("(?:ين|ون)$", word) and word != "مليون":
            return f"{m[1]}{word} {object_form(unit.one)}"
        return f"{m[1]}{word} {unit.many if word in {*ONES['m'], *ONES['f']} else unit.one}"

    def _bare_unit(self, m: re.Match[str]) -> Said:
        unit = self._unit(m[2])
        assert unit
        if m[1]:
            return joined_words("ال" + unit.one, "ال" + adjective(unit) if unit.adjective else "", unit.tail)
        return joined_words(unit.one, adjective(unit), unit.tail)
