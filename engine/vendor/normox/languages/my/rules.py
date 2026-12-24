"""Burmese: no spaces between words and no endings, so the signs next to a number tell how it is said.

Many web pages are written in Zawgyi, an old font that puts other letters on the places Unicode has for Burmese.
Their lines are turned into Unicode first: a voice cannot read them as they are.
"""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, LAKH, SHORTS, PER = (DATA[name] for name in ("units", "money", "lakh", "shorts", "per"))
MONTHS, ENGLISH, ROUND, RATES = (DATA[name] for name in ("months", "english_months", "round", "rates"))
EN_MONTH = "|".join(sorted(ENGLISH, key=len, reverse=True))
MONTH_NAMES = {number: name for name, number in reversed(MONTHS.items())}
KYAT, DOLLAR = "ကျပ်", "ဒေါ်လာ"

# Zawgyi signs that stand for one or more Unicode signs. The joiner U+1039 comes before a letter written below another.
ZAWGYI = {
    0x1033: "\u102f", 0x1034: "\u1030", 0x1039: "\u103a", 0x103A: "\u103b", 0x103B: "\u103c", 0x103C: "\u103d",
    0x103D: "\u103e", 0x105A: "\u102b\u103a", 0x1060: "\u1039က", 0x1061: "\u1039ခ", 0x1062: "\u1039ဂ",
    0x1063: "\u1039ဃ", 0x1065: "\u1039စ", 0x1066: "\u1039ဆ", 0x1067: "\u1039ဆ", 0x1068: "\u1039ဇ",
    0x1069: "\u1039ဈ", 0x106A: "ဉ", 0x106B: "ည", 0x106C: "\u1039ဋ", 0x106D: "\u1039ဌ", 0x106E: "ဍ\u1039ဍ",
    0x106F: "ဍ\u1039ဎ", 0x1070: "\u1039ဏ", 0x1071: "\u1039တ", 0x1072: "\u1039တ", 0x1073: "\u1039ထ",
    0x1074: "\u1039ထ", 0x1075: "\u1039ဒ", 0x1076: "\u1039ဓ", 0x1077: "\u1039န", 0x1078: "\u1039ပ", 0x1079: "\u1039ဖ",
    0x107A: "\u1039ဗ", 0x107B: "\u1039ဘ", 0x107C: "\u1039မ", 0x107D: "\u103b", 0x107E: "\u103c", 0x107F: "\u103c",
    0x1080: "\u103c", 0x1081: "\u103c", 0x1082: "\u103c", 0x1083: "\u103c", 0x1084: "\u103c", 0x1085: "\u1039လ",
    0x1086: "ဿ", 0x1087: "\u103e", 0x1088: "\u103e\u102f", 0x1089: "\u103e\u1030", 0x108A: "\u103d\u103e",
    0x108B: "\u1064\u102d", 0x108C: "\u1064\u102e", 0x108D: "\u1064\u1036", 0x108E: "\u102d\u1036", 0x108F: "န",
    0x1090: "ရ", 0x1091: "ဏ\u1039ဍ", 0x1092: "ဋ\u1039ဌ", 0x1093: "\u1039ဘ", 0x1094: "\u1037", 0x1095: "\u1037",
    0x1096: "\u1039တ\u103d", 0x1097: "ဋ\u1039ဋ",
}  # fmt: skip
# In Zawgyi the sign U+1039 kills a vowel and stands before no letter; in Unicode U+103A does, and Zawgyi has "ျ" there.
IN_ZAWGYI = re.compile(
    "\u1039(?![\u1000-\u1021])|(?<![\u1000-\u109f])\u1031|[\u1033\u1034\u105a\u1060-\u1093\u1096\u1097]"
)
IN_UNICODE = re.compile("[ကင-စညတနပ]\u103a|\u1037\u103a|\u1031[\u102b\u102c\u1037\u1038]")
# Letters of Shan and Karen in Unicode, on places where Zawgyi has letters that cannot begin a word, and the sign U+1035
# of another old font.
IN_OTHERS = re.compile(
    "(?<![\u1000-\u109f])[\u1060-\u1063\u1065-\u1069\u106c\u106d\u1070-\u107c]|[\u1075-\u1081]\u103a|\u1035"
)
# The order Unicode wants the signs of a letter in.
ORDER = (
    "\u103b\u103c\u103d\u103e\u1031\u102d\u102e\u1032\u1033\u1034\u1035\u102f\u1030\u102b\u102c\u1036\u1037\u103a\u1038"
)
# A letter with all its signs, after the turn: "ေ" and "ြ" are still before the letter they belong to.
SYLLABLE = re.compile(
    "((?:\u1031[\u103b\u103c]?|\u103c\u1031?)*)([\u1000-\u102a\u103f\u1040\u104e])"
    f"((?:\u1039[\u1000-\u1021]|[{re.sub('[\u1031\u103c]', '', ORDER)}\u1064])*)"
)
# "ဈ", "ဩ", and the two words "ယောက်ျား" and "ကျွန်ုပ်", where signs stand after a letter that ends a syllable.
SPELLINGS = {
    "စ\u103b": "ဈ",
    "သ\u103c": "ဩ",
    "က\u103b\u102c\u103a\u1038": "က\u103a\u103b\u102c\u1038",
    "န\u102f\u103a": "န\u103a\u102f",
}
KINZI = "\u1004\u103a\u1039"
LETTER = "[\u1000-\u103f\u104c-\u109f]"
# A letter that only ends a syllable: "က်".
FINAL = "[\u1000-\u1021]\u1037?[\u1039\u103a]"
# A syllable is over here.
END = f"(?![\u102b-\u103e]|{FINAL})"
N = r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d{1,2}(?:,\d{2})+,\d{3}(?!\d)|\d+(?:\.\d+)?)"
START = r"(?<![\dA-Za-z])(?<!\d[.,:/-])"
DASH = " ?(?:[-–—~]|to|မှ) ?"
NO_LATIN = r"(?![A-Za-z\d²³])"


