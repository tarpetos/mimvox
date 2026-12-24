"""Gujarati: numbers do not bend, case endings hang on the last word, and the words around tell how a number is said."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import Found, ahead, quoted
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, SCALES, MONEY, PER, SHORTS = (DATA[k] for k in ("units", "scales", "money", "per", "shorts"))
# They are written with and without their spaces, and looked up without.
UNIT_NAMES, FULL_FORMS = ({word.replace(" ", ""): said for word, said in words.items()} for words in (UNITS, SHORTS))
BEFORE_NUMBER, PLACES, MONTHS, SHORT_MONTHS = (DATA[k] for k in ("before_number", "places", "months", "months_short"))
LETTERS, ENGLISH, TITHI, DAYS = (DATA[k] for k in ("letters", "english", "tithi", "days"))

# Letters and vowel signs of the scripts that stand around numbers here. "\w" misses the signs.
G = "A-Za-z\u0a80-\u0ae5\u0900-\u0963"
OWN = "\u0a80-\u0ae5"
# Case endings written onto a number or a unit.
END = r"(?:માંથી|માંય|માં|મા|નાથી|નાએ|ન[ોીાે]|નું|નાં|નુ|થીય?|વાળ[ોીા]|વાળું|એ|ય|જ)"
AFTER = rf"(?=(?:{END})*(?![{G}\d]))"
ENDING = re.compile(rf"(?:{END})+(?![{G}])")
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d+)(?:\.\d+)?"
# Not in the middle of a number or right after a letter of the Latin script.
FREE = r"(?<![A-Za-z\d])(?<!\d[.,/])"
# Not in the middle of a date or a time.
ALONE = r"(?<!\d)(?<!\d[:.,/])"


def either(words: Iterable[str]) -> str:
    """The words, longest first. A space may follow a dot of a short form, and one that is there may be left out."""
    longest_first = (re.escape(word).replace(r"\ ", " ?") for word in sorted(words, key=len, reverse=True))
    return "|".join(re.sub(r"\\\.(?=[^ ])", r"\\. ?", word) for word in longest_first)


MONTH = (
    r"(?:જાન્યુઆરી|જાન્યુઆરિ|ફેબ્રુઆરી|ફેબૃઆરી|ફેબ્રુવારી|માર્ચ|એપ્રિલ|મે|જૂન|જુન|જુલાઈ|જુલાઇ|[ઓઑ]ગસ્ટ|[ઓઑ]ગષ્ટ|ઓગસ્ત"
    r"|સપ્ટેમ્બર|સપ્ટેંબર|સપ્ટેબર|[ઓઑ]ક્ટોબર|[ઓઑ]કટોબર|ઓકટોમ્બર|ઓક્ટોમ્બર|નવેમ્બર|નવેંબર|ડિસેમ્બર|ડીસેમ્બર|ડિસેંબર)"
)
MONTH_AHEAD = re.compile(rf"{MONTH}$")
ENGLISH_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
ENGLISH_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)(?![A-Za-z])"
)
ORDINALS = {1: "પહેલ", 2: "બીજ", 3: "ત્રીજ", 4: "ચોથ", 6: "છઠ્ઠ"}

CURRENCY_BEFORE = rf"(?:(?<![{G}])(?:US\$|USD|INR|(?:Rs|RS|rs|ર[ૂુૃ]ા?)\.?:?)|₹\.?|[$€£¥૱])"
CURRENCY_AFTER = rf"(?:(?:Rs|RS|rs|ર[ૂુૃ]ા?)(?:\.(?!\d)|{AFTER})|(?:INR|USD)(?![A-Za-z])|[₹$€£૱])"
UNIT = rf"(?:(?:{either(UNITS)}){AFTER}|[%°º℃\"”″'](?![A-Za-z]))"
SCALE = rf"(?:(?:લાખ|હજાર) કરોડ|{either(s for s in SCALES if len(s) > 1)}){AFTER}|(?<=\d)[kKLMB](?![A-Za-z])"
# Units that are said also when no number stands before them.
LONE_UNITS = [
    unit
    for unit in UNITS
    if (len(unit) > 4 and re.search(r"(?:મી|ગ્રા|ફૂટ|ફુટ|વાર|લી|લિ)\.?$", unit))
    or unit in {"km/h", "km", "kg", "sq ft", "sq.ft", "%", "℃", "°C", "કિમી", "સેમી", "kmph"}
]
SIZE = rf"(?: ?(?:ft|ફૂટ|ફુટ|cm|ઇંચ|ઈંચ|મીટર|mm?)(?![{G}])|['\"](?![A-Za-z]))?"
INCH_SIGNS = {"'": "ફૂટ", '"': "ઇંચ", "”": "ઇંચ", "″": "ઇંચ"}
# "સાડા ત્રણ" and "દોઢ" go before these.
MEASURE = re.compile(
    r" ?(?:કલાક|કિલો|વર્ષ|મહિના|લિટર|લીટર|મીટર|ફૂટ|ફુટ|તોલા|મણ|વીઘા|દિવસ|ઇંચ|ઈંચ|ટન|મિનિટ|એકર|ગણ|માઈલ|માઇલ|ચમચી|કપ)"
)
HALF_UNITS = {"કિલો", "કિલોમીટર", "કલાક", "ફૂટ", "મીટર", "ઇંચ", "ટન", "લિટર", "ચોરસ ફૂટ"}

DAY_PART = r"(?:સવાર|બપોર|સાંજ|રાત|રાત્રિ|રાત્રી|મોડી રાત|વહેલી સવાર|પરોઢ|મધરાત)"
DAY_PARTS = rf"{DAY_PART}(?:ના આશરે|ના|્રે|ે આશરે|ે લગભગ|ે અંદાજે|ે છેક|ે બરાબર|ે)?[ ,:]*"
PART_AHEAD = re.compile(rf"{DAY_PARTS}$")
TIME_AHEAD = re.compile(rf"(?:{DAY_PARTS}|(?:સમય|ટાઇમ|ટાઈમ)[ :]*)(?:[\d.]+ ?થી )?$")
OCLOCK = r"(?:વાગ્યાં|વાગ્યા|વાગ્યે|વાગ્યો|વાગે|કલાકે)"
RUPEES_AHEAD = re.compile(r"ર[ૂુ]પ[િી]ય[ાો][ :.]*$")
HOUR = r"(?P<h>[01]?\d|2[0-4])"
RIDES = r" ?ની (?:બસ|ટ્રેન|ટ્રેઇન|ફ્લાઇટ|ફ્લાઈટ|લોકલ|મેટ્રો|મેમુ|ગાડી|બેચ|મીટિંગ|આરતી)"
HALF_DAY = r"[AaPp]\.?[Mm](?![A-Za-z])\.?"
VERSE_AHEAD = re.compile(rf"(?<![{G}])(?:{either(DATA['books'])}|અધ્યાય|શ્લોક|ની સુવાર્તા)(?:[ઃ:,.])?(?: [\d:,; -]+)? ?$")
# "સોમ. થી શુક્ર." are days; "ગુરુ." and "રવિ." alone may be words that end a sentence.
DAY = f"(?:{'|'.join(DAYS)})"
DAY_BEFORE = re.compile(rf"{DAY}\.? ?(?:[-–,/]|થી|અને|ને)? ?$")
DAY_NEXT = re.compile(rf" ?(?:[-–,/]|થી|અને|ને)? ?{DAY}(?![{G}])")
RATIO_AHEAD = re.compile(r"(?:રેશિયો|ગુણોત્તર|પ્રમાણ|ratio)[^\d]*$")

FEMALE = re.compile(
    r" ?(?:ચમચી|વાટકી|ઝૂડી|રોટલી|ટીસ્પૂન|ટેબલસ્પૂન|મોટી|નાની|tsp|tbsp|સદી|ટિકિટ|બોટલ|થાળી|કિંમત|વસ્તી|પ્લેટ|જિંદગી|રકમ|ડુંગળી"
    r"|ટેબલ)"
)
GAMES = re.compile(r"(?i:જીત|હાર|હરાવ|સ્કોર|શ્રેણી|સિરીઝ|સીરિઝ|મેચ|ગોલ|પરાજય|વિજય|સેટ|બરાબરી|ડ્રો|score|માત)")
CRICKET = re.compile(r"ઓવર|વિકેટ|ઇનિંગ|ઈનિંગ|રન|સ્કોર|ટીમ|ભારત|બેટિંગ")
RATED = re.compile(r"(?i)માર્ક|ગુણ|રેટિંગ|રેટીંગ|rating|સ્ટાર|સ્કોર|રિવ્યુ|પરીક્ષા|ટેસ્ટ|ગણિત|વિજ્ઞાન|અંગ્રેજી|પરિણામ")
CODE_AHEAD = re.compile(
    rf"(?i)(?<![{G}])(?:otp|pin|પિન|પીન|કોડ|code|પાસવર્ડ|password|pnr|પીએનઆર|ઓટીપી|આધાર|ખાતા|એકાઉન્ટ|a/c|ટ્રેન|train|ફ્લાઇટ"
    r"|હેલ્પ ?લા[ઇઈ]ન|ડાયલ|ટોલ ફ્રી"
    r"|ઓર્ડર|order|બિલ|કાર્ડ|ID|આઈડી|રસીદ|વાહન|નંબર પ્લેટ|છેલ્લા)"
    r"(?:નં\.|(?!રૂ|₹|વાગ|ની કિંમત)[^.!?\d\n]){0,22}$"
    r"|(?:મીટિંગ|ટિકિટ|બુકિંગ|રેફરન્સ|ગ્રાહક|અરજી|રોલ|કંટ્રોલ રૂમ|[ઇઈ]મરજન્સી)[^.!?\d\n]{0,12}(?:નં\.?|નંબર|આ[ઈઇ]ડી|ID)[ :-]*$"
)
NETWORK = re.compile(r" (?:સ્પેક્ટ્રમ|નેટવર્ક|સેવા|સર્વિસ|મોબાઇલ|મોબાઈલ|ફોન|ટેકનોલોજી|ઇન્ટરનેટ|ઈન્ટરનેટ|સ્માર્ટ)")
NAMED_AHEAD = re.compile(
    rf"(?i)(?<![{G}])(?:iphone|windows|android|આઇફોન|આઈફોન|વિન્ડોઝ|એન્ડ્રોઇડ|એન્ડ્રોઈડ|ન્યૂઝ|ન્યુઝ|ટીવી|news|અંડર|અન્ડર)$"
)
BLOOD = re.compile(r"(?i)બ્લડ|લોહી|રક્ત|blood")
# A year may stand after "બિલ" or "કાર્ડ", but not after these.
NUMBER_AHEAD = re.compile(r"(?i)(?:નં\.?|નંબર|કોડ|પિન|પીન|otp|pin|code|ઓટીપી|છે|id|આઈડી|હેલ્પ ?લા[ઇઈ]ન)[ :-]*$")
HELPLINE_AFTER = re.compile(r" ?(?:હેલ્પ ?લા[ઇઈ]ન| ?(?:નંબર )?(?:પર|ઉપર) (?:કોલ|કૉલ|ફોન|ડાયલ|સંપર્ક))")
LAW = r"(?:કલમો?|આઇપીસી|આઈપીસી|ઇપીકો|ઈપીકો|IPC|સેક્શન)"
DATE_AHEAD = re.compile(r"(?:તા\.?|તારીખ|તારીખે|ડેટ|Date|date|dt\.?|Dt\.?)[ :]*$")
DAY_AFTER = re.compile(rf" ?(?:ના રોજ|ના દિવસે|એ )| (?:[{OWN}]+ )?(?:દિવસ|દિન|જયંતિ|જયંતી)(?![{OWN}])")
YEAR_AHEAD = re.compile(r"(?:વર્ષ|સાલ|સને|સન|સીઝન|સિઝન|સત્ર|નાણાકીય વર્ષ)[ :]*$")
# What has a slash in its number: "સર્વે નં. 25/4" is no day of April.
HOUSE_AHEAD = re.compile(
    r"(?:નં\.?|નંબર|ક્રમાંક|સર્વે|પ્લોટ|બ્લોક|મકાન|ફ્લેટ|ઘર|કેસ|ઠરાવ|અરજી|સેક્ટર|વોર્ડ|કલમ|શેરી|ગલી|રોડ|પ્રેશર|બીપી|BP)[ :-]*$"
)
SPORT = re.compile(r"ટેનિસ|બેડમિન્ટન|વોલીબોલ|ફૂટબોલ|ફુટબોલ|હોકી|સેટ|ટાઈબ્રેકર|ટાઇબ્રેકર|કબડ્ડી|ફાઇનલ|ફાઈનલ")
MINUS_AHEAD = re.compile(r"(?:તાપમાન|પારો|ઠંડી|ગ્રોથ|વૃદ્ધિ દર|=|\()[^.!?\d]{0,25}$|^\s*$")
METRES = re.compile(r" ?(?:દોડ|ફ્રી|રેસ|સ્પ્રિન્ટ|ઊંડ|ઉંડ|લાંબ|ઊંચ|ઉંચ|પહોળ|દૂર|અંતર|ની|ના|નો|નું|થી|સુધી|વરસાદ|પાણી|રોડ)(?!ત)")
# What is counted by its place: "૯ માં ધોરણ", "20 માં માળે", but not "૧૦ માં" of "in ten".
COUNTED = re.compile(
    r"[ -](?:ધોરણ|માળ|દિવસ|વર્ષ|નંબર|સ્થાન|ક્રમ|વોર્ડ|દાયકા|પગથ|અધ્યાય|પ્રયાસ|ભાગ|સેમ|પગાર|જન્મ|વાર્ષિક|સ્વતંત્ર|સ્વાતંત્ર્ય|પ્રજાસત્તાક"
    r"|ગણતંત્ર|પદવીદાન|સમૂહ|સ્થાપના|હપ્ત|અઠવાડિ|સત્ર|સંસ્કરણ|રાઉન્ડ|ઓવર|અધિવેશન|પાટોત્સવ|સદી|અમૃત|વન ?મહોત્સવ|નાણાં|રાષ્ટ્રપતિ|શ્લોક)"
)
FIRM_AHEAD = re.compile(
    r"(?:કંપની|બેંક|બેન્ક|ઇન્ડસ્ટ્રીઝ|ઈન્ડસ્ટ્રીઝ|મિલ્સ|ફાઇનાન્સ|ફાયનાન્સ|સોસાયટી|સર્વિસિસ|મંડળી|ફંડ|કોર્પોરેશન|પ્રાઇવેટ|પ્રાઈવેટ) ?$"
)
# Letters of worn-out fonts that stand for digits: "ર૦૧૯", "પ૦". "૧૨પર" may be "૧૨ પર".
WORN = re.compile(rf"(?<![{G}\d])(?![\d.,]*પર)(?=[રપ.,]*\d)[રપ\d](?:[.,]?[રપ\d])*(?={AFTER}|[^{G}\d])")
WORN_ALONE = re.compile(
    rf"(?<=[{OWN}]-)[રપ](?![{G}\d-])"
    rf"|(?<![{G}.\d-])(?:રપ|રર|પપ|[રપ])(?= (?:{MONTH}{AFTER}|ટકા|વર્ષ|હજાર|લાખ|કરોડ|દિવસ|કિલો|મિનિટ"
    r"|કલાક|રૂપિયા|મહિના|વાગ્યે|વાગ્યા|મીટર|ફૂટ))"
)
WORN_SIGNS = str.maketrans("રપ", "25")
# And the digit five for the letter "પ": "૫ટેલ", "૫ોલીસ".
WORN_FIVE = re.compile(r"(?<![\d૦-૯.,])૫(?=[\u0abe-\u0acd]|(?:ટેલ|ણ|ર|છી|હેલ|હોંચ|રંતુ|ત્ર|ક્ષ|તિ|ત્ની|રિવાર|રત)(?![\d૦-૯]))")
QUANTITY = (
    rf"(?:(?P<before>{CURRENCY_BEFORE}) ?)?(?P<minus>(?<![^\s(])[-−–](?=\d))?(?P<a>{NUM})"
    rf"(?:(?: ?(?P<scale1>{SCALE}))? ?[-–—~] ?(?:{CURRENCY_BEFORE} ?)?(?P<b>{NUM})(?![\d-]))?"
    rf"(?P<plus>\+(?!\d))?(?: ?(?P<scale>{SCALE}))?(?P<plus2>\+(?!\d))?(?P<dash>/[-–=](?!\d))?"
    rf"(?:(?P<gap> ?)(?:(?P<after>{CURRENCY_AFTER})|(?P<unit>{UNIT})))?(?: ?/ ?(?P<per>{either(PER)}){AFTER})?"
)
# The number alone, with the groups of the pattern above that say nothing.
BARE = re.compile(
    rf"(?P<a>{NUM})"
    + "".join(
        f"(?P<{name}>(?!))?"
        for name in ("before", "minus", "b", "scale1", "plus", "scale", "plus2", "dash", "gap", "after", "unit", "per")
    )
)
SPELLINGS = {"તેવીસ": "ત્રેવીસ", "પચ્ચીસ": "પચીસ", "છવીસ": "છવ્વીસ", "નવાણું": "નવ્વાણું"}


def value(number: str) -> float:
    return float(number.replace(",", ""))


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:સવારે|બપોરે|સાંજે|રાત્રે)[^\\s\\d]*"
TO_WORD, HOURLY = "થી", "બસ|ટ્રેન|લોકલ|ફ્લાઇટ"
WEEKDAYS = "સોમ|મંગળ|બુધ|ગુરુ|ગુરૂ|શુક્ર|શનિ|રવિ"


class Rules(Steps):
    signs = {0xAE6 + i: str(i) for i in range(10)} | {0x966 + i: str(i) for i in range(10)} | {ord("％"): "%"}

    def prepare(self, text: str) -> str:
        text = super().prepare(WORN_FIVE.sub("પ", text))
        for worn in (WORN, WORN_ALONE):
            text = worn.sub(lambda m: m[0].translate(WORN_SIGNS), text)
        # The sign of breath is typed for a colon.
        return self.known_forms(re.sub(r"(?<=\d)ઃ", ":", text))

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
            (r"(?<![\w#])# (?=\d+(?!\w))", "#"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!ફૂટ|ફુટ|મી|સે|ઇંચ|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0a80-\u0aff]{2,}\.?(?: [\u0a80-\u0aff]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:રૂ|રુ)\.?)? ?\d)"
                ),
                r"\1 ગુણ્યા ",
            ),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(m[1])} એક્સ"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ઇંચ"),
            (r"(?<![\w.,])(\d[\d.]*)['’′][xX×](\d[\d.]*)['’′]", r"\1' x \2'"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"એક્સ {self.english(m[1])}"),
            # A postcode at the end of a place
            (
                (
                    r"(?<=[\u0a80-\u0aff]{3})(,? ?(?:[-–] ?)?)(?<![\u0a80-\u0aff])(3[6-9]\d) ?(\d{3})(?<!000)"
                    r"(?=\s*(?:[,.;)।|\n]|$))(?![,.]\d)"
                ),
                lambda m: f"{',' * (',' in m[1])} {self.digits(m[2] + m[3])}",
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(m[2])}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(m[1])} N {self.english(m[2])}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:કલાક))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (
                rf"(?<![\w.,:/-])([1-9]\d?)\.(25|50?|75)(?= ?(?:{TO_WORD}) [\d.]+ ?(?:લાખ|કરોડ))",
                lambda m: m[1] + {"2": "¼", "5": "½", "7": "¾"}[m[2][0]],
            ),
            # Days without a year
            (r"((?:તારીખ|તા\.)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)", r"\1/\2"),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?ના રોજ)", r"\1/\2"),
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:વાગ્યા|વાગ્યે))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|ટકા|કિ|લાખ|કરોડ|રૂ|ડિગ્રી|મી|ઇંચ))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:ની|વાળી))? (?:{HOURLY}))", r"\1:\2"),
            (r"(?<![\u0a80-\u0aff.])નવે\.(?= ?\d)", "નવેમ્બર"),
            # Short names of weekdays
            (
                (
                    rf"(?<![\u0a80-\u0aff])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0a80-\u0aff])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1વાર", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            # Cards and vehicles
            (
                (
                    r"(?<![\w.,/₹$-])(?!(?:(?:19|20)\d\d ?){3})(?:\d{4}(?: \d{4}){2,3}|1800 \d{3} \d{4})"
                    r"(?![\w%]| \d|[.,/:-]\d)"
                ),
                lambda m: ", ".join(self.digits(p) for p in m[0].split(" ")),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        return bool(ENDING.match(text, at))

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Make "1948એ" "અડતાલીસે"; the last dot of a text ends its sentence too."""
        out = []
        for place in places:
            end, said = place.end, place.said
            if re.match(rf"એ(?![{G}])", text[end : end + 2]) and re.search("[ક-હ]$", said):
                end, said = end + 1, f"{said}ે"
            elif text[end - 1] == "." != said[-1:] and end - 1 > place.start and not text[end : end + 9].strip():
                end -= 1
            out.append(place._replace(end=end, said=said))
        return super().joined(text, out)

    # Numbers

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Unicode's words, in the spelling that most texts have."""
        said = super().count(number, table)
        for rare, usual in SPELLINGS.items():
            said = said.replace(rare, usual)
        return said

    def words(self, number: int) -> str:
        """Hundreds are one word, and two hundred is "બસો"."""
        if number == 100:
            return "સો"
        return re.sub(r" સો(?= |$)", "સો", self.count(number)).replace("બેસો", "બસો")

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def phone(self, text: str) -> str:
        """The groups of the writer, long ones cut."""
        out = []
        for part in re.findall(r"\d+", text):
            size = len(part)
            step = 5 if size in {5, 10} else 3 if size in {6, 9} else 4
            head = 3 if size in {7, 11} else 0
            out += [part[:head]] * (head > 0) + [part[i : i + step] for i in range(head, size, step)]
        return ", ".join(map(self.digits, out))

    def year(self, number: int) -> str:
        """Years are "ઓગણીસસો અડતાલીસ", and counts too: "બારસો"."""
        if not 1100 <= number <= 1999:
            return self.words(number)
        rest = f" {self.words(number % 100)}" if number % 100 else ""
        return f"{self.words(number // 100)}સો{rest}"

    def number(self, text: str, half: int = 0) -> str:
        """`half` is 1 where "સાડા" and "દોઢ" are said, and 2 where "સવા" and "પોણા" are too."""
        plain, _, decimals = text.replace(",", "").partition(".")
        n = int(plain)
        if n < 100 and decimals in {"5", "50"} and half and n:
            return {1: "દોઢ", 2: "અઢી"}.get(n) or f"સાડા {self.words(n)}"
        if n < 100 and decimals == "25" and half == 2 and n:
            return f"સવા {self.words(n)}" if n > 1 else "સવા"
        if n < 100 and decimals == "75" and half == 2:
            return f"પોણા {self.words(n + 1)}" if n else "પોણો"
        if len(plain) > 13 or (len(plain) > 2 and plain[0] == "0" and not decimals):
            return self.digits(plain)
        said = self.words(n) if "," in text else self.year(n)
        return f"{said} પોઇન્ટ {self.digits(decimals)}" if decimals else said

    def ordinal(self, number: int, vowel: str) -> str:
        return ORDINALS[number] + vowel if number in ORDINALS else f"{self.words(number)}મ{vowel}"

    # Dates

    def day(self, number: int) -> str:
        return self.ordinal(number, "ી") if number < 3 else self.words(number)

    def date(self, day: str, month: str, year: str | None) -> str | None:
        d, m = int(day), int(month)
        if m > 12 >= d and (not year or len(year) == 4):
            d, m = m, d
        if not (1 <= d <= 31 and 1 <= m <= 12):
            return None
        said = f"{self.day(d)} {MONTHS[m - 1]}"
        if not year:
            return said
        y = int(year)
        return f"{said} {self.year(y if y > 99 else y + (2000 if y < 60 else 1900))}"

    def full_date(self, m: re.Match[str]) -> Said:
        return self.date(m["d"], m["m"], m["y"])

    def date_range(self, m: re.Match[str]) -> Said:
        first, last = self.date(m["d"], m["m"], m["y"]), self.date(m["d2"], m["m2"], m["y2"])
        return f"{first}થી {last}" if first and last else None

    def day_month(self, m: re.Match[str]) -> Said:
        first, last = int(m["d"]), int(m["d2"] or 0)
        if not 1 <= first <= 31 or last > 31:
            return None
        name = m["month"].rstrip(".")
        if name.isascii():
            name = MONTHS[ENGLISH_MONTHS.index(name[:3].lower())]
        elif name in SHORT_MONTHS:
            name = MONTHS[SHORT_MONTHS[name] - 1]
        said = self.span(str(first), str(last)) if last else self.day(first)
        return f"{said} {name}" + (f" {self.year(int(m['y']))}" if m["y"] else "")

    def lunar_day(self, m: re.Match[str]) -> Said:
        n = int(m["n"])
        if not 0 < n < 16:
            return None
        return f"{m['half']} " + ("અમાસ" if n == 15 and m["half"][0] == "વ" else TITHI[n])

    # Times

    def clock(self, h: int, m: int, after: str, before: str, half: str) -> tuple[str, int] | None:
        """The words, and how much of the text after them they take in."""
        if h > 24 or m > 59:
            return None
        odd = m not in {0, 15, 30, 45} or (h > 12 and m > 0)
        if odd:
            said = f"{self.words(h)} વાગીને {self.words(m)} મિનિટ"
        elif m == 45:
            said = f"પોણા {self.words(h % 12 + 1)}"
        elif m == 15:
            said = f"સવા {self.words(h or 12)}"
        elif m == 30:
            said = {1: "દોઢ", 2: "અઢી"}.get(h) or f"સાડા {self.words(h or 12)}"
        else:
            said = self.words(h)
        if half and not PART_AHEAD.search(before):
            hour = h % 12 + 12 * (half in "Pp")
            parts = ((4, "રાત્રે"), (12, "સવારે"), (16, "બપોરે"), (20, "સાંજે"), (24, "રાત્રે"))
            said = f"{next(word for end, word in parts if hour < end)} {said}"
        if word := re.match(rf"\.? ?({OCLOCK})", after):
            if odd:
                return said + ("" if word[1].endswith(("ા", "ાં")) else "ે"), word.end()
            return f"{said} {word[1]}", word.end()
        if word := re.match(r" ?કલાક", after):
            return (f"{self.words(h)} કલાક {self.words(m)} મિનિટ", word.end()) if odd else (said, 0)
        if odd and re.match(r" ?થયા", after):
            return f"{self.words(h)} ને {self.words(m)}", 0
        if re.match(r" ?(?:થયા|થઈ|થશે|થાય)| ?થી (?:[^\s\d]+ )?\d", after):
            return said, 0
        if at := re.match(r" ?એ(?=[ ,.]|$)", after):
            return said + ("ે" if odd else " વાગ્યે"), at.end()
        if re.match(r" ?(?:થી|સુધી|ન[ોીા]|નું|પછી|પહેલા|બાદ|આસપાસ|જેવ)", after):
            return said + ("" if odd else " વાગ્યા"), 0
        if re.search(rf"\d ?(?:{OCLOCK})?થી (?:{DAY_PARTS})?$|\d થી (?:{DAY_PARTS})?$", before):
            return said + ("" if odd else " વાગ્યા") + " સુધી", 0
        return said + ("ે" if odd else " વાગ્યે"), 0

    def time(self, m: re.Match[str]) -> Said:
        text, half = m.string, m.groupdict().get("half") or ""
        said = self.clock(int(m["h"]), int(m["m"] or 0), text[m.end() : m.end() + 40], ahead(text, m.start()), half)
        return (m.groupdict().get("when", "") + said[0], m.end() + said[1]) if said else None

    def time_of_day(self, m: re.Match[str]) -> Said:
        return self.time(m) if TIME_AHEAD.search(ahead(m.string, m.start())) else None

    def clock_time(self, m: re.Match[str]) -> Said:
        """A pair like "10:30", which is a verse in "યોહાન ૩:૧૬" and may be a ratio."""
        before = ahead(m.string, m.start())
        if RATIO_AHEAD.search(before):
            return None
        return self.verse(m) if VERSE_AHEAD.search(before) else self.time(m)

    def ratio(self, m: re.Match[str]) -> Said:
        """Ratios like "16:9", and "(સંખ્યા 21:4)", a verse of a book that is not in the list."""
        if m[0].count(" ") == 1:
            return None
        joint = ", " if re.search(r"\([^()\d]{2,25}$", ahead(m.string, m.start())) else " ઇઝ ટુ "
        return joint.join(self.words(int(n)) for n in re.findall(r"\d+", m[0]))

    def verse(self, m: re.Match[str]) -> Said:
        if not VERSE_AHEAD.search(ahead(m.string, m.start())):
            return None
        return ", ".join(self.words(int(n)) for n in re.findall(r"\d+", m[0]))

    def time_range(self, m: re.Match[str]) -> Said:
        text, before = m.string, ahead(m.string, m.start())
        after = text[m.end() : m.end() + 40]
        named = m["half2"] or ((m["m"] or m["m2"]) and re.match(rf" ?{OCLOCK}", after))
        dotted = m["m"] and m["m2"] and TIME_AHEAD.search(before)
        if not named and not dotted and not (m["m2"] and (":" in m[0] or m["half"])):
            return None
        first = self.clock(int(m["h"]), int(m["m"] or 0), " થી 1", before, m["half"] or "")
        last = self.clock(int(m["h2"]), int(m["m2"] or 0), after, before, m["half2"] or "")
        if not first or not last:
            return None
        said = last[0]
        if not last[1] and said.endswith("ે"):
            said = said[:-1] + ("" if said.endswith("મિનિટે") else "ા") + " સુધી"
        return f"{first[0]}થી {said}", m.end() + last[1]

    # Numbers with an ending, in names and in codes

    def with_ending(self, m: re.Match[str]) -> Said:
        n, end, after = int(m["n"]), m["end"], m.string[m.end() : m.end() + 30]
        spaced = m["gap"] == " "
        if {"લ": {1}, "જ": {2, 3}, "થ": {4, 6}, "ઠ": {4, 6}}.get(end[0], {n} - {1}) & {n} == set():
            return None
        if end == "મી" and METRES.match(after):
            return f"{self.words(n)} મીટર"
        if end in {"માં", "મા"} and (spaced or end == "માં"):
            return self.ordinal(n, "ા") if COUNTED.match(after) else None
        if spaced and (not re.match(rf" [{OWN}]", after) or (end == "જી" and NETWORK.match(after))):
            return None
        return self.ordinal(n, re.sub("^[લજથઠમ્]+", "", end))

    def english_ordinal(self, m: re.Match[str]) -> Said:
        after = m.string[m.end() : m.end() + 9]
        return self.ordinal(int(m[1]), "ા" if re.match(r" (?:ધોરણ|floor|માળ)", after) else "ી")

    def english(self, number: str) -> str | None:
        n = int(number)
        if n > 29:
            return None
        return ENGLISH[n] if n < 21 else f"{ENGLISH[20]} {ENGLISH[n - 20]}"

    def dialled(self, m: re.Match[str]) -> Said:
        names = {"*": "સ્ટાર", "#": "હેશ"}
        return " ".join(names.get(sign) or self.digits(sign) for sign in m[0])

    def file_number(self, m: re.Match[str]) -> Said:
        """Read "GJ/4419/25" without its slashes."""
        out = []
        for part in re.findall(r"[A-Z]+|\d+", m[0]):
            if part.isdigit():
                out.append(self.digits(part) if len(part) > 3 or part[0] == "0" else self.words(int(part)))
            else:
                out.append(" ".join(LETTERS[letter] for letter in part))
        return " ".join(out)

    def signed_letter(self, m: re.Match[str]) -> Said:
        """Blood groups are "બી પોઝિટિવ", and marks "એ પ્લસ"."""
        letters = " ".join(LETTERS[letter] for letter in m[1])
        near = ahead(m.string, m.start())[-40:] + m.string[m.end() : m.end() + 25]
        if m[3] or BLOOD.search(near):
            return f"{letters} {'પોઝિટિવ' if m[2] == '+' else 'નેગેટિવ'}"
        return f"{letters} પ્લસ" if m[2] == "+" and len(m[1]) == 1 else None

    def named(self, m: re.Match[str]) -> Said:
        if not NAMED_AHEAD.search(ahead(m.string, m.start())):
            return None
        said = self.english(m["n"])
        return f" {said}" if said else None

    def letters(self, m: re.Match[str]) -> Said:
        """Labels: "B-204", "A4"."""
        names, n = m["l"], m["n"]
        if names in {"RS", "No", "NO"}:
            return None
        said = " ".join(LETTERS[letter] for letter in names)
        short = len(m[0]) == 2 and names in "AFGPTKRSXVQMI"
        if short or m[0] == "B12" or (names == "B" and int(n) < 13 and ahead(m.string, m.start()).endswith("વિટામિન ")):
            return f"{said} {ENGLISH[int(n)]}"
        return f"{said} {self.digits(n) if len(n) > 3 or n[0] == '0' else self.words(int(n))}"

    def plate(self, m: re.Match[str]) -> Said:
        """Number plates: "GJ-01-AB-1234", "જીજે-૦૩-એસએસ-૪૭૩૦"."""
        names = [" ".join(LETTERS.get(c, c) for c in m[k]) if m[k].isascii() else m[k] for k in ("state", "row")]
        return f"{names[0]} {self.digits(m['zone'])} {names[1]} {self.digits(m['n'])}"

    def roman(self, m: re.Match[str]) -> Said:  # type: ignore[override]
        values = [{"I": 1, "V": 5, "X": 10}[sign] for sign in m["r"]]
        pairs = zip(values, [*values[1:], 0], strict=True)
        return f"{m['name']} {self.words(sum(-a if a < b else a for a, b in pairs))}"

    # Two numbers

    def span(self, first: str, last: str, half: int = 0, scale: str = "") -> str:
        a, b = value(first), value(last)
        if (b - a == 1 and b < 10 and not scale) or a == b:
            return f"{self.number(first, half)}-{self.number(last, half)}"
        return f"{self.number(first, half)}{scale}થી {self.number(last, half)}"

    def school_year(self, first: str, last: str) -> str | None:
        """A pair like "2018-19"."""
        if len(first) == 4 and len(last) == 2 and first.isdigit() and (int(first) + 1) % 100 == int(last):
            return f"{self.year(int(first))}-{self.words(int(last))}"
        return None

    def slash(self, m: re.Match[str]) -> Said:
        a, b, before = m["a"], m["b"], ahead(m.string, m.start())
        after = m.string[m.end() : m.end() + 35]
        near = before[-35:] + after
        decimals = {("1", "2"): "5", ("1", "4"): "25", ("3", "4"): "75"}.get((a, b))
        if m["whole"]:
            return self.number(f"{m['whole']}.{decimals}", 2) if decimals else None
        if DATE_AHEAD.search(before) and "." not in a and len(b) < 3 and (said := self.date(a, b, None)):
            return said
        if decimals:
            many = re.match(r" ?(?:ભાગના|લોકો|કલાકમાં|કલાકથી)", after)
            return self.part(decimals, after, "ા" if many else "ો")
        if b == "3" and a in {"1", "2"}:
            return f"{self.words(int(a))} તૃતીયાંશ"
        if YEAR_AHEAD.search(before) and len(a) == len(b) == 2 and int(b) == int(a) + 1:
            return f"{self.words(int(a))}-{self.words(int(b))}"
        padded = re.match(r"0\d$", b) or (a[0] == "0" and int(b) < 13)
        late = (
            a.isdigit()
            and 12 < int(a) < 32
            and int(b) < 13
            and not (HOUSE_AHEAD.search(before) or CRICKET.search(near))
        )
        if "." not in a and (padded or late or DAY_AFTER.match(after)) and len(b) < 3:
            said = self.date(a, b, None)
            if said:
                return said
        if (a, b) in {("26", "11"), ("9", "11")}:
            return f"{self.words(int(a))} અગિયાર"
        if CRICKET.search(near) and int(b) <= 10 and a.isdigit() and int(a) > int(b):
            return f"{self.words(int(b))} વિકેટે {self.words(int(a))}"
        full = int(b) in {20, 25, 30, 40, 50, 60, 70, 75, 80, 100, 200, 300, 500, 600, 700}
        if float(a) <= int(b) and (full or (b in {"5", "10"} and ("." in a or RATED.search(near)))):
            return f"{self.words(int(b))}માંથી {self.number(a)}"
        return self.school_year(a, b) or f"{self.number(a)} બાય {self.number(b)}"

    @staticmethod
    def part(decimals: str, after: str, vowel: str = "ો") -> str:
        """Half, a quarter or three quarters of a thing."""
        if decimals == "25":
            return "પા"
        return ("અડધ" if decimals == "5" else "પોણ") + ("ી" if FEMALE.match(after) else vowel)

    def fraction_sign(self, m: re.Match[str]) -> Said:
        decimals = {"½": "5", "¼": "25", "¾": "75"}[m[2]]
        if int(m[1] or 0):
            return self.number(f"{m[1]}.{decimals}", 2)
        return self.part(decimals, m.string[m.end() : m.end() + 15])

    def sizes(self, m: re.Match[str]) -> Said:
        """Read "10 x 12 ફૂટ" and "૧૦ ફૂટ x ૮ ફૂટ"."""
        out = []
        for number, unit in re.findall(rf"({NUM}) ?([^\d\s.xX×*]*)", m[0]):
            name = INCH_SIGNS.get(unit) or UNIT_NAMES.get(unit, unit)
            out.append(f"{self.number(number)} {name}".strip())
        return " બાય ".join(out)

    def sums(self, m: re.Match[str]) -> Said:
        names = {"+": "વત્તા", "x": "ગુણ્યા", "X": "ગુણ્યા", "×": "ગુણ્યા", "*": "ગુણ્યા", "÷": "ભાગ્યા", "/": "ભાગ્યા"}
        names |= {"=": "બરાબર"} | dict.fromkeys("-−–", "ઓછા")
        if "=" not in m[0]:
            names["+"] = "પ્લસ"
        return " ".join(names.get(part) or self.number(part) for part in re.findall(rf"{NUM}|[^\s\d]", m[0]))

    def rupees_and_paise(self, m: re.Match[str]) -> Said:
        whole, paise = m[1].split(".")
        return f"{self.number(whole)} રૂપિયા" + (f" {self.words(int(paise))} પૈસા" if int(paise) else "")

    # A number with money, a unit or nothing

    def quantity(self, m: re.Match[str]) -> Said:
        text, a, b, unit = m.string, m["a"], m["b"], (m["unit"] or "").replace(" ", "")
        currency, scale = m["before"] or m["after"], m["scale"]
        before, after = ahead(text, m.start()), text[m.end() : m.end() + 40]
        quote = unit in INCH_SIGNS and (m["gap"] or self.is_quoted(text, m.start(), unit))
        if quote or (unit in {"g", "h", "m", "V", "W", "w", "l"} and m["gap"] and re.match(r"[.&]", after)):
            bare = BARE.match(text, m.start())
            return (self.quantity(bare), bare.end()) if bare else None  # type: ignore[return-value]
        bare = not (currency or scale or unit)
        if bare and not b and a.isdigit():
            year = re.fullmatch(r"(?:19|20)\d\d", a) and not NUMBER_AHEAD.search(before)
            helpline = len(a) == 4 and HELPLINE_AFTER.match(after)
            amount = len(a) < 6 and (
                after.startswith((" રૂ", "રૂ")) or (a.endswith("00") and not NUMBER_AHEAD.search(before))
            )
            if helpline or (len(a) > 3 and not year and not amount and CODE_AHEAD.search(before)):
                return self.phone(a) if len(a) > 5 else self.digits(a)
            if len(a) > 6 and not a.endswith("000"):
                return self.phone(a)
        big = SCALES.get(scale, scale) or ""
        if scale == "L" and not currency:
            big = "લિટર"
        name = INCH_SIGNS.get(unit) or UNIT_NAMES.get(unit, unit)
        if big and big not in {"હજાર", "સો", "લિટર"}:
            half = 2
        else:
            half = int(bool(big or name in HALF_UNITS or (not unit and MEASURE.match(after))))
        said = self.number(a, half)
        if b:
            pair = self.pair(m, bare, before, after)
            if pair:
                return pair
            said = self.span(a, b, half, f" {SCALES[m['scale1']]}" if m["scale1"] else "")
        coins = ""
        if currency:
            coins, whole = self.coins(m, currency, big, after)
            said = whole or said
        said += (f" {big}" if big else "") + (" પ્લસ" if m["plus"] else "") + coins + (f" {name}" if name else "")
        if m["per"]:
            said += " મહિને" if PER[m["per"]] == "મહિને" else f" પ્રતિ {PER[m['per']]}"
        named = re.match(r" ?(?:રૂ|₹)", after) or RUPEES_AHEAD.search(before)
        if m["dash"] and "રૂપિયા" not in said and not named:
            said += " રૂપિયા"
        cold = name.startswith("ડિગ્રી") or re.match(r" ?(?:ડિગ્રી|ડીગ્રી)", after)
        if m["minus"] and (cold or MINUS_AHEAD.search(before)):
            said = f"માઇનસ {said}"
        return f"{said} પ્લસ" if m["plus2"] else said

    @staticmethod
    def is_quoted(text: str, at: int, sign: str) -> bool:
        """Whether the sign after a number closes a quote and is no inch or foot."""
        before = text[max(0, at - 300) : at].rpartition("\n")[2]
        if sign == '"':
            return quoted(before)
        return "“" in before if sign == "”" else sign == "'" and bool(re.search(r"‘|(?<!\S)'", before))

    def pair(self, m: re.Match[str], bare: bool, before: str, after: str) -> str | None:
        """Two numbers with a dash that are no range: a school year or a score."""
        a, b = m["a"], m["b"]
        if not bare:
            return None
        if value(a) > value(b):
            if len(a) == 4 and len(b) == 2 and a[0] in "12" and int(b) > int(a[2:]) + 1:
                return f"{self.year(int(a))}થી {self.words(int(b))}"
            return self.school_year(a, b) or f"{self.number(a)} {self.number(b)}"
        if YEAR_AHEAD.search(before) and len(a) == len(b) == 2 and int(b) == int(a) + 1:
            return f"{self.words(int(a))}-{self.words(int(b))}"
        time = re.match(r" ?(?:વાગ|દિવસ|કલાક|મેચ|મહિન|વર્ષ|ઓવર)", after)
        sets = value(b) < 8 and (re.search(r"\d-\d, ?$", before) or re.match(r", ?\d-\d(?!\d)", after))
        near = before[-30:] + after[:18]
        if value(a) < 20 and not time and (GAMES.search(near) or (sets and SPORT.search(before + after))):
            return f"{self.number(a)} {self.number(b)}"
        return None

    def coins(self, m: re.Match[str], currency: str, big: str, after: str) -> tuple[str, str]:
        """The name of the money, and the whole part of the number when the decimals are paise or cents."""
        name, a = MONEY[currency.rstrip(".:")], m["a"]
        if re.match(r" ?(?:રૂપિયા|રૂપીયા|ડોલર|ડૉલર|રૂ\.)", after) or RUPEES_AHEAD.search(ahead(m.string, m.start())):
            return "", ""
        alone = not (big or m["b"])
        if a == "1" and alone and name == "રૂપિયા" and not ENDING.match(after):
            return " રૂપિયો", ""
        if alone and name in {"રૂપિયા", "ડોલર"} and re.fullmatch(r"[\d,]+\.\d\d", a):
            whole, cents = a.split(".")
            small = "પૈસા" if name == "રૂપિયા" else "સેન્ટ"
            return f" {name}" + (f" {self.words(int(cents))} {small}" if int(cents) else ""), self.number(whole)
        return f" {name}", ""

    def money_in_words(self, m: re.Match[str]) -> Said:
        """Say "રૂા. એક લાખની" as "એક લાખ રૂપિયાની"."""
        return m[1] if re.match(r" ?રૂપ", m.string[m.end() : m.end() + 5]) else f"{m[1]} રૂપિયા"

    # Short forms

    def short(self, m: re.Match[str]) -> Said:
        return FULL_FORMS[m[0].replace(" ", "")]

    def weekday(self, m: re.Match[str]) -> Said:
        near = DAY_NEXT.match(m.string, m.end()) or DAY_BEFORE.search(ahead(m.string, m.start()))
        return DAYS[m[1]] if near else None

    def before_number(self, m: re.Match[str]) -> Said:
        if m[0] in {"સે", "ઉ", "ઉં", "ટે"}:
            return None
        return BEFORE_NUMBER[m[0].rstrip(".").replace(" ", "")]

    def steps(self) -> Iterable[Step]:
        return [*self.codes(), *self.dates(), *self.times(), *self.names(), *self.amounts(), *self.shorts()]

    def codes(self) -> list[Step]:
        """Addresses, telephones, number plates, sections of a law and verses."""
        return [
            (
                (
                    r"(?<![\w@])@\w+"
                    r"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|co|edu|app|io)(?![A-Za-z])(?:/\S*)?"
                ),
                lambda m: m[0],
            ),
            (r"(?<![\w*#])[*#][\d*#]*\d[\d*#]*#", self.dialled),
            (
                r"(?<![\w/])[A-Z]{1,5}(?:/[A-Z\d]{1,8}){2,}(?![\w/])",
                self.file_number,
            ),
            (
                r"(?<![\d.,-])\d{3,4}(?:[ -]\d{3,4}){2,4}(?!\d|[.,-]\d)",
                lambda m: self.phone(m[0]) if CODE_AHEAD.search(ahead(m.string, m.start())) else None,
            ),
            (r"(?<!\d)(?<!\d[/.])24 ?[x×X*/] ?7(?!\d)", lambda _: "ચોવીસે કલાક"),
            (r"\+91[ -]?((?:\d[ -]?){9}\d)(?!\d)", self.indian_phone),
            (r"\+(\d{1,3})((?:[ -]?\d{2,5}){2,5})(?!\d)", lambda m: f"પ્લસ {self.digits(m[1])}, {self.phone(m[2])}"),
            (
                (
                    r"(?<![\d₹$/-])(?<!\d[.,])(?:[6-9]\d{9}|[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}"
                    r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3}|\(?0\d{2,4}\)? ?[-– ] ?\d{6,8}|0\d{9,10}|1800(?:[ -]\d{2,4}){2,3}"
                    r"|\d{4} \d{4} \d{4})(?!\d|[.,]\d)"
                ),
                lambda m: self.phone(m[0]),
            ),
            (
                (
                    r"(?<![A-Za-z\d])(?P<state>[A-Z]{2})[ -]?(?P<zone>\d{1,2})[ -]?(?P<row>[A-Z]{1,3})[ -]?"
                    r"(?P<n>\d{4})(?!\d)"
                ),
                self.plate,
            ),
            (
                (
                    rf"(?<![{G}])(?P<state>જી\.? ?જે\.?)[ -]?(?P<zone>\d{{1,2}})[ -]?"
                    rf"(?P<row>[{OWN}][{OWN}.]{{0,9}})[ -]*"
                    r"(?P<n>\d{3,4})(?!\d)"
                ),
                self.plate,
            ),
            (rf"(?<=[{OWN}]) ?[-–] ?([1-9]\d{{2}} ?\d{{3}})(?![\d,.])", lambda m: f" {self.digits(m[1])}"),
            (
                rf"(?<![{G}])({LAW}[ :-]*)(\d+(?: ?, ?\d+)+)",
                lambda m: m[1].rstrip(" -:") + " " + ", ".join(self.words(int(n)) for n in re.findall(r"\d+", m[2])),
            ),
            (r"(?<![\d:.])\d{1,3} ?: ?\d{1,3}(?: ?[-–,] ?\d{1,3})*(?![\d:])", self.verse),
        ]

    def dates(self) -> list[Step]:
        day, year = r"(?P<d>\d\d?)", r"(?P<y>\d{4}|\d\d)"
        month_name = rf"(?P<month>{MONTH}{AFTER}|{ENGLISH_MONTH}\.?|(?:{either(SHORT_MONTHS)})(?:\.|(?= [12]\d{{3}})))"
        return [
            (
                (
                    rf"(?<!\d)(?<!\d[/.-]){day}[/.-](?P<m>\d\d?)[/.-]{year} ?(?:-|–|થી) ?(?P<d2>\d\d?)[/.-]"
                    r"(?P<m2>\d\d?)[/.-](?P<y2>\d{4}|\d\d)(?![\d/-])"
                ),
                self.date_range,
            ),
            (r"(?<!\d)(?<!\d[/.-])(?P<y>[12]\d{3})[-/](?P<m>\d\d)[-/](?P<d>\d\d)(?![\d/-])", self.full_date),
            (rf"(?<!\d)(?<!\d[/.-]){day} ?(?P<s>[/.-]) ?(?P<m>\d\d?) ?(?P=s) ?{year}(?![\d/-]|\.\d)", self.full_date),
            (
                (
                    rf"(?<!\d)(?<!\d[/.,:-]){day}(?: ?[-–] ?(?P<d2>\d\d?))?(?:st|nd|rd|th)?[ -]?{month_name}"
                    r"(?:(?:, ?| ?- ?| )?(?P<y>[12]\d{3})(?!\d))?"
                ),
                self.day_month,
            ),
            (
                (
                    rf"(?<![A-Za-z])(?P<month>{ENGLISH_MONTH}) {day}(?P<d2>(?!))?(?:st|nd|rd|th)?"
                    r"(?:,? (?P<y>[12]\d{3}))?(?![\d:])"
                ),
                self.day_month,
            ),
            (
                (
                    rf"(?<![{G}])(?P<month>{MONTH}|(?:{either(SHORT_MONTHS)})\.)[ -]"
                    rf"{day}(?P<d2>(?!))?(?:, ?|[ -])(?P<y>[12]\d{{3}})(?!\d)"
                ),
                self.day_month,
            ),
            (
                r"(?<![\d./-])\d{1,6}(?:/\d{1,6}){2,4}(?![\d/-])",
                lambda m: " બાય ".join(self.words(int(n)) for n in m[0].split("/")),
            ),
            (r"(?P<half>સુદી?|વદી?)[ -](?P<n>\d\d?)(?![\d.,:/-]\d|\d)", self.lunar_day),
        ]

    def times(self) -> list[Step]:
        """Newspapers write "10-30 કલાકે" too."""
        return [
            (rf"{ALONE}(?<!\d-){HOUR}[-=](?P<m>00|05|1[3-9]|[2-5]\d)(?= ?{OCLOCK})", self.time),
            (
                rf"{ALONE}(?<!\d-){HOUR}[-=](?P<m>00|15|30|45)(?![\d.,:/%-]| ?(?:[₹%]|રૂ|દિવસ|વર્ષ|મિનિટ|લોકો|ટકા))",
                lambda m: self.time(m) if PART_AHEAD.search(ahead(m.string, m.start())) else None,
            ),
            (
                (
                    rf"{ALONE}(?<!\d-){HOUR}(?:[:.](?P<m>[0-5]\d))?(?: ?(?P<half>[AaPp])\.?[Mm]\.?)? ?[-–] ?"
                    r"(?P<h2>2[0-4]|[01]?\d)(?:[:.](?P<m2>[0-5]\d))?"
                    r"(?: ?(?P<half2>[AaPp])\.?[Mm](?![A-Za-z])\.?)?(?![\d:%])"
                ),
                self.time_range,
            ),
            (rf"{ALONE}{HOUR}(?:[:.](?P<m>[0-5]\d))? ?(?P<half>[AaPp])\.?[Mm](?![A-Za-z])\.?", self.time),
            (
                r"(?<!\d)(?<!\d[:.])(\d\d?):([0-5]\d):([0-5]\d)(?![\d:])",
                lambda m: f"{self.words(int(m[1]))} કલાક {self.words(int(m[2]))} મિનિટ {self.words(int(m[3]))} સેકન્ડ",
            ),
            # The length of a video, stuck to the end of its title
            (
                r"(?m)(?<=[?!…])(\d\d?):([0-5]\d)$",
                lambda m: f"{self.words(int(m[1]))} મિનિટ" + (f" {self.words(int(m[2]))} સેકન્ડ" if int(m[2]) else ""),
            ),
            (rf"{ALONE}{HOUR}:(?P<m>[0-5]\d)(?![\d:])", self.clock_time),
            (rf"{ALONE}{HOUR}\.(?P<m>[0-5]\d)(?={RIDES})", self.time),
            (
                (
                    rf"(?<![{G}])(?P<when>(?:આજે|કાલે|પરમદિવસે|રોજ) ){HOUR}\.(?P<m>00|15|30|45)"
                    r"(?= (?:મળ|આવ|નીકળ|પહોંચ|ઊપડ|ઉપડ|શરૂ|ઊઠ|ઉઠ))"
                ),
                self.time,
            ),
            (rf"{ALONE}{HOUR}\.(?P<m>[0-5]\d)(?= ?{OCLOCK})", self.time),
            (rf"{ALONE}{HOUR}\.(?P<m>[0-5]\d)(?= ?થી (?:{DAY_PARTS})?\d\d?(?:\.[0-5]\d)?(?![\d%]))", self.time_of_day),
            (rf"{ALONE}{HOUR}\.(?P<m>[0-5]\d)(?![\d:/%]|[.,]\d)", self.time_of_day),
            (rf"{ALONE}{HOUR}\.(?P<m>00|15|30|45)(?= સુધી)", self.time),
            (r"(?<!\d)(?<!\d[:.])\d{1,3} ?: ?\d{1,3}(?![\d:])", self.ratio),
            (rf"{FREE}(\d+)\*(?![\d*])", lambda m: f"{self.number(m[1])} અણનમ"),
            (rf"{FREE}(\d[\d,]*\.\d\d) ?(?:રૂપિયા|રૂપીયા)", self.rupees_and_paise),
        ]

    def names(self) -> list[Step]:
        """Ordinals, names with English numbers and labels."""
        return [
            (
                (
                    rf"{FREE}(?P<n>\d{{1,4}})(?P<gap>-?)(?P<end>લ(?:ો|ી|ું|ા)|જ(?:ો|ી|ું|ા)|થ(?:ો|ું|ા)"
                    r"|થી(?= (?:મેચ|તારીખ|વાર|સદી|જાન|ફેબ|જુલ|ઓગ|સપ|ઓક|નવ|ડિ))|ઠ્?ઠ?(?:ો|ી|ું|ા)|મ(?:ો|ી|ું|ાં|ા))"
                    rf"(?=(?:{END})*(?![{G}]))(?!\.)"
                ),
                self.with_ending,
            ),
            (
                (
                    rf"{FREE}(?P<n>\d{{1,3}})(?P<gap> )(?P<end>લી|જી|થી(?= {MONTH}| સદી| તારીખ)|મ(?:ો|ી|ું|ાં|ા))"
                    rf"(?=(?:{END})*(?![{G}.]))"
                ),
                self.with_ending,
            ),
            (rf"{FREE}(\d{{1,3}})(?:st|nd|rd|th)(?![A-Za-z])", self.english_ordinal),
            (r"(?<![A-Za-z\d])(AB|[ABO])([+−-])(ve)?(?![\w+-])", self.signed_letter),
            (r"(?i)(?<![A-Za-z])covid[ -]*19(?!\d)", lambda _: "કોવિડ નાઇન્ટીન"),
            (r"(?<=કોવિડ)[ -]*19(?!\d)", lambda _: " નાઇન્ટીન"),
            (
                rf"(?P<gap>[ -]*)(?<!\d)(?P<n>\d\d?)(?!\d|[.,]\d|{END}? ?(?:%|ટકા|લાખ|હજાર|કલાક))",
                self.named,
            ),
            (rf"(?<![{G}\d.])(T|ટી|G|જી)[ -]?20(?!\d)", lambda m: ("ટી" if m[1] in "Tટી" else "જી") + " ટ્વેન્ટી"),
            (rf"(?<![{G}\d.,])([2-6])[ -]?(?:G|જી){AFTER}(?!\.)", lambda m: f"{ENGLISH[int(m[1])]} જી"),
            (r"(?<![\w.,])([234])-?[Dd](?![A-Za-z])", lambda m: f"{ENGLISH[int(m[1])]} ડી"),
            (r"(?<![\w.,])(14|18|22|24) ?[Kk](?= ?(?:ગોલ્ડ|સોન|gold|Gold))", lambda m: f"{self.words(int(m[1]))} કેરેટ"),
            (
                r"(?<![\w.,])([48])K(?= ?(?:વિડિયો|વીડિયો|ડિસ્પ્લે|ટીવી|TV|UHD|રિઝોલ્યુશન|રેકોર્ડિંગ|અલ્ટ્રા|સ્ક્રીન|HDR))",
                lambda m: f"{ENGLISH[int(m[1])]} કે",
            ),
            (r"(?<![A-Za-z\d.&])(?P<l>[A-Z]{1,2})(?:| ?[-–/] ?)(?P<n>\d{1,4})(?![\d.,:]\d|\d|[A-Za-z])", self.letters),
            (
                r"(?<![A-Za-z\d₹$])(?<!\d[.,/]|[₹$] )(?P<n>\d{1,4}) ?[-/]?(?P<l>[A-F])(?![A-Za-z\d.])",
                lambda m: f"{self.words(int(m['n']))} {LETTERS[m['l']]}",
            ),
            (
                r"(?<![A-Za-z\d])([A-Z])(\d)([A-Z])(?![A-Za-z\d])",
                lambda m: f"{LETTERS[m[1]]} {ENGLISH[int(m[2])]} {LETTERS[m[3]]}",
            ),
            (
                r"(?<![A-Za-z\d.])(\d)['′’] ?(\d\d?) ?(?:\"|”|″|''|’’)?(?![\d.])",
                lambda m: f"{self.words(int(m[1]))} ફૂટ {self.words(int(m[2]))} ઇંચ",
            ),
            (
                r"(?<![\d.])\d+(?:\.\d+){2,}(?!\d)",
                lambda m: " પોઇન્ટ ".join(self.words(int(n)) for n in m[0].split(".")),
            ),
            # "0-10-46", "9-10-11"
            (
                rf"{FREE}(?<!\d-)\d{{1,3}}(?:-\d{{1,3}}){{2,}}(?![\d-])",
                lambda m: " ".join(self.words(int(n)) for n in m[0].split("-")),
            ),
        ]

    def amounts(self) -> list[Step]:
        """Sums, sizes, fractions and everything that is counted."""
        return [
            (rf"{FREE}{NUM}(?: ?[+−×÷*xX/–-] ?{NUM}){{1,9}} ?= ?(?:{NUM})?", self.sums),
            (rf"{FREE}\d+(?: ?[+÷] ?\d+)+(?![\d-])", self.sums),
            (
                rf"{FREE}{NUM}{SIZE}(?: ?[xX×*] ?{NUM}{SIZE})+(?!\d)",
                self.sizes,
            ),
            (
                (
                    r"(?<![\dA-Za-z])(?<!\d[.,/-])(?:(?P<whole>\d{1,2}) )?(?P<a>\d{1,4}(?:\.\d+)?) ?/ ?"
                    r"(?P<b>\d{1,4})(?![\d/]|[.,]\d)"
                ),
                self.slash,
            ),
            (r"(?:(?<!\d)(\d+) ?)?([½¼¾])", self.fraction_sign),
            (
                (
                    r"(?P<name>પ્રકરણ|ભાગ|વિભાગ|ખંડ|અધ્યાય|સેમેસ્ટર|યુનિટ|તબક્કો|ફેઝ|પાર્ટ|વર્ગ|ટાઇપ"
                    r"|શિડ્યુલ|અનુસૂચિ|ગ્રેડ|યુદ્ધ|પેપર)[ -]"
                    r"(?P<r>X?(?:IX|IV|V?I{1,3}|V|X))(?![A-Za-z])"
                ),
                self.roman,
            ),
            (rf"{FREE}(?=[\d₹$€£¥૱URIrર−–-]){QUANTITY}", self.quantity),
        ]

    def shorts(self) -> list[Step]:
        """Short forms and signs."""
        dotted = [word for word in SHORTS if word.endswith(".")]
        whole = [word for word in SHORTS if not word.endswith(".")]
        numbers = [*range(1, 100), *range(200, 1000, 100)]
        names = {self.words(n) for n in numbers} | {*SPELLINGS, "એકસો", "સો", "દોઢ", "અઢી", "સવા", "સાડા", "પોણા"}
        named = either(names | {scale for scale in SCALES if re.fullmatch(f"[{OWN}]+", scale)})
        return [
            (r"(?:^|(?<=\n))લી\. ?(?!\d)", lambda _: "લિખિતંગ "),
            (rf"(?<![{G}\d])લી\.", lambda m: "લિમિટેડ" if FIRM_AHEAD.search(ahead(m.string, m.start())) else None),
            (rf"(?:₹|(?<![{G}.])ર[ૂુૃ]ા?\.) ?((?!સોન)(?:{named})(?: (?!સોન)(?:{named}))*){AFTER}", self.money_in_words),
            (rf"[₹૱](?! ?\d)|(?<![{G}.])ર[ૂૃ]ા?\.(?! ?\d)", lambda _: "રૂપિયા"),
            (rf"(?<![{G}.])કિ\.(?= ?રૂ)", lambda _: "કિંમત"),
            (rf"(?<![{G}.])મિ\.(?= ?[{OWN}])", lambda _: "મિસ્ટર"),
            (rf"(?<![{G}.])તા\.(?! ?ક\.)", self.date_or_district),
            (rf"(?<=[,(] )રહે\.(?= ?[{OWN}])|(?<=[,(])રહે\.(?= ?[{OWN}])", lambda _: "રહેવાસી"),
            (
                rf"(?<![{G}.])(?:{either(PLACES)})(?= ?(?:ભારત|ગુજરાત|પ્રદેશ|કોરિયા|આફ્રિકા|અમેરિકા|ઝોન|બંગાળ|યુનિ))",
                lambda m: PLACES[m[0]],
            ),
            (rf"(?<![{G}.])(?:મો|ફો)\.(?=[ :]*(?:[+\d:]|$))", lambda m: "મોબાઇલ" if m[0][0] == "મ" else "ફોન"),
            (rf"(?<![{G}.])પ્રા\.(?! ?લ)", lambda _: "પ્રાથમિક"),
            (
                rf"(?<![{G}.\d/@])(?:{either(dotted)})(?![A-Za-z@])|(?<![{G}.\d/@])(?:{either(whole)}){AFTER}",
                self.short,
            ),
            (
                rf"(?:(?<![{G}])(?:{either(BEFORE_NUMBER)})|(?<=[{OWN}])નં)(?:\.|(?=[: -]? ?\d))(?=[ :-]*[+\d])",
                self.before_number,
            ),
            (
                rf"(?<![{G}])(?:{either(m for m in SHORT_MONTHS if m not in {'જાન', 'નવે'})})\.",
                lambda m: MONTHS[SHORT_MONTHS[m[0][:-1]] - 1],
            ),
            (rf"(?<![{G}.])સં\.(?= ?\d{{4}})", lambda _: "સંવત"),
            (rf"(?<=રૂપિયા) ?/ ?(?=(?:{either(PER)})(?![{G}]))", lambda _: " પ્રતિ "),
            (
                rf"(?<=\d )(દિવસ|કલાક|વખત|વાર) ?/ ?(?=(?:અઠવાડિયું|અઠવાડિયા|સપ્તાહ|મહિનો|મહિના|વર્ષ)(?![{G}]))",
                lambda m: f"{m[1]} પ્રતિ ",
            ),
            (r"(?<=%)-(?=\d)", lambda _: "થી "),
            (rf"(?<![{G}])({DAY})\.", self.weekday),
            (rf"(?<= )વિ\.(?= [{G}])", lambda _: "વિરુદ્ધ"),
            (rf"(?<![{G}.\d])(?:{either(LONE_UNITS)}){AFTER}", lambda m: UNIT_NAMES[m[0].replace(" ", "")]),
            (r"#(?=\d)", lambda _: "નંબર "),
            (rf"(?<![\w&])#(?=[{G}])", lambda _: "હેશટેગ "),
            (r"(?<=\d )[x×](?= \d)", lambda _: "ગુણ્યા"),
            (r"(?<=\s)\+(?=\s)", lambda _: "પ્લસ"),
            (r"(?<=\s)=(?=\s)", lambda _: "બરાબર"),
            (r"\d+", lambda m: self.digits(m[0]) if len(m[0]) > 4 or m[0][0] == "0" else self.words(int(m[0]))),
            (
                rf"(?<=[{OWN}]) ?[-–] ?(?=\d\d? ?{MONTH})",
                lambda m: "થી " if MONTH_AHEAD.search(ahead(m.string, m.start())) else None,
            ),
            (rf"(?<=[{G}])[-–](?=\d)", lambda _: " "),
        ]

    def indian_phone(self, m: re.Match[str]) -> Said:
        grouped = re.search(r"\d{3}[ -]\d", m[1])
        return f"પ્લસ નવ એક, {self.phone(m[1] if grouped else re.sub(r'[ -]', '', m[1]))}"

    @staticmethod
    def date_or_district(m: re.Match[str]) -> Said:
        after = m.string[m.end() : m.end() + 20]
        return "તારીખ" if re.match(rf"[ :.-]*\d| ?(?:{MONTH}|થી|સુધી)", after) else "તાલુકો"
