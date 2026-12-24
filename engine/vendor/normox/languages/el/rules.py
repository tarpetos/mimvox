"""Greek: 1, 3, 4, hundreds and thousands agree with the noun in gender and case, ordinals and number letters too."""

import json
import re
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step


def key(word: str) -> str:
    """A word in small letters and without accents: "ΩΡΕΣ" and "ώρες" are one."""
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))


def keys(words: Iterable[str]) -> set[str]:
    return {key(word) for word in words}


DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
FORMS = {name: forms.split("|") for name, forms in DATA["forms"].items()}
UNITS = {written: FORMS[name] for name, names in DATA["units"].items() for written in names}
MONEY = {written: FORMS[name] for name, names in DATA["money"].items() for written in names}
PHRASES = DATA["phrases"] | {short.replace(". ", "."): said for short, said in DATA["phrases"].items()}
BIG, PER, MONTHS, DAYS, WORDS = DATA["big"], DATA["per"], DATA["months"], DATA["days"], DATA["words"]
NUMBERED, NEAR, ENGLISH = DATA["numbered"], DATA["near"], DATA["english"]
ENDERS = set(DATA["enders"])
MANY = {key(word): gender for gender, words in DATA["nouns"].items() for word in words}
ONE = {key(word): gender for gender, words in DATA["ones"].items() for word in words}
GENITIVES, ADVERBS, STOP = keys(DATA["genitives"]), keys(DATA["adverbs"]), keys(DATA["stop"])
WOMEN = keys(DATA["women"])
MODIFIERS = tuple(keys(DATA["modifiers"]))
CASES = {
    **dict.fromkeys(keys(DATA["nominative_before"]), "n"),
    **dict.fromkeys(keys(DATA["accusative_before"]), "a"),
    **dict.fromkeys(keys(DATA["genitive_before"]), "g"),
    "των": "g",
}
ARTICLES = {"τους": "m", "στους": "m", "τον": "m", "στον": "m", "τις": "f", "στις": "f", "τα": "n", "στα": "n"}
ARTICLES |= {"οι": "m", "στη": "f", "στην": "f", "τη": "f", "την": "f"}
COUNTED_BEFORE = keys(DATA["counted_before"])
FULL_MONTHS = [
    *("Ιανουαρίου", "Φεβρουαρίου", "Μαρτίου", "Απριλίου", "Μαΐου", "Ιουνίου"),
    *("Ιουλίου", "Αυγούστου", "Σεπτεμβρίου", "Οκτωβρίου", "Νοεμβρίου", "Δεκεμβρίου"),
]
VOWELS = {"α": "αά", "ε": "εέ", "η": "ηή", "ι": "ιίϊΐ", "ο": "οό", "υ": "υύϋΰ", "ω": "ωώ"}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def loose(words: Iterable[str]) -> str:
    """Words with or without their accents: capitals have none."""
    return "|".join(
        "".join(f"[{VOWELS[c]}]" if c in VOWELS else re.escape(c) for c in word)
        for word in sorted(keys(words), key=len, reverse=True)
    )


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{loose(NEAR[kind])})(?!\w){rest}$")


# A number: "1.200.000", "1 200 000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3}){1,5}(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3}){1,4}(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,5}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# Marks after a letter that is a number, ahead of a short year and after minutes.
MARK = "['’΄´`′ʹ‘΄]"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º˚²³″])|(?![\w²³]|-\w|\.\w))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or name.isupper())})"
MONEYS = rf"(?:{longest_first(MONEY)})(?!\w|-[^\W\d_])"
BIGS = rf"(?:{longest_first(BIG)})(?!\w)(?!\sτων)"
PERS = rf"(?:\.?\s?/\s?({longest_first(PER)})(?!\w))?"
LONG_MONTHS = [
    name for name in MONTHS if len(name) > 5 or name in {"μαη", "μαης", "μαιο", "μαιος", "μαιου", "ιουνη", "ιουλη"}
]
LONG_MONTH = rf"(?i:{loose(LONG_MONTHS)})(?!\w)"
MONTH = rf"(?:{LONG_MONTH}|(?i:{loose(set(MONTHS) - set(LONG_MONTHS))})(?!\w)\.?)"
YEAR = r"(?:1\d|20)\d\d"
DAY = rf"(?:{longest_first(DAYS)})"
FULL_DAY = r"(?i:δευτ[έε]ρα|τρ[ίι]τη|τετ[άα]ρτη|π[έε]μπτη|παρασκευ[ήη]|σ[άα]ββατο|κυριακ[ήη])"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
HALF_DAY = r"\s?\.?((?:[πμ]\.\s?μ\.?|[πμ]μ\.?|ΠΜ|ΜΜ|[Πμ]\.Μ\.|Μ\.Μ\.|pm|am|PM|AM)(?!\w))"
SAID_HALVES = {"π": "προ μεσημβρίας", "a": "προ μεσημβρίας", "μ": "μετά μεσημβρίαν", "p": "μετά μεσημβρίαν"}
PART_OF_DAY = re.compile(
    r"(?i)\s(?:τ[οα] )?(?:πρω[ίι]|μεσημ[έε]ρι|απ[όο]γευμα|βρ[άα]δυ|ξημερ[ώω]ματα|μεσ[άα]νυχτα|η [ώω]ρα|μετά τα)(?!\w)"
)
SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:είναι|το|ο|σας|μου|αριθμός|αρ|no|(?-i:[Α-ΩA-Z]{2}))\b[^\w\n]{0,3}){0,3}")
CALL = near("call", r"[^.!?\n]{0,35}")
RATED = near("rated", r"[^.!?\n]{0,20}")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
RACE = near("race", r"[^.!?\n]{0,30}")
VERSION = near("version", r"[ :]{0,2}")
# "Καμιά 300 γραμμάρια" is about so many.
ABOUT = {"10": "δεκ", "15": "δεκαπεντ", "20": "εικοσ", "30": "τριαντ", "40": "σαραντ", "50": "πενηντ", "60": "εξηντ"}
ABOUT |= {"70": "εβδομηντ", "80": "ογδοντ", "90": "ενενηντ", "200": "διακοσ", "300": "τριακοσ", "400": "τετρακοσ"}
ABOUT["500"] = "πεντακοσ"
CLOTHES = re.compile(r"(?i)(?<!\w)(?:μ[εέ]γ[εέ]θ\w+|νούμερο|νούμερα|size|sizes)[^.!?\n]{0,30}$")
WINDS = {"ΝΔ": "νοτιοδυτικά", "ΝΑ": "νοτιοανατολικά", "ΒΔ": "βορειοδυτικά", "ΒΑ": "βορειοανατολικά"}
# "Του υπουργού Υγείας, κ. Θάνου Πλεύρη".
OFFICE = re.compile(r"(?i)(?:υπουργού|προέδρου|δημάρχου|συμβούλου|επιτρόπου)(?!\w)[^.!?;:\n]{0,45}, $")
SEASON = re.compile(
    r"(?i)(?:σεζ[όο]ν|σχολικ|ακαδημα[ϊι]κ|αγωνιστικ|πρωταθλ|πρωτ[άα]θλ|κ[ύυ]πελλ|χρονι[άα]|league)[^.!?\n]{0,30}$"
)
SHOTS = re.compile(r"(?i)(?<!\w)(?:πέναλτι|τρίποντα|δίποντα|βολές|σουτ|εύστοχος|εύστοχη)(?: με| είχε)?[ :(]{1,2}$")
SHOTS_AFTER = re.compile(r"\s(?:δίποντα|τρίποντα|διπ\.|τριπ\.|βολές|σουτ|πέναλτι|τρόπαια|εντός πεδιάς)(?!\w)")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"(?i)\W{{0,3}}(?:{loose(NEAR['screen'])})(?!\w)")
TIMED = re.compile(r"(?i)(?<!\w)(?:για|επί|σετ των|πλανκ|διάλειμμα|πλύσιμο|στέγνωμα|\d['’′]) ?$")
SUMS_BEFORE = near("sums", r"[^.!?\n]{0,30}")
# "Πρόστιμο 500 ευρώ" is a fine of so much.
SUM_OF = near("sum_of", " ")
SIZE = near("size", r"[^.!?\n]{0,30}")
CLOCK = near("clock", r"(?:\s(?:το|τις|περίπου))?[ :(]{1,3}")
AFTER_DAY = re.compile(rf"(?:{FULL_DAY}|(?<!\d)\d\d?/\d\d?(?:/\d+)?)[ ,(-]{{1,3}}$")
ON_DAY = near("date", r"[ :,(]{1,3}")
IN_YEAR = re.compile(
    rf"(?i)(?:(?<!\w)(?:το|του|στο|[έε]τος|[έε]τους|[έε]τη|χρονι[άα]|{LONG_MONTH},?|[άα]νοιξη|καλοκα[ίι]ρι"
    r"|φθιν[όο]πωρο|χειμ[ώω]να|εκλογ[έε]ς|απ[όο]|μ[έε]χρι|[έε]ως|(?:19|20)\d\d (?:και|[ήη]|με)|εντ[όο]ς|Copyright|©)"
    r"(?: τ[οα]| περ[ίι]που)?|[(©]) ?$"
)
FEBRUARY_FRACTIONS = {"1/2", "1/3", "1/4", "3/4", "2/3", "1/5", "1/8"}
BOOK = rf"(?:(?i:{loose(DATA['books']['said'])})|{longest_first(DATA['books']['short'])})"
BIBLE = re.compile(rf"(?<!\w){BOOK} ?(?:[\d:,;\s–-]*[;,] ?)?$")
KINGS = re.compile(rf"(?<!\w)(?:({longest_first(DATA['queens'])})|({longest_first(DATA['kings'])})) $")
BARE_ENGLISH = {word for word in NEAR["english"] if word != "a"}