def either(words: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


def closed(words: Iterable[str]) -> str:
    """Any of the words, and no longer word that only begins like one."""
    latin = [word for word in words if not re.search(LETTER + "$", word)]
    own = [word for word in words if word not in latin]
    return "(?:" + "|".join([either(latin) + NO_LATIN] * bool(latin) + [either(own) + END] * bool(own)) + ")"


UNIT, CASH, EACH, LAKHS = closed(UNITS), closed([word for word in MONEY if word != "ိ"]), closed(PER), closed(LAKH)
# The sign of the kyat is the vowel "ိ", which no letter follows.
CASH = f"(?:{CASH}|ိ(?!{LETTER}))"
MONTH = either(MONTHS)
DAY = f"(?: ?(ရက်နေ့|ရက်|နေ့){END})?"
YEAR = r"((?:1[89]|20)\d\d)"
AM_PM = r"(?:([AaPp])\.?[Mm]\.?(?![A-Za-z]))"
PART_OF_DAY = re.compile("(?:မနက်|မနက်ခင်း|နံနက်|နံနက်ခင်း|နေ့လယ်|နေ့လည်|မွန်းလွဲ|ညနေ|ညနေခင်း|ည|သန်းခေါင်|ဝေလီဝေလင်း)(?:ပိုင်း)? ?$")
CODE_BEFORE = re.compile(
    r"(?i)(?:ဖုန်း(?:နံပါတ်|နံပတ်|အမှတ်|ဆက်ရန်|ခေါ်ရန်)?|hotline|code|ကုဒ်|OTP|PIN|password|\bID|စာတိုက်သင်္ကေတ|အကောင့်(?:နံပါတ်)?"
    r"|ကတ်နံပါတ်|မှတ်ပုံတင်(?:အမှတ်)?|စကားဝှက်)(?: ?(?:က|မှာ|is))?[\s:.()-]{0,4}$"
)
# After these a long number is a name, not an amount, also with other words between.
LONG_CODE_BEFORE = re.compile(
    r"(?i)(?:ထီ(?!း)|လက်မှတ်နံပါတ်|နံပါတ်|အော်ဒါ|ဘောက်ချာ|\b(?:ticket|order|meeting|account|acc|no|OTP|code|ID)\b)"
    r"(?:(?!လူဦးရေ|စုစုပေါင်း|ဈေး|စျေး|ဖိုး)[^။၊,\n\d]|\d{5,}){0,30}$"
)
PEOPLE_BEFORE = re.compile("(?:လူဦးရေ|စုစုပေါင်း)[^\\d။]{0,15}$")
ORDER_BEFORE = re.compile("(?:အမှတ်|အမိန့်|ကြေညာချက်|ဥပဒေ|ညွှန်ကြားချက်|လုပ်ထုံးလုပ်နည်း|ပုဒ်မ)[^\\d.။]{0,8}$")
ADDRESS_BEFORE = re.compile(r"(?i)(?:အမှတ်|တိုက်|အခန်း|\bno\.?|အိမ်|ခြံ)[ :()-]*$")
RATING_BEFORE = re.compile("(?i)(?:အမှတ်|ရမှတ်|rating|ပေး)[ :-]*$")
DAY_BEFORE = re.compile("(?:နေ့|ရက်|ရက်စွဲ|[Dd]ate|နေ့က)[ :-]*$")
TIME_BEFORE = re.compile(r"(?:အချိန်|ဖွင့်ချိန်|ပိတ်ချိန်|ထွက်ချိန်|ရောက်ချိန်|စချိန်)[ :-]*(?:\d{1,2}[.:]\d\d ?[-–] ?)?$")
PRICE_BEFORE = re.compile("(?:ဈေး|စျေး|နှုန်း|ကျပ်|ဒေါ်လာ|ရွှေ|အညွှန်းကိန်း)[^။]{0,30}$")
TIME_AFTER = re.compile(" ?(?:မှာ|တွင်) ?(?:ထွက်|ဆိုက်|ဖွင့်|ပိတ်|တွေ့|ဆုံ)")
SETS_NEAR = re.compile(r"(?i)(?:တင်းနစ်|ဘော်လီဘော|ကြက်တောင်|စားပွဲတင်|\bset\b)(?:(?!အသက်)[^။])*$")
SCORE_BEFORE = re.compile(r"(?:ဂိုး|ပွဲ|သရေ|အနိုင်|ရလဒ်|အသင်း)[^\d]{0,8}$")
SCORE_AFTER = re.compile(" ?(?:ဂိုး|နဲ့|ဖြင့်|သရေ|အနိုင်|ရှုံး)")
COUNTED_AFTER = re.compile(" ?(?:စောင်|လုံး|စီး|အုပ်|ယောက်|ဦး|သင်း|ဖွဲ့|ပွဲ|ကြိမ်|ခု|နှစ်|လ|ပတ်|ရက်|နာရီ|မိနစ်|ကျပ်|သိန်း)" + END)
LAND_NEAR = re.compile("(?:ပေ|မြေ|ခြံ|တိုက်ခန်း|အိမ်|အကျယ်|ကွက်)[^\\d။]{0,20}$")
# After these a ten is counted by itself, not with the word behind it.
AMOUNT_BEFORE = re.compile(r"(?:သိန်း|သန်း|ကျပ်|ဒေါ်လာ|သောင်း|နံပါတ်|အမှတ်) ?\(?$")
SIGNS = {
    "+": "အပေါင်း", "-": "အနုတ်", "−": "အနုတ်", "–": "အနုတ်", "x": "အမြှောက်", "×": "အမြှောက်", "*": "အမြှောက်",
    "÷": "အစား", "/": "အစား", "=": "ညီမျှခြင်း",
}  # fmt: skip


def from_zawgyi(line: str) -> str:
    line = SYLLABLE.sub(_ordered, line.translate(ZAWGYI))
    for typed, right in SPELLINGS.items():
        line = line.replace(typed, right)
    return line


def _ordered(found: re.Match[str]) -> str:
    before, letter, after = found.groups()
    below = "".join(re.findall("\u1039[\u1000-\u1021]", after))
    signs = set(before + re.sub("\u1039[\u1000-\u1021]", "", after))
    kinzi = KINZI if "\u1064" in signs else ""
    signs.discard("\u1064")
    if letter == "ဥ":
        letter = "ဉ" if "\u103a" in signs else "ဦ" if "\u102e" in signs else letter
        signs -= {"\u102e"} if letter == "ဦ" else set()
    if letter == "၎" and not signs:
        letter = "၎င်း"
    return kinzi + letter + below + "".join(sorted(signs, key=ORDER.index))


def right_letters(text: str) -> str:
    """The letters "ဝ" and "ရ" where people typed the digits "၀" and "၇" that look the same, and the other way round."""
    text = re.sub(
        rf"(?<=\d)ဝ+{END}|(?<=\d[.,])ဝ+{END}|(?<!{LETTER})ဝ{{1,8}}(?=\.?ဝ{{0,8}}\d)", lambda m: "၀" * len(m[0]), text
    )
    text = re.sub(
        rf"(?<![\d.,])(?:၀[ \u00a0]*|0[ \u00a0]+)(?=[\u102b-\u1037\u1039-\u103e]|{FINAL})"
        rf"|(?<={LETTER})၀(?![\d.,:း])"
        r"|(?<=[\u1000-\u1021]\.)၀(?=\.?[\u1000-\u1021])",
        "ဝ",
        text,
    )
    # Signs of old fonts in a line of Unicode, which would pass for digits of Shan.
    text = re.sub("(?<=[\u1000-\u103f])[\u1094\u1095]", "\u1037", text)
    text = re.sub("\u1090(?=[\u1000-\u103f])", "ရ", text)
    text = re.sub("\u1093(?=[\u1000-\u1021])", "\u103c", text)
    text = re.sub(rf"(?<!\d)၇(?=[\u102b-\u1037\u1039-\u103e]|{FINAL})", "ရ", text)
    text = re.sub("(ခံ|လို|သိ|တွေ့|ကြား|ပြော|သွား|ပေး|လုပ်|နေ|ယူ)၇(?=တော့|တယ်|တဲ့|မယ်|မည်|သည်)", r"\1ရ", text)
    text = re.sub(rf"(?<=[\d၀-၉])ရ(?!{LETTER})|(?<!{LETTER})ရ(?=[၀ဝ](?:ခန့်|ကျော်|ဦး|ယောက်|နှစ်))", "၇", text)
    text = re.sub("(?<=၇)ဝ(?=ခန့်|ကျော်|ဦး|ယောက်|နှစ်)", "၀", text)
    return text.replace("၄င်း", "၎င်း").replace("၄ င်း", "၎င်း")


def spell(digits: str) -> str:
    """Digit by digit in groups, as people say telephone numbers."""
    digits = re.sub(r"\D", "", digits)
    if len(digits) > 8 and digits.startswith("09"):
        return f"{ones(digits[:2])}, {spell(digits[2:])}"
    if len(digits) < 5:
        return ones(digits)
    size = 4 if len(digits) % 4 == 0 or len(digits) == 7 else 3
    parts = [digits[at : at + size] for at in range(0, len(digits), size)]
    if len(parts[-1]) == 1:
        parts[-2:] = [parts[-2] + parts[-1]]
    return ", ".join(ones(part) for part in parts)


DIGITS = ["သုည", "တစ်", "နှစ်", "သုံး", "လေး", "ငါး", "ခြောက်", "ခုနစ်", "ရှစ်", "ကိုး"]


def say(number: int) -> str:
    """The table of Unicode has "ခုနှစ်", which means a year, for seven, and puts the short tone at the wrong places."""
    if number >= 10**6:
        high, low = divmod(number, 10**6)
        if high >= 20 and high % 10 == 0 and not low:
            return f"သန်း{say(high)}"
        return f"{ten(say(high))}သန်း{say(low) if low else ''}"
    out, left = "", number
    for size, name in ((10**5, "သိန်း"), (10**4, "သောင်း"), (1000, "ထောင်"), (100, "ရာ"), (10, "ဆယ်")):
        part, left = divmod(left, size)
        if part:
            out += "" if size == 10 and part == 1 and left else DIGITS[part]
            # A word before a smaller number is said short.
            out += (name.replace("်", "့်") if name.endswith("်") else f"{name}့") if left and size <= 1000 else name
    return out + (DIGITS[left] if left or not number else "")


def ones(digits: str) -> str:
    return " ".join(DIGITS[int(digit)] for digit in digits)


def ten(words: str) -> str:
    """10 before a counting word is "ဆယ်", alone it is "တစ်ဆယ်"."""
    return "ဆယ်" if words == "တစ်ဆယ်" else words


def whole(number: str) -> int | None:
    number = number.replace(",", "")
    return int(number) if number.isdigit() else None


def is_round(number: str) -> bool:
    n = whole(number)
    return n is not None and n >= 20 and n % 10 == 0


def after(found: re.Match[str]) -> str:
    return found.string[found.end() : found.end() + 24]


def in_quotes(found: re.Match[str], sign: str) -> bool:
    """Whether a sign that may stand for feet or inches closes a quotation."""
    before = ahead(found.string, found.start())
    if sign in {"”", "’"}:
        opened = {"”": "“", "’": "‘"}[sign]
        return before.count(opened) > before.count(sign)
    return sign in {'"', "'"} and before.count(sign) % 2 == 1


class Rules(Steps):
    spaced = False
    signs: ClassVar[dict[int, str]] = str.maketrans("၀၁၂၃၄၅၆၇၈၉", "0123456789")

    def prepare(self, text: str) -> str:
        word = f" {self._and} "
        lines = [
            word.join(map(from_zawgyi, line.split(word)))
            if len(IN_ZAWGYI.findall(line)) > len(IN_UNICODE.findall(line.replace(word, "")))
            and not IN_OTHERS.search(line)
            else line
            for line in text.split("\n")
        ]
        return super().prepare(right_letters("\n".join(lines)))

    def value(self, number: str) -> str:
        front, _, rest = number.replace(",", "").partition(".")
        if len(front) > 15:
            return spell(front)
        return say(int(front)) + ("ဒသမ" + "".join(DIGITS[int(digit)] for digit in rest) if rest else "")

    def counted(self, number: str, unit: str) -> str:
        """A round number stands behind what it counts: "ပေငါးဆယ်"."""
        return f"{unit} {self.value(number)}" if is_round(number) else ten(self.value(number)) + unit

    def cash(self, number: str, unit: str) -> str:
        n = whole(number)
        if unit.endswith(DOLLAR) and re.fullmatch(r"[\d,]+\.\d\d", number):
            dollars, cents = number.split(".")
            return self.counted(dollars, unit) + (f" {ten(say(int(cents)))}ဆင့်" if int(cents) else "")
        if unit.endswith(DOLLAR):
            return self.counted(number, unit)
        if n is None or unit != KYAT or not 10**5 <= n < 10**10:
            return ten(self.value(number)) + unit
        lakhs, rest = divmod(n, 10**5)
        low = say(rest) if rest else ""
        if lakhs >= 20 and lakhs % 10 == 0:
            return f"{unit} သိန်း{say(lakhs)} {low}".rstrip()
        return f"{ten(say(lakhs))}သိန်း{low}{unit}"

    def date(self, day: int, month: int, year: int | None = None, tail: str | None = None) -> str | None:
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        said = f"{MONTH_NAMES[month]}လ {ten(say(day))}{'ရက်နေ့' if tail == 'နေ့' else tail or 'ရက်'}"
        return f"{say(year)}ခုနှစ် {said}" if year else said

    def clock(self, hour: int, minute: int, half: str | None, before: str) -> str | None:
        """`half` is the first letter of "am" or "pm"; it is not said if a part of the day stands before."""
        if hour > 24 or minute > 59:
            return None
        part = ""
        if half and not PART_OF_DAY.search(before):
            h = hour % 12 + 12 * (half in "pP")
            part = "ည " if h == 0 or h >= 19 else "မနက် " if h < 12 else "နေ့လယ် " if h < 16 else "ညနေ "
        end = "ခွဲ" if minute == 30 else f" {ten(say(minute))}မိနစ်" if minute else ""
        return f"{part}{ten(say(hour))}နာရီ{end}"

    def steps(self) -> Iterable[Step]:
        value = self.value
        measure = either([*DATA["measures"], *DATA["half_measures"]]) + END
        return [
            # Names of accounts, tags, files and pages stay.
            ((r"(?<![A-Za-z\d])@[A-Za-z_][\w.]*|#[A-Za-z_]\w*|(?<![\w-])[A-Za-z\d_-]+\.(?:pdf|docx?|xlsx?|jpe?g|png|mp[34]|zip|apk)"
             r"(?![A-Za-z])|(?<![A-Za-z\d.])[A-Za-z][A-Za-z\d-]*\.(?:com|net|org|mm|me|info|shop|gov|edu)(?:\.[a-z]{2})?"
             r"(?:/[!-~]*)?(?![A-Za-z])"), lambda m: m[0]),
            # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
            (r"(?<![A-Za-z\d])(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?![A-Za-z\d])",
             lambda m: re.sub(r"\d+", lambda run: f" {ones(run[0])} ", m[0]).strip()),
            # The number of a card, and names of accounts and betting sites: "Mike1234", "Fun88".
            (r"(?<![\d.,/-])(?!(?:19|20)\d\d )\d{4}(?: \d{4}){3}(?![ .,/-]?\d)", self._parts),
            (r"(?<=[a-z]{2})(?!(?:19|20)\d\d(?!\d)|\d+00(?!\d))\d{4,}(?![\w.,/-])", lambda m: " " + spell(m[0])),
            (r"(?:(?<=[A-Za-z]{2})|(?<=\bW))(?:88|77|99|66|888|777|999)(?![\w.])", lambda m: " " + ones(m[0])),
            # Telephone numbers, and codes such as "*131#".
            (r"(?<![\w*#])\*#?\d+(?:\*\d+)*#", self._star_code),
            (r"(?<!B)\+ ?\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5}(?!\d)", self._abroad),
            (START + r"09(?:[ .-]{0,2}\d{2,9}){1,4}(?![\d]|[.,:]\d)", self._mobile),
            (START + r"0\d{1,2}[ -]\d{3,4}[ -]?\d{2,4}(?!\d)", self._parts),
            (START + r"\(?[2-9]\d\d\)?[ -]\d{3}-\d{4}(?![\d-])", self._parts),
            # The number of a post office after its town, "Yangon 11181", "Denver, CO 80205".
            (r"(?:(?<=ရန်ကုန် )|(?<=မန္တလေး )|(?<=Yangon )|(?<=Mandalay )|(?<=Myanmar )|(?<=, [A-Z]{2} ))\d{5}(?![\d.,/-])",
             lambda m: None if COUNTED_AFTER.match(after(m)) or int(m[0]) % 1000 == 0 else ones(m[0])),
            (r"(?:(?<=အခန်း )|(?<=အခန်းနံပါတ် )|(?<=အခန်း)|(?<=အခန်းနံပါတ်)|(?<=[Rr]oom ))\d{3,4}(?![\d.,/-])",
             lambda m: None if COUNTED_AFTER.match(after(m)) or int(m[0]) % 100 == 0 else ones(m[0])),
            # Identity cards "12/dagana(naing)123456" and car plates "7K-1234".
            (r"(?<!\d)(\d{1,2})/([\u1000-\u103f]{2,12}|[A-Za-z]{3,12}) ?\((နိုင်|ဧည့်|ပြု|[NCE])\) ?(\d{6})(?!\d)",
             lambda m: f"{say(int(m[1]))} {m[2]} {m[3]} {spell(m[4])}"),
            (r"(?<![\dA-Za-z])(\d)([A-Z])[-/ ](\d{4})(?!\d)", lambda m: f"{say(int(m[1]))} {m[2]} {ones(m[3])}"),
            ((r"(?i)(?:(?<=ID )|(?<=ID: )|(?<=ID - )|(?<=ID-)|(?<=နံပါတ် )|(?<=အကောင့် )|(?<=Account )|(?<=Acc ))"
             r"\d{3,4}(?:[ -]\d{3,6}){1,4}(?!\d)"), self._parts),
            (r"(?<![A-Za-z\d])(\d[A-Z]|[A-Z]\d|[A-Z]{2})[ -]?(\d{3,4})(?![\w,]|\.\d)", self._flight),
            (r"(?<![A-Za-z\d])([A-Z])-?(\d{4,})(?![\w,]|\.\d)",
             lambda m: f"{m[1]} {spell(m[2])}" if int(m[2]) % 100 else None),
            (r"(?<![\w.,/-])\d{3,5}(?= ?ကို ?(?:ဖုန်း ?)?(?:ခေါ်|ဆက်သွယ်|နှိပ်))",
             lambda m: spell(m[0]) if int(m[0]) % 100 else None),
            (r"(?<!\d)(?:911|199|191|192|119)(?!\d)", self._emergency),
            # Dates.
            (rf"(?<![\d/.-])(\(?)(\d{{1,2}}) ?([./-]) ?(\d{{1,2}}) ?\3 ?({YEAR[1:-1]}|\d\d)(?![\d/-]|\.\d)(\)?){DAY}",
             self._full_date),
            (r"(?<=\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?",
             lambda m: " " + self.clock(int(m[1]), int(m[2]), None, "")),
            (rf"(?<![\d/.-]){YEAR}([-/.])(\d{{1,2}})\2(\d{{1,2}})(?![\d/-]){DAY}",
             lambda m: self.date(int(m[4]), int(m[3]), int(m[1]), m[5])),
            ((rf"(?<![\dA-Za-z])(?:(\d{{1,2}})(?:st|nd|rd|th)?[ -](?i:({EN_MONTH}))|(?i:({EN_MONTH}))\.?[ -](\d{{1,2}})"
             rf"(?:st|nd|rd|th)?)(?![\d:A-Za-z])(?:,?[ -]{YEAR}(?!\d))?{DAY}"), self._english_date),
            (rf"({MONTH}လ?)([ ၊,]*)-?(\d{{1,2}})( ?[-–—/,၊] ?)(?={YEAR}(?!\d))", self._month_day_year),
            (rf"{START}(\d{{1,2}})/{YEAR}(?![\d/])", self._month_year),
            (rf"{START}(\d{{1,2}}) ?({MONTH})လ?(?:,? ?{YEAR}(?!\d)|(?<!မေ)(?<!မတ်){END})", self._day_month),
            ((rf"({MONTH}လ?) ?(?:\((\d{{1,2}})\)|(\d{{1,2}}))(?![\d:.,/%-]"
              rf"|\)? ?(?:ရက်|-|–|နာရီ|နှစ်|ခု|လ|ယောက်|ကျပ်|သိန်း|ဦး){END}| ?မှ ?\d)"),
             lambda m: f"{m[1]} {ten(say(int(m[2] or m[3])))}" + "ရက်" * (not re.match(r" ?\) ?ရက်", after(m)))
             if 0 < int(m[2] or m[3]) < 32 else None),
            (r"(?<!\d)(?:(?<=\D)|^)\d{3} \d(?= ?(?:ပြည့်နှစ်|ခုနှစ်))", lambda m: say(int(m[0].replace(" ", "")))),
            (r"(?<!\d)24/7(?!\d)", lambda _: "နှစ်ဆယ့်လေးနာရီ ခုနစ်ရက်"),
            (rf"(?<![\d/.-])(\d{{1,2}})/(\d{{1,2}}){DASH}(\d{{1,2}})/(\d{{1,2}})(?![\d/])", self._days),
            (rf"{START}(\d{{1,2}}){DASH}0 ?ဂိုး", lambda m: f"{ten(say(int(m[1])))}ဂိုး ဂိုးမရှိ"),
            (START + r"(\d)['’′](\d{1,2})(?:\"|''|”|″)?(?!\d)",
             lambda m: f"{say(int(m[1]))}ပေ {ten(say(int(m[2])))}လက်မ"),
            (r"(?:(?<=နာရီ)|(?<=ရက်)|(?<=ရက်နေ့)|(?<=ခုနှစ်)) ?[-–—~] ?(?=\d)", lambda _: "မှ "),
            # Verses of the Bible are no hours.
            (rf"(?:{'|'.join(f'(?<={book} )' for book in DATA['books'])})(\d{{1,3}}):(\d{{1,3}})(?!\d)",
             lambda m: f"{say(int(m[1]))}, {say(int(m[2]))}"),
            (START + r"(\d{1,3}):(\d{1,3})[-–](\d{1,3})(?![\d:])",
             lambda m: f"{say(int(m[1]))}, {say(int(m[2]))}မှ {say(int(m[3]))}"),
            # Ratios, sizes to choose from, goals and "5*".
            (rf"(?<=အချိုး)( ?){N} ?[:း] ?{N}(?![\d:း]|\.\d)",
             lambda m: f"{m[1]}{' အချိုး '.join(value(n) for n in re.findall(N, m[0]))}"),
            (rf"{START}(\d+) ?: ?(\d+\.\d+)(?![\d:])", lambda m: f"{value(m[1])} အချိုး {value(m[2])}"),
            (r"(?:(?<=\d[LlVW])|(?<=\d[GMTm][BLl])) ?/ ?(?=\d+ ?(?:[LlVW]|[GMTm][BLl])(?![A-Za-z]))", lambda _: " "),
            (r"(?<=\d[GMT]B) ?\+ ?(?=\d)", lambda _: f" {SIGNS['+']} "),
            (START + r"(\d{1,2})[:း](\d{1,2})(?= ?ဂိုး)", lambda m: f"{ten(value(m[1]))}ဂိုး {ten(value(m[2]))}"),
            (START + r"([1-7])\*(?![\w*])", lambda m: f"ကြယ် {say(int(m[1]))}ပွင့်"),
            (START + rf"(?<![A-Za-z] )(?!0x|1x [A-Z])({N})[xX×](?![\w+=^²-]| ?\d)", lambda m: f"{ten(value(m[1]))}ဆ"),
            (r"(?<![\w.,/'’\"-])x(?!86|64)(\d+)(?![\w-]|[.,]\d)", lambda m: f"{SIGNS['x']} {value(m[1])}"),
            (r"(?:(?<=[\u1000-\u103f])|(?<=\dm)) ?(?!x(?:86|64))[x×] ?(?=\d)", lambda _: f" {SIGNS['x']} "),
            (rf"{START}(\d{{2,3}})/(\d{{2,3}}) ?mmHg(?![A-Za-z])",
             lambda m: f"{value(m[1])}, {value(m[2])} {UNITS['mmHg']}"),
            (rf"{START}(\d+[.,]\d+)/(5|10)(?![/\d]|[.,]\d)", lambda m: f"{value(m[2])}မှာ {value(m[1])}"),
            (rf"{START}(\d+)/(\d+) ?(Hz|W|V)(?![A-Za-z\d])",
             lambda m: f"{value(m[1])}, {value(m[2])} {UNITS[m[3]]}"),
            (START + r"([12]?\d) ?(?:h|hr|hrs) ?([0-5]?\d) ?(?:min|mins|mn)(?![A-Za-z])",
             lambda m: f"{ten(say(int(m[1])))}နာရီ {ten(say(int(m[2])))}မိနစ်"),
            (START + r"([12]?\d)h([0-5]\d)(?![A-Za-z\d])", lambda m: self.clock(int(m[1]), int(m[2]), None, "")),
            (r"(?<![A-Za-z\d])Q([1-4])[/ -]((?:19|20)\d\d)(?!\d)",
             lambda m: f"{say(int(m[2]))} {DATA['ordinals'][int(m[1])]} သုံးလပတ်"),
            (r"(?<![\w.,/-])((?:19|20)?[1-9]0)['’]?s(?![A-Za-z\d])",
             lambda m: f"{say(int(m[1]))}ပြည့်လွန်နှစ်များ" if len(m[1]) == 4 or int(m[1]) > 40 else None),
            (START + r"[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\.?\d)", lambda m: value(m[0].replace(".", ""))),
            (START + r"[1-9]\d{0,2}(?: \d{3}){2,}(?!\d| \d)", lambda m: value(m[0].replace(" ", ""))),
            (rf"(?<=[A-Za-z] )(\d{{3}})-(\d{{3}})(?![\d-]| ?(?:{UNIT}|{CASH}))",
             lambda m: f"{value(m[1])} {value(m[2])}"),
            # Hours.
            ((rf"(?<![\dA-Za-z])(?<!\d[.,:/])(\d{{1,2}})([:း.])([0-5]\d)(?::([0-5]\d))?(?![\d%]|[.:]\d)(?: ?{AM_PM})?"
"(?: ?(နာရီ|မိနစ်))?"), self._time),
            (rf"{START}(\d{{1,2}}){DASH}(\d{{1,2}}) ?{AM_PM}", self._hours),
            (rf"{START}(\d{{1,2}}) ?{AM_PM}(?: ?နာရီ)?", lambda m: self.clock(int(m[1]), 0, m[2], self._before(m))),
            # Parts of something, day and month, addresses, blood pressure.
            (rf"{START}(\d+) 1/2(?![\d/])(?: ?({measure}))?", lambda m: f"{ten(say(int(m[1])))}{m[2] or ''}ခွဲ"),
            (rf"{START}(\d+)?½(?: ?({measure}))?", self._half),
            (rf"{START}()1/2 ?({measure})", self._half),
            (rf"{START}([1-3])/([2-5])( ?)({measure})", lambda m: f"{m[4]} {self._part(m[1], m[2])}"),
            (rf"{START}([1-9])/([3-9]) ?ပုံ{END}", lambda m: self._part(m[1], m[2])),
            ("¼", lambda _: self._part("1", "4")),
            ("¾", lambda _: self._part("3", "4")),
            (rf"{START}(\d{{1,3}})/(\d{{1,3}})(?![\d/]|-\d){DAY}", self._slash),
            # Sizes, sums and rates.
            ((rf"(?P<feet>ပေ ?)?{START}(?P<all>\d+(?:\.\d+)?['’′\"]?(?: ?[xX×*] ?\d+(?:\.\d+)?['’′\"]?){{1,2}})"
              r"(?![\d=]| ?=)"
             rf"(?: ?(?P<unit>{UNIT}|ပေ{END}|လက်မ|မီတာ))?"), self._size),
            (rf"{START}{N}(?: ?[+x×*÷/−–-] ?{N})+ ?= ?{N}", self._sum),
            (rf"{START}{N} ?\+ ?{N}(?![\d+])", self._sum),
            (rf"(?P<front>\$|US\$)?{START}(?P<n>{N}) ?(?P<k>[kK](?=/| ))? ?(?P<cash>{CASH})? ?/ ?(?P<per>{EACH})",
             self._each),
            (rf"(?i){START}({N}) ?({either(RATES)})(?![A-Za-z])", self._rate),
            # Money.
            (rf"(US\$|[$€£])? ?{START}({N}) ?(million|billion|bn)(?![A-Za-z])", self._millions),
            (rf"(US\$|[$€£]) ?({N}) ?([kKM])(?![A-Za-z\d])", self._cash_thousands),
            (rf"{START}({N}) ?([kKM])(?: ?({CASH}))?(?![A-Za-z\d])", self._thousands),
            (rf"(US\$|S\$|[$€£¥฿]|(?<![A-Za-z])(?:USD|MMK|Ks|THB)) ?({N})(?!\d)(?: ?ဒေါ်လာ{END})?", self._cash_before),
            ((rf"{START}(?P<a>{N}){DASH}(?P<b>{N})(?![\d:/]|\.\d|-\d)"
              rf"(?: ?(?P<unit>%|[kK](?![A-Za-z])|{UNIT}|{LAKHS}|{CASH}"
             rf"|(?:သိန်း|သန်း){END}))?"), self._span),
            (rf"{START}({N}) ?({CASH})(?:(?<=/-) ?ကျပ်{END})?", lambda m: self.cash(m[1], MONEY[m[2]])),
            (r"(?:(?<=[AaPp][Mm])|(?<=:\d\d)|(?<=[/.]\d{4})|(?<=%)) ?[-–—~] ?(?=\d{1,2}(?: ?(?:[/.:]\d|[AaPp][Mm])|%))",
             lambda _: "မှ "),
            # Addresses of computers and versions of programs.
            (r"(?<![\d.])\d+(?:\.\d+){2,}(?!\.?\d)", lambda m: " ဒသမ ".join(say(int(n)) for n in m[0].split("."))),
            # Percent, degrees, units.
            ((rf"(?:((?:(?<=[ (])|^)[-−–])|{START})({N}) ?(?:(%)(?: ?(?:ရာခိုင်)?နှုန်း)?"
              r"|[°º] ?([CF]?)|℃)(?![A-Za-z])"), self._degrees),
            (r"[°º] ?([CF])(?![A-Za-z])", lambda m: DATA["degrees"][m[1]]),
            (rf"(?:(?<= )|^)[-−–]({N}) ?ဒီဂရီ", lambda m: f"အနုတ် {ten(value(m[1]))}ဒီဂရီ"),
            (rf"{START}({N}) ?({UNIT}|{LAKHS})", self._unit),
            (START + r"(\d+) ?: ?(\d+)(?![\d:])", lambda m: f"{value(m[1])} အချိုး {value(m[2])}"),
            (rf"{START}{YEAR}/(\d{{4}}|\d\d)(?![\d/])", self._two_years),
            (START + r"(\d+)/(\d+)(?![\d/])", lambda m: f"{value(m[1])} မျဉ်းစောင်း {value(m[2])}"),
            (rf"{START}({N})( ?)ဒသမ( ?)(\d+)(?![\d.,])",
             lambda m: f"{ten(value(m[1]))}{m[2]}ဒသမ{m[3]}{''.join(DIGITS[int(digit)] for digit in m[4])}"),
            # Names with numbers.
            (rf"(?<![A-Za-z\d-]){either(DATA['names'])}(?![A-Za-z\d])", lambda m: DATA["names"][m[0]]),
            (r"(?<![\dA-Za-z])([345])G(?![A-Za-z\d])",
             lambda m: {"3": "သရီးဂျီ", "4": "ဖိုးဂျီ", "5": "ဖိုက်ဂျီ"}[m[1]]),
            (r"(?<!\d)8888(?!\d)", lambda _: "ရှစ်လေးလုံး"),
            (START + r"(\d{1,2})(?:st|nd|rd|th)(?![A-Za-z])",
             lambda m: DATA["ordinals"][int(m[1])] if 0 < int(m[1]) < 11 else f"{say(int(m[1]))}ကြိမ်မြောက်"),
            ((r"(?<=[A-Za-z\u1000-\u103f]{3} )(?!(?<=[A-Za-z] )X(?![IV]))"
             r"(?:X{1,2}(?:I{1,3}|IV|VI{0,3}|IX)?|I{2,3}|IV|VI{1,3}|IX)(?![A-Za-z\d.-])"),
             lambda m: say(from_roman(m[0]))),
            (START + r"(\d+)\+(?!\d)", lambda m: say(int(m[1])) + ("နှစ်အထက်" if m[1] in {"18", "21"} else "ကျော်")),
            (r"#(?=\d)", lambda _: "နံပါတ် "),
            (r"(?:№|(?<![A-Za-z])[Nn][Oo]\.?) ?(?=\(?\d)", lambda _: "အမှတ် "),
            (r"[±≥≤] ?(?=\d)", lambda m: {"±": "အပေါင်းအနုတ် ", "≥": "အနည်းဆုံး ", "≤": "အများဆုံး "}[m[0][0]]),
            (r"[~≈] ?(?=\d)", lambda _: "ခန့်မှန်း "),
            (rf"{START}({N}) ?({either(ROUND)}){END}(?! ?မြောက်|နှစ်|ဝ)",
             lambda m: ROUND[m[2]] + value(m[1]) if is_round(m[1]) else None),
            # "(75)" before or after the word it counts is no aside.
            (rf"\((\d+)\)(?= ?{LETTER})", lambda m: self._number(m, m[1])),
            (r"(?:(?<=အမှတ် )|(?<=အမှတ်)|(?<=က)|(?<=က )|(?<=အပိုင်း )|(?<=အပိုင်း))\((\d+)\)",
             lambda m: self._number(m, m[1])),
            (r"(?<=[A-Za-z\u1000-\u103f])-(?=\d)", lambda _: " "),
            (N, lambda m: self._number(m, m[0])),
            # Short forms and signs.
            # A blessing in brackets: "(အ.စ)" after the names of prophets.
            (r"(?<=\()အ\.စ\.?(?=\))", lambda _: "အလိုင်ဟစ္စလာမ်"),
            (rf"(?<!{LETTER})(?<!\.)[\u1000-\u1021](?:\.[\u1000-\u1021])+{END}\.?(?!\d)",
             lambda m: m[0].replace(".", "")),
            ((rf"(?<![A-Za-z\d@.&/_-]){either(word for word in SHORTS if word[0].isalpha())}"
              r"(?![A-Za-z\d@&_]|[.-][A-Za-z])"),
             lambda m: SHORTS[m[0]]),
            ("%", lambda _: SHORTS["%"]),
            (r"(?<= )\+(?= )|(?<=[\u1000-\u103f])\+(?=[\u1000-\u103f])", lambda _: SIGNS["+"]),
            ("(?<= )=(?= )", lambda _: SIGNS["="]),
        ]  # fmt: skip

    @staticmethod
    def _before(found: re.Match[str]) -> str:
        return ahead(found.string, found.start())

    @staticmethod
    def _parts(found: re.Match[str]) -> str:
        return ", ".join(spell(part) for part in re.findall(r"\d+", found[0]))

    def _abroad(self, found: re.Match[str]) -> str:
        number = re.sub(r"^\+ ?95 ?9", "95 9", found[0])
        return "အပေါင်း " + ", ".join(spell(part) for part in re.findall(r"\d+", number))

    def _mobile(self, found: re.Match[str]) -> str | None:
        return self._parts(found) if 7 <= len(re.sub(r"\D", "", found[0])) <= 12 else None

    @staticmethod
    def _star_code(found: re.Match[str]) -> str:
        return " ".join({"*": "စတား", "#": "ဟက်ရှ်"}.get(sign) or ones(sign) for sign in found[0])

    def _flight(self, found: re.Match[str]) -> str | None:
        near = self._before(found)[-40:] + after(found)
        if (
            not re.search("(?i)လေယာဉ်|လေကြောင်း|flight", near)
            or found[1] in {"TV", "KM"}
            or COUNTED_AFTER.match(after(found))
        ):
            return None
        name = re.sub(r"\d", lambda m: f" {ones(m[0])} ", found[1]).strip()
        return f"{name} {ones(found[2])}"

    def _two_years(self, found: re.Match[str]) -> str | None:
        """Years one after the other, as in "1996/1997" and "2012/13", are not the number of a letter."""
        first, last = int(found[1]), int(found[2])
        if last not in {first + 1, (first + 1) % 100} or ORDER_BEFORE.search(self._before(found)):
            return None
        return f"{say(first)} {say(last)}"

    def _emergency(self, found: re.Match[str]) -> str | None:
        near = self._before(found)[-24:] + after(found)
        return ones(found[0]) if re.search("အရေးပေါ်|မီးသတ်|ရဲစခန်း|လူနာတင်", near) else None

    def _full_date(self, found: re.Match[str]) -> str | None:
        opened, first, _, second, year, shut, tail = found.groups()
        if bool(opened) != bool(shut):
            return None
        day, month, y = int(first), int(second), int(year)
        if len(year) == 2:
            y += 2000 if y < 50 else 1900
        if month > 12 >= day:
            day, month = month, day
        said = self.date(day, month, y, tail)
        return f"({said})" if said and opened and not tail else said

    def _english_date(self, found: re.Match[str]) -> str | None:
        month = ENGLISH.get((found[2] or found[3]).lower())
        return month and self.date(int(found[1] or found[4]), month, int(found[5]) if found[5] else None, found[6])

    def _month_year(self, found: re.Match[str]) -> str:
        month, year = int(found[1]), say(int(found[2]))
        if 0 < month < 13 and not ORDER_BEFORE.search(self._before(found)):
            return f"{year}ခုနှစ် {MONTH_NAMES[month]}လ"
        return f"{say(month)} မျဉ်းစောင်း {year}"

    def _day_month(self, found: re.Match[str]) -> str | None:
        return self.date(int(found[1]), MONTHS[found[2]], int(found[3]) if found[3] else None)

    @staticmethod
    def _month_day_year(found: re.Match[str]) -> str | None:
        month, gap, day, sign, _ = found.groups()
        if not 0 < int(day) < 32:
            return None
        return f"{month}{gap or ' '}{ten(say(int(day)))}ရက်{sign.strip() if sign.strip() in {',', '၊'} else ''} "

    def _days(self, found: re.Match[str]) -> str | None:
        first, last = (self.date(int(found[n]), int(found[n + 1])) for n in (1, 3))
        return f"{first}မှ {last}" if first and last else None

    def _time(self, found: re.Match[str]) -> Said:
        hour, sign, minute, second, half, word = found.groups()
        before = self._before(found)
        if TIME_BEFORE.search(before) or (TIME_AFTER.match(after(found)) and not PRICE_BEFORE.search(before)):
            word = word or "နာရီ"
        lasting = not word or re.match(" ?(?:ကြာ|အတွင်း|လောက်ကြာ)", after(found))
        if sign == "." and not half and lasting and not PART_OF_DAY.search(before):
            return None
        said = self.clock(int(hour), int(minute), half, before)
        if said and not second and (shut := re.match(r" ?\) ?နာရီ", after(found))):
            # "(1:00)နာရီ" has the hour once.
            return f"{said})", found.end() + shut.end()
        return f"{said} {ten(say(int(second)))}စက္ကန့်" if said and second and int(second) else said

    def _hours(self, found: re.Match[str]) -> str | None:
        first, last, half = int(found[1]), int(found[2]), found[3]
        before, together = self._before(found), int(found[1]) < int(found[2]) != 12
        start = self.clock(first, 0, half if together else "a", before)
        end = self.clock(last, 0, half, before if first < last else "")
        return f"{start}မှ {end}" if start and end else None

    def _part(self, some: str, of: str) -> str:
        return "တစ်ဝက်" if some + of == "12" else f"{say(int(of))}ပုံ {say(int(some))}ပုံ"

    def _half(self, found: re.Match[str]) -> str:
        number, measure = found[1], found[2] or ""
        if number:
            return f"{ten(say(int(number)))}{measure}ခွဲ"
        return measure + ("ဝက်" if measure in DATA["half_measures"] else "တစ်ဝက်")

    def _slash(self, found: re.Match[str]) -> str | None:
        a, b, tail, before = int(found[1]), int(found[2]), found[3], self._before(found)
        if tail or DAY_BEFORE.search(before):
            return self.date(a, b, None, tail) or self.date(b, a, None, tail)
        if b in {10, 20, 50, 100} and a <= b and (b > 12 or RATING_BEFORE.search(before)):
            return f"{say(b)}မှာ {say(a)}"
        apart = f"{say(a)} မျဉ်းစောင်း {say(b)}"
        if ADDRESS_BEFORE.search(before) or ORDER_BEFORE.search(before) or re.match(" ?လမ်း", after(found)):
            return apart
        if a >= 80 and 40 <= b <= 130:
            return f"{say(a)}, {say(b)}"
        if a < b and ((a == 1 and b in {2, 3, 4, 5, 8}) or (a in {2, 3} and b in {3, 4, 5})):
            return self._part(found[1], found[2])
        return self.date(a, b) or (self._part(found[1], found[2]) if a < b < 100 else apart)

    def _size(self, found: re.Match[str]) -> str:
        parts = re.split(r" ?[xX×*] ?", found["all"])
        unit = UNITS.get(found["unit"], found["unit"]) or UNITS.get(parts[0][-1])
        if not unit and (found["feet"] or LAND_NEAR.search(self._before(found))):
            unit = "ပေ"
        numbers = [re.sub(r"[^\d.]", "", part) for part in parts]
        if not unit:
            return f" {SIGNS['x']} ".join(self.value(number) for number in numbers)
        return " ".join(
            f"{unit}{self.value(number)}" if is_round(number)
            else f"{ten(self.value(number[:-2]))}{unit}ခွဲ" if number.endswith(".5") and unit in {"ပေ", "လက်မ"}
            else ten(self.value(number)) + unit
            for number in numbers
        )  # fmt: skip

    def _sum(self, found: re.Match[str]) -> str:
        return " ".join(SIGNS.get(part) or self.value(part) for part in re.findall(rf"{N}|[^\s\d]", found[0]))

    def _each(self, found: re.Match[str]) -> str:
        number, unit = found["n"], MONEY.get(found["cash"] or found["front"])
        if found["k"]:
            number = str(round(float(number.replace(",", "")) * 1000))
        return f"တစ်{PER[found['per']]} {self.cash(number, unit) if unit else self.value(number)}"

    def _rate(self, found: re.Match[str]) -> str:
        each, unit = RATES[found[2].lower()]
        return f"တစ်{each} {self.counted(found[1], unit)}"

    def _thousands(self, found: re.Match[str]) -> str | None:
        number, sign, unit = float(found[1].replace(",", "")), found[2], MONEY.get(found[3])
        if number >= 1000 and sign == "K":
            return self.cash(found[1], KYAT)
        if sign == "K" and number in {2, 4, 8} and not unit:
            return f"{say(int(number))} K"
        full = str(round(number * (10**6 if sign == "M" else 1000)))
        return self.cash(full, unit) if unit else self.cash(full, KYAT).replace(KYAT, "").strip()

    def _cash_thousands(self, found: re.Match[str]) -> str:
        """The amount in "$1.5M" and "$50k"."""
        number = float(found[2].replace(",", "")) * (10**6 if found[3] == "M" else 1000)
        return self.cash(str(round(number)), MONEY[found[1]])

    def _millions(self, found: re.Match[str]) -> str:
        unit = f"{MONEY[found[1]]} " if found[1] else ""
        return unit + ten(self.value(found[2])) + ("သန်း" if found[3] == "million" else "ဘီလီယံ")

    def _cash_before(self, found: re.Match[str]) -> str:
        unit = MONEY[found[1]]
        if found[1] == "USD" and found[2].isdigit() and not is_round(found[2]):
            return f"အမေရိကန် {ten(self.value(found[2]))}{DOLLAR}"
        return f"{unit} {self.value(found[2])}" if unit == KYAT else self.cash(found[2], unit)

    def _span(self, found: re.Match[str]) -> str | None:
        """Two numbers with a dash: from one to the other, neighbours ("သုံးလေးရက်"), a score or a code."""
        a, b, unit, new = found["a"], found["b"], found["unit"], after(found)
        x, y = float(a.replace(",", "")), float(b.replace(",", ""))
        before, value = self._before(found), self.value
        if not unit and max(x, y) < 40 and SETS_NEAR.search(before) and not COUNTED_AFTER.match(new):
            return f"{value(a)} {value(b)}"
        if (
            not unit
            and x < 20
            and y < 20
            and (SCORE_AFTER.match(new) or (SCORE_BEFORE.search(before) and not COUNTED_AFTER.match(new)))
        ):
            goals = "" if re.match(" ?ဂိုး", new) else "ဂိုး"
            if not x and not y:
                return "ဂိုးမရှိ"
            return f"{ten(value(a))}ဂိုး " + (f"{ten(value(b))}{goals}" if y else "ဂိုးမရှိ")
        if re.match(r"0\d", a) or re.match(r"0\d", b):
            return f"{spell(a)}, {spell(b)}"
        year = 1900 <= x <= 2100 and (x < y <= 2100 or len(b) == 2)
        if year and re.match(" ?(?:ပညာ|ဘဏ္ဍာ|စာသင်)", new):
            return f"{value(a)} {value(b)}"
        if x >= y and not year:
            if "ဘီစီ" in before[-12:] or re.match(" ?နာရီ", new):
                return f"{ten(value(a))}မှ {ten(value(b))}"
            return None if unit or re.search(r"[^\d.,\s–—~-]", found[0]) else f"{value(a)} {value(b)}"
        word = UNITS.get(unit) or MONEY.get(unit) or LAKH.get(unit) or SHORTS.get(unit) or unit or ""
        if word in {"k", "K"}:
            word, a, b = "", str(int(x * 1000)), str(int(y * 1000))
        # "တစ်နှစ်" is one year too.
        if x < 9 and x != 1 and y == x + 1 and x == int(x) and not re.match(" ?(?:ရက်နေ့|တန်း|ပိုင်း)", new):
            return value(a) + value(b) + word
        if word and unit != "%" and word != KYAT and is_round(a) and is_round(b):
            return f"{ROUND.get(word, word)} {value(a)}မှ {value(b)}"
        counts = word or (re.match(f" ?{LETTER}", new) and not AMOUNT_BEFORE.search(before))
        return f"{ten(value(a))}မှ {ten(value(b)) if counts else value(b)}{word}"

    def _degrees(self, found: re.Match[str]) -> str:
        minus, number, percent, scale = found.groups()
        name = "ရာခိုင်နှုန်း" if percent else DATA["degrees"]["C" if scale is None else scale]
        return ("အနုတ် " if minus else "") + ten(self.value(number)) + name

    def _unit(self, found: re.Match[str]) -> str | None:
        number, unit = found[1], found[2]
        if in_quotes(found, unit):
            return None
        if unit == "in" and re.match(r" [A-Za-z\d]", after(found)):
            return None
        if unit == "s" and re.search("(?i)iphone", self._before(found)):
            return None
        # "90s" are years, "5A" is a class.
        if (unit == "s" and number.endswith("0")) or (unit == "A" and len(number) == 1):
            return None
        return self.counted(number, UNITS.get(unit) or LAKH[unit])

    def _number(self, found: re.Match[str], number: str) -> Said:
        """A bare number, as its neighbours want it."""
        before = self._before(found)
        if number.isdigit():
            counted = COUNTED_AFTER.match(after(found)) or PEOPLE_BEFORE.search(before)
            if re.match(r"0\d", number) or (len(number) >= 7 and int(number) % 1000 and not counted):
                return spell(number)
            if len(number) >= 5 and int(number) % 100 and not counted and LONG_CODE_BEFORE.search(before):
                return spell(number)
            if len(number) >= 3 and (int(number) % 1000 or len(number) < 4) and CODE_BEFORE.search(before):
                return spell(number)
        said = self.value(number)
        if re.match(" ?(?:သောင်း|သိန်း|သန်း|ကုဋေ|ဘီလီယံ)", after(found)):
            return ten(said)
        if re.match(rf"[ -]?\)? ?{LETTER}", after(found)) and not AMOUNT_BEFORE.search(before):
            return ten(said)
        return said
