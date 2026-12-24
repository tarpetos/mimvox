"""Lithuanian: a number and what it counts go together through six cases, and one thing after it makes it an ordinal."""

import json
import re
from functools import cache, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

    # The words for a written number in a case.
    Say = Callable[[str, str], str]

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER = DATA["units"], DATA["money"], DATA["big"], DATA["per"]
WORDS, ENDERS, ENGLISH, NEAR = DATA["words"], set(DATA["enders"]), DATA["english"], DATA["near"]
BENT, PLACES, MONTHS = DATA["bent"], DATA["places"], DATA["months"]
STOP, SKIP, GOVERN = set(DATA["stop"]), set(DATA["skip"]), DATA["govern"]
DETERMINERS = {word: case for case, words in DATA["determiners"].items() for word in words}
FEMININE_IS, INSTRUMENTAL_E = set(DATA["feminine"]), set(DATA["instrumental"])

GROWN_UP = {
    "n": "suaugusieji",
    "g": "suaugusiųjų",
    "d": "suaugusiesiems",
    "a": "suaugusiuosius",
    "i": "suaugusiaisiais",
    "l": "suaugusiuosiuose",
}
# The cases, in the order of all tables: nominative, genitive, dative, accusative, instrumental, locative.
CASES = "ngdail"
FORMS = DATA["forms"]
NOUNS, IRREGULAR, ORDINALS, DEFINITE = (FORMS[name] for name in ("nouns", "irregular", "ordinals", "definite"))
# "Du", "penki"; "dveji metai" and "ketverios durys" are for nouns without a singular.
LOW_NUMBERS, FEW, SETS = FORMS["low"], FORMS["few"], FORMS["sets"]
STEMS, SET_STEMS, TENS, NTH, HALVES = (
    ["", *FORMS[name].split()] for name in ("stems", "set_stems", "tens", "nth", "halves")
)
TEENS, WEEK, WRITTEN = (FORMS[name].split() for name in ("teens", "week", "written"))
# "Trejetukas"; "ketvirtadalis"; endings that people write in the place of the right ones.
MARKS, PARTS, MISSPELT = FORMS["marks"], FORMS["parts"], FORMS["misspelt"]
SIZES = [(10**12, "trilijonas"), (10**9, "milijardas"), (10**6, "milijonas"), (1000, "tūkstantis")]
HALF = dict(zip(CASES, FORMS["half"].split(), strict=True))
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
YEARS = dict(zip(FORMS["years"].split(), CASES, strict=True))
YEAR_FORMS = {case: word for word, case in YEARS.items()}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xXхХ×*", "kart")
    | dict.fromkeys("÷/:", "padalyti iš")
    | {"+": "plius", "=": "lygu", "≈": "maždaug", ">": "daugiau už", "<": "mažiau už"}
    | {"≥": "daugiau arba lygu", "≤": "mažiau arba lygu"}
)
PLAIN = str.maketrans("ąčęėįšųūž", "aceeisuuz")


@cache
def decline(noun: str) -> dict[str, str]:
    """All forms of a noun: "sn" is the nominative of one, "pg" the genitive of many. "~" marks what never bends."""
    out = dict.fromkeys((number + case for number in "sp" for case in CASES), "")
    for word in noun.split():
        if word[0] == "~":
            forms = [word[1:]] * 12
        elif word in IRREGULAR:
            forms = IRREGULAR[word].split()
        else:
            kind = "f" if word in FEMININE_IS else "ė" if word[-1] == "ė" else "a" if word[-1] == "a" else word[-2:]
            stem = word[: -len(NOUNS[kind][0].split()[0])]
            soft = {"t": stem[:-1] + "č", "d": stem[:-1] + "dž"}.get(stem[-1], stem)
            one, many = NOUNS[kind]
            forms = [
                (soft if re.match("i[aoųu]", end) and len(end) > 1 else stem) + end for end in f"{one} {many}".split()
            ]
            if stem[-1] == "j":
                # "Rugsėjo", not "rugsėjio".
                forms = [form.replace("ji", "j") if re.search("ji[aoųu]", form) else form for form in forms]
            if word.endswith("inis"):
                forms[5] = f"{stem}iame"
        for key, form in zip(out, forms, strict=True):
            out[key] = f"{out[key]} {form}".strip()
    return out


def gender_of(noun: str) -> str:
    word = next(word for word in noun.split()[::-1] if word[0] != "~")
    return "f" if word[-1] in "aė" or word in FEMININE_IS else "m"


