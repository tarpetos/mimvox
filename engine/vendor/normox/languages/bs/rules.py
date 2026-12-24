"""Bosnian: "one", the last "two" to "four" and all ordinals take the form of the noun after them.

Other numbers do not bend. The noun is looked up with all its forms, and where it is not known its ending tells the
form. A preposition picks one of the forms that look the same. A form is three letters: gender (m, f, n), number (s, p)
and case (n, g, d, a, l, i), so "fsg" is "godine".
"""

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


def named(lists: dict[str, list[str]]) -> dict[str, list[str]]:
    """Each short form with the words for one, for two and for five, and the gender."""
    return {short: words.split("|") for words, shorts in lists.items() for short in shorts}


UNITS, MONEY = named(DATA["units"]), named(DATA["money"])
CENTS = {name: words.split("|") for name, words in DATA["cents"].items()}
BIG = {short: name for name, shorts in DATA["big"].items() for short in shorts}
PER, WORDS, ENDERS, ENGLISH, NEAR = DATA["per"], DATA["words"], set(DATA["enders"]), DATA["english"], DATA["near"]
STOP, SKIPPED, ONLY_MANY = set(DATA["stop"]), set(DATA["skipped"]), set(DATA["only_many"])
COLLECTIVE = set(DATA["collective"])
CASES = {word: cases for cases, words in DATA["prepositions"].items() for word in words}
BOUGHT = {word for word in DATA["prepositions"]["a"] if len(word) > 4}
DAYS, MONTHS = DATA["days"], DATA["months"]
# The Bosnian months, then those that Croatian and Serbian texts have.
MONTH_NAMES = [names[0] for names in MONTHS["full"]]
OF_MONTHS = [names[1] for names in MONTHS["full"]]
ONES, TENS, HUNDREDS, NTH, THOUSANDS = (DATA[name] for name in ("ones", "tens", "hundreds", "ordinals", "thousands"))
JOINED, GROUPS = DATA["joined"], DATA["groups"]
ROMAN_NOUNS = {word: gender for gender, words in DATA["roman"].items() for word in words}

ROMAN_STEMS = {re.sub("[aeo]$", "", word) for word in ROMAN_NOUNS}

# The endings of ordinals and of "one" for a form: "prvi razred", "prvog razreda", "prva godina".
ENDINGS = {
    **{f"ms{case}": ending for case, ending in zip("nagdli", ("i", "i", "og", "om", "om", "im"), strict=True)},
    **{f"ns{case}": ending for case, ending in zip("nagdli", ("o", "o", "og", "om", "om", "im"), strict=True)},
    **{f"fs{case}": ending for case, ending in zip("nagdli", ("a", "u", "e", "oj", "oj", "om"), strict=True)},
    **{
        f"{gender}p{case}": ending
        for gender in "mfn"
        for case, ending in zip("gdli", ("ih", "im", "im", "im"), strict=True)
    },
    "mpn": "i",
    "mpa": "e",
    "fpn": "e",
    "fpa": "e",
    "npn": "a",
    "npa": "a",
}
# What the ending of an adjective says. The longest first.
OF_ADJECTIVE = {
    **dict.fromkeys(("oga", "ega", "og", "eg"), "og"),
    **dict.fromkeys(("ome", "omu", "emu", "om", "em"), "om"),
    **dict.fromkeys(("ima", "im"), "im"),
    "oj": "oj",
    "ih": "ih",
}
# Endings of nouns that are not in the lists.
OF_NOUN = {
    **dict.fromkeys(("nje", "lje", "će", "šte", "stvo"), "o"),
    **dict.fromkeys(("anja", "enja", "telja", "ića", "išta", "stva"), "og"),
    **dict.fromkeys(("nju", "lju", "ću", "štu", "stvu"), "om"),
}


def forms() -> dict[str, list[str]]:
    """Every form of the nouns in the lists: "godine" is "fsg", "fpn" and "fpa"."""
    out: dict[str, list[str]] = {}

    def add(form: str, *tags: str) -> None:
        out.setdefault(form, []).extend(tag for tag in tags if tag not in out.get(form, []))

    for gender, nouns in DATA["nouns"].items():
        for entry in nouns:
            one, *rest = entry.split(">")
            if gender == "m":
                of, many, of_many = rest if len(rest) == 3 else [*rest, *(f"{one}i", f"{one}a")][-3:] if rest else (
                    f"{one}a", f"{one}i", f"{one}a"
                )  # fmt: skip
                stem = of[:-1]
                add(one, "msn", "msa")
                add(of, "msg")
                add(f"{stem}u", "msl", "msd")
                add(f"{stem}om", "msi")
                add(f"{stem}em", "msi")
                add(many, "mpn")
                add(f"{many[:-1]}e", "mpa")
                add(of_many, "mpg")
                add(f"{many.removesuffix('i')}ima", "mpd", "mpl", "mpi")
            elif gender == "f":
                stem = one[:-1]
                at, of_many = rest or (f"{stem}i", one)
                add(one, "fsn")
                add(f"{stem}e", "fsg", "fpn", "fpa")
                add(at, "fsl", "fsd")
                add(f"{stem}u", "fsa")
                add(f"{stem}om", "fsi")
                add(of_many, "fpg")
                add(f"{stem}ama", "fpd", "fpl", "fpi")
            elif gender == "n":
                of = rest[0] if rest else f"{one[:-1]}a"
                add(one, "nsn", "nsa")
                add(of, "nsg", "npn", "npa")
                add(f"{of[:-1]}u", "nsl", "nsd")
                add(f"{of[:-1]}om", "nsi")
                add(f"{of[:-1]}em", "nsi")
                add(rest[-1] if rest else of, "npg")
                add(f"{of[:-1]}ima", "npd", "npl", "npi")
            else:
                add(one, "fsn", "fsa")
                add(f"{one}i", "fsg", "fsl", "fsd", "fpn", "fpa", "fpg", "fsi")
                add(f"{one}ima", "fpd", "fpl", "fpi")
    return out


FORMS = forms()


def king_forms() -> dict[str, str]:
    """The names of kings and popes with the ending of the number after them: "Ivana Pavla II." is "Drugog"."""
    out = {}
    for name in DATA["queens"]:
        out |= {name[:-1] + ending: number for ending, number in zip("aeiu", ("a", "e", "oj", "u"), strict=True)}
        out[f"{name[:-1]}om"] = "om"
    for entry in DATA["kings"]:
        name, of = entry.split(">")
        out |= {f"{of[:-1]}u": "og" if of[-1] == "e" else "om", f"{of[:-1]}om": "im", f"{of[:-1]}em": "im"}
        out |= {of: "og", name: "i"}
    return out


KINGS = king_forms()


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    """A word of a list and what may stand between it and the place."""
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])})(?!\w){rest}$")


UPPER = "A-ZČĆŠŽĐ"
LOWER = "a-zčćšžđ"
# A number: "1.200.000", "1 200 000", "1,200,000", "200,000", "12", "7,5", "2.4".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)(?:\.\d+)?|[1-9]\d{0,2}(?:,\d{3})+\.\d\d(?!\d)"
    r"|[1-9]\d{0,2}, ?000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w/])(?<!\d[.,:–—-])(?<![^\W\d_]-)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
# The stop of a short form that ends no sentence.
STOP_SIGN = r"(?:\.(?=\s*[a-zčćšžđ\d(,;:/)+]))?"
UNIT = rf"(?:{longest_first(UNITS)})(?:(?<=[%°‰º˚²³.])|(?![\w²³]|-\w|\.\w))"
SIGNS = f"(?:{longest_first(name for name in MONEY if not name[0].isalpha() or (name.isupper() and len(name) == 3))})"
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=\.)|(?<=[€$£])(?=[{UPPER}][{LOWER}\s])|(?!\w|-[^\W\d_]))"
BIGS = rf"(?:{longest_first(BIG)})(?:(?<=\.)|(?!\w))"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?!\w))?"
OF_MONTH = longest_first([name for names in MONTHS["full"] for name in names[1:]])
MONTH = rf"(?:(?i:{OF_MONTH}|{longest_first(MONTH_NAMES)})|(?i:{longest_first(MONTHS['short'])})\.)(?!\w)"
YEAR = r"(?:1\d|20)\d\d"
YEAR_WORD = r"(?:\s?(?:((?i:godin(?:ama|om|[aeiu])))(?!\w)|(?:god\.?|g\.|g)(?!\w)))"
DAY = rf"(?:{longest_first(DAYS)})"
FULL_DAY = f"(?:{longest_first(form for forms in DAYS.values() for form in forms)}|srijedu|subotu|nedjelju"
FULL_DAY += "|sredu|ponedeljak|ponedeljka|nedelj[aeu])"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"([0-5]\d)"
O_CLOCK = rf"(?:\s?(?:(sati|sata|sat|časova|časa|čas)|h|hrs)(?!\w){STOP_SIGN})"
WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
# Other numbers of a row up to the noun: "2., 3. i 4. razred", "16. do 18. maja".
ROW = re.compile(r"(?:\s?[-–—,/]\s?|,?\s(?:i|ili|do|te)\s)(?:od\s|do\s)?\d+(?:[.,]\d+)*\.?")
SCORE = near("score", r"[^.!?\n]{0,40}")
CODE = near("code", r"[^\w\n]{0,3}(?:(?:je|za|na|broj|br|mi|glasi)\b[^\w\n]{0,3}){0,3}")
CALL = near("call", r" (?:na |broj |na broj )?(?:\d{3}(?:,| i| ili) )*")
RATED = near("rated", r"[^.!?\n]{0,20}")
RATIO = near("ratio", r"[^.!?\n]{0,20}")
RACE = near("race", r"[^.!?\n]{0,30}")
VERSION = near("version", r"[ :]{0,2}")
SCREEN = near("screen", r"[^.!?\n]{0,40}")
SCREEN_AFTER = re.compile(rf"\W{{0,3}}(?:{longest_first(NEAR['screen'])})(?!\w)")
ON_DAY = re.compile(
    rf"(?i)(?<!\w)(?:dana|dan|datum\w*|{FULL_DAY}|{DAY}\.?|rođen\w?|do|od|između|i|za|zaključno sa?|ujutro)"
    r"[ :,(]*$"
)
# Words of a day: "do 1.5" is no date without one.
SURE_DAY = re.compile(rf"(?i)(?<!\w)(?:dana|datum\w*|{FULL_DAY}|{DAY}\.?|rođen\w?)[ :,(]*$")
# Words of a time in front of "oko 22.58".
TIMED = near("timed", r"[^.!?\n\d]{0,40}")
OTHER_CLOCK = r"\d\d?[.:](?:00|1[3-9]|[2-5]\d) ?(?:h|sati|sata)?"
AFTER_CLOCK = re.compile(OTHER_CLOCK + r"(?: do | i | ?[-–] ?)$")
HALF_TIME = re.compile(
    r"(?i)(?<!\w)(?:(?:poluvr\w+|na odmor\w*|četvrtin\w+)[^.!?\n\d]{0,20}|(?:rezultat|set)\w*[^.!?\n]{0,25}"
    r"|(?:vod[ie]|pobij?edi|slavi|izgubi)\w* sa? )$"
)
AGES = re.compile(r"(?i)(?<!\w)(?:uzrast|dob|od|dje[ct]|de[ct]|beb|raspon|ocjen|skal)\w*[^.!?\n]{0,15}$")
ENGINES = r"(?i:tdi|hdi|cdi|cdti|tsi|tfsi|tdci|dci|crdi|jtdm?|mpi|fsi|gti|gtd|d4d|dizel|benzin)"
BEFORE_CHRIST = r"(?:prije|pre|pr\.|p\.) ?(?:n\.|nove|Krista|Kr\.|Hrista)"
SINCE = re.compile(r"(?i)(?<!\w)(?:od|do)[ :]*$")
BETWEEN = re.compile(r"(?i)(?<!\w)između $")
AT = re.compile(
    r"(?i)(?<!\w)(?:u|od|do|oko|poslije|posle|nakon|prije|pre|iza|početak|početkom u|pokazuje|sat je|je|,) $"
)
BIBLE = re.compile(
    rf"(?<!\w)(?:{longest_first(NEAR['bible'])}|[KQ]ur.?an\w{{0,2}}|[Ss]ur[aeiu]|(?:El-)?Bekar[aeiu])"
    r"(?: [A-Z][\w-]+)?,? \(?(?:[\d:,;\s–.-]*[;,] ?)?$"
)
# "Pao je na 1.5." has a decimal, "s početkom u 10.35" a time and "marina 3e" a class of a school.
FIGURE = near("figure", r"(?:[^.!?\n]|(?<=\d)\.(?=\d)){0,40}(?<!\w)(?:na|s|sa|je|iznosi|oko|do|od) ")
STARTS = near("starts", r"(?:[^\w\n]|\d\d?\.){0,8}(?:(?:je|će|ćemo|misa|emisija) )?(?:u|od) ")
CLUB = re.compile(rf"(?<!\w)(?:{longest_first(NEAR['club'])})(?!\w)")
BAKE = near("bake", r"[^!?\n]{0,30}")
DOSE = near("dose", r"[^.!?\n]{0,40}(?:\.[^.!?\n]{0,20})?")
SEAT = near("seat", r" ")
SCHOOL = re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR['school'])}|[1-8][a-d])(?!\w)")
FOOTNOTE = r"(?:\[\d{1,3}\])+"
AGED = re.compile(
    r"(?i)(?<!\w)(?:dob\w?|mlađ\w*|starij\w*|imam|ima|star\w?|godište|sin|kći|kćer"
    r"|kredit|ugovor|jamstvo|garancij\w|momak|djevojk\w|devojk\w|"
    r"beba|dečko|cura|muškarac|žena|m|ž)(?!\w)[^.!?\n]{0,8}$"
)
# "Epizoda 5 sezone 2" and "članak 5" count from the noun before.
YEAR_ENDINGS = {"a": "a", "e": "e", "i": "oj", "u": "u", "om": "om", "ama": "im"}
# The ending of a year after a word: "u 2014.", "od 2014.", "za 2014.".
YEAR_CASES = {"g": "e", "l": "oj", "a": "u", "d": "oj", "i": "om"}
IN_YEAR = re.compile(
    r"(?i)(?<!\w)(?:u|o|od|do|iz|za|prije|nakon|poslije|oko|na|kraja|krajem|početkom|početka|sredinom|polovicom|polovinom"
    r"|tijekom|tokom|pre|posle"
    r"|leto|leta|proleće|leti|izbore|sezona"
    r"|između|još|godine|ljeto|ljeta|jesen|proljeće|davne|daleke|slavne|odnosno"
    r"|zima|zimi|ljeti|sezone|(?:\d{4}\.?(?:,| i| ili| te| do)))[ (]$"
)
# "Brod napravljen 2018, navodno".
MADE = re.compile(
    r"(?i)(?<!\w)(?:(?<!cijena )(?<!cena )(?<!plata )(?:je|su)|(?:napravljen|izgrađen|sagrađen|rođen|osnovan|objavljen"
    r"|snimljen|izda[nt]|otvoren|proizveden|uveden|obnovljen)[aoi]?"
    r"|umr[lo]a?|preminu[ol]a?) $"
)
PRICE = re.compile(
    r"(?i)(?<!\w)(?:ko[sš]ta|cijena|cjena|cena|platio|platila|kirija|plata|dajem|du[zž]an|du[zž]na)"
    r"(?: je| od| samo| oko| mi| ti| za| do| \d+)*:? $"
)
WAR = {"rata": "og", "ratu": "om", "ratom": "im"}
BARE_ENGLISH = set(NEAR["english"])
CROATIAN = set(DATA["common"])
PARTS = {2: "polovin", 3: "trećin", 4: "četvrtin"}
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8)}
SUMS = DATA["sums"]
SITES = r"hr|ba|rs|com|net|org|info|eu|io|edu|gov|tv|me|pdf|docx?|xlsx?|jpg|png|mp[34]|zip"
# What an ordinal has after its hyphen, and how the whole word ends.
WRITTEN = {written: end for end, forms in DATA["written"].items() for written in forms}
COMPOUND = "|".join(DATA["compound"])
SINGLE_HEAD = re.compile(r"(?:^|\n)[\s\-–•*|(]*$")

