"""Finnish: number words in the case of the noun after them, or of the ending written after a colon ("15:een")."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, NOUNS = DATA["units"], DATA["money"], DATA["big"], DATA["nouns"]
PER, PER_AMOUNT, ENGLISH = DATA["per"], DATA["per_amount"], DATA["english"]
MONTHS, SHORT_MONTHS, DAYS = DATA["months"], DATA["short_months"], DATA["days"]
SHORT = {**{key.capitalize(): said.capitalize() for key, said in DATA["short"].items()}, **DATA["short"]}
AGREEING = {**{key.capitalize(): said.capitalize() for key, said in DATA["agreeing"].items()}, **DATA["agreeing"]}
CLOSERS = set(DATA["closers"])
ADVERBS, PARTITIVE, ELATIVE = set(DATA["adverbs"]), tuple(DATA["partitive"]), tuple(DATA["elative"])
GENITIVES, NOMINATIVES = tuple(DATA["genitives"]), set(DATA["nominatives"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind])}){rest}")


LOW, HIGH = "a-zåäöšž", "A-ZÅÄÖŠŽ"
# A number: "12 500", "1.200.000", "200,000", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3})+(?![\d.]\d|\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)|[1-9]\d{0,2}[,.] ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
FREE = r"(?<!\w)(?<![^\s(]/)(?<!\d[.,:])(?<!(?<!\w)[.,])"
LOOSE = FREE + r"(?<!\d[-–—])"
DASH = r"\s?[-–—‑−]\s?"
YEAR = r"(?:1\d{3}|20\d\d)"
DAY = r"(?:0?[1-9]|[12]\d|3[01])"
MONTH_NUMBER = r"(?:0?[1-9]|1[0-2])"
MONTH = rf"(?:{longest_first(MONTHS)})"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³])"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_])"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
# An ending after a colon, as in "2010:n", "5 %:iin" and "15:een".
COLON = (
    r"(?: ?[:’'] ?(?P<ending>(?<=[:’'])(?:h?[aeiouyäö]{1,2}n|[a-zäö]{1,2}n|n|see?n|siin|t?t?[aä]{1,2}|n[aä])"
    r"|(?:n|[aeiouyäö]{2}n|ss[aä]|st[aä]|ll[aä]|lt[aä]|lle|ksi))(?!\w))"
)
NEXT = re.compile(r"\s(?:-?\d+(?:,\d+)?\.?(?:,| ja| tai| tai jopa|–| –| -) ?)*([^\W\d_][^\W\d_]*(?:-[^\W\d_]+)*)")
STREET = re.compile(
    r"(?:tie|katu|kuja|polku|kaari|raitti|ranta|rinne|väylä|puisto|kadun|tien|kadulla|tiellä|aukio|tori|penger|mäki"
    r"|laituri|bulevardi|esplanadi) $"
)
LABEL = after_word("labels", r" ?$")
YEAR_BEFORE = re.compile(
    rf"(?i)(?<!\w)(?:{longest_first(DATA['year_words'])}|{MONTH}\w*|\w+kuu(?:n|ssa|ta|sta|hun)?)[ (]{{1,2}}"
    r"(?:\d{4}(?:, | ja |–|-| – | - |/))*$"
)
PHONE = after_word("phone_words", r"[^\w\n]{0,3}(?:[^\w\n]|\d|\s(?:ja|tai)\b){0,40}$")
CODE = after_word("code_words", r"(?: on)?[^\w\n]{0,4}$")
HELP = after_word("helplines", r"(?: \w+)?[ :]{1,2}$")
CLOCK = after_word("clock_words", r"[: ]{1,2}$")
CLOCK_NEAR = after_word("clock_words", r"(?!\w)[^.!?\n]{0,25}$")
SCORE = after_word("score_words", r"(?!\w)[^.!?\n]{0,60}$")
SCORE_AFTER = after_word("score_words", r"(?!\w)")
RATIO = re.compile(r"(?i)(?:mittakaava|suhde|suhtee)\w* $")
BIBLE = DATA["bible"]
PARTICIPLE = re.compile(r" (?:\w+(?:tt?ua|tt?yä|[nl]utta|[nl]yttä)|olleesta) ")
CHANGED = after_word("changed", r"(?: (?:noin|vain|jopa|yli))? $")
SECTION = re.compile(r"(?i)(?<!\w)(?:propositio|lemma|lause|määritelmä|luvu|luku|kohda|kohta)\w* $")
SIZE_BEFORE = re.compile(r"(?i)(?:[(\[]|(?<!\w)(?:leveys|pituus|korkeus|paksuus|syvyys|halkaisija|mitat|koko) )$")
MONTH_BEFORE = after_word("month_words", r":? $")
DAYS_BEFORE = re.compile(r"(?i)(?<!\w)(?:loma\w*|ajalla|aikana|välillä|voimassa|avoinna|auki|suljettu|leiri|kurssi) $")
PARTITIVE_AHEAD = after_word("partitive_words", r"(?: (?:noin|yli|jopa|vain|ainakin|vähintään|myös))? $")
# "1.4. tilanteen mukaan", "1.4. päivätty".
DATED = re.compile(
    r" (?:(?P<gen>tilanteen|tilannetta|kokouk|istunno)|(?P<ess>tilantees|päivät[ty]|pidet[ty]|allekirjoitet))"
)
MEASURED = re.compile(rf" -?(?=([^\W\d_]+))(?:{'|'.join(DATA['measured'])})")
# "kolme neljästä suomalaisesta": a number word is not the noun of the number ahead of it.
SMALL = set(DATA["small"])
COUNTED = tuple(DATA["counted"])
SENTENCE = re.compile(rf"[\"”»’)\]]*\s*(?:$|\n|\s[-–—„\"«”]?\s?[{HIGH}])")
PLACE = re.compile(r" ?[^\W\d]\w*(?:ssa|ssä|lla|llä|sta|stä|lta|ltä|lle|oon|aan|iin)(?!\w)")
WEEKDAY = rf"(?:{longest_first(DAYS)})"
LONG_DAY = re.compile(
    r"(?i)(?<!\w)(?:maanan|tiis|torst|perjan|lauan|sunnun|keskivii)(?:tai|kko|ko)"
    r"(?:(?P<gen>n)|(?P<ela>sta)|(?P<ill>hin|in|on)),? $"
)
# "klo 18" needs no such word: "juoksi ajan 27.12" is no date.
DATE_NEAR = re.compile(
    r"(?i)(?<!\w)(?:nähdään|nähää|nähään|tavataan|tule|tulkaa|tullaan|voimassa|viimeistään|ennen|eräpäivä|pvm|bileet"
    r"|juhlat|synttärit|juhlitaan|synttäreitä|kokous|loma|suljettu|avoinna|auki|alkaa|päättyy|palaan"
    r"|toimitus)[: ]{1,2}$"
)
# What stands after a date or a time of the day and the case it asks for.
AFTER_CASES = {
    "ill": r"(?:asti|saakka|mennessä)",
    "ela": r"(?:alkaen|lähtien|lukien|eteenpäin)",
    "gen": r"(?:jälkeen|aikana|aikaan|aikoihin|välisenä|välillä|maissa|tienoilla|tietämillä|paikkeilla|kieppeillä)",
}
AFTER_CASE = re.compile("|".join(rf"(?P<{case}> {words}(?!\w))" for case, words in AFTER_CASES.items()))
BEFORE = re.compile(r"(?i)(?<!\w)ennen (?:(?:klo|kello|\w+tai\w*|keskiviikko\w*),? ){0,2}$")
FILES = "pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"
SITES = "com|org|net|fi|se|ee|eu|info|tv|edu|gov|biz|io|me|de|online|shop|blog"
# An ending on the weak stem and one on the strong stem.
WEAK = {"gen": "n", "tra": "ksi", "ine": "ssa", "ela": "sta", "ade": "lla", "abl": "lta", "all": "lle"}
# Unicode's tables of number words, one for each case, and what reads them.
TABLES = {
    "gen": "genitive",
    "par": "partitive",
    "ess": "essive",
    "tra": "translative",
    "ine": "inessive",
    "ela": "elative",
    "ill": "illative",
    "ade": "adessive",
    "abl": "ablative",
    "all": "allative",
}
COUNT: list[Callable[[int, str], str]] = []
# Nominative, weak stem, partitive, strong stem.
SIZES = {
    1000: ("tuhat", "tuhanne", "tuhatta", "tuhante"),
    10**6: ("miljoona", "miljoona", "miljoonaa", "miljoona"),
    10**9: ("miljardi", "miljardi", "miljardia", "miljardi"),
    10**12: ("biljoona", "biljoona", "biljoonaa", "biljoona"),
}
HALF = ("puoli", "puole", "puolta", "puole")
ROMAN_SIGNS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
TIMES = ("h", "min", "s", "vrk", "pv", "kk", "vko", "vk", "v")
SIGNS = {"+": "plus ", "±": "plus miinus "}
SUMS = {
    "+": "plus",
    "-": "miinus",
    "−": "miinus",
    "–": "miinus",
    "=": "on yhtä kuin",
    ":": "jaettuna",
    "/": "jaettuna",
    "÷": "jaettuna",
    "x": "kertaa",
    "×": "kertaa",
    "*": "kertaa",
}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
ENDINGS = re.compile(
    r"(?P<ine>ss[aä])|(?P<ela>st[aä])|(?P<ade>ll[aä])|(?P<abl>lt[aä])|(?P<all>lle)|(?P<tra>ksi)|(?P<ess>n[aä])"
    r"|(?P<gen>i?n)|(?P<par>t?t?[aä]{1,2})|(?P<ill>(?:[aeiouyäö]{1,2}|h[aeiouyäö]|see|sii|hi|tee|tuhantee)n)"
)
NTH_ENDINGS = re.compile(
    r"(?P<nom>s|[aä]?s|nen|es)|(?P<gen>nnen|sen)|(?P<ess>nten[aä]|sen[aä])|(?P<tra>nneksi|seksi)|(?P<ine>nness[aä]|sess[aä])"
    r"|(?P<ela>nnest[aä]|sest[aä])|(?P<ill>nteen|seen)|(?P<ade>nnell[aä]|sell[aä])|(?P<abl>nnelt[aä]|selt[aä])"
    r"|(?P<all>nnelle|selle)"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_front(word: str) -> bool:
    """Whether the endings of a word have "ä": no "a", "o" or "u" after its last "ä", "ö" or "y"."""
    return not re.search("[aou][^äöy]*$", word)


def inflect(forms: tuple[str, str, str, str], case: str) -> str:
    """A word in a case, from its nominative, weak stem, partitive and strong stem."""
    nominative, weak, partitive, strong = forms
    if case == "nom":
        return nominative
    if case == "par":
        return partitive
    if case == "ill":
        return strong + ("seen" if strong.endswith("ee") else strong[-1] + "n")
    said = strong + "na" if case == "ess" else weak + WEAK[case]
    # The stem of "neliömetri" ends in "metri", and "e" and "i" alone take "ä".
    front = partitive[-1] == "ä"
    return said[:-1] + "ä" if front and said[-1] == "a" else said


def noun(name: str, case: str) -> str:
    """A unit in a case. "kilometri tunnissa" changes its first word, "kansainvälinen yksikkö" both."""
    if " " in name:
        first, rest = name.split(" ", 1)
        if first in ("kansainvälinen", "Ruotsin", "Norjan", "Tanskan", "Sveitsin"):
            return f"{adjective(first, case) if first[0] == 'k' else first} {noun(rest, case)}"
        return f"{noun(first, case)} {rest}"
    ending = next((known for known in sorted(NOUNS, key=len, reverse=True) if name.endswith(known)), None)
    if ending:
        genitive, partitive, illative = (name[: -len(ending)] + form for form in NOUNS[ending])
        if case == "ill":
            return illative
        strong = illative.removesuffix("seen") if illative.endswith("eeseen") else illative[:-2]
        return inflect((name, genitive[:-1], partitive, strong), case)
    return inflect((name, name, name + ("ä" if is_front(name) else "a"), name), case)


def adjective(name: str, case: str, plural: bool = False) -> str:
    """An adjective of a short form in a case: "niin sanotussa", "kyseisen", "edellä mainitut"."""
    head, _, last = name.rpartition(" ")
    if last.endswith("nen"):
        base = last[:-3]
        a = "ä" if is_front(base) else "a"
        one = (last, base + "se", base + "st" + a, base + "se")
        many = (base + "set", base + "si", base + "si" + a, base + "si")
        genitive = base + "sten"
    else:
        doubled, a = last.endswith("ttu"), "a"
        weak = last[:-2] + "u" if doubled else last
        stem = last.removesuffix("a")
        one = (last, weak, last + a, last)
        many = (weak + "t", (weak if doubled else stem) + "i", (last + "j" if doubled else stem + "i") + a, stem + "i")
        if doubled:
            many = (*many[:3], last + "i")
        genitive = last + "jen" if doubled else stem + "ien"
    if not plural:
        said = inflect(one, case)
    elif case == "gen":
        said = genitive
    else:
        said = many[3] + "hin" if case == "ill" and many[3][-2] in "uo" else inflect(many, case)
        if case == "ill" and last.endswith("nen"):
            said = many[3] + "in"
    return f"{head} {said}".strip()


def table(kind: str, case: str) -> str:
    return f"%spellout-{kind}" + (f"-{TABLES[case]}" if case in TABLES else "")


def cardinal(number: int, case: str = "nom") -> str:
    """A number in a case. All its parts follow, except "toista"."""
    words = table("cardinal", case)
    if not number:
        return COUNT[0](0, words)
    parts: list[str] = []
    for size in (10**12, 10**9, 10**6):
        if times := number // size % 1000:
            name = inflect(SIZES[size], "par" if case == "nom" and times > 1 else case)
            parts.append((COUNT[0](times, words) + " " if times > 1 else "") + name)
    thousands, low = number // 1000 % 1000, COUNT[0](number % 1000, words) if number % 1000 else ""
    if thousands:
        name = inflect(SIZES[1000], "par" if case == "nom" and thousands > 1 else case)
        name = (COUNT[0](thousands, words) if thousands > 1 else "") + name
        # A long word is easier to say in two, a year is one word.
        parts.append(f"{name} {low}".strip() if thousands > 9 else name + low)
    elif low:
        parts.append(low)
    return " ".join(parts)


def ordinal(number: int, case: str = "nom") -> str:
    """The word for "5." in a case: "viides", "viidennessä". All its parts follow."""
    return COUNT[0](number, table("ordinal", case))


def case_of(word: str) -> str | None:
    """The case that a noun or an adjective shows after a number, None for the partitive and for what is no noun."""
    word = word.rsplit("-", 1)[-1]
    if len(word) < 4 or word[0].isupper() or word in ADVERBS:
        return None
    if word.endswith(PARTITIVE):
        return None
    if re.search("(?:ss[aä])$", word):
        return "ine"
    if re.search("st[aä]$", word):
        if word.endswith(ELATIVE):
            return "ela"
        if re.search("[lj]ust[aä]$|lyst[aä]$", word):
            return "ela"
        # "vastausta" and "suomalaista" are partitives, "vastauksesta" is not.
        return None if re.search("(?:[iuy]|[eoö]i)st[aä]$", word) else "ela"
    for ending, case in (
        ("ll[aä]", "ade"),
        ("lt[aä]", "abl"),
        ("lle", "all"),
        ("ksi", "tra"),
        ("[aeiouyäö]n[aä]", "ess"),
    ):
        if re.search(f"{ending}$", word):
            return None if word in NOMINATIVES else case
    if len(word) > 5 and word.endswith(GENITIVES):
        return "gen"
    if not word.endswith("n") or word.endswith(("nen", "aisin", "öisin", "äisin", "arkisin", "ltaisin", "iten")):
        return None
    if word.endswith("mpänä"):
        return "ess"
    if word in GENITIVES or word.endswith(("maan", "jään", "kuun")):
        return "gen"
    if re.search("(?:[td]aan|[td]ään|[lnrs]{2}aan|[lnrs]{2}ään|etään|taneen)$", word) and not re.search(
        "(?:kert|koht|ilt|hint|luokk|matk|pint|sat)aan$", word
    ):
        return None
    if re.search(
        "(?:aa|ää|oo|öö|ii|uu|yy|aah[aä]|uuhu|uoho|yöhö|eehe|ääh[aä]|[eoöuyi]ihi|isii|eesee|aasee|uusee|[uy]{2}tee"
        "|[au]utee|uotee|kautee|ksee|nttee|isee|kielee|vetee|kätee|lapsee|puolee|hetkee|nimee|merkkee|saaree)n$",
        word,
    ):
        return "ill"
    return "gen" if re.search("[aeiouyäö]n$", word) else None


def next_word(text: str, at: int) -> str:
    """The word after a number, past the numbers next to it: "5, 6 ja 7 vuoden"."""
    found = NEXT.match(text, at, at + 90)
    if not found:
        return ""
    word = found[1]
    # "28 Euroopan maasta" is about countries.
    if word[0].isupper() and word[-1] == "n" and (more := NEXT.match(text, found.end())) and more[1][0].islower():
        return more[1] if case_of(more[1]) not in (None, "gen") else word
    if word in SMALL:
        return ""
    # "50 parkkipaikalle pysäköityä autoa": the first noun belongs to the participle.
    if re.search("ll(?:[aä]|e)$", word) and not word.startswith(COUNTED) and PARTICIPLE.match(text, found.end()):
        return ""
    if word in ("eri", "koko", "viime", "ensi", "pikku", "noin", "muun") and (more := NEXT.match(text, found.end())):
        return more[1]
    return word


def noun_case(text: str, at: int) -> str:
    return case_of(next_word(text, at)) or "nom"


def nth_case(text: str, at: int) -> str:
    """The case of an ordinal. Here the noun may be a nominative in "-a", and a partitive counts."""
    word = next_word(text, at)
    low = word.lower().rsplit("-", 1)[-1]
    if case := case_of(low):
        return case
    if low in NOMINATIVES or low.endswith(("sarja", "historia", "sinfonia")) or low in ADVERBS:
        return "nom"
    if re.search("(?:aa|ää|oa|öä|ua|yä|ia|iä|ea|eä|tt[aä]|st[aä]|nt[aä]|rt[aä]|lt[aä])$", low):
        return "par"
    return "nom"


def is_measured(rest: str) -> bool:
    """Whether the noun after an amount is what it measures: "5 km lenkki", "1 v 8 kk ikäinen", not "50 % alennusta"."""
    found = MEASURED.match(re.sub(r"^ (?:ja )?\d+ ?(?:kk|min|cm|pv|g)(?= )", "", rest))
    return bool(found) and nth_case(f" {found[1]}", 0) != "par"


def ending_case(ending: str | None) -> str | None:
    """The case of an ending after a colon: "n", "ssä", "een"."""
    found = ENDINGS.fullmatch(ending) if ending else None
    return found.lastgroup if found else None


def after_case(text: str, at: int) -> str | None:
    found = AFTER_CASE.match(text, at)
    return found.lastgroup if found else None


def from_roman(digits_: str) -> int:
    """The value of a Roman number, 0 when it is written in a wrong way."""
    values = [ROMAN_SIGNS[sign] for sign in digits_]
    number = sum(-v if v < max(values[i:]) else v for i, v in enumerate(values))
    left, right = number, ""
    for value_, sign in (
        *((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL")),
        *((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")),
    ):
        right += sign * (left // value_)
        left %= value_
    return number if right == digits_ else 0


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:(?:\.\d{3})+|(?:,\d{3}){2,}|,000)", written):
        return int(re.sub("[.,]", "", written)), ""
    if grouped := re.fullmatch(r"(\d{1,3}(?:\.\d{3})+),(\d+)", written):
        return int(grouped[1].replace(".", "")), "" if grouped[2] == "00" else grouped[2]
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), "" if decimals == "00" else decimals


def digits(written: str) -> str:
    return " ".join(cardinal(int(digit)) for digit in written if digit.isdigit())


def groups(written: str) -> str:
    """The digits of a telephone number or a code, one by one, in the groups in which they are written."""
    parts: list[str] = []
    for group in re.findall(r"\d+", written):
        if len(group) == 10 and group[0] == "0":
            parts += re.findall(r"(\d{3})(\d{3})(\d{4})", group)[0]
        elif len(group) == 12 and group[:3] == "358":
            parts += re.findall(r"(\d{3})(\d\d)(\d{3})(\d{4})", group)[0]
        elif len(group) > 5:
            parts += re.findall(r"\d{3}(?!\d(?!\d))|\d{1,2}", group)
        else:
            parts.append(group)
    return ", ".join(digits(part) for part in parts)


def say(written: str, case: str = "nom", point: str = "piste") -> str:
    """A number as written: "2,5" is "kaksi pilkku viisi"."""
    if written[0] == "0" and written.isdigit() and len(written) > 1:
        return digits(written)
    whole, decimals = value(written)
    if whole >= 10**15:
        return digits(written)
    if not decimals:
        return cardinal(whole, case)
    sign = "pilkku" if "," in written else point
    if len(decimals) > 2 or decimals[0] == "0":
        return f"{cardinal(whole)} {sign} {digits(decimals)}"
    return f"{cardinal(whole, case if whole else 'nom')} {sign} {cardinal(int(decimals), case)}"


def is_one(written: str) -> bool:
    return value(written) == (1, "")


def share(part: int, whole: int, case: str = "nom") -> str:
    if (part, whole) == (1, 2):
        return {"nom": "puoli", "gen": "puolen", "par": "puolta"}.get(case, "puoli")
    name = "puolikas" if whole == 2 else ordinal(whole).removesuffix("s") + "s" if whole > 2 else ""
    name = {3: "kolmas"}.get(whole, name)
    if case != "nom":
        return f"{cardinal(part, case)} {name}{inflect(('osa', 'osa', 'osaa', 'osa'), case)}"
    return f"{cardinal(part)} {name}osaa" if part > 1 else f"yksi {name}osa"


def is_english(m: re.Match[str]) -> bool:
    ahead = re.split(r"[.!?|;]\s|\n", before(m))[-1]
    words = re.findall(r"[^\W\d_]+", (ahead + " " + re.split(r"[.!?|;]\s|\n", after(m))[0]).lower())
    if set(words) & set(ENGLISH["finnish"]) - {"on"} or re.search("[äöå]|(?:aa|uu|ii|ssa|sta|lla)\\b", " ".join(words)):
        return False
    return len(set(words) & set(ENGLISH["words"])) >= 2


def english(number: int) -> str:
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if number >= size:
            return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if number < 20:
        return ENGLISH["ones"][number]
    return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")


def english_nth(number: int) -> str:
    head, last = re.fullmatch(r"(.*?)(\w+)", english(number)).groups()
    return head + (ENGLISH["nth"].get(last) or re.sub("y$", "ie", last) + "th")


def compound(number: int, second: str) -> str:
    """The number ahead of a word that it grows together with: "kolmevuotias", "kolmivaiheinen", "kymmenvuotias"."""
    said = cardinal(number)
    if re.search(r"(?:kertai|kertaa|kertais)", second) and number in (2, 3):
        said = {2: "kaksin", 3: "kolmin"}[number]
    elif number in (3, 4) and not second.startswith(("vuotia", "luv", "luku", "luvu", "ottelu", "prosentti")):
        said = {3: "kolmi", 4: "neli"}[number]
    elif said.endswith("kymmenen"):
        said = said.removesuffix("en")
    touching = said[-1] == second[0] and said[-1] in "aeiouyäö"
    return said + "-" * touching + second


def is_compound(second: str) -> bool:
    """Whether a number and the word after a hyphen are one word: "5-vuotias", "3-kerroksisen", "90-luku"."""
    return second.startswith(tuple(DATA["suffix_joined"])) or bool(
        re.search(
            r"i(?:nen|sen|set|st[aä]|sess[aä]|sest[aä]|selt[aä]|sell[aä]|selle|seen|sen[aä]|seksi|si[aä]|sten)$", second
        )
        or re.search(r"i(?:siss[aä]|sist[aä]|sill[aä]|sille|silt[aä]|siin|siksi|sin[aä]|sesti)$", second)
    )


class Rules(Steps):
    def __init__(self, language: rules.Language) -> None:
        super().__init__(language)
        COUNT[:] = [self.count]

    def prepare(self, text: str) -> str:
        text = super().prepare(text)
        # "Suomeen1 min 54 s" and "10vuoden" have lost a space.
        text = re.sub(
            rf"(?<=[{LOW}]{{3}})(?=\d{{1,3}} (?:min|s|g|kg|km|cm)(?!\w)|\d\d?([./])\d\d?\1\d{{4}}(?!\d)"
            r"|\d{1,3}(?: \d{3})* 000(?!\d))",
            " ",
            text,
        )
        text = re.sub(rf"(?<=[{LOW}]{{3}}\.)(?=\d{{1,3}}\.?(?:\s|$))", " ", text)
        text = re.sub(rf"(?<![\w.])((?:{longest_first(DATA['glued'])})\.)(?=\d)", r"\1 ", text)
        # "3 kplKaton", "200g45,90 €", "2h30min" and "163cm/56kg".
        text = re.sub(rf"(\d ?(?:kg/m2|m2|m²|kpl|kg|cm|mm|km|ml|min|kk))(?=[{HIGH}][{LOW}]{{2}})", r"\1 ", text)
        text = re.sub(
            r"(?<!\d-)(?<![\d.,])(\d+ ?(?:kpl|kk|vko|min|[kc]?g|[mcd]?l|[cm]m|h|v))"
            r"(?=\d+(?:[.,]\d\d)? ?(?:€|(?:e|g|min|m|s|kk|vko|pv|cm)(?!\w)))",
            r"\1 ",
            text,
        )
        text = re.sub(r"(\d ?(?:[cm]?m|kg|v))/(?=\d+ ?(?:[cm]?m|kg|kk|v)(?!\w))", r"\1 / ", text)
        # "3...7 m/s"
        text = re.sub(r"(?<=\d) ?(?:\.{2,3}|…) ?(?=[-−+]?\d+(?:,\d+)? ?(?:[°%€]|[^\W\d]))", "–", text)
        text = re.sub(rf"(?<![\w.,/-])(\d{{1,4}})(?=[{LOW}]{{4,}})", r"\1 ", text)
        text = re.sub(r"(?i)(?<!\w)(nr?o\.)(?=\d)", r"\1 ", text)
        text = re.sub(r"(?i)(?<!\w)kello klo\.?(?= ?\d)", "kello", text)
        text = re.sub(r"(?<=\d kpl) ?/ ?(?=\d+ ?(?:€|e(?!\w)))", " ", text)
        return re.sub(r"(?<!\w)['’‘´](?=\d\d(?![\w]))", "", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._english()
        yield from self._phones()
        yield from self._dates()
        yield from self._times()
        yield from self._short_forms()
        yield from self._sums()
        yield from self._romans()
        yield from self._laws()
        yield from self._ages()
        yield from self._amounts()
        yield from self._ordinals()
        # "A1.3" and "x4.0".
        yield (
            r"(?:(?<=(?<!\w)[A-Za-z])|(?<=(?<!\w)[A-Za-z]{2}))(\d{1,2})\.(\d{1,2})(?!\w|[.,:/]\d)",
            lambda m: f" {cardinal(int(m[1]))} piste {cardinal(int(m[2]))}",
        )
        yield r"(?<=[^\W\d_])[-–]?(\d+)(?!\d*[.,:/]\d)(?::([a-zäö]{1,5})(?!\w)|: (n)(?!\w))?", self._glued
        yield from self._compounds()
        yield from self._numbers()
        yield from self._free_units()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "alk. 20 €" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            if last and gap in ("", " ") and text[last.start : last.end].rstrip()[-1:] == "." and last.said[-1:] != ".":
                out[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                out.append(place)
        return out

    # Steps.

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"https?://[^\s\"<>|]+|(?<![\w-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{13,}(?!\w)"
                r"|(?<!\w)(?=\w*\d)(?=[^\W_]*_)\w+(?:-\w+)*"
            ),
            lambda m: m[0],
        )
        yield (
            rf"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<![\w.-])[\w-]*[^\W\d][\w-]*(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?![^\W_])",
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield (
            r"(?<![\w/])24/7(?![\w/])",
            lambda m: "twenty-four seven" if is_english(m) else "kaksikymmentäneljä seitsemän",
        )
        yield (
            r"(?<![\w/.:@-])([A-ZÅÄÖ]{1,6})((?:/\d{1,6}){2,4}|/\d{4}|/\d+(?=/[A-ZÅÄÖ]))(?!\w|/\d|[.,]\d)",
            lambda m: f"{m[1]} kautta " + " kautta ".join(cardinal(int(part)) for part in m[2][1:].split("/")),
        )
        yield r"(?<![\w.])(480|576|720|1080|1440|2160)([pi])(?!\w)", lambda m: f"{cardinal(int(m[1]))} {m[2]}"
        yield (
            r"(?<!\w)([Bb]2[BbCc]|[Pp]2[Pp])(?![\w.])",
            lambda m: {"b2b": "bii tuu bii", "b2c": "bii tuu sii", "p2p": "pii tuu pii"}[m[1].lower()],
        )
        # Names of chemicals: "1-(1,2,3,4-octahydro-2,3-...".
        yield r"(?<!\w)\d+(?:,\d+)*-\(?(?:\d+[a-z]?,)+[\w,()-]*[a-z]{4}[\w,()-]*", lambda m: m[0]
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{self._date(int(m[3]), int(m[2]), m[1], 'nom')} kello {self._clock(m[4], m[5])}"
                + (f" {self._minute(m[6])}" if m[6] and int(m[6]) else "")
            ),
        )

    def _english(self) -> Iterable[Step]:
        """Numbers of English sentences in English."""
        yield (
            rf"{FREE}(\d{{1,9}})(st|nd|rd|th|%)?(?!\w|-(?![a-z]{{3}})|[.,:/]\d)",
            lambda m: (
                None
                if not is_english(m)
                else english_nth(int(m[1]))
                if m[2] and m[2] != "%"
                else english(int(m[1])) + (" percent" if m[2] else "")
            ),
        )
        yield rf"{FREE}(\d{{1,3}})(?:st|nd|rd|th)(?!\w)", lambda m: english_nth(int(m[1]))

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "tähti " + " tähti ".join(digits(part) for part in m[1].split("*")) + " risuaita",
        )
        yield (
            r"(?<![\w-])FI(\d\d(?: ?\d{4}){3} ?\d\d)(?!\w)",
            lambda m: "FI " + ", ".join(digits(part) for part in re.findall(r"^\d\d|\d{1,4}", m[1].replace(" ", ""))),
        )
        gap = r"[\s()./–-]{0,3}"
        yield rf"(?<![\w,/-])\(?\+\s?(\d(?:{gap}\d){{7,13}})(?!\d)", lambda m: f"plus {groups(m[1])}"
        yield (
            r"(?<![\w.,/-])(?<!\d )\(?0\d{1,3}\)?(?:[ –-]?\d){4,9}(?![\w]|[.,:]\d|[-–]\d)",
            lambda m: groups(m[0]) if re.match(r"\(?0\d", m[0]) and not re.search(r"[.,]", m[0]) else None,
        )
        yield (
            r"(?<![\w.,/-])\d{2,}(?:[ -]\d{2,})*(?!\w|[-–]\d|[.,:]\d)",
            lambda m: (
                groups(m[0])
                if (PHONE.search(before(m)) and len(re.sub(r"\D", "", m[0])) > 5)
                or (CODE.search(before(m)) and len(re.sub(r"\D", "", m[0])) > 3 and " 000" not in m[0])
                else None
            ),
        )
        yield (
            r"(?<![\w.,/-])(?:112|911|999|116 ?\d{3}|020202|118|100 ?64)(?!\w|[.,:]\d| ?[€%])",
            lambda m: digits(m[0]) if HELP.search(before(m)) else None,
        )
        # A personal identity code.
        yield (
            r"(?<![\w-])(\d{6})([-+A])(\d{3})([\dA-Y])(?![\w-])",
            lambda m: (
                f"{groups(m[1])} {DATA['marks'][m[2]]} {digits(m[3])} " + (digits(m[4]) if m[4].isdigit() else m[4])
            ),
        )
        yield (
            r"(?<![\w.,/-])\d{3,}(?!\w|[.,:/-]\d)",
            lambda m: groups(m[0]) if re.search(r"(?i)puhelinnumero\w*(?: on)?:? $", before(m)) else None,
        )
        # Codes of firms, accounts and books, and post codes ahead of a town.
        yield r"(?<![\w-])\d{7}-\d(?![\w-])", lambda m: f"{digits(m[0][:7])} viiva {digits(m[0][8:])}"
        yield r"(?<=ISBN)(?:[- ]1[03])? ?:? ?[\d-]{10,17}(?![\d-])", lambda m: f" {groups(m[0])}"
        # A bank card.
        yield r"(?<![\w.,/-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)", lambda m: groups(m[0])
        yield (
            rf"(?<![\w.,/-])(?:FI-)?\d{{5}}(?= (?!Euro)[{HIGH}][{LOW}{HIGH}]{{2,}})",
            lambda m: digits(m[0]) if m[0][-3:] != "000" else None,
        )
        yield (
            rf"(?<![\w.,/-])\d{{8,}}(?!\w|[.,]\d| ?(?:{MONEYS}|{UNIT}|euro))",
            lambda m: groups(m[0]) if m[0][-3:] != "000" else None,
        )

    # Dates.

    def _date(self, day: int, month: int, year: str | None, case: str) -> str:
        said = f"{ordinal(day, case)} {MONTHS[month - 1]}ta"
        return f"{said} {self._year(year)}" if year else said

    def _year(self, written: str) -> str:
        number = int(written)
        if len(written) == 2:
            number += 2000 if number < 40 else 1900
        return cardinal(number)

    def _date_case(self, m: re.Match[str]) -> str:
        """The case of a day: "1.5. mennessä", "ennen 1.5.", "perjantaista 5.5."."""
        if case := after_case(m.string, m.end()):
            return case
        if known := DATED.match(after(m)):
            return known.lastgroup
        ahead = before(m)
        if BEFORE.search(ahead):
            return "par"
        day = LONG_DAY.search(ahead)
        return day.lastgroup if day else "nom"

    def _stopped(self, m: re.Match[str], said: str) -> str:
        """The words with a full stop again when the stop of the date ends a sentence too."""
        rest = after(m)
        if m[0].endswith(".") and SENTENCE.match(rest) and not PLACE.match(rest) and rest[:1] != ")":
            return f"{said}."
        return said + " " * rest[:1].isalnum()

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w.-])(?P<first>{WEEKDAY})\.?{DASH}(?P<last>{WEEKDAY})(?![\w-])\.?",
            lambda m: (
                f"{noun_day(DAYS[m['first']], 'ela')} {noun_day(DAYS[m['last']], 'ill')}"
                if m["first"].lower() != m["last"].lower()
                else None
            ),
        )
        # "ma, ke ja pe", "ti tai to".
        yield (
            rf"(?<![\w.'’-]){WEEKDAY}(?:, ?{WEEKDAY})*,? (?:ja|tai|sekä) {WEEKDAY}(?![\w'’:-]|\.\w)",
            lambda m: re.sub(rf"(?<!\w){WEEKDAY}(?!\w)", lambda day: noun_day(DAYS[day[0]], "ess"), m[0]),
        )
        yield (
            (
                rf"(?<![\w.-])({WEEKDAY})\.?(?=,? (?:{DAY}\.|klo|kello|\d\d?[.:-]\d\d|\d\d?[-–]\d\d?(?!\d)"
                r"|sulj|kiinni|vapaa|aamulla|illalla))"
            ),
            lambda m: noun_day(DAYS[m[1]], "ess"),
        )
        yield (
            rf"(?<![\w.'’-])({WEEKDAY})\.?(?= {AFTER_CASES['ill']}(?!\w)| (?:alkaen|lähtien)(?!\w))",
            lambda m: noun_day(DAYS[m[1]], after_case(m.string, m.end())),
        )
        yield (
            rf"(?<![\w.-])({WEEKDAY})(?=: )",
            lambda m: DAYS[m[1]] if m[1].lower() != "to" else None,
        )
        yield rf"(?<=kuun )({DAY})\.(?=\s*$|\s+[{HIGH}])", lambda m: ordinal(int(m[1])) + "."
        yield (
            rf"{LOOSE}({DAY})\.({MONTH_NUMBER})(?= (?:klo|kello) ?\d)",
            lambda m: self._date(int(m[1]), int(m[2]), None, "nom"),
        )
        # "28.2.–3.3.2020", "8.–30.10.", "5.–8. toukokuuta".
        yield (
            rf"{LOOSE}({DAY})\.(?:({MONTH_NUMBER})\.({YEAR})?)?{DASH}({DAY})\.({MONTH_NUMBER})\.({YEAR}|\d\d(?!\d))?(?!\w)",
            self._days,
        )
        yield (
            rf"{LOOSE}({DAY})\.?{DASH}({DAY})\. ({MONTH})(ta)?(?: ({YEAR}))?(?!\w)",
            lambda m: (
                (
                    f"{ordinal(int(m[1]), 'gen')} ja {ordinal(int(m[2]), 'gen')} {m[3]}ta"
                    if re.match(r" väli", after(m))
                    else f"{ordinal(int(m[1]), 'ela')} {ordinal(int(m[2]), 'ill')} {m[3]}{m[4] or 'ta'}"
                )
                + (f" {cardinal(int(m[5]))}" if m[5] else "")
            ),
        )
        yield (
            rf"{LOOSE}({DAY})\. ?({MONTH_NUMBER})\. ?({YEAR})(?::(n|ss[aä]|st[aä]|lle|ll[aä]))?(?![\w/]|[.,:]\d)",
            lambda m: self._date(int(m[1]), int(m[2]), m[3], ending_case(m[4]) or self._date_case(m)),
        )
        yield (
            rf"{LOOSE}({DAY})\.({MONTH_NUMBER})\.(\d\d)(?![\w/]|[.,:]\d)",
            lambda m: self._date(int(m[1]), int(m[2]), m[3], self._date_case(m)),
        )
        yield (
            rf"{LOOSE}({DAY})\.([1-9])(?= (?:asti|saakka|mennessä|alkaen|lähtien)(?!\w))",
            lambda m: self._date(int(m[1]), int(m[2]), None, after_case(m.string, m.end())),
        )
        # "31.12 asti" and "nähdään 27.12": no hour is that late.
        yield (
            rf"{LOOSE}(2[5-9]|3[01])\.({MONTH_NUMBER})(?![\w%€/-]|[.,:]\d| ?(?:{UNIT}|{MONEYS}|{BIGS}|[-–]))",
            lambda m: (
                self._date(int(m[1]), int(m[2]), None, self._date_case(m))
                if after_case(m.string, m.end()) or DATE_NEAR.search(before(m))
                else None
            ),
        )
        # "1.4.-15.8" and "loma 23.12 - 6.1", without all their stops.
        yield (
            (
                rf"{LOOSE}({DAY})\.({MONTH_NUMBER})(\.?){DASH}({DAY})\.({MONTH_NUMBER})(\.?)"
                rf"(?![\w:%€]|[.,]\d| ?(?:{UNIT}|{MONEYS}))"
            ),
            self._loose_days,
        )
        yield (
            rf"{LOOSE}({DAY})\.({MONTH_NUMBER})\.(?!\d|\w)",
            lambda m: (
                f"{cardinal(int(m[1]))} piste {cardinal(int(m[2]))}."
                if SECTION.search(before(m)) and SENTENCE.match(after(m))
                else f"{self._clock(m[1], m[2])}."
                if self._is_time(m)
                else self._stopped(m, self._date(int(m[1]), int(m[2]), None, self._date_case(m)))
            ),
        )
        yield (
            rf"{LOOSE}({DAY})\.({MONTH_NUMBER}) ({YEAR})(?![\w:/]|[.,]\d)",
            lambda m: None if LABEL.search(before(m)) else self._date(int(m[1]), int(m[2]), m[3], self._date_case(m)),
        )
        # "tiistaina 4.5 klo 18", without the last stop.
        yield (
            rf"(?<=[{LOW}] )({DAY})\.({MONTH_NUMBER})(?=[ ,!?)]|$)",
            lambda m: (
                self._date(int(m[1]), int(m[2]), None, "nom")
                if re.search(rf"(?:(?:tai|kko)na|(?<!\w){WEEKDAY}\.?) $", before(m))
                and not re.match(r" ?(?:\w+na|%|€)", after(m))
                else None
            ),
        )
        yield (
            rf"{LOOSE}({YEAR})([-/])(0[1-9]|1[0-2])\2({DAY})(?![\w/-])",
            lambda m: self._date(int(m[4]), int(m[3]), m[1], self._date_case(m)),
        )
        yield (
            rf"{LOOSE}({DAY})([/-])({MONTH_NUMBER})\2({YEAR})(?![\w/-])",
            lambda m: self._date(int(m[1]), int(m[3]), m[4], self._date_case(m)),
        )
        # "11/23/2007" and "26/Apr/2019" of English pages.
        yield (
            rf"{LOOSE}({MONTH_NUMBER})/(1[3-9]|2\d|3[01])/({YEAR})(?![\w/-])",
            lambda m: self._date(int(m[2]), int(m[1]), m[3], "nom"),
        )
        yield (
            rf"{LOOSE}({DAY})/({'|'.join(DATA['english_months'])})/({YEAR})(?![\w/-])",
            lambda m: self._date(int(m[1]), DATA["english_months"][m[2]], m[3], "nom"),
        )
        # "lokakuun 15 p:n jälkeen", "15 p:nä lokakuuta".
        yield (
            rf"{LOOSE}({DAY})\.? ?p:(nä|n|ään|ää|stä)(?!\w)",
            lambda m: (
                f"{ordinal(int(m[1]), case)} {inflect(('päivä', 'päivä', 'päivää', 'päivä'), case)}"
                if (case := {"nä": "ess", "n": "gen", "ään": "ill", "ää": "par", "stä": "ela"}[m[2]])
                else None
            ),
        )
        # "5. toukokuuta", "5. toukokuuta mennessä", "7. elokuu".
        yield (
            rf"{LOOSE}({DAY})\. ?({MONTH})(ta)?(?: ({YEAR}))?(?!\w)",
            lambda m: (
                f"{ordinal(int(m[1]), self._date_case(m))} {m[2]}{m[3] or ''}"
                + (f" {cardinal(int(m[4]))}" if m[4] else "")
            ),
        )
        yield (
            rf"{LOOSE}({DAY})\. ?(?=(?:päivä|pnä|pv)\w*)",
            lambda m: ordinal(int(m[1]), "ess" if after(m)[:3] == "pnä" else nth_case(m.string, m.end() - 1)) + " ",
        )
        yield (
            (
                rf"{LOOSE}({DAY})\.? (?:(maalis|huhti|touko|syys|loka|marras)(?!\w|[-–])"
                r"|(tammi|helmi|maalis|huhti|touko|kesä|heinä|elo|syys|loka|marras|joulu)k\.(?!\w))"
            ),
            lambda m: self._stopped(m, f"{ordinal(int(m[1]), self._date_case(m))} {m[2] or m[3]}kuuta"),
        )
        yield (
            rf"{LOOSE}({MONTH_NUMBER})/({YEAR}){DASH}({MONTH_NUMBER})/({YEAR})(?![\w/]|[.,]\d)",
            lambda m: (
                f"{MONTHS[int(m[1]) - 1]}sta {cardinal(int(m[2]))} {MONTHS[int(m[3]) - 1]}hun {cardinal(int(m[4]))}"
            ),
        )
        yield rf"{LOOSE}({MONTH_NUMBER})/({YEAR}|\d\d)(?![\w/]|[.,]\d)", self._month
        # "2012/2013", "2014–2020", "vuosina 1828-1917", "2019-20".
        yield (
            rf"{LOOSE}({YEAR})(/|{DASH})(\d\d|{YEAR})(?![\w/]|[.,:-]\d|-[^\W\d]|\.\d| ?(?:€|euro))",
            self._years,
        )

    def _is_time(self, m: re.Match[str]) -> bool:
        """Whether "6.05." at the end of a sentence is a time: a date has no "0" there, or stands apart from "klo"."""
        ahead = before(m)
        if (
            int(m[1]) > 24
            or not SENTENCE.match(after(m))
            or re.search(rf"(?<!\w){WEEKDAY}\.? $|na $|(?i:synt|eräp|pvm|viim)[^ ]* $", ahead)
        ):
            return False
        named = CLOCK.search(ahead) and re.search(r"(?i)(?<!\w)(?:klo|kello) ?\d[^!?\n]*$", ahead)
        return (m[2][0] == "0" and m[1][0] != "0" and (int(m[1]) < 10 or bool(CLOCK.search(ahead)))) or (
            len(m[2]) == 2 and bool(named)
        )

    def _month(self, m: re.Match[str]) -> Said:
        """Say "08/2024" and "katsastettu 5/24" as a month."""
        ahead = before(m)
        named = MONTH_BEFORE.search(ahead)
        if not named and (m[1][0] != "0" or len(m[2]) == 2 or LABEL.search(ahead)):
            return None
        case = after_case(m.string, m.end()) or ("ela" if re.search("(?:alkaen|lähtien):? $", ahead) else None)
        case = case or ("ine" if named else "nom")
        ending = {"nom": "", "ill": "hun", "ela": "sta", "gen": "n", "ine": "ssa"}[case]
        return f"{MONTHS[int(m[1]) - 1]}{ending} {self._year(m[2])}"

    def _loose_days(self, m: re.Match[str]) -> Said:
        if not (m[3] or m[6] or DAYS_BEFORE.search(before(m))):
            return None
        genitive = bool(re.match(r" väli", after(m)))
        first = self._date(int(m[1]), int(m[2]), None, "gen" if genitive else "ela")
        last = self._date(int(m[4]), int(m[5]), None, "gen" if genitive else "ill")
        said = f"{first} ja {last}" if genitive else f"{first} {last}"
        return self._stopped(m, said) if m[6] else said

    def _days(self, m: re.Match[str]) -> Said:
        first, last = int(m[1]), int(m[4])
        month, year = m[5], m[6]
        head = f" {MONTHS[int(m[2]) - 1]}ta" + (f" {self._year(m[3])}" if m[3] else "") if m[2] else ""
        if not m[2] and first >= last:
            return None
        if re.match(r" väli", after(m)):
            said = f"{ordinal(first, 'gen')}{head} ja {self._date(last, int(month), year, 'gen')}"
        else:
            said = f"{ordinal(first, 'ela')}{head} {self._date(last, int(month), year, 'ill')}"
        return self._stopped(m, said)

    def _years(self, m: re.Match[str]) -> Said:
        first, last = int(m[1]), int(m[3])
        if len(m[3]) == 2:
            if last != (first + 1) % 100 and (m[2] == "/" or last <= first % 100):
                return None
            last += first // 100 * 100
        if m[2] == "/":
            return f"{cardinal(first)} {cardinal(last)}" if last == first + 1 else None
        if last <= first:
            return None
        if re.match(r" väli", after(m)):
            return f"{cardinal(first)} ja {cardinal(last)}"
        return f"{cardinal(first)} viiva {cardinal(last)}"

    # Times of the day.

    def _minute(self, written: str, case: str = "nom") -> str:
        return ("nolla " if written[0] == "0" else "") + cardinal(int(written), case)

    def _clock(self, hours: str, minutes: str | None, case: str = "nom") -> str:
        """A time in a case, which its last word shows: "kahdeksan kolmestakymmenestä"."""
        if not minutes or not int(minutes):
            return cardinal(int(hours), case)
        return f"{cardinal(int(hours))} {self._minute(minutes, case)}"

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        named = r"(?<!\w)([Kk]lo|KLO|[Kk]ello|kl)(?:\.|:)? ?"
        some = rf"{hour}(?:[.:]{minute})?"
        stop = r"(?!\d|[.,:]\d|[^\W\d])"
        yield rf"{named}{some}{DASH}(?:klo ?)?{some}{stop}(?: ?h(?!\w))?", lambda m: self._hours(m, *m.groups())
        yield (
            rf"{named}{hour}(?:[.:]{minute}(?:[.:]\d\d)?)?(?::(\w+))?{stop}",
            lambda m: f"{self._kello(m[1])} {self._clock(m[2], m[3], ending_case(m[4]) or self._time_case(m))}",
        )
        yield r"(?<!\w)([Kk]lo|KLO)\.?(?!\w)", lambda m: self._kello(m[1])
        yield (
            r"(?<=[ (:])(\d\d?)\.([0-5]\d)\.([0-5]\d)(?!\d|[.,:]\d)",
            lambda m: (
                " ".join(
                    self._units(part, name)
                    for part, name in zip(m.groups(), ("tunti", "minuutti", "sekunti"), strict=True)
                    if int(part)
                )
                if re.search(r"(?i)(?:ajassa|ajalla|aika|ajan|ajaksi|aikaan)[: (]+$", before(m))
                else None
            ),
        )
        # "4:25,3", "3.48,68" and "1:45:30".
        yield (
            rf"{LOOSE}(\d\d?)[.:]([0-5]\d),(\d\d?)(?![\w:]|[.,]\d| ?(?:€|euro))",
            lambda m: f"{self._units(m[1], 'minuutti')} {say(re.sub('^0(?=[0-9])', '', m[2]) + ',' + m[3])} sekuntia",
        )
        yield (
            rf"{LOOSE}(\d\d?):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: (
                self._clock(m[1], m[2]) + (f" {self._minute(m[3])}" if int(m[3]) else "")
                if re.search(r"\d[.,]? (?:- )?$|(?:klo|kello) $", before(m))
                else " ".join(
                    self._units(part, name)
                    for part, name in zip(m.groups(), ("tunti", "minuutti", "sekunti"), strict=True)
                    if int(part)
                )
                or None
            ),
        )
        yield (
            (
                rf"(?<![\w.])(?:([1-5])\.? )?({longest_first(BIBLE)})\.? ?(\d{{1,3}}) ?: ?"
                r"(\d{1,3}(?:[-–]\d{1,3}|, ?\d{1,3}(?![\d.:]))*)(?![\w:]|[.,-]\d)"
            ),
            lambda m: (
                (f"{ordinal(int(m[1]))} " if m[1] else "")
                + f"{BIBLE[m[2]]} {cardinal(int(m[3]))} "
                + re.sub(
                    r"([-–]|, ?)?(\d+)",
                    lambda p: ("" if not p[1] else ", " if p[1][0] == "," else " viiva ") + cardinal(int(p[2])),
                    m[4],
                )
            ),
        )
        yield (
            rf"{LOOSE}{hour}[.:]{minute}{DASH}{hour}[.:]{minute}(?![\w:%€]|[.,/]\d| ?(?:€|%|euro|{UNIT}))",
            lambda m: self._hours(m, None, *m.groups()),
        )
        yield (
            rf"{LOOSE}{hour}(?:[.:]{minute})?{DASH}{hour}(?:[.:]{minute})?(?![\w:%€-]|[.,/]\d| ?(?:€|%|\w))",
            lambda m: (
                self._hours(m, None, *m.groups())
                if (CLOCK.search(before(m)) or re.search(rf"(?<!\w){WEEKDAY}\.?:? $", before(m)))
                and int(m[1]) < int(m[3])
                else None
            ),
        )
        # "1:20 000", "2:1" and models in "1:32".
        yield (
            rf"{LOOSE}(\d{{1,3}}|{YEAR}) ?: ?(\d{{1,3}}(?: \d{{3}})+|\d+)(?![\w:]|[.,-]\d| ?=)",
            self._ratio,
        )
        yield (
            rf"{LOOSE}{hour}:{minute}(?!\d|[:/]\d|[.,]\d|%|[^\W\d])",
            self._bare_time,
        )
        yield (
            (
                rf"{LOOSE}(?<![-−–]){hour}\.{minute}(?!\d|[:/]\d|[.,]\d|%|[^\W\d]|\.\w"
                rf"| ?(?:{MONEYS}|{UNIT}|{BIGS}|euro|prosent|metri|kilo))"
            ),
            lambda m: (
                self._bare_time(m)
                if CLOCK_NEAR.search(before(m)) or (m[2][1] in "05" and int(m[1]) and not LABEL.search(before(m)))
                else None
            ),
        )

    def _bare_time(self, m: re.Match[str]) -> str:
        """A time without "klo". A full hour gets its "kello", if no other time stands ahead."""
        apart = m[2] == "00" and not re.search(r"(?i)(?:klo|kello|\d[.:]\d\d)[^!?\n]{0,40}$", before(m))
        return "kello " * apart + self._clock(m[1], m[2], self._time_case(m))

    def _ratio(self, m: re.Match[str]) -> Said:
        first, second = int(m[1]), int(m[2].replace(" ", ""))
        scale = second > 99 and first < 1000
        if scale or RATIO.search(before(m)) or (first == 1 and second in (18, 32, 43, 72, 87)):
            return f"{cardinal(first)} suhde {cardinal(second, 'ill')}"
        if len(m[2]) == 1 or second > 59 or first > 24:
            return f"{cardinal(first)} {cardinal(second)}"
        return None

    def _units(self, written: str, name: str) -> str:
        return f"{cardinal(int(written))} {name if int(written) == 1 else noun(name, 'par')}"

    def _kello(self, written: str) -> str:
        return "Kello" if written[0] == "K" else "kello"

    def _time_case(self, m: re.Match[str]) -> str:
        if case := after_case(m.string, m.end()):
            return case
        return "par" if BEFORE.search(before(m)) else "nom"

    def _hours(self, m: re.Match[str], named: str | None, h1: str, m1: str | None, h2: str, m2: str | None) -> Said:
        head = f"{self._kello(named)} " if named else ""
        if re.match(r" väli", after(m)):
            return f"{head}{self._clock(h1, m1, 'gen')} ja {self._clock(h2, m2, 'gen')}"
        return f"{head}{self._clock(h1, m1, 'ela')} {self._clock(h2, m2, 'ill')}"

    # Words.

    def _short_forms(self) -> Iterable[Step]:
        yield (
            rf"(?<!\w)(?i:v)\.? ?(?={YEAR}(?!\d))",
            lambda m: "Vuonna " if m[0][0] == "V" else "vuonna ",
        )
        yield rf"(?<!\w)vv\.? ?(?={YEAR}(?!\d))", lambda _: "vuosina "
        yield rf"(?<!\w)s\. ?(?={YEAR}(?!\d))", lambda _: "syntynyt "
        yield rf"(?<!\w)k\. ?(?={YEAR}(?!\d))", lambda _: "kuollut "
        yield (
            r"(?<!\w)([Ss])\. ?(?=\d)",
            lambda m: f"{m[1]}ivu" + ("t " if re.match(rf"\d+{DASH}\d", after(m)) else " "),
        )
        yield (
            r"(?<![\w'’-])([Nn])(?:\. ?(?=\d|klo)| (?=\d[\d ,.–-]* ?(?:€|(?:e|h|min|km|kg|kpl|vko|kk|cm)(?!\w))))",
            lambda m: f"{m[1]}oin ",
        )
        yield r"(?<!\w)([Pp])\. ?(?=\+?0?\d{2,3}[\s-]?\d)", lambda m: f"{m[1]}uhelin "
        yield (
            r"(?<!\w)(?:([Nn])(?:ro|:o|o)(t)?\.? ?(?=\d)|(?<!\w)#(?=\d{1,5}(?!\w)))",
            lambda m: f"{m[1] or 'n'}umero" + ("t " if m[2] else " "),
        )
        yield r"(?<!\w)([Vv])(?:ko|k)\.? (?=\d)", lambda m: f"{m[1]}iikko "
        yield (
            r"(?<!\w)([Vv])(?:ko|k):?(ll[ae]) (?=\d)",
            lambda m: f"{m[1]}iiko{m[2]} ",
        )
        yield (
            rf"(?<![\w.'’-])({longest_first(AGREEING)})(?= [\w\"”])",
            self._agreeing,
        )
        yield r"(?<=\d\. )(min|kk|vko|vk|pv|krt)(?![\w.:/])", lambda m: UNITS[m[1]]
        yield r"(?<=\dv )ilm\.|(?<=v\. )ilm\.", lambda _: "ilmaiseksi"
        yield r"(?<=[a-zäö]{4})/(vrk|pv|vko|vk|kk)(?![\w/])", lambda m: f" {PER[m[1]]}"
        # "2 kalaa/talous"
        yield (
            r"(?<=[a-zäö]{3})/(talous|asiakas|henkilö|hlö|perhe|osallistuja|ruokakunta|päivä|viikko|kuukausi)(?!\w)",
            lambda m: (
                f" per {SHORT.get(m[1], m[1])}"
                if (found := re.search(r"(?<!\w)\d[\d ,.]* ([^\W\d]+)$", before(m))) and found[1] not in UNITS
                else None
            ),
        )
        yield r"(?<!\w)([Mm])h\.?:? ?(?=\d[\d .]{3,}(?:€|e(?!\w)|eur))", lambda m: f"{m[1]}yyntihinta "
        yield (
            rf"{FREE}([1-9]\d?)/([1-9]\d?)\.? ?krs(?![\w.:])",
            lambda m: f"{ordinal(int(m[1]))} kerros {cardinal(int(m[2]), 'ela')}",
        )
        yield (
            r"(?<=\w )[-–](\d\d)(?!\w|[.,:/–-]\d| ?[%°€])",
            lambda m: self._minute(m[1]) if re.search(r"(?i)(?<!\w)synty\w* $", before(m)) else None,
        )
        yield r"(?<=\d) ?mi(?=[ ,.)])(?!\.\w)", lambda _: " mailia"
        # Homes: "3h+k+s", "2h + kk".
        yield (
            rf"(?<![\w.,])(\d) ?h(?: ?[+,/] ?(?:{longest_first(DATA['home'])})(?!\w))+",
            self._home,
        )
        yield rf"(?<=\()({longest_first(DATA['parties'])})\.(?=\))", lambda m: DATA["parties"][m[1]]
        yield r"(?<!\w)([VvKk])t\.? (?=\d)", lambda m: {"v": "valta", "k": "kanta"}[m[1].lower()] + "tie "
        yield (
            rf"(?<!\w)[Vv](?:uosi)?m(?:allia?)?[. ]*-?({YEAR}|\d\d)(?![\d.,]\d|\d)",
            lambda m: f"vuosimallia {self._year(m[1])}",
        )
        yield rf"(?<!\w)rv\.? (?={YEAR}(?!\d))", lambda _: "rakennusvuosi "
        yield r"(?<!\w)([ks])(?=20\d\d(?!\w))", lambda m: {"k": "kevät", "s": "syksy"}[m[1]]
        yield r"(?<!\w)(?<!\d )(?:([Mm])(?:ax|aks)\.|(?<!pro )(?<!air )(?:max|maks)) ?(?=\d)", lambda _: "enintään "
        yield r"(?<!\w)(?<!\d )[Mm]in\. ?(?=\d)", lambda _: "vähintään "
        yield (
            rf"(?<![\w/])(?<!\d )([Kk])pl\.? (?=(\d{{1,2}})({DASH}\d+)?(?![\d,.]\d|\d| ?(?:{MONEYS}|{UNIT})))",
            lambda m: f"{m[1]}appale{'et' if m[3] else ''} ",
        )
        yield (
            rf"(?<!\w)(?:([^\W\d_]{{3,}})-?|(?i:({longest_first(DATA['numbers'])}))[.-]?)n(?:ro|:o)(?!\w)\.?",
            lambda m: f"{DATA['numbers'].get((m[1] or m[2]).lower(), m[1])}numero",
        )
        # A unit in brackets or after what it measures: "Pituus (cm)", "Leveys mm".
        yield (
            rf"(?<=[(\[ ])({longest_first(DATA['in_brackets'])})(?=[)\]]|:|$)",
            lambda m: noun(self._name(m[1]), "par") if SIZE_BEFORE.search(before(m)) else None,
        )
        yield r"(?<=\d)#(?!\w)", lambda _: " risuaita"
        yield r"(?<=(?<!\w)[abcexyz])²", lambda _: " toiseen"
        yield r"(?<=\d )ap\.?(?!\w)", lambda _: "aamupäivällä"
        yield r"(?<=\d )ip\.?(?!\w)", lambda _: "iltapäivällä"
        yield r"(?<!\w)t\. (?=[A-ZÅÄÖ]\w+\s*$)", lambda _: "terveisin "
        yield (
            rf"(?:(?<![\w.,/])(\d{{1,2}})\.? ?|(?<=/\d )|(?<=\w ))krs(\.(?!\w))?{COLON}?(?!\w)",
            self._floor,
        )
        yield r"(?<!\w)os\. (?=[A-ZÅÄÖ]\w+(?:[,.)]|$| (?!\d)))", lambda _: "omaa sukua "
        yield (
            rf"(?<![\w.@/:-])(?<!\w['’´`])({longest_first(SHORT)})(?![\w@/]|['’´`]\w|:\w|\.\w|-[^\W\d])",
            lambda m: (
                None
                if m[1].split(":")[0].rstrip(".") in UNITS and before(m)[-2:-1].isdigit()
                else self._stop(m, SHORT[m[1]])
            ),
        )

    def _agreeing(self, m: re.Match[str]) -> Said:
        found = re.match(r" [\"”]?([^\W\d_]+(?:-[^\W\d_]+)*)", after(m))
        if not found:
            return None
        word = found[1].lower().rsplit("-", 1)[-1]
        plural = word.endswith("t") or bool(
            re.search(r"(?:[aeouyäö]i|[jks]i)(?:ss|st|ll|lt)[aä]$|(?:ille|ihin|isiin)$", word)
        )
        if re.search("(?:jen|ien|iden|sten|tten)$", word) and len(word) > 5:
            return adjective(AGREEING[m[1]], "gen", plural=True)
        case = "nom" if word.endswith("t") else case_of(word) or nth_case(f" {word}", 0)
        if re.search("(?:[aeouyäö]i|[jks]i)st[aä]$", word):
            case = "ela" if re.search("(?:oi|ei|ui|ksi)st[aä]$", word) else "par"
            plural = case == "ela"
        elif re.search("(?:ja|jä|ita|itä|sia|siä)$", word) and word != "asia":
            case, plural = ("nom", False) if re.search("(?:ija|ijä|sarja)$", word) else ("par", True)
        return adjective(AGREEING[m[1]], case, plural)

    def _floor(self, m: re.Match[str]) -> str:
        """Say "3. krs" and "4. krs:een"."""
        case = ending_case(m["ending"]) or "nom"
        said = (f"{ordinal(int(m[1]), case)} " if m[1] else "") + noun("kerros", case)
        return said + ("." if m[2] and SENTENCE.match(after(m)) else " " * after(m)[:1].isalnum())

    def _home(self, m: re.Match[str]) -> str:
        rooms = int(m[1])
        said = ["huone" if rooms == 1 else f"{cardinal(rooms)} huonetta"]
        said += [DATA["home"][part] for part in re.split(r" ?[+,/] ?", m[0])[1:]]
        return ", ".join(said[:-1]) + f" ja {said[-1]}"

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the sentence too."""
        rest = after(m)
        if m[0].endswith(".") and (not rest.strip() or (m[0] in CLOSERS and SENTENCE.match(rest))):
            return f"{said}."
        return said + " " * rest[:1].isalnum()

    # Sums, fractions and scores.

    def _sums(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.,])\d+(?:,\d+)?(?:\s?[-+−–=:/÷x×*]\s?\d+(?:,\d+)?)+\s?=(?:\s?[-−]?\d+(?:,\d+)?)?(?![\w])",
            lambda m: re.sub(
                r"\s?([-+−–=:/÷x×*])\s?|(\d+(?:,\d+)?)", lambda p: f" {SUMS[p[1]]} " if p[1] else say(p[2]), m[0]
            ).strip(),
        )
        yield r"(?<=[\w)] )=(?= )|(?<=\w)=(?=\d)", lambda m: "on" if re.match(r" ?[\w\d]", after(m)) else None
        yield r"(?<=\d) ?\+ ?(?=\d)|(?<=[\w€%).]) \+ (?=\w)", lambda _: " plus "
        yield (
            rf"{FREE}({N}) ?[xX×*] ?({N})(?: ?[xX×*] ?({N}))?(?:\s?({UNIT})|(?=[\s,.;)]|$))",
            self._size,
        )
        yield rf"{FREE}({N}) ?[x×] ?(?=[^\W\d]|\()", lambda m: f"{say(m[1])} kertaa "
        # "ota 2x, sitten"
        yield (
            (
                rf"{FREE}(\d{{1,3}}(?:[.,]\d)?) ?[x×](?:(?=[.,;!?)]?(?:\s|$))| ?/ ?(vrk|pv|pvä|päivä|vko|vk|viikko"
                rf"|kk)(?!\w))"
            ),
            lambda m: (
                None
                if LABEL.search(before(m)) or re.search(rf"\w [{HIGH}]\w* $", before(m))
                else ("kerran" if m[1] == "1" else f"{say(m[1], point='pilkku')} kertaa")
                + (f" {PER.get(m[2]) or PER['pv']}" if m[2] else "")
            ),
        )
        yield (
            r"(?<!\w)[x×] ?(?!(?:86|64|32)(?!\d))(\d+)(?: ?/ ?(vrk|pv|vko))?(?!\w)",
            lambda m: f"kertaa {cardinal(int(m[1]))}" + (f" {PER[m[2]]}" if m[2] else ""),
        )
        yield (
            (
                rf"(?<![\w.,/])(?:(\d+)[ ,]?)?([½¼¾⅓⅔])|{FREE}(?:(\d+) )?"
                rf"(1/2|1/3|2/3|1/4|3/4|[1-9]/(?:5|6|8|10)(?= ?(?:osa|{UNIT})))(?![\w/]|[.,]\d)"
            ),
            self._fraction,
        )
        # "4-4-2-muodostelma", "2-2-tasapeli", "voitti 3–1", "maalein 6-0".
        yield (
            r"(?<![\w.,/:-])\d\d?(?:-\d\d?){2}(?!\w|-\d|[.,:]\d)",
            lambda m: " ".join(say(part) for part in m[0].split("-")) if len(m[0]) < 7 else None,
        )
        yield (
            rf"(?<![\w.,/:+-])(\d{{1,3}}){DASH}(\d{{1,3}})(?:-(?=[^\W\d]{{3}}))(?!vuot|luok|kert|osai|henk|pros)",
            lambda m: (
                f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}-"
                if re.match(r"(?:voit|tapp|tasap|johto|joht|häviö|lukem|tasoit|osum|kavenn|maal)", after(m))
                or int(m[1]) >= int(m[2])
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w.,/:+-])(\d{{1,3}}){DASH}(\d{{1,3}})(?::?(?P<ending>n|een|aan|ään|lla|llä|ssa))?"
                rf"(?![\w%€/-]|[.,:]\d| \d{{3}}(?!\d)| ?(?:{UNIT}|{MONEYS}))"
            ),
            self._score,
        )

    def _size(self, m: re.Match[str]) -> str:
        """Say "60x65 cm" and "4 x 100 m viesti"."""
        parts = [part for part in m.groups()[:3] if part]
        if m[4]:
            case = "gen" if is_measured(after(m)) else "nom"
            last = f"{say(parts[-1], case, 'pilkku')} {noun(UNITS[m[4]], 'par' if case == 'nom' else case)}"
        else:
            last = say(parts[-1], "gen" if noun_case(m.string, m.end()) == "gen" else "nom", "pilkku")
        return " kertaa ".join([*(say(part, point="pilkku") for part in parts[:-1]), last])

    def _score(self, m: re.Match[str]) -> Said:
        first, last = int(m[1]), int(m[2])
        if re.match(r"\. ", after(m)) and re.match(r" [a-zäö]", after(m)[1:]):
            return None
        teams = rf"[{HIGH}][\w.]*\s?[-–]\s?[{HIGH}][\w.]*(?: \w+)? $"
        near = (
            SCORE.search(before(m))
            or re.search(teams, before(m))
            or SCORE_AFTER.search(re.split(r"[.!?\n]", after(m))[0][:25])
        )
        noun_after = next_word(m.string, m.end())
        counts = noun_after and re.search("(?:[aä]|n)$", noun_after) and noun_after not in ADVERBS
        if (near and not (counts and first < last)) or (first >= last and first < 100):
            return f"{cardinal(first)} {cardinal(last, ending_case(m['ending']) or 'nom')}"
        return None

    def _fraction(self, m: re.Match[str]) -> Said:
        whole = m[1] or m[3]
        part, by = FRACTION_SIGNS[m[2]] if m[2] else map(int, m[4].split("/"))
        if not m[2] and re.search(r"(?i)(?:osa|nro|numero|jakso|sivu|erä)\w* $", before(m)):
            return None
        if unit := re.compile(rf" ?({UNIT})").match(m.string, m.end()):
            said = "puolitoista" if (whole, part, by) == ("1", 1, 2) else share(part, by)
            head = f"{cardinal(int(whole))} ja " if whole and said != "puolitoista" else ""
            if said == "puoli" and is_measured(m.string[unit.end() : unit.end() + 60]):
                return f"puolen {noun(UNITS[unit[1]], 'gen')}", unit.end()
            return f"{head}{said} {noun(UNITS[unit[1]], 'par')}", unit.end()
        # "3/4 väestöstä" is a share of the people.
        case = noun_case(m.string, m.end())
        case = "nom" if case == "ela" else case
        gap = " " * after(m)[:1].isalpha()
        if whole:
            if (int(whole), part, by) == (1, 1, 2):
                return inflect(HALF, case) + "toista" + gap
            return f"{cardinal(int(whole), case)} ja {share(part, by, case)}{gap}"
        return share(part, by, case) + gap

    # Roman numbers, laws.

    def _romans(self) -> Iterable[Step]:
        roman = r"([IVX]+)"
        yield (
            rf"(?<!\w)((?:{longest_first(DATA['kings'])})(?: [{HIGH}][{LOW}]+)?) {roman}(?::(\w+))?(?!\w)",
            lambda m: (
                f"{m[1]} {ordinal(from_roman(m[2]), ending_case(m[3]) or ('gen' if m[1].endswith('n') else 'nom'))}"
                if from_roman(m[2])
                else None
            ),
        )
        yield (
            rf"(?<![\w.]){roman}\.?(?= (?:{longest_first(DATA['romans_after'])})(?!\w))",
            lambda m: ordinal(from_roman(m[1]), nth_case(m.string, m.end())) if from_roman(m[1]) else None,
        )
        yield (
            rf"(?<=[osa] ){roman}(?::(\w+))?(?![\w-])(?!\.\w)",
            lambda m: (
                cardinal(from_roman(m[1]), ending_case(m[2]) or "nom")
                if from_roman(m[1])
                and re.search(r"(?i)(?<!\w)(?:osa|luku|luokka|vaihe|kausi|taso|osassa) $", before(m))
                else None
            ),
        )
        yield (
            r"(?<=[a-z\d] )(I{2,3}|IV|VI{1,3}|IX|XI{1,3})(?![\w.-])",
            lambda m: cardinal(from_roman(m[1])),
        )

    def _laws(self) -> Iterable[Step]:
        yield (
            rf"{FREE}(\d+) ?([a-z] )?(§|mom\.?(?!\w)|momen\w+|pykäl\w+)(?::(\w+))?",
            self._law,
        )
        yield (
            rf"{FREE}(\d+)(?= (?:luvun|luku|luvussa|luvusta)(?: \d+ ?(?:[a-z] )?§| momen| pykäl))",
            lambda m: ordinal(int(m[1]), nth_case(m.string, m.end())),
        )
        yield r"(?<![\w§])§(?!\w)", lambda _: "pykälä"
        yield (
            rf"{FREE}(\d{{1,5}})/({YEAR})(?::(\w+))?(?![\w/]|[.,]\d)",
            lambda m: f"{cardinal(int(m[1]))} kautta {cardinal(int(m[2]), ending_case(m[3]) or 'nom')}",
        )

    def _law(self, m: re.Match[str]) -> str:
        name = (
            "pykälä" if m[3] == "§" else "momentti" if m[3].startswith("mom") and not m[3].startswith("momen") else ""
        )
        case = ending_case(m[4]) or ("nom" if name else nth_case(f" {m[3]}", 0))
        forms = {
            "pykälä": ("pykälä", "pykälä", "pykälää", "pykälä"),
            "momentti": ("momentti", "momenti", "momenttia", "momentti"),
        }
        word = inflect(forms[name], case) if name else m[3]
        letter = f" {m[2].strip()}" if m[2] else ""
        return f"{ordinal(int(m[1]), case)}{letter} {word}" + " " * after(m)[:1].isalnum()

    # Amounts: a number with a unit, a currency or a short million.

    def _amounts(self) -> Iterable[Step]:
        sign = r"(?:(?<![\w\d)–-])(?P<sign>[-−–+±]))?"
        yield (
            rf"(?<![\w.,/])(?P<money>[€$£]) ?(?P<n>{N})(?: ?(?P<big>{BIGS}))?(?!\w|[.,]\d)",
            lambda m: self._amount(m, None, m["big"], m["money"], None),
        )
        yield (
            rf"{FREE}(\d+[,.]\d\d) ?/ ?(kg|l|kpl|pkt|plo|hlö|m²|m2|rs|prk)(?!\w)",
            lambda m: f"{self._price(m[1], 'euro')} {PER.get(m[2]) or 'per ' + m[2]}",
        )
        yield (
            rf"{FREE}(\d+) ?(x )?/ ?(vrk|pv|vko|kk)(?!\w)",
            lambda m: f"{cardinal(int(m[1]))} {'kertaa ' if m[2] else ''}{PER[m[3]]}",
        )
        yield (
            rf"(?<![\w.,/-])[-−–]({N}){DASH}([-−–+])({N})(?: ?(°C|°))?(?!\w|[.,]\d)",
            lambda m: (
                f"miinus {say(m[1], 'ela', 'pilkku')} {SIGNS.get(m[2], 'miinus ')}{say(m[3], 'ill', 'pilkku')}"
                + (f" {noun(UNITS[m[4]], 'par')}" if m[4] else "")
            ),
        )
        # Inches of screens and tyres.
        yield (
            rf"{FREE}({N}) ?(?:[\"”″]|'')(?= ?-?(näy|tv|TV|läp|telev|moni|van|reng|renk|kann|putk)?)",
            lambda m: (
                f"{say(m[1], 'gen' if m[2] else 'nom', 'pilkku')} {'tuuman' if m[2] else 'tuumaa'}"
                if m[2]
                or not re.search(r"[\"”″“„]|''", m.string[: m.start()] + m.string[m.end() :])
                or re.search(
                    r"(?i)(?<!\w)(?:tv|televisio|näyttö|monitori|kannettava|pyörä|polkupyörä|renkaat|vanteet) $",
                    before(m),
                )
                else None
            ),
        )
        yield (
            rf"{FREE}(\d+),[-–](?: ?€)?(?: ?/ ?({longest_first(PER)}))?(?!\w)",
            lambda m: self._units(m[1], "euro") + (f" {PER[m[2]]}" if m[2] else ""),
        )
        yield (
            r"(?<=\d) ?C(?![\w+#-])",
            lambda m: " celsiusastetta" if re.search(r"\d,\d$|(?i:lämp|aste|pakka|kuum)[^.!?]*$", before(m)) else None,
        )
        yield (
            rf"{LOOSE}(?<![-−–])(\d+,\d\d) euroa(?!\w)",
            lambda m: self._price(m[1], "euro"),
        )
        # "5 € - 20 €", "10 °C–15 °C".
        yield (
            rf"{LOOSE}(?P<n>{N}) ?(?P<unit>{MONEYS}|{UNIT}){DASH}(?P<m>{N}) ?(?P<other>{MONEYS}|{UNIT})(?!\w)",
            lambda m: (
                f"{say(m['n'], 'ela', 'pilkku')} {noun(self._name(m['unit']), 'ela')} "
                f"{say(m['m'], 'ill', 'pilkku')} {noun(self._name(m['other']), 'ill')}"
                if value(m["n"]) < value(m["m"])
                else None
            ),
        )
        yield (
            (
                rf"{FREE}{sign}(?:(?P<low>{N}){DASH})?(?P<n>{N})\s?(?P<big>{BIGS})?(?:(?<=\w)|(?<=\.))"
                rf"\s?(?P<unit>{MONEYS}|{UNIT})"
                rf"(?P<per>\s?/\s?(?:{longest_first(PER)}|[a-zäö]{{3,}})(?![^\W_]|[²³])(?:/(?:kk|v|vko|vrk|pv)(?!\w))?"
                rf"|\s?/\s?\d+ ?(?:g|ml|km|m)(?!\w))?{COLON}?"
            ),
            lambda m: self._amount(m, m["low"], m["big"], m["unit"], m["sign"]),
        )
        yield (
            rf"{FREE}{sign}(?:(?P<low>{N}){DASH})?(?P<n>{N})\s?(?P<big>{BIGS}){COLON}?",
            lambda m: self._amount(m, m["low"], m["big"], None, m["sign"]),
        )

    def _name(self, unit: str) -> str:
        return MONEY.get(unit) or UNITS[unit]

    def _amount(self, m: re.Match[str], low: str | None, big: str | None, unit: str | None, sign: str | None) -> Said:
        groups_ = m.groupdict()
        written, per = m["n"], groups_.get("per")
        if self._no_unit(m, big, unit):
            return None
        rest = after(m)
        # "28v mies" is a man of 28 years.
        if unit in ("v", "v.") and (
            person := re.match(
                rf" ?-?(?!\w+(?:t|ja|jä|ia|iä|ita)(?!\w))((?:hetero)?(?:{'|'.join(DATA['persons'])})\w*)", rest
            )
        ):
            said = compound(int(value(written)[0]), noun("vuotias", nth_case(f" {person[1]}", 0)))
            return said + " " * (rest[0] not in " -")
        if unit in ("v", "v.") and (
            re.match(" (?:nuoret|lapset|miehet|naiset|pojat|tytöt|henkilöt|oppilaat|opiskelijat|asiakkaat)", rest)
            or (
                re.search(r"(?i)(?<!\w)(?:yli|alle) $", before(m))
                and re.match(" (?:saa|pääs|ilm|maks|voi|puoleen)", rest)
            )
        ):
            return (f"{cardinal(int(low))}–" if low else "") + compound(int(value(written)[0]), "vuotiaat")
        stop = unit and unit[-1] == "." and SENTENCE.match(rest)
        case = ending_case(groups_.get("ending"))
        if not case:
            if unit:
                grown = is_one(written) and not low and CHANGED.search(before(m))
                case = "gen" if grown or (is_measured(rest) and not per) or re.match("-[a-zäö]{3}", rest) else "nom"
            else:
                case = noun_case(m.string, m.end())
            if big in ("miljoonan", "miljardin", "tuhannen"):
                case = "gen"
        single = is_one(written) and not low
        said = self._number(m, low, written, case, unit)
        if big:
            size = BIG[big]
            forms = next(forms for forms in SIZES.values() if forms[0] == size)
            word = inflect(forms, "par" if case == "nom" and not single else case)
            said = word if single else said + (" " if size != "tuhat" or "," in written else "") + word
        if unit:
            name = self._name(unit)
            cents = value(written)[1]
            if name in ("euro", "dollari", "punta") and len(cents) == 2 and case == "nom" and not low and not big:
                said = self._price(written, name)
            else:
                said += " " + noun(name, "par" if case == "nom" and (big or not single) else case)
            if per:
                if so_many := re.search(r"(\d+) ?(\w+)", per):
                    where = "abl" if unit in MONEY else "ade" if so_many[2] == "km" else "ine"
                    said += f" {cardinal(int(so_many[1]), where)} {noun(UNITS[so_many[2]], where)}"
                    per = ""
                for other in re.findall(r"[^\s/]+", per):
                    table = PER if unit in MONEY or other in TIMES else PER_AMOUNT
                    said += f" {table.get(other) or PER.get(other) or 'per ' + other}"
        if sign:
            said = SIGNS.get(sign, "miinus ") + said
        return said + ("." if stop else " " * rest[:1].isalnum())

    def _price(self, written: str, name: str) -> str:
        """Say "2,50" as "kaksi euroa viisikymmentä senttiä"."""
        whole, cents = value(written)
        if not whole and cents:
            return self._units(cents, "sentti")
        said = self._units(str(whole), name)
        return said + (f" {self._units(cents, 'sentti')}" if cents else "")

    def _no_unit(self, m: re.Match[str], big: str | None, unit: str | None) -> bool:
        """Whether a letter after a number is no unit: "Kotitie 21 A", "luokka 5 A", "5 K"."""
        glued = bool(re.search(r"\d\.?[^\W\d]", m[0]))
        # "5A-luokka" is a class.
        if unit in ("A", "E", "V", "L") and re.match("-[a-zäö]", after(m)):
            return True
        # "2019 MM" is a championship.
        if unit == "MM" and not glued:
            return True
        # "4K" is a kind of picture.
        if big == "K" and not unit and len(m["n"]) == 1:
            return True
        if big in ("t", "k", "K", "M") and not unit:
            return not glued or big in ("t", "M")
        if unit in ("A", "V", "E", "L", "c", "W", "s", "h", "l", "m", "g", "t", "p.", "°"):
            if STREET.search(before(m)):
                return True
            if unit.isupper() and re.search(r"[^\W\d]-$", before(m)):
                return True
            if unit in ("A", "V", "E", "L", "c", "p.") and not m.groupdict().get("per"):
                electric = r"(?i)sulak|virta|jännit|akku|laturi|patteri|pistor"
                return not glued and not (
                    unit in "AV" and (re.search(electric, before(m) + after(m)) or m["n"] in ("12", "24", "220", "230"))
                )
        return unit in ("v", "v.") and len(m["n"]) == 4 and m["n"][:2] in ("19", "20")

    def _number(self, m: re.Match[str], low: str | None, written: str, case: str, unit: str | None) -> str:
        """The number of an amount, or both of a range: "kolmesta viiteen"."""
        if low:
            if re.match(r" väli", after(m)):
                return f"{say(low, 'gen', 'pilkku')} ja {say(written, 'gen', 'pilkku')}"
            if case != "nom":
                return f"{say(low, case, 'pilkku')}–{say(written, case, 'pilkku')}"
            return f"{say(low, 'ela', 'pilkku')} {say(written, 'ill', 'pilkku')}"
        if written in ("1,5", "1.5") and unit in ("h", "v", "v.", "kk", "vko", "vk", "vrk", "pv"):
            return inflect(HALF, case) + "toista"
        return say(written, case, "pilkku")

    def _ages(self) -> Iterable[Step]:
        yield rf"{FREE}(\d{{2,3}}) ?-?v\.?[- ]?(juhl[a-zäö]+)", lambda m: compound(int(m[1]), "vuotis" + m[2])
        # "5:ssäkin".
        yield (
            rf"{FREE}({N})[:’'](n|ss[aä]|st[aä]|ll[aä]|lt[aä]|lle)(kin|kaan|kään)(?!\w)",
            lambda m: say(m[1], ending_case(m[2])) + m[3],
        )
        # "90-l. lapsi", "1900-l. alussa".
        yield rf"{FREE}(\d\d|{YEAR})-l\.(?= )", lambda m: compound(int(m[1]), "luvun")
        yield r"(?<!\w)Q([1-4])[/ ](20\d\d)(?![\w/])", lambda m: f"Q {cardinal(int(m[1]))} {cardinal(int(m[2]))}"
        yield (
            rf"{FREE}(\d{{1,3}})-v\.?(?!\w)",
            lambda m: compound(int(m[1]), "vuotiaat" if re.search("(?i)(?:yli|alle) $", before(m)) else "vuotias"),
        )

    # Ordinals, compounds and other numbers.

    def _ordinals(self) -> Iterable[Step]:
        # "1.-6. luokat", "5. ja 6. luokan", "joka 5. suomalainen".
        yield (
            rf"{LOOSE}(\d{{1,4}})\.?{DASH}(\d{{1,4}})\.(?= [{LOW}])",
            lambda m: (
                f"{ordinal(int(m[1]), nth_case(m.string, m.end()))}–{ordinal(int(m[2]), nth_case(m.string, m.end()))}"
                if int(m[1]) < int(m[2])
                else None
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,4}})\.(?=(?: ?,? (?:ja|tai|sekä) |, )\d{{1,4}}\. [{LOW}])",
            lambda m: (
                ordinal(int(m[1]), nth_case(m.string, m.string.index(". ", m.end()) + 1)) if m[1] != "0" else None
            ),
        )
        yield (
            r"(?<![\w.,/])(?:([1-9])\.?[-–])?([1-9])\.?-(luokkala\w+|luokkai\w+)",
            lambda m: (f"{self._joining(int(m[1]))}–" if m[1] else "") + self._joining(int(m[2])) + m[3],
        )
        yield rf"{LOOSE}([1-9]\d{{0,3}})\. ?(?=[{LOW}]{{2}})", self._nth
        # "500. NHL-maalinsa": a new sentence seldom starts with such a form.
        yield (
            rf"{LOOSE}([1-9]\d{{0,3}})\. (?=[{HIGH}]{{2,}}-[{LOW}]+(?:ns[aä]|nn[ei]|ss[aä]|ll[aä]|st[aä]|lle)(?!\w))",
            lambda m: (
                None
                if re.fullmatch(YEAR, m[1]) or LABEL.search(before(m))
                else ordinal(
                    int(m[1]), "gen" if re.match(r"\S+ns[aä](?!\w)", after(m)) else noun_case(m.string, m.end() - 1)
                )
                + " "
            ),
        )
        yield (
            rf"(?<=[{LOW}] )([1-9]\d{{0,3}})\.(?=\s*$|\s+[{HIGH}])",
            lambda m: (
                ordinal(int(m[1]), "nom" if found[1] else "tra") + "."
                if (found := re.search(r"(?i)(?<!\w)(?:(sijoitu\w+ (?:oli|on))|sijoittu[ia]\w*) $", before(m)))
                else None
            ),
        )
        yield (
            (
                rf"{FREE}([1-9]\d{{0,3}}):?(nnen|sen|s|nten[aä]|nneksi|nness[aä]|nnest[aä]|nteen|nnell[aä]"
                r"|nnelt[aä]|nnelle|nen|sess[aä]|sest[aä]|sell[aä]|selle|seen|sen[aä]|seksi)(?!\w)"
            ),
            lambda m: (
                None if m[2] == "s" and ":" not in m[0] else ordinal(int(m[1]), NTH_ENDINGS.fullmatch(m[2]).lastgroup)
            ),
        )

    def _joining(self, number: int) -> str:
        """An ordinal ahead of "luokkalainen"."""
        return {1: "ensimmäis", 2: "tois"}.get(number) or ordinal(number)

    def _nth(self, m: re.Match[str]) -> Said:
        if case := after_case(m.string, m.end() - 1):
            return f"{ordinal(int(m[1]), case)} "
        word = next_word(m.string, m.end() - 1) or re.match(r"\w+", after(m))[0]
        # The stop ends a short sentence of a list: "vaihe 5. ja sitten".
        if LABEL.search(before(m)) and case_of(word) is None:
            return None
        if word.startswith("luokkalai"):
            return ordinal(int(m[1]))
        number = int(m[1])
        # A list in a sentence: "jotka 1. tulivat; 2. menivät".
        if before(m)[-2:] == "; " or re.match(
            rf"[^.!?\n]{{0,200}}; {number + 1}\. ", m.string[m.end() : m.end() + 210]
        ):
            return f"{cardinal(number)}, "
        if number > 1900 and not case_of(word):
            return None
        if word.endswith("t") and number < 3 and not word.endswith(("nut", "nyt")):
            return ordinal(number, "gen")[:-1] + "t "
        return ordinal(number, nth_case(m.string, m.end() - 1) if " " in m[0] else nth_case(f" {word}", 0)) + " "

    def _compounds(self) -> Iterable[Step]:
        """Say "5-vuotias", "90-luvulla", "7-22-vuotiaat" and "18-kertainen" as one word."""
        yield (
            (
                rf"{LOOSE}(?:(\d{{1,4}})(?:-vuotiaa\w*|-)?{DASH})?(\d{{1,6}}|[1-9]\d{{0,2}} \d{{3}})[-–‑] ?"
                rf"([{LOW}]{{3,}}(?:-?[{LOW}]+)*)"
            ),
            self._compound,
        )
        yield (
            (
                rf"{LOOSE}(\d{{1,4}}) "
                r"((?:vuotia[ait]|astei[ns]|kertai[ns]|prosenttii?[ns]|vuoti[ns]|henkii?[ns]|kerroksi[ns])\w+)"
            ),
            self._apart,
        )
        yield (
            rf"{LOOSE}(\d{{1,4}})[-–](ja|tai) (?=\d{{1,4}}[-–‑][{LOW}])",
            lambda m: f"{cardinal(int(m[1]))}- {m[2]} ",
        )

    def _apart(self, m: re.Match[str]) -> str:
        """A compound written as two words: "150 asteisessa"."""
        return compound(int(m[1]), m[2])

    def _compound(self, m: re.Match[str]) -> Said:
        number, second = int(m[2].replace(" ", "")), m[3]
        head = f"{cardinal(int(m[1]))}–" if m[1] else ""
        if is_compound(second):
            return head + compound(number, second)
        if m[1]:
            return None
        said = cardinal(number)
        return f"{said}-{second}" if len(second) > 2 else None

    def _glued(self, m: re.Match[str]) -> Said:
        """Digits right after letters: "A4", "COVID-19:n", "suomi24", "TK081702"."""
        written = m[1]
        said = (
            digits(written)
            if len(written) > 4 or written[0] == "0"
            else cardinal(int(written), ending_case(m[2] or m[3]) or "nom")
        )
        return f" {said}" + (":" + m[2] if m[2] and not ending_case(m[2]) else "")

    def _numbers(self) -> Iterable[Step]:
        # Marks of schools: "9+", "8-", and "3,8/5".
        yield (
            r"(?<![\w.,/–-])(\d{1,4})([+-])(?=[.,;)]|$| (?!(?:ja|tai|–|-) ?\d|\d))",
            lambda m: f"{cardinal(int(m[1]))} {SUMS[m[2]]}" if int(m[1]) < 11 or m[2] == "+" else None,
        )
        yield (
            rf"{FREE}(\d+,\d+) ?/ ?(\d+(?:,\d+)?)(?![\w/]|[.,]\d)",
            lambda m: f"{say(m[1])} kautta {say(m[2])}",
        )
        yield (
            rf"{FREE}(\d{{1,3}}(?: \d{{3}})+|\d+)/(\d{{1,4}})(?:/(\d{{1,4}}))?(?!\w|/\d|[.,]\d)",
            lambda m: " kautta ".join(say(part.replace(" ", "")) for part in m.groups() if part),
        )
        yield (
            rf"{FREE}(\d+(?:\.\d+)+)\.(\d+)(?!\w){COLON}?",
            lambda m: " piste ".join(
                [*(say(part) for part in m[1].split(".")), say(m[2], ending_case(m["ending"]) or "nom")]
            ),
        )
        yield (
            rf"{LOOSE}(?P<low>{N}){DASH}(?P<n>{N})(?!\d|[.,:/]\d){COLON}?",
            self._range,
        )
        yield (
            rf"(?<![\w.,:/)])(?<!\d )(?P<sign>[-−–+±])(?P<n>{N})(?![\w/]|[.,:]\d)",
            lambda m: SIGNS.get(m["sign"], "miinus ") + say(m["n"], noun_case(m.string, m.end())),
        )
        yield rf"(?:(?<![\w.,/])|(?<=\.\.))(?<!\d:)(?P<n>{N})(?!\d){COLON}?", self._plain

    def _range(self, m: re.Match[str]) -> Said:
        low, high = m["low"], m["n"]
        if low[0] == "0" and len(low) > 1:
            return None
        if re.match(r" väli", after(m)):
            return f"{say(low, 'gen')} ja {say(high, 'gen')}"
        if value(low) >= value(high):
            return f"{say(low)} {say(high)}"
        word = next_word(m.string, m.end())
        if (
            LABEL.search(before(m))
            or re.search(r"(?i)(?:sivut|numerot|nrot|s\.) ?$", before(m))
            or not word
            or word in ADVERBS
        ):
            return f"{say(low)} viiva {say(high, ending_case(m['ending']) or 'nom')}"
        if (case := case_of(word)) == "gen":
            return f"{say(low, case)}–{say(high, case)}"
        return f"{say(low, 'ela')} {say(high, 'ill')}"

    def _plain(self, m: re.Match[str]) -> Said:
        written, ending = m["n"], m["ending"]
        if ending:
            case = ending_case(ending)
            if not case:
                return None if ending == "stä" else say(written)
            return say(written, case) + " " * after(m)[:1].isalnum()
        case = self._case(m, written)
        # "1,5 vuoden" is "puolentoista vuoden".
        if written in ("1,5", "1.5") and re.match(" (?:tun|vuo|kuukau|viik|päiv)", after(m)):
            return inflect(HALF, case) + "toista"
        return say(written, case)

    def _case(self, m: re.Match[str], written: str) -> str:
        """The case of a number alone, from the noun after it."""
        ahead = before(m)
        if YEAR_BEFORE.search(ahead) and re.fullmatch(YEAR, written):
            return "nom"
        if LABEL.search(ahead) or STREET.search(ahead):
            return "nom"
        word = next_word(m.string, m.end())
        # "viiden jälkeen", "kymmeneen asti".
        if (late := after_case(m.string, m.end())) and written.isdigit():
            return late
        case = case_of(word)
        if written == "1" and word.endswith(tuple(DATA["single"])):
            return "nom"
        if not case and re.search("[aä]$", word) and PARTITIVE_AHEAD.search(ahead):
            return "par"
        # "Suomessa 2015 alkaneen": a year has no noun after it, unless that is one that people count.
        if re.fullmatch(r"1[7-9]\d\d|20[0-4]\d", written) and not word.startswith(COUNTED):
            return "nom"
        if case:
            return case
        if re.search(r"(?i)(?<!\w)(?<!\d )(?<!vartti )(?:yli|alle) $", ahead) and not word:
            return "gen" if value(written)[0] < 1000 else "nom"
        return "nom"

    def _free_units(self) -> Iterable[Step]:
        """Units without a number: "montako km", "€/kk"."""
        yield (
            rf"(?<![\w/])(€|eur|snt|km|kg|m²|m2)/({longest_first(PER)})(?![^\W_]|[²³])",
            lambda m: f"{noun(self._name(m[1]), 'par')} {PER[m[2]]}",
        )
        yield (
            r"(?<![\w./-])(€|%|kpl|km|kg|cm|mm|kWh|m²|m2|m3|m³|km/h|vrk|rkl|tl|kk|vko|°C)(?::([a-zäö]{1,5}))?(?![\w/²³]|\.\w)",
            lambda m: noun(self._name(m[1]), ending_case(m[2]) or "par") if m[2] or before(m)[-1:] == " " else None,
        )


def noun_day(name: str, case: str) -> str:
    """The name of a day of the week in a case."""
    if name.endswith("viikko"):
        return inflect((name, name[:-2] + "o", name + "a", name), case)
    return inflect((name, name, name + "ta", name), case) if case != "ill" else name + "hin"