def nominatives(nouns: list[str]) -> dict[str, list[tuple[str, str, str]]]:
    """Each form of the nouns with what it can be: gender, one or many, case."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for noun in nouns:
        for key, form in decline(noun).items():
            out.setdefault(form, []).append((gender_of(noun), key[0], key[1]))
    return out


NUMBERED = nominatives(DATA["ordinal"])
ALWAYS = nominatives(DATA["always"])
STARTS = set(DATA["starts"])
SETS_OF: dict[str, tuple[str, str]] = {}
for _word in [*DATA["collective"], *DATA["collective_f"]]:
    # "Rinkimai" bends like a "rinkimas", "vestuvės" like a "vestuvė".
    _one = next(
        _word.removesuffix(end) + one
        for end, one in (("iai", "is"), ("ai", "as"), ("ės", "ė"), ("os", "a"))
        if _word.endswith(end)
    )
    SETS_OF |= {form: (gender_of(_one), key[1]) for key, form in decline(_one).items() if key[0] == "p"}
SETS_OF |= {word: ("m", case) for word, case in YEARS.items()}
SETS_OF |= {"durys": ("f", "n"), "durų": ("f", "g"), "durims": ("f", "d"), "duris": ("f", "a"), "durimis": ("f", "i")}
SETS_OF |= {"pietūs": ("m", "n"), "pietų": ("m", "g"), "pietus": ("m", "a"), "pietums": ("m", "d")}


def agree(number: int) -> str:
    """How a counted thing stands: "s" one, "p" many in the case of the number, "g" the genitive of many."""
    if number % 10 == 0 or 10 < number % 100 < 20:
        return "g"
    return "s" if number % 10 == 1 else "p"


def named(number: int, noun: str, case: str) -> str:
    """The form of a noun after a number."""
    kind = agree(number)
    return decline(noun)["pg" if kind == "g" else kind + case]


def count(number: int, gender: str = "m", case: str = "n", *, sets: bool = False) -> str:
    """A number in words. All parts that can bend do: "dviejų šimtų trisdešimt penkių"."""
    at = CASES.index(case)
    if number == 0:
        return FORMS["zero"].split()[at]
    out: list[str] = []
    for size, noun in SIZES:
        many, number = divmod(number, size)
        if many:
            out += [*([count(many, "m", case)] if many > 1 or size > 1000 else []), named(many, noun, case)]
    hundreds, rest = divmod(number, 100)
    if hundreds:
        out += [*([count(hundreds, "m", case)] if hundreds > 1 else []), named(hundreds, "šimtas", case)]
    tens, ones = divmod(rest, 10)
    if 10 < rest < 20:
        out.append(TEENS[rest - 11] + ["a", "os", "ai", "a", "a", "oje"][at])
    elif rest:
        if tens:
            stem = TENS[tens]
            out.append(f"{stem}ies" if not ones and case == "g" else stem)
        if ones and sets:
            end = SETS[gender].split()[at]
            # "Dvejų", but "ketverių".
            soft = ones in {2, 3} and end not in {"i", "iems"}
            out.append(SET_STEMS[ones] + (end.removeprefix("i") if soft else end))
        elif ones:
            out.append(
                LOW_NUMBERS[f"{ones}{gender}"].split()[at] if ones < 4 else STEMS[ones] + FEW[gender].split()[at]
            )
    return " ".join(out)


def nth(number: int, gender: str = "f", key: str = "sa", *, definite: bool = False) -> str:
    """An ordinal: only its last word bends. Round hundreds and thousands have the definite form, "šimtasis"."""
    rest = number % 100
    if number and not rest:
        definite = True
        size, noun = next((pair for pair in SIZES if number % pair[0] == 0), (100, "šimtas"))
        stem = noun[:-2]
        many = number // size
        if size == 100:
            many %= 10
        head = " ".join(filter(None, [count(number - many * size) if number - many * size else "",
                                      count(many) if many > 1 else ""]))  # fmt: skip
    elif 10 < rest < 20 or number % 10 == 0:
        stem = TEENS[rest - 11] + "t" if 10 < rest < 20 else TENS[rest // 10] if number else "nulin"
        head = count(number - rest) if number > rest else ""
    else:
        stem = NTH[number % 10]
        head = count(number - number % 10) if number > 9 else ""
    end = (DEFINITE if definite else ORDINALS)[gender]["sp".index(key[0])].split()[CASES.index(key[1])]
    if stem == NTH[3] and end[0] == "i":
        stem = "tret"
    return f"{head} {stem}{end}".strip()


@lru_cache(maxsize=4096)
def endings(number: int) -> list[tuple[str, str, str, str]]:
    """Every form of a number as (kind, gender, one or many and case, words), the likeliest ones first."""
    out = []
    for definite in (False, True):
        for number_of in "ps":
            for gender in "mf":
                for case in "naigld":
                    said = nth(number, gender, number_of + case, definite=definite)
                    out.append(("nth", gender, number_of + case, said))
    for sets in (True, False):
        for gender in "mf":
            kind = "sets" if sets else "count"
            out += [(kind, gender, f"p{case}", count(number, gender, case, sets=sets)) for case in CASES]
    return out


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])})(?!\w){rest}$")


# A number: "1.200.000", "1 200 000", "1,200,000", "22,000", "116,364", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:,\d00|, 000)(?!\d)(?:\.\d+)?|[1-9]\d{1,2},\d{3}(?!\d)"
    r"|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−─―‒]\s?"
LOW, CAPITAL = "[a-ząčęėįšųūž]", "[A-ZĄČĘĖĮŠŲŪŽ]"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º²³.])|(?![\w²³]|-\w|['’]\w))"
SIGNS = r"(?:JAV \$|US\$|S\$|CA\$|A\$|SFr\.?|[€$£¥₴₽]|EUR|USD|GBP)"
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[.$€£¥₴₽])|(?!['’]?\w))"
BIGS = rf"(?:{longest_first(BIG)})(?:(?<=\.)|(?!['’]?\w|(?<=[kK])-[^\W\d_]))"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?!\w))?"
MONTHS_OF = {decline(noun)["sg"]: at for at, noun in enumerate(MONTHS, 1)}
MONTHS_OF |= {form.translate(PLAIN): at for form, at in MONTHS_OF.items()}
MONTHS_OF |= DATA["month_forms"]
MONTH = rf"(?i:{longest_first(MONTHS_OF)})(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
YEAR_WORD = rf"(?i:{longest_first(YEARS)}|metu)(?!\w)"
YEAR_SHORT = r"[mM](?:\.|(?!['’]?\w))(?!\s?/)"
DAY_WORD = r"(?:[dD]\.|d(?!['’]?\w)|(?i:dieną|diena|dienos|dienai|dienomis|dienas))"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = r"(?:val\.?|vl\.|h\.?)(?!\w)"
WEEKDAY = r"(?:VII|VI|IV|V|I{1,3})"
# "Pr–Pn 9–18", "Š 10–15".
DAY_LETTERS = {"Pr": 0, "An": 1, "Ant": 1, "Antr": 1, "Tr": 2, "Treč": 2, "Kt": 3, "Ketv": 3, "Pn": 4, "Penkt": 4}
DAY_LETTERS |= {"Š": 5, "Št": 5, "Šešt": 5, "S": 6, "Sk": 6, "Sekm": 6}
DAY_LETTERS |= {"Pirm": 0, "pirm": 0, "antr": 1, "treč": 2, "penkt": 4, "šešt": 5, "sekm": 6}
_CAPITALS = longest_first(day for day in DAY_LETTERS if day[0].isupper())
DAY_LETTER = rf"(?:{_CAPITALS}|(?:pirm|antr|treč|penkt|šešt|sekm)(?=\.))(?!\w)\.?"
OPEN = (
    r"(?=,?:?\s(?:nuo\s)?(?:(?:[01]?\d|2[0-4])(?:[:.]\d\d)?\s?(?:[-–]\s?[012]?\d(?!\d)|val)|\d\d?[:.]\d\d"
    r"|nedirb)|(?<=\.) nuo \d)"
)
AT_DAY = re.compile(rf"(?<![\w.-]){DAY_LETTER},? $")
SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:yra|nr|numeris|mano)\b[^\w\n]{0,3}){0,2}")
CALL = near("call", r" (?:numeriu )?")
RATED = near("rated", r"[^.!?\n]{0,20}")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
RACE = near("race", r"[^.!?\n]{0,30}")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"(?i)\W{{0,3}}(?:{longest_first(NEAR['screen'])})(?!\w)")
WARM = near("temperature", r"[^.!?\n]{0,40}")
LASTS = near("duration", r"(?: (?:apie|net|tik|maždaug|beveik|jau|dar|visas|iki|nuo))?[ :]{0,2}")
METRES = near("metres", r"[^.!?\n]{0,25}")
METRES_AFTER = re.compile(rf"(?i)\s(?:{longest_first(NEAR['metres'])})(?!\w)")
MEASURED = re.compile(rf"\s?(?:{longest_first(DATA['measured'])})\w*")
OF_YEAR = re.compile(
    rf"\s(?:(?:[^\W\d_]+(?:o|os|ės|ų|ies|aus)|JAV|ES|LR|LRT) ){{0,2}}"
    rf"(?:(?:I|II|III|IV)(?=\s)|(?i:{longest_first(DATA['of_year'])}))"
)
OF_DAY = re.compile(rf"(?i)\s(?:{longest_first(DATA['of_day'])})")
DATED = re.compile(
    r"(?i)(?<!\w)(?:data|nuo|iki|dien\w+|terminas|šventė|\w+dien\w+|į?vyk\w+|posėd\w+|susitik\w+|gim\w+"
    r"|atvyk\w+|išvyk\w+|registr\w+|rezerv\w+|išsiųst\w+|gaut\w+|pristat\w+|apmokė\w+|užsaky\w+|pri[iė]m\w+)[ :,(–-]*$"
)
POINTED = re.compile(
    r"(?i)(?<!\w)(?:nuo|iki|laik\w+|val\.?|pradžia|laikrod\w+(?: rodo)?|susitink\w+|ateik\w*|\w+dien[įi]),?:? $"
)
# A row of lessons or trains, where "6.52" is a time.
TRAVELS = re.compile(
    r"(?i)(?<!\w)(?:(?:traukin|autobus|skryd|išvyk|atvyk|išskren|atskren|kelt[ao]s|pamok|paskait|treniruot|seans"
    r"|laukiu|laukiam|susit|ryt|šiandien|prasid|būsi|ateik)\w*"
    rf"|(?:{'|'.join(WEEK)})\w+)[^!?\n]{{0,45}}$"
)
# Days of a feast or a sale, where "12.27" is no time.
DATE_NEAR = re.compile(
    r"(?i)(?<!\w)(?:gimtadien|švęs|švent|akcij|galioj|susit|vakarėl|koncert|terminas|vestuv|krikštyn|ateik|kviečiam"
    r"|vyks|švenč|atostog|nedirb|uždaryt)\w*[^.!?\n\d]{0,20}$"
)
COMING = re.compile(
    r"(?i)(?<!\w)(?:b[uū]si|ateisi|ateik|atei[sn]|gr[iį][šs]i|atva[zž]iuosi|susitinka|susitik"
    r"|lauksi)\w*(?: \w+(?:ėje|e))?,? $"
)
AWAITED = re.compile(
    r"(?i)(?<!\w)(?:b[uū]si|ateisi|ateik|susit|grįši|atvažiuo|atvyk|lauki|išvaž|išeis|(?:ne)?dirb|grįžt|namie"
    r"|paskambin|\d\d?:\d\d)\w*"
    r"(?:[^.!?\n]{0,25}\s|\s)(?:apie|iki|nuo|po) $"
)
OUTAGE = re.compile(
    r"(?i)(?:.*(?<!\w)|\s)(?:nebus|nėra|neveik\w+|dirb\w+|nedirb\w+|atidar\w+|laisv\w+|rytoj|šiandien|pamok\w*"
    r"|treniruot\w+|būsi\w*"
    r"|priima\w*|išjungt\w*|išjung\w+|galiu|galėsi\w*|mokykl\w+|darže\w+|pamain\w+|\w+dien(?:į|iais))(?!\w)"
)
QUEENS = re.compile(rf"(?:{longest_first(DATA['queens'])})\w{{0,3}}")
MASCULINE_YS = re.compile(rf"(?:{longest_first(DATA['masculine'])})(?:ys|is|ims|imis|yse|ės|es|ėms|ėmis|ėse)")
BIBLE = re.compile(
    r"(?<!\w)(?:Jn|Mt|Mk|Lk|Apd|Rom|Kor|Gal|Ef|Fil|Kol|Tes|Tim|Žyd|Jok|Pt|Apr|Kun|Įst|Ps|Pat|Iz|Jer|Ez|Dan"
    r"|Jono|Mato|Morkaus|Luko|Psalmė|Psalmių)\.? $"
)
VERBS = {word: case for case, words in DATA["verbs"].items() for word in words if word[-1] != "*"}
VERB_STEMS = [(re.compile(rf"(?:{longest_first(word[:-1] for word in words if word[-1] == '*')})\w*"), case)
              for case, words in DATA["verbs"].items() if case != "t"]  # fmt: skip
# "Sumokėsiu", "nusipirkau", "įdėkite", "vartojant": forms that take an object, but for those of STILL.
ACTIVE = re.compile(
    r"(?!\w*[wxq])\w{2,}(?:ti|ant|int|kite?|[iaoė]te|[aoiė]me|dam(?:as|a|i|os|iesi)|uoja|ina|[aiėo]jau|inau|avau"
    r"|siu|sim|inu|uoju"
    r"|\w{2}iau|ins|uos|[aio]vus|inus|ojus|ėjus)"
)
STILL = set(DATA["still"])
OWNERS = {"jo", "jų", "jos", "mano", "tavo", "mūsų", "jūsų"}
# People leave out the marks: "uz 5 min", "truksta 3 kg".
ALIKE = {word.translate(PLAIN): word for word in [*GOVERN, *VERBS, "už"] if word.translate(PLAIN) != word}
ALIKE = {plain: word for plain, word in ALIKE.items() if plain not in GOVERN and plain not in VERBS}
BARE_ENGLISH = {word for word in NEAR["english"] if word != "a"}
CALLED = re.compile(r"(?i)(?<!\w)(?:skambin|susisiek|kreip|registr|teirau|paštu|informacij|užsak)\w*[^!?\n]{0,60}$")
TITLES = DATA["titles"]
# What follows a town or a district: "Panevėžio m. policija".
TOWNS = rf"(?:{longest_first(DATA['towns'])})"
SITES = r"lt|com|net|org|info|eu|lv|ee|pl|io|edu|gov|pdf|docx?|xlsx?|jpg|png|mp[34]|zip|css|js"
UNIT_WORD = re.compile(
    r"(?:procent|eur|lit|metr|cent|gram|\w+gram|\w+metr|litr|doleri|laipsni|dien|valand|minuči|mėnesi)ų"
)
NO_NOUN = re.compile("(?:išk|iaus|ing)ai$|ti$|uos$")
TOGETHER = ["dviese", "trise", "keturiese", "penkiese", "šešiese", "septyniese", "aštuoniese", "devyniese"]
# One thing that a measure or a group in the genitive describes: "18 svečių būrys", "50 ml buteliuką".
CONTENTS = re.compile(r"\s(?:tirpalo|svorio|alkoholio|pinigų|vaikų|vyrų|moterų|gyventojų|ekranų|priemaišų)(?!\w)")
MOVED = r"\s(?:\w+\s){0,2}(?:nuplauk|nubėg|įveik|plauk|bėg|nuėj|nuvažiav)(?!im)\w+"
COUNTED = re.compile(r"(?i)(?<!\w)(?:yra|liko|lieka|buvo|bus|atstumas|ilgis) $")
WHOLE_AFTER = re.compile(
    r"(?!\w*(?:iais|ais|omis|ėmis|mą|esnis)$|(?:kiekvien|kit|vis|šį|šią|pirm|antr|ryt|vakar|nakt|dien|savait|rud"
    r"|vasar|kart))\w{2,}(?:as|is|ys|ą|ę|į|ija|[ėt]oja|kėja|rėja|ovė|ybė|ystė|aitė|ykla|inė|inkė|orė)"
)


class Things(NamedTuple):
    """What the words after a number say about it: "nth", "count" or "sets", the gender, one or many and the case."""

    kind: str
    gender: str
    key: str


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def many_of(word: str) -> tuple[str, str] | None:
    """The gender and the case of a word that stands for many things, by its ending."""
    if MASCULINE_YS.fullmatch(word):
        end = re.search("(ys|ės)$|(is|es)$|(ims|ėms)$|(imis|ėmis)$|(yse|ėse)$", word)
        return ("m", "nadil"[(end.lastindex or 1) - 1]) if end else None
    if word in {"suaugę", "likę", "mirę", "žuvę", "dalyvavę"}:
        return "m", "n"
    for pattern, gender, case in (
        (r"\w+(?:uosiuose|uose)", "m", "l"),
        (r"\w+(?:osiose|ose|ėse|yse)", "f", "l"),
        (r"\w+(?:osiomis|omis|ėmis|imis)", "f", "i"),
        (r"\w+(?:aisiais|ais|umis)", "m", "i"),
        (r"\w+(?:iesiems|iems|ams|ums)", "m", "d"),
        (r"\w+(?:osioms|oms|ėms|ims)", "f", "d"),
        (r"\w+ų", "m", "g"),
        (r"\w+(?:ieji|ai|ūs|[^aeouėį]i)", "m", "n"),
        (r"(?!\w+orius$|skaičius$|spindulius$|skyrius$|žmogus$|sūnus$)\w*[^\Wa]us", "m", "a"),
        (r"\w+(?:os|ės|ys)", "f", "n"),
        (r"\w+(?:as|es|is)", "f", "a"),
    ):
        if re.fullmatch(pattern, word):
            return gender, case
    return None


def one_of(word: str) -> tuple[str, str] | None:
    """The gender and the case of a word that stands for one thing."""
    if word in FEMININE_IS:
        return "f", "n"
    for pattern, gender, case in (
        (r"\w+(?:ame|yje|uje)", "m", "l"),
        (r"\w+(?:oje|ėje)", "f", "l"),
        (r"\w+(?<!a)us|\w+(?:as|is|ys|uo)", "m", "n"),
        (r"\w+(?:os|ės|ies)", "f", "g"),
        (r"\w+(?:o|aus|ens)", "m", "g"),
        (r"\w+(?:am|ui)", "m", "d"),
        (r"\w+(?:ai|ei)", "f", "d"),
        (r"\w+[ąęįų]", "m", "a"),
        (r"\w+u(?:mi)?", "m", "i"),
        (r"\w+[aė]", "f", "n"),
    ):
        if re.fullmatch(pattern, word):
            return gender, case
    if word.endswith("e"):
        return ("f", "i") if word in INSTRUMENTAL_E else ("m", "l")
    return None


def words_after(text: str) -> list[str]:
    """The words right after a number, up to a sign, a digit or a word that is no part of the phrase."""
    out: list[str] = []
    text = re.sub(r"\b(?:valg|arb)\.\s?", "", text)
    # "3 „Jaguar“ modeliai", "2 AA baterijos", "4 D. Vaitkevičiūtės knygas".
    text = re.sub(rf"^\s(?:[„“\"][^„“”\"\n]{{1,40}}[“”\"]|[A-ZŠŽČ]{{2,5}}|{CAPITAL}\.)(?=\s[^\W\d_]{{3}})", "", text)
    for found in re.finditer(r"\s([^\W\d_]+(?:-[^\W\d_]+)*)(?=[\s.,;:!?)\"”“»|/]|$)|(.)", text):
        if not found[1] or found[1].lower() in STOP or re.fullmatch(r"[A-ZŠŽČ]{2,4}", found[1]) or len(out) > 5:
            break
        out.append(found[1].lower())
    return out


GENITIVE = ("ų", "o", "os", "ės", "ies", "aus", "ens")
INNER = set(DATA["inner"])


def agreeing(words: list[str], case: str) -> tuple[str, str] | None:
    """The gender and the case of the noun a number belongs to, past genitives: "2 žemų dažnių garsiakalbiais"."""
    noun = None
    for word in words:
        found = many_of(word)
        if (found and found[1] == "a" and case != "a" and word[-2:] != "us") or NO_NOUN.search(word):
            # "5 jaunų vaikinų orkestras" is one orchestra.
            break
        if found and (found[1] == case or found[1] in "aild" or word.endswith("ai")):
            noun = found
        if not word.endswith(GENITIVE) or (noun and noun[1] == case != "n"):
            break
    return noun


def things(number: int, text: str, ruled: str = "") -> Things | None:
    """What is counted or numbered after a number: "5 klasė" is the fifth, "5 klasės" with a noun after it too."""
    words = words_after(text)
    if not words:
        return None
    first, second = words[0], words[1] if len(words) > 1 else ""
    kind = agree(number)
    if first == "metų" and second.startswith("laik") and not second.startswith("laikot"):
        # The four seasons, "metų laikai", are no years.
        return Things("count", *(many_of(second) or ("m", "?")))
    if first.startswith("kart") and kind == "s" and re.match(r"\s\w+ (?:per|didesn|mažesn|daugiau|mažiau)", text):
        return Things("count", "m", "a")
    found = many_of(second) if len(words) > 2 and first.endswith("ai") else None
    if found and found[1] in "adil" and many_of(words[2]) == found:
        # "8 ryškiai raudonus obuolius".
        return Things("count", *found)
    if first in SETS_OF and number < 1000:
        gender, case = SETS_OF[first]
        if case == "g" and (
            WHOLE_AFTER.fullmatch(second)
            or (not ruled and re.match(rf"\smetų {CAPITAL}{LOW}+(?:as|is|us|a|ė)(?!\w)", text))
        ):
            # "14 metų žirgas", "18 metų Lėja".
            return Things("sets", gender, "g")
        return Things("sets", gender, "?" if case == "g" else case)
    options = (NUMBERED if kind != "s" or number > 20 else ALWAYS).get(first)
    if options and first != "amžiaus" and re.match(rf"\s{first}", text, re.IGNORECASE):
        single = [option for option in options if option[1] == "s"]
        if first == "skyrius" and not ruled:
            return Things("nth", "m", "sn")
        many = [option for option in options if option[1] == "p"]
        named_after = re.match(rf"\s\w+ {CAPITAL}", text)
        attribute = (
            second and not named_after and first not in ALWAYS and single and single[0][2] == "g" and many_of(second)
        )
        # "4 autobuso stotelės" are four, not of the fourth bus. "5 klasės mokiniai", but "5 klasės" alone are five.
        # "12 skyrių" are twelve, though "skyrių" is one too.
        if kind == "g" and any(option[2] == "g" for option in many):
            single = []
        if (
            single
            and not (kind == "p" and attribute and attribute[1] != "g")
            and (kind != "p" or not many or (first in ALWAYS and second and many_of(second) not in {None, ("f", "n")}))
        ):
            return Things("nth", single[0][0], "s" + single[0][2])
    if kind == "s":
        # "1 pagrindinis tikslas", "1 arbatinis šaukštelis".
        found = one_of(first) if not first.endswith("ių") else None
        if found and found[1] == "g" and second and (head := one_of(second)) and head[1] in "na":
            # "1 sporto salė".
            found = head
        return Things("count", *found) if found else None
    if first.endswith("ų") and kind == "g":
        # "16 žolių mišinį", "10 žmonių grupė".
        whole = second and WHOLE_AFTER.fullmatch(second)
        return Things("count", "m", "g" if whole else "?")
    if first.endswith("ų"):
        # "6 batų parduotuvės" are six shops, "2 kambarių butas" has two rooms.
        found = (
            None
            if ruled == "g" or (first in INNER and not second.startswith(("mėnes", "grup")))
            else agreeing(words[1:], ruled or "n")
        )
        return Things("count", *(found or ("m", "g")))
    if kind == "p" and first.endswith(GENITIVE) and second:
        # "Su 4 Lietuvos mokyklomis", "iš 3 liaudies meno dalių", "4 policijos naujokai", but "2 merginos linksmos".
        sure = not first.endswith(("os", "ės")) or re.match(rf"\s{CAPITAL}", text)
        found = agreeing(words[1:], ruled or "n")
        if (
            found
            and (sure or found[1] == (ruled or "a") or (found[1] == "n" and second.endswith("ai")))
            and (found[1] not in "di" or found[1] == ruled or re.match(rf"\s{CAPITAL}", text))
        ):
            return Things("count", *found)
        if sure and any(word.endswith("ų") for word in words):
            return Things("count", "m", "g")
    if kind == "g":
        if re.search(r"(?:omis|ėmis|oms|ėms|iems|iams|ose|ėse|uose)$", first):
            # "Moka 170 valiutomis".
            return Things("count", *(many_of(first) or ("m", "?")))
        found = many_of(second) if second else None
        return Things("count", "m", "?") if first[-1] in "os" and found else None
    # "2 darbo dienos", "4 autobuso stotelės", "2 kavos puodeliai".
    if second and (first[-1] == "o" or first.endswith(("aus", "ies", "ės", "os"))):
        found = many_of(second)
        if found and (first[-2:] not in {"ės", "os"} or second.endswith(("iai", "ius", "ais"))):
            return Things("count", *found)
    # "29 elektroninio verslo projektams".
    if len(words) > 2 and first[-1] == "o" and (one_of(second) or ("", ""))[1] == "g":
        found = many_of(words[2])
        if found and words[2].endswith(("ams", "iems", "oms", "ėms", "ais", "omis", "ėmis", "ius")):
            return Things("count", *found)
    found = many_of(first)
    return Things("count", *found) if found else None


# A thing of a list before the next one: "6 kiaušinių, ", "200 g cukraus ir ".
PRICED = re.compile(
    r"(?i)(?<!\w)(?:kain(?:a|uoja|avo)(?: nuo| tik)?|kasa rodo|rodo|sumokėjau|mokėjau|(?:iš )?viso"
    r"|(?:skoling\w+|pervesk?|pervedžiau|grąžin\w+)(?: man| tau)?(?: dar| tik)?|už|jau nuo)[ :]{1,2}$"
)
LISTED = re.compile(
    r"(?<![\w.,])\d[\d.,]*(?:\s?[%€]|\s?[^\W\d_]+\.?(?:\s?[^\W\d_]\.)?(?:\s[^\W\d_]+){0,2})"
    r"(,|\s(?:ir|arba|bei|ar))\s$"
)


COMPARED = re.compile(
    r"(?i)(?<!\w)(?:(ilgiau|trumpiau)|(?:jaun|vyr)esn\w+|\w+esn(?!i |ė |is |ės )\w+) (?:nei|negu|kaip)(?: per| už)? $"
)
JOINED = re.compile(r"([^\W\d_]{4,})\s(?:ir|ar|arba|bei)\s(?:dar\s|net\s|tik\s)?$")
ENDS = [
    (end, case)
    for case, ends in (
        ("a", "ą ę į ius mus tus"),
        ("d", "iems ams oms ėms"),
        ("i", "ais omis ėmis"),
        ("l", "ose ėse yse"),
    )
    for end in ends.split()
]


# "Po 12 valandų per dieną" is twelve each, "po 12 valandų" is later.
EACH = re.compile(r"\s(?:per (?:dien|par|sav|mėn|nakt)|kas |kiekvien|pusry|pietums|vakarien|\d+ kart)")


def governed(text: str, sort: str = "", *, verbs: bool = True) -> str:
    """The case that the words before a place ask for, "" when none does. `sort` is "time", "money" or a unit's."""
    if verbs and (row := LISTED.search(text)):
        # "Reikia 6 kiaušinių, 200 g cukraus ir 3 šaukštų", but not "per 2 dienas, 200 žmonių".
        ahead = text[: row.start()]
        if "," in row[1] and re.search(r"(?i)(?<!\w)(?:" + longest_first(DATA["prepositions"]) + r") $", ahead):
            return ""
        return governed(ahead, sort)
    if sort == "time" and re.search(
        r"(?i)(?:\w{3}dienio|(?<!\w)(?:iki|nuo) (?:pirm|antr|treč|ketv|penkt|šešt|sekm)\w*\.) $", text
    ):
        # "Penktadienio 19 val. treniruotė", "iki penkt. 12 val.".
        return "g"
    text = re.sub(r"(?i)\biš viso\b|(?<=\s)[-−–+]$", "", text)
    if not re.search(r"\w[ :„“\"(]{0,2}$", text) or text[-1:] in {"(", "|"}:
        return ""
    if sort == "each":
        if re.search(r"(?i)(?<!\w)po $", text):
            return "a"
        sort = "time"
    if re.search(r"(?i)(?<!\w)turi\w* \w{3,}(?:ęs|ę|usi|usios)(?: tik| dar| jau| net)? $", text):
        # "Turim sugalvoję tik 7".
        return "a"
    if compared := COMPARED.search(text):
        # "Vyresniems nei 40 metų", "ne didesnio kaip 5 cm", but "ilgiau nei 5 valandas".
        return "a" if compared[1] else "g"
    if (joined := JOINED.search(text)) and (case := next((c for end, c in ENDS if joined[1].endswith(end)), "")):
        # "Knygą ir 2 sąsiuvinius", "vaikams ir 3 suaugusiems".
        return case
    words = re.split(r"[.!?;(\n|]|,\s", text.rstrip())[-1]
    # "Gali mokėti ir 650 eurų".
    words = re.sub(r"\s(?:ir|arba|ar)\s?$", "", words)
    for written in re.findall(r"[^\W\d_]+|\d", words)[:-6:-1]:
        word = ALIKE.get(written.lower(), written.lower())
        if word == "jau" and sort == "time":
            return "a"
        if word in OWNERS and re.search(rf"(?i)(?<!\w)(?:iš|tarp|po|dėl|be|prie|nuo|ant|už) {written}\W*$", words):
            # "Tarp jų 5 žmonės", "dėl jūsų".
            return ""
        if word in {"pradeda", "pradėjo", "pradės"} and re.search(rf"\w{{3}}ti {written}\W*$", words):
            # "Skiepyti pradeda 35 000 gydytojų".
            return ""
        if re.search(r"\w{3}uoto$", word):
            # "Nuo anksčiau prognozuoto 3,6 proc.".
            return "g"
        if word in SKIP or (len(word) > 1 and written.isupper() and not text.isupper()):
            continue
        if word in DETERMINERS:
            return DETERMINERS[word]
        if word in {"po", "už"}:
            return "g" if sort == "time" or (sort, word) in {("way", "už"), ("year", "po")} else "a"
        if word in GOVERN:
            return GOVERN[word]
        if not verbs:
            return ""
        if VERBS.get(word) == "t":
            return "a" if sort == "time" else ""
        if case := VERBS.get(word) or next((case for what, case in VERB_STEMS if what.fullmatch(word)), ""):
            return case
        if word in STILL:
            return "a" if sort == "time" else ""
        denied = word[2:] if word[:2] == "ne" and sort != "time" else ""
        if denied not in STILL | SKIP and (VERBS.get(denied) == "a" or ACTIVE.fullmatch(denied)):
            # "Negavo 5 eurų", but "darbo neturėjo 5 žmonės".
            return "" if re.search(rf"(?:o|ų|os|ės) {written}\W*$", words) else "g"
        return "a" if ACTIVE.fullmatch(word) else ""
    return ""


def is_date(day: str, month: str | int = 1) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,\d00)(?:\.\d+)?|[1-9]\d{1,2},\d{3}", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals.rstrip("0")


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    if 1100 < number < 2000 or 2009 < number < 2100:
        first, last = divmod(number, 100)
        return f"{english(first)} {'hundred' if not last else 'oh ' * (last < 10) + english(last)}"
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands among English words: Latin names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead[-30:]} {follows[:30]}".lower()
    words = re.findall(r"[a-z']+", around)
    return not re.search("[ąčęėįšųūž]", around) and sum(word in BARE_ENGLISH for word in words) > 1


def spell(digits: str) -> str:
    return " ".join(count(int(digit)) for digit in digits if digit.isdigit())


def groups(written: str) -> str:
    """Digits one by one, with a short stop between the groups of the writer or after every three."""
    out: list[str] = []
    for part in re.findall(r"\d+", written):
        if len(part) < 5:
            out.append(part)
            continue
        parts = [part[at : at + 3] for at in range(0, len(part), 3)]
        if len(parts[-1]) == 1:
            parts[-2:] = [parts[-2] + parts[-1]]
        out += parts
    return ", ".join(map(spell, out))


def decimal(whole: int, decimals: str, case: str = "n", gender: str = "m") -> str:
    """A fraction, "trys ir septynios dešimtosios", "du su puse": what it measures follows in the genitive of one."""
    if decimals == "5":
        if whole < 2:
            return ("pusantro" if gender == "m" else "pusantros") if whole else HALF[case]
        return f"{count(whole, gender, case)} su puse"
    if len(decimals) > 3:
        return f"{count(whole, 'm', case)} kablelis {spell(decimals)}"
    part = int(decimals)
    size = 10 ** len(decimals)
    kind = agree(part)
    said = f"{count(part, 'f', case)} {nth(size, 'f', 'pg' if kind == 'g' else kind + case, definite=True)}"
    return f"{count(whole, 'm', case)} ir {said}" if whole else said


def number(written: str, gender: str = "m", case: str = "n") -> str:
    if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
        return groups(written)
    whole, decimals = parse(written)
    if not decimals:
        return count(whole, gender, case)
    # Alone, with no thing to measure, "2,5" is "du su puse" and "0,5" "nulis ir penkios dešimtosios".
    if decimals == "5" and whole < 2:
        return f"{count(whole, 'm', case)} ir {count(5, 'f', case)} {nth(10, 'f', f'p{case}', definite=True)}"
    return decimal(whole, decimals, case, gender)


def scaled(written: str, big: str, case: str) -> str:
    """A number with its thousands or millions: "50k", "2,5 mln."."""
    whole, decimals = parse(written)
    noun = BIG[big]
    if not decimals:
        return f"{count(whole, 'm', case)} {named(whole, noun, case)}"
    return f"{decimal(whole, decimals, case)} {decline(noun)['sg']}"


def measure(written: str, noun: str, case: str, big: str | None = None) -> str:
    """A number and its unit in a case: "penkiais procentais", "vienas ir devynios dešimtosios litro"."""
    if big:
        return f"{scaled(written, big, case)} {decline(noun)['pg']}"
    whole, decimals = parse(written)
    if noun in {"kilometras", "kilogramas", "litras", "tona"} and re.fullmatch(r"\d+,\d\d[1-9]", written):
        whole, decimals = int(written[:-4]), written[-3:]
    gender = gender_of(noun)
    if decimals:
        return f"{decimal(whole, decimals, case, gender)} {decline(noun)['sg']}"
    return f"{count(whole, gender, case)} {named(whole, noun, case)}"


