"""Uzbek in Latin and Cyrillic letters. The steps read a Latin shadow of the text; Cyrillic is made from their words."""

import json
import re
import unicodedata
from bisect import bisect_right
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.rules import Found
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, BIG, MONEY, PER, MONTHS = DATA["units"], DATA["big"], DATA["money"], DATA["per"], DATA["months"]
MONTH_FORMS, MONTH_SHORTS = DATA["month_forms"], DATA["month_shorts"]
STOPS, PHRASES, FIELDS, CHAT, DAYS = DATA["stops"], DATA["phrases"], DATA["fields"], DATA["chat"], DATA["days"]
NUMBER, ENGLISH, RUSSIAN = DATA["number"], DATA["english"], DATA["russian"]
NEAR = {kind: set(words) for kind, words in DATA["near"].items()}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list, with an ending or none, and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<![\w’])(?:{longest_first(NEAR[kind])})(?![\w’]){rest}$")


# A number: "1 200 000", "1.200.000", "10,000", "20, 000", "12", "7,5", "9.99".
N = (
    r"(?:\d{1,3}(?:\.\d{3})+(?!\d)(?:,\d+)?|\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?"
    r"|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:[.,]\d+)?|[1-9]\d{0,2}(?:, 000)+(?!\d)|\d+(?:[.,]\d+)?)"
)
START = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)"
HYPHEN = r"\s?[-–—−]\s?"
# Endings that people write right after digits, and "ta", which makes one word with the number.
CASE = (
    r"(?:lar(?:i|ning|ni|ga|da|dan|gacha|dagi|idan|iga|ida|ini|ining)?|dagi(?:lar\w{0,6})?|dan|da|gacha\w{0,3}|ga|ning"
    r"|niki|ni|dek|day|cha|dir|kacha|qacha|ka|qa)"
)
TA = r"(?:ta(?:cha|dan|gacha|ga|ning|ni|dagi|da|likda|lik|lab|gina|dir|si(?:ning|ni|ga|dan|da|dir)?)?)"
OWN = r"(?:s?i(?:ning|ni|ga|dan|da|dir)?)"
SPACED = rf"(?:{TA}|lar(?:da|ga|dan|gacha|ning)|dagi|dan|da|gacha|ga|ning|ni)"
UNIT_END = r"(?:lik\w{0,6}|li|gacha\w{0,3}|dagi|dan|da|ga|ning|ni|cha|ligi\w{0,4}|idan|iga|ida|ini|ining|i|lar\w{0,5})"
UNIT_SPACED = r"(?:lik|li|gacha|dagi|dan|da|ga|ning|ni)"
UNIT = rf"(?:{longest_first(UNITS)})"
MONEYS = rf"(?:{longest_first(MONEY)})"
# "72 990 soʻm 1 kilosi": only signs and codes stand before their number.
BEFORE = rf"(?:{longest_first(name for name in MONEY if not re.search('[a-zʻ]', name))})"
BIGS = rf"(?:{longest_first(word for word in BIG if word.lower() != 'ming')})"
ENDING = rf"(?:\.?-?(?P<end>{UNIT_END})(?![\w’])|\.? (?P<spaced>{UNIT_SPACED})(?![\w’]))?"
PER_WHAT = rf"(?:\s?/\s?(?P<per>{longest_first(PER)})(?![\w²³]))?"
MONTH_END = r"(?:i|ni|ning|ga|gacha|da|dan|dagi|iga|ida|idan|igacha|idagi|ining|ini|lar|larida|lari|gi)?"
MONTH = rf"(?i:{longest_first(MONTH_FORMS)}){MONTH_END}(?![\w’])"
# Short months that are no words, so that they need no day: "yanv.", but not "mar." and "sen.".
LONE_MONTHS = "yanv|fevr|fev|apr|avg|sent|okt|noyab|noy|dekab|dek"
AFTER_MONTH = re.compile(rf"(?<!\w){MONTH},? ?$")
AGO = re.compile(r"(?:yil|yildan) (?:oldin|avval|ilgari|muqaddam|davomida|umr|yashagan|ichida|mobaynida|koʻp|ortiq)")
ORDINAL_NOUN = rf"(?:(?:{longest_first(NEAR['ordinal'])})(?!\w*li(?:k|g)?)\w{{0,9}}|raqamli|sonli|{MONTH})(?![\w’])"
# "3-xonali" has three rooms, "3-ta" is three things, "3-sinf" is the third class.
COUNTED = re.compile(
    rf"(?:{TA}|{CASE}|{UNIT}|(?!raqamli|sonli|nomerli)[\w’]+(?:li|lik|ligi\w*|likka|likda\w*|likni\w*))(?![\w’])"
)
LONG_DASH = re.compile(rf"{HYPHEN}(?={ORDINAL_NOUN})")
# "2 -sabab", "1- qadam", but not "COVID 19 -bu".
HALF_DASH = re.compile(rf"(?: [-–]|[-–] )(?!(?:{longest_first(NEAR['joining'])})(?![\w’]))(?=[a-zʻ’]{{3}})")
NAMED = re.compile(r"[-–—](?=[^\W\d_][\w’]+)")
BARE = re.compile(rf" (?=(?:{longest_first(NEAR['bare'])})(?![\w’]))")
DAY_OF = re.compile(rf" ?(?={MONTH})")
# A counted noun has no plural and seldom an owner, so "3-6 oʻrinlar" and "2 bosqichida" are places in a row.
PLURAL = re.compile(rf" (?=(?:{longest_first(NEAR['rows'])})lar(?!\w*li(?:k|g)?)\w{{0,8}}(?![\w’]))")
IN_ROW = re.compile(
    rf" (?=(?:(?:{longest_first(NEAR['owned'])})(?:ning|ni|ga|da|dan|dagi)?(?![\w’])(?! (?:bor|mavjud|yoʻq|edi))"
    r"|bosqich(?:ni|ga|ning)?(?![\w’])(?! (?:bor|mavjud|iborat))"
    r"|bosqichda (?!(?:amalga|oʻtkaz|olib|tashkil|boʻlib|quril|bajar)|\w+ (?:amalga|oʻtkaz|olib))"
    r"|(?:smena|kvartal|semestr|pozitsiya)(?![\w’])|boʻlim (?:boshli|mudir)|guruh (?:talaba|nogiron|oʻquvchi|tarbiya)"
    r"|maktab(?:ning)? (?:oʻquvchi|oʻqituvchi|direktor|jamoa|bitiruvchi|\d)"
    r"|maktab(?:da|ni|ga) (?:oʻqi|bitir|tugat|tahsil)))"
)
RANK = re.compile(r" (?=oʻrin(?![\w’])(?! (?:bor|mavjud|boʻsh|ajrat|qol|uchun (?!kurash|bahs|oʻyin|uchrash))))")
HEADING = re.compile(rf" (?=(?:{longest_first(NEAR['headings'])})(?:[.:)]|\s*(?:\n|$)))")
ADDRESS = near("streets", r"[^!?\n]{0,40}")
AT_ADDRESS = re.compile(r" (?=(?:uy|xonadon|qavat|xona|kvartal|kirish|podyezd|korpus|bino)(?:[,;.)]|\s*(?:\n|$)| \d))")
COUNTING = re.compile(r"(?i)(?<!\w)(?:jami|kamida|atigi|yana|barcha|har|hamma|bor-yoʻgʻi) $")
CLAUSE = rf"(?:{longest_first(NEAR['clauses'])})(?!\w*li(?:k|g)?)\w{{0,9}}(?![\w’])"
DOCUMENT = rf"(?:{longest_first(NEAR['documents'])})\w{{0,9}}(?![\w’])"
CLOCK = near("clock", r"[^\w\n]{0,3}")
CLOCK_FAR = near("clock", r"[^.!?\n]{0,25}")
MOMENT = re.compile(rf"(?<!\w)(?:kuni|kunlari|{MONTH}|ertalab|kechqurun|bugun|ertaga)(?: (?:\d\d?\.\d\d(?:,| va) )?)$")
AT_MOMENT = re.compile(r"(?:da|dan|ga|gacha|larda)$|,? ?(?:va )?\d\d?\.\d\d ?-?da|\s*(?:$|\n|[,;)]|\.(?!\d))")
SCORE = near("score", r"[^.!?\n]{0,30}")
SCORE_AFTER = re.compile(rf"[)\s]{{0,2}}(?:{longest_first(NEAR['score'])})(?!\w)")
RATIO = re.compile(rf"(?i)(?:{longest_first(NEAR['ratio'])})(?!\w)")
PHONE = near("phone", r"\.?[^.!?\n]{0,25}")
RATED = re.compile(r"(?i)(?<!\w)(?:ball|bali|reyting\w*|baho\w*|imdb|natija\w*)(?!\w)[^.!?\n]{0,15}$")
PHONE_AT = near("phone", r"\.?(?: raqami?)?[^\w\n]{0,3}(?:1\d\d\d?(?:,| yoki| va) ?)?")
CODE = near("code", r"[^\w\n]{0,3}(?: ?(?:raqami|kodi|raqam)[^\w\n]{0,3})?")
CALLED = re.compile(rf" raqami(?:ga)?(?!\w)| ?-?ga (?:{longest_first(NEAR['phone_calls'])})")
COLD = near("cold", r"[^.!?\n]{0,25}")
VERSION = near("version", r"[ :-]{1,2}")
LAND = re.compile(rf" (?:{longest_first(NEAR['hectares'])})(?![\w’])")
LAND_AHEAD = near("hectares", r"[^.,!?\n]{0,12}")
KINGS = near("kings", " ")
KINDS = near("kinds", " ")
SEASON = r"oʻquv yil\w*|mavsum\w*"
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})(?![\w’])"
ROMAN_NOUN = re.compile(rf"\s?-?\s?(?:{longest_first(NEAR['roman'])})(?:lar)?{MONTH_END}(?![\w’])")
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
HALVED = re.compile(rf" (?:{longest_first(NEAR['half'])})(?![\w’])")
PARTS = ["oʻndan", "yuzdan", "mingdan", "oʻn mingdan", "yuz mingdan", "milliondan"]
SUMS = (
    dict.fromkeys("-−–", "ayiruv")
    | dict.fromkeys("xX×*", "koʻpaytiruv")
    | dict.fromkeys("÷/:", "boʻluv")
    | {"+": "qoʻshuv", "=": "teng"}
)
OPERATORS = r"90|91|93|94|95|97|98|99|88|77|71|70|78|33|50|55|20|6[1-9]|7[2-9]"
ENDS = re.compile(r"xon\.|(?:va )?(?:h\.|x\.|b\.|sh\.k|boshq)|v\.(?:h|b)\.")
PLACES, AHEAD_OF_NAMES = DATA["places"], DATA["ahead_of_names"]
SITES = r"uz|com|org|net|ru|info|gov|edu|io|me|tv|kz"
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip|apk"