# "Της εικοστής ογδόης Οκτωβρίου": days of a month keep the old accent.
ORDINALS, OLD_ORDINALS, ROUND_ORDINALS = (DATA["numbers"][k] for k in ("ordinals", "old_ordinals", "round_ordinals"))
ARTICLE_ENDS = DATA["article_ends"]
ACCENTED = {"ος": "ός", "ου": "ού", "ο": "ό", "η": "ή", "ης": "ής", "α": "ά", "οι": "οί", "ες": "ές", "ους": "ούς"}
ACCENTED["ων"] = "ών"
ONES = ["", "ένα", "δύο", "τρία", "τέσσερα", "πέντε", "έξι", "επτά", "οκτώ", "εννέα", "δέκα", "έντεκα", "δώδεκα"]
TENS = ["", "", "είκοσι", "τριάντα", "σαράντα", "πενήντα", "εξήντα", "εβδομήντα", "ογδόντα", "ενενήντα"]
HUNDREDS = ["", "", "δια", "τρια", "τετρα", "πεντα", "εξα", "επτα", "οκτα", "εννια"]
AGREE = {
    1: {"mn": "ένας", "ma": "έναν", "mg": "ενός", "f": "μία", "fg": "μίας", "n": "ένα", "ng": "ενός"},
    3: {"m": "τρεις", "f": "τρεις", "n": "τρία", "g": "τριών"},
    4: {"m": "τέσσερις", "f": "τέσσερις", "n": "τέσσερα", "g": "τεσσάρων"},
}
HUNDRED_ENDS = {"mn": "οι", "ma": "ους", "f": "ες", "n": "α"}
SIZES = [(10**12, "τρισεκατομμύρι"), (10**9, "δισεκατομμύρι"), (10**6, "εκατομμύρι")]
HALVES = {
    "n": ["", "ενάμισι", "δυόμισι", "τριάμισι", "τεσσεράμισι"],
    "f": ["", "μιάμιση", "δυόμισι", "τρεισήμισι", "τεσσερισήμισι"],
    "m": ["", "ενάμιση", "δυόμισι", "τρεισήμισι", "τεσσερισήμισι"],
}
MORE_HALVES = ["πεντέμισι", "εξίμισι", "επτάμισι", "οκτώμισι", "εννιάμισι", "δεκάμισι", "εντεκάμισι", "δωδεκάμισι"]
HALVED = keys(DATA["halved"])
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
# The stems that grow together with the word after them: "τετράχρονη", "εικοσιπενταετία".
SHORT_STEMS = ["", "μονο", "δι", "τρι", "τετρα", "πεντα", "εξα", "επτα", "οκτα", "εννια", "δεκα", "εντεκα", "δωδεκα"]
LONG_STEMS = ["", "ενα", "δυα", "τρια", *SHORT_STEMS[4:10]]
TEN_STEMS = ["", "δεκα", "εικοσα", "τριαντα", "σαραντα", "πενηντα", "εξηντα", "εβδομηντα", "ογδοντα", "ενενηντα"]
GROWN = (
    r"(?:χρον|ετ(?!ών|ων|η(?!\w)|ος|ους)|[ώω]ρ(?!ες|ών|α(?!\w))|[ήη]μερ(?!ες|ών|α(?!\w))|μην(?!ες|ών|α(?!\w)|[ώω])"
    r"|λεπτ(?![άώ]|α(?!\w))|[όοώω]ροφ|θ[έε]σι"
    r"|κλιν|πλ(?:[όοήηάα])|σ[έε]λιδ|[άα]δ(?:α|ες|ας|ων)|[άα]ρ(?:ης|ηδες|α|ες|ι|ια|ικο|ικα|ηδων)|μελ[ήέ]|τομ|φυλλ|β[άα]θμι"
    r"|τροχ|κ[ύυ]λινδρ|στρεμμ|κιλ(?!ά|α(?!\w)|ώ)|στ[έε]ρ|μερ[ήέ]|μ[ελ]τρ(?!α|ω)|ποντ(?!οι|ους))"
)
ROMAN_LETTERS = str.maketrans("ΙΧ", "IX")
GREEK_VALUES = {"α": 1, "β": 2, "γ": 3, "δ": 4, "ε": 5, "στ": 6, "ϛ": 6, "ζ": 7, "η": 8, "θ": 9, "ι": 10, "κ": 20}
LATIN_TWINS = str.maketrans("ABEZHIK", "ΑΒΕΖΗΙΚ")
SUMS = (
    dict.fromkeys("-−–", "μείον")
    | dict.fromkeys("xXχΧ×*", "επί")
    | dict.fromkeys("÷/:", "διά")
    | {"+": "συν", "=": "ίσον", "≈": "περίπου", ">": "μεγαλύτερο από", "<": "μικρότερο από"}
    | {"≥": "μεγαλύτερο ή ίσο με", "≤": "μικρότερο ή ίσο με"}
)
SITES = r"gr|com|net|org|info|eu|cy|io|edu|gov|tv|me|uk|de|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
# Men with an ending that women and things have too: "φοιτητές", "αγώνες". Accents tell "πίτες" from "κριτές".
MEN = re.compile(
    r"\w+(?:(?<!κ)τές|κριτές|παικτές|[ιυέή]στες|[ώι]τες|ώνες|ματίες|τορες|τήρες|άντες|οντες|άκτες|έκτες|έπτες|ήτες|είς)"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def ended(m: re.Match[str], group: int) -> str | None:
    """The ending that the writer gave to a day: "12ης"."""
    ending = re.match(r"(?:[ -]{0,2}(?=[ηή]ς)|-?)([ηή][ςν]?)(?!\w)", m.string[m.end(group) :])
    return ending[1] if ending else None


def many(word: str) -> tuple[str, str] | None:
    """The gender and the case ("" when unclear) of a noun or adjective after a number above one."""
    low = key(word)
    case = "g" if low.endswith("ων") else "a" if low.endswith("ους") else "n" if low.endswith("οι") else ""
    if low in MANY:
        return MANY[low], case
    if case:
        return "n" if case == "g" else "m", case
    if low.endswith("ηδες") or MEN.fullmatch(word.lower()):
        return "m", ""
    return "f" if low.endswith(("ες", "εις")) else "n", ""


def single(word: str) -> tuple[str, str]:
    """The same after one."""
    low = key(word)
    if low in GENITIVES or low.endswith("ου"):
        return "f" if low[-1] in "ας" and low not in {"μηνα", "αιωνα", "ετους", "μερους", "μηνος"} else "m", "g"
    if low in ONE:
        return ONE[low], "a" if ONE[low] == "m" else ""
    if low.endswith(("ος", "ης", "ας")):
        return "m", "n"
    if low.endswith(("ες", "οι", "εις", "ων")):
        return many(word) or ("n", "")
    return "f" if low[-1] in "αη" and not low.endswith("μα") else "n", ""


def noun(text: str, *, one: bool = False) -> tuple[str, str, str] | None:
    """Gender, case and the word itself of what is counted, past other numbers and adverbs."""
    row = re.match(r"(?:\s?(?:,|και|ή|έως|με|ως|μέχρι|[-–])\s?\d[\d.,]*)+", text)
    text = text[row.end() :] if row else re.sub(r"^\s?[«“\"(]?(?=\w)", " ", text)
    clause = re.split(r"[^\w\s-]|[\d\n]", text)[0]
    for word in re.findall(r"\s([^\W\d_]+)", clause)[:4]:
        low = key(word)
        if low in STOP:
            return None
        if low in ADVERBS or word.endswith("ώς") or low in {"διεθνεις", "συνεχεις", "πληρεις", "εξης"}:
            continue
        found = single(word) if one else many(word)
        return (*found, low) if found else None
    return None


def governed(text: str) -> tuple[str, str, bool]:
    """Gender and case that the words before a number ask for, and whether the number opens the sentence."""
    clause = re.split(r"[.!?;·:\n]\s|\n", text)[-1]
    words = re.findall(r"[^\W\d_]+|\d+", clause)
    for word in reversed(words[-4:]):
        low = key(word)
        if low in CASES or low in ARTICLES:
            return ARTICLES.get(low, ""), CASES.get(low, "a"), False
        if low.endswith(("ηκαν", "νται", "νταν")):
            return "", "n", False
        if not (low.isdigit() or low in {"η", "εως"} or low.startswith(MODIFIERS)):
            return "", "", False
    return "", "", not words


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,000)(?:\.\d+)?", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands among English words: Latin names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead} {follows}"
    words = re.findall(r"[a-z']+", around.lower())
    return not re.search("[Ͱ-Ͽ]", around) and sum(word in BARE_ENGLISH for word in words) > 1