SIZES = {
    *("visina", "širina", "dužina", "duljina", "dubina", "debljina", "težina", "brzina", "nosivost", "snaga"),
    *("temperatura", "cijena", "plaća", "plata", "količina", "potrošnja", "kazna", "ocjena", "kapacitet", "iznos"),
}
# What long numbers belong to, and where a time or a day stands: "uto 8.15", "s 13h na 14.30", "rok je do 15.".
NUMBERED = re.compile(
    r"(?i)(?<!\w)(?:ugovor|račun|narudžb|kartic|polic|predmet|faktur|pošiljk)\w*:? (?:(?:br\.?|broj):? ?)?$"
)
OTHER_DAY = re.compile(r"(?i)(?<!\w)(?:pon|uto?|sri|[čc]et|sub|ned)(?!\w)")
AFTER_DAY = re.compile(rf"(?i)(?<!\w)(?:{FULL_DAY}|{DAY}\.?):? $")
MOVED = re.compile(
    r"(?i)(?<!\w)(?:sa?|od) (?:(?:[7-9]|1\d|2[0-4])\.\d\d|\d\d?:\d\d|\d\d?(?:[:.]\d\d)?\s?h) (?:na|do) $"
)
DEADLINE = re.compile(
    r"(?i)(?<!\w)(?:rok(?:a|u|ovi)?(?!\w)|plati|plaća|uplat|prijav|preda|vrati|dostav|najkasnije|javi|poša?lj|posla)"
    r"[^.!?\n]{0,40}(?<!\w)(?<!\d )do $"
)
MATCH = re.compile(
    r"(?i)(?<!\w)(?:poraz|pob?j?ed|utakmic|lig[aeiou]|nogomet|fudbal|košark|rukomet|gol(?:a|ov)|remi|gost(?:i|uj)|susret|prvenstv)"
)
AGED_ROW = re.compile(r"(?i)(?<!\w)(?:dj?e[ct]|beb|dob|uzrast|godin)\w*[^.!?\n]{0,15}$")
TEAMS = re.compile(rf"(?:^|[\n:,;(] ?)[{UPPER}][\w.]+(?: [{UPPER}]\w+)? ?[-–] ?[{UPPER}][\w.]+(?: [{UPPER}]\w+)? $")


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 80]


def ends(text: str) -> bool:
    """Whether a sentence ends in front of this text."""
    return bool(re.match(rf"(?:{FOOTNOTE})?[\"”“»)']*(?:\s*$|\s*\n|\s+[\"„“»]*[{UPPER}])", text))


def head(text: str) -> tuple[str, list[str]] | None:
    """The word after a number that tells its form, past foreign names and other numbers, and its forms if known."""
    while row := ROW.match(text):
        text = text[row.end() :]
    # "Bosansko- oslobodilačke".
    text = re.sub(r"^(\W*)[^\W\d_]+- (?=\w)", r"\1", text)
    words = re.match(rf"(?:\.?\s?[„“\"'(]?{WORD})*", text)
    found = re.findall(WORD, words[0])[:5] if words else []
    for n, word in enumerate(found):
        low = word.lower()
        if low in STOP and low not in FORMS:
            return None
        if low in FORMS:
            return low, FORMS[low]
        more = found[n + 1 : n + 4]
        if word[0].isupper() and (word.isupper() or not re.search("(?:[aeiou]|og|oj|ih|im)$", word)) and more:
            continue
        if word[0].isupper() and any(other.lower() in FORMS for other in more) and not low.endswith(
            ("ski", "ska", "sko", "ske", "sku", "og", "om", "oj", "im", "ih", "ni", "na", "ne", "no", "nu")
        ):  # fmt: skip
            continue
        return low, []
    return None


def asked(text: str) -> str:
    """The cases that the word before a number asks for, the likeliest first."""
    words = re.findall(r"[^\W\d_]+|[^\w\s]", text[-40:])
    while words and (words[-1].lower() in SKIPPED or words[-1] in "„“\"'("):
        words.pop()
    if not words:
        return ""
    # "Platio je 21 KM".
    if len(words) > 1 and words[-1] in {"je", "sam", "smo", "su", "mi", "ti"} and words[-2].lower() in BOUGHT:
        return "a"
    # "Popiti 1 tabletu", "uzmite 1 kašiku".
    return CASES.get(words[-1].lower()) or ("a" if re.search("[ai]ti$|[ij]te$", words[-1]) else "")


def pick(tags: list[str], cases: str, number: str = "s") -> str:
    """The form that fits the preposition, or the first one: the nominative."""
    fitting = [tag for tag in tags if tag[1] == number]
    return next((tag for case in [*cases, "n"] for tag in fitting if tag[2] == case), fitting[0] if fitting else "")


def ending(text_before: str, text_after: str, default: str = "i") -> str:
    """The ending of an ordinal by the noun after it, or by the adjective or the preposition before it."""
    cases = asked(text_before)
    found = head(text_after)
    if found:
        word, tags = found
        if tag := pick(tags, cases) or pick(tags, cases, "p"):
            return ENDINGS[tag]
        for end, said in OF_ADJECTIVE.items():
            if word.endswith(end) and len(word) > len(end) + 1:
                return said
        for end, said in OF_NOUN.items():
            if word.endswith(end):
                return said
        is_last = not re.match(rf"\W*{re.escape(word)} [{LOWER}]{{4}}", text_after.lower())
        if word[-1] == "u":
            return "om" if "l" in cases and is_last and not re.search("(?:[ij]|ic|n|k|v|b|g)u$", word) else "u"
        if word[-1] == "a":
            return "og" if cases[:1] == "g" else "a"
        if word[-1] == "i":
            return "oj" if "l" in cases and is_last else "i"
        return word[-1] if word[-1] in "eo" else "i"
    if re.search(
        r"(?i)(?<!\w)(?:bila|završila|stigla|ostala|postala|plasirala|ona)(?: (?:je|se|sam|si|kao|tek))* $", text_before
    ):
        return "a"
    adjective = re.search(rf"([{LOWER}]{{2,}}(oj|og|om|im|ih)) $", text_before)
    if adjective and adjective[1] not in STOP and adjective[1] not in CASES:
        return adjective[2]
    return {"l": "om", "g": "og", "i": "im", "d": "om"}.get(cases[:1], default)


def is_one(number: int) -> bool:
    return number % 10 == 1 and number % 100 != 11


def is_few(number: int) -> bool:
    return number % 10 in {2, 3, 4} and number % 100 not in {12, 13, 14}


def is_counted(text: str) -> bool:
    """Whether a number has things to count after it: "od 7.30 bodova", but not "od 11.30 igrati"."""
    if re.match(r"\s(?:posto|odsto|puta|više|manje|do\s\d|na\s\d)", text):
        return True
    found = head(text)
    if not found:
        return False
    return any(tag[1:] == "pg" for tag in found[1]) if found[1] else bool(re.search("(?:a|[^tć]i)$", found[0]))


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def parse(written: str) -> tuple[int, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3}){2,}|,\d00|(?:,\d{3})+(?=\.\d\d$))(?:\.\d+)?", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(",", ".").partition(".")
    return int(whole), decimals


def english(number: int) -> str:
    if number < 20:
        return ENGLISH["ones"][number]
    if number < 100:
        return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    if 1100 < number < 2100 and number % 100 > 9:
        return f"{english(number // 100)} {english(number % 100)}"
    name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
    return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")


def is_english(m: re.Match[str]) -> bool:
    """Whether a number stands among English words: Latin names alone do not count."""
    ahead, follows = re.split(r"[.!?]\s|\n", before(m))[-1], re.split(r"[.!?]\s|\n", after(m))[0]
    around = f"{ahead} {follows}".lower()
    words = re.findall(r"[^\W\d_']+", around)
    if re.search("[čćšžđ]", around) or any(word in CROATIAN for word in words):
        return False
    return sum(word in BARE_ENGLISH for word in words) > 1


