"""Lao: nothing bends and words have no spaces between them, so the words around a number tell how it is said."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead, quoted
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, PER, SHORTS = DATA["units"], DATA["money"], DATA["per"], DATA["shorts"]
OFFICES, ALONE, BEFORE_NAME, SIGNS = DATA["offices"], DATA["alone"], DATA["before_name"], DATA["signs"]
LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", DATA["letters"].split(), strict=True))
# Unicode's table has the Thai words here.
ZERO, HUNDRED, THOUSAND, HUNDRED_THOUSAND, MILLION, BILLION = "ສູນ", "ຮ້ອຍ", "ພັນ", "ແສນ", "ລ້ານ", "ຕື້"
POINT = "ຈຸດ"

LAO = "\u0e80-\u0eff"
CONSONANT = "[ກ-ຮໜໝ]"
# Signs that hang on a consonant: a short form is never followed by one.
HANG = "\u0eb0-\u0ebd\u0ec8-\u0ecd"
END = rf"(?![{LAO}])"
MONTHS = "ມັງກອນ|ກຸມພາ|ມີນາ|ເມສາ|ພຶດສະພາ|ພຶສພາ|ມິຖຸນາ|ກໍລະກົດ|ສິງຫາ|ກັນຍາ|ຕຸລາ|ພະຈິກ|ທັນວາ"
ENGLISH_MONTH = (
    "(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?"
    "|Nov(?:ember)?|Dec(?:ember)?)"
)
ENGLISH_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# What is counted or paid for, one by one, and the books of the Bible.
COUNTED, BOOKS = "|".join(DATA["counted"]), "|".join(DATA["books"])


def spelled(words: str) -> str:
    """People spell the same Lao letters in two ways: ໜ or ຫນ, ໝ or ຫມ, ຫຼ or ຫລ, ຳ or ໍາ."""
    for one, two in (("ໜ", "ຫນ"), ("ໝ", "ຫມ"), ("ຫຼ", "ຫລ"), ("ຳ", "ໍາ")):
        words = words.replace(one, f"(?:{one}|{two})")
    return words


def near(words: str, gap: int = 25, stop: str = r"\d") -> re.Pattern[str]:
    """One of the words shortly before a place."""
    return re.compile(rf"(?i)(?:{spelled(words)})[^{stop}\n]{{0,{gap}}}$")


def any_of(table: Iterable[str]) -> str:
    """One of the units, not as the first letters of a word."""
    out = []
    for name in sorted(table, key=len, reverse=True):
        if re.fullmatch("[ກ-ຮ]{2,}", name) and "ວ" not in name:
            # After a unit of two consonants a new word may follow without a space. "8 ກມພາ" is February, misspelt.
            after = rf"(?![{HANG}ອວ]|ພາ)"
        elif re.match(f"[{LAO}]", name):
            after = "" if len(name) > 2 else END
        else:
            after = r"(?![A-Za-z0-9²³])" if re.match("[A-Za-zµμ]", name) else ""
        out.append(re.escape(name) + after)
    return "|".join(out)


NUM = (
    r"(?:\d{1,3}(?:\.\d{3})+(?![\d.])(?:,\d+)?|\d{1,3}(?:,\d{3})+(?![\d,])(?:\.\d+)?"
    r"|\d{1,3}(?: \d{3})+(?!\d|[ -]\d)|\d+(?:[.,]\d+)?)"
)
START = r"(?<![A-Za-z\d])(?<!\d[-–.,:/])"
UNIT = rf"(?:{any_of({**UNITS, **MONEY})})"
CURRENCY = r"(?:(?:US\$|\$|₭|€|¥|£|฿|₫|USD|LAK|THB|EUR|CNY) ?)"
BIG = r"(?:(?:ພັນ|ໝື່ນ|ຫມື່ນ|ແສນ|ຮ້ອຍ)?(?:ລ້ານ|ຕື້)|ພັນ|ໝື່ນ|ຫມື່ນ|ແສນ|ຮ້ອຍ)"
SITE = r"(?<![\w.-])(?:[A-Za-z0-9-]+\.)+(?:com|la|net|org|io|gov|edu|th|info)(?:/\S*)?(?![A-Za-z])"
COUNTED_BY_ROMAN = "ທີ|ທີ່|ພາກ|ໝວດ|ບົດ|ສະໄໝ|ຊຸດ|ລະດັບ|ລຸ້ນ|ໄຕມາດ|ໂລກຄັ້ງ|ຂັ້ນ|ປະເພດ"
SHORT_BIG = {"k": 1000, "K": 1000, "M": 10**6, "bn": 10**9}
TO = r" ?[-–—~] ?"
CLOCK = (
    r"(?P<h{0}>[01]?\d|2[0-4])(?:(?:[:.]|: (?=\d\d ?(?:ໂມງ|ນ(?![\u0e80-\u0eff]))))(?P<m{0}>[0-5]\d)(?![.,]?\d)"
    r"(?P<o{0}> ?(?:ໂມງ|ຊົ່ວໂມງ|ນາທີ|ນ\.|ນ(?![\u0e80-\u0eff])))?"
    r"|[hH](?P<n{0}>[0-5]\d)?(?![A-Za-z\d]))"
    r"(?: ?(?P<half{0}>[AaPp](?:\.[Mm]\.|[Mm]))(?![A-Za-z]))?"
)

PHONE_WORD = near(r"ໂທ|ເບີ|ສາຍດ່ວນ|ຮອດເລກ|whats ?app|wa|tel|hotline|phone|call|ຕິດຕໍ່|line|viber", 30, "!?")
SHORT_PHONE = near("ໂທ(?!ລະ)|ເບີສຸກເສີນ|ເບີພາຍໃນ|ເບີຕໍ່|ສາຍດ່ວນ|hotline|call|(?<!ລະ)ກົດ(?!ໝາຍ|ລະບຽບ)")
HELP = near("ຕຳຫຼວດ|ດັບເພີງ|ກູ້ໄພ|ສຸກເສີນ|ລົດພະຍາບານ|ລົດໂຮງໝໍ|ແຈ້ງເຫດ|ຕຳຫຼວດຈະລາຈອນ", 2)
CODE_WORD = near(
    "ລະຫັດ|otp|pin|password|pass|code|ບັນຊີ|(?<![ິມະ])ບັດ|ທະບຽນ|ໝາຍເລກ|ປ້າຍລົດ|ຖ້ຽວບິນ|ພັດສະດຸ|ບິນເລກ|ຄຳສັ່ງຊື້|ອໍເດີ|order|zoom|meeting|tracking|zip|wifi|ໃບບິນ|(?<![a-z])id",
    30,
)
SECRET = near("ລະຫັດ|otp|pin|(?<![a-z])id", 8)
ROOM = near("ຫ້ອງ|ຫ້ອງເລກທີ|room", 2)
SCORE = near(
    "ຊະນະ|ແພ້|ສະເໝີ|ເສຍໄຊ|ຜົນ(?!ກະທົບ|ລະ|ຜະລິດ|ປະໂຫຍດ|ງານ|ສຳເລັດ)|ສະກໍ|ສະກອ|ຄະແນນ|(?<!ແນະ)ນຳ(?!ໃຊ້|ທາງ|ພາ|ເຂົ້າ|ສະເໜີ|ມາ|ໄປ)|ເຄິ່ງທຳອິດ|ເຄິ່ງທີ|ບານເຕະ|ປະລາໄຊ|ເຊັດ|ດອກປີກໄກ່|ເທນນິດ|ວອນເລ|ປິງປອງ|ບານບ້ວງ|ບານສົ່ງ",
    40,
)
NO_SCORE = re.compile(rf" ?(?!ມື້(?:ນີ້|ວານ|ວັນ|ອື່ນ|ແລງ))(?:{spelled(COUNTED)}|{MONTHS}|{UNIT}|{BIG}|ກີບ|%)")
RATED = near("ຄະແນນ|ໃຫ້|ລີວິວ|ສອບ|ໄດ້|review|rating|ດາວ", 15)
SLASHED = near("ເລກທີ|ເຮືອນ|ບ້ານເລກທີ|ໜ່ວຍ|ຮ່ອມ|ຄວາມດັນ|ຫ້ອງ|ບໍລິການ|ເລກ|ram", 15)
DATED = near("ວັນທີ|ວັນທີ່|ມື້|ວັນ(?:ຈັນ|ອັງຄານ|ພຸດ|ພະຫັດ|ສຸກ|ເສົາ|ອາທິດ)|ກ່ອນ|ກຳນົດ|ນັດ|ແຕ່|ຮອດ|ຫາ|ເຖິງ|ຕອນ", 12)
DAY_WORD = re.compile(r"(?<!ເລກ)ທີ່?[ :]*$")
COUNT_WORD = re.compile(r"(?:ທີ່?|ໜ່ວຍ|ຫນ່ວຍ|ເດືອນ|ມາດຕາ|ຂໍ້|ກຸ່ມ|ຊັ້ນ|ບົດ)[ :]*$")
PARTED = re.compile(spelled(r" ?(?:ຂອງ|ບ່ວງ|ຈອກ|ຖ້ວຍ|ກິໂລ|ກກ|ລິດ|ໜ່ວຍ|ສ່ວນ|ຊົ່ວໂມງ|ມື້|ຫົວ|ແກ້ວ|ຖົງ|ປະຊາກອນ|cup|kg|ໂຕ|ຊມ)"))
FRACTIONS = {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4), (1, 5), (2, 5), (3, 5), (4, 5), (1, 10)}
LASTING = near("ໃຊ້ເວລາ|ເປັນເວລາ|ດົນ|ນານ|ຍາວ|ລໍຖ້າ|ພາຍໃນ|ອີກ", 10)
# Before "8.45" and "31:42".
AT_TIME = near("(?<!ໃຊ້)(?<!ເປັນ)ເວລາ|ເວລາປະມານ|ຕອນເຊົ້າ|ຕອນສວາຍ|ຕອນບ່າຍ|ຕອນແລງ|ຕອນຄ່ຳ|ເລີ່ມຕອນ|ນັດກັນຕອນ", 2)
RACED = near("ເວລາ|ສະຖິຕິ|ຄລິບ|ວິດີໂອ|ວີດີໂອ|ແລ່ນໄດ້|ນາທີ", 12)
CLIP = near("ຄລິບ|ວິດີໂອ|ວີດີໂອ|ເພງ", 12)
RUN = re.compile(r"(?:(?<!ລົດ)ແລ່ນ|ມາຣາທອນ|ມາລາທອນ|(?i:run|marathon))[^\n]{0,15}$")
TIMED = near("ເວລາ|ເປີດ|ປິດ|ໂມງ|ເລີ່ມ|ຕອນ|ຮຽນ", 15)
LONG = near("ສູງ|ຍາວ|ກວ້າງ|ໜາ|ເລິກ|ຂະໜາດ|ແອວ|ອົກ|ສະໂພກ|ຮອບ|ໃຫຍ່|ໄກ|ຫ່າງ|ສູນກາງ|ໜ້າຈໍ", 15)
WORKING = near("ໃຊ້ເວລາ|ເວລາ|ລໍຖ້າ|ນອນ|ເຮັດວຽກ|ເປີດ|ພາຍໃນ|ດົນ|ທຸກ|ຂັບ|ນັ່ງ", 20)
PRICED = near("ລາຄາ|ຄ່າ|ພັນ|ແສນ|ລ້ານ|ເງິນ|ຂາຍ", 15)
NUMBERED = near("ເລກ|ເລກທີ|ລຸ້ນ|ສາຍ|ຫ້ອງ", 3)
# "ອາຍຸ 18+" and "Note10+" keep their plus.
# "150.000+ຄ່າສົ່ງ" adds one thing to another.
ADDED = "ແຖມ|ຄ່າ|ພາສີ|ຟຣີ|ຂອງ|ສົ່ງ|ອາຫານ"
PLUS_KEPT = re.compile(r"(?:ອາຍຸ|[A-Za-z]) ?\d+$")
TITLES = "ສຈ|ຮສ|ຜສ|ດຣ|ປອ|ອຈ"
# "12 ມ. ໄຊທານີ" and "7 ບ. ດອນໜູນ" are a number and a place, "12 ມ. ກວ້າງ" is a length.
PLACE_AFTER = re.compile(rf"\. ?(?!ກວ້າງ|ຍາວ|ສູງ|ເລິກ|ໜາ)[{LAO}]{{2}}")


class Rules(Steps):
    spaced = False
    # The digits of Lao, and those of Thai that come with copied text.
    signs = str.maketrans("໐໑໒໓໔໕໖໗໘໙๐๑๒๓๔๕๖๗๘๙", "0123456789" * 2)

    def steps(self) -> Iterable[Step]:
        shorts = "|".join(
            re.escape(short).replace("\\ ", "[ .]{1,2}").replace("ຫຼ", "(?:ຫຼ|ຫລ)")
            for short in sorted(SHORTS, key=len, reverse=True)
        )
        unit_or_big = rf"(?! ?(?:{UNIT}|{BIG}))"
        return [
            # Links without "www", and names after "@" and "#".
            (SITE, lambda m: m[0]),
            # Codes to dial: "*131#", "*123*1#".
            (r"(?<![\w*#])[*#]+\d+(?:[*#]+\d+)*#(?![\w#*])", self.dialled),
            (r"(?<=ກົດ)( ?)[*#]\d{2,}(?:\*\d+)*(?![\w#*])", self.dialled),
            (rf"(?<!\w)[@#][A-Za-z_{LAO}][\w{LAO}]*", lambda m: m[0]),
            (rf"((?:ທະບຽນ|ປ້າຍ)[^\d\n]{{0,15}}?)(?<![{LAO}])([ກ-ຮ]{{2}}) ?(\d{{3,4}})(?!\d)", self.plate),
            (rf"(?<![{LAO}])({BOOKS})(\.? ?)(\d{{1,3}}):(\d{{1,3}})(?:([-–,]) ?(\d{{1,3}}))?(?![\d:])", self.verse),
            # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
            (
                r"(?<![A-Za-z\d])(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?![A-Za-z\d])",
                lambda m: re.sub(r"\d+", lambda run: f" {self.digits(run)} ", m[0]).strip(),
            ),
            # Names of accounts, "Mike1234", and of betting sites, "Fun88".
            (r"(?<=[a-z]{2})(?!(?:19|20)\d\d(?!\d)|\d+00(?!\d))\d{4,}(?![\w.,/-])", self.digits),
            (r"(?:(?<=[A-Za-z]{2})|(?<=\bW))(?:88|77|99|66|888|777|999)(?!\d|[.,]\d)", lambda m: " " + self.digits(m)),
            # Laughter: the word for five is "ha".
            (rf"(?<![\w.,-])(?<!\d )5{{3,}}(?=\+*(?:\s*$|[ !?\n]))(?! ?\d)(?! ?(?:{UNIT}|{BIG}|ຄົນ|ໜ່ວຍ))", self.digits),
            (
                START + rf"(?P<d0>\d\d?)/(?P<m0>\d\d?)(?:/(?P<y0>\d{{4}}|\d\d))?{TO}"
                r"(?P<d>\d\d?)/(?P<mo>\d\d?)(?:/(?P<y>\d{4}|\d\d))?(?![\d/])",
                self.dates,
            ),
            (START + r"(?P<y>(?:19|20|25)\d\d)([/-])(?P<mo>\d\d?)\2(?P<d>\d\d?)(?![\d/-])", self.date),
            (
                r"(?<=\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?",
                lambda m: " " + self.clock(m[1], m[2], None),
            ),
            (START + r"(?P<d>\d\d?)([/.-])(?P<mo>\d\d?)\2(?P<y>(?:19|20|25)\d\d)(?![\d/]|[.-]\d)", self.date),
            (r"(?<![\d.,/-])\d+(?:-\d+){2,}(?![\d/-])", self.long_code),
            (r"(?<![\d.,/])\+?\(?\d[\d ().-]{6,18}\d(?![\d/]|[.,]\d)", self.phone),
            (r"(?<![\d.,/-])(?<!\d )\d+(?: \d+){2,}(?![\d/]|[.,]\d)", self.spaced_code),
            (r"(?<![\w.,/-])(?<!\d )\d{3} \d{3}(?! ?\d|[.,/-]\d)" + unit_or_big, self.short_code),
            (rf"(?<![\w.,/-])\d{{3,4}}(?![\d/:-]|[.,]\d){unit_or_big}(?! ?(?:{COUNTED}))", self.short_phone),
            (r"(?<![\w.,/-])\d{3,}(?:-\d+)*(?![\d.,/:]\d|\d| \d{3}(?!\d))" + unit_or_big, self.code),
            (START + r"(\d\d?):([0-5]\d):([0-5]\d)(?![\d:])( ?ຊົ່ວໂມງ)?", self.long_time),
            (START + r"(2[5-9]|[3-5]\d|\d{1,2}):([0-5]\d)(?![\d:]|[.,]\d)", self.minutes),
            # A ratio and a scale, no clock: "ອັດຕາສ່ວນ 1:50".
            (
                r"(?<![\d.,:])(\d+) ?: ?(\d+)(?![\d:]|[.,]\d)",
                lambda m: (
                    f"{self.value(m[1])} ຕໍ່ {self.value(m[2])}"
                    if re.search("(?:ອັດຕາ|ອັດຕາສ່ວນ|ມາດຕາສ່ວນ|ສັດສ່ວນ) ?$", ahead(m.string, m.start()))
                    else None
                ),
            ),
            (
                START + r"(\d{1,2}) ?(?:h|hr|hrs) ?([0-5]?\d) ?(?:min|mins|mn)(?![A-Za-z])",
                lambda m: self.lasting(m[1], m[2]),
            ),
            (START + CLOCK.format(1) + r" ?(?:-|–|ຫາ|~) ?" + CLOCK.format(2), self.time),
            (START + rf"(?P<h>1?\d|2[0-4]){TO}(?=\d\d?:)" + CLOCK.format(1), self.from_hour),
            (START + rf"(1?\d|2[0-4]):([0-5]\d){TO}(1?\d|2[0-4])(?= ?ໂມງ)", self.to_hour),
            (START + r"(\d\d?)" + TO + r"(\d\d?)(?= ?ໂມງ)", lambda m: f"{self.say(m[1])} ຫາ {self.say(m[2])}"),
            (START + CLOCK.format(1), self.time),
            (r"(?i)(?<=\d[ap]m) ?[-–] ?(?=\d\d?(?::\d\d)? ?[ap]m)", lambda _: " ຫາ "),
            (
                r"(?i)(?<![A-Za-z\d.,:/])(1[0-2]|0?[1-9]) ?([AaPp])\.?[Mm](?![A-Za-z])",
                lambda m: self.clock(m[1], "", m[2]),
            ),
            (
                rf"(?<![A-Za-z]){ENGLISH_MONTH}[- ](\d\d?)(?:st|nd|rd|th)?(?:, ?|[- ])((?:19|20)\d\d)(?!\d)",
                lambda m: self.english_date(m, m[2], m[1], m[3]),
            ),
            (
                rf"{START}(\d\d?)(?:st|nd|rd|th)?[- ]{ENGLISH_MONTH},?[- ]((?:19|20)\d\d)(?!\d)",
                lambda m: self.english_date(m, m[1], m[2], m[3]),
            ),
            (START + r"(\d*(?:1st|2nd|3rd|[04-9]th|1[1-3]th))(?![A-Za-z\d])", self.english_ordinal),
            (START + rf"(\d\d?)(?: ?/ ?|{TO})(\d\d?)(?= ?(?:{MONTHS}))", self.days),
            (rf"({MONTHS}){TO}(?=\d\d? ?(?:{MONTHS}))", lambda m: f"{m[1]} ຫາ "),
            (START + rf"(\d\d?)(?= ?(?:{MONTHS}))", lambda m: self.say(m[1])),
            (START + rf"(?P<d0>\d\d?){TO}(?P<d>\d\d?)/(?P<mo>\d\d?)(?:/(?P<y>\d{{4}}|\d\d))?(?![\d/])", self.date),
            (START + r"(?P<d>\d\d?) ?([/.-]) ?(?P<mo>\d\d?) ?\2 ?(?P<y>\d{4}|\d\d)(?![\d/]|[.-]\d)", self.date),
            (START + r"(\d\d?)/((?:19|20|25)\d\d)(?![\d/])", self.month),
            (START + r"(?P<d>\d\d?)/(?P<mo>\d\d?)(?![\d/%]|[.,]\d)(?! ?(?:GB|TB|=))", self.date),
            # "ວັນທີ 5-7" are three days, "ວັນທີ 27-12" is one.
            (r"(?<=ວັນທີ )(?P<d>1[3-9]|2\d|3[01])-(?P<mo>0?[1-9]|1[0-2])(?![\d/%-]|[.,]\d)", self.date),
            (r"(?<=ວັນທີ )(?P<d>\d\d?)(?: ?/ ?|\.)(?P<mo>\d\d?)(?![\d/%]|[.,]\d)", self.date),
            # Versions, parts of a law and addresses in a network: "1.2.3".
            (r"(?<![\d.,/:])\d+(?:\.\d+){2,}(?!\d|[.,]\d)", self.version),
            (START + r"((?:19|20)\d\d)[-–/](\d\d|(?:19|20)\d\d)(?![\d/-])", self.school_year),
            (
                r"(?<![A-Za-z\d])Q([1-4])(?: ?[/-] ?|  ?)((?:19|20)\d\d)(?!\d)",
                lambda m: f"ໄຕມາດ {self.say(m[1])} {self.year(m[2])}",
            ),
            # The sizes to choose from: "5L/6L", "8GB/256GB".
            (r"(?:(?<=\d[LlVW])|(?<=\d[GMTm][BLl])) ?/ ?(?=\d+ ?(?:[LlVW]|[GMTm][BLl])\b)", lambda _: " "),
            (
                START + r"(\d+)/(\d+) ?(Hz|V|W)(?![A-Za-z\d])",
                lambda m: f"{self.say(m[1])}, {self.say(m[2])} {UNITS[m[3]]}",
            ),
            (START + r"([1-9]\d?)\*(?![\w*])", lambda m: f"{self.say(m[1])} ດາວ"),
            (
                START + r"(?<![A-Za-z] )(?!0x|1x [A-Z])(\d+(?:[.,]\d+)?)[xX×](?![\w+=^²-]| ?\d)",
                lambda m: f"{self.value(m[1])} ເທົ່າ",
            ),
            (r"(?<![\w.,/-])x(?!86|64)(\d+(?:[.,]\d+)?)(?![\w-]|[.,]\d)", lambda m: f"ຄູນ {self.value(m[1])}"),
            (rf"{START}(\d+[.,]\d+|(?<=\dV )\d+|(?<=\dV / )\d+) ?A(?![\w-])", lambda m: f"{self.value(m[1])} ແອມ"),
            (START + r"(\d)['’] ?(\d\d?)(?:[\"”″]|'')", lambda m: f"{self.say(m[1])} ຟຸດ {self.say(m[2])} ນິ້ວ"),
            (
                r"((?:ຊຸມ|ທົດສະວັດ|ປີ) ?)?(?<![\w.,/-])((?:19|20)?[1-9]0)['’]?s(?![\w])",
                lambda m: f"{m[1] or 'ທົດສະວັດ '}{self.say(m[2])}",
            ),
            (START + rf"{NUM}(?: ?{UNIT})?(?: ?[-+x×*÷/:=−–X] ?{NUM}(?: ?{UNIT})?)+(?: ?=)?(?! ?[/-]\d)", self.sums),
            (START + rf"({NUM}) ?/ ?({NUM})(?![\d/])", self.slash),
            (r"(?<=ISO )(\d{4,5}):(\d{4})(?!\d)", lambda m: f"{self.value(m[1])}, {self.value(m[2])}"),
            (START + rf"({NUM}):({NUM})(?![\d:])", lambda m: f"{self.value(m[1])} ຕໍ່ {self.value(m[2])}"),
            (START + r"(\d{1,3}) ?[-–] ?(\d{1,3})(?![\d/%-]|[.,]\d)", self.score),
            (rf"(?<![\w.,/-])\d{{3,4}}(?![\d/:-]|[.,]\d)(?! ?(?:ກີບ|ບາດ|{spelled(COUNTED)}))", self.room),
            (r"(?<![A-Za-z\d.])([A-Z]{2,3}) ?-?(\d{3,4})(?!\d)", self.flight),
            (rf"((?:{COUNTED_BY_ROMAN}) ?)([IVX]{{1,8}})(?!\w|\.\w)", self.roman_number),
            (rf"(?<=[{LAO},])( )([IVX]{{2,8}})(?![\w-]|\.\w)", self.roman_number),
            # Classes: "ມ.4/2", "ປ5".
            (rf"(?<![{LAO}])([ມປ])\.? ?([1-7])(?:/(\d\d?))?(?!\d|[.,/:]\d)", self.school_class),
            (r"(?<=\d) ?- ?(?=[ມປ]\.?\d)", lambda _: " ຫາ "),
            (START + r"(\d{1,2})(?:m|ມ)(\d\d)(?!\d)", lambda m: f"{self.say(m[1])} ແມັດ {self.say(m[2])}"),
            (r"(?<![A-Za-z\d.,-])(?<!\d/)[A-Z]?\d{1,3}[A-FNPQRSXZ](?![A-Za-z\d])", self.letters),
            (
                r"(?<![A-Za-z\d.,-])(?<!\d[ /])(?:[A-Za-z]-?\d{1,3}|\d[GgKkDd])(?![A-Za-z\d]|[.,]\d)(?! ?(?:ກີບ|ບາດ))",
                self.letters,
            ),
            (START + self.quantity("1") + r" ?(?:-|–|—|~) ?" + self.quantity("2") + r"(?![\d%-]|/\d)", self.ranged),
            (rf"(?<![\w{LAO}\d)])[-−–]" + self.quantity(), self.below_zero),
            # "ໂຄວິດ-19", "ໂຄວິດ - 19", "LVD-06".
            (r"(?i)(?<=ໂຄວິດ|covid) ?[-–] ?(19)(?!\d)", lambda m: " " + self.say(m[1])),
            (rf"(?<=[A-Za-z{LAO}])-(\d+)(?![\d.,]\d|\d)", lambda m: " " + self.value(m[1])),
            (START + self.quantity(), self.amount),
            (r"(?<=[A-Za-z])\+(?=\d)", lambda _: " ບວກ "),
            # "500+ ຄົນ": more than so many.
            (
                rf"(?<=\d)(?: ?\+|\+ )(?=[{LAO}])(?!{spelled(ADDED)})",
                lambda m: None if PLUS_KEPT.search(ahead(m.string, m.start())) else "ກວ່າ ",
            ),
            (rf"(?<=[\d{LAO}]) ?\+(?=[{LAO}])", lambda _: " ບວກ "),
            (r"(?<=\d) ?\+(?!\d)", lambda _: " ບວກ"),
            (rf" ?/ ?({any_of(PER)}|{any_of(UNITS)}|{spelled(COUNTED)})", self.per),
            (rf"(?:(?<=ກີບ)|(?<=ບາດ)|(?<=ໂດລາ)) ?/ ?(?=[{LAO}])", lambda _: " ຕໍ່ "),
            (rf"(?<=\d) ?/ ?({CONSONANT}{{1,7}}(?:[.-]{CONSONANT}{{1,7}})*){END}", self.office),
            (rf"(?<=\d)(?: / |/)(?=[{LAO}\d])", lambda _: " ທັບ "),
            (
                rf"(?<![\w{LAO}./])(?:{'|'.join(sorted(ALONE, key=len, reverse=True))})(?![\w{LAO}])",
                lambda m: ALONE[m[0]],
            ),
            (r"(?<!\w)#(?=\d)", lambda _: "ເບີ "),
            (r"(?<!\S)[xX×] ?(?=\d)(?!x(?:86|64))|(?<=\d)[xX×](?!\w)", lambda _: "ຄູນ "),
            (r"(?<!\S)[+=×÷<>≥≤±~≈](?: |(?=\d))|[≥≤±≈~](?=\d)", lambda m: SIGNS[m[0].strip()] + " "),
            (rf"(?<![{LAO}])ສ\.?ປ\.?ປ\.?(?: ?(?=ລາວ)|{END})", lambda _: "ສາທາລະນະລັດ ປະຊາທິປະໄຕ ປະຊາຊົນ "),
            (rf"(?<![{LAO}])ສ\.? ?(?=ອາເມ[ຣລຮ]ິກາ)", lambda _: "ສະຫະລັດ "),
            (r"(?<=ກ່ອນ) ?ຄ\. ?ສ(?:\.(?!\s*$))?", lambda _: " " + SHORTS["ຄ.ສ"]),
            (
                rf"(?<![{LAO}])(ສ(?:\.?[ປສ])?)\.? ?(ຈີນ|ຫວຽດນາມ|ຄອງໂກ|ເກົາຫຼີ|ເກົາຫລີ)",
                lambda m: SHORTS.get(f"{m[1].replace('.', '')} {m[2].replace('ຫລ', 'ຫຼ')}"),
            ),
            (rf"(?<![{LAO}.])((?:(?:{TITLES})\. ?)+(?:(?:{TITLES}) )?)(?=[{LAO}])", self.titles),
            (rf"(?<![{LAO}.])(?:{shorts})(?![{LAO}])", self.short),
            # A doctor by degree, before a name; elsewhere the word is a plant.
            (rf"(?:(?<=ທ່ານ )|(?<=ຫາຍ |ຈານ |ນາງ ))ປອ(?= [{LAO}])", lambda _: SHORTS["ດຣ"]),
            (rf"(?<![{LAO}.\d])ປ\. ?(?=[{LAO}]{{2}})(?![{LAO}]\.)", lambda _: "ປະທານາທິບໍດີ "),
            (rf"(?<![{LAO}.\d])([ທນບມຂຖ])\. ?(?=[{LAO}]{{2}})(?![{LAO}]\.)", lambda m: BEFORE_NAME[m[1]] + " "),
            (r"(?<!\w)(?:US\$|USD|LAK|THB|₭|€|฿)(?![\w/])", lambda m: MONEY[m[0]]),
            (r"(?i)(?<!\w)tel(?=[ .:]*\+?\d)", lambda _: "ໂທ"),
            (r"(?<!\w)N[oº°]\. ?(?=\d)|№ ?", lambda _: "ເລກທີ "),
            (rf"(?<![\w{LAO}.]){CONSONANT}{{3,7}}(?![\w{LAO}.])", self.initials),
            (rf"(?<=\(){CONSONANT}{{2,7}}(?:-{CONSONANT}{{2,7}})?(?=\))", self.initials),
            (r"\d+(?:[.,]\d+)?", lambda m: self.value(m[0])),
        ]

    def say(self, number: int | str) -> str:
        n = int(number)
        if not n:
            return ZERO
        out = ""
        for size, name in (
            (10**9, BILLION),
            (10**6, MILLION),
            (10**5, HUNDRED_THOUSAND),
            (1000, THOUSAND),
            (100, HUNDRED),
        ):
            if n >= size:
                out, n = out + self.say(n // size) + name, n % size
        if n == 1 and out.endswith(HUNDRED):
            return out + "ເອັດ"
        return out + (self.count(n) if n else "")

    def spell(self, digits: str) -> str:
        return " ".join(self.say(digit) for digit in digits if digit.isdigit())

    def digits(self, m: re.Match[str]) -> str:
        return self.spell(m[0])

    def groups(self, text: str) -> str:
        """Digit by digit, with a pause where the number has a gap or people make one."""
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and len(parts[0]) > 7:
            d = parts[0]
            cut = 3 if d[0] == "0" else len(d) - 8
            pieces = [d[:cut], d[cut:-4], d[-4:]] if len(d) < 14 else [d[i : i + 4] for i in range(0, len(d), 4)]
            parts = [p for p in pieces if p]
        return "ບວກ " * text.startswith("+") + ", ".join(self.spell(p) for p in parts)

    def value(self, text: str, *, decimal: bool = False) -> str:
        written = text = text.replace(" ", "")
        if not decimal:
            if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", text):
                text = text.replace(".", "")
            elif re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", text):
                text = text.replace(",", "")
        whole, _, rest = text.replace(",", ".").partition(".")
        if len(whole) > 7 and whole == written:
            # Nobody writes a count this long without points.
            return self.groups(whole)
        if len(whole) > 1 and whole[0] == "0" and not rest:
            return self.spell(whole)
        return self.say(whole) + (POINT + self.spell(rest).replace(" ", "") if rest else "")

    @staticmethod
    def number(text: str) -> float:
        text = re.sub(r"[.,](?=\d{3}(?!\d))", "", text.replace(" ", "")).replace(",", ".")
        return float(text) if text.count(".") < 2 else 0.0

    # Numbers with units.

    @staticmethod
    def quantity(tag: str = "") -> str:
        """The shape of "$5", "50k", "1.5 ລ້ານ USD", "5kg"."""
        return (
            rf"(?P<before{tag}>{CURRENCY})?(?P<num{tag}>{NUM})"
            rf"(?:(?P<k{tag}>[kKM]|bn)(?![A-Za-z0-9])|(?P<gap{tag}> ?)(?P<big{tag}>{BIG}))?"
            rf"(?:(?! [\"”″]) ?(?P<unit{tag}>{UNIT}))?"
        )

    def unit(self, unit: str, num: str, before: str) -> str:
        if UNITS.get(unit) == "ຊມ":
            # The same two letters are hours and centimetres.
            if LONG.search(before):
                return "ຊັງຕີແມັດ"
            short = self.number(num) <= 12 or self.number(num) in {24, 36, 48, 72}
            return "ຊົ່ວໂມງ" if short or WORKING.search(before) else "ຊັງຕີແມັດ"
        if unit == "ກ" and self.number(num) < 1000 and not PRICED.search(before):
            return "ກຣາມ"
        return UNITS.get(unit) or MONEY[unit]

    def amount(self, m: re.Match[str], tag: str = "") -> Said:
        text, before, end = m.string, ahead(m.string, m.start()), m.end(f"unit{tag}")
        unit, num, big = m[f"unit{tag}"], m[f"num{tag}"], m[f"big{tag}"]
        if unit and (
            (unit in "ບມ" and PLACE_AFTER.match(text, end) and not PRICED.search(before) and not LONG.search(before))
            or (unit == '"' and quoted(ahead(text, end - 1).rpartition("\n")[2]))
            or (unit == "”" and "“" in ahead(text, end))
        ):
            unit, end = "", m.start(f"unit{tag}")
            end -= text[end - 1] == " "
        else:
            end = m.end()
        if m[f"k{tag}"] in {"k", "K"} and num in {"3", "5", "10", "15", "21", "42"} and RUN.search(before):
            said = f"{self.say(num)} {UNITS['km']}"
        elif m[f"k{tag}"]:
            said = self.say(round(self.number(num) * SHORT_BIG[m[f"k{tag}"]]))
        elif re.fullmatch(r"0\d", num) and (unit or COUNT_WORD.search(before) or re.match(rf" ?[{LAO}]", text[end:])):
            # Papers write "05 ບ້ານ" and "ຄັ້ງທີ 09".
            said = self.spell(num) if NUMBERED.search(before) else self.say(num)
        else:
            # "1.900 ພັນລ້ານ" is not a thousand thousands.
            said = self.value(num, decimal=unit == "%" or bool(big and big[0] not in "ລຕ" and num.count(".") == 1))
        if big:
            said += (" " if m[f"gap{tag}"] else "") + big
        if m[f"before{tag}"]:
            said += " " + MONEY[m[f"before{tag}"].strip()]
        if unit:
            said += " " + self.unit(unit, num, before)
        return said, end

    def ranged(self, m: re.Match[str]) -> Said:
        first, second = self.amount(m, "1"), self.amount(m, "2")
        if re.fullmatch(r"\d{3}-\d{3}", m[0]) and re.search(r"[A-Za-z] ?$", ahead(m.string, m.start())):
            # "Boeing 737-800" is a name.
            return f"{first[0]} {second[0]}", second[1]
        return f"{first[0]} ຫາ {second[0]}", second[1]

    def below_zero(self, m: re.Match[str]) -> Said:
        """A minus, but not the dash of a list."""
        line = m.string.rfind("\n", 0, m.start()) + 1
        if m.start() == line and not re.match(r" ?(?:ອົງສາ|[°º℃%])", m.string[m.end("num") :]):
            return None
        said, end = self.amount(m)
        return f"ລົບ{said}", end

    def per(self, m: re.Match[str]) -> Said:
        before, what = ahead(m.string, m.start()), m[1]
        if not re.search(r"\d[^\n]{0,25}$|(?:ກີບ|ບາດ|ໂດລາ|₭|\$|%|USD|LAK) ?$", before):
            return None
        if before.endswith("ວັນ") and what == "ເດືອນ":
            return None
        return " ຕໍ່ " + (PER.get(what) or UNITS.get(what) or what)

    # Times and dates.

    def clock(self, hour: str, minute: str | None, half: str | None) -> str:
        n = int(hour)
        said = self.say(n) + "ໂມງ"
        if minute and int(minute):
            said += f"{self.say(minute)}ນາທີ" + " ຕອນ" * bool(half)
        if not half:
            return said
        if half[0] in "aA":
            return said + ("ທ່ຽງຄືນ" if n == 12 else "ເຊົ້າ")
        return said + ("ທ່ຽງ" if n == 12 else "ບ່າຍ" if n < 4 else "ແລງ" if n < 8 else "ກາງຄືນ")

    def lasting(self, hours: str, minutes: str | None) -> str:
        return f"{self.say(hours)}ຊົ່ວໂມງ" + (f"{self.say(minutes)}ນາທີ" if minutes and int(minutes) else "")

    def time(self, m: re.Match[str]) -> Said:
        g, before = m.groupdict(), ahead(m.string, m.start())
        ends = [o.strip() for o in (g["o1"], g.get("o2")) if o]
        ranged = g.get("h2") is not None
        if re.search(r"\d\.\d", m[0]) and not ends:
            measured = re.match(rf" ?(?:{UNIT}|{BIG}|{spelled(COUNTED)})", m.string[m.end() : m.end() + 20])
            if measured or not (TIMED if ranged else AT_TIME).search(before):
                return None
        first, second = g["m1"] or g["n1"], g.get("m2") or g.get("n2")
        if "ຊົ່ວໂມງ" in ends or (LASTING.search(before) and not ranged and not ends):
            return self.lasting(g["h1"], first) + (f" ຫາ {self.lasting(g['h2'], second)}" if ranged else "")
        said = self.clock(g["h1"], first, g["half1"])
        return f"{said} ຫາ {self.clock(g['h2'], second, g['half2'])}" if ranged else said

    def minutes(self, m: re.Match[str]) -> Said:
        """Minutes and seconds: the time of a run, the length of a clip."""
        before = ahead(m.string, m.start())
        long = int(m[1]) > 24 and int(m[1]) < 60
        if not (long and RACED.search(before)) and not (LASTING.search(before) and CLIP.search(before)):
            return None
        return f"{self.say(m[1])}ນາທີ" + (f"{self.say(m[2])}ວິນາທີ" if int(m[2]) else "")

    def from_hour(self, m: re.Match[str]) -> str:
        return f"{self.say(m['h'])} ຫາ {self.clock(m['h1'], m['m1'], m['half1'])}"

    def to_hour(self, m: re.Match[str]) -> str:
        return f"{self.clock(m[1], m[2], None)} ຫາ {self.say(m[3])}"

    def long_time(self, m: re.Match[str]) -> str:
        runs = m[4] or m[1].strip("0") == "" or LASTING.search(ahead(m.string, m.start()))
        said = self.lasting(m[1], m[2]) if runs else self.clock(m[1], m[2], None)
        return said + (f"{self.say(m[3])}ວິນາທີ" if int(m[3]) else "")

    def year(self, year: str) -> str:
        n = int(year)
        return "ປີ" + self.say(n + (0 if len(year) > 2 else 2000 if n < 50 else 1900))

    @staticmethod
    def day_word(m: re.Match[str]) -> str:
        return "" if DAY_WORD.search(ahead(m.string, m.start())) else "ວັນທີ "

    def date(self, m: re.Match[str]) -> Said:
        g = m.groupdict()
        day, month, year, first = int(g["d"]), int(g["mo"]), g.get("y"), g.get("d0")
        if not (1 <= day <= 31 and 1 <= month <= 12):
            return None
        before, after = ahead(m.string, m.start()), m.string[m.end() : m.end() + 20]
        named = DAY_WORD.search(before)
        if not year and not named:
            if (day, month) == (24, 7) and not first:
                return "ຊາວສີ່ ຊົ່ວໂມງ ເຈັດ ມື້"
            likely = first or ((day, month) not in FRACTIONS and not RATED.search(before))
            if SLASHED.search(before) or PARTED.match(after) or not (likely or DATED.search(before)):
                return None
        said = f"{self.say(first)} ຫາ " if first else ""
        said += f"{self.say(day)} ເດືອນ{self.say(month)}" + (f" {self.year(year)}" if year else "")
        return self.day_word(m) + said

    def dates(self, m: re.Match[str]) -> Said:
        if max(int(m["m0"]), int(m["mo"])) > 12 or max(int(m["d0"]), int(m["d"])) > 31:
            return None
        said = f"{self.day_word(m)}{self.say(m['d0'])} ເດືອນ{self.say(m['m0'])}"
        said += f" {self.year(m['y0'])}" if m["y0"] else ""
        said += f" ຫາ ວັນທີ {self.say(m['d'])} ເດືອນ{self.say(m['mo'])}"
        return said + (f" {self.year(m['y'])}" if m["y"] else "")

    def days(self, m: re.Match[str]) -> Said:
        return f"{self.say(m[1])} ຫາ {self.say(m[2])}" if max(int(m[1]), int(m[2])) < 32 else None

    def english_date(self, m: re.Match[str], day: str, month: str, year: str) -> Said:
        if not 1 <= int(day) <= 31:
            return None
        number = ENGLISH_MONTHS.index(month[:3]) + 1
        return f"{self.day_word(m)}{self.say(day)} ເດືອນ{self.say(number)} {self.year(year)}"

    def english_ordinal(self, m: re.Match[str]) -> str:
        return "ທີ " * (not DAY_WORD.search(ahead(m.string, m.start()))) + self.say(m[1][:-2])

    def month(self, m: re.Match[str]) -> Said:
        if not 1 <= int(m[1]) <= 12:
            return None
        word = "" if re.search("ເດືອນ ?$", ahead(m.string, m.start())) else "ເດືອນ"
        return f"{word}{self.say(m[1])} {self.year(m[2])}"

    def school_year(self, m: re.Match[str]) -> Said:
        """The seasons of "2017-18"."""
        return f"{self.say(m[1])} ຫາ {self.say(m[2])}" if int(m[2][-2:]) == int(m[1][2:]) + 1 else None

    # Numbers that belong together.

    def version(self, m: re.Match[str]) -> Said:
        parts = m[0].split(".")
        network = len(parts) == 4 and max(map(int, parts)) < 256 and parts[-1] != "000"
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", m[0]) and not network:
            return None
        return f" {POINT} ".join(self.say(part) for part in parts)

    def slash(self, m: re.Match[str]) -> Said:
        a, b, before = m[1], m[2], ahead(m.string, m.start())
        if pressure := re.compile(" ?mmHg(?![A-Za-z])").match(m.string, m.end()):
            return f"{self.value(a)} ທັບ {self.value(b)} {UNITS['mmHg']}", pressure.end()
        first, second = self.number(a), self.number(b)
        plain = not re.search("[.,]", a + b)
        if not SLASHED.search(before):
            if first <= second and (
                (b in {"5", "10"} and not plain) or (b in {"5", "10", "20", "100"} and RATED.search(before))
            ):
                return f"{self.value(a)} ເຕັມ {self.value(b)}"
            if plain and first < second <= 100:
                return f"{self.value(a)}ສ່ວນ{self.value(b)}"
        return f"{self.value(a)} ທັບ {self.value(b)}"

    def score(self, m: re.Match[str]) -> Said:
        first, second = int(m[1]), int(m[2])
        # "6-4, 3-6": one set after another.
        before = re.sub(r"(?:\d{1,3} ?[-–] ?\d{1,3}(?:, ?| (?:ແລະ )?))+$", "", ahead(m.string, m.start()))
        if first < second and NO_SCORE.match(m.string, m.end()):
            return None
        if (0 < first < second or (max(first, second) > 30 and first != second)) and not SCORE.search(before):
            return None
        return f"{self.say(first)} ຕໍ່ {self.say(second)}"

    def verse(self, m: re.Match[str]) -> str:
        said = f"{m[1]} ບົດ {self.say(m[3])} ຂໍ້ {self.say(m[4])}"
        return said + (f"{', ' if m[5] == ',' else ' ຫາ '}{self.say(m[6])}" if m[6] else "")

    def sums(self, m: re.Match[str]) -> Said:
        if not re.search(r"[=+×÷*]|(?<![A-Za-z])[xX](?![A-Za-z])", m[0]):
            return None
        before = ahead(m.string, m.start()) + "ຂະໜາດ"
        out = []
        for num, unit, sign in re.findall(rf"({NUM})(?: ?({UNIT}))?|([^\d\s])", m[0]):
            unit_said = f" {self.unit(unit, num, before)}" if unit else ""
            out.append(SIGNS[sign] if sign else self.value(num) + unit_said)
        return " ".join(out)

    # Numbers that are names.

    def phone(self, m: re.Match[str]) -> Said:
        text, before = m[0], ahead(m.string, m.start())
        d, bare = re.sub(r"\D", "", text), text.lstrip("(")
        asked = PHONE_WORD.search(before)
        if not 8 <= len(d) <= 13 or (re.fullmatch(r"[1-9]\d{0,2}(?:[ .]\d{3})+", bare) and not asked):
            return None
        if re.fullmatch(
            r"\d\d? ?([/.-]) ?\d\d? ?\1 ?\d{4}|\d{4}-\d\d-\d\d|[012]?\d\.[0-5]\d ?- ?[012]?\d\.[0-5]\d"
            r"|(?:19|20)\d\d ?- ?(?:19|20)\d\d",
            bare,
        ):
            return None
        if re.match(rf" ?{UNIT}", m.string[m.end() : m.end() + 12]) and text[0] not in "+0":
            return None
        shaped = (
            text[0] == "+"
            or bare[0] == "0"
            or d.startswith("856")
            or (len(d) == 10 and re.match(r"20[ -]?[25789]\d{3}", bare))
            or re.fullmatch(r"[2579]\d{3}[ -]\d{4}|[2579]\d[ -]\d{3}[ -]\d{3}", bare)
        )
        return self.groups(text) if shaped or asked else None

    def code(self, m: re.Match[str]) -> Said:
        word = CODE_WORD.search(ahead(m.string, m.start()))
        if not word or (re.fullmatch(r"(?:19|20)\d\d(?:-(?:19|20)\d\d)?", m[0]) and len(word[0]) > 12):
            return None
        return self.groups(m[0])

    def long_code(self, m: re.Match[str]) -> Said:
        if len(re.sub(r"\D", "", m[0])) > 9 and not re.fullmatch(r"[1-9]\d{0,2}(?: \d{3})+", m[0]):
            return self.groups(m[0])
        return self.code(m)

    def spaced_code(self, m: re.Match[str]) -> Said:
        """The number of a card or a meeting, but not the columns of a table."""
        parts = m[0].split(" ")
        cards = all(len(part) == 4 and part[:2] not in {"19", "20"} for part in parts)
        coded = CODE_WORD.search(ahead(m.string, m.start())) and sum(map(len, parts)) > 7
        return self.groups(m[0]) if cards or coded else None

    def short_code(self, m: re.Match[str]) -> Said:
        return self.groups(m[0]) if SECRET.search(ahead(m.string, m.start())) else None

    def short_phone(self, m: re.Match[str]) -> Said:
        # "1165, 166" and "1191 ຫຼື 1195" are more than one.
        before = re.sub(r"(?:\d{3,4}(?:, ?| ?/ ?| ?(?:ຫຼື|ຫລື|ແລະ) ?))+$", "", ahead(m.string, m.start()))
        helps = HELP.search(before) and not re.match(" ?ກວ່າ", m.string[m.end() :])
        return self.spell(m[0]) if helps or SHORT_PHONE.search(before) else None

    def dialled(self, m: re.Match[str]) -> str:
        names = {"*": "ດາວ", "#": "ສີ່ຫຼ່ຽມ"}
        return (" " if m[0][0] == " " else "") + " ".join(names.get(c) or self.say(c) for c in m[0].strip())

    def room(self, m: re.Match[str]) -> Said:
        return self.spell(m[0]) if ROOM.search(ahead(m.string, m.start())) else None

    def flight(self, m: re.Match[str]) -> Said:
        if m[1] == "QV" or CODE_WORD.search(ahead(m.string, m.start())):
            return f"{m[1]} {self.spell(m[2])}"
        return None

    def plate(self, m: re.Match[str]) -> str:
        return f"{m[1]}{self.named(m[2])} {self.spell(m[3])}"

    @staticmethod
    def roman_number_of(text: str) -> int:
        n = from_roman(text)
        return n if roman(n) == text else 0

    def roman_number(self, m: re.Match[str]) -> Said:
        n = self.roman_number_of(m[2])
        return m[1] + self.say(n) if n else None

    def school_class(self, m: re.Match[str]) -> str:
        level = {"ມ": "ມັດທະຍົມປີທີ ", "ປ": "ປະຖົມປີທີ "}[m[1]]
        return level + self.say(m[2]) + (f" ທັບ {self.say(m[3])}" if m[3] else "")

    def letters(self, m: re.Match[str]) -> Said:
        """A letter beside a number is named: "A4", "4G", "B12"."""
        screen = m[0] in {"4K", "8K"} and not PRICED.search(ahead(m.string, m.start()))
        if re.fullmatch(r"\d[kKg]", m[0]) and not screen:
            return None
        parts = re.findall(r"[A-Za-z]|\d+", m[0])
        return " ".join(LETTERS[part.upper()] if part.isalpha() else self.value(part) for part in parts)

    # Short forms.

    @staticmethod
    def named(letters: str) -> str:
        """The names of Lao letters."""
        return " ".join(f"{letter}ໍ" for letter in letters if letter not in ".-")

    def office(self, m: re.Match[str]) -> str:
        """After the number of a paper stands the office: "118/ລບ"; an unknown one is read letter by letter."""
        return " ທັບ " + (OFFICES.get(m[1]) or self.named(m[1]))

    def initials(self, m: re.Match[str]) -> Said:
        """Letters without a vowel are no word, but "ຂອງ" and "ສວນ" have one."""
        word = m[0]
        if len(set(word)) == 1 or "ອ" in word[1:] or re.search(r"ວ[ກງດນບມຍຣລ]", word[1:]):
            return None
        return self.named(word)

    @staticmethod
    def titles(m: re.Match[str]) -> str:
        return " ".join(SHORTS[f"{title}."] for title in re.findall(TITLES, m[0])) + " "

    @staticmethod
    def short(m: re.Match[str]) -> Said:
        word = m[0].replace("ຫລ", "ຫຼ")
        said = SHORTS.get(word) or SHORTS[re.sub("[ .]{1,2}", " ", word)]
        if word[-1] == "." and not m.string[m.end() : m.end() + 9].strip():
            # The last full stop ends the sentence too.
            return said, m.end() - 1
        return said
