"""Urdu as in Pakistan: "2.5" is "ڈھائی" before a word that is counted, and the hours have quarters and halves."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
NUMBERS, ENGLISH, TENS, LETTERS = DATA["numbers"], DATA["english"], DATA["english_tens"], DATA["letters"]
UNITS, MONEY, SCALES, SHORTS, PER = DATA["units"], DATA["money"], DATA["scales"], DATA["shorts"], DATA["per"]
MONTHS = DATA["months"]
MONTH_OF = {name: n for n, name in enumerate(MONTHS, 1)} | DATA["months_too"]
ENGLISH_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
HONOURS = DATA["honours"]
RUPEES = ("روپے", "روپیہ", "روپئے", "روپیے")
PERSIAN = ["", "اول", "دوم", "سوم", "چہارم", "پنجم", "ششم", "ہفتم", "ہشتم", "نہم", "دہم", "یازدہم", "دوازدہم"]
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
ORDINAL_STEMS = {1: "پہل", 2: "دوسر", 3: "تیسر", 4: "چوتھ", 6: "چھٹ"}
ENGLISH_ORDINALS = ["", "فرسٹ", "سیکنڈ", "تھرڈ", "فورتھ", "ففتھ", "سکستھ", "سیونتھ", "ایٹتھ", "نائنتھ", "ٹینتھ"]
GLYPHS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUM_SIGNS = {"+": "جمع", "×": "ضرب", "x": "ضرب", "*": "ضرب", "÷": "تقسیم", "/": "تقسیم", "=": "برابر", "?": ""}
SUM_SIGNS |= dict.fromkeys("-–−", "منفی")
# Nobody counts so high: the digits are said one by one.
COUNTED = 10**13


def words(texts: Iterable[str]) -> str:
    return "|".join(re.escape(text) for text in sorted(texts, key=len, reverse=True))


LETTER = r"[^\W\d_]"
# Web pages glue words to numbers ("تعداد5"), so only Latin letters and other digits keep a number from starting.
B = r"(?<![A-Za-z\d_])(?<!\d[.,/:-])(?<![A-Za-z][._-])"
E = r"(?![A-Za-z\d]|[.,/:-]\d)"
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)(?:\.\d+)?|\d{1,3}(?: 000)+(?!\d)|\d+(?:\.\d+)?)"
DASH = r"\s?[-–—]\s?"
UNIT_ENDS = {unit: re.escape(unit) + (r"(?![A-Za-z\d²³])" if unit[-1].isalnum() else "") for unit in UNITS}
UNIT = f"(?:{'|'.join(UNIT_ENDS[unit] for unit in sorted(UNITS, key=len, reverse=True))})"
BIG = "ہزار|لاکھ|کروڑ|ارب|کھرب|ملین|بلین|ٹریلین|سو"
SCALE = rf"(?:\s?(?P<latin>{words(SCALES)})(?![A-Za-z\d])|\s?(?P<big>{BIG})(?!\w))"
MONTH = (
    rf"(?:(?:{words(MONTH_OF)})(?!{LETTER})|محرم|صفر المظفر"
    r"|ربیع|جمادی|رجب|شعبان|رمضان|شوال|ذوال?قعد|ذی ?قعد|ذوال?حج|ذی ?ال?حج)"
)
ENGLISH_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?"
    r"|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?![A-Za-z])\.?"
)
YEAR_SIGN = r"(?:\s?ء)?"
# A word right after a number that makes it a count, so it is not the number of a model or a code.
COUNTED_WORD = (
    rf"\s?(?:{BIG}|فیصد|فی صد|%|روپ|ڈالر|سال|دن|گھنٹ|منٹ|ماہ|مہین|افراد|کھلاڑی|لوگ|صارف|سے \d|میچ|ٹیم|نشست|{MONTH})"
)
COUNTS = rf"(?!{COUNTED_WORD})(?![\w/]|[.,:-]\d)"
# A match and a team are no count after "ٹی 20" and "انڈر 19".
PLAYED = rf"(?!\s?(?:{BIG}|فیصد|فی صد|%|روپ|ڈالر))(?![\w/]|[.,:-]\d)"
# Before these a half is "ڈیڑھ", "ڈھائی", "ساڑھے تین".
HALVES = re.compile(
    rf"\s?(?:{BIG}|کلو|لیٹر|لٹر|میٹر|گھنٹ|دن|ماہ|مہین|سال|ہفت|ٹن|فٹ|انچ|گز|مرل|کنال|ایکڑ|تول|من |پاؤ|چمچ"
    r"|کپ|پیالی|روپ|ڈالر|منٹ|بج|درجن|kg|KG|Kg|km|KM|L(?![A-Za-z])|ft|ltr|hrs?|inch|\")"
)
QUARTERS = re.compile(rf"\s?(?:{BIG}|کلو |گھنٹ|kg)")
FEMALE = re.compile(
    r"\s?(?:پیالی|روٹی|گولی|بوتل|رات|تنخواہ|قیمت|آبادی|ٹکی|چائے(?! کا چمچ)|چھٹی|پلیٹ|درجن|فیس|چھٹانک|بوری|تھیلی|مٹھی"
    r"|گٹھی|گڈی|بالٹی|ٹرالی|صدی)"
)
FEMALE_ORDER = re.compile(
    r"\s?(?:کلاس|جماعت|صدی|سالگرہ|برسی|منزل|سیریز|پوزیشن|قسط|رات|آیت|رکعت|بار|ترمیم|کتاب|شادی|نسل)"
)
SCORES = re.compile(
    r"شکست|ہرا|جیت|گول|سیریز|برابر|میچ|فتح|اسکور|سکور|کامیابی|برتری|فائنل|ٹینس|ہاکی|فٹ ?بال|سیٹ(?:س|وں)?(?!\w)"
)
CODE = re.compile(
    r"(?i)(?<!\w)(?<!سی )(?:پن|کوڈ|پاس ورڈ|OTP|او ٹی پی|PIN|code|password|اکاؤنٹ نمبر|اکاؤنٹ|کارڈ نمبر|شناختی کارڈ|ID"
    r"|آئی ڈی|ٹریکنگ نمبر|آرڈر نمبر|رول نمبر|رجسٹریشن نمبر|سیریل نمبر|ریفرنس نمبر|آخری چار ہندسے"
    r"|(?:ٹکٹ|ٹوکن|کسٹمر|کنزیومر|بل|رسید|پاسپورٹ|لائسنس|شناختی|این ٹی این|PNR) نمبر|PNR)"
    r"(?: ہے| یہ ہے| نمبر)?\s?[:#-]?\s?$"
)
# One telephone number may follow another: "فون نمبر 9200025، 9200026".
PHONE = re.compile(
    r"(?i)(?<!\w)(?:فون|موبائل|رابطہ|رابطے|واٹس ?ایپ|فیکس|ہیلپ لائن|یو اے این|UAN|phone|ph|tel|fax|whatsapp)"
    r"(?: کے لیے| کریں)?(?: نمبرز?| نمبروں)?\.?\s?[:#-]?\s?(?:\d[\d-]*\s?(?:[،,/]|اور|یا)\s?)*$"
)
MARKED = re.compile(r"\s?(?:نمبر|مارکس|ریٹنگ|اسٹار|سٹار|پوائنٹ|ستارے)")
MARKS = re.compile(r"(?:ریٹنگ|نمبر لیے|نمبر آئے|مارکس|رزلٹ|نتیجہ|اسکور|سکور)[^.!?۔\d]{0,15}$")
FILM = re.compile(r"ریٹ|نمبر د|مووی|فلم")
CRICKET = re.compile(r"سکور|اوور|وکٹ|رنز|اننگ|بیٹنگ|ٹارگٹ|کرکٹ")
DAY_WORD = re.compile(r"(?:تاریخ|مورخہ|بتاریخ|کل|آج|ڈیٹ|پیر|منگل|بدھ|جمعرات|جمعہ|جمعے|ہفتہ|اتوار)[ :،(]*$")
PART_OF_DAY = re.compile(
    r"(?:صبح|شام|دوپہر|رات|سہ پہر|فجر|سحری)(?:\s\w+)?[\s:]*$|(?:صبح|شام|دوپہر|رات)[^.۔،\d]{0,8}\d[\d:]*\s?[-–]$"
)
CLOCK = re.compile(rf"{PART_OF_DAY.pattern}|(?<!\w)(?:بوقت|وقت|ٹائم|ٹائمنگ)[\s:]*$")
VERSE = re.compile(
    r"(?:سورۃ|سورہ|سورت|القرآن|قرآن|البقرہ|البقرة|النساء|آل عمران|المائدہ"
    r"|بائبل|متی|یوحنا)[^.۔\d]{0,15}$|[(\[]\s?ال[^\d()]{2,15}$"
)
# Books of Islamic law are cited by volume and page: "(رد المحتار ۲/۳۴۵)".
CITED = re.compile(
    r"(?:الفتاوی|المحتار|المختار|الہندیہ|الصنائع|القدیر|الرائق|المفاتیح|الباری)[^\d.۔]{0,40}$"
    r"|(?:فتاو[یٰى]+|شامی|عالمگیری|تفسیر|مسند احمد|مستدرک|معارف القرآن|ابن کثیر|بخاری|صحیح مسلم|رواہ مسلم|ترمذی|داؤد"
    r"|ابن ماجہ|نسائی|مشکوٰ?[ۃة])(?!\w)[^\d.۔]{0,12}$"
)
DEVICE = re.compile(
    r"(?<!\w)(?:موٹو \w+|(?:گلیکسی|Galaxy|نوٹ|Note)(?: [اa-zA-Z]\w*)?|آئی فون|iPhone|ونڈوز|Windows|اینڈرائی?ڈ|Android"
    r"|پلے ا?سٹیشن|PlayStation|ون پلس|OnePlus|ریڈمی(?: نوٹ)?|(?:رئیل|ریئل|ریل) می"
    r"|(?:انفینکس|ٹیکنو|ویوو|اوپو|پوکو) (?:ہاٹ|نوٹ|زیرو|سمارٹ|اسمارٹ|سپارک|اسپارک|کیمون"
    r"|رینو|وائی|وی|ایف|اے|ایم|ایکس)) $"
)
PICTURE = re.compile(r"ویڈیو|ٹی وی|TV|LED|UHD|HDR|ایل ای ڈی|ریزولوشن|کیمر|ڈسپلے|سکرین|مانیٹر|\d{3,4}p")
DATED = re.compile(r"(?<!\w)(?:تاریخ|مورخہ|بتاریخ|پیر|منگل|بدھ|جمعرات|جمعہ|جمعے|ہفتہ|اتوار)[ :،(]*$")
WON = re.compile(r"\s?(?:سے|کی)\s(?:\w+\s){0,3}?(?:جیت|ہرا|ہار|شکست|فتح|برتری|کامیابی)")
RESULT = re.compile(r"(?<!\w)(?:ا?سکور|نتیجہ)[^.۔\d]{0,12}$")
RATIO = re.compile(r"(?<!\w)(?:ا?سکیل|تناسب|نسبت)[^.۔\d]{0,12}$")
# A short number for messages: "8171 پر میسج کریں". "1000 ایس ایم ایس" are counted.
MESSAGE = r"(?:میسج|میسیج|ایس ایم ایس|SMS|sms|پیغام)"
TEXTED = rf"\s?(?:{MESSAGE}\s(?:سروس|پر)|پر\s(?:\w+\s){{0,4}}?(?:{MESSAGE}|بھیج\w*))(?!\w)"
COLD = re.compile(r"درجہ حرارت|ٹمپریچر|پارہ|سردی|سینٹی گریڈ|منفی")
LAW = re.compile(r"(?:آرٹیکلز?|دفعات)\s?$")
PRICE = re.compile(
    r"(?:روپ\w+|ڈالر|یورو|پاؤنڈ|درہم|ریال|سینٹ|پیسے|یونٹ|میٹر|لیٹر|گرام|کلو|میل|[\d%$€£\-=]|[A-Za-z])\s?$"
)
PARTICLE = r"(?:پر|سے|تک|کے|کی|کا|کو|اور|یا|بھی|ہی|میں|والی|والے|والا|تا|ہیں|ہے|ہوئے|ہو|تھے)(?!\w)"
CITY = (
    r"کراچی|لاہور|اسلام آباد|راولپنڈی|فیصل آباد|ملتان|پشاور|کوئٹہ|حیدر ?آباد|سیالکوٹ|گوجرانوالہ|سرگودھا|بہاولپور|سکھر"
)


EYES = re.compile("عینک|چشم[ےہ]|لینس|نظر")


class Rules(Steps):
    signs: ClassVar[dict[int, str]] = {
        **{0x6F0 + digit: str(digit) for digit in range(10)},
        **{0x660 + digit: str(digit) for digit in range(10)},
        **str.maketrans("٪٫٬؍", "%.,/"),
    }

    def prepare(self, text: str) -> str:
        # "۲۸؍ رافیل": the mark only closes the number, between two numbers it is a slash.
        text = super().prepare(re.sub(r"(?<=\d)\s?؍(?!\s?\d)\s?", " ", text))
        text = re.sub(r" +(اور|اینڈ)  +", r" \1 ", text)
        # Marks for the direction of writing stand between a sign and its number.
        text = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]+(?=[-+\d])", "", text)
        text = re.sub(r"(?<=[\d%])[\u200e\u200f\u202a-\u202e\u2066-\u2069]+", "", text)
        text = re.sub(r"(?<!\d)(?<!\d،)\d{1,3}(?:،\d{2,3})*،\d{3}(?!\d)", lambda m: m[0].replace("،", ","), text)
        text = re.sub(r"(?<!\d)(\d\d?)۔(\d\d?)۔(\d{4})", r"\1.\2.\3", text)
        return re.sub(rf"(?<![\d۔])(\d{{1,3}})۔(?=\d{{1,2}}(?!\d|\s?{MONTH}))", r"\1.", text)

    def steps(self) -> Iterable[Step]:
        return [
            (
                r"(?<![^\s(:،,])([+−–-])\s?(\d{1,2}[.]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[.]\d\d?)([+−–-])(?!\s?\d)",
                self.lens,
            ),
            (
                r"(?i)(?<!\w)@\w+|(?<![\w.-])(?:[a-z\d-]{1,63}\.){1,8}(?:com|pk|org|net|edu|gov|io|tv|co|info|app)(?:/\S*)?(?!\w)",
                lambda m: m[0],
            ),
            (words(HONOURS), lambda m: HONOURS[m[0]]),
            (rf"(?<![\w.@&-])(?:{words(SHORTS)})(?![\w@&-])", self.short),
            *self.long_numbers(),
            *self.dates(),
            *self.times(),
            *self.named(),
            *self.sums(),
            *self.amounts(),
            *self.pairs(),
            *self.rest(),
        ]

    def long_numbers(self) -> list[Step]:
        """Telephones, identity cards and codes, digit by digit."""
        groups = self.groups
        return [
            (
                (
                    r"(?:(?<![\w+])(?:\+|00)|(?<![\w.,/:-])(?=92[ -]\d{3}[ -]?\d{7}))"
                    r"\d{1,3}[\s-]?\(?\d{2,3}\)?(?:[\s-]?\d{3,8}){1,3}(?!\d)"
                ),
                self.abroad,
            ),
            (B + r"\d{5}-\d{7}-\d(?!\d)", lambda m: groups(m[0])),
            (B + r"(03\d\d)[\s.-]?(\d{3})[\s-]?(\d{4})(?!\d)", lambda m: groups(f"{m[1]} {m[2]}{m[3]}")),
            (
                B + r"\(?0\d{2,4}\)?[\s-]\d{3,8}(?:[\s-]\d{3,4}){0,2}(?:-\d(?!\d))?(?![\d/]|-\d)",
                lambda m: groups(m[0]),
            ),
            (B + r"\d{7}-\d(?![\w-])", lambda m: groups(m[0])),
            (B + r"(?!(?:(?:19|20)\d\d[ -]){2})\d{3,4}(?:[ -]\d{4}){2,3}(?![\w/-]|[.,]\d)", lambda m: groups(m[0])),
            (B + r"111[\s-]\d{3}[\s-]\d{3}(?!\d)", lambda m: groups(m[0])),
            (B + rf"(?!20[0-4]\d|\d\d00)\d{{4}}(?={TEXTED})", lambda m: self.spell(m[0])),
            (B + r"1\d\d\d(?!\d)", self.helpline),
            (B + r"911(?= (?:پر )?(?:کال|ڈائل|فون))", lambda _: "نائن ون ون"),
            (
                r"(?<![\d*])\*(\d+(?:\*\d+){0,8})#",
                lambda m: "اسٹار " + " اسٹار ".join(self.spell(part) for part in m[1].split("*")) + " ہیش",
            ),
            (B + r"\d(?:[\d-]*\d)?(?: \d{3,4}(?!\d))*(?![A-Za-z\d]|[.,:]\d)", self.code),
            (rf"(?:{CITY})[\s۔،-]{{0,3}}(?=\d{{5}}\s*(?:[۔.،,)|]|$))", self.post_code),
            (
                B + rf"\d{{8,}}(?![\w/]|[.,]\d|\s?(?:{BIG}|روپ|ڈالر|ووٹ|افراد|لوگ|یورو|پاؤنڈ|درہم|ریال))",
                self.long_number,
            ),
            (
                r"(?<!\w)[A-Z]{2}\d\d[A-Z]{4}\d{10,16}(?!\w)",
                lambda m: " ".join(LETTERS.get(sign) or self.count(int(sign)) for sign in m[0]),
            ),
        ]

    def dates(self) -> list[Step]:
        year = self.year
        return [
            (B + r"(\d{4})(\s?[-/.]\s?)(\d\d?)\2(\d\d?)" + E, lambda m: self.date(m[4], m[3], m[1])),
            (
                B + rf"(\d\d?)\s?([-/.])\s?(\d\d?)\s?\2\s?(\d{{4}}|\d\d){YEAR_SIGN}{E}",
                lambda m: self.date(m[1], m[3], m[4]),
            ),
            (B + r"\d{1,3}(?:\.\d{1,3}){2,}(?![A-Za-z\d])", lambda m: " ڈاٹ ".join(map(self.whole, m[0].split(".")))),
            (
                rf"{B}(\d\d?)\.(\d\d?)(?![\w/]|[.,:-]\d|\s?(?:{UNIT}|{BIG}|فیصد|فی صد|روپ|ڈالر|کلو|ڈگری|پوائنٹ))",
                lambda m: self.day_of_month(m[1], m[2]) if DATED.search(ahead(m.string, m.start())) else None,
            ),
            (r"(?<!\S)(\d\d)\.(0\d|1[0-2])(?=\sکو(?!\w)|:\s)", lambda m: self.day_of_month(m[1], m[2])),
            (r"(?m)(?:^|(?<=[(!:] )|(?<=\())[-–−]\s?(?=\d+\s?[%٪]\s(?:رعایت|ڈسکاؤنٹ|چھوٹ))", lambda _: ""),
            (rf"{B}(\d\d?)/(\d\d?)\s?(سے|تا|-)\s?(\d\d?)/(\d\d?)(?=\s?(?:تک|کو|کے درمیان)(?!\w))", self.days),
            (
                rf"(?i)(?<!\w)({ENGLISH_MONTH})\s?(\d\d?)(?:st|nd|rd|th)?(?:[,\s-]{{0,2}}((?:19|20)\d\d))?(?![\w:/]|[.,]\d)",
                lambda m: self.english_date(m[2], m[1], m[3]),
            ),
            (
                rf"(?i){B}(\d\d?)(?:st|nd|rd|th)?[\s-]?({ENGLISH_MONTH})(?:[,\s-]{{0,2}}((?:19|20)\d\d))?(?![A-Za-z\d])",
                lambda m: self.english_date(m[1], m[2], m[3]),
            ),
            # Pages translated from English put the month first: "مارچ 5، 2021", "مارچ 18-2022".
            (
                rf"(?<!\w)({words(MONTH_OF)})[ -]?(\d\d?)(?:\s?[,،-]\s?|\s)((?:19|20)\d\d){YEAR_SIGN}{E}",
                lambda m: self.date(m[2], MONTH_OF[m[1]], m[3]),
            ),
            (
                rf"{B}(\d\d?)\s?({words(MONTH_OF)}){DASH}(\d\d?)\s?(?={MONTH})",
                lambda m: (
                    f"{self.day(int(m[1]))} {m[2]} سے {self.day(int(m[3]))} "
                    if 0 < int(m[1]) < 32 and 0 < int(m[3]) < 32
                    else None
                ),
            ),
            (
                rf"{B}(\d\d?)/(\d\d?)\s?(?={MONTH}|لوگ|افراد|دن|سال|ماہ|گھنٹ|بار(?!\w))",
                self.neighbours,
            ),
            (
                rf"{B}(\d\d?)(?:{DASH}|\s?(تا|سے|اور)\s?)(\d\d?)\s?[/،-]?\s?(?={MONTH})",
                lambda m: (
                    f"{self.day(int(m[1]))} {m[2] or 'سے'} {self.day(int(m[3]))} "
                    if 0 < int(m[1]) < 32 and 0 < int(m[3]) < 32
                    else None
                ),
            ),
            (
                rf"{B}(\d\d?)\s?[/-]?\s?(?={MONTH})",
                lambda m: f"{self.day(int(m[1]))} " if 0 < int(m[1]) < 32 else None,
            ),
            (B + rf"(\d{{3,4}})\s?ء?{DASH}(\d{{4}})\s?ء", lambda m: f"{year(m[1])} سے {year(m[2])}"),
            (
                B + r"(\d{1,4})\s?(?:ء|عیسوی(?!\w))",
                lambda m: self.whole(m[1]) + (" عیسوی" if m[0].endswith("ی") else ""),
            ),
            (B + r"(1\d{3}|20\d\d)\s?م(?![\w.])", lambda m: f"{self.whole(m[1])} عیسوی"),
            (B + r"(\d{1,4})\s?(?:ھ|ہ|ه|هـ)(?!\w)", lambda m: f"{self.whole(m[1])} ہجری"),
            (
                B + r"(\d\d)[-–](20\d\d)(?![\w/-])",
                lambda m: f"{year(m[2])} {self.count(int(m[1]))}" if (int(m[2]) + 1) % 100 == int(m[1]) else None,
            ),
            (
                B + r"(20\d\d)[-–/](20\d\d)(?![\w/-])",
                lambda m: f"{year(m[1])} {self.count(int(m[2]) % 100)}" if int(m[2]) == int(m[1]) + 1 else None,
            ),
            (B + rf"((?:1\d|20)\d\d){DASH}((?:1\d|20)\d\d)(?![\w/-])", self.years),
        ]

    def times(self) -> list[Step]:
        half = r"\s?(?P<ap>[AaPp])\.?[Mm](?:\.|(?![A-Za-z\d]))(?:\s?بجے(?!\w))?"
        return [
            (
                B + r"(\d\d?):([0-5]\d):([0-5]\d)(?![\w:])",
                lambda m: (
                    f"{self.whole(m[1])} {'گھنٹہ' if int(m[1]) == 1 else 'گھنٹے'} {self.count(int(m[2]))} منٹ"
                    f" {self.count(int(m[3]))} سیکنڈ"
                ),
            ),
            (
                B
                + rf"(\d\d?)(?:[:.]([0-5]\d))?{DASH}(\d\d?)[:.]([0-5]\d)(?:\s?([AaPp])\.?[Mm]\.?|\s?بجے)(?![A-Za-z\d])",
                self.hours,
            ),
            (B + rf"(\d\d?):([0-5]\d){DASH}(\d\d?):([0-5]\d)()(?![\w:])", self.hours),
            (B + rf"(\d\d?):([0-5]\d){DASH}(\d\d?)()()\s?بجے(?!\w)", self.hours),
            (B + rf"(\d\d?)(){DASH}(\d\d?)(?::([0-5]\d))?\s?([AaPp])\.?[Mm](?![A-Za-z\d])\.?", self.hours),
            (B + r"(?P<h>\d\d?)[:.](?P<m>[0-5]\d)\s?(?P<b>بجے|بجکر)(?!\w)", self.time),
            (B + r"(?P<h>\d\d?)[:.](?P<m>[0-5]\d)" + half, self.time),
            (B + r"(?P<h>\d\d?):(?P<m>[0-5]\d)(?![\w:]|\.\d)(?=\s?(?:سے|تا|تک|والی|کے)(?!\w))", self.time),
            (B + r"(?P<h>\d\d?):(?P<m>[0-5]\d)(?![\d:A-Za-z]|\.\d)(?:(?<=[0134][05])\sپر(?!\w))?", self.time),
            (
                B + r"(?P<h>\d\d?)\.(?P<m>[0-5]\d)(?=\s?(?:(?:پر|سے|تا|تک|کو)(?!\w)|[،۔)]|$))",
                lambda m: self.time(m) if CLOCK.search(ahead(m.string, m.start())) else None,
            ),
            (B + r"(?P<h>\d\d?)\.(?P<m>[0-5]\d)(?=\s?(?:سے|تا)\s(?:\w+ )?\d\d?(?:[.:]\d\d)?\s?بجے)", self.time),
            (B + r"(?P<h>1[0-2]|0?[1-9])" + half, self.time),
            (B + r"(\d{1,3}):\s?(\d{1,3})(?![\w:]|[.,]\d)", self.ratio),
        ]

    def named(self) -> list[Step]:
        """Ordinals, and numbers that belong to a name: many of those are said in English."""
        english, letters = self.english, self.letters
        return [
            (
                r"(?<!\w)(AB|A|B|O)\s?([+–-])(?=\s?(?:خون|بلڈ|گروپ|یا|اور|ہے|چاہیے|درکار|کی|کے|کا|[،۔.,)]|$))",
                self.blood,
            ),
            (
                B + r"(\d)\s?['’′]\s?(\d\d?)(?:\s?(?:[\"”″]|''))?(?!\w)",
                lambda m: f"{self.count(int(m[1]))} فٹ {self.count(int(m[2]))} انچ",
            ),
            (B + r"(\d{1,4})\s?-?\s?(واں|ویں|وین|وے|ووں|وں)(?!\w)", self.ordinal),
            (B + r"(?:(1)ل|([23])س?ر|(4)تھ|(6)ٹ)([ایے])(?!\w)", self.short_ordinal),
            (B + r"(\d{1,3})(?:st|nd|rd|th)(?![A-Za-z])", self.english_ordinal),
            (r"(?<!\w)T[\s-]?20(?:s|I)?(?!\w)", lambda _: "ٹی ٹوئنٹی"),
            (r"(?<!\w)(ٹوئ?نٹی)[ -]?20(?!\w)", lambda m: f"{m[1]} {m[1]}"),
            (B + r"(\d{3,4})p(?!\w)", lambda m: f"{english(int(m[1][:-2]))} {english(int(m[1][-2:]))} پی"),
            (r"(?<!\w)i([3579])(?!\w)", lambda m: f"آئی {english(int(m[1]))}"),
            (B + r"(\d{1,3})[xX×](?!\w|\s?\d)", lambda m: f"{self.whole(m[1])} گنا"),
            (
                r"(?<!\w)(?<![\dA-Za-z] )(?<!=)[x×]([1-9]|1\d|2[0-4])(?![\w.,/:-]|\s?[A-Za-z\d])",
                lambda m: f"ضرب {self.whole(m[1])}",
            ),
            (r"(?<=[^\W\da-zA-Z])\s?×\s?(?=\d)|(?<=[^\W\da-zA-Z])\sx\s(?=\d)", lambda _: " ضرب "),
            (r"(?<!\w)([A-Z]{1,2}) اینڈ ([A-Z])(?!\w)", lambda m: f"{letters(m[1])} اینڈ {letters(m[2])}"),
            (r"(?<!\w)(کے|ای|جی|ایچ|آئی)-(\d\d?)(?![\w/]|[.,:-]\d)", self.sector),
            (rf"(?<!\w)(?<!آئی )ٹی[\s-]?(10|20){PLAYED}", lambda m: f"ٹی {english(int(m[1]))}"),
            (rf"(?<!\w)(?<!پی )(?<!جے )(?:G|جی)[\s۔-]?(7|20){COUNTS}", lambda m: f"جی {english(int(m[1]))}"),
            (rf"(?<!\w)(انڈر|پلیئنگ)[\s-](\d\d?){PLAYED}", lambda m: f"{m[1]} {english(int(m[2]))}"),
            (rf"(?<!\w)ٹاپ[\s-](\d\d?){COUNTS}", lambda m: f"ٹاپ {english(int(m[1]))}"),
            (r"(?<!\w)سٹی\s?-?42(?!\w)", lambda _: f"سٹی {english(42)}"),
            (
                rf"{B}(\d\d?){COUNTS}",
                lambda m: english(int(m[1])) if DEVICE.search(ahead(m.string, m.start())) else None,
            ),
            (
                r"(?<!\w)(چینل|نیوز)\s?-?(18|24|42|92)(?=\s?(?:نیوز|کے مطابق|سے گفتگو|سے بات|اردو|[)،]|$))",
                lambda m: f"{m[1]} {english(int(m[2]))}",
            ),
            (B + r"(18|24|92)(?=\s?نیوز(?!\w)(?!\s(?:چینلز|چینلوں|ایجنس)))", lambda m: english(int(m[1]))),
            (r"(?<!\w)(ایم)[\s-]?(\d\d?)(?![\w/]|[.,:-]\d)", self.motorway),
            (B + r"([2-6])\s?(?:G|جی)(?!\w|\s?بی(?!\w))", lambda m: f"{english(int(m[1]))} جی"),
            (B + r"([234])\s?-?(?:D|ڈی)(?!\w)", lambda m: f"{english(int(m[1]))} ڈی"),
            (B + r"([248])K(?!\w|\s?روپ|/)", self.sharp),
            (r"(?<!\w)PM\s?2\.5(?!\w)", lambda _: "پی ایم ٹو پوائنٹ فائیو"),
            (r"(?<!\w)(سی ڈی )70(?!\w|[.,]\d)", lambda m: f"{m[1]}{english(70)}"),
            (r"(?<!\w)(سی جی )125(?!\w|[.,]\d)", lambda m: f"{m[1]}ون {english(25)}"),
            (r"(?<!\w)(بوئنگ|Boeing)[ -](7\d7)(?!\w)", lambda m: f"{m[1]} " + " ".join(ENGLISH[int(d)] for d in m[2])),
            # Titles of films: "3 ایڈیٹس".
            (
                r"(?<=[\"“”‘’'])(\d)(?= (?!روز)\w{3,}[زس][\"“”‘’'])",
                lambda m: english(int(m[1])) if re.search(r"فلم\W*$", ahead(m.string, m.start())) else None,
            ),
            (r"(?<!\w)CO(?:2|₂)(?!\w)", lambda _: "سی او ٹو"),
            (r"(?<!\w)H2O(?!\w)", lambda _: "ایچ ٹو او"),
            (
                r"(?<!\w)([A-Z])(\d)([A-Z])(\d)(?!\w)",
                lambda m: f"{letters(m[1])} {english(int(m[2]))} {letters(m[3])} {english(int(m[4]))}",
            ),
            (r"(?<!\w)50[-/]50(?!\w)", lambda _: "ففٹی ففٹی"),
            (r"(?<!\w)(کووڈ|کوویڈ)[\s-]?(?=19(?!\w))", lambda m: f"{m[1]} "),
            (
                r"(?<![A-Za-z\d_])(?<![A-Za-z\d][-/])([A-Z]{1,4}|(?i:covid))-?(\d{1,4})([A-Z]?)(?!\w|[.,]\d|/\d|\s?%)",
                self.name,
            ),
            (
                r"(?<!\w)([A-Z])-?(\d\d?)/(\d)(?!\w)",
                lambda m: f"{letters(m[1])} {english(int(m[2]))} {english(int(m[3]))}",
            ),
            (
                r"(?<!\w)(ای|ایف|جی|آئی|ڈی|بی|سی|ایچ)[\s-](\d\d?)/(\d)(?!\w)",
                lambda m: f"{m[1]} {english(int(m[2]))} {english(int(m[3]))}",
            ),
        ]

    def sums(self) -> list[Step]:
        return [
            (rf"{B}{NUM}(?:\s?[-+–−×x*÷/]\s?{NUM}){{1,20}}\s?=\s?(?:{NUM}|\?)?(?!\w)", self.total),
            (
                rf"{B}{NUM}(?:\s?[+×÷]\s?{NUM}){{1,20}}(?![\w%])",
                lambda m: self.total(m) if re.search(r"[+÷]", m[0]) else None,
            ),
        ]

    def amounts(self) -> list[Step]:
        """Money, sizes, parts of a whole and units."""
        signs, names = words(MONEY), words([*MONEY, *RUPEES])
        some = rf"(?:(?P<a>{NUM}){DASH})?(?P<b>{NUM})"
        return [
            (
                (
                    rf"(?<![A-Za-z\d])(?P<unit>{signs})\s?\.?:?\s?{some}(?!\d)(?:{SCALE}|(?P<m>m)(?![A-Za-z\d]))?"
                    r"(?:\s?/[-=]|\s?-/)?(?:\s?روپے(?!\w))?"
                ),
                self.money,
            ),
            (
                rf"{B}{some}{SCALE}?(?:\s?/[-=])?\s?(?P<unit>{names})(?![A-Za-z])\.?(?=(?:میں|کا|کی|کے|کو|فی|تک|سے)?(?!\w))",
                self.money,
            ),
            (rf"{B}({NUM})\s?/[-=](?!\d)(?:\s?روپے)?", lambda m: f"{self.value(m[1])} روپے"),
            (rf"(?<![\w.,])[-=]/\s?({NUM})(?:\s?روپے)?", lambda m: f"{self.value(m[1])} روپے"),
            (
                rf"{B}({NUM})\s?(?:{UNIT})?((?:\s?[x×X*]\s?{NUM}){{1,5}})(?!\d)",
                lambda m: " بائی ".join(map(self.value, re.findall(NUM, m[1] + m[2]))),
            ),
            (rf"(?:{B}(\d\d?)\s?)?([½¼¾⅓⅔])", lambda m: self.part(m, m[1], *GLYPHS[m[2]])),
            (
                rf"{B}(?:(\d\d?)\s)?(\d)/(\d)(?![\w/-]|[.,]\d)(?!\s?(?:کو|تک)(?!\w))",
                lambda m: self.part(m, m[1], int(m[2]), int(m[3])),
            ),
            (rf"(?<![\w.,/])[-−]\s?({NUM})\s?({UNIT})", lambda m: f"منفی {self.value(m[1])} {UNITS[m[2]]}"),
            (rf"{B}(\d+)/(\d+)\s?(GB|TB)(?!\w)", lambda m: f"{self.whole(m[1])} {self.whole(m[2])} {UNITS[m[3]]}"),
            (rf"{B}(?:({NUM})\s?%?{DASH})?({NUM})\s?({UNIT})", self.measure),
            (rf"%\s?({NUM})(?!\d)", lambda m: f"{self.value(m[1])} فیصد"),
            (rf"{B}{some}{SCALE}(?!\w)", self.scaled),
            (r"(?<![\w/])(?:km/h|KM/H|kmph|kWh|kg|KG|Kg|km|KM|mg|sq ft|sqft|°C|℃)(?![\w²³/])", lambda m: UNITS[m[0]]),
            (
                rf"\s?/\s?({words(PER)})(?!\w)",
                lambda m: f" فی {PER[m[1]]}" if PRICE.search(ahead(m.string, m.start())) else None,
            ),
            (r"(?<=\d)\*(?=\s?(?:رنز|ناٹ|\(|$))", lambda _: " ناٹ آؤٹ"),
        ]

    def pairs(self) -> list[Step]:
        """What stands between two numbers."""
        return [
            (rf"{B}(\d{{1,6}})\s?/\s?(\d{{1,4}})(?![A-Za-z\d/]|[.,-]\d){YEAR_SIGN}", self.slash),
            (B + r"(\d+\.\d)\s?/\s?(5|10)(?!\w)", lambda m: f"{self.whole(m[2])} میں سے {self.value(m[1])}"),
            (r"(?<=\d)/(?=[A-Z])", lambda _: " "),
            (B + r"(\d{1,4})\s?-?([A-Z])(?!\w)", lambda m: f"{self.whole(m[1])} {self.letters(m[2])}"),
            (B + r"\d{1,3}(?:-\d{1,3}){2,}(?![\w/-])", lambda m: "، ".join(map(self.whole, m[0].split("-")))),
            (rf"{B}({NUM}){DASH}({NUM})(?![/\d]|-\d){YEAR_SIGN}", self.range),
            (B + r"\d{1,3}(?:[,،]\d{1,2})+(?![\d.]|[,،]\d)", self.listed),
        ]

    def rest(self) -> list[Step]:
        roman = words(ROMAN[1:])
        return [
            (
                rf"(?<![\w.,/)-])[-−](?={NUM}\s?(?:فی ?صد|ڈگری|درجے|سینٹی|پوائنٹ|[)،,]|سے|تک|اور|تا|یا|$)(?!\w))",
                lambda _: "منفی ",
            ),
            (r"(?<= )[-−](?=\d)", lambda m: "منفی " if COLD.search(ahead(m.string, m.start())) else None),
            (rf"(?<={LETTER})-(?=\d)", lambda _: " "),
            (rf"(?<!\w)(این اے|پی پی|پی ایس|پی بی|پی کے|ایف)۔(?=\d{{1,3}}(?!\d|\s?{MONTH}))", lambda m: f"{m[1]} "),
            (rf"{B}({NUM})\s?\+(?!\s?\d)", lambda m: f"{self.value(m[1])} پلس"),
            (r"\+(?=\d)", lambda _: "پلس "),
            (r"#\s?(?=\d)|\b[Nn]o\.?\s?(?=\d)", lambda _: "نمبر "),
            (
                (
                    r"(?<!\w)(باب|جلد|حصہ|چارلس|ہنری|الزبتھ|جنگ عظیم|کلاس|جماعت|مرحلہ|پارٹ|فیز|شیڈول|جارج"
                    rf"|لوئی|گریڈ|ٹائپ|پیپر) ({roman})(?!\w)"
                ),
                lambda m: f"{m[1]} {PERSIAN[ROMAN.index(m[2])]}",
            ),
            # A page may touch the volume: "ج۱ص۹۲۴".
            (r"(?<![^\W\d])ص\s?[:۔.]?\s?(?=\d)", lambda _: "صفحہ "),
            (
                rf"(?<={LETTER}{LETTER} )رض(?!\w)",
                lambda m: (
                    "رضی اللہ عنہا"
                    if re.search(r"(?:فاطمہ|عائشہ|خدیجہ|حفصہ|زینب|سلمہ|اسماء) $", ahead(m.string, m.start()))
                    else "رضی اللہ عنہ"
                ),
            ),
            (r"(?<=(?:محمد|کریم|اکرم|اللہ) )ص(?=\s?(?:نے|کی|کے|کا|کو|سے|پر|[،۔.)]|$))", lambda _: "صلی اللہ علیہ وسلم"),
            (r"(?<=\d )(ک|م)[ ۔.]م(?!\w)", lambda m: "کلومیٹر" if m[1] == "ک" else "ملی میٹر"),
            (
                # "ج: 10 روپے" is an answer.
                r"(?<!\w)ج(?:(?=\d)|\s?[:۔.]?\s?(?=\d+(?:\)|[\s،,/؛:-]{0,3}(?:ص|رقم|حدیث|باب|کتاب))))",
                lambda _: "جلد ",
            ),
            (NUM, lambda m: self.value(m[0], m.string[m.end() : m.end() + 20])),
            (r"%", lambda _: "فیصد"),
            (r"(?<![\w$(])[$€£₹₨](?![\w$])", lambda m: MONEY[m[0]]),
            (r"(?<=\w)\s?\+\s?(?=\w)", lambda _: " پلس "),
            (r"(?<=\w)\s=\s(?=\w)", lambda _: " برابر "),
            (r"(?<!\w)([BM])\.?Sc(?!\w)\.?", lambda m: f"{LETTERS[m[1]]} ایس سی"),
            (r"#(?=[^\W\d_])", lambda _: "ہیش ٹیگ "),
        ]

    # Number words.

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        if number >= COUNTED:
            return self.spell(str(number))
        said = super().count(number, table)
        return "سو" if number == 100 else re.sub(words(NUMBERS), lambda m: NUMBERS[m[0]], said)

    def whole(self, digits: str) -> str:
        """1100 to 1999 are counted in hundreds: "انیس سو سینتالیس"."""
        number = int(digits)
        if 1100 <= number < 2000:
            return f"{self.count(number // 100)} سو {self.count(number % 100) if number % 100 else ''}".strip()
        return self.count(number)

    def spell(self, digits: str) -> str:
        return " ".join(self.count(int(digit)) for digit in digits)

    def groups(self, text: str) -> str:
        return "، ".join(self.spell(group) for group in re.findall(r"\d+", text))

    def english(self, number: int) -> str:
        if number < 20:
            return ENGLISH[number]
        return TENS[number // 10 - 2] + (f" {ENGLISH[number % 10]}" if number % 10 else "")

    def letters(self, text: str) -> str:
        return " ".join(LETTERS[sign] for sign in text.upper())

    def half(self, whole: int) -> str:
        return {0: "آدھا", 1: "ڈیڑھ", 2: "ڈھائی"}.get(whole) or f"ساڑھے {self.count(whole)}"

    def value(self, number: str, after: str = "") -> str:
        """A number as it is written. What follows tells whether "2.5" is "ڈھائی", also in "2.5 سے 3 گھنٹے"."""
        after = re.sub(r"^\s(?:سے|تا|یا)\s\d{1,3}(?:\.\d+)?(?!\d)", "", after)
        whole, _, decimals = number.replace(",", "").replace(" ", "").partition(".")
        if len(whole) > 1000:
            return number
        n = int(whole)
        if n < 100 and decimals.rstrip("0") == "5" and HALVES.match(after):
            return "آدھے" if n == 0 and re.match(r"\s?گھنٹے", after) else self.half(n)
        if n < 20 and decimals in {"25", "75"} and QUARTERS.match(after):
            if decimals == "25":
                return {0: "پاؤ", 1: "سوا"}.get(n) or f"سوا {self.count(n)}"
            return f"پونے {self.count(n + 1)}" if n else "پون"
        if len(decimals) < 3 and not decimals.strip("0"):
            decimals = ""
        if len(whole) > 1 and whole[0] == "0" and not decimals:
            # "05 افراد" and "09فروری" are counts, "007" and "نمبر 05" are not.
            counted = len(whole) == 2 and re.match(rf"\s?{LETTER}", after)
            return self.count(n) if counted else self.spell(whole)
        said = self.count(n) if "," in number else self.whole(whole)
        return said + (f" اعشاریہ {self.spell(decimals)}" if decimals else "")

    def between(self, a: str, b: str, after: str = "") -> str:
        """For example "2-3 دن" is "دو تین دن", "10-15" "دس سے پندرہ" and a result "3-1" "تین ایک"."""
        if a.isdecimal() and b.isdecimal():
            x, y = int(a), int(b)
            if (y == x + 1 and y <= 10) or (y <= x < 100 and not re.match(r"\s?بج", after)):
                return f"{self.count(x)} {self.count(y)}"
        return f"{self.value(a, after)} سے {self.value(b, after)}"

    def short(self, m: re.Match[str]) -> str | None:
        """A party has "(س)" in its name too: "جے یو آئی (س)"."""
        if m[0] == "(س)" and not re.search(
            r"(?:فاطمہ|زہرا|زینب|مریم|خدیجہ|سکینہ|معصومہ)\w* ?$", ahead(m.string, m.start())
        ):
            return None
        return SHORTS[m[0]]

    # Codes and telephones.

    def abroad(self, m: re.Match[str]) -> str:
        number = re.sub(r"^(\+92|0092)[\s-]?(\d{3})[\s-]?(\d)", r"\1 \2 \3", m[0])
        return ("پلس " if number[0] == "+" else "") + self.groups(number)

    def helpline(self, m: re.Match[str]) -> str | None:
        """For example "ریسکیو 1122"."""
        before, after = ahead(m.string, m.start()), m.string[m.end() : m.end() + 20]
        called = re.match(r" (?:پر )?(?:کال|ڈائل|فون)", after) or re.search(
            r"(?:ریسکیو|ہیلپ لائن(?: نمبر|:)?) ?$", before
        )
        if not called and not (m[0] == "1122" and re.search(r"ریسکیو|ایمرجنسی", before + after)):
            return None
        return f"{self.count(int(m[0][:2]))} {self.count(int(m[0][2:]))}"

    def code(self, m: re.Match[str]) -> str | None:
        before, size = ahead(m.string, m.start()), len(re.sub(r"\D", "", m[0]))
        coded = (size > 3 or (size == 3 and m[0][0] == "0")) and CODE.search(before)
        phone = PHONE.search(before) if size > 4 else None
        # "موبائل 15000 تک" is a price.
        if not coded and not (phone and (size > 6 or re.search("نمبر|:", phone[0]))):
            return None
        return None if re.compile(COUNTED_WORD).match(m.string, m.end()) else self.groups(m[0])

    def post_code(self, m: re.Match[str]) -> tuple[str, int]:
        return m[0] + self.spell(m.string[m.end() : m.end() + 5]), m.end() + 5

    def long_number(self, m: re.Match[str]) -> str | None:
        before = ahead(m.string, m.start())
        if m[0].endswith("00000") or re.search(rf"(?:{words(MONEY)})\s?\.?\s?$", before):
            return None
        return self.spell(m[0])

    # Dates.

    def day(self, number: int) -> str:
        return "یکم" if number == 1 else self.count(number)

    def year(self, digits: str) -> str:
        return self.whole(digits if len(digits) > 2 else f"{20 if int(digits) < 50 else 19}{digits}")

    def date(self, day: str | int, month: str | int, year: str | None = None) -> str | None:
        day, month = int(day), int(month)
        if month > 12 >= day:
            day, month = month, day
        if not (0 < day < 32 and 0 < month < 13):
            return None
        return f"{self.day(day)} {MONTHS[month - 1]}" + (f" {self.year(year)}" if year else "")

    def day_of_month(self, day: str, month: str) -> str | None:
        return self.date(day, month) if int(month) < 13 else None

    def days(self, m: re.Match[str]) -> str | None:
        """For example "1/7 سے 15/7 تک"."""
        first, last = self.day_of_month(m[1], m[2]), self.day_of_month(m[4], m[5])
        return f"{first} {'سے' if m[3] == '-' else m[3]} {last}" if first and last else None

    def neighbours(self, m: re.Match[str]) -> str | None:
        """For example "25/26 دسمبر" and "5/6 لوگ", but "1/2 دن" is half a day."""
        a, b = int(m[1]), int(m[2])
        if b != a + 1 or (a < 4 and not re.compile(MONTH).match(m.string, m.end())):
            return None
        return f"{self.day(a)} {self.count(b)} "

    def english_date(self, day: str, month: str, year: str | None) -> str | None:
        month = ENGLISH_MONTHS.index(month[:3].lower()) + 1
        return self.date(day, month, year) if 0 < int(day) < 32 else None

    def years(self, m: re.Match[str]) -> str | None:
        return f"{self.year(m[1])} سے {self.year(m[2])}" if int(m[1]) < int(m[2]) else None

    # Times.

    def clock(self, hour: int, minute: int) -> tuple[str, bool]:
        """The words for a time, and whether "بجے" has to follow them."""
        if minute == 0:
            return self.count(hour), True
        if 0 < hour <= 12 and minute in {15, 30, 45}:
            if minute == 30:
                return self.half(hour), True
            return f"سوا {self.count(hour)}" if minute == 15 else f"پونے {self.count(hour % 12 + 1)}", True
        return f"{self.count(hour)} بج کر {self.count(minute)} منٹ", False

    def of_day(self, hour: int, half: str) -> str:
        if half in "Aa":
            return "رات" if hour == 12 or hour < 4 else "صبح"
        return "دوپہر" if hour == 12 or hour < 4 else "شام" if hour < 8 else "رات"

    def time(self, m: re.Match[str]) -> str | None:
        found = m.groupdict()
        hour, minute = int(found["h"]), int(found.get("m") or 0)
        if hour > 24:
            return None
        before, after = ahead(m.string, m.start()), m.string[m.end() : m.end() + 20]
        bare = not found.get("b") and not found.get("ap")
        if bare and VERSE.search(before):
            return f"{self.count(hour)} آیت {self.count(minute)}"
        if bare and RATIO.search(before):
            return f"{self.count(hour)} نسبت {self.count(minute)}"
        won = minute % 5 and WON.match(m.string, m.end()) and not PART_OF_DAY.search(before)
        if bare and minute and (won or RESULT.search(before)):
            return f"{self.count(hour)} {self.count(minute)}"
        said, full = self.clock(hour, minute)
        if bare and re.match(r"\s?گھنٹ", after):
            return said if full else f"{self.count(hour)} گھنٹے {self.count(minute)} منٹ"
        if found.get("ap") and not PART_OF_DAY.search(before):
            said = f"{self.of_day(hour, found['ap'])} {said}"
        if full:
            return f"{said} بجے"
        follows = not bare and re.match(rf" (?!{PARTICLE})[^\W\d_a-zA-Z]", after)
        return f"{said} پر" if follows or m[0].endswith("پر") else said

    def hours(self, m: re.Match[str]) -> str | None:
        """For example "9:00-17:00", "8 - 10:30 بجے"."""
        first, last = int(m[1]), int(m[3])
        if first > 24 or last > 24:
            return None
        a, full = self.clock(first, int(m[2] or 0))
        b, full_too = self.clock(last, int(m[4] or 0))
        half = f"{self.of_day(last, m[5])} " if m[5] else ""
        until = "" if re.match(r"\s?(?:تک|کے درمیان)", m.string[m.end() : m.end() + 20]) else " تک"
        return f"{a} {'بجے ' if full else ''}سے {half}{b}{' بجے' if full_too else ''}{until}"

    def ratio(self, m: re.Match[str]) -> str | None:
        a, b = int(m[1]), int(m[2])
        said = self.count(a), self.count(b)
        if VERSE.search(ahead(m.string, m.start())):
            return " آیت ".join(said)
        if " " in m[0]:
            return None
        return (" نسبت " if min(a, b) <= 10 or a + b == 100 else "، ").join(said)

    # Ordinals and names.

    def ordinal(self, m: re.Match[str]) -> str:
        n, kind = int(m[1]), {"وا": 0, "وی": 1, "وے": 2, "وو": 3}.get(m[2][:2], 1)
        if n in ORDINAL_STEMS:
            if kind == 1 and not FEMALE_ORDER.match(m.string, m.end()):
                kind = 2
            return ORDINAL_STEMS[n] + "ایے"[kind] if kind < 3 else f"{ORDINAL_STEMS[n]}وں"
        return ("نو" if n == 9 else f"{self.count(n)}و") + ("اں", "یں", "یں", "وں")[kind]

    def short_ordinal(self, m: re.Match[str]) -> str:
        return ORDINAL_STEMS[int(m[1] or m[2] or m[3] or m[4])] + m[5]

    def english_ordinal(self, m: re.Match[str]) -> str:
        n = int(m[1])
        if re.compile(rf"\s?(?:{MONTH}|{ENGLISH_MONTH})").match(m.string, m.end()):
            return self.day(n)
        if 0 < n <= 10 and re.compile(r"\s?(?:فلور|ائیر|ایئر|سمسٹر|ڈوز|ڈویژن|[A-Za-z])").match(m.string, m.end()):
            return ENGLISH_ORDINALS[n]
        if n in ORDINAL_STEMS:
            return ORDINAL_STEMS[n] + ("ی" if FEMALE_ORDER.match(m.string, m.end()) else "ے")
        return "نویں" if n == 9 else f"{self.count(n)}ویں"

    def blood(self, m: re.Match[str]) -> str:
        return self.letters(m[1]) + (" پازیٹو" if m[2] == "+" else " نیگیٹو")

    def motorway(self, m: re.Match[str]) -> str | None:
        """For example "ایم 2" is the road only near the word: "ایم کیو ایم 5 نشستیں" are five seats."""
        near = ahead(m.string, m.start()) + m.string[m.end() : m.end() + 40]
        return f"ایم {self.english(int(m[2]))}" if re.search(r"موٹر ?وے", near) else None

    def sharp(self, m: re.Match[str]) -> str | None:
        """For example "4K" beside a word about pictures; anywhere else it may be 4000."""
        near = ahead(m.string, m.start()) + m.string[m.end() : m.end() + 40]
        return f"{self.english(int(m[1]))} کے" if PICTURE.search(near) else None

    def sector(self, m: re.Match[str]) -> str | None:
        """For example "جی-11", but the seat "پی کے-7" has more than one letter."""
        if re.search(rf"(?<!\w)(?:{words(LETTERS.values())}) $", ahead(m.string, m.start())):
            return None
        return f"{m[1]} {self.english(int(m[2]))}"

    def name(self, m: re.Match[str]) -> str | None:
        """For example "F-8", "NA-120", "LEA-1234", "COVID-19", "A4"."""
        word, digits, tail = m[1], m[2], m[3]
        if word in MONEY:
            return None
        name = "کووڈ" if word.upper() == "COVID" else self.letters(word)
        if len(digits) == 4 and "-" not in m[0] and digits[:2] in {"19", "20"}:
            said = self.year(digits)
        elif len(digits) > 3 or digits[0] == "0":
            said = self.spell(digits)
        elif (
            len(digits) == 3 or name == "کووڈ" or word in {"NA", "PP", "PS", "PB", "PK", "JF"} or word + digits == "F16"
        ):
            said = self.count(int(digits))
        else:
            said = self.english(int(digits))
        return f"{name} {said} {self.letters(tail)}".strip()

    # Amounts.

    def total(self, m: re.Match[str]) -> str:
        """For example "2+2=4", "5×4=20", "10-3=7"."""
        parts = re.findall(rf"{NUM}|[-+–−×x*÷/=?]", m[0])
        return " ".join(self.value(part) if part[0].isdecimal() else SUM_SIGNS[part] for part in parts).strip()

    def scale(self, m: re.Match[str]) -> str:
        return SCALES[m["latin"]] if m["latin"] else m["big"] or ""

    def scaled(self, m: re.Match[str]) -> str:
        scale = self.scale(m)
        return f"{self.between(m['a'], m['b'], scale) if m['a'] else self.value(m['b'], scale)} {scale}"

    def money(self, m: re.Match[str]) -> str:
        a, b, unit = m["a"], m["b"], m["unit"]
        name = MONEY.get(unit, unit)
        scale = "ملین" if "m" in m.groupdict() and m["m"] else self.scale(m)
        if name in RUPEES and not scale and not a:
            if (parts := re.fullmatch(r"([\d,]+)\.(\d\d)", b)) and int(parts[2]):
                return f"{self.value(parts[1])} روپے {self.count(int(parts[2]))} پیسے"
            if b == "1":
                return "ایک روپیہ"
        after = scale or name
        return " ".join(filter(None, (self.between(a, b, after) if a else self.value(b, after), scale, name)))

    def measure(self, m: re.Match[str]) -> str | None:
        a, b, unit = m[1], m[2], m[3]
        before = m.string[max(0, m.start() - 200) : m.start()]
        # The quote closes one that was opened before: "کووڈ 19".
        if (unit == '"' and re.search(r'(?:^|[\s(])"(?=\S)[^"]*$', before)) or (
            unit == "”" and before.rfind("“") > before.rfind("”")
        ):
            return None
        if unit == "in" and re.compile(r"\s?[A-Za-z\d]").match(m.string, m.end()):
            return None
        return f"{self.between(a, b, unit) if a else self.value(b, unit)} {UNITS[unit]}"

    def part(self, m: re.Match[str], whole: str | None, a: int, b: int) -> str | None:
        """Halves, quarters and thirds, alone or after a whole number."""
        if whole:
            n = int(whole)
            quarters = {(1, 2): self.half(n), (3, 4): f"پونے {self.count(n + 1)}"}
            quarters[1, 4] = "سوا" if n == 1 else f"سوا {self.count(n)}"
            return quarters.get((a, b))
        if (a, b) == (1, 2):
            after = m.string[m.end() : m.end() + 20]
            return "آدھی" if FEMALE.match(after) else "آدھے" if re.match(r"\s?گھنٹے", after) else "آدھا"
        if (a, b) in GLYPHS.values():
            return f"{self.count(a)} {'چوتھائی' if b == 4 else 'تہائی'}"
        return None

    # Two numbers.

    def slash(self, m: re.Match[str]) -> str | None:
        a, b = m[1], m[2]
        x, y = int(a), int(b)
        before, after = ahead(m.string, m.start()), m.string[m.end() : m.end() + 40]
        if said := {("24", "7"): "چوبیس گھنٹے ساتوں دن", ("9", "11"): "نائن الیون", ("26", "11"): "چھبیس گیارہ"}.get(
            (a, b)
        ):
            return said
        if 1900 < x < 2100 and len(b) == 2 and (x + 1) % 100 == y:
            return f"{self.year(a)} {self.count(y)}"
        if len(b) == 4 and 1900 < y < 2100 and 0 < x < 13 and not re.search(r"نمبر\s?:?$", before):
            return f"{MONTHS[x - 1]} {self.year(b)}"
        if x > 20 and y <= 10 and CRICKET.search(before + after):
            return f"{self.count(y)} وکٹوں پر {self.whole(a)}"
        if MARKED.match(after) or MARKS.search(before) or (y in {5, 10} and x <= y and FILM.search(before + after)):
            return f"{self.whole(b)} میں سے {self.whole(a)}"
        if 0 < x < 32 and 0 < y < 13 and (DAY_WORD.search(before) or re.match(r"\s?(?:کو|تک|سے پہلے)(?!\w)", after)):
            return self.date(a, b)
        if x <= 30 and CITED.search(before):
            return f"جلد {self.count(x)} صفحہ {self.count(y)}"
        if x <= 114 and VERSE.search(before):
            return f"{self.count(x)} آیت {self.count(y)}"
        if y == x + 1 and LAW.search(before):
            return f"{self.count(x)} {self.count(y)}"
        return f"{self.whole(a)} بٹا {self.whole(b)}"

    def range(self, m: re.Match[str]) -> str:
        """For example "10-15" without a unit after it."""
        a, b = m[1], m[2]
        after = m.string[m.end() : m.end() + 45]
        if len(a) == 4 and len(b) == 2 and a.isdecimal() and (int(a) + 1) % 100 == int(b):
            return f"{self.year(a)} {self.count(int(b))}"
        if a.isdecimal() and b.isdecimal() and int(a) < 30 and int(b) < 30:
            near = m.string[max(0, m.start() - 45) : m.end() + 45]
            if SCORES.search(near) and re.match(r"\s?(?:سے|کی|کا|اور|رہا)(?!\w)|\s?$|[۔.،]", after):
                return f"{self.count(int(a))} {self.count(int(b))}"
        if any(len(n) > 1 and n[0] == "0" and n.isdecimal() for n in (a, b)):
            return self.groups(m[0])
        return self.between(a, b, after)

    def listed(self, m: re.Match[str]) -> str:
        """For example "5,10,15"; "3،4 بار" is "تین چار بار"."""
        numbers = [int(number) for number in re.split("[,،]", m[0])]
        near = len(numbers) == 2 and numbers[1] == numbers[0] + 1
        return (" " if near else "، ").join(map(self.count, numbers))

    def lens(self, m: re.Match[str]) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(ahead(m.string, m.start())):
            return None
        return ("پلس " if "+" in (m[1], m[4]) else "منفی ") + self.value(m[2] or m[3])
