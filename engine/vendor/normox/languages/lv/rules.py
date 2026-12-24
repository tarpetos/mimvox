"""Latvian: an ordinal has a definite ending that agrees with the noun after it, and 1 to 9 decline with theirs."""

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
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER, PAR, WORDS = (DATA[name] for name in ("units", "money", "big", "per", "par", "words"))
PREPOSITIONS, STOP, SKIP = DATA["prepositions"], set(DATA["stop"]), tuple(DATA["skip"])
ORDINAL_SHORT, DAYS, ENGLISH, ENDERS = DATA["ordinal_short"], DATA["days"], DATA["english"], set(DATA["enders"])
STEMS, MANY = DATA["decl"]["stems"], DATA["decl"]["many"]
MONTH_SHORT = DATA["month_short"]
MONTHS = [
    *("janvāris", "februāris", "marts", "aprīlis", "maijs", "jūnijs"),
    *("jūlijs", "augusts", "septembris", "oktobris", "novembris", "decembris"),
]


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{'|'.join(DATA[kind])})(?!\w){rest}$")


# A number: "1.200.000", "1 200 000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[a-zāčēģīķļņšūž\d(,;:/)+]))?"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º˚²³″])|(?![\w²³&]|-\w|\.\w| (?:un|and) [A-Z](?!\w)))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or (name.isupper() and len(name) > 2))}|Ls)"
MONEYS = rf"(?:{longest_first(MONEY)})(?!\w|-[^\W\d_])"
BIGS = rf"(?:{longest_first(BIG)})(?!['’]?\w|(?<=[kK])-[^\W\d_])"
PERS = rf"(?:\.?\s?(?:/|(?=mēn))\s?({longest_first({**PER, **PAR})})(?!\w))?"
# People named by what happened to them: "ieslodzītos" is no "in".
WHO = re.compile(r"(?:ieslodzīt|ievainot|cietuš|bojāgājuš|apsūdzēt|aizturēt|notiesāt|inficēt|\w{3,}āk|pēdēj|pirm)os")
# "105cm, 80cm un 58cm platumā": the noun belongs to all of them.
WIDTHS = re.compile(rf"(?:(?:,| un| vai) {N}\s?(?:{UNIT})){{1,4}} (?:plat|gar|augst|dziļ|biez|attāl)(?:um|)[āa]?(?!\w)")
HEADS = re.compile(rf"\s(?:{'|'.join(DATA['heads'])})")
# "5 metrus garš": such an adjective takes the accusative.
LONG = re.compile(
    r"\s(?:gar(?:š|[āaiu]s?|ais|o|os|am|ai|ie|āk\w*)(?!\w)|(?:plat(?!īb)|augst|dziļ|biez|smag|vec|liel|tāl)(?!um)\w*)"
)
MONTH_STEM = "(?:" + "|".join(DATA["month_stems"]) + ")"
# A month in any case: "maijā", "maija", "maijam", "maiju", "maijs", "aprīlis", "aprīlī".
MONTH = rf"((?i:{MONTH_STEM}))(is|im|am|s|a|ā|ī|i|u)(?!\w)"
SHORT_MONTH = rf"((?i:{longest_first(MONTH_SHORT)}))(?!\w)\.?"
YEAR = r"(?:1\d|20)\d\d"
LETTER_DAY = "(?:P|O|T|C|Pk|Sv|S)"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = r"(?i:pulksten|plkst\.?|pulkst\.?|plk\.|pl\.|pl(?=\s\d\d?[.:]\d\d)):?\s?"
AND = r"(?:\s?[-–—]\s?|,\s?|\s?/\s?|,?\s(?:un|vai|līdz|un līdz|kā arī)\s)"
WORD = r"[^\W\d_]+"
SCORE = near("score", r"[^.!?\n]{0,40}")
SCORE_AFTER = re.compile(r"[^.!?\n]{0,12}(?<!\w)(?:uzvar\w*|zaudē\w*|pret|setos|spēlēs)(?!\w)")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:ir|nr|numurs)\b[^\w\n]{0,3})?")
PHONE = near("phone", r"[^\w\n]{0,3}(?:(?:ir|uz|pa|nr|numurs|numuru)\b[^\w\n]{0,3}){0,2}")
CALL = near("call", r"[^\w\n]{1,3}(?:(?:uz|pa|numuru|palīdzību)\s)?")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"(?i)\W{{0,3}}(?:{'|'.join(DATA['screen'])})(?!\w)")
# The digits and stops of earlier times may stand between: "Vilciens no Rīgas 7.12, Daugavpilī 10.38".
TRAVEL = near("travel", r"(?:[^.!?\n]|(?<=\d)\.|\.(?=\d)){0,70}")
BEATEN = near("beaten", r"(?:[^.!?\n]|(?<=\d)\.(?=\d)){0,50}")
COOK = near("cook", r"[^.!?\n\d]{0,25}")
COLD = near("cold", r"[^.!?\n]{0,40}")
COLD_AFTER = re.compile(rf"(?i)[^.!?\n]{{0,30}}(?<!\w)(?:{'|'.join(DATA['cold'])})(?!\w)")
RACE = near("race", r"[^.!?\n]{0,30}")
TIME = near("time", r"[^.!?\n\d]{0,30}")
STREET = re.compile(
    r"(?i)(?<!\w)(?:iel(?:a|ā|as|u|ai)|iela\.|maģistrāl\w+|prospekt\w*|bulvār\w*|gatv\w+|šosej\w+|laukum\w+|līnij\w+) $"
)
ADVERBS = longest_first(DATA["adverbs"])
GOVERNOR = re.compile(rf"(?i)(?:^|[^\w])({longest_first(PREPOSITIONS)})\s+(?:(?:{ADVERBS})\s*)*$")
VERB = re.compile(
    r"(?i)(?<!\w)(?!maksas?(?!\w)|maksājum|skrējien|braucien|pirkum|ieguldījum|izdevum|ēdien|dzērien|zaudējum)"
    rf"(?:(?:ne)?(?:{'|'.join(DATA['verbs'])})|({longest_first(DATA['be'])})(?!\w))\w*"
)
# "Lielākā", "pēdējā": an adjective ahead of a nominative, while "gadā" and "vietā" are nouns.
LONG_FORM = re.compile(
    r"(?:āk|isk|šķ|īg|ēj|āl|īv|jaun|vec|liel|maz|lab|galven|kopēj|zem|augst|gar|īs|balt|meln|sarkan|brīv|pilnā)ā$"
)
PASSIVE = ("ti", "ts", "ta", "tas", "āms", "ams", "āmi", "ami", "āma", "ama")
ROW = re.compile(
    rf"(?<=\s){N}\s?(?:{UNIT}|{MONEYS})\.?(?:(?:\s{WORD}){{0,2}} (?:un|vai)|(?:\s{WORD}(?<=[uasei])){{0,2}},) $"
)
LIMITED = re.compile(
    r"(?i)(?<!\w)(?:pēdēj|nepiln|pirm|turpmāk|nākam|iepriekšēj|atlikuš|kād|š|vis|atvēlēt|piešķirt|paredzēt|plānot)"
    r"\w*(?:iem|ām|īm) $"
)
SURE = re.compile(r"(?:[:=>|(–-]\s?|^\s*)$")
AFTER_NO = re.compile(r"(?i)(?<!\w)no (?:plkst\.? ?|pulksten )?$")
KINGS = re.compile(rf"(?<!\w)(?:{'|'.join(DATA['kings'])})\w*\s$")
WEEKDAY = re.compile(
    r"(?i)(?<!\w)(?:(?:pirmdien|otrdien|trešdien|ceturtdien|piektdien|sestdien|svētdien)\w*"
    r"|(?:pirm|otr|treš|ceturt|piekt|sest|svēt)d\.)[, (]*$"
)
# Days of a feast or a sale, where "27.12" is no time and no decimal number.
DATE_NEAR = re.compile(
    r"(?i)(?<!\w)(?:dzimšanas dien|svētk|svinē|akcij|spēkā|derīg|tiekamies|tikšan|ballīt|koncert|termiņ|kāz|atnāk"
    r"|notik|atvaļināj|slēgts|brīvdien|pasākum|ierodas|ieradīs)\w*[^.!?\n\d]{0,20}(?:\d\d?\.\d\d\.? (?:un|vai|līdz) )?$"
)
OPENED = re.compile(
    r"(?:(?i:laiks|laiki|laikā|strādā\w*|atvērt\w*|dienās|dienām|\bdien)[^.!?\n\d]{0,20}"
    r"|(?<!\w)(?:Pk|Sv|[POTCS])[.:]{0,2} ?)$"
)
# An hour in such words needs no "plkst.": "būšu ap 19", "no 14 līdz 16 nebūs ūdens".
AWAITED = re.compile(
    r"(?i)(?<!\w)(?:būšu|būsim|būs|nebūšu|atnāk\w*|atnāc\w*|nāc|nāciet|tiekamies|satiekamies|atbrauk\w*"
    r"|atbrauc\w*|gaid\w+"
    r"|(?:ne)?strādā\w*|pasākum\w*|nodarbīb\w*|notiek|notiks|atvērts|mājās|zvan\w*|piezvan\w*|tel\.|tālr\.|rīt"
    r"|šodien|vakarā)[^.!?\n\d]{0,20}\s(?:ap|pēc|līdz|no|pirms) $"
)
OUTAGE = re.compile(r"\s(?:nebūs|nav|nestrādā\w*|slēgts|slēgta|izslēg\w+|atslēg\w+|brīvs|būšu|esmu)(?!\w)")
AGED = re.compile(
    r"(?i)(?<!\w)(?:tēt|tēv|mamm|mām|vecmām|vecmamm|vectēv|vīram|sievai|onkul|krustmāt|meit|dēl|puik|zēn|meiten"
    r"|bērn|sieviet|vīriet|suns|kaķ|mazmeit|mazdēl|jauniet|skolniec|brāl|mās|draug)\w*"
    r"[^.!?\n]{0,20}$|(?:^|, )no $"
)
# "Maize 1,80": a price without its sign.
PRICED = re.compile(
    r"(?i)(?<!\w)(?:cena(?: no| tikai)?|maksā(?: tikai)?|kopā|summa|parād\w*|samaksāj\w+|ieskaitīj\w+|pārskaitīj\w+"
    r"|iedev\w*|atdev\w*|no tikai|benzīns|dīzelis)[ :]{1,2}$"
)
DRIVES = re.compile(r"(?i)(?<!\w)(?:brauc|ilgst|lido|iet|gaidīj\w+|ceļoj\w+)(?: apm\.| apmēram| aptuveni| tikai)? $")
RINGS = re.compile(r"(?i)(?<!\w)(?:(?:pie)?zvan|rakst|whatsapp|sazin|sūt\w* sms)\w*[^.!?\n\d]{0,30}$")
MEASURES = re.compile(
    r"(?i)(?<!\w)(?:svar|gar|augst|plat|dziļ|vidēj|koef|kurs|indeks|attiec|likm|faktor|laik|pant|punkt)"
)
CAPITALS = re.compile(rf"(?i)(?:{'|'.join(DATA['capitals'])})")
HAPPENED = re.compile(
    r"(?<!\w)(?:sākās|beidzās|notika|norisinājās|dzimis|dzimusi|miris|mirusi|piedzima|nomira|dibinā\w+|celt[as]?"
    r"|uzcelt[as]?"
    r"|būvēt[as]?|izdot[as]?) $"
)
# "Publicēts: 5.03.2021" is on that day.
DONE = re.compile(r"(?:[ēoīā]t[sai]|(?i:datēts)):? $")
# "2010. gada 5. oktobra noteikumi".
PAPER = re.compile(r"\s?(?:not\.|noteikum|rīkojum|lēmum|likum|līgum|protokol|vēstul|pavēl|redakcij)")
ERA = r"p\.\s?m\.\s?ē\.|pr\.\s?Kr\.|pēc Kr\.|m\.\s?ē\."
ROMAN_MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
# A short form that is no word of the language, unread as it may be: its stop ends no sentence.
SHORTENED = re.compile(r"(?<![\w.])(?!(?:kad|tad|daudz|vajag)\.)[a-zāčēģīķļņōŗšūž]{1,9}[bcčdfgģhkķlļpvzž]\.\s$")
PARTS = re.compile(rf"\s?({'|'.join(DATA['part'])})(i|u|es|as)(?!\w)")
FEMININE_IS, COUNTED_AS, COUNTED_U = (set(DATA[name]) for name in ("feminine_is", "counted_as", "counted_u"))
OWNERS = {"mūsu", "jūsu", "savu", "savas", "viņu", "viņa", "viņas", "šīs", "šī", "tās", "tā", "to"}
DEFINITE_AS = re.compile(r"(?:[īāēo]t|uš|oš|[āa]m|šķ|ār|pirm|zaļ|plaš|gard|sen|vesel|zil)ās$")
YEAR_FORMS = {"L": ("ajā", "gadā"), "G": ("ā", "gada"), "D": ("ajam", "gadam"), "A": ("o", "gadu")}
EVENT = re.compile(r"(?i)(?<!\w)(?:lepnum|konkurs|festivāl|kaus|čempionāt|forum|turnīr)(?:s|a) $")
ENGLISH_MONTH = "January|February|March|April|May|June|July|August|September|October|November|December"
DOLLARS = {"au": "Austrālijas", "ca": "Kanādas", "nz": "Jaunzēlandes", "us": "ASV", "hk": "Honkongas"}
DEGREES = {"tik", "ļoti", "pārsvarā", "pavisam", "savstarpēji", "gandrīz", "vienlīdz"}
ADJECTIVE = re.compile(r"(?:t(?:i|as|us|u)|os|iem|[āē]m|ās)$")
GENITIVE_AS = re.compile(r"(?:šanas|ības|ijas|ūras|tātes)$")
GENITIVE_S = {"asins", "akmens", "mēness", "ūdens", "sāls", "valsts", "nakts", "sirds"}
# "Pirmajās divās grupas spēlēs", "visi četri": the word ahead shows the form.
LEADING = re.compile(
    r"(?i)(?<!\w)(?:\w+aj(os|ās|iem|ām)|(šie|tie|visi|abi|\w+(?:āk|ēj)ie)|(šīs|tās|visas|abas|pārējās)) $"
)
# "Šo divu", "labāko četru": the word ahead is in the genitive with the count.
PURPOSE = re.compile(
    r"(?: [a-zāčēģīķļņōŗšūž]+){0,3} [a-zāčēģīķļņōŗšūž]+u [a-zāčēģīķļņōŗšūž]+(?:šan(?:u|ai|as|ā|os)|vērtībā)(?!\w)"
)
OLD = re.compile(r" (?:gadu (?:vec|sen|ilg)|cilvēku liel|metru (?:augst|dziļ|gar))(?!um)")
ABOUT = re.compile(r"(?i)(?<!\w)(?:aptuveni|apmēram|ap|pirms|nekā|gandrīz|vismaz|pat|teju|kādus|ir) $")
SIZE = re.compile(
    r" (?:(?:gadu|metru|kilometru|cilvēku|eiro|latu) )?(?:augstum|dziļum|garum|attālum|vecum|tālum|vērtīb|apmēr)"
)
OF_THESE = re.compile(
    r"(?i)(?<!\w)(?:šo|to|abu|visu|jebkuru|(?:pirm|slaven|līdzīg|\w+(?:āk|ēj|īg|am|[īēā]t|uš|oš))o) $"
)
# What the words before a count ask for, counted in web text where writers spelled the number out.
ASKS_ACCUSATIVE = re.compile(
    rf"(?:{'|'.join(DATA['accusative'])}|\w{{3,}}(?:ot|iet|[āē]t|edz|egt|jis|jusi)|(?!probl|sist|sh)\w{{2,}}ēma)$"
)
ASKS_NOMINATIVE = re.compile(rf"(?:{'|'.join(DATA['nominative'])}|\w{{2,}}(?:[ēāīo]ti|[āīē]jās|jami))$")
DONE_BY = re.compile(
    r"(?<!\w)(?!(?:no)?balsoj|atbild|norād|dzīvoj|uzskat|piekri|atbalst|atrad|stāvēj|bij)"
    r"\w{3,}(?:[āēīo]ja|[āēīo]j(?:is|usi|uši|ušas))(?: jau| vēl| aptuveni| vismaz| gandrīz)? $"
)
PEOPLE = re.compile(r"iedzīvotāj|aptauj|respondent|vēlētāj|deputāt|cilvēk|skolēn|dalībniek|uzņēm|sievie|vīrie")
NO_NOUN = re.compile(r"\s*(?:$|[^\w\s]|\d)")
BIBLE = re.compile(
    r"(?<!\w)(?:Mateja|Marka|Lūkas|Jāņa|Romiešiem|Korintiešiem|Psalm\w+|Ps\.|Mt\.?|Mk\.?|Lk\.?|Jņ\.?|Pēt\.?"
    r"|Kor\.?|Tim\.?"
    r"|Rom\.?|Atkl\.?|Jesajas|Sal\. ?pam\.?|Ebr\.?|Gal\.?|Ef\.?|evaņģēlij\w+|Ap\. ?d\.?) (?:[\d:,;\s–-]*[;,] ?)?$"
)
ROMAN_NOUN = re.compile("|".join(DATA["roman"]))
BARE_ENGLISH = set(ENGLISH["words"])
SITES = r"lv|com|net|org|info|eu|lt|ee|ru|io|edu|gov|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"