MARKS = "'’‘ʻ`´ʼ′"
APOSTROPHE = re.compile(rf"(?<=[oOgGоО])[{MARKS}]")
INNER = re.compile(rf"(?<=\w)(?<![oOgGоО])[{MARKS}](?=\w)")
WORD = re.compile(r"[^\W\d_]+")
ALIKE = str.maketrans("аеосхрукАЕОСХРУКМНВТ", "aeocxpykAEOCXPYKMHBT")
TO_LATIN = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
        re.split(" ", "a b v g d e yo j z i y k l m n o p r s t u f x ts ch sh sh ’ i  e yu ya oʻ q gʻ h"),
        strict=True,
    )
)
TO_LATIN |= {sign.upper(): said[:1].upper() + said[1:] for sign, said in TO_LATIN.items()}
PAIRS = {"yoʻ": "йў", "oʻ": "ў", "gʻ": "ғ", "sh": "ш", "ch": "ч", "ts": "ц", "yo": "ё", "yu": "ю", "ya": "я", "ye": "е"}
TO_CYRILLIC = PAIRS | dict(zip("abvgdejziyklmnoprstufxqh’c", "абвгдежзийклмнопрстуфхқҳъс", strict=True))
CYRILLIC_SIGN = re.compile("|".join(sorted(TO_CYRILLIC, key=len, reverse=True)), re.IGNORECASE)
CYRILLIC_WORDS, CYRILLIC_STEMS = DATA["cyrillic"]["words"], DATA["cyrillic"]["stems"]


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 50]


def is_cyrillic(text: str) -> bool:
    """Whether most letters are Cyrillic. Those that look Latin too do not count: people mix them into Latin words.

    Words with a small first letter decide: Cyrillic texts are full of Latin names.
    """
    text = " ".join(word for word in WORD.findall(text) if word[0].islower()) or text
    cyrillic = sum("Ѐ" <= sign <= "ӿ" for sign in text.translate(ALIKE))
    return cyrillic > sum(sign.isascii() and sign.isalpha() for sign in text)


def cyrillic(text: str) -> str:
    """Latin words of these rules in Cyrillic letters."""

    def sign(m: re.Match[str]) -> str:
        said = TO_CYRILLIC[m[0].lower()]
        if m[0].lower() == "e" and (not m.start() or m.string[m.start() - 1].lower() in "aeiouʻ"):
            said = "э"
        return said.upper() if m[0][0].isupper() else said

    def word(m: re.Match[str]) -> str:
        if m[0] in CYRILLIC_WORDS:
            return CYRILLIC_WORDS[m[0]]
        for stem, said in CYRILLIC_STEMS.items():
            if m[0].startswith(stem):
                return said + CYRILLIC_SIGN.sub(sign, m[0][len(stem) :])
        return CYRILLIC_SIGN.sub(sign, m[0])

    return re.sub(r"[^\W\d_]+(?:’[^\W\d_]+)*", word, text)


def shadow(text: str) -> tuple[str, list[int] | None]:
    """The text in Latin letters with one kind of apostrophe, and the place in the text of each sign, if they moved."""
    text = INNER.sub("’", APOSTROPHE.sub("ʻ", text))
    if not re.search("[Ѐ-ӿ]", text):
        return text, None
    out: list[str] = []
    places: list[int] = []
    at = 0
    for m in WORD.finditer(text):
        out.append(text[at : m.start()])
        places += range(at, m.start())
        at = m.end()
        word = m[0]
        if re.search("[A-Za-zʻ]", word):
            word = word.translate(ALIKE)
        for n, sign in enumerate(word, m.start()):
            said = TO_LATIN.get(sign, sign)
            if sign in "еЕ" and n == m.start():
                said = "ye" if sign == "е" else "Ye"
            out.append(said)
            places += [n] * len(said)
    out.append(text[at:])
    places += range(at, len(text) + 1)
    return "".join(out), places


def joined_to(words: str, ending: str) -> str:
    """The words with an ending: "qirq" and "ga" is "qirqqa", "bir" and "ta" is "bitta"."""
    ending = re.sub("^[kq]a", "ga", ending)
    if ending.startswith("ga") and words[-1:] in {"k", "q"}:
        ending = words[-1] + ending[1:]
    if ending.startswith("ta") and re.search(r"(?:^| |-)bir$", words):
        words = f"{words[:-1]}t"
    return words + ending


