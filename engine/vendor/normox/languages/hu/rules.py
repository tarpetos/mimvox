"""Hungarian: endings join the number word, days are ordinals of a month, and "kettő" is "két" ahead of a noun."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, BIG, PER = DATA["units"], DATA["money"], DATA["big"], DATA["per"]
MONTHS, SHORT_MONTHS, DAYS = DATA["months"], DATA["short_months"], DATA["days"]
STEMS, FRACTIONS, ENGLISH = DATA["stems"], DATA["fractions"], DATA["english"]
# Unicode's words for 0 to 999, filled in from the language: the larger ones have hyphens that its table lacks.
CARDINALS: list[str] = []
ORDINALS: list[str] = []
AFTER_TWO, COUNTED = set(DATA["after_two"]), set(DATA["counted"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(DATA[kind])}){rest}")


LOW, HIGH = "a-záéíóöőúüű", "A-ZÁÉÍÓÖŐÚÜŰ"
VOWELS, BACK, ROUND = "aáeéiíoóöőuúüű", "aáoóuú", "öőüű"
# A number: "12 500", "1.200.000", "200,000 Ft", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3})+(?![\d.]\d)(?:,\d+)?"
    r"|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)|[1-9]\d{0,2}[,.] 000(?!\d)|\d+(?:[.,]\d+)?)"
)
# A comma or a colon after a word may have lost its space: "hossz:19,8".
CHAINED = r"(?<![\w/])(?<!\d[.,:])(?<!(?<!\w)[.,])"
LOOSE = CHAINED + r"(?<!\d[-–—])"
END = r"(?![\w/]|[.,:]\d)"
DASH = r"\s?[-–—‑−]\s?"
YEAR = r"(?:1\d{3}|20\d\d)"
DAY = r"(?:0?[1-9]|[12]\d|3[01])(?!\d)"
MONTH = rf"(?:(?i:{longest_first(MONTHS)})|(?i:{longest_first(SHORT_MONTHS)})\.?)"
ROMAN_MONTH = r"(?:XI{0,2}|IX|IV|VI{0,3}|I{1,3})"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³]|(?<=MM)-[A-Z])"
MONEYS = "(?:" + longest_first(MONEY) + r")(?![^\W_])"
BIGS = "(?:" + longest_first(BIG) + ")"
PER_UNIT = rf"\s?/\s?(\d+ ?)?({longest_first(PER)})(?![^\W_]|[²³])"
ENDS_SENTENCE = re.compile(rf"[\"”»’)\]]*\s*(?:$|\n|\s[„\"«]?[{HIGH}])")
ADDRESS = re.compile(
    r"(?i)(?<!\w)(?:utca|(?<!r\. )(?<!i\. )u\.|út|útja|tér|tere|krt\.?|körút|körútja|köz|sor|sétány"
    r"|rakpart|rkp\.?|sgt\.?|sugárút|em\.?|emelet"
    r"|fszt\.?|ajtó|lakótelep|ltp\.?|dűlő|hrsz\.?:?|házszám)"
    r"(?:,? \d+[./]?(?: ?[a-z])?(?:[-/–]\d+)?[.,]*){0,2},? $"
)
HOURS_JUST = after_word("hour_words", r"[: ]{1,2}$")
HOURS, SCORE = (
    after_word("hour_words", r"(?!\w)(?:[^.!?\n]|(?<=\d)\.(?=\d)){0,30}$"),
    after_word("score_words", r"(?!\w)"),
)
PHONE = after_word("phone_words", r"\.?(?:[^\w\n]|\d|\s(?:a|az|és|vagy)\b){0,60}$")
CODE = after_word("code_words", r"[^\w\n]{0,4}$")
COLD = after_word("cold", r"(?!\w)")
SCORE_AHEAD = after_word("score_words", r"(?!\w)[^.!?\n]{0,40}$")
VERSE = re.compile(
    rf"(?<!\w)(?:{longest_first(DATA['bible'])})\.?,? (?:\d\. ?)?(?:könyv\w*,? )?\(?(?:\d+[,:]\d+(?:-\d+)?[;,] ?)?$"
)
DATE_CHAIN = re.compile(
    rf"(?i)(?<!\w){MONTH} (?:\d\d?(?:\.|-?[jáéa]\w*)?(?:,? | ?[-–] ?|,? (?:és|valamint|illetve|vagy|meg) )){{1,6}}$"
)
SINCE_DAY = re.compile(rf"(?i)(?<!\w){MONTH} \d\d?-\w*t[óő]l $")
BETWEEN = re.compile(r"(?: ?[^\s,.;\d]+)?(?: [^\s,.;\d]+)? (?:között|közötti|közé|közt|közti)(?!\w)")
# The endings of nouns as people write them after digits, and which case each is.
CASES = {
    "in": "b[ae]n",
    "into": "b[ae]",
    "out": "b[óoöő]l",
    "on": "[aeoö]?n",
    "about": "r[óoöő]l",
    "onto": "r[ae]",
    "near": "n[áé]l",
    "from": "t[óoöő]l",
    "to": "h[oeö]z",
    "for": "n[ae]k",
    "until": "ig",
    "because": "ért",
    "at": "kor",
    "as": "ként",
    "turned": "[^\\W\\daáeéiíoóöőuúüű]{1,3}[áé]",
    "with": "[^\\W\\daáeéiíoóöőuúüű]{1,3}[ae]l",
    "acc": "[oöea]?t",
}
CASE = "|".join(f"(?P<{name}>{shape})" for name, shape in CASES.items())
ENDING = re.compile(CASE)
OWNED = re.compile(rf"(?P<poss>j?[aeáé])(?:{CASE})?")
ANY_CASE = f"(?:[aeáé]?(?:{'|'.join(CASES.values())})|[aeáé]i?|i)"
WORD_ENDING = re.compile(
    r"(?P<kind>féle\w*|nyi\w*|szeres\w*|szoros\w*|szörös\w*)|(?P<times>sz[oeö]r)(?P<times_rest>[ir]?\w?)"
    rf"|(?P<each>[aeoö]?nként)|(?P<adj>[aoeö]?s)(?P<adj_rest>(?:[aeoö]k)?{ANY_CASE}?|[aeoö]k)|(?P<nth>[aeoö]?dik|ik)(?P<nth_rest>\w*)"
    rf"|(?P<share>[aeoö]d)(?P<share_rest>(?:sz[oeö]r\w*|{ANY_CASE})?)|(?P<people>[ae]n)|(?P<of>[aej]{{0,2}}i)"
)
SECRET = re.compile(rf"(?i)(?<![\w-])(?:[{LOW}-]*kód(?:ja|ot|om|od|unk|dal)?|jelszó|pin)[: ]{{1,3}}$")
# What tells that "12.27" is a day.
DATE_NEAR = re.compile(
    r"(?i)(?<!\w)(?:találkozunk|találkozó|gyere|gyertek|jövök|jön|jönnek|megyünk|buli|szülinap\w*|születésnap\w*|érvényes"
    r"|határidő|lejárat|koncert|esküvő|dátum|szabadság|szünet|kezdete|vége|leadás|szállítás|akció|időpont|ma|holnap"
    r"|hétfő|kedd|szerda|csütörtök|péntek|szombat|vasárnap)(?: (?:és|vagy) )?[,: ]{1,2}$"
)
# What cannot be a word of its own after a space or right after digits: "2010 -ben", "80 as", "1990ben".
SURE = "ban|ben|ból|ből|ról|ről|tól|től|hoz|hez|höz|nak|nek|nál|nél|kor|ig|as|os|ös|án|én|jén|szor|szer|ször|dik|ik"
SEPARATED = re.compile(
    rf"(?:\.?[-–‑−]|(?<=\d)\.?(?=(?:{SURE}|r[ae]|b[ae]|[aeoö]t)(?!\w)))([{LOW}]+)(?!\w)(?![-/][^\W\d])"
    rf"|\.? [-–]([{LOW}]{{2,}})(?!\w)|\.?- ([aoeö]s|{SURE})(?!\w)"
    r"| (as|os|ös|ban|ben|tól|től|kor)(?!\w)"
)
ROMAN_SIGNS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
KINGS = (
    "Károly|László|Lajos|Béla|Pál|Vilmos|Erzsébet|Sándor|István|Ferdinánd|Henrik|György|Pius|Leó|Gergely|Benedek|Fülöp"
)
SUMS = {
    "+": "plusz",
    "-": "mínusz",
    "−": "mínusz",
    "–": "mínusz",
    "=": "egyenlő",
    ":": "osztva",
    "/": "osztva",
    "÷": "osztva",
}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
FILES = "pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"
SITES = "com|org|net|hu|ro|sk|eu|info|tv|edu|gov|biz|io|me|es|at|de|online|shop|blog"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def harmony(word: str) -> str:
    """Give "a" for a word with back vowels, "ö" when it ends in a round front one, and "e" for the other ones."""
    if word.endswith(("négy", "hét", "tíz")):
        return "e"
    vowels = [sign for sign in re.split(r"[\s–-]", word)[-1].lower() if sign in VOWELS]
    for sign in reversed(vowels):
        if sign in BACK:
            return "a"
        if sign in ROUND:
            return "ö" if sign == vowels[-1] else "e"
        if sign == "e":
            return "e"
    return "e"


def long_end(word: str) -> str:
    return word[:-1] + {"a": "á", "e": "é"}[word[-1]] if word[-1] in "ae" else word


def doubled(word: str) -> str:
    """The word with its last consonant twice, as ahead of "val": "hússz", "néggy", "száz" with one more "z"."""
    if pair := re.search("(sz|zs|cs|gy|ny|ly|ty)$", word):
        return word[:-2] + pair[1][0] + pair[1]
    return word if word[-1] == word[-2] else word + word[-1]


def stem(words: str) -> tuple[str, dict[str, str]]:
    """What stands before the last part of a number word, and the shapes of that part that are not regular."""
    for last in sorted(STEMS, key=len, reverse=True):
        if words.endswith(last) and not (last == "hat" and words.endswith("that")):
            return words[: -len(last)], STEMS[last]
    return "", {}


def bend(words: str, case: str) -> str:
    """The words in a case: "öt" with "with" is "öttel", and "három" with "acc" is "hármat"."""
    head, shapes = stem(words)
    if case in shapes:
        return head + shapes[case]
    kind = harmony(words)
    a = "a" if kind == "a" else "e"
    long, vowel = long_end(words), words[-1] in VOWELS
    link = {"a": "o", "e": "e", "ö": "ö"}[kind]
    if case in ("at", "as"):
        return words + {"at": "kor", "as": "ként"}[case]
    if case in ("with", "turned"):
        ending = {"with": f"{a}l", "turned": "á" if a == "a" else "é"}[case]
        return (long + "v" if vowel else doubled(words)) + ending
    if case == "acc":
        bare = vowel or re.search("[aáeéiíoóöőuúüű](?:[lrnjszy]|ny|ly)$", words)
        return long + ("" if bare else "a" if kind == "a" and words.endswith(("ad", "dik")) else link) + "t"
    if case == "adj":
        return long + ("" if vowel else link) + "s"
    if case == "on":
        return long + ("" if vowel else link) + "n"
    if case == "people":
        return long + ("" if vowel else a) + "n"
    if case == "times":
        return words + f"sz{link}r"
    shapes = {
        "in": f"b{a}n",
        "into": f"b{a}",
        "out": "ból" if a == "a" else "ből",
        "about": "ról" if a == "a" else "ről",
        "onto": f"r{a}",
        "near": "nál" if a == "a" else "nél",
        "from": "tól" if a == "a" else "től",
        "to": f"h{link}z",
        "for": f"n{a}k",
        "until": "ig",
        "because": "ért",
    }
    return long + shapes[case]


def bent(words: str, written: str, number: int | None = None) -> str | None:
    """The words with the ending that somebody wrote after them, None when it is a word of its own.

    `number`: the number that the words are when it has no unit. Up to 31 "3-án" is a day of a month.
    """
    if words[-1] in "ae" and written[0] in "áé" and not number:
        written = written[1:] or written
    word = WORD_ENDING.fullmatch(written)
    if word and number is not None:
        if word["nth"]:
            return ordinal(number) + word["nth_rest"]
        if word["share"]:
            return ordinal(number).removesuffix("ik") + word["share_rest"]
        if word["people"]:
            return bend(words, "people")
        if word["of"]:
            if not 0 < number < 32:
                return words + "i"
            return day(number) + "i"
    if m := ENDING.fullmatch(written):
        return bend(words, m.lastgroup)
    if word:
        if word["kind"]:
            return two(words) + written
        if word["times"]:
            return bend(words, "times") + word["times_rest"]
        if word["each"]:
            return bend(words, "on") + "ként"
        if word["adj"]:
            return bend(words, "adj") + word["adj_rest"]
        if word["of"]:
            return words + "i"
    if (m := OWNED.fullmatch(written)) and (number is None or 0 < number < 32):
        its = day(number) if number else words + "j" * (m["poss"][0] == "j") + ("a" if harmony(words) == "a" else "e")
        case = next((name for name in CASES if m[name]), "")
        return bend(its, case) if case else its
    return None


def tail(text: str, end: int, words: str, number: int | None = None) -> tuple[str, int]:
    """The words and the place together with an ending after it: "5-kor", "30%-os", "10.-én", "2010 -ben"."""
    if m := SEPARATED.match(text, end):
        written = m[m.lastindex]
        if number is not None and number > 31 and re.fullmatch("j?[áé]n", written):
            written = "n"
        # "2.-t" is "másodikat" and "15.-ig" a day.
        if text[end] == "." and number and number < 32 and (case := re.fullmatch("[aeoö]?(t)|(ig)|(t[óő]l)", written)):
            word = ordinal(number) if case[1] else day(number)
            return bend(word, ("acc", "until", "from")[case.lastindex - 1]), m.end()
        if said := bent(words, written, number):
            return said, m.end()
    return words, end


def two(words: str) -> str:
    return words.removesuffix("kettő") + "két" if words.endswith("kettő") else words


def cardinal(number: int) -> str:
    """A number in words, with hyphens above two thousand: "kétezer-húsz"."""
    parts: list[str] = []
    for size, name in ((10**12, "billió"), (10**9, "milliárd"), (10**6, "millió"), (1000, "ezer")):
        if times := number // size % 1000 if size < 10**12 else number // size:
            count = CARDINALS[times] if times < 1000 else cardinal(times)
            parts.append(("" if name == "ezer" and number < 2000 else two(count)) + name)
    if (low := number % 1000) or not parts:
        parts.append(CARDINALS[low])
    return ("" if number < 2000 else "-").join(parts)


def ordinal(number: int) -> str:
    if number < 3:
        return ("nulladik", "első", "második")[number]
    whole, low = cardinal(number), number % 1000
    if low:
        last = CARDINALS[low]
        head = whole[: -len(last)]
        if low % 100 in (1, 2):
            return head + last.removesuffix("egy").removesuffix("kettő") + ("egyedik" if low % 10 == 1 else "kettedik")
        return head + ORDINALS[low]
    if whole.endswith("ezer"):
        return whole.removesuffix("ezer") + "ezredik"
    return whole.removesuffix("millió") + "milliomodik" if whole.endswith("millió") else whole + "odik"


def day(number: int | str) -> str:
    """The day of a month: "elseje", "tizedike", "huszadika"."""
    if int(number) == 1:
        return "elseje"
    said = ordinal(int(number))
    return said + ("a" if harmony(said) == "a" else "e")


def from_roman(digits: str) -> int:
    """The value of a Roman number, 0 when it is written in a wrong way."""
    values = [ROMAN_SIGNS[sign] for sign in digits]
    number = sum(-v if v < max(values[i:]) else v for i, v in enumerate(values))
    left, right = number, ""
    for value, sign in (
        *((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL")),
        *((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")),
    ):
        right += sign * (left // value)
        left %= value
    return number if right == digits else 0


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:(?:\.\d{3})+|(?:,\d{3}){2,}|,000)", written):
        return int(re.sub("[.,]", "", written)), ""
    if grouped := re.fullmatch(r"(\d{1,3}(?:\.\d{3})+),(\d+)", written):
        return int(grouped[1].replace(".", "")), grouped[2]
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), decimals


def is_english(m: re.Match[str]) -> bool:
    ahead = re.split(r"[.!?|;]\s|\n", before(m))[-1]
    words = re.findall(r"[^\W\d_]+", (ahead + " " + re.split(r"[.!?|;]\s|\n", after(m))[0]).lower())
    if set(words) & set(ENGLISH["hungarian"]) - {"a", "is"} or re.search("[áéíóöőúüű]", " ".join(words)):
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


def same_size(written: str, said: str) -> str:
    return said[0].upper() + said[1:] if written[0].isupper() else said


def digits(written: str) -> str:
    return " ".join(cardinal(int(digit)) for digit in written if digit.isdigit())


def pair(written: str) -> str:
    return digits(written) if written[0] == "0" else cardinal(int(written))


def groups(written: str) -> str:
    """The digits of a telephone number or a code in the groups in which they are written, two digits as one number."""
    parts: list[str] = []
    for group in re.findall(r"\d+", written):
        if len(group) == 11 and group[:2] in ("06", "36"):
            parts += re.findall(r"(\d\d)(\d\d)(\d{3})(\d\d)(\d\d)", group)[0]
        elif len(group) == 4 and group[:2] == "06" and not parts:
            parts += [group[:2], group[2:]]
        elif len(group) == 7:
            parts += re.findall(r"(\d{3})(\d\d)(\d\d)", group)[0]
        else:
            parts += re.findall(r"\d{3}(?!\d(?!\d))|\d{1,2}", group) if len(group) > 4 else [group]
    return ", ".join(pair(part) if len(part) < 3 else digits(part) for part in parts)


def share(part: int, whole: int) -> str:
    name = FRACTIONS.get(str(whole)) or ordinal(whole).removesuffix("ik")
    return (
        "fél" if (part, whole) == (1, 2) else "háromnegyed" if (part, whole) == (3, 4) else two(cardinal(part)) + name
    )


def say(written: str) -> str:
    """A number as written: "2,5" is "két egész öt tized"."""
    if written[0] == "0" and written.isdigit() and len(written) > 1:
        return digits(written)
    whole, decimals = value(written)
    if not decimals.strip("0"):
        return cardinal(whole)
    head = f"{two(cardinal(whole))} egész "
    if len(decimals) > 3:
        return head + digits(decimals)
    return head + f"{two(cardinal(int(decimals)))} {('tized', 'század', 'ezred')[len(decimals) - 1]}"


class Rules(Steps):
    def __init__(self, language: rules.Language) -> None:
        super().__init__(language)
        if not ORDINALS:
            CARDINALS.extend(self.count(number) for number in range(1000))
            ORDINALS.extend(self.count(number, "%spellout-ordinal") for number in range(1000))

    def prepare(self, text: str) -> str:
        # "'56-os" is a year, and "'90s" a decade.
        text = re.sub(r"(?<!\w)['’‘´](?=\d\d(?:s(?!\w)|-[a-z]|[ .,]))", "", super().prepare(text))
        text = re.sub(r"(?<![\w-])(\d0)s(?!\w)", r"\1-es", text)
        # "1h30min" and "Ø20 cm" too.
        text = re.sub(r"(?<![\w.,])(\d+)([hó])(?=\d+ ?(?:m|min|p|perc)(?!\w))", r"\1 \2 ", text)
        text = re.sub(r"(?<=[Øø⌀])(?=\d)", " ", text)
        # "jegelve159 990 FtBudapest" has lost its spaces.
        text = re.sub(rf"(?<=\d )Ft(?=[{HIGH}][{LOW}])", "Ft ", text)
        text = re.sub(r"(?<=\d\.)(?=(?:em|ker|sz|oszt|évf)(?!\w))", " ", text)
        text = re.sub(rf"(?<=[{LOW}]{{3}})(?=\d\d?:\d\d(?!\d))", " ", text)
        return re.sub(rf"(?<![\w.@/=&-])([{LOW}]{{4,}})(?=\d)", r"\1 ", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._english()
        yield from self._phones()
        yield from self._short_forms()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._romans()
        yield from self._amounts()
        yield from self._ordinals()
        yield self._free_units(r"(?<![\w./-])(?<![\d½¼¾] )")
        yield from self._words()
        yield from self._numbers()
        yield self._free_units("")

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "2. em. 5." has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            if last and gap in ("", " ") and text[last.end - 1] == "." and last.said[-1:] != ".":
                out[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                out.append(place)
        return out

    # Steps.

    def _names(self) -> Iterable[Step]:
        # Links in quotation marks and the names of things in programs.
        yield (
            (
                r"https?://[^\s\"<>|]+|(?<![\w-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{13,}(?!\w)"
                r"|(?<!\w)(?=\w*\d)(?=[^\W_]*_)\w+(?:-\w+)*"
            ),
            lambda m: m[0],
        )
        yield (
            rf"(?<![\w@])@[a-z_][\w.]*\w|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?![^\W_])",
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield r"(?<![\w+])\+([1-9]\d?) (\d{3})(?=[.,;!?)]?(?:\s|$))(?! \d)", lambda m: f"plusz {say(m[1] + m[2])}"
        yield (
            rf"{CHAINED}(\d*2)(?= (?:HB|Fahrenheit|Celsius|LED|USB|SIM)(?!\w))",
            lambda m: two(cardinal(int(m[1]))) if len(m[1]) < 5 else None,
        )
        yield r"(?<=SPF )(\d\d)\+? (?=\d{2,3} ?ml(?!\w))", lambda m: f"{cardinal(int(m[1]))}, "
        # A camp from one day to another: "07.05-10., 07.12-17.".
        yield (
            (
                r"(?<![\w.,/:-])(0[1-9]|1[0-2])\.(0[1-9]|[12]\d|3[01])\.?[-–](0[1-9]|[12]\d|3[01])"
                r"(?:\.(?=,|\)|;|$|\s)|(?=\.?-ig))"
            ),
            lambda m: (
                None
                if int(m[2]) >= int(m[3])
                else f"{MONTHS[int(m[1]) - 1]} {bend(day(m[2]), 'from')} {bend(day(m[3]), 'until')}"
                + ("." if ENDS_SENTENCE.match(after(m)) else "")
            ),
        )
        # "2017. július. 19. 22:00" has a stop too many.
        yield (
            rf"(?<![\w.])({YEAR})\. ({longest_first(MONTHS)})\. ({DAY})\.(?!-)",
            lambda m: f"{cardinal(int(m[1]))} {m[2]} {day(m[3])}" + ("," if re.match(r" \d", after(m)) else ""),
        )
        yield rf"(?<![\w.–—-])({YEAR})\. ?évi(?!\w)", lambda m: f"{ordinal(int(m[1]))} évi"
        # A line of a list: "5. töltse ki az adatait".
        yield (
            rf"(?<![^\n])(\d\d?)\. ([{LOW}]+(?:[sz]d|j[ae]|ts[ea]|ss[ea]|zz[ea]|ssz[ae]))(?= )",
            lambda m: f"{cardinal(int(m[1]))}. {m[2].capitalize()}",
        )
        yield rf"{CHAINED}([01]?\d|2[0-3]): (00|30)(?!\w|[.,:]\d| ?=)", lambda m: self._clock(m[1], m[2])
        yield (
            r"(?<![\w.,/:])([01]?\d|2[0-3])[.:]([0-5]\d) ig(?!\w)",
            lambda m: bend(self._clock(m[1], m[2]), "until"),
        )
        yield r"(?<![\w/])24/7(?![\w/])", lambda m: "twenty-four seven" if is_english(m) else "huszonnégy per hét"
        yield r"(?<![\w-])0{1,2}-24(?=[\s.,;!)]|$)", lambda _: "nullától huszonnégyig"
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{cardinal(int(m[1]))} {MONTHS[int(m[2]) - 1]} {day(m[3])}, {self._clock(m[4], m[5])}"
                + (f" perc {cardinal(int(m[6]))} másodperc" if m[6] and int(m[6]) else "")
            ),
        )

    def _english(self) -> Iterable[Step]:
        """Numbers of English sentences in English."""
        yield (
            rf"{CHAINED}(\d{{1,9}})(st|nd|rd|th|%)?(?!\w|-(?![a-z]{{3}})|[.,:/]\d)",
            lambda m: (
                None
                if not is_english(m)
                else english_nth(int(m[1]))
                if m[2] and m[2] != "%"
                else english(int(m[1])) + (" percent" if m[2] else "")
            ),
        )
        yield rf"{CHAINED}(\d{{1,3}})(?:st|nd|rd|th)(?!\w)", lambda m: english_nth(int(m[1]))

        months = "January|February|March|April|May|June|July|August|September|October|November|December"
        yield (
            rf"(?<!\w)({months}) (\d\d?), ({YEAR})(?!\w)",
            lambda m: f"{m[1]} {english_nth(int(m[2]))}, {english(int(m[3]))}",
        )

    def _called(self, m: re.Match[str], said: str) -> tuple[str, int]:
        """The digits of a number with an ending: "a 482 1759-en" is "öt kilencen"."""
        return tail(m.string, m.end(), said)

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "csillag " + " csillag ".join(digits(part) for part in m[1].split("*")) + " kettőskereszt",
        )
        gap, free = r"[\s()./–-]{0,3}", r"(?<![\w,/-])(?<!\d\.)"
        yield rf"{free}\(?(\+\s?)(\d(?:{gap}\d){{8,13}})(?!\d)", lambda m: self._called(m, f"plusz {groups(m[2])}")
        yield rf"{free}\(?06(?:{gap}\d){{8,9}}(?!\d)", lambda m: self._called(m, groups(m[0]))
        yield (
            rf"{free}\(?(?:1|[2-9]\d)(?:\)\s?[/-]?|\s?[/-])\s?\d{{3}}[- ]?\d{{2,3}}[- ]?\d{{0,2}}(?![\d-]|[.,]\d)",
            lambda m: (
                self._called(m, groups(m[0]))
                if PHONE.search(before(m)) or re.match(r"\(|(?:[237]0|31)/\d{3}[- ]", m[0])
                else None
            ),
        )
        yield (
            rf"{free}[2-9]\d{{2}}-\d{{3,4}}(?!\w|-\d|[.,/]\d)",
            lambda m: (
                self._called(m, groups(m[0])) if PHONE.search(before(m)) or int(m[0][:3]) > int(m[0][4:]) else None
            ),
        )
        yield (
            r"(?<![\w.,/-])\(?\d{2,}\)?(?:[ /-]\d{2,})*(?!\w|-\d|[.,]\d)",
            lambda m: (
                self._called(m, groups(m[0]))
                if len(re.sub(r"\D", "", m[0])) > 5
                and PHONE.search(before(m))
                and not re.match(rf" ?(?:{MONEYS}|{UNIT})", after(m))
                else None
            ),
        )
        yield rf"{free}1/\d{{3}}[ -]?\d{{4}}(?![\w-])", lambda m: self._called(m, groups(m[0]))
        # A bank card and "kapukód 482 915".
        yield (
            r"(?<![\w.,/-])(?<!\d )\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-]| \d)",
            lambda m: ", ".join(digits(part) for part in re.findall(r"\d{4}", m[0])),
        )
        yield (
            r"(?<![\w.,/-])\d{2,}(?:[ -]\d{2,})+(?!\w|-\d|[.,]\d)",
            lambda m: self._called(m, groups(m[0])) if SECRET.search(before(m)) else None,
        )
        # Numbers of accounts and codes.
        yield (
            r"(?<![\w-])\d{8}-\d{8}(?:-\d{8})?(?![\w-])|(?<![\w-])\d{8}-\d-\d\d(?![\w-])",
            lambda m: self._called(m, groups(m[0])),
        )
        yield r"(?<=ISBN)(?:[- ]1[03])? ?:? ?[\d-]{10,17}(?![\d-])", lambda m: f" {groups(m[0])}"
        # A case of a court: "42.K.27.963/2019/7. számú végzés".
        yield (
            (
                r"(?<![\w./])(\d{1,3})\. ?([A-Z][a-z]{0,2}[a-z.]?[a-z]{0,2})\. ?(\d{1,3}(?:\.\d{3})?"
                r"|\d{4,6})/([12]\d{3})"
                r"(?:/(\d{1,3}))?(?![\w/])(\.?)(?: (számú|sz\.))?"
            ),
            self._case,
        )
        yield (
            r"(?<![\w-])[A-Z]{2}\d\d(?: ?[\dA-Z]{4}){2,}(?: ?[\dA-Z]{1,3})?(?!\w)",
            lambda m: ", ".join(part if part.isalpha() else groups(part) for part in re.findall("[A-Z]+|\\d+", m[0])),
        )
        yield (
            r"(?<![\w.,/-])\d{4,}(?:[ -]\d{3,})*(?!\w|-\d|[.,]\d)",
            lambda m: (
                self._called(m, groups(m[0]))
                if (
                    (CODE.search(before(m)) or SECRET.search(before(m)))
                    and not re.match(rf" ?(?:{MONEYS}|év)", after(m))
                )
                or (m[0].isdigit() and len(m[0]) > 8 and m[0][-3:] != "000")
                else None
            ),
        )

    def _case(self, m: re.Match[str]) -> str:
        parts = [m[3].replace(".", ""), m[4], *([m[5]] if m[5] else [])]
        said = " per ".join(cardinal(int(part)) for part in parts)
        head = f"{cardinal(int(m[1]))} {m[2]} "
        if m[7]:
            return f"{head}{bend(said, 'adj')} számú"
        return head + said + ("." if m[6] and ENDS_SENTENCE.match(after(m)) else "")

    def _short_forms(self) -> Iterable[Step]:
        yield r"(?<!\w)1(?=(?:általán|let|ség|szerű|forma|más|előre|úttal|két|ütt))", lambda _: "egy"
        yield r"(?<=[\dI]\. )vh\.", lambda _: "világháború"
        yield r"(?<!\w)(Kft|Zrt|Nyrt|Bt|Rt|Kkt|Kht|Nonprofit Kft)\.(?= \d)", lambda m: m[1]
        yield r"(?<=[óh] \d\d )p(?![\w.])", lambda _: "perc"
        yield r"(?<=\d )(?:ford\.?|f) ?/ ?(?:perc|min)(?!\w)", lambda _: "fordulat per perc"
        yield (
            rf"(?<![\w.])({longest_first(DATA['phrases'])})(?!\w)",
            lambda m: self._stop(m, DATA["phrases"][m[1]]) if m[0][-1] == "." else DATA["phrases"][m[1]],
        )
        yield (
            r"(?<!\w)([Dd])e\.(?= ?\d)|(?<=\d )(d)e\.(?!\w)",
            lambda m: f"{m[1] or m[2]}élelőtt " if after(m)[:1].isdigit() else f"{m[1] or m[2]}élelőtt",
        )
        yield (
            r"(?<!\w)([Dd])u(?=\.? ?\d)\.?|(?<=\d )(d)u(?!\w)\.?",
            lambda m: f"{m[1] or m[2]}élután" + " " * after(m)[:1].isdigit(),
        )
        yield (
            rf"(?<=[{LOW}{HIGH}] )([{HIGH}]\. )?u\.(?!\w)",
            lambda m: (
                tail(m.string, m.end(), f"{m[1] or ''}utca")
                if m.string[m.end() : m.end() + 1] == "-"
                else self._stop(m, f"{m[1] or ''}utca")
            ),
        )
        yield (
            rf"(?<!\w)M(?:\.o\.|o\.|o(?=-[{LOW}]))(?!\w)",
            lambda m: tail(m.string, m.end(), "Magyarország"),
        )
        yield r"(?<!\w)([Tt])el(?:efon)?\.? ?sz(?:ám)?(?:\.|(?!\w))", lambda m: f"{m[1]}elefonszám"
        yield r"(?<=\d\. )em\.?/(?=\d)", lambda _: "emelet "
        yield r"(?<=\d\. )mell\.", lambda _: "melléklet"
        yield r"(?<=[\dIVX]\. )ker(?:\.i|(ben|be|i|et|ből))(?!\w)", lambda m: f"kerület{m[1] or 'i'}"
        yield (
            rf"(?i)(?<![\w./@-])({longest_first([*DATA['openers'], *DATA['closers']])})\.(?![^\W\d_]\.)",
            self._short,
        )
        bare = [*DATA["bare"], *(word.capitalize() for word in DATA["bare"] if len(word) > 1)]
        yield (
            rf"(?<![\w./@'’-])(?<!\d )({longest_first(bare)})(?![\w/.-]|['’´`]\w)",
            lambda m: None if is_english(m) else same_size(m[1], DATA["bare"][m[1].lower()]),
        )
        yield rf"{CHAINED}(?:(\d{{1,3}})\.?{DASH})?(\d{{1,3}})\. ?o\.(?=[ ,)-]|$)", self._class
        yield r"(?<!\w)[Bb]p(?=-[eobtnhr])", lambda m: tail(m.string, m.end(), "Budapest")
        yield r"(?<!\w)([Bb])p\.?-i(?!\w)", lambda m: f"{m[1]}udapesti"
        yield r"(?<!\w)(?<!\d )([Mm])(ax|in)(?= (?:\d|fél ))", lambda m: m[0] + "imum"
        # Days of a week in opening hours: "H-P: 8-16", "Szo: 9-13".
        yield r"(?<![\w.-])Szo\.?(?=:? \d\d?[-–]\d\d?(?!\d|\.\d))", lambda _: "szombat"
        names = longest_first(DAYS)
        yield (
            (
                rf"(?<![\w.-])(?<!\d )(?!K és H)({names})\.?(?= (?:reggel|délelőtt|délben|délután|este|éjjel|hajnal"
                rf"|(?:és|vagy) (?:{names})\.?:? \d))"
            ),
            lambda m: DAYS[m[1]],
        )
        yield (
            rf"(?<![\w.-])({names})\.?{DASH}({names})(?![\w-])\.?(?=\s?:?\s?\d|\s*[,:;)]|$)",
            lambda m: f"{bend(DAYS[m[1]], 'from')} {bend(DAYS[m[2]], 'until')}" if m[1] != m[2] else None,
        )
        yield (
            (
                rf"(?<![\w.-])(?<!\d )({names})\.?(?=(?:, ?(?:{names}))*(?:: ?| )"
                r"(?:\d\d?[:.]\d\d|\d\d?-\d\d?(?!\d|\.)|zárva))"
            ),
            lambda m: DAYS[m[1]],
        )
        week = "hétfő|kedd|szerda|csütörtök|péntek|szombat|vasárnap"
        yield (
            rf"(?i)(?<![\w-])({week}){DASH}({week})(?![\w-])",
            lambda m: (
                None
                if m[1].lower() == "szombat" and not re.match(r"\s?:?\s?\d", after(m))
                else f"{bend(m[1], 'from')} {bend(m[2], 'until')}"
            ),
        )
        yield r"(?<![\w/])§(?!\w)", lambda m: tail(m.string, m.end(), "paragrafus")
        yield (
            (
                r"\((\d{1,2})\)\.?(?=(?: ?[-–] ?\(\d+\)| és \(\d+\)|, \(\d+\))* ?bek)"
                r"|(?<=§ )\((\d{1,2})\)|(?<=\) és )\((\d{1,2})\)(?= ?bek)"
            ),
            lambda m: ordinal(int(m[1] or m[2] or m[3])),
        )
        yield rf"{CHAINED}(?:(\d{{1,4}})\.?{DASH})?(\d{{1,4}})\.? ?sz\.(?=[\s,-]|$)", self._numbered
        yield rf"(?<=\d)\.? sz\.(?= [{LOW}])", lambda _: " számú"
        yield rf"{CHAINED}(\d{{1,2}})\.? ?ker(?![\w.])", lambda m: f"{ordinal(int(m[1]))} kerület"
        yield r"(?<=\)\. )bek(?![\w.])|(?<=[\d)] )bek(?![\w.])", lambda _: "bekezdés"
        yield (
            r"(?<!\w)([Vv])((?:ki|mi|hol|hov[aá]|hogy|mikor|mennyi|milyen|melyik|honnan|meddig|mely)\w*)",
            (lambda m: f"{m[1]}ala{m[2]}"),
        )
        yield r"(?<=[”»\"] )c\.(?= [a-zá-ű])", lambda _: "című"
        yield rf"(?<=[{LOW}{HIGH}][{LOW}] )v\.(?= [{LOW}])|(?<=\d )v\.(?= \d)", lambda _: "vagy"
        yield (
            r"(?<!\w)T\. (?=(?:Ü|Vásárl|Vendég|Cím|Olvas|Szül|Lakó|Partner|Felhaszn|Érdekl|Tag|Utas|Bíróság|Ház))",
            lambda _: "Tisztelt ",
        )
        yield r"(?<=\d\. )em(?![\w.])|(?<=\d )em(?![\w.])", lambda _: "emelet"
        yield (
            r"(?<=(?<!\w)[IV]\. )o\.(?= [a-zá-ű]|[,;)])|(?<=(?<!\w)I[IV]\. )o\.(?= [a-zá-ű]|[,;)])",
            lambda _: "osztály",
        )
        yield r"(?<=[IVX]\. )sz\.(?!\w)(-\w+)?", lambda m: tail(m.string, m.start() + 3, "század")
        yield r"(?<!\w)[Ss]z\.(?= \d)", lambda m: same_size(m[0], "szám")
        yield (
            r"№ ?(\d+)|(?<!\w)[Nn][or]\.? ?(\d+)(?![\w/])",
            lambda m: bend(cardinal(int(m[1] or m[2])), "adj") + " szám",
        )
        yield r"(?<!\d)#(?=\d{1,9}(?!\w))", lambda _: "szám "

    def _short(self, m: re.Match[str]) -> Said:
        short = m[1].lower()
        if short in DATA["openers"]:
            if short in ("min", "id", "tel", "mo", "ford", "kb") and re.search(r"\d ?$", before(m)):
                return None
            said = same_size(m[1], DATA["openers"][short])
            if short == "ford" and re.match(" szerint", after(m)):
                return "fordítása"
            if m.string[m.end() : m.end() + 1] == "-":
                return tail(m.string, m.end(), said)
            return said + ("." if not after(m).strip() else " " * after(m)[:1].isalnum())
        # "Nézem a tv." is no law, and "512 mb." no office.
        if (short == "tv" and not re.search(r"(?:[IVXLC]\.|évi) $", before(m))) or (
            short == "mb" and before(m)[-2:-1].isdigit()
        ):
            return None
        said = same_size(m[1], DATA["closers"][short])
        if m[1].isupper() and len(m[1]) > 1:
            return None
        if m.string[m.end() : m.end() + 1] == "-":
            return tail(m.string, m.end(), said)
        if short in ("krt", "sgt", "rkp", "ltp", "em", "ker", "hrsz") and after(m).strip():
            return said + " " * after(m)[:1].isalnum()
        return self._stop(m, said)

    def _class(self, m: re.Match[str]) -> Said:
        """Say "5. o." as a class of a school, and "Ld. 12. o." or "45. o." as a page."""
        page = int(m[2]) > 13 or re.search(r"(?i)(?<!\w)(?:l|ld|lásd|vö|kiadó|\d{4})[.,]* $", before(m))
        head = f"{ordinal(int(m[1]))}-" if m[1] else ""
        said = f"{head}{ordinal(int(m[2]))} {'oldal' if page else 'osztály'}"
        return tail(m.string, m.end(), said) if after(m)[:1] == "-" else self._stop(m, said)

    def _numbered(self, m: re.Match[str]) -> Said:
        """Say "5. sz. melléklet" as "ötös számú", "19. sz. végén" as a century and "12. sz. alatt" as a house."""
        number, rest = int(m[2]), after(m)
        if number < 22 and (
            m[1]
            or re.match(
                r"-(?:i|ban|ra|t[óő]l|ig)|,? (?:elej|végé|köze|fordul|második f|első f|folyam|1\. fel|2\. fel)", rest
            )
        ):
            head = f"{ordinal(int(m[1]))}-" if m[1] else ""
            return tail(m.string, m.end(), f"{head}{ordinal(number)} század")
        if re.match(rf" (?!alatt)[{LOW}]", rest) and not m[1]:
            return bend(cardinal(number), "adj") + " számú"
        house = re.match(" alatt", rest) and not m[1]
        return (
            (f"{cardinal(int(m[1]))}-" if m[1] else "")
            + (bend(cardinal(number), "adj") if house else cardinal(number))
            + " szám"
        )

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the sentence too."""
        if m[0].endswith(".") and ENDS_SENTENCE.match(m.string[m.end() : m.end() + 60]):
            return f"{said}."
        return said + " " * after(m)[:1].isalnum()

    def _dates(self) -> Iterable[Step]:
        # "május 5-10. között", "július 7-11-ig" and "december 24-25".
        yield (
            (
                rf"(?<!\w)(?:(?P<year>{YEAR})\.?,? ?)?(?P<month>{MONTH}) (?P<first>{DAY})\.?{DASH}"
                rf"(?P<day>{DAY})(?P<stop>\.?)(?![\d%:]|(?<=\d)[^\W_]|[.,:]\d| ?(?:óra|ezer|mill))"
            ),
            self._days,
        )
        yield (
            (
                rf"(?<![\w-])(?:(?P<year>{YEAR})(?:\.?,? ?| ?- ?))?(?P<month>{MONTH})[ -]?(?P<day>{DAY})(?P<stop>\.?)"
                rf"(?![\d%]|(?<=\d)[^\W_]|[.,:]\d| ?(?:óra|ezer|mill|{MONEYS}|{UNIT})|/\d)"
            ),
            self._day,
        )
        yield (
            (
                rf"(?<![\w/])(?<!\d[.,:])(?P<year>{YEAR})(?P<sign>\. ?|[-/]) ?(?P<month>0?[1-9]|1[0-2])"
                rf"(?:(?P=sign)|\. ?)(?P<day>{DAY})(?P<stop>\.?)"
                r"(?![\d%]|(?<=\d)[^\W_]|[.,:]\d)"
            ),
            self._day,
        )
        yield (
            rf"(?<![\w.,/:-])(?P<year>{YEAR})\. ?(?P<month>{ROMAN_MONTH})\. ?(?P<day>{DAY})(?P<stop>\.?)(?!\w)",
            self._day,
        )
        yield rf"(?<=\()(?P<year>)(?P<month>{ROMAN_MONTH})\. ?(?P<day>{DAY})(?P<stop>\.)(?=\))", self._day
        yield (
            rf"(?<![\w.,/:-])(?P<day>{DAY})(?P<sign>[./])(?P<month>0?[1-9]|1[0-2])(?P=sign)(?P<year>(?:19|20)\d\d)(?P<stop>\.?)(?![\w/]|\.\d)",
            self._day,
        )
        # "2024. 05." is a month, "05. 12." and "12.24-én" are days of this year.
        yield (
            rf"(?<![\w.,/:-])({YEAR})\. ?(0[1-9]|1[0-2])\.?(?![\w%]|[.,:]\d| \d)",
            lambda m: self._after_day(m, f"{cardinal(int(m[1]))} {MONTHS[int(m[2]) - 1]}", m[0][-1] == "."),
        )
        yield (
            (
                rf"(?<![\w.,/:])(?<!(?<!\.)-)(?P<year>)(?P<month>0?[1-9]|1[0-2])\. ?(?P<day>{DAY})"
                r"(?:(?:(?<=[01]\d\.\d\d)|(?<=\d\. \d\d))(?P<stop>\.)(?![\w]|\d)|(?=-(?:j?[áé]\w+|i)(?!\w)))"
            ),
            self._day,
        )
        yield (
            rf"(?<![\w.])((?i:{longest_first(SHORT_MONTHS)}))\.(?=[-\s,)]|$)",
            lambda m: (
                None
                if m[1].lower() in ("már", "dec") and not re.search(r"\d\.? $", before(m))
                else tail(m.string, m.end(), same_size(m[1], MONTHS[SHORT_MONTHS[m[1].lower()] - 1]))
            ),
        )
        # "dec 24", but "már 24" is a word.
        yield (
            rf"(?<!\w)dec (?P<day>{DAY})(?![\w%]|[.,:]\d|-?\d)(?P<stop>\.?)",
            lambda m: self._after_day(m, f"december {day(m['day'])}", bool(m["stop"])) if after(m)[:1] != "-" else None,
        )
        # "érvényes 12.27-12.31." and "buli 12.27", but "nyitva 10.00-12.30".
        month_day = r"(0[1-9]|1[0-2])\.(0[1-9]|[12]\d|3[01])"
        yield (
            (
                rf"(?<![\w.,/:-]){month_day}\.?{DASH}{month_day}(\.?)(?![\w%]|[.,:/]\d|-\w| ?(?:{MONEYS}|{UNIT}|óra"
                rf"|{BIGS}(?!\w)))"
            ),
            lambda m: (
                None
                if not (m[5] or DATE_NEAR.search(before(m)))
                or (int(m[2]) % 5 == 0 and int(m[4]) % 5 == 0)
                or (m[1], m[2]) >= (m[3], m[4])
                else f"{MONTHS[int(m[1]) - 1]} {bend(day(m[2]), 'from')} "
                + self._after_day(m, f"{MONTHS[int(m[3]) - 1]} {bend(day(m[4]), 'until')}", bool(m[5]))
            ),
        )
        yield (
            (
                rf"(?<![\w.,/:-]){month_day}(?![\w%.]|[,:/]\d|-(?!ig(?!\w))| ?[-–] ?\d| ?(?:{MONEYS}|{UNIT}|óra"
                rf"|{BIGS}(?!\w)))(-ig)?"
            ),
            lambda m: (
                f"{MONTHS[int(m[1]) - 1]} {bend(day(m[2]), 'until') if m[3] else day(m[2])}"
                if int(m[2]) % 5 and (DATE_NEAR.search(before(m)) or (m[3] and not HOURS_JUST.search(before(m))))
                else None
            ),
        )
        # "2012/2013-as", "2021/22" and "1848-49" are two years next to each other.
        yield (
            rf"{LOOSE}({YEAR})[/-](\d\d|{YEAR})(?![\w/]|[.,:-]\d)",
            self._season,
        )
        yield rf"{LOOSE}({YEAR})\.?{DASH}({YEAR})(?![\w/]|[.,:]\d)", self._years

    def _month(self, written: str) -> str:
        if written.isdigit():
            return MONTHS[int(written) - 1]
        if written.isupper() and re.fullmatch("[IVX]+", written):
            return MONTHS[from_roman(written) - 1]
        flat = written.rstrip(".").lower()
        return MONTHS[SHORT_MONTHS[flat] - 1] if flat in SHORT_MONTHS else flat

    def _day(self, m: re.Match[str]) -> Said:
        """Say a day: "május 5-én" is "május ötödikén", "május 5." and "2024. 05. 05." are "május ötödike"."""
        if m["month"].lower().rstrip(".") in ("már", "dec") and "." not in m["month"]:
            return None
        number = int(m["day"])
        name = self._month(m["month"])
        if m["month"][:1].isupper() and not m["month"].isupper() and not m["year"]:
            name = name.capitalize()
        head = (f"{cardinal(int(m['year']))} " if m["year"] else "") + name
        if re.match(" napj", after(m)):
            return f"{head} {ordinal(number)}"
        said, end = tail(m.string, m.end(), cardinal(number), number)
        if end > m.end():
            written = re.sub(r"[\W\d]", "", m.string[m.end() : end])
            # "május 5-ig" is "ötödikéig" too.
            if (case := ENDING.fullmatch(written)) and case.lastgroup != "acc":
                said = bend(day(number), case.lastgroup)
            return f"{head} {said}", end
        said = f"{head} {day(number)}"
        range_ahead = re.search(rf"(?:\d|\d\.|[aeáé]){DASH}$", before(m))
        if range_ahead and re.search(r"\d", before(m)[-14:]):
            between = BETWEEN.match(after(m))
            return self._after_day(m, said if between else bend(said, "until"), m["stop"] == ".")
        if dash := re.compile(rf"{DASH}(?=(?:{YEAR}\. ?)?(?:{MONTH} |\d\d?\. ?)\d|{YEAR}[.-])").match(
            m.string, m.end()
        ):
            other = re.compile(rf"(?:{YEAR}\. ?)?(?:{MONTH} |\d\d?\. ?)\d\d?\.?").match(m.string, dash.end())
            if other and BETWEEN.match(m.string[other.end() : other.end() + 40]):
                return f"{said} és ", dash.end()
            return bend(said, "from") + " ", dash.end()
        return self._after_day(m, said, m["stop"] == ".")

    def _after_day(self, m: re.Match[str], said: str, stopped: bool) -> Said:
        """The day with its stop only where a sentence ends, and with a comma ahead of a time."""
        rest = m.string[m.end() : m.end() + 60]
        if stopped and re.match(r" \d", rest):
            return f"{said},"
        if rest[:1] == ")":
            return said
        return said + ("." if stopped and ENDS_SENTENCE.match(rest) else " " if stopped and rest[:1].isalnum() else "")

    def _days(self, m: re.Match[str]) -> Said:
        first, last = int(m["first"]), int(m["day"])
        head = (f"{cardinal(int(m['year']))} " if m["year"] else "") + self._month(m["month"])
        if first >= last:
            return None
        said, end = tail(m.string, m.end(), cardinal(last), last)
        if BETWEEN.match(after(m)):
            return f"{head} {day(first)} és {day(last)}"
        if end > m.end() and not re.match(r"\.?-ig", m.string[m.end() : m.end() + 5]):
            return f"{head} {day(first)}-{said}", end
        said = f"{head} {bend(day(first), 'from')} {bend(day(last), 'until')}"
        return (said, end) if end > m.end() else self._after_day(m, said, m["stop"] == ".")

    def _season(self, m: re.Match[str]) -> Said:
        if int(m[2]) % 100 != (int(m[1]) + 1) % 100 or BETWEEN.match(after(m)):
            return None
        said = f"{cardinal(int(m[1]))}–{cardinal(int(m[2]))}"
        return (bend(said, "adj"), m.end() + 1) if re.match(rf"\. [{LOW}]", after(m)) else tail(m.string, m.end(), said)

    def _years(self, m: re.Match[str]) -> Said:
        first, last = cardinal(int(m[1])), cardinal(int(m[2]))
        said, end = tail(m.string, m.end(), last)
        if int(m[1]) >= int(m[2]):
            return None
        if BETWEEN.match(after(m)):
            return f"{first} és {last}"
        if end > m.end() and not said.endswith("ig"):
            return f"{first}–{said}", end
        if stop := re.match(r"\. évi", after(m)):
            return f"{ordinal(int(m[1]))}–{ordinal(int(m[2]))}", m.end() + stop.end() - 4
        return f"{bend(first, 'from')} {bend(last, 'until')}", end

    def _clock(self, hours: str, minutes: str) -> str:
        return f"{two(cardinal(int(hours)))} óra" + (f" {cardinal(int(minutes))}" if int(minutes) else "")

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        word = r"(?: ?(?:ór(?P<case>[aá]\w*)|h(?!\w)))?"
        # "0:07-tel a vége előtt" are seconds.
        yield (
            (
                rf"{CHAINED}([0-5]?\d):([0-5]\d)(-[^\W\daáeéiíoóöőuúüű]{{1,3}}[ae]l)"
                r"(?= (?:a )?(?:vég|lejár|befejez|kezd|előtt))"
            ),
            lambda m: (
                (f"{two(cardinal(int(m[1])))} perc " if int(m[1]) else "") + f"{two(cardinal(int(m[2])))} másodperccel"
            ),
        )
        # Verses: "Máté 7,7", "Mózes 1. könyve 4:21-23".
        yield (
            rf"{LOOSE}(\d{{1,3}})[,:.] ?(\d{{1,3}})(?:[-–](\d{{1,3}}))?(?![\w:]|[.,-]\d)",
            lambda m: (
                f"{cardinal(int(m[1]))} {'-'.join(cardinal(int(part)) for part in m.groups()[1:] if part)}"
                if VERSE.search(before(m))
                else None
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: (
                f"{two(cardinal(int(m[1])))} óra {two(cardinal(int(m[2])))} perc {two(cardinal(int(m[3])))} másodperc"
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}):([0-5]\d[.,]\d{{1,3}})(?![\w:])",
            lambda m: f"{two(cardinal(int(m[1])))} perc {say(re.sub('^0', '', m[2]))} másodperc",
        )
        yield (
            rf"{LOOSE}{hour}[:.]{minute}{DASH}{hour}[:.]{minute}(?![\w:%]|[.,/]\d){word}",
            self._hours,
        )
        yield (
            (
                rf"{LOOSE}{hour}(?:[:.]{minute})?{DASH}{hour}(?:[:.]{minute})?(?![\w:%]|[.,/]\d)"
                r"(?=(?: órá(?:ig|tól)| ?h(?!\w)|-ig(?!\w)| óra(?!\w)|(?! ?\w)))"
            ),
            self._short_hours,
        )
        yield (
            rf"{CHAINED}{hour}(?P<sign>[:.]){minute}(?!\d|[:/]\d|[.,]\d|%){word}",
            self._time,
        )
        yield r"(?<!\w)[Ff](?=1?\d-(?:kor|ra|re|ig|t[óő]l)(?!\w))", lambda m: "Fél" if m[0] == "F" else "fél"
        yield rf"{LOOSE}{hour} ?ó(?![\w.])", lambda m: f"{two(cardinal(int(m[1])))} óra"
        yield rf"{CHAINED}(\d+[.,]\d+) ?: ?1(?![\w:]|[.,]\d)", lambda m: f"{say(m[1])} az egyhez"
        yield (
            rf"{CHAINED}(\d{{1,2}}): (\d{{1,2}})(?= ar[aá]ny)",
            lambda m: f"{cardinal(int(m[1]))}-{cardinal(int(m[2]))}",
        )
        yield rf"{LOOSE}{hour} ?[hó] ?{minute}(?![\w:])", lambda m: tail(m.string, m.end(), self._clock(m[1], m[2]))
        # Verses and scores: "2:6-7", "25:18".
        yield (
            rf"{CHAINED}(\d{{1,3}})(?: : |:)(\d{{1,3}})(?![\w:]|[.,]\d)(?!\s?=)",
            lambda m: tail(m.string, m.end(), f"{cardinal(int(m[1]))}-{pair(m[2])}"),
        )
        # "3/4 9" and "1/2 8-kor" are times.
        quarters = {"1/2": "fél", "½": "fél", "1/4": "negyed", "¼": "negyed", "3/4": "háromnegyed", "¾": "háromnegyed"}
        yield (
            (
                rf"{LOOSE}(1/2|1/4|3/4|½|¼|¾) ?(\d{{1,2}})(?=-(?:kor|ig|ra|re|t[óő]l)|[.,!?]?$"
                r"| (?:óra|után|előtt|körül|felé))"
            ),
            lambda m: (
                tail(
                    m.string,
                    m.end(),
                    f"{quarters[m[1]]} {cardinal(int(m[2]))}",
                )
                if 0 < int(m[2]) < 13
                else None
            ),
        )

    def _time(self, m: re.Match[str]) -> Said:
        """Say a time: "17:30-kor" is "tizenhét óra harminckor", "18.00 órakor" is "tizennyolc órakor"."""
        ahead, rest, case = before(m), after(m), m["case"]
        said = self._clock(m[1], m[3])
        if case is None and m["sign"] == ".":
            ending = re.match(r"-(?:kor|ig|t[óő]l|r[ae])(?!\w)", rest)
            unit = re.match(rf" ?(?:{UNIT}|{MONEYS}|%|{BIGS}(?!\w)|[{LOW}]+os |karát)", rest)
            likely = HOURS_JUST.search(ahead) or (
                m[3][1] in "05" and (HOURS.search(ahead) or re.match(" (?:után|előtt|körül)", rest))
            )
            if unit or not (
                likely
                or (m[3] == "00" and len(m[1]) == 2 and not re.match("-", rest))
                or (
                    re.search(r"(?:^|[\n.!?;])\s*$", ahead)
                    and re.match(rf"(?::| ?[-–]? ?[{HIGH}])", rest)
                    and m[3][1] in "05"
                )
                or (ending and m[3][1] in "05")
                or m[0][-1] == "h"
                or (re.search(r"(?:nap|[aeáé]n|\.) $", ahead) and m[3] == "00")
            ):
                return None
        if case is None and m["sign"] == ":" and int(m[3]) and (SCORE.search(rest) or SCORE_AHEAD.search(ahead)):
            return None
        if case is None:
            return tail(m.string, m.end(), said)
        ending = case[1:]
        if not int(m[3]):
            return f"{said[:-1]}{case}"
        return f"{said}" if not ending else bent(said, ending) or f"{said} ór{case}"

    def _hours(self, m: re.Match[str]) -> Said:
        """Say opening hours: "8:00-16:30" is "nyolc órától tizenhat óra harmincig"."""
        if ":" not in m[0] and not (
            m[2][1] in "05"
            and m[4][1] in "05"
            and (HOURS.search(before(m)) or m["case"] or m[2] + m[4] in ("0000", "3000", "0030", "3030"))
        ):
            return None
        first, last = self._clock(m[1], m[2]), self._clock(m[3], m[4])
        if BETWEEN.match(after(m)):
            return f"{first} és {last}"
        if re.match(" körül", after(m)):
            return f"{first}–{last}"
        _, end = tail(m.string, m.end(), last)
        return f"{bend(first, 'from')} {bend(last, 'until')}", end

    def _short_hours(self, m: re.Match[str]) -> Said:
        """Say "9-17 óráig", "8-16h" and "H-P 9-17" as hours. "3-5 óra" is how long something takes."""
        rest = after(m)
        if (not (m[2] or m[4]) and int(m[3]) <= int(m[1])) or ("." in m[0] and not HOURS.search(before(m))):
            return None
        until = re.match(r"-ig(?!\w)", rest)
        named = re.match(r" óráig| óra(?!\w)| ?h(?!\w)", rest)
        days = re.search(
            rf"(?:(?<!\w)(?:{longest_first(DAYS)})|péntek(?:ig)?|szombat|vasárnap|nyitva|rendel\w*|fogadás)[.:]?:? ?$",
            before(m),
        )
        if not until and not (named and (int(m[3]) > 12 or "óráig" in named[0])) and not days:
            return None
        first, last = (self._clock(h, n) if n else cardinal(int(h)) for h, n in ((m[1], m[2]), (m[3], m[4])))
        if BETWEEN.match(rest):
            return f"{first} és {two(last)}"
        if named:
            return f"{bend(first, 'from')} {two(last)} óráig", m.end() + named.end()
        return f"{bend(first, 'from')} {bend(last, 'until')}", m.end() + (until.end() if until else 0)

    def _sums(self) -> Iterable[Step]:
        yield rf"{LOOSE}(\d\d)\+(\d\d?)\.(?= )", lambda m: f"{cardinal(int(m[1]))} plusz {ordinal(int(m[2]))}"
        yield (
            rf"{LOOSE}{N}(?:(?:\s?[-−–+*×xX÷/]\s?|:| : ){N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: self._sum(m[0]),
        )
        yield rf"{LOOSE}{N}(?: ?\+ ?{N})+{END}", lambda m: self._sum(m[0])
        # "60x90 cm" and "2x" are "hatvanszor kilencven" and "kétszer".
        size = rf"({N})(?: ?({UNIT}))?"
        yield rf"{LOOSE}{size} ?[xX×*] ?{size}(?: ?[xX×*] ?{size})?(?!\d)", self._sizes
        yield (
            rf"{LOOSE}(\d+)[-–](\d+) ?[x×](?!\w| ?\d)",
            lambda m: f"{two(cardinal(int(m[1])))}-{bend(say(m[2]), 'times')}",
        )
        yield rf"{LOOSE}(\d+) ?[x×](?!\w)", lambda m: bend(say(m[1]), "times")
        yield (
            rf"(?<![\w.,/])(?<!\d )[x×]([1-9])(?![\w/-]|[.,]\d| ?[x×]| ?(?:{UNIT}))",
            lambda m: bend(say(m[1]), "times"),
        )
        yield r"(?<!\w)\+ ?(?=(?i:áfa)(?!\w))", lambda _: "plusz "
        # "1,5 óra" and "2,5 év".
        yield (
            rf"{LOOSE}([1-9])[.,]5(?=(?: | ?-)?(?:óra|órá|év(?!f)|nap|hét|hetes|heti|hónap|perc)[{LOW}]*(?!\w))( ?-)?",
            lambda m: ("másfél" if m[1] == "1" else f"{two(cardinal(int(m[1])))} és fél") + (" " if m[2] else ""),
        )
        yield rf"{LOOSE}1,5(?= (?:millió|milliárd)(?!\w))", lambda _: "másfél"
        yield r"(?<=[\w)€$%]) ?= ?(?=[\w(€$-])", lambda _: " egyenlő "
        yield r"(?<=[\d%])\+(?=[^\W\d_]{3})|(?<=\d[ek])\+(?=[^\W\d_]{3})", lambda _: " plusz "
        yield r"(?<=[^\W\d_][²³ ])[x×](?= ?\d)", lambda _: "szorozva"
        yield (
            r"(?<!\w)([12])[.,](\d\d)(?: ?(m))?(?= ?(?:magas|vagyok|centi))",
            lambda m: f"{cardinal(int(m[1]))} {'méter ' if m[3] else ''}{cardinal(int(m[2]))}",
        )
        yield r"(?<=[\w)] )\+(?= [^\W\d_])", lambda _: "plusz"

    def _sizes(self, m: re.Match[str]) -> Said:
        """Say "60x90 cm" and "60 cm x 90 cm" as "hatvanszor kilencven centiméter"."""
        *sides, last = [say(part) for part in m.group(1, 3, 5) if part]
        units = [part for part in m.group(2, 4, 6) if part]
        said = " ".join([*(bend(side, "times") for side in sides), last])
        if not units:
            return tail(m.string, m.end(), said)
        # "3 kg x 2" are two things.
        if len({UNITS[unit] for unit in units}) > 1 or m[0][-1].isdigit():
            return None
        return tail(m.string, m.end(), f"{two(said)} {UNITS[units[0]]}")

    def _sum(self, written: str) -> str:
        parts = re.findall(rf"{N}|[^\s\d]", written)
        out = ""
        for part in parts:
            if part in "*×xX":
                out = f"{bend(out.rstrip(), 'times')} "
            else:
                out += (SUMS.get(part) or ("mennyi" if part == "?" else say(part))) + " "
        return out.rstrip()

    def _romans(self) -> Iterable[Step]:
        roman = "[IVXLCDM]"
        yield (
            rf"(?<![\w.])({roman}+)(?:\.?{DASH}|/)({roman}+)\.(?= ?[^\W\d_])",
            lambda m: (
                f"{ordinal(first)}-{ordinal(last)}" + " " * after(m)[:1].isalpha()
                if (first := from_roman(m[1])) and (last := from_roman(m[2]))
                else None
            ),
        )
        # "I/3. fejezet".
        yield (
            rf"(?<![\w.])([IVX]+)/(\d{{1,3}})(?!\w)(?:\.(?= [{LOW}]|,))?",
            lambda m: (
                None
                if not from_roman(m[1])
                else f"{ordinal(from_roman(m[1]))} emelet {cardinal(int(m[2]))}"
                if ADDRESS.search(before(m))
                else f"{cardinal(from_roman(m[1]))} per {cardinal(int(m[2]))}"
            ),
        )
        yield (
            r"(?<![\w./])([IVX]+)/([A-H])(?!\w)|(?<![\w./])(\d{1,2})/([IVX]+)(?!\w)",
            lambda m: (
                f"{cardinal(from_roman(m[1]))} per {m[2]}"
                if m[1] and from_roman(m[1])
                else f"{cardinal(int(m[3]))} per {cardinal(from_roman(m[4]))}"
                if m[3] and from_roman(m[4])
                else None
            ),
        )
        yield rf"(?<![\w'’&])({roman}+)(\.?)(?![\w'’])", self._roman

    def _roman(self, m: re.Match[str]) -> Said:
        written, stop, rest, ahead = m[1], m[2], after(m), before(m)
        number = from_roman(written)
        if not number or (re.search(r"\d ?$", ahead) and len(written) == 1 and not stop):
            return None
        large = bool(set(written) & set("LCDM"))
        if stop:
            law = re.match(r" ?(?:törv|tv|tc|évf|fej|köt|száz|kong|cikk|közgy|Nemz|kerül)", rest)
            # "V. L. Péter" and "C. Ronaldo" have the first letters of names.
            if (large and not law) or re.search(rf"(?<!\w)[{HIGH}]\. ?$", ahead) or re.match(rf" ?[{HIGH}]\.", rest):
                return None
            if (
                number > 4
                and len(written) == 1
                and re.match(rf" (?!(?:{KINGS})(?!\w))[{HIGH}]", rest)
                and not re.search(r"(?:(?<!\w)[Aa]z?|Budapest,?) $", ahead)
            ):
                return None
            if re.match(rf" ?[{LOW}{HIGH}]|[,/:]| ?[-–] ?{'[IVXLCDM]'}| §|\)", rest):
                return ordinal(number) + " " * rest[:1].isalpha()
            if re.match(r"[-–]\w", rest):
                return tail(m.string, m.end(), cardinal(number), number)
            return f"{ordinal(number) if re.search(r'(?<!\w)[Aa]z? $', ahead) else cardinal(number)}."
        if large or written == "XXX":
            return None
        said, end = tail(m.string, m.end(), cardinal(number), number)
        if end > m.end() or re.match(r"/\d", rest):
            return (said, end) if end > m.end() or len(written) > 1 else None
        return (
            said
            if (len(written) > 1 and not re.match("-[A-Za-z]", rest)) or re.search("(?:NB|osztály|rész) $", ahead)
            else None
        )

    def _amounts(self) -> Iterable[Step]:
        """Numbers with money, thousands, units, percent and degrees."""
        minus = r"(?:(?<![^\s(«\"„.…:])([-−–+±~≈<>≤≥]\s?))?"
        zero = r"(?:,\s?[-–]+|\.\s?[-–]+)?"
        more = rf"(?:({N})(?:-[aoeö]?s)?\s?[-–—]\s?)?({N})"
        yield (
            rf"{minus}(?<![\w.,/:])([€$£]|(?:EUR|HUF|USD|GBP|CHF) ) ?({N})(?:[-–]({N}))?(?: ?({BIGS})(?!\w))?",
            lambda m: self._amount(m, m[1], m[3] if m[4] else None, m[4] or m[3], m[5], MONEY[m[2].strip()]),
        )
        yield (
            rf"{minus}{LOOSE}{more}{zero} ?(?:({BIGS}) ?)?({MONEYS})(?P<per>{PER_UNIT})?",
            lambda m: self._amount(m, m[1], m[2], m[3], m[4], MONEY[m[5]]),
        )
        yield rf"{LOOSE}({N})(?:,-|,–|\.-)(?![\w-])", lambda m: f"{say(m[1])} forint"
        # "-15...-20 fok"
        yield (
            rf"(?<![\w.,/-])[-−–]({N}) ?(?:\.{{2,3}}|…|[-–]) ?[-−–]({N}) ?(?:fok|°C?)(?![\w/])",
            lambda m: f"mínusz {say(m[1])}, mínusz {two(say(m[2]))} {'fok' if m[0][-1] in 'k°' else 'Celsius-fok'}",
        )
        yield (
            (
                rf"{minus}{LOOSE}{more}(\+)?(?: ?(%|‰)| ?(°|º|fok) ?([CF])(?!\w)| ?([°º])(?!\w)|[ -]?({UNIT}))"
                rf"(?P<per>{PER_UNIT})?"
            ),
            self._measured,
        )
        yield (
            rf"{minus}{LOOSE}{more}(?: ?(mrd|Mrd|MRD|mió|mio|mill)(?:\.(?= [{LOW}])|(?!\w))|([ekKM])(?!\w))",
            lambda m: (
                None
                if (m[5] in ("K", "k", "M") and m[3] in ("2", "3", "4", "5", "8"))
                or (m[5] == "K" and re.fullmatch("\\d\\d[1-9]", m[3]))
                or DEVICE.search(before(m) + m[3])
                else self._amount(m, m[1], m[2], m[3], m[4] or m[5], "")
            ),
        )

    def _measured(self, m: re.Match[str]) -> Said:
        first, written, plus, percent, _, scale, _, unit = m.groups()[1:9]
        ahead, rest = before(m), after(m)
        if percent and (gap := re.match("(?:- | -)[ae](?!\\w)", rest)):
            return (
                f"{self._amount(m, m[1], first, written, None, 'százalék')[0]}{'a' if percent == '%' else 'e'}",
                m.end() + gap.end(),
            )
        if (
            unit == "A"
            and value(written)[0] < 14
            and m.string[m.end() - 2].isdigit()
            and re.match("-(?!es)|\\.?$", rest)
        ):
            return None
        if unit:
            glued = m.string[m.end(3) : m.start(9)]
            if glued == "-" and (len(unit) < 3 or unit == "cal"):
                return None
            if len(unit) == 1 and (DEVICE.search(ahead + written) or ADDRESS.search(ahead)):
                return None
            if unit in ("A", "V", "E", "L", "J", "W") and re.match(r"[ -]?(?:oszt|\w+/)|-?\d|-(?:[aá]|e(?!s))", rest):
                return None
            if not glued and len(unit) == 1 and unit.isupper() and re.search(r"[^\W\d_]-?$|[A-Z]{2} $", ahead):
                return None
            if unit in ("t", "g", "m", "h", "l", "p.", "o.") and re.match(r"['’]|\.\w", rest):
                return None
            if unit[-1] == ".":
                said, end = self._amount(m, m[1], first, written, None, UNITS[unit])
                return said, end - 1 if end == m.end() and ENDS_SENTENCE.match(rest) else end
        name = {"%": "százalék", "‰": "ezrelék"}.get(percent or "") or UNITS.get(unit or "") or "fok"
        if scale:
            name = "Celsius-fok" if scale == "C" else "Fahrenheit-fok"
        # The light has a wave of so many nanometres.
        if unit == "nm" and re.match(r"(?:-es)?,? (?:hullám|láthatatlan|infra|fény|lézer)|-es csík", rest):
            name = "nanométer"
        if unit == "Nm" and re.search("(?i)nyomaték|motor|lóerő|(?<!\\w)LE(?!\\w)", ahead + rest):
            name = "newtonméter"
        said = self._amount(m, m[1], first, written, None, name)
        return (said[0].replace(f" {name}", f" plusz {name}"), said[1]) if plus and isinstance(said, tuple) else said

    def _amount(
        self, m: re.Match[str], sign: str | None, first: str | None, last: str, big: str | None, name: str
    ) -> Said:
        """The words of a number with its thousands and its unit: "500 eFt" is "ötszázezer forint"."""
        whole, decimals = value(last)
        name = f" {name}" if name else ""
        if big and BIG[big] == "ezer" and not decimals and not first:
            said = cardinal(whole * 1000)
        else:
            said = two(say(last)) + (f" {BIG[big]}" if big else "")
        if first:
            between = BETWEEN.match(after(m))
            said = f"{two(say(first))} és {said}" if between else self._pair(two(say(first)), said)
        said += name
        end = m.end() + bool(name and re.match(rf"\.(?:,| [{LOW}(])", after(m)))
        if per := m.groupdict().get("per"):
            times, unit = re.fullmatch(PER_UNIT, per).groups()
            said += f" per {two(cardinal(int(times))) + ' ' if times else ''}{PER[unit]}"
        if not name and re.match(r"\s?-", after(m)[:2]) is None:
            return self._signed(m, sign, said), end
        said, end = tail(m.string, end, said)
        if end == m.end() and (noun := re.compile(rf"-(?=[{LOW}]{{4}})").match(m.string, end)):
            said, end = f"{said} ", noun.end()
        return self._signed(m, sign, said), end

    def _pair(self, first: str, last: str) -> str:
        return f"{first}{'–' if ' ' in first or '-' in first + last else '-'}{last}"

    def _signed(self, m: re.Match[str], sign: str | None, said: str) -> str:
        """The words with a minus only where one is meant: a dash in front of a number is mostly a dash."""
        if not sign:
            return said
        mark, gap = sign[0], sign[1:]
        if mark in "-−–":
            glued = not gap and not re.search(r"[\d%.]\s*$", before(m))
            meant = (
                mark == "−"
                or re.search("fok|százalék|egész", said)
                or COLD.search(before(m)[-40:])
                or COLD.search(after(m))
            )
            return f"mínusz {said}" if glued and (meant or re.search(r"(?:\(|az? |, )$", before(m))) else sign + said
        words = {"+": "plusz", "±": "plusz-mínusz", "~": "körülbelül", "≈": "körülbelül"}
        more = {"<": "kisebb, mint", ">": "nagyobb, mint", "≤": "legfeljebb", "≥": "legalább"}
        return f"{(words | more)[mark]} {said}"

    def _ordinals(self) -> Iterable[Step]:
        # "8.a osztály", "5/B osztály", "7. b-sek".
        yield (
            (
                rf"{LOOSE}(\d{{1,2}})(?:\.([a-hA-H])(?!\w|\.)"
                r"|[./]? ?([a-hA-H])\.?(?=(?:-\w+)? oszt|(?<![DG])-s(?:ok|ek)?(?!\w)))"
            ),
            lambda m: (
                f"{ordinal(int(m[1]))} {m[2] or m[3]}" if 0 < int(m[1]) < 14 and not ADDRESS.search(before(m)) else None
            ),
        )
        yield rf"{CHAINED}(?:(\d{{1,4}})\.?{DASH})?(\d{{1,4}})\.(?![\w.]| 000|[-–]\w|\s?[-–]\s?\d)", self._stopped
        yield (
            rf"{CHAINED}(\d{{1,4}})\.(?=\s?[-–]\s?\d)",
            lambda m: ordinal(int(m[1])) if re.match(r"\s?[-–]\s?\d+\.", after(m)) and int(m[1]) < 1000 else None,
        )
        yield (
            rf"{LOOSE}(\d{{1,4}})(?= (?:sz\.|számú))",
            lambda m: bend(cardinal(int(m[1])), "adj"),
        )
        yield rf"{CHAINED}(\d{{1,3}})\.(?=[{LOW}]{{3}})", lambda m: f"{ordinal(int(m[1]))} "

    def _stopped(self, m: re.Match[str]) -> Said:
        """Say a number with a full stop, which makes an ordinal of it or ends the sentence."""
        ahead, rest = before(m), m.string[m.end() : m.end() + 60]
        number = int(m[2])
        if m[2][0] == "0" and len(m[2]) > 1 and number > 12:
            return None
        head = f"{ordinal(int(m[1]))}-" if m[1] else ""
        plain = (f"{two(cardinal(int(m[1])))}-" if m[1] else "") + cardinal(number)
        nth = head + ordinal(number)
        if not m[1] and 0 < number < 32 and DATE_CHAIN.search(ahead):
            return self._after_day(m, day(number), stopped=True)
        house = ADDRESS.search(ahead) and not re.match(" (?:em|ajtó|ker|km|kilom)", rest)
        if 1600 < number < 2100 and not m[1]:
            if re.match(" (?:évi|év(?:ben|től|ig|et|re|hez|nek|ről|ből)?)(?!\\w)", rest) or re.match(
                " (?:és|vagy|illetve) \\d{4}\\. év", rest
            ):
                return nth
            return plain if re.match(rf" ?(?:[{LOW}]|{ROMAN_MONTH}\. |{MONTH})", rest) else f"{plain}."
        if re.match(" (?:szám alatt|sz\\. alatt|alatt)", rest) or (house and re.match(" szám", rest)):
            return plain if re.match(" alatt", rest) else bend(plain, "adj")
        if re.match(" (?:számú|sz\\. )", rest):
            return bend(plain, "adj")
        if re.match(rf" (?:[{LOW}§])", rest):
            return plain if house else nth
        if house:
            return plain + ("" if rest[:1] == "," else "," if re.match(r" (?:\d|[IVX]+[./])", rest) else ".")
        if rest[:1] in tuple(",;)/"):
            # "2.) Írd le!" counts the lines of a list.
            return plain if rest[0] == ")" and "(" not in ahead else nth
        named = number < 100 and re.search(r"(?<!\w)[Aa]z? $", ahead)
        if capital := re.match(rf" [„\"]?([{HIGH}][{LOW}]*)", rest):
            return nth if named or capital[1] in DATA["proper"] else f"{plain}."
        return f"{nth if named else plain}."

    def _numbers(self) -> Iterable[Step]:
        # What people type in chats: "2en".
        yield r"(?<!\w)([2-9])[ae]n(?!\w)", lambda m: bend(cardinal(int(m[1])), "people")
        yield (
            rf"{CHAINED}(\d{{1,4}})/(\d{{1,5}})(\.(?! sz\.)|)(?![^\W\d_](?<!R)|[\d_/]|[.,]\d)",
            self._slash,
        )
        yield (
            r"(\d*) ?([½¼¾⅓⅔])",
            lambda m: self._with_unit(
                m, (f"{two(cardinal(int(m[1])))} és " if m[1] else "") + share(*FRACTION_SIGNS[m[2]])
            ),
        )
        yield (
            r"(?<![\w.,/:])(\d\d?)\.(\d\d?)\.(\d\d?)(?=-[áé]n(?!\w))",
            lambda m: (
                f"{cardinal(int(m[1]))}, {cardinal(int(m[2]))}, {bend(day(m[3]), 'on')}",
                m.end() + 3,
            ),
        )
        yield (
            r"(?<![\w.,/:])\d{1,4}(?:\.\d{1,4}){2,}(?![\w]|[.,]\d)",
            lambda m: " pont ".join(pair(part) for part in m[0].split(".")),
        )
        # "4.2. fejezet" and "3.1 pont".
        yield (
            (
                rf"{CHAINED}(\d{{1,2}})\.(\d{{1,2}})(?:\.(?= pont)|\.?(?= pont(?:ja|j[aá]ban|ban|ba)(?!\w))"
                r"|\.?(?= (?:al)?(?:fejezet|szakasz|ábr[aá]|táblázat|bekezdés)))"
            ),
            lambda m: f"{cardinal(int(m[1]))} pont {bend(cardinal(int(m[2])), 'adj')}",
        )
        # A house: "12/A", "5/b.".
        yield (
            rf"{CHAINED}(\d{{1,3}})/([a-zA-Z])(?!\w)(?:\.(?= [§{LOW}]))?",
            lambda m: f"{cardinal(int(m[1]))} per {m[2]}",
        )
        yield (
            rf"(?<=[^\W\d_] )(\d{{1,2}})\.(\d)(?=(?:-\w+)?(?:[\s,)]|$))(?! ?(?:{UNIT}|[{LOW}]+(?:[oe]?t|[oe]s)\b))",
            lambda m: (
                tail(m.string, m.end(), f"{cardinal(int(m[1]))} pont {cardinal(int(m[2]))}")
                if re.search(r"(?<!\w)(?:[a-z]?[A-Z][A-Za-z]+|[Rr]ádió|verzió|v\.) $", before(m))
                or re.match(" (?:surround|csatorn|hang|verzió)", after(m))
                else None
            ),
        )
        yield (
            rf"{CHAINED}({N})[-–]({N}){END}",
            lambda m: (
                tail(m.string, m.end(), self._pair(two(say(m[1])), say(m[2])))
                if value(m[1])[1] or value(m[2])[1]
                else None
            ),
        )
        # "v4.4" and "PHP8.1".
        yield r"(?<=[^\W\d_])(\d{1,2})\.(\d{1,2})(?!\w|\.?\d)", lambda m: f" {cardinal(int(m[1]))} pont {pair(m[2])}"
        # "COVID-19", "M7-es", "A4" and "iPhone13".
        yield r"(?<=[^\W\d_])[-–]?(\d+)(?!\w|[.,:/]\d|-\d)", self._named
        yield r"(?<=[^\W\d_])-?(\d+)(?=[^\W\d_])", lambda m: f" {digits(m[1]) if len(m[1]) > 4 else pair(m[1])} "
        yield rf"{CHAINED}(\d{{1,4}}){DASH}(\d{{1,4}})(?:{DASH}(\d{{1,4}}))?(?![\w/]|[.,:]\d|[-–]\d)", self._range
        yield (
            rf"(?:(?<![^\s(«\"„.…'’])([-−–+±~≈<>≤≥]\s?))?{CHAINED}({N})(\+)?(?!\d)",
            self._plain,
        )
        yield r"\d+", lambda m: digits(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else cardinal(int(m[0]))

    def _named(self, m: re.Match[str]) -> Said:
        if len(m[1]) > 5:
            return f" {groups(m[1])}"
        said, end = tail(m.string, m.end(), pair(m[1]), int(m[1]))
        return f" {said}", end

    def _slash(self, m: re.Match[str]) -> Said:
        """What a slash means: "1/3" is a share, "2/3." a house, "120/80" a pressure and "12/2015." a law."""
        first, last = int(m[1]), int(m[2])
        apart = f"{pair(m[1])} per {pair(m[2])}"
        if m[3]:
            return apart if re.match(rf" ?[({LOW}]", after(m)) or last > 999 else f"{apart}."
        if (
            first >= last
            or last > 100
            or m[1][0] == "0"
            or ADDRESS.search(before(m))
            or (last > 10 and last not in (20, 100))
            or (last == 10 and first > 1)
            or re.match(" (?:csillag|pont)", after(m))
        ):
            return tail(m.string, m.end(), apart, last)
        if (first, last) == (1, 2) and re.match("-[eé]", after(m)):
            return tail(m.string, m.end(), "fel")
        # "1/3-ad" writes a part of the word again.
        again = re.match(rf"-[aeoö]d([{LOW}]*)(?!\w)", after(m))
        return (
            (share(first, last) + again[1], m.end() + again.end()) if again else self._with_unit(m, share(first, last))
        )

    def _with_unit(self, m: re.Match[str], said: str) -> tuple[str, int]:
        if unit := re.compile(rf" ?({UNIT})").match(m.string, m.end()):
            return tail(m.string, unit.end(), f"{said} {UNITS[unit[1]]}")
        return tail(m.string, m.end(), said)

    def _range(self, m: re.Match[str]) -> Said:
        """Say "10-15 perc", "3-2" and "14-16-18. szám": the numbers stand next to each other."""
        numbers = [part for part in m.groups() if part]
        # "2023 – 4-es" are two things.
        if re.search(r"\s", m[0]) and len(m[1]) > 2 * len(m[2]):
            return None
        if any(part[0] == "0" and len(part) > 1 for part in numbers):
            return "-".join(pair(part) for part in numbers)
        said, end = tail(m.string, m.end(), cardinal(int(numbers[-1])), int(numbers[-1]))
        ahead = [cardinal(int(part)) for part in numbers[:-1]]
        rest = after(m)
        if end == m.end():
            said = self._ahead_of_noun(said, rest, int(numbers[-1]))
            if BETWEEN.match(rest) and len(numbers) == 2:
                return f"{ahead[0]} és {said}"
            if noun := re.compile(rf"-(?=[{LOW}]{{3}})").match(m.string, end):
                said, end = f"{two(said)} ", noun.end()
        if said.endswith(("két", "két ")) or (
            re.match(rf" [{LOW}]", rest) and rest.split()[0].strip(".,") not in AFTER_TWO
        ):
            ahead = [two(part) for part in ahead]
        joint = "–" if any("-" in part for part in (*ahead, said)) else "-"
        return joint.join((*ahead, said)), end

    def _ahead_of_noun(self, said: str, rest: str, number: int) -> str:
        """Say "két" for "kettő" ahead of what is counted. A year counts nothing."""
        word = re.match(rf" ?([{LOW}]+)", rest)
        if not said.endswith("kettő") or not word or word[1] in AFTER_TWO:
            return said
        return said if 1000 < number < 2100 and word[1] not in COUNTED else two(said)

    def _plain(self, m: re.Match[str]) -> Said:
        sign, written, plus = m.groups()
        rest, ahead = after(m), before(m)
        whole, decimals = value(written)
        number = whole if not decimals else None
        said = say(written)
        if plus:
            return self._signed(m, sign, f"{said} plusz")
        if number is None:
            written_ending = SEPARATED.match(m.string, m.end())
            ending = written_ending[written_ending.lastindex] if written_ending else ""
            if not decimals.strip("0"):
                said = f"{two(cardinal(whole))} egész nulla" if ending else said
            elif re.match("sz[oeö]r", ending) and decimals == "5":
                said = f"{two(cardinal(whole))} és fél" if whole != 1 else "másfél"
            # "2,5-ös" is "két egész ötös", and "2,5-re" may be "két egész öt tizedre".
            elif (said.endswith("század") and re.search("[eöő](?!rt)", ending)) or (
                not said.endswith("század") and re.search("[aáoóö]|(?<!d)el$", ending)
            ):
                said = said.rpartition(" ")[0]
            said, end = tail(m.string, m.end(), re.sub("két$", "kettő", said))
            return self._signed(m, sign, said), end
        if re.search(r"(?i)(?<!\w)(?:fél|negyed|háromnegyed) $", ahead) and number < 25:
            said, end = tail(m.string, m.end(), said, number)
            return said, end
        if number < 32 and DATE_CHAIN.search(ahead) and re.match(r"\s*(?:[,;:)]|$|között|és |vagy )", rest):
            return day(number)
        if number < 32 and (until := re.match("-ig(?!\\w)", rest)) and self._until_day(number, ahead):
            return bend(day(number), "until"), m.end() + until.end()
        said, end = tail(m.string, m.end(), said, number)
        if end == m.end():
            said = self._ahead_of_noun(said, rest, number)
            if noun := re.compile(rf"-(?=[{LOW}]{{3}})").match(m.string, end):
                said, end = f"{two(said)} ", noun.end()
        return self._signed(m, sign, said), end

    def _until_day(self, number: int, ahead: str) -> bool:
        """Whether "23-ig" is a day: after "20-án", and above 24 where nothing is counted from a number."""
        if SINCE_DAY.search(ahead):
            return True
        if HOURS_JUST.search(ahead) or number < 13:
            return False
        days = re.findall(r"(?<!\d)(\d\d?)-j?[áé]\w*", ahead)
        return int(days[-1]) < number if days else number > 24 and not re.search(r"\d\S*t[óő]l ", ahead)

    def _free_units(self, start: str) -> Step:
        """Units without a number: "hány km-re", "Ft/hó"."""
        return (
            rf"{start}(?<!\w)(?<!\w['’])({longest_first(DATA['free_units'])})({PER_UNIT})?(?![\w/²³]|['’´`]\w|(?<=MM)-[A-Z])",
            lambda m: tail(m.string, m.end(), (UNITS.get(m[1]) or MONEY[m[1]]) + (f" per {PER[m[4]]}" if m[2] else "")),
        )

    def _words(self) -> Iterable[Step]:
        # A lone sign closes no quote: "gyerekbicikli 16", használt".
        yield (
            (
                r"(?<=(?<!\d )(?<![\w.,:'’´′])\d\d)[\"”](?![\w-])|(?<=(?<!\d )(?<![\w.,:'’´′])\d)[\"”](?![\w-])"
                r"|(?<=\d[.,]\d)[\"”](?![\w-])"
            ),
            lambda m: (
                " colos"
                if not re.search(r"[\"“”„]", m.string[: m.start()] + m.string[m.end() :]) and not is_english(m)
                else None
            ),
        )
        # A screen of so many inches. A quotation mark after a number is mostly only that.
        yield (
            (
                r"(?<=\d) ?[\"”″'’]{1,2}(?:-[oe]s(?!\w)"
                r"|(?= (?:TV|LED|monitor|kijelző|tévé|televízió|laptop|tablet|felni)))"
            ),
            lambda _: " colos",
        )
        yield (
            (
                r"(?<=[\w²³])/(perc|csoport|szoba|éj|éjszaka|fő|nap|hó|hónap|év|óra|hét|alkalom|db|kg"
                r"|vásárló|vevő|család|személy|vendég|háztartás)(?!\w)"
            ),
            lambda m: tail(m.string, m.end(), f" per {PER[m[1]]}"),
        )
        yield rf"{LOOSE}(\d+,\d)/(10|5)(?![\w/])", lambda m: f"{say(m[1])} per {cardinal(int(m[2]))}"
        yield r"(?<![\w%])%(?!\w)", lambda m: tail(m.string, m.end(), "százalék")
        yield r"(?<!\w)[€£](?!\w)", lambda m: tail(m.string, m.end(), MONEY[m[0]])
