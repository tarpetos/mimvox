"""Slovak: the noun after a number tells gender and case, or else the preposition; long numbers do not change."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER, DAYS = DATA["units"], DATA["money"], DATA["big"], DATA["per"], DATA["days"]
WORDS, ENDERS, ENGLISH, DECL = DATA["words"], set(DATA["enders"]), DATA["english"], DATA["decl"]
SINGLE, PREP, TITLES, AGREE = DATA["single"], DATA["prep"], DATA["titles"], DATA["agree"]
ATTRIBUTES = DATA["attributes"]
STOP, APPROX, BARE_ENGLISH = set(DATA["stop"]), set(DATA["approx"]), set(DATA["bare_english"])
MONTHS, SHORT_MONTHS = DATA["months"], DATA["short_months"]

SHORT_DAYS = {
    "po": ("pondelok", "pondelka"),
    "ut": ("utorok", "utorka"),
    "st": ("stredu", "stredy"),
    "št": ("štvrtok", "štvrtka"),
    "pi": ("piatok", "piatka"),
    "so": ("sobotu", "soboty"),
    "ne": ("nedeľu", "nedele"),
}

# No accents: many people type without them.
PLAIN = str.maketrans("áäčďéíĺľňóôŕšťúýž", "aacdeillnoorstuyz")


def fold(word: str) -> str:
    return word.lower().translate(PLAIN)


NOUNS = {fold(word): gender for gender, words in DATA["nouns"].items() for word in words}
ONE_NOUNS = {fold(word): kind for word, kind in SINGLE.items()}


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind])})(?!\w){rest}$")


# A number: "1 200 000", "1.200.000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[a-zľščťžýáíéúäôňď\d(,;:/)+–-]))?"
# "5 s kamarátmi" and "21 A" have no unit, "5s" and "230 V)" have.
UNIT = (
    rf"(?:(?:{longest_first(name for name in UNITS if name not in {'s', 'V', 'A', 'W', 'q'})})"
    rf"(?:(?<=[%°‰º²³.])|(?![\w²³]|-\w|\.(?![A-ZČĽŠŤŽ][a-zľščťžýáíéú])\w))"
    r"|(?:(?<=\d)|(?<=\d ))[sVAWq](?!\w|\s[^\W\d_]|[-.]\w)"
    r"|(?<=\d)[VAWq](?!\w|[-.]\w)|(?<=12 |24 |20 |30 |80 |00 )V(?!\w)|(?<=\d )W(?=\s[a-zľščťž]))"
)
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[€$£])(?=[A-ZČĽŠŤŽ](?:[a-zľščťžýáíéú]|\s))|(?!\w|-[^\W\d_]))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or name.isupper())})"
BIGS = rf"(?:{longest_first(name for name in BIG if len(name) > 1)}|(?<=\d)[kK])(?!\w)"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?!\w))?"
MONTH_STEMS = (
    "január|február|marec|marc|apríl|máj|jún|júl|august"
    "|september|septembr|október|októbr|november|novembr|december|decembr"
)
FOLDED_MONTHS = MONTH_STEMS.translate(PLAIN)
MONTH = rf"(?i:(?:{MONTH_STEMS}|{FOLDED_MONTHS})(?:a|u|i|om)?)(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
HOURS = r"(?:\s?(hodine|hodiny|hodinou|hodinu|hodín|hodin|hod|h)(?!\w)" + STOP_SIGN + ")"
DAY = rf"(?i:{longest_first(DAYS)})"
SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:je|na|č|číslo|m|mi|sms)\b[^\w\n]{0,3}){0,3}")
CALL = near("call", r" (?:na |číslo |č\. ?)?")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"\W{{0,3}}(?:{longest_first(DATA['screen'])})(?!\w)")
BIBLE = re.compile(rf"(?<!\w)(?:{longest_first(DATA['bible'])})\.? (?:[\d:,;\s–-]*[;,] ?)?$")
RATIO = re.compile(
    r"(?i)(?<!\w)(?:pomer\w*|mierk\w*|kurz\w*|šanc\w*|z?ried\w*|roztok\w*|z?mieša\w*)(?!\w)[^.!?\n]{0,20}$"
)
RACE = re.compile(r"(?i)(?<!\w)(?:čas\w*|minút\w*|rekord\w*|trať|dobehol|zabehol|zabehla)(?!\w)[^.!?\n]{0,30}$")
FILM = near("films", r"(?!.*\d\. ?\d).{0,70}")
GROWTH = re.compile(
    r"(?i)(?:vzr[áa]st|kles|st[úu]p|zv[ýy][šs]|zn[íi][žz]|zdra[žz]|zlacn|rozdiel|viac|menej|vyhra|prehra|star[šs]"
    r"|mlad[šs]|posun)"
    r"[^.!?\n]{0,40}$"
)
OPEN_DAY = re.compile(
    r"(?<![\w.])(?:(?:Po|Ut|St|Št|Pi|So|Ne|Pon|Uto|Str|Štv|Pia|Sob|Ned)[.:]?"
    r"|(?i:pondelok|utorok|streda|štvrtok|piatok|sobota|nedeľa|denne|otvorené|otv\.|hodiny|doba|víkend\w*):?"
    rf"|(?i:{longest_first(DAYS)})\.?\s?[-–—]\s?(?i:{longest_first(DAYS)})[.:]{{0,2}}) $"
)
FROM = re.compile(r"(?i)(?<!\w)(?:od|do|zo?|bez|okolo|podľa|počas|vedľa|u) $")
PAID = re.compile(
    r"(?i)(?:pla[tť]|uhra[dď]|po[sš]l|odovzd|term[ií]n|prihl[aá][sš]|najnesk|n[aá]jom|fakt[uú]r"
    r"|mesiac|dovolenk|po[zž]i[cč]|vr[aá]t|vybav|doru[cč]|\d\. ?(?:do|až))"
    r"[^!?\n]{0,50}$"
)
RATED = re.compile(r"(?i)(?<!\w)(?:hodnoteni\w+|hodnotím|skóre|recenzi\w+|známk\w+|dávam)(?!\w)[^.!?\n]{0,20}$")
ON_DAY = re.compile(
    r"(?i)(?<!\w)(?:od|do|dňa|dna|dátum\w*|dna|dňoch|dni|k|ku|pred|po|zo?|na|termín\w*|narodený|nar\.|konania"
    r"|(?:pondel|utor|štvrt|stvrt|piat)\w+|stred[aeyu]|sobot[aeyu]|nede[ľl][aeiu]"
    r"|už|bude|je|a|i|aj|až|dnes|zajtra|včera"
    r"|(?:písomk|skúšk|test|konzultáci|zápis|oslav|svadb|narodenin|krst|koncert|kontrol|výlet|prehliadk|odchod"
    r"|štart)\w*"
    r"(?: [\w.]+){0,2})[ :,(]*$"
)
LABEL = near("labels", r" ?")
# "4 noc" and "3 miesto" lack the full stop of an ordinal.
NTH_WORDS = {
    "noc",
    "deň",
    "týždeň",
    "mesiac",
    "rok",
    "ročník",
    "diel",
    "miesto",
    "kolo",
    "kapitola",
    "epizóda",
    "séria",
}
CAPITAL = "[A-ZÁÄČĎÉÍĽĹŇÓÔŔŠŤÚÝŽ]"
LOWER = "[a-záäčďéíľĺňóôŕšťúýž]"
QUEENS = "|".join(word[:-1] for word in DATA["queens"])

# What long numbers belong to, and where a day or a result stands: "št 17:00", "prehra (0-2)".
NUMBERED_LONG = re.compile(
    r"(?i)(?<!\w)(?:zmluv|faktúr|objednávk|kart|kreditk|poistk|zásielk|spis)\w*:? (?:(?:č\.?|čísl\w):? ?)?$"
)
LOCK = re.compile(r"(?i)(?<!\w)(?:pin|kód|heslo)(?: (?:od|na|do|k|ku|pre|zo?) \w+)?(?: je)?:? $")
OTHER_DAY = re.compile(r"(?i)(?<!\w)(?:pon?|uto?|st|str|štv?|pia?|sob?|ned?)(?:\.|:)?\s(?=\d)")
MATCH = re.compile(
    r"(?i)(?<!\w)(?:prehr|výhr(?!y)|vyhr|zápas|lig[aeuy]|futbal|hokej|gól|remíz|víťazstv|porazil|porážk|domác"
    r"|host(?:ia|í))"
)
# What goes or starts at a time: "vlak ide 6.42", "zajtra 9.30 zubár".
TIMED = re.compile(
    r"(?i)(?<!\w)(?:vlak\w*|autobus\w*|bus|spoj|lietadlo|od(?:chod|let|jazd)\w*|prí(?:chod|let)\w*|začiat\w+|začína\w*"
    r"|budíček|stretnutie|zraz|omša|sv\. omša|tréning|obed|večera|dnes|zajtra|ráno|večer|poobede|doobeda"
    r"|v čase|pondelok|utorok|stredu|streda|štvrtok|piatok|sobot[ua]|nedeľ[ua])"
    r"(?: (?:ide|je|až|už|asi|cca|o|a|potom|ráno|večer|bude|mám|príde|zubár|lekár)){0,3}:? $"
    r"|(?<!\w)(?:o|od) \d\d?[.:]\d\d[^.!?\n\d]{1,20}$"
)
DAY_AHEAD = r"(?i)(?:pondelok|utorok|stred[ua]|štvrtok|piatok|sobot[ua]|nedeľ[ua]|dnes|zajtra)[ :]*$"
# Who comes, waits or works does so at an hour: "príď do 6", "budem doma od 4".
COMES = re.compile(
    r"(?i)(?<!\w)(?:pr[íi](?:ď|d|du|dem|deš|dete|dite|ďte|de|sť)|do(?:jdem|jdi|jdeš|razím|razí|ma)|vr[áa]ti\w*"
    r"|budem|budeš|bude|budeme"
    r"|stretn\w+|čak\w+|robím|robíš|robí|pracuj\w+|otvoren[éýá]|zatvoren[éýá]|zavolaj\w*|volaj\w*|ozvi|ozvem"
    r"|od[íi]d\w+|odch[áa]dza\w*"
    r"|začína\w*|končí\w*|čas|voľn[oýé]|spím|spať|vstáva\w*|ordinuj\w+|dnes|zajtra|v práci|ráno|večer|smen[ua]"
    r"|služb[ua])"
    r"(?!\w)[^.!?\n\d]{0,20}(?<!\w)(od|do|po|okolo|pred)(?: asi| cca)? $"
)
OUTAGE = re.compile(
    r"(?i)(?<!\w)(?:odst[áa]v\w+|vod[auy]|elektrin\w+|pr[úu]d|plyn|otvor\w+|zatvor\w+|pracuj\w+|rob[íi]\w*"
    r"|budem\w*|doma|dnes|zajtra"
    r"|ordin\w+|tréning\w*|kurz|smen\w+|služb\w+|vypn\w+|nejde|r[áa]no|v práci|m[áa]m\w*|čas|voľn\w+|škôlk\w+"
    r"|škol\w+|výuk\w+|prestávk\w+"
    r"|pondelok|utorok|stredu|štvrtok|piatok|sobotu|nedeľu)(?!\w)"
)
PRICED = re.compile(
    r"(?i)(?<!\w)(?:za|stojí|stoji|stál[ao]?|stoja|cen[aeyu]|po|cena od|už od|spolu|dokopy|menu|obed\w*|dl[hž]\w+"
    r"|visíš|vstupn[ée]"
    r"|zapla\w+|platil\w*|poplat\w+|doplat\w+|poštovn[ée]|zľav\w+ na|teraz|len|iba|spolu to je)(?: ti| mi| ešte|"
    r" už| len| iba| asi){0,3}:? $"
)
MILLIONS = re.compile(r"\s?(?:tis|mil|mld|bil)")
AGED_ROW = re.compile(r"(?i)(?<!\w)(?:det[ií]|vek|rok|mesiac)\w*[^.!?\n]{0,15}$")
TEAMS = re.compile(rf"(?:^|[\n:,;(] ?){CAPITAL}[\w.]+(?: {CAPITAL}\w+)? ?[-–] ?{CAPITAL}[\w.]+(?: {CAPITAL}\w+)? $")

# Cases: nominative, genitive, dative, accusative, locative, instrumental.
CASES = "ngdali"
ONE = {
    "m": ("jeden", "jedného", "jednému", "jeden", "jednom", "jedným"),
    "p": ("jeden", "jedného", "jednému", "jedného", "jednom", "jedným"),
    "f": ("jedna", "jednej", "jednej", "jednu", "jednej", "jednou"),
    "n": ("jedno", "jedného", "jednému", "jedno", "jednom", "jedným"),
}
FEW = {
    2: ("dva", "dvoch", "dvom", "dva", "dvoch", "dvoma"),
    3: ("tri", "troch", "trom", "tri", "troch", "tromi"),
    4: ("štyri", "štyroch", "štyrom", "štyri", "štyroch", "štyrmi"),
}
MEN = {2: "dvaja", 3: "traja", 4: "štyria"}
DIGITS = ["nula", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť"]
# Stems of "piati", "piatich", "piaty".
STEMS = {
    5: "piat",
    6: "šiest",
    7: "siedm",
    8: "ôsm",
    9: "deviat",
    10: "desiat",
    **{n: f"{word}ást" for n, word in enumerate(("jeden", "dvan", "trin", "štrn", "pätn"), 11)},
    **{n: f"{word}ást" for n, word in enumerate(("šestn", "sedemn", "osemn", "devätn"), 16)},
    20: "dvadsiat",
    30: "tridsiat",
    40: "štyridsiat",
    50: "päťdesiat",
    60: "šesťdesiat",
    70: "sedemdesiat",
    80: "osemdesiat",
    90: "deväťdesiat",
}
FIRST = {0: "nult", 1: "prv", 2: "druh", 3: "tret", 4: "štvrt"}
GROUPS = {1: "jednotk", 2: "dvojk", 3: "trojk", 4: "štvork", 5: "pätk", 6: "šestk", 7: "sedmičk", 8: "osmičk"}
GROUPS[100] = "stovk"
HUNDREDTHS = ["", "st", "dvojst", "trojst", "štvorst", "päťst", "šesťst", "sedemst", "osemst", "deväťst"]
# The endings of an ordinal after a long vowel, elsewhere, and of "tretí": six cases for each gender and for many.
ORDINAL = {
    "short": {
        "m": "y eho emu y om ym",
        "f": "a ej ej u ej ou",
        "n": "e eho emu e om ym",
        "pl": "e ych ym e ych ymi",
    },
    "long": {
        "m": "ý ého ému ý om ým",
        "f": "á ej ej ú ej ou",
        "n": "é ého ému é om ým",
        "pl": "é ých ým é ých ými",
    },
    "third": {
        "m": "tretí tretieho tretiemu tretí treťom tretím",
        "f": "tretia tretej tretej tretiu tretej treťou",
        "n": "tretie tretieho tretiemu tretie treťom tretím",
        "pl": "tretie tretích tretím tretie tretích tretími",
    },
}
SIZES = [
    (10**12, ["bilión", "bilióna", "bilióny", "biliónov", "biliónom", "biliónoch", "biliónmi", "m"]),
    (10**9, ["miliarda", "miliardy", "miliardy", "miliárd", "miliardám", "miliardách", "miliardami", "f"]),
    (10**6, ["milión", "milióna", "milióny", "miliónov", "miliónom", "miliónoch", "miliónmi", "m"]),
]
SCALES = {"k": 10**3, "m": 10**6, "b": 10**9, "t": 10**12}
PARTS = {2: "polovic", 3: "tretin", 4: "štvrtin", 5: "pätin", 6: "šestin", 7: "sedmin", 8: "osmin", 10: "desatin"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
# Before these sounds "v", "s" and "z" are "vo", "so" and "zo".
SOFT_LEAD = {"v": "[vf]|štv", "s": "[szšž]", "z": "[szšž]"}
SUMS = (
    dict.fromkeys("-−–", "mínus")
    | dict.fromkeys("xX×*•", "krát")
    | dict.fromkeys("÷/:", "delené")
    | {"+": "plus", "=": "rovná sa", "≈": "približne", ">": "väčšie ako", "<": "menšie ako"}
    | {"≥": "väčšie alebo rovné", "≤": "menšie alebo rovné"}
)
SITES = r"sk|cz|com|net|org|info|eu|io|edu|gov|pdf|docx?|xlsx?|jpg|png|mp[34]|zip|html?|exe"
# What an ordinal or a count has after its hyphen: gender and case.
NTH_ENDINGS = {
    **dict.fromkeys(("ty", "tý", "vý", "vy", "hý", "hy", "my", "tí"), "m n"),
    **dict.fromkeys(("ta", "tá", "vá", "va", "há", "ha", "ma", "tia"), "f n"),
    **dict.fromkeys(("te", "té", "vé", "ve", "hé", "he", "me", "tie"), "n n"),
    **dict.fromkeys(("teho", "tého", "vého", "veho", "hého", "tieho", "meho"), "m g"),
    **dict.fromkeys(("temu", "tému", "vému", "hému", "tiemu"), "m d"),
    **dict.fromkeys(("tej", "vej", "hej", "mej"), "f g"),
    **dict.fromkeys(("tu", "tú", "vú", "hú", "tiu"), "f a"),
    **dict.fromkeys(("tou", "vou", "hou", "mou", "sou", "dmou"), "f i"),
    **dict.fromkeys(("tom", "vom", "hom", "mom"), "m l"),
    **dict.fromkeys(("tych", "tých", "vých", "ych"), "pl g"),
    **dict.fromkeys(("tym", "tým", "vým", "hým"), "m i"),
    **dict.fromkeys(("tymi", "tými"), "pl i"),
}
COUNT_ENDINGS = {
    **dict.fromkeys(("tich", "ich", "och", "mich", "roch", "voch"), "g"),
    **dict.fromkeys(("tim", "om", "mim"), "d"),
    **dict.fromkeys(("timi", "imi", "mimi", "oma", "omi"), "i"),
    **dict.fromkeys(("ti", "mi", "ja", "aja", "ia", "i"), "men"),
}
ARES = ["ár", "ára", "áre", "árov", "árom", "ároch", "ármi", "m"]
GROWN = {
    "hod": "hodinov",
    "min": "minútov",
    "dň": "dňov",
    "dňov": "dňov",
    "roč": "ročn",
    "mes": "mesačn",
    "týž": "týždňov",
    "týžd": "týždňov",
    "členn": "členn",
    "miest": "miestn",
}
GROWN_UNITS = {
    "W": "wattov",
    "kW": "kilowattov",
    "V": "voltov",
    "kg": "kilogramov",
    "g": "gramov",
    "l": "litrov",
    "ml": "mililitrov",
    "m": "metrov",
}
PACKED = [
    "žiarovka",
    "žiarovku",
    "žiarovky",
    "batéria",
    "batériu",
    "motor",
    "motorom",
    "adaptér",
    "nabíjačka",
    "nabíjačku",
    "panel",
    "vrece",
    "vrecia",
    "balenie",
    "balenia",
    "fľaša",
    "fľašu",
    "hrniec",
    "sud",
    "kanister",
    "akvárium",
    "bojler",
    "konvička",
    "reproduktor",
    "kábel",
    "rebrík",
]
FOOD = {
    "hl": "hladk",
    "hlad": "hladk",
    "pol": "polohrub",
    "polohr": "polohrub",
    "hr": "hrub",
    "van": "vanilkov",
    "prášk": "práškov",
    "kr": "kryštálov",
    "kryšt": "kryštálov",
    "čaj": "čajov",
    "polievk": "polievkov",
    "kysl": "kysl",
}
FOOD_ENDS = {
    "múka": "á",
    "múky": "ej",
    "múku": "ú",
    "múke": "ej",
    "múkou": "ou",
    "cukor": "ý",
    "cukru": "ého",
    "cukrom": "ým",
    "lyžica": "á",
    "lyžice": "ej",
    "lyžicu": "ú",
    "lyžíc": "ých",
    "lyžicou": "ou",
    "lyžici": "ej",
    "lyžička": "á",
    "lyžičky": "ej",
    "lyžičku": "ú",
    "lyžičiek": "ých",
    "lyžičkou": "ou",
    "lyžičke": "ej",
}
SHORT_AGREE = "|".join(re.escape(word[:-1]) for word in AGREE if word.endswith("."))
# The start of an adjective that grows together with the number.
COMPOUND = (
    "ročn|izbov|členn|násobn|percentn|miestn|dňov|hodinov|minútov|sekundov|kilometrov|metrov|centimetrov|milimetrov|litrov"
    "|poschodov|stupňov|kilogramov|kilov|gramov|týždňov|mesačn|valcov|stranov|stránkov|palcov|vrstvov|rozmern"
    "|tonov|eurov|korunov|stopov|bodov|kusov|miliónov|triedn|rocn|kolov|dverov|lôžkov|chodov"
)


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 70]


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,000)(?:\.\d+)?", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), "" if decimals == "00" else decimals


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
    around = f"{ahead} {follows}".lower()
    return not re.search("[áäčďéíľĺňóôŕšťúýž]", around) and (
        sum(word in BARE_ENGLISH for word in re.findall(r"[a-z']+", around)) > 1
    )


def governor(ahead: str) -> str:
    """The case that the words before a place ask for: a letter of CASES, "L" after "po", or nothing."""
    words = re.findall(r"\S+", ahead)[-6:]
    while words:
        word = words.pop().lower().lstrip('(„"[|')
        if (word in {"a", "až", "alebo", "či", "-", "–"}) and words and re.search(r"\d\W*$", words[-1]):
            kept = governor(" ".join(words[:-1]))
            return kept if word != "a" or words[:-1][-1:] == ["medzi"] else ""
        if word == "a" and len(words) > 1 and words[-1] in UNITS and words[-2][-1].isdigit():
            words = words[:-2]
            continue
        # "V so" is a day.
        if word == "so" and words[-1:] and words[-1].lower() in {"v", "vo", "na", "od", "do"}:
            return ""
        if word in APPROX or (len(word) > 4 and re.search(r"[ýyíi]ch$", word) and word.isalpha()):
            continue
        return PREP.get(word, "")
    return ""


def words_after(text: str) -> list[str]:
    plain = re.match(r"(?:\s?[^\W\d_]+(?:-[^\W\d_]+)*(?=[\s\W]|$)){1,4}", text)
    return re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", plain[0]) if plain else []


def one_gender(low: str) -> str:
    """The gender of many things by the ending of their name."""
    if low.endswith(("ovia", "telia", "ania", "isti", "nti", "tori", "ari", "eri", "aci", "ici", "vci", "nci")):
        return "p"
    if low.endswith(("a", "ie")):
        return "f" if low.endswith("ie") else "n"
    if low.endswith("i"):
        return "f"
    if low.endswith("e"):
        return (
            "m"
            if low.endswith(("tre", "oje", "aje", "eje", "uje", "ace", "are", "ere", "pne", "ykle", "erce", "orce"))
            else "f"
        )
    if low.endswith("ky"):
        return (
            "m"
            if low.endswith(("iky", "aky", "eky", "oky", "uky", "iadky", "edky", "iatky", "statky", "platky"))
            else "f"
        )
    if low.endswith(
        ("iny", "eny", "uny", "oty", "uty", "zony", "hy", "zby", "dby", "oby", "rmy", "amy")
    ) and not low.endswith(("chy", "ramy")):
        return "f"
    return "m"


def noun(text: str) -> tuple[str, str] | None:
    """Gender and case of the things after a number, past their adjectives: "n" for "roky", "g" for "rokov"."""
    case, last = "", None
    words = words_after(text)
    for n, word in enumerate(words):
        low, plain = word.lower(), fold(word)
        if low in STOP:
            break
        if (word.isupper() and len(word) > 1) or not re.search("[aeiouyáäéíóôúýŕĺr]", low):
            return None
        if plain in NOUNS:
            return NOUNS[plain], case or "n"
        if not case:
            if re.search(r"(?:[ýyí]|[^aeou]i)ch$", low) or re.search(r"[oa]ch$", low):
                case = "l"
            elif low.endswith(("mi", "ým")) and len(low) > 4 and not low.endswith(("zmi", "emi")):
                case = "i" if low.endswith("mi") else "d"
            elif (
                re.search(r"(?:[áa]m|[oi]m|ím)$", low)
                and (len(low) > 4 or low == "dňom")
                and low not in {"reklám", "programom", "problém"}
            ):
                case = "d"
        if re.search(r"(?:ých|ích|ých|ych|ími|ými|ymi|imi|ým|ím|é|cie|šie|ne|ke|ve)$", low) and n < 3:
            last = None if case else (one_gender(plain), "n")
            continue
        if case:
            return "m", case
        # "3 noví kolegovia".
        if low.endswith("í") and words[n + 1 : n + 2] and re.search(r"(?:[^aeou]i|ia)$", words[n + 1]):
            return "p", "n"
        if low[-1] in "uúoóô":
            return None
        if low.endswith("í") or not re.search(r"[aeiyáéíý]$", low):
            return "m", "g"
        return one_gender(plain), "n"
    return ("m", case) if case else last


# "Pilieri", "nástupišti", "vagóne": a masculine or a neuter, which take the same adjective here.
LOCATIVE = re.compile(
    r"(?:išti|isku|ieri|iéri|(?<!šk)(?<!tv)ári|oteli|aneli|odeli|uneli|áli|(?<!br)oji|(?<!ľ)aji|ente|(?<!vr)stve"
    r"|(?<!br)áne|(?<!vitr)íne|(?<!z)(?<!sez)(?<!kol)óne|zme)$"
)


def single(word: str, ahead: str) -> tuple[str, str] | None:
    """Gender and case of one thing, or "pl" for many, by the ending of its first word."""
    low, plain = word.lower(), fold(word)
    asked = governor(ahead)
    located = re.search(r"(?i)(?<!\w)(?:vo?|na|po|pri|o)(?:\s[^\W\d_]+)?\s*$", ahead) or asked in {"l", "L"}
    out = None
    if kind := SINGLE.get(low) or (low.isascii() and ONE_NOUNS.get(plain)):
        gender, case = kind.split()
        if case == "u":
            case = "d" if asked == "d" else "l" if located else "g"
        elif case == "n" and re.search(r"(?i)(?<!\w)(?:na|cez|pre|za)\s$", ahead):
            case = "a"
        out = ("pl" if gender == "p" else gender, case)
    elif (located and LOCATIVE.search(low)) or (low.endswith("u") and re.search(r"(?i)(?<!\w)vo? $", ahead)):
        out = "m", "l"
    elif low.endswith(("ého", "eho")):
        out = "m", "g"
    elif low.endswith(("ému", "emu")):
        out = "m", "d"
    elif low.endswith(("ov", "ých", "ích", "ych", "och", "ách")):
        out = "pl", "l" if located else "g"
    elif low.endswith(("ými", "ími", "ami", "kmi")):
        out = "pl", "i"
    elif low.endswith("ou"):
        out = "f", "i"
    elif low.endswith("om"):
        out = "m", "l" if located and re.search("[nksv]om$", low) and not low.endswith("íkom") else "i"
    elif low.endswith(("ím", "ým")):
        out = "m", "i"
    elif low.endswith("ej"):
        out = "f", "g"
    elif low.endswith("ú") or re.search("[crgfn]iu$", low):
        out = "f", "a"
    elif low.endswith("iu"):
        out = "n", "d"
    elif low.endswith("u"):
        out = ("m", "l" if located else "d" if asked == "d" else "g") if low.endswith("níku") else ("f", "a")
    elif low.endswith("á"):
        out = "f", "n"
    elif low.endswith("ia") and not re.search("(?:[crgfš]|[eoó]n|ín)ia$", low):
        out = "n", "g"
    elif low.endswith("a"):
        is_man = low.endswith("ista") and len(low) > 6
        out = (
            ("m", "n")
            if is_man
            else ("m", "g")
            if FROM.search(ahead) or low.endswith(("íka", "teľa", "ára", "tora", "čana"))
            else ("f", "n")
        )
    elif low.endswith(("iaci", "úci", "ací")):
        out = "m", "n"
    elif low.endswith("ií") or (low.endswith("í") and not low.endswith(("ší", "ží", "dí", "cí"))):
        out = "n", "l"
    elif low.endswith(("é", "o", "ie")):
        out = "n", "n"
    elif low.endswith(("e", "i")) or (low.endswith("y") and not re.search("[áéíóúý][^aeiouy]{1,2}y$", low)):
        out = "f", "g"
    else:
        out = ("f", "n") if re.search("(?:[oa]sť|(?<![ij])esť|[áe]ž)$", low) else ("m", "n")
    return out


def agreeing(stem: str, word: str, ahead: str = "") -> str:
    """An adjective of a short form in the case of the next word: "tzv. rezerva", "hl. mesta"."""
    gender, case = single("ambulancia" if word == "amb" else word, ahead) or ("m", "n")
    # "2 pokuty, el. spotrebiče": nothing asks for a genitive.
    if (gender, case) == ("f", "g") and word[-1] in "ey" and re.search(r"[,;:.(\d]\s*$", ahead):
        gender, case = "pl", "n"
    return rhythmic(stem, ORDINAL["long"][gender].split()[CASES.index(case)])


def rhythmic(stem: str, ending: str) -> str:
    """After a long syllable the ending is short: "maximálny", "štátna"."""
    is_long = re.search(r"(?:[áéíóúýŕĺô]|i[aeu])[^aeiouyáäéíóúýô]*$", stem)
    return stem + (ending.translate(str.maketrans("ýáéú", "yaeu")) if is_long else ending)


def attribute(kind: str) -> str:
    """The words of a list that take an adjective, as a pattern."""
    return rf"(?i:({longest_first(ATTRIBUTES[kind])}))(?!\w)"


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


# "13. a 17. výročiu", "od 1. do 5. mája", "17., 19. i 20.6.": all go with the last word.
ROW = (
    r"(?:\s?(?:,|-|–|a|i|aj|až|alebo|či|do|na|zo?|až do)\s?(?:do\s|na\s)?(?:\d{1,3}|[IVX]+)\."
    r"(?!\s?\d{1,2}\.)){0,5}"
)


def is_moved(m: re.Match[str]) -> bool:
    """Whether "from 13h to 14.30" is of the clock: "from 5.24 to 5.16" can be a price."""
    return bool(re.search(r"\d\s?[:h]", m[0])) or (min(int(m[2]), int(m[4])) > 6 and m[0][-1] in "05")


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._notes()
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._ordinals()
        yield from self._compounds()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    # ---- places ----

    def _notes(self) -> Iterable[Step]:
        """Signs and short forms of notes, tables and adverts that later steps would take for something else."""
        # "Ut a Št 15.00 - 18.00", "So+Ne zatvorené".
        yield (
            (
                rf"(?<![\w-]){DAY}(?:\.?(?:\s?[+,]\s?|\s(?:a|i|aj|alebo)\s){DAY})+(?![\w-])(?:\.(?=\s*[\da-z]))?"
                r"(?=:?(?:\s?\d|\s*$|\s?[,;)]|\s(?:zatv|otv|od|o|do|voľn|zavr)))"
            ),
            lambda m: re.sub(
                rf"({DAY})(?!\w)\.?(\s?\+\s?)?",
                lambda day: self._short_day(day[1], before(m)) + (" a " if day[2] else ""),
                m[0],
            ),
        )
        # A drill of the kind "SDS max".
        yield r"(?<=SDS[ -])(?i:max|plus)(?![\w.])", lambda m: m[0]
        yield (
            (
                r"(?<![\w.,/-])(?<!\d )(?!(?:\d{4}[ -])?(?:19|20)\d\d[ -](?:19|20)\d\d)"
                r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w/-]|[.,]\d)"
            ),
            lambda m: self._groups(m[0]),
        )
        yield (
            START + r"\d{6,}" + END,
            lambda m: (
                self._groups(m[0])
                if NUMBERED_LONG.search(before(m)) and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                else None
            ),
        )
        # "PIN od brány 4471".
        yield START + r"\d{4,8}(?! \d)" + END, lambda m: self._groups(m[0]) if LOCK.search(before(m)) else None
        # "2,2,6,6-tetrametyl".
        yield (
            START + rf"(\d\d?(?:,\d\d?){{2,}})-(?={LOWER}{{4}})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20. apríla".
        yield rf"(?m)^[-–—](?=\d\d?\.?\s?{MONTH})", lambda m: m[0]
        yield r"(?<!\w)[xX](?=\d{1,2} (?:ks|kus\w*)(?!\w))", lambda _: "krát "
        yield r"(?<!\w)(?<!\d )č(?=\s(?:mi\s)?je(?!\w))", lambda _: "číslo"
        yield (
            START + rf"({N})\sobyv\.",
            lambda m: f"{self._number(m[1])} obyvateľov" + ("." if re.match(rf"\s*$|\s+{CAPITAL}", after(m)) else ""),
        )
        yield (
            r"(?<=\()(\d\d?)\.(?=\s(miesto|cena|kolo|ročník|trieda|diel|časť)\))",
            lambda m: self._nth(m[1], *(single(m[2], before(m)) or ("m", "n"))),
        )
        # "Sezóna 2018/2019".
        yield (
            rf"(?<=[Ss]ez[óo]n[aeuy] )({YEAR})/({YEAR}|\d\d)" + END,
            lambda m: f"{self._say(m[1])} {self._say(m[2])}" if (int(m[1]) + 1) % 100 == int(m[2]) % 100 else None,
        )
        yield (
            rf"(?<![\w.-])(?<!\w [-–—−] )([Pp]o):?\s{HOUR}(?:[:.]{MINUTES}|\s?h)(?![\w%]|[.,:/-]\d|\s?[-–]\s?\d)",
            lambda m: (
                f"{self._like(m[1], 'pondelok')} {self._clock(m[2], m[3], '')}"
                if self._in_week(m) and not RATIO.search(before(m))
                else None
            ),
        )
        # "So" is also "with" and "po" is "after": "po 8:00 servis, št 17:00 rodičovské, so 10:00 trh".
        yield (
            (
                r"(?i)(?<![\w.-])(?<!\w[–—−])(?<!\w [-–—−] )(?:(ut|št|štv|pi|st)|po|so|ne)"
                r"(?=:?\s\d\d?(?:[:.]\d\d|\s?h|\s?[-–]\s?\d\d?(?:[:.]\d\d|\s?h))(?!\w))"
            ),
            lambda m: self._like(m[0], DAYS[m[0].lower()]) if m[1] or self._in_week(m) else None,
        )
        # "Presúvam z 13h na 14.30".
        yield (
            (
                rf"(?<!\w)([Zz]o?) {HOUR}(?:[.:]{MINUTES}|\s?h) na {HOUR}(?:[.:]{MINUTES}|\s?h)"
                rf"(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))"
            ),
            lambda m: (
                f"{m[1]} {self._clock(m[2], m[3], 'g')} na {self._clock(m[4], m[5], 'a')}" if is_moved(m) else None
            ),
        )
        # "Akcia do 31.12: mäso", "do 27.12, potom", "27.12 o 18h", "16.2. (v nedeľu)".
        yield (
            START + r"([12]?\d|3[01])\.(1[0-2])(?=(:)\s|,?\s*$|,\s|\s[a-zľščťžúô])",
            lambda m: (
                self._date(m[1], m[2])
                if re.match(r"\so \d\d?(?:[:.]\d\d|\s?h)", after(m))
                or (m[3] and not before(m).strip())
                or (
                    re.search(r"(?i)(?<!\w)(?:do|dňa) $", before(m))
                    and (m[3] or int(m[1]) > 24)
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                    and not noun(after(m))
                )
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\.\s?(\d\d?)\.(?=\s\((?:vo? )?(?:pondel|utor|stred|štvrt|piat|sobot|nedeľ))",
            lambda m: self._date(m[1], m[2], ahead=before(m)),
        )
        # Results: "prehra s Brightonom (0-2)", "Slovan - Trnava 0-2".
        yield (
            r"(?:(?<=\()|(?<=[^\W\d_] ))(\d\d?)[-–](\d\d?)(?=(\))|\s*$|\s*\n|[,;.!](?!\d))",
            lambda m: (
                self._score(re.match(r"(\d+).(\d+)", m[0]))
                if (
                    m[3]
                    and (m[1] == "0" or MATCH.search(before(m) + "|" + after(m)))
                    and not AGED_ROW.search(before(m))
                )
                or (not m[3] and TEAMS.search(before(m)))
                else None
            ),
        )
        # The number of a part: "podpis. 2.5 Digitálny podpis".
        yield (
            rf"(?<={LOWER}\. )(\d\.\d\d?)(?=\s{CAPITAL}{LOWER})(?!\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: self._points(m[1]),
        )

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|\[[^\]\s]{1,20} [^\]\n]{0,80}=[^\]\n]{0,80}\]|<3+(?!\d)|(?<=\w)=\"[^\"\n]{0,40}\""
            ),
            lambda m: m[0],
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "dvadsaťštyri sedem"
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )
        yield (
            rf"(?<![\w.,/-])(\d{{1,3}}(?:,\d{{3}})+)(?= (?:{longest_first(DATA['liked'])})(?!\w))",
            lambda m: english(int(m[1].replace(",", ""))),
        )
        # A numbered line: "2. Takmer žiadna údržba".
        yield (
            rf"(?m)^(\s*)(\d\d?)\.(?=\s?{CAPITAL}{LOWER}*(?!\w))(?![A-H](?!\w))(?!\s?(?i:{MONTH}))",
            lambda m: f"{m[1]}{self._say(m[2])}.",
        )

    def prepare(self, text: str) -> str:
        return re.sub(r"  +(a|and)  +", r" \1 ", super().prepare(text))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "č. 5" ends no sentence. Also "vo štvrtom" for "v 4."."""
        out: list[Found] = []
        for found in super().joined(text, places):
            place = found
            lead = re.search(r"(?<![^\s(„\"])([vszVSZ]) $", text[max(0, place.start - 3) : place.start])
            if (
                lead
                and (not out or out[-1].end <= place.start - 2)
                and re.match(SOFT_LEAD[lead[1].lower()], place.said)
            ):
                place = place._replace(start=place.start - 2, said=f"{lead[1]}o {place.said}")
            gap = text[out[-1].end : place.start] if out else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
            if not gap or short:
                said = re.sub("  +", " ", out[-1].said + gap + place.said)
                out[-1] = out[-1]._replace(end=place.end, said=said)
            elif (
                re.search(r"[^\W\d_][.,;:]$", text[max(0, place.start - 2) : place.start]) and place.said[:1].isalpha()
            ):
                out.append(place._replace(said=f" {place.said}"))
            else:
                out.append(place)
        return out

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "hviezdička", "#": "mriežka"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(42[01]|[1-9]\d{0,2})[ /-]*"
                r"((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)"
            ),
            lambda m: f"plus {self._spell(m[1])}, {self._groups(m[2])}",
        )
        yield (
            (
                r"(?<![\w.,/:-])\(?0\d{3}\)?[ /-]{0,3}(?:\d{3}[ -]?\d{3}|\d\d(?:[ -]\d\d){2})(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])\(?0\d{1,2}\)?[ /-]{1,3}\d{2,4}(?:[ -]?\d{2,4}){1,3}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])0(?:8\d\d|9\d\d) \d{2,3} \d{2,3}(?: \d\d)?(?!\w|[.,/-]\d)"
            ),
            lambda m: self._groups(m[0]) if len(re.sub(r"\D", "", m[0])) > 7 else None,
        )
        # An account, and the number of a person: "850101/1234".
        yield (
            r"(?<![\w.,/:-])((?:\d{2,6}-)?\d{6,10})/(\d{4})(?!\w|[.,/-]\d)",
            lambda m: f"{self._groups(m[1])}, lomené {self._groups(m[2])}",
        )
        yield r"(?<!\w)((?:SK|CZ)\d\d)((?: ?\d{4}){5})(?!\w)", self._account
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (
                    not re.search(rf"^{YEAR}$|/", m[0])
                    or re.search(r"(?i)(?<!\w)(?:pin|kód|kod|heslo|psč)\W{1,2}$", before(m))
                )
                else None
            ),
        )
        # Help lines, where somebody calls them.
        yield r"(?<!\w)(?:911|999)(?!\w|[.,]\d)", lambda m: self._spell(m[0]) if CALL.search(before(m)) else None
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        # The code of a post office: "811 01 Bratislava".
        yield (
            START + rf"(\d{{3}}) (\d\d)(?=\s{CAPITAL}{LOWER}+)",
            lambda m: f"{self._spell(m[1])}, {self._spell(m[2])}",
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w-])({DAY})\.?{DASH}({DAY})(?!\w)" + STOP_SIGN,
            lambda m: f"{DAYS[m[1].lower()]} až {DAYS[m[2].lower()]}",
        )
        yield (
            rf"(?<![\w/-])(?:{DAY})(?:/(?:{DAY}))+(?![\w/])",
            lambda m: ", ".join(DAYS[name.lower()] for name in m[0].split("/")),
        )
        yield (
            (
                r"(?i)(?<![\w.])(v|vo|od|do|cez) (?:(ut|st|št|pi|so)(?:\.(?=\s\d|\s*$|,))?(?![\w.]|-\w)|(po"
                r"|ne)(?=\s(?:o|od|\d+[.:]\d+|do \w\w|ráno|večer|poobede|doobeda)(?!\w)))"
            ),
            lambda m: f"{m[1]} {SHORT_DAYS[(m[2] or m[3]).lower()][m[1].lower() in {'od', 'do'}]}",
        )
        # "Pi 13. 6. koncert", "št 5.12.".
        yield (
            r"(?i)(?<![\w-])(ut|št|štv|pi|pia|so|sob|st|ne|ned|pon)\.?(?=\s\d\d?\.\s?\d\d?\.(?!\d))",
            lambda m: self._like(m[1], DAYS[m[1].lower()]),
        )
        yield (
            rf"(?<![\w-])({DAY})(?!\w)(?:(\.)|(?=:))?(?=:?\s?(?:\d\d?[:.]\d\d|\d\d?\s?(?:-|–)\s?\d|zatvoren))",
            lambda m: (
                DAYS[m[1].lower()]
                if m[1][0].isupper() and (m[2] or m[1] != "Po" or re.match(r":|\s?[\d:.]+\s?[-–]", after(m)))
                else None
            ),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START
            + rf"(\d\d?)\.\s?(\d\d?)\.?\s?({YEAR})?\.?({DASH}|\saž\s)(\d\d?)\.\s?(\d\d?)\.\s?({YEAR})?(?!\w|[.,:/-]\d)",
            self._date_range,
        )
        yield (
            START + rf"(\d\d?)\.({DASH}|\saž\s|\sa\s)(\d\d?)\.\s?(\d\d?)\.(?:\s?({YEAR}))?(?!\w|[.,:/-]\d)",
            lambda m: (
                f"{self._nth(m[1], 'm', 'g')}{' a ' if m[2].strip() == 'a' else ' až '}{said}"
                if is_date(m[1], "1") and (said := self._date(m[3], m[4], m[5]))
                else None
            ),
        )
        yield (
            (
                rf"(?<![\d/])(?<!\d[.,:-])(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|(?<=\.)\d\d(?!\s?(?:{UNIT}"
                rf"|{MONEYS}))|(?<=\d/)\d\d)"
                r"(?!\d|[.,:/-]\d)"
            ),
            lambda m: (
                None
                if len(m[4]) == 2 and (VERSION.search(before(m)) or m[2] != "." or before(m)[-4:].lower() == "ods.")
                else self._date(m[1], m[3], m[4], ahead=before(m))
            ),
        )
        yield (
            START + rf"(\d\d?)\.\s?([IVX]{{1,4}})\.\s?({YEAR})(?!\w)",
            lambda m: self._date(m[1], str(from_roman(m[2])), m[3]),
        )
        yield (
            START + r"(\d\d?)\.\s?(\d\d?)\.(?![^\W_]|[.,:/-]\d|\s?\d(?!\d?:\d\d))",
            lambda m: (
                self._date(m[1], m[2], ahead=before(m), stop="" if after(m).strip() or not before(m).strip() else ".")
                if ON_DAY.search(before(m))
                or not (before(m) + after(m)).strip()
                or re.match(r"\s\d\d?:\d\d|\s?\)|\s?[-–]\s|\s[a-zľščťž]|,", after(m))
                or (" " in m[0] and not after(m).strip() and before(m)[-2:-1].isalpha())
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\.\s?(?i:({longest_first(SHORT_MONTHS)}))(?!\w)\.?(?=\s?({YEAR})?)",
            lambda m: self._date(m[1], str(SHORT_MONTHS[m[2].lower()])),
        )
        # "(11. december - 18. január)".
        yield START + rf"(\d\d?)\.(?=\s({MONTH})\))", lambda m: self._nth(m[1], *self._month_case(m[2]))
        # "Feb. 2020", "od sept. 2023".
        yield (
            rf"(?<![\w.])(?<!\d )((?:v|vo|od|do|z|zo)\s)?(?i:({longest_first(SHORT_MONTHS)}))\.?\s(?={YEAR}(?!\w))",
            lambda m: self._short_month(m[1] or "", SHORT_MONTHS[m[2].lower()], m[2]) + " ",
        )
        # "25. dec. - 1. jan.".
        yield (
            rf"\s?[-–]\s?(?=\d\d?\.\s?(?:{MONTH}|(?i:{longest_first(SHORT_MONTHS)})\.))",
            lambda m: (
                " až "
                if re.search(rf"\d\.\s?(?:{MONTH}|(?i:{longest_first(SHORT_MONTHS)})\.)(?:\s{YEAR})?$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(0?[1-9]|1[0-2])/({YEAR})" + END,
            lambda m: (
                f"{MONTHS[int(m[1]) - 1]} {self._say(m[2])}"
                if m[1][0] == "0" and not re.search(r"(?i)(?:č\.|číslo|zákon\w*|vyhlášk\w*)[^a-z]*$", before(m))
                else None
            ),
        )
        # "5 mája": the full stop is missing.
        yield (
            START + rf"(\d\d?)(?=\s({MONTH}))",
            lambda m: self._nth(m[1], *self._month_case(m[2])) if is_date(m[1], "1") and m[2][-1] in "aAuU" else None,
        )
        # "marca 25, 2019" on a page that was translated by a machine.
        yield (
            rf"(?<=[au] )(\d\d?),? ({YEAR})(?!\w|[.,]\d)",
            lambda m: (
                f"{self._nth(m[1], 'm', 'g')} {self._say(m[2])}"
                if is_date(m[1], "1") and re.search(rf"(?<!\w){MONTH} $", before(m))
                else None
            ),
        )
        # "Nov 24, 2023" and "19 December, 2022".
        names = f"(?i:({longest_first(DATA['english_months'])}))"
        yield (
            rf"(?<![\w-]){names}\.? (\d\d?)(?:st|nd|rd|th)?,? ({YEAR})(?!\w|[.,]\d)",
            lambda m: self._date(m[2], str(DATA["english_months"][m[1].lower()]), m[3]),
        )
        yield (
            START + rf"(\d\d?)(?:st|nd|rd|th)? {names}[.,]{{0,2}} ({YEAR})(?!\w|[.,]\d)",
            lambda m: self._date(m[1], str(DATA["english_months"][m[2].lower()]), m[3]),
        )
        yield r"(?<![\w.-])(?:ut|uto)\.?(?= \d)", lambda _: "utorok"
        # The dates of a life: "(*7.5.1925 + 12.11.2017)".
        yield (
            rf"(?<=\d)\s?[+†]\s?(?=\d\d?\.\s?\d\d?\.\s?{YEAR}\))",
            lambda m: ", úmrtie " if re.search(r"\(\s?\*[\d. ]+$", before(m)) else None,
        )
        yield rf"(?<=\()\*\s?(?=\d\d?\.\s?\d\d?\.\s?{YEAR}\s?[+†])", lambda _: "narodenie "
        # "Kúpená 5/2023", "platí do 5/2026".
        yield START + rf"([1-9]|1[0-2])/({YEAR})" + END, self._month_and_year
        # "V r. 1939-1945".
        yield (
            rf"(?<![\w.])r\.\s?(?={YEAR}\s?[-–]\s?(?:{YEAR}|\d\d)(?!\d))",
            lambda m: {"l": "rokoch ", "g": "rokov "}.get(governor(before(m)), "roky "),
        )
        yield (
            rf"(?<![\w.])((?i:v|vo|na|do|od|cez)) ({longest_first(DATA['on_days'])})\.(?<!str\.(?=\s?\d))",
            lambda m: f"{m[1]} " + DATA["on_days"][m[2]][m[1].lower() in {"do", "od"}],
        )
        # Which year a school or a season has: "2023/24".
        yield (
            START + rf"({YEAR})/({YEAR}|\d\d)" + END,
            lambda m: (
                f"{self._say(m[1])} lomené {self._say(m[2])}" if (int(m[1]) + 1) % 100 == int(m[2]) % 100 else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,3})\s?:\s?(\d+(?:[.,]\d+)?)(?:\s?[-–]\s?(\d+))?" + END,
            lambda m: (
                f"{self._say(m[1])} ku {self._number(m[2], 'm', 'd')}"
                + (f" až {self._say(m[3], 'm', 'd')}" if m[3] else "")
                if re.search(
                    r"(?i)(?<!\w)(?:pomer\w*(?:[^.!?\n\d]{0,20}|.{0,20}\Wpomer\w* )|(?:mierk\w*|kurz) )$", before(m)
                )
                and (m[1] == "1" or not re.search(r"(?i)kurz $", before(m)))
                and not re.match(r" ?\d", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,3}):([0-5]\d)\s?min(?!\w)\.?",
            lambda m: (
                (f"{self._some(m[1], 'min')} " if m[1].strip("0") else "")
                + self._some(m[2], "s")
                + ("." if m[0][-1] == "." and not after(m).strip() else "")
            ),
        )
        # The length of a film: "video 07:27".
        yield (
            START + r"(\d\d?):([0-5]\d)(?![^\W_]|[.,:/-]\d|\s?(?:-|–|h|hod\.?)(?!\w))",
            lambda m: (
                (f"{self._some(m[1], 'min')} " if m[1].strip("0") else "") + self._some(m[2], "s")
                if (FILM.search(before(m)) or re.search(r"(?i)(?:\d km|beh\w*) za $", before(m)))
                and not re.search(r"(?i)(?<!\w)(?:o|od|do|po|pred|\w+[oe]k|\d{4},?|-|–) $", before(m))
                else None
            ),
        )
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: (
                f"{self._say(m[1])}, "
                + ", ".join(
                    " až ".join(self._say(verse) for verse in re.findall(r"\d+", row))
                    for row in re.split(r"\s?,\s?", m[2])
                )
                if BIBLE.search(before(m))
                else None
            ),
        )
        yield (
            START
            + rf"{HOUR}(?:([:.,]){MINUTES}(?!\d))?{HOURS}?({DASH}|\s(?:do|až|a|až do)\s){HOUR}(?:([:.,]){MINUTES})?"
            rf"(?![\d%]|[.,:/]\d|\.\s?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})(?<!h)(?<!hod)(?<!hod\.)){HOURS}?(?!\w)",
            self._time_range,
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (f"{self._some(m[1], 'h')} " if m[1].strip("0") else "")
                + f"{self._some(m[2], 'min')} {self._some(m[3], 's')}"
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)(?!\s?\.)" + END + r"(?:\s?min(?!\w)\.?)?",
            lambda m: (
                f"{self._some(m[1], 'min')} {self._decimal(int(m[2]), m[3])} sekundy"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        # "11.4.2023 20:26" would sound like one number.
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            rf"(?:{START}|(?<=[a-z]/)){HOUR}([:.,]){MINUTES}(?!\d|[.,:/-]\d|\s?[%°])(?:{HOURS})?(?!\w)",
            self._time,
        )
        yield (
            START + r"([1-9]|1\d|2[0-4])\.?" + HOURS,
            lambda m: (
                self._clock(m[1], None, case, m[2])
                if (case := self._clock_case(before(m)))
                and m[2] not in {"hodín", "hodin"}
                and (
                    re.search(
                        r"(?i)(?<!\w)(?:o|od \d\d?(?:[:.]\d\d)?(?: hod\.?| h)? do)(?:\s(?:asi|cca|už))? $", before(m)
                    )
                    or (before(m)[-3:].lower() == "do " and 11 < int(m[1]) < 23)
                )
                else None
            ),
        )
        yield START + rf"([1-9]|1\d|2[0-4])(?=\sdo\s\d\d?{HOURS})", self._from_hour
        yield (
            (
                rf"(?<=medzi ){HOUR}\s?(?:-|–|a)\s?{HOUR}(?=\s*(?:$|\n|[,;!?)])|\.\s*$|\.?\s(?:a|som|budem|ma|mi|by"
                rf"|prosím)\s)"
            ),
            lambda m: (
                f"{self._nth(m[1], 'f', 'i')} a {self._nth(m[2], 'f', 'i')}"
                if OUTAGE.search(before(m) + "|" + after(m)) or re.search(r"(?i)volaj|pr[íi][ďjd]|stretn", before(m))
                else None
            ),
        )
        # "Od 14 do 16 nejde voda", "príď do 6".
        yield START + r"([1-9]|1\d|2[0-4]) do ([1-9]|1\d|2[0-4])(?![\w%°/+]|[.,:/-]\d|\.\s?[a-z])", self._open_hours
        yield (
            START + r"([1-9]|1\d|2[0-4])(?=\s*(?:$|\n|[,;!?)](?!\d)|\.\s*(?:$|[A-ZÁČĎĽŠŤŽ])|\s(?:a|v|vo|na|s|so|lebo"
            r"|tak|aby|kým|ak|už|to|sa|si|som|je|musím|musíš|prosím)\s))",
            lambda m: (
                self._nth(m[1], "f", "g" if way[1].lower() in {"od", "do", "okolo"} else "l" if way[1] == "po" else "i")
                if (way := COMES.search(before(m)))
                else None
            ),
        )
        # "O 8 ráno", "o pol 6", "trištvrte na 8".
        yield (
            START + rf"([1-9]|1\d|2[0-4])(?![\w%°/]|,\s?\d|\.\s?(?:{LOWER}|\d)|[:-]\d|\s?[-–+x×=]\s?\d|\s[€$])",
            self._bare_hour,
        )

    def _ordinals(self) -> Iterable[Step]:
        yield r"(?<![\w.])([IVX]+)\. ?([A-H])(?![\w.])", self._class
        yield (
            START + rf"(\d{{1,2}})\.\s?({longest_first(DATA['after_nth'])})(?:\.|(?<=[NP]P)|(?<=tt))(?!\w)",
            self._short_after,
        )
        yield r"(?<=\d\.)\s?[-–]\s?(?=\d{1,3}\.\s?[^\W\d_])|(?<=[IVX]\.)\s?[-–]\s?(?=[IVX]+\.)", lambda _: " až "
        yield (
            START
            + rf"(\d{{1,3}})\.(?={ROW}(?:\s?(?:,|-|–|a|i|aj|až)\s?(\d\d?\.\s?\d\d?\.)|\s?({LOWER}+|{MONTH})(?!\w|\))))",
            self._dotted,
        )
        yield (
            START + rf"(\d{{1,3}})\.(?=\s({CAPITAL}{LOWER}+))",
            lambda m: (
                self._nth(m[1], *(single(m[2], before(m)) or ("m", "n")))
                if re.search(r"(?i)(?<!\w)každ\w+ $", before(m))
                else None
            ),
        )
        # "Zač. 20. stor.", "konc. mája".
        yield (
            rf"(?i)(?<![\w.])(zač|konc?)\.\s?(?=\d{{1,2}}\.\s?(?:st|pol|\d)|\d{{4}}|{MONTH}|roka|týždňa|mesiaca|šk)",
            lambda m: (
                self._like(m[1], "začiat" if m[1][0] in "zZ" else "kon")
                + (
                    ("ku" if m[1][0] in "zZ" else "ca")
                    if FROM.search(before(m))
                    else ("kom" if m[1][0] in "zZ" else "com")
                )
                + " "
            ),
        )
        yield START + r"(\d{1,3})\.\s?(?=(?:FC|FK|SC|HC|SNP|FBC)(?!\w))", lambda m: f"{self._nth(m[1])} "
        yield START + r"(\d{1,2})\.\s?(?=(?:ZŠ|MŠ|ČSR|SR|OA|SPŠ)(?!\w))", lambda m: f"{self._nth(m[1], 'f')} "
        yield (
            START + r"([4-9]|10)[-.]?\s?st\.?\s?(?=(prevodovk\w+|manuál\w*|automat\w*))",
            lambda m: agreeing(f"{self._stem(m[1])}stupňov", m[2], before(m)) + " ",
        )
        yield (
            START + r"(\d{1,2})\.(?=\s?(?:$|[,;)\n]|\s(?:a|až|i)\s))",
            lambda m: (
                self._nth(m[1], "m", "g") + ("." if re.match(r"\s*$", after(m)) else "")
                if re.search(
                    r"(?i)(?<!\w)(?:dňa|dna|(?:pondel|utor|štvrt|piat)\w+|sobotu|stredu|nedeľu|besede) $", before(m)
                )
                else None
            ),
        )
        # "Zaplatiť do 15., potom" is a day of the month.
        yield (
            START
            + r"([12]?\d|3[01])\.(?=[,;)?!]|\s*$|\n|\s(?:[A-ZÁČĎĽŠŤŽ]|a |v |každ|nasled|najnesk|bude|musí|treba))",
            lambda m: (
                self._nth(m[1], "m", {"k": "d", "pred": "i"}.get(way[1].lower(), "g"))
                + ("" if after(m)[:1] in {*",;)?!"} else "" if re.match(r"\s[a-z]", after(m)) else ".")
                if (way := re.search(r"(?i)(?<!\w)(do|od|k|pred)(?: dňa)? $", before(m)))
                and not re.search(r"(?i)\d\W*(?:do|až) $|(?:počít|ráta|vek|rokov|det[iíe])[^.!?]{0,20}$", before(m))
                and (after(m)[:1] in {*",;)?!"} or PAID.search(before(m)))
                else None
            ),
        )
        yield rf"(?<![\w.'’-])([IVX]+)\.(?={ROW}\s?()({LOWER}{{2,}}|SV))", self._dotted
        # "Karola IV.", "Alžbeta II.".
        yield (
            (
                r"(?<=\w )(?<![IVX] )([IVX]+)\.?"
                rf"(?:(?=\s*[a-zľščťžúá(,;:]|\s{CAPITAL}{LOWER})|(?![\w.])|(?=\.?\s*$)|(?=\.\s))"
            ),
            self._king,
        )
        yield (
            r"(?<![\w.'’-])([IVX]{2,})(?=\s((?:stor|tried|svet|roč|kapit|čas|etap|lig|kol)\w+))",
            lambda m: self._roman_nth(m[1], *(single(m[2], before(m)) or ("m", "n"))),
        )
        yield (
            r"(?<![\w.'’&-])([IVX]{2,})(?![\w'’&]|-(?!\d)|\.\w)",
            lambda m: (
                self._say(number)
                if roman(number := from_roman(m[1])) == m[1] and number not in {20, 30} and before(m).strip()
                else None
            ),
        )

    def _compounds(self) -> Iterable[Step]:
        """Numbers with an ending or a word grown together: "5-ty", "10-tich", "3-izbový", "2x"."""
        yield (
            START + rf"(\d+)\s?-?\s?({longest_first(NTH_ENDINGS)})(?!\w)",
            lambda m: self._nth(m[1], *NTH_ENDINGS[m[2]].split()) if re.search(r"\d-?[^\W\d]", m[0]) else None,
        )
        yield START + r"(\d)[\s-]{0,2}izb\.(?=\s?(\w*))", lambda m: self._stem(m[1]) + self._like_room(m[2])
        yield START + rf"(\d+)(?:-|(?<=\d))({longest_first(COUNT_ENDINGS)})(?!\w)", self._count_ending
        yield (
            START + r"([1-9]0?|100)-?(?:t|č|v)?k(a|y|u|ou|e)(?!\w)",
            lambda m: (GROUPS.get(int(m[1])) or f"{STEMS[int(m[1])]}k") + m[2],
        )
        yield r"(?<=[mM][pP])3-?k(a|y|e|u|ou|ám|ách|ami)(?!\w)", lambda m: f" trojk{m[1]}"
        yield (
            START + rf"({N})(?:{DASH}|\saž\s)({N})\s?(?:[x×](?!\w|\s?\d)|kr[áa]t(?!\w))",
            self._times_over,
        )
        yield (
            START + rf"({N})\s?-?\s?(?:x(?!\w|\s?\d)|×(?!\s?\d)|x(?=[A-Z])|kr[áa]t(?!\w))",
            lambda m: (
                f"{self._number(m[1])} krát"
                if (parsed := parse(m[1]))[1] or parsed[0] >= 10**6
                else f"{self._say(m[1] if m[1].isdigit() else parsed[0])}krát"
            ),
        )
        yield (
            START
            + rf"(\d+)(?:-?\s?|\s)(?:[-–]|až|alebo|a)\s?(\d+)[\s-]{{0,2}}((?:{COMPOUND})\w+)(?<!ov)(?!\w)|"
            + START
            + rf"(\d+)\s?[-–]\s?(\d+)\s?-\s?((?:{COMPOUND})\w+)",
            lambda m: (
                f"{self._stem(m[1] or m[4])} {'a' if ' a ' in m[0] else 'až'} {self._stem(m[2] or m[5])}{m[3] or m[6]}"
            ),
        )
        yield (
            START + rf"(\d+),5[\s-]{{0,2}}((?:{COMPOUND})\w+)(?<!ov)(?!\w)",
            lambda m: f"{self._stem(m[1]) if 1 < int(m[1]) < 5 else self._say(m[1])} a pol {m[2]}",
        )
        yield (
            START + r"(\d+)\s?%\s?-?\s?(n(?:ý|á|é|ej|ú|ou|ého|om|ých|ým|ému|ými))(?!\w)",
            lambda m: f"{self._stem(m[1])}percent{m[2]}",
        )
        # "8-hod. prac. čas", "5-dň. pobyt", "30r. žena", "25 kg vrece", "5W LED žiarovka", "8v1".
        yield (
            START + r"(\d+)-(hod|min|dň|dňov|roč|mes|týžd|týž|členn|miest)\.\s(?=(?:[^\W\d_]{2,5}\.\s)?([^\W\d_]+))",
            lambda m: agreeing(self._stem(m[1]) + GROWN[m[2]], m[3], before(m)) + " ",
        )
        yield (
            START + r"(\d+)\s?-?\s?r\.?\s(?=((?:muž|žen|chlap|dievča|syn|dcér|mami|študent|chalan|bab|pán|pani|panel"
            r"|pes|psík|suč)\w*))",
            lambda m: agreeing(self._stem(m[1]) + "ročn", m[2], before(m)) + " ",
        )
        yield (
            START + rf"(\d+)\s?({longest_first(GROWN_UNITS)})\s(?=(?:LED\s|Li-?[Ii]on\s"
            rf"|USB\s)?({longest_first(PACKED)})(?!\w))",
            lambda m: agreeing(self._stem(m[1]) + GROWN_UNITS[m[2]], m[3], before(m)) + " ",
        )
        yield START + r"(\d+)\s?v\s?1(?![\w.,:/-]*\d|\w)", lambda m: f"{self._say(m[1])} v jednom"
        yield (
            START + r"(\d+)\s?-\s?(tisíc|milión\w*|miliard\w*)(?!\w)",
            lambda m: f"{self._say(int(m[1]) * 1000)}" if m[2] == "tisíc" else f"{self._say(m[1])} {m[2]}",
        )
        yield (
            START + rf"(\d+)(?:-((?!ks\b|kg\b){LOWER}{{3,}})"
            rf"|\s?-?\s?((?!ročník)(?:{COMPOUND})(?:[ýéáíú]\w{{0,3}}|y|ych|ym|ymi|eho|emu|ej|ou|u)))(?!\w)",
            self._compound,
        )

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            rf"(?<![\w.,])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: (
                self._amount(m[3], m[4], m[5], MONEY[m[2]], m, m[6])
                if not re.search(r"\d\s?$", before(m)) and not re.search(r"^[A-Z]{3} \d{4,}$", m[0][:8])
                else None
            ),
        )
        tail = r"(?:,\s?[-–—]{1,2}|\.[-–—])?"
        yield (
            rf"{START}(-(?=\d))?({N}){tail}(?:\s?{MONEYS})?(?:{DASH}({N}){tail})?{big}\s?({MONEYS}){STOP_SIGN}{PERS}",
            lambda m: (
                self._amount(m[2], m[3], m[4], MONEY[m[5]], m, m[6])
                + ("." if m[0].endswith(".") and (not after(m).strip() or m[0][-2] in "€$") else "")
            ),
        )
        yield (
            START + r"(\d+) ?e(?![\w'’]|-\w|\.\w)",
            lambda m: self._amount(m[1], None, None, MONEY["€"], m, None),
        )
        # "10 ks/2,50 €".
        yield (
            rf"(?<=[a-z.])\s?/\s?({N})\s?({MONEYS})(?!\w)",
            lambda m: (
                f" za {self._amount(m[1], None, None, MONEY[m[2]], m, None)}"
                if re.search(rf"\d\s?{UNIT}$", before(m))
                else None
            ),
        )
        # "Za 2,50" is a price.
        yield (
            START + r"(\d{1,3})[.,](\d\d)(?!\w|[.,:/-]\d|\s?[%°])",
            lambda m: (
                (f"{self._say(m[1], 'n')} {self._say(m[2])}" if int(m[1]) else self._cents(m[2]))
                if m[2] != "00"
                and (self._is_price(m) or re.match(rf" za {LOWER}{{3}}", after(m)))
                and ((thing := words_after(after(m))[:1]) == [] or thing[0].lower() in STOP)
                else None
            ),
        )
        yield (
            r"(?<=[^\W\d_]{2})(\d{1,4}[.,]\d\d)\s?(€|EUR|Eur|eur|Kč|Sk)(?!\w)",
            lambda m: " " + self._amount(m[1], None, None, MONEY[m[2]], m, None),
        )
        yield rf"{START}({N}),\s?[-–—]{{1,2}}(?!\w|\s?\d)", lambda m: self._number(m[1])
        yield (
            rf"(?<=[^\W\d_] )({MONEYS})(?<![A-Za-z]{{4}})(?<!eur)(?<!Eur)(?<!euro)",
            lambda m: (
                MONEY[m[1]][3]
                if re.search(r"(?i)(?:tisíc|milión\w*|miliard\w*|miliárd|mil\.|mld\.|v|koľko) $", before(m))
                else MONEY[m[1]][0]
                if not m[1][0].isalpha()
                else None
            ),
        )
        yield r"(?<![\w$])[€](?!\w)", lambda _: "eur"
        yield (
            rf"(?<=[a-zľščťž\d€.–-])\s?/\s?({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if re.search(r"(?i)(?:eur\w?|€|kč|sk|korún|cena|\d|(?:€|eur)\s?/\s?\w+\.?|,[-–])\s?$", before(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores and what else has a slash or a colon."""
        yield START + r"([1-9]|1\d)/([1-9]|1\d)\.?\s?(?:poschod(?:ie|í)(?!\w)|posch\.|p\.(?!\w))", self._floor
        yield (
            START + rf"(?:(\d+) )?([1-9])/([2-8]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} z {self._say(m[2], 'm', 'g')}"
                if RATED.search(before(m)) or re.search(r",\d\s?/\s?10", m[0])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} na {self._say(m[2])}"
                if re.search(r"(?i)(?<!\w)(?:tlak\w*|tk)(?!\w)[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: f"{self._say(m[1])} ku {self._number(m[2], 'm', 'd')}" if RATIO.search(before(m)) else None,
        )
        yield r"(?<!\w)TK(?=:? \d{2,3}/\d)", lambda _: "tlak"
        yield START + r"(\d{4,5}):(\d{4})" + END, lambda m: f"{self._say(m[1])}, {self._say(m[2])}"
        yield START + r"(\d{1,3})(?:\s:\s?|:)(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)))
                and max(int(m[1]), int(m[2])) < 200
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and not noun(after(m))
                else None
            ),
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield (
            START + r"(\d+(?:/\d+)+)(?:/?([A-Za-z]))?" + END,
            lambda m: (
                " lomené ".join(self._groups(part) if part[0] == "0" else self._say(part) for part in m[1].split("/"))
                + (f" {m[2]}" if m[2] else "")
            ),
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus mínus "
        yield r"(?<=[ŕĺa-ž]ka)\s?[x×]\s?(?=(?:dĺžka|výška|šírka|hĺbka|hrúbka)(?!\w))", lambda _: " krát "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "približne "
        yield (
            (
                r"(?<=[\w)%€$]) ?([=÷≥≤≈])(?<![a-z]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) (•) (?=10(?!\d))|(?<=[\d)]) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            r"(?<=\d) ?([-−–xX*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)",
            lambda m: f" {SUMS[m[1]]} ",
        )
        # "š. 240 x v. 210 x hl. 60 cm".
        sizes = longest_first(DATA["sizes"])
        yield rf"(?<=[\dm])\s?[x×]\s?(?=(?:{sizes})\s?\d)", lambda _: " krát "
        yield (
            rf"(?<![\w.])({sizes})\s?(?=\d+(?:[.,]\d+)?(?:\s?[-–x×]\s?\d+)?\s?(?:(?:cm|mm|m|kg|g)(?!\w)|[x×]))",
            lambda m: DATA["sizes"][m[1]] + " ",
        )
        # "60x65", "18 m x 80 m".
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}))?\s?[xX×*]\s?(?=\d)",
            lambda m: (
                f" {self._named(UNITS[m[1]], int(number[1]), number[2] or '', 'n')} krát "
                if m[1] and (number := re.search(r"(\d+)([.,]\d+)?$", before(m)))
                else " krát "
            ),
        )
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "viac ako "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "menej ako "
        yield r"(?<=\s)\+(?=\s\w)|(?<=[²³\d])\+(?=[a-z]{3})", lambda _: "plus"
        yield r"(?<=(?<![^\W_])[A-F])\+(?!\w)", lambda _: " plus"
        yield r"[≥≤]\s?(?=\d)", lambda m: "najmenej " if m[0][0] == "≥" else "najviac "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, short forms that stand before a number, a unit without one."""
        yield (
            rf"(?<=[^\W\d_] )({longest_first(DATA['alone'])})(?![\w²³/-]|\.\w)",
            lambda m: (
                UNITS[m[1]][{"v": 5, "vo": 5, "za": 0, "na": 0}.get(near[1].lower(), 3)]
                if (near := re.search(r"(?i)(?<!\w)(vo?|na|za|koľko|niekoľko|pár|veľa) $", before(m)))
                else None
            ),
        )
        yield (
            rf"(?i)(?<![\w.])(?:{longest_first(word for word in WORDS if word.endswith('č.'))})\s?(?=\d)",
            lambda m: self._like(m[0], WORDS[m[0].strip().lower()]) + " ",
        )
        yield (
            r"(?<![\w.,])([1-5]) ?\*+\s?(?=(hotel\w*|penzión\w*))",
            lambda m: agreeing(f"{self._stem(m[1])}hviezdičkov", m[2]) + " ",
        )
        yield r"(?<=[Cc]est[aeuy] )(I{1,3})/(\d+)", lambda m: f"{self._say(from_roman(m[1]))} lomené {self._say(m[2])}"
        yield (
            rf"(?<![\w.])((?i:{longest_first(DECL)}))\s?(?=(?:\d|[IVX]+(?!\w)))",
            self._named_before,
        )
        yield r"(?<=\()(?:[ckm]?m[23²³])(?=\))", lambda m: UNITS[m[0]][2]
        yield (
            r"(?<![\w.])ust\.\s?(?=§|\d)",
            lambda m: "ustanoveni" + ("a " if re.search(r"(?i)(?:podľa|zmysle|do|z|zo) $", before(m)) else "e "),
        )
        yield r"(?<!\w)(?:vz\.)\s?(?=\d)", lambda _: "vzor "
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "číslo "
        yield START + r"([2345])[gG](?!\w)(?=\s(?:sie|inter|pripoj|LTE|telef|mobil))", lambda m: f"{self._say(m[1])} gé"
        yield START + r"([345])G(?!\w)", lambda m: f"{self._say(m[1])} gé"
        yield START + r"(\d+) á(?!\w|\s?\d)", lambda m: f"{self._say(m[1])} {self._named(ARES, int(m[1]), '', 'n')}"
        yield START + r"([23])[Dd](?!\w)", lambda m: f"{self._say(m[1])} dé"
        yield START + r"([48])[Kk](?!\w)", lambda m: f"{self._say(m[1])} ká"
        yield START + r"(\d{1,2})XL(?!\w)", lambda m: f"{self._say(m[1])} XL"
        yield (
            START + r"(\d{1,4}(?:/\d+)?)/([A-Z])(?!\w)",
            lambda m: f"{' lomené '.join(map(self._say, m[1].split('/')))} {m[2]}",
        )
        yield START + r"(\d{1,3}) ?([A-Fa-f])(?=\s?(?:[,.;)]|$)|\stried)", self._house
        # A class at school: "do 5.B", "do 5A".
        yield (
            START + r"([1-9])([A-D])(?!\w)",
            lambda m: (
                f"{self._nth(m[1], 'f', 'g')} {m[2]}"
                if re.search(r"(?i)(?<!\w)(?:v|vo|z|zo|do|žia\w+|tried[ye]) $", before(m))
                else None
            ),
        )
        yield START + r"([1-9])\. ?([A-H])(?![\w.])", self._class
        yield r"(?<!\w)(\d\d?)(?=to\d)|(?<=\dto)(\d\d?)(?=[A-Z]|(?!\w))", lambda m: f"{english(int(m[1] or m[2]))} "
        yield r"(?<=\w )['’](\d\d)(?![\w'’])", lambda m: self._say(m[1])
        yield START + r"100\s?%\s?(?=" + attribute("pure") + ")", lambda m: self._attribute("stopercentn", "pure", m[1])
        yield (
            START + r"100\s?%\s?(?=([^\W\d_]{3,}ov([ýáéú]))(?!\w))",
            lambda m: f"stopercentn{m[2]} " if not m[1].lower().startswith(("celkov", "nov")) else None,
        )
        yield (
            (
                rf"{START}100\s?%\s?(?=(?i:{longest_first(DATA['pure_adjectives'])})(?:ý|á|é|y|a|e|ú|í|ej|ého|ou|ým"
                rf"|ých|om|ými)(?!\w))"
            ),
            lambda m: None if before(m)[-3:].lower() == "na " else "stopercentne ",
        )
        yield (
            START + r"(\d+)\s?%\s?(?=" + attribute("rate") + ")",
            lambda m: self._attribute(f"{self._stem(m[1])}percentn", "rate", m[2]),
        )
        yield (
            START + r"(\d+)\s?(?:[\"”″]|'')\s?(?=" + attribute("inch") + ")",
            lambda m: (
                self._attribute(f"{self._stem(m[1])}palcov", "inch", m[2])
                if not re.search(r"(?:^|[\s(])[\"”“„][^\"”″]*$", before(m))
                else None
            ),
        )
        yield START + r"(\d{1,2})\s?[Hh]\s(?=graf(?!\w))", lambda m: f"{self._stem(m[1])}hodinový "
        yield (
            r"(?i)(?<![\w.])(?<!\d )(max|min)\.\s?(?=" + attribute("limit") + ")",
            lambda m: self._attribute(
                self._like(m[1], {"max": "maximáln", "min": "minimáln"}[m[1].lower()]), "limit", m[2]
            ),
        )
        yield (
            r"(?i)(?<![\w.])(prac|kal)\.\s?(?=" + attribute("day") + ")",
            lambda m: self._attribute(
                self._like(m[1], {"prac": "pracovn", "kal": "kalendárn"}[m[1].lower()]), "day", m[2]
            ),
        )
        yield r"(?<=\d)\s?\+\s?kk(?!\w)", lambda _: " plus ká ká"
        # The pages of a book: "Bratislava, 2012. - 73 s.".
        yield (
            START + r"(\d{2,4}) s\.",
            lambda m: (
                f"{self._say(m[1])} strán"
                if re.match(r",? (?:vyd|väzb|ISBN|brož|čb)", after(m))
                or (
                    re.search(r"(?:\d{4}[.,]?|ISBN.{5,20}|[.,]) (?:[-–] )?$", before(m))
                    and not re.search(r"\d s\W+$", before(m))
                )
                else None
            ),
        )
        yield (
            r"(?<=[A-Za-z] )(\d+)-(\d+)(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?<!\w)(?:Boeing|Airbus|Tupolev|Antonov|Embraer) $", before(m))
                else None
            ),
        )
        yield START + r"['’]?(\d0)s(?!\w)", lambda m: self._nth(m[1], "pl", "n")
        # "Piecť na 180 st.".
        yield (
            START + r"([1-3]\d[05])\s?st(?:\.(?=\s*[a-z(,;])|(?=\.)|(?!\w))",
            lambda m: (
                self._number(m[1], "m", case := {"g": "g", "l": "l"}.get(governor(before(m)), "n"))
                + " "
                + self._named(UNITS["°"], int(m[1]), "", case)
            ),
        )
        yield (
            START + r"(\d{2,3})\s?C(?!\w)" + STOP_SIGN,
            lambda m: f"{self._say(m[1])} {self._named(UNITS['°C'], int(m[1]), '', 'n')}",
        )
        yield (
            r"(?<![\w.,/])([^\W\d_]{1,18})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-Z]{1,3}|[a-z])?(?!\w|-[a-z])(?!,\d)",
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            START + r"(\d{1,2}\.\d{1,2})(?!\w|[.,]\d)",
            lambda m: (
                self._points(m[1])
                if re.search(r"\.0$", m[1]) or VERSION.search(before(m)) or LABEL.search(before(m))
                else None
            ),
        )
        yield rf"(?m)^(\s*)(\d\d?\.\d\d?)\.?(?=\s{CAPITAL})", lambda m: m[1] + self._points(m[2])

    def _numbers(self) -> Iterable[Step]:
        # Marks at school: "z matiky som dostal 2 a z dejepisu 1".
        yield (
            START + r"([1-5])(?=\s*(?:$|\n|[,;!?)]|\.\s*$|\sa z\s[^\W\d_]|\sz\s[^\W\d_]))",
            lambda m: (
                GROUPS[int(m[1])] + "u"
                if re.search(
                    r"(?i)(?<!\w)dostal[ai]?(?: som| si| sme)?(?: [^.!?\n\d]{0,20}| [^.!?\n]{0,30}(?<!\w)z \w+ )?$",
                    before(m),
                )
                else None
            ),
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|'')",
            lambda m: (
                f"{self._number(m[1])} "
                + self._named(
                    ["palec", "palca", "palce", "palcov", "palcom", "palcoch", "palcami", "m"], *parse(m[1]), "n"
                )
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not re.search(r"(?:^|[\s(])(?:[\"”“„]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT][Bb])",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?({DASH}"
                rf"|\s?až\s)({N})(?:\s?({BIGS}){STOP_SIGN})?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[A-Za-z][/:])|(?<=[^\W\d_]{{2}})|(?<=(?<!\w)[-−–+])"
                rf"|(?<=\d[xX×]))({N})(?:\s?({BIGS}){STOP_SIGN})?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "plus " if m[1] == "+" else "mínus ",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}",
            lambda m: self._scaled(m[1], m[2], governor(before(m)) or "n")[0],
        )
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[a-z][.,]))({N})(?!\d)", self._plain
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " bodka "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<![\w.])sv\.\s?(?=vojn(a|y|e|u|ou)(?!\w))",
            lambda m: "svetov" + {"a": "á", "u": "ú", "ou": "ou"}.get(m[1], "ej") + " ",
        )
        # "Od p. učiteľky", "p. riaditeľ".
        yield (
            (
                r"(?<![\w.])p\.\s?(?=((?:učiteľ|uciteľ|ucitel|riaditeľ|riaditel|doktor|sused|farár|primár|predsed"
                r"|vychovávateľ|poslan)\w*))"
            ),
            lambda m: (
                "pani "
                if re.search(r"(?:k[aeyu]|kou|kyň\w+)$", m[1])
                else "pán"
                + (
                    "ovi "
                    if m[1].endswith("ovi")
                    else "om "
                    if m[1].endswith("om")
                    else "a "
                    if m[1][-1] == "a"
                    else " "
                )
            ),
        )
        yield rf"(?<![\w.])([Ss])v\.\s?(?=({CAPITAL}\w+))", self._saint
        # "3 pol. lyžice", "250 g hl. múky", "van. cukor".
        yield (
            rf"(?i)(?<![\w.])({longest_first(FOOD)})\.\s?(?=({longest_first(FOOD_ENDS)})(?!\w))",
            self._food,
        )
        yield (
            rf"(?i)(?<![\w.])(tzv\.?)\s?(?=\d{{1,3}}\.\s({LOWER}{{2,}}))",
            lambda m: self._like(m[1], agreeing("takzvan", m[2], before(m))) + " ",
        )
        yield (
            rf"(?i)(?<![\w.])({longest_first(AGREE)})\s?(?=[„\"“]?({LOWER}{{2,}}))",
            lambda m: self._like(m[1], agreeing(AGREE[m[1].lower()], m[2], before(m))) + " ",
        )
        yield (
            rf"(?<![\w.])({longest_first(TITLES)})\s?(?=((?:(?:{longest_first(TITLES)})\s?)*(?:{CAPITAL}\.\s?){{0,2}}{CAPITAL}[^\W\d_]+(?:\s{CAPITAL}[^\W\d_]+){{0,2}}))",
            self._title,
        )
        yield (
            rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?:(?<=\.)(?=\d)|(?![\w@&'’]|[-.]\w))",
            self._word,
        )
        # A street or a page without a number: "na ul. Modranskej".
        yield (
            (
                rf"(?<![\w.])((?i:ul|nám|str|obr|tab|kap|čl|ods|roč)\.)(?=\s?(?:sv\.\s?)?{CAPITAL}"
                rf"|(?<=[Uu]l\.)\s?[^\W\d_])"
            ),
            lambda m: self._named_before(m).strip(),
        )

    def _short_day(self, written: str, ahead: str) -> str:
        """A short day by the word before it: "v Po a St"."""
        way = re.search(r"(?i)(?<!\w)(v|vo|na|cez|od|do) $", ahead)
        low = "št" if written.lower()[:2] == "št" else fold(written)[:2]
        if not way or low not in SHORT_DAYS:
            return self._like(written, DAYS[written.lower()])
        return SHORT_DAYS[low][way[1].lower() in {"od", "do"}]

    @staticmethod
    def _in_week(m: re.Match[str]) -> bool:
        """Whether a short day opens a part of a line that has other days."""
        around = before(m) + "|" + after(m)
        return bool(
            re.search(r"(?:^|[,;(\n]\s?)$", before(m))
            and (OTHER_DAY.search(around) or re.search(r"(?i)(?<!\w)po\s?[-–]\s?pi(?!\w)", around))
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "m", case: str = "n") -> str:
        """A count. Only the numbers up to twenty and the tens change with the case."""
        number = int(digits)
        at = CASES.index(case.lower())
        if number >= 10**15:
            return self._spell(str(number))
        if number == 1:
            return ONE[gender][at]
        if number in FEW:
            if at in {0, 3} and gender == "p":
                return MEN[number] if at == 0 else FEW[number][1]
            return "dve" if number == 2 and at in {0, 3} and gender in "fn" else FEW[number][at]
        if number in STEMS and at not in {0, 3}:
            return STEMS[number] + ("im" if case == "d" else "imi" if case == "i" else "ich")
        parts: list[str] = []
        rest = number
        for size, name in SIZES:
            many, rest = divmod(rest, size)
            if many:
                count = f"{self._say(many, name[7], case)} " if many > 1 else ""
                parts.append(count + self._named(name, many, "", case))
        thousands, rest = divmod(rest, 1000)
        if thousands:
            head = "" if thousands == 1 else self._small(thousands, "f" if thousands == 2 else "m")
            parts.append(f"{head}tisíc")
        if rest or not parts:
            parts.append(self._small(rest))
        return " ".join(parts)

    def _small(self, number: int, gender: str = "m") -> str:
        """Below a thousand. Unicode's table has "päťdesiat jeden" with a soft hyphen, which `count` takes away."""
        hundreds, rest = divmod(number, 100)
        head = "" if not hundreds else "sto" if hundreds == 1 else f"{'dve' if hundreds == 2 else DIGITS[hundreds]}sto"
        if not rest and head:
            return head
        said = "dve" if rest == 2 and gender == "f" else self.count(rest, "%spellout-cardinal-masculine")
        return f"{head} {said}" if head else said

    def _nth(self, digits: str | int, gender: str = "m", case: str = "n") -> str:
        """An ordinal: tens and units both change, what is ahead of them does not."""
        number = int(digits)
        at = CASES.index("l" if case == "L" else case)
        head, rest = divmod(number, 100)
        if number >= 1000 and not number % 1000:
            stem = f"{'dvoj' if number == 2000 else '' if number == 1000 else self._say(number // 1000)}tisíc"
            return stem + ORDINAL["short"][gender].split()[at].replace("y", "i", 1)
        if not rest and head:
            above = f"{self._say(head // 10 * 1000)} " if head > 9 else ""
            return above + HUNDREDTHS[head % 10] + ORDINAL["long"][gender].split()[at]
        parts = [rest] if rest < 20 or not rest % 10 else [rest - rest % 10, rest % 10]
        said = [self._say(head * 100)] if head else []
        for part in parts:
            if part == 3:
                said.append(ORDINAL["third"][gender].split()[at])
            elif part in FIRST:
                said.append(FIRST[part] + ORDINAL["long"][gender].split()[at])
            else:
                said.append(STEMS[part] + ORDINAL["short"][gender].split()[at])
        return " ".join(said)

    def _roman_nth(self, digits: str, gender: str, case: str) -> str | None:
        number = from_roman(digits)
        return self._nth(number, gender, case) if roman(number) == digits else None

    def _stem(self, digits: str) -> str:
        """A number in front of a word it grows together with: "dvojizbový", "päťročný"."""
        number = int(digits)
        return {1: "jedno", 2: "dvoj", 3: "troj", 4: "štvor"}.get(number) or self._say(number).replace(" ", "")

    def _spell(self, digits: str) -> str:
        return " ".join(DIGITS[int(digit)] for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        out: list[str] = []
        for part in re.findall(r"\d+", written):
            head = 4 if len(part) == 10 and part[0] == "0" else 3 if len(part) > 4 else len(part)
            groups = [part[:head], *(part[at : at + 3] for at in range(head, len(part), 3))]
            if len(groups) > 1 and len(groups[-1]) == 1:
                groups[-2:] = ["".join(groups[-2:])]
            out += groups
        return ", ".join(map(self._spell, out))

    def _points(self, written: str) -> str:
        return " bodka ".join(self._say(part) for part in written.split("."))

    def _decimal(self, whole: int, decimals: str, case: str = "n") -> str:
        """Such as "dve celé päť", "nula celá nula tri"."""
        word = "celá" if whole < 2 else "celé" if whole < 5 else "celých"
        head = f"{self._say(whole, 'f')} {word}" if (whole, case) != (1, "a") else "jednu celú"
        zeros = len(decimals) - len(decimals.lstrip("0"))
        rest = decimals.lstrip("0")
        tail = " ".join(["nula"] * zeros + ([self._say(rest) if len(rest) < 4 else self._spell(rest)] if rest else []))
        return f"{head} {tail}"

    def _number(self, written: str, gender: str = "m", case: str = "n") -> str:
        whole, decimals = parse(written)
        return self._decimal(whole, decimals, case) if decimals else self._say(whole, gender, case)

    @staticmethod
    def _named(name: list[str], whole: int, decimals: str, case: str) -> str:
        """The form of a unit after its number."""
        if decimals:
            return name[1]
        if whole == 1:
            if case in "na":
                return re.sub("a(?= |$)", "u", name[0], count=1) if case == "a" and name[7] == "f" else name[0]
            if name[7] == "f":
                return name[1] if case in "gdl" else re.sub("a(?= |$)", "ou", name[0], count=1)
            return name[4] if case == "i" else name[1]
        if case in "na":
            return name[2] if 1 < whole < 5 else name[3]
        return name[{"g": 3, "d": 4, "l": 5, "i": 6}[case]]

    def _some(self, digits: str, unit: str, case: str = "n") -> str:
        return f"{self._say(digits, UNITS[unit][7], case)} {self._named(UNITS[unit], int(digits), '', case)}"

    def _scaled(self, written: str, big: str, case: str) -> tuple[str, bool]:
        """The words for "2,5 mil." and whether they end in a part of a thousand."""
        whole, decimals = parse(written)
        size = SCALES[BIG[big]]
        case = "l" if case == "L" else case
        if size == 1000:
            said = f"{self._decimal(whole, decimals)} tisíca" if decimals else self._say(whole * 1000)
            return said, bool(decimals)
        name = next(name for each, name in SIZES if each == size)
        return f"{self._number(written, name[7], case)} {self._named(name, whole, decimals, case)}", False

    # ---- what the steps say ----

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[:1].upper() + said[1:] if written[:1].isupper() else said

    def _account(self, m: re.Match[str]) -> str:
        return f"{m[1][:2]} {self._spell(m[1][2:])}, " + ", ".join(map(self._spell, re.findall(r"\d{4}", m[2])))

    @staticmethod
    def _month_case(month: str) -> tuple[str, str]:
        low = month.lower()
        ends = {"a": "g", "u": "d", "i": "l", "m": "i"}
        return "m", ends.get(low[-1], "n") if low[-3:] != "aug" else "n"

    def _date(self, day: str, month: str, year: str | None = None, ahead: str = "", stop: str = "") -> str | None:
        if not is_date(day, month):
            return None
        case = {"d": "d", "i": "i", "L": "l"}.get(governor(ahead), "g")
        name = MONTHS[int(month) - 1]
        stem = re.sub("ec$", "c", re.sub("ber$", "br", re.sub("óber$", "óbr", name)))
        said = f"{self._nth(day, 'm', case)} {stem}{ {'g': 'a', 'd': 'u', 'i': 'om', 'l': 'i'}[case] }"
        if not year:
            return said + stop
        if len(year) == 2:
            year = ("20" if int(year) < 50 else "19") + year
        return f"{said} {self._say(year)}"

    def _short_month(self, lead: str, month: int, written: str) -> str:
        name = MONTHS[month - 1]
        way = lead.strip().lower()
        if way in {"v", "vo"}:
            name = DATA["in_months"][month - 1]
        elif way:
            name = self._date("1", str(month)).split(" ", 1)[1]
        return lead + (name if lead else self._like(written, name))

    def _date_range(self, m: re.Match[str]) -> str | None:
        first, last = self._date(m[1], m[2], m[3]), self._date(m[5], m[6], m[7])
        return f"{first} až {last}" if first and last else None

    @staticmethod
    def _clock_case(ahead: str) -> str:
        found = re.search(
            r"(?i)(?<!\w)(o|od|do|po|pred|okolo|k|ku|na|medzi|z|zo)(?:\s(?:asi|cca|približne|cirka|necelej))? $", ahead
        )
        if not found:
            # "O 17:00 a 18:00".
            again = r"(?i)(?<!\w)o \d\d?[.:]\d\d(?: hod\.?| h)?(?:,| a| alebo| či| aj) (?:o )?$"
            return "l" if re.search(again, ahead) else ""
        word = found[1].lower()
        return {"pred": "i", "medzi": "i", "na": "a", "o": "l", "po": "l"}.get(word, "g")

    def _clock(self, hour: str, minutes: str | None, case: str, word: str | None = None) -> str:
        """In a case "o deviatej tridsať", and without a preposition "deväť hodín tridsať minút"."""
        has_minutes = minutes and minutes != "00"
        if not case:
            return self._some(hour, "h") + (f" {self._some(minutes, 'min')}" if minutes and has_minutes else "")
        said = self._nth(hour, "f", case)
        if minutes and has_minutes:
            return f"{said} {'nula ' if minutes[0] == '0' else ''}{self._say(minutes)}"
        return said + (f" { {'g': 'hodiny', 'l': 'hodine', 'i': 'hodinou', 'a': 'hodinu'}[case] }" if word else "")

    def _time(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, word = m.groups()
        case = self._clock_case(before(m))
        if RATIO.search(before(m)) or (sign == ":" and not word and SCORE.search(before(m))):
            return None
        if sign != ":" and not word:
            # A price has a comma: "kávička o tretej alebo 15.15".
            is_time = (
                sign == "."
                and minutes[1] in "05"
                and int(minutes) > 12
                and int(hour) > 5
                and not re.search(r"[€$%°=+]|(?i:eur|kurz|bod|priemer|verzi)", before(m) + after(m))
                and not PRICED.search(before(m))
                and not LABEL.search(before(m))
                and not noun(after(m))
            )
            if not case and sign == "." and (is_time or TIMED.search(before(m))) and not VERSION.search(before(m)):
                follows = after(m)
                is_day = int(minutes) in range(1, 13) and re.search(DAY_AHEAD, before(m))
                return (
                    None
                    if is_day or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})|\s?[-–]\s?\d", follows)
                    else self._clock(hour, minutes, "")
                )
            if (
                (
                    sign == ","
                    and (
                        minutes[1] not in "05"
                        or not re.search(r"(?i)(?<!\w)o $", before(m))
                        or GROWTH.search(before(m))
                    )
                )
                or case not in ({"l", "g"} if minutes != "00" else {"l", "g", "a", "i"})
                or VERSION.search(before(m))
            ):
                return None
            if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})|\s?[-–]\s?\d", after(m)) or noun(after(m)):
                return None
            if minutes[1] not in "05" and before(m)[-2:].lower() != "o ":
                return None
        if sign == "," and word and minutes[1] not in "05":
            return None
        if word in {"hodín", "hodin"} and not case:
            word = "h"
        said = self._clock(hour, minutes, case, word)
        return said + ("." if re.search(r"\.$", m[0]) and not re.match(r"\s*\S", after(m)) else "")

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, word, joint, last, last_sign, last_minutes, last_word = m.groups()
        ahead = before(m)
        colon = ":" in {sign, last_sign}
        marked = bool(word or last_word)
        started = bool(re.search(r"(?i)(?<!\w)od(?:\s(?:asi|cca))? $", ahead))
        between = re.search(r"(?i)(?<!\w)medzi $", ahead)
        if joint.strip() == "a" and not between:
            return None
        daily = OPEN_DAY.search(ahead) and int(first) < int(last) and not noun(after(m))
        if (
            not colon
            and not marked
            and not daily
            and not (minutes and last_minutes and sign == "." and (started or between))
            and not self._is_open(m)
        ):
            return None
        if not colon and not (minutes and last_minutes) and not started and not between and not daily:
            is_long = int(first) >= 6 and int(last) >= 12 and int(first) < int(last)
            if not is_long or {word, last_word} & {"hodín", "hodin"}:
                return None
        if "," in {sign, last_sign} and not marked and not daily:
            return None
        if colon and SCORE.search(ahead) and not marked:
            return None
        if between:
            return f"{self._clock(first, minutes, 'i')} a {self._clock(last, last_minutes, 'i', last_word)}"
        lead = "" if started or re.search(r"(?i)(?<!\w)(?:o|do) $", ahead) else "od "
        middle = "až" if re.search(r"(?i)(?<!\w)(?:o|do) $", ahead) else "do"
        return f"{lead}{self._clock(first, minutes, 'g')} {middle} {self._clock(last, last_minutes, 'g', last_word)}"

    @staticmethod
    def _is_open(m: re.Match[str]) -> bool:
        """Whether "16.30-18.00" is of the clock: decimals have a comma."""
        first, sign, minutes, _, _, last, last_sign, last_minutes, _ = m.groups()
        return bool(
            sign == last_sign == "."
            and minutes[1] in "05"
            and last_minutes[1] in "05"
            and (int(first), int(minutes)) < (int(last), int(last_minutes))
            and int(last) > 6
            and not VERSION.search(before(m))
            and not LABEL.search(before(m))
            and not noun(after(m))
        )

    def _from_hour(self, m: re.Match[str]) -> str | None:
        return self._nth(m[1], "f", "g") if re.search(r"(?i)(?<!\w)od $", before(m)) else None

    def _open_hours(self, m: re.Match[str]) -> str | None:
        """Hours without a sign of them: "od 14 do 16 nejde voda", not "od 3 do 12 rokov"."""
        line = re.split(r"[.!?]\s|\n", before(m))[-1]
        follows = after(m)
        thing = re.match(r"\s([^\W\d_]+)", follows)
        if (
            not re.search(r"(?i)(?<!\w)od $", before(m))
            or int(m[1]) == int(m[2])
            or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|%)", follows)
            or (
                thing
                and re.search(
                    r"(?:ov|í|dní|ých|ích|iek|eur|hodín|minút|ôt|ôb|kusov|bodov|kíl|percent|detí|strán|tried)$",
                    thing[1],
                )
            )
            or not (
                OUTAGE.search(line + "|" + re.split(r"[.!?]\s|\n", follows)[0])
                or re.search(rf"(?<!\w){DAY}\\.? od $", line)
            )
        ):
            return None
        return f"{self._nth(m[1], 'f', 'g')} do {self._nth(m[2], 'f', 'g')}"

    def _bare_hour(self, m: re.Match[str]) -> str | None:
        ahead, follows = before(m), after(m)
        if int(m[1]) < 13 and re.search(r"(?i)(?<!\w)(?:o |do |od |po |okolo |už )?pol $", ahead):
            thing = words_after(follows)[:1]
            is_amount = re.match(rf"\s?(?:{UNIT}|{MONEYS})", follows) or (thing and fold(thing[0]) in NOUNS)
            return None if is_amount else self._nth(m[1], "f", "g")
        if re.search(r"(?i)(?<!\w)(?:štvrť|trištvrte|tristvrte|stvrt) na $", ahead):
            return self._say(m[1])
        day = re.match(
            r"\s(?:ráno|rano|večer|vecer|poobede|popoludní|doobeda|dopoludnia|nadránom|v noci)(?!\w)", follows
        )
        case = self._clock_case(ahead)
        if day and case:
            return self._nth(m[1], "f", case)
        if not re.search(r"(?i)(?<!\w)o(?:\s(?:asi|cca))? $", ahead) or GROWTH.search(ahead):
            return None
        word = re.match(r"\s?([^\W\d_]+)", follows)
        ends = re.match(r"\s*(?:$|[.,;!?)\n])", follows)
        return self._nth(m[1], "f", "l") if ends or (word and word[1].lower() in STOP) else None

    def _dotted(self, m: re.Match[str]) -> str | None:
        """An ordinal with its full stop, alone or in a row before one thing."""
        digits, word = m[1], m[2] or m[3]
        # "2. sv. vojna".
        if past := re.match(rf"\s?({LOWER}+)\.\s({LOWER}{{3,}})", after(m)):
            word = past[2] if f"{past[1]}." in AGREE or past[1] == "sv" else word
        ahead = re.sub(r"(?:\s?(?:\d{1,3}|[IVX]+)\.\s?(?:,|a|i|aj|až|alebo|-|–)?\s?)+$", " ", before(m))
        if digits[0] == "0" and len(digits) > 2:
            return None
        if word[0].isdigit():
            kind: tuple[str, str] | None = ("m", "g")
        elif re.fullmatch(MONTH, word):
            kind = self._month_case(word)
            if not is_date(digits, "1") if digits.isdigit() else True:
                return None
        elif word.lower() in STOP:
            if len(digits) > 2 or not before(m).strip() or not digits.isdigit():
                return None
            is_she = re.search(r"\w{2,}la(?: sa)?\s[^.!?\n]{0,15}$", ahead)
            is_day = re.search(r"(?i)(?<!\w)(?:dňa|(?:pondel|utor|štvrt|piat)\w+|sobotu|stredu|nedeľu) $", ahead)
            kind = ("m", "g") if is_day or governor(ahead) == "g" else ("f", "n") if is_she else ("m", "n")
        else:
            kind = single(word, ahead)
            if word.lower().startswith(("rok", "roky")) and digits.endswith("0") and word.lower() != "rok":
                ends = {"rokov": "g", "rokoch": "l", "rokom": "d", "rokmi": "i", "roky": "n", "roku": "g"}
                kind = ("pl", ends.get(word.lower(), "g"))
        gender, case = kind or ("m", "n")
        said = self._nth(digits, gender, case) if digits.isdigit() else self._roman_nth(digits, gender, case)
        if said and re.match(r"[^\W\d_]", after(m)):
            said += " "
        return said

    def _short_after(self, m: re.Match[str]) -> str | None:
        """The noun of an ordinal cut short: "v 1. pol. 20. stor."."""
        forms = DATA["after_nth"][m[2]]
        asked = governor(before(m))
        case = asked if asked in {"g", "d", "i"} else "n"
        if re.search(r"(?i)(?<!\w)(?:na|v|vo|po|o) $", before(m)):
            case = "l"
        elif re.search(r"(?:pol\.|polovic\w+|konc\w+|začiatk\w+|polovice|rok\w*|(?:zač|konc?)\.) $", before(m)) or (
            m[2] in {"NP", "PP"} and re.search(rf"(?<!\w){LOWER}{{4,}} $", before(m))
        ):
            case = "g"
        stop = "." if m[0][-1] == "." and not after(m).strip() else ""
        alone = re.match(r"\s*(?:,|$|\n|výťah|bez )", after(m))
        if m[2] == "p" and not re.search(r"(?:na|z|do) $", before(m)) and not (alone and before(m)[-2:] == ", "):
            return None
        return f"{self._nth(m[1], forms[6], case)} {forms[CASES.index(case)]}{stop}"

    def _king(self, m: re.Match[str]) -> str | None:
        """The number of a ruler has the case of the name."""
        name = re.search(rf"({CAPITAL}{LOWER}+) $", before(m))
        number = from_roman(m[1])
        if not name or roman(number) != m[1]:
            return None
        stop = "." if m[0].endswith(".") and re.match(r"\s*$", after(m)) else ""
        if queen := re.fullmatch(rf"(?:{QUEENS})(a|y|e|i|u|ou)", name[1]):
            case = {"a": "n", "u": "a", "ou": "i"}.get(queen[1], "g")
            return self._nth(number, "f", case) + stop
        if not m[0].endswith(".") or not re.fullmatch(rf"(?:{longest_first(DATA['kings'])})(?:a|ovi|om|u)?", name[1]):
            return None
        case = (
            "g" if name[1].endswith("a") else "d" if name[1].endswith("ovi") else "i" if name[1].endswith("om") else "n"
        )
        return self._nth(number, "m", case) + stop

    def _times_over(self, m: re.Match[str]) -> str:
        """Such as "8-12x"."""
        case = "a" if governor(before(m)) == "a" else "n"
        gap = " " if parse(m[2])[1] else ""
        return f"{self._number(m[1], case=case)} až {self._number(m[2], case=case)}{gap}krát"

    def _count_ending(self, m: re.Match[str]) -> str | None:
        kind, number = COUNT_ENDINGS[m[2]], int(m[1])
        if number < 2 or number > 99:
            return None
        if kind == "men":
            return MEN.get(number) or (STEMS[number] + "i" if number in STEMS else self._say(number))
        # "S 5-timi", and "25tich" has both parts changed.
        if number not in STEMS and number > 20:
            tens = self._say(number - number % 10, "m", kind)
            return f"{tens} {self._say(number % 10, 'm', kind)}"
        return self._say(number, "m", kind)

    def _compound(self, m: re.Match[str]) -> str | None:
        word = m[2] or m[3]
        low = word.lower()
        if not m[2] and low.endswith(("ov", "kov")):
            return None
        if fold(low) in NOUNS or low in STOP or low in UNITS or low.endswith(("ov", "och", "ami")):
            return f"{self._counted(int(m[1]), f' {word}', before(m))} {word}"
        return f"{self._stem(m[1])}{word}"

    @staticmethod
    def _like_room(word: str) -> str:
        """The ending of "izbový" before "byt", "bytu", "byty"."""
        ends = {"byt": "ý", "bytu": "ého", "byte": "om", "byty": "é", "bytov": "ých", "bytom": "ým"}
        return "izbov" + ends.get(word.lower(), "ý")

    def _amount(
        self, first: str, last: str | None, big: str | None, name: list[str], m: re.Match[str], per: str | None
    ) -> str:
        case = governor(before(m)) or "n"
        case = "n" if case == "L" else case
        minus = "mínus " if m[0][0] == "-" else ""
        per = f" {PER[per]}" if per else ""
        joint = " a " if re.search(r"(?i)medzi $", before(m)) else " až "
        head = f"{self._number(first, name[7], case)}{joint}" if last else ""
        main = last or first
        if big:
            said, is_part = self._scaled(main, big, case)
            return f"{minus}{head}{said} {name[1] if is_part else name[3]}{per}"
        whole, decimals = parse(main)
        if decimals and not decimals.strip("0"):
            decimals = ""
        if len(decimals) == 1 and name[0] == "euro" and whole and not last and not MILLIONS.match(after(m)):
            decimals += "0"
        if len(decimals) == 2 and name[0] in {"euro", "koruna", "česká koruna", "dolár"}:
            cents = DATA["cent"]["f" if name[7] == "f" else "n"]
            small = f"{self._say(decimals)} {self._named(cents, int(decimals), '', 'n')}"
            if not whole:
                return f"{minus}{head}{small}{per}"
            return f"{minus}{head}{self._say(whole, name[7], case)} {self._named(name, whole, '', case)} {small}{per}"
        number = self._decimal(whole, decimals, case) if decimals else self._say(whole, name[7], case)
        return f"{minus}{head}{number} {self._named(name, whole, decimals, case)}{per}"

    def _cents(self, digits: str) -> str:
        return f"{self._say(digits)} {self._named(DATA['cent']['n'], int(digits), '', 'n')}"

    @staticmethod
    def _is_price(m: re.Match[str]) -> bool:
        """After a word of prices, or in a list of them: "chlieb 1,80, rožky 0,12"."""
        if PRICED.search(before(m)) or re.match(rf"\s?/\s?(?:{longest_first(PER)})(?!\w)", after(m)):
            return True
        if "." in m[0]:
            return False
        if not re.match(r"\s*(?:$|\n|[,;)]|\.(?:\s|$)|a\s)", after(m)) or not re.search(rf"{LOWER}{{3}} $", before(m)):
            return False
        around = before(m) + m[0] + after(m)
        rows = re.findall(r"(?<![\d.,])\d{1,3},\d\d(?=\s*(?:$|\n|[,;)]|a\s))", around)
        return (len(rows) > 1 or (m[0][-1] in "09" and int(m[1]) < 40)) and not re.search(r"[%°]", around)

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        ahead = before(m)
        if "/" in m[0] and (
            first >= last
            or last not in PARTS
            or RATED.search(ahead)
            or re.search(r"(?i)poschodi\w+\W{0,4}$", ahead)
            or re.search(r"(?i)(?:číslo|č\.?|ul\.?|zásielka|časť|strana|diel) $|\d ?$", ahead)
            or (re.search(rf"(?<!^)(?<![.!?] ){CAPITAL}{LOWER}+ $", ahead) and not re.match(r"\s[a-zľščťž]", after(m)))
        ):
            return None
        case = governor(ahead) or "n"
        case = "l" if case == "L" else case
        follows = f" {UNITS[unit][1]}" if unit else ""
        measured = bool(follows or re.match(rf"\s{LOWER}{{3}}", after(m)))
        if (first, last) == (1, 2) and (whole or measured):
            thing = "" if unit else (words_after(after(m)) or [""])[0].lower()
            gender = UNITS[unit][7] if unit else "f" if whole == "2" and re.search(r"(?:[eyi]|unca)$", thing) else "m"
            return (f"{self._say(whole, gender)} a " if whole else "") + f"pol{follows}"
        if (first, last) in {(1, 4), (3, 4)} and measured and case in "na":
            said = "štvrť" if first == 1 else "tri štvrte"
            return (f"{self._say(whole)} a " if whole else "") + said + follows
        stem = PARTS[last]
        if first == 1:
            said = stem + dict(zip(CASES, ("a", "y", "e", "u", "e", "ou"), strict=True))[case]
        else:
            many = re.sub("ic$", "íc", re.sub("in$", "ín", stem))
            ends = {"n": f"{stem}y" if first < 5 else many, "g": many, "d": f"{stem}ám", "l": f"{stem}ách"}
            ends |= {"a": ends["n"], "i": f"{stem}ami"}
            said = f"{self._say(first, 'f', case)} {ends[case]}"
        return f"{self._say(whole)} a {said}{follows}" if whole else said + follows

    def _month_and_year(self, m: re.Match[str]) -> str | None:
        if re.search(r"(?i)(?:kúpen|vyroben)\w+ $", before(m)):
            return f"v {DATA['in_months'][int(m[1]) - 1]} {self._say(m[2])}"
        if re.search(r"(?i)(?<!\w)(?:na|za|stravné|obdobie|mesiac|nájom|výplata|mzda|platba) $", before(m)):
            return f"{MONTHS[int(m[1]) - 1]} {self._say(m[2])}"
        said = self._date("1", m[1], m[2]) if re.search(r"(?i)(?<!\w)(?:do|od|stk|ek) $", before(m)) else None
        return said.split(" ", 1)[1] if said else None

    def _floor(self, m: re.Match[str]) -> str | None:
        """Such as "4/8 poschodie" and "na 7/7 p."."""
        if int(m[1]) > int(m[2]):
            return None
        forms = DATA["after_nth"]["posch"]
        case = "l" if re.search(r"(?i)(?<!\w)na $", before(m)) else "n"
        of = self._say(m[2], "n", "g")
        lead = "zo" if re.match(SOFT_LEAD["z"], of) else "z"
        return f"{self._nth(m[1], 'n', case)} {forms[CASES.index(case)]} {lead} {of}"

    def _score(self, m: re.Match[str]) -> str:
        parts = [part for part in m.groups() if part]
        return " ".join("jedna" if part == "1" else self._say(part) for part in parts)

    def _named_before(self, m: re.Match[str]) -> str | None:
        """A short form that stands before its number or name, in the case that is asked for."""
        written = m[1]
        forms = DECL.get(written) or DECL.get(written.lower())
        if not forms:
            return None
        # The unit of the number ahead: "3-6 r. 5 ml".
        if written in {"r.", "s.", "str."} and re.search(r"(?<!\d)\d{1,3} ?$", before(m)):
            return None
        case = governor(before(m)) or "n"
        if re.search(r"(?i)(?<!\w)(?:na|v|vo|po|o) $", before(m)):
            case = "l"
        elif written == "r." and before(m).strip():
            case = "g" if case == "n" else case
        return self._like(written, forms[CASES.index("l" if case == "L" else case)]) + " "

    def _class(self, m: re.Match[str]) -> str | None:
        """A class at school: "9.A", "IX.D"."""
        asked = re.search(
            r"(?i)(?<!\w)(?:v|vo|z|zo|do|od|k|ku|zrpš|exkurzi\w|výlet|rozvrh|besiedka"
            r"|žia\w+|učiteľ\w*|rodič\w+|tried[ye]) $",
            before(m),
        )
        way = governor(before(m))
        nth = self._nth if m[1].isdigit() else self._roman_nth
        said = nth(m[1], "f", way if way in {"a", "i"} else "g" if asked else "n")
        return f"{said} {m[2]}" if said else None

    def _house(self, m: re.Match[str]) -> str | None:
        if re.search(rf"(?:{CAPITAL}\w+|(?i:tried[ayeu]|č\.|číslo|dom|do|v|z|zo)) $", before(m)) or after(m).startswith(
            " tried"
        ):
            return f"{self._say(m[1])} {m[2]}"
        return None

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "COVID-19", "A4", "D1", "omega-3"."""
        name, _, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        if re.match(rf"\s?(?:{UNIT}|{MONEYS})", after(m)) and len(name) > 3 and name.islower():
            return None
        if letter in {"V", "W"} and name in {"DC", "AC"}:
            return f"{name} {self._say(digits)} {UNITS[letter][3]}"
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" bodka {self._say(decimals)}"
        return f"{name} {number}" + (f" {letter}" if letter else "")

    @staticmethod
    def _attribute(stem: str, kind: str, word: str) -> str:
        return rhythmic(stem, ATTRIBUTES[kind][word.lower()]) + " "

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, joint, last, big, unit, per = m.groups()
        if first_unit and not unit:
            return None
        ahead = before(m)
        case = governor(ahead)
        between = re.search(r"(?i)medzi $", ahead) and "až" not in joint
        joint = " a " if between else " až "
        if unit:
            case = self._unit_case(case, unit, ahead)
            name = UNITS[unit]
            whole, decimals = parse(last)
            if big:
                said, _ = self._scaled(last, big, case)
                end = f"{said} {name[3]}"
            else:
                end = f"{self._number(last, name[7], case)} {self._named(name, whole, decimals, case)}"
            stop = "." if m[0].endswith(".") and not after(m).strip() else ""
            return f"{self._number(first, name[7], case)}{joint}{end}" + (f" {PER[per]}" if per else "") + stop
        if big:
            return f"{self._number(first)}{joint}{self._scaled(last, big, case or 'n')[0]}"
        if "." in first + last and not re.search(r"\.\d{3}", first + last) and case == "g":
            return None
        low, high = parse(first), parse(last)
        found = noun(after(m))
        # "4 až 6 vajec": both parts have one case.
        if found and found[1] == "g" and not (low[1] or high[1]) and low[0] < 5 <= high[0]:
            if case in {"l", "d", "i"}:
                return f"{self._say(low[0], 'm', case)}{joint}{self._say(high[0], 'm', case)}"
            many = case == "g" or re.search(
                r"(?i)(?<!\w)(?:det(?:i|í|om)|vek|skupin\w*|zväzk\w+|balen\w+|tím\w*) $", ahead
            )
            thing = self._last(after(m))
            gender = (
                "f"
                if re.search(r"(?:hodín|minút|ôb|žien|iet|ác|íc|ek|strán|vajec|miest|detí|korún|kníh)$", thing)
                else "m"
            )
            if not many:
                return f"{self._say(low[0], gender)}{joint}{self._say(high[0])}"
            return f"{self._say(low[0], 'm', 'g')}{joint}{self._say(high[0], 'm', 'g')}"
        ends = [
            self._number(part) if parse(part)[1] else self._counted(parse(part)[0], after(m), ahead)
            for part in (first, last)
        ]
        return joint.join(ends)

    @staticmethod
    def _unit_case(case: str, unit: str, ahead: str) -> str:
        """After "po" a time is locative, an amount is not; "na" and "o" take the form of the nominative."""
        if case == "L":
            return "l" if unit.startswith(("h", "min", "s", "r.", "mes", "týž")) else "n"
        if case == "a" and re.search(r"(?i)(?<!\w)(?:vyše|asi) $", ahead):
            return "n"
        return case or "n"

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        name = UNITS[unit]
        whole, decimals = parse(written)
        if unit == "C" and whole > 400:
            return None
        if unit == "r." and re.fullmatch(YEAR, written):
            return None
        # A house: "Hlavná 21 A".
        if (
            unit == "A"
            and not decimals
            and re.search(rf"(?:{CAPITAL}\w+|č\.|číslo|tried\w|[Zz]o?|[Vv]o?|[Dd]o) $", before(m))
        ):
            return None
        case = self._unit_case(governor(before(m)), unit, before(m))
        if big:
            said, is_part = self._scaled(written, big, case)
            said = f"{said} {name[1] if is_part else name[3]}"
        else:
            said = f"{self._number(written, name[7], case)} {self._named(name, whole, decimals, case)}"
        signed = bool(per) or not re.search(r"[^\W_]\.?$", unit) or "/" in unit
        ends = rf"\s*$|\s+{CAPITAL}" + (r"|\s+[\d(]" if signed else "")
        stop = "." if m[0].endswith(".") and re.match(ends, after(m)) else ""
        return said + (f" {PER[per]}" if per else "") + stop

    def _counted(self, number: int, follows: str, ahead: str) -> str:
        """A count with the case that the noun shows, or else the words before it."""
        asked = governor(ahead)
        if LABEL.search(ahead):
            return self._say(number)
        found = noun(re.sub(rf"^\s(?:prac|kal|pol|čaj|van|{SHORT_AGREE})\.", "", follows))
        if number == 1:
            words = words_after(follows)
            if re.search(r"\d ?\+ ?$", ahead):
                return self._say(1)
            if not words or words[0].lower() in STOP:
                return self._say(1, "m", "n" if asked in {"", "L", "a"} else asked)
            gender, case = single(words[0], ahead) or ("m", "n")
            # "1 vajce": one feminine thing ends in "-e" only where a case is asked for.
            if words[0].lower().endswith("e") and not asked:
                gender, case = "n", "n"
            return self._say(1, "m" if gender == "pl" else gender, case)
        if not found:
            # "Stan pre 3" is for people.
            if (
                re.search(r"(?i)(?<!\w)(?:stan|stôl|stolík|izb\w+|chat\w+|apartmán|večer\w+) pre $", ahead)
                and number > 1
            ):
                return self._say(number, "m", "g")
            if asked and re.match(r"\szo? \d", follows):
                return self._say(number, "m", "n" if asked == "a" else asked)
            return self._say(number, "m", "n" if asked in {"", "L", "a", "l"} and number > 4 else asked.lower() or "n")
        gender, case = found
        if case == "l":
            case = (
                "l"
                if number < 5 or asked in {"g", "l", "L"} or re.search(r"(?:och|ách|ach)$", self._last(follows))
                else "n"
            )
            if number > 4 and asked in {"", "a"} and not re.search(r"(?:och|ách|ach)\W*$", self._last(follows)):
                case = "n"
        elif case == "g":
            case = "g" if number < 5 or asked == "g" else "n"
        elif case == "n":
            case = asked if asked in {"g", "d", "i"} else "n"
            if (
                gender == "p"
                and case == "n"
                and number in STEMS
                and not re.match(rf"\s?{CAPITAL}", follows)
                and self._last(follows).endswith(("i", "ia"))
            ):
                return STEMS[number] + "i"
        return self._say(number, gender, case)

    @staticmethod
    def _last(follows: str) -> str:
        """The first noun-like word, for its ending."""
        for word in words_after(follows):
            if word.lower() in STOP:
                break
            if not re.search(r"(?:[ýyíi]ch)$", word):
                return word.lower()
        return ""

    def _plain(self, m: re.Match[str]) -> str | tuple[str, int]:
        whole, decimals = parse(m[1])
        if re.fullmatch(r"0\d+", m[1]):
            return self._groups(m[1])
        if decimals:
            half = re.match(r"\s(?:rok|hodin|mesiac|týždň|dň|minút)[ay](?!\w)", after(m))
            if decimals == "5" and whole and half:
                return f"{self._say(whole)} a pol"
            return self._decimal(whole, decimals, governor(before(m)))
        if whole > 1 and (part := re.match(r"\s?mili[óo]n[ua](?!\w)", after(m))):
            return self._say(whole * 10**6, "m", governor(before(m)) or "n"), m.end() + part.end()
        # "Od 12 týždňa", "na 12 strane": the full stop is missing.
        word = re.match(rf"(?:\s(?:a|až|alebo|do)\s\d+)?\s({LOWER}+)", after(m))
        if word and word[1] == "diel" and re.search(r"(?i)(?:\.|aspoň|všetkých|najmenej|vyše) $", before(m)):
            word = None
        kind = (
            (SINGLE.get(word[1]) or (word[1] in NTH_WORDS and "m n"))
            if word and 1 < whole < 200 and word[1] not in {"dni", "min", "hod"}
            else None
        )
        if (
            word
            and kind
            and (kind[-1] in "glu" or word[1] in NTH_WORDS)
            and kind[0] != "p"
            and kind != "f g"
            and (whole > 4 or kind != "n g" or governor(before(m)))
        ):
            return self._nth(whole, *(single(word[1], before(m)) or ("m", "n")))
        if not word and len(m[1]) > 6 and m[1].isdigit() and not m[1].endswith("000"):
            return self._groups(m[1])
        # "Po 30, 60 a 90 minútach".
        follows = after(m)
        if (row := re.match(r"(?:(?:,|\s(?:a|i|až|alebo|či))\s\d+(?![\d.,:%]\d))+(?=\s)", follows)) and whole < 1000:
            follows = follows[row.end() :]
        return self._counted(whole, follows, before(m))

    @staticmethod
    def _food(m: re.Match[str]) -> str:
        """Such as "3 pol. lyžice", "250 g hl. múky"."""
        spoon = m[2].lower().startswith("lyž")
        stem = "polievkov" if spoon and m[1].lower() == "pol" else FOOD[m[1].lower()]
        ending = FOOD_ENDS[m[2].lower()]
        if spoon and ending == "ej" and re.search(r"(?<![\d/.,])[2-4] $", before(m)):
            ending = "é"
        return stem + ending + " "

    def _saint(self, m: re.Match[str]) -> str:
        name = m[2]
        women = "|".join(word[:-1] for word in DATA["saints"])
        if woman := re.fullmatch(rf"(?:{women})(a|e|y|i|u|ou|ej)", name):
            ending = {"a": "ä", "u": "ú", "ou": "ou"}.get(woman[1], "ej")
            ending = "á" if ending == "ä" else ending
        elif name.endswith("ovi"):
            ending = "ému"
        elif name.endswith("om"):
            ending = "ým"
        else:
            ending = "ého" if name.endswith("a") else "ý"
        return f"{m[1]}vät{ending} "

    def _title(self, m: re.Match[str]) -> str:
        he, she = TITLES[m[1]]
        names = m[2]
        if re.search(r"(?:ová|ská|cká|ná)(?!\w)", names):
            return self._like(m[1], she) + " "
        if re.search(r"(?:ovej|skej|ckej)(?!\w)", names):
            return self._like(m[1], re.sub("a$", "y", she)) + " "
        if re.search(r"(?:ovou|skou|ckou)(?!\w)", names):
            return self._like(m[1], re.sub("a$", "ou", she)) + " "
        if re.search(r"(?:ovú|skú|ckú)(?!\w)", names):
            return self._like(m[1], re.sub("a$", "u", she)) + " "
        # "Od p. Nováka", "s Ing. Novákom", "Kpt. Jaroša 7".
        bent = {"magister": "magistr"}.get(he, he)
        last = names.split()[-1].lower()
        is_street = re.match(r" \d", after(m)[len(names) :]) and re.search(
            r"(?:^|[,(] |(?i:ul|ulic\w|nám|námest\w+)\.? )$", before(m)
        )
        if last.endswith("ovi"):
            return self._like(m[1], f"{bent}ovi") + " "
        if last.endswith("om") and governor(before(m)) in {"i", "l", "L"}:
            return self._like(m[1], f"{bent}om") + " "
        if (last.endswith(("a", "u")) and governor(before(m)) in {"g", "a"}) or (last.endswith("a") and is_street):
            return self._like(m[1], f"{bent}a") + " "
        return self._like(m[1], he) + " "

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if "." in written else None)
        if said is None:
            return None
        ends = written.lower() in {ender.lower() for ender in ENDERS} and re.match(
            rf"\s*(?:$|\n|[“\")]*\s+(?:{CAPITAL}|„))", after(m)
        )
        return self._like(written, said) + ("." if ends else "")
