"""Welsh: counts in tens, hours, dates and ages in the old way, and a first sound that goes with the word before."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY = ({key: said.split("|") for key, said in DATA[kind].items()} for kind in ("units", "money"))
PER, BIG, MONTHS, DAYS, WORDS, ENGLISH = (DATA[k] for k in ("per", "big", "months", "days", "words", "english"))
BEFORE_NUMBER, STOP, ENGLISH_WORDS = DATA["before_number"], set(DATA["stop"]), set(ENGLISH["words"])

ONES = ["sero", "un", "dau", "tri", "pedwar", "pump", "chwech", "saith", "wyth", "naw"]
FEMININE_ONES = {2: "dwy", 3: "tair", 4: "pedair"}
CLOSE_ONES = {5: "pum", 6: "chwe"}
TENS = ["", "deg", *(f"{ten} deg" for ten in ["dau", "tri", "pedwar", "pum", "chwe", "saith", "wyth", "naw"])]
TENS[2] = "dau ddeg"
HUNDREDS = [
    "",
    "cant",
    "dau gant",
    "tri chant",
    "pedwar cant",
    "pum cant",
    "chwe chant",
    "saith cant",
    "wyth cant",
    "naw cant",
]
NTH = ["cyntaf", "ail", "trydydd", "pedwerydd", "pumed", "chweched", "seithfed", "wythfed", "nawfed", "degfed"]
NTH_WHOLE = {12: "deuddegfed", 15: "pymthegfed", 18: "deunawfed", 20: "ugeinfed", 40: "deugeinfed", 50: "hanner canfed"}
NTH_WHOLE |= {60: "trigeinfed", 70: "saith degfed", 80: "wyth degfed", 90: "naw degfed", 100: "canfed", 1000: "milfed"}
DECADES = {1: "degau", 2: "dauddegau", 3: "tridegau", 4: "pedwardegau", 5: "pumdegau"}
DECADES |= {6: "chwedegau", 7: "saithdegau", 8: "wythdegau", 9: "nawdegau"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SIGNS = {
    "+": "plws",
    "=": "yn hafal i",
    "≈": "tua",
    ">": "mwy na",
    "<": "llai na",
    "÷": "wedi'i rannu â",
    "/": "wedi'i rannu â",
}
SIGNS |= dict.fromkeys("-−–", "minws") | dict.fromkeys("xX×*·", "wedi'i luosi â")
ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
# The nouns of time and money that keep the old short numbers: "ugain munud", "deunaw punt".
OLD = {12: "deuddeg", 15: "pymtheg", 18: "deunaw", 20: "ugain"}

SOFT = [("ll", "l"), ("rh", "r"), ("ch", "ch"), ("ph", "ph"), ("th", "th"), ("dd", "dd"), ("p", "b"), ("t", "d")]
SOFT += [("c", "g"), ("b", "f"), ("d", "dd"), ("g", ""), ("m", "f")]
ASPIRATE = [("ch", "ch"), ("ph", "ph"), ("th", "th"), ("p", "ph"), ("t", "th"), ("c", "ch")]
NASAL = [("ch", "ch"), ("ph", "ph"), ("th", "th"), ("dd", "dd"), ("p", "mh"), ("t", "nh"), ("c", "ngh"), ("b", "m")]
NASAL += [("d", "n"), ("g", "ng")]


def changed(word: str, sounds: list[tuple[str, str]]) -> str:
    """A word with another first sound, and with its capital."""
    low = word.lower()
    for old, new in sounds:
        if low.startswith(old):
            said = new + word[len(old) :]
            return said[:1].upper() + said[1:] if word[0].isupper() else said
    return word


def soft(word: str) -> str:
    return changed(word, SOFT)


def aspirate(word: str) -> str:
    return changed(word, ASPIRATE)


def every_form(words: Iterable[str]) -> dict[str, str]:
    """Each word by all the forms its first sound can take."""
    return {form: w for w in words for form in (aspirate(w), changed(w, NASAL), soft(w), w)}


FEMININE = set(every_form(DATA["feminine"]))
NOUNS = FEMININE | set(every_form(DATA["masculine"]))
WELSH_NOUNS = NOUNS - ENGLISH_WORDS
FITTED = every_form(DATA["fitted"])
MONTH_FORMS = {form: MONTHS.index(month) + 1 for form, month in every_form(MONTHS).items()}
MONTH_FORMS |= {month.upper(): n for n, month in enumerate(MONTHS, 1)} | DATA["short_months"]
MONTH_FORMS |= {f"{month}.": n for month, n in DATA["short_months"].items()}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(words: Iterable[str], rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(words)}){rest}")


# A number: "1,200,000", "1 200 000", "12", "7.5", and "3,9" of a foreign keyboard.
N = (
    r"(?:\d{1,3}, 000(?![\d,])|[1-9]\d{0,2}(?:(?:,\d{3}){1,6}(?!\d)(?:\.\d+)?|(?: \d{3}){1,6}(?!\d| \d|\.\d))"
    r"|\d+(?:\.\d+|,\d\d?(?!\d))?)"
)
START, END = r"(?<![\w/-])(?<!\d[.,:])", r"(?![^\W_]|[.,:/-]\d)"
LOWER = "[a-zâêîôûŵŷïöëáéíóú]"
DASH = r"\s?[-–—−]\s?"
SUFFIX = r"(?:af|il|ail|ydd|edd|fed|ed|eg|ain)(?!\w)"
SIGN = f"(?:{longest_first(MONEY)})"
BIGS = f"(?:{longest_first(BIG)})" + r"(?![^\W_])"
PER_NAME = f"(?:{longest_first(PER)})" + r"(?!\w)"
UNIT = f"(?:{longest_first(UNITS)})" + rf"(?:(?<=[%°º˚‰.])|(?![^\W_]|[²³'’]|\.\w|/(?!{PER_NAME})\w|-{LOWER}))"
PERS = rf"(?:\s?/\s?({PER_NAME}|{LOWER}{{4,}}))?"
MONTH = f"(?:{longest_first(MONTH_FORMS)})" + r"(?!\w|['’])"
FULL_MONTH = (
    f"(?:{longest_first(m for m in MONTH_FORMS if m not in DATA['short_months'] and m[-1] != '.')})" + r"(?!\w)"
)
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
# "4 am £5" is "4 for £5", and only an end, a dash or a day after it make it the morning.
HALF = r"(?:(?! am (?!tan |ar |yn |dd?ydd |nos |[-–]|a \d[\d:.]* ?[ap]\.?m))"
HALF += r"\s?([AaPp])\.?\s?[Mm]\b|\s?[Yy]\.?([BbHhPp])\b)"
HALF += r"(?:\.(?!\s+[A-ZŴŶ]|\s*$))?"
CLOCK = rf"([01]?\d|2[0-4])(?:[:.]([0-5]\d))?(?:{HALF})?"
ROMAN = r"(?=[IVXLC])((?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))"

GOVERNOR = re.compile(r"(?:(?<![\w'’-])([^\W\d_]+)|(['’][^\W\d_]+)) $")
SOFTENS = {"am", "ar", "at", "dan", "tan", "dros", "drwy", "trwy", "heb", "hyd", "i", "o", "gan", "wrth", "neu"}
SOFTENS |= {"rhyw", "ryw", "unrhyw", "dyma", "dyna", "'n", "yn"}
ASPIRATES = {"a", "â", "gyda", "tua", "na", "tra"}
# What somebody did comes with its object: "prynais dri llyfr", but not "mae'r llais 3".
OBJECT = re.compile(
    r"(?i)(?<!\w)(?!(?:l?lais|dd?yfais|[cg]ais|[mf]antais|ymgais|d?trais|drais|malais|[cg]lais|[pb]ais) )"
    # "cymerwch ddwy dabled", but not "heddwch 2" and "tecstiwch 2".
    r"(?!\w*(?:ddwch|stwch|yllwch|cnwch|[td]egwch|(?<!gw)elwch|ffoniwch|[td]ecstiwch|deialwch|galwch) )"
    r"(?:[^\W\d_]{3,}wch|[^\W\d_]{2,}ais|enillodd|sgoriodd|prynodd|gwariodd|treuliodd)(?: i)? $"
)
VOWEL = re.compile(r"(?i)[aeiouwyâêîôûŵŷ]")
ARTICLE = r"(?:(?<![\w'’])([Yy]r?) |(?<=[^\W\d_])(['’]r) )?"
LABEL = after_word(DATA["label"], r"\.? $")
PHONE = after_word(DATA["phone_near"], r"(?!\w)[^\n]{0,30}$")
CODE = after_word(DATA["code_near"], r"(?!\w)(?:[^\w\n]|\s(?:yw|ydy|rhif|yn)\b){0,5}$")
# "Rhif y clo yw 2580": a secret number is said digit by digit.
SECRET = re.compile(
    r"(?i)(?<!\w)(?:[cg]lo|[cg]od|[cg]ôd|pin|larwm|gi[aâ]t|wi-?fi|cyfrinair|testun|[td]ecstio|[td]ecstiwch|ffoniwch|deialwch)(?!\w)"
    r"(?:[^.!?\n\d]{0,40} (?:yw|ydy|ydi|i|at)|:)? $"
    r"|(?<!\w)[td]ecsti\w*[^.!?\n]{0,40} (?:i|at) $"
)
# Welsh little words right beside a number, whatever else the line has.
BESIDE = re.compile(
    r"(?<!\w)(?:i|o|yn|ym|ar|tua|gyda|dros|erbyn|ers|tan|hyd|rhwng|dan|neu|" + MONTH + r"(?: \d\d?)?) $"
)
AFTER = re.compile(r" (?:i|o|yn|ym|ar|y|yr|ac|neu|mewn|gyda|" + MONTH + r")(?!\w)")
BORN = re.compile(r"(?:[(;,]|\s[-–—])\s?$")
CALLED = re.compile(
    r"(?i)(?:ffoni\w*|ffôn\w*|galw\w*|alw\w*|deial\w*|rhif\w*|brys|heddlu|ll?inell)[^!?\n\d]{0,25}"
    r"(?:\d{3}[^.!?\n\d]{0,20} neu )?$"
)
BY_CLOCK = re.compile(
    r"(?i)(?<!\w)(?:am|tan|dan|erbyn|o|i|rhwng|tua|wedi|cyn|ar ôl|amser|agor|gychwyn|dechrau|ddechrau|hyd|bore|nos"
    r"|prynhawn|cloc yn|ers|oddeutu|at|cychwyn|cyfarfod|gyfer|[cg]?yrraedd|cyrraedd|g?adael|(?:am|tua) \d\d? neu"
    r"|(?:dydd|nos|bore|prynhawn|pnawn) (?:llun|mawrth|mercher|iau|gwener|sadwrn|sul))[ :,(]{1,2}$"
)
HOURS = re.compile(rf"(?i)(?<!\w)(?:{longest_first(DAYS)}|cinio|agor|oriau|amser|te|brecwast)[ :,]{{1,2}}$")
SCREENS = r"(?:teledu|deledu|sgrin|sgrîn|laptop|gliniadur|monitor|pizza|beic)"
SCREEN = re.compile(rf"(?i)(?<!\w){SCREENS}(?: \w+)? ?$")
SCREEN_AFTER = re.compile(rf"(?i) {SCREENS}(?!\w)")
RACE = re.compile(r"(?i)(?<!\w)(?:amser o|record\w*|ras|marathon|mewn|cofnod\w*)(?!\w)[^.!?\n\d]{0,20}$")
VERSE = re.compile(rf"(?<!\w)(?:{longest_first(DATA['bible'])})\.? $")
SECTION = re.compile(
    r"(?i)(?<!\w)(?:paragraff|baragraff|mharagraff|adran|pennod|fersiwn|version|v|tabl|ffigur"
    r"|cymal|android|ios|windows|pwynt) ?$"
)
DATED = re.compile(
    r"(?i)(?:(?<!\w)(?:ar|dyddiad\w*|erbyn|dydd \w+|nos \w+|ddydd \w+|cyhoeddwyd|tan|ers|cau|date))[ :,(]*$"
)
SCALE = re.compile(r"(?i)(?:cymhareb\w*|gymhareb\w*|(?<!\w)(?:g|ng)?raddfa)[^.!?\n]{0,20}$")
# "Cod y blwch allweddi 3906".
DOOR = re.compile(r"(?i)(?<!\w)cod (?:y|yr|i|i'r|ar|ar y) [a-zâêîôûŵŷ' ]{2,25}(?: yw| ydy|:)? ?$")
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
SIDE = {"L": "hyd", "W": "lled", "H": "uchder", "D": "dyfnder", "B": "lled"}
ENGLISH_SHORT = {name: at for at, month in enumerate(DATA["english"]["months"], 1) for name in (month[:3], month)}
ENGLISH_SHORT["Sept"] = 9
RATIO = re.compile(r"(?i)(?:cymhareb\w*|gymhareb\w*|graddfa|fformat\w*|sgrin\w*|fideo\w*|yn )[^.!?\n]{0,20}$")
SCORE = re.compile(
    r"(?i)(?:sgôr\w*|sgor\w*|enill\w*|ennill\w*|coll\w*|goll\w*|curo|curodd|guro|gêm|gem|cyfartal|gyfartal|fuddugol\w*|trechu|threchu|trechodd)(?!\w)[^.!?\n]{0,50}$"
)
PART_OF_DAY = re.compile(
    r"(?i),? ?\(?(?:(?:yn )?y (?:bore|prynhawn|pnawn|nos)|yr hwyr|p[ry]*nhawn|heno|bore|nos)(?!\w)"
)
DAY_BEFORE = re.compile(r"(?i)(?<!\w)(?:nos|noson|prynhawn|pnawn|bore|heno|hwyr)(?!\w)[^.!?\n]{0,40}$")
# Nothing to count follows here, so the number keeps its long form.
NOUN = re.compile(r"[ -](o(?:['’][^\W\d_]+)? )?((?:prif|brif|phrif|hen|gwahanol|wahanol|gwir|cyn) )?([^\W\d_]+)")
AGO = re.compile(
    r"(?i) (?:mlynedd|blynedd|flynedd|awr|munud|funud|wythnos|mis|fis|d?diwrnod|niwrnod)(?: a hanner)? yn (?:ôl|ol)\b"
)
AGED = r"(?: (?:[mbf]lwydd )?oed(?!\w)| (?:[mbf]lwydd)(?!\w)|-?oed(?!\w))"
SITES = r"(?:cymru|wales|uk|com|org|net|eu|info|gov|pdf|docx?|xlsx?|jpg|png|exe|mp[34]|zip|html?|php)"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def from_roman(digits: str) -> int:
    values = [ROMAN_VALUES[digit] for digit in digits]
    return sum(-v if v < max(values[at:]) else v for at, v in enumerate(values))


def with_and(said: str) -> str:
    """The words with "a" or "ac" ahead."""
    return f"ac {said}" if VOWEL.match(said) else f"a {aspirate(said)}"


def with_the(said: str) -> str:
    return f"yr {said}" if VOWEL.match(said) else f"y {said}"


def small(number: int, *, fem: bool = False, close: bool = False) -> str:
    if number < 10:
        return (fem and FEMININE_ONES.get(number)) or (close and CLOSE_ONES.get(number)) or ONES[number]
    tens, ones = divmod(number, 10)
    if not ones:
        return TENS[tens]
    return f"{'un deg' if tens == 1 else TENS[tens]} {small(ones, fem=fem, close=close)}"


def count(number: int, *, fem: bool = False, close: bool = False) -> str:
    """A number in tens. `close` is the form right ahead of its noun: "pum", "chwe", "can"."""
    if number < 100:
        return small(number, fem=fem, close=close)
    if number < 1000:
        said, rest = HUNDREDS[number // 100], number % 100
        if not rest:
            return said[:-1] if close else said
        tail = small(rest, fem=fem, close=close)
        return f"{said} {with_and(tail) if rest <= 10 else tail}"
    for size, name, is_fem in (
        (10**12, "triliwn", False),
        (10**9, "biliwn", False),
        (10**6, "miliwn", True),
        (1000, "mil", True),
    ):
        if number >= size:
            many, rest = divmod(number, size)
            said = big(count(many, fem=is_fem, close=True), many, name) if many > 1 else name
            break
    if not rest:
        return said
    tail = "ugain" if rest == 20 else count(rest, fem=fem, close=close)
    return f"{said} {with_and(tail) if rest <= 10 or rest in {20, 100} else tail}"


def big(said: str, many: int, name: str) -> str:
    """A number with "mil" or "miliwn": "dwy fil", "tair mil"."""
    return f"{said} {soft(name) if many % 10 in {1, 2} and name[0] == 'm' else name}"


def old(number: int, *, fem: bool = False) -> str:
    """A number up to 31 in the old way: "tri ar ddeg", "pump ar hugain". From 32 on people count in tens."""
    if number in OLD:
        return OLD[number]
    if number <= 10 or number > 31:
        return count(number, fem=fem)
    if number > 20:
        return f"{old(number - 20, fem=fem)} ar hugain"
    return f"{small(number - 15, fem=fem)} ar bymtheg" if number > 15 else f"{small(number - 10, fem=fem)} ar ddeg"


def aged(number: int) -> str:
    """Years of age are feminine, and from 30 up they are counted in tens."""
    return (old if number < 30 else count)(number, fem=True)


def nth(number: int, *, fem: bool = False) -> str:
    if number in NTH_WHOLE:
        return NTH_WHOLE[number]
    if 1 <= number <= 10:
        return {3: "trydedd", 4: "pedwaredd"}.get(number, NTH[number - 1]) if fem else NTH[number - 1]
    if number in {11, 16, 21, 31}:
        return f"unfed {'ar ddeg ar hugain' if number == 31 else nth(number + 1).partition(' ')[2] or 'ar ddeg'}"
    if 10 < number <= 31:
        for base, tail in ((20, "ar hugain"), (15, "ar bymtheg"), (10, "ar ddeg")):
            if number > base:
                return f"{nth(number - base, fem=fem)} {tail}"
    size = 1000 if number > 1000 else 100 if number > 100 else 10
    many, rest = divmod(number, size)
    if not rest:
        ending = NTH_WHOLE[size]
        ending = soft(ending) if many % 10 == 2 else aspirate(ending) if many in {3, 6} else ending
        return f"{count(many, fem=size == 1000, close=True)} {ending}"
    if number > 100 and rest in {40, 50, 60}:
        return f"{count(number)}fed"
    return f"{count(number - rest)} {nth(rest, fem=fem)}"


def digits(text: str) -> str:
    return " ".join(ONES[int(sign)] for sign in text if sign.isdecimal())


def groups(text: str) -> str:
    """A telephone number or a code, digit by digit, with a pause where the writer has a gap."""
    parts = re.findall(r"\d+", text)
    if len(parts) == 1 and len(parts[0]) > 5:
        whole = parts[0]
        sizes = {7: (3, 4), 8: (4, 4), 11: (5, 3, 3)}.get(len(whole)) or (3,) * (len(whole) // 3 + 1)
        parts = [whole[sum(sizes[:n]) : sum(sizes[: n + 1])] for n in range(len(sizes))]
    return ", ".join(digits(part) for part in parts if part)


def value(written: str) -> tuple[int, str]:
    """The whole part and the decimals."""
    plain = re.sub(r",? (?=\d{3}(?!\d))|,(?=\d{3}(?!\d))", "", written).replace(",", ".")
    whole, _, rest = plain.partition(".")
    return int(whole), rest


def plain(written: str, *, fem: bool = False, close: bool = False) -> str:
    whole, rest = value(written)
    if rest:
        return f"{count(whole)} pwynt {digits(rest)}"
    return digits(written) if written[0] == "0" and len(written) > 1 else count(whole, fem=fem, close=close)


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def governed(ahead: str, said: str, *, year: bool = False) -> str:
    """The number with the first sound that the word before it asks for."""
    if not (found := GOVERNOR.search(ahead)):
        return said
    word = (found[1] or found[2]).lower().replace("’", "'")
    if word in {"yn", "ym"} and year:
        return changed(said, NASAL)
    if word in SOFTENS:
        return soft(said)
    if word in ASPIRATES:
        return aspirate(said)
    if word in {"y", "yr", "'r"} and re.match(r"d(?:au|wy)\b", said):
        return soft(said)
    if OBJECT.search(ahead):
        return soft(said)
    # "mae gan y côr ddau": what somebody has comes after them and is softened.
    if re.search(r"(?i)(?<!\w)(?:mae|oes|roedd|oedd|bydd) gan (?:(?:y|yr|ein|eu|ei|fy|bob) )?[^\W\d_]+ $", ahead):
        return soft(said)
    return said


def led(m: re.Match[str], said: str, *, year: bool = False) -> str:
    return governed(before(m), said, year=year)


def noun_after(text: str, *, sure: bool = False) -> tuple[bool, bool, str]:
    """Whether the noun after a number is feminine, whether it follows at once, and the noun."""
    if not (found := NOUN.match(text)):
        return False, False, ""
    word = found[3].lower()
    known = word in NOUNS
    if not known and re.search("(?:[^c]ol|us|aidd|adwy)$", word):
        return False, False, word
    if (word in STOP and not known) or (word == "mis" and re.match(rf"[^\W\d_]* {MONTH}", text[found.start(3) :])):
        return False, False, ""
    named = not found[3].islower() and found[3] != "Gwlad"
    close = not found[1] and (
        known or found[3] == "TGAU" or (not sure and found[3].islower() and word not in ENGLISH_WORDS)
    )
    return word in FEMININE and (not named or bool(found[1])), close and not (named and found[3].istitle()), word


def is_english(m: re.Match[str]) -> bool:
    if BESIDE.search(before(m)) or AFTER.match(after(m)) or noun_after(after(m), sure=True)[2] in WELSH_NOUNS:
        return False
    ahead = re.split(r"(?<!pprox)[.!?|]\s|, (?=eitem )|[\"“”„\n]", before(m))[-1]
    rest = re.split(r"[.!?|]\s|[\"“”„\n]", m.string[m.end() : m.end() + 80])[0]
    return has_english_words(ahead, rest)


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    # "I" is the English word, and "i" the Welsh one.
    text = re.sub(r"\bI\b", " ", f"{ahead} | {rest}")
    words = [word.lower() for word in re.findall(r"(?<![\w.@/'’-])[^\W\d_]+(?![\w@-]*[@.]\w)", text)]
    known = [word for word in words if word in ENGLISH_WORDS]
    own = sum(
        bool(re.search("[âêîôûŵŷ]", word))
        or word in {*"yoai", "yn", "yr", "ar", "ac", "mae", "gan", "ym", "am", "dydd", "wedi"}
        for word in words
    )
    own += 2 * any(word.capitalize() in MONTH_FORMS or word in {"dydd", "ddydd"} for word in words)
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
    whole, _, decimals = written.replace(",", "").replace(" ", "").partition(".")
    if (len(whole) > 6 and "," not in written and whole[-3:] != "000") or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    last = "hundred" if not tail else f"oh {english(tail)}" if tail < 10 else english(tail)
    return f"{english(int(year[:2]))} {last}"


def english_clock(hour: str, minutes: str | None) -> str:
    late = int(minutes or 0)
    return english(int(hour)) + (f" {'oh ' if late < 10 else ''}{english(late)}" if late else "")


def english_date(day: str, month: str, year: str | None) -> str | None:
    if not is_date(day):
        return None
    return f"{month} {english(int(day), nth=True)}" + (f", {english_year(year)}" if year else "")


def dated(day: str, month: int, *, fis: bool = False) -> str:
    name = MONTHS[month - 1]
    return f"{nth(int(day))} o {f'fis {name}' if fis else soft(name)}"


def with_prefix(prefix: str | None, said: str) -> str:
    """A day with its article, which grows together with "i", "o" and "a" before it."""
    if not prefix:
        return with_the(said)
    word = prefix.strip()
    if word.lower() in {"y", "yr"}:
        return ("Y" if word[0] == "Y" else "y") + with_the(said)[1:]
    if word in {"'r", "’r"}:
        return f"{word} {said}"
    return f" i'r {said}" if word in {"-", "–", "—", "−"} else f"{word}'r {said}"


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        for what, by in self._phones():
            yield what, lambda m, by=by: self._spelt(m, by(m))
        yield START + r"(\d{1,3})(?= ([A-Z][a-z]+ (?:of )?[A-Z][a-z]+))", self._english_title
        yield from self._english_dates()
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._dates()
        yield from self._times()
        yield from self._ages()
        yield from self._ordinals()
        yield from self._shares()
        yield from self._money()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "Bl. 5" ends no sentence. "a 8" is "ac wyth"."""
        out: list[Found] = []
        # So does "yn 1984": "ym mil naw cant".
        grown = {"yn": "ym", "Yn": "Ym", "a": "ac", "â": "ag", "y": "yr", "na": "nag", "gyda": "gydag"}
        for found in super().joined(text, places):
            place = found
            word = re.search(r"(?<![\w'’.])(a|â|y|na|gyda|[Yy]n) $", text[max(0, place.start - 6) : place.start])
            start = place.start - len(word[0]) if word else 0
            if (
                word
                and re.match(r"mil\b" if word[1] in {"yn", "Yn"} else r"(?:un|wyth)\b", place.said)
                and not LABEL.search(text[:start][-20:])
                and (not out or out[-1].end <= start)
            ):
                place = place._replace(start=start, said=f"{grown[word[1]]} {place.said}")
            if out and out[-1].end == place.start:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{SITES}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?![\w])(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        yield r"(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "Wilson, WY 83014" is in America.
        yield rf"(?<=, )({STATE}) (\d{{5}})(?![\w-]|[.,]\d)", lambda m: f"{m[1]} {digits(m[2])}"
        # "SKATM-2010-21-14".
        yield (
            r"(?<![\w.,/-])([A-Z]{2,})((?:-\d{1,4}){2,})(?![\w-]|[.,/]\d)",
            lambda m: f"{m[1]} {', '.join(plain(part) for part in m[2][1:].split('-'))}",
        )
        yield (
            r"(?<!\w)[LWHDB](?: ?[x×] ?[LWHDB]){1,2}(?!\w)",
            lambda m: " wrth ".join(
                soft(SIDE[side]) if at else SIDE[side] for at, side in enumerate(re.findall("[LWHDB]", m[0]))
            ),
        )
        yield r"</?[A-Za-z][^<>\n]{0,80}>|<3+(?!\d)|\[email[^\]\n]{0,20}\]", lambda m: m[0]
        # Old Welsh books have "6" for "w": "ar6ydoccaa".
        yield rf"(?<![^\W_]){LOWER}{{2,}}6(?!f?ed(?!\w)|{UNIT}){LOWER}\w*", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda m: led(m, "dau ddeg pedwar saith")
        yield r"(?<![\w/])[Aa]/[Nn]eu(?!\w)", lambda m: f"{m[0][0]} neu"
        yield r" & ", self._ampersand

    def _ampersand(self, m: re.Match[str]) -> str:
        first, second = re.search(r"([^\W_]*)\W*$", before(m))[1], re.match(r"\W*([^\W_]*)", after(m))[1]
        letters = len(first) == len(second) == 1
        names = first[:1].isupper() and second[:1].isupper() and has_english_words(first, second)
        if (
            letters
            or names
            or first in {"Marks", "Johnson", "Procter", "Barnes", "Simon", "Rock", "Drum"}
            or is_english(m)
        ):
            return " and "
        return " ac " if VOWEL.match(second) or second[:1] in {"1", "8"} else " a "

    def _phones(self) -> Iterable[Step]:
        yield r"(?<![\w*#])\*[\d*#]+#(?!\w)|(?<![\w*#.,])\*\d{3,5}(?![\w*#])", lambda m: self._dial(m[0])
        yield (
            rf"{START}(?:{longest_first(DATA['helplines'])}){END}(?! \d)",
            lambda m: (
                led(m, groups(m[0])) if CALLED.search(before(m)) and not re.match(rf" o |\s?{UNIT}", after(m)) else None
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?<!\d )\(?(?:\+|00(?=[1-9]))\s?(44|353|1|\d{2,3})\)?[ .-]?"
                r"((?:\(0\))?[ .-]?\d(?:[ .()/-]?\d){5,12})(?!\w)"
            ),
            lambda m: f"plws {digits(m[1])}, {groups(m[2].replace('(0)', ''))}",
        )
        yield (
            r"(?<![\w.,+-])(?<!\d/)\(?0[1-9]\d{1,4}\)?(?:[ .-]{0,3}\d){4,8}(?!\w|[.,-]\d)",
            lambda m: (
                groups(m[0]) if 9 <= len(re.sub(r"\D", "", m[0])) <= 11 and not re.search(r"\.\d\d?\.", m[0]) else None
            ),
        )
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                groups(m[0])
                if ((CODE.search(before(m)) and len(m[0]) > 2) or (PHONE.search(before(m)) and len(m[0]) > 5))
                and not noun_after(after(m), sure=True)[1]
                and not re.match(rf" ?(?:o |{UNIT}|{BIGS}|{MONTH})", after(m))
                else None
            ),
        )

        yield START + r"(?!(?:19|20)\d\d)\d{4}" + END, lambda m: groups(m[0]) if DOOR.search(before(m)) else None

    def _spelt(self, m: re.Match[str], said: Said) -> Said:
        """A telephone number of an English line in English digits."""
        if not isinstance(said, str) or not is_english(m):
            return said
        return re.sub(r"\w+", lambda word: ENGLISH["digits"].get(word[0], word[0]), said)

    def _dial(self, code: str) -> str:
        return " ".join({"*": "seren", "#": "hash"}.get(sign) or ONES[int(sign)] for sign in code)

    def _english(self) -> Iterable[Step]:
        amount = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
        yield START + r"(\d{1,4})(?:st|nd|rd|th)(?!\w)(?! (?:o )?" + MONTH + ")", lambda m: english(int(m[1]), nth=True)
        yield START + r"((?:1[5-9]|20)\d\d)" + END, lambda m: english_year(m[1])
        yield (
            START + r"(\d\d?)(?:[:.]([0-5]\d))? ?([AaPp])\.?[Mm](?!\w)",
            lambda m: f"{english_clock(m[1], m[2])} {m[3].upper()}M",
        )
        yield START + r"([01]?\d|2[0-3]):([0-5]\d)" + END, lambda m: english_clock(m[1], m[2])
        yield (
            (
                rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?{amount}"
                r"( ?(?:billion|million|bn|m|k)(?!\w))?(?!\w|[.,:/-]\d)"
            ),
            lambda m: (
                f"{english_number(m[2].split('.')[0])} {ENGLISH['money'][m[1]]} {english(int(m[2][-2:]))}"
                if re.search(r"\.(?:0[1-9]|[1-9]\d)$", m[2]) and not m[3]
                else f"{english_number(m[2])}{ENGLISH['short'].get(m[3], m[3] or '')} {ENGLISH['money'][m[1]]}"
            ),
        )
        yield START + r"(\d{1,2})p(?!\w)", lambda m: f"{english(int(m[1]))} pence"
        yield (
            START + r"((?:19|20)\d\d)\s?[-–/]\s?(\d\d(?:\d\d)?)" + END,
            lambda m: f"{english_year(m[1])} to {english_year(m[2]) if len(m[2]) == 4 else english(int(m[2]))}",
        )
        yield (
            (
                rf"{START}{amount}(\s?[-–]\s?| ?[xX×] ?){amount}"
                rf"(?:\s?({longest_first(ENGLISH['units'])}))?(?!\w|[/.,:-]\d)"
            ),
            lambda m: (
                f"{english_number(m[1])} {'by' if m[2].strip() in {*'xX×'} else 'to'} {english_number(m[3])}"
                + (f" {ENGLISH['units'][m[4]]}" if m[4] else "")
            ),
        )
        yield (
            rf"{START}{amount}(?:\s?({longest_first(ENGLISH['units'])})(?!\w))?(?!\w|[/.,:-]\d)",
            lambda m: english_number(m[1]) + (f" {ENGLISH['units'][m[2]]}" if m[2] else ""),
        )

    # Dates.

    def _english_title(self, m: re.Match[str]) -> Said:
        """A number that starts an English name in a Welsh sentence: "50 First Dates"."""
        words = [word.lower() for word in m[2].split()]
        known = all(word in ENGLISH_WORDS for word in words) and not {*words} <= {*ENGLISH["shared"]}
        return english(int(m[1])) if known else None

    def _english_dates(self) -> Iterable[Step]:
        names = f"({longest_first(ENGLISH['months'])})"
        yield (
            rf"(?<=[Tt]he )(\d\d?)(?:st|nd|rd|th)? (?:of )?{names}(?!\w)",
            lambda m: f"{english(int(m[1]), nth=True)} of {m[2]}" if is_date(m[1]) else None,
        )
        year = r"(?:,? ?(1[5-9]\d\d|20\d\d)(?!\d|[.,:]\d))?"
        yield rf"(?<!\w){names} (\d\d?)(?:st|nd|rd|th)?(?!\d){year}", lambda m: english_date(m[2], m[1], m[3])
        yield START + rf"(\d\d?)(?:st|nd|rd|th)? (?:of )?{names}(?!\w){year}", lambda m: english_date(m[1], m[2], m[3])
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['months'])}) ((?:1[5-9]|20)\d\d){END}",
            lambda m: f"{m[1]} {english_year(m[2])}",
        )
        # The date of an English page: "17 Jul 2018", "Jul 17, 2018".
        short = f"({longest_first(ENGLISH_SHORT.keys() - set(ENGLISH['months']))})"
        yield (
            START + rf"(\d\d?) {short}\.?,? ((?:19|20)\d\d)" + END,
            lambda m: self._short_date(m, m[1], m[2], m[3]),
        )
        yield (
            rf"(?<![\w-]){short}\.? (\d\d?), ((?:19|20)\d\d)" + END,
            lambda m: self._short_date(m, m[2], m[1], m[3]),
        )

    @staticmethod
    def _short_date(m: re.Match[str], day: str, name: str, year: str) -> Said:
        month = ENGLISH_SHORT[name]
        if is_english(m) or not is_date(day):
            return english_date(day, ENGLISH["months"][month - 1], year)
        return f"{with_the(dated(day, month))} {count(int(year))}"

    def _dates(self) -> Iterable[Step]:
        prefix = (
            r"(?:(?<![\w'’])([IiOoAaâ]|[Nn]eu|[Gg]yda|[Yy]r?) |"
            r"((?<=[^\W_])\s?[-–—−]\s?(?=\d\d?(?!\d))|(?<=[^\W\d_])['’]r )|(?<![\w/-])(?<!\d[.,:]))"
        )
        end = rf"(?:{SUFFIX}|st\b|nd\b|rd\b|th\b)?"
        # "13-16 Awst", "27 a 28 Awst".
        yield (
            rf"{prefix}(\d\d?){end}(?:{DASH}|( ac? | i | neu | tan |, ))(\d\d?){end} (?:o )?(fis |mis )?({MONTH})",
            self._two_days,
        )
        yield (
            START + rf"(\d\d?), (?=\d\d? (?:a|neu) \d\d? {MONTH})",
            lambda m: f"{with_the(nth(int(m[1])))}, " if is_date(m[1]) else None,
        )
        yield (
            START + r"(\d\d?)/(\d\d?)\s?[-–]\s?(\d\d?)/(\d\d?)" + END,
            lambda m: (
                f"{with_the(dated(m[1], int(m[2])))} {self._joint(m)}'r {dated(m[3], int(m[4]))}"
                if is_date(m[1], m[2]) and is_date(m[3], m[4]) and int(m[1]) > int(m[2])
                else None
            ),
        )
        yield rf"{prefix}(\d\d?){end}[ -]?(?:o )?(fis |mis )?({MONTH})", self._named_day
        # A date glued to the title before it: "y flwyddyn nesaf20 Meh 2014".
        yield (
            rf"(?<={LOWER}{{3}})(\d\d?) ({MONTH})(?=,? \d{{4}}(?!\d))",
            lambda m: f" {with_the(dated(m[1], MONTH_FORMS[m[2]]))}" if is_date(m[1]) else None,
        )
        yield (
            rf"(?<![\w-])({MONTH})-(\d\d?)-((?:19|20)\d\d)" + END,
            lambda m: (
                f"{MONTHS[MONTH_FORMS[m[1]] - 1]} {with_the(nth(int(m[2])))} {count(int(m[3]))}"
                if is_date(m[2])
                else None
            ),
        )
        yield (
            rf"(?<![\w-])({MONTH}), (\d\d?)(?=\s*(?:$|[;)\n]|\.(?!\d)|,? (?:19|20)\d\d(?!\d)))",
            self._month_first,
        )
        yield (
            rf"(?<![\w-])({FULL_MONTH}) (\d\d?){end}{DASH}(\d\d?){end}(?![\w%]|[:.,/-]\d)",
            lambda m: (
                f"{m[1]} {with_the(nth(int(m[2])))} i'r {nth(int(m[3]))}"
                if is_date(m[2]) and is_date(m[3]) and int(m[2]) < int(m[3])
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w-])({MONTH})(?: yr?)? (\d\d?){end}(?!\w|[:.,/]\d|%|{HALF}|\s?{UNIT}"
                rf"|[-–]\d|\s[-–]\s?\d(?!\d?(?:[:.][0-5]\d)?{HALF})| o(?!\w)| {MONTH})"
            ),
            self._month_first,
        )
        yield (
            rf"(?<=\d)\s?[-–—]\s?({FULL_MONTH})",
            lambda m: (
                f" i {soft(MONTHS[MONTH_FORMS[m[1]] - 1])}" if re.search(rf"{MONTH} \d{{4}}$", before(m)) else None
            ),
        )
        yield (
            (
                rf"(?<![\w-])((?i:d?dydd|nos) {DAY}),? (?:yr? )?(\d\d?){end}(?!\w|[:.,/-]\d|{HALF}|\s?{UNIT}"
                rf"| o(?!\w)| {FULL_MONTH})"
            ),
            lambda m: (
                f"{m[1]} {with_the(nth(int(m[2])))}"
                if is_date(m[2])
                and not noun_after(after(m), sure=True)[1]
                and not (", " in m[0] and noun_after(after(m))[1])
                else None
            ),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?=T\d|" + END + ")",
            lambda m: self._date(m, None, m[4], m[3], m[1]),
        )
        yield (
            prefix + r"(\d\d?)([/.-])(\d\d?)\4((?:1[5-9]|20)\d\d|\d\d)" + END,
            lambda m: (
                None if len(m[6]) == 2 and SECTION.search(before(m)) else self._date(m, m[1] or m[2], m[3], m[5], m[6])
            ),
        )
        yield (
            START + r"(\d\d?)([/.])(\d\d?)" + END,
            lambda m: (
                self._date(m, None, m[1], m[3], None)
                if (
                    DATED.search(before(m))
                    # No share or mark is written like "14/01" or "17/6".
                    or (m[2] == "/" and (m[3][0] == "0" or int(m[1]) > int(m[3])))
                )
                and (m[2] == "/" or (len(m[3]) == 2 and int(m[1]) > 23))
                and not re.match(r"\s?(?:%|[ap]\.?m(?! \d))", after(m))
                else None
            ),
        )
        yield START + r"((?:1[1-9]|20)\d\d)\s?[-–—/]\s?(\d\d(?:\d\d)?)(?![^\W_]|[.,:/-]\d)", self._years
        yield (
            START + r"(0?[1-9]|1[0-2])/(1[3-9]|2\d|3\d)" + END,
            lambda m: (
                f"{led(m, MONTHS[int(m[1]) - 1])} {count(2000 + int(m[2]))}"
                if m[1][0] == "0" or m[1] in {"11", "12"} or re.search(r"(?i)(?:MOT|tan|ers|i ben|hyd) $", before(m))
                else None
            ),
        )
        yield (
            START + r"(0[1-9]|1[0-2])/(20\d\d)" + END,
            lambda m: (
                f"{led(m, MONTHS[int(m[1]) - 1])} {count(int(m[2]))}"
                if m[1][0] == "0" or re.search(r"(?i)(?:MOT|tan|ers|hyd) $", before(m))
                else None
            ),
        )
        # "O 1.7. ymlaen", "31.12: ar gau".
        yield (
            r"(?:(?<![^\n])|(?<!\w)([Oo]|[Aa]r|[Tt]an|[Ee]rs) )(\d\d?)\.(\d\d?)(?:(\.)(?= [a-z])|(?=:(?: |$)))",
            lambda m: (
                (
                    f"{m[1]} {with_the(dated(m[2], int(m[3])))}"
                    if m[1] and m[1] not in "Oo"
                    else with_prefix(m[1], dated(m[2], int(m[3])))
                )
                if is_date(m[2], m[3]) and ((m[4] and m[1]) or int(m[2]) > 24)
                else None
            ),
        )
        yield r"(?<!\w)['’‘](\d\d)(?![\w'’])", lambda m: count(int(m[1]))
        yield (
            r"(?<=\d)(?: (?:CC|OC)(?!\w)|(?:CC|OC)(?=\s?[-–)]))",
            lambda m: " cyn Crist" if m[0].strip() == "CC" else " oed Crist",
        )
        yield r"(?<!\w)(CC|OC) ?(?=\d)", lambda m: "cyn Crist " if m[1] == "CC" else "oed Crist "
        yield (
            rf"(?<!\w)([gmbc])\. ?(?=\d{{4}}(?!\d)|\d\d? {MONTH})",
            lambda m: (
                {"g": "ganwyd ", "b": "ganwyd ", "m": "bu farw ", "c": "tua "}[m[1]] if BORN.search(before(m)) else None
            ),
        )
        # "yr 80au", "y 1960au", "'90au".
        yield (
            r"(?<![\w.,])['’‘]?(\d\d?)?(\d)0(?:['’]?au|['’]?s(?!\w)|egau)(?!\w)",
            self._decade,
        )
        # "o'r 18g": a century.
        yield (
            r"(?:(?<!\w)([Yy]r?) |(?<=[^\W\d_])(['’]r) )(\d\d?) ?g(?:\.(?= [a-z]))?(?!\w)",
            lambda m: self._ordinal(m[1] or m[2], int(m[3]), "ganrif") if 5 <= int(m[3]) <= 21 else None,
        )

    def _two_days(self, m: re.Match[str]) -> Said:
        if not is_date(m[3]) or not is_date(m[5]) or int(m[3]) >= int(m[5]):
            return None
        joint = {" a ": "a", " ac ": "a", " neu ": "neu", ", ": ","}.get(m[4] or "") or self._joint(m)
        second = dated(m[5], MONTH_FORMS[m[7]], fis=bool(m[6]))
        first = with_prefix(m[1] or m[2], nth(int(m[3])))
        return f"{first}, {with_the(second)}" if joint == "," else f"{first} {joint}'r {second}"

    def _named_day(self, m: re.Match[str]) -> Said:
        if not is_date(m[3]):
            return None
        said = dated(m[3], MONTH_FORMS[m[5]], fis=bool(m[4]))
        if m[2] and m[2].strip() in "-–—−" and not re.search(rf"(?:{MONTH}|\d{{4}})$", before(m)):
            return f"{m[2]}{with_the(said)}"
        return with_prefix(m[1] or m[2], said)

    def _month_first(self, m: re.Match[str]) -> Said:
        known = noun_after(after(m), sure=True)
        if not is_date(m[2]) or known[1] or re.search(r"\d $", before(m)):
            return None
        name = (
            m[1]
            if m[1] in MONTH_FORMS and m[1] not in DATA["short_months"] and m[1][-1] != "."
            else MONTHS[MONTH_FORMS[m[1]] - 1]
        )
        return f"{name} {with_the(nth(int(m[2])))}"

    def _date(self, m: re.Match[str], prefix: str | None, day: str, month: str, year: str | None) -> Said:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = f"{'20' if int(year) < 50 else '19'}{year}"
        said = with_prefix(prefix, dated(day, int(month)))
        if prefix and prefix.strip() in "-–—−" and not re.search(r"\d{2}$", before(m)):
            said = f" {with_the(dated(day, int(month)))}"
        return f"{said} {count(int(year))}" if year else said

    def _years(self, m: re.Match[str]) -> Said:
        first, second = int(m[1]), int(m[2])
        if len(m[2]) == 2 and second <= first % 100:
            return None
        if len(m[2]) == 4 and not 1000 <= second <= 2100:
            return None
        return f"{led(m, count(first), year=True)} {self._joined(m, '-', count(second))}"

    def _decade(self, m: re.Match[str]) -> Said:
        ten = int(m[2])
        if not ten:
            return (
                led(m, "dwy filoedd")
                if m[1] == "20"
                else re.sub("ant$", "annoedd", count(int(m[1]) * 100))
                if m[1]
                else None
            )
        said = "ugeiniau" if ten == 2 and before(m).endswith(("yr ", "Yr ")) else DECADES[ten]
        if m[1] and len(m[1]) == 1:
            return led(m, f"{count(int(m[1]) * 100)} {said}")
        if m[1]:
            return led(
                m,
                f"{count(int(m[1]) // 10 * 1000)} {ONES[int(m[1]) % 10]} {said}" if m[1] != "20" else f"dwy fil {said}",
            )
        return led(m, said)

    # Hours.

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d\d?):([0-5]\d)\.(\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._lasting(m[1], 'mun')} {with_and(plain(f'{int(m[2])}.{m[3]}') + ' eiliad')}",
        )
        yield (
            r"(?:" + START + r"|(?<=\dT))([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)(?!\d)(?:Z|[+]\d\d:?\d\d)?(?!\w)",
            lambda m: (
                f"{self._lasting(m[1], 'hrs')}, {self._lasting(m[2], 'mun')} {with_and(self._lasting(m[3], 'eil'))}"
                if len(m[1]) == 1
                else self._clock(m[1], m[2], "") + ("" if m[3] == "00" else f" {with_and(self._lasting(m[3], 'eil'))}")
            ),
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)", lambda _: ", "
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"(\d{1,3}):(\d{1,3})\s?[-–]\s?(\d{1,3})" + END,
            lambda m: (
                f"{count(int(m[1]))}, adnodau {count(int(m[2]))} i {soft(count(int(m[3])))}"
                if VERSE.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,3})\((\d{1,3}|[a-z]{1,2})\)(?:\(([a-z\d]{1,2})\))?(?!\w)",
            lambda m: ", ".join(count(int(part)) if part.isdigit() else part for part in m.groups() if part),
        )
        yield (
            START + r"(\d{1,3})[.,](\d{1,3})" + END,
            lambda m: f"{count(int(m[1]))}, adnod {count(int(m[2]))}" if VERSE.search(before(m)) else None,
        )
        yield START + r"(16|9|21): ?(9|16)" + END, lambda m: f"{led(m, count(int(m[1])))} i {count(int(m[2]))}"
        yield (
            START + r"(\d\d?) ?h(?:r|rs)? ?(\d\d?) ?(?:m|min|mins)?(?!\w)",
            lambda m: f"{led(m, self._lasting(m[1], 'hrs'))} {self._lasting(m[2], 'mun')}",
        )
        yield (
            START + rf"(\d\d?){DASH}(1\d|2[0-4]|[1-9])(?![\w%]|[.,:/-]\d| [^\W\d_])",
            lambda m: (
                f"{old(int(m[1]) % 12 or 12)} tan {soft(old(int(m[2]) % 12 or 12))}"
                if HOURS.search(before(m)) and int(m[1]) <= 24
                else None
            ),
        )
        yield (
            START + CLOCK + rf"(?:{DASH}| tan | i | a )" + CLOCK + rf"(?![\w%]|[.,:/]\d|\s?{UNIT}| o(?!\w))",
            self._time_range,
        )
        yield (
            START + r"(\d\d?): ?(\d\d?)" + END,
            lambda m: (
                f"{self._lasting(m[1], 'mun')} {with_and(self._lasting(m[2], 'eil'))}"
                if len(m[2]) == 2 and RACE.search(before(m))
                else f"{count(int(m[1]))}, adnod {count(int(m[2]))}"
                if VERSE.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d+):(\d+)" + END,
            lambda m: f"{count(int(m[1]))} i {soft(count(int(m[2])))}" if SCALE.search(before(m)) else None,
        )
        yield (
            START + rf"([01]?\d|2[0-4]):([0-5]\d)(?!\d|[.,:/]\d)(?:{HALF})?(?!\w)",
            lambda m: led(m, self._clock(m[1], m[2], self._half(m, 3), m)),
        )
        yield (
            START + rf"(1[0-2]|0?\d)(?:\.([0-5]\d))?{HALF}(?!\w)",
            lambda m: led(m, self._clock(m[1], m[2], self._half(m, 3), m)),
        )
        yield (
            START
            + r"([01]?\d|2[0-3])\.([0-5]\d)"
            + rf"(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{BIGS})| (?:o(?! dd?ydd|['’]r gloch)|gwaith|metr\w*|cilo\w*)(?!\w))",
            lambda m: (
                led(m, self._clock(m[1], m[2], "", m))
                if (
                    BY_CLOCK.search(before(m))
                    or PART_OF_DAY.match(after(m))
                    or re.match(r" (?:(?:ydi|yw|ydy) hi|GMT|BST|dd?ydd|nos|ymlaen)", after(m))
                )
                and not RACE.search(before(m))
                else None
            ),
        )
        # "7 o'r gloch", "9 y bore", "chwarter wedi 5".
        yield (
            START + r"(\d\d?)(?=:? ?o['’]?r gloch| (?:y bore|y prynhawn|y pnawn|yr hwyr|y nos|heno|bore)(?!\w))",
            lambda m: led(m, old(int(m[1]))) if 1 <= int(m[1]) <= 12 else None,
        )
        yield (
            START + r"(1[0-2]|[1-9])" + END,
            lambda m: (
                led(m, old(int(m[1])))
                if re.search(r"(?i)(?<!\w)(?:munud|funud|hugain|awr|chwarter|hanner) (?:wedi|i) $", before(m))
                else led(m, old(int(m[1])))
                if re.search(r"(?i)(?<!\w)(?:am|tan) $", before(m))
                and re.match(r"[.,;!?)]|$| (?:ar|yn|yfory|heddiw|dydd|ddydd|nos|os)\b", after(m))
                else None
            ),
        )

    def _half(self, m: re.Match[str], at: int) -> str:
        """The half of the day: "a" in the morning, "p" later, and nothing when it is not written."""
        return (m[at] or "").lower() or {"b": "a", "h": "p", "p": "p"}.get((m[at + 1] or "").lower(), "")

    def _clock(self, hour: str, minutes: str | None, half: str, m: re.Match[str] | None = None) -> str:
        at, mins = int(hour), int(minutes or 0)
        late = at >= 13 or at == 0 or half
        if half == "p" and at < 12:
            at += 12
        elif half == "a" and at == 12:
            at = 0
        if not mins and late and at in {0, 12, 24}:
            return "hanner dydd" if at == 12 else "hanner nos"
        this, following = old(at % 12 or 12), soft(old((at + 1) % 12 or 12))
        if not mins:
            said = f"{this} o'r gloch"
        elif mins == 30:
            said = f"hanner awr wedi {this}"
        elif mins < 30:
            said = f"{self._minutes(mins)} wedi {this}"
        else:
            said = f"{self._minutes(60 - mins)} i {following}"
        if not late or (m and (PART_OF_DAY.match(after(m)) or (not half and DAY_BEFORE.search(before(m))))):
            return said
        part = "y bore" if at < 12 or at == 24 else "y prynhawn" if at < 18 else "yr hwyr" if at < 21 else "y nos"
        return f"{said} {part}"

    def _minutes(self, number: int) -> str:
        if number == 15:
            return "chwarter"
        whole = {10: "deng munud", 12: "deuddeng munud", 18: "deunaw munud", 20: "ugain munud"}
        if number in whole:
            return whole[number]
        first, _, rest = (count(number) if number < 10 else old(number)).partition(" ")
        noun = "funud" if first == "dau" else "munud"
        return f"{ {'pump': 'pum', 'chwech': 'chwe'}.get(first, first) } {noun}" + (f" {rest}" if rest else "")

    def _lasting(self, number: str, unit: str) -> str:
        return self._with_unit(str(int(number)), unit)

    def _time_range(self, m: re.Match[str]) -> Said:
        one, two = self._half(m, 3), self._half(m, 7)
        marked = one or two or (m[2] and m[6])
        dotted = "." in m[0].replace("a.m.", "").replace("p.m.", "") and not (one or two)
        named = PART_OF_DAY.match(after(m)) or re.match(r" o['’]r gloch", after(m))
        if not (marked or named) or (dotted and not BY_CLOCK.search(before(m)) and int(m[2] or 1) % 5):
            return None
        joint = "a" if m.string[m.start() : m.end()].find(" a ") > 0 else "tan"
        if joint == "a" and not re.search(r"(?i)rhwng $", before(m)):
            return None
        bare = [
            old(int(h) % 12 or 12) if not mi and not half and int(h) <= 12 else None
            for h, mi, half in ((m[1], m[2], one), (m[5], m[6], two))
        ]
        if named and not marked and None in bare:
            return None
        first = bare[0] or self._clock(m[1], m[2], one)
        second = (bare[1] if not two else None) or self._clock(m[5], m[6], two)
        if named:
            second = re.sub(r" (?:y|yr) (?:bore|prynhawn|hwyr|nos)$", "", second)
        return f"{led(m, first)} {with_and(second) if joint == 'a' else f'tan {soft(second)}'}"

    # Ages and ordinals.

    def _ages(self) -> Iterable[Step]:
        """Ages are feminine: "yn ddwy ar bymtheg oed"."""
        yield (
            START + rf"(\d{{1,3}})({DASH}| i | a | neu )(\d{{1,3}})(?={AGED})",
            lambda m: f"{led(m, aged(int(m[1])))} {self._joined(m, m[2], aged(int(m[3])))}",
        )
        yield START + rf"(\d{{1,3}})(?={AGED})", self._age
        yield r"(?<![\w-])([Dd]an)-(\d\d)(?!\w)", lambda m: f"{m[1]} {soft(aged(int(m[2])))}"
        yield START + r"18(?=\+(?!\w| [^\W\d_]))", lambda _: "deunaw"
        yield (
            START + r"(1[0-9]|2[0-5])(?=\+?(?:[.,;)]|$| (?:a|i|neu|ac)(?!\w)))(?![.,]\d)",
            lambda m: (
                led(m, aged(int(m[1])))
                if re.search(r"(?i)(?<!\w)(?:dan|dros|tîm|tim|oed:?|oedran) $", before(m)) and int(m[1]) != 10
                else None
            ),
        )
        yield (
            r"(?<=[^\W\d_], )([1-9]\d)(?=, )",
            lambda m: aged(int(m[1])) if re.search(r"[A-ZŴŶ][\w'’-]+ [A-ZŴŶ][\w'’-]+, $", before(m)) else None,
        )

    def _age(self, m: re.Match[str]) -> str:
        number = int(m[1])
        said = aged(number)
        if re.match(r" [mbf]lwydd", after(m)):
            said = "deng" if number == 10 else count(number, fem=True, close=True) if number not in OLD else said
        return led(m, said)

    def _joint(self, m: re.Match[str]) -> str:
        """The word for a dash: "a" after "rhwng", and "i" elsewhere."""
        return "a" if re.search(r"(?i)(?<!\w)rhwng $", before(m)) else "i"

    def _joined(self, m: re.Match[str], joint: str, said: str) -> str:
        """The second number of two, with "i", "neu" or "a" ahead."""
        word = joint.strip()
        if word in {*"-–—−"}:
            word = self._joint(m)
        return with_and(said) if word in {"a", "ac"} else f"{'neu' if word == 'neu' else 'i'} {soft(said)}"

    def _ordinals(self) -> Iterable[Step]:
        yield (
            (
                rf"(?:(?<![\w'’])([Yy]r?) |(?<=[^\W\d_])(['’]r) |{START})(\d{{1,4}}|\d{{1,2}},\d{{3}})"
                rf"[ -]?{SUFFIX}(?: ({LOWER}+)(?!\w))?"
            ),
            self._nth,
        )
        yield START + r"(\d{1,4})(?:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield (
            rf"(?<=[^\W\d_] )(yr? |Yr? )?{ROMAN}(?![\w'’&-]|\.\w)",
            lambda m: (
                with_the(nth(from_roman(m[2])))
                if m[2] and re.search(rf"(?<!\w)(?:{longest_first(DATA['kings'])}) $", before(m))
                else None
            ),
        )

    def _nth(self, m: re.Match[str]) -> Said:
        number, noun = value(m[3])[0], m[4] or ""
        if not number:
            return None
        edd = bool(re.search(r"\dedd", m[0]))
        if noun and noun not in NOUNS | {"canrif", "ganrif"}:
            said = self._ordinal(m[1] or m[2], number, "", fem=edd)
            return said if m[1] or m[2] else led(m, said), m.start(4) - 1
        if not noun and number == 1:
            last = re.search(r"([^\W\d_]+) $", before(m))
            if last and last[1].lower() in FEMININE and not (m[1] or m[2]):
                return "gyntaf"
        said = self._ordinal(m[1] or m[2], number, noun, fem=edd)
        return said if m[1] or m[2] else led(m, said)

    def _ordinal(self, article: str | None, number: int, noun: str, *, fem: bool = False) -> str:
        """The words for "y 13eg ganrif". The noun stands inside: "y drydedd ganrif ar ddeg"."""
        fem = fem or noun in FEMININE
        first, _, rest = nth(number, fem=fem).partition(" ")
        if 10 < number <= 31 and noun:
            said = " ".join(part for part in (first, noun, rest) if part)
        else:
            said = " ".join(part for part in (first, rest, noun) if part)
        if number == 1 and noun:
            said = f"{noun} {soft('cyntaf') if fem else 'cyntaf'}"
        if article and fem and number != 1:
            said = soft(said)
        if not article:
            return said
        return (
            f"{article} {said}"
            if article[-1] == "r" and article[0] in "'’"
            else ("Y" if article[0] == "Y" else "y") + with_the(said)[1:]
        )

    # Shares, scores and ranges.

    def _shares(self) -> Iterable[Step]:
        yield START + r"50/50" + END, lambda m: led(m, "pum deg pum deg")
        # A tyre: "195/65 R15".
        yield START + r"(\d{3})/(\d\d)(?= ?Z?R ?\d\d)", lambda m: f"{led(m, count(int(m[1])))} {count(int(m[2]))}"
        yield (
            START + r"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?![^\W_]|[,:/.-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3])),
        )
        yield r"(?<![\w.,/])(?:(\d+) ?)?([½¼¾⅓⅔])", lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]])
        # A season: "21/22".
        yield (
            START + r"([12]\d)/([123]\d)" + END,
            lambda m: (
                f"{led(m, count(int(m[1])))} i {soft(count(int(m[2])))}"
                if int(m[2]) == int(m[1]) + 1 and not after(m).startswith(" o ")
                else None
            ),
        )
        yield (
            START + r"(\d{1,3}(?:\.\d)?) ?/ ?(\d{1,3})" + END,
            lambda m: (
                # A blood pressure: "120/80".
                f"{led(m, plain(m[1]))} dros {soft(count(int(m[2])))}"
                if 80 <= int(value(m[1])[0]) <= 220 and 40 <= int(m[2]) < value(m[1])[0]
                else f"{led(m, plain(m[1]))} allan o {soft(count(int(m[2])))}"
            ),
        )
        yield (
            START + r"(\d{1,3}): ?(\d{1,3})" + END,
            lambda m: (
                f"{led(m, count(int(m[1])))} i {soft(count(int(m[2])))}"
                if RATIO.search(before(m)) or m[0] in {"4:3", "3:2"}
                else None
            ),
        )
        yield START + r"(\d{1,3})\s?[-–]\s?(\d{1,3})(?! ?=)" + END, self._score
        money = rf"({SIGN})\s?"
        yield (
            rf"(?<![\w]){money}({N})\s?({BIGS})?(?:{DASH}| i | a | neu )(?:{SIGN}\s?)?({N})(?:\s?({BIGS}))?(?!\w)",
            self._money_range,
        )
        yield (
            START + rf"({N})(?:%(?=[^\w%]{{1,3}}[\d.]+\s?%))?({DASH}| i | neu )({N})"
            r"(?![^\W_]*\d|[.,:/-]\d| ?=)",
            self._range,
        )
        # "2 a 3 oed" is read with the ages; "y 7, 8 a 9 cath" takes the noun of the last.
        yield START + rf"(?<![£€$])(\d{{1,2}})(?= (?:a|neu|i|allan o|o) \d{{1,2}} {LOWER}+)", self._first_of_two

    def _first_of_two(self, m: re.Match[str]) -> Said:
        fem = noun_after(re.sub(r"^ (?:a|neu|i|allan o|o) \d+", "", after(m)))[0]
        return None if LABEL.search(before(m)) else led(m, count(int(m[1]), fem=fem))

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, under: int) -> Said:
        if top >= under or re.search(r"(?i)(?<!\w)(?:sgôr|marc|farc)[ :]{1,2}$", before(m)):
            return f"{led(m, count(top))} allan o {soft(count(under))}" if not whole else None
        named = {
            (1, 2): "hanner",
            (1, 3): "traean",
            (1, 4): "chwarter",
            (3, 4): "tri chwarter",
            (2, 3): "dwy ran o dair",
        }
        if under in {10, 20} and top > 1:
            said = f"{count(top)} allan o {soft(count(under))}"
        else:
            said = named.get((top, under)) or f"{count(top, fem=True)} rhan o {soft(count(under))}"
        if unit := re.match(rf"\s?({UNIT})", after(m)):
            name = (
                f"{self._with_unit(whole, unit[1])} {with_and(said)}"
                if whole
                else f"{said} {UNITS[unit[1]][0].strip('=')}"
            )
            return led(m, name), m.end() + unit.end()
        if not whole:
            return led(m, said)
        fem, _, _ = noun_after(after(m))
        noun = re.match(r" ([^\W\d_]+)(?: (?:fwrdd|bwdin|de)(?!\w))?", after(m))
        if noun and noun[1].lower() in NOUNS:
            # "2½ awr" is "dwy awr a hanner".
            return f"{led(m, self._counted(whole, noun[0]))}{noun[0]} {with_and(said)}", m.end() + noun.end()
        return f"{led(m, count(int(whole), fem=fem))} {with_and(said)}"

    def _score(self, m: re.Match[str]) -> Said:
        one, two = int(m[1]), int(m[2])
        if (
            self._joint(m) == "a"
            or not (SCORE.search(before(m)) or 0 in {one, two} or (one > two and not re.match(rf" ?{LOWER}", after(m))))
            or (m[1][0] + m[2][0] == "00" and len(m[1] + m[2]) > 2)
        ):
            return None
        goals = max(one, two) < 10
        first, second = (count(n, fem=goals) if n else "dim" for n in (one, two))
        return f"{led(m, first)} i {soft(second)}"

    def _range(self, m: re.Match[str]) -> Said:
        first, second = value(m[1]), value(m[3])
        dash = m[2].strip() in "-–—−"
        if dash and self._joint(m) == "a" and first[0] <= 12 and second[0] <= 12 and first > second:
            return f"{led(m, old(first[0]))} {with_and(old(second[0]))}"
        if dash and (first >= second or (m[1][0] == "0" and len(m[1]) > 1 and "." not in m[1])):
            return None
        rest = m.string[m.end() : m.end() + 60]
        unit = re.match(rf"\s?({UNIT})", rest)
        fem = UNITS[unit[1]][2] == "f" if unit and unit[1] in UNITS else noun_after(rest)[0]
        if not dash and not (unit or fem):
            return None
        end = m.end()
        if unit:
            second, end = self._with_unit(m[3], unit[1]), end + unit.end()
        elif big_word := re.match(rf"\s?({BIGS})", rest):
            second, end = self._big(m[3], BIG[big_word[1]]), end + big_word.end()
        else:
            second = self._counted(m[3], rest)
        return f"{led(m, plain(m[1], fem=fem))} {self._joined(m, m[2], second)}", end

    # Money and units.

    def _money(self) -> Iterable[Step]:
        yield (
            rf"(?<![^\W\d_])({SIGN})\s?({N})(?:\s?({BIGS}))?(\+)?{PERS}(?!\d)",
            lambda m: led(m, self._amount(m[2], m[1], m[3]) + (" a mwy" if m[4] else "")) + self._per(m[5]),
        )
        yield (
            rf"(?<!\S)£\s?/\s?({PER_NAME})(?![\w/])",
            lambda m: f"punnoedd{self._per(m[1])}",
        )
        yield (
            START + r"(\d+)['’′] ?[xX×] ?(\d+)['’′](?![\w'’\d])",
            lambda m: f"{led(m, self._with_unit(m[1], 'ft'))} wrth {soft(self._with_unit(m[2], 'ft'))}",
        )
        yield (
            START + r"(\d+) ?['’′]\s?[-–]\s?(\d+) ?['’′](?!\w)",
            lambda m: f"{led(m, count(int(m[1])))} i {soft(self._with_unit(m[2], 'mun'))}",
        )
        yield (
            START + r"(\d+)['’′] ?(\d\d?)(?:\"|”|″|['’]{2})",
            lambda m: f"{led(m, self._with_unit(m[1], 'ft'))} {self._with_unit(m[2], 'mod')}",
        )
        yield (
            START + r"(\d+(?:\.\d+)?) ?(?:\"|”|″|['’]{2})(?!\w)",
            lambda m: (
                led(m, self._with_unit(m[1], "mod"))
                if SCREEN.search(before(m))
                or SCREEN_AFTER.match(after(m))
                or (
                    19 <= value(m[1])[0] <= 99 and re.search(r"[^\W\d_] $", before(m)) and before(m).count('"') % 2 == 0
                )
                else None
            ),
        )
        yield (
            START + r"(\d\d?)[kK](?!\w)",
            lambda m: (
                f"{led(m, count(int(m[1])))} K"
                if re.search(r"(?i)(?<!\w)(?:ras|rhed\w*(?: i)?|redeg|parc|taith) $", before(m))
                else None
            ),
        )
        yield (
            rf"{START}({N})(?:\s?({BIGS}))?\s?({SIGN})(?!\w){PERS}",
            lambda m: led(m, self._amount(m[1], m[3], m[2])) + self._per(m[4]),
        )
        yield (
            START + rf"(\d{{1,3}}(?:\.\d)?)([pc])(?![\w'’]|\.\w){PERS}",
            lambda m: led(m, f"{plain(m[1])} ceiniog" if "." in m[1] else self._pennies(int(m[1]))) + self._per(m[3]),
        )

    def _per(self, name: str | None) -> str:
        return f" {PER.get(name) or with_the(name)}" if name else ""

    def _big(self, written: str, name: str) -> str:
        whole, rest = value(written)
        if rest:
            return f"{plain(written)} {name}"
        return big(count(whole, fem=name[0] == "m", close=True), whole, name) if whole > 1 else name

    def _pennies(self, number: int, name: str = "ceiniog", *, fem: bool = True) -> str:
        said = OLD.get(number) or count(number, fem=fem, close=True)
        return f"{said} {self._after(name, number, fem=fem)}"

    def _amount(self, written: str, sign: str, size: str | None) -> str:
        one, many, gender, penny, penny_gender = MONEY[sign]
        if size:
            return f"{self._big(written, BIG[size])} o {many}"
        whole, rest = value(written)
        if len(rest) == 1 and rest != "0":
            rest += "0"
        if len(rest) > 2:
            return f"{plain(written)} {one}"
        pennies = self._pennies(int(rest), penny, fem=penny_gender == "f") if rest.strip("0") else ""
        if not whole and pennies:
            return pennies
        fem = gender == "f"
        if whole >= 1000:
            said = f"{count(whole, fem=fem)} o {many}"
        else:
            said = f"{OLD.get(whole) or count(whole, fem=fem, close=True)} {self._after(one, whole, fem=fem)}"
        return f"{said} {with_and(pennies)}" if pennies else said

    def _after(self, name: str, number: int, *, fem: bool) -> str:
        """A noun put in after a number: "dau gilometr", "tri chilometr", "chwe chilometr"."""
        ones = 0 if number in OLD else number % 10
        if name[0] == "=":
            return name[1:]
        if ones == 2 or (ones == 1 and fem and name[:2] not in {"ll", "rh"}):
            return soft(name)
        return aspirate(name) if ones == 6 or (ones == 3 and not fem) else name

    def _with_unit(self, written: str, unit: str) -> str:
        one, many, gender = UNITS[unit]
        fem = gender == "f"
        whole, rest = value(written)
        if gender == "c" or rest or (written[0] == "0" and len(written) > 1):
            return f"{plain(written)} {one.lstrip('=')}"
        if whole >= 1000 and not whole % 1000:
            return f"{count(whole, fem=fem)} o {many[1:] if many[0] == '=' else soft(many)}"
        said = OLD.get(whole) if unit in {"mun", "min", "munud", "mya", "mph", "°C", "°"} else None
        return f"{said or count(whole, fem=fem, close=True)} {self._after(one, whole, fem=fem)}"

    def _money_range(self, m: re.Match[str]) -> Said:
        joint = re.search(rf"(?:{DASH}| i | a | neu )(?=(?:{SIGN}\s?)?{re.escape(m[4])}(?:\s?{BIGS})?$)", m[0])
        # "2 gwrs am £16 neu 3 chwrs": the second number counts something else.
        if not joint or (not re.search(rf"{SIGN}\s?{re.escape(m[4])}", m[0]) and noun_after(after(m), sure=True)[1]):
            return None
        size = m[5]
        first = self._amount(m[2], m[1], m[3] or size)
        if value(m[2]) < value(m[4]) and not value(m[2])[1]:
            # "£5-£10" has its pounds once, at the end.
            first = (
                self._big(m[2], BIG[m[3] or size])
                if (m[3] or size)
                else count(value(m[2])[0], fem=MONEY[m[1]][2] == "f")
            )
        return f"{led(m, first)} {self._joined(m, joint[0], self._amount(m[4], m[1], size))}"

    # Signs, sizes and codes.

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?:(?<=[\w)] )|(?<=^)|(?<=['’]n ))[-−–](\d+(?:\.\d+)?)\s?({UNIT})",
            lambda m: f"minws {self._with_unit(m[1], m[2])}" if m[2][0] in "°º˚℃%" else None,
        )
        yield (
            r"(?:(?<![\w.,)°%-])(?<![\w)%] )|(?<=['’y]n )|(?<= [io] ))[-−](?=\d+(?:\.\d+)?(?![\w-]|\s?[-–]))",
            lambda _: "minws ",
        )
        yield r"(?:(?<=[\s(])|(?<=^))\+(?=[£€$]?\d{1,6}(?!\d| \d{2}))", lambda _: "plws "
        yield r"(?:(?<=[\s(])|(?<=^))[-−](?=[£€$]\d)", lambda _: "minws "
        yield r"(?<=[^\W\d_]) ?= ?(?=\d)|(?<=\w) ?= ?(?=[£€$]\d)", lambda _: " yn hafal i "
        n = r"(?:\d+(?:[.,]\d+)?)"
        yield (
            rf"{START}({n}) ?([+*xX×:÷/−–-]) ?({n})(?: ?([+*xX×÷/−–-]) ?({n}))? ?= ?({n}|\?)(?![\w/]|[.,]\d)",
            self._sum,
        )
        yield rf"{START}({n}) ([+÷×<>≈=]) ({n}){END}", lambda m: f"{plain(m[1])} {self._sign(m[2], m[3])}"
        yield (
            rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?(?:\s?({UNIT}|[\"”″]))?(?!\w|[.,]\d)",
            self._size,
        )
        yield r"(?:(?<=[^\W\d_] )|^)[xX×](\d\d?)(?!\w)", lambda m: self._times_over(int(m[1]))
        yield START + r"(\d\d?)[xX×](?=\s|$)", lambda m: self._times_over(int(m[1]))
        yield (
            START + r"(\d+)\+ ((?:o )?[^\W\d_]+)(?!\w)",
            lambda m: (
                f"{led(m, self._counted(m[1], f' {m[2]}'))} {m[2]} a mwy"
                if m[2].lower() in {"oed", "blwydd"} or (m[2].lower() in NOUNS and m[2].lower() not in STOP)
                else None
            ),
        )
        yield (
            r"(?<=\d)\s?\+(?!\d)",
            lambda m: " a mwy" if re.match(rf" {LOWER}|\s*(?:[.,;:)!?]|$)", after(m)) else " plws",
        )

    def _times_over(self, number: int) -> str:
        return {1: "unwaith", 2: "dwywaith", 3: "teirgwaith"}.get(
            number
        ) or f"{count(number, close=True)} {self._after('gwaith', number, fem=False)}"

    def _sign(self, sign: str, number: str) -> str:
        if number == "?":
            return SIGNS[sign] + " beth"
        word, said = SIGNS[sign], plain(number)
        if word.endswith((" i", "tua")) or word[-1] in "âa":
            said = soft(said) if word.endswith(" i") else aspirate(said)
        return f"{word} {said}"

    def _sum(self, m: re.Match[str]) -> str:
        parts = [plain(m[1]), self._sign("÷" if m[2] == ":" else m[2], m[3])]
        if m[4]:
            parts.append(self._sign(m[4], m[5]))
        return " ".join([*parts, self._sign("=", m[6])])

    def _size(self, m: re.Match[str]) -> str:
        last = "mod" if m[6] and m[6] in '"”″' else m[6]
        # "2 x 2.5l" are two tins.
        filled = last in {"l", "L", "ml", "mL", "ML", "cl", "g", "kg", "Kg", "KG"} and not (m[2] or m[4] or m[5])
        if filled and re.fullmatch(r"[1-9]|1\d|2[0-4]", m[1]):
            return led(m, f"{self._times_over(int(m[1]))} {self._with_unit(m[3], last)}")
        parts = [(m[1], m[2]), (m[3], m[4] or (None if m[5] else last))] + ([(m[5], last)] if m[5] else [])
        said = [self._with_unit(n, unit) if unit else plain(n) for n, unit in parts]
        return " wrth ".join([led(m, said[0]), *map(soft, said[1:])])

    def _codes(self) -> Iterable[Step]:
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "rhif "
        yield r"(?<!\w)cyf(?:\.:?|:) ?(\d{5,})" + END, lambda m: f"cyfeirnod {digits(m[1])}"
        yield r"(?:(?<=\bDX )|(?<=[a-z]_))\d{4,}(?![\w.,])", lambda m: digits(m[0])
        yield r"(?<!\w)([Cc])yf\.?:?(?= ?[A-Z]{1,5}[/\d-])", lambda m: f"{m[1]}yfeirnod"
        yield (
            r"(?<![\w/°º])[A-Z]{1,5}/(?=[A-Z/]*\d)[A-Z\d]+(?:/[A-Z\d]+)*(?![\w/])",
            lambda m: " ".join(
                self._part(part) if part.isdecimal() else part for part in re.findall(r"\d+|[A-Z]+", m[0])
            ),
        )
        yield (
            r"(?<![\w,.-])(\d{1,3}) ?°?([FC])/([-−]?)(\d{1,3}) ?°?([FC])(?!\w)",
            lambda m: (
                f"{led(m, self._with_unit(m[1], f'°{m[2]}'))}, "
                f"{'minws ' if m[3] else ''}{self._with_unit(m[4], f'°{m[5]}')}"
            ),
        )
        yield (
            rf"(?<![\w.'’-])((?:{longest_first(BEFORE_NUMBER)}))(:?)\s?(?=\d)",
            lambda m: (
                None if m[1] in {"v", "V", "c."} and " " in m[0] and m[1] != "c." else f"{BEFORE_NUMBER[m[1]]}{m[2]} "
            ),
        )
        yield (
            rf"(?<=[^\W\d_] ){ROMAN}(?![\w'’&-]|\.\w)",
            lambda m: (
                count(from_roman(m[1]))
                if m[1]
                and re.search(
                    r"(?i)(?:pennod|rhan|atodiad|cyfrol|act|byd|llyfr|math|lefel|atodlen|cyfres) $", before(m)
                )
                else None
            ),
        )
        # A post code: "CF40 1NY".
        yield (
            r"(?<!\w)([A-Z]{1,2})(\d\d?)([A-Z]?) ?(\d)([A-Z]{2})(?!\w)",
            lambda m: f"{m[1]} {count(int(m[2]))}{f' {m[3]}' if m[3] else ''}, {ONES[int(m[4])]} {m[5]}",
        )
        yield r"(?<!\w)([A-Z]+(?:-[A-Z]+)?)(\d{1,3}(?:,\d{3})+)(?!\w)", lambda m: f"{m[1]} {plain(m[2])}"
        yield r"(?<![\w.,])(\d{2,3}) ?C(?![\w'’.])", lambda m: led(m, self._with_unit(m[1], "°C"))
        yield r"(?<!\w)([A-Z]{1,3})(\d+\.\d+)(?![\w.])", lambda m: f"{m[1]} {plain(m[2])}"
        yield START + r"(\d{1,3})([A-Z])(?![\w'’&²³°]|\.\w)", self._letter
        yield r"(?<![\w.,/])(?=[\w-]*\d)(?=[\w-]*[^\W\d_])[^\W_]+(?:-[^\W_]+)*(?!\w)", self._code
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1])
        yield START + r"(\d+\.\d\d?)" + END, lambda m: self._points(m[1]) if SECTION.search(before(m)) else None

    def _letter(self, m: re.Match[str]) -> str:
        if m[2] in {"V", "W", "L"} and not LABEL.search(before(m)):
            return led(m, self._with_unit(m[1], m[2]))
        return f"{count(int(m[1]))} {m[2]}"

    def _points(self, written: str) -> str:
        return " pwynt ".join(count(int(part)) for part in written.split("."))

    def _code(self, m: re.Match[str]) -> Said:
        """Letters and digits in one: "S4C", "COVID-19", "A487", "48-megapixel", "2-awr"."""
        if found := re.fullmatch(rf"(\d+)-?({UNIT})", m[0]):
            return led(m, self._with_unit(found[1], found[2]))
        if (found := re.fullmatch(rf"(\d+)({BIGS})", m[0])) and found[2] != "b":
            return led(m, self._big(found[1], BIG[found[2]]))
        if found := re.fullmatch(rf"(\d+)-({LOWER}+)(?:-(\d+))?", m[0]):
            word = f" {found[2]}"
            said = f"{led(m, count(int(found[1]), fem=noun_after(word)[0], close=noun_after(word)[1]))}{word}"
            return f"{said} {count(int(found[3]))}" if found[3] else said
        parts = re.findall(r"\d+|[^\W\d_]+", m[0])
        if len(parts) > 8:
            return None
        return " ".join(self._part(part) if part.isdecimal() else part for part in parts)

    def _part(self, written: str) -> str:
        if (len(written) <= 2 and written[0] != "0") or re.fullmatch(r"(?:19|20)\d\d", written):
            return count(int(written))
        return digits(written)

    # What is left: plain numbers and short forms.

    def _numbers(self) -> Iterable[Step]:
        yield rf"(?<=[^\W\d_]/)({N})\s?({UNIT})(?!/)", lambda m: self._with_unit(m[1], m[2])
        yield START + r"7['’]s(?!\w)", lambda _: "saith bob ochr"
        yield (
            START + r"\d{3,6}" + END,
            lambda m: (
                digits(m[0])
                if SECRET.search(before(m)) and not (noun_after(after(m), sure=True)[1] or after(m).startswith(" o "))
                else None
            ),
        )
        yield (
            rf"{START}({N})\s?({UNIT}){PERS}",
            lambda m: led(m, self._with_unit(m[1], m[2])) + self._per(m[3]),
        )
        yield (
            rf"{START}({N})\s?({BIGS})(?!\w)",
            lambda m: (
                led(m, self._big(m[1], BIG[m[2]]))
                if len(m[2]) > 1 or (m[2] != "b" and re.match(r" o(?!\w)|[.,]? |$", after(m)))
                else None
            ),
        )
        yield rf"(?<!\w)({SIGN})(?=\s|$)", lambda m: MONEY[m[1]][1] if not m[1].isalpha() else None
        yield rf"(?<![\d.,])({N})", self._number
        yield r"\d+", lambda m: digits(m[0]) if self._is_id(m[0]) else count(int(m[0]))

    def _is_id(self, written: str) -> bool:
        """A long number without commas is a mark that nobody counts, unless it is round."""
        return written.isdecimal() and len(written) > 7 and not written.endswith("000")

    def _number(self, m: re.Match[str]) -> Said:
        written, rest = m[1], m.string[m.end() : m.end() + 60]
        if self._is_id(written):
            return digits(written)
        if LABEL.search(before(m)) and not (
            re.search(r"(?i)fflat $", before(m)) and re.match(r" (?:ystafell|stafell|llofft)", rest)
        ):
            return digits(written) if re.fullmatch(r"\d{5,}", written) else plain(written)
        is_year = bool(re.fullmatch(r"1\d{3}|20\d\d", written))
        said, end = self._fitted(written, rest) or (self._counted(written, rest, sure=is_year), 0)
        if AGO.match(rest) and not GOVERNOR.search(before(m)):
            return soft(said), m.end() + end
        if (
            AGO.match(rest)
            and governed(before(m), said) == said
            and not re.search(r"(?i)(?<!\w)(?:ers|yr?|cyn|rhwng|['’]r) $", before(m))
        ):
            return soft(said), m.end() + end
        return led(m, said, year=is_year), m.end() + end

    def _fitted(self, written: str, rest: str) -> tuple[str, int] | None:
        """A number with its noun of time or measure in the right form: "32 milltir" is "tri deg dwy filltir"."""
        noun = re.match(rf" ({LOWER}+)(?!\w)", rest)
        name = noun and FITTED.get(noun[1])
        if not name or not written.isdecimal() or written[0] == "0" or not noun_after(rest, sure=True)[1]:
            return None
        whole, fem = int(written), name in FEMININE
        said, ones = self._counted(written, rest), 0 if whole in OLD else whole % 10
        if name == "blynedd":
            forms = {2: "flynedd", 3: "blynedd", 4: "blynedd", 6: "blynedd"}
            if 10 < whole < 20 and ones:
                # "un mlynedd ar bymtheg": the years stand inside, as in the old way.
                base, tail = (15, "bymtheg") if whole > 15 else (10, "ddeg")
                first = count(whole - base, fem=True, close=True)
                return f"{first} {forms.get(whole - base, 'mlynedd')} ar {tail}", noun.end()
            return f"{said} {forms.get(ones, 'mlynedd')}", noun.end()
        # Elsewhere the writer's form stays: "saith diwrnod" and "saith niwrnod" are both right.
        fits = ones in {2, 6} or ones == (1 if fem else 3)
        return (f"{said} {self._after(name, whole, fem=fem)}", noun.end()) if fits else None

    def _counted(self, written: str, rest: str, *, sure: bool = False) -> str:
        fem, close, noun = noun_after(rest, sure=sure)
        whole, decimals = value(written)
        if not decimals and close:
            if whole == 10 and noun in {"mlynedd", "niwrnod"}:
                return "deng"
            if whole in OLD and noun in {
                "mlynedd",
                "munud",
                "niwrnod",
                "diwrnod",
                "milltir",
                "punt",
                "ceiniog",
                "mis",
                "gwaith",
            }:
                nasal = whole in {12, 15} and noun in {"mlynedd", "munud", "niwrnod"}
                return {12: "deuddeng", 15: "pymtheng"}[whole] if nasal else OLD[whole]
        if not decimals and len(written) > 1 and written[0] == "0":
            return digits(written)
        return plain(written, fem=fem, close=close)

    def _words(self) -> Iterable[Step]:
        with_dot = [w for w in WORDS if w.endswith(".")]
        yield (
            rf"(?<![\w.@/&'’-])((?:{longest_first(with_dot)}))(?![\w@])",
            lambda m: self._short(m, keep=not re.match(rf"\s+(?:{LOWER}|\d)|\s?[,;:)]|\s+[A-Z]", after(m))),
        )
        yield (
            rf"(?<![\w.@/&'’-])((?:{longest_first(w for w in WORDS if w[-1] != '.')}))(?![\w@'’]|\.\w)",
            lambda m: self._short(m, keep=False),
        )
        yield (
            rf"(?<![\w.-])({DAY})(\s?[-–]\s?)({DAY})(?![-.]\w)",
            lambda m: (
                (DAYS[m[1]].removeprefix("dydd ") if before(m).lower().endswith("dydd ") else DAYS[m[1]])
                + f" i {soft(DAYS[m[3]])}"
            ),
        )
        yield (
            r"(?<![\w.-])(Maw|Mer|Gwe|Sad)(?=[:.,]? \d)(?! \d\.\d(?!\d))",
            lambda m: DAYS[m[1]],
        )
        yield r"(?<=\()hy(?=,)", lambda _: "hynny yw"
        yield (
            r"(?<![\w&/-])(?:km|kg|cm|mm|mya|kWh|m²|m2)(?![\w/])",
            lambda m: UNITS[m[0]][0 if re.search(r"(?i)(?<!\w)(?:yr?|fesul|[pb]ob|per) $", before(m)) else 1],
        )
        yield r"(?<=\s)%(?!\w)", lambda _: "y cant"

    def _short(self, m: re.Match[str], *, keep: bool) -> Said:
        """The words of a short form. Its stop stays when it ends the sentence too."""
        if m[1][0] not in "DMP" and is_english(m):
            return None
        said = WORDS[m[1]] if m[1] in WORDS else WORDS[m[1].lower()]
        return said + ("." if keep and m[1][-1] == "." else "")