def money(written: str, name: list[str], case: str, big: str | None = None) -> str:
    """Euros and cents: "dvylika eurų penkiasdešimt centų"."""
    whole, decimals = parse(written)
    noun, cents = name[0], name[1].split()[-1:]
    if big or not decimals or not cents or len(decimals) > 2:
        return measure(written, noun, case, big)
    said = measure(decimals.ljust(2, "0").lstrip("0"), cents[0], case)
    return f"{measure(str(whole), noun, case)} {said}" if whole else said


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._years()
        yield from self._sums()
        yield from self._times()
        yield from self._endings()
        yield from self._labels()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "Nr. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    @staticmethod
    def _stop(m: re.Match[str], *, dated: bool = False) -> str:
        """The stop of a short form at the end of a place, when it ends the sentence too."""
        if m[0][-1] != ".":
            return ""
        rest = m.string[m.end() :]
        if re.match(r"[\"”“»)]*\s*(?:$|\n)", rest):
            return "."
        name = re.match(rf"[\"”“»)]*\s+[„\"“(–-]?\s?({CAPITAL}\w*)", rest)
        if not name:
            return ""
        # "Gegužės 15 d. Čikagoje vyko": a place after a date goes on, and so does a date that opens the sentence.
        if name[1].isupper() and len(name[1]) > 1:
            return ""
        if m[0].endswith("mėn.") and re.search(r"(?:^|\n)\W*$", before(m)):
            # "6 mėn. NordPass Premium nemokamai".
            return ""
        # "16 val. Mažeikių muziejuje", "5 mln. Lietuvos gyventojų": what a sentence begins with is seldom a genitive.
        if dated and (
            name[1].endswith(("oje", "ėje", "uje", "yje", "yse", "uose", "ose", "ėse", "ande", "Kaune"))
            or (name[1].lower() not in STARTS and re.search(r"\w{3}(?:os|ės|ies|io|jo|no|to|aus|ų)$", name[1]))
            or re.search(r"(?:^|[\n.!?„“\"|])[\s„“\"-]*(?:(?:Nuo|Iki|Po) )?$", before(m))
        ):
            return ""
        return "."

    # ---- places ----

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "dvidešimt keturios septynios"
        yield (
            r"(?<![\w,.:])(\d\d?):(\d\d)(?=\s?[AaPp]\.?[Mm](?!\w))",
            lambda m: english(int(m[1])) + (f" {'oh ' * (m[2][0] == '0')}{english(int(m[2]))}" if int(m[2]) else ""),
        )
        yield (
            r"(?<![\w,.])([1-7])(?:\s?\*(?= viešb)|\*(?![\w*]))",
            lambda m: f"{count(int(m[1]), 'm', 'g')} žvaigždučių",
        )
        yield START + r"([2-5])\s?([DG])(?!\w)", lambda m: f"{count(int(m[1]))} {m[2]}"
        yield (
            r"(?<![\w,.])([2-6])\s?[xX×]\s?\1(?=\s(?:\w+\s)?(?:turnyr|čempion|krepšin|futbol|varžyb|rungt|komand|lyg))",
            lambda m: f"{count(int(m[1]))} prieš {count(int(m[1]), 'm', 'a')}",
        )
        yield r"(?<![\w,.-])(\d\d?)[ -]?[Ii]n[ -]?1(?![\w,.]\d|\w)", lambda m: f"{count(int(m[1]))} viename"
        yield r"(?<!\w)([Oo]mega)[ -–]?([369])(?!\w|[.,]\d)", lambda m: f"{m[1]} {count(int(m[2]))}"
        yield r"(?<!\w)([Mm])aks\.(?=\s\d)", lambda m: f"{'D' if m[1] == 'M' else 'd'}augiausia"
        yield (
            (
                r"(?<![\w.,/-])(?<!LT\d\d )(?<!LT \d\d )(?!(?:19|20)\d\d (?:19|20)\d\d )(?:\d{4}[ -]){3}\d{4}(?!\w"
                r"|[ .,/-]\d)"
            ),
            lambda m: ", ".join(map(spell, re.findall(r"\d+", m[0]))),
        )
        yield r"(?i)(?<=\bpin )((?:kodas )?)(\d{4,6})(?!\w|[.,]\d)", lambda m: m[1] + groups(m[2])
        # "1.8 benzinas", "variklis 1.6".
        yield (
            START + r"([0-6])[.,](\d)(?=\s?(?:benz|dyz|TDI|TSI|TFSI|HDI|HDi|TDCI|TDCi|CDI|CDTI|dCi|CRDI|FSI)(?!inė))"
            r"|(?<=variklis )([0-6])\.(\d)(?!\w|[.,]\d|\s?l(?!\w))",
            lambda m: " ".join(count(int(part)) for part in m.groups() if part),
        )
        yield (
            rf"(?<!\w)[Øø]\s?({N})\s?(mm|MM|cm|CM|m)(?!\w)",
            lambda m: f"{measure(m[1], UNITS[m[2]], 'g')} skersmens",
        )
        # "-15...-20 laipsnių".
        yield (
            (
                r"(?<![\w.,-])[-−–](\d\d?)(?:\s?°C?)?\s?(?:\.\.\.?|…|[-–])\s?([-−–+]?)(\d\d?)\s?(°\s?C|°|laipsni\w+"
                r"|(?=,|\s*$))(?!\w)"
            ),
            lambda m: (
                f"nuo minus {count(int(m[1]), 'm', 'g')} iki {'plius ' if m[2] == '+' else 'minus ' if m[2] else ''}"
                + (measure(m[3], UNITS["°C" if "C" in m[4] else "°"], "g") if m[4] else count(int(m[3]), "m", "g"))
                if m[4] or (m[2] and "." in m[0])
                else None
            ),
        )
        # "2 val. š. miltų", "(1-2 val.) aliejaus": spoons, no hours.
        yield (
            START + r"(\d)(?:\s?[-–]\s?(\d))?\s?val\.(?:\s?š\.|(?=\)?\s(?i:[^\W\d_]+inio\s)?"
            r"(?i:aliejaus|cukraus|druskos|medaus|miltų|acto|sviesto|grietinės|krakmolo|sodos|pomidorų"
            r"|majonezo)(?!\w)))",
            lambda m: self._measured(m, [m[1], m[2]], "valgomasis šaukštas"),
        )
        yield r"(?<=\d),[-–](?![\w-])", lambda _: ""
        # "2 vnt./pirkėjui".
        yield (
            (
                r"(?<=[a-zž.])/(?=(?:pirkėj|klient|dalyvi|vaik|sveči|lankytoj|namų ūki)ui(?!\w)|(?:šeim|komand"
                r"|porcij)ai(?!\w))"
            ),
            lambda _: " ",
        )
        yield (
            rf"(?<=\d )({LOW}+(?:ai|as|os|ės|ys|ų))/(?:asm|žm)(?!\w)\.?",
            lambda m: f"{m[1]} vienam asmeniui{self._stop(m)}",
        )
        yield (
            rf"(?<![\w.-])({DAY_LETTER}){DASH}({DAY_LETTER}){OPEN}",
            lambda m: "nuo {}io iki {}io".format(*(WEEK[DAY_LETTERS[day.strip(".")]] for day in m.groups())),
        )
        yield (
            rf"(?<![\w.-])({DAY_LETTER}(?:(?:, | ir ){DAY_LETTER})*){OPEN}",
            lambda m: (
                re.sub(
                    DAY_LETTER,
                    lambda day: (
                        WEEK[DAY_LETTERS[day[0].strip(".")]]
                        + ("io" if re.search(r"(?i)(?<!\w)(?:iki|nuo) $", before(m)) else "į")
                    ),
                    m[1],
                )
                if m[1] not in {"S", "Š", "S.", "Ketv."} or re.search(r"(?<!\w)(?:Pr|Pn|Št|Š|VI?)(?!\w)", before(m))
                else None
            ),
        )
        # Working days: "dirbu I–VI".
        yield (
            r"(?<![\w.])I\s?[-–—]\s?(VII|VI|V)(?=\s?(?:[,;:).]|\d|tel|nuo|$|\n))",
            lambda m: (
                "nuo pirmadienio iki " + {"V": "penktadienio", "VI": "šeštadienio", "VII": "sekmadienio"}[m[1]]
                if after(m)[:1] != "." or re.search(r"(?i)(?:dirb|atidar|darbo)\w*[^.!?]{0,20}$", before(m))
                else None
            ),
        )
        yield START + r"(\d+)w(?![\w-])", lambda m: measure(m[1], "vatas", self._case_of(m))
        yield r"(?<![\w,.])([2-9])[ -]?i?ese(?!\w)", lambda m: TOGETHER[int(m[1]) - 2]
        yield r"(?<=\d )TV(?=\s(?:vitam|per |kas |\w*dien)|[,.;)]|\s?$)", self._vitamin
        yield r"(?<=\bper )men(?!\w)\.?", lambda _: "mėnesį"
        yield r"(?<=\btel\. )vid\.(?=\s?\d)", lambda _: "vidinis"
        yield (
            r"(?<![\w.])([Mm])in\.?(?=\s\d)",
            lambda m: ("M" if m[1] == "M" else "m") + "ažiausiai" if not re.search(r"\d $", before(m)) else None,
        )
        # "Poilsio dienos: VI, VII".
        yield (
            rf"(?<=dienos: ){WEEKDAY}(?:(?:, ?| ir ){WEEKDAY})*(?!\w)",
            lambda m: re.sub(WEEKDAY, lambda day: WEEK[from_roman(day[0]) - 1] + "is", m[0]),
        )
        # "2b kl. mokiniai".
        yield (
            r"(?:(?<=\d[a-hA-H] )|(?<=\d[a-hA-H]))kl\.(?=\s?[a-zčš])",
            lambda _: "klasės",
        )
        yield (
            START + r"(\d+)\spsl\.",
            lambda m: (
                f"{nth(int(m[1]), 'm', 'sn')} puslapis{self._stop(m)}"
                if re.search(r"(?i)(?:pratim|užd|skyri|sk\.|tem|Nr)[^!?\n]{0,12}, $", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d+)\s?(d|sav|mėn)\.(?!\s?d\.)",
            lambda m: (
                measure(m[1], {"d": "diena", "sav": "savaitė", "mėn": "mėnuo"}[m[2]], "a") + self._stop(m)
                if re.search(r"(?i)(?:per (?:dieną|parą|d\.)|kart(?:ą|us)|(?:tab|kaps)\.),? $", before(m))
                else None
            ),
        )
        # "XIX a. pab. pastatas", "XX a. 9 deš.".
        yield (
            r"(?<=[XVI] a\. )(pab|pr|vid)\.(?!\s?(?:Kr|m\.))",
            lambda m: (
                {"pab": "pabaig", "pr": "pradži", "vid": "vidur"}[m[1]]
                + (
                    ("io" if m[1] == "vid" else "os")
                    if re.match(rf"\s{LOW}{{3}}", after(m))
                    else ("yje" if m[1] == "vid" else "oje") + self._stop(m)
                )
            ),
        )
        yield (
            r"(?<![\w.])([XVI]+)\s?a\.\s(\d)(?:-\w+)?\s?(?:deš|dešimtm)\.",
            lambda m: (
                f"{nth(from_roman(m[1]), 'm', 'sg')} amžiaus "
                + (
                    f"{nth(int(m[2]), 'm', 'sg')} dešimtmečio"
                    if re.match(rf"\s{LOW}{{3}}", after(m))
                    else f"{nth(int(m[2]), 'm', 'sl')} dešimtmetyje{self._stop(m)}"
                )
            ),
        )
        yield r"(?<=\d, )vid\.(?=\s?\d{2,4}(?:\s*$|[,;)\n]))", lambda _: "vidaus telefonas"
        yield (
            START + r"([2-9]\d00)\s?K(?!\w)",
            lambda m: (
                measure(m[1], "kelvinas", "n")
                if re.search(r"(?i)(?:lemp|LED|švies|E27|E14|GU10|spalv|\d\s?W)[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        # "(g. 1974-04-28 Telšiuose)".
        yield (
            r"(?<=\()g\.\s?(?=\d{4})",
            lambda m: "gimusi " if re.search(r"(?:[aė]|Ė|A|IENĖ) \($", before(m)) else "gimęs ",
        )
        yield r"(?<=kiekvieno )mėn\.|(?<=[kš]ito )mėn\.|(?<=šio )mėn\.", lambda _: "mėnesio"
        yield (
            START + r"(\d+)\s?suaug\.?(?!\w)",
            lambda m: f"{count(int(m[1]), 'm', case := governed(before(m)) or 'n')} {GROWN_UP[case]}",
        )
        yield (
            START + r"(\d+)\s?[-–]?\s?(procentin\w+\b)(?! punkt)",
            lambda m: ("šimta" if m[1] == "100" else self._half(int(m[1]))) + m[2],
        )
        yield (
            START + r"([2-9])[xX×](?=\s([^\W\d_]{3,})(?!\w))",
            lambda m: (
                measure(m[1], "kartas", "a")
                if re.search(r"(?:a|as|ė|us|o|is|ys)$", m[2]) and not re.match(r"\w+(?:ius|us) ", m[2] + " ")
                else None
            ),
        )
        # "Kepti 180 °C 40 min.".
        yield (
            START + r"([12]\d[05])\s?(?:°\s?C|°|C|laipsn\w+)(?!\w)(?!\s?(?:temp|orkait|karšt|įkait|kamp))",
            lambda m: (
                measure(m[1], "laipsnis ~Celsijaus" if "C" in m[0] else "laipsnis", "g") + " temperatūroje"
                if re.search(
                    r"(?i)(?<!\w)(?:kep|pakep|iškep)\w*(?!\w)[^.!?\n]{0,15}(?:\d+\s?min\.?,? |\d ?val\.,? | )$",
                    before(m),
                )
                and not governed(before(m), verbs=False)
                else None
            ),
        )
        yield r"(?:(?<=°C )|(?<=laipsnių ))temp\.", lambda m: f"temperatūroje{self._stop(m)}"
        yield START + rf"({N})\s?in(?=\)|,\s|\s\(|\s?x\s?\d)", lambda m: measure(m[1], "colis", self._case_of(m))
        # "3 a. iš 5", "II a., 12 but.", "kab. 214, II a.".
        yield (
            START + r"(\d\d?|(?:X?(?:IX|IV|V?I{1,3}|V)|X))\s?a\.(?=,?\s?(?:iš\s\d|be\slift|su\slift|\d+\s?(?:but|bt|kab"
            r"|k)\.|(?:but|bt|kab)\.))",
            lambda m: f"{nth(int(m[1]) if m[1].isdigit() else from_roman(m[1]), 'm', 'sn')} aukštas",
        )
        yield (
            r"(?<![\w.])((?:X?(?:IX|IV|V?I{1,3}|V)|X))\s?a\.",
            lambda m: (
                f"{nth(from_roman(m[1]), 'm', 'sn')} aukštas{self._stop(m)}"
                if re.search(r"(?i)(?:(?:kab|but|bt|aud)\. ?\d*|\d ?(?:kab|but|bt|aud)\.|\bg\. ?\d+\w?),? $", before(m))
                else None
            ),
        )
        # "ir kt." is one more of the row before it.
        yield r"(?<=\sir )kt\.", self._others
        yield (
            rf"(?<=[A-ZĄČĘĖĮŠŲŪŽ](?:Ų|O|S) )(K|SEN)\.(?=\s{CAPITAL}{{2}}|\s?$|\n)",
            lambda m: {"K": "kaimas", "SEN": "seniūnija"}[m[1]],
        )
        yield r"(?<![\w,.])4\s?[xX×]\s?4(?![\w,.]\d|\w)", lambda _: "keturi ant keturių"
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['months'])})\.? (\d\d?),? (\d{{4}})(?!\w)",
            lambda m: f"{m[1]} {english(int(m[2]))}, {english(int(m[3]))}",
        )
        yield (
            rf"(?<!\w)(\d\d?) ({longest_first(ENGLISH['months'])}) (\d{{4}})(?!\w)",
            lambda m: f"{english(int(m[1]))} {m[2]} {english(int(m[3]))}",
        )
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    @staticmethod
    def _vitamin(m: re.Match[str]) -> str | None:
        """Units of a vitamin, "2000 TV", but not "100 TV" of a shop."""
        written = re.search(r"([1-9]\d*)[ .]?00 $", before(m))
        return "tarptautinių vienetų" if written else None

    def _others(self, m: re.Match[str]) -> str:
        """The reading: "Latvijos, Estijos ir kt." is "ir kitų", "stalus ir kt." "ir kitus"."""
        word = re.search(r"([^\W\d_]+)\W{0,2}\sir $", before(m))
        case = next((case for end, case in ENDS if word and word[1].endswith(end)), "n")
        if word and (
            word[1].endswith("ų") or (word[1][0].isupper() and word[1].endswith(("os", "ės", "ies", "io", "jo")))
        ):
            case = "g"
        said = {"a": "kitus", "d": "kitiems", "i": "kitais", "l": "kituose", "g": "kitų", "n": "kiti"}[case]
        return said + ("." if re.match(rf"\s*(?:$|\n|\s{CAPITAL})", after(m)) else "")

    def _phones(self) -> Iterable[Step]:
        # "Telefonas:862210997El. paštas".
        yield START + rf"86\d{{7}}(?={CAPITAL}{LOW})", lambda m: f"{groups(m[0])} "
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "žvaigždutė", "#": "grotelės"}.get(part) or spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(370|[1-9]\d{0,2})[ /-]*((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)",
            lambda m: f"plius {spell(m[1])}, {groups(m[2])}" + ("," if re.match(r" \+?\d", after(m)) else ""),
        )
        yield (
            (
                r"(?<![\w.,/:-])\(?8[ -]?\(?[ -]?\d{1,3}\)?(?:[ -]{1,3}\d{2,5}){1,4}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])(?:86\d{7}|370\d{8}|8[3-5]\d{7})(?!\w)|(?<![\w.,/:-])0 ?6\d\d[ -]?\d{5}(?!\w)"
            ),
            lambda m: (
                groups(m[0])
                if len(re.sub(r"\D", "", m[0])) in {9, 11}
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (not re.fullmatch(N, m[0]) or (m[0].isdigit() and not m[0].endswith("000")))
                else None
            ),
        )
        yield r"(?<![\w(])\(\d{3}\)\s?\d{3}[- ]\d{4}(?!\w)", lambda m: groups(m[0])
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and "/" not in m[0]
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH}|{YEAR_WORD})", after(m))
                and not re.fullmatch(rf"{YEAR}(?:[-/]\d{{2,4}})?|\d\d0(?:-\d\d0)+", m[0])
                else None
            ),
        )
        # The help lines of any country, where somebody calls them.
        yield (
            r"(?<!\w)(?:911|999|112|0?1[0-2]|18\d\d)(?!\w|[.,]\d)",
            lambda m: spell(m[0]) if CALL.search(before(m)) else None,
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + groups(m[2])
        yield (
            r"(?<!\w)LT\s?(\d\d)((?:\s?\d{4}){4}|(?:\s?\d{4}){4}\d{2})(?!\w)",
            lambda m: f"LT {spell(m[1])}, " + ", ".join(map(spell, re.findall(r"\d{4}", m[2].replace(" ", "")))),
        )
        yield START + r"[A-Z]{0,2}\d{3}[- ]\d{3}[- ]\d{3,4}" + END, self._long_phone

    def _dates(self) -> Iterable[Step]:
        # Glued by the page: "projektui2023-05-17", "2014.07.29Praėjusią".
        yield (
            rf"(?<={LOW}{LOW})({YEAR})([-.])(0\d|1[0-2])\2([0-3]\d)(?!\w|[.:/-]\d)",
            lambda m: f" {said}" if (said := self._date(m, m[4], int(m[3]), m[1])) else None,
        )
        yield (
            START + rf"({YEAR})([-.])(0\d|1[0-2])\2([0-3]\d)(?={CAPITAL}{LOW})",
            lambda m: f"{said} " if (said := self._date(m, m[4], int(m[3]), m[1])) else None,
        )
        # "Akcija 12.27–12.31".
        yield (
            START + r"(0[1-9]|1[0-2])\.([0-3]\d)\s?[-–]\s?(0[1-9]|1[0-2])\.([0-3]\d)(\s?d\.(?!\s?d\.))?" + END,
            lambda m: (
                f"nuo {self._month(int(m[1]), 'g')} {nth(int(m[2]), 'f', 'sg')}"
                f" iki {self._month(int(m[3]), 'g')} {nth(int(m[4]), 'f', 'sg')} dienos{self._stop(m) if m[5] else ''}"
                if is_date(m[2])
                and is_date(m[4])
                and (
                    m[5]
                    or (m[1] > "08" and m[3] < "06")
                    or (
                        (m[2][1] not in "05" or m[4][1] not in "05")
                        and (DATE_NEAR.search(before(m)) or re.match(r"\s(?:atostog|nedirb|akcij|uždar)", after(m)))
                    )
                )
                else None
            ),
        )
        # "Nuo 1904/05 mokslo metų".
        yield (
            START + rf"({YEAR})/(\d\d)(?=\s(?:mokslo|m\.\s?m\.|sezon))",
            lambda m: f"{nth(int(m[1]), 'm', 'pg')}, {nth(self._late(m[1], m[2]), 'm', 'pg')}",
        )
        yield START + r"(\d+(?:(?:,\s?|\s(?:ir|bei|ar)\s)\d+)+)\s?str\.", self._articles
        # "25 str. 1 d. 3 p." has no days.
        yield (
            START + r"((?:\d+\.)?\d+)\s?str\.(?:,?\s?(\d+)\s?d(?:\.|alis|alies|alį))?(?:,?\s?(\d+)\s?p\.)?(?!\w)",
            self._article,
        )
        # "08 09 - 08 11", "03-19 – 03-21".
        yield (
            START + r"(0[1-9]|1[0-2])([-/. ])([0-3]\d)(?:\s[-–—]\s|–)(0[1-9]|1[0-2])\2([0-3]\d)" + END,
            lambda m: (
                f"nuo {self._month(int(m[1]), 'g')} {nth(int(m[3]), 'f', 'sg')}"
                f" iki {self._month(int(m[4]), 'g')} {nth(int(m[5]), 'f', 'sg')} dienos"
                if is_date(m[3], m[1])
                and is_date(m[5], m[4])
                and (m[2] != "." or (int(m[1]) < 6 and DATED.search(before(m))))
                else None
            ),
        )
        year = rf"({YEAR})\s?(?:{YEAR_SHORT}|metų)?,?\s?"
        yield (
            START + rf"({YEAR})([-/. ])(0\d|1[0-2])\2(\d\d)(?:T(?=\d))?(?:\s?{DAY_WORD})?(?!\w|[.:/-]\d)",
            lambda m: self._date(m, m[4], int(m[3]), m[1]),
        )
        yield (
            START + rf"(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR})(?!\w|[.:/-]\d)",
            lambda m: self._date(m, m[1], int(m[3]), m[4]) or self._date(m, m[3], int(m[1]), m[4]),
        )
        # "24.12.24".
        yield (
            START + r"(\d\d?)\.(\d\d)\.(2\d)(?!\w|[.:/-]\d)",
            lambda m: self._date(m, m[1], int(m[2]), f"20{m[3]}") if not VERSION.search(before(m)) else None,
        )
        yield (
            START + rf"({YEAR})[-/.](0[1-9]|1[0-2])" + END,
            lambda m: (
                f"{nth(int(m[1]), 'm', 'pg')} metų {self._month(int(m[2]), governed(before(m), 'time') or 'n')}"
                if not re.search(r"(?i)(?:nr\.?|№) ?$", before(m))
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w-])(?:{year})?({MONTH})\s(\d\d?)(?:\s?{DAY_WORD})?{DASH}(?:{year})?({MONTH})\s(\d\d?)"
                rf"(?:\s?{DAY_WORD})?(?!\w|[.,:-]\d)"
            ),
            self._long_date_range,
        )
        yield (
            (
                rf"(?<![\w-])(?:{year})?({MONTH})(?:\smėn\.)?\s(\d\d?)"
                rf"(?:{DASH}|\s?(?:,|ir|bei)\s|[,/](?=\d\d?\s?{DAY_WORD}))(\d\d?)"
                rf"(?:\s?{DAY_WORD})?(?!\w|[.,:-]\d|\s?(?:{O_CLOCK}|{UNIT}|{MONEYS}))"
            ),
            self._date_range,
        )
        yield (
            (
                rf"(?<![\w-])(?:{year})?({MONTH})(\s(?:mėn\.|mėnesio))?,?\s(\d\d?)(?:\s?({DAY_WORD}))?"
                rf"(?!\w|[.,:]\d|\s?-\s?{LOW}|\s?(?:{O_CLOCK}|{MONEYS}|{BIGS}|proc))"
            ),
            self._long_date,
        )
        # A month as the subject or with a year: "spalis 25", "2018 m. gruodį".
        yield (
            START
            + rf"(\d\d?)(?:\.|-(?:oji|ąją|a|ą))?\s({MONTH})(?:\s({YEAR}))?(?:\s?{YEAR_SHORT}|\s?{YEAR_WORD})?(?!\w)",
            lambda m: (
                (f"{nth(int(m[3]), 'm', 'pg')} metų " if m[3] else "")
                + f"{self._written(m[2])} {nth(int(m[1]), 'f', 'sa')} dieną"
                if is_date(m[1]) and (m[3] or m[2][-1] != ".")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\s(?i:({longest_first(MONTHS)}))(?:\s({YEAR}))?(?!\w)",
            lambda m: (
                (f"{nth(int(m[3]), 'm', 'pg')} metų " if m[3] else "")
                + f"{decline(m[2].lower())['sg']} {nth(int(m[1]), 'f', 'sa')} dieną"
                if is_date(m[1])
                else None
            ),
        )
        yield (
            START + r"(0[1-9]|1[0-2])([-.])([0-3]\d)(?:\.(?!\d))?(?!\s?[-–]\s?\d)" + END,
            lambda m: (
                self._date(m, m[3], int(m[1]), None)
                if (
                    (
                        DATED.search(ahead := re.sub(r"\b[01]\d\.\d\d (?:ir|arba|ar) $", "", before(m)))
                        or (
                            (m[3][1] not in "05" and int(m[3]) > 12 and DATE_NEAR.search(ahead))
                            and not re.match(r"\s(?:metų|m\.|žmon|asm|vaik|min)", after(m))
                        )
                    )
                    and not re.match(rf"\s?(?:{O_CLOCK}|{UNIT}|{MONEYS})", after(m))
                )
                # "Posėdis 03-19 10 val.".
                or (m[2] == "-" and re.match(r",?\s(?:\d\d?(?:[:.]\d\d)?\s?val|\d\d?:\d\d)", after(m)))
                # "06-13 koncertas".
                or (
                    m[2] == "-"
                    and m[1][0] == "0"
                    and not CODE.search(before(m))
                    and re.search(rf"(?:^|\n|[,;] |{LOW}{{3}} )$", before(m))
                    and re.match(rf"\s{LOW}{{3}}|[,.]?\s*$", after(m))
                )
                else None
            ),
        )
        yield (
            START + r"(\d\d?)(?:" + DASH + r"(\d\d?))?\s?d(?:\.(?!\s?d\.)|(?!['’]?[\w.]))",
            self._days,
        )
        # A month with "mėn.": "kovo mėn.".
        yield (
            rf"(?<!\w)({MONTH})\s?mėn(?:\.|(?!\w))",
            self._named_month,
        )
        yield (
            rf"(?<![\w-])({WEEKDAY}){DASH}({WEEKDAY})(?=,?:?\s?(?:nuo\s)?\d)",
            lambda m: f"nuo {WEEK[from_roman(m[1]) - 1]}io iki {WEEK[from_roman(m[2]) - 1]}io",
        )
        yield (
            rf"(?<![\w-])({WEEKDAY}(?:(?:, | ir ){WEEKDAY})+)(?=,?:?\s(?:nuo\s)?\d\d?(?:[.:]\d\d)?\s?[-–]\s?\d)",
            lambda m: re.sub("[IV]+", lambda day: f"{WEEK[from_roman(day[0]) - 1]}į", m[1]),
        )
        yield (
            (
                rf"(?<![\w-])({WEEKDAY})(?=,?:?\s(?:[-–]\s)?(?:nuo\s)?\d\d?(?:[.:]\d\d)?\s?[-–]\s?\d"
                rf"|\s(?:[-–]\s)?(?:nedirb|poils|laisv))"
            ),
            lambda m: f"{WEEK[from_roman(m[1]) - 1]}į",
        )

    def _years(self) -> Iterable[Step]:
        yield (
            START + rf"({YEAR})(?:\s?{YEAR_SHORT})?\s?[-–/]\s?({YEAR}|\d\d)\s?m\.\s?m(?:\.|(?!\w))",
            lambda m: (
                f"{nth(int(m[1]), 'm', 'pi')}, {nth(self._late(m[1], m[2]), 'm', 'pi')} mokslo metais{self._stop(m)}"
            ),
        )
        yield (
            START + rf"({YEAR})(?:\s?{YEAR_SHORT})?{DASH}({YEAR}|\d\d)"
            rf"(?:\s?({YEAR_WORD})|\s?({YEAR_SHORT})|(?!\w|[.,:/-]\d))",
            self._year_range,
        )
        yield (
            START + rf"({YEAR})(?=(?:,?\s(?:ir |ar |arba |bei |o )?(?:{YEAR})){{1,5}}\s?(?:({YEAR_WORD})|m\.))",
            lambda m: nth(int(m[1]), "m", f"p{YEARS.get((m[2] or 'metais').lower(), 'g')}"),
        )
        # "Nuo1988 metų".
        yield rf"(?:(?<=\b[Nn]uo)|(?<=\b[Ii]ki))({YEAR})\s?({YEAR_WORD})", self._year
        yield (
            START + rf"(\d{{3,4}})\s?({YEAR_WORD})",
            self._year,
        )
        # A car for sale: "Golf, 2014 m., dyzelis".
        yield (
            START + rf"({YEAR})\s?m\.(?=,\s?(?:\d[.,]\d|dyz|benz|hibrid|rida|automat|mechan))",
            lambda m: f"{nth(int(m[1]), 'm', 'pg')} metų",
        )
        yield START + rf"({YEAR})\s?{YEAR_SHORT}", self._short_year
        yield (
            START + rf"({YEAR})(?![\w%]|[.,/:]\d|\s?[-–—]\s?\d|\s?[-–—]\s?{LOW}|\s{LOW}+ų(?!\w))",
            self._bare_year,
        )

    def _times(self) -> Iterable[Step]:
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)(?![.:/]?\d)",
            lambda m: self._verses(m[1], m[2]) if BIBLE.search(before(m)) else None,
        )
        time = rf"{HOUR}(?:\s?(?:[:.]|{O_CLOCK}\s?){MINUTES}(?!\d)(?:\s?min\.)?)?"
        yield (
            START + rf"{time}(\s?{O_CLOCK})?({DASH}|\s(?:iki|ir|arba)\s){time}(\s?{O_CLOCK})?"
            rf"(?![\w%]|[.,:/]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + r"(\d+)\s?min\.?\s?(?:ir\s)?(\d\d?)\s?(?:sek\.|sek|s)(?!\w)",
            lambda m: " ".join(
                measure(part, noun, governed(before(m), "time") or "n")
                for part, noun in ((m[1], "minutė"), (m[2], "sekundė"))
            ),
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                ", ".join(
                    measure(str(int(part)), noun, governed(before(m), "time") or "n")
                    for part, noun in zip(m.groups(), ("valanda", "minutė", "sekundė"), strict=True)
                    if part.strip("0")
                )
                or None
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                " ".join(
                    measure(part, noun, governed(before(m), "time") or "n")
                    for part, noun in ((m[1], "minutė"), (f"{int(m[2])},{m[3]}", "sekundė"))
                )
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        # "1.4. Šios taisyklės" is a heading, "10.30 Registracija" a programme.
        yield (
            START + rf"(\d\d?)\.(\d\d?)(\.?)(?=\s{CAPITAL}{LOW})",
            lambda m: (
                (
                    self._clock_of(m)
                    if not m[3] and re.fullmatch(r"[0-5][05]", m[2]) and 6 <= int(m[1]) < 24
                    else self._points(f"{m[1]}.{m[2]}") + m[3]
                )
                if re.search(r"(?:^|[.!?;:)\n]\s?)$", before(m))
                else None
            ),
        )
        # "2 val. 15 min." may be a time or how long something takes.
        yield (
            START + rf"{HOUR}\s?(?:{O_CLOCK}|(?:h|val)(?=\d))\s?(?:ir\s)?(\d\d?)\s?min(?:\.|(?!\w))",
            self._hours_and_minutes,
        )
        yield START + rf"{HOUR}\s?[.:]\s?{MINUTES}\s?{O_CLOCK}", self._clock_of
        yield (
            START + rf"{HOUR}:{MINUTES}" + END,
            lambda m: (
                measure(m[1], "valanda", "n") + (f" {measure(m[2], 'minutė', 'n')}" if int(m[2]) else "")
                if re.search(r"(?i)(?<!\w)trukm\w+:?\s?~?$", before(m))
                else self._clock_of(m)
                if not RATIO.search(before(m))
                and not self._is_result(m)
                and not re.search(r"(?i)(?:\d\s?k?m|nubėg\w+|įveik\w+|plauk\w+) per $", before(m))
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\.{MINUTES}(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock_of(m)
                if (
                    (POINTED.search(before(m)) and m[2][1] in "05")
                    or (TRAVELS.search(before(m)) and not re.search(r"\d $", before(m)))
                    or AT_DAY.search(before(m))
                )
                and not VERSION.search(before(m))
                and not things(2, after(m))
                else None
            ),
        )
        yield START + rf"{HOUR}\s?(?:val\.?|vl\.)(?!\w)(?!\s?/)", self._hour
        yield (
            START + r"([1-9]|1[0-2])(?=\s(?:ryto|vakaro|nakties)"
            r"(?:\s?[.,;!?)]|\s*$|\s(?:ir|iki|iš|jau|bus|buvo|į|prie|su|kai)\s))",
            lambda m: nth(int(m[1]), "f", "s" + ("g" if governed(before(m), "time", verbs=False) == "g" else "a")),
        )
        yield (
            START + rf"{HOUR}\s?h(?=\s(?:ryt|vakar(?!\w)|vakar[eo]|nakt|popiet))",
            lambda m: self._clock(m[1], None, self._when(m)),
        )
        # "Nuo 14 iki 16 nebus vandens", "susitinkam 7".
        yield (
            START + rf"{HOUR} iki {HOUR}(?![\w%°/+]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                f"{nth(int(m[1]), 'f', 'sg')} iki {nth(int(m[2]), 'f', 'sg')}"
                if re.search(r"(?i)(?<!\w)nuo $", before(m))
                and int(m[1]) != int(m[2])
                and (OUTAGE.search(before(m)) or OUTAGE.match(after(m)))
                and (OUTAGE.match(after(m)) or not things(12, after(m)))
                else None
            ),
        )
        yield (
            START + r"([5-9]|1\d|2[0-3])(?=\s*(?:$|\n|[,;!?)](?!\d)|\.\s*(?:$|[A-ZŠŽČ])|\s(?:prie|ryt|vakar|kaip|ar"
            r"|gerai|ok|jei)(?:\s|$)))",
            lambda m: (
                nth(int(m[1]), "f", "sa")
                if re.search(
                    (
                        r"(?i)(?<!\w)(?:susitink\w+|susitik\w+|ateik\w*|kelsi\w+|keliuosi|prasid\w+|pradžia)(?: jau|"
                        r" tik)? $"
                    ),
                    before(m),
                )
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\s?h(?!\w|\s?/)",
            lambda m: self._clock(m[1], None, self._when(m)) if TRAVELS.search(before(m)) and int(m[1]) > 5 else None,
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "5-oji", "2010-ųjų", "29-erių", "17-metis", "3-aukštis"."""
        written = longest_first(WRITTEN)
        yield (
            START + rf"(\d+)\s?[-–]\s?(\d+)\s?[-–]\s?({written})(?!\w)",
            lambda m: (
                f"{first} {last}"
                if (first := self._ending(int(m[1]), m[3], after(m)))
                and (last := self._ending(int(m[2]), m[3], after(m)))
                else None
            ),
        )
        yield (
            START + rf"(\d+)(?:\s?[-–‑]\s?|’|')({written})(?!\w)",
            lambda m: self._ending(int(m[1]), m[2], after(m)),
        )
        yield (
            START + rf"({longest_first(MARKS)})\s?-?\s?(uk\w+)",
            lambda m: MARKS[m[1]] + m[2],
        )
        # Glued, only what is no unit: "5oji", "3ias".
        yield (
            START + rf"(\d+)({longest_first(end for end in WRITTEN if len(end) > 1 and end not in UNITS)})(?!\w)",
            lambda m: self._ending(int(m[1]), m[2], after(m)),
        )
        yield (
            START + rf"(\d+)(?:{DASH}(\d+))?(?:\s?[-–]\s?|(?=me(?:ti|tė|č)))(?!met(?:ai|ų|us|ams|ais|uose|u)(?!\w))"
            r"((?:me[tč]|dien|aukšt|litr|kamp|viet|kambar|ženkl|dur)\w+)",
            lambda m: " ".join(f"{self._half(int(part))}{m[3]}" for part in m.groups()[:2] if part),
        )

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        yield (
            rf"(?<={LOW}{LOW})(\d+[.,]\d\d)\s?€(?!\w)",
            lambda m: " " + self._amount(m, [m[1], None], None, MONEY["€"], None),
        )
        # "33,71 € / 8 g".
        yield (
            rf"(?:(?<=€)|(?<=[Ee][Uu][Rr]))\s?/\s?({N})\s?({UNIT})(?!\w)",
            lambda m: f" už {measure(m[1], UNITS[m[2]], 'a')}" if m[1] != "1" else None,
        )
        yield r"(?<=€)\s?/\s?1\s?vnt(?!\w)\.?", lambda m: f" už vieną vienetą{self._stop(m)}"
        yield (
            rf"(?<![\w.,])([-−])?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?(?=[A-Za-z]){MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                self._amount(m, [m[3], m[4]], m[5], MONEY[m[2]], m[6])
                if not re.search(r"\d ?$", before(m)) or (re.search(r"[.,]\d\d $", before(m)) and m[2] in "$€£")
                else None
            ),
        )
        yield (
            rf"{START}(-)?({N})(?:\s?{MONEYS})?(?:{DASH}({N}))?{big}\s?({MONEYS}){PERS}(?:(?<=[\w])\.(?=\s[a-z\d]))?",
            lambda m: self._amount(m, [m[2], m[3]], m[4], MONEY[m[5]], m[6]),
        )
        yield (
            START + r"[-−](\d+)\s?%(?=\s(nuolaid|pigiau))",
            lambda m: measure(m[1], "procentas", "g" if m[2] == "nuolaid" else "i"),
        )
        yield (
            START + rf"(\d+(?:[.,]\d+)?)[eE](?!\w){PERS}",
            lambda m: self._amount(m, [m[1], None], None, MONEY["€"], m[2]),
        )
        yield r"(?<!\w)€(?!\w)|(?<=\s)(?:EUR|Eur)(?!\w)", lambda _: "eurų"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "dolerių"

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        yield (
            START + r"1/(2|4|8|16)[ -]?(final\w+)",
            lambda m: {"2": "pus", "4": "ketvirt", "8": "aštunt", "16": "šešiolikt"}[m[1]] + m[2],
        )
        # 1/4" is an inch size.
        yield (
            START + r"([1357])/(2|4|8)\s?[\"”″](?!\w)",
            lambda m: (
                self._fraction(m, None, int(m[1]), int(m[2]), "inch")
                if not re.search(r"(?<![\d\s])\s?[\"„“][^\"”“]*$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(?:(\d+)(?: | ir |-(?=1/2)))?([1-9])/([2-9]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{number(m[1])} iš {count(int(m[2]), 'm', 'g')}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{count(int(m[1]))} ir {count(int(m[2]))}"
                if re.search(r"(?i)(?:kraujospūd|spaudim|spūd|(?<!\w)AKS)\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: (
                f"{count(int(m[1]))} su {'dešimčia' if m[2] == '10' else number(m[2], 'm', 'i')}"
                if RATIO.search(before(m))
                else None
            ),
        )
        yield (
            r"(?<=per )(\d\d?):([0-5]\d)" + END,
            lambda m: (
                f"{measure(m[1], 'minutė', 'a')} {measure(str(int(m[2])), 'sekundė', 'a')}"
                if int(m[1]) > 23 or re.search(r"(?i)(?:\d\s?k?m|nubėg\w+|įveik\w+|plauk\w+) per $", before(m))
                else None
            ),
        )
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and int(m[1]) < 200
                and not things(2, after(m))
                else None
            ),
        )
        yield (
            START + r"\d+(?:/\d+)+" + END,
            lambda m: (" pasvirasis " if re.search(r"(?i)nr\.? ?$", before(m)) else ", ").join(
                map(number, m[0].split("/"))
            ),
        )
        yield (
            r"(?<=Boeing )(\d+)-(\d+)(?!\w)|(?<=Airbus )A?(\d+)-(\d+)(?!\w)",
            lambda m: ", ".join(count(int(part)) for part in m.groups() if part),
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(number, m[0].split("-")))

    def _sums(self) -> Iterable[Step]:
        yield (
            START + r"(9|1[048]|2[1-4])\s?[Kk](?=\s(?i:(?:(?:balt|gelton|raudon|rož|roz)\w+\s)?auks))",
            lambda m: f"{count(int(m[1]), 'm', 'g')} karatų",
        )
        yield (
            (
                rf"(?<![\w)])(?<![\w)]\s)\+\s?(\d\d?)\s?[-–]\s?(\d\d?)(?=\slaipsnių)"
                rf"|(?<={LOW}\s)\+\s?(\d\d?)[-–](\d\d?)(?=\slaipsnių)"
            ),
            lambda m: "nuo plius {} iki {}".format(*(count(int(part), "m", "g") for part in m.groups() if part)),
        )
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plius minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "maždaug "
        yield (
            r"(?<=\d) ?[÷/:] ?(\d+)(?= ?=)",
            lambda m: f" padalyti iš {count(int(m[1]), 'm', 'g')}",
        )
        yield (
            (
                r"(?<=[\w)%]) ?([=≥≤≈])(?<![a-z]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xXхХ*×+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "60x65", "303x216mm".
        yield (
            (
                rf"(?<![\w.,/:-])({N})(?:\s?(?:{UNIT}))?((?:\s?[xXхХ×*]\s?(?:{N})(?:\s?(?:mm|cm"
                rf"|m)(?!\w))?){{1,3}})(?:\s?({UNIT}))?(?!\w)(?!\s?=)"
            ),
            self._size,
        )
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}))?\s?[xXхХ×*]\s?(?=\d)(?!\d+\s?(?:k\.|kart))",
            lambda m: f" {decline(UNITS[m[1]])['pg']} kart " if m[1] else " kart ",
        )
        yield START + r"([23]) ?[xX](?=\s\w+[ąį](?!\w))", lambda m: {"2": "dukart", "3": "triskart"}[m[1]]
        # "2x per dieną", but "1 x Transformatorius" is one of them.
        yield (
            START + r"(\d+) ?[xXхХ×](?=\s|[^\w\s]|$)",
            lambda m: (
                measure(m[1], "kartas", "a")
                if re.match(
                    r"\s(?:per|į|kas|dažniau|daugiau|mažiau|brangiau|pigiau|didesn|mažesn)|[^\w\s]|\s?$", after(m)
                )
                else self._counted(m[1], after(m), governed(before(m)))
            ),
        )
        yield (
            rf"(?<![\w=+×-])[xх×]([1-9])(?!\w|[.,]\d|\s?(?:{UNIT}|{MONEYS}))",
            lambda m: measure(m[1], "kartas", "a"),
        )
        yield r"(?<=[^\W\d_] )[xх×] ?(?=\d)", lambda _: "po "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "daugiau nei "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "mažiau nei "
        yield r"(?<=\s)\+(?=\s\w)|(?<=[²³])\+(?=\w)", lambda _: "plius"
        yield r"(?<=(?<![^\W_])[A-F])\+(?!\w)", lambda _: " plius"
        yield r"[≥≤]\s?(?=\d)", lambda m: "ne mažiau kaip " if m[0][0] == "≥" else "ne daugiau kaip "

    def _labels(self) -> Iterable[Step]:
        """Streets, pages, articles: short nouns with a number before or after them."""
        yield (
            (
                rf"(?<={LOW} )(?<!\bet )(g|pr|al|pl|skg|tak|krant)\.(\s?)"
                r"(?:(\d+)\s?([A-Za-z](?!\w))?(?:\s?[-–/]\s?(\d+)([A-Z](?!\w))?)?(?!\w))?"
            ),
            self._street,
        )
        # "Vilniaus r. sav. taryba", "gyvena Alytaus r.".
        yield (
            rf"(?<=[a-ząčęėįšųūž.] )(k|r|raj|m|sav|apskr|sen|mstl)\.(?=\s?(?:,|\)|$|\n|{CAPITAL}|{TOWNS}))",
            lambda m: (
                (
                    decline(PLACES[f"{m[1]}."])["sg"]
                    if re.match(rf"\s?{TOWNS}|\s{CAPITAL}{LOW}+(?:ių|ų|os|ės|io|o) ", after(m))
                    else self._place(m[1], before(m)) + ("." if re.match(r"\s?(?:$|\n)", after(m)) else "")
                )
                if re.search(rf"(?<!\w){CAPITAL}{LOW}+(?:io|o|ių|ų|ės|os|aus|ies)(?: r\.)? $", before(m))
                else None
            ),
        )
        # "Anglų k.", "lietuvių k. pamoka".
        yield (
            rf"(?<!\w)((?i:{longest_first(DATA['tongues'])})) k\.",
            lambda m: (
                f"{m[1]} "
                + decline("kalba")["s" + ("g" if re.match(rf"\s{LOW}{{3}}", after(m)) else governed(before(m)) or "n")]
                + self._stop(m)
            ),
        )
        # "3/5 a." is the third floor of five.
        yield (
            START + r"(\d\d?)\s?/\s?(\d\d?)\s?(?:a\.(?!\s?š\.)|aukšt\.|aukštas)(?!\w)",
            lambda m: f"{nth(int(m[1]), 'm', 'sn')} aukštas iš {count(int(m[2]), 'm', 'g')}{self._stop(m)}",
        )
        yield (
            START + rf"(\d+)(?:{DASH}(\d+))?\s?(kab|kl|a|aukšt|sk|aud|sem|ketv|k|kamb|p|psl|užd|but|bt|pav"
            rf"|lent)\.(?!\s?\w\.)",
            self._numbered,
        )
        yield (
            r"(?<=\d )kab\.(?!\w)",
            lambda m: decline("kabinetas")["sl" if self._stands(before(m), after(m)) else "sn"],
        )
        labels = longest_first(name for name in BENT if name not in {"d.", "a.", "t.", "k."})
        yield (
            rf"(?<![\w.])(?i:({labels}))\s?(?=(?:[A-Z]{{1,3}}-?)?\d)",
            lambda m: self._like(m[1], self._label(m)) + " ",
        )
        yield r"(?i)(?<=numeris )#\s?(\d+)", lambda m: count(int(m[1]))
        yield r"(?<!\w)(?:№|#)\s?(?=\d)", lambda _: "numeris "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals."""
        yield r"(?<!\w)([Cc][Oo][Vv][Ii][Dd])\s?[-–]?\s?19(?!\d)", lambda m: f"{m[1]} devyniolika"
        yield START + r"(\d{0,3}\d0)['’]?s(?!\w)", lambda m: f"{nth(int(m[1]), 'm', 'pn', definite=True)}"
        yield (
            START
            + r"(\d{1,2})\s?([a-hA-H])(?=(?:(?:,|\s(?:ir|ar|arba|bei))\s?\d\d?\s?[a-hA-H]){1,5}\s?(klas\w+|kl\.))",
            lambda m: self._class(m, alone=True).rstrip(),
        )
        yield (
            START + r"(\d{1,2})\s?([a-hA-H])\s?(?=(klas\w+|kl\.))",
            lambda m: self._class(m, alone=bool(re.search(r"\d\s?[a-hA-H](?:,|\s(?:ir|ar|arba|bei))\s?$", before(m)))),
        )
        yield (
            START + r"(\d{1,3})(?:\s?[-–]\s?(\d{1,3}))?\s?[CС](?!\w)",
            lambda m: (
                self._measured(m, [m[1], m[2]], "laipsnis ~Celsijaus") if m[2] or WARM.search(before(m)) else None
            ),
        )
        yield (
            START + r"(\d+)\s?A(?=\s(?:srov|saugikl|kištuk|įkrov|rozet|automat))",
            lambda m: measure(m[1], "amperas", governed(before(m)) or "g"),
        )
        yield (
            START + r"(\d+(?:,\d+)?)\s?a(?=\s(?:sklyp|žem|plot))",
            lambda m: measure(m[1], "aras", "g"),
        )
        yield (
            START + r"(\d+(?:,\d+)?)\s?a(?!\w)",
            lambda m: (
                measure(m[1], "aras", "n") if re.search(r"(?i)(?<!\w)(?:sklyp|žem|plot)\w* $", before(m)) else None
            ),
        )
        yield r"(?<!\w)(\d\d?)(?=to\d)|(?<=\dto)(\d\d?)(?=[A-Z]|(?!\w))", lambda m: f"{english(int(m[1] or m[2]))} "
        yield (
            (
                r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-Z]{1,3}|[a-z]|-[A-Z]{1,2})?(?!\w"
                r"|-[a-zą-ž])(?!,\d)"
            ),
            self._code,
        )
        yield r"(?<=\d)([A-Z])-(?=\d)", lambda m: f" {m[1]} "
        yield START + rf"(\d+)\s?-(?={LOW}{{4,}}ų(?!\w))", lambda m: count(int(m[1]), "m", "g") + " "
        yield START + r"(\d+)-(?=[a-z]{2,})", lambda m: f"{count(int(m[1]))} " if len(m[1]) < 10 else None
        yield rf"(?<=\d)\.(?={CAPITAL}[^\W\d_]{{2}})", lambda _: ". "
        yield (
            START + r"([2458])\s?K(?=\s(\w+)|\W|$)",
            lambda m: (
                f"{count(int(m[1]), 'm', 'g')} K"
                if re.match(r"(?i)\s(?:atvaizd|vaizd|raišk|ekran|video|monitor|kamer|televiz|kokyb|uhd|tv)", after(m))
                else None
            ),
        )
        # "3.5.1".
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d{1,2})(?!\w|[.,]\d)",
            lambda m: (
                self._points(m[1])
                if VERSION.search(before(m))
                or re.match(r"\s(?:versij|punkt(?!ų)|papunk|poskyr|skyri|lentel|paveiksl)", after(m))
                or re.search(
                    r"(?i)(?:\bnr\.?|numeris|punkt\w+|skyri\w+|nutarim\w+|rezoliucij\w+|straipsn\w+|lentel\w+"
                    r"|\bpav\.) ?$",
                    before(m),
                )
                or re.search(r"[A-Z][a-z]*[A-Z]\w* $", before(m))
                else None
            ),
        )
        numeral = "[IVX]+"
        yield (
            rf"(?<![\w.'’-])({numeral})(?:{DASH}({numeral}))?(?:\s?a\.(?!\s?[ks]\.)|\s(amži\w+))",
            self._century,
        )
        yield (
            rf"(?<![\w.'’-])({numeral})(?:\s?-\s?({longest_first(WRITTEN)}))(?!\w)",
            lambda m: self._ending(from_roman(m[1]), m[2], after(m)) if roman(from_roman(m[1])) == m[1] else None,
        )
        yield (
            rf"(?<![\w.'’-])({numeral})\s?(ketv|pusm|kl|sk|gr)\.",
            self._roman_label,
        )
        yield (
            (
                rf"(?<![\w.'’-])({numeral})(?:{DASH}({numeral}))?"
                rf"(?=(?:(?:,|\s(?:ir|ar|arba|bei))\s{numeral}(?!\w)){{0,6}}\s([^\W\d_]+))"
            ),
            self._roman_noun,
        )
        yield rf"(?<![\w.'’&-])({numeral})(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        # "3,4 ir 6 variantų" is a list.
        yield (
            START
            + rf"([1-8]),([2-9])(?=\s(?:ir|ar|arba|bei)\s([3-9])\s(?!{UNIT}|{MONEYS}|{BIGS})"
            + r"(\w+(?:ų|us|oms|ams|iems))(?!\w))",
            lambda m: (
                ", ".join(self._counted(part, f" {m[4]}", governed(before(m))) for part in (m[1], m[2]))
                if int(m[1]) + 1 == int(m[2]) < int(m[3])
                and not re.match(
                    "procent|punkt|kart|laips|eur|lit|(?:kilo|centi|mili)?metr|gram|kilo|ton|val|min|bal", m[4]
                )
                else None
            ),
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|''|’’)(?=\s?-?(\w*))",
            lambda m: (
                measure(m[1], "colis", governed(before(m)) or "g")
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not re.search(r"(?:^|[\s(])(?:[\"”“„]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT]B)",
            lambda m: f"{count(int(m[1]))}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            START + r"(\d{1,3})\s?m\.\s?(?:ir\s)?(\d\d?)\s?mėn(?:\.|(?!\w))",
            lambda m: (
                f"{self._years_of(int(m[1]), case := self._case_of(m, 'time'))} {measure(m[2], 'mėnuo', case)}"
                f"{self._stop(m)}"
            ),
        )
        yield START + rf"(\d{{1,3}})(?:{DASH}(\d{{1,3}}))?\s?m\.(?!\s?/)", self._ages
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[A-Za-z][/:])|(?<=(?<!\w)[-−–+])|(?<=\d[xXхХ×]))({N})"
                rf"(?:(?:\s?(?:{UNIT}))?{DASH}({N}))?(?:\s?({BIGS}))?\s?({UNIT}){PERS}(?!\d)"
            ),
            self._unit,
        )
        yield (
            START + r"(\d+)\s?(mlrd|mln)\.?\s(\d{1,3})\s?(mln|tūkst)(?:\.|(?!\w))",
            lambda m: count(
                int(m[1]) * (10**9 if m[2] == "mlrd" else 10**6) + int(m[3]) * (10**6 if m[4] == "mln" else 1000),
                "m",
                governed(before(m)) or "n",
            ),
        )
        yield rf"{START}({N})(?:{DASH}({N}))?\s?({BIGS})(?![^\W_])", self._big
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: (
                "plius " if m[1] == "+" else "minus " if m[1] != "–" or not re.match(r"\d+\s\w", after(m)) else None
            ),
        )
        yield rf"{START}({N}){DASH}({N})(?![^\W_]|[.,:/]\d|-[^\W\d_])", self._range
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{number(m[1])} plius"
        # "3,4,5 ar 6 kartus".
        yield (
            START + r"(\d{1,2}(?:,\d{1,2}){2,})(?![\w%]|[.,:/-]\d)",
            lambda m: ", ".join(self._row(m, part) for part in m[1].split(",")),
        )
        # Columns of a table: "43 - - 145 175".
        yield (
            r"(?<=\d )(\d{1,3}) (\d{3})(?=\s*(?:$|\n|\d))|(?<=\d [-–] [-–] )(\d{1,3}) (\d{3})(?=\s*(?:$|\n|\d))",
            lambda m: ", ".join(count(int(part)) for part in m.groups() if part),
        )
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[a-ž][.,]))({N})(?!\d)", self._plain
        yield rf"(?<=[\d%°€])(?:[-–—]|\s[-–—]\s)(?=\d+\s?(?:{UNIT}|{MONEYS}))", lambda _: " iki "
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " taškas "
        yield r"\d+", lambda m: groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else count(int(m[0]))
        # "Kaina už kg", "keli km", "didelis % žmonių".
        yield (
            (
                r"(?<=[^\W\d_] )(kg|km|cm|mm|ml|kWh|kv\.\s?m|m2|m²|%"
                r"|(?:proc|mln|tūkst|mlrd|vnt|min|val|mėn|sav)\.)"
                r"(?![\w/])"
            ),
            self._bare_unit,
        )
        yield (
            rf"(?<=[a-ž\d€])\s?/\s?({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {'už' if re.search(r'(?:eur\w*|€|Lt|ct|[Kk]aina)$', before(m)) else 'per'} {PER[m[1]]}"
                if re.search(r"(?i)(?:eur\w*|€|lt|ct|kaina|kart\w*|proc\.|vnt\.?|val\.?|dien\w+)$", before(m))
                else None
            ),
        )

    def _words(self) -> Iterable[Step]:
        yield r"(?<![\w.])([Šš])v\.\s?(?=(?:ap\.\s?)?([^\W\d_]+)(?: ([^\W\d_]+))?)", self._saint
        # "R. Petraitis" is no "rajonas".
        yield rf"(?<![\w.])R\.(?=\s?(?:{CAPITAL}\.\s?)?{CAPITAL}{LOW}{{2}})", lambda m: m[0]
        titles = longest_first(TITLES)
        yield (
            (
                rf"(?<![\w.])((?:(?i:{titles})\.\s?)+)(?=((?:{CAPITAL}\.\s?)*{CAPITAL}{LOW}+(?:-{CAPITAL}{LOW}+)?)"
                rf"(?:\s({CAPITAL}{LOW}+(?:-{CAPITAL}{LOW}+)?))?)"
            ),
            self._titles,
        )
        yield (
            r"(?<![\w.])([Vv])yr\.\s?(?=([^\W\d_]{3,}))",
            lambda m: (
                f"{m[1]}yriausi{DEFINITE[found[0]][0].split()[CASES.index(found[1])]} "
                if (found := one_of(m[2].lower()))
                else None
            ),
        )
        yield r"(?<![\w.])vid\.(?=\s?\d{2,4}\))", lambda _: "vidinis"
        yield r"(?<=\ba\. )pr\.(?!\s?(?:m\.|Kr))", lambda _: "pradžioje"
        yield r"(?<=\bper )d\.", lambda m: "dieną" + ("." if re.match(rf"\s*(?:$|\n|{CAPITAL})", after(m)) else "")
        yield r"(?<!\w)([Gg])erb\.\s?(?=([^\W\d_]+))", self._dear
        yield (
            r"(?<![\w.])([Tt]el|[Mm]ob)\.(?=\s?[+(\d])",
            lambda m: {"t": "telefonu", "m": "mobiliuoju"}[m[1][0].lower()] if CALLED.search(before(m)) else None,
        )
        yield rf"(?<![\w.])(p|P)\.\s?(?=((?:{CAPITAL}{LOW}+\s?|{CAPITAL}\.\s?)+))(?!p\.)", self._mister
        yield r"(?<![\w.])([Ee])l\.\s?(?=([^\W\d_]{3,}))", self._electronic
        yield (
            r"(?<!\w)(valg|arb)\.\s?(?=(šaukšt\w*))",
            lambda m: {"valg": "valgom", "arb": "arbatin"}[m[1]] + self._spoon(m[1], m[2]) + " ",
        )
        yield (
            (
                rf"(?<![\w.@/&'’-])(?:{longest_first([*WORDS, *(word.capitalize() for word in WORDS)])})"
                r"(?![\w@&'’]|[-.]\w|\.\.)"
            ),
            self._word,
        )

    # ---- dates and times ----

    @staticmethod
    def _late(first: str, last: str) -> int:
        """The second year of a range, "2013–14" too."""
        return int(first[:2] + last if len(last) == 2 else last)

    @staticmethod
    def _month(month: int, case: str) -> str:
        return decline(MONTHS[month - 1])[f"s{case}"]

    @staticmethod
    def _written(name: str) -> str:
        """The month as it was written, with its marks if they were left out."""
        said = decline(MONTHS[MONTHS_OF[name.lower()] - 1])["sg"]
        return said.capitalize() if name[0].isupper() else said

    def _named_month(self, m: re.Match[str]) -> str:
        """The reading of "kovo mėn.", past a year before it."""
        case = governed(re.sub(rf"{YEAR} ?m?[.]? $", "", before(m)), "year") or "a"
        return f"{self._written(m[1])} {decline('mėnuo')[f's{case}']}{self._stop(m)}"

    @staticmethod
    def _day_case(m: re.Match[str]) -> str:
        """A date says when something is, in the accusative, or goes with a word that wants the genitive."""
        if re.search(r"(?i)(?<!\w)(?:šiandien|rytoj|vakar)(?: yra| bus| buvo| [-–])? $", before(m)):
            return "n"
        return "g" if governed(before(m), "year", verbs=False) == "g" or OF_DAY.match(after(m)) else "a"

    def _date(self, m: re.Match[str], day: str, month: int, year: str | None) -> str | None:
        if not is_date(day, month):
            return None
        case = self._day_case(m)
        start = f"{nth(int(year), 'm', 'pg')} metų " if year else ""
        touching = " " if re.match(r"\d", after(m)) else "." if m[0][-1] == "." and self._stop(m) else ""
        said = f"{nth(int(day), 'f', f's{case}')} {decline('diena')[f's{case}']}"
        return f"{start}{self._month(month, 'g')} {said}{touching}"

    def _long_date(self, m: re.Match[str]) -> str | None:
        year, month, short, day, word = m.groups()
        if not is_date(day):
            return None
        case = {"dieną": "a", "diena": "n", "dienos": "g", "dienai": "d"}.get((word or "").lower())
        case = case or self._day_case(m)
        return (
            (f"{nth(int(year), 'm', 'pg')} metų " if year else "")
            + self._written(month)
            + (" mėnesio " if short else " ")
            + nth(int(day), "f", f"s{case}")
            + (f" {decline('diena')[f's{case}']}" if word else "")
            + self._stop(m, dated=True)
        )

    def _date_range(self, m: re.Match[str]) -> str | None:
        year, month, first, last = m.groups()
        if not is_date(first) or not is_date(last) or (int(first) >= int(last)):
            return None
        start = (f"{nth(int(year), 'm', 'pg')} metų " if year else "") + self._written(month)
        joint = re.search(r"\d\s?([,/]|ir|bei)\s?\d", m[0])
        if joint or governed(before(m), "time", verbs=False) == "g":
            case = self._day_case(m)
            link = f" {joint[1]} " if joint and joint[1] not in ",/" else ", "
            said = f"{start} {nth(int(first), 'f', f's{case}')}{link}{nth(int(last), 'f', f's{case}')}"
            return f"{said} {decline('diena')[f's{case}']}{self._stop(m, dated=True)}"
        start = f"{nth(int(year), 'm', 'pg')} metų nuo" if year else "nuo"
        return (
            f"{start} {self._written(month).lower()} {nth(int(first), 'f', 'sg')}"
            f" iki {nth(int(last), 'f', 'sg')} dienos"
            f"{self._stop(m, dated=True)}"
        )

    def _long_date_range(self, m: re.Match[str]) -> str | None:
        if not is_date(m[3]) or not is_date(m[6]):
            return None
        said = [
            (f"{nth(int(year), 'm', 'pg')} metų " if year else "")
            + f"{self._written(month).lower()} {nth(int(day), 'f', 'sg')} dienos"
            for year, month, day in (m.groups()[:3], m.groups()[3:])
        ]
        start = "" if re.search(r"(?i)(?<!\w)nuo $", before(m)) else "nuo "
        return f"{start}{said[0]} iki {said[1]}{self._stop(m, dated=True)}"

    def _days(self, m: re.Match[str]) -> str | None:
        """The reading: "(13 d.)" is a date, "per 5 d." and "3 d. kelionė" take days."""
        numbers = [m[1], *([m[2]] if m[2] else [])]
        if re.search(
            (
                r"(?i)(?<!\w)(?:bat|ked|kein|keln|džins|striuk|sukn|šlepet|avalyn|sandal|basut|pačiūž"
                r"|kaljoš)\w*[ :,]{1,3}$"
            ),
            before(m),
        ):
            return f"{nth(int(numbers[-1]), 'm', 'sg')} dydžio"
        case = governed(before(m), "time")
        if re.search(r"(?i)(?<!\w)(?:iki|nuo|po) \w+o mėn(?:\.|esio) $", before(m)):
            # "Iki kiekvieno mėn. 10 d.".
            case = "g"
        lasts = (
            LASTS.search(before(m))
            or MEASURED.match(after(m))
            or not is_date(numbers[-1])
            or re.search(
                r"(?i)(?<!\w)(?:prieš|už|po|kas|pristatym\w+|vartoti|termin\w+|\w+ti)(?: \w+)?[ :]*$", before(m)
            )
        )
        if lasts or (
            case != "g"
            and not re.search(r"(?i)(?:\(|šiandien |rytoj |vakar |mėnesio |mėn\. |dien(?:į|io|is),? )$", before(m))
        ):
            return self._measured(m, numbers, "diena") + self._stop(m)
        case = "g" if case == "g" else "a"
        if m[2]:
            return f"nuo {nth(int(m[1]), 'f', 'sg')} iki {nth(int(m[2]), 'f', 'sg')} dienos{self._stop(m)}"
        return f"{nth(int(m[1]), 'f', f's{case}')} {decline('diena')[f's{case}']}{self._stop(m, dated=True)}"

    def _year_case(self, m: re.Match[str]) -> str:
        if OF_YEAR.match(after(m)) or re.match(rf"\s?{MONTH}", after(m)):
            return "g"
        case = governed(before(m), "year", verbs=False)
        return case if case in {"g", "a"} else "i"

    def _year_range(self, m: re.Match[str]) -> str | None:
        first, last = int(m[1]), self._late(m[1], m[2])
        word, short = m[3], m[4]
        spelled = word or short or len(m[2]) == 4 or (re.search(r"\d–\d", m[0]) and last - first > 1)
        if first >= last or not spelled or CODE.search(before(m)):
            return None
        if not word and not short and re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)):
            return None
        stop = self._stop(m, dated=True) if short else ""
        ruled = governed(before(m), "time", verbs=False)
        if ruled or last - first == 1 or OF_YEAR.match(after(m)) or YEARS.get((word or "").lower()) == "d":
            case = YEARS.get(word.lower()) if word else self._year_case(m) if short else ruled or "g"
            case = case or "g"
            return f"{nth(first, 'm', f'p{case}')}, {nth(last, 'm', f'p{case}')} {YEAR_FORMS[case]}{stop}"
        return f"nuo {nth(first, 'm', 'pg')} iki {nth(last, 'm', 'pg')} metų{stop}"

    def _year(self, m: re.Match[str]) -> str | None:
        year, word = int(m[1]), m[2]
        case = YEARS.get(word.lower(), "g")
        if len(m[1]) == 3 and case != "i":
            return None
        if not re.fullmatch(YEAR, m[1]) and len(m[1]) == 4:
            return None
        # "Prieš 2000 metų" counts, "nuo 2000 metų" does not.
        if (
            year % 100 == 0
            and case == "g"
            and (
                year == 1000
                or re.search(r"(?i)(?<!\w)(?:prieš|per|beveik|apie|daugiau \w+|senesn\w+|virš|net|po) $", before(m))
            )
        ):
            return None
        return f"{nth(year, 'm', f'p{case}', definite=case == 'n')} {YEAR_FORMS[case]}"

    def _short_year(self, m: re.Match[str]) -> str | None:
        year = int(m[1])
        # "1500 m" is a way.
        way = year < 1900 or year % 100 == 0 or METRES.search(before(m)) or METRES_AFTER.match(after(m))
        if way and m[0][-1] != "." and not re.match(rf"\s?{MONTH}", after(m)):
            return None
        case = self._year_case(m)
        return f"{nth(year, 'm', f'p{case}')} {YEAR_FORMS[case]}{self._stop(m, dated=True)}"

    @staticmethod
    def _bare_year(m: re.Match[str]) -> str | None:
        year = int(m[1])
        if not 1000 < year < 2100 or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)):
            return None
        if re.search(rf"(?i)(?:{MONTH}|pavasarį|vasarą|rudenį|žiemą|metų) $", before(m)):
            return f"{nth(year, 'm', 'pi')} metais"
        if re.match(rf"\s{MONTH}", after(m)):
            # "2013 lapkričio mėn.".
            return f"{nth(year, 'm', 'pg')} metų"
        if re.match(rf"\s(?:ir|bei|o)\s{LOW}+\s{YEAR}\s?(?:metais|m\.)", after(m)):
            # "Prasidėjo 1914 ir baigėsi 1918 metais".
            return nth(year, "m", "pi")
        if re.match(r"\s(?:vidur|pradži|pabaig)", after(m)):
            return nth(year, "m", "pg", definite=True)
        ruled = re.search(r"(?i)(?<!\w)(iki|nuo|po|prieš|apie) $", before(m))
        if ruled and year > 1700 and not things(2, after(m)):
            return nth(year, "m", "pa" if ruled[1].lower() in {"prieš", "apie"} else "pg", definite=True)
        return None

    @staticmethod
    def _clock(hour: str, minutes: str | None, case: str) -> str:
        """The reading: "Devintą valandą trisdešimt minučių"."""
        number_of, rest = int(hour), int(minutes or 0)
        said = f"{nth(number_of, 'f', f's{case}')} {decline('valanda')[f's{case}']}" if number_of else "nulis valandų"
        return f"{said} {measure(str(rest), 'minutė', case)}" if rest else said

    def _when(self, m: re.Match[str]) -> str:
        case = governed(before(m), "time", verbs=False)
        if case in {"g", "a"}:
            return case
        return "n" if re.search(r"(?i)(?<!\w)(?:dabar|jau|rodo) $", before(m)) else "a"

    def _clock_of(self, m: re.Match[str]) -> str:
        return self._clock(m[1], m[2], self._when(m)) + self._stop(m, dated=True)

    @staticmethod
    def _is_result(m: re.Match[str]) -> bool:
        ahead = before(m)
        return bool(
            re.search(
                (
                    r"(?i)(?<!\w)(?:rezultat\w+|laimėj\w+|pralaimėj\w+|nugalėj\w+|įveik\w+|nusileid\w+"
                    r"|pergal\w+)(?!\w)[^.!?\n]{0,30}$"
                ),
                ahead,
            )
            or (re.search(r"\d:\d+(?: \(|, )$", ahead) and not TRAVELS.search(ahead))
        )

    def _hour(self, m: re.Match[str]) -> str:
        """The reading: "Apie 19 val." is a time, "per 24 val." and "2 val. per dieną" last."""
        hour, ahead, follows = int(m[1]), before(m), after(m)
        case = governed(ahead, "time", verbs=False)
        lasts = LASTS.search(ahead) and not re.search(r"(?i)(?:dirba|dirbo) (?:nuo|iki) $", ahead)
        lasts = lasts or re.match(
            r"\s(?:per (?:par|dien|sav|mėn)|kambarių|vandens|darbo|miego|trukm|paros|kelion|trunk)", follows
        )
        lasts = lasts or (
            hour < 6
            and re.match(r"\s(?:paskait(?:a|os)|kursai|seminar|mokymai|žygis|pertrauka|ekskursija|masaž)", follows)
        )
        if hour < 6 or hour == 24:
            of_day = re.match(r"\s(?:nakt|ryt|dienos|popiet|po piet|vakar)", follows)
            timed = re.search(r"(?i)(?<!\w)(?:ryt|nakt|vakar|popiet)\w*[^.!?\n]{0,8}\s?apie $", ahead) or re.search(
                r"(?i)(?:\bd\.,?|dien\w+,?|rytoj|šiandien|nuo|iki|\d{4}) $", ahead
            )
            lasts = lasts or not (of_day or timed or COMING.search(ahead))
        if lasts:
            if not case and re.match(
                r"\s(?:kambarių|vandens|darbo|trukm|kelion|paskait|kurs|seminar|mokym|žyg|pertrauk|ekskursij"
                r"|skryd|procedūr"
                r"|masaž|treniruot|pratyb|egzamin|konsultacij)",
                follows,
            ):
                case = "g"
            verb = re.match(r"\s([^\W\d_]+)", follows)
            does = verb and ACTIVE.fullmatch(verb[1]) and verb[1] not in STILL and verb[1] not in STOP
            does = does and not re.search(r"(?i)trukm\w* $", ahead)
            alone = "a" if does or re.match(r"\sprieš(?!\w)", follows) else "n"
            return f"{measure(m[1], 'valanda', case or governed(ahead, 'time') or alone)}{self._stop(m)}"
        return self._clock(m[1], None, self._when(m)) + self._stop(m, dated=True)

    def _hours_and_minutes(self, m: re.Match[str]) -> str:
        if LASTS.search(before(m)) or (
            int(m[1]) < 6 and not re.search(r"(?i)(?:\bd\.,?|\d-\d\d,?|nuo|iki) $", before(m))
        ):
            case = governed(before(m), "time") or "n"
            return f"{measure(m[1], 'valanda', case)} {measure(m[2], 'minutė', case)}{self._stop(m)}"
        return self._clock_of(m)

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, minutes, word, sign, last, last_minutes, last_word = m.groups()
        week = re.search(
            rf"(?:(?<!\w){WEEKDAY}|(?i:dien(?:į|iais|io|ą|omis|imis))|\d\s?d\.):?,? (?i:nuo )?$", before(m)
        )
        marked = bool(week or word or last_word or re.search(r"val|vl\.", m[0]))
        both = bool(minutes and last_minutes)
        colon = ":" in m[0] and not self._is_result(m) and not RATIO.search(before(m))
        points = both and minutes[1] in "05" and last_minutes[1] in "05" and 6 <= int(first) <= int(last)
        weather = week and not word and not last_word and re.search(r"laipsn|°", m.string[m.end() : m.end() + 120])
        if weather or (not marked and not (both and (colon or points))):
            return None
        joint = sign.strip()
        if joint in {"ir", "arba"}:
            if not marked:
                return None
            case = self._when(m)
            head = self._clock(first, minutes, case)
            head = head if minutes else head.rpartition(" ")[0]
            return f"{head} {joint} {self._clock(last, last_minutes, case)}{self._stop(m, dated=True)}"
        since = re.search(r"(?i)(?<!\w)(?:nuo|tarp) $", before(m))
        # A shop "dirba 9–20 val.", but nobody works so many hours.
        opened = int(last) > 12 and re.search(r"(?i)(?<!\w)dirb\w+ $", before(m))
        if (
            not both
            and not minutes
            and not since
            and not opened
            and (LASTS.search(before(m)) or int(last) < 5 or re.match(r"\s(?:miego|darbo|per )", after(m)))
        ):
            return self._measured(m, [first, last], "valanda") + self._stop(m)
        start = self._clock(first, minutes, "g")
        if not int(minutes or 0) and not int(last_minutes or 0):
            start = start.rpartition(" ")[0]
        return f"{'' if since else 'nuo '}{start} iki {self._clock(last, last_minutes, 'g')}{self._stop(m, dated=True)}"

    @staticmethod
    def _verses(chapter: str, verses: str) -> str:
        rows = [", ".join(count(int(verse)) for verse in re.findall(r"\d+", row)) for row in verses.split(",")]
        return f"{count(int(chapter))}, {' ir '.join(rows)}"

    # ---- numbers with a noun, a unit or an ending ----

    @staticmethod
    def _half(digits: int) -> str:
        """The first half of "keturiolikmetis", "dviaukštis"."""
        rest = digits % 100
        head = "" if digits < 100 else "šimt" if digits < 200 else count(digits - rest).replace(" ", "")
        if 10 < rest < 20:
            return head + TEENS[rest - 11]
        return head + TENS[rest // 10] + HALVES[rest % 10]

    @staticmethod
    def _ending(digits: int, written: str, follows: str) -> str | None:
        """The form of a number that ends as it is written: "5-oji", "2010-ųjų", "29-erių"."""
        if digits >= 10**6:
            return None
        noun = next(iter(words_after(follows)), "")
        if written in {"iai", "čiai"} and digits % 10 == 0 and digits < 100:
            return f"{TENS[digits // 10][:-1]}čiai"
        ending = MISSPELT.get(written, written)
        kinds = ["nth", "count"]
        if written == "ka":
            return count(digits)
        if re.fullmatch("[mr](?:as|a|ą|o|oji|asis)", written):
            ending = written[1:]
        plural = any(word.endswith("ų") for word in words_after(follows)[:2])
        if written == "jų" and plural and noun not in SETS_OF and digits in {2, 3}:
            return count(digits, "m", "g")
        if written in {"jų", "ų", "ejų"} and noun in SETS_OF and digits % 10 in {2, 3} and digits < 100:
            kinds, ending = ["sets"], "ų"
        elif written[0] == "e" or written == "ėji":
            kinds, ending = ["sets"], written.removeprefix("ėj") if written == "ėji" else written
        elif written[0] == "j":
            ending = {"ji": "oji", "jų": "ųjų", "ją": "ąją", "jį": "ąjį", "jo": "ojo"}.get(written) or {
                "jai": "ajai",
                "jam": "ajam",
                "jame": "ajame",
            }.get(written, ending)
        elif digits < 100 and (
            written in {"ių", "is", "ies", "ias", "iais", "iems", "ims", "imis", "ijų", "iom", "ioms", "iomis"}
            or (written == "os" and noun.endswith("ų"))
            or (written == "ios" and digits % 10 > 3)
        ):
            kinds = ["count", "nth"]
        if ending == "iem":
            ending = "iems"
        forms = endings(digits)
        for alike in (str, lambda text: text.translate(PLAIN)):
            for kind in kinds:
                fitting = [said for name, _, _, said in forms if name == kind and alike(said).endswith(alike(ending))]
                if fitting:
                    return fitting[0]
        return None

    @staticmethod
    def _years_of(digits: int, case: str) -> str:
        """Years that are counted: "penkeri metai", "dešimt metų"."""
        return f"{count(digits, 'm', case, sets=True)} {'metų' if agree(digits) == 'g' else YEAR_FORMS[case]}"

    def _span(self, m: re.Match[str], first: str, last: str, case: str, say: Say, one: Say) -> str:
        """Two numbers: "nuo dešimties iki dvidešimties eurų", after a preposition "per penkias dešimt dienų"."""
        ruled = governed(before(m), "time", verbs=False)
        low, high = parse(first)[0], parse(last)[0]
        if (
            ruled not in {"", "d"}
            or (high - low == 1 and high < 11)
            or (MEASURED.match(after(m)) and not m[0][-1].isdigit())
        ):
            return f"{one(first, case)} {say(last, case)}"
        if low >= high and parse(first) >= parse(last):
            return f"{one(first, case)}, {say(last, case)}"
        return f"nuo {one(first, 'g')} iki {say(last, 'g')}"

    def _case_of(self, m: re.Match[str], sort: str = "") -> str:
        """The case of a measure: by the noun it describes, then by the words before it."""
        follows, ruled = after(m), governed(before(m), sort)
        if years := re.search(r"\d\s?(?:met(ams|ų|us|ais)) ir $", before(m)):
            return {"ams": "d", "ų": "g", "us": "a", "ais": "i"}[years[1]]
        if sort == "time" and re.search(r"(?i)(?<!\w)(?:min\.?|bent|\w{4,}tis(?: \w+)?) $", before(m)):
            # "Min 3 mėn.", "valytis 3 min.".
            return "a"
        share = re.search(r"(?:%|proc\.?)$", m[0])
        if share and re.match(r"\s(?:su|pa|iš|at)?(?:maž|didė|aug|brang|pig|trumpė|ilgė|lėtė)\w+", follows):
            return ruled if ruled == "g" else "i"
        if share and re.search(r"(?i)(?<!\w)(?:pasikeit|pakit)\w+ $", before(m)):
            return "i"
        # "Sudaro 20 % kainos", but "20 % kainos nuolaida".
        if ruled == "a" and share and re.match(r"\s\w+(?:os|ės|o)(?!\w)(?!\s\w)", follows):
            return "a"
        if not ruled and re.match(
            rf"(?:\s{LOW}+)?\s(?:skir|auko|paauko|sumokė|atiduo|pirk|surink|sutaupy)ti(?!\w)", follows
        ):
            return "a"
        if share and re.match(
            r"\s(?:poliam|elast|medviln|viln|poliest|viskoz|akril|šilk|spandeks|modal|lin)\w+", follows
        ):
            # "80 % poliamidas".
            return ruled or "n"
        if not ruled and sort in {"way", "time"} and re.match(MOVED, follows):
            # "100 m krūtine nuplaukė".
            return "a"
        if not ruled and sort == "way" and re.match(r"\snuo(?!\w)", follows) and not COUNTED.search(before(m)):
            # "Įsikūręs 5 km nuo jūros".
            return "a"
        if inner := re.match(rf"\s{LOW}+(?:ų|o|os|ės|ies|aus)(?=\s({LOW}+))", follows):
            # "120 ha varėniškių ūkis", "10 proc. importo muitą".
            part = share and inner[1].endswith(GENITIVE)
            if (MEASURED.match(follows[inner.end() :]) and not part) or (
                inner[1] not in STOP and WHOLE_AFTER.fullmatch(inner[1])
            ):
                return "g"
        word = re.match(r"\s([^\W\d_]+)", follows)
        plain = word and word[1].islower() and word[1] not in STOP
        if (MEASURED.match(follows) and not CONTENTS.match(follows)) or (plain and WHOLE_AFTER.fullmatch(word[1])):
            return "g"
        if re.match(
            r"\s(?:daugiau|mažiau|didesn|mažesn|brangiau|brangesn|pigiau|pigesn|greičiau|aukštesn|žemesn)", after(m)
        ):
            return ruled if ruled == "g" else "i"
        return ruled or ("a" if re.match(r"\s(?:prieš|po to)(?!\w)", follows) and sort == "time" else "n")

    def _measured(self, m: re.Match[str], numbers: list[str | None], noun: str, big: str | None = None) -> str:
        sort = {"metras": "way", "kilometras": "way"}.get(noun, "")
        if noun in {"minutė", "valanda", "diena", "savaitė", "mėnuo", "sekundė", "~darbo diena"}:
            sort = "each" if EACH.match(after(m)) else "time"
        case = self._case_of(m, sort)
        if noun == "kartas" and case == "n":
            case = "a"
        first, last = numbers[0], numbers[1] if len(numbers) > 1 else None
        if not last:
            return measure(first or "", noun, case, big)
        return self._span(
            m, first or "", last, case,
            lambda written, form: measure(written, noun, form, big),
            lambda written, form: number(written, "m" if big else gender_of(noun), form),
        )  # fmt: skip

    def _size(self, m: re.Match[str]) -> str | None:
        """The reading: "3x4 cm", "7,9 cm x 5,2 cm": every side in the case of the whole."""
        if m[3] == "k.":
            # "400 mg x 3 k. per dieną".
            return None
        case = self._case_of(m)
        sides = [m[1], *re.findall(N, m[2])]
        written = m[3] or next(iter(re.findall(r"mm|cm|m", m[2])), None)
        *first, last = sides
        end = measure(last, UNITS[written], case) if written else number(last, "m", case)
        return " kart ".join([*(number(side, "m", case) for side in first), end])

    @staticmethod
    def _per(name: str | None, link: str = "už") -> str:
        if not name:
            return ""
        noun = PER[name]
        time = noun in {
            "mėnesį",
            "savaitę",
            "dieną",
            "parą",
            "naktį",
            "valandą",
            "minutę",
            "sekundę",
            "metus",
            "dvi savaites",
        }
        return f" {'per' if time else link} {noun}"

    def _amount(
        self, m: re.Match[str], numbers: list[str | None], big: str | None, name: list[str], per: str | None
    ) -> str:
        case = self._case_of(m, "money")
        first, last = numbers[0] or "", numbers[1]
        word = re.search(r"(eurai|eurus|eurais|litai|litus|centai|centus)(?=\W*$)", m[0])
        if word:
            case = many_of(word[1])[1]
        elif m[0].endswith("euru"):
            case = "i" if agree(parse(first)[0]) == "s" else case
        elif re.search(r"(?:eurų|litų|centų)$", m[0]) and not last and agree(parse(first)[0]) == "p":
            case = case if parse(first)[1] or big else "g"
        said = (
            self._span(m, first, last, case,
                       lambda written, form: money(written, name, form, big),
                       lambda written, form: number(written, gender_of(name[0]), form))
            if last else money(first, name, case, big)
        )  # fmt: skip
        # The dash of "nuoma 1 d.-10 €" is no minus.
        dash = " – " if re.search(r"\d\s?[^\W\d]+\.$", before(m)) else "minus "
        minus = dash if m[0][0] in "-−" else ""
        return f"{minus}{said}{self._per(per)}" + (self._stop(m) if m[0][-1] == "." else "")

    def _unit(self, m: re.Match[str]) -> str:
        first, last, big, unit, per = m.groups()
        said = self._measured(m, [first, last], UNITS[unit], big)
        return said + self._per(per, "per") + self._stop(m)

    def _big(self, m: re.Match[str]) -> str:
        first, last, big = m.groups()
        case = governed(before(m)) or "n"
        if (paid := re.match(rf"(?: JAV)?\s{LOW}+ų(?=\s)", after(m))) and MEASURED.match(after(m)[paid.end() :]):
            # "200 mlrd. JAV dolerių vertės".
            case = "g"
        if big.endswith(("ai", "us", "ais")):
            case = "n" if big.endswith("ai") else "a" if big.endswith("us") else "i"
        elif big.endswith("čių") and agree(parse(first)[0]) == "p":
            case = "g"
        if last:
            said = self._span(
                m, first, last, case,
                lambda written, form: scaled(written, big, form),
                lambda written, form: number(written, "m", form),
            )  # fmt: skip
        else:
            said = scaled(first, big, case)
        return said + self._stop(m, dated=True)

    def _ages(self, m: re.Match[str]) -> str:
        """The reading: "25 m." are years, unless a way or a height is near."""
        first, last = m[1], m[2]
        ruled = governed(before(m), "time")
        # "476 m. žlugo Romos imperija", but "liko 200 m.".
        year = int(first) > 120 and not last
        starts = not re.search(r"\w[^.!?\n]*$", before(m)) and re.match(rf"\s{LOW}", after(m))
        if METRES.search(before(m)) or METRES_AFTER.match(after(m)) or (year and not starts):
            return self._measured(m, [first, last], "metras") + self._stop(m)
        if year:
            case = self._year_case(m)
            return f"{nth(int(first), 'm', f'p{case}')} {YEAR_FORMS[case]}{self._stop(m, dated=True)}"
        case = ruled or "n"
        # "Per 5 m. laikotarpį", but "per 5 m. kainos kilo".
        described = MEASURED.match(after(m)) and not (ruled == "a" and re.match(r"\s\w+(?:os|ai|ės)(?!\w)", after(m)))
        if described or re.search(r"\($", before(m)):
            case = "g"
        if last:
            said = self._span(
                m, first, last, case,
                lambda written, form: self._years_of(int(written), form),
                lambda written, form: count(int(written), "m", form, sets=True),
            )  # fmt: skip
        else:
            said = self._years_of(int(first), case)
        return said + self._stop(m)

    def _counted(self, written: str, follows: str, case: str, ahead: str = "") -> str:
        """A number by what comes after it: "dvi dienas", "penkta klasė", "dveji metai"."""
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return groups(written)
        # "Galioja 3 (tris) mėnesius".
        follows = re.sub(r"^\s?\([^\W\d_]+(?: [^\W\d_]+){0,3}\)(?=\s)", "", follows)
        if re.match(rf"\.{CAPITAL}", follows):
            # "2.Pagal šviesos efektus" begins the next thing of a list.
            return number(written)
        if re.match(rf"\s{CAPITAL}{{4,}}\s{CAPITAL}{{4,}}", follows):
            follows = follows.lower()
        whole, decimals = parse(written)
        cents = re.search(r"[.,](\d\d)$", written)
        if cents and self._is_price(written, ahead, follows) and not re.match(rf"\s?(?:{LOW}+ų|proc)(?!\w)", follows):
            # "Kainuoja 2,99", "kasa rodo 14,30", "bandelė 0,45".
            if not whole and int(cents[1]):
                return measure(cents[1].lstrip("0"), "centas", case or "n")
            # "Iš viso 226,98 balo" has no price.
            sums = [whole, int(cents[1])] if int(cents[1]) else [whole]
            return " ".join(count(part, "m", case or "n") for part in sums)
        if decimals == "5" and re.match(r"\smetų(?!\w)", follows):
            return f"{count(whole, 'm', case or 'n', sets=True)} su puse" if whole > 1 else ["pusė", "pusantrų"][whole]
        aged = re.search(rf"(?<!\w){CAPITAL}{LOW}*[aeėosi] (?:buvo|yra|bus) $", ahead) and re.match(
            r"\smetų[,.;)]", follows
        )
        if (aged and not re.search(r"(?:[aiu]i|\bMano?) \w+ $", ahead)) or re.match(r"\sbalų (?:sistem|skal)", follows):
            # "Kai Tanaka buvo 116 metų", "10 balų sistemoje", but "Jonui buvo 20 metų".
            return count(whole, "m", "g", sets=bool(aged)) if not decimals else number(written, "m", "g")
        if (
            14 < whole < 22
            and re.match(r"\samžiaus(?!\w)", follows)
            and not re.search(r"(?:nuo|iki|sulauk\w+) $", ahead)
        ):
            return nth(whole, "m", "sg")
        if written == "1" and re.match(r"\s(?:savaitės|valandos|minutės|sekundės|nakties|paros)(?!\w)", follows):
            return "vienos"
        if (
            agree(whole) == "s"
            and re.match(r"\s(?:dienos|savaitės|valandos|minutės)(?!\w)", follows)
            and re.search(r"(?i)(?<!\w)(?:po|už|praėjus) $", ahead)
        ):
            # "Po 21 dienos" is no date.
            return count(whole, "f", "g")
        if (decimals and len(written) > 5 and re.match(r"\slyg", follows)) or (
            # A name: "„64 Suites Apart“".
            re.search(r"(?:^|[\s(])[„“\"]$", ahead) and re.match(r"\s[A-Z][a-z]+", follows)
        ):
            case = "n"
        if pregnant := re.match(r"\snėštumo (savait(?:ė|ę|ės|ėje|ei)|mėn(?:uo|esį|esio|esyje))(?!\w)", follows):
            _, _, form = NUMBERED[pregnant[1]][0]
            return nth(whole, "f" if pregnant[1][0] == "s" else "m", f"s{form}")
        found = things(whole, follows, case)
        part = re.match(r"\s(dal|punkt|pastraip)\w+", follows)
        if part and re.search(r"(?:straipsnio|str\.|punkto|dalies|įstatymo) $", ahead):
            # "87 straipsnio 2 dalis".
            single = [option for option in NUMBERED.get(part[0].strip(), ()) if option[1] == "s"]
            if single:
                return nth(whole, single[0][0], f"s{single[0][2]}")
        if not case and re.match(r"\skart(?:ų|us)(?!\w)", follows):
            case = "a"
        if decimals and re.match(r"\s\w+ (?:stipr|stor|ilgi|ploč|plot|aukšč|gyli|talp|dydž|skersm|ūgi)", follows):
            # "4,7 balo stiprumo".
            case = "g"
        if decimals:
            gender = "f" if re.match(r"\s\w+(?:os|ės)(?!\w)", follows) else "m"
            if gender == "f" or re.match(r"\s\w+(?:o|aus)(?!\w)", follows):
                # Only a measure "grows by": "auga 1,7 procento", but "šeimoje auga 1,7 vaiko".
                grows = case == "i" and re.search(r"(?i)(?<!\w)aug\w+ $", ahead)
                measured = re.match(r"\s(?:procent|punkt|kart|laipsn|eur|centimetr|metr|kilogram)", follows)
                return decimal(whole, decimals, "n" if grows and not measured else case or "n", gender)
            return number(written, gender, case or "n")
        if not found:
            return count(whole, "m", case or "n")
        # "Knygoje yra 341 puslapis", "liko 21 skyrius".
        counted = found.key == "sn" and re.search(r"(?i)(?<!\w)(?:yra|liko|buvo|bus|turi|sudaro|iš viso) $", ahead)
        if found.kind == "nth" and not counted:
            return nth(whole, found.gender, found.key)
        form = "n" if counted else found.key
        if form == "?":
            described = re.match(r"\s[^\W\d_]+(?= )", follows)
            if described and MEASURED.match(follows[described.end() :]):
                form = "g"
            else:
                form = "g" if found.kind == "sets" and agree(whole) != "g" else case or "n"
        return count(whole, found.gender, form, sets=found.kind == "sets")

    @staticmethod
    def _is_price(written: str, ahead: str, follows: str) -> bool:
        """After a word of prices, or in a list of them: "duona 1,80, bandelė 0,45"."""
        if PRICED.search(ahead) and not re.match(r"\s(?!už|ir|o|bet|su|per)\w", follows):
            return True
        ends = re.match(r"\s*(?:$|\n|[,;)](?!\d)|\.(?:\s|$)|(?:ir|o)\s)", follows)
        if not ends or "." in written or not re.search(rf"{LOW}{{3}} $", ahead):
            return False
        if follows[:1] == ")":
            # "Galatams 2,20".
            return False
        around = ahead + written + follows
        rows = re.findall(r"(?<![\d.,])\d{1,3},\d\d(?=\s*(?:$|\n|[,;)](?!\d)|(?:ir|o)\s))", around)
        return (len(rows) > 1 or (written[-1] in "09" and int(written[:-3]) < 40)) and not re.search(
            (
                r"(?i)[%°]|(?<!\w)(?:svor|ilg|plot|aukšt|vidurk|median|kurs|koef|rodikl|verčių|indeks|dydž|santyk"
                r"|balas|balų)"
            ),
            around,
        )

    @staticmethod
    def _sort(follows: str) -> str:
        if (time := re.match(r"\s(?:dien|minu|valand)\w+", follows)) and EACH.match(follows[time.end() :]):
            return "each"
        if re.match(r"\s(?:dien|met[ųua]|minu|valand|savai|mėnes|sekund|darbo dien|par[ųo])", follows):
            return "time"
        return "way" if re.match(r"\s(?:kilo)?metr", follows) else ""

    def _plain(self, m: re.Match[str]) -> str:
        return self._row(m, m[1])

    def _row(self, m: re.Match[str], written: str) -> str:
        """A number, alone or in a row: in "5, 6 ir 7 klasių", "3,4,5 ar 6 kartus" the noun belongs to all."""
        follows, ahead = after(m), before(m)
        # "Prieš balsavo 24, susilaikė 58".
        if re.search(r"(?i)(?:balsav|pritar)[^!?\n]{0,70}\sprieš $", ahead) and re.match(r"\s?[,.;]", follows):
            return number(written)
        voted = re.match(r"\s(?:buvo (?:prieš|už)|(?:ne)?balsavo|susilaikė|(?:ne)?pritarė|pasisakė)(?!\w)", follows)
        if voted and written.isdigit() and re.search(r"(?:,|\s(?:ir|o|bei|dar)) $", ahead):
            # "78 balsais už, 31 buvo prieš".
            return count(int(written))
        row = re.match(
            r"(?:(?:,|\s(?:ir|ar|arba|bei|iki)(?: net| dar)?)\s(\d{1,3})(?![\d.,]\d)){1,5}(?=\s[^\W\d_])", follows
        )
        ruled = governed(ahead, self._sort(follows))
        # "Iš 6, 2 balkonai" is no row.
        if row and row[0][0] == "," and written.isdigit() and int(re.search(r"\d+", row[0])[0]) <= int(written):
            row = None
        # "Būsiu apie 8".
        alone = written.isdigit() and re.match(r"\s?(?:[,.!?)]|$|\s(?:gerai|ok|ryt|vakar))", follows)
        if (
            alone
            and 0 < int(written) < 24
            and (int(written) > 5 or re.search(r"(?:nuo|iki|apie) $", ahead))
            and AWAITED.search(ahead)
        ):
            return nth(int(written), "f", f"s{'g' if ahead.lower().endswith(' po ') else ruled}")
        if row and "," not in written and "." not in written:
            follows = follows[row.end() :]
            if klass := re.match(r"\s(klasių|klasėms|klasėse|klasės)(?!\w)", follows):
                return nth(int(written), "f", f"p{many_of(klass[1])[1]}")
            if years := re.match(r"\smet(ų|us)(?!\w)", follows):
                case = "a" if years[1] == "us" else "g" if agree(int(row[1])) == "p" else "n"
                return count(int(written), "m", ruled or case, sets=True)
            if agree(int(row[1])) == "g" and re.match(r"\s\w+ų(?!\w)", follows):
                # "2 ar 100 metrų": the genitive is only of the last number.
                if re.match(r"\s\w+ laikotarp", follows):
                    return count(int(written), "m", "g")
                kart = re.match(r"\skart", follows)
                return count(int(written), "m", ruled or ("a" if kart else "n"))
        return self._counted(written, follows, ruled, ahead)

    def _range(self, m: re.Match[str]) -> str | tuple[str, int] | None:
        first, last = m[1], m[2]
        if first[0] == "0" and len(first) > 1 and first.isdigit():
            return None
        if re.fullmatch(r"0\d+", last):
            return f"{number(first)}, {groups(last)}"
        follows = after(m)
        if klass := re.match(r"\s(klasių|klasėms|klasėse|klasės|klasės?e)(?!\w)", follows):
            case = many_of(klass[1])[1]
            if int(last) - int(first) > 1:
                return f"nuo {nth(int(first), 'f', 'sg')} iki {nth(int(last), 'f', 'sg')} klasės", m.end() + klass.end()
            return f"{nth(int(first), 'f', f'p{case}')}, {nth(int(last), 'f', f'p{case}')}"
        whole = parse(last)[0]
        ruled = governed(before(m), self._sort(follows))
        found = things(whole, follows, ruled)
        sets = bool(found and found.kind == "sets")
        gender = found.gender if found else "m"
        case = ruled or "n"
        if found and found.key[-1] != "?":
            case = found.key[-1]
        elif sets and agree(whole) == "p":
            case = "g"
        described = re.match(r"\s[^\W\d_]+(?= )", follows)
        if described and MEASURED.match(follows[described.end() :]):
            case = "g"
        say = lambda written, form: (  # noqa: E731
            number(written, gender, form) if parse(written)[1] else count(parse(written)[0], gender, form, sets=sets)
        )
        if not found or case == "g" or agree(whole) == "g":
            return self._span(m, first, last, case, say, say)
        return f"{say(first, case)} {say(last, case)}"

    @staticmethod
    def _bare_unit(m: re.Match[str]) -> str:
        """The reading: "Keli km", "kaina už kg"."""
        name = re.sub(r"\s", " ", m[1])
        forms = decline(BIG.get(name) or UNITS.get(name) or UNITS[name.replace(" ", "")])
        word = re.search(r"([^\W\d_]+) $", before(m))[1].lower()
        key = "sa" if word in {"už", "per", "į"} else "pa" if word in {"kelis", "kelias"} else "pg"
        key = "pn" if word in {"keli", "kelios"} else key
        ends = m[0][-1] == "." and re.match(rf"\s*(?:$|\n|\s{CAPITAL})", after(m))
        return forms[key] + ("." if ends else "")

    # ---- fractions, scores, labels ----

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        follows = after(m)
        if "/" in m[0]:
            if (
                first >= last
                or re.search(r"(?i)(?:nr\.?|g\.|but\w*\.?|\d) ?$", before(m))
                or re.match(r"\s(?:dal|a\.)", follows)
            ):
                return None
            if RATED.search(before(m)) and last in {5, 10}:
                return None
            usual = first == 1 or (first, last) in {(2, 3), (3, 4)}
            if not usual and not unit and not re.match(rf"\s{LOW}{{3}}", follows):
                return None
        case = governed(before(m)) or "n"
        thing = f" {decline(UNITS[unit])['sg']}" if unit else ""
        feminine = gender_of(UNITS[unit]) == "f" if unit else re.match(r"\s\w+(?:os|ės)(?!\w)", follows)
        if last == 2:
            return decimal(int(whole or 0), "5", case, "f" if feminine else "m") + thing
        said = (
            f"{count(first, 'm', case)} {named(first, PARTS[str(last)], case)}"
            if first > 1
            else named(1, PARTS[str(last)], case)
        )
        return (f"{count(int(whole), 'm', case)} ir {said}" if whole else said) + thing

    @staticmethod
    def _score(m: re.Match[str]) -> str:
        parts = [int(part) for part in m.groups() if part]
        return (", " if max(parts) > 10 else " ").join(map(count, parts))

    @staticmethod
    def _long_phone(m: re.Match[str]) -> str | None:
        if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) or " " in m[0] or re.fullmatch(r"(?:\d\d0-?)+", m[0]):
            return None
        letters = re.match("[A-Z]*", m[0])[0]
        return f"{letters} {groups(m[0])}".strip()

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[:1].upper() + said[1:] if written[:1].isupper() else said

    @staticmethod
    def _stands(text: str, follows: str = "") -> bool:
        """Whether a sentence says that something is or happens at a place."""
        return bool(
            re.search(
                (
                    r"(?i)(?<!\w)(?:gyven|įsikūr|yra|rasi|vyk|dirb|lauk|kvieč|atidar|esan|buv|stov|renk"
                    r"|susitin)\w*[^.!?\n]{0,40}$"
                ),
                text,
            )
            or re.match(r"\s(?:vyk|yra|bus|dirb|įsikūr|lauk)", follows)
        )

    def _place(self, kind: str, text: str) -> str:
        """The reading: "Vilniaus g." after "nuo" is "gatvės", after "gyvena" "gatvėje"."""
        ruling = (
            longest_first(word.capitalize() for word in GOVERN) + "|(?:Gyven|Dirb|Įsikūr|Lauk|Kvieč|Ras|Susitin)\\w*"
        )
        ahead = re.sub(rf"(?:(?:(?!(?:{ruling}) ){CAPITAL}\S*|r\.) ){{1,4}}$", "", text)
        case = governed(ahead, "way", verbs=False)
        if not case:
            offered = re.search(r"(?i)(?<!\w)(?:parduod|nuomoj|išnuom)\w*[^!?\n]{0,60}$", ahead)
            case = "l" if (offered or self._stands(ahead)) and not re.search(r"(?i)adres\w+:? ?$", ahead) else "n"
        return decline(PLACES[f"{kind}."])[f"s{case}"]

    def _street(self, m: re.Match[str]) -> str | None:
        kind, _, house, letter, flat, flat_letter = m.groups()
        if kind == "pr" and re.match(r"\s?(?:Kr|m\.)", after(m)):
            return None
        if not house and not re.search(rf"(?<!\w){CAPITAL}\S* (?:{LOW}+ )?$", before(m)):
            return None
        said = self._place(kind, before(m))
        if not house:
            return said + (self._stop(m) or (" " if m[2] else ""))
        said += f" {count(int(house))}" + (f" {letter}" if letter else "")
        return said + (f", {count(int(flat))}" if flat else "") + (f" {flat_letter}" if flat_letter else "")

    @staticmethod
    def _class(m: re.Match[str], *, alone: bool) -> str:
        """The class of "4 c klasė", "1B klasės", and every one of "8a ir 8b klasių"."""
        _, number_of, case = ALWAYS.get(m[3].lower(), [("f", "s", "g")])[0]
        number_of = "s" if alone else number_of
        return f"{nth(int(m[1]), 'f', number_of + case)} {m[2]} "

    def _articles(self, m: re.Match[str]) -> str:
        """The reading: "Pagal 263, 269 str." is "du šimtai šešiasdešimt trečią, ... straipsnius"."""
        case = governed(before(m), verbs=False) or "n"
        row = re.sub(r"\d+", lambda part: nth(int(part[0]), "m", f"s{case}"), re.sub(r",(?=\d)", ", ", m[1]))
        return f"{row} {decline('straipsnis')[f'p{case}']}{self._stop(m)}"

    def _article(self, m: re.Match[str]) -> str:
        """The reading: "Pagal 25 str. 1 d." is "dvidešimt penkto straipsnio pirmą dalį"."""
        case = governed(before(m), verbs=False) or "n"
        parts = [
            (part, noun) for part, noun in zip(m.groups(), ("straipsnis", "dalis", "punktas"), strict=True) if part
        ]
        said = []
        for at, (part, noun) in enumerate(parts, 1):
            key = f"s{case if at == len(parts) else 'g'}"
            chapter, _, last = part.rpartition(".")
            start = f"{count(int(chapter))} taškas " if chapter else ""
            said.append(f"{start}{nth(int(last), gender_of(noun), key)} {decline(noun)[key]}")
        return " ".join(said) + self._stop(m)

    def _numbered(self, m: re.Match[str]) -> str | None:
        """A number and a short noun: "10 kl.", "3 a.", "2 k. butas", "125 p."."""
        first, last, kind = m.groups()
        follows, ahead = after(m), before(m)
        digits = int(last or first)
        home = re.match(r"\s(?:but|bt|nam|būst|pastat|mūr|blok|sodyb)", follows)
        if kind in {"k", "kamb"}:
            near_home = home or re.search(r"(?i)(?:but|nuom|nam)\w*\.? ?(?:\w+ )?$", ahead)
            if home or (kind == "k" and near_home):
                rooms = [count(int(part), "m", "g") for part in (first, last) if part]
                return " ".join([*rooms, named(digits, "kambarys", "g")])
            noun = "kambarys" if kind == "kamb" else "kartas"
            if kind == "k" and not re.match(r"\s(?:pigiau|brangiau|per|į|kas|daugiau|mažiau|didesn|mažesn)", follows):
                return None
            return measure(str(digits), noun, "a" if kind == "k" else governed(ahead) or "n") if not last else None
        if kind in {"but", "bt"} and home:
            return f"{count(digits, 'm', 'g')} {named(digits, 'butas', 'g')}"
        if kind in {"a", "aukšt"}:
            if re.match(r"\s(?:sal|kab|but\w*e|foj|kamb|hol)", follows) and not home:
                return f"{nth(digits, 'm', 'sg')} aukšto"
            if home:
                return f"{count(digits, 'm', 'g')} aukštų"
            if re.match(r"\s(?:sklyp|žem)", follows):
                return measure(first, "aras", "g")
            address = re.search(
                r"(?i)(?:g\. ?\d|gyven|nuom|but|bt\.|kab|įsikūr|name|aukšt|lift|\d\w?,)[^.!?\n]{0,25}$", ahead
            )
            if kind == "a" and not address:
                return None
        look = re.search(r"(?i)(?<!\w)(?:žr\.|žiūrėk\w*|skaityk\w*) $", ahead)
        if kind == "psl" and not look:
            return None
        if kind in {"kab", "aud"} and re.search(
            r"(?i)(?<!\w)į?(?:vyk|posėd|susirink|paskait|pamok|susitik|egzamin|vizit"
            r"|pri[iė]m|klausk|kreip|ateik|lauk)\w*[^!?\n]{0,70}$|val\.,? $",
            ahead,
        ):
            return f"{nth(digits, gender_of(BENT[f'{kind}.']), 'sl')} {decline(BENT[f'{kind}.'])['sl']}{self._stop(m)}"
        if (
            kind == "p"
            and not look
            and not re.search(r"(?i)(?:str\.|d\.|punkt|pagal|nutar|taisykl|įsakym|įstatym)[^.!?\n]{0,30}$", ahead)
        ):
            return self._measured(m, [first, last], "puslapis") + self._stop(m)
        noun = BENT[f"{kind}."]
        case = "a" if look else governed(ahead, "way", verbs=False)
        if not case and kind in {"kab", "aud", "a", "aukšt", "kl"} and self._stands(ahead, follows):
            case = "l"
        if kind == "kl" and re.match(rf"\s{LOW}", follows) and case != "l":
            case = "g"
        case = case or "n"
        gender = gender_of(noun)
        if last and int(last) - int(first) > 1 and kind == "kl":
            return f"nuo {nth(int(first), 'f', 'sg')} iki {nth(digits, 'f', 'sg')} klasės{self._stop(m)}"
        if last:
            return (
                f"{nth(int(first), gender, f'p{case}')}, {nth(digits, gender, f'p{case}')} {decline(noun)[f'p{case}']}"
            )
        return f"{nth(digits, gender, f's{case}')} {decline(noun)[f's{case}']}{self._stop(m)}"

    def _label(self, m: re.Match[str]) -> str:
        noun = BENT[m[1].lower()]
        case = governed(before(m), verbs=False)
        if noun == "numeris":
            case = "i" if case == "i" else "n"
        elif not case and noun in {"kabinetas", "auditorija"} and self._stands(before(m)):
            case = "l"
        return decline(noun)[f"s{case or 'n'}"]

    # ---- letters with numbers, Roman numerals ----

    @staticmethod
    def _points(version: str) -> str:
        return " taškas ".join(count(int(part)) for part in version.split("."))

    @staticmethod
    def _code(m: re.Match[str]) -> str | None:
        """Names with numbers: "A4", "RC-1000", "O-26", "TELE2"."""
        name, _hyphen, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        said = groups(digits) if len(digits) > 4 or digits[0] == "0" else count(int(digits))
        if second:
            said += f", {groups(second) if second[0] == '0' or len(second) > 4 else count(int(second))}"
        if decimals:
            said += f" taškas {number(decimals)}"
        return f"{name} {said}" + (f" {letter.strip('-')}" if letter else "")

    def _century(self, m: re.Match[str]) -> str | None:
        first, last, word = m.groups()
        if roman(from_roman(first)) != first or (last and roman(from_roman(last)) != last):
            return None
        forms = decline("amžius")
        if word:
            key = next((key for key, form in forms.items() if form == word), None)
            if not key:
                return None
        elif re.match(
            r"\s(?:pradž|pabaig|pab\.|pr\.|vidur|antr|pirm|rašyt|architekt"
            r"|bažnyč|dvar|pil[iį]|pastat|literat|istor|kultūr|men|paveiksl|knyg)",
            after(m),
        ):
            key = "sg"
        else:
            case = governed(before(m), "time", verbs=False)
            key = f"s{case or 'l'}"
        if last and key == "sl":
            start = f"nuo {nth(from_roman(first), 'm', 'sg')} iki {nth(from_roman(last), 'm', 'sg')}"
            return f"{start} amžiaus{self._stop(m, dated=True)}"
        end = f"{nth(from_roman(last or first), 'm', key)} {forms[key]}"
        return (f"{nth(from_roman(first), 'm', key)}, {end}" if last else end) + self._stop(m, dated=True)

    def _roman_label(self, m: re.Match[str]) -> str | None:
        """The reading: "I ketv. pelnas" is "pirmo ketvirčio", "2024 m. I ketv." "pirmą ketvirtį"."""
        if roman(from_roman(m[1])) != m[1]:
            return None
        noun = BENT[f"{m[2]}."]
        case = governed(before(m), verbs=False)
        if not case and OF_YEAR.match(after(m)):
            case = "g"
        elif not case:
            case = "a" if re.search(r"(?:m\.|metų) $", before(m)) else "n"
        return f"{nth(from_roman(m[1]), gender_of(noun), f's{case}')} {decline(noun)[f's{case}']}{self._stop(m)}"

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        first, last, word = m[1], m[2], m[3].lower()
        if roman(from_roman(first)) != first or (last and roman(from_roman(last)) != last):
            return None
        definite = word.startswith("pasaulin")
        if definite:
            adjective = decline("pasaulinis")
            key = next((key for key, form in adjective.items() if form == word), "")
            gender = "m"
        elif options := NUMBERED.get(word):
            wanted = "p" if last or re.match(r",|\s(?:ir|ar|arba|bei)\s[IVX]", after(m)) else "s"
            gender, number_of, case = next((option for option in options if option[1] == wanted), options[0])
            key = number_of + case
        elif len(first) > 1 and word.endswith("ų") and m[3].islower():
            gender, key, definite = "m", "pg", True
        elif (
            len(first) > 1
            and not last
            and m[3].islower()
            and word not in STOP
            and not re.search(rf"(?<!\w){CAPITAL}{LOW}+ $", before(m))
        ):
            # "III rūmuose", "XV simpoziumo".
            many = word.endswith(("ose", "ėse", "yse", "ams", "ims", "oms", "ėms", "ais", "omis", "ėmis", "ai"))
            found = many_of(word) if many else one_of(word)
            if not found or (
                not many and not re.search(r"(?:mas|as|is|ys|us|a|ė|o|io|os|ės|ies|ui|oje|ėje|e|ą|ę|į)$", word)
            ):
                return None
            gender, key, definite = found[0], ("p" if many else "s") + found[1], True
        else:
            return None
        if not key:
            return None
        said = nth(from_roman(first), gender, key, definite=definite)
        if last:
            said += f", {nth(from_roman(last), gender, key, definite=definite)}"
        return said.capitalize() if word.startswith("pasaulin") else said

    @staticmethod
    def _roman(m: re.Match[str]) -> str | None:
        digits = m[1]
        value = from_roman(digits)
        if roman(value) != digits:
            return None
        ahead = before(m)
        if king := re.search(rf"(?<![\w-])({CAPITAL}{LOW}{{2,}}) $", ahead):
            name = king[1].lower()
            found = one_of(name)
            if found and (QUEENS.fullmatch(king[1]) or (found[0] == "m" and found[1] != "l" and value < 24)):
                return nth(value, found[0], f"s{found[1]}", definite=True).capitalize()
        label = re.search(
            r"(?i)(?<!\w)(?:dalis|tomas|skyrius|grupė|lygis|kategorija|klasė|etapas|fazė|modulis|tipas) $", ahead
        )
        return count(value) if label or value not in {1, 5, 10} else None

    # ---- short forms ----

    @staticmethod
    def _adjective(stem: str, noun: str) -> str | None:
        """An adjective or a title in front of a name or a noun, in its gender and case."""
        plural = many_of(noun) if re.match("kalėd|velyk|miši|sekmin", noun) or noun[-1] == "ų" else None
        found = plural or one_of(noun)
        if not found:
            return None
        return stem + ORDINALS[found[0]][1 if plural else 0].split()[CASES.index(found[1])]

    @staticmethod
    def _spoon(kind: str, noun: str) -> str:
        """The ending of "valgomaisiais" or "arbatiniais" by the spoons after it."""
        small, noun = "šaukštel" in noun, noun.replace("šaukštel", "šaukšt")
        forms = decline("šaukštis" if small else "šaukštas")
        key = next((key for key, form in forms.items() if form in {noun, noun.replace("šaukšt", "šaukšč")}), "pg")
        if kind == "arb":
            return decline("arbatinis")[key].removeprefix("arbatin")
        return DEFINITE["m"]["sp".index(key[0])].split()[CASES.index(key[1])]

    def _saint(self, m: re.Match[str]) -> str:
        said = self._adjective("švent", m[2].lower()) or "šventas"
        return self._like(m[1], said) + " "

    def _titles(self, m: re.Match[str]) -> str | None:
        """The reading: "Prof. dr. Gudausku" is "profesoriumi daktaru", "doc. Rimaitės" "docentės"."""
        for name in filter(None, (m[3], re.sub(rf"{CAPITAL}\.\s?", "", m[2]))):
            found = one_of(name.lower())
            if name[-1] == "ę":
                found = ("f", "a")
            elif name[-1] == "e" and m[2][-1] == "e":
                found = ("f", "i")
            if found and found[1] != "l":
                if re.search(r"\.\s?\w+[^i]a$", m[2]) and re.search(r"[^.\s]\s$|[(\[„\"/–-]\s?$|^$", before(m)):
                    # "Prof. R. Lazutka".
                    found = ("m", "n")
                break
        else:
            return None
        gender, case = found
        said = [decline(TITLES[title.lower()][gender == "f"])[f"s{case}"] for title in re.findall(r"\w+", m[1])]
        return self._like(m[1], " ".join(said)) + " "

    def _dear(self, m: re.Match[str]) -> str:
        noun = m[2].lower()
        if noun == "kolegos" or re.search(r"(?:[^e]i)$", noun):
            said = "gerbiami"
        elif noun.endswith(("os", "ės")):
            said = "gerbiamos"
        else:
            said = "gerbiama" if noun.endswith(("a", "ė", "e")) and noun != "pone" else "gerbiamas"
            if noun.startswith("p") and re.match(r"\s?(?:p\.\s?)?[^\W\d_]+(?:ien|yt|ait|iūt|ut)[eė](?!\w)", after(m)):
                said = "gerbiama"
        return self._like(m[1], said) + " "

    def _mister(self, m: re.Match[str]) -> str | None:
        name = re.findall(rf"{CAPITAL}{LOW}+", m[2])
        if name and re.search(r"(?:ien|yt|ait|iūt)e$", name[-1]):
            return self._like(m[1], "ponia") + " "
        found = one_of(name[-1].lower()) if name else None
        if m[1] == "P" and re.search(r"[^\s.!?]\s*$", before(m)):
            # A first name: "pavaduotojo P. Baguškos".
            return None
        if not found or re.search(r"(?:str\.|d\.|\d|el\.|(?<!\w)[A-ZŠŽČ]\.) ?$", before(m)):
            return None
        return self._like(m[1], decline("ponia" if found[0] == "f" else "ponas")[f"s{found[1]}"]) + " "

    def _electronic(self, m: re.Match[str]) -> str | None:
        """The reading: "El. paštu" is "elektroniniu paštu", "el. parduotuvėms" "elektroninėms parduotuvėms"."""
        noun = m[2].lower()
        many = noun.endswith(
            ("ų", "ams", "ais", "oms", "ėms", "omis", "ėmis", "uose", "ose", "ėse", "iai", "ius", "es")
        )
        found = many_of(noun) if many else one_of(noun)
        if not found or noun in STOP:
            return None
        if noun.startswith("p.") or (found == ("m", "l") and not noun.endswith("e")):
            return None
        forms = decline("elektroninis" if found[0] == "m" else "elektroninė")
        return self._like(m[1], forms[("p" if many else "s") + found[1]]) + " "

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or WORDS.get(written[0].lower() + written[1:])
        if said is None:
            return None
        ends = written.lower() in ENDERS and re.match(rf"\s*(?:$|\n|[”“\")]*\s+[„“\"]?{CAPITAL})", after(m))
        ends = ends or (written[-1] == "." and re.match(r"\s*(?:$|\n)", after(m)))
        return self._like(written, said) + ("." if ends else "")
