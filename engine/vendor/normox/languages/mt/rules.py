"""Maltese: a count has one form alone and another before a noun, and the article before it takes its first sound."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG = ({key: said.split("|") for key, said in DATA[kind].items()} for kind in ("units", "money", "big"))
PER, MONTHS, DAYS, WORDS, ENGLISH = DATA["per"], DATA["months"], DATA["days"], DATA["words"], DATA["english"]
BEFORE_NUMBER, BEFORE_NAME, BIBLE = DATA["before_number"], DATA["before_name"], DATA["bible"]
STOP, ENGLISH_WORDS = set(DATA["stop"]), set(ENGLISH["words"])
SINGULAR_OF, DUAL = DATA["singular_of"], DATA["dual"]
SINGULAR, PLURAL = set(DATA["singular"]) | set(DATA["masculine_one"]) | set(DATA["feminine_one"]), set(DATA["plural"])
MALTESE = (set(DATA["own"]) | STOP | SINGULAR | PLURAL) - set(DATA["foreign_stop"])

ALONE = ["żero", "wieħed", "tnejn", "tlieta", "erbgħa", "ħamsa", "sitta", "sebgħa", "tmienja", "disgħa", "għaxra"]
BEFORE = ["żero", "wieħed", "żewġ", "tliet", "erba'", "ħames", "sitt", "seba'", "tmien", "disa'", "għaxar"]
# Before "ijiem", "itfal", "elef" and other short plurals.
SHORT = ["żero", "wieħed", "żewġ", "tlitt", "erbat", "ħamest", "sitt", "sebat", "tmint", "disat", "għaxart"]
TEENS = ["ħdax", "tnax", "tlettax", "erbatax", "ħmistax", "sittax", "sbatax", "tmintax", "dsatax"]
TENS = ["għoxrin", "tletin", "erbgħin", "ħamsin", "sittin", "sebgħin", "tmenin", "disgħin"]
NTH = ["ewwel", "tieni", "tielet", "raba'", "ħames", "sitt", "seba'", "tmien", "disa'", "għaxar"]
SUN = "ċdnrstxżz"


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kinds: str, rest: str) -> re.Pattern[str]:
    words = [word for kind in kinds.split() for word in DATA[kind]]
    return re.compile(rf"(?i)(?<![\w])(?:{longest_first(words)}){rest}")


# The article and the prepositions that grow together with it, as written before a number: "fis-", "l-", "għall-".
JOINED = (
    r"(?:[Ll]|[tsdnrxżzċ]|[Ii][ltsdnrxżzċ]|[FfBb]l|(?:[FfBbTtMmSsDdLl][ia]|[Gg][ħh]a)[ltsdnrxżzċ]"
    r"|[Mm]ill|[Ll]ill|[Gg][ħh]all|[Bb][ħh]all)"
)
PREFIX = re.compile(rf"(?<![\w-])({JOINED})-$")
ELIDED = re.compile(r"(?<![\w'’])([FfBb])['’‘`´]$")
AFTER_PREFIX = (
    r"(?<=(?<![\w-])[Lltsdnrxżzċ]-)|(?<=(?<![\w-])[IiFfBb][ltsdnrxżzċ]-)|(?<=(?<![\w-])[A-Za-zħ][iaħh][altsdnrxżzċ]-)"
    r"|(?<=(?<![\w-])[MmLl]ill-)|(?<=(?<![\w-])[GgBb][ħh]a[ltsdnrxżzċ]-)|(?<=(?<![\w-])[GgBb][ħh]all-)"
)
START, END = rf"(?:(?<![\w/-])|{AFTER_PREFIX})(?<!\d[.,:])", r"(?![^\W_]|[.,:/-]\d)"
# A number: "1,200,000", "1 200 000", "1.200.000", "12", "7.5", "3,9".
N = (
    r"(?:[1-9]\d{0,2}(?:(?: \d{3}){1,6}(?!\d| \d)|(?:, ?\d{3}){1,6}(?!\d)|(?:\.\d{3}){2,6}(?!\d))(?:\.\d+)?"
    r"|\d+(?:[.,]\d+)?)"
)
LOWER, UPPER = "[a-zċġħżàèìòù]", "[A-ZĊĠĦŻ]"
DASH = r"\s?[-–—−]\s?"
TO = rf"(?:{DASH}|\s(?:sa|to|till)\s)"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_]|-[^\W\d_])"
SIGNS = "(?:" + longest_first(m for m in MONEY if not m[0].isalpha() or m.isupper() or m in {"Lm", "Eur", "Euro"}) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_]|-\w)"
PER_NAME = f"(?:{longest_first(PER)})" + r"(?!\w)"
UNIT = f"(?:{longest_first(UNITS)})" + rf"(?:(?<=[%％°º˚‰])(?!\w)|(?![^\W_]|[²³'’]|\.\w|/(?!{PER_NAME})\w|-\w))"
PERS = rf"(?:\s?/\s?({PER_NAME}|{LOWER}{{3,}}))?"
SHORT_STOP = r"(?:\.(?=\s+[a-zċġħż\d(]|\s?[-–/,;:)|?!]))?"
MONTH = "(?i:" + longest_first(MONTHS) + r")(?!\w)"
OF_MONTH = rf"(?:\s?(?i:ta)\s?['’‘`´]?\s?|\s?t['’]|[ .-]{{0,2}})({MONTH})"
YEAR = r"(?:(?:\.|,)?(?: ?tal-| |, ?|-)((?:1\d|20)\d\d)(?![\w%]|[.,/:-]\d))?"
CLOCK = r"([01]?\d|2[0-4])(?:[:.]([0-5]\d))?"
HALF = r"(?:\s?([AaPp])\.?\s?[Mm](?!\w)\.?)"
ROMAN = r"(?=[IVXLCDM])(M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))"
QUOTE = "['’´`‘]"
# The letters of the postal codes: "VLT 1117".
POSTAL = (
    r"(?:ATD|BBG|BKR|BML|BRG|BZN|CBD|CSP|DGL|FGR|FNT|FRN|GDJ|GHR|GZR|HMR|IKL|ISL|KKP|KKR|KRC|LQA|LXA|MDN|MFN|MGR|MLH"
    r"|MQB|MRS|MSD|MSK|MST|MTF|MXK|MXR|NDR|NXR|PBK|PLA|PTA|QLA|QML|QRD|RBT|SFI|SGN|SGW|SLM|SLC|SLZ|SNT|SPB|STJ|SVR|SWQ"
    r"|TRX|TXN|VCT|VLT|XBX|XGH|XJR|XLN|XRA|XRQ|XWK|ZBB|ZBG|ZBR|ZEB|ZRQ|ZTN)"
)

LABEL = after_word("label", r"[.:]? ?$")
IN_YEAR = after_word("year_near", r" ?$")
PHONE = after_word("phone_near", r"(?!\w)[^\n]{0,30}$")
CODE = after_word(
    "code_near", r"(?!\w)(?:[^\w\n]|\s(?:ta|tal|hu|huwa|hija|is|nru|numru|number|tiegħi|tiegħek)\b){0,5}$"
)
CLOCK_NEAR = after_word("clock_near", r"(?!\w)[^.!?\n]{0,40}$")
SCORE = after_word("score_near", r"(?!\w)[^.!?\n]{0,40}$")
RATED = after_word("rated", r"(?!\w)[^.!?\n]{0,25}$")
KING = re.compile(rf"(?<!\w)(?:{longest_first(DATA['kings'])}) $")
ROMAN_NEAR = re.compile(
    r"(?i)(?<!\w)(?:sekl[ui]|kapitolu|kap\.?|volum|vol\.?|titolu|tip|grad|fażi|parti|anness|skeda|taqsima|att|nru\.?|numru"
    r"|livell|stadju|klassi|grupp|artikolu|art\.?|gwerra dinjija|konċilju vatikan|vatikan|dinastija|formula) $"
)
SECTION = re.compile(
    r"(?i)(?<!\w)(?:verżjoni|version|ver\.?|v\.?|android|ios|windows|bluetooth|usb|firmware|wifi|web|punt|fig\.?|figura"
    r"|tabella|kap\.?|kapitolu|sezzjoni|taqsima|paragrafu|artikolu|klawżola) ?$"
)
CALLED = re.compile(
    r"(?i)(?:[cċ]emp\w*|[cċ]empl\w*|numru\w*|emerġenz\w*|emergenz\w*|telefon\w*|helpline|\bcall)[^!?\n\d]{0,25}$"
)
BETWEEN = re.compile(r"(?i)(?<!\w)bejn (?:il-|l-|is-|it-|id-)?$")
HOUSE = re.compile(r"(?i)(?<!\w)(?:triq|sqaq|pjazza|misraħ|nru\.?|numru|flat|blokk|bieb|dar)(?!\w)[^,;!?\n\d]{0,40}$")
INCHES = re.compile(
    r"(?i)(?:tv|televi\w*|monitor\w*|skrin\w*|screen\w*|display\w*|laptop\w*|roti|rims|alloys|led|smart|rot[ai]\b|dixx|disc\b|pizez|pizza)"
)
RATIO = re.compile(r"(?i)(?:skala|proporzjon\w*|ratio|format\w*|taħlita)[^.!?\n]{0,25}$")
RACE_OF = re.compile(r"(?i)\d ?(?:km|kilometri|m|metri) f['’]$")
RACE = re.compile(r"(?i)(?<!\w)(?:rekord|ħin ta['’]|f'ħin ta['’]|time of|kronometr\w*|maratona)(?!\w)[^.!?\n\d]{0,25}$")
ON_THE_WAY = re.compile(r"(?i),? (?:mixja|bil-(?:mixi|karozza|linja)|bir-rota|sewqan|walk|drive|by car)")
MEETING = re.compile(r"(?i)(?<!\w)\w*(?:ltaq|ftiehm|fthiem)\w*[^.!?\n\d]{0,20}$")
PLACED = re.compile(
    r"(?i)(?<!\w)(?:wasal\w*|[ġg]ie|[ġg]iet|[ġg]ew|spiċċa\w*|spicca\w*|kklassifik\w*|ikklassifik\w*|klassifik\w*|tela['’]|telgħet"
    r"|poġġ\w*|(?:ji|ti)nsab\w*|qiegħed|qiegħda|baqa['’]|baqgħet) i?[tdlsrn]-$"
)
ONE_AFTER = re.compile(
    r"(?i)(?:(?<![\w-])(?:sodda(?: ta['’] [^\W\d]+| (?:king|queen|double|single)(?:-size)?)?"
    r"|kamra tas-sodd|pillola|pirmla|kapsula|qatra|mgħarfa|kuċċarina|injezzjoni|branda"
    r"|benniena|kamra tal-banju|persuna|darba|siegħa|minuta|sena|ġurnata|ġimgħa)"
    r"|(?<!\w)(klijent|bunk bed|xahar|jum|lejl)) $"
)
# The past and the present of many: "19 telqu", "5 jgħidu".
VERB_END = re.compile(r"\w+(?:[^djlnrtvz]u|(?<![nrdzl]j)(?<!ent)(?<!tt)(?<!tr)u|ew|aw|hom|ha|x)|(?:j|t|n)[^aeiou]\w+u")
SINGULAR_END = re.compile(
    r"\w+(?:joni|zzjoni|ment|ur|ju|la|ta|na|ra|sa|ża|da|ba|ja|ħa|ġa|ka|ma|pa|fa|ga|va|wa|ċa|xa|għa|tà)"
)
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "minus")
    | dict.fromkeys("xX×*·", "għal")
    | dict.fromkeys("÷/:", "diviż bi")
    | {"+": "plus", "=": "ugwali għal", "≈": "madwar", ">": "akbar minn", "<": "iżgħar minn"}
    | {"≥": "akbar minn jew ugwali għal", "≤": "iżgħar minn jew ugwali għal"}
)
SITES = r"(?:mt|com|org|net|eu|info|gov|co|uk|pdf|docx?|xlsx?|jpg|png|exe|mp[34]|zip|html?|php)"
ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
SPLIT = re.compile(r"[.!?|]\s|[\"“”„»«\n]")


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def from_roman(digits: str) -> int:
    values = [ROMAN_VALUES[digit] for digit in digits]
    return sum(-v if v < max(values[at:]) else v for at, v in enumerate(values))


def like(written: str, said: str) -> str:
    """The words with a capital where the writer had one."""
    return said[0].upper() + said[1:] if written[0].isupper() else said


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS})", text))


def line_of(m: re.Match[str]) -> str:
    text, start, end = m.string, m.start(), m.end()
    first = max(text.rfind("\n", 0, start) + 1, start - 300)
    last = text.find("\n", end, end + 300)
    return text[first : last if last >= 0 else end + 300]


def is_english(m: re.Match[str]) -> bool:
    """Whether a place stands in an English line, or in an English sentence of a Maltese one."""
    if PREFIX.search(before(m)):
        return False
    if is_english_line(line_of(m)):
        return True
    around = f"{SPLIT.split(before(m))[-1]} | {SPLIT.split(m.string[m.end() : m.end() + 80])[0]}"
    known, own, _ = weighed(around)
    return known > 2 and known > 2 * own


@lru_cache(maxsize=512)
def weighed(text: str) -> tuple[int, int, int]:
    """How many words of a text are English, how many are Maltese, and how many there are."""
    text = re.sub("(?i)check-?(?:in|out)", "", text)
    words = [word.lower() for word in re.findall(r"(?<![\w.@/'’])[^\W\d_]+(?![\w@]*[@.]\w)", text)]
    known = [word for word in words if word in ENGLISH_WORDS]
    own = sum(word not in ENGLISH_WORDS and (word in MALTESE or bool(re.search("[ċġħż]", word))) for word in words)
    telling = len(known) > 3 or any(word not in ENGLISH["shared"] for word in known)
    return len(known) if telling else 0, own, len(words)


def is_english_line(line: str) -> bool:
    known, own, words = weighed(line)
    # The only Maltese word may be the "u" of an "&".
    if own and own == len(re.findall(r"(?<!\S)u(?!\S)", line)):
        return known > 2
    return not own and known * 5 >= words and known >= (1 if words < 3 else 2)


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
    whole, _, decimals = re.sub(r"[, ]+(?=\d{3}(?!\d))", "", written).replace(",", ".").partition(".")
    if len(whole) > 9 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    if year[1:3] == "00":
        return english(int(year))
    tail = int(year[2:])
    return (
        f"{english(int(year[:2]))} {'hundred' if not tail else f'oh {english(tail)}' if tail < 10 else english(tail)}"
    )


def small(number: int, kind: str) -> str:
    """The words under 1000. The kind is "" for a number alone, "n" before a noun, "t" before a short plural."""
    hundreds, rest = divmod(number, 100)
    if hundreds:
        name = "mitt" if kind and not rest else "mija"
        said = {1: name, 2: "mitejn"}.get(hundreds) or f"{BEFORE[hundreds]} {name}"
        return said + (f" u {small(rest, kind)}" if rest else "")
    if rest <= 10:
        return {"": ALONE, "n": BEFORE, "t": SHORT}[kind][rest]
    if rest < 20:
        return TEENS[rest - 11] + ("-il" if kind else "")
    return (f"{ALONE[rest % 10]} u " if rest % 10 else "") + TENS[rest // 10 - 2]


def is_few(number: int) -> bool:
    """Whether the noun after a number is a plural: after 2 to 10, 102 to 110 and so on."""
    return 2 <= number % 100 <= 10 or number == 0


def count(number: int, kind: str = "") -> str:
    if number >= 10**12:
        return spell(str(number))
    for size, one, many in ((10**9, "biljun", "biljuni"), (10**6, "miljun", "miljuni"), (1000, "elf", "elef")):
        if number < size:
            continue
        top, rest = divmod(number, size)
        tail = top % 100
        if top == 1:
            said = one
        elif size == 1000 and tail <= 2 and tail:
            said = (f"{small(top - tail, '')} u " if top > 2 else "") + ("elf" if tail == 1 else "elfejn")
        else:
            said = f"{small(top, 't' if size == 1000 else 'n')} {many if is_few(top) else one}"
        if not rest:
            return said
        # "Elf disa' mija u tmienja u tmenin", but "elf u disa' mija".
        return f"{said}{' u ' if rest < 100 or not rest % 100 or rest % 1000 == 0 else ' '}{count(rest, kind)}"
    return small(number, kind)


def spell(digits: str) -> str:
    return " ".join(ALONE[int(digit)] for digit in digits if digit.isdigit())


def nth(number: int) -> str:
    """The ordinal without its article."""
    return NTH[number - 1] if 1 <= number <= 10 else count(number)


def begins_with_vowel(said: str) -> bool:
    return bool(re.match("(?i)[aeiouàèìòùh]|għ", said))


def with_article(written: str, said: str, after_vowel: bool = False) -> str:
    """The words with the article of the writer in the shape that they ask for: "fis-" and "elfejn" are "fl-elfejn"."""
    low = written.lower().replace("gh", "għ").replace("bh", "bħ")
    stem = re.sub("(?:ll|[ltsdnrxżzċ])$", "", low)
    short = len(low) == 1 and after_vowel
    first = said[0].lower()
    if stem in {"", "i"}:
        stem = "" if short or begins_with_vowel(said) else "i"
    elif stem in {"f", "b", "fi", "bi"}:
        stem = stem[0] if begins_with_vowel(said) else f"{stem[0]}i"
    end = first if first in SUN else "ll" if stem in {"għa", "mi", "li", "bħa"} else "l"
    return like(written, f"{stem}{end}-") + said


def elided(written: str, said: str) -> str:
    """The "f'" and "b'" before a number: "f'ħames", but "fi tliet"."""
    cluster = re.match("(?i)(?!għ)[^aeiou'][^aeiou']", said)
    return f"{written}i {said}" if cluster else f"{written}'{said}"


def by(said: str) -> str:
    return elided("b", said)


def is_of_month(m: re.Match[str]) -> bool:
    return bool(re.match(rf"{OF_MONTH}| ta['’]? (?:fil|wara|nofs)", after(m)))


def plain(word: str) -> str:
    return word.lower().replace("’", "'")


def noun_kind(text: str, number: int) -> tuple[str, bool]:
    """The kind of the count before a text, "" where no noun follows, and whether the noun is a known one."""
    found = re.match(r" ?([^\W\d_]+['’]?)(?![-@]|\.[a-zċġħż\d]|[^\W\d])", text)
    if not found:
        return "", False
    word, low = found[1], plain(found[1])
    if low in PLURAL or low in SINGULAR:
        return "t" if low in DATA["t_nouns"] and 3 <= number % 100 <= 10 else "n", True
    if re.fullmatch("[A-Z]{2,}s", word):
        return "n", False
    if low in STOP or (low[-1] == "'" and number > 10) or len(low) < 3 or word[0].isupper() or VERB_END.fullmatch(low):
        return "", False
    return "n", is_few(number) and low.endswith("iet")


def one_with(text: str) -> tuple[str, int] | None:
    """The noun after "1" with its "one" behind it: "1 kamra" is "kamra waħda"."""
    found = re.match(r" ?([^\W\d_]+)(?![-@\w'’]|\.[a-zċġħż\d])", text)
    if not found:
        return None
    word, low = found[1], plain(found[1])
    known = low in SINGULAR
    if not known and (low in STOP or len(low) < 4 or word[0].isupper() or not re.search("(?:a|joni)$", low)):
        return None
    return f"{word} {one_of(low)}", found.end()


def one_of(noun: str) -> str:
    feminine = noun in DATA["feminine_one"] or (noun[-1] in "aà" and noun not in DATA["masculine_one"])
    return "waħda" if feminine or noun.endswith("joni") else "wieħed"


class Rules(Steps):
    # Hyphens that do not break a line, and the apostrophe of Unicode's table.
    signs: ClassVar[dict[int, str]] = {0x2010: "-", 0x2011: "-", 0x02BC: "'"}

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        for what, by_step in self._english():
            yield what, lambda m, by_step=by_step: by_step(m) if is_english(m) else None
        yield from self._ordinals()
        yield from self._laws()
        yield from self._dates()
        yield from self._times()
        yield from self._shares()
        yield from self._money_steps()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def prepare(self, text: str) -> str:
        text = super().prepare(text)
        # "ta '60 km", "f '5" of translated pages, "fis- 26", "fil 5" and "fl -2014" of quick typing.
        text = re.sub(r"(?<![\w'’])([Tt]a|[FfBbTt])\s['’‘] ?(?=[\d€$£])", r"\1' ", text)
        text = re.sub(r"(?<![\w'’])([FfBb])' (?=[\d€$£])", r"\1'", text)
        text = re.sub(
            r"(?<![\w'’-])((?!tat )(?:[Ff]i|[Bb]i|ta|ma|[Ss]a|[Mm]i)[ltsd]|[Gg][ħh]a[tsd]|[Ff]l|[Mm]ill|[Gg][ħh]all)"
            r"(?: ?- ?| )(?=\d)",
            r"\1-",
            text,
        )
        text = re.sub(r"(?<=\d) ?[-–] ?il[- ](?=\w)", "-il ", text)
        text = re.sub(r"(?i)(?<!\w)(tel|mob)\.(?=n[ru])", r"\1. ", text)
        # "Dr Joanne", "20m' il bogħod", "Studio33m2".
        text = re.sub(rf"(?<!\w)Dr\.? (?=(?:{longest_first(DATA['women'])})(?!\w))", "Dottoressa ", text)
        text = re.sub(r"(?<=\d)( ?k?m)['’‘] ?(?=il bogħod)", r"\1 '", text)
        text = re.sub(r"(?<=[a-zċġħż]{3})(?=\d+ ?m[2²](?!\w))", " ", text)
        text = re.sub(r"(?<=\d)M(?=[2²](?!\w))|(?<=\d\d )M(?=[2²](?!\w))", "m", text)
        return re.sub(r"[^\n]* u [^\n]*", self._ampersands, text)

    @staticmethod
    def _ampersands(m: re.Match[str]) -> str:
        """The "&" of an English line, which is "u" by now. "See u" and "u are" have the "you" of chats."""
        if len(m[0]) > 2000 or not is_english_line(m[0]):
            return m[0]
        if re.search(rf"(?i)(?<!\w)(?:{longest_first(ENGLISH['before_you'])}) u ", m[0]):
            return m[0]
        return re.sub(rf"(?i)(?<=\S) u (?!(?:{longest_first(ENGLISH['after_you'])})\b)", " and ", m[0])

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """The places with the article before them, which goes with the first sound of the number."""
        out: list[Found] = []
        for place in super().joined(text, places):
            ahead = rules.ahead(text, place.start)
            free = out[-1].end if out else 0
            if (found := PREFIX.search(ahead)) and place.said[:1].isalpha():
                follows_vowel = re.search(r"[aeiouàèìòù]['’]? $", ahead[: found.start()]) is not None
                start, said = place.start - len(found[0]), with_article(found[1], place.said, follows_vowel)
            elif (found := ELIDED.search(ahead)) and place.said[:1].isalpha():
                start, said = place.start - len(found[0]), elided(found[1], place.said)
            else:
                start, said = place.start, place.said
            if start < free:
                start, said = place.start, place.said
            gap = text[free:start]
            # The stop of "Nru. 5" ends no sentence.
            if out and (not gap or (gap == " " and text[free - 1] == "." and out[-1].said[-1:] != ".")):
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + gap + said)
            else:
                out.append(place._replace(start=start, said=said))
        return out

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{SITES}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?![\w])(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0] or m[0]) else None,
        )
        yield (
            r"(?<![\w/])24 ?/ ?7(?![\w/]| ?/)",
            lambda m: "twenty-four seven" if is_english(m) else "erbgħa u għoxrin fuq sebgħa",
        )
        yield r"</?[A-Za-z][^<>\n]{0,80}>|(?<![^\W_])[0-9a-f]{16,}(?![^\W_])", lambda m: m[0]
        # "Fl-Atti k1, v8".
        yield (
            r"(?<!\w)k\.? ?(\d{1,3}), ?v\.? ?(\d{1,3})(?![\w-])",
            lambda m: f"kapitlu {count(int(m[1]))}, vers {count(int(m[2]))}",
        )
        yield (
            r"(?<!\w)([1-3]) ?(Kor|Tim|Sam|Slat|Pt|Ġw|Tess?)\.? (\d{1,3}) ?[,:] ?(\d{1,3})(?:[-–](\d{1,3}))?(?!\w)",
            self._letter,
        )
        yield (
            rf"(?<![\w.'’-])((?i:{longest_first(BIBLE)})|S)\.? (\d{{1,3}})(?: ?[,:] ?(\d{{1,3}})(?:{DASH}(\d{{1,3}}))?)"
            + END,
            self._verse,
        )
        yield (
            (
                r"(?<!\w)([1-3]) ?(Korintin|Timotju|Samwel|Slaten|Pietru|Ġwann|Kronaki|Tessalonikin) "
                r"(\d{1,3}) ?[,:] ?(\d{1,3})(?:[-–](\d{1,3}))?(?!\w)"
            ),
            self._letter,
        )
        # "Ġwanni 14,1-4", "Ġożwè 1:8".
        yield (
            rf"(?<![\w-])({longest_first(DATA['books'])}) (\d{{1,3}})[,:](\d{{1,3}})(?:{DASH}(\d{{1,3}}))?" + END,
            self._verse,
        )
        yield r"<3+(?!\d)|(?<=\s)8-?[>)](?=\s|$)", lambda m: m[0]
        yield r"(?<!\w)[BP]2[BCP](?!\w)", lambda m: f"{m[0][0]} to {m[0][2]}"

    @staticmethod
    def _letter(m: re.Match[str]) -> str:
        names = {"Kor": "Korintin", "Tim": "Timotju", "Sam": "Samwel", "Slat": "Slaten", "Pt": "Pietru", "Ġw": "Ġwann"}
        article = {"1": "l-Ewwel", "2": "it-Tieni", "3": "it-Tielet"}[m[1]]
        verses = f"{count(int(m[3]))}, {count(int(m[4]))}" + (f" sa {count(int(m[5]))}" if m[5] else "")
        return f"{article} {names.get(m[2], 'Tessalonikin' if m[2][:4] == 'Tess' or m[2] == 'Tes' else m[2])} {verses}"

    @staticmethod
    def _verse(m: re.Match[str]) -> str | None:
        low = m[1].lower()
        if m[1][0].islower():
            return None
        name = m[1] if m[1] in DATA["books"] else BIBLE.get(low, "Salm")
        last = f" sa {count(int(m[4]))}" if m[4] else ""
        return f"{name} {count(int(m[2]))}, {count(int(m[3]))}{last}"

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<!\w)MT\d\d ?[A-Z]{4}(?: ?[A-Z0-9]){23}(?!\w)",
            lambda m: ", ".join(
                " ".join(spell(sign) if sign.isdigit() else sign for sign in m[0].replace(" ", "")[at : at + 4])
                for at in range(0, 31, 4)
            ),
        )
        yield r"(?<![\w*#])\*[\d*#]+#(?!\w)|(?<![\w*#.,])\*\d{3,5}(?![\w*#])", lambda m: self._dial(m[0])
        # A bank card, the code of a product and two telephones side by side.
        yield r"(?<![\w-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)", lambda m: self._groups(m[0])
        yield (
            r"(?<![\w-])([A-Z]{1,3})-(\d{5,}(?:-\d{1,4})?)(?![\w-])",
            lambda m: f"{m[1]} {', '.join(self._groups(part) for part in m[2].split('-'))}",
        )
        yield r"(?<=(?<![\d ])[279]\d{3} \d{4}) (?=[279]\d{3} \d{4}(?![\w-]| \d))", lambda _: ", "
        yield r"(?<=^[279]\d{3} \d{4}) (?=[279]\d{3} \d{4}(?![\w-]| \d))", lambda _: ", "
        yield rf"(?<![\w-])({POSTAL}) (\d{{4}})" + END, lambda m: f"{m[1]} {spell(m[2])}"
        # Identity cards: "0123456M".
        yield START + r"(0\d{3,6}) ?([MGAPLHBZ])(?!\w)", lambda m: f"{self._groups(m[1])} {m[2]}"
        yield (
            rf"{START}(?:{longest_first(DATA['helplines'])}){END}(?! \d)",
            lambda m: spell(m[0]) if CALLED.search(before(m)) and not is_unit(after(m)) else None,
        )
        yield (
            (
                r"(?<![\w.,/+-])(?<!\d )\(?(?:\+|00(?=[1-9]))\s?(356|1|7|\d\d\d?)\)?[ .-]{0,2}"
                r"((?:\(0\))?[ .-]?\d(?:[ .()/-]?\d){6,11})(?!\w)"
            ),
            lambda m: f"plus {self._digits(m, m[1])}, {self._digits(m, m[2].replace('(0)', ''))}",
        )
        # "7912 3456", "21 234 567", "99-123456" are Maltese numbers.
        yield (
            START
            + r"(?:[279]\d{3}[ .-]?\d{4}|[279]\d[ .-]\d{3}[ .-]\d{3}|[279]\d[ .-]\d{6}|[279]\d(?: \d\d){3})"
            + END,
            lambda m: (
                None
                if is_unit(after(m)) or noun_kind(after(m), 99)[1] or re.search(r"[€$£] ?$", before(m))
                else self._digits(m, m[0])
                if m[0].isdigit() or PHONE.search(before(m)) or (m[0][4:5] == " " and int(m[0][:4]) > 2099)
                else None
            ),
        )
        yield (
            START + r"\d+(?:[ .-]\d+){0,8}(?!\w|[.,:/-]\d)",
            lambda m: (
                self._digits(m, m[0])
                if ((CODE.search(before(m)) and len(m[0]) > 3) or (PHONE.search(before(m)) and len(m[0]) > 5))
                and not is_unit(after(m))
                and not re.search(r"[€$£] ?$", before(m))
                and not noun_kind(after(m), 99)[1]
                and not re.fullmatch(r"\d\d?[.-]\d\d?[.-]\d{4}|\d{4}-\d\d-\d\d|(?:19|20)\d\d-(?:19|20)?\d\d", m[0])
                else None
            ),
        )

    def _english(self) -> Iterable[Step]:
        names = ENGLISH["months"]

        def date(day: str, month: str, year: str | None) -> str | None:
            said = f"{names[MONTHS[month.lower()] - 1]} {english(int(day), nth=True)}"
            return said + (f", {english_year(year)}" if year else "") if is_date(day) else None

        def clock(m: re.Match[str]) -> str:
            hour, minutes = int(m[1]), int(m[2] or 0)
            half = m[3].upper() if m[3] else "P" if hour > 12 else ""
            said = english(hour - 12 if hour > 12 else hour)
            said += f" {'oh ' if minutes < 10 else ''}{english(minutes)}" if minutes else ""
            return said + (f" {half}M" if half else "" if minutes else " o'clock")

        def decade(m: re.Match[str]) -> str:
            if m[2] in {"100", "1000"}:
                return {"100": "hundreds", "1000": "thousands"}[m[2]]
            tens = re.sub("y$", "ies", english(int(m[2][-2:]))) if m[2][-2:] != "00" else "hundreds"
            return f"{english(int(m[2][:2]))} {tens}" if len(m[2]) == 4 else tens

        def amount(m: re.Match[str]) -> str:
            said, unit = english_number(m[1]), ENGLISH["units"].get(m[2] or "", "")
            if unit.endswith("s") and (m[1] == "1" or re.match(r" (?:walk|drive|ride|journey|trip|stroll)", after(m))):
                unit = unit[:-1]
            return f"{said}{' plus' if m[3] else ''}{f' {unit}' if unit else ''}"

        year = r"(?:,? ?(1[5-9]\d\d|20\d\d)(?!\d|[.,:]\d))?"
        yield rf"(?<!\w)({MONTH})\.? (\d\d?)(?:st|nd|rd|th)?(?!\d){year}", lambda m: date(m[2], m[1], m[3])
        yield START + rf"(\d\d?)(?:st|nd|rd|th)? (?:of )?({MONTH})\.?{year}", lambda m: date(m[1], m[2], m[3])
        yield START + rf"([01]?\d|2[0-3]):([0-5]\d){HALF}?(?!\w|[.,:]\d)", clock
        yield START + rf"(1[0-2]|[1-9])()?{HALF}", clock
        yield (
            START + r"([01]?\d|2[0-3])\.([03]0)()(?=\s*(?:$|[a-z,.;)]))",
            lambda m: clock(m) if len(m[1]) == 2 else None,
        )
        yield (
            rf"{START}(\d\d?)[\"”″](?= ?(?i:tv|television|monitor|screen|display|laptop|pizza))",
            lambda m: f"{english(int(m[1]))} inch",
        )
        yield rf"(?:{START}|(?<=\s)(['’]))((?:1\d|20)?\d0|1000)['’]?s(?!\w)", decade
        yield START + r"((?:1[1-9]|20)\d\d)" + END, lambda m: english_year(m[1])
        yield (
            START + r"((?:1[1-9]|20)\d\d)[-–]((?:1[1-9]|20)\d\d)" + END,
            lambda m: f"{english_year(m[1])} to {english_year(m[2])}",
        )
        yield START + r"(\d\d?)[-–](\d\d?)" + END, lambda m: f"{english(int(m[1]))} to {english(int(m[2]))}"
        yield (
            rf"(?<!\w)({longest_first(ENGLISH['money'])})\s?({N})" + END,
            lambda m: f"{english_number(m[2])} {ENGLISH['money'][m[1]]}",
        )
        yield (
            rf"{START}({N})(?:\s?({longest_first(ENGLISH['units'])})(?!\w)|(\+))?(?!\w|[/.,:]\d)",
            amount,
        )

    def _ordinals(self) -> Iterable[Step]:
        yield START + r"(\d{1,4})(?:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        # "It-3 et", "l-1wel", "it-2ni".
        yield (
            START + r"(\d{1,2})(?: ?[-–]? ?(?:et|wel|el|ni|ieni|ielet)|a['’])(?!\w)",
            lambda m: self._with_nth(m, int(m[1])) if int(m[1]) else None,
        )
        # "Il-5 darba", "it-3 edizzjoni".
        yield (
            rf"(?:{AFTER_PREFIX})(\d\d?)(?= ([^\W\d_]+)(?![-\w]))",
            lambda m: nth(int(m[1])) if 1 <= int(m[1]) <= 10 and self._is_singular(m[2]) else None,
        )
        # "Ġiet it-2", "ħu t-3 b'xejn".
        yield (
            rf"(?:{AFTER_PREFIX})([1-9]|10)(?=( b'xejn)?)" + END,
            lambda m: (
                nth(int(m[1]))
                if m[2] or (PLACED.search(before(m)) and not noun_kind(after(m), 5)[1] and not is_of_month(m))
                else None
            ),
        )
        yield (
            rf"(?<=\w ){ROMAN}(?![\w'’&-]|\.\w)",
            lambda m: self._king(m) if m[1] and KING.search(before(m)) else None,
        )

    @staticmethod
    def _is_singular(word: str) -> bool:
        low = plain(word)
        if word[0].isupper() and low in DAYS and len(low) > 3:
            return True
        return low not in PLURAL and low not in STOP and (low in SINGULAR or bool(SINGULAR_END.fullmatch(low)))

    @staticmethod
    def _with_nth(m: re.Match[str], number: int) -> str:
        said = nth(number)
        return said if PREFIX.search(before(m)) else with_article("il", said)

    @staticmethod
    def _king(m: re.Match[str]) -> str | None:
        """The number of "Pawlu II" is "it-Tieni", after a vowel "t-Tieni"."""
        if re.match(r"\.(?:,|\s*[a-zċġħż])", after(m)):
            return None
        said = nth(from_roman(m[1]))
        return with_article("l", like("A", said), re.search("[aeiouò] $", before(m)) is not None)

    def _dates(self) -> Iterable[Step]:
        days = longest_first(DAYS)
        # "Tne-Ġim 9:00".
        yield (
            rf"(?<![\w.-])((?i:{days}))\.?({DASH})((?i:{days}))\.?(?![-.\w])",
            lambda m: (
                f"{like('A', DAYS[m[1].lower()])} sa{self._short_article(DAYS[m[3].lower()])}"
                if m[1][0].isupper() and m[3][0].isupper()
                else None
            ),
        )
        # "Ġim 9:00", "Sib. 10", "it-Tn.".
        yield (
            (
                rf"(?:(?<![\w.'’-])|{AFTER_PREFIX})(?:(Tne?|Tli?|Erb|Ħam|Ġim|Sib|Ħad)\.(?=\s\d|\s?[,;)]|\s*$|\s{LOWER})"
                rf"|(Tne?|Tli?|Erb|Ħam|Ġim|Ħad)(?=\s\d\d?(?:[,;)/:.]|\s*$|\s(?:{MONTH}|ta['’]))))"
            ),
            lambda m: (
                name.partition("-")[2]
                if (name := DAYS[(m[1] or m[2]).lower()]) and PREFIX.search(before(m))
                else like("A", name)
            ),
        )
        # "Ott 9", "Awwissu 15".
        yield (
            (
                r"(?<![\w-])(Jan|Jannar|Frar|Feb|Apr|Ġunju|Ġun|Lulju|Lul|Awwissu|Aww|Settembru|Sett|Ottubru|Ott|Novembru|Nov"
                r"|Diċembru|Diċ)\.? ([1-9]|[12]\d|3[01])(?!,? ?(?:19|20)\d\d)(?=[,;)]|\.?\s*$|\.\s)"
            ),
            lambda m: f"{self._day_of(m, m[2])} ta' {self._month(m[1])}",
        )
        # "31.12: magħluq".
        yield (
            START + r"(2[5-9]|3[01])\.(0[1-9]|1[0-2])(?=:\s)",
            lambda m: self._date(m[1], m[2]),
        )
        # "2024-05-31", "15.03.2024", "Ġunju-18-2020".
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?=T\d|" + END + ")",
            lambda m: self._date(m[4], m[3], m[1]),
        )
        yield (
            START + rf"(\d\d?)(?:[/.](\d\d?)\.?)?(?:[/.]\d{{2,4}})?{DASH}(\d\d?)([/.])(\d\d?)\4(\d{{4}}|\d\d)" + END,
            self._date_range,
        )
        yield (
            START + r"(\d\d?)\s?([/.-])\s?(\d\d?)\s?\2\s?((?:1[5-9]|20)\d\d)(?!\d|[.,-]\d)",
            lambda m: self._date(m[1], m[3], m[4]) or self._date(m[3], m[1], m[4]),
        )
        yield (
            START + r"(\d\d?)([/.-])(\d\d?)\2(\d\d)" + END,
            lambda m: None if SECTION.search(before(m)) else self._date(m[1], m[3], m[4]),
        )
        yield (
            START + r"(\d\d?)[/.](\d\d?)" + END,
            lambda m: (
                self._date(m[1], m[2])
                if int(m[1]) > 12 >= int(m[2]) > 0 and "/" in m[0] and len(m[2]) == 2 and is_date(m[1])
                else self._date(m[1], m[2])
                if (
                    len(m[2]) == 2
                    or ("/" in m[0] and int(m[1]) > 12)
                    or re.search(r"(?i)(?:sibt|ħadd|tnejn|tlieta|erbgħa|ħamis|ġimgħa),? $", before(m))
                )
                and not is_unit(after(m))
                and re.search(
                    r"(?i)(?<!\w)(?:data|nhar|dalgħodu|illum|għada|sibt|ħadd|tnejn|tlieta|erbgħa|ħamis|ġimgħa)"
                    r"[ :,(]{1,3}(?:i?[ltds]-)?$|(?<!\w)(?:fi[tsld]|sa[tsld]|mi[tsld]|mill)-$",
                    before(m),
                )
                and not (m[0][-3] == "." and int(m[1]) < 13 and CLOCK_NEAR.search(before(m)))
                else None
            ),
        )
        yield (
            START + r"(0[1-9]|1[0-2])[/-]((?:19|20)\d\d)" + END,
            lambda m: f"{self.language.months[int(m[1]) - 1]} {count(int(m[2]))}",
        )
        yield (
            START + rf"(\d\d?)(?:st|nd|rd|th)?({DASH}| u | sa |, |/)((?:[ltsdi]{{1,2}}-)?)(\d\d?){OF_MONTH}\.?{YEAR}",
            self._two_days,
        )
        yield (
            START + rf"(\d\d?)(?:st|nd|rd|th)?{OF_MONTH}(?:\.(?=\s*[a-zċġħż\d(]))?{YEAR}",
            lambda m: (
                f"{self._day_of(m, m[1])} ta' {self._month(m[2])}{self._of(m[3])}"
                if is_date(m[1]) and self._is_month(m, m[2])
                else None
            ),
        )
        # "Marzu 24, 2021", "April 5".
        yield (
            rf"(?<![\w-])({MONTH})\.?[ -](\d\d?)(?:st|nd|rd|th)?(?![\w%]|[.,:/]\d)(?:,? |-)((?:19|20)\d\d)(?!\w|,\d)",
            lambda m: (
                f"{count(int(m[2])) if int(m[2]) > 1 else 'l-ewwel'} ta' {self._month(m[1])}{self._of(m[3])}"
                if is_date(m[2])
                else None
            ),
        )
        yield (
            (
                r"(?<![\w-])((?i:jan|frar?|feb|apr|ġun|gun|jun|lul|jul|aww|aug|sett?|sept?|ott|oct|nov|di[cċ]|dec))"
                r"(?:\.|(?=[ -]))[ -]?(?=(?:19|20)\d\d(?!\d))"
            ),
            lambda m: f"{self._month(m[1])} ",
        )
        # "Is-snin '90", "fis-snin 90".
        yield rf"(?<!\w){QUOTE}(\d\d)s?(?![\w'’´])", lambda m: count(int(m[1]))
        yield (
            START + r"(\d\d)/(\d\d)" + END,
            lambda m: (
                f"{count(int(m[1]))}, {count(int(m[2]))}"
                if int(m[2]) == int(m[1]) + 1
                and re.search(r"(?i)(?<!\w)(?:i?staġun|sena (?:skolastika|akkademika)) $", before(m))
                else None
            ),
        )
        yield START + r"((?:1[1-9]|20)\d\d)\s?([-–/])\s?(\d\d(?:\d\d)?)(?![^\W_]|[.,:/]\d|-\w)", self._years
        yield (
            START + r"((?:19|20)?\d0)['’]?s(?!\w)",
            lambda m: ("" if PREFIX.search(before(m)) else "snin ") + count(int(m[1])),
        )

    def _laws(self) -> Iterable[Step]:
        # "2004/23/KE", "(UE) 2016/679", "L.N. 45/2020", "PA/01234/21".
        yield (
            START + r"((?:19|20)\d\d)/(\d{1,4})(?:/([A-Z]{2,4}))?(?!\w|/\d)(?!-\d)",
            lambda m: (
                f"{count(int(m[1]))}, {count(int(m[2]))}{f', {m[3]}' if m[3] else ''}"
                if m[3]
                or len(m[2]) > 2
                or re.search(r"(?i)(?:regolament|direttiva|deċiżjoni|\)) (?:nru\.? )?$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d\d)/(\d{1,4})/([A-Z]{2,4})(?!\w)",
            lambda m: f"{count(int(m[1]))}, {count(int(m[2]))}, {m[3]}",
        )
        # "Artikolu 14(2)(a)".
        yield r"(?<=[\d)])\((?=(?:\d{1,3}|[a-z]{1,4})\))", lambda _: " ("
        yield (
            START + r"(\d{1,5})\s?/\s?((?:19|20)\d\d)(?![a-z\d_]|[.,/]\d)",
            lambda m: (
                f"{count(int(m[1]))} tal-{count(int(m[2]))}"
                if len(m[1]) != 2 or int(m[1]) > 12 or m[1][0] != "0"
                else None
            ),
        )

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d\d?):([0-5]\d)[.,](\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._lasting(m[1], 'min')} u {self._decimal(f'{int(m[2])}.{m[3]}')} sekondi",
        )
        yield (
            r"(?:" + START + r"|(?<=\dT))([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)(?!\d)(?:Z|[+]\d\d:?\d\d)?(?!\w)",
            lambda m: (
                f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} u {self._lasting(m[3], 'sec')}"
                if len(m[1]) == 1
                else self._with_seconds(self._hour(m, m[1], m[2], None), m[3])
            ),
        )
        yield r"(?<=\d)T(?=\d\d:\d\d)|(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        yield (
            START + CLOCK + HALF + "?" + TO + CLOCK + HALF + rf"?(?![\w%]|[.,:/]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            self._time_range,
        )
        yield (
            START + r"([01]?\d|2[0-4])(?:[:.]([0-5]\d))?" + HALF,
            lambda m: self._hour(m, m[1], m[2], m[3]) + self._end(m),
        )
        yield (
            START + r"(\d\d?):([0-5]\d)" + END,
            lambda m: (
                f"{self._lasting(m[1], 'min')} u {self._lasting(m[2], 'sec')}"
                if RACE.search(before(m)) or (int(m[1]) > 24 and RACE_OF.search(before(m)))
                else None
            ),
        )
        yield (
            START + r"([01]?\d|2[0-4]):([0-5]\d)" + END,
            lambda m: (
                f"{count(int(m[1]))} għal {count(int(m[2]))}"
                if RATIO.search(before(m)) and not PREFIX.search(before(m))
                else self._hour(m, m[1], m[2], None)
            ),
        )
        yield (
            START + r"([01]?\d|2[0-4])\.([0-5]\d)" + rf"(?![\w%]|[.,:/-]\d|\.? ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: self._hour(m, m[1], m[2], None) if self._is_pointed_hour(m) else None,
        )
        # "Issa 2 ta' filgħodu".
        yield (
            r"(?<![\w.,/:-])(\d\d?)(?= ta['’]? ?(?:fil-?g[ħh](?:odu|axija)|(?:wara )?nofs\w+|bil-?lejl)(?!\w))",
            lambda m: self._hour(m, m[1], None, None) if 1 <= int(m[1]) <= 12 else None,
        )
        # "Fl-2 u nofs ta' wara nofsinhar".
        yield (
            rf"(?:{AFTER_PREFIX})([12])(?= u (?:nofs|kwart) ta['’]? ?(?:fil|wara|bil))",
            lambda m: self._clock("", m[1], None, None),
        )
        # "Niltaqgħu għal 1 u nofs".
        yield (
            r"(?<=g[ħh]al )(\d\d?)(?= u (?:nofs|kwart)(?!\w| \w))",
            lambda m: self._hour(m, m[1], None, None) if MEETING.search(before(m)) and 1 <= int(m[1]) <= 12 else None,
        )
        # "Fis-1" and "fis-2" can only be hours: the other words for 1 and 2 have no "s".
        yield (
            rf"(?<=s-)([12])(?![\w%]|[.,:/-]\d|\s?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                {"1": "siegħa", "2": "sagħtejn"}[m[1]]
                if PREFIX.search(before(m)) and not re.match(rf"(?: sa\w{{0,2}}-\d\d?)?{OF_MONTH}", after(m))
                else None
            ),
        )

    def _shares(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS})|\s?({UNIT}))?"
        # Roads: "Hwy 45/84".
        yield (
            r"(?<=\w )(\d{1,3})/(\d{1,3})" + END,
            lambda m: (
                f"{count(int(m[1]))}, {count(int(m[2]))}"
                if re.search(r"(?<!\w)(?:Hwy|Highway|Route|Rte)\.? $", before(m))
                else None
            ),
        )
        # "2/4 persuni" of shops.
        yield (
            START + r"([1-9])/([1-9]\d?)(?= (?i:persun|klijent|mistedn|nies))",
            (lambda m: f"{count(int(m[1]))} jew {count(int(m[2]), 'n')}"),
        )
        yield (
            START + rf"(?:(\d+)[ -])?([1-9])/([1-9]\d?)(?!\d){big}" + r"(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3])),
        )
        yield (
            rf"(?:(?<![\w.,/-])|{AFTER_PREFIX})(?:(\d+) ?)?([½¼¾⅓⅔]){big}",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]]),
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d\d?)?) ?/ ?(5|10|20|100)" + END,
            lambda m: f"{self._number(m[1])} minn {count(int(m[2]))}",
        )
        yield (
            START + r"(\d+) ?: ?(\d+)(?!\d|[.,:/-]\d|[^\W_]| ?=)",
            lambda m: (
                count(int(m[1]))
                + (" diviż bi " if re.search(r"[=+]", before(m)[-12:]) else " għal ")
                + count(int(m[2]))
            ),
        )
        # "4,4’-methylene" of chemistry, "200°C/gas mark 6".
        yield START + r"(\d),(\d)(?=['’′]-[^\W\d_])", lambda m: f"{count(int(m[1]))}, {count(int(m[2]))}"
        yield START + r"(\d+)°([CF])(?=/)", lambda m: self._counted(m[1], *UNITS[f"°{m[2]}"])
        yield START + rf"{N}(?:/{N})+\s?({UNIT})?(?!\w|[.,:/]\d)", self._slashed

    def _slashed(self, m: re.Match[str]) -> str:
        *firsts, last = re.findall(N, m[0].removesuffix(m[1] or ""))
        said = [self._number(part) for part in firsts]
        return " fuq ".join([*said, self._counted(last, *UNITS[m[1]]) if m[1] else self._number(last)])

    def _money_steps(self) -> Iterable[Step]:
        # "EURO 2012" is a tournament, "Euro 5" an engine.
        yield (
            r"(?<!\w)(?:EURO|Euro) ((?:19|20)\d\d|[3-6])" + END,
            lambda m: f"Euro {count(int(m[1]))}",
        )
        yield (
            (
                rf"(?:(?<![^\W_])|{AFTER_PREFIX}|(?<=[\s(][-–−+]))({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?"
                rf"(?:\s?({BIGS}|m(?!\w)))?{PERS}(?!\d|[^\W\d_])"
            ),
            lambda m: (
                (f"{self._number(m[2])}{self._joint(m)}" if m[3] else "")
                + self._amount(m[3] or m[2], m[1], m[4])
                + self._per(m[5])
            ),
        )
        yield (
            rf"{START}(?:({N})(?:\s?{MONEYS})?{TO})?({N})(?:\s?({BIGS}))?\s?({MONEYS}){PERS}",
            self._money_last,
        )
        yield r"(?<=[\s(])[-–−](?=[€$£]\d)", lambda _: "minus "
        yield r"(?<=[\s(])\+(?=[€$£]\d)", lambda _: "plus "

    def _sums(self) -> Iterable[Step]:
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "plus minus "
        yield r"(?<!\w)[~≈]\s?(?=[\d€$£])", lambda _: "madwar "
        yield (
            (
                r"(?<=[\w)%]) ?([=÷≥≤≈]) ?(?=[\w(€$£-])|(?<=[^\W\d_]) ?(×) ?(?=[^\W\d_])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−])"
                r"|(?<=\d) ?([+*xX×:−-]) ?(?=\d+(?:[.,]\d+)? ?=)"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=[\d%]) ?(\+) ?(?=\d)|(?<=\w) (\+) (?=\w)|(?<=\d) ([+xX×]) (?=[€$£]\d)"
            ),
            lambda m: None if re.search(r"[\w-]=[\w]*$", before(m)) else f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield (
            (
                rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?"
                rf"(?:\s?({UNIT}))?(?!\w|[.,]\d)"
            ),
            self._size,
        )
        # "x4 blalen".
        yield r"(?:(?<=[^\W\d_] )|(?m:^))[x×] ?(?=\d)", lambda _: "għal "
        # "2 x kmamar", "1 x queen".
        yield (
            START + r"(\d+)(?: [xX×]| ?[xX×](?= \w+(?:i|iet|od|ar)(?!\w))) (?=([^\W\d_]{2,}))",
            lambda m: (
                f"{one_of(plain(m[2])) if plain(m[2]) in SINGULAR else 'waħda'} "
                if m[1] == "1"
                else f"{count(int(m[1]), noun_kind(f' {after(m)}', int(m[1]))[0])} "
            ),
        )
        yield (
            START + r"(\d+) ?[xX×](?= [^\W\d_]{2}|[^\w\s'’]|\s?$)",
            lambda m: (
                "darba" if m[1] == "1" else f"{count(int(m[1]), 'n')} {'darbiet' if is_few(int(m[1])) else 'darba'}"
            ),
        )

    def _codes(self) -> Iterable[Step]:
        yield r"(?<![\w&])# ?(?=\d)", lambda _: "numru "
        yield (
            (
                rf"(?:(?<![\w.'’-])|{AFTER_PREFIX})((?i:{longest_first(BEFORE_NUMBER)}))(\.?)(:?)\s?"
                r"(?=\d|(?<=[.\s])[A-Z]?\d|(?<=\. )[IVXLC]+(?!\w))"
            ),
            self._before_number,
        )
        yield (
            rf"(?:(?<![\w.'’&-])|{AFTER_PREFIX})(?=[IVXLCDM]{{1,9}}(?!\w))"
            + ROMAN
            + rf"(?:\s?[-–]\s?(?=[IVXLCDM]){ROMAN})?(?![\w'’&]|[.-]\w)",
            self._roman,
        )
        # People say these in English: "3D", "5G", "2 Bed", "90 Mile".
        yield START + r"2K([12]\d)(?!\w)", lambda m: f"two K {english(int(m[1]))}"
        yield START + r"([2-8])([KDGd])(?!\w)", lambda m: f"{english(int(m[1]))} {m[2].upper()}"
        yield (
            START + r"(\d\d?)(?= (?:Bed|Bedrooms?|Mile|Miles|Star|Stars|Days|Hours|Nights|Years|Seconds)(?!\w))",
            (lambda m: english(int(m[1]))),
        )
        yield (
            (
                r"(?<![\w.,/])([A-Za-zĊĠĦŻċġħż]+)(?:[-–](?!0\d{3})|)(\d+)(?:\.(\d+(?:\.\d+)*))?([A-Za-z]{1,3})?"
                r"(?!\w)(?!,\d|[. ]\d{3}(?!\d))"
            ),
            self._code,
        )
        yield START + r"(\d+(?:\.\d+){2,})(?!\w)", lambda m: self._points(m[1]) if not re.fullmatch(N, m[1]) else None
        yield (
            START + r"(\d+\.\d\d?)" + END,
            lambda m: self._points(m[1]) if SECTION.search(before(m)) and not is_unit(after(m)) else None,
        )
        yield (
            START + r"(\d{1,4})([A-Z])(?![\w²³'’&]|[.-]\w)",
            lambda m: (
                None
                if m[2] in {*UNITS, *BIG} and m[2] != "G" and not HOUSE.search(before(m))
                else f"{count(int(m[1]))} {m[2]}"
            ),
        )

    def _numbers(self) -> Iterable[Step]:
        # "4" karburanti.
        yield (
            r"(?<=[\"“”])([2-9]|10)(?=[\"”“] \w)",
            lambda m: count(int(m[1]), noun_kind(after(m)[1:], int(m[1]))[0]),
        )
        yield START + rf"(\d+)-il ({UNIT})", lambda m: self._counted(m[1], *UNITS[m[2]])
        # "Nru 5, 250 kopja" has two numbers.
        yield (
            START + r"(\d{1,3})(?=, \d{3}(?![\d,]))",
            lambda m: count(int(m[1])) if re.search(r"(?i)(?<!\w)(?:nru|numru)\.? $", before(m)) else None,
        )
        # "15-il sena", "12-il-minuta", "8-il università".
        yield START + rf"({N})(?:-il|(?<=1\d) il(?= \w))(?!\w)", lambda m: self._number(m[1], "n")
        yield (
            r"(?<=\w )(\d\d?) (?=\d{2,3} ?[GT]B)",
            lambda m: f"{count(int(m[1]))}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            START + r"([12]) ?m ?(\d\d)(?:\s?cm)?(?!\w|[.,]\d)",
            lambda m: f"{self._counted(m[1], *UNITS['m'])} u {count(int(m[2]))}",
        )
        yield (
            START + r"\d{1,3}(?:-\d{1,3}){2,}" + END,
            lambda m: ", ".join(count(int(part)) for part in m[0].split("-")),
        )
        yield (
            START + r"(\d+(?:[.,]\d+)?) ?(?:[\"”″]|'')(?=[ -]?(\w+)?)",
            lambda m: (
                self._counted(m[1], *UNITS["inch"])
                if (INCHES.match(m[2] or "") or INCHES.search(before(m)))
                and not re.search(r"(?:^|[\s(])[\"”“„][^\"”]*$", before(m))
                else None
            ),
        )
        yield (
            (
                rf"{START}([-–−](?=\d))?({N})(?:\s?({UNIT}))?(?:{DASH}| sa | u )({N})(?:\s?({BIGS}))?"
                rf"(?:\s?({UNIT}){PERS})?(?!\d|[.,:/]\d|[^\W\d_])"
            ),
            self._range,
        )
        yield (
            (rf"(?:{START}|(?<=[A-Za-z][/:]))([-−–+](?=\d))?({N})(?:\s?({BIGS}))?(?:[\s-]?)({UNIT}){PERS}{SHORT_STOP}"),
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            lambda m: (
                ("plus " if m[1] == "+" else "minus ")
                + self._number(m[2], noun_kind(after(m), int(self._split(m[2])[0]))[0])
            ),
        )
        yield (
            rf"(?:(?<![\w.,-])|{AFTER_PREFIX})({N})\s?({BIGS}){SHORT_STOP}",
            lambda m: None if m[2] in {"K", "M", "k"} and " " in m[0] else self._scaled(m[1], m[2]),
        )
        yield (
            START + r"(\d\d?) ?['’′](?=\s|[,.;)]|$)",
            lambda m: (
                None
                if re.search(r"['’‘]", before(m)) and not ON_THE_WAY.match(after(m))
                else self._lasting(m[1], "min")
            ),
        )
        yield rf"{START}({N})\+(?!\w)", lambda m: f"{self._number(m[1])} plus"
        # "Sodda 1", "2 klijenti, sodda ta' wieħed 1" of adverts.
        yield (
            r"(?<=[^\W\d_] )1(?!\d|(?!kamra|sod|klijent)[a-zċġħż]|[.,:/-]\d)",
            lambda m: (
                ("wieħed" if near[1] else "waħda")
                if (near := ONE_AFTER.search(before(m))) and not re.match(r" [^\W\d_]*[aeiou]d(?!\w)", after(m))
                else None
            ),
        )
        # Pills: "1 filgħodu, 1 filgħaxija".
        yield START + r"1(?= (?:fil-?g[ħh]odu|fil-?g[ħh]axija|bil-lejl|wara l-ikel|qabel l-ikel))", lambda _: "waħda"
        yield rf"(?:{START}|(?<=[^\W\d_]{{2}}))({N})(?!\d)", self._agreed
        yield r"(?<=[\d%°])\s?[-–—]\s?(?=\d)", lambda _: " sa "
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punt "
        yield r"(?<=[A-Za-z%]) ?/ ?(?=\d)|(?<=\d)/(?=\d)", lambda _: ", "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else count(int(m[0]))

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?:(?<![\w./-])|{AFTER_PREFIX})(?:{longest_first(DATA['alone'])})(?![\w/-]){SHORT_STOP}",
            lambda m: UNITS[m[0].rstrip(".")][
                0 if PREFIX.search(before(m)) or re.search(r"(?<!\w)(?:kull|per|f['’]) ?$", before(m)) else 1
            ],
        )
        yield (
            rf"(?<={LOWER})/({longest_first(w for w in PER if len(w) > 1 and w[0].isalpha())})(?!\w)",
            lambda m: (
                f" {PER[m[1]]}"
                if re.search(rf"(?:\d ?[^\W\d_]+|{MONEYS}|(?<!\w)(?:ewro|euro|km|kg))$", before(m))
                else None
            ),
        )
        yield r"(?<=\d)%", lambda _: " fil-mija"
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "aktar minn "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "inqas minn "
        yield r"(?:[≥≤]|[<>]=)\s?(?=\d)", lambda m: "mill-inqas " if m[0][0] in "≥>" else "mhux aktar minn "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "plus"
        yield (
            (
                rf"(?:(?<![\w.@/'’-])|{AFTER_PREFIX})((?i:{longest_first(BEFORE_NAME)}))(\.?) ?"
                rf"(?={UPPER}[^\W\d_]|{UPPER}\. ?{UPPER})"
            ),
            self._name_word,
        )
        yield (
            r"(?<=\d )([QWA])\.?K\.?(?!\w)",
            lambda m: f"{'Wara' if m[1] == 'W' else 'Qabel'} Kristu{self._end(m)}",
        )
        yield (
            r"(?<=[\d%a-zċġħż]) ?p[/.]?([hwmnd])(?:\.|(?!\w))",
            lambda m: (
                {"h": " fis-siegħa", "w": " fil-ġimgħa", "m": " fix-xahar", "n": " kull lejl", "d": " kuljum"}[m[1]]
                if not is_english(m) and re.search(r"(?:[€$£] ?[\d.,]+|\d ?(?:€|ewro|euro))$", before(m))
                else None
            ),
        )
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?<=\.)(?=[^\W_]|\s|[^\w@&'’.]|$)", self._word
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?![\w@&'’]|[-.]\w|/\w\w?(?!\w))", self._word

    # ---- numbers in words ----

    @staticmethod
    def _dial(written: str) -> str:
        names = {"*": "stilla", "#": "hash"}
        return " ".join(names.get(sign) or spell(sign) for sign in written)

    def _digits(self, m: re.Match[str], written: str) -> str:
        """The digits of a telephone number or a code, in an English line in English."""
        said = self._groups(written)
        if not is_english(m):
            return said
        return re.sub(r"\w+", lambda word: english(ALONE.index(word[0])), said)

    @staticmethod
    def _groups(written: str) -> str:
        """The writer's groups digit by digit, or groups of four in a number of eight and of three in others."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(digits := parts[0]) > 5:
            size = 4 if len(digits) == 8 else 3
            parts = [digits[at : at + size] for at in range(0, len(digits), size)]
            if len(parts[-1]) == 1:
                parts[-2:] = [parts[-2] + parts[-1]]
        return ", ".join(spell(part) for part in parts)

    @staticmethod
    def _split(written: str) -> tuple[str, str]:
        """The whole part and the decimals of a number as people write it: "1,200.50", "3,3", "1.500"."""
        digits = written.replace(" ", "")
        if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", digits):
            digits = digits.replace(",", "")
        elif re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3}){2,}|[1-9]\d{0,2}\.(?:\d00|\d50)", digits):
            digits = digits.replace(".", "")
        whole, _, decimals = digits.replace(",", ".").partition(".")
        return whole, decimals

    @staticmethod
    def _tail(decimals: str) -> str:
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        return count(int(decimals)) if short else spell(decimals)

    def _decimal(self, written: str) -> str:
        whole, decimals = self._split(written)
        return f"{count(int(whole))} punt {self._tail(decimals)}"

    def _number(self, written: str, kind: str = "") -> str:
        whole, decimals = self._split(written)
        if whole[0] == "0" and len(whole) > 1:
            return spell(whole + decimals)
        return f"{count(int(whole))} punt {self._tail(decimals)}" if decimals else count(int(whole), kind)

    def _counted(self, written: str, one: str, many: str, kind: str) -> str:
        """A number with its noun: "metru wieħed", "żewġ metri", "ħdax-il metru"."""
        whole, decimals = self._split(written)
        if kind == "c":
            return f"{self._number(written)} {many}"
        if len(decimals) > 1 and not decimals.strip("0"):
            written, decimals = whole, ""
        number = int(whole)
        if number == 2 and not decimals and many in DUAL:
            return DUAL[many]
        if decimals:
            return f"{self._decimal(written)} {many if number <= 10 else one}"
        if number == 1:
            first, _, rest = one.partition(" ")
            return f"{first} {'waħda' if kind == 'f' else 'wieħed'}{f' {rest}' if rest else ''}"
        short = "t" if many in DATA["t_nouns"] else "n"
        return f"{count(number, short)} {many if is_few(number) else one}"

    def _scaled(self, written: str, big: str) -> str:
        """The words of "2.5 miljun" and "50k"."""
        one, many, _ = BIG["M" if big == "m" else big]
        whole, decimals = self._split(written)
        number = int(whole)
        if not decimals or decimals == "5":
            if one == "elf":
                return count(number * 1000 + (500 if decimals else 0))
            if number:
                plural = many if is_few(number) and not big.lower().endswith("jun") else one
                said = one if number == 1 else f"{count(number, 'n')} {plural}"
                return said + (" u nofs" if decimals else "")
            return f"nofs {one}"
        if one == "elf" and len(decimals) < 4:
            return count(number * 1000 + int(decimals.ljust(3, "0")))
        return f"{self._decimal(written)} {one}"

    def _agreed(self, m: re.Match[str]) -> Said:
        """A number in the form that the word after it asks for."""
        written = m[1]
        ahead, follows = before(m), after(m)
        whole, decimals = self._split(written)
        if written.isdigit() and (len(written) > 7 or (written[0] == "0" and len(written) > 1)):
            return self._groups(written)
        if decimals:
            return self._number(written)
        number = int(whole)
        # "Kapitlu 4 u 5".
        labelled = LABEL.search(re.sub(r"(?<= )\d+ (?:u|jew) $", "", ahead)) or DEVICE.search(ahead)
        joined = PREFIX.search(ahead)
        if number == 1 and not labelled and not joined and (one := one_with(follows)):
            return one[0], m.end() + one[1]
        kind, known = noun_kind(follows, number)
        named = re.search(r"[^\s.!?:|\"“”•–-] [A-ZĊĠĦŻ][\w-]+ $", ahead)
        is_year = written.isdigit() and 1100 <= number <= 2099
        word = re.match(r" ([^\W\d_]+)(?!\w)", follows)
        if word and not labelled and number == 2 and (dual := DUAL.get(plain(word[1]))):
            return dual, m.end() + word.end()
        # "15 minuti" of translated pages.
        if word and 10 < number % 100 < 20 and (single := SINGULAR_OF.get(plain(word[1]))):
            return f"{count(number, 'n')} {single}", m.end() + word.end()
        # "4 tfal" is said "erbat itfal"; "2014 ART OSAKA" has a year.
        if word and kind == "t" and word[1][0] not in "ħh" and f"i{word[1]}" in DATA["t_nouns"] and is_few(number):
            return f"{count(number, 't')} i{word[1]}", m.end() + word.end()
        known = known and not (is_year and word and len(word[1]) > 1 and word[1].isupper())
        if ((labelled or named) and not known) or (is_year and (joined or IN_YEAR.search(ahead) or not known)):
            return count(number)
        if number > 10 and not known and re.match(r" \w+(?:i|in|iet)(?!\w)", follows) and not is_few(number):
            # "15 minuti" of a translated page keeps its noun, but "19 mietu" and "13 kbar" have none.
            return count(number, "n" if re.match(r" \w+(?:jiet|iet|joni)(?!\w)", follows) else "")
        return count(number, kind)

    @staticmethod
    def _points(version: str) -> str:
        return " punt ".join(count(int(part)) for part in version.split("."))

    # ---- days and hours ----

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower()] - 1]

    @staticmethod
    def _is_month(m: re.Match[str], month: str) -> bool:
        """Whether "mar" or "set" is a month: "5 mar" is one, "3 set" and "2 may" of other texts are none."""
        low = month.lower()
        return low not in {"set", "may", "fra", "ott", "mar", "sep"} or m[0].endswith(".") or month[0].isupper()

    @staticmethod
    def _short_article(day: str) -> str:
        """The end of "sas-Sibt" and "sal-Ġimgħa"."""
        article, _, name = day.partition("-")
        return f"{article[-1]}-{name}"

    @staticmethod
    def _day_of(m: re.Match[str], day: str) -> str:
        """The first of a month is "l-ewwel"."""
        if int(day) != 1:
            return count(int(day))
        return "ewwel" if PREFIX.search(before(m)) else "l-ewwel"

    @staticmethod
    def _of(year: str | None) -> str:
        return f" {count(int(year if len(year) == 4 else ('19' if int(year) > 40 else '20') + year))}" if year else ""

    def _date(self, day: str, month: str, year: str | None = None) -> str | None:
        if not is_date(day, month):
            return None
        said = "l-ewwel" if int(day) == 1 else count(int(day))
        return f"{said} ta' {self.language.months[int(month) - 1]}{self._of(year)}"

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last, _sign, last_month, year = m.groups()
        if not is_date(day, month or "1") or not is_date(last, last_month):
            return None
        first = self._date(day, month) if month else self._day_of(m, day)
        end = with_article("sal", (self._date(last, last_month, year) or "").removeprefix("l-"))
        return f"{first} {end}"

    def _two_days(self, m: re.Match[str]) -> str | None:
        first, joint, article, last, month, year = m.groups()
        if not is_date(first) or not is_date(last) or not self._is_month(m, month):
            return None
        end = nth(1) if int(last) == 1 else count(int(last))
        if article:
            end = f"{joint}{with_article(article.rstrip('-'), end, joint == ' u ')}"
        elif joint.strip() in {"u", ",", "/"}:
            end = f"{', ' if joint[0] in ',/' else ' u '}{end}"
        else:
            end = f" {with_article('sal', end)}"
        return f"{self._day_of(m, first)}{end} ta' {self._month(month)}{self._of(year)}"

    def _years(self, m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        if (len(last) == 2 and (int(last) <= int(first[2:]) or " " in m[0])) or (
            len(last) == 4 and not re.match(r"1[1-9]|20", last)
        ):
            return None
        if BETWEEN.search(before(m)) and len(last) == 4 and not PREFIX.search(before(m)):
            return f"{with_article('l', count(int(first)))} u {with_article('l', count(int(last)), after_vowel=True)}"
        if sign == "/" or len(last) == 2:
            return f"{count(int(first))}, {count(int(last))}"
        return f"{count(int(first))} {with_article('sal', count(int(last)))}"

    @staticmethod
    def _end(m: re.Match[str]) -> str:
        return "." if m[0][-1] == "." and re.match(rf"\s*$|\s+{UPPER}", after(m)) else ""

    def _clock(self, prefix: str, hour: str, minutes: str | None, half: str | None) -> str:
        """The words of an hour without its article: "disgħa u nofs"."""
        number, rest = int(hour), int(minutes or 0)
        part = ""
        # The article tells which word the writer has in mind: "fid-21:00" is "fid-disgħa", "fit-13:00" "fit-tlettax".
        if not half and 13 <= number <= 23 and prefix:
            own = count(number)[0]
            if prefix[-1] != own if own in SUN else prefix[-1] != "l":
                half = "p"
        elif not half and number >= 13:
            half = "p"
        if half:
            late = half.lower() == "p"
            if number == 12:
                part = f" ta' {'wara ' if rest else ''}nofsinhar" if late else " ta' billejl"
            else:
                part = " ta' filgħodu" if not late else " ta' filgħaxija" if number % 12 >= 6 else " ta' wara nofsinhar"
                number = number - 12 if number > 12 else number
        if number in {0, 24}:
            said = "tnax ta' billejl" if prefix or rest else "nofsillejl"
            return said + (f" u {self._lasting(str(rest), 'min')}" if rest else "")
        said = {1: "siegħa", 2: "sagħtejn"}.get(number) or count(number)
        if rest:
            named = {30: "nofs", 15: "kwart"} if number < 13 or number == 24 else {}
            said += f" u {named.get(rest) or (self._lasting(str(rest), 'min') if rest < 11 else count(rest))}"
        return said + part

    def _hour(self, m: re.Match[str], hour: str, minutes: str | None, half: str | None) -> str:
        """An hour with its article, which stands before it already in "fid-9:30"."""
        found = PREFIX.search(before(m))
        said = self._clock(found[1].lower() if found else "", hour, minutes, half)
        # The writer has the part of the day too: "14:40 ta' wara nofsinhar".
        if re.match(r"(?i)\.? (?:ta['’]? ?)?(?:fil-?g[ħh]|wara n|nofs|bil-?lejl)", after(m)):
            said = said.partition(" ta'")[0]
        if found or said == "nofsillejl":
            return said
        return with_article("l", said, re.search(r"(?i)(?<!\w)(?:u|wara|sa) $", before(m)) is not None)

    def _with_seconds(self, hour: str, seconds: str) -> str:
        """The seconds go before the part of the day."""
        if seconds == "00":
            return hour
        said, of, part = hour.partition(" ta' ")
        return f"{said} u {self._lasting(seconds, 'sec')}{of}{part}"

    @staticmethod
    def _is_pointed_hour(m: re.Match[str]) -> bool:
        """Whether "9.15" is an hour."""
        ahead = before(m)
        if SECTION.search(ahead) or re.search(r"[€$£] ?$", ahead):
            return False
        joined = PREFIX.search(ahead)
        return bool(
            (
                joined
                and joined[1].lower()[:-1] in {"fi", "mi", "sa", "għa", "f", "i", "ta"}
                and not noun_kind(after(m), 5)[1]
            )
            or re.search(r"(?i)(?<!\w)g[ħh]all-[ħh]abta ta['’] $", ahead)
            or (m[2] in {"00", "15", "30", "45"} and CLOCK_NEAR.search(ahead))
        )

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, half, last, last_minutes, last_half = m.groups()
        ahead = before(m)
        if not (":" in m[0] or half or last_half):
            pointed = minutes and last_minutes and (CLOCK_NEAR.search(ahead) or m[0].count("0") > 2)
            if not pointed or SECTION.search(ahead):
                return None
        if half is None and last_half and int(hour) <= int(last) < 12:
            half = last_half
        found = PREFIX.search(ahead)
        first = self._clock(found[1].lower() if found else "", hour, minutes, half)
        if not found and first != "nofsillejl":
            first = with_article("l" if BETWEEN.search(ahead) else "mil", first)
        end = self._clock("", last, last_minutes, last_half)
        # "Mill-erbgħa sas-sebgħa ta' filgħaxija".
        if " ta' " in end and ((not half and int(hour) > 12) or first.partition(" ta'")[2] == end.partition(" ta'")[2]):
            first = first.partition(" ta'")[0]
        if BETWEEN.search(ahead):
            return f"{first} u {end if end == 'nofsillejl' else with_article('l', end, after_vowel=True)}{self._end(m)}"
        return f"{first} {f'sa {end}' if end == 'nofsillejl' else with_article('sal', end)}{self._end(m)}"

    def _lasting(self, digits: str, unit: str) -> str:
        return self._counted(str(int(digits)), *UNITS[unit])

    @staticmethod
    def _joint(m: re.Match[str]) -> str:
        return " u " if BETWEEN.search(before(m)) else " sa "

    # ---- money, units and shares ----

    def _amount(self, written: str, money: str, big: str | None = None) -> str:
        one, many, coin, coins = MONEY[money]
        kind = "f" if one.startswith(("lira", "krona")) else "m"
        if big:
            return f"{self._scaled(written, big)} {one}"
        whole, decimals = self._split(written)
        if len(decimals) != 2:
            return self._counted(written, one, many, kind)
        cents = "" if decimals == "00" else self._counted(str(int(decimals)), coin, coins, "m")
        if not int(whole):
            return cents or self._counted(whole, one, many, kind)
        if cents and int(whole) == 1:
            return f"{one} u {cents}"
        return self._counted(whole, one, many, kind) + (f" u {cents}" if cents else "")

    @staticmethod
    def _per(what: str | None) -> str:
        return f" {PER.get(what) or f'kull {what}'}" if what else ""

    def _money_last(self, m: re.Match[str]) -> str | None:
        one, two, big, money, per = m.groups()
        if money == "c" and " " in m[0]:
            return None
        first = f"{self._number(one)}{self._joint(m)}" if one else ""
        return first + self._amount(two, money, big) + self._per(per)

    def _fraction(self, m: re.Match[str], whole: str | None, top: int, bottom: int) -> str | None:
        """The words of "1/2 kg", "2 1/2 kg" and "3/4"."""
        big, unit = m.groups()[-2:]
        noun = BIG[big] if big else UNITS.get(unit)
        parts = {2: ("nofs", ""), 3: ("terz", "terzi"), 4: ("kwart", "kwarti")}
        if top >= bottom or bottom not in parts or LABEL.search(before(m)):
            return None
        said = parts[bottom][0] if top == 1 else f"{count(top, 'n')} {parts[bottom][1]}"
        if whole:
            return f"{self._counted(whole, *noun) if noun else count(int(whole))} u {said}"
        if noun:
            return f"{said} {noun[0]}" if bottom == 2 or top == 1 else f"{said} ta' {noun[0]}"
        return said

    def _size(self, m: re.Match[str]) -> str:
        """The words of "6 x 5 m", which are "sitta b'ħames metri"."""
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = []
        for number, own in ((one, unit_one), (two, unit_two or (None if three else unit)), (three, unit)):
            if number:
                said.append(self._counted(number, *UNITS[own]) if own else self._number(number))
        if (
            unit
            and not (three or unit_one or unit_two)
            and int(self._split(one)[0]) < 10
            and unit in {"ml", "g", "mg", "L", "l", "cl"}
        ):
            return " ta' ".join(said)
        return " ".join([said[0], *(by(part) for part in said[1:])])

    def _unit(self, m: re.Match[str]) -> str | None:
        sign, number, big, unit, per = m.groups()
        ahead = before(m)
        spaced = " " in m[0][len(sign or "") + len(number) :]
        if (
            len(unit) == 1
            and unit.isalpha()
            and (
                DEVICE.search(ahead)
                or (HOUSE.search(ahead) and "bogħod" not in after(m)[:12])
                or (spaced and unit in "AVNJWtw" and LABEL.search(ahead))
            )
        ):
            return None
        if unit in {"J", "N", "A", "V"} and not spaced and LABEL.search(ahead):
            return None
        if unit == "m" and ON_THE_WAY.match(after(m)):
            unit = "min"
        # Steel is of the grades 304L and 316L.
        if unit == "L" and number in {"304", "316", "317", "321"}:
            return f"{count(int(number))} L"
        noun = UNITS[unit]
        said = f"{self._scaled(number, big)} {noun[0]}" if big else self._counted(number, *noun)
        return f"{'plus ' if sign == '+' else 'minus ' if sign else ''}{said}{self._per(per)}{self._end(m)}"

    def _range(self, m: re.Match[str]) -> str | None:
        sign, one, own, two, big, unit, per = m.groups()
        ahead, follows = before(m), after(m)
        between = BETWEEN.search(ahead)
        if (own and own != unit) or DEVICE.search(ahead):
            return None
        if " u " in m[0] and not (between and unit):
            return None
        dashed = " u " not in m[0] and " sa " not in m[0]
        if unit == "m" and ON_THE_WAY.match(follows):
            unit = "min"
        number = int(self._split(two)[0])
        kind, known = noun_kind(follows, number)
        plain_pair = dashed and not (big or unit) and one.isdigit() and two.isdigit() and len(one + two) < 5
        scored = (one == "0" or SCORE.search(ahead)) and not known and " " not in m[0]
        if plain_pair and (int(one) >= int(two) or scored):
            return f"{count(int(one))} {count(int(two))}"
        if dashed and re.search(r"(?i)[A-Z]$", ahead):
            return None
        end = self._scaled(two, big) if big else self._counted(two, *UNITS[unit]) if unit else self._number(two, kind)
        if big and unit:
            end += f" {UNITS[unit][0]}"
        return f"{'minus ' if sign else ''}{self._number(one)}{' u ' if between else ' sa '}{end}{self._per(per)}"

    # ---- letters and words ----

    @staticmethod
    def _before_number(m: re.Match[str]) -> str | None:
        short, stop, colon = m[1].lower(), m[2], m[3]
        follows = after(m)
        chapter = m[1][0].isupper() and short in {"art", "kap", "par", "vol", "fig", "tab", "sez"}
        if short in DATA["dot_needed"] and not stop and not (chapter and m[0][-1] == " " and follows[:1].isdigit()):
            return None
        if short == "no" and (m[1] == "no" or not stop):
            return None
        if re.search(r"(?<![^\W_])\d+\s?$", before(m)):
            return None
        said = "vers" if short == "v" and re.search(r"[(\d,;] ?$", before(m)) else BEFORE_NUMBER[short]
        if said[0].isupper() and m[1][0].islower():
            said = said.lower()
        if said == "paġna" and re.match(r"\d+\s?[-–]\s?\d", follows):
            said = "paġni"
        return f"{like(m[1], said)}{colon} "

    @staticmethod
    def _roman(m: re.Match[str]) -> str | None:
        first, last = m[1], m[2]
        if not first or m[0][-1] in "-–":
            return None
        # "Grupp C" and "Klassi D" have a letter.
        near = ROMAN_NEAR.search(before(m)) and (len(first) > 1 or first in "IVX")
        if last:
            rising = set(first + last) <= set("IVX") and len(first + last) > 2 and from_roman(first) < from_roman(last)
            return f"{count(from_roman(first))} sa {count(from_roman(last))}" if near or rising else None
        if not near and (len(first) < 2 or not set(first) <= set("IVX") or first in {"XX", "XXX", "XI", "IX"}):
            return None
        return count(from_roman(first))

    def _code(self, m: re.Match[str]) -> Said:
        letters, digits, points, last = m.groups()
        low = letters.lower()
        if letters + digits in UNITS:
            return None if re.search(r"\d ?$", before(m)) else UNITS[letters + digits][1]
        if re.fullmatch(JOINED, letters) and "-" in m[0]:
            return None
        if (low in BEFORE_NUMBER and low not in {"p", "v", "c", "no"}) or letters in MONEY:
            return None
        if letters.islower() and len(letters) > 3 and not last and not points and "-" not in m[0]:
            return f"{letters} ", m.start(2)
        if len(letters) > 2 and letters[1:].islower() and (last or after(m)[:1] in "/:-"):
            return None
        # "Ajruport-7 mili".
        if "-" in m[0] and low != "covid" and not (last or points) and noun_kind(after(m), int(digits))[1]:
            return f"{letters} {count(int(digits), noun_kind(after(m), int(digits))[0])}"
        said = count(int(digits)) if digits[0] != "0" and len(digits) < 5 else self._groups(digits)
        if low == "covid" and is_english(m):
            said = english(int(digits))
        if points:
            said += f" punt {self._points(points)}"
        return f"{letters} {said}{f' {last}' if last else ''}"

    @staticmethod
    def _name_word(m: re.Match[str]) -> str | None:
        short, stop = m[1].lower(), m[2]
        if m[1][0].islower() and short in {"s", "per", "on", "sup", "tr", "st", "kap", "fr"}:
            return None
        if not stop and (short not in DATA["no_dot_name"] or (m[1].isupper() and len(m[1]) > 1)):
            return None
        if stop and short in {"s", "sup", "per", "on"} and re.search(rf"{UPPER}\.? ?$", before(m)):
            return None
        return like(m[1], f"{BEFORE_NAME[short]} ")

    @staticmethod
    def _word(m: re.Match[str]) -> str | None:
        low = m[0].lower()
        if low in DATA["lower_only"] and m[0] != low:
            return None
        follows = after(m)
        if low in {"min.", "max.", "kap.", "art."} and re.match(rf"\s*(?:$|\n|{UPPER})", follows):
            return None
        if m[0].isupper() and low[-1] != "." and len(low) > 1 and "'" not in low:
            return None
        said = WORDS[low]
        ends = low[-1] == "." and re.match(rf"\s*$|\s*\n|\s+[„\"(]?{UPPER}", follows)
        if (
            ends
            and re.match(r"\s+\S", follows)
            and said in {"pereżempju", "jiġifieri", "numru", "telefon", "paġna", "kontra"}
        ):
            ends = None
        return (said if said[0].isupper() else like(m[0], said)) + ("." if ends else "")