PREFIXES = ["", "vien", "div", "trīs", "četr", "piec", "seš", "septiņ", "astoņ", "deviņ"]
ORDINALS = ["", "pirm", "otr", "treš", "ceturt", "piekt", "sest", "septīt", "astot", "devīt", "desmit"]
ONE = {
    "m": {"N": "s", "G": "a", "D": "am", "A": "u", "L": "ā"},
    "f": {"N": "a", "G": "as", "D": "ai", "A": "u", "L": "ā"},
}
COUNTS = {
    "m": {"N": "i", "G": "u", "D": "iem", "A": "us", "L": "os"},
    "f": {"N": "as", "G": "u", "D": "ām", "A": "as", "L": "ās"},
}
THREE = {"m": {"N": "trīs", "G": "triju", "D": "trim", "A": "trīs", "L": "trijos"}}
THREE["f"] = THREE["m"] | {"L": "trijās"}
# The endings of the declensions, one and many, by the end of the nominative.
DECLENSIONS = {
    "is": ({"N": "is", "G": "a", "D": "im", "A": "i", "L": "ī"}, COUNTS["m"]),
    "s": (ONE["m"], COUNTS["m"]),
    "a": ({"N": "a", "G": "as", "D": "ai", "A": "u", "L": "ā"}, COUNTS["f"]),
    "e": ({"N": "e", "G": "es", "D": "ei", "A": "i", "L": "ē"}, {"N": "es", "G": "u", "D": "ēm", "A": "es", "L": "ēs"}),
}
DEFINITE = {
    ("m", False): {"N": "ais", "G": "ā", "D": "ajam", "A": "o", "L": "ajā"},
    ("f", False): {"N": "ā", "G": "ās", "D": "ajai", "A": "o", "L": "ajā"},
}
SIZES = [(10**12, "triljons"), (10**9, "miljards"), (10**6, "miljons"), (1000, "tūkstotis")]
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
SUMS = (
    dict.fromkeys("-−–", "mīnus")
    | dict.fromkeys("xX×*", "reiz")
    | dict.fromkeys("÷/:", "dalīts ar")
    | {"+": "plus", "=": "ir", "≈": "aptuveni", ">": "lielāks par", "<": "mazāks par"}
    | {"≥": "lielāks vai vienāds ar", "≤": "mazāks vai vienāds ar"}
)
# What people write after the digits of an ordinal: "90-tie", "5-ais", "1ā".
WRITTEN_ENDINGS = {
    "ais", "ā", "ās", "ajam", "ajai", "o", "ajā", "ie", "os", "ajiem", "ajos", "ajām", "ajās", "am",
}  # fmt: skip
SHORT_ENDINGS = longest_first(first + ending for ending in WRITTEN_ENDINGS for first in ("", "t", "š", "m", "r"))


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 70]


def is_one(number: int) -> bool:
    return number % 10 == 1 and number % 100 != 11


def is_round(number: int) -> bool:
    """10 to 19 and whole tens do not decline, and the noun after them may be in the genitive."""
    return number % 10 == 0 or 10 < number % 100 < 20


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


def last_of(written: str) -> int:
    """The number that the noun agrees with: the decimals, where there are some."""
    whole, decimals = parse(written)
    return int(decimals) if decimals else whole


def gender_of(name: str) -> str:
    return "f" if name.partition(" ")[0][-1] in "ae" else "m"


def decline(name: str, case: str, *, many: bool = False) -> str:
    """A noun in a case. The words after the first stay: "kilometri stundā"."""
    first, space, rest = name.partition(" ")
    if first == "eiro":
        return name
    if first in {"darba", "svara"}:
        return f"{first} {decline(rest, case, many=many)}"
    end = "is" if first.endswith("is") else first[-1]
    stem = first.removesuffix(end)
    if end == "is" and (many or case == "G"):
        stem = STEMS.get(first, stem)
    if many and case == "G" and first in MANY:
        return MANY[first] + space + rest
    return stem + DECLENSIONS[end][many][case] + space + rest


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands in an English sentence: names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead} {follows}".lower()
    words = re.findall(r"[a-z']+", around)
    return not re.search("[āčēģīķļņšūž]", around) and sum(word in BARE_ENGLISH for word in words) > 1


def next_words(text: str) -> list[str]:
    """The words right after a place, up to the next sign or number."""
    return re.findall(WORD, re.split(r"[^\w\s-]|\d|\s-+\s", text)[0])[:5]


def head(words: list[str]) -> str:
    """The noun that a number agrees with, past the genitives in front of it: "2. pasaules karš"."""
    at = 0
    while at + 1 < len(words) and at < 3:
        low = words[at].lower()
        named = words[at][0].isupper() and not re.match("saeim|gad|klas", low) and re.search("(?:as|es|a|u|s)$", low)
        of = low in DATA["of"] and not re.match("laik|sākum|beig|gait", words[at + 1].lower())
        if not (of or low.startswith(SKIP) or (named and words[at + 1][0].islower())) or words[at + 1].lower() in STOP:
            break
        at += 1
    return words[at] if words else ""


def ordinal_ending(words: list[str], number: int = 0) -> str | None:
    """The definite ending that goes with the noun after an ordinal: "2. klasē", "1. maijā", "90. gados"."""
    if not words or words[0].lower() in STOP:
        return None
    word = head(words).lower()
    follows = words[words.index(head(words)) + 1 :][:1]
    then = follows[0].lower() if follows else ""
    if word in DATA["feminine_s"]:
        return "ā"
    # Adjectives with a definite ending of their own.
    if word.endswith("ās") and then.endswith(("as", "es")):
        return "ās"
    if word.endswith("ā") and LONG_FORM.search(word) and re.search("[^aei][ae]$", then) and then not in STOP:
        return "ā"
    if word.endswith("os") and then.endswith("us"):
        return "os"
    if word in {"gadi", "svētki"} or (word.endswith("i") and number and then.endswith("i")):
        return "ie"
    table = {
        "iem": "ajiem",
        "ajos": "ajos",
        "ām": "ajām",
        "ēm": "ajām",
        "īm": "ajām",
        "am": "ajam",
        "im": "ajam",
        "um": "ajam",
        "ās": "ajās",
        "ēs": "ajās",
        "īs": "ajās",
        "os": "ajos",
        "as": "ās",
        "es": "ās",
        "ie": "ie",
        "ai": "ajai",
        "ei": "ajai",
        "ij": "ajai",
        "ā": "ajā",
        "ē": "ajā",
        "ī": "ajā",
        "ū": "ajā",
        "a": "ā",
        "e": "ā",
        "u": "o",
        "i": "o",
        "o": "o",
    }
    if word.endswith("us"):
        return "ais" if word in {"tirgus", "alus", "ledus", "vidus"} else "os"
    for size in (3, 2, 1):
        if ending := table.get(word[-size:]):
            return ending
    return "ais"


def many_form(words: list[str], cases: str) -> tuple[str, str | None]:
    """The gender and the case of the noun after two and more, past the genitives and adverbs in front of it.

    "divi nāves gadījumi", "diviem mākslas kritiķiem", but "divu gadu pieredze" and "divas grāmatas bērniem".
    """
    given = cases in {"GD", "AD", "DD"}
    form: tuple[str, str | None] = ("m", None)
    lows = [word.lower() for word in words]
    # "Divas no šīm valstīm", "divas ar pusi stundas": the noun shows only the gender.
    if lows[0] == "no" or lows[:2] == ["ar", "pusi"]:
        feminine = re.search(r"^(?:no (?:\w+[āē]m)|ar pusi (?:\w+[ae]s|\w+[āē]m))(?!\w)", " ".join(lows))
        return ("f" if feminine else "m"), None
    for at, low in enumerate(lows):
        # "Vecuma un meistarības grupās".
        if low[-1] in "au" and low not in COUNTED_U and re.match(r"un \w+[aus] \w", " ".join(lows[at + 1 :])):
            continue
        # "888 Casino spēles".
        if not at and words[0][0].isupper() and low.endswith("o"):
            break
        then = lows[at + 1] if at + 1 < len(lows) and lows[at + 1] not in STOP else ""
        # The first word further on that is no genitive.
        later = next(
            (word for word in lows[at + 1 : at + 5] if word[-1] not in "aāuon" and word[-2:] not in ("as", "es")), ""
        )
        noun = later not in STOP and re.search(r"(?:[^aeīē]i|us|os|[^j]ās|[iu]jās|ēs|iem|[āē]m)$", later)
        if (
            low in OWNERS
            or low in DEGREES
            or low.endswith("āk")
            or (low in GENITIVE_S and then)
            or (at and low == "un" and then and lows[at - 1][-1] in "asu")
        ):
            continue
        if low in STOP or words[at][1:].isupper():
            break
        if low in FEMININE_IS or low.endswith("valstis"):
            return "f", "N"
        if low.endswith("us"):
            return "m", "A"
        if low.endswith(("iem", "ām", "ēm", "īm")):
            # "Divas grāmatas bērniem" has its own noun already.
            return form if form[1] == "N" and not given else ("m" if low.endswith("iem") else "f", "D")
        if low.endswith("os"):
            if given:
                return form
            # "5500 privātos Danske klientus".
            near_by = then.endswith(("us", "os")) or (words[at + 1 : at + 2] and words[at + 1][0].isupper())
            return "m", "A" if near_by and any(word.endswith("us") for word in lows[at + 1 : at + 4]) else "L"
        if low.endswith("šanās") and then:
            continue
        # "Sony 6 sarkanā mirgošanas kods" is no count.
        if at and low.endswith("šanas") and lows[at - 1].endswith("ā") and re.search("[^aeiāēīu]s$", then):
            break
        if re.search("(?:ties|sies|[āēīo]ja)$", low):
            break
        if low.endswith(("ās", "ēs", "īs")):
            if re.search("[āēīo]jās$", low) and not LONG_FORM.search(low[:-1]):
                break
            if LONG_FORM.search(low[:-1]) and noun and re.search("(?:[^t]i|us|iem)$", later):
                continue
            definite = not low.endswith("ajās") and (LONG_FORM.search(low[:-1]) or DEFINITE_AS.search(low))
            if definite and (
                re.search(r"[ae]s(?!\w)", " ".join(lows[at + 1 :])) or not (then or DEFINITE_AS.search(low))
            ):
                return "f", "N"
            return form if given and form[1] else ("f", "L")
        if low.endswith("ie"):
            return "m", "N"
        if low.endswith("i"):
            if (given and then) or (low.endswith(("ski", "īgi", "ēji", "āri")) and ADJECTIVE.search(then)):
                continue
            return form if given and form[1] else ("m", "A" if then.endswith("us") else "N")
        if low.endswith(("as", "es")):
            if given and low in COUNTED_AS and not noun and not form[1]:
                return "f", "D"
            if (given and then) or (low not in COUNTED_AS and noun and then != "un" and then):
                continue
            owner = low.startswith(SKIP) or low in DATA["of"] or GENITIVE_AS.search(low)
            if owner and then.endswith("u"):
                continue
            tail = low.endswith("šanas") or (GENITIVE_AS.search(low) and re.search("[^j]a$", then))
            return form if form[1] and (given or tail) else ("f", "N")
        if low.endswith("u"):
            form = form if form[1] else ("m", "G")
            if (
                (
                    low in COUNTED_U
                    and not (low == "gadu" and re.match("desmit|simt|tūkst", then))
                    # "25 vecāko klašu skolēni".
                    and not (at and lows[at - 1].endswith("āko") and then.endswith("i"))
                )
                or not then
                or (not given and later != then and re.search("(?:os|[āēī]s|iem|[āē]m)$", later))
            ):
                return form
            continue
        if not (low.endswith(("a", "ā", "o")) and then):
            break
    return form


def count_form(words: list[str], number: int, cases: str = "UU") -> tuple[str, str | None]:
    """The gender and the case that the noun after a count shows, None where it shows no case."""
    # "EU" and "NBA" show no case.
    words = [word for word in words if word.lower() not in DATA["adverbs_after"] and not word[1:].isupper()]
    if words and not is_one(number) and words[0].lower() in {"no", "ar", *OWNERS, *DEGREES}:
        return many_form(words, cases)
    if not words or words[0].lower() in STOP or words[0].lower() in DATA["rates"]:
        return "m", None
    if words[0].lower() in DATA["same"] or words[0] in {"a", "e"}:
        return "m", None
    if words[0].lower() in {"diena", "stunda", "nedēļa"}:
        return "f", "N"
    if not is_one(number):
        return ("m", "A") if WHO.fullmatch(words[0].lower()) else many_form(words, cases)
    word = head(words).lower()
    at = words.index(head(words))
    # After two and more a genitive like "metāla" can only belong to the next word.
    while not is_one(number) and word.endswith("a") and at + 1 < len(words) and words[at + 1].lower() not in STOP:
        at += 1
        word = words[at].lower()
    then = words[at + 1].lower() if at + 1 < len(words) else ""
    # "7 kalnu slēpotāji", but "7 dienu ceļojumi".
    if word.endswith("u") and not is_one(number) and word not in DATA["measures"] and re.search("(?:i|us|iem)$", then):
        word, then = then, ""
    if word.endswith("ās") and re.match(r"(?:\w+ās |darba )*\w+[ae]s(?!\w)", " ".join(words[at + 1 :]).lower()):
        return "f", "N"
    if not is_one(number) and WHO.fullmatch(word):
        return "m", "A"
    if not is_one(number) and word.endswith("o") and then.endswith("u"):
        return "m", "G"
    if (word.endswith(("os", "i"))) and then.endswith("us"):
        return "m", "A"
    if is_one(number):
        if number == 1 and word == "cilvēki":
            return "m", "N"
        if word in DATA["feminine_s"]:
            return "f", "N"
        if word.endswith("ā") and LONG_FORM.search(word) and re.search("[^aei][ae]$", then) and then not in STOP:
            return "f", "N"
        if word.endswith(("i", "ie")) and number > 1 and not word.endswith(("ti", "di")):
            return "m", "N"
        ends = {"as": "fG", "es": "fG", "am": "mD", "im": "mD", "um": "mD", "ai": "fD", "ei": "fD", "iem": "mN"}
        ends |= {"ām": "fD", "ēm": "fD"}
        ends |= {"a": "fN", "e": "fN", "u": "mA", "i": "mA", "ā": "mL", "ē": "fL", "ī": "mL", "s": "mN", "š": "mN"}
    else:
        ends = {"iem": "mD", "ām": "fD", "ēm": "fD", "īm": "fD", "ās": "fL", "ēs": "fL", "īs": "fL", "os": "mL"}
        ends |= {
            "us": "mA",
            "as": "fN",
            "es": "fN",
            "am": "fD",
            "em": "fD",
            "ie": "mN",
            "i": "mN",
            "u": "mG",
        }
    if not is_one(number) and word in DATA["feminine_is"]:
        return "f", "N"
    for size in (3, 2, 1):
        if found := ends.get(word[-size:]):
            return found[0], found[1]
    return "m", None


def governed(text: str, learned: bool = True) -> str:
    """The case that the words before a place ask for, one letter for one thing and one for many.

    "NN" is a sure nominative, "UU" nominative or accusative. The words that only the counts of web text
    know stay out where "learned" is off: "Windows 7" is a name and shows no case.
    """
    text = re.sub(r"(?<=\s)[-−–+]$", "", text)
    if found := GOVERNOR.search(text):
        return PREPOSITIONS[found[1].lower()]
    if re.search(r"(?i)(?<!\w)starp \S+(?: \S+)? un $", text):
        return "AD"
    # "ar 70 ZS un 86 ZS": both have the same governor.
    if row := ROW.search(text):
        return governed(text[: row.start()])
    if LIMITED.search(text) or re.search(r"(?:[ae]i|am|iem|[āē]m) jeb $", text):
        return "DD"
    clause = re.split(r"[.!?;(\n]|, | [-–—] ", text)[-1][-50:]
    if re.search(r"[:=|]\s?$", text):
        return "NN"
    for word in reversed(re.findall(r"\w+", clause.lower())[-5:]) if learned else ():
        if ASKS_ACCUSATIVE.match(word):
            return "AA"
        if ASKS_NOMINATIVE.match(word):
            return "NN"
        if word in PREPOSITIONS or word in DATA["be"]:
            break
    verbs = list(VERB.finditer(clause))
    if verbs:
        # "Izkrāpti 100 eiro" is passive.
        return "NN" if verbs[-1][1] or verbs[-1][0].endswith(PASSIVE) else "AA"
    return "NN" if SURE.search(text) else "UU"


def has_done(m: re.Match[str]) -> str | None:
    """The accusative after a verb of the past, "iznīcināja 95 %", unless people do it: "nobalsoja 54 % vēlētāju"."""
    if not DONE_BY.search(before(m)) or PEOPLE.search(after(m)[:40]):
        return None
    return "AA"