def cardinal(number: int, *, inside: bool = False) -> str:
    """A number in words. "Yuz" and "ming" have no "bir" at the start: "yuz ellik", but "ikki ming bir yuz"."""
    if number < 10:
        return NUMBER["ones"][number]
    if number < 100:
        return " ".join(filter(None, [NUMBER["tens"][number // 10 - 1], number % 10 and cardinal(number % 10)]))
    name, size = next(pair for pair in NUMBER["sizes"] if number >= pair[1])
    if number >= 10**15:
        return " ".join(cardinal(int(digit)) for digit in str(number))
    many, rest = divmod(number, size)
    said = name if many == 1 and size <= 1000 and not inside else f"{cardinal(many)} {name}"
    return f"{said} {cardinal(rest, inside=True)}" if rest else said


def ordinal(number: int | str) -> str:
    said = cardinal(int(number))
    return said + ("nchi" if said[-1] in "aiou" else "inchi")


def spelled(digits: str) -> str:
    """Digits of a code as numbers of two or three digits, zeros at the start one by one."""
    sizes = []
    left = len(digits)
    while left:
        size = left if left < 4 else 2 if left in {4, 5} or left % 3 == 1 else 3
        sizes.append(size)
        left -= size
    parts, at = [], 0
    for size in sizes:
        part = digits[at : at + size]
        at += size
        bare = part.lstrip("0")
        parts.append(" ".join(["nol"] * (len(part) - len(bare)) + ([cardinal(int(bare))] if bare else [])))
    return ", ".join(parts)


def grouped(written: str) -> str:
    return ", ".join(spelled(part) for part in re.findall(r"\d+", written))


def parse(written: str, *, measured: bool = False) -> tuple[int, str]:
    """The whole part and the decimals. "2,125" is a decimal with a unit and two thousand without one."""
    written = written.replace(", 000", "000").replace(" ", "")
    single = re.fullmatch(r"(\d+)([.,])(\d{3})", written)
    if single and (single[1][0] == "0" or (single[2] == "," and measured and single[3][-2:] != "00")):
        return int(single[1]), single[3]
    whole = re.sub(r"[.,](?=\d{3}(?:[.,]|$))", "", written) if re.match(r"\d{1,3}[.,]\d{3}(?!\d)", written) else written
    whole, _, decimals = whole.replace(",", ".").partition(".")
    return int(whole), decimals


def decimal(whole: int, decimals: str, *, measured: bool = False) -> str:
    """Decimals are parts of ten and of a hundred: "bir butun oʻndan yetti". ",5" is "yarim"."""
    if not decimals.strip("0"):
        return cardinal(whole)
    if decimals == "5" and (whole or measured):
        return f"{cardinal(whole)} yarim" if whole else "yarim"
    if len(decimals) > len(PARTS):
        return f"{cardinal(whole)} butun {' '.join(cardinal(int(digit)) for digit in decimals)}"
    return f"{cardinal(whole)} butun {PARTS[len(decimals) - 1]} {cardinal(int(decimals))}"


def value(written: str, *, measured: bool = False) -> str:
    digits = re.sub(r"\D", "", written)
    if written.isdigit() and ((len(digits) > 1 and digits[0] == "0") or (len(digits) > 6 and digits[-3:] != "000")):
        return spelled(digits) if not measured or digits[0] == "0" else cardinal(int(digits))
    return decimal(*parse(written, measured=measured), measured=measured)


def ranged(first: str, last: str) -> str:
    return f"{first}{' – ' if ' ' in first or ' ' in last else '-'}{last}"


def clock(hour: str, minutes: str) -> str:
    said = cardinal(int(hour)) if hour.strip("0") else "nol nol"
    if minutes == "00":
        return said
    if minutes == "30" and 1 <= int(hour) <= 12:
        return f"{said} yarim"
    return f"{said if hour.strip('0') else 'nol'} {spelled(minutes)}"


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def of_month(day: str, month: str) -> str:
    return f"{ordinal(day)} {MONTHS[int(month) - 1]}"


def date(day: str, month: str, year: str) -> str:
    """The day in the order in which it is said: the year first, so that an ending comes after the month."""
    if len(year) == 2:
        year = ("20" if int(year) < 40 else "19") + year
    return f"{ordinal(year)} yil {of_month(day, month)}"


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


def english_year(year: str) -> str:
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    return (
        f"{english(int(year[:2]))} {'hundred' if not tail else f'oh {english(tail)}' if tail < 10 else english(tail)}"
    )


def russian(number: int) -> str:
    """A number up to 999,999 in Russian, as it is counted."""
    if number >= 1000:
        many = russian(number // 1000)
        for one, other in (("один", "одна"), ("два", "две")):
            many = re.sub(rf"(?<!\w){one}$", other, many)
        last = re.split(" ", many)[-1]
        name = "тысяча" if last == "одна" else "тысячи" if last in {"две", "три", "четыре"} else "тысяч"
        many = "" if many == "одна" else f"{many} "
        return f"{many}{name}" + (f" {russian(number % 1000)}" if number % 1000 else "")
    parts = [RUSSIAN["hundreds"][number // 100 - 1]] if number >= 100 else []
    rest = number % 100
    if rest >= 20:
        parts.append(RUSSIAN["tens"][rest // 10 - 2])
        rest %= 10
    if rest or not number:
        parts.append(RUSSIAN["ones"][rest])
    return " ".join(parts)


ENGLISH_MONTH = r"(Jan|Feb|March|April|June|July|Aug|Sept?|Oct|Nov|Dec|May)[a-z]*"
ENGLISH_DATE = re.compile(
    rf"(?<!\d){ENGLISH_MONTH}\.? (\d{{1,2}})(?:st|nd|rd|th)?(?:(?:,| -)? ?((?:19|20)\d\d))?(?![\w:])"
    rf"|(?<![\w.,/-])(\d{{1,2}})(?:st|nd|rd|th)? {ENGLISH_MONTH}(?:,? ((?:19|20)\d\d))?(?![\w:])"
)
FOREIGN_NUMBER = re.compile(r"(?<![\w.,:/-])\d{1,6}(?![\w%]|[.,:/]\d|-\w)")


def foreign(text: str) -> list[Found]:
    """Numbers of English and Russian words, which stand on many Uzbek pages, in the language of these words."""
    out = []
    for m in ENGLISH_DATE.finditer(text):
        name, day, year = (m[1], m[2], m[3]) if m[1] else (m[5], m[4], m[6])
        month = next(month for month in ENGLISH["months"] if month.startswith(name[:3]))
        # "May" is also the Uzbek month.
        if month == "May" and (not m[1] or not year):
            continue
        if not is_date(day, "1") or not (m[0].startswith((month, f"{name} ", f"{name}.")) or not m[1]):
            continue
        said = f"{month} {english(int(day), nth=True)}" + (f", {english_year(year)}" if year else "")
        out.append(Found(m.start(), m.end(), None, f" {said}" if text[m.start() - 1 : m.start()].isalpha() else said))
    dated = {n for place in out for n in range(place.start, place.end)}
    for m in FOREIGN_NUMBER.finditer(text):
        if m.start() in dated:
            continue
        ahead = re.split(r"[.!?]\s|\n", text[max(0, m.start() - 60) : m.start()])[-1]
        rest = re.split(r"[.!?]\s|\n", text[m.end() : m.end() + 60])[0]
        words = WORD.findall(re.sub(r"^\w+", "", ahead) if len(ahead) == 60 else ahead)[-5:] + WORD.findall(rest)[:5]
        low = [word.lower() if len(word) > 1 else word for word in words]
        hits = [word for word in low if word in NEAR["english"]]
        beside = re.search(r"([^\W\d_]+)\W*$", ahead)
        # "Голос Дети 2" in a line with English names.
        if len(hits) > 1 and 4 * len(hits) >= len(low) and not (beside and re.search("[Ѐ-ӿ]", beside[1])):
            is_year = re.fullmatch(r"1[5-9]\d\d|20\d\d", m[0])
            out.append(Found(m.start(), m.end(), None, english_year(m[0]) if is_year else english(int(m[0]))))
            continue
        marked = sum(word in NEAR["russian"] or bool(re.search("[ыщ]", word)) for word in low)
        if marked and not any(re.search("[ўқғҳ]", word) for word in low):
            native = sum(bool(re.search("(?:лар|нинг|дан|ган|йил|да|ни)$|^ва$", word)) for word in low)
            if marked > native and not re.match(rf" {MONTH}", text[m.end() :][:20]):
                out.append(Found(m.start(), m.end(), None, russian(int(m[0]))))
    return out


class Rules(Steps):
    def prepare(self, text: str) -> str:
        return re.sub(r" +(va|ва|and) +", r" \1 ", super().prepare(text)) if "  " in text else super().prepare(text)

    def fixed(self, text: str) -> list[Found]:
        """The steps read the shadow; what they say gets the letters and the apostrophe of the line it stands in."""
        others = foreign(text)
        hidden = list(text)
        for place in others:
            hidden[place.start : place.end] = "\0" * (place.end - place.start)
        latin, places = shadow("".join(hidden))
        lines = [0, *(m.end() for m in re.finditer("\n", text))]
        whole = is_cyrillic(text)
        letters: dict[int, bool] = {}
        marks = re.findall(rf"(?<=[oOgG])[{MARKS}](?=[^\W\d_])", text)
        mark = max(marks, key=marks.count) if marks else "ʻ"
        out = others
        for place in super().fixed(latin):
            start, end = (places[place.start], places[place.end]) if places else (place.start, place.end)
            line = bisect_right(lines, start) - 1
            if line not in letters:
                around = text[lines[line] : lines[line + 1] if line + 1 < len(lines) else len(text)]
                letters[line] = is_cyrillic(around) if WORD.search(around) else whole
            said = cyrillic(place.said) if letters[line] else place.said.replace("ʻ", mark)
            if said != text[start:end]:
                out.append(Found(start, end, None, said))
        out.sort()
        # The full stop of "2009 й. 1911-сон" ends no sentence, so what follows gets no capital letter.
        merged: list[Found] = []
        for place in out:
            last = merged[-1] if merged else None
            if (
                last
                and text[last.start : last.end].rstrip().endswith(".")
                and not last.said.endswith(".")
                and not (gap := text[last.end : place.start]).strip(" ")
            ):
                merged[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                merged.append(place)
        return merged

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._codes()
        yield from self._phones()
        yield from self._dates()
        yield from self._years()
        yield from self._books()
        yield from self._sums()
        yield from self._times()
        yield from self._short_forms()
        yield from self._romans()
        yield from self._ordinals()
        yield from self._parts()
        yield from self._money()
        yield from self._numbers()
        yield from self._signs()

    @staticmethod
    def _names() -> Iterable[Step]:
        """Links, files and names, which stay, and signs of computers."""
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\."
                rf"(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?!\w)|#[^\W\d]\w*"
            ),
            lambda m: m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "yigirma toʻrt yetti"
        yield (
            (
                r"(?<![\d-])((?:19|20)\d\d)-(0\d|1[0-2])-([0-3]\d)[T ,]{1,2}([012]?\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?Z?(?!\d)(?: ?da(?!\w))?"
            ),
            lambda m: (
                f"{date(m[3], m[2], m[1])}, soat {clock(m[4], m[5])}"
                + (f" {cardinal(int(m[6]))} soniya" if m[6] and int(m[6]) else "")
                + ("da" if m[0].endswith("da") else "")
            ),
        )

    @staticmethod
    def _codes() -> Iterable[Step]:
        """Numbers of clauses, letters and standards, whose dots and slashes are no decimals and no fractions."""

        def zeros(digits: str) -> str:
            return "nol " * (len(digits) - len(digits.lstrip("0")))

        def clauses(m: re.Match[str]) -> Said:
            if "." not in m[1]:
                return None

            def one(found: re.Match[str]) -> str:
                *first, last = found[0].split(".")
                return " nuqta ".join([*(value(part) for part in first), zeros(last) + ordinal(last)])

            return re.sub(HYPHEN, " – ", re.sub(r"\d+(?:\.\d+)*", one, m[1])) + " "

        item = r"\d{1,4}(?:\.\d{1,3})*"
        yield rf"{START}({item}(?:(?:, | va | hamda |{HYPHEN}){item}){{0,5}})(?:{HYPHEN}| )(?={CLAUSE})", clauses
        yield (
            rf"{START}(\d{{1,4}})(?:(?<=\d\d)-(\d)|([¹²³⁴-⁹]))\s?-?\s?(?=(?:modda|band|bob)(?!lar)\w{{0,7}}(?![\w’]))",
            lambda m: f"{cardinal(int(m[1]))} – {ordinal(m[2] or unicodedata.digit(m[3]))} ",
        )

        def code(m: re.Match[str]) -> Said:
            """The slash of "01-02/15-08-son" is a pause."""
            named = m["son"] is not None
            if not named and "-" not in m["all"] and not re.search("(?:№|raqami|raqam) ?$", before(m)):
                return None
            parts = re.split(r"([-/])", m["all"])
            said = [value(part) if part.isdigit() else {"-": " – ", "/": ", "}[part] for part in parts]
            if named:
                said[-1] = zeros(parts[-1]) + ordinal(parts[-1]) + " "
            return "".join(said)

        yield (
            (
                r"(?<![\w.,/])(?<!\d-)(?P<all>\d{1,5}(?:-\d{1,5}){0,3}/\d{1,5}(?:[-/]\d{1,5}){0,3})"
                r"(?:(?P<son>\s?-?\s?)(?=son(?:li)?(?![\w’]))|(?![\w/]|[-.,]\d))"
            ),
            code,
        )
        yield (
            r"(?:(?<=[A-Z] )|(?<=DSt ))(\d{3,6})[-:]((?:19|20)\d\d)(?![\w-])",
            lambda m: f"{cardinal(int(m[1]))} – {cardinal(int(m[2]))}",
        )
        yield (
            r"(?<=[A-Z])( ?)(\d{1,4})\.(\d{1,2})(?![\w%]|[.,]\d)",
            lambda m: (
                f" {cardinal(int(m[2]))} nuqta {spelled(m[3])}"
                if re.search(r"(?<!\w)(?:[A-Z][\w’]+ |[Mm]odeli? )[ABD-Z]$", before(m))
                else None
            ),
        )
        # "B.1.1.529" is a kind of virus, not a page.
        yield (
            r"(?<![\w.])([A-Z])\.(\d{1,3}(?:\.\d{1,3})+)(?!\w)",
            lambda m: f"{m[1]} {' nuqta '.join(value(part) for part in m[2].split('.'))}",
        )
        # Seasons without their word: "(2016/17)".
        yield (
            r"(?<![\w.,/-])((?:19|20)\d\d)/((?:19|20)?\d\d)(?![\w/]|[.,-]\d| ?-?(?:yil|oʻquv|mavsum))",
            lambda m: (
                f"{cardinal(int(m[1]))} – {cardinal(int(m[1]) + 1)}"
                if (int(m[1]) + 1) % 100 == int(m[2][-2:])
                else None
            ),
        )

    @staticmethod
    def _phones() -> Iterable[Step]:
        def full(digits: str) -> str:
            return ", ".join(spelled(digits[a:b]) for a, b in ((0, 2), (2, 5), (5, 7), (7, 9)))

        def abroad(m: re.Match[str]) -> str | None:
            digits = re.sub(r"\D", "", m[0])
            if digits.startswith("998") and len(digits) == 12:
                return f"plyus {cardinal(998)}, {full(digits[3:])}"
            if not 9 <= len(digits) <= 15:
                return None
            if digits[0] in "17" and len(digits) == 11:
                rest = digits[1:]
                return (
                    f"plyus {cardinal(int(digits[0]))}, {grouped(' '.join((rest[:3], rest[3:6], rest[6:8], rest[8:])))}"
                )
            parts = re.findall(r"\d+", m[0])
            if len(parts) == 1:
                parts = [digits[:2], digits[2:]]
            return f"plyus {grouped(' '.join(parts))}"

        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "yulduzcha", "#": "panjara"}.get(part) or spelled(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield r"(?<![\w+])\+ ?\d{1,3}[ -]?\(?\d[\d ()-]{5,15}\d(?!\w)", abroad
        yield r"(?<![\w.,+])998[ -]?\d\d[ -]?\d{3}[ -]?\d\d[ -]?\d\d(?!\w)", lambda m: (abroad(m) or "")[6:]
        yield (
            rf"(?<![\w.,/+-])\(?(?:{OPERATORS})\)?([ -]?)\d{{3}}([ -]?)\d\d([ -]?)\d\d(?![\w]|[.,-]\d)",
            lambda m: (
                full(re.sub(r"\D", "", m[0]))
                if m[3] or (m[2] and m[1]) or PHONE.search(before(m)) or (m[1] and "(" in m[0])
                else None
            ),
        )
        yield r"(?<![\w.,/+-])\d{3}([ -])\d\d\1\d\d(?!\w|[.,-]\d)", lambda m: grouped(m[0])
        yield r"(?<![\w.,/+-])1-\d{3}-\d{3}-\d{4}(?![\w-])", lambda m: grouped(m[0])
        yield r"(?<![\w.,/+-])8 ?\(?\d{3}\)?[ -]?\d{3}[ -]\d\d[ -]?\d\d(?!\w)", lambda m: grouped(m[0])
        yield r"(?<![\w.,/+-])(?:8[ -])?0?800[ -]\d{2,3}[ -]\d{2,3}(?:[ -]\d\d)?(?!\w)", lambda m: grouped(m[0])
        yield r"(?<![\w.,/+-])\d{4}(?: \d{4}){2,4}(?! ?\d)", lambda m: grouped(m[0])
        yield (
            r"(?<![\w.,/+-])\d{4}-\d{4}(?!\w|[.,-]\d)",
            lambda m: (
                grouped(" ".join((m[0][:2], m[0][2:4], m[0][5:7], m[0][7:])))
                if PHONE.search(before(m)) and not re.fullmatch(r"(?:19|20)\d\d-(?:19|20)\d\d", m[0])
                else None
            ),
        )
        yield (
            START + r"\d{3,}(?:[ -]\d{2,})*(?![\w%]|[.,:/]\d|[ -]\d)",
            lambda m: grouped(m[0]) if CODE.search(before(m)) and len(m[0]) > 3 else None,
        )
        yield r"(?i)(?:(?<=indeks)|(?<=indeksi))([^\w\n]{1,3})(\d{6})(?!\w)", lambda m: m[1] + spelled(m[2])
        yield r"(?<![^\n])\d{6}(?=, [A-Z])", lambda m: spelled(m[0])
        # "103 ga qo'ng'iroq qiling", "telefon: 1084".
        yield (
            START + rf"(1\d\d\d?)(?![%]|[.,:/]\d| ?[-–] ?\d)(?: ?-?({CASE})(?![\w’])|(?!\w))",
            lambda m: (
                None
                if not (
                    CALLED.match(m.string, m.end(1))
                    or (PHONE_AT.search(before(m)) and re.match(r"\s*(?:$|[,.;)(\n]|yoki|va|raqam)", after(m)))
                )
                else joined_to(
                    " ".join(cardinal(int(digit)) for digit in m[1])
                    if m[1][1] == "0" and len(m[1]) == 3
                    else spelled(m[1]).replace(",", ""),
                    m[2] or "",
                )
            ),
        )

    @staticmethod
    def _dates() -> Iterable[Step]:
        year = r"((?:1[5-9]|20)\d\d)"
        numeric = rf"(\d{{1,2}})\s?([./-])\s?(\d{{1,2}})\s?\2\s?({year}|\d\d)(?!\d|[./:-]\d)"
        tail = rf"(?:\s?-?\s?(?:yil|y\.|y)(?![^\W_])|(?:\s?-?\s?yil)?-?\s?({CASE})(?![\w’]))?"

        def parts(day: str, month: str) -> tuple[str, str] | None:
            if is_date(day, month):
                return day, month
            return (month, day) if is_date(month, day) else None

        def numbers(m: re.Match[str]) -> Said:
            found = parts(m[1], m[3])
            if not found or (len(m[4]) == 2 and (m[2] == "-" or len(m[1] + m[3]) < 4)):
                return None
            return joined_to(date(*found, m[4]), m[6] or "")

        yield (
            rf"(?<![\w.,/])(?<!\d-)(\d{{1,2}})\.(\d\d)(?:\.({year}))?{HYPHEN}(\d{{1,2}})\.(\d\d)\.({year})(?!\d)",
            lambda m: (
                f"{date(m[1], m[2], m[3] or m[7])}dan {ordinal(m[7]) + ' yil ' if m[3] and m[3] != m[7] else ''}"
                f"{ordinal(m[5])} {MONTHS[int(m[6]) - 1]}gacha"
                if is_date(m[1], m[2]) and is_date(m[5], m[6])
                else None
            ),
        )
        yield rf"(?<![\w,/])(?<!\d[.-]){numeric}{tail}", numbers
        yield (
            r"(?<![\w.,/-])(1\d{3}|20\d\d)([-./])(0?[1-9]|1[0-2])\2(0?[1-9]|[12]\d|3[01])(?!\d|[./-]\d)",
            lambda m: date(m[4], m[3], m[1]),
        )
        yield (
            rf"(?<![\w.,/-])(\d\d) (\d\d) {year}(?! ?\d)",
            lambda m: date(m[1], m[2], m[3]) if is_date(m[1], m[2]) else None,
        )
        yield (
            rf"{START}(\d{{1,2}})/({MONTH})/{year}(?!\d)",
            lambda m: f"{ordinal(m[3])} yil {ordinal(m[1])} {m[2].lower()}",
        )
        yield (
            rf"{START}(\d{{1,2}})-((?:19|20)\d\d)[ -]yil(?:i|ning)? ({MONTH})",
            lambda m: f"{ordinal(m[2])} yil {ordinal(m[1])} {m[3]}",
        )
        yield (
            START + r"(0[1-9]|1[0-2])[./]((?:19|20)\d\d)(?![\w/%]|[.,-]\d)",
            lambda m: f"{ordinal(m[2])} yil {MONTHS[int(m[1]) - 1]}",
        )
        # "01.03-15.03", "20.12-31.12 oralig'ida", "Sana: 27.12" and "31.12: bayram".
        day = r"(\d\d?)\.(0[1-9]|1[0-2])"
        yield (
            rf"{START}{day}({HYPHEN}){day}(?: ?-?({CASE})(?!\w))?(?![\w%]|[.,:]\d| ?(?:{UNIT}|{MONEYS}|{BIGS})(?!\w))",
            lambda m: (
                f"{of_month(m[1], m[2])} – {joined_to(of_month(m[4], m[5]), m[6] or '')}"
                if is_date(m[1], m[2])
                and is_date(m[4], m[5])
                and not CLOCK.search(before(m))
                and (
                    max(int(m[1]), int(m[4])) > 24
                    or (m[1][0] == m[2][0] == "0" or m[4][0] == m[5][0] == "0")
                    or re.match(" (?:oraligʻ|kun|sana)", after(m))
                )
                else None
            ),
        )
        yield (
            rf"{START}{day}(?=\s?: ?[^\W\d]| [–—] [^\W\d]|\s*[.,;)]?(?:\s|$))",
            lambda m: (
                of_month(m[1], m[2])
                if is_date(m[1], m[2])
                and (
                    re.search(r"(?i)(?<!\w)(?:sana|sanasi|muddat|muddati)\s?: ?$", before(m))
                    or (re.search(r"(?:^|\n)\s*$", before(m)) and re.match(r"\s?: ?[^\W\d]", after(m)))
                )
                else None
            ),
        )
        # News begin with "TOSHKENT, 4 sen – Sputnik".
        yield r"(?<=, )(\d{1,2}) sen(?= [-–—] )", lambda m: f"{ordinal(m[1])} sentabr"
        # "15.04 kuni", "sana: 15.04", "01.09 dan 25.05 gacha".
        yield (
            START + r"(\d{1,2})[./](\d\d)(?: ?-?(dan|gacha|da)(?!\w)|(?= (?:kuni|sana|kundan|kungacha)))(?![\d:])",
            lambda m: (
                joined_to(of_month(m[1], m[2]), m[3] or "")
                if is_date(m[1], m[2])
                and (
                    not m[3]
                    or (m[2][0] == "0" and m[1][0] in "0123" and len(m[1]) == 2)
                    or int(m[1]) > 24
                    # "1.03 dan 15.03 gacha"
                    or (m[3] == "dan" and (last := re.match(rf" {day} ?-?gacha", after(m))) and int(last[1]) < 32)
                )
                and not CLOCK.search(before(m))
                else None
            ),
        )
        yield (
            (
                rf"{START}(\d{{1,2}})(?:{HYPHEN}| )?((?i:{longest_first(MONTH_SHORTS)}))(?![\w’])\.?"
                rf"(?: ((?:19|20)\d\d)(?![\d%]))?(?: ?-?(?=yil)|-?({CASE})(?![\w’])|(?!\w))"
            ),
            lambda m: (
                f"{ordinal(m[1])} {joined_to(MONTHS[MONTH_SHORTS[m[2].lower()] - 1], m[4] or '')}"
                + (f" {ordinal(m[3])}" + ("" if after(m).startswith("yil") else " yil") if m[3] else "")
                + (" " if after(m).startswith("yil") else "")
                if is_date(m[1], "1")
                else None
            ),
        )

    @staticmethod
    def _years() -> Iterable[Step]:
        yield (
            rf"(?<![\w.’-])((?i:{LONE_MONTHS}))\.-?({CASE})?(?![\w’])",
            lambda m: joined_to(
                MONTHS[(MONTH_SHORTS.get(m[1].lower()) or MONTH_SHORTS[f"{m[1].lower()}."]) - 1], m[2] or ""
            ),
        )

        def years(m: re.Match[str]) -> Said:
            first, last, dash, word, stopped, ending = m.groups()
            if re.match("yil(?:lik|lig|cha)", word or ""):
                return None
            is_year = 1000 < int(first) <= 2100 and not AGO.match(m.string, m.start("word"))
            if not (is_year or "-" in dash or (last and stopped)) or (last and int(last) < 32 and not is_year):
                return None
            said = ordinal(first)
            if last:
                said = f"{said} – {ordinal(last if len(last) > 2 or len(first) < 4 else first[:2] + last)}"
            if word:
                return f"{said} ", m.start("word")
            if "t" in stopped:
                return f"{said} yilda tugʻilgan"
            said = f"{said} {'yillar' if stopped.count('y') > 1 or last else 'yil'}"
            # The full stop at the end of the text stays.
            stop = "." if not ending and stopped.endswith(".") and not after(m).strip() else ""
            return joined_to(said, ending or "") + stop

        yield (
            (
                rf"{START}(\d{{3,4}})(?:\s?[-–—/]\s?(\d{{2,4}}))?(\s?[-–—]\s?| ?)"
                rf"(?:(?P<word>yil\w*|{SEASON})|(y\. ?t\.|t\. ?y\.|yy?\.(?: ?y\.)?|yy?(?=[ ,);-]|$))"
                rf"(?: ?-?({CASE})(?![\w’]))?)"
            ),
            years,
        )
        yield (
            rf"{START}(\d0)(?:{HYPHEN}(\d0))? ?(?=yillar{MONTH_END}(?![\w’])(?! (?:oldin|avval|ilgari|davomida)))",
            lambda m: (f"{ordinal(m[1])}-{ordinal(m[2])}" if m[2] else ordinal(m[1])) + " ",
        )
        # "(1856-1943)" after a name.
        yield (
            r"(?<=[(\[©])(\s?)([12]\d{3}|[5-9]\d\d)\s?[-–—]\s?([12]\d{3}|\d{2,3})(?=\s?[)\].,;])",
            lambda m: (
                f"{m[1]}{ordinal(m[2])} – {ordinal(last)} yillar"
                if int(m[2]) < int(last := m[3] if len(m[3]) > 2 else m[2][:-2] + m[3]) < 2100
                else None
            ),
        )
        yield (
            rf"(?<![\w.,/:-])((?:1[5-9]|20)\d\d)(?:\s?-\s?|\s)?(?=(yil)?)(?:({CASE})(?![\w’])|(?![\w.,:/-]\w))",
            lambda m: (
                None
                if not AFTER_MONTH.search(before(m))
                else f"{ordinal(m[1])} "
                if m[2]
                else joined_to(f"{ordinal(m[1])} yil", m[3] or "") + (" " if m[0][-1] == " " else "")
            ),
        )

    @staticmethod
    def _times() -> Iterable[Step]:
        end = rf"(?: ?-?({CASE})(?![\w’]))?"

        def is_time(hour: str, last: str = "0") -> bool:
            return int(hour) <= 24 and int(last) <= 24

        def named(m: re.Match[str], said: str, *, full: bool) -> str:
            """The word "soat" goes before a full hour that nothing else shows as a time."""
            ahead = before(m)
            if re.match(rf",? (?:\d{{1,2}}[./-]\d\d?[./-]\d\d|\d{{1,2}}[- ]{MONTH}|\d{{4}}-\d\d-)", after(m)):
                full, said = True, said if after(m)[0] == "," else f"{said},"
            if re.search(rf"\d{{4}}(?:[ -]?y(?:il)?\.?)?,? $|{MONTH},? $", ahead):
                return f"soat {said}"
            told = CLOCK_FAR.search(ahead) or not (full or re.search(r"(?:\d|yil\w*|[a-z]{3}(?:da|kuni)) $", ahead))
            return said if told else f"soat {said}"

        def span(m: re.Match[str]) -> Said:
            if not is_time(m[1], m[3]):
                return None
            return f"{clock(m[1], m[2])}dan {joined_to(clock(m[3], m[4]), 'gacha')}"

        def one(m: re.Match[str]) -> Said:
            ahead = before(m)
            if not is_time(m[1]) or (
                not CLOCK_FAR.search(ahead)
                # "21:00 da oʻyin" is a time.
                and not (len(m[1]) == 2 and m[2] in {"00", "30"} and (m[3] or m[1] > "10"))
                and (SCORE.search(ahead) or SCORE_AFTER.match(after(m)))
            ):
                return None
            return named(m, joined_to(clock(m[1], m[2]), m[3] or ""), full=m[2] == "00" and m[3] != "gacha")

        yield (
            rf"{START}(\d{{1,2}}):(\d\d)[:.](\d\d)(?![\w:])(?: daqiqa(?!\w))?",
            lambda m: (
                f"{'' if CLOCK.search(before(m)) else 'soat '}{clock(m[1], m[2])}"
                + (f", {cardinal(int(m[3]))} soniya" if int(m[3]) else "")
                if len(m[1]) == 2 and "." not in m[0] and is_time(m[1])
                else f"{cardinal(int(m[1]))} daqiqa {cardinal(int(m[2]))} butun yuzdan {cardinal(int(m[3]))} soniya"
                if "." in m[0]
                else f"{cardinal(int(m[1]))} soat {cardinal(int(m[2]))} daqiqa {cardinal(int(m[3]))} soniya"
            ),
        )
        yield (
            (
                rf"{START}(\d{{1,2}})[:.]([0-5]\d){HYPHEN}(\d{{1,2}})[:.]([0-5]\d)"
                r"(?: ?-?(?:gacha|da|lar\w*)(?!\w))?(?![\w%]|[.,:]\d)"
            ),
            lambda m: (
                span(m) if m[0].count(":") > 1 or CLOCK_FAR.search(before(m)) or {m[2], m[4]} <= {"00", "30"} else None
            ),
        )
        yield rf"{START}(\d{{1,2}}) ?: ?([0-5]\d){end}(?!\w|[.,:]\d| 000)", one
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d)()(?=[A-Z][a-z])",
            lambda m: said and f"{said} " if (said := one(m)) else None,
        )
        # "soat 9.30 da", "soat 10-30", "9-00 dan 18-00 gacha".
        yield (
            rf"{START}(\d{{1,2}})[.-]([0-5]\d){end}(?![\w%]|[.,:/-]\d)",
            lambda m: (
                joined_to(clock(m[1], m[2]), m[3] or "")
                if is_time(m[1])
                and (
                    CLOCK.search(before(m))
                    or ("-" in m[0] and m[2] == "00" and m[3])
                    or ("." in m[0] and MOMENT.search(before(m)) and AT_MOMENT.match(m[3] or after(m)))
                )
                and not re.match(r" ?(?:soat|ming)", after(m))
                else None
            ),
        )
        yield (
            rf"{START}(\d{{1,3}}) ?: ?(\d{{1,3}}(?: \d{{3}})+|\d{{1,7}})(?:-?({CASE})(?![\w’]))?(?![\w:]|[.,]\d)",
            lambda m: (
                joined_to(f"{joined_to(cardinal(int(m[1])), 'ga')} {value(m[2], measured=True)}", m[3] or "")
                if RATIO.search(before(m)[-30:] + after(m)[:20])
                else joined_to(f"{cardinal(int(m[1]))}-{cardinal(int(m[2]))}", m[3] or "")
                if len(m[2]) < 4
                else None
            ),
        )

    @staticmethod
    def _books() -> Iterable[Step]:
        """Verses: "Yuhanno 3:16", "Baqara, 255", "Qurʼon, 2:255"."""
        yield (
            r"(?<=[ (])(\d{1,3}):(\d{1,3})(?![\d:])",
            lambda m: (
                f"{ordinal(m[1])} sura {ordinal(m[2])} oyat"
                if re.search(r"(?i)(?:qur.?on|sura)[\w’]*[^\w\n]", before(m)[-25:])
                else None
            ),
        )
        # "Ibroniylarga 9,13 da" is a chapter and a verse, no decimal.
        yield (
            (
                rf"(?<!\w)((?:{longest_first(DATA['books'])})(?:ga|da|dan|ning)?),? (\d{{1,3}}),(\d{{1,3}})"
                rf"(?:-(\d{{1,3}}))?(?: ?-?({CASE})(?![\w’]))?(?![\w:-]|,\d)"
            ),
            lambda m: joined_to(
                f"{m[1]}, {ordinal(m[2])} bob {ordinal(m[3])}{f'-{ordinal(m[4])}' if m[4] else ''} oyat", m[5] or ""
            ),
        )
        yield (
            (
                rf"(?<!\w)({longest_first(DATA['books'])})( surasi)?,? (\d{{1,3}})"
                rf"(?: ?: ?(\d{{1,3}})(?:[-–](\d{{1,3}}))?|(?:[-–](\d{{1,3}}))?(?=[).;]|$))(?![\d-])"
            ),
            lambda m: (
                f"{m[1]}{m[2] or ''}, {ordinal(m[3])} bob {ordinal(m[4])}{f'-{ordinal(m[5])}' if m[5] else ''} oyat"
                if m[4]
                else f"{m[1]}{m[2] or ''}, {ordinal(m[3])}{f'-{ordinal(m[6])}' if m[6] else ''} oyat"
            ),
        )

    @staticmethod
    def _short_forms() -> Iterable[Step]:
        def stop(m: re.Match[str]) -> str:
            """The full stop of a short form ends a sentence at the end of a line, of some also before a big letter."""
            last = r"\s*(?:\n|$)|\s+[\"«“]?[A-Z]" if ENDS.match(m[0]) else r"\s*(?:\n|$)"
            return "." if m[0].endswith(".") and re.match(last, after(m)) else ""

        def spaced(m: re.Match[str]) -> str:
            return " " if re.match(r"[\w№+(]", after(m)) else ""

        yield (
            rf"(?<![\w.’/-])({longest_first(PHRASES)})(?![\w’/-])",
            lambda m: PHRASES[m[1]] + (stop(m) or spaced(m)),
        )
        yield (
            rf"(?<![\w.’-])({longest_first(FIELDS)})\.\s?f\.\s?([dn])\.?(?![\w’])",
            lambda m: f"{FIELDS[m[1]]} fanlari {'doktori' if m[2] == 'd' else 'nomzodi'}",
        )
        # "Toshkent sh., Chilonzor t.", "sh. Toshkent".
        yield (
            r"(?<=[\w’»”\"] )(shah|qish|sh|t|v|k|q)\.(?=\s?[,;)\n]|\s?$| [A-Z\d]|(?<!k\.)(?<!q\.) [a-z])",
            lambda m: PLACES[m[1]] + stop(m) if re.search(r"(?<![\w.])[A-Z][\w’]{2,}[»”\"]? $", before(m)) else None,
        )
        yield (
            r"(?<![\w.’/-])(?:(sh|t|v|k|q)\.\s?(?=[A-Z][\w’]{2})|(d|x)\.\s?(?=\d))",
            lambda m: f"{AHEAD_OF_NAMES[m[1] or m[2]]} ",
        )
        yield (
            rf"(?<![\w.@/’])(?<!\d )(?<![^\W\d]-)({longest_first(STOPS)})\.(?![\w’]*@)(?=\s|[,;:)\w(]|$)",
            lambda m: (
                None
                if (m[1] == "xon" and not re.search(r"\d-?$", before(m)))
                or (m[1] == "qav" and not re.search(r"\d-?\s?$", before(m)))
                or (m[1] in {"tel", "mob"} and re.match(r"[^\W\d]", after(m)))
                else STOPS[m[1]] + (stop(m) or spaced(m))
            ),
        )
        yield r"(?<![\w.@/’-])([Tt])el(?=\s?:|\s?[+\d(])", lambda m: f"{m[1]}elefon{spaced(m)}"
        # "du-chor-juma", "dush, chor, jum kunlari", "shan. 10:00".
        yield (
            (
                rf"(?i)(?<![\w.’-])(?:{longest_first(DAYS)})(?:(?:\.?, ?| va |-)(?:{longest_first(DAYS)})){{1,6}}\.?"
                r"(?=((?:,| kun\w*| soat)? \d\d?[:.]\d\d| kun)?)(?![\w’-])"
            ),
            lambda m: (
                re.sub(
                    r"[a-z]+",
                    lambda word: DAYS.get(word[0].lower(), word[0]),
                    re.sub(r"\.?, ?|-", ", ", m[0].rstrip("."), flags=re.IGNORECASE),
                    flags=re.IGNORECASE,
                )
                if m[0].count("-") > 1 or (m[1] and "-" not in m[0])
                else None
            ),
        )
        yield (
            r"(?i)(?<![\w.’-])(dush|sesh|chor|pay|jum|shan|yak)\.?(?=:? \d\d?:\d\d)",
            lambda m: DAYS[m[1].lower()],
        )
        yield (
            rf"(?i)(?<![\w.])({longest_first(DAYS)})\.?{HYPHEN}({longest_first(DAYS)})(?![\w’])\.?",
            lambda m: f"{DAYS[m[1].lower()]}dan {DAYS[m[2].lower()]}gacha",
        )
        yield (
            rf"(?<![\w.@/’#-])({longest_first(CHAT)})(?![\w@’/-]|\.\w)",
            lambda m: None if re.search(r"\d ?$", before(m)) else CHAT[m[1]],
        )
        yield rf"[№#]\s?(\d{{1,5}})[ -]?(?={ORDINAL_NOUN})", lambda m: f"{ordinal(m[1])} "
        yield rf"№\s?(\d{{1,5}}) (?={DOCUMENT})", lambda m: f"{ordinal(m[1])} raqamli "
        yield (
            r"(?<![\w.])(Jan|Shim|Sharq|Gʻarb|Markaz)\.\s?(-?)(?=[A-Z][\wʻ’]*(?:ya|ton|ka|yo|pa|on|iy)(?![\w’]))",
            lambda m: DATA["sides"][m[1]] + (m[2] or " "),
        )
        yield r"№\s?(?=[\w-])|(?<![\w.])(?<!O\()N\s?(?=\d)|(?<![\w&])#\s?(?=\d)", lambda _: "raqami "
        yield r"(?<=xonali )kv(?![\w’])\.?", lambda _: "kvartira"
        # "B. 45", but not "Karimov B. 1990-yilda".
        yield (
            r"(?<![\w.])[Bb]\.\s?(?=\d{1,3}(?!\d))",
            lambda m: None if re.search(r"\w $", before(m)) else "bet ",
        )
        yield START + r"(\d{1,3})\s?-?\s?§", lambda m: f"{ordinal(m[1])} paragraf"
        yield r"§\s?(?=\d)", lambda _: "paragraf "

    @staticmethod
    def _romans() -> Iterable[Step]:
        def number(digits: str) -> int:
            found = from_roman(digits) if digits else 0
            return found if found and roman(found) == digits else 0

        def said(m: re.Match[str]) -> Said:
            numbers = [number(part) for part in re.findall("[IVX]+", m[0])]
            if not all(numbers):
                return None
            named = ROMAN_NOUN.match(m.string, m.end())
            alone = len(m[0]) > 1 and numbers[0] not in {10, 30} and m[0] != "XX"
            starts = alone and re.match(r"\.(?!\w)|\)", after(m))
            # "Sputnik V, I. Karimov".
            if not named and ("," in m[0] or (re.match(r"\. ?[A-Z]", after(m)) and len(m[0]) < 2)):
                return None
            if not (named or KINGS.search(before(m)) or KINDS.search(before(m)) or starts or alone):
                return None
            if not named and KINDS.search(before(m)):
                return cardinal(numbers[0]) if len(numbers) == 1 else None
            words = "-".join(ordinal(each) for each in numbers)
            century = re.match(r" ?(aa?)\.", after(m))
            if century:
                return f"{words} {'asrlar' if century[1] == 'aa' else 'asr'}", m.end() + century.end()
            dash = re.match(HYPHEN, after(m)) if named else None
            return (f"{words} ", m.end() + dash.end()) if dash else words

        yield rf"(?<![\w.’-]){ROMAN}(?:(?:{HYPHEN}|, | va ){ROMAN})*", said

    @staticmethod
    def _ordinals() -> Iterable[Step]:
        yield (
            START
            + r"([1-9])-?(dan|si(?:ning|ni|ga|dan|da)?)(?=,)|"
            + START
            + r"([1-9])-(si(?:ning|ni|ga|dan|da)?)(?!\w)",
            lambda m: ordinal(m[1] or m[3]) + (m[2] or m[4]),
        )
        yield (
            START + r"(\d{1,4})\s?-?\s?(?:i?nchi|chi)(\w{0,8})(?![\w’])",
            lambda m: ordinal(m[1]) + m[2],
        )
        yield (
            START + r"(\d{1,2})\s?-?\s?[\"«“]?([A-Za-z])[\"»”]?(?=[ -]?(?:sinf|guruh))-?",
            lambda m: f"{ordinal(m[1])} {m[2]}" + ("" if after(m)[:1] == " " else " "),
        )

        # Goals: "67' Shomurodov".
        yield START + r"(\d{1,3})['’′](?= [A-Z][a-z])", lambda m: f"{ordinal(m[1])} daqiqa"
        yield START + r"(\d{1,2})-qav\.(?!\w)", lambda m: f"{ordinal(m[1])} qavat"
        yield START + r"(\d{1,4})\s?-\s?b\.(?!\w)", lambda m: f"{ordinal(m[1])} bet"
        yield r"(?:(?<=[^\W\d_])-)?(?<!\d)(\d{1,6})\s?-\s?(?=son(?:li)?(?![\w’]))", lambda m: f"{ordinal(m[1])} "
        yield (
            rf"{START}(1\d|2[01]) (?=asr{MONTH_END}(?![\w’])(?! (?:oldin|avval|ilgari|davomida)))",
            lambda m: f"{ordinal(m[1])} ",
        )

        # "3-, 4- va 5-mashqlar"
        yield (
            rf"{START}(\d{{1,3}})-(?=(?:(?:,|,? (?:va|hamda|yoki)) ?\d{{1,3}}-)+([a-zʻ’]{{3,}}))",
            lambda m: None if COUNTED.match(m[2]) else ordinal(m[1]),
        )

        def listed(m: re.Match[str]) -> Said:
            text, end = m.string, m.end()
            pieces = re.split(r"(\d+)", m[0])
            is_day = DAY_OF.match(text, end)
            found = is_day or LONG_DASH.match(text, end) or BARE.match(text, end)
            named = None if found else NAMED.match(text, end)
            if not found and int(pieces[-2]) <= 31 and not re.search(r"(?<!\w)[A-Z][\w’]* $", before(m)):
                named = named or HALF_DASH.match(text, end)
            if named and not COUNTED.match(text, named.end()):
                found = named
            if not found and not COUNTING.search(before(m)):
                found = (
                    PLURAL.match(text, end)
                    or IN_ROW.match(text, end)
                    or (int(pieces[-2]) <= 20 and RANK.match(text, end))
                    or (re.search(r"(?:^|[\n.!?])\s*$", before(m)) and HEADING.match(text, end))
                    or (ADDRESS.search(before(m)) and AT_ADDRESS.match(text, end))
                )
            if not found or (not is_day and re.match(r"\S*[A-Z]\S*\d", text[end : end + 12])):
                return None
            # "Kv. 15, 4-qavat" are two things, "5, 6-moddalar" is a list.
            apart = "," in m[0] and not is_day and not re.match(r"[-–— ]*[\w’]*lar", after(m))
            words = [
                part
                if not part.isdigit()
                else ordinal(part)
                if n == len(pieces) - 2 or not (apart or (is_day and not 1 <= int(part) <= 31))
                else cardinal(int(part))
                for n, part in enumerate(pieces)
            ]
            words = ["-" if re.fullmatch(HYPHEN, part) else re.sub(r",(?=$)", ", ", part) for part in words]
            return "".join(words) + " ", found.end()

        yield (
            START + rf"\d{{1,4}}(?:(?:, ?| (?:va|hamda|yoki) |{HYPHEN})\d{{1,4}}(?![\d:])){{0,5}}(?![\d:/%]|[.,]\d)",
            listed,
        )

    @staticmethod
    def _sums() -> Iterable[Step]:
        sign = r"\s?[-+×xX*:÷/−–]\s?"
        yield (
            rf"(?<![\w.,/-])-?\d+(?:[.,]\d+)?(?:{sign}\d+(?:[.,]\d+)?){{1,20}}\s?=(?:\s?-?\d+(?:[.,]\d+)?)?(?!\w)",
            lambda m: " ".join(SUMS.get(part) or value(part) for part in re.findall(r"\d+(?:[.,]\d+)?|[^\s\d]", m[0])),
        )
        yield (
            START + r"(\d+)\^(\d+)(?!\w)",
            lambda m: f"{joined_to(cardinal(int(m[1])), 'ning')} {ordinal(m[2])} darajasi",
        )
        yield r"(?<=[\w)°²$%€]) ?= ?(?=[-−]?\d)", lambda m: None if "&" in before(m)[-20:] else " teng "

    @staticmethod
    def _parts() -> Iterable[Step]:
        """Sizes, fractions and other pairs of numbers."""

        def sizes(m: re.Match[str]) -> str:
            numbers = [value(part, measured=True) for part in re.findall(N, m["all"])]
            said = " ".join([*(joined_to(number, "ga") for number in numbers[:-1]), numbers[-1]])
            unit = UNITS[m["unit"]] if m["unit"] else ""
            return joined_to(f"{said} {unit}".strip(), m["end"] or m["spaced"] or "")

        yield (
            rf"{START}({N})\s?(m|sm|mm|cm)\s?[xX×*]\s?(?={N}\s?\2(?![\w’]))",
            lambda m: f"{value(m[1], measured=True)} {UNITS[m[2]]}ga ",
        )
        yield (
            (
                rf"{START}(?P<all>{N}(?:\s?[xX×*]\s?{N}){{1,3}})(?!\d)"
                r"(?:\s?(?P<unit>m|sm|cm|mm|dm|km|px)(?![\w²³])|(?!\.\d))"
                rf"(?:-?(?P<end>{CASE}|li|lik)(?![\w’])| (?P<spaced>{SPACED}|li)(?![\w’]))?"
            ),
            sizes,
        )
        yield rf"{START}({N}) ?×(?![\w/-]| ?\d)", lambda m: f"{value(m[1])} karra"
        yield r"(?<=\w) [x×*] (?=\d)", lambda _: " koʻpaytiruv "
        yield (
            START + r"(\d{1,3})x(?!\w)|(?<![\w,(])(?<!\d va )[x×](?!64|86|32)(\d{1,3})(?!\w|(?:, ?| va )[xyz]\d)",
            lambda m: f"{cardinal(int(m[1] or m[2]))} karra",
        )

        def fraction(m: re.Match[str]) -> Said:
            one, many, rest = int(m[2]), int(m[3]), after(m)
            whole = cardinal(int(m[1])) if m[1] else ""
            if (
                one >= many
                or re.match(r" (?:uy|xonadon|kvartira)(?![\w’])", rest)
                or many > 100
                or one > 20
                or (many > 12 and many % 5 and many not in {16, 32, 64})
            ):
                return None
            if (one, many) == (1, 2) and (whole or HALVED.match(rest)):
                return f"{whole} yarim".strip()
            if (one, many) == (1, 4) and not whole and HALVED.match(rest):
                return "chorak"
            said = f"{cardinal(many)}dan {cardinal(one)}"
            return joined_to(f"{whole} butun {said}" if whole else said, m[4] or "")

        yield (
            (
                rf"{START}(?:(\d{{1,3}}) )?(\d{{1,2}})/(\d{{1,3}})"
                rf"(?: ?-?({CASE}|{OWN})(?![\w’]))?(?![\d/]|[-.]\d|-?[^\W\d_])"
            ),
            fraction,
        )
        yield (
            r"(?:(?<![\w.,])(\d{1,3}) ?)?([½¼¾⅓⅔])",
            lambda m: (
                f"{cardinal(int(m[1]))} yarim"
                if m[1] and m[2] == "½"
                else "yarim"
                if m[2] == "½"
                else (f"{cardinal(int(m[1]))} butun " if m[1] else "")
                + "{1}dan {0}".format(*(cardinal(part) for part in FRACTION_SIGNS[m[2]]))
            ),
        )
        # A blood pressure "120/80" is "yuz yigirmaga sakson", a house "12/4" has "kasr".
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?)\s?/\s?(5|10|100)(?![\w/]|[.,]\d)",
            lambda m: (
                f"{cardinal(int(m[2]))}dan {value(m[1])}"
                if RATED.search(before(m)) and float(m[1].replace(",", ".")) <= int(m[2])
                else None
            ),
        )
        yield (
            START + r"(\d{1,4})/(\d{1,4})(?![\d/])(?:-(?=[^\W\d_])| ?(G[Bb])(?!\w))?",
            lambda m: (
                f"{joined_to(cardinal(int(m[1])), 'ga')} {cardinal(int(m[2]))}{' gigabayt' if m[3] else ''}"
                if (70 <= int(m[1]) <= 400 and 30 <= int(m[2]) <= 140)
                or m[2] in {"64", "128", "256", "512"}
                or int(m[1]) + int(m[2]) == 100
                else f"{cardinal(int(m[1]))}, {cardinal(int(m[2]))}"
                if len(m[1]) == 4
                else f"{cardinal(int(m[1]))} kasr {cardinal(int(m[2]))}"
            ),
        )

    @staticmethod
    def _amount(written: str, big: str | None, last: str | None = None) -> str:
        said = value(written, measured=True)
        if last:
            said = ranged(said, value(last, measured=True))
        return f"{said} {BIG[big]}" if big else said

    @staticmethod
    def _measured(m: re.Match[str], said: str, name: str) -> str:
        """The number with its unit, an ending and what it is for: "soatiga sakson kilometr"."""
        name, _, per = name.partition("|")
        said = joined_to(f"{said} {name}", m["end"] or m["spaced"] or "")
        if m["per"] or per:
            what = per or ("sekundiga" if m["per"] == "s" and re.search("^metr|bit", name) else PER[m["per"]])
            if not re.search(rf"(?<!\w){what}(?!\w)", before(m)):
                said = f"{what} {said}"
        stopped = m[0].endswith(".") and re.match(r"\s*(?:\n|$|[A-Z])", after(m))
        return f"{said}." if stopped else said

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?(?P<big>{longest_first(BIG)})(?![\w’])\.?)?"

        def paid(m: re.Match[str]) -> str:
            whole, decimals = parse(m["a"], measured=True)
            name = MONEY[m["money"]]
            minus = "minus " if m["minus"] else ""
            is_sign = m["money"] in {"$", "€"} or m.start("money") < m.start("a")
            small = "tiyin" if name == "soʻm" else "sent" if name in {"dollar", "yevro"} and is_sign else ""
            if small and len(decimals) == 2 and not (m["big"] or m["b"] or m["per"]):
                parts = [f"{cardinal(whole)} {name}"] if whole or not int(decimals) else []
                parts += [f"{cardinal(int(decimals))} {small}"] if int(decimals) else []
                return minus + joined_to(" ".join(parts), m["end"] or m["spaced"] or "")
            return minus + self._measured(m, self._amount(m["a"], m["big"], m["b"]), name)

        yield (
            (
                rf"(?<![\w’])(?:(?<!\d )|(?=[$€]\d))(?P<minus>-)?(?P<money>{BEFORE})\s?(?P<a>{N})"
                rf"(?:{HYPHEN}(?:{MONEYS})?\s?(?P<b>{N}))?{big}{PER_WHAT}{ENDING}(?![\d])"
            ),
            paid,
        )
        yield (
            (
                rf"{START}(?P<minus>)(?P<a>{N})(?:{HYPHEN}(?P<b>{N}))?{big}\s?(?P<money>{MONEYS})"
                rf"{PER_WHAT}{ENDING}(?![\w’])"
            ),
            paid,
        )
        # "50 ming $", "5 mln.ga", and money and units after a word.
        yield (
            (
                r"(?:(?<=ming )|(?<=yuz ))"
                rf"(?P<money>{MONEYS}){PER_WHAT}{ENDING}(?![\w’])"
            ),
            lambda m: self._measured(m, "", MONEY[m["money"]]).replace("  ", " ").strip(),
        )

    def _numbers(self) -> Iterable[Step]:
        begin = r"(?:(?<=[GMT][Bb]/)|(?<![\w/]))(?<!\d[.,:–—-])"
        yield r"(?<![\w.,])\.(\d{1,3})\s?%", lambda m: f"{decimal(0, m[1])} foiz"
        yield (
            rf"{begin}({N})\s?/\s?({N})\s?(Hz|HZ|Gs|V|W|Vt)(?![\w’])",
            lambda m: f"{ranged(value(m[1]), value(m[2]))} {UNITS[m[3]]}",
        )
        yield (
            begin + r"\d+(?:\.\d+){2,}(?!\w)",
            lambda m: (
                None
                if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", m[0])
                else " nuqta ".join(value(part) for part in m[0].split("."))
            ),
        )
        yield (
            begin + rf"(\d+)\.(\d{{1,2}})(?: ?-?({SPACED})(?![\w’]))?(?![\w%]|[.,]\d)",
            lambda m: (
                joined_to(f"{cardinal(int(m[1]))} nuqta {spelled(m[2])}", m[3] or "")
                if m[2] == "0" or VERSION.search(before(m))
                else None
            ),
        )

        yield (
            begin + r"[1-9]\d{0,2}(?:-[1-9]\d{0,2}){2,}(?![\w-])",
            lambda m: "-".join(cardinal(int(part)) for part in m[0].split("-")),
        )

        def measured(m: re.Match[str]) -> Said:
            unit, ending = m["unit"], m["end"] or m["spaced"]
            if unit == "V" and re.match(r"[ -]?(?:sinf|guruh)", after(m)):
                return None
            name = UNITS[unit]
            if unit == "min" and re.match(rf" (?:{MONEYS})(?![\w’])", after(m)):
                name = "ming"
            if name == "daraja" and re.match(
                r" ?(?:burchak|kenglik|uzunlik|gradus|(?:shim|jan|shq|sharq|gʻarb|sh|j)\.)", after(m)
            ):
                name = "gradus"
            if unit == "m" and ending and m["spaced"] is None and ending == "i":
                return None
            return self._measured(m, self._amount(m["a"], m["big"], m["b"]), name)

        yield (
            rf"([<>≤≥])\s?({N})(?:\s?({UNIT}))?(?![\w’²³])",
            lambda m: (
                f"{joined_to(' '.join(filter(None, [value(m[2]), m[3] and UNITS[m[3]]])), 'dan')} "
                f"{'ortiq' if m[1] in '>≥' else 'kam'}"
            ),
        )
        yield begin + r"(\d+[.,]\d+) s(?![\w’/.-])", lambda m: f"{value(m[1])} soniya"
        yield (
            rf"{begin}({N})(?:{HYPHEN}({N}))?\s?(?:s|c|ts|sr|sentner)\s?/\s?ga(?![\w’])",
            lambda m: f"gektaridan {self._amount(m[1], None, m[2])} sentner",
        )
        big = rf"(?:\s?(?P<big>{BIGS})(?![\w’])\.?)?"
        yield (
            rf"(?:(?<=[^\W\d_])-)?{begin}(?P<a>{N})(?:{HYPHEN}(?P<b>{N}))?{big}\s?(?P<unit>{UNIT})(?![²³\d]){PER_WHAT}{ENDING}(?![\w’])",
            measured,
        )
        yield (
            rf"{begin}(?P<a>{N})(?:{HYPHEN}(?P<b>{N}))?{big}(?: (?P<land>ga)(?![\w’]))",
            lambda m: (
                f"{self._amount(m['a'], m['big'], m['b'])} gektar"
                if LAND.match(m.string, m.end())
                or LAND_AHEAD.search(before(m))
                or ((m["b"] or "," in m["a"]) and re.match(r"[,.;)]", after(m)))
                else None
            ),
        )

        def bigger(m: re.Match[str]) -> Said:
            """A size after the number: "50k", "1,5 mln.ga". "4K" is a kind of video."""
            if m["big"] in {"K", "k"} and (parse(m["a"])[0] in {2, 4, 8} and not m["b"]):
                return None
            said = joined_to(self._amount(m["a"], m["big"], m["b"]), m["end"] or m["spaced"] or m["ta"] or "")
            return said + ("." if m[0].endswith(".") and re.match(r"\s*(?:\n|$|[A-Z])", after(m)) else "")

        yield (
            (
                rf"{begin}(?P<a>{N})(?:{HYPHEN}(?P<b>{N}))?\s?(?P<big>{BIGS})"
                rf"(?: ?-?(?P<ta>{TA})(?![\w’])|{ENDING}(?![\w’])\.?)"
            ),
            bigger,
        )

        def plain(m: re.Match[str]) -> str:
            counts = not (m["glued"] or m["spaced"]) and re.match(" [^\\W\\d_]", after(m))
            said = "yarim" if m["a"] == "0,5" and counts else value(m["a"])
            if m["b"]:
                said = ranged(said, value(m["b"]))
            # "25-yillik" is said without its hyphen.
            return joined_to(said, m["glued"] or m["spaced"] or "") + (" " if m["dash"] else "")

        yield (
            (
                rf"(?:(?<=[^\W\d_])[-–])?{begin}(?P<a>{N})(?:{HYPHEN}(?P<b>{N}))?"
                rf"(?:-?(?P<glued>{TA}|{CASE}|{OWN})(?![\w’])| (?P<spaced>{SPACED})(?![\w’])|(?P<dash>-)(?=[^\W\d_]))?"
            ),
            plain,
        )
        # What is left: digits after letters, and numbers with signs of all kinds between them.
        yield (
            rf"(?:(?<=[^\W\d_])-)?\d+(?:[-.:/]\d+)*(?: ?-?({CASE})(?![\w’]))?",
            lambda m: joined_to(" ".join(value(part) for part in re.findall(r"\d+", m[0])), m[1] or ""),
        )
        yield r"(?<=\d)[-–/](?=\d)", lambda _: " "

    def _signs(self) -> Iterable[Step]:
        yield (
            r"(?<![\w)%°.,])[-−–](?=\d)",
            lambda m: (
                "minus "
                if re.match(rf"{N}\s?(?:°|º|˚|daraja|gradus|%|sph|dptr|, ?[-−]\d)", m.string[m.end() : m.end() + 20])
                or re.match(r"\d+(?:[.,]\d+)?-\d+ ?(?:°|daraja|gradus)", after(m))
                # "-3, kunduzi +6"
                or re.match(r"\d\d?(?![\d-])[^.!?\n]{0,20}\s\+\d\d?(?![\w(-]| ?[\d(])", after(m))
                or re.search(r"(?<!\w)\+\d\d?(?![\w(-]| ?[\d(])[^.!?\n]{0,20}\s$", before(m))
                or re.search(r"[(=:]\s?$", before(m))
                or COLD.search(before(m))
                or re.match(r"\d+[.,]\d\d(?!\d)", after(m))
                else None
            ),
        )
        yield r"(?<=\d[^\W\d_]) [-–](?=\d)|(?<=\d[^\W\d_]{2}) [-–](?=\d)", lambda _: " – "
        yield r"(?<![\w+])\+\s?(?=\d)", lambda _: "plyus "
        # "+22+27 daraja" is a range, "2+3" a sum.
        yield (
            r"(?<=\d)\+(?=\d)",
            lambda m: " plyus " if re.search(r"(?<!\w)\+\d+$", before(m)) else None,
        )
        yield r"(?<=\d)\s?\+\s?(?=\d)", lambda _: " qoʻshuv "
        yield r"(?<=\d)\+(?!\w)", lambda _: " plyus"
        yield (
            r"(?<=\d)[\"”″](?=(?: ?-?li)? ?(?:televizor|monitor|ekran|TV|LED|Smart|smart|noutbuk|disk|truba))",
            lambda _: " duym",
        )
        yield r"(?<=\d)[’'′](?=\d{1,2}[\"”″])", lambda _: " fut "
        yield r"(?<=\d)\* ?(?=(?:mehmonxona|otel|hotel))", lambda _: " yulduzli "
        yield r"±\s?(?=\d)", lambda _: "plyus minus "
        yield r"[~≈]\s?(?=\d)", lambda _: "taxminan "
        # A unit, a size or a sign of money without digits.
        safe = {
            unit for unit in UNITS if re.fullmatch(r"km|kg|sm|mm|mg|ml|kVt|kkal|sek|m²|m³|km²|m2|m3|°C|mln|mlrd", unit)
        }
        yield (
            rf"(?<![\w.,/’-])(?P<unit>{longest_first(safe)})(?![²³\d]){PER_WHAT}{ENDING}(?![\w’/])",
            lambda m: self._measured(m, "", UNITS[m["unit"]]).strip(),
        )
        yield (
            rf"(?<![\w.,/’-])(?P<big>mln|mlrd|trln)\.?(?: ?-?({UNIT_END})(?![\w’]))?(?![\w’])",
            lambda m: joined_to(BIG[m["big"]], m[2] or ""),
        )
        yield r"(?<=ming )(?:m|ga|t|l|g)(?![\w’/])", lambda m: "gektar" if m[0] == "ga" else UNITS[m[0]]
        yield r"[%$€](?![\w])", lambda m: UNITS.get(m[0]) or MONEY[m[0]]
        yield r"°(?=[CS](?!\w))[CS]", lambda _: " daraja"
