"""Galician in the norm of the Real Academia Galega. Unicode has no number words for it, so they are made here.

"Un", "dous" and the hundreds have the gender of the noun: "dúas mil", "duascentas unha páxinas".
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
NUMBER, UNITS, MONEY, BIG, PER = DATA["number"], DATA["units"], DATA["money"], DATA["big"], DATA["per"]
WORDS, MONTHS, DAYS, BOOKS, KINGS = DATA["words"], DATA["months"], DATA["days"], DATA["books"], DATA["kings"]
NEAR = DATA["near"]
FEMININE, MASCULINE = set(DATA["feminine"]), set(DATA["masculine"])
STOP, NEUTRAL = set(NEAR["stop"]), set(NEAR["neutral"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kinds: str, rest: str) -> re.Pattern[str]:
    """A word of some lists and what may stand between it and the place."""
    words = longest_first(word for kind in kinds.split() for word in NEAR[kind])
    return re.compile(rf"(?i)(?<![\w-])(?:{words})(?!\w){rest}$")


LOWER = "[a-záéíóúüñç]"
UPPER = "[A-ZÁÉÍÓÚÑ]"
# A number: "1.250,50", "1 200 000", "1,200,000", "7,5", "3.9", "74’72".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:[ ]\d{3})+(?! ?\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3})+\.\d\d?(?!\d)|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)|[1-9]\d{0,2}, 000(?!\d)"
    r"|\d+[.,]\d+|\d+['’´]\d\d?(?!['’´\"\d])|\d+)"
)
START, END = r"(?<!\w)(?<!\d[.,:'’´/-])", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—−]\s?"
MINUTE_SIGNS = {sign for sign in UNITS if sign[0] in "'’´′″"}
UNIT_NAMES = longest_first(set(UNITS) - MINUTE_SIGNS)
UNIT = rf"(?:{UNIT_NAMES})(?:(?<=[%‰°\u2103.])|(?![\w²³]))"
MONEYS = rf"(?:{longest_first(MONEY)})(?:(?<=[^\w])|(?!\w))"
SIGNS = longest_first(name for name in MONEY if not name.islower() and name not in {"Euros", "EUROS", "€uros"})
BIGS = rf"(?:{longest_first(BIG)})(?:(?<=\.)|(?![^\W_]))"
PERS = rf"(?:\s?/\s?({longest_first(PER)})(?![\w²³]))?"
# The stop of a short form that ends no sentence.
SHORT_STOP = r"(?:\.(?=\s+[a-záéíóúñ\d(]|\s?[-–/,;:)]))?"
MONTH = rf"(?i:{longest_first(MONTHS)})(?!\w)"
FULL_DAY = r"(?i:luns|martes|mércores|xoves|venres|sábado|domingo|lunes|miércoles|jueves|viernes)"
SHORT_DAY = rf"(?i:{longest_first(name for name in DAYS if len(name) == 3)})"
HOURS = r"(?:\s?(?:horas?(?!\w)|(?:hrs?|hs|h|H)(?!\w)" + SHORT_STOP + "))"
TIME = r"([01]?\d|2[0-4])(?:([:.h'’´])([0-5]\d))"
YEAR = r"(?:1\d|20)\d\d"
AT_CLOCK = re.compile(
    r"(?i)(?<!\w)(?:(?:ás|as|á)(?: das)?|das|(?:ata|dende|desde|sobre|pasadas|cara) (?:as|á|a)|hora:?|horario:?)\s$"
)
CLOCK_NEAR = re.compile(
    r"(?i)(?<!\w)(?:horarios?|horas?|mañás?|tardes?|noites?|abert[oa]|abre|abrimos|funciona|luns|martes|mércores|xoves"
    r"|venres|sábados?|domingos?)(?!\w)[^!?\n]{0,50}$"
)
AFTER_DATE = re.compile(rf"(?i)(?:(?:19|20)\d\d|{MONTH}|\d/\d\d?|{FULL_DAY})[.,]? $")
SCORE = near("score", r"[^.!?\n]{0,30}")
SCORE_AFTER = re.compile(r"(?i)[ )]{1,2}(?:no marcador|ao descanso|ante o|fronte ao|contra o)(?!\w)")
RATIO = near("ratio", r"[^.!?\n]{0,15}")
RATED = near("rated", r"[^.!?\n]{0,20}")
PRESSURE = near("pressure", r"[^.!?\n]{0,20}")
CALLS = near("calls", r"[^.!?\n\d]{0,15}")
CODE = near("code", r"\.?(?:[^\w\n]|\s(?:é|do|da|de|nº|n\.º|número|postal|acceso|[Ww][Ii]-?[Ff][Ii]|PIN|SMS)\b){0,4}")
LABEL = near("label street", r"\.?(?: [Nn]\.?[º°])?[ :]{0,2}")
STREET = near("street", r"[^.!?\n\d]{0,40}")
LAW = near("law", r"\.?(?:[^\w\n]|\s(?:orgánica|lexislativo|foral|UE|CE)\b|\(\w+\)){0,4}")
SCHOOL_YEAR = near("curso", r"[^.!?\n\d]{0,12}")
AT_HOME = re.compile(rf"{STREET.pattern}|(?i:(?<!\\w)(?:o|no|do|ao|piso) $)")
SCHOOL = re.compile(r" ?[CF] (?:de |da |do )?(?i:eso|bach|primaria|infantil)")
TEMPERATURE = near("temperature", r"\.?[^.!?\n]{0,30}")
SCREEN = near("screen", r"[^.!?\n]{0,25}")
VERSION = near("version", r"\.? (?:\d+\.\d+(?:, | e | ou | a ))*")
COUNTED_THINGS = re.compile(
    r"(?i)(?:euros?|litros|quilos|veces|vez|horas|días|brut[oa]s|net[oa]s|persoas|visitas|comprimidos|comp\.|unidades)$"
)
NO_NOUN = "a|e|ou|de|por|en|coma|punto|barra|menos|un|dous|tres|catro|cinco|oito"
PULSE = near("pulse", r"[^.!?\n]{0,40}")
# "Un total de 32": the noun was said before.
COUNTED = re.compile(r"(?i)(?<!\w)(?:total de|hai|son|eran|foron|quedan|quedaron|outras|unhas|máis de|preto de) $")
LAWS = {
    "RDLEX": "real decreto lexislativo",
    "RDLEG": "real decreto lexislativo",
    "RDL": "real decreto lei",
    "RD": "real decreto",
    "LO": "lei orgánica",
    "DL": "decreto lei",
    "D": "decreto",
    "L": "lei",
}
# After these words "3.5" is a day and a month.
UNTIL = re.compile(
    rf"(?i)(?<!\w)(?:(?:ata|antes|despois|desde|dende|a partir) (?:do |de |o )?(?:día )?"
    rf"|día |{FULL_DAY},? |{SHORT_DAY}\. )$"
)
LASTED = re.compile(r"(?i)(?<!\w)(?:km|quilómetros|maratón|carreira|tempo|marca)(?!\w)[^.!?\n]{0,15}$|(?<!\w)en $")
BETWEEN = re.compile(r"(?i)(?<!\w)entre (?:os? |as? )?(?:anos )?$")
ON_DAY = re.compile(
    rf"(?i)(?<!\w)(?:días?|o|do|ao|no|ata|dende|desde|data|antes do|de|{FULL_DAY}|{SHORT_DAY}\.?),? ?[(:]? ?$"
    r"|(?:^|\n)[ -]*$"
)
LINKS = r"(?:gal|es|com|org|net|eu|info|io|tv|pt|edu|gob|pdf|docx?|xlsx?|jpg|png|mp[34]|zip)"
DET_F = (
    "as|das|nas|ás|coas|polas|unhas|dunhas|nunhas|cunhas|estas|esas|aquelas|destas|desas|nestas|nesas|outras|todas as"
    "|súas|nosas|miñas|túas|vosas|cuxas|moitas|poucas|últimas|primeiras|próximas|ambas"
)
DET_M = (
    "os|dos|nos|aos|ós|cos|polos|uns|duns|nuns|cuns|estes|eses|aqueles|destes|deses|nestes|neses|outros|todos os"
    "|seus|nosos|meus|teus|vosos|cuxos|moitos|poucos|últimos|primeiros|próximos|ambos|o|do|ao|no|un|dun|nun|cun"
)
DETERMINER = re.compile(rf"(?i)(?<!\w)(?:({DET_F})|{DET_M}) $")
FEMALE_END = re.compile(
    r"\w+(?:as?|[csx]ións?|dades?|tades?|tudes?|axes?|ies?|ncias?|ices|ises)(?<!grama)(?<!gramas)"
    r"(?<!lema)(?<!lemas)(?<!tema)(?<!temas)"
)
# "2 estudantes galegas": only the next word tells it.
BOTH_ENDS = re.compile(r"\w+(?:ntes?|istas?)")
FRACTIONS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "menos")
    | dict.fromkeys("xX×*·", "por")
    | dict.fromkeys("÷/:", "entre")
    | {"+": "máis", "=": "igual a", "≈": "aproximadamente", ">": "maior ca", "<": "menor ca"}
    | {"≥": "maior ou igual a", "≤": "menor ou igual a"}
)
HELPLINES = r"112|061|062|080|085|091|092|088|010|012|016|024|060|911|999"
# Nouns before a Roman number that has the place in a row, "a II Guerra", and those that have it behind them.
EVENTS = longest_first(NEAR["ordinal_noun"])
CENTURY = re.compile(r"(?i)(?<!\w)(?:séculos?|s\.|ss\.)(?: [IVX]+(?:, [IVX]+)*(?: ?[-–] ?| e | ao? | ou |, ))? ?$")
ROMAN_LABEL = near("roman_label", r"\.? ")
KING = rf"(?<![\w-])((?:{longest_first(KINGS['m'] + KINGS['f'])})(?: (?:Paulo|Pablo|Carlos))?) ([IVX]+)(?![\w-]|\.\w)"
FOREIGN = [(set(DATA["spanish"]), DATA["translate_es"]), (set(DATA["english"]), DATA["translate_en"])]
GALICIAN = set(DATA["galician"])
BREAK = re.compile(r"[.!?…]\s|[\"“”«»\n|]")


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def full_stop(m: re.Match[str]) -> str:
    """The stop of "Dura 3h." and "150 ptas." also ends the sentence."""
    return "." if m[0][-1] == "." and re.match(rf"\s*$|\s+{UPPER}|\n", after(m)) else ""


def starts_line(m: re.Match[str]) -> bool:
    return not before(m).rpartition("\n")[2].strip()


def translation(text: str, start: int, end: int) -> dict[str, str] | None:
    """The words for those of these rules when the sentence around a place is Spanish or English."""
    ahead = BREAK.split(rules.ahead(text, start))[-1]
    around = f"{ahead} | {BREAK.split(text[end : end + 80])[0]}"
    # "La Coruña" is no Spanish sentence, and "2º and., of. 204" no English one.
    around = re.sub(r"(?<=[^\s|] )(?:La|El|Los|Las) (?=[A-ZÁÉÍÓÚ])|\band\.|\bof(?=\.|$| \d)", "", around)
    words = re.findall(r"[^\W\d_]+", around.lower())
    own = sum(word in GALICIAN for word in words)
    spanish = sum(word in FOREIGN[0][0] for word in words)
    for known, table in FOREIGN:
        # The name of a month is enough.
        count = sum((word in known) + (word in MONTHS and word in known) for word in words)
        # "El" is also "he" in Galician.
        if {word for word in words if word in known} == {"el"} and len(words) > 1:
            continue
        if table is DATA["translate_en"] and spanish >= count:
            continue
        if count > own and (count > 1 or len(words) < 6):
            return table
    return None


def translated(said: str, table: dict[str, str]) -> str:
    said = re.sub(r"[^\W\d_]+(?: cento\b)?", lambda m: table.get(m[0]) or table.get(m[0].lower()) or m[0], said)
    if "one" in table.values():
        return re.sub(r"(ty|hundred|thousand) e (?=\w)", r"\1 ", said).replace(
            "one hundred thousand", "hundred thousand"
        )
    said = re.sub(r"\bveinte y (un|una|dos|tres|seis|[cos]\w+|nueve)\b", r"veinti\1", said)
    for plain, marked in (("veintiun\\b", "veintiún"), ("veintidos", "veintidós"), ("veintitres", "veintitrés")):
        said = re.sub(plain, marked, said)
    return re.sub("veintiseis", "veintiséis", said)


def cardinal(number: int, *, fem: bool = False) -> str:
    if number < 20:
        return {1: "unha", 2: "dúas"}.get(number, NUMBER["ones"][number]) if fem else NUMBER["ones"][number]
    if number < 100:
        tens = NUMBER["tens"][number // 10 - 2]
        return f"{tens} e {cardinal(number % 10, fem=fem)}" if number % 10 else tens
    if number == 100:
        return "cen"
    if number < 1000:
        said = NUMBER["hundreds"][number // 100 - 1]
        if fem:
            said = re.sub("^dous", "duas", re.sub("os$", "as", said)) if number >= 200 else said
        return f"{said} {cardinal(number % 100, fem=fem)}" if number % 100 else said
    if number < 10**6:
        many, rest = divmod(number, 1000)
        said = "mil" if many == 1 else f"{cardinal(many, fem=fem)} mil"
    elif number < 10**15:
        one, name, size = next(row for row in NUMBER["sizes"] if number >= row[2])
        many, rest = divmod(number, size)
        said = f"{cardinal(many)} {one if many == 1 else name}"
    else:
        return " ".join(cardinal(int(digit)) for digit in str(number))
    return f"{said} {cardinal(rest, fem=fem)}" if rest else said


def ordinal(number: int, *, fem: bool = False) -> str:
    """The place in a row: "vixésima quinta". Above 199 people say the plain number."""
    if not 0 < number < 200:
        return cardinal(number, fem=fem)
    special = {11: "undécimo", 12: "duodécimo"}.get(number)
    hundred, rest = divmod(number, 100)
    parts = [
        "centésimo" if hundred else "",
        NUMBER["nth_tens"][rest // 10 - 1] if rest > 9 else "",
        NUMBER["nth"][rest % 10 - 1] if rest % 10 else "",
    ]
    said = special or " ".join(part for part in parts if part)
    return re.sub(r"o\b", "a", said) if fem else said


def spelled(digits: str) -> str:
    return " ".join(cardinal(int(digit)) for digit in digits if digit.isdigit())


def groups(written: str) -> str:
    """A telephone or a code digit by digit, in the groups of the writer or by three."""
    parts = re.findall(r"\d+", written)
    if len(parts) == 1 and len(digits := parts[0]) > 5:
        cut = 4 if len(digits) % 3 == 1 else 3
        parts = [digits[at : at + cut] for at in range(0, len(digits), cut)]
    return ", ".join(spelled(part) for part in parts)


def is_date(day: str, month: str = "1") -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_feminine(text: str, *, many: bool = False) -> bool | None:
    """The gender of the noun at the start of a text, or None when nothing tells it."""
    # "200 ou 300 persoas", "unha de cada catro mulleres".
    text = re.sub(r"^ (?:(?:a|ou|de cada|en cada|de) (?!(?:19|20)\d\d\b)[\d.]+)(?= )", "", text)
    if every := re.match(r" d([ao])s(?!\w)", text):
        return every[1] == "a"
    both = False
    for word in re.findall(r" ([^\W\d_]+(?:-[^\W\d_]+)*)", re.match(r"(?: [^\W\d_]+(?:-[^\W\d_]+)*)*", text)[0])[:3]:
        low = word.lower()
        if low in STOP:
            break
        if both and not low.endswith(("as", "os")):
            break
        if low in FEMININE:
            return True
        if low in MASCULINE:
            return False
        # "A súa 21 edición" counts editions with the noun for one.
        if many and low.endswith(("ción", "sión", "dade")):
            return True
        if low in NEUTRAL or low.endswith(("bles", "ares")):
            continue
        if BOTH_ENDS.fullmatch(low):
            both = True
            continue
        # A name says nothing: "Madrid 2 Barcelona 1". A noun after more than one has an "s", and a verb has none.
        if not (word.islower() or (len(word) > 3 and text.isupper())) or (many and low[-1] != "s"):
            return None
        return bool(FEMALE_END.fullmatch(low))
    return None


def is_elided_feminine(ahead: str, written: str, follows: str) -> bool:
    """The noun of "mulleres (21)", "14 concas, dun total de 32" and "vendidas 22." stands before the number."""
    if re.search(r" \($", ahead) and re.match(r"(?: (?:ou|a|e) \d+)?\)", follows):
        clause = re.split(r"[.;:()]", ahead[:-2])[-1]
        if re.fullmatch(YEAR, written) or re.search(rf"(?i)(?<!\w)(?:táboas|figuras|notas|páxinas|{MONTH})$", clause):
            return False
        nouns = re.findall(rf"(?<!\w){LOWER}{{3,}}s(?!\w)", clause)
        nouns = [noun for noun in nouns if noun not in STOP and is_feminine(f" {noun}") is not None]
        return bool(nouns) and bool(is_feminine(f" {nouns[-1]}"))
    if re.match(r" ?\w", follows):
        return False
    if COUNTED.search(ahead):
        sentence = re.split(r"[.!?]\s", ahead)[-1]
        nouns = re.findall(rf"\d( {LOWER}{{3,}}s)(?!\w)(?!.*\b(?:outros|homes|todos)\b)", sentence)
        return bool(nouns) and bool(is_feminine(nouns[-1]))
    return bool(re.search(r"[ai]das $", ahead))


def takes_feminine(m: re.Match[str], written: str = "") -> bool:
    ahead, follows = before(m), after(m)
    if BETWEEN.search(ahead):
        follows = re.sub(r"^ e [\d.]+(?= )", "", follows)
    if determiner := DETERMINER.search(ahead):
        return bool(determiner[1])
    if LABEL.search(ahead):
        return False
    return bool(is_feminine(follows, many=written != "1")) or is_elided_feminine(ahead, written, follows)


def is_noun_next(text: str) -> bool:
    word = re.match(r" ([^\W\d_]{2,})", text)
    return bool(word) and word[1].lower() not in STOP


def is_unit(text: str) -> bool:
    return bool(re.match(rf"\s?(?:{UNIT}|{MONEYS}|{BIGS}|(?:graos?|puntos|metros|quilómetros|litros|quilos)\b)", text))


def split(written: str) -> tuple[str, str]:
    """The whole part and the decimals of a number as people write it."""
    digits = re.sub(r"['’´]", ",", written.replace(" ", ""))
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", digits) and digits[0] != "0":
        digits = digits.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:,\d{3}){2,}|[1-9]\d{0,2},000", digits):
        digits = digits.replace(",", "")
    whole, _, decimals = digits.replace(".", ",").partition(",")
    return whole, decimals


def number(written: str, *, fem: bool = False) -> str:
    whole, decimals = split(written)
    if len(whole) > 1 and whole[0] == "0":
        return groups(whole + decimals)
    if len(whole) > 15:
        return groups(whole)
    said = cardinal(int(whole), fem=fem)
    if decimals in {"", "00"}:
        return said
    short = decimals == "0" or (decimals[0] != "0" and len(decimals) < 4)
    return f"{said} coma {cardinal(int(decimals)) if short else spelled(decimals)}"


def scaled(written: str, big: str, *, fem: bool = False) -> str:
    """A number with its thousands or millions: "50k", "2,5 M"."""
    one, many, size = BIG[big]
    whole, decimals = split(written)
    if size == 1000 and len(decimals) < 4:
        return cardinal(int(whole + decimals.ljust(3, "0")), fem=fem)
    return f"{number(written)} {one if whole == '1' and not decimals else many}"


def month(name: str) -> str:
    return next(full for full in MONTHS if MONTHS[full] == MONTHS[name.lower()])


def date(day: str, of: str, year: str | None = None) -> str | None:
    if not is_date(day, of):
        return None
    said = f"{cardinal(int(day))} de {next(full for full in MONTHS if MONTHS[full] == int(of))}"
    return said + (f" de {full_year(year)}" if year else "")


def full_year(year: str) -> str:
    return cardinal(int(year if len(year) == 4 else ("19" if int(year) > 40 else "20") + year))


def clock(hour: str, minutes: str | None, *, hours: bool = False) -> str:
    """The time: "sete e media", but "vinte trinta" and "dez trinta horas"."""
    said = cardinal(int(hour), fem=True)
    end = (" hora" if int(hour) == 1 else " horas") if hours else ""
    if not minutes or minutes == "00":
        return said + (" horas" if int(hour) == 0 else end)
    if hours or not 0 < int(hour) < 13:
        two = spelled(minutes) if minutes[0] == "0" else cardinal(int(minutes))
        return f"{said} {two}{' horas' if hours else ''}"
    return f"{said} e {({'15': 'cuarto', '30': 'media'}).get(minutes) or cardinal(int(minutes))}"


def part_of_day(hour: int, half: str) -> str:
    if hour == 12 and half == "a":
        return "noite"
    return "mañá" if half == "a" else "tarde" if hour in {*range(1, 9), 12} else "noite"


def unit_name(unit: str, *numbers: str | None) -> str:
    one, many, _ = UNITS[unit]
    return one if [n for n in numbers if n] == ["1"] else many


def per(what: str | None) -> str:
    return f" por {PER[what]}" if what else ""


def amount(written: str, money: str, big: str | None = None) -> str:
    one, many, fem, coin, coins = MONEY[money]
    whole, decimals = split(written)
    if big:
        return scaled(written, big, fem=bool(fem)) + (" de " if BIG[big][2] > 1000 else " ") + many
    if len(decimals) != 2 or decimals == "00":
        said = number(written if decimals != "00" else whole, fem=bool(fem))
        round_ = not decimals and int(whole) and int(whole) % 10**6 == 0
        return f"{said}{' de' if round_ else ''} {one if whole == '1' and decimals in {'', '00'} else many}"
    cents = f"{cardinal(int(decimals))} {coin if decimals == '01' else coins}"
    return f"{cardinal(int(whole), fem=bool(fem))} {one if whole == '1' else many} con {cents}" if int(whole) else cents


def like(written: str, said: str) -> str:
    return said[:1].upper() + said[1:] if written[:1].isupper() else said


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._laws()
        yield from self._times()
        yield from self._ordinals()
        yield from self._money_steps()
        yield from self._shares()
        yield from self._sums()
        yield from self._romans()
        yield from self._codes()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """In a Spanish or English sentence the words are Spanish or English."""
        out = []
        for place in places:
            if not re.search(r"\d|[%€$]", text[place.start : place.end]):
                out.append(place)
            elif table := translation(text, place.start, place.end):
                said = translated(place.said, table)
                if not is_noun_next(text[place.end : place.end + 40]):
                    said = re.sub(r"(?<=\w )(veinti|y )[uú]n$", r"\1uno", said)
                out.append(place._replace(said=said))
            else:
                out.append(self._contracted(text, place, out[-1].end if out else 0))
        joined: list[Found] = []
        for place in super().joined(text, out):
            gap = text[joined[-1].end : place.start] if joined else "."
            # The stop of "Aprox. 40" ends no sentence.
            short = gap == " " and text[joined[-1].end - 1] == "." and joined[-1].said[-1:] != "."
            if not gap or short:
                joined[-1] = joined[-1]._replace(end=place.end, said=joined[-1].said + gap + place.said)
            elif re.search(r"[^\W\d_][.,:;]$", text[max(0, place.start - 2) : place.start]):
                joined.append(place._replace(said=f" {place.said}"))
            else:
                joined.append(place)
        return joined

    @staticmethod
    def _contracted(text: str, place: Found, free: int) -> Found:
        """People say "dun quilo" and "nunha hora" for "de 1 kg" and "en 1 h"."""
        word = re.search(r"(?<!\w)([Dd]e|[Ee]n|[Cc]on) $", text[max(free, place.start - 5) : place.start])
        one = re.match(
            r"unh?a?(?= (?!(?:a|e|ou|de|por|en|coma|punto|barra|un|dous|tres|catro|cinco|menos)\b)|$)", place.said
        )
        if not word or not one or (one[0] == place.said and not is_noun_next(text[place.end : place.end + 40])):
            return place
        short = {"de": "d", "en": "n", "con": "c"}[word[1].lower()]
        return place._replace(start=place.start - len(word[0]), said=like(word[1], short + place.said))

    def _names(self) -> Iterable[Step]:
        """Links, files and names with digits in them."""
        yield (
            (
                r"(?<![\w@])@[A-Za-z_][\w.]*\w|(?<!\w)#[^\W\d]\w*"
                rf"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.{LINKS}(?:/[^\s<>]*[^\s<>.,;:!?)])?(?!\w)(?!\.\w)"
            ),
            lambda m: m[0] if re.search(r"[^\W\d]", m[0].rpartition(".")[0]) or m[0][0] in "@#" else None,
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "vinte e catro sete"
        yield r"<3+(?!\d)|(?<=\s)8-?\)(?=\s|$)", lambda m: m[0]
        yield r"(?<!\w)([Nn])(?:\.?[º°]|\.os|[Uu][Mm]\.) ?(?=[\w:]|$)", lambda m: like(m[1], "número ")
        yield r"(?<!\w)N[oO]\. ?(?=\d)", lambda _: "Número "
        # "COMM/MAD/2020/02".
        yield rf"(?<={UPPER}/)((?:19|20)\d\d)/(\d{{1,4}})" + END, lambda m: f"{full_year(m[1])}, {number(m[2])}"
        # The mark of a note after a year at the end of a sentence.
        yield START + rf"((?:19|20)\d\d)\.\d(?={UPPER}{LOWER})", lambda m: f"{full_year(m[1])}. "
        yield r"(?<![\w&])# ?(?=\d+(?![\w#*]))", lambda _: "número "
        yield (
            r"(?<!\w)(R\.? ?D\.?(?: ?L(?:ex|EX|eg|EG)?\.?)?|L\.? ?O\.?|D\.? ?L\.?|[DL]\.) ?(\d{1,5})/((?:19|20)\d\d)"
            + END,
            lambda m: (
                (like("A", name) if starts_line(m) else name) + f" {cardinal(int(m[2]))} de {full_year(m[3])}"
                if (name := LAWS[re.sub(r"[. ]", "", m[1]).upper()])
                else None
            ),
        )
        yield (
            r"(?<!\w)G\. ?P\. (?=(?:Popular|Socialista|Mixto|Común|(?:do )?(?:BNG|PP|PSOE|PSdeG))(?!\w))",
            lambda _: "Grupo Parlamentario ",
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*#])[*#]+\d+(?:[*#]+\d*)*#(?!\w)",
            lambda m: " ".join({"*": "asterisco", "#": "grella"}.get(s) or cardinal(int(s)) for s in m[0]),
        )
        yield (
            START + rf"(?:{HELPLINES}|116 ?\d{{3}})" + END,
            lambda m: (
                groups(m[0])
                if not is_unit(after(m))
                and (
                    m[0][0] == "0"
                    or " " in m[0]
                    or (
                        m[0] == "112"
                        and re.search(r"(?<!\w)(?:[oO]|[aA]o|[dn]o|polo) $", before(m))
                        and not re.match(rf" {LOWER}+s(?!\w)", after(m))
                    )
                    or (CALLS.search(before(m)) and not is_noun_next(after(m)))
                )
                else None
            ),
        )
        yield (
            r"(?<![\w.,/+-])\(?(?:\+|00(?=[1-9]))\s?(\d{1,3})\)?[ .-]?(\d(?:[ .-]?\d){6,12})(?!\w)",
            lambda m: (
                f"máis {cardinal(int(m[1]))}, {groups(m[2])}"
                if m[1] == "34" or re.search(r"[ .)-]", m[0])
                else f"máis {cardinal(int(m[1][:2]))}, {groups(m[1][2:] + m[2])}"
            ),
        )
        yield START + r"34 ([6-9]\d\d(?: ?\d{3}){2})" + END, lambda m: f"trinta e catro, {groups(m[1])}"
        # Nine digits that start with 6 to 9 are a telephone of Spain.
        yield (
            START + r"[6-9]\d\d(?:([ .-]?)\d{3}\1\d{3}|([ .-])\d\d\2\d\d\2\d\d|[ .-]\d{6}|[ .-]\d{3}[ .-]?\d{3})" + END,
            lambda m: None if is_unit(after(m)) or (m[1] == "." and is_noun_next(after(m))) else groups(m[0]),
        )
        # Two telephones side by side.
        yield r"(?<=\d[ .-]\d{3}) (?=[6-9]\d\d(?:[ .-]\d{3}[ .-]\d{3}|\d{6})(?!\d))", lambda _: ", "
        yield (
            START + r"(\d{4})[ -]?([B-DF-HJ-NP-TV-Z]{3})(?!\w)",
            lambda m: f"{spelled(m[1])} {m[2]}" if re.search(r"(?i)matr[ií]cula[^.\n]{0,15}$", before(m)) else None,
        )
        yield r"(?<!\w)C\.? ?P\.?:? ?(\d{5})(?!\w)", lambda m: f"código postal {spelled(m[1])}"
        yield START + r"\d\d[ .]\d{3}[ .]\d\d[ .]\d\d" + END, lambda m: groups(m[0])
        yield r"(?<=ISBN)(\W{0,3}(?:1[03]:? )?)(\d[\d-]{8,}[\dXx])", lambda m: m[1] + groups(m[2])
        yield (
            r"(?<!\w)(ES|PT)(\d\d(?:[ -]?\d{4}){4,6})(?!\w)",
            lambda m: f"{m[1]} {groups(m[2])}",
        )
        # An identity card: "12345678Z".
        yield START + r"(\d{8})[ -]?([A-Z])(?!\w)", lambda m: f"{groups(m[1])}, {m[2]}"
        yield (
            START + r"\d+(?:[ -]\d+){0,6}(?!\w|[.,:/-]\d)",
            lambda m: (
                groups(m[0])
                if (code := CODE.search(before(m)))
                and (len(m[0]) > 4 or re.match(r"(?i)pin|c[óo]digo|clave|contras", code[0]))
                and not is_unit(after(m))
                and not is_noun_next(after(m))
                else None
            ),
        )
        # "15701 Santiago" at the start of a line, after a comma or after "C.P.".
        yield (
            START + r"[0-5]\d{4}(?!\w|[.,]\d)",
            lambda m: (
                groups(m[0])
                if re.search(r"(?:^|[\n,(–-] ?)$", before(m)) and re.match(rf"[ ,-]+{UPPER}|$", after(m))
                else None
            ),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            r"(?<![\w-])L ?(-|–|a) ?([VSD])(?![\w-])",
            lambda m: f"luns a {DAYS[m[2]]}",
        )
        yield (
            r"(?<![\w-])([Ll]u) ?[-–] ?(xo|ve|s[áa]|do)(?![\w-])",
            lambda m: f"{like(m[1], 'luns')} a {DAYS[m[2].replace('sa', 'sá')]}",
        )
        yield (
            r"(?<![\w-])(?i:(lu|ma|mé|xo|ve|sá))\. (?=\d\d?(?!\w|[.,/%]\d| ?%))",
            lambda m: like(m[1], DAYS[m[1].lower()]) + " ",
        )
        yield (
            r"(?<![\w-])(?i:(lun|mér|xov|sáb|dom))\.(?= [a-záéíóúñ(])",
            lambda m: like(m[1], DAYS[m[1].lower()]),
        )
        # "Mar." and "dom." are days in front of a number, and with another day.
        short = longest_first(name for name in DAYS if len(name) == 3)
        full = "|".join(dict.fromkeys(DAYS.values()))
        yield (
            rf"(?<![\w-])(?i:({short}|{full}))\.?(\s?[-–/]\s?| a | e | ou )(?i:({short}|{full}))(?!\w){SHORT_STOP}",
            lambda m: (
                like(m[1], DAYS.get(m[1].lower(), m[1].lower()))
                + {"-": " a ", "–": " a ", "/": " e "}.get(m[2].strip(), m[2])
                + DAYS.get(m[3].lower(), m[3].lower())
            ),
        )
        yield (
            rf"(?<![\w-])((?i:{short}))\.?(?=,? \d\d?(?:[:/h-]\d| ?(?:h|de|{MONTH})\b|[.,;)]?(?:\s|$)))",
            lambda m: like(m[1], DAYS[m[1].lower()]) if m[1].lower() not in {"mar", "ven"} or "." in m[0] else None,
        )
        # "Xan. 2023", "xuñ.-set.".
        brief = longest_first(name for name in MONTHS if len(name) < 5 and name not in {"maio", "mayo"})
        yield (
            rf"(?<![\w-])(?<!\d )(?i:({brief}))\.?(?: ?[-–/] ?(?i:({brief}))(?!\w)\.?)?(?= (?:de )?{YEAR}(?!\w))",
            lambda m: (
                like(m[1], month(m[1]))
                + (f" a {month(m[2])}" if m[2] else "")
                + ("" if after(m).startswith(" de") else " de")
            ),
        )
        yield (
            rf"(?<![\w-])(?i:({brief}))\.?[-–/](?i:({brief}))(?!\w)",
            lambda m: f"{like(m[1], month(m[1]))} a {month(m[2])}",
        )
        yield (
            START + r"((?:19|20)\d\d)([-/.])(\d\d?)\2(\d\d?)(?=T\d|" + END + ")",
            lambda m: date(m[4], m[3], m[1]),
        )
        yield (
            START + r"(\d\d?)(?:([/.])(\d\d?))?" + DASH + r"(\d\d?)([/.])(\d\d?)(?:\5(\d{4}|\d\d))?" + END,
            self._date_range,
        )
        # The life of a person: "30.12.1879-14.04.1950".
        yield (
            START + rf"(\d\d?)([/.])(\d\d?)\2(\d{{4}}){DASH}(\d\d?)\2(\d\d?)\2(\d{{4}})" + END,
            lambda m: (
                f"{first} a {last}" if (first := date(m[1], m[3], m[4])) and (last := date(m[5], m[6], m[7])) else None
            ),
        )
        yield (
            START + r"(\d\d?)([/. -])(I{1,3}|I?V|VI{1,3}|I?X|XI{1,2})\2((?:19|20)\d\d)" + END,
            lambda m: date(m[1], str(from_roman(m[3])), m[4]),
        )
        yield (
            rf"(?<={LOWER}{LOWER})([0-3]\d)([/.-])([01]\d)\2((?:19|20)\d\d)" + END,
            lambda m: f" {said}" if (said := date(m[1], m[3], m[4])) else None,
        )
        yield (
            START + r"(\d\d?)([/.-]) ?(\d\d?)\2 ?((?:1\d|20)\d\d|\d\d)" + END,
            lambda m: (
                None
                if (m[2] == "." and (VERSION.search(before(m)) or len(m[1] + m[3] + m[4]) < 6))
                or (m[2] == "-" and len(m[4]) == 2 and not ON_DAY.search(before(m)))
                else date(m[1], m[3], m[4])
            ),
        )
        # The years of "a tempada 11/12".
        yield (
            START + r"(\d\d)/(\d\d)" + END,
            lambda m: (
                f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}"
                if SCHOOL_YEAR.search(before(m)) and int(m[2]) == (int(m[1]) + 1) % 100
                else None
            ),
        )
        yield START + r"(\d\d?)/(\d\d?)" + END, self._slash_date
        yield START + r"(\d\d?)\.(\d\d?)" + END, self._point_date
        yield START + rf"0([1-9])(?= (?i:de) {MONTH})", lambda m: cardinal(int(m[1]))
        yield (
            (
                r"(?<![\w-])(Xan|Feb|Abr|Xuñ|Xul|Ago|Out|Nov|Dec)\.? ([1-9]|[12]\d|3[01])"
                r"(?:,? ((?:19|20)\d\d)(?!\w)|(?=[,;)]|\.?\s*$|\. [A-Z]))"
            ),
            lambda m: date(m[2], str(MONTHS[m[1].lower()]), m[3]),
        )
        yield (
            START + r"([0-3]\d)[.-]([01]\d)" + END,
            lambda m: (
                date(m[1], m[2])
                if re.search(r"(?i)(?<!\w)(?:día|o|do|ao) $", before(m))
                and not is_noun_next(after(m))
                and not is_unit(after(m))
                else None
            ),
        )
        yield (
            START + r"(0[1-9]|1[0-2])/((?:19|20)\d\d)" + END,
            lambda m: (
                None
                if LAW.search(before(m))
                else f"{list(dict.fromkeys(map(month, MONTHS)))[int(m[1]) - 1]} de {full_year(m[2])}"
            ),
        )
        # "23deSetembrode2002" of a page that lost its spaces.
        yield (
            rf"(?<!\w)(\d\d?)de((?i:{longest_first(MONTHS)}))de(\d{{4}})(?!\w)",
            lambda m: date(m[1], str(MONTHS[m[2].lower()]), m[3]),
        )
        yield (
            START + rf"(\d\d?)(?:[ -]|\. |/)({MONTH})(?:\.(?= \d|[-/,)]))?(?:(?: de | |-|/|, )({YEAR})(?!\w|[.,]\d))?",
            self._short_date,
        )
        yield (
            rf"(?<!\w)(?<!\d )(?<!\d de )({MONTH}) (\d\d?), ({YEAR})" + END,
            lambda m: date(m[2], str(MONTHS[m[1].lower()]), m[3]),
        )
        yield (
            rf"(?<!\w)(?<=\d de )({MONTH})(?=\.? (?:de )?\d{{4}})",
            lambda m: month(m[1]) if len(m[1]) < 5 and m[1].lower() not in {"maio", "mayo"} else None,
        )
        # "Os anos '80", "o 36".
        yield r"(?<!\w)['´’‘](\d\d)(?:s)?(?![\w'’´])", lambda m: cardinal(int(m[1]))
        yield START + r"(\d{0,2}[1-9]0)['’´]?s(?!\w)", lambda m: cardinal(int(m[1]))
        yield START + rf"({YEAR})(\s?[-–—/]\s?)(\d\d(?:\d\d)?)" + END, self._years

    @staticmethod
    def _short_date(m: re.Match[str]) -> str | None:
        name = m[2].lower()
        if (
            not is_date(m[1])
            or (name in {"mar", "set", "dec"} and not (m[3] or "." in m[0]))
            or (name == "out" and after(m).startswith(" of"))
        ):
            return None
        return date(m[1], str(MONTHS[name]), m[3])

    @staticmethod
    def _date_range(m: re.Match[str]) -> str | None:
        day, _, of, last, sign, last_of, year = m.groups()
        if not is_date(day, of or "1") or not is_date(last, last_of) or (sign == "." and not year):
            return None
        if not of and (int(day) >= int(last) or not (year or ON_DAY.search(before(m)))):
            return None
        joint = " e " if BETWEEN.search(before(m)) else " ao "
        return f"{date(day, of) if of else cardinal(int(day))}{joint}{date(last, last_of, year)}"

    @staticmethod
    def _slash_date(m: re.Match[str]) -> str | None:
        ahead, follows = before(m), after(m)
        fraction = int(m[1]) < int(m[2]) and int(m[2]) < 11 and int(m[1]) < 4
        if (
            not is_date(m[1], m[2])
            or is_unit(follows)
            or RATED.search(ahead)
            or PRESSURE.search(ahead)
            or LAW.search(ahead)
            or re.match(r" (?:partes?|estrelas|puntos|de (?:final|hora|litro|quilo))(?!\w)", follows)
            or (fraction and (not ON_DAY.search(ahead) or starts_line(m) or is_noun_next(follows)))
            or (not ON_DAY.search(ahead) and len(m[1] + m[2]) < 4)
            or LABEL.search(ahead)
        ):
            return None
        return date(m[1], m[2])

    @staticmethod
    def _point_date(m: re.Match[str]) -> str | None:
        """The day of "ata o 3.5" and "o 27.12". Decimals have a comma, but some people write a point."""
        ahead, follows = before(m), after(m)
        if (
            m[1][0] == "0"
            or is_unit(follows)
            or is_noun_next(follows)
            or re.match(r" (?:de|por|sobre)(?!\w)|\s?[xX×%]", follows)
        ):
            return None
        whole = len(m[1] + m[2]) == 4 and (
            re.search(r"(?i)(?<!\w)(?:o|do|ao) $", ahead) or (int(m[1]) > 24 and re.match(r": ", follows))
        )
        return date(m[1], m[2]) if whole or UNTIL.search(ahead) else None

    @staticmethod
    def _years(m: re.Match[str]) -> str | None:
        first, sign, last = m.groups()
        ahead = before(m)
        if LAW.search(ahead) or (len(last) == 4 and not re.match(YEAR, last)):
            return None
        if len(last) == 2 and int(last) <= int(first[2:]) and last != "00":
            return None
        plain = "/" in sign or SCHOOL_YEAR.search(ahead) or int(last) == int(first) + 1
        joint = " " if plain else " e " if BETWEEN.search(ahead) else " a "
        return f"{cardinal(int(first))}{joint}{cardinal(int(last))}"

    def _laws(self) -> Iterable[Step]:
        yield (
            START + r"(\d{1,5})/((?:19|20)\d\d)" + END,
            lambda m: f"{cardinal(int(m[1]))} de {full_year(m[2])}",
        )
        yield r"(?<!\w)§§? ?(?=\d)", lambda _: "parágrafo "
        books = longest_first(BOOKS)
        yield (
            rf"(?<!\w)(?:([12])ª? )?({books})\.? (\d{{1,3}})(?:[,:] ?(\d{{1,3}}))(?:[-–](\d{{1,3}}))?" + END,
            lambda m: (
                (f"{ordinal(int(m[1]), fem=True)} " if m[1] else "")
                + f"{BOOKS[m[2]]} {cardinal(int(m[3]))}, {cardinal(int(m[4]))}"
                + (f" a {cardinal(int(m[5]))}" if m[5] else "")
            ),
        )
        # The numbers of headings and parts: "6.1.", "A.1.3", "artigo 68.4".
        yield (
            START + r"(\d{1,3}(?:\.\d{1,3}){2,})(?!\w)|(?<=\b[A-Z]\.)(\d\d?(?:\.\d\d?)*)(?!\w)",
            lambda m: self._points(m[0]) if m[2] or not re.fullmatch(N, m[0]) else None,
        )
        yield (
            START + r"(\d{1,3}\.\d{1,2})(?!\w(?!\))|[.,]\d)",
            lambda m: (
                self._points(m[1])
                if not is_unit(after(m))
                and (
                    VERSION.search(before(m))
                    or m[1].endswith(".0")
                    or (re.match(rf"\.| {UPPER}", after(m)) and re.search(r"(?:^|[\n(] ?)$", before(m)))
                )
                else None
            ),
        )

        yield r"(?<=\d)\.(?=[a-z]\))", lambda _: " "

    @staticmethod
    def _points(written: str) -> str:
        return " punto ".join(number(part) for part in written.split("."))

    def _times(self) -> Iterable[Step]:
        yield (
            START + r"(\d\d?)(?:[:.]([0-5]\d))? ?([AaPp])\.? ?[Mm](?:\.|(?!\w))" + SHORT_STOP,
            lambda m: (
                f"{clock(m[1], m[2])} da {part_of_day(int(m[1]), m[3].lower())}".replace(
                    "doce da tarde", "doce do mediodía"
                )
                + full_stop(m)
                if int(m[1]) < 13
                else None
            ),
        )
        # "1:45:30" lasts, and "20:26:35" is a moment.
        yield (
            r"(?:" + START + r"|(?<=\dT))(\d\d?):([0-5]\d):([0-5]\d)(?:Z|\+\d\d:?\d\d)?(?!\w|[.,:]\d)",
            lambda m: (
                f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} e {self._lasting(m[3], 's')}"
                if len(m[1]) == 1 or int(m[1]) > 23
                else f"{clock(m[1], m[2])}" + (f" e {self._lasting(m[3], 's')}" if m[3] != "00" else "")
            ),
        )
        yield START + r"([01]?\d|2[0-4])h:([0-5]\d)" + END, lambda m: clock(m[1], m[2], hours=True)
        yield r"(?<=\d)T(?=\d\d:\d\d)|(?<=\d) (?=\d\d?:\d\d(?!\d))", lambda _: ", "
        # The time of a race.
        yield (
            START + r"(\d\d?)[:'’]([0-5]\d)(?:[.,]|''|\")(\d\d?)(?!\w|[.,]\d)",
            lambda m: f"{self._lasting(m[1], 'min')}, {cardinal(int(m[2]))} coma {number(m[3])} segundos",
        )
        yield (
            START + r"(\d\d?)['’´′] ?([0-5]?\d)(?:''|’’|\"|”|″)(?!\w)",
            lambda m: f"{self._lasting(m[1], 'min')} e {self._lasting(m[2], 's')}",
        )
        # No clock has 49 hours.
        yield (
            START + r"(2[5-9]|[3-5]\d):([0-5]\d)" + END,
            lambda m: (
                f"{self._lasting(m[1], 'min')} e {self._lasting(m[2], 's')}" if LASTED.search(before(m)) else None
            ),
        )
        yield (
            START + r"(\d\d?)[.:]([0-5]\d)(?= minutos)",
            lambda m: f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}",
        )
        yield (
            START + r"(\d\d?) ?[hH] ?([0-5]?\d) ?(?:min|m|')(?: ?([0-5]?\d) ?(?:s|seg|''|\"))?(?!\w)" + SHORT_STOP,
            lambda m: (
                f"{self._lasting(m[1], 'h')}, {self._lasting(m[2], 'min')} e {self._lasting(m[3], 's')}"
                if m[3]
                else f"{self._lasting(m[1], 'h')} e {self._lasting(m[2], 'min')}"
            ),
        )
        yield (
            START
            + TIME.replace("))", "))?")
            + rf"({HOURS})?"
            + DASH
            + TIME.replace("))", "))?")
            + rf"({HOURS})?"
            + END,
            self._time_range,
        )
        yield (
            START + r"([01]?\d|2[0-4])[,]([0-5]\d)" + HOURS,
            lambda m: clock(m[1], m[2], hours=True) if AT_CLOCK.search(before(m)) else None,
        )
        yield (
            rf"(?:{START}|(?<=\dT)){TIME}(?:({HOURS})|(?!\d|\w|[.,:/]\d))",
            self._time,
        )
        yield (
            r"(?<!\w)(ás|á|as|das|da) 1(?=[.,;)]?(?:\s*$| (?:e|da|do|ou|ás|menos|en) )(?!\d))",
            lambda m: f"{m[1]} unha" if m[1] in {"á", "da"} else None,
        )

    @staticmethod
    def _lasting(digits: str, unit: str) -> str:
        return f"{cardinal(int(digits), fem=bool(UNITS[unit][2]))} {unit_name(unit, str(int(digits)))}"

    @staticmethod
    def _time(m: re.Match[str]) -> str | None:
        hour, sign, minutes, hours = m.groups()
        ahead, follows = before(m), after(m)
        if (
            sign == ":"
            and not AT_CLOCK.search(ahead)
            and (RATIO.search(ahead) or (SCORE.search(ahead) and hour[0] != "0" and int(minutes) < 10))
        ):
            return None
        if sign in "hH" and int(hour) < 7 and not AT_CLOCK.search(ahead):
            return f"{Rules._lasting(hour, 'h')} e {Rules._lasting(minutes, 'min')}"
        if sign in "'’´" and not (hours or AT_CLOCK.search(ahead)):
            return None
        # "O luns subiu de 1.20 a 1.35 euros."
        rest = re.sub(r"^ (?:a|ás|e|ata as) \d\d?(?:[.:]\d\d)?(?!\d)", "", follows)
        if sign == "." and not hours and is_unit(rest) and not re.match(HOURS, rest):
            return None
        if sign == "." and not (
            hours
            or (AT_CLOCK.search(ahead) and not is_unit(follows) and not is_noun_next(follows))
            or re.match(r" (?:da|do) (?:mañá|tarde|noite|mediodía)", follows)
            or (AFTER_DATE.search(ahead) and minutes in {"00", "15", "30", "45"})
            or (CLOCK_NEAR.search(ahead) and re.match(rf" (?:a|ás|e|ata as) {TIME}(?!\d)", follows))
            or re.match(rf" (?:a|ás|e|ata as) {TIME}{HOURS}", follows)
            or (CLOCK_NEAR.search(ahead) and re.search(rf"\d[.:]\d\d{HOURS}? (?:a|e) $", ahead))
            or (int(minutes) % 15 == 0 and CLOCK_NEAR.search(ahead) and re.match(r" a \d\d?(?![.,]?\d)", follows))
            or re.match(rf" (?:a|ás) {TIME} (?:de |os )?{FULL_DAY}", follows)
            or (re.match(rf" (?:de |os )?{FULL_DAY}", follows) and re.search(r"\d[.:]\d\d (?:a|ás) $", ahead))
        ):
            return None
        return clock(hour, minutes, hours=bool(hours))

    @staticmethod
    def _time_range(m: re.Match[str]) -> str | None:
        hour, sign, minutes, first_hours, last, last_sign, last_minutes, hours = m.groups()
        if not (minutes or last_minutes) or SCORE.search(before(m)):
            return None
        if (
            ":" not in {sign, last_sign}
            and "h" not in {sign, last_sign}
            and not (hours or first_hours or CLOCK_NEAR.search(before(m)) or AFTER_DATE.search(before(m)))
        ):
            return None
        joint = " e " if BETWEEN.search(before(m)) else " a "
        if starts_line(m) and minutes == last_minutes == "00":
            return f"De {clock(hour, minutes)} a {clock(last, last_minutes, hours=True)}"
        return clock(hour, minutes, hours=bool(first_hours)) + joint + clock(last, last_minutes, hours=bool(hours))

    def _ordinals(self) -> Iterable[Step]:
        sign = r"(?:\.?[ºª°]|\.?(?:er|ero|era|eiro|eira|do|da)(?!\w)|\.?(?<=\d)[oa](?!\w))"
        yield (
            START + rf"(\d{{1,3}})({sign})(s)?(?![a-zà-ú\d°])",
            self._nth,
        )

    @staticmethod
    def _nth(m: re.Match[str]) -> str | None:
        value, sign, many = int(m[1]), m[2], m[3] or ""
        ahead, follows = before(m), after(m)
        if sign[-1] in "º°" and (
            (re.match(r" ?[CF]\b", follows) and not (value < 13 and (AT_HOME.search(ahead) or SCHOOL.match(follows))))
            or re.match(r"(?i) ?(?:cent[íi]grados|celsius)", follows)
            or (sign == "°" and not is_noun_next(follows) and not re.match(r"[ABDEG-Z]\b", follows))
            or (TEMPERATURE.search(ahead) and not is_noun_next(follows))
            or re.search(r"(?:^|\s)[-−]$|(?<!\w)entre (?:os )?(?:\d+[º°] e (?:os )?)?$", ahead)
            or (
                value > 12
                and not is_noun_next(follows)
                and not re.search(r"(?i)(?<!\w)(?:o|no|do|ao|posto|en) $", ahead)
            )
            or (value > 12 and re.match(r" (?:en|á sombra|ao sol|de (?:máxima|mínima|temperatura))(?!\w)", follows))
        ):
            return None
        fem = sign[-1] in "ªa" or bool(is_feminine(follows) and not re.match(rf" {UPPER}", follows))
        return ordinal(value, fem=fem) + many

    def _money_steps(self) -> Iterable[Step]:
        yield (
            rf"(?<![^\W_])(-|−)?({SIGNS})\s?({N})(?:{DASH}(?:{SIGNS})?\s?({N}))?(?:\s?({BIGS}))?{PERS}(?!\d)",
            self._sign_first,
        )
        yield (
            (
                rf"(?:(?<!\S)[-−](?=\d)|{START})(?:({N})\s?(?:{MONEYS})?{DASH})?({N})(?:\s?({BIGS}))?"
                rf"(?: de)?(?:[.,]-+)?\s?({MONEYS}){PERS}"
            ),
            self._money_last,
        )
        yield (
            rf"(?<=\w )(?:(mill\.?|M|k) ?)?€(?!\w){PERS}",
            lambda m: (f"{BIG[m[1]][1]}{' de' if BIG[m[1]][2] > 1000 else ''} " if m[1] else "") + "euros" + per(m[2]),
        )
        yield r"(?<=[ºª])\s?[-–]\s?(?=\d{1,3}[ºª])", lambda _: " a "
        yield (
            rf"(?<=[a-z])/({longest_first(name for name in PER if len(name) > 1)})(?!\w)",
            lambda m: (
                per(m[1])
                if re.search(
                    COUNTED_THINGS,
                    before(m),
                )
                else None
            ),
        )

    def _sign_first(self, m: re.Match[str]) -> str:
        minus, money, one, two, big, what = m.groups()
        # "$19,662" has thousands.
        one = re.sub(r"^(\d{1,3}),(\d{3})$", r"\1.\2", one)
        first = f"{number(one)} a " if two else ""
        return ("menos " if minus else "") + first + amount(two or one, money, big) + per(what)

    def _money_last(self, m: re.Match[str]) -> str | None:
        one, two, big, money, what = m.groups()
        ahead = before(m)
        # "1.459 €/l" has the point of the pump.
        if what in {"l", "L", "litro", "kWh", "kwh"}:
            two = re.sub(r"^(\d)\.(\d{3})$", r"\1,\2", two)
        first = "menos " if m[0][0] in "-−" else ""
        if one:
            first += number(one, fem=bool(MONEY[money][2])) + (" e " if BETWEEN.search(ahead) else " a ")
        return first + amount(two, money, big) + per(what) + full_stop(m)

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings and what else has a slash or a colon."""
        yield (
            r"(?<=\d) ?([+*−:/xX×–-]) ?(?=\d+(?:[.,]\d+)?(?: ?[+*−:/xX×–-] ?\d+)* ?=)",
            lambda m: f" {SUMS[m[1]]} ",
        )
        yield (
            START + r"1/(2|4|8|16|32) (?:de )?(final)(?!\w)",
            lambda m: {
                "2": "semifinal",
                "4": "cuartos de final",
                "8": "oitavos de final",
                "16": "dezaseisavos de final",
            }.get(m[1], "trinta e dousavos de final"),
        )
        yield (
            START + rf"(?:(\d+) )?([1-9])/([1-9]\d?)(?:\s?({UNIT}))?(?![^\W_]|[,:/-]\d|\.\d)",
            lambda m: self._fraction(m, m[1], int(m[2]), int(m[3]), m[4]) if self._is_fraction(m) else None,
        )
        yield (
            rf"(?<![\w.,/])(?:(\d+) ?)?([½¼¾⅓⅔])(?:\s?({UNIT}))?",
            lambda m: self._fraction(m, m[1], *FRACTIONS[m[2]], m[3]),
        )
        yield (
            START + r"(\d{2,3})/(\d{2,3}) ?mmHg(?!\w)",
            lambda m: f"{number(m[1])} sobre {number(m[2])} milímetros de mercurio",
        )
        yield (
            START + r"(\d{1,3}(?:[.,]\d+)?) ?/ ?(\d{1,3})" + END,
            lambda m: (
                f"{number(m[1])} sobre {number(m[2])}"
                if RATED.search(before(m))
                or (m[2] == "10" and re.search(r"(?i)(?<!\w)(?:un|sacou|sacei|tiven) $", before(m)))
                or PRESSURE.search(before(m))
                or re.match(" (?:puntos|estrelas)", after(m))
                else None
            ),
        )
        yield (
            START + r"(\d+) ?: ?(\d+)" + END,
            lambda m: (
                f"{number(m[1])} a {number(m[2])}"
                if RATIO.search(before(m)) or m[1] == "1" or SCORE.search(before(m))
                else f"{number(m[1])}{' ' if re.fullmatch(r'[2-5]\d:[0-5]\d', m[0]) else ', '}{number(m[2])}"
            ),
        )
        yield (
            START + r"\d{1,4}(?:/\d{1,4})+" + END,
            lambda m: (" " if SCHOOL_YEAR.search(before(m)) else " barra ").join(
                number(part) for part in m[0].split("/")
            ),
        )

    @staticmethod
    def _is_fraction(m: re.Match[str]) -> bool:
        top, bottom = int(m[2]), int(m[3])
        usual = (top, bottom) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4), (1, 5), (1, 8), (1, 10)}
        return (
            top < bottom
            and not LABEL.search(before(m))
            and (usual or bool(m[4]) or bool(re.match(r" (?:de|dos?|das?|partes)(?!\w)", after(m))))
        )

    @staticmethod
    def _fraction(m: re.Match[str], whole: str | None, top: int, bottom: int, unit: str | None) -> Said:
        """The 1/2 of "1/2 cunca" is "media", "1 1/2 h" is "unha hora e media", "3/4 partes" "tres cuartas partes"."""
        fem = bool(UNITS[unit][2]) if unit else bool(is_feminine(after(m)))
        parts = re.match(r" partes?(?!\w)", after(m))
        one, many = (UNITS[unit][0], UNITS[unit][1]) if unit else ("", "")
        half = "media" if fem else "medio"
        if bottom == 2:
            if whole and unit:
                return f"{cardinal(int(whole), fem=fem)} {one if whole == '1' else many} e {half}"
            # "1½ horas" is "unha hora e media".
            if whole and (noun := re.match(rf" ({LOWER}{{3,}})(?!\w)", after(m))) and noun[1] not in STOP:
                name = re.sub("(?<=[aeiou])s$", "", noun[1]) if whole == "1" else noun[1]
                return f"{cardinal(int(whole), fem=fem)} {name} e {half}", m.end() + noun.end()
            return f"{cardinal(int(whole), fem=fem)} e {half}" if whole else half + (f" {one}" if unit else "")
        names = {3: "terzo", 4: "cuarto"}
        name = names.get(bottom) or (
            ordinal(bottom) if bottom < 11 else f"{cardinal(bottom)}avo".replace("eavo", "avo")
        )
        if parts:
            name = {3: "terceira"}.get(bottom) or f"{name[:-1]}a"
        said = f"{cardinal(top, fem=bool(parts))} {name}{'s' if top > 1 else ''}"
        said = f"{cardinal(int(whole), fem=fem)} e {said}" if whole else said
        return said + (f" de {one if not whole or whole == '0' else many}" if unit else "")

    def _sums(self) -> Iterable[Step]:
        yield START + r"(\d{1,2})[x×](?= [a-záéíóúñ]{2})", lambda m: f"{cardinal(int(m[1]), fem=True)} veces"
        yield r"(?:\+/?-|±)\s?(?=\d)", lambda _: "máis menos "
        yield rf"(?<!\S)\+(?={N} ?[€$])", lambda _: "máis "
        yield r"(?<=UTC|GMT)\+(?=\d)", lambda _: " máis "
        yield r"(?<!\w)[~≈]\s?(?=\d)", lambda _: "aproximadamente "
        yield (
            rf"(?<![^\s(])(?<![\w€%)] )\+ (?={N} {LOWER}{{3}})",
            lambda _: "máis de ",
        )
        yield (
            rf"(?<![\w.,])({N})\s?({UNIT})?\s?[xX×*]\s?({N})(?:\s?({UNIT})?\s?[xX×*]\s?({N}))?(?:\s?({UNIT}))?(?!\w|[.,]\d)",
            self._size,
        )
        yield (
            (
                r"(?<=[\w)%]) ?([=×÷≥≤≈])(?<![a-z]{2}=) ?(?=[\w(-])"
                r"|(?<=\d) ([+*−:/–-]) (?=\d+(?:[.,]\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<=[\w€%)]) (\+) (?=\w)"
            ),
            lambda m: f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield START + r"(\d+) ?[xX×](?= [^\W\d_]{2}|\s?$)", lambda m: f"{cardinal(int(m[1]))} por"
        yield r"(?<!\w)[xX×] ?(?=\d)", lambda _: "por "

    @staticmethod
    def _size(m: re.Match[str]) -> str:
        one, unit_one, two, unit_two, three, unit = m.groups()
        said = [
            number(value) + (f" {unit_name(own, value)}" if own else "")
            for value, own in ((one, unit_one), (two, unit_two if three else unit_two or unit), (three, unit))
            if value
        ]
        return " por ".join(said)

    def _romans(self) -> Iterable[Step]:
        yield KING, self._king
        yield (
            r"(?<!\w)([Ss])(?:(s?)|[ée]c)\. ?([IVX]+)(?:( ?[-–] ?| a | e )([IVX]+))?(?!\w)",
            lambda m: (
                like(m[1], f"século{'s' if m[2] else ''} {first}")
                + (f"{' e ' if m[4] == ' e ' else ' a '}{self._century(m[5])}" if m[5] else "")
                if (first := self._century(m[3])) and (not m[5] or self._century(m[5]))
                else None
            ),
        )
        yield (
            r"(?<![\w.'’&-])([IVX]+)([-–/])([IVX]+)(?![\w'’&-]|\.\w)",
            lambda m: (
                f"{self._century(m[1])}{' a ' if m[2] != '/' else ' '}{self._century(m[3])}"
                if self._century(m[1]) and self._century(m[3])
                else None
            ),
        )
        yield (
            rf"(?<![\w.'’&-])([IVX]+)\.?[ºª]? (?=((?i:{EVENTS})(?!\w))?)",
            self._event,
        )
        yield r"(?<![\w.'’&-])([IVX]+)(?![\w'’&-]|\.\w)", self._roman

    @staticmethod
    def _century(digits: str) -> str:
        value = from_roman(digits)
        return "" if roman(value) != digits else ordinal(value) if value < 11 else cardinal(value)

    def _king(self, m: re.Match[str]) -> str | None:
        value = from_roman(m[2])
        if roman(value) != m[2]:
            return None
        return f"{m[1]} {ordinal(value, fem=m[1] in KINGS['f']) if value < 11 else cardinal(value)}"

    @staticmethod
    def _event(m: re.Match[str]) -> str | None:
        """Say "a II Guerra", "o X Congreso", "da I Copa"."""
        value, follows = from_roman(m[1]), after(m)
        article = re.search(
            r"(?i)(?<!\w)(?:([oa]|un|unha)|[dn]([oa])|ao|á|c[oa]|pol[oa]|dun|dunha|súa|seu) $", before(m)
        )
        if roman(value) != m[1] or CENTURY.search(before(m)) or ROMAN_LABEL.search(before(m)):
            return None
        if not m[2] and not (article and re.match(UPPER, follows)):
            return None
        noun = is_feminine(f" {re.match(r'\w*', follows)[0].lower()}") if m[2] else None
        if noun is None and article:
            noun = article[0].strip().lower() in {"a", "unha", "da", "na", "á", "ca", "coa", "pola", "dunha", "súa"}
        said = ordinal(value, fem=bool(noun))
        return f"{re.sub(r'(?<=[oa])(?= |$)', 's', said) if re.match(r'\w+[aeo]s(?!\w)', follows) else said} "

    def _roman(self, m: re.Match[str]) -> str | None:
        value = from_roman(m[1])
        if roman(value) != m[1]:
            return None
        if CENTURY.search(before(m)):
            return self._century(m[1])
        if ROMAN_LABEL.search(before(m)):
            return cardinal(value)
        # "X" may be anything, and "I" and "V" are mostly letters.
        return cardinal(value) if len(m[1]) > 1 and re.search(rf"{LOWER}{{2}} $", before(m)) else None

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers: "AP-9", "S7", "covid-19", "C10H12"."""
        yield r"(?<!\w)K[Mm] ?0(?![\w.,]\d|\w)", lambda _: "quilómetro cero"
        yield (
            r"(?<=\b[Nn]a )(\d\d?) ?[Kk](?!\w)|(?<=\b[Oo]s )(\d\d?) ?K(?!\w)",
            lambda m: f"{cardinal(int(m[1] or m[2]))} K",
        )
        # "O 8-M", "o 25-N".
        yield START + r"(\d\d?)-([MNAXFO])(?!\w)", lambda m: f"{cardinal(int(m[1]))} {m[2]}"
        yield START + r"([248])K(?!\w)", lambda m: f"{cardinal(int(m[1]))} K"
        yield (
            r"(?<![\w.,/])([^\W\d_]+)(-)?(\d+)((?:[^\W\d_]+\d+)*)([^\W\d_]{0,3})(?!\w|[.,]\d)",
            self._code,
        )

    @staticmethod
    def _code(m: re.Match[str]) -> str | None:
        letters, dash, digits, more, last = m.groups()
        if letters in MONEY or f"{letters}{digits}" in UNITS or (letters.islower() and len(letters) < 3 and not dash):
            return UNITS[m[0]][1] if m[0] in UNITS and re.search(r"[\d\w] $", before(m)) else None
        if more or last:
            parts = re.findall(r"\d+|[^\W\d_]+", m[0])
            return " ".join(number(part) if part.isdigit() else part for part in parts)
        whole = digits[0] != "0" and len(digits) < 5
        return f"{letters} {cardinal(int(digits)) if whole else groups(digits)}"

    def _numbers(self) -> Iterable[Step]:
        yield (
            START + r"(\d+(?:[.,]\d+)?)(?: ?(?:[\"”″]|''|’’)|-? ?(?:pulgadas|polg\.))(?!\w)",
            lambda m: (
                f"{number(m[1], fem=True)} polgadas"
                if (SCREEN.search(before(m)) or m[0][-1] in "s.")
                and not re.search(r"(?:^|[\s(])[\"”“][^\"”]*$", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d{1,3})(?: ?['’´′])(?![\w'’´])",
            lambda m: (
                None
                if re.search(r"(?:^|[\s(])['’‘´][^'’´]*$", before(m))
                # "Os 60'" are years, and "no minuto 85'" has its unit already.
                else cardinal(int(m[1]))
                if re.search(r"(?i)(?<!\w)minutos? $", before(m))
                or (
                    re.search(r"(?i)(?<!\w)(?:anos|os|dos|nos) $", before(m))
                    and re.match("[2-9]0", m[1])
                    and not re.match(r" (?:de|regulamentarios|iniciais|finais|primeiros)(?!\w)", after(m))
                )
                else f"minuto {cardinal(int(m[1]))}"
                if re.search(r"(?i)(?<!\w)(?:no|do|ao) $", before(m))
                else f"{cardinal(int(m[1]))} {unit_name('min', m[1])}"
            ),
        )
        yield (
            START + r"\d\d?(?:,\d\d?){2,}" + END,
            lambda m: ", ".join(number(part) for part in m[0].split(",")),
        )
        # "Xogan cun 4-3-3".
        yield (
            START + r"\d\d?(?:-\d\d?){2,}" + END,
            lambda m: " ".join(cardinal(int(part)) for part in m[0].split("-")),
        )
        # Sets of tennis: "6-3, 4-6 e 7-5".
        yield (
            START + r"(\d\d?)[-–](\d\d?)" + END,
            lambda m: (
                f"{cardinal(int(m[1]))} {cardinal(int(m[2]))}"
                if re.match(r"(?:,| e|;)? ?\d\d?[-–]\d\d?(?![\w-])", after(m))
                or re.search(r"(?<![\d-])\d\d?[-–]\d\d?(?:,| e|;)? $", before(m))
                else None
            ),
        )
        yield (
            rf"{START}({N})(?:\s?{UNIT})?{DASH}({N})(?:\s?({BIGS}))?(?:\s?({UNIT}){PERS})?(?!\d|[.,:/]\d)",
            self._range,
        )
        yield (
            r"(?<=\w )(\d\d?) (?=\d{2,3} ?[GT]B)",
            lambda m: f"{cardinal(int(m[1]))}, " if DEVICE.search(before(m)) else None,
        )
        yield (
            rf"(?<![\w./])(?<!\d[,:-])([-−–+](?=\d))?({N})(?:\s?({BIGS}))?\s?-?({UNIT}){PERS}{SHORT_STOP}",
            self._unit,
        )
        yield (
            rf"(?<![\w.,/:)-])([-−–+])(?=\d)({N})(?!\w)",
            self._signed,
        )
        yield (
            rf"(?<![\w.,])({N})\s?({BIGS})(?= de\b)?",
            self._big,
        )
        yield rf"(?<!\w)(?<!\d[.,])({N})(?!\d)", self._plain
        yield (
            r"(?<=\d)\s?[-–—]\s?(?=\d)",
            lambda m: ", " if re.match(r"\d+\.?[ºª]", after(m)) else " a " if " " in m[0] else " ",
        )
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)[.](?=\d)", lambda _: " punto "
        yield rf"(?<=\d)/(?=\d|{UPPER}{{1,3}}(?!\w))", lambda _: " barra "
        yield r"\d+", lambda m: groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else cardinal(int(m[0]))

    @staticmethod
    def _signed(m: re.Match[str]) -> str | None:
        # "-15 concellos" at the start of a line is a list.
        if (
            m[1] != "+"
            and starts_line(m)
            and (is_noun_next(after(m)) or "–" in m[1])
            and not after(m).startswith(" grao")
        ):
            return f"{m[1]} {number(m[2], fem=takes_feminine(m, m[2]))}"
        said = number(m[2], fem=takes_feminine(m, m[2]))
        if m[1] != "+":
            return f"menos {said}"
        # "+50 rutas" and "festa +18" are more than that, and "+3 puntos" is a sum.
        follows = after(m)
        least = is_noun_next(follows) and not re.match(r" (?:graos?|puntos?|gol(?:es)?|euros?)(?!\w)", follows)
        return f"máis {'de ' if least or m[2] in {'16', '18', '65'} else ''}{said}"

    @staticmethod
    def _big(m: re.Match[str]) -> str | None:
        # "3M" alone is a name.
        if m[2] == "M" and not re.match(rf" {LOWER}{{2}}", after(m)):
            return None
        fem = takes_feminine(m)
        of = BIG[m[2]][2] > 1000 and not m[2].startswith("mill") and is_noun_next(after(m))
        return scaled(m[1], m[2], fem=fem) + (" de" if of else "")

    @staticmethod
    def _unit(m: re.Match[str]) -> str | None:
        sign, value, big, unit, what = m.groups()
        ahead = before(m)
        if len(unit) == 1 and unit.isalpha() and DEVICE.search(ahead):
            return None
        # "21 L" of an address, "Celta 2 V": a capital apart from the number is a letter.
        if " " in m[0] and unit in {"L", "V", "H", "s"} and ((unit in "VH" and len(value) < 2) or STREET.search(ahead)):
            return None
        if unit == "hab." and int(split(value)[0]) > 15:
            unit = "habs."
        if unit == "ppm" and PULSE.search(ahead):
            return f"{number(value, fem=True)} pulsacións por minuto{full_stop(m)}"
        fem = bool(UNITS[unit][2])
        said = scaled(value, big, fem=fem) if big else number(value, fem=fem)
        bullet = sign and sign != "+" and starts_line(m) and unit[0] not in "°º%"
        lead = f"{sign} " if bullet else {"+": "máis ", None: ""}.get(sign, "menos ")
        return f"{lead}{said} {unit_name(unit, value if not big else '2')}{per(what)}{full_stop(m)}"

    @staticmethod
    def _range(m: re.Match[str]) -> str | None:
        one, two, big, unit, what = m.groups()
        ahead, follows = before(m), after(m)
        if DEVICE.search(ahead) or (" " in m[0] and re.fullmatch(r"\d+ [-–—−]\d.*", m[0])):
            return None
        fem = bool(UNITS[unit][2]) if unit else takes_feminine(m)
        falls = int(split(one)[0]) > int(split(two)[0])
        score = SCORE.search(ahead) or SCORE_AFTER.match(follows) or "0" in {one, two}
        if falls and not (big or unit or (score and len(one + two) < 5)):
            joint = " a " if len(one + two) == 2 else ", " if STREET.search(ahead) else " "
        else:
            joint = " e " if BETWEEN.search(ahead) else " a "
        if score and not (big or unit):
            fem = False
        first = scaled(one, big, fem=fem) if big and BIG[big][2] == 1000 else number(one, fem=fem)
        last = scaled(two, big, fem=fem) if big else number(two, fem=fem)
        return first + joint + last + (f" {unit_name(unit, one, two)}" if unit else "") + per(what) + full_stop(m)

    @staticmethod
    def _plain(m: re.Match[str]) -> str:
        written = m[1]
        whole, decimals = split(written)
        if len(whole) > 6 and written.isdigit():
            return groups(written)
        said = number(written, fem=takes_feminine(m, written))
        if not decimals and int(whole) and int(whole) % 10**6 == 0 and is_noun_next(after(m)):
            said += " de"
        return said

    def _words(self) -> Iterable[Step]:
        yield r"(?<![\w=<>-])>\s?(?=\d)", lambda _: "máis de "
        yield r"(?<![\w=<>-])<\s?(?=\d)", lambda _: "menos de "
        yield r"(?<=\d)\+(?!\w)", lambda _: " máis"
        yield rf"(?<=€)\s?\+\s?(?={LOWER})", lambda _: " máis "
        yield r"(?<=\w )%(?!\w)", lambda _: "por cento"
        yield r"(?<!\w)([Kk])[Mm]s?\.? ?(?=\d)", lambda m: like(m[1], "quilómetro ")
        yield rf"(?<=\w )({UNIT_NAMES})(?=[\s,;:.?!)]|$)", self._lone_unit
        yield r"(?<!\w)([RrCc])/ ?(?=([^\W\d_])?)", self._street
        yield (
            rf"(?<!\w)D\. (?={UPPER}{LOWER})",
            lambda m: (
                None
                if not re.search(rf"^$|(?<!\b{UPPER}\.)[ (\n]$", before(m))
                # The author of a book: "por D. Charnay (1863)".
                or re.match(r"[^\W\d_]+ \(\d{4}\)", after(m))
                else "Don "
                if starts_line(m) or (before(m)[-2:] == ". " and not re.search(r"Sr\. $", before(m)))
                else "don "
            ),
        )
        yield (
            (
                r"(?<![\w.])([xX]) (?=(?:fin|favor|iso|aquí|certo|exemplo|que|semana|persoa|festivo|vacacións|obras"
                r"|teléfono|correo|se|culpa|moito|tanto)(?!\w))"
            ),
            lambda m: like(m[1], "por "),
        )
        yield rf"(?<![\w.])S\. (?=(?:{longest_first(DATA['saints'])})(?!\w))", lambda _: "San "
        yield r"(?<!\w)p/(?=(?:persoa|noite|mes|día|hora|unidade)(?!\w))", lambda _: "por "
        yield r"(?<!\w)p/p(?!\w)", lambda _: "por persoa"
        yield rf"(?<!\w)([ps])/ ?(?=\d+ {LOWER}{{3}}|{LOWER}{{3}})", lambda m: {"p": "para ", "s": "sen "}[m[1]]
        yield r"(?<=[ªº] )(?:sem|and)\.", lambda m: {"s": "semestre", "a": "andar"}[m[0][0]]
        yield r"(?<!\w)resp\.(?= d[eo])", lambda _: "responsable"
        yield r"(?<![\w.])([Pp])\. ?(?=\d)", lambda m: like(m[1], "páxina ")
        # "Alumnos/as", "profesor/a", "tod@s".
        yield (
            rf"(?<!\w)({UPPER}?{LOWER}{{2,}}?)(o|os|or|ores)/(as?)(?!\w)",
            lambda m: f"{m[1]}{m[2]} {'e' if m[3] == 'as' else 'ou'} {m[1].lower()}{'or' if 'r' in m[2] else ''}{m[3]}",
        )
        yield r"(?<!\w)([Oo]s?)/(as?)(?!\w)", lambda m: f"{m[1]} {'e' if m[2] == 'as' else 'ou'} {m[2]}"
        yield r"(?<![\w@])([nd]?)@s(?![\w@.])", lambda m: f"{m[1]}os e {m[1]}as"
        yield rf"(?<!\w)({UPPER}?{LOWER}{{2,}})@s(?![\w@])", lambda m: f"{m[1]}os e {m[1].lower()}as"
        words = longest_first(WORDS)
        yield rf"(?i)(?<![\w.@/&'’-])(?:{words})(?![\w@&'’]|[-.]\w|/\w)", self._word
        yield rf"(?i)(?<![\w.@/-])(?:{words})(?<=\.)(?={UPPER}|\d)", self._word

    @staticmethod
    def _lone_unit(m: re.Match[str]) -> str | None:
        sure = m[1] in {
            "km",
            "kg",
            "cm",
            "m2",
            "m²",
            "km2",
            "km²",
            "kWh",
            "kW",
            "MW",
            "GB",
            "MB",
            "ml",
            "mg",
            "km/h",
            "°C",
            "ºC",
            "ha",
            "€",
        }
        counted = re.search(
            r"(?i)(?<!\w)(?:por|o|do|ao|en|de|cantos|moitos|mil|os|poucos|millóns de|cada|cen) $", before(m)
        )
        single = re.search(r"(?i)(?<!\w)(?:por|cada|o|do|ao) $", before(m))
        return UNITS[m[1]][0 if single else 1] if sure and counted else None

    @staticmethod
    def _street(m: re.Match[str]) -> str | None:
        """Say "r/ Real" and "c/ Real" are streets, and "c/ garaxe" is "con garaxe"."""
        if m[2] and (m[2].isupper() or re.match(rf"d[aeo]s? {UPPER}", after(m))):
            return like(m[1], "rúa ")
        return like(m[1], "con ") if m[1] in "cC" and m[2] and " " in m[0] else None

    @staticmethod
    def _word(m: re.Match[str]) -> str | None:
        written, follows, ahead = m[0], after(m), before(m)
        low = written.lower()
        if translation(m.string, m.start(), m.end()):
            return None
        if (
            low in DATA["only_number"]
            and not (low == "ed." and ahead[-2:-1] in {"ª", "º"})
            and not re.match(r":? ?(?:\d|[IVX]+(?!\w)|n\.?º)", follows)
        ):
            return None
        if low in DATA["only_name"] and not re.match(rf" ?(?:d[aeo]s? )?{UPPER}|\s?/", follows):
            return None
        # Short forms of chats have small letters, and one letter alone may be a name of something.
        if (
            low.isalpha()
            and len(low) < 4
            and not written.islower()
            and not starts_line(m)
            and low not in {"tel", "tlf", "tfn", "dª"}
        ):
            return None
        if len(low) == 1 and not (
            re.search(rf"(?:^|{LOWER}{{2}},? )$", ahead) and re.match(rf" (?:{LOWER}{{2}}|[oaée] )", follows)
        ):
            return None
        said = WORDS[low]
        if low[:3] == "min" and not re.match(r" ?\d+(?:[.,]\d+)? ?(?:[ºª°€%]|[^\W\d_])", follows):
            said = "minuto"
        noun = re.search(r"([^\W\d_]+) $", ahead)
        if said in {"máximo", "mínimo", "incluído", "excluído"} and noun and noun[1].lower() not in STOP:
            said = f"{said[:-1]}{'a' if is_feminine(f' {noun[1].lower()}') else 'o'}{'s' if noun[1][-1] == 's' else ''}"
        title = low in DATA["titles"] and not re.search(r"(?:^|[.!?:\n])\s*$", ahead)
        said = like(written, said) if said[:1].islower() and not title else said
        ends = written[-1] == "." and re.match(rf"\s*$|\s+{UPPER}|\n", follows)
        return f"{said}." if ends and (low in DATA["can_end"] or not follows.strip()) else said
