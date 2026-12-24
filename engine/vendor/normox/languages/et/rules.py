"""Estonian: a number takes the case of its noun, and the noun's own ending tells which case that is."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER = DATA["units"], DATA["money"], DATA["big"], DATA["per"]
MONTHS, SHORT_MONTHS, DAYS = DATA["months"], DATA["short_months"], DATA["days"]
STOPS, DOTTED, CHAT, ENGLISH = DATA["stops"], DATA["dotted"], DATA["chat"], DATA["english"]
VERBS, HOLDERS = set(DATA["verbs"]), set(DATA["holders"])
NOT_NOUNS, PASSED, LABELS = set(DATA["not_nouns"]), set(DATA["passed"]), set(DATA["labels"])
AFTER_GENITIVE, AFTER_STARTS = set(DATA["after_genitive"]), tuple(DATA["after_genitive_starts"])
GENITIVE, PARTITIVE, ELATIVE = set(DATA["genitive"]), set(DATA["partitive"]), set(DATA["elative"])
PARTITIVE_VERBS = tuple(DATA["partitive_verbs"])
BOOKS = DATA["books"]

# The cases that are the genitive with an ending. In the last four only the noun has the ending: "viie päevaga".
SUFFIX = {
    "gen": "",
    "ill": "sse",
    "ine": "s",
    "ela": "st",
    "all": "le",
    "ade": "l",
    "abl": "lt",
    "tra": "ks",
    "ter": "ni",
    "ess": "na",
    "abe": "ta",
    "com": "ga",
}
CASE_OF = {suffix: case for case, suffix in SUFFIX.items() if suffix}
LAST_ONLY = {"ter", "ess", "abe", "com"}
ONES = {
    "nom": ["null", "üks", "kaks", "kolm", "neli", "viis", "kuus", "seitse", "kaheksa", "üheksa"],
    "gen": ["nulli", "ühe", "kahe", "kolme", "nelja", "viie", "kuue", "seitsme", "kaheksa", "üheksa"],
    "part": ["nulli", "ühte", "kahte", "kolme", "nelja", "viit", "kuut", "seitset", "kaheksat", "üheksat"],
}
# The parts of "viisteist", "viiskümmend", "viissada", and "tuhat" in the three cases.
TEEN = {"nom": "teist", "gen": "teistkümne", "part": "teist"}
TEN = {"nom": "kümmend", "gen": "kümne", "part": "kümmend"}
HUNDRED = {"nom": "sada", "gen": "saja", "part": "sada"}
THOUSAND = {"nom": "tuhat", "gen": "tuhande", "part": "tuhandet"}
LARGE = ((10**12, "triljon"), (10**9, "miljard"), (10**6, "miljon"))


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind])}){rest}")


LOW, HIGH = "a-zõäöüšž", "A-ZÕÄÖÜŠŽ"
# A number: "12 500", "1.200.000", "200,000", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:[.,]\d+)?|[1-9]\d{0,2}(?:\.\d{3}){2,}(?![\d.]\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+|(?![\d.]))|[1-9]\d{0,2}(?:,\d{3})+\.\d+"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}[,.] ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START = r"(?<![\w/])(?<!\d[.,:])(?<!\d[-–—])"
END = r"(?![\w/]|[.,:]\d)"
DASH = r"\s?[-–—‑−]{1,2}\s?"
YEAR = r"(?:1[1-9]\d\d|20\d\d)"
DAY, MONTH_NUMBER = r"(?:0?[1-9]|[12]\d|3[01])", r"(?:0?[1-9]|1[0-2])"
MONTH = rf"(?:{longest_first(MONTHS)})"
MONTHS_OWN = "(?:" + "|".join(noun.split()[1] for noun in DATA["nouns"] if noun.split()[0] in MONTHS) + ")"
UNIT = "(?:" + longest_first({**UNITS, **MONEY}) + r")(?:(?<=[€$£¥₽₴%°])|(?![^\W_]|[²³]))"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
SIGN_MONEY = "[€$£¥₽₴]"
WORD = re.compile(rf"\s?([{LOW}{HIGH}][{LOW}{HIGH}-]*)")
ENDS_SENTENCE = re.compile(rf"[\"”»’)\]]*\s*(?:$|\n|\s[„\"«“]?[{HIGH}])")
ENDINGS = "sse|st|s|le|lt|l|ks|ni|na|ta|ga"
# "5-le", "5-ele", "37-l", "85% -l", and without a hyphen "5ks", "2012st".
WRITTEN = re.compile(
    rf"(?: ?[-–‑]|[’'])(?:[{LOW}]{{0,2}}?)({ENDINGS}|t|e)(?![\w-])|(?<=\d)(sse|st|le|lt|ks|ni|ga)(?!\w)"
)
NTH = re.compile(
    rf"\.?[-–‑]?(?:(?:n?da|se|mese|ise)(?P<plural>d|te|id)?(?P<case>{ENDINGS}|t)?|(?P<nom>nes|mas|jas|ne|mene"
    rf"|ene))(?!\w)"
)
NTH_ANY = re.compile(rf"\.?[-–‑]?n?(?:da(?P<plural>d|te|id|i)?|de)(?P<case>{ENDINGS}|t)?(?!\w)")
NAMES_NUMBER = rf"(?:eelarve|õppe|hoo|juubeli|vaba|tuleva|sünni|surma)?aasta(?:[{LOW}]*)"
STEMS = longest_first({noun.split()[1] for noun in DATA["nouns"]} - {"küla"} | {"toa", "koha", "ukse", "osa", "käigu"})
# "aastane", "toaline", "protsendiline" and their cases: they grow together with a number in the genitive.
GROWN = (
    rf"(?:(?:aasta|kuu|nädala|päeva|tunni|minuti|kord|kraadi|(?:ruut|kuup|kilo|senti|milli)?meetri|kilo|tolli"
    rf"|grammi|liitri|euro|vati|voldi)(?:ne|se(?!\w)|se[{LOW}]+|st(?:e[{LOW}]*)|si(?:d|le|ga)?)"
    rf"|(?:(?!auhinna)[{LOW}]*?(?:{STEMS}))li(?:ne|s[{LOW}]*)|kordis[{LOW}]+)"
)
PEOPLE = "(?:laps|last|poi[sg]|poeg|poja|tüd|tütr|beebi|nai[ns]|mees|mehe|neiu|noor(?!em))"
HOURS_JUST = after_word("hour_words", r"[: ]{1,2}$")
HOURS = after_word("hour_words", r"(?!\w)(?:[^.!?\n]|(?<=\d)\.(?=\d)){0,30}$")
MEET = after_word("meet_words", r",? $")
SCORE = after_word("score_words", r"(?!\w)[^.!?\n]{0,50}$")
PHONE = after_word("phone_words", r"[.:]?(?:[^\w\n]|\d|\s(?:ja|või|on|või ka)\b){0,60}$")
CODE = after_word("code_words", r"(?: on)?[^\w\n]{0,4}$")
SECRET = re.compile(r"(?i)(?<![\w-])(?:[a-zõäöü-]*kood(?:i|iga|iks)?|parool|pin)(?: on)?[: ]{1,3}$")
SECTION = re.compile(
    r"(?i)(?:(?<!\w)p|(?:punkt|ptk|peatü|lõi|jaoti|tabel|joonis|lisa|osa|rea|rida|versioon|seis|tulemus)\w*)\.? $"
)
CITY_AHEAD = re.compile(rf"(?<!\w)(?:{longest_first(DATA['cities'])}),? $")
CITY_NEXT = re.compile(rf",? (?:{longest_first(DATA['cities'])})(?!\w)")
VERSE = re.compile(rf"(?<!\w)(?:[1-5]\.? ?)?(?:{longest_first(DATA['bible'])})\.? (?:\d+[,:]\d+(?:-\d+)?[;,] ?)?$")
ADDRESS = after_word("address_words", rf"\.?,? (?:[{HIGH}][{LOW}]+ )?$")
SENTENCE_START = re.compile(r"(?:^|[.!?:\n•|]\s*|[-–*]\s)[\"„“(]?$")
ROMAN_SIGNS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
KINGS = (
    "Lothar|Ludvig|Karl|Peeter|Nikolai|Aleksander|Elizabeth|Elizabethi|Henry|Louis|Ludwig|Paulus|Pauluse|Pius|Benedictus|Katariina"
    "|Friedrich|Gustav|Adolf|Wilhelm|Philippe|Charles|Charlesi|Johannes|Ramses|Ivan|George|Felipe|Christian|Kristian|Erik"
    "|Valdemar|Napoleon|Napoleoni|Otto|Heinrich|Aleksandr|Edward|Richard|James|Leo|Gregorius|Rudolf|Leopold|Margrethe|Pavel"
)
AGED = (
    r"(?i)(?<!\w)(?:olen|sai|saab|vanus"
    r"|(?:ta|naine|mees|poiss|poeg|tütar|laps|tüdruk|ema|isa|[mn])(?: on| sai| saab)?):? $"
)
# "8 mm puur" is a drill of eight millimetres.
GOODS = re.compile(
    r" (?:[a-zõäöü]*(?:sõit|turniir)|(?:kaalu)?langus|võrk|ämber|puur|kruvi|polt|toru|voolik|kaabel|aku"
    r"|pikendusjuhe|köis|nöör|traat|plaat|lint|redel|pirn|lamp|mootor|laadija"
    r"|adapter|paneel|generaator|ekraan|teler|monitor|pudel|purk|pakk|kott|paak|kanister|objektiiv"
    r"|tuuma[a-zõäöü]+ga)(?!\w)"
)
# "Aasta kolleeg 2019 tiitli" has the year as a name.
NAMED_BY_YEAR = re.compile(
    r" (?:tiitli|teema|võitja|konkursi|programmi|eelarve|hooaja|festivali|näituse|valimiste|laureaadi)(?!\w)"
)
QUARTERS = ("00", "15", "30", "45")
LASTED = re.compile(r"(?i)(?<!\w)(?:ajaga|lõpuaeg|võiduaeg|rekordaeg|isiklik rekord):? $")
# What a king owns: "Paulus II õndsakskuulutamisel", but "Karl XII võitis".
OWNED = re.compile(
    rf"(?:aja[ls]|aeg(?:ne|se)|valits(?:us|em)|surm|matus|õukon|käsu|järgla|[{LOW}]*(?:[ed]|u)d$|[{LOW}]*ad$"
    rf"|[{LOW}]+mi(?:ne|se|st))"
)
SIDES = {"H": "kõrgus", "K": "kõrgus", "L": "laius", "W": "laius", "P": "pikkus", "S": "sügavus", "D": "sügavus"}
SIDES |= {side.lower(): said for side, said in SIDES.items()}
SEASON = "(?:sügis|keva|suve|talv|jaan|veeb|märt|apr|mai|juu|aug|sept|okt|nov|dets|lõp|alg)"
ON_DAYS = r"(?:esmas|teisi|kolma|nelja|lau|püha)päeval|reedel"
# Words with a time after them: "läheb 11.40", "aeg 14.20", "lapsed 16.00 peale".
CLOCKED = re.compile(
    rf"(?i)(?<!\w)(?:{ON_DAYS}|täna|homme|ülehomme|hommikul|õhtul|lõunal|kohtu\w*|kokku|läheb|lähe[bnm]\w*|sõidab"
    rf"|välju\w*|jõua\w*"
    r"|saabu\w*|alga\w*|lõpe[bv]\w*|[a-zõäöü]*aeg|uuring|vereproov|söögivahetund|vahetund|lõuna|võta \w+|kinno"
    r"|trenn|tund|praam|lend"
    r"|kuni|alates|al\.?|järgi|ära|tagasi|kohal|kodus|ootan|tule[bn]?|tuleme|tulge) $"
)
# Words that measure: a number with a comma after them is no price.
MEASURES = re.compile(
    r"(?i)(?<!\w)(?:palavik|kaal|pikkus|kõrgus|laius|sügavus|paksus|läbimõõt|keskmi|indeks|koef|kurss|tase|määr"
    r"|osakaal|ph|suhe"
    r"|punkt|tulemus|hinne|aeg|kell|versioon|jaotis|lõi|tabel|joonis|seis|skoor|temperatuur|näit|vererõhk|väärtus)"
)
PRICED = re.compile(
    rf"(?<![\w.,])(?:[{HIGH}]?[{LOW}]{{3,}}|[Tt]k)(?: \d+ ?(?:g|kg|l|ml|tk))? (\d{{1,2}})([.,])\d[05]?[059](?="
    rf" ?(?:[,;.]?\s*(?:$|\n)|[,;] | ja ))"
)
# "2te", "3me", "4ja": the end of the number's own word.
OWN_ENDS = {"1he": "ühe", "2he": "kahe", "2te": "kahte", "3me": "kolme", "4ja": "nelja", "5e": "viie", "5te": "viite"}
OWN_ENDS |= {"6e": "kuue", "6te": "kuute", "7me": "seitsme"}
DAY_WORDS = {short for short, said in STOPS.items() if said.endswith("päev")}
# Their full stop ends no sentence.
OPENERS = {
    "prof",
    "dr",
    "hr",
    "pr",
    "prl",
    "lp",
    "nt",
    "näit",
    "tel",
    "mob",
    "vt",
    "vrd",
    "nr",
    "lk",
    "tn",
    "ca",
    "toim",
    "koost",
}
# A capital letter after "15." that starts no new sentence.
NAMES_NEXT = (
    r"(?:Eesti|Tallinna|Tartu|Euroopa|Riigikogu|Pärnu|Viljandi|Narva|Balti|Hiiu|Saaremaa|Võru|Läti|Soome|Vene|NATO)"
)
SUMS = {
    "+": "pluss",
    "-": "miinus",
    "−": "miinus",
    "–": "miinus",
    "=": "võrdub",
    ":": "jagatud",
    "/": "jagatud",
    "÷": "jagatud",
}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
FILES = "pdf|docx?|xlsx?|pptx?|csv|txt|jpe?g|png|mp4|mp3|zip"
SITES = "com|org|net|ee|lv|lt|fi|ru|eu|info|tv|edu|gov|biz|io|me|de|online|shop|blog"


# What a recipe takes by the glass.
FOOD = (
    r"(?:sooja |külma |keeva |kuuma |keedetud )?"
    r"(?:[a-zõäöü]*(?:suhkru|jahu|piima|vett|vee|koor|õli|riisi|mett|võid|veini|mahla|helbe"
    r"|tangu|pähkl|marj|manna|kohupiim|puljon|jogurt|keefir|rosin|soola|moosi))"
)


def glasses(m: re.Match[str]) -> str:
    return f"{m[1]} {'klaas' if m[1] == '1' else 'klaasi'}"


def aged(first: str, last: str, noun: str, joint: str = " kuni ") -> str:
    """Say the ages of "8 a lapse" and "5-7 a lastele" as adjectives in the case of the noun."""
    low = noun.lower()
    cases = frozenset({"nom"}) if low.endswith(("rahvas", "mees")) else cases_of(low)[0]
    many = re.fullmatch(rf"[{LOW}]*?(?:(?:s|is|ku|ja|pi|se|te)te|laste|meeste|naiste)({ENDINGS})?", low)
    if many:
        shape = "aastaste" + (many[1] or "")
    elif re.search("(?:ed|id|ud|ad)$", low):
        shape = "aastased"
    elif re.search("(?:lapsi|poisse|tüdrukuid|mehi|naisi)$", low):
        shape = "aastasi"
    elif "gen" in cases:
        shape = "aastase"
    elif "part" in cases:
        shape = "aastast"
    else:
        case = next((case for case in cases if case in SUFFIX), "nom")
        shape = "aastane" if case == "nom" else "aastase" + ("" if case in LAST_ONLY else SUFFIX[case])
    head = f"{cardinal(int(first), 'gen')}{joint}" if first else ""
    return f"{head}{grown(cardinal(int(last), 'gen'), shape)} {noun}"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


# Words of numbers.


def hundreds(number: int, form: str) -> str:
    """The words of 1 to 999 in the nominative, the genitive or the partitive."""
    ones, out = ONES[form], []
    if number >= 100:
        first = "" if number < 200 else ones[number // 100].removesuffix("te") + "t" * (form == "part" and number < 300)
        out.append(first + HUNDRED[form] + "t" * (form == "part" and number == 100))
    low = number % 100
    if low == 10:
        out.append({"nom": "kümme", "gen": "kümne", "part": "kümmet"}[form])
    elif 10 < low < 20:
        out.append(short(ones[low - 10], form) + TEEN[form])
    elif low:
        if low >= 20:
            out.append(short(ones[low // 10], form) + TEN[form])
        if low % 10:
            out.append(ones[low % 10])
    return " ".join(out)


def short(word: str, form: str) -> str:
    """The partitive inside of a longer word: "kahte" is "kahtkümmend" and "ühte" is "ühtteist"."""
    return word.removesuffix("e") if form == "part" and word in ("ühte", "kahte") else word


def cardinal(number: int, case: str = "nom") -> str:
    """A number in words: 25 with "com" is "kahekümne viiega"."""
    form = case if case in ("nom", "part") else "gen"
    if not number:
        return ONES[form][0] + SUFFIX.get(case, "")
    out, rest = [], number
    for size, name in LARGE:
        if times := rest // size:
            one = {"nom": name, "gen": name + "i", "part": name + "it"}[form]
            out.append(f"{cardinal(times, form)} {name + 'it' if form == 'nom' and times > 1 else one}")
            rest %= size
    if times := rest // 1000:
        out.append((hundreds(times, form) + " " if times > 1 else "") + THOUSAND[form])
        rest %= 1000
    if rest:
        out.append(hundreds(rest, form))
    return " ".join(out) + SUFFIX.get(case, "")


def ordinal(number: int, case: str = "nom", plural: bool = False) -> str:
    """An ordinal in words: 2014 with "ade" is "kahe tuhande neljateistkümnendal"."""
    whole = cardinal(number, "gen")
    if number % 100 in (11, 12) or number % 10 not in (1, 2):
        base = whole.removesuffix("e") + "a" if whole.endswith("kolme") else whole
        base = base.removesuffix("i") + "e" if whole.endswith("ni") else base
        stem, nominative, partitive, genitives = base + "nda", base + "s", base + "ndat", base + "ndate"
        partitives = base + "ndaid"
    else:
        head = whole.removesuffix("ühe").removesuffix("kahe")
        one = number % 10 == 1
        stem = head + ("esimese" if one else "teise")
        nominative, partitive = head + ("esimene" if one else "teine"), head + ("esimest" if one else "teist")
        genitives, partitives = head + ("esimeste" if one else "teiste"), head + ("esimesi" if one else "teisi")
    if case == "nom":
        return stem + "d" if plural else nominative
    if case == "part":
        return partitives if plural else partitive
    return (genitives if plural else stem) + SUFFIX[case]


def digits(written: str) -> str:
    return " ".join(ONES["nom"][int(digit)] for digit in written if digit.isdigit())


def groups(written: str) -> str:
    """The digits of a telephone number or a code in the groups in which they are written."""
    parts: list[str] = []
    for group in re.findall(r"\d+", written):
        parts += [group] if len(group) < 5 else re.findall(r"\d{4}(?=\d{3}$)|\d{3}(?!\d$)|\d{1,4}", group)
    return ", ".join(digits(part) for part in parts)


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:(?:\.\d{3})+|(?:,\d{3}){2,}|,000)", written):
        return int(re.sub("[.,]", "", written)), ""
    if grouped := re.fullmatch(r"(\d{1,3}(?:([.,])\d{3})+)[.,](\d+)", written):
        return int(re.sub("[.,]", "", grouped[1])), grouped[3]
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), decimals


def say(written: str, case: str = "nom") -> str:
    """A number as written: "7,5" is "seitse koma viis" and with "gen" "seitsme koma viie"."""
    if written[0] == "0" and written.isdigit() and len(written) > 1:
        return digits(written)
    whole, decimals = value(written)
    if not decimals:
        return cardinal(whole, case)
    head = cardinal(whole, case if case in ("nom", "part") else "gen") + " koma "
    zeros = re.match("0*", decimals)[0]
    if zeros == decimals or len(decimals) > 3:
        return head + digits(decimals)
    return head + "null " * len(zeros) + cardinal(int(decimals), case)


def bend(forms: list[str], case: str) -> str:
    """A noun with the forms "tund, tunni, tundi" in a case. In "kilomeeter tunnis" the first word changes."""
    if case in ("nom", "gen", "part"):
        return forms[("nom", "gen", "part").index(case)]
    head, _, rest = forms[1].partition(" ")
    return head + SUFFIX[case] + (f" {rest}" if rest else "")


def from_roman(written: str) -> int:
    """The value of a Roman number, 0 when it is written in a wrong way."""
    values = [ROMAN_SIGNS[sign] for sign in written]
    number = sum(-v if v < max(values[i:]) else v for i, v in enumerate(values))
    left, right = number, ""
    for size, sign in (
        *((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL")),
        *((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")),
    ):
        right += sign * (left // size)
        left %= size
    return number if right == written else 0


# The case of a noun.


def _known() -> dict[str, frozenset[str]]:
    forms: dict[str, set[str]] = {}
    for noun in DATA["nouns"]:
        for case, form in zip(("nom", "gen", "part"), noun.split(), strict=True):
            forms.setdefault(form, set()).add(case)
    plain = set(forms)
    for noun in DATA["nouns"]:
        genitive = noun.split()[1]
        for case, suffix in SUFFIX.items():
            # "Poega" is a son, not "with a shop".
            if suffix and genitive + suffix not in plain:
                forms.setdefault(genitive + suffix, set()).add(case)
    return {form: frozenset(cases) for form, cases in forms.items()}


KNOWN = _known()
ADVERB = re.compile(r"(?:ikult|valt|malt|liselt|dselt|sti|gi|ki)$")
BY_ENDING: list[tuple[re.Pattern[str], frozenset[str]]] = [
    (re.compile(shape + "$"), frozenset(cases.split()))
    for shape, cases in (
        (r"(?:[^l]last|list|mist|mast|nast|must|dust|tust|sust)", "part"),
        (r"maa", "nom gen"),
        (r"mine|[^aeiou]ne|[aeiou]line|kas|us", "nom"),
        (r"[aeiouõäöü]sse|esse", "ill"),
        (r"[aeiouõäöü]le", "all"),
        (r"[aeiouõäöü]lt", "abl"),
        (r"[aeiouõäöü]ks", "tra"),
        (r"[aeiouõäöü]st", "ela"),
        (r"[aeiouõäöü]l", "ade"),
        (r"[aeiouõäöü]s", "ine"),
        (r"(?:oni|eeni|aani|iini|uuni|nni)", "gen part"),
        (r"[aeiu]ni", "ter"),
        (r"[^\W_]{3,}[aeiu]ga", "com"),
        (r"t", "part"),
        (r"(?:[tkbg][rl]i|iku|[tdnse]aja|[tnklps]ija|eja|nda|va|se|me|re|he)", "gen"),
        (r"[aeiouõäöü]", "gen part"),
    )
]


# Words like "haigust" and "liiki", which web text has as the partitive only.
PARTITIVES = frozenset(DATA["partitives"])


def cases_of(word: str) -> tuple[frozenset[str], bool]:
    """The cases that a word can be in, and whether it is a noun that is known."""
    word = word.lower()
    if word in KNOWN:
        return KNOWN[word], True
    # "aastakonverentsil" ends in "konverentsil".
    for at in range(2, len(word) - 4):
        if word[at:] in KNOWN:
            return KNOWN[word[at:]], True
    if word in PARTITIVES:
        return frozenset({"part"}), True
    if len(word) < 4 or word in NOT_NOUNS or ADVERB.search(word):
        return frozenset(), False
    return next((cases for shape, cases in BY_ENDING if shape.search(word)), frozenset()), False


def governor(ahead: str) -> str:
    """The case that the words ahead of a number ask for, "" when they ask for none."""
    words = re.findall(r"[^\W_]+", re.split(r"[.!?;:(]\s|\n|, ", ahead)[-1].lower())
    while words and words[-1] in PASSED:
        words.pop()
    if not words or not re.search(r"[^\W\d_] $", ahead):
        return ""
    if words[-1] in GENITIVE:
        return "gen"
    if words[-1] in ELATIVE:
        return "ela"
    if words[-1] in PARTITIVE or any(
        word.startswith(PARTITIVE_VERBS) and not word.endswith("tud") for word in words[-2:]
    ):
        return "part"
    return ""


def asks_genitive(rest: str) -> bool:
    """Whether the word after a noun asks for its genitive: "jooksul", "kohta", "pikkune"."""
    word = re.match(rf" ([{LOW}]+)(:? \d)?", rest)
    # "150 tk hinnaga 2,85 €" has the price after it.
    if not word or (word[2] and re.search("hinnaga|us$", word[1])):
        return False
    return word[1] in AFTER_GENITIVE or word[1].startswith(AFTER_STARTS)


def owner(m: re.Match[str]) -> str:
    """Say "§ 83 lõikes 2" with "paragrahvi"."""
    return "paragrahvi" if re.match(r" (?:lõike|punkti)[a-z]*(?!\w)", after(m)) else "paragrahv"


def is_counted(word: str) -> bool:
    """Whether a range ahead of a word is no time: "3-5 päeva", "2-4 nädalaga", but "9-17 esmaspäeval"."""
    cases, known = cases_of(word)
    return word in HOLDERS or "part" in cases or (known and "ade" not in cases)


def names_thing(word: str) -> bool:
    """Whether a word that is in no list is a noun and no verb: "tööplaan", but not "ehitati"."""
    return (
        len(word) > 5
        and word.islower()
        and word not in NOT_NOUNS
        and re.search("(?:s|sid|ti|ta|da|b|vad|tud|nud|dud|lt|lik|ne)$", word) is None
    )


def is_label(ahead: str) -> bool:
    """Whether a number is a name: "buss 5", "iPhone 8", "Laki 30"."""
    word = re.search(r"([^\W\d_][\w’'-]*)[.:]? $", ahead)
    if not word:
        return False
    first = bool(SENTENCE_START.search(ahead[: word.start()]))
    return word[1].lower() in LABELS or (word[1][0].isupper() and not first) or (not word[1].islower() and not first)


def by_clue(table: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for case, words in table.items():
        for clue, weight in words.items():
            out.setdefault(clue, {})[case] = weight
    return out


# How much a word, or its ending, speaks for a case. Counted in web text where writers spelled the number out.
COUNT_CLUES, RANK_CLUES = by_clue(DATA["count_clues"]), by_clue(DATA["rank_clues"])
TOKEN = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*|\d[\d.,]*|[^\w\s]")


def clues(ahead: str, rest: str, number: int, ruled: str) -> list[str]:
    """What stands around a number: p and q before it, a, b and c after it, k the cases of the nouns, r the rules."""
    p, q = [*TOKEN.findall(ahead[-60:])[:-3:-1], "^", "^"][:2]
    a, b, c = (TOKEN.findall(rest[:70])[:3] + ["$"] * 3)[:3]
    capital = a[0].isupper()
    p, q, a, b, c = ("0" if word[0].isdigit() else word.lower() for word in (p, q, a, b, c))
    kinds = ["".join(sorted(case[:2] for case in cases_of(word)[0] & {"nom", "gen", "part"})) or "-" for word in (a, b)]
    large = "large" * (number > 10)
    ends = (("p", p, (3, 2)), ("q", q, (3,)), ("a", a, (4, 3, 2, 1)), ("b", b, (3, 2, 1)), ("c", c, (3, 2)))
    return [
        *(f"{mark} {word}" for mark, word in zip("pqab", (p, q, a, b), strict=True)),
        *(f"{mark}~{word[-size:]}" for mark, word, sizes in ends for size in sizes),
        *(
            f"k{kinds[0]}{more}"
            for more in ("", f" {kinds[1]}", f" b{b[-2:]}", f" p{p[-3:]}", f" r{ruled}", f" {large}")
        ),
        *(f"a {a} {b[-2:]}", f"r{ruled}", large, "*", "A" * capital),
    ]


def weighed(table: dict[str, dict[str, int]], ruled: str, found: list[str]) -> str:
    """The case for which the clues speak most, with a small lead for the rules."""
    total = {ruled: 4}
    for clue in found:
        for case, weight in table.get(clue, {}).items():
            total[case] = total.get(case, 0) + weight
    return max(total, key=total.get)


CHAIN = re.compile(rf" (?:ja|või|ning|kuni|ega) {N}(?=(?: ja| või)? [{LOW}])")
# "Artikli 68 lõikes 1": the number is a name.
OF_LAW = re.compile(
    r"(?i)(?<!\w)(?:nr\.?|number|numbriga|artik[kl]\w*|lõi[gk]e?\w*|paragrahv\w*|direktiiv\w*|o?omega|arvu?|tüüp"
    r"|faas|[a-zõäöü]*teekaart|arengukava|tabelis?|lisas?|lisade)"
    r"(?: \d+(?:, | ja | või |[-–]))* $"
)
SHOPPING = re.compile(
    r"(?i)(?<!\w)(?:osta(?:me|n|ge)?|ostsin|too|tooge|toon|toome|tõin|võta|võtke|võtan|võtame|võtsin|telli|tellin|vaja)"
    rf"(?: (?:palun|veel|poest|mulle|meile|koju|ka|{N} [{LOW}]+(?:,| ja)))* $"
)
LINKS = (NOT_NOUNS | HOLDERS) - {"päeval"}
OF_DAY = {"päeval", "hommikul", "õhtul", "öösel"}


def is_labelled(text: str, start: int, end: int) -> bool:
    """Whether a number is a name: "ruum 5", but no year in "igal aastal 60 000 last"."""
    ahead = rules.ahead(text, start)
    return is_label(ahead) and not (end - start > 4 and re.search(r"(?<!\w)aasta\w* $", ahead))


def counted(text: str, start: int, end: int, *, one: bool = False, strict: bool = False) -> str:
    """The case of a number with a noun after it: by the rules, weighed against what writers do."""
    ahead, rest = rules.ahead(text, start), text[end : end + 70]
    # "Kahe või enama" and "16 ja 13 protsendi võrra": the noun behind the second number tells for both.
    if more := re.match(rf" või (?:enama|rohkema)({ENDINGS})?(?!\w)", rest):
        return CASE_OF.get(more[1], "gen") if CASE_OF.get(more[1]) not in LAST_ONLY else "gen"
    named = is_labelled(text, start, end) or OF_LAW.search(ahead)
    if (
        (chain := CHAIN.match(rest))
        and (not one or rest[:6] == " kuni ")
        and not named
        and heads_noun(rest[chain.end() :])
    ):
        return counted(text, start, end + chain.end(), strict=strict)
    ruled = by_rules(text, start, end, one=one, strict=strict)
    whole = re.search(r"(?<![.,\d])[\d ]+$", text[start:end])
    if one or strict or not whole or named or not heads_noun(rest) or agrees(rest, ruled):
        return ruled
    # "Too poest 2 piima", but "osta 2 auto rehvid".
    if ruled == "nom" and SHOPPING.search(ahead) and "part" in cases_of(WORD.match(rest)[1])[0]:
        following = WORD.match(rest[WORD.match(rest).end() :])
        if not following or following[1].lower() in LINKS:
            return "nom"
    # "200 miili lääne pool" and "tehtud kokku 866 viiruse testi".
    if ruled == "nom" and re.match(rf" [{LOW}]+ (?:põhja|lõuna|ida|lääne|kirde|kagu|edela|loode) ?pool", rest):
        return ruled
    if ruled == "gen" and ahead.endswith("kokku ") and re.match(rf" [{LOW}]+ (?!liikme)[{LOW}]+[,.]", rest):
        return "nom" if "part" in cases_of(rest.split()[1].rstrip(",."))[0] else ruled
    # "100 grammi kohta" leaves no choice.
    if ruled == "gen" and (noun := WORD.match(rest)) and asks_genitive(rest[noun.end() :]):
        return ruled
    return weighed(COUNT_CLUES, ruled, clues(ahead, rest, int(whole[0].replace(" ", "") or 0), ruled))


# "Kolmanda poole", "kahe asemel" ask for the genitive, and "kolmandatele osapooltele" is a plural.
LOOSE = re.compile("(?:poole|poolt|pool|peale|meele|asemel|vahel|kohaselt|[^t][td]e(?:le|lt|l|s|st|ks))$")


def agrees(rest: str, case: str) -> bool:
    """Whether the next word itself shows this case by an ending that no other case has: "riigis", "dollarilt"."""
    word = WORD.match(rest)
    if not word or case in ("nom", "gen", "part", "ill") or LOOSE.search(word[1]):
        return False
    cases, known = cases_of(word[1])
    return cases == {case} and (known or case != "ela")


def heads_noun(rest: str) -> bool:
    """Whether a noun or its adjective may come next, and no "ja", "on" or a name."""
    word = re.match(rf" ([{LOW}][{LOW}-]*)(?![\w.])|$", rest)
    return bool(word and word[1]) and word[1] not in LINKS and not re.match(f" {UNIT}", word[0])


def by_rules(text: str, start: int, end: int, *, one: bool = False, strict: bool = False) -> str:
    """The case of a number by the noun after it and the words around. `strict`: only nouns that are known count."""
    ahead, at, first = rules.ahead(text, start), end, None
    asked = governor(ahead)
    # "Odoo 13 RMP moodul" begins with a name too.
    named = re.match(r" [A-Z]{2,}(?!\w)", text[end : end + 20]) and re.search(rf"(?:^|[.!?]\s)[{HIGH}]\w+ $", ahead)
    strict = strict or is_labelled(text, start, end) or bool(named)
    if (word := WORD.match(text, at)) and word[1] in HOLDERS:
        return "gen"
    # "Kell 9 Küüni 5 ruumis 115", and a lone zero ahead of a new sentence.
    room = re.match(r" (?:ruumis|saalis|toas|kabinetis|korrusel) \d", text[at : at + 20])
    if OF_LAW.search(ahead) or (room and is_label(ahead)) or (word and word[1][0].isupper() and text[start:end] == "0"):
        return "nom"
    if word and word[1] == "päeval":
        return "ade"
    # "65 draiverite ostmisest"
    if not asked and re.match(rf" [{LOW}]{{3,}}te [{LOW}]+mise(?:st|ks|ga|le|l|s)?(?!\w)", text[end : end + 60]):
        return "gen"
    for _ in range(4):
        if not (word := WORD.match(text, at)) or text[at : at + 1] != " ":
            break
        at = word.end()
        if word[1].lower() in PASSED or re.search("(?:tud|nud|dud)$", word[1]):
            continue
        cases, known = cases_of(word[1])
        if word[1].lower() in NOT_NOUNS or (strict and not known) or (cases == {"nom"} and known and not one):
            break
        if not cases or (not known and word[1][0].isupper()):
            if word[1][0].isupper():
                continue
            break
        if case := next((case for case in cases if case in SUFFIX and case != "gen"), ""):
            # "Väikest" ahead of "last" is a partitive.
            if case in ("ela", "ine") and word[1].lower() not in KNOWN and (noun := WORD.match(text, at)):
                follows, sure = cases_of(noun[1])
                if (
                    asked != "ela"
                    and (sure or not known)
                    and "part" in follows
                    and (case == "ela" or "gen" not in follows)
                ):
                    return "nom"
            return "gen" if case in LAST_ONLY else case
        wanted = (asked in ("gen", "part") and asked) or ("gen" if asks_genitive(text[at : at + 40]) else "")
        if one and "nom" in cases and wanted not in cases:
            return "nom"
        if "part" in cases and "gen" not in cases:
            if one and not known:
                return asked or "nom"
            return "part" if asked == "part" or one else "nom"
        if "gen" in cases and "part" not in cases:
            return "gen"
        if known:
            return wanted or ("gen" if one and "nom" not in cases else "nom")
        # An adjective says less than the noun after it: "200 000 aktiivse püsikliendi".
        first = first or wanted
    return first or (asked if at == end or first is None else "") or "nom"


def ranked(text: str, start: int, end: int) -> tuple[str, bool]:
    """The case of an ordinal and whether it is a plural: by the rules, weighed against what writers do."""
    if (chain := re.compile(r" ?(?:ja|või|ning) (\d{1,3}\.)(?= [a-zõäöü])").match(text, end)) and not re.match(
        rf" (?:{MONTH})", text[chain.end() : chain.end() + 20]
    ):
        return ranked(text, chain.start(1), chain.end())
    case, plural = ranked_by_rules(text, start, end)
    word, number = WORD.match(text, end), re.match(r"\d{1,3}(?!\d)", text[start:end])
    if not word or not number or re.match(rf"{MONTH}|[{LOW}]*aasta", word[1]):
        return case, plural
    rest = " " + text[end : end + 70].lstrip()
    # "30. sünnipäeva pidu", "20. paralleelist".
    of_noun = (noun := WORD.match(text, word.end())) and "nom" in cases_of(noun[1])[0] and cases_of(noun[1])[1]
    if case == "gen" and of_noun:
        return case, plural
    if re.match(" (?:paralleel|meridiaan)ist", rest):
        return "ela", plural
    if not heads_noun(rest) or agrees(rest, case):
        return case, plural
    ruled = "P" * bool(plural) + case
    said = weighed(RANK_CLUES, ruled, clues(rules.ahead(text, start), rest, int(number[0]), ruled))
    cases, known = cases_of(word[1])
    if known and not plural and cases <= {"nom", "gen", "part"} and case in cases and said not in cases:
        return case, plural
    if said[0] == "P" and not plural and not re.search("[dt]e|d$|i", word[1]):
        return case, plural
    return said.removeprefix("P"), said[0] == "P"


def ranked_by_rules(text: str, start: int, end: int) -> tuple[str, bool]:
    """The case of an ordinal by the noun after it, and whether it is a plural."""
    ahead, at, guess = rules.ahead(text, start), end, ""
    asked = governor(ahead)
    if chain := re.compile(r"(?:\s?(?:[-–/,]|ja|ning|või|kuni)\s?\d{1,4}\.)+").match(text, at):
        at = chain.end()
    for _ in range(4):
        if not (word := WORD.match(text, at)):
            break
        at, low = word.end(), word[1].lower()
        cases, known = cases_of(low)
        if re.search("(?:tud|nud|dud)$", low):
            continue
        plural = (
            None if known else re.search(rf"(?:[aeiou][td]e({ENDINGS})?|aastail|(aastaid)|(aastad|ud|id|ad|ed))$", low)
        )
        if plural:
            if low == "aastail":
                return "ade", True
            return ("part" if plural[2] else "nom" if plural[3] else CASE_OF.get(plural[1], "gen")), True
        if low == "a":
            return asked or "ade", False
        if low in NOT_NOUNS - OF_DAY and not low.startswith("koh"):
            break
        rest = text[at : at + 40]
        if case := next((case for case in cases if case in SUFFIX and case != "gen"), ""):
            return "gen" if case in LAST_ONLY else case, False
        if known:
            return _rank(cases, low, asked, rest, ahead), False
        guess = guess or ("part" if cases == {"part"} else "gen" if "gen" in cases else "nom")
    return guess or asked or "nom", False


def _rank(cases: frozenset[str], word: str, asked: str, rest: str, ahead: str) -> str:
    """The case of an ordinal ahead of a noun without a case ending: "2014. aasta", "3. kohta", "8. mai"."""
    if len(cases) == 1:
        return next(iter(cases))
    if asked in cases:
        return asked
    if asks_genitive(rest):
        return "gen"
    if "nom" not in cases:
        return "gen" if "gen" in cases else "part"
    if "gen" not in cases:
        return "nom"
    follows = re.match(rf" ([{LOW}]+)", rest)
    is_verb = follows and follows[1] in VERBS
    if word.endswith("aasta"):
        return "nom" if is_verb else "gen"
    if word in MONTHS and (dated := re.match(rf" {YEAR}\.? ?a\.? ([{LOW}]+)", rest)) and names_thing(dated[1]):
        return "gen"
    if re.search(r"(?:^|\W)(?:on|oli) $", ahead):
        return "nom"
    if word in MONTHS and re.match(" (?:hommi|õhtu|öö|lõuna|pärastlõuna|paraa|puhk)", rest):
        return "gen"
    return "gen" if follows and not is_verb else "nom"


def tail(text: str, end: int) -> tuple[str, int]:
    """The case written after a number or a unit, and where it ends: "5-le", "10 €-ni", "85% -l"."""
    if m := WRITTEN.match(text, end):
        written = m[1] or m[2]
        return {"t": "part", "e": "gen"}.get(written) or CASE_OF[written], m.end()
    return "", end


def grown(number: str, word: str) -> str:
    """A number in the genitive with an adjective: "viieaastane", "nelja-aastane", "kolmekümne viie aastane"."""
    if " " in number:
        return f"{number} {word}"
    return number + "-" * (number[-1] == word[0]) + word


def is_english(m: re.Match[str]) -> bool:
    ahead = re.split(r"[.!?|;]\s|\n", before(m))[-1]
    words = set(re.findall(r"[^\W\d_]+", (ahead + " " + re.split(r"[.!?|;]\s|\n", after(m))[0]).lower()))
    if words & set(ENGLISH["estonian"]) or re.search("[õäöü]", " ".join(words)):
        return False
    return len(words & set(ENGLISH["words"])) >= 2


def english(number: int) -> str:
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if number >= size:
            return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if number < 20:
        return ENGLISH["ones"][number]
    return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")


def english_year(number: int) -> str:
    if number % 1000 < 10 or not 1100 <= number < 2100:
        return english(number)
    low = number % 100
    return f"{english(number // 100)} " + (english(low) if low > 9 else f"oh {english(low)}" if low else "hundred")


def english_nth(number: int) -> str:
    head, last = re.fullmatch(r"(.*?)(\w+)", english(number)).groups()
    return head + (ENGLISH["nth"].get(last) or re.sub("y$", "ie", last) + "th")


def share(part: int, whole: int, case: str = "nom") -> str:
    """A fraction: "pool", "veerand", "kolm neljandikku"."""
    if (part, whole) in ((1, 2), (1, 4)):
        name = {2: ["pool", "poole", "poolt"], 4: ["veerand", "veerandi", "veerandit"]}[whole]
        return bend(name, case)
    stem = "pool" if whole == 2 else ordinal(whole, "gen").removesuffix("a")
    name = [stem + "ik", stem + "iku", stem + "ikku"]
    counted_by = cardinal(part, "gen" if case in LAST_ONLY else case)
    return f"{counted_by} {bend(name, 'part' if case == 'nom' and part > 1 else case)}"


def clock(hours: str, minutes: str | None, case: str = "nom") -> str:
    """A time: "9.30" is "üheksa kolmkümmend", "18.05" "kaheksateist null viis" and "10.00" "kümme"."""
    if not minutes or not int(minutes):
        return cardinal(int(hours), case)
    low = "null " if minutes[0] == "0" else ""
    return f"{cardinal(int(hours), case if case in ('nom', 'part') else 'gen')} {low}{cardinal(int(minutes), case)}"


class Rules(Steps):
    def prepare(self, text: str) -> str:
        text = super().prepare(text)
        # "Hinnad algavad 10.juulil" and "tuvastanud.1." have lost a space.
        text = re.sub(rf"(?<=[{LOW}]{{3}}[.:])(?=\d)", " ", text)
        text = re.sub(rf"(?<![\w.@/=&-])([{HIGH}{LOW}][{LOW}]{{4,}})(?=\d)", r"\1 ", text)
        text = re.sub(rf"(?<=[{LOW}]{{3}}[.,!?])(?=[$€£])", " ", text)
        text = re.sub(rf"(?<=[{LOW}])(?=[$€£]\d)", " ", text)
        text = re.sub(r"(?<!\w)([Ll]k|[Nn]r|[Tt]el|[Kk]rt)(?=\d)", r"\1 ", text)
        # "11.04.2019Toimumise" too.
        text = re.sub(
            rf"(?<![\d.,])({DAY}\.{MONTH_NUMBER}\.(?:(?:19|20)\d\d|\d\d))(?=[{HIGH}{LOW}][{LOW}]{{2}})", r"\1 ", text
        )
        # "1h30min", "Ø20 cm" and "-15…-20 kraadi".
        text = re.sub(r"(?<![\w.,])(\d+)h(?=\d+ ?m(?:in)?(?!\w))", r"\1 h ", text)
        text = re.sub(r"(?<=[Øø⌀])(?=\d)", " ", text)
        text = re.sub(r"(?<=\d) ?(?:\.{2,3}|…) ?(?=[-−+]?\d+(?:,\d+)? ?(?:[°%€]|kraad))", "–", text)
        # "10e", but "Pikk 10e" is a house and "5e klass" a class.
        text = re.sub(
            r"(?<![\w.,/+#-])(?<!\d )(\d+(?:[.,]\d\d?)?)e(?=/(?!\d)|[,.!?;)]?(?:\s|$))(?! ?(?:kl(?!\w)|klass))",
            lambda m: m[0] if is_label(before(m)) or ADDRESS.search(before(m)) else f"{m[1]} €",
            text,
        )
        # "1/2 kl suhkrut" is a glass and no class.
        text = re.sub(rf"(?<![\w/.,])(\d/\d|\d?[½¼¾⅓⅔]|\d,\d|\d(?= ?kl\.? {FOOD})) ?kl(?:\.|(?!\w))", glasses, text)
        # A dollar has a comma for the thousands: "$53,050".
        text = re.sub(r"(?<![\d.,])([$£] ?\d{1,3}),(\d{3})(?!\d|[.,]\d)", r"\1\2", text)
        text = re.sub(r"(?<![\d.,])(\d{1,3}),(\d{3})(?= ?(?:\$|£|USD|dollari?|naela)(?!\w)| dollari)", r"\1\2", text)
        # The price of petrol has three decimals: "1.689 eurot liiter".
        text = re.sub(r"(?<=(?<![\d.,])\d)\.(?=\d{3} ?(?:€|eurot?|eur) ?/? ?l(?:iit|(?!\w)))", ",", text)
        text = re.sub(rf"(?<![\w.,])(\d{{1,2}}\.)(?=[{HIGH}][{LOW}])", r"\1 ", text)
        return re.sub(r"(?<![\w-])['’‘](?=\d0ndate|\d0-ndate)", "", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._english()
        yield from self._phones()
        yield from self._everyday()
        yield from self._short_forms()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._romans()
        yield from self._ordinals()
        yield from self._amounts()
        yield from self._leftovers()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "Vene tn. 6" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            stop = last and text[last.end - 2 : last.end].rstrip()[-1:] == "." and last.said[-1:] != "."
            if stop and gap in ("", " "):
                out[-1] = last._replace(end=place.end, said=last.said.rstrip() + (gap or " ") + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"https?://[^\s\"<>|]+|(?<![\w-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{13,}(?!\w)"
                r"|(?<!\w)(?=\w*\d)(?=[^\W_]*_)\w+(?:-\w+)*|(?<!\w)[^\W\d_]{2,}\d[a-z]+(?!\w)"
            ),
            lambda m: m[0],
        )
        yield (
            (
                rf"(?<![\w@])@[a-z_][\w.]*\w"
                rf"|(?<![\w.-])[\w-]*[^\W\d][\w-]*(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?"
                rf"|{FILES})(?![^\W_])"
            ),
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*|#\d+[^\W\d_]\w*", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "kakskümmend neli seitse"
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{self._date(int(m[3]), int(m[2]), m[1], 'nom')}, kell {clock(m[4], m[5])}"
                + (f" ja {cardinal(int(m[6]))} sekundit" if m[6] and int(m[6]) else "")
            ),
        )

    def _english(self) -> Iterable[Step]:
        months = "January|February|March|April|May|June|July|August|September|October|November|December"
        yield (
            rf"(?<!\w)({months}) (\d\d?), ({YEAR})(?!\w)",
            lambda m: f"{m[1]} {english_nth(int(m[2]))}, {english_year(int(m[3]))}",
        )
        yield (
            (
                r"(?<![\w.,])(\d{1,4})(?= (?:minutes|hours|days|weeks|months|years|times|pieces|people"
                r"|reviews|visits|views|pages|items|users|members|students|points|inches|feet|miles|degrees"
                r"|comments|votes|ratings|rooms|stars)(?!\w))"
            ),
            lambda m: english(int(m[1])),
        )
        yield (
            rf"{START}(\d{{1,3}})(?:st|nd|rd|th)(?!\w)",
            lambda m: None if m[0].endswith("st") and m[1][-1] != "1" else english_nth(int(m[1])),
        )
        yield (
            rf"{START}((?:1[5-9]|20)\d0)s(?!\w)",
            lambda m: re.sub("y$", "ie", english_year(int(m[1]))) + "s" if is_english(m) else None,
        )
        yield (
            rf"{START}(\d{{1,3}}(?:,\d{{3}})+|\d{{1,9}})(%)?(?!\w|-(?![a-z]{{3}})|[.,:/]\d)",
            lambda m: (
                (english_year if len(m[1]) == 4 else english)(int(m[1].replace(",", ""))) + (" percent" if m[2] else "")
                if is_english(m)
                else None
            ),
        )

        yield (
            rf"{START}(\d{{1,3}})\.(\d{{1,2}})(?!\w|[.,:/]\d)",
            lambda m: (
                f"{english(int(m[1]))} point {' '.join(english(int(digit)) for digit in m[2])}"
                if is_english(m)
                else None
            ),
        )

        yield rf"{START}(\d{{1,4}}) ?mm(?= per [a-z])", lambda m: f"{english(int(m[1]))} millimeters"

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "tärn " + " tärn ".join(digits(part) for part in m[1].split("*")) + " trellid",
        )
        yield r"(?<=ISBN)(?:[- ]1[03])? ?:? ?[\d-]{10,17}(?![\d-])", lambda m: f" {groups(m[0])}"
        yield (
            r"(?<![\w-])[A-Z]{2}\d\d(?: ?\d{4}){3,}(?: ?\d{1,3})?(?!\w)",
            lambda m: f"{m[0][:2]}, {groups(m[0][2:])}",
        )
        # A bank card, "uksekood 482 915".
        yield r"(?<![\w.,/-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)", lambda m: groups(m[0])
        yield (
            r"(?<![\w.,/-])(?:\d{2,}(?:[ -]\d{2,})+|\d{4})(?!\w|-\d|[.,]\d)",
            lambda m: groups(m[0]) if SECRET.search(before(m)) else None,
        )
        gap, free = r"[\s()./–-]{0,3}", r"(?<![\w,/-])(?<!\d\.)"
        yield rf"{free}\(?(\+\s?)(\d(?:{gap}\d){{8,13}})(?!\d)(\))?", lambda m: f"pluss {groups(m[2])}"
        yield (
            rf"{free}\(\+(\d{{3}})\) ?(\d(?:{gap}\d){{5,8}})(?!\d)",
            lambda m: f"pluss {digits(m[1])}, {groups(m[2])}",
        )
        yield (
            r"(?<![\w.,/-])\(?\d{2,}\)?(?:[ -]\d{2,})*(?!\w|-\d|[.,:]\d)",
            lambda m: (
                groups(m[0])
                if len(re.sub(r"\D", "", m[0])) in (3, 4, 5, 6, 7, 8, 10, 11)
                and not re.fullmatch(r"19\d\d|20[0-4]\d", m[0])
                and (ahead := PHONE.search(before(m)))
                and (len(re.sub(r"\D", "", m[0])) > 4 or not re.search(r"\d|^num", ahead[0]))
                and not re.match(rf" ?(?:{UNIT}|(?!pärast)[{LOW}]{{4,}}(?:t|le|ga)(?!\w))", after(m))
                else None
            ),
        )
        yield (
            r"(?<![\w.,/-])[2-9]\d[1-46-9]-\d{3}[1-46-9](?=[?!,]|\.?$|\.\s)",
            lambda m: None if is_label(before(m)) else groups(m[0]),
        )
        yield (
            r"(?<![\w.,/-])(?:11[02]|911)(?![\w-]|[.,]\d)",
            lambda m: digits(m[0]) if PHONE.search(before(m)) else None,
        )
        yield rf"{free}116 ?\d{{3}}(?![\w-]|[.,]\d)", lambda m: groups(m[0])
        yield rf"{free}[5-7]\d{{2,3}} \d{{4}}(?![\w-]|[.,]\d)", lambda m: groups(m[0])

        yield (
            r"(?<![\w.,/-])\d{5}(?![\w-]|[.,]\d)",
            lambda m: groups(m[0]) if CITY_AHEAD.search(before(m)) or CITY_NEXT.match(after(m)) else None,
        )
        yield (
            r"(?<![\w.,/-])\d{4,}(?:[ -]\d{2,})*(?!\w|-\d|[.,]\d)",
            lambda m: (
                groups(m[0])
                if (CODE.search(before(m)) and not re.match(rf" ?(?:{UNIT}|aasta)", after(m)))
                or (m[0].isdigit() and len(m[0]) > 5 and m[0][-3:] != "000" and not re.match(rf" ?{UNIT}", after(m)))
                else None
            ),
        )

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the sentence too."""
        if m[0].endswith(".") and ENDS_SENTENCE.match(after(m)):
            return f"{said}."
        return said + " " * after(m)[:1].isalnum()

    def _short_forms(self) -> Iterable[Step]:
        full = longest_first({*DAYS.values(), *(short for short in STOPS if STOPS[short] in DAYS.values())})
        yield (
            rf"(?i)(?<!\w)({full})\.?{DASH}({full})\.?(?=:?\s(?:kell |kl )?\d)",
            lambda m: f"{self._day_from(m[1])} {self._day_from(m[2]).removesuffix('st')}ni",
        )
        yield r"~ ?(?=\d)", lambda _: "umbes "
        yield (
            rf"(?<!\w)§-de({ENDINGS})?(?!\w)|§§",
            lambda m: "paragrahvi" + ("de" + (m[1] or "") if "-" in m[0] else "d"),
        )
        yield (
            rf"(?<!\w)(?:([1-5])\.? ?)?({longest_first(BOOKS)})\.? (?=\d+[:,] ?\d)",
            lambda m: (f"{ordinal(int(m[1])).capitalize()} " if m[1] else "") + BOOKS[m[2]] + " ",
        )
        yield (
            rf"(?<![\w/])([1-5])\. (?=(?:{longest_first(word for word in DATA['bible'] if len(word) > 5)})(?!\w))",
            lambda m: ordinal(int(m[1])) + " ",
        )
        yield (
            rf"{START}(?:([1-5])[-–])?([1-5]) ?\*+ ?-?((?:hotel|spaa|resto|külalistema)[{LOW}]*)",
            lambda m: (
                (f"{cardinal(int(m[1]), 'gen')} kuni " if m[1] else "") + f"{cardinal(int(m[2]), 'gen')}tärni{m[3]}"
            ),
        )
        yield (
            r"(?<![\w*])([1-5]) ?\*(?![\w*])",
            lambda m: f"{cardinal(int(m[1]))} tärni" if re.search(r"(?i)(?:hotel|spa)[^.!?]*$", before(m)) else None,
        )
        yield (
            (
                r"(?<![\w.])§(?:-(s|st|le|ga|ks|ni))? ?(\d+(?:\.\d+)?)"
                r"(?: ?(?:lg|lõi[gk]e) ?\.?(\d+))?(?: ?p\.? ?(\d+))?(?!\w)"
            ),
            self._law,
        )
        yield (
            r"(?<=\d )õ(?:\.(?! ?a)|(?![\w.]))|(?<!\w)c\.? ?(?=1[1-9]\d\d(?!\d))",
            lambda m: "õhtul" if m[0][0] == "õ" else "umbes ",
        )
        yield rf"{START}(?:(\d{{1,2}})\.?({DASH}))?(\d{{1,2}})\.? ?([a-fA-F] ?)?kl(?:\.|(?!\w))", self._class
        yield rf"{START}(?:(\d{{1,2}})|([IVX]+))\.? ?saj(?:\.|(?!\w))", self._century
        yield (
            rf"(?<![\w./’'-])({longest_first(STOPS)})(?!['’´`]\w)(?:\.(?!\w\.)|(?![\w/]))",
            self._short,
        )
        yield (
            rf"(?<![\w./-])((?i:{longest_first(DOTTED)}))\.(?= ?[{HIGH}\d])",
            # "P. Kask" is a name.
            lambda m: (
                None
                if (m[1] == "P" and not after(m).strip()[:1].isdigit())
                # "PC Mag."
                or (m[1].lower() == "mag" and re.search(r"[A-Z] $", before(m)))
                else DOTTED[m[1].lower()] + " " * after(m)[:1].isalnum()
            ),
        )
        yield rf"(?<![\w./@'’-])({longest_first(CHAT)})(?![\w/-]|['’´`]\w)", lambda m: CHAT[m[1]]
        yield (
            r"(?<=[a-zõäöü\d] )p\.? ?(?=\d+(?:\.\d+)*(?!\w| ?[%€]))",
            lambda m: "punkti " if re.match(r"[\d.]+ (?:kohase|järgi|alusel|põhjal|nõu)", after(m)) else "punkt ",
        )
        yield (
            r"(?<!\w)(nv)-?(l|ks|st|le|ni)(?!\w)",
            lambda m: bend(["", "nädalavahetuse"], CASE_OF[m[2]]),
        )
        yield rf"{START}(\d{{3,4}}(?=\.)|{YEAR})(?:\. ?| )a(?:\.|(?!\w))(?=[\s,;)“”\"»]|$)", self._year_word
        yield (
            rf"{START}(\d{{1,2}}) a(?=[ ,.)]|$)(?!\.? ?(?:{PEOPLE}|kl))",
            lambda m: f"{cardinal(int(m[1]))} {'aasta' if m[1] == '1' else 'aastat'}",
        )
        yield (
            rf"{START}(\d{{1,2}})[-–](\d{{1,2}}) a(?![\w-])(?!\.? ?(?:{PEOPLE}|kl))",
            lambda m: (
                None
                if re.search(rf"(?<!\w)(?!Vanus)[{HIGH}]\w* $", before(m))
                else f"{cardinal(int(m[1]))} kuni {cardinal(int(m[2]))} aastat"
            ),
        )
        yield r"(?<=[A-E]-)kat\.?(?!\w)", lambda _: "kategooria"
        yield rf"{START}(\d{{1,2}})-? ?toal?\.?(?!\w)", lambda m: grown(cardinal(int(m[1]), "gen"), "toaline")
        yield (
            r"(?<=\d)(?:[\"”](?= ?(?:tele|ekraan|puute|monitor|velg|velj|ratas|ratt|kuvar|sülear))|(?<!\d\d\d)″)",
            lambda _: " tolli",
        )
        # A lone sign closes no quote: "jalgratas 16", kasutatud".
        yield (
            (
                r"(?<=(?<!\d )(?<![\w.,:'’´′])\d\d)[\"”](?![\w-])|(?<=(?<!\d )(?<![\w.,:'’´′])\d)[\"”](?![\w-])"
                r"|(?<=\d[.,]\d)[\"”](?![\w-])"
            ),
            lambda m: " tolli" if not re.search(r"[\"“”„]", m.string[: m.start()] + m.string[m.end() :]) else None,
        )
        yield (
            rf"{START}(\d{{1,2}}) ?a(?![\w-])(?!\.? ?{PEOPLE})",
            lambda m: f"{cardinal(int(m[1]))} aastat" if re.search(AGED, before(m)) else None,
        )
        names = longest_first(DAYS)
        yield (
            rf"(?<![\w.-])(?<!\d )({names})(?= (?:(?:vara)?hommikul|(?:pärast)?lõunal|õhtul|öösel)(?!\w))",
            lambda m: DAYS[m[1]].removesuffix("e") + ("e" if m[1] == "R" else "a"),
        )
        yield (
            rf"(?<![\w.-])({names}){DASH}({names})(?![\w-])(?=\s?:?\s?(?:kell |kl |alates |kuni )?\d|\s*[,:;)]|$)",
            lambda m: f"{bend(['', DAYS[m[1]] + 'a'], 'ela').replace('reedea', 'reede')} {self._day_until(m[2])}",
        )
        yield (
            rf"(?<![\w.-])(?<!\d )({names}) ja ({names})(?= (?:kell |kl )?\d\d?(?:[.:]\d\d|[-–]\d))",
            lambda m: " ja ".join(bend(["", self._day_until(day).removesuffix("ni")], "ade") for day in m.groups()),
        )
        yield (
            (
                rf"(?<![\w.-])(?<!\d )({names})(?=(?:, ?(?:{names}))*"
                rf"(?:: ?| )(?:\d\d?[:.]\d\d|\d\d?[-–]\d\d?(?!\d|\.\s?[\d{LOW}])|suletud))"
            ),
            lambda m: (
                None
                if re.search(rf"[{LOW}] $", before(m)) and not re.match(r":? ?\d\d?(?:[.:]\d\d)?[-–]", after(m))
                else DAYS[m[1]]
            ),
        )
        yield (
            (
                rf"(?<![\w.-])(?<!\d )({names})(?=,? (?:kell|kl) ?\d| \d\d?[.:]\d\d(?!\d))"
                rf"|(?<![\w.-])({names})(?=, \d\d?\.)"
            ),
            lambda m: (
                bend(["", DAYS[m[1] or m[2]].removesuffix("e") + ("e" if (m[1] or m[2]) == "R" else "a")], "ade")
                if (m[1] and re.search(rf"[{LOW}] $", before(m)))
                or re.search(r"(?i)(?<!\w)(?:toimu[bsn]\w*|algab|algas|alates) $", before(m))
                else DAYS[m[1] or m[2]]
            ),
        )
        yield (
            (
                r"(?<![\w./-])(?<!\d )(?:(?i:km)-(i|ga|ta|ks|st)|[Kk]m(?=[: ]{1,2}\d\d? ?%)|(?<=sh )km"
                r"|(?<=ilma )km|(?<=\+ )km|KM)(?![\w/])"
            ),
            lambda m: (
                bend(["käibemaks", "käibemaksu"], CASE_OF.get(m[1], "gen"))
                if m[1]
                else "käibemaksu" * (before(m)[-5:] == "ilma ") or "käibemaks"
            ),
        )
        yield r"№ ?(?=\d)|(?<!\w)# ?(?=\d{1,9}(?!\w))", lambda _: "number "

    @staticmethod
    def _priced(m: re.Match[str]) -> bool:
        """Whether a number is a price without its sign: "Leib 1.20, piim 0,95"."""
        line = re.split(r"\n", m.string[: m.start()])[-1] + m[0] + re.split(r"\n", m.string[m.end() :])[0]
        found = PRICED.findall(line)
        if (
            not found
            or MEASURES.search(line)
            or "%" in line
            or m[0] not in [each[0].split()[-1] for each in PRICED.finditer(line)]
        ):
            return False
        if len(found) == 1:
            return (
                bool(re.fullmatch(rf"(?:[{HIGH}]?[{LOW}]{{2,}} ){{0,2}}{PRICED.pattern}", line.strip(" .\n")))
                and "b " not in line
                and int(found[0][0]) < (40 if found[0][1] == "," else 5)
            )
        return any(sign == "," for _, sign in found) or min(int(whole) for whole, _ in found) < 5

    def _everyday(self) -> Iterable[Step]:
        """What people write in chats, notes and adverts."""
        names = longest_first(DAYS)
        end = r"(?!\w|[.,:/]\d)"
        # "Trenn T, N 17.30": the first letters of a list of days.
        yield (
            rf"(?<![\w.-])(?<!\d )({names})(?=(?:, ?(?:{names}))+ \d\d?[.:]\d\d)",
            lambda m: (
                DAYS[m[1]]
                if re.match(rf"(?:, ?(?:{names}))+ \d\d?[.:]\d\d ?[-–]", after(m))
                else bend(["", DAYS[m[1]].removesuffix("e") + ("e" if m[1] == "R" else "a")], "ade")
            ),
        )
        yield (
            rf"(?<![\w.-])(?<!\d )({names})(?= \d\d?[.:]\d\d(?!\d| ?[-–]))",
            lambda m: (
                bend(["", DAYS[m[1]].removesuffix("e") + ("e" if m[1] == "R" else "a")], "ade")
                if re.search(rf"[{LOW}] (?:(?:{names}), ?)+$", before(m))
                else None
            ),
        )
        yield (
            rf"(?<![\w.,/:-])(\d\d?)\.([0-5]\d)(?:([-–])(\d\d?)\.([0-5]\d))?{end}(?! ?(?:{UNIT}|%|[-–]))",
            self._clocked,
        )
        # "Enne 12 ei saa", "pärast 18 olen vaba".
        yield (
            (
                rf"(?i)(?:(?<=(?<!\w)enne )|(?<=(?<!\w)pärast )|(?<=(?<!\w)peale ))(\d\d?){end}(?=$|[,!?;\n]|\.(?:$"
                rf"|\s(?-i:[A-ZÕÄÖÜ]))| (?:ei|on|ole\w*|saa\w*|tule\w*|või|kodus|vaba)(?!\w))"
            ),
            lambda m: cardinal(int(m[1]), "part") if 0 < int(m[1]) < 25 else None,
        )
        yield (
            rf"{START}(\d\d?)\.?{DASH}(\d\d?)\. ?(?={MONTHS_OWN}ni(?!\w))",
            lambda m: f"{ordinal(int(m[1]), 'ela')} kuni {ordinal(int(m[2]), 'gen')} ",
        )
        yield (
            r"(?:(?<=saj )|(?<=saj\. ))(II?)(?= pool(?!\w))",
            lambda m: {"I": "esimene", "II": "teine"}[m[1]],
        )
        yield (
            rf"{START}([1-6])\. ?a(?:\.|(?!\w))(?= (?:(?:üli)?õpilas|tuden|magistr|doktor|bakalaur))",
            lambda m: f"{ordinal(int(m[1]), 'gen')} aasta",
        )
        yield rf"{START}([1-6]) ?-?t\.?(?= ?korter)", lambda m: grown(cardinal(int(m[1]), "gen"), "toaline")
        yield (
            rf"{START}(\d{{1,3}})[.,](\d\d){end}(?! ?(?:{UNIT}|{BIGS}|[-–%]))",
            lambda m: self._coins(int(m[1]), int(m[2])) if self._priced(m) else None,
        )
        # "2,50 €/10 tk"
        yield (
            rf"(?:(?<=€)|(?<=eurot)|(?<=eur)|(?<=EUR)) ?/ ?({N}) ?({UNIT}|päeva|korda|inimest)",
            lambda m: f" {self._per(m[1], m[2])} kohta",
        )
        # The age of a person, days and points.
        yield (
            rf"{START}(\d\d?) a(?=[ ,.)]|$)(?!\.? ?(?:{PEOPLE}|kl))",
            lambda m: (
                f"{cardinal(int(m[1]), case)} {bend(['aasta', 'aasta', 'aastat'], case)}"
                if (case := governor(before(m))) in ("gen", "ela")
                else None
            ),
        )
        yield rf"{START}(\d\d?[.,]\d) a(?!\w)", lambda m: f"{say(m[1])} aastat"
        yield (
            r"(?<=\d a )(\d\d?) ?k(?!\w)\.?",
            lambda m: f"{cardinal(int(m[1]))} {'kuu' if m[1] == '1' else 'kuud'}{self._ends(m)}",
        )
        yield r"(?:(?<=\dx )|(?<=\d x )|(?<=korda ))p(?!\w)\.?", lambda m: f"päevas{self._ends(m)}"
        yield (
            rf"{START}(\d+) ?p(?!\w)\.?(?! ?\d+(?!\d|-?st))",
            self._days_or_points,
        )
        yield (
            rf"{START}(\d) ?(tbl|tab|tk|kapslit?|tilka) [x×] ?(\d)(?: (päeva)(?!\w))",
            lambda m: f"{say(m[1])} {UNITS.get(m[2], [m[2]] * 3)[0 if m[1] == '1' else 2]} {say(m[3])} {m[4]}",
        )
        yield (
            rf"{START}(\d\d?):([1-9]\d{{0,2}}(?: ?000)?){end}",
            lambda m: (
                f"{say(m[1])} {say(m[2].replace(' ', ''), 'all')}"
                if re.search(
                    r"(?i)(?<!\w)(?:sega|lahjenda|lahus|vahekor|suhe|suhte|mõõtkav)", before(m)[-40:] + after(m)[:20]
                )
                and not VERSE.search(before(m))
                else None
            ),
        )
        # The time of a run: "10 km 48:32".
        yield (
            rf"(?<!\d)([1-5]?\d):([0-5]\d){end}",
            lambda m: (
                self._lasted(m[1], "minut") + (f" {self._lasted(m[2], 'sekund')}" if int(m[2]) else "")
                if (run := re.search(r"(?<![\d.,])(\d\d?) ?km(?: ajaga)?[-–: ]{1,3}$", before(m)))
                and 2.4 < int(m[1]) / int(run[1]) < 10
                else None
            ),
        )
        yield r"(?<=\d)#(?!\w)", lambda m: " trellid" if re.search(r"(?i)kood\w*:? \d+$", before(m)) else None
        yield rf"{START}(?:\d+-?(?:he|te|me|ja|e))(?= [{LOW}])", lambda m: OWN_ENDS.get(m[0].replace("-", ""))
        yield rf"{START}([2-9])(?:he|me|ja|e)?-?kesi(?!\w)", lambda m: f"{cardinal(int(m[1]), 'gen')}kesi"
        yield (
            rf"{START}({DAY})\. (ja|või) (?={DAY}\. ?(?i:{longest_first(SHORT_MONTHS)})(?!\w))",
            lambda m: f"{ordinal(int(m[1]), governor(before(m)) or 'ade')} {m[2]} ",
        )
        yield (
            rf"{START}(\d\d?)[-–](\d\d?) a(?=[,.]|\s*$)",
            lambda m: (
                f"{cardinal(int(m[1]))} kuni {cardinal(int(m[2]))} aastat"
                if re.search(r"(?i)(?:ring|kool|trenn|laager|laps\w*|lastele|rühm|grupp|noor\w*) $", before(m))
                else None
            ),
        )
        yield (
            rf"{START}(\d\d?) k(?![\w/])\.?",
            lambda m: (
                f"{cardinal(int(m[1]))} {'kuu' if m[1] == '1' else 'kuud'}{self._ends(m)}"
                if re.search(r"(?i)(?:beebi|laps|poiss|tüdruk|tita|titt|kutsikas|kassipoeg|vanus)(?: on)? $", before(m))
                else None
            ),
        )
        yield rf"{START}(\d\d?)a(?= (?:saamise|täitumise))", lambda m: f"{cardinal(int(m[1]), 'gen')} aasta"
        yield r"(?:^|(?<=\n))Tk (?=\d)", lambda _: "Tükk "
        # "Lossi 3, III k" and "saapad, s 36".
        yield (
            r"(?<=[\w,] )([IV]{1,3})\.? k(?!\w)\.?(?= *(?:$|[,\n]))",
            lambda m: f"{ordinal(from_roman(m[1]))} korrus{self._ends(m)}" if from_roman(m[1]) else None,
        )
        yield (
            r"(?:(?<=[a-zõäöü,] )|^)s\.? (?=(?:[2-5]\d(?! ?(?:cm|mm|m|x)(?!\w))|X*[SML])(?:[,.\s]|$))",
            lambda _: "suurus ",
        )
        yield r"(?<!\w)h\.? (?=\d)", lambda m: "harjutus " if re.search(r"lk\.? \d+,? $", before(m)) else None
        # Pups: "3 isast ja 2 emast".
        yield rf"{START}(\d\d?)(?= (?:isast|emast)(?:\s*$|[,.;)]| ja| kutsika| kassi))", lambda m: cardinal(int(m[1]))
        yield (
            rf"(?<!\w)(k|m)\. ?a(?:\.|(?!\w))(?= {SEASON})",
            lambda m: {"k": "käesoleva", "m": "möödunud"}[m[1]] + " aasta",
        )
        yield r"\+ kom(?:\.|(?!\w))", lambda m: f"pluss kommunaalkulud{self._ends(m)}"
        yield r"(?<!\w)(?:(õp)|(?i:tv))\.?(?= ?lk\.? ?\d)", lambda m: "õpik" if m[1] else "töövihik"

    @staticmethod
    def _ends(m: re.Match[str]) -> str:
        return "." if m[0].endswith(".") and ENDS_SENTENCE.match(after(m)) else ""

    @staticmethod
    def _per(written: str, unit: str) -> str:
        """Say what is after the stroke of "2,50 €/10 tk" as "kümne tüki"."""
        if unit in ("päeva", "korda", "inimest"):
            return f"{say(written, 'gen')} {({'korda': 'korra', 'inimest': 'inimese'}).get(unit, unit)}"
        number = "poole" if written in ("0,5", "0.5") else say(written, "gen")
        return f"{number} {bend({**UNITS, **MONEY}[unit], 'gen')}"

    @staticmethod
    def _coins(whole: int, cents: int) -> str:
        """Say "1.20" as "üks kakskümmend" and "0,95" with its cents."""
        if not whole:
            return f"{cardinal(cents)} senti"
        return f"{cardinal(whole)} {'null ' * (0 < cents < 10)}{cardinal(cents)}" if cents else f"{cardinal(whole)}"

    @staticmethod
    def _days_or_points(m: re.Match[str]) -> Said:
        """Say "puudusin 2 p" with days and "sain 18 p" with points."""
        ahead, rest = before(m), after(m)
        one = m[1] == "1"
        if re.match(r" (?:jooksul|pärast|eest|tagasi)(?!\w)", rest):
            return f"{cardinal(int(m[1]), 'gen')} päeva"
        if re.search(r"(?i)(?<!\w)(?:sai\w*|saa[bn]|saad|kt|test\w*|töö|max|hinne|kogu\w*|võit\w*|viskas) $", ahead):
            return f"{cardinal(int(m[1]))} {'punkt' if one else 'punkti'}{Rules._ends(m)}"
        if re.search(
            r"(?i)(?<!\w)(?:kehti\w*|puudu\w*|haige\w*|puhkus\w*|kest\w*|jäta|ära|vaba|kokku|juba|veel|iga) $", ahead
        ):
            return f"{cardinal(int(m[1]))} {'päev' if one else 'päeva'}{Rules._ends(m)}"
        return None

    def _clocked(self, m: re.Match[str]) -> Said:
        """Say a time with a full stop after a word that has a time: "praam läheb 11.40"."""
        ahead, rest = before(m), after(m)
        if not 4 < int(m[1]) < 25 or (m[4] and not int(m[1]) < int(m[4]) + (m[5] > m[2]) <= 25):
            return None
        noun = WORD.match(rest)
        cases, known = cases_of(noun[1]) if noun else (frozenset(), False)
        if known and noun[1] not in ("peale", "paiku") and (is_counted(noun[1]) or cases == {"part"}):
            return None
        # "Neljapäeval 8.10 vereproov", but "reedel 24.10 algab" is a day.
        if (
            not m[4]
            and 0 < int(m[2]) < 13
            and (
                m[2] != "10"
                or not re.match(rf" [{LOW}]{{4,}}(?:$|[,.])", rest)
                or re.match(r" (?:toimu|alga|kell|on )", rest)
            )
        ):
            return None
        if re.search(r"\d kuni $", ahead):
            return None
        if not CLOCKED.search(ahead) and not (rest.startswith((" peale", " seansi")) and int(m[2]) % 5 == 0):
            return None
        if m[4]:
            return f"{clock(m[1], m[2])} kuni {clock(m[4], m[5])}"
        case, end = tail(m.string, m.end())
        if not case and not int(m[2]) and re.search(r"(?i)(?<!\w)(?:alates|al\.?) $", ahead):
            case = "ela"
        if not case and re.search(r"(?i)(?<!\w)kuni $", ahead):
            case = "ter"
        return clock(m[1], m[2], case or "nom"), end

    @staticmethod
    def _day_from(written: str) -> str:
        day = STOPS.get(written.lower(), written)
        return day + "a" * (not day.endswith("e")) + "st"

    @staticmethod
    def _day_until(letter: str) -> str:
        return ("reede" if letter == "R" else DAYS[letter] + "a") + "ni"

    @staticmethod
    def _law(m: re.Match[str]) -> tuple[str, int]:
        """Say "§ 12 lg 3" in words, and "§ 1-ga" with the ending on the number."""
        case, end = tail(m.string, m.end())
        parts = [*(m[2].split("."))]
        said = [say(part) for part in parts[:-1]] + [say(parts[-1], case or "nom")]
        return (
            f"{bend(['paragrahv', 'paragrahvi'], CASE_OF[m[1]]) if m[1] else owner(m)} {' punkt '.join(said)}"
            + (f" lõige {cardinal(int(m[3]))}" if m[3] else "")
            + (f" punkt {cardinal(int(m[4]))}" if m[4] else "")
        ), end

    def _class(self, m: re.Match[str]) -> str:
        """Say "10. kl õpilased" as "kümnenda klassi" and "7. kl" at the end as "seitsmes klass"."""
        case = governor(before(m)) or ("gen" if re.match(rf" [{LOW}]", after(m)) else "nom")
        case = "nom" if case == "ela" else case
        head = f"{ordinal(int(m[1]), case)} kuni " if m[1] else ""
        letter = f" {m[4].strip().upper()}" if m[4] else ""
        return self._stop(m, f"{head}{ordinal(int(m[3]), case)}{letter} {bend(['klass', 'klassi', 'klassi'], case)}")

    def _century(self, m: re.Match[str]) -> Said:
        """Say "18. saj lõpus" as "sajandi", "18. saj" as "sajand" and "ehitati 18. saj." as "sajandil"."""
        number = int(m[1]) if m[1] else from_roman(m[2])
        word = re.match(r" ([^\W\d_]+)", after(m))
        half = word and word[1] in ("I", "II")
        ahead = before(m)
        case = governor(ahead) or (
            "gen"
            if word and (word[1].startswith(("lõp", "alg", "kesk", "teis", "esim")) or not word[1].islower())
            else "ade"
            if re.search(rf"[{LOW}] $", ahead)
            else "gen"
            if half or (word and names_thing(word[1]))
            else "nom"
        )
        return (
            self._stop(m, f"{ordinal(number, case)} {bend(['sajand', 'sajandi', 'sajandit'], case)}")
            if number
            else None
        )

    def _year_word(self, m: re.Match[str]) -> str:
        """Say "1995. a" as "aastal", and as "aasta" ahead of a noun: "1995. a mais", "500. a eKr"."""
        word = re.match(r" ([^\W\d_]+)", after(m))
        noun = (
            word and word[1].islower() and cases_of(word[1])[0] - {"ine"} and not re.search("(?:tud|nud|dud)$", word[1])
        )
        noun = noun or (word and names_thing(word[1]))
        noun = noun or (word and word[1] in ("mais", "sügisel", "kevadel", "suvel", "talvel", "lõpus", "alguses"))
        month = word and word[1].lower().startswith(tuple(MONTHS))
        era = word and word[1] in ("eKr", "pKr", "e")
        # "1. oktoober 2018. a" and "10. juunist 2002. a" have the case of the month.
        # A car: "Müüa Toyota Avensis 2013. a, 1.8 bensiin".
        if not word and re.search(r"(?i)(?<!\w)(?:müüa|müün|müüma|läbisõit\w*|diisel|bensiin)(?!\w)", m.string):
            return self._stop(m, f"{ordinal(int(m[1]), 'gen')} aasta")
        dated = re.search(rf"\d\. ?(?:{MONTH}|{MONTHS_OWN}(l|st|ni|ks)) $", before(m)) if not noun else None
        if dated:
            case = CASE_OF[dated[1]] if dated[1] else "nom"
            return self._stop(
                m, f"{ordinal(int(m[1]), 'gen' if case == 'ter' else case)} {bend(['aasta', 'aasta'], case)}"
            )
        case = governor(before(m)) or (
            "nom"
            if era
            else "gen"
            if noun or month or (re.search(r"(?:^|[,(] ?)$", before(m)) and not (word and word[1] in NOT_NOUNS))
            else "ade"
        )
        return self._stop(m, f"{ordinal(int(m[1]), case)} {bend(['aasta', 'aasta', 'aastat'], case)}")

    def _short(self, m: re.Match[str]) -> Said:
        written, said, rest = m[1], STOPS[m[1]], after(m)
        ahead = before(m)
        if written in ("st", "u", "al", "pr", "jt", "no", "saj", "lg") and rest[:1] == "-":
            return None
        named = re.match(r" ?\d", rest) or re.search(rf"[{HIGH}][\w-]* $", ahead)
        if written in ("tn", "mnt", "pst") and not named:
            return None
        if written in ("pr", "jm") and re.search(r"\d $", ahead):
            return None
        if written in DAY_WORDS and re.search(r"[^\W_],? $", ahead):
            on = re.match(
                rf" (?:{DAY}\.? ?(?:{MONTHS_OWN}l|{MONTH_NUMBER}\.?(?!\d))|kella? |kl |[012]?\d[:.][0-5]\d)", rest
            )
            on = on or (re.match(r"\s*(?:$|\n)", rest) and re.search(r"(?:^|[^,])(?<! ja) $", ahead))
            said = said + "al" if on else said
        elif written in DAY_WORDS and re.match(
            r" (?:tule|lähe|saa[bm]|tee[mb]|ei |olen |oleme |kohtu|toimu|sõida|alga|jõua|lõpe)", rest
        ):
            said += "al"
        if written in ("u", "ca", "Ca", "al", "Al") and not re.match(rf" ?(?:\d|[{LOW}])", rest):
            return None
        if written in ("tel", "mob", "nr", "Nr", "NR", "lk", "krt") and re.match(r"-", rest):
            return None
        if written == "Tel" and m[0][-1] != "." and re.match(rf" [{HIGH}]", rest):
            return None
        if written == "lk" and re.search(r"\d $", ahead):
            said = "lehekülge"
        if written == "saj" and re.match(r" (?:algu|lõpu|keskp|teis|esim)", rest):
            said = "sajandi"
        if written in ("hr", "pr", "dr", "lp") and not re.match(rf" ?[{HIGH}{LOW}]", rest):
            return None
        if (written == "St" and not re.match(rf" [{LOW}]", rest)) or (written == "Al" and not re.match(r" \d", rest)):
            return None
        if written.lower() == "keskm" and re.match(rf" [{LOW}]", rest):
            said = said.removesuffix("selt") + "ne"
        # "Temp" is a trick too.
        if written.lower() in ("temp", "keskm", "ins") and m[0][-1] != "." and not re.match(r" ?[-−+]?\d", rest):
            return None
        if (
            written in ("aud", "Aud", "keskm", "Keskm", "temp", "Temp", "Al", "surn", "Surn", "sünd", "Sünd")
            and rest.strip()
        ):
            return said + " " * rest[:1].isalnum()
        if written in ("nr", "Nr", "NR", "tn", "mnt", "pst", "lk", "tel", "krt", "krs") and re.match(
            r" \d| ?[(+]", rest
        ):
            return said.capitalize() if written[0] == "N" else said
        if SENTENCE_START.search(ahead) and written[0].isupper():
            said = said.capitalize()
        if written in ("s.a", "s/a") and re.match(f" {SEASON}", rest):
            return "selle aasta"
        if written.lower() in OPENERS and rest.strip():
            return said + " " * rest[:1].isalnum()
        return self._stop(m, said)

    # Dates and years.

    def _date(self, day: int, month: int, year: str | None, case: str) -> str:
        name = MONTHS[month - 1]
        forms = next(noun.split() for noun in DATA["nouns"] if noun.startswith(name + " "))
        said = f"{ordinal(day, 'gen' if case in LAST_ONLY else case)} {bend(forms, case)}"
        return f"{said} {cardinal(int(year))}" if year else said

    def _date_case(self, m: re.Match[str]) -> tuple[str, int]:
        """The case of a date in digits: when something happens, unless the words around say more."""
        case, end = tail(m.string, m.end())
        if case:
            return case, end
        ahead, rest = before(m), after(m)
        if re.match(rf"\.?(?:{DASH}| kuni ){DAY}\.\s?{MONTH_NUMBER}(?!\d)", rest):
            return "ela", end
        if re.search(rf"\d\.?{DASH}$|(?:(?<!\w)|(?<=mine))kuni $", ahead):
            return "ter", end
        if asked := governor(ahead):
            return asked, end
        if rest[:1] == ":":
            return "nom", end
        if re.match(
            r" (?:seisuga|koosolek|otsus(?!ta)|kuup|määrus|seadus|leping|kir[ij]|protokoll|arve|korraldus|kohtuotsus)",
            rest,
        ):
            return "gen", end
        if re.match(rf",? (?:kell|kl|sündin\w+|[{LOW}]{{3,}}(?:[aei]s|[ai]ti|sid)) ", rest + " ") or re.search(
            r"(?:päeval|reedel|toimu\w+|sündin\w+),? $", ahead
        ):
            return "ade", end
        if re.search(r"(?:^|[:\n(|]\s*|päev,? |reede,? |[Kk]uupäev |[Tt]ähtaeg |[Tt]arne |(?<!\w)on |[-–] )$", ahead):
            return "nom", end
        return "ade", end

    def _dated(self, m: re.Match[str]) -> Said:
        day, month = int(m["day"]), int(m["month"])
        case, end = self._date_case(m)
        said = self._date(day, month, m["year"], case)
        rest = m.string[end : end + 60]
        if m["year"] and (of_year := re.match(rf" ?a(?:\.|(?!\w))(?= [{LOW}])", rest)):
            return f"{self._date(day, month, None, case)} {ordinal(int(m['year']), 'gen')} aasta", end + of_year.end()
        dash = re.match(rf"\.?{DASH}(?={DAY}\.\s?{MONTH_NUMBER}(?!\d))", rest) if case == "ela" else None
        if dash:
            return f"{said} kuni ", end + dash.end()
        stop = m["stop"]
        if stop and ENDS_SENTENCE.match(rest):
            said += "."
        return said, end

    def _day_or_time(self, m: re.Match[str]) -> Said:
        """Say "lõpeb 30.09" as a day and "algab 10.10" as a time."""
        ahead = before(m)
        # "E 5.01 kell 12" and "L 24.12".
        if re.search(r"(?<![\w.])[ETKNRLP],? $", ahead) and (
            int(m["day"]) > 23 or re.match(r",? (?:kell|kl)(?!\w)", after(m))
        ):
            return self._dated(m)
        time = int(m["day"]) < 25 and (
            HOURS_JUST.search(ahead) or (HOURS.search(ahead) and re.search(r"\d[:.]\d\d(?:,| ja| või) $", ahead))
        )
        if time and (int(m["month"]) % 5 == 0 or re.search(r"(?i)k(?:ell|ella|l) $", ahead)):
            return None
        return None if (is_label(ahead) and not time) or LASTED.search(ahead) else self._dated(m)

    def _dates(self) -> Iterable[Step]:
        yield (
            (
                rf"(?<![\w.,/:])(?<!\d[-–])(?P<first>{DAY})\.?{DASH}(?P<day>{DAY})\.(?P<month>0[1-9]|1[0-2])"
                rf"(?:\.(?P<year>(?:19|20)\d\d))?(?P<stop>\.?)(?![\w%/]|\.?\d)"
            ),
            lambda m: (
                f"{ordinal(int(m['first']), 'ela')} {self._date(int(m['day']), int(m['month']), m['year'], 'ter')}"
                + ("." if m["stop"] and ENDS_SENTENCE.match(after(m)) else "")
                if int(m["first"]) < int(m["day"])
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w.,/:])(?P<day>{DAY})(?P<sign>[./])\s?(?P<month>{MONTH_NUMBER})(?P=sign)\s?"
                rf"(?P<year>(?:19|20)\d\d)(?P<stop>\.?)(?![^\W{LOW}]|[/%]|\.\d)"
            ),
            self._dated,
        )
        yield (
            rf"(?<![\w.,/:-])(?P<year>{YEAR})-(?P<month>0[1-9]|1[0-2])-(?P<day>0[1-9]|[12]\d|3[01])(?P<stop>)(?![\w-])",
            self._dated,
        )
        yield (
            rf"(?<![\w.,/:])(?P<day>{DAY})\.(?P<month>0[1-9]|1[0-2])\.(?P<year>)(?P<short>\d\d)(?P<stop>)(?!\w|[.,]\d)",
            lambda m: (
                None
                if LASTED.search(before(m))
                else self._date(int(m["day"]), int(m["month"]), "20" + m["short"], self._date_case(m)[0])
            ),
        )
        yield (
            (
                rf"(?<![\w.,/:])(?P<day>{DAY})\.(?P<month>0[1-9]|1[0-2])(?P<year>)(?P<stop>\.?)"
                r"(?![\d%€]|[.,:]\d| ?(?:\d|€|%|m|cm|km|kg|mm|eurot|tundi|l)(?!\w))"
            ),
            self._day_or_time,
        )
        # "kokkusaamine 1.7.", but "3.7. Tulemused" is a section.
        yield (
            rf"(?<=[{LOW}] )(?P<day>{DAY})\.(?P<month>[1-9])(?P<year>)(?P<stop>\.)(?![\w%€)]| ?[-–\d])",
            lambda m: None if SECTION.search(before(m)) else self._dated(m),
        )
        yield (
            r"(?<![\w.,/:-])(0[1-9]|1[0-2])[./]((?:19|20)\d\d)(?![\w/]|[.,]\d)",
            self._month_year,
        )
        yield (
            rf"\s?[-–]\s?(?={DAY}\. ?{MONTH})",
            lambda m: " kuni " if re.search(rf"{MONTH}(?: {YEAR}\.?)?$", before(m)) else None,
        )
        # "2023 suvel" and "2021 oktoobris".
        yield (
            (
                rf"{START}(20[0-4]\d|19\d\d)"
                rf"(?= (?:(?:suve|sügise|kevade|talve)(?:l|ks|ni|st)?|{MONTHS_OWN}(?:s|ks|ni|st))(?!\w))"
            ),
            lambda m: (
                None
                if re.search(rf"{MONTH}[{LOW}]* $|\d\.? ?$", before(m).lower())
                else f"{ordinal(int(m[1]), 'gen')} aasta"
            ),
        )
        # "24.-26. dets"
        yield (
            rf"(?<![\w.,/:-])({DAY})\.?{DASH}({DAY})\. ?((?i:{longest_first(SHORT_MONTHS)}))(\.?)(?!\w)",
            lambda m: (
                f"{ordinal(int(m[1]), 'ela')} {self._date(int(m[2]), SHORT_MONTHS[m[3].lower()], None, 'ter')}"
                + ("." if m[4] and ENDS_SENTENCE.match(after(m)) else "")
                if int(m[1]) < int(m[2])
                else None
            ),
        )
        # "12. okt", "3. dets.", "5 nov 2021".
        yield (
            rf"(?<![\w.,/:-])({DAY})\.? ?((?i:{longest_first(SHORT_MONTHS)}))(\.?)(?!\w)(?: ({YEAR})(?!\w))?",
            self._short_month,
        )
        yield (
            rf"(?<![\w.])((?i:{longest_first({*SHORT_MONTHS} - {'mär'})}))\.(?= ?[\d,)-]|$)",
            lambda m: MONTHS[SHORT_MONTHS[m[1].lower()] - 1] + " " * after(m)[:1].isdigit(),
        )
        # "1937 aastal" and "2013 eelarveaasta" lack the full stop, and "23 juunil" too.
        yield (
            rf"{START}({YEAR})(?= {NAMES_NUMBER}(?!\w))(?! aastat)",
            lambda m: ordinal(int(m[1]), *self._ranked(m)),
        )
        yield (
            rf"{START}({DAY}) ({longest_first(name.capitalize() for name in MONTHS)}) ({YEAR})(?!\w)",
            lambda m: self._date(
                int(m[1]),
                [name.capitalize() for name in MONTHS].index(m[2]) + 1,
                m[3],
                "ade" if re.search(rf"[{LOW}] $", before(m)) else "nom",
            ),
        )
        yield (
            rf"{START}({DAY})(?= ?{MONTH}[{LOW}]*(?!\w))",
            lambda m: ordinal(int(m[1]), *self._ranked(m)),
        )
        yield (
            rf"{START}({YEAR})\.?({DASH}|/)({YEAR}|\d\d)(\.)(?=\s?{NAMES_NUMBER})",
            self._two_years,
        )
        yield (
            rf"{START}({YEAR})/({YEAR}|\d\d)(\.?)(?= ?{NAMES_NUMBER})|{START}({YEAR})/({YEAR}|\d\d){END}",
            lambda m: (
                self._two_years(m)
                if m[1]
                else (" kuni " if int(m[5]) == int(m[4]) + 1 else " ").join(
                    cardinal(int(part)) for part in m.group(4, 5)
                )
            ),
        )
        yield (
            rf"{START}({YEAR}){DASH}({YEAR}|\d\d(?!\.\s?[{LOW}])){END}",
            lambda m: (
                f"{cardinal(int(m[1]))} kuni {cardinal(int(m[2]))}"
                if not re.match(rf" ?(?:{UNIT}|eurot?|inime|kroon|dollar|korda)", after(m))
                and int(m[2]) > int(m[1]) % (100 if len(m[2]) == 2 else 10**4)
                and (len(m[2]) == 4 or int(m[2]) > 12)
                else None
            ),
        )
        yield (
            rf"(?<=\()({YEAR})-(0[1-9]|1[0-2])(?=\))",
            lambda m: f"{cardinal(int(m[1]))} kuni {cardinal(int(m[1][:2] + m[2]))}" if m[2] > m[1][2:] else None,
        )

    @staticmethod
    def _month_year(m: re.Match[str]) -> str:
        """Say "kuni 11/2026" as "novembrini" and "11/2026" as "november"."""
        ahead, name = before(m), MONTHS[int(m[1]) - 1]
        case = governor(ahead) or ("ter" if re.search(r"(?<!\w)[Kk]uni $", ahead) else "nom")
        forms = next(noun.split() for noun in DATA["nouns"] if noun.startswith(name + " "))
        return f"{bend(forms, case)} {cardinal(int(m[2]))}"

    def _ranked(self, m: re.Match[str]) -> tuple[str, bool]:
        case, plural = ranked(m.string, m.start(), m.end())
        return case, False if m[1] and len(m[1]) == 4 and not plural else plural

    def _two_years(self, m: re.Match[str]) -> str:
        case, _ = ranked(m.string, m.start(), m.end())
        first, last = m[1], m[len(m.groups()) - 1] if m[3] is not None and len(m.groups()) == 4 else m[2]
        joined = " kuni " if "/" not in m[0] else " "
        return f"{ordinal(int(first), case)}{joined}{ordinal(int(last), case)}"

    def _short_month(self, m: re.Match[str]) -> Said:
        ahead, month = before(m), SHORT_MONTHS[m[2].lower()]
        case = governor(ahead) or (
            "ter"
            if re.search(r"(?<!\w)kuni $", ahead)
            else "nom"
            if re.search(r"(?:^|(?<!\d\.)[-–:(\n]\s*)$", ahead) and not re.match(rf" [{LOW}]", after(m))
            else "ade"
        )
        said = self._date(int(m[1]), month, m[4], case)
        return said + ("." if m[3] and not m[4] and ENDS_SENTENCE.match(after(m)) else "")

    # Times.

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        yield (
            rf"{START}(\d{{1,3}})[:,](\d{{1,3}})(?:[-–](\d{{1,3}}))?(?![\w:]|[.,-]\d)",
            lambda m: (
                f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}" + (f" kuni {cardinal(int(m[3]))}" if m[3] else "")
                if VERSE.search(before(m))
                else None
            ),
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: (
                f"{clock(m[1], m[2])} {digits(m[3]) if m[3][0] == '0' else cardinal(int(m[3]))}"
                if HOURS_JUST.search(before(m))
                else " ".join(
                    f"{cardinal(int(part))} {forms[0] if int(part) == 1 else forms[2]}"
                    for part, forms in zip(m.groups(), (UNITS["h"], UNITS["min"], UNITS["s"]), strict=True)
                    if int(part)
                )
            ),
        )
        yield (
            rf"{START}(\d{{1,2}})(?::([0-5]\d[.,]\d{{1,3}})|\.([0-5]\d,\d{{1,3}}))(?![\w:])",
            lambda m: f"{self._lasted(m[1], 'minut')} {say(re.sub('^0', '', m[2] or m[3]))} sekundit",
        )
        yield (
            rf"{START}(\d{{1,3}}):([0-5]\d) ?min(?:ut\w*)?(?!\w)",
            lambda m: self._lasted(m[1], "minut") + (f" {self._lasted(m[2], 'sekund')}" if int(m[2]) else ""),
        )
        # "Ajaga 54.20" and "ajaga 1.25.30".
        yield (
            rf"{START}(?:(\d)\.)?(\d{{1,3}})\.([0-5]\d)(?!\w|[.,:]\d| ?(?:{UNIT}))",
            lambda m: (
                (f"{self._lasted(m[1], 'tund')} " if m[1] else "")
                + f"{self._lasted(m[2], 'minut')} {self._lasted(m[3], 'sekund')}"
                if LASTED.search(before(m))
                else None
            ),
        )
        yield (
            (
                rf"(?P<word>(?<!\w)(?:[Kk]ella?|[Kk]l)\.?:? ?)?{START}{hour}(?:[:.]{minute})?(?: ?(?:{DASH}| kuni ))"
                rf"{hour}(?:[:.]{minute})?(?![\w:%]|[.,/]\d)"
            ),
            self._hours,
        )
        yield (
            rf"(?P<word>(?<!\w)(?:[Kk]ella?|[Kk]l)\.?:? ?)?{START}{hour}(?P<sign>[:.]){minute}(?!\d|[:/]\d|[.,]\d|%)",
            self._time,
        )
        yield rf"(?P<word>(?<!\w)(?:[Kk]ella?|[Kk]l)\.?:? ?){hour}(?![\d:/%]|[.,]\d)(?!\. ?[{LOW}])", self._time
        yield (
            rf"{START}(\d{{1,3}})(?: : |: ?|(?={DASH}))(?:{DASH})?(\d{{1,3}})(?![\w:%]|[.,]\d)(?!\s?=)",
            self._score,
        )

    @staticmethod
    def _lasted(written: str, name: str) -> str:
        """Say "1" and "20" of "1:20" with a unit: "üks minut", "kakskümmend sekundit"."""
        number = int(written)
        return f"{cardinal(number)} {name if number == 1 else name + ('i' if name == 'tund' else 'it')}"

    def _score(self, m: re.Match[str]) -> Said:
        """Say "79:70" and "võitis 3-1" as two numbers. "3-1" without a word about a game is no score."""
        if ":" not in m[0]:
            # "võit 3–2 lisaajal"
            sure = int(m[1]) > int(m[2]) and re.match(
                r" (?:lisaaja|kordusmängu|penalti|kodu|võõrsi|avapoolaja)", after(m)
            )
            noun = WORD.match(after(m))
            counts = counted(m.string, m.end(), m.end(), strict=True) != "nom" or (noun and cases_of(noun[1])[1])
            if not SCORE.search(before(m)) or (counts and not sure):
                return None
        case, end = tail(m.string, m.end())
        return f"{cardinal(int(m[1]))} {cardinal(int(m[2]), case or 'nom')}", end

    def _clock_case(self, m: re.Match[str], word: str) -> tuple[str, int]:
        """The case of a time. "Kell viis" has none, but "kella viie paiku" and "enne kella viit" do."""
        case, end = tail(m.string, m.end())
        if case or not word.lower().startswith("kella"):
            return case or "nom", end
        ahead = before(m)
        if re.search(r"(?i)(?<!\w)(?:enne|pärast|peale) $", ahead):
            return "part", end
        if re.search(r"(?i)(?<!\w)alates $", ahead):
            return "ela", end
        if re.search(r"(?i)(?<!\w)kuni $", ahead):
            return "ter", end
        return "gen", end

    @staticmethod
    def _clock_word(written: str | None) -> str:
        if not written:
            return ""
        word = written.strip(" .:")
        return {"kl": "kell", "Kl": "Kell"}.get(word, word) + " "

    def _time(self, m: re.Match[str]) -> Said:
        word, minutes = m["word"], m[4] if m.re.groups > 2 else None
        if minutes is None and m.re.groups > 2:
            return None
        ahead, rest = before(m), after(m)
        if (
            not word
            and m["sign"] == "."
            and not HOURS.search(ahead)
            and not re.search(r"(?<![\w.])[ETKNRLP],? $", ahead)
            and not re.match(r" (?:paiku|algab|kohal|kohale)(?!\w)", rest)
            and not (
                re.search(r"(?:^|\()$", ahead) and m[4] == "00" and re.match(r"\s[^\W\d_]", rest) and 5 < int(m[2]) < 24
            )
            and not (
                re.search(r"(?i)(?<!\w)(?:alates|kuni) $", ahead)
                and m[4] in QUARTERS
                and 5 < int(m[2]) < 24
                and not ((noun := WORD.match(rest)) and is_counted(noun[1]))
            )
            and not (
                (MEET.search(ahead) or re.match("-(?:le|lt|ks|ni)", rest)) and m[4][1] in "05" and 5 < int(m[2]) < 24
            )
        ):
            return None
        if not word and m["sign"] == "." and re.match(rf" ?(?:{UNIT}|[{LOW}]+(?<!l)t(?!\w))", rest):
            return None
        if not word and m["sign"] == ":" and int(minutes) and SCORE.search(ahead) and not HOURS_JUST.search(ahead):
            return None
        case, end = self._clock_case(m, word or "")
        if not word and HOURS_JUST.search(ahead) and re.search("kella $", ahead):
            case, end = self._clock_case(m, "kella")
        hours = m[2]
        return self._clock_word(word) + clock(hours, minutes, case), end

    def _hours(self, m: re.Match[str]) -> Said:
        """Say hours from one to another: "kell 9-17" and "E-R 9.00-17.00"."""
        word, rest, ahead = m["word"], after(m), before(m)
        _, first, low, last, high = m.groups()
        timed = bool(low or high)
        days = re.search(r"(?:päev|reede)(?:ani|ni|a|al|l|iti|eti)?:? $|(?<![\w.])[ETKNRLP](?:-[ETKNRLP])?:? $", ahead)
        opened = HOURS.search(ahead) and (timed or HOURS_JUST.search(ahead))
        if not word and not opened and not (days and int(last) > int(first)) and not (":" in m[0] and low and high):
            return None
        noun = WORD.match(rest) if not (word or timed) else None
        if not word and (re.match(rf" ?(?:{UNIT}|%)", rest) or (noun and is_counted(noun[1]))):
            return None
        if (timed and not (low or first)) or int(first) > 24 or int(last) > 24:
            return None
        _, end = tail(m.string, m.end())
        if word and word.lower().startswith("kella") and re.match(" (?:paiku|vahel|ajal|ringis)", rest):
            return (
                (
                    f"{self._clock_word(word)}{clock(first, low, 'gen')} "
                    f"{'ja' if ' vahel' in rest[:7] else 'kuni'} {clock(last, high, 'gen')}"
                ),
                end,
            )
        if (word and word.lower().startswith("kella")) or (days and not word):
            return (
                (
                    f"{self._clock_word(word)}{clock(first, low, 'ela')} "
                    f"{'kuni ' if ' kuni ' in m[0] else ''}{clock(last, high, 'ter')}"
                ),
                end,
            )
        return f"{self._clock_word(word)}{clock(first, low)} kuni {clock(last, high)}", end

    # Sums, sizes and Roman numbers.

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"{START}{N}(?:(?:\s?[-−–+*×xX÷/]\s?|:| : ){N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: self._sum(m[0]),
        )
        yield rf"{START}{N}(?: ?\+ ?{N})+{END}(?!\.\s[{LOW}])", lambda m: self._sum(m[0])
        size = rf"({N})(?: ?({UNIT}))?"
        side = rf"(?:([{''.join(SIDES)}])\s?)?({N})"
        yield rf"(?<![\w/]){side} ?[xX×*] ?{side}(?: ?[xX×*] ?{side})? ?({UNIT})", self._sides
        yield rf"{START}{size} ?[xX×*] ?{size}(?: ?[xX×*] ?{size})?(?!\d)", self._sizes
        yield (
            rf"{START}(\d+)[-–](\d+) ?[x×](?!\w| ?\d)",
            lambda m: f"{cardinal(int(m[1]))} kuni {cardinal(int(m[2]))} korda",
        )
        yield rf"{START}(\d+) ?[x×](?!\w)", lambda m: f"{cardinal(int(m[1]))} {'kord' if m[1] == '1' else 'korda'}"
        yield r"(?<=[\w)€$%]) ?= ?(?=[\w(€$-])", lambda _: " võrdub "
        yield (
            rf"(?<![\w.,/])(?<!\d )[x×]([1-9])(?![\w/]|[.,]\d| ?[x×]| ?{UNIT})",
            lambda m: f"{cardinal(int(m[1]))} {'kord' if m[1] == '1' else 'korda'}",
        )
        # "2 kala/pere"
        yield (
            rf"(?<=[{LOW}]{{3}})/({longest_first(word for word in PER if len(word) > 3 and word.isalpha())})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if (found := re.search(rf"(?<![\w.,])\d+ ([{LOW}]+)$", before(m)))
                and found[1] not in {**UNITS, **MONEY}
                else None
            ),
        )
        yield r"(?<=\d)\+(?=[^\W\d_]{3})", lambda _: " pluss "
        yield r"(?:(?<=[\w)] )|(?<![^\n]))\+(?= [^\W_])", lambda _: "pluss"

    def _sizes(self, m: re.Match[str]) -> Said:
        """Say "60x90 cm" as "kuuskümmend korda üheksakümmend sentimeetrit"."""
        units = [part for part in m.group(2, 4, 6) if part]
        written = [part for part in m.group(1, 3, 5) if part]
        if len(set(units)) > 1:
            return None
        case, end = tail(m.string, m.end())
        case = case or ("gen" if asks_genitive(after(m)) else "nom")
        said = " korda ".join(
            [say(part, "nom" if case == "nom" else "gen") for part in written[:-1]]
            + [say(written[-1], "gen" if units and case in LAST_ONLY else case)]
        )
        return (
            f"{said} {bend({**UNITS, **MONEY}[units[0]], 'part' if case == 'nom' else case)}" if units else said
        ), end

    @staticmethod
    def _sides(m: re.Match[str]) -> Said:
        """Say "88xH87cm" as "kaheksakümmend kaheksa korda kõrgus kaheksakümmend seitse sentimeetrit"."""
        if not (m[1] or m[3] or m[5]) or m[7] not in UNITS:
            return None
        parts = [
            (SIDES[side] + " " if side else "") + say(written)
            for side, written in zip(m.group(1, 3, 5), m.group(2, 4, 6), strict=True)
            if written
        ]
        return f"{' korda '.join(parts)} {UNITS[m[7]][2]}"

    @staticmethod
    def _sum(written: str) -> str:
        said = {"?": "mitu", **SUMS, **dict.fromkeys("*×xX", "korda")}
        return " ".join(said.get(part) or say(part) for part in re.findall(rf"{N}|[^\s\d]", written))

    def _romans(self) -> Iterable[Step]:
        roman = "[IVXLCDM]+"
        yield (
            rf"(?<![\w.])({roman}){DASH}({roman})(?= [{LOW}])",
            lambda m: (
                f"{ordinal(first, case)} kuni {ordinal(last, case)}"
                if (first := from_roman(m[1]))
                and (last := from_roman(m[2]))
                and (case := ranked(m.string, m.start(), m.end())[0])
                else None
            ),
        )
        yield rf"(?<![\w'’&.-])({roman})(\.(?= [{LOW}]))?(?![\w'’+]|\.\w)", self._roman

    def _roman(self, m: re.Match[str]) -> Said:
        number, ahead, rest = from_roman(m[1]), before(m), after(m)
        if not number or (number > 50 and len(m[1]) < 3):
            return None
        case, end = tail(m.string, m.end())
        word = WORD.match(rest) if rest[:1] == " " else None
        known = bool(word) and cases_of(word[1])[1]
        if re.search(rf"(?<!\w)(?:{KINGS}) $", ahead):
            owns = known or (word and OWNED.match(word[1]))
            return ordinal(number, case or ("gen" if owns else "nom")), end
        if len(m[1]) == 1 and (m[1] in "LCDM" or not (known or (m[1] in "IV" and m[2]))):
            return None
        if known or (word and not is_label(ahead) and word[1].lower() not in NOT_NOUNS):
            named = re.search(rf"(?<!\w)[{HIGH}][{LOW}]+ $", ahead)
            return ordinal(number, *(("nom",) if named and not known else ranked(m.string, m.start(), m.end())))
        return cardinal(number, case or "nom"), end

    # Ordinals and counts.

    def _ordinals(self) -> Iterable[Step]:
        yield (
            rf"{START}(\d{{1,4}})(?:{DASH}(\d{{1,4}}))?(?=\.?[-–‑]?(?:n?da|se|ne|mene|mas|jas|nes|nde)[{LOW}]*(?!\w))",
            self._ending,
        )
        yield (
            rf"{START}(\d{{1,3}})\. ?km(?:-l)?(?![\w/])",
            lambda m: (
                f"{ordinal(int(m[1]), case)} {bend(UNITS['km'], case)}"
                if (case := "ade" if before(m).strip() else "nom")
                else None
            ),
        )
        yield rf"{START}(\d{{1,2}})\.-({ENDINGS})(?!\w)", lambda m: ordinal(int(m[1]), CASE_OF[m[2]])
        # "5a klass" and "5.b klassi".
        yield (
            rf"{START}(\d\d)\+(\d\d?)\.(?= [{LOW}])",
            lambda m: f"{cardinal(int(m[1]))} pluss {ordinal(int(m[2]), *ranked(m.string, m.start(), m.end()))}",
        )
        yield (
            rf"{START}(\d{{1,2}})\.? ?([a-fA-F])\.?(?= (?:klass|kl)[{LOW}]*)",
            lambda m: f"{ordinal(int(m[1]), ranked(m.string, m.start(), m.end())[0])} {m[2].upper()}",
        )
        yield (
            rf"{START}(\d{{1,4}}){DASH}(\d{{1,4}})(?:\.\s?(?=[{LOW}])| (?={MONTH}))",
            lambda m: (
                f"{ordinal(int(m[1]), *ranked(m.string, m.start(), m.end()))} kuni "
                f"{ordinal(int(m[2]), *ranked(m.string, m.start(), m.end()))} "
                if int(m[1]) < int(m[2])
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w/])(?<!\d[.,:])(\d{{1,4}})\.(?=\s?(?:[-–/,]|ja|ning|või|kuni)\s?\d{{1,4}}\.\s?(?:[{LOW}]"
                rf"|[-–/,]))(\s?[-–/]\s?)?"
            ),
            self._chained,
        )
        yield rf"{START}(\d\d?)/(\d\d?) (korrus[{LOW}]*)", self._floor
        yield (
            rf"{START}(\d{{1,2}})\.{DASH}(\d{{1,2}})(\.)(?![\w.]|,\d)",
            lambda m: (
                f"{ordinal(int(m[1]))} kuni {ordinal(int(m[2]))}" + "." * bool(ENDS_SENTENCE.match(after(m)))
                if int(m[1]) < int(m[2])
                else None
            ),
        )
        yield (
            rf"(?<![\w/])(?<!\d[.,:])(\d{{1,4}})\.(\s?)(?=[{LOW}]|(?:{NAMES_NEXT}|{MONTH.title()}) )",
            self._nth,
        )

    def _floor(self, m: re.Match[str]) -> Said:
        """Say "3/5 korrus" as "kolmas korrus viiest"."""
        first, last = int(m[1]), int(m[2])
        if first > last:
            return None
        case = ranked(m.string, m.start(), m.start(3) - 1)[0]
        return f"{ordinal(first, case)} {m[3]} {cardinal(last, 'ela')}"

    def _chained(self, m: re.Match[str]) -> str:
        joined = "" if not m[2] else " " if "/" in m[2] else " kuni "
        start = m.end() - len(m[2] or "")
        case, plural = ranked(m.string, m.start(), start)
        return ordinal(int(m[1]), case, plural=plural) + joined

    def _nth(self, m: re.Match[str]) -> Said:
        ahead, rest = before(m), after(m)
        word = re.match(r"\w+", rest)[0]
        if (grown_word := re.match(rf"({GROWN})(?!\w)", rest)) and not re.match("üle|rahvus|vaba|ava", rest):
            return grown(cardinal(int(m[1]), "gen"), grown_word[1]), m.end() + grown_word.end()
        if word in ("a", "s", "m") or (is_label(ahead) and not cases_of(word)[1] and word in NOT_NOUNS):
            return None
        # A line of a list: "5. palu selgitust".
        if re.search(r"(?:^|\n)\s*$", ahead) and not cases_of(word)[1] and word in NOT_NOUNS:
            return None
        case, plural = ranked(m.string, m.start(), m.end())
        return ordinal(int(m[1]), case, plural=plural) + " "

    def _ending(self, m: re.Match[str]) -> Said:
        """Say an ordinal with its written ending: "2010-ndatel", "5ndat", "90ndad", "1-sel"."""
        number = int(m[2] or m[1])
        if number % 10 not in (1, 2) and (aged := re.match(rf"-?((?:ne|se)[{LOW}]*)", after(m))):
            if aged[0] == "-ne" and governor(before(m)) == "gen":
                return cardinal(number, "gen"), m.end() + aged.end()
            # "Isa on 50ne" is "viiekümnene".
            return cardinal(number, "gen") + aged[1], m.end() + aged.end()
        if found := NTH.match(m.string, m.end()) or NTH_ANY.match(m.string, m.end()):
            named = found.groupdict()
            if named.get("nom"):
                case, plural = "nom", False
            else:
                mark = named["plural"]
                plural = bool(mark)
                case = (
                    "part"
                    if mark == "id" or named["case"] == "t"
                    else "nom"
                    if mark == "d"
                    else CASE_OF.get(named["case"] or "", "gen")
                )
            said = ordinal(number, case, plural=plural)
            if m[2]:
                said = f"{ordinal(int(m[1]), 'gen' if case in LAST_ONLY else case, plural=plural)} kuni {said}"
            return said, found.end()
        return None

    def _amounts(self) -> Iterable[Step]:
        """A number with what is counted: "20-aastane", "15-45 päeva", "13,2 mln €", "alates 18€"."""
        yield (
            rf"{START}(?:({N}){DASH})?({N})\s?-?(?:%-?|\s)?({GROWN})(?!\w)",
            lambda m: (
                (f"{say(m[1], 'gen')} kuni " if m[1] else "")
                + grown(say(m[2], "gen"), ("protsendi" if "%" in m[0] else "") + m[3])
            ),
        )
        yield (
            rf"{START}(?:({N}){DASH})?({N})(?: ?%-?)li(ne|s[{LOW}]*)(?!\w)",
            lambda m: (f"{say(m[1], 'gen')} kuni " if m[1] else "") + grown(say(m[2], "gen"), f"protsendili{m[3]}"),
        )
        yield (
            rf"{START}(\d+)-(?= (?:ja|või|kuni|ning) \d+-[{LOW}]{{4}})",
            lambda m: f"{cardinal(int(m[1]), 'gen')}-",
        )
        yield rf"(?<=[{LOW}:,] )([2-5])([+-])(?=[,.;!?)\s]|$)(?!\s\d)", lambda m: f"{say(m[1])} {SUMS[m[2]]}"
        yield rf"{START}(\d+[.,]\d+)-([{LOW}]{{4,}})(?!\w)", lambda m: f"{say(m[1], 'gen')} {m[2]}"
        yield (
            rf"{START}(\d+)-([{LOW}]{{4,}})(?!\w)",
            self._hyphened,
        )
        yield (
            rf"{START}(?:(\d{{1,2}})(-|–| kuni | ja | või ))?(\d{{1,2}})[.-]? ?a\.? ({PEOPLE}[{LOW}]*)",
            lambda m: aged(m[1], m[3], m[4], " kuni " if m[2] in ("-", "–") else m[2] or ""),
        )
        yield (
            rf"{START}({N})[.,][-–](?: ?(?:€|eurot?|eur|EUR))?(?!\w)",
            lambda m: f"{say(m[1])} {'euro' if m[1] == '1' else 'eurot'}",
        )
        rounds = {
            "2": "pool",
            "4": "veerand",
            "8": "kaheksandik",
            "16": "kuueteistkümnendik",
            "32": "kolmekümne kahendik",
        }
        yield rf"{START}1/(2|4|8|16|32)[- ]?(finaal[{LOW}]*)", lambda m: rounds[m[1]] + m[2]
        yield rf"{START}1/2-?(?=(?:tolli|liitri|kilo|meetri|aasta|tunni)(?:ne|se|st|si)[{LOW}]*)", lambda _: "poole"
        yield (
            r"(?<=\()([1-8]),(\d)(?=\))",
            lambda m: f"{say(m[1])}, {say(m[2])}" if int(m[2]) == int(m[1]) + 1 else None,
        )
        yield rf"{START}([248])K(?!\w)", lambda m: f"{cardinal(int(m[1]))} K"
        # "Hind 2.50" has no word for the money.
        yield (
            (
                rf"{START}(\d{{1,3}})[.,](\d\d)(?!\w|[.,:]\d| ?(?:{UNIT}|{BIGS})| ?[%–-]"
                r"| (?:eur|sen|kroon|dollar|nael|rubla|protsen))"
            ),
            lambda m: (
                self._money(int(m[1]), int(m[2]), MONEY["€"], "nom")
                if re.search(r"(?i)(?<!\w)(?:[a-zõäöü]*hind|maksab|maksis|maksavad|maksma):? $", before(m))
                else None
            ),
        )
        fraction = (
            rf"{START}(?:(\d+)(?: |(?=[½¼¾⅓⅔])))?(?:(\d{{1,2}})/(\d{{1,3}})(?![\w/]|[.,:]\d)|([½¼¾⅓⅔]))(?: ?({UNIT}))?"
        )
        yield fraction, self._fraction
        # "Avaldus nr 7-1/23/115" and "kruvid M6x40".
        yield r"(?<=nr )\d+(?:[-/]\d+){2,}(?!\w)", lambda m: " ".join(say(part) for part in re.split("[-/]", m[0]))
        yield r"(?<=(?<!\w)M)(\d\d?)[x×](\d+)(?!\w)", lambda m: f" {say(m[1])} korda {say(m[2])}"
        # A law, a tyre, a floor of a house: "2016/679", "195/65", "3/5 korrus".
        yield (
            rf"{START}(\d+(?:/\d+)+)(?:/(?=[{HIGH}]))?(?![{LOW}/]|[.,:]\d)(?: ?({UNIT}))?",
            lambda m: (
                " ".join(say(part) for part in m[1].split("/"))
                + (f" {({**UNITS, **MONEY})[m[2]][2]}" if m[2] else " " * (m[0][-1] == "/"))
            ),
        )
        yield rf"{START}\d+(?:\.\d+){{2,}}(?!\w)", lambda m: " ".join(say(part) for part in m[0].split("."))
        yield (
            (
                rf"(?:(?<=[{HIGH}{LOW}]{{2}} )|(?<![^\n]))(\d{{1,2}})\.(\d{{1,2}})"
                rf"(?![\w%€]|[.,:-]\d| ?[-–] ?\d)(\.(?= [{HIGH}]))?"
            ),
            self._version,
        )
        yield (
            (
                rf"(?<![\w/])(?<!\d[.,:])(?<![^\W_][-–—])(?:(?P<sign>[-−–+±])\s?(?=[\d$€£]))?(?P<pre>{SIGN_MONEY}\s?)?"
                rf"(?P<a>{N})(?: ?(?P<early>{UNIT})(?={DASH}[-+]?{SIGN_MONEY}?\d))?"
                rf"(?:(?! [-–] \d+ ?[x×](?!\w)){DASH}(?P<minus>[-+])?{SIGN_MONEY}?(?P<b>{N}))?"
                rf"(?P<big> ?{BIGS})?(?: ?(?P<unit>{UNIT}))?(?P<more>\+(?!\d))?"
            ),
            self._amount,
        )

    @staticmethod
    def _hyphened(m: re.Match[str]) -> Said:
        """Say "30-päeva jooksul" as if it had no hyphen, and "12-punktiline" as one word."""
        number, word = int(m[1]), m[2]
        if word in KNOWN:
            return f"{cardinal(number, 'nom' if KNOWN[word] == {'part'} else 'gen')} {word}"
        return None if word in NOT_NOUNS else grown(cardinal(number, "gen"), word)

    def _fraction(self, m: re.Match[str]) -> Said:
        whole, part, of, sign, unit = m.groups()
        first, second = FRACTION_SIGNS[sign] if sign else (int(part), int(of))
        case = governor(before(m)) if governor(before(m)) in ("gen", "part") else "nom"
        floor = (
            re.search(r"(?i)(?:klass|korrus|grupp|rühm)\w* $", before(m))
            or re.match(r" (?:korrus|klass|maja)", after(m))
            or (not whole and ADDRESS.search(before(m)))
            or (not whole and re.search(rf"\([{HIGH}][{LOW}]{{3,}} $", before(m)) and after(m)[:1] in "),")
        )
        if (not sign and (floor or not (first < second and (second in (2, 3, 4, 5, 8, 10) or whole)))) or (
            unit in MONEY and not whole and second != 2 and not sign
        ):
            return None
        said = share(first, second, case)
        if whole == "1" and (first, second) == (1, 2):
            said = "pooleteise" if case == "gen" else "poolteist"
        elif whole:
            said = f"{cardinal(int(whole), case)} ja {said}"
        if unit:
            said += " " + bend({**UNITS, **MONEY}[unit], "part" if case == "nom" else case)
        return said

    def _version(self, m: re.Match[str]) -> Said:
        """Say "iOS 17.2" and the section "9.2. Tulemused" with "punkt"."""
        ahead = before(m)
        name = re.search(rf"(?<!\w)[^\W\d_]*[{HIGH}][^\W\d_]* $", ahead) and not SENTENCE_START.search(
            ahead[: ahead.rstrip().rfind(" ") + 1]
        )
        section = not ahead.rstrip(" ").strip("\n") and re.match(rf" [{HIGH}][{LOW}]", after(m))
        if not (
            name or section or re.search(r"(?i)(?<!\w)(?:p|(?:punkt|peatük|lõi|jaoti|versioon)\w*) $", ahead)
        ) or re.match(rf" ?(?:{UNIT}|{BIGS})", after(m)):
            return None
        return f"{say(m[1])} punkt {say(m[2])}{m[3] or ''}"

    def _amount(self, m: re.Match[str]) -> Said:
        text, unit, big = m.string, m["unit"], (m["big"] or "").strip()
        first, last, ahead = m["a"], m["b"], before(m)
        sign, early, end = m["sign"], m["early"], m.end()
        if early and not last:
            unit = unit or early
        if last and not early and not unit and (first[0] == "0" or last[0] == "0") and len(last) > 1:
            return f"{say(first)} {say(last)}"
        # "21 A" is a house, "5 a" and "10 s" next to a letter are no units.
        if (
            unit in ("A", "V", "L", "H", "K", "T", "KG", "M")
            and (is_label(ahead) or ADDRESS.search(ahead))
            and not (big or (unit == "KG" and text[m.end() - 3].isdigit()))
        ) or (unit == "C" and not sign and not re.match(" (?:juures|sooja|külma)", after(m))):
            end, unit = m.start("unit" if m["unit"] else "early"), None
            end = len(text[:end].rstrip())
        if big in ("k", "K", "M", "mil") and not (unit or m["pre"] or m["big"][0] != " "):
            big, end = "", m.start("big")
        # "6 A. Tamm" is a name.
        if (
            unit
            and len(unit) == 1
            and unit.isupper()
            and re.match(rf"\. ?[{HIGH}][{LOW}]", after(m))
            and not ahead.strip(" [(")
        ):
            end, unit = m.start("unit"), None
            end = len(text[:end].rstrip())
        # The speed of a tyre: "85H" and "205/55 R16 91V".
        if unit in ("H", "V", "W", "T") and re.search(r"indeks\w*:? $|(?<!\w)Z?R1\d,? $", ahead):
            end, unit = m.end("a"), None
        if re.search(r"[xX]$", ahead) or (big == "K" and is_label(ahead)):
            big, end, unit = "", m.end("b") if last else m.end("a"), None
        money = m["pre"].strip() if m["pre"] else ""
        forms = MONEY[money] if money else {**UNITS, **MONEY}[unit] if unit else None
        if money and unit:
            return None
        number = last or first
        whole, decimals = value(number)
        written, after_end = tail(text, end)
        one = whole == 1 and not decimals and not big and not last
        if last and value(first) == value(last):
            one = False
        year = re.fullmatch(YEAR, number) is not None and not forms and not big
        rest = text[after_end : after_end + 60]
        per = re.compile(rf"\s?/\s?({longest_first(PER)})(?![^\W_]|[²³])").match(text, after_end) if forms else None
        if written:
            case = written
        elif forms:
            asked = governor(ahead)
            case = (
                "gen"
                if (not per and (asks_genitive(rest) or GOODS.match(rest)) and not re.match(r" pärast", rest))
                or asked == "gen"
                else asked or ("part" if one and re.search(r"(?<!\w)[Ss]isalda\w* $", ahead) else "nom")
            )
            if re.match(r" pärast", rest):
                case = "gen"
        else:
            case = counted(text, m.start(), end, one=one, strict=year)
            if year and case == "ela" and not WORD.match(rest):
                case = "nom"
        if m["more"] and not forms:
            case = written or "nom"
        # "Enne 399 €" is an old price, and people keep a number above ten in the nominative after a verb.
        if (
            case == "part"
            and not written
            and (whole > 10 or ((money or unit) in MONEY and ahead.lower().endswith("enne ")))
        ):
            case = "nom"
        if year and case == "gen" and governor(ahead) != "gen" and NAMED_BY_YEAR.match(rest):
            case = "nom"
        words = re.compile(r" (tuhat|(?:miljon|miljard)(it|i)?)(?!\w)").match(text, end) if money and not last else None
        if words:
            noun = bend(forms, "gen" if words[2] == "i" else "part")
            return f"{say(number, 'gen' if words[2] == 'i' else 'nom')} {words[1]} {noun}", words.end()
        plain = "gen" if case in LAST_ONLY and (forms or big) else case
        cents = (
            re.fullmatch(r"\d\d", decimals)
            if forms and (money or unit) in ("€", "$", "£", "EUR", "USD", "eur")
            else None
        )
        if cents and not last and not big:
            said = self._money(whole, int(decimals), forms, case)
        else:
            said = say(number, plain)
            if big:
                said += " " + self._big(BIG[big], case, one=whole == 1 and not decimals, noun=bool(forms))
            if forms:
                noun = "nom" if one and case == "nom" else "part" if case == "nom" else case
                said += " " + bend(forms, "part" if big and case == "nom" else noun)
        if last:
            between = " kuni "
            if early and unit and early != unit:
                return None
            head = say(first, "gen" if case in LAST_ONLY else case)
            if m["minus"]:
                head += between + {"-": "miinus", "+": "pluss"}[m["minus"]]
                between = " "
            house = (
                not forms
                and case == "nom"
                and (
                    ADDRESS.search(ahead)
                    or (
                        not re.search(r"(?i)(?<!\w)(?:suurus|nr|vanus|ül)\w*\.? $", ahead)
                        and re.search(rf"(?<!\w)[{HIGH}][{LOW}]+ $", ahead)
                        and is_label(ahead)
                        and not WORD.match(rest)
                    )
                )
            )
            said = head + (" " if house or (value(first)[0] > whole and not forms) else between) + said
        if sign:
            minus = sign in "-−–" and (not re.search(r"[^\W\d_]\s*$", ahead) or forms or sign == "-")
            if (sign == "–" and re.search(r"\w $", ahead) and text[m.start() + 1 : m.start() + 2] == " ") or (
                sign in "-−" and text[m.start() + 1 : m.start() + 2] == " "
            ):
                said = f"{sign} {said}"
            else:
                said = {"+": "pluss ", "±": "pluss-miinus "}.get(sign, "miinus " if minus else "") + said
        if m["more"] and end == m.end():
            said += " pluss"
        if (unit or big)[-1:] == "." and after_end == end and ENDS_SENTENCE.match(rest):
            said += "."
        if per:
            return f"{said} {PER[per[1]]}", per.end()
        return said, after_end

    @staticmethod
    def _money(whole: int, cents: int, forms: list[str], case: str) -> str:
        plain = "gen" if case in LAST_ONLY else case

        def part(number: int, noun: list[str]) -> str:
            shape = "part" if case == "nom" and number != 1 else case
            return f"{cardinal(number, plain)} {bend(noun, shape)}"

        coin = ["penn", "penni", "penni"] if forms[0] == "nael" else ["sent", "sendi", "senti"]
        parts = [part(whole, forms)] if whole or not cents else []
        return " ja ".join([*parts, part(cents, coin)] if cents else parts)

    @staticmethod
    def _big(name: str, case: str, *, one: bool, noun: bool) -> str:
        forms = [name, "tuhande", "tuhandet"] if name == "tuhat" else [name, name + "i", name + "it"]
        if case == "nom":
            return forms[0] if one or name == "tuhat" else forms[2]
        return bend(forms, "gen" if noun and case in LAST_ONLY else case)

    def _leftovers(self) -> Iterable[Step]:
        """What stands inside of names and codes: "COVID-19", "A4", "4G", "10.2", and units without a number."""
        yield (
            r"(?<=[^\W\d_])[-–]?(\d+(?:[.,]\d+)?)",
            self._named,
        )
        yield r"\d+(?:[.,]\d+)?", self._named
        yield (
            r"(?<=[\d%] )\+(?= )|(?<![\w+])\+(?= ?\d)",
            lambda _: "pluss ",
        )
        free = [
            "km",
            "cm",
            "mm",
            "kg",
            "mg",
            "ml",
            "kWh",
            "kW",
            "m2",
            "m²",
            "m3",
            "m³",
            "GB",
            "MB",
            "tk",
            "min",
            "€",
            "%",
            "km/h",
        ]
        yield (
            rf"(?<![\w./'’])({longest_first(free)})(?:-({ENDINGS}))?(?![\w/²³]|['’´`]\w)",
            self._free,
        )
        yield (
            rf"(?<![\w.])({longest_first(free)})\s?/\s?({longest_first(PER)})(?![\w²³])",
            lambda m: f"{ {**UNITS, **MONEY}[m[1]][0 if m[1] == '€' else 2] } {PER[m[2]]}",
        )

    def _named(self, m: re.Match[str]) -> tuple[str, int]:
        case, end = tail(m.string, m.end())
        if len(m[0].lstrip("-–")) > 5 and m.re.groups and m[1].isdigit():
            return " " + groups(m[1]), end
        return (" " if m[0][0] in "-–" else "") + say(m[1] if m.re.groups else m[0], case or "nom"), end

    @staticmethod
    def _free(m: re.Match[str]) -> Said:
        forms = {**UNITS, **MONEY}[m[1]]
        if m[2]:
            return bend(forms, CASE_OF[m[2]])
        many = re.search(
            r"(?i)(?<!\w)(?:mitu|palju|paar|mõni|pool|tuhat|sada|vähe|kümme|poolteist|miljonit|mitusada) $", before(m)
        )
        return bend(forms, "part" if many else "nom")