def pick(cases: str, number: int) -> str:
    return cases[0 if is_one(number) else -1].replace("U", "N")


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._odd_spellings()
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._ordinals()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def _odd_spellings(self) -> Iterable[Step]:
        """Dates, years and sums that writers spell in their own way."""
        # "Rīt no 14 līdz 16 nebūs ūdens", "būšu ap 19".
        yield (
            START + rf"{HOUR}(?: līdz {HOUR})?(?![\w%°/+]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock(m[1], None, "D") + (f" līdz {self._clock(m[2], None, 'D')}" if m[2] else "")
                if re.search(r"(?i)(?<!\w)no $" if m[2] else r"(?i)(?<!\w)(?:ap|pēc|līdz|no|pirms) $", before(m))
                and int(m[1]) != int(m[2] or 0)
                and (AWAITED.search(before(m)) or OUTAGE.match(after(m)))
                and (OUTAGE.match(after(m)) or re.match(r"\s*(?:$|[\n,!?)]|\.(?:\s*$|\s[^a-zāčēģīķļņšūž]))", after(m)))
                else None
            ),
        )
        # "Noskrēju 5 km 24:30".
        yield (
            START + r"(\d\d?):([0-5]\d)" + END,
            lambda m: (
                f"{self._some(m[1], 'minūte', 'G' if text.endswith('pēc ') else 'N')}"
                f" {self._some(m[2], 'sekunde', 'N')}"
                if re.search(r"(?i)\d\s?km(?: skrējien\w*)?(?: pa| par|:)? $", text := before(m))
                else None
            ),
        )
        # "TA līdz 2025.05".
        yield (
            START + rf"({YEAR})[./](0[1-9]|1[0-2])(?!\w|[.,:/-]\d)",
            lambda m: (
                f"{self._nth(m[1], 'ā')} gada {decline(MONTHS[int(m[2]) - 1], self._single(before(m)) or 'L')}"
                if re.search(r"(?i)(?<!\w)(?:līdz|no|kopš|TA|skate) $", before(m))
                else None
            ),
        )
        yield from self._short_forms()
        # The number of a line: "- 1 Lūdzu".
        yield (
            r"(?:^|(?<=\n))(\s*[-–•]\s)1(?=\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ][a-zāčēģīķļņōŗšūž]+u[ ,])",
            lambda m: f"{m[1]}viens",
        )
        # "-320 EUR + komunālie": the dash opens a line of an advert.
        yield (
            rf"(?:^|(?<=\n))[-–](?=\d[\d ]*\s?(?:{MONEYS})\s?\+)",
            lambda _: "– ",
        )
        yield (
            r"(?<![\w.,/-])(?=[3-6])(?:\d{4}[ -]){3}\d{4}(?!\w|[ .,/-]\d)",
            lambda m: ", ".join(map(self._spell, re.findall(r"\d+", m[0]))),
        )
        yield (
            r"(?<!\w)LV\s?(\d\d)\s?([A-Z]{4})\s?((?:\d{4}\s?){3}\d)(?!\w)",
            lambda m: f"LV {self._spell(m[1])}, {m[2]}, {self._groups(m[3])}",
        )
        yield (
            rf"(?<!\w)[Øø]\s?({N})\s?(mm|MM|cm|CM|m)(?!\w)",
            lambda m: f"{self._with_name(m[1], None, UNITS[m[2]], 'm', 'GG')} diametrā",
        )
        yield (
            rf"(?<![\w.,/:-])({N})\s?nm(?=\s[a-zāčēģīķļņōŗšūž]+u(?!\w))",
            lambda m: self._with_name(m[1], None, "nanometrs", "m", "GG"),
        )
        yield (
            START + r"(\d\d?)\s?h\s?(\d\d?)\s?min(?!\w)" + STOP_SIGN,
            lambda m: " ".join(
                self._some(part, unit, "A" if governed(before(m)) == "AA" or DRIVES.search(before(m)) else "N")
                for part, unit in zip(m.groups(), ("stunda", "minūte"), strict=True)
            ),
        )
        yield (
            START + r"(\d\d?)\s?d\.(?!\s?(?:\d|d\.|v\.|k\.))",
            lambda m: (
                self._measure(m, [m[1]], None, "diena", None)
                if not re.search(r"(?i)(?:pant\w*|punkt\w*|\bp\.),? $", before(m))
                else None
            ),
        )
        yield r"(?<=\d),[-–](?![\w-])", lambda _: ""
        yield (
            r"(?i)(?<!\w)(rezolūcij\w{1,3} )(\d+\.\d+)(?!\w|[.,]\d)",
            lambda m: m[1] + self._points(m[2]),
        )
        # "2 gab./pircējam".
        yield (
            (
                r"(?<=[a-z.€])/(?=(?:pircēj|klient|dalībniek|bērn|apmeklētāj)am(?!\w)|(?:ģimen|komand|porcij"
                r"|person)[ae]i(?!\w))"
            ),
            lambda _: " ",
        )
        yield r"(?<=\d )(\w+(?:es|as|i|u|is|s))/pers(?!\w)\.?", lambda m: f"{m[1]} uz personu"
        yield (
            START + r"([0-3]\d)\.(0[1-9]|1[0-2])\s?[-–]\s?([0-3]\d)\.(0[1-9]|1[0-2])" + r"(?!\w|[.,:/-]\d)",
            lambda m: (
                self._span(m, self._date(m[1], m[2], None, "G"), self._date(m[3], m[4], None, "D"))
                if DATE_NEAR.search(before(m))
                and max(int(m[1]), int(m[3])) > 24
                and is_date(m[1], m[2])
                and is_date(m[3], m[4])
                else None
            ),
        )
        # A run of years is no phone: "Hiace 2014 2015 2016".
        yield (
            START + rf"{YEAR}(?: {YEAR})+(?![\w%]|[.,:/-]\d)",
            lambda m: (
                None
                if PHONE.search(before(m)) or CODE.search(before(m))
                else ", ".join(self._say(year) for year in m[0].split())
            ),
        )
        yield (
            rf"(?<=\s/)(\d\d?)\.(\d\d?)\.({YEAR})(?!\w|[.,]\d)",
            lambda m: self._date(m[1], m[2], m[3], "N"),
        )
        yield START + rf"(\d\d?)/(\d\d?)-({YEAR})" + END, lambda m: self._date(m[1], m[2], m[3], self._when(m))
        yield (
            rf"(?<=\()(0[1-9]|1[0-2])\.\s?({YEAR})\.?(?=\))",
            lambda m: f"{self._nth(m[2], 'ā')} gada {MONTHS[int(m[1]) - 1]}",
        )
        yield (
            START + rf"({YEAR})\.\s?g(?=\s[^\W\d_])",
            lambda m: "{} {}".format(
                self._nth(m[1], YEAR_FORMS[self._single(before(m)) or "L"][0]),
                YEAR_FORMS[self._single(before(m)) or "L"][1],
            ),
        )
        # "“Kanāla regate 2014. Rīgas kauss”": the year closes a title.
        yield (
            rf"(?<=[a-zāčēģīķļņōŗšūž] )({YEAR})\.(?=\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ][a-zāčēģīķļņōŗšūž])",
            lambda m: f"{self._say(m[1])}." if re.search(r"[“„\"][^“”„\"\n]+$", before(m)[-80:]) else None,
        )
        yield START + rf"{YEAR}(?= [a-zāčēģīķļņōŗšūž])", lambda m: self._say(m[0]) if EVENT.search(before(m)) else None
        yield (
            rf"(?<!\w)({ENGLISH_MONTH}) (0?[1-9]|[12]\d|3[01])(?:(?:st|nd|rd|th)(?:,? ({YEAR}))?|, ({YEAR}))(?!\w)",
            lambda m: (
                f"{m[1]} {ENGLISH['days'][int(m[2]) - 1]}" + (f", {english(int(m[3] or m[4]))}" if m[3] or m[4] else "")
            ),
        )
        # The periods of a game: "78:62 (25:15, 15:15)".
        yield (
            r"(?<=\()\d+:\d+(?:[,;] ?\d+:\d+)+(?=\))",
            lambda m: (
                re.sub(r"(\d+):(\d+)", lambda one: f"{self._say(one[1])}{pret}{self._say(one[2])}", m[0])
                if (pret := " pret " if re.search(r"\d\d", m[0]) else " ") and re.search(r"\d:\d+ ?\($", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\.\s?[-–]\s?(\d\d?)\.(?=\s(Darbīb\w+|Punkt\w+|Soli\w*|Nodaļ\w+)(?!\w))",
            lambda m: " līdz ".join(self._nth(day, ordinal_ending([m[3].lower()]) or "ais") for day in m.group(1, 2)),
        )
        yield (
            START + r"(\d\d?)[-–](\d\d?)(?=\sdienā(?!\w))",
            lambda m: (
                f"{self._nth(m[1], 'ajā')} līdz {self._nth(m[2], 'ajā')}"
                if re.search(r"(?i)(?:menstruāc|cikl|grūtniec)[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield r"(?<=\|)([1-9]\d?)\.(?=\|)", lambda m: f"{self._nth(m[1])}."
        yield START + r"1(?=\s\w+as\(-a\))", lambda _: "viena"
        yield (
            START + r"1/2 (krūz|glāz|karot|tējkarot|ēdamkarot|tas|pudel)e(?!\w)",
            lambda m: f"puse {m[1]}es",
        )
        yield (
            START + r"1/([3-9]|10)(?= \w+(?:[aeu]s|u) (?:gar|plat|augst|dziļ|biez|attāl)(?:um|āl)ā(?!\w))",
            lambda m: f"vienas {self._nth(m[1], 'ās')} daļas",
        )
        yield r"(?<=\d) / (?=\(\d)", lambda _: " dalīts ar "
        # Codes take no unit and no case: "5W40", "NX 200t".
        yield (
            r"(?<![\w.,/-])(\d{1,3})([A-Z]{1,2})-?(\d{2,4})(?![\w%]|[.,:/-]\d)",
            lambda m: f"{self._say(m[1])} {m[2]} {self._say(m[3])}" if m[2] not in UNITS or m[2] == "W" else None,
        )
        yield (
            r"(?<=(?<!\w)[A-Z]{2} )([1-9]\d0)([th])(?!\w)",
            lambda m: f"{self._say(m[1])} {m[2]}" if before(m)[-3:-1] not in {"ES", "LV", "RU", "UN"} else None,
        )
        yield (
            START + r"(\d\d)[-–](\d\d)" + END,
            lambda m: (
                f"{self._say(m[1])} līdz {self._say(m[2])}"
                if re.search(r"(?i)(?<!\w)izmēr\w*:? eur?:? $", before(m))
                else None
            ),
        )
        yield (
            START + r"([2-9]\d00)\s?k(?!\w)",
            lambda m: (
                self._measure(m, [m[1]], None, "kelvins", None)
                if re.search(r"(?i)(?:\bbalt[aāios]|gaism|spuldz)\w*[^.!?\w]{0,3}$", before(m))
                else None
            ),
        )
        yield (
            (
                r"(?<![\w.,/-])(\d\d?)(?:-(\d\d?))?(?= (?:(?:hours?|minutes?|days?|weeks?|months?|years?) ago"
                r"|(?:[A-Z][a-z]+ ){1,2}(?:Road|Street|Avenue|Lane|Square))(?!\w))"
            ),
            lambda m: english(int(m[1])) + (f" to {english(int(m[2]))}" if m[2] else ""),
        )
        yield (
            rf"(?i)(?<!\w)({'|'.join(DOLLARS)})\$(\d{{1,3}}(?:,\d{{3}})*)(?!\w|[.,]\d)",
            lambda m: (
                f"{self._say(m[2].replace(',', ''), 'm', 'N')} {DOLLARS[m[1].lower()]} "
                + decline("dolārs", "N", many=not is_one(int(m[2][-2:])))
            ),
        )
        yield (
            r"(?<![\w.,])\$(\d{1,3},\d{3})(?!\w|[.,]\d|\s(?:miljon|miljard|tūksto))",
            lambda m: self._measure(m, [m[1].replace(",", "")], None, "dolārs", None),
        )
        yield (
            rf"(?<!\d, )(?<![\w.,/-])(\d\d?), (\d) ?({BIGS}|miljoni|miljonus|miljoniem|miljardi|miljardus)(?!\w)",
            lambda m: (
                f"{self._say(m[1])} komats "
                + (
                    self._scaled(m[2], m[3], self._big_case(m))
                    if m[3] in BIG
                    else f"{self._say(m[2], 'm', {'s': 'A', 'm': 'D'}.get(m[3][-1], 'N'))} {m[3]}"
                )
            ),
        )
        yield r"(?i)(?<!\w)(?:tel|tālr)\.(?=\d)", lambda m: self._like(m[0], "tālrunis ")
        yield (
            r"(?<!\w)((?i:licences|līguma|rēķina|sertifikāta|apliecības)) [Nn]r\.\s?(?=\w)",
            lambda m: f"{m[1]} numurs ",
        )

    def _short_forms(self) -> Iterable[Step]:
        """Short forms whose reading hangs on the words around them."""
        # "Puika 5 gadi, meita 8 g.", "bērniem 3-6 g.".
        yield (
            START + r"(?:(\d\d?)\s?[-–]\s?)?(\d\d?)\s?g\.(?=\s*(?:$|[\n,;)])|\s[A-ZĀČĒĢĪĶĻŅŠŪŽ])",
            lambda m: (
                (f"{self._say(m[1], 'm', 'NN')} līdz " if m[1] else "")
                + self._some(m[2], "gads", governed(before(m))[1] if re.search(r"(?:no|līdz) $", before(m)) else "N")
                + ("." if re.match(r"\s*(?:$|\n)|\s[A-Z]", after(m)) else "")
                if AGED.search(before(m)) or re.search(r"(?i)^no $", before(m))
                else None
            ),
        )
        yield (
            START + r"([12])\.\s?pas\.\s?(kar\w+)",
            lambda m: f"{self._nth(m[1], ordinal_ending([m[2]]) or 'ais')} pasaules {m[2]}",
        )
        yield START + r"(\d)\s?r\.?(?=\s(?:dien|ned|mēn|gad)\w*)", lambda m: self._some(m[1], "reize", "A")
        yield (
            START + r"(\d+)\s?pieaug\.?(?!\w)",
            lambda m: (
                f"{self._say(m[1], 'm', 'D')} pieaugušajiem"
                if GOVERNOR.search(before(m))
                else f"{self._say(m[1], 'm', 'N')} pieaugušie"
            ),
        )
        yield (
            r"(?i)(?<![\w.])(pirm|otr|treš|ceturt|piekt|sest|svēt)d\.(?!\s?[-–])",
            lambda m: (
                f"{m[1]}dien" + (decline("a", self._single(before(m))) if self._single(before(m)) else "")
                if (before(m).strip() or after(m).strip()) and after(m)[:1] != ":"
                else None
            ),
        )
        yield r"(?i)(?<=katra )mēn\.|(?<=šā )mēn\.|(?<=šī )mēn\.|(?<=nākamā )mēn\.", lambda _: "mēneša"
        yield (
            r"(?i)(?<!\w)(?<!\d )min\.(?=\s?\d)",
            lambda m: self._like(m[0], "minimāli" if re.match(r"\s?\d+[.,]?\d*\s?\S", after(m)) else "vismaz"),
        )
        yield (
            r"(?<!\w)(un )?u\.\s?c\.(?=\s([a-zāčēģīķļņšūž]+))",
            lambda m: "un cit" + ("u" if m[2][-1] == "u" else "as" if m[2].endswith(("as", "es")) else "i"),
        )
        yield (
            START + r"(\d\d?)[-–](\d\d?)(?=\s*(?:$|[\n,.;]))",
            lambda m: (
                f"no {self._clock(m[1], None, 'D')} līdz {self._clock(m[2], None, 'D')}"
                if re.search(r"(?i)(?<!\w)(?:pārtraukum|pasākum|nodarbīb|treniņ)\w* $", before(m))
                and 5 < int(m[1]) < int(m[2]) < 25
                else None
            ),
        )
        yield (
            r"(?:(?<=°C )|(?<=grādu ))temp\.",
            lambda m: f"temperatūrā{self._ends(m)}",
        )
        yield (
            r"(?:^|(?<=\n)|(?<=, ))(P|O|T|C|Pk|Sv|S)\.(?=\s(?:(?:ne)?strādā|no \d))",
            lambda m: self._like(m[0], DAYS[m[1].lower()].removesuffix("a")),
        )
        yield (
            r"(?<=[a-zāčēģīķļņšūž]s )g\.(?=\s?\d{1,3}(?!\d))",
            lambda m: "gatve" if re.search(r"(?<!\w)[A-ZĀČĒĢĪĶĻŅŠŪŽ]\w+ $", before(m)) else None,
        )
        yield (
            START + r"(\d\d?)\s?[-–]\s?(\d\d?)\s?d\.(?=\slaikā)",
            lambda m: f"{self._say(m[1], 'f', 'GG')} līdz {self._say(m[2], 'f', 'GG')} dienu",
        )
        yield (
            r"(?<=gs\. )(b|s)\.(?=(\s[a-zāčēģīķļņšūž]{3,})?)",
            lambda m: (
                {"b": "beig", "s": "sākum"}[m[1]]
                + (("u" if m[1] == "b" else "a") if m[2] else ("ās" if m[1] == "b" else "ā"))
            ),
        )
        yield (
            START + r"(\d+(?:,\d+)?)\s?a(?!\w)",
            lambda m: (
                self._with_name(m[1], None, "ārs", "m", governed(before(m)))
                if re.search(r"(?i)(?<!\w)(?:gabal|zem|platīb)\w*:? $", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d?)\s?g\.(?=\s(?:meiten|puis|puik|zēn|bērn|dēl|meit))",
            lambda m: self._some(m[1], "gads", "G"),
        )
        yield (
            START + r"(\d\d?)\s?g\.(?=\sbez maksas)",
            lambda m: self._some(m[1], "gads", governed(before(m))[1]) if before(m).endswith("līdz ") else None,
        )
        yield (
            START + r"([1-9])\s?g\.(?!\w)",
            lambda m: (
                self._some(m[1], "gads", "A") + self._ends(m)
                if re.search(r"(?i)(?:līgum|abonement|garantij|termiņ)\w* uz $", before(m))
                else None
            ),
        )
        yield r"(?:(?<=\dx )|(?<=reizes )|(?<=reizi ))ned\.?(?!\w)", lambda m: f"nedēļā{self._ends(m)}"
        yield r"(?<=[€$])\s?=\s?(?=\d)", lambda _: " ir "
        yield r"(?i)(?<=stāvs )(\d\d?)\.(?=\s*(?:$|,))", lambda m: self._nth(m[1])
        # At the head of an advert.
        yield (
            r"(?:^|(?<=\n))(Iz|Nop|Īr|Pārd|Mekl)\.(?=\s\S)",
            lambda m: {"Iz": "Izīrē", "Nop": "Nopērk", "Īr": "Īrē", "Pārd": "Pārdod", "Mekl": "Meklē"}[m[1]],
        )
        yield r"(?<!\w)Kr\.(?=\s(?:Valdemār|Baron))", lambda _: "Krišjāņa"
        yield (
            r"(?<=[a-zāčēģīķļņšūž]s )pr\.(?=\s?\d)",
            lambda m: (
                f"prospekt{'ā' if re.search(r'(?i)(?:dzīvo|atrodas|tiekamies|strādā)[^.!?]*$', before(m)) else 's'}"
            ),
        )
        yield r"(?:(?<=\d )|(?<=milj\. )|(?<=tūkst\. ))iedzīv\.?(?!\w)", lambda m: f"iedzīvotāju{self._ends(m)}"
        # "Medus 7 €/0,5 l", "biļetes à 5 €".
        yield (
            rf"(?<=€)\s?/\s?({N})\s?({UNIT})",
            lambda m: (
                f" par pus{decline(UNITS[m[2]], 'A')}"
                if m[1] in {"0,5", "0.5"}
                else f" par {self._with_name(m[1], None, UNITS[m[2]], gender_of(UNITS[m[2]]), 'AD')}"
            ),
        )
        yield (
            rf"(?<!\S)[àáā@]\s({N})\s?(?:€|eur|EUR|eiro)(?!\w)",
            lambda m: f"pa {self._with_name(m[1], None, 'eiro', 'm', 'DD')}",
        )
        yield (
            START + r"([1-9])/([248])\s?[\"”″](?!\w)",
            lambda m: (
                "puscolla"
                if m.group(1, 2) == ("1", "2")
                else f"{self._some(m[1], self._part(int(m[2])) + 'daļa', 'N').removeprefix('viena ')} collas"
            ),
        )

    @staticmethod
    def _ends(m: re.Match[str]) -> str:
        """The stop of a short form that also ends the sentence."""
        return "." if m[0][-1] == "." and re.match(r"\s*(?:$|\n)|\s[A-ZĀČĒĢĪĶĻŅŠŪŽ]", after(m)) else ""

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "Nr. 5" ends no sentence."""
        out: list[Found] = []
        for found in super().joined(text, places):
            place = found
            short_form = SHORTENED.search(rules.ahead(text, place.start))
            if short_form and (at := place.start - len(short_form[0])) >= (out[-1].end if out else 0):
                place = place._replace(start=at, said=text[at : place.start] + place.said)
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
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|\[email protected\]|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield (
            rf"(?i)(?<![\w.])({longest_first(DATA['nr'])})\.?\s?nr(?:\.|(?!\w))(?=:?\s?[\w(])\s?",
            lambda m: self._like(m[1], DATA["nr"][m[1].lower()]) + " numurs ",
        )
        yield (
            rf"(?<!\w)(?:([1-3])\.?\s?)?({longest_first(DATA['books'])})(?:\.\s?|\s)(?=\d+\s?[,:]\s?\d)",
            lambda m: (
                (f"{self._nth(m[1], 'ā')} " if m[1] else "") + DATA["books"][m[2]] + " "
                if m[1] or "." in m[0] or m[2][0] in "MLJ"
                else None
            ),
        )
        # "Kods 27K", "Brīvības 21A".
        yield (
            r"(?<![\w.,/-])(\d{1,4})\s?([A-Z])(?![\w&]|[.,/-]\d)",
            lambda m: (
                f"{self._say(m[1])} {m[2]}"
                if CODE.search(before(m))
                or (
                    m[2] < "E"
                    and re.search(r"(?<!\w)[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ][a-zāčēģīķļņōŗšūž]+(?:[aī]s|es) $", before(m))
                    and int(m[1]) < 300
                    and re.match(r"\s*(?:$|[,;.-])", after(m))
                )
                else None
            ),
        )
        yield (
            r"(?<![\w.,/-])(\d{1,3})(?:\s?(?!k-?\d)([A-Za-z])(?!\w))?(?:\s?k-?(\d))?(?:\s?[-–/]\s?(\d{1,3})([A-Z])?)?(?![\w%]|[.,:/-]\d)",
            self._address,
        )
        yield r"(?<=\b[A-E] )kat\.|(?<=\b[A-E]E )kat\.", lambda _: "kategorijas"
        yield (
            r"(?i)(?<![\w.])š\.\s?([gm])\.(?=\d)",
            lambda m: self._like(m[0], f"šā {'gada' if m[1] in 'gG' else 'mēneša'} "),
        )
        yield r"\s?/\s?100\s?km(?!\w)", lambda _: " uz simt kilometriem"
        yield r"(?<!\w)76ers(?!\w)", lambda _: "Seventy Sixers"
        # "4* viesnīca", "5 g. vecs".
        yield (
            START + r"([1-7]) ?(?:\*|★)+(?=\s?(\w*))",
            lambda m: (
                self._some(m[1], "zvaigzne", "G")
                if re.match("viesn|kategor|kemp|hotel|apart", m[2].lower())
                else self._some(m[1], "zvaigzne", "N")
                if re.search(r"(?i)(?:viesnīc|hotel|resort|hostel)[^.!?\n]*$", before(m)[-60:])
                else None
            ),
        )
        yield (
            START + r"(\d+)\s?g\.?(?=\s(?:(vec|jaun)|ilg|pieredz|stāž|garantij))",
            lambda m: self._some(m[1], "gads", "A" if m[2] else "G"),
        )
        # "2008g audi", "corsa 2008 g 1.3 tdi".
        yield (
            r"(?<![\w.,/-])((?:19[5-9]|20[0-3])\d)(?:g(?!\w)\.?|\sg\.?(?=\s(?:\d[.,]\d\s|dīz|benz|tdi|tdci)))",
            lambda m: f"{self._nth(m[1], 'ā')} gada" if int(m[1]) % 50 or re.match(r"\s\d", after(m)) else None,
        )
        yield (
            START + r"(\d\d?)\s?g\.?(?![\w/])",
            lambda m: (
                self._some(m[1], "gads", "A")
                if re.search(r"(?i)(?<!\w)(?:ilgst|ilga|pirms|garantija|pieredze|stāžs|vecums):? $", before(m))
                else None
            ),
        )
        yield START + r"(\d+)\.\s?(?=gadi(?!\w))", lambda m: f"{self._say(m[1])} " if m[1][-1] != "0" else None
        # "1-ist. dz.", "4/5 stāvs".
        yield (
            START + r"([1-9])\s?-?\s?ist(?:\.|abu|abas)?\s?(dz\.|dzīv\.|dzīvokl\w+)",
            lambda m: (
                f"{self._prefix(m[1])}istab{'as' if m[1] == '1' else 'u'} "
                + (decline("dzīvoklis", pick(governed(before(m)), 1)) if m[2][-1] == "." else m[2])
            ),
        )
        yield (
            START + r"(\d\d?)\s?/\s?(\d\d?)\.?\s?(?:st\.|stāv(\w*))" + STOP_SIGN,
            lambda m: (
                f"{self._nth(m[1], 'ajā' if m[3] == 'ā' else 'ais')} stāv{m[3] or 's'} no {self._say(m[2], 'm', 'DD')}"
            ),
        )
        yield (
            START + r"(?:(\d+)\s?[-–]\s?)?(\d+)\s?g\.\s?v\.?(?!\w)",
            lambda m: (
                self._some(m[2], "gads", "N")
                if not m[1] and before(m).endswith(" ir ")
                else (f"{self._say(m[1], 'm', 'GG')} līdz " if m[1] else "")
                + f"{self._some(m[2], 'gads', 'G')} {decline('vecums', self._single(before(m)) or 'L')}"
            ),
        )
        yield (
            START + r"(\d\d?)\.?\s?([A-Ha-h])\s(?:(?=(klas\w+))|kl\.)",
            lambda m: (
                f"{self._nth(m[1], ordinal_ending([m[3] or self._class(m)]) or 'ā')} {m[2]}"
                f" {'' if m[3] else self._class(m)}"
            ),
        )
        yield START + r"([1-9]|1[0-2])\.([a-h])(?!\w|\.\w)", lambda m: f"{self._nth(m[1], 'ā')} {m[2]}"
        yield r"(?<!\w)LV\s?-\s?(\d{4})(?!\d)", lambda m: f"LV {self._spell(m[1])}"
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "divdesmit četri septiņi"
        yield (
            r"(?<![\w.,:/$€£-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#?(?!\w)",
            lambda m: (
                " ".join(
                    {"*": "zvaigznīte", "#": "restīte"}.get(part) or self._spell(part)
                    for part in re.findall(r"\d+|[*#]", m[0])
                )
                if m[0][-1] == "#" or m[0][0] == "*"
                else None
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?:\(?\+|00(?=[1-9]))\s?(371|[1-9]\d{0,2})\)?[ /-]*"
                r"((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)"
            ),
            lambda m: f"plus {self._spell(m[1])}, {self._groups(m[2])}",
        )
        # Every number of a phone in the country has eight digits.
        yield (
            START + r"(?:[2-9]\d{7}|2\d \d{3} \d{3}|[26]\d{3}[ -]\d{4}|[26]\d(?:[ -]\d\d){3}|[26]\d{3}[ -]\d\d[ -]\d\d)"
            r"(?!\w|[.,/-]\d)",
            lambda m: (
                None
                if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                or re.fullmatch(rf"{YEAR}-(?:{YEAR}|\d\d-\d\d)", m[0])
                or (" " in m[0] and re.fullmatch(N, m[0]) and not (PHONE.search(before(m)) or RINGS.search(before(m))))
                else self._groups(m[0])
            ),
        )
        yield (
            START + r"\d+(?:[ -]\d+){0,6}(?![\w/]|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 4
                and (CODE.search(before(m)) or PHONE.search(before(m)))
                and not re.fullmatch(rf"\d{{1,3}} {YEAR}", m[0])
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|\s{MONTH_STEM})", after(m))
                else None
            ),
        )
        yield (
            START + r"(?:112|11[03]|911|999|0[1-4])(?!\w|[.,]\d)",
            lambda m: self._spell(m[0]) if CALL.search(before(m)) else None,
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield START + r"\d{3}[- ]\d{3}[- ]\d{3,4}" + END, self._long_phone
        yield (
            START + r"\d{4}(#)?" + END,
            lambda m: (
                self._spell(m[0]) + (" restīte" if m[1] else "")
                if re.search(
                    r"(?i)(?<!\w)(?:pin|pin kods|kods|kodu|koda|parole|zvani|zvaniet|zvanot|piezvani):? $", before(m)
                )
                else None
            ),
        )
        yield r"(?<=\d)#(?!\w)", lambda _: " restīte"
        # "Nr. 2.1-1/73": the stops are said, the other signs are short pauses.
        yield (
            START + r"\d+(?:[.-]\d+)*(?:\.\d+[/-]|/)\w+(?:[./-]\w+)*(?!\w)",
            lambda m: (
                ", ".join(
                    (self._groups if part[0] == "0" else self._points)(part)
                    if part[0].isdigit() and part[-1].isdigit()
                    else part
                    for part in re.split("[/-]", m[0])
                )
                if re.search(r"(?i)(?<!\w)nr\.? ?$", before(m))
                and re.fullmatch(r"(?:[\d.]+|[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]+|[/-])+", m[0])
                else None
            ),
        )

    def _dates(self) -> Iterable[Step]:
        day_name = rf"({longest_first(DAYS)})"
        yield (
            rf"(?i)(?<![\w.-]){day_name}\.?{DASH}{day_name}(?![\w-]|\.\w)" + STOP_SIGN,
            self._day_range,
        )
        yield (
            (
                rf"(?<![\w.-])(?:(?:{LETTER_DAY}\.,?\s(?:un )?)+{LETTER_DAY}\.(?=\s?(?:\d|no |plkst))"
                rf"|(?:{LETTER_DAY}(?:, | un ))+{LETTER_DAY}(?=\s(?:no )?\d\d?(?:[.:]\d\d)?\s?[-–]\s?\d))"
            ),
            # "Pieņem O. un C. 9-12" is on those days.
            lambda m: re.sub(
                r"(?<!\w)(?!un(?!\w))(\w+)\.?",
                lambda day: (
                    decline(DAYS[day[1].lower()], "L", many=True)
                    if re.search(r"(?i)(?:pieņem\w*|strād\w*|notiek) $", before(m))
                    else DAYS[day[1].lower()]
                ),
                m[0],
            ),
        )
        yield (
            r"(?<![\w.°º-])(?<!° )(P|O|T|C|Pk|Sv|S)(?:\.|:|\.:)?(?=\s?\d\d?(?:[:.]\d\d|\s?[-–]\s?\d))",
            self._day,
        )
        yield (
            r"(?<![\w.°º-])(?<!° )(P|O|T|C|Pk|Sv|S)\.?:?(?=\s?[-–]?\s?(?:slēgts|brīvs|brīvdien))",
            self._day,
        )
        full = rf"(\d\d?)([./-])\s?(\d\d?)\2\s?({YEAR}|\d\d)(?![^\W_]|[,:/-]\d|\.\d)"
        year_word = r"(?:\.?\s?(?:g|gada|gads|gadā)(?!\w)\.?)?"
        yield (
            START + full + r"(\.?)" + DASH + full.replace(r"\2", r"\7") + r"\.?",
            lambda m: (
                self._span(m, first, last)
                if (first := self._date(m[1], m[3], m[4], "G")) and (last := self._date(m[6], m[8], m[9], "D"))
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\.(?:(\d\d?)\.)?{DASH}(\d\d?)\.(\d\d?)\.(?:\s?({YEAR}))?(?!\w|\.?\d)"
            r"(?:\.(?=\s?[a-zāčēģīķļņōŗšūž,)]))?",
            self._date_range,
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d)|\.(?=\s\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m[4], m[3], m[1], self._when(m)),
        )
        # "3.II", "14.V 1965", "1997. 14. V".
        yield (
            (
                rf"(?<![\w/.-])(?:({YEAR})\.\s?(?:g\.\s?)?(\d\d?)\.\s?"
                rf"|(\d\d?)\.(?:\s(?=[IVX]+\.?\s{YEAR}))?)([IVX]+)(?!\w|-)\.?(?:\s?({YEAR})(?!\w|[.,:/-]\d))?"
            ),
            lambda m: (
                self._date(m[2] or m[3], str(ROMAN_MONTHS.index(m[4]) + 1), m[1] or m[5], self._when(m))
                if m[4] in ROMAN_MONTHS and not (m[1] and m[5]) and not ROMAN_NOUN.match(after(m).strip().lower())
                else None
            ),
        )
        # "TA līdz 05.2025".
        yield (
            START + rf"(0[1-9]|1[0-2])[./]({YEAR})(?!\w|[.,:/-]\d)",
            lambda m: (
                f"{self._nth(m[2], 'ā')} gada {decline(MONTHS[int(m[1]) - 1], self._single(before(m)) or 'L')}"
                if not VERSION.search(before(m)) and not CODE.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"{MONTH}\s(\d\d?),\s({YEAR})" + END,
            lambda m: self._date(m[3], str(self._month(m[1]) + 1), m[4], self._month_case(m[2])),
        )
        yield (
            rf"(?:{START}|(?<=[a-zāčēģīķļņōŗšūž]{{2}}))" + full + year_word + r"(?:\.(?=\s?[a-zāčēģīķļņōŗšūž,;)]))?",
            lambda m: (
                None
                if len(m[4]) == 2 and (VERSION.search(before(m)) or m[2] == "-")
                else self._date(m[1], m[3], m[4], self._when(m))
            ),
        )
        # "26. janv.", "6.nov.", "2024. g. 5. maijā".
        yield (
            START + rf"(\d\d?)\.?(?:{DASH}(\d\d?)\.?)?\s?{SHORT_MONTH}(?:\s({YEAR})(?![\w%]|[.,/:-]\d)\.?(?:\s?g\.)?)?",
            self._short_month,
        )
        yield (
            r"(?<![\w.])(janv|febr|apr|jūn|jūl|aug|sept|okt|dec)\.(?=\s|$|,)",
            # "Aug." alone is also the verb "grows".
            lambda m: (
                decline(MONTHS[MONTH_SHORT[m[1]] - 1], "G")
                if re.match(r"\s(?:sākum|beig|vid[uū])", after(m))
                else decline(MONTHS[MONTH_SHORT[m[1]] - 1], self._single(before(m)) or "L")
                if m[1] != "aug" or self._single(before(m)) or re.match(r"\s?\d", after(m))
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\.?{DASH}(\d\d?)\.?\s?{MONTH}",
            self._days_of_month,
        )
        yield (
            START + rf"(\d\d?)\s?{MONTH}",
            lambda m: f"{self._nth(m[1], self._month_ending(m[3]))} {m[2]}{m[3]}" if is_date(m[1], "1") else None,
        )
        yield (
            START + r"(\d\d?)\.\s?(\d\d?)(\.)?(?![^\W_]|[.,:/-]\d|\.\s?\d)",
            self._bare_date,
        )
        yield (
            START + r"(\d\d?)/(0[1-9]|1[0-2])" + END,
            lambda m: self._date(m[1], m[2], None, self._when(m)) if WEEKDAY.search(before(m)) else None,
        )
        yield (
            (
                rf"(?:{START}({YEAR})(?=\sgad(?:s|a|am|u|ā)(?!\w))"
                rf"|(?<=[a-zāčēģīķļņōŗšūž]{{2}})({YEAR})\.(?=\s?gad))"
            ),
            lambda m: (
                None
                if re.fullmatch("(?:1[05]|20)00", m[0])
                and (re.match(r"\sgadu (?:vec|sen|ilg|gar|laik)", after(m)) or ABOUT.search(before(m)))
                else self._nth(m[1] or m[2], ordinal_ending(next_words(after(m))) or "ā")
            ),
        )
        yield (
            START + rf"({YEAR})\.?(\s?[-–—]\s?)({YEAR})\.?(?:\s?(gad(?:s|a|am|u|ā|i|os|us|iem)|g\.|gg\.)(?!\w))?" + END,
            self._years,
        )
        yield (
            START + r"((?:19|[2]0[0-3])\d\d)(?![\w%]|[.,/:]\d|\s?[-–—+x×*=]\s?\w|\.\s?[a-zāčēģīķļņōŗšūž])",
            self._bare_year,
        )

    def _times(self) -> Iterable[Step]:
        # "Zvanīt pēc 18."
        yield (
            rf"(?<=\w )(?<!\d ){HOUR}(?=[.,;!]?\s*(?:$|\n)|[.!]\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]|,\s\D)",
            lambda m: (
                self._clock(m[1], None, "D")
                if re.search(r"(?i)(?<!\w)(?:pie)?zvan\w+ (?:tikai )?(?:pēc|līdz|pirms|no|ap) $", before(m))
                else None
            ),
        )
        yield (
            START + rf"(0?[1-9]|1[0-2])(?:[:.]{MINUTES})?\s?([aApP])(?:[mM]|\.[mM]\.)(?!\w)",
            lambda m: (
                None
                if is_english(m)
                else self._clock(str(int(m[1]) % 12 + 12 * (m[3] in "pP")), m[2], self._o_clock(m))
            ),
        )
        sep = r"[.:,]"
        clock = rf"{HOUR}(?:\s?{sep}\s?{MINUTES}(?!\d))?(?![\d%])(?:\s?h(?!\w))?"
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,] ))(\d{1,3})[:,]\s?(\d{1,3}(?:\s?[-–,]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: self._verses(m[1], m[2]) if BIBLE.search(before(m)) else None,
        )
        yield (
            rf"(?<!\w)({O_CLOCK}){clock}(?:{DASH}|\slīdz\s)(?:{O_CLOCK})?{clock}(?![\w:]|\.\d|\.\s?[a-zāčēģīķļņōŗšūž])",
            lambda m: (
                f"{'pulksten' if AFTER_NO.search(before(m)) else 'no pulksten'} {self._clock(m[2], m[3], 'D')}"
                f" līdz {self._clock(m[4], m[5], 'D')}"
            ),
        )
        yield (
            rf"(?<!\w)({O_CLOCK}){clock}(?:-?(?:os|iem))?(?!\w|{sep}\d)",
            lambda m: f"{self._like(m[1], 'pulksten')} {self._clock(m[2], m[3], self._o_clock(m))}",
        )
        yield (
            rf"(?i)(?<=pulkstenis )((?:ir |bija |rāda |rādīja )?){clock}(?!\w|{sep}\d)",
            lambda m: f"{m[1]}{self._clock(m[2], m[3], 'N')}",
        )
        yield (
            START + r"(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                self._clock(m[1], m[2], self._o_clock(m))
                + f"{'' if m[2][1] == '0' or 9 < int(m[2]) < 20 else ' un'} {self._some(m[3], 'sekunde', 'L')}"
                if re.search(r"\d\.?,? $", before(m))
                else ", ".join(
                    self._some(part, unit, "N")
                    for part, unit in zip(m.groups(), ("stunda", "minūte", "sekunde"), strict=True)
                    if part.strip("0")
                )
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._some(m[1], 'minūte', 'N')} {self._number(f'{int(m[2])},{m[3]}', 'f', 'NN')} sekundes"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        yield r"(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + rf"{HOUR}(?=\s(?:no rīta|rītā|vakarā|naktī|pēcpusdienā)(?!\w))",
            lambda m: self._clock(m[1], None, self._o_clock(m)),
        )
        time = rf"{HOUR}(?:([:.]){MINUTES})?(?:\s?h)?"
        yield (
            START + rf"{time}(?:{DASH}|\slīdz\s){time}"
            rf"(?![\w%]|[.,:/]\d|\.\s?[a-zāčēģīķļņōŗšūž]|\sstundas|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + rf"{HOUR}:{MINUTES}(?:\s?h(?!\w))?" + END,
            lambda m: (
                self._clock(m[1], m[2], self._o_clock(m))
                if not RATIO.search(before(m))
                and not (SCORE.search(before(m)) and int(m[2]) < 10)
                and not self._is_beaten(m)
                else None
            ),
        )
        yield (
            START + rf"{HOUR}\.{MINUTES}(\sh(?!\w))?(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: self._clock(m[1], m[2], self._o_clock(m)) if m[3] or self._is_time(m) else None,
        )

    def _ordinals(self) -> Iterable[Step]:
        # "Satiekam 9os", "līdz 10iem".
        yield (
            START + r"([1-9]|1\d|2[0-4])\s?-?(os|iem)(?!\w)",
            lambda m: self._clock(m[1], None, "L" if m[2] == "os" else "D"),
        )
        chain = rf"(\d{{1,4}}\.?{DASH}(?=\d{{1,4}}\.\s?[^\W\d_])(?:\d{{1,4}}\.)|\d{{1,4}}\.(?:{AND}\d{{1,4}}\.){{0,6}})"
        shorts = longest_first(ORDINAL_SHORT)
        yield START + chain + r"\s?m\.\s?g\.", lambda m: self._chain(m, "mācību gads")
        yield rf"(?<![\w.])([IVX]+)\.?\s?gs\.(?:\s?({ERA}))?", self._century
        # "19. gs. beigās", "2014. g.", "231. lpp.".
        yield (
            START + chain + rf"\s?({shorts})\.(?:\s?({ERA})|(?![^\W_]{{1,3}}\.))",
            lambda m: self._chain(m, ORDINAL_SHORT[m[2]]),
        )
        yield START + chain + r"(?=\s?([^\W\d_]))", self._chain
        # The number of a list or of a paragraph, and an ordinal ahead of a comma: "1. Vieta".
        yield (
            START + r"(\d{1,2})\.(?=\)|,\s)",
            lambda m: self._nth(m[1], "ais") if re.search(r"(?:gad|dien|datum|klas)\w* $", before(m)) else None,
        )
        # "Nopirku 43. izmēru, bet vajadzēja 42., varbūt": the noun stands with the ordinal before.
        yield (
            START + r"(\d{1,2})\.(?=,\s)",
            lambda m: (
                self._nth(m[1], ordinal_ending([noun[1]]) or "ais")
                if (noun := re.search(r"\d\.\s([a-zāčēģīķļņōŗšūž]{3,})[^\d.!?\n]{0,40}$", before(m)))
                else None
            ),
        )
        yield (
            START + rf"(\d{{1,4}})\.?\s?-?\s?(?:{SHORT_ENDINGS})(?!\w)",
            self._written_ending,
        )
        yield (
            START + r"(\d{1,4})\s?-\s?([^\W\d_]{3,})",
            self._compound,
        )
        yield START + rf"(\d{{1,3}})(?=(?:{'|'.join(DATA['compounds'][:2])}))", lambda m: self._prefix(m[1])

    def _money(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            START + r"(\d+[.,]\d\d)(?=\svietā(?!\w))",
            lambda m: (
                self._with_name(m[1], None, "eiro", "m", "GG")
                if re.search(r"(?:eiro|€|(?i:eur))(?!\w)[^.!?\n]*$", before(m))
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w.,])(-)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}{PERS}(?!\d|[.,]\d|\s(?:miljon"
                rf"|miljard|tūksto))"
            ),
            lambda m: (
                self._measure(m, [m[3], m[4]], m[5], MONEY[m[2]], m[6], minus=bool(m[1]))
                if not re.search(rf"(?<!{'[$€£] '})(?<!\d)\d+\s?$", before(m)[-12:])
                else None
            ),
        )
        yield (
            (
                rf"{START}(-)?({N})(?:\s?{MONEYS})?(?:({DASH}"
                rf"|\slīdz\s)({N}))?{big}\s?({MONEYS}){STOP_SIGN}{PERS}{STOP_SIGN}"
            ),
            lambda m: self._measure(m, [m[2], m[4]], m[5], MONEY[m[6]], m[7], minus=bool(m[1])),
        )
        yield (
            rf"(?<![\w.,])({SIGNS})\s?({N})\s((?:miljon|miljard|tūksto)\w+)",
            lambda m: (
                f"{self._number(m[2], 'm', count_form([m[3]], last_of(m[2]))[1] or 'N', noun=True)} {m[3]} "
                + decline(MONEY[m[1]], "G", many=True)
            ),
        )
        yield (
            rf"{START}(\d+(?:[.,]\d\d)?)e(?!['’]?\w|\s?klas|\s?-){PERS}",
            lambda m: self._measure(m, [m[1]], None, "eiro", m[2]),
        )
        yield r"(?<!\w)€(?!\w)", lambda _: "eiro"
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "dolāri"

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores and what else has a slash or a colon."""
        yield (
            START + r"1/(2|4|8|16|32)[ -]?(fināl\w*)",
            lambda m: ("pus" if m[1] == "2" else self._part(int(m[1])) + "daļ") + m[2],
        )
        yield (
            START + rf"(?:(\d+)(?: |-(?=1/2)))?([1-9])/([2-9]|10)(?:\s?({UNIT}){STOP_SIGN})?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}){STOP_SIGN})?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} uz {self._say(m[2])}"
                if re.search(r"(?i)spiedien\w*[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|100)" + END,
            lambda m: f"{self._number(m[1])} no {'simta' if m[2] == '100' else self._say(m[2], 'm', 'D')}",
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: (
                f"{self._say(m[1])} pret {self._number(m[2], 'm', 'A' if parse(m[2])[0] in {1, 100, 1000} else 'N')}"
                if RATIO.search(before(m)) or re.match(r"\s(?:atšķaid|ar ūdeni)", after(m))
                else None
            ),
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[A-Za-z] )(\d{3})-(\d{3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: f"{self._say(m[1])} {self._say(m[2])}" if re.search(r"(?<!\w)[A-Z][a-z]+ $", before(m)) else None,
        )
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield (
            START + r"1\s?:\s?1" + END,
            lambda m: (
                "viens pret vienu"
                if re.search(r"(?<!\w)[a-zāčēģīķļņōŗšūž]+ $", before(m)) and not SCORE.search(before(m))
                else None
            ),
        )
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                self._score(m)
                if (int(m[1]) >= int(m[2]) or SCORE.search(before(m)) or SCORE_AFTER.match(after(m)))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                and (int(m[1]) < 200 or SCORE.search(before(m)))
                and not (int(m[1]) < int(m[2]) and count_form(next_words(after(m)), int(m[2]))[1])
                else None
            ),
        )
        yield (
            START + r"(\d+)-(\d+)" + END,
            lambda m: f"{self._number(m[1])}, {self._number(m[2])}" if int(m[1]) > int(m[2]) else None,
        )
        yield (
            START + r"\d+(?:/\d+)+" + END,
            lambda m: ", ".join(map(self._number, m[0].split("/"))),
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            r"(?<=\d)\s?(?:\.{2,3}|…)\s?([-−+])?(?=\d)",
            # "Līdz -15…-20 grādiem" has its "līdz" already.
            lambda m: (
                (", " if re.search(r"(?i)(?<!\w)līdz [-−–+]?\d+$", before(m)) else " līdz ")
                + ({"+": "plus "}.get(m[1], "mīnus ") if m[1] else "")
            ),
        )
        yield r"√\s?(?=\d)", lambda _: "kvadrātsakne no "
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus mīnus "
        yield r"(?<![\w~≈])[~≈]\s?(?=[\da-zāčēģīķļņōŗšūž])", lambda _: "aptuveni "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈])(?<![a-zāčēģīķļņōŗšūž]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "60x65", "3 x 4 m".
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}))?\s?[xX×*]\s?(?=\d)",
            lambda m: f" {decline(UNITS[m[1]], 'N', many=True)} reiz " if m[1] else " reiz ",
        )
        yield (
            START + r"(\d+) ?[xX×](?=\s[a-zāčēģīķļņōŗšūžA-Z(]|[^\w\s]|\s?$)",
            lambda m: f"{self._some(m[1], 'reize', 'A')}",
        )
        yield (
            rf"(?<![\w=+×-])[x×]([1-9])(?!\w|[.,]\d|\s?(?:{UNIT}|{MONEYS}))",
            lambda m: self._some(m[1], "reize", "A"),
        )
        yield r"(?<=[^\W\d_] )[x×] ?(?=\d)", lambda _: "reiz "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "vairāk nekā "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "mazāk nekā "
        yield r"(?<=\s)\+(?=\s\w)|(?<=[²³\d])\+(?=[a-zāčēģīķļņōŗšūž]{3})", lambda _: "plus"
        yield r"(?<=(?<![^\W_])[A-F])\+(?!\w)", lambda _: " plus"
        yield r"[≥≤]\s?(?=\d)", lambda m: "vismaz " if m[0][0] == "≥" else "ne vairāk kā "

    def _codes(self) -> Iterable[Step]:
        """Addresses, letters with numbers, Roman numerals."""
        yield (
            r"(?<![\w.])([Nn])[rR]\.?\s?(?=[\dA-Z])",
            lambda m: (
                f"{m[1] if re.search(r'^\s*$|\n$|\w{5,}[.!?] $', before(m)) else 'n'}umur"
                + (
                    "s "
                    if re.search(
                        rf"(?i)(?<!\w)(?:{'|'.join(DATA['nr_after'])}|\w+ais|mans|tavs|mūsu|jūsu|viņa|viņas"
                        rf"|(?-i:[a-zāčēģīķļņōŗšūž]{{3,}}[ae]s)) $",
                        before(m),
                    )
                    else " "
                )
            ),
        )
        yield r"(?<!\w)not\.(?=\s?[Nn]r)", lambda _: "noteikumi"
        yield (
            r"(?<![\w.,-])([1-9]\d{3})\s?K(?!\w)",
            lambda m: self._measure(m, [m[1], None], None, "kelvins", None),
        )
        yield r"(?<!\w)(?:No\.|№)\s?(?=\d)", lambda _: "numur "
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "numur "
        yield r"(?<!\w)(?<!\d )([Ss])t\.(?=\s?\d)", lambda m: f"{m[1]}tāvs"
        yield r"(?<!\w)dz\.\s?(?=\d)", lambda _: "dzīvoklis "
        yield r"(?<!\w)([Tt])\.:?\s?(?=[+(]?\d)", lambda m: f"{m[1]}ālrunis "
        yield START + r"([345])[gG](?=\s(?:tīkl|internet|sakar|mobil|pārklāj|rūter|modem|torn)|[^\w\s]|$)", self._net
        yield r"(?i)(?<!\w)(covid)\s?[-–]\s?19(?!\d)", lambda m: f"{m[1]}-deviņpadsmit"
        yield START + r"([48])[Kk](?=\s(?:video|izšķir|ekrān|tv|televizor)|[^\w\s]|$)", lambda m: f"{self._say(m[1])} K"
        yield START + r"([23])[DdSs](?!\w)", lambda m: f"{self._say(m[1])} {m[0][-1]}"
        yield (
            START + r"(\d{2,3})\s?C(?!\w)",
            lambda m: (
                self._measure(m, [m[1], None], None, "grāds pēc Celsija", None)
                if not re.match(r"\sgrād", after(m))
                else self._number(m[1])
            ),
        )
        yield (
            (
                r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-Z]{1,3}|[a-z])?(?!\w"
                r"|-[a-zāčēģīķļņōŗšūž])(?!,\d)"
            ),
            self._code,
        )
        yield (
            START + r"(\d+(?:\.\d+){2,})(?!\w)",
            lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None,
        )
        yield (
            (
                r"(?:^|(?<=[\n|])|(?<=[.!?;:] ))"
                r"(\d{1,3}\.\d{1,2})(?:\.(?=\s?(?!\w*(?:punkt|pant|daļ))[^\W\d_]|\s?\|)"
                r"|(?<=\.\d)(?=\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ][a-zāčēģīķļņōŗšūž]{2}))"
            ),
            lambda m: self._points(m[1]) + ("." if m[0][-1] == "." else ""),
        )
        yield (
            START + r"(\d{1,3}\.\d{1,2})\.\s?(?=[a-zāčēģīķļņōŗšūž])|(?<![\w.,/])(\d{1,2}\.\d)(?!\w|[.,]\d)",
            lambda m: f"{self._points(m[1])} " if m[1] else self._points(m[2]) if VERSION.search(before(m)) else None,
        )
        yield (
            (
                rf"(?<![\w.'’-])([IVX]+)\.?(?:{DASH}([IVX]+)\.?)?(?=(?:(?:,|\s(?:un|vai"
                rf"|līdz))\s[IVX]+(?!\w))*\s({WORD}(?:\s{WORD}){{0,3}}))"
            ),
            self._roman_noun,
        )
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&]|-(?!\d)|\.\w)", self._roman

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"([1-9]\d*0)\s?SV(?!\w)",
            lambda m: f"{self._say(m[1], 'f', governed(before(m)), noun=True)} starptautisko vienību",
        )
        yield (
            START
            + r"(\d{1,3}),(\d{3})(?=\s(?:users|reviews|views|ratings|people|votes|customers|downloads|followers)\b)",
            lambda m: self._say(m[1] + m[2]),
        )
        yield (
            START + r"([1-9]\d+), (\d)(?=\skvadrātmetru(?!\w))",
            lambda m: f"{self._say(m[1])} komats {self._say(m[2], 'm', 'GG')}",
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|''|-?collu(?!\w))",
            lambda m: (
                self._number(m[1], "f", "GG") + " collu"
                if m[0].endswith("u")
                else f"{self._number(m[1], 'f', 'GG')} {decline('colla', 'G', many=not is_one(last_of(m[1])))}"
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not re.fullmatch(YEAR, m[1])
                and not re.search(r"(?:^|[\s(])(?:[\"”“„]|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT][Bb])",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zāčēģīķļņōŗšūž][/:,])|(?<=(?<!\w)[-−–+])|(?<=\d[xX×]))({N})(?:\s?{UNIT})?"
                rf"(?:({DASH}|\slīdz\s)({N}))?(?:\s?({BIGS}){STOP_SIGN})?\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            # In "“Kauss 2014″" the sign closes the name.
            lambda m: (
                None
                if (m[5] == "″" and re.fullmatch(YEAR, m[1]))
                or (m[5] == "st" and re.fullmatch(r"20[0-3]\d", m[1]) and m[0][-1] != ".")
                else self._measure(m, [m[1], m[3]], m[4], UNITS[m[5]], m[6])
            ),
        )
        yield (
            (
                rf"{START}({N})({DASH}|\slīdz\s)({N})(?:\s?({BIGS}){STOP_SIGN})?(?:\s?/\s?({longest_first(PER)})(?!\w))?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%]|\d{1,3}(?:[.,]\d+)?(?:[^\w-]|$))",
            lambda m: "plus " if m[1] == "+" else "mīnus ",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS}){STOP_SIGN}",
            lambda m: self._scaled(m[1], m[2], self._big_case(m)),
        )
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[a-zāčēģīķļņōŗšūž][.,]))({N})(?!\d)", self._plain
        # "5 kg – 10 kg", but "Latvijā – 20 %" is a pause.
        yield (
            rf"(?<=[\w%°€$.])(?:[-–—]|\s[-–—]\s)(?=\d+\s?(?:{UNIT}|{MONEYS}))",
            # "Ņemot 5 kg - 3 €" has a price behind the dash.
            lambda m: (
                " līdz "
                if re.search(rf"\d\s?(?:{UNIT}|{MONEYS}|{BIGS})?\.?$", before(m))
                and not (re.search(rf"\d\s?{UNIT}$", before(m)) and re.match(rf"\d+(?:[.,]\d+)?\s?{MONEYS}", after(m)))
                else None
            ),
        )
        yield (
            r"(?<=\w )[-−–] (?=\d{1,2}\s?(?:°|grād))",
            lambda m: "mīnus " if COLD.search(before(m)) or COLD_AFTER.match(after(m)) else None,
        )
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punkts "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        yield (
            r"(?<![\w./-])(?:km/h|kv\.m|m2|m²|m3|m³|kWh|kg|km|cm|mm|ml|mg|°C|gab\.)(?![\w/-])",
            lambda m: (
                decline(
                    UNITS[m[0].rstrip(".")],
                    {"UU": "G", "NN": "G"}.get(case := governed(before(m)), case[-1]),
                    many=True,
                )
                if re.search(r"(?i)(?<!\w)(?:cik|daudz|maz|vairāki|dažus|par|uz|ar|pāris|simts) $", before(m))
                else None
            ),
        )
        yield (
            r"(?<![\w./-])(?:km/h|m/s|°C)(?![\w/-])",
            lambda m: decline(UNITS[m[0]], "L" if re.search(r"[īāoē]t[sai] $", before(m)) else "N", many=True),
        )
        yield r"(?<=\s)%(?!\w)", lambda m: "procentu" if re.match(r"\s(?:likm|daļ|apjom|no)", after(m)) else "procenti"

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?i)(?<![\w.])({longest_first(DATA['agreeing'])})\s?(?=((?:{WORD}\s?){{1,3}}))",
            lambda m: (
                self._like(m[1], DATA["agreeing"][m[1].lower()])
                + (
                    (self._dear(m[2]) if m[1].lower() in {"cien.", "god."} else None)
                    or ordinal_ending(next_words(m[2])[:1])
                    or "ais"
                )
                + " "
            ),
        )
        yield (
            rf"(?i)(?<![\w.])({'|'.join(DATA['titles'])})\.\s?(?-i:(?=([A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]\w*)(\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]\w)?))",
            # A first name shows a woman, a surname alone does not.
            self._title,
        )
        yield r"(?<=\bp\. )(\d+)\.\s?d\.", lambda m: f"{self._nth(m[1], 'ā')} daļa{self._ends(m)}"
        yield (
            r"(?i)(?<![\w.])pag\.\s?(?=(gad\w+|nedēļ\w+|mēnes\w+|vasar\w+|ziem\w+|rud\w+|pavasar\w+))",
            lambda m: self._like(m[0], f"pagājuš{ordinal_ending([m[1]]) or 'ais'} "),
        )
        yield (
            rf"(?i)(?<![\w.@/&'’-])(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w)",
            self._word,
        )

    def _title(self, m: re.Match[str]) -> str:
        """The reading: "pie dr. Ozoliņas" is "doktores", "dr. Kalniņa pieņem" is "doktore"."""
        man, woman = DATA["titles"][m[1].lower()]
        name = re.match(r"(?:[A-ZĀČĒĢĪĶĻŅŠŪŽ]\.\s?)*([\w-]+)", after(m))
        last = name[1] if name else m[2]
        single = self._single(before(m))
        if last.endswith(("as", "es")):
            return self._like(m[1], decline(woman, "G")) + " "
        if last.endswith(("ai", "ei")):
            return self._like(m[1], decline(woman, "D")) + " "
        if last.endswith(("am", "im")):
            return self._like(m[1], decline(man, "D")) + " "
        if single == "A" and last[-1] == "a":
            # "Saskaņā ar dr. Hirša teikto".
            single = "G"
        if single and not m[3] and last[-1] in "auimēā":
            return self._like(m[1], decline(man, single)) + " "
        acts = name and re.match(
            r"\s(?:pieņem|strād|konsult|operē|ir|būs|teica|saka|vada|lasa|lasīs)\w*", after(m)[name.end() :]
        )
        return self._like(m[1], woman if (m[3] or acts) and (m[2] if m[3] else last)[-1] in "ae" else man) + " "

    @staticmethod
    def _dear(text: str) -> str | None:
        """The ending of "cienījamie vecāki", "cienījamais Ozola kungs"."""
        words = next_words(text)
        words = [{"kgs": "kungs", "gs": "kungs", "kdze": "kundze", "dze": "kundze"}.get(word, word) for word in words]
        if any(word in {"kungs", "kungi", "kundze", "kundzes"} for word in words[:3]):
            title = next(word for word in words if word.startswith(("kung", "kundz")))
            return {"kungs": "ais", "kungi": "ie", "kundze": "ā", "kundzes": "ās"}[title]
        return "ie" if words and words[0][-1] == "i" else None

    # ---- numbers in words ----

    def _say(self, digits: str | int, gender: str = "m", cases: str = "N", *, noun: bool = False) -> str:
        """A count in a case. "simt" and "tūkstoš" stay as they are ahead of a noun."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        if number in {0, 100, 1000} and not noun:
            case = pick(cases, 1)
            name = {0: "nulle", 100: "simts", 1000: "tūkstotis"}[number]
            return decline(name, case)
        out: list[str] = []
        rest = number
        for size, name in SIZES:
            many, rest = divmod(rest, size)
            if many == 1 and size == 1000:
                out.append("tūkstoš")
            elif many:
                case = pick(cases, many)
                out += [self._small(many, "m", case), decline(name, case, many=not is_one(many))]
        if rest or not out:
            out.append(self._small(rest, gender, pick(cases, rest)))
        return " ".join(out)

    @staticmethod
    def _small(number: int, gender: str, case: str) -> str:
        if not number:
            return "nulle"
        hundreds, rest = divmod(number, 100)
        out = [f"{PREFIXES[hundreds] if hundreds > 1 else ''}simt"] if hundreds else []
        if rest == 10:
            out.append("desmit")
        elif 10 < rest < 20:
            out.append(f"{PREFIXES[rest - 10]}padsmit")
        elif rest:
            tens, digit = divmod(rest, 10)
            if tens:
                out.append(f"{PREFIXES[tens]}desmit")
            if digit == 3:
                out.append(THREE[gender][case])
            elif digit:
                out.append(PREFIXES[digit] + (ONE if digit == 1 else COUNTS)[gender][case])
        return " ".join(out)

    def _nth(self, digits: str | int, ending: str = "ais") -> str:
        """An ordinal with a definite ending: only the last word changes."""
        number = int(digits)
        if not number:
            return f"null{ending.replace('ais', 'tais')}" if ending == "ais" else "nulles"
        last = number % 100
        if number % 1000 == 0:
            size, name = (10**6, "miljon") if number % 10**6 == 0 else (1000, "tūkstoš")
            return self._prefix(number // size if number > size else 0) + name + ending
        if not last:
            hundreds = number // 100 % 10
            stem, last = f"{PREFIXES[hundreds] if hundreds > 1 else ''}simt", 100 * hundreds
        elif last < 11:
            stem = ORDINALS[last]
        elif last < 20:
            stem = f"{PREFIXES[last - 10]}padsmit"
        elif last % 10:
            last %= 10
            stem = ORDINALS[last]
        else:
            stem = f"{PREFIXES[last // 10]}desmit"
        first = number - last
        return (f"{self._say(first, noun=True)} " if first else "") + stem + ending

    def _prefix(self, digits: str | int) -> str:
        """A number that grows together with the word after it: "piecstāvu", "divdesmitgadīgs"."""
        number = int(digits)
        if number < 10:
            return PREFIXES[number]
        return self._say(number - number % 10 if 20 < number < 100 else number, noun=True) + (
            f" {PREFIXES[number % 10]}" if 20 < number < 100 and number % 10 else ""
        )

    def _spell(self, digits: str) -> str:
        return " ".join(self._small(int(digit), "m", "N") for digit in digits if digit.isdigit())

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three."""
        out: list[str] = []
        for part in re.findall(r"\d+", written):
            if len(part) < 5:
                out.append(part)
            elif len(part) == 8:
                out += [part[:2], part[2:5], part[5:]]
            else:
                groups = [part[at : at + 3] for at in range(0, len(part), 3)]
                if len(groups[-1]) == 1:
                    groups[-2:] = [groups[-2] + groups[-1]]
                out += groups
        return ", ".join(map(self._spell, out)) + (" X" if written.endswith("X") else "")

    def _long_phone(self, m: re.Match[str]) -> str | None:
        return None if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) or " " in m[0] else self._groups(m[0])

    def _number(self, written: str, gender: str = "m", cases: str = "N", *, noun: bool = False) -> str:
        """The part after "komats" agrees with the noun, the one before it stays."""
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        whole, decimals = parse(written)
        if not decimals:
            return self._say(whole, gender, cases, noun=noun)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        if len(decimals) > 3 or not decimals.strip("0"):
            part = self._spell(decimals)
        else:
            part = " ".join(["nulle"] * zeros + [self._say(decimals, gender, cases, noun=True)])
        return f"{self._say(whole)} komats {part}"

    def _points(self, version: str) -> str:
        return " punkts ".join(self._say(part) for part in version.split("."))

    def _some(self, digits: str | int, name: str, case: str) -> str:
        """A number and its thing in one case, the number itself taken as sure."""
        number = int(digits)
        return f"{self._say(number, gender_of(name), case, noun=True)} {decline(name, case, many=not is_one(number))}"

    def _scaled(self, written: str, big: str, cases: str) -> str:
        """A number with its thousands or millions: "50k", "2,5 milj."."""
        name = BIG[big]
        whole, decimals = parse(written)
        if name == "tūkstotis" and whole == 1 and not decimals:
            return "tūkstoš"
        if (whole, decimals) == (1, "5"):
            return f"pusotr{ONE['m'][cases[0].replace('U', 'N')]} {decline(name, cases[0].replace('U', 'N'))}"
        last = last_of(written)
        case = pick(cases, last)
        return f"{self._number(written, 'm', cases, noun=True)} {decline(name, case, many=not is_one(last))}"

    # ---- dates and times ----

    @staticmethod
    def _single(text: str) -> str | None:
        """The case that a preposition gives to one thing, or None."""
        found = GOVERNOR.search(text)
        return PREPOSITIONS[found[1].lower()][0] if found else None

    def _when(self, m: re.Match[str]) -> str:
        """The case of a date that shows none: "on" a day unless it is a label or stands alone."""
        text = before(m)
        if case := self._single(text):
            return case
        if PAPER.match(after(m)):
            return "G"
        if DONE.search(text):
            return "L"
        if not text.strip() and re.match(r"\s?[a-zāčēģīķļņōŗšūž]", after(m)):
            return "L"
        return "N" if re.search(r"(?:[:|(,–/-]\s?|^\s*|\bir )$", text) and not WEEKDAY.search(text) else "L"

    @staticmethod
    def _month_ending(ending: str) -> str:
        table = {
            "s": "ais",
            "is": "ais",
            "a": "ā",
            "am": "ajam",
            "im": "ajam",
            "u": "o",
            "i": "o",
            "ā": "ajā",
            "ī": "ajā",
        }
        return table[ending]

    @staticmethod
    def _month_case(ending: str) -> str:
        return {"s": "N", "a": "G", "m": "D", "u": "A", "i": "A"}.get(ending[-1], "L")

    def _date(self, day: str, month: str, year: str | None, case: str) -> str | None:
        """The year comes first: "divi tūkstoši divdesmitā gada piektais maijs"."""
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        of = f"{self._nth(year, 'ā')} gada " if year else ""
        return f"{of}{self._nth(day, DEFINITE['m', False][case])} {decline(MONTHS[int(month) - 1], case)}"

    @staticmethod
    def _span(m: re.Match[str], first: str, last: str) -> str:
        return f"{'' if AFTER_NO.search(before(m)) else 'no '}{first} līdz {last}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, last_month, year = m.groups()
        if VERSION.search(before(m)) or not is_date(day, month or last_month) or not is_date(last, last_month):
            return None
        end = self._date(last, last_month, None, "D")
        of = f"{self._nth(year, 'ā')} gada " if year else ""
        first = self._date(day, month, None, "G") if month else self._nth(day, "ā")
        return f"{'' if AFTER_NO.search(before(m)) else 'no '}{of}{first} līdz {end}"

    def _short_month(self, m: re.Match[str]) -> str | None:
        first, last, name, year = m.groups()
        month = str(MONTH_SHORT[name.lower()])
        if not is_date(first, month) or (last and not is_date(last, month)):
            return None
        if last:
            of = f"{self._nth(year, 'ā')} gada " if year else ""
            return self._span(m, of + self._nth(first, "ā"), f"{self._date(last, month, None, 'D')}")
        return self._date(first, month, year, self._when(m))

    def _days_of_month(self, m: re.Match[str]) -> str | None:
        """The row "17.-25. janvārī" is said as "from the 17th to the 25th"."""
        first, last, stem, ending = m.groups()
        if not is_date(first, "1") or not is_date(last, "1"):
            return None
        case = self._month_case(ending)
        if case == "G" and not AFTER_NO.search(before(m)):
            return f"{self._nth(first, 'ā')} līdz {self._nth(last, 'ā')} {stem}{ending}"
        month = "D" if case in "NLD" else case
        ends = decline(MONTHS[self._month(stem)], "D") if month == "D" else stem + ending
        ends = ends.capitalize() if stem[0].isupper() else ends
        return self._span(m, self._nth(first, "ā"), f"{self._nth(last, DEFINITE['m', False][month])} {ends}")

    @staticmethod
    def _month(stem: str) -> int:
        return next(n for n, name in enumerate(DATA["month_stems"]) if re.fullmatch(name, stem.lower()))

    def _bare_date(self, m: re.Match[str]) -> Said:
        """A date is "13.04.", and "13.04" only next to words that say so."""
        text = before(m)
        follows = after(m)
        if (
            not is_date(m[1], m[2])
            or VERSION.search(text)
            or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", follows)
            or re.search(
                r"(?i)(?<!\w)(?:pants|panta|pantā|punkt\w*|nr\.?"
                r"|atiet|pienāk|izbrauc|ierodas|izlido|vilciens|reiss|autobuss) $",
                text,
            )
        ):
            return None
        sure = (
            m[3] and len(m[2]) == 2 and (re.match(r"\s?(?:[a-zāčēģīķļņōŗšūž,;)–-]|$)", follows) or self._single(text))
        )
        near_day = len(m[2]) == 2 and DATE_NEAR.search(text)
        if near_day and (int(m[1]) > 24 or (int(m[1]) > 12 and m[2][1] not in "05")):
            sure = True
        dated = len(m[2]) == 2 and (WEEKDAY.search(text) or re.search(r"(?i)datums?:? $", text) or int(m[1]) > 24)
        if not (sure or (dated and m[2][0] == "0") or (WEEKDAY.search(text) and m[3])):
            return None
        said = self._date(m[1], m[2], None, self._when(m))
        ends = m[3] and re.match(r"\s*(?:$|\n)|\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]", follows)
        return said and (f"{said}." if ends else said)

    @staticmethod
    def _day(m: re.Match[str]) -> str:
        """The reading: "sestdiena", or "sestdien" where the line has "svētdien" written out."""
        line = before(m).rpartition("\n")[2] + after(m).partition("\n")[0]
        written = re.search(r"(?i)(?<!\w)(?:pirm|otr|treš|ceturt|piekt|sest|svēt)dien(?!\w)", line)
        return decline(DAYS[m[1].lower()], "N").removesuffix("a" if written else "\0")

    def _day_range(self, m: re.Match[str]) -> str | None:
        """Days like "P-Pk" and "O.-S.", where something shows that they are days."""
        first, last = m[1], m[2]
        if len(first) < 3 and not (
            first[0].isupper()
            and last[0].isupper()
            and (
                re.search(r"(?i)(?:laiks|laiki|strādā\w*|atvērt\w*|dienās|katru dienu)[^\n]{0,30}$|^\s*$", before(m))
                or re.match(r"[.:]?\s?(?:no |plkst\.? ?)?\d", after(m))
            )
        ):
            return None
        return self._span(m, decline(DAYS[first.lower()], "G"), decline(DAYS[last.lower()], "D"))

    def _years(self, m: re.Match[str]) -> str | None:
        first, _, last, word = m.groups()
        if int(first) >= int(last):
            return None
        if int(first) < 1700 or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)):
            return None
        # "1914.-1918. g. karš".
        if word == "g." and (words := next_words(after(m))) and words[0].islower() and words[0] not in STOP:
            # "1901.-1903. g. celta baznīca" was built in those years.
            word = "gadā" if re.search(r"\w(?:[āēīo]|el|ik|ūv)t(?:a|s|i|as)$", words[0]) else "gada"
        case = {"gada": "G", "gadu": "A", "gadus": "A"}.get(word or "", "D")
        if word == "gadā" and m[4] == "g.":
            return f"{self._nth(first, 'ajā')} līdz {self._nth(last, 'ajā')} gadā"
        if not word and count_form(next_words(after(m)), int(last))[1] and re.match(r"\s[a-zāčēģīķļņōŗšūž]", after(m)):
            return None
        if case != "D":
            ending = "ā" if case == "G" else "o"
            return f"{self._nth(first, ending)} līdz {self._nth(last, ending)} {word}"
        return self._span(m, self._nth(first, "ā"), f"{self._nth(last, 'ajam')} gadam")

    def _bare_year(self, m: re.Match[str]) -> str | None:
        """After "kopš" a year needs its word: "kopš 1998"; a year with nothing before it is said as a count."""
        if HAPPENED.search(before(m)) and NO_NOUN.match(after(m)):
            return f"{self._nth(m[1], 'ajā')} gadā"
        found = GOVERNOR.search(before(m))
        if not found or not NO_NOUN.match(after(m)) or m[1][-2:] == "00":
            return None
        if (word := found[1].lower()) not in {"kopš", "no", "pēc", "pirms", "līdz"}:
            return None
        return f"{self._nth(m[1], 'ajam')} gadam" if word == "līdz" else f"{self._nth(m[1], 'ā')} gada"

    def _verses(self, chapter: str, verses: str) -> str:
        rows = [
            " līdz ".join(self._say(verse) for verse in re.findall(r"\d+", row)) for row in re.split(r"\s?,\s?", verses)
        ]
        return f"{self._say(chapter)}, " + " un ".join(filter(None, [", ".join(rows[:-1]), rows[-1]]))

    def _clock(self, hour: str, minutes: str | None, case: str) -> str:
        """The hour declines as many: "astoņos trīsdesmit", "no vieniem līdz trijiem"."""
        number = int(hour)
        if not number and not minutes:
            return {"D": "pusnaktij", "L": "pusnaktī"}.get(case, "pusnakts")
        ending = COUNTS["m"][case]
        if not number:
            said = "nulle"
        elif number % 10 == 3 and number != 13:
            said = {"D": "trijiem", "L": "trijos"}.get(case, "trīs")
        elif case == "N":
            said = self._say(number % 10 if number > 20 else number)
        elif number < 10 or number > 20:
            said = PREFIXES[number % 10] + ending
        else:
            said = self._small(number, "m", "N") + ending
        said = f"divdesmit {said}" if number > 20 else said
        if not minutes or minutes == "00":
            return f"{said} nulle" if not number and minutes else said
        if is_round(int(minutes)):
            return f"{said} {self._say(minutes)}"
        return f"{said} un {self._some(minutes, 'minūte', case)}"

    def _o_clock(self, m: re.Match[str]) -> str:
        """The case of an hour: "no", "līdz", "pēc" and "ap" take one form."""
        found = re.search(
            r"(?i)(?<!\w)(no|līdz|pēc|pirms|ap|kopš|uz|ar|par) (?:~|apmēram |aptuveni |jau |pat )?$", before(m)
        )
        if found or re.search(
            r"(?i)(?<!\w)(?<!as )(?<!\. )(?:līdz|pēc|pirms) (?:pirm|otr|treš|ceturt|piekt|sest|svēt)d\w*\.?,? $",
            before(m),
        ):
            return "D"
        return "N" if re.search(r"(?i)(?:(?<!\w)ir|laiks:|rāda) $", before(m)) else "L"

    @staticmethod
    def _is_beaten(m: re.Match[str]) -> bool:
        """Whether "24:23" is a score: the words of a win or a loss are near and none of a beginning."""
        text = before(m)
        return bool(BEATEN.search(text)) and not re.search(
            r"(?i)(?:sāk|beidz|plkst|pulkst)[^.!?\n]*$|(?:vakar|šodien|rīt) $", text
        )

    def _is_time(self, m: re.Match[str]) -> bool:
        """Whether "9.30" is an hour and no decimal number."""
        text, follows = before(m), after(m)
        if re.fullmatch(r"\s*", text) and m[2] >= "10" and re.match(r"\s[a-zāčēģīķļņōŗšūž]+[^\Wu\d](?!\w)", follows):
            return True
        if VERSION.search(text) or re.search(r"(?i)(?:pant\w*|punkt\w*|nr\.?|cena|maksā) $", text):
            return False
        earlier = re.search(r"\d\d?[.:]\d\d(?:,| un| vai)? (?:nevis |bet |ne )?$", text)
        if earlier and m[2][1] in "05" and TIME.search(text[: earlier.start()]):
            return True
        if WEEKDAY.search(text) or OPENED.search(text) or re.match(r"\s?(?:no rīta|vakarā|naktī|pēcpusdienā)", follows):
            return True
        if TRAVEL.search(text) and not re.search(r"(?i)(?:cena|biļet|maks)[^!?\n]*$", text):
            return True
        if re.search(rf"(?i){MONTH_STEM}(?:is|s|ā|ī|a),? $|\.[IVX]+\.?,? $|\.[01]\d\.,? $|\d\d\d\d\.?,? $", text):
            return True
        if m[2] == "00" and re.search(r"(?i)(?<!\w)(?:teica|saka|rakstīts|norādīts|sarunāts|solīja|domāju) $", text):
            return True
        if m[2][1] not in "05" or not (NO_NOUN.match(follows) or re.match(r"\s[a-zāčēģīķļņōŗšūž]", follows)):
            return False
        if re.search(r"(?i)(?:pirmdien|otrdien|trešdien|ceturtdien|piektdien|sestdien|svētdien)[^\d!?\n]{0,30}$", text):
            return True
        return bool(TIME.search(text)) or (
            bool(re.search(r"(?i)(?<!\w)(?:līdz|no|ap|pēc|pirms) $", text))
            and count_form(next_words(follows), 5)[1] is None
        )

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, last, last_sign, last_minutes = m.groups()
        text = before(m)
        colon = ":" in {sign, last_sign}
        opened = OPENED.search(text)
        if SCORE.search(text) and not minutes and not opened:
            return None
        if (
            not colon
            and not (minutes and last_minutes)
            and not ((opened or WEEKDAY.search(text)) and int(first) < int(last))
        ):
            return None
        if (
            not colon
            and minutes
            and not (opened or AFTER_NO.search(text) or (minutes[1] in "05" and last_minutes[1] in "05"))
        ):
            return None
        sure = minutes and last_minutes and ("00" in {minutes, last_minutes} or int(first) > 9)
        if count_form(next_words(after(m)), int(last))[1] and not colon and not opened and not sure:
            return None
        ends = self._clock(first, minutes, "D"), self._clock(last, last_minutes, "D")
        return ", ".join(ends) if re.search(r"(?i)(?<!\w)(?:līdz|ap) $", text) else self._span(m, *ends)

    # ---- ordinals ----

    def _chain(self, m: re.Match[str], short: str | None = None) -> Said:
        """One ordinal or a row of them with their noun: "5. klasē", "11. un 25. jūlijā", "no 2. līdz 4. klasei"."""
        text, follows, end = before(m), after(m), ""
        parts = re.split(r"(\d+)\.?", m[1])
        numbers, joints = parts[1::2], parts[2:-1:2]
        if (
            any(len(number) > 1 and number[0] == "0" for number in numbers)
            and len(numbers) == 1
            and len(numbers[0]) > 2
        ):
            return None
        words = next_words(follows)
        if short:
            case = self._short_case(short, text, words, follows)
            ending = DEFINITE[gender_of(short.rpartition(" ")[2]), False][case]
            noun = f" {short}" if case == "N" and " " in short else f" {self._short_noun(short, case)}"
            if (m.lastindex or 0) > 2:
                noun += f" {WORDS[re.sub(r'(?<=[.])(?=[^.])', ' ', m[3].replace(' ', ''))]}"
            if m[0].endswith(".") and re.match(r"\s*(?:$|\n)|\s[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]", follows):
                end = "" if short == "gads" and case == "G" and not text.strip() else "."
        else:
            noun = " " if re.match(r"\S", follows) else ""
            if words and words[0][0].isupper():
                listed = re.search(r"(?:^|\n)\W*$", text)
                known = CAPITALS.match(words[0]) or re.match(MONTH, words[0])
                if not (known or listed or (re.match(r"\S", follows) and not re.search(r"[a-zāčēģīķļņōŗšūž] $", text))):
                    return None
                if not known:
                    return f"{self._nth(numbers[0])}." if len(numbers) == 1 else None
            ending = ordinal_ending(words, int(numbers[-1])) or "ais"
            if words and re.match(r"kategorij|pakāp", words[0]):
                ending = ordinal_ending(words[:1]) or ending
        endings = [ending] * len(numbers)
        if AFTER_NO.search(text) and any(re.search("līdz|[-–—]", joint) for joint in joints):
            endings[0] = "ās" if ending in {"ajai", "ās"} else "ā"
        out = self._nth(numbers[0], endings[0])
        for joint, number, one in zip(joints, numbers[1:], endings[1:], strict=True):
            sign = joint.strip()
            out += {"/": ", ", ",": ", "}.get(sign, " līdz " if sign in "-–—" else f" {sign} ") + self._nth(number, one)
        return out + noun + end

    @staticmethod
    def _short_noun(short: str, case: str) -> str:
        first, _, rest = short.rpartition(" ")
        return f"{first} {decline(rest, case)}".strip()

    @staticmethod
    def _class_owns(follows: str) -> bool:
        """Whether a noun of the class comes next: "9.-12. kl. skolēniem"."""
        noun = re.match(r"\s([a-zāčēģīķļņšūž]{4,})", follows)
        return bool(noun) and noun[1] not in STOP and not re.search(r"(?:[āēīo]|brauc|dodas)$", noun[1])

    def _class(self, m: re.Match[str]) -> str:
        case = "G" if self._class_owns(after(m)) else self._single(before(m)) or "N"
        return decline("klase", case)

    def _short_case(self, short: str, text: str, words: list[str], follows: str) -> str:
        if short in {"gads", "gadsimts", "mācību gads"}:
            if not text.strip() and re.match(r"\s[A-Z]\w+\s", follows) and not re.match(r"\s\w+[āēīū]s?\s", follows):
                # "2015. g. VW Passat".
                return "G"
            if re.match(
                (
                    rf"\s?\d\d?\.\s?(?:pus|gad|ceturks|desmit|{SHORT_MONTH})"
                    rf"|\s?\d\d?\.\s?(?:-\s?\d\d?\.\s?)?(?:{MONTH_STEM}|gad)|\s?{MONTH_STEM}|\s?\d\d?\.\d\d?\."
                ),
                follows,
            ):
                return "G"
            if (
                words
                and re.match(r"\s?[a-zāčēģīķļņōŗšūž]", follows)
                and words[0].lower() not in STOP
                and words[0][:2] != "jā"
            ):
                return "G"
            is_listed = re.search(r"[,:(] $", text) and re.match(r"\s*(?:$|[,;)])", follows)
            return self._single(text) or ("N" if is_listed else "L")
        if short == "klase" and self._class_owns(follows):
            return "G"
        if re.search(r"(?i)(?<!\w)(?:sk\.|skat\.|skatīt|skaties|atver\w*|lasi\w*|ieguv\w*|izcīnīj\w*) $", text):
            return "A"
        return self._single(text) or "N"

    def _written_ending(self, m: re.Match[str]) -> str | None:
        """Ordinals like "90-tie", "1-ā", "2.ais"."""
        written = re.sub(r"^\d+\.?\s?-?\s?", "", m[0])
        if (re.search(r"\d\s", m[0]) and "-" not in m[0]) or (written in {"am", "os", "o"} and "-" not in m[0]):
            return None
        ending = written if written in WRITTEN_ENDINGS else written[1:]
        return self._nth(m[1], "ajam" if ending == "am" else ending)

    def _compound(self, m: re.Match[str]) -> str:
        word = m[2]
        if any(re.match(part, f"{word} ") for part in DATA["compounds"]):
            return self._prefix(m[1]) + word
        gender, case = count_form([word], int(m[1]))
        return f"{self._say(m[1], gender, case or 'N', noun=True)} {word}"

    # ---- what the steps say ----

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[:1].upper() + said[1:] if written[:1].isupper() else said

    @staticmethod
    def _is_attributive(m: re.Match[str], unit: str) -> bool:
        """Units like "5 kg maiss", "2 h laikā", "30 % atlaide": the unit is a genitive ahead of its noun."""
        follows = after(m)
        if not (found := HEADS.match(follows)):
            return False
        # "20 % atlaides" and "5 l laikā" both have a noun, but "10 % sodu" is a part of them.
        return not (
            unit == "procents" and re.match(r"\s(?!daļ)\w+(?:as|es|u)(?!\w)", follows) and "gar" not in found[0]
        )

    def _measure(
        self,
        m: re.Match[str],
        written: list[str | None],
        big: str | None,
        name: str,
        per: str | None,
        *,
        minus: bool = False,
    ) -> str:
        """A number or a range with its unit or money, all in the case that the words around it ask for."""
        text = before(m)
        numbers = [number for number in written if number]
        cases = has_done(m) or governed(text)
        if LONG.match(after(m)):
            cases = "AA"
        elif self._is_attributive(m, name) or WIDTHS.match(after(m)):
            cases = "GG"
        elif (
            name == "procents"
            and re.match(r"\s(?:gadījumu|gadījumos)(?!\w)", after(m))
            and cases not in {"GD", "AD", "DD"}
        ):
            cases = "LL"
        elif re.search(r"\d\s?[xX×]\s?$", text):
            # "3x8 m".
            cases = "NN" if cases == "AA" else cases
        elif cases == "NN" and SURE.search(text) and re.match(r"\s[a-zāčēģīķļņōŗšūž]", after(m)) is None:
            cases = "NN"
        joint = " un " if re.search(r"(?i)(?<!\w)starp $", text) else " līdz "
        if re.search(r"(?i)(?<!\w)līdz $", text):
            joint = ", "
        if name == "grāds pēc Celsija" and cases in {"UU", "NN", "AA"} and COOK.search(text):
            cases = "LL"
        if len(numbers) > 1 and re.search(r"\d\s[-–—]\s", m[0]) and parse(numbers[0]) > parse(numbers[1]):
            joint = " – "
        gender = gender_of(name)
        out = "mīnus " if minus else ""
        cents = name in MONEY.values() and not big and any(re.search(r"[.,]\d\d$", number) for number in numbers)
        for number in numbers[:-1]:
            if cents:
                out += self._with_name(number, None, name, gender, cases) + joint
                continue
            out += self._number(number, "m" if big else gender, cases, noun=True) + joint
        # "no 5 līdz 10 kg": the last one follows "līdz" itself.
        if len(numbers) > 1 and AFTER_NO.search(text) and cases != "GG":
            cases = "DD"
        out += self._with_name(numbers[-1], big, name, gender, cases)
        if per:
            out += self._per(per, name)
        ends = m[0].endswith(".") and re.match(r"\s*(?:$|\n)|\s\(?[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ]", after(m))
        return out + ("." if ends else "")

    @staticmethod
    def _per(per: str, name: str) -> str:
        if name in MONEY.values() and per in PAR:
            return f" par {PAR[per]}"
        return f" {PER[per]}" if per in PER else f" uz {PAR[per]}"

    def _with_name(self, written: str, big: str | None, name: str, gender: str, cases: str) -> str:
        whole, decimals = parse(written)
        if big:
            return f"{self._scaled(written, big, cases)} {decline(name, 'G', many=True)}"
        if (whole, decimals) == (1, "5") and name in {"stunda", "litrs", "kilograms", "kilometrs", "metrs", "tonna"}:
            case = pick(cases, 1)
            return f"pusotr{ONE[gender][case]} {decline(name, case)}"
        if name in set(MONEY.values()) and len(decimals) == 2:
            case = pick(cases, whole)
            said = f"{self._say(whole, gender, cases, noun=True)} {self._thing(name, whole, cases)}" if whole else ""
            if not decimals.strip("0"):
                return said or f"nulle {decline(name, case, many=True)}"
            small = "santīms" if name == "lats" else "cents"
            cents = f"{self._say(decimals, 'm', cases, noun=True)} {self._thing(small, int(decimals), cases)}"
            return f"{said} un {cents}" if said else cents
        last = int(decimals) if decimals else whole
        return f"{self._number(written, gender, cases, noun=True)} {self._thing(name, last, cases, decimals)}"

    @staticmethod
    def _thing(name: str, number: int, cases: str, decimals: str = "") -> str:
        """The unit after a number: after ten, twenty or a thousand the genitive is right in two cases at once."""
        if number and number % 1000 == 0 and number > 1000 and not decimals:
            return decline(name, "G", many=True)
        if is_round(number) and (cases[-1] in "UA" or (number % 100 == 0 and cases == "NN")):
            return decline(name, "G", many=True)
        return decline(name, pick(cases, number), many=not is_one(number))

    def _part(self, number: int) -> str:
        """The first half of "ceturtdaļa", "astotdaļa"."""
        return self._nth(number, "")

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> Said:
        text = before(m)
        if "/" in m[0] and (
            first >= last or re.search(r"(?i)(?:nr\.?|numur\w*|iela|ielā|dz\.|klas\w+|grupa) $|\d ?$", text)
        ):
            return None
        if "/" in m[0] and last == 10 and not unit and not whole:
            return f"{self._say(first)} no desmit" if first > 1 else "viena desmitā daļa"
        cases = governed(text)
        case = pick(cases, 1)
        # "1/2 glāzi" is "pusglāzi", "1/4 glāzi" is a quarter of a glass.
        if not unit and not whole and (noun := PARTS.match(after(m))) and noun[2] in "iu":
            if (first, last) == (1, 2):
                return f"pus{noun[1]}{noun[2]}", m.end() + noun.end()
            part = f"{self._part(last)}daļa"
            share = self._some(first, part, "A") if first > 1 else decline(part, "A")
            return f"{share} {noun[1]}{'es' if noun[2] == 'i' else 'as'}", m.end() + noun.end()
        if re.match(r"\sdaļ", after(m)):
            ending = ordinal_ending(next_words(after(m))) or "ā"
            gender, noun_case = count_form(next_words(after(m)), first)
            return f"{self._say(first, gender, noun_case or 'N')} {self._nth(last, ending)}"
        if (first, last) == (1, 2):
            if whole == "1":
                gender = gender_of(UNITS[unit]) if unit else count_form(next_words(after(m)), 1)[0]
                return f"pusotr{ONE[gender][case]}" + (f" {decline(UNITS[unit], case)}" if unit else "")
            if unit and not whole:
                return f"pus{decline(UNITS[unit], case)}"
            half = decline("puse", case)
            return (
                f"{self._say(whole, 'm', cases)} ar pusi"
                + (f" {self._thing(UNITS[unit], int(whole), cases)}" if unit else "")
                if whole
                else half
            )
        part = f"{self._part(last)}daļa"
        said = decline(part, case) if first == 1 else self._some(first, part, pick(cases, first))
        follows = f" {decline(UNITS[unit], 'G')}" if unit else ""
        return f"{self._say(whole, 'm', cases)} un {said}{follows}" if whole else said + follows

    def _score(self, m: re.Match[str]) -> str:
        parts = [part for part in m.groups() if part]
        big = max(map(int, parts)) > 20
        return (" pret " if big else " ").join(map(self._say, parts))

    def _net(self, m: re.Match[str]) -> str:
        return f"{self._say(m[1])} G"

    def _address(self, m: re.Match[str]) -> str | None:
        """A house and its flat: "Brīvības ielā 21A-5"."""
        if not STREET.search(before(m)) or (not m[2] and not m[3] and not m[4]):
            return None
        out = self._say(m[1]) + (f" {m[2]}" if m[2] else "") + (f" korpuss {self._say(m[3])}" if m[3] else "")
        return out + (f", {self._say(m[4])}" if m[4] else "") + (f" {m[5]}" if m[5] else "")

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "A4", "TV3", "B600", "KB 958314"."""
        name, _hyphen, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" punkts {self._number(decimals)}"
        return f"{name} {number}" + (f" {letter}" if letter else "")

    def _century(self, m: re.Match[str]) -> str | None:
        number = from_roman(m[1])
        if roman(number) != m[1]:
            return None
        case = self._short_case("gadsimts", before(m), next_words(after(m)), after(m))
        era = f" {WORDS[re.sub(r'(?<=[.])(?=[^.])', ' ', m[2].replace(' ', ''))]}" if m[2] else ""
        return f"{self._nth(number, DEFINITE['m', False][case])} {decline('gadsimts', case)}{era}"

    def _roman_noun(self, m: re.Match[str]) -> str | None:
        first, last, words = m[1], m[2], m[3].split()
        if not ROMAN_NOUN.match(words[0].lower()) or roman(from_roman(first)) != first:
            return None
        if last and roman(from_roman(last)) != last:
            return None
        if words[0].lower() in {"gs", "gs."}:
            ending = "ā" if len(words) > 1 else "ajā"
        else:
            ending = ordinal_ending(words, from_roman(first)) or "ais"
        said = self._nth(from_roman(first), ending)
        if last:
            said += f" līdz {self._nth(from_roman(last), ending)}"
        return self._like("A" if words[0][0].isupper() else "a", said)

    def _roman(self, m: re.Match[str]) -> str | None:
        """The number of a king takes the ending of his name: "Elizabetes II"."""
        number = from_roman(m[1])
        if roman(number) != m[1]:
            return None
        ahead = before(m)
        if KINGS.search(ahead):
            return self._nth(number, ordinal_ending([ahead.split()[-1]]) or "ais").capitalize()
        if number in {1, 5, 10}:
            word = re.search(r"(?i)(?<!\w)(?:daļa|nodaļa|sējums|fāze|grupa|kategorija|tips|līmenis) $", ahead)
            return self._say(number) if word else None
        return self._say(number)

    def _range(self, m: re.Match[str]) -> str | None:
        first, sign, last, big, per = m.groups()
        words = next_words(after(m))
        text = before(m)
        number = last_of(last)
        cases = "DD" if sign.strip() == "līdz" else governed(text)
        gender, case = count_form(words, number, cases)
        if big:
            return f"{self._number(first, 'm', cases, noun=True)} līdz {self._scaled(last, big, self._big_case(m))}"
        if sign.strip() == "līdz" and AFTER_NO.search(text):
            until = "G" if case == "G" and len(words) > 1 and words[1].lower() not in STOP else "D"
            return f"{self._say_plain(first, gender, 'D')} līdz {self._say_plain(last, gender, until)}"
        if case is None:
            case = pick(cases, 2) if parse(last)[0] < 1900 else "N"
        tail = f" {PER[per]}" if per else ""
        joint = " un " if re.search(r"(?i)(?<!\w)starp $", text) else " līdz "
        joint = ", " if re.search(r"(?i)(?<!\w)līdz $", text) else joint
        noun = bool(words)
        # "1-2 naktis" says how long.
        if case == "N" and first == "1" and words and not SURE.search(text):
            case = "A" if cases == "AA" or re.match("nakt|dien|stund|nedēļ|minūt|reiz", words[0].lower()) else case
        return f"{self._say_plain(first, gender, case, noun)}{joint}{self._say_plain(last, gender, case, noun)}{tail}"

    def _say_plain(self, written: str, gender: str, case: str, noun: bool = False) -> str:
        return self._number(written, gender, case, noun=noun)

    @staticmethod
    def _big_case(m: re.Match[str]) -> str:
        cases = has_done(m) or governed(before(m))
        # "Par 30 000 devu iegādāšanos", "desmit tūkstošus gadu vecs".
        if (cases[-1] == "D" and PURPOSE.match(after(m))) or SIZE.match(after(m)):
            return "GG"
        if cases in {"UU", "NN"} and OLD.match(after(m)):
            return "AA"
        if re.match(rf"(?:\s?{MONEYS})?\s(?:{'|'.join(DATA['heads'])})", after(m)):
            return "GG"
        return cases

    @staticmethod
    def _is_price(written: str, text: str, follows: str) -> bool:
        """After a word of prices, or in a list of them: "maize 1,80, piens 0,99"."""
        if not re.search(r",\d\d$", written) or not re.match(
            r"\s*(?:$|\n|[,;](?!\d)|\.(?:\s|$))|\s(?:un|par|uz|bet)\s", follows
        ):
            return False
        if PRICED.search(text):
            return True
        # "Saldējums 1,20" and nothing else.
        if (
            written[-1] in "05"
            and 0 < int(written[:-3]) < 40
            and re.fullmatch(r"(?:.*\n)?[A-ZĀČĒĢĪĶĻŅŠŪŽ]?[a-zāčēģīķļņšūž]{3,}(?: [a-zāčēģīķļņšūž]{3,})? ", text)
            and not follows.strip(" .\n")
            and not MEASURES.search(text)
        ):
            return True
        around = text + written + follows
        rows = re.findall(r"[a-zāčēģīķļņšūž]{3} \d{1,3},\d\d(?=\s*(?:$|\n|[,;](?!\d)|\.(?:\s|$)))", around)
        return len(rows) > 1 and not re.search("[%°]", around) and not MEASURES.search(around)

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it: "2 sievietes", "21 diena", "trim bērniem"."""
        written, text, follows = m[1], before(m), after(m)
        if self._is_price(written, text, follows):
            whole, cents = written.split(",")
            if not int(whole):
                return self._some(cents, "cents", "N") if int(cents) else "nulle"
            case = "D" if re.search(r"(?i)(?<!\w)(?:no|līdz) $", text) else "N"
            return self._say(whole, "m", case) + (f" {self._say(cents)}" if int(cents) else "")
        if re.fullmatch(r"0\d+", written):
            return self._groups(written)
        words = next_words(follows) if re.match(r"\s?[^\W\d_]", follows) else []
        whole, decimals = parse(written)
        number = int(decimals) if decimals else whole
        # "5 klase" without the stop of an ordinal.
        if (
            words
            and not decimals
            and 1 < whole < 1000
            and not CODE.search(text)
            and re.fullmatch("|".join(DATA["ordered"]), words[0].lower())
        ):
            return self._nth(whole, ordinal_ending(words) or "ais")
        named = bool(words) and words[0][0].isupper()
        cases = governed(text, bool(words) and not named and (words[0] == "no" or words[0] not in STOP))
        gender, case = count_form(words, number, cases)
        # "1998 Amerikas valstis", "5 Ministru kabineta vietne" are no counts.
        if named and (re.fullmatch(YEAR, written) or (not text.strip() and case == "G")):
            gender, case = "m", "N"
        # The number of a section: "termini 1 Likumā ir".
        if written == "1" and case == "L" and words[0][0].isupper():
            return "viens"
        # "8,6 gaismas gadu".
        if [word.lower() for word in words[:2]] in (["gaismas", "gadu"], ["gaismas", "gadi"], ["gaismas", "gadus"]):
            gender, case = "m", {"u": "G", "i": "N", "s": "A"}[words[1][-1].lower()]
        if text.endswith(("mēs ", "Mēs ")):
            case = None
        attached = words[0][-1] == "u" and len(words) > 1 and words[1][0].islower() if words else False
        if (
            attached
            and is_one(number)
            and number > 1
            and GOVERNOR.search(text)
            and words[1].endswith(("u", "i", "as", "es"))
            and words[1].lower() not in STOP
        ):
            gender, case = gender if case == "G" else "m", "G"
        gender_known = (
            words
            and words[0].lower() not in DATA["same"]
            and words[0].lower() not in STOP
            and words[0].lower() not in DATA["adverbs_after"]
        )
        # "1,5 stundas", "1,5 gada".
        if (whole, decimals) == (1, "5") and words and words[0].endswith(("u", "as", "a")):
            return "pusotr" + ("u" if words[0].endswith("u") else "as" if words[0].endswith("as") else "a")
        if (
            not is_one(number)
            and not decimals
            and (these := OF_THESE.search(text))
            and (words[0][-1] in ("u" if these[0].lower() == "to " else "uāao") if words else these[0].lower() != "to ")
        ):
            gender, case = "m", "G"
        elif not is_one(number) and not decimals and case in {None, "N"} and (led := LEADING.search(text)):
            leading = "f" if led[1] in {"ās", "ām"} or led[3] else "m"
            if case is None or (leading == gender and led[1] not in {"iem", "ām"}) or led[2]:
                gender, case = leading, {"os": "L", "ās": "L", "iem": "D", "ām": "D"}.get(led[1] or "", "N")
        # After ten or a thousand the genitive says nothing about the case of the number.
        if case is None or (case == "G" and is_round(number)):
            cases = self._big_case(m) if words and case else cases
            is_year = not words and re.fullmatch(YEAR, written)
            case = (
                "NN"
                if is_year
                or re.match(r"\s?[x×]|\sreiz ", follows)
                or (case is None and gender_known and is_one(number))
                else cases
            )
        if is_one(number) and case == "A" and words[0].endswith("u") and gender == "m" and cases == "GG":
            case = "G"
        return self._number(written, gender, case, noun=bool(words) and words[0].lower() not in STOP)

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if written[1:].islower() or "." in written else None)
        # "iPhone 14 Pro Max", "The car is red."
        if said is None or written == "Max" or is_english(m):
            return None
        if said == "mobilais tālrunis":
            found = GOVERNOR.search(before(m))
            case = "A" if found and found[1].lower() == "pa" else self._single(before(m))
            case = case or ("G" if re.search(r"[īāoē][tš]ā $", before(m)) else "N")
            return self._like(written, f"mobil{DEFINITE['m', False][case]} {decline('tālrunis', case)}")
        if said in DATA["declined"] and re.match(rf"(?: un \S+)?\s(?:{'|'.join(DATA['lessons'])})", after(m)):
            said = decline(said, "G")
        # "Pa tālr." and "uz tālr.": the noun goes with its preposition.
        if said in DATA["declined"] and (found := GOVERNOR.search(before(m))):
            said = decline(said, "A" if found[1].lower() == "pa" else PREPOSITIONS[found[1].lower()][0])
        ends = written.lower() in ENDERS and re.match(r"\s*(?:$|\n|[“\")]*\s+[A-ZĀČĒĢĪĶĻŅŌŖŠŪŽ„])", after(m))
        return self._like(written, said) + ("." if ends else "")
