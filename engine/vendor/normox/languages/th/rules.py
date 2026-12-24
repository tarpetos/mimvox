"""Thai: nothing bends and words have no spaces between them, so the words around a number tell how it is said."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import Found, ahead, quoted
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

    Match = re.Match[str]

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, PER, SHORT, FULL, CURRENCY = (DATA[name] for name in ("units", "per", "short", "full", "currency"))
# Letters, vowels and marks of a word, without digits, "ฯ" and "ๆ".
T = "ก-ฮะ-ฺเ-๎"
S = "[ \u200b]?"
MONTHS, MONTH_SHORTS = DATA["months"], DATA["month_shorts"]
POLICE = {"ป": "ป้องกันปราบปราม", "สส": "สืบสวน", "จร": "จราจร"}
DAYS = {
    "จ": "จันทร์", "อ": "อังคาร", "พ": "พุธ", "พฤ": "พฤหัสบดี", "ศ": "ศุกร์", "ส": "เสาร์", "อา": "อาทิตย์",
}  # fmt: skip
SPELLED, LATIN = DATA["letters"], DATA["latin"]
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
ROMAN = {"I": 1, "V": 5, "X": 10}


def longest_first(words: Iterable[str]) -> list[str]:
    return sorted(words, key=len, reverse=True)


def either(words: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in longest_first(words)) + ")"


def behind(words: str, then: str = "") -> str:
    """One of the words right before a place. A look-behind of the re module has one width.

    `then` is what the place starts with. It is tried first, since many look-behinds at every letter are slow.
    """
    return (f"(?={then})" if then else "") + "(?:" + "|".join(f"(?<={word})" for word in words.split("|")) + ")"


def unit(words: Iterable[str]) -> str:
    """Units. One in letters without a full stop must not run on into a word: "5 ชมพู"."""
    out = []
    for word in longest_first(words):
        after = ""
        if word == "W":
            # "2411 W. Sahara" is a street in the west.
            after = r"(?![A-Za-z\d]|\. )"
        elif re.match("[A-Za-z]", word):
            after = r"(?![A-Za-z\d])"
        elif word[-1] == ".":
            after = r"(?![ก-ฮ]\.|\d)"
        elif word in {"ซม", "มม", "กม", "กก", "มล"}:
            # "9ซมสีดำ": of the words that may follow, these begin no other word with the unit.
            after = f"(?!(?!สี|กว้าง|ยาว|สูง|ลึก|หนา|ต่อ|ครับ|ค่ะ|จาก|และ|ขึ้นไป)[{T}.])"
        elif len(word) < 4 and word != "บาท" and re.search(f"[{T}]$", word):
            after = f"(?![{T}.])"
        out.append(re.escape(word) + after)
    return "(?:" + "|".join(out) + ")"


NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)"
START = r"(?<![\d.,/:-])(?<!\d )"
UNIT = unit(UNITS)
# What people count, after a number that would be a code or a year without it.
COUNTED, MORE_COUNTED = "|".join(DATA["counted"]), "|".join(DATA["more_counted"])
BIG = "ล้านล้าน|หมื่นล้าน|แสนล้าน|พันล้าน|ร้อยล้าน|สิบล้าน|ล้าน|แสน|หมื่น|พัน"
AMOUNT = f"{UNIT}|{COUNTED}|{BIG}"
PER_WORD = "|".join(DATA["per_words"])
SHORT_PER = unit({*(word for word in UNITS if len(word) > 1 or word in "gmlL"), *PER})
# "บาท/ผู้ใหญ่ 100 บาท" is a list of prices, so no number may follow a word that is not known to be a measure.
SLASH = rf"(?P<slash> ?/ ?(?:(?P<per>{SHORT_PER})|(?=(?:1 ?)?(?:{PER_WORD}|[{T}]++(?! ?\d)))))"
TAIL = rf"(?:(?P<gap>{S})(?P<unit>{UNIT}){SLASH}?|(?P<bare> ?/ ?(?=(?:1 ?)?(?:{PER_WORD}|ชม\.|กก\.|ตร\.))))?"

DOTTED = {f"{short}.": n for n, short in enumerate(MONTH_SHORTS)}
HALF_DOTTED = {short: n for n, short in enumerate(MONTH_SHORTS)}
UNDOTTED = {short.replace(".", "") + dot: n for n, short in enumerate(MONTH_SHORTS) for dot in (".", "")}
MONTH_AT = {**DOTTED, **HALF_DOTTED, **UNDOTTED, **{month: n for n, month in enumerate(MONTHS)}}
SHORT_MONTH = (
    rf"(?:{either(DOTTED)}(?![ก-ฮ]\.)|{either(HALF_DOTTED)}(?![{T}.])"
    rf"|{either(UNDOTTED)}(?:(?<=\.)|(?![{T}.])))"
)
MONTH = f"(?:{SHORT_MONTH}|{either(MONTHS)})"
# Where a month may stand: one with both full stops anywhere, one without them only next to a number or another month.
MONTH_PLACE = (
    rf"(?:(?<![ก-ฮ]\.){either(DOTTED)}(?![ก-ฮ]\.)|{either(UNDOTTED)}(?= ?[-–] ?{SHORT_MONTH})"
    rf"|(?<![{T}.]){either(HALF_DOTTED)}(?![{T}.])|{either(MONTHS)}"
    rf"|{behind('[0-9]|[0-9] |[-–]|[-–] |เดือน')}{SHORT_MONTH})"
)
YEAR = r"(\d{4}|\d\d)"

# A short form may be glued to the word before it only when that is a small word, and to another short form.
FREE = rf"(?:(?<![{T}.])|(?<=[ก-ฮ][ก-ฮ]\.)|(?<=[ก-ฮ]\.[ก-ฮ]\.)|{behind('|'.join(DATA['small_words']))})"


def free(then: str) -> str:
    """Where a short form that starts with `then` may stand."""
    return f"(?={then}){FREE}"


MANY_DOTS = [short for short in SHORT if short.count(".") > 1 and short[-1] == "."]
ONE_DOT = [short for short in SHORT if short.count(".") == 1 and short[-1] == "."]
NO_LAST_DOT = [short for short in SHORT if short[-1] != "."]
SHORT_FORM = (
    rf"(?=[ก-ฮ]{{1,5}}[./]|โ)(?:(?<![ก-ฮ]\.)(?<![ก-ฮ]){either(MANY_DOTS)}(?![ก-ฮ]\.)|{FREE}(?:{either(MANY_DOTS)}(?![ก-ฮ]\.)|{either(ONE_DOT)})"
    rf"|{FREE}{either(NO_LAST_DOT)}(?![{T}.])"
    rf"|{behind('แพทย์|าจารย์|อกเตอร์')}(?:ดร|นพ|พญ)\.)"
)
# Words of bare consonants that may stand before a full stop.

CALLED = "สายด่วน[^\\s\\d]*|โทร|โทรศัพท์|เบอร์|ฉุกเฉิน|ติดต่อ|ฮอตไลน์|[Hh]otline|[Cc]all|[Tt]el|แจ้ง|กด|ไปรษณีย์"
CODED = (
    "พาส(?:เวิร์ด)?|[Pp]ass(?:word)?|ตัวท้าย|รหัส(?:ไปรษณีย์|ผ่าน)?|(?<![A-Za-z])(?:OTP|otp|PIN|pin)|เลขบัญชี|บัญชี|บช\\.|บ/ช|พร้อมเพย์|พร้อมเพ|เลขพัสดุ|เลขบัตร|บัตรประชาชน"
    "|เลขประจำตัว[^\\d ]*|(?<!ลง)(?<!จด)(?<!ด)ทะเบียน|ออเดอร์|[Oo]rder|คำสั่งซื้อ|เลขท้าย|ตัวล่าง|ตัวบน|เลขเด็ด|เลขล็อตเตอรี่"
    "|เลขที่ใบ[^\\d ]*|ไฟลท์"
    "|เที่ยวบิน(?:ที่)?|รถวิทยุ|วิทยุสื่อสาร"
)
# No code follows these: "ออเดอร์กว่า 100", "บัญชีปี 2565".
NO_CODE = "ปี|วันที่|พ\\.ศ|ค\\.ศ|จำนวน|กว่า|ประมาณ|ขั้นต่ำ|ถึง|เพียง|แค่|ละ|รวม|มี|อีก|ทั้ง|เมื่อ|ครบ|รับ|สูงสุด|เกิน|เดือน"
# A length of time, not a time of the day.
LASTED = "ยาว|ระยะเวลา|สถิติ|เวลารวม"
MEASURED = "|".join(DATA["measured"])
TESTED, PRAISED, PLAYED, GAMBLING, TIMED, THREE_DIGITS = (
    "|".join(DATA[name]) for name in ("tested", "praised", "played", "gambling", "timed", "three_digits")
)
NUMBERED = (
    f"เลขที่|บ้าน|ซอย|ซ\\.|หมู่|หมู่ที่|ห้อง|ห้องเรียน|ครั้งที่|ฉบับที่|ที่อยู่|ภาคเรียน|ภาคเรียนที่|เทอม|คดี|ม\\.\\d|ชั้น|แปลง|ถนน[{T}]*|ลาดพร้าว|สุขุมวิท|รามคำแหง"
    "|พหลโยธิน|เพชรเกษม|ตอน|ตอนที่|บทที่|ตอน ?EP\\.?|EP\\.?|[Pp]art|PART|มาตรา|ข้อ|งวดที่|รุ่นที่"
)
SPORT = (
    "ชนะ|แพ้|เสมอ|สกอร์|ผลบอล|พ่าย|ถล่ม|เฉือน|สกอ|(?<!แนะ)(?<!ผู้)นำ"
    "|ตามหลัง|จบ(?:เกม|ที่|ด้วย|ลง|ครึ่ง)|เซต|ประตู|ปราชัย|บุก|เปิดบ้าน|ทุบ|เชือด|แซง|ครึ่งแรก|เจ๊า"
)
# Counted places: "เกมที่ 2-3", "ไทยลีก 1-2" are no scores.
PLACED = "|".join(DATA["placed"])
SCREEN = "วิ่ง|ทอง|จอ|ทีวี|กล้อง|ระยะ|วิดีโอ|วีดีโอ|คมชัด|ความละเอียด|หนัง|ภาพ|[Uu]ltra|UHD"
CLOCK = r"(?:[01]?\d|2[0-4])[.:][0-5]\d(?!\d|[.,:]\d)"
HOURS = rf"(?:\.?{S}(?:น\.(?![{T}]\.)|น(?![{T}.])|นาฬิกา))"
WEEKDAY = "(?:จันทร์|อังคาร|พุธ|พฤหัส(?:บดี)?|ศุกร์|เสาร์|อาทิตย์)"
PLACE_NAMES = either(DATA["provinces"])
KEPT = (
    r"(?<![A-Za-z\d.-])(?=[\d-]*[A-Za-z])[A-Za-z\d][A-Za-z\d-]*(?:\.[A-Za-z\d-]+)*"
    r"\.(?i:com|net|org|co|th|io|me|ly|gl|info|bet|club|tv|app|biz|xyz|online|site|vip|cc|asia|shop|news)(?![A-Za-z\d.-]|\.[A-Za-z])(?:/[^\s\u0e00-\u0e7f]*)?"
    r"|@[\w.-]*[A-Za-z][\w.-]*"
    r"|(?:(?<=ไลน์ )(?<!ออนไลน์ )|(?<=[Ii][Dd][: ])|(?<=[Ii][Dd]: )|(?<=[Ll]ine: ))[A-Za-z][A-Za-z\d_.-]+"
)


def before(found: Match, words: str, reach: int = 25) -> bool:
    """Whether one of the words stands ahead of a place, with no number in between."""
    return bool(re.search(rf"(?:{words})[^\d\n]{{0,{reach}}}$", ahead(found.string, found.start())))


def close(found: Match, words: str) -> bool:
    return bool(re.search(f"(?:{words})[ :.]*$", ahead(found.string, found.start())))


def after(found: Match, words: str, group: str | int = 0) -> bool:
    return bool(re.compile(f"{S}(?:{words})").match(found.string, found.end(group)))


def is_year(number: str) -> bool:
    return len(number) == 4 and (1900 <= int(number) <= 2100 or 2400 <= int(number) <= 2600)


def spell(letters: str) -> str:
    """The names of consonants: "กกต." is "กอกอตอ"."""
    return "".join(SPELLED.get(letter, f"{letter}อ") for letter in letters if letter != ".")


LAUGHED = "ได้|เลย|ว่ะ|วะ|จัง|นะ|มาก|ตลก|ขำ|ครับ|คับ|ครัช|ค่ะ|คะ|ค่า|ค้าบ|อ่ะ|อะ|จ้า|จ้ะ|แล้ว|แหละ|ล่ะ|เนอะ|ครับ |ค่ะ |มาก |เลย "


class Rules(Steps):
    spaced = False
    signs: ClassVar[dict[int, str]] = {0x0E50 + n: str(n) for n in range(10)} | {ord("％"): "%"}

    def steps(self) -> Iterable[Step]:
        yield KEPT, lambda m: m[0]
        # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
        yield (
            r"(?<![A-Za-z\d])(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?![A-Za-z\d])",
            lambda m: re.sub(r"\d+", lambda run: f" {self.digits(run[0])} ", m[0]).strip(),
        )
        yield from self.dates()
        yield from self.codes()
        yield from self.times()
        yield from self.months()
        yield from self.labels()
        yield from self.money()
        yield from self.pairs()
        yield from self.numbers()
        yield from self.shorts()

    def prepare(self, text: str) -> str:
        # The shared code does this for one word for "&", and Thai has a second one between Latin names.
        return re.sub(r"(?<! ) * (และ|แอนด์)  +", r" \1 ", super().prepare(text))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Addresses are taken only so that nobody looks inside them, and get no space before them."""
        return super().joined(text, [place for place in places if place.said != text[place.start : place.end]])

    # Numbers

    def card(self, number: int | str) -> str:
        """A count. Unicode has "หนึ่งร้อยหนึ่ง", and the one after a higher place is "เอ็ด"."""
        return (
            re.sub("(?<=[ยน])หนึ่ง(?=ล้าน|$)", "เอ็ด", self.count(int(number)))
            if int(number) > 10
            else self.count(int(number))
        )

    def digits(self, text: str) -> str:
        return "".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def num(self, text: str) -> str:
        whole, _, part = text.replace(",", "").partition(".")
        if part in {"00", "000"} and "," in text:
            part = ""
        by_digit = (len(whole) > 1 and whole[0] == "0") or len(whole) > 15
        return (self.digits(whole) if by_digit else self.card(whole)) + (f"จุด{self.digits(part)}" if part else "")

    def groups(self, text: str) -> str:
        """A telephone number or an account: said digit by digit, in the groups that stand there."""
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and parts[0][0] == "0" and len(parts[0]) in {9, 10}:
            area = len(parts[0]) - 7
            parts = [parts[0][:area], parts[0][area : area + 3], parts[0][area + 3 :]]
        elif len(parts) == 1 and parts[0].startswith("66") and len(parts[0]) == 11:
            parts = [parts[0][:2], parts[0][2:4], parts[0][4:7], parts[0][7:]]
        elif parts[0][0] == "0" and len(parts) == 2 and len(parts[1]) == 7:
            parts = [parts[0], parts[1][:3], parts[1][3:]]
        return " ".join(self.digits(part) for part in parts)

    def year(self, text: str) -> str:
        return self.digits(text) if len(text) == 2 else self.card(text)

    def part(self, text: str) -> str:
        """One side of "123/45": long ones digit by digit, years and short ones as counts."""
        by_digit = len(text) == 3 or len(text) > 4 or (text[0] == "0" and len(text) > 1)
        return self.digits(text) if by_digit else self.num(text)

    def tail(self, found: Match) -> str:
        """The unit after a number, and what it is counted by: "กก./วัน"."""
        if found["bare"]:
            return "ต่อ"
        if not found["unit"]:
            return ""
        word = UNITS[found["unit"]]
        if found["unit"] in {'"', "”"} and self._is_quote(found):
            word = found["unit"]
        if found["unit"] == "ล." and before(found, "ราคา|บ้าน|ขาย|ที่ดิน|คอนโด|งบ|เงิน|กำไร|ยอด"):
            word = "ล้าน"
        return found["gap"] + word + self.per(found)

    @staticmethod
    def per(found: Match) -> str:
        if not found["slash"]:
            return ""
        return "ต่อ" + (PER.get(found["per"]) or UNITS[found["per"]] if found["per"] else "")

    def amount(self, found: Match) -> Said:
        number, name = found["n"], found["unit"]
        if name and UNITS[name] == "บาท" and re.search(r"\.\d\d$", number) and not self._is_rate(found):
            whole, satang = number.split(".")
            said = f"{self.num(whole)}บาท" if int(whole.replace(",", "")) or not int(satang) else ""
            return said + (f"{self.card(satang)}สตางค์" if int(satang) else "") + self.per(found)
        if re.fullmatch(r"\d{7,}", number) and not number.endswith("000") and not name and not after(found, AMOUNT):
            return self.digits(number) + self.tail(found)
        return self.num(number) + self.tail(found)

    @staticmethod
    def _is_quote(found: Match) -> bool:
        """Whether the sign after a number closes a quote opened before, or opens one, and is no inch."""
        text = found.string[max(0, found.start() - 300) : found.start()].rpartition("\n")[2]
        if is_year(found.groupdict().get("n") or ""):
            return True
        if found["unit"] == "”":
            return text.rfind("“") > text.rfind("”")
        opens = re.compile(rf'[{T}A-Za-z][^"\n]{{0,300}}(?<!\d)"').match(found.string, found.end("unit"))
        return quoted(text) or bool(opens)

    @staticmethod
    def _is_rate(found: Match) -> bool:
        foreign = "ดอลลาร์|เหรียญ|ยูโร|เยน|หยวน|ปอนด์"
        return after(found, f"(?:ต่อ ?(?:1 ?|หนึ่ง)?)?(?:{foreign})") or before(found, "อ่อนค่า|แข็งค่า|ค่าเงิน|แลกเปลี่ยน", 40)

    # Dates

    def date(self, day: str, month: str, year: str | None = None) -> str | None:
        if int(month) > 12 >= int(day) and year and len(year) == 4:
            day, month = month, day
        if not (1 <= int(day) <= 31 and 1 <= int(month) <= 12):
            return None
        return self.card(day) + MONTHS[int(month) - 1] + (self.year(year) if year else "")

    def full_date(self, found: Match) -> Said:
        # "1.2.10" is the number of a chapter or a version, unless the year looks like one of our time.
        if found[2] != "/" and len(found[4]) == 2 and not 40 <= int(found[4]) <= 75:
            return None
        return self.date(found[1], found[3], found[4])

    def two_dates(self, found: Match) -> Said:
        first, second = self.date(found[1], found[2]), self.date(found[3], found[4], found[5])
        return f"{first}ถึง{second}" if first and second else None

    def days_of_month(self, found: Match) -> Said:
        last = self.date(found[2], found[3], found[4])
        return f"{self.card(found[1])}ถึง{last}" if last else None

    def dates(self) -> Iterable[Step]:
        end = r"(?![\d/]|[.-]\d)"
        # Land is measured in rai, ngan and square wa: "1-2-50 ไร่".
        yield (
            START + r"(\d+)-(\d)-(\d+(?:\.\d+)?) ?ไร่",
            lambda m: f"{self.card(m[1])}ไร่{self.card(m[2])}งาน{self.num(m[3])}ตารางวา",
        )
        yield (
            rf"(?<![\d.,/])(\d{{1,2}})\.\1(?![\d.])(?!{S}(?:{AMOUNT}))",
            lambda m: self.card(m[1]) * 2 if before(m, "โปร|วันที่|แคมเปญ|เซล|[Ss]hopee|[Ll]azada|[Ss]ale", 15) else None,
        )
        yield rf"(?<![\d{T}/-])([12]\d{{3}})([/-])(\d\d)\2(\d\d)(?!\d)", lambda m: self.date(m[4], m[3], m[1])
        yield START + r"(\d{1,2}) ?(/) ?(\d{1,2}) ?/ ?(\d{4})(?=\d\d/\d\d/)", self.full_date
        yield r"(?<=\d/\d{4})(\d{1,2})(/)(\d{1,2})/(\d{4})(?!\d)", self.full_date
        yield rf"(?<![\d.,/-])(?<!\d:)(\d{{1,2}}) ?([/.-]) ?(\d{{1,2}}) ?\2 ?{YEAR}{end}", self.full_date
        # "วันที่ 5-7" are three days, "วันที่ 27-12" is one.
        yield (
            rf"(?<=วันที่ )(\d{{1,2}})([.-])(\d{{1,2}})(?![\d/]|[.-]\d| ?{MONTH})(?!{S}(?:{AMOUNT}|น\.))",
            lambda m: self.date(m[1], m[3]) if m[2] == "." or int(m[1]) > int(m[3]) else None,
        )
        yield r"(?<=วันที่ )(\d\d?) ?/ ?(\d\d?)(?! ?[\d/])", lambda m: self.date(m[1], m[2])
        yield START + rf"(\d{{1,2}})/(\d{{1,2}}) ?[-–] ?(\d{{1,2}})/(\d{{1,2}})(?:/{YEAR})?(?![\d/])", self.two_dates
        yield START + rf"(\d{{1,2}})[-–](\d{{1,2}})/(\d{{1,2}})(?:/{YEAR})?(?![\d/])", self.days_of_month

    # Telephone numbers, accounts and codes

    def phone(self, found: Match) -> Said:
        main, last = found["main"], found["last"]
        if len(re.sub(r"\D", "", main)) not in {9, 10} or re.fullmatch(r"0\.\d+", main):
            return None
        return self.groups(main) + (f"ถึง{self.digits(last)}" if last else "")

    def dialled(self, found: Match) -> str:
        """A code of a telephone network: "*131#", "*137*1#"."""
        first = "ดอกจัน" if found[0][0] == "*" else "สี่เหลี่ยม"
        return f"{first} {' ดอกจัน '.join(self.digits(part) for part in found[1].split('*'))} สี่เหลี่ยม"

    def code(self, found: Match) -> Said:
        gap = re.search(rf"(?:{CODED})([^\d\n]{{0,14}})$", ahead(found.string, found.start()))
        if not gap or re.search(NO_CODE, gap[1]) or after(found, f"{AMOUNT}|วินาที|นาที"):
            return None
        return self.groups(found[0])

    def hotline(self, found: Match) -> Said:
        called = re.search(rf"(?:{CALLED})([^\d\n]{{0,8}}|.{{0,30}}(?:หรือ|,) ?)$", ahead(found.string, found.start()))
        if not called or re.search(NO_CODE, called[1]) or after(found, AMOUNT):
            return None
        return self.digits(found[0])

    def product(self, found: Match) -> Said:
        """The numbers of "INV-6912-045" and "A12-345"."""
        if after(found, UNIT):
            return None
        parts = found[0].strip("-").split("-")
        return " ".join(self.num(part) if len(part) < 3 else self.digits(part) for part in parts)

    def postcode(self, found: Match) -> Said:
        english = r"(?i:(?:bangkok|province|district|changwat|chang ?wat|amphoe|buri|nonthaburi|chiang (?:mai|rai)"
        english += r"|phuket|thani|nakhon|samut|thailand|khet)(?: [A-Za-z]+){0,2}[, .]*)$"
        if re.search(english, ahead(found.string, found.start())) and not after(found, UNIT):
            return self.digits(found[0])
        place = rf"(?:(?:จ\.|จังหวัด|เขต|อ\.)[ {T}]{{0,25}}|{PLACE_NAMES}[ ,]*) ?$"
        is_place = re.search(place, ahead(found.string, found.start()))
        return self.digits(found[0]) if is_place and not after(found, AMOUNT) else None

    def codes(self) -> Iterable[Step]:
        yield (
            rf"(?<![\d{T}])(\d?)([ก-ฮ]{{2}})[ -](\d{{1,4}})(?![\d,.])",
            lambda m: (
                f"{self.num(m[1]) + ' ' if m[1] else ''}{m[2]} {self.digits(m[3])}"
                if before(m, "ทะเบียน|ป้าย", 20)
                else None
            ),
        )
        yield r"[*#](\d{1,16}(?:\*\d{1,16}){0,5})#(?!\d)", self.dialled
        yield r"(?<=กด)( ?)\*(\d+)(?![\d*#])", lambda m: f"{m[1]}ดอกจัน {self.digits(m[2])}"
        # The groups of a meeting or a bank card: "Meeting ID: 845 1234 5678".
        yield (
            r"(?<![\d.,/-])\d{3,4}(?: \d{3,4}){2,4}(?![\d,/-]|\.\d)",
            lambda m: self.groups(m[0]) if before(m, rf"{CODED}|\bID|[Mm]eeting|[Zz]oom|บัตร|ประชุม", 12) else None,
        )
        yield (
            r"\+ ?\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5}(?!\d|[.,]\d)",
            lambda m: f"บวก{self.groups(m[0])}" if 9 <= len(re.sub(r"\D", "", m[0])) <= 13 else None,
        )
        yield (
            (
                r"(?<![\d/-])(?<!(?<!\d{4}),)(?<!\d\.)\(?(?P<main>0\d{0,2}\)?[ .-]{0,3}\d{3,4}[ .-]{0,3}\d{3,4})"
                r"(?:(?:-| ?ถึง ?)(?P<last>\d{1,2}))?(?![\d/]|-\d)"
            ),
            self.phone,
        )
        yield (
            r"(?<=\d) ?(?:ต่อ|กด|[Ee]xt\.?) ?(\d{1,5})(?!\d)",
            lambda m: (
                f" ต่อ {self.digits(m[1])}" if re.search(r"(?<!\d)0[\d .-]{8,14}$", ahead(m.string, m.start())) else None
            ),
        )
        yield r"(?<![\d.,/])1[4-9]00[ -]\d{3}[ -]?\d{3}(?!\d)", lambda m: self.groups(m[0])
        yield r"(?<![\d.,/-])(?:\d{3}-\d-\d{5}-\d|\d-\d{4}-\d{5}-\d\d-\d)(?!\d)", lambda m: self.groups(m[0])
        yield rf"{behind('[A-Za-z]|[A-Za-z]-')}\d+(?:-\d{{2,}})+(?![\d.,/])", self.product
        yield r"(?<![\d.,/-])\d{2,}(?:-\d+)*(?![\d,/:]|[.-]\d)", self.code
        yield rf"{behind('Boeing |Airbus |โบอิ้ง |แอร์บัส ')}\d{{3}}-\d{{3}}(?!\d)", lambda m: self.groups(m[0])
        yield r"(?<=[RG]TX )\d{4}", lambda m: self.digits(m[0])
        yield r"(?<![\d.,/A-Za-z-])1\d{2,3}(?![\d,/:-]|\.\d)", self.hotline
        yield (
            r"(?<![\d.,/-])\d{3}(?![\d,/+-]|\.\d)",
            lambda m: self.digits(m[0]) if close(m, THREE_DIGITS) and not after(m, AMOUNT) else None,
        )
        yield (
            r"(?:(?<=ห้อง)|(?<=ห้องเลขที่)|(?<=ห้องพัก)|(?<=ห้อง )|(?<=ห้องเลขที่ )|(?<=ห้องพัก ))\d{3,4}(?![\d,/-]|\.\d)",
            lambda m: None if after(m, AMOUNT) or m[0].endswith("00") else self.digits(m[0]),
        )
        yield r"(?<=มาตรา) ?112(?![\d/])", lambda m: self.digits(m[0])
        yield r"(?<![\d.,/-])[1-9]\d{4}(?![\d,./])", self.postcode
        yield r"(?<![\d.,/A-Za-z-])555+(?:\++|(?![\d,.%/-]))", self.laugh
        yield (
            rf"{behind(LAUGHED, '55')}55(?=[\s”\"')]|$)",
            lambda m: None if after(m, f'(?![”"])(?:{AMOUNT}|{MORE_COUNTED})') else "ฮ่าฮ่า",
        )
        yield r"(?<!\d)7[- ]?(?i:eleven)", lambda _: "เซเว่นอีเลฟเว่น"
        yield r"(?<![\d.,/:A-Za-z-])\d{2,4}(?![\d,/:%-]|\.\d)", self.brand
        yield (
            rf"(?<![A-Za-z\d])([{''.join(LATIN)}])[2２]([{''.join(LATIN)}])(?![A-Za-z\d])",
            lambda m: f"{LATIN[m[1]]}ทู{LATIN[m[2]]}",
        )
        yield (
            r"(?<![A-Za-z\d])[fF]/(\d\d?(?:\.\d)?)(?:-(\d\d?(?:\.\d)?))?(L?)(?![A-Za-z\d/]|\.\d)",
            lambda m: f"เอฟ{self.num(m[1])}{f'ถึง{self.num(m[2])}' if m[2] else ''}{'แอล' if m[3] else ''}",
        )

    def brand(self, found: Match) -> Said:
        """The number of a site or a game is a name: "คาสิโน 1688", "918kiss"."""
        number, text = found[0], ahead(found.string, found.start())
        letters = re.compile(r"[A-Za-z]{3,}|(?i: kiss|(?:up|xo)(?![A-Za-z]))").match(found.string, found.end())
        if letters and number[-1] != "0" and len(number) > 2 and not is_year(number) and not after(found, UNIT):
            return self.digits(number) + " " * (letters[0][0] != " ")
        if after(found, f"{AMOUNT}|{MORE_COUNTED}") or close(found, "ราคา|ละ|จ่าย|ฝาก|แจก|รับ|ถอน|โบนัส|เครดิต|ปี|ที่|กว่า"):
            return None
        # In an English sentence it is a count: "to take 777 acres".
        is_sentence = "168" not in number and re.compile(" [a-z]").match(found.string, found.end())
        after_name = re.search(r"(?<![A-Za-z])(?!(?i:room|page|only|total|over|part))[A-Za-z]{4,} ?$", text)
        if number in DATA["called"] and after_name and not is_sentence:
            return self.digits(number)
        is_named = re.search(r"(?i)(?:bet|slot|casino|ufa|lucky|joker|kiss|vip) ?$", text) and not is_year(number)
        is_known = number in DATA["brands"] and re.search(rf"(?:{GAMBLING})[^\n]{{0,60}}$", text)
        return self.digits(number) if (is_named and len(number) > 2) or is_known else None

    def laugh(self, found: Match) -> Said:
        counted = (
            "ราคา|ห้อง|เลข|เบอร์|รหัส|จำนวน|โทร|ซอย|ละ|ที่|เหลือ|กว่า|เว็บ|สล็อต|บอล|หวย|คาสิโน|บาคาร่า|ยูฟ่า|เบท|รุ่น|ยาว|กว้าง|สูง"
        )
        if after(found, AMOUNT) or close(found, counted):
            return None
        return "ฮ่า" * found[0].count("5")

    # Times

    def hour(self, hour: str, minute: str, second: str = "0") -> str:
        said = f"{self.card(hour)}นาฬิกา"
        said += f"{self.card(minute)}นาที" if int(minute) else ""
        return said + (f"{self.card(second)}วินาที" if int(second) else "")

    def half_day(self, found: Match) -> Said:
        """The time in "9:00am-3:35pm", by the clock of 24 hours."""
        hour = int(found[1])
        if hour > 12:
            return self.hour(found[1], found[2] or "0") if found[2] else None
        return self.hour(str(hour % 12 + 12 * (found[3] in "pP")), found[2] or "0")

    def clock(self, found: Match) -> Said:
        hour, minute = re.split("[.:]", found["t"])
        if not found["n"]:
            listed = re.compile(rf"(?: ?(?:,|/|และ|หรือ|กับ|ถึง|-) ?{CLOCK}){{1,4}}{HOURS}").match(
                found.string, found.end()
            )
            not_a_time = f"{AMOUNT}|{MORE_COUNTED}|ชม"
            if after(found, not_a_time) or before(found, "อัตราส่วน|สัดส่วน|สเกล"):
                return None
            is_now = after(found, "แล้ว") and int(hour) > 4 and not before(found, "เกรด|ราคา|หุ้น|หนัก|เหลือ|ค่า", 15)
            if "." in found["t"] and not listed and not ((close(found, TIMED) or is_now) and int(minute) % 5 == 0):
                return None
        if ":" in found["t"] and not found["n"] and before(found, LASTED, 12):
            return self.minutes(hour, minute)
        if close(found, "บ่าย") and int(hour) < 7:
            return f"{self.card(hour)}โมง" + (f"{self.card(minute)}นาที" if int(minute) else "")
        return self.hour(hour, minute)

    def minutes(self, minute: str, second: str) -> str:
        return f"{self.card(minute)}นาที" + (f"{self.card(second)}วินาที" if int(second) else "")

    def three_times(self, found: Match) -> str:
        said = self.hour(*found.groups())
        return said.replace("นาฬิกา", "ชั่วโมง") if before(found, LASTED, 12) else said

    def opening_hours(self, found: Match) -> Said:
        if not (found["n"] or ":" in found[0] or (re.search(r"\.[0-5]0", found["a"]) and not after(found, AMOUNT))):
            return None
        return f"{self.hour(*re.split('[.:]', found['a']))}ถึง{self.hour(*re.split('[.:]', found['t']))}"

    def times(self) -> Iterable[Step]:
        yield (
            r"(?<![\d.,/:])(?<!\d[ -])(\d{1,2})(?:[.:]([0-5]\d))? ?([aApP])(?:[mM]\b\.?|\.[mM]\.)(?![A-Za-z\d])",
            self.half_day,
        )
        yield r"(?<=[mM.]) ?[-–] ?(?=\d{1,2}(?:[.:][0-5]\d)? ?[aApP]\.?[mM])", lambda _: "ถึง"
        yield (
            START + r"(\d{1,2})[.:]([0-5]\d) ?(โมง(?:เช้า|เย็น)?|ทุ่ม)",
            lambda m: self.card(m[1]) + m[3] + (f"{self.card(m[2])}นาที" if int(m[2]) else ""),
        )
        yield START + rf"(?P<a>{CLOCK}){HOURS}?{S}(?:[-–—]|ถึง){S}(?P<t>{CLOCK})(?P<n>{HOURS})?", self.opening_hours
        yield r"(?<![\d.,/:])(\d{1,2}):([0-5]\d):([0-5]\d)(?![\d:])", self.three_times
        yield r"(?<=GMT|UTC) ?\+ ?0?(\d{1,2})(?::?00)?(?![\d:])", lambda m: f"บวก{self.card(m[1])}"
        # "1.30 ชม." is an hour and a half: nobody writes the last zero of a share.
        yield (
            START + rf"(\d{{1,2}})\.([1-5]0) ?(?:ชม\.?|ชั่วโมง)(?![{T}])",
            lambda m: f"{self.card(m[1])}ชั่วโมง{self.card(m[2])}นาที",
        )
        yield START + r"(\d{1,3}):([0-5]\d) ?นาที", lambda m: self.minutes(m[1], m[2])
        yield (
            START + rf"(\d{{1,2}}):([0-5]\d) ?(?:ชม\.?|ชั่วโมง)(?![{T}])",
            lambda m: f"{self.card(m[1])}ชั่วโมง{self.card(m[2])}นาที",
        )
        yield rf"(?<![\d.,/:])(?P<t>{CLOCK})(?P<n>{HOURS})?", self.clock
        yield (
            START + rf"(\d{{1,2}}){S}[-–]{S}(\d{{1,2}}){HOURS}",
            lambda m: f"{self.card(m[1])}ถึง{self.card(m[2])}นาฬิกา",
        )
        yield (
            rf"(?<![\d.,/:])(\d{{1,2}}){HOURS}",
            lambda m: self.card(m[1]) + ("นาฬิกา" if int(m[1]) < 25 else "นาที"),
        )
        yield START + r"\d+(?::\d+)+(?!\d)", lambda m: "ต่อ".join(self.num(part) for part in m[0].split(":"))

    # Days of the week, months and years

    def month(self, found: Match) -> Said:
        name, year = found["month"], found["year"]
        # The office of the civil service has the same letters as February.
        if name == "ก.พ." and close(found, "สำนักงาน|สอบ|เลขาธิการ|ข้าราชการ|ผ่าน|ภาค ก|ของ"):
            return spell(name)
        said, end = MONTHS[MONTH_AT[name]], found.end("month")
        if year and not (len(year) == 2 and after(found, AMOUNT, "year")):
            said, end = f"{said}{found['gap']}{self.year(year)}", found.end("year")
        to = re.compile(rf" ?[-–—] ?(?=(?:\d{{1,2}} ?)?{MONTH})").match(found.string, end)
        return (f"{said}ถึง", to.end()) if to else (said, end)

    def months(self) -> Iterable[Step]:
        short = "(จ|อ|พฤ|พ|ศ|ส|อา)"
        yield (
            rf"{free('[จอพศส]')}{short}\.? ?[-–—] ?{short}(?:\.|(?![{T}.]))",
            lambda m: f"{DAYS[m[1]]}ถึง{DAYS[m[2]]}",
        )
        yield rf"(?<![{T}.]){short}\. ?(?=\d{{1,2}} ?(?:{MONTH}|/))", lambda m: f"{DAYS[m[1]]} "
        yield rf"(?<=วัน){short}\.(?![ก-ฮ]\.)", lambda m: DAYS[m[1]]
        yield (
            rf"{behind('เสาร์|อาทิตย์|จันทร์|อังคาร|พุธ|พฤหัส|บดี|ศุกร์', '[ –—-]')} ?[-–—] ?(?=(วัน)?{WEEKDAY})",
            lambda m: "ถึง" if m[1] or not close(m, "เสาร์") else "",
        )
        yield (
            (
                rf"(?=[มกเพสตธ])(?P<month>{MONTH_PLACE})"
                rf"(?:(?P<gap>\s?)(?P<year>\d{{4}}|\d\d)(?!\d|[.,:/]\d|-\d+(?! ?{MONTH})))?"
            ),
            self.month,
        )
        yield rf"(?<![\d.,/:-])0([1-9])(?= ?{MONTH})", lambda m: self.card(m[1])
        yield (
            rf"{behind('ที่|ตอน|ข้อ|EP|Ep|ep', '[ .0]')}( ?\.? ?)0([1-9])(?![\d.,/:-])",
            lambda m: f"{m[1]}{self.card(m[2])}",
        )
        yield (
            r"(?<=ปี)( ?)(?:['’](\d\d)|(0\d|3[5-9]|[4-9]\d))(?![\d.,%/-])",
            lambda m: None if after(m, f"{AMOUNT}|ที่") else m[1] + self.digits(m[0]),
        )
        yield r"(?<=[ \d(]['’])\d\d(?![\d.,%/-])", lambda m: self.digits(m[0]) if before(m, "ปี", 10) else None

    # Classes, kings, chapters

    def grade(self, found: Match) -> Said:
        kind, number, to, room = found["kind"], found["n"], found["to"], found["room"]
        count = int(number)
        if kind == "ม" and count > 20:
            return f"มาตรา{self.digits(number) if number == '112' else self.card(number)}", found.end("n")
        # The class of a coach: "รถทัวร์ ป.1".
        if (
            kind == "ป"
            and count < 3
            and not room
            and (before(found, "ทัวร์|บขส|รถโดยสาร|ขนส่ง", 40) or close(found, "รถ"))
        ):
            return f"ปอ{self.card(number)}", found.end("n")
        head = {"ป": "ประถมศึกษาปีที่", "อ": "อนุบาล", "ม": "มัธยมศึกษาปีที่"}[kind]
        home = r"ต\.|ตำบล|บ้านเลขที่|หมู่บ้าน"
        address = r"ต\.|ตำบล|ซ\.|ถ\.|บ้าน|อ\.|แขวง"
        if kind == "ม" and (
            count > 6
            or (not room and re.search(r"\d ?$", ahead(found.string, found.start())))
            or after(found, address)
            or (not room and before(found, home, 20))
        ):
            head = "หมู่"
        return (
            head + self.card(number) + (f"ถึง{self.card(to)}" if to else "") + (f"ทับ{self.card(room)}" if room else "")
        )

    @staticmethod
    def roman(found: Match) -> list[int]:
        values = [ROMAN[sign] for sign in found["roman"]]
        return [-one if one < two else one for one, two in zip(values, [*values[1:], 0], strict=True)]

    def labels(self) -> Iterable[Step]:
        yield (
            (
                rf"{free('[ปมอ][.]')}(?<!\.)(?P<kind>[ปมอ])\. ?(?P<n>\d{{1,3}})(?!\d)"
                rf"(?: ?[-–] ?(?:(?P=kind)\. ?)?(?P<to>\d)(?!\d))?(?:/(?P<room>\d{{1,2}}))?(?![.\d]\d)"
            ),
            self.grade,
        )
        # Papers of land: "น.ส.3 ก.". And the letter of a house: "99/1ก".
        yield (
            rf"{free('น[.]ส')}น\.ส\. ?3(?: ?([กข])(?![{T}])\.?)?(?![\d.,]| ?คน)",
            lambda m: f"นอสอสาม{m[1] + 'อ' if m[1] else ''}",
        )
        yield rf"{behind('/[0-9]|/[0-9][0-9]|/[0-9][0-9][0-9]')}([กขค])(?![{T}.])", lambda m: f"{m[1]}อ"
        yield rf"(?<![{T}.])ร\. ?(\d\d?)(?!\d)", lambda m: f"รัชกาลที่{self.card(m[1])}"
        yield (
            (
                rf"{behind('ครั้งที่|บทที่|ภาค|ระยะ|เฟส|ชั้น', '[ XVI]')} ?"
                r"(?P<roman>(?=[XVI])X{0,3}(?:IX|IV|V?I{0,3}))(?![A-Za-z\d])"
            ),
            lambda m: self.card(sum(self.roman(m))),
        )
        yield (
            rf"{behind('ไตรมาส|ไตรมาสที่|ไตรมาส |ไตรมาสที่ |Q', '[1-4]/')}([1-4])/{YEAR}(?!\d)",
            lambda m: f"{self.card(m[1])}ปี{self.year(m[2])}",
        )

    # Money and big counts

    def note(self, found: Match) -> Said:
        """A bank note: "แบงค์พัน", without the one."""
        said = {"1000": "พัน", "100": "ร้อย"}.get(found[2].replace(",", ""))
        return found[1] + said if said and not after(found, "ใบ") else None

    def short_big(self, number: str, sign: str) -> str:
        if sign in "mM":
            return f"{self.num(number)}ล้าน"
        if sign == "bn":
            return f"{self.num(number)}พันล้าน"
        return self.card(round(float(number.replace(",", "")) * 1000))

    def thousands(self, found: Match) -> Said:
        """The count of "50k" and "1.2M". K after films, screens and runs stays a letter."""
        number, sign = found["n"], found["k"]
        if (number, sign) == ("3", "M") and not (
            before(found, "ยอด|วิว|ถึง|กว่า|เกิน|ทะลุ|ครบ") or after(found, "วิว|บาท|คน|ครั้ง")
        ):
            return self.num(number), found.end("n")
        is_screen = sign in "kK" and before(found, SCREEN, 12) and not after(found, "บาท|฿|บ\\.")
        if is_screen or (sign == "K" and number in {"2", "4", "8"}):
            return self.num(number), found.end("n")
        return self.short_big(number, sign)

    def _times(self, found: Match) -> Said:
        """The words "สองเท่า" for "2x", and "ยี่สิบกว่า" after a word for an age."""
        if before(found, "อายุ|วัย", 8):
            return f"{self.card(int(found[1]) * 10)}กว่า" if len(found[1]) == 1 else None
        return f"{self.num(found[1])}เท่า"

    def price(self, found: Match) -> Said:
        said = self.num(found["n"])
        if found["to"]:
            said += f"ถึง{self.num(found['to'])}"
        elif found["k"]:
            said = self.short_big(found["n"], found["k"]) if found["k"] in {*"kKmM", "bn"} else said + found["k"]
        return said + CURRENCY[found["sign"].strip()] + self.per(found)

    def money(self) -> Iterable[Step]:
        sign = either(CURRENCY)
        yield r"(?<=แบง[คก]์)( ?)(1,?000|100)(?![\d.,])", self.note
        # A comma for the point of a share: "2,4 พันล้าน".
        yield (
            rf"(?<![\d.,])(\d{{1,2}}),(\d{{1,2}})(?= ?(?:{BIG}))",
            lambda m: f"{self.card(m[1])}จุด{self.digits(m[2])}",
        )
        yield (
            (
                rf"(?<![A-Za-z\d])(?P<sign>{sign}) ?(?P<n>{NUM})"
                rf"(?: ?[-–] ?(?P=sign)?(?P<to>{NUM})| ?(?P<k>(?:[kKMm]|bn)(?![A-Za-z])|{BIG}))?{SLASH}?"
            ),
            self.price,
        )
        yield (
            rf"(?<![\d.,])({NUM})[kK] ?[-–] ?(?=\d+(?:\.\d+)?[kK])",
            lambda m: f"{self.short_big(m[1], 'k')}ถึง",
        )
        yield rf"(?<![\d.,A-Za-z])(?P<n>{NUM})(?P<k>[kKM])(?![A-Za-z\d])", self.thousands
        # "1xx บาท", "3,xxx" and "15xxx" hide the last digits of a price.
        yield (
            r"(?<![\d.,])(\d)([xX]{1,3})(?![A-Za-z\d])(?= ?(?:บาท|บ\.|฿|\.-)|(?<=[xX]{2})$)",
            lambda m: f"{self.card(int(m[1]) * 10 ** len(m[2]))}กว่า",
        )
        yield (
            (
                r"(?<![\d.,A-Za-z/-])(?<![A-Za-z] )(?!0x|1x [A-Z])(\d[\d,]*(?:\.\d+)?)[xX×]"
                r"(?![A-Za-z\d%+=^²]| ?\d| ?(?:บาท|ปี|ขวบ))"
            ),
            self._times,
        )
        yield r"(?<![\d.,])([1-9])[xX] ?%", lambda m: f"{self.card(int(m[1]) * 10)}กว่าเปอร์เซ็นต์"
        yield r"(?<![\d.,])(\d{1,3}),?[xX]{3}(?![A-Za-z\d])", lambda m: f"{self.card(int(m[1]) * 1000)}กว่า"

    # Fractions, sizes, ranges and scores

    def share(self, found: Match, whole: str | None, top: int, bottom: int) -> str:
        """A fraction: "1/2 ถ้วย" is "ครึ่งถ้วย", "1 1/2 ช้อนชา" is "หนึ่งช้อนชาครึ่ง"."""
        tail = self.tail(found)
        if (top, bottom) == (1, 2) and found["unit"]:
            return f"{self.card(whole)}{tail}ครึ่ง" if whole else f"ครึ่ง{tail.lstrip()}"
        return (f"{self.card(whole)}เศษ" if whole else "") + f"{self.card(top)}ส่วน{self.card(bottom)}{tail}"

    def slash(self, found: Match) -> Said:
        """Said for "a/b": a share, points out of the most, a day, or the number of a house or a paper."""
        a, b = found["a"], found["b"]
        x, y, tail = float(a), float(b), self.tail(found)
        if found["to"]:
            return f"{self.part(a)}ทับ{self.part(b)}ถึง{self.part(found['to'])}{tail}"
        most = f"{self.num(a)}เต็ม{self.num(b)}{tail}"
        is_praise = y in {5, 10} and (after(found, "ดาว", "b") or before(found, PRAISED, 12))
        is_test = y > 9 and before(found, rf"(?:{TESTED})[^\d\n]{{0,25}}ได้", 8)
        if x <= y and (is_praise or is_test or after(found, "คะแนน", "b") or before(found, "คะแนน|สอบได้")):
            return most
        if x <= y in {5, 10} and "." in a and "." not in b and not found["unit"]:
            return most
        if found["unit"] in {"GB", "TB"} and len(b) == 3:
            return f"{self.num(a)}ทับ{self.num(b)}{tail}"
        if re.fullmatch(r"(?:19|20|24|25)\d\d", a) and len(b) == 2 and (x + 1) % 100 == y and not found["unit"]:
            return (
                f"{self.num(a)}{'ทับ' if close(found, NUMBERED) or before(found, 'เลขที่|ที่อยู่', 12) else 'ถึง'}{self.num(b)}"
            )
        if "." in a + b:
            return f"{self.num(a)}ทับ{self.num(b)}{tail}"
        if (a, b) == ("24", "7"):
            return "ยี่สิบสี่ชั่วโมงเจ็ดวัน"
        if before(found, "ความดัน|BP|เน็ต", 12):
            return f"{self.num(a)}ทับ{self.num(b)}{tail}"
        if a == b == "50":
            return "ห้าสิบห้าสิบ"
        day = self.date(a, b) if len(a) < 3 and len(b) < 3 else None
        if day and close(found, f"วันที่|วันนี้|วัน[{T}]{{2,10}}|" + "|".join(DAYS.values())):
            return day
        number = f"{self.part(a)}ทับ{self.part(b)}{tail}"
        if close(found, f"{NUMBERED}|[A-Za-z]") or before(found, "เลขที่|ที่อยู่", 12):
            return number
        if y in {5, 10, 20, 100} and x <= y and before(found, "ให้|รีวิว|สอบ|ได้|เรตติ้ง|หัก|ความอร่อย|เจ็บ|ปวด"):
            return most
        is_day = before(found, "ถึง|หมดเขต|ส่ง|นัด|เจอ|ตั้งแต่", 12)
        if 0 < x < y and (after(found, MEASURED, "b") or (y in {2, 3, 4} and not is_day)):
            return self.share(found, "", int(x), int(y))
        return day or number

    @staticmethod
    def times_size(found: Match) -> Said:
        """The sign between two sizes that both have a unit: "4 ซม. X 9 ซม."."""
        size = re.search(rf"\d ?{UNIT}( ?)$", ahead(found.string, found.start()))
        return f"คูณ{size[1]}" if size else None

    @staticmethod
    def choice(found: Match) -> Said:
        one = re.search(rf"(\d+) ?({UNIT})$", ahead(found.string, found.start()))
        two = re.compile(rf"(\d+) ?({UNIT})").match(found.string, found.end())
        if not one or not two or not (one[2] == two[2] or {one[2], two[2]} <= {"MB", "GB", "TB"}):
            return None
        return None if re.fullmatch("100+", two[1]) and int(two[1]) >= 10 * int(one[1]) else " "

    def mixed(self, found: Match) -> Said:
        whole, top, bottom = found["whole"], int(found["top"]), int(found["bottom"])
        return self.share(found, whole, top, bottom) if 0 < top < bottom else None

    def dash(self, found: Match) -> Said:
        a, b = found["a"], found["b"]
        x, y = (float(part.replace(",", "")) for part in (a, b))
        counted = f"{AMOUNT}|{MORE_COUNTED}|{MONTH}"
        if (a, b) == ("7", "11") and not after(
            found, f"{counted}|[{T}]{{0,8}}(?:วัน|คน|นาที|ชิ้น|ปี|ขวบ|เดือน|โมง|บาท)", "b"
        ):
            return "เซเว่นอีเลฟเว่น"
        tail = self.tail(found)
        if re.compile(" ?=").match(found.string, found.end("b")):
            return f"{self.num(a)}ลบ{self.num(b)}{tail}"
        if x > y and close(found, "ที่"):
            return f"{self.num(a)}ขีด{self.num(b)}{tail}"
        between_teams = re.search(rf"(?:{PLAYED})[^\d\n]{{0,60}} $", ahead(found.string, found.start())) and re.compile(
            rf" (?!(?:นัด|เกม|ต่อ|ใน|ของ|และ|หรือ|ที่|เพื่อ|โดย|จาก|เป็น)|{counted})[{T}A-Z]{{3}}"
        ).match(found.string, found.end("b"))
        is_next_set = re.search(
            rf"(?:{SPORT}|วอลเลย์|เทนนิส)[^\n]{{0,40}}\d-\d\d?[ ,]+$", ahead(found.string, found.start())
        )
        is_played = (
            x >= y
            or a == "0"
            or is_next_set
            or ((before(found, SPORT, 40) or between_teams) and not close(found, PLACED))
        )
        if max(x, y) < 200 and "." not in a + b and is_played and not after(found, counted, "b"):
            return f"{self.num(a)}ต่อ{self.num(b)}{tail}"
        is_code = re.fullmatch(r"\d{3,}", a) and not is_year(a) and not found["unit"] and not after(found, counted, "b")
        if x > y and is_code:
            return f"{self.digits(a)}ขีด{self.digits(b)}"
        # "ตอนที่ 01-10"
        first = self.card(a) if len(a) == 2 and a[0] == "0" else self.num(a)
        return f"{first}ถึง{self.num(b)}{tail}"

    def pairs(self) -> Iterable[Step]:
        yield (
            START + rf"(?P<whole>\d+) (?P<top>\d)/(?P<bottom>\d{{1,2}})(?![\d/]){TAIL}",
            self.mixed,
        )
        yield (
            rf"(?:(?<![\d.,/-])(?P<whole>\d{{1,3}}) ?)?(?<![¡-»¿])(?P<sign>[½¼¾⅓⅔]){TAIL}",
            lambda m: self.share(m, m["whole"], *FRACTIONS[m["sign"]]),
        )
        yield (
            rf"(?<![\d/:])(?<!\d[.,])(?P<a>\d+(?:\.\d+)?)/(?P<b>\d+(?:\.\d+)?)(?:-(?P<to>\d+))?(?![\d/]|\.\d){TAIL}",
            self.slash,
        )
        yield (
            rf"(?<!\d)(?<!\d[.,])(?P<all>{NUM}(?: ?[xX×*] ?{NUM})+){TAIL}",
            lambda m: "คูณ".join(self.num(part) for part in re.split(r" ?[xX×*] ?", m["all"])) + self.tail(m),
        )
        yield rf"[xX×] ?(?=\d+(?:\.\d+)? ?{UNIT})", self.times_size
        yield r"(?<= )[xX×](?= ?(?:กว้าง|ยาว|สูง|ลึก|หนา))", lambda _: "คูณ"
        yield r"(?<![A-Za-z])(?!x(?:86|64))[x×] ?(?=\d)", lambda _: "คูณ"
        yield rf"(?<=วันนี้|บัดนี้)\s?[-–—]\s?(?=\d{{1,2}}(?: ?{MONTH}|/))", lambda _: "ถึง"
        yield (
            rf"(?<![\d/:-])(?<!\d[.,])(?P<a>{NUM}) ?[-–—~] ?(?P<b>{NUM})(?![-/]\d){TAIL}",
            self.dash,
        )
        yield (
            r"(\d+) : (\d+(?:\.\d+)?)",
            lambda m: (
                f"{self.num(m[1])}ต่อ{self.num(m[2])}"
                if close(m, "อัตรา|อัตราส่วน|สัดส่วน|สเกล|(?:จ่าย|แทน)(?:อยู่)?(?:ที่)?")
                else None
            ),
        )
        yield (
            r"(?<![\d.,/])(\d+(?:\.\d+)?) / (5|10|100)(?![\d/]|[.,]\d| /)",
            lambda m: f"{self.num(m[1])}เต็ม{self.num(m[2])}" if before(m, "คะแนน|[Rr]ating|เรตติ้ง|รีวิว") else None,
        )
        # The sizes to choose from: "5L/6L", "8GB/256GB", "8GB+256GB".
        yield rf"(?<=[A-Za-z]) ?/ ?(?={NUM} ?{UNIT})", self.choice
        yield r"(?<=\d[GMT]B) ?\+ ?(?=\d)", lambda _: "บวก"
        yield r"(?<![\d.,/])\d+(?:-\d+){2,}(?!\d)", lambda m: self.groups(m[0])
        # A range with a unit on both sides: "10 บาท - 20 บาท".
        yield (
            rf"(?<=[{T}.%$A-Za-z°]) ?[-–—~] ?(?={NUM}{S}{UNIT})",
            lambda m: "ถึง" if re.search(rf"\d{S}{UNIT}$", ahead(m.string, m.start())) else None,
        )
        yield r"(?<=[ปม]\.\d) ?[-–] ?(?=[ปม]\.|ปว[ชส])", lambda _: "ถึง"
        yield r"(?<=\d%)\+(?=\d)", lambda _: "บวก"
        yield r"(?<![A-Za-z\d-])(?:XS|S|M|L|XL|XXL)(-)(?=\d?X*[SML](?![A-Za-z]))", lambda m: f"{m[0][:-1]} ถึง "
        yield r"(?:(?<=\s)|^|(?<=\())[-−](?=\d)", lambda _: "ลบ"
        yield rf"(?<=[{T}])-(?=\d{{1,3}}(?!\d))", lambda _: ""

    # Every other number, and the signs beside numbers

    def named(self, found: Match) -> Said:
        """The number of a name: "UFA365", "COVID-19", "PM2.5", "SSD 256GB"."""
        number, unit = found["n"], found["unit"]
        name = re.search("[A-Za-z]+$", ahead(found.string, found.start()))
        if name and name[0] in {"x", "X"}:
            return self.num(number) + self.tail(found)
        if name and not unit and (number == "88" or (number in {"66", "77", "99"} and len(name[0]) > 1)):
            return self.digits(number)
        # "CRF300L" is a model and no litres.
        is_model = unit and unit in "LlVgm" and not found["gap"]
        by_digit = (
            number.isdigit()
            and (is_model or not unit)
            and not is_year(number)
            and (len(number) > 2 or number[0] == "0")
        )
        said = self.digits(number) if by_digit else self.num(number)
        return (said, found.end("n")) if is_model else said + self.tail(found)

    def plus(self, found: Match) -> Said:
        said = self.num(found[1])
        if found[2] == "++":
            return f"{said}บวกบวก"
        return f"{said}บวก" if found[1] in {"13", "15", "18", "20"} or len(found[1]) == 1 else f"{said}กว่า"

    def numbers(self) -> Iterable[Step]:
        yield r"(?<!~)~ ?(?=\d)", lambda m: "" if close(m, "ประมาณ|ราวๆ") else "ประมาณ"
        yield r"± ?(?=\d)", lambda _: "บวกลบ"
        yield r"(?:≥|>=) ?(?=\d)", lambda _: "มากกว่าหรือเท่ากับ"
        yield r"(?:≤|<=) ?(?=\d)", lambda _: "น้อยกว่าหรือเท่ากับ"
        yield r"(?<![>=-])> ?(?=\d)", lambda _: "มากกว่า"
        yield r"(?<!<)< ?(?=\d)", lambda _: "น้อยกว่า"
        yield r"(?:#|(?<![A-Za-z])[Nn]o\. ?)(?=\d)", lambda _: "หมายเลข"
        yield r"(?<=\d) ?\+ ?(?=\d)|(?<=[\s(])\+ ?(?=\d)", lambda _: "บวก"
        yield rf"(?<=[\d{T})]) ?= ?(?=[\d{T}(])|(?<=[A-Za-z.]) ?= ?(?=\d)", lambda _: "เท่ากับ"
        yield r"(?<=\d) ?÷ ?(?=\d)", lambda _: "หาร"
        # The number of an official letter: "ที่ มท 0808/ว 123".
        yield r"(?<=\d)/ว\.? ?(?=\d)", lambda _: "ทับวอ "
        yield r"(?<=ที่ )[ก-ฮ]{2}(?= \d{4})", lambda m: spell(m[0])
        yield rf"(?<![\d.,])({NUM})(\+\+?)(?!\+| ?\d)", self.plus
        yield r"(?<![\d.,A-Za-z])((?:1[89]|20)?\d0)['’]?s(?![A-Za-z\d])", lambda m: self.card(m[1])
        yield r"(?<=\s)\.(\d{1,3})(?![\d.])", lambda m: f"จุด{self.digits(m[1])}"
        yield r"(?<=[A-D])\+(?![A-Za-z\d+])", lambda _: " บวก"
        yield (
            r"(?<![\d.])\d+(?:\.\d+){2,}",
            lambda m: "จุด".join(self.num(part) for part in m[0].split(".")),
        )
        yield r"(?<![\d.,A-Za-z])(\d{1,3})(?:st|nd|rd|th)(?![A-Za-z])", lambda m: f"ที่{self.card(m[1])}"
        yield rf"(?<=[A-Za-z])-?(?P<n>{NUM}){TAIL}", self.named
        # A metre without a full stop, but no month in single letters: "14 ม ค 59".
        yield (
            rf"(?<!\d)({NUM})( ?)ม(?![{T}.])(?! [ก-ฮ](?![{T}]))",
            lambda m: f"{self.num(m[1])}{m[2]}เมตร",
        )
        yield rf"(?<!\d)(?P<n>{NUM}){TAIL}", self.amount
        yield r"\d+", lambda m: self.digits(m[0])

    # Short forms

    @staticmethod
    def district(found: Match) -> str:
        """The word for "อ.": a district beside other places, and a teacher before a name."""
        text = ahead(found.string, found.start())
        place = rf"(?:{either(DATA['districts'])}|[^\d\n]{{2,22}}(?:จ\.|จังหวัด)|[{T}]+ ?{PLACE_NAMES})"
        if re.compile(place).match(found.string, found.end()):
            return "อำเภอ"
        near = r"(?:ต\.|ตำบล|สภ\.|พื้นที่|ในเขต|ใน) ?\S*\s?$"
        return "อำเภอ" if re.search(near, text) else "อาจารย์"

    def glued(self, found: Match) -> str:
        name = found[0].removesuffix(".")
        return self.short(found, f"{name}.") if f"{name}." in SHORT else spell(name)

    @staticmethod
    def short(found: Match, name: str = "") -> str:
        name = name or found[0]
        said = SHORT[name]
        # "รมว.ศธ." has the word for a ministry in both short forms.
        after_minister = re.search(r"รม[วช]\. ?$", ahead(found.string, found.start()))
        if name in {"รมว.", "รมช."} and after(found, "กระทรวง"):
            return said.removesuffix("กระทรวง")
        return said.removeprefix("กระทรวง") if after_minister else said

    @staticmethod
    def place(found: Match) -> Said:
        kind = found[1] or found[2]
        # "จ. ส่งเอกสาร" may be the fifth line of a list.
        if (
            kind == "จ"
            and found[0][-1] == " "
            and not re.compile(f"{PLACE_NAMES}|[A-Z]").match(found.string, found.end())
        ):
            return None
        return {"ถ": "ถนน", "ซ": "ซอย", "ต": "ตำบล", "จ": "จังหวัด", "ธ": "ธนาคาร", "บ": "บริษัท", "ม": "มหาวิทยาลัย"}[kind]

    @staticmethod
    def company(found: Match) -> str:
        name = spell(found[2]) if re.fullmatch(r"[ก-ฮ]+\.", found[2]) else found[2]
        return f"บริษัท {name} จำกัด" + (" มหาชน" if found[1] == "บมจ" else "")

    @staticmethod
    def spelled(found: Match) -> Said:
        letters = found[0]
        # A text that lost its vowels: "ส อ ก ม ... ต อเน อง."
        if letters.count(".") == 1 and re.search(rf"(?:(?<![{T}])[ก-ฮ] ){{3}}", found.string):
            return None
        is_word = re.fullmatch(f"(?:{'|'.join(DATA['plain_words'])})+", letters[:-1])
        return None if letters.count(".") == 1 and is_word else spell(letters)

    def slash_of_units(self, found: Match) -> Said:
        measured = rf"(?:บาท|ดอลลาร์|ยูโร|เมตร|กรัม|ลิตร|หน่วย|ครั้ง|คน|วัน|เม็ด|ชิ้น|ล้าน|แคลอรี|{UNIT})$"
        text = ahead(found.string, found.start())
        counted = re.compile(PER_WORD).match(found.string, found.end()) and re.search(rf"\d ?[{T}]{{1,15}}$", text)
        return self.per(found) if counted or re.search(measured, text) else None

    def shorts(self) -> Iterable[Step]:
        yield (
            rf"(?<![{T}.])([พค])ศ\.? ?(?=[12]\d{{3}}(?!\d))",
            lambda m: {"พ": "พุทธศักราช ", "ค": "คริสต์ศักราช "}[m[1]],
        )
        yield r"(?:(?<=\()|(?<=, )|(?<=ดู ))น\. ?(?=\d{1,3}(?![\d.:]))", lambda _: "หน้า "
        yield rf"(?<=[{T}.]){SLASH}", self.slash_of_units
        yield "฿", lambda _: "บาท"
        yield rf"(?:(?<=\s)|(?<=[{T}]))%", lambda _: "เปอร์เซ็นต์"
        yield rf"แมนฯ ?ยู(?:ฯ|(?![{T}]))", lambda _: "แมนยู"
        yield either(FULL), lambda m: FULL[m[0]]
        yield f"(?<=[{T}])ฯ", lambda _: ""
        yield (
            rf"(บจก|บมจ)\. ?([{T}A-Za-z.]+(?: [A-Za-z]+)*)(?=\s|$)",
            self.company,
        )
        yield (
            (
                rf"{behind('ค่า|ต่อ|ประกัน|ทำ|ซื้อ|ภาษี|ภาษีและ|ภาษี ', ' ?พ[.]?ร')} ?พ\.?ร\.?บ\.?(?![{T}]\.)"
                rf"|{free('พ[.]?ร')}พ\.?ร\.?บ\.?(?= ?(?:รถ(?!ไฟ)|ขาด|หมดอายุ|มอเตอร์ไซ))"
            ),
            lambda m: " " * (m[0][0] == " ") + "พอรอบอ",
        )
        yield r"(?:(?<=กก\.|สว\.) ?ป|(?<=กก\.|สว\.|บก\.) ?(?:สส|จร))\.(?!\d)", lambda m: POLICE[m[0].strip(" .")]
        yield r"(?<=บก\.)น\. ?(?=\d)", lambda _: "นครบาล"
        yield r"(?<!ผ)บก\.(?= ?(?:น\. ?\d|(?!ป\.)[ปสจภต][ก-ฮ]{0,3}\.))", lambda _: "กองบังคับการ"
        yield r"(?<!ผ)กก\.(?= ?\d{0,2} ?(?:บก\.|สส\.|ตชด|สืบสวน))", lambda _: "กองกำกับการ"
        yield rf"{free('ผช[.]')}ผช\.(?= ?(?:ผ[บอกจู]|รม[วต]|เลขา|หัวหน้า|หน\.|อธิการ|นักวิจัย|ศ\.))", lambda _: "ผู้ช่วย"
        yield rf"(?<![{T}.])กก\.?ละ(?![คลม])|กกละ(?=\s|\d|$)", lambda _: "กิโลกรัมละ"
        yield r"(?<!\.)ฮ\.(?![ก-ฮ]\.)", lambda _: "เฮลิคอปเตอร์"
        yield rf"(?<=[{T}])(?<![เแโใไ]){either(DATA['glued'])}(?:\.|(?![{T}.]))", self.glued
        # An inspector of the police and a senator have the same short form.
        yield (
            r"สว\.(?= ?\(?(?:สอบสวน|สืบสวน|สส|จร|ป\.|ปราบ|สภ|สน|กก|ทท|ตม))|(?:(?<=รอง )|(?<=รอง))สว\.",
            lambda _: "สารวัตร",
        )
        yield (
            rf"{behind('ร่าง|แก้|ร่าง |แก้ |ผิด|ผิด |ข้อ|ออก|เสนอ', 'กม')}กม\.",
            lambda _: "กฎหมาย",
        )
        yield rf"{free('กก[.]')}กก\.(?= ?(?:บริหาร|บห|สอบ|ผู้จัดการ|ผจก))", lambda _: "กรรมการ"
        yield (
            rf"{free('ก[.]')}ก\.(?=เกษตร|พาณิชย์|คลัง|แรงงาน|สาธารณสุข|ศึกษา|มหาดไทย|พลังงาน|คมนาคม|อุตสาห|ยุติธรรม|ท่องเที่ยว|วัฒนธรรม|ดิจิทัล|ต่างประเทศ|กลาโหม)",
            lambda _: "กระทรวง",
        )
        yield rf"{free('ภ[.]')}ภ\.(?=\d)", lambda _: "ภาค"
        yield SHORT_FORM, self.short
        yield rf"{free('[ก-ฮ]{1,4}[.]')}(?:[ก-ฮ]{{1,4}}\.){{2,}}", self.spelled
        yield rf"{free('อ[.]')}อ\. ?(?=[{T}]{{2}}|[A-Z][a-z])", self.district
        yield (
            (
                rf"(?=[ถซตจธบม]\.)(?:{FREE}([ถซตจธบม])|(?<!ร)([ถซ]))\. ?"
                rf"(?=[{T}]{{2}}|[A-Z][a-z]|(?<=[ถซ]\.)\d|(?<=[ถซ]\. )\d)"
            ),
            self.place,
        )
        yield (
            rf"(?<![{T}.]){either(DATA['bare'])}(?![{T}.])",
            lambda m: SHORT[f"{m[0]}."],
        )
        yield rf"(?<![{T}.]){either(DATA['spelled'])}(?![{T}.])", lambda m: spell(m[0])
        yield rf"{free('[ก-ฮ]{2,6}[.]')}(?!พรรค)[ก-ฮ]{{2,6}}\.(?=[\s\d)”\"'’,/]|$|[{T}])", self.spelled
        yield (
            rf"{behind('นาย|นาย |นางสาว|นางสาว |น.ส. |น.ส.', '[ก-ฮ][.]')}([ก-ฮ])\.(?=[ {T}]|$)",
            lambda m: spell(m[1]) + " " * (m.string[m.end() : m.end() + 1] not in {"", " "}),
        )
        yield (
            rf"(?=[กขคงจฉ]\.)(?:{behind('นาย|นาย |ข้อ|ข้อ ')}|(?<![{T}.\d]))([กขคงจฉ])\.(?=[ {T}]|$)",
            lambda m: f"{m[1]}อ" + " " * (m.string[m.end() : m.end() + 1] not in {"", " "}),
        )
