"""Icelandic: 1 to 4 and every ordinal take the gender and the case of the noun, which mostly shows them itself."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER, WORDS = DATA["units"], DATA["money"], DATA["big"], DATA["per"], DATA["words"]
MONTHS, DAYS, NEAR, ENGLISH, HELP = DATA["months"], DATA["days"], DATA["near"], DATA["english"], DATA["helplines"]
HEADS = {kind: set(words) for kind, words in DATA["heads"].items()}
STOP, ENDERS, THROUGH = set(NEAR["stop"]), set(DATA["can_end"]), set(DATA["through"])
# "Um" and "yfir" after these are "about" and "more than".
OUTER = set(NEAR["outer"])
# "Í" and "á" after these say where to, and "ég á" is a verb.
TOWARDS, HAVING, OWNERS = set(NEAR["towards"]), set(NEAR["having"]), set(NEAR["owners"])
GOVERNS = {word: case for case, words in DATA["cases"].items() for word in words}
PREPOSITIONS = set(NEAR["prepositions"])
KINGS = {word: gender for gender, words in DATA["kings"].items() for word in words}
MONTHS_ENGLISH = {
    short: at for at, name in enumerate(ENGLISH["months"], 1) for short in (name.lower(), name[:3].lower())
}
CASES = "nadg"
ARTICLE = DATA["article"]

# 1 to 4 and "annar" by gender ("p" is every plural), in the four cases.
SMALL = {(at, gender): forms for gender, rows in DATA["small"].items() for at, forms in enumerate(rows, 1)}
SECOND = DATA["second"]
# The ordinals without their ending.
NTH = {int(number): stem for number, stem in DATA["nth"].items()}
TEENS, TENS = DATA["teens"], DATA["tens"]
BIG_SIZES = ((10**12, "billjón"), (10**9, "milljarður"), (10**6, "milljón"))


class Noun(NamedTuple):
    gender: str
    many: bool
    case: str


def _bare_forms(gender: str, forms: list[str]) -> Iterable[tuple[str, Noun]]:
    """The eight forms of a noun and the same with the article grown to them."""
    for at, form in enumerate(forms):
        noun = Noun(gender, at > 3, CASES[at % 4])
        yield form, noun
        vowel = form[-1] in "aiuoéáóúæ"
        tail = ARTICLE[gender + ("p" if noun.many else "") + noun.case]
        stem = form.removesuffix("um") if tail == "unum" else form
        yield stem + (tail[1:] if vowel and tail[0] == "i" else tail), noun


LEXEMES = {(line.split("/")[0]): (gender, line.split("/")) for gender, lines in DATA["nouns"].items() for line in lines}
FORMS: dict[str, list[Noun]] = {}
for _gender, _forms in LEXEMES.values():
    for _form, _noun in _bare_forms(_gender, _forms):
        FORMS.setdefault(_form.lower(), []).append(_noun)
# What a noun outside the list tells by its ending.
ENDS = [(re.compile(what), [Noun(kind[0], True, kind[1]) for kind in kinds.split()]) for what, kinds in DATA["ends"]]
SHORT_NOUNS = set(NEAR["short_nouns"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kinds: str, rest: str) -> re.Pattern[str]:
    words = [word for kind in kinds.split() for word in NEAR[kind]]
    return re.compile(rf"(?i)(?<![\w-])(?:{longest_first(words)}){rest}")


# A number: "1.200.000", "1 200 000", "12", "7,5", "3.9".
N = (
    r"(?:[1-9]\d{0,2}(?:[ .]\d{3}){1,6}(?!\d| \d)(?:,\d+)?|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/-])(?<!\d[.,:])(?<!/:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:til|og)\s)"
UNIT = "(?:" + longest_first(UNITS) + r")(?:(?<=[%°‰.])|(?![^\W_]|[²³]|\.[a-záéíóúýþæöð]))"
SIGNS = "(?:" + longest_first(money for money in MONEY if not money[0].isalpha() or money.isupper()) + r"|[Kk]r)"
MONEYS = "(?:" + longest_first(MONEY) + r")(?:(?<=\.)|(?![^\W_]|-\w))"
BIGS = "(?:" + longest_first(BIG) + r")(?:(?<=\.)|(?![^\W_]|/))"
BIG_ALONE = (
    "(?:"
    + longest_first(big for big in BIG if len(big.rstrip(".")) > 1)
    + r"|(?<=\d)[kKþ]|þ\.?(?= ?km)|(?<=\d)þ\.(?=\s?[a-záéíóúýþæöð]))(?:(?<=\.)|(?![^\W_]))"
)
PERS = rf"(?:(?:\.?\s?/\s?|\.?\s(?:pr\.?|per|á)\s)({longest_first(PER)})(?!\w))?"
LOWER = "[a-záéíóúýþæöð]"
UPPER = "[A-ZÁÉÍÓÚÝÞÆÖÐ]"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
FULL_DAY = r"(?:(?:mánu|þriðju|miðviku|fimmtu|föstu|laugar|sunnu)d[aeö]g\w*)"
DAY = "(?:" + longest_first(DAYS) + r")(?!\w)"
ANY_DAY = rf"(?:{DAY}\.?|{FULL_DAY}(?!\w))"
MONTH_STOP = rf"(?:(?<!maí)\.(?=\s*(?:{LOWER}|\d|\()|[,;)]))?"
CLOCK = r"([01]?\d|2[0-4])(?:[.:]([0-5]\d))?"
YEAR = r"(?:,? ?((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
BY_CLOCK = after_word("clock", r"(?:[^\w\n]|\s(?:þann|frá|til|og|kl|milli|um|ca|frá kl)\b){0,4}$")
HOURS_NEAR = after_word("clock", r"[^!?\n]{0,45}$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,40}$")
SCORED = after_word("score", r"(?!\w)")
CODE = re.compile(
    rf"(?i)(?:(?<![\w-])(?:{longest_first(NEAR['code'])})|{rules.LETTER}{{2,}}(?:númer|kóði)(?:ið|inu|inn)?)(?!\w)"
    r"(?:[^\w\n]|\s(?:er|í|á|nr|númer|til|með)\b){0,4}$"
)
# "Kóði á lyklaboxi 3906".
DOOR = re.compile(r"(?i)(?<!\w)\w*kóð(?:i|a|inn|ann) (?:á|að|í|fyrir) [a-záéíóúýþæö ]{2,25}(?:\ber|:)? ?$")
STATE = (
    r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]"
    r"|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
)
SIDE = {"L": "lengd", "B": "breidd", "H": "hæð", "D": "dýpt"}
SHORT_DAYS = {"þr": "þri", "mi": "mið", "fi": "fim", "fö": "fös", "la": "lau", "su": "sun"}
# The letters of a fishing boat: "Bergur VE 44".
BOAT = re.compile(r"[A-ZÁÉÍÓÚÝÞÆÖ]\w+ (?:AK|ÁR|BA|DA|EA|GK|GR|HF|HU|ÍS|KE|KÓ|MB|NK|NS|ÓF|RE|SF|SH|SI|SK|SU|VE|ÞH) $")
NAMED = after_word("label", r"[.:]? ?$")
JOINED_LABEL = re.compile(r"(?i)\w(?:herbergi|stofa|kafli|kafla|skjal|skjali|númer|flokkur|deild|braut|þáttur)[.:]? $")
PRICE = after_word("price", r"[ :]{0,2}$")
FOREIGN = after_word("foreign", r"(?!\w)")
ICELANDIC = re.compile("[þðæöáéíóúý]|.{3}(?:ur|ar|ir|inn|um|andi)$")
SCREEN = after_word("tv", r"(?!\w)")
ROMAN_NEAR = after_word("roman", " $")
RATIO = re.compile(r"(?i)(?:hlutfall\w*|kvarð\w*|mælikvarð\w*|bland\w*|skipt\w*)[^.!?\n]{0,30}$")
RATED = re.compile(r"(?i)(?:einkunn\w*|gef\w*|gaf\w*|fékk|fær|fá|stjörnu\w*|kvarð\w*)[^.!?\n]{0,25}$")
RACE = re.compile(r"(?i)(?:tím\w*|hlaup\w*|hljóp|metið|met|metr\w*|maraþon\w*|sund\w*|synti)(?!\w)[^.!?\n\d]{0,25}$")
VERSION = re.compile(
    r"(?i)(?:útgáf\w*|version|ver|v|ios|android|windows|bluetooth|usb|firmware|build|kafl\w*|lið\w*|grein|gr"
    r"|mynd|tafl\w*|\w+OS|php|python|usb-c|dolby|wifi|atriði|regl\w*)\.? (?:\d+\.\d+[a-h] og )?$"
)
BEFORE_DATE = re.compile(
    rf"(?i)(?<!\w)(?:þann|hinn|dags\.?|fundur|skilafrestur|skil|lokað|frí|dagana|vikuna|tímabil\w*|til|frá"
    rf"|fyrir|eftir|um|og með|{ANY_DAY})[ .:,(]*$"
)
AFTER_DATE = re.compile(rf"(?:(?<!\d)(?:19|20)\d\d|(?<!\w){MONTH}|\d[/.-]\d\d?),? $")
NUMBERED = re.compile(r"(?i)(?:nr\.?|númer|mál|málið) ?$")
NAMES_AHEAD = re.compile(r"[A-ZÁÉÍÓÚÝÞÆÖ][\w.]* ?[-–] ?[A-ZÁÉÍÓÚÝÞÆÖ][\w.]*,? $")
YEAR_AHEAD = re.compile(
    rf"(?i)(?<!\w)(?:ár(?:ið|i|inu|sins|in|anna|unum)|síðan|vorið|haustið|sumarið|veturinn|jól\w*|{MONTH}) $"
)
BETWEEN = re.compile(r"(?i)(?<!\w)milli (?:(?:áranna|kl|kl\.|klukkan|þess) ?)?$")
BIBLE = re.compile(
    r"(?i)(?<!\w)(?:jóh|jóhannes|matt|matteus|mark|markús|lúk|lúkas|róm|rómverjabréfið|kor|mós|mósebók|sálm|sálmur"
    r"|sálmarnir|pét|post|postulasagan|jes|jesaja|orðskv|opb|gal|ef|fil|hebr|jak)\.? ?$"
)
PRESSURE = re.compile(r"(?i)(?:blóðþrýsting\w*|þrýsting\w*|(?<!\w)b\.?þ\.?)[^.!?\n]{0,25}$")
RINGING = re.compile(r"(?i)(?:hring\w*|neyðar\w*|númer\w*|sím\w*)[^!?\n\d]{0,20}(?:(?:1\d\d|1\d00|1717) (?:eða|og) )?$")
# People who are counted with no noun: "42 á sjúkrahúsi", "3 létust". Icelandic counts them in the masculine.
PEOPLE = re.compile(
    rf" (?:(?:{longest_first(NEAR['people_verbs'])}) (?:nú |enn |þá )?)?(?:enn )?"
    rf"(?:{longest_first(NEAR['people'])})(?!\w)"
)
PEOPLE_AHEAD = re.compile(r"(?i)(?<!\w)(?:hinir|þeir|allir|\w+ndust|létust|slösuðust|smituðust|særðust|fórust) $")
FIRST_BOOK = Noun("f", many=False, case="n")
BOOKS = DATA["books"]
STREETS = {"g": ("gata", "götu"), "v": ("vegur", "vegi"), "str": ("stræti", "stræti"), "br": ("braut", "braut")}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "mínus")
    | dict.fromkeys("xX×*·", "sinnum")
    | dict.fromkeys("÷/:", "deilt með")
    | {"+": "plús", "=": "er jafnt og", "≈": "er um það bil", ">": "er stærra en", "<": "er minna en"}
    | {"≥": "er stærra en eða jafnt og", "≤": "er minna en eða jafnt og"}
)
LINKS = r"(?:is|com|nu|org|net|eu|dk|se|no|de|io|info|pdf|docx?|xlsx?|jpg|png|mp[34]|zip|ly)"
QUOTE = "['’´`‘]"
AFTER_WORD = re.compile(r"(?i)(?<!\w)(?:í|úr|frá|með|við|gegn|á|fyrir) $")
COMPARED = re.compile(
    r" (?:hærr|lægr|lengr|styttr|stærr|minna|meir|þyngr|léttar|dýrar|ódýrar|betr|verr|eldr|yngr|síðar|fyrr|seinn[ai]"
    r"|ofar|neðar|norðar|sunnar|austar|vestar|breiðar|hraðar|á undan|á eftir"
    r"|of (?:sein|snemma|stór|lít|mik|lang|stutt))"
)
# Units and sizes that are no words: "kr", "ma".
SHORT_FORMS = {word.lower() for word in (*UNITS, *MONEY, *BIG) if word.lower() not in FORMS}
SHORT_NTH = DATA["short_nouns"]
TIMES = {1: "einu sinni", 2: "tvisvar", 3: "þrisvar"}
# Codes and digits one by one are counted in the masculine.
DIGITS = ["núll", "einn", "tveir", "þrír", "fjórir", *TEENS[5:10]]
# Letters of a page that lost its code table: "međ", "ţrjú".
BROKEN = str.maketrans("đţćĐŢĆ", "ðþæÐÞÆ")


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start()).translate(BROKEN)


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 70].translate(BROKEN)


def starts_line(m: re.Match[str]) -> bool:
    return not before(m).rpartition("\n")[2].strip(" -–•*|")


def is_foreign(m: re.Match[str]) -> bool:
    ahead, follows = before(m)[-26:], after(m)[:26]
    whole = ahead[ahead.find(" ") :] if len(ahead) == 26 else ahead
    return bool(FOREIGN.search(f"{whole} {follows[: follows.rfind(' ')] if len(follows) == 26 else follows}"))


def is_english(m: re.Match[str]) -> bool:
    """Whether the sentence around a place is English: Icelandic pages have many such sentences."""
    ahead = re.split(r"[.!?|]\s|[\"“”„\n]", before(m))[-1][-80:]
    return has_english_words(ahead, re.split(r"[.!?|]\s|[\"“”„\n]", m.string[m.end() : m.end() + 80])[0])


@lru_cache(maxsize=512)
def has_english_words(ahead: str, rest: str) -> bool:
    words = [word.lower() for word in re.findall(r"(?<![\w.@/'’])[^\W\d_]+(?![\w@]*[@.]\w)", f"{ahead} | {rest}")]
    known = sum(word in NEAR["english"] for word in words)
    icelandic = sum(
        word not in NEAR["english"]
        and ((word in STOP and word not in NEAR["both"]) or bool(ICELANDIC.search(word)) or word in FORMS)
        for word in words
    )
    return known > (1 if icelandic or len(words) > 4 else 0) and known > icelandic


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
    whole, _, decimals = re.sub(r"[., ](?=\d{3}(?!\d))", "", written).replace(",", ".").partition(".")
    if len(whole) > 9 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    """The year "2016" is "twenty sixteen", and "2005" is "two thousand five"."""
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    return (
        f"{english(int(year[:2]))} {'hundred' if not tail else f'oh {english(tail)}' if tail < 10 else english(tail)}"
    )


# ---- number words and nouns ----


def chain(parts: list[str]) -> str:
    """The parts of a number with "og" ahead of the last one: "tvö þúsund þrjú hundruð fjörutíu og fimm"."""
    if len(parts) < 2 or " og " in parts[-1]:
        return " ".join(parts)
    return f"{' '.join(parts[:-1])} og {parts[-1]}"


def tail_parts(rest: int, gender: str, case: str) -> list[str]:
    """The parts below a hundred. Only 1 to 4 have gender and case."""
    if not rest:
        return []
    if rest < 5:
        return [SMALL[rest, gender][CASES.index(case)]]
    if rest < 20:
        return [TEENS[rest]]
    return [TENS[rest // 10], *tail_parts(rest % 10, gender, case)]


def in_words(number: int, gender: str = "n", case: str = "n") -> str:
    if not number:
        return "núll"
    parts: list[str] = []
    for size, name in BIG_SIZES:
        count, number = divmod(number, size)
        if count:
            its, forms = LEXEMES[name]
            parts.append(f"{in_words(count, its, case)} {forms[CASES.index(case) + 4 * (not is_one(count))]}")
    thousands, number = divmod(number, 1000)
    if thousands:
        alone = thousands == 1 and not parts and not number
        parts.append("þúsund" if alone else f"{in_words(thousands)} þúsund")
    hundreds, number = divmod(number, 100)
    if hundreds:
        parts.append(f"{TEENS[hundreds]} hundruð" if hundreds > 1 else "eitt hundrað" if parts else "hundrað")
    return chain(parts + tail_parts(number, gender, case))


def year_words(number: int, gender: str = "n", case: str = "n") -> str:
    """The year 1986 is "nítján hundruð áttatíu og sex"."""
    if 1100 <= number < 2000:
        return chain([f"{TEENS[number // 100]} hundruð", *tail_parts(number % 100, gender, case)])
    return in_words(number, gender, case)


def is_one(number: int) -> bool:
    return number % 10 == 1 and number % 100 != 11


def nth_words(number: int, noun: Noun) -> str:
    """An ordinal, in the weak forms of an adjective: "tuttugasti", but "tuttugustu"."""
    return re.sub("ðastu(?!\\w)", "ðustu", re.sub("astu(?!\\w)", "ustu", raw_nth(number, noun))).replace(
        "hundraðustu", "hundruðustu"
    )


def raw_nth(number: int, noun: Noun) -> str:
    rest = number % 100
    head = [in_words(number - rest)] if number > rest else []
    if not rest:
        head, last = ([in_words(number - number % 1000)] if number % 1000 and number > 1000 else []), number % 1000
        stem = "þúsundast" if not last else f"{'' if last == 100 else TEENS[last // 100]}hundraðast"
        return chain([*head, stem + weak(noun)])
    if rest > 20 and rest % 10:
        head.append(NTH[rest // 10 * 10] + weak(noun))
        rest %= 10
    if rest == 2:
        return chain([*head, SECOND["p" if noun.many else noun.gender][CASES.index(noun.case)]])
    return chain([*head, NTH[rest] + weak(noun)])


def weak(noun: Noun) -> str:
    if noun.many:
        return "u"
    if noun.gender == "f":
        return "a" if noun.case == "n" else "u"
    return "i" if noun.gender + noun.case == "mn" else "a"


@lru_cache(maxsize=4096)
def nouns_of(word: str) -> tuple[Noun, ...]:
    """What a word of the list can be. The last part of a long word tells it: "svefnherbergi"."""
    for at in range(len(word)):
        tail = word[at:]
        if at == 1 or (at and len(tail) < 4 and tail not in SHORT_NOUNS):
            continue
        if tail in FORMS:
            return tuple(FORMS[tail])
    return ()


def words_after(text: str) -> list[str]:
    """The next words up to the end of the clause."""
    return re.findall(r" ?([^\W\d_]+(?:-[^\W\d_]+)*\.?)", re.split(r"[^\w .-]|\d|\. ", text)[0])[:4]


def is_head(word: str) -> bool:
    """Whether a measure in front of a word belongs to it: "3 daga ferð", "2 metra hár"."""
    low = word.lower().rstrip(".")
    return low in HEADS["dim"] or (low not in STOP and low not in WORDS and bool(nouns_of(low)))


def agreeing(text: str, *, many: bool, governed: str | None) -> Noun | None:
    """The gender and case that the noun after a number asks for."""
    words = words_after(text)
    if not words or words[0].lower() in STOP or not text.startswith(" ") or words[0].rstrip(".") in UNITS:
        return None
    hints: list[Noun] = []
    for at, word in enumerate(words):
        low = word.lower().rstrip(".")
        if low in STOP:
            break
        found = [noun for noun in nouns_of(low) if noun.many == many]
        # "21 krónur" for "21 króna".
        found = found or ([noun._replace(many=False) for noun in nouns_of(low)] if not many else [])
        if found:
            fit = [noun for noun in found if noun in hints]
            if at and hints and not fit:
                break
            return choose(fit or found, governed, words[at + 1] if at + 1 < len(words) else "")
        if word[0].isupper():
            return None
        if not many:
            continue
        ends = next(kinds for what, kinds in ENDS if what.search(low))
        hints = hints or ends
    return choose(hints, governed, "") if hints else None


def choose(kinds: list[Noun], governed: str | None, follows: str) -> Noun:
    cases = {noun.case: noun for noun in reversed(kinds)}
    if "g" in cases and "a" in cases and follows and is_head(follows):
        return cases["g"]
    if governed and governed in cases:
        return cases[governed]
    # "3 metra" and "3 daga" are objects more often than genitives.
    if "g" in cases and "a" in cases and "n" not in cases:
        return cases["a"]
    return kinds[0]


def object_case(ahead: str) -> str:
    """The case of a further thing in a list, by the verb of its sentence: "blandið 3 dl af hveiti, 1 tsk. ..."."""
    sentence = re.split(r"(?<!\w[a-z]{2})(?<!\d)[.!?]\s|[;:\n]", ahead)[-1]
    words = [word.lower() for word in re.findall(r"[^\W\d_]+", sentence)]
    return next((GOVERNS[word] for word in words if word in GOVERNS and word not in PREPOSITIONS), "n")


def governing(ahead: str, kind: str = "") -> str | None:
    """The case that the words before a place ask for, seen through "rúmlega", "allt að" and the like."""
    ahead = re.sub(r"(?i)(?<!\w)(?:ca|c\.a|cirka|u\.þ\.b|a\.m\.k|m\.a|t\.d)\.? ", "", ahead)
    ahead = re.sub(r"(?i)(?<!\w)(?:(ek)|skv)\. ", lambda m: "ekinn " if m[1] else "samkvæmt ", ahead)
    ahead = re.sub(r"(?<![\w.])([mfe])\. $", lambda m: {"m": "með ", "f": "fyrir ", "e": "eftir "}[m[1]], ahead)
    clause = re.split(r"[.!?;:|„“\"](?:\s|$)|,\s|[(\n]", ahead)[-1].rstrip()
    if kind == "size" and not clause and ahead.endswith(", "):
        return object_case(ahead)
    words = [word.lower() for word in re.findall(r"[^\W\d_]+\.?", clause)[-5:]]
    if re.search(r"[\d%]$", clause):
        return None
    while words:
        word = words.pop()
        last = words[-1] if words else ""
        if word in {"um", "yfir", "undir", "allt"} and last in OUTER:
            continue
        # "25% af skóm og 50% af vörum": both shares stand in one case.
        if word in {"og", "eða"} and kind == "share" and (shares := re.findall(rf"(?:([^\W\d_]+) )?{N} ?%", ahead)):
            return GOVERNS.get(shares[-1].lower(), "n") if shares[-1] not in {"í", "á"} else "d"
        # "Af smjöri og 2 dl" begins the next line of a recipe.
        if word in {"og", "eða"} and kind != "size":
            return next((GOVERNS[w] for w in reversed(words) if w in GOVERNS), "n")
        if word in {"og", "eða"}:
            return object_case(ahead)
        if word == "um" and kind and last in {"er", "eru", "var", "voru", "verður"}:
            return "n"
        if word in {"í", "á"}:
            # "Vindur fór þar í 38 m/s".
            if last in {"þar", "þá", "síðan", "svo", "jafnvel", "mest", "hæst"} and words[-2:-1]:
                last = words[-2]
            if word == "á" and last == "milli":
                return "g"
            if kind == "money" or last in TOWARDS or (word == "á" and last in OWNERS):
                return "a"
            return "a" if word == "í" and kind == "time" else "d"
        if word == "fyrir":
            return "d" if kind == "time" else "a"
        if word == "að" and last == "allt" and kind == "share":
            return "a"
        # "Þau eru með" has an object, and "þar af 3" is no "af".
        if (word == "með" and last in HAVING) or (word == "af" and last == "þar"):
            return "a" if word == "með" else "n"
        if word in GOVERNS:
            return GOVERNS[word]
        # A verb in the singular ahead of several has them as its object: "sektaði 4 ökumenn".
        if re.search("[^\\W\\d_]{2}aði$", word) and not kind:
            return "a"
        # "Lóð 850 fm", "B 100 cm": the name of a measure, with nothing before it.
        if (
            kind
            and not words
            and (len(word) == 1 or any(noun.case == "n" and not noun.many for noun in nouns_of(word)))
        ):
            return "n"
        if word not in THROUGH:
            return None
    return "n"


def kind_of(unit: str) -> str:
    if unit in {"klukkustund", "mínúta", "sekúnda", "mánuður", "vika", "dagur", "ár"}:
        return "time"
    return "share" if unit == "prósent" else "size"


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_cut(first: str, last: str) -> bool:
    """Whether the first number leaves its size out: "3-400", "10-15.000"."""
    end = int(split_number(last)[0])
    size = next((size for size in (1000, 100) if end and end % size == 0), 0)
    return first.isdigit() and int(first) < 100 and 0 < int(first) * size < end


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIG_ALONE})", text))


def is_amount(m: re.Match[str]) -> bool:
    """Whether "800-1000" counts something and is no telephone."""
    follows = after(m)
    noun = follows.startswith(" manns") or agreeing(follows, many=True, governed=None)
    return bool(re.search(r"-\d+00$", m[0]) and noun)


def is_followed(text: str) -> bool:
    """Whether a noun or its adjective stands right after a number."""
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


def is_label(ahead: str) -> bool:
    return bool(NAMED.search(ahead) or JOINED_LABEL.search(ahead))


def split_number(written: str) -> tuple[str, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", digits):
        digits = digits.replace(",", "")
    # "200,000" has the comma of English.
    digits = re.sub(r"^([1-9]\d{0,2}),000$", r"\g<1>000", digits)
    whole, _, decimals = digits.replace(".", ",").partition(",")
    return whole, decimals


def spelled(digits: str) -> str:
    return " ".join(DIGITS[int(digit)] for digit in digits if digit.isdigit())


def number_words(written: str, gender: str = "m", case: str = "n") -> str:
    whole, decimals = split_number(written)
    if (whole[0] == "0" and len(whole) > 1) or len(whole) > 15:
        return spelled(whole + decimals)
    said = year_words(int(whole), gender, case) if re.fullmatch(r"1[1-9]\d\d", written) else ""
    said = said or in_words(int(whole), gender, case)
    if not decimals or (decimals == "00" and len(whole) > 2):
        return said
    short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
    return f"{said} komma {in_words(int(decimals), gender, case) if short else spelled(decimals)}"


def is_single(written: str) -> bool:
    whole, decimals = split_number(written)
    return not decimals and is_one(int(whole))


def groups(written: str) -> str:
    """The digits of a telephone or a code one by one, in the writer's groups."""
    parts = re.findall(r"\d+", written)
    if len(parts) == 1 and len(digits := parts[0]) > 4:
        # Icelandic telephones have three and four digits, and a person six and four.
        cut = {7: 3, 10: 6}.get(len(digits), 0)
        parts = [digits[:cut], digits[cut:]] if cut else [digits[at : at + 3] for at in range(0, len(digits), 3)]
    return ", ".join(spelled(part) for part in parts)


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield (
            r"(?<!\w)(January|February|March|May|June|July|August|October|December) (\d\d?), ((?:19|20)\d\d)" + END,
            lambda m: f"{m[1]} {english(int(m[2]), nth=True)}, {english_year(m[3])}" if is_date(m[2]) else None,
        )
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._dates()
        yield from self._laws()
        yield from self._ordinals()
        yield from self._times()
        yield from self._shares()
        yield from self._money_steps()
        yield from self._joined_words()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "nr. 5" ends no sentence."""
        out: list[Found] = []
        for found in super().joined(text, places):
            place = found
            touching = bool(out) and out[-1].end == place.start
            ahead = "" if touching else text[max(0, place.start - 2) : place.start]
            if re.search(r"[^\W\d_]\.$", ahead) and place.said[:1].isalpha():
                place = place._replace(said=f" {place.said}")
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1:] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        """Links, files and names with digits in them."""
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#(?!\d+(?!\w))\w*[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?![\w])(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "tuttugu og fjögur sjö"
        yield r"<3+(?!\d)|(?<=\s)8-?\)(?=\s|$)|(?<!\w)og/eða(?!\w)|(?<!\S)[:;]-?0\)", lambda m: m[0]
        # "Wilson, WY 83014" is in America.
        yield rf"(?<=, )({STATE}) (\d{{5}})(?![\w-]|[.,]\d)", lambda m: f"{m[1]} {spelled(m[2])}"
        # "SKATM-2010-21-14".
        yield (
            rf"(?<![\w.,/-])({UPPER}{{2,}})((?:-\d{{1,4}}){{2,}})(?![\w-]|[.,/]\d)",
            lambda m: f"{m[1]} {', '.join(number_words(part, 'n') for part in m[2][1:].split('-'))}",
        )
        yield (
            r"(?<!\w)[LBHD](?: ?[x×] ?[LBHD]){1,2}(?!\w)",
            lambda m: " sinnum ".join(SIDE[side] for side in re.findall("[LBHD]", m[0])),
        )
        # "Kristján 10." and "Elísabet II" are "Kristján tíundi" and "Elísabet önnur".
        yield (
            (
                rf"(?<![\w-])((?:{longest_first(KINGS)})(?: {UPPER}{LOWER}+)?) "
                rf"(?:([IVX]+)(?:\.(?= {LOWER})|(?![\w-]))|(\d\d?)\.)"
            ),
            self._king,
        )

    def _phones(self) -> Iterable[Step]:
        yield r"(?<![\w*#])\*\d+#(?!\w)", lambda m: f"stjarna {spelled(m[0])} kassi"
        yield (
            rf"{START}(?:{longest_first(HELP)}){END}(?! \d)",
            lambda m: HELP[m[0]] if RINGING.search(before(m)) and not is_unit(after(m)) else None,
        )
        # The help lines of other countries are said so only where somebody calls them.
        yield (
            r"(?i)(?<!\w)(hring\w* (?:[^\W\d]+ ){0,3})(110|911|999)(?=[.!?,]|$| (?:ef|núna|strax|og|eða)\b)",
            lambda m: m[1] + spelled(m[2]),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?<!\d )\(?(?:\+|00(?=[1-9]))\s?(\d{1,3})\)?[ -]?"
                r"((?:\(0\))?[ -]?\d(?:[ -]?\d){3,13})(?!\w)"
            ),
            lambda m: (
                f"{'plús' if '+' in m[0] else 'núll núll'} {spelled(m[1])}, {groups(m[2].replace('(0)', ''))}"
                if len(re.sub(r"\D", "", m[0])) > 5
                else None
            ),
        )
        yield (
            START + rf"([4-8]\d\d)([ .-]?)(\d{{4}})(?:{END}|(?={UPPER}{LOWER}))(?! ?\d)",
            lambda m: (
                None
                if is_unit(after(m))
                # "800-1000 orð".
                or (m[2] == "-" and is_amount(m))
                or (m[2] == "-" and re.search(r"(?i)nr\.? ?$|númer $", before(m)))
                else groups(m[0])
            ),
        )
        yield START + r"[4-8]\d\d[ -]\d\d[ -]?\d\d" + END, lambda m: None if is_amount(m) else groups(m[0])
        yield (
            START + r"[4-8] \d{3} \d{3}" + END,
            lambda m: groups(m[0].replace(" ", "")) if re.search(r"(?i)sím|hring|neyðar|gsm", before(m)) else None,
        )
        yield (
            START + r"\d{6}[- ]?\d{4}" + END,
            lambda m: groups(m[0]) if is_date(m[0][:2], m[0][2:4]) or CODE.search(before(m)) else None,
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + groups(m[2])
        yield (
            START + r"\d+(?:[ -]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                groups(m[0])
                if (near := CODE.search(before(m)))
                and (len(m[0]) > 4 or re.match(r"(?i)pin|kóð|\w*kóð|kt|lykil", near[0]))
                and not is_unit(after(m))
                and not re.match(rf"\.? ?{MONTH}", after(m))
                else None
            ),
        )
        yield START + r"(?!(?:19|20)\d\d)\d{4}" + END, lambda m: groups(m[0]) if DOOR.search(before(m)) else None
        yield r"(?<!\w)([Kk])t\.?:?(?= ?\d{6})", lambda m: f"{m[1]}ennitala"
        yield (
            rf"(?<![\w-])({longest_first(DATA['winds'])})(?=-átt|,? ?\d+(?:{DASH}\d+)? ?m/s)(-átt)?",
            lambda m: DATA["winds"][m[1]] + ("átt" if m[2] else ""),
        )
        yield r"(?<!\w)(X)-?(977)(?!\w)", lambda m: f"{m[1]} {spelled(m[2])}"
        # "101 Reykjavík" is "hundrað og einn".
        yield (
            rf"{START}(?:(?<=IS-)|(?<=ÍS-)|)([1-9]\d\d)(?= (?:{longest_first(DATA['city'])})(?!\w))",
            lambda m: in_words(int(m[1]), "m"),
        )

    def _english(self) -> Iterable[Step]:
        def dated(day: str, month: str, year: str | None) -> str | None:
            name = ENGLISH["months"][MONTHS_ENGLISH[month.lower()] - 1]
            said = f"{name} {english(int(day), nth=True)}" + (f", {english_year(year)}" if year else "")
            return said if is_date(day) else None

        def clock(m: re.Match[str]) -> str:
            minutes = "" if m[2] in {None, "00"} else f" {'oh ' if m[2][0] == '0' else ''}{english(int(m[2]))}"
            return english(int(m[1])) + minutes + (f" {m[3].upper()}" if m[3] else "")

        year = r"(?:,? ?(1[5-9]\d\d|20\d\d)(?!\d|[.,:]\d))?"
        month = "(?i:" + longest_first(MONTHS_ENGLISH) + r")(?!\w)"

        yield rf"(?<!\w)({month})\.? (\d\d?)(?:st|nd|rd|th)?(?!\d){year}", lambda m: dated(m[2], m[1], m[3])
        yield START + rf"(\d\d?)(?:st|nd|rd|th|\.)? (?:of )?({month})\.?{year}", lambda m: dated(m[1], m[2], m[3])
        yield START + r"(\d\d?)(?::([0-5]\d))?(?: ?([AaPp][Mm])(?!\w)|(?<=:\d\d)" + END + ")", clock
        amount = rf"(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|{N})"
        yield r"(?<!\w)#(?=\d)", lambda _: "number "
        yield r"(?<![\w.,/])([A-Za-z]+)-?(\d{1,3})(?!\w|[.,]\d)", lambda m: f"{m[1]} {english(int(m[2]))}"
        yield START + r"(\d{1,4})(?i:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield START + r"((?:1[5-9]|20)\d\d)" + END, lambda m: english_year(m[1])
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?{amount}(?: (million|billion|thousand))?" + END,
            lambda m: " ".join(filter(None, [english_number(m[2]), m[3], ENGLISH["money"][m[1]]])),
        )
        unit = longest_first(ENGLISH["units"])
        yield (
            rf"{START}{amount}(?:{DASH}{amount})?(?:\s?({unit})(?!\w))?(?!\w|[/.,:]\d| ?kr|\.? ?{MONTH})",
            lambda m: (
                english_number(m[1])
                + (f" to {english_number(m[2])}" if m[2] else "")
                + (f" {ENGLISH['units'][m[3]]}" if m[3] else "")
            ),
        )

    # ---- dates ----

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"(?i)(?<![\w-])({DAY})\.?({DASH}|/| og )({DAY})(?:\.(?=\s+[a-záéíóúýþæöð\d(]|\s?[,;:)/]))?",
            self._two_weekdays,
        )
        yield (
            rf"(?<![\w-])({longest_first(SHORT_DAYS)})\.? (?=\d\d?\. ?{MONTH})",
            lambda m: f"{self._day(SHORT_DAYS[m[1]], self._weekday_case(m))} ",
        )
        # "Hittumst á lau", "vaktir mán, mið og fös".
        yield (
            rf"(?i)(?<![\w.-])(?<!kr/)(?<!kr\./)({DAY})(?:\.(?=\s*(?:$|[^\W_]|[,;:)])))?(?![\w-])",
            self._weekday,
        )
        yield (
            (
                rf"(?i)(?<![\w-])(?<!kr/)(?<!kr\./)({DAY})(?:\.(?=\s*(?:\d|kl|og|til|{MONTH}|[-–,;:)]))"
                r"|(?=\s(?:kl|\d\d?(?:[./:-]|\s?[-–])|lokað|opið))|(?=:)"
                r"|(?<=lokað (?:sun|lau|mán|þri|mið|fim|fös))(?:\.(?=\s*$))?(?!\w))"
            ),
            lambda m: (
                None
                if is_foreign(m) or (m[1].lower() == "sun" and m[0] == "Sun")
                else self._day(m[1], self._weekday_case(m)) + self._stop(m)
            ),
        )
        yield (
            rf"(?i)(?<![\w-])({MONTH})\.?{DASH}({MONTH})(?:\.(?= [a-záéíóúýþæöð\d]|[,;)]))?",
            lambda m: f"{self._month(m[1])} til {self._month(m[2])}",
        )
        # "2024-05-31", "20240531", "31.5.2024", "31/5-24".
        yield (
            START + r"((?:19|20)\d\d)(?:([-/.])(\d\d?)\2(\d\d?)|(\d\d)(\d\d))(?=T\d|" + END + ")",
            lambda m: self._date(m, m[4] or m[6], m[3] or m[5], m[1]),
        )
        yield (
            START + r"(\d\d)(\d\d)((?:19|20)\d\d)" + END,
            lambda m: self._date(m, m[1], m[2], m[3]) if not CODE.search(before(m)) else None,
        )
        yield (
            START
            + rf"(\d\d?)\.?(?:[/.](\d\d?)\.?)?(?:[/.-]\d{{2,4}})?{DASH}"
            + r"(\d\d?)([/.]) ?(\d\d?)\.?(?:(?:\4|-| )(\d{4}|\d\d))?"
            + END,
            self._date_range,
        )
        yield (
            rf"(?:{START}|(?<={LOWER}{{3}}))" + r"(\d\d?)([/.-]) ?(\d\d?)(?:\2 ?)((?:19|20)\d\d)(?!\w|[.,-]\d)",
            lambda m: self._date(m, m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END,
            lambda m: None if m[2] == "." and VERSION.search(before(m)) else self._date(m, m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)/(\d\d?)(?: ?- ?|, | )((?:19|20)\d\d|(?<=-)\d\d)" + END,
            lambda m: self._date(m, m[1], m[2], m[3]),
        )
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield (
            START + r"0([1-9])/(20\d\d)" + END,
            lambda m: f"{self.language.months[int(m[1]) - 1]} {year_words(int(m[2]))}",
        )
        yield r"(?<!\w)(alla|virka|nokkra) d\.", lambda m: f"{m[1]} daga{self._stop(m)}"
        yield (
            START + r"(\d\d?)\. ?(\d\d?)(?:\.(?=\s*[a-záéíóúýþæöð]|[,;)]))?" + END,
            lambda m: (
                self._date(m, m[1], m[2])
                if m[2] != "00"
                and not is_unit(after(m))
                and not (is_followed(after(m)) and not re.match(r" kl", after(m)))
                and (
                    re.search(rf"(?i)(?<!\w)(?:þann|hinn|dags\.?|{ANY_DAY}),?:? ?$", before(m))
                    or re.match(r" kl(?!\w)", after(m))
                    or (starts_line(m) and re.fullmatch(r"\.\s*", after(m)))
                    or (
                        (m[0][-1] == "." or after(m)[:1] == ".")
                        and re.search(r"(?i)(?<!\w)(?:til|frá|fyrir|eftir|skil|fundur|og með|laus)[ :]+$", before(m))
                    )
                )
                else None
            ),
        )
        # "Þann 27.12 komum við", "31.12: lokað".
        yield (
            r"(?:(?<![^\n])|(?<=\b[Þþ]ann ))(\d\d?)\.(\d\d?)(?=:(?: |$)| [a-záéíóúýþæö])",
            lambda m: (
                self._date(m, m[1], m[2])
                if (after(m)[:1] == ":" and int(m[1]) > 24) or before(m).endswith("ann ")
                else None
            ),
        )
        nth = r"(?:\.|sti|sta|ði|ða|ji|ja|ti|ta|di|da)?"
        yield (
            START
            + rf"((?:\d\d?\., )*)(\d\d?){nth}(?:{DASH}|( og | eða |, | til |/))(\d\d?){nth} ?({MONTH})"
            + rf"{MONTH_STOP}{YEAR}(?!\w)",
            self._two_days,
        )
        yield (
            START + rf"(\d\d?)\. ?({MONTH})\.?{DASH}(\d\d?)\. ?({MONTH}){MONTH_STOP}{YEAR}(?!\w)",
            lambda m: (
                f"{self._nth_day(m, m[1])} {self._month(m[2])} til "
                f"{nth_words(int(m[3]), Noun('m', many=False, case='g'))} {self._month(m[4])}{self._of(m[5])}"
                if is_date(m[1]) and is_date(m[3])
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<={LOWER}{{3}}))(\d\d?){nth}[ -]?({MONTH}){MONTH_STOP}(?:-(?=\d{{4}}))?{YEAR}(?!\w)",
            lambda m: f"{self._nth_day(m, m[1])} {self._month(m[2])}{self._of(m[3])}" if is_date(m[1]) else None,
        )
        yield (
            rf"(?<![\w-])(?<!\d )(?<!\d\. )({MONTH})\.? (\d\d?)(?!\d)(?:, ?((?:19|20)\d\d))(?!\w|,\d)",
            lambda m: f"{self._nth_day(m, m[2])} {self._month(m[1])}{self._of(m[3])}" if is_date(m[2]) else None,
        )
        yield r"(?<!\w)á mán(?:\.|(?!\w))", lambda m: f"á mánuði{self._stop(m)}"
        yield (
            (
                r"(?<![\w-])((?i:jan|febr?|apr|jún|júl|ágú?|sept?|okt|nóv|des))(?:\.(?=\s*(?:[a-záéíóúýþæöð\d(/]|[,;)]))"
                r"|(?=/| (?:19|20)?\d\d(?!\d)))"
            ),
            lambda m: self._month(m[1]),
        )
        # "Samtökin '78", "árgerð '05".
        yield rf"(?<!\d){QUOTE}(\d\d)(?![\w'’´])(?!\s?(?:mín|sek))", lambda m: number_words(m[1], "n")
        yield (
            r"(?<![\w-])[Qq]([1-4])(?!\w)",
            lambda m: f"{nth_words(int(m[1]), Noun('m', many=False, case=governing(before(m)) or 'n'))} ársfjórðungur",
        )
        yield START + r"((?:1[1-9]|20)\d\d)([-–/])(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years

    def _two_weekdays(self, m: re.Match[str]) -> str:
        """Opening hours are of every week, "mánudaga til föstudaga", and a date is not."""
        first, last = self._day(m[1]), self._day(m[3])
        if m[2] in {"/", " og "}:
            return f"{self._day(m[1], self._weekday_case(m))} og {last}"
        ends = "s" if re.match(r"\s*\d\d?\.", after(m)) else "a"
        return f"{first}{'' if ends == 's' else ends} til {last}{ends}"

    @staticmethod
    def _weekday_case(m: re.Match[str]) -> str:
        """The ending of a day of the week: "til fim. 12. okt." is "til fimmtudagsins tólfta október"."""
        dated = bool(re.match(r"\.?,? \d\d?[./]", after(m)))
        ahead = re.search(r"(?i)(?<!\w)(til|frá|vegna)(?: og með)? $", before(m))
        if not ahead:
            return "deginum" if re.search(r"(?i)(?:frá|til) og með $", before(m)) else ""
        if "og með" in ahead[0] or ahead[1].lower() == "frá":
            return "deginum" if dated else "degi"
        return "dagsins" if dated else "dags"

    def _weekday(self, m: re.Match[str]) -> Said:
        ahead, follows = before(m), after(m)
        low = m[1].lower()
        listed = re.search(rf"(?i)(?<!\w)(?:{DAY})\.?(?:,| og| eða) $", ahead) or re.match(
            rf"(?i)(?:,| og| eða) (?:{DAY})", follows
        )
        near = re.search(rf"(?i)(?<!\w)(?:{longest_first(NEAR['days_before'])}) $", ahead)
        by_day = re.match(r" (?:(?:kvöld|morgun|nótt|eftirmiðd)\w*|kl(?!\w))", follows)
        # "Fór á mið og veiddi" is of the sea.
        if (
            low in {"mið", "lau", "sun"}
            and not listed
            and re.match(r" (?!kl|í |eftir |fyrir |um |\d)", follows)
            and not by_day
        ):
            return None
        if not (low in {"fös", "þri"} or listed or near or by_day) or is_foreign(m) or m[1].isupper():
            return None
        # "500 kr á mán" is a price.
        if low == "mán" and re.search(r"\d[^,!?]{0,14} á $", ahead):
            return None
        if by_day and "kl" not in by_day[0]:
            return self._day(m[1], "dags") + by_day[0].strip(), m.end() + len(by_day[0])
        return self._day(m[1], self._weekday_case(m)) + self._stop(m)

    def _day_case(self, m: re.Match[str]) -> str:
        """The case of a day of the month. Without a word that tells it, it says when, in the accusative."""
        ahead = re.sub(rf"(?i)(?<!\w)(?:{DAY})\.?,? $", "", before(m))
        if day := re.search(rf"(?i)({FULL_DAY})[ ,(]*$", ahead):
            low = day[1].lower()
            return "n" if re.search("dagur(?:inn)?$", low) else "d" if "deg" in low else "g" if "dags" in low else "a"
        if re.search(r"(?i)(?:í dag er|dagsetning er|dagurinn er)(?: \w+)? $", ahead):
            return "n"
        if starts_line(m):
            return "n" if re.match(r"\s*(?:$|\n|[-–:|]|(?:er|var|verður)\b)", after(m)) else "a"
        found = re.search(r"(?i)(?<!\w)(frá|fram að|að|til|með|úr|af|síðan|vegna)(?: og með)? $", ahead)
        if not found or (found[1].lower() == "til" and "og með" in found[0]):
            return "a"
        if "og með" in found[0]:
            return "d"
        return "g" if found[1].lower() in {"til", "vegna"} else "d"

    def _nth_day(self, m: re.Match[str], day: str) -> str:
        return nth_words(int(day), Noun("m", many=False, case=self._day_case(m)))

    def _date(self, m: re.Match[str], day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        return f"{self._nth_day(m, day)} {self.language.months[int(month) - 1]}{self._of(year)}"

    def _two_days(self, m: re.Match[str]) -> str | None:
        more, first, joint, last, month, year = m.groups()
        if not is_date(first) or not is_date(last):
            return None
        said = "".join(f"{self._nth_day(m, day)}, " for day in re.findall(r"\d+", more))
        between = " til " if not joint else " og " if joint == "/" else joint
        case = self._day_case(m)
        if between == " og " or joint:
            end = nth_words(int(last), Noun("m", many=False, case=case if between != " til " else "g"))
        else:
            end = nth_words(int(last), Noun("m", many=False, case="g"))
        return f"{said}{self._nth_day(m, first)}{between}{end} {self._month(month)}{self._of(year)}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if sign == "." and not (year or (month and BEFORE_DATE.search(before(m)))):
            return None
        if not month and not year and (int(day), int(last), int(last_month)) != (int(day), int(day) + 1, 1):
            shaped = BEFORE_DATE.search(before(m)) or int(last_month) > 4
            if not shaped:
                return None
        first = self._date(m, day, month) if month else self._nth_day(m, day)
        end = nth_words(int(last), Noun("m", many=False, case="g"))
        return f"{first} til {end} {self.language.months[int(last_month) - 1]}{self._of(year)}"

    def _slash_date(self, m: re.Match[str]) -> str | None:
        if (
            not is_date(m[1], m[2])
            or re.match(r"[- ]?(?:úrslit|stjörnur|stig|af )", after(m))
            or is_unit(after(m))
            or (not BEFORE_DATE.search(before(m)) and int(m[1]) < int(m[2]) and int(m[2]) in {2, 3, 4, 5, 6, 8, 10})
            or (RATED.search(before(m)) and m[2] in {"5", "6", "10"})
            or is_label(before(m))
        ):
            return None
        return self._date(m, m[1], m[2])

    @staticmethod
    def _years(m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if NUMBERED.search(before(m)):
            return None if sign == "/" else f"{number_words(first, 'n')} {number_words(last, 'n')}"
        if len(last) == 2 and sign != "/" and int(last) <= int(first[2:]):
            return None
        if len(last) == 4 and not re.match(r"1[1-9]|20", last):
            return None
        joint = " " if sign == "/" else " og " if BETWEEN.search(before(m)) else " til "
        return year_words(int(first)) + joint + (year_words(int(last)) if len(last) == 4 else number_words(last, "n"))

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower().rstrip(".")] - 1]

    @staticmethod
    def _day(name: str, ending: str = "") -> str:
        said = DAYS.get(name.lower().rstrip("."), name)
        said = said.removesuffix("dag") + ending if ending else said
        return said.capitalize() if name[0].isupper() else said

    @staticmethod
    def _of(year: str | None) -> str:
        if not year:
            return ""
        return f" {year_words(int(year if len(year) == 4 else ('19' if int(year) > 40 else '20') + year))}"

    # ---- ordinals ----

    def _ordinals(self) -> Iterable[Step]:
        """A number with a point ahead of a small letter: "3. hæð", "5.-7. bekk", "4., 6. og 7. bekk"."""
        yield (
            START + rf"((?:\d{{1,3}}(?:\., ?|\.?(?:{DASH}| og | eða |/| til )))*)(\d{{1,4}})\. ?(?=([^\W\d_]+))",
            self._point,
        )
        yield (
            START + rf"(\d{{1,3}})(?:{QUOTE}|-|\.)?(st|ð|t|nd|d|j(?!a)|ast)([iau])(?!\w)",
            lambda m: self._written_nth(int(m[1]), m[3]),
        )
        # "Á 19 öld" without its point.
        yield (
            START + r"([2-9]|[1-9]\d) (?=(öld|öldinni|aldar|bekk|bekkur|bekkjar|hæð)(?!\w))",
            lambda m: f"{nth_words(int(m[1]), self._nth_noun(list(nouns_of(m[2])), self._nth_case(before(m)), ''))} ",
        )
        # "Lau 25.?"
        yield (
            START + r"(\d\d?)\.(?=\s?[?!,)])",
            lambda m: (
                nth_words(int(m[1]), Noun("m", many=False, case="a"))
                if is_date(m[1]) and re.search(rf"(?i)(?<!\w){ANY_DAY} $", before(m))
                else None
            ),
        )
        # "Þann 5." and "4. og 5." with the noun left out.
        yield (
            r"(?:(?<=[Þþ]ann )|(?<=[Hh]inn ))(\d\d?)(\.?)(?=\s*$|[ .!?,;:)](?! ?[\d%]))",
            lambda m: (
                nth_words(int(m[1]), Noun("m", many=False, case="a"))
                + ("." if m[2] and re.match(rf"\s*$|\s+{UPPER}", after(m)) else "")
                if is_date(m[1])
                else None
            ),
        )
        yield (
            START + r"([1-9]|10)\. ?([A-ZÁÉÍÓÚÝÞÆÖ]{1,2})(?=\s*$|[ .,;:)](?!\d))",
            lambda m: (
                f"{nth_words(int(m[1]), Noun('m', many=False, case='na'[bool(AFTER_WORD.search(before(m)))]))} {m[2]}"
                if re.search(r"(?i)(?:bekk\w*|flokk\w*)[^.!?\n]{0,15}$|(?<!\w)(?:í|úr) $", before(m))
                or (m[0][-2:] == f".{m[2]}" and m[2] not in {"A", "B"} and not is_label(before(m)))
                else None
            ),
        )

    @staticmethod
    def _written_nth(number: int, vowel: str) -> str | None:
        if number < 1 or number == 2:
            return None
        noun = {"i": Noun("m", many=False, case="n"), "a": Noun("n", many=False, case="n")}.get(vowel)
        return nth_words(number, noun or Noun("f", many=False, case="d"))

    def _point(self, m: re.Match[str]) -> Said:
        """Whether the point after a number makes an ordinal of it, told by the word behind it."""
        more, last, word = m.groups()
        low, ahead, rest = word.lower(), before(m), m.string[m.end() : m.end() + 60].translate(BROKEN)
        if len(last) > 1 and last[0] == "0":
            return None
        short = re.match(rf"({longest_first(SHORT_NTH)})(?!\w)(\.?)", low + rest[len(word) : len(word) + 1])
        if short and (short[2] or low in {"gr", "mgr", "umf", "tbl"}):
            return self._short_nth(m, SHORT_NTH[short[1]], len(short[0]))
        kinds = [noun for noun in nouns_of(low) if low not in STOP or low == "sinn"]
        if word[0].isupper() and not (kinds and re.search(r"(?i)(?:þann|í|á|frá|til|úr|með) $", ahead)):
            return None
        if (
            not kinds
            and low != "virka"
            and (low in STOP or low in WORDS or f"{low}." in WORDS or low in UNITS or len(low) < 3)
        ):
            return None
        if starts_line(m) and not kinds:
            return None
        if is_label(ahead) and not more and not kinds:
            return None
        # "Í annað skipti" is no place.
        governed = "a" if low.startswith("skipti") else self._nth_case(ahead)
        noun = self._nth_noun(kinds, governed, rest) or Noun("m", many=False, case=governed or "a")
        # "Bls. 12-15 og 3. kafli": the first numbers are pages.
        if more and "." not in more and is_label(ahead):
            pages = re.sub(rf"({DASH})", lambda dash: " til " if dash[0] else "", more)
            pages = re.sub(r"\d+", lambda page: in_words(int(page[0])), pages)
            return f"{pages}{nth_words(int(last), noun)} "
        return f"{self._listed(more, noun)}{nth_words(int(last), noun)} "

    @staticmethod
    def _nth_case(ahead: str) -> str | None:
        """The case ahead of an ordinal. "Í" and "á" mostly say where."""
        ahead = re.sub(r"(?:(?:hin\w*|þess\w*|þei\w*|sinn\w*) )$", "", ahead)
        word = re.search(r"([^\W\d_]+\.?) $", ahead)
        if not word:
            return "n" if not ahead.strip() else None
        low = word[1].lower()
        if low in {"í", "á", "undir", "með", "skv."}:
            return "d"
        if low in {"sjá", "sbr.", "samanber", "fyrir"}:
            return "a"
        case = GOVERNS.get(low)
        return None if case == "n" else case or ""

    @staticmethod
    def _nth_noun(kinds: list[Noun], governed: str | None, rest: str) -> Noun | None:
        """An adjective may stand between: "1. íslenska konan"."""
        if not kinds:
            for word in words_after(f" {rest}")[1:3]:
                if word.lower() in STOP:
                    break
                if kinds := list(nouns_of(word.lower())):
                    break
        if not kinds:
            return None
        single = [noun for noun in kinds if not noun.many] or kinds
        if governed == "":
            governed = "a" if single[0].gender == "f" else None
        return next((noun for noun in single if noun.case == governed), single[0])

    @staticmethod
    def _listed(more: str, noun: Noun) -> str:
        """The numbers ahead of the last one: "4., 6. og", "5.-"."""
        out = ""
        for digits, joint in re.findall(rf"(\d+)\.?(, ?|{DASH}| og | eða |/| til )", more):
            between = " til " if re.fullmatch(DASH, joint) else " og " if joint == "/" else joint.rstrip() + " "
            out += nth_words(int(digits), noun) + between
        return out

    def _short_nth(self, m: re.Match[str], name: str, length: int) -> Said:
        """The "1. mgr. 27. gr." of laws is "fyrsta málsgrein tuttugustu og sjöundu greinar"."""
        gender, forms = LEXEMES[name]
        ahead = before(m)
        inner = re.search(r"(?<!\w)(?:mgr|tl|tölul|málsl|málsgrein|málslið|tölulið|\w-lið)\w*\.?,? $", ahead)
        # "2. gr. og 5. tl." have one case.
        ahead = re.sub(r"(?:\d+\. ?(?:mgr|gr|tl|tölul|málsl)\.?(?:, | og | eða ))+$", "", ahead)
        case = "g" if inner else self._nth_case(ahead)
        noun = Noun(gender, many=False, case=case or "n")
        end = m.end() + length
        # "10. tbl. Eiðfaxa" goes on with a name.
        closes = r"\s*$" if name == "tölublað" else rf"\s*$|\s+{UPPER}"
        ends = m.string[end - 1] == "." and re.match(closes, m.string[end : end + 5])
        said = f"{self._listed(m[1], noun)}{nth_words(int(m[2]), noun)} {forms[CASES.index(noun.case)]}"
        return said + ("." if ends else ""), end

    @staticmethod
    def _king(m: re.Match[str]) -> str | None:
        number = from_roman(m[2]) if m[2] else int(m[3])
        if (m[2] and roman(number) != m[2]) or not number:
            return None
        name = m[1].split()[0]
        gender = KINGS[name]
        case = governing(before(m)) or "n"
        if gender == "m":
            case = "g" if name.endswith("s") and name[:-1] in KINGS else "d" if name.endswith("i") else case
            case = "n" if case in "dg" and name + "i" in KINGS else case
        else:
            case = "g" if name.endswith("ar") else case
        ends = m[3] and not re.match(rf"\s*(?:{LOWER}|[,;:)])", after(m))
        return f"{m[1]} {nth_words(number, Noun(gender, many=False, case=case))}{'.' if ends else ''}"

    # ---- laws, times and shares ----

    def _laws(self) -> Iterable[Step]:
        yield (
            r"(?<=[Nn][Rr]\. )(\d{1,4})/((?:19|20)\d\d)(?!\w)|(?<=[Nn][Rr]\.)(\d{1,4})/((?:19|20)\d\d)(?!\w)",
            lambda m: f"{number_words(m[1] or m[3], 'n')} frá {year_words(int(m[2] or m[4]))}",
        )
        yield r"§ ?(?=\d)", lambda _: "grein "
        yield r"(?<!\w)([1-5])\. ?Mós(?:ebók|\.)?(?= ?\d)", lambda m: f"{nth_words(int(m[1]), FIRST_BOOK)} Mósebók"
        yield rf"(?<!\w)({longest_first(BOOKS)})\.(?= ?\d+[:,.] ?\d)", lambda m: BOOKS[m[1]]
        yield (
            r"(\d{1,3})[:,.] ?(\d{1,3})(?:[-–](\d{1,3}))?(?![^\W_]|[:/-]\d)\.?",
            lambda m: (
                f"{in_words(int(m[1]))} vers {in_words(int(m[2]))}"
                + (f" til {in_words(int(m[3]))}" if m[3] else "")
                + ("." if m[0][-1] == "." and not re.match(r"\s*\)", after(m)) else "")
                if BIBLE.search(before(m))
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            (
                rf"(?<!\w)([Kk])(?:l|lukkan)[.:]{{0,2}} ?{CLOCK}(?:{TO}(?:kl\.? ?)?{CLOCK})?"
                r"(?![\w%]|[.,:]\d| ?(?:kr|prósent)\b)"
            ),
            lambda m: (
                f"{m[1]}lukkan {self._clock(m[2], m[3])}"
                + (f"{self._joint(m, 4)}{self._clock(m[4], m[5])}" if m[4] else "")
            ),
        )
        yield (
            r"(?<!\w)([Kk])l\.? ?([01]\d|2[0-4])([0-5]\d)(?!\w|[.,:]\d)",
            lambda m: f"{m[1]}lukkan {self._clock(m[2], m[3])}",
        )
        yield r"(?<!\w)([Kk])l\.? ?(?=(?:hálf|ca|\d)(?!\w))", lambda m: f"{m[1]}lukkan "
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?)(?!\w|[.,]\d)",
            lambda m: self._lasting(m, ("mínúta", m[1]), ("sekúnda", f"{int(m[2])},{m[3]}")),
        )
        yield (
            r"(?:" + START + r"|(?<=\dT))([01]?\d|2[0-3])([:.])([0-5]\d)\2([0-5]\d)(?!\d)(?:Z|[+]\d\d:?\d\d)?(?!\w)",
            lambda m: (
                (
                    None
                    if m[2] == "." and not RACE.search(before(m))
                    else self._lasting(
                        m, ("klukkustund", m[1]), ("mínúta", str(int(m[3]))), ("sekúnda", str(int(m[4])))
                    )
                )
                if len(m[1]) == 1 or m[2] == "."
                else self._clock(m[1], m[3])
                + (
                    f" og {number_words(m[4], 'f')} {self._form('sekúnda', 'n', one=is_single(m[4]))}"
                    if m[4] != "00"
                    else ""
                )
            ),
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)|(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + r"([01]?\d|2[0-4])(?:([.:])([0-5]\d))?" + TO + r"(?:kl\.? ?)?([01]?\d|2[0-4])(?:([.:])([0-5]\d))?"
            rf"(?![\w%]|[.,:/]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIG_ALONE}))",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d)(?: ?(mín)(?:\.|(?!\w))|(?!\w|[.,:/-]\d))",
            lambda m: (
                self._lasting(m, ("mínúta", m[1]), ("sekúnda", str(int(m[2]))))
                if m[3] or (RACE.search(before(m)) and not BY_CLOCK.search(before(m)) and len(m[1]) == 1)
                else None
            ),
        )
        yield (
            rf"(?:{START}|(?<=\dT))([01]?\d|2[0-4]):([0-5]\d)(-\w+)?(?:(?={UPPER}{LOWER})|(?![^\W_]|[.,:/-]\d))",
            lambda m: None if m[3] or RATIO.search(before(m)) or self._is_result(m) else self._clock(m[1], m[2]),
        )
        yield (
            START + r"([01]?\d|2[0-4])\.([0-5]\d)" + rf"(?![\w%]|[.,:/-]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIG_ALONE}))",
            lambda m: (
                self._clock(m[1], m[2])
                if not VERSION.search(before(m))
                and (
                    (m[1][0] == "0" and len(m[1]) == 2)
                    or (len(m[1]) == 2 and m[2] in {"00", "15", "30", "45"})
                    or BY_CLOCK.search(before(m))
                    or AFTER_DATE.search(before(m))
                    or (HOURS_NEAR.search(before(m)) and not is_followed(after(m)))
                    or re.match(r" (?:í|á) (?:morgun|kvöld|nótt|dag|morgnana|kvöldin|daginn)", after(m))
                )
                else None
            ),
        )

    @staticmethod
    def _is_result(m: re.Match[str]) -> bool:
        """Whether "2:10" is of a game: small numbers next to a word about one, and none about the time."""
        return bool(SCORE.search(before(m))) and int(m[2]) < 10 and not BY_CLOCK.search(before(m)) and m[2][0] != "0"

    @staticmethod
    def _clock(hour: str, minutes: str | None) -> str:
        said = in_words(int(hour))
        if not minutes or minutes == "00":
            return "núll núll núll" if minutes and int(hour) == 0 else said
        return f"{said} {'núll ' if minutes[0] == '0' else ''}{in_words(int(minutes))}"

    @staticmethod
    def _form(name: str, case: str, *, one: bool) -> str:
        return LEXEMES[name][1][CASES.index(case) + 4 * (not one)]

    def _lasting(self, m: re.Match[str], *parts: tuple[str, str]) -> str:
        """A time that was needed: "á 2:58:34" is in the dative."""
        case = "d" if re.search(r"(?<!\w)á $", before(m)) else "n"
        said = [
            f"{number_words(number, 'f', case)} {self._form(name, case, one=is_single(number))}"
            for name, number in parts
        ]
        return f"{', '.join(said[:-1])} og {said[-1]}"

    @staticmethod
    def _joint(m: re.Match[str], last: int) -> str:
        """The word between two ends: what stands there, or "og" after "milli"."""
        written = re.search(r"\s(og|til)\s(?:kl\.? ?)?$", m.string[: m.start(last)][-12:])
        return f" {written[1]} " if written else " og " if BETWEEN.search(before(m)) else " til "

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, last, last_sign, last_minutes = m.groups()
        colon = ":" in {sign, last_sign}
        near = BY_CLOCK.search(before(m)) or HOURS_NEAR.search(before(m))
        if not minutes and not last_minutes:
            hours = re.search(rf"(?i)(?:{ANY_DAY}|opið|opnunartím\w*|virka daga|daglega)[ :,]*(?:frá )?$", before(m))
            fits = hours and not is_followed(after(m))
            return f"{in_words(int(hour))}{self._joint(m, 4)}{in_words(int(last))}" if fits else None
        # "8-16.30": numbers with a fraction have a comma.
        half = last_minutes in {"00", "15", "30", "45"} and int(last) > max(7, int(hour)) and not minutes
        if not colon and not near and not half and not (minutes and last_minutes and re.search("[-–]", m[0])):
            return None
        if colon and not (minutes and last_minutes) and SCORE.search(before(m)):
            return None
        return self._clock(hour, minutes) + self._joint(m, 4) + self._clock(last, last_minutes)

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?!\d)(?:\s?({UNIT}))?(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/])(?:(\d+) ?)?([½¼¾⅓⅔])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: f"{in_words(int(m[1]))} yfir {in_words(int(m[2]))}" if PRESSURE.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d)?) ?/ ?(5|6|10|12|13|20|100)" + END,
            lambda m: (
                f"{number_words(m[1])} af {in_words(int(m[2]))}"
                if RATED.search(before(m)) or re.match(" (?:stjörnu|stig)", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+) ?: ?(\d+(?:[ .]\d{3})*)(?=-\w|(?!\d|[.,:/-]\d|[^\W_]| ?=))(-(?=\w))?",
            lambda m: self._ratio(m[1], m[2], m) + (" " if m[3] else ""),
        )
        yield (
            START + r"\d{1,4}(?:/\d{1,4})+" + END,
            lambda m: " ".join(number_words(part, "n") for part in m[0].split("/")),
        )

    @staticmethod
    def _ratio(one: str, two: str, m: re.Match[str]) -> str:
        first, last = number_words(one, "n"), number_words(two, "n")
        apart = RATIO.search(before(m)) or (one == "1" and not SCORE.search(before(m)) and not m[3])
        return f"{first} á móti {last}" if apart else f"{first} {last}"

    @staticmethod
    def _is_fraction(m: re.Match[str]) -> bool:
        top, bottom = int(m[2]), int(m[3])
        if top >= bottom or bottom not in {2, 3, 4, 5, 6, 8, 10, 12, 16}:
            return False
        if BEFORE_DATE.search(before(m)) and not (m[1] or m[4]) and not re.match(" (?:af|hlut)", after(m)):
            return False
        return (top, bottom) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)} or bool(
            m[4] or re.match(" (?:af|hlut)", after(m))
        )

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int, unit: str | None) -> str:
        """The ½ of "½ tsk" is "hálf teskeið", 1½ "ein og hálf", ¾ "þrír fjórðu úr"."""
        ahead, follows = before(m), after(m)
        name, tail = UNITS[unit] if unit else ("", "")
        governed = governing(ahead, kind_of(name))
        if unit:
            noun = Noun(LEXEMES[name][0], many=False, case=governed or "n")
        else:
            noun = agreeing(follows, many=False, governed=governed) or agreeing(follows, many=True, governed=governed)
            noun = noun or Noun("n", many=False, case="n")
        many = bool(whole) and not is_one(int(whole or 1))
        its = f" {self._form(name, noun.case, one=not many)}{f' {tail}' if tail else ''}" if unit else ""
        said = f"{in_words(int(whole), noun.gender, noun.case)} og " if whole else ""
        case = "n" if whole or unit else governed or "n"
        if bottom == 2:
            return said + DATA["half"][noun.gender][CASES.index(noun.case)] + its
        part = nth_words(bottom, Noun("m", many=top > 1, case=case))
        parts = f"{said}{in_words(top, 'm', case)} {part}"
        if whole or not unit:
            return parts + its
        return f"{parts} úr {self._form(name, 'd', one=True)}"

    # ---- money and measures ----

    def _case_here(self, m: re.Match[str], name: str, kind: str) -> str:
        """The case of a unit written short: what follows may own it, as in "10 km hlaup" and "20% afsláttur"."""
        if COMPARED.match(after(m)):
            return "d"
        words = words_after(after(m)) if after(m)[:1] in " -" else []
        word = words[0].lower().rstrip(".") if words and words[0].islower() else ""
        if name == "prósent":
            owned = any(word.endswith(head) and (word == head or len(head) > 4) for head in HEADS["share"])
        elif not name:
            owned = False
        # "Með 25 mm stöngum", "með 10 cm breiðum borða".
        elif kind == "size" and len(word) > 4 and word.endswith("um") and word not in STOP:
            owned = True
        elif kind == "money" or LEXEMES[name][0] == "n" or name.endswith(("lítri", "skeið")):
            owned = word.startswith(tuple(HEADS["box"])) or word in HEADS["dim"]
        else:
            owned = is_head(word)
        if owned and word:
            return "g"
        if re.search(rf"(?<!\w)(?:með|af|úr|á(?= [\d,]+ ?[mk][ílí])) {N} ?(?:{UNIT})(?: [^\W\d_]+)? og $", before(m)):
            return "d"
        # "Fullvaxinn er hann 20-25 cm á lengd".
        if re.search(r"(?<!\w)(?:er|var) (?:hann|hún|það) $", before(m)) and re.match(r" (?:á|að) ", after(m)):
            return "n"
        # "Á bara 7% eftir".
        if re.search(r"(?<!\w)á (?:bara|aðeins|enn|samt|nú|núna) $", before(m)) and after(m).startswith(" eftir"):
            return "a"
        case = governing(before(m), kind)
        # The wind of a forecast is named, and what else tells nothing is mostly an object.
        return case or ("n" if "m/s" in m[0] else "a")

    def _amount(
        self,
        m: re.Match[str],
        number: str,
        name: str,
        big: str | None,
        first: str | None = None,
        word: str = "",
        last: int = 2,
    ) -> str:
        """One or two numbers and what they count, in the case of the sentence or of a word written in full."""
        kind = "money" if name in MONEY.values() else kind_of(name)
        case = self._case_here(m, name, kind)
        written = (big or word).lower()
        many = bool(first) or not is_single(number)
        if written not in SHORT_FORMS and (kinds := [noun for noun in FORMS.get(written, ()) if noun.many == many]):
            case = choose(kinds, governing(before(m), kind), "").case
        # "1,1 milljarði" is written in the singular.
        elif written not in SHORT_FORMS and big and number == "1,1" and (kinds := FORMS.get(written, ())):
            many, case = False, choose(list(kinds), governing(before(m), kind), "").case
        between = self._joint(m, last) if first else ""
        if big:
            gender, forms = LEXEMES[BIG[big]]
            one = not many
            size = "þúsund" if BIG[big] == "þúsund" else forms[CASES.index(case) + 4 * (not one)]
            its = f" {self._form(name, case if size == 'þúsund' else 'g', one=False)}" if name else ""
            said = f"{number_words(number, gender, case)} {size}{its}"
            if size == "þúsund" and number.isdigit() and not first:
                said = f"{in_words(int(number) * 1000)}{its}"
        else:
            gender = LEXEMES[name][0]
            whole, decimals = split_number(number)
            round_million = not decimals and int(whole) >= 10**6 and int(whole) % 10**6 == 0
            its = self._form(name, "g" if round_million else case, one=is_single(number))
            said = f"{number_words(number, gender, case)} {its}"
        if first and is_cut(first, number):
            return f"{in_words(int(first))}{between}{said}"
        return (f"{number_words(first, gender, case)}{between}" if first else "") + said

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        # "Kr. 290.000-600.000".
        yield (
            rf"(?<![^\W_])({SIGNS})\.?:?\s?({N}){DASH}({N})(?![\w%]|[.,/-]\d|\s?{BIGS})",
            lambda m: self._priced(m, m[3], m[1], None, None, first=m[2]) if m[2] != m[3] else None,
        )
        # "Verð 39,95".
        yield (
            rf"(?<![^\W_])([-–−])?(?<!\d )(?<!\d)({SIGNS})\.?:?\s?({N})(?:,--?|\.-)?{big}{PERS}(?!\d|[^\W\d_])",
            lambda m: self._priced(m, m[3], m[2], m[4], m[5], sign=m[1]),
        )
        yield (
            rf"{START}(?:({N})(?:\s?{MONEYS}(?!\s?og\s))?{TO})?({N})(?:,--?|\.-)?{big}\s?({MONEYS})(?:-(?!\w))?{PERS}",
            lambda m: self._priced(m, m[2], m[4], m[3], m[5], first=m[1]),
        )
        yield (
            rf"{START}(\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:,--?|\.-)(?!\w|\d)",
            lambda m: f"{self._amount(m, m[1], 'króna', None)}",
        )
        yield (
            r"(?<=[\w,.-])\s?(stk|kg|klst|mán|m2|fm)(?:\.|(?!\w))",
            lambda m: f" {PER[m[1]][2:]}" if re.search(r"(?:(?<!\w)kr\.?,?-?|\d,-) ?$", before(m)) else None,
        )
        yield (
            r"(?<![\w./-])[Kk]r(?=[/.,;:!?) ]|$)(?:\.(?=\s?(?:[a-záéíóúýþæöð\d(/]|[,;)])))?",
            lambda m: None if is_foreign(m) else "krónur",
        )

    def _priced(
        self,
        m: re.Match[str],
        number: str,
        money: str,
        big: str | None,
        per: str | None,
        *,
        first: str | None = None,
        sign: str | None = None,
    ) -> str:
        number = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1.\2", number) if money not in {"kr", "kr."} else number
        said = self._amount(m, number, MONEY[money], big, first, money)
        end = f" {PER[per]}" if per else ""
        if m[0].endswith(".") and money.endswith(".") and re.match(rf"\s*$|\s+{UPPER}", after(m)):
            end += "."
        return ("mínus " if sign else "") + said + end

    def _joined_words(self) -> Iterable[Step]:
        """Numbers with an ending or a word grown to them: "3ja", "2ja", "16-liða", "3-faldur"."""
        yield (
            (
                rf"(?:{START}|(?<={LOWER}{{4}}))"
                r"(?:(\d)(?:ja|ra)?(?:\s?[-–]\s?| til | eða ))?([234])(?:ja|ra|gja)(?:[ -]?herb\.?(?!\w))?(?!\w)"
            ),
            lambda m: (
                (f"{in_words(int(m[1]), 'n', 'g')}{' eða ' if 'eða' in m[0] else ' til '}" if m[1] else "")
                + in_words(int(m[2]), "n", "g")
                + (" herbergja" if "herb" in m[0] else "")
            ),
        )
        yield (
            START + rf"({N}) ?tbl\.?(?= [^.\n]{{0,16}}(?:dag|morgn|kvöld|klst|fresti|mat))",
            lambda m: self._amount(m, m[1], "tafla", None),
        )
        yield (
            START + r"([3-9])(?:ja|ra)(?= (?:sinn|skipti|sæti)(?!\w))",
            lambda m: nth_words(int(m[1]), Noun("n", many=False, case="n")),
        )
        yield (
            START + r"(?:(\d+(?:,\d)?)\s?[-–]\s?)?(\d+(?:,\d)?)[ -]stjörnu(?!\w)",
            lambda m: " til ".join(number_words(n, "f", "g") for n in m.groups() if n) + " stjörnu",
        )
        # "3-2-5" of a team.
        yield START + r"\d(?:-\d){2,}" + END, lambda m: " ".join(in_words(int(digit)) for digit in m[0][::2])
        yield r"(?<=\d í )pk(?!\w)\.?", lambda m: f"pakka{self._stop(m)}"
        # "1.stk" is no ordinal.
        yield START + r"(\d{1,4})\.(stk|pk)\.?(?!\w)", lambda m: self._amount(m, m[1], UNITS[m[2]][0], None)
        yield START + r"([123])(?:var|svar|isvar|sinnum)(?!\w)", lambda m: TIMES[int(m[1])]
        yield START + r"([234])m?ur(?!\w)", lambda m: in_words(int(m[1]), "n", "d")
        yield (
            START + r"(\d+)-?(föld|fald)(\w+)",
            lambda m: {"1": "ein", "2": "tvö", "3": "þre", "4": "fjór"}.get(m[1], number_words(m[1])) + m[2] + m[3],
        )
        yield (
            START + rf"(\d+)(?:{DASH}(\d+))?-({LOWER}{{3,}})",
            lambda m: (
                (f"{self._counted(m, m[1], f' {m[3]}')} til " if m[2] else "")
                + f"{self._counted(m, m[2] or m[1], f' {m[3]}')} {m[3]}"
            ),
        )
        yield (
            START + r"([1-9]0)(?:'|’)?s(?!\w)",
            lambda m: {"60": "sixtís", "70": "seventís", "80": "eitís", "90": "næntís"}.get(m[1]),
        )

    def _counted(self, m: re.Match[str], number: str, follows: str) -> str:
        """A number in the form that the noun after it asks for."""
        noun = agreeing(follows, many=not is_single(number), governed=governing(before(m)))
        if noun and not PEOPLE.match(follows):
            return number_words(number, noun.gender, noun.case)
        # "3 af 4" and "af 4".
        only = re.search(r"(?i)(?<!\w)(?<!þar )(?:af|úr|gegn|móti)(?: hverjum)? $", before(m)) and not is_followed(
            follows
        )
        if whole := re.match(r" (?:af|úr)(?: hverjum| þessum)? \d+( .*)?", follows):
            its = agreeing(whole[1] or "", many=True, governed="d")
            gender = its.gender if its else "m" if number == "1" == m[0] or "hverjum" in whole[0] else "n"
            return number_words(number, gender, "d" if re.search(r"(?i)(?<!\w)úr $", before(m)) else "n")
        if PEOPLE_AHEAD.search(before(m)) or PEOPLE.match(follows):
            return number_words(number, "m", "a" if re.search(r"(?<![\w.])(?:fyrir|með|f\.) $", before(m)) else "n")
        if re.search(r"(?i)(?<!\w)vantar $", before(m)) and re.match(r" í (?:\w*bolta|körfu|blak|lið|hóp)", follows):
            return number_words(number, "m", "a")
        # "-1 og 1".
        if re.search(r"(?<!\w)[-−–]\d+ (?:og|til) $", before(m)):
            return number_words(number)
        # "Borð fyrir 4" is for people, and "3 fyrir 2" is not.
        if re.search(r"(?<!\d )(?<![\w.])(?:fyrir|handa|f\.) $", before(m)) and len(number) < 3:
            return number_words(number, "m", "a")
        return number_words(number, "n", "d" if only else "n")

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plús mínus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "um það bil "
        yield (
            START + r"\d+(?:[.,]\d+)?(?: ?[-+*×x:/÷–−] ?\d+(?:[.,]\d+)?)+ ?= ?-?\d+(?:[.,]\d+)?" + END,
            lambda m: re.sub(
                r" ?([-+*×x:/÷–−=]) ?|\d+(?:[.,]\d+)?",
                lambda part: f" {SUMS[part[1]]} " if part[1] else number_words(part[0]),
                re.sub(r"(?<=[:/÷]) ?(\d+)(?![.,]?\d)", lambda by: in_words(int(by[1]), "m", "d"), m[0]),
            ),
        )
        yield (
            (
                r"(?<=[\w)%]) ?([=≥≤≈]) ?(?=[\w(-])|(?<=\d) ?(÷) ?(?=\d)|(?<=\d) ([<>]) (?=\d)"
                r"|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            r"(?<!\w)x ?([2-9])(?= ?(?:á |/ ?|í ))",
            lambda m: TIMES.get(int(m[1])) or f"{in_words(int(m[1]), 'n', 'd')} sinnum",
        )
        yield (
            r"(?<!\w)x ?(\d\d?)(?=[;)]|,(?!\d)|\s*$| (?:og|eða)(?!\w))",
            lambda m: f"sinnum {in_words(int(m[1]), 'm')}" if not re.search(r"[A-Z]\w* $", before(m)) else None,
        )
        yield r"(?<!\w)1xBet", lambda _: "eitt x Bet"
        yield START + r"4x4" + END, lambda _: "fjórum sinnum fjórir"
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d)"
            ),
            self._size,
        )
        yield (
            START + r"(\d+) ?[x×](?= ?[^\W\d_]{1}|[^\w\s]|\s?$)",
            lambda m: TIMES.get(int(m[1])) or f"{in_words(int(m[1]), 'n', 'd')} sinnum",
        )
        yield (
            START + r"([1-3])(?: ?[-–] ?(\d))? (sinni|sinnum)(?!\w)",
            lambda m: (
                f"{TIMES[int(m[1])]} til {TIMES.get(int(m[2]), in_words(int(m[2]), 'n', 'd') + ' sinnum')}"
                if m[2]
                else TIMES[int(m[1])] + ("" if m[1] == "1" else " sinnum")
            ),
        )

    def _size(self, m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        name = UNITS[unit or unit_two or unit_one][0] if unit or unit_two or unit_one else ""
        gender = LEXEMES[name][0] if name else "m"
        said = " sinnum ".join(number_words(number, gender) for number in (one, two, three) if number)
        if re.match(r" ?(?:m|metra) (?:boð|skrið|fjór)", m.string[m.end(3) : m.end(3) + 15]):
            said = f"{number_words(one, 'n', 'd')} sinnum {number_words(two, 'm')}"
        return said + (f" {self._form(name, self._size_case(m, name), one=is_single(three or two))}" if name else "")

    def _size_case(self, m: re.Match[str], name: str) -> str:
        return "g" if self._case_here(m, name, "size") == "g" else "n"

    # ---- letters with numbers, and plain numbers ----

    def _codes(self) -> Iterable[Step]:
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "númer "
        yield (
            r"(?<![\w.])([Ss])[.:] ?(?=\d{3}[ -]?\d{4}(?!\d))",
            lambda m: "Sími " if m[1] == "S" else "síma " if re.search(r"(?i)(?:í|úr) $", before(m)) else "sími ",
        )
        yield r"(?<!\w)([Bb])ls\.? ?(?=\d)", self._page
        yield (
            r"(?<=[^\W\d_.] )s\. ?(?=\d{2,3}(?![\w-]| ?\d))",
            lambda m: "stofu " if m.string[m.start() - 2] == "í" else None,
        )
        yield r"(?<![\w.])e\. ?(?=kl|hád|mat|helgi|framl)", lambda _: "eftir "
        yield (
            r"(?<=[\w.,] )f\. ?(?=kl|\d\d?(?![\d./]))|(?<=[\w.] )f\. (?=[^\W\dA-Z_]{3})",
            lambda m: None if is_foreign(m) else "fyrir ",
        )
        yield r"(?<=[\w.] )m\. (?=[^\W\dA-Z_]{4}|\d)", lambda m: None if is_foreign(m) else "með "
        yield rf"(?i)(?<!\w)(?:pr\.?|per) ({longest_first(PER)})(?!\w)", lambda m: PER.get(m[1])
        # "Hafnarg. 12", "Laugav. 5b".
        yield (
            rf"(?<!\w)({UPPER}{LOWER}{{3,}}(?<![oöó]r))(g|v|str|br)\. ?(?=\d)",
            lambda m: (
                None
                if m[0].lower().strip() in WORDS
                else m[1] + STREETS[m[2]][bool(re.search(r"(?i)(?<!\w)(?:á|að|frá|í|við) $", before(m)))]
            ),
        )
        # "Batchnr. 4412", "málsnr: 7".
        yield (
            r"(?<![\w.-])([^\W\d_]{3,}?)nr(?:\.(?=\s*(?:[a-záéíóúýþæöð\d]|[:,;)]))|(?=:? ?\d))",
            lambda m: None if m[0].lower().rstrip(".") in WORDS else f"{m[1]}númer",
        )
        yield r"(?<![\w.])fl\. ?(?=\d)", lambda m: "flokki " if re.search(r"(?:í|úr) $", before(m)) else "flokkur "
        yield r"(?<![\w.])([Nn])[Rr]\.? ?(?=\d)", lambda m: f"{'Númer' if m[1] == 'N' else 'númer'} "
        yield r"(?<![\w.])([Ff])\. ?(?=(?:1[89]|20)\d\d|\d\d?[./])", self._born
        yield r"(?<![\w.])([Dd])\. ?(?=(?:1[89]|20)\d\d)", self._born
        yield r"(?<!\w)U-?(\d\d)(?= ára)", lambda m: f"U {number_words(m[1], 'n', 'g')}"
        yield START + r"([4-6]) g\.? ?(?=beinsk|sjálfsk|bsk|ssk)", lambda m: f"{number_words(m[1], 'm', 'g')} gíra "
        yield (
            START + r"(\d\d?) ?v\.(?=\s?(?:[,;)]|$|[a-záéíóúýþæö]{2}))",
            lambda m: self._amount(m, m[1], "vika", None) + self._stop(m),
        )
        yield START + r"([248])K(?!\w)", lambda m: f"{in_words(int(m[1]))} K"
        yield r"(?<=[^\W\d_])\+(?![\w+])", lambda _: " plús"
        # "RG316", "ALBA30", "D3-vítamín", "G7-ríkin", "covid-19".
        yield (
            (
                r"(?<![\w.,/])([^\W\d_]+)(?:[-–])?(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Z]{1,3}|[a-z])?"
                r"(?:-(?=[^\W\d_]{2})|(?!\w))(?!,\d|[. ]\d{3}(?!\d)|\s?%)"
            ),
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield START + rf"(\d\d?\.\d\d?)(\.?)(?= {UPPER})", self._section
        yield (
            START + r"(\d+\.\d\d?)" + END,
            lambda m: (
                self._points(m[1])
                if (VERSION.search(before(m)) or re.fullmatch(r"\d\.0", m[1])) and not is_unit(after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+\.\d\d?)([a-h])(?!\w)",
            lambda m: f"{self._points(m[1])} {m[2]}" if VERSION.search(before(m)) else None,
        )
        yield START + r"(\d{1,3}) ?([A-Z])(?![\w²³'’&]|[.-]\w)", self._class
        yield START + r"(\d{1,4})([a-hA-Z])(?![\w²³'’&-])", self._glued_letter
        yield (
            rf"(?<![\w.'’&-])([IVX]{{1,5}})\. (?=({LOWER}{{3,}}))",
            lambda m: (
                f"{nth_words(from_roman(m[1]), found)} "
                if (found := self._nth_noun(list(nouns_of(m[2])), self._nth_case(before(m)), after(m)))
                and roman(from_roman(m[1])) == m[1]
                else None
            ),
        )
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&-]|\.\w)", self._roman

    @staticmethod
    def _born(m: re.Match[str]) -> str:
        """The "f." of "Jón Jónsson (f. 1950)", told by the end of the name."""
        woman = re.search(r"(?:dóttir|dóttur)[ ,(]", before(m)[-40:])
        said = ("fædd" if woman else "fæddur") if m[1] in "fF" else ("dáin" if woman else "dáinn")
        return f"{said.capitalize() if m[1].isupper() else said} "

    @staticmethod
    def _points(version: str) -> str:
        return " punktur ".join(in_words(int(part)) for part in version.split("."))

    @staticmethod
    def _page(m: re.Match[str]) -> str:
        """The page of "á bls. 5" is "blaðsíðu", and "bls. 5" alone "blaðsíða"."""
        said = (
            "blaðsíðu " if (governing(before(m)) or "n") != "n" or re.search(r"(?i)sjá $", before(m)) else "blaðsíða "
        )
        return said.capitalize() if m[1] == "B" else said

    @staticmethod
    def _code(m: re.Match[str]) -> str | None:
        letters, digits, points, last = m.groups()
        if letters + digits in UNITS:
            ahead = re.search(r"\d ?$", before(m))
            return None if ahead or letters == "M" else LEXEMES[UNITS[letters + digits][0]][1][4]
        if letters.lower() in {"kl", "nr", "ca", "kr", "max", "min", "til", "og", "bls", "um"} or letters in MONEY:
            return None
        if letters.islower() and len(letters) > 2 and ICELANDIC.search(letters):
            return None
        is_count = digits[0] != "0" and (len(digits) < 4 or (len(digits) < 6 and digits.endswith("00")))
        # The letters of "A4", "D3" and "CO2" are counted as digits are.
        gender = "m" if len(letters) < 3 and letters.isupper() and len(digits) == 1 else "n"
        said = in_words(int(digits), gender) if is_count else groups(digits)
        if re.fullmatch(r"(?:19|20)\d\d", digits) and len(letters) > 2:
            said = year_words(int(digits))
        if points:
            said += f" punktur {' punktur '.join(in_words(int(part)) for part in points.split('.'))}"
        end = "-" if m[0].endswith("-") else ""
        return f"{letters} {said}{f' {last.upper()}' if last else ''}{end}"

    @staticmethod
    def _class(m: re.Match[str]) -> str | None:
        """The letter of "4G" and "Laugavegur 21 A". A unit stays one, if no street is before it."""
        street = re.search(rf"{UPPER}[\w.]*{LOWER} $", before(m))
        if (street and m[2] < "I") or (" " not in m[0] and m[2] not in UNITS and m[2] != "K"):
            return f"{in_words(int(m[1]), 'n' if street or before(m).endswith('sæti ') else 'm')} {m[2]}"
        return None

    @staticmethod
    def _glued_letter(m: re.Match[str]) -> str | None:
        """The letter of "500e" and "12b". "10m" has a unit."""
        return None if m[2] in UNITS or m[2] in BIG else f"{number_words(m[1], 'n')} {m[2].upper()}"

    @staticmethod
    def _roman(m: re.Match[str]) -> str | None:
        number = from_roman(m[1])
        if roman(number) != m[1] or m[1] in {"XX", "XXX"}:
            return None
        sure = ROMAN_NEAR.search(before(m)) or (len(m[1]) > 1 and re.search(rf"[^\W\d_]{LOWER}+ $", before(m)))
        return in_words(number) if sure else None

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)(?: ?(?:[\"”″]|'')|-?tommu)(?=[ -]?(\w+)?)",
            lambda m: (
                f"{number_words(m[1], 'n', 'g')} tommu"
                if m[0][-1] == "u"
                or (
                    (SCREEN.match(m[2] or "") or SCREEN.search(before(m)))
                    and not re.search(r"(?:^|[\s(])[\"”“„][^\"”“]*$", before(m))
                )
                else None
            ),
        )
        yield (
            rf"{START}({N})(?:\s?({UNIT}))?{TO}({N})(?:\s?({BIG_ALONE}))?(?:\s?({UNIT})(?:{PERS}))?(?!\d|[.,:/]\d)",
            self._range,
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{2,3} ?[GT]B)",
            lambda m: f"{in_words(int(m[1]))}, " if DEVICE.search(before(m)) else None,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{number_words(m[1], 'n')} plús"
        yield (
            rf"(?:(?<![\w/:-])(?<!\d[.,])|(?<=[A-Za-z][/:])|(?<={LOWER}{{3}}-))([-−–+](?=\d))?({N})(?:\s?({BIG_ALONE}))?[\s-]?({UNIT}){PERS}",
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: (
                f"{'plús' if m[1] == '+' else 'mínus'} "
                f"{number_words(m[2], 'n' if re.match(r'(?: til [-+]?[0-9]+)? stig', after(m)) else 'm')}"
            ),
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIG_ALONE})",
            self._sized,
        )
        yield rf"(?:(?<![\w,/])(?<!\d\.)|(?<={LOWER}{{2}}))({N})(?!\d)", self._plain
        yield rf"(?<=[\w%°])\.?\s?[-–—]\s?(?=\d|{MONTH})", self._up_to
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punktur "
        yield r"(?<=[A-Za-z%]) ?/ ?(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"\d+", lambda m: groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else in_words(int(m[0]))

    def _sized(self, m: re.Match[str]) -> str:
        """Thousands and millions with no unit: "2 millj. manna", "35 þús. gestir", "50k"."""
        name = BIG[m[2]]
        gender, forms = LEXEMES[name]
        if name == "þúsund":
            return in_words(int(m[1]) * 1000) if m[1].isdigit() else f"{number_words(m[1], 'n')} þúsund"
        one = is_single(m[1])
        kinds = [noun for noun in FORMS.get(m[2].lower(), ()) if noun.many != one]
        governed = governing(before(m), "size")
        case = choose(kinds, governed, "").case if kinds else governed or "a"
        return f"{number_words(m[1], gender, case)} {forms[CASES.index(case) + 4 * (not one)]}"

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        # "iPhone 5s" and "Laugavegur 21 A" have a letter.
        apart = " " in m[0] and (unit in {"v", "s", "h"} or re.search(rf"{UPPER}[\w.]* $", ahead))
        if len(unit) == 1 and (DEVICE.search(ahead) or (apart and unit in "vshAVW")):
            return None
        if (unit == "s" and len(number) > 2) or (unit == "d." and not number.isdigit()):
            return None
        name, tail = UNITS[unit]
        if unit == "m" and not big and PRICE.search(ahead):
            return self._amount(m, number, "", "millj.")
        # "5 herb." may end its sentence.
        ends = unit.endswith(".") and re.match(rf"\s*$|\s+{UPPER}", follows) and not per
        said = self._amount(m, number, name, big)
        lead = {"+": "plús ", None: ""}.get(sign, "mínus ")
        return f"{lead}{said}{f' {tail}' if tail else ''}{f' {PER[per]}' if per else ''}{'.' if ends else ''}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, own, two, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        # "1 klst. og 42 mín." are two measures.
        if own and UNITS[own] != UNITS.get(unit):
            return None
        written = re.search(r"\s(til|og)\s", m[0])
        # "3-400" leaves its first "hundruð" out.
        if not unit and not big and one.isdigit():
            if is_cut(one, two):
                return f"{in_words(int(one))} til {number_words(two, 'n')}"
            if re.match(" virka daga", follows):
                return f"{in_words(int(one), 'm', 'a')} til {in_words(int(two), 'm', 'a')}"
        if DEVICE.search(ahead) or (written and (written[1] == "og" and not unit)):
            return None
        if unit or big:
            name, tail = UNITS[unit] if unit else ("", "")
            if not unit:
                gender = LEXEMES[BIG[big]][0]
                kinds = [noun for noun in FORMS.get(big.lower(), ()) if noun.many]
                case = choose(kinds, governing(ahead), "").case if kinds else governing(ahead) or "a"
                size = "þúsund" if BIG[big] == "þúsund" else self._form(BIG[big], case, one=False)
                return f"{number_words(one, gender, case)}{self._joint(m, 3)}{number_words(two, gender, case)} {size}"
            said = self._amount(m, two, name, big, one, unit, last=3)
            ends = unit.endswith(".") and re.match(rf"\s*$|\s+{UPPER}", follows) and not per
            return f"{said}{f' {tail}' if tail else ''}{f' {PER[per]}' if per else ''}{'.' if ends else ''}"
        if re.fullmatch(r"\d\d?", one) and re.fullmatch(r"\d\d?", two) and not written:
            noun = is_followed(follows) and re.match(rf" {LOWER}", follows)
            falls = int(one) >= int(two)
            shown = SCORED.match(follows.lstrip(" -")[:12])
            nil = one == "0" and len(two) == 1
            if falls or ((nil or SCORE.search(ahead) or NAMES_AHEAD.search(ahead) or shown) and (not noun or shown)):
                return f"{in_words(int(one))} {in_words(int(two))}"
        if re.fullmatch(r"(?:1[1-9]|20)\d\d", one) and re.fullmatch(r"(?:1[1-9]|20)\d\d", two):
            return year_words(int(one)) + self._joint(m, 3) + year_words(int(two))
        if one.isdigit() and int(one) > max(99, int(split_number(two)[0])):
            return f"{number_words(one, 'n')} {number_words(two, 'n')}"
        return f"{self._counted(m, one, follows)}{self._joint(m, 3)}{self._counted(m, two, follows)}"

    def _plain(self, m: re.Match[str]) -> str | None:
        number, follows, ahead = m[1], after(m), before(m)
        if number.isdigit() and (len(number) > 6 or (number[0] == "0" and len(number) > 1)):
            return groups(number)
        year = re.fullmatch(r"(?:1[1-9]|20)\d\d", number)
        if year and (
            YEAR_AHEAD.search(ahead) or not (words_after(follows) and nouns_of(words_after(follows)[0].lower()))
        ):
            return year_words(int(number))
        if is_label(ahead) and not (is_followed(follows) and nouns_of(words_after(follows)[0].lower())):
            return number_words(number, "n")
        # "Ellefu hundruð" and "2.500" with a name after them: a capital is no noun of the number.
        if re.search(rf"[^\s.!?] {UPPER}[\w-]+ $", ahead) and re.match(rf" {UPPER}", follows):
            return number_words(number, "n")
        if re.fullmatch(r"\d+", number) and re.match(r" manns(?!\w)", follows):
            return number_words(number, "n")
        if split_number(number)[1] and not is_followed(follows):
            return number_words(number)
        if BOAT.search(ahead):
            return number_words(number, "n")
        return self._counted(m, number, follows)

    @staticmethod
    def _up_to(m: re.Match[str]) -> str | None:
        ahead = before(m)
        # "22. febrúar - 15.00 - 17.00".
        if (
            " " in m[0]
            and re.search(rf"(?:{MONTH})(?: \d{{4}})?$", ahead)
            and re.match(r"\d\d?[.:]\d\d(?!\d)", after(m))
        ):
            return ", "
        if " " in m[0] and not re.match(rf"\d\d?(?:[.:/]\d|\.? {MONTH})|{MONTH}", after(m)):
            return None
        if re.match(r"0\d", after(m)) and " " not in m[0]:
            return " "
        if re.search(r"(?:19|20)\d\d$", ahead) and re.match(r"\d\d?[:.]\d", after(m)):
            return None
        if re.search(rf"(?i)(?:\d|\d ?(?:{UNIT})|(?<!\w)(?:{MONTH}))$", ahead):
            return " til "
        return None if " " in m[0] else " "

    @staticmethod
    def _section(m: re.Match[str]) -> str | None:
        """The "8.2." ahead of a paragraph."""
        return f"{Rules._points(m[1])}{m[2]}" if starts_line(m) else None

    # ---- words ----

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])(?!\.\w)",
            lambda m: (
                None
                if (m[0] not in {"%", "°C", "‰"} and is_foreign(m))
                or (m[0] in {"mín.", "sek."} and not re.search(r"(?:\d ?|/ ?|[Íí] )$", before(m)))
                else self._form(UNITS[m[0]][0], "n", one=False)
                + (f" {UNITS[m[0]][1]}" if UNITS[m[0]][1] else "")
                + self._stop(m)
            ),
        )
        yield (
            rf"(?<=[\w.])/({longest_first(per for per in PER if len(per) > 1)})(?!\w)",
            lambda m: f" {PER[m[1]]}" if re.search(r"(?i)(?:kr|krónur|\d ?\w+)\.?$", before(m)) else None,
        )
        yield r"(?i)(?<![\w.])(með|m/|m\. |án|auk|\+|plús|ex|inkl\.?|og) ?v\.?s\.?k(?![\w])\.?", self._with_tax
        yield r"(?<!\w)(m|[Áá]n|v|[MV](?=/ ?[^\W\dA-Z_]{2}))/ ?(?=[^\W\d_])", self._slash_word
        yield (
            rf"(?i)(?<![\w.])(?:{longest_first(DATA['adjectives'])})(?!\w)",
            self._adjective,
        )
        yield r"(?<!\w)([Ff])\. ?[Hh]\. ?(?=(?:félags|hönd|stjórn|eigand|nefnd))", lambda m: f"{m[1]}yrir hönd "
        yield r"(?<!\w)([Ss])t\. ?(?=\d|[SMLX]+(?!\w))", lambda m: f"{'Stærð' if m[1] == 'S' else 'stærð'} "
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?:(?<=\.)(?!\w)|(?![\w@&'’÷]|[-.]\w|/\w\w?(?!\w)))", self._word
        yield rf"(?i)(?<![\w.@/-])(?:{words})(?<=\.)(?={LOWER}{{2}}|\d)", self._word
        yield (
            r"(?<=[\w,.)] )v\. (?=[^\W\d_]{3})",
            lambda m: "vegna " if not is_foreign(m) and not re.search(r"\d $", before(m)) else None,
        )

    @staticmethod
    def _stop(m: re.Match[str]) -> str:
        return "." if m[0][-1] == "." and re.match(rf"\s*$|\s+{UPPER}|\n", after(m)) else ""

    @staticmethod
    def _slash_word(m: re.Match[str]) -> str:
        said = {"m": "með ", "án": "án ", "v": "við "}[m[1].lower()]
        return said.capitalize() if m[1][0].isupper() else said

    def _with_tax(self, m: re.Match[str]) -> str:
        """The tax takes the case of its word: "með vsk." is "með virðisaukaskatti"."""
        word = {"m/": "með", "m. ": "með", "+": "plús", "ex": "án", "inkl": "með", "inkl.": "með"}.get(
            m[1].lower(), m[1]
        )
        tail = {"með": "i", "án": "s", "auk": "s"}.get(word.lower(), "ur")
        word = word.capitalize() if m[1][0].isupper() else word
        return f"{word} virðisaukaskatt{tail}{self._stop(m)}"

    def _adjective(self, m: re.Match[str]) -> str | None:
        """The "sl." of "17. október sl." and "sl. vetur" and the like, in the form of their noun."""
        written = m[0]
        name = next((key for key in DATA["adjectives"] if key == written.lower()), "")
        ahead, follows = before(m), after(m)
        if not name or (name == "sl" and re.search(r"\d $", ahead) and is_followed(follows)):
            return None
        forms = {gender: line.split("/") for gender, line in zip("mfn", DATA["adjectives"][name], strict=True)}
        past = name.startswith("s") and name.replace(".", "") == "sl"
        month = re.search(
            rf"(?i)(?<!\w)(?:{MONTH}|(\w+dag\w*|\w*helgi|\w*vetur|\w*sumar|\w*ári?|\w*viku|vor|haust))\.?,? $",
            ahead,
        )
        words = words_after(re.sub(r"^ \d+\.?", " ", follows).replace("  ", " "))
        kinds = list(nouns_of(words[0].lower())) if words and words[0].lower() not in STOP else []
        if past and month and not kinds:
            noun = Noun("m", many=False, case="a")
            word = (month[1] or "").lower()
            if word and (its := nouns_of(word)):
                noun = next((kind for kind in its if kind.case == governing(ahead[: month.start(1)])), its[0])
            elif re.search(rf"(?i)(?:^| )(?:í|frá)(?: \d+\.)? {MONTH}\.?,? $", ahead):
                noun = Noun("m", many=False, case="d")
            return forms[noun.gender][CASES.index(noun.case) + 4 * noun.many] + self._stop(m)
        if words and words[0].lower().rstrip(".") in {"nóv", "okt", "sept"}:
            kinds = []
        if not kinds:
            # "7,5 í ísl." is a school subject.
            subject = name == "ísl." and re.search(r"(?i)(?<!\w)(?:í|úr) $", ahead)
            return ("íslensku" if subject else forms["m"][1 if past else 0]) + self._stop(m)
        governed = self._nth_case(ahead) or governing(ahead)
        numbered = re.match(r" (\d+)", follows)
        many = [noun for noun in kinds if not numbered or noun.many != is_one(int(numbered[1]))] or kinds
        noun = next((kind for kind in many if kind.case == governed), None)
        noun = noun or next((kind for kind in many if kind.case == ("a" if past else "n")), many[0])
        said = forms[noun.gender][CASES.index(noun.case) + 4 * noun.many]
        return said.capitalize() if written[0].isupper() else said

    def _word(self, m: re.Match[str]) -> str | None:
        written, follows = m[0], after(m)
        low = written.lower()
        name = next((word for word in (written, low) if word in WORDS), "")
        if not name or (is_foreign(m) and low.isalpha()):
            return None
        if low.rstrip(".") in DATA["also_words"] and not (
            low[-1] == "." and re.match(rf",? ?(?:{LOWER}|\d)|[,;)]", follows)
        ):
            return None
        if low.rstrip(".") in {"mín", "sek", "klst", "stk", "tl", "gr"} and low[-1] != ".":
            return None
        # Short forms in capitals are mostly names: "HF", "PS".
        if written.isupper() and len(written) > 1 and written.isalpha() and low not in {"ehf", "hf", "vsk", "ath"}:
            return None
        said = WORDS[name]
        ahead = re.sub(rf"{N} ?% $", "", before(m))
        if said in LEXEMES and (case := governing(ahead)):
            said = LEXEMES[said][1][CASES.index(case)]
        said = self.language.capital(said) if written[0].isupper() and said[:1].islower() else said
        ends = written.endswith(".") and re.match(rf"\s*$|\s+{UPPER}|\n", follows)
        return f"{said}." if ends and (low in ENDERS or not follows.strip()) else said
