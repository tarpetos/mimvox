"""Odia: endings stand after whole words, so what is before and after a number tells how it is said."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import ahead, quoted
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.language import Language
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, PER, SCALES, SHORTS = DATA["units"], DATA["per"], DATA["scales"], DATA["shorts"]
BEFORE_NUMBER, BEFORE_NAME = DATA["before_number"], DATA["before_name"]
MONTHS, ORDINALS, PARTS, ENGLISH = DATA["months"], DATA["ordinals"], DATA["parts"], DATA["english"]


def one_of(texts: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(text) for text in sorted(texts, key=len, reverse=True)) + ")"


# Letters and vowel signs of Odia, without its digits.
ODIA = "\u0b00-\u0b65\u0b70-\u0b77"
L = f"A-Za-z{ODIA}"
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
# People write "ଆଲ୍ଲାହାବାଦ୨୯/୧୧" and "୧୦ରୁ୧୨", so an Odia letter may touch a number, but not "A4".
FREE = r"(?<![\dA-Za-z])(?<!\d[.,/:-])"
# No letter and no digit before it.
APART = rf"(?<![{L}\d])"
END = r"(?!\d|[.,/:]\d)"
DASH = " ?[-–—−] ?"
CASE = "(?:ଠାରୁ|ଠାରେ|ରେ|ରୁ|କୁ|ର|ହିଁ)"
LAST = f"(?![{ODIA}])"
# These grow together with the number: "ପାଞ୍ଚଟି", "ଚବିଶରେ". Every other word stands apart: "ତିନି ଜଣ".
ENDING = re.compile(f"(?:ଟିଏ|ଟିକିଆ|ଟି|ଟା|ଙ୍କୁ|ଙ୍କ|ତମ)?(?:{CASE}|ଯାକ)*(?:ଏ|ହିଁ)?{LAST}")

# "କାର୍ଯ୍ୟ l" and "କହିଛନ୍ତି I" end a sentence in broken web text: "l" is a litre only where it touches its number.
UNIT = f"(?:(?<=\\d)l|{one_of(unit for unit in UNITS if unit != 'l')})"
# "5kmରେ" has an ending, and "5gb" is no gram.
UNIT_END = f"(?:(?<![A-Za-z])|(?![A-Za-z\\d]))(?:(?<![{ODIA}])|(?=(?:{CASE})?{LAST}))"
WHOLE_UNIT = UNIT + UNIT_END
SCALE = one_of(SCALES) + f"(?![A-Za-z\\d])(?=(?:{CASE})?{LAST})"
EACH = one_of(PER) + f"(?![{L}\\d])"
PER_EACH = f"(?: ?/ ?(?P<each>{EACH})| per (?P<each2>{EACH}))?"
COINS = {"$": "ଡଲାର", "US$": "ଡଲାର", "€": "ୟୁରୋ", "£": "ପାଉଣ୍ଡ"}
RUPEE = r"(?:₹|[Rr][Ss](?![A-Za-z])\.?|INR|ଟ\.|ଟ:|ଟଃ|ଟଂ\.?)"
SMALL = {"ଟଙ୍କା": "ପଇସା", "ଡଲାର": "ସେଣ୍ଟ", "ୟୁରୋ": "ସେଣ୍ଟ", "ପାଉଣ୍ଡ": "ପେନ୍ସ"}
MONTH = (
    "(?:ଜାନୁ(?:ଆ|ୟା)ର[ିୀ]|ଫେ(?:ବୃ|ବ୍ରୁ|ବ୍ରୃ)(?:ଆ|ୟା)ର[ିୀ]|ମାର୍ଚ୍ଚ?|ଏପ୍ରିଲ୍?|ମଇ|ମେ|ଜୁନ୍?|ଜୁଲାଇ|ଅଗଷ୍ଟ|ସେପ୍?ଟେମ୍[ବଵ]ର"
    "|ଅକ୍ଟୋ[ବଵ]ର|ନଭେମ୍[ବଵ]ର|ଡିସେମ୍[ବଵ]ର)"
)
LATIN_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
LATIN_MONTH = (
    "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
    "|nov(?:ember)?|dec(?:ember)?)"
)
# "ା" and "|" stand for the danda of "୨୮।୫" in broken web text.
DAY_SIGN = "[/.।|ା-]"
FULL_DATE = (
    r"(?P<day>\d{1,2}) ?(?P<sign>[/.।|–-]) ?(?P<month>\d{1,2}) ?(?P=sign) ?(?P<year>\d{4}|\d{2})(?![\d/]|[.-]\d)"
)
HOUR, MINUTE = r"(?:[01]?\d|2[0-4])", r"[0-5]\d"
TA = f"(?: ?ଟା(?=(?:{CASE})?{LAST}))"
HALF_DAY = r"(?: ?([AaPp])\.?[Mm](?![A-Za-z])\.?)"
PART_OF_DAY = "(?:ସକାଳ|ଭୋର|ପାହାନ୍ତା|ପୂର୍ବାହ୍ନ|ଦିନ|ଦ୍ୱିପ୍ରହର|ଖରାବେଳ|ଅପରାହ୍ନ|ଉପରବେଳା|ସଂଧ୍ୟା|ସନ୍ଧ୍ୟା|ରାତି|ରାତ୍ର|ରାତ୍ରି|ମଧ୍ୟରାତ୍ରି|ମଧ୍ୟାହ୍ନ)"
NEAR_PART_OF_DAY = re.compile(PART_OF_DAY + r"[^\d.!?।\n]{0,6}$")
TIME_BEFORE = re.compile(
    rf"(?:{PART_OF_DAY}|(?<![{L}])(?:ଘ\.?|ସମୟ)) ?:? ?$|(?!ଦିନ){PART_OF_DAY}(?:ରେ|େ)? (?:ପ୍ରାୟ|ଠିକ୍?|ଆନୁମାନିକ) $"
)
TIME_AFTER = re.compile(
    f"(?: ?ମି(?:ନିଟ୍?|\\.|{LAST}))?(?: ?(?:ରେ|ରୁ|ବେଳେ|ସମୟରେ) [^.।!?\\d]{{0,25}}"
    "(?:ଛାଡ଼|ଆରମ୍ଭ|ଆସ|ପହଞ୍ଚ|ଯିବ|ଖୋଲ|ବନ୍ଦ ହୁଏ|ଶୁଭାରମ୍ଭ|ଅନୁଷ୍ଠିତ|ବାହାର|ହେବ)| ?ସମୟରେ)"
)
SPORT = re.compile("ଗୋଲ|ଜିତ|ହରାଇ|ହାରି|ବିଜୟ|ପରାସ୍ତ|ବ୍ୟବଧାନ|ସିରିଜ|ସ୍କୋର|ଡ୍ର(?![\u0b00-\u0b65])|ଅଗ୍ରଣୀ|ସେଟ|ଆଗୁଆ|score")
SCORED = re.compile(f"(?:{CASE})? ?(?:ଗୋଲ|ସେଟ|ବ୍ୟବଧାନ)|{CASE} [^.।!?]{{0,25}}(?:ଜିତ|ହରାଇ|ବିଜୟ|ପରାସ୍ତ|ହାରି|ଆଗୁଆ|ଅଗ୍ରଣୀ)")
CRICKET = re.compile("ସ୍କୋର|ରନ|ଓଭର|ୱିକେଟ|ଇନିଂସ|ବ୍ୟାଟିଂ|ମ୍ୟାଚ|ଟିମ|ଭାରତ|ପାକିସ୍ତାନ|ଅଷ୍ଟ୍ରେଲିଆ|ଓଡ଼ିଶା|score")
# After these a long number is said digit by digit, after the second kind only from five digits on.
CODE = re.compile(
    r"(?i)(?:\b(?:otp|pin|code|password|pnr|ifsc)\b|ଓଟିପି|ପିନ୍?(?![\u0b00-\u0b65])|କୋଡ୍?|ପାସୱାର୍ଡ|ପିଏନଆର)"
    r"(?:(?!ଟଙ୍କା|₹)[^\d.!?।\n]){0,28}$"
)
LONG_CODE = re.compile(
    r"(?i)(?:\b(?:id|a/c|account)\b|ଆକାଉଣ୍ଟ|ଖାତା|ଆଧାର|ରୋଲ|ଟ୍ରେନ|ଗାଡ଼ି ନମ୍ବର|ଗାଡ଼ି ନଂ|ଅର୍ଡର|କନଜ୍ୟୁମର|ରେଜିଷ୍ଟ୍ରେସନ|ଫୋନ|ଫୋ[.:]|ମୋବାଇଲ|ଯୋଗାଯୋଗ"
    r"|(?:ମିଟିଂ|ଟିକେଟ୍?|ଅଭିଯୋଗ|ଟ୍ରାକିଂ|କାର୍ଡ୍?|ରେଫରେନ୍ସ|meeting|ticket|order|card|tracking|reference|transaction)"
    r" ?(?:ନମ୍ବର|ନଂ|ଆଇଡି|no\b|number|#))"
    r"(?:(?!ଟଙ୍କା|₹)[^\d.!?।\n]){0,28}$"
)
# Numbers after these are names, so a comma stands between two of them: "ପ୍ଲଟ ନଂ. ୫୪୭,୫୪୫".
NAMED = re.compile(r"(?:ନମ୍ବର|ନଂ|ପ୍ଲଟ୍?|[Pp]lot|\bNos?)[.: -]*$")
COUNTED = re.compile(f" ?(?:ଜଣ|ଲୋକ|ଟି|ଟଙ୍କା|/-|ଡୋଜ|ମତ|ଭୋଟ|ଖଣ୍ଡ|{SCALE}|{WHOLE_UNIT})")
HELPLINE = re.compile(
    r"(?:ଜରୁରୀ(?:କାଳୀନ)? ନମ୍ବର|ହେଲ୍ପ୍? ?ଲାଇନ|ଡାଏଲ|ଟୋଲ୍? ?-?ଫ୍ରି|[Tt]oll[ -]?[Ff]ree|[Hh]elpline|[Dd]ial)[^\d.!?।\n]{0,14}$"
)
HELPLINE_AFTER = re.compile(r" ?(?:ଆମ୍[ବୱ]ୁଲ|ହେଲ୍ପ|ଡାଏଲ|ନମ୍ବରକୁ|(?:କୁ|ରେ) (?:ଫୋନ|କଲ|ଡାଏଲ|call))")
FLIGHT = re.compile("ବିମାନ|ଫ୍ଲାଇଟ|[Ff]light")
MONEY_BEFORE = re.compile(r"(?:₹|[Rr]s\.?|ଟ\.|\$|ନମ୍ବର|ନଂ\.?) ?$")
YEAR_BEFORE = re.compile(f"{MONTH},? ?$|(?:ସନ|ଖ୍ରୀଷ୍ଟାବ୍ଦ|ମସିହା) $")
YEAR_AFTER = re.compile(" ?(?:ମସିହା|ଦଶକ|ସାଲ|ଖ୍ରୀଷ୍ଟାବ୍ଦ|ଶକାବ୍ଦ)")
NO_YEAR_AFTER = re.compile(f" ?(?:ଟଙ୍କା|/|ଜଣ|ଟି|ଟା|ଲୋକ|ଥର|ଗ୍ରାମ|କିଲୋ|ମିଟର|ଫୁଟ|ସଂଖ୍ୟକ|ହେକ୍ଟର|ଏକର|କୁଇଣ୍ଟାଲ|ପରିବାର|{SCALE}|{WHOLE_UNIT})")
ADDRESS = re.compile(r"(?:ନମ୍ବର|ନଂ\.?|ପ୍ଲଟ୍?|ଘର|ଖାତା|କ୍ୱାର୍ଟର|ଫ୍ଲାଟ|ରୁମ|[Pp]lot)[ :-]*$")
MEASURE = re.compile(f" ?(?:କପ|ଚାମଚ|ଗ୍ଲାସ|ଗିଲାସ|କିଲୋ|କେଜି|ଲିଟର|ଏକର|ଇଞ୍ଚ|ଭାଗ|ଅଂଶ|ଘଣ୍ଟା|ବହୁମତ|ଗୁଣ୍ଠ|ପରିମାଣ|cup|tsp|tbsp|{WHOLE_UNIT})")
# "୨ୟଥର": what people write onto an ordinal without a space.
RANKED = "(?:ଥର|ଶ୍ରେଣୀ|ବର୍ଷ|ମହଲା|ସ୍ଥାନ|ପର୍ଯ୍ୟାୟ|ଲହର|ଶତାବ୍ଦୀ|ସେମିଷ୍ଟାର)"
MARKS = {5, 10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 100, 150, 200, 300, 400, 500, 600, 700, 720, 1000}
MINUTES_BEFORE = re.compile("(?:ଘଣ୍ଟା|ଟା) $")
MINUTES_AFTER = re.compile(" ?(?:ପରେ|ଆଗରୁ|ପୂର୍ବରୁ|ମଧ୍ୟରେ|ଅପେକ୍ଷା|ଲାଗିବ|ବିଳମ୍ବ|ଧରି)")
KING = re.compile("(?:Henry|Elizabeth|Louis|Charles|George|William|ହେନେରୀ|ଏଲିଜାବେଥ|ଲୁଇ|ଚାର୍ଲ୍ସ|ଜର୍ଜ|ୱିଲିୟମ) $")
NUMBERED = re.compile(
    "(?i)(?:ଅଧ୍ୟାୟ|ଭାଗ|ଖଣ୍ଡ|ଶ୍ରେଣୀ|ଫେଜ୍?|ପେପର|କ୍ଲାସ୍?|ଗ୍ରୁପ୍?|ୟୁନିଟ୍?|ଟାଇପ୍?|ଅନୁସୂଚୀ|ଲେଭେଲ|war|class|part|phase|type|unit|paper"
    "|group|chapter|level|sem)[ -]$"
)
# "+୨" and "+୩" are the classes after the tenth.
STUDIES = "(?:ପାସ|ଫଳ|ପରୀକ୍ଷା|ଛାତ୍ର|କଲେଜ|ବିଜ୍ଞାନ|କଳା|ବାଣିଜ୍ୟ|ପଢ଼|ଆଡମିସନ|ନାମଲେଖା|ପ୍ରଥମ|ଦ୍ୱିତୀୟ|ଶେଷ|ରେ)"
HALVES = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = dict.fromkeys("-–−", "ବିଯୁକ୍ତ") | dict.fromkeys("xX×*", "ଗୁଣନ") | dict.fromkeys("÷/", "ହରଣ")
SUMS |= {"+": "ଯୁକ୍ତ", "=": "ସମାନ"}

# Patterns too long for the list of steps.
VEHICLE = (
    rf"{APART}([A-Z]{{2}}|ଓ ?ଡି|ଓଆର)[- ]?(\d{{1,2}})[- ]?"
    rf"([A-Z]{{1,3}}|[{ODIA}]{{1,6}})[- ]?(\d{{3,4}})(?!\d)"
)
PHONE = (
    r"(?<![\dA-Za-z.,])(?<!\d-)(?P<code>\+?91[ +-]*|\+\d{1,3}[ -]?)?(?P<body>[6-9]\d{9}|[6-9]\d{4}[ -]\d{5}"
    r"|[6-9]\d{2,3}[ -]\d{3}[ -]\d{3,4}|0[6-9]\d{9}|0\d{2,4}[ -]\d{6,8}|1[89]00(?:[ -]?\d{2,4}){2,3})"
    r"(?!\d|[.,-]\d| ?(?:ଟଙ୍କା|କୋଟି|%))"
)
LATIN_DATE = (
    rf"(?i)(?<![A-Za-z\d.,/:])(?:(\d{{1,2}})(?:st|nd|rd|th)?[ -]?)?"
    rf"(?<![A-Za-z])({LATIN_MONTH})\.?(?![A-Za-z])"
    r"(?:[ -]?(\d{4}|\d{1,2}(?!\d))(?:st|nd|rd|th)?(?:, ?(\d{4}))?)?(?![:.,]?\d)"
)
# "ୱ" is typed in three ways.
BOOK = re.sub("[ୱଵ]", "[ୱଵବ]", one_of(DATA["verses"]))
VERSE = (
    rf"(?P<book>{BOOK}) ?(?P<chapter>\d{{1,3}}):(?P<verse>\d{{1,3}})"
    rf"(?:[-–](?P<last>\d{{1,3}}))?(?!\d|:\d)"
)
ORDINAL = (
    rf"{FREE}(\d{{1,3}})(?:-?(ମ|ୟ|ତୀୟ|ୀୟ|ର୍ଥ|ଥ(?![\u0b00-\u0b65])|ଷ୍ଠ|ଶ|ଶତମ)| ?-?(ତମ))"
    rf"(?=(?:{CASE}|{CASE}ଏ)?(?![{ODIA}\d])|{RANKED})"
)
MONEY = (
    rf"{APART}(?P<coin>US\$|[$€£]|{RUPEE}) ?(?P<low>{NUM})(?:{DASH}(?:₹|\$)? ?(?P<high>{NUM}))?"
    rf"(?: ?(?P<scale>{SCALE}))?(?: ?/[-=])?(?: ?ଟଙ୍କା)?{PER_EACH}(?!\d)"
)
MONEY_AFTER = (
    rf"{FREE}(?P<low>{NUM})(?:{DASH}(?P<high>{NUM}))?(?: ?(?P<scale>{SCALE}))? ?"
    rf"(?:(?P<coin>/[-=]|ଟଙ୍କା|ଟ\.|[Rr][Ss](?![A-Za-z])\.?|INR|₹|ଡଲାର|\$|€)(?:/[-=])?)"
    rf"(?: ?ଟଙ୍କା)?{PER_EACH}"
)
SCALED = (
    rf"{FREE}({NUM})(?:{DASH}({NUM}))? ?"
    rf"(k|K|L|lakhs?|Lakhs?|lacs?|cr|Cr|[Cc]rores?|କୋ\.|[Mm]illion|mn|[Bb]illion|bn)"
    rf"(?![{L}\d])"
)
MEASURED = (
    rf"(?:(?<![\d{L})])(?P<minus>[-−–]))?(?<![\dA-Za-z.,])(?<!\d/)(?P<low>{NUM})(?:{DASH}(?P<high>{NUM}))? ?"
    rf"(?P<unit>{WHOLE_UNIT})(?: ?/ ?(?P<each>{EACH}))?"
)


def after(found: re.Match[str], length: int = 60) -> str:
    return found.string[found.end() : found.end() + length]


def before(found: re.Match[str]) -> str:
    return ahead(found.string, found.start())


def value(digits: str) -> float:
    return float(digits.replace(",", ""))


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:ସକାଳ|ଦ୍ୱିପ୍ରହର|ଅପରାହ୍ନ|ସନ୍ଧ୍ୟା|ରାତି)[^\\s\\d]*"
TO_WORD, HOURLY = "ରୁ|ଠାରୁ", "ବସ୍?|ଟ୍ରେନ୍?|ବିମାନ"
WEEKDAYS = "ସୋମ|ମଙ୍ଗଳ|ବୁଧ|ଗୁରୁ|ଶୁକ୍ର|ଶନି|ରବି"
MONTH_SHORTS = {
    "ଜାନୁ": "ଜାନୁଆରୀ",
    "ଫେବୃ": "ଫେବୃଆରୀ",
    "ଏପ୍ରି": "ଏପ୍ରିଲ",
    "ଅଗ": "ଅଗଷ୍ଟ",
    "ସେପ୍ଟେ": "ସେପ୍ଟେମ୍ବର",
    "ଅକ୍ଟୋ": "ଅକ୍ଟୋବର",
    "ନଭେ": "ନଭେମ୍ବର",
    "ଡିସେ": "ଡିସେମ୍ବର",
}


class Rules(Steps):
    signs: ClassVar[dict[int, str]] = {0x0B66 + n: str(n) for n in range(10)}

    def __init__(self, language: Language) -> None:
        super().__init__(language)
        # Odia texts have other words for these numbers than Unicode: "ଚବିଶ", not "ଚଉବିଶ".
        self._own = {super(Rules, self).count(int(number)): word for number, word in DATA["numbers"].items()}

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        return " ".join(self._own.get(word, word) for word in super().count(number, table).split(" "))

    def prepare(self, text: str) -> str:
        # "ଡ଼" and "ଢ଼" are typed as one sign or as two.
        text = text.replace("\u0b5c", "\u0b21\u0b3c").replace("\u0b5d", "\u0b22\u0b3c")
        text = re.sub("(?<! ) +(ଓ|ଆଣ୍ଡ) +", r" \1 ", super().prepare(text))
        return self.known_forms(re.sub(r"(?<=\d)[\u200b-\u200d\ufeff]+", "", text))

    def known_forms(self, text: str) -> str:
        """Forms that the steps do not know, written as others that they know."""
        forms = [
            # A day that starts with its year, as in "2013.7.11" and in time stamps
            (
                (
                    r"(?<![\w.,/=-])(?<![A-Za-z] )((?:19|20)\d\d)\.(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01])"
                    r"(?![\d/]|[.-]\d)"
                ),
                lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}",
            ),
            (r"(?<=:\d\d\.\d{3})Z(?=\d)", " "),
            (r"(?<=[+-]\d:\d\d)(?=\d{4}-\d\d-\d\dT)", " "),
            (r"(?<=\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d?:?\d\d)?(?![\d:])", r" \1"),
            # "$ 49,99" and "2,85, 416"
            (r"(?<=[$€£])( ?\d{1,3}),(\d\d)(?![\d,]|\.\d)", r"\1.\2"),
            (r"(?<![\d,.])(\d{1,2}(?:,\d\d)+), (\d{3})(?![\d,]|\.\d)", r"\1,\2"),
            # A quarter to one at night
            (r"(?<![\d:.,/-])00:([0-5]\d)(?![\d:])", r"12:\1"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:ଫୁଟ|ମି|ସେ|ଇଞ୍ଚ)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:ଫୁଟ|ମି|ସେ|ଇଞ୍ଚ|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 ବାଇ ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!ଫୁଟ|ମି|ସେ|ଇଞ୍ଚ|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0b00-\u0b7f]{2,}\.?(?: [\u0b00-\u0b7f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:ଟ)\.?)? ?\d)"
                ),
                r"\1 ଗୁଣନ ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹|(?:ଟ)\.? ?\d)|(?<=[\u0b00-\u0b7f]) ?= ?(?=(?:₹|(?:ଟ)\.?)? ?\d)", " ସମାନ "),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 ମିଟର"),
            (r"(?i)(?<=news) ?18(?![\w%]|[.,:/]\d)", " ଏଇଟିନ"),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 ଫୁଟ"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{ENGLISH[int(m[1])]} ଏକ୍ସ"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ଇଞ୍ଚ"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"ଏକ୍ସ {ENGLISH[int(m[1])]}"),
            # A postcode at the end of a place
            (
                (
                    r"(?<=[\u0b00-\u0b7f]{3})(,? ?(?:[-–] ?)?)(?<![\u0b00-\u0b7f])(7[5-7]\d) ?(\d{3})(?<!000)"
                    r"(?=\s*(?:[,.;)।|\n]|$))(?![,.]\d)"
                ),
                lambda m: f"{',' * (',' in m[1])} {self.digits(m[2] + m[3])}",
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {ENGLISH[int(m[2])]}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {ENGLISH[int(m[1])]} N {ENGLISH[int(m[2])]}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:ଘଣ୍ଟା))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (rf"(?<![\w.,:/-])(\d{{1,2}}\.[1-9])0(?= ?(?:{TO_WORD}) [\d.]+ ?(?:ଲକ୍ଷ|କୋଟି))", r"\1"),
            # Days without a year
            (r"((?:ତାରିଖ)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)", r"\1/\2"),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?ତାରିଖ)", r"\1/\2"),
            # Hours with a dot
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}})\.([0-5]\d)"
                    rf"(?= ?(?:{TO_WORD}|[-–]) ?\d{{1,2}}[.:][0-5]\d(?![\d%]))"
                ),
                r"\1:\2",
            ),
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:ଟା))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|ପ୍ରତିଶତ|କି|ଲକ୍ଷ|କୋଟି|ଟଙ୍କା|ଡିଗ୍ରୀ|ମି[.ଟଲ]|ସେ))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:ର))? (?:{HOURLY}))", r"\1:\2"),
            (
                r"(ପ୍ରାୟ|ଠିକ୍?|ସମୟ) (1[0-2]|[1-9])\.([0-5]\d) ?(?=ରେ(?![\u0b00-\u0b7f]))",
                r"\1 \2:\3",
            ),
            # Short names of months and weekdays
            (
                rf"(?<![\u0b00-\u0b7f.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0b00-\u0b7f])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0b00-\u0b7f])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1ବାର", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
            (r"(?<=\d) ?(?:KMPH|[Kk]mph)(?!\w)", " km/h"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        ending = ENDING.match(text, at)
        return bool(ending and ending.end() > at)

    def steps(self) -> list[Step]:
        day = rf"(?P<day>\d{{1,2}}){DAY_SIGN}(?P<month>\d{{1,2}})(?!\d|[/.।|-]\d)"
        # A space beside the sign, as in "ବଲାଙ୍ଗୀର, ୨୪/ ୧୦:" or "ବ୍ରାସିଲିୟା,୧୪ ।୩:".
        loose = r"(?P<day>\d{1,2})(?: [/|] ?| ।|[/।|] )(?P<month>\d{1,2})(?!\d|[/.।|-]\d)(?= ?[:(])"
        clock = rf"({HOUR})(?:[:.]({MINUTE}))?"
        return [
            (r"(?<![\w.-])(?:[A-Za-z\d-]+\.)+(?:com|in|org|net|gov|edu|co|io)(?![A-Za-z\d])(?:/[!-~]*)?", self.kept),
            (rf"(?<![\w&{ODIA}])[@#](?=\w*[^\W\d])[\w{ODIA}]+", self.kept),
            # Short forms.
            (rf"(?<![\w{ODIA}.@#/]){one_of(BEFORE_NUMBER)} ?[.:–-]? ?(?=\+?\d)", self.before_number),
            (rf"(?<![\w{ODIA}.@#/]){one_of(BEFORE_NAME)} ?(?=[A-Z{ODIA}])", self.before_name),
            (
                rf"(?<![\w{ODIA}.@#/])({one_of(SHORTS)})(?![A-Za-z\d])(?:(?<=[.:])|(?=[^{ODIA}]|{CASE}{LAST}|$))",
                self.short,
            ),
            (rf"(?<=\d)ନଂ[.:]?(?![{L}\d])", lambda _: "ନମ୍ବର"),
            (rf"{APART}ଜି[:/] ?(?=[{ODIA}]{{2}})", lambda _: "ଜିଲ୍ଲା "),
            (rf"{APART}ଘ(?:\. ?| )(?={HOUR}(?:[:.]{MINUTE}|{TA}))", lambda _: ""),
            # Names with a number in them.
            (rf"{FREE}10 ?\+ ?2(?![\d.,=]| =)", lambda _: "ଟେନ ପ୍ଲସ ଟୁ"),
            (rf"{FREE}24 ?[xX×*/] ?7{END}", lambda _: f"{self.count(24)} ଘଣ୍ଟା ସାତ ଦିନ"),
            (rf"(?<![\d{L})+²³])(?<![\d{L})] )\+ ?([23])(?![\d.,%]|ଟ)(?! ?[=+])", self.plus_two),
            (rf"(?<![\d{L})+])\+ ?([23])(?= ?{STUDIES})", self.plus_two),
            (rf"{APART}(?:T|ଟି)[ -]?20(?!\d)", lambda _: "ଟି ଟ୍ୱେଣ୍ଟି"),
            (rf"{APART}(?:G|ଜି)[ -]?20(?!\d)", lambda _: "ଜି ଟ୍ୱେଣ୍ଟି"),
            (rf"{FREE}5-ଟି{LAST}", lambda _: "ଫାଇଭ ଟି"),
            (rf"{FREE}([2-6]) ?-?(?:G|g(?= )|ଜି)(?![{L}\d.])", lambda m: f"{ENGLISH[int(m[1])]} ଜି"),
            (rf"{FREE}([23])-?D(?![A-Za-z\d])", lambda m: f"{ENGLISH[int(m[1])]} ଡି"),
            (rf"(?<![\d{L}-])([A-Z]-?|[A-Z]{{2,3}})([1-9]|1\d|20)(?![\d.,/%:A-Za-z]\d?|-\d)", self.letter_number),
            (r"(?<![A-Za-z\d])HbA1[Cc](?![A-Za-z\d])", lambda _: "ଏଚବିଏ ୱାନ ସି"),
            (r"(?:(?<=ବୋଇଂ)|(?<=ଏୟାରବସ)|(?<=Boeing)|(?<=Airbus))[ -]?([1-9]\d\d)(?!\d|[.,]\d)", self.aircraft),
            # Vehicles, telephones and codes.
            (rf"{APART}\*(\d{{2,}}(?:\*\d+)*)#", lambda m: f"ଷ୍ଟାର {self.dialled(m[1])} ହାସ"),
            (
                VEHICLE,
                lambda m: f"{m[1]} {self.digits(m[2])} {m[3]} {self.digits(m[4])}",
            ),
            (
                PHONE,
                self.phone,
            ),
            (r"(?<!\d)\((0\d{2,4})\)[ -]?(\d{6,8})(?!\d)", lambda m: f"{self.digits(m[1])}, {self.digits(m[2])}"),
            (r"(?<![\w.,])\+(?P<code>\d{1,3})[ -]?(?P<body>\d[\d -]{6,12}\d)(?!\d)", self.phone),
            (rf"(?<=[{L}])(?: ?[-–] ?)(7[5-7]\d{{4}})(?![\d,.]\d?)", lambda m: f" {self.digits(m[1])}"),
            (rf"(?<=[{L}])(?:, ?| )(7[5-7]\d{{4}})(?=\s*(?:[|।,.;)\n]|$))(?![,.]\d)", self.postal),
            (r"(?<![\d.,/])\d{3,4}(?!\d|[.,/-]\d)", self.helpline),
            (rf"{FREE}(\d[A-Z{ODIA}]|[A-Z]{{2}})[ -]?(\d{{3,4}})(?!\d)", self.flight),
            (r"(?<![\d.,/-])(?!\d{1,4}-\d\d?-\d)\d{2,}(?:-\d{2,})+(?![\d/-]|[.,]\d)", self.split_code),
            (r"(?<![\d.,/])\d{1,4}(?:,\d{1,4})+(?![\d/-]|[.,]\d)", self.named),
            (r"(?<![\d.,/])\d{3,}(?:[ -]\d{4}){0,3}(?![\d/]|[.,]\d)", self.code),
            # Dates.
            (rf"{APART}ତା(?:ରିଖ)?[ .:]*{FULL_DATE} ?ରିଖ", self.date_of),
            (
                rf"{APART}ତା[ .:]*{day} ?ରିଖ",
                lambda m: (said := self.date(m["day"], m["month"])) and f"{said} ତାରିଖ",
            ),
            (rf"{APART}ତା[ .:]*(\d{{1,2}})(?:{DASH}(\d{{1,2}}))? ?ରିଖ", self.day_of),
            (rf"{APART}ତା(?:[.:-] ?(?=\d)|(?=\d)| (?={day}))", lambda _: "ତାରିଖ "),
            (rf"{FREE}{FULL_DATE}", lambda m: self.date(m["day"], m["month"], m["year"])),
            (
                r"(?<![\d/.-])([12]\d{3})([/-])(\d{1,2})\2(\d{1,2})(?!\d)",
                lambda m: self.date(m[4], m[3], m[1]) if int(m[3]) <= 12 else None,
            ),
            (rf"(?<!\d)(?<!\d[.,/:-]){day}", self.dateline),
            (rf"(?<!\d)(?<!\d[.,/:-]){loose}", self.dateline),
            (rf"{APART}({MONTH}) ?[- ] ?(\d{{1,2}})(?:, ?| ?- ?)([12]\d{{3}})(?!\d)", self.month_first),
            (
                LATIN_DATE,
                self.latin_month,
            ),
            (rf"{FREE}([12]\d{{3}})(?:{DASH}|/)(\d{{4}}|\d\d)(?![\d/]|[.,-]\d)", self.years),
            (rf"{FREE}1[1-9]\d\d(?![\d/-]|[.,]\d)", self.one_year),
            (
                r"(?<![\d.,])\d+(?:\.\d+){2,}(?!\d)",
                lambda m: " ଡଟ ".join(self.number(part) for part in m[0].split(".")),
            ),
            # Times.
            (
                VERSE,
                self.verse,
            ),
            # No hour is above 24, so "29:25-28" is a verse with any book.
            (
                rf"{FREE}(?P<chapter>2[5-9]|[3-9]\d|1\d\d):(?P<verse>\d{{1,3}})[-–](?P<last>\d{{1,3}})(?!\d|:\d)",
                self.verse,
            ),
            (rf"{FREE}{clock}{HALF_DAY}?{DASH}({PART_OF_DAY} )?{clock}{HALF_DAY}", self.half_day_range),
            (rf"{FREE}({HOUR})[:.]({MINUTE}) ?ଘଟିକା", self.formal_time),
            (
                rf"{FREE}({HOUR}):({MINUTE}){TA}?{DASH}({PART_OF_DAY} )?({HOUR}):({MINUTE}){TA}?(?![:\d])",
                self.clock_range,
            ),
            (
                rf"{FREE}({HOUR})\.({MINUTE}){TA}?(?:{DASH}|ରୁ )({PART_OF_DAY} )?({HOUR})\.({MINUTE}){TA}",
                self.clock_range,
            ),
            (rf"{FREE}({HOUR}){TA}?{DASH}({PART_OF_DAY} )?({HOUR}){TA}", self.hour_range),
            (rf"{FREE}({HOUR}){TA}?{DASH}({PART_OF_DAY} )?({HOUR}):({MINUTE}){TA}?(?![:\d])", self.hour_range),
            (rf"{FREE}({HOUR}){TA}?{DASH}({HOUR})\.({MINUTE})(?![.\d])", self.dotted_range),
            (rf"{FREE}({HOUR}):({MINUTE}){TA}?{DASH}({HOUR}){TA}?(?![:.,]?\d)", self.range_to_hour),
            (
                rf"{FREE}({HOUR}):({MINUTE})(?::({MINUTE}))?{HALF_DAY}?{TA}?(?: ?ମି(?:ନିଟ୍?|\.|{LAST}))?(?!\d|:\d)",
                self.colon_time,
            ),
            (
                rf"{FREE}({HOUR})(?:\.({MINUTE}))?{HALF_DAY}",
                lambda m: self.half_day(m, m[1], m[3]) + self.clock(m[1], m[2]),
            ),
            (rf"{FREE}({HOUR})\.({MINUTE}){TA}", lambda m: self.clock(m[1], m[2])),
            (rf"{FREE}({HOUR})\.({MINUTE})(?: ?ମି(?:ନିଟ୍?|\.|{LAST}))?(?!\d|[.,]\d)", self.dotted_time),
            (rf"{FREE}(\d+):(\d+)(?!\d|:\d)", self.ratio),
            (rf"{FREE}1 ?ଟା(?![{ODIA}])(?! ?ଟଙ୍କା)|{FREE}1 ?ଟା(?={CASE}{LAST})", lambda _: "ଗୋଟାଏ"),
            (rf"{FREE}1 ?ଟିଏ?{LAST}", lambda _: "ଗୋଟିଏ"),
            (rf"{FREE}1 ?ଟି(?={CASE}{LAST})", lambda _: "ଗୋଟି"),
            (rf"{FREE}1 ?ଜଣ{LAST}", lambda _: "ଜଣେ"),
            (rf"{FREE}1 ?(ଜଣ[{ODIA}]+)", lambda m: m[1]),
            # Numbers in a row.
            (
                ORDINAL,
                self.ordinal_of,
            ),
            (rf"{FREE}(\d{{1,3}})(?:st|nd|rd|th|TH|ST|ND|RD)(?![A-Za-z])", lambda m: self.ordinal(int(m[1]))),
            (rf"(?<![\w{ODIA}.&/])[IVX]+(?![\w{ODIA}&/]|[.-][A-Za-z])", self.roman_number),
            # Money.
            (rf"{FREE}({NUM}) ?({SCALE}){DASH}(?:₹|\$)? ?({NUM}) ?\2(?![{L}\d])", self.same_scale),
            (
                MONEY,
                self.money,
            ),
            (
                MONEY_AFTER,
                self.money,
            ),
            (
                SCALED,
                self.scaled,
            ),
            # Sums, sizes and slashes.
            (
                rf"{FREE}{NUM}(?: ?[+\-–−xX×*÷/] ?{NUM})+ ?=(?: ?-?{NUM})?|{FREE}{NUM}(?: ?[+÷] ?{NUM})+",
                lambda m: " ".join(SUMS.get(part) or self.number(part) for part in re.findall(rf"{NUM}|[^\d\s]", m[0])),
            ),
            (
                rf"{FREE}({NUM}) ?[xX×*] ?({NUM})(?: ?[xX×*] ?({NUM}))?",
                lambda m: " ବାଇ ".join(self.number(size) for size in m.groups() if size),
            ),
            (
                r"(?<![\d.,/])(\d) ?['’′] ?(\d{1,2}) ?(?:[\"”″]|'')",
                lambda m: f"{self.number(m[1])} ଫୁଟ {self.number(m[2])} ଇଞ୍ଚ",
            ),
            (rf"{FREE}({NUM}) ?[\"”″](?![{L}])", self.inch),
            (r"(?<![\d.,/])(?:(\d{1,2}) ?)?([½¼¾⅓⅔])", lambda m: self.share(int(m[1] or 0), *HALVES[m[2]])),
            (rf"{FREE}(\d{{1,2}}) (1/2|1/4|3/4){END}", lambda m: self.share(int(m[1]), int(m[2][0]), int(m[2][2]))),
            (
                rf"{FREE}(\d\.\d|\d(?=/(?:5|10) ?(?:ଷ୍ଟାର|star|ରେଟିଂ)))/(5|10)(?!\d)",
                lambda m: f"{self.number(m[2])}ରୁ {self.number(m[1])}",
            ),
            (rf"{FREE}(\d{{5}})/(\d{{2}}|\d{{5}})(?!\d)", lambda m: f"{self.digits(m[1])} ବାଇ {self.digits(m[2])}"),
            (rf"{FREE}(\d+)/(\d+)((?:/\d+)*)(?!\d)(?P<part> ?(?:ଅଂଶ|ଭାଗ){LAST})?", self.slash),
            # Units.
            (rf"(?<![<>])([<>≤≥]) ?({NUM})(?: ?({WHOLE_UNIT}))?(?![<>])", self.compared),
            (
                rf"{FREE}({NUM})(?:{DASH}({NUM}))? ?/ ?({EACH})",
                lambda m: f"{PER[m[3]]} ପ୍ରତି {self.pair(m[1], m[2], near=False)}",
            ),
            (rf"{FREE}({NUM}) ?({WHOLE_UNIT}){DASH}({NUM}) ?({WHOLE_UNIT})", self.unit_range),
            (
                MEASURED,
                self.unit,
            ),
            (rf"(?<![\d{L})])[-−](?={NUM} ?ଡିଗ୍ର[ିୀ])", lambda _: "ମାଇନସ "),
            # Scores and ranges.
            (rf"{FREE}(\d{{1,2}})[-–](\d{{1,2}})(?!\d|[-/.,]\d)", self.score),
            (rf"{FREE}({NUM}){DASH}({NUM})(?!\d|[-/]\d)", self.span),
            # Signs and what is left.
            (
                rf"{FREE}({NUM}) ?\+(?!\d)",
                lambda m: self.number(m[1]) + ("ରୁ ଅଧିକ" if value(m[1]) >= 50 else " ପ୍ଲସ"),
            ),
            (r"(?:(?<=ହଜାର)|(?<=ଲକ୍ଷ)|(?<=କୋଟି)|(?<=ଟଙ୍କା)) ?\+(?!\d)", lambda _: "ରୁ ଅଧିକ"),
            (rf"(?<=[{L}])(?:[-–]| -)(?=\d)|(?<=\d)[-–](?=[{L}])", lambda _: " "),
            (r"(?<=\d) ?= ?(?=[A-Za-z\d])|(?<=[A-Za-z]) ?= ?(?=\d)", lambda _: " ସମାନ "),
            (rf"(?P<number>{NUM})(?: (?=(?:ଟି|ଟା)(?:{CASE})?{LAST}))?", lambda m: self.number(m["number"])),
            (
                rf"(?:(?<=\d)|(?<=\d )|(?<=[½¼¾⅓⅔])|(?<=[½¼¾⅓⅔] )){WHOLE_UNIT}",
                lambda m: UNITS[m[0]] if UNITS[m[0]] != "/" else None,
            ),
            (
                rf"(?<![{L}\d/])(?:km|kg|କି\.ମି\.?|କିମି|କି\.ଗ୍ରା\.?|sq ?ft|ସେ\.ମି\.?|hrs|mins){UNIT_END}|%",
                lambda m: UNITS[m[0]],
            ),
            (r"₹", lambda _: "ଟଙ୍କା"),
        ]

    # Numbers.

    def number(self, digits: str) -> str:
        whole, _, decimals = digits.replace(",", "").partition(".")
        is_code = (len(whole) > 2 and whole[0] == "0") or len(whole) > 15
        said = self.digits(whole) if is_code else self.whole(int(whole))
        return f"{said} ଦଶମିକ {self.digits(decimals)}" if decimals else said

    def whole(self, number: int) -> str:
        # Unicode has "ଅରବ" for a thousand million, but people count on in crores: "ଶହେ କୋଟି".
        crores, rest = divmod(number, 10**7)
        if crores < 100:
            return self.count(number)
        return f"{self.whole(crores)} କୋଟି" + (f" {self.count(rest)}" if rest else "")

    def digits(self, text: str, group: int = 0) -> str:
        text = re.sub(r"\D", "", text)
        parts = [text[at : at + group] for at in range(0, len(text), group)] if group else [text]
        return ", ".join(" ".join(self.count(int(digit)) for digit in part) for part in parts)

    def year(self, number: int) -> str:
        if not 1100 <= number < 2000:
            return self.whole(number)
        return f"{self.count(number // 100)} ଶହ" + (f" {self.count(number % 100)}" if number % 100 else "")

    def ordinal(self, number: int) -> str:
        if 0 < number <= len(ORDINALS):
            return ORDINALS[number - 1]
        return "ଶତତମ" if number == 100 else f"{self.whole(number)}ତମ"

    def pair(self, low: str, high: str | None, *, near: bool = True) -> str:
        """A number or a range: "ଦଶରୁ ପନ୍ଦର", but "ଦୁଇ ତିନି ଦିନ" for two neighbours that count something."""
        if not high:
            return self.number(low)
        if value(low) >= value(high) or (near and value(high) == value(low) + 1 and value(high) <= 10):
            return f"{self.number(low)} {self.number(high)}"
        return f"{self.number(low)}ରୁ {self.number(high)}"

    def share(self, whole: int, part: int, of: int) -> str:
        if (part, of) == (1, 2):
            return {0: "ଅଧା", 1: "ଦେଢ଼", 2: "ଅଢ଼େଇ"}.get(whole) or f"ସାଢ଼େ {self.count(whole)}"
        if whole and (part, of) == (1, 4):
            return f"ସୱା {self.count(whole)}"
        if whole and (part, of) == (3, 4):
            return f"ପୌଣେ {self.count(whole + 1)}"
        return (f"{self.count(whole)} ପୂର୍ଣ୍ଣ " if whole else "") + f"{self.count(part)} {PARTS[of - 2]}"

    # Short forms and names.

    def kept(self, found: re.Match[str]) -> Said:
        return found[0]

    def before_number(self, found: re.Match[str]) -> Said:
        short = re.match(one_of(BEFORE_NUMBER), found[0])[0]
        return f"{BEFORE_NUMBER[short]} "

    def before_name(self, found: re.Match[str]) -> Said:
        return f"{BEFORE_NAME[found[0].rstrip()]} "

    def short(self, found: re.Match[str]) -> Said:
        return SHORTS[found[1]]

    def plus_two(self, found: re.Match[str]) -> Said:
        return f"ପ୍ଲସ {ENGLISH[int(found[1])]}"

    def letter_number(self, found: re.Match[str]) -> Said:
        return f"{found[1].rstrip('-')} {ENGLISH[int(found[2])]}"

    def flight(self, found: re.Match[str]) -> Said:
        if FLIGHT.search(before(found)[-30:] + "\n" + after(found, 12)):
            letters = found[1] if found[1][0].isalpha() else f"{self.count(int(found[1][0]))} {found[1][1:]}"
            return f"{letters} {self.digits(found[2])}"
        return None

    def roman_number(self, found: re.Match[str]) -> Said:
        number = from_roman(found[0])
        if not number:
            return None
        ahead_of, follows = before(found), after(found, 20)
        if KING.search(ahead_of) or re.match(" ?(?:ଶ୍ରେଣୀ|ଶତାବ୍ଦୀ|ସେମିଷ୍ଟାର)", follows):
            return self.ordinal(number)
        # A single "I" is mostly a danda typed in Latin.
        if NUMBERED.search(ahead_of) and (found[0] != "I" or re.search("[A-Za-z][ -]$", ahead_of)):
            return self.count(number)
        if found[0] in {"II", "III", "VI", "VII", "VIII"} and re.search(f"[{L}] $", ahead_of):
            return self.count(number)
        return None

    # Telephones and codes.

    def phone(self, found: re.Match[str]) -> Said:
        code = found["code"] or ""
        said = f"{'ପ୍ଲସ ' if '+' in found[0][:4] else ''}{self.digits(code)}, " if code else ""
        parts = re.split("[ -]+", found["body"])
        if len(parts) > 1:
            return said + ", ".join(self.digits(part) for part in parts)
        return said + self.digits(found["body"], 5)

    def postal(self, found: re.Match[str]) -> Said:
        return f"{found[0][0]} {self.digits(found[1])}" if found[0][0] == "," else f" {self.digits(found[1])}"

    def helpline(self, found: re.Match[str]) -> Said:
        if HELPLINE.search(before(found)) or (found[0][0] == "1" and HELPLINE_AFTER.match(after(found))):
            return self.digits(found[0])
        return None

    def code(self, found: re.Match[str]) -> Said:
        ahead_of, follows = before(found), after(found)
        run = re.sub(r"\D", "", found[0])
        if COUNTED.match(follows) or re.search(r"(?:₹|\$|[Rr]s\.?|ଟ\.) ?$", ahead_of):
            return None
        long = len(run) >= 10 or (len(run) >= 5 and LONG_CODE.search(ahead_of))
        named = CODE.search(ahead_of) or (4 <= len(run) <= 8 and re.match(r" [^\d.!?।\n]{0,20}(?:OTP|ଓଟିପି)", follows))
        if not (long or named):
            return None
        if run != found[0]:
            return ", ".join(self.digits(part) for part in re.split("[ -]", found[0]))
        return self.digits(run, next((size for size in (4, 5) if len(run) > 8 and len(run) % size == 0), 0))

    def split_code(self, found: re.Match[str]) -> Said:
        ahead_of, parts = before(found), found[0].split("-")
        is_range = len(parts) == 2 and len(parts[0]) == len(parts[1]) and parts[0] < parts[1]
        if is_range or COUNTED.match(after(found)) or len(found[0]) < 8:
            return None
        if CODE.search(ahead_of) or LONG_CODE.search(ahead_of):
            return ", ".join(self.digits(part) for part in parts)
        return None

    def dialled(self, code: str) -> str:
        return " ଷ୍ଟାର ".join(self.digits(part) for part in code.split("*"))

    def named(self, found: re.Match[str]) -> Said:
        if COUNTED.match(after(found)) or not NAMED.search(before(found)):
            return None
        return ", ".join(self.number(part) for part in found[0].split(","))

    def aircraft(self, found: re.Match[str]) -> Said:
        return None if COUNTED.match(after(found)) else f" {self.digits(found[1])}"

    # Dates.

    def date(self, day: str, month: str, year: str = "") -> str | None:
        day, month = int(day), int(month)
        if month > 12 and year:
            day, month = month, day
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        said = f"{self.count(day)} {MONTHS[month - 1]}"
        if not year:
            return said
        full = int(year) if len(year) == 4 else int(year) + (2000 if int(year) < 50 else 1900)
        return f"{said} {self.year(full)}"

    def date_of(self, found: re.Match[str]) -> Said:
        said = self.date(found["day"], found["month"], found["year"])
        return said and f"{said} ତାରିଖ"

    def day_of(self, found: re.Match[str]) -> Said:
        return f"{self.pair(found[1], found[2], near=False)} ତାରିଖ"

    def dateline(self, found: re.Match[str]) -> Said:
        """The day of "ନୂଆଦିଲ୍ଲୀ ୧୯/୦୯:" at the start of a report, and any day after "ତା"."""
        text, start = found.string, found.start()
        ahead_of, follows = before(found), after(found, 3)
        if re.search(r"(?<![\u0b00-\u0b7f])ତା[ .:]*$", ahead_of):
            return self.date(found["day"], found["month"])
        line = text[max(0, start - 70, text.rfind("\n", 0, start) + 1) : start]
        opens = start - len(line) == 0 or text[start - len(line) - 1] == "\n"
        ends = re.match(r" ?[:(]| ?\) ?[:-]|[-–] ?[\u0b00-\u0b7f]" if "." not in found[0] else " ?:", follows)
        if "-" in found[0] and re.match(r":\d\d", follows):
            return None  # The hours of "6-7:15".
        # Nothing but a typed danda is a vowel sign between two digits.
        if "ା" in found[0]:
            return self.date(found["day"], found["month"])
        if opens and ends and re.search(f"[{ODIA}]", line) and not re.search(r"\d", line):
            return self.date(found["day"], found["month"])
        return None

    def month_first(self, found: re.Match[str]) -> Said:
        return f"{found[1]} {self.count(int(found[2]))} {self.year(int(found[3]))}" if int(found[2]) <= 31 else None

    def latin_month(self, found: re.Match[str]) -> Said:
        day, month, then, year = found.groups()
        if not day and not then:
            return None
        said = MONTHS[LATIN_MONTHS.index(month[:3].lower())]
        last = [self.year(int(part)) if len(part) == 4 else self.number(part) for part in (then, year) if part]
        return " ".join([*([self.number(day)] if day else []), said, *last])

    def years(self, found: re.Match[str]) -> Said:
        first, last = int(found[1]), int(found[2])
        if COUNTED.match(after(found)) or ("/" in found[0] and (first + 1) % 100 != last % 100):
            return None
        if len(found[2]) == 2:
            if (first + 1) % 100 == last:
                return f"{self.year(first)} {self.count(last)}"
            return f"{self.year(first)}ରୁ {self.count(last)}" if last > first % 100 and 1800 < first < 2100 else None
        if 1100 <= first < last < 2100 and (first % 100 or last % 100):
            return f"{self.year(first)}ରୁ {self.year(last)}"
        return None

    def one_year(self, found: re.Match[str]) -> Said:
        ahead_of, follows, number = before(found), after(found), int(found[0])
        if (
            YEAR_AFTER.match(follows)
            or YEAR_BEFORE.search(ahead_of)
            or (number % 100 and re.match(f"{CASE}{LAST}", follows))
            or (
                number > 1800
                and number % 100
                and not MONEY_BEFORE.search(ahead_of)
                and not NO_YEAR_AFTER.match(follows)
            )
        ):
            return self.year(number)
        return None

    # Times.

    def clock(self, hour: str, minute: str | None = "", second: str | None = "") -> str:
        said = "ଗୋଟାଏ" if int(hour) == 1 else f"{self.count(int(hour))}ଟା"
        for part, name in ((minute, "ମିନିଟ"), (second, "ସେକେଣ୍ଡ")):
            if int(part or 0):
                said += f" {self.count(int(part))} {name}"
        return said

    def half_day(self, found: re.Match[str], hour: str, half: str | None) -> str:
        """The part of the day for AM and PM, unless the text names it already."""
        if not half or NEAR_PART_OF_DAY.search(before(found)):
            return ""
        hour = int(hour) % 12
        if half.lower() == "a":
            return "ରାତି " if hour < 4 else "ସକାଳ "
        return "ଦିନ " if hour < 1 else "ଅପରାହ୍ନ " if hour < 5 else "ସନ୍ଧ୍ୟା " if hour < 8 else "ରାତି "

    def half_day_range(self, found: re.Match[str]) -> Said:
        hour, minute, half, part, last_hour, last_minute, last_half = found.groups()
        first = self.half_day(found, hour, half or last_half) + self.clock(hour, minute)
        then = part or (self.half_day(found, last_hour, last_half) if half else "")
        return f"{first}ରୁ {then}{self.clock(last_hour, last_minute)}"

    def formal_time(self, found: re.Match[str]) -> Said:
        said = f"{self.count(int(found[1]))} ଘଟିକା"
        return said + (f" {self.count(int(found[2]))} ମିନିଟ" if int(found[2]) else "")

    def clock_range(self, found: re.Match[str]) -> Said:
        hour, minute, part, last_hour, last_minute = found.groups()
        return f"{self.clock(hour, minute)}ରୁ {part or ''}{self.clock(last_hour, last_minute)}"

    def hour_range(self, found: re.Match[str]) -> Said:
        hour, part, last_hour, *minute = found.groups()
        return f"{self.clock(hour)}ରୁ {part or ''}{self.clock(last_hour, *minute)}"

    def dotted_range(self, found: re.Match[str]) -> Said:
        if not TIME_BEFORE.search(before(found)):
            return None
        return f"{self.clock(found[1])}ରୁ {self.clock(found[2], found[3])}"

    def range_to_hour(self, found: re.Match[str]) -> Said:
        # "3:16-17" may be a verse, "7:30-8" is not.
        if int(found[2]) and int(found[3]) > int(found[2]) and not TIME_BEFORE.search(before(found)):
            return None
        return f"{self.clock(found[1], found[2])}ରୁ {self.clock(found[3])}"

    def colon_time(self, found: re.Match[str]) -> Said:
        hour, minute, second, half = found.groups()
        if hours := re.match(" ?ଘଣ୍ଟା", after(found)):
            return f"{self.count(int(hour))} ଘଣ୍ଟା {self.count(int(minute))} ମିନିଟ", found.end() + hours.end()
        if re.match(" ?ଅନୁପାତ", after(found)):
            return None
        return self.half_day(found, hour, half) + self.clock(hour, minute, second)

    def dotted_time(self, found: re.Match[str]) -> Said:
        ahead_of, follows = before(found), after(found)
        text = found.string[found.start() : found.end()] + follows
        rest = text[len(found[1]) + 3 :]
        round_time = int(found[2]) % 5 == 0 and re.match(f"ରେ{LAST}", follows) and not MONEY_BEFORE.search(ahead_of)
        measured = MEASURE.match(rest) and not rest.lstrip().startswith("ମି")
        if (
            measured
            or re.match(f" ?(?:%|ପ୍ରତିଶତ|{SCALE}|ଟଙ୍କା)", rest)
            or not (TIME_BEFORE.search(ahead_of) or TIME_AFTER.match(rest) or round_time)
        ):
            return None
        return self.clock(found[1], found[2])

    def verse(self, found: re.Match[str]) -> Said:
        verses = self.pair(found["verse"], found["last"], near=False)
        book = found.groupdict().get("book")
        return f"{book + ' ' if book else ''}{self.count(int(found['chapter']))} ଅଧ୍ୟାୟ {verses} ପଦ"

    def ratio(self, found: re.Match[str]) -> Said:
        near = before(found)[-30:]
        named = re.match(" ?ଅନୁପାତ", after(found)) or re.search("ଅନୁପାତ|ratio", near) or SPORT.search(near)
        return f"{self.number(found[1])} {'' if named else 'ଅନୁପାତ '}{self.number(found[2])}"

    # Numbers in a row, money and units.

    def ordinal_of(self, found: re.Match[str]) -> Said:
        number = int(found[1])
        if found[3] and number > 10:
            return "ଶତତମ" if number == 100 else f"{self.whole(number)}ତମ"
        return f"{self.count(number)} ଶହ" if found[2] == "ଶ" and number < 10 else self.ordinal(number)

    def same_scale(self, found: re.Match[str]) -> Said:
        return f"{self.pair(found[1], found[3], near=False)} {SCALES[found[2]]}"

    def money(self, found: re.Match[str]) -> Said:
        coin = found["coin"]
        coin = coin if coin == "ଡଲାର" else COINS.get(coin, "ଟଙ୍କା")
        each = found["each"] or found["each2"]
        return (f"{PER[each]} ପ୍ରତି " if each else "") + self.amount(found, coin)

    def amount(self, found: re.Match[str], coin: str) -> str:
        low, high = found["low"], found["high"]
        scale = f" {SCALES[found['scale']]}" if found["scale"] else ""
        whole, _, small = low.partition(".")
        if high or scale or len(small) != 2:
            return f"{self.pair(low, high, near=False)}{scale} {coin}"
        parts = [f"{self.number(whole)} {coin}"] if value(whole) or not int(small) else []
        if int(small):
            parts.append(f"{self.count(int(small))} {SMALL[coin]}")
        return " ".join(parts)

    def scaled(self, found: re.Match[str]) -> Said:
        if found[3] == "L" and not re.search(r"(?:ଦାମ|ମୂଲ୍ୟ|ଲୋନ|price|ପ୍ୟାକେଜ)[^.!?।\n]{0,20}$", before(found)):
            return None
        return f"{self.pair(found[1], found[2], near=False)} {SCALES[found[3]]}"

    def inch(self, found: re.Match[str]) -> Said:
        """A quote after a number is an inch, unless it closes one that is open."""
        ahead_of = before(found)
        if quoted(ahead_of) or re.search("“[^”]*$", ahead_of):
            return None
        return f"{self.number(found[1])} ଇଞ୍ଚ"

    def slash(self, found: re.Match[str]) -> Said:
        ahead_of, follows = before(found), found.string[found.end(2) : found.end(2) + 40]
        first, second, part = int(found[1]), int(found[2]), found["part"] or ""
        written = f"{found[1]}/{found[2]}{found[3]}"
        by = " ବାଇ ".join(self.year(int(n)) if len(n) == 4 else self.number(n) for n in written.split("/")) + part
        if found[3] or ADDRESS.search(ahead_of):
            return by
        is_day = 1 <= first <= 31 and 1 <= second <= 12
        named = re.match(" ?ତାରିଖ", follows) or re.search("ତାରିଖ[ :]*$", ahead_of)
        if is_day and (named or found[1][0] == "0" or found[2][0] == "0"):
            return self.date(found[1], found[2]) + part
        if (first, second) in {(26, 11), (9, 11)}:
            # The attacks on Mumbai and New York are called by their numbers.
            return f"{self.count(first)} {self.count(second)}"
        if first < second <= 10 and (MEASURE.match(follows) or part):
            return self.share(0, first, second)
        if first >= 20 and second <= 10 and CRICKET.search(f"{ahead_of[-50:]} {follows}"):
            score = self.whole(first)
            return f"{self.count(second)} ୱିକେଟ ହରାଇ {score}" if second < 10 else f"{score} ଅଲଆଉଟ"
        if first < second and re.match(" ?(?:ଜଣ|ଲୋକ|ଦିନ|ମିନିଟ|ଘଣ୍ଟା|ମାସ|ବର୍ଷ|ଟଙ୍କା|ଟି|ଥର)", follows):
            return self.pair(found[1], found[2])
        if first <= second and second in MARKS:
            return f"{self.count(second)}ରୁ {self.count(first)}"
        ending = re.match(f" ?{CASE}{LAST}", follows)
        if second == first + 1 and re.match(f" ?[{ODIA}]", follows) and not ending:
            return f"{self.count(first)} {self.count(second)}"
        if is_day and (ending or (first > 12 and not re.search(r"(?:BP|ଧାରା|ରକ୍ତଚାପ)[^.।]{0,12}$", ahead_of))):
            return self.date(found[1], found[2])
        return by

    def compared(self, found: re.Match[str]) -> Said:
        said = self.number(found[2]) + (f" {UNITS[found[3]]}" if found[3] else "")
        return f"{said}ରୁ {'ଅଧିକ' if found[1] in '>≥' else 'କମ'}"

    def unit_range(self, found: re.Match[str]) -> Said:
        first, last = UNITS[found[2]], UNITS[found[4]]
        if "/" in (first, last):
            return None
        return f"{self.number(found[1])}{'' if first == last else f' {first}'}ରୁ {self.number(found[3])} {last}"

    def unit(self, found: re.Match[str]) -> Said:
        written, word = found["unit"], UNITS[found["unit"]]
        ahead_of, follows = before(found), after(found)
        if written in {"ମି.", "ମି"} and (MINUTES_BEFORE.search(ahead_of) or MINUTES_AFTER.match(follows)):
            word = "ମିନିଟ"
        minus = found["minus"] or ""
        if minus and ("ଡିଗ୍ରୀ" in word or re.search(r"ତାପମାତ୍ରା[^.।]{0,20}$", ahead_of)):
            minus = "ମାଇନସ "
        said = minus + self.pair(found["low"], found["high"])
        if word == "/":
            return f"ଘଣ୍ଟା ପ୍ରତି {said} କିଲୋମିଟର"
        return (f"{PER[found['each']]} ପ୍ରତି " if found["each"] else "") + f"{said} {word}"

    # Scores and ranges.

    def score(self, found: re.Match[str]) -> Said:
        follows = after(found)
        counts = re.match(" ?(?:ଦିନ|ଜଣ|ଟି|ଲକ୍ଷ|ମାସ|ବର୍ଷ)", follows)
        if (SPORT.search(before(found)[-30:]) and not counts) or SCORED.match(follows):
            return f"{self.number(found[1])} {self.number(found[2])}"
        return None

    def span(self, found: re.Match[str]) -> Said:
        if " - " in found[0] and value(found[1]) >= value(found[2]):
            return f"{self.number(found[1])} - {self.number(found[2])}"
        follows = after(found)
        counts = re.match(f" ?[{ODIA}]", follows) and not re.match(f" ?(?:ମଧ୍ୟ|ତାରିଖ|ଭିତର|{MONTH})", follows)
        # "ସନ୍ଧ୍ୟା ୫-୬ ଓ ୬-୭" are hours.
        joins = re.match(f" (?:ଓ|ଏବଂ|ବା|କିମ୍ବା){LAST}", follows) or (
            TIME_BEFORE.search(before(found)) and re.match(f"{CASE}{LAST}", follows)
        )
        return self.pair(found[1], found[2], near=bool(counts) and not joins)