def like(written: str, said: str) -> str:
    return said[:1].upper() + said[1:] if written[:1].isupper() else said


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._notes()
        yield from self._names()
        yield from self._phones()
        yield from self._law()
        yield from self._dates()
        yield from self._sums()
        yield from self._times()
        yield from self._endings()
        yield from self._money()
        yield from self._shares()
        yield from self._codes()
        yield from self._ordinals()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "br. 5" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            gap = text[out[-1].end : place.start] if out and out[-1].said and place.said else "."
            short = gap == " " and text[out[-1].end - 1] == "." and out[-1].said[-1] != "."
            if not gap or short:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + place.said)
            else:
                out.append(place)
        return out

    # ---- places ----

    def _notes(self) -> Iterable[Step]:
        """Signs and short forms of notes, tables and adverts that later steps would take for something else."""
        yield r"(?<!\w)([xX])(86|64)(?![\w%]|[.,]\d)", lambda m: f"{m[1]} {self._say(m[2])}"
        yield (
            (
                r"(?<![\w.,/-])(?<!\d )(?!(?:\d{4}[ -])?(?:19|20)\d\d[ -](?:19|20)\d\d)"
                r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w/-]|[.,]\d)"
            ),
            lambda m: self._groups(m[0]),
        )
        # "Ugovor br. 20231145".
        yield (
            START + r"\d{6,}" + END,
            lambda m: (
                self._groups(m[0])
                if NUMBERED.search(before(m)) and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                else None
            ),
        )
        # "2,2,6,6-tetrametil".
        yield (
            START + rf"(\d\d?(?:,\d\d?){{2,}})-(?=[{LOWER}]{{4}})",
            lambda m: ", ".join(map(self._say, m[1].split(","))) + "-",
        )
        # The dash of a list: "-20. aprila".
        yield rf"(?m)^[-–—](?=\d\d?\.?\s?{MONTH})", lambda m: m[0]
        yield START + r"(\d+)in(?!\w)", lambda m: f"{self._say(m[1])} inča"
        yield (
            r"(?i)(?<!\w)(?:(?<=novi )|(?<=stari )|(?<=moj )|(?<=tvoj )|(?<=njen )|(?<=krivi ))br(?![\w.])",
            lambda _: "broj",
        )
        # "Grad ima 15.000 st.", "250 st. na četvorni kilometar".
        yield (
            START + rf"({N})\s?st\.(?!\w)(?=(\s?(?:na|po|/)\s?(?:četvorn|kvadratn|km))?)",
            lambda m: f"{self._number(m[1])} stanovnika{self._stop(m, '.')}" if m[2] or parse(m[1])[0] > 2100 else None,
        )
        yield (
            r"(?<![\w.])(I{1,3}|IV|VI{0,3}|IX)(?:\.?-|\.\s?)([a-h])(?=\s(razred\w*))",
            lambda m: f"{self._nth(from_roman(m[1]), ending(before(m), f' {m[3]}'))} {m[2]}",
        )
        # "Pet" is also five: "pet 17h trening", "pon 8:30 škola, pet do 12 h posao".
        yield (
            r"(?i)(?<![\w.-])(?<!\w [-–—−] )pet(?=:?\s(od\s|do\s)?\d\d?(?:[:.]\d\d|\s?h)(?!\w))",
            lambda m: (
                self._day(m[0])
                if OTHER_DAY.search(before(m) + "|" + after(m))
                or (not m[1] and re.search(r"(?:^|[,;(\n]\s?)$", before(m)))
                else None
            ),
        )
        # "Uto 8.15 servis", "s 13h na 14.30".
        yield (
            START + rf"{HOUR}\.([0-5][05])(?![\w%]|[.,:/-]\d|\.\s?\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})|{O_CLOCK}"
            r"|\s?[-–—]\s?\d|\s(?:do|i)\s\d)",
            lambda m: (
                self._clock(m[1], m[2])
                if (AFTER_DAY.search(before(m)) and m[2] not in {"05", "10"})
                or MOVED.search(before(m))
                or (
                    re.search(r"(?i)(?<!\w)(?:od|do|s|sa) $", before(m))
                    and int(m[1]) > 6
                    and m[2] in {"00", "15", "30", "45"}
                    and not is_counted(after(m))
                )
                else None
            ),
        )
        # "Vidimo se 27.12 u 18h", "31.12: zatvoreno".
        yield (
            START + r"(\d\d?)\.(0?[1-9]|1[0-2])(?=(,?\su\s\d\d?(?:\s?h|[:.]\d\d|\ssati)(?!\w))|:\s)",
            lambda m: self._date(m, m[1], m[2]) if m[3] or SINGLE_HEAD.search(before(m)) else None,
        )
        # "Platiti do 25.", "rok je do 15. Hvala".
        yield (
            START + rf"(\d\d?)\.(?=\s*$|\s*\n|\s+(?!{MONTH})[{UPPER}])",
            lambda m: f"{self._nth(m[1], 'og')}." if DEADLINE.search(before(m)) and is_date(m[1], "1") else None,
        )
        # Results: "poraz u 3. kolu kod Brightona (0-2)", "Dinamo - Hajduk 0-2".
        yield (
            r"(?:(?<=\()|(?<=[^\W\d_] ))(\d\d?)[-–](\d\d?)(?=(\))|\s*$|\s*\n|[,;.!](?!\d))",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if (
                    m[3]
                    and (m[1] == "0" or MATCH.search(before(m) + "|" + after(m)))
                    and not AGED_ROW.search(before(m))
                )
                or (not m[3] and TEAMS.search(before(m)))
                else None
            ),
        )
        # "2x2 karte": the noun bends the last number.
        yield (
            rf"(?<=\d[xX×])(\d+)(?=\s[{LOWER}]{{4}})",
            lambda m: self._say(m[1], self._tag(int(m[1]), "", after(m))),
        )

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                r"|(?<![\w.@-])[\w-]+(?:\.[\w-]+)*\.[a-z]{2,3}/[\w-]\S*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)"
                r"|(?<!\w)(?:https?|od:http)\S+|(?<!\w)com/\S+|<3+(?!\d)"
            ),
            lambda m: m[0],
        )
        yield (
            r"(?<![\w/:.,-])0?0(?::00)?\s?[-–]\s?24(?::00)?\s?(?:h|sata?)?(?![\w/:]|[.,]\d)",
            lambda _: "od nula do dvadeset četiri sata",
        )
        # The marks of notes: "1860.[4]".
        yield rf"(?<=[\w.,;:!?)”“\"%]){FOOTNOTE}(?![\w(])", lambda _: ""
        # Graphics cards, engines and flats.
        yield (
            r"(?<=\w )(\d\d)([1-9]0)(?!\w|[.,]\d)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?i)(?<!\w)(?:RTX|GTX|RX|GeForce|STRIX|Radeon) $", before(m))
                else None
            ),
        )
        yield START + rf"(\d)[.,](\d)(?= ?{ENGINES}(?!\w))", lambda m: f"{self._say(m[1])} {self._say(m[2])}"
        yield START + r"(\d)\.0(?= stan)", lambda m: f"{self._say(m[1])} nula"
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "dvadeset četiri sedam"
        # "May 07, 2021" on a Bosnian page.
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['months'])}) (\d\d?),? ({YEAR})(?![\w])",
            lambda m: (
                f"{m[1]} {english(int(m[2]))}, {english(int(m[3]))}"
                if is_english(m)
                else self._date(m, m[2], str(ENGLISH["months"].index(m[1]) + 1), m[3], named_month=True)
            ),
        )
        yield (
            r"(?<![\w.,:/-])\d{1,6}(?:(?:st|nd|rd|th)(?!\w))?(?![\w%]|[.,:/]\d|-\w)",
            lambda m: (english(int(m[0])) if m[0].isdigit() else m[0]) if m[0][0] != "0" and is_english(m) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<!\w)(HR|BA|DE|AT|SI|RS)(\d\d(?: ?\d{4}){3,7}(?: ?\d{1,3})?)(?!\w)",
            lambda m: f"{m[1]} {', '.join(map(self._spell, re.findall(r'\d{1,4}', m[2])))}",
        )
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "zvjezdica", "#": "taraba"}.get(part) or self._spell(part)
                for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield (
            (
                r"(?<![\w.,/+-])(?:\+|00(?=[1-9]))\s?(385|387|381|386|[1-9]\d{0,2})[ /-]*"
                r"((?:\(\d+\))?[ /-]*\d[\d /-]{5,13}\d)(?!\w)"
            ),
            lambda m: (
                f"plus {self._spell(m[1])}, "
                + self._groups(re.sub(r"^(9\d)(\d{6,7})$", r"\1 \2", m[2]) if m[1] == "385" else m[2])
            ),
        )
        yield (
            (
                r"(?<![\w.,/:-])(?<!\d )\(?0(?:[1-7]\d|9[0125789]|800)\)?[ /-]{1,3}\d{2,4}"
                r"(?:[ /-]?\d{2,4}){1,2}(?!\w|[.,/-]\d)"
                r"|(?<![\w.,/:-])0(?:9[125789]|[1-7]\d)\d{6,7}(?!\w|[.,/-]\d)"
            ),
            lambda m: self._groups(re.sub(r"^(0\d\d)(\d{6,7})$", r"\1 \2", m[0])),
        )
        yield (
            START + r"\d+(?:[ /-]\d+){0,6}(?!\w|[.,:]\d)",
            lambda m: (
                self._groups(m[0])
                if len(re.sub(r"\D", "", m[0])) > 3
                and CODE.search(before(m))
                and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{MONTH}|{YEAR_WORD})", after(m))
                and not re.fullmatch(rf"\d+/{YEAR}|{YEAR}[-/]\d{{2,4}}", m[0])
                and not (re.fullmatch(YEAR, m[0]) and after(m)[:1] == ".")
                else None
            ),
        )
        # 122 is the police, 123 the fire service, 124 the ambulance; in Serbia 192 to 194.
        yield (
            r"(?<!\w)(?:112|911|999|12[1-4]|19[2-4])(?!\w|[.,]\d)",
            lambda m: self._spell(m[0]) if CALL.search(before(m)) else None,
        )
        yield r"(?<=ISBN)(\W{0,2}(?:1[03]:? )?)(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        # "Oko 30. 000 metara".
        yield START + r"([1-9]\d{0,2})\. (000)(?![\w%]|[.,/ -]\d)", lambda m: self._number(m[1] + m[2])
        yield START + r"\d{4}(?: \d{4}){3}" + END, lambda m: self._groups(m[0])
        yield START + r"\d{3}[- ]\d{3}[- ]\d{3,4}" + END, self._long_phone
        yield r"(?<!\w)\(\d{3}\) ?\d{3}-\d{4}" + END, lambda m: self._groups(m[0])
        # Numbers of catalogues: "HE 0435-1223" is no range, nor is "93955-7100".
        yield (
            r"(?:(?<=[A-Z]{2} )|(?<=br\. ))(\d{2,6})([-+])(\d{2,6})" + END,
            lambda m: (
                f"{self._number(m[1])}{' plus ' if m[2] == '+' else ', '}{self._number(m[3])}"
                if "0" in {m[1][0], m[3][0]}
                or (len(m[1]) != len(m[3]) and before(m)[-1:] == " " and before(m)[-2:-1] == ".")
                or (int(m[1]) > int(m[3]) and len(m[1]) > 3)
                else None
            ),
        )
        yield (
            START + r"(\d{4,6})-(\d{3,6})" + END,
            lambda m: f"{self._groups(m[1])}, {self._groups(m[2])}" if int(m[1]) > int(m[2]) else None,
        )

    def _law(self) -> Iterable[Step]:
        """A law: "članka 5. stavka 2." is "petog", "drugog"; a short "čl." takes the case of what is before it."""
        full = longest_first(form for names in DATA["law"].values() for name in names for form in name.split(">"))
        short = longest_first(DATA["law_short"])
        one = rf"(?:(?i:{full})|(?:{short})\.)\s?\d+[a-z]?(?!\d|[.,]\d)\.?"
        first = rf"(?:(?i:{full})|(?i:čl)\.|(?<!\d\.\s)(?<!\d\.)(?<!\d\s)st\.)\s?\d+[a-z]?(?!\d|[.,]\d)\.?"
        yield (
            rf"(?<![\w.]){first}(?:,?\s?(?:i\s)?{one})*(?:(?:,\s|\si\s|\sili\s|\sdo\s|{DASH})\d+\.)*",
            self._law_places,
        )

    def _dates(self) -> Iterable[Step]:
        year = rf"(?:\.?,?\s?({YEAR})(?:(\.)(?!\d))?(?!(?!g(?:\.|od))[\w%]|[.,/:-]\d){YEAR_WORD}?)?"
        # "Sa 25. na 26. februar".
        yield (
            rf"(?i)(?<!\w)(sa?) (\d\d?)\. na (\d\d?)\.(?=\s(?:{MONTH}|\d\d?\.))",
            lambda m: f"{m[1]} {self._nth(m[2], 'og')} na {self._nth(m[3], 'i')}" if is_date(m[2], "1") else None,
        )
        # "Popila tabletu 05. nakon".
        yield (
            START + rf"(0[1-9])\.(?=\s([{LOWER}]+))",
            lambda m: self._nth(m[1], "og") if m[2] in STOP and m[2] not in FORMS else None,
        )
        yield START + rf"{HOUR}\.{MINUTES}(\.)?(?![\w%]|[.,:/-]\d|\.?\s?\d{{4}}|\.[-–]\w)", self._dotted_clock
        yield (
            rf"(?i)(?<![\w-])({DAY}|{FULL_DAY})\.?{DASH}({DAY}|{FULL_DAY})(?!\w)" + STOP_SIGN,
            lambda m: (
                ("" if SINCE.search(before(m)) else like(m[1], "od "))
                + f"{self._day(m[1], 'g').lower()} do {self._day(m[2], 'g').lower()}"
            ),
        )
        yield (
            rf"(?i)(?<![\w/-])(?:{DAY}|{FULL_DAY})(?:/(?:{DAY}|{FULL_DAY}))+(?![\w/])",
            lambda m: ", ".join(self._day(name, asked(before(m))) for name in m[0].split("/")),
        )
        # "Pet" is also five.
        yield (
            (
                r"(?i)(?<![\w.-])(?:(?<=\bu )|(?<=\bdo )|(?<=\bod ))(pon|uto|sri|čet|sub|ned)(?![\w.])"
                r"|(?<![\w.-])(sub|ned)(?=:?\s(?:\d|zatvoreno|od\s))|(?<=[,;] )(pet)(?=:? \d?\d[:.]\d\d\s?[-–])"
                r"|(?i:(?<=\bu )(pet)(?= \d\d?\.\s?\d\d?\.)|(?<=(?:pon|uto|sri|čet) i )(pet)(?!\w))"
            ),
            lambda m: self._day(m[m.lastindex or 0], asked(before(m))),
        )
        yield (
            (
                rf"(?i)(?<![\w.-])(?!(?:pet|sub|ned|ut)(?![\w.]))({DAY})(?!\w)"
                r"(?:\.(?=\s*[a-zčćšžđ\d(,;:/)])|(?=[,;:]?\s?\d|\s(?:i|u|od|ujutro|navečer|popodne)\s|,|\s*$))"
            ),
            lambda m: self._day(m[1], asked(before(m))),
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?:T(?=\d))?(?![^\W_]|[.:/-]\d)",
            lambda m: self._date(m, m[4], m[3], m[1]),
        )
        # "Reg. 10/24".
        yield (
            START + r"(0?[1-9]|1[0-2])[/.](\d\d)\.?" + END,
            lambda m: (
                f"{self._nth(m[1], 'og')} {self._nth('20' + m[2], 'e')}"
                if re.search(r"(?i)(?<!\w)reg(?:\.|istr\w*)?(?: je)?(?: do)?:? $", before(m))
                else None
            ),
        )
        # "od 1. do 5. 6. 2020.", "1.8. - 15.8.", "1.-5.8.".
        yield (
            START + rf"(\d\d?)\.\s?(?:(\d\d?)\.\s?(?:({YEAR})\.?)?)?({DASH}|\s?/\s?|\sdo\s|\si\s)(\d\d?)\.\s?(\d\d?)"
            rf"(?:\.\s?(?:({YEAR})(\.)?(?!\d)(?:{YEAR_WORD})?)?|(?=\s[{LOWER}]))(?![\w%]|\d)",
            self._date_range,
        )
        yield (
            (
                rf"(?:{START}|(?<=[a-z]{{4}}))(\d\d?)([-/.])\s?(\d\d?)\2\s?({YEAR}|\d\d)(\.)?"
                rf"(?!(?!g(?:od(?:in\w)?)?(?!\w))[^\W_]|[.,:]?\d|-\d){YEAR_WORD}?"
            ),
            lambda m: (
                None
                if len(m[4]) == 2 and (VERSION.search(before(m)) or " " in m[0].strip())
                else self._date(m, m[1], m[3], m[4], m[6], stop=m[5])
            ),
        )
        yield (
            START + rf"(\d\d?)[./]\s?(I{{1,3}}|I?V|VI{{1,3}}|I?X|XI{{1,2}})(?:[./]\s?|\s(?={YEAR}))"
            rf"(?:({YEAR})(\.)?(?!\w){YEAR_WORD}?)?",
            lambda m: (
                self._date(m, m[1], str(from_roman(m[2])), m[3], m[5], stop=m[4])
                if m[3] or ON_DAY.search(before(m))
                else None
            ),
        )
        yield (START + r"(\d\d?)\.\s?(\d\d?)(\.)?(?![^\W_]|[.,:/-]\d|\.\s?\d(?!\d?:))", self._short_date)
        yield (
            START + r"(\d\d?)/(\d\d?)" + END,
            lambda m: (
                self._date(m, m[1], m[2])
                if ON_DAY.search(before(m))
                and not re.search(r"\d/\d{2,4}\.?(?:,| i| te| ili) $", before(m))
                and int(m[2]) > 2
                and m[0] not in {"1/3", "2/3", "1/4", "3/4", "1/8"}
                else None
            ),
        )
        yield (
            START + rf"(0?[1-9]|1[0-2])[/.]({YEAR})(\.)?" + END,
            lambda m: (
                f"{self._nth(m[1], 'og')} {self._nth(m[2], 'e')}{self._stop(m, m[3])}"
                if SINCE.search(before(m))
                else None
            ),
        )
        yield (
            START + rf"(0[1-9]|1[0-2])[/.]({YEAR})(\.)?" + END,
            lambda m: (
                (MONTHS["at"][int(m[1]) - 1] if re.search(r"(?i)(?<!\w)u $", before(m)) else MONTH_NAMES[int(m[1]) - 1])
                + f" {self._nth(m[2], 'e')}{self._stop(m, m[3])}"
                if not SINCE.search(before(m))
                and not re.search(rf"(?i)(?:br(?:oj)?|№|zakon\w*|NN|klasa|odluk\w*)[^{LOWER}]*$", before(m))
                else None
            ),
        )
        yield (
            START
            + rf"(\d\d?) ({longest_first(set(ENGLISH['months']) - {'April', 'August', 'September'})}),? ({YEAR})(?!\w)",
            lambda m: f"{english(int(m[1]))} {m[2]} {english(int(m[3]))}",
        )
        # "jun 14, 2019"
        yield (
            (
                rf"(?i)(?<!\w)({longest_first(MONTH_NAMES[:15])}|{longest_first(MONTHS['short'])}|may)"
                rf"(?: (\d\d?), |-(\d\d?)-)({YEAR})(?!\w)"
            ),
            lambda m: (
                f"{self._nth(m[2] or m[3], 'og')} {self._month_of(m[1])} {self._nth(m[4], 'e')}"
                if is_date(m[2] or m[3], "1") and not is_english(m)
                else None
            ),
        )
        # "13. ovog mjeseca", "10. u mjesecu".
        yield (
            START + r"(\d\d?)\.(?=\s(?:(?:(?:ov|prošl|iduć|sljedeć|tekuć|svak)[oe]ga?|u)\s(?:mjesec[au]|mj\.)"
            r"|[ot]\.\s?mj\.))",
            lambda m: self._nth(m[1], "og") if is_date(m[1], "1") else None,
        )
        # "Jan 2020 - dec 2021".
        yield (
            rf"(?i)(?<![\w-])(?<!\d )(?<!\d\. )({longest_first(MONTHS['bare'])}) ({YEAR})(?![\w%]|[.,/:-]\d)",
            lambda m: None if is_english(m) else f"{self._month(m[1] + '.')} {self._nth(m[2], 'e')}",
        )
        # "14 sij", "02. nov 2015": short months without their stop.
        bare = longest_first(MONTHS["bare"])
        yield (
            START + rf"(\d\d?)\.?\s(?:(?i:({longest_first(MONTHS['short'])}))(?=,?\s{YEAR}(?!\d))"
            rf"|(?i:({bare}))(?=\s*$|\s?[,;|)\n]|\s[-–{UPPER}\d]|\s\w+:))"
            rf"(?:,?\s({YEAR})(\.)?(?![\w%]|[.,/:-]\d))?",
            lambda m: (
                f"{self._nth(m[1], 'og')} {self._month((m[2] or m[3]) + '.')}{self._of(m, m[4], None, m[5])}"
                if is_date(m[1], "1") and not is_english(m) and (m[2] or m[3]).lower() not in MONTH_NAMES
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)\.?(?:({DASH}|/)|(,\s|\s(?:i|ili|do|te|i do)\s))(\d\d?)\.?\s?({MONTH}){year}",
            lambda m: (
                f"{self._nth(m[1], self._day_ending(m, m[5]))}{m[3] or self._joint(m)}"
                f"{self._nth(m[4], self._day_ending(m, m[5]))} {self._month(m[5])}{self._of(m, m[6], m[8], m[7])}"
                if is_date(m[1], "1") and is_date(m[4], "1")
                else None
            ),
        )
        yield (
            START + rf"(\d\d?)(?:\.|-?(?:og|ti|i))?\s?({MONTH}){year}",
            lambda m: (
                f"{self._nth(m[1], self._day_ending(m, m[2]))} {self._month(m[2])}{self._of(m, m[3], m[5], m[4])}"
                if is_date(m[1], "1")
                else None
            ),
        )
        # "oktobra 6."
        yield (
            rf"(?i)(?<!\w)({OF_MONTH}) (\d\d?)(?:\.|(?=,))(?:,?\s?({YEAR})(\.)?(?!\w|[.,]\d))?(?!\s?\d)",
            lambda m: (
                f"{m[1]} {self._nth(m[2], 'og')}{self._of(m, m[3], None, m[4]) or self._stop(m, '.')}"
                if is_date(m[2], "1")
                else None
            ),
        )
        yield (
            (
                rf"(?<![\w-])((?i:{longest_first([*MONTH_NAMES, *MONTHS['loc'], *OF_MONTHS])}))\s?({YEAR})(\.)?"
                rf"(?!(?!g(?:\.|od))[\w%]|\.?g?od|[.,/:-]\d){YEAR_WORD}?"
            ),
            lambda m: f"{m[1]}{self._of(m, m[2], m[4], m[3])}",
        )
        yield (
            START + rf"({YEAR})(\.)?(?:{YEAR_WORD})?({DASH}|/|\s(?:i|do|ili)\s(?:do\s)?)({YEAR}|\d\d)(\.)?"
            rf"(?!\w|[.,/:-]\d){YEAR_WORD}?",
            self._years,
        )
        yield (
            START + r"(\d{1,4})\.?\s?((?i:godin(?:ama|om|[aeiu]))|god\.|g\.|god(?!\.)|(?<=\d\.)g)(?!\w)",
            self._year_with_word,
        )
        yield (
            START + rf"(?:(\d{{1,4}})\.?\s?[-–]\s?)?(\d{{1,4}})\.?(?= {BEFORE_CHRIST})",
            lambda m: (
                (f"{self._nth(m[1], 'e')} do " if m[1] else "") + self._nth(m[2], "e")
                if m[1] or m[0][-1] == "."
                else None
            ),
        )
        yield rf"(?i)(?<!\w)(godin[eua]|god\.) ({YEAR})(\.)?(?![\w%]|[.,/:-]\d)", self._year_after_word
        # "Od 92. do 95. bio je".
        yield r"(?i)(?<=\bod )([5-9]\d)\.? do ([5-9]\d)\.(?!\w)", self._short_years
        # "Generacija '87/'88".
        yield r"(?<!\w)['’‘](\d\d)/['’‘]?(\d\d)(?!\w)", lambda m: f"{self._nth(m[1], 'a')} {self._nth(m[2], 'a')}"
        # "1996. ili 97."
        yield (START + rf"({YEAR})\.?(,? (?:i|ili|odnosno|do|pa) |, )['’]?(\d\d)\.(?!\w|[-–]\w)", self._year_and_short)
        yield START + rf"({YEAR})(\.)?(?![\w%]|[.,/:]\d|\s?[-–—]\s?\d|\.?[-–—]\w)", self._bare_year
        # "Od '91." and "‘71. je".
        yield (
            r"(?<![\w'’‘])['’‘]([3-9]\d)(\.|(?=[\s,;)]))(?![\w'’‘])",
            lambda m: (
                self._nth(m[1], self._year_ending(before(m))) + self._stop(m, m[2])
                if m[2] or IN_YEAR.search(before(m))
                else None
            ),
        )
        # "Dioklecijan (244. - 311.)".
        yield (
            r"(?<=\()(\d{2,4})\.\s?[-–]\s?(\d{2,4})\.(?=\))",
            lambda m: f"{self._nth(m[1], 'e')} do {self._nth(m[2], 'e')}",
        )

    def _times(self) -> Iterable[Step]:
        # "Sloboda – Velež (13.00)".
        yield r"(?<=\()(1\d|2[0-3])\.(00|15|30|45)(?=\))", lambda m: self._clock(m[1], m[2])
        yield (
            r"(?<!\w)([123])\.? (Pt|Kor|Sol|Tim|Iv|Jn)(?= \d)",
            lambda m: f"{('prva', 'druga', 'treća')[int(m[1]) - 1]} {DATA['letters'][m[2]]}",
        )
        yield (
            r"(?:(?<=[\w.] )|(?<=[;,(] ))(\d{1,3})[:,.]\s?(\d{1,3}(?:\s?[-–,.]\s?\d{1,3}(?![:\d]))*)" + END,
            lambda m: (
                self._verses(m[1], m[2])
                if BIBLE.search(before(m))
                # "Marko 10:45 dolazi vlakom" has a time.
                and not (
                    re.search("(?:Ivan|Marko|Luka|Matej|Daniel|Jona) $", before(m))
                    and re.fullmatch("[0-5][05]", m[2])
                    and int(m[1]) < 25
                    and re.match(rf"\s[{LOWER}]", after(m))
                )
                else None
            ),
        )
        yield (
            START + rf"{HOUR}(?:([:.,]){MINUTES}(?!\d))?{O_CLOCK}?(?:{DASH}|\s(?:do|i)\s){HOUR}(?:([:.,]){MINUTES})?"
            rf"(?![\d%]|[.,:/]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})(?<![hH])(?<!sati)(?<!čas)|\s?min){O_CLOCK}?(?!\w)",
            self._time_range,
        )
        yield (
            r"(?<![\w:])(?<!\d[.,-])(\d\d?):([0-5]\d):([0-5]\d)" + END,
            lambda m: (
                (f"{self._some(m[1], 'h')}, " if m[1].strip("0") else "nula sati, " if len(m[1]) == 2 else "")
                + f"{self._some(m[2], 'min')} i {self._some(m[3], 'sek')}"
            ),
        )
        yield (
            START + r"(\d\d?)[:.]([0-5]\d)[.,](\d\d?)" + END,
            lambda m: (
                f"{self._some(m[1], 'min')} i {self._decimal(int(m[2]), m[3], 'fsn')} sekundi"
                if ":" in m[0] or RACE.search(before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._some(m[1], 'min')} i {self._some(m[2], 'sek')}"
                if (int(m[1]) > 24 and re.search(r"(?i)(?<!\w)(?:za|vrijeme|vremenom|traje) $", before(m)))
                or re.search(r"(?:\dk| km|metara|maraton|utrku|krug) za $", before(m))
                else None
            ),
        )
        # "11.4.2023. 20:26" would sound like one number.
        yield r"(?:(?<=\d)|(?<=\d\.)) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield r"(?<=\d:\d\d) (?=\d\d?\.\s?\d\d?\.)", lambda _: ", "
        yield START + rf"{HOUR}\s?[:.,]\s?{MINUTES}{O_CLOCK}", lambda m: self._clock(m[1], m[2], full=True, word=m[3])
        yield (
            rf"(?:{START}|(?<=[a-z]/)){HOUR}:{MINUTES}" + END,
            lambda m: (
                self._clock(m[1], m[2])
                if not RATIO.search(before(m))
                and (re.search(r"(?i)(?<!\w)(?:u|od|do|oko) $", before(m)) or not HALF_TIME.search(before(m)))
                else None
            ),
        )
        # "19.00 Otvaranje".
        yield r"(?m)^(1\d|2[0-3])\.(00|30)(?= [^\W\d_])", lambda m: self._clock(m[1], m[2])
        yield (
            START + rf"{HOUR}\.{MINUTES}(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS})|\s(?:do|i)\s\d)",
            lambda m: (
                self._clock(m[1], m[2])
                if STARTS.search(before(m))
                or (
                    AT.search(before(m))
                    and not re.search(r"(?i)(?<!\w)(?:cij?en\w+|košta\w*)(?: \w+)? $", before(m))
                    and (m[2][1] in "05" or re.search(r"(?i)(?<!\w)u $", before(m)))
                    and not head(after(m))
                    and not VERSION.search(before(m))
                )
                else None
            ),
        )
        # "S početkom u 18,30", and "od 18,30" after "18,00-20,00".
        yield (
            START + rf"{HOUR},([0-5][05])(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._clock(m[1], m[2])
                if STARTS.search(before(m))
                or (AT.search(before(m)) and re.search(r"(?<!\d)\d\d?,[0-5]0\s?[-–]\s?\d\d?,[0-5]0", before(m)))
                else None
            ),
        )

    def _endings(self) -> Iterable[Step]:
        """Numbers with an ending: "10-ak", "90-ih", "22-godišnjak", "5-ero", "7-ica"."""
        yield (
            START + r"([1-8])\.?\s?([a-hA-H])(?=\s(razred\w*))",
            lambda m: f"{self._nth(m[1], ending(before(m), f' {m[3]}'))} {m[2]}",
        )
        yield (
            START + r"([1-8])([a-f])(?![\w/]|[.,]\d)",
            lambda m: (
                f"{self._say(m[1])} {m[2]}"
                if SCHOOL.search(
                    re.split(r"[.!?] ", before(m)[-50:])[-1] + "|" + re.split(r"[.!?\n]", after(m))[0][:50]
                )
                and not re.search(r"(?i)cijen|košta|treba|dugu|da[ojm]|plati|€|eura|\d (?:kg|kom)", before(m)[-50:])
                else None
            ),
        )
        yield START + r"([1-6])\s?-?\s?sob\.", lambda m: f"{self._stem(m[1])}soban"
        yield (
            START + r"(\d+)\.?\s?[-–]?\s?(?:t?i?n?j?ak)(?!\w)",
            lambda m: (
                None
                if int(m[1]) < 10 or int(m[1]) % 5
                else "stotinjak"
                if m[1] == "100"
                else f"{self._say(m[1])}tinjak"
                if m[1].endswith("00")
                else f"{self._say(m[1]).removesuffix('et')}etak"
                if m[1] == "10" or int(m[1]) % 10 == 0
                else f"{self._say(m[1])}ak"
            ),
        )
        yield (
            START + rf"['’]?(\d+)(?:\.?\s?[-–]\s?|(?<=\d)(?=\w\w)|(?<=0)['’])({longest_first(WRITTEN)})(?!\w)",
            # "Uzeti 11 - to je dosta".
            lambda m: (
                None
                if m[2] in {"to", "ti", "ta", "te", "tu", "i", "a", "o", "u"} and re.search(r"\s[-–]\s", m[0])
                else self._nth(m[1], WRITTEN[m[2]])
            ),
        )
        # "70.-godišnjicu".
        yield (
            START + r"(\d+)\.?[-–](?=(godišnjic\w+))",
            lambda m: f"{self._nth(m[1], ending(before(m), f' {m[2]}'))} ",
        )
        yield (
            START + r"([2-9]|10)\s?-?\s?(er[oi]|or[oi]ca|orice|oricu|oje|oro|ica|ice|icu)(?!\w)",
            lambda m: self._group(int(m[1]), m[2]),
        )
        yield START + r"(\d{1,3})\s?-?\s?(?:inu|ina)(?!\w)", lambda m: "stotinu" if m[1] == "100" else None
        yield (
            START + rf"(\d+)\s?[-–]\s?(\d+)(?:\s?[-–]\s?|\s)?((?:{COMPOUND})\w*)",
            lambda m: f"{self._stem(m[1])} do {self._stem(m[2])}{m[3]}",
        )
        yield (
            START + rf"(\d+)(?:\.?\s?[-–]\s?|\s?)((?:{COMPOUND})\w*)(?<!\w\bsati)",
            lambda m: (
                f"{self._stem(m[1])}{m[2]}"
                if m[2].lower() not in FORMS and m[2] != "posto" and not (m[2][-1] == "o" and " " in m[0])
                else None
            ),
        )
        yield START + r"(\d+)\s?%(?:\s?-\s?t?|\s?t)(n\w{1,3})(?!\w)", lambda m: f"{self._stem(m[1])}postot{m[2]}"

    def _money(self) -> Iterable[Step]:
        # "Marina 3e", but "za 3e".
        yield (
            START + r"(\d)[eE](?!\w)",
            lambda m: (
                None
                if re.search(r"(?i)(?<!\w)(?:za|po|od|do|na|samo|košta|cijena|imam|još|plati\w*)[: ]+$", before(m))
                else f"{self._say(m[1])} e"
            ),
        )
        yield (
            START
            + r"(\d+(?:[.,]\d\d?)?)(?:[eE](?=/|(?!\w))(?!-)| e(?=[,.!?]|\s?$)|(?<=\d\d) e(?=\s(?:za|po|mjesečno)\s))",
            lambda m: self._some(m[1], "€", MONEY),
        )
        # "Knjiga košta 25km".
        yield (
            rf"(?<=\w[ :])({N})\s?km(?![\w/²³])",
            lambda m: self._some(m[1], "KM", MONEY, asked(before(m))) if PRICE.search(before(m)) else None,
        )
        big = rf"(?:\s?({BIGS}))?"
        yield (
            rf"(?<![\w.,])([-−])?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?{big}(?:\s?{MONEYS})?{PERS}(?!\d|[.,]\d)",
            lambda m: self._amount(m[3], m[4], m[5], MONEY[m[2]], m, m[6]) if self._is_sign_first(m) else None,
        )
        yield (
            rf"(?:{START}|(?<=(?<!\w)[-−]))({N})(?:\s?{MONEYS})?(?:{DASH}({N}))?{big}\s?({MONEYS}){PERS}{STOP_SIGN}",
            lambda m: self._amount(m[1], m[2], m[3], MONEY[m[4]], m, m[5]),
        )
        yield r"(?<!\w)€(?!\w)", lambda _: "eura"
        yield (
            r"(?<= )mj\.?(?!\w)",
            lambda m: "mjesečno" if re.search(r"(?:\d ?(?:KM|[eE€])|eura|maraka) $", before(m)) else None,
        )
        yield r"(?<![\w$])\$(?![\w$])", lambda _: "dolara"
        yield (
            rf"(?<=[a-z\d])/({longest_first(PER)})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if re.search(r"(?:eura|eur|kuna|kn|KM|marke|maraka|evra|[Cc]ij?ena|\d[eE])$", before(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        """Fractions, scores, ratings and what else has a slash or a colon."""
        # "2/3 sprat".
        yield (
            START + r"(\d\d?)\.?/(\d\d?)\.?(?=\s(kat[au]?|sprat[au]?)(?!\w))",
            lambda m: (
                f"{self._nth(m[1], ending(before(m), f' {m[3]}'))} {m[3]} od {self._say(m[2])}",
                m.end(3),
            ),
        )
        yield (START + r"1/(2|4|8|16)[ -]?(final\w*)", self._final)
        yield (
            START + rf"(?:(\d+)(?: |-(?=1/2)))?([1-9])/([2-9]|10)(?:\s?({UNIT}))?(?![^\W_]|[.,:/-]\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]),
        )
        yield (
            rf"(?<![\w.,/-])(\d+)?\s?([½¼¾⅓⅔⅛])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{1,2}(?:[.,]\d)?)\s?/\s?(5|10|20|100)" + END,
            lambda m: (
                f"{self._number(m[1])} od {self._say(m[2])}"
                if RATED.search(before(m)) or re.search("[.,]", m[1])
                else None
            ),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3})" + END,
            lambda m: (
                f"{self._say(m[1])} sa {self._say(m[2])}"
                if re.search(r"(?:(?i:tlak)\w*|(?<!\w)RR|(?<!\w)TA)[^.!?\n]{0,25}$", before(m))
                else None
            ),
        )
        yield (
            START + rf"(\d+)\s?:\s?({N})" + END,
            lambda m: (
                f"{self._say(m[1])} prema {self._number(m[2])}"
                if (RATIO.search(before(m)) or parse(m[2])[0] > 999) and not re.search(r"\d:0$", m[0])
                else None
            ),
        )
        # "Boeing 737-800".
        yield (
            r"(?<=[A-Za-z] )(\d+)-(\d+)(?![^\W_]|[.,:/-]\d|\s?%)",
            lambda m: (
                f"{self._say(m[1])} {self._say(m[2])}"
                if re.search(r"(?<!\w)(?:Boeing|Airbus|Junkers|Iljušin)[a-z]{0,2} $", before(m))
                else None
            ),
        )
        yield START + r"(\d\d?)/(\d{2,4}) ?(GB|TB)(?!\w)", lambda m: f"{self._say(m[1])}, {self._some(m[2], m[3])}"
        yield START + r"\d+(?:-\d+){2,}" + END, lambda m: ", ".join(map(self._number, m[0].split("-")))
        yield START + r"(\d{1,3})\s?:\s?(\d{1,3})(?:\s?:\s?(\d+))?" + END, self._score
        yield (
            START + r"(\d{1,3})(?:-|–|\s[-–]\s)(\d{1,3})(?![^\W_]|[.,:/-]\d|\.?\s?%)",
            lambda m: (
                self._score(m)
                if (
                    (int(m[1]) >= int(m[2]) or SCORE.search(before(m)) or re.search(r"\d[-:]\d,? ?\($", before(m)))
                    and not re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m))
                    and not re.search(r"(?i)(?<!\w)str\.? ?$", before(m))
                    and not (int(m[1]) < int(m[2]) and head(after(m)))
                )
                or self._is_match(m)
                else None
            ),
        )
        yield (
            START + r"(\d+)/(\d+)\s?([MG](?:bit/s|b/s|bps))(?!\w)",
            lambda m: f"{self._say(m[1])} sa {self._some(m[2], m[3])}",
        )
        # "Do prljavih 0-1", but "djeca 0-3 godine".
        yield (
            START + r"0[-–](\d)(?![^\W_]|[.,:/-]\d|\.?\s?%)",
            lambda m: (
                None
                if head(after(m)) or AGES.search(before(m)) or re.match(rf"\s?(?:{UNIT}|{MONEYS})", after(m))
                else f"nula {self._say(m[1])}"
            ),
        )
        # Numbers of papers: "45/2010" is "kroz".
        yield (
            START + r"\d+(?:/\d+)+\.?" + END,
            lambda m: " kroz ".join(map(self._number, m[0].rstrip(".").split("/"))) + self._stop(m, m[0][-1] == "."),
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "oko "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈])(?<![a-z]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*×/:+]) ?(?=\d+(?:[.,]\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "60x65", "3 x 4 m".
        yield (
            rf"(?<=[\d″])(?:\s?({UNIT}))?\s?[xX×*]\s?(?=\d)",
            lambda m: f" {UNITS[m[1]][2]} puta " if m[1] else " puta ",
        )
        yield (
            START + r"(\d+) ?[xX×](?=\s[a-zčćšžđ(]|[^\w\s]|\s?$)",
            lambda m: "jednom" if m[1] == "1" else f"{self._say(m[1])} puta",
        )
        yield r"(?m)(?:(?<=[^\W\d_] )|(?<=[,;(] )|(?<=\()|^)[x×] ?(?=\d)", lambda _: "puta "
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "više od "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "manje od "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield r"(?<=(?<![^\W_])[A-F])\++(?!\w)", lambda m: " plus" * len(m[0])
        yield r"(?<=kW)/(?=\d)", lambda _: ", "
        yield r"[≥≤]\s?(?=\d)", lambda m: "najmanje " if m[0][0] == "≥" else "najviše "

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, Roman numerals."""
        yield (
            r"(?<!\w)([Gg])r\. (?=[A-H](?!\w))",
            lambda m: m[1] + "rup" + {"l": "i", "g": "e", "a": "u", "d": "i"}.get(asked(before(m))[:1], "a") + " ",
        )
        yield r"(?<=\d )t\. ?(?=[a-zčćšđž]\))", lambda _: "tačka "
        yield r"(?<!\w)([Ss])tr\. ?(?=\d+ ?[-–])", lambda m: like(m[1], "stranice ")
        yield (
            rf"(?<![\w.])((?i:{longest_first(DATA['number_only'])}))(?:\.\s?|(?<=№)\s?|(?<=br) )(?=\d)",
            lambda m: (
                like(
                    m[1],
                    self._of_number(
                        DATA["number_only"][m[1].lower()],
                        # "Zvati na br. 061 222 333".
                        "" if re.match(r"0\d|\d{4}", after(m)) and before(m)[-3:] == "na " else asked(before(m)),
                    ),
                )
                + " "
            ),
        )
        # The number after "broj" may have a stop that ends no sentence: "br. 829. od".
        yield (
            rf"(?<=[Bb]r\. )(\d+)\.(?=\s[{LOWER}])|(?<=[Bb]roj )(\d+)\.(?=\s[{LOWER}])",
            lambda m: self._say(m[1] or m[2]),
        )
        yield (
            (
                r"(?i)(?<=run )(\d+)\s?k(?!\w)|(?<![\w.,])(\d+)\s?k(?=\s(?:utrka|trka|run|zlat|pozlat))"
                r"|(?<![\w.,])(14|18|24)k(?=[^.!?\n]{0,12}(?:zlat|pozlat))"
            ),
            lambda m: f"{self._say(m[1] or m[2] or m[3])} {'kilometara' if m[1] else 'karata'}",
        )
        yield r"(?<![\w&])#\s?(\d+)\.(?=\s)", lambda m: f"broj {self._say(m[1])}."
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "broj "
        # Classes of a school: "VII1", "III-2", "IV a".
        yield (
            r"(?<![\w./-])(I{1,3}|I?V|VI{1,3}|IX)(?:([-/]?)(\d)|[- ]?([a-h]))(?!\w|[.,/-]\d)",
            lambda m: (
                f"{self._say(from_roman(m[1]))} {self._say(m[3]) if m[3] else m[4]}"
                if (m[2] and m[3])
                or re.search(r"(?i)(?:odj?eljenj|razred|učeni[ck])\w*[^.!?\n]{0,40}$", before(m))
                or re.match(r"(?i) (?:razred|odj?eljenj)", after(m))
                else None
            ),
        )
        yield r"(?<=[A-Z]\d\d)\+(?!\w)", lambda _: " plus"
        yield START + r"([2-5])\s?\*(?![\w*])", lambda m: f"{self._say(m[1])} zvjezdic{'a' if m[1] == '5' else 'e'}"
        yield START + r"([345])[gG](?!\w)(?!\s(?:soli|šećer|brašn|na|dnevno))", lambda m: f"{self._say(m[1])} G"
        yield r"(?<!\w)((?i:[ck]oron)[aeu]) 19(?!\d)(?:\.(?=\s[a-zčćšžđ]))?", lambda m: f"{m[1]} devetnaest"
        yield (r"(?<!\w)([Cc][Oo][Vv][Ii][Dd])(?:\s?[-–]\s?|\s)19(?!\d)", lambda m: f"{m[1]} devetnaest")
        yield r"(?<!\w)(\d\d?)(?=to\d)|(?<=\dto)(\d\d?)(?=[A-Z]|(?!\w))", lambda m: f"{english(int(m[1] or m[2]))} "
        yield r"(?m)^(\d\d?)\.(\d\d?)\.?(?=\s[A-ZČĆŠŽĐ])", lambda m: f"{self._say(m[1])} tačka {self._say(m[2])}"
        yield START + r"['’]?(\d{0,3}\d0)['’]?s(?!\w)", lambda m: self._nth(m[1], "e")
        yield START + r"([48])[Kk](?!\w)", lambda m: f"{self._say(m[1])} K"
        yield (
            START + r"(\d+)\s?A(?!\w)",
            lambda m: f"{self._say(m[1])} ampera" if re.search(r"\d ?(?:V|W|kW|Hz)(?:,| i|/)? ?$", before(m)) else None,
        )
        yield (
            START + rf"({N})\s?s(?=\s*$|[,;.)]\s?)",
            lambda m: f"{self._number(m[1], 'fsn')} sekundi" if "," in m[1] else None,
        )
        yield (START + r"(\d+)\s?A(?=\s(?:struj|osigurač|punjač|adapter))", lambda m: f"{self._say(m[1])} ampera")
        yield (
            START
            + rf"(\d+)(?:{DASH}(\d+))?\s?g(?!\w){STOP_SIGN}(?=((?<=\d g\.),\s[{LOWER}]|\s(?:iskustv|staž|starost))?)",
            lambda m: (
                (f"{self._say(m[1], 'fsn')} do " if m[2] else "")
                + self._some(m[2] or m[1], "god", cases=asked(before(m)))
                if m[3] or AGED.search(before(m))
                else None
            ),
        )
        yield START + r"(\d\d?)([A-K])(?!\w)", lambda m: f"{self._say(m[1])} {m[2]}" if SEAT.search(before(m)) else None
        yield (
            START + r"(\d{2,3}) ?st\.?(?!\w)",
            lambda m: f"{self._some(m[1], '°')}{self._stop(m, '.')}" if BAKE.search(before(m)) else None,
        )
        yield START + r"([23])[Dd](?!\w)", lambda m: f"{self._say(m[1])} D"
        yield START + rf"(\d\d)\s?C(?!\w){STOP_SIGN}", lambda m: f"{self._say(m[1])} stepeni Celzijusa"
        # Classes of a school: "7.b", "u 3. a razredu".
        yield (
            START + r"([1-8])\.\s?([a-hA-H])(?=\s(?:razred|i\s\d)|[,.;:!?)]|\s*$|\s[a-z]{3})(?![.]\w)",
            lambda m: f"{self._nth(m[1], ending(before(m), after(m)))} {m[2]}",
        )
        yield (
            r"(?<![\w.,/])([^\W\d_]{1,14})(-?)(\d+)(?:-(\d+))?(?:\.(\d+))?([A-ZČĆŠŽĐ]{1,3}|[a-z])?(?!\w|-[a-zčćšžđ])(?!,\d)",
            self._code,
        )
        # "3.5.1".
        yield (START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None)
        yield (
            START + r"(\d{1,2}\.\d)(?!\w|[.,]\d)",
            lambda m: self._points(m[1]) if m[1].endswith(".0") or VERSION.search(before(m)) else None,
        )
        # "Mjera III.1".
        yield (
            r"(?<![\w.])([IVX]+)\.(\d\d?)(?![\w/]|\.\d)",
            lambda m: (
                f"{self._say(from_roman(m[1]))} tačka {self._say(m[2])}" if roman(from_roman(m[1])) == m[1] else None
            ),
        )
        yield r"(?<![\w.-])([IVX]+)\.? ?(st)\.(?!\w)", self._of_short_noun
        yield (
            r"(?<!\w)(I{1,2})(?=\.? svj\. (rat\w*))\.?",
            lambda m: self._nth(len(m[1]), WAR.get(m[2], "i")).capitalize(),
        )
        yield (rf"(?<![\w.'’-])([IVX]+)(\.?)(?:{DASH}([IVX]+)(\.?))?(?![\w'’&]|-(?!\d)|\.\w)", self._roman)

    def _ordinals(self) -> Iterable[Step]:
        """Ordinals: "5. razred", "u 90. minuti", "od 5. do 8. razreda"."""
        yield (
            START
            + r"(\d{1,4})\.\s?(mj|st|razr?|r|god|sem|vl|pol|spr?)\.(?!\w)|"
            + START
            + r"(\d{1,3})\. ?(min|km)(?!\w)\.?",
            self._of_short_noun,
        )
        yield (
            START + r"(\d{1,4})\.(?=(?:\s?[-–/]\s?\d+\.|,\s\d+\.)|,?\s(?:i|ili|do|te|pa)\s(?:do\s|od\s)?\d+\.)",
            self._row,
        )
        yield (
            START + r"(\d)\.\s?(?=(?:HNL|NL|ŽNL|MNL|HMNL|HRL|HKL)(?!\w))",
            lambda m: self._nth(m[1], {"l": "oj", "a": "u"}.get(asked(before(m))[:1], "e")) + " ",
        )
        yield START + r"(\d{1,4})\.(?!\d)(\s?)(?=[„“\"(]?([^\W\d_]+))", self._ordinal
        yield r"(?<=rata )(\d\d)\.", lambda m: self._nth(m[1], "e") + self._stop(m, ".")
        yield START + r"(\d{1,3})\.(?=[,;:!?)]|\s?$|\s*\n|\s[-–(])", self._last_ordinal

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)\s?(?:[\"”″]|'')(?=\s?-?(\w*))",
            lambda m: (
                f"{self._number(m[1])} inča"
                if (SCREEN.search(before(m)) or SCREEN_AFTER.match(after(m)) or "″" in m[0])
                and not re.search(r"(?:^|[\s(=])(?:[\"”“„″]|,,|'')[^\"”″]*$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d+)\s?[′'’](?=[).,]|\s|$)",
            lambda m: self._some(m[1], "min") if "′" in m[0] or not re.search(r"(?<!\d)['’‘]", before(m)) else None,
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{3} ?[GT]B)",
            lambda m: f"{self._say(m[1])}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            (
                rf"{START}({N})(?:\s?({UNIT}))?{DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS}{STOP_SIGN})?"
                r"(?![^\W_]|[.,:/]\d|-[^\W\d_])"
            ),
            self._range,
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        yield (
            (
                rf"(?:(?<![\w.,/:-])|(?<=[a-zA-Z][/:])|(?<=[{LOWER}][.,])|(?<=(?<!\w)[-−–+])|(?<=\d[xX×]))({N})"
                rf"(?:\s?({BIGS}))?"
                rf"\s?({UNIT}){PERS}{STOP_SIGN}"
            ),
            self._unit,
        )
        yield (
            (
                r"(?<![\w.,/:)-])([-−–+])(?=\d+(?:[.,]\d+)?\s?[°%])"
                r"|(?<![\w.,/:)-])([-−–+])(?!\d\d?[.:]\d\d\s?(?:sati|h)(?!\w))(?=\d+(?:[.,]\d+)?(?:[^\w-]|$))"
            ),
            lambda m: "plus " if (m[1] or m[2]) == "+" else "minus ",
        )
        yield START + rf"({N})\s?/\s?min(?!\w){STOP_SIGN}", lambda m: f"{self._number(m[1])} u minuti"
        yield rf"(?<![\w.,])({N})\s?({BIGS})", self._big
        yield rf"(?:(?<![\w.,])|(?<=[^\W\d_]{{2}})|(?<=[a-zčćšžđ][.,]))({N})(?!\d)", self._plain
        yield (
            rf"(?<=[\w%°])(?:[-–—]|\s[-–—]\s)(?=\d+\s?(?:{UNIT}|{MONEYS}))",
            lambda m: " do " if re.search(r"\d\s?[^\W_]{0,4}[%°]?C?$", before(m)) else None,
        )
        yield r"(?<=\d-\d):(?=\d{4}(?!\d))", lambda _: ", "
        yield r"(?<=\d)[,/](?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " tačka "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._say(m[0])
        yield (
            rf"(?<![\w./-])({longest_first(DATA['alone'])})(?![\w/-])(?:(?<=ak min)\.(?=\s[{LOWER}]))?",
            lambda m: (
                UNITS[m[1]][2 if near[1] is None else 1 if near[1].lower() == "po" else 0]
                if (near := re.search(r"(?i)(?<!\w)(?:(po|za|na)|koliko|nekoliko|par|puno|u|\d+-?ak) $", before(m)))
                else None
            ),
        )
        yield r"(?<=\s)%(?!\w)", lambda _: "posto"

    def _words(self) -> Iterable[Step]:
        yield (
            r"(?<!\w)([Mm])(ax|aks|in)\.?\s(?=(\w+))",
            lambda m: (
                f"{m[1]}{'inimaln' if m[2] == 'in' else 'aksimaln'}{ending(before(m), f' {m[3]}')} "
                if m[3].lower() in FORMS or m[3].lower() in SIZES
                else None
            ),
        )
        # "Amir, Selma i dr."
        yield (
            r"(?<!\w)i dr(?:\.(?! ?\w)|(?![\w.]| \w))",
            lambda m: f"i drugi{self._stop(m, '.')}" if re.search(rf"(?<!\w)[{UPPER}][\w-]+,? $", before(m)) else None,
        )
        # "Sir i dr. Nakon ručka", but "Ana i dr. Marić".
        yield (
            rf"(?<!\w)i dr\.(?=\s([{UPPER}]\w*))",
            lambda m: "i drugo." if m[1].lower() in STOP | CASES.keys() | FORMS.keys() else None,
        )
        yield (rf"(?<![\w.])(sv|bl)\.\s?(?=([{UPPER}]\w+))|(?<![\w.])(Sv|Bl)\.\s?(?=([{UPPER}]\w+))", self._saint)
        yield (
            r"(?<!\w)(tzv)\.?(?=(\s?[„“\"'»]*[^\W\d_]+))",
            lambda m: f"takozvan{ending(before(m), m[2] + after(m)[len(m[2]) :])} ".rstrip(),
        )
        yield (
            r"(?<![\w.])([Bb])[Hh]\. ?(?=([^\W\d_]+))",
            lambda m: like(
                m[1],
                "bosanskohercegovačk"
                # "Savez bh. udruženja" has many of them.
                + (
                    "ih "
                    if re.search(r"(?i)(?<!\w)(?:savez|asocijacij|zajednic|udrug)\w* $", before(m)) and m[2][-1] == "a"
                    else f"{ending(before(m), f' {after(m)}')} "
                ),
            ),
        )
        # "Husein ef. Kavazović" and "Huseina ef. Kavazovića".
        yield (
            r"(?<=\w )ef\.(?= (\w+))",
            lambda m: "efendij" + {"ća": "e", "ću": "i"}.get(m[1][-2:], "a"),
        )
        yield r"(?<!\w)([Uu])l\.\s?(?=\w)", self._street
        # "Tokom II svj. rata".
        yield (
            r"(?<!\w)svj\.(?= (rat\w*))",
            lambda m: f"svjetsk{WAR.get(m[1], 'i')}",
        )
        yield (
            (
                rf"(?<![\w.])([Dd]r|[Mm]r|[Pp]rof|[Mm]ons|[Kk]ard|[Gg])\.(\s?sc\.)?\s?"
                rf"(?=((?:dr\.|mr\.|sc\.|[{UPPER}]\.|\s)*)([{UPPER}]\w+)(?: ([{UPPER}]\w+))?)"
            ),
            self._title,
        )
        yield rf"(?<![\w.])(o|s|fra)\.\s(?=[{UPPER}][{LOWER}]+ ?[{UPPER}]?)", self._father
        yield (
            r"(?<!\w)(d\.\s?o\.\s?o|j\.\s?d\.\s?o\.\s?o|d\.\s?d)\.?-(?=[aeou])",
            lambda m: WORDS[m[1].replace(" ", "") + "."] + "-",
        )
        yield (
            r"(?i)(?<!\w)šk\.\s?(god|g)\.",
            lambda m: f"{'školskoj godini' if asked(before(m))[:1] == 'l' else 'školske godine'}",
        )
        yield (rf"(?i)(?<![\w.@/&'’-])(?<!\bm:)(?:{longest_first(WORDS)})(?![\w@&'’]|[-.]\w)", self._word)

    # ---- numbers in words ----

    def _say(self, digits: str | int, tag: str = "msn") -> str:
        """A count: the last "one" to "four" in the form of a tag, all the rest unbent."""
        number = int(digits)
        if number >= 10**15:
            return self._spell(str(number))
        out: list[str] = []
        for name, size in (("bilion", 10**12), ("milijarda", 10**9), ("milion", 10**6)):
            many, number = divmod(number, size)
            if many:
                forms = (name, "milijarde", "milijardi") if name[-1] == "a" else (name, f"{name}a", f"{name}a")
                words = self._say(many, "fsn" if name[-1] == "a" else "msn")
                one = "milijardu" if name[-1] == "a" else name
                out.append(one if many == 1 else f"{words} {forms[0 if is_one(many) else 1 if is_few(many) else 2]}")
        many, rest = divmod(number, 1000)
        if many == 1:
            out.append(THOUSANDS[3])
        elif many:
            out.append(f"{self._small(many, 'fsn')} {THOUSANDS[0 if is_one(many) else 1 if is_few(many) else 2]}")
        if rest or not out:
            out.append(self._small(rest, tag))
        return " ".join(out)

    def _small(self, number: int, tag: str) -> str:
        hundreds, rest = divmod(number, 100)
        out = [HUNDREDS[hundreds - 1]] if hundreds else []
        if rest > 19:
            out.append(TENS[rest // 10 - 2])
            rest %= 10
        if rest or (not out and not number):
            out.append(self._one(rest, tag))
        return " ".join(out)

    @staticmethod
    def _one(number: int, tag: str) -> str:
        """The words below twenty in the form of a tag: "jednoj", "dvije", "dviju", "trima"."""
        if number == 1:
            return ONES[1] if tag in {"msn", "msa"} else f"jedn{ENDINGS[tag]}"
        if number in {2, 3, 4} and tag[1] == "p" and tag[2] in "gdli":
            if number == 2:
                return ("dvije" if tag[0] == "f" else "dva")[:-1].removesuffix("j") + (
                    {"f": "ju", "m": "aju", "n": "aju"}[tag[0]] if tag[2] == "g" else {"f": "jema"}.get(tag[0], "ama")
                )
            stem = {3: "tri", 4: "četiri"}[number]
            return f"{stem}ju" if tag[2] == "g" else {3: "trima", 4: "četirima"}[number]
        return "dvije" if number == 2 and tag[0] == "f" else ONES[number]

    def _nth(self, digits: str | int, end: str = "i") -> str:
        """An ordinal with an ending: "dvadeset trećeg", "hiljadu devetsto devedesete", "dvijehiljadite"."""
        number = int(digits)
        if number and number % 1000 == 0:
            if number % 10**6 == 0:
                return f"{self._say(number)}ti" if number > 10**6 else f"milionit{end}"
            many = number // 1000
            lead = "" if many == 1 else "dvije" if many == 2 else self._say(many).replace(" ", "")
            return f"{lead}{THOUSANDS[4]}{end}"
        rest = number % 100
        if rest > 20 and rest % 10:
            first, last = self._say(number - rest % 10), rest % 10
        elif 0 < rest < 10 or number == 0:
            first, last = self._say(number - rest) if number > rest else "", rest
        else:
            said = self._say(number)
            return f"{said}{'' if said[-1] == 't' else 't'}{end}"
        soft = {"og": "eg", "om": "em", "o": "e"}.get(end, end) if last == 3 else end
        return f"{first} {NTH[last]}{soft}".strip()

    def _stem(self, digits: str) -> str:
        """A number in front of a word it grows together with: "dvadesetdvogodišnjak", "stopostotni"."""
        number = int(digits)
        rest = number % 100
        if number > 9999 or number == 0:
            return f"{self._say(number)} "
        if number == 1000:
            return "hiljadu"
        if rest and rest < 10:
            return (self._say(number - rest).replace(" ", "") if number > rest else "") + JOINED[rest]
        if rest > 20 and rest % 10:
            return self._say(number - rest % 10).replace(" ", "") + JOINED[rest % 10]
        return self._say(number).replace(" ", "") + ("" if rest == 0 else "o")

    def _group(self, number: int, end: str) -> str:
        """Groups of people: "5-ero" is "petero", "7-ica" is "sedmorica"."""
        said = GROUPS[number]
        if end in {"ero", "eri", "oje", "oro"}:
            return said[:-1] + "i" if end == "eri" else said
        men = "dvoj" if number == 2 else "troj" if number == 3 else said[:-3] + "or"
        return f"{men}ic{end[-1]}"

    def _spell(self, digits: str) -> str:
        return " ".join(ONES[int(digit)] for digit in digits if digit.isdigit())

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
        return ", ".join(map(self._spell, out)) + (" X" if written.endswith("X") else "")

    def _long_phone(self, m: re.Match[str]) -> str | None:
        return None if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", after(m)) or " " in m[0] else self._groups(m[0])

    def _decimal(self, whole: int, decimals: str, tag: str = "msn") -> str:
        if not decimals.strip("0"):
            return self._say(whole, tag)
        zeros = len(decimals) - len(decimals.lstrip("0"))
        parts = self._spell(decimals) if len(decimals) > 3 else " ".join(["nula"] * zeros + [self._say(decimals, tag)])
        return f"{self._say(whole)} zarez {parts}"

    def _number(self, written: str, tag: str = "msn") -> str:
        if re.fullmatch(r"0\d+", written) or (written.isdigit() and len(written) > 9):
            return self._groups(written)
        return self._decimal(*parse(written), tag)

    def _points(self, version: str) -> str:
        return " tačka ".join(self._number(part) for part in version.split("."))

    def _named(self, name: list[str], written: str, cases: str = "") -> tuple[str, str]:
        """The form of a number with a unit, and that of the unit: "jednu tonu", "dvije tone", "pet tona"."""
        whole, decimals = parse(written)
        decimals = decimals.strip("0") and decimals
        number = int(decimals) if decimals else whole
        gender = name[3]
        if is_one(number) and not decimals:
            if name[0][-1] != "a" or gender == "m":
                return (
                    (f"{gender}sg", name[1]) if cases == "g" and whole == 1 and name[0] != "sat" else ("msn", name[0])
                )
            if cases == "g":
                return "fsg", name[1]
            return ("fsa", f"{name[0][:-1]}u") if cases in {"a", "la"} and " " not in name[0] else ("fsn", name[0])
        few = is_few(number) or (bool(decimals) and is_one(number))
        return f"{gender}sn", name[1] if few else name[2]

    def _some(self, written: str, unit: str, units: dict[str, list[str]] = UNITS, cases: str = "") -> str:
        tag, said = self._named(units[unit], written, cases)
        return f"{self._number(re.sub(r'^0+(?=\d)', '', written), tag)} {said}"

    def _scaled(self, written: str, big: str) -> tuple[str, bool]:
        """A number with its thousands or millions: "50k", "2,5 mil."."""
        name = BIG[big]
        whole, decimals = parse(written)
        many = {"hiljada": THOUSANDS[1:3], "milijarda": ["milijarde", "milijardi"]}.get(name, [f"{name}a"] * 2)
        gender = "f" if name[-1] == "a" else "m"
        if len(big) > 5:
            if not decimals and whole == 1:
                return f"{'jednu' if big[-1] == 'u' else 'jedna' if gender == 'f' else 'jedan'} {big}"
            return f"{self._decimal(whole, decimals, f'{gender}sn')} {big}"
        if not decimals and gender == "f" and name == THOUSANDS[0] and whole < 1000:
            return self._say(whole * 1000)
        tag, said = self._named([name, *many, gender], written)
        return f"{self._decimal(whole, decimals, tag)} {said}"

    # ---- dates and times ----

    @staticmethod
    def _month(name: str) -> str:
        low = name.lower().rstrip(".")
        if low in MONTHS["short"] and name.endswith("."):
            return MONTHS["short"][low]
        return name

    @staticmethod
    def _month_of(name: str) -> str:
        """The genitive of a month in its short or full form."""
        low = name.lower().replace("may", "maj")
        return OF_MONTHS[MONTH_NAMES.index(low)] if low in MONTH_NAMES else MONTHS["short"][low]

    @staticmethod
    def _day(name: str, cases: str = "") -> str:
        forms = DAYS.get(name.lower())
        if not forms:
            found = next(pair for pair in DAYS.values() if name.lower()[:3] == pair[0][:3])
            return name if cases != "g" else f"{name[:-1]}e" if name[-1] in "au" else found[1]
        said = forms[1] if cases[:1] == "g" else forms[0]
        if cases[:2] in {"a", "la"} and said[-1] == "a":
            said = f"{said[:-1]}u"
        return like(name, said)

    @staticmethod
    def _day_ending(m: re.Match[str], month: str = "") -> str:
        """The ending of a day: "petog maja", but "danas je peti maja", "za peti maja" and "peti maj"."""
        if month.lower() in MONTH_NAMES:
            return "i"
        ahead = before(m)
        is_name = re.search(r"(?i)(?<!\w)(?:(?:danas|sutra|datum|rok[^.,\n]{0,20}|jučer) (?:je|bio je)|za) $", ahead)
        return "i" if is_name else "og"

    @staticmethod
    def _joint(m: re.Match[str]) -> str:
        return " i " if BETWEEN.search(before(m)) else " do "

    @staticmethod
    def _stop(m: re.Match[str], stop: str | bool | None) -> str:
        """The stop of an ordinal at the end of a sentence is also that of the sentence. "U 2020. HDZ" is no end."""
        if not stop or not ends(after(m)):
            return ""
        # "Do 2016. EU je", "u 2020. BiH".
        ahead = before(m)
        if re.match(rf"\s[{UPPER}]\w?[{UPPER}]{{1,3}}(?!\w)", after(m)) and (asked(ahead) or IN_YEAR.search(ahead)):
            return ""
        # The stop of a short form such as "sm." starts no sentence.
        start = re.split(r"(?<=[^\W\d_]{3})\.\s|(?<=[)”\"])\.\s|[!?]\s|\n", ahead)[-1]
        return "" if len(start.split()) < 2 and after(m).strip() and (start or len(m[0]) < 5) else "."

    def _of(self, m: re.Match[str], year: str | None, word: str | None = None, stop: str | None = None) -> str:
        """The year after a date. A short "g." is said as "godine"."""
        if not year:
            return ""
        short = re.search(r"\d\.?\s?g(?:od)?\.?$", m[0])
        said = f" {word or 'godine'}" if word or short else ""
        return f" {self._nth(year, 'e')}{said}" + self._stop(m, m[0][-1] == "." if short else stop and not word)

    def _date(
        self,
        m: re.Match[str],
        day: str,
        month: str,
        year: str | None = None,
        word: str | None = None,
        *,
        stop: str | None = None,
        named_month: bool = False,
    ) -> str | None:
        if not is_date(day, month):
            return None
        if year and len(year) == 2:
            year = ("19" if int(year) > 40 else "20") + year
        # "Za 22.8." is "osmi".
        is_for = re.search(r"(?i)(?<!\w)za $", before(m))
        of = OF_MONTHS[int(month) - 1] if named_month else self._nth(month, "i" if is_for else "og")
        return f"{self._nth(day, self._day_ending(m))} {of}{self._of(m, year, word, stop)}"

    def _dotted_clock(self, m: re.Match[str]) -> str | None:
        """A time with a point, "u 21.05", "sinoć oko 22.58", which may also be a date or a decimal."""
        ahead, follows = before(m), after(m)
        if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK})", follows) or VERSION.search(ahead):
            return None
        if re.search(r"(?i)(?<!\w)u $", ahead):
            found = head(follows)
            fits = len(m[1]) == 2 or not (found and any(tag[1:] == "pg" for tag in found[1]))
        elif (
            AFTER_CLOCK.search(ahead)
            or re.match(rf"(?: do | ?[-–] ?){OTHER_CLOCK}(?![\w.])", follows)
            or re.match(r" (?:ujutr[ou]|uveče|naveče|popodne|po(?:slije|sle)podne|navečer)(?!\w)", follows)
            # "Autobus: 5.10, 6.30, 21.05".
            or ((row := re.search(r"(?:\d\d?\.[0-5]\d, )+$", ahead)) and TIMED.search(f"{ahead[: row.start()]}"))
        ):
            fits = True
        else:
            # "Rok je do 21.05." has a stop of its own.
            is_near = re.search(r"(?i)(?:(?<!\w)(?:oko|od|do|iza|posl?ij?e|nakon|prij?e)|:) $", ahead)
            fits = not m[3] and is_near and TIMED.search(ahead)
        return self._clock(m[1], m[2]) + self._stop(m, m[3]) if fits else None

    def _short_date(self, m: re.Match[str]) -> Said:
        """A day and a month, "16. 6." and "16.06", which may also be a time, a decimal or two numbers."""
        if not is_date(m[1], m[2]) or re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|{O_CLOCK})", after(m)):
            return None
        ahead = before(m)
        if VERSION.search(ahead) or re.search(rf"(?i)(?<!\w)(?:{longest_first(DATA['number_only'])})\.? $", ahead):
            return None
        if m[3]:
            # "faza III.1" and "3.1. Uvod" are no dates.
            if SINGLE_HEAD.search(ahead) and re.match(rf"\s[{UPPER}]", after(m)) and m[2][0] != "0" and int(m[1]) < 13:
                return None
            if m[2][0] != "0" and " " not in m[0] and FIGURE.search(ahead):
                return self._number(f"{m[1]},{m[2]}") + self._stop(m, m[3])
        elif " " in m[0].strip() or STARTS.search(ahead):
            return None
        elif not SURE_DAY.search(ahead):
            # "Od 21.05 do 30.06" is a date, "za 1.05 manje" and "na 1.5" are not.
            padded = re.fullmatch(r"\d\d\.(?:0\d|1[0-2])", m[0])
            if not (padded and ON_DAY.search(ahead)) or head(after(m)) or re.match(r" (?:manje|više)(?!\w)", after(m)):
                return None
        return f"{self._date(m, m[1], m[2])}{self._stop(m, m[3])}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, year, joint, last, last_month, last_year, stop, word = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        if VERSION.search(before(m)) or (not month and "/" in joint):
            return None
        end_of_day = self._day_ending(m)
        first = self._nth(day, end_of_day)
        if month:
            first += f" {self._nth(month, 'og')}" + (f" {self._nth(year, 'e')}" if year else "")
        joint = " i " if joint.strip() == "i" or BETWEEN.search(before(m)) else " do "
        said = f"{first}{joint}{self._nth(last, end_of_day)} {self._nth(last_month, 'og')}"
        return said + (self._of(m, last_year, word, stop) or self._stop(m, m[0][-1] == "."))

    def _years(self, m: re.Match[str]) -> Said:
        first, stop, _, joint, last, last_stop, word = m.groups()
        if len(last) == 2 and ((int(last) <= int(first[2:]) and last != "00") or joint[0] == " "):
            return None
        ahead, follows = before(m), after(m)
        if joint == "/" and (int(first) + 1) % 100 != int(last) % 100:
            return None
        is_dated = stop or last_stop or word or re.search(r"\d\s?g(?:od)?\.?$", m[0])
        if joint.strip() in {"i", "do", "ili", "i do", "do do"} and not (is_dated or IN_YEAR.search(ahead)):
            return None
        if not is_dated and re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|po\s)", follows):
            return None
        if not is_dated and (found := head(follows)) and found[1]:
            return None
        end = YEAR_ENDINGS[word[5:].lower()] if word else "e"
        if end == "e" and joint.strip() == "i" and not word and asked(ahead)[:1] == "l":
            end = "oj"
        # "Za akademsku godinu 2013./2014.".
        if not word and joint == "/" and (noun := re.search(r"(?i)godin(a|e|i|u|om) $", ahead)):
            end = {"i": "oj"}.get(noun[1].lower(), noun[1].lower())
        if end == "im":
            end = "oj" if asked(ahead)[:1] == "l" else "e"
        between = self._joint(m)
        joint = (
            (" " if len(last) == 2 else ", ")
            if joint == "/"
            else joint
            if joint.strip() in {"i", "ili", "do"}
            else between
        )
        short = re.search(r"\d\.?\s?g(?:od)?\.?$", m[0])
        said = f"{self._nth(first, end)}{joint}{self._nth(last, end)}"
        if word or short:
            return f"{said} {word or 'godine'}" + self._stop(m, short and m[0][-1] == ".")
        return said + self._stop(m, last_stop)

    def _short_years(self, m: re.Match[str]) -> str | None:
        found = head(after(m))
        if int(m[1]) >= int(m[2]) or (found and found[0] not in STOP and (found[1] or found[0][-1] in "ge")):
            return None
        return f"{self._nth(m[1], 'e')} do {self._nth(m[2], 'e')}{self._stop(m, '.')}"

    def _year_and_short(self, m: re.Match[str]) -> str | None:
        found = head(after(m))
        if int(m[3]) <= int(m[1][2:]) or (found and found[1]):
            return None
        end = self._year_ending(before(m))
        return f"{self._nth(m[1], end)}{m[2]}{self._nth(m[3], end)}{self._stop(m, '.')}"

    def _year_with_word(self, m: re.Match[str]) -> str | None:
        """A year with its word: "2014. godine", but "20 godina" and "60 god." are ages."""
        word = m[2]
        number = int(m[1])
        has_stop = re.match(r"\d+\.", m[0])
        if not has_stop and not re.fullmatch(YEAR, m[1]):
            return None
        if word.rstrip(".") in {"god", "g"}:
            if number < 100 or (word[1:] in {"", "."} and not re.fullmatch(YEAR, m[1])):
                return None
            end = self._year_ending(before(m))
            said = {"oj": "godini", "u": "godinu", "a": "godina"}.get(end, "godine")
            return f"{self._nth(number, end)} {said}{self._stop(m, word[-1] == '.')}"
        if word == "godina" and not has_stop and number < 1900:
            return None
        end = YEAR_ENDINGS[word[5:].lower()]
        # "Imao je 87. godina".
        if word == "godina" and number < 130 and re.search(r"(?i)(?<!\w)(?:ima\w*|napuni\w*)(?: je)? $", before(m)):
            return f"{self._say(m[1])} {word}"
        is_count = asked(before(m)) or before(m)[-3:] == "ih "
        if word == "godina" and not is_one(number) and number < 100 and is_count:
            return f"{self._say(m[1])} {word}"
        return f"{self._nth(number, end)} {word}"

    def _year_after_word(self, m: re.Match[str]) -> str:
        word = "godine" if m[1][-1] == "." else m[1]
        # "Nova god. 2025."
        if m[1][-1] == "." and (new := re.search(r"(?i)nov(a|u|oj) $", before(m))):
            word = {"a": "godina", "u": "godinu", "oj": "godini"}[new[1].lower()]
        return f"{like(m[1], word)} {self._nth(m[2], YEAR_ENDINGS[word[5:].lower()])}{self._stop(m, m[3])}"

    @staticmethod
    def _year_ending(ahead: str) -> str:
        # "U 2008. i 2009.": the preposition stands before the first one.
        while row := re.search(r"\d{4}\.?(?:,| i| ili| te|, a) $", ahead):
            ahead = ahead[: row.start()]
        if re.search(r"(?i)(?<!\w)od \d{4}\.? do $", ahead):
            return "e"
        # "Održati 2020." has the year for itself.
        cases = asked(ahead)
        if cases == "a" and not re.search(r"(?i)(?<!\w)(?:za|kroz|niz|uz)(?: \w+)? $", ahead):
            return "e"
        return YEAR_CASES.get(cases[:1], "e")

    def _bare_year(self, m: re.Match[str]) -> str | None:
        """A year without its word: with a stop almost always, without one after a word that asks for it."""
        ahead, follows = before(m), after(m)
        # "Oko 1700 manje".
        if not m[2] and re.match(r" (?:manje|više|puta|posto|odsto|po)(?!\w)", follows):
            return None
        if not m[2] and m[1][2:] == "00" and re.search(r"(?i)(?<!\w)(?:oko|na|za|po) $", ahead):
            return None
        # "Plata od 1500 do 2000 KM", "od 1800 do 1900 po komadu".
        other = re.match(rf"(?:{DASH}|\s(?:do|i|ili)\s){N}(?=(.*))", follows)
        if not m[2] and other and re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|po\s)", other[1]):
            return None
        if re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", follows) or re.search(r"(?i)(?<!\w)(?:br\.?|broj) $", ahead):
            return None
        # "Za nadolazeću 2023, ali".
        if not m[2] and "1900" < m[1] < "2100" and not re.match(r" \w", follows):
            of_year = re.search(
                r"(?i)(?<!\w)(?:sre[tć]n|nov|prošl|protekl|cijel|nadolazeć|predstojeć|naredn|sljedeć|iduć|minul)"
                r"(a|e|u|oj) $",
                ahead,
            )
            if of_year:
                return self._nth(m[1], of_year[1])
        found = head(follows) if follows[:1] == " " else None
        counts = found and found[1] and not follows[1:2].isupper()
        if m[2]:
            if (counts and found) or (
                ends(follows) and not ("1700" < m[1] < "2100" or ("1000" < m[1] < "1700" and int(m[1]) % 50))
            ):
                return None
            is_name = re.match(r" (?:je|će) (?:bila|biti|počela|završila|donijela)(?!\w)", follows)
            # "Sretna 2025.", "u protekloj 2020."
            goes_with = re.search(
                r"(?i)(?<!\w)(?:sre[tć]n|nov|prošl|protekl|cijel|čitav|jubilarn|ov)(a|e|u|oj|om) $", ahead
            )
            end = (
                "a" if is_name and not asked(ahead) else goes_with[1].lower() if goes_with else self._year_ending(ahead)
            )
            return self._nth(m[1], end) + self._stop(m, "." if not is_name else None)
        is_made = follows[:1] in {",", ")"} and MADE.search(ahead)
        if counts or not (IN_YEAR.search(ahead) or is_made) or not "1400" < m[1] < "2100":
            return None
        if found and re.search("(?:ih|a|i)$", found[0]) and asked(ahead) not in {"la", "l"}:
            return None
        return self._nth(m[1], self._year_ending(ahead))

    def _verses(self, chapter: str, verses: str) -> str:
        """Verses of the Bible: "12,4.5" and "12,12-23"."""
        rows = [
            " do ".join(self._say(verse) for verse in re.findall(r"\d+", row))
            for row in re.split(r"\s?[,.]\s?", verses)
        ]
        return f"{self._say(chapter)}, " + " i ".join(filter(None, [", ".join(rows[:-1]), rows[-1]]))

    def _clock(self, hour: str, minutes: str | None, *, full: bool = False, word: str | None = None) -> str:
        """A time: "osam i petnaest", or in full "osam sati i petnaest minuta"."""
        unit = "čas" if (word or "")[:1] == "č" else "h"
        if not minutes or minutes == "00":
            return self._some(hour, unit)
        if full:
            return f"{self._some(hour, unit)} i {self._some(minutes, 'min')}"
        return f"{self._say(hour)} i {self._say(minutes)}"

    def _time_range(self, m: re.Match[str]) -> str | None:
        first, sign, minutes, word, last, last_sign, last_minutes, last_word = m.groups()
        marked = word or last_word or re.search(r"\d\s?(?:h|hrs)\.?$|\d\s?h\W", m[0])
        if "," in {sign, last_sign} and not marked:
            return None
        colon = ":" in {sign, last_sign}
        if not marked and not (minutes and last_minutes) and not (colon and (minutes or last_minutes)):
            return None
        # "2 sata i 15 minuta", "traje 2-3 sata", and "od 8 do 14 sati" needs no help.
        if (word and not minutes) or (marked and not minutes and not last_minutes and int(last) < 6):
            return None
        if re.search(r"\si\s", m[0]) and not BETWEEN.search(before(m)) and not (minutes and last_minutes):
            return None
        if not marked and not colon and not AT.search(before(m)) and (minutes or "")[-1:] not in {"0", "5"}:
            return None
        if (colon or not marked) and SCORE.search(before(m)[-12:]) and not AT.search(before(m)):
            return None
        joint = " i " if re.search(r"\si\s", m[0]) or BETWEEN.search(before(m)) else " do "
        opening = self._say(first) if not minutes or minutes == "00" else self._clock(first, minutes)
        return f"{opening}{joint}{self._clock(last, last_minutes, word=last_word)}"

    # ---- what the steps say ----

    def _law_places(self, m: re.Match[str]) -> str:
        """Every noun of a law with its number in one case. Without a stop the number is a count: "u članu 13"."""
        counts = not re.search(r"\d[a-z]?\.", m[0])
        shorts = DATA["law_short"]
        table = {
            form: (gender, at)
            for gender, names in DATA["law"].items()
            for name in names
            for at, form in enumerate(name.split(">"))
        }
        rows = {name.split(">")[0]: name.split(">") for names in DATA["law"].values() for name in names}
        cases = asked(before(m))[:1]
        at = {"d": 2, "l": 2, "i": 3, "a": 0}.get(cases, 0 if SINGLE_HEAD.search(before(m)) else 1)
        end = "og"
        out: list[str] = []
        said = m[0]
        ending_stop = (
            ""
            if re.match(
                rf" (?:[{UPPER}]\w+(?:og|eg|e) )?(?:\w+(?:og|eg|e) )?"
                r"(?:[Zz]akon|Ustav|Statut|Pravilnik|Uredb|Odluk|Sporazum)",
                after(m),
            )
            else said[-1]
        )
        # The numbers of a row have no stop where the writer gave the first one none.
        for part in re.finditer(r"([^\W\d_]+)(\.?)(\s?)|(\d+)([a-z]?)(\.?)|(\W)", said):
            word, _, _, digits, letter, _, other = part.groups()
            if digits:
                out.append((self._say(digits) if counts else self._nth(digits, end)) + (f" {letter}" if letter else ""))
            elif word:
                low = word.lower()
                if low in shorts and part[2]:
                    full = rows[shorts[low]][at]
                    out.append(like(word, full) + " ")
                    low = full
                else:
                    out.append(part[0])
                if low in table:
                    gender, at = table[low]
                    end = (("i", "og", "om", "im") if gender == "m" else ("a", "e", "oj", "om"))[at]
            elif other in "-–—−":
                out.append(" do " if out[-1][-1] != " " else "do")
            else:
                out.append(other)
        return "".join(out) + self._stop(m, ending_stop == ".")

    def _of_short_noun(self, m: re.Match[str]) -> str:
        """An ordinal with a short noun: "19. st.", "8. mj.", "5. r."."""
        number, short = (group for group in m.groups() if group)
        number = number if number.isdigit() else from_roman(number)
        cases = asked(before(m))[:1]
        if short == "km":
            said = f"{self._nth(number, 'om')} kilometru" if cases == "l" else f"{self._nth(number, 'og')} kilometra"
            return said + self._stop(m, m[0][-1] == ".")
        if short == "min":
            return {"l": f"{self._nth(number, 'oj')} minuti", "a": f"{self._nth(number, 'u')} minutu"}.get(
                cases, f"{self._nth(number, 'e')} minute"
            ) + self._stop(m, m[0][-1] == ".")
        if short == "st" and re.search(r"(?:^|[,(\n]\s?)$", before(m)):
            return f"{self._nth(number, 'o')} stoljeće{self._stop(m, '.')}"
        if short == "god":
            end, year = {"l": ("oj", "godini"), "a": ("u", "godinu")}.get(cases, ("e", "godine"))
            return f"{self._nth(number, end)} {year}{self._stop(m, '.')}"
        if short in {"sp", "spr"} and cases not in {"l", "g"}:
            return f"{self._nth(number)} sprat{self._stop(m, '.')}"
        of, at = {
            "sp": ("sprata", "spratu"),
            "spr": ("sprata", "spratu"),
            "st": ("stoljeća", "stoljeću"),
            "mj": ("mjeseca", "mjesecu"),
            "sem": ("semestra", "semestru"),
        }.get(short, ("razreda", "razredu"))
        if short == "pol" and re.match(r"\s(?:\d|[IVX])", after(m)):
            end, half = {"l": ("oj", "polovini"), "g": ("e", "polovine"), "a": ("u", "polovinu")}.get(
                cases, ("a", "polovina")
            )
            return f"{self._nth(number, end)} {half}"
        if short == "pol":
            end, half = {"l": ("om", "poluvremenu"), "g": ("og", "poluvremena")}.get(cases, ("o", "poluvrijeme"))
            return f"{self._nth(number, end)} {half}{self._stop(m, '.')}"
        if short == "vl":
            return f"{self._nth(number)} vlasnik{self._stop(m, '.')}"
        if short == "mj" and cases == "a":
            return f"{self._nth(number)} mjesec{self._stop(m, '.')}"
        said = f"{self._nth(number, 'om')} {at}" if cases == "l" else f"{self._nth(number, 'og')} {of}"
        return said + self._stop(m, ".")

    def _row(self, m: re.Match[str]) -> str:
        return self._nth(m[1], ending(before(m), after(m)))

    def _ordinal(self, m: re.Match[str]) -> Said:
        """An ordinal and what follows it. "Imam 5. Ti?" and the numbers of a list are counts."""
        word, low = m[3], m[3].lower()
        ahead, follows = before(m), after(m)
        # What stands before the first number of a row: "od 5. do 8. razreda".
        if row := re.search(r"\d+\.(?: do| i|,| ili| te|\s?-)\s?$", ahead):
            if " do" in row[0] and low == "minuta":
                return f"{self._nth(m[1], 'og')}{m[2]}"
            ahead = "" if " do" in row[0] else ahead[: row.start()]
        starts = SINGLE_HEAD.search(before(m))
        found = head(follows if follows[:1] == " " else f" {follows}")
        # Without a space only a known word follows: "5.razred".
        if not m[2] and not (found and found[1]):
            return None
        # "Ranjeno je njih 80. Četiri osobe".
        if word[0].isupper() and low in ONES and not starts:
            return None
        # "Svih 90. minuta" is a slip for a count, "svih 5. razreda" is not.
        tags = {tag[1:] for tag in found[1]} if found else set()
        counts = r"(?i)(?<!\w)(?:svih|ukupno|preko|više od|zadnjih|posljednjih|narednih|sljedećih|idućih|ima\w*) $"
        if int(m[1]) > 4 and (tags == {"pg"} or ("pg" in tags and "sg" not in tags and re.search(counts, ahead))):
            return self._say(m[1]) + m[2]
        # "Već 12. Smotru", "ovogodišnji 12. Weekend".
        if word[0].isupper() and (
            agrees := re.search(r"(?i)(?:već|(?:ovogodišnj|tradicionaln|jubilarn)(\w+)) $", ahead)
        ):
            end = agrees[1] and {"em": "om", "eg": "og"}.get(agrees[1], agrees[1])
            return self._nth(m[1], end or ending("", follows)) + (m[2] or " ")
        if word[0].isupper() and re.search(
            r"(?i)(?<!\w)(?:veče|večer|otvorenj[eua]|okviru|sklopu|pobj?edni[kc]i?|program) $", ahead
        ):
            return self._nth(m[1], "og") + (m[2] or " ")
        # "Na 15. Ljetnjem EJOF-u".
        if (
            word[0].isupper()
            and re.search(r"(?i)(?<!\w)(?:na|u) $", ahead)
            and re.search("[a-zčćšđž]{3}[eo][mj]$", word)
        ):
            return self._nth(m[1], "oj" if word[-1] == "j" else "om") + (m[2] or " ")
        # "Uslov 2. (objava rada)" counts the word before it.
        if re.match(r"\s?\(", follows) and re.search(r"[bcčćdđfghjklmnprsštvzž] $", ahead) and not asked(ahead):
            return self._nth(m[1]) + m[2]
        if word[0].isupper():
            if starts or not found:
                return f"{self._say(m[1])}.{m[2]}"
            is_known = found[1] or any(
                other.lower() in FORMS for other in re.findall(WORD, re.split(r"[.!?,]", follows)[0])[:4]
            )
            # "Na adresi Gupca 10. Kontakt" has the number of a house.
            is_count = re.search(
                rf"(?<!\w)(?:br\.?|broj\w?|imam|iznosi|je|na broju|dobio|[{UPPER}][{LOWER}]+) $", ahead
            )
            if (is_count and len(ahead.split()) > 1) or not is_known:
                return None
        elif starts and not (found and found[1]):
            return f"{self._say(m[1])}.{m[2]}"
        if low in STOP and low not in FORMS:
            return f"{self._nth(m[1], ending(ahead, ''))}{m[2]}"
        return f"{self._nth(m[1], ending(ahead, follows if follows[:1] == ' ' else f' {follows}'))}{m[2] or ' '}"

    def _last_ordinal(self, m: re.Match[str]) -> str | None:
        """A number that may end the sentence, "bio je 3.", or not: "završio 3., a"."""
        follows = after(m)
        if follows[:1] in {",", ";", ":", ")", "!", "?"} or re.match(r"\s[-–(]", follows):
            if SINGLE_HEAD.search(before(m)):
                return self._say(m[1])
            return self._nth(m[1], ending(before(m), ""))
        # "Od 2. do 7."
        if re.search(r"(?<!\w)od \d+\. do $", before(m)):
            return self._nth(m[1], "og") + "."
        return None

    @staticmethod
    def _of_number(name: str, cases: str) -> str:
        """The noun of a short form before its number: "na str. 5" is "na stranici"."""
        case = "l" if cases == "la" else cases[:1]
        if name == "broj" and case:
            return {"l": "broju", "d": "broju", "g": "broja", "i": "brojem"}.get(case, name)
        if name in {"stranica", "slika", "tabela", "vježba"} and case:
            stem = name[:-1]
            return {
                "l": f"{stem}i".replace("ki", "ci"),
                "d": f"{stem}i".replace("ki", "ci"),
                "g": f"{stem}e",
                "a": f"{stem}u",
            }.get(case, f"{stem}om")
        return name

    @staticmethod
    def _is_sign_first(m: re.Match[str]) -> bool:
        # "20 € 30 €": the sign belongs to the number before it.
        return not (re.search(r"\d\s?$", before(m)) and m[2] in "€$£")

    def _amount(
        self, first: str, last: str | None, big: str | None, name: list[str], m: re.Match[str], per: str | None
    ) -> str:
        minus = "minus " if m[0][0] in "-−" else ""
        end = (f" {PER[per]}" if per else "") + self._stop(m, m[0][-1] == ".")
        joint = self._joint(m)
        lead = f"{self._number(first, f'{name[3]}sn')}{joint}" if last else ""
        number = last or first
        if big:
            return f"{minus}{lead}{self._scaled(number, big)} {name[2]}{end}"
        # Money has no three decimals: "2,129 KM".
        if re.fullmatch(r"[1-9]\d{0,2},\d{3}", number):
            number = number.replace(",", "")
        cases = asked(before(m))
        whole, decimals = parse(number)
        small = CENTS.get(name[0])
        if small and not last and len(decimals) == 2 and decimals != "00":
            of_cents = self._some(decimals, "", {"": small})
            return f"{minus}{f'{self._some(str(whole), "", {"": name}, cases)} i ' if whole else ''}{of_cents}{end}"
        tag, said = self._named(name, number, cases)
        return f"{minus}{lead}{self._number(number, tag)} {said}{end}"

    @staticmethod
    def _final(m: re.Match[str]) -> str:
        """A round of a cup: "u 1/4 finala" is "četvrtfinalu", "u 1/8 finala" is "osmini finala"."""
        is_in = m[2] == "finala" and asked(before(m))[:1] == "l"
        if m[1] in {"2", "4"}:
            return {"2": "polu", "4": "četvrt"}[m[1]] + ("finalu" if is_in else m[2])
        return {"8": "osmin", "16": "šesnaestin"}[m[1]] + ("i " if is_in else "a ") + m[2]

    def _fraction(self, m: re.Match[str], whole: str | None, first: int, last: int, unit: str | None) -> str | None:
        ahead = before(m)
        if "/" in m[0] and (
            first >= last or re.search(r"(?i)(?:broj|br\.?|ul\.?|stan|klasa|razred|NN) $|\d ?$", ahead)
        ):
            return None
        if RATED.search(ahead) and last in {5, 10}:
            return None
        gender = f"{(UNITS[unit][3] if unit else self._tag(int(whole or 1), ahead, after(m)))[0]}sn"
        if whole and first == 1 and last == 2:
            return f"{self._say(whole, gender)} i pol{f' {self._named(UNITS[unit], whole)[1]}' if unit else ''}"
        if (first, last) == (1, 2):
            return f"pola {UNITS[unit][1]}" if unit else "pola"
        part = PARTS.get(last) or f"{self._nth(last)[:-1]}in"
        said = f"jedna {part}a" if first == 1 else f"{self._say(first, 'fsn')} {part}{'e' if first < 5 else 'a'}"
        follows = f" {UNITS[unit][1]}" if unit else ""
        return f"{self._say(whole, gender)} i {said}{follows}" if whole else said + follows

    @staticmethod
    def _is_match(m: re.Match[str]) -> bool:
        """Whether a result stands between two teams: "RK Zagreb 19-24 RK Nexe", "Mladost 9-12 Jug"."""
        ahead, follows = re.split(r"\n", before(m))[-1], re.split(r"\n", after(m))[0]
        if not re.search(rf"(?<!\w)[{UPPER}]\w+ $", ahead) or not re.match(rf"\s[{UPPER}]\w", follows):
            return False
        names = rf"[{UPPER}]\w+(?:\s[{UPPER}]\w+)*\s?"
        only_names = re.fullmatch(names, ahead) and re.fullmatch(names, follows.strip())
        is_street = re.search(r"(?i)(?:ulica|ul\.|trg|cesta|ska|čka|ica) $", ahead)
        return bool(CLUB.search(ahead + follows) or (only_names and not is_street))

    def _score(self, m: re.Match[str]) -> str:
        parts = [part for part in m.groups() if part]
        joint = " prema " if max(map(int, parts)) > 12 else " "
        return joint.join(map(self._say, parts))

    def _code(self, m: re.Match[str]) -> str | None:
        """Names with numbers: "HTML5", "A4", "U-17", "Il-96-300", "CO2"."""
        name, hyphen, digits, second, decimals, letter = m.groups()
        if (name.lower() in STOP and not name.isupper()) or m[0] in UNITS:
            return None
        # A page without a space: "zdravlje30.03.2023".
        if len(name) > 4 and name.islower() and len(digits) > 1:
            return None
        number = self._groups(digits) if len(digits) > 4 or digits[0] == "0" else self._say(digits)
        if second:
            number += f", {self._groups(second) if second[0] == '0' else self._say(second)}"
        if decimals:
            number += f" tačka {self._number(decimals)}"
        said = name if name.islower() or not hyphen else f"{name}"
        return f"{said} {number}" + (f" {letter}" if letter else "")

    def _roman(self, m: re.Match[str]) -> str | None:
        """Roman numerals: "XVIII. stoljeća", "Ivan Pavao II.", "II. svjetski rat"."""
        first, stop, last, last_stop = m.groups()
        number = from_roman(first)
        if roman(number) != first or (last and roman(from_roman(last)) != last):
            return None
        ahead, follows = before(m), after(m)
        # "The XX" is a band.
        if re.search(r"(?<!\w)The $", ahead):
            return None
        dotted = stop or last_stop
        king = re.search(rf"(?<!\w)([{UPPER}]\w+) $", ahead)
        if king and king[1] in KINGS and not last:
            return self._nth(number, KINGS[king[1]]).capitalize() + self._stop(m, stop)
        noun = re.match(rf" ({WORD})", follows)
        # "Upis u I razred".
        if (
            first in {"I", "V", "X"}
            and not last
            and noun
            and noun[1] in FORMS
            and not re.search(r"(?:^|[.!?\n]\W*)$", ahead)
            and re.sub("(?:om|ima|[aeiou])$", "", noun[1]) in ROMAN_STEMS
        ):
            return self._nth(number, ending(ahead, follows))
        if m[0] in {"I", "V", "X"}:
            word = re.search(r"(?i)(?<!\w)(?:dio|tom|glava|faza|skupina|knjiga|kategorija|poglavlje|fil) $", ahead)
            return self._say(number) if word else None
        found = re.match(rf"\s?({WORD})", follows)
        low = found[1].lower() if found else ""
        fits = low in FORMS or re.sub("(?:og|om|im|oj|[aeiou])$", "", low) in {
            re.sub("[aeiou]$", "", noun) for noun in ROMAN_NOUNS
        }
        if dotted and re.search("(?:sk|čk)(?:[aeiou]|i[hm]|og|om|oj)$", low):
            fits = True
        if found and (fits or (dotted and low not in STOP and found[1].islower())):
            end = ending(ahead, follows)
            said = self._nth(number, end)
            if last:
                said += (self._joint(m)) + self._nth(from_roman(last), end)
            is_name = re.match(r"\s?(?:svjetsk|vatikansk)", follows.lower())
            return said.capitalize() if is_name else said
        if dotted and re.match(r"(?:,\s|\s(?:i|ili|do)\s)[IVX]+\.", follows):
            return self._nth(number, ending(ahead, re.sub(r"^(?:\W*(?:i|ili|do)?\W*[IVX]+\.)+", "", follows)))
        if last:
            return f"{self._say(number)} do {self._say(from_roman(last))}"
        if dotted and SINGLE_HEAD.search(ahead):
            return self._say(number) + "."
        if len(first) == 1:
            return None
        if dotted and not ends(follows):
            return self._nth(number, ending(ahead, ""))
        return self._say(number) + (stop if ends(follows) else "")

    def _range(self, m: re.Match[str]) -> str | None:
        first, first_unit, last, big, unit, per = m.groups()
        if first_unit and not unit:
            return None
        joint = self._joint(m)
        if big and not unit and re.match(rf"\s?(?:{MONEYS})", after(m)):
            return None
        end = f" {PER[per]}" if per else ""
        if big:
            gender = "fsn" if BIG[big][-1] == "a" else "msn"
            of = f" {UNITS[unit][2]}" if unit else ""
            return f"{self._number(first, gender)}{joint}{self._scaled(last, big)}{of}{end}"
        if unit:
            tag, said = self._named(UNITS[unit], last)
            return f"{self._number(first, f'{tag[0]}sn')}{joint}{self._number(last, tag)} {said}{end}"
        ahead, follows = before(m), after(m)
        tag = self._tag(parse(last)[0], ahead, follows)
        opening = self._tag(parse(first)[0], ahead, follows)
        if opening[2] == "g" or parse(first)[0] % 10 == 1:
            opening = f"{opening[0]}sn"
        return f"{self._number(first, opening)}{joint}{self._number(last, tag)}"

    def _unit(self, m: re.Match[str]) -> str | None:
        written, big, unit, per = m.groups()
        if unit in {"god", "god."} and re.fullmatch(YEAR, written):
            return None
        end = f" {PER[per]}" if per else ""
        # The stop of a unit at the end of a sentence.
        if unit[-1] == "." and ends(after(m)):
            end += "."
        if big:
            return f"{self._scaled(written, big)} {UNITS[unit][2]}{end}"
        cases = asked(before(m)) or ("a" if DOSE.search(before(m)) else "")
        return f"{self._some(written, unit, cases=cases)}{end}"

    def _big(self, m: re.Match[str]) -> str:
        return self._scaled(m[1], m[2]) + ("." if m[2][-1] == "." and ends(after(m)) else "")

    def _plain(self, m: re.Match[str]) -> str:
        """A number and the noun after it: "2 žene", "21 dan", "s 3 utakmicama"."""
        whole, decimals = parse(m[1])
        if re.fullmatch(r"0\d+", m[1]):
            return self._groups(m[1])
        follows = after(m)
        if decimals.strip("0"):
            found = head(follows)
            return self._number(m[1], f"{found[1][0][0]}sn" if found and found[1] else "msn")
        found = head(follows) if whole % 100 not in {11, 12, 13, 14} else None
        if whole == 1 and found and found[0] in ONLY_MANY:
            return "jedna" if found[0][-1] == "a" else "jedne"
        if found and (found[0] in ONLY_MANY or (found[0] in COLLECTIVE and (found[0] != "ljudi" or whole % 10 < 5))):
            last = whole if whole < 11 else whole % 10
            if last > 1 and (whole < 11 or last < 5):
                # "Dvoje hlače", but "dvoja vrata".
                group = GROUPS[last][:-1] + "a" if found[0] in {"vrata", "usta", "leđa"} else GROUPS[last]
                return f"{self._say(whole - last)} {group}" if whole > 10 else group
        return self._number(m[1], self._tag(whole, before(m), follows))

    @staticmethod
    def _tag(number: int, ahead: str, follows: str) -> str:
        """The form that the noun after a count gives it. Only "one" to "four" at the end have more than one."""
        if number % 100 in {11, 12, 13, 14} or number % 10 not in {1, 2, 3, 4}:
            return "msn"
        # "1. Generalku počinjemo" begins a sentence after the number.
        if re.match(rf"\.\s[\"„“»]?[{UPPER}]", follows):
            return "msn"
        found = head(follows)
        if not found:
            # "1 osoba je nestala, a 2 su ozlijeđene."
            counted = re.findall(rf"\d ({WORD})", ahead) if number % 10 == 2 else []
            return "fsn" if counted and FORMS.get(counted[-1].lower(), ["m"])[0][0] == "f" else "msn"
        word, tags = found
        in_row = bool(ROW.match(follows))
        cases = asked(ahead)
        if number % 10 == 1:
            if in_row and word in {"sat", "sata", "sati"}:
                return "msn"
            if in_row and tags:
                return f"{tags[0][0]}sn"
            if tag := pick(tags, cases):
                # "21 dana" without a word that asks for it is a slip, "1 psa" is not.
                is_slip = (
                    tag in {"msg", "nsg"} and "g" not in cases and ("mpg" in tags or word == "sata" or tag[0] == "n")
                )
                return "msn" if is_slip else tag
            if tags:
                return f"{tags[0][0]}sg" if "g" in cases and tags[0][0] == "f" else f"{tags[0][0]}sn"
            end = next((said for end, said in OF_ADJECTIVE.items() if word.endswith(end)), "")
            by_ending = {"og": "msg", "om": "msl", "oj": "fsl", "im": "msi"}
            if end in by_ending:
                return by_ending[end]
            if word[-1] == "u":
                return "fsa"
            if word[-1] == "a":
                return "msg" if cases == "g" else "fsn"
            # "Op. 261 uključuje" has a verb.
            return "nsn" if word[-1] in "oe" and not re.search("[aiu]je$", word) else "msn"
        if tags:
            plain = [tag for tag in tags if tag[1:] in {"pn", "pa"} or (tag[1:] == "sg" and tag[0] != "f")]
            if plain:
                return f"{plain[0][0]}sn"
            many = pick(tags, cases, "p")
            if many and (many[2] in "dli" or "g" in cases):
                return many
            return f"{tags[0][0]}sn"
        if word.endswith("ama"):
            return "fpl"
        if word.endswith("ima"):
            return "mpl"
        return "fsn" if word[-1] in "ei" else "msn"

    def _saint(self, m: re.Match[str]) -> str:
        short, name = m[1] or m[3], m[2] or m[4]
        stem = "svet" if short.lower() == "sv" else "blažen"
        base = re.sub("(?:om|em|[aeiou])$", "", name)
        last = name[len(base) :]
        if any(woman[:-1] == base for woman in DATA["saints_f"]):
            end = {"a": "a", "e": "e", "i": "oj", "u": "u", "om": "om"}.get(last, "a")
        elif base in DATA["men"]:
            is_first = SINGLE_HEAD.search(before(m)) or re.search(r"[.!?] $", before(m))
            end = {"a": "i", "i": "om", "u": "og", "om": "im", "e": "i" if is_first else "og"}.get(last, "i")
        else:
            end = {"a": "og", "u": "om", "om": "im", "em": "im"}.get(last, "i")
        return f"{like(short, stem)}{end} "

    @staticmethod
    def _street(m: re.Match[str]) -> str:
        ahead = before(m)
        cases = asked(ahead)[:1]
        said = {"l": "ulici", "g": "ulice", "d": "ulici", "a": "ulicu"}.get(cases, "ulica")
        return like(m[1], said) + " "

    @staticmethod
    def _title(m: re.Match[str]) -> str | None:
        """A title takes the gender and case of the name: "dr. Ane Horvat", "prof. Horvatu"."""
        short, science, between, first, second = m.groups()
        tail = " nauka " if science else " "
        if between.strip() and short.lower() == "g":
            return None
        if short.lower() == "kard" and (second or first)[-1] == "a":
            return like(short, "kardinala") + tail
        name = {
            "dr": "doktor",
            "mr": "magistar",
            "prof": "profesor",
            "mons": "monsinjor",
            "kard": "kardinal",
            "g": "gospodin",
        }[short.lower()]
        surname = second or first
        base = re.sub("[aeiou]$", "", first)
        if (
            short.lower() not in {"g", "mons"}
            and second
            and first[-1] == "a"
            and base not in DATA["men"]
            and second[-1] not in "au"
        ):
            # "Ivana Horvata" is a man in the genitive.
            return like(short, {"magistar": "magistrica"}.get(name, f"{name}ica")) + tail
        if (
            short.lower() not in {"g", "mons"}
            and second
            and first[-1] == "e"
            and base not in DATA["men"]
            and second[-1] not in "aeu"
        ):
            # "Dr. Ane Horvat" is a woman in the genitive.
            return like(short, {"magistar": "magistrice"}.get(name, f"{name}ice")) + tail
        of = {"magistar": "magistr"}.get(name, name)
        with_whom = re.search("[oe]m$", first) and base[:-1].removesuffix("o") not in DATA["men"]
        if with_whom and second and first[-2:] == "om" and not re.search("[oe]m$", second) and short.lower() != "mons":
            return like(short, {"magistar": "magistricom", "gospodin": "gospođom"}.get(name, f"{name}icom")) + tail
        if with_whom and (re.search("[oe]m$", second or "") or asked(before(m))[:1] == "i"):
            return like(short, f"{of}om") + tail
        if re.search("(?:ić|ov|ev|ek|ak|in|an|ar|at|er|ec|uk|ač|eš)a$", surname) and (not second or first[-1] in "ae"):
            return like(short, f"{of}a") + tail
        if re.search("(?:ić|ov|ev|ek|ak|an|ar|at|er)u$", surname):
            return like(short, f"{of}u") + tail
        if re.search("(?:ić|ev)em$|(?:ov|ek|ak|an|ar|at|er)om$", surname):
            return like(short, f"{of}om") + tail
        return like(short, name) + tail

    @staticmethod
    def _father(m: re.Match[str]) -> str | None:
        """The "o." of "o. Anton" is a priest and "s. Marija" a nun."""
        if m[1] == "fra":
            return "fra "
        if m[1] == "o":
            return "otac "
        name = re.match(rf"(\w+a)(?!\w)( [{UPPER}])?", after(m))
        is_name = name and not name[1].endswith("ska") and (name[2] or name[1] in DATA["saints_f"])
        return "sestra " if is_name else None

    def _word(self, m: re.Match[str]) -> str | None:
        written = m[0]
        said = WORDS.get(written) or (WORDS.get(written.lower()) if re.search("[.-]", written) else None)
        if said is None and written.istitle() and written != "Max":
            said = WORDS.get(written.lower())
        if said is None:
            return None
        if written == "min." and re.search(r"(?:\d|ak) ?$", before(m)):
            said = "minuta"
        # "Min." and "tel." without a word after them stay.
        is_end = written[-1] == "." and (not after(m).strip() or (written.lower() in ENDERS and ends(after(m))))
        # "Dipl. ing. Ana Marić" stands before the name, "Ana Marić, dipl. ing." after it.
        if written.lower().startswith(("dipl", "dr")) and after(m).strip() and before(m)[-2:] != ", ":
            is_end = False
        return like(written, said) + ("." if is_end else "")
