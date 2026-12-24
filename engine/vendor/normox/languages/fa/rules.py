"""Persian as in Iran: nothing bends, so the words around a number tell how it is said. This file reads everything."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, BEFORE, HONOURS, LETTERS = DATA["units"], DATA["before_number"], DATA["honours"], DATA["letters"]
FRACTIONS, SUMS, COMPARED = DATA["fractions"], DATA["sums"], DATA["compared"]
SOLAR, WEST, MOON = (DATA["months"][name] for name in ("solar", "west", "moon"))
# Arabic letters, long dashes and Persian marks as the patterns below write them, sign for sign.
SHADOW = str.maketrans("يىكةۀ–—−‑٬٫٪", "ییکهه----,.%")
JOINER = "\u200c"


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def short_form(short: str) -> str:
    """Match "ق.ظ" with or without spaces and the last full stop. "ه" is often written "هـ"."""
    letters = [letter + ("[ـ\u200d]*" if letter == "ه" else "") for letter in short.split(".")]
    return r" ?\. ?".join(letters) + r"(?!\w)\.?"


# No number and no part of one stands before this place.
FREE = r"(?<!\d)(?<!\d[.,/:])"
S = r"[ \u200c]?"
NUM = (
    r"(?:\d{1,3}(?:[,،']\d{3})+(?!\d)(?:\.\d+)?|\d{1,3}(?: \d{3}){2,}(?!\d)|\d{1,3}(?:/\d{3}){2,}(?!\d)"
    r"|\d{1,3}(?:\.\d{3}){2,}(?!\d)|\d+(?:[./]\d+)?)"
)
MONTH = f"(?:{either([*SOLAR, *WEST, *MOON, *DATA['months']['other']])})"
MONTH_END = rf"(?:ه|ماه|{JOINER}ماه|م|ی)?(?![\w{JOINER}])"
# A Persian word may follow "4GB" without a space, and no letter at all a unit in Persian letters.
UNIT = (
    "(?:"
    + "|".join(
        re.escape(unit) + (r"(?![A-Za-z\d])" if unit[-1].isascii() else r"(?!\w)" if unit[-1].isalnum() else "")
        for unit in sorted(UNITS, key=len, reverse=True)
    )
    + ")"
)
MONEY = r"(?:تومان|تومن|تومنی|تومانی|ریال|دلار|یورو|درهم|لیر|ت(?!\w)|T(?!\w)|میلیون|میلیارد|هزار)"
WORD_UNIT = (
    r"(?:درصد|میلیون|میلیارد|هزار|تریلیون|برابر|تومان|تومن|ریال|دلار|یورو|کیلو|گرم|متر|سانت|میلی|لیتر|اینچ|ساعت|سال|ماه|روز"
    r"|هفته|دقیقه|ثانیه|درجه|ریشتر|تن|هکتار|مگا|گیگا|ترا|وات|واحد|نمره|ولت|بشکه|پوند|مثقال|سی\u200c?سی|نفر|سیر)"
)
COUNTED = rf"(?:{WORD_UNIT}|بار|تا|عدد|قاشق|لیوان|ساله|بازی|مرتبه|فروند|کشور|شب|جلسه|مورد|قطره|برگ|وعده)"
DECIMAL = rf"(?:\d+,\d{{1,2}}(?= ?(?:%|{WORD_UNIT}))|{NUM})"
CUP = r"(?:لیوان|پیمانه|فنجان|قاشق|استکان|ق |چای|غذا|سیب|پیاز|بسته|حبه|عدد|کیلو|لیتر|نان|دسته)"
VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8"}
PARTS = {1: "دهم", 2: "صدم", 3: "هزارم"}
ROMAN = {"I": 1, "V": 5, "X": 10}
ERAS = {"ش": "شمسی", "ق": "قمری", "م": "میلادی"}
PER = {"h": "ساعت", "s": "ثانیه"}
SCORE = (
    r"(?<!\w)(?:نتیجه|برد|باخت|شکست|مساوی|بازی|پیروز|گل|تساوی|دربی|دیدار|نیمه|ست|صعود|پرسپولیس|استقلال|سپاهان|تراکتور|بارسا|رئال"
    r"|پنالتی|حساب|مسابقه|فینال|تنیس|والیبال|فوتبال|هندبال|بسکتبال|غلبه|مغلوب)"
)
CODE_BEFORE = re.compile(
    r"(?<!\w)(?:کد|رمز|پارت ?نامبر|شماره\u200c? ?(?:فنی|قطعه|قرارداد|بیمه\u200c? ?نامه|کارت|حساب|"
    r"شبا|پیگیری|ملی|سریال|تماس|همراه|موبایل|تلفن|مرسوله|سفارش|شناسنامه|پرونده|دانشجویی)"
    r"|پسورد|پین|شبا|سریال|رهگیری|پیگیری|شناسه|تیکت|بارکد|آی ?دی|رقم (?:آخر|اول)|otp|OTP|pass|code"
    r"|PIN|ID|CVV2?|حساب)(?!\w)(?:(?:[ \u200c]+(?!تومان|ریال|مبلغ|قیمت|تعداد|هزینه)[^\W\d]+){0,3}[ :.\-«\"(#]*"
    r"|(?:[ \u200c]+(?!تومان|ریال|مبلغ|قیمت|تعداد|هزینه)[^\W\d]+){4,6} ?: ?)$"
)
PHONE_BEFORE = re.compile(
    r"(?:تلفن|تماس|موبایل|همراه|واتساپ|تلگرام|شماره|زنگ|ثابت|فکس|نمابر|پیامک|ایتا|tel|Tel)[^\d\n]{0,20}$"
)
CLOCK_BEFORE = re.compile(
    r"ساعت(?:\u200cهای|های| های)?[ :]*(?:کاری|حدود|حدودا|کار|حرکت|شروع|پایان|پرواز|پخش|بازی|جلسه"
    r"|برگزاری|امروز|فردا|امشب)?[ :]*(?:از )?"
    r"(?:[\d:./]+ ?(?:-|تا|الی|و|یا) ?)?$"
)
BIBLE_BEFORE = re.compile(
    r"(?<!\w)(?:متی|مرقس|لوقا|یوحنا|پیدایش|لاویان|اعداد|تثنیه|یوشع|داوران|تواریخ|مزمور|مزامیر|امثال|اشعیا|ارمیا|حزقیال"
    r"|رومیان|قرنتیان|غلاطیان|افسسیان|فیلیپیان|کولسیان|تیموتائوس|عبرانیان|یعقوب|پطرس|مکاشفه) $"
)
SURE_DATE_BEFORE = re.compile(r"(?:(?<!\w)(?:تاریخ|مورخ|مورخه)|شنبه|جمعه)[ :،]*(?:از )?$")
# Who won: "ایران ژاپن را 24:19 برد". The hour of a game is no result.
WON_BEFORE = re.compile(
    r"(?<!\w)(?:نتیجه|برد|باخت|شکست|مساوی|پیروز\w*|غلبه|مغلوب|تساوی)(?!\w)(?![^\n]*ساعت)[^\d.،\n]{0,30}$"
)
WON_AFTER = r" (?:[آ-ی]+ ){0,2}(?:را )?(?:برد|باخت|شکست (?:داد|خورد)|مغلوب|پیروز شد)(?!\w)"
DATE_BEFORE = re.compile(r"(?:تاریخ|مورخ|مورخه|روز|شنبه|جمعه|مهلت|تولد|موعد|سررسید|تا|از|الی|لغایت|اعتبار)[ :]*$")
CARDINAL_BEFORE = re.compile(
    r"(?:فاز|بخش|نوع|گروه|فصل|جلد|سطح|تایپ|کلاس|قسمت|مرحله|پارت|دیابت|تیپ|آیلتس|مدل|آیفون)[ :]*$"
)
NUMBERED_BEFORE = re.compile(r"(?:پلاک|شماره|نامه|واحد|قطعه|پرونده|پ)[ :.]*$")
FIGURE_BEFORE = re.compile(r"(?:جدول|شکل|نمودار|تصویر|رابطه|معادله|فرمول)[ :(]*$")
SEASON_BEFORE = re.compile(r"(?:تحصیلی|فصل|لیگ)[^\d]{0,12}$")
YEARS_BEFORE = re.compile(r"(?:سال|سال\u200c?های|تحصیلی|دهه|فصل|لیگ)[ \u200c:]*$")
OF_MANY = re.compile(
    r"(?:اهل ?\u200c?(?:ال)?بیت|ائمه|ائمهٔ|امامان|معصومین|معصومان|پیامبران|انبیاء?|اولیاء?|عصمت و طهارت|اطهار) ?$"
)
# A count and no telephone or code: "88112233 رأی".
AMOUNT_BEFORE = re.compile(r"(?:مبلغ|قیمت|تعداد|جمعیت|هزینه|حدود|بیش از|کمتر از|معادل|تقریبا|مجموع|بودجه)[ :]*$")
AMOUNT_AFTER = r"(?:رأی|رای|دستگاه|کاربر|سهم|خانوار|بازدید|دانلود|دانش|ایرانی|مسافر|زن|مرد|کودک|خودرو|جلد|نسخه)"
CALLED = r" ?(?:را )?(?:تماس|زنگ|پیامک|بگیر|شماره\u200c?گیری|پاسخگو)"
SHORT_PHONE_BEFORE = re.compile(r"(?:سامانه|سامانه پیامکی?|سرشماره|تلفن گویا|تماس با|زنگ بزن(?:ید)? به|پیامک به)[ :]*$")
ADDRESS_OF_PAGE = (
    r"(?<!\w)@\w+|(?<![\w.])(?:[a-zA-Z][\w-]*\.)+(?:ir|com|org|net|me|io|gov|edu|app|dev|shop)(?:/[^\s؛،»)]*)?(?!\w)"
)
NO_HOUR = rf"(?:{MONTH}{MONTH_END}|%|[/.]\d|نفر|نظر|درصد|هزار|میلیون|روز|سال|مورد|عدد|بازدید|دقیقه)"
DAY_PART = r"(?:صبح|عصر|شب|ظهر|بعد ?از ?ظهر|بامداد|غروب|ق\.ظ|ب\.ظ)(?!\w)"
MINUS = rf"(?<![\w.,/:)-])-({NUM})(?![\d-])({S}{UNIT})?|(?<![\d.,/:-])({NUM})-(?= ?(?:تا -?\d+-? ?)?(?:درجه|°))"
ADDRESS = r"(?:آدرس|نشانی|تهران|خیابان|خ\.|بلوار|میدان|نبش|کوچه|پلاک|تقاطع|چهارراه)"


def near(found: re.Match[str], what: str | re.Pattern[str]) -> bool:
    """Whether the text just before a place holds the pattern."""
    return re.search(what, ahead(found.string, found.start())) is not None


def after(found: re.Match[str], what: str) -> re.Match[str] | None:
    return re.compile(what).match(found.string, found.end())


def starts_line(found: re.Match[str]) -> bool:
    return re.search(r"(?:^|\n)[ \t]*$", ahead(found.string, found.start())) is not None


def unit_said(unit: str | None) -> str:
    return UNITS[unit.strip(f" {JOINER}")] if unit else ""


def words(*said: str) -> str:
    return " ".join(word for word in said if word)


EYES = re.compile("عینک|عدسی|لنز|چشم")


class Rules(Steps):
    signs: ClassVar[dict[int, str]] = {
        **{ord(sign): str(n % 10) for n, sign in enumerate("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")},
        # Marks of the direction of the text.
        **dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"), ""),
    }

    def steps(self) -> Iterable[Step]:
        days = r"([12]?\d|3[01])"
        hours, years = r"([01]?\d|2[0-4])", r"(1[34]\d\d|20\d\d)"
        pair = r"\d+(?:\.\d+)?"
        return [
            (
                r"(?<![^\s(:،,])([+−–-])\s?(\d{1,2}[./]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[./]\d\d?)([+−–-])(?!\s?\d)",
                self.lens,
            ),
            (
                ADDRESS_OF_PAGE,
                lambda m: m[0],
            ),
            (r"(?<!\w)#([^\W\d]\w*)", self.hashtag),
            (r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])", lambda m: self.each(" نقطه ", m[0].split("."))),
            (r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){2}(?!\.?\d)", self.version),
            (r"(?<![\d.,/])(\d+)\.(\d+)(?!\.?\d)", self.short_version),
            (r"(?<![\w/])[fF]/(\d+(?:\.\d+)?)(?!\d)", lambda m: f"اف {self.value(m[1])}"),
            (r"(?i)(?<=iso )(\d{3,5}):(\d{4})(?!\d)|(?<=ایزو )(\d{3,5}):(\d{4})(?!\d)", self.standard),
            *self.dates(days, years),
            *self.times(hours),
            *self.telephones(),
            *self.short_forms(),
            (FREE + r"\d+(?:/\d+){2,}(?:/[آ-ی](?!\w))?(?!/?\d)", self.slashes),
            (
                FREE + rf"(?:(\d+)(?: و |[ +])(?={either(FRACTIONS)}))?(\d+)/(\d+)(?:/([آ-ی])(?!\w))?(?![\d/]|\.\d)",
                self.slash,
            ),
            (
                FREE + r"(\d+(?:\.\d+)?)/(5|10|20|100)(?![\d/.]| ?(?:%|درصد|م(?:یلی|تر)))",
                lambda m: f"{self.value(m[1])} از {self.count(int(m[2]))}",
            ),
            (r"(\d+)? ?([½⅓⅔¼¾⅛])", self.vulgar),
            (FREE + rf"{pair}(?: ?[+×x*÷/-] ?{pair}){{1,8}} ?= ?(?:{pair})?", self.equation),
            (
                FREE + rf"(\d+(?:[.,]\d+)?)(?: ?(?:cm|mm|m))? ?[x×X*✕] ?({pair})(?: ?[x×X*✕] ?({pair}))?"
                rf"(?!\d)({S}{UNIT})?",
                self.size,
            ),
            (r"(?<![\w.,/:-])\d{1,3}(?:-\d{1,3}){2,}(?!\d)|(?<![\w.,/:-])\d{1,2}(?:-\d{1,2})+(?=-(?!\d))", self.listed),
            (r"(?<=[A-Za-z])(\d+)-(\d+)(?![\d-])", self.model),
            (FREE + rf"({DECIMAL})({S}{UNIT})? ?(?:-|~|_|\.\.+) ?({DECIMAL})(?![\d/]|-\d)({S}{UNIT})?", self.span),
            (r"(?<=\d) ?\^ ?(?=\d)", lambda _: " به توان "),
            (r"(?<!\S)[-–−](?=\d{1,3} ?[%٪] ?(?:تخفیف))|(?:(?<=تخفیف ))[-–−](?=\d{1,3} ?[%٪])", lambda _: ""),
            (
                r"(?<!\w)(?<![\dA-Za-z] )(?<!=)[x×]([1-9]|1\d|2[0-4])(?![\w.,/:]| ?[A-Za-z])",
                lambda m: f"ضربدر {self.count(int(m[1]))}",
            ),
            (r"(?: |(?<=[^\W\d]))[×✕] ?(?=[^\W\d])", lambda _: " در "),
            (r"(?<=\d) ?\+ ?(?=\d)|(?<=[\w%)]) \+ (?=\w)", lambda _: " به علاوه "),
            *self.sided(),
            *self.lettered(),
            (r"(?<=\d)[ \u200c]?و ?(نیم|ربع)(?!\w)", lambda m: f" و {m[1]}"),
            (
                r"(?<= )([1-9]|[12]\d)(?![\d.,/:-]| ?(?:تا|هزار|ا?م)(?!\w))",
                lambda m: self.ordinal(int(m[1])) if near(m, r"(?<!\w)(?:قرن|سده|پایه|جهانی|رتبه) $") else None,
            ),
            (FREE + r"(\d{4,6}) هزار(?! ?میلیارد)(?!\w)", self.thousands),
            (FREE + rf"({DECIMAL})(\u200c?(?:ی|ای)(?!\w))?", self.number),
            (r"\d+", lambda m: self.whole(m[0])),
        ]

    def dates(self, days: str, years: str) -> list[Step]:
        return [
            (
                FREE + r"(\d{4}|\d{2})(?: ?(/) ?|([.-]))(\d{1,2})(?: ?\2 ?|\3)(\d{1,2})(?!\d|/\d|[.-]\d)",
                self.year_first,
            ),
            (FREE + r"(\d{4})( )?-( )?(\d{1,2}) - (\d{1,2})(?! ?-? ?\d)", self.year_first),
            (FREE + r"(\d{1,2})( )?-( )?(\d{1,2}) - (\d{4})(?! ?-? ?\d)", self.year_last),
            (FREE + r"(\d{1,2})(?: ?(/) ?|([.-]))(\d{1,2})(?: ?\2 ?|\3)(\d{4}|\d{2})(?!\d|/\d|[.-]\d)", self.year_last),
            (r"(?<=/\d) ?- ?(?=\d{2,4}/\d{1,2}/\d)|(?<=/\d\d) ?- ?(?=\d{2,4}/\d{1,2}/\d)", lambda _: " تا "),
            (
                FREE + rf"(\d\d?)/(\d\d?) ?(?:-|تا|الی) ?(\d\d?)/(\d\d?)(?![\d/.]|{S}(?:{UNIT}|{WORD_UNIT}(?! ?\d)))",
                self.day_span,
            ),
            (FREE + r"(\d\d?)\.(\d\d?)(?!\d|[./]\d)", self.dotted_day),
            (FREE + rf"{years}/(0?[1-9]|1[0-2])(?![\d/.])", lambda m: self.year_month(m, m[1], m[2])),
            (FREE + rf"(0?[1-9]|1[0-2])/{years}(?![\d/.])", lambda m: self.year_month(m, m[2], m[1])),
            (
                FREE + rf"{days}{S}(?:(?:-|تا|الی){S}{days}{S})?(ا?م )?(?={MONTH}{MONTH_END})",
                self.day_month,
            ),
        ]

    def times(self, hours: str) -> list[Step]:
        return [
            (
                FREE + r"(\d{1,3}) ?: ?(\d{1,3})(?:-(\d{1,3}))?(?![\d:])",
                lambda m: (
                    f"باب {self.count(int(m[1]))} آیه {self.count(int(m[2]))}"
                    + (f" تا {self.count(int(m[3]))}" if m[3] else "")
                    if near(m, BIBLE_BEFORE)
                    else None
                ),
            ),
            (
                FREE + r"([1-9]\d{0,2}) ?: ?([1-9]\d{0,3})(?![\d:])",
                lambda m: self.each(" به ", m.groups()) if near(m, r"(?:مقیاس|نسبت|اسکیل)[^\d\n]{0,15}$") else None,
            ),
            (FREE + r"(\d{1,2}):([0-5]\d):([0-5]\d)(?![\d:])", self.long_time),
            (
                FREE + rf"{hours}:([0-5]\d)(?: ?(-|~|تا|الی) ?{hours}(?::([0-5]\d)|(?!{S}{NO_HOUR})))?(?![\d:])"
                r"(?: ?([AaPp])\.?[Mm]\b)?",
                self.time,
            ),
            (
                FREE + r"([01]?\d|2[0-3])([./])([0-5]\d)(?: ?(?:-|~) ?([01]?\d|2[0-3])[./]([0-5]\d))?(?![\d/]|\.\d)",
                self.loose_time,
            ),
            (
                FREE + r"(\d+) ?: ?(\d+)(?![\d:])",
                lambda m: self.each(" بر " if near(m, SCORE + r"[^\n]{0,40}$") else " به ", m.groups()),
            ),
        ]

    def telephones(self) -> list[Step]:
        return [
            (r"(?<![\w-])(\d+(?:-\d+){1,4})(-?[xX])?(?![\w-])", self.book_number),
            (r"[*٭](\d+(?:[*٭]\d+)*)#|(?<!\w)#(\d+(?:[*٭]\d+)*)[*٭](?!\w)", self.service_code),
            (
                r"(?<![\w+])(?:\+|00)(98|1|7|\d{2,3}(?=[ (-])|\d{2})[ -]?(\(?\d[\d ()-]{6,14}\d)(?!\d)",
                self.foreign_phone,
            ),
            # Text from right to left turns "88557016-20" and "021-88776655" around.
            (r"(?<![\w.,/:-])(\d{1,2}|0\d{2,3}) ?- ?(\d{7,8})(?![\d.,/-])", self.turned_phone),
            (r"(?<![\w.,/:-])(\d{7,8}) ?- ?(\d{1,2}|0\d{2,3})(?![\d.,/-])", self.turned_phone),
            (
                r"(?<![\w.,/:-])(0\d{10}|[2-9]\d{7})( ?(?:-|و|یا|،|,|/) ?)(0\d{10}|[2-9]\d{7})(?![\d.,/])",
                self.two_phones,
            ),
            (r"(?<![\d.,/:])\(?0\d{2,3}\)?(?:[ -]?\d{2,8}){1,4}(?:-(\d)(?![\d-]))?(?![\d.,/]\d|\d)", self.phone),
            (
                r"(?<![\w.,/:-])\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?!\d)|(?<!\w)IR ?\d{2}(?: ?\d{2,4}){5,7}(?!\d)",
                lambda m: ("IR " if m[0].startswith("IR") else "") + self.grouped(m[0]),
            ),
            (
                r"(?<![\w.,/:-])\d{2}(?:[ -]\d{2}){3}(?![\d.,/]|-)",
                lambda m: "، ".join(map(self.whole, re.findall(r"\d+", m[0]))) if near(m, PHONE_BEFORE) else None,
            ),
            (r"(?<![\w.,/:-])\d{3,4}[ -]\d{2,4}(?:[ -]\d{2,4})?(?![\d.,/]|-)", self.city_phone),
            (r"(?<![\w.-])(?=[A-Za-z\d]*[A-Za-z])[A-Za-z]{0,4}\d+[A-Za-z\d]+(?![\w-])", self.part_number),
            (FREE + r"\d{4,}(?![\d/:]|[.,،]\d)", self.code),
            (r"(?<!\w)(\d{2}) ?([آ-ی]|الف) ?(\d{3})(?: ?-? ?(ایران) ?-? ?(\d{2}))?(?!\w)", self.car_plate),
        ]

    def short_forms(self) -> list[Step]:
        honours = either(HONOURS)
        shorts = [
            (rf"(?<![\w.]){short_form(short)}", self.short(short, said)) for short, said in DATA["shorts"].items()
        ]
        return [
            (rf"\(({honours})\)", self.honour),
            (r"(?<=\d)[ ]?\(([شقم])\)", lambda m: ERAS[m[1]]),
            (r"(?<![\w.])ق ?\. ?([ماکتث])(?!\w)\.?(?! ?\.? ?[اد](?!\w))", self.law),
            *shorts,
            (r"(?<=\d )ه[ـ\u200d]*\.(?!\w)|(?<=\d )هـ(?!\w)", lambda _: "هجری"),
            (r"(?<![\w.])(?:ر ?\. ?ک|رک(?= ?[.:]))(?!\w)[.:]?(?: به(?!\w))?", lambda _: "رجوع کنید به"),
            (r"(?<![\w.])(?:ن ?\. ?ک|نک(?= ?[.:]))(?!\w)[.:]?(?: به(?!\w))?", lambda _: "نگاه کنید به"),
            (r"(?<![\w.])و/یا(?!\w)", lambda _: "و یا"),
            (r"(?<!\w)ت ?[:.] ?(?=\(?0\d)", lambda _: "تلفن: "),
            (
                rf"(?<![\w.])س ?(?=\d{{1,2}}(?::\d\d|(?: ?(?:تا|الی|-) ?\d{{1,2}})? {DAY_PART}))",
                lambda m: "" if after(m, r"\d{1,2}:00") else "ساعت ",
            ),
            (r"(?<![\w.])(صص|ص ص|[صجشپکطخفم]|No\.|no\.|№)(?:\. ?| |: ?)?(?=\d)", self.before_number),
            (r"(?<![\w.])([خکم])(?:\. ?| )(?=[آ-ی]{2})", self.street),
        ]

    def sided(self) -> list[Step]:
        """A number with something at its side."""
        return [
            (MINUS, self.minus),
            (r"(?<![\w+])\+ ?(\d{1,3}(?:[./]\d+)?)(?![\d.,])|" + FREE + r"(18)\+(?!\w)", self.positive),
            (FREE + rf"({NUM})\+(?! ?\d)", lambda m: f"بیش از {self.value(m[1])}"),
            (
                rf"(US\$|[$€£%]) ?({NUM})(?: ?(میلیون|میلیارد|هزار|[kKM](?!\w)))?",
                lambda m: words(self.value(m[2]), UNITS.get(m[3], m[3]) or "", UNITS[m[1]]),
            ),
            (FREE + r"(\d+)\u200c?(?:و|ا|اُ)می(?![\w\u200c])", lambda m: self.ordinal(int(m[1])) + "ی"),
            (FREE + rf"(\d+){S}(?:و|ا|اُ)?م ?ین(?!\w)", lambda m: self.ordinal(int(m[1]), "ین")),
            (FREE + r"(\d{2,4}) ?(ش|ق|م)(?!\w|\.\w)\.?", self.year_letter),
            (FREE + rf"(\d+){S}(?:(?:اُ|ا)م(?!\w)|م(?!\w|\.\w))(?!²)", self.short_ordinal),
            (FREE + rf"({NUM}){S}م(?!\w|\.\w)", self.million_or_metre),
            (FREE + r"([248])K(?!\w)(?! ?" + MONEY + ")", lambda m: f"{self.count(int(m[1]))} کی"),
            (FREE + rf"({DECIMAL}){S}({UNIT})( ?/ ?(?:kg|m2|m|km|h|s)(?!\w)|/[آ-ی]+)?", self.with_unit),
            (r"(?<![\w'’.,/:-])(\d{1,3})['’′](?![\w'’])", self.minutes),
            (r"(?:(?<=تومان)|(?<=تومن)|(?<=ریال)|(?<=دلار)|(?<=یورو)) ?/ ?(?=[آ-ی])", lambda _: " هر "),
            (
                r"(?<=[آ-ی])/(?=(?:ساعت|ثانیه|دقیقه|روز|هفته|متر مکعب)(?!\w))",
                lambda m: " در " if near(m, r"(?:بار|مرتبه|عدد|قرص|ساعت|وعده|نفر)$") else " بر ",
            ),
            (rf"(?<![\w/])({either(DATA['alone'])})(?![\w/])", lambda m: UNITS[m[1]]),
        ]

    def lettered(self) -> list[Step]:
        """Letters with numbers, and signs that stand for a word."""
        return [
            (rf"(?<![\w-])({either(DATA['names'])})(?![\w-])", lambda m: DATA["names"][m[1]]),
            (r"(?<![\w-])([A-Z])-?(\d{1,4})(?!\w)", self.letter_number),
            (r"(?<![\w.])(\d{1,4}(?:\.\d)?)([A-Zp])(?!\w)", self.number_letter),
            (r"(?<![\w+])(\+{1,3})([A-Z]{1,2})(?![\w+])|(?<![\w+])([A-Z]{1,2})(\+{1,3})(?![\w+])", self.grade),
            (
                r"(?<![\w+-])(AB|[ABO])-(?![\w-])",
                lambda m: " ".join(map(self.letter, m[1])) + " منفی" if near(m, r"خون[^\n]{0,30}$") else None,
            ),
            (r"(?<=[A-Za-z])\+(?![\w+])", lambda _: " پلاس"),
            (r"(?<=[^\W\d_])[-_](?=\d+(?!\d|[/.-]\d))", lambda _: " "),
            (r"(?<!\w)# ?(?=\d)", lambda _: "شماره "),
            (r"(?<=[\w)]) = (?=[\w(-])|(?<=[\w)])=(?=[\d(])", lambda _: " مساوی "),
            (r"(?<!\w)([≈~±<>≥≤]) ?(?=\d)|(?<=\d)([<>≥≤])(?=\d)", lambda m: COMPARED[m[1] or m[2]]),
            (r"(?<=[mµ]g)/(?=\d+ ?(?:m[lL]|cc|[lL])(?!\w))", lambda _: " در "),
            (r"(?<![\w-])([IVX]{2,}|[VX])(?![\w'-])", self.roman),
        ]

    def fixed(self, text: str) -> list[Found]:
        return super().fixed(text.translate(SHADOW))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """A space takes the place of the joiner between a number and a word, but an ending keeps it."""
        wide: list[Found] = []
        for place in places:
            start, end = place.start, place.end
            if text[start - 1 : start] == JOINER and not (wide and wide[-1].end == start):
                start -= 1
            if text[end : end + 1] == JOINER and not re.compile(
                rf"{JOINER}(?:ام|ای|ی|ها|های|هایی|اند|ایم|اید|تایی|گانه)(?!\w)"
            ).match(text, end):
                end += 1
            wide.append(place._replace(start=start, end=end))
        return super().joined(text, wide)

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        if text[at] in {JOINER, "ـ"}:
            return True
        return text[at - 1].isdigit() and re.compile(r"(?:ه|ها|های)(?!\w)").match(text, at) is not None

    # Numbers

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Unicode says "یک هزار" for 1000, and counts beyond a thousand milliards in parts that nobody says."""
        if number >= 10**15:
            return self.digits(str(number))
        if number >= 10**12:
            head, rest = divmod(number, 10**9)
            return f"{self.count(head)} میلیارد" + (f" و {self.count(rest)}" if rest else "")
        said = super().count(number, table)
        return said.removeprefix("یک ") if 1000 <= number < 2000 else said

    def each(self, between: str, numbers: Iterable[str]) -> str:
        return between.join(self.count(int(number)) for number in numbers)

    def ordinal(self, number: int, tail: str = "") -> str:
        if number == 1:
            return "اولین" if tail else "اول"
        said = self.count(number)
        if said.endswith("سه"):
            said = f"{said[:-2]}سوم"
        else:
            said += f"{JOINER}ام" if said.endswith("سی") else "م"
        return said + tail

    def value(self, text: str) -> str:
        """A written number, whole or with a part: "1,250", "2.5", "18/75"."""
        text = re.sub("[،']", ",", text.replace(" ", ""))
        if re.fullmatch(r"\d{1,3}(?:[,./]\d{3})+", text) and not re.match(r"0+[./]", text):
            return self.count(int(re.sub(r"\D", "", text)))
        parts = re.fullmatch(r"([\d,]+)[./](\d+)", text) or re.fullmatch(r"(\d+),(\d{1,2})", text)
        return self.point(parts[1].replace(",", ""), parts[2]) if parts else self.whole(re.sub(r"\D", "", text))

    def whole(self, digits: str) -> str:
        coded = len(digits) > 12 or (len(digits) > 1 and digits[0] == "0")
        return self.groups(digits) if coded else self.count(int(digits))

    def point(self, whole: str, part: str) -> str:
        part = part.rstrip("0")
        if not part:
            return self.whole(whole)
        if len(part) > 3:
            return f"{self.count(int(whole))} ممیز {self.digits(part)}"
        tail = "نیم" if part == "5" else f"{self.count(int(part))} {PARTS[len(part)]}"
        return f"{self.count(int(whole))} و {tail}" if int(whole) else tail

    def digits(self, text: str) -> str:
        return self.each(" ", text)

    def groups(self, digits: str) -> str:
        """A run of digits in groups for the ear."""
        size = len(digits)
        if size == 11 and digits[0] == "0":
            cut = [4, 3, 4] if digits[1] == "9" else [3, 4, 4]
        elif size == 10:
            cut = [3, 3, 4] if digits[0] == "9" else [4, 3, 3]
        elif size <= 5:
            cut = [size]
        else:
            cut = {6: [3, 3], 7: [3, 4], 9: [3, 3, 3]}.get(size) or [4] * (size // 4) + [size % 4] * (size % 4 > 0)
        out, at = [], 0
        for length in cut:
            out.append(self.digits(digits[at : at + length]))
            at += length
        return "، ".join(out)

    def grouped(self, text: str) -> str:
        return "، ".join(map(self.groups, re.findall(r"\d+", text)))

    # Names and versions

    def hashtag(self, m: re.Match[str]) -> Said:
        said = re.sub(r"\d+", lambda number: f" {self.count(int(number[0]))} ", m[1][:200].replace("_", " "))
        return f"هشتگ {said.strip()}"

    def version(self, m: re.Match[str]) -> Said:
        parts = m[0].split(".")
        dated = 1 <= int(parts[1]) <= 12 and (int(parts[0]) > 12 or int(parts[2]) >= 60)
        if len(parts[2]) < 3 and not dated:
            return self.each(" ممیز ", parts)
        return None

    def short_version(self, m: re.Match[str]) -> Said:
        named = near(m, r"(?:نسخه|ورژن|اندروید|ویندوز|آپدیت|[vV])[ :]*$|[A-Za-z]{2,} $|[A-Za-z]{2,} [A-Z] $")
        # "2.1 تعریف" is the number of a chapter.
        chapter = starts_line(m) and len(m[1]) == 1 and after(m, rf"\.? (?!{COUNTED})[^\W\d]")
        if (named or chapter) and len(m[2]) < 3 and not after(m, rf"{S}(?:{UNIT}|{WORD_UNIT})"):
            return f"{self.count(int(m[1]))} ممیز {self.whole(m[2])}"
        return None

    def standard(self, m: re.Match[str]) -> Said:
        return self.each("، ", [number for number in m.groups() if number])

    # Dates

    def date(self, year: str, month: int, day: int) -> Said:
        if month > 12 >= day:
            month, day = day, month
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        number, names = int(year), SOLAR
        if number >= 1500:
            names = WEST
        elif number >= 1430:
            names = MOON
        elif len(year) == 2 and number < 10:
            number += 1400
        return f"{self.ordinal(day)} {names[month - 1]} {self.count(number)}"

    def year_first(self, m: re.Match[str]) -> Said:
        if len(m[1]) == 2 and not m[2] and int(m[1]) < 60:
            return None
        return self.date(m[1], int(m[4]), int(m[5]))

    def year_last(self, m: re.Match[str]) -> Said:
        if len(m[5]) == 2 and m[3] == "-":
            return None
        return self.date(m[5], int(m[4]), int(m[1]))

    def year_month(self, m: re.Match[str], year: str, month: str) -> Said:
        if near(m, NUMBERED_BEFORE):
            return None
        return f"{(WEST if int(year) > 1900 else SOLAR)[int(month) - 1]} {self.count(int(year))}"

    def day_month(self, m: re.Match[str]) -> Said:
        # "می" is May, and also the start of a verb.
        if m[3]:
            return self.ordinal(int(m[1])) + (f" تا {self.ordinal(int(m[2]))}" if m[2] else "") + " "
        first = "اول" if m[1] == "1" and not after(m, "می(?!\\w)") else self.count(int(m[1]))
        return f"{first} تا {self.count(int(m[2]))} " if m[2] else f"{first} "

    def day_span(self, m: re.Match[str]) -> Said:
        """Read "1/7 تا 15/7" as days, by the number that can be no month."""
        first, second, third, fourth = map(int, m.groups())
        if not near(m, SURE_DATE_BEFORE):
            return None
        if max(second, fourth) <= 12 < max(first, third):
            first, second, third, fourth = second, first, fourth, third
        if not (1 <= first <= 12 >= third >= 1 and 1 <= second <= 31 >= fourth >= 1 and max(second, fourth) > 12):
            return None
        return f"{self.ordinal(second)} {SOLAR[first - 1]} تا {self.ordinal(fourth)} {SOLAR[third - 1]}"

    def dotted_day(self, m: re.Match[str]) -> Said:
        first, second = int(m[1]), int(m[2])
        if not near(m, SURE_DATE_BEFORE) or after(m, rf"{S}(?:{UNIT}|{WORD_UNIT}(?! ?\d))"):
            return None
        day, month = max(first, second), min(first, second)
        return f"{self.ordinal(day)} {SOLAR[month - 1]}" if 1 <= month <= 12 < day <= 31 else None

    # Times

    def clock(self, hour: int, minute: int) -> str:
        if minute == 0:
            return self.count(hour)
        return f"{self.count(hour)} و " + ("نیم" if minute == 30 and hour <= 12 else f"{self.count(minute)} دقیقه")

    def long_time(self, m: re.Match[str]) -> Said:
        hour, minute, second = (self.count(int(number)) for number in m.groups())
        rest = f"{minute} دقیقه و {second} ثانیه"
        if near(m, CLOCK_BEFORE):
            return f"{hour} و {rest}"
        return f"{hour} ساعت و {rest}" if int(m[1]) else rest

    def time(self, m: re.Match[str]) -> Said:
        if not m[3] and near(m, r"(?:مدت|مدت زمان|طول)[ :]*$"):
            return f"{self.count(int(m[1]))} دقیقه و {self.count(int(m[2]))} ثانیه"
        won = near(m, WON_BEFORE) or (int(m[2]) % 5 and not near(m, CLOCK_BEFORE) and after(m, WON_AFTER))
        if won and not (m[3] or m[6]) and m[2] != "00":
            return self.each(" بر ", (m[1], m[2]))
        said = self.clock(int(m[1]), int(m[2]))
        if m[4]:
            said += f" تا {self.clock(int(m[4]), int(m[5] or 0))}"
        elif int(m[2]) == 0 and not near(m, r"(?:ساعت|تا|الی|از|و|کاری)[ :]*$"):
            said = f"ساعت {said}"
        if m[6]:
            said += " صبح" if m[6] in "aA" else " بعد از ظهر"
        return said

    def loose_time(self, m: re.Match[str]) -> Said:
        if after(m, rf"{S}(?:ساعت|{UNIT}|{MONEY}|درصد)"):
            return None
        part = after(m, f" ?{DAY_PART}") and (m[2] == "." or not near(m, r"(?:تاریخ|مورخ|روز|شنبه|جمعه)[ :]*$"))
        if not part and not near(m, CLOCK_BEFORE):
            return None
        said = self.clock(int(m[1]), int(m[3]))
        return f"{said} تا {self.clock(int(m[4]), int(m[5]))}" if m[4] else said

    # Telephones and codes

    def service_code(self, m: re.Match[str]) -> Said:
        parts = [self.groups(part) if len(part) > 3 else self.whole(part) for part in re.split("[*٭]", m[1] or m[2])]
        return f"ستاره {' ستاره '.join(parts)} مربع"

    def foreign_phone(self, m: re.Match[str]) -> Said:
        return f"{'مثبت' if m[0][0] == '+' else 'صفر صفر'} {self.digits(m[1])}، {self.grouped(m[2])}"

    def turned_phone(self, m: re.Match[str]) -> Said:
        long, short = sorted(m.groups(), key=len, reverse=True)
        if short[0] == "0" and len(short) > 2:
            return f"{self.digits(short)}، {self.groups(long)}"
        if len(long) != 8:
            return None
        if int(long[-len(short) :]) < int(short):
            return f"{self.groups(long)} تا {self.whole(short)}"
        # No range goes down: this is the code of a town without its zero.
        return f"{self.whole(short)}، {self.groups(long)}"

    def two_phones(self, m: re.Match[str]) -> Said:
        between = {"و": " و ", "یا": " یا "}.get(m[2].strip(), "، ")
        return f"{self.groups(m[1])}{between}{self.groups(m[3])}"

    def phone(self, m: re.Match[str]) -> Said:
        number, last = (m[0][:-2], f" تا {self.count(int(m[1]))}") if m[1] else (m[0], "")
        return self.grouped(number) + last if 8 <= len(re.sub(r"\D", "", number)) <= 12 else None

    def city_phone(self, m: re.Match[str]) -> Said:
        if near(m, PHONE_BEFORE) and 7 <= len(re.sub(r"\D", "", m[0])) <= 8:
            return self.grouped(m[0])
        if near(m, CODE_BEFORE) and len(re.findall(r"\d+", m[0])) == 3:
            return self.grouped(m[0])
        return None

    def code(self, m: re.Match[str]) -> Said:
        size = len(m[0])
        if after(m, rf"{S}(?:{MONEY}|{UNIT})"):
            return None
        if near(m, CODE_BEFORE) or (size >= 7 and near(m, PHONE_BEFORE)) or size >= 10 or m[0][0] == "0":
            return self.groups(m[0])
        if size <= 6 and (near(m, SHORT_PHONE_BEFORE) or (near(m, r"شماره ?:? ?$") and after(m, CALLED))):
            return self.groups(m[0])
        # Eight digits without a mark between them are a telephone of a town, but not "20000000" or a count of people.
        counted = near(m, AMOUNT_BEFORE) or after(m, rf"{S}(?:{COUNTED}|{AMOUNT_AFTER})")
        phone = re.fullmatch(r"[2-9]\d{7}(?<!000)", m[0]) and (not counted or after(m, " ?داخلی"))
        return self.groups(m[0]) if phone else None

    def part_number(self, m: re.Match[str]) -> Said:
        """Read "55100c5050" sign by sign."""
        if re.fullmatch(r"\d+[xX]\d+", m[0]):
            return None
        size = len(re.sub(r"\D", "", m[0]))
        long = re.fullmatch(r"\d{4,}[A-Za-z]\d{3,}", m[0]) or (size > 3 and near(m, CODE_BEFORE))
        if not long or (re.fullmatch(r"\d+[A-Za-z]+", m[0]) and after(m, " ") and not near(m, CODE_BEFORE)):
            return None
        parts = re.findall(r"\d+|[A-Za-z]+", m[0])
        return "، ".join(self.groups(part) if part.isdigit() else " ".join(map(self.letter, part)) for part in parts)

    def book_number(self, m: re.Match[str]) -> Said:
        """Read the number of a book or a journal."""
        if not near(m, r"(?:ISBN|ISSN|شابک|شاپا)[ :]*$"):
            return None
        return "، ".join(self.digits(part) for part in m[1].split("-")) + (" ایکس" if m[2] else "")

    def car_plate(self, m: re.Match[str]) -> Said:
        if not m[4] and not near(m, r"(?:پلاک|خودرو|ماشین)[^\n]{0,25}$"):
            return None
        said = f"{self.count(int(m[1]))} {m[2]} {self.count(int(m[3]))}"
        return f"{said} ایران {self.count(int(m[5]))}" if m[4] else said

    # Between two numbers

    def slashes(self, m: re.Match[str]) -> Said:
        if re.fullmatch(r"\d{1,3}(?:/\d{3})+", m[0]) and not near(m, NUMBERED_BEFORE):
            return None
        return " ممیز ".join(self.whole(part) if part.isdigit() else part for part in m[0].split("/"))

    def slash(self, m: re.Match[str]) -> Said:
        first, second, both = int(m[2]), int(m[3]), f"{m[2]}/{m[3]}"
        if m[1]:
            if both not in FRACTIONS:
                return None
            return f"{self.count(int(m[1]))} و {'نیم' if both == '1/2' else FRACTIONS[both]}"
        if near(m, r"فشار[^\d]{0,25}$"):
            return self.each(" روی ", (m[2], m[3]))
        if both in {"24/7", "7/24"}:
            return "بیست و چهار ساعته، هفت روز هفته"
        if near(m, SURE_DATE_BEFORE) and after(m, r" ?،? ?ساعت ?\d") and 1 <= min(first, second) <= 12:
            day, month = (first, second) if first > 12 else (second, first)
            return f"{self.ordinal(day)} {SOLAR[month - 1]}" if 1 <= day <= 31 else None
        if first == second >= 50:
            return self.each(" ", (m[2], m[3]))
        if near(m, NUMBERED_BEFORE):
            return self.each(" ممیز ", (m[2], m[3])) + (f" ممیز {m[4]}" if m[4] else "")
        if m[4]:
            return None
        if first == 1 and (second >= 1000 or after(m, " ?نهایی") or (second >= 30 and after(m, " ?ثانیه"))):
            return f"یک {self.ordinal(second)}"
        if m[3] == "0" and first:
            # "0/5" that the text from right to left turned around.
            return self.value(f"0/{m[2]}")
        if len(m[2]) == 4 and 1300 < first < 2100 and second == (first + 1) % 100 and len(m[3]) == 2:
            return f"{self.count(first)}، {self.count(first + 1)}"
        if after(m, r" از \d"):
            return self.value(both)
        if first <= second and second in {5, 10, 20, 100} and near(m, r"(?:امتیاز|نمره|رتبه|ریتینگ)[^\d]{0,15}$"):
            return self.each(" از ", (m[2], m[3]))
        if both in FRACTIONS and after(m, S + CUP):
            return FRACTIONS[both]
        if after(m, S + UNIT):
            return None
        marked = r"(?:معدل|نمره|تراز)[^\d]{0,12}$" if both in FRACTIONS else r"(?:معدل|نمره|تراز|حدود)[^\d]{0,12}$"
        if after(m, rf"{S}{WORD_UNIT}| ?(?:تا|الی|-) ?[\d/.]+{S}(?:{UNIT}|{WORD_UNIT})") or near(m, marked):
            return self.value(both)
        if near(m, r"(?<!\w)کلاس ?:? ?$") and first <= 12 and second <= 10:
            return self.each(" ", (m[2], m[3]))
        if near(m, r"انقضاء?[^\d\n]{0,10}$") and len(both) == 5:
            # The year and the month on a bank card.
            return f"{self.whole(m[2])}، {self.whole(m[3])}"
        said = None
        if 1 <= first <= 12 and 1 <= second <= 31:
            said = f"{self.ordinal(second)} {SOLAR[first - 1]}"
        elif 12 < first <= 31 and 1 <= second <= 12:
            said = f"{self.ordinal(first)} {SOLAR[second - 1]}"
        if said and (m[2][0] == "0" or m[3][0] == "0" or near(m, DATE_BEFORE) or near(m, r"انقضا[^\d\n]{0,12}$")):
            return said
        if both in FRACTIONS:
            return "یک دوم" if both == "1/2" and not after(m, " [آ-ی]") else FRACTIONS[both]
        return self.each(" از ", (m[2], m[3])) if first <= second and second in {10, 20, 100} else self.value(both)

    def vulgar(self, m: re.Match[str]) -> Said:
        said = FRACTIONS[VULGAR[m[2]]]
        return f"{self.count(int(m[1]))} و {'نیم' if m[2] == '½' else said}" if m[1] else said

    def equation(self, m: re.Match[str]) -> Said:
        return " ".join(SUMS.get(part) or self.value(part) for part in re.findall(r"\d+(?:\.\d+)?|[^\d\s]", m[0]))

    def size(self, m: re.Match[str]) -> Said:
        sides = [self.value(side) for side in m.groups()[:3] if side]
        if after(m, " ?=") or near(m, "[=+] ?$"):
            return " ضربدر ".join(sides)
        return words(" در ".join(sides), unit_said(m[4]))

    def listed(self, m: re.Match[str]) -> Said:
        return self.each("، ", m[0].split("-"))

    def model(self, m: re.Match[str]) -> Said:
        """Read "i7-8750H", which is no range."""
        return None if after(m, UNIT) else f"{self.whole(m[1])} {self.whole(m[2])}"

    def span(self, m: re.Match[str]) -> Said:
        left, right = m[1], m[3]
        unit, last = unit_said(m[2]), unit_said(m[4])
        low, high = (float(plain.replace("/", ".")) if (plain := self.plain(side)) else 0 for side in (left, right))
        if unit or last:
            return words(self.value(left), unit if unit != last else "", "تا", self.value(right), last)
        years = [1200 < int(side) < 2100 if side.isdigit() and len(side) == 4 else False for side in (left, right)]
        if all(years) and (era := after(m, r" ?([شقم])(?!\w|\.\w)\.?")):
            return f"{self.each(' تا ', sorted((left, right)))} {ERAS[era[1]]}", era.end()
        if years[1] and left == str(int(right) + 1)[2:]:
            return self.each(" تا ", (right, left))
        if near(m, SEASON_BEFORE) and years[0] and low < high + 1900:
            full = right if len(right) == 4 else left[:2] + right.zfill(2)
            if int(full) > low:
                return f"{self.value(left)}، {self.count(int(full))}"
        named = low * 4 <= high >= 100 or near(m, r"(?<!\w)(?:مدل|سری) [^\d.\n]{0,25}$")
        if named and near(m, "(?<![A-Za-z])[A-Z]{2,5} $") and not after(m, rf"{S}{COUNTED}"):
            # "GWS 22-180" is a model.
            return f"{self.value(left)}، {self.value(right)}"
        if near(m, r"(?<!\w)کلاس $") and 12 >= low >= high:
            return f"{self.value(left)} {self.value(right)}"
        if near(m, FIGURE_BEFORE) or (low >= high and near(m, r"(?:بند|بخش|تمرین|مثال|قضیه)[ :(]*$")):
            return f"{self.value(left)} {self.value(right)}"
        counted = after(m, rf"{S}{COUNTED}")
        whole = left.isdigit() and right.isdigit()
        if starts_line(m) and whole and max(low, high) <= 20 and not counted and after(m, r"[-.)]? [^\W\d]"):
            return self.each("، ", (left, right))
        if low > high and whole:
            turned = all(years) or near(m, YEARS_BEFORE) or near(m, CLOCK_BEFORE)
            if turned or counted or near(m, r"(?:صص?|صفحات|صفحه|سنین|سن|سایز|بین|حدود)[ .:]*$"):
                # The text from right to left turned the range around.
                return self.each(" تا ", (right, left))
        # The other sets of a match: "6-4، 3-6 و 7-5".
        sets = near(m, r"(?<![\d-])([5-9]-[0-6]|[0-6]-[5-9])(?: ?[،,] ?| و )$")
        scored = sets or near(m, SCORE + r"[^\n]{0,40}$") or after(m, rf"[^\d.!؟\n]{{0,25}}{SCORE}(?!\w)")
        if max(low, high) <= 40 and (low >= high or (scored and not counted)):
            return f"{self.value(left)} بر {self.value(right)}"
        return f"{self.value(left)} {'تا' if low < high else 'خط تیره'} {self.value(right)}"

    @staticmethod
    def plain(number: str) -> str:
        """The number without the marks between its thousands, or nothing for one with several slashes or points."""
        plain = re.sub("[,، ']", "", number)
        return plain if re.fullmatch(r"\d{1,30}(?:[./]\d+)?", plain) else ""

    # A number with something at its side

    def minus(self, m: re.Match[str]) -> Said:
        if m[3]:
            return f"منفی {self.value(m[3])}"
        warm = m[2] and re.search("[°ºC℃%]", m[2])
        if (
            warm
            or after(m, rf"{S}(?:درجه|درصد)")
            or near(m, r"[(=<>]$|(?:دما|دمای|برودت|عدد|بین|از|تا|به|شاخص|برابر|رشد) $|(?<![\d.,/])\d{1,3} و $")
        ):
            return words("منفی", self.value(m[1]), unit_said(m[2]))
        return None

    def positive(self, m: re.Match[str]) -> Said:
        return f"مثبت {self.value(m[1] or m[2])}"

    def short_ordinal(self, m: re.Match[str]) -> Said:
        number, ending = int(m[1]), m[0][len(m[1]) :]
        if "ا" in ending:
            if ending[0] == " " and near(m, r"(?:من|هنوز|الان) [^\d.!؟\n]{0,25}$") and after(m, r"\s*(?:$|[.،!؟\n])"):
                # "من هنوز قسمت 9 ام" ends with the verb "am".
                return f"{self.count(number)}{JOINER}ام"
            return self.ordinal(number)
        if ending[0] != " " and (number <= 31 or number == 40 or near(m, r"(?:قرن|سده|دوره)[^\n]{0,20}$")):
            return self.ordinal(number)
        if 1000 < number < 2100 and not after(m, f" ?{MONEY}"):
            return f"{self.count(number)} میلادی"
        return None

    @staticmethod
    def stop(m: re.Match[str]) -> str:
        """The full stop of a short form, where it also ends the sentence."""
        return "." if m[0][-1] == "." and re.compile(r"\s*(?:$|\n)").match(m.string, m.end()) else ""

    def year_letter(self, m: re.Match[str]) -> Said:
        if len(m[1]) == 4 or (m[2] != "م" and not near(m, r"ساعت [^\n]{0,20}$")):
            return f"{self.count(int(m[1]))} {ERAS[m[2]]}{self.stop(m)}"
        return None

    def million_or_metre(self, m: re.Match[str]) -> Said:
        price = near(m, r"(?:رهن|اجاره|ودیعه|قیمت|وام|پول پیش|فروش|مبلغ)[^\n.]{0,25}$")
        return f"{self.value(m[1])} {'میلیون' if price else 'متر'}"

    def minutes(self, m: re.Match[str]) -> Said:
        """Read "65'" of a football match, and leave a number that ends a quote."""
        quoted = re.search(r"(?:^|\s)['‘][^'’]*$", ahead(m.string, m.start()))
        named = near(m, "دقیقه[ :]*$")
        return None if quoted else self.count(int(m[1])) + ("" if named else " دقیقه")

    def with_unit(self, m: re.Match[str]) -> Said:
        number, unit, per, end = m[1], m[2], m[3] or "", m.end(2)
        glued, said, text = m.end(1) == m.start(2), UNITS[unit], m.string
        grams = (
            unit == "گ" and self.plain(number).isdigit() and int(self.plain(number)) > 9 and text[end : end + 1] != "."
        )
        if unit in {"ک", "گ", "M", "in", "x", "×", "w", "v", "V"} and not glued and not grams:
            return None
        if unit in {"x", "×"} and re.compile(r" ?\d|\w").match(text, end):
            return None
        if unit in {"T", "K", "k", "M"} and re.search("[A-Za-z]$", ahead(text, m.start())):
            # "QN50Q60T" is a model.
            return None
        if unit == "T" and self.plain(number) and float(self.plain(number).replace("/", ".")) < 10:
            return None
        if unit in {'"', "”"} and (
            ahead(text, m.start()).count(unit) % 2 or "“" in ahead(text, m.start()) or len(number) > 4
        ):
            # A closing quote.
            return None
        if re.fullmatch(r"\d{1,3}\.\d{3}", number) and re.search("^(?:کیلو|لیتر|گیگا|ترا|درصد)", said):
            out = f"{self.point(*number.split('.'))} {said}"
        else:
            out = f"{self.value(number)} {said}"
        money = re.search("تومان|ریال|دلار|یورو|هزار|میلیون", said)
        name = per.strip(" /")
        if not name or (name[0] > "z" and not money):
            return out, end
        return f"{out} {'هر' if money else 'بر'} {PER.get(name) or UNITS.get(name, name)}"

    # Letters with numbers

    @staticmethod
    def letter(sign: str) -> str:
        return LETTERS[sign.upper()]

    def letter_number(self, m: re.Match[str]) -> Said:
        letter = self.letter(m[1])
        if near(m, r"ویتامین[^\n.]{0,20}$") or m[0] in {"B12", "B6", "D3"}:
            letter = DATA["vitamins"].get(m[1], letter)
        elif m[1] == "A" and len(m[2]) == 1:
            letter = "آ"
        return f"{letter} {self.whole(m[2])}"

    def number_letter(self, m: re.Match[str]) -> Said:
        if m[2] == "p" and len(m[1]) < 3:
            return None
        if m[0] == "3D" and (near(m, "[A-Za-z] $") or after(m, " [A-Za-z]")):
            return "تری دی"
        return f"{self.value(m[1])} {'بعدی' if m[2] == 'D' and len(m[1]) == 1 else self.letter(m[2])}"

    def grade(self, m: re.Match[str]) -> Said:
        name, plus = m[2] or m[3], m[1] or m[4]
        said = " مثبت" if near(m, r"خون[^\n]{0,20}$") else " پلاس" * len(plus)
        return " ".join(map(self.letter, name)) + said

    def roman(self, m: re.Match[str]) -> Said:
        if not near(m, rf"[آ-ی][ {JOINER}]$") or (m[1] == "X" and not near(m, r"(?:لویی|شارل|آیفون|قرن) $")):
            return None
        values = [ROMAN[sign] for sign in m[1]]
        number = sum(-one if one < two else one for one, two in zip(values, [*values[1:], 0], strict=True))
        return self.count(number) if near(m, CARDINAL_BEFORE) else self.ordinal(number)

    # Short forms

    @staticmethod
    def honour(m: re.Match[str]) -> Said:
        if m[1] == "ع":
            if near(m, OF_MANY):
                return "علیهم السلام"
            if near(m, r"(?<!\w)(?:زهرا|فاطمه|زینب|معصومه|مریم|خدیجه) ?$"):
                return "علیها السلام"
        return HONOURS[m[1]]

    @staticmethod
    def short(short: str, said: str) -> Callable[[re.Match[str]], Said]:
        def by(m: re.Match[str]) -> Said:
            dated = near(m, r"(?<!\w)(?:قرن|سده|سال|هزاره|حدود)[^\n]{0,15}$")
            spoon = short == "ق.م" and not dated and near(m, r"(?<!\d)(?:\d|نصف|یک|دو|سه) ?$")
            text = "قاشق مرباخوری" if spoon else said
            return text + Rules.stop(m)

        return by

    def law(self, m: re.Match[str]) -> Said:
        if near(m, r"(?:ماده|تبصره|مواد|اصل|بند)[^.\n]{0,25}$"):
            return f"قانون {DATA['laws'][m[1]]}"
        return None

    def before_number(self, m: re.Match[str]) -> Said:
        if (m[1] == "م" and not near(m, r"(?:تهران|شهرداری)[ ،]*$")) or (m[1] == "ج" and ":" in m[0]):
            return None
        return BEFORE[m[1].replace(" ", "")]

    def street(self, m: re.Match[str]) -> Said:
        dotted = "." in m[0]
        address = near(m, ADDRESS) or after(m, r"[^\n]{0,40}(?<!\w)(?:خیابان|کوچه|پلاک)")
        start = near(m, r"(?:^|[،,\n-] ?|آدرس:? ?|تهران |نبش |تو |در |سر )$")
        if near(m, r"(?<!\w)[آ-ی]\. ?[آ-ی]{2,} ?(?:،|و) ?$") and not near(m, ADDRESS):
            # Authors with the first letters of their names.
            return None
        if m[1] == "خ":
            return BEFORE["خ"] if dotted or start else None
        if m[1] == "ک":
            return BEFORE["ک"] if dotted and address else None
        return "میدان" if dotted and start and address else None

    # Whatever number is left

    def thousands(self, m: re.Match[str]) -> Said:
        """Read "1200 هزار" as a million and more, but not "در سال 1400 هزار نفر"."""
        dated = near(m, rf"(?:{YEARS_BEFORE.pattern[:-1]}|{MONTH}{MONTH_END} )$")
        return None if dated else self.count(int(m[1]) * 1000)

    def number(self, m: re.Match[str]) -> Said:
        text, tail = m[1], m[2]
        parts = re.fullmatch(r"(\d{1,3})([./])(\d{3})", text)
        big = (
            r"(?:میلیون|میلیارد|کیلو|تن|لیتر)" if parts and parts[2] == "/" else r"(?:میلیون|میلیارد|کیلو|تن|لیتر|درصد)"
        )
        said = self.point(parts[1], parts[3]) if parts and after(m, S + big) else self.value(text)
        if not tail:
            return said
        return said + ("ی" if tail.strip(JOINER) == "ی" else f"{JOINER}ای")

    def lens(self, m: re.Match[str]) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(ahead(m.string, m.start())):
            return None
        return ("مثبت " if "+" in (m[1], m[4]) else "منفی ") + self.value((m[2] or m[3]).replace("/", "."))
