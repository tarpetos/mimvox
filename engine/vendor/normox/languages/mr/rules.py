"""Marathi: halves and quarters have words of their own, and a case ending bends the unit in front of it."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead, quoted
from mimvox_normalizer.steps import Steps, is_letter
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.steps import Said, Step

    Match = re.Match[str]

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
# The words of units and money, and those that change: for one, for many, and both in front of a case ending.
FORMS, UNITS, MONEY = DATA["forms"], DATA["units"], DATA["money"]
PER, SCALES, SHORTS, BEFORE, SHORT_MONTHS = (
    DATA[name] for name in ("per", "scales", "shorts", "before_number", "months")
)
MONTHS = json.loads((Path(__file__).parent / "cldr.json").read_text("utf-8"))["months"]


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# Letters of the script. The danda, which ends a sentence, is not one.
D = r"\u0900-\u0963\u0970-\u097f\u200c\u200d"
W = rf"A-Za-z0-9{D}"
START, END = rf"(?<![{W}])", rf"(?![{W}])"
# A short form starts here, also right after a title: "प्रा.डॉ.".
FREE = rf"(?:(?<![{W}.])|(?<=प्रा\.)|(?<=डॉ\.)|(?<=मा\.)|(?<=श्री\.)|(?<=सौ\.))"
NB, NE = r"(?<!\d)(?<!\d[.,:/])", r"(?!\d|[.,:/]\d)"
# "१,०७७७१" lacks a comma.
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d{1,2},\d{5}(?![\d,])|\d+)(?:\.\d+)?"
TO = r" ?(?:-|–|—|ते|to) ?"

# Case endings behind a number, written apart or together. Those of STICK are no words of their own.
STICK, LOOSE, GLUED = set(DATA["endings"]["stick"]), DATA["endings"]["loose"], DATA["endings"]["glued"]
UNBENT = {"ही", "च", "सुद्धा"}
# "पर्यंतच", "मध्येही". Apart from the number "लाच" and "नीच" are words.
LOOSE = LOOSE + [word + more for word in LOOSE if word not in STICK for more in ("च", "ही")]
AFTER_ORDINAL = LOOSE + GLUED
GLUED = AFTER_ORDINAL + [word + more for word in STICK for more in ("च", "ही")]
STICK |= {word + more for word in STICK for more in ("च", "ही")}
ENDING = rf"(?=(?:{either(GLUED)}){END})"
SUF = rf"(?:(?P<sp> ?)(?P<suf>(?:(?<= )(?:{either(LOOSE)})|(?<! )(?:{either(GLUED)}))){END})?"

MONTH = (
    r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    rf"|Nov(?:ember)?|Dec(?:ember)?)\b\.?|(?:{either(m for m in SHORT_MONTHS if m[0] > 'z')})\.)"
)
UNIT = rf"(?:{either(UNITS)})(?![A-Za-z\d²³])"
PERS = rf"(?: ?/ ?(?P<per>{either(PER)}){END})?"
SCALE = rf"(?: ?(?P<scale>{either(SCALES)})(?:(?P<bent>ां|ा|ं)(?=[{D}]))?(?![A-Za-z\d]))"
MONEYS = rf"(?:(?:{either(MONEY)})(?![A-Za-z])(?:(?<=\.)|(?![{D}])|{ENDING}))"
SIGNED = rf"(?:(?<![{W}])(?<!\d )(?P<cur>{either(set(MONEY) - {'/-', 'रुपये', 'रूपये'})}) ?)"
SPAN = rf"(?P<a>{NUM})(?:{TO}(?P<b>{NUM}))?"
CLOCK = r"(?P<h>\d{1,2})(?:(?P<dot>[:.])(?: (?=\d\d ?(?:वाज|वा\.)))?(?P<mi>\d\d))?"

# In front of these "2.5" is "अडीच" and not "दोन पॉइंट पाच".
HALVES = re.compile(
    r" ?(?:टक्के|टक्क|किलो|लिटर|ली|तास|वर्ष|महिन|दिवस|एकर|हेक्टर|पट|फूट|फुट|इंच|मीटर|टन|क्विंटल|अंश|डिग्री|ग्रॅम|चमच|कप|वाट"
    r"|मिनिट|गुंठ|मैल|तोळ|षटक)"
)
QUARTERS = re.compile(r" ?(?:किलो(?!मीटर)|लिटर|तास|एकर|वाट|कप|चमच|टन|तोळ|पट)")
QUARTER = {"5": ("अर्धा", "साडे"), "25": ("पाव", "सव्वा"), "75": ("पाऊण", "पावणे")}
PARTS = {
    (1, 2): "अर्धा", (1, 4): "पाव", (3, 4): "पाऊण", (1, 3): "एक तृतीयांश", (2, 3): "दोन तृतीयांश",
    (2, 5): "दोन पंचमांश", (3, 5): "तीन पंचमांश", (1, 5): "एक पंचमांश",
}  # fmt: skip
VULGAR = {"½": "5", "¼": "25", "¾": "75", "1/2": "5", "1/4": "25", "3/4": "75"}

DAY = [("रात्री", 4), ("पहाटे", 6), ("सकाळी", 12), ("दुपारी", 16), ("संध्याकाळी", 20), ("रात्री", 24)]
AFTER_PART = re.compile(
    r"(?:सकाळी|सकाळ|दुपारी|संध्याकाळी|सायंकाळी|रात्री|रात्रौ|पहाटे|मध्यरात्री"
    r"|(?:सकाळ|दुपार|संध्याकाळ|रात्री|पहाटे)(?:चे|च्या)|सायं\.|दु\.|स\.|रा\.|उद्या|आज|परवा)"
    r"(?: (?:ठीक|साधारण|सुमारे|बरोबर|अंदाजे))? ?$"
)
ABOUT_TIME = re.compile(r"वाज|वेळ|सकाळ|दुपार|संध्याकाळ|सायंकाळ|रात्र|पहाट|उशिरा")
NO_TIME = re.compile(
    r"टक्क|%|रुप|रूप|₹|रु\.|डॉलर|किलो|कोटी|लाख|हजार|अंक|इंच|फूट|फुट|मीटर|किमी|कि\.मी|गुण|रेटिंग|षटक|अंश|°|लिटर|ग्रॅम"
    r"|तीव्रत|रिश्टर|तास|मिनिट"
)
CODES = re.compile(
    r"(?i)(?:otp|ओटीपी|pin|पिन ?कोड|पिन|पासवर्ड|password|खाते क्रमांक|खाते नं\.?|खाता क्रमांक|a/c no\.?|a/c|account"
    r"|अकाउंट नंबर|आधार(?: कार्ड)? ?(?:क्रमांक|नंबर|नं\.)?|pnr|पीएनआर|कोड|code|गाडी (?:क्र\.|क्रमांक)"
    r"|ट्रेन (?:नं\.|नंबर|क्र\.)|हेल्पलाइन(?: नंबर| क्रमांक)?|टोल फ्री(?: नंबर| क्रमांक)?"
    r"|(?:meeting |मीटिंग )?(?:\bid|आयडी)|पासकोड|passcode|utr|(?:order|ticket|tracking|ref)(?: no\.?| number)?"
    r"|(?:ऑर्डर|तिकीट|ग्राहक|व्यवहार|तक्रार|पावती|रेफरन्स|ट्रॅकिंग|बुकिंग|मीटर)(?: क्रमांक| नंबर| क्र\.?| नं\.?)"
    r"|(?:फोन|दूरध्वनी|मोबाईल|मोबाइल|संपर्क)(?: क्रमांक| नंबर| क्र\.?| नं\.?)?)[ :.#\-]*(?:is |आहे |हा )?$"
)
# A short number to call: "1930 वर कॉल करा".
CALLED = re.compile(r" ?(?:हा |या |वर )?(?:टोल फ्री|हेल्पलाइन|(?:(?:नंबर|क्रमांका)(?:वर)? ?)?(?:कॉल|फोन|डायल|संपर्क))")
VERSES = re.compile(
    r"(?:योहान|मत्तय|मार्क|लूक|प्रेषित|रोमकर|करिंथ|गलती|इफिस|फिलिप्पै|कलस्सै|थेस्सल|तीमथ्य|तीताला|इब्री|याकोब|पेत्र|प्रकटीकरण|उत्पत्त"
    r"|निर्गम|लेवीय|गणना|अनुवाद|यहोशवा|शास्ते|शमुवेल|राजे|इतिहास|ईयोब|स्तोत्र|नीतिसूत्र|उपदेशक|यशया|यिर्मया|यहेज्केल|दानीएल"
    rf"|मीखा|मलाखी|अध्याय|बायबल)[{D}]*[ .,(]*$"
)
GOALS = re.compile(r"जिंक|विजय|मात |पराभ|पराजय|आघाडी|बरोबरी|हरव|मालिका|सामना|गोल|स्कोअर|फरकाने")
CRICKET = re.compile(r"धाव|षटक|विकेट|डाव|गडी|ओव्हर|स्कोअर|बाद|फलंदाज|over|wicket|score")
MARKS = re.compile(r"(?i)गुण|मार्क|marks|रेटिंग|rating|पैकी|परीक्षे|स्टार|score|review")
SETS = re.compile(r"सेट|टेनिस|बॅडमिंटन|गेममध्ये")
COUNTED = re.compile(r" ?(?:जण|लोक|वेळा|आठवड|हजार|लाख|कोटी|रुप|डॉलर|खेळाडू|सामन|संघ|वयोगट|सेट|गुण)")
DATED = re.compile(
    r"(?i)(?:दि\.|दिनांक|तारीख|तारखे|ता\.|सोमवारी?|मंगळवारी?|बुधवारी?|गुरुवारी?|शुक्रवारी?|शनिवारी?|रविवारी?|date|dt\.?)"
    r"[ :,(]*$"
)
MEASURE = re.compile(
    r" ?(?:कप|चमच|टेबलस्पून|टीस्पून|tsp|tbsp|cup|वाट|किलो|kg|लिटर|ली|इंच|inch|तास|एकर|भाग|लिंबू|लिंबा|जुडी|जुड|ग्लास|कांदा"
    r"|टोमॅटो|पेला|पाकीट|किमी|पॅकेट)"
)
# A noun in front of a case ending, which makes "एक" "एका".
OBLIQUE = re.compile(
    rf" ?(?:ठिकाणी|दिवशी|वेळी|बाजूला){END}"
    rf"| ?(?!तारखे|जानेवारी|फेब्रुवारी|जुलै|नंबर|वाज|हजार|लाख|कोटी|हात{END}|भात{END}|जात{END}|गीत{END}|शेत{END}|वर{END}"
    rf"|रात्र{END}|टक्के|पासून|पर्यंत|आणि|मार्चला|मेला)[{D}]*"
    r"(?:[ािीेो](?:त|ला|ने|चा|ची|चे|च्या|साठी|मध्ये|पासून|पर्यंत|वर|वरून|पूर्वी|नंतर|तील|तून|कडून|कडे|पेक्षा|मागे|आधी|जवळ"
    rf"|मुळे|तच)|मीटर(?:वर|च्या|साठी)|किलो(?:ला|साठी|च्या)){END}"
)
# Also the first letters of names: "आ. ह. साळुंखे".
TITLES = {"रा.", "चि.", "आ.", "खा.", "पं.", "मा.", "छ.", "मु.", "वि.", "मो.", "कु."}
ROMAN = r"(X{0,3}(?:IX|IV|V?I{0,3}))"
ENGLISH = {"1": "वन", "2": "टू", "3": "थ्री", "4": "फोर", "5": "फाइव्ह", "6": "सिक्स", "7": "सेव्हन", "8": "एट", "9": "नाइन"}
SUM = {
    "+": "अधिक", "-": "वजा", "−": "वजा", "–": "वजा", "x": "गुणिले", "X": "गुणिले", "×": "गुणिले", "*": "गुणिले",
    "/": "भागिले", "÷": "भागिले", "=": "बरोबर",
}  # fmt: skip


def rest(m: Match) -> str:
    return m.string[m.end() : m.end() + 60]


def before(m: Match) -> str:
    return ahead(m.string, m.start())


def about_time(m: Match) -> bool:
    """Whether "8.45" is a time by the words around it."""
    near = before(m) + rest(m)[:40]
    return ABOUT_TIME.search(near) is not None and not NO_TIME.search(near)


def is_one(number: str) -> bool:
    return re.fullmatch(r"0*1|0?\.(?:50?|25|75)|1\.(?:50?|25)", number) is not None


def plural(suf: str) -> str:
    return re.sub("^ने", "नी", re.sub("^ला", "ना", suf))


def bend(word: str, suf: str | None, sp: str | None = "", *, one: bool = False) -> str:
    """The word after a number with the case ending behind it: "टक्के", "टक्क्यांनी"."""
    forms = FORMS.get(word) or [word] * 4
    if not suf or suf in UNBENT:
        return forms[not one] + (suf or "")
    said = forms[2 if one else 3]
    many = said.endswith("ां")
    if many:
        suf = plural(suf)
    return said + ("" if suf in STICK or many or (one and forms[0] != said) else sp or "") + suf


def tail(said: str, m: Match, number: int | None = None) -> str:
    """A bare number with its case ending: "पाच हजारांपेक्षा"."""
    suf, sp = m["suf"], m["sp"] or ""
    if not suf:
        return said
    if number and number != 2000 and number % 1000 == 0 and suf not in UNBENT | {"वर"} and rest(m)[:4] != " नोट":
        many = number not in {1000, 100_000}
        said = re.sub("(हजार|लाख)$", r"\1" + ("ां" if many else "ा"), said)
        said = re.sub("कोटी$", "कोटीं", said)
        suf = plural(suf) if many else suf
    return said + ("" if suf in STICK or suf.startswith("ना") else sp) + suf


def month(name: str) -> int:
    name = name.rstrip(".")
    return SHORT_MONTHS[name.lower()[:3] if name[0].isascii() else name]


def half_of(said: str, after: str) -> str:
    """The word "अर्धा" as the thing after it wants it."""
    if said == "अर्धा":
        if re.match(r" ?(?:वाटी|जुडी|पोळी|भाकरी|बाटली|गोळी|प्लेट|मूठ)", after):
            return "अर्धी"
        if re.match(r" ?(?:लिंबू|पाकीट|पॅकेट|सफरचंद|केळे|गाजर|बीट)", after):
            return "अर्धे"
        if re.match(rf" ?[{D}]+(?:्या|ा)(?:त|ने|ला|चा|ची|च्या|साठी){END}", after):
            return "अर्ध्या"
    return said


def always(said: str) -> Callable[[Match], Said]:
    return lambda _m: said


EYES = re.compile("चष्म|डोळ|लेन्स")


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:सकाळी|दुपारी|संध्याकाळी|सायंकाळी|रात्री|पहाटे)[^\\s\\d]*"
TO_WORD, HOURLY = "ते", "बस|ट्रेन|लोकल|विमान|फ्लाइट|शो"
WEEKDAYS = "सोम|मंगळ|बुध|गुरु|शुक्र|शनि|रवि"


class Rules(Steps):
    next_short = re.compile(rf" ?(?:{either(set(SHORTS) - {'वा.'})})")
    signs = {0x966 + digit: str(digit) for digit in range(10)} | {0x2009: " "}

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:،,])([+−–-])\s?(\d{1,2}[.]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[.]\d\d?)([+−–-])(?!\s?\d)",
            self.lens,
        )
        yield from self._names()
        yield from self._phones()
        yield from self._dates()
        yield from self._times()
        yield from self._ordinals()
        yield from self._sums()
        yield from self._money()
        yield from self._parts()
        yield from self._units()
        yield from self._labels()
        yield from self._counts()
        yield from self._shorts()

    def _names(self) -> Iterable[Step]:
        site = r"(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|edu|io|co)\b(?:/\S*)?|(?<!\w)@\w+"
        yield site, lambda m: m[0]

    def _phones(self) -> Iterable[Step]:
        yield r"(?<![\w+])(?:\+|00)(\d{1,3})[ -]?((?:\d[ -]?){8,11}\d)(?!\d)", self._abroad
        yield (
            (
                r"(?<![\w.,-])(?:[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}|[6-9]\d{3}[ -]\d{6}"
                r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3}"
                r"|\(?0\d{2,4}(?:\)[ -]?|[ -])\d{6,8}|1[89]00(?:[ -]?\d{3,4}){2}|0[6-9]\d{9}|\d{4}(?:[ -]\d{4}){2,3})"
                r"(?!\d)"
            ),
            lambda m: self.groups(m[0]),
        )
        yield (
            rf"{START}([A-Z]{{2}})[ -]?(\d\d?)[ -]?([A-Z]{{1,3}})[ -]?(\d{{4}}){END}",
            lambda m: f"{m[1]} {self.count(int(m[2]))} {m[3]} {self.digits(m[4])}",
        )
        yield (
            r"(?<![\w*#])\*\d{1,4}(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "स्टार", "#": "हॅश"}.get(sign) or self.digits(sign) for sign in m[0]),
        )
        yield (
            r"(?<![\w.,/-])\d{3,5}(?:[ -]\d{2,5}){1,4}(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]) if CODES.search(before(m)) else None,
        )
        # "OD123456", "XX1234" and "****1234"
        yield r"(?:(?<=[A-Z]{2})\d{5,}|(?<=[Xx*]{2})\d{3,6})(?!\w|[.,]\d)", lambda m: self.digits(m[0])
        # A postcode after the name of the town.
        yield (
            rf"(?<=[{D}])( ?[-–] ?)([1-8]\d\d ?\d{{3}})(?!\d|[.,]\d)",
            lambda m: (m[1] if " " in m[1] else " ") + self.digits(m[2]),
        )
        yield (
            rf"(?:(?<=[{D}] )|(?<=[{D}], ))(4\d{{5}})(?<!00)(?=$|[.,)\n]| येथ)",
            lambda m: self.digits(m[1]),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<d>\d\d?) ?(?P<s>[/.-]) ?(?P<mo>\d\d?) ?(?P=s) ?(?P<y>\d{{4}}|\d\d)(?![\d/]|[.-]\d){SUF}",
            self._date,
        )
        yield rf"{NB}(?P<y>(?:19|20)\d\d)(?P<s>[-/])(?P<mo>\d\d)(?P=s)(?P<d>\d\d)(?!\d){SUF}", self._date
        yield (
            rf"{NB}(?P<d>\d\d?)(?:st|nd|rd|th)?[ -]?(?P<mon>{MONTH})(?:,? ?-?(?P<y>(?:19|20)\d\d)(?!\d))?{SUF}",
            self._named_date,
        )
        yield (
            (
                rf"{START}(?P<mon>{MONTH}) (?P<d>\d\d?)(?:st|nd|rd|th)?(?![\d:.]|,\d{{3}}(?!\d))"
                rf"(?:,? (?P<y>(?:19|20)\d\d)(?!\d))?{SUF}"
            ),
            self._named_date,
        )

        yield (
            rf"(?:(?<=[{D}])|(?<=[a-z]))-(\d\d?)-((?:19|20)\d\d)(?![\d-])",
            lambda m: f" {self.count(int(m[1]))}, {self.year(int(m[2]))}",
        )

    def _times(self) -> Iterable[Step]:
        yield rf"{NB}(?P<a>\d{{1,3}}):(?P<b>\d{{1,3}})(?:{TO}(?P<c>\d{{1,3}}))?(?![\d:])", self._verse
        # "सकाळी 10-30 वा." is half past ten.
        yield (
            rf"{NB}(?P<h>\d\d?)-(?P<mi>00|15|30|45)(?= ?(?:वा\.|वाज))",
            lambda m: self.clock(int(m["h"]), int(m["mi"])) if AFTER_PART.search(before(m)) else None,
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d):([0-5]\d)(?![\d:.])",
            lambda m: f"{self.count(int(m[1]))} वाजून {self.count(int(m[2]))} मिनिटे {self.count(int(m[3]))} सेकंद",
        )
        yield rf"{NB}{CLOCK}{TO}(?P<h2>\d\d?)(?:[:.](?P<mi2>\d\d))?(?= ?(?:वा\.|वाज))", self._times_between
        yield (
            rf"{NB}(?P<h>\d\d?):(?P<mi>\d\d){TO}(?P<h2>\d\d?):(?P<mi2>\d\d)(?![\d:])(?! ?[AaPp]\.?[Mm])",
            self._times_between,
        )
        yield (
            rf"{NB}(?P<h>\d\d?)\.(?P<mi>[0-5][05]){TO}(?P<h2>\d\d?)\.(?P<mi2>[0-5][05])(?![\d:]|\.\d)",
            lambda m: self._times_between(m) if about_time(m) else None,
        )
        yield (
            (
                rf"{NB}{CLOCK}(?![\d:]|\.\d)(?: ?(?P<half>[AaPp]\.?[Mm])(?:\.|(?![A-Za-z])))?"
                rf"(?: ?(?P<word>वाजता[{D}]*|वाज[{D}]+|वा\.|वा(?![{D}])))?{SUF}"
            ),
            self._time,
        )

    def _ordinals(self) -> Iterable[Step]:
        yield (
            (
                rf"{NB}(?:(?P<first>\d{{1,3}})(?P<to> ?[-–] ?| ते | व | आणि | किंवा ))?(?P<n>\d{{1,4}})(?: ?-?)"
                r"(?P<form>व(?:ा|ी|े|ं|्या)|ल(?:ा|ी|े|ं|्या)|(?:र|ऱ)(?:ा|ी|े|ं|्\u200d?या)|थ(?:ा|ी|े|ं|्या)|ठ(?:ा|ी|े|्या))"
                rf"(?P<times>ंदा|ं(?![{D}]))?(?:(?P<sp> ?)(?P<suf>{either(AFTER_ORDINAL)}))?{END}"
            ),
            self._ordinal,
        )
        yield rf"{NB}(?P<n>\d{{1,3}})(?:st|nd|rd|th)(?![A-Za-z])", self._english_ordinal
        yield (
            (
                r"(?:(?<=इयत्ता )|(?<=[Ss]td )|(?<=[Ss]td\. )|(?<=इ\. ))"
                rf"(?P<n>\d\d?)(?:{TO}(?P<n2>\d\d?))?(?![\d.,/]\d){SUF}{END}"
            ),
            self._school_year,
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?<![{W}<>=/-])([<>]) ?({NUM})(%?)(?![{W}<>/.-])",
            lambda m: f"{self.value(m[2])}{' टक्क्यां' * bool(m[3])}पेक्षा {'जास्त' if m[1] == '>' else 'कमी'}",
        )
        yield r"(?<![\d/])24 ?[/xX×*] ?7(?![\d/])", always("चोवीस बाय सात")
        yield rf"{NB}{NUM}(?: ?[-+−–xX×*/÷] ?{NUM}){{1,9}} ?=(?: ?{NUM})?", self._sum
        yield rf"{NB}{NUM}(?: ?[+×÷*] ?{NUM})+{NE}", self._sum

    def _money(self) -> Iterable[Step]:
        yield (
            (
                rf"{SIGNED}(?P<a>{NUM})(?:{TO}(?:₹|Rs\.?|रु\.?)? ?(?P<b>{NUM}))?(?:{SCALE}|(?!\d))"
                rf"(?: ?(?P<cur2>/-|रु\.|रु{END}|रुपये{END}))?{PERS}{SUF}"
            ),
            self._price,
        )
        yield (
            rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>{MONEYS})(?![ािीुूेैोौ्ंय]){PERS}{SUF}",
            self._price,
        )
        yield rf"{NB}([\d,]+)\.(\d\d) ?(रुपये{END}|रुपयां(?=[{D}]))", self._rupees_and_paise

    def _parts(self) -> Iterable[Step]:
        yield rf"(?:(?<=फॉर्म )|(?<=[Ff]orm ))([1-9])([A-H]){END}", lambda m: f"{ENGLISH[m[1]]} {m[2]}"
        yield r"(?<![\d-])(\d)-(\d)-(\d)(?![\d-])", lambda m: "-".join(self.count(int(n)) for n in m.groups())
        yield (
            rf"{NB}(\d{{1,2}})(?: (1/2|1/4|3/4)| ?([½¼¾]))(?![\d/])",
            lambda m: self.mixed(f"{m[1]}.{VULGAR[m[2] or m[3]]}"),
        )
        yield (
            rf"{START}([248]) ?K(?= (?:व्हिडि|डिस्प्ले|टीव्ही|रेझ|रिझ|स्मार्ट|अल्ट्रा|HD|UHD|TV|[Vv]ideo))",
            lambda m: ENGLISH[m[1]] + " के",
        )
        yield "[½¼¾]", lambda m: half_of(QUARTER[VULGAR[m[0]]][0], rest(m))
        yield (
            r"(?<![\d/])\d{1,3}(?:/\d{1,3}){2,}(?![\d/])",
            lambda m: ", ".join(self.count(int(n)) for n in m[0].split("/")),
        )
        yield (
            rf"{NB}(\d\.\d) ?/ ?(5|10)(?![\d/]|\.\d)",
            lambda m: f"{self.count(int(m[2]))}पैकी {self.value(m[1], halves=True)}",
        )
        yield rf"{NB}([1-9])/([2-9])(?= ?(?:दिवस|जण|महिन|वेळा|आठवड|वर्ष|माणस|लोक|मुल))", self._one_or_two
        yield rf"(?<=\d)/(?=[A-Za-z{D}]{END})", always(" ")
        yield (
            rf"{NB}(?P<a>\d{{1,4}}) ?[/\\] ?(?P<b>\d{{1,4}})(?![\d/]|[.,]\d|[A-Za-z]){SUF}",
            self._slash,
        )

    def _units(self) -> Iterable[Step]:
        yield (
            r"(?<![\d.,])(\d) ?['’′] ?(\d\d?) ?(?:\"|”|″|''|’’)?(?!\d)",
            lambda m: f"{self.count(int(m[1]))} फूट {self.count(int(m[2]))} इंच",
        )
        yield (
            rf"{NB}({NUM}) ?[xX×*] ?({NUM})(?: ?[xX×*] ?({NUM}))?(?!\d)",
            lambda m: " बाय ".join(self.value(size) for size in m.groups() if size),
        )
        yield rf"(?<![A-Za-z\d])(?<!\d[.,]){SPAN}{SCALE}(?<![LMB])", self._scaled
        yield (
            (
                rf"(?<![A-Za-z])(?<!\d)(?<!\d[.,:/])(?P<minus>(?<![{W}])[-−–])?{SPAN} ?(?P<u>{UNIT})"
                rf"(?:(?<=[\"”″])|(?![{D}])|{ENDING}){PERS}{SUF}"
            ),
            self._unit,
        )
        yield rf"(?<![A-Za-z\d])(?<!\d[.,]){SPAN}{SCALE}", self._scaled

    def _labels(self) -> Iterable[Step]:
        # "2N/3D" is a tour of so many nights and days.
        yield rf"{START}(\d\d?) ?([ND]) ?[/-]? ?(\d\d?) ?(?!\2)([ND]){END}", self._tour
        yield rf"{START}([2-6]) ?(?:G|जी){END}", lambda m: ENGLISH[m[1]] + " जी"
        yield rf"{START}([23]) ?-?D{END}", lambda m: ENGLISH[m[1]] + " डी"
        yield rf"{START}([1-6]) ?(?:BHK|bhk|Bhk|बीएचके){END}", lambda m: ENGLISH[m[1]] + " बीएचके"
        yield rf"{START}([1-6]) ?(?:RK|rk){END}", lambda m: ENGLISH[m[1]] + " आरके"
        yield rf"{START}(?:T|टी)[ -]?20{END}", always("टी ट्वेंटी")
        # "HbA1c", "B2B", "H1N1"
        yield (
            rf"{START}[A-Za-z]{{1,12}}[1-9](?=[A-Za-z])(?:[A-Za-z]+[1-9])*[A-Za-z]*{END}",
            lambda m: re.sub(r"\d", lambda digit: f" {ENGLISH[digit[0]]} ", m[0]).strip(),
        )
        yield r"(?:(?<=News)|(?<=न्यूज)) ?18(?!\d)", always(" एटीन")
        yield r"(?:(?<=TV)|(?<=टीव्ही)) ?9(?!\d)", always(" नाइन")
        yield rf"{START}([A-Z])-?([1-9]\d?){END}", lambda m: f"{m[1]} {self.english(int(m[2]))}"

    def _counts(self) -> Iterable[Step]:
        yield (
            rf"(?<=[A-Za-z{D}])-(?P<a>\d+)(?![\d-]|[.,]\d){SUF}",
            lambda m: " " + self._number(m),
        )
        yield r"(?<!\d)\d+(?:\.\d+){2,}(?!\d)", lambda m: " पॉइंट ".join(self.value(n) for n in m[0].split("."))
        yield rf"{NB}(?P<a>{NUM}){TO}(?P<b>{NUM}){NE}(?!-\d){SUF}", self._spread
        yield (
            r"(?<!\d)(\d{1,2}):(\d{1,2})(?!\d)",
            lambda m: f"{self.count(int(m[1])).replace('नऊ', 'नव').removesuffix('ा')}ास {self.count(int(m[2]))}",
        )
        yield rf"(?<![{W}.])[-−](?P<a>{NUM})(?![\d-]){SUF}", self._minus
        yield r"#(?=\d+(?!\w))", always("नंबर ")
        yield rf"(?<!\d)(?<!\d,)(?P<a>{NUM})\+(?!\d){SUF}", lambda m: f"{self._number(m)} प्लस"
        yield rf"(?P<a>{NUM}){NE}{SUF}", self._number
        yield rf"(?P<a>\d+){SUF}", self._number

    def _shorts(self) -> Iterable[Step]:
        yield (
            (
                r"(?:भाग|खंड|प्रकरण|अध्याय|टप्पा|Part|Phase|Type|फेज|पार्ट|टाइप|इयत्ता|वर्ग|परिशिष्ट|युनिट|पेपर|Paper"
                rf"|महायुद्ध)( ?-? ?)(?=[XVI]){ROMAN}{END}"
            ),
            lambda m: m[0].removesuffix(m[2]) + self.count(from_roman(m[2])),
        )
        yield (
            rf"(चार्ल्स|लुई|जॉर्ज|हेन्री|जॉन पॉल|एडवर्ड|फिलिप|नेपोलियन|विल्यम|एलिझाबेथ) (?=[XVI]){ROMAN}{END}",
            lambda m: f"{m[1]} {self.ordinal(from_roman(m[2]), 'ी' if m[1] == 'एलिझाबेथ' else 'े')}",
        )
        yield r"(?:(?<=फूट)|(?<=ft)) ?[xX×] ?(?=\d)", always(" बाय ")
        yield r"(?<=\d) ?मी(?=[,)/]| ?[xX×]|$)", always(" मीटर")
        # Before other words it is "I": "8.4 मी कसे कमवू?"
        yield (
            rf"(?:(?<=\d\.\d)|(?<=\d\.\d\d)) ?मी(?= (?:उंच|लांब|रुंद|खोल|अंतर|व्यास|जाड|इतक|पर्यंत|x|×)|(?! ){END})",
            always(" मीटर"),
        )
        yield rf"{MONTH}(?= ?(?:19|20)\d\d(?!\d))", lambda m: MONTHS[month(m[0]) - 1]
        yield (
            rf"((?:{either(DATA['with_sides'])}) ?\(?)(प|पू)(?:\.|(?=\)))",
            lambda m: m[1] + {"प": "पश्चिम", "पू": "पूर्व"}[m[2]],
        )
        yield r"(?<=अधिकारी )\(पं\.?\)", always("(पंचायत)")
        yield r"(?:(?<=\d)|(?<=\d ))वा\.", self._short
        yield rf"{FREE}(?:{either(short for short in SHORTS if short.count('.') > 1)})", self._short
        yield rf"{FREE}(?:{either(BEFORE)})(?= ?\d)", lambda m: BEFORE[m[0]]
        yield rf"{FREE}(?:{either(set(SHORTS) - {'वा.'})})(?:(?<=\.)|{END})", self._short
        yield (
            rf"{START}(?P<u>{either(DATA['units_alone'])})(?![A-Za-z\d²³/])(?:(?![{D}])|{ENDING}){SUF}",
            lambda m: bend(UNITS[m["u"]], m["suf"], m["sp"]),
        )
        yield "%", always("टक्के")
        yield rf"(?<=[%{D}])\+(?![{W}+])", always(" प्लस")
        yield r"(?<= )\+(?= )", always("अधिक")
        yield r"(?<= )=(?= )", always("म्हणजे")
        yield r" ?× ?(?=\d)", always(" गुणिले ")
        yield rf"#(?=[{W}])", always("हॅशटॅग ")
        yield "± ?", always("अधिक उणे ")
        yield r"~ ?(?=\d)", always("सुमारे ")

    def prepare(self, text: str) -> str:
        if "  " in text:
            text = re.sub(r"(?<=\S) +(आणि|अँड)  +|(?<! ) {2,}(आणि|अँड) +(?=\S)", lambda m: f" {m[1] or m[2]} ", text)
        # "५ः३०" has a sign of the script for the colon.
        return self.known_forms(re.sub(r"(?<=\d)ः(?=\d)", ":", super().prepare(text)))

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
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:फूट|फुट|मी|से|इंच)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:फूट|फुट|मी|से|इंच|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 बाय ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!फूट|फुट|मी|से|इंच|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0900-\u097f]{2,}\.?(?: [\u0900-\u097f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:रु|रू)\.?)? ?\d)"
                ),
                r"\1 गुणिले ",
            ),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 मीटर"),
            # A short name of a month before an amount
            (
                rf"(?:{either(m for m in SHORT_MONTHS if m[0] > 'z')})\.(?= ?\d{{1,3}},\d{{3}})",
                lambda m: MONTHS[month(m[0][:-1]) - 1],
            ),
            (r"(?<![\w.,:])(1[3-9]|2[0-3]):(0[1-9]|[1-5]\d)(?= IST)", r"\1 वाजून \2 मिनिटे"),
            (
                r"(?<![\w.,])\d[\d.]*(?: ?× ?\d[\d.]*)+(?= ?(?:cm|mm|m|ft|inch|सेमी|मीटर|फूट|फुट|इंच))",
                lambda m: m[0].replace("×", "x"),
            ),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 फूट"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(int(m[1]))} एक्स"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 इंच"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"एक्स {self.english(int(m[1]))}"),
            (r"(?<![\u0900-\u097f])(संध्या|सका)\.(?= ?\d)", lambda m: {"सका": "सकाळी"}.get(m[1], "संध्याकाळी")),
            (
                (
                    rf"(?<![\u0900-\u097f])(?:{either(m for m in SHORT_MONTHS if m[0] > 'z' and m != 'जाने')})"
                    r"\.(?= [\u0900-\u097f])"
                ),
                lambda m: MONTHS[month(m[0]) - 1],
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(int(m[2]))}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(int(m[1]))} N {self.english(int(m[2]))}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:तास))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (rf"(?<![\w.,:/-])(\d{{1,2}}\.[1-9])0(?= ?(?:{TO_WORD}) [\d.]+ ?(?:लाख|कोटी))", r"\1"),
            # Days without a year
            (
                r"((?:दिनांक|दि\.|तारीख)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)",
                r"\1/\2",
            ),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?रोजी)", r"\1/\2"),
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:वाजता|वाजे))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|टक्|कि|लाख|कोटी|रु|अंश|मी|से))"
                ),
                r"\1:\2",
            ),
            (
                rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:ला|ची|च्या|चा|चे))? (?:{HOURLY}))",
                r"\1:\2",
            ),
            # Short names of weekdays
            (
                (
                    rf"(?<![\u0900-\u097f])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0900-\u097f])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1वार", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
            (rf"(?<![\u0900-\u097f])({WEEKDAYS})\.(?= (?:बंद|चालू|सुट्टी)| \d\d? ?वा)", r"\1वार"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def _touch(self, first: str, second: str) -> bool:
        return super()._touch(first, second) or (first in set(".,:)%+=") and is_letter(second))

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        return re.match(rf"[{D}]{{2}}", text[at - 1 : at + 1]) is not None

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Big sums are counted in crores: "दोनशे कोटी", not "दोन अब्ज"."""
        if number == 1100:
            return "अकराशे"
        if number < 10**9:
            # The table writes the "ऱ्" of "चौऱ्याहत्तर" with a joiner, which gets lost easily.
            return super().count(number, table).replace("र्\u200d", "ऱ्")
        crores, left = divmod(number, 10**7)
        return f"{self.count(crores)} कोटी" + (f" {self.count(left)}" if left else "")

    def year(self, number: int) -> str:
        """1100 to 1999 go by hundreds: "एकोणीसशे सत्तेचाळीस"."""
        if not 1100 <= number <= 1999:
            return self.count(number)
        return f"{self.count(number // 100)}शे" + (f" {self.count(number % 100)}" if number % 100 else "")

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def groups(self, text: str) -> str:
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and len(parts[0]) == 10:
            parts = [parts[0][:5], parts[0][5:]]
        return ", ".join(self.digits(part) for part in parts)

    def mixed(self, text: str, *, quarters: bool = True) -> str | None:
        """2.5 is "अडीच", 5.25 "सव्वापाच", 3.75 "पावणेचार"; None when the number has no such word."""
        whole, _, part = text.replace(",", "").partition(".")
        number, part = int(whole), part.rstrip("0")
        if number > 98 or part not in QUARTER or (part != "5" and not quarters):
            return None
        alone, joined = QUARTER[part]
        if number == 0:
            return alone
        if number < 3 and part == "5":
            return "दीड" if number == 1 else "अडीच"
        if number == 1 and part == "25":
            return joined
        return joined + self.count(number + (part == "75"))

    def value(self, text: str, *, halves: bool = False, quarters: bool = False, as_year: bool = False) -> str:
        if "." in text and halves and (said := self.mixed(text, quarters=quarters)):
            return said
        whole, _, part = text.replace(",", "").removesuffix(".00").partition(".")
        if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0"):
            said = self.digits(whole)
        else:
            said = self.year(int(whole)) if as_year and "," not in text else self.count(int(whole))
        return said + (f" पॉइंट {self.digits(part)}" if part else "")

    def english(self, number: int) -> str:
        """A number after a Latin letter: "P35" is "P थर्टी फाइव्ह"."""
        if number < 10:
            return ENGLISH[str(number)]
        if number < 20:
            return DATA["english"][number - 10]
        return DATA["english"][number // 10 + 8] + (f" {ENGLISH[str(number % 10)]}" if number % 10 else "")

    def ordinal(self, number: int, form: str) -> str:
        """The place in a row; `form` is its ending: ा ी े ं ्या."""
        hundreds, low = divmod(number, 100)
        if low in {2, 3, 4} or number == 1:
            stem = {1: "पहिल", 2: "दुसर", 3: "तिसर", 4: "चौथ"}[low]
            if form == "्या" and stem.endswith("र"):
                stem = stem[:-1] + "ऱ"
            lead = "एकशे" if hundreds == 1 else self.count(hundreds * 100)
            return (f"{lead} " if hundreds else "") + stem + form
        said = self.count(number)
        if low == 9:
            said = said.removesuffix("नऊ") + "नव"
        elif low >= 19 or (hundreds and low < 2):
            said = re.sub("ीस$", "िस", said)
            said += "" if said[-1] in "ेी" else "ा"
        return f"{said}व{form}"

    def clock(self, hour: int, minute: int) -> str | None:
        """The everyday name of a time, None when the minutes have to be counted."""
        if minute == 0:
            return self.count(hour or 12)
        if hour > 12 or minute not in {15, 30, 45}:
            return None
        if minute == 15:
            return f"सव्वा{self.count(hour or 12)}"
        if minute == 45:
            return f"पावणे{self.count(hour % 12 + 1)}"
        return self.mixed(f"{hour or 12}.5")

    def _abroad(self, m: Match) -> str:
        return f"प्लस {self.groups(m[1])}, {self.groups(m[2])}"

    def _tour(self, m: Match) -> str:
        names = {"N": ("रात्र", "रात्री"), "D": ("दिवस", "दिवस")}
        return " ".join(f"{self.count(int(n))} {names[name][int(n) > 1]}" for n, name in (m.group(1, 2), m.group(3, 4)))

    def _date(self, m: Match) -> Said:
        day, name, year = int(m["d"]), int(m["mo"]), int(m["y"])
        if not (0 < day < 32 and 0 < name < 13):
            return None
        if len(m["y"]) == 2:
            year += 2000 if year < 50 else 1900
        return tail(f"{self.count(day)} {MONTHS[name - 1]} {self.year(year)}", m)

    def _named_date(self, m: Match) -> Said:
        year = f" {self.year(int(m['y']))}" if m["y"] else ""
        return (
            tail(f"{self.count(int(m['d']))} {MONTHS[month(m['mon']) - 1]}{year}", m) if 0 < int(m["d"]) < 32 else None
        )

    def _verse(self, m: Match) -> Said:
        """A place in the Bible: "योहान 3:16"."""
        if not VERSES.search(before(m)):
            return None
        return f"{self.count(int(m['a']))} {self._numbers(m['b'], m['c'])}"

    def _times_between(self, m: Match) -> Said:
        """A stretch of time: "9:30-6:30", "10 ते 5.30 वा."."""
        first, last = (int(m["h"]), int(m["mi"] or 0)), (int(m["h2"]), int(m["mi2"] or 0))
        if max(first[0], last[0]) > 24 or max(first[1], last[1]) > 59:
            return None
        return " ते ".join(
            self.clock(hour, minute) or f"{self.count(hour)} {self.count(minute)}" for hour, minute in (first, last)
        )

    def _time(self, m: Match) -> Said:
        hour, minute, word, suf = int(m["h"]), int(m["mi"] or 0), m["word"] or "", m["suf"] or ""
        if hour > 24 or minute > 59:
            return None
        half = (m["half"] or "").lower().replace(".", "")
        after_part = AFTER_PART.search(before(m))
        if not (word or half or m["dot"] == ":"):
            if not m["mi"] or NO_TIME.match(rest(m).lstrip()):
                return None
            if not (after_part or (minute % 5 == 0 and suf and about_time(m))):
                return None
        lead = ""
        if half and not after_part:
            lead = next(name for name, end in DAY if hour % 12 + 12 * (half == "pm") < end) + " "
        # "२:३० वाजे पर्यंत", written apart.
        if word == "वाजे" and suf:
            word += suf
        said = self.clock(hour, minute)
        counted = f"{self.count(hour)} वाजून {self.count(minute)} मिनि"
        if word == "वा" and not (after_part or m["mi"]):
            return None
        if word in {"वा", "वा."} or word.startswith("वाजता"):
            return lead + self._at(m, said, counted, word.removeprefix("वाजता") if word[:3] == "वाज" else "")
        if word:
            if said:
                return f"{lead}{said} {word}"
            for start, new in (("वाजेपर्यंत", "टांपर्यंत"), ("वाजल्या", "टां"), ("वाजण्या", "टां"), ("वाजले", "टे झाली")):
                if word.startswith(start):
                    return f"{lead}{counted}{new}{word[len(start) :]}"
            return None
        if said is None:
            if suf:
                return f"{lead}{counted}टां{re.sub('^(?:ला|ने)', 'नी', suf)}"
            zero = "शून्य " if minute < 10 else ""
            said = f"{self.count(hour)} {zero}{self.count(minute)}" if hour > 12 else f"{counted}टे"
        elif hour > 12 and not suf and not half:
            said += " वाजता"
        ranged = re.match(r" ?(?:ते|-|–|to) ?\d", rest(m)) or re.search(
            r"\d ?(?:[AaPp]\.?[Mm]\.?)? ?(?:ते|-|–|to) ?$", before(m)
        )
        if half and not suf and not ranged:
            return f"{lead}{said[:-1]}ांनी" if said.endswith("मिनिटे") else f"{lead}{said} वाजता"
        return lead + said + ("" if suf in STICK or not suf else m["sp"]) + suf

    def _at(self, m: Match, said: str | None, counted: str, ending: str) -> str:
        """The time in front of "वाजता" or "वा."."""
        suf, last = m["suf"] or "", not rest(m).strip()
        if not said:
            return f"{counted}टां{suf or ending or 'नी'}"
        if re.match(r" ?(?:ते|-|–) ?\d", rest(m)):
            return said
        joint = "वाजे" if suf.startswith("पर्यंत") else "वाजल्या" if suf.startswith("पासून") else "वाजता"
        full = f" {joint}{suf or ending}"
        return said + full + ("." if m["word"] == "वा." and last else "")

    def _ordinal(self, m: Match) -> Said:
        first, number, form = m["first"], int(m["n"]), m["form"]
        head = form[0].replace("ऱ", "र")
        low = {1: "ल", 2: "र", 3: "र", 4: "थ"}.get(number % 100 if number % 100 > 1 else number)
        if (form == "वा" and rest(m)[:1] == ".") or head not in {"व", low, "ठ"} or (head == "ठ" and number != 6):
            return None
        if form == "ला" and number == 1 and AFTER_PART.search(before(m)):
            return None
        vowel, suf = "्या" if "्" in form else form[1], m["suf"] or ""
        said = self.ordinal(number, vowel) + (m["times"] or "") + ("" if suf in STICK or not suf else m["sp"]) + suf
        if not first:
            return said
        to = " ते " if m["to"].strip() in {"-", "–", "ते"} else m["to"]
        return self.ordinal(int(first), vowel) + to + said

    def _english_ordinal(self, m: Match) -> Said:
        number, after = int(m["n"]), rest(m)
        if re.match(rf" ?(?:{MONTH}|{either(MONTHS)})", after):
            return self.count(number) if number < 32 else None
        if (
            re.search(r"(?i)(?:std\.?|class|इयत्ता|वर्ग|standard)[ .]*$", before(m))
            or re.match(r"(?i) ?(?:std|class|standard|pass|पास|नापास)", after)
            or (number in {10, 12} and not re.match(rf" ?(?:floor|मजल|[{D}]+वर)", after))
        ):
            return self.ordinal(number, "ी")
        return self.ordinal(number, "्या" if OBLIQUE.match(after) else "ा")

    def _school_year(self, m: Match) -> str:
        said = self.ordinal(int(m["n"]), "ी") + (f" ते {self.ordinal(int(m['n2']), 'ी')}" if m["n2"] else "")
        return said + ("" if m["suf"] in STICK else m["sp"] or "") + (m["suf"] or "")

    def _sum(self, m: Match) -> str:
        return " ".join(SUM.get(part) or self.value(part) for part in re.findall(NUM + r"|[-+−–xX×*/÷=]", m[0]))

    def _price(self, m: Match) -> Said:
        name, scale = MONEY[m["cur"] or m["cur2"]], SCALES.get(m["scale"] or "")
        first, last = m["a"], m["b"]
        if not m["cur"] and m["cur2"] in {"रुपये", "रूपये"} and "." not in first:
            return None
        per = f" प्रति {PER[m['per']]}" if m["per"] else ""
        whole, _, paise = first.partition(".")
        if not scale and not last and name == "रुपया" and len(paise) == 2 and paise != "00":
            rupees = f"{self.value(whole)} {bend(name, None, one=is_one(whole))} " if whole.strip("0,") else ""
            return f"{rupees}{self.count(int(paise))} {bend('पैसा', m['suf'], m['sp'], one=paise == '01')}{per}"
        said = " ते ".join(
            self.value(re.sub(r"\.00$", "", part), halves=bool(scale), quarters=True) for part in (first, last) if part
        ) + (f" {scale}" if scale else "")
        named = re.match(r" ?(?:रुपय|रूपय|डॉलर|रु\.|रु )", rest(m)) or before(m).endswith(("रुपये ", "रूपये "))
        if named and (m["cur2"] or "/-") == "/-":
            return said
        one = not scale and not last and is_one(re.sub(r"\.00$", "", first))
        return f"{said} {bend(name, m['suf'], m['sp'], one=one)}{per}"

    def _rupees_and_paise(self, m: Match) -> str:
        if m[2] == "00":
            return f"{self.value(m[1])} {m[3]}"
        return f"{self.value(m[1])} रुपये {self.count(int(m[2]))} {'पैसे' if m[3] == 'रुपये' else 'पैशां'}"

    def _one_or_two(self, m: Match) -> Said:
        first, last = int(m[1]), int(m[2])
        if last != first + 1 or (first == 2 and rest(m).strip().startswith("लोकां")):
            return None
        return f"{self.count(first)}-{self.count(last)}"

    def _slash(self, m: Match) -> str:
        """3/4: a part, a day and month, marks out of, wickets, or just two numbers."""
        first, last = int(m["a"]), int(m["b"])
        ahead_of, after = before(m)[-40:], rest(m)[:30]
        near = ahead_of + after
        one, two = self.count(first), self.count(last)
        if 1100 <= first < 2100 and last in {(first + 1) % 100, first + 1}:
            return tail(f"{self.year(first)}-{two if last < 100 else self.year(last)}", m)
        if last == 11 and first in {9, 26} and re.match(r" ?(?:चा |च्या |ची )?(?:हल्ल|दहशत)", (m["suf"] or "") + after):
            return tail(f"{one} अकरा", m)
        dated = DATED.search(ahead_of)
        if (first, last) == (7, 12) and not dated and not m["suf"]:
            return "सातबारा"
        is_date = 0 < first < 32 and 0 < last < 13
        if is_date and (dated or re.match(r" ?रोजी", after)):
            return tail(f"{one} {MONTHS[last - 1]}", m)
        if (
            (part := PARTS.get((first, last)))
            and not m["suf"]
            and (MEASURE.match(after) or (last < 5 and after[:1] != ","))
        ):
            return f"पाचपैकी {one}" if last == 5 and MARKS.search(near) else half_of(part, after)
        if last <= 10 and first > 20 and CRICKET.search(near):
            return f"{two if last < 10 else 'सर्व'}{' ' * (last < 10)}बाद {one}"
        if first <= last and MARKS.search(near):
            return f"{two}पैकी {one}"
        if is_date and (
            m["suf"] in {"ला", "पर्यंत", "पासून", "च्या", "ची", "चा", "चे"} or m["a"][0] == "0" or m["b"][0] == "0"
        ):
            return tail(f"{one} {MONTHS[last - 1]}", m)
        return tail(f"{one} बाय {self.year(last)}", m)

    def _unit(self, m: Match) -> Said:
        # A quotation mark that closes one before it is no inch.
        line = m.string[max(0, m.start() - 300) : m.start()].rpartition("\n")[2]
        if m["u"] in {'"', "”"} and ("“" in line or quoted(line)):
            return None
        first, last, unit, suf = m["a"], m["b"], m["u"], m["suf"]
        name, one = UNITS[unit], not last and is_one(first)
        said = self._numbers(first, last, halves=unit not in {"MP", "V", "GHz"}, quarters=bool(QUARTERS.match(name)))
        if suf and one:
            said = {"एक": "एका", "अर्धा": "अर्ध्या"}.get(said, said)
        minus = m["minus"] or ""
        if minus and unit[0] in "°℃अ":
            minus = "उणे "
        per = f" प्रति {PER[m['per']]}" if m["per"] else ""
        stop = "." if unit.endswith(".") and unit[0] > "z" and not suf and not rest(m).strip() else ""
        return f"{minus}{said} {bend(name, suf, m['sp'], one=one)}{per}{stop}"

    def _numbers(self, first: str, last: str | None, **how: bool) -> str:
        """One number, or two with what stands between them: "पाच-सहा", "पाच ते दहा"."""
        said = self.value(first, **how)
        if not last:
            return said
        near = first.isdigit() and last.isdigit() and int(last) == int(first) + 1 <= 10
        return f"{said}{'-' if near else ' ते '}{self.value(last, **how)}"

    def _scaled(self, m: Match) -> str:
        return f"{self._numbers(m['a'], m['b'], halves=True, quarters=True)} {SCALES[m['scale']]}{m['bent'] or ''}"

    def _spread(self, m: Match) -> str:
        first, last, after = m["a"], m["b"], rest(m)
        low, high = float(first.replace(",", "")), float(last.replace(",", ""))
        is_year = re.fullmatch(r"(?:1[1-9]|20)\d\d", first)
        if is_year and len(last) == 2 and int(last) == (low + 1) % 100:
            return tail(f"{self.year(int(first))}-{self.count(int(last))}", m)
        years = is_year and (len(last) == 2 or re.fullmatch(r"(?:1[1-9]|20)\d\d", last))
        if "ते" not in m[0] and not years:
            near, top = before(m)[-45:] + after[:35], max(low, high)
            goals = (top < 20 and GOALS.search(near)) or (top < 31 and SETS.search(near))
            goals = goals and "." not in first + last and not (HALVES.match(after) or COUNTED.match(after))
            if goals or low >= high:
                return tail(f"{self.value(first)}-{self.value(last)}", m)
        how = {"halves": bool(HALVES.match(after)), "quarters": bool(QUARTERS.match(after)), "as_year": bool(years)}
        if "ते" in m[0]:
            said = f"{self.value(first, **how)} ते {self.value(last, **how)}"
        else:
            said = self._numbers(first, last, **how)
        return tail(said, m, int(high) if high.is_integer() else None)

    def _minus(self, m: Match) -> str:
        cold = re.search(r"(?:तापमान|पारा|=|शून्य)\D{0,12}$", before(m))
        return ("उणे " if cold else f"{m[0][0]} ") + self._number(m)

    def _number(self, m: Match) -> str:
        number, after = m["a"], rest(m)
        plain = number.isdigit()
        if plain and (
            (len(number) == 3 and re.search(r"(?:फोन|मोबाईल|मोबाइल|दूरध्वनी) (?:नंबर|क्रमांक) $", before(m)))
            or (number in {"112", "911"} and m["suf"] in {"ला", "वर"} and re.match(r" (?:लगेच )?(?:फोन|कॉल)", after))
            or (len(number) >= 4 and (CODES.search(before(m)) or (len(number) == 4 and CALLED.match(after))))
            or (len(number) >= 8 and not number.endswith("000"))
            or (len(number) > 2 and number[0] == "0")
        ):
            return tail(self.groups(number), m)
        if plain and int(number) == 1 and not m["suf"] and after[:1] == " " and OBLIQUE.match(after):
            return "एका"
        said = self.value(
            number,
            halves=bool(HALVES.match(after)),
            quarters=bool(QUARTERS.match(after)),
            as_year=not re.match(r" ?(?:रुप|रूप|टक्के|किलो|मीटर|लिटर|डॉलर)", after),
        )
        return tail(half_of(said, after), m, int(number.replace(",", "")) if "." not in number else None)

    def _short(self, m: Match) -> Said:
        short, after = m[0], rest(m)
        if short in TITLES and re.match(rf" ?[{D}]{{1,3}}\.", after) and not self.next_short.match(after):
            return None
        if short == "वि." and not re.match(rf" ?[{D}]", after):
            return None
        last = not after.strip() or after.startswith("\n")
        return SHORTS[short] + ("." if last and short.endswith(".") and "लि." not in short else "")

    def lens(self, m: re.Match[str]) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(ahead(m.string, m.start())):
            return None
        return ("प्लस " if "+" in (m[1], m[4]) else "मायनस ") + self.value(m[2] or m[3])
