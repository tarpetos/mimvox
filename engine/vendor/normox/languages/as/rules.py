"""Assamese: endings and counting words grow together with the number, and Unicode has no number words for it."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps, is_latin, is_letter
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
NUMBERS, ENGLISH = DATA["numbers"].split(), DATA["english"].split()
HUNDREDS, ORDINALS, MONTHS = (["", *DATA[name].split()] for name in ("hundreds", "ordinals", "months"))
BIG, CURRENCIES, UNITS, SHORTS, TITLES = (DATA[name] for name in ("big", "currencies", "units", "shorts", "titles"))
PER = UNITS | DATA["per"]
MONTHS_ENGLISH = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def written(pattern: str) -> str:
    """The pattern for both ways in which Unicode writes the letters with a dot below."""
    for pair, single in (("\u09af\u09bc", "\u09df"), ("\u09a1\u09bc", "\u09dc"), ("\u09a2\u09bc", "\u09dd")):
        pattern = pattern.replace(single, pair).replace(pair, f"(?:{pair}|{single})")
    return pattern


# Letters and vowel signs of the script, without its digits.
A = "\u0980-\u09e5\u09f0\u09f1\u09fe"
W = f"A-Za-z0-9_{A}"
START = rf"(?<![{W}.,/:+-])"
FREE = rf"(?<![{W}.,])"
NUM = r"(?:\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:\.\d+)?)"
DASH = r" ?[-–—] ?"
CASE = "(?:ৰপৰা|ৰে পৰা|লৈকে|তকৈ|কৈ|তেই|ৰেই|লৈ|তে|ৰে|ৰো|তো|কে|মানে|মান|তহে|ত|ৰ|র|ক|ও|েই|ই|হে)"
# An ending after the number, or one that a space cut off: "২০২২ ৰ".
ENDING = rf"(?:(?:-?(?P<ending>{CASE})| (?P<apart>ৰপৰা|ৰ|ত|ক|লৈকে|লৈ|তকৈ))(?![{A}'’]))?"
COUNTER = written("(?:টামান|টা|টি|টো|জনী|জনা|জন|খনি|খন|খিনি|গৰাকী|বাৰ|গুণ)(?:মান)?(?:য়ে|ৱে|ে|য়াই|ীয়া)?" + CASE + "?(?:ই|ও)?")
SPAN = written("(?:দিন|বছৰ|মাহ|সপ্তাহ|ঘণ্টা|ঘন্টা)(?:ীয়া|েকীয়া|েক|ে|জোৰা)?" + CASE + "?")
MONTH = written(
    "(?:জানুৱাৰ[িী]|জানুয়াৰী|ফেব্ৰুৱাৰ[িী]|ফেব্ৰুয়াৰী|মাৰ্চ|এপ্[ৰর]িল|মে['’]?|জুন|জুলাই|আগষ্ট|আগস্ট|[ছচ]েপ্টেম্ব[ৰব]"
    "|অক্[টত]োবৰ|নৱেম্বৰ|নবেম্বৰ|ডি[চছ]েম্বৰ|ব['’]?হাগ|জেঠ|আহাৰ|শাওণ|ভাদ|আহিন|কাতি|আঘোণ|পুহ|মাঘ|ফাগুন|চ['’]?ত)"
)
MONTH_ENGLISH = (
    r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?"
    r"|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?![A-Za-z])"
)


def either(words: Iterable[str]) -> str:
    """One of the words, the longest first. One that ends in a letter of the script may have only an ending after it."""
    shapes = [
        re.escape(word).replace(r"\ ", " ?")
        + (f"(?=(?:{COUNTER}|{CASE})?(?![{A}]))" if re.match(f"[{A}]", word[-1]) else "")
        for word in sorted(words, key=len, reverse=True)
    ]
    return written("(?:" + "|".join(shapes) + ")")


UNIT = rf"(?:{either(UNITS)})(?![A-Za-z0-9])"
MORE = rf"(?: ?(?P<big>{either(BIG)})(?![A-Za-z]))?"
CURRENCY = f"(?P<currency>{either(CURRENCIES)})"
EACH = written(
    rf"(?: ?/ ?(?P<per>{either(p for p in PER if p[0] not in '%°℃º')}(?![A-Za-z])"
    rf"|(?:কেজি|কিলো|দিন|মাহ|বছৰ|জন|লিটাৰ|ঘণ্টা|প্লেট|ডজন|টা|পেকেট|কুইণ্টল|বিঘা|নিশা|ৰাতি|ছাত্ৰ|পিচ|কপি)(?![{A}])))?"
)
MINUS = r"(?:(?<![^\s(=:,])(?P<minus>[-−–]))?"
HALF_DAY = r"[AaPp]\.?[Mm]\.?(?![A-Za-z])"
HOUR = rf"(?: ?(?P<noun>(?:বজা|ঘটিকা)(?:{CASE})?)(?![{A}]))?"
LETTER = "(?:এইচ|এফ|এল|এম|এন|এছ|এচ|এক্স|এ|বি|চি|ছি|ডি|ই|জি|আই|জে|কে|অ['’]?|পি|কিউ|আৰ|টি|ইউ|ভি|ডব্লিউ|ৱাই|জেড)"

THINGS = "টকা|হাজাৰ|লাখ|কোটি|কেজি|কিলো"
COUNT_AFTER = re.compile(rf" ?(?:{COUNTER}|{SPAN}|মিনিট|দিনমান|ঘৰ|ডজন|প্লেট|কাপ|{THINGS})(?![{A}])")
NO_YEAR_AFTER = re.compile(
    written(
        rf" ?(?:{COUNTER}|মিটাৰ|বিঘা|ঘৰ|লোক|ছাত্ৰ|আসন|পৰিয়াল|বছৰ|দিন|শব্দ|হেক্টৰ|ফুট|নম্বৰ|মানুহ|শিক্ষক|পদ|কৰ্মচাৰী"
        rf"|লিটাৰ|গছ|কুইণ্টল|মেগাৱাট|{THINGS}|{UNIT})"
    )
)
AMOUNT_AFTER = re.compile(rf" ?(?:{THINGS}|শতাংশ|ডিগ্ৰী|{UNIT}|মিটাৰ|কিলোমিটাৰ|চেণ্টিমিটাৰ|মিলিমিটাৰ|লিটাৰ)")
NO_CODE_AFTER = rf"(?![\d%]|[.,/:]\d| ?(?:জন|খন|টা|{THINGS}))"
SCORE_NEAR = re.compile(
    r"টেনিছ|বেডমিণ্টন|ভলীবল|ফাইনেল|গ['’]?ল|পৰাজ|পৰাস্ত|জয়|ব্যৱধান|ড্ৰ|স্ক['’]?ৰ|ফলাফল|ছেট|মেচ|হৰুৱ|জিকি|(?i:score|match)"
)
CRICKET_NEAR = re.compile("ৰান|উইকেট|অভাৰ|ইনিংছ|ক্ৰিকেট|ৱিকেট|IPL|T20")
RATED_NEAR = re.compile(r"নম্বৰ|মাৰ্ক|ৰেটিং|পৰীক্ষা|পাইছ|পালোঁ|ৰিভিউ|স্ক['’]?ৰ|(?i:rating|marks)")
PHONE_BEFORE = re.compile(
    rf"(?i)(?<![{W}])(?:ফোন|ম['’]?বাইল|ফ['’]?ন|কল|ডায়েল|হেল্পলাইন|হুৱাটছ|হোৱাটছ|call|phone|ph|mobile|mob|whatsapp"
    rf"|helpline)(?:এপ|{CASE})?(?![{W}])[^.।!?\d\n]{{0,12}}$"
)
CALLED_AFTER = " ?(?:নম্বৰ|নং)?(?:ত|লৈ) (?:ফোন|কল|ডায়েল|যোগাযোগ)"
CODE_BEFORE = re.compile(
    rf"(?i)(?<![{W}])(?:পিন|ক['’]?ড|OTP|ওটিপি|পাছৱৰ্ড|একাউণ্ট|একাউন্ট|A/C|আধাৰ|ৰোল|IFSC|PIN|code|password|PNR|account"
    rf"|roll|ID|আইডি|ৰেজিষ্ট্ৰেচন|(?:টিকট|টোকেন|অৰ্ডাৰ|মিটিং|বুকিং|ট্ৰেকিং|গ্ৰাহক|ৰেফাৰেন্স|ticket|order|meeting|booking)"
    rf" ?(?:নম্বৰ|নং|number|no))(?![{W}])[^.।!?\d\n]{{0,14}}$"
)
ADDRESS_BEFORE = re.compile(
    r"(?i)(?:ঘৰ|বাৰী|বাড়ী|দাগ|পট্টা|গোচৰ|নং|নম্বৰ|আদেশ|প্লট|house|h/?no|no)\.?[ :ঃ]*(?:নং|নম্বৰ|no)?\.?[ :ঃ-]*$"
)
DATE_BEFORE = re.compile(r"(?:তাৰিখ|তাং|দিনাংক|[Dd]ate|জন্ম|সভা|বন্ধ)[ :ঃ-]*$")
PART_OF_DAY_BEFORE = re.compile(
    written(r"(?:পুৱা|দুপৰীয়া|দুপৰ|আবেলি|গধূলি|সন্ধিয়া|সন্ধ্যা|ৰাতি|নিশা|দিনৰ|প্ৰাতঃ|প্ৰাতঃকাল|ভোৰ|পুৱাৰ|বিয়লি)[ :,]*(?:প্ৰায়|ঠিক)? ?$")
)
COLD_BEFORE = re.compile("(?:উষ্ণতা|তাপমাত্ৰা|পাৰা|ডিগ্ৰী)[^।\n]{0,30}$")
COLD_AFTER = re.compile(" ?(?:[%°℃º]|ডিগ্ৰী|শতাংশ)")
PARTS = ["", "", "দ্বিতীয়াংশ", "তৃতীয়াংশ", "চতুৰ্থাংশ", "পঞ্চমাংশ", "ষষ্ঠাংশ", "সপ্তমাংশ", "অষ্টমাংশ", "", "দশমাংশ"]
SIGNS = {
    "+": "যোগ", "-": "বিয়োগ", "−": "বিয়োগ", "–": "বিয়োগ", "×": "গুণ", "x": "গুণ", "*": "গুণ", "÷": "হৰণ", "/": "হৰণ",
    "=": "সমান",
}  # fmt: skip
# Pairs that people say side by side when they guess: "দহ-পোন্ধৰ জন".
GUESSED = {(10, 12), (10, 15), (15, 20), (20, 25), (25, 30), (5, 7), (2, 4)}
BOOKS = (
    "আদিপুস্তক|যাত্ৰাপুস্তক|গীতমালা|হিতোপদেশ|যিচয়া|যিৰিমিয়া|মথি|মাৰ্ক|লূক|যোহন|পাঁচনি|ৰোমীয়া|কৰিন্থীয়া|গালাতীয়া"
    "|ইফিচীয়া|ফিলিপীয়া|ইব্ৰী|যাকোব|পিতৰ|প্ৰকাশিত বাক্য|গীতা|কোৰআন"
)
# The digit two after a word says it again: "লগে২". With a space only after words that people often double.
TWICE = re.compile(
    written(
        rf"(?<![{W}])(?:(?P<word>[{A}]{{3,}})|(?P<often>লগে|ধীৰে|বেলেগ|সময়ে|মাজে|ঘৰে|লাহে|ডাঙৰ|সৰু|নতুন|কেতিয়াবা|ঠায়ে|বাৰে"
        rf"|নিজৰ) )২(?![\d.,:/{A}%-]| ?(?:{COUNTER}|টকা|নং|নম্বৰ|বজা|তাৰিখ|শ্ৰেণী|{MONTH}))"
    )
)


def words(number: int) -> str:
    if number < 100:
        return NUMBERS[number]
    out = []
    for size, name in ((10**7, "কোটি"), (10**5, "লাখ")):
        if number >= size:
            out += [words(number // size), name]
            number %= size
    if number >= 1000:
        thousands = number // 1000
        out.append({1: "এহেজাৰ", 2: "দুহেজাৰ"}.get(thousands) or f"{NUMBERS[thousands]} হাজাৰ")
        number %= 1000
    if number >= 100:
        out.append(HUNDREDS[number // 100])
        number %= 100
    return " ".join([*out, NUMBERS[number]] if number else out)


def year(number: int) -> str:
    if not 1100 <= number <= 1999:
        return words(number)
    return f"{NUMBERS[number // 100]}শ" + (f" {NUMBERS[number % 100]}" if number % 100 else "")


def spell(text: str) -> str:
    return " ".join(NUMBERS[int(sign)] for sign in text if sign.isdigit())


def value(text: str) -> float:
    return float(text.replace(",", ""))


def number(text: str) -> str:
    """The words for a number as people write it."""
    whole, _, decimals = text.replace(",", "").partition(".")
    if decimals == "00":
        decimals = ""
    if len(whole) > 15 or (len(whole) > 1 and whole[0] == "0" and not decimals):
        return spell(whole)
    return words(int(whole)) + (f" দশমিক {spell(decimals)}" if decimals else "")


def short(said: str) -> str:
    """One and two are short before a counting word and grow together with it: "এটা", "দুজন"."""
    return re.sub(r"(?<![^ ])(?:এক|দুই)$", lambda m: "এ" if m[0] == "এক" else "দু", said)


def pair(first: str, last: str) -> str:
    low, high = value(first), value(last)
    if high - low == 1 or (low, high) in GUESSED:
        return f"{number(first)}-{number(last)}"
    return f"{number(first)}ৰ পৰা {number(last)}"


def part(m: re.Match[str], name: str) -> str:
    return m.groupdict().get(name) or ""


def ending(m: re.Match[str]) -> str:
    return (part(m, "ending") or part(m, "apart")).replace("র", "ৰ")


def after(m: re.Match[str]) -> str:
    """The ending and what the price or the speed is for."""
    per = part(m, "per")
    return ending(m) + (f" প্ৰতি {PER.get(per, per)}" if per else "")


def before(m: re.Match[str]) -> str:
    return ahead(m.string, m.start())


def rest(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 40]


def scaled(said: str, m: re.Match[str]) -> str:
    big = BIG.get(part(m, "big"))
    if not big:
        return said
    if big == "শ":
        return ("ছ" if said == NUMBERS[6] else short(said)) + big
    if big in {"হাজাৰ", "হেজাৰ"} and said in NUMBERS[1:3]:
        return f"{short(said)}হেজাৰ"
    return f"{said} {big}"


def look_up(table: Mapping[str, str], word: str) -> str:
    """The spaces in a short form may be missing: "কিঃমিঃ" and "কিঃ মিঃ"."""
    return table.get(word) or next(said for key, said in table.items() if key.replace(" ", "") == word.replace(" ", ""))


def signed(m: re.Match[str]) -> str:
    """A dash before a number is a minus before degrees and percents, else it only joins: "বিধেয়ক -২০১৬"."""
    sign = part(m, "minus")
    cold = COLD_AFTER.match(m.string, m.end("n")) or COLD_BEFORE.search(before(m))
    return "মাইনাছ " if sign == "−" or (sign and cold) else sign


def money(m: re.Match[str]) -> str:
    unit, amount = CURRENCIES[m["currency"]], m["n"]
    if part(m, "to"):
        return f"{scaled(pair(amount, m['to']), m)} {unit}{after(m)}"
    whole, _, cents = amount.partition(".")
    if len(cents) == 2 and int(cents) and not m["big"]:
        return f"{number(whole)} {unit} {NUMBERS[int(cents)]} {'পইচা' if unit == 'টকা' else 'চেণ্ট'}{after(m)}"
    return f"{scaled(number(amount), m)} {unit}{after(m)}"


def rupees(m: re.Match[str]) -> str:
    named = re.search(r"টকা[ :ঃ]*$", before(m))
    return f"{scaled(number(m['n']), m)}{'' if named else ' টকা'}{after(m)}"


def paise(m: re.Match[str]) -> str:
    whole, _, cents = m["n"].partition(".")
    return f"{number(whole)} টকা" + (f" {NUMBERS[int(cents)]} পইচা" if int(cents) else "") + ending(m)


def date(m: re.Match[str]) -> Said:
    day, month, of = int(m["day"]), int(m["month"]), m["year"]
    if month > 12 >= day:
        day, month = month, day
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    full = int(of) if len(of) == 4 else int(of) + (2000 if int(of) < 50 else 1900)
    return f"{NUMBERS[day]} {MONTHS[month]} {year(full)}{ending(m)}"


def short_date(m: re.Match[str]) -> Said:
    day, month = int(m["day"]), int(m["month"])
    if ("-" in m[0] and day <= month) or not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    if not (re.match(" ?(?:তাৰিখ|ইং)", rest(m)) or DATE_BEFORE.search(before(m))):
        return None
    return f"{NUMBERS[day]} {MONTHS[month]}{ending(m)}"


def english_date(m: re.Match[str]) -> Said:
    if not 1 <= int(m["day"]) <= 31:
        return None
    month = MONTHS[MONTHS_ENGLISH.index(m["month"][:3].lower()) + 1]
    return f"{NUMBERS[int(m['day'])]} {month}{' ' + year(int(m['year'])) if m['year'] else ''}{ending(m)}"


def days(m: re.Match[str]) -> str:
    """The month takes the ending "to" when it has none: "১২–১৪ জানুৱাৰী" is "বাৰৰ পৰা চৈধ্য জানুৱাৰীলৈ"."""
    said = pair(m["a"], m["b"])
    whole = " পৰা " in said and not re.match(r" ?(?:পৰ্যন্ত|লৈ|,? ?\d{4})", rest(m))
    return f"{said} {m['month']}{'লৈ' if whole else ''}"


def years(m: re.Match[str]) -> Said:
    first, last = int(m["a"]), m["b"]
    if NO_YEAR_AFTER.match(rest(m)):
        return None
    if len(last) == 2:
        follows = first % 100 < int(last) or first % 100 == 99
        return f"{year(first)}-{NUMBERS[int(last)]}{ending(m)}" if follows else None
    if first >= int(last):
        return None
    to = ending(m) or ("" if re.match(" ?(?:চন|বৰ্ষ)", rest(m)) else "লৈ")
    return f"{year(first)}ৰ পৰা {year(int(last))}{to}"


def clock(hour: int, minute: int, noun: str = "বজা", end: str = "") -> str:
    """Half and quarter stand before the hour, other minutes after "বাজি"."""
    hour = hour % 12 or 12
    if minute % 15:
        return f"{NUMBERS[hour]} বাজি {NUMBERS[minute]} মিনিট{end}"
    said = {
        0: NUMBERS[hour],
        15: f"চোৱা {NUMBERS[hour]}",
        30: {1: "ডেৰ", 2: "আঢ়ৈ"}.get(hour, f"চাৰে {NUMBERS[hour]}"),
        45: f"পৌনে {NUMBERS[hour % 12 + 1]}",
    }[minute]
    return f"{said} {noun}{end}"


def part_of_day(hour: int, half: str) -> str:
    if half:
        hour = hour % 12 + (12 if half[0] in "pP" else 0)
    parts = ((4, "নিশা"), (11, "পুৱা"), (12, "দিনৰ"), (15, "দুপৰীয়া"), (18, "আবেলি"), (20, "সন্ধিয়া"), (25, "নিশা"))
    return next(name for end, name in parts if hour < end)


def noun_and_end(m: re.Match[str]) -> tuple[str, str]:
    noun = m["noun"] or "বজা"
    name = "ঘটিকা" if noun.startswith("ঘটিকা") else "বজা"
    return name, ending(m) or noun.removeprefix(name)


def time(m: re.Match[str]) -> Said:
    hour, minute, half = int(m["hour"]), int(m["minute"] or 0), m["half"] or ""
    if hour > 24 or minute > 59 or not (m["minute"] or half):
        return None
    clock_follows = re.match(r" ?পৰা \d{1,2}(?:[:.]\d\d)? ?(?:বজা|ঘটিকা)", rest(m))
    # "পুৱা ৯.৩০" is a time, "৯.৩০" and "নিশা ৯.৩০ ডিগ্ৰী" are not.
    near = PART_OF_DAY_BEFORE.search(before(m)) and not AMOUNT_AFTER.match(rest(m))
    if m["sign"] == "." and not (half or m["noun"] or clock_follows or near):
        return None
    said = clock(hour, minute, *noun_and_end(m))
    if (half or hour > 12 or not hour) and not PART_OF_DAY_BEFORE.search(before(m)):
        return f"{part_of_day(hour, half)} {said}"
    return said


def times(m: re.Match[str]) -> Said:
    ends = [(int(m[f"h{n}"]), int(m[f"m{n}"] or 0), m[f"p{n}"] or "") for n in "12"]
    if any(hour > 24 or minute > 59 for hour, minute, _ in ends):
        return None
    exact = any(m[name] for name in ("m1", "m2", "p1", "p2"))
    noun, end = noun_and_end(m)
    if not exact and not m["noun"]:
        return None
    if not exact and end not in {"", "লৈ", "লৈকে"}:
        # "৭-৮ বজাত" is a guess.
        return f"{NUMBERS[ends[0][0]]}-{NUMBERS[ends[1][0]]} {noun}{end}"
    first, last = (
        (f"{part_of_day(hour, half)} " if half or hour > 12 else "") + clock(hour, minute, noun)
        for hour, minute, half in ends
    )
    return f"{first}ৰ পৰা {last}{end or 'লৈ'}"


def phone(m: re.Match[str]) -> str:
    groups = re.findall(r"\d+", m["number"])
    out = []
    for n, group in enumerate(groups):
        if len(group) == 12 and group.startswith("91"):
            out += [spell(group[:2]), spell(group[2:7]), spell(group[7:])]
        elif len(group) == 10:
            out += [spell(group[:5]), spell(group[5:])]
        elif len(group) >= 8 and n == len(groups) - 1:
            out += [spell(group[at : at + 4]) for at in range(0, len(group), 4)]
        else:
            out.append(spell(group))
    return ("প্লাছ " if m["number"].startswith("+") else "") + ", ".join(out) + ending(m)


def digits_after(what: re.Pattern[str]) -> Callable[[re.Match[str]], Said]:
    return lambda m: spell(m["number"]) + ending(m) if what.search(before(m)) else None


def code(m: re.Match[str]) -> Said:
    """The letters stay and the digits come one by one: "AS01AB1234"."""
    text = m[0]
    if sum(sign.isdigit() for sign in text) < 3 or not re.search("[A-Za-z]", text):
        return None
    if re.fullmatch(r"\d+[A-Za-z]{1,5}|[A-Za-z]+-?\d{1,3}|[A-Za-z]{3,}-?(?:19|20)\d\d", text):
        return None
    return " ".join(spell(piece) if piece.isdigit() else piece for piece in re.findall(r"\d+|[A-Za-z]+", text))


def slash(m: re.Match[str]) -> str:
    a, b, end, following = m["a"], m["b"], ending(m), rest(m)
    near = before(m) + following
    first, second = value(a), int(b)
    out_of = f"{number(b)}ৰ ভিতৰত {number(a)}{end}"
    if "." in a or first == second == 10 or (b in {"5", "10", "50", "100"} and RATED_NEAR.search(near)):
        return out_of
    if second <= 10 and first >= 11 and CRICKET_NEAR.search(near) and not ADDRESS_BEFORE.search(before(m)):
        return f"{number(b)} উইকেটত {number(a)}" + (end or ("" if re.match(" ?ৰান", following) else " ৰান"))
    if first >= second or ADDRESS_BEFORE.search(before(m)):
        return f"{number(a)} বাই {number(b)}{end}"
    if re.match(" ?টকা", following):
        return f"{number(a)}-{number(b)}"
    if second == first + 1 > 2 and COUNT_AFTER.match(following) and not re.match(" ?(?:কাপ|কেজি|কিলো)", following):
        return f"{number(a)}-{number(b)}"
    if re.match(" ?(?:অংশ|ভাগ)", following):
        return f"{number(b)} ভাগৰ {number(a)}"
    if (a, b) == ("1", "2"):
        return f"আধা{end}"
    if first < second <= 4 and re.match(" ?(?:কাপ|চামুচ|গিলাছ)", following):
        return f"{number(b)}ভাগৰ {short(number(a))}ভাগ"
    if second < len(PARTS) and PARTS[second]:
        return f"{number(a)} {PARTS[second]}{end}"
    return f"{number(a)} বাই {number(b)}{end}"


def fraction(m: re.Match[str]) -> str:
    whole, quarters = int(m["n"] or 0), {"½": 2, "1/2": 2, "¼": 1, "1/4": 1, "¾": 3, "3/4": 3}[m["part"]]
    if not whole:
        return ["এক চতুৰ্থাংশ", "আধা", "তিনি চতুৰ্থাংশ"][quarters - 1]
    if quarters == 2:
        return {1: "ডেৰ", 2: "আঢ়ৈ"}.get(whole, f"চাৰে {words(whole)}")
    return f"চোৱা {words(whole)}" if quarters == 1 else f"পৌনে {words(whole + 1)}"


def score(m: re.Match[str]) -> Said:
    near = before(m)[-60:] + rest(m)
    return f"{number(m['a'])}-{number(m['b'])}{ending(m)}" if SCORE_NEAR.search(near) else None


def span(m: re.Match[str]) -> Said:
    a, b, unit = m["a"], m["b"], part(m, "unit")
    if value(a) >= value(b):
        return f"{number(a)}-{number(b)}{ending(m)}" if value(a) < 30 or unit else None
    said = pair(a, b)
    if unit:
        return f"{said} {look_up(UNITS, unit)}{after(m)}"
    if m["counter"]:
        if (a, b) == ("1", "2"):
            return f"এ{m['counter']}-দু{m['counter']}"
        return "-".join(short(each) for each in said.split("-")) + m["counter"]
    return scaled(said, m) + after(m)


def measure(m: re.Match[str]) -> str:
    unit = m["unit"]
    name = look_up(UNITS, unit)
    # "মিঃ" is a minute or a metre.
    if unit in {"মি.", "মিঃ"}:
        long = unit == "মি." or value(m["n"]) >= 60 or re.match(" ?(?:দীঘল|দৌৰ|ওখ|বহল|দূৰ)", rest(m))
        if not long or re.search("(?:বাজি|ঘণ্টা) $", before(m)):
            name = "মিনিট"
    return f"{signed(m)}{scaled(number(m['n']), m)} {name}{after(m)}"


def ordinal(m: re.Match[str]) -> Said:
    count, sign = int(m["n"]), part(m, "sign") or part(m, "glued")
    if not count or (sign == "শ" and not re.match(" ?(?:শ্ৰেণী|শতিকা|মান|অধ্যায়|বাৰ্ষিক)", rest(m))):
        return None
    if count < len(ORDINALS) and (sign != "তম" or count <= 10):
        return ORDINALS[count]
    return f"{words(count)}তম"


def grade(m: re.Match[str]) -> Said:
    return f"{ORDINALS[int(m['n'])]} শ্ৰেণী" if 1 <= int(m["n"]) <= 12 else None


def count(m: re.Match[str]) -> str:
    """A number with the counting word or the ending that belongs to it."""
    written_so, following = m["n"], rest(m)
    if re.fullmatch(r"0\d", written_so) and re.match(rf" ?[{A}]", m.string[m.end("n") : m.end("n") + 2]):
        # "০১ জুন", "০৫ জন"
        written_so = written_so[1]
    said, sign = number(written_so), signed(m)
    if part(m, "counter"):
        # "এহেজাৰ জন" and "৩.৫ জন" stay apart when they are written so, "পাঁচজন" and "এহেজাৰটা" do not.
        high = said.endswith(("হাজাৰ", "হেজাৰ", "লাখ", "কোটি")) and not m["counter"].startswith(("ট", "খ"))
        apart = (high or "." in m["n"]) and m.string[m.end("n")] == " "
        return f"{sign}{short(said)}{' ' if apart else ''}{m['counter']}"
    if part(m, "span"):
        glued = short(said)
        return f"{sign}{glued}{'' if glued != said else ' '}{m['span']}"
    if re.fullmatch(r"1[1-9]\d\d", written_so) and not NO_YEAR_AFTER.match(following):
        of = int(written_so)
        named = re.match(" ?(?:চন|খ্ৰী|শক|ইং|বৰ্ষ|চাল)", following) or re.search("(?:চন|ইং|শক) ?$", before(m))
        if named or ending(m) or (of % 100 and of >= 1800):
            said = year(of)
    return f"{sign}{said}{ending(m)}"


def feet(m: re.Match[str]) -> str:
    return f"{number(m['feet'])} ফুট" + (f" {number(m['inches'])} ইঞ্চি" if part(m, "inches") else "")


def angle(m: re.Match[str]) -> str:
    seconds = f" {number(m['seconds'])} ছেকেণ্ড" if m["seconds"] else ""
    return f"{number(m['n'])} ডিগ্ৰী {number(m['minutes'])} মিনিট{seconds}"


def verse(m: re.Match[str]) -> str:
    last = f"ৰ পৰা {number(m['last'])}" if m["last"] else ""
    return f"{number(m['chapter'])} অধ্যায় {number(m['verse'])}{last} পদ"


EYES = re.compile("চছমা|চশমা|লেন্স|চকু")


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:পুৱা|দুপৰীয়া|আবেলি|গধূলি|সন্ধিয়া|ৰাতি|নিশা)[^\\s\\d]*"
TO_WORD, HOURLY = "ৰ পৰা|ৰপৰা", "বাছ|ৰেল|ট্ৰেইন|ফ্লাইট"
WEEKDAYS = "সোম|মঙ্গল|বুধ|বৃহস্পতি|শুক্ৰ|শনি|দেও"
MONTH_SHORTS = {
    "জানু": "জানুৱাৰী",
    "ফেব্ৰু": "ফেব্ৰুৱাৰী",
    "এপ্ৰি": "এপ্ৰিল",
    "আগ": "আগষ্ট",
    "ছেপ্টে": "ছেপ্টেম্বৰ",
    "অক্টো": "অক্টোবৰ",
    "নৱে": "নৱেম্বৰ",
    "ডিচে": "ডিচেম্বৰ",
}


class Rules(Steps):
    signs = {0x9E6 + digit: str(digit) for digit in range(10)}  # noqa: RUF012

    def prepare(self, text: str) -> str:
        # Only the digit of the script says a word again, and all digits look alike in the steps.
        return self.known_forms(super().prepare(TWICE.sub(lambda m: m[0][:-1] + "²", text)))

    def known_forms(self, text: str) -> str:
        """Forms that the steps do not know, written as others that they know."""
        forms = [
            # A day that starts with its year, as in "2013.7.11" and in time stamps
            (
                (
                    r"(?<![\w.,/=-])(?<![A-Za-z] )((?:19|20)\d\d)\.(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01])"
                    r"(?![\d/]|[.-]\d)"
                ),
                lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}",
            ),
            (r"(?<=:\d\d\.\d{3})Z(?=\d)", " "),
            (r"(?<=[+-]\d:\d\d)(?=\d{4}-\d\d-\d\dT)", " "),
            (r"(?<=\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d?:?\d\d)?(?![\d:])", r" \1"),
            # "$ 49,99" and "2,85, 416"
            (r"(?<=[$€£])( ?\d{1,3}),(\d\d)(?![\d,]|\.\d)", r"\1.\2"),
            (r"(?<![\d,.])(\d{1,2}(?:,\d\d)+), (\d{3})(?![\d,]|\.\d)", r"\1,\2"),
            (r"(?<![\w#])# (?=\d+(?!\w))", "#"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:ফুট|মি|চে|ইঞ্চি)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:ফুট|মি|চে|ইঞ্চি|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 বাই ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!ফুট|মি|চে|ইঞ্চি|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0980-\u09ff]{2,}\.?(?: [\u0980-\u09ff]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:টকা|টঃ)\.?)? ?\d)"
                ),
                r"\1 গুণ ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹|(?:টকা|টঃ)\.? ?\d)|(?<=[\u0980-\u09ff]) ?= ?(?=(?:₹|(?:টকা|টঃ)\.?)? ?\d)", " সমান "),
            (r"(?<=[xX×])( ?\d[\d.]*) ?cm(?!\w)", r"\1 চেণ্টিমিটাৰ"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{ENGLISH[int(m[1])]} এক্স"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ইঞ্চি"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"এক্স {ENGLISH[int(m[1])]}"),
            (r"টী-?(?=২০|20)", "টি-"),
            (
                r"(?<![\w-])([B-Z])([1-9])(?![\w.-])(?: (?=(?:টো|লৈ|ৰ|ত|ক)(?!\w)))?",
                lambda m: f"{m[1]} {ENGLISH[int(m[2])]}",
            ),
            # The plates of vehicles: "এ এছ ০৫ চি : ৯৭৭৭"
            (
                rf"(?<![{A}])((?:এ ?)?এছ) ?(\d\d) ?({LETTER}) ?: ?(\d{{3,4}})(?!\d)",
                lambda m: f"{m[1]} {spell(m[2])} {m[3]} {spell(m[4])}",
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {ENGLISH[int(m[2])]}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {ENGLISH[int(m[1])]} N {ENGLISH[int(m[2])]}"),
            (r"(?<![\w-])([BGP])2([BCGP])(?!\w)", r"\1 টু \2"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:ঘ[ণন]্টা))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (rf"(?<![\w.,:/-])(\d{{1,2}}\.[1-9])0(?= ?(?:{TO_WORD}) [\d.]+ ?(?:লাখ|কোটি))", r"\1"),
            # Hours with a dot
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}})\.([0-5]\d)"
                    rf"(?= ?(?:{TO_WORD}|[-–]) ?\d{{1,2}}[.:][0-5]\d(?![\d%]))"
                ),
                r"\1:\2",
            ),
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:বজা))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|শতাংশ|কি|লাখ|কোটি|টকা|ডিগ্ৰী|মি[.টল]|চে))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:ৰ))? (?:{HOURLY}))", r"\1:\2"),
            # Short names of months and weekdays
            (
                rf"(?<![\u0980-\u09ff.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0980-\u09ff])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0980-\u09ff])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1বাৰ", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            # Cards and vehicles
            (
                (
                    r"(?<![\w.,/₹$-])(?!(?:(?:19|20)\d\d ?){3})(?:\d{4}(?: \d{4}){2,3}|1800 \d{3} \d{4})"
                    r"(?![\w%]| \d|[.,/:-]\d)"
                ),
                lambda m: ", ".join(spell(p) for p in m[0].split(" ")),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {spell(m[2])}"),
            (r"(?<=\d) ?(?:KMPH|[Kk]mph)(?!\w)", " km/h"),
            (r"(?<=[½¼¾]) ?kg(?!\w)", " কেজি"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def _touch(self, first: str, second: str) -> bool:
        # A full stop of some keyboards is a number sign to Unicode, and the end of an emoji a vowel sign.
        return first != "\ufe0f" and second != "৷" and super()._touch(first, second)

    @staticmethod
    def _dialled(keys: str) -> str:
        return " ষ্টাৰ ".join(spell(part) for part in keys.split("*") if part)

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        """The rest of the word whose start was read together with the number: "কোটিৰো" of "৫ কোটিৰো"."""
        last = text[at - 1]
        return is_letter(last) and not last.isdigit() and is_latin(last) == is_latin(text[at])

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:،,])([+−–-])\s?(\d{1,2}[.]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[.]\d\d?)([+−–-])(?!\s?\d)",
            self.lens,
        )
        yield from ((written(what), by) for what, by in [*self._names(), *self._times(), *self._counts()])

    def _names(self) -> Iterable[tuple[str, Callable[[re.Match[str]], Said]]]:
        """Numbers that are read digit by digit, dates and money."""
        full_year = r"(?P<year>(?:1[5-9]|20)\d\d)(?!\d)"
        yield (
            (
                rf"(?<![{A}\w@.-])[{A}\w-]{{1,60}}(?:\.[{A}\w-]{{1,60}}){{0,5}}\.(?:com|in|org|net|gov|edu|co|io|pdf)"
                r"(?:/[A-Za-z]\S*)?(?![A-Za-z])|@\w+"
            ),
            lambda m: m[0],
        )
        # "ড°", "ডাঃ" and "ড০", with a zero for the ring.
        yield (
            rf"(?<![{W}.])(?P<title>ড|ডা|মো|মু)(?:[ঃ:.°º˚॰৹]|[0oO০](?![{W}]))",
            lambda m: TITLES[m["title"]],
        )
        yield rf"{START}24 ?[/xX×*] ?7(?![{W}])", lambda _m: "চৌব্বিশ ঘণ্টাই"
        yield rf"^(\d{{1,2}})/(?= ?[{A}])", lambda m: f"{number(m[1])}."
        yield (
            (
                r"(?P<number>(?<![\w.,-])\+\d{1,3}[ -]?(?:\d{4,5}[ -]?\d{5,6}|\d{3}[ -]\d{3}[ -]\d{4})(?!\d)"
                r"|(?<![\w.,+-])(?:0|91[ -])?(?:[6-9]\d{4}[ -]?\d{5}|[6-9]\d{3}[ -]\d{6}|[6-9]\d{2}[ -]\d{3}[ -]\d{4})"
                r"(?!\d|[.,]\d)|(?<![\w.,-])0\d{2,4}[ -]\d{6,8}(?!\d)|(?<![\w.,-])1800(?:[ -]?\d{3,4}){2}(?!\d)"
                rf"|(?<![\w.,-])\d{{4}}[ -]\d{{4}}[ -]\d{{4}}(?![ -]?\d)){ENDING}"
            ),
            phone,
        )
        yield (
            rf"{START}(?!(?:(?:19|20)\d\d|108)(?!\d))(?P<number>\d{{3,4}}){NO_CODE_AFTER}{ENDING}(?![{A}])",
            digits_after(PHONE_BEFORE),
        )
        yield rf"{START}(?!108(?!\d))\d{{3,4}}(?={CALLED_AFTER})", lambda m: spell(m[0])
        yield r"(?<![\w*#])\*(\d[\d*]*)#", lambda m: f"ষ্টাৰ {self._dialled(m[1])} হেছ"
        yield rf"{START}(?P<number>\d{{4,}}(?:[ -]\d{{3,}})*){NO_CODE_AFTER}{ENDING}", digits_after(CODE_BEFORE)
        yield rf"(?<![\w.,-])(?P<number>\d{{3}} ?\d{{3}}){NO_CODE_AFTER}{ENDING}", digits_after(CODE_BEFORE)
        # Accounts, tickets and the like. An amount of that size has commas.
        yield rf"{START}(?P<number>\d{{9,}}){NO_CODE_AFTER}{ENDING}", lambda m: spell(m["number"]) + ending(m)
        # The post codes of Assam: "গুৱাহাটী-৭৮১০০১".
        yield rf"(?<=[{A}A-Za-z][-–])78\d ?\d{{3}}{NO_CODE_AFTER}", lambda m: spell(m[0])
        yield rf"(?<=[{A}A-Za-z] )78\d ?\d{{3}}(?=[।,.;)\n]|$)(?![.,]\d)", lambda m: spell(m[0])
        yield (
            rf"(?<![{W}])(?:{LETTER}[ -]?){{2}}[ -]?\d\d[ -]?(?:{LETTER}[ -]?){{1,3}}[ -]?\d{{1,4}}(?!\d)",
            lambda m: re.sub(r" ?(\d+) ?", lambda d: f" {spell(d[1])} ", m[0].replace("-", " ")).strip(),
        )
        yield (
            (
                rf"{START}(?P<day>\d{{1,2}}) ?(?P<sign>[/.|-]) ?(?P<month>\d{{1,2}}) ?(?P=sign) ?"
                r"(?P<year>\d{4}|\d{2})"
                rf"(?!\d|[/.-]\d){ENDING}"
            ),
            date,
        )
        yield r"(?<![\w/.-])(?P<year>(?:19|20)\d\d)-(?P<month>\d\d)-(?P<day>\d\d)(?![\w-])", date
        yield (
            rf"{FREE}(?P<day>\d{{1,2}})(?:st|nd|rd|th)?[ -]?{MONTH_ENGLISH}(?:[ ,-]+{full_year})?{ENDING}",
            english_date,
        )
        yield (
            rf"(?<![A-Za-z]){MONTH_ENGLISH} (?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,? {full_year})?{ENDING}",
            english_date,
        )
        yield (
            rf"(?<=[{A}'’])(?P<gap>,? ?)(?P<n>1[1-9]\d\d)(?!\d|,\d)(?! ?(?:টকা|জন)){ENDING}",
            lambda m: f"{m['gap']}{year(int(m['n']))}{ending(m)}" if re.search(f"{MONTH}$", before(m)) else None,
        )
        yield rf"{START}(?P<day>\d{{1,2}})[/.-](?P<month>\d{{1,2}})(?!\d|[/.,-]\d){ENDING}", short_date
        yield rf"{START}(?P<a>\d{{1,2}}){DASH}(?P<b>\d{{1,2}}) ?(?P<month>{MONTH})(?![{A}'’])", days
        yield (
            rf"{START}(?P<a>(?:1[1-9]|20)\d\d){DASH}(?P<b>(?:1[1-9]|20)\d\d|\d\d)(?!\d|[.,/-]\d){ENDING}",
            years,
        )
        to = rf"(?:{DASH}{either(CURRENCIES)}? ?(?P<to>{NUM}))?"
        yield (
            (
                rf"(?<![A-Za-z{A}]){CURRENCY} ?(?P<n>{NUM}){to}{MORE}"
                rf"(?:/[-–=]|/(?![{W} ]))?(?: ?(?:টকা|only))?{ENDING}{EACH}"
            ),
            money,
        )
        yield (
            rf"{START}(?P<n>{NUM}){MORE} ?(?:/[-–=]+|(?:Rs|rs|RS|INR|₹|টঃ)(?![A-Za-z])\.?)(?: ?টকা)?{ENDING}{EACH}",
            rupees,
        )
        yield rf"{START}(?P<n>{NUM}){MORE} ?(?P<currency>\$|€|£|USD){ENDING}{EACH}", money
        yield rf"{START}(?P<n>\d[\d,]*\.\d\d) ?টকা{ENDING}", paise
        yield rf"{START}(?P<n>{NUM}){MORE} ?টকা(?= ?/){EACH}", rupees

    def _times(self) -> Iterable[tuple[str, Callable[[re.Match[str]], Said]]]:
        """Times and the signs between numbers."""
        yield (
            (
                rf"(?<!\S)(?P<book>{BOOKS}) (?P<chapter>\d{{1,3}}) ?[:.ঃ] ?(?P<verse>\d{{1,3}})"
                rf"(?:{DASH}(?P<last>\d{{1,3}}))?"
                r"(?![\d:])"
            ),
            lambda m: f"{m['book']} {verse(m)}",
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:])",
            lambda m: f"{number(str(int(m[1])))} ঘণ্টা {words(int(m[2]))} মিনিট {words(int(m[3]))} ছেকেণ্ড",
        )
        yield (
            rf"{START}(?P<hour>\d{{1,2}})(?P<sign>[:.ঃ-])(?P<minute>[0-5]\d) ?মিনিট(?={CASE}?(?![{A}]))",
            lambda m: (
                f"{number(m['hour'])} বাজি {words(int(m['minute']))} মিনিট"
                if m["sign"] in ":ঃ"
                or PART_OF_DAY_BEFORE.search(before(m))
                or (m["sign"] == "-" and int(m["hour"]) <= 12 < int(m["minute"]) and int(m["minute"]) % 5)
                else None
            ),
        )
        yield rf"{START}(?P<a>\d{{1,3}}) ?: ?(?P<b>\d{{1,3}})(?= ?অনুপাত)", lambda m: f"{number(m['a'])}-{number(m['b'])}"
        # "২-৩০ বজাত" is half past two, "১১-১২ বজাত" is a guess.
        yield (
            rf"{START}(?P<hour>\d{{1,2}})-(?P<minute>15|[2-5][05]){HOUR}{ENDING}",
            lambda m: clock(int(m["hour"]), int(m["minute"]), *noun_and_end(m)) if m["noun"] else None,
        )
        yield (
            (
                rf"{START}(?P<h1>\d{{1,2}})(?:[:.](?P<m1>\d\d))?(?: ?(?P<p1>{HALF_DAY}))?{DASH}"
                rf"(?P<h2>\d{{1,2}})(?:[:.](?P<m2>\d\d))?(?![\d:])(?: ?(?P<p2>{HALF_DAY}))?{HOUR}{ENDING}"
            ),
            times,
        )
        yield (
            (
                rf"{START}(?P<hour>\d{{1,2}})(?:(?P<sign>[:.ঃ])(?P<minute>\d\d)(?![\d:]|\.\d))?"
                rf"(?: ?(?P<half>{HALF_DAY}))?"
                rf"{HOUR}{ENDING}"
            ),
            time,
        )
        # How many pills in the morning, at noon and at night: "১+০+১".
        yield (
            rf"{START}([0-2])([+-])([0-2])\2([0-2])(?![\d+=/-]|[.,]\d| ?[=+])",
            lambda m: spell(m[0]),
        )
        yield rf"(?<=[{A}\d%] )\+(?= [₹\d])", lambda _m: "যোগ"
        yield (
            rf"{START}{NUM}(?: ?[+×x*÷−–/-] ?{NUM})+ ?= ?{NUM}|{START}{NUM}(?: ?[+÷] ?{NUM})+(?!\d)",
            lambda m: " ".join(SIGNS.get(sign) or number(sign) for sign in re.findall(rf"{NUM}|[^\d\s]", m[0])),
        )
        yield (
            (
                rf"{START}(?P<n>\d{{1,3}}) ?[°º] ?(?P<minutes>\d{{1,2}}) ?['’′]"
                r"(?: ?(?P<seconds>\d{1,2}(?:\.\d+)?) ?[\"”″])?"
            ),
            angle,
        )
        yield (
            rf"{START}{NUM}['’′](?: ?[xX×*] ?{NUM}['’′])+",
            lambda m: " বাই ".join(f"{number(side)} ফুট" for side in re.findall(NUM, m[0])),
        )
        # A quote after a number mostly closes one: "‘মিছন ২০’".
        yield (
            (
                rf"{FREE}(?P<feet>\d{{1,3}}) ?(?:['’′] ?(?P<inches>\d{{1,2}}(?:\.\d)?) ?(?:[\"”″]|'')"
                r"|′|['’](?= ?(?:ওখ|দীঘল|বহল)))"
                rf"(?![{W}])"
            ),
            feet,
        )
        yield rf"{FREE}(?P<feet>[3-7])['’](?P<inches>\d|1[01])(?![\d{A}'’])", feet
        yield (
            rf"{FREE}(\d{{1,3}})['’](\d\d)(?= ?(?:শতাংশ|%))",
            lambda m: f"{number(m[1])} দশমিক {spell(m[2])}",
        )
        yield (
            rf"{START}{NUM}(?: ?[xX×*] ?{NUM})+(?!\d)",
            lambda m: " বাই ".join(number(side) for side in re.findall(NUM, m[0])),
        )
        yield rf"(?<=[{A}]) [xX×] (?=\d)", lambda _m: " বাই "
        yield rf"{START}(?P<n>\d{{1,3}})?(?P<part>[½¼¾])", fraction
        yield rf"{START}(?P<n>\d{{1,2}}) (?P<part>1/2|1/4|3/4)(?![\d/])", fraction
        yield rf"{START}(?P<a>\d{{1,2}})(?:{DASH}|:)(?P<b>\d{{1,2}})(?![\d%]|[.,:/-]\d){ENDING}", score
        yield rf"{START}(?P<a>\d+(?:\.\d+)?) ?/ ?(?P<b>\d+)(?![\d/]|\.\d){ENDING}", slash
        yield rf"{START}\d+(?:\.\d+){{2,}}(?!\d)", lambda m: " দশমিক ".join(number(n) for n in m[0].split("."))

    def _counts(self) -> Iterable[tuple[str, Callable[[re.Match[str]], Said]]]:
        """Names with numbers, ordinals, ranges, units, counts and short forms."""
        yield (
            rf"(?<![A-Za-z\d.])(?P<n>[2-6]) ?-?(?P<letter>[GD]|জি)(?![{W}]){ENDING}",
            lambda m: f"{ENGLISH[int(m['n'])]} {'ডি' if m['letter'] == 'D' else 'জি'}{ending(m)}",
        )
        # Channels have English names: "News18", "Prime24".
        yield (
            (
                r"(?:(?<=[Nn]ews)|(?<=NEWS)|(?<=[Nn]ews )|(?<=নিউজ)|(?<=নিউজ )|(?<=[a-z]{3}))"
                r"(?:18|24)(?!\d|[.,/:]\d| ?[%A-Za-z])"
            ),
            lambda m: "এইটিন" if m[0] == "18" else "টুৱেণ্টি ফ'ৰ",
        )
        yield r"(?<![A-Za-z\d])A4(?![A-Za-z\d])", lambda _m: "A ফ'ৰ"
        yield (
            rf"(?<![{W}])(?P<letter>T|টি|জি|G)[ -]?20(?!\d){ENDING}",
            lambda m: f"{'টি' if m[1] in {'T', 'টি'} else 'জি'} টুৱেণ্টি{ending(m)}",
        )
        yield (
            (
                r"(?<![A-Za-z\d-])[A-Z]{2}[ -]?\d\d[ -]?[A-Z]{1,3}[ -]?\d{1,4}(?![A-Za-z\d])"
                r"|(?<![A-Za-z\d/-])[A-Za-z\d]+(?:-[A-Za-z\d]+)*(?![A-Za-z\d])"
            ),
            code,
        )
        yield (
            rf"{FREE}(?P<n>[1-4])(?:লা|ৰা|ঠা)(?![{A}])",
            lambda m: ["পহিলা", "দোচৰা", "তেচৰা", "চৌঠা"][int(m["n"]) - 1],
        )
        yield (
            rf"{FREE}(?P<n>19|2\d|3[01])[ -]?শে(?![{A}])",
            lambda m: f"{NUMBERS[int(m['n'])].removesuffix('শ')}শে",
        )
        yield (
            (
                rf"{FREE}(?P<n>\d{{1,4}})(?:[ -]?(?P<sign>তম|ৰ্থ|র্থ|ষ্ঠ)|-?(?P<glued>ম|য়|শ))"
                rf"(?=(?:{COUNTER}|{CASE})?(?![{A}]))"
            ),
            ordinal,
        )
        yield rf"{FREE}(?P<n>\d{{1,3}})(?P<sign>st|nd|rd|th)(?![A-Za-z])", ordinal
        yield rf"{FREE}(?P<n>\d{{1,2}}) ?-?শ্ৰেণী", grade
        yield (
            r"(?<![A-Za-z])(?P<roman>[IVX]+)(?= ?(?:শ্ৰেণী|শতিকা|অধ্যায়|খণ্ড))",
            lambda m: ORDINALS[from_roman(m[1])] if from_roman(m[1]) < len(ORDINALS) else None,
        )
        yield (
            (
                r"(?P<word>(?i:class|chapter|part|শ্ৰেণী|অধ্যায়|খণ্ড|ভাগ|ক্লাছ|পৰ্ব"
                r"|war|ফেজ|phase|type|টাইপ|এলিজাবেথ|ৰাজ|চাৰ্লছ|হেনৰী) )"
                rf"(?P<roman>[IVX]+)(?![A-Za-z]){ENDING}"
            ),
            lambda m: f"{m['word']}{words(from_roman(m['roman']))}{ending(m)}",
        )
        big = either(name for name in BIG if name != "শ")
        yield (
            (
                rf"{START}(?P<a>{NUM})(?: ?{UNIT})?{DASH}(?P<b>{NUM})(?!\d|[/:-]\d)"
                rf"(?: ?(?P<big>{big})(?![A-Za-z])| ?(?P<unit>{UNIT})| ?(?P<counter>{COUNTER})(?![{A}]))?{ENDING}{EACH}"
            ),
            span,
        )
        yield rf"{START}(?P<n>{NUM})(?= ?/ ?[A-Za-z{A}]){EACH}(?<![\d ])", lambda m: number(m["n"]) + after(m)
        yield rf"{MINUS}{FREE}(?P<n>{NUM}){MORE} ?(?P<unit>{UNIT}){ENDING}{EACH}", measure
        yield (
            rf"{MINUS}{FREE}(?P<n>{NUM}) ?(?P<big>{either(BIG)})(?![A-Za-z]){ENDING}",
            lambda m: f"{signed(m)}{scaled(number(m['n']), m)}{ending(m)}",
        )
        yield rf"(?<![{A}])(?P<word>[{A}]{{3,}}) ?²", lambda m: f"{m['word']} {m['word']}"
        yield (
            rf"{MINUS}(?P<n>{NUM})(?:[ -]?(?P<counter>{COUNTER})(?![{A}'’])| ?(?P<span>{SPAN})(?![{A}])|{ENDING})",
            count,
        )
        yield rf"(?<![{W}.])Dr\.(?= ?[{A}])", lambda _m: "ডক্টৰ"
        yield r"(?<![A-Za-z])N[oO]\.(?= ?\d)", lambda _m: "নম্বৰ"
        yield (
            rf"(?<![{W}.])(?P<short>{either(SHORTS)}){ENDING}(?![A-Za-z])",
            lambda m: (
                None
                if m["short"] == "মিঃ" and re.search(r"\d ?$", before(m))
                else look_up(SHORTS, m["short"]) + ending(m)
            ),
        )
        # Letters with marks between them, as in the names of schools and degrees.
        yield (
            rf"(?<![{W}.])(?:{LETTER}[.:ঃ] ?){{1,5}}{LETTER}[.:ঃ](?![{W}])",
            lambda m: " ".join(re.findall(f"[{A}'’]+?(?=[.:ঃ])", m[0])),
        )
        # "COVID-19" and "NH-37": the hyphen is no minus.
        yield rf"(?<=[A-Za-z{A}])[-–](?=\d)", lambda _m: " "
        yield r"(?<!\S)#(?=\d)", lambda _m: "নম্বৰ "
        yield rf"(?<=[{W}%])\+(?![\w+])", lambda _m: " প্লাছ"

    def lens(self, m: re.Match[str]) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(ahead(m.string, m.start())):
            return None
        return ("প্লাছ " if "+" in (m[1], m[4]) else "মাইনাছ ") + number(m[2] or m[3])