def greek_number(letters: str) -> int:
    """The number of letters: "ΙΒ" is 12. Zero when the letters are none."""
    low = letters.translate(LATIN_TWINS).lower()
    tens = GREEK_VALUES[low[0]] if len(low) > 1 and low[0] in "ικ" else 0
    ones = GREEK_VALUES.get(low[1:] if tens else low, 0)
    return tens + ones if ones and (not tens or ones < 10) else 0


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._endings()
        yield from self._letters()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def prepare(self, text: str) -> str:
        """The sign "&" is one of two words here, the shared code knows only the first."""
        return re.sub(r" +(και|and) +", r" \1 ", super().prepare(text))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "αρ. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    # ---- places ----

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|<3+(?!\d)|&#\s?\d+;|(?<!\w)[A-Za-z0-9-]+_[A-Za-z0-9_-]+"
            ),
            lambda m: m[0],
        )
        yield rf"(?<![\w.])(?:{longest_first(PHRASES)})(?!\w)", lambda m: PHRASES[m[0]]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "είκοσι τέσσερα επτά"
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        # The government gazette: "ΦΕΚ 101/Α/19-6-2021", "ΦΕΚ Β΄ 85/2019".
        series, day = rf"((?:τεύχος\s|τ\.\s?)?)([ΑΒΓΔA-B]|[Α-Ω]{{3}}){MARK}?", r"(\d\d?)([-./])(\d\d?)\{}(\d{{4}}|\d\d)"
        yield (
            rf"(?<=ΦΕΚ )(\d+)[ /]?{series}(?:[ /]?{day.format(5)}|[/ ]({YEAR}))?(?![\w/])",
            lambda m: self._gazette([m[1], m[2], m[3]], m),
        )
        yield (
            rf"(?<=ΦΕΚ ){series}[ /]?(\d+)(?:[ /]{day.format(5)}|[/ ]({YEAR}))?(?![\w/])",
            lambda m: self._gazette([m[1], m[2], m[3]], m),
        )
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "αστερίσκος", "#": "δίεση"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])\(?(?:\+|00(?=[1-9]))\s?(30|357|[1-9]\d{0,2})\)?[ ./-]*"
                r"((?:\(\d+\))?[ ./-]*\d[\d ./-]{5,13}\d)(?!\w)"
            ),
            lambda m: f"συν {self._spell(m[1])}, {self._groups(m[2])}",
        )
        # "ΑΔΑ: 7Ξ9Χ4653Π8-ΧΩΗ" is a code of letters and digits.
        yield (
            r"(?<=ΑΔΑ[: ])\s?(?=\S*\d)([Α-ΩA-Z\d]{8,12})(?=-[Α-ΩA-Z\d]{3}(?!\w))",
            lambda m: (
                " " * (m[0][0] == " ")
                + " ".join(self._groups(part) if part.isdigit() else part for part in re.findall(r"\d+|\D+", m[1]))
            ),
        )
        # Numbers in Greece have ten digits and start with 2 or 69, 800, 801.
        yield (
            (
                r"(?<![\w.,/:-])(?=(?:[ ./()-]{0,3}\d){10}(?!\d))"
                r"\(?(?:2[1-8]|69|80[01])\d{0,3}\)?(?:[ ./-]{0,3}\d){5,8}(?!\w|[.,/-]\d)"
            ),
            lambda m: self._groups(m[0]) if not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) else None,
        )
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if (len(re.sub(r"\D", "", m[0])) > 3 and CODE.search(before(m)))
                or (len(re.sub(r"\D", "", m[0])) in {4, 5, 6, 7, 8} and self._is_call(m))
                else None
            ),
        )
        yield r"(?<!\w)(?:911|999)(?!\w|[.,]\d)", lambda m: self._spell(m[0]) if CALL.search(before(m)) else None
        # A bank card, an account and two telephones side by side.
        yield r"(?<![\w-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)", lambda m: self._groups(m[0])
        yield (
            r"(?<!\w)([A-Z]{2})(\d\d(?: ?\d{4}){5}(?: ?\d{1,4})?)(?!\w)",
            lambda m: f"{m[1]} " + ", ".join(map(self._spell, re.findall(r"^\d\d|\d{1,4}", m[2].replace(" ", "")))),
        )
        yield (
            r"(?<=\d{10}) (?=(?:2[1-8]|69)\d{8}(?!\d))|(?<=\d{3} \d{4}) (?=(?:2[1-8]\d|69\d) \d{3} \d{4}(?!\d))",
            lambda _: ", ",
        )
        # A postal code: "104 34 Αθήνα".
        yield START + r"\d{3} \d\d(?=,? [Α-ΩΆ-Ώ]|\s*$)" + END, lambda m: self._groups(m[0])
        yield START + r"\d{3}[- ]\d{3}[- ]\d{4}" + END, lambda m: self._groups(m[0])

    def _dates(self) -> Iterable[Step]:
        # "7/15 δίποντα", "πέναλτι 7/15".
        yield (
            START + r"(\d\d?)/(\d\d?)" + END,
            lambda m: self._shots(m) if SHOTS.search(before(m)) or SHOTS_AFTER.match(after(m)) else None,
        )
        # "24/03-21:30".
        yield (
            START + rf"(\d\d?)/(\d\d?)(?:/({YEAR}|\d\d))?\s?[-–|]\s?{HOUR}[:.]{MINUTES}" + END,
            lambda m: f"{said}, {self._clock(m[4], m[5], m)}" if (said := self._date(m[1], m[2], m[3], m)) else None,
        )
        year = rf"(?:(?:,?\s(?=του\s)|,?\s|-)((?:του\s)?{YEAR})(?![\w%]|[.,/:-]\d))?"
        written = r"(?:\s?-?\s?(?:ης|ής|η|ή|ην))?"
        yield (
            rf"(?<![\w-])({DAY}|{FULL_DAY})\.?{DASH}({DAY}|{FULL_DAY})(?!\w)\.?",
            lambda m: f"{self._day(m[1])} έως {self._day(m[2])}",
        )
        yield (
            rf"(?<![\w-])({DAY})(?!\w)(?:\.(?=\s*(?:[,(;:]|$)|\s?[α-ωά-ώ])|[.,:]?(?=\s?\d\d?(?:[/:.]\d|\s?[-–]\s?\d\d?(?!\d)|\s{MONTH})))",
            lambda m: self._day(m[1]),
        )
        # "Τετ. 6 οδοντίατρος", "Πεμ 8, Σαβ 9". "Παρ. 6" may be a paragraph.
        yield (
            (
                r"(?<![\w-])(?:(Δευτ?|Τρι?|Τετ|Π[εέ]μπ?|Σ[αά]β|Κυρ)\.(?=\s\d\d?(?![\d%]|[.,]\d))"
                rf"|(Δευ|Τρι|Τετ|Π[εέ]μ|Παρ|Σ[αά]β|Κυρ)(?=\s\d\d?(?:[,;)]|\s*$|{HALF_DAY}|\s(?:στις|και|το)(?!\w))))"
            ),
            lambda m: self._day(m[1] or m[2]),
        )
        # "Στις 1/2" is the first: one day.
        yield (
            rf"(?i)(?<!\w)([στ])(τ?)ις (?=0?1(?:[/.-](?:0?[1-9]|1[0-2])(?!\d)|\s?{MONTH}))",
            lambda m: ("την " if m[1] == "τ" else "Την " if m[1] == "Τ" else None) if not m[2] else f"{m[1]}την ",
        )
        yield (
            r"(?<![\d./-])(?<![A-Za-z])((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1], m),
        )
        yield (
            START + rf"(\d\d?)(?:([/.])(\d\d?))?(?:\2({YEAR}|\d\d))?({DASH}|\s(?:έως|εως|ως|με|μέχρι|και)\s(?:τις\s)?)"
            rf"(\d\d?)([/.])(\d\d?)(?:\7({YEAR}|\d\d))?(?:\.(?=\s?[α-ωά-ώ,)]))?(?!\w|[.,/:-]?\d)",
            self._date_range,
        )
        yield (
            (
                rf"(?:{START}|(?<=[α-ωά-ώ])|(?<=[A-Za-z])(?=[\d/.]+[/.]\d{{4}})|(?<=\d/)(?=\d\d?[-/.]))"
                rf"(\d\d?)\s?([-–/.])\s?(\d\d?)\s?(?:\2|(?<=\d)[-–](?=\d{{4}}))\s?({YEAR}|\d\d)(?![^\W_]|[.,:/-]\d)"
            ),
            lambda m: None if len(m[4]) == 2 and VERSION.search(before(m)) else self._date(m[1], m[3], m[4], m),
        )
        yield (
            START + r"(\d\d?)/(\d\d?)(?![^\W_]|[.,:/-]\d|\s?[%€])",
            lambda m: self._date(m[1], m[2], None, m) if self._is_day(m) else None,
        )
        yield (
            START + rf"(\d\d?)\.(0[1-9]|1[0-2])(\.)?(?![^\W_]|[.,:/-]?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._date(m[1], m[2], None, m)
                if (
                    m[3]
                    or re.search(rf"(?i){FULL_DAY}[ ,(]+$", before(m))
                    or (m[1][0] == "0" and not (m[2] == "10" and CLOCK.search(before(m))))
                    or re.search(r"(?i)(?<!\w)σ?την $", before(m))
                    or (int(m[1]) > 24 and (ON_DAY.search(before(m)) or PART_OF_DAY.match(after(m))))
                    or (int(m[1]) > 24 and re.match(r":\s", after(m)))
                )
                and not VERSION.search(before(m))
                else None
            ),
        )
        # "Την 1.9", "μέχρι τις 6.7", "στις 15.3".
        yield (
            START + rf"(\d\d?)\.([1-9])(?![^\W_]|[.,:/-]?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}|[xX×%]))",
            lambda m: (
                self._date(m[1], m[2], None, m)
                if (
                    re.search(rf"(?i)(?<!\w)(?:(?:μέχρι|έως|πριν) (?:την|τις)|{FULL_DAY},?|σ?την) $", before(m))
                    or (int(m[1]) > 12 and re.search(r"(?i)(?<!\w)στις $", before(m)))
                )
                and not self._is_counted(m)
                and not re.match(r"\s(?:στ|τοις)", after(m))
                else None
            ),
        )
        yield (
            r"(?<![\w-])(Ιαν|Φεβ|Απρ|Ιουν|Ιουλ|Αυγ|Σεπτ?|Οκτ|Νοε|Δεκ)\.?\s([1-9]|[12]\d|3[01])(?=[,;)]|\.?\s*$|\.\s)",
            lambda m: f"{self._say(m[2], 'f')} {self._month(m[1])}" if m[2] != "1" else f"πρώτη {self._month(m[1])}",
        )
        yield (
            START + rf"(0[1-9]|1[0-2])/({YEAR})" + END,
            lambda m: f"{FULL_MONTHS[int(m[1]) - 1]} {self._year(m[2])}",
        )
        yield (
            START + r"(0[1-9]|1[0-2])/([2-4]\d)" + END,
            lambda m: (
                f"{FULL_MONTHS[int(m[1]) - 1]} {self._year(f'20{m[2]}')}"
                if re.search(r"(?i)λ[ήη]ξης?[ :]{1,2}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){written}\s?({MONTH}){year}{DASH}(\d\d?){written}\s?({MONTH}){year}",
            lambda m: (
                f"{self._day_of(m[1], m, ended(m, 1))} {self._month(m[2])}{self._of(m[3])} έως "
                f"{self._day_of(m[4], m, ended(m, 4))} {self._month(m[5])}{self._of(m[6])}"
                if is_date(m[1], "1") and is_date(m[4], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?){written}(?:({DASH}|/)|(,\s|\s(?:και|ή|έως|εως|ως|με|μέχρι)(?:\sτις)?\s))"
            rf"(\d\d?){written}(\sτου)?\s?({MONTH}){year}",
            lambda m: (
                f"{self._day_of(m[1], m, ended(m, 1))}{m[3] or ' έως '}{self._day_of(m[4], m, ended(m, 4))}{m[5] or ''}"
                f" {self._month(m[6])}{self._of(m[7])}"
                if is_date(m[1], "1") and is_date(m[4], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)(\s?-?\s?(?:ης|ής|η|ή|ην|ας|α))?(?:\s?|-)({MONTH}){year}",
            lambda m: (
                f"{self._day_of(m[1], m, m[2])} {self._month(m[3])}{self._of(m[4])}" if is_date(m[1], "1") else None
            ),
        )
        yield (
            rf"(?<![\w-])({MONTH})(?:(\s|{DASH})({MONTH}))?(\sτου)?\s({YEAR})(?![\w%]|[.,/:-]\d)",
            lambda m: (
                self._named_month(m[1], m)
                + (f" έως {self._named_month(m[3], m)}" if m[3] else "")
                + f"{m[4] or ''} {self._year(m[5])}"
                if not m[2] or m[2].strip()
                else None
            ),
        )
        short = longest_first(DATA["short_months"])
        yield rf"(?<!\w)(?<!\w-)(?:{short})\.(?!\w)", lambda m: self._named_month(m[0], m)
        yield (
            rf"(?<!\w)(?:EURO|Euro) ({YEAR}|[1-7])(?!\w|[.,]\d)",
            lambda m: f"{m[0][:4]} {self._year(m[1])}" if not SUMS_BEFORE.search(before(m)) else None,
        )
        # "'15", "’60-’70".
        yield (
            rf"(?<![\w'’‘\"]){MARK}\s?(\d\d)(?!\w|{MARK}|[.,:]\d)",
            lambda m: (
                self._say(m[1])
                if m[1][0] != "0"
                else self._year(f"20{m[1]}")
                if re.search(r"\w[ (–-]{1,3}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"({YEAR})(?:({DASH})|/)({YEAR}|\d\d)(?!\w|[.,/:-]\d)",
            self._years,
        )
        yield (
            START + rf"({YEAR})(?![\w%]|[.,/:]\d|\s?[-–—]\s?\d|[-–—][^\W\d_]|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: self._year(m[1]) if IN_YEAR.search(before(m)) and not self._is_counted(m) else None,
        )
        yield (
            START + r"(\d{1,4})(?=\s?[πμΠΜ]\.\s?Χ\.?)",
            lambda m: self._say(m[1]),
        )

    def _times(self) -> Iterable[Step]:
        time = rf"{HOUR}\s?[:.]{MINUTES}"
        yield (
            rf"(?<!\w)({longest_first(DATA['books']['short'])})\s?(?=\d{{1,3}}[:,]\s?\d+(?!\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})))",
            lambda m: f"{DATA['books']['short'][m[1]]} ",
        )
        # "13/10 17:00" would sound like one number.
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            (
                r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)"
                rf"{END}(?!\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            lambda m: self._verses(m[1], m[2]) if BIBLE.search(before(m)) else None,
        )
        yield (
            START
            + rf"{HOUR}(?:([:.]){MINUTES}(?!\d))?(?:{HALF_DAY})?(?:{DASH}|\s(?:έως|εως|ως|με|μέχρι|και)\s(?:τις\s)?)"
            rf"{HOUR}(?:([:.]){MINUTES})?(?:{HALF_DAY})?(?!\w|[.,:/]?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + rf"{HOUR}:{MINUTES}:{MINUTES}(?:{HALF_DAY})?" + END,
            lambda m: (
                self._hours(m[1], m[2])
                + (f" και {self._some(m[3], 'sec')}" if int(m[3]) else "")
                + (f" {self._half_day(m[4], after(m))}" if m[4] else "")
                if m[4] or ((CLOCK.search(before(m)) or AFTER_DAY.search(before(m))) and not RACE.search(before(m)))
                else None
            ),
        )
        # No clock has 49 hours.
        yield (
            START + r"(2[5-9]|[3-5]\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._some(m[1], 'min')} και {self._some(m[2], 'sec')}"
                if RACE.search(before(m)) or re.search(r"(?i)(?:χλμ\.?|km|χιλιόμετρα) σε $", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (f"{self._say(m[1], 'f')} {'ώρα' if int(m[1]) == 1 else 'ώρες'}, " if int(m[1]) else "")
                + f"{self._some(m[2], 'min')} και {self._some(m[3], 'sec')}"
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._some(m[1], 'min')} και {self._decimal(int(m[2]), m[3])} δευτερόλεπτα"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"{time}(?:{HALF_DAY})",
            lambda m: f"{self._clock(m[1], m[2], m)} {self._half_day(m[3], after(m))}",
        )
        yield (
            START + rf"{HOUR}(?:{HALF_DAY})",
            lambda m: f"{self._clock(m[1], None, m)} {self._half_day(m[2], after(m))}",
        )
        yield (
            rf"(?:{START}|(?<=\| )|(?<=[α-ωά-ώ])(?=\d\d:)){HOUR}:{MINUTES}" + END,
            lambda m: (
                self._clock(m[1], m[2], m)
                if re.search(r"(?i)(?<!\w)(?:στις|στην|ώρα) $", before(m))
                or not (RATIO.search(before(m)) or re.search(rf"(?i)(?<!\w)(?:{loose(NEAR['score'])}) $", before(m)))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\.{MINUTES}(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock(m[1], m[2], m)
                if (CLOCK.search(before(m)) or PART_OF_DAY.match(after(m)) or AFTER_DAY.search(before(m)))
                and not re.search(r"(?i)(?<!\w)(?:από|τα|στα|των|έως|μέχρι|περίπου) $", before(m))
                and not VERSION.search(before(m))
                else None
            ),
        )
        yield (
            START + r"([1-9]|1[0-2]) (και|παρά|παρα) (\d\d?)(?!\w|[.,:/-]\d)",
            lambda m: (
                f"{self._say(m[1], 'f')} {'παρά' if m[2] != 'και' else 'και'} {self._minutes(m[3])}"
                if CLOCK.search(before(m)) and int(m[3]) < 60 and not noun(after(m))
                else None
            ),
        )
        # "Στις 8 το βράδυ", "ώρα 9", "3 το μεσημέρι".
        yield (
            START + rf"{HOUR}(?:{DASH}{HOUR})?" + END,
            lambda m: (
                (f"{self._say(m[1], 'f')} έως " if m[2] else "") + self._say(m[2] or m[1], "f")
                if PART_OF_DAY.match(after(m))
                or (re.search(r"(?i)(?<!\w)(?:ώρα|ωρα|κατά τη|κατά τις|η ώρα)[ :]{1,2}$", before(m)))
                or (
                    re.search(r"(?i)(?<!\w)(?:στις|στη|στην|τις|από) $", before(m))
                    and re.match(r"\s(?:και (?:μισή|τέταρτο)|παρά)(?!\w)", after(m))
                )
                else None
            ),
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5ος", "21ης", "33χρονη", "20ετία", "43ων", "11άδα"."""
        ends = longest_first(DATA["endings"])
        yield (
            START + rf"(\d{{1,4}})\s?(?:-|–)\s?(\d{{1,4}})(?:-?)({ends})(?!\w)",
            lambda m: f"{self._nth(m[1], DATA['endings'][m[3]])} έως {self._nth(m[2], DATA['endings'][m[3]])}",
        )
        yield START + rf"(\d{{1,4}})(?:-?)({ends})(?!\w)", self._ending
        yield (
            START + r"(\d{1,3})\s(ος|ης|ου)(?!\w)",
            lambda m: self._nth(m[1], DATA["endings"][m[2]]),
        )
        # "3μισι ώρες".
        yield (
            START + r"(\d\d?)\s?-?(?:και )?μ[ιί]σ[ιηή](?!\w)",
            lambda m: self._half(f"{m[1]},5", (noun(after(m), one=m[1] == "1") or "f")[0]),
        )
        yield START + r"(\d{1,4})-?ων(?!\w)", lambda m: self._say(m[1], "n", "g")
        places = DATA["ordinal_places"]
        yield (
            START + rf"(\d{{1,3}})[º°](?=\s?({loose(places['n'] + places['m'])})(?!\w))",
            lambda m: self._nth(m[1], self._agreed(m, "ο")),
        )
        yield (
            START + rf"(\d{{1,3}})\s?(?:[-–]|έως|με)\s?(\d{{1,3}})\s?-?((?i:{GROWN})[^\W\d_]*)",
            lambda m: f"{self._say(m[1])} έως {self._grown(m[2], m[3])}",
        )
        yield (
            START + rf"(\d{{1,3}})(?:-?|\s(?=χρον(?!ια|ων|ο|ών)))((?i:{GROWN})[^\W\d_]*)",
            lambda m: self._grown(m[1], m[2]),
        )
        yield (
            START + r"(\d{1,3})\s?[-–]\s?(\d{1,3})\s?['’′΄´](?![\w'’′]|\s?\d)",
            lambda m: f"{self._say(m[1])} έως {self._say(m[2])} λεπτά" if int(m[1]) < int(m[2]) else None,
        )
        # "Στο 89’".
        yield (
            rf"{START}(\d{{1,3}})(?:\s?\+\s?(\d))?(?:'|’|′|΄|´)(?![\w'’′]|\s?\d)",
            self._minute,
        )

    def _letters(self) -> Iterable[Step]:
        """Letters as numbers: "Β΄ Παγκόσμιος", "Γ' Λυκείου", "Κωνσταντίνος ΙΑ΄"."""
        yield rf"(?<![\w.])([ΑΒ]){MARK}?\s?Π\.?\s?Π(?:\.|(?!\w))", self._world_war
        yield (
            rf"(?<![\w.'’΄´`‘])([ΑΒΓΔΕΖΗΘABEZHα-ηστ]|ΣΤ|στ|[ΙΚI](?:ΣΤ|[ΑΒΓΔΕΖΗΘABEZH])?){MARK}(?!\w(?!υκείου|υμνασίου|ημοτικού))",
            self._letter,
        )
        yield (
            r"(?<!\w)([ΑΒΓΔ])(?=\s(?:Παγκ[όο]σμι|τάξη|Τάξη|Λυκείου|Γυμνασίου|Δημοτικού|Βοήθει|κατηγορίας|φάση|Φάση|Αθηνών|Εθνική|Κύκλος|Υπηρεσιακ|εξάμηνο|τρίμηνο)\w*)",
            self._letter,
        )

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        yield (
            rf"(?<![\w.,])([-−–])?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                self._amount(m[3], m[4], m[5], m[2], m, m[6])
                if not re.search(r"\d\s?$", before(m)) and m[2] != "ε"
                else None
            ),
        )
        yield (
            rf"{START}({N})(?:\s?{MONEYS})?(?:{DASH}({N}))?{big}\s?({MONEYS}){PERS}",
            lambda m: self._amount(m[1], m[2], m[3], m[4], m, m[5]),
        )
        yield (
            rf"{START}([1-9]\d{{0,2}}(?:\.\d{{3}})+)\.(\d\d)\s?({MONEYS})",
            lambda m: self._amount(f"{m[1]},{m[2]}", None, None, m[3], m, None),
        )
        yield r"(?<!\w)€(?!\w)", lambda _: "ευρώ"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "δολάρια"
        yield (
            rf"(?<=[α-ωώ€])/({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if re.search(r"(?:ευρώ|€|ευρω|λεπτά|δολάρια|φορές|φορά|ώρες|άτομα|δόσεις|λίτρα)$", before(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        yield (
            START + rf"(?:(\d+)(?: |-(?=1/2)))?([1-9])/([2-9]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        # "1 στους 3", "7 στα 10".
        yield (
            START + r"(\d+)(?=\s(στους|στις|στα)\s(\d+)(?![:.]\d))",
            lambda m: (
                self._say(m[1], {"στους": "m", "στις": "f", "στα": "n"}[m[2]], "n") if int(m[1]) < int(m[3]) else None
            ),
        )
        # Laws: "ν. 4412/2016".
        yield (
            START + r"(\d{1,6})/((?:19|20)\d\d)" + END,
            lambda m: f"{self._say(m[1])} του {self._year(m[2])}",
        )
        yield (
            START + r"(\d{3,5})/(\d\d)" + END,
            lambda m: (
                f"{self._say(m[1])} του {self._year(f'{19 if int(m[2]) > 40 else 20}{m[2]}')}"
                if re.search(r"(?<!\w)(?:[νΝ]\.? ?|[Νν]όμο[ςυ]? |[πΠ]\.?[δΔ]\.? ?|Κ\.?Υ\.?Α\.? )$", before(m))
                else None
            ),
        )
        yield (
            START + r"1/(\d{2,5})" + END,
            lambda m: f"ένα προς {self._say(m[1])}" if RATIO.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} στα {self._say(m[2])}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} με {self._say(m[2])}"
                if re.search(r"(?i)πίεσ\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{self._say(m[1])} προς {self._number(m[2])}" if RATIO.search(before(m)) else None,
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[a-z] )(\d+)-(\d+)(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?<!\w)[A-Z][a-z]+ $", before(m)) and not self._is_counted(m) and len(m[1]) == 3
                else None
            ),
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)) or m[1] == "0")
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (int(m[1]) < 200 or SCORE.search(before(m)))
                and not (int(m[1]) < int(m[2]) and self._is_counted(m))
                else None
            ),
        )
        # "7/8 τρόπαια".
        yield (
            START + r"(\d\d?)/(\d\d?)(?=\s[^\W\d_]+)",
            lambda m: (
                f"{self._say(m[1])} στα {self._say(m[2])}"
                if int(m[1]) <= int(m[2]) and self._is_counted(m) and not re.match(r"\sΣυντ", after(m))
                else None
            ),
        )
        yield START + r"\d+(?:/\d+)+" + END, lambda m: " ".join(map(self._number, m[0].split("/")))

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "συν πλην "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "περίπου "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈])(?<![a-zα-ω]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xXχΧ*×/:+]) ?(?=[\d.,]+ ?=)", lambda m: f" {SUMS[m[1]]} "
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}|εκ\.?))?\s?[xXχΧ×*]\s?(?=\d)",
            lambda m: f" {UNITS.get(m[1], FORMS['cm'])[2]} επί " if m[1] else " επί ",
        )
        # "Ηλικίας 41,43 και 44 ετών".
        yield (
            START + r"([1-9]\d(?:,[1-9]\d)+)(?=\s(?:και|ή)\s[1-9]\d\s(?:ετών|χρονών|χρόνων)(?!\w))",
            lambda m: ", ".join(self._say(age, "n", "g") for age in m[1].split(",")),
        )
        yield START + r"(\d+[.,]\d+)[οo](?=\s?(?:χλμ|χιλ))", lambda m: self._number(m[1])
        yield (
            r"(?:(?<=χλμ )|(?<=χλμ\. )|(?<=χιλιόμετρα )|(?<=μέτρα ))([NΝBΒ][ΔAΑ])(?=\s(?:από|της|του|των)(?!\w))",
            lambda m: WINDS[m[1].translate(str.maketrans("NBA", "ΝΒΑ"))],
        )
        # "Μεγέθη έως 4X".
        yield (
            START + r"([2-9])[XΧ](?:L)?(?!\w)",
            lambda m: f"{self._say(m[1])} {m[0][1:]}" if CLOTHES.search(before(m)) else None,
        )
        # "3χ μπαταρίες".
        yield (
            START + r"(\d\d?)χ(?=\s[α-ωά-ώ]{3})",
            lambda m: self._say(m[1], *self._agree(m)[:2]) if self._is_counted(m) else None,
        )
        yield (
            START + r"(\d+) ?[xX×](?=\s[α-ωά-ώa-z(]|[^\w\s]|\s?$)",
            lambda m: "μία φορά" if m[1] == "1" else f"{self._say(m[1], 'f')} φορές",
        )
        yield r"(?:(?<=[^\W\d_] )|(?<=['’″] )|(?m:^))[xχ×] ?(?=\d)", lambda _: "επί "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "πάνω από "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "κάτω από "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "συν"
        yield r"[≥≤]\s?(?=\d)", lambda m: "τουλάχιστον " if m[0][0] == "≥" else "το πολύ "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals and what only stands before a number."""
        yield (
            rf"(?<![\w.])({longest_first(NUMBERED)})\s?(?=:?\s?\d)",
            self._numbered,
        )
        yield START + r"([2345])([DGdg])(?!\w)", lambda m: f"{self._say(m[1])} {'ντι' if m[2] in 'Dd' else 'τζι'}"
        yield START + r"([48])[KΚ](?!\w)", lambda m: f"{self._say(m[1])} κέι"
        yield START + r"(\d0)['’]?s(?!\w)", lambda m: self._say(m[1])
        yield (
            r"(?<!\w)([Cc][Oo][Vv][Ii][Dd]|[Κκ][Οο][Ββ][Ιι][Ντ]{1,2})\s?[-–]?\s?19(?!\d)",
            lambda m: f"{m[1]} δεκαεννέα",
        )
        yield (
            r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-ZΑ-Ω]{1,3}|[a-zα-ω])?(?!\w|-[α-ω])(?!,\d)",
            self._code,
        )
        # A heading: "1.1 Εισαγωγή".
        yield r"(?m)^(\d\d?\.\d\d?)\.?(?=\s[Α-ΩΆ-Ώ])", lambda m: self._points(m[1])
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d+)(?!\w|[.,]\d)",
            lambda m: self._points(m[1]) if VERSION.search(before(m)) else None,
        )
        yield (
            START + rf"(\d{{1,3}}\.0)(?!\w|[.,]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}|[x×*/-]))",
            lambda m: self._points(m[1]) if not self._is_counted(m) else None,
        )
        yield START + r"(480|720|1080|1440|2160)p(?!\w)", lambda m: f"{self._say(m[1])} πι"
        yield r"(?<![\w.'’&-])([IVXΙΧ]+)(?![\w'’΄&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            rf"(?i)(?<=καμιά |αμμιά )({longest_first(ABOUT)})(?=\s?[α-ωά-ώ€])(?!\s?αρ)",
            lambda m: f"{ABOUT[m[1]]}αριά",
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|''|’’|΄΄)(?=\s?-?(\w*))",
            lambda m: (
                f"{self._counted(m[1], FORMS['in'], m)}"
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not TIMED.search(before(m))
                and not re.search(r"(?:^|[\s(])(?:[\"”“„«]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\s?['’′΄]\s?(\d\d?)\s?(?:″|''|’’|΄΄|′′|[\"”])(?!\w)",
            lambda m: f"{self._some(m[1], 'min')} και {self._some(m[2], 'sec')}",
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d+)?)\s?(?:″|''|’’|΄΄|′′|(?<=\d)[\"”])(?!\w)",
            lambda m: (
                self._counted(m[1], FORMS["δεύτερο"], m)
                if (m[0][-1] not in '"”' or TIMED.search(before(m)) or (len(m[1]) > 3 and RACE.search(before(m))))
                and not re.search(r"(?:^|[\s(])(?:[\"”“„«]|,,|''|’’)[^\"”″’']*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT][BΒ])",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        # "26 εκ." is a size, "5 εκ. ευρώ" a sum.
        yield (
            rf"(?:{START}|(?<=\d[xXχΧ×])|(?<=[xXχΧ×] ))(?:({N}){DASH})?({N})\s?(?:εκ|ΕΚ)(?!\w)\.?(?!\sτων)",
            self._centimetres,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?{DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS})?"
                r"(?![A-Za-z\d]|[α-ωά-ώ]{1,2}(?!\w)|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield (
            rf"{START}({N})\+(?!\w)|{START}({N})\+(?=[α-ωά-ώ]{{3}})",
            lambda m: f"{self._plain(m, m[1] or m[2])} συν",
        )
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zα-ωά-ώ][/:-])|(?<=(?<!\w)[-−–+])|(?<=\d[xXχΧ×]))({N})(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "συν " if m[1] == "+" else "μείον " if re.search(r"(?:^|[^\n])$", before(m)) else None,
        )
        yield rf"(?<![\w.,])({N})\s?({BIGS})", self._big
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[α-ω][.,]))({N})(?!\d)", lambda m: self._plain(m, m[1])
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " τελεία "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        yield (
            rf"(?<![\w./-])(?:{longest_first(DATA['alone'])})(?![\w/-])",
            lambda m: UNITS[m[0]][1 if re.search(r"(?i)(?<!\w)(?:ανά|το|κάθε|ένα|\d+[οoº°]) $", before(m)) else 2],
        )
        yield r"(?<=\s)%(?!\w)", lambda _: "τοις εκατό"

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])(Αγ|αγ|ΑΓ)\.\s?(?=([Α-ΩΆ-Ώ][^\W\d_]+))",
            lambda m: f"{self._like(m[1], self._saint(m[2]))} ",
        )
        yield (
            rf"(?<![\w.])({'|'.join(DATA['directions'])})\.\s?(?=[Α-ΩΆ-Ώα-ωά-ώ][α-ωά-ώΑ-Ω]{{3}})",
            lambda m: f"{DATA['directions'][m[1]]}{ACCENTED[self._agreed(m, 'η')]} ",
        )
        yield (
            rf"(?<![\w.])({longest_first(DATA['before_names'])})\s?(?=[Α-ΩΆ-Ώ][α-ωά-ώ]{{2}})",
            lambda m: f"{DATA['before_names'][m[1]]} ",
        )
        # "Ο κ. Παππάς", "της κ. Παππά".
        yield r"(?<![\w.])κ\.\s?(?=([Α-ΩΆ-Ώ][^\W\d_]*))", self._mister
        yield (
            r"(?<!\w)συμπ(?:\.|/νου|εριλ\.)(?=\s(?:του\s)?(?:\d\d?\s?%\s)?(?:ΦΠΑ|Φ\.Π\.Α|φπα))",
            lambda _: "συμπεριλαμβανομένου",
        )
        yield r"(?<=ου )Γυμν\.", lambda _: "Γυμνασίου"
        yield r"(?<=[οόυύ] )αι\.", lambda _: "αιώνα"
        yield r"(?<=[οό]ς )αι\.", lambda _: "αιώνας"
        # "Ο Κων. Καραμανλής", "το Υπ. Παιδείας".
        yield (
            rf"(?<![\w.])({longest_first(DATA['cased'])})\s?(?=[Α-ΩΆ-Ώ][α-ωά-ώ]{{2}})",
            self._cased,
        )
        yield (
            rf"(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w)",
            self._word,
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "n", case: str = "a") -> str:
        """Unicode's table has "δεκατρεις" without its accent and knows no cases, so all words are made here."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        if not number:
            return "μηδέν"
        out = []
        for size, name in SIZES:
            count, number = divmod(number, size)
            if count:
                end = ("ου" if count == 1 else "ων") if case == "g" else "ο" if count == 1 else "α"
                stem = name if case != "g" else name.replace("ύρι", "υρί")
                out.append(f"{self._small(count, 'n', case)} {stem}{end}")
        count, number = divmod(number, 1000)
        if count == 1:
            out.append("χιλίων" if case == "g" else "χίλι" + HUNDRED_ENDS[self._form(gender, case)])
        elif count:
            out.append(f"{self._small(count, 'f', case)} {'χιλιάδων' if case == 'g' else 'χιλιάδες'}")
        if number:
            out.append(self._small(number, gender, case))
        return " ".join(out)

    @staticmethod
    def _form(gender: str, case: str) -> str:
        return gender + case if gender == "m" else gender

    def _small(self, number: int, gender: str, case: str) -> str:
        """Below a thousand."""
        out = []
        hundreds, rest = divmod(number, 100)
        if hundreds == 1:
            out.append("εκατόν" if rest else "εκατό")
        elif hundreds:
            end = HUNDRED_ENDS[self._form(gender, case)] if case != "g" else ""
            out.append(HUNDREDS[hundreds] + (f"κόσι{end}" if case != "g" else "κοσίων"))
        if rest > 19:
            out.append(TENS[rest // 10])
            rest %= 10
        if rest:
            teen = "δεκα" if rest > 12 else ""
            ones = rest - 10 if teen else rest
            said = ONES[ones]
            if ones in AGREE:
                forms = AGREE[ones]
                said = forms.get(gender + case) or (forms.get("g") if case == "g" else None) or forms.get(gender, said)
            if teen:
                # "δεκατρείς" is one word and needs its accent, "δεκαέξι" has it.
                said = {"τρεις": "τρείς"}.get(said, said)
            out.append(teen + said)
        return " ".join(out)

    def _nth(self, digits: str | int, ending: str, *, old: bool = False) -> str:
        """An ordinal; all its parts take the ending."""
        number = int(digits)
        if not 0 < number < 2000:
            return self._say(number)
        out = []
        for size in (1000, 100, 10):
            if number >= size and (size > 10 or number > 19):
                out.append(ROUND_ORDINALS[str(number // size * size)] + ACCENTED[ending])
                number %= size
        names = OLD_ORDINALS if old else ORDINALS
        if number > 12:
            out.append(names[10] + ending)
            number -= 10
        if number:
            ending = {"η": "α", "ης": "ας"}.get(ending, ending) if old and number == 2 else ending
            out.append(names[number] + ending)
        return " ".join(out)

    def _spell(self, digits: str) -> str:
        return " ".join(self._say(digit) for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        out: list[str] = []
        for part in re.findall(r"\d+", written):
            if len(part) < 5:
                out.append(part)
                continue
            groups = [part[at : at + 3] for at in range(0, len(part), 3)]
            if len(groups[-1]) == 1:
                groups[-2:] = [groups[-2] + groups[-1]]
            out += groups
        return ", ".join(map(self._spell, out))

    def _decimal(self, whole: int, decimals: str, gender: str = "n", case: str = "a") -> str:
        if not decimals.strip("0"):
            return self._say(whole, gender, case)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        parts = self._spell(decimals) if len(decimals) > 3 else " ".join(["μηδέν"] * zeros + [self._say(decimals)])
        return f"{self._say(whole, 'n', case)} κόμμα {parts}"

    def _number(self, written: str, gender: str = "n", case: str = "a") -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        return self._decimal(*parse(written), gender, case)

    def _half(self, written: str, gender: str) -> str | None:
        """Halves: "2,5 ώρες" is "δυόμισι ώρες"."""
        whole, decimals = parse(written)
        if decimals != "5" or not 0 < whole < 13:
            return None
        return HALVES[gender][whole] if whole < 5 else MORE_HALVES[whole - 5]

    def _points(self, version: str) -> str:
        return " τελεία ".join(self._groups(part) if part[0] == "0" else self._say(part) for part in version.split("."))

    @staticmethod
    def _named(name: list[str], number: str, case: str) -> str:
        """The form of a unit: singular after one."""
        whole, decimals = parse(number)
        one = whole == 1 and not decimals.strip("0")
        if case == "g":
            return name[3 if one else 4]
        if case == "a" and len(name) > 5:
            return name[5 if one else 6]
        return name[1 if one else 2]

    def _case(self, m: re.Match[str]) -> str:
        """The case of a unit after a number."""
        ahead = before(m)
        # Only after a number that sounds the same in every case.
        if re.search(r"(?i)(?<!\w)μεταξύ (?:\d?[025-9]|11) και $", ahead):
            return "g"
        _, case, opens = governed(ahead)
        return "n" if opens else case or "a"

    def _counted(self, written: str, name: list[str], m: re.Match[str]) -> str:
        case = self._case(m) if name[1] != "τοις εκατό" else "a"
        return f"{self._number(written, name[0], case)} {self._named(name, written, case)}"

    def _some(self, digits: str, unit: str) -> str:
        return f"{self._say(digits, UNITS[unit][0])} {self._named(UNITS[unit], digits, 'a')}"

    def _scaled(self, written: str, big: str, gender: str = "n", case: str = "a") -> str:
        """A number with its thousands or millions: "50κ", "2,5 εκατ."."""
        size = BIG[big]
        whole, decimals = parse(written)
        if size == 1000:
            if not decimals:
                return self._say(whole * 1000, gender, case)
            return f"{self._decimal(whole, decimals, 'n', case)} {'χιλιάδων' if case == 'g' else 'χιλιάδες'}"
        name = next(name for amount, name in SIZES if amount == size)
        one = whole == 1 and not decimals
        end = ("ου" if one else "ων") if case == "g" else "ο" if one else "α"
        name = name.replace("ύρι", "υρί") if case == "g" else name
        return f"{self._decimal(whole, decimals, 'n', case)} {name}{end}"

    def _agree(self, m: re.Match[str], *, one: bool = False) -> tuple[str, str, str]:
        """Gender and case of a number by the noun after it and the words before it, and the noun."""
        ahead = before(m)
        found = noun(after(m), one=one)
        gender, case, opens = governed(ahead)
        last = re.search(r"([^\W\d_]+)\.?[ :]?$", ahead)
        if last and key(last[1]) in COUNTED_BEFORE:
            return "n", "a", ""
        if found:
            own = found[1]
            if own == "g" and case == "a" and gender and not one:
                # "τους 3 των ..." never gets here: the article wins over a noun that belongs elsewhere.
                own = "g" if not re.match(r"\s?των ", after(m)) else ""
            can_be_genitive = found[2].isascii() or found[2] in {"ευρω", "μηνα", "αιωνα"}
            if not own and case == "g" and not can_be_genitive and key(ahead[-5:]) != " των ":
                case = ""
            if not (own or case):
                verb = re.match(r"\s\S+ (?:\S+ )?[^\W\d_]+(?:ουν|αν|νται|νε)(?!\w)", after(m))
                case = "n" if opens or verb else "a"
            if own == "a" and case == "g" and one:
                own = "g"
            return found[0], own or case, found[2]
        # "3 από τις 4", "4 από τους 10".
        if part := re.match(r"\s(?:από|απ’|απ') (τους|τις)(?!\w)", after(m)):
            gender = ARTICLES[part[1]]
        # "158 ψήφους υπέρ και 121 κατά".
        elif re.search(r"\d ψήφ(?:ους|οι|ων)(?!\w)[^.!?\n]*$", ahead):
            gender = "f"
        return gender or "n", case or "a", ""

    # ---- dates and times ----

    @staticmethod
    def _month(name: str) -> str:
        """The month after a day. A short name gets its end."""
        low = key(name).rstrip(".")
        return FULL_MONTHS[MONTHS[low] - 1] if len(low) < 5 and low != "μαη" else name.rstrip(".")

    def _named_month(self, name: str, m: re.Match[str]) -> str:
        """A month without a day: "τον Ιαν." is "τον Ιανουάριο"."""
        low = key(name).rstrip(".")
        if len(low) > 5 or low in {"μαης", "μαιος", "μαιο", "μαιου", "μαη"}:
            return name.rstrip(".")
        said = FULL_MONTHS[MONTHS[low] - 1]
        ahead = re.search(r"([^\W\d_]+) $", before(m))
        end = ARTICLE_ENDS.get(key(ahead[1]), "") if ahead else ""
        if end == "ου" or re.search(r"(?:\d|τέλη|αρχές|μέσα) ?$", before(m)):
            return said
        stem = {"Μαΐου": "Μάι", "Αυγούστου": "Αύγουστ"}.get(said) or said[:-3] + "ι"
        accents = {
            "αρι": "άρι",
            "αρτι": "άρτι",
            "ιλι": "ίλι",
            "ουνι": "ούνι",
            "ουλι": "ούλι",
            "μβρι": "μβρι",
            "ωβρι": "ώβρι",
        }
        for plain, accented in accents.items():
            if stem.endswith(plain):
                stem = stem.removesuffix(plain) + accented
                break
        stem = stem.replace("τεμβρι", "τέμβρι").replace("οεμβρι", "οέμβρι").replace("κεμβρι", "κέμβρι")
        return stem + ("ο" if end == "ο" or key(ahead[1] if ahead else "") in {"απο", "για", "σε", "μεχρι"} else "ος")

    @staticmethod
    def _day(name: str) -> str:
        return DAYS.get(name, name)

    def _year(self, year: str) -> str:
        return self._say(year)

    def _of(self, year: str | None) -> str:
        """The year after a month, with the "του" of the writer."""
        return f" {'του ' if year[0] == 'τ' else ''}{self._year(year[-4:])}" if year else ""

    def _day_of(self, day: str, m: re.Match[str], ending: str | None = None) -> str:
        """A day ahead of its month: a count, but "πρώτη" and what has an ending or an article for one day."""
        ahead = re.search(r"(?<!\w)([^\W\d_]+) $", before(m))
        article = ARTICLE_ENDS.get(key(ahead[1])) if ahead else None
        if ending:
            return self._nth(day, "ης" if ending[-1] == "ς" else "η", old=True)
        if article in {"η", "ης"} and key(ahead[1] if ahead else "") not in {"μια", "μιας"}:
            return self._nth(day, article, old=True)
        return "πρώτη" if int(day) == 1 else self._say(day, "f")

    def _date(self, day: str, month: str, year: str | None, m: re.Match[str]) -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        return f"{self._day_of(day, m)} {FULL_MONTHS[int(month) - 1]}{self._of(year)}"

    def _is_day(self, m: re.Match[str]) -> bool:
        """Whether "28/2" is a date: most are, unless it is a fraction, a class or a part of a count."""
        ahead = before(m)
        if not is_date(m[1], m[2]) or re.search(r"(?i)(?<!\w)(?:πίεση|αρ\.|αριθμ|ν\.|οδός|τάξη)\W*(?:\w+ )?$", ahead):
            return False
        if m[0] in FEBRUARY_FRACTIONS and (
            key(ahead[-4:]) in {"και ", " η "}
            or (self._is_counted(m) if re.search(r"(?i)στις $", ahead) else noun(after(m), one=True))
        ):
            return False
        if ON_DAY.search(ahead) or re.search(rf"{DAY}\.?[ ,(]+$", ahead):
            return m[0] not in FEBRUARY_FRACTIONS or not re.match(r"\s(?:των|του|της)\s", after(m))
        if m[0] in FEBRUARY_FRACTIONS or RATED.search(ahead) or (m[2] == "10" and int(m[1]) <= 10):
            return False
        return bool(re.search(r"\($", ahead)) or not self._is_counted(m)

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, sign, month, year, joint, last, last_sign, last_month, last_year = m.groups()
        dotted = "." in {sign, last_sign}
        if not is_date(last, last_month) or not is_date(day, month or "1") or (dotted and len(last_month) < 2):
            return None
        if not month and (not joint.strip() or m[0] in FEBRUARY_FRACTIONS or (dotted and not last_year)):
            return None
        if dotted and not (year or last_year) and (int(last_month) > 12 or not ON_DAY.search(before(m))):
            return None
        if not dotted and not last_year and not month and self._is_counted(m):
            return None
        first = self._date(day, month, year, m) if month else self._day_of(day, m)
        end = self._date(last, last_month, last_year, m)
        return f"{first}{' έως ' if not joint.strip().isalpha() and ' ' not in joint.strip() else joint}{end}"

    def _years(self, m: re.Match[str]) -> str | None:
        first, dash, last = m[1], m[2], m[3]
        if len(last) == 2:
            follows = (int(first) + 1) % 100 == int(last)
            if not follows and (not dash or int(last) <= int(first[2:])):
                return None
            return f"{self._year(first)} {'' if follows else 'έως '}{self._say(last)}"
        if int(last) <= int(first) or (not dash and int(last) - int(first) > 9):
            return None
        joint = " έως " if dash and not (int(last) - int(first) == 1 and SEASON.search(before(m))) else " "
        return self._year(first) + joint + self._year(last)

    def _verses(self, chapter: str, verses: str) -> str:
        rows = [
            " έως ".join(self._say(verse) for verse in re.findall(r"\d+", row)) for row in re.split(r"\s?,\s?", verses)
        ]
        return f"{self._say(chapter)}, " + " και ".join(filter(None, [", ".join(rows[:-1]), rows[-1]]))

    def _minutes(self, digits: str) -> str:
        return "τέταρτο" if int(digits) == 15 else self._say(digits)

    def _clock(self, hour: str, minutes: str | None, m: re.Match[str]) -> str:
        """A time: "8:30" is "οκτώ και μισή", "18:30" "δεκαοκτώ και τριάντα"."""
        case = "g" if re.search(r"(?i)(?<!\w)των $", before(m)) else "a"
        number, rest = int(hour), int(minutes or 0)
        midnight = number in {0, 24}
        # "Στην 13:00" has the article of one o'clock.
        if number == 13 and re.search(r"(?i)(?<!\w)σ?την? $", before(m)):
            number = 1
        said = self._say(12 if midnight else number, "f", case)
        if rest == 30 and number < 13:
            said += " και μισή"
        elif rest == 15 and number < 13:
            said += " και τέταρτο"
        elif rest:
            said += f" και {self._say(rest)}"
        if midnight and not rest and not PART_OF_DAY.match(after(m)):
            said += " τα μεσάνυχτα"
        # Without a word before it "15:00" would be a bare number.
        if minutes and not rest and not midnight and not CLOCK.search(before(m)) and not re.match(r"\s?[πμ]", after(m)):
            said += "" if PART_OF_DAY.match(after(m)) else " η ώρα"
        return said

    @staticmethod
    def _half_day(written: str, follows: str) -> str:
        said = SAID_HALVES[written[0].lower()]
        return said + ("." if written[-1] == "." and re.match(r"\s*(?:$|\n|\s[Α-ΩΆ-ΏA-Z«])", follows) else "")

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, half, last, last_sign, last_minutes, last_half = m.groups()
        marked = half or last_half or PART_OF_DAY.match(after(m))
        colon = ":" in {sign, last_sign}
        # "Κατά τις 9.30-10".
        if re.search(r"(?i)(?<!\w)σ?τις $", before(m)) and (minutes or last_minutes) in {"00", "15", "30", "45"}:
            marked = not self._is_counted(m)
        if not marked and not (minutes and last_minutes) and not (colon and (minutes or last_minutes)):
            hours = re.search(r"(?i)(?<!\w)(?:ώρες|ωράριο|ώρα|ανοιχτά|ανοικτά|λειτουργίας)[^.\d]{0,15}$", before(m))
            if not hours or minutes or last_minutes or self._is_counted(m):
                return None
        if not marked and not colon and not CLOCK.search(before(m)):
            quarters = (minutes or "0")[-1] in "05" and (last_minutes or "0")[-1] in "05"
            if not quarters or self._is_counted(m) or int(first) + int(last) < 6 or minutes == last_minutes == "50":
                return None
        said = re.search(r"\s(έως|εως|ως|με|μέχρι|και)( τις)?\s", m[0])
        joint = f" {said[1]}{said[2] or ''} " if said else " έως "
        spoken = [self._hours(first, minutes), self._hours(last, last_minutes)]
        halves = [half and self._half_day(half, "α"), last_half and self._half_day(last_half, after(m))]
        return joint.join(f"{hour} {part}" if part else hour for hour, part in zip(spoken, halves, strict=True))

    def _hours(self, hour: str, minutes: str | None) -> str:
        number, rest = int(hour), int(minutes or 0)
        said = self._say(number or 12, "f") if number != 24 else "δώδεκα"
        if not rest:
            return said + (" τα μεσάνυχτα" if number in {0, 24} else "")
        half = {30: "μισή", 15: "τέταρτο"}.get(rest) if number < 13 else None
        return f"{said} και {half or self._say(rest)}"

    # ---- what the steps say ----

    def _gazette(self, parts: list[str], m: re.Match[str]) -> str:
        """Its number, its series and its date, in the order of the writer."""
        names = DATA["letter_names"]
        words = [
            self._say(part)
            if part.isdigit()
            else "τεύχος"
            if part[0] == "τ"
            else names.get(part.translate(LATIN_TWINS), part)
            for part in parts
            if part
        ]
        if m[4]:
            words[-1] += f", {self._date(m[4], m[6], m[7], m) or ''}"
        return " ".join(words) + (f" του {self._year(m[8])}" if m[8] else "")

    def _shots(self, m: re.Match[str]) -> str | None:
        if int(m[1]) > int(m[2]):
            return None
        gender = "f" if re.match(r"\sβολές", after(m)) else "n"
        return f"{self._say(m[1], gender)} {'στις' if gender == 'f' else 'στα'} {self._say(m[2], gender)}"

    def _is_call(self, m: re.Match[str]) -> bool:
        """Whether digits are a short telephone number, not a year or a count."""
        return bool(
            CALL.search(before(m))
            and not re.fullmatch(r"(?:19|20)\d\d(?:-\d+)?", m[0])
            and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH})", after(m))
            and (not self._is_counted(m) or re.search(r"(?i)(?:τηλ|γραμμή)\S*:? ?$", before(m)))
        )

    @staticmethod
    def _is_counted(m: re.Match[str]) -> bool:
        """Whether a noun in the plural follows: "7/8 τρόπαια", but "2018 Σεπτέμβριος"."""
        word = re.match(r"\s([^\W\d_]+)", after(m))
        if not word or word[1][0].isupper():
            return False
        low = key(word[1])
        return low not in STOP and low.endswith(("ες", "α", "οι", "ους", "ων", "εις", "η")) and not low.endswith("ικα")

    def _ending(self, m: re.Match[str]) -> str | None:
        ending = DATA["endings"][m[2]]
        follows = re.match(rf"\s({LONG_MONTH})", after(m))
        # "2ας Μαΐου", but "τα 2α".
        if m[2] == "α" and not follows:
            return self._nth(m[1], "α")
        return self._nth(m[1], ending, old=bool(follows))

    def _grown(self, digits: str, word: str) -> str | None:
        """A number that grows together with a word: "33χρονη", "5ετής", "24ωρο", "11άδα"."""
        number, low = int(digits), key(word)
        if low.startswith(("αδ", "αρ")):
            return self._ten_of(number, word)
        if not 0 < number < 1000:
            return None
        accented = any(c in "άέήίόύώΐΰ" for c in word.lower())
        hundreds, rest = divmod(number, 100)
        if not rest:
            stem = "εκατοντα" if hundreds == 1 else HUNDREDS[hundreds] + "κοσα"
        elif rest < 13:
            stem = (SHORT_STEMS if not hundreds else [*LONG_STEMS, *SHORT_STEMS[10:]])[rest]
        elif rest < 20:
            stem = "δεκα" + LONG_STEMS[rest - 10]
        else:
            tens = "εικοσι" if rest // 10 == 2 and rest % 10 else TEN_STEMS[rest // 10]
            stem = tens + LONG_STEMS[rest % 10]
        if hundreds and rest:
            stem = ("εκατον" if hundreds == 1 else HUNDREDS[hundreds] + "κοσια") + stem
        if low.startswith("ετ") and number == 30:
            stem = "τριακοντα"
        if low.startswith("ημερ") and rest in {5, 15}:
            stem = stem.removesuffix("πεντα") + "πενθ"
        if low.startswith("χρον") and number == 1:
            stem = "ενα"
        word = re.sub("^[όο]ροφ", lambda o: ("ώ" if o[0][0] == "ό" else "ω") + "ροφ", word)
        if accented:
            return stem + word
        if low.startswith("ημερ"):
            return stem + "ή" + word[1:]
        if low.startswith("ετι"):
            return stem + "ετί" + word[3:]
        if low.startswith("πλ"):
            return stem + "πλ" + ACCENTED.get(word[2:], word[2:])
        last = max(stem.rfind(vowel) for vowel in "αιο")
        return stem[:last] + {"α": "ά", "ι": "ί", "ο": "ό"}[stem[last]] + stem[last + 1 :] + word

    @staticmethod
    def _ten_of(number: int, word: str) -> str | None:
        """Groups and ages: "11άδα", "50άρης", "100άδες"."""
        group = key(word).startswith("αδ")
        special = {(1, True): "μον", (2, True): "δυ", (2, False): "δυ", (3, True): "τρι", (3, False): "τρι"}
        special |= {(4, False): "τεσσ", (100, True): "εκατοντ", (100, False): "κατοστ", (1000, False): "χιλι"}
        special |= {(1000, True): "χιλι", (500, False): "πεντακοσ", (200, False): "διακοσ"}
        stem = special.get((number, group))
        if not stem:
            if number < 13:
                stem = SHORT_STEMS[number][:-1]
            elif number < 20:
                stem = "δεκα" + LONG_STEMS[number - 10][:-1]
            elif number < 100:
                tens = "εικοσι" if number // 10 == 2 and number % 10 else TEN_STEMS[number // 10]
                stem = (tens + LONG_STEMS[number % 10])[:-1]
            else:
                return None
        # "Καμιά 200αριά": the word has its accent at the end already.
        return stem + ("α" if key(word).startswith("αρια") else "ά") + word[1:]

    def _minute(self, m: re.Match[str]) -> str | None:
        """Minutes: "στο 89’" is a minute of a match, "για 45'" a time."""
        ahead = re.search(r"(?<!\w)([^\W\d_]+) $", before(m))
        if re.search(r"(?:^|[\s(«])['’‘][^'’‘]*$", before(m)):
            return None
        extra = f" συν {self._say(m[2])}" if m[2] else ""
        article = ARTICLE_ENDS.get(key(ahead[1])) if ahead else None
        if article in {"ο", "ου"}:
            return f"{self._nth(m[1], article)}{extra} {'λεπτού' if article == 'ου' else 'λεπτό'}"
        return f"{self._say(m[1])}{extra} {'λεπτό' if m[1] == '1' else 'λεπτά'}"

    @staticmethod
    def _agreed(m: re.Match[str], usual: str, follows: str | None = None) -> str:
        """The ending of an ordinal by the article before it or the noun after it."""
        ahead = re.search(r"(?<!\w)([^\W\d_]+) [«“\"]?$", before(m))
        if ahead and (end := ARTICLE_ENDS.get(key(ahead[1]))):
            return end
        word = re.match(r"\s?[«“\"(]?([^\W\d_]+)", after(m) if follows is None else follows)
        if not word or key(word[1]) in STOP or word[1] in DATA["fem_after_letter"]:
            return usual
        low = key(word[1])
        ends = {"ου": "ου", "ους": "ου", "εις": "ες", "ες": "ες", "ων": "ων", "οι": "οι", "ης": "ης", "εως": "ης"}
        for tail in sorted(ends, key=len, reverse=True):
            if low.endswith(tail):
                return ends[tail]
        gender, case = single(word[1])
        if low.endswith("ας"):
            return "ος" if ONE.get(low[:-1]) == "m" or low == "γραμματεας" else "ης"
        if case == "g" and gender == "m" and ONE.get(low) == "m":
            return "ο"
        return {"m": "ος" if case == "n" else "ο", "f": "η", "n": "ο"}[gender]

    def _letter(self, m: re.Match[str]) -> str | None:
        written, ahead = m[1], before(m)
        follows = re.sub(rf"^(?:\s?(?:,|και|ή|έως|[-–])\s?[Α-Ωα-ω]{{1,2}}{MARK})+", "", after(m))
        number = greek_number(written)
        king = KINGS.search(ahead)
        if not number or re.search(r"(?:^|[\s(«])['’‘][^'’‘]*$", ahead):
            return None
        word = re.match(r"\s?([^\W\d_]+\.?)", follows)
        name = DATA["letter_names"].get(written.translate(LATIN_TWINS))
        if king:
            return self._nth(number, "η" if king[1] else "ου" if key(king[2])[-1] == "υ" else "ος")
        if name and re.match(r"\s?\d", follows) and re.search(r"\($|(?:ΦΕΚ|τεύχος|τ\.) ?$", ahead):
            return name
        if word and name and DATA["letters"].get(word[1]):
            return name if written.islower() else name.capitalize()
        # "Θ' αρχίσει" and "κ' εγώ" are words cut short.
        elided = {"Θ", "Κ", "Ι", "K", "I", "τ", "σ"}
        if written in elided and (not word or word[1][0].islower() or word[1][0] in "ΆΑΕΈ"):
            return None
        if written.islower() and (not word or key(word[1]) in STOP) and not re.search(r"(?i)(?:άρθρ\w+|\d) $", ahead):
            return None
        schools = word and word[1] in DATA["fem_after_letter"]
        ending = self._agreed(m, "ο" if word and written.islower() and not schools else "η", follows)
        # "Μαθητές Γ' Λυκείου" are pupils of the third class.
        noun_ahead = re.search(r"(?<!\w)([^\W\d_]{4,}) $", ahead)
        if (
            schools
            and key(word[1])[:4] in {"λυκε", "λυκ.", "γυμν", "δημο"}
            and ending == "η"
            and noun_ahead
            and key(noun_ahead[1]) not in ARTICLE_ENDS
            and re.fullmatch(r"\w+(?:ες|ων|ης|ους|ου|οι|τρια|ος|ικα|εια|ση)", key(noun_ahead[1]))
        ):
            ending = "ης"
        old = bool(schools) or (ending == "ου" and word is not None and key(word[1]).startswith("παγκοσμι"))
        said = self._nth(number, ending, old=old)
        return said if written.islower() or not word or word[1][0].islower() else said.capitalize()

    @staticmethod
    def _world_war(m: re.Match[str]) -> str:
        ahead = re.search(r"(?<!\w)([^\W\d_]+) $", before(m))
        end = ARTICLE_ENDS.get(key(ahead[1])) if ahead else None
        first = {"ου": ("Πρώτου", "Δευτέρου"), "ο": ("Πρώτο", "Δεύτερο")}.get(end or "", ("Πρώτος", "Δεύτερος"))
        war = {"ου": "Παγκοσμίου Πολέμου", "ο": "Παγκόσμιο Πόλεμο"}.get(end or "", "Παγκόσμιος Πόλεμος")
        return f"{first[m[1] == 'Β']} {war}"

    def _amount(
        self, first: str, last: str | None, big: str | None, sign: str, m: re.Match[str], per: str | None
    ) -> str:
        name = MONEY[sign]
        minus = "μείον " if m[0][0] in "-−–" else ""
        per = f" {PER[per]}" if per else ""
        case = "g" if SUM_OF.search(before(m)) else self._case(m)
        if last:
            first_said = self._number(first, name[0], case) + " έως "
        else:
            first_said, last = "", first
        whole, decimals = parse(last)
        if big:
            name = name if len(name) > 1 else FORMS["€"]
            return f"{minus}{first_said}{self._scaled(last, big, name[0], case)} {self._named(name, '2', case)}{per}"
        cents = int(decimals.ljust(2, "0")) if len(decimals) < 3 and decimals.strip("0") else 0
        if cents and not first_said and (name[1] in {"ευρώ", "δολάριο"}):
            parts = f"{self._say(cents)} {('λεπτό' if cents == 1 else 'λεπτά') if name[1] == 'ευρώ' else 'σεντς'}"
            if not whole:
                return f"{minus}{parts}{per}"
            return f"{minus}{self._say(whole, name[0], case)} {self._named(name, str(whole), case)} και {parts}{per}"
        return f"{minus}{first_said}{self._number(last, name[0], case)} {self._named(name, last, case)}{per}"

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        if "/" in m[0] and (
            first >= last
            or re.search(r"(?i)(?:αριθμός|αρ\.?|οδός|τάξη|νούμερο) $|\d ?$", before(m))
            or RATED.search(before(m))
        ):
            return None
        if (
            (first, last) not in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)}
            and not unit
            and self._is_counted(m)
            and not whole
        ):
            return None
        found = noun(after(m), one=True)
        gender = UNITS[unit][0] if unit else found[0] if found else "n"
        follows = f" {UNITS[unit][1 if not whole or whole == '1' else 2]}" if unit else ""
        if first == 1 and last == 2:
            if whole:
                return (self._half(f"{whole},5", gender) or f"{self._say(whole, gender)} και μισό") + follows
            return {"f": "μισή", "m": "μισό", "n": "μισό"}[gender] + follows
        said = f"{self._say(first)} {ORDINALS[last]}{'ο' if first == 1 else 'α'}"
        return (f"{self._say(whole, gender)} και " if whole else "") + said + follows

    def _score(self, m: re.Match[str]) -> str:
        return " ".join(self._say(part) for part in m.groups() if part)

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "COVID-19", "Α4", "F-35", "ΕΡΤ1"."""
        name, hyphen, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        if letter and re.match(rf"(?:{UNIT})", m.string[m.start(6) :]):
            return None
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" τελεία {self._number(decimals)}"
        # "Λιβαδειά-5" keeps no sign: a name and its number are said in a row.
        return f"{name}{' ' if hyphen or name else ''}{number}" + (f" {letter}" if letter else "")

    def _roman(self, m: re.Match[str]) -> str | None:
        digits = m[1].translate(ROMAN_LETTERS)
        number = from_roman(digits)
        ahead = before(m)
        if roman(number) != digits:
            return None
        if king := KINGS.search(ahead):
            return self._nth(number, "η" if king[1] else "ου" if key(king[2])[-1] == "υ" else "ος").capitalize()
        if re.match(r"\s(?:αιώνα|αιώνας|αι\.)", after(m)):
            return self._nth(number, self._agreed(m, "ος"))
        if number in {1, 5, 10} and not re.search(r"(?i)(?<!\w)(?:μέρος|τόμος|κεφάλαιο|φάση|τύπου|άρθρο) $", ahead):
            return None
        return self._say(number)

    def _numbered(self, m: re.Match[str]) -> str | None:
        """Short forms ahead of a number: "σελ. 5", "άρθ. 3", "ν. 4412/2016"."""
        written, said = m[1], NUMBERED[m[1]]
        gap = "" if m.string[m.end() : m.end() + 1] in {":", " "} else " "
        if written in {"Ν", "ν.", "Ν.", "ν"}:
            if not re.match(r"\d{3,4}(?:/|\s?(?:του|/)|\W)", after(m)):
                return None
            ahead = re.search(r"([^\W\d_]+) $", before(m))
            end = ARTICLE_ENDS.get(key(ahead[1])) if ahead else None
            end = {"ου": "ου", "ο": "ο", "ος": "ος"}.get(end or "")
            if not end:
                end = "ου" if ahead and ahead[1] != "με" else "ος"
            return said[:-2] + end + gap
        if written in {"σελ.", "σελ", "σ."} and re.match(r"\d+\s?(?:[-–,]|και)\s?\d", after(m)):
            said = "σελίδες"
        if ahead := re.search(r"(?<!\w)([^\W\d_]+) $", before(m)):
            said = DATA["numbered_cases"].get(said, {}).get(key(ahead[1]).removeprefix("σ"), said)
        # "Περ. 20 άτομα" is about twenty.
        if said.lower() == "περίπτωση" and re.match(
            rf"\s?\d+(?:\s?(?:{UNIT}|{MONEYS})|\s[α-ωά-ώ]+(?:α|ες|οι|ους)(?!\w))", after(m)
        ):
            said = self._like(written, "περίπου")
        if written in {"μ.ο.", "σ.", "επ.", "τ.", "ώρ."} and re.search(r"\d $", before(m)):
            return None
        return said + gap

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, last, big, unit, per = m.groups()
        if (first_unit and not unit) or (not first_unit and parse(first) >= parse(last) and not (big or unit)):
            return None
        if big and re.match(rf"\s?(?:{MONEYS})", after(m)):
            return None
        # The number and the year of a paper: "φύλλο 39-2016".
        if not (big or unit) and len(first) < 4 and re.fullmatch("(?:19|20)\\d\\d", last):
            return f"{self._number(first)} {self._year(last)}"
        if unit:
            case = self._case(m) if UNITS[unit][1] != "τοις εκατό" else "a"
            name = UNITS[unit]
            end = f"{self._scaled(last, big, name[0], case)}" if big else self._number(last, name[0], case)
            said = f"{self._number(first, name[0], case)} έως {end} {self._named(name, last, case)}"
            return said + (f" {PER[per]}" if per else "")
        if big:
            return f"{self._number(first)} έως {self._scaled(last, big)}"
        gender, case, _ = self._agree(m)
        return f"{self._number(first, gender, case)} έως {self._number(last, gender, case)}"

    def _centimetres(self, m: re.Match[str]) -> str | None:
        follows = after(m)
        found = noun(follows)
        if (SUMS_BEFORE.search(before(m)) and not SIZE.search(before(m))) or re.match(rf"\s?(?:{MONEYS})", follows):
            return None
        if found and found[2] not in {"υψος", "πλατος", "μηκος", "βαθος", "παχος"}:
            return None
        ends = "." if m[0][-1] == "." and re.match(r"\s*(?:$|\n|\s[Α-ΩΆ-Ώ])", follows) else ""
        first = f"{self._number(m[1])} έως " if m[1] else ""
        return first + self._counted(m[2], FORMS["cm"], m) + ends

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        name = UNITS[unit]
        per = f" {PER[per]}" if per else ""
        if big:
            case = self._case(m)
            return f"{self._scaled(written, big, name[0], case)} {self._named(name, '2', case)}{per}"
        # The stop of a short unit at the end is that of the sentence.
        ends = unit[-1] == "." and re.match(r"\s*(?:$|\n|\s[Α-ΩΆ-ΏA-Z«])", after(m)) and not per
        return self._counted(written, name, m) + per + ("." if ends else "")

    def _big(self, m: re.Match[str]) -> str:
        gender, case, found = self._agree(m)
        if found and case == "g" and not found.endswith("ων") and governed(before(m))[1] != "g":
            case = "a"
        return self._scaled(m[1], m[2], gender, case)

    def _plain(self, m: re.Match[str], written: str) -> str:
        """A number and the noun after it: "3 γυναίκες", "200 μαθητών", "1 μήνα"."""
        if re.fullmatch(r"0\d+", written):
            return self._groups(written)
        gender, case, found = self._agree(m, one=bool(re.match(r"1(?:[.,]5)?$", written)))
        if found in HALVED and (case != "g") and (half := self._half(written, gender)):
            return half
        return self._number(written, gender, case)

    # ---- words ----

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said.capitalize() if written[0].isupper() else said

    @staticmethod
    def _saint(name: str) -> str:
        """The form of "άγιος" by the name after it."""
        saints, low = DATA["saints"], key(name)
        if name in saints["plural"]:
            return "άγιοι"
        if name in saints["plural_gen"]:
            return "αγίων"
        if low in keys(saints["m"]):
            return "άγιος"
        # "Ανδρέα" and "Ιωάννη" are more often a street than an object.
        if low in keys(saints["acc"]):
            return "αγίου" if low.endswith(("α", "η")) else "άγιο"
        if low.endswith("ου"):
            return "αγίου"
        return "αγίας" if low.endswith("ς") else "αγία"

    @staticmethod
    def _cased(m: re.Match[str]) -> str | None:
        """A short name or office by the article before it. Without one it stays."""
        ahead = re.search(r"(?<!\w)([^\W\d_]+)(?: κ\.)? $", before(m))
        said = DATA["cased"][m[1]].get(key(ahead[1]).removeprefix("σ")) if ahead else None
        return f"{said} " if said else None

    @staticmethod
    def _mister(m: re.Match[str]) -> str | None:
        ahead = re.search(r"(?<!\w)([^\W\d_]+) $", before(m))
        article, low = (key(ahead[1]) if ahead else ""), key(m[1])
        if not ahead and OFFICE.search(before(m)) and low not in WOMEN and not low.endswith("ς"):
            return "κυρίου "
        cases = {"ο": "κύριος", "του": "κυρίου", "τον": "κύριο", "στον": "κύριο", "η": "κυρία", "την": "κυρία"}
        cases |= {"τη": "κυρία", "στην": "κυρία", "στη": "κυρία", "της": "κυρίας", "οι": "κύριοι", "τους": "κυρίους"}
        cases |= {"των": "κυρίων", "απο": "κύριο", "αγαπητη": "κυρία"}
        cases |= dict.fromkeys(("αγαπητε", "αξιοτιμε", "καλημερα", "καλησπερα", "γεια", "ευχαριστω", "ναι"), "κύριε")
        said = cases.get(article) or ("κυρία" if low in WOMEN or low.endswith(("οπουλου", "ιδου", "αδου")) else None)
        if not said and len(m[1]) < 2:
            return None
        return f"{said or ('κύριος' if low.endswith(('ς', 'ου')) else 'κύριο')} "

    @staticmethod
    def _word(m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS[written]
        # "Ο Αρ. Βελουχιώτης".
        if written == "Αρ." and re.search(r"(?i)(?<!\w)(?:ο|σ?τον|του) $", before(m)):
            return None
        if said.endswith("εκατομμύρια"):
            ahead, follows = re.search(r"([^\W\d_]+) $", before(m)), re.match(r"\s([^\W\d_]+)", after(m))
            if any(word and key(word[1]).endswith("ων") for word in (ahead, follows)):
                said = said.replace("ύρια", "υρίων")
        ends = written in ENDERS and re.match(r"\s*(?:$|\n|[”»\")]*\s+[Α-ΩΆ-ΏA-Z«])", after(m))
        return said + ("." if ends and written[-1] == "." else "")
