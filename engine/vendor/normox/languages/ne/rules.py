"""Nepali: tables tell the numbers, the words around tell dates (Bikram Sambat first), times, money and codes."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, SHORTS, MONEY, PER_WHAT, SCALES = (DATA[name] for name in ("units", "shorts", "money", "per", "scales"))
# Unicode has the short vowels of a spelling reform that was taken back, Hindi names for 10⁹ and 10¹¹, and for 10¹³
# the name of 10¹⁷.
RESPELLED = DATA["respelled"]
ENGLISH, ENGLISH_ORDINALS = DATA["english"], DATA["english_ordinals"]
FIRST = {1: "पहिलो", 2: "दोस्रो", 3: "तेस्रो", 4: "चौथो", 6: "छैटौँ", 9: "नवौँ"}
KING = {2: "द्वितीय", 3: "तृतीय", 4: "चतुर्थ", 5: "पञ्चम", 6: "षष्ठ", 7: "सप्तम", 8: "अष्टम", 9: "नवम", 10: "दशम"}
BS = ["वैशाख", "जेठ", "असार", "साउन", "भदौ", "असोज", "कात्तिक", "मंसिर", "पुस", "माघ", "फागुन", "चैत"]
AD = ["जनवरी", "फेब्रुअरी", "मार्च", "अप्रिल", "मे", "जुन", "जुलाई", "अगस्ट", "सेप्टेम्बर", "अक्टोबर", "नोभेम्बर", "डिसेम्बर"]
MONTH = (
    r"(?:[बव]ै?शा[खष]|जे[ठष]्?ठ?|असार|आषाढ|साउन|श्रावण|भदौ|भाद्र|असोज|आश्विन|का(?:त्ति|र्ति|ति)क|मंसिर|मङ्सिर|पु[सष]|पौष"
    r"|माघ|फा(?:गु|ल्गु)[नण]|चै(?:त्र|त)|जनवरी|फे(?:ब्रु|ब्रुव)अ?री|मार्च|[अए]प्रिल|मे|जुन|जुलाई|अग(?:स्ट|स्त|ष्ट)"
    r"|से?प्टे?म्बर|अक्टोबर|नोभेम्बर|डिसेम्बर)"
)
# Python's \w lacks the vowel signs.
L = r"\u0900-\u0963\u0970-\u097f"
W = rf"\w{L}"
B, E = rf"(?<![{W}])", rf"(?![{W}])"
S = " ?"
DASH = f"{S}[-–—−~]{S}"
N = r"(?:\d{1,3}(?:,\d{2,3}){0,6},\d{3}(?!\d)|\d+)(?:\.\d+)?"
FREE = rf"(?<![\w.,/:-])(?<![{L}])"
# Endings that grow together with the word before; other words get a space.
ENDING = (
    r"(?:मा|को|का|की|कै|ले|लाई|लाइ|बाट|देखि|सम्म|तिर|तर्फ|भन्दा|सँग|सङ्ग|नै|मै|पछि|अघि|भित्र|मध्ये|समेत|सहित|द्वारा|बीच|हरू|हरु"
    rf"|टा|बाटै|देखिकै|जस्तो|जति){{1,3}}{E}"
)
ENDED = re.compile(ENDING)
SCALE = (
    r"(?:सय|हजार|लाख|करोड|अर्?ब|खर्ब|मिलियन|बिलियन|(?:lakhs?|lac|crore|cr|[mM]illion|[bB]illion|bn|mn|[kK])(?![A-Za-z]))"
)
AMOUNT = rf"{N}(?:{S}{SCALE}(?:{S}\d+{S}{SCALE}){{0,6}})?"
RUPEE = r"(?:ने\.? ?र[ुू]|र[ुू]|N?[Rr][Ss]|NPR|NRS|RS)[.:]?"
RUPEES = "रुपैयाँ"


def one_of(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def unit_end(unit: str) -> str:
    if unit[-1] in '%٪°℃℉‰"″”.':
        return ""
    if unit[-1] in "²³" or unit[-1].isascii():
        return r"(?![A-Za-z\d])"
    return f"(?:{E}|(?={ENDING}))"


FOREIGN = rf"(?:{one_of(MONEY)})\.?"
UNIT = "(?:" + "|".join(re.escape(u) + unit_end(u) for u in sorted(UNITS, key=len, reverse=True)) + ")"
PER = rf"{S}/{S}(?:{one_of(PER_WHAT)}){E}"
# Without a number or a name behind them these are ends of sentences or letters of a list.
NEEDS = {
    "न.": r"(?= ?\d)",
    "No.": r"(?= ?\d)",
    "no.": r"(?= ?\d)",
    "इ.": rf"(?= ?[{L}]{{2}})",
    "ई.": rf"(?= ?[{L}]{{2}})",
    "मो.": r"(?=[ :]*\+?\d)",
    "आव": r"(?= ?\d)",
    "पृ": r"(?= ?\d)",
}


def short_form(short: str) -> str:
    """A blank may stand after a dot, and one without a last dot may have an ending."""
    if short[-1] == ".":
        return re.escape(short[:-1]).replace(r"\.", r"\. ?") + r"\." + NEEDS.get(short, "")
    ends = rf"(?:(?![{W}@/]|\.\w)|(?={ENDING}))"
    return re.escape(short).replace(r"\.", r"\. ?") + ends + NEEDS.get(short, "")


SHORT = rf"(?<![{W}.@/])(?:" + "|".join(short_form(s) for s in sorted(SHORTS, key=len, reverse=True)) + ")"
# Names of Latin letters: "के.पी. ओली", "एम.बी.बी.एस.".
LETTER = (
    r"(?:ए|ब[ीि]|स[ीि]|ड[ीि]|ई|इ|एफ|ज[ीि]|एच|आ[ईइ]|जे|के|एल|एम|एन|ओ|प[ीि]|क्य[ूु]|आर|एस|ट[ीि]|य[ूु]|भ[ीि]"
    r"|डब्ल?्?य?[ूु]|एक्स|वा[ईइ]|जेड)"
)
HALF_AFTER = re.compile(
    rf"{S}(?:{SCALE}|केजी|किलो|kg|KG|Kg|लिटर|ltr|[lL](?!\w)|घण्टा|घन्टा|hrs?(?!\w)|hours?(?!\w)|वर्ष|महिना|दिन|कप|चम्चा|तोला|रोपनी|आना"
    r"|बिघा|कट्ठा|माना|किलोमिटर|कि\.? ?मि|km)"
)
COUNTED = re.compile(
    rf"{S}(?:जना|वटा|ओटा|टा|गोटा|दिन|पटक|चोटि|महिना|वर्ष|बर्ष|हप्ता|घण्टा|घन्टा|मिनेट|मिनट|मान्छे|साथी|हजार|लाख|सय|करोड|अर्ब|बजे|गते|पिस"
    rf"|प्रतिशत|%|मेगावाट|किलोमिटर|डिग्री|[kK]|रुपैयाँ|रुपैया|रूपैयाँ|डलर|किलो|केजी|मिटर|फिट|फुट|{UNIT})"
)
KITCHEN = re.compile(rf"{S}(?:कप|चम्चा|चिया|केजी|किलो|kg|लिटर|भाग|माना|tsp|tbsp|cup|इन्च|इञ्च|पाथी|तोला|हिस्सा|ग्लास)")
CODE = re.compile(
    r"(?i)(?:otp|ओ ?टी ?पी|ओटिपी|पिन|\bpin\b|कोड|code|पासवर्ड|password|खाता|a/c|account|नागरिकता|\bpan\b|प्यान|पान नं|दर्ता"
    r"|रसिद|रोल|roll|symbol|सिम्बोल|\bid\b|आई ?डी|आइडी|ट्र्?याकिङ|लाइसेन्स|पासपोर्ट|passport|चेक नं|चलानी|हटलाइन|hotline"
    r"|टोल ?फ्री|imei|सिरियल|मिटर नं|फोन|phone|सम्पर्क|मोबाइल|मो\.|भेरिफिकेसन|ना\.? ?प्र\.? ?नं|मिटिङ|meeting"
    r"|(?:टिकट|ticket|अर्डर|order|बुकिङ|booking|बिल|ट्रान्जेक्सन|transaction"
    r"|बीमालेख|पोलिसी) ?(?:नं|न\.|नम्बर|no|number))[^\d।!?\n]{0,22}$"
)
# Numbers of the ambulance, the fire engine and the like.
HELPLINE = re.compile(
    r"(?i)(?:हटलाइन|हेल्पलाइन|हेल्प लाइन|hotline|helpline|एम्बुलेन्स|दमकल|वारुणयन्त्र|डायल|टोल ?फ्री)[^\d।!?\n]{0,22}$"
)
SCORE = re.compile(
    r"टेनिस|भलिबल|फुटबल|म्याच|पेनाल्टी|टाइब्रेक|हरा|जित|विजय|पराजि|बराबरी|स्कोर|score|गोल|अग्रता|सेट|सिरिज|खेल|नतिजा"
)
DAY = r"(?:बिहानै?|विहान|दिउँसो|दिउसो|साँझ|बेलुका|बेलुकी|राति|राती|रात|मध्यरात|भोलिपल्ट|मध्याह्न)"
DAYPART = re.compile(rf"{DAY}[ ,]*(?:को |करिब |लगभग )?$")
TIME_WORD = re.compile(r"(?:समय|बजेदेखि|बजे देखि|छुट्ने|प्रसारण|खुल्ने)[ :-]*$")
# "वडा अध्यक्ष क. बाम बहादुर"
COMRADE = re.compile(
    r"(?:अध्यक्ष|सचिव|नेता|नेतृ|सदस्य|इन्चार्ज|संयोजक|प्रमुख|प्रवक्ता|मन्त्री|कोषाध्यक्ष"
    r"|सहिद|शहीद|कार्यकर्ता|सेक्रेटरी|प्रतिनिधि) $"
)
# "०७९ वैशाख", "३ चैत ०८०", "०७४ को चुनाव"
YEAR_AFTER = re.compile(rf"{S}(?:साल|{ENDING}|{MONTH})|\)")
YEAR_BEFORE = re.compile(rf"{MONTH}(?: \d\d?(?: गते)?)?,? ?$")
NUMBERED = re.compile(r"(?i)(?:नं\.?|न\.|नम्बर|no\.?|कोड|code)[ :]*$")
GUESSED = re.compile(r"(?:प्रति|मूल्य|भाउ|दर|लगभग|करिब|झन्डै|झण्डै|अन्दाजी)[^\d।\n]{0,12}$")
BS_NEAR = re.compile(r"(?:वि\. ?सं?\.?|बि\. ?सं?\.?|विसं|जन्म|गते|साल)[^\d]{0,15}$")
COLD = re.compile(r"(?:तापक्रम|तापमान|न्यूनतम|अधिकतम|माइनस|शून्य|ऋण|temp\w*)[^\d।\n]{0,20}$")
CLOCK_AFTER = re.compile(rf"[{L}]| (?:मा|को|का|देखि|सम्म|बाट|तिर|नै|पछि|अघि)(?![{L}])|\s*(?:$|[।,.!?)\n-])")
DEVICE = re.compile(rf"{B}(?:iPhone|iphone|आईफोन|आइफोन|Galaxy|Windows|PS|iOS|Android) ?$")
# "बोइङ ७३७-८०० विमान"
MODEL = re.compile(rf"(?i){B}(?:बोइ[ङं]ग?|boeing|एयरबस|airbus|ए|नोकिया|nokia) ?$")
BOOK = (
    "मत्ती|मर्कूस|मर्कुस|लूका|लुका|यूहन्ना|युहन्ना|प्रेरित|रोमी|कोरिन्थी|गलाती|एफिसी|फिलिप्पी|कलस्सी|थेसलोनिकी|तिमोथी|तीतस|हिब्रू|याकूब"
    "|पत्रुस|प्रकाश|उत्पत्ति|प्रस्थान|लेवी|गन्ती|व्यवस्था|यहोशू|न्यायकर्ता|शमूएल|राजा|इतिहास|भजन|हितोपदेश|उपदेशक|यशैया|यर्मिया|इजकिएल"
    "|दानिएल|होशे|मीका|जकरिया|मलाकी|कुरान|कुरआन|सूरा|सुरा"
)
VERSE = re.compile(rf"{B}(?:{BOOK})[{L}]*[ :]*$")
SIGNS_SAID = {"+": "जोड", "-": "घटाउ", "–": "घटाउ", "÷": "भाग", "/": "भाग", "=": "बराबर"}
ROMAN = {"I": 1, "V": 5, "X": 10}
PLATE = r"(च|प|ख|ज|क|झ|ह|Cha|Pa|PA|CHA)"
AP = r"(?P<half{0}>[AaPp])(?:\.[Mm]\.?|[Mm]\b)"


def after(m: re.Match[str], what: str | re.Pattern[str]) -> re.Match[str] | None:
    return re.compile(what).match(m.string, m.end())


def before(m: re.Match[str]) -> str:
    return ahead(m.string, m.start())


def whole(number: str) -> int:
    return int(number.split(".", maxsplit=1)[0].replace(",", ""))


def near(a: int, b: int) -> bool:
    """Whether two numbers are a guess and no range: "१०-१५ जना" is "दस पन्ध्र जना"."""
    fives = a % 5 == 0 and b % 5 == 0 and a < b <= 2 * a and b <= 100
    return b == a + 1 or (b == a + 2 and (a == 2 or a >= 8)) or fives


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:बिहान|दिउँसो|बेलुका|बेलुकी|साँझ|राति|अपराह्न)[^\\s\\d]*"
TO_WORD, HOURLY = "देखि", "बस|रेल|उडान|फ्लाइट|शो"
WEEKDAYS = "सोम|मंगल|मङ्गल|बुध|बिही|शुक्र|शनि|आइत"
MONTH_SHORTS = {
    "जन": "जनवरी",
    "फेब्रु": "फेब्रुअरी",
    "अप्रि": "अप्रिल",
    "अग": "अगस्ट",
    "सेप्टे": "सेप्टेम्बर",
    "अक्टो": "अक्टोबर",
    "नोभे": "नोभेम्बर",
    "डिसे": "डिसेम्बर",
}
ENGLISH_MONTHS = [
    "जनवरी", "फेब्रुअरी", "मार्च", "अप्रिल", "मे", "जुन", "जुलाई", "अगस्ट", "सेप्टेम्बर", "अक्टोबर", "नोभेम्बर", "डिसेम्बर",
]  # fmt: skip
LATIN_MONTH = (
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\.?"
)


def named(month: str) -> str:
    return ENGLISH_MONTHS["JanFebMarAprMayJunJulAugSepOctNovDec".index(month[:3]) // 3]


class Rules(Steps):
    signs = {0x966 + digit: str(digit) for digit in range(10)}  # noqa: RUF012

    def prepare(self, text: str) -> str:
        """Old fonts turned into Unicode badly leave "÷" and "र" for "/", "९…०" for brackets and "¥" for "र्‍"."""
        text = re.sub(r"(?<! ) {2,}(र|एन्ड) +| (र|एन्ड) {2,}", lambda m: f" {m[1] or m[2]} ", super().prepare(text))
        text = re.sub(r"(?<=\d)ः(?=\d)|(?<=\d) [:ः] ?(?=\d\d बजे)|(?<=, \d\d) : (?=[0-5]\d(?!\d))", ":", text)
        text = re.sub(r"[\u200c\u200d]+(?=\.)", "", text)
        text = re.sub(r"(?<=\d), (?=000(?!\d))", ",", text)
        text = re.sub(r"(?<=\d)÷(?=\d{1,6}(?!\d| ?=))|(?<=\d{4})र(?=\d{2,4}(?!\d))", "/", text)
        text = re.sub(rf"(?<![\d{W}.,/-])9([{L}]{{2,}}(?: [{L}]+){{0,4}})0(?![\d{W}])", r"(\1)", text)
        return self.known_forms(re.sub(rf"(?<=[{L}])¥(?=[यह])", "र्\u200d", text))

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
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:फिट|फुट|मि|से|इन्च)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:फिट|फुट|मि|से|इन्च|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 बाइ ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!फिट|फुट|मि|से|इन्च|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0900-\u097f]{2,}\.?(?: [\u0900-\u097f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:रु|रू)\.?)? ?\d)"
                ),
                r"\1 गुणा ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹|(?:रु|रू)\.? ?\d)|(?<=[\u0900-\u097f]) ?= ?(?=(?:₹|(?:रु|रू)\.?)? ?\d)", " बराबर "),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 मिटर"),
            (r"(?i)(?<=news) ?18(?![\w%]|[.,:/]\d)", " एटिन"),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 फिट"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(m[1])} एक्स"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 इन्च"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"एक्स {self.english(m[1])}"),
            (r"(?<=राति )00:(?=[0-5]\d(?![\d:]))", "12:"),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(m[2])}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(m[1])} N {self.english(m[2])}"),
            (r"(?<![\w-])([BGP])2([BCGP])(?!\w)", r"\1 टु \2"),
            # "2.45" before hours is two and three quarters
            (r"(?<![\w.,:/-])(\d\d?)\.15(?= ?(?:घण्टा|घन्टा))", r"सवा \1"),
            (r"(?<![\w.,:/-])(\d\d?)\.30(?= ?(?:घण्टा|घन्टा))", r"\1.5"),
            (r"(?<![\w.,:/-])(\d\d?)\.45(?= ?(?:घण्टा|घन्टा))", lambda m: f"पौने {int(m[1]) + 1}"),
            (rf"(?<![\w.,:/-])([1-9]\d?)\.50?(?= ?{TO_WORD} [\d.]+ ?(?:लाख|करोड))", r"\1½"),
            # A Nepali month has more days than twelve, a month after such a day is one of ours
            (
                r"(मिति[ :-]{0,3})(1[3-9]|2\d|3[01])[./](0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)",
                lambda m: f"{m[1]}{m[2]} {ENGLISH_MONTHS[int(m[3]) - 1]}",
            ),
            (
                rf"(?:(?<=\d)(\.)|(?<![A-Za-z\d])){LATIN_MONTH} (\d\d?),? (?=(?:19|20)\d\d(?!\d))",
                lambda m: f"{'. ' * bool(m[1])}{m[3]} {named(m[2])} ",
            ),
            (rf"(?<![\w.,:/-])(\d\d?) {LATIN_MONTH}(?![A-Za-z])", lambda m: f"{m[1]} {named(m[2])}"),
            # Days without a year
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:बजे))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|प्रतिशत|कि|लाख|करोड|रु|डिग्री|मि(?!नेट)|से))"
                ),
                r"\1:\2",
            ),
            (
                rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:को|वाला|वाली))? (?:{HOURLY}))",
                r"\1:\2",
            ),
            # Short names of months and weekdays
            (
                rf"(?<![\u0900-\u097f.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0900-\u097f])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0900-\u097f])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1बार", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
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
            (
                r"(?<![\w-])([A-Z]{2}[ -]?\d{1,2}[ -]?[A-Z]{1,3})[ -]?(\d{4})(?![\w]|[.,]\d)",
                lambda m: f"{m[1]} {self.digits(m[2])}",
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
            (r"(?<=\d) ?(?:KMPH|[Kk]mph)(?!\w)", " km/h"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def is_ending(self, text: str, at: int, said: str) -> bool:
        return bool(ENDED.match(text, at)) and not is_latin_end(said)

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """An ending that a step says itself grows together with the word before it too: "५० हजार-६० हजार"."""
        return [
            place._replace(said=place.said[1:]) if re.match(" (?:देखि|भन्दा) ", place.said) else place
            for place in super().joined(text, places)
        ]

    # Numbers.

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        if number >= 10**15:
            return self.digits(str(number))
        return " ".join(RESPELLED.get(word, word) for word in super().count(number, table).split())

    def digits(self, number: str) -> str:
        return " ".join(self.count(int(digit)) for digit in number if digit.isdigit())

    def grouped(self, number: str) -> str:
        """A long number, digit by digit with small rests: 4-3-3 for a mobile, 3-4 for a line at home."""
        size = len(number)
        cuts = {10: (4, 3, 3), 7: (3, 4), 9: (3, 3, 3), 6: (6,), 5: (5,)}.get(size, (4,) * -(-size // 4))
        out, at = [], 0
        for cut in cuts:
            out.append(self.digits(number[at : at + cut]))
            at += cut
        return ", ".join(out)

    def number(self, written: str, *, half: bool = False) -> str:
        units, _, rest = written.replace(",", "").partition(".")
        if rest and half and rest in {"5", "50"}:
            return self.half(int(units))
        if rest:
            return f"{self.count(int(units))} दशमलव {self.digits(rest)}"
        if len(units) > 2 and units[0] == "0":
            return self.digits(units)
        return self.count(int(units))

    def half(self, number: int) -> str:
        return {0: "आधा", 1: "डेढ", 2: "अढाई"}.get(number) or f"साढे {self.count(number)}"

    def year(self, written: str) -> str:
        number = int(written)
        return self.count(number, "%spellout-numbering-year" if 1100 <= number <= 1999 else "%spellout-cardinal")

    def ordinal(self, number: int) -> str:
        said = FIRST.get(number)
        if said:
            return said
        said = self.count(number)
        return said + ("ौँ" if "क" <= said[-1] <= "ह" else "औँ")

    def english(self, number: str) -> str:
        return ENGLISH[int(number)] if int(number) < len(ENGLISH) else self.count(int(number))

    def amount(self, written: str) -> str:
        """Words of "२ करोड ५० लाख", "1.5 lakh" and "25k"."""
        big = bool(re.search(SCALE, written))
        parts = re.findall(rf"({N})|([^\W\d]+(?:[{L}\w]*))", written)
        return " ".join(self.number(number, half=big) if number else SCALES.get(word, word) for number, word in parts)

    def pair(self, a: str, b: str) -> str:
        """Words of "५०-६० लाख", one guess, and of "५००-१०००", a range."""
        x, y = (whole(re.match(r"[\d,]+", side)[0]) for side in (a, b))
        guess = a.isdigit() and re.search(SCALE, b) and "." not in b and (near(x, y) or y == x + 2)
        return f"{self.amount(a)}{'' if guess else 'देखि'} {self.amount(b)}"

    def between(self, a: str, b: str) -> str:
        guess = "." not in a + b and near(whole(a), whole(b))
        return f"{self.number(a)}{'' if guess else 'देखि'} {self.number(b)}"

    # Steps: each gets a place and gives its words, or None to leave it to the later ones.

    def _money(self, m: re.Match[str]) -> Said:
        name = MONEY.get((m["sign"] or "").rstrip("."), RUPEES)
        a, b = m["a"], m["b"]
        if not b and re.fullmatch(r"[\d,]+\.\d\d", a) and name != "येन":
            units, part = a.split(".")
            small = "पैसा" if RUPEES in name else "सेन्ट"
            said = f"{self.number(units)} {name}" + (f" {self.count(int(part))} {small}" if int(part) else "")
        else:
            said = f"{self.pair(a, b) if b else self.amount(a)} {name}"
        return said + self.per(m["per"])

    def per(self, written: str | None) -> str:
        return f" प्रति {PER_WHAT[written.strip(' /')]}" if written else ""

    def _date(self, m: re.Match[str]) -> Said:
        first = m["y"] is not None
        y, a, b = (m["y"], m["m"], m["d"]) if first else (m["y2"], m["m2"], m["d2"])
        year, month, day = int(y), int(a), int(b)
        if month > 12 and day <= 12:
            month, day = day, month
        if not (1 <= month <= 12 and 1 <= day <= 32):
            return None
        told = year >= 2000 and BS_NEAR.search(before(m)) and "सन्" not in before(m)
        if year > 2030 or len(y) == 3 or day == 32 or told or m[0].endswith("गते"):
            return f"{self.count(year)} साल {BS[month - 1]} {self.count(day)} गते"
        if first:
            return f"{self.year(y)} {AD[month - 1]} {self.count(day)}"
        return f"{self.count(day)} {AD[month - 1]} {self.year(y)}"

    def _two_years(self, m: re.Match[str]) -> Said:
        a, between, b = m[1], m[2], m[3]
        if len(b) == 4 and between in "-–—":
            return None
        if len(a) == len(b) == 3 and b[0] == "0" and int(b) > int(a) + 1 and between in "-–":
            return f"{self.count(int(a))}देखि {self.count(int(b))}"
        if (int(a) + 1) % 100 == int(b) % 100 and len(b) > 1:
            return f"{self.year(a)} {self.year(b)}"
        if len(a) == 4 and between in "/।" and 1 <= int(b) <= 12 and 2031 <= int(a) < 2100:
            return f"{self.count(int(a))} साल {BS[int(b) - 1]}"
        return None

    def _short_year(self, m: re.Match[str]) -> Said:
        told = YEAR_BEFORE.search(before(m)) or after(m, YEAR_AFTER)
        if not told or NUMBERED.search(before(m)):
            return None
        return " " * (m[0] != m[1]) + self.count(int(m[1]))

    def clock(self, hour: int, minute: int, half: str = "") -> str:
        """The words of a time, which end in "बजे" or "मिनेट"."""
        part = ""
        if hour in {0, 24}:
            return f"राति {self.clock(12, minute)}"
        if half and hour <= 12:
            at = hour % 12 + 12 * (half in "pP")
            parts = ((4, "राति"), (12, "बिहान"), (16, "दिउँसो"), (20, "बेलुका"), (24, "राति"))
            part = next(name for end, name in parts if at < end) + " "
        if 1 <= hour <= 12 and minute in {15, 30, 45}:
            said = {15: f"सवा {self.count(hour)}", 30: self.half(hour), 45: f"पौने {self.count(hour % 12 + 1)}"}[minute]
            return f"{part}{said} बजे"
        if minute:
            return f"{part}{self.count(hour)} बजेर {self.count(minute)} मिनेट"
        return f"{part}{self.count(hour)} बजे"

    def _time(self, m: re.Match[str]) -> Said:
        hour, minute = int(m["h"]), int(m["m"] or 0)
        half, baje, ma = m["half"] or "", m["baje"], m["ma"]
        if hour > 24 or minute > 59 or not (m["m"] or half):
            return None
        daypart = DAYPART.search(before(m))
        if m["sep"] == ".":
            quarter = ma and minute % 15 == 0 and hour < 13
            told = daypart or (TIME_WORD.search(before(m)) and not after(m, rf"{S}सेकेन्ड"))
            if not (baje or half or told or quarter) or after(m, rf"{S}(?:{UNIT}|{SCALE})"):
                return None
        if m["m"] and re.search(r"(?:अनुपात|ratio)[ :]*$", before(m)):
            return None
        if after(m, rf"{S}(?:घण्टा|घन्टा|hrs?|hours?)"):
            return self.half(hour) if minute == 30 else f"{self.count(hour)} घण्टा {self.count(minute)} मिनेट"
        if m["sep"] == ":" and not baje and (unit := after(m, rf"{S}(?:मिनेट|मिनट){E}")):
            return f"{self.count(hour)} मिनेट {self.count(minute)} सेकेन्ड", unit.end()
        said = self.clock(hour, minute, "" if daypart else half)
        return said + "मा" * (said.endswith("मिनेट") and bool(ma or (baje and not after(m, CLOCK_AFTER))))

    def _times(self, m: re.Match[str]) -> Said:
        a, b = int(m["h"]), int(m["h2"])
        halves, minutes = (m["half"], m["half2"]), (m["m"], m["m2"])
        if a > 24 or b > 24 or not (m["baje"] or halves[1] or all(minutes)):
            return None
        if int(minutes[0] or 0) > 59 or int(minutes[1] or 0) > 59:
            return None
        dotted = "." in m[0].upper().replace(".M", "")
        if dotted and not (m["baje"] or any(halves) or DAYPART.search(before(m)) or TIME_WORD.search(before(m))):
            return None
        if not any(minutes) and not any(halves):
            return f"{self.count(a)}{'' if b == a + 1 else 'देखि'} {self.count(b)} बजे"
        told = DAYPART.search(before(m))
        if halves[1] and not halves[0] and not any(minutes) and a < b < 12:
            first = self.clock(a, 0, "" if told else halves[1]).removesuffix(" बजे")
            return f"{first}{'' if b == a + 1 else 'देखि'} {self.count(b)} बजे"
        first = self.clock(a, int(minutes[0] or 0), "" if told else halves[0] or "")
        second = self.clock(b, int(minutes[1] or 0), halves[1] or "")
        return f"{first}देखि {second}" + ("" if after(m, f"{S}(?:सम्म|मा)") else "सम्म")

    def _day_times(self, m: re.Match[str]) -> Said:
        """Read "बिहान ९–साँझ ६"."""
        if not DAYPART.search(before(m)):
            return None
        (first, second), day = (self._day_time(m[side]) for side in (1, 3)), m[2]
        if not (first and second):
            return None
        return f"{first}देखि {day} {second}" + ("" if after(m, f"{S}(?:सम्म|मा)") else "सम्म")

    def _day_time(self, written: str) -> str:
        hour, minute = (int(part) for part in (*re.findall(r"\d+", written), 0)[:2])
        return self.clock(hour, minute) if 1 <= hour <= 24 and minute < 60 else ""

    def _hours(self, m: re.Match[str]) -> Said:
        """Tell a time of the day, "२०७८, १३:३५:०० मा प्रकाशित", from how long a race took."""
        hour, minute, second = (int(part) for part in re.findall(r"\d+", m[0]))
        if minute > 59 or second > 59:
            return None
        if hour < 24 and re.search(r"(?:\d{4}|\d[-/]\d\d?|गते|बार)[, |T-]*$", before(m)):
            said = self.clock(hour, minute)
            return said + "मा" * (said.endswith("मिनेट") and bool(m["ma"]))
        parts = ((hour, "घण्टा"), (minute, "मिनेट"), (second, "सेकेन्ड"))
        return (
            " ".join(f"{self.count(value)} {unit}" for value, unit in parts if value) + (" मा" if m["ma"] else "")
            or None
        )

    def _verse(self, m: re.Match[str]) -> Said:
        if not VERSE.search(before(m)):
            return None
        verses = self.number(m[2]) + (f"देखि {self.number(m[3])}" if m[3] else "")
        return f"{self.number(m[1])} {verses}"

    def _ratio(self, m: re.Match[str]) -> Said:
        plain = after(m, r"[^\d]{0,8}अनुपात") or re.search(r"(?:ISO|आईएसओ|आइएसओ)[ :-]*$", before(m))
        between = "" if plain else "अनुपात "
        return f"{self.number(m[1])} {between}{self.number(m[2])}"

    def _span(self, m: re.Match[str]) -> Said:
        a, b = m["a"], m["b"]
        x, y = float(a.replace(",", "")), float(b.replace(",", ""))
        if (a[0] == "0" and len(a) > 1 and "." not in a) or after(m, f"{S}="):
            return None
        near_by = f"{before(m)[-45:]} {m.string[m.end() : m.end() + 30]}"
        if len(a) == 4 and x < 2000 and x > 1700 and len(b) == 2:
            return f"{self.year(a)}देखि {self.number(b)}"
        most = 40 if "सेट" in near_by else 20
        if x >= y or MODEL.search(before(m)) or (y < most and SCORE.search(near_by) and not after(m, COUNTED)):
            return f"{self.number(a)} {self.number(b)}"
        years = [1700 < value < 2100 and len(side) == 4 for value, side in ((x, a), (y, b))]
        if all(years) or re.search(MONTH + " $", before(m)):
            first, second = (
                self.year(side) if is_year else self.number(side) for side, is_year in zip((a, b), years, strict=False)
            )
            return f"{first}देखि {second}"
        if after(m, f"{S}गते"):
            return f"{self.number(a)}{'' if y == x + 1 else 'देखि'} {self.number(b)}"
        if "." not in a + b and y == x + 2 and after(m, S + SCALE):
            return f"{self.number(a)} {self.number(b)}"
        return self.between(a, b)

    def _slash(self, m: re.Match[str]) -> Said:
        a, b = int(m[1]), int(m[2])
        gate, padded = after(m, f"{S}गते"), m[1][0] == "0"
        dated = gate or padded or re.search(r"मिति[ :]*$", before(m))
        two_days = gate and b == a + 1 and not padded
        if dated and not two_days and 1 <= a <= 12 and 1 <= b <= 32:
            return f"{BS[a - 1]} {self.count(b)}{'' if gate else ' गते'}"
        common = (a, b) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)}
        thing = common and after(m, rf"\)? [{L}]") and not after(m, COUNTED)
        if after(m, KITCHEN) or thing:
            if (a, b) == (1, 2):
                return "आधा"
            if b in {3, 4} and a < b:
                return f"{self.count(a)} {'तिहाइ' if b == 3 else 'चौथाइ'}"
        wickets = b <= 10 < a and re.search(r"विकेट|ओभर|रन", m.string[max(0, m.start() - 80) : m.end() + 80])
        guess = (after(m, COUNTED) or GUESSED.search(before(m))) and a < b
        if guess or wickets or (b == a + 1 and a > 3) or (a == b and a != 6):
            return f"{self.count(a)} {self.count(b)}"
        # "७७/०८३" is a number and the year of its book.
        second = self.count(b) if re.fullmatch(r"0[4-9]\d", m[2]) else self.number(m[2])
        return f"{self.number(m[1])} बाइ {second}"

    def _danda(self, m: re.Match[str]) -> Said:
        """Read "१५।१६ प्रतिशत", where the full stop stands for a slash."""
        a, b = int(m[1]), int(m[2])
        return f"{self.count(a)} {self.count(b)}" if a < b and near(a, b) and after(m, COUNTED) else None

    def _helpline(self, m: re.Match[str]) -> Said:
        return self.digits(m[0]) if HELPLINE.search(before(m)) and not after(m, COUNTED) else None

    def _land(self, m: re.Match[str]) -> Said:
        names = ("रोपनी", "आना", "पैसा", "दाम")
        sizes = [(size, name) for size, name in zip(m.groups(), names, strict=True) if float(size)]
        return " ".join(f"{self.number(size)} {name}" for size, name in sizes) or None

    def _code(self, m: re.Match[str]) -> Said:
        if not CODE.search(before(m)):
            return None
        return ", ".join(self.grouped(p) if len(p) > 4 else self.digits(p) for p in re.findall(r"\d+", m[0]))

    def _dial(self, m: re.Match[str]) -> Said:
        names = {"*": "स्टार", "#": "ह्यास"}
        return " ".join(names.get(part) or self.digits(part) for part in re.findall(r"\d+|[*#]", m[0]))

    def _phone(self, m: re.Match[str]) -> Said:
        plus, number = "प्लस " if m[0][0] == "+" else "", m[0].lstrip("+")
        if number.startswith("977"):
            rest = number[3:].strip(" -")
            parts = [re.sub(r"\D", "", rest)] if rest[0] == "9" else re.findall(r"\d+", rest)
            return f"{plus}नौ सात सात, " + ", ".join(map(self.grouped, parts))
        if re.match(r"9[678]", number) and not plus:
            return self.grouped(re.sub(r"\D", "", number))
        return plus + ", ".join(self.grouped(part) for part in re.findall(r"\d+", number))

    def _with_unit(self, m: re.Match[str]) -> Said:
        written, a, b = m["unit"], m["a"], m["b"]
        if (written == "in" and after(m, r" \w")) or (written in {"v", "G", "w"} and after(m, r" \d")):
            return None
        if written in {'"', "”"} and self._is_quoted(m):
            return None
        unit = UNITS[written]
        if written in {"मि.", "मि"} and whole(a) >= 100:
            unit = "मिटर"
        minus = "माइनस " if m["minus"] else ""
        half = unit in {"केजी", "किलोग्राम", "लिटर", "घण्टा", "वर्ष", "किलोमिटर"}
        said = self.between(a, b) if b else self.number(a, half=half)
        return f"{minus}{said} {unit}{self.per(m['per'])}"

    def _is_quoted(self, m: re.Match[str]) -> bool:
        """Whether the quote after a number closes one that was opened before it."""
        line = before(m).rpartition("\n")[2]
        return line.count("“") > line.count("”") or line.count('"') % 2 == 1

    def _minus(self, m: re.Match[str]) -> Said:
        """Tell "तापक्रम -५", which is below zero, from the ward "धरान -१६" and the name "कोभिड -१९"."""
        named = re.search(rf"[{W}] $", before(m)) and not (COLD.search(before(m)) or after(m, " ?डिग्री"))
        return ("" if named else "माइनस ") + self.number(m[1])

    def _roman(self, m: re.Match[str]) -> Said:
        values = [ROMAN[sign] for sign in m[2]]
        number = sum(-v if values[i + 1 : i + 2] > [v] else v for i, v in enumerate(values))
        return m[1] + self.count(number)

    def _king(self, m: re.Match[str]) -> Said:
        if m[3]:
            return m[3] + ENGLISH[{"II": 2, "III": 3, "IV": 4}[m[4]]]
        values = [ROMAN[sign] for sign in m[2]]
        number = sum(-v if values[i + 1 : i + 2] > [v] else v for i, v in enumerate(values))
        return m[1] + (KING.get(number) or self.count(number))

    def _after_dash(self, m: re.Match[str]) -> Said:
        said = (self.digits if len(m[1]) > 4 else self.number)(m[1])
        return f"देखि {said}" if re.search(rf"\d{COUNTED.pattern}$", before(m)) else f" {said}"

    def _model(self, m: re.Match[str]) -> Said:
        if not re.search(rf"{B}[A-Za-z]+$", before(m)):
            return None
        return self.digits(m[0]) if m[0].isdigit() and (len(m[0]) > 3 or m[0][0] == "0") else self.number(m[0])

    def _more(self, m: re.Match[str]) -> Said:
        """Tell "५००+ जना", more than that, from the age "१८+"."""
        if thing := after(m, rf"{S}(जना|वटा|वर्ष|दिन|घण्टा|प्रतिशत|%){E}"):
            return f"{self.number(m[1])} {thing[1].replace('%', 'प्रतिशत')}भन्दा बढी", thing.end()
        plus = m[1] in {"13", "16", "18", "21"} or not after(m, rf" [{W}]")
        return self.number(m[1]) + (" प्लस" if plus else "भन्दा बढी")

    def _calc(self, m: re.Match[str]) -> Said:
        parts = re.findall(rf"({N})|([^\d\s])", m[0])
        return " ".join(self.number(number) if number else SIGNS_SAID.get(sign, "गुणा") for number, sign in parts)

    def _numbering(self, m: re.Match[str]) -> Said:
        named = re.search(r"(?:नं\.?|नम्बर|No\.?) ?$", before(m))
        return " " if named else "नम्बर "

    def _short(self, m: re.Match[str]) -> Said:
        said = re.sub(r"\. (?=\S)", ".", m[0])
        return SHORTS.get(m[0]) or SHORTS[said]

    def _letters(self, m: re.Match[str]) -> Said:
        """Letters of a name such as "के.पी. ओली"; the last dot stays when it ends the text."""
        said = " ".join(re.findall(r"[^. ]+", m[0]))
        return said + "." * (m[0][-1] == "." and not after(m, r" ?[^\s]"))

    def _plain(self, m: re.Match[str]) -> Said:
        written = m[0]
        if written.isdigit():
            if written[0] == "0" and len(written) > 1 and after(m, f"{S}साल"):
                return self.count(int(written))
            if len(written) == 4 and 1700 <= int(written) <= 1999 and not after(m, COUNTED):
                return self.year(written)
            if len(written) >= 8 and not written.endswith("000"):
                return self.grouped(written)
        if written == "1" and (one := after(m, rf"{S}(?:वटा|ओटा|टा){E}")):
            return "एउटा", one.end()
        if written == "2" and (two := after(m, rf"{S}टा{E}")):
            return "दुइटा", two.end()
        return self.number(written, half=bool(after(m, HALF_AFTER)))

    def _fraction(self, m: re.Match[str]) -> Said:
        if m[2] == "½":
            return self.half(int(m[1] or 0))
        said = {"¼": "एक चौथाइ", "¾": "तीन चौथाइ", "⅓": "एक तिहाइ", "⅔": "दुई तिहाइ"}[m[2]]
        return f"{self.count(int(m[1]))} {said}" if m[1] else said

    def steps(self) -> Iterable[Step]:
        count, number, digits, english = self.count, self.number, self.digits, self.english
        parts = "भाग|अध्याय|चरण|खण्ड|परिच्छेद|कक्षा|अनुसूची|तह|श्रेणी|फेज|Phase|Part|Chapter|Class|Grade|Section|Paper|पेपर"
        clock, clock2 = AP.format(""), AP.format("2")
        return [
            # Files, names of accounts and tags stay.
            (
                (
                    r"(?<![\w.-])[\w-]+(?:\.[\w-]+){0,5}\.(?:com|org|net|np|gov|edu|io|info|pdf|jpg|png|docx?|xlsx?|mp4)\b(?:/\S*)?"
                    r"|(?<!\w)@[^\W\d]\w*|#[^\W\d]\S*"
                ),
                lambda m: m[0],
            ),
            (r"\*[*#]?\d[\d*]{0,40}#", self._dial),
            (rf"{FREE}24 ?[/x×*] ?7(?![\d/])", lambda _m: "चौबीसै घण्टा"),
            (rf"{FREE}(?:(10) ?)?\+ ?2(?![\d.,]|{S}[=+])", lambda m: ("टेन " if m[1] else "") + "प्लस टु"),
            # Telephones.
            (
                (
                    rf"{FREE}[+]?977[- ]?(?:9\d{{9}}|9\d{{3}}[- ]\d{{3}}[- ]?\d{{3}}|9\d{{4}}[- ]\d{{5}}"
                    r"|9\d{2}[- ]\d{7}|\d{1,2}[- ]?\d{6,7})(?!\d)"
                ),
                self._phone,
            ),
            (rf"{FREE}\+\d[\d -]{{7,14}}\d(?!\d)", self._phone),
            (
                (
                    r"(?<![\d.])(?:9[678]\d{8}|9[678]\d{2}[- ]\d{3}[- ]?\d{3}|9[678]\d{3}[- ]\d{5}"
                    r"|9[678]\d[- ]\d{7}|9[678]\d\d-\d{6})(?!\d|[.,]\d)"
                ),
                self._phone,
            ),
            (rf"{FREE}\(?0\d{{1,2}}\)?[- ]?\d{{6,7}}(?:{S}[/,]{S}\d{{6,7}}){{0,5}}(?!\d)", self._phone),
            (rf"{FREE}1[68]\d\d[- ]\d\d[- ]\d{{5}}(?!\d)", self._phone),
            (rf"{FREE}(\d+)-(\d{{1,2}})-(\d)-(\d(?:\.\d+)?)(?![\d-])", self._land),
            (rf"{FREE}\d\d-\d\d-\d\d-\d{{4,6}}(?!\d)", lambda m: ", ".join(digits(p) for p in m[0].split("-"))),
            (rf"{FREE}(\d)['′’] ?(\d\d?)(?:[\"″”]|'')", lambda m: f"{number(m[1])} फिट {number(m[2])} इन्च"),
            (
                r"(?<![\d.])\d+(?:\.\d+){3,}(?!\d)|(?<=[vV])\d+(?:\.\d+)+",
                lambda m: " दशमलव ".join(number(part) for part in m[0].split(".")),
            ),
            (rf"(?<![\d{W}.])\.\d+(?![\d.])", lambda m: f"शून्य दशमलव {digits(m[0])}"),
            (
                (
                    rf"{FREE}\d{{4,}}(?:[-/ ]\d+){{0,8}}(?![\d.,]*\d|{S}(?:रु|जना|वटा))"
                    rf"|{FREE}\d+(?:[-/]\d+){{2,8}}(?!\d)|{FREE}0\d{{2,}}(?!\d)"
                    rf"|{FREE}\d{{2,3}}(?: \d{{2,4}}){{2,4}}(?! ?\d|[.,/:-]\d|{COUNTED.pattern})"
                ),
                self._code,
            ),
            (rf"{FREE}1(?!00(?!\d))\d{{2,3}}(?![\d/]|[.,:-]\d)", self._helpline),
            # Dates and years.
            (
                (
                    rf"{FREE}(?:(?P<y>[12]\d{{3}}|0[4-9]\d)(?P<s>{S}[-/.।|]{S})(?P<m>\d\d?)(?P=s)(?P<d>\d\d?)"
                    rf"|(?P<d2>\d\d?)(?P<s2>{S}[-/]{S}|\.)(?P<m2>\d\d?)(?P=s2)(?P<y2>[12]\d{{3}}))(?![\d/])(?:{S}गते)?"
                ),
                self._date,
            ),
            (rf"{FREE}([12]\d{{3}}|0[4-9]\d)([/।–-])([12]\d{{3}}|\d{{1,3}})(?![\d/।-]\d|\d)", self._two_years),
            (rf"(?:(?<=[{L}])[-–—]|{FREE})(0[4-9]\d)(?!\d|[.,/:-]\d)", self._short_year),
            (rf"{FREE}(\d{{1,3}})।(\d{{1,3}})(?!\d|[।.,/:-]\d)", self._danda),
            # Money comes before times: "रु. 7.30" is no hour.
            (
                (
                    rf"(?<![A-Za-z{L}])(?P<sign>(?!{RUPEE}){FOREIGN}|{RUPEE}){S}(?P<a>{AMOUNT})"
                    rf"(?:{S}[/।.]?[-–]{{1,2}}(?=[\s,।)]|$)|{S}/[-=]|(?:{DASH}|/(?=\d)|{S}देखि{S})(?:{RUPEE}|{FOREIGN})?{S}(?P<b>{AMOUNT})(?:{S}/[-=])?)?"
                    rf"(?:{S}(?:रुपैयाँ|रुपैया|रुपियाँ|रूपैयाँ))?(?P<per>{PER})?"
                ),
                self._money,
            ),
            (
                (
                    rf"{FREE}(?P<a>{AMOUNT})(?:{DASH}(?P<b>{AMOUNT}))?{S}(?:(?P<sign>US\$|[$€£₹¥]|(?:USD|EUR|AUD|GBP|INR|QAR|AED)(?![A-Za-z]))|[/।][-=–]"
                    rf"|(?:र[ुू]|N?[Rr][Ss]|NPR)(?![{W}])\.?)(?P<per>{PER})?"
                ),
                self._money,
            ),
            # Times.
            (rf"{FREE}(\d{{1,3}}):(\d{{1,3}})(?:[-–](\d{{1,3}}))?(?![\d:])", self._verse),
            (
                (
                    rf"{FREE}(?P<h>\d\d?)(?:[:.](?P<m>\d\d))?(?:{S}{clock})?(?:{S}बजे)?(?:{DASH}| to )(?P<h2>\d\d?)"
                    rf"(?:[:.](?P<m2>\d\d))?(?![\d/]|[.,:]\d)(?:{S}{clock2})?(?P<baje>{S}(?:बजे|baje))?"
                ),
                self._times,
            ),
            (
                rf"{FREE}(\d\d?(?:[:.]\d\d)?)(?:{S}बजे)?{DASH}({DAY}) (\d\d?(?:[:.]\d\d)?)(?![\d/]|[.,:]\d)(?:{S}बजे)?",
                self._day_times,
            ),
            (rf"{FREE}\d{{1,3}}:\d\d:\d\d(?!\d)(?P<ma>{S}मा{E})?", self._hours),
            (
                (
                    rf"{FREE}(?P<h>\d\d?)(?:(?P<sep>[:.])(?P<m>\d\d))?(?![\d:]|\.\d)(?:{S}{clock})?(?P<baje>{S}(?:बजे|baje))?"
                    rf"(?P<ma>{S}(?:मा|ma){E})?"
                ),
                self._time,
            ),
            (rf"{FREE}(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)(?![\d:])", self._ratio),
            (rf"{FREE}{N}(?:{S}[+x×X*÷/–-]{S}{N}){{1,9}}{S}={S}(?:{N})?", self._calc),
            # Ordinals.
            (rf"{FREE}(\d{{1,5}}){S}-?(?:औ[ँं]?|ौ[ँं]|अौ[ँं])(?![ािीुूेैोौ])", lambda m: self.ordinal(int(m[1]))),
            (
                rf"{FREE}(\d{{1,3}})(?:st|nd|rd|th|ST|ND|RD|TH){E}",
                lambda m: (after(m, " [A-Za-z]") and ENGLISH_ORDINALS.get(m[1])) or self.ordinal(int(m[1])),
            ),
            (rf"{FREE}([1-4]){S}(?:लो|(?:स्)?रो|थो){E}", lambda m: self.ordinal(int(m[1]))),
            (rf"{FREE}1{S}ली{E}", lambda _m: "पहिली"),
            (rf"{FREE}(\d+) 1/2(?![\d/])", lambda m: self.half(int(m[1]))),
            (r"(?:(?<![\d.,/])(\d+) ?)?([½¼¾⅓⅔])", self._fraction),
            (r"(लाख|हजार|करोड) लि\.", lambda m: f"{m[1]} लिटर"),
            # Plates of cars.
            (
                rf"{FREE}(\d\d)-(\d{{2,3}}) ?{PLATE} ?(\d{{4}})(?!\d)",
                lambda m: f"{digits(m[1])}, {digits(m[2])} {m[3]} {digits(m[4])}",
            ),
            (
                rf"{B}(बा|बाग्मती|प्र|ना|लु|को|मे|ग|ज|स|भे|Ba|BA)[. ]*(\d{{1,3}})[. ]*{PLATE}[. ]*(\d{{1,4}})(?!\d)",
                lambda m: f"{m[1]} {number(m[2])} {m[3]} {digits(m[4])}",
            ),
            # English names with a number.
            (rf"{B}([2-6]|10)[Gg](?! ?\d){E}", lambda m: f"{english(m[1])} जी"),
            (rf"{FREE}([3-6]) ?जी{E}", lambda m: f"{english(m[1])} जी"),
            (rf"{B}([248])K{E}", lambda m: f"{english(m[1])} के"),
            (rf"{B}([23])-?D{E}", lambda m: f"{english(m[1])} डी"),
            (rf"{B}(?:T|टी)[- ]?20(?:I)?{E}", lambda _m: "टी ट्वान्टी"),
            (rf"{B}MP([34]){E}", lambda m: f"एमपी {english(m[1])}"),
            (rf"{B}A([345]){E}", lambda m: f"ए {english(m[1])}"),
            (rf"{B}i([3579]){E}", lambda m: f"आई {english(m[1])}"),
            (r"(?<=[\w ])\d{1,2}(?![\d.])", lambda m: english(m[0]) if DEVICE.search(before(m)) else None),
            (rf"((?:{parts})[ -]?)([IVX]+){E}", self._roman),
            (rf"{B}([{L}]{{2,}} )([IVX]{{2,}}|V){E}|(?<![A-Za-z])([A-Za-z]{{2,}} )(II|III|IV){E}", self._king),
            # Numbers with a unit and pairs of numbers.
            (
                rf"{FREE}({N}){S}[xX×*]{S}({N})(?:{S}[xX×*]{S}({N}))?",
                lambda m: " बाइ ".join(number(side) for side in m.groups() if side),
            ),
            (
                rf"{FREE}(\d+)°{S}(\d\d?)['′’](?:{S}(\d\d?)[\"″”])?",
                lambda m: f"{number(m[1])} डिग्री {number(m[2])} मिनेट" + (f" {number(m[3])} सेकेन्ड" if m[3] else ""),
            ),
            (
                (
                    rf"(?P<minus>(?<![^\s(])[-−–](?=\d))?(?:{FREE}|(?<=[-−–]))(?P<a>{N})(?:(?:{S}{UNIT})?{DASH}(?P<b>{N}))?"
                    rf"{S}(?P<unit>{UNIT})(?P<per>{PER})?"
                ),
                self._with_unit,
            ),
            (rf"(?<![^\s(])[-−–]({N})(?![\d/-])", self._minus),
            (rf"{FREE}(?P<a>{N}){DASH}(?P<b>{N})(?![\d/-]|\.\d)", self._span),
            (rf"{FREE}(\d{{1,5}}){S}/{S}(\d{{1,5}})(?![\d/])", self._slash),
            # What the pairs above have left: "१२०/८० mmHg", "१२ x १५ ft", "५० रुपैयाँ/केजी".
            (
                rf"(?<=\d){S}(?P<unit>{UNIT})",
                lambda m: (
                    f" {UNITS[m['unit']]}" if m["unit"] == "%" or (len(m["unit"]) > 1 and m["unit"] != "in") else None
                ),
            ),
            (PER, lambda m: self.per(m[0]) if re.search(rf"\d ?[{L}]{{2,}}$", before(m)) else None),
            (rf"{FREE}\d{{1,2}}(?:,\d{{1,2}})+(?![\d,/-])", lambda m: ", ".join(number(n) for n in m[0].split(","))),
            (rf"{FREE}({N})\+(?!{S}\d)", self._more),
            (rf"{FREE}([12]\d\d0)'?s{E}", lambda m: f"{self.year(m[1])}को दशक"),
            (rf"{FREE}(\d0)['’]?s{E}", lambda m: f"{count(int(m[1]))}को दशक"),
            (rf"#(?=\d)|№{S}", self._numbering),
            # "A4", "NP12345", "SS2".
            (rf"(?<=[A-Za-z])\d+(?:\.\d+)?{E}(?!\.\d)", self._model),
            # A ward or a name before the hyphen: "पोखरा-८", "COVID-19".
            (
                rf"(?<=[A-Za-z{L}])(?:[-–—]| ?[-–—] ?(?=\d+ (?:का|की|मा|बस्ने|स्थित|घर|निवासी)))(\d+)(?![\d.,]*\d|[-/]\d)",
                self._after_dash,
            ),
            (r"(?<![\d.])\d+(?:\.\d+){2}", lambda m: " दशमलव ".join(number(part) for part in m[0].split("."))),
            (
                r"(?<=[^\W\d])\+(?= |$)",
                lambda m: "भन्दा बढी" if re.search(rf"\d{COUNTED.pattern}$", before(m)) else None,
            ),
            (r" ?× ?(?=\d)", lambda _m: " बाइ "),
            (r"(?<=\d) ?\+ ?(?=\d)", lambda _m: " जोड "),
            (rf"(?<=[{W}./)-]) \+ (?=[{W}(])", lambda _m: " प्लस "),
            (rf"(?<=[{W}]) ?= ?(?=\d)", lambda _m: " बराबर "),
            (r"(?<![\w.~])~ ?(?=\d)", lambda _m: "लगभग "),
            # Short forms and numbers alone.
            (rf"(?<=\d) ?न\.(?= ?[{L}])", lambda _m: " नम्बर"),
            (SHORT, self._short),
            (
                rf"(?<![{W}.]){LETTER}(?:\. ?{LETTER}){{1,6}}(?:\. ?एड)?(?:\.(?![{W}])|(?=[ .,।]|$|{ENDING}))",
                self._letters,
            ),
            (rf"{B}(ब[ीि]|एम)\. ?एड(?:\.|{E})", lambda m: f"{m[1]} एड"),
            # "क.विपिन" is a comrade, "क. परिचय" is the first part of a list.
            (rf"(?<=[{L}] )क\.(?=[{L}]{{3}})", lambda _m: "कमरेड "),
            (rf"(?<= )क\. ?(?=[{L}]{{2}})", lambda m: "कमरेड " if COMRADE.search(before(m)) else None),
            (N, self._plain),
            (
                rf"(?<=\d){SCALE}|(?<=\d )(?:lakhs?|lac|crore|[mM]illion|[bB]illion){E}",
                lambda m: SCALES.get(m[0].lower(), m[0]),
            ),
            (r"(?<=[^\W\d]) ?% ?", lambda _m: " प्रतिशत "),
        ]


def is_latin_end(said: str) -> bool:
    return said[-1:].isascii() and said[-1:].isalpha()
